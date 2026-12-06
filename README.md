<div align="center">

<img src="submission/shots/home.png" alt="Tugboat: from real feature requests to proven coding tasks" width="100%">

# Tugboat

**Real feature requests in, proven coding tasks for AI agents out.**

Tugboat turns open feature requests for [click](https://github.com/pallets/click) into
[Harbor](https://pypi.org/project/harbor/) 0.25 tasks. A task ships only after automatic checks prove three
things: its tests fail without the feature, they pass with it, and they protect click's old behaviour.

![Track](https://img.shields.io/badge/Innodata_AI_Hackathon_2026-Track_1:_Coding_Task_Factory-0E7C86)
![Harbor](https://img.shields.io/badge/Harbor-0.25.0-1E8E4E)
![Official checks](https://img.shields.io/badge/official_checks-10%2F10-1E8E4E)
![Tests](https://img.shields.io/badge/tests-147_passing-1E8E4E)
![Python](https://img.shields.io/badge/python-3.12-3776AB)

**Team Avengers Assemble** · Mukul (leader) · Ashpreet Singh Saini

[Quick start](#quick-start) · [The tasks](#the-five-tasks) · [How it works](#how-it-works) ·
[Proof](#how-a-task-is-proven) · [Judge mode](#judge-mode-check-everything-with-one-command) ·
[Demo video](submission/Tugboat-demo.mp4) · [Deck](submission/Tugboat-deck.pdf)

</div>

---

## At a glance

| | |
| :--- | :--- |
| **Repository** | pallets/click 8.5.1, base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` |
| **Tasks** | 5 features from open click requests, each in a different part of the library |
| **Official checks** | `harbor run -a nop` gives 0.0 and `-a oracle` gives 1.0 on all 5: **10 of 10** |
| **Wrong versions caught** | **91 of 93** mutants lose reward (G4) |
| **Broken old code caught** | **88 of 88** sabotages score 0.0 (G5) |
| **Old behaviour guarded** | **2,459** of click's own tests run in every task |
| **Pipeline** | 75 open click issues triaged, 61 kept as candidate tasks; 8 checks (G0 to G7); 4 review stops |
| **Models** | Claude Opus 5.5 and Sonnet 5.5, gpt-oss on Groq, or a local model through Ollama |

> **A person stays in control.** Tugboat stops and asks you at four points: which requests to use,
> whether each task statement is clear, whether the solution code is right, and whether the finished
> task joins the set. Every step and every check is explained in plain words, in the terminal and in
> the web app.

---

## The five tasks

Each one is a real, open request on click's tracker that is not already upstream. Each one changes behaviour rather than fixing a bug.

| Task | What the agent must build | Request |
| :--- | :--- | :---: |
| [`no-color-env`](tasks/click-cf19179/no-color-env) | Honour the `NO_COLOR` and `FORCE_COLOR` environment variables | [#3022](https://github.com/pallets/click/issues/3022) |
| [`exception-notes`](tasks/click-cf19179/exception-notes) | Show Python 3.11 exception notes in click's error output | [#2740](https://github.com/pallets/click/issues/2740) |
| [`help-sections`](tasks/click-cf19179/help-sections) | Group options into named sections in `--help` | [#373](https://github.com/pallets/click/issues/373) |
| [`negative-numbers`](tasks/click-cf19179/negative-numbers) | Parse negative numbers as values when the command opts in | [#2676](https://github.com/pallets/click/issues/2676) |
| [`option-separator`](tasks/click-cf19179/option-separator) | Split one option value on a separator into many values | [#2771](https://github.com/pallets/click/issues/2771) |

Every task has the layout the guide asks for: `instruction.md`, `solution/`, `tests/` (with
`fail_to_pass.json` and `pass_to_pass.json`), `environment/Dockerfile` and `task.toml`.

---

## Quick start

You need [Docker](https://www.docker.com/) and [uv](https://docs.astral.sh/uv/). Harbor runs inside a
runner image, so nothing else is installed on your machine.

```sh
uv sync                                           # once
uv run python -m tugboat doctor                   # is this machine ready? one line per check, with the fix
uv run python -m tugboat gates tasks/click-cf19179/no-color-env   # every check on one task, about 5 minutes
```

To make new tasks, put a model key in `.env` (copy `.env.example`), then:

```sh
uv run python -m tugboat run --target 3     # makes up to three tasks from real click issues; stops when it needs you
uv run python -m tugboat review             # shows what waits for you and asks for each decision
uv run python -m tugboat run --run <name>   # carries on from your decisions
uv run python -m tugboat status             # one sentence per request: where it stands, what to run next
```

On Windows, double-click **`run.bat`** for the web app, or **`opus.bat`** to run on Claude Opus 5.5.

---

## How it works

```mermaid
flowchart LR
    A[Open click issues] --> B[Triage<br/>sort into seeds]
    B --> R1{{You: pick seeds}}
    R1 --> C[Spec Writer<br/>instruction.md, rules R1..Rn]
    C --> K[Ambiguity critic]
    K --> R2{{You: is it clear?}}
    R2 --> D[Builder<br/>reference patch]
    R2 --> E[Test Writer<br/>hidden tests, never sees the patch]
    D --> R3{{You: is the code right?}}
    R3 --> G[Checks G0 to G7<br/>in Docker, network off]
    E --> G
    G -- fails --> J[Triage judge<br/>repair at most twice]
    J --> G
    G -- passes --> R4{{You: dock it?}}
    R4 --> H[Harbor task<br/>tasks/click-cf19179/]
```

| Station | What it does |
| :--- | :--- |
| **Triage** | A model sorts click's open issues into task candidates ("seeds"), joined by ideas mined from the code |
| **Spec Writer** | Writes `instruction.md` with numbered rules; an ambiguity critic can send it back twice |
| **Builder** | A Harbor agent (claude-code, or terminus-2 on Groq) writes the reference patch |
| **Test Writer** | A second agent writes the hidden tests from the statement alone, never from the patch |
| **Checks** | G0 to G7 run in Docker; a failure goes to a triage judge and is repaired at most twice, else the seed is set aside with its reason |
| **Run log** | Every model call and agent trial is kept in `runs/<run>/ledger.sqlite`; a crashed run resumes, and `tugboat replay` rebuilds it with no key |

---

## How a task is proven

Tests run in a fresh container, separate from the agent's. Harbor saves the agent's changes as one
diff. The verifier applies it to a clean copy of click, puts click's own tests back unchanged, adds
the hidden tests, and scores the run. **Any broken old test gives 0.0; otherwise the reward is the
share of new-feature tests that pass.**

| Check | What it proves |
| :--- | :--- |
| **G0** Package | `harbor lint` and a schema check of `task.toml` find nothing |
| **G1** Empty agent | Harbor's `nop` agent scores 0.0 |
| **G2** Reference | Harbor's `oracle` scores 1.0 three times in a row, with identical per-test results (no flaky test) |
| **G3** Test lists | `fail_to_pass` is exactly the tests that fail before and pass after |
| **G4** Mutation | Up to 25 small wrong versions per changed file; at least 80% must lose reward |
| **G5** Sabotage | Old code next to the change is broken on purpose; every break must score 0.0 |
| **G6** Fairness | Every rule has a test, no code leaks into the statement, and a second model solves the task blind |
| **G7** Newness | Nothing like it upstream, and distinct from every other task |

See one being caught, in about 15 seconds:

```sh
uv run python -m tugboat mutant tasks/click-cf19179/no-color-env s01   # a sabotage: reward 0.0
uv run python -m tugboat mutant tasks/click-cf19179/no-color-env m03   # a mutant: reward below 1.0
```

<details>
<summary><b>The same checks, one Harbor command at a time</b></summary>

```sh
python -m tugboat.harbor lint tasks/click-cf19179/no-color-env                               # G0
python -m tugboat.harbor run -p tasks/click-cf19179/no-color-env -a nop -o jobs -y           # G1: 0.0
python -m tugboat.harbor run -p tasks/click-cf19179/no-color-env -a oracle -k 3 -n 3 -o jobs -y   # G2: 1.0 x3
```

Results land in `jobs/`. Each trial's `verifier/` folder holds the reward, the pytest log and the
outcome of every test. `tugboat gates --only G6` runs just one check and keeps the task's other
verdicts. `docs/VALIDATION.md` explains every check and how to verify it yourself.

</details>

---

## Judge mode: check everything with one command

You need only Docker:

```sh
docker compose run --rm judge          # Linux or macOS
uv run python -m tugboat judge         # Windows, the same without Compose
```

This runs click's full test suite at the base commit (all must pass) and checks G0 to G7 on every
task. It prints one row per task and writes `evidence/click-cf19179/judge.json` and `REPORT.md`. G6
needs a model key, so it shows "wait" without one.

---

## Models: Claude, Groq, or your own GPU

| Provider | Key in `.env` | Cost | Notes |
| :--- | :--- | :--- | :--- |
| **Claude** | `ANTHROPIC_API_KEY` | Pay per token | What the pipeline is built for: Opus 5.5 writes, Sonnet 5.5 solves blind |
| **Groq** | `GROQ_API_KEY` | Free within the plan | gpt-oss-120b and 20b; a guard stops at 95% of the daily cap and switches models |
| **Local** | none | Free | qwen2.5-coder:7b through [Ollama](https://ollama.com), fully on a 6 GB GPU; weaker code, same checks |

`tugboat run --provider anthropic|groq|local` picks one for a run, and a resumed run keeps its own.
`docs/MODELS.md` lists every model and AI tool used, and what each station sees.

### On Claude Opus 5.5: one key, one command

1. Put `ANTHROPIC_API_KEY=sk-ant-...` in `.env` (console.anthropic.com > API keys).
2. Double-click **`opus.bat`**, or run `uv run python -m tugboat opus`.

It works through five steps:
1. Checks the key for free (counting tokens costs nothing).
2. Makes 3 new tasks on Opus 5.5, stopping at each review stop for you.
3. Runs G6 on every task.
4. Runs the official nop/oracle checks.
5. Writes `runs/opus-run-1/opus-summary.json`.

The run stops by itself once its own model calls reach $40 (`--budget`). That cap doesn't cover the
Claude Code agent inside Harbor, which bills the same key, so also set a spending limit in the Console.
Running the command again resumes where it stopped.

<details>
<summary><b>What was proven before any key existed</b></summary>

- `tests/test_claude_offline.py` sends Tugboat's real requests through the Anthropic SDK to a fake
  server on this machine. It checks them against what Opus 5.5 accepts: adaptive thinking, effort, the
  JSON schema and the refusal fallback, with no sampling settings and no prefill.
- A dry run of Harbor's Claude Code agent with a fake key (`evidence/opus-smoke/`) reached the model
  and stopped only at the key. That run also showed setup needs more than Harbor's default 360 s, so
  real agents now get 4x (`[harbor] agent_setup_timeout_multiplier`).

</details>

---

## The web app

<div align="center">
<img src="submission/shots/task.png" alt="A task in the Tugboat web app: every check with its result" width="85%">
</div>

`uv run python -m tugboat ui` (or `run.bat` on Windows) serves the app with real run data at
http://127.0.0.1:8765/. It shows tasks, every check's result, the run log as it grows, costs, the seed
candidates and the **Your review** page. The app never shows made-up data: with nothing to show, it
says so.

---

## Honest status

- **The five submitted tasks were built by hand, with Claude Code's help.** They prove the format and
  every check, and each `task.toml` says so.
- **The pipeline runs end to end on real click issues:** triage, statements, reference builds,
  hidden tests, gates and review stops. On Groq's free plan its builds have not yet produced a task
  that passes every gate. Every attempt and its reason is logged in `tugboat-docs/overnight-2026-12-06.md`.
- **Only a Claude key is left to add.** With it, `opus.bat` runs the same pipeline on the models it was
  designed for.

The full checklist against the participant guide is in [`submission/CHECKLIST.md`](submission/CHECKLIST.md).

---

## What is here

| Path | What it holds |
| :--- | :--- |
| [`tasks/click-cf19179/`](tasks/click-cf19179) | The finished Harbor tasks |
| [`evidence/`](evidence) | Proof for each task: check results, rewards, mutants, sabotages, the official checks |
| [`tugboat/`](tugboat) | The pipeline: checks G0 to G7, the stations in `agents/`, the run log |
| [`tugboat.toml`](tugboat.toml) | Every setting: repository, image, models, thresholds, limits, ports |
| [`docs/`](docs) | `TECHNICAL.md` (design), `VALIDATION.md` (proof), `MODELS.md` (models), `REVIEW.md` (your stops) |
| [`dataset/`](dataset) | The tasks in SWE-bench's format, for tools built for SWE-bench |
| [`submission/`](submission) | The deck, the demo video and the checklist |
| [`tugboat-ui/`](tugboat-ui) | The web app (React) |
| [`seeds/`](seeds) | A saved snapshot of click's open issues, sorted into candidates |
| [`tugboat-docs/`](tugboat-docs) | Plan, research and progress notes |

<details>
<summary><b>More commands</b></summary>

```sh
uv run python -m tugboat triage        # the model sorts click's open issues into seeds
uv run python -m tugboat costs         # tokens, dollars and minutes per stage
uv run python -m tugboat trials -k 3   # real agents attempt every task: measured difficulty
uv run python -m tugboat replay <run>  # rebuild a run's tasks with no API key, byte for byte
uv run python -m tugboat dataset       # export in SWE-bench format, every patch checked at the base commit
uv run python -m tugboat chart         # click's test census and a map of which tests run which code
uv run python -m tugboat report        # REPORT.md, the validation matrix, from the evidence
uv run python -m tugboat log           # what the latest run did, step by step
uv run python -m tugboat groq          # Groq's limits and today's usage
```

Without a key, every command that needs a model says "Waiting" instead of failing. If Smart App
Control blocks uv's own Python, point uv at the python.org one: `uv sync --python <path to python.exe>`.

</details>

<details>
<summary><b>Pointing Tugboat at another library</b></summary>

Everything Tugboat knows about the repository, the models and its limits is in `tugboat.toml`; the
code keeps no copy of it. The prompts name the library through `[repo]`. To use another Python
library, edit that file and the pytest settings the verifier uses
(`tugboat/dock/templates/tests/harness/pytest.ini`, copied from click's own). `docs/TECHNICAL.md`
lists every section.

</details>

---

<div align="center">
<sub>Built for the Innodata AI Hackathon 2026 by team Avengers Assemble. Every model and AI tool used is declared in <a href="docs/MODELS.md">docs/MODELS.md</a>.</sub>
</div>
