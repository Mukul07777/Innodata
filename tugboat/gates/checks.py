"""Checks G0 to G7 for one task: G0 to G3 through Harbor, G4 and G5 in the task's own image, G6 from
the instruction and tests (its independent solve needs an API key), G7 against upstream and other tasks.

    G0  harbor lint finds nothing
    G1  the empty agent (nop) scores 0.0: every fail_to_pass test fails, every pass_to_pass passes
    G2  the reference (oracle) scores 1.0 on every run, with identical per-test results
    G3  sorting tests by their outcome before and after the reference gives exactly the task's lists
    G4  at least 80% of small mutants of the reference's added lines score below 1.0
    G5  every sabotage of old code in the changed functions scores 0.0
    G6  every requirement is tested, every test names a requirement, no patch code leaks, and a
        second model solves the task from the instruction alone
    G7  the feature's new names are absent upstream, and its fingerprint is far from every other task
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field
from pathlib import Path

from tugboat import harbor
from tugboat.config import ROOT, settings
from tugboat.model import model_id
from tugboat.gates import g6_fairness, g7_novelty
from tugboat.gates.g3_matrix import sort_tests


@dataclass
class Trial:
    name: str
    reward: float | None
    results: dict[str, str] = field(repr=False)


@dataclass
class Gate:
    gate: str
    passed: bool
    detail: dict
    pending: bool = False  # not failed: waiting for something, such as an API key


def load_lists(task: Path) -> tuple[list[str], list[str]]:
    tests = task / "tests"
    return (
        json.loads((tests / "fail_to_pass.json").read_text(encoding="utf-8")),
        json.loads((tests / "pass_to_pass.json").read_text(encoding="utf-8")),
    )


def run_agent(task: Path, agent: str, attempts: int, jobs: Path, job: str, extra: list[str] | None = None) -> list[Trial]:
    """Run an agent on the task `attempts` times, side by side, and read every trial's verifier."""
    args = ["run", "-p", harbor.in_container(task), "-a", agent, "-k", str(attempts), "-n", str(attempts)]
    args += extra or []
    if agent not in ("oracle", "nop"):  # a real agent installs itself first (claude-code: Node, then the CLI)
        args += ["--agent-setup-timeout-multiplier", str(settings()["harbor"]["agent_setup_timeout_multiplier"])]
    args += ["-o", harbor.in_container(jobs), "--job-name", job, "-y", "-q"]
    harbor.run(args, capture_output=True, encoding="utf-8", errors="replace")
    trials = []
    for d in sorted(p for p in (jobs / job).iterdir() if (p / "verifier").is_dir()):
        v = d / "verifier"
        reward = float((v / "reward.txt").read_text()) if (v / "reward.txt").exists() else None
        results = json.loads((v / "results.json").read_text()) if (v / "results.json").exists() else {}
        trials.append(Trial(d.name, reward, results))
    return trials


def g0_lint(task: Path) -> Gate:
    ignore = settings()["gates"]["lint_ignore"]
    args = ["lint", "--select", "ALL", "--json", harbor.in_container(task)]
    for rule in ignore:
        args += ["--ignore", rule]
    out = harbor.run(args, capture_output=True, encoding="utf-8", errors="replace").stdout
    findings = json_array(out)
    return Gate("G0 lint", findings == [], {"findings": findings, "ignored": ignore})


def json_array(out: str):
    """The JSON array Harbor prints, even if other lines come before it."""
    for i, ch in enumerate(out):
        if ch == "[" and (i == 0 or out[i - 1] == "\n"):
            try:
                return json.loads(out[i:])
            except json.JSONDecodeError:
                continue
    return None


def g1_empty_agent(trial: Trial, f2p: list[str], p2p: list[str]) -> Gate:
    failing = [t for t in f2p if trial.results.get(t) != "failed"]
    broken = [t for t in p2p if trial.results.get(t) != "passed"]
    ok = trial.reward == 0.0 and not failing and not broken
    detail = {"reward": trial.reward, "fail_to_pass_not_failing": failing, "pass_to_pass_not_passing": broken[:20]}
    return Gate("G1 empty agent", ok, detail)


def g2_reference(trials: list[Trial], runs: int) -> Gate:
    rewards = [t.reward for t in trials]
    identical = all(t.results == trials[0].results for t in trials)
    ok = len(trials) == runs and all(r == 1.0 for r in rewards) and identical
    return Gate("G2 reference", ok, {"rewards": rewards, "identical_per_test_results": identical})


