"""Review stops: a run waits for a person at four places, and goes on from the decision. Fake model, fake
builder and fake checks (the fixtures of test_pipeline): no Docker, no network."""

import json

import pytest
from typer.testing import CliRunner

from tugboat import cli, explain, pipeline, review, serve
from tugboat.agents import builder
from tugboat.config import ROOT
from tugboat.ledger import Ledger
from tugboat.model import Model

from test_agents import PRICES, SPEC, Fake
from test_pipeline import MORE, PATCH, SEED, TESTS, WRONG, GAPS, answers, world  # noqa: F401 (world is a fixture)

CRITIC = {"clear": True, "issues": []}
REST = [TESTS, WRONG, GAPS, MORE]  # the answers after the statement: tests, wrong versions, a repair


def make(world, ledger, *stops):
    tmp = world["tmp"]
    return pipeline.Pipeline(ledger, Model(ledger, send=getattr(ledger, "fake", Fake())), tmp / ledger.run / "work",
                             tmp / "tasks", tmp / "evidence", tmp / "jobs", None, say=lambda m: None,
                             review_settings={"mode": "ask", "stops": list(stops)})


def folder(world):
    return world["tmp"] / "run1"


def test_a_run_stops_at_the_statement_and_goes_on_after_approval(world):
    with Ledger(folder(world), "run1", prices=PRICES) as led:
        led.fake = Fake(SPEC, CRITIC)
        out = make(world, led, "spec").one(SEED)
        assert out["status"] == "review"
        assert out["reason"] == "waiting for your review: tugboat review seed-2740.spec"
        assert world["built"] == []
        item = json.loads((folder(world) / "review" / "seed-2740.spec.json").read_text(encoding="utf-8"))
        for field in ("id", "run", "seed", "task", "stop", "created", "title", "summary", "what_to_check",
                      "choices", "content", "decision"):
            assert field in item
        assert (item["id"], item["run"], item["seed"], item["task"], item["stop"]) == (
            "seed-2740.spec", "run1", "seed-2740", "exception-notes", "spec")
        assert item["choices"] == ["approve", "reject", "edit"] and item["decision"] is None
        assert item["title"] == "Check the task statement for exception-notes"
        c = item["content"]
        assert c["issue"]["number"] == 2740 and c["instruction"].startswith("# Show exception notes")
        assert [r["id"] for r in c["requirements"]] == ["R1", "R2"] and c["critic"] == [CRITIC]

        again = make(world, led, "spec").one(SEED)  # the same stop again: nothing new is written or asked
        assert again["status"] == "review" and len(review.items(folder(world))) == 1

        review.decide("seed-2740.spec", folder(world), "approve")
        led.fake = Fake(*REST)
        out = make(world, led, "spec").one(SEED)
        assert out["status"] == "docked", out
        assert world["built"] == ["exception-notes"]
        assert any(e["kind"] == "review" and "approve" in e["message"] for e in led.events())


def test_an_edit_changes_the_requirements_and_the_statement(world):
    with Ledger(folder(world), "run1", prices=PRICES) as led:
        led.fake = Fake(SPEC, CRITIC)
        make(world, led, "spec").one(SEED)
        review.decide("seed-2740.spec", folder(world), "edit",
                      edits={"requirements": ["Notes print in the order added.", "Exit codes do not change.",
                                              "A note with no text is skipped."], "out_of_scope": ["Colour."]})
        led.fake = Fake(*REST)
        out = make(world, led, "spec").one(SEED)
        assert out["status"] == "docked", out
    text = (world["tmp"] / "tasks" / "exception-notes" / "instruction.md").read_text(encoding="utf-8")
    assert "R3. A note with no text is skipped." in text and "R1. Notes print in the order added." in text
    assert "- Colour." in text and "Colouring notes" not in text
    spec = json.loads((world["tmp"] / "evidence" / "exception-notes" / "spec.json").read_text(encoding="utf-8"))
    assert [r["type"] for r in spec["requirements"]] == ["core", "compatibility", "core"]


def test_a_rejected_statement_is_a_rejected_seed_with_the_reason(world):
    with Ledger(folder(world), "run1", prices=PRICES) as led:
        led.fake = Fake(SPEC, CRITIC)
        make(world, led, "spec").one(SEED)
        review.decide("seed-2740.spec", folder(world), "reject", "too vague")
        out = make(world, led, "spec").one(SEED)
    assert out["status"] == "rejected" and out["reason"] == "the person rejected the statement: too vague"
    assert world["built"] == []


