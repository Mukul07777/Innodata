"""The tugboat command.

    tugboat judge                                    everything: census, every task's checks, a report
    tugboat gates tasks/click-cf19179/no-color-env    check one task: G0 to G7, evidence written
    tugboat chart                                    census, code map and coverage at the base commit
    tugboat repackage <task> --check                 do the templates reproduce a task exactly?
    tugboat seeds [--refresh]                        open requests sorted into task candidates
    tugboat triage                                   the model sorts the candidates; mined ideas join them
    tugboat run --target 20                          seeds -> spec -> patch + blind tests -> checks -> dock
    tugboat replay [run]                             rebuild a run's tasks from its log, no API key
    tugboat trials <task> -k 3                       real agents attempt a task: measured difficulty
    tugboat log                                      what the latest run did, step by step
    tugboat costs                                    tokens, dollars and minutes per stage
    tugboat harbor run -p <task> -a oracle           any Harbor command, run in the runner image
    tugboat ui [--dev]                               the web app on the real run data
    tugboat serve                                    only the run data, for the web app
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import typer

from tugboat import __version__, harbor as harbor_runner
from tugboat.config import ROOT, load_env, path, settings
from tugboat.ledger import Ledger

app = typer.Typer(
    help="Tugboat turns real feature requests into proven coding tasks for AI agents.",
    no_args_is_help=True,
    add_completion=False,
)


@app.callback()
def startup() -> None:
    load_env()  # secrets such as ANTHROPIC_API_KEY come from .env at the top of the repository


def open_run(run: str | None) -> Ledger:
    """A run log to write to: the named run (resumed if it exists) or a new one."""
    return Ledger.create(path("runs"), run, prices=settings().get("prices"), settings=settings())


@app.command()
def gates(
    task: Path = typer.Argument(..., help="Task folder, such as tasks/click-cf19179/no-color-env"),
    runs: int = typer.Option(0, help="Reference runs for G2 (default: tugboat.toml)"),
    write_lists: bool = typer.Option(False, "--write-lists", help="Re-sort the tests and rewrite both lists first"),
    mutation: bool = typer.Option(True, "--mutation/--no-mutation", help="Run G4 and G5 too"),
    fairness: bool = typer.Option(True, "--fairness/--no-fairness", help="Run G6 too"),
    novelty: bool = typer.Option(True, "--novelty/--no-novelty", help="Run G7 too (needs the network)"),
    shards: int = typer.Option(4, help="Containers that run G4 and G5 side by side"),
    run: str = typer.Option(None, help="Run log to record in (default: a new run)"),
) -> None:
    """Check one task (G0 to G7), write its evidence and record every step in the run log."""
    from tugboat.gates.checks import check

    task = task.resolve()
    if not (task / "task.toml").exists():
        raise typer.BadParameter(f"{task} has no task.toml")
    runs = runs or settings()["gates"]["reference_runs"]
    evidence = path("evidence") / task.name
    with open_run(run) as ledger:
        from tugboat.agents.builder import AgentRecorder

        results = check(task, path("jobs"), evidence, runs, write=write_lists, say=typer.echo,
                        mutation=mutation, shards=shards, ledger=ledger, novelty=novelty, fairness=fairness,
                        solver=AgentRecorder(ledger, "G6 solve"))
        run_name = ledger.run
    for g in results:
        typer.echo(f"  {'ok  ' if g.passed else 'wait' if g.pending else 'FAIL'}  {g.gate}  {short(g.detail)}")
    ok = all(g.passed for g in results)
    failed = [g for g in results if not g.passed and not g.pending]
    verdict = ("all checks passed" if ok else "checks failed" if failed
               else "every check passed so far; waiting on " + ", ".join(g.gate for g in results if g.pending))
    typer.echo(f"{task.name}: {verdict}. "
               f"Evidence: {(evidence / 'gates.json').relative_to(ROOT).as_posix()}. Run log: runs/{run_name}")
    raise typer.Exit(0 if ok else 2 if not failed else 1)


@app.command()
def judge(
    task: list[str] = typer.Option(None, "--task", help="Only this task (repeat for more)"),
    mutation: bool = typer.Option(True, "--mutation/--no-mutation", help="Run G4 and G5 too"),
) -> None:
    """Check everything: click's census, then G0 to G7 on every task, a summary and judge.json."""
    import json
    import time

    from tugboat.chart import chart as make_chart
    from tugboat.gates.checks import check

    tasks = sorted(p for p in path("tasks").iterdir() if (p / "task.toml").exists() and (not task or p.name in task))
    report = {"started_at": time.strftime("%Y-%m-%d %H:%M:%S"), "census": None, "tasks": {}}
    with open_run(f"judge-{time.strftime('%Y%m%d-%H%M%S')}") as ledger:
        typer.echo(f"1. Census: {settings()['repo']['name']}'s own tests at the base commit")
        c = make_chart(path("evidence") / "chart", path("jobs"), say=typer.echo, ledger=ledger)["census"]
        report["census"] = {k: c[k] for k in ("selected", "outcomes", "failures", "every_test_passes")}
        typer.echo(f"   {c['selected']} tests: {c['outcomes']}; every test passes: {c['every_test_passes']}")
        for i, t in enumerate(tasks, 2):
            typer.echo(f"{i}. {t.name}: checks G0 to G7")
            results = check(t, path("jobs"), path("evidence") / t.name, settings()["gates"]["reference_runs"],
                            say=typer.echo, mutation=mutation, ledger=ledger)
            report["tasks"][t.name] = {g.gate.split()[0]: "ok" if g.passed else "wait" if g.pending else "FAIL"
                                       for g in results}
        report["run"] = ledger.run
    report["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    failed = not report["census"]["every_test_passes"] or any("FAIL" in r.values() for r in report["tasks"].values())
    waiting = any("wait" in r.values() for r in report["tasks"].values())
    report["verdict"] = "failed" if failed else "passed, some checks waiting for an API key" if waiting else "passed"
    out = path("evidence") / "judge.json"
    out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")

    codes = ["G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7"]
    typer.echo("\n" + f"{'task':<28}" + "".join(f"{c:<6}" for c in codes))
    for name, r in report["tasks"].items():
        typer.echo(f"{name:<28}" + "".join(f"{r.get(c, '-'):<6}" for c in codes))
    typer.echo(f"\nJudge mode {report['verdict']}. Report: {out.relative_to(ROOT).as_posix()}; "
               f"evidence per task under {path('evidence').relative_to(ROOT).as_posix()}/.")
    give_back_files()
    raise typer.Exit(1 if failed else 0)


def give_back_files() -> None:
    """In judge mode on Linux the container runs as root: hand the files it wrote to the repo's owner."""
    import os

    if not os.environ.get("TUGBOAT_IN_CONTAINER") or not hasattr(os, "geteuid") or os.geteuid() != 0:
        return
    owner = ROOT.stat()
    if owner.st_uid == 0:
        return
    for top in (path("evidence"), path("jobs"), path("runs"), ROOT / ".cache", path("tasks")):
        for root, dirs, files in os.walk(top):
            for name in [*dirs, *files, None]:
                try:
                    os.chown(os.path.join(root, name) if name else root, owner.st_uid, owner.st_gid)
                except OSError:
                    pass


@app.command()
def chart(run: str = typer.Option(None, help="Run log to record in (default: a new run)")) -> None:
    """Map the repository at the base commit: census, code map and per-test coverage."""
    from tugboat.chart import chart as make_chart

    out = path("evidence") / "chart"
    with open_run(run) as ledger:
        s = make_chart(out, path("jobs"), say=typer.echo, ledger=ledger)
    c = s["census"]
    o = c["outcomes"]
    typer.echo(f"{settings()['repo']['name']} {c['tag']} ({c['base_commit'][:7]}): {c['selected']} tests, "
               f"{o.get('passed', 0)} passed, {o.get('skipped', 0)} skipped, {o.get('xfailed', 0)} expected to fail, "
               f"{len(c['failures'])} failed; {c['deselected']} stress tests left out.")
    typer.echo(f"Code map: {s['modules']} modules, {s['functions']} functions, {s['classes']} classes, "
               f"{s['exported']} exported names, {s['extension_points']} extension points.")
    typer.echo(f"Coverage: the tests run {s['statement_share']:.0%} of statement lines; "
               f"{s['functions_never_run']} functions never run. Files: {out.relative_to(ROOT).as_posix()}/")
    raise typer.Exit(0 if c["every_test_passes"] else 1)


@app.command()
def seeds(
    refresh: bool = typer.Option(False, "--refresh", help="Fetch a new snapshot from GitHub first"),
    top: int = typer.Option(15, help="Show this many candidates, most discussed first"),
) -> None:
    """Sort the repository's open requests into candidates for new tasks (no model needed)."""
    from tugboat import seeds as miner

    repo = settings()["repo"]
    folder = ROOT / "seeds" / repo["name"]
    r = miner.run(folder, repo["url"], refresh=refresh, say=typer.echo)
    typer.echo(f"Snapshot of {r['fetched_at']}: {r['issues']} open issues ({r['pull_requests']} pull requests set "
               f"aside). {r['candidates']} candidates, {r['dropped']} dropped.")
    kept = sorted((x for x in r["rows"] if x["status"] == "candidate"), key=lambda x: -x["interest"])
    for x in kept[:top]:
        hint = f"  [{'; '.join(x['hints'])}]" if x["hints"] else ""
        typer.echo(f"  #{x['number']:<5} {(x['part_guess'] or '?'):<17} {x['title'][:62]}{hint}")
    typer.echo(f"All rows: {(folder / 'candidates.jsonl').relative_to(ROOT).as_posix()}. "
               "The model's triage (bug or feature, kind of change, testable) needs the API key.")


@app.command()
def repackage(
    task: Path = typer.Argument(..., help="Task folder to rebuild from its own spec, patch and tests"),
    check: bool = typer.Option(False, "--check", help="Only report whether the templates reproduce it exactly"),
) -> None:
    """Rebuild a task folder from the templates (for example after a template changes)."""
    import tempfile

    from tugboat.dock import TaskSpec, package

    task = task.resolve()
    spec = TaskSpec.from_task(task)
    cache = ROOT / ".cache" / "upstream" / settings()["repo"]["name"]
    if not check:
        package(spec, task.parent, cache=cache if cache.exists() else None, keep_lists=True)
        typer.echo(f"Rebuilt {task.relative_to(ROOT).as_posix()} from the templates; run tugboat gates on it next.")
        return
    with tempfile.TemporaryDirectory() as tmp:
        out = package(spec, Path(tmp), cache=cache if cache.exists() else None, keep_lists=True)
        skip = {"tests/fail_to_pass.json", "tests/pass_to_pass.json"}  # G3 writes these, not the templates
        skip |= set() if cache.exists() else {"tests/regression"}
        differ = [p.relative_to(task).as_posix() for p in sorted(task.rglob("*")) if p.is_file()
                  and not any(p.relative_to(task).as_posix().startswith(s) for s in skip)
                  and (not (out / p.relative_to(task)).exists() or (out / p.relative_to(task)).read_bytes() != p.read_bytes())]
    if differ:
        typer.echo("The templates do not reproduce: " + ", ".join(differ))
        raise typer.Exit(1)
    typer.echo(f"The templates reproduce {task.name} exactly.")


@app.command()
def triage(
    run: str = typer.Option(None, help="Run log to record in (default: a new run)"),
    mine: int = typer.Option(12, help="Ideas the capability miner adds (0 for none)"),
) -> None:
    """Let the model sort the candidate issues (feature or not, part, kind, testable) and mine ideas."""
    from tugboat.model import NeedsKey
    from tugboat.pipeline import triage_seeds

    try:
        r = triage_seeds(run, mine_ideas=mine, say=typer.echo)
    except NeedsKey as e:
        typer.echo(f"Waiting: {e}")
        raise typer.Exit(2)
    typer.echo(f"{r['kept']} of {r['rows']} seeds kept, ${r['spent_usd']:.2f}. "
               f"File: seeds/{settings()['repo']['name']}/triaged.jsonl")


@app.command()
def run(
    target: int = typer.Option(0, help="New tasks to dock (default: the low end of tugboat.toml's target)"),
    name: str = typer.Option(None, "--run", help="Run name; an existing run resumes where it stopped"),
    parallel: int = typer.Option(2, help="Seeds worked on side by side"),
    shards: int = typer.Option(4, help="Containers per task for G4 and G5"),
) -> None:
    """Make tasks end to end: spec, blind patch and tests, checks with repairs, dock. Resumable."""
    from tugboat.model import NeedsKey
    from tugboat.pipeline import run as run_pipeline

    target = target or settings()["targets"]["ready_tasks"][0]
    try:
        body = run_pipeline(target, name, parallel=parallel, shards=shards, say=typer.echo)
    except NeedsKey as e:
        typer.echo(f"Waiting: {e}")
        raise typer.Exit(2)
    c = body["counts"]
    typer.echo(f"Run {body['run']}: {c['docked']} docked, {c['rejected']} rejected, {c['waiting']} waiting, "
               f"{c['error']} errors; ${body['spent_usd']:.2f} spent. Report: runs/{body['run']}/pipeline.json")
    raise typer.Exit(0 if c["docked"] else 2 if c["waiting"] else 1)


@app.command()
def replay(
    run_name: str = typer.Argument(None, metavar="RUN", help="Run to replay (default: the latest run)"),
    parallel: int = typer.Option(2, help="Seeds rebuilt side by side"),
    shards: int = typer.Option(4, help="Containers per task for G4 and G5"),
) -> None:
    """Rebuild every task of a recorded run with no API key, re-run every check, and compare."""
    from tugboat.pipeline import replay as replay_run

    body = replay_run(run_name, parallel=parallel, shards=shards, say=typer.echo)
    c = body["counts"]
    typer.echo(f"Replay {body['run']}: {c['rebuilt']} rebuilt and re-checked, {body['identical']} identical to "
               f"what was docked, {c['error']} diverged; $0.00 spent.")
    raise typer.Exit(0 if not c["error"] else 1)


@app.command()
def trials(
    task: list[Path] = typer.Argument(None, help="Task folders (default: every docked task)"),
    attempts: int = typer.Option(3, "-k", "--attempts", help="Attempts per configuration"),
    config: list[str] = typer.Option(None, "--config", help="claude-code/opus, claude-code/sonnet, terminus-2/sonnet"),
    run: str = typer.Option(None, help="Run log to record in (default: a new run)"),
) -> None:
    """Sea trials: real agents attempt tasks; writes trials.json with the measured difficulty."""
    from tugboat import trials as sea
    from tugboat.model import NeedsKey

    configs = config or list(sea.CONFIGS)
    bad = [c for c in configs if c not in sea.CONFIGS]
    if bad:
        raise typer.BadParameter(f"unknown configuration {bad}; choose from {list(sea.CONFIGS)}")
    tasks = [t.resolve() for t in task] if task else sorted(
        p for p in path("tasks").iterdir() if (p / "task.toml").exists())
    with open_run(run) as ledger:
        for t in tasks:
            typer.echo(f"{t.name}:")
            try:
                body = sea.run(t, ledger, configs, attempts, say=typer.echo)
            except NeedsKey as e:
                typer.echo(f"Waiting: {e}")
                raise typer.Exit(2)
            typer.echo(f"  difficulty {body['difficulty']} (mean reward {body['mean_reward']})")


@app.command()
def log(
    run: str = typer.Argument(None, help="Run name (default: the latest run)"),
    task: str = typer.Option(None, help="Only this task"),
    last: int = typer.Option(0, help="Only the last N events"),
) -> None:
    """Show what a run did, step by step."""
    folder = Ledger.find(path("runs"), run)
    with Ledger(folder, folder.name) as led:
        for e in led.events(task=task, last=last or None):
            typer.echo(f"{e['at'][11:]}  {e['kind']:<6} {e['message']}")


@app.command()
def costs(run: str = typer.Argument(None, help="Run name (default: the latest run)")) -> None:
    """Show model calls, tokens and dollars per stage, and minutes per check."""
    folder = Ledger.find(path("runs"), run)
    with Ledger(folder, folder.name) as led:
        rows = led.costs()
        if rows:
            typer.echo(f"{'stage':<28}{'model':<22}{'calls':>6}{'tokens in':>12}{'out':>10}{'dollars':>10}")
            for r in rows:
                tokens_in = (r["input_tokens"] or 0) + (r["cache_read_tokens"] or 0) + (r["cache_write_tokens"] or 0)
                typer.echo(f"{r['stage']:<28}{r['model']:<22}{r['calls']:>6}{tokens_in:>12,}"
                           f"{r['output_tokens'] or 0:>10,}{r['cost_usd'] or 0:>10.2f}")
            typer.echo(f"{'total':<56}{sum(r['cost_usd'] or 0 for r in rows):>32.2f}")
        else:
            typer.echo("No model calls in this run.")
        steps = led.step_times()
        if steps:
            typer.echo("\nMinutes per step:")
            for s in steps:
                typer.echo(f"  {s['task']:<24}{s['stage']:<18}{s['status']:<8}{(s['seconds'] or 0) / 60:>6.1f}")


def short(detail: dict) -> str:
    keep = ("reward", "rewards", "findings", "fail_to_pass", "pass_to_pass", "identical_per_test_results",
            "caught", "survivors", "requirements", "untested", "untraced_tests", "leaked_lines", "solve",
            "pending", "new_names", "found_upstream", "error")
    return ", ".join(f"{k}={detail[k]}" for k in keep if k in detail)


@app.command(context_settings={"allow_extra_args": True, "ignore_unknown_options": True})
def harbor(ctx: typer.Context) -> None:
    """Run any Harbor command in the runner image, for example: tugboat harbor lint <task>."""
    harbor_runner.ensure_image()
    raise typer.Exit(subprocess.run(harbor_runner.command(ctx.args)).returncode)


def app_running(port: int) -> bool:
    import socket

    for host in ("localhost", "127.0.0.1"):
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            continue
    return False


@app.command()
def serve(port: int = typer.Option(8765, help="Port on 127.0.0.1")) -> None:
    """Serve the run data (and the built web app) on this machine only."""
    from tugboat.serve import serve as run_server

    run_server(port, say=typer.echo)


@app.command()
def ui(
    dev: bool = typer.Option(False, "--dev", help="Vite's dev server with live reload, plus the run data"),
    port: int = typer.Option(8765, help="Port for the run data (and the app, without --dev)"),
) -> None:
    """Start the web app on Tugboat's real run data; it falls back to sample data when there is none."""
    npm = shutil.which("npm")
    if not npm:
        typer.echo("The web app needs Node.js 20 or later: https://nodejs.org")
        raise typer.Exit(1)
    web = ROOT / "tugboat-ui"
    if not (web / "node_modules").exists():
        subprocess.run([npm, "install"], cwd=web, check=True)
    from tugboat.serve import serve as run_server, serve_in_background

    if dev:
        if app_running(5173):  # the app is already open (another run.bat, say): only serve its run data
            typer.echo("The web app is already running at http://localhost:5173; serving its run data.")
            run_server(port, say=typer.echo)
            return
        serve_in_background(port)
        raise typer.Exit(subprocess.run([npm, "run", "dev"], cwd=web).returncode)
    subprocess.run([npm, "run", "build"], cwd=web, check=True, capture_output=True)
    typer.echo(f"Open http://127.0.0.1:{port}/ in a browser.")
    run_server(port, say=typer.echo)


@app.command()
def version() -> None:
    """Show the versions Tugboat runs with."""
    typer.echo(f"tugboat {__version__}, harbor {settings()['harbor']['version']} (runner image), "
               f"python {sys.version.split()[0]}")


if __name__ == "__main__":
    app()
