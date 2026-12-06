"""The tugboat command.

    tugboat judge                                    everything: census, every task's checks, a report
    tugboat gates tasks/click-cf19179/no-color-env    check one task: G0 to G7, evidence written
    tugboat chart                                    census, code map and coverage at the base commit
    tugboat repackage <task> --check                 do the templates reproduce a task exactly?
    tugboat seeds [--refresh]                        open requests sorted into task candidates
    tugboat triage                                   the model sorts the candidates; mined ideas join them
    tugboat run --target 20                          seeds -> spec -> patch + blind tests -> checks -> dock
    tugboat replay [run]                             rebuild a run's tasks from its log, no API key
    tugboat review [id]                              decide what a run is waiting on you for
    tugboat status                                   what the latest run did, in plain words, and what to do next
    tugboat doctor                                   is this machine ready? Docker, key, today's model budget
    tugboat trials <task> -k 3                       real agents attempt a task: measured difficulty
    tugboat log                                      what the latest run did, step by step
    tugboat costs                                    tokens, dollars and minutes per stage
    tugboat harbor run -p <task> -a oracle           any Harbor command, run in the runner image
    tugboat ui [--dev]                               the web app on the real run data
    tugboat serve                                    only the run data, for the web app
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import typer

from tugboat import __version__, explain, harbor as harbor_runner, review as reviews
from tugboat.config import ROOT, load_env, path, settings
from tugboat.ledger import Ledger

for _stream in (sys.stdout, sys.stderr):  # a model's text (dashes, quotes) must print on Windows' cp1252 too
    if hasattr(_stream, "reconfigure") and (_stream.encoding or "").lower() not in ("utf-8", "utf8"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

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
    return Ledger.create(path("runs"), run, prices=settings()["prices"], settings=settings())


@app.command()
def gates(
    task: Path = typer.Argument(..., help="Task folder, such as tasks/click-cf19179/no-color-env"),
    runs: int = typer.Option(0, help="Reference runs for G2 (default: tugboat.toml)"),
    write_lists: bool = typer.Option(False, "--write-lists", help="Re-sort the tests and rewrite both lists first"),
    mutation: bool = typer.Option(True, "--mutation/--no-mutation", help="Run G4 and G5 too"),
    fairness: bool = typer.Option(True, "--fairness/--no-fairness", help="Run G6 too"),
    novelty: bool = typer.Option(True, "--novelty/--no-novelty", help="Run G7 too (needs the network)"),
    shards: int = typer.Option(0, help="Containers that run G4 and G5 side by side (default: tugboat.toml)"),
    run: str = typer.Option(None, help="Run log to record in (default: a new run)"),
    only: list[str] = typer.Option(None, "--only", help="Run just this check, such as G6 (repeat for more), and "
                                   "keep the task's other verdicts in gates.json"),
) -> None:
    """Check one task (G0 to G7), write its evidence and record every step in the run log."""
    from tugboat.gates.checks import check

    only = checks_named(only)
    shards = shards or int(settings()["gates"]["shards"])
    task = task.resolve()
    if not (task / "task.toml").exists():
        raise typer.BadParameter(f"{task} has no task.toml")
    runs = runs or settings()["gates"]["reference_runs"]
    evidence = path("evidence") / task.name
    with open_run(run) as ledger:
        from tugboat.agents.agentless import solver_for

        results = check(task, path("jobs"), evidence, runs, write=write_lists, say=typer.echo,
                        mutation=mutation, shards=shards, ledger=ledger, novelty=novelty, fairness=fairness,
                        solver=solver_for(ledger), only=only)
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


def checks_named(only: list[str] | None) -> set[str] | None:
    """--only values (G6, or g4,g5) as a set of check codes; None for every check."""
    if not only:
        return None
    codes = {c.strip().upper() for value in only for c in value.split(",") if c.strip()}
    bad = sorted(c for c in codes if c not in {f"G{i}" for i in range(8)})
    if bad:
        raise typer.BadParameter(f"unknown check {bad}; choose from G0 to G7")
    return codes


@app.command()
def judge(
    task: list[str] = typer.Option(None, "--task", help="Only this task (repeat for more)"),
    mutation: bool = typer.Option(True, "--mutation/--no-mutation", help="Run G4 and G5 too"),
    only: list[str] = typer.Option(None, "--only", help="Run just this check on every task, such as G6 (repeat "
                                   "for more), keeping the other verdicts; skips the census"),
) -> None:
    """Check everything: the repository's census, then G0 to G7 on every task, a summary and judge.json."""
    import json
    import time

    from tugboat.agents.agentless import solver_for
    from tugboat.chart import chart as make_chart
    from tugboat.gates.checks import check

    only = checks_named(only)

    tasks = sorted(p for p in path("tasks").iterdir() if (p / "task.toml").exists() and (not task or p.name in task))
    out = path("evidence") / "judge.json"
    earlier = json.loads(out.read_text(encoding="utf-8")) if only and out.exists() else {}
    report = {"started_at": time.strftime("%Y-%m-%d %H:%M:%S"), "census": earlier.get("census"), "tasks": {}}
    with open_run(f"judge-{time.strftime('%Y%m%d-%H%M%S')}") as ledger:
        if only:
            typer.echo(f"1. Census: kept from the judge run of {earlier.get('started_at', 'never')}")
        else:
            typer.echo(f"1. Census: {settings()['repo']['name']}'s own tests at the base commit")
            c = make_chart(path("evidence") / "chart", path("jobs"), say=typer.echo, ledger=ledger)["census"]
            report["census"] = {k: c[k] for k in ("selected", "outcomes", "failures", "every_test_passes")}
            typer.echo(f"   {c['selected']} tests: {c['outcomes']}; every test passes: {c['every_test_passes']}")
        for i, t in enumerate(tasks, 2):
            typer.echo(f"{i}. {t.name}: checks " + (", ".join(sorted(only)) if only else "G0 to G7"))
            results = check(t, path("jobs"), path("evidence") / t.name, settings()["gates"]["reference_runs"],
                            say=typer.echo, mutation=mutation, ledger=ledger, only=only,
                            solver=solver_for(ledger))
            report["tasks"][t.name] = {g.gate.split()[0]: "ok" if g.passed else "wait" if g.pending else "FAIL"
                                       for g in results}
        report["run"] = ledger.run
        if only:
            report["rerun"] = {"checks": sorted(only), "earlier_run": earlier.get("run"),
                               "earlier_started_at": earlier.get("started_at")}
    report["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    census_ok = bool(report["census"] and report["census"]["every_test_passes"])
    failed = not census_ok or any("FAIL" in r.values() for r in report["tasks"].values())
    waiting = any("wait" in r.values() for r in report["tasks"].values())
    report["verdict"] = "failed" if failed else "passed, some checks waiting for an API key" if waiting else "passed"
    out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    from tugboat import report as validation

    validation.write(path("tasks"), path("evidence"), path("runs"), settings()["repo"])

    codes = ["G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7"]
    typer.echo("\n" + f"{'task':<28}" + "".join(f"{c:<6}" for c in codes))
    for name, r in report["tasks"].items():
        typer.echo(f"{name:<28}" + "".join(f"{r.get(c, '-'):<6}" for c in codes))
    ev = path("evidence").relative_to(ROOT).as_posix()
    typer.echo(f"\nJudge mode {report['verdict']}. Report: {out.relative_to(ROOT).as_posix()} and {ev}/REPORT.md; "
               f"evidence per task under {ev}/.")
    give_back_files()
    raise typer.Exit(1 if failed else 0)


@app.command()
def mutant(
    task: Path = typer.Argument(..., help="Task folder"),
    mutant_id: str = typer.Argument(..., help="A mutant (m01, ...) or sabotage (s01, ...) from the task's evidence"),
) -> None:
    """Replay one recorded mutant or sabotage live: show its change, score it like an agent, name what fails."""
    import time

    from tugboat.gates.checks import recorded_change, try_change

    task = task.resolve()
    m = recorded_change(path("evidence") / task.name, mutant_id)
    if m is None:
        typer.echo(f"No mutant or sabotage {mutant_id} in {task.name}'s evidence: run `tugboat gates` on it first.")
        raise typer.Exit(2)
    if not m.get("change", "").startswith("--- "):
        typer.echo(f"{mutant_id} is a model-written wrong version ({m.get('mistake', '')}); only diffs replay here.")
        raise typer.Exit(2)
    rule = "must lose reward (below 1.0)" if m["gate"] == "G4" else "must score 0.0"
    typer.echo(f"{mutant_id}: {m['operator']} at {m['file']} line {m['line']}; a {m['gate']} "
               f"{'mutant' if m['gate'] == 'G4' else 'sabotage'}, so it {rule}.\n")
    typer.echo(m["change"])
    typer.echo("Scoring the reference plus this change like an agent's diff, networking off ...")
    started = time.time()
    r = try_change(task, m["change"], path("jobs") / f"{task.name}-try-{mutant_id}")
    caught = r["reward"] < 1.0 if m["gate"] == "G4" else r["reward"] == 0.0
    typer.echo(f"\nreward {r['reward']}: {'caught' if caught else 'NOT caught'} ({time.time() - started:.0f} s)")
    if r.get("timed_out"):
        typer.echo(f"  the tests never finished: stopped after {r['timed_out']:.0f} s, as a verifier timeout would")
    for kind in ("pass_to_pass", "fail_to_pass"):
        failing = r[f"failing_{kind}"]
        if failing:
            typer.echo(f"  {kind} tests that fail: {len(failing)} of {r['totals'][kind]}")
            for t in failing[:8]:
                typer.echo(f"    {t}")
            if len(failing) > 8:
                typer.echo(f"    ... and {len(failing) - 8} more")
    raise typer.Exit(0 if caught else 1)


@app.command("groq")
def groq_limits() -> None:
    """Your Groq account's limits for the configured models (one tiny request each), against tugboat.toml."""
    import os

    from tugboat import groq
    from tugboat.model import provider

    if not os.environ.get("GROQ_API_KEY"):
        typer.echo("Waiting: put GROQ_API_KEY=... in .env first (in the file, never in a chat).")
        raise typer.Exit(2)
    cfg = settings()["groq"]
    setting = int(cfg["tokens_per_minute"])
    smallest = None
    for role in ("generator", "solver"):
        r = groq.probe(cfg[role])
        typer.echo(f"{role}: {cfg[role]}")
        if r.get("error"):
            typer.echo(f"  answer: {r['error']}")
        tpm = r.get("x-ratelimit-limit-tokens")
        typer.echo(f"  tokens per minute: {tpm or 'not reported'} (left this minute: "
                   f"{r.get('x-ratelimit-remaining-tokens', '?')})")
        typer.echo(f"  requests per day:  {r.get('x-ratelimit-limit-requests', 'not reported')} (left today: "
                   f"{r.get('x-ratelimit-remaining-requests', '?')})")
        if tpm and tpm.isdigit() and role == "generator":
            smallest = int(tpm)
    typer.echo("\nTugboat's own daily budget (counted from the run logs, last 24 hours):")
    for m in sorted({cfg["generator"], cfg["solver"], cfg["triage"]}):
        used = sum(n for _, n in groq.spent_today(m))
        typer.echo(f"  {m}: {used:,} of {groq.allowance(m):,} tokens ([groq] daily_share = {cfg['daily_share']})")
    typer.echo(f"\nModel calls go to: {explain.PROVIDERS.get(provider(), 'Claude')} "
               f"([models] provider = \"{settings()['models'].get('provider', 'auto')}\").")
    if smallest and smallest != setting:
        typer.echo(f"tugboat.toml has [groq] tokens_per_minute = {setting}; your plan gives the generator "
                   f"{smallest}. Set it to {smallest} so every request fits.")
    elif smallest:
        typer.echo(f"[groq] tokens_per_minute = {setting} matches your plan.")


@app.command()
def report() -> None:
    """Write the validation report (REPORT.md) and the manual-fix log (MANUAL_FIXES.md) from the evidence."""
    from tugboat import report as validation

    for p in validation.write(path("tasks"), path("evidence"), path("runs"), settings()["repo"]):
        typer.echo(f"wrote {p.relative_to(ROOT).as_posix()}")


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
    mine: int = typer.Option(None, help="Ideas the capability miner adds (0 for none; default: tugboat.toml)"),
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
    parallel: int = typer.Option(0, help="Seeds worked on side by side (default: tugboat.toml)"),
    shards: int = typer.Option(0, help="Containers per task for G4 and G5 (default: tugboat.toml)"),
    seeds: int = typer.Option(0, help="Seeds to start from, most-wanted first across parts (default: the target "
                              "times tugboat.toml [pipeline] oversample)"),
    auto: bool = typer.Option(False, "--auto", help="Do not stop for your review: decide every stop alone "
                              "(default: tugboat.toml [review])"),
    use: str = typer.Option(None, "--provider", help="Where model calls go for this run: anthropic, groq, or "
                            "local (a model on this machine through Ollama). A resumed run keeps its own unless "
                            "you say so here"),
) -> None:
    """Make tasks end to end: spec, blind patch and tests, checks with repairs, dock. Resumable.

    With review stops on (tugboat.toml [review]) the run waits for your decisions: see `tugboat review`."""
    from tugboat.model import NeedsKey
    from tugboat.pipeline import run as run_pipeline

    parallel = parallel or int(settings()["pipeline"]["parallel"])
    shards = shards or int(settings()["gates"]["shards"])

    try:
        if use and use not in ("anthropic", "groq", "local"):
            raise typer.BadParameter("--provider is anthropic, groq or local")
        body = run_pipeline(target, name, parallel=parallel, shards=shards, say=typer.echo, seed_count=seeds,
                            auto=auto, use=use)
    except NeedsKey as e:
        typer.echo(f"Waiting: {e}")
        raise typer.Exit(2)
    c = body["counts"]
    typer.echo(f"Run {body['run']}: {c['docked']} docked, {c['rejected']} rejected, {c['waiting']} waiting, "
               f"{c['review']} waiting for you, {c['error']} errors; ${body['spent_usd']:.2f} spent. "
               f"Report: runs/{body['run']}/pipeline.json")
    if c["review"]:
        typer.echo(f"\n{c['review']} decision{'s' if c['review'] != 1 else ''} need{'' if c['review'] != 1 else 's'} "
                   f"you: {explain.COMMAND} review\nThen run `{explain.COMMAND} run --run {body['run']}` to continue.")
    raise typer.Exit(0 if c["docked"] else 2 if c["waiting"] or c["review"] else 1)


