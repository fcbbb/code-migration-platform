import hashlib
import json
import os
from pathlib import Path

import pytest

from component_method.workflow.json_io import load_json, write_json
from component_method.workspace.codemeepo import controller as cm
from component_method.workspace.codemeepo import knowledge


def library(root, *, migration=False):
    audit = root / "audit/component-001.json"
    data = {
        "members": [{"file_id": "a.py", "unit_id": "function:parse"}],
        "summary": "legacy migration",
        "language": "python",
    }
    if migration:
        data.update(protocol_status="unreviewed_migration", review_status="not_run")
    write_json(audit, data)
    sha = hashlib.sha256(audit.read_bytes()).hexdigest()
    write_json(
        root / "manifest.json",
        {
            "schema_version": 8,
            "components": [
                {
                    "bundle_id": "component-001",
                    "audit_file": "audit/component-001.json",
                    "language": "python",
                    "file_sha256": {"audit/component-001.json": sha},
                }
            ],
        },
    )
    return sha


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    run = tmp_path / "run"
    (run / "before").mkdir(parents=True)
    for name in ["a", "b"]:
        (run / f"before/{name}.py").write_text(
            "def legacy(x): return x\ndef modern(x): return x+1\ndef parse(x): return legacy(x)\n"
        )
    general = tmp_path / "shared/general"
    library(general)
    historical = tmp_path / "shared/migration"
    library(historical, migration=True)
    config = {
        "image": "sha256:" + "a" * 64,
        "build": ["python3", "-m", "compileall", "-q", "."],
        "unit": ["python3", "-c", "import a,b"],
        "brief": "upgrade",
        "smoke_tests": ["start"],
        "attempt_budget": 2,
        "parity_budget": 0,
        "knowledge": {
            "general_library": str(general),
            "migration_library": str(historical),
        },
    }
    cases = {"start": {"argv": ["python3", "-c", "import a,b"], "stdout": ""}}
    for name in ["a", "b"]:
        cases[name] = {
            "argv": ["python3", "-c", f"import {name};print({name}.parse(41))"],
            "stdout": "42\n",
            "covers": [name + ".py"],
        }
    monkeypatch.setattr(
        cm,
        "validate",
        lambda s, p, c, g: {
            "passed": True,
            "executed": g,
            "layer": "oracle",
            "failed": [],
        },
    )
    return run, config, cases


def translate(folder, image, steps, feedback):
    if steps[0]["id"] != "M0":
        path = folder / "source" / steps[0]["write_paths"][0]
        path.write_text(
            path.read_text().replace("return legacy(x)", "return modern(x)")
        )


def test_refs_hot_reuse_and_resume(pilot, monkeypatch):
    run, cfg, cases = pilot
    monkeypatch.setattr(cm, "_translate", translate)
    state = cm.run_auto(*pilot)
    assert state["status"] == "verified_candidate"
    root = run / "codemeepo"
    refs = load_json(root / "common_refs.json")
    assert refs["references"]["component-001"]["symbols"] == ["a.py::parse"]
    assert not refs["history"]
    assert load_json(root / "plan.json")["milestones"][1]["common_ref_ids"] == [
        "component-001"
    ]
    hits = [
        load_json(run / r["folder"] / "retrieval.json") for r in state["history"][:-1]
    ]
    assert hits[0] == [] and hits[1][0]["kind"] == "general"
    assert hits[2] == [
        {"kind": "hot", "old": "legacy", "new": "modern", "origin": "M1"}
    ]
    assert len(state["hot"]) == 1
    assert load_json(root / "review_candidates.json")["status"] == "pending_review"
    assert cm.run_auto(run, cfg, cases, resume=True) == state
    manifest = Path(cfg["knowledge"]["general_library"]) / "manifest.json"
    write_json(manifest, dict(load_json(manifest), source_commit="changed"))
    with pytest.raises(ValueError, match="变化"):
        cm.run_auto(*pilot, resume=True)


