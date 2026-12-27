"""Collect pytest events inside the existing validation process, not from console prose."""

import json
from pathlib import Path

MARKER = "CODEMEEPO_UNIT_V1:"
DRIVER = """import json, sys, pytest
class Events:
    def __init__(self):
        self.data = {key: [] for key in ('discovered','executed','passed','failed','skipped','deselected','finished')}
    def pytest_collection_finish(self, session):
        self.data['discovered'] = [item.nodeid for item in session.items]
    def pytest_deselected(self, items):
        self.data['deselected'].extend(item.nodeid for item in items)
    def pytest_collectreport(self, report):
        if report.failed or report.skipped:
            self.data[report.outcome].append(report.nodeid)
    def pytest_runtest_logreport(self, report):
        if report.when == 'call':
            self.data['executed'].append(report.nodeid)
        if report.when == 'teardown' and report.passed:
            self.data['finished'].append(report.nodeid)
        if report.failed or report.skipped or report.when == 'call':
            self.data[report.outcome].append(report.nodeid)
events = Events()
code = pytest.main(sys.argv[1:], plugins=[events])
print('\\nCODEMEEPO_UNIT_V1:' + json.dumps(events.data, ensure_ascii=True))
sys.exit(int(code))"""


def pytest_command(argv):
    if Path(argv[0]).name == "pytest":
        return ["python3", "-c", DRIVER, *argv[1:]]
    if argv[1:3] == ["-m", "pytest"]:
        return [argv[0], "-c", DRIVER, *argv[3:]]
    return None


def measure(observe, source, image, argv, expected=None):
    command = pytest_command(argv)
    if command is None:
        if expected is not None:
            raise ValueError("pytest 清单与单测命令不匹配")
        result = observe(source, image, argv)
        return result, {"kind": "command", "complete": None}
    result = observe(source, image, command)
    if result.returncode in (3, 4):
        raise RuntimeError("pytest 内部错误或调用参数无效")
    lines = [line for line in result.stdout.splitlines() if line.startswith(MARKER)]
    if len(lines) != 1:
        raise RuntimeError("pytest 执行证据缺失或不唯一")
    try:
        data = json.loads(lines[0][len(MARKER) :])
    except ValueError as exc:
        raise RuntimeError("pytest 执行证据无法解析") from exc
    if (
        not isinstance(data, dict)
        or set(data)
        != {
            "discovered",
            "executed",
            "passed",
            "failed",
            "skipped",
            "deselected",
            "finished",
        }
        or not all(
            isinstance(rows, list) and all(isinstance(v, str) for v in rows)
            for rows in data.values()
        )
    ):
        raise RuntimeError("pytest 执行证据结构错误")
    baseline = data["discovered"] if expected is None else expected
    ids = sorted(set(baseline))
    complete = (
        bool(ids)
        and len(ids) == len(baseline)
        and not result.returncode
        and not any(data[k] for k in ("failed", "skipped", "deselected"))
        and all(
            sorted(data[k]) == ids
            for k in ("discovered", "executed", "passed", "finished")
        )
    )
    return result, dict(
        data,
        kind="pytest",
        expected=ids,
        complete=complete,
        missing=sorted(set(ids) - set(data["executed"])),
        unexpected=sorted(set(data["discovered"]) - set(ids)),
    )
