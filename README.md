# Tugboat

Tugboat turns real feature requests for the [click](https://github.com/pallets/click) library into
proven coding tasks for AI agents, in [Harbor](https://pypi.org/project/harbor/) 0.25 format. A task
ships only after automatic checks prove its tests fail without the feature, pass with it, and
protect click's old behaviour.

Innodata AI Hackathon 2026, Track 1: Coding Task Factory.

## What is here

| Folder | What it holds |
| --- | --- |
| `tasks/click-cf19179/` | Finished Harbor tasks, built on click 8.5.1 (commit cf19179) |
| `seeds/click/` | A saved snapshot of click's open issues, sorted into task candidates |
| `evidence/` | Proof for each task: check results, rewards, test counts |
| `tugboat/` | The pipeline (Python): checks G0 to G7, the Cartographer, the Packager, the run log |
| `tugboat/agents/` | The stations that call a model: seed triage, Spec Writer, Builder, Test Writer, judge |
| `docs/MODELS.md` | Every model and AI tool Tugboat uses, and what each station sees |
| `Dockerfile` | The runner image: Python 3.12, harbor 0.25.0 and the Docker CLI |
| `docker-compose.yml` | Judge mode: `docker compose run --rm judge` checks everything |
| `tugboat-ui/` | The web app (React). `tugboat ui` shows it on live run data; on Windows, double-click `run.bat` |
| `tugboat-docs/` | Plan, research and progress notes |

## Judge mode: check everything with one command

You need only Docker. From the repository's folder on Linux or macOS:

```sh
docker compose run --rm judge
```

It proves click's own tests all pass at the base commit (the census), runs checks G0 to G7 on every
task, prints one row per task and writes `evidence/click-cf19179/judge.json`. A check that needs an
API key (G6's second-model solve) shows "wait" unless `ANTHROPIC_API_KEY` is set in `.env`. On
Windows, run `uv run python -m tugboat judge` instead, which does the same without Compose.

## Make new tasks

Put your key in `.env` (`ANTHROPIC_API_KEY=...`; `.env.example` shows the format), then:

```sh
uv run python -m tugboat triage              # the model sorts click's open issues; mined ideas join them
uv run python -m tugboat run --target 5      # seed -> spec -> patch and blind tests -> checks -> dock
uv run python -m tugboat costs               # tokens and dollars per stage
uv run python -m tugboat trials -k 3         # real agents attempt every task: measured difficulty
```

Each seed gets a spec (`instruction.md` with rules R1..Rn, reviewed by an ambiguity critic), a
reference patch written by Harbor's claude-code agent, and hidden tests written by a second agent
that never sees the patch. Checks G0 to G7 then run in Docker; a failure goes to a triage judge and
is repaired at most twice, else the seed is rejected with its reason. A crashed run resumes with
`--run <name>`. Every model call and agent trial is stored in `runs/<run>/ledger.sqlite`, so

```sh
uv run python -m tugboat replay <run>        # rebuild the run's tasks with no API key, re-run every check
```

rebuilds the same tasks for free and compares them byte for byte. Without a key every command that
needs a model says "Waiting" instead of failing. See `docs/MODELS.md` for the models and costs.

## Check a task yourself

You need Docker, Python 3.11 or later and [uv](https://docs.astral.sh/uv/). Harbor runs inside the
runner image, so nothing else is installed on your machine. The first run builds two images and
takes a few minutes.

```sh
uv sync                                                            # once
uv run python -m tugboat gates tasks/click-cf19179/no-color-env    # G0 to G7, about 5 minutes
```

`tugboat gates` runs every check, prints one line per check and writes the evidence to
`evidence/click-cf19179/<task>/`: gates, mutation, sabotage, trace, solve, novelty and fingerprint
files. A check that needs the API key shows "wait" until `.env` has one. If
Smart App Control blocks uv's own Python, point uv at the python.org one:
`uv sync --python <path to python.exe>`.

Every `tugboat gates` run is recorded in a run log under `runs/`. `tugboat log` shows what the
latest run did, step by step; `tugboat costs` shows model calls, tokens and dollars per stage, and
minutes per check.

API keys go in `.env` at the top of the repository (copy `.env.example`); it is never committed.
The checks above need no key; the stages that call a model do.

The same checks, one Harbor command at a time:

```sh
# Static checks (G0)
python -m tugboat.harbor lint tasks/click-cf19179/no-color-env

# An agent that does nothing must score 0.0 (G1)
python -m tugboat.harbor run -p tasks/click-cf19179/no-color-env -a nop -o jobs -y

# The reference solution must score 1.0, three times out of three (G2), run side by side
python -m tugboat.harbor run -p tasks/click-cf19179/no-color-env -a oracle -k 3 -n 3 -o jobs -y
```

Results land in `jobs/`. Each trial's `verifier/` folder holds the reward, the pytest log and the
outcome of every test.

## See it in the web app

`uv run python -m tugboat ui` builds the web app and serves it with Tugboat's real run data at
http://127.0.0.1:8765/: tasks, every check's result, the run log as it grows, costs and the seed
candidates. Without the data server, the app shows its built-in sample run instead.

## Map click first

`uv run python -m tugboat chart` builds the task image at the base commit, runs click's full test
suite inside it with networking off, and writes `evidence/click-cf19179/chart/`: the census (every
test passes), a map of click's code and, for every function, the tests that run it.

## How a task is checked

Tests run in a fresh container, separate from the agent's. After the agent finishes, Harbor saves
the agent's changes as one diff against the base commit. The verifier applies that diff to a clean
copy of click, puts back click's own tests unchanged, adds the hidden tests, and scores the run:
any broken old test gives 0.0; otherwise the reward is the share of new-feature tests that pass.

Two more checks try to fool the tests. G4 makes small changes to the lines the reference adds, such
as a wrong variable name or an empty value counted as set; at least 80% must lose reward. G5 keeps
the reference and breaks old code next to it; every such break must score 0.0. Both run inside the
task's own image with networking off, which also proves the tests need no network.
