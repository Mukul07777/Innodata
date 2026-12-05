"""Check G7: the feature is new upstream, and different from every other task.

Newness: the names the reference patch introduces (identifiers and name-like strings that the
repository's source at the base commit never uses; docstring prose is not read) are searched on
upstream main, in [repo] source_dirs and prose. Any hit means the feature may already exist, and the task fails. A plain
lowercase word counts only where upstream code uses it, since the docs use such words as prose. The
API the patch adds (classes, methods, parameters such as Option.__init__(separator), attributes set
on self), read with ast and never run, must also be absent from every source file on upstream main.

Spread: each task gets a behaviour fingerprint: its part of the library, its kind of change, the
functions its patch touches and the outputs its tests check. The distance to every other task must be
at least [gates] novelty_distance. A rewording check (TF-IDF similarity of the instructions plus overlap of touched functions)
catches the same task told in new words.

Upstream is read from a local cache (.cache/upstream/<repo>): git fetches it and git grep searches
it; nothing in it is ever run.
"""

from __future__ import annotations

import ast
import json
import keyword
import math
import re
import subprocess
import tempfile
import time
import tomllib
from collections import Counter
from pathlib import Path

from tugboat.config import settings, source_dirs



def gate_settings() -> dict:
    """tugboat.toml [gates]: novelty_distance (the least distance to every other task), rewording (the
    instruction similarity and touched-function overlap that mean "the same task") and
    fingerprint_weights."""
    return settings()["gates"]
OUTPUT_MARKERS = {
    "stdout": (r"\bcapsys\b", r"\bcapfd\b", r"\.getvalue\(\)", r"\bresult\.output\b", r"\bresult\.stdout\b"),
    "stderr": (r"\.err\b", r"\bresult\.stderr\b", r"\berr=True\b"),
    "exit code": (r"\bexit_code\b", r"\bSystemExit\b"),
    "exception": (r"\bpytest\.raises\b",),
    "files": (r"\btmp_path\b", r"\btmpdir\b", r"\.write_text\(", r"\.read_text\("),
    "environment": (r"\bsetenv\b", r"\bdelenv\b", r"\bos\.environ\b"),
    "terminal": (r"\bisatty\b",),
}


def git(cache: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cache), *args], check=True, capture_output=True,
                          encoding="utf-8", errors="replace").stdout


def upstream(cache: Path, url: str, base: str) -> str:
    """Fetch upstream main and the base commit into the cache; return main's commit id."""
    if not (cache / ".git").exists():
        cache.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", str(cache)], check=True)
        git(cache, "remote", "add", "origin", url)
    git(cache, "fetch", "-q", "--depth", "1", "origin", base)
    git(cache, "fetch", "-q", "--depth", "1", "origin", "main")
    return git(cache, "rev-parse", "FETCH_HEAD").strip()


def _code_part(line: str) -> str:
    """The line without its comment (a # outside quotes)."""
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote and line[i - 1] != "\\":
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            return line[:i]
    return line


def patched_files(patch: str, cache: Path, base: str) -> dict[str, str]:
    """{path: text after the patch} for every file the patch changes, from the base commit in the cache."""
    paths = sorted(set(re.findall(r"^\+\+\+ b/(\S+)", patch, re.M)))
    with tempfile.TemporaryDirectory() as tmp:
        for rel in paths:
            got = subprocess.run(["git", "-C", str(cache), "show", f"{base}:{rel}"], capture_output=True)
            if got.returncode == 0:  # a file the patch creates is left for git apply to make
                f = Path(tmp) / rel
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(got.stdout)
        (Path(tmp) / "fix.patch").write_text(patch, encoding="utf-8", newline="\n")
        subprocess.run(["git", "apply", "--unsafe-paths", "fix.patch"], cwd=tmp, check=True, capture_output=True)
        return {rel: (Path(tmp) / rel).read_text(encoding="utf-8") for rel in paths if (Path(tmp) / rel).exists()}


