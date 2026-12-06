"""Every call Tugboat makes to a model, through the run log.

    model = Model(ledger)
    spec = model.json(task, "spec", model_id("generator"), system_blocks, prompt, schema)

A call is answered from the run log when the same request was made before (resume) or when the run
replays an older run (no API key needed). Otherwise it goes to the provider:

  - Claude (the default), through the Messages API: structured outputs (output_config.format), so
    every answer parses against its JSON schema, and prompt caching: the repository context comes
    first in the system prompt with a cache breakpoint, so every station that reads the same part
    of the library pays for it once;
  - Groq (tugboat/groq.py), for open models: the same request, translated, with the repository
    context cut down to the functions that matter most so each request fits the plan's tokens per
    minute ([groq] in tugboat.toml);
  - a model on this machine through Ollama (tugboat/local.py): no key and no limit, the context cut
    the same way to fit the small model's window ([local]).

Either way: a budget guard (no call starts once the run or the task has spent its share; the meter
counts model calls and agent trials alike) and a concurrency cap.

`provider()` picks the provider: tugboat.toml [models] provider, where "auto" takes Claude when its
key is in .env and Groq when only GROQ_API_KEY is. Without a key, a call that is not recorded raises
NeedsKey, which every command reports as "waiting" rather than "failed".
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable

from tugboat.ledger import Ledger, ReplayMiss, Usage

__all__ = ["Model", "NeedsKey", "RateLimited", "OverBudget", "ModelError", "ReplayMiss", "has_key", "system_blocks",
           "provider", "table", "model_id", "harbor_agent", "KEY_HINT"]

KEY_HINT = ("put ANTHROPIC_API_KEY (Claude) or GROQ_API_KEY (Groq) in .env, or use a model on this machine "
            "(tugboat run --provider local)")


class NeedsKey(RuntimeError):
    """A model call cannot be made now: no API key is set."""


class RateLimited(NeedsKey):
    """The provider's limit is reached for longer than Tugboat waits; rerunning the run resumes it."""


class OverBudget(RuntimeError):
    """The run or the task has spent its budget."""


class ModelError(RuntimeError):
    """The model refused, ran out of tokens, or answered something that does not parse."""


def claude_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def provider() -> str:
    """"anthropic", "groq" or "local". TUGBOAT_PROVIDER (set by replay, to match the recorded run) wins, then
    tugboat.toml [models] provider; "auto" takes Claude when its key is set, else Groq when its is."""
    from tugboat.config import settings

    choice = os.environ.get("TUGBOAT_PROVIDER") or settings()["models"]["provider"]
    if choice in ("anthropic", "groq", "local"):
        return choice
    if not claude_key() and os.environ.get("GROQ_API_KEY"):
        return "groq"
    return "anthropic"


def table() -> dict:
    """The current provider's table of tugboat.toml: [groq], [local], or [models] for Claude."""
    from tugboat.config import settings

    s = settings()
    return s[provider()] if provider() in ("groq", "local") else s["models"]


def windowed() -> bool:
    """True when each request must fit a token window smaller than the repository context (Groq's
    tokens per minute, a local model's context)."""
    return provider() in ("groq", "local")


def model_id(role: str) -> str:
    """The model for a role ("generator", "solver", "triage") with the current provider, from
    tugboat.toml; a role the provider's table leaves out falls back to its generator."""
    from tugboat.config import settings

    cfg = table()
    return cfg.get(role) or cfg["generator"]


def agent_kwarg(key: str, value) -> str:
    """One --ak key=value for Harbor, which reads the value as JSON when it parses."""
    return f"{key}={value if isinstance(value, str) else json.dumps(value)}"


def harbor_agent(role: str) -> tuple[str, list[str]]:
    """Harbor's agent and its arguments for a role, all from tugboat.toml: [models] harbor_agent
    (claude-code) on Claude, or [groq] harbor_agent (terminus-2, since claude-code only runs Claude
    models), with the provider's agent_kwargs."""
    from tugboat.config import settings

    cfg = table()
    extra = ["-m", f"{cfg['litellm_prefix']}/{model_id(role)}"]
    for key, value in cfg.get("agent_kwargs", {}).items():
        extra += ["--ak", agent_kwarg(key, value)]
    return cfg["harbor_agent"], extra


