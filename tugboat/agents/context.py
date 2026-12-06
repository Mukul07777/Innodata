"""What the agents read about the repository: source at the base commit and the code map.

Source comes from the upstream clone in .cache/upstream/<repo> through `git show <base>:<path>`,
so it is exactly the code in the task image, and nothing from that clone is ever run here.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
from functools import lru_cache
from pathlib import Path

from tugboat.config import ROOT, path, settings

# The parts of the repository a task can change, from tugboat.toml [parts]; Tugboat's own taxonomy of
# change kinds and requirement types.
PARTS = list(settings()["parts"])
KINDS = ["new-capability", "new-rule", "new-interaction", "opt-in-change"]
REQUIREMENT_TYPES = ["core", "precedence", "error-text", "edge-case", "interaction", "compatibility"]


def fill(text: str) -> str:
    """A prompt with the repository's names put in, from tugboat.toml [repo]: {repo} (its name),
    {import_name} (what a test imports) and {test_runner} (how a test drives a command)."""
    repo = settings()["repo"]
    return (text.replace("{repo}", repo["name"]).replace("{import_name}", repo["import_name"])
            .replace("{test_runner}", repo["test_runner"]))


def cache() -> Path:
    return ROOT / ".cache" / "upstream" / settings()["repo"]["name"]


@lru_cache(maxsize=64)
def source(rel: str) -> str:
    """A file of the repository at the base commit."""
    base = settings()["repo"]["base_commit"]
    out = subprocess.run(["git", "-C", str(cache()), "show", f"{base}:{rel}"], capture_output=True, check=True)
    return out.stdout.decode("utf-8", "replace")


def modules_for(part: str) -> list[str]:
    """The files an agent reads for a part: [parts] <part>.modules inside [repo] package."""
    repo = settings()["repo"]
    mods = settings()["parts"].get(part, {}).get("modules") or repo["default_modules"]
    return [f"{repo['package']}/{m}" for m in mods]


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
    """The shared first block of every system prompt for one part of the library: identical for every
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


def tokens(text: str) -> int:
    """A token count on the safe side (code runs about 3.5 characters a token)."""
    return len(text) * 2 // 7 + 1


STOP = set("""the and for that this with from when have has are was were will would should could not but its
into than then them they their there these those what which while where each every some such only also
more most other same over under about after before must may can does done like just your you our out
self none true false return value values given give gives used uses using use new old any all one two""".split())
FILE = re.compile(r"<file path=\"([^\"]+)\">\n(.*?)\n</file>", re.S)


def words(text: str) -> set[str]:
    """The identifiers and long words of a text, lower-cased, without the commonest English words."""
    found = set()
    for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", text):
        w = w.lower()
        found.add(w)
        found.update(p for p in w.split("_") if len(p) > 2)
    return found - STOP


def units(text: str) -> list[tuple[str, int, int, str]]:
    """(name, first line, last line, class line) of every function and method of a source file."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    out = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append((node.name, node.lineno, node.end_lineno or node.lineno, ""))
        elif isinstance(node, ast.ClassDef):
            header = text.splitlines()[node.lineno - 1]
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    first = min([sub.lineno, *(d.lineno for d in sub.decorator_list)])
                    out.append((f"{node.name}.{sub.name}", first, sub.end_lineno or sub.lineno, header))
    return out


def trim_context(block: str, focus: str, room: int) -> str:
    """The repository block cut to at most `room` tokens: the code map, then the functions and
    methods that share the most identifiers with `focus` (the station's prompt), in file order.
    Used for providers whose per-minute token limit is smaller than whole modules."""
    if tokens(block) <= room:
        return block
    head = block.split("<file path=", 1)[0]
    opening, close = block.split("\n", 1)[0], "</repository>"
    if tokens(head) + 40 > room // 2:  # the code map would crowd out the code itself: leave it out
        head = opening + "\n"
    if tokens(head) + 80 > room:  # no room for any code
        return opening + "\n(source left out to fit the provider's token limit)\n" + close
    want = words(focus)
    named = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+", focus))
    classes = set(re.findall(r"\b[A-Z][A-Za-z0-9_]+\b", focus))
    # functions the request calls ("show()") or names in snake_case ("wrap_text", "get_help_record")
    called = set(re.findall(r"\b([a-z_][A-Za-z0-9_]*)\(", focus)) | set(re.findall(r"\b[a-z]+_[a-z0-9_]+\b", focus))
    scored = []
    for rel, text in FILE.findall(block):
        lines = text.splitlines()
        for name, a, b, header in units(text):
            body = "\n".join(lines[a - 1:b])
            score = len(want & words(body)) + 3 * len(want & words(name))
            # code the request names outright comes first: "ClickException.show", or the constructor
            # of a class it names, is what the change edits, however few words it shares
            if name in named or any(n.endswith("." + name) for n in named):
                score += 1000
            elif name.endswith(".__init__") and name.rsplit(".", 1)[0] in classes:
                score += 500
            elif "." in name and name.split(".")[0] in classes and name.rsplit(".", 1)[1] in called:
                score += 300  # "show()" of a class the request names
            elif "." not in name and name in called:
                score += 300  # a module-level function the request names
            if score:
                scored.append((-score, rel, a, b, name, header, body))
    scored.sort(key=lambda s: (s[0], s[1], s[2]))
    # the code the request names matters more than the map of everything else: when it would not fit
    # beside the code map, the map goes
    must = sum(tokens(s[6]) + 40 for s in scored if -s[0] >= 300)
    if must and tokens(head) + 40 + must > room and head != opening + "\n":
        head = opening + "\n"
    left = room - tokens(head) - 40
    chosen: dict[str, list] = {}
    for neg, rel, a, b, name, header, body in scored:
        piece = (f"{header}\n    ...\n" if header else "") + body
        cost = tokens(piece) + 20
        if cost <= left:
            chosen.setdefault(rel, []).append((a, b, name, piece))
            left -= cost
    out = [head.rstrip("\n"),
           "<note>Excerpts: the functions and methods most related to this request, to fit a token limit. "
           "A method is shown under its class line and a \"...\" line that stand for code left out: "
           "never copy those two lines into a search block.</note>"]
    for rel in chosen:
        out.append(f"<file path=\"{rel}\" excerpt=\"true\">")
        for a, b, name, piece in sorted(chosen[rel]):
            out.append(f"# {name}, lines {a}-{b}\n{piece}")
        out.append("</file>")
    out.append(close)
    return "\n".join(out)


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
