"""pytest plugin: record which lines of chosen files run during a test session (Python 3.12+).

    TUGBOAT_TRACE_FILES  path suffixes to watch, joined with os.pathsep (e.g. src/click/_compat.py)
    TUGBOAT_TRACE_OUT    where to write {suffix: [line, ...]} as JSON

Uses sys.monitoring, so it needs nothing outside the standard library. Each line location is
switched off after its first hit, which keeps the test run almost as fast as without it.
"""

import json
import os
import sys

TARGETS = [p for p in os.environ.get("TUGBOAT_TRACE_FILES", "").split(os.pathsep) if p]
SEEN: dict[str, set[int]] = {}
MON = sys.monitoring
TOOL = MON.COVERAGE_ID


def _line(code, line):
    name = code.co_filename.replace("\\", "/")
    for target in TARGETS:
        if name.endswith(target):
            SEEN.setdefault(target, set()).add(line)
            break
    return MON.DISABLE


def pytest_configure(config):
    MON.use_tool_id(TOOL, "tugboat-lines")
    MON.register_callback(TOOL, MON.events.LINE, _line)
    MON.set_events(TOOL, MON.events.LINE)


def pytest_unconfigure(config):
    MON.set_events(TOOL, 0)
    MON.free_tool_id(TOOL)
    with open(os.environ["TUGBOAT_TRACE_OUT"], "w") as f:
        json.dump({k: sorted(v) for k, v in SEEN.items()}, f)
