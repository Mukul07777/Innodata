# Models and AI tools

Every AI model and AI tool that Tugboat uses, what each one sees, and how its work is checked. The
settings live in `tugboat.toml` (`[models]`, `[groq]`, `[trials]`, `[budget]`, `[prices]`); this file
explains them. Every model ID, agent and agent option below is read from there, never fixed in code.

Tugboat runs on one of two providers. Claude is the default. Groq runs open models, free within
its plan's limits, and is used when `.env` has `GROQ_API_KEY` but no Claude key (or when
`[models] provider = "groq"`). The section "Running on Groq" says what changes.

## Models

| Model | Model ID | Where Tugboat uses it | Settings |
| --- | --- | --- | --- |
| Claude Opus 5.5 | `claude-opus-5-5` | The generator: capability miner, Spec Writer, ambiguity critic, Builder (through Harbor's claude-code agent), Test Writer, triage judge, plausible-wrong versions for G4 | Adaptive thinking; effort `high` for writing, `medium` for triage; structured outputs (JSON schema) for every answer |
| Claude Sonnet 5.5 | `claude-sonnet-5-5` | The independent solver for check G6, the seed triage, and a second model tier in the sea trials | Harbor's claude-code agent with web search off; terminus-2 in the sea trials |
| gpt-oss-120b on Groq | `openai/gpt-oss-120b` | The generator when the provider is Groq: every writing station above, and the Builder as agentless edits (`[groq] build_mode`) | Reasoning effort `medium` (`[groq.effort]`), `low` for agentless edits; strict JSON-schema answers |
| gpt-oss-20b on Groq | `openai/gpt-oss-20b` | When the provider is Groq: the seed triage, G6's independent solve (agentless), and the fallback for gpt-oss-120b once that model reaches its daily cap | Reasoning effort `medium`, `low` for agentless edits; strict JSON-schema answers |
| qwen2.5-coder 7B on this machine (Ollama) | `qwen2.5-coder:7b` | Optional, `tugboat run --provider local`: every station, with no key and no daily limit. Tried on 6 Dec 2026 on a 6 GB RTX 4050 (whole model on the GPU, 40 tokens/s): it wrote statements, but none of its code changes passed, so no task in this submission comes from it | Ollama's JSON-schema `format`, 12k window, flash attention and q8_0 context cache (`[local]`) |
| Qwen3.8 27B on Groq | `qwen/qwen3.8-27b` | Not used: tried as a third fallback on 6 Dec 2026 and removed (answers capped at 1,000 tokens a minute on the free plan) | |

A different model solves in G6 than the one that wrote the task, so the fairness check does not
grade a model against its own reading of the statement. On Claude the solver is Sonnet, a smaller
model of the generator's family. On Groq the solver is gpt-oss-20b. Inside terminus-2 it could not
solve (measured 5 December 2026: it answers terminus-2's prompt with a call to its built-in
`container.exec` tool, which Groq refuses), but the agentless solve needs no tool calls, so since
6 December G6 on Groq is a second model reading only `instruction.md`.

## Agents (Harbor 0.25.0)

| Agent | Model | Used for |
| --- | --- | --- |
| `claude-code` | `anthropic/claude-opus-5-5` | The Builder writes the reference patch inside the task image; sea trials |
| `claude-code` | `anthropic/claude-sonnet-5-5` | G6's independent solve; sea trials |
| `terminus-2` | `anthropic/claude-sonnet-5-5` | Sea trials: the same model on a different harness |
| `terminus-2` | `groq/openai/gpt-oss-120b` | On Groq: the sea trials (claude-code runs Claude models only); the Builder and G6's solve when `[groq] build_mode` or `solve_mode` is `"agent"` |
| `nop`, `oracle` | none | Checks G1 to G3: the empty agent scores 0.0, the reference scores 1.0 |

Every claude-code run passes `--ak disable_web_search=true`, so no agent can look up an upstream fix.
terminus-2 has no search tool; it works only through the task's terminal.

## What each station sees

The Builder and the Test Writer never see each other's work. That split is what makes the reference
patch and the hidden tests two independent readings of one statement.

| Station | Sees | Never sees |
| --- | --- | --- |
| Seed triage | Issue title and body (as data), click's code map | - |
| Spec Writer | One issue (as data), click's source at the base commit, the house style | Any patch |
| Ambiguity critic | instruction.md and click's source | The issue, any patch |
| Builder | instruction.md and the task image (agent), or instruction.md and click's code at the base commit (agentless), then which old tests its change broke | The tests |
| Test Writer | instruction.md, the spec, click's source at the base commit | The patch |
| Triage judge | The statement, the patch, the failing tests and their output | - |
| Test Writer after a repair | The judge's advice in words | The patch |
| Plausible-wrong writer | The statement and the reference patch | The tests |
| G6 solver | instruction.md and the task image (agent), or instruction.md and click's code (agentless), then which old tests its change broke | The patch, the hidden tests, the spec |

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
cost meter. Check them against Anthropic's pricing page before reporting costs. Groq's models are
priced at $0, which is right on its free plan; on its Developer plan, put its prices there.

## Running on Groq

Put `GROQ_API_KEY=...` in `.env` (the file, never a chat), then run `tugboat groq`: it sends one
tiny request per configured model and prints your account's real limits. The commands are the
same as on Claude. What changes:

- **Each role has its own model** (`[groq]` in `tugboat.toml`): gpt-oss-120b writes (`generator`)
  and solves blind (`solver`), and gpt-oss-20b sorts the issues (`triage`). Groq counts limits per
  model, so the triage spends gpt-oss-20b's allowance and leaves the generator's for the tasks.
- **Requests are translated** (`tugboat/groq.py`, standard library only): the system prompt becomes
  one system message, and each JSON schema becomes Groq's strict structured output
  (`[groq] strict_models`; every property required, no extra ones). Groq checks an answer against
  the schema and refuses one that misses it; Tugboat asks again up to `[groq] schema_retries` times.
- **The context is cut to fit.** Each request carries part of click's source. On Claude that is
  whole modules (13k to 50k tokens). On Groq, each prompt must fit `[groq] prompt_tokens` (4,800
  by Tugboat's count, which runs about 10% above Groq's), and each answer's cap is what the prompt
  leaves of the minute's 8,000 tokens. The context keeps the code map and the functions and methods that share the most identifiers with
  the request. On the free plan that is roughly 1,000 to 2,400 tokens of click per request, so the
  stations see excerpts, not modules. The triage sends as many issues per request as fit.
- **The Builder and G6's solve are agentless.** An agent resends its whole history every turn, and
  one terminus-2 Builder job used the whole free day (groq-run-3, 5 December). So on Groq both
  stations write search/replace edits in one answer per attempt (`tugboat/agents/agentless.py`,
  after Xia et al., "Agentless", 2024): Tugboat applies them to the base commit, compiles them, and
  Harbor's oracle agent runs click's 2,459 tests on the result in Docker, which costs no tokens. A
  failed attempt sends back only the failing test names and their assertion lines. An attempt costs
  one request of at most `[groq] tokens_per_minute` (8,000), so a build of up to four attempts fits
  in 32,000 tokens. `[groq] build_mode` and `solve_mode` switch back to terminus-2.
- **A capped model hands over.** Groq counts the daily cap per model, so `[groq] fallback` lists the
  model that answers once one reaches its cap (gpt-oss-120b and gpt-oss-20b stand in for each other),
  and the run keeps going on the other model's allowance. The run log records which model answered.
- **The sea trials stay agents.** Harbor's claude-code agent runs Claude models only, so the sea
  trials use Harbor's terminus-2 agent with the Groq model, set up by `[groq.agent_kwargs]`. Groq refuses a request that alone is over the per-minute limit, and
  terminus-2 sends its whole history every turn, so its history is summarized early and every
  request stays under the limit; LiteLLM waits out the per-minute limit between turns.
- **Rate limits pause instead of failing.** A short limit is waited out (up to
  `[groq] max_wait_seconds`). A longer one, such as the daily cap, stops the step as "waiting", and
  rerunning the same run (`tugboat run --run <name>`) resumes it.
- **Each run records its provider.** A resume or a `tugboat replay` uses the same one, so the
  recorded requests match.

What the free plan allowed on 5 December 2026 (from `tugboat groq`, Groq's own error messages and
small test requests): 8,000 tokens per minute and 1,000 requests per day for each of gpt-oss-120b,
gpt-oss-20b and Qwen3.8 27B; for Qwen3.8 27B also at most 7,000 input tokens and 1,000 output tokens
a minute. Groq's published table also gives gpt-oss-120b 200,000 tokens a day, and its other
numbers match the ones measured here. Two findings shape the settings. Groq refuses at once, with
no retry helping, a request whose prompt and expected answer pass a per-minute limit; it expects as
long an answer as `max_tokens` allows, or as the model's recent answers when they were shorter
(after one 5,974-token answer, every request was expected to answer 5,974 tokens). So Tugboat caps
each answer at what the prompt leaves of the minute, and terminus-2's answers at 2,000 tokens. And
only the tokens an answer really uses are counted afterwards. An agent turn takes about a minute at that rate,
so one terminus-2 run takes 20 to 60 minutes. The Developer plan raises the limits about thirtyfold.

What the pipeline runs measured on 5 and 6 December 2026 (runs groq-run-1 to groq-run-3, their
`pipeline.json` and the agents' trajectories under `jobs/`):

- A spec takes about 6,000 tokens and each critique about 6,000 (run logs: 69,000 tokens in 11 spec calls, 34,000 in 6 critic calls). Triage of 75 issues fits in a day.
- A Builder job (terminus-2 on gpt-oss-120b) used 15,000 to 50,000 tokens before the daily cap
  stopped it, on top of what the specs had used that day. One build and one independent solve do
  not fit in one free day, so a pipeline task takes two days or more.
- terminus-2 sends its history every turn. With `model_info.max_input_tokens` at 4,500 one request
  asked for 8,419 tokens and was refused, so it is now 4,000.
- Groq's JSON mode sometimes answers 400 "Failed to generate JSON"; the seed is rejected with that
  reason (seed-944), and a later run can try it again.
- A job stopped by the cap is not recorded. The seed waits, and `tugboat run --run <name>` resumes
  it the next day. The web app and REPORT.md say "waiting for the model rate limit".

Expect weaker results: open models with excerpts of click write worse specs, patches and tests than
Claude Opus 5.5 with whole modules, so more seeds go to repair or are rejected. The checks do not
change, and nothing docks unless G0 to G7 pass.

## Checks that do not trust any model

A task docks only when checks G0 to G7 pass, and they run in Docker without a model, except G6's
independent solve:

- G1 and G2: the empty agent scores 0.0, and the reference scores 1.0 three times with identical
  per-test results.
- G3: the test lists come from running the tests, not from any model's claim.
- G4: mechanical mutants of the patch and the model's plausible-wrong versions must fail; at least
  80% (`[gates] mutation_catch_share`) are caught.
- G5: breaking old code next to the change must score 0.0.
- G6: every requirement has a test, every test names its requirement, no patch code is in the
  statement, and a second model solves the task from the statement alone.
- G7: the feature's new names are absent from upstream main, and the task is far from every other.

## Hand-built work

The five hero tasks (`no-color-env`, `exception-notes`, `negative-numbers`, `option-separator`,
`help-sections`) were built by hand by the team, with help from Claude Code. They prove the task
format, the templates and the checks before the model stations ran. Each one's `task.toml` says so in
`generator`, and `evidence/click-cf19179/MANUAL_FIXES.md` lists them apart from pipeline-made tasks.
They pass the same checks as any other task. Tasks made by `tugboat run` carry
`generator = "tugboat ..."` and the models in their `task.toml`.

## Tools used to build Tugboat

The team wrote Tugboat's code, tests and documents with help from Claude Code (Claude Opus 5.5).
