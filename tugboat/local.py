"""A model on this machine, through Ollama (ollama.com): no key, no cost, no daily limit.

Used when tugboat.toml [models] provider is "local", or for one run with
`tugboat run --provider local`. Requests keep the run log's one shape (the Messages API's), so resume
and replay work as on the other providers; this module translates them for Ollama's /api/chat:

  - the system blocks become one system message;
  - a JSON schema becomes Ollama's `format`, which constrains decoding to the schema, so the answer
    always parses;
  - [local] context_tokens becomes num_ctx (Ollama's own default window is too small for code), and
    the answer's cap becomes num_predict.

The repository context is cut to [local] prompt_tokens, as on Groq, because a small model's window
holds less than whole modules (tugboat.model.fit_for_window).

Standard library only (urllib). If Ollama is not running, a call raises NeedsKey, which every command
reports as waiting, not failed: start Ollama and rerun the same run.
"""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request

from tugboat.ledger import Usage


def config() -> dict:
    """tugboat.toml [local]."""
    from tugboat.config import settings

    return settings()["local"]


def url(endpoint: str) -> str:
    return config()["base_url"].rstrip("/") + "/api/" + endpoint


def get(endpoint: str, timeout: float = 3.0) -> dict | None:
    """One GET to Ollama; None when it is not running."""
    try:
        with urllib.request.urlopen(url(endpoint), timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError, ValueError):
        return None


def running() -> bool:
    return get("version") is not None


def pulled() -> list[str]:
    """The models downloaded into Ollama (empty when it is not running)."""
    tags = get("tags") or {}
    return [m["name"] for m in tags.get("models", [])]


def has(model: str) -> bool:
    names = pulled()
    return model in names or (":" not in model and f"{model}:latest" in names)


def body_of(request: dict) -> dict:
    """The /api/chat body for one run-log request."""
    c = config()
    system = "\n\n".join(b["text"] for b in request.get("system", []) if b.get("text"))
    messages = [{"role": "system", "content": system}] if system else []
    for m in request["messages"]:
        content = m["content"] if isinstance(m["content"], str) else "".join(b.get("text", "") for b in m["content"])
        messages.append({"role": m["role"], "content": content})
    body = {"model": request["model"], "messages": messages, "stream": False,
            "options": {"num_ctx": int(c["context_tokens"]),
                        "num_predict": int(request.get("max_tokens") or c["max_output_tokens"]),
                        "temperature": float(c.get("temperature", 0.2))},
            "keep_alive": c.get("keep_alive", "30m")}
    if c.get("gpu_layers") is not None:  # layers on the GPU; more than the model has puts all of it there
        body["options"]["num_gpu"] = int(c["gpu_layers"])
    fmt = request.get("output_config", {}).get("format")
    if fmt:
        body["format"] = fmt["schema"]
        # the schema constrains the decoding; saying it in words as well helps a small model fill it well
        messages[-1]["content"] += ("\n\nAnswer with one JSON object that matches this JSON schema, and nothing "
                                    "else:\n" + json.dumps(fmt["schema"]))
    return body


def send(request: dict) -> tuple[dict, Usage]:
    """One call to the local model."""
    from tugboat.model import ModelError, NeedsKey

    c = config()
    body = body_of(request)
    model = body["model"]
    req = urllib.request.Request(url("chat"), data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "tugboat/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=float(c["timeout_seconds"])) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        why = e.read().decode("utf-8", "replace")
        try:
            why = json.loads(why)["error"]
        except (ValueError, KeyError, TypeError):
            why = why.strip()[:300]
        if e.code == 404 or "not found" in str(why).lower():
            raise NeedsKey(f"the local model {model} is not downloaded yet: ollama pull {model}") from e
        raise ModelError(f"Ollama answered {e.code}: {why}") from e
    except (urllib.error.URLError, http.client.HTTPException, ConnectionError) as e:
        raise NeedsKey("Ollama is not running on this machine: start it (the Ollama app, or `ollama serve`), "
                       "then rerun the same run") from e
    except TimeoutError as e:
        raise ModelError(f"the local model took longer than [local] timeout_seconds = {c['timeout_seconds']}") from e
    text = (data.get("message") or {}).get("content") or ""
    stop = "max_tokens" if data.get("done_reason") == "length" else "end_turn"
    usage = Usage(input_tokens=int(data.get("prompt_eval_count") or 0), cache_read_tokens=0, cache_write_tokens=0,
                  output_tokens=int(data.get("eval_count") or 0))
    return {"text": text, "stop_reason": stop, "model": data.get("model", model), "request_id": None}, usage
