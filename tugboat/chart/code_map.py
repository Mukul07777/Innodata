"""The code map: every module, class and function of the package at the base commit.

Each entry has its qualified name (the same form as Python's co_qualname, so coverage keys match),
its line span, whether it is public, whether click exports it, its parameters, the first line of its
docstring and the environment variables it reads. Exported classes and their public methods are the
extension points the seed miner looks at.
"""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path


def git(cache: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cache), *args], check=True, capture_output=True,
                          encoding="utf-8", errors="replace").stdout


def exported_names(init_source: str) -> set[str]:
    """Names the package's __init__.py imports or lists in __all__."""
    names = set()
    for node in ast.walk(ast.parse(init_source)):
        if isinstance(node, ast.ImportFrom):
            names.update(a.asname or a.name for a in node.names)
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
            if isinstance(node.value, (ast.List, ast.Tuple)):
                names.update(e.value for e in node.value.elts if isinstance(e, ast.Constant))
    return names


def env_vars(node: ast.AST) -> list[str]:
    """Environment variables a function reads by literal name."""
    found = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
            f = n.func
            name = ast.unparse(f) if isinstance(f, (ast.Attribute, ast.Name)) else ""
            if name in ("os.environ.get", "os.getenv", "environ.get", "getenv"):
                found.add(n.args[0].value)
        elif isinstance(n, ast.Subscript) and ast.unparse(n.value) in ("os.environ", "environ"):
            if isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
                found.add(n.slice.value)
    return sorted(found)


def params(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    a = fn.args
    out = [p.arg for p in a.posonlyargs + a.args + a.kwonlyargs]
    if a.vararg:
        out.append("*" + a.vararg.arg)
    if a.kwarg:
        out.append("**" + a.kwarg.arg)
    return [p for p in out if p not in ("self", "cls")]


def map_module(path: str, source: str, exported: set[str]) -> dict:
    tree = ast.parse(source)
    private_module = Path(path).name.startswith("_") and Path(path).name != "__init__.py"
    items: list[dict] = []

    def visit(body, prefix: str, in_class: str | None, top: bool):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                qual = prefix + node.name
                private = private_module or any(part.startswith("_") and not part.startswith("__")
                                                for part in qual.replace(".<locals>", "").split("."))
                kind = "class" if isinstance(node, ast.ClassDef) else ("method" if in_class else "function")
                entry = {"name": qual, "kind": kind, "lines": [node.lineno, node.end_lineno],
                         "public": not private,
                         "exported": (top and node.name in exported) or (in_class in exported and not private),
                         "doc": (ast.get_docstring(node) or "").strip().split("\n")[0][:160]}
                if kind != "class":
                    entry["params"] = params(node)
                    if env := env_vars(node):
                        entry["env"] = env
                items.append(entry)
                if isinstance(node, ast.ClassDef):
                    visit(node.body, qual + ".", node.name if top else None, False)
                else:
                    visit(node.body, qual + ".<locals>.", None, False)

    visit(tree.body, "", None, True)
    # Lines that run as code: docstrings and other bare constants compile to nothing, so they never run.
    statements = sorted({n.lineno for n in ast.walk(tree) if isinstance(n, ast.stmt)
                         and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))})
    return {"path": path, "private": private_module, "lines": len(source.splitlines()),
            "statement_lines": statements, "items": items}


def build(cache: Path, commit: str, package: str = "src/click") -> dict:
    files = sorted(f for f in git(cache, "ls-tree", "-r", "--name-only", commit, "--", package).splitlines()
                   if f.endswith(".py"))
    init = git(cache, "show", f"{commit}:{package}/__init__.py")
    exported = exported_names(init)
    modules = [map_module(f, git(cache, "show", f"{commit}:{f}"), exported) for f in files]
    points = []
    for m in modules:
        for it in m["items"]:
            if it["kind"] == "class" and it["exported"]:
                methods = [i["name"].split(".")[-1] for i in m["items"]
                           if i["kind"] == "method" and i["name"].startswith(it["name"] + ".") and i["public"]]
                points.append({"class": it["name"], "module": m["path"], "public_methods": methods})
    return {"commit": commit, "package": package, "exported": sorted(exported), "modules": modules,
            "extension_points": points}