def g3_sorting(base: Trial, after: Trial, f2p: list[str], p2p: list[str]) -> Gate:
    m = sort_tests(base.results, after.results)
    exact = m["fail_to_pass"] == sorted(f2p) and m["pass_to_pass"] == sorted(p2p)
    detail = {"fail_to_pass": len(m["fail_to_pass"]), "pass_to_pass": len(m["pass_to_pass"]), "exact": exact,
              "problems": m["problems"]}
    return Gate("G3 sorting", exact and not m["problems"] and bool(f2p), detail)


MUTATE = Path(__file__).with_name("mutate.py")


def mutate_args() -> list[str]:
    """mutate.py's settings from tugboat.toml: where the repository is, the caps and the hang limit."""
    from tugboat.config import workdir

    g = settings()["gates"]
    return ["--repo", workdir(), "--mutants", str(g["mutants_per_file"]), "--sabotages",
            str(g["sabotages_per_file"]), "--timeout", str(g["hang_seconds"])]


def task_image(task: Path) -> str:
    """Build the task's own image (cached by Docker) for G4 and G5."""
    tag = f"tugboat-task-{task.name}"
    subprocess.run(["docker", "build", "-q", "-t", tag, str(task / "environment")], check=True, capture_output=True)
    return tag


def recorded_change(evidence: Path, mutant_id: str) -> dict | None:
    """A mutant (m01...) or a sabotage (s01...) as G4 or G5 recorded it in the task's evidence."""
    for name in ("mutation.json", "sabotage.json"):
        f = evidence / name
        if f.exists():
            for m in json.loads(f.read_text(encoding="utf-8")).get("mutants", []):
                if m.get("id") == mutant_id:
                    return {**m, "gate": "G4" if name == "mutation.json" else "G5"}
    return None


def try_change(task: Path, change: str, out: Path) -> dict:
    """Score the reference plus one recorded change in the task's image, networking off, exactly as G4
    and G5 do, and name the tests it fails."""
    tag = task_image(task)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    (out / "change.patch").write_text(change, encoding="utf-8", newline="\n")
    cmd = ["docker", "run", "--rm", "--network", "none",
           "-v", f"{task / 'tests'}:/tests:ro", "-v", f"{task / 'solution'}:/solution:ro",
           "-v", f"{MUTATE.parent}:/tugboat:ro", "-v", f"{out}:/out",
           tag, "python", "/tugboat/mutate.py", "--try", "/out/change.patch", *mutate_args()]
    p = subprocess.run(cmd, capture_output=True)
    result = out / "try.json"
    if not result.exists():
        raise RuntimeError(p.stderr.decode("utf-8", "replace")[-2000:] or "the container wrote no result")
    return json.loads(result.read_text(encoding="utf-8"))


def run_mutants(task: Path, out: Path, shards: int, wrong: list[dict] | None = None) -> dict:
    """Score every mutant and sabotage in the task's image, networking off, split across containers.
    `wrong` adds model-written wrong versions (tugboat.agents.judge.wrong_versions) to G4."""
    tag = task_image(task)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    extra = []
    if wrong:
        (out / "wrong.json").write_text(json.dumps(wrong), encoding="utf-8")
        extra = ["--wrong", "/out/wrong.json"]
    procs = []
    for k in range(shards):
        cmd = ["docker", "run", "--rm", "--network", "none",
               "-v", f"{task / 'tests'}:/tests:ro", "-v", f"{task / 'solution'}:/solution:ro",
               "-v", f"{MUTATE.parent}:/tugboat:ro", "-v", f"{out}:/out",
               tag, "python", "/tugboat/mutate.py", "--shard", f"{k}/{shards}", *extra, *mutate_args()]
        procs.append(subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE))
    errors = [p.communicate()[1].decode("utf-8", "replace")[-2000:] for p in procs]
    merged = {"control": None, "coverage": None, "G4": [], "G5": [], "errors": [e for e in errors if e.strip()]}
    for f in sorted(out.glob("shard-*.json")):
        part = json.loads(f.read_text(encoding="utf-8"))
        merged["control"] = merged["control"] if part["control"] is None else part["control"]
        merged["coverage"] = merged["coverage"] if part.get("coverage") is None else part["coverage"]
        merged["G4"] += part["G4"]
        merged["G5"] += part["G5"]
    for gate in ("G4", "G5"):
        merged[gate].sort(key=lambda m: m["id"])
    return merged