@app.command()
def replay(
    run_name: str = typer.Argument(None, metavar="RUN", help="Run to replay (default: the latest run)"),
    parallel: int = typer.Option(0, help="Seeds rebuilt side by side (default: tugboat.toml)"),
    shards: int = typer.Option(0, help="Containers per task for G4 and G5 (default: tugboat.toml)"),
) -> None:
    """Rebuild every task of a recorded run with no API key, re-run every check, and compare."""
    from tugboat.pipeline import replay as replay_run

    parallel = parallel or int(settings()["pipeline"]["parallel"])
    shards = shards or int(settings()["gates"]["shards"])

    body = replay_run(run_name, parallel=parallel, shards=shards, say=typer.echo)
    c = body["counts"]
    typer.echo(f"Replay {body['run']}: {c['rebuilt']} rebuilt and re-checked, {body['identical']} identical to "
               f"what was docked, {c['error']} diverged; $0.00 spent.")
    raise typer.Exit(0 if not c["error"] else 1)


def run_folder(run: str | None) -> Path:
    """The folder of the named run, or of the latest run that made tasks or waits for review."""
    folder = path("runs") / run if run else reviews.default_run(path("runs"))
    if not folder or not (folder / "ledger.sqlite").exists():
        typer.echo(f"There is no run {run!r} yet." if run else f"No run yet. Start one with: {explain.COMMAND} run")
        raise typer.Exit(2)
    return folder


