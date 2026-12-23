"""Shared history packet builder for experiment and DSH workspace imports."""
import json
import tempfile
from pathlib import Path
from typing import Any

from component_method.source_text import read_source

from component_method.component_build.methodology.corpus import file_sha256 as _sha256_file
from component_method.languages.base import SourceBackend
from .prepare_migration_inputs import build_inputs


def _read_text(path: Path) -> str:
    return read_source(path)


def _unit_key(unit: dict[str, Any]) -> tuple[str, str]:
    return (
        str(unit.get("file_id") or ""),
        str(unit.get("unit_key") or unit.get("unit_id") or ""),
    )


def _fallback_unit(workspace: Path, relative: str, reason: str, language: str, backend_id: str) -> dict[str, Any]:
    """A whole-file unit for a file the parser could not turn into symbols.

    Some upstream files (Windows-only sources, generated-config headers) cannot
    be parsed without a generated ``config.h`` or a Windows toolchain.  The
    scanner reports them as gaps; the history packet still needs their identity
    and span so the extractor can read them.
    """
    path = workspace / relative
    line_count = len(_read_text(path).splitlines()) if path.is_file() else 1
    return {
        "file_id": relative,
        "unit_id": f"{relative}#file",
        "unit_key": f"file:{relative}",
        "kind": "file",
        "qualified_name": relative,
        "signature": "",
        "language": language,
        "backend_id": backend_id,
        "line_start": 1,
        "line_end": max(1, line_count),
        "fallback": True,
        "fallback_reason": reason,
    }


def _history_payload(
    raw: dict[str, Any],
    *,
    workspace: Path,
    role_files: dict[str, list[str]],
    task_id: str,
    capability: str,
    owners: dict[str, SourceBackend],
) -> dict[str, Any]:
    """Re-label scanner output: after units are focus, everything else context."""
    ordered: dict[tuple[str, str], dict[str, Any]] = {}
    visible: set[str] = set()
    for packet in raw.get("packets", []):
        visible.update(packet.get("visible_files") or [])
        for unit in [*(packet.get("focus_units") or []), *(packet.get("context_units") or [])]:
            if isinstance(unit, dict):
                ordered.setdefault(_unit_key(unit), unit)

    gap_reasons = {
        str(item.get("file_id")): str(item.get("reason") or "unparsed")
        for item in raw.get("gaps") or []
        if isinstance(item, dict)
    }
    after_set = set(role_files["after"])
    parsed_files = {str(unit["file_id"]) for unit in ordered.values()}
    fallback_files: list[str] = []
    for role in ("after", "before", "context", "tests"):
        for relative in role_files[role]:
            if relative in parsed_files:
                continue
            owner = owners.get(Path(relative).suffix.lower())
            ordered[("file", relative)] = _fallback_unit(
                workspace, relative, gap_reasons.get(relative, "no source units"),
                owner.language_id if owner else "text", owner.backend_id if owner else "text@1"
            )
            parsed_files.add(relative)
            fallback_files.append(relative)

    units = list(ordered.values())
    if not units:
        raise RuntimeError(f"source scan produced no units for {task_id}")

    focus = [unit for unit in units if str(unit.get("file_id") or "") in after_set]
    focus_keys = {_unit_key(unit) for unit in focus}
    context = [unit for unit in units if _unit_key(unit) not in focus_keys]
    if not focus:
        raise RuntimeError(f"history example {task_id} produced no focus units")

    focus_files = sorted({str(unit["file_id"]) for unit in focus})
    context_files = sorted({str(unit["file_id"]) for unit in context})
    seed_evidence = []
    for relative in focus_files:
        path = workspace / relative
        line_count = len(_read_text(path).splitlines()) if path.is_file() else 1
        seed_evidence.append(
            {
                "file_id": relative,
                "line_start": 1,
                "line_end": max(1, line_count),
            }
        )

    packet_id = f"history_{task_id}"
    packet = {
        "packet_id": packet_id,
        "candidate_ids": [f"history:{task_id}"],
        "candidate_ranks": [1],
        "focus_groups": [
            {
                "candidate_id": f"history:{task_id}",
                "candidate_rank": 1,
                "focus_units": focus,
                "seed_evidence": seed_evidence,
                "candidate_unit_count": len(focus),
                "expanded_unit_count": 0,
            }
        ],
        "focus_units": focus,
        "context_units": context,
        "focus_files": focus_files,
        "context_files": context_files,
        "visible_files": sorted(visible | set(focus_files) | set(context_files)),
        "visible_unit_count": len(units),
        "focus_unit_count": len(focus),
        "context_unit_count": len(context),
        "fallback_file_count": len(fallback_files),
        "role": "history",
        "example_id": task_id,
    }
    return {
        **raw,
        "schema": raw.get("schema", "migration-focus-context-packets-v1"),
        "task_id": task_id,
        "packet_count": 1,
        "packets": [packet],
        "history": {
            "schema": "migration-history-packet-v1",
            "example_id": task_id,
            "capability": capability,
            "workspace": workspace.name,
            "roles": {role: list(items) for role, items in role_files.items()},
            "focus_role": "after",
            "fallback_files": fallback_files,
            "focus_files": focus_files,
            "context_files": context_files,
        },
    }


def build_packets(
    workspace: Path,
    example: dict[str, Any],
    task_id: str,
    role_files: dict[str, list[str]],
    *,
    scenario: str,
    owners: dict[str, SourceBackend],
) -> dict[str, Any]:
    config = {
        "task_id": task_id,
        "scenario": scenario,
        "repository_root": str(workspace),
        "packet_config": {
            "extensions": sorted(owners),
            "excluded_directory_names": [".git", "__pycache__"],
            "excluded_filenames": [],
            "max_file_bytes": 8 * 1024 * 1024,
            "max_files_per_packet": 1_000_000,
            "max_units_per_packet": 1_000_000,
        },
    }
    with tempfile.TemporaryDirectory(prefix=f"history-scan-{task_id}-") as temporary:
        scan_root = Path(temporary)
        raw_payload = build_inputs(config, task_root=scan_root, history_owners=owners)

    if example.get('portable'):
        raw_payload['source'] = workspace.name
    example_root = workspace.parent
    inputs = example_root / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    (inputs / "source_scan_packets.json").write_text(
        json.dumps(raw_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    payload = _history_payload(
        raw_payload,
        workspace=workspace,
        role_files=role_files,
        task_id=task_id,
        capability=str(example.get("capability") or ""),
        owners=owners,
    )
    packet_path = inputs / "focus_context_packets.json"
    packet_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    packet = payload["packets"][0]
    return {
        "path": packet_path.relative_to(example_root).as_posix(),
        "sha256": _sha256_file(packet_path),
        "packet_id": packet["packet_id"],
        "focus_file_count": len(packet["focus_files"]),
        "context_file_count": len(packet["context_files"]),
        "focus_unit_count": packet["focus_unit_count"],
        "context_unit_count": packet["context_unit_count"],
        "source_unit_count": payload.get("source_unit_count"),
        "fallback_file_count": packet["fallback_file_count"],
        "gaps": len(payload.get("gaps") or []),
    }
