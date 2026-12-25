"""Generate a separate signature-only Python target; never overwrite user files."""

import ast
from uuid import uuid4

from ..corpus import digest
from ..migration import _copy


def _interfaces(body):
    result = []
    for node in body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            result.append(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            node.body = ast.parse("raise NotImplementedError()").body
            result.append(node)
        elif isinstance(node, ast.ClassDef):
            node.body = _interfaces(node.body) or [ast.Pass()]
            result.append(node)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            node.value = None
            result.append(node)
    return result


def generate(run, scope):
    target = run / "codemeepo" / ("skeleton-" + uuid4().hex)
    _copy(run / "before", target)
    for path in sorted({v["path"] for v in scope["units"].values()}):
        file = target / path
        tree = ast.parse(file.read_bytes())
        tree.body = _interfaces(tree.body)
        text = ast.unparse(ast.fix_missing_locations(tree)) + "\n"
        compile(text, path, "exec")
        file.write_text(text, encoding="utf-8")
    return {"snapshot": str(target.relative_to(run)), "hashes": digest(target)}
