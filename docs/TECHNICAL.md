# How Tugboat works

Tugboat turns real feature requests for [click](https://github.com/pallets/click) into coding tasks
for AI agents, in [Harbor](https://pypi.org/project/harbor/) 0.25 format, and proves each one with
eight checks before it ships. This page covers the design, the reasons behind it, the assumptions,
and what Tugboat reuses. [MODELS.md](MODELS.md) covers the models; [VALIDATION.md](VALIDATION.md)
covers how a task is proven.

## The task format

Every task is a folder in `tasks/click-cf19179/`, built on click 8.5.1 (commit `cf19179`):

```
<task>/
  task.toml                 Harbor settings, plus metadata: base commit, licence, the upstream
                            request, the part of click, the kind of change, the generator, a canary
  instruction.md            what the agent reads: rules R1..Rn, the public interface, examples
  environment/Dockerfile    click at the base commit only: image pinned by digest, no git remote
  solution/solve.sh         the oracle: applies solution/solution.patch
  tests/test.sh             the verifier: applies the agent's diff to a clean copy and scores it
  tests/feature/            hidden tests of the new behaviour (fail before, pass after)
  tests/guard/              hidden tests of old behaviour next to the change (pass before and after)
  tests/regression/         click's own test suite, restored unchanged before scoring
  tests/fail_to_pass.json   written by check G3 from real runs, never by hand or by a model
  tests/pass_to_pass.json   the same: every guard test and every click test
  tests/harness/            pytest plugin that records each test's outcome, and the scorer
```

The verifier runs apart from the agent (`environment_mode = "separate"`). When the agent finishes,
a collect hook saves its changes as one diff against the base commit; the verifier applies that
diff to a fresh copy of click, puts click's own tests back unchanged, adds the hidden tests and runs
pytest. The reward is 0.0 if any pass_to_pass test fails, and otherwise the share of fail_to_pass
tests that pass. An agent cannot pass by editing tests, and partial work earns partial credit only
when it breaks nothing.

## The pipeline

```
 click's open issues          Seed Miner            seed triage               Spec Writer  <->  ambiguity critic
 (saved snapshot)      --->   sort, part guess  --> testable? exploit-free? --> spec.json and instruction.md
 + capability miner           open-PR hints         (model)                     rules R1..Rn, typed
                                                                                        |
                                    +---------------------------------------------------+
                                    |                                                   |
                                    v                                                   v
                          Builder: Harbor's claude-code                     Test Writer: blind to the patch
                          in the task image; writes the                     feature tests and guard tests,
                          reference patch; never sees tests                 each tagged with its rule
                                    |                                                   |
                                    +-------------------------+-------------------------+
                                                              v
                                                   Packager: the task folder
                                                              v
                                          checks G0 to G7 in Docker, networking off
                                              |                              |
                                           all pass                        a check fails
                                              v                              v
                                            dock              triage judge decides which side is wrong;
                                                              at most two repairs, else reject with reason
```

| Station | What it does | Code |
| --- | --- | --- |
| Cartographer | Runs click's full test suite in the task image (the census), maps its code, records which tests run each function | `tugboat/chart/` |
| Seed Miner | A saved snapshot of click's open issues, sorted into candidates with a guess at the part of click | `tugboat/seeds/` |
| Seed triage, capability miner | The model keeps feature requests that are testable and exploit-free, and proposes more from click's code | `tugboat/agents/triage.py` |
| Spec Writer, ambiguity critic | A structured spec, reviewed until the critic finds no ambiguity (two revisions at most), rendered to `instruction.md` by code | `tugboat/agents/spec.py` |
| Builder | On Claude, Harbor's claude-code agent writes the reference patch inside the task image, with web search off; the patch is harvested and trimmed to `src/`. On Groq it is agentless: one answer of search/replace edits per attempt, applied to the base commit here and checked against click's own tests by Harbor's oracle agent, with only the failures sent back (`build_mode`) | `tugboat/agents/builder.py`, `tugboat/agents/agentless.py` |
| Test Writer | Hidden tests from the statement and click's source alone; checked for syntax, imports, duplicate names and rule tags | `tugboat/agents/testwriter.py` |
| Triage judge | Reads the statement, the failing tests and their output, and decides who is wrong; its advice to the Test Writer is in words only | `tugboat/agents/judge.py` |
| Packager | Templates for all five parts of a task | `tugboat/dock/` |
| Checks G0 to G7 | Docking decisions, in Docker, from measured results | `tugboat/gates/` |
| Pipeline | Stations in order, the repair loop, resume and replay | `tugboat/pipeline.py` |
| Run log | Every step, check, model call, agent trial and dollar | `tugboat/ledger.py`, `tugboat/model.py` |
| Providers | Claude through the Anthropic SDK, or open models through Groq's API, chosen by the keys in `.env` | `tugboat/model.py`, `tugboat/groq.py` |
| Sea trials | Real agents attempt every task: measured difficulty | `tugboat/trials.py` |
| Report | The validation matrix and the manual-fix log, made from the evidence | `tugboat/report.py` |
| Web app | Dashboard, tasks, checks, agent tests, costs, live run feed | `tugboat-ui/`, `tugboat/serve.py`, `tugboat/export.py` |

### The repair loop

A failed check never docks a task, and it never silently drops one either:

| Failure | What happens |
| --- | --- |
| G0 package or G7 newness | Reject: a broken package or an existing feature cannot be repaired |
| G3: a feature test fails with the reference, or the reference breaks an old test | The triage judge decides: revise the tests (advice in words), rebuild the patch, or reject an ambiguous statement |
| G4 or G5: a mutant or a sabotage survives | The judge describes, in behaviour terms, the input that tells right from wrong; the Test Writer adds that test |
| G6: a rule without a test, or a test without a rule | The Test Writer revises |
| G6: the independent solver fails | The judge decides: the statement is unclear (reject), a test is over-specific (revise), or the solver simply erred (keep the task, with the triage on record in `triage.json`) |

After two repairs the candidate is rejected with its reason, and rejections ship in the report.

## Design decisions

The full log with dates is in `tugboat-docs/progress.txt`, section 8. The ones that shape the
system:

- **Build forward, never backward.** Every task adds a feature click lacks at the base commit and on
  upstream main. Removing a feature and asking for it back gives tasks a model may remember; a
  feature that does not exist yet cannot be recalled. G7 checks it on every run.
- **Start from real requests.** Seeds are open click issues that users asked for. Issue text is
  wrapped in tags and treated as data, never as instructions.
- **Two keys: blind build, blind tests.** The Builder never sees the tests and the Test Writer
  never sees the patch, so the reference and the tests are two independent readings of one
  statement. When they disagree, a judge decides which side is wrong. The judge's advice to the
  Test Writer is in words only, so the Test Writer stays blind to the patch.
- **Validity is measured, not voted.** No model decides whether a task docks. The checks run the
  tests: an empty agent scores 0.0, the reference 1.0 three times with identical per-test results,
  and the test lists come from those runs. Agent trials only measure difficulty.
- **Attack the tests before shipping them.** G4 mutates the lines the reference adds and asks for
  model-written plausible-wrong versions; G5 breaks old code next to the change. A survivor becomes
  a new test, the way Meta's ACH system turns mutants into tests.
- **One run log decides everything.** Every model call and every agent trial goes through the run
  log, keyed by its request or by a digest of the task folder. A crashed run resumes where it
  stopped, and `tugboat replay` rebuilds a whole run with no API key, then compares every task byte
  for byte.
- **Harbor everywhere.** Harbor 0.25.0 runs inside a runner image, so the same commands work on
  Windows, Linux and macOS. The Builder is one of Harbor's own agents (claude-code on Claude,
  terminus-2 on Groq) in the task image, so the reference patch is written in the same sandbox an
  agent under test gets.
- **Settings, not constants.** Every number and name the stations and checks use comes from
  `tugboat.toml` (see "Settings" below), and a test fails if a prompt names the library itself.
- **Structured specs.** The Spec Writer returns JSON (schema-checked), and code renders
  `instruction.md`. Every statement has the same shape, requirements are numbered for G6's trace,
  and each requirement's type (core, precedence, error text, edge case, interaction,
  compatibility) feeds the sea-trial analysis of what agents miss.