def fallbacks(model: str) -> list[str]:
    """The models that answer for `model` once it reaches its limit: [groq] fallback, Groq only."""
    from tugboat.config import settings

    if provider() != "groq":
        return []
    return [m for m in settings()["groq"].get("fallback", {}).get(model, []) if m != model]


def has_key() -> bool:
    if provider() == "local":
        return True  # no key: tugboat.local reports a stopped Ollama as waiting
    return bool(os.environ.get("GROQ_API_KEY")) if provider() == "groq" else claude_key()


def fit_for_window(system: list[dict], prompt: str, max_tokens: int, schema: dict | None = None
                 ) -> tuple[list[dict], int]:
    """Cut the repository context (the first system block) so the prompt fits the provider's prompt_tokens
    ([groq] or [local]), and
    cap the answer at what is left of [groq] tokens_per_minute: Groq refuses at once a request whose
    prompt and expected answer together pass the plan's per-minute limit, and it expects as long an
    answer as max_tokens allows (or as the model's recent answers, when they were shorter). The
    numbers come from tugboat.toml and Tugboat's own token estimate, never from live headers, so a
    replay rebuilds exactly the same requests."""
    from tugboat.agents.context import tokens, trim_context
    from tugboat.config import settings

    g = table()
    framing = int(g["framing_tokens"]) + (tokens(json.dumps(schema)) if schema else 0)
    if system and system[0]["text"].startswith("<repository"):
        rest = tokens(prompt) + sum(tokens(b["text"]) for b in system[1:]) + framing
        room = int(g["prompt_tokens"]) - rest
        system = [{**system[0], "text": trim_context(system[0]["text"], prompt, room)}, *system[1:]]
    sent = tokens(prompt) + sum(tokens(b["text"]) for b in system) + framing
    window = int(g.get("tokens_per_minute") or g["context_tokens"])  # Groq's minute, or a local model's context
    out = min(max_tokens, int(g["max_output_tokens"]), window - sent)
    return system, max(1, out)


def system_blocks(*texts: str) -> list[dict]:
    """System prompt blocks, each ending in a cache breakpoint. Put the most widely shared text first
    (the repository context), then the station's own instructions."""
    return [{"type": "text", "text": t, "cache_control": {"type": "ephemeral"}} for t in texts if t]


FALLBACK_BETA = "server-side-fallback-2026-07-01"


def sdk_send(request: dict) -> tuple[dict, Usage]:
    """One streamed call through the Anthropic SDK (long outputs never hit a request timeout).

    With [models] refusal_fallback = "default", a request the model declines is answered by the model
    Anthropic's API picks for that kind of decline, inside the same call; only the text after the last
    switch is the answer. The run log keeps the request as sent, so a replay matches it."""
    import anthropic

    from tugboat.config import settings

    client = anthropic.Anthropic(max_retries=4)
    fallback = settings()["models"].get("refusal_fallback", "")
    if fallback:
        stream = client.beta.messages.stream(**request, betas=[FALLBACK_BETA], fallbacks=fallback)
    else:
        stream = client.messages.stream(**request)
    with stream as s:
        message = s.get_final_message()
    blocks = list(message.content)
    switches = [i for i, b in enumerate(blocks) if b.type == "fallback"]
    if switches:
        blocks = blocks[switches[-1] + 1:]
    text = "".join(b.text for b in blocks if b.type == "text")
    u = message.usage
    usage = Usage(input_tokens=u.input_tokens or 0,
                  cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
                  cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
                  output_tokens=u.output_tokens or 0)
    return {"text": text, "stop_reason": message.stop_reason, "model": message.model,
            "request_id": getattr(message, "_request_id", None), "fell_back": bool(switches)}, usage


def check_claude() -> str:
    """Confirm the Claude key and the generator model without spending tokens: token counting is free.
    Returns the model it reached; raises the SDK's error (bad key, no access to the model) otherwise."""
    import anthropic

    model = settings_models()["generator"]
    anthropic.Anthropic(max_retries=2).messages.count_tokens(
        model=model, messages=[{"role": "user", "content": "ping"}])
    return model


def settings_models() -> dict:
    from tugboat.config import settings

    return settings()["models"]


