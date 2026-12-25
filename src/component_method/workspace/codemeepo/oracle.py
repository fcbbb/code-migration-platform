"""Prepare independent Python black-box suites before a migration is allowed to start."""

import argparse
import ast
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from component_method.languages.contracts import stable_digest
from component_method.workflow.json_io import load_json

from .. import WorkspaceContext, migration
from .checks import observe
from .controller import _check_inputs
from .planning import inventory, prepare

# Only inputs are passed to the target process. Expected observations stay outside.
DRIVER = """import importlib,json,sys
module,name,args,kwargs=json.loads(sys.argv[1])
fn=getattr(importlib.import_module(module),name)
try:
    value=fn(*args,**kwargs)
except Exception as exc:
    result=['error',type(exc).__name__,str(exc)]
else:
    result=['ok',value]
print(json.dumps([result,args,kwargs],sort_keys=True,allow_nan=False))"""


def _test_file(path):
    return (
        "tests" in Path(path).parts
        or Path(path).name.startswith("test_")
        or path.endswith("_test.py")
    )


def _samples(source, raw):
    # Extract literal input vectors only, never assertion bodies or outputs.
    samples = {}
    for path in raw["imports"]:
        if not _test_file(path):
            continue
        tree = ast.parse((source / path).read_bytes())
        names = {
            a.asname or a.name: (node.module, a.name)
            for node in tree.body
            if isinstance(node, ast.ImportFrom) and node.module
            for a in node.names
        }
        for call in ast.walk(tree):
            if (
                not isinstance(call, ast.Call)
                or not isinstance(call.func, ast.Name)
                or call.func.id not in names
            ):
                continue
            try:
                args = [ast.literal_eval(a) for a in call.args]
                kwargs = {
                    k.arg: ast.literal_eval(k.value) for k in call.keywords if k.arg
                }
                if len(kwargs) != len(call.keywords):
                    continue
                json.dumps([args, kwargs], allow_nan=False)
            except (TypeError, ValueError):
                continue
            samples.setdefault(names[call.func.id], []).append((args, kwargs))
    return samples


def _vectors(node):
    types = {
        "int": [0, 1, -1],
        "str": ["", "sample", "中文"],
        "float": [0.0, 1.5, -1.0],
        "bool": [False, True, False],
    }
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    required = positional[: len(positional) - len(args.defaults)]
    if any(x is None for x in args.kw_defaults):
        return []
    if not required:
        return [([], {})]
    names = [ast.unparse(a.annotation) if a.annotation else "" for a in required]
    if not all(t in types for t in names):
        return []
    return [([types[t][i] for t in names], {}) for i in range(3)]


def probes(source, raw, excluded):
    samples = _samples(source, raw)
    seen = set()
    for path in raw["imports"]:
        if path in excluded:
            continue
        module = path[:-3].replace("/", ".").removesuffix(".__init__")
        if not all(s.isidentifier() for s in module.split(".")):
            continue
        for node in ast.parse((source / path).read_bytes()).body:
            if not isinstance(node, ast.FunctionDef) or node.name.startswith("_"):
                continue
            examples = samples.get((module, node.name), [])
            for args, kwargs in [*examples, *_vectors(node)]:
                payload = json.dumps([module, node.name, args, kwargs], sort_keys=True)
                if payload in seen:
                    continue
                seen.add(payload)
                yield {
                    "argv": ["python3", "-c", DRIVER, payload],
                    "covers": [path],
                    "symbols": [f"{path}::{node.name}"],
                    "origin": "source_test"
                    if (args, kwargs) in examples
                    else "signature",
                }


def _golden(source, image, probe):
    observations = []
    for _ in range(2):
        proc = observe(source, image, probe["argv"])
        if proc.returncode or max(len(proc.stdout), len(proc.stderr)) >= 65536:
            raise ValueError("源端探针执行失败或输出过大；请改用显式契约")
        observations.append((proc.stdout, proc.stderr))
    if observations[0] != observations[1]:
        raise ValueError("源端输出不稳定，不能冻结 Oracle")
    return dict(probe, stdout=proc.stdout, stderr=proc.stderr)


