"""Agentless Builder and solver: one model answer of search/replace edits per attempt, checked in Docker.

An agent loop (claude-code, terminus-2) resends its whole history every turn. On a plan with a small
daily token allowance (Groq's free plan: 200,000 tokens a day) one such Builder job used the whole
day. The agentless way, after Xia et al., "Agentless: Demystifying LLM-based Software Engineering
Agents" (2024), spends tokens only on thinking about the change:

  1. localize   the repository context is the part's modules, cut to the functions that share the
                most identifiers with the task statement (tugboat.agents.context.trim_context);
  2. edit       the model answers with search/replace edits in one JSON answer;
  3. validate   Tugboat applies them to the base commit's files here (no tokens), compiles them,
                and runs Harbor's oracle agent on a draft task whose solution is the candidate patch:
                the draft verifier checks it applies and keeps every old test of the repository
                passing, in the task image with the network off (no tokens);
  4. repair     on a failure, the next attempt gets the failure alone (the edit that did not match,
                the syntax error, or the old tests that broke with their error lines), not a history.

The Builder uses it for the reference patch; G6 uses it for the independent solve, from
instruction.md alone, scored at the end by the task's real hidden tests. tugboat.toml picks the way
per provider: [models] or [groq] build_mode and solve_mode, "agent" or "agentless".

Every model answer goes through the run log, so a crashed or rate-limited run resumes without paying
again, and `tugboat replay` rebuilds the same patches without a key.
"""

from __future__ import annotations

import difflib
import json
import re
import shutil
import subprocess
import time
import tomllib
from dataclasses import replace
from pathlib import Path

from tugboat import dock
from tugboat.agents.builder import AgentRecorder, draft, keep_source, read_job
from tugboat.agents.context import repo_context, source
from tugboat.config import prompt_limit, settings, source_dirs
from tugboat.gates import checks
from tugboat.gates.checks import Trial
from tugboat.ledger import Ledger
from tugboat.model import KEY_HINT, Model, ModelError, NeedsKey, has_key, model_id, provider, system_blocks

EDITS_SCHEMA = {
    "type": "object",
    "properties": {
        "plan": {"type": "string"},
        "edits": {"type": "array", "items": {
            "type": "object",
            "properties": {"file": {"type": "string"}, "search": {"type": "string"}, "replace": {"type": "string"}},
            "required": ["file", "search", "replace"], "additionalProperties": False}},
    },
    "required": ["plan", "edits"],
    "additionalProperties": False,
}

RULES = """How to answer:
- plan: two to five sentences on what you change and where.
- edits: search/replace edits to the library's files at the base commit. "file" is the path shown
  in <file path="...">. "search" is a block of consecutive lines copied exactly from that file,
  indentation and all, long enough to occur exactly once in the file (whole lines, usually three to
  ten). "replace" is the new text for that block. To add code, search for the lines next to where
  it goes and repeat them in replace with the new lines added. Use an empty search only to create a
  new file, with its whole text in replace.
- Edits to one file apply in order, each to the text the earlier ones left.
- Change only the library's code; never tests or documentation. Keep every existing behaviour the
  statement does not change: the repository's own tests must keep passing.
- Write complete, working Python: no placeholders, no "..." and no TODO."""

BUILDER = """You are the Builder of Tugboat. You write the reference implementation of a coding task
for the {repo} library: the change that makes every rule of the task statement hold. Hidden tests
written from the statement alone will check your change, and the repository's own tests guard
everything else.

""" + RULES

SOLVER = """You are an engineer given a feature request for the {repo} library and its code at the
base commit. Implement the request exactly as the statement describes it: every numbered rule, the
public interface it names, and nothing outside its scope.

""" + RULES


class EditError(ValueError):
    """Edits that cannot be applied to the base commit's files."""


def allowed(rel: str) -> bool:
    return any(rel.startswith(d.rstrip("/") + "/") for d in source_dirs())


ELIDED = re.compile(r"\A(class [^\n]*:)[ \t]*\n[ \t]+\.\.\.[ \t]*\n")


