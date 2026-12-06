"""The Claude path end to end against a fake Anthropic server on this machine: the request Tugboat sends
(adaptive thinking, effort, the JSON schema, the refusal fallback) and how the streamed answer is read
back. No key and no network: the SDK talks to 127.0.0.1."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tugboat import model


def sse(*events: dict) -> bytes:
    return b"".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode() for e in events)


def answer(blocks: list[dict], stop: str = "end_turn") -> bytes:
    events = [{"type": "message_start", "message": {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 120, "output_tokens": 1,
                                                              "cache_read_input_tokens": 100}}}]
    for i, b in enumerate(blocks):
        if b["type"] == "text":
            events += [{"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}},
                       {"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": b["text"]}}]
        else:
            events.append({"type": "content_block_start", "index": i, "content_block": b})
        events.append({"type": "content_block_stop", "index": i})
    events += [{"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                "usage": {"output_tokens": 42}},
               {"type": "message_stop"}]
    return sse(*events)


@pytest.fixture
def fake_claude(monkeypatch):
    seen: dict = {}
    reply: dict = {"body": answer([{"type": "text", "text": '{"ok": true}'}])}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            seen["path"] = self.path
            seen["beta"] = self.headers.get("anthropic-beta", "")
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            body = reply["body"]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream" if b"event:" in body else "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-offline-test")
    monkeypatch.setenv("TUGBOAT_PROVIDER", "anthropic")
    yield seen, reply
    server.shutdown()


def test_request_is_what_opus_accepts(fake_claude):
    seen, _ = fake_claude
    m = model.Model.__new__(model.Model)
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"],
              "additionalProperties": False}
    req = model.Model.request(m, "claude-opus-5-5", model.system_blocks("<repository>x</repository>", "rules"),
                              "do it", schema)
    resp, usage = model.sdk_send(req)

    body = seen["body"]
    assert body["model"] == "claude-opus-5-5"
    assert body["thinking"] == {"type": "adaptive"}
    assert body["output_config"]["effort"] == "high"
    assert body["output_config"]["format"] == {"type": "json_schema", "schema": schema}
    assert body["stream"] is True
    for gone in ("temperature", "top_p", "top_k", "budget_tokens"):  # each returns a 400 on Opus 5.5
        assert gone not in body and gone not in body["thinking"]
    assert body["messages"][-1]["role"] == "user"  # no assistant prefill
    assert all(b["cache_control"] == {"type": "ephemeral"} for b in body["system"])
    assert body["fallbacks"] == "default" and model.FALLBACK_BETA in seen["beta"]

    assert json.loads(resp["text"]) == {"ok": True}
    assert resp["stop_reason"] == "end_turn" and not resp["fell_back"]
    assert usage.output_tokens == 42 and usage.cache_read_tokens == 100


def test_answer_after_a_fallback_is_the_fallback_models(fake_claude):
    _, reply = fake_claude
    reply["body"] = answer([{"type": "text", "text": "partial"},
                            {"type": "fallback", "from": {"model": "claude-opus-5-5"},
                             "to": {"model": "claude-opus-4-8"}},
                            {"type": "text", "text": '{"ok": true}'}])
    resp, _ = model.sdk_send({"model": "claude-opus-5-5", "max_tokens": 100, "system": [],
                              "messages": [{"role": "user", "content": "x"}]})
    assert resp["text"] == '{"ok": true}' and resp["fell_back"]


def test_key_check_spends_nothing(fake_claude):
    seen, reply = fake_claude
    reply["body"] = json.dumps({"input_tokens": 8}).encode()
    assert model.check_claude() == "claude-opus-5-5"
    assert seen["path"].startswith("/v1/messages/count_tokens")
