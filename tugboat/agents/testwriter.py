"""Test Writer: hidden feature and guard tests from the spec alone, never from the patch.

Feature tests fail at the base commit and pass once the feature is right. Guard tests pass both
before and after: they protect old behaviour next to the change. Every test's docstring starts with
the requirements it checks ("R2: ..." or "R1, R4: ..."), which G6 traces.

The writer and the builder never see each other's work. When they disagree, the triage judge (see
judge.py) decides which side is wrong, and the writer gets the judge's reasons in words, never code
from the patch.
"""

from __future__ import annotations

import ast
import re

from tugboat.agents.context import example_task, repo_context
from tugboat.config import settings
from tugboat.model import Model, ModelError, system_blocks

FILES = {"type": "array", "items": {
    "type": "object",
    "properties": {"file": {"type": "string"}, "source": {"type": "string"}},
    "required": ["file", "source"], "additionalProperties": False}}

TESTS_SCHEMA = {
    "type": "object",
    "properties": {"feature_tests": FILES, "guard_tests": FILES, "notes": {"type": "string"}},
    "required": ["feature_tests", "guard_tests", "notes"],
    "additionalProperties": False,
}

WRITER = """You are the Test Writer of Tugboat. You write the hidden tests for a coding task from its
statement alone. You never see an implementation, and you must not guess at one: test only what the
statement fixes.

Two kinds of tests:
- feature tests fail on the library as it is (the code you were given) and pass once every
  requirement holds;
- guard tests pass on the library as it is and must keep passing: they pin the old behaviour right
  next to the change, so an implementation that breaks it scores zero.

Rules:
- Plain pytest functions, no classes. Each module starts with a one-line docstring. Every test's
  docstring starts with the requirement ids it checks and a colon, such as "R2: ..." or
  "R1, R4: ...". Guard tests name the compatibility or edge-case requirement they protect.
- At least two feature tests per requirement, each checking one thing; ten to twenty feature tests
  and five to ten guard tests in all.
- Use only the public interface from the statement and click's existing public API. Use
  click.testing.CliRunner or io streams; use tmp_path and monkeypatch for files and environment.
- Deterministic and offline: no network, no sleeping, no randomness, no real terminal, no reliance
  on the order of dict keys or on the width of the console.
- Compare exact text only where the statement fixes it. Elsewhere check exit codes, exception types
  and whether a value appears.
- Name the files test_tugboat_<task>_feature.py and test_tugboat_<task>_guard.py, with <task> in
  snake case. Test names start with test_ and are unique across both files.
- Import only pytest, click and the standard library."""


def snake(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def problems(files: dict[str, str], requirement_ids: set[str]) -> list[str]:
    """What is wrong with a set of test files, before any container runs them."""
    found, names = [], set()
    for fname, src in files.items():
        if not re.fullmatch(r"test_tugboat_[a-z0-9_]+\.py", fname):
            found.append(f"{fname}: the file name must look like test_tugboat_<task>_feature.py")
        try:
            tree = ast.parse(src)
        except SyntaxError as e:
            found.append(f"{fname}: does not parse ({e.msg}, line {e.lineno})")
            continue
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                for m in mods:
                    top = m.split(".")[0]
                    if top not in {"pytest", "click", "io", "os", "sys", "re", "json", "pathlib", "textwrap",
                                   "typing", "enum", "dataclasses", "datetime", "decimal", "functools",
                                   "itertools", "collections", "contextlib", "warnings", "__future__"}:
                        found.append(f"{fname}: imports {m}, which the task image may not have")
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                if node.name in names:
                    found.append(f"{fname}: {node.name} is defined twice")
                names.add(node.name)
                doc = ast.get_docstring(node) or ""
                tags = re.findall(r"R\d+", doc.split(":", 1)[0]) if ":" in doc else []
                if not tags:
                    found.append(f"{fname}: {node.name} has no requirement tag at the start of its docstring")
                unknown = sorted(set(tags) - requirement_ids)
                if unknown:
                    found.append(f"{fname}: {node.name} names {', '.join(unknown)}, which the statement lacks")
    return found


def as_files(answer: dict) -> tuple[dict[str, str], dict[str, str]]:
    feature = {f["file"].split("/")[-1]: f["source"].rstrip() + "\n" for f in answer["feature_tests"]}
    guard = {f["file"].split("/")[-1]: f["source"].rstrip() + "\n" for f in answer["guard_tests"]}
    return feature, guard


def system(spec: dict) -> list[dict]:
    ex = example_task()
    style = (f"<house_style>\nHidden tests for another task, in the house style:\n{ex['feature']}\n"
             f"{ex['guard']}\n</house_style>" if ex else "")
    return system_blocks(repo_context(spec["surface"]), WRITER + "\n\n" + style)


def write(model: Model, spec: dict, instruction: str, task: str, feedback: str = "",
          current: tuple[dict, dict] | None = None, attempts: int = 2) -> tuple[dict, dict]:
    """(feature tests, guard tests) as {file name: source}. With feedback, the current tests are
    revised. A set that fails the local checks is sent back once with the problems listed."""
    gen = settings()["models"]["generator"]
    ids = {r["id"] for r in spec["requirements"]}
    prompt = f"<statement>\n{instruction}</statement>\n\nThe task is called {spec['name']}."
    if current:
        shown = "\n\n".join(f"<file name=\"{n}\">\n{s}</file>" for n, s in {**current[0], **current[1]}.items())
        prompt += (f"\n\nYour current tests:\n{shown}\n\nWhat the checks found:\n{feedback}\n\n"
                   "Return the full revised set of both files.")
    else:
        prompt += " Write its feature and guard tests."
    for _ in range(attempts):
        feature, guard = as_files(model.json(task, "tests", gen, system(spec), prompt, TESTS_SCHEMA))
        found = problems({**feature, **guard}, ids)
        if not found and feature and guard:
            return feature, guard
        listing = "\n".join(f"- {p}" for p in found) or "- one of the two files is empty"
        shown = "\n\n".join(f"<file name=\"{n}\">\n{s}</file>" for n, s in {**feature, **guard}.items())
        prompt = (f"<statement>\n{instruction}</statement>\n\nThe task is called {spec['name']}.\n\n"
                  f"Your tests:\n{shown}\n\nThey break these rules:\n{listing}\n\nReturn the full corrected set.")
    raise ModelError(f"{task}: the test writer's files still break the rules: {'; '.join(found[:5])}")
