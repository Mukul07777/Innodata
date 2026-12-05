"""Checks G4 and G5, run inside the task's own image with networking off. Standard library only.

G4 mutation: small changes to the lines the reference patch adds ("almost-right" code). The tests
must notice: at least 80% of the mutants, after equivalent ones are set aside, score below 1.0.

G5 sabotage: the reference patch plus one break in old code of the function it changes. Every
sabotage must score 0.0, because breaking old behaviour must fail a pass_to_pass test. Only code
that the tests actually run is sabotaged (the coverage map), traced with lines_plugin.py.

Each mutant is scored exactly like an agent: its diff goes to /tmp/tugboat/agent.patch and the
task's own tests/test.sh runs on a clean checkout. A run that hangs (a mutant can make a loop
endless) is stopped after --timeout seconds and scores 0.0, as a verifier timeout would.

    python /tugboat/mutate.py --shard 0/4     (tests at /tests, solution at /solution, results to /out)
"""

from __future__ import annotations

import argparse
import ast
import difflib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path

REPO = Path()  # set by --repo: tugboat.toml [repo] workdir
WORK = Path("/tmp/tugboat-work/repo")
AGENT_PATCH = Path("/tmp/tugboat/agent.patch")
VERIFIER_LOGS = Path("/logs/verifier")
MAX_G4 = MAX_G5 = 0  # set by --mutants and --sabotages: tugboat.toml [gates]

# ------------------------------------------------------------------ reading the reference patch


def added_lines(patch: str) -> dict[str, set[int]]:
    """Line numbers, in the new file, of the lines a patch adds to each Python file."""
    files: dict[str, set[int]] = {}
    cur, n = None, 0
    for line in patch.splitlines():
        if line.startswith("+++ "):
            path = line[4:].strip()
            cur = None if path == "/dev/null" else (path[2:] if path.startswith("b/") else path)
            if cur:
                files.setdefault(cur, set())
        elif line.startswith("@@"):
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
            n = int(m.group(1)) if m else 0
        elif cur is None:
            continue
        elif line.startswith("+"):
            files[cur].add(n)
            n += 1
        elif line.startswith(("-", "\\")):
            continue
        else:
            n += 1
    return {f: lines for f, lines in files.items() if f.endswith(".py") and lines}


# ------------------------------------------------------------------ mutation operators

CMP = [("==", "!="), ("!=", "=="), ("<=", ">"), (">=", "<"), (" < ", " >= "), (" > ", " <= "),
       (" is not ", " is "), (" not in ", " in ")]
SIMPLE = re.compile(r"^(\s*)(?!(?:if|elif|else|for|while|def|class|try|except|finally|with|async|@)\b)\S.*[^:,(\[{\\]\s*$")


STRING = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'")


def occurrences(text: str, old: str):
    start = 0
    while (i := text.find(old, start)) != -1:
        yield i
        start = i + len(old)


def in_string(line: str, i: int) -> bool:
    """Whether position i of a line is inside a string literal: an operator there is text, not code."""
    return any(m.start() < i < m.end() for m in STRING.finditer(line))


def line_mutants(line: str) -> list[tuple[str, str]]:
    """(operator, new line) pairs for one line of code."""
    out: list[tuple[str, str]] = []
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return out
    m = re.match(r"^(\s*)(if|elif|while)\s+(.*):\s*(#.*)?$", line)
    if m:
        ind, kw, cond = m.group(1), m.group(2), m.group(3)
        out.append(("negate-condition", f"{ind}{kw} not ({cond}):"))
        if kw != "while":
            out.append(("drop-block", f"{ind}{kw} False:"))
    for a, b in (("True", "False"), ("False", "True")):
        for i in (mm.start() for mm in re.finditer(rf"\b{a}\b", line)):
            if not in_string(line, i):
                out.append(("flip-boolean", line[:i] + b + line[i + len(a):]))
    if re.match(r"^\s*return\b", line):
        out.append(("drop-return", re.sub(r"^(\s*)return\b.*$", r"\1pass", line)))
    elif SIMPLE.match(line) and not m:
        out.append(("drop-statement", SIMPLE.sub(r"\1pass", line)))
    for a, b in CMP:
        for i in occurrences(line, a):
            if not in_string(line, i):
                out.append(("swap-comparison", line[:i] + b + line[i + len(a):]))
    for a, b in ((" and ", " or "), (" or ", " and ")):
        for i in occurrences(line, a):
            if not in_string(line, i):
                out.append(("swap-boolean-operator", line[:i] + b + line[i + len(a):]))
    for mm in re.finditer(r"os\.environ\.get\((\"[^\"]+\"|'[^']+')\)", line):
        key = mm.group(1)
        out.append(("empty-counts-as-set", line[:mm.start()] + f"({key} in os.environ)" + line[mm.end():]))
        out.append(("unset-counts-as-set", line[:mm.start()] + f"os.environ.get({key}, \"1\")" + line[mm.end():]))
    for mm in re.finditer(r"\"([A-Za-z_][A-Za-z0-9_.-]*)\"", line):
        out.append(("change-string", line[:mm.start()] + f"\"{mm.group(1)}_X\"" + line[mm.end():]))
    for mm in re.finditer(r"(?<![\w.\"'])(\d+)(?![\w.\"'])", line):
        out.append(("shift-number", line[:mm.start()] + str(int(mm.group(1)) + 1) + line[mm.end():]))
    return out


