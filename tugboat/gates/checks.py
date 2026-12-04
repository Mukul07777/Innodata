"""Checks G0 to G5 for one task: G0 to G3 through Harbor, G4 and G5 in the task's own image.

    G0  harbor lint finds nothing
    G1  the empty agent (nop) scores 0.0: every fail_to_pass test fails, every pass_to_pass passes
    G2  the reference (oracle) scores 1.0 on every run, with identical per-test results
    G3  sorting tests by their outcome before and after the reference gives exactly the task's lists
    G4  at least 80% of small mutants of the reference's added lines score below 1.0
    G5  every sabotage of old code in the changed functions scores 0.0
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from tugboat import harbor
from tugboat.config import settings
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


def load_lists(task: Path) -> tuple[list[str], list[str]]:
    tests = task / "tests"
    return (
        json.loads((tests / "fail_to_pass.json").read_text(encoding="utf-8")),
        json.loads((tests / "pass_to_pass.json").read_text(encoding="utf-8")),
    )


def run_agent(task: Path, agent: str, attempts: int, jobs: Path, job: str) -> list[Trial]:
    """Run an agent on the task `attempts` times, side by side, and read every trial's verifier."""
    args = ["run", "-p", harbor.in_container(task), "-a", agent, "-k", str(attempts), "-n", str(attempts)]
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


def task_image(task: Path) -> str:
    """Build the task's own image (cached by Docker) for G4 and G5."""
    tag = f"tugboat-task-{task.name}"
    subprocess.run(["docker", "build", "-q", "-t", tag, str(task / "environment")], check=True, capture_output=True)
    return tag


def run_mutants(task: Path, out: Path, shards: int) -> dict:
    """Score every mutant and sabotage in the task's image, networking off, split across containers."""
    tag = task_image(task)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    procs = []
    for k in range(shards):
        cmd = ["docker", "run", "--rm", "--network", "none",
               "-v", f"{task / 'tests'}:/tests:ro", "-v", f"{task / 'solution'}:/solution:ro",
               "-v", f"{MUTATE.parent}:/tugboat:ro", "-v", f"{out}:/out",
               tag, "python", "/tugboat/mutate.py", "--shard", f"{k}/{shards}"]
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


def g4_mutation(m: dict, need: float = 0.8) -> Gate:
    mutants = m["G4"]
    caught = sum(x["caught"] for x in mutants)
    share = caught / len(mutants) if mutants else 0.0
    ok = m["control"] == 1.0 and bool(mutants) and share >= need
    survivors = [{"id": x["id"], "operator": x["operator"], "line": x["line"]} for x in mutants if not x["caught"]]
    return Gate("G4 mutation", ok, {"caught": f"{caught} of {len(mutants)}", "share": round(share, 3),
                                    "control_reward": m["control"], "survivors": survivors})


def g5_sabotage(m: dict) -> Gate:
    sab = m["G5"]
    caught = sum(x["caught"] for x in sab)
    ok = m["control"] == 1.0 and bool(sab) and caught == len(sab)
    survivors = [{"id": x["id"], "operator": x["operator"], "line": x["line"], "reward": x["reward"]}
                 for x in sab if not x["caught"]]
    return Gate("G5 sabotage", ok, {"caught": f"{caught} of {len(sab)}", "survivors": survivors})


def write_lists(task: Path, base: Trial, after: Trial) -> dict:
    """Write fail_to_pass.json and pass_to_pass.json from one run with and without the reference."""
    m = sort_tests(base.results, after.results)
    for name in ("fail_to_pass", "pass_to_pass"):
        text = json.dumps(m[name], indent=1) + "\n"
        (task / "tests" / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")
    return m


def check(task: Path, jobs: Path, evidence: Path, runs: int, write: bool = False, say=print,
          mutation: bool = True, shards: int = 4) -> list[Gate]:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    f2p, p2p = load_lists(task)
    if write or not f2p:
        say("Sorting tests from one empty-agent run and one reference run ...")
        base = run_agent(task, "nop", 1, jobs, f"{task.name}-{stamp}-sort-nop")[0]
        after = run_agent(task, "oracle", 1, jobs, f"{task.name}-{stamp}-sort-oracle")[0]
        m = write_lists(task, base, after)
        say(f"  wrote {len(m['fail_to_pass'])} fail_to_pass and {len(m['pass_to_pass'])} pass_to_pass tests")
        f2p, p2p = load_lists(task)

    say("G0 lint ...")
    gates = [g0_lint(task)]
    say("G1 empty agent ...")
    nop = run_agent(task, "nop", 1, jobs, f"{task.name}-{stamp}-g1")
    say(f"G2 reference, {runs} runs side by side ...")
    oracle = run_agent(task, "oracle", runs, jobs, f"{task.name}-{stamp}-g2")
    if nop:
        gates.append(g1_empty_agent(nop[0], f2p, p2p))
    else:
        gates.append(Gate("G1 empty agent", False, {"error": "no trial finished"}))
    gates.append(g2_reference(oracle, runs))
    if nop and oracle:
        gates.append(g3_sorting(nop[0], oracle[0], f2p, p2p))
    else:
        gates.append(Gate("G3 sorting", False, {"error": "needs a finished G1 and G2"}))

    evidence.mkdir(parents=True, exist_ok=True)
    if mutation:
        say(f"G4 mutation and G5 sabotage, {shards} containers side by side, networking off ...")
        m = run_mutants(task, jobs / f"{task.name}-{stamp}-g4g5", shards)
        gates += [g4_mutation(m), g5_sabotage(m)]
        for gate, name in (("G4", "mutation.json"), ("G5", "sabotage.json")):
            body = {"control_reward": m["control"], "errors": m["errors"], "mutants": m[gate]}
            if gate == "G5":
                body["coverage"] = m["coverage"]
            (evidence / name).write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8", newline="\n")
    report = {
        "task": task.name,
        "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "harbor": settings()["harbor"]["version"],
        "jobs": [f"{task.name}-{stamp}-g1", f"{task.name}-{stamp}-g2"],
        "all_passed": all(g.passed for g in gates),
        "gates": [asdict(g) for g in gates],
    }
    (evidence / "gates.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    return gates
