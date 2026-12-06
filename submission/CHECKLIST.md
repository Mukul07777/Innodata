# Submission checklist: Innodata AI Hackathon, Track 1

Each requirement of the participant guide, with where it is met and how it was checked.

## Requirements

| Requirement (participant guide) | Where | Checked |
| --- | --- | --- |
| One of the three repositories | pallets/click | `tugboat.toml` [repo] |
| A real, stable commit where all tests pass, recorded as the full 40-character `base_commit` | click 8.5.1, `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` | Every `task.toml` [metadata]; gate G0 runs the repository's own suite at that commit |
| Five distinct tasks that differ in behaviour, rules or interactions | `tasks/click-cf19179/`: no-color-env (an environment rule), exception-notes (error output), help-sections (help layout), negative-numbers (parsing), option-separator (option syntax) | Each touches a different part of click; `evidence/` census |
| Features, not bug fixes; not already upstream | Each `task.toml` names the open click request it comes from (`upstream_request`) | Gate G1: the feature tests fail at the base commit |
| Package layout: instruction.md, solution/, tests/ (with fail_to_pass.json and pass_to_pass.json), environment/Dockerfile, task.toml | All five | Listed above; Harbor 0.25.0 loads each |
| The repository's own language, dependencies and test runner | Python, `pip install -e .`, pytest | `environment/Dockerfile` |
| Reward rule: any regression failure gives 0.0, else the share of feature tests passing | `tests/test.sh` | Gates G1 to G5 |
| Baseline (nop) gives 0.0 | All five: 0.0 | `harbor run -a nop -k 1`, 6 Dec 2026 |
| Oracle gives 1.0 | All five: 1.0 | `harbor run -a oracle -k 1`, 6 Dec 2026 |
| Mutation testing (recommended) | Gate G4: up to 25 broken versions per changed file, at least 80% must lose reward | `evidence/click-cf19179/<task>/gates.json`, `docs/VALIDATION.md` |
| No network and no real credentials in tests | All five | Searched every feature and guard test |
| Automated pipeline, not hand-made tasks | `tugboat run`: triage, spec, build, tests, gates G0 to G7, dock, with review stops | See "Honest status" |
| Runnable source with setup instructions | `README.md`, `tugboat doctor` | 147 tests pass (`uv run python -m pytest`) |
| Validation evidence: logs, metrics, failures, manual fixes | `evidence/`, `runs/`, `docs/VALIDATION.md`, `evidence/click-cf19179/MANUAL_FIXES.md`, `tugboat-docs/overnight-2026-12-06.md` | |
| Technical explanation that declares every model and tool | `docs/TECHNICAL.md`, `docs/MODELS.md` | Claude Code, Claude, gpt-oss on Groq, and the local model are all declared |
| Deck | `submission/Tugboat-deck.pptx` and `.pdf`: the template's 11 sections in a light theme (the template version: `Tugboat-deck-template.pptx`) | Team Avengers Assemble, leader Mukul |
| Walkthrough video | `submission/Tugboat-demo.mp4`: 2.5 min, 1080p, natural Indian English voice with captions, real command output | `submission/video/` rebuilds it |

## Official checks (the guide's exact commands, Harbor 0.25.0, 6 Dec 2026)

`harbor run -p <task> -a nop|oracle -k 1 -o runs/official-check-2026-12-06/<task>-<agent> --no-delete -y`

| Task | nop (expected 0.0) | oracle (expected 1.0) |
| --- | --- | --- |
| exception-notes | 0.0 | 1.0 |
| help-sections | 0.0 | 1.0 |
| negative-numbers | 0.0 | 1.0 |
| no-color-env | 0.0 | 1.0 |
| option-separator | 0.0 | 1.0 |

All 10 match, with no environment errors. Each result is in `evidence/official-check-2026-12-06/`.
Gates G0 to G5 and G7 also pass for all five (`evidence/click-cf19179/<task>/gates.json`); G6, a second model
solving blind, waits for model tokens.

## Honest status

- The five submitted tasks were built by hand with Claude Code's help. They prove the format and every
  check, and `task.toml` says so (`generator`). The guide asks for tasks the pipeline makes, so this
  is the main thing to say plainly.
- The pipeline runs end to end on real click issues: triage of 75 open issues (61 kept), task
  statements, reference builds, hidden tests, gates and review stops. On Groq's free plan
  (200,000 tokens a day per model) its builds have not yet produced a task that passes every gate.
  Each attempt and its reason is in `runs/groq-run-3/` and `tugboat-docs/overnight-2026-12-06.md`.
  The last run on 6 Dec (groq-run-3, using up to 95% of the free allowance) ended with 0 docked: 4 seeds
  set aside, one by the team at the seeds review and three after 3 or 4 failed builds each, two of them
  after review-stop redo advice.
- A Claude key (`ANTHROPIC_API_KEY` in `.env`) runs the same pipeline on Claude, which the pipeline
  was designed for. Everything for that is ready, so the key is the only thing left to add. `opus.bat` (or `tugboat opus`)
  checks the key for free, makes new tasks on Opus 5.5 with the review stops, runs G6 on every task and
  the official checks, and writes a summary. Its requests are tested against a fake Anthropic server
  (`tests/test_claude_offline.py`), and Harbor's Claude Code agent was dry-run with a fake key
  (`evidence/opus-smoke`).

## Before you submit

1. Put the team name and leader in `tugboat.toml` [submission] (`team_name`, `team_leader`), then rebuild
   the deck: `uv run --with python-pptx python submission/build_deck.py`. Or type them on slide 1.
2. Upload `submission/Tugboat-demo.mp4` where the form asks for the video (YouTube unlisted or Drive), if it wants a link.
3. Push: the repository is the submission.

## Recording your own video instead (about 4 minutes)

Open a terminal in the repository folder and show, in order:

1. `uv run python -m tugboat doctor`: the machine is ready (Docker, Harbor's image, click's source, key).
2. `uv run python -m tugboat status --run groq-run-3`: a real run, in plain words, and why each seed
   stopped.
3. `uv run python -m tugboat review --run groq-run-3`: a review stop, where the person approves, edits or rejects.
4. Open `tasks/click-cf19179/no-color-env/`: instruction.md, solution/, tests/, environment/, task.toml.
5. The official checks on one task:
   `uv run python -m tugboat.harbor run -p tasks/click-cf19179/no-color-env -a nop -k 1 -o runs/demo-nop --no-delete -y`
   (reward 0.0), then the same with `-a oracle` (reward 1.0).
6. Double-click `run.bat`: the web app with the dashboard, a task, and the review page.
7. `uv run python -m tugboat dataset --check`: the tasks in SWE-bench format, each patch checked.