def build(ws, spec):
    if not os.getuid() or not os.getgid():
        raise RuntimeError("需使用非 root 用户及用户组")
    config = dict(spec["config"])
    image = config["image"]
    if not re.fullmatch("sha256:[0-9a-f]{64}", image):
        raise ValueError("必须固定镜像")
    config.setdefault("build", ["python3", "-m", "compileall", "-q", "."])
    config.setdefault("knowledge", {})
    with TemporaryDirectory() as temp:
        source = Path(temp) / "source"
        migration._snapshot(ws, ws.project(spec["project"]), source)
        raw = inventory(source)
        tests = [p for p in raw["imports"] if _test_file(p)]
        excluded = config.setdefault("exclude", {})
        for path in tests:
            excluded.setdefault(path, "源测试：保留供验证，不允许翻译")
        if tests:
            config.setdefault("unit", ["python3", "-m", "pytest", "-q", *tests])
        if "unit" not in config:
            raise ValueError("未发现源测试，请指定 unit 命令")
        for layer in ("build", "unit"):
            if observe(source, image, config[layer]).returncode:
                raise ValueError(f"源端 {layer} 未通过")
        cases = dict(spec.get("cases", {}))
        if not config.get("smoke_tests"):
            config["smoke_tests"] = ["build-smoke"]
            if "build-smoke" in cases:
                raise ValueError("保留的测试 ID")
            cases["build-smoke"] = _golden(
                source, image, {"argv": config["build"], "origin": "build"}
            )
        queue = list(spec.get("probes", []))
        if spec.get("discover", True):
            queue.extend(probes(source, raw, excluded))
        if len(queue) > 100:
            raise ValueError("自动探针超过 100 个，请缩小范围或显式指定 probes")
        for i, probe in enumerate(queue, 1):
            key = f"O{i:04d}"
            if key in cases:
                raise ValueError("探针 ID 冲突")
            cases[key] = _golden(source, image, probe)
        scope, plan = prepare(raw, config, cases)
        _check_inputs(plan, cases)
        for case in cases.values():
            for symbol in case.get("symbols", []):
                if symbol not in scope["units"] or scope["units"][symbol][
                    "path"
                ] not in case.get("covers", []):
                    raise ValueError("Oracle 符号与范围或覆盖模块不匹配")
        return {
            "project": spec["project"],
            "scenario": spec["scenario"],
            "config": config,
            "cases": cases,
            "source_digest": stable_digest(raw["files"]),
        }


def _exclusive(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as out:
        json.dump(data, out, ensure_ascii=False, indent=2)
    path.chmod(0o400)


def freeze(ws, ref, draft, approval):
    if not re.fullmatch("[A-Za-z0-9_-]{1,64}", ref) or stable_digest(draft) != approval:
        raise ValueError("配置名或批准摘要不匹配")
    target = ws.path(".agent", "codemeepo", ref + ".json")
    _exclusive(target, dict(draft, approved_sha256=approval))
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--approve")
    parser.add_argument("--ref")
    args = parser.parse_args()
    ws = WorkspaceContext(args.workspace)
    if args.spec and not args.approve and not args.ref:
        if args.draft.resolve().is_relative_to(ws.root):
            parser.error("请在工作区之外保存草稿")
        draft = build(ws, load_json(args.spec))
        _exclusive(args.draft, draft)
        print(
            f"pending_review cases={len(draft['cases'])} sha256={stable_digest(draft)}"
        )
    elif args.ref and args.approve and not args.spec:
        print(freeze(ws, args.ref, load_json(args.draft), args.approve))
    else:
        parser.error("先 --spec 构建，再使用 --approve 和 --ref 批准")


if __name__ == "__main__":
    main()
