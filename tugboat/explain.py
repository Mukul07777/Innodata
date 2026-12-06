"""Plain-language explanations: what Tugboat's words mean, and what each result says about one task.

The glossary is for a person who has not read the docs. check_sentence and status_sentence turn the
numbers the checks and the pipeline wrote into one sentence a person can read and trust.
"""

from __future__ import annotations

import re

# What a person types to run Tugboat from the repository folder.
COMMAND = "uv run python -m tugboat"
PROVIDERS = {"anthropic": "Claude", "groq": "Groq", "local": "a model on this machine (Ollama)"}

GLOSSARY = {
    "seed": "A real feature request from the library's GitHub page that Tugboat may turn into a task.",
    "spec": "The written task statement (instruction.md): what to build, the numbered rules it must follow and "
            "what is out of scope. Also called the statement. The hidden tests are written from it alone.",
    "statement": "The written task statement (instruction.md): what to build, the numbered rules it must follow "
                 "and what is out of scope.",
    "requirement": "One numbered rule in the statement (R1, R2, ...) that a test can check without a network "
                   "or a person.",
    "reference patch": "Tugboat's own working code change for the task. It proves the task can be solved; the "
                       "agent being tested never sees it.",
    "hidden tests": "The tests that score an agent's work. They are written without seeing the reference patch "
                    "and are kept out of the agent's sight.",
    "feature test": "A hidden test that fails on the old code and passes once the feature exists "
                    "(called fail_to_pass in the files). It checks the new behaviour.",
    "fail_to_pass": "A hidden test that fails on the old code and passes once the feature exists.",
    "guard test": "A test that passes before and after the change (called pass_to_pass in the files). It "
                  "makes sure old behaviour is not broken.",
    "pass_to_pass": "A test that passes before and after the change. It makes sure old behaviour is not broken.",
    "oracle": "The reference patch applied to the task, scored like an agent's work. It must score 1.0 "
              "(everything passes).",
    "nop agent": "An agent that changes nothing. It must score 0.0, which proves the tests really need the "
                 "feature.",
    "empty agent": "An agent that changes nothing. It must score 0.0, which proves the tests really need the "
                   "feature.",
    "mutant": "A small automatic change to the reference patch (flip a comparison, drop a line). A good set of "
              "tests notices it and loses reward.",
    "sabotage": "A deliberate break of old code next to the change. The tests must notice it, and the score "
                "drops to 0.0.",
    "G0": "Lint: the task's files are well formed, by Harbor's own checker.",
    "G1": "Empty agent: an agent that changes nothing scores 0.0, so the tests fail without the feature.",
    "G2": "Reference: the reference patch scores 1.0 every time it is run, with the same results each time.",
    "G3": "Sorting: every test is placed as a feature test (fails before, passes after) or a guard test "
          "(passes both times).",
    "G4": "Mutants: small wrong versions of the patch must lose reward, so the tests are not too forgiving.",
    "G5": "Sabotage: breaking old code next to the change must score 0.0, so the guard tests really guard.",
    "G6": "Fairness: every requirement has a test, the statement does not leak the answer, and a second "
          "model can solve the task from the statement alone.",
    "G7": "Newness: the feature is not already in the library upstream, and no other task is the same task.",
    "reward": "The score of one attempt, from 0.0 to 1.0. It is 1.0 only when every hidden test passes.",
    "base commit": "The exact version of the library every task starts from, so results can be repeated.",
    "Harbor": "The open-source framework that runs a task in a container and scores an agent's work. "
              "Tugboat's tasks are Harbor tasks.",
    "docked": "Finished and written into the tasks folder, with its evidence. A docked task has passed its checks.",
    "rate limit": "The model provider only lets an account use so much per minute and per day. When the daily "
                  "cap is reached, Tugboat pauses and the same run continues later.",
    "daily cap": "The most tokens the model provider lets an account use in a day. Tugboat pauses the run when "
                 "it is reached; run it again later and it resumes.",
    "agentless": "A way of writing the patch with one model answer per attempt (a list of edits) instead of an "
                 "agent that works over many turns. It uses far fewer tokens.",
}

GATES = {
    "G0": "Lint", "G1": "Empty agent", "G2": "Reference", "G3": "Sorting", "G4": "Mutants", "G5": "Sabotage",
    "G6": "Fairness", "G7": "Newness",
}


