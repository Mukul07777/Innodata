"""What the agents read about the repository: source at the base commit and the code map.

Source comes from the upstream clone in .cache/upstream/<repo> through `git show <base>:<path>`,
so it is exactly the code in the task image, and nothing from that clone is ever run here.
"""

from __future__ import annotations

import json
import subprocess
from functools import lru_cache
from pathlib import Path

from tugboat.config import ROOT, path, settings

PARTS = ["parser", "types", "help", "errors", "terminal-output", "prompts", "shell-completion", "testing",
         "context"]
KINDS = ["new-capability", "new-rule", "new-interaction", "opt-in-change"]
REQUIREMENT_TYPES = ["core", "precedence", "error-text", "edge-case", "interaction", "compatibility"]

# The modules an agent reads for each part of click (the package is src/click).
MODULES = {
    "parser": ["parser.py", "core.py"],
    "types": ["types.py", "core.py"],
    "help": ["formatting.py", "core.py"],
    "errors": ["exceptions.py", "core.py"],
    "terminal-output": ["utils.py", "_compat.py", "termui.py", "globals.py"],
    "prompts": ["termui.py", "_termui_impl.py", "types.py"],
    "shell-completion": ["shell_completion.py", "core.py"],
    "testing": ["testing.py", "utils.py"],
    "context": ["core.py", "globals.py", "decorators.py"],
}


def cache() -> Path:
    return ROOT / ".cache" / "upstream" / settings()["repo"]["name"]


@lru_cache(maxsize=64)
def source(rel: str) -> str:
    """A file of the repository at the base commit."""
    base = settings()["repo"]["base_commit"]
    out = subprocess.run(["git", "-C", str(cache()), "show", f"{base}:{rel}"], capture_output=True, check=True)
    return out.stdout.decode("utf-8", "replace")


def modules_for(part: str) -> list[str]:
    return [f"src/click/{m}" for m in MODULES.get(part, ["core.py"])]


@lru_cache(maxsize=1)
def code_map() -> dict:
    p = path("evidence") / "chart" / "code_map.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def code_map_summary() -> str:
    """The public names and the extension points, short enough for every prompt."""
    m = code_map()
    if not m:
        return ""
    lines = ["Exported names: " + ", ".join(m.get("exported", []))]
    for ep in m.get("extension_points", []):
        methods = sorted(set(ep.get("public_methods", [])))
        lines.append(f"- {ep['class']} ({ep['module']}): {', '.join(methods) if methods else '(no public methods)'}")
    return "\n".join(lines)


def repo_context(part: str, extra: list[str] | None = None) -> str:
    """The shared first block of every system prompt for one part of click: identical for every
    station and seed in that part, so prompt caching pays for it once."""
    repo = settings()["repo"]
    files = list(dict.fromkeys(modules_for(part) + (extra or [])))
    parts = [f"<repository name=\"{repo['name']}\" tag=\"{repo['tag']}\" commit=\"{repo['base_commit']}\">",
             "<code_map>", code_map_summary(), "</code_map>"]
    for rel in files:
        try:
            text = source(rel)
        except subprocess.CalledProcessError:
            continue
        parts += [f"<file path=\"{rel}\">", text, "</file>"]
    parts.append("</repository>")
    return "\n".join(parts)


def example_task() -> dict:
    """The hand-built hero task, shown to the spec and test writers as the house style."""
    t = path("tasks") / "no-color-env"
    if not t.exists():
        return {}
    feature = sorted((t / "tests" / "feature").glob("*.py"))
    guard = sorted((t / "tests" / "guard").glob("*.py"))
    return {"instruction": (t / "instruction.md").read_text(encoding="utf-8"),
            "feature": feature[0].read_text(encoding="utf-8") if feature else "",
            "guard": guard[0].read_text(encoding="utf-8") if guard else ""}
