"""Bounded, serial CodeMeepo loop for trusted fixed plans and CLI oracles."""

import hashlib
import json
import os
import re
from pathlib import Path
from uuid import uuid4

from filelock import FileLock

from component_method.workflow.json_io import load_json, write_json

from .. import migration
from ..corpus import digest
from .checks import validate


def _check_inputs(plan, cases):
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", plan["image"]):
        raise ValueError("需要固定 Docker 镜像 ID")
    for field, default in [("attempt_budget", 3), ("final_repair_budget", 2)]:
        n = plan.get(field, default)
        if type(n) is not int or not (int(field == "attempt_budget") <= n <= 20):
            raise ValueError(field)
    if type(plan.get("skip_on_give_up", True)) is not bool:
        raise ValueError("skip_on_give_up")
    steps = plan["milestones"]
    if not steps or steps[0]["id"] != "M0" or not cases:
        raise ValueError("需要 M0 和非空 Oracle")
    seen, tests = set(), set()
    for step in steps:
        key = step["id"]
        if (
            not re.fullmatch(r"M[0-9]+", key)
            or key in seen
            or not step["instructions"].strip()
        ):
            raise ValueError("里程碑 ID 或指令无效")
        if not step["write_paths"] or not step["introduced_tests"]:
            raise ValueError("写集合与门禁均不能为空")
        for field in ("write_paths", "introduced_tests"):
            if not isinstance(step[field], list) or not all(
                isinstance(x, str) for x in step[field]
            ):
                raise ValueError(field)
        for name in step["write_paths"]:
            path = Path(name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or name != path.as_posix()
                or name == "."
            ):
                raise ValueError("非法写路径")
        seen.add(key)
        tests.update(step["introduced_tests"])
    if tests != set(cases):
        raise ValueError("计划与 Oracle ID 不一致")
    for key, case in cases.items():
        if (
            not re.fullmatch(r"[\w.-]+", key)
            or not isinstance(case["stdout"], str)
            or not isinstance(case.get("stderr", ""), str)
            or type(case.get("exit", 0)) is not int
        ):
            raise ValueError("Oracle ID 或输出无效")
    for argv in [plan["build"], plan["unit"], *(c["argv"] for c in cases.values())]:
        if (
            not isinstance(argv, list)
            or not argv
            or not all(isinstance(x, str) for x in argv)
            or not argv[0]
        ):
            raise ValueError("需要非空 argv")


def _save(root, state):
    write_json(root / "state.json", state)


def _translate(folder, image, steps, feedback):
    public = [
        {k: step[k] for k in ("id", "instructions", "write_paths", "introduced_tests")}
        for step in steps
    ]
    prompt = {
        "milestones": public,
        "previous_check": feedback,
        "constraint": "Only edit listed write_paths. Preserve existing tests and earlier behavior.",
    }
    migration._agent(
        folder,
        None,
        {
            "backend": "docker",
            "image": image,
            "instructions": json.dumps(prompt, ensure_ascii=False),
        },
    )


def run_pilot(run: Path, plan: dict, cases: dict, *, resume=False):
    """Use a dedicated run/before snapshot. Return a candidate, never a published result."""
    _check_inputs(plan, cases)
    if not os.getuid() or not os.getgid():
        raise RuntimeError("请使用非 root 用户和用户组")
    run = run.resolve(strict=True)
    root = run / "codemeepo"
    root.mkdir(exist_ok=True)
    with FileLock(str(run / "migration.lock"), timeout=0):
        baseline = digest(run / "before")
        if not baseline:
            raise ValueError("缺少源码")
        inputs = json.dumps([1, baseline, plan, cases], sort_keys=True).encode()
        fingerprint = hashlib.sha256(inputs).hexdigest()
        if resume:
            state = load_json(root / "state.json")
            if state["inputs"] != fingerprint:
                raise ValueError("源、计划或 Oracle 已变化")
        else:
            if (root / "state.json").exists():
                raise FileExistsError("已有运行，请显式续跑")
            state = {
                "inputs": fingerprint,
                "status": "running",
                "index": 0,
                "attempt": 0,
                "snapshot": "before",
                "hashes": baseline,
                "candidate": None,
                "phase": "normal",
                "skipped": [],
                "deferred": [],
                "history": [],
                "feedback": None,
            }
            write_json(root / "plan.json", plan)
            _save(root, state)
        repair_base = state["history"][-1] if state["attempt"] else None
        for slot in [state, state["candidate"], repair_base]:
            if slot and digest(run / slot["snapshot"]) != slot["hashes"]:
                raise ValueError("检查点内容已变化")
        while state["status"] == "running":
            _advance(run, root, state, plan, cases)
            _save(root, state)
        return state


