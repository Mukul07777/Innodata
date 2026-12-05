"""A small local server for the web app. Standard library only, so it runs anywhere Python does.

    GET /api/run      the run data in the web app's shape, built fresh from Tugboat's files
    GET /api/events   new run-log events as they are written (server-sent events)
    GET /api/reviews  every review item of every run, pending first, and whether a run is going
    POST /api/reviews/<id>?run=<run>   a person's decision: {"action", "reason", "edits", "keep"}
    POST /api/runs/<run>/continue      run `tugboat run --run <run>` in the background
    GET /...          the built web app (tugboat-ui/dist), if it has been built

It listens on 127.0.0.1 only: the data never leaves the machine.
"""

from __future__ import annotations

import json
import mimetypes
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from tugboat import export, review
from tugboat.config import ROOT, path, settings


def run_data() -> dict:
    return export.build(path("tasks"), path("evidence"), path("runs"), ROOT / "seeds" / settings()["repo"]["name"])


def latest_events_file() -> Path | None:
    runs = path("runs")
    marker = runs / "latest.txt"
    if not marker.exists():
        return None
    f = runs / marker.read_text(encoding="utf-8").strip() / "events.jsonl"
    return f if f.exists() else None


running: dict[str, subprocess.Popen] = {}  # runs continued from the web app, by name


def continuing() -> bool:
    """True while a run started by continue_run is still going."""
    return any(p.poll() is None for p in running.values())


def continue_run(run: str) -> tuple[int, dict]:
    """Start `tugboat run --run <run>` in the background; one at a time. (status code, JSON body)."""
    folder = path("runs") / run
    if "/" in run or "\\" in run or not (folder / "ledger.sqlite").exists():
        return 404, {"error": f"There is no run called '{run}'."}
    if continuing():
        return 409, {"error": "A run is already going. Wait for it to stop, then continue again."}
    log = open(folder / "continue.log", "ab")
    running[run] = subprocess.Popen([sys.executable, "-m", "tugboat", "run", "--run", run], cwd=ROOT, stdout=log,
                                    stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    log.close()
    return 200, {"started": True}


class Handler(BaseHTTPRequestHandler):
    dist: Path = ROOT / "tugboat-ui" / "dist"

    def log_message(self, fmt, *args):  # quiet: one line per request is noise here
        pass

    def send_body(self, code: int, body: bytes, kind: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802 (the name http.server expects)
        route = urlparse(self.path).path
        if route == "/api/run":
            try:
                body = json.dumps(run_data()).encode("utf-8")
                self.send_body(200, body, "application/json; charset=utf-8")
            except Exception as e:  # report, do not crash the server
                self.send_body(500, json.dumps({"error": str(e)}).encode(), "application/json")
        elif route == "/api/reviews":
            body = {"items": review.all_items(path("runs")), "running": continuing()}
            self.send_body(200, json.dumps(body).encode("utf-8"), "application/json; charset=utf-8")
        elif route == "/api/events":
            self.stream_events()
        else:
            self.serve_static(route)

    def do_POST(self):  # noqa: N802 (the name http.server expects)
        url = urlparse(self.path)
        origin = urlparse(self.headers.get("Origin") or "").hostname  # a web page elsewhere must not decide for you
        if origin not in (None, "127.0.0.1", "localhost"):
            return self.send_json(403, {"error": "Only pages served from this machine may send decisions."})
        parts = url.path.strip("/").split("/")
        if len(parts) == 3 and parts[:2] == ["api", "reviews"]:
            try:
                size = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(size).decode("utf-8") or "{}")
            except ValueError:
                return self.send_json(400, {"error": "The decision was not valid JSON."})
            run = (parse_qs(url.query).get("run") or [None])[0]
            return self.send_json(*review.post_decision(path("runs"), parts[2], run, body))
        if len(parts) == 4 and parts[:2] == ["api", "runs"] and parts[3] == "continue":
            return self.send_json(*continue_run(parts[2]))
        self.send_json(404, {"error": "There is nothing at this address."})

    def send_json(self, code: int, body: dict) -> None:
        self.send_body(code, json.dumps(body).encode("utf-8"), "application/json; charset=utf-8")

    def stream_events(self) -> None:
        """Send each new line of the latest run's events.jsonl as it appears, following new runs."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        current = latest_events_file()
        offset = current.stat().st_size if current else 0
        last_beat = time.monotonic()
        try:
            while True:
                newest = latest_events_file()
                if newest != current:
                    current, offset = newest, 0
                if current and current.stat().st_size > offset:
                    with open(current, "rb") as f:
                        f.seek(offset)
                        chunk = f.read()
                    offset += len(chunk)
                    for line in chunk.decode("utf-8", "replace").splitlines():
                        if line.strip():
                            self.wfile.write(f"data: {line}\n\n".encode("utf-8"))
                    self.wfile.flush()
                elif time.monotonic() - last_beat > 15:
                    self.wfile.write(b": still here\n\n")
                    self.wfile.flush()
                    last_beat = time.monotonic()
                time.sleep(1)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    def serve_static(self, route: str) -> None:
        dist = self.dist.resolve()
        if not (dist / "index.html").exists():
            msg = b"The web app is not built yet. Run: tugboat ui (or npm run build in tugboat-ui)."
            return self.send_body(404, msg, "text/plain; charset=utf-8")
        target = (dist / route.lstrip("/")).resolve()
        if not target.is_relative_to(dist) or not target.is_file():
            target = dist / "index.html"  # the app's own router handles every page address
        kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if kind.startswith("text/") or kind in ("application/javascript", "application/json"):
            kind += "; charset=utf-8"
        self.send_body(200, target.read_bytes(), kind)


def serve(port: int = 0, say=print) -> None:
    port = port or int(settings()["ui"]["port"])
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    say(f"Tugboat is serving its run data at http://127.0.0.1:{port}/api/run (Ctrl+C stops it).")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def serve_in_background(port: int = 0) -> threading.Thread:
    t = threading.Thread(target=serve, kwargs={"port": port, "say": lambda *_: None}, daemon=True)
    t.start()
    return t