def g4_mutation(m: dict, need: float | None = None) -> Gate:
    need = need if need is not None else float(settings()["gates"]["mutation_catch_share"])
    mutants = m["G4"]
    caught = sum(x["caught"] for x in mutants)
    share = caught / len(mutants) if mutants else 0.0
    ok = m["control"] == 1.0 and bool(mutants) and share >= need
    survivors = [{"id": x["id"], "operator": x["operator"], "line": x["line"],
                  **({"mistake": x["mistake"]} if x.get("mistake") else {})} for x in mutants if not x["caught"]]
    wrong = [x for x in mutants if x["operator"] == "plausible-wrong"]
    detail = {"caught": f"{caught} of {len(mutants)}", "share": round(share, 3), "need": need,
              "control_reward": m["control"], "survivors": survivors}
    if wrong:
        detail["plausible_wrong"] = f"{sum(x['caught'] for x in wrong)} of {len(wrong)}"
    return Gate("G4 mutation", ok, detail)


def g5_sabotage(m: dict) -> Gate:
    sab = m["G5"]
    caught = sum(x["caught"] for x in sab)
    ok = m["control"] == 1.0 and bool(sab) and caught == len(sab)
    survivors = [{"id": x["id"], "operator": x["operator"], "line": x["line"], "reward": x["reward"]}
                 for x in sab if not x["caught"]]
    return Gate("G5 sabotage", ok, {"caught": f"{caught} of {len(sab)}", "survivors": survivors})


def merged_gates(file: Path, fresh: list[Gate]) -> list[Gate]:
    """The gates in an earlier gates.json, with the ones just run put in their place, in G0..G7 order."""
    old = json.loads(file.read_text(encoding="utf-8")).get("gates", []) if file.exists() else []
    by_code = {g["gate"].split()[0]: Gate(g["gate"], g["passed"], g["detail"], g.get("pending", False)) for g in old}
    by_code.update({g.gate.split()[0]: g for g in fresh})
    return [by_code[c] for c in sorted(by_code, key=lambda c: int(c[1:]))]


