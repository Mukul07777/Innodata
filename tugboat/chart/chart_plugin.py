"""pytest plugin for the cartographer, run inside the task image: every test's outcome, which
functions of the package each test runs, and which lines any test runs. Standard library and
pytest only; uses sys.monitoring (Python 3.12+).

    TUGBOAT_CHART_OUT   where to write the raw JSON
    TUGBOAT_CHART_SRC   the package's source folder (default /app/click/src/)
    TUGBOAT_CHART_ROOT  paths are reported relative to this (default /app/click/)
"""

import json
import os
import platform
import sys
import time

import pytest

OUT = os.environ["TUGBOAT_CHART_OUT"]
SRC = os.environ.get("TUGBOAT_CHART_SRC", "/app/click/src/")
ROOT = os.environ.get("TUGBOAT_CHART_ROOT", "/app/click/")
MON = sys.monitoring
TOOL = MON.COVERAGE_ID

outcomes: dict[str, str] = {}
functions: dict[str, set[str]] = {}
lines: dict[str, set[int]] = {}
counts = {"collected": 0, "deselected": 0}
current = "<collection>"
started = time.monotonic()


def _start(code, offset):
    name = code.co_filename
    if name.startswith(SRC):
        functions.setdefault(current, set()).add(f"{name[len(ROOT):]}::{code.co_qualname}")
    return MON.DISABLE


def _line(code, line):
    name = code.co_filename
    if name.startswith(SRC):
        lines.setdefault(name[len(ROOT):], set()).add(line)
    return MON.DISABLE


# Start at import, not in pytest_configure: pytest loads the suite's conftest.py (which imports the
# package) before configure, and the package's import-time lines must be counted too.
MON.use_tool_id(TOOL, "tugboat-chart")
MON.register_callback(TOOL, MON.events.PY_START, _start)
MON.register_callback(TOOL, MON.events.LINE, _line)
MON.set_events(TOOL, MON.events.PY_START | MON.events.LINE)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    global current
    current = item.nodeid
    MON.restart_events()  # every test sees every function and line once
    try:
        return (yield)
    finally:
        current = "<between tests>"


def pytest_deselected(items):
    counts["deselected"] += len(items)


def pytest_collection_finish(session):
    counts["collected"] = len(session.items)


def pytest_runtest_logreport(report):
    if report.when == "call" or report.outcome != "passed":
        if hasattr(report, "wasxfail"):
            outcome = "xfailed" if report.skipped else "xpassed"
        else:
            outcome = report.outcome
        if outcomes.get(report.nodeid) != "failed":
            outcomes[report.nodeid] = outcome


def pytest_sessionfinish(session, exitstatus):
    MON.set_events(TOOL, 0)
    MON.free_tool_id(TOOL)
    raw = {
        "python": platform.python_version(),
        "pytest": pytest.__version__,
        "exit_status": int(exitstatus),
        "seconds": round(time.monotonic() - started, 2),
        **counts,
        "outcomes": outcomes,
        "functions": {k: sorted(v) for k, v in functions.items()},
        "lines": {k: sorted(v) for k, v in lines.items()},
    }
    with open(OUT, "w") as f:
        json.dump(raw, f)
