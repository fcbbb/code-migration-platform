"""Local, advisory knowledge for Python migrations. Never executes library code."""

import ast
import hashlib
import json
import re
from pathlib import Path

from component_method.languages.contracts import contained_path, stable_digest
from component_method.workflow.json_io import write_json

from .planning import audit


def _library(path, kind):
    root = Path(path).resolve(strict=True)
    manifest = json.loads(contained_path(root, "manifest.json").read_bytes())
    if manifest.get("schema_version") not in (7, 8):
        raise ValueError("不支持的组件清单版本")
    if kind == "general" and (
        manifest.get("discovery_audit_status")
        in ("migration_direct_unreviewed", "task_blind_unreviewed")
        or manifest.get("review_status") == "not_run"
    ):
        raise ValueError("未审核的库不能作为普通参考库")
    bundles = {}
    for item in manifest["components"]:
        key = item["bundle_id"]
        if key in bundles or not re.fullmatch(r"[\w.-]+", key):
            raise ValueError("无效或重复的组件 ID")
        name = item["audit_file"]
        data = contained_path(root, name).read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if item.get("file_sha256", {}).get(name, sha) != sha:
            raise ValueError("组件审计摘要不匹配")
        bundles[key] = (sha, json.loads(data), item.get("language", "python"))
    return stable_digest([manifest, {k: v[0] for k, v in bundles.items()}]), bundles


def _card(key, sha, data):
    return {
        "bundle_id": key,
        "audit_sha256": sha,
        "summary": str(data.get("summary") or data.get("capability") or "")[:512],
        "limitations": str(data.get("limitations", []))[:256],
        "entrypoints": [
            str(e.get("qualified_name") or e.get("name") or "")[:128]
            for e in data.get("entrypoints", [])[:4]
            if isinstance(e, dict)
        ],
    }


def _anchors(data, units):
    for member in data.get("members", []):
        if not isinstance(member, dict):
            continue
        unit_id = member.get("unit_id")
        if not isinstance(unit_id, str):
            continue
        kind, _, name = unit_id.partition(":")
        if unit_id != "module" and not name:
            continue
        symbol = f"{member.get('file_id')}::{name}"
        if symbol not in units:
            continue
        expected = {"Module": "module", "ClassDef": "class"}.get(
            units[symbol]["kind"], "method" if "." in name else "function"
        )
        if kind == expected:
            yield symbol


def prepare_knowledge(config, scope, plan, run):
    if not isinstance(config, dict) or set(config) - {
        "retrieval_top_k",
        "reviewed_rules",
        "approved_migration",
        "general_library",
        "migration_library",
    }:
        raise ValueError("未知知识库配置")
    top_k = config.get("retrieval_top_k", 3)
    if type(top_k) is not int or not 0 <= top_k <= 10:
        raise ValueError("retrieval_top_k")
    refs, history, versions, rejected = {}, {}, {}, []
    approvals = config.get("approved_migration", {})
    for kind in ("general", "migration"):
        path = config.get(f"{kind}_library")
        if not path:
            continue
        folder = Path(path).resolve(strict=True)
        if folder.is_relative_to(run) or run.is_relative_to(folder):
            raise ValueError("组件库与迁移运行目录不能包含彼此")
        versions[kind], bundles = _library(folder, kind)
        for key, (sha, data, language) in bundles.items():
            if language != "python" or data.get("language", "python") != "python":
                continue
            card = _card(key, sha, data)
            if kind == "general":
                symbols = sorted(set(_anchors(data, scope["units"])))
                if (
                    not symbols
                    or data.get("protocol_status")
                    in ("unreviewed_migration", "unreviewed")
                    or data.get("review_status") == "not_run"
                ):
                    rejected.append(key)
                    continue
                refs[key] = dict(
                    card,
                    symbols=symbols,
                    contracts={k: scope["units"][k]["signature"] for k in symbols},
                )
            elif key in approvals:
                if approvals[key] != sha:
                    raise ValueError("审批与迁移组件版本不符")
                history[key] = card
    if set(approvals) != history.keys():
        raise ValueError("审批引用了不可用的迁移组件")
    for step in plan["milestones"]:
        units = {u["source_id"] for u in step.get("units", [])}
        step["common_ref_ids"] = sorted(
            k for k, c in refs.items() if units.intersection(c["symbols"])
        )
    return {
        "versions": versions,
        "reviewed_rules": config.get("reviewed_rules", []),
        "references": refs,
        "unbound": rejected,
        "history": history,
        "top_k": top_k,
    }


def _calls(path):
    if not path.is_file():
        return []
    try:
        tree = ast.parse(path.read_bytes())
    except (SyntaxError, ValueError):
        return []
    calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = ast.unparse(node.func)
        if re.fullmatch(r"[A-Za-z_]\w*(?:\.\w+)*", name):
            calls.append(name)
    return calls


