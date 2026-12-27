"""Static Python pilot: identity mapping, local import ordering and structural parity."""

import ast
import graphlib
import json
from pathlib import Path

from ..corpus import digest


def _stub(body):
    for stmt in body:
        if isinstance(stmt, ast.Pass):
            continue
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
            continue
        if isinstance(stmt, ast.Raise) and stmt.exc:
            error = stmt.exc.func if isinstance(stmt.exc, ast.Call) else stmt.exc
            if ast.unparse(error).split(".")[-1] == "NotImplementedError":
                continue
        if isinstance(stmt, ast.Return) and (
            not stmt.value
            or ast.unparse(stmt.value) in ("...", "NotImplemented", "None")
        ):
            continue
        return False
    return True


def _symbols(tree, path):
    entries = {}

    def visit(node, name):
        key = f"{path}::{name}"
        if key in entries:
            raise ValueError(f"重复定义，无法唯一映射: {key}")
        signature = ""
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            signature = (
                ast.unparse(node.args)
                + " -> "
                + (ast.unparse(node.returns) if node.returns else "")
            )
        if isinstance(node, ast.ClassDef):
            signature = ",".join(map(ast.unparse, node.bases))
        entries[key] = {
            "path": path,
            "line": getattr(node, "lineno", 1),
            "kind": type(node).__name__,
            "signature": signature,
            "decorators": [ast.unparse(d) for d in getattr(node, "decorator_list", [])],
            "stub": _stub(node.body),
        }
        if isinstance(node, (ast.Module, ast.ClassDef)):
            for child in node.body:
                if isinstance(
                    child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                ):
                    visit(child, f"{name}.{child.name}" if name else child.name)

    visit(tree, "")
    return entries


def _imports(tree, path):
    package = list(Path(path).parts[:-1])
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            prefix = package[: len(package) - node.level + 1] if node.level else []
            base = [*prefix, *([node.module] if node.module else [])]
            yield ".".join(base)
            for alias in node.names:
                yield ".".join([*base, alias.name])


class _Calls(ast.NodeVisitor):
    """Collect lexical edges, tagging unresolved calls instead of guessing types."""

    def __init__(self, path):
        self.path = path
        self.stack = []
        self.edges = []
        self.aliases = {}

    def visit_ImportFrom(self, node):
        if node.module and not node.level:
            for name in node.names:
                self.aliases[name.asname or name.name] = f"{node.module}.{name.name}"

    def visit_Import(self, node):
        for alias in node.names:
            if alias.asname:
                self.aliases[alias.asname] = alias.name

    def visit_FunctionDef(self, node):
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef

    def visit_Call(self, node):
        expr = node.func
        attrs = []
        while isinstance(expr, ast.Attribute):
            attrs.insert(0, expr.attr)
            expr = expr.value
        target = None
        if isinstance(expr, ast.Name):
            prefix = self.aliases.get(expr.id, expr.id)
            if expr.id in ("self", "cls") and len(self.stack) > 1:
                prefix = ".".join(self.stack[:-1])
            target = ".".join([prefix, *attrs])
        self.edges.append(
            {
                "caller": self.path + "::" + ".".join(self.stack),
                "callee": target,
                "line": node.lineno,
            }
        )
        self.generic_visit(node)


def _resolve_calls(symbols, edges):
    names = {}
    for key, item in symbols.items():
        module = item["path"][:-3].replace("/", ".").removesuffix(".__init__")
        names[module + "." + key.partition("::")[2]] = key
    for edge in edges:
        name = edge["callee"]
        if name:
            local = edge["caller"].partition("::")[0] + "::" + name
            edge["target_id"] = local if local in symbols else names.get(name)
        else:
            edge["target_id"] = None
    return edges


def inventory(root):
    files = digest(root)
    symbols, imports, errors = {}, {}, {}
    edges = []
    for path in files:
        if not path.endswith(".py"):
            continue
        try:
            tree = ast.parse((root / path).read_bytes(), filename=path)
            symbols.update(_symbols(tree, path))
            imports[path] = sorted(set(_imports(tree, path)))
            calls = _Calls(path)
            calls.visit(tree)
            edges.extend(calls.edges)
        except (SyntaxError, ValueError, UnicodeError) as exc:
            errors[path] = str(exc)
    return {
        "files": files,
        "symbols": symbols,
        "imports": imports,
        "errors": errors,
        "calls": _resolve_calls(symbols, edges),
    }


def _ordered_groups(imports):
    modules = {}
    for path in imports:
        name = path[:-3].replace("/", ".").removesuffix(".__init__")
        if name in modules:
            raise ValueError(f"模块名冲突: {name}")
        modules[name] = path
    deps = {}
    for path, names in imports.items():
        deps[path] = {modules[n] for n in names if n in modules} - {path}
    # Contract cycles until the graph is a DAG, preserving dependencies of every member.
    groups = {p: (p,) for p in deps}
    while True:
        try:
            order = list(
                graphlib.TopologicalSorter(
                    {p: sorted(deps[p]) for p in sorted(deps)}
                ).static_order()
            )
            return [(list(groups[p]), sorted(deps[p])) for p in order]
        except graphlib.CycleError as exc:
            cycle = set(exc.args[1])
            leader = min(cycle)
            members = sorted(x for p in cycle for x in groups.pop(p))
            edges = set().union(*(deps.pop(p) for p in cycle)) - cycle
            groups[leader], deps[leader] = tuple(members), edges
            for links in deps.values():
                if links & cycle:
                    links.difference_update(cycle)
                    links.add(leader)