def decide_and_tell(folder: Path, item_id: str, action: str, reason: str = "", edits=None, keep=None) -> None:
    try:
        item = reviews.decide(item_id, folder, action, reason, edits, keep)
    except reviews.ReviewError as e:
        typer.echo(str(e))
        raise typer.Exit(2)
    typer.echo(f"Recorded: {item_id} {action}" + (f" ({reason})" if reason else "") + ".")


def ask_person(folder: Path, item: dict) -> bool:
    """Show an item and ask for a decision at the keyboard. False when the person skips it."""
    typer.echo("\n" + "=" * 78 + "\n" + reviews.describe(item, colour=sys.stdout.isatty()) + "\n")
    labels = {"approve": "[a]pprove", "reject": "[r]eject", "edit": "[e]dit the requirements", "redo": "[d]o again",
              "skip": "[s]kip"}
    names = [*item["choices"], "skip"]
    letters = {labels[n][1]: n for n in names}  # the letter inside the brackets
    options = [labels[n] for n in names]
    while True:
        said = typer.prompt(", ".join(options)).strip().lower()
        # one letter, or a whole word ("approve", "skip"): "redo" must never read as [r]eject
        action = letters.get(said) or next((n for n in names if said in (n, labels[n].replace("[", "")
                                                                          .replace("]", "").split()[0])), None)
        if action:
            break
        if " " in said:
            typer.echo("That looks like a command. Here, type one letter: s skips, and you can run it afterwards.")
        else:
            typer.echo("Type one of the letters in brackets.")
    if action == "skip":
        return False
    now = reviews.read(folder, item["id"]) or {}
    if now.get("decision"):  # decided elsewhere while this screen was open (another terminal, the web app)
        d = now["decision"]
        typer.echo(f"Already decided while this screen was open: {d['action']}"
                   + (f" ({d['reason']})" if d.get("reason") else "") + ". Nothing more to do here.")
        return False
    reason, edits, keep = "", None, None
    if action in ("reject", "redo"):
        reason = typer.prompt("Why? (a few words; for 'do again', say what to do differently)")
    if action == "edit":
        current = "\n".join(r["text"] for r in item["content"]["requirements"])
        text = typer.edit("# One requirement per line. Lines starting with # are ignored; delete a line to drop "
                          "the requirement.\n" + current + "\n")
        lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip() and not ln.startswith("#")]
        if not lines:
            typer.echo("Nothing changed: left for later.")
            return False
        edits = {"requirements": lines}
    if action == "approve" and item["stop"] == "seeds":
        said = typer.prompt("Issue numbers to keep, separated by commas (Enter for all)", default="").strip()
        keep = [int(x) for x in said.replace(" ", "").split(",") if x] if said else None
    decide_and_tell(folder, item["id"], action, reason, edits, keep)
    return True