def unelide(search: str, new: str, text: str) -> tuple[str, str, int]:
    """A search copied from a trimmed excerpt starts with its class line and a "..." line that stand
    for code left out. Both go, the replacement loses the same lines, and the search is looked for
    inside that class: (search, replace, where the class starts in text, or 0 when not elided)."""
    m = ELIDED.match(search.lstrip("\n"))
    if not m:
        return search, new, 0
    header = m.group(1)
    at = text.find(header + "\n")
    if at < 0:
        return search, new, 0
    search = search.lstrip("\n")[m.end():]
    r = new.lstrip("\n")
    if r.startswith(header):
        r = r[len(header):].lstrip(" \t").removeprefix("\n")
        r = re.sub(r"\A[ \t]+\.\.\.[ \t]*\n", "", r)
    return search, r, at


def apply_edits(edits: list[dict], read=source) -> dict[str, tuple[str, str]]:
    """{file: (text at the base commit, text after the edits)}. Raises EditError naming the first edit
    that cannot be applied: a file outside the library's code, a search that is missing or not unique."""
    files: dict[str, tuple[str, str]] = {}
    for i, e in enumerate(edits, 1):
        rel = e["file"].strip().lstrip("./").replace("\\", "/")
        if not allowed(rel):
            raise EditError(f"edit {i}: {rel} is not in the library's code ({', '.join(source_dirs())})")
        if rel not in files:
            try:
                base = read(rel)
            except (subprocess.CalledProcessError, OSError, KeyError):
                base = None
            files[rel] = (base, base)
        base, now = files[rel]
        search, new = e["search"], e["replace"]
        if not search.strip():
            if now is not None:
                raise EditError(f"edit {i}: an empty search creates a file, but {rel} already exists")
            files[rel] = (base, new)
            continue
        if now is None:
            raise EditError(f"edit {i}: {rel} does not exist at the base commit")
        search, new, start = unelide(search, new, now)
        if start:  # the search was anchored to a class: look only inside it
            head, now = now[:start], now[start:]
            try:
                done = apply_edits([{"file": rel, "search": search, "replace": new}], read=lambda _r: now)
            except EditError as err:
                reason = str(err).split(": ", 1)[1]  # drop the inner "edit 1: "
                raise EditError(f"edit {i}: {reason}") from None
            files[rel] = (base, head + done[rel][1])
            continue
        found = now.count(search)
        if found == 0:  # models often get the trailing newline or the indentation of blank lines wrong
            loose = re.compile(r"[ \t]*\n".join(re.escape(x.rstrip()) for x in search.strip("\n").split("\n")))
            hits = list(loose.finditer(now))
            if len(hits) != 1:
                raise EditError(f"edit {i}: the search text is not in {rel}" if not hits else
                                f"edit {i}: the search text occurs {len(hits)} times in {rel}; include more lines")
            a, b = hits[0].span()
            files[rel] = (base, now[:a] + new.strip("\n") + now[b:])
            continue
        if found > 1:
            raise EditError(f"edit {i}: the search text occurs {found} times in {rel}; include more lines")
        files[rel] = (base, now.replace(search, new, 1))
    return files


