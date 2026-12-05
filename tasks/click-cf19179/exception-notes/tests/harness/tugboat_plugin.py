"""Records the outcome of every test by its exact node id, for score.py."""

import json
import os

RESULTS = {}


def pytest_runtest_logreport(report):
    if report.when == "call" or report.outcome != "passed":
        if RESULTS.get(report.nodeid) != "failed":
            RESULTS[report.nodeid] = report.outcome


def pytest_sessionfinish(session, exitstatus):
    with open(os.environ["TUGBOAT_RESULTS"], "w") as f:
        json.dump(RESULTS, f, indent=1, sort_keys=True)
