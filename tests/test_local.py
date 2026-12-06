"""The local provider (tugboat/local.py): requests translated for Ollama, against a fake Ollama server."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from tugboat import local, model
from tugboat.config import settings

SCHEMA = {"type": "object", "properties": {"plan": {"type": "string"}}, "required": ["plan"]}


@pytest.fixture
def ollama(monkeypatch):
    """A fake Ollama on a free port: records each /api/chat body and answers {"plan": "ok"}."""
    seen: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def answer(self, code: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/api/version":
                self.answer(200, {"version": "test"})
            elif self.path == "/api/tags":
                self.answer(200, {"models": [{"name": "qwen2.5-coder:7b"}]})
            else:
                self.answer(404, {"error": "no"})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body)
            if body["model"] != "qwen2.5-coder:7b":
                self.answer(404, {"error": f"model '{body['model']}' not found"})
                return
            self.answer(200, {"model": body["model"], "message": {"role": "assistant", "content": '{"plan": "ok"}'},
                              "done_reason": "stop", "prompt_eval_count": 120, "eval_count": 7})

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    cfg = {**settings()["local"], "base_url": f"http://127.0.0.1:{server.server_port}"}
    monkeypatch.setattr(local, "config", lambda: cfg)
    monkeypatch.setenv("TUGBOAT_PROVIDER", "local")
    yield seen
    server.shutdown()


def test_a_request_goes_to_ollama_with_the_schema_and_the_window(ollama):
    req = {"model": "qwen2.5-coder:7b", "max_tokens": 500, "system": [{"type": "text", "text": "You build."}],
           "messages": [{"role": "user", "content": "Do it."}],
           "output_config": {"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}}}
    resp, usage = local.send(req)
    body = ollama[0]
    assert body["format"] == SCHEMA and body["stream"] is False
    assert body["options"]["num_ctx"] == int(settings()["local"]["context_tokens"])
    assert body["options"]["num_predict"] == 500
    assert body["messages"][0] == {"role": "system", "content": "You build."}
    assert json.loads(resp["text"]) == {"plan": "ok"} and resp["stop_reason"] == "end_turn"
    assert (usage.input_tokens, usage.output_tokens) == (120, 7)
    assert local.running() and local.has("qwen2.5-coder:7b") and not local.has("other:1b")


def test_the_local_provider_needs_no_key_and_reads_its_own_table(ollama, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert model.provider() == "local" and model.has_key() and model.windowed()
    assert model.model_id("generator") == settings()["local"]["generator"]


def test_a_model_not_downloaded_or_a_stopped_ollama_is_waiting_not_failed(ollama, monkeypatch):
    req = {"model": "missing:1b", "max_tokens": 10, "messages": [{"role": "user", "content": "hi"}]}
    with pytest.raises(model.NeedsKey, match="ollama pull missing:1b"):
        local.send(req)
    monkeypatch.setattr(local, "config", lambda: {**settings()["local"], "base_url": "http://127.0.0.1:9"})
    with pytest.raises(model.NeedsKey, match="Ollama is not running"):
        local.send({**req, "model": "qwen2.5-coder:7b"})
