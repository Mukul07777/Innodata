"""Sea trials: real agents attempt docked tasks, so each task gets a measured difficulty.

    tugboat trials tasks/click-cf19179/no-color-env -k 3

Each configuration (a Harbor agent and a model) runs k attempts. Per configuration: mean reward,
full-solve rate, regression-break rate (reward 0.0 because an old test broke), dollars and minutes
per attempt. Per requirement type (core, precedence, edge case, ...): how often agents miss it. The
difficulty label comes from the mean reward across configurations: easy at 0.67 or more, medium from
0.34, hard below. Trials never decide whether a task is valid; the checks G0 to G7 do.

Every job goes through the run log (AgentRecorder), so trials are paid for once and replay free.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path

from tugboat.agents.builder import AgentRecorder
from tugboat.config import path, settings
from tugboat.gates import checks, g6_fairness
from tugboat.ledger import Ledger
from tugboat.model import agent_kwarg


def configs() -> dict[str, dict]:
    """tugboat.toml [trials.configs]: name -> provider, Harbor agent, model and label."""
    return settings().get("trials", {}).get("configs", {})


def default_configs() -> list[str]:
    """The configurations the current provider can run (tugboat.model.provider)."""
    from tugboat.model import provider

    return [name for name, c in configs().items() if c["provider"] == provider()]


def harbor_args(name: str) -> tuple[str, str, list[str]]:
    """(agent, model, Harbor arguments) for a configuration: the model with its provider's LiteLLM
    prefix, plus the provider's agent_kwargs when the agent is the provider's own harbor_agent."""
    c = configs()[name]
    s = settings()
    table = s[c["provider"]] if c["provider"] in ("groq", "local") else s["models"]
    extra = ["-m", f"{table['litellm_prefix']}/{c['model']}"]
    kwargs = c.get("kwargs", table.get("agent_kwargs", {}) if c["agent"] == table["harbor_agent"] else {})
    for key, value in kwargs.items():
        extra += ["--ak", agent_kwarg(key, value)]
    return c["agent"], c["model"], extra


def label(mean: float) -> str:
    t = settings().get("trials", {})
    return ("easy" if mean >= float(t.get("easy_from", 0.67)) else
            "medium" if mean >= float(t.get("medium_from", 0.34)) else "hard")


def requirement_types(task: Path, evidence: Path) -> dict[str, str]:
    """{"R1": "core", ...} from the spec when the pipeline wrote one; hand-built tasks have none."""
    spec = evidence / "spec.json"
    if spec.exists():
        return {r["id"]: r["type"] for r in json.loads(spec.read_text(encoding="utf-8"))["requirements"]}
    return {}


def minutes(t: dict) -> float | None:
    try:
        a = datetime.fromisoformat(t["started"].replace("Z", "+00:00"))
        b = datetime.fromisoformat(t["finished"].replace("Z", "+00:00"))
        return round((b - a).total_seconds() / 60, 2)
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def score_trials(trials: list[dict], f2p: list[str], p2p: list[str], tags: dict[str, dict],
                 types: dict[str, str]) -> dict:
    p2p_set = set(p2p)
    rewards = [t["reward"] or 0.0 for t in trials]
    broke = [any(k in p2p_set and v != "passed" for k, v in t["not_passed"].items()) for t in trials]
    missed: dict[str, int] = {}
    missed_types: dict[str, int] = {}
    for t in trials:
        for test in f2p:
            if t["not_passed"].get(test, "passed") != "passed":
                fn = re.sub(r"\[.*\]$", "", test.split("::")[-1])
                for r in tags.get(fn, {}).get("requirements", []):
                    missed[r] = missed.get(r, 0) + 1
                    kind = types.get(r, "unlabelled")
                    missed_types[kind] = missed_types.get(kind, 0) + 1
    costs = [t.get("cost_usd") for t in trials if t.get("cost_usd") is not None]
    mins = [m for m in (minutes(t) for t in trials) if m is not None]
    n = len(trials) or 1
    return {
        "attempts": len(trials),
        "rewards": rewards,
        "mean_reward": round(sum(rewards) / n, 3),
        "full_solve_rate": round(sum(r == 1.0 for r in rewards) / n, 3),
        "regression_break_rate": round(sum(broke) / n, 3),
        "usd_per_attempt": round(sum(costs) / len(costs), 3) if costs else None,
        "minutes_per_attempt": round(sum(mins) / len(mins), 1) if mins else None,
        "missed_requirements": dict(sorted(missed.items())),
        "missed_by_type": dict(sorted(missed_types.items(), key=lambda x: -x[1])),
        "errors": [t["exception"] for t in trials if t.get("exception")],
    }


def run(task: Path, ledger: Ledger, configs: list[str], attempts: int = 3, say=print) -> dict:
    jobs, evidence = path("jobs"), path("evidence") / task.name
    f2p, p2p = checks.load_lists(task)
    tags = g6_fairness.test_tags(task)
    types = requirement_types(task, evidence)
    rec = AgentRecorder(ledger, "sea trials")
    out = {}
    for cfg in configs:
        agent, model, extra = harbor_args(cfg)
        job = f"{task.name}-{time.strftime('%Y%m%d-%H%M%S')}-trial-{cfg.replace('/', '-')}"
        say(f"  {cfg}: {attempts} attempt(s) ...")
        trials = rec.job(task, agent, attempts, jobs, job, extra)
        out[cfg] = {"agent": agent, "model": model, **score_trials(trials, f2p, p2p, tags, types)}
        say(f"    mean reward {out[cfg]['mean_reward']}, solved {out[cfg]['full_solve_rate']:.0%}, "
            f"broke old tests {out[cfg]['regression_break_rate']:.0%}")
    means = [c["mean_reward"] for c in out.values()]
    overall = round(sum(means) / len(means), 3) if means else 0.0
    body = {"task": task.name, "ran_at": time.strftime("%Y-%m-%d %H:%M:%S"), "run": ledger.run,
            "configs": out, "mean_reward": overall, "difficulty": label(overall),
            "note": "no configuration solved it: read the traces before calling it hard"
            if out and all(c["full_solve_rate"] == 0 for c in out.values()) else ""}
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "trials.json").write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8", newline="\n")
    ledger.event(task.name, "sea trials", "done", f"{task.name}: sea trials say {body['difficulty']} "
                 f"(mean reward {overall})", difficulty=body["difficulty"])
    return body
