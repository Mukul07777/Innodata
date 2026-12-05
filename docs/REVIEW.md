# Your review: where Tugboat stops and asks you

Tugboat does not decide everything alone. A run stops at four points and waits for you. Nothing past
a stop happens until you decide, and you can decide in the terminal or in the web app. This page says
what each stop shows, what to look for, and what each choice does.

## The four stops

| Stop | When | What you see | Your choices |
| --- | --- | --- | --- |
| **Seeds** (`run.seeds`) | Before anything is made | The real GitHub feature requests the run picked, each with the part of click it touches and why it was picked | Approve all, approve only some (untick the rest, or `--keep 473,742`), or reject |
| **Statement** (`<seed>.spec`) | After the task statement is written, before any code | The title, a summary, the numbered requirements R1..Rn, what is out of scope, and the interface | Approve, edit and approve, or reject. The terminal prompt edits the requirements; `--edit-file` and the web app can also change the title, summary, interface, examples and out-of-scope list |
| **Patch** (`<seed>.patch`) | After the reference solution is written and passes click's old tests | The change to click as a diff, and which old tests still pass | Approve, ask for it to be done again with advice (`redo`), or reject |
| **Dock** (`<seed>.dock`) | After every check has passed, before the task joins the finished tasks | The task's check results, its test counts and its folder | Approve or reject |

A rejection always asks for a reason, in a few words. It is kept in the run log and shown in the
report, so later you can see why a task was set aside.

## What to look for

- **Seeds.** Is the request a real feature someone could build and test, or a bug report, a
  question, or something that needs a network or a screen? Drop the ones that are not.
- **Statement.** Could a capable developer build the feature from this text alone, without guessing?
  Each requirement should say one thing that a test can check. A statement must never give away the
  answer's code.
- **Patch.** Does the change do what the statement asks, and only that? A redo with a sentence of
  advice ("keep the old default", "do not touch the parser") is often better than a rejection.
- **Dock.** Every check is already green here. This last look is for anything a check cannot judge,
  such as a task that is too easy or too much like one you already have.

## In the terminal

```sh
uv run python -m tugboat run --target 3       # the run goes until a stop, then says what needs you
uv run python -m tugboat status               # one plain sentence per seed, and the next command
uv run python -m tugboat review               # goes through what waits, oldest first, and asks you
uv run python -m tugboat run --run <name>     # carries on after your decisions
```

`tugboat review` shows each item and asks `[a]pprove, [r]eject, [e]dit the requirements, [d]o
again, [s]kip`, offering only the choices that stop allows. Skip leaves it for later. To decide
without the questions, for example from a script:

```sh
uv run python -m tugboat review run.seeds --approve --keep 473,742
uv run python -m tugboat review seed-473.spec --approve
uv run python -m tugboat review seed-944.spec --edit-file my-edits.json   # any of title, summary, interface, requirements, examples, out_of_scope
uv run python -m tugboat review seed-473.patch --redo "keep the old default when the flag is unset"
uv run python -m tugboat review seed-742.dock --reject "too close to an existing task"
```

Add `--continue` to any of them to carry on with the run straight away.

## In the web app

`uv run python -m tugboat ui` opens the web app. **Your review** in the top bar shows how many
decisions wait for you. Each card has the same content and choices as the terminal. Words such as
*oracle*, *mutation score* or *guard tests* have a small "?" next to them that explains them in one
sentence. After you decide, **Continue the run** starts the run again from the page, and the
Dashboard's **What needs you** panel says what is left: your decisions, or a wait for the model
provider's daily limit with the time it frees up.

The web app accepts decisions only from this computer (127.0.0.1). A static copy of the app with no
server behind it shows the review cards read-only.

## Turning the stops off

`tugboat.toml` `[review]` sets this up. `mode = "ask"` (the default) stops at every stop listed in
`stops`. Remove a stop from the list to skip it, or set `mode = "auto"` to let the run decide alone,
as the checks G0 to G7 and the judge would. `tugboat run --auto` does the same for one run.
`tugboat replay` is always automatic: it rebuilds a run from its log, decisions included.

## Where decisions are kept

Each stop is one file in `runs/<run>/review/<id>.json`: what you were shown and, once you decide,
your decision, the reason and the time. Each decision is also a step in the run log
(`runs/<run>/ledger.sqlite`), so a resumed or replayed run follows the decisions you made.
