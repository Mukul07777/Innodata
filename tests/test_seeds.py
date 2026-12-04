"""Tugboat's own tests for the Seed Miner's first sort (no network)."""

from tugboat.seeds import mentions, sort_snapshot


def item(number, title, labels=(), body="", pr=False, reactions=0, comments=0):
    return {"number": number, "title": title, "body": body, "labels": list(labels), "is_pull_request": pr,
            "reactions": reactions, "comments": comments, "created_at": "2026-01-02T00:00:00Z",
            "html_url": f"https://github.com/o/r/issues/{number}"}


SNAP = {"fetched_at": "now", "items": [
    item(10, "Support FORCE_COLOR", ["help output"], reactions=5),
    item(11, "Fix typo in docs", ["docs"]),
    item(12, "Typing for decorators", ["typing", "parsing"]),
    item(13, "Crash when option is empty", ["parsing"]),
    item(14, "Download config over HTTP"),
    item(20, "Add FORCE_COLOR support", body="Implements #10, see also #999", pr=True),
]}


def test_mentions_find_issue_numbers_but_not_urls():
    assert mentions("fixes #10 and #11, not http://x/#12") == {10, 11}


def test_sort_keeps_features_drops_docs_only_and_flags_hints():
    rows = {r["number"]: r for r in sort_snapshot(SNAP)}
    assert set(rows) == {10, 11, 12, 13, 14}  # the pull request is set aside
    assert rows[10]["status"] == "candidate" and rows[10]["part_guess"] == "help"
    assert rows[10]["hints"] == ["open pull request: #20"]
    assert rows[11]["status"] == "dropped" and rows[11]["reason"] == "documentation only"
    assert rows[12]["status"] == "candidate"  # typing plus a code label stays
    assert "title sounds like a bug report" in rows[13]["hints"]
    assert "may need network access" in rows[14]["hints"]
