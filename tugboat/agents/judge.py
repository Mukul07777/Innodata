"""The triage judge, and the model-written wrong versions for G4.

Judge: when the blind tests and the blind patch disagree (a feature test fails with the reference,
or a guard test breaks), the judge reads the statement, the failing tests, their output and the
patch, and decides which side is wrong. Its advice to the test writer is in words only, so the test
writer stays blind to the patch.

Gaps: when mutants survive G4 or sabotages survive G5, the judge describes, in behaviour terms, which
input would tell the right code from the wrong one, so the test writer can add that test.

Wrong versions: the generator writes plausible but wrong implementations, the kind of mistake an
agent makes (a missed precedence, an off-by-one, an empty value treated as set). G4 scores them like
any mutant: the tests must catch each one.
"""

from __future__ import annotations

from tugboat.agents.context import repo_context
from tugboat.model import Model, model_id, system_blocks

VERDICT_SCHEMA = {
    "type": "object",
    "properties": {
        "side": {"type": "string", "enum": ["tests", "patch", "both", "statement"]},
        "explanation": {"type": "string"},
        "advice_for_tests": {"type": "string"},
        "advice_for_patch": {"type": "string"},
    },
    "required": ["side", "explanation", "advice_for_tests", "advice_for_patch"],
    "additionalProperties": False,
}

SOLVE_SCHEMA = {
    "type": "object",
    "properties": {
        "side": {"type": "string", "enum": ["statement", "tests", "solver"]},
        "explanation": {"type": "string"},
        "advice_for_tests": {"type": "string"},
    },
    "required": ["side", "explanation", "advice_for_tests"],
    "additionalProperties": False,
}

GAPS_SCHEMA = {
    "type": "object",
    "properties": {"gaps": {"type": "array", "items": {
        "type": "object",
        "properties": {"requirement": {"type": "string"}, "behaviour": {"type": "string"},
                       "kind": {"type": "string", "enum": ["feature", "guard"]}},
        "required": ["requirement", "behaviour", "kind"], "additionalProperties": False}}},
    "required": ["gaps"],
    "additionalProperties": False,
}

WRONG_SCHEMA = {
    "type": "object",
    "properties": {"versions": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "mistake": {"type": "string"},
            "requirement": {"type": "string"},
            "edits": {"type": "array", "items": {
                "type": "object",
                "properties": {"file": {"type": "string"}, "find": {"type": "string"},
                               "replace": {"type": "string"}},
                "required": ["file", "find", "replace"], "additionalProperties": False}},
        },
        "required": ["mistake", "requirement", "edits"], "additionalProperties": False}}},
    "required": ["versions"],
    "additionalProperties": False,
}

JUDGE = """You are the triage judge of Tugboat. A task statement was implemented by one agent and
tested by another, and neither saw the other's work. Now they disagree. Read the statement as the
only authority and decide who is wrong:
- "tests" when a test checks something the statement does not fix, or checks it wrongly;
- "patch" when the implementation breaks a requirement or old behaviour;
- "both" when each side has a fault;
- "statement" when the statement itself is ambiguous or contradicts itself, so neither side can be
  blamed.
advice_for_tests must describe the needed change in words only. Never quote, paraphrase or hint at
the implementation's code, names or structure in it: the test writer must stay blind to the patch.
advice_for_patch may be specific. Leave the advice for a side that is right as ""."""

SOLVE = """You are the triage judge of Tugboat. A second AI agent solved a task from its statement
alone, never seeing the tests, and some hidden tests failed. Decide why:
- "statement" when the statement leaves out or blurs a rule those tests check, so a careful
  engineer could not have known it;
- "tests" when a test checks something the statement does not require, or is over-specific (exact
  wording, ordering or formatting the statement does not fix);
- "solver" when the statement and the tests are clear and the agent simply made a mistake. That
  is a finding about the agent, and the task stays.
advice_for_tests describes, in words only, how to fix the tests when the side is "tests", else "".
Never quote, paraphrase or hint at the reference implementation in it."""

GAPS = """You are the triage judge of Tugboat. Some wrong versions of a task's reference solution
still pass every hidden test. For each, describe a behaviour the statement requires that tells the
right code from the wrong one: the input, and what the right code does with it. Describe behaviour
only, through the public interface; never mention the implementation's code, names or structure.
kind is "guard" when the gap is old behaviour that must not change, else "feature". Give one gap per
distinct behaviour, and name the requirement it belongs to."""

