"""The model layer and the agent stations, with a fake model: no API key, no network, no Docker."""

import json

import pytest

from tugboat import trials
from tugboat.agents import builder, judge, spec as spec_writer, testwriter, triage
from tugboat.gates import g6_fairness
from tugboat.ledger import Ledger, ReplayMiss, Usage
from tugboat.model import Model, ModelError, NeedsKey, OverBudget, RateLimited, has_key
from tugboat.pipeline import clean_log, failure_sections

PRICES = {"m": {"input": 4.0, "output": 20.0}}


class Fake:
    """Answers each call with the next queued answer (a dict becomes JSON text)."""

    def __init__(self, *answers, usage=Usage(1000, 0, 0, 500)):
        self.answers, self.usage, self.requests = list(answers), usage, []

    def __call__(self, request):
        self.requests.append(request)
        a = self.answers.pop(0)
        if isinstance(a, tuple):  # (text, stop_reason)
            return {"text": a[0], "stop_reason": a[1]}, self.usage
        return {"text": json.dumps(a) if not isinstance(a, str) else a, "stop_reason": "end_turn"}, self.usage


@pytest.fixture
def ledger(tmp_path):
    with Ledger(tmp_path / "run", "run", prices=PRICES) as led:
        yield led


SCHEMA = {"type": "object", "properties": {"x": {"type": "integer"}}, "required": ["x"], "additionalProperties": False}


def test_a_repeated_request_is_answered_from_the_run_log(ledger):
    fake = Fake({"x": 1})
    m = Model(ledger, send=fake)
    assert m.json("t", "s", "m", [], "hi", SCHEMA) == {"x": 1}
    assert m.json("t", "s", "m", [], "hi", SCHEMA) == {"x": 1}
    assert len(fake.requests) == 1
    req = fake.requests[0]
    assert req["output_config"]["format"]["schema"] == SCHEMA
    assert req["thinking"] == {"type": "adaptive"}
    assert ledger.spent() == pytest.approx(1000 * 4 / 1e6 + 500 * 20 / 1e6)


def test_a_replay_needs_no_sender_and_misses_loudly(tmp_path):
    with Ledger(tmp_path / "a", "a", prices=PRICES) as a:
        Model(a, send=Fake({"x": 7})).json("t", "s", "m", [], "hi", SCHEMA)
    with Ledger(tmp_path / "b", "b", replay_from=tmp_path / "a" / "ledger.sqlite") as b:
        never = Fake()
        m = Model(b, send=never)
        assert m.json("t", "s", "m", [], "hi", SCHEMA) == {"x": 7}
        with pytest.raises(ReplayMiss):
            m.json("t", "s", "m", [], "something new", SCHEMA)
        assert never.requests == []


