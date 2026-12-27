"""Human-gated publication of content-addressed API rename cards, not source trees."""

import argparse
import json
import re
from pathlib import Path

from filelock import FileLock

from component_method.languages.contracts import stable_digest
from component_method.workflow.json_io import load_json, write_json

from .. import WorkspaceContext
from ..corpus import digest, verified
from ..shared import shared_store
from .checks import DIAGNOSTICS


def _rules(data):
    rules = {}
    for rule in data:
        old, new = rule["old"], rule["new"]
        layer = rule.get("repair_layer")
        if (
            not all(re.fullmatch(r"[a-zA-Z_]\w*(?:\.\w+)*", s) for s in (old, new))
            or old == new
            or rule.get("diagnostic") not in (None, *DIAGNOSTICS)
            or layer not in (None, "oracle", "unit", "build")
        ):
            raise ValueError("无效经验规则")
        if old in rules and rules[old]["new"] != new:
            raise ValueError("经验版本存在冲突")
        rules[old] = {"old": old, "new": new, "repair_layer": layer}
        if rule.get("diagnostic"):
            rules[old]["diagnostic"] = rule["diagnostic"]
    if not rules:
        raise ValueError("无可发布规则")
    return [rules[k] for k in sorted(rules)]


def _location(store, scenario, version):
    if not re.fullmatch("[a-f0-9]{64}", version):
        raise ValueError("无效经验版本")
    return store.path(".agent", "codemeepo-experience", scenario, version + ".json")


def resolve(ws, scenario, refs):
    if not isinstance(refs, list) or not refs:
        raise ValueError("experience_versions 需要非空版本列表")
    cards = []
    for ref in refs:
        shared = ref.startswith("shared:")
        store = shared_store() if shared else ws
        if not store:
            raise ValueError("共享经验库不存在")
        version = ref.removeprefix("shared:")
        pack = load_json(_location(store, scenario, version))
        if (
            stable_digest(pack) != version
            or pack["scenario"] != scenario
            or pack["schema"] != "python-api-v1"
        ):
            raise ValueError("经验包版本或场景不一致")
        cards.extend(pack["rules"])
    return _rules(cards)


def publish(ws, run_id, *, approval=None, shared=False):
    if not re.fullmatch("[a-f0-9]{32}", run_id):
        raise ValueError("无效运行 ID")
    base = (".agent", "tasks", run_id)
    with FileLock(str(ws.path(*base, "delivery.lock")), timeout=0):
        spec = load_json(ws.path(*base, "task.json"))
        scenario, task = spec["scenario"], spec["task"]
        report = ("reports", "migrations", scenario, task, run_id)
        status = load_json(ws.path(*report, "run.json"))
        if (
            spec.get("mode") != "codemeepo"
            or spec.get("delivery_mode") != "verified"
            or status["status"] != "passed"
            or not verified(ws.path(".agent", "corpus", "migrations", scenario, run_id))
        ):
            raise ValueError("只允许已通过终验的案例")
        snapshot = load_json(ws.path(*base, "snapshot.json"))
        parity = load_json(ws.path(*report, "parity.json"))
        candidate = load_json(ws.path(*base, "codemeepo", "review_candidates.json"))
        state = load_json(ws.path(*base, "codemeepo", "state.json"))
        hashes = digest(ws.path("results", "migrations", scenario, task, run_id))
        if (
            stable_digest(parity) != snapshot["parity"]
            or not parity["complete"]
            or parity["snapshot"] != hashes
            or snapshot["after"] != hashes
            or candidate["snapshot"] != stable_digest(hashes)
            or candidate["inputs"] != state["inputs"]
            or candidate["rules"] != state["hot"]
            or state["status"] != "verified_candidate"
        ):
            raise ValueError("候选与交付证据不一致")
        passed = {
            row["folder"]
            for row in state["history"]
            if row["report"]["passed"] and row["report"].get("executed")
        }
        for rule in candidate["rules"]:
            if (
                rule["evidence"] not in passed
                or hashes.get(rule["path"]) != rule["sha256"]
                or rule["old"] in state["conflicts"]
            ):
                raise ValueError("经验缺少有效验证依据")
        pack = {
            "schema": "python-api-v1",
            "scenario": scenario,
            "rules": _rules(candidate["rules"]),
        }
        version = stable_digest(pack)
        token = stable_digest([run_id, candidate, version, shared])
        if approval is None:
            return {"preview": pack, "approval": token, "shared": shared}
        if approval != token:
            raise ValueError("审核摘要或共享目标不一致")
        target = shared_store(create=True) if shared else ws
        path = _location(target, scenario, version)
        path.parent.mkdir(parents=True, exist_ok=True)
        with FileLock(str(path) + ".lock", timeout=5):
            if path.exists():
                if load_json(path) != pack:
                    raise ValueError("已有版本内容不一致")
            else:
                write_json(path, pack)
                path.chmod(0o400)
        ref = ("shared:" if shared else "") + version
        receipt = {"version": ref, "approval": token}
        write_json(
            ws.path(
                *base,
                "codemeepo",
                "shared-receipt.json" if shared else "local-receipt.json",
            ),
            receipt,
        )
        return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--approve")
    parser.add_argument("--shared", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            publish(
                WorkspaceContext(args.workspace),
                args.run_id,
                approval=args.approve,
                shared=args.shared,
            ),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
