"""Exercise the real writer container, replacing only the external model backend."""

import os
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

import docker
from component_method.workspace import migration
from component_method.workspace.codemeepo import evidence, run_pilot


@pytest.mark.skipif(
    not os.getenv("PILOT_TEST_IMAGE"), reason="requires local Python Docker image ID"
)
def test_writer_cannot_see_oracle(tmp_path, monkeypatch):
    (tmp_path / "before").mkdir()
    (tmp_path / "before/main.py").write_text("print(0)\n")
    (tmp_path / "private-oracle").write_text("answer:42")

    class Backend:
        def __init__(self, **kwargs):
            pass

        def validate_runtime(self):
            pass

        def run(self, request):
            assert "42" not in request.task_prompt
            client = docker.from_env()
            try:
                container = client.containers.get(request.container_name)
                assert [
                    m["Destination"]
                    for m in container.attrs["Mounts"]
                    if m["Type"] == "bind"
                ] == ["/workspace"]
                result = container.exec_run(
                    [
                        "sh",
                        "-ec",
                        'test ! -e /private-oracle; printf "print(6*7)\\n" > main.py',
                    ],
                    user=request.container_exec_user,
                    workdir="/workspace",
                )
                assert result.exit_code == 0, result.output
            finally:
                client.close()
            return SimpleNamespace(status=migration.SUBMITTED, final_output="updated")

    monkeypatch.setattr(evidence, "metered", lambda row: nullcontext(("mock", "mock")))
    monkeypatch.setattr(migration, "DshHeadlessBackend", Backend)
    for key in ("MODEL_NAME", "OPENAI_API_KEY", "OPENAI_API_BASE"):
        monkeypatch.setenv(key, "unused")
    plan = {
        "image": os.environ["PILOT_TEST_IMAGE"],
        "build": ["python3", "-m", "py_compile", "main.py"],
        "unit": ["python3", "-c", "import main"],
        "milestones": [
            {
                "id": "M0",
                "instructions": "Print six times seven",
                "write_paths": ["main.py"],
                "introduced_tests": ["smoke"],
            }
        ],
    }
    state = run_pilot(
        tmp_path, plan, {"smoke": {"argv": ["python3", "main.py"], "stdout": "42\n"}}
    )
    assert state["status"] == "verified_candidate"
    assert not (tmp_path / "results").exists()