@app.command()
def review(
    item_id: str = typer.Argument(None, metavar="ID", help="One item, such as seed-473.spec (default: every one "
                                  "waiting)"),
    run_name: str = typer.Option(None, "--run", help="Run name (default: the latest run)"),
    all_runs: bool = typer.Option(False, "--all", help="Every run, not only the latest"),
    approve: bool = typer.Option(False, "--approve", help="Approve this item"),
    reject: str = typer.Option(None, "--reject", help="Reject this item, and say why"),
    redo: str = typer.Option(None, "--redo", help="Build the patch again, with this advice"),
    keep: str = typer.Option(None, "--keep", help="With --approve on the seeds list: only these issue numbers, "
                             "such as 473,742"),
    edit_file: Path = typer.Option(None, "--edit-file", help="Edit a task statement: a JSON file with title, "
                                   "summary, requirements (a list of texts) and out_of_scope"),
    go: bool = typer.Option(False, "--continue", help="Then continue the run right away"),
) -> None:
    """Look at what a run is waiting on you for, and decide: approve, reject, edit, or build again."""
    import json

    runs = path("runs")
    flags = [bool(approve), reject is not None, redo is not None, edit_file is not None]
    if sum(flags) > 1:
        raise typer.BadParameter("Choose one of --approve, --reject, --redo, --edit-file.")
    if any(flags) and not item_id:
        raise typer.BadParameter("Say which item: tugboat review ID --approve (IDs are listed by `tugboat review`).")
    touched: set[Path] = set()
    if item_id:
        try:
            folder, item = reviews.find(runs, item_id, run_name)
        except reviews.ReviewError as e:
            typer.echo(str(e))
            raise typer.Exit(2)
        if any(flags):
            action = ("approve" if approve else "reject" if reject is not None else "redo" if redo is not None
                      else "edit")
            edits = None
            if edit_file:
                try:
                    edits = json.loads(edit_file.read_text(encoding="utf-8"))
                except (OSError, ValueError) as e:
                    typer.echo(f"Cannot read {edit_file}: {e}")
                    raise typer.Exit(2)
            numbers = [int(x) for x in keep.replace(" ", "").split(",") if x] if keep else None
            decide_and_tell(folder, item_id, action, reject if reject is not None else redo or "", edits, numbers)
            touched.add(folder)
        elif sys.stdin.isatty() and not item.get("decision"):
            if ask_person(folder, item):
                touched.add(folder)
        else:
            typer.echo(reviews.describe(item, colour=sys.stdout.isatty()))
            if not item.get("decision"):
                typer.echo(f"\nDecide with: {explain.COMMAND} review {item_id} --approve  (or --reject \"why\")")
    else:
        folders = reviews.run_folders(runs) if all_runs else [run_folder(run_name)]
        waiting = sorted(((i, f) for f in folders for i in reviews.pending(f)), key=lambda x: (x[0]["created"], x[0]["id"]))
        if not waiting:
            typer.echo("Nothing is waiting for your decision." + ("" if all_runs else " (--all looks in every run.)"))
            raise typer.Exit(0)
        typer.echo(f"{len(waiting)} item{'s' if len(waiting) != 1 else ''} waiting for your decision, oldest first.")
        interactive = sys.stdin.isatty()
        for item, folder in waiting:
            if interactive:
                try:
                    if ask_person(folder, item):
                        touched.add(folder)
                except typer.Abort:  # no keyboard after all (input ended, or Ctrl+C): say how to decide later
                    typer.echo(f"\nNo decision taken. Decide later with: {explain.COMMAND} review {item['id']} "
                               "--approve  (or --reject \"why\")")
                    break
            else:
                typer.echo("\n" + "=" * 78 + "\n" + reviews.describe(item))
                typer.echo(f"\nDecide with: {explain.COMMAND} review {item['id']} --approve  (or --reject \"why\")")
    for folder in sorted(touched):
        typer.echo(f"\nRun `{explain.COMMAND} run --run {folder.name}` to continue.")
    if go and touched:
        if len(touched) > 1:
            typer.echo("Decisions in more than one run: continue each with the command above.")
            return
        run(target=0, name=next(iter(touched)).name, parallel=0, shards=0, seeds=0, auto=False)