def test_an_automatic_rerun_follows_a_decision_already_in_the_run_log(world):
    # replay is always automatic; it must still reject what the person rejected, not approve it
    with Ledger(folder(world), "run1", prices=PRICES) as led:
        led.fake = Fake(SPEC, CRITIC)
        make(world, led, "spec").one(SEED)
        review.decide("seed-2740.spec", folder(world), "reject", "too vague")
        assert make(world, led, "spec").one(SEED)["status"] == "rejected"
        p = make(world, led, "spec")
        p.review = review.review_settings(auto=True)
        out = p.one(SEED)
    assert out["status"] == "rejected" and "too vague" in out["reason"]
    assert world["built"] == []


def test_redo_rebuilds_with_the_advice_and_stops_again_at_patch_2(world, monkeypatch):
    notes = []
    real = builder.build

    def spy(recorder, ts, drafts, jobs, cache, repairs=2, say=print):
        notes.append(ts.instruction)
        return real(recorder, ts, drafts, jobs, cache, repairs=repairs, say=say)

    monkeypatch.setattr(builder, "build", spy)
    with Ledger(folder(world), "run1", prices=PRICES) as led:
        led.fake = Fake(SPEC, CRITIC)
        out = make(world, led, "patch").one(SEED)
        assert out["reason"].endswith("seed-2740.patch")
        first = review.load("seed-2740.patch", folder(world))
        assert first["choices"] == ["approve", "reject", "redo"]
        assert first["content"]["files"] == [["src/click/exceptions.py", 1, 0]]
        assert first["content"]["patch"] == PATCH and first["content"]["attempts"] == 1
        assert "click's own tests still pass" in first["content"]["old_tests"]

        review.decide("seed-2740.patch", folder(world), "redo", "keep it smaller")
        out = make(world, led, "patch").one(SEED)
        assert out["status"] == "review" and out["reason"].endswith("seed-2740.patch-2")
        assert "## Review notes\n\nkeep it smaller" in notes[-1] and "Review notes" not in notes[0]
        assert review.load("seed-2740.patch-2", folder(world))["stop"] == "patch"

        review.decide("seed-2740.patch-2", folder(world), "approve")
        led.fake = Fake(*REST)
        assert make(world, led, "patch").one(SEED)["status"] == "docked"


def test_the_dock_item_explains_each_check_and_a_rejection_leaves_nothing(world):
    with Ledger(folder(world), "run1", prices=PRICES) as led:
        led.fake = Fake(*answers())
        out = make(world, led, "dock").one(SEED)
        assert out["status"] == "review" and out["reason"].endswith("seed-2740.dock")
        c = review.load("seed-2740.dock", folder(world))["content"]
        assert [k["code"] for k in c["checks"]] == [f"G{i}" for i in range(8)]
        assert all(k["plain"] for k in c["checks"]) and c["checks"][6]["pending"] is True
        assert c["feature_tests"] >= 1 and c["guard_tests"] >= 1 and c["patch_lines"] == PATCH.count("\n")
        assert c["instruction"].startswith("# Show exception notes")
        assert not (world["tmp"] / "tasks" / "exception-notes").exists()
        review.decide("seed-2740.dock", folder(world), "reject", "not good enough")
        led.fake = Fake()
        out = make(world, led, "dock").one(SEED)
    assert out["status"] == "rejected" and "not good enough" in out["reason"]
    assert not (world["tmp"] / "tasks" / "exception-notes").exists()


def test_the_seeds_stop_waits_then_works_only_the_kept_issues(world):
    seeds = [{**SEED, "number": n} for n in (473, 742, 944)]
    with Ledger(folder(world), "run1", prices=PRICES) as led:
        p = make(world, led, "seeds")
        worked = []
        p.one = lambda seed: worked.append(seed["number"]) or {"seed": f"seed-{seed['number']}", "status": "docked",
                                                                "task": str(seed["number"])}
        results = p.run(seeds, target=5, parallel=1)
        assert [r["status"] for r in results] == ["review"] * 3 and worked == []
        item = review.load("run.seeds", folder(world))
        assert item["seed"] is None and item["choices"] == ["approve", "reject"]
        assert [s["number"] for s in item["content"]["seeds"]] == [473, 742, 944]
        review.decide("run.seeds", folder(world), "approve", keep=[473, 944])
        results = p.run(seeds, target=5, parallel=1)
        assert sorted(worked) == [473, 944] and len(results) == 3
        # the dropped request is told as set aside by you, not as still waiting for a decision
        assert [(r["seed"], r["status"]) for r in results if r["status"] != "docked"] == [("seed-742", "rejected")]


def test_rejecting_the_seeds_rejects_every_seed(world):
    with Ledger(folder(world), "run1", prices=PRICES) as led:
        p = make(world, led, "seeds")
        p.run([SEED], target=1, parallel=1)
        review.decide("run.seeds", folder(world), "reject", "wrong ones")
        results = p.run([SEED], target=1, parallel=1)
    assert results[0]["status"] == "rejected" and results[0]["reason"] == "the person did not approve these seeds"


