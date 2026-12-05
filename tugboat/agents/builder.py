"""Builder: a Harbor agent writes the reference patch inside the task image: claude-code on Claude, or
terminus-2 on Groq (tugboat.model.harbor_agent).

The Builder gets a draft task: the real instruction.md and environment, and a draft verifier that
only checks the agent's diff applies and every old test still passes. Harbor's collect hook saves
`git diff` from the base commit; the Builder keeps the changes under src/ as solution.patch. If old
tests break, the next attempt is told which ones, at most twice.

Every agent trial (the Builder's, G6's independent solve and the sea trials) goes through
AgentRecorder, which stores what came back in the run log. A replay answers from the recording, so
a whole run rebuilds without an API key, and the meter counts the agent's tokens and dollars.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import replace
from pathlib import Path

from tugboat import dock
from tugboat.config import prompt_limit, settings, source_dirs, workdir
from tugboat.gates import checks
from tugboat.gates.checks import Trial
from tugboat.ledger import Ledger, ReplayMiss, Usage
from tugboat.model import KEY_HINT, NeedsKey, RateLimited, harbor_agent, has_key


def task_digest(task: Path) -> str:
    """A fingerprint of everything an agent and the verifier see, line endings ignored. The copy of
    the repository's own tests is left out: the base commit in the Dockerfile fixes it already."""
    h = hashlib.sha256()
    for p in sorted(task.rglob("*")):
        rel = p.relative_to(task).as_posix()
        if p.is_file() and not rel.startswith("tests/regression/") and "__pycache__" not in rel:
            h.update(rel.encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def model_of(agent: str, extra: list[str] | None) -> str:
    extra = extra or []
    if "-m" in extra:
        return extra[extra.index("-m") + 1].split("/")[-1]
    return agent


def read_job(job_dir: Path) -> list[dict]:
    """Every trial of a Harbor job: reward, the tests that did not pass, the agent's diff and usage."""
    out = []
    if not job_dir.exists():
        return out
    for d in sorted(p for p in job_dir.iterdir() if p.is_dir()):
        result = d / "result.json"
        if not result.exists():
            continue
        r = json.loads(result.read_text(encoding="utf-8"))
        v = d / "verifier"
        reward = float((v / "reward.txt").read_text()) if (v / "reward.txt").exists() else None
        results = json.loads((v / "results.json").read_text()) if (v / "results.json").exists() else {}
        patch_file = d / "artifacts" / "tmp" / "tugboat" / "agent.patch"
        a = r.get("agent_result") or {}
        n_in, n_cache, n_out = a.get("n_input_tokens") or 0, a.get("n_cache_tokens") or 0, a.get("n_output_tokens") or 0
        started, finished = r.get("started_at"), r.get("finished_at")
        out.append({
            "name": d.name, "reward": reward,
            "not_passed": {k: v for k, v in results.items() if v != "passed"},
            "tests_run": len(results),
            "patch": patch_file.read_text(encoding="utf-8", errors="replace") if patch_file.exists() else "",
            "usage": {"input_tokens": max(n_in - n_cache, 0), "cache_read_tokens": n_cache, "cache_write_tokens": 0,
                      "output_tokens": n_out},
            "cost_usd": a.get("cost_usd"),
            "exception": (r.get("exception_info") or {}).get("exception_type") if r.get("exception_info") else None,
            "started": started, "finished": finished,
        })
    return out


LIMIT_WORDS = re.compile(r"rate.?limit|tokens per day|requests per day|\bTPD\b|\bRPD\b", re.I)


def rate_limit(job_dir: Path) -> str:
    """Why a job's agent stopped on its provider's rate limit (such as Groq's tokens per day), or "".
    LiteLLM inside the agent waits out short limits; one that outlasts its retries ends the trial."""
    from tugboat.groq import hide

    for trial in sorted(p for p in job_dir.iterdir() if p.is_dir()) if job_dir.exists() else []:
        info, text = {}, ""
        if (trial / "result.json").exists():
            info = json.loads((trial / "result.json").read_text(encoding="utf-8")).get("exception_info") or {}
        if (trial / "exception.txt").exists():
            text = (trial / "exception.txt").read_text(encoding="utf-8", errors="replace")[-4000:]
        kind = str(info.get("exception_type") or "")
        said = f"{info.get('exception_message') or ''}\n{text}"
        if "RateLimit" in kind or LIMIT_WORDS.search(said):
            line = next((x.strip() for x in said.splitlines() if LIMIT_WORDS.search(x)), kind)
            return hide(line)[:300]
    return ""


class AgentRecorder:
    """A drop-in for checks.run_agent that records each job in the run log and replays it."""

    def __init__(self, ledger: Ledger, stage: str, run_agent=checks.run_agent):
        self.ledger, self.stage, self.run_agent = ledger, stage, run_agent

    def request(self, task: Path, agent: str, attempts: int, extra: list[str] | None) -> dict:
        return {"model": model_of(agent, extra), "agent": agent, "attempts": attempts, "extra": extra or [],
                "task": task_digest(task), "purpose": self.stage}

    def available(self, task: Path, agent: str, attempts: int, extra: list[str] | None) -> bool:
        if self.ledger.recorded(self.request(task, agent, attempts, extra)) is not None:
            return True
        return has_key() and not self.ledger.replaying

    def job(self, task: Path, agent: str, attempts: int, jobs: Path, job: str,
            extra: list[str] | None = None) -> list[dict]:
        """Run (or replay) a job and return read_job()'s view of its trials."""
        req = self.request(task, agent, attempts, extra)
        hit = self.ledger.recorded(req)
        if hit is not None:
            self.ledger.event(task.name, self.stage, "cache", f"{agent}: answered from the run log")
            return hit["trials"]
        if self.ledger.replaying:
            raise ReplayMiss(f"{self.stage}: this {agent} job on {task.name} was never recorded")
        if not has_key():
            raise NeedsKey(f"{self.stage}: the {agent} agent needs a model: {KEY_HINT}")
        t0 = time.monotonic()
        self.run_agent(task, agent, attempts, jobs, job, extra)
        limited = rate_limit(jobs / job)
        if limited:  # not recorded: rerunning the same run runs this job again
            self.ledger.event(task.name, self.stage, "wait", f"{agent} ({req['model']}) stopped on the model's rate "
                              f"limit; the run resumes when it frees up", job=job)
            raise RateLimited(f"{self.stage}: {req['model']} reached its rate limit ({limited}). Rerun the same "
                              "run to resume.")
        trials = read_job(jobs / job)
        total = Usage()
        cost = 0.0
        for t in trials:
            for k, v in t["usage"].items():
                setattr(total, k, getattr(total, k) + v)
            cost += t["cost_usd"] or 0.0
        secs = round(time.monotonic() - t0, 2)
        self.ledger.record(task.name, self.stage, req, {"job": job, "trials": trials}, total,
                           cost=cost or None, seconds=secs)
        rewards = ", ".join(str(t["reward"]) for t in trials)
        self.ledger.event(task.name, self.stage, "model", f"{agent} ({req['model']}): {len(trials)} trial(s), "
                          f"reward {rewards}, ${self.ledger.spent(task.name):.2f} spent on this task",
                          job=job, seconds=secs)
        return trials

    def __call__(self, task: Path, agent: str, attempts: int, jobs: Path, job: str,
                 extra: list[str] | None = None) -> list[Trial]:
        return [Trial(t["name"], t["reward"], t["not_passed"]) for t in self.job(task, agent, attempts, jobs, job, extra)]


def keep_source(patch: str, prefixes: list[str] | None = None) -> str:
    """Only the parts of a diff that change files in the library's code folders (tugboat.toml [repo]
    source_dirs); tests and docs are the tests' job."""
    out, keep = [], False
    dirs = [d.rstrip("/") + "/" for d in (prefixes or source_dirs())]
    for chunk in patch.split("diff --git ")[1:]:
        head = chunk.split("\n", 1)[0]
        keep = any(head.startswith(f"a/{d}") and f" b/{d}" in head for d in dirs)
        if keep:
            out.append("diff --git " + chunk)
    return "".join(out)


NOTES = """## Working notes for the Builder

- The library's code is in {package}/ under {workdir}. Make the change there.
- Edit files with shell commands, such as a short Python script or sed. There is no apply_patch command.
- Run the repository's own tests with `python -m pytest -q -x` from {workdir} before you finish."""


def draft(spec: dock.TaskSpec, folder: Path, cache: Path, broken: list[str] | None = None) -> Path:
    """A task folder the Builder can run: the real statement plus working notes (where the code is,
    how to edit it), the real image, and the draft verifier. The docked task keeps the statement alone."""
    d = replace(spec, solution_patch="", feature_tests={}, guard_tests={},
                instruction=spec.instruction.rstrip() + "\n\n" + NOTES.format(
                    package=settings()["repo"]["package"], workdir=workdir()) + "\n")
    if broken:
        listing = "\n".join(f"- {t}" for t in broken[:prompt_limit("broken_tests")])
        d = replace(d, instruction=d.instruction.rstrip() + "\n\n## Keep these existing tests passing\n\n"
                    "An earlier attempt broke these tests of the repository. The finished change must "
                    f"keep every one of them passing:\n\n{listing}\n")
    task = dock.package(d, folder, cache, keep_lists=False)
    (task / "tests" / "test.sh").write_text(dock.render("tests/draft.sh", {"workdir": workdir()}), encoding="utf-8",
                                            newline="\n")
    return task


def build(recorder: AgentRecorder, spec: dock.TaskSpec, drafts: Path, jobs: Path, cache: Path,
          repairs: int | None = None, say=print) -> dict:
    """The reference patch for a spec, or why there is none. repairs: retries after a patch that
    breaks old tests (tugboat.toml [pipeline] build_repairs)."""
    from tugboat.config import settings

    if repairs is None:
        repairs = int(settings()["pipeline"]["build_repairs"])
    agent, extra = harbor_agent("generator")
    broken: list[str] = []
    history = []
    for attempt in range(repairs + 1):
        task = draft(spec, drafts / f"attempt-{attempt}", cache, broken)
        job = f"{spec.name}-{time.strftime('%Y%m%d-%H%M%S')}-build-{attempt}"
        trials = recorder.job(task, agent, 1, jobs, job, extra)
        t = trials[0] if trials else {"reward": None, "patch": "", "not_passed": {}}
        patch = keep_source(t["patch"])
        broken = sorted(k for k, v in t["not_passed"].items() if v == "failed")
        history.append({"attempt": attempt, "reward": t["reward"], "patch_lines": patch.count("\n"),
                        "broken": broken[:prompt_limit("broken_tests")], "exception": t.get("exception")})
        if patch and t["reward"] == 1.0:
            return {"ok": True, "patch": patch, "attempts": history}
        say(f"  builder attempt {attempt + 1}: " + ("no change to the library's code" if not patch else
                                                     f"{len(broken)} old test(s) broke"))
    return {"ok": False, "patch": "", "attempts": history,
            "reason": "the builder never produced a change that keeps every old test passing"}