@app.command()
def retry(task: str = typer.Argument(..., help="The task's name, such as exception-color-support"),
          stage: str = typer.Argument("build", help="The step to run again: build, tests, gates, ..."),
          why: str = typer.Option(..., "--why", help="Why, in a few words: it goes into the run log"),
          run_name: str = typer.Option(None, "--run", help="Run name (default: the latest run)")) -> None:
    """Run one finished step of a task again on the next resume, for example a build that failed for
    a reason since fixed. The old result stays in the run log."""
    from tugboat.ledger import Ledger

    folder = run_folder(run_name)
    with Ledger(folder, folder.name) as led:
        if not led.retry(task, stage, why):
            steps = [r[0] for r in led.db.execute("SELECT stage FROM steps WHERE run = ? AND task = ? AND status = 'done'",
                                                  (folder.name, task))]
            typer.echo(f"{task} has no finished step '{stage}' in {folder.name}."
                       + (f" Its finished steps: {', '.join(steps)}." if steps else " Check the task's name (tugboat status)."))
            raise typer.Exit(2)
    typer.echo(f"{task}: {stage} will run again. Run `{explain.COMMAND} run --run {folder.name}` to continue.")


@app.command()
def status(run: str = typer.Option(None, help="Run name (default: the latest run)")) -> None:
    """What a run did, in plain words: each seed, what waits for you, what waits for the model, what is next."""
    for line in reviews.status_lines(run_folder(run)):
        typer.echo(line)


