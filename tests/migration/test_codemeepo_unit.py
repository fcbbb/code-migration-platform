import subprocess
import sys

import pytest

from component_method.languages.contracts import ProcessResult
from component_method.workspace.codemeepo import checks, unit


def local(source, image, argv):
    result = subprocess.run(
        argv, cwd=source, capture_output=True, text=True, timeout=20, check=False
    )
    return ProcessResult(result.returncode, result.stdout, result.stderr)


@pytest.fixture
def suite(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.setattr(checks, "observe", local)
    path = tmp_path / "test_demo.py"
    path.write_text("def test_a(): pass\ndef test_b(): pass\n")
    plan = {
        "build": [sys.executable, "-c", "pass"],
        "image": "local",
        "unit": [sys.executable, "-m", "pytest", "-q"],
    }
    _, evidence = unit.measure(local, tmp_path, "local", plan["unit"])
    assert evidence["complete"] and evidence["expected"] == [
        "test_demo.py::test_a",
        "test_demo.py::test_b",
    ]
    plan["unit_ids"] = evidence["expected"]
    return path, plan


@pytest.mark.parametrize(
    "body,field",
    [
        ("", "missing"),
        ("def test_a(): pass", "missing"),
        ("def test_a(): pass\ndef test_c(): pass", "unexpected"),
        ("def test_a(): pass\ndef test_b(): assert False", "failed"),
        (
            "import pytest\ndef test_a(): pass\n@pytest.mark.skip\ndef test_b(): pass",
            "skipped",
        ),
    ],
)
def test_real_pytest_rejects_incomplete_suite(suite, body, field):
    path, plan = suite
    path.write_text(body)
    report = checks.validate(path.parent, plan, {}, [])
    assert not report["passed"] and report["unit_evidence"][field]


def test_real_pytest_deselection(suite):
    path, plan = suite
    assert checks.validate(path.parent, plan, {}, [])["passed"]
    plan["unit"].extend(["-k", "test_a"])
    report = checks.validate(path.parent, plan, {}, [])
    assert report["diagnostic"] == "unit_incomplete"
    assert report["unit_evidence"]["deselected"] == ["test_demo.py::test_b"]


def test_missing_runner_events_not_a_behavior_failure():
    with pytest.raises(RuntimeError, match="证据缺失"):
        unit.measure(lambda *a: ProcessResult(0, "OK", ""), None, "", ["pytest"])