def test_auto_mode_has_no_stops(world):
    with Ledger(folder(world), "run1", prices=PRICES) as led:
        led.fake = Fake(*answers())
        p = make(world, led, "spec", "patch", "dock")
        p.review = review.review_settings(auto=True)
        assert p.one(SEED)["status"] == "docked"
    assert review.items(folder(world)) == []


# ---------------------------------------------------------------------- deciding


def spec_item():
    spec = {**SPEC, "critic": [CRITIC], "requirements": [{"id": "R1", **SPEC["requirements"][0]}]}
    return review.spec_item("run1", "seed-2740", "exception-notes", SEED, spec, "# text\n")


def test_a_decision_is_checked_and_made_once(tmp_path):
    review.write_item(tmp_path, spec_item())
    assert not review.write_item(tmp_path, spec_item())  # an item is never overwritten
    with pytest.raises(review.ReviewError, match="not a choice"):
        review.decide("seed-2740.spec", tmp_path, "redo", "x")
    with pytest.raises(review.ReviewError, match="Say why"):
        review.decide("seed-2740.spec", tmp_path, "reject", "  ")
    with pytest.raises(review.ReviewError, match="Choose what to change"):
        review.decide("seed-2740.spec", tmp_path, "edit")
    with pytest.raises(review.ReviewError, match="You can edit"):
        review.decide("seed-2740.spec", tmp_path, "edit", edits={"name": "x"})
    with pytest.raises(review.NotFound):
        review.decide("seed-1.spec", tmp_path, "approve")
    assert review.load("seed-2740.spec", tmp_path)["decision"] is None
    item = review.decide("seed-2740.spec", tmp_path, "reject", "unclear")
    assert item["decision"]["action"] == "reject" and item["decision"]["reason"] == "unclear"
    assert item["decision"]["edits"] is None and item["decision"]["keep"] is None and item["decision"]["at"]
    with pytest.raises(review.AlreadyDecided):
        review.decide("seed-2740.spec", tmp_path, "approve")
    assert review.pending(tmp_path) == []


def test_keep_must_name_issues_in_the_list(tmp_path):
    review.write_item(tmp_path, review.seeds_item("run1", [{"number": 1, "title": "a"}, {"number": 2, "title": "b"}]))
    with pytest.raises(review.ReviewError, match="not in this list"):
        review.decide("run.seeds", tmp_path, "approve", keep=[3])
    assert review.decide("run.seeds", tmp_path, "approve", keep=[2])["decision"]["keep"] == [2]


def test_the_server_logic_answers_with_the_right_codes(tmp_path):
    runs = tmp_path
    review.write_item(runs / "run1", spec_item())
    (runs / "run1" / "ledger.sqlite").write_bytes(b"")  # a run folder, for the search without a run name
    post = review.post_decision
    assert post(runs, "seed-2740.spec", "run1", {"action": "fly"})[0] == 400
    code, body = post(runs, "seed-2740.spec", "run1", {"action": "reject", "reason": ""})
    assert code == 400 and "why" in body["error"]
    assert post(runs, "nope", "run1", {"action": "approve"})[0] == 404
    code, body = post(runs, "seed-2740.spec", None, {"action": "approve", "reason": "", "edits": None, "keep": None})
    assert code == 200 and body["item"]["decision"]["action"] == "approve"
    assert post(runs, "seed-2740.spec", "run1", {"action": "approve"})[0] == 409
    assert serve.continue_run("no-such-run")[0] == 404


def test_all_items_list_pending_first(tmp_path):
    for name in ("old", "new"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "ledger.sqlite").write_bytes(b"")
    a = {**spec_item(), "run": "old"}
    review.write_item(tmp_path / "old", a)
    review.decide(a["id"], tmp_path / "old", "approve")
    review.write_item(tmp_path / "new", spec_item())
    got = review.all_items(tmp_path)
    assert [bool(i["decision"]) for i in got] == [False, True]


def test_the_cli_decides_and_says_what_to_run_next(tmp_path, monkeypatch):
    (tmp_path / "run1").mkdir()
    (tmp_path / "run1" / "ledger.sqlite").write_bytes(b"")
    review.write_item(tmp_path / "run1", spec_item())
    monkeypatch.setattr(cli, "path", lambda key: tmp_path)
    runner = CliRunner()
    listed = runner.invoke(cli.app, ["review", "--run", "run1"])
    assert "waiting for your decision" in listed.output and "Check the task statement" in listed.output
    done = runner.invoke(cli.app, ["review", "seed-2740.spec", "--run", "run1", "--reject", "too vague"])
    assert done.exit_code == 0 and "uv run python -m tugboat run --run run1" in done.output
    assert review.load("seed-2740.spec", tmp_path / "run1")["decision"]["reason"] == "too vague"
    assert runner.invoke(cli.app, ["review", "seed-2740.spec", "--run", "run1", "--approve"]).exit_code == 2


