import os

import pytest

from component_method.languages.contracts import ProcessResult, stable_digest
from component_method.workspace import WorkspaceContext
from component_method.workspace.codemeepo import oracle, workspace


@pytest.fixture
def source(tmp_path):
    ws = WorkspaceContext(tmp_path)
    src = ws.root / "projects/demo"
    src.mkdir(parents=True)
    (src / "maths.py").write_text("def square(n: int): return n*n\n")
    (src / "test_maths.py").write_text(
        "from maths import square\nassert square(7)==49\n"
    )
    return ws, {
        "scenario": "port",
        "project": "demo",
        "config": {
            "brief": "keep behavior",
            "unit": ["python3", "test_maths.py"],
            "image": os.getenv("PILOT_TEST_IMAGE", "sha256:" + "a" * 64),
        },
    }


def test_review_lock_and_inputs(source, monkeypatch):
    ws, spec = source
    monkeypatch.setattr(oracle, "observe", lambda *a: ProcessResult(0, "ok", ""))
    draft = oracle.build(ws, spec)
    assert len(draft["cases"]) == 5
    assert draft["cases"]["O0001"]["origin"] == "source_test"
    with pytest.raises(ValueError, match="批准"):
        oracle.freeze(ws, "demo", draft, "wrong")
    path = oracle.freeze(ws, "demo", draft, stable_digest(draft))
    workspace._profile(ws, "demo", "port", "demo")
    with pytest.raises(FileExistsError):
        oracle.freeze(ws, "demo", draft, stable_digest(draft))
    (ws.root / "projects/demo/maths.py").write_text("pass")
    with pytest.raises(ValueError, match="快照"):
        workspace.execute(ws, "port", "demo", project="demo", config_ref="demo")
    path.chmod(0o600)
    with pytest.raises(ValueError, match="锁定"):
        workspace._profile(ws, "demo", "port", "demo")


def test_flaky_probe(source, monkeypatch):
    values = iter(["ok", "ok", "first", "second"])
    monkeypatch.setattr(
        oracle, "observe", lambda *a: ProcessResult(0, next(values), "")
    )
    with pytest.raises(ValueError, match="不稳定"):
        oracle.build(*source)


@pytest.mark.skipif(not os.getenv("PILOT_TEST_IMAGE"), reason="Docker image required")
def test_docker_trace(source):
    draft = oracle.build(*source)
    assert draft["cases"]["O0001"]["stdout"] == '[["ok", 49], [7], {}]\n'
    assert draft["cases"]["O0004"]["symbols"] == ["maths.py::square"]


def test_independent_contract_and_auditable_scope(source, monkeypatch):
    ws, spec = source
    (ws.root / "projects/demo/obsolete.py").write_text("pass")
    spec.update(contract="square maps n to n*n", suggest_scope=True)
    calls = []

    def respond(role, instructions, payload):
        with oracle.evidence.invocation(role, "fixture", payload):
            calls.append(role)
        if role == "Scoper":
            return {"exclude": {"obsolete.py": "explicitly obsolete"}}
        assert set(payload) == {"contract", "functions"} and list(
            payload["functions"]
        ) == ["maths.py::square"]
        return {
            "examples": [
                {
                    "symbol": "maths.py::square",
                    "args": [6],
                    "kwargs": {},
                    "expected": ["ok", 36],
                }
            ]
        }

    monkeypatch.setattr(oracle.review, "ask", respond)
    monkeypatch.setattr(oracle, "observe", lambda *a: ProcessResult(0, "", ""))
    draft = oracle.build(ws, spec)
    assert calls == ["Scoper", "Independent Oracle author"]
    assert "obsolete.py" in draft["config"]["exclude"]
    assert draft["cases"]["S0001"]["stdout"] == '[["ok", 36], [6], {}]\n'
    assert len(draft["cases"]) == 2
    trace = draft["config"]["oracle_trace"]
    assert len(trace["invocations"]) == 2
    oracle.freeze(ws, "trace", draft, stable_digest(draft))
    workspace._profile(ws, "trace", "port", "demo")
    root = ws.path(".agent", "oracle-drafts", trace["draft_id"], "codemeepo")
    next((root / "invocations").glob("*.json")).write_text("{}")
    with pytest.raises(ValueError, match="草拟证据"):
        workspace._profile(ws, "trace", "port", "demo")


