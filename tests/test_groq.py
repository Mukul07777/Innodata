"""Groq as a model provider: request translation, rate limits, provider choice, context fitting.
No network: the HTTP call is replaced."""

import io
import json
import urllib.error

import pytest

from tugboat import groq, model
from tugboat.agents import context
from tugboat.config import settings
from tugboat.ledger import Usage

SCHEMA = {"type": "object", "properties": {
    "side": {"type": "string", "enum": ["tests", "patch"]},
    "notes": {"type": "array", "items": {"type": "object", "properties": {"r": {"type": "string"}}}}},
    "required": ["side"]}


def request(model_id="openai/gpt-oss-120b", schema=SCHEMA, effort="high"):
    req = {"model": model_id, "max_tokens": 4096,
           "system": [{"type": "text", "text": "<repository>code</repository>", "cache_control": {"type": "ephemeral"}},
                      {"type": "text", "text": "You are the judge."}],
           "messages": [{"role": "user", "content": "Who is wrong?"}],
           "thinking": {"type": "adaptive"}, "output_config": {"effort": effort}}
    if schema:
        req["output_config"]["format"] = {"type": "json_schema", "schema": schema}
    return req


def test_strict_schema_requires_every_property():
    s = groq.strict(SCHEMA)
    assert s["required"] == ["side", "notes"] and s["additionalProperties"] is False
    item = s["properties"]["notes"]["items"]
    assert item["required"] == ["r"] and item["additionalProperties"] is False
    assert SCHEMA["required"] == ["side"]  # the original is untouched


def test_body_for_a_strict_model():
    b = groq.body_of(request())
    assert b["messages"][0] == {"role": "system", "content": "<repository>code</repository>\n\nYou are the judge."}
    assert b["messages"][1] == {"role": "user", "content": "Who is wrong?"}
    assert b["response_format"]["type"] == "json_schema"
    assert b["response_format"]["json_schema"]["strict"] is True
    assert b["reasoning_effort"] == settings()["groq"]["effort"]["high"] and b["max_completion_tokens"] == 4096
    assert "thinking" not in b and "system" not in b


def test_body_for_a_model_without_strict_outputs():
    b = groq.body_of(request("llama-3.3-70b-versatile", effort="max"))
    assert b["response_format"] == {"type": "json_object"}
    assert "JSON schema" in b["messages"][0]["content"] and '"enum"' in b["messages"][0]["content"]
    assert "reasoning_effort" not in b


def test_seconds_reads_every_format():
    assert groq.seconds("30") == 30.0
    assert groq.seconds("7.66s") == pytest.approx(7.66)
    assert groq.seconds("2m59.5s") == pytest.approx(179.5)
    assert groq.seconds("1h2m3s") == 3723
    assert groq.seconds("450ms") == pytest.approx(0.45)
    assert groq.seconds(None) is None and groq.seconds("soon") is None


ANSWER = {"id": "req-1", "model": "openai/gpt-oss-120b",
          "choices": [{"message": {"content": '{"side": "tests"}'}, "finish_reason": "stop"}],
          "usage": {"prompt_tokens": 1200, "completion_tokens": 80, "prompt_tokens_details": {"cached_tokens": 200}}}


def http_error(code, body, headers):
    return urllib.error.HTTPError(groq.url(), code, "error", headers, io.BytesIO(body.encode()))


def test_send_translates_the_answer(monkeypatch):
    monkeypatch.setattr(groq, "post", lambda body, timeout: (ANSWER, {"x-ratelimit-limit-tokens": "8000"}))
    resp, usage = groq.send(request())
    assert resp == {"text": '{"side": "tests"}', "stop_reason": "end_turn", "model": "openai/gpt-oss-120b",
                    "request_id": "req-1"}
    assert usage == Usage(input_tokens=1000, cache_read_tokens=200, cache_write_tokens=0, output_tokens=80)
    assert groq.LIMITS["openai/gpt-oss-120b"]["x-ratelimit-limit-tokens"] == "8000"


