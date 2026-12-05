"""Check G6: the task is fair to the agent.

Trace: every requirement in instruction.md (lines such as "R1. ...") has at least one hidden test,
and every hidden test names stated requirements at the start of its docstring ("R3: ..."). A test
that names none may check a rule the instruction never states.

Leak: no line of the reference patch's code appears in instruction.md. Naming a private function
the patch changes (one in a module or with a name that starts with "_") is reported as a hint.

Independent solve: a second model (tugboat.toml [models] solver through Harbor's claude-code agent
with web search off, or [groq] solver through terminus-2) solves the task from instruction.md alone.
1.0 means the instruction was enough; less sends the task to triage. It needs ANTHROPIC_API_KEY or
GROQ_API_KEY and waits without one.
"""

from __future__ import annotations

import ast
import json
import re
import time
from pathlib import Path


def requirements(instruction: str) -> dict[str, str]:
    """{"R1": "If NO_COLOR is set ...", ...} from lines that start with Rn. (continuations indented)."""
    reqs, current = {}, None
    for line in instruction.splitlines():
        m = re.match(r"^\s*(R\d+)\.\s+(.*)$", line)
        if m:
            current = m.group(1)
            reqs[current] = m.group(2).strip()
        elif current and line.startswith((" ", "\t")) and line.strip():
            reqs[current] += " " + line.strip()
        else:
            current = None
    return reqs


def test_tags(task: Path) -> dict[str, dict]:
    """Every hidden test with the requirements its docstring names before the first colon."""
    out = {}
    for kind in ("feature", "guard"):
        for f in sorted((task / "tests" / kind).glob("*.py")):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                    doc = ast.get_docstring(node) or ""
                    head = doc.split(":", 1)[0] if ":" in doc else ""
                    out[node.name] = {"file": f"{kind}/{f.name}", "kind": kind, "requirements": re.findall(r"R\d+", head)}
    return out


def trace(task: Path) -> dict:
    reqs = requirements((task / "instruction.md").read_text(encoding="utf-8"))
    tests = test_tags(task)
    covered = {r for t in tests.values() for r in t["requirements"]}
    untested = sorted(set(reqs) - covered, key=lambda r: int(r[1:]))
    untagged = sorted(n for n, t in tests.items() if not t["requirements"])
    unknown = sorted({r for t in tests.values() for r in t["requirements"]} - set(reqs))
    per_req = {r: sorted(n for n, t in tests.items() if r in t["requirements"]) for r in reqs}
    return {"requirements": reqs, "tests_per_requirement": per_req, "untested_requirements": untested,
            "tests_without_requirement": untagged, "unknown_requirements": unknown,
            "passed": bool(reqs) and not untested and not untagged and not unknown}


def leak(task: Path) -> dict:
    from tugboat.config import settings

    shortest = int(settings()["gates"]["leak_min_chars"])  # shorter lines are too common to count
    instruction = (task / "instruction.md").read_text(encoding="utf-8")
    flat = " ".join(instruction.split())
    patch = (task / "solution" / "solution.patch").read_text(encoding="utf-8")
    leaked, private, current = [], set(), None
    for line in patch.splitlines():
        if line.startswith("+++ "):
            current = line[4:].strip().removeprefix("b/")
        elif line.startswith("@@") and current and current.endswith(".py"):
            m = re.search(r"@@.*?@@\s*(?:async\s+)?(?:def|class)\s+(\w+)", line)
            if m and (m.group(1).startswith("_") or "/_" in current):
                private.add(m.group(1))
        elif line.startswith("+") and current and current.endswith(".py"):
            code = " ".join(line[1:].split())
            if len(code) >= shortest and not code.startswith("#") and code in flat:
                leaked.append(code)
    hints = sorted(n for n in private if re.search(rf"\b{re.escape(n)}\b", instruction))
    return {"patch_lines_in_instruction": leaked, "private_names_in_instruction": hints, "passed": not leaked}


def solve(task: Path, jobs: Path, run_agent, model: str) -> dict:
    """The independent solve, or why it is waiting."""
    from tugboat.model import KEY_HINT, RateLimited, harbor_agent, has_key

    agent, extra = harbor_agent("solver")
    able = getattr(run_agent, "available", None)  # a recorder can answer from a recorded run
    if not (able(task, agent, 1, extra) if able else has_key()):
        return {"status": "waiting", "reason": f"needs a model key: {KEY_HINT}"}
    job = f"{task.name}-{time.strftime('%Y%m%d-%H%M%S')}-g6-solve"
    try:
        trials = run_agent(task, agent, 1, jobs, job, extra=extra)
    except RateLimited as e:  # the model's daily limit: G6 waits, and `tugboat gates --only G6` runs it later
        return {"status": "waiting", "reason": str(e), "job": job, "limit": True}
    if not trials:
        return {"status": "error", "reason": "the solve did not finish", "job": job}
    t = trials[0]
    return {"status": "done", "model": model, "job": job, "reward": t.reward,
            "failed_tests": sorted(k for k, v in t.results.items() if v == "failed")}


def check(task: Path, jobs: Path, evidence: Path, run_agent, model: str) -> tuple[bool, bool, dict]:
    """(passed, waiting, detail). Writes trace.json and solve.json."""
    tr, lk = trace(task), leak(task)
    sv = solve(task, jobs, run_agent, model)
    evidence.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    (evidence / "trace.json").write_text(json.dumps({"checked_at": stamp, "trace": tr, "leak": lk}, indent=1) + "\n",
                                         encoding="utf-8", newline="\n")
    (evidence / "solve.json").write_text(json.dumps({"checked_at": stamp, **sv}, indent=1) + "\n",
                                         encoding="utf-8", newline="\n")
    waiting = sv["status"] == "waiting"
    solved = sv["status"] == "done" and sv.get("reward") == 1.0
    detail = {"requirements": len(tr["requirements"]), "untested": tr["untested_requirements"],
              "untraced_tests": tr["tests_without_requirement"], "leaked_lines": len(lk["patch_lines_in_instruction"]),
              "hints": lk["private_names_in_instruction"], "solve": sv.get("reward", sv["status"])}
    if waiting:
        detail["pending"] = ("independent solve waits for the model's rate limit to free up" if sv.get("limit") else
                             "independent solve needs ANTHROPIC_API_KEY or GROQ_API_KEY in .env")
    return tr["passed"] and lk["passed"] and solved, waiting and tr["passed"] and lk["passed"], detail