def docstring_lines(source: str) -> set[int]:
    """Line numbers of the module, class and function docstrings of a Python source."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out |= set(range(first.lineno, (first.end_lineno or first.lineno) + 1))
    return out


def added_names(patch: str, skip: dict[str, set[int]] | None = None) -> list[str]:
    """Identifiers and name-like string values on the patch's added lines in Python source files.
    skip: {path: line numbers in the patched file} not to read, such as docstrings, whose prose words
    are not names."""
    names, raw, current, n = set(), None, None, 0
    for line in patch.splitlines():
        if line.startswith("+++ "):
            raw = line[4:].strip()
            current = raw[2:] if raw.startswith("b/") else raw
        elif line.startswith("@@"):
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", line)
            n = int(m.group(1)) if m else 0
        elif line.startswith("+") and current:
            n += 1
            if not current.endswith(".py") or "/tests/" in raw or n - 1 in (skip or {}).get(current, ()):
                continue
            code = _code_part(line[1:])
            for s in re.findall(r"\"([A-Za-z_][\w.-]{3,})\"|'([A-Za-z_][\w.-]{3,})'", code):
                names.add(s[0] or s[1])
            code = re.sub(r"\"[^\"]*\"|'[^']*'", " ", code)
            names.update(w for w in re.findall(r"[A-Za-z_]\w{3,}", code) if not keyword.iskeyword(w))
        elif not line.startswith(("-", "\\")):
            n += 1
    return sorted(names)


def grep(cache: Path, commit: str, name: str, paths: list[str]) -> list[str]:
    r = subprocess.run(["git", "-C", str(cache), "grep", "-l", "-w", "-F", "-e", name, commit, "--", *paths],
                       capture_output=True, encoding="utf-8", errors="replace")
    return [line.split(":", 1)[1] for line in r.stdout.splitlines() if ":" in line]


def where(name: str) -> list[str]:
    """Where upstream a new name counts as found. A plain lowercase word (often a local variable,
    such as "listed") is everyday prose in the docs, so only upstream code counts for it; a
    distinctive name (help_section, NO_COLOR, _show_notes) counts in the docs and changelog too."""
    code, prose = source_dirs(), list(settings()["repo"]["prose"])
    return code if name.isalpha() and name.islower() else code + prose


def newness(task: Path, cache: Path, url: str, base: str) -> dict:
    patch = (task / "solution" / "solution.patch").read_text(encoding="utf-8")
    main = upstream(cache, url, base)
    try:
        skip = {p: docstring_lines(t) for p, t in patched_files(patch, cache, base).items() if p.endswith(".py")}
    except (subprocess.CalledProcessError, OSError, UnicodeDecodeError):
        skip = None  # the patch does not apply to the cached base: read every added line
    new = [n for n in added_names(patch, skip) if not grep(cache, base, n, source_dirs())]
    found = {n: hits for n in new if (hits := grep(cache, main, n, where(n)))}
    added = new_api(patch, cache, base)
    found_api = sorted(set(added) & upstream_api(cache, main)) if added else []
    return {"upstream_main": main, "base_commit": base, "new_names": new, "found_upstream": found,
            "new_api": added, "found_api_upstream": found_api,
            "passed": bool(new or added) and not found and not found_api,
            "note": "" if new or added else "the patch adds no new names or API to search for; a person must judge"}


def api(source: str) -> set[str]:
    """A module's API, read with ast (never run): its classes and functions, each method and parameter
    ("Option.__init__(separator)"), and the attributes methods set on self ("Option.separator")."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    out: set[str] = set()

    def visit(body: list, prefix: str) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                out.add(prefix + node.name)
                visit(node.body, f"{prefix}{node.name}.")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + node.name
                out.add(name)
                a = node.args
                out.update(f"{name}({p.arg})" for p in [*a.posonlyargs, *a.args, *a.kwonlyargs]
                           if p.arg not in ("self", "cls"))
                if prefix:
                    for sub in ast.walk(node):
                        targets = (sub.targets if isinstance(sub, ast.Assign) else
                                   [sub.target] if isinstance(sub, (ast.AnnAssign, ast.AugAssign)) else [])
                        out.update(f"{prefix}{t.attr}" for t in targets if isinstance(t, ast.Attribute)
                                   and isinstance(t.value, ast.Name) and t.value.id == "self")
            elif prefix and isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                out.update(prefix + t.id for t in targets if isinstance(t, ast.Name))

    visit(tree.body, "")
    return out


def source_at(cache: Path, commit: str, rel: str) -> str:
    r = subprocess.run(["git", "-C", str(cache), "show", f"{commit}:{rel}"], capture_output=True,
                       encoding="utf-8", errors="replace")
    return r.stdout if r.returncode == 0 else ""


def new_api(patch: str, cache: Path, base: str) -> list[str]:
    """API entries the patch adds to the package's source files."""
    try:
        after = patched_files(patch, cache, base)
    except (subprocess.CalledProcessError, OSError, UnicodeDecodeError):
        return []
    out: set[str] = set()
    for rel, text in after.items():
        if rel.endswith(".py") and rel.startswith(tuple(f"{d}/" for d in source_dirs())):
            out |= api(text) - api(source_at(cache, base, rel))
    return sorted(out)


def upstream_api(cache: Path, commit: str) -> set[str]:
    """The API of every source file at a commit, so code moved to another file is still found."""
    files = git(cache, "ls-tree", "-r", "--name-only", commit, "--", *source_dirs()).split()
    out: set[str] = set()
    for rel in files:
        if rel.endswith(".py"):
            out |= api(source_at(cache, commit, rel))
    return out


# ------------------------------------------------------------------ fingerprints