def test_short_rate_limits_are_waited_out(monkeypatch):
    calls, slept = [], []

    def post(body, timeout):
        calls.append(1)
        if len(calls) == 1:
            raise http_error(429, '{"error": {"message": "slow down"}}', {"retry-after": "2"})
        return ANSWER, {}

    monkeypatch.setattr(groq, "post", post)
    monkeypatch.setattr(groq.time, "sleep", slept.append)
    resp, _ = groq.send(request())
    assert resp["text"] == '{"side": "tests"}' and slept == [2.0] and len(calls) == 2


def test_the_daily_cap_pauses_the_run(monkeypatch):
    def post(body, timeout):
        raise http_error(429, '{"error": {"message": "tokens per day reached"}}', {"retry-after": "5400"})

    monkeypatch.setattr(groq, "post", post)
    with pytest.raises(model.RateLimited, match="tokens per day reached"):
        groq.send(request())
    assert issubclass(model.RateLimited, model.NeedsKey)  # every command reports it as waiting


def test_a_request_larger_than_the_plan_is_an_error(monkeypatch):
    def post(body, timeout):
        raise http_error(413, '{"error": {"message": "Request too large: Limit 8000, Requested 9100"}}', {})

    monkeypatch.setattr(groq, "post", post)
    with pytest.raises(model.ModelError, match="tokens_per_minute"):
        groq.send(request())


