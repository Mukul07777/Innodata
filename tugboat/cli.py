"""The tugboat command.

    tugboat gates tasks/click-cf19179/no-color-env    check one task: G0 to G5, evidence written
    tugboat harbor run -p <task> -a oracle           any Harbor command, run in the runner image
    tugboat ui                                       start the web app
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import typer

from tugboat import __version__, harbor as harbor_runner
from tugboat.config import ROOT, path, settings

app = typer.Typer(
    help="Tugboat turns real feature requests into proven coding tasks for AI agents.",
    no_args_is_help=True,
    add_completion=False,
)


@app.command()
def gates(
    task: Path = typer.Argument(..., help="Task folder, such as tasks/click-cf19179/no-color-env"),
    runs: int = typer.Option(0, help="Reference runs for G2 (default: tugboat.toml)"),
    write_lists: bool = typer.Option(False, "--write-lists", help="Re-sort the tests and rewrite both lists first"),
    mutation: bool = typer.Option(True, "--mutation/--no-mutation", help="Run G4 and G5 too"),
    shards: int = typer.Option(4, help="Containers that run G4 and G5 side by side"),
) -> None:
    """Check one task with G0 to G5 and write its evidence."""
    from tugboat.gates.checks import check

    task = task.resolve()
    if not (task / "task.toml").exists():
        raise typer.BadParameter(f"{task} has no task.toml")
    runs = runs or settings()["gates"]["reference_runs"]
    evidence = path("evidence") / task.name
    results = check(task, path("jobs"), evidence, runs, write=write_lists, say=typer.echo,
                    mutation=mutation, shards=shards)
    for g in results:
        typer.echo(f"  {'ok  ' if g.passed else 'FAIL'}  {g.gate}  {short(g.detail)}")
    ok = all(g.passed for g in results)
    typer.echo(f"{task.name}: {'all checks passed' if ok else 'checks failed'}. "
               f"Evidence: {(evidence / 'gates.json').relative_to(ROOT).as_posix()}")
    raise typer.Exit(0 if ok else 1)


def short(detail: dict) -> str:
    keep = ("reward", "rewards", "findings", "fail_to_pass", "pass_to_pass", "identical_per_test_results",
            "caught", "survivors", "error")
    return ", ".join(f"{k}={detail[k]}" for k in keep if k in detail)


@app.command(context_settings={"allow_extra_args": True, "ignore_unknown_options": True})
def harbor(ctx: typer.Context) -> None:
    """Run any Harbor command in the runner image, for example: tugboat harbor lint <task>."""
    harbor_runner.ensure_image()
    raise typer.Exit(subprocess.run(harbor_runner.command(ctx.args)).returncode)


@app.command()
def ui() -> None:
    """Start the web app (tugboat-ui) on localhost."""
    npm = shutil.which("npm")
    if not npm:
        typer.echo("The web app needs Node.js 20 or later: https://nodejs.org")
        raise typer.Exit(1)
    web = ROOT / "tugboat-ui"
    if not (web / "node_modules").exists():
        subprocess.run([npm, "install"], cwd=web, check=True)
    raise typer.Exit(subprocess.run([npm, "run", "dev"], cwd=web).returncode)


@app.command()
def version() -> None:
    """Show the versions Tugboat runs with."""
    typer.echo(f"tugboat {__version__}, harbor {settings()['harbor']['version']} (runner image), "
               f"python {sys.version.split()[0]}")


if __name__ == "__main__":
    app()
