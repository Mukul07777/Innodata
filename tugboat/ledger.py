"""The run log (ledger): every step, model call, token and dollar of a run.

    runs/<run>/ledger.sqlite   events, steps (for resume) and model calls (the replay cache)
    runs/<run>/events.jsonl    the same events, one JSON object per line, for people and the web app
    runs/latest.txt            the name of the newest run

Resume: a step that finished is recorded with its result, so a rerun of the same run skips it.
Replay: open a ledger with replay_from=<an older ledger.sqlite>, and every model call is answered
from the older ledger's recorded responses, so a run rebuilds without API keys. A call that was
never recorded raises ReplayMiss instead of reaching the network.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, started TEXT, mode TEXT, replay_from TEXT, settings TEXT);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, run TEXT, at TEXT, task TEXT, stage TEXT, kind TEXT, message TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS steps (
    run TEXT, task TEXT, stage TEXT, status TEXT, started TEXT, finished TEXT, seconds REAL, result TEXT,
    PRIMARY KEY (run, task, stage));
CREATE TABLE IF NOT EXISTS calls (
    key TEXT PRIMARY KEY, run TEXT, at TEXT, task TEXT, stage TEXT, model TEXT, request TEXT, response TEXT,
    input_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER, output_tokens INTEGER,
    cost_usd REAL, seconds REAL);
"""


class ReplayMiss(LookupError):
    """A replayed run asked for a model call that the recorded run never made."""


@dataclass
class Usage:
    input_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def request_key(request: dict) -> str:
    """The same request always gives the same key, whatever the order of its fields."""
    canon = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def cost_usd(model: str, usage: Usage, prices: dict) -> float:
    """Dollars for one call. prices[model] = {input, output} per million tokens; cache reads and
    writes are priced as shares of the input price (prices["cache_read"], prices["cache_write"])."""
    p = prices.get(model)
    if not p:
        return 0.0
    per_in = p["input"] / 1e6
    return (usage.input_tokens * per_in
            + usage.cache_read_tokens * per_in * prices.get("cache_read", 0.1)
            + usage.cache_write_tokens * per_in * prices.get("cache_write", 1.25)
            + usage.output_tokens * p["output"] / 1e6)


