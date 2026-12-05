"""Tugboat's own tests for the web app's run data (no Docker, no network)."""

from tugboat.config import ROOT, path
from tugboat.export import build, feed, patch_files, task_row

PATCH = """diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1,2 +1,3 @@
 keep
-old
+new
+more
"""


def test_patch_files_count_added_and_removed_lines():
    assert patch_files(PATCH) == [["a.py", 2, 1]]


def ev(task, stage, kind, message, at="2026-12-04T10:00:00"):
    return {"at": at, "task": task, "stage": stage, "kind": kind, "message": message, "data": {}}


def test_feed_marks_ready_only_after_all_eight_checks_and_skips_non_tasks():
    eight = ", ".join(f"G{i} ok" for i in range(8))
    events = [
        ev("t", "gates", "pass", "t passed every check: G0 ok, G1 ok, G2 ok, G3 ok, G4 ok, G5 ok"),
        ev("t", "gates", "pass", f"t passed every check: {eight}"),
        ev("t", "gates", "fail", "t failed a check: G0 ok, G1 ok, G2 ok, G3 ok, G4 ok, G5 ok, G6 wait, G7 ok"),
        ev("t", "gates", "fail", "t failed a check: G0 ok, G1 FAIL, G2 ok, G3 ok, G4 ok, G5 ok, G6 ok, G7 ok"),
        ev("chart", "census", "done", "chart: census done"),
    ]
    rows = feed(events, {"t"})
    assert [r[2] for r in rows] == ["rejected", "run", "ready", "run"]  # newest first
    assert rows[1][3].startswith("t passed every check so far")  # a wait is not a failure


def test_the_hero_task_row_matches_its_evidence():
    row = task_row(ROOT / "tasks/click-cf19179/no-color-env", path("evidence"), {"no-color-env"})
    assert row["hero"] and row["issue"] == 3022 and row["part"] == "Terminal output"
    assert len(row["marks"]) == 8 and len(row["vals"]) == 8
    assert len(row["tests"]) == len(row["req"]) == 6
    assert all(row["tests"]), "every rule has at least one test"


def test_build_works_without_any_run_logs(tmp_path):
    d = build(path("tasks"), path("evidence"), tmp_path / "no-runs", ROOT / "seeds" / "click")
    assert d["feed"] == [] and d["run"]["started"] == "--:--"
    ids = [t["id"] for t in d["tasks"]]
    assert "no-color-env" in ids and ids == sorted(ids)
