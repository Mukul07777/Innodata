"""The pipeline: `tugboat run --target N` turns seeds into docked tasks; `tugboat replay` rebuilds them.

For each seed, in its own thread (up to --parallel at once):

    spec      Spec Writer + ambiguity critic          instruction.md, spec.json
    build     Builder (a Harbor agent)                 solution.patch, keeping every old test green
    tests     Test Writer, blind to the patch          feature and guard tests, tagged R1..Rn
    wrong     plausible-wrong versions for G4
    package   the five-part task folder
    gates N   G0 to G7 in Docker; a failure goes to repair, at most twice, then the seed is rejected
    dock      tasks/<repo>/<name> and evidence/<repo>/<name>

Resume: every stage is a step in the run log; rerunning the same run skips finished steps, and model
calls already made are answered from the log. Replay: a new run whose model calls and agent trials
are answered from an older run's log, so the same tasks rebuild, and are re-checked in Docker,
without an API key. The run stops cleanly when the budget is spent. Each run records its model
provider (Claude or Groq); a resume or a replay uses the same one, so the requests match.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict, replace
from pathlib import Path

from tugboat import __version__, dock, review
from tugboat.agents import agentless, builder, judge, spec as spec_writer, testwriter, triage
from tugboat.agents.builder import AgentRecorder, task_digest
from tugboat.config import ROOT, path, prompt_limit, settings
from tugboat.gates import checks
from tugboat.ledger import Ledger, ReplayMiss
from tugboat.model import Model, ModelError, NeedsKey, OverBudget, model_id, provider

RESULTS = ("docked", "rebuilt", "rejected", "waiting", "review", "error")


def upstream_cache() -> Path:
    from tugboat.gates.g7_novelty import upstream

    repo = settings()["repo"]
    cache = ROOT / ".cache" / "upstream" / repo["name"]
    if not (cache / ".git").exists():
        upstream(cache, repo["url"], repo["base_commit"])
    return cache


def patched_files(patch: str, cache: Path) -> dict[str, str]:
    """{path: text after the patch} for every file the patch changes, from the base commit."""
    from tugboat.gates.g7_novelty import patched_files as after_patch

    return after_patch(patch, cache, settings()["repo"]["base_commit"])


def clean_log(text: str) -> str:
    """Pytest output without what changes from run to run, so repair prompts replay exactly."""
    text = re.sub(r"0x[0-9a-fA-F]+", "0x?", text)
    text = re.sub(r"\bin \d+\.\d+s\b.*", "", text)
    text = re.sub(r"/tmp/pytest-of-[^/\s]+/pytest-\d+/", "/tmp/pytest/", text)
    return text


def failure_sections(log: str, tests: list[str]) -> dict[str, str]:
    """The traceback pytest printed for each failing test, cleaned and cut to size."""
    out = {}
    for t in tests:
        fn = t.split("::")[-1]
        m = re.search(rf"_{{3,}} {re.escape(fn)} _{{3,}}\n(.*?)(?=\n_{{3,}} |\n={{3,}} )", log, re.S)
        out[t] = clean_log(m.group(1) if m else "")[-2500:]
    return out


class Pipeline:
    def __init__(self, ledger: Ledger, model: Model, work: Path, tasks_dir: Path, evidence_dir: Path, jobs: Path,
                 cache: Path, docking: bool = True, shards: int = 0, say=print, review_settings: dict | None = None):
        self.review = review_settings or {"mode": "auto", "stops": []}  # no stops unless a caller opts in
        self.ledger, self.model, self.work = ledger, model, work
        self.tasks_dir, self.evidence_dir, self.jobs, self.cache = tasks_dir, evidence_dir, jobs, cache
        self.docking, self.say = docking, say
        self.shards = shards or int(settings()["gates"]["shards"])
        self.lock = threading.Lock()
        self.stop = threading.Event()

    # ------------------------------------------------------------------ helpers

    def stage(self, task: str, stage: str, fn, message=None):
        done = self.ledger.step_result(task, stage)
        if done is not None:
            return done
        with self.ledger.step(task, stage) as box:
            result = fn()
            box["result"] = result
            if message:
                box["message"] = message(result)
        return result

    def recorder(self, stage: str) -> AgentRecorder:
        return AgentRecorder(self.ledger, stage)

    def build(self, ts: dock.TaskSpec, drafts: Path, repairs: int | None = None, say=print) -> dict:
        """The reference patch: a Harbor agent, or agentless edits ([models]/[groq] build_mode)."""
        if agentless.mode("build") == "agentless":
            return agentless.build(self.model, ts, drafts, self.jobs, self.cache, repairs=repairs, say=say)
        return builder.build(self.recorder("build"), ts, drafts, self.jobs, self.cache, repairs=repairs, say=say)

    def outcome(self, key: str, name: str, status: str, reason: str = "", **extra) -> dict:
        kind = {"docked": "dock", "rebuilt": "dock", "rejected": "reject", "waiting": "wait",
                                                             "review": "review"}.get(status, "error")
        self.ledger.event(name or key, "dock", kind, f"{name or key}: {status}" + (f": {reason}" if reason else ""),
                          seed=key, **extra)
        row = {"seed": key, "task": name, "status": status, "reason": reason, **extra}
        out = self.work / "outcomes"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{key}.json").write_text(json.dumps(row, indent=1) + "\n", encoding="utf-8", newline="\n")
        return row

    def ask(self, key: str, name: str, stop: str, item_id: str, make) -> dict | None:
        """A person's decision at a review stop: {"action", "reason", "edits", "keep"}, or None while it
        is still to be made (the item is written the first time). Without stops it approves by itself,
        except where the run log already holds a person's decision: replay follows what they chose."""
        stage = f"review {item_id}"
        done = self.ledger.step_result(key, stage)
        if done is not None:
            return done
        if self.review["mode"] != "ask" or stop not in self.review["stops"]:
            return {"action": "approve", "reason": "", "edits": None, "keep": None}
        item = review.read(self.ledger.folder, item_id)
        if item is None:
            if review.write_item(self.ledger.folder, make()):
                self.ledger.event(key, "review", "review", f"{name or key}: waiting for your review: {item_id}")
            item = review.load(item_id, self.ledger.folder)
        decision = item.get("decision")
        if not decision:
            return None
        with self.ledger.step(key, stage) as box:
            box["result"] = decision
            box["kind"] = "review"
            box["message"] = (f"{name or key}: you chose {decision['action']} at {stop}"
                              + (f": {decision['reason']}" if decision.get("reason") else ""))
        return decision

    def waiting_for(self, key: str, name: str, item_id: str) -> dict:
        return self.outcome(key, name, "review", f"waiting for your review: tugboat review {item_id}")

    def task_name(self, spec: dict, seed: dict) -> str:
        name = spec["name"]
        theirs = self.tasks_dir / name
        if (theirs / "task.toml").exists() and self.docking:
            meta = dock.TaskSpec.from_task(theirs)
            if meta.upstream_request != (seed.get("url") or ""):
                name = f"{name}-{seed['number']}"
        return name

    # ------------------------------------------------------------------ one seed

    def one(self, seed: dict) -> dict:
        key = f"seed-{seed['number']}"
        name = ""
        try:
            return self._one(seed, key)
        except NeedsKey as e:
            return self.outcome(key, name, "waiting", str(e))
        except OverBudget as e:
            self.stop.set()
            return self.outcome(key, name, "waiting", str(e))
        except ModelError as e:
            return self.outcome(key, name, "rejected", str(e))
        except ReplayMiss as e:
            return self.outcome(key, name, "error", f"replay diverged: {e}")
        except Exception as e:  # noqa: BLE001 - one seed's failure must not stop the others
            return self.outcome(key, name, "error", repr(e)[:500])

    def _one(self, seed: dict, key: str) -> dict:
        say = self.say
        part = seed["part"]  # triage gives every kept seed one of [parts]
        spec = self.stage(key, "spec", lambda: spec_writer.write(self.model, seed, part, key),
                          lambda s: f"{key}: spec {'written: ' + s['name'] if s['feasible'] else 'infeasible'}")
        if not spec["feasible"]:
            return self.outcome(key, "", "rejected", f"spec: {spec['infeasible_reason']}")
        name = self.task_name(spec, seed)
        instruction = spec_writer.render_instruction(spec)
        asked = self.ask(key, name, "spec", f"{key}.spec",
                         lambda: review.spec_item(self.ledger.run, key, name, seed, spec, instruction))
        if asked is None:
            return self.waiting_for(key, name, f"{key}.spec")
        if asked["action"] == "reject":
            return self.outcome(key, name, "rejected", f"the person rejected the statement: {asked['reason']}")
        if asked["action"] == "edit":
            spec = review.apply_spec_edits(spec, asked["edits"])
            instruction = spec_writer.render_instruction(spec)
        gen, solver = model_id("generator"), model_id("solver")
        ts = dock.TaskSpec(name=name, description=spec["description"], keywords=spec["keywords"],
                           upstream_request=seed.get("url") or "", surface=spec["surface"],
                           change_kind=spec["change_kind"], instruction=instruction, solution_patch="",
                           feature_tests={}, guard_tests={}, generator=f"tugboat {__version__}",
                           models=[gen, solver])
        ws = self.work / "tasks-work" / name
        ws.mkdir(parents=True, exist_ok=True)
        (ws / "spec.json").write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8", newline="\n")
        say(f"[{name}] spec ready: {len(spec['requirements'])} requirements")

        b = self.stage(name, "build", lambda: self.build(ts, ws / "drafts", say=lambda m: say(f"[{name}]{m}")),
                       lambda r: f"{name}: reference patch " + ("built" if r["ok"] else "not built"))
        if not b["ok"]:
            return self.outcome(key, name, "rejected", f"build: {b['reason']}")
        n = 1
        while True:  # a person may ask for the patch again, with advice; each try is a new item
            item_id = f"{key}.patch" if n == 1 else f"{key}.patch-{n}"
            asked = self.ask(key, name, "patch", item_id, lambda: review.patch_item(self.ledger.run, key, name, b, n))
            if asked is None:
                return self.waiting_for(key, name, item_id)
            if asked["action"] == "reject":
                return self.outcome(key, name, "rejected", f"the person rejected the patch: {asked['reason']}")
            if asked["action"] != "redo":
                break
            b = self.stage(name, f"redo {n}", lambda: self.build(
                replace(ts, instruction=self.with_advice(ts.instruction, asked["reason"])),
                ws / f"redo-{n}", repairs=1, say=lambda m: say(f"[{name}]{m}")),
                lambda r: f"{name}: reference patch rebuilt after your advice: " + ("built" if r["ok"] else "not built"))
            if not b["ok"]:
                return self.outcome(key, name, "rejected", f"build: {b['reason']}")
            n += 1
        ts = replace(ts, solution_patch=b["patch"])
        say(f"[{name}] reference patch: {b['patch'].count(chr(10))} lines")

        t = self.stage(name, "tests", lambda: dict(zip(("feature", "guard"),
                                                       testwriter.write(self.model, spec, instruction, name))),
                       lambda r: f"{name}: {sum(len(v) for v in r.values())} test files written blind")
        ts = replace(ts, feature_tests=t["feature"], guard_tests=t["guard"])

        wrong = self.stage(name, "wrong versions", lambda: {"versions": judge.wrong_versions(
            self.model, name, spec, instruction, ts.solution_patch, patched_files(ts.solution_patch, self.cache))},
            lambda r: f"{name}: {len(r['versions'])} plausible-wrong versions for G4")["versions"]

        repairs = []
        rounds = 1 + int(settings()["pipeline"]["check_repairs"])
        for attempt in range(rounds):
            task = dock.package(ts, self.work / "tasks", self.cache, keep_lists=False)
            ev = self.work / "evidence" / name
            say(f"[{name}] checks, round {attempt + 1} ...")
            res = self.stage(name, f"gates {attempt + 1}", lambda: self.gates(task, ev, wrong),
                             lambda r: f"{name}: checks round {attempt + 1}: " + r["summary"])
            failed = [g for g in res["gates"] if not g["passed"] and not g["pending"]]
            if not failed:
                return self.finish(key, name, task, ev, spec, b, repairs, res)
            if attempt == rounds - 1:
                break
            fix = self.stage(name, f"repair {attempt + 1}", lambda: self.repair(name, spec, instruction, ts, task, ev,
                                                                              res, attempt),
                             lambda r: f"{name}: repair {attempt + 1}: {r['action']}")
            repairs.append(fix)
            if fix["action"] == "accept":
                return self.finish(key, name, task, ev, spec, b, repairs, res, accepted=fix["reason"])
            if fix["action"] == "reject":
                return self.outcome(key, name, "rejected", fix["reason"], repairs=len(repairs))
            if fix.get("feature") is not None:
                ts = replace(ts, feature_tests=fix["feature"], guard_tests=fix["guard"])
            if fix.get("patch"):
                ts = replace(ts, solution_patch=fix["patch"])
        names = ", ".join(g["gate"] for g in failed)
        return self.outcome(key, name, "rejected", f"still failing after {len(repairs)} repair(s): {names}",
                            repairs=len(repairs))

    # ------------------------------------------------------------------ checks and repairs

    def gates(self, task: Path, ev: Path, wrong: list[dict]) -> dict:
        gs = checks.check(task, self.jobs, ev, settings()["gates"]["reference_runs"], write=True,
                          say=lambda m: self.say(f"[{task.name}] {m}"), shards=self.shards, ledger=self.ledger,
                          wrong=wrong, solver=agentless.solver_for(self.ledger, self.model, self.cache), tasks_dir=self.tasks_dir)
        rows = [asdict(g) for g in gs]
        report = json.loads((ev / "gates.json").read_text(encoding="utf-8"))
        summary = ", ".join(f"{g['gate'].split()[0]} {'ok' if g['passed'] else 'wait' if g['pending'] else 'FAIL'}"
                            for g in rows)
        return {"gates": rows, "jobs": report.get("jobs", []), "summary": summary}

    def repair(self, name: str, spec: dict, instruction: str, ts: dock.TaskSpec, task: Path, ev: Path, res: dict,
               attempt: int) -> dict:
        by = {g["gate"].split()[0]: g for g in res["gates"]}
        bad = {k for k, g in by.items() if not g["passed"] and not g["pending"]}
        if "G0" in bad:
            return {"action": "reject", "reason": f"G0 lint: {by['G0']['detail'].get('findings')}"}
        if "G7" in bad:
            d = by["G7"]["detail"]
            why = (f"already upstream: {', '.join(d.get('found_upstream') or [])}" if d.get("found_upstream")
                   else f"too close to {d.get('nearest')}")
            return {"action": "reject", "reason": f"G7 newness: {why}"}
        notes: list[str] = []
        new_patch = ""
        g3 = by.get("G3", {}).get("detail", {})
        problems = [p["test"] for p in g3.get("problems", []) if "test_tugboat_" in p["test"]]
        broken_old = [p["test"] for p in g3.get("problems", []) if "test_tugboat_" not in p["test"]]
        if problems or broken_old:
            log = self.oracle_log(res)
            fails = failure_sections(log, problems + broken_old[:5])
            tests = {**ts.feature_tests, **ts.guard_tests}
            v = judge.verdict(self.model, name, spec, instruction, ts.solution_patch, fails,
                              {n: s for n, s in tests.items() if any(n.removesuffix(".py") in p for p in problems)}
                              or tests)
            if v["side"] == "statement":
                return {"action": "reject", "reason": f"the statement is ambiguous: {v['explanation']}"}
            if v["side"] in ("tests", "both"):
                notes.append("These tests fail even with a correct implementation:\n"
                             + "\n".join(f"- {p}" for p in problems) + f"\nThe judge says: {v['advice_for_tests']}")
            if v["side"] in ("patch", "both") or broken_old:
                fixed = self.rebuild(name, ts, v["advice_for_patch"], broken_old)
                if not fixed:
                    return {"action": "reject", "reason": "the builder could not fix the patch the judge rejected"}
                new_patch = fixed
        if g3.get("fail_to_pass") == 0:
            notes.append("Every feature test already passes on the old code, so none checks the new behaviour.")
        if "G2" in bad and not by["G2"]["detail"].get("identical_per_test_results", True):
            notes.append("Some test results differ between identical runs. Remove anything that depends on time, "
                         "randomness, ordering or the environment.")
        survivors = []
        for gate, file in (("G4", "mutation.json"), ("G5", "sabotage.json")):
            if gate in bad and (ev / file).exists():
                body = json.loads((ev / file).read_text(encoding="utf-8"))
                survivors += [{"id": m["id"], "operator": m["operator"], "change": m.get("change") or m.get("mistake")}
                              for m in body["mutants"] if not m["caught"]]
        if survivors:
            gaps = judge.gaps(self.model, name, spec, instruction, ts.solution_patch,
                              survivors[:prompt_limit("survivors")])
            notes.append("Wrong implementations still pass every test. Add tests for these behaviours:\n"
                         + "\n".join(f"- ({g['kind']}, {g['requirement']}) {g['behaviour']}" for g in gaps))
        if "G6" in bad:
            tr = json.loads((ev / "trace.json").read_text(encoding="utf-8"))
            t, lk = tr["trace"], tr["leak"]
            if not lk["passed"]:
                return {"action": "reject", "reason": "G6: the statement contains code from the reference patch"}
            if t["untested_requirements"]:
                notes.append("No test checks: " + ", ".join(t["untested_requirements"]))
            if t["tests_without_requirement"] or t["unknown_requirements"]:
                notes.append("Fix the requirement tags of: " + ", ".join(t["tests_without_requirement"]
                                                                          + t["unknown_requirements"]))
            solve = json.loads((ev / "solve.json").read_text(encoding="utf-8"))
            if solve.get("status") == "done" and solve.get("reward") != 1.0:
                failed = solve.get("failed_tests", [])[:prompt_limit("failed_tests")]
                v = judge.solve_verdict(self.model, name, spec, instruction, failed,
                                        {**ts.feature_tests, **ts.guard_tests})
                if v["side"] == "statement":
                    return {"action": "reject", "reason": f"G6: an independent solver read the statement differently: "
                                                          f"{v['explanation']}"}
                if v["side"] == "tests":
                    notes.append(f"An independent solver failed some tests; the judge says: {v['advice_for_tests']}")
                elif bad == {"G6"} and t["passed"] and not notes:
                    # Plan rule 5: a plain solver mistake keeps the task; it shows the task is hard.
                    return {"action": "accept", "reason": f"the independent solver made a plain mistake: "
                                                          f"{v['explanation']}", "solve_triage": v}
        if not notes and not new_patch:
            return {"action": "reject", "reason": "a check failed in a way no repair covers: " + ", ".join(sorted(bad))}
        out: dict = {"action": "", "notes": notes}
        if notes:
            feature, guard = testwriter.write(self.model, spec, instruction, name, feedback="\n\n".join(notes),
                                              current=(ts.feature_tests, ts.guard_tests))
            out.update(feature=feature, guard=guard)
        if new_patch:
            out["patch"] = new_patch
        out["action"] = " and ".join(x for x in ("revise the tests" if notes else "",
                                                 "rebuild the patch" if new_patch else "") if x)
        return out

    def oracle_log(self, res: dict) -> str:
        for job in res.get("jobs", []):
            if job.endswith("-g2"):
                for log in sorted((self.jobs / job).glob("*/verifier/pytest.log")):
                    return log.read_text(encoding="utf-8", errors="replace")
        return ""

    @staticmethod
    def with_advice(instruction: str, advice: str) -> str:
        """The statement with a "Review notes" section: advice for a rebuild, from the judge or a person."""
        return instruction.rstrip() + ("\n\n## Review notes\n\n" + advice.strip() + "\n" if advice.strip() else "\n")

    def rebuild(self, name: str, ts: dock.TaskSpec, advice: str, broken: list[str]) -> str:
        b = self.build(replace(ts, instruction=self.with_advice(ts.instruction, advice)), self.work / "tasks-work" / name / "rebuild", repairs=1,
                       say=lambda m: self.say(f"[{name}]{m}"))
        return b["patch"] if b["ok"] else ""

    # ------------------------------------------------------------------ docking

    def finish(self, key: str, name: str, task: Path, ev: Path, spec: dict, b: dict, repairs: list, res: dict,
               accepted: str = "") -> dict:
        asked = self.ask(key, name, "dock", f"{key}.dock", lambda: review.dock_item(self.ledger.run, key, name, res, task))
        if asked is None:
            return self.waiting_for(key, name, f"{key}.dock")
        if asked["action"] == "reject":
            return self.outcome(key, name, "rejected", f"the person rejected the task at the dock: {asked['reason']}")
        (ev / "spec.json").write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8", newline="\n")
        if accepted:
            (ev / "triage.json").write_text(json.dumps({"G6": accepted}, indent=1) + "\n", encoding="utf-8",
                                            newline="\n")
        (ev / "build.json").write_text(json.dumps({"attempts": b["attempts"], "repairs": repairs}, indent=1) + "\n",
                                       encoding="utf-8", newline="\n")
        waiting = [g["gate"] for g in res["gates"] if g["pending"]]
        if not self.docking:
            return self.outcome(key, name, "rebuilt", "", digest=task_digest(task), waiting=waiting)
        with self.lock:
            dest, dest_ev = self.tasks_dir / name, self.evidence_dir / name
            shutil.rmtree(dest, ignore_errors=True)
            shutil.copytree(task, dest)
            shutil.rmtree(dest_ev, ignore_errors=True)
            shutil.copytree(ev, dest_ev)
        self.say(f"[{name}] docked" + (f" (waiting on {', '.join(waiting)})" if waiting else ""))
        return self.outcome(key, name, "docked", "", digest=task_digest(dest), waiting=waiting)

    # ------------------------------------------------------------------ many seeds

    def approved_seeds(self, seeds: list[dict], results: list[dict]) -> list[dict]:
        """The seeds a person lets the run work on. While the list waits for a decision, or when it is
        rejected, no seed is worked: each gets an outcome in `results` and the queue is empty."""
        asked = self.ask("run", "", "seeds", "run.seeds", lambda: review.seeds_item(self.ledger.run, seeds))             if seeds else {"action": "approve", "keep": None}
        if asked is None:
            results += [self.waiting_for(f"seed-{s['number']}", "", "run.seeds") for s in seeds]
            return []
        if asked["action"] == "reject":
            results += [self.outcome(f"seed-{s['number']}", "", "rejected", "the person did not approve these seeds")
                        for s in seeds]
            return []
        keep = asked.get("keep")
        dropped = [s for s in seeds if keep is not None and int(s["number"]) not in keep]
        results += [self.outcome(f"seed-{s['number']}", "", "rejected", "you left this request out at the seeds review")
                    for s in dropped]
        return [s for s in seeds if s not in dropped]

    def run(self, seeds: list[dict], target: int, parallel: int) -> list[dict]:
        results: list[dict] = []
        queue = self.approved_seeds(seeds, results)
        with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
            running = set()
            while queue or running:
                done_ok = sum(r["status"] in ("docked", "rebuilt") for r in results)
                while queue and len(running) < parallel and done_ok + len(running) < target and not self.stop.is_set():
                    running.add(pool.submit(self.one, queue.pop(0)))
                if not running:
                    break
                finished, running = wait(running, return_when=FIRST_COMPLETED)
                for f in finished:
                    results.append(f.result())
        return results


