"""The pipeline's control flow end to end with a fake model, a fake builder and fake checks:
spec -> build -> blind tests -> wrong versions -> checks -> repair -> checks -> dock, then resume and replay
with no new model calls."""

import json
from dataclasses import dataclass

import pytest

from tugboat import pipeline
from tugboat.agents import builder, judge, spec as spec_writer, testwriter
from tugboat.ledger import Ledger
from tugboat.model import Model

from test_agents import GOOD_FEATURE, GOOD_GUARD, PRICES, SPEC, Fake

PATCH = ("diff --git a/src/click/exceptions.py b/src/click/exceptions.py\n--- a/src/click/exceptions.py\n"
         "+++ b/src/click/exceptions.py\n@@ -1 +1,2 @@\n a = 1\n+b = 2\n")
TESTS = {"feature_tests": [{"file": "test_tugboat_exception_notes_feature.py", "source": GOOD_FEATURE}],
         "guard_tests": [{"file": "test_tugboat_exception_notes_guard.py", "source": GOOD_GUARD}], "notes": ""}
MORE = {**TESTS, "feature_tests": [{"file": "test_tugboat_exception_notes_feature.py",
                                     "source": GOOD_FEATURE + '\n\ndef test_order():\n    """R1: notes keep order."""\n'}]}
WRONG = {"versions": [{"mistake": "drops the note", "requirement": "R1",
                       "edits": [{"file": "src/click/exceptions.py", "find": "b = 2", "replace": "b = 3"}]}]}
GAPS = {"gaps": [{"requirement": "R1", "behaviour": "two notes print in the order added", "kind": "feature"}]}


@dataclass
class G:
    gate: str
    passed: bool
    detail: dict
    pending: bool = False


def answers():
    return [SPEC, {"clear": True, "issues": []}, TESTS, WRONG, GAPS, MORE]


@pytest.fixture
def world(tmp_path, monkeypatch):
    for mod in (spec_writer, testwriter, judge):
        monkeypatch.setattr(mod, "repo_context", lambda part, *a: "")
    monkeypatch.setattr(spec_writer, "example_task", lambda: {})
    monkeypatch.setattr(testwriter, "example_task", lambda: {})
    built = []

    def fake_build(recorder, ts, drafts, jobs, cache, repairs=2, say=print):
        built.append(ts.name)
        return {"ok": True, "patch": PATCH, "attempts": [{"attempt": 0, "reward": 1.0}]}

    monkeypatch.setattr(builder, "build", fake_build)
    monkeypatch.setattr(pipeline, "patched_files", lambda patch, cache: {"src/click/exceptions.py": "a = 1\nb = 2\n"})
    checked = []

    def fake_check(task, jobs, ev, runs, write=False, say=print, shards=4, ledger=None, wrong=None, solver=None,
                   tasks_dir=None, **kw):
        n = len([f for f in (task / "tests" / "feature").glob("*.py")
                 for _ in [0] if "test_order" in f.read_text(encoding="utf-8")])
        checked.append({"wrong": len(wrong or []), "has_order_test": bool(n)})
        ev.mkdir(parents=True, exist_ok=True)
        good = bool(n)
        gates = [G(f"G{i} x", True, {}) for i in range(4)]
        gates.append(G("G4 mutation", good, {"caught": "1 of 2" if not good else "2 of 2"}))
        gates += [G("G5 sabotage", True, {}), G("G6 fairness", False, {}, pending=True), G("G7 newness", True, {})]
        (ev / "mutation.json").write_text(json.dumps({"mutants": [
            {"id": "w01", "operator": "plausible-wrong", "mistake": "drops the note", "caught": good}]}))
        (ev / "gates.json").write_text(json.dumps({"jobs": ["j-g1", "j-g2"]}))
        return gates

    monkeypatch.setattr(pipeline.checks, "check", fake_check)
    return {"tmp": tmp_path, "built": built, "checked": checked}


def make(world, ledger, docking=True):
    tmp = world["tmp"]
    return pipeline.Pipeline(ledger, Model(ledger, send=getattr(ledger, "fake", Fake())), tmp / ledger.run / "work", tmp / "tasks",
                             tmp / "evidence", tmp / "jobs", None, docking=docking, say=lambda m: None)


SEED = {"number": 2740, "title": "Display exception notes", "url": "https://github.com/pallets/click/issues/2740",
        "part": "errors", "body": "Python 3.11 added notes."}


