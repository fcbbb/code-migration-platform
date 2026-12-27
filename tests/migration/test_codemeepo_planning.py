import os

import pytest

from component_method.workflow.json_io import load_json
from component_method.workspace.codemeepo import controller as cm
from component_method.workspace.codemeepo.planning import audit, inventory, prepare


@pytest.fixture
def project(tmp_path):
    before = tmp_path / "before"
    before.mkdir()
    (before / "app.py").write_text("import lib\nprint(lib.parse(1))\n")
    (before / "lib.py").write_text(
        "def parse(n): return n+1\nclass Foo:\n    def unused(self): return 9\n"
    )
    config = {
        "brief": "upgrade",
        "image": "sha256:" + "a" * 64,
        "build": ["build"],
        "unit": ["unit"],
        "smoke_tests": ["A"],
    }
    cases = {
        k: {"argv": ["check"], "stdout": "secret", "covers": paths}
        for k, paths in [("A", []), ("B", ["lib.py"]), ("C", ["app.py", "lib.py"])]
    }
    return tmp_path, config, cases


def test_order_and_cycle(project):
    run, cfg, cases = project
    before = run / "before"
    raw = inventory(before)
    scope, plan = prepare(raw, cfg, cases)
    assert plan["milestones"][1]["write_paths"] == ["lib.py"]
    assert plan["milestones"][2]["depends_on"] == ["M0", "M1"]
    units = [u for s in plan["milestones"] for u in s.get("units", [])]
    assert len(units) == len(scope["units"]) == len({u["target_id"] for u in units})
    (before / "lib.py").write_text("import app\n")
    _, plan = prepare(inventory(before), cfg, cases)
    assert len(plan["milestones"]) == 2
    assert plan["milestones"][1]["introduced_tests"] == ["B", "C"]


def test_parse_and_test_coverage_block(project):
    run, cfg, cases = project
    (run / "before/bad.py").write_text("def !")
    with pytest.raises(ValueError, match="未解析"):
        cm.run_auto(*project)
    raw = load_json(run / "codemeepo/raw_inventory.json")
    cfg["exclude"] = {"bad.py": "fixture"}
    scope, _ = prepare(raw, cfg, cases)
    assert "bad.py" in scope["excluded"]
    del cases["B"]
    with pytest.raises(ValueError, match="独立验证"):
        prepare(raw, cfg, cases)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("def parse(other): return other", "partial"),
        ("def parse(n): raise NotImplementedError()", "stub"),
        ("def renamed(n): return n", "missing"),
        ("def parse(n): ...", "stub"),
        ("def parse(n): return None", "stub"),
        ("def parse(n): pass\ndef parse(n): pass", "uncertain"),
    ],
)
def test_evidence(project, body, expected):
    run, cfg, cases = project
    before = run / "before"
    scope, _ = prepare(inventory(before), cfg, cases)
    (before / "lib.py").write_text(body + "\n")
    result = audit(scope, before)
    assert {r["source_id"]: r["status"] for r in result["gaps"]}[
        "lib.py::parse"
    ] == expected


@pytest.mark.parametrize("repair", [True, False])
def test_all_green_still_requires_parity(project, monkeypatch, repair):
    run, cfg, _cases = project
    cfg["parity_budget"] = 1

    def translate(folder, image, steps, feedback):
        key = steps[0]["id"]
        if key == "M1":
            (folder / "source/lib.py").write_text(
                "def parse(n): return n+2\nclass Foo:\n    def unused(self): pass\n"
            )
        if key == "P1" and repair:
            (folder / "source/lib.py").write_text(
                "def parse(n): return n+2\nclass Foo:\n    def unused(self): return 9\n"
            )

    monkeypatch.setattr(cm, "_translate", translate)
    monkeypatch.setattr(
        cm,
        "validate",
        lambda *args: {"passed": True, "executed": args[-1], "failed": []},
    )
    state = cm.run_auto(*project)
    assert state["status"] == ("verified_candidate" if repair else "failed")
    assert [h["milestone"] for h in state["history"]] == [
        "M0",
        "M1",
        "M2",
        "final",
        "P1",
        "final",
    ]
    assert load_json(run / "codemeepo/parity.json")["complete"] == repair
    assert (
        load_json(run / "codemeepo/parity-0.json")["gaps"][0]["source_id"]
        == "lib.py::Foo.unused"
    )
    assert cm.run_auto(*project, resume=True) == state
    assert "secret" not in (run / "codemeepo/plan.json").read_text()


@pytest.mark.skipif(
    not os.getenv("PILOT_TEST_IMAGE"), reason="requires local Python Docker image ID"
)
def test_auto_with_real_oracle(project, monkeypatch):
    _run, cfg, cases = project
    cfg.update(
        image=os.environ["PILOT_TEST_IMAGE"],
        build=["python3", "-m", "py_compile", "lib.py", "app.py"],
        unit=["python3", "-c", "import lib"],
    )
    cases["A"].update(argv=["python3", "-c", "import lib"], stdout="")
    cases["B"].update(
        argv=["python3", "-c", "import lib;print(lib.parse(0))"], stdout="2\n"
    )
    cases["C"].update(argv=["python3", "app.py"], stdout="3\n")

    def translate(folder, image, steps, feedback):
        if steps[0]["id"] == "M1":
            (folder / "source/lib.py").write_text("def parse(n): return n+2\n")
        if steps[0]["id"] == "P1":
            with (folder / "source/lib.py").open("a") as out:
                out.write("class Foo:\n    def unused(self): return 9\n")

    monkeypatch.setattr(cm, "_translate", translate)
    state = cm.run_auto(*project)
    assert state["status"] == "verified_candidate" and state["parity_round"] == 1
    assert state["history"][-1]["report"]["executed"] == ["A", "B", "C"]


def test_static_call_graph(project):
    run, _, _ = project
    (run / "before/app.py").write_text(
        "from lib import parse as convert\nclass Service:\n    def handle(self): return self.run()\n    def run(self): return convert(3)\n"
    )
    calls = inventory(run / "before")["calls"]
    edges = {(e["caller"], e["target_id"]) for e in calls}
    assert ("app.py::Service.handle", "app.py::Service.run") in edges
    assert ("app.py::Service.run", "lib.py::parse") in edges
