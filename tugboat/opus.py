"""tugboat opus: everything that waits for a Claude key, in one command, with the person deciding.

    1. Check the key and the model, for free (token counting costs nothing).
    2. Make new tasks with Claude Opus 5.5 from open click issues: the full pipeline, stopping at every
       review stop for your decision, and continuing after it.
    3. G6 on every task: a second model (Claude Sonnet 5.5) solves each task blind from instruction.md.
    4. The guide's official checks on every task: harbor run -a nop (expect 0.0) and -a oracle (expect 1.0).
    5. One summary: runs/<run>/opus-summary.json and the lines printed at the end.

Each step is the ordinary Tugboat command, so any of them can be run again on its own. A run that
stops (the cap is reached, you close the window) resumes where it stopped: run the same command again.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from tugboat.config import ROOT, load_env, path, settings


def tugboat(*args: str, env: dict | None = None) -> int:
    """One Tugboat command in this window, so its questions reach the person."""
    return subprocess.run([sys.executable, "-m", "tugboat", *args], cwd=ROOT, env=env).returncode


def last_line(*args: str, env: dict | None = None) -> tuple[int, str]:
    p = subprocess.run([sys.executable, "-m", "tugboat", *args], cwd=ROOT, env=env, capture_output=True,
                       encoding="utf-8", errors="replace")
    sys.stdout.write(p.stdout)
    sys.stderr.write(p.stderr)
    return p.returncode, p.stdout


def official(task: Path, agent: str, out: Path) -> float | None:
    """The guide's exact check: harbor run -p <task> -a <agent> -k 1 -o <out> --no-delete -y. The reward,
    or None when the trial did not finish."""
    from tugboat import harbor

    job = out / f"{task.name}-{agent}"
    harbor.run(["run", "-p", harbor.in_container(task), "-a", agent, "-k", "1", "-o", harbor.in_container(job),
                "--no-delete", "-y", "-q"], capture_output=True)
    rewards = sorted(job.glob("*/*/verifier/reward.txt"))
    return float(rewards[-1].read_text().strip()) if rewards else None


def go(target: int, budget: float, run: str, skip_make: bool, skip_g6: bool, say=print) -> int:
    from tugboat import review as reviews
    from tugboat.model import check_claude, claude_key

    load_env()
    say("Tugboat on Claude Opus 5.5: make tasks, check them, prove them.\n")

    # 1 -------------------------------------------------------------- the key, for free
    if not claude_key():
        say("No Claude key yet. Put this line in the file .env at the top of the repository, then run this again:\n"
            "    ANTHROPIC_API_KEY=sk-ant-...\n"
            "(console.anthropic.com > API keys. Never paste a key into a chat.)")
        return 2
    try:
        model = check_claude()
    except Exception as e:  # the SDK's own error says what is wrong: a bad key, no access to the model
        say(f"The key did not work: {type(e).__name__}: {e}")
        return 2
    say(f"[1/5] The key works and reaches {model} (checked by counting tokens, which costs nothing).")
    env = {**os.environ, "TUGBOAT_PROVIDER": "anthropic", "TUGBOAT_BUDGET_USD": str(budget)}
    say(f"      This run stops by itself once its model calls reach ${budget:.0f}. For a hard limit on the key,\n"
        f"      also set one at console.anthropic.com > Billing > Limits.\n")

    tasks_dir = path("tasks")
    before = {p.name for p in tasks_dir.iterdir() if (p / "task.toml").exists()}

    # 2 -------------------------------------------------------------- make tasks, with your decisions
    if not skip_make:
        say(f"[2/5] Making {target} new task(s) from open click issues (run '{run}').")
        say("      The run stops for you at each review stop; decide there, and it carries on.\n")
        for _ in range(50):  # each pass ends at a review stop, at the cap, or when the run is done
            code, out = last_line("run", "--run", run, "--target", str(target), "--provider", "anthropic", env=env)
            folder = path("runs") / run
            waiting = reviews.pending(folder) if folder.exists() else []
            if waiting:
                say(f"\n      {len(waiting)} decision(s) wait for you.\n")
                tugboat("review", "--run", run, env=env)
                if reviews.pending(folder):
                    say(f"Stopped with decisions still open. Run this again to carry on: opus.bat (or tugboat opus)")
                    return 3
                continue
            if "over budget" in out.lower() or "has spent" in out.lower():
                say("The run reached its cap. Raise --budget to carry on.")
            break
    made = sorted({p.name for p in tasks_dir.iterdir() if (p / "task.toml").exists()} - before)
    say(f"\n      New tasks docked by the pipeline: {', '.join(made) or 'none yet'}\n")

    # 3 -------------------------------------------------------------- G6 on every task
    every = sorted(p for p in tasks_dir.iterdir() if (p / "task.toml").exists())
    g6 = {}
    if not skip_g6:
        say(f"[3/5] G6 on all {len(every)} tasks: a second model solves each one blind.")
        for t in every:
            g6[t.name] = tugboat("gates", str(t), "--only", "G6", "--run", f"{run}-g6", env=env)
            say(f"      {t.name}: {'passed' if g6[t.name] == 0 else 'waiting' if g6[t.name] == 2 else 'FAILED'}")

    # 4 -------------------------------------------------------------- the official checks
    stamp = time.strftime("%Y-%m-%d")
    out = path("runs") / f"official-check-{stamp}"
    keep = ROOT / "evidence" / f"official-check-{stamp}"
    keep.mkdir(parents=True, exist_ok=True)
    say(f"\n[4/5] The guide's official checks on all {len(every)} tasks (nop expects 0.0, oracle 1.0).")
    official_results = {}
    for t in every:
        nop, oracle = official(t, "nop", out), official(t, "oracle", out)
        ok = nop == 0.0 and oracle == 1.0
        official_results[t.name] = {"nop": nop, "oracle": oracle, "as_expected": ok}
        for agent, r in (("nop", nop), ("oracle", oracle)):
            (keep / f"{t.name}-{agent}.reward.txt").write_text(f"{r}\n", encoding="utf-8")
        say(f"      {t.name}: nop {nop}, oracle {oracle}  {'ok' if ok else 'NOT AS EXPECTED'}")

    # 5 -------------------------------------------------------------- one summary
    summary = {"model": model, "run": run, "budget_usd": budget, "made_by_pipeline": made,
               "g6": {k: {0: "passed", 2: "waiting"}.get(v, "failed") for k, v in g6.items()},
               "official": official_results}
    folder = path("runs") / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "opus-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    good = all(r["as_expected"] for r in official_results.values())
    say(f"\n[5/5] Done. {len(made)} new task(s) from the pipeline; official checks "
        f"{'all as expected' if good else 'NOT all as expected'}.")
    say(f"      Summary: runs/{run}/opus-summary.json. Costs: tugboat status --run {run}")
    return 0 if good else 1
