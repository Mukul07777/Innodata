"""Groq's API (OpenAI-compatible chat completions): Tugboat's model stations on open models.

Used when tugboat.toml [models] provider is "groq", or when it is "auto" and .env has GROQ_API_KEY
but no Claude key. Every request keeps the run log's one shape (the Messages API's), so resume and
replay work the same; this module translates it on the way out:

  - the system blocks become one system message (Groq has no cache breakpoints to set);
  - a JSON schema becomes response_format json_schema, with strict decoding on the models that
    support it (every property required, no extra ones), else JSON object mode plus the schema;
  - effort becomes reasoning_effort on the models that accept it.

Rate limits: a 429 with a short wait is waited out, up to [groq] max_wait_seconds in all; a longer
one (such as the daily token cap) raises RateLimited, which every command reports as waiting, so the
same run resumes later. The limits Groq last reported are kept in LIMITS.

Standard library only (urllib), so it needs no extra package.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request

from tugboat.ledger import Usage

LIMITS: dict[str, dict[str, str]] = {}  # model -> the x-ratelimit-* headers of its last answer


def config() -> dict:
    """tugboat.toml [groq]: the API's base URL, the models, which of them decode strictly against a
    JSON schema (strict_models) and the reasoning efforts each family accepts (reasoning_effort)."""
    from tugboat.config import settings

    return settings()["groq"]


def url(endpoint: str = "chat/completions") -> str:
    return config()["base_url"].rstrip("/") + "/" + endpoint


def strict(schema: dict) -> dict:
    """The schema as strict decoding wants it: every object lists all its properties as required and
    allows no others. (Claude's structured outputs accept the original; this is Groq's rule.)"""
    out = dict(schema)
    if isinstance(out.get("properties"), dict):
        out["properties"] = {k: strict(v) for k, v in out["properties"].items()}
        out["required"] = list(out["properties"])
        out["additionalProperties"] = False
    if isinstance(out.get("items"), dict):
        out["items"] = strict(out["items"])
    for key in ("anyOf", "oneOf", "allOf"):
        if isinstance(out.get(key), list):
            out[key] = [strict(s) for s in out[key]]
    return out


def body_of(request: dict) -> dict:
    """The chat-completions body for one run-log request."""
    model = request["model"]
    system = "\n\n".join(b["text"] for b in request.get("system", []) if b.get("text"))
    messages = [{"role": "system", "content": system}] if system else []
    for m in request["messages"]:
        content = m["content"] if isinstance(m["content"], str) else "".join(b.get("text", "") for b in m["content"])
        messages.append({"role": m["role"], "content": content})
    g = config()
    body = {"model": model, "messages": messages,
            "max_completion_tokens": request.get("max_tokens") or int(g["max_output_tokens"])}
    cfg = request.get("output_config", {})
    fmt = cfg.get("format")
    if fmt:
        if model in g["strict_models"]:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "answer", "strict": True, "schema": strict(fmt["schema"])}}
        else:
            body["response_format"] = {"type": "json_object"}
            messages[0 if system else len(messages) - 1]["content"] += (
                "\n\nAnswer with one JSON object that matches this JSON schema, and nothing else:\n"
                + json.dumps(fmt["schema"]))
    for prefix, allowed in g["reasoning_effort"].items():
        if model.startswith(prefix) and cfg.get("effort"):
            effort = g["effort"].get(cfg["effort"], cfg["effort"])  # [groq.effort]
            if effort in allowed:
                body["reasoning_effort"] = effort
    return body


def seconds(text: str | None) -> float | None:
    """'7.66s', '2m59.56s', '1h2m3s', '450ms' or '30' (retry-after) as seconds."""
    if not text:
        return None
    text = text.strip()
    try:
        return float(text)
    except ValueError:
        pass
    total, found = 0.0, False
    for value, unit in re.findall(r"([\d.]+)(ms|h|m|s)", text):
        found = True
        total += float(value) * {"ms": 0.001, "h": 3600, "m": 60, "s": 1}[unit]
    return total if found else None


def keep_limits(model: str, headers) -> None:
    if headers is None:
        return
    seen = {k.lower(): v for k, v in headers.items() if k.lower().startswith("x-ratelimit-") or k.lower() == "retry-after"}
    if seen:
        LIMITS[model] = seen


ORG_ID = re.compile(r"\borg_[A-Za-z0-9]+")


def hide(text: str) -> str:
    """Groq's error messages name the account's organization id; it never reaches a log or a file."""
    return ORG_ID.sub("org_<hidden>", text)


def reason(body: str) -> str:
    try:
        return hide(str(json.loads(body)["error"]["message"]))
    except (ValueError, KeyError, TypeError):
        return hide(body.strip()[:300])


def schema_miss(why: str) -> bool:
    """Groq's refusal of an answer that does not match the JSON schema (json_validate_failed), that
    was cut off at max_completion_tokens before the JSON was whole, that is not JSON at all, or that
    called one of gpt-oss's built-in tools Tugboat never offers (measured 6 Dec 2026: "Tool choice is
    none, but model called a tool"); asked again, the answer differs."""
    w = why.lower()
    return any(s in w for s in ("does not match the expected schema", "failed to validate json",
                                "json_validate_failed", "max completion tokens reached",
                                "failed to generate json", "tool choice is none"))