- **Standard library where it runs in a task image.** The mutator, the coverage tracer and the
  scorer use only Python's standard library, so they run inside every task image with networking
  off. The web app's data server is `http.server`, so it runs on locked-down laptops.

## Settings

Everything Tugboat knows about the repository, the models and its limits is in `tugboat.toml`; the
code reads it and keeps no copy of it. `tests/test_config.py` checks that the stations, the checks
and the task image take their values from it, and that no prompt names the library itself.

| Section | What it sets |
| --- | --- |
| `[repo]` | The repository, release and base commit; its package, source and documentation folders; where it sits in the task image; what a hidden test imports and how it drives a command; the issues API |
| `[parts]` | The parts of the library a task can change: the modules an agent reads for each, the issue labels that point at it, its title in the web app |
| `[seeds]` | Issue labels that drop an issue in the first sort, and how many pages of issues to fetch |
| `[paths]` | Where tasks, evidence, Harbor jobs and run logs go |
| `[image]`, `[dock]`, `[harbor]` | The pinned base image, pytest's version and the Debian packages the tests need; the canary string; Harbor's version and the runner image |
| `[gates]` | Every check's threshold: reference runs, the shards for G4 and G5, mutants and sabotages per changed file, the hang limit, the share of mutants that must lose reward, the leak length, the novelty distance, the rewording limits, the fingerprint weights |
| `[triage]`, `[tests]`, `[prompts]` | Triage batches and the capability miner; the modules a hidden test may import; how much of each thing a prompt carries |
| `[pipeline]` | Seeds worked on side by side, oversampling, spec revisions, build and check repairs |
| `[models]`, `[groq]` | The provider; the model for each role (generator, solver, triage); the Harbor agent and its options; effort and token caps; Groq's plan limits, retries and waits |
| `[trials]` | The agent and model configurations for sea trials, and the difficulty thresholds |
| `[targets]`, `[budget]`, `[prices]` | Task targets, the budget, and the prices the cost meter uses |
| `[ui]` | The ports of the data server and of Vite's dev server |