def test_without_a_key_a_new_call_waits(ledger, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    assert not has_key()
    with pytest.raises(NeedsKey):
        Model(ledger).json("t", "s", "m", [], "hi", SCHEMA)


def test_the_budget_guard_stops_a_run_and_a_task(ledger):
    m = Model(ledger, budget_usd=0.02, task_budget_usd=0.012, send=Fake({"x": 1}, {"x": 2}, {"x": 3}))
    m.json("a", "s", "m", [], "1", SCHEMA)  # $0.014
    with pytest.raises(OverBudget, match="a has spent"):
        m.json("a", "s", "m", [], "2", SCHEMA)
    m.json("b", "s", "m", [], "3", SCHEMA)  # the run is now at $0.028
    with pytest.raises(OverBudget, match="the run has spent"):
        m.json("c", "s", "m", [], "4", SCHEMA)


def test_refusals_and_cut_off_answers_are_errors(ledger):
    m = Model(ledger, send=Fake(("", "refusal"), ("{\"x\":", "max_tokens")))
    with pytest.raises(ModelError, match="declined"):
        m.json("t", "s", "m", [], "1", SCHEMA)
    with pytest.raises(ModelError, match="cut off"):
        m.json("t", "s", "m", [], "2", SCHEMA)


SPEC = {
    "feasible": True, "infeasible_reason": "", "name": "Exception Notes!", "title": "Show exception notes",
    "description": "ClickException shows its notes.", "keywords": ["errors"], "surface": "errors",
    "change_kind": "new-rule", "summary": "Python 3.11 added notes to exceptions.\n\nClick ignores them today.",
    "interface": "No new names.",
    "requirements": [{"text": "When a ClickException has notes, show() prints each note on its own line after the "
                              "message, to the same stream, in the order they were added.", "type": "core"},
                     {"text": "Exit codes do not change.", "type": "compatibility"}],
    "examples": ["e = click.ClickException('x')\ne.add_note('hint')"], "out_of_scope": ["Colouring notes."],
    "difficulty_guess": "easy",
}


def test_the_instruction_renders_in_house_style_and_traces_back():
    text = spec_writer.render_instruction(SPEC)
    assert text.startswith("# Show exception notes\n\nThe repository in /app/click is the click library at version")
    assert "## Required behaviour" in text and "## Out of scope" in text and "```python" in text
    reqs = g6_fairness.requirements(text)
    assert list(reqs) == ["R1", "R2"]
    assert reqs["R1"].endswith("in the order they were added.")
    assert all(len(line) <= 76 for line in text.splitlines() if not line.startswith(("e =", "e.add")))


def test_the_spec_writer_revises_after_the_critic(ledger, monkeypatch):
    monkeypatch.setattr(spec_writer, "repo_context", lambda part: "<repository/>")
    critic_no = {"clear": False, "issues": [{"requirement": "R1", "problem": "which stream?", "suggestion": "say"}]}
    clearer = {**SPEC, "requirements": [{**SPEC["requirements"][0], "text": "Notes go to stderr."},
                                        SPEC["requirements"][1]]}
    fake = Fake(SPEC, critic_no, clearer, {"clear": True, "issues": []})
    out = spec_writer.write(Model(ledger, send=fake), {"number": 2740, "title": "notes", "body": "please"}, "errors", "seed-1")
    assert out["name"] == "exception-notes"
    assert [r["id"] for r in out["requirements"]] == ["R1", "R2"]
    assert len(out["critic"]) == 2 and len(fake.requests) == 4
    assert "which stream?" in fake.requests[2]["messages"][0]["content"]
    assert fake.requests[0]["system"][0]["cache_control"] == {"type": "ephemeral"}


def test_an_infeasible_request_stops_before_the_critic(ledger, monkeypatch):
    monkeypatch.setattr(spec_writer, "repo_context", lambda part: "")
    fake = Fake({**SPEC, "feasible": False, "infeasible_reason": "it is a bug"})
    out = spec_writer.write(Model(ledger, send=fake), {"number": 1, "title": "t"}, "errors", "seed-1")
    assert not out["feasible"] and len(fake.requests) == 1


GOOD_FEATURE = '''"""Feature tests."""
import click


def test_note_is_shown(capsys):
    """R1: a note follows the message."""
    assert click
'''
GOOD_GUARD = '''"""Guard tests."""
import click


def test_exit_code_kept():
    """R2: the exit code stays 1."""
    assert click.ClickException("x").exit_code == 1
'''


def test_test_files_are_checked_before_any_container_runs():
    bad = '''import requests\n\ndef test_a():\n    """no tag here"""\n\ndef test_b():\n    """R9: unknown"""\n'''
    found = testwriter.problems({"test_x.py": bad, "test_tugboat_y_feature.py": "def broken(:\n"}, {"R1"})
    text = "\n".join(found)
    assert "file name" in text and "imports requests" in text and "no requirement tag" in text
    assert "R9" in text and "does not parse" in text
    assert testwriter.problems({"test_tugboat_n_feature.py": GOOD_FEATURE, "test_tugboat_n_guard.py": GOOD_GUARD},
                               {"R1", "R2"}) == []


def test_the_test_writer_gets_one_chance_to_fix_its_files(ledger, monkeypatch):
    monkeypatch.setattr(testwriter, "repo_context", lambda part: "")
    spec = {**SPEC, "name": "exception-notes", "requirements": [{"id": "R1"}, {"id": "R2"}]}
    bad = {"feature_tests": [{"file": "test_tugboat_n_feature.py", "source": GOOD_FEATURE.replace("R1:", "")}],
           "guard_tests": [{"file": "test_tugboat_n_guard.py", "source": GOOD_GUARD}], "notes": ""}
    good = {**bad, "feature_tests": [{"file": "tests/test_tugboat_n_feature.py", "source": GOOD_FEATURE}]}
    fake = Fake(bad, good)
    feature, guard = testwriter.write(Model(ledger, send=fake), spec, "# t\n", "exception-notes")
    assert list(feature) == ["test_tugboat_n_feature.py"] and list(guard) == ["test_tugboat_n_guard.py"]
    assert "no requirement tag" in fake.requests[1]["messages"][0]["content"]


def test_wrong_versions_with_a_find_that_is_not_unique_are_dropped(ledger, monkeypatch):
    monkeypatch.setattr(judge, "repo_context", lambda part: "")
    patched = {"src/click/x.py": "a = 1\nb = 1\nc = 2\n"}
    answer = {"versions": [
        {"mistake": "ok", "requirement": "R1", "edits": [{"file": "src/click/x.py", "find": "c = 2", "replace": "c = 3"}]},
        {"mistake": "twice", "requirement": "R1", "edits": [{"file": "src/click/x.py", "find": "= 1", "replace": "= 0"}]},
        {"mistake": "no file", "requirement": "R2", "edits": [{"file": "src/click/y.py", "find": "a", "replace": "b"}]},
    ]}
    got = judge.wrong_versions(Model(ledger, send=Fake(answer)), "t", SPEC, "# t", "patch", patched)
    assert [v["mistake"] for v in got] == ["ok"]


def test_the_builder_keeps_only_source_changes():
    patch = ("diff --git a/src/click/core.py b/src/click/core.py\n--- a/src/click/core.py\n+++ b/src/click/core.py\n"
             "@@ -1 +1 @@\n-a\n+b\n"
             "diff --git a/tests/test_x.py b/tests/test_x.py\n--- a/tests/test_x.py\n+++ b/tests/test_x.py\n@@ -1 +1 @@\n"
             "-a\n+b\n"
             "diff --git a/CHANGES.rst b/CHANGES.rst\n--- a/CHANGES.rst\n+++ b/CHANGES.rst\n@@ -1 +1 @@\n-a\n+b\n")
    kept = builder.keep_source(patch)
    assert kept.startswith("diff --git a/src/click/core.py") and "tests/test_x.py" not in kept and "CHANGES" not in kept


def fake_job(folder, reward, not_passed, patch="", cost=0.5):
    t = folder / "trial__abc"
    (t / "verifier").mkdir(parents=True)
    (t / "artifacts" / "tmp" / "tugboat").mkdir(parents=True)
    (t / "verifier" / "reward.txt").write_text(str(reward))
    (t / "verifier" / "results.json").write_text(json.dumps({"tests/a.py::t1": "passed", **not_passed}))
    (t / "artifacts" / "tmp" / "tugboat" / "agent.patch").write_text(patch)
    (t / "result.json").write_text(json.dumps({
        "agent_result": {"n_input_tokens": 1000, "n_cache_tokens": 400, "n_output_tokens": 50, "cost_usd": cost},
        "started_at": "2026-12-05T10:00:00Z", "finished_at": "2026-12-05T10:03:00Z", "exception_info": None}))


def test_agent_jobs_are_recorded_and_replayed(tmp_path, monkeypatch):
    task = tmp_path / "task"
    (task / "tests").mkdir(parents=True)
    (task / "instruction.md").write_text("# t\n")
    jobs = tmp_path / "jobs"
    calls = []

    def run_agent(task_, agent, attempts, jobs_, job, extra=None):
        calls.append(job)
        fake_job(jobs_ / job, 1.0, {}, patch="diff --git a/src/x b/src/x\n")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    with Ledger(tmp_path / "a", "a", prices=PRICES) as a:
        rec = builder.AgentRecorder(a, "build", run_agent)
        got = rec.job(task, "claude-code", 1, jobs, "j1", ["-m", "anthropic/m"])
        assert got[0]["reward"] == 1.0 and got[0]["patch"].startswith("diff")
        assert got[0]["usage"] == {"input_tokens": 600, "cache_read_tokens": 400, "cache_write_tokens": 0,
                                   "output_tokens": 50}
        assert a.spent() == pytest.approx(0.5)
        assert rec.job(task, "claude-code", 1, jobs, "j2", ["-m", "anthropic/m"]) == got  # resume: no second run
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with Ledger(tmp_path / "b", "b", replay_from=tmp_path / "a" / "ledger.sqlite") as b:
        rec = builder.AgentRecorder(b, "build", run_agent)
        assert rec.available(task, "claude-code", 1, ["-m", "anthropic/m"])
        assert rec(task, "claude-code", 1, jobs, "j3", ["-m", "anthropic/m"])[0].reward == 1.0
        (task / "instruction.md").write_text("# changed\n")
        assert not rec.available(task, "claude-code", 1, ["-m", "anthropic/m"])
        with pytest.raises(ReplayMiss):
            rec.job(task, "claude-code", 1, jobs, "j4", ["-m", "anthropic/m"])
    assert calls == ["j1"]


def test_a_job_stopped_by_the_rate_limit_waits_and_is_not_recorded(tmp_path, monkeypatch):
    task = tmp_path / "task"
    (task / "tests").mkdir(parents=True)
    (task / "instruction.md").write_text("# t\n")
    jobs = tmp_path / "jobs"
    calls = []

    def run_agent(task_, agent, attempts, jobs_, job, extra=None):
        calls.append(job)
        fake_job(jobs_ / job, 0.0, {})
        if len(calls) == 1:  # the first try ends on Groq's daily cap, as LiteLLM reports it
            r = jobs_ / job / "trial__abc" / "result.json"
            body = json.loads(r.read_text())
            body["exception_info"] = {"exception_type": "RateLimitError", "exception_message": (
                "litellm.RateLimitError: GroqException - Rate limit reached for model `openai/gpt-oss-120b` in "
                "organization `org_01abcDEF` service tier `on_demand` on tokens per day (TPD): Limit 200000")}
            r.write_text(json.dumps(body))

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    with Ledger(tmp_path / "a", "a", prices=PRICES) as a:
        rec = builder.AgentRecorder(a, "build", run_agent)
        with pytest.raises(RateLimited) as e:
            rec.job(task, "claude-code", 1, jobs, "j1", ["-m", "anthropic/m"])
        assert "tokens per day" in str(e.value) and "org_<hidden>" in str(e.value) and "org_01abc" not in str(e.value)
        assert issubclass(RateLimited, NeedsKey)  # the seed waits for the limit; it is not rejected
        assert rec.job(task, "claude-code", 1, jobs, "j2", ["-m", "anthropic/m"])[0]["reward"] == 0.0
    assert calls == ["j1", "j2"]  # the stopped job was not recorded, so resuming ran it again


def test_the_builder_gets_working_notes_and_the_task_keeps_its_statement(tmp_path, monkeypatch):
    from tugboat.config import path, settings

    seen = []

    def package(spec, folder, cache, keep_lists=False):
        seen.append(spec.instruction)
        (folder / "tests").mkdir(parents=True, exist_ok=True)
        return folder

    monkeypatch.setattr(builder.dock, "package", package)
    spec = builder.dock.TaskSpec.from_task(path("tasks") / "no-color-env")
    builder.draft(spec, tmp_path / "d1", tmp_path)
    builder.draft(spec, tmp_path / "d2", tmp_path, broken=["tests/test_basic.py::test_echo"])
    assert all(s.startswith(spec.instruction.rstrip()) for s in seen)
    assert all(f"{settings()['repo']['package']}/" in s and "apply_patch" in s for s in seen)
    assert "tests/test_basic.py::test_echo" in seen[1] and "Working notes" not in spec.instruction

def test_seeds_are_picked_across_parts():
    seeds = [{"number": i, "title": str(i), "keep": True, "source": "issue", "interest": 100 - i,
              "part": "help" if i < 8 else "parser" if i < 10 else "types"} for i in range(12)]
    seeds.append({"number": 99, "title": "x", "keep": False, "part": "errors"})
    got = triage.pick(seeds, 10)
    parts = [s["part"] for s in got]
    assert parts.count("help") == 2 and parts.count("parser") == 2 and parts.count("types") == 2
    assert 99 not in [s["number"] for s in got]
    assert [s["number"] for s in got if s["part"] == "help"] == [0, 1]  # most wanted first


def test_trials_measure_reward_breaks_and_missed_requirement_types():
    f2p = ["tests/test_tugboat_n_feature.py::test_a", "tests/test_tugboat_n_feature.py::test_b"]
    p2p = ["tests/test_old.py::test_old"]
    tags = {"test_a": {"requirements": ["R1"]}, "test_b": {"requirements": ["R2"]}}
    runs = [{"reward": 1.0, "not_passed": {}, "cost_usd": 1.0},
            {"reward": 0.5, "not_passed": {f2p[1]: "failed"}, "cost_usd": 2.0},
            {"reward": 0.0, "not_passed": {p2p[0]: "failed", f2p[1]: "failed"}, "cost_usd": None}]
    s = trials.score_trials(runs, f2p, p2p, tags, {"R1": "core", "R2": "precedence"})
    assert s["mean_reward"] == 0.5 and s["full_solve_rate"] == pytest.approx(0.333, abs=1e-3)
    assert s["regression_break_rate"] == pytest.approx(0.333, abs=1e-3)
    assert s["missed_requirements"] == {"R2": 2} and s["missed_by_type"] == {"precedence": 2}
    assert s["usd_per_attempt"] == 1.5
    assert [trials.label(x) for x in (0.9, 0.5, 0.1)] == ["easy", "medium", "hard"]


def test_failure_output_is_cut_per_test_and_cleaned_for_replay():
    log = ("_____ test_a _____\n\nobj = <X at 0x7f3a2b>\nE   assert 1 == 2\n"
           "_____ test_b _____\nE   boom\n=========== short test summary info ===========\n"
           "FAILED tests/x.py::test_a - assert 1 == 2\n1 failed in 3.21s\n")
    got = failure_sections(log, ["tests/x.py::test_a", "tests/x.py::test_b"])
    assert "0x?" in got["tests/x.py::test_a"] and "boom" not in got["tests/x.py::test_a"]
    assert "boom" in got["tests/x.py::test_b"]
    assert "3.21s" not in clean_log("1 failed in 3.21s")