def to_patch(files: dict[str, tuple[str | None, str]]) -> str:
    """A git-style diff from the base commit, which `git apply` accepts."""
    out = []
    for rel, (base, now) in sorted(files.items()):
        if base == now:
            continue
        if not now.endswith("\n"):
            now += "\n"
        a = (base or "").splitlines(keepends=True)
        b = now.splitlines(keepends=True)
        body = list(difflib.unified_diff(a, b, f"a/{rel}" if base is not None else "/dev/null", f"b/{rel}", n=3))
        if not body:
            continue
        head = f"diff --git a/{rel} b/{rel}\n" + ("new file mode 100644\n" if base is None else "")
        out.append(head + "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                                  for line in body))
    return "".join(out)


def compile_errors(files: dict[str, tuple[str | None, str]]) -> str:
    for rel, (_, now) in files.items():
        if rel.endswith(".py"):
            try:
                compile(now, rel, "exec")
            except SyntaxError as e:
                return f"{rel} line {e.lineno}: SyntaxError: {e.msg}"
    return ""


def failure_lines(trial_dir: Path, limit: int = 2500) -> str:
    """The short reasons old tests failed, from the draft verifier's pytest log."""
    log = trial_dir / "verifier" / "pytest.log"
    if not log.exists():
        return ""
    text = log.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    names = [x for x in lines if x.startswith(("FAILED", "ERROR"))][:15]  # which tests, first
    errors = [x for x in lines if x.startswith("E   ") and x.strip() != "E"]
    return "\n".join(dict.fromkeys(names + errors))[:limit]


def score_patch(task: Path, patch: str, jobs: Path, job: str) -> dict:
    """Run Harbor's oracle on a copy of `task` whose solution is `patch`: the task's own verifier scores
    it exactly as it scores an agent's diff. No model is called."""
    (task / "solution" / "solution.patch").write_text(patch, encoding="utf-8", newline="\n")
    checks.run_agent(task, "oracle", 1, jobs, job)
    trials = read_job(jobs / job)
    t = trials[0] if trials else {"name": "", "reward": None, "not_passed": {}}
    return {**t, "dir": jobs / job / t["name"] if t.get("name") else None}


class Agentless:
    """One agentless station: the Builder (role "generator") or G6's solver (role "solver")."""

    def __init__(self, model: Model, stage: str, role: str, system_text: str):
        self.model, self.stage, self.role, self.system_text = model, stage, role, system_text

    def attempt(self, key: str, part: str, statement: str, feedback: str, effort: str, n: int = 0) -> dict:
        repo = settings()["repo"]
        system = system_blocks(repo_context(part), self.system_text.replace("{repo}", repo["name"]))
        prompt = f"<statement>\n{statement.strip()}\n</statement>\n"
        if feedback:
            # the attempt's number makes every retry a new request: the run log answers a request it
            # has seen from its cache, so the same feedback twice would only return the same answer
            prompt += f"\n<previous_attempt number=\"{n}\">\n{feedback.strip()}\n</previous_attempt>\n"
        prompt += "\nWrite the edits."
        return self.model.json(key, self.stage, model_id(self.role), system, prompt, EDITS_SCHEMA, effort=effort)

    def run(self, key: str, spec: dock.TaskSpec, drafts: Path, jobs: Path, cache: Path, attempts: int,
            say=print) -> dict:
        """Edits until the old tests all pass, at most `attempts` answers. {"ok", "patch", "attempts"}."""
        feedback, history, last = "", [], ""
        statement = spec.instruction
        cfg = settings()["groq"] if provider() == "groq" else settings()["models"]
        effort = cfg.get("agentless_effort") or settings()["models"]["effort"]
        for n in range(attempts):
            answer = self.attempt(key, spec.surface, statement, feedback, effort, n)
            row = {"attempt": n, "plan": answer.get("plan", ""), "edits": len(answer.get("edits", []))}
            try:
                files = apply_edits(answer.get("edits", []))
                patch = keep_source(to_patch(files))
                if not patch:
                    raise EditError("the edits change nothing in the library's code")
                bad = compile_errors(files)
                if bad:
                    raise EditError(f"the edited code does not compile: {bad}")
            except EditError as e:
                feedback = (f"Your edits could not be applied: {e}. Copy search blocks exactly from the files "
                            "shown, and send every edit again.")
                missed = re.match(r"edit (\d+): the search text", str(e))
                edits = answer.get("edits") or []
                if missed and int(missed.group(1)) <= len(edits):
                    # shown again, its names bring the real code of what it meant into the excerpts
                    feedback += ("\nThe search block that was not found (it is not the file's real text; "
                                 "find the real lines in the file shown):\n"
                                 + str(edits[int(missed.group(1)) - 1].get("search", ""))[:1200])
                history.append({**row, "reward": None, "problem": str(e)})
                say(f"  {self.stage} attempt {n + 1}: {e}")
                continue
            task = draft(spec, drafts / f"attempt-{n}", cache)
            job = f"{spec.name}-{time.strftime('%Y%m%d-%H%M%S')}-{self.stage.replace(' ', '-').lower()}-{n}"
            t = score_patch(task, patch, jobs, job)
            broken = sorted(k for k, v in t["not_passed"].items() if v == "failed")
            history.append({**row, "reward": t["reward"], "patch_lines": patch.count("\n"),
                            "broken": broken[:prompt_limit("broken_tests")], "job": job})
            last = patch
            if t["reward"] == 1.0:
                return {"ok": True, "patch": patch, "attempts": history}
            why = failure_lines(t["dir"]) if t.get("dir") else ""
            listing = "\n".join(f"- {b}" for b in broken[:prompt_limit("broken_tests")])
            feedback = (f"Your last change, as a diff:\n{patch[:6000]}\n\n"
                        + (f"It broke these existing tests of the repository:\n{listing}\n\n" if broken else
                           "It did not apply or the test run failed.\n\n")
                        + (f"Their errors:\n{why}\n\n" if why else "")
                        + "Send the complete set of edits again, from the base commit, fixed.")
            say(f"  {self.stage} attempt {n + 1}: {len(broken)} old test(s) broke")
        return {"ok": False, "patch": last, "attempts": history,
                "reason": f"no change that keeps every old test passing in {attempts} agentless attempt(s)"}


def mode(kind: str) -> str:
    """"agent" or "agentless" for kind "build" or "solve", from the provider's table in tugboat.toml."""
    s = settings()
    cfg = s["groq"] if provider() == "groq" else s["models"]
    return cfg.get(f"{kind}_mode", "agent")


def build(model: Model, spec: dock.TaskSpec, drafts: Path, jobs: Path, cache: Path, repairs: int | None = None,
          say=print) -> dict:
    """The reference patch for a spec, agentless: builder.build's contract."""
    if repairs is None:
        repairs = int(settings()["pipeline"]["build_repairs"])
    attempts = 1 + repairs + int(settings()["pipeline"].get("agentless_extra_attempts", 1))
    return Agentless(model, "build", "generator", BUILDER).run(spec.name, spec, drafts, jobs, cache, attempts, say)


class Solver:
    """G6's independent solve, agentless: a drop-in for AgentRecorder in tugboat.gates.g6_fairness.solve.
    It reads instruction.md alone (never the solution or the tests), iterates against the repository's
    old tests like an agent running them, then the task's real verifier scores its patch once."""

    def __init__(self, ledger: Ledger, model: Model | None = None, cache: Path | None = None):
        self.ledger = ledger
        self.model = model or Model(ledger)
        self.cache = cache

    def available(self, task: Path, agent: str, attempts: int, extra: list[str] | None) -> bool:
        return has_key() or self.ledger.replaying

    def __call__(self, task: Path, agent: str, attempts: int, jobs: Path, job: str,
                 extra: list[str] | None = None) -> list[Trial]:
        if not self.available(task, agent, attempts, extra):
            raise NeedsKey(f"G6 solve needs a model: {KEY_HINT}")
        meta = tomllib.loads((task / "task.toml").read_text(encoding="utf-8")).get("metadata", {})
        instruction = (task / "instruction.md").read_text(encoding="utf-8")
        spec = dock.TaskSpec(name=task.name, description="", keywords=[], upstream_request="",
                             surface=meta.get("surface", ""), change_kind=meta.get("change_kind", ""),
                             instruction=instruction, solution_patch="", feature_tests={}, guard_tests={})
        work = jobs / f"{job}-work"
        from tugboat.pipeline import upstream_cache

        cache = self.cache or upstream_cache()
        tries = int(settings()["pipeline"]["build_repairs"]) + 1
        r = Agentless(self.model, "G6 solve", "solver", SOLVER).run(f"{task.name}:g6", spec, work / "drafts", jobs,
                                                                     cache, tries, say=lambda m: None)
        (work).mkdir(parents=True, exist_ok=True)
        (work / "solve-attempts.json").write_text(json.dumps(r["attempts"], indent=1) + "\n", encoding="utf-8")
        if not r["patch"]:
            return [Trial("agentless", 0.0, {"(no change)": "failed"})]
        scored = work / "scored" / task.name
        shutil.rmtree(scored, ignore_errors=True)
        shutil.copytree(task, scored)
        t = score_patch(scored, r["patch"], jobs, job)
        return [Trial(t.get("name") or "agentless", t["reward"],
                      {k: v for k, v in t["not_passed"].items()} if t["not_passed"] else {})]


def solver_for(ledger: Ledger, model: Model | None = None, cache: Path | None = None):
    """G6's solver for the provider in use: an agent (recorded in the run log) or agentless."""
    return Solver(ledger, model, cache) if mode("solve") == "agentless" else AgentRecorder(ledger, "G6 solve")


__all__ = ["EDITS_SCHEMA", "EditError", "apply_edits", "to_patch", "build", "Solver", "solver_for", "mode",
           "ModelError"]
