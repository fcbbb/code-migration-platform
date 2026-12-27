import os

import pytest

from component_method.workflow.json_io import load_json
from component_method.workspace.codemeepo import controller as cm


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    run = tmp_path / "run"
    (run / "before").mkdir(parents=True)
    (run / "before/main.py").write_text('print("old")\n')
    plan = {
        "image": "sha256:" + "a" * 64,
        "build": ["python3", "-m", "py_compile", "main.py"],
        "unit": ["python3", "-c", "import main"],
        "attempt_budget": 1,
        "final_repair_budget": 0,
        "milestones": [
            {
                "id": f"M{i}",
                "instructions": "upgrade",
                "write_paths": ["main.py"],
                "introduced_tests": list(ids),
            }
            for i, ids in enumerate(["A", "B", "BC", "D"])
        ],
    }
    cases = {
        key: {"argv": ["python3", "main.py", key], "stdout": key + "\n"}
        for key in "ABCD"
    }

    def translate(folder, image, steps, feedback):
        with (folder / "source/main.py").open("a") as f:
            f.write("# " + ",".join(s["id"] for s in steps) + "\n")

    monkeypatch.setattr(cm, "_translate", translate)
    return run, plan, cases


def verdict(gate, failures=()):
    return {
        "passed": not failures,
        "executed": gate,
        "gate": gate,
        "failed": list(failures),
        "layer": "oracle",
    }


def test_skip_preserves_old_gates_and_retries_once(pilot, monkeypatch):
    gates = []

    def check(source, plan, cases, gate):
        gates.append("".join(gate))
        if len(gates) == 4:
            assert "M2" not in (source / "main.py").read_text()
        return verdict(gate, "AC" if len(gates) == 3 else "")

    monkeypatch.setattr(cm, "validate", check)
    state = cm.run_pilot(*pilot)
    assert gates == ["A", "AB", "ABC", "ABD", "ABCD", "ABCD"]
    assert (
        state["status"] == "verified_candidate"
        and state["skipped"] == [2]
        and not state["deferred"]
    )
    assert cm.run_pilot(*pilot, resume=True) == state
    assert len(gates) == 6
    assert (pilot[0] / "before/main.py").read_text() == 'print("old")\n'


def test_interrupted_validator_and_repair(pilot, monkeypatch):
    run, plan, cases = pilot
    plan["attempt_budget"] = 2
    calls = []

    def check(source, plan, cases, gate):
        calls.append(source)
        if len(calls) == 1:
            raise TimeoutError
        return verdict(gate, "A" if len(calls) == 2 else "")

    monkeypatch.setattr(cm, "validate", check)
    with pytest.raises(TimeoutError):
        cm.run_pilot(*pilot)
    with pytest.raises(ValueError, match="变化"):
        cm.run_pilot(
            run, plan, dict(cases, A=dict(cases["A"], stdout="other")), resume=True
        )
    state = cm.run_pilot(*pilot, resume=True)
    assert calls[0] == calls[1] != calls[2]
    assert (calls[2] / "main.py").read_text().count("M0") == 2
    assert state["history"][1]["attempt"] == 2
    assert state["status"] == "verified_candidate"


def test_failed_recovery_cannot_greenwash_final(pilot, monkeypatch):
    monkeypatch.setattr(
        cm, "validate", lambda s, p, c, g: verdict(g, "C" if "C" in g else "")
    )
    state = cm.run_pilot(*pilot)
    assert state["status"] == "failed" and state["deferred"] == ["C"]
    assert [r["milestone"] for r in state["history"]] == [
        "M0",
        "M1",
        "M2",
        "M3",
        "retry",
        "final",
    ]


def test_reject_empty_and_out_of_scope(pilot, monkeypatch):
    run, plan, _cases = pilot
    with pytest.raises(ValueError):
        cm.run_pilot(run, plan, {})
    monkeypatch.setattr(
        cm, "_translate", lambda folder, *args: (folder / "source/unlisted").touch()
    )
    with pytest.raises(ValueError, match="写集合"):
        cm.run_pilot(*pilot)
    assert not load_json(run / "codemeepo/state.json")["history"]


@pytest.mark.skipif(
    not os.getenv("PILOT_TEST_IMAGE"), reason="requires local Python Docker image ID"
)
def test_real_docker_oracle_with_scripted_translator(pilot, monkeypatch):
    _run, plan, _cases = pilot
    plan.update(image=os.environ["PILOT_TEST_IMAGE"], attempt_budget=2)
    calls = []

    def translate(folder, image, steps, feedback):
        calls.append(feedback)
        if len(calls) > 1:
            (folder / "source/main.py").write_text(
                "import sys\nif len(sys.argv)>1: print(sys.argv[1])\n"
            )

    monkeypatch.setattr(cm, "_translate", translate)
    state = cm.run_pilot(*pilot)
    assert calls[1]["failed"] == ["A"] and "stdout" not in calls[1]
    assert state["status"] == "verified_candidate"


def test_reintroduced_obligation_needs_no_retry(pilot, monkeypatch):
    run, plan, _cases = pilot
    plan["milestones"][-1]["introduced_tests"] = ["C", "D"]
    gates = []

    def check(source, plan, cases, gate):
        gates.append(gate)
        return verdict(gate, "C" if len(gates) == 3 else "")

    monkeypatch.setattr(cm, "validate", check)
    state = cm.run_pilot(*pilot)
    assert state["status"] == "verified_candidate"
    assert [r["milestone"] for r in state["history"]] == [
        "M0",
        "M1",
        "M2",
        "M3",
        "final",
    ]
    report = load_json(run / "codemeepo/report.json")
    assert report["validation_budget"]["used"] == 5
    assert report["attempts"][2]["deferred_after"] == ["C"]
    assert report["attempts"][3]["deferred_after"] == []


def test_missing_gate_cannot_pass(pilot, monkeypatch):
    monkeypatch.setattr(cm, "validate", lambda *args: verdict([]))
    with pytest.raises(ValueError, match="清单不完整"):
        cm.run_pilot(*pilot)