def test_approved_migration_and_top_k(pilot, monkeypatch):
    run, cfg, _ = pilot
    options = cfg["knowledge"]
    sha = library(Path(options["migration_library"]), migration=True)
    options.update(approved_migration={"component-001": sha}, retrieval_top_k=1)
    del options["general_library"]
    monkeypatch.setattr(cm, "_translate", translate)
    state = cm.run_auto(*pilot)
    for record, kind in zip(state["history"][1:3], ["history", "hot"], strict=True):
        hits = load_json(run / record["folder"] / "retrieval.json")
        assert len(hits) == 1 and hits[0]["kind"] == kind


def test_failed_attempt_does_not_distill(pilot, monkeypatch):
    run, config, _ = pilot
    config.update(skip_on_give_up=False)
    monkeypatch.setattr(cm, "_translate", translate)
    monkeypatch.setattr(
        cm,
        "validate",
        lambda s, p, c, g: {
            "passed": len(g) == 1,
            "executed": g,
            "failed": g[1:],
            "layer": "oracle",
        },
    )
    state = cm.run_auto(*pilot)
    assert state["status"] == "failed" and not state["hot"]
    assert not (run / "codemeepo/review_candidates.json").exists()


def test_parity_failure_prevents_export(pilot, monkeypatch):
    run, _, _ = pilot

    def broken(folder, image, steps, feedback):
        translate(folder, image, steps, feedback)
        if steps[0]["id"] == "M2":
            (folder / "source/b.py").write_text("pass\n")

    monkeypatch.setattr(cm, "_translate", broken)
    state = cm.run_auto(*pilot)
    assert state["status"] == "failed" and len(state["hot"]) == 1
    assert not (run / "codemeepo/review_candidates.json").exists()


def test_tampered_library_blocked(pilot):
    _, cfg, _ = pilot
    audit = Path(cfg["knowledge"]["migration_library"]) / "audit/component-001.json"
    write_json(audit, {})
    with pytest.raises(ValueError, match="摘要"):
        cm.run_auto(*pilot)


def test_reference_reaches_agent_without_oracle(pilot, monkeypatch):
    prompts = []

    def agent(folder, lib, spec):
        prompts.append(json.loads(spec["instructions"]))
        translate(folder, None, prompts[-1]["milestones"], None)

    from contextlib import nullcontext

    monkeypatch.setattr(
        cm.evidence, "metered", lambda row: nullcontext(("mock", "mock"))
    )
    monkeypatch.setattr(cm.migration, "_agent", agent)
    cm.run_auto(*pilot)
    assert prompts[2]["reference_data_only"][0]["kind"] == "hot"
    assert "42" not in json.dumps(prompts[2])


def test_conflict_and_invalidation(tmp_path):
    state = {
        "hot": [],
        "conflicts": [],
        "snapshot": "before",
        "hashes": {},
        "feedback": {"layer": "unit"},
    }
    for i, new in enumerate(["modern", "other"]):
        name = f"{i}.py"
        src = tmp_path / state["snapshot"]
        src.mkdir(exist_ok=True)
        (src / name).write_text("legacy()")
        dest = tmp_path / str(i)
        dest.mkdir()
        (dest / name).write_text(new + "()")
        record = {
            "hashes": {**state["hashes"], name: str(i)},
            "milestone": f"M{i + 1}",
            "snapshot": str(i),
            "attempt": 2,
            "folder": "test",
            "report": {"executed": ["A"], "passed": True},
        }
        knowledge.learn(tmp_path, state, record, {"units": {}}, "normal", {name})
        if i == 0:
            assert state["hot"][0]["repair_layer"] == "unit"
        state.update(hashes=record["hashes"], snapshot=str(i))
    assert not state["hot"] and state["conflicts"] == ["legacy"]