def post(body: dict, timeout: float) -> tuple[dict, dict]:
    """One request; returns (answer, headers) or raises urllib.error.HTTPError / URLError."""
    req = urllib.request.Request(url(), data=json.dumps(body).encode("utf-8"), method="POST", headers={
        "Authorization": f"Bearer {os.environ.get('GROQ_API_KEY', '')}",
        "Content-Type": "application/json", "User-Agent": "tugboat/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8")), dict(r.headers.items())


def send(request: dict) -> tuple[dict, Usage]:
    """One call, with waits for short rate limits."""
    from tugboat.config import settings
    from tugboat.model import ModelError, RateLimited

    g = settings()["groq"]
    body = body_of(request)
    model = body["model"]
    budget, waited, misses, drops = float(g["max_wait_seconds"]), 0.0, 0, 0
    for attempt in range(10 + int(g["schema_retries"]) + int(g["network_retries"])):
        try:
            data, headers = post(body, float(g["timeout_seconds"]))
            keep_limits(model, headers)
            break
        except urllib.error.HTTPError as e:
            keep_limits(model, e.headers)
            why = reason(e.read().decode("utf-8", "replace"))
            if e.code == 413 or (e.code == 400 and "too large" in why.lower()):
                raise ModelError(f"Groq: this request is larger than your plan allows ({why}). Lower "
                                 "[groq] tokens_per_minute in tugboat.toml to your plan's limit (`tugboat groq` "
                                 "shows it).") from e
            if e.code == 400 and schema_miss(why) and misses < int(g["schema_retries"]):
                misses += 1  # Groq checks the answer against the schema and refuses it: ask again
                continue
            if e.code == 429 or e.code >= 500:
                wait = seconds(e.headers.get("retry-after") if e.headers else None) or min(60.0, 2.0 ** attempt)
                if waited + wait > budget:
                    raise RateLimited(f"Groq's limit is reached for {model} ({why}); it frees up in about "
                                      f"{wait:.0f} s. Rerun the same run to resume.") from e
                time.sleep(wait)
                waited += wait
                continue
            raise ModelError(f"Groq answered {e.code}: {why}") from e
        except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError) as e:
            drops += 1  # a dropped or refused connection: wait and send again ([groq] network_retries)
            if drops > int(g["network_retries"]):
                raise ModelError(f"Groq could not be reached: {hide(str(getattr(e, 'reason', e)))}") from e
            wait = min(float(g["max_wait_seconds"]) / 4, 2.0 ** drops)
            time.sleep(wait)
            waited += wait
    else:
        raise RateLimited(f"Groq kept refusing {model}; rerun the same run later to resume.")
    choice = data["choices"][0]
    text = (choice.get("message") or {}).get("content") or ""
    stop = {"length": "max_tokens", "content_filter": "refusal"}.get(choice.get("finish_reason"), "end_turn")
    u = data.get("usage") or {}
    cached = ((u.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0
    usage = Usage(input_tokens=max(0, (u.get("prompt_tokens") or 0) - cached), cache_read_tokens=cached,
                  cache_write_tokens=0, output_tokens=u.get("completion_tokens") or 0)
    return {"text": text, "stop_reason": stop, "model": data.get("model", model), "request_id": data.get("id")}, usage


def probe(model: str) -> dict:
    """The account's limits for one model, read from the headers of a one-token request."""
    body = {"model": model, "messages": [{"role": "user", "content": "Say ok."}], "max_completion_tokens": 1}
    try:
        _, headers = post(body, 60)
    except urllib.error.HTTPError as e:
        keep_limits(model, e.headers)
        return {"model": model, "error": f"{e.code}: {reason(e.read().decode('utf-8', 'replace'))}",
                **LIMITS.get(model, {})}
    keep_limits(model, headers)
    return {"model": model, **LIMITS.get(model, {})}


# ---------------------------------------------------------------------- the daily budget guard


def spent_today(model: str, runs_dir=None, now: float | None = None) -> list[tuple[float, int]]:
    """(time, tokens) of every answered call to `model` in the last 24 hours, oldest first, across every
    run log on this machine. Groq's headers report only the minute's tokens, so the day is counted here.
    Requests Groq refused are not in the logs, so this counts a little low; [groq] daily_share leaves
    the margin."""
    import glob
    import sqlite3
    from datetime import datetime

    from tugboat.config import path

    now = now or time.time()
    since = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now - 86400))
    rows: list[tuple[float, int]] = []
    for f in glob.glob(str((runs_dir or path("runs")) / "*" / "ledger.sqlite")):
        try:
            con = sqlite3.connect(f"file:{f}?mode=ro", uri=True, timeout=5)
            try:
                got = con.execute("SELECT at, COALESCE(input_tokens,0)+COALESCE(cache_read_tokens,0)"
                                  "+COALESCE(output_tokens,0) FROM calls WHERE model = ? AND at >= ?",
                                  (model, since)).fetchall()
            finally:
                con.close()
        except sqlite3.Error:
            continue
        rows += [(datetime.strptime(at, "%Y-%m-%dT%H:%M:%S").timestamp(), int(n or 0)) for at, n in got]
    return sorted(rows)


