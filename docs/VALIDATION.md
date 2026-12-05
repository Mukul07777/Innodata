# How every task is proven

A Tugboat task ships only when eight checks agree that its tests are right: they fail without the
feature, pass with it, protect click's old behaviour, are not flaky, cannot be fooled by almost-right
code, ask only for what the statement says, and test a feature that does not exist yet. This page
explains each check and how to verify it yourself. The numbers for every task are in
[`evidence/click-cf19179/REPORT.md`](../evidence/click-cf19179/REPORT.md), which `tugboat report`
builds from the evidence files, so it cannot drift from them.

## The scoring rule

Every run of every task, whether an agent's, the reference's or a mutant's, is scored by the
task's own `tests/test.sh` and `tests/harness/score.py`:

- The agent's changes arrive as one diff against the base commit (Harbor's collect hook writes it).
  The verifier runs in a fresh container (`environment_mode = "separate"`), applies the diff to a
  clean copy of click, and replaces click's test folder with the pristine copy in
  `tests/regression/`. An agent cannot pass by editing tests.
- pytest runs click's own tests plus the hidden feature and guard tests. A plugin records the
  outcome of every test.
- **Any pass_to_pass test that does not pass gives 0.0.** Otherwise the reward is the share of
  fail_to_pass tests that pass.

## The eight checks

| Check | What runs | Pass rule | Evidence |
| --- | --- | --- | --- |
| G0 package | `harbor lint` and a schema check of `task.toml` (40-character base commit, licence, all five parts) | No findings | `gates.json` |
| G1 empty agent | Harbor's `nop` agent | Reward 0.0; every fail_to_pass test fails and every pass_to_pass test passes | Harbor job folder |
| G2 reference | Harbor's `oracle` agent, three runs (`reference_runs`) side by side | 1.0 every time, with identical per-test results (no flaky test) | three job folders |
| G3 test lists | The per-test outcomes of G1 and G2 | fail_to_pass is exactly the tests that fail before and pass after; pass_to_pass is the tests that pass both times; any other pattern is a problem | `fail_to_pass.json`, `pass_to_pass.json` |
| G4 mutation | Up to 25 (`mutants_per_file`) small changes per changed file to the lines the reference adds (negated conditions, swapped comparisons and `and`/`or`, dropped statements and returns, flipped booleans, shifted numbers, changed strings, swapped blocks, an empty or unset environment value counted as set), plus the model's plausible-wrong versions | At least 80% (`mutation_catch_share`) lose reward | `mutation.json`, with every diff |
| G5 sabotage | Up to 15 (`sabotages_per_file`) breaks per changed file of old code next to the reference's changes, only on lines click's test suite runs (traced with `sys.monitoring`) | Every one scores 0.0 | `sabotage.json`, with every diff |
| G6 fairness | Requirement trace, leak check, and an independent solve by a second model from `instruction.md` alone | Every rule R1..Rn has a test; every test names its rules; no line of the patch (`leak_min_chars` or longer) is in the statement; the solve scores 1.0, or the triage judge finds the solver at fault | `trace.json`, `solve.json` |
| G7 newness | The names and the API the patch adds, searched on upstream main; a behaviour fingerprint compared with every other task | Nothing found upstream; distance at least 0.35 (`novelty_distance`) to every task; not a rewording (`rewording`) | `novelty.json`, `fingerprint.json` |

The names in brackets are settings in `tugboat.toml` `[gates]`; the numbers shown are the values every
task here was checked with.

How G4 and G5 stay honest:

- **Same harness.** Each mutant and sabotage is scored by the task's own `tests/test.sh` inside the
  task's image with networking off, which also proves the tests need no network.
- **Equivalent mutants are set aside.** A mutant is skipped when its program is identical to the
  reference: same syntax tree, ignoring docstrings and other statements that do nothing.
- **Comparison and boolean swaps touch code only, never text inside a string.**
- **A hang counts as a failure.** A mutant that makes a loop endless is stopped after 120 seconds
  (`hang_seconds`) and scores 0.0, as Harbor's verifier timeout would.

How G7 decides "new":

- **Names.** A name is new when click's source at the base commit never uses it. Prose in
  docstrings is not read. Plain lowercase words, which are often local variables, count as found
  only in upstream code, never in the docs' prose.
