"""Workspace adapter for operator-provisioned CodeMeepo jobs."""

import os
import re
import sys
from uuid import uuid4

from filelock import FileLock

from component_method.languages.contracts import stable_digest
from component_method.workflow.json_io import load_json, write_json

from .. import migration
from ..corpus import digest, record_case
from .checks import validate
from .controller import run_auto
from .evidence import manifest
from .experience import resolve
from .planning import audit
from .unit import pytest_command


def _profile(ws, ref, scenario, project, *, for_validation=False):
    if not isinstance(ref, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", ref):
        raise ValueError("需要有效的 CodeMeepo config_ref")
    path = ws.path(".agent", "codemeepo", ref + ".json")
    if not path.is_file():
        raise ValueError("找不到 CodeMeepo 配置")
    data = load_json(path)
    if (data["scenario"], data["project"]) != (scenario, project):
        raise ValueError("配置与场景或项目不匹配")
    if "source_digest" in data or "approved_sha256" in data:
        source_hash = data.get("source_digest")
        if not isinstance(source_hash, str) or not re.fullmatch(
            "[0-9a-f]{64}", source_hash
        ):
            raise ValueError("Oracle 缺少有效源摘要")
        approval = data.pop("approved_sha256", None)
        if stable_digest(data) != approval or path.stat().st_mode & 0o222:
            raise ValueError("Oracle 未锁定或审核摘要已变化")
    elif for_validation:
        raise ValueError("未经审批的实验配置不能正式复验")
    fingerprint = stable_digest(data)
    config = data["config"]
    if "oracle_trace" in config:
        trace = config["oracle_trace"]
        draft_id = trace["draft_id"]
        if not re.fullmatch("[0-9a-f]{32}", draft_id):
            raise ValueError("无效草稿 ID")
        root = ws.path(".agent", "oracle-drafts", draft_id, "codemeepo")
        if not root.is_dir() or manifest(root) != trace["invocations"]:
            raise ValueError("Oracle 草拟证据缺失或已变化")
    if "source_digest" in data and pytest_command(config["unit"]):
        ids = config.get("unit_ids")
        if (
            not isinstance(ids, list)
            or not ids
            or not all(isinstance(v, str) and v for v in ids)
            or len(set(ids)) != len(ids)
        ):
            raise ValueError("正式 pytest 验收需要重新录制非空且唯一的 unit_ids")
    options = config.get("knowledge", {})
    if "reviewed_rules" in options:
        raise ValueError("请使用已审核的 experience_versions")
    if "experience_versions" in options and not for_validation:
        options["reviewed_rules"] = resolve(
            ws, scenario, options.pop("experience_versions")
        )
    for kind in ("general", "migration"):
        options = config.get("knowledge", {})
        key = kind + "_library"
        if key in options:
            parts = options[key].split("/")
            if (
                len(parts) != 5
                or parts[:2] != ["libraries", kind]
                or parts[3] != "versions"
            ):
                raise ValueError("组件库必须指向工作区内固定版本")
            options[key] = str(ws.path(*parts))
    return config, data["cases"], fingerprint, data.get("source_digest")


def _progress(run_id, event):
    print(f"[codemeepo] run_id={run_id} {event}", file=sys.stderr, flush=True)


def execute(ws, scenario, task, *, project, config_ref, resume_run_id=None):
    if project is None:
        raise ValueError("CodeMeepo 需要明确的项目")
    if resume_run_id is not None and not re.fullmatch("[a-f0-9]{32}", resume_run_id):
        raise ValueError("无效运行 ID")
    source = ws.project(project)
    config, cases, profile_hash, source_hash = _profile(
        ws, config_ref, scenario, project
    )
    run_id = resume_run_id or uuid4().hex
    run = ws.path(".agent", "tasks", run_id)
    report = ws.path("reports", "migrations", scenario, task, run_id)
    output = ws.path("results", "migrations", scenario, task, run_id)
    identity = {
        "scenario": scenario,
        "task": task,
        "run_id": run_id,
        "project": project,
        "mode": "codemeepo",
        "config_ref": config_ref,
        "delivery_mode": "verified" if source_hash else "experimental",
    }
    spec = dict(
        identity, profile_hash=profile_hash, backend="docker", image=config["image"]
    )
    if not resume_run_id:
        run.mkdir(parents=True)
    elif not run.is_dir():
        raise ValueError("运行不存在")
    with FileLock(str(run / "delivery.lock"), timeout=0):
        if resume_run_id:
            if load_json(run / "task.json") != spec:
                raise ValueError("运行或配置不匹配")
            if (report / "run.json").exists() and load_json(report / "run.json").get(
                "result"
            ):
                raise ValueError("已完成，请使用复验")
        else:
            write_json(run / "task.json", spec)

        def save(status, **fields):
            result = dict(identity, status=status, **fields)
            write_json(report / "run.json", result)
            write_json(run / "status.json", result)
            return result

        _progress(run_id, "preparing")
        save("running", phase="preparing")
        try:
            before = run / "before"
            if not before.exists():
                tmp = run / uuid4().hex
                migration._snapshot(ws, source, tmp)
                tmp.rename(before)

            if source_hash and stable_digest(digest(before)) != source_hash:
                raise ValueError("源项目与批准的 Oracle 快照不一致")
            write_json(
                run / "oracle_manifest.json",
                {
                    "profile_hash": profile_hash,
                    "source_digest": source_hash,
                    "tests": {
                        key: {
                            "covers": case.get("covers", []),
                            "symbols": case.get("symbols", []),
                            "origin": case.get("origin", "contract"),
                        }
                        for key, case in cases.items()
                    },
                },
            )

            def progress(event):
                save("running", **event)
                _progress(run_id, " ".join(f"{k}={v}" for k, v in event.items()))

            root = run / "codemeepo"
            state = run_auto(
                run,
                config,
                cases,
                resume=(root / "state.json").exists(),
                progress=progress,
            )
            for name in ("skips.json", "report.json"):
                write_json(report / name, load_json(root / name))
            summary = {
                "oracle_trace": config.get("oracle_trace"),
                "attempts": len(state["history"]),
                "unit_kind": "pytest" if pytest_command(config["unit"]) else "command",
                "parity_round": state["parity_round"],
                "hot_rules": len(state.get("hot", [])),
                "skipped": len(state["skipped"]),
            }
            if (root / "parity.json").is_file():
                parity = load_json(root / "parity.json")
                write_json(report / "parity.json", parity)
                summary.update(
                    gaps=len(parity["gaps"]), parity_complete=parity["complete"]
                )
            if state["status"] != "verified_candidate":
                return save(
                    "failed", reason=state.get("reason", state["status"]), **summary
                )
            parity = load_json(root / "parity.json")
            if (
                not parity["complete"]
                or parity["snapshot"] != state["hashes"]
                or state["deferred"]
            ):
                raise ValueError("终验与对齐证据不完整")
            if not source_hash:
                return save("experimental_complete", **summary)
            before_hashes = digest(before)
            if stable_digest(before_hashes) != source_hash:
                raise ValueError("交付前源快照已变化")
            scope = load_json(root / "scope.json")
            snapshot = {
                "before": before_hashes,
                "after": state["hashes"],
                "scope": stable_digest(scope),
                "parity": stable_digest(parity),
                "image": config["image"],
            }
            write_json(run / "snapshot.json", snapshot)
            if not output.exists():
                output.parent.mkdir(parents=True, exist_ok=True)
                stage = run / uuid4().hex
                migration._copy(run / state["snapshot"], stage)
                if digest(stage) != state["hashes"]:
                    raise ValueError("发布副本与验证快照不一致")
                stage.rename(output)
            if digest(output) != state["hashes"]:
                raise ValueError("结果已变化，不覆盖")
            evidence = dict(
                identity,
                status="passed",
                check_id="final",
                report=state["history"][-1]["report"],
            )
            write_json(report / "checks/final/report.json", evidence)
            record_case(ws, spec, evidence, snapshot)
            return save(
                "passed",
                result=str(output.relative_to(ws.root)),
                latest_check="final",
                case_id=run_id,
                **summary,
            )
        except Exception as exc:
            save("failed", reason=type(exc).__name__)
            raise


def revalidate(ws, scenario, task, run_id, *, image, command):
    if image is not None or command is not None:
        raise ValueError("CodeMeepo 复验不允许替换命令或镜像")
    if not os.getuid() or not os.getgid():
        raise RuntimeError("请使用非 root 用户和用户组")
    run = ws.path(".agent", "tasks", run_id)
    report = ws.path("reports", "migrations", scenario, task, run_id)
    output = ws.path("results", "migrations", scenario, task, run_id)
    with FileLock(str(run / "delivery.lock"), timeout=0):
        spec = load_json(run / "task.json")
        result = load_json(report / "run.json")
        if (spec["scenario"], spec["task"], spec["run_id"]) != (
            scenario,
            task,
            run_id,
        ) or not result.get("result"):
            raise ValueError("没有对应的已发布结果")
        config, cases, profile_hash, source_hash = _profile(
            ws, spec["config_ref"], scenario, spec["project"], for_validation=True
        )
        snapshot = load_json(run / "snapshot.json")
        scope = load_json(run / "codemeepo/scope.json")
        if (
            source_hash != stable_digest(snapshot["before"])
            or profile_hash != spec["profile_hash"]
            or stable_digest(scope) != snapshot["scope"]
            or digest(output) != snapshot["after"]
        ):
            raise ValueError("配置、范围或结果已变化，不能复验")
        if config.get("semantic_review"):
            evidence = load_json(report / "parity.json")
            if (
                stable_digest(evidence) != snapshot.get("parity")
                or not evidence.get("complete")
                or evidence.get("kind") != "structural+semantic"
                or evidence.get("snapshot") != snapshot["after"]
            ):
                raise ValueError("缺少同一交付快照的语义审计证据")
        check_id = uuid4().hex
        copy = run / "checks" / check_id / "source"
        migration._copy(output, copy)
        if digest(copy) != snapshot["after"]:
            raise ValueError("复验副本已变化")
        checks = validate(copy, config, cases, sorted(cases))
        parity = audit(scope, copy)
        passed = (
            checks["passed"]
            and parity["complete"]
            and parity["snapshot"] == snapshot["after"]
        )
        result.update(
            status="passed" if passed else "failed",
            latest_check=check_id,
            parity_complete=parity["complete"],
            gaps=len(parity["gaps"]),
        )
        case = ws.path(".agent", "corpus", "migrations", scenario, run_id)
        if case.exists():
            if passed and (
                digest(case / "before") != snapshot["before"]
                or digest(case / "after") != snapshot["after"]
            ):
                raise ValueError("已收录的案例内容发生变化")
            write_json(
                ws.path(
                    ".agent",
                    "corpus",
                    "migrations",
                    scenario,
                    run_id,
                    "validation.json",
                ),
                dict(result, check_id=check_id, report=checks),
            )
        write_json(
            report / "checks" / check_id / "report.json",
            dict(result, report=checks, parity=parity),
        )
        write_json(report / "run.json", result)
        write_json(run / "status.json", result)
        return result