def block_end(lines: list[str], i: int) -> int:
    """Index just past the block whose header is lines[i]."""
    ind = len(lines[i]) - len(lines[i].lstrip())
    j = i + 1
    while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > ind):
        j += 1
    return j


def swapped_blocks(lines: list[str], allowed: set[int]) -> list[tuple[str, list[str]]]:
    """Swap two neighbouring if-blocks that both lie in `allowed` (1-based line numbers)."""
    out = []
    for i, line in enumerate(lines):
        if i + 1 not in allowed or not re.match(r"^\s*if\b.*:\s*$", line):
            continue
        j = block_end(lines, i)
        if j < len(lines) and j + 1 in allowed and re.match(r"^\s*if\b.*:\s*$", lines[j]):
            same = len(lines[j]) - len(lines[j].lstrip()) == len(line) - len(line.lstrip())
            k = block_end(lines, j)
            if same and all(n + 1 in allowed for n in range(i, k)):
                out.append(("swap-order", lines[:i] + lines[j:k] + lines[i:j] + lines[k:]))
    return out


def old_lines_near(source: str, added: set[int]) -> set[int]:
    """Old (not added) code lines of every function the patch changes."""
    tree = ast.parse(source)
    near: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            span = set(range(node.lineno, (node.end_lineno or node.lineno) + 1))
            if span & added:
                body_start = node.body[0].lineno
                if isinstance(node.body[0], ast.Expr) and isinstance(getattr(node.body[0], "value", None), ast.Constant):
                    body_start = (node.body[0].end_lineno or body_start) + 1  # skip the docstring
                near |= {n for n in span if n >= body_start} - added
    return near


def no_op(node: ast.AST) -> bool:
    """A statement that does nothing: pass, or a bare string such as a docstring."""
    return isinstance(node, ast.Pass) or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                                          and isinstance(node.value.value, str))


def program(source: str) -> str:
    """What a source text does, without its no-op statements: a change inside a docstring, or a
    docstring turned into "pass", alters no behaviour, so it makes an equivalent mutant."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        for name in ("body", "orelse", "finalbody"):
            body = getattr(node, name, None)
            if isinstance(body, list) and body and all(isinstance(s, ast.stmt) for s in body):
                setattr(node, name, [s for s in body if not no_op(s)] or [ast.Pass()])
    return ast.dump(tree)


def mutants_for(path: str, source: str, target: set[int], gate: str, limit: int | None = 0) -> list[dict]:
    """Every valid, non-equivalent mutant of `source` that changes a line in `target`."""
    lines = source.splitlines()
    original = program(source)
    seen, found = set(), []
    candidates = []
    for n in sorted(target):
        for op, new in line_mutants(lines[n - 1]):
            candidates.append((op, n, lines[:n - 1] + [new] + lines[n:]))
    if gate == "G4":
        candidates += [(op, None, new) for op, new in swapped_blocks(lines, target)]
    for op, n, new_lines in candidates:
        text = "\n".join(new_lines) + ("\n" if source.endswith("\n") else "")
        if text in seen:
            continue
        seen.add(text)
        try:
            if program(text) == original:
                continue  # equivalent: same program, docstrings aside
        except SyntaxError:
            continue
        diff = "".join(difflib.unified_diff(source.splitlines(True), text.splitlines(True), path, path, n=1))
        found.append({"operator": op, "file": path, "line": n, "text": text, "change": diff})
    if limit is None:
        return found
    return pick(found, limit or (MAX_G4 if gate == "G4" else MAX_G5))


def affected(lines: list[str], m: dict) -> set[int]:
    """Lines whose behaviour a mutant changes: a dropped block's body, otherwise its own line."""
    if m["operator"] == "drop-block":
        return set(range(m["line"] + 1, block_end(lines, m["line"] - 1) + 1))
    return {m["line"]}


