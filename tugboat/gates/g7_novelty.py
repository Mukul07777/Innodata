"""Check G7: the feature is new upstream, and different from every other task.

Newness: the names the reference patch introduces (identifiers and name-like strings that click's
source at the base commit never uses) are searched on upstream main, in src/, docs/ and CHANGES.md.
Any hit means the feature may already exist, and the task fails.

Spread: each task gets a behaviour fingerprint: its part of click, its kind of change, the functions
its patch touches and the outputs its tests check. The distance to every other task must be at least
0.35. A rewording check (TF-IDF similarity of the instructions plus overlap of touched functions)
catches the same task told in new words.

Upstream is read from a local cache (.cache/upstream/<repo>): git fetches it and git grep searches
it; nothing in it is ever run.
"""

from __future__ import annotations

import json
import keyword
import math
import re
import subprocess
import time
import tomllib
from collections import Counter
from pathlib import Path

MIN_DISTANCE = 0.35
REWORDING = (0.75, 0.5)  # instruction similarity and touched-function overlap that mean "same task"
WEIGHTS = {"part": 0.25, "kind": 0.25, "functions": 0.3, "outputs": 0.2}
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


def added_names(patch: str) -> list[str]:
    """Identifiers and name-like string values on the patch's added lines in Python source files."""
    names, current = set(), None
    for line in patch.splitlines():
        if line.startswith("+++ "):
            current = line[4:].strip()
        elif line.startswith("+") and current and current.endswith(".py") and "/tests/" not in current:
            code = _code_part(line[1:])
            for s in re.findall(r"\"([A-Za-z_][\w.-]{3,})\"|'([A-Za-z_][\w.-]{3,})'", code):
                names.add(s[0] or s[1])
            code = re.sub(r"\"[^\"]*\"|'[^']*'", " ", code)
            names.update(n for n in re.findall(r"[A-Za-z_]\w{3,}", code) if not keyword.iskeyword(n))
    return sorted(names)


def grep(cache: Path, commit: str, name: str, paths: list[str]) -> list[str]:
    r = subprocess.run(["git", "-C", str(cache), "grep", "-l", "-w", "-F", "-e", name, commit, "--", *paths],
                       capture_output=True, encoding="utf-8", errors="replace")
    return [line.split(":", 1)[1] for line in r.stdout.splitlines() if ":" in line]


def newness(task: Path, cache: Path, url: str, base: str) -> dict:
    patch = (task / "solution" / "solution.patch").read_text(encoding="utf-8")
    main = upstream(cache, url, base)
    new = [n for n in added_names(patch) if not grep(cache, base, n, ["src"])]
    found = {n: hits for n in new if (hits := grep(cache, main, n, ["src", "docs", "CHANGES.md"]))}
    return {"upstream_main": main, "base_commit": base, "new_names": new, "found_upstream": found,
            "passed": bool(new) and not found,
            "note": "" if new else "the patch adds no new names to search for; newness needs a person to judge"}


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
    same = (WEIGHTS["part"] * (a["part"] == b["part"]) + WEIGHTS["kind"] * (a["kind"] == b["kind"])
            + WEIGHTS["functions"] * jaccard(a["functions"], b["functions"])
            + WEIGHTS["outputs"] * jaccard(a["outputs"], b["outputs"]))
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
    for name, fp in sorted(prints.items()):
        sim = sims.get(tuple(sorted((task.name, name))), 0.0)
        overlap = jaccard(mine["functions"], fp["functions"])
        reworded = sim >= REWORDING[0] and overlap >= REWORDING[1]
        rows.append({"task": name, "distance": distance(mine, fp), "instruction_similarity": sim,
                     "function_overlap": round(overlap, 3), "reworded": reworded})
    nearest = min(rows, key=lambda r: r["distance"]) if rows else None
    ok = all(r["distance"] >= MIN_DISTANCE and not r["reworded"] for r in rows)
    return {"fingerprint": mine, "compared_with": rows, "nearest": nearest, "min_distance": MIN_DISTANCE,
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
    detail = {"new_names": new["new_names"], "found_upstream": new["found_upstream"],
              "nearest": sp["nearest"], "upstream_main": new["upstream_main"][:12]}
    return new["passed"] and sp["passed"], detail
