import json
import os
import sys

import pytest

from component_method.languages.contracts import stable_digest
from component_method.workflow.json_io import load_json, write_json
from component_method.workflow.workspace_migration import main
from component_method.workspace import WorkspaceContext, migration
from component_method.workspace.codemeepo import controller, workspace
from component_method.workspace.corpus import digest


def approve(profile, data):
    data.pop("approved_sha256", None)
    data["source_digest"] = stable_digest(digest(profile.parents[2] / "projects/demo"))
    data["approved_sha256"] = stable_digest(data)
    if profile.exists():
        profile.chmod(0o600)
    write_json(profile, data)
    profile.chmod(0o400)


@pytest.fixture
def job(tmp_path, monkeypatch):
    ws = WorkspaceContext(tmp_path)
    src = tmp_path / "projects/demo"
    src.mkdir(parents=True)
    (src / "main.py").write_text("print(1)\n")
    config = tmp_path / ".agent/codemeepo/demo.json"
    approve(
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
    approve(profile, data)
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
    approve(profile, data)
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
    approve(profile, data)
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


def test_semantic_patch_and_frozen_evidence(job, monkeypatch):
    ws, profile, args = job
    data = load_json(profile)
    data["config"]["semantic_review"] = True
    approve(profile, data)
    roles = []

    def respond(role, instructions, payload):
        assert "stdout" not in json.dumps(payload)
        roles.append(role)
        if role == "Analyzer":
            return {"analysis": "module entry"}
        if role == "Planner":
            return {"M0": "keep startup", "M1": "print required value"}
        return {
            k: {
                "status": "partial"
                if "print(2)" in payload["target"]
                else "implemented",
                "evidence": "check entry behavior",
            }
            for k in payload["ids"]
        }

    def translate(folder, image, steps, feedback):
        if steps[0]["id"] == "M1":
            (folder / "source/main.py").write_text("print(2)")
        if steps[0]["id"] == "P1":
            (folder / "source/main.py").write_text("print(1+1)")

    monkeypatch.setattr(controller.review, "ask", respond)
    monkeypatch.setattr(controller, "_translate", translate)
    result = migration.execute(ws, **args)
    assert result["parity_round"] == 1 and result["status"] == "passed"
    assert roles == ["Analyzer", "Planner", "Parity reviewer", "Parity reviewer"]
    run_id = result["run_id"]
    assert migration.validate(ws, "upgrade", "demo", run_id)["status"] == "passed"
    assert len(roles) == 4
    write_json(ws.root / "reports/migrations/upgrade/demo" / run_id / "parity.json", {})
    with pytest.raises(ValueError, match="语义"):
        migration.validate(ws, "upgrade", "demo", run_id)


def test_missing_verdict_requires_review(job, monkeypatch):
    ws, profile, args = job
    data = load_json(profile)
    data["config"]["semantic_review"] = True
    approve(profile, data)
    answers = iter([{"analysis": "scope"}, {"M0": "start", "M1": "update"}, {}])
    monkeypatch.setattr(controller.review, "ask", lambda *args: next(answers))
    with pytest.raises(ValueError, match="逐一"):
        migration.execute(ws, **args)
    assert not (ws.root / "results").exists()
    run = next(ws.tasks.iterdir())
    monkeypatch.setattr(
        controller.review,
        "ask",
        lambda *args: {
            "main.py::": {"status": "implemented", "evidence": "entry verified"}
        },
    )
    assert migration.execute(ws, **args, resume_run_id=run.name)["status"] == "passed"


@pytest.mark.parametrize("shared", [False, True])
def test_publish_and_reuse_verified_rules(job, monkeypatch, tmp_path, shared):
    from component_method.workspace.codemeepo import experience

    ws, profile, args = job
    monkeypatch.setenv("COMPONENT_WORKSPACES_ROOT", str(tmp_path / "stores"))
    path = ws.root / "projects/demo/main.py"
    path.write_text("def legacy(): return 1\ndef modern(): return 2\nprint(legacy())\n")

    approve(profile, load_json(profile))

    def migrate(folder, image, steps, feedback):
        if steps[0]["id"] == "M1":
            (folder / "source/main.py").write_text(
                path.read_text().replace("print(legacy())", "print(modern())")
            )

    monkeypatch.setattr(controller, "_translate", migrate)
    result = migration.execute(ws, **args)
    key = result["run_id"]
    preview = experience.publish(ws, key, shared=shared)
    assert "main.py" not in json.dumps(preview)
    token = preview["approval"]
    with pytest.raises(ValueError, match="共享目标"):
        experience.publish(ws, key, approval=token, shared=not shared)
    receipt = experience.publish(ws, key, approval=token, shared=shared)
    assert experience.publish(ws, key, approval=token, shared=shared) == receipt
    cfg = load_json(profile)
    cfg["config"]["knowledge"]["experience_versions"] = [receipt["version"]]
    approve(profile.with_name("second.json"), cfg)
    new = migration.execute(ws, **(args | {"config_ref": "second"}))
    run = ws.tasks / new["run_id"]
    state = load_json(run / "codemeepo/state.json")
    hits = load_json(run / state["history"][1]["folder"] / "retrieval.json")
    assert hits[0]["kind"] == "reviewed" and hits[0]["new"] == "modern"
    (ws.root / result["result"] / "main.py").write_text("pass")
    with pytest.raises(ValueError, match="交付证据"):
        experience.publish(ws, key, shared=shared)


def test_total_budget_and_public_evidence(job):
    ws, profile, args = job
    data = load_json(profile)
    data["config"]["total_attempt_budget"] = 1
    approve(profile, data)
    result = migration.execute(ws, **args)
    report = ws.root / "reports/migrations/upgrade/demo" / result["run_id"]
    assert result["reason"] == "total_attempt_budget_exhausted"
    assert len(load_json(report / "report.json")["attempts"]) == 1
    assert load_json(report / "skips.json")["skipped"] == []
    assert "stdout" not in (report / "report.json").read_text()
    assert not (ws.root / "results").exists()


def test_unapproved_run_is_experimental(job):
    from component_method.workspace.codemeepo import experience

    ws, profile, args = job
    data = load_json(profile)
    del data["approved_sha256"], data["source_digest"]
    profile.chmod(0o600)
    write_json(profile, data)
    result = migration.execute(ws, **args)
    assert result["status"] == "experimental_complete"
    assert result["delivery_mode"] == "experimental" and "result" not in result
    assert not (ws.root / "results/migrations/upgrade/demo" / result["run_id"]).exists()
    assert not (ws.root / ".agent/corpus/migrations/upgrade" / result["run_id"]).exists()
    with pytest.raises(ValueError, match="终验"):
        experience.publish(ws, result["run_id"])
    with pytest.raises(ValueError, match="实验配置"):
        workspace._profile(ws, "demo", "upgrade", "demo", for_validation=True)


@pytest.mark.parametrize("bad", [None, "", "abc", 1])
def test_invalid_source_binding_rejected(job, bad):
    ws, profile, args = job
    data = load_json(profile)
    data.pop("approved_sha256")
    data["source_digest"] = bad
    profile.chmod(0o600)
    write_json(profile, dict(data, approved_sha256=stable_digest(data)))
    profile.chmod(0o400)
    with pytest.raises(ValueError, match="源摘要"):
        migration.execute(ws, **args)
    assert not ws.tasks.exists()