def touched_functions(patch: str) -> list[str]:
    """file::function for every hunk, from the function name git writes in hunk headers."""
    out, current = set(), None
    for line in patch.splitlines():
        if line.startswith("+++ "):
            current = line[4:].strip().removeprefix("b/")
        elif line.startswith("@@") and current and current.endswith(".py"):
            m = re.search(r"@@.*?@@\s*(?:async\s+)?(?:def|class)\s+(\w+)", line)
            out.add(f"{current}::{m.group(1)}" if m else f"{current}::<module>")
    return sorted(out)


def outputs_checked(task: Path) -> list[str]:
    text = "\n".join(p.read_text(encoding="utf-8") for d in ("feature", "guard")
                     for p in sorted((task / "tests" / d).glob("*.py")))
    return sorted(k for k, pats in OUTPUT_MARKERS.items() if any(re.search(p, text) for p in pats))


def fingerprint(task: Path) -> dict:
    meta = tomllib.loads((task / "task.toml").read_text(encoding="utf-8")).get("metadata", {})
    patch = (task / "solution" / "solution.patch").read_text(encoding="utf-8")
    return {"task": task.name, "part": meta.get("surface"), "kind": meta.get("change_kind"),
            "functions": touched_functions(patch), "outputs": outputs_checked(task)}


def jaccard(a, b) -> float:
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 1.0


def distance(a: dict, b: dict) -> float:
    w = gate_settings()["fingerprint_weights"]
    same = (w["part"] * (a["part"] == b["part"]) + w["kind"] * (a["kind"] == b["kind"])
            + w["functions"] * jaccard(a["functions"], b["functions"])
            + w["outputs"] * jaccard(a["outputs"], b["outputs"]))
    return round(1 - same, 3)


def tfidf_similarity(texts: dict[str, str]) -> dict[tuple[str, str], float]:
    """Cosine similarity of TF-IDF vectors for every pair of texts."""
    docs = {k: Counter(re.findall(r"[a-z_][a-z0-9_]+", v.lower())) for k, v in texts.items()}
    df = Counter(w for c in docs.values() for w in c)
    n = len(docs)
    vec = {k: {w: tf * math.log((1 + n) / (1 + df[w])) + tf * 1e-9 for w, tf in c.items()} for k, c in docs.items()}
    norm = {k: math.sqrt(sum(x * x for x in v.values())) or 1.0 for k, v in vec.items()}
    keys = sorted(vec)
    return {(a, b): round(sum(vec[a].get(w, 0) * x for w, x in vec[b].items()) / (norm[a] * norm[b]), 3)
            for i, a in enumerate(keys) for b in keys[i + 1:]}


def spread(task: Path, others: list[Path]) -> dict:
    mine = fingerprint(task)
    prints = {o.name: fingerprint(o) for o in others}
    texts = {p.name: (p / "instruction.md").read_text(encoding="utf-8") for p in [task, *others]}
    sims = tfidf_similarity(texts)
    rows = []
    min_distance = float(gate_settings()["novelty_distance"])
    same_text, same_functions = gate_settings()["rewording"]
    for name, fp in sorted(prints.items()):
        sim = sims.get(tuple(sorted((task.name, name))), 0.0)
        overlap = jaccard(mine["functions"], fp["functions"])
        reworded = sim >= same_text and overlap >= same_functions
        rows.append({"task": name, "distance": distance(mine, fp), "instruction_similarity": sim,
                     "function_overlap": round(overlap, 3), "reworded": reworded})
    nearest = min(rows, key=lambda r: r["distance"]) if rows else None
    ok = all(r["distance"] >= min_distance and not r["reworded"] for r in rows)
    return {"fingerprint": mine, "compared_with": rows, "nearest": nearest, "min_distance": min_distance,
            "passed": ok, "note": "" if rows else "the first task: nothing to compare with yet"}


def check(task: Path, tasks_dir: Path, cache: Path, url: str, base: str, evidence: Path) -> tuple[bool, dict]:
    others = [p for p in sorted(tasks_dir.iterdir()) if p.is_dir() and p.name != task.name and (p / "task.toml").exists()]
    new = newness(task, cache, url, base)
    sp = spread(task, others)
    evidence.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    (evidence / "novelty.json").write_text(json.dumps({"checked_at": stamp, **new}, indent=1) + "\n",
                                           encoding="utf-8", newline="\n")
    (evidence / "fingerprint.json").write_text(json.dumps({"checked_at": stamp, **sp}, indent=1) + "\n",
                                               encoding="utf-8", newline="\n")
    detail = {"new_names": new["new_names"], "new_api": new["new_api"], "found_upstream": new["found_upstream"],
              "found_api_upstream": new["found_api_upstream"], "nearest": sp["nearest"],
              "upstream_main": new["upstream_main"][:12]}
    return new["passed"] and sp["passed"], detail