# ---------------------------------------------------------------------- entry points


def seeds_for(target: int, oversample: float = 0.0, count: int = 0) -> list[dict]:
    """The seeds a run starts from: `count` of them, else target x [pipeline] oversample."""
    triaged = triage.load(ROOT / "seeds" / settings()["repo"]["name"] / "triaged.jsonl")
    if not triaged:
        raise NeedsKey("no triaged seeds yet: run `tugboat triage` (it calls a model)")
    docked = set()
    tasks_dir = path("tasks")
    for t in tasks_dir.iterdir() if tasks_dir.exists() else []:
        if (t / "task.toml").exists():
            docked.add(dock.TaskSpec.from_task(t).upstream_request)
    fresh = [s for s in triaged if (s.get("url") or s["title"]) not in docked]
    oversample = oversample or float(settings()["pipeline"]["oversample"])
    return triage.pick(fresh, count or max(target, int(target * oversample + 0.5)))


def make(ledger: Ledger, work: Path, tasks_dir: Path, docking: bool, parallel: int, shards: int, say,
         auto: bool = False) -> Pipeline:
    parallel = parallel or int(settings()["pipeline"]["parallel"])
    concurrency = max(2, parallel * 2)
    return Pipeline(ledger, Model(ledger, concurrency=concurrency), work, tasks_dir, path("evidence"), path("jobs"),
                    upstream_cache(), docking=docking, shards=shards, say=say,
                    review_settings=review.review_settings(auto))


