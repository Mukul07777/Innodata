"""The Dock: fills the templates for the five parts of a task package from tugboat.toml and a spec.

    task.toml                      Harbor's schema 1.4, with Tugboat's metadata and separate verifier
    environment/Dockerfile         the repository at the base commit, with pinned tools
    instruction.md                 the only file the agent sees
    solution/solve.sh + .patch     the reference solution, applied by Harbor's oracle agent
    tests/                         test.sh, the harness, hidden feature and guard tests, the two lists
                                   and a pristine copy of the repository's own tests (regression/)

Templates live in tugboat/dock/templates and use @@key@@ placeholders, so shell, TOML and Python
syntax never clash with them. The Dockerfile template uses {key}, as it has no braces of its own.
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import tarfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from tugboat import __version__
from tugboat.config import settings
from tugboat.config import workdir as config_workdir

TEMPLATES = Path(__file__).with_name("templates")
STATIC = ("tests/harness/pytest.ini", "tests/harness/score.py", "tests/harness/tugboat_plugin.py")


def dockerfile() -> str:
    """The task image's Dockerfile: the repository at the base commit, with pinned tools."""
    s = settings()
    repo, image = s["repo"], s["image"]
    return (TEMPLATES / "Dockerfile").read_text(encoding="utf-8").format(
        base_image=image["base"], url=repo["url"], base_commit=repo["base_commit"], pytest=image["pytest"],
        packages=" ".join(image["packages"]), workdir=config_workdir())


@dataclass
class TaskSpec:
    """Everything that makes one task: what the agent reads, the reference and the hidden tests."""

    name: str                               # folder name, such as no-color-env
    description: str                        # one line
    keywords: list[str]
    upstream_request: str                   # the feature request's URL, or "" for a mined idea
    surface: str                            # part of the repository, such as terminal-output
    change_kind: str                        # kind of change, such as environment-rule
    instruction: str                        # instruction.md
    solution_patch: str                     # the reference patch, a git diff from the base commit
    feature_tests: dict[str, str]           # file name -> source; fail at base, pass after
    guard_tests: dict[str, str]             # file name -> source; pass before and after
    difficulty: str = "unmeasured"
    generator: str = f"tugboat {__version__}"
    models: list[str] = field(default_factory=list)

    @classmethod
    def from_task(cls, task: Path) -> TaskSpec:
        """Read a task folder back into the spec that makes it."""
        meta = tomllib.loads((task / "task.toml").read_text(encoding="utf-8"))
        info, m = meta.get("task", {}), meta.get("metadata", {})

        def tests(kind):
            return {p.name: p.read_text(encoding="utf-8") for p in sorted((task / "tests" / kind).glob("*.py"))}

        return cls(name=task.name, description=info.get("description", ""), keywords=info.get("keywords", []),
                   upstream_request=m.get("upstream_request", ""), surface=m.get("surface", ""),
                   change_kind=m.get("change_kind", ""),
                   instruction=(task / "instruction.md").read_text(encoding="utf-8"),
                   solution_patch=(task / "solution" / "solution.patch").read_text(encoding="utf-8"),
                   feature_tests=tests("feature"), guard_tests=tests("guard"),
                   difficulty=m.get("difficulty", "unmeasured"), generator=m.get("generator", ""),
                   models=list(m.get("models", [])))


def toml_value(v) -> str:
    if isinstance(v, list):
        return "[" + ", ".join(json.dumps(x, ensure_ascii=False) for x in v) + "]"
    return json.dumps(v, ensure_ascii=False)


def render(template: str, values: dict) -> str:
    text = (TEMPLATES / template).read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace(f"@@{key}@@", value)
    if "@@" in text:
        raise ValueError(f"{template}: a placeholder was left unfilled")
    return text


def files_for(spec: TaskSpec) -> dict[str, str]:
    """Every file of the task except the two test lists and the regression copy."""
    s = settings()
    repo = s["repo"]
    workdir = config_workdir()
    toml = render("task.toml", {
        "task_name": toml_value(f"tugboat/{repo['name']}-{spec.name}"),
        "description": toml_value(spec.description), "keywords": toml_value(spec.keywords),
        "base_commit": toml_value(repo["base_commit"]), "base_commit_raw": repo["base_commit"],
        "url": toml_value(repo["url"]), "tag": toml_value(repo["tag"]), "license": toml_value(repo["license"]),
        "upstream_request": toml_value(spec.upstream_request), "surface": toml_value(spec.surface),
        "change_kind": toml_value(spec.change_kind), "difficulty": toml_value(spec.difficulty),
        "generator": toml_value(spec.generator), "models": toml_value(spec.models),
        "canary": toml_value(s["dock"]["canary"]), "workdir": workdir,
    })
    files = {
        "task.toml": toml,
        "environment/Dockerfile": dockerfile(),
        "instruction.md": spec.instruction,
        "solution/solution.patch": spec.solution_patch,
        "solution/solve.sh": render("solution/solve.sh", {"repo_name": repo["name"], "workdir": workdir}),
        "tests/test.sh": render("tests/test.sh", {"workdir": workdir}),
    }
    files.update({f: (TEMPLATES / f).read_text(encoding="utf-8") for f in STATIC})
    files.update({f"tests/feature/{n}": src for n, src in spec.feature_tests.items()})
    files.update({f"tests/guard/{n}": src for n, src in spec.guard_tests.items()})
    return files


def copy_regression(dest: Path, cache: Path) -> int:
    """A pristine copy of the repository's own tests at the base commit, with its licence."""
    repo = settings()["repo"]
    base = repo["base_commit"]
    archive = subprocess.run(["git", "-C", str(cache), "-c", "core.autocrlf=false", "archive", base, "tests"],
                             check=True, capture_output=True).stdout
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    count = 0
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar.getmembers():
            if member.isfile() and member.name.startswith("tests/"):
                target = dest / member.name[len("tests/"):]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(tar.extractfile(member).read())
                count += 1
    licence = subprocess.run(["git", "-C", str(cache), "show", f"{base}:LICENSE.txt"], check=True,
                             capture_output=True).stdout
    (dest / f"LICENSE.{repo['name']}.txt").write_bytes(licence)
    return count


def package(spec: TaskSpec, tasks_dir: Path, cache: Path | None = None, keep_lists: bool = True) -> Path:
    """Write the task folder. The two test lists start empty (G3 fills them) unless kept from before."""
    task = tasks_dir / spec.name
    lists = {}
    for name in ("fail_to_pass.json", "pass_to_pass.json"):
        old = task / "tests" / name
        lists[f"tests/{name}"] = old.read_text(encoding="utf-8") if keep_lists and old.exists() else "[]\n"
    for d in ("environment", "solution", "tests/feature", "tests/guard", "tests/harness"):
        shutil.rmtree(task / d, ignore_errors=True)
    for rel, text in {**files_for(spec), **lists}.items():
        p = task / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    if cache is not None:
        copy_regression(task / "tests" / "regression", cache)
    return task
