import shutil
import subprocess
import sys

import pytest

from tools import codemeepo_offline as replay


def failures(root):
    failed = []
    for key, case in replay.CASES.items():
        result = subprocess.run(
            [sys.executable, "-B", *case["argv"][1:]],
            cwd=root,
            text=True,
            capture_output=True,
            check=True,
        )
        assert not result.stderr
        if result.stdout != case["stdout"]:
            failed.append(key)
    return failed


@pytest.mark.parametrize("scenario", replay.EXPECTED)
def test_offline_till(tmp_path, scenario):
    root = tmp_path / "source"
    shutil.copytree(replay.FIXTURE, root)
    assert failures(root) == []
    replay.edit(root, scenario, None)
    subprocess.run([sys.executable, "-B", "smoke.py"], cwd=root, check=True)
    failed = failures(root)
    assert failed == replay.EXPECTED[scenario][0][1]
    if scenario == "repair":
        replay.edit(root, scenario, {"failed": failed})
        assert failures(root) == []


def test_build_error_cannot_count_as_oracle_block(tmp_path):
    class Broken:
        _translate = None

        @staticmethod
        def run_pilot(run, plan, cases):
            report = {"layer": "build", "failed": [], "executed": [], "passed": False}
            return {
                "status": "failed",
                "deferred": [],
                "history": [{"milestone": "M0", "report": report}],
            }

    result = replay.run_suite(Broken, tmp_path, "unused")
    assert not any(row["matched"] for row in result.values())