@app.command()
def trials(
    task: list[Path] = typer.Argument(None, help="Task folders (default: every docked task)"),
    attempts: int = typer.Option(0, "-k", "--attempts", help="Attempts per configuration (default: tugboat.toml)"),
    config: list[str] = typer.Option(None, "--config", help="A configuration such as claude-code/opus or "
                                     "terminus-2/gpt-oss-120b (default: every one the provider can run)"),
    run: str = typer.Option(None, help="Run log to record in (default: a new run)"),
) -> None:
    """Sea trials: real agents attempt tasks; writes trials.json with the measured difficulty."""
    from tugboat import trials as sea
    from tugboat.model import NeedsKey

    configs = config or sea.default_configs()
    attempts = attempts or int(settings()["trials"]["attempts"])
    bad = [c for c in configs if c not in sea.configs()]
    if bad:
        raise typer.BadParameter(f"unknown configuration {bad}; choose from {list(sea.configs())}")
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


@app.command("export")
def export_run(out: Path = typer.Option(None, "--out", help="Where to write it (default: tugboat-ui/public/run.json, "
                                        "which the web app reads when no data server answers)")) -> None:
    """Write the web app's run data (run.json) from the task folders, evidence files and run logs."""
    import json

    from tugboat.serve import run_data

    target = (out or ROOT / "tugboat-ui" / "public" / "run.json").resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = run_data()
    target.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    shown = target.relative_to(ROOT).as_posix() if target.is_relative_to(ROOT) else str(target)
    typer.echo(f"wrote {shown}: {len(data['tasks'])} tasks, {len(data['feed'])} log lines")