def retrieve(source, selected, feedback, knowledge, hot):
    if not knowledge["top_k"] or [s["id"] for s in selected] == ["M0"]:
        return []
    paths = {p for step in selected for p in step["write_paths"]}
    calls = {c for p in paths for c in _calls(source / p)}
    layer = (feedback or {}).get("layer")
    diagnostic = (feedback or {}).get("diagnostic")
    ranked = []
    for rule in hot:
        if rule["old"] in calls:
            priority = 0 if layer and rule["repair_layer"] == layer else 1
            if diagnostic and diagnostic == rule.get("diagnostic"):
                priority = -1
            ranked.append(
                (
                    priority,
                    rule["old"],
                    {
                        "kind": "hot",
                        "old": rule["old"],
                        "new": rule["new"],
                        "origin": rule["milestone"],
                        **(
                            {"diagnostic": rule["diagnostic"]}
                            if rule.get("diagnostic")
                            else {}
                        ),
                    },
                )
            )
    for rule in knowledge.get("reviewed_rules", []):
        if rule["old"] in calls and not any(item["old"] == rule["old"] for item in hot):
            priority = 2 if layer and rule["repair_layer"] == layer else 3
            if diagnostic and diagnostic == rule.get("diagnostic"):
                priority = 1
            ranked.append((priority, rule["old"], dict(rule, kind="reviewed")))
    for key, card in knowledge["references"].items():
        symbols = [s for s in card["symbols"] if s.partition("::")[0] in paths]
        if symbols:
            ranked.append(
                (
                    2,
                    key,
                    dict(
                        card,
                        kind="general",
                        symbols=symbols[:8],
                        contracts={k: card["contracts"][k] for k in symbols[:8]},
                    ),
                )
            )
    tokens = {part for call in calls for part in call.split(".") if len(part) > 2}
    for key, card in knowledge["history"].items():
        words = set(
            re.findall(r"\w+", card["summary"] + " " + " ".join(card["entrypoints"]))
        )
        score = len(tokens & words)
        if score:
            ranked.append((4, -score, dict(card, kind="history")))
    ranked.sort(key=lambda row: (row[0], row[1], row[2].get("bundle_id", "")))
    return [row[2] for row in ranked[: knowledge["top_k"]]]


def learn(run, state, record, scope, phase, covered):
    """Only infer a single unambiguous call rename from a passing milestone."""
    hot = state["hot"]
    hashes = record["hashes"]
    hot[:] = [r for r in hot if hashes.get(r["path"]) == r["sha256"]]
    if (
        not record["report"].get("passed")
        or phase != "normal"
        or record["milestone"] == "M0"
        or not record["report"].get("executed")
    ):
        return
    source = run / record["snapshot"]
    changed = [
        p
        for p, h in hashes.items()
        if state["hashes"].get(p) != h and p.endswith(".py")
    ]
    if not changed:
        return
    gaps = audit(scope, source)["gaps"]
    blocked = {scope["units"][g["source_id"]]["path"] for g in gaps}
    original_root = run / state.get("learning_base", state["snapshot"])
    for path in changed:
        if path in blocked or path not in covered:
            continue
        before = _calls(original_root / path)
        after = _calls(source / path)
        if len(before) != len(after):
            continue
        changes = {(a, b) for a, b in zip(before, after, strict=True) if a != b}
        if len(changes) != 1:
            continue
        old, new = changes.pop()
        if old in after or new in before or old in state["conflicts"]:
            continue
        # Reject unrelated edits and reordered calls: the complete syntax tree
        # must match after the one proposed substitution (comments ignored).
        original = ast.parse((original_root / path).read_bytes())
        for node in ast.walk(original):
            if isinstance(node, ast.Call) and ast.unparse(node.func) == old:
                node.func = ast.parse(new, mode="eval").body
        if ast.dump(original) != ast.dump(ast.parse((source / path).read_bytes())):
            continue
        matching = [r for r in hot if r["old"] == old]
        if matching:
            if matching[0]["new"] != new:
                state["conflicts"].append(old)
                hot.remove(matching[0])
            continue
        hot.append(
            {
                "old": old,
                "new": new,
                "path": path,
                "sha256": hashes[path],
                "milestone": record["milestone"],
                "repair_layer": (state["feedback"] or {}).get("layer"),
                "diagnostic": (state["feedback"] or {}).get("diagnostic"),
                "evidence": record["folder"],
                "attempt": record["attempt"],
            }
        )


def project(root, state):
    # Checkpoint is authoritative. All exports are rebuildable on resume.
    write_json(
        root / "hot/rules.json",
        {"rules": state["hot"], "conflicts": state["conflicts"]},
    )
    if state["status"] == "verified_candidate" and state["hot"]:
        write_json(
            root / "review_candidates.json",
            {
                "status": "pending_review",
                "inputs": state["inputs"],
                "snapshot": stable_digest(state["hashes"]),
                "rules": state["hot"],
            },
        )
