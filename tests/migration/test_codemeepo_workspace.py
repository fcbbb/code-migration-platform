import json
import os
import sys

import pytest

from component_method.workflow.json_io import load_json, write_json
from component_method.workflow.workspace_migration import main
from component_method.workspace import WorkspaceContext, migration
from component_method.workspace.codemeepo import controller, workspace


@pytest.fixture
def job(tmp_path, monkeypatch):
    ws = WorkspaceContext(tmp_path)
    src = tmp_path / "projects/demo"
    src.mkdir(parents=True)
    (src / "main.py").write_text("print(1)\n")
    config = tmp_path / ".agent/codemeepo/demo.json"
    write_json(
        config,
        {
            "project": "demo",
            "scenario": "upgrade",
            "config": {
                "image": os.getenv("PILOT_TEST_IMAGE", "sha256:" + "a" * 64),
                "brief": "print two",
                "build": ["python3", "-m", "py_compile", "main.py"],
                "unit": ["python3", "-c", "import main"],
                "smoke_tests": ["A"],
                "knowledge": {},
            },
            "cases": {
                "A": {"argv": ["python3", "-c", "import main"], "stdout": "1\n"},
                "B": {
                    "argv": ["python3", "main.py"],
                    "stdout": "2\n",
                    "covers": ["main.py"],
                },
            },
        },
    )

    def translate(folder, image, steps, feedback):
        if steps[0]["id"] == "M1":
            (folder / "source/main.py").write_text("print(2)\n")

    def check(source, config, cases, gate):
        return {"passed": True, "executed": gate, "failed": []}

    monkeypatch.setattr(controller, "_translate", translate)
    monkeypatch.setattr(controller, "validate", check)
    monkeypatch.setattr(workspace, "validate", check)
    return (
        ws,
        config,
        {
            "scenario": "upgrade",
            "task": "demo",
            "project": "demo",
            "config_ref": "demo",
            "mode": "codemeepo",
        },
    )


def test_cli_and_revalidation(job, monkeypatch, capsys):
    ws, profile, _ = job
    argv = [
        "migration",
        "--workspace",
        str(ws.root),
        "--scenario=upgrade",
        "--project=demo",
        "--config-ref=demo",
        "--mode=codemeepo",
    ]
    monkeypatch.setattr(sys, "argv", argv)
    assert main() == 0
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert "milestone=M1" in output.err and "stdout" not in output.out + output.err
    assert result["status"] == "passed" and "maintenance" not in result
    run_id = result["run_id"]
    assert (ws.root / result["result"] / "main.py").read_text() == "print(2)\n"
    assert (ws.root / "projects/demo/main.py").read_text() == "print(1)\n"
    monkeypatch.setattr(
        controller, "_translate", lambda *a: pytest.fail("model invoked")
    )
    assert migration.validate(ws, "upgrade", "demo", run_id)["status"] == "passed"
    assert len(list((ws.root / ".agent/corpus/migrations/upgrade").iterdir())) == 1
    with pytest.raises(ValueError, match="不允许"):
        migration.validate(ws, "upgrade", "demo", run_id, command="true")
    data = load_json(profile)
    data["cases"]["B"]["stdout"] = "changed"
    write_json(profile, data)
    with pytest.raises(ValueError, match="变化"):
        migration.validate(ws, "upgrade", "demo", run_id)


def test_resume_delivery_and_preserve_failed_recheck(job, monkeypatch):
    ws, _, args = job
    with monkeypatch.context() as m:

        def stop(*args):
            raise TimeoutError

        m.setattr(workspace, "record_case", stop)
        with pytest.raises(TimeoutError):
            migration.execute(ws, **args)
    run = next(ws.tasks.iterdir())
    monkeypatch.setattr(
        controller, "_translate", lambda *a: pytest.fail("retranslated")
    )
    result = migration.execute(ws, **args, resume_run_id=run.name)
    assert result["status"] == "passed"
    monkeypatch.setattr(workspace, "validate", lambda *args: {"passed": False})
    assert migration.validate(ws, "upgrade", "demo", run.name)["status"] == "failed"
    assert (
        load_json(
            ws.root / ".agent/corpus/migrations/upgrade" / run.name / "validation.json"
        )["status"]
        == "failed"
    )
    with pytest.raises(ValueError, match="复验"):
        migration.execute(ws, **args, resume_run_id=run.name)


def test_profile_constraints(job):
    ws, profile, args = job
    for override in [
        {"skip_validation": True},
        {"instructions": "override"},
        {"config_ref": "../demo"},
        {"scenario": "wrong"},
    ]:
        with pytest.raises(ValueError):
            migration.execute(ws, **(args | override))
    data = load_json(profile)
    data["config"]["knowledge"] = {
        "general_library": "libraries/general/../versions/item"
    }
    write_json(profile, data)
    with pytest.raises(ValueError):
        migration.execute(ws, **args)
    assert not ws.tasks.exists()


def test_failure_never_published(job, monkeypatch):
    ws, _, args = job
    monkeypatch.setattr(
        controller,
        "validate",
        lambda *a: {"passed": False, "failed": ["A"], "layer": "oracle"},
    )
    assert migration.execute(ws, **args)["status"] == "failed"
    assert (
        not (ws.root / "results").exists() and not (ws.root / ".agent/corpus").exists()
    )


@pytest.mark.skipif(
    not os.getenv("PILOT_TEST_IMAGE"), reason="local Docker Python image required"
)
def test_docker_workspace_delivery(job, monkeypatch):
    from component_method.workspace.codemeepo.checks import validate

    ws, profile, args = job
    data = load_json(profile)
    data["cases"]["A"] = {"argv": ["python3", "-c", "import sys"], "stdout": ""}
    write_json(profile, data)
    monkeypatch.setattr(controller, "validate", validate)
    monkeypatch.setattr(workspace, "validate", validate)
    result = migration.execute(ws, **args)
    assert result["status"] == "passed"
    assert (
        migration.validate(ws, "upgrade", "demo", result["run_id"])["status"]
        == "passed"
    )
    (ws.root / result["result"] / "main.py").write_text("print(3)")
    with pytest.raises(ValueError, match="变化"):
        migration.validate(ws, "upgrade", "demo", result["run_id"])