- **API.** Read with Python's `ast`, never run: classes, methods, their parameters (such as
  `Option.__init__(separator)`) and the attributes they set. Every entry the patch adds must be
  absent from every source file on upstream main.

## What the checks found on the hero tasks

The five hero tasks were built by hand to prove the format. Running them through the checks found
real gaps, in the tests and in the checks themselves. Each was fixed the way the pipeline repairs a
task (see `docs/TECHNICAL.md`, "The repair loop"):

- **exception-notes, G5.** Two sabotages that stop `ClickException.show()` defaulting to stderr
  scored 0.77, not 0.0. None of click's 2,400-odd tests checks where an error goes when
  `show()` gets no file. Two guard tests now pin it, and G5 catches 15 of 15.
- **help-sections and option-separator, G5.** A sabotage of the prompt text that `prompt=True`
  builds from an option's name (`--user-name` asks "User name") scored 1.0: no click test checks
  it. Each task now has a guard test for it.
- **option-separator, G4.** A mutant that drops `return ()` for `default=None` survived: the
  statement promised `()` for "no value at all", but no test gave `default=None`. R5 now names
  that case and a test pins it. The one survivor left swaps two checks that both raise
  `TypeError`, which the statement allows, so it changes nothing a solver is asked for.
- **negative-numbers, G4.** A mutant made click's option parser loop forever, and the check
  waited with it. The mutator now stops any run after 120 seconds and scores it 0.0.
- **negative-numbers, G5 and G4.** Four sabotages broke the defaults a parser gets when it is made
  without a context (options between arguments, unknown options refused), and two mutants did the
  same to the new `allow_negative_numbers` default. Click itself always passes a context, which
  overwrites them, and none of its tests parses without one, although `tests/test_parser.py`
  makes such a parser. Three guard tests now parse with one. The survivor left drops a bare type
  annotation, which does nothing when the program runs.
- **negative-numbers, G6.** The leak check found the patch's line `allow_negative_numbers = False`
  in the statement. It declared the public interface rather than giving the solution away, but
  the statement now says it in words, so the check can stay strict.
- **The mutator itself.** Mutants inside docstrings, and operator swaps inside error-message
  strings, counted as survivors although they change no behaviour. They are now set aside as
  equivalent.
- **G7 itself.** Words from docstrings (such as "listed" and "gives") were searched as new names
  and found in upstream's documentation prose. option-separator also adds no new name at all,
  since `separator` already appears in click. G7 now ignores docstrings, counts plain words only in
  code, and compares the API.

## Check it yourself

You need Docker. From the repository's folder:

```sh
docker compose run --rm judge                       # everything: the census, G0 to G7 on every task, the report
uv run python -m tugboat gates tasks/click-cf19179/help-sections    # one task, about 5 to 10 minutes
uv run python -m tugboat mutant tasks/click-cf19179/no-color-env s01 # replay one sabotage live
uv run python -m tugboat report                     # rebuild REPORT.md and MANUAL_FIXES.md from the evidence
```

Or one Harbor command at a time (the reward is in each trial's `verifier/reward.txt`):

```sh
python -m tugboat.harbor run -p tasks/click-cf19179/help-sections -a nop -o jobs -y            # must be 0.0
python -m tugboat.harbor run -p tasks/click-cf19179/help-sections -a oracle -k 3 -n 3 -o jobs -y # 1.0 three times
```

Each task's evidence folder, `evidence/click-cf19179/<task>/`, holds:

| File | What it holds |
| --- | --- |
| `gates.json` | Every check's verdict and numbers, the Harbor jobs and the run log they came from |
| `mutation.json` | Every G4 mutant: its diff, its reward, whether it was caught |
| `sabotage.json` | Every G5 sabotage: its diff and reward, and the coverage it was chosen from |
| `trace.json` | Each rule, the tests that name it, and the leak check |
| `solve.json` | The independent solve, or why it is waiting |
| `novelty.json`, `fingerprint.json` | What G7 searched on upstream main and found, and the distances to other tasks |

`evidence/click-cf19179/chart/census.json` proves click's own suite passes at the base commit in the
task image, so any later failure is the patch's.

## Not proven yet

- **G6's independent solve** waits for an API key (Claude, or Groq with `GROQ_API_KEY`). Until then
  every task shows G6 as "wait": its trace and leak check pass, but no second model has solved it.
- **Agent trials** (`tugboat trials`) have not run, so no task has a measured difficulty yet.