def report(results: list[dict], ledger: Ledger, folder: Path) -> dict:
    counts = {s: sum(r["status"] == s for r in results) for s in RESULTS}
    body = {"run": ledger.run, "finished_at": time.strftime("%Y-%m-%d %H:%M:%S"), "counts": counts,
            "spent_usd": round(ledger.spent(), 4), "results": results}
    (folder / "pipeline.json").write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8", newline="\n")
    return body


def run(target: int, run_name: str | None = None, parallel: int = 0, shards: int = 0, say=print,
        seed_count: int = 0, auto: bool = False, use: str | None = None) -> dict:
    """Make up to `target` new docked tasks from `seed_count` seeds (default: target x [pipeline]
    oversample). Rerunning the same run name resumes it, with the seeds it started with. A target of 0 is
    the one the run started with, else the low end of [targets] ready_tasks. `auto` skips every review
    stop ([review] in tugboat.toml); otherwise the run waits at each stop that has no decision yet."""
    s = settings()
    seeds, used, started_with = None, None, 0
    if run_name and (path("runs") / run_name / "ledger.sqlite").exists():
        with Ledger(path("runs") / run_name, run_name) as old:
            seeds = old.settings().get("pipeline", {}).get("seeds")
            used = old.settings().get("pipeline", {}).get("provider")
            started_with = old.settings().get("pipeline", {}).get("target", 0)
    target = target or started_with or s["targets"]["ready_tasks"][0]
    seeds = seeds or seeds_for(target, count=seed_count)
    switched = bool(use and used and use != used)
    restore = use_provider(use or used)  # a resumed run keeps its provider unless the person picks another
    ledger = Ledger.create(path("runs"), run_name, prices=s["prices"],
                           settings={"tugboat": s, "pipeline": {"target": target, "seeds": seeds,
                                                                "provider": provider()}})
    try:
        ledger.event(None, "run", "start", f"run {ledger.run}: {len(seeds)} seeds for {target} tasks")
        if switched:
            ledger.pin_provider(use)
            ledger.event(None, "run", "provider", f"model calls go to {use} from now on (they went to {used})")
        p = make(ledger, ledger.folder / "work", path("tasks"), True, parallel, shards, say, auto=auto)
        results = p.run(seeds, target, parallel)
        body = report(results, ledger, ledger.folder)
        c = body["counts"]
        ledger.event(None, "run", "done", f"run {ledger.run}: {c['docked']} docked, {c['rejected']} rejected, "
                     f"{c['waiting']} waiting, {c['review']} waiting for you, {c['error']} errors, "
                     f"${body['spent_usd']:.2f}")
        return body
    finally:
        ledger.close()
        restore()