def prepare(raw, config, cases):
    excluded = config.get("exclude", {})
    if (
        not isinstance(excluded, dict)
        or not set(excluded) <= raw["files"].keys()
        or not all(
            isinstance(reason, str) and reason.strip() for reason in excluded.values()
        )
    ):
        raise ValueError("排除项必须存在且附审批理由")
    errors = raw["errors"].keys() - excluded.keys()
    if errors:
        raise ValueError(f"存在未解析的 Python 文件: {sorted(errors)}")
    imports = {p: names for p, names in raw["imports"].items() if p not in excluded}
    if not imports or not config["brief"].strip():
        raise ValueError("需要非空 Python 范围与迁移说明")
    units = {k: v for k, v in raw["symbols"].items() if v["path"] in imports}
    scope = {
        "units": units,
        "excluded": excluded,
        "non_python": sorted(
            p for p in raw["files"] if not p.endswith(".py") and p not in excluded
        ),
    }
    smoke = config["smoke_tests"]
    if not isinstance(smoke, list) or not smoke or not set(smoke) <= cases.keys():
        raise ValueError("需要已有的启动测试 ID")
    if any(
        not isinstance(v.get("covers"), list)
        or not all(isinstance(p, str) for p in v["covers"])
        for k, v in cases.items()
        if k not in smoke
    ):
        raise ValueError("covers 必须为模块路径列表")
    ownership = {
        k: set(v.get("covers", [])) for k, v in cases.items() if k not in smoke
    }
    if (
        not ownership
        or set().union(*ownership.values()) != set(imports)
        or not all(ownership.values())
    ):
        raise ValueError("非启动 Oracle 的 covers 必须覆盖且仅覆盖范围内模块")
    groups = _ordered_groups(imports)
    ranks = {p: i for i, (paths, _) in enumerate(groups, 1) for p in paths}
    steps = [
        {
            "id": "M0",
            "instructions": "保留现有逻辑，仅检查并修复构建和启动，不提前实现迁移。",
            "write_paths": sorted(imports),
            "introduced_tests": sorted(set(smoke)),
            "depends_on": [],
        }
    ]
    for i, (paths, deps) in enumerate(groups, 1):
        tests = sorted(
            k for k, targets in ownership.items() if max(ranks[p] for p in targets) == i
        )
        if not tests:
            raise ValueError(f"缺少可独立验证的门禁: {paths}")
        ids = sorted(k for k, v in units.items() if v["path"] in paths)
        steps.append(
            {
                "id": f"M{i}",
                "instructions": config["brief"]
                + "；保持以下模块和符号逐一对应，保留签名："
                + json.dumps(ids, ensure_ascii=False),
                "units": [{"source_id": k, "target_id": k} for k in ids],
                "write_paths": paths,
                "introduced_tests": tests,
                "depends_on": ["M0", *sorted({f"M{ranks[p]}" for p in deps})],
            }
        )
    plan = {
        k: config[k]
        for k in (
            "image",
            "build",
            "unit",
            "unit_ids",
            "attempt_budget",
            "total_attempt_budget",
            "skip_on_give_up",
            "final_repair_budget",
        )
        if k in config
    }
    if type(config.get("skeleton", False)) is not bool:
        raise ValueError("skeleton 必须是布尔值")
    if config.get("skeleton"):
        unit = config.get("incremental_unit")
        if (
            not isinstance(unit, list)
            or not unit
            or not all(isinstance(v, str) and v for v in unit)
        ):
            raise ValueError("骨架模式需配置独立 incremental_unit 命令")
        plan.update(skeleton=True, incremental_unit=unit)
        steps[0]["instructions"] = "签名骨架仅修复导入和启动接缝，不初始化业务实现。"
    budget = config.get("parity_budget", 2)
    if type(budget) is not int or not 0 <= budget <= 20:
        raise ValueError("parity_budget")
    plan.update(
        milestones=steps,
        parity_budget=budget,
        mapping_policy="strict_1to1",
        brief=config["brief"],
    )
    return scope, plan


def audit(scope, root):
    target = inventory(root)
    rows = []
    for key, src in scope["units"].items():
        dst = target["symbols"].get(key)
        if src["path"] in target["errors"]:
            status = "uncertain"
        elif not dst:
            status = "missing"
        elif dst["stub"] and (
            not src["stub"] or src["kind"] in ("FunctionDef", "AsyncFunctionDef")
        ):
            status = "stub"
        elif any(src[k] != dst[k] for k in ("kind", "signature", "decorators")):
            status = "partial"
        else:
            status = "matched"
        rows.append(
            {
                "source_id": key,
                "target_id": key if dst else None,
                "status": status,
                "source_line": src["line"],
                "expected_signature": src["signature"],
                "actual_signature": dst["signature"] if dst else None,
                "target_line": dst["line"] if dst else None,
            }
        )
    gaps = [r for r in rows if r["status"] != "matched"]
    return {
        "complete": not gaps,
        "rows": rows,
        "gaps": gaps,
        "snapshot": target["files"],
        "kind": "structural",
    }
