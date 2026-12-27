"""Replay fixed candidate edits through two trusted local CodeMeepo controllers."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

FIXTURE = Path(__file__).resolve().parents[1] / "tests/fixtures/codemeepo/till"
CASES = {
    "state": {
        "argv": ["python3", "cli.py", "2", "0", "1"],
        "stdout": "375\nprior\n250\n250\n375\n",
    },
    "error": {
        "argv": ["python3", "cli.py", "1", "-1"],
        "stdout": "ValueError negative quantity\nprior\n125\n",
    },
}
EXPECTED = {
    "success": [("M0", []), ("final", [])],
    "repair": [("M0", ["state"]), ("M0", []), ("final", [])],
    "blocked": [("M0", ["state", "error"])],
}


def edit(source, scenario, feedback):
    if scenario == "blocked":
        name, old, new = "checkout.py", 'path.open("a"', 'path.open("w"'
    elif scenario == "repair" and feedback is None:
        name, old, new = "cart.py", "self.total += price", "self.total = price"
    elif scenario == "repair":
        if feedback["failed"] != ["state"]:
            raise ValueError("Missing state failure feedback")
        name, old, new = (
            "cart.py",
            "self.total = price",
            "self.total = self.total + price",
        )
    else:
        name, old, new = "pricing.py", "125 * quantity", "quantity * 125"
    path = source / name
    text = path.read_text()
    if text.count(old) != 1:
        raise ValueError("Fixture differs from scripted edit")
    path.write_text(text.replace(old, new))


def run_suite(controller, root, image):
    result = {}
    for scenario, expected in EXPECTED.items():
        run = root / scenario
        shutil.copytree(
            FIXTURE, run / "before", ignore=shutil.ignore_patterns("__pycache__")
        )
        plan = {
            "image": image,
            "build": ["python3", "-m", "compileall", "-q", "."],
            "unit": ["python3", "smoke.py"],
            "attempt_budget": 2 if scenario == "repair" else 1,
            "final_repair_budget": 0,
            "milestones": [
                {
                    "id": "M0",
                    "instructions": "Refactor checkout without changing behavior",
                    "write_paths": ["pricing.py", "cart.py", "checkout.py"],
                    "introduced_tests": list(CASES),
                }
            ],
        }

        def translate(folder, image, steps, feedback, name=scenario):
            edit(folder / "source", name, feedback)

        with patch.object(controller, "_translate", translate):
            state = controller.run_pilot(run, plan, CASES)
        rows = state["history"]
        status = "failed" if scenario == "blocked" else "verified_candidate"
        ok = (
            state["status"] == status
            and not state["deferred"]
            and len(rows) == len(expected)
        )
        for row, (phase, failed) in zip(rows, expected):
            report = row["report"]
            ok = ok and (
                row["milestone"] == phase
                and report["layer"] == "oracle"
                and sorted(report["executed"]) == sorted(CASES)
                and sorted(report["failed"]) == sorted(failed)
                and report["passed"] is (not failed)
            )
        result[scenario] = {
            "status": state["status"],
            "matched": ok,
            "validations": len(rows),
            "failures": [r["report"]["failed"] for r in rows],
        }
    return result


def worker(source, root, image):
    sys.path.insert(0, str(source))
    from component_method.workspace.codemeepo import controller

    if not Path(controller.__file__).resolve().is_relative_to(source):
        raise RuntimeError("Imported controller from wrong checkout")
    digest = hashlib.sha256(Path(controller.__file__).read_bytes()).hexdigest()
    result = {
        "controller_sha256": digest,
        "scenarios": run_suite(controller, root, image),
    }
    (root / "suite.json").write_text(json.dumps(result, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--baseline",
        type=Path,
        required=True,
        help="trusted extracted baseline checkout",
    )
    parser.add_argument(
        "--candidate", type=Path, required=True, help="trusted revised checkout"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--image", required=True, help="local Python Docker image ID")
    args = parser.parse_args()
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", args.image):
        parser.error("supply an immutable local image ID")
    subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", args.image], check=True
    )
    args.output.mkdir(parents=True, exist_ok=False)
    data = {"mode": "scripted_offline", "image": args.image}
    for name in ("baseline", "candidate"):
        source = (getattr(args, name) / "src").resolve(strict=True)
        root = args.output / name
        subprocess.run(
            [
                sys.executable,
                "-IB",
                __file__,
                "_worker",
                str(source),
                str(root),
                args.image,
            ],
            check=True,
        )
        data[name] = json.loads((root / "suite.json").read_text())
    a, b = (data[k]["scenarios"] for k in ("baseline", "candidate"))
    data["changed"] = [key for key in EXPECTED if a[key] != b[key]]
    data["passed"] = all(group[k]["matched"] for group in (a, b) for k in EXPECTED)
    (args.output / "comparison.json").write_text(json.dumps(data, indent=2))
    return int(not data["passed"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["_worker"]:
        worker(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    else:
        raise SystemExit(main())