class Ledger:
    def __init__(self, folder: Path, run: str, replay_from: Path | None = None, prices: dict | None = None,
                 settings: dict | None = None):
        self.folder, self.run, self.prices = folder, run, prices or {}
        self.replaying = replay_from is not None
        folder.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(folder / "ledger.sqlite", check_same_thread=False)
        self.db.executescript(SCHEMA)
        if replay_from is not None:
            if not Path(replay_from).exists():
                raise FileNotFoundError(f"no ledger at {replay_from}")
            self.db.execute("ATTACH DATABASE ? AS src", (str(replay_from),))  # only ever read
        self.lock = threading.Lock()
        self.jsonl = open(folder / "events.jsonl", "a", encoding="utf-8")
        with self.lock, self.db:
            self.db.execute("INSERT OR IGNORE INTO runs VALUES (?, ?, ?, ?, ?)",
                            (run, now(), "replay" if self.replaying else "live",
                             str(replay_from) if replay_from else None, json.dumps(settings or {})))

    # ------------------------------------------------------------------ opening

    @classmethod
    def create(cls, runs_dir: Path, run: str | None = None, **kw) -> Ledger:
        """Open a run's ledger, new or existing (to resume), and mark it as the latest run."""
        run = run or time.strftime("%Y%m%d-%H%M%S")
        runs_dir.mkdir(parents=True, exist_ok=True)
        (runs_dir / "latest.txt").write_text(run + "\n", encoding="utf-8")
        return cls(runs_dir / run, run, **kw)

    @staticmethod
    def find(runs_dir: Path, run: str | None = None) -> Path:
        """The folder of a run, or of the latest run."""
        run = run or (runs_dir / "latest.txt").read_text(encoding="utf-8").strip()
        folder = runs_dir / run
        if not (folder / "ledger.sqlite").exists():
            raise FileNotFoundError(f"no run log at {folder}")
        return folder

    def close(self) -> None:
        self.jsonl.close()
        self.db.close()

    def __enter__(self) -> Ledger:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------------ events

    def event(self, task: str | None, stage: str | None, kind: str, message: str, **data: Any) -> None:
        at = now()
        row = {"at": at, "run": self.run, "task": task, "stage": stage, "kind": kind, "message": message, "data": data}
        with self.lock, self.db:
            self.db.execute("INSERT INTO events (run, at, task, stage, kind, message, data) VALUES (?,?,?,?,?,?,?)",
                            (self.run, at, task, stage, kind, message, json.dumps(data, default=str)))
            self.jsonl.write(json.dumps(row, default=str) + "\n")
            self.jsonl.flush()

    def events(self, task: str | None = None, last: int | None = None) -> list[dict]:
        sql, args = "SELECT at, task, stage, kind, message, data FROM events WHERE run = ?", [self.run]
        if task:
            sql, args = sql + " AND task = ?", args + [task]
        rows = self.db.execute(sql + " ORDER BY id", args).fetchall()
        out = [{"at": r[0], "task": r[1], "stage": r[2], "kind": r[3], "message": r[4], "data": json.loads(r[5])}
               for r in rows]
        return out[-last:] if last else out

    # ------------------------------------------------------------------ steps (resume)

    def step_result(self, task: str, stage: str) -> Any | None:
        """The recorded result of a finished step, or None if it has not finished in this run."""
        row = self.db.execute("SELECT status, result FROM steps WHERE run = ? AND task = ? AND stage = ?",
                              (self.run, task, stage)).fetchone()
        return json.loads(row[1]) if row and row[0] == "done" else None

    def retry(self, task: str, stage: str, why: str) -> bool:
        """Let a finished step run again on the next resume (a person's choice, after a fix). The old
        result stays in the row, marked "retried", and the request is an event. False: no such step."""
        with self.lock, self.db:
            done = self.db.execute("UPDATE steps SET status = 'retried' WHERE run = ? AND task = ? AND stage = ? "
                                   "AND status = 'done'", (self.run, task, stage)).rowcount
        if done:
            self.event(task, stage, "review", f"{task}: you asked to run {stage} again: {why}")
        return bool(done)

    def _set_step(self, task, stage, status, started, finished, seconds, result) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO steps VALUES (?,?,?,?,?,?,?,?)",
                            (self.run, task, stage, status, started, finished, seconds,
                             json.dumps(result, default=str)))

    @contextmanager
    def step(self, task: str, stage: str) -> Iterator[dict]:
        """Time one pipeline step and record how it ended. Put the step's outcome in box["result"]
        (and optionally a one-line box["message"]); check step_result() first to skip finished work."""
        started, t0, box = now(), time.monotonic(), {}
        self._set_step(task, stage, "running", started, None, None, None)
        try:
            yield box
        except BaseException as e:
            secs = round(time.monotonic() - t0, 2)
            self._set_step(task, stage, "failed", started, now(), secs, {"error": repr(e)})
            self.event(task, stage, "error", f"{task}: {stage} failed: {e}", seconds=secs)
            raise
        secs = round(time.monotonic() - t0, 2)
        self._set_step(task, stage, "done", started, now(), secs, box.get("result"))
        kind = box.get("kind", "done")
        self.event(task, stage, kind, box.get("message") or f"{task}: {stage} done", seconds=secs)

    # ------------------------------------------------------------------ model calls (cache and replay)

    def _recorded(self, key: str) -> tuple | None:
        q = "SELECT response, model FROM {} WHERE key = ?"
        row = self.db.execute(q.format("calls"), (key,)).fetchone()
        if row is None and self.replaying:
            row = self.db.execute(q.format("src.calls"), (key,)).fetchone()
        return row

    def call(self, task: str | None, stage: str, request: dict,
             send: Callable[[dict], tuple[dict, Usage]]) -> dict:
        """One model call through the cache. `send` does the real call and returns (response, usage);
        it is never used for a request the ledger already holds, nor in replay mode."""
        key = request_key(request)
        hit = self._recorded(key)
        model = str(request.get("model", "?"))
        if hit is not None:
            old = json.loads(hit[0])
            # an answer cut off at max_tokens is no answer: a live run asks again (a model can loop once and
            # not the next time); a replay gives back what was recorded, so it fails the same way
            if self.replaying or old.get("stop_reason") != "max_tokens":
                self.event(task, stage, "cache", f"{model}: answered from the run log", key=key[:12])
                return old
            self.event(task, stage, "model", f"{model}: the recorded answer was cut off; asking again", key=key[:12])
        if self.replaying:
            raise ReplayMiss(f"{stage}: this {model} call was never recorded (key {key[:12]})")
        t0 = time.monotonic()
        response, usage = send(request)
        secs = round(time.monotonic() - t0, 2)
        cost = cost_usd(model, usage, self.prices)
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO calls VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (key, self.run, now(), task, stage, model, json.dumps(request, default=str),
                             json.dumps(response, default=str), usage.input_tokens, usage.cache_read_tokens,
                             usage.cache_write_tokens, usage.output_tokens, cost, secs))
        self.event(task, stage, "model", f"{model}: {usage.input_tokens + usage.cache_read_tokens} in, "
                   f"{usage.output_tokens} out, ${cost:.4f}", key=key[:12], usage=asdict(usage), cost=cost)
        return response

    def record(self, task: str | None, stage: str, request: dict, response: dict, usage: Usage,
               cost: float | None = None, seconds: float = 0.0) -> None:
        """Store a call made elsewhere (an agent trial in Harbor), so a replay can answer it too."""
        key = request_key(request)
        model = str(request.get("model", "?"))
        cost = cost_usd(model, usage, self.prices) if cost is None else cost
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO calls VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (key, self.run, now(), task, stage, model, json.dumps(request, default=str),
                             json.dumps(response, default=str), usage.input_tokens, usage.cache_read_tokens,
                             usage.cache_write_tokens, usage.output_tokens, cost, seconds))

    def recorded(self, request: dict) -> dict | None:
        """The recorded response to a request, from this run or the run being replayed."""
        hit = self._recorded(request_key(request))
        return json.loads(hit[0]) if hit is not None else None

    def spent(self, task: str | None = None) -> float:
        """Dollars this run has spent on model calls and agent trials, for one task or in all."""
        sql, args = "SELECT COALESCE(SUM(cost_usd), 0) FROM calls WHERE run = ?", [self.run]
        if task:
            sql, args = sql + " AND task = ?", args + [task]
        return float(self.db.execute(sql, args).fetchone()[0])

    def pin_provider(self, name: str) -> None:
        """Record that the run's model calls go to `name` from now on, so later resumes keep it."""
        body = self.settings()
        body.setdefault("pipeline", {})["provider"] = name
        with self.lock, self.db:
            self.db.execute("UPDATE runs SET settings = ? WHERE id = ?", (json.dumps(body), self.run))

    def settings(self) -> dict:
        row = self.db.execute("SELECT settings FROM runs WHERE id = ?", (self.run,)).fetchone()
        return json.loads(row[0]) if row and row[0] else {}

    # ------------------------------------------------------------------ reports

    def costs(self) -> list[dict]:
        """Calls, tokens, dollars and seconds per stage and model, for the Costs page."""
        rows = self.db.execute(
            "SELECT stage, model, COUNT(*), SUM(input_tokens), SUM(cache_read_tokens), SUM(cache_write_tokens),"
            " SUM(output_tokens), SUM(cost_usd), SUM(seconds) FROM calls WHERE run = ? GROUP BY stage, model"
            " ORDER BY MIN(at)", (self.run,)).fetchall()
        keys = ("stage", "model", "calls", "input_tokens", "cache_read_tokens", "cache_write_tokens",
                "output_tokens", "cost_usd", "seconds")
        return [dict(zip(keys, r)) for r in rows]

    def step_times(self) -> list[dict]:
        rows = self.db.execute("SELECT task, stage, status, seconds FROM steps WHERE run = ? ORDER BY started",
                               (self.run,)).fetchall()
        return [{"task": t, "stage": s, "status": st, "seconds": sec} for t, s, st, sec in rows]
