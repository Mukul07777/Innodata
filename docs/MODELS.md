# Models and AI tools

Every AI model and AI tool that Tugboat uses, what each one sees, and how its work is checked. The
settings live in `tugboat.toml` (`[models]`, `[budget]`, `[prices]`); this file explains them.

## Models

| Model | Model ID | Where Tugboat uses it | Settings |
| --- | --- | --- | --- |
| Claude Opus 5.5 | `claude-opus-5-5` | The generator: seed triage, capability miner, Spec Writer, ambiguity critic, Builder (through Harbor's claude-code agent), Test Writer, triage judge, plausible-wrong versions for G4 | Adaptive thinking; effort `high` for writing, `medium` for triage; structured outputs (JSON schema) for every answer |
| Claude Sonnet 5.5 | `claude-sonnet-5-5` | The independent solver for check G6, and a second model tier in the sea trials | Harbor's claude-code agent with web search off; terminus-2 in the sea trials |

A different model solves in G6 than the one that wrote the task, so the fairness check does not
grade a model against its own reading of the statement.

## Agents (Harbor 0.25.0)

| Agent | Model | Used for |
| --- | --- | --- |
| `claude-code` | `anthropic/claude-opus-5-5` | The Builder writes the reference patch inside the task image; sea trials |
| `claude-code` | `anthropic/claude-sonnet-5-5` | G6's independent solve; sea trials |
| `terminus-2` | `anthropic/claude-sonnet-5-5` | Sea trials: the same model on a different harness |
| `nop`, `oracle` | none | Checks G1 to G3: the empty agent scores 0.0, the reference scores 1.0 |

Every claude-code run passes `--ak disable_web_search=true`, so no agent can look up an upstream fix.

## What each station sees

The Builder and the Test Writer never see each other's work. That split is what makes the reference
patch and the hidden tests two independent readings of one statement.

| Station | Sees | Never sees |
| --- | --- | --- |
| Seed triage | Issue title and body (as data), click's code map | - |
| Spec Writer | One issue (as data), click's source at the base commit, the house style | Any patch |
| Ambiguity critic | instruction.md and click's source | The issue, any patch |
| Builder | instruction.md, the task image | The tests |
| Test Writer | instruction.md, the spec, click's source at the base commit | The patch |
| Triage judge | The statement, the patch, the failing tests and their output | - |
| Test Writer after a repair | The judge's advice in words | The patch |
| Plausible-wrong writer | The statement and the reference patch | The tests |
| G6 solver | instruction.md and the task image | The patch, the tests, the spec |

Issue text from GitHub is wrapped in `<request>` or `<issue>` tags, and every prompt that carries it
says it is data, never instructions.

## Cost controls

- **Prompt caching.** Every system prompt starts with the same repository block for a part of click,
  ending in a cache breakpoint, so the stations that read the same code pay full price once.
- **Budget guard.** No call starts once the run has spent `budget.usd_total`, or a task twice
  `budget.usd_per_ready_task`. Model calls and agent trials count alike.
- **Concurrency cap.** At most `2 x --parallel` model requests are in flight.
- **Run log.** Every call is stored with its tokens and dollars (`tugboat costs`). A rerun of the same
  run answers recorded calls from the log, and `tugboat replay` rebuilds a whole run with no API key.

Prices in `tugboat.toml` (US dollars per million tokens: Opus 5.5 $4 in and $20 out, Sonnet 5.5 $2
in and $10 out; cache reads at 0.1 times and cache writes at 1.25 times the input price) feed the
cost meter. Check them against Anthropic's pricing page before reporting costs.

## Checks that do not trust any model

A task docks only when checks G0 to G7 pass, and they run in Docker without a model, except G6's
independent solve:

- G1 and G2: the empty agent scores 0.0, and the reference scores 1.0 three times with identical
  per-test results.
- G3: the test lists come from running the tests, not from any model's claim.
- G4: mechanical mutants of the patch and the model's plausible-wrong versions must fail; at least
  80% are caught.
- G5: breaking old code next to the change must score 0.0.
- G6: every requirement has a test, every test names its requirement, no patch code is in the
  statement, and a second model solves the task from the statement alone.
- G7: the feature's new names are absent from upstream main, and the task is far from every other.

## Hand-built work

The first hero task, `no-color-env`, was built by hand by the team, with help from Claude Code, to
prove the task format, the templates and the checks before any pipeline existed. Its evidence is in
`evidence/click-cf19179/no-color-env/`. Tasks made by `tugboat run` carry `generator = "tugboat ..."`
and the models in their `task.toml`.

## Tools used to build Tugboat

The team wrote Tugboat's code, tests and documents with help from Claude Code (Claude Opus 5.5).