# ---------------------------------------------------------------------- plain words


def gate_rows(task):
    body = json.loads((ROOT / "evidence" / "click-cf19179" / task / "gates.json").read_text(encoding="utf-8"))
    return {g["gate"].split()[0]: g for g in body["gates"]}


def test_check_sentences_use_the_numbers_the_checks_wrote():
    rows = gate_rows("exception-notes")
    said = {c: explain.check_sentence(c, g["detail"], g["passed"], g["pending"]) for c, g in rows.items()}
    assert "no problems" in said["G0"] and "scores 0.0" in said["G1"]
    assert "all 3 runs" in said["G2"]
    assert "13 feature tests fail before" in said["G3"] and "2443 guard tests" in said["G3"]
    assert "5 of 5" in said["G4"] and "100%" in said["G4"] and "15 of 15" in said["G5"]
    assert "6 requirements" in said["G6"] and "still waiting" in said["G6"]
    assert "help-sections" in said["G7"] and "Nothing like this exists upstream" in said["G7"]
    assert "only 2 of 5" in explain.check_sentence("G4", {"caught": "2 of 5", "share": 0.4, "need": 0.8}, False)
    assert set(explain.GLOSSARY) >= {"seed", "oracle", "mutant", "G0", "G7", "docked", "agentless", "daily cap"}


def test_a_seed_outcome_reads_as_a_plain_sentence():
    wait = {"seed": "seed-473", "status": "waiting",
            "reason": "Groq's limit is reached for m (...); it frees up in about 1306 s. Rerun the same run to resume."}
    assert "usage limit is reached; it frees up in about 22 minutes" in explain.status_sentence(wait)
    assert "waiting for your decision" in explain.status_sentence(
        {"seed": "seed-1", "task": "x", "status": "review", "reason": "waiting for your review: tugboat review x.spec"})
    assert "set aside: build: no change" in explain.status_sentence(
        {"seed": "s", "task": "x", "status": "rejected", "reason": "build: no change"})


def test_the_status_report_ends_with_one_next_command(tmp_path):
    run = tmp_path / "run1"
    review.write_item(run, spec_item())
    out = run / "work" / "outcomes"
    out.mkdir(parents=True)
    (out / "seed-2740.json").write_text(json.dumps({"seed": "seed-2740", "task": "exception-notes",
                                                    "status": "review", "reason": "waiting"}), encoding="utf-8")
    lines = review.status_lines(run)
    assert "Waiting for your decision (1):" in lines
    assert lines[-1] == "Next: uv run python -m tugboat review (decide what is waiting for you), then " \
                        "uv run python -m tugboat run --run run1"


def test_a_person_can_run_a_finished_step_again(tmp_path):
    from tugboat.ledger import Ledger

    with Ledger(tmp_path / "r", "r", prices={}) as led:
        with led.step("t", "build") as box:
            box["result"] = {"ok": False}
        assert led.step_result("t", "build") == {"ok": False}
        assert led.retry("t", "build", "the context was fixed") and led.step_result("t", "build") is None
        assert not led.retry("t", "nope", "x")


def _item(tmp_path, choices=("approve", "reject", "redo")):
    item = {"id": "seed-1.patch", "stop": "patch", "choices": list(choices), "created": "1", "decision": None,
            "title": "t", "content": {}}
    review.write_item(tmp_path, item)
    return item


def test_typing_redo_at_the_prompt_is_redo_not_reject(tmp_path, monkeypatch):
    item = _item(tmp_path)
    said = iter(["uv run python -m tugboat run", "redo", "keep single newlines"])
    monkeypatch.setattr(cli.typer, "prompt", lambda *a, **k: next(said))
    monkeypatch.setattr(cli.reviews, "describe", lambda *a, **k: "")
    got = {}
    monkeypatch.setattr(cli, "decide_and_tell", lambda f, i, action, reason, *a: got.update(action=action, reason=reason))
    assert cli.ask_person(tmp_path, item)
    assert got == {"action": "redo", "reason": "keep single newlines"}


def test_a_decision_made_while_the_screen_was_open_is_reported_not_refused(tmp_path, monkeypatch, capsys):
    item = _item(tmp_path)
    review.decide("seed-1.patch", tmp_path, "approve")  # decided elsewhere meanwhile
    monkeypatch.setattr(cli.typer, "prompt", lambda *a, **k: "a")
    monkeypatch.setattr(cli.reviews, "describe", lambda *a, **k: "")
    assert not cli.ask_person(tmp_path, item)
    assert "Already decided while this screen was open: approve" in capsys.readouterr().out
