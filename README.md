# Tugboat

Tugboat turns real feature requests for the [click](https://github.com/pallets/click) library into
proven coding tasks for AI agents, in [Harbor](https://pypi.org/project/harbor/) 0.25 format. A task
ships only after automatic checks prove its tests fail without the feature, pass with it, and
protect click's old behaviour.

Innodata AI Hackathon 2026, Track 1: Coding Task Factory.

## Start here

Tugboat is not a black box that runs alone. It stops and asks you at four points: which GitHub
requests to use, whether each task statement is clear, whether the solution code is right, and
whether the finished task joins the set. Every step and check is explained in plain words, in the
terminal and in the web app.

1. Put a model key in `.env` (`GROQ_API_KEY=...` is free within Groq's limits; `.env.example` shows
   the format).
2. `uv run python -m tugboat run --target 3` makes up to three tasks from real click issues, and
   stops when it needs you.
3. `uv run python -m tugboat review` shows what waits for you and asks for each decision. The web
   app (`uv run python -m tugboat ui`, page **Your review**) does the same with buttons.
4. `uv run python -m tugboat run --run <name>` carries on from your decisions.
   `uv run python -m tugboat status` says at any time, in one sentence per request, where things
   stand and what to run next.

`docs/REVIEW.md` explains each stop, what to look for and what each choice does. Only want to check
the finished tasks? See judge mode below; it needs only Docker.

## What is here

| Folder | What it holds |
| --- | --- |
| `tasks/click-cf19179/` | Finished Harbor tasks, built on click 8.5.1 (commit cf19179) |
| `seeds/click/` | A saved snapshot of click's open issues, sorted into task candidates |
| `evidence/` | Proof for each task: check results, rewards, test counts |
| `tugboat.toml` | Every setting: the repository and its parts, the task image, the models and agents, every check's threshold, prompt sizes, pipeline limits, trial configurations, ports |
| `tugboat/` | The pipeline (Python): checks G0 to G7, the Cartographer, the Packager, the run log |
| `tugboat/agents/` | The stations that call a model: seed triage, Spec Writer, Builder, Test Writer, judge |
| `docs/TECHNICAL.md` | How Tugboat works: the task format, the pipeline, design decisions, assumptions, reused parts |
| `docs/VALIDATION.md` | How every task is proven, and how to check the proof yourself |
| `docs/MODELS.md` | Every model and AI tool Tugboat uses, what each station sees, and running on Groq |
| `dataset/click-cf19179.jsonl` | The finished tasks in SWE-bench's format (`tugboat dataset`), for tools built for SWE-bench |
| `docs/REVIEW.md` | Where a run stops for your decision, what to check at each stop, and how to decide |
| `evidence/click-cf19179/REPORT.md` | The validation matrix: every task by checks G0 to G7, made from the evidence |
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
API key (G6's second-model solve) shows "wait" unless `.env` has `ANTHROPIC_API_KEY` or
`GROQ_API_KEY`. It also writes `evidence/click-cf19179/REPORT.md`. On Windows, run
`uv run python -m tugboat judge` instead, which does the same without Compose.

## On Claude Opus 5.5: one key, one command

1. Put `ANTHROPIC_API_KEY=sk-ant-...` in `.env` (from console.anthropic.com > API keys).
2. Double-click `opus.bat`, or run `uv run python -m tugboat opus`.

It checks the key for free (token counting costs nothing), then makes 3 new tasks with Claude Opus 5.5
from open click issues, stopping at each review stop for your decision. Then it runs G6 on every task,
where Claude Sonnet 5.5 solves each one blind, and the guide's official nop/oracle checks. It ends with
`runs/opus-run-1/opus-summary.json`. The run stops by itself once its model calls reach $40
(`--budget`), and running the command again resumes it. `--target`, `--skip-make` and `--skip-g6` change
what it does. The Claude Code agent that writes reference patches inside Harbor bills the same key; for a
hard cap, also set a spending limit in the Console.

What is checked before any key exists: `tests/test_claude_offline.py` sends Tugboat's real requests
through the Anthropic SDK to a fake server on this machine and checks them against what Opus 5.5
accepts: adaptive thinking, effort, the JSON schema, the refusal fallback, and no sampling settings or
prefill. A dry run of Harbor's Claude Code agent with a fake key (`evidence/opus-smoke`) showed its setup
needs more than Harbor's default 360 s here, so real agents get 4x (`[harbor]
agent_setup_timeout_multiplier`).

## Make new tasks

Put a key in `.env` (`.env.example` shows the format): `ANTHROPIC_API_KEY=...` for Claude, or
`GROQ_API_KEY=...` to run on Groq's open models, free within its plan's limits (`uv run python -m
tugboat groq` shows them; `docs/MODELS.md` says what changes). Or use no key at all: a model on your own machine through [Ollama](https://ollama.com). Install it,
then `ollama pull qwen2.5-coder:7b` (4.7 GB; fits a 6 GB GPU) and add `--provider local` to a run.
It has no cost and no daily limit, but a small model writes weaker code, so more builds fail; every
result still goes through the same checks and review stops (`[local]` in `tugboat.toml`;
`tugboat doctor` checks the install). A run started on Groq can go on locally:
`tugboat run --run <name> --provider local`.

Then:

```sh
uv run python -m tugboat triage              # the model sorts click's open issues; mined ideas join them
uv run python -m tugboat run --target 5      # seed -> spec -> patch and blind tests -> checks -> dock
uv run python -m tugboat costs               # tokens and dollars per stage
uv run python -m tugboat trials -k 3         # real agents attempt every task: measured difficulty
```

Each seed gets a spec (`instruction.md` with rules R1..Rn, reviewed by an ambiguity critic), a
reference patch written by a Harbor agent (claude-code, or terminus-2 on Groq), and hidden tests written by a second agent
that never sees the patch. Checks G0 to G7 then run in Docker; a failure goes to a triage judge and
is repaired at most twice, else the seed is rejected with its reason. Along the way the run stops
for your decision on the seeds, each statement, each patch and each finished task (`docs/REVIEW.md`;
`--auto` or `[review] mode = "auto"` turns the stops off). A crashed run resumes with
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
files. A check that needs the API key shows "wait" until `.env` has one. `--only G6` runs just
that check (repeat it, or write `G4,G5`, for more) and keeps the task's other verdicts;
`tugboat judge --only G6` does the same for every task and refreshes `judge.json` and `REPORT.md`. If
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

## Use the tasks elsewhere, and check your machine

```sh
uv run python -m tugboat dataset    # dataset/click-cf19179.jsonl: SWE-bench fields, every patch checked at the base commit
uv run python -m tugboat doctor     # Docker, images, key, today's model budget, decisions waiting: one line each, with the fix
```

Each dataset row has SWE-bench's fields (`problem_statement`, `patch`, `test_patch`, `FAIL_TO_PASS`,
`PASS_TO_PASS`, `base_commit`, ...), so an evaluation harness written for SWE-bench can run
Tugboat's tasks without changes. On Groq, Tugboat never runs a key to its limit: it counts each
model's tokens over the last 24 hours from the run logs and stops at `[groq] daily_share` (75%) of
the plan's daily cap. It then hands the work to the other model, or waits and says when it can go on.

## See it in the web app

`uv run python -m tugboat ui` builds the web app and serves it with Tugboat's real run data at
http://127.0.0.1:8765/ (the port is `[ui] port` in `tugboat.toml`): tasks, every check's result,
the run log as it grows, costs and the seed candidates. `uv run python -m tugboat export` saves the
same data to `tugboat-ui/public/run.json`, so the built app shows the last export when no data
server runs. The app never shows made-up data: with neither source it says there is nothing yet.

## Settings

Everything Tugboat knows about the repository, the models and its limits is in `tugboat.toml`; the
code reads it and keeps no copy of it. The prompts name the library through `[repo]`, so pointing
Tugboat at another Python library means editing that file, plus the pytest settings the verifier
uses (`tugboat/dock/templates/tests/harness/pytest.ini`, copied from click's own).
`docs/TECHNICAL.md` lists every section.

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
as a wrong variable name or an empty value counted as set; at least 80% (`[gates]
mutation_catch_share`) must lose reward. G5 keeps
the reference and breaks old code next to it; every such break must score 0.0. Both run inside the
task's own image with networking off, which also proves the tests need no network.

Watch one of them happen, in about 15 seconds:

```sh
uv run python -m tugboat mutant tasks/click-cf19179/no-color-env s01   # a sabotage: reward 0.0
uv run python -m tugboat mutant tasks/click-cf19179/no-color-env m03   # a mutant: reward below 1.0
uv run python -m tugboat report                                         # REPORT.md, from the evidence
```

`docs/VALIDATION.md` explains every check and how to verify it yourself.