def test_provider_choice(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GROQ_API_KEY", "TUGBOAT_PROVIDER"):
        monkeypatch.delenv(k, raising=False)
    assert model.provider() == "anthropic" and not model.has_key()
    monkeypatch.setenv("GROQ_API_KEY", "x")
    assert model.provider() == "groq" and model.has_key()
    g = settings()["groq"]
    assert model.model_id("generator") == g["generator"]
    agent, extra = model.harbor_agent("solver")
    assert agent == g["harbor_agent"] and extra[:2] == ["-m", f"{g['litellm_prefix']}/{g['solver']}"]
    # every agent_kwargs entry reaches Harbor as --ak key=value, the value as JSON unless a plain string
    given = dict(a.split("=", 1) for a in extra[3::2])
    assert extra[2::2] == ["--ak"] * len(g["agent_kwargs"])
    for key, value in g["agent_kwargs"].items():
        assert (given[key] if isinstance(value, str) else json.loads(given[key])) == value
    monkeypatch.setenv("ANTHROPIC_API_KEY", "y")
    assert model.provider() == "anthropic"
    m = settings()["models"]
    agent, extra = model.harbor_agent("generator")
    assert agent == m["harbor_agent"] and extra[:2] == ["-m", f"{m['litellm_prefix']}/{m['generator']}"]
    monkeypatch.setenv("TUGBOAT_PROVIDER", "groq")  # a replay of a Groq run
    assert model.provider() == "groq"


def test_no_key_waits_with_both_options(monkeypatch, tmp_path):
    from tugboat.ledger import Ledger

    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GROQ_API_KEY", "TUGBOAT_PROVIDER"):
        monkeypatch.delenv(k, raising=False)
    ledger = Ledger.create(tmp_path, "r")
    try:
        with pytest.raises(model.NeedsKey, match="GROQ_API_KEY"):
            model.Model(ledger).json(None, "judge", "m", [], "p", SCHEMA)
    finally:
        ledger.close()


SOURCE = '''import os


def unrelated_helper(x):
    return x * 2


def another_unrelated_helper(items):
    total = 0
    for item in items:
        total += item
    return total


def yet_another_helper(text):
    return text.strip().lower().replace("-", "_")


class Option:
    def __init__(self, name, separator=None):
        self.name = name

    def type_cast_value(self, ctx, value):
        return value.split(self.separator)
'''


def test_trim_context_keeps_the_most_related_code():
    block = (f'<repository name="click">\n<code_map>\nExported names: Option\n</code_map>\n'
             f'<file path="src/click/core.py">\n{SOURCE}\n</file>\n</repository>')
    assert context.trim_context(block, "anything", 10_000) == block  # fits: unchanged
    small = context.trim_context(block, "Split the option's value on a separator in type_cast_value.", 130)
    assert 'excerpt="true"' in small and "def type_cast_value" in small
    assert "unrelated_helper" not in small and small.endswith("</repository>")
    assert "class Option:" in small  # a method keeps its class line
    assert "source left out" in context.trim_context(block, "x", 5)


def test_groq_requests_fit_the_token_limit(monkeypatch):
    import tugboat.config as config

    real = config.settings()
    monkeypatch.setattr(config, "settings", lambda: {**real, "groq": {**real["groq"], "prompt_tokens": 1500,
                                                                        "max_output_tokens": 1000}})
    monkeypatch.setenv("TUGBOAT_PROVIDER", "groq")
    big = "<repository>\n<code_map>\n</code_map>\n" + "".join(
        f'<file path="src/m{i}.py">\n' + "\n".join(f"def f{i}_{j}(x):\n    return x + {j}\n" for j in range(60))
        + "\n</file>\n" for i in range(5)) + "</repository>"
    req = model.Model.request(None, "openai/gpt-oss-120b", [{"type": "text", "text": big}], "Fix f1_3.", SCHEMA,
                              max_tokens=32000)
    assert req["max_tokens"] == 1000
    assert context.tokens(req["system"][0]["text"]) <= 1500
    assert "def f1_3" in req["system"][0]["text"]


def test_a_groq_answer_cap_is_what_the_prompt_leaves_of_the_minute(monkeypatch):
    """Groq refuses a request whose prompt and answer cap pass tokens_per_minute, so the cap shrinks."""
    monkeypatch.setenv("TUGBOAT_PROVIDER", "groq")
    g = settings()["groq"]
    big = "<repository>\n<code_map>\n</code_map>\n" + "".join(
        f'<file path="src/m{i}.py">\n' + "\n".join(f"def f{i}_{j}(x):\n    return x + {j}\n" for j in range(200))
        + "\n</file>\n" for i in range(9)) + "</repository>"
    instructions = "You write specs. " * 400
    req = model.Model.request(None, "openai/gpt-oss-120b", [{"type": "text", "text": big},
                                                            {"type": "text", "text": instructions}],
                              "Fix f1_3.", SCHEMA, max_tokens=32000)
    sent = (sum(context.tokens(b["text"]) for b in req["system"]) + context.tokens("Fix f1_3.")
            + int(g["framing_tokens"]) + context.tokens(json.dumps(SCHEMA)))
    assert sent <= int(g["prompt_tokens"])
    assert sent + req["max_tokens"] <= int(g["tokens_per_minute"])
    assert req["max_tokens"] <= int(g["max_output_tokens"])


def test_an_answer_that_misses_the_schema_is_asked_again(monkeypatch):
    calls = []

    def post(body, timeout):
        calls.append(body)
        if len(calls) < 3:
            raise http_error(400, '{"error": {"message": "Generated JSON does not match the expected schema. '
                                  'Please adjust your prompt.", "code": "json_validate_failed"}}', {})
        return ANSWER, {}

    monkeypatch.setattr(groq, "post", post)
    resp, _ = groq.send(request())
    assert len(calls) == 3 and resp["text"] == '{"side": "tests"}'


def test_an_answer_that_keeps_missing_the_schema_is_an_error(monkeypatch):
    def post(body, timeout):
        raise http_error(400, '{"error": {"message": "Generated JSON does not match the expected schema."}}', {})

    monkeypatch.setattr(groq, "post", post)
    with pytest.raises(model.ModelError, match="does not match"):
        groq.send(request())


def test_an_answer_cut_off_before_its_json_is_whole_is_asked_again():
    assert groq.schema_miss("max completion tokens reached before generating a valid document: the output was "
                            "truncated to fit max_completion_tokens")
    assert not groq.schema_miss("Rate limit reached for model")


def test_groq_errors_never_show_the_organization_id(monkeypatch):
    def post(body, timeout):
        raise http_error(413, '{"error": {"message": "Request too large for model `openai/gpt-oss-120b` in '
                              'organization `org_01abcDEF23` on tokens per minute (TPM): Limit 8000"}}', {})

    monkeypatch.setattr(groq, "post", post)
    with pytest.raises(model.ModelError) as e:
        groq.send(request())
    assert "org_<hidden>" in str(e.value) and "org_01abcDEF23" not in str(e.value)
    assert groq.hide("organization `org_x1` and org_Y2.") == "organization `org_<hidden>` and org_<hidden>."
