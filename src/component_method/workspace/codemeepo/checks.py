"""Trusted controller compares CLI observations outside the target container."""

from pathlib import Path
from tempfile import TemporaryDirectory

from component_method.component_build.contracts import RepositoryContext
from component_method.component_build.validation.execution import execute_invocation
from component_method.languages.contracts import RuntimeInvocation

from ..migration import _copy
from .unit import measure


def observe(source, image, argv):
    # Neither the controller's files nor other tests are mounted. Each command
    # gets fresh inputs, so unit tests can't rewrite the program for the oracle.
    with TemporaryDirectory() as folder:
        work = Path(folder)
        _copy(source, work / "build")
        for name in ("artifact", "driver", "smoke"):
            (work / name).mkdir()
        result, _ = execute_invocation(
            RuntimeInvocation(tuple(argv), "/work"),
            work,
            RepositoryContext(source, runtime_image=image),
        )
        if result.timed_out:
            raise TimeoutError("验证超时，未提交本轮判定")
        return result


# Only fixed tags leave the validation boundary, never assertion text or values.
DIAGNOSTICS = (
    "SyntaxError",
    "IndentationError",
    "ModuleNotFoundError",
    "ImportError",
    "NameError",
    "AttributeError",
    "TypeError",
    "ValueError",
    "AssertionError",
    "KeyError",
    "IndexError",
    "exit_mismatch",
    "output_mismatch",
    "command_failed",
)


def _diagnose(result, case=None):
    if case is not None and result.returncode == case.get("exit", 0):
        return "output_mismatch"
    for tag in DIAGNOSTICS[:-3]:
        if tag + ":" in result.stderr or tag + ":" in result.stdout:
            return tag
    return "exit_mismatch" if case is not None else "command_failed"


def validate(source, plan, cases, gate):
    report = {"gate": gate, "executed": [], "failed": [], "passed": False}
    for layer in ("build", "unit"):
        if layer == "unit":
            result, evidence = measure(
                observe, source, plan["image"], plan[layer], plan.get("unit_ids")
            )
            report["unit_evidence"] = evidence
            if not result.returncode and evidence["complete"] is False:
                return dict(report, layer=layer, diagnostic="unit_incomplete")
        else:
            result = observe(source, plan["image"], plan[layer])
        if result.returncode:
            return dict(
                report,
                layer=layer,
                exit_code=result.returncode,
                diagnostic=_diagnose(result),
            )
    for key in gate:
        case = cases[key]
        result = observe(source, plan["image"], case["argv"])
        report["executed"].append(key)
        if (result.returncode, result.stdout, result.stderr) != (
            case.get("exit", 0),
            case["stdout"],
            case.get("stderr", ""),
        ):
            report["failed"].append(key)
            report.setdefault("diagnostic", _diagnose(result, case))
    return dict(report, layer="oracle", passed=not report["failed"])
