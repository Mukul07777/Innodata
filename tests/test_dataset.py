"""The SWE-bench-style export: every finished task becomes one row with SWE-bench's fields."""

import json

from tugboat import dataset
from tugboat.config import path

FIELDS = {"instance_id", "repo", "base_commit", "environment_setup_commit", "version", "created_at",
          "problem_statement", "hints_text", "patch", "test_patch", "FAIL_TO_PASS", "PASS_TO_PASS"}


def test_every_task_is_a_row_with_swe_bench_fields():
    rows, skipped = dataset.build(path("tasks"))
    assert rows and not skipped
    for r in rows:
        assert FIELDS <= set(r) and r["repo"] == "pallets/click" and len(r["base_commit"]) == 40
        f2p, p2p = json.loads(r["FAIL_TO_PASS"]), json.loads(r["PASS_TO_PASS"])
        assert f2p and p2p and not set(f2p) & set(p2p)
        # the hidden tests arrive as new files where the test ids say they run
        added = {line.split(" b/")[1] for line in r["test_patch"].splitlines() if line.startswith("diff --git")}
        assert {t.split("::")[0] for t in f2p} <= added
        assert r["patch"].startswith("diff --git") and "tests/" not in r["patch"].split("\n")[0]


def test_ids_are_unique_and_name_the_task():
    rows, _ = dataset.build(path("tasks"))
    ids = [r["instance_id"] for r in rows]
    assert len(set(ids)) == len(ids) and all(i.startswith("pallets__click-") for i in ids)