def test_contract_author_cannot_choose_commands(source, monkeypatch):
    ws, spec = source
    spec["contract"] = "square"
    monkeypatch.setattr(
        oracle.review, "ask", lambda *a: {"examples": [{"argv": ["true"]}]}
    )
    monkeypatch.setattr(oracle, "observe", lambda *a: ProcessResult(0, "", ""))
    with pytest.raises(ValueError, match="结构化"):
        oracle.build(ws, spec)


@pytest.mark.skipif(not os.getenv("PILOT_TEST_IMAGE"), reason="Docker image required")
def test_approved_suite_to_delivery_and_offline_replay(source, monkeypatch):
    from component_method.workspace import migration
    from component_method.workspace.codemeepo import controller, experience

    ws, spec = source
    src = ws.root / "projects/demo/maths.py"
    src.write_text(
        "def _old(x): return x*x\ndef _new(x): return x**2\ndef square(n: int): return _old(n)\n"
    )
    spec["config"].update(
        skeleton=True,
        incremental_unit=["python3", "-c", "import maths"],
        semantic_review=True,
    )
    draft = oracle.build(ws, spec)
    oracle.freeze(ws, "demo", draft, stable_digest(draft))

    def ask(role, instructions, payload):
        assert "49" not in str(payload)
        if role == "Analyzer":
            return {"analysis": "simple function"}
        if role == "Planner":
            return {"M0": "import", "M1": "replace call"}
        return {
            key: {"status": "implemented", "evidence": "squares the input"}
            for key in payload["ids"]
        }

    def translate(folder, image, steps, feedback):
        assert "NotImplementedError" in (folder / "source/maths.py").read_text()
        (folder / "source/maths.py").write_text(
            src.read_text().replace("return _old(n)", "return _new(n)")
        )

    monkeypatch.setattr(controller.review, "ask", ask)
    monkeypatch.setattr(controller, "_translate", translate)
    result = migration.execute(
        ws, "port", "demo", project="demo", config_ref="demo", mode="codemeepo"
    )
    assert result["status"] == "passed" and result["hot_rules"] == 1
    key = result["run_id"]
    assert (
        "49"
        not in (ws.tasks / key / "oracle_manifest.json")
        .read_text()
        .split('"tests"')[-1]
    )
    monkeypatch.setattr(controller.review, "ask", lambda *a: pytest.fail("offline"))
    assert migration.validate(ws, "port", "demo", key)["status"] == "passed"
    pack = experience.publish(ws, key)["preview"]
    assert pack["rules"][0]["old"] == "_old" and pack["rules"][0]["new"] == "_new"


def test_pytest_ids_bound_to_oracle(source, monkeypatch):
    import subprocess
    import sys

    ws, spec = source
    src = ws.root / "projects/demo/test_maths.py"
    src.write_text(
        "from maths import square\ndef test_square(): assert square(7)==49\n"
    )
    spec["config"]["unit"] = [sys.executable, "-m", "pytest", "-q"]
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)

    def local(path, image, argv):
        result = subprocess.run(
            argv, cwd=path, capture_output=True, text=True, timeout=20, check=False
        )
        return ProcessResult(result.returncode, result.stdout, result.stderr)

    monkeypatch.setattr(oracle, "observe", local)
    draft = oracle.build(ws, spec)
    assert draft["config"]["unit_ids"] == ["test_maths.py::test_square"]
    oracle.freeze(ws, "pytest", draft, stable_digest(draft))
    config, cases, *_ = workspace._profile(ws, "pytest", "port", "demo")
    _, plan = oracle.prepare(oracle.inventory(src.parent), config, cases)
    assert plan["unit_ids"] == config["unit_ids"]
    del draft["config"]["unit_ids"]
    oracle.freeze(ws, "legacy", draft, stable_digest(draft))
    with pytest.raises(ValueError, match="unit_ids"):
        workspace._profile(ws, "legacy", "port", "demo")
