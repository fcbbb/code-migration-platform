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
