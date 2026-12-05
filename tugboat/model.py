"""Every call Tugboat makes to a Claude model, through the run log.

    model = Model(ledger)
    spec = model.json(task, "spec", "claude-opus-5-5", system_blocks, prompt, schema)

A call is answered from the run log when the same request was made before (resume) or when the run
replays an older run (no API key needed). Otherwise it goes to the Messages API with:

  - structured outputs (output_config.format), so every answer parses against its JSON schema;
  - prompt caching: the repository context comes first in the system prompt with a cache
    breakpoint, so every station that reads the same part of click pays for it once;
  - a budget guard: no call starts once the run or the task has spent its share (tugboat.toml
    [budget]); the meter counts model calls and agent trials alike;
  - a concurrency cap, so parallel tasks never send more than `concurrency` requests at once.

Without ANTHROPIC_API_KEY (or ANTHROPIC_AUTH_TOKEN) a call that is not recorded raises NeedsKey,
which the pipeline reports as "waiting" rather than "failed".
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable

from tugboat.ledger import Ledger, ReplayMiss, Usage

__all__ = ["Model", "NeedsKey", "OverBudget", "ModelError", "ReplayMiss", "has_key", "system_blocks"]


class NeedsKey(RuntimeError):
    """A model call is needed and no API key is set."""


class OverBudget(RuntimeError):
    """The run or the task has spent its budget."""


class ModelError(RuntimeError):
    """The model refused, ran out of tokens, or answered something that does not parse."""


def has_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def system_blocks(*texts: str) -> list[dict]:
    """System prompt blocks, each ending in a cache breakpoint. Put the most widely shared text first
    (the repository context), then the station's own instructions."""
    return [{"type": "text", "text": t, "cache_control": {"type": "ephemeral"}} for t in texts if t]


def sdk_send(request: dict) -> tuple[dict, Usage]:
    """One streamed call through the Anthropic SDK (long outputs never hit a request timeout)."""
    import anthropic

    client = anthropic.Anthropic(max_retries=4)
    with client.messages.stream(**request) as stream:
        message = stream.get_final_message()
    text = "".join(b.text for b in message.content if b.type == "text")
    u = message.usage
    usage = Usage(input_tokens=u.input_tokens or 0,
                  cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
                  cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
                  output_tokens=u.output_tokens or 0)
    return {"text": text, "stop_reason": message.stop_reason, "model": message.model,
            "request_id": getattr(message, "_request_id", None)}, usage


class Model:
    def __init__(self, ledger: Ledger, budget_usd: float | None = None, task_budget_usd: float | None = None,
                 concurrency: int = 4, send: Callable[[dict], tuple[dict, Usage]] | None = None):
        from tugboat.config import settings

        budget = settings().get("budget", {})
        self.ledger = ledger
        self.budget = budget_usd if budget_usd is not None else float(budget.get("usd_total", 250))
        self.task_budget = (task_budget_usd if task_budget_usd is not None
                            else float(budget.get("usd_per_ready_task", 10)) * 2)
        self.gate = threading.BoundedSemaphore(max(1, concurrency))
        self._send = send or sdk_send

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
        if not has_key() and self._send is sdk_send:
            raise NeedsKey("this step calls a model: put ANTHROPIC_API_KEY in .env")
        self.check_budget(task)
        with self.gate:
            return self._send(request)

    # ------------------------------------------------------------------ calls

    def request(self, model: str, system: list[dict], prompt: str, schema: dict | None,
                max_tokens: int = 32000, effort: str = "high") -> dict:
        req = {"model": model, "max_tokens": max_tokens, "system": system,
               "messages": [{"role": "user", "content": prompt}],
               "thinking": {"type": "adaptive"}, "output_config": {"effort": effort}}
        if schema is not None:
            req["output_config"]["format"] = {"type": "json_schema", "schema": schema}
        return req

    def text(self, task: str | None, stage: str, model: str, system: list[dict], prompt: str, **kw) -> str:
        req = self.request(model, system, prompt, None, **kw)
        resp = self.ledger.call(task, stage, req, lambda r: self.send(task, r))
        return self._checked(resp, stage)

    def json(self, task: str | None, stage: str, model: str, system: list[dict], prompt: str, schema: dict,
             **kw) -> dict:
        req = self.request(model, system, prompt, schema, **kw)
        resp = self.ledger.call(task, stage, req, lambda r: self.send(task, r))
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