WRONG = """You are an adversary for Tugboat's mutation check. Given a task statement and its correct
reference implementation, write plausible wrong implementations: the mistakes a capable engineer or
an AI agent would really make, each breaking exactly one requirement while looking right. Examples:
a missed precedence rule, an empty value treated as set, an off-by-one, a forgotten interaction with
an existing option, a default applied in the wrong place.

Each version is a list of edits to the files as they are AFTER the reference patch: find is an exact,
unique piece of that file (copy it character for character, with enough lines to be unique), and
replace is what it becomes. Keep the code valid Python. Do not touch tests."""


def gen_model() -> str:
    return model_id("generator")


def verdict(model: Model, task: str, spec: dict, instruction: str, patch: str, failing: dict[str, str],
            tests: dict[str, str]) -> dict:
    """failing: {test id: short failure output}; tests: {file: source} of the tests involved."""
    shown = "\n\n".join(f"<file name=\"{n}\">\n{s}</file>" for n, s in tests.items())
    fails = "\n\n".join(f"<failure test=\"{t}\">\n{out[-3000:]}\n</failure>" for t, out in failing.items())
    prompt = (f"<statement>\n{instruction}</statement>\n\n<patch>\n{patch}</patch>\n\n<tests>\n{shown}\n</tests>"
              f"\n\nThese tests fail with the patch applied:\n{fails}\n\nWho is wrong?")
    return model.json(task, "judge", gen_model(), system_blocks(repo_context(spec["surface"]), JUDGE), prompt,
                      VERDICT_SCHEMA)


def solve_verdict(model: Model, task: str, spec: dict, instruction: str, failed: list[str],
                  tests: dict[str, str]) -> dict:
    """Why an independent solver failed: the statement, the tests, or the solver itself."""
    shown = "\n\n".join(f"<file name=\"{n}\">\n{s}</file>" for n, s in tests.items())
    names = "\n".join(f"- {f}" for f in failed)
    prompt = (f"<statement>\n{instruction}</statement>\n\n<tests>\n{shown}\n</tests>\n\n"
              f"The independent solver's change failed these tests:\n{names}\n\nWhy?")
    return model.json(task, "solve triage", gen_model(), system_blocks(repo_context(spec["surface"]), SOLVE),
                      prompt, SOLVE_SCHEMA)


def gaps(model: Model, task: str, spec: dict, instruction: str, patch: str, survivors: list[dict]) -> list[dict]:
    """survivors: [{"id", "operator", "change"}], the diffs that still pass every test."""
    shown = "\n\n".join(f"<wrong_version id=\"{s['id']}\" kind=\"{s.get('operator', '')}\">\n{s.get('change', '')}"
                        "\n</wrong_version>" for s in survivors)
    prompt = (f"<statement>\n{instruction}</statement>\n\n<reference_patch>\n{patch}</reference_patch>\n\n"
              f"These changes to the reference still pass every test:\n{shown}\n\nDescribe the gaps.")
    return model.json(task, "gaps", gen_model(), system_blocks(repo_context(spec["surface"]), GAPS), prompt,
                      GAPS_SCHEMA)["gaps"]


def wrong_versions(model: Model, task: str, spec: dict, instruction: str, patch: str, patched: dict[str, str],
                   count: int = 6) -> list[dict]:
    """patched: {path: file text after the reference patch} for every file the patch touches."""
    files = "\n\n".join(f"<file path=\"{p}\">\n{t}</file>" for p, t in patched.items())
    prompt = (f"<statement>\n{instruction}</statement>\n\n<reference_patch>\n{patch}</reference_patch>\n\n"
              f"The touched files after the patch:\n{files}\n\nWrite {count} wrong versions, each breaking a "
              "different requirement where you can.")
    out = model.json(task, "wrong versions", gen_model(), system_blocks(repo_context(spec["surface"]), WRONG),
                     prompt, WRONG_SCHEMA)["versions"]
    good = []
    for v in out:
        texts = dict(patched)
        ok = bool(v["edits"])
        for e in v["edits"]:
            t = texts.get(e["file"])
            if t is None or t.count(e["find"]) != 1 or e["find"] == e["replace"]:
                ok = False
                break
            texts[e["file"]] = t.replace(e["find"], e["replace"])
        if ok:
            good.append(v)
    return good