Pointing Tugboat at another Python library means editing this file, plus the pytest settings the
verifier uses (`tugboat/dock/templates/tests/harness/pytest.ini`, copied from click's own
`pyproject.toml`).

## Variation strategy

A useful benchmark needs tasks that differ in behaviour, rules and interactions, not in wording.

1. **A taxonomy.** Each task has a part of click (parser, types, help, errors, terminal output,
   prompts, shell completion, testing, context) and a kind of change (new capability, new rule on
   old behaviour, new interaction, opt-in change). Each requirement has a type.
2. **Spread when picking seeds.** Seeds are taken round-robin across parts, the most-wanted issue
   first, and no part may take more than 20% of a run (`[triage] max_share`).
3. **A fingerprint per task.** Part (weight 0.25), kind (0.25), the functions the patch touches
   (0.3) and the outputs the tests check: stdout, stderr, exit code, exceptions, files, environment
   or terminal (0.2); the weights are `[gates] fingerprint_weights`.
   G7 requires a distance of at least 0.35 (`[gates] novelty_distance`) to every docked task, and
   flags instructions that are rewordings of another task's (`[gates] rewording`).

The five hero tasks fill five parts and four kinds:

| Task | Request | Part | Kind | What it changes |
| --- | --- | --- | --- | --- |
| no-color-env | [click#3022](https://github.com/pallets/click/issues/3022) | terminal output | new rule on old behaviour | `NO_COLOR` and `FORCE_COLOR` decide whether `echo()` keeps colour codes |
| exception-notes | [click#2740](https://github.com/pallets/click/issues/2740) | errors | new interaction | Notes added with `add_note()` print under click's error messages |
| negative-numbers | [click#2676](https://github.com/pallets/click/issues/2676) | parser | opt-in change | A command can read `-5` or `-0.5` as an argument instead of an unknown option |
| option-separator | [click#2771](https://github.com/pallets/click/issues/2771) | types | new capability | `--tags a,b,c` splits into several values, each converted by the option's type |
| help-sections | [click#373](https://github.com/pallets/click/issues/373) | help | new capability | Options grouped under named headings in `--help` |

## Assumptions

- The judges run Harbor 0.25.x with Docker. The task image fetches click at the base commit from
  GitHub when it is built; after that, tests need no network (G4 and G5 prove it by running with
  networking off).
- click's own test suite, unchanged, is the regression suite. The census shows every one of its
  tests passes at the base commit in the task image, so any failure after a patch is the patch's.
- Hidden tests use click's public interface only: what a user of click could call or observe.
- A feature counts as new when the names it adds are absent from the base commit and from upstream
  main, and no other docked task is within distance 0.35 (`[gates] novelty_distance`) of it.
- Model prices are the list prices in `tugboat.toml`; the cost meter is only as right as they are.

## What Tugboat reuses

| Component | Version | Used for |
| --- | --- | --- |
| [Harbor](https://pypi.org/project/harbor/) | 0.25.0 | The task format, `harbor lint`, the `nop`, `oracle`, `claude-code` and `terminus-2` agents, running trials in Docker |
| [click](https://github.com/pallets/click) | 8.5.1, `cf19179` | The repository every task changes, and its test suite as the regression suite |
| pytest | 9.0.2 | Running tests in the task image (the version in click's own lock file) |
| Docker | Desktop or Engine | Every task image, every check, judge mode |
| Anthropic Python SDK | 2.x | Every Claude call outside Harbor's agents |
| Groq API (optional) | OpenAI-compatible chat completions | Open models for every station when the provider is Groq; called with Python's standard library |
| Typer | 0.12+ | The `tugboat` command |
| uv | any recent | Python environment and lock file |
| React, React Router, Vite | 19, 7, 8 | The web app |

Everything else, including the mutator, the coverage tracer, the scorer, the run log and the data
server, is Tugboat's own code on Python's standard library.

## Security

- Code from click and from agents runs only in containers: the task image for checks and trials,
  with networking off for G4 and G5.
- GitHub issue text reaches prompts inside `<request>` or `<issue>` tags, and every prompt that
  carries it says it is data.
- Every claude-code run has web search off, so no agent can look up an upstream fix.
- API keys live in `.env`, which git ignores; run logs stay in `runs/` until one is exported on
  purpose.
- Every task's `task.toml` carries a canary string, so training data that contains a task can be
  found.

## Known limits

- On Groq, real models have run triage (75 issues, 61 kept), the spec writer and critic, the
  judge on the five hero tasks, and the Builder's first agent turns. No pipeline-made task has
  docked yet: every agent job so far stopped at the free plan's daily token cap, and waits to
  resume. The blind test writer, the plausible-wrong versions and G6's solve have run only with a
  fake model in the tests.
- The five hero tasks were written by hand, with Claude Code's help, to prove the format and the
  checks; `MANUAL_FIXES.md` lists them apart from pipeline-made tasks.
- G5 sabotages only code the test suite actually runs, so old code without any test is not
  defended by it.
- On Groq's free plan each request must fit 8,000 tokens per minute, so the stations see excerpts
  of click rather than whole modules, and agent runs can hit the daily cap; expect fewer docked
  tasks per seed than on Claude. The checks are the same on both providers.