@app.command()
def serve(port: int = typer.Option(0, help="Port on 127.0.0.1 (default: tugboat.toml [ui] port)")) -> None:
    """Serve the run data (and the built web app) on this machine only."""
    from tugboat.serve import serve as run_server

    port = port or int(settings()["ui"]["port"])

    run_server(port, say=typer.echo)


@app.command()
def ui(
    dev: bool = typer.Option(False, "--dev", help="Vite's dev server with live reload, plus the run data"),
    port: int = typer.Option(0, help="Port for the run data (and the app, without --dev; default: tugboat.toml)"),
) -> None:
    """Start the web app on Tugboat's real run data (the last export when the data server is off)."""
    port = port or int(settings()["ui"]["port"])
    dev_port = int(settings()["ui"]["dev_port"])
    npm = shutil.which("npm")
    if not npm:
        typer.echo("The web app needs Node.js 20 or later: https://nodejs.org")
        raise typer.Exit(1)
    web = ROOT / "tugboat-ui"
    if not (web / "node_modules").exists():
        subprocess.run([npm, "install"], cwd=web, check=True)
    from tugboat.serve import serve as run_server, serve_in_background

    if dev:
        if app_running(dev_port):  # the app is already open (another run.bat, say): only serve its run data
            typer.echo(f"The web app is already running at http://localhost:{dev_port}; serving its run data.")
            run_server(port, say=typer.echo)
            return
        serve_in_background(port)
        raise typer.Exit(subprocess.run([npm, "run", "dev"], cwd=web).returncode)
    export_run(None)  # the built app also carries the latest data, for when no server answers
    subprocess.run([npm, "run", "build"], cwd=web, check=True, capture_output=True)
    typer.echo(f"Open http://127.0.0.1:{port}/ in a browser.")
    run_server(port, say=typer.echo)


@app.command()
def dataset(out: Path = typer.Option(None, "--out", help="Where to write (default: dataset/<tasks folder>.jsonl)"),
            check: bool = typer.Option(True, help="Apply each row's patches to the base commit first")) -> None:
    """The finished tasks as a SWE-bench-style dataset (JSON Lines), for tools built for SWE-bench."""
    from tugboat import dataset as ds
    from tugboat.pipeline import upstream_cache

    tasks = path("tasks")
    out = out or ROOT / "dataset" / f"{tasks.name}.jsonl"
    rows, skipped = ds.build(tasks, upstream_cache() if check else None, settings()["repo"]["base_commit"])
    ds.write(rows, out)
    typer.echo(f"wrote {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}: {len(rows)} task"
               f"{'s' if len(rows) != 1 else ''}" + (", each patch checked against the base commit" if check else ""))
    for why in skipped:
        typer.echo(f"  left out: {why}")
    for r in rows:
        typer.echo(f"  {r['instance_id']}: {len(json.loads(r['FAIL_TO_PASS']))} fail-to-pass, "
                   f"{len(json.loads(r['PASS_TO_PASS']))} pass-to-pass tests")