def use_provider(name: str | None):
    """Pin the model provider (TUGBOAT_PROVIDER) for a resumed or replayed run, so its requests are
    built exactly as recorded; returns a function that puts the old setting back."""
    old = os.environ.get("TUGBOAT_PROVIDER")
    if name:
        os.environ["TUGBOAT_PROVIDER"] = name

    def restore() -> None:
        if old is None:
            os.environ.pop("TUGBOAT_PROVIDER", None)
        else:
            os.environ["TUGBOAT_PROVIDER"] = old

    return restore


def replay(source_run: str | None = None, parallel: int = 0, shards: int = 0, say=print) -> dict:
    """Rebuild every task of a recorded run with no API key and compare it with what was docked."""
    s = settings()
    src_folder = Ledger.find(path("runs"), source_run)
    with Ledger(src_folder, src_folder.name) as old:
        pipe = old.settings().get("pipeline", {})
    if not pipe.get("seeds"):
        raise ValueError(f"{src_folder.name} is not a `tugboat run`: it has no seeds to replay")
    src_report = json.loads((src_folder / "pipeline.json").read_text(encoding="utf-8")) \
        if (src_folder / "pipeline.json").exists() else {"results": []}
    name = f"replay-{src_folder.name}-{time.strftime('%H%M%S')}"
    restore = use_provider(pipe.get("provider"))  # build the requests the recorded run made
    ledger = Ledger.create(path("runs"), name, replay_from=src_folder / "ledger.sqlite", prices=s["prices"],
                           settings={"tugboat": s, "pipeline": {**pipe, "replay_of": src_folder.name}})
    try:
        ledger.event(None, "run", "start", f"replay of {src_folder.name}: no API calls, every check re-run")
        p = make(ledger, ledger.folder / "work", path("tasks"), False, parallel, shards, say, auto=True)
        results = p.run(pipe["seeds"], pipe["target"], parallel)
        docked = {r["task"]: r.get("digest") for r in src_report["results"] if r["status"] == "docked"}
        for r in results:
            if r["status"] == "rebuilt":
                r["identical"] = docked.get(r["task"]) == r.get("digest")
        body = report(results, ledger, ledger.folder)
        same = sum(bool(r.get("identical")) for r in results)
        body["identical"] = f"{same} of {len(docked)}"
        (ledger.folder / "pipeline.json").write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8",
                                                     newline="\n")
        ledger.event(None, "run", "done", f"replay rebuilt {same} of {len(docked)} docked tasks identically, $0.00")
        return body
    finally:
        ledger.close()
        restore()


def triage_seeds(run_name: str | None = None, mine_ideas: int | None = None, say=print) -> dict:
    """Triage the candidate issues and add mined ideas; writes seeds/<repo>/triaged.jsonl."""
    s = settings()
    seeds_dir = ROOT / "seeds" / s["repo"]["name"]
    candidates = triage.load(seeds_dir / "candidates.jsonl")
    snapshot = json.loads((seeds_dir / "snapshot.json").read_text(encoding="utf-8"))
    ledger = Ledger.create(path("runs"), run_name, prices=s["prices"], settings={"tugboat": s})
    try:
        model = Model(ledger)
        rows = triage.triage(model, candidates, snapshot, say=say)
        if mine_ideas is None:
            mine_ideas = int(s["triage"]["mine_ideas"])
        if mine_ideas:
            rows += triage.mine(model, rows, mine_ideas)
        triage.save(rows, seeds_dir / "triaged.jsonl")
        kept = sum(bool(r.get("keep")) for r in rows)
        ledger.event(None, "triage", "done", f"triage: {kept} of {len(rows)} seeds kept, ${ledger.spent():.2f}")
        return {"rows": len(rows), "kept": kept, "spent_usd": ledger.spent()}
    finally:
        ledger.close()