@pytest.mark.skipif(
    not os.getenv("PILOT_TEST_IMAGE"), reason="requires local Python Docker image ID"
)
def test_hot_in_real_checks(pilot, monkeypatch):
    from component_method.workspace.codemeepo.checks import validate

    run, cfg, _ = pilot
    cfg["image"] = os.environ["PILOT_TEST_IMAGE"]
    monkeypatch.setattr(cm, "validate", validate)
    monkeypatch.setattr(cm, "_translate", translate)
    state = cm.run_auto(*pilot)
    assert state["status"] == "verified_candidate"
    assert (
        load_json(run / state["history"][2]["folder"] / "retrieval.json")[0]["kind"]
        == "hot"
    )


def test_repair_invalidates_stale_evidence(tmp_path):
    state = {"hot": [{"path": "module.py", "sha256": "previous"}]}
    record = {"hashes": {"module.py": "repaired"}, "report": {"passed": True}}
    knowledge.learn(tmp_path, state, record, {}, "parity", set())
    assert state["hot"] == []


def test_empty_libraries_and_unrelated_edits(pilot, monkeypatch):
    run, cfg, _ = pilot
    cfg["knowledge"] = {}

    def mixed(folder, image, steps, feedback):
        translate(folder, image, steps, feedback)
        if steps[0]["id"] == "M1":
            with (folder / "source/a.py").open("a") as stream:
                stream.write("extra = 1\n")

    monkeypatch.setattr(cm, "_translate", mixed)
    state = cm.run_auto(*pilot)
    assert [rule["milestone"] for rule in state["hot"]] == ["M2"]
    assert load_json(run / state["history"][2]["folder"] / "retrieval.json") == []


def test_bound_example_pinned_for_resume(pilot, monkeypatch):
    run, cfg, _ = pilot
    cfg["semantic_review"] = True

    def respond(role, instructions, payload):
        if role == "Analyzer":
            return {"analysis": "local modules"}
        if role == "Reference author":
            assert "a.py::parse" in payload["references"]["component-001"]["contracts"]
            return {"component-001": "modern(x)"}
        if role == "Planner":
            return {s["id"]: "keep interface" for s in payload["steps"]}
        return {
            k: {"status": "implemented", "evidence": "calls updated"}
            for k in payload["ids"]
        }

    monkeypatch.setattr(cm.review, "ask", respond)
    monkeypatch.setattr(cm, "_translate", translate)
    state = cm.run_auto(*pilot)
    assert (
        load_json(run / state["history"][1]["folder"] / "retrieval.json")[0]["pattern"]
        == "modern(x)"
    )
    monkeypatch.setattr(cm.review, "ask", lambda *args: pytest.fail("regenerated plan"))
    assert cm.run_auto(*pilot, resume=True) == state


def test_diagnostics_rank_repair_cards_without_leaking_trace(tmp_path, monkeypatch):
    from component_method.languages.contracts import ProcessResult
    from component_method.workspace.codemeepo import checks

    results = iter(
        [ProcessResult(0, "", ""), ProcessResult(1, "", "TypeError: private-assertion")]
    )
    monkeypatch.setattr(checks, "observe", lambda *a: next(results))
    feedback = checks.validate(
        tmp_path, {"image": "test", "build": ["build"], "unit": ["unit"]}, {}, []
    )
    assert feedback["diagnostic"] == "TypeError" and "private-assertion" not in str(
        feedback
    )
    (tmp_path / "x.py").write_text("alpha(); beta()")
    cards = [
        {
            "old": name,
            "new": "new",
            "milestone": "M1",
            "repair_layer": "unit",
            "diagnostic": tag,
        }
        for name, tag in [("alpha", "KeyError"), ("beta", "TypeError")]
    ]
    context = {"references": {}, "history": {}, "top_k": 1}
    hits = knowledge.retrieve(
        tmp_path, [{"id": "M2", "write_paths": ["x.py"]}], feedback, context, cards
    )
    assert hits[0]["old"] == "beta"
