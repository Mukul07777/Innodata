"""Tugboat's own tests for the run log: events, resume, the model-call cache and replay."""

import json
import os

import pytest

from tugboat.config import load_env
from tugboat.ledger import Ledger, ReplayMiss, Usage, cost_usd, request_key

PRICES = {"claude-opus-5-5": {"input": 4.0, "output": 20.0}, "cache_read": 0.1, "cache_write": 1.25}
REQUEST = {"model": "claude-opus-5-5", "max_tokens": 100, "messages": [{"role": "user", "content": "spec?"}]}


def fake_send(calls):
    def send(request):
        calls.append(request)
        return {"content": [{"type": "text", "text": "R1. ..."}]}, Usage(input_tokens=1000, output_tokens=200)
    return send


def test_events_go_to_sqlite_and_jsonl(tmp_path):
    with Ledger.create(tmp_path, "run1") as led:
        led.event("no-color-env", "G1", "pass", "G1 passed", reward=0.0)
        assert led.events()[0]["data"] == {"reward": 0.0}
    lines = (tmp_path / "run1" / "events.jsonl").read_text().splitlines()
    assert json.loads(lines[0])["message"] == "G1 passed"
    assert Ledger.find(tmp_path).name == "run1"


def test_a_call_is_recorded_once_and_then_answered_from_the_log(tmp_path):
    sent = []
    with Ledger.create(tmp_path, "run1", prices=PRICES) as led:
        first = led.call("t", "spec", REQUEST, fake_send(sent))
        again = led.call("t", "spec", dict(reversed(list(REQUEST.items()))), fake_send(sent))  # same request
        assert first == again and len(sent) == 1
        row = led.costs()[0]
        assert row["calls"] == 1 and row["cost_usd"] == pytest.approx(1000 * 4e-6 + 200 * 20e-6)


def test_replay_needs_no_send_and_refuses_new_calls(tmp_path):
    with Ledger.create(tmp_path, "live", prices=PRICES) as led:
        led.call("t", "spec", REQUEST, fake_send([]))
    src = tmp_path / "live" / "ledger.sqlite"
    sent = []
    with Ledger.create(tmp_path, "replay", replay_from=src) as rep:
        assert rep.call("t", "spec", REQUEST, fake_send(sent))["content"][0]["text"] == "R1. ..."
        with pytest.raises(ReplayMiss):
            rep.call("t", "spec", dict(REQUEST, max_tokens=5), fake_send(sent))
    assert sent == []


def test_finished_steps_are_skipped_on_resume_and_failures_are_kept(tmp_path):
    with Ledger.create(tmp_path, "run1") as led:
        with led.step("t", "G0") as box:
            box["result"] = {"findings": []}
        with pytest.raises(RuntimeError):
            with led.step("t", "G1"):
                raise RuntimeError("docker died")
    with Ledger.create(tmp_path, "run1") as again:  # the same run, reopened
        assert again.step_result("t", "G0") == {"findings": []}
        assert again.step_result("t", "G1") is None
        assert [s["status"] for s in again.step_times()] == ["done", "failed"]


def test_cost_counts_cache_reads_and_writes_as_shares_of_input():
    u = Usage(input_tokens=0, cache_read_tokens=1_000_000, cache_write_tokens=1_000_000, output_tokens=0)
    assert cost_usd("claude-opus-5-5", u, PRICES) == pytest.approx(4.0 * 0.1 + 4.0 * 1.25)
    assert cost_usd("unknown-model", u, PRICES) == 0.0


def test_request_key_ignores_field_order():
    assert request_key({"a": 1, "b": [1, 2]}) == request_key({"b": [1, 2], "a": 1})


def test_env_file_fills_only_missing_non_empty_values(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# secrets\nTUGBOAT_TEST_A=one\nTUGBOAT_TEST_B=\nexport TUGBOAT_TEST_C='three'\nTUGBOAT_TEST_D=new\n")
    monkeypatch.delenv("TUGBOAT_TEST_A", raising=False)
    monkeypatch.delenv("TUGBOAT_TEST_B", raising=False)
    monkeypatch.delenv("TUGBOAT_TEST_C", raising=False)
    monkeypatch.setenv("TUGBOAT_TEST_D", "old")
    assert sorted(load_env(env)) == ["TUGBOAT_TEST_A", "TUGBOAT_TEST_C"]
    assert os.environ["TUGBOAT_TEST_C"] == "three"
    assert os.environ["TUGBOAT_TEST_D"] == "old"
    assert "TUGBOAT_TEST_B" not in os.environ


def test_an_answer_cut_off_at_max_tokens_is_asked_again_not_reused(tmp_path):
    answers = iter([({"text": "{\"edits\": [", "stop_reason": "max_tokens"}, Usage(output_tokens=100)),
                    ({"text": "{}", "stop_reason": "end_turn"}, Usage(output_tokens=2))])
    sent = []

    def send(request):
        sent.append(request)
        return next(answers)

    with Ledger.create(tmp_path, "run1", prices=PRICES) as led:
        assert led.call("t", "build", REQUEST, send)["stop_reason"] == "max_tokens"
        assert led.call("t", "build", REQUEST, send)["text"] == "{}"
        assert led.call("t", "build", REQUEST, send)["text"] == "{}" and len(sent) == 2  # a whole answer is kept