def _advance(run, root, state, plan, cases):
    steps = plan["milestones"]
    phase = state["phase"]
    index = state["index"]
    if phase == "normal":
        selected = [steps[index]]
        gate = list(
            dict.fromkeys(
                t
                for step in steps[: index + 1]
                for t in step["introduced_tests"]
                if t not in state["deferred"] or t in steps[index]["introduced_tests"]
            )
        )
    else:
        selected = [steps[i] for i in state["skipped"]] if phase == "retry" else steps
        gate = sorted(cases)
    label = selected[0]["id"] if phase == "normal" else phase
    if not state["candidate"]:
        folder = root / "attempts" / uuid4().hex
        folder.mkdir(parents=True)
        # The first final check must run without further edits.
        if phase == "final" and not state["attempt"]:
            source = run / state["snapshot"]
        else:
            source = folder / "source"
            previous = state["history"][-1] if state["attempt"] else state
            migration._copy(run / previous["snapshot"], source)
            _translate(folder, plan["image"], selected, state["feedback"])
        hashes = digest(source)
        allowed = {p for step in selected for p in step["write_paths"]}
        changed = {
            p
            for p in hashes.keys() | state["hashes"].keys()
            if hashes.get(p) != state["hashes"].get(p)
        }
        if not hashes or changed - allowed:
            raise ValueError("空候选或超出里程碑写集合")
        state["candidate"] = {
            "snapshot": str(source.relative_to(run)),
            "hashes": hashes,
            "folder": str(folder.relative_to(run)),
        }
        _save(
            root, state
        )  # A crashed validator resumes here, without another translation.
    candidate = state["candidate"]
    report = validate(run / candidate["snapshot"], plan, cases, gate)
    state["attempt"] += 1
    record = dict(candidate, milestone=label, attempt=state["attempt"], report=report)
    write_json(run / candidate["folder"] / "report.json", report)
    state["history"].append(record)
    state["candidate"] = None
    if report["passed"]:
        state.update(snapshot=candidate["snapshot"], hashes=candidate["hashes"])
        state["deferred"] = [t for t in state["deferred"] if t not in gate]
        if phase == "final":
            state["status"] = (
                "verified_candidate"
                if state["hashes"] != digest(run / "before")
                else "unchanged"
            )
            return
    else:
        budget = (
            1 + plan.get("final_repair_budget", 2)
            if phase == "final"
            else plan.get("attempt_budget", 3)
        )
        if state["attempt"] < budget:
            state["feedback"] = report
            return
        if phase == "final" or index == 0 or not plan.get("skip_on_give_up", True):
            state["status"] = "failed"
            return
        if phase == "normal":
            state["skipped"].append(index)
            protected = {
                t
                for entry in state["history"]
                if entry["report"]["passed"]
                for t in entry["report"]["executed"]
            }
            # Rollback discards even passing new behavior; keep every new obligation.
            state["deferred"] = sorted(set(state["deferred"]).union(gate) - protected)
    state.update(attempt=0, feedback=None)
    if phase == "normal":
        state["index"] += 1
        if state["index"] == len(steps):
            state["phase"] = "retry" if state["skipped"] else "final"
    elif phase == "retry":
        state["phase"] = "final"