def plural(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def check_sentence(code: str, detail: dict, passed: bool = True, pending: bool = False) -> str:
    """One plain sentence on what check `code` found for this task, with its numbers.

    `detail` is the dict the check wrote in gates.json. A failed or waiting check says so."""
    code = code.split()[0].upper()
    d = detail or {}
    if code == "G0":
        found = d.get("findings") or []
        if not found:
            return "Harbor's checker found no problems in the task's files."
        return f"Harbor's checker found {plural(len(found), 'problem')} in the task's files: {found[0]}."
    if code == "G1":
        reward = d.get("reward")
        if passed:
            return (f"An agent that changes nothing scores {reward}, so the tests really do need the feature "
                    "and old behaviour is intact.")
        return (f"An agent that changes nothing scored {reward}, not 0.0: "
                f"{plural(len(d.get('fail_to_pass_not_failing') or []), 'feature test')} did not fail "
                f"without the feature and {plural(len(d.get('pass_to_pass_not_passing') or []), 'old test')} "
                "did not pass.")
    if code == "G2":
        rewards = d.get("rewards") or []
        same = d.get("identical_per_test_results", True)
        if passed:
            return (f"The reference patch scored 1.0 in all {len(rewards)} runs with the same test results "
                    "each time, so the tests are steady.")
        return (f"The reference patch scored {rewards} over {len(rewards)} runs"
                + ("" if same else ", and test results differed between runs") + ": it should be 1.0 every time.")
    if code == "G3":
        f2p, p2p = d.get("fail_to_pass", 0), d.get("pass_to_pass", 0)
        base = (f"{plural(f2p, 'feature test')} fail before the change and pass after it; "
                f"{plural(p2p, 'guard test')} pass both before and after.")
        problems = d.get("problems") or []
        if passed:
            return base
        extra = f" {plural(len(problems), 'test')} behaved oddly." if problems else ""
        return base + extra + (" There is no feature test, so nothing checks the new behaviour." if not f2p else "")
    if code == "G4":
        caught = d.get("caught", "?")
        share = d.get("share")
        pct = f" ({share:.0%})" if isinstance(share, (int, float)) else ""
        wrong = d.get("plausible_wrong")
        tail = f" Of the near-right versions a model wrote, {wrong} were caught." if wrong else ""
        if passed:
            return f"Small wrong versions of the patch were tried: {caught} lost reward{pct}, so the tests notice mistakes.{tail}"
        need = d.get("need")
        return (f"Small wrong versions of the patch were tried: only {caught} lost reward{pct}"
                + (f", and {need:.0%} are needed" if isinstance(need, (int, float)) else "") + f".{tail}")
    if code == "G5":
        caught = d.get("caught", "?")
        if passed:
            return f"Deliberate breaks of old code next to the change were tried: {caught} scored 0.0, so the guard tests guard."
        return f"Deliberate breaks of old code next to the change were tried: only {caught} scored 0.0."
    if code == "G6":
        reqs = d.get("requirements", 0)
        untested = d.get("untested") or []
        untraced = d.get("untraced_tests") or []
        leaked = d.get("leaked_lines", 0)
        solve = d.get("solve")
        parts = [f"{plural(reqs, 'requirement')} " + ("each have a test" if not untested else
                                                      f"of which {len(untested)} have no test ({', '.join(untested)})")]
        if untraced:
            parts.append(f"{plural(len(untraced), 'test')} point at no requirement")
        parts.append("the statement leaks no code" if not leaked else f"{plural(leaked, 'line')} of the answer "
                                                                       "appear in the statement")
        text = "; ".join(parts) + "."
        if pending or solve == "waiting":
            return text + " A second model's blind attempt is still waiting (" + (
                d.get("pending") or "it needs a model") + ")."
        if solve == 1.0:
            return text + " A second model solved it from the statement alone (reward 1.0)."
        if isinstance(solve, (int, float)):
            return text + f" A second model, reading only the statement, scored {solve} instead of 1.0."
        return text
    if code == "G7":
        found = d.get("found_upstream") or {}
        near = d.get("nearest") or {}
        names = d.get("new_names") or []
        if found:
            return f"Already in the library upstream: {', '.join(found)}, so this is not a new feature."
        text = ("Nothing like this exists upstream"
                + (f" (new names: {', '.join(names[:3])})" if names else "") + ".")
        if near.get("task"):
            text += (f" The closest other task is {near['task']} at distance {near.get('distance')} "
                     "(the farther from 0, the more different)" + ("; it looks like a rewording." if near.get("reworded")
                                                                    else "."))
        return text
    return f"{code} {'passed' if passed else 'waiting' if pending else 'failed'}."


def wait_seconds(reason: str) -> int | None:
    """Seconds until a rate limit frees up, from the reason text a waiting seed carries, if it says."""
    m = re.search(r"frees up in about (\d+) s", reason or "")
    return int(m.group(1)) if m else None


def duration(seconds: int) -> str:
    if seconds < 90:
        return f"{seconds} seconds"
    if seconds < 5400:
        return f"{round(seconds / 60)} minutes"
    return f"{seconds / 3600:.1f} hours"


def status_sentence(row: dict, since: float | None = None) -> str:
    """One plain sentence on what became of a seed: `row` is a pipeline outcome; `since`, when given,
    is when it was written, so a wait is told as the time left now rather than the wait at the time."""
    who = row.get("task") or row.get("seed") or "this seed"
    status, reason = row.get("status", ""), (row.get("reason") or "").strip()
    if status == "docked":
        left = row.get("waiting") or []
        return (f"{who} is finished and in the tasks folder"
                + (f"; still to run when possible: {', '.join(left)}." if left else ", every check passed."))
    if status == "rebuilt":
        return f"{who} was rebuilt and re-checked from the run log" + (
            ", identical to the docked task." if row.get("identical") else ".")
    if status == "review":
        item = reason.rsplit("tugboat review ", 1)[-1].strip() if "tugboat review " in reason else ""
        return (f"{who} is waiting for your decision: {COMMAND} review {item}" if item
                else f"{who} is waiting for your decision.")
    if status == "rejected":
        return f"{who} was set aside: {reason or 'no reason recorded'}."
    if status == "waiting":
        secs = wait_seconds(reason)
        if secs is not None and since is not None:
            import time
            secs = max(0, int(since + secs - time.time()))
        if "limit" in reason.lower() or secs is not None:
            return (f"{who} is paused because the model provider's usage limit is reached"
                    + (f"; it frees up in about {duration(secs)}" if secs else "; it may have freed up already")
                    + ". Run the same run again to continue.")
        if "API_KEY" in reason or "key" in reason.lower():
            return f"{who} is waiting for a model API key in the .env file."
        return f"{who} is waiting: {reason}"
    if status == "error":
        return f"{who} hit an unexpected problem and was stopped: {reason}"
    return f"{who}: {status} {reason}".strip()