@app.command()
def doctor() -> None:
    """Is this machine ready? Docker, the images, a model key, the day's model budget, click's source and
    what waits for you, each in one plain line with the fix. Sends no request to any model."""
    import os

    from tugboat import groq
    from tugboat import review as reviews
    from tugboat.model import has_key, provider

    problems = 0

    def line(ok: bool, what: str, fix: str = "") -> None:
        nonlocal problems
        problems += not ok
        typer.echo(f"  [{'ok' if ok else '!!'}] {what}" + ("" if ok or not fix else f"\n         fix: {fix}"))

    def quiet(*cmd: str) -> bool:
        try:
            return subprocess.run(cmd, capture_output=True, timeout=60).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    typer.echo("Tugboat doctor: is this machine ready to make tasks?\n")
    line(sys.version_info >= (3, 12), f"Python {sys.version.split()[0]}", "install Python 3.12 or newer (uv does it)")
    docker = quiet("docker", "info")
    line(docker, "Docker is running" if docker else "Docker is not running", "start Docker Desktop, then run this again")
    if docker:
        runner = settings()["harbor"]["runner_image"]
        line(quiet("docker", "image", "inspect", runner), f"the runner image '{runner}' is built",
             "it is built the first time a check runs; or: docker compose build")
    cache = ROOT / ".cache" / "upstream" / settings()["repo"]["name"]
    line((cache / ".git").exists(), f"{settings()['repo']['name']}'s source is saved at its base commit",
         f"{explain.COMMAND} chart (downloads it once)")
    key = has_key()
    line(key, "no key needed: model calls go to a model on this machine (Ollama)" if provider() == "local" else
         f"a model key is set; model calls go to {explain.PROVIDERS.get(provider(), 'Claude')}" if key
         else "no model key: checks run, but nothing new can be written", "put GROQ_API_KEY=... or ANTHROPIC_API_KEY=... in .env")
    if key and provider() == "groq":
        cfg = settings()["groq"]
        for m in sorted({cfg["generator"], cfg["solver"], cfg["triage"]}):
            used, cap = sum(n for _, n in groq.spent_today(m)), groq.allowance(m)
            line(used + int(cfg["tokens_per_minute"]) <= cap, f"{m}: {used:,} of today's {cap:,} tokens used",
                 "wait: the budget frees up as the last 24 hours' calls age out (tugboat status says when)")
    from tugboat import local

    up = local.running()
    if provider() == "local" or up:  # the local model: checked when in use, or when Ollama is there to use
        lm = settings()["local"]["generator"]
        line(up, "Ollama is running, for the model on this machine" if up else "Ollama is not running",
             "install it from ollama.com and start the Ollama app (or: ollama serve)")
        if up:
            line(local.has(lm), f"the local model {lm} is downloaded" + ("; use it with: tugboat run --provider local"
                                                                         if provider() != "local" else ""),
                 f"ollama pull {lm}  (a one-time download)")
        fast = all(os.environ.get(k) == v for k, v in (("OLLAMA_FLASH_ATTENTION", "1"), ("OLLAMA_KV_CACHE_TYPE", "q8_0")))
        line(fast, "Ollama is set to fit the whole model on the GPU (flash attention, q8_0 context cache)",
             "set OLLAMA_FLASH_ATTENTION=1 and OLLAMA_KV_CACHE_TYPE=q8_0 for your user, then restart Ollama")
    waiting = [i for f in reviews.run_folders(ROOT / "runs") for i in reviews.pending(f)]
    line(not waiting, "nothing waits for your decision" if not waiting else
         f"{len(waiting)} decision{'s' if len(waiting) != 1 else ''} wait for you", f"{explain.COMMAND} review --all")
    free = shutil.disk_usage(ROOT).free / 2**30
    line(free >= 10, f"{free:.0f} GB free on this disk", "Docker images and trial logs need about 10 GB: free some space")
    typer.echo("\nAll set." if not problems else f"\n{problems} thing{'s' if problems != 1 else ''} to fix, above.")
    raise typer.Exit(0 if not problems else 1)


@app.command()
def opus(
    target: int = typer.Option(3, help="New tasks to make with the pipeline"),
    budget: float = typer.Option(40.0, help="Stop once this run's model calls reach this many US dollars"),
    name: str = typer.Option("opus-run-1", "--run", help="Run name; the same name resumes where it stopped"),
    skip_make: bool = typer.Option(False, "--skip-make", help="Do not make new tasks; only G6 and the official checks"),
    skip_g6: bool = typer.Option(False, "--skip-g6", help="Do not run G6"),
) -> None:
    """Everything that waits for a Claude key, in one go: check the key (free), make new tasks on Opus 5.5
    with your review stops, G6 on every task, the official nop/oracle checks, and a summary."""
    from tugboat.opus import go

    raise typer.Exit(go(target, budget, name, skip_make, skip_g6, say=typer.echo))


@app.command()
def version() -> None:
    """Show the versions Tugboat runs with."""
    typer.echo(f"tugboat {__version__}, harbor {settings()['harbor']['version']} (runner image), "
               f"python {sys.version.split()[0]}")


if __name__ == "__main__":
    app()