def pick(found: list[dict], limit: int) -> list[dict]:
    """At most `limit` mutants, taken round-robin across operators so every kind is tried."""
    by_op: dict[str, list[dict]] = {}
    for m in found:
        by_op.setdefault(m["operator"], []).append(m)
    out: list[dict] = []
    while len(out) < limit and any(by_op.values()):
        for op in list(by_op):
            if by_op[op] and len(out) < limit:
                out.append(by_op[op].pop(0))
    return sorted(out, key=lambda m: (m["file"], m["line"] or 0, m["operator"]))


# ------------------------------------------------------------------ running inside the container


def git(*args: str, cwd: Path | None = None, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd or REPO, check=True, **kw)


TIMEOUT = 0.0  # seconds per scoring run, set by --timeout: tugboat.toml [gates] hang_seconds
HUNG: list[str] = []  # patches that hit the timeout, so their results can say so


def score(patch_text: str) -> float:
    """Score a diff exactly as the verifier scores an agent. A run that hangs (a mutant can turn a
    loop endless) is stopped after TIMEOUT and scores 0.0, as a verifier timeout would."""
    git("checkout", "-q", "--", ".")
    git("clean", "-fdq")
    AGENT_PATCH.parent.mkdir(parents=True, exist_ok=True)
    AGENT_PATCH.write_text(patch_text)
    shutil.rmtree(VERIFIER_LOGS, ignore_errors=True)
    proc = subprocess.Popen(["bash", "/tests/test.sh"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)
    try:
        proc.wait(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)  # bash, pytest and anything they started
        proc.wait()
        HUNG.append(patch_text)
        return 0.0
    try:
        return float((VERIFIER_LOGS / "reward.txt").read_text())
    except (OSError, ValueError):
        return 0.0


def executed_lines(files: list[str]) -> dict[str, set[int]]:
    """Run the full test suite once on the reference and record which lines of `files` run."""
    git("checkout", "-q", "--", ".")
    git("clean", "-fdq")
    git("apply", "--binary", str(WORK.parent / "reference.patch"))
    shutil.rmtree(REPO / "tests")
    shutil.copytree("/tests/regression", REPO / "tests")
    for f in [*Path("/tests/feature").glob("*.py"), *Path("/tests/guard").glob("*.py")]:
        shutil.copy(f, REPO / "tests")
    out = WORK.parent / "lines.json"
    env = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR")}
    env.update(PYTHONPATH="/tests/harness:/tugboat", TUGBOAT_RESULTS=str(WORK.parent / "trace-results.json"),
               TUGBOAT_TRACE_FILES=os.pathsep.join(files), TUGBOAT_TRACE_OUT=str(out),
               COLUMNS="80", TERM="dumb", LANG="C.UTF-8", PYTHONHASHSEED="0")
    subprocess.run([sys.executable, "-m", "pytest", "tests", "-c", "/tests/harness/pytest.ini", "--rootdir", str(REPO),
                    "-p", "tugboat_plugin", "-p", "lines_plugin", "-p", "no:cacheprovider", "-q"],
                   cwd=REPO, env=env, capture_output=True)
    return {k: set(v) for k, v in json.loads(out.read_text()).items()} if out.exists() else {}


def build(reference: str, wrong: list[dict] | None = None) -> tuple[list[dict], list[dict], dict]:
    """Copy the repo, apply the reference, and turn every mutant into a full diff from the base.
    `wrong` holds model-written wrong versions: edits to the patched files, scored with G4."""
    shutil.rmtree(WORK.parent, ignore_errors=True)
    shutil.copytree(REPO, WORK, symlinks=True)
    (WORK.parent / "reference.patch").write_text(reference)
    git("apply", "--binary", str(WORK.parent / "reference.patch"), cwd=WORK)
    changed = added_lines(reference)
    ran = executed_lines(list(changed))
    g4, g5, unrun = [], [], []
    for path, added in changed.items():
        source = (WORK / path).read_text()
        lines = source.splitlines()
        g4 += mutants_for(path, source, added, "G4")
        candidates = mutants_for(path, source, old_lines_near(source, added), "G5", limit=None)
        covered = [m for m in candidates if affected(lines, m) & ran.get(path, set())]
        unrun += [{"operator": m["operator"], "file": path, "line": m["line"]} for m in candidates if m not in covered]
        g5 += pick(covered, MAX_G5)
    for m in g4 + g5:
        f = WORK / m["file"]
        original = f.read_text()
        f.write_text(m.pop("text"))
        m["patch"] = git("diff", "--binary", cwd=WORK, capture_output=True, text=True).stdout
        f.write_text(original)
    for i, m in enumerate(g4, 1):
        m["id"] = f"m{i:02d}"
    for i, v in enumerate(wrong or [], 1):
        saved = {}
        try:
            for e in v["edits"]:
                f = WORK / e["file"]
                saved.setdefault(f, f.read_text())
                text = f.read_text()
                if text.count(e["find"]) != 1:
                    raise ValueError("find is not unique")
                f.write_text(text.replace(e["find"], e["replace"], 1))
            diff = git("diff", "--binary", cwd=WORK, capture_output=True, text=True).stdout
        except (OSError, ValueError):
            diff = ""
        for f, text in saved.items():
            f.write_text(text)
        if diff:
            g4.append({"id": f"w{i:02d}", "operator": "plausible-wrong", "file": v["edits"][0]["file"], "line": None,
                       "mistake": v.get("mistake", ""), "requirement": v.get("requirement", ""),
                       "change": v.get("mistake", ""), "patch": diff})
    for i, m in enumerate(g5, 1):
        m["id"] = f"s{i:02d}"
    return g4, g5, {"not_run_by_any_test": unrun, "traced_lines": {k: len(v) for k, v in ran.items()}}


def try_change(reference: str, change: str) -> dict:
    """The reference plus one recorded change (a mutant's or a sabotage's diff, as the evidence keeps
    it), scored exactly like an agent's diff, with the tests it fails."""
    shutil.rmtree(WORK.parent, ignore_errors=True)
    shutil.copytree(REPO, WORK, symlinks=True)
    (WORK.parent / "reference.patch").write_text(reference)
    (WORK.parent / "change.patch").write_text(change)
    git("apply", "--binary", str(WORK.parent / "reference.patch"), cwd=WORK)
    git("apply", "-p0", str(WORK.parent / "change.patch"), cwd=WORK)
    hung = len(HUNG)
    reward = score(git("diff", "--binary", cwd=WORK, capture_output=True, text=True).stdout)
    if len(HUNG) > hung:
        return {"reward": reward, "timed_out": TIMEOUT, "totals": {}, "failing_fail_to_pass": [],
                "failing_pass_to_pass": []}
    try:
        results = json.loads((VERIFIER_LOGS / "results.json").read_text())
    except (OSError, ValueError):
        results = {}
    lists = {k: json.loads(Path(f"/tests/{k}.json").read_text()) for k in ("fail_to_pass", "pass_to_pass")}
    return {"reward": reward, "totals": {k: len(v) for k, v in lists.items()},
            **{f"failing_{k}": [t for t in v if results.get(t) != "passed"] for k, v in lists.items()}}


def main() -> None:
    global TIMEOUT, REPO, MAX_G4, MAX_G5
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--solution", default="/solution/solution.patch")
    ap.add_argument("--out", default="/out")
    ap.add_argument("--wrong", default="", help="JSON list of model-written wrong versions")
    ap.add_argument("--try", dest="change", default="", help="Score only the reference plus this one change")
    # tugboat.gates.checks.mutate_args() passes these from tugboat.toml.
    ap.add_argument("--timeout", type=float, required=True, help="Seconds before a scoring run counts as hung")
    ap.add_argument("--repo", required=True, help="Where the repository sits in the image")
    ap.add_argument("--mutants", type=int, required=True, help="G4 mutants per changed file, at most")
    ap.add_argument("--sabotages", type=int, required=True, help="G5 sabotages per changed file, at most")
    a = ap.parse_args()
    TIMEOUT, REPO, MAX_G4, MAX_G5 = a.timeout, Path(a.repo), a.mutants, a.sabotages
    k, n = (int(x) for x in a.shard.split("/"))
    reference = Path(a.solution).read_text()
    if a.change:
        Path(a.out).mkdir(parents=True, exist_ok=True)
        (Path(a.out) / "try.json").write_text(json.dumps(try_change(reference, Path(a.change).read_text()), indent=1))
        return
    wrong = json.loads(Path(a.wrong).read_text()) if a.wrong and Path(a.wrong).exists() else None
    g4, g5, coverage = build(reference, wrong)
    jobs = [("G4", m) for m in g4] + [("G5", m) for m in g5]
    mine = jobs[k::n]
    result = {"shard": a.shard, "control": score(reference) if k == 0 else None, "G4": [], "G5": [],
              "coverage": coverage if k == 0 else None}
    for gate, m in mine:
        hung = len(HUNG)
        reward = score(m.pop("patch"))
        m["reward"] = reward
        if len(HUNG) > hung:
            m["timed_out"] = True  # the tests never finished: as a verifier timeout, it scores 0.0
        m["caught"] = reward < 1.0 if gate == "G4" else reward == 0.0
        result[gate].append(m)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / f"shard-{k}.json").write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