def write_lists(task: Path, base: Trial, after: Trial) -> dict:
    """Write fail_to_pass.json and pass_to_pass.json from one run with and without the reference."""
    m = sort_tests(base.results, after.results)
    for name in ("fail_to_pass", "pass_to_pass"):
        text = json.dumps(m[name], indent=1) + "\n"
        (task / "tests" / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")
    return m


def check(task: Path, jobs: Path, evidence: Path, runs: int, write: bool = False, say=print,
          mutation: bool = True, shards: int = 0, ledger=None, novelty: bool = True,
          fairness: bool = True, wrong: list[dict] | None = None, solver=None,
          tasks_dir: Path | None = None, only: set[str] | None = None) -> list[Gate]:
    """Run the checks and write the evidence. With a ledger, every check is a timed step in the run log.

    wrong: model-written wrong versions for G4. solver: what runs G6's independent solve (default:
    Harbor directly; the pipeline passes a recorder so replays need no key). tasks_dir: the docked
    tasks G7 compares against (default: the task's own folder's siblings). only: run just these
    checks ({"G6"}, say) and merge them into the task's existing gates.json; G3 needs G1's and G2's
    runs, so asking for G3 runs them too."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = task.name
    shards = shards or int(settings()["gates"]["shards"])
    only = {g.upper() for g in only} if only else None
    if only and "G3" in only:
        only |= {"G1", "G2"}

    def want(code: str) -> bool:
        return only is None or code in only

    def step(stage: str):
        return ledger.step(name, stage) if ledger else nullcontext({})

    def record(box: dict, gate: Gate) -> Gate:
        box["result"] = asdict(gate)
        box["kind"] = "pass" if gate.passed else "wait" if gate.pending else "fail"
        box["message"] = f"{name}: {gate.gate} {'passed' if gate.passed else 'is waiting' if gate.pending else 'failed'}"
        return gate

    f2p, p2p = load_lists(task)
    if write or not f2p:
        say("Sorting tests from one empty-agent run and one reference run ...")
        with step("sort tests") as box:
            base = run_agent(task, "nop", 1, jobs, f"{name}-{stamp}-sort-nop")[0]
            after = run_agent(task, "oracle", 1, jobs, f"{name}-{stamp}-sort-oracle")[0]
            m = write_lists(task, base, after)
            box["result"] = {"fail_to_pass": len(m["fail_to_pass"]), "pass_to_pass": len(m["pass_to_pass"])}
        say(f"  wrote {len(m['fail_to_pass'])} fail_to_pass and {len(m['pass_to_pass'])} pass_to_pass tests")
        f2p, p2p = load_lists(task)

    gates: list[Gate] = []
    jobs_run: list[str] = []
    if want("G0"):
        say("G0 lint ...")
        with step("G0 lint") as box:
            gates.append(record(box, g0_lint(task)))
    nop = oracle = None
    if want("G1"):
        say("G1 empty agent ...")
        with step("G1 empty agent") as box:
            nop = run_agent(task, "nop", 1, jobs, f"{name}-{stamp}-g1")
            gate = g1_empty_agent(nop[0], f2p, p2p) if nop else Gate("G1 empty agent", False, {"error": "no trial"})
            gates.append(record(box, gate))
        jobs_run.append(f"{name}-{stamp}-g1")
    if want("G2"):
        say(f"G2 reference, {runs} runs side by side ...")
        with step("G2 reference") as box:
            oracle = run_agent(task, "oracle", runs, jobs, f"{name}-{stamp}-g2")
            gates.append(record(box, g2_reference(oracle, runs)))
        jobs_run.append(f"{name}-{stamp}-g2")
    if want("G3"):
        with step("G3 sorting") as box:
            gate = (g3_sorting(nop[0], oracle[0], f2p, p2p) if nop and oracle
                    else Gate("G3 sorting", False, {"error": "needs a finished G1 and G2"}))
            gates.append(record(box, gate))

    evidence.mkdir(parents=True, exist_ok=True)
    if mutation and (want("G4") or want("G5")):
        say(f"G4 mutation and G5 sabotage, {shards} containers side by side, networking off ...")
        with step("G4 and G5 runs") as box:
            m = run_mutants(task, jobs / f"{name}-{stamp}-g4g5", shards, wrong)
            box["result"] = {"mutants": len(m["G4"]), "sabotages": len(m["G5"]), "control": m["control"]}
        for gate_fn, stage in ((g4_mutation, "G4 mutation"), (g5_sabotage, "G5 sabotage")):
            if want(stage.split()[0]):
                with step(stage) as box:
                    gates.append(record(box, gate_fn(m)))
        for gate_key, file in (("G4", "mutation.json"), ("G5", "sabotage.json")):
            body = {"control_reward": m["control"], "errors": m["errors"], "mutants": m[gate_key]}
            if gate_key == "G5":
                body["coverage"] = m["coverage"]
            (evidence / file).write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8", newline="\n")
    if fairness and want("G6"):
        say("G6 fairness: requirement trace, leak check, independent solve ...")
        with step("G6 fairness") as box:
            ok, waiting, detail = g6_fairness.check(task, jobs, evidence, solver or run_agent,
                                                    model_id("solver"))
            gates.append(record(box, Gate("G6 fairness", ok, detail, pending=waiting)))
    if novelty and want("G7"):
        say("G7 newness: upstream main and the other tasks ...")
        with step("G7 newness") as box:
            repo = settings()["repo"]
            cache = ROOT / ".cache" / "upstream" / repo["name"]
            ok, detail = g7_novelty.check(task, tasks_dir or task.parent, cache, repo["url"], repo["base_commit"],
                                          evidence)
            gates.append(record(box, Gate("G7 newness", ok, detail)))
    if only:  # keep the earlier verdicts of the checks not run now
        gates = merged_gates(evidence / "gates.json", gates)
    earlier = json.loads((evidence / "gates.json").read_text(encoding="utf-8")) if only and (
        evidence / "gates.json").exists() else {}
    report = {
        "task": name,
        "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "harbor": settings()["harbor"]["version"],
        "run": ledger.run if ledger else None,
        "jobs": list(dict.fromkeys([*earlier.get("jobs", []), *jobs_run])) if only else jobs_run,
        "all_passed": all(g.passed for g in gates),
        "waiting_on": [g.gate for g in gates if g.pending],
        "gates": [asdict(g) for g in gates],
    }
    if only:
        report["rerun"] = {"checks": sorted(only), "at": report["checked_at"],
                           "earlier_run": earlier.get("run"), "earlier_checked_at": earlier.get("checked_at")}
    (evidence / "gates.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    if ledger:
        ok = report["all_passed"]
        failed = [g for g in gates if not g.passed and not g.pending]
        summary = ", ".join(f"{g.gate.split()[0]} {'ok' if g.passed else 'wait' if g.pending else 'FAIL'}" for g in gates)
        verdict = ("passed every check" if ok else "failed a check" if failed
                   else "passed every check so far, waiting on " + ", ".join(g.gate for g in gates if g.pending))
        ledger.event(name, "gates", "pass" if ok else "fail" if failed else "wait", f"{name} {verdict}: {summary}")
    return gates