class Model:
    def __init__(self, ledger: Ledger, budget_usd: float | None = None, task_budget_usd: float | None = None,
                 concurrency: int = 0, send: Callable[[dict], tuple[dict, Usage]] | None = None):
        from tugboat.config import settings

        budget = settings()["budget"]
        models = settings()["models"]
        concurrency = concurrency or int(models["concurrency"])
        self.ledger = ledger
        cap = os.environ.get("TUGBOAT_BUDGET_USD")  # a run's own cap, such as tugboat opus --budget
        self.budget = budget_usd if budget_usd is not None else float(cap or budget["usd_total"])
        self.task_budget = (task_budget_usd if task_budget_usd is not None
                            else float(budget["usd_per_ready_task"]) * 2)
        self.gate = threading.BoundedSemaphore(max(1, concurrency))
        self._send = send  # None: the current provider's API
        self.exhausted: set[str] = set()  # models that reached their limit in this run

    # ------------------------------------------------------------------ guards

    def check_budget(self, task: str | None) -> None:
        spent = self.ledger.spent()
        if spent >= self.budget:
            raise OverBudget(f"the run has spent ${spent:.2f} of its ${self.budget:.2f}")
        if task:
            mine = self.ledger.spent(task)
            if mine >= self.task_budget:
                raise OverBudget(f"{task} has spent ${mine:.2f} of its ${self.task_budget:.2f}")

    def send(self, task: str | None, request: dict) -> tuple[dict, Usage]:
        sender = self._send
        if sender is None:
            if not has_key():
                raise NeedsKey(f"this step calls a model: {KEY_HINT}")
            if provider() == "local":
                from tugboat import local

                sender = local.send
            elif provider() == "groq":
                from tugboat import groq

                groq.guard(request["model"])  # stop short of the plan's daily cap ([groq] daily_share)
                sender = groq.send
            else:
                sender = sdk_send
        self.check_budget(task)
        with self.gate:
            return sender(request)

    # ------------------------------------------------------------------ calls

    def request(self, model: str, system: list[dict], prompt: str, schema: dict | None,
                max_tokens: int = 0, effort: str = "") -> dict:
        from tugboat.config import settings

        models = settings()["models"]
        max_tokens = max_tokens or int(models["max_output_tokens"])
        effort = effort or models["effort"]
        if windowed():
            system, max_tokens = fit_for_window(system, prompt, max_tokens, schema)
        req = {"model": model, "max_tokens": max_tokens, "system": system,
               "messages": [{"role": "user", "content": prompt}],
               "thinking": {"type": "adaptive"}, "output_config": {"effort": effort}}
        if schema is not None:
            req["output_config"]["format"] = {"type": "json_schema", "schema": schema}
        return req

    def call(self, task: str | None, stage: str, req: dict) -> dict:
        """One request through the run log. On Groq, a model that has reached its limit (the daily
        token cap, counted per model) hands the request to the next model of [groq] fallback, so a
        run keeps going on another model's allowance instead of pausing until the cap frees up."""
        chain = [req["model"], *fallbacks(req["model"])]
        for i, m in enumerate(chain):
            last = i == len(chain) - 1
            if m in self.exhausted and not last:
                continue
            try:
                return self.ledger.call(task, stage, {**req, "model": m}, lambda r: self.send(task, r))
            except RateLimited:
                if last:
                    raise
                self.exhausted.add(m)
                self.ledger.event(task, stage, "wait", f"{m} reached its limit; {chain[i + 1]} answers instead")
            except ReplayMiss:  # the recorded run may have answered this on a fallback model
                if last:
                    raise
        raise RateLimited(f"{stage}: every model of the fallback chain has reached its limit")

    def text(self, task: str | None, stage: str, model: str, system: list[dict], prompt: str, **kw) -> str:
        req = self.request(model, system, prompt, None, **kw)
        resp = self.call(task, stage, req)
        return self._checked(resp, stage)

    def json(self, task: str | None, stage: str, model: str, system: list[dict], prompt: str, schema: dict,
             **kw) -> dict:
        req = self.request(model, system, prompt, schema, **kw)
        resp = self.call(task, stage, req)
        text = self._checked(resp, stage)
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise ModelError(f"{stage}: the answer is not valid JSON ({e})") from e

    @staticmethod
    def _checked(resp: dict, stage: str) -> str:
        reason = resp.get("stop_reason")
        if reason == "refusal":
            raise ModelError(f"{stage}: the model declined this request")
        if reason == "max_tokens":
            raise ModelError(f"{stage}: the answer was cut off at max_tokens")
        return resp.get("text", "")
