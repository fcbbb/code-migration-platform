import os
from types import SimpleNamespace

import pytest

import docker
from component_method.workflow.json_io import load_json
from component_method.workspace import migration
from component_method.workspace.codemeepo import controller, skeleton
from component_method.workspace.codemeepo.planning import inventory


def test_skeleton_preserves_interfaces_only(tmp_path):
    source = tmp_path / "before"
    source.mkdir()
    original = "import sys\nclass Example:\n    async def run(self, n:int=3): return n+9\nprint(42)\n"
    (source / "demo.py").write_text(original)
    (source / "keep.txt").write_text("asset")
    target = (
        tmp_path
        / skeleton.generate(tmp_path, {"units": inventory(source)["symbols"]})[
            "snapshot"
        ]
    )
    text = (target / "demo.py").read_text()
    assert "async def run" in text and "NotImplementedError" in text
    assert "print" not in text and "return" not in text
    assert (target / "keep.txt").read_text() == "asset"
    assert (source / "demo.py").read_text() == original


@pytest.mark.skipif(not os.getenv("PILOT_TEST_IMAGE"), reason="requires Docker")
def test_translate_from_readonly_source(tmp_path, monkeypatch):
    source = tmp_path / "before"
    source.mkdir()
    (source / "demo.py").write_text("def f(n): return n+n\n")
    for key in ["OPENAI_API_KEY", "OPENAI_API_BASE", "MODEL_NAME"]:
        monkeypatch.setenv(key, "unused")

    class Backend:
        def __init__(self, **kwargs):
            pass

        def validate_runtime(self):
            pass

        def run(self, request):
            client = docker.from_env()
            try:
                container = client.containers.get(request.container_name)
                mounts = {
                    m["Destination"]: m["RW"]
                    for m in container.attrs["Mounts"]
                    if m["Type"] == "bind"
                }
                assert mounts == {"/workspace": True, "/original": False}
                result = container.exec_run(
                    [
                        "sh",
                        "-ec",
                        "grep NotImplementedError demo.py; grep 'n+n' /original/demo.py; printf 'def f(n): return n*2\\n' > demo.py",
                    ],
                    user=request.container_exec_user,
                    workdir="/workspace",
                )
                assert not result.exit_code, result.output
            finally:
                client.close()
            return SimpleNamespace(status=migration.SUBMITTED, final_output="done")

    from contextlib import nullcontext

    monkeypatch.setattr(
        controller.evidence, "metered", lambda row: nullcontext(("mock", "mock"))
    )
    monkeypatch.setattr(migration, "DshHeadlessBackend", Backend)
    config = {
        "image": os.environ["PILOT_TEST_IMAGE"],
        "brief": "change expression",
        "skeleton": True,
        "incremental_unit": ["python3", "-c", "import demo"],
        "unit": ["python3", "-c", "from demo import f; assert f(4)==8"],
        "build": ["python3", "-m", "py_compile", "demo.py"],
        "smoke_tests": ["start"],
    }
    cases = {
        "start": {"argv": ["python3", "-c", "import demo"], "stdout": ""},
        "double": {
            "argv": ["python3", "-c", "import demo;print(demo.f(5))"],
            "covers": ["demo.py"],
            "stdout": "10\n",
        },
    }
    state = controller.run_auto(tmp_path, config, cases)
    assert state["status"] == "verified_candidate"
    assert (
        load_json(tmp_path / "codemeepo/skeleton.json")["snapshot"]
        == state["history"][0]["snapshot"]
    )
    assert len(state["history"]) == 3