def allowance(model: str) -> int:
    """The tokens Tugboat lets itself use on one model in any 24 hours: [groq] daily_tokens (the plan's
    cap) times daily_share, so the key always keeps some of its day for anything else."""
    g = config()
    return int(int(g.get("daily_tokens", 200000)) * float(g.get("daily_share", 0.8)))


def guard(model: str, runs_dir=None, now: float | None = None) -> None:
    """Raise RateLimited, before any request is sent, when `model` has used its allowance in the last
    24 hours; the wait is until enough of the oldest calls have aged out to fit one more request."""
    from tugboat.model import RateLimited

    now = now or time.time()
    rows = spent_today(model, runs_dir, now)
    used, cap = sum(n for _, n in rows), allowance(model)
    reserve = int(config().get("tokens_per_minute", 8000))  # the most one request can take
    if used + reserve <= cap:
        return
    over, freed, wait = used + reserve - cap, 0, 86400.0
    for at, n in rows:
        freed += n
        if freed >= over:
            wait = max(60.0, at + 86400 - now)
            break
    raise RateLimited(f"Tugboat's own daily budget is reached for {model} ({used:,} of {cap:,} tokens in "
                      f"24 hours, [groq] daily_share of the plan's cap); it frees up in about {wait:.0f} s. "
                      "Rerun the same run to resume.")