def test_a_seed_is_repaired_once_and_docked_then_resumes_and_replays_for_free(world):
    tmp = world["tmp"]
    with Ledger(tmp / "run1", "run1", prices=PRICES) as led:
        led.fake = Fake(*answers())
        out = make(world, led).one(SEED)
        assert out["status"] == "docked", out
        assert led.fake.answers == []  # every queued answer was used, in order
        task = tmp / "tasks" / "exception-notes"
        assert (task / "instruction.md").read_text(encoding="utf-8").startswith("# Show exception notes")
        assert "test_order" in (task / "tests" / "feature" / "test_tugboat_exception_notes_feature.py").read_text()
        assert (task / "solution" / "solution.patch").read_text() == PATCH
        assert json.loads((tmp / "evidence" / "exception-notes" / "spec.json").read_text())["name"] == "exception-notes"
        assert world["checked"] == [{"wrong": 1, "has_order_test": False}, {"wrong": 1, "has_order_test": True}]
        repair = led.step_result("exception-notes", "repair 1")
        assert repair["action"] == "revise the tests"
        assert "two notes print in the order added" in repair["notes"][0]
        assert out["waiting"] == ["G6 fairness"]
        digest = out["digest"]

        led.fake = Fake()  # resume: nothing left to ask, nothing rebuilt
        again = make(world, led).one(SEED)
        assert again["status"] == "docked" and again["digest"] == digest
        assert world["built"] == ["exception-notes"]

    with Ledger(tmp / "run2", "run2", replay_from=tmp / "run1" / "ledger.sqlite", prices=PRICES) as rep:
        rep.fake = Fake()
        out = make(world, rep, docking=False).one(SEED)
        assert out["status"] == "rebuilt" and out["digest"] == digest
        assert rep.spent() == 0


def test_an_infeasible_spec_is_rejected_with_its_reason(world):
    with Ledger(world["tmp"] / "r", "r", prices=PRICES) as led:
        led.fake = Fake({**SPEC, "feasible": False, "infeasible_reason": "this is a bug report"})
        out = make(world, led).one(SEED)
    assert out["status"] == "rejected" and "bug report" in out["reason"]
    assert world["built"] == []


def test_without_a_key_a_seed_waits_instead_of_failing(world, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    with Ledger(world["tmp"] / "r", "r", prices=PRICES) as led:
        p = make(world, led)
        p.model = Model(led)  # the real sender: it needs a key
        out = p.one(SEED)
    assert out["status"] == "waiting" and "ANTHROPIC_API_KEY" in out["reason"]


def test_the_run_stops_at_the_target(world):
    with Ledger(world["tmp"] / "r", "r", prices=PRICES) as led:
        p = make(world, led)
        calls = []
        p.one = lambda seed: calls.append(seed["number"]) or {"status": "docked", "task": str(seed["number"])}
        results = p.run([{"number": i} for i in range(6)], target=2, parallel=1)
    assert len(results) == 2 and calls == [0, 1]


def test_a_plain_solver_mistake_keeps_the_task(world, monkeypatch):
    """Plan rule 5: when the judge blames the independent solver, the task docks with the triage on record."""

    def fake_check(task, jobs, ev, runs, write=False, say=print, shards=4, ledger=None, wrong=None, solver=None,
                   tasks_dir=None, **kw):
        ev.mkdir(parents=True, exist_ok=True)
        (ev / "trace.json").write_text(json.dumps({"trace": {"passed": True, "untested_requirements": [],
                                                             "tests_without_requirement": [],
                                                             "unknown_requirements": []},
                                                   "leak": {"passed": True}}))
        (ev / "solve.json").write_text(json.dumps({"status": "done", "reward": 0.5,
                                                   "failed_tests": ["tests/test_tugboat_x.py::test_note_is_shown"]}))
        (ev / "gates.json").write_text(json.dumps({"jobs": []}))
        return [G(f"G{i} x", True, {}) for i in range(6)] + [G("G6 fairness", False, {}), G("G7 newness", True, {})]

    monkeypatch.setattr(pipeline.checks, "check", fake_check)
    solver_erred = {"side": "solver", "explanation": "it forgot R1", "advice_for_tests": ""}
    with Ledger(world["tmp"] / "r", "r", prices=PRICES) as led:
        led.fake = Fake(SPEC, {"clear": True, "issues": []}, TESTS, WRONG, solver_erred)
        out = make(world, led).one(SEED)
        assert led.step_result("exception-notes", "repair 1")["action"] == "accept"
    assert out["status"] == "docked", out
    triage_note = json.loads((world["tmp"] / "evidence" / "exception-notes" / "triage.json").read_text())
    assert "forgot R1" in triage_note["G6"]
