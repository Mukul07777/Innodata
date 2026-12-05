"""The Seed Miner: a saved snapshot of the repository's open requests, then a first sort.

    tugboat seeds             sort the saved snapshot into candidates
    tugboat seeds --refresh   fetch a new snapshot first (GitHub's public API, no login needed)

    seeds/<repo>/snapshot.json      every open issue and pull request, as fetched (the saved input)
    seeds/<repo>/candidates.jsonl   one line per issue: kept or dropped, with the reason and hints

This first sort needs no model. It drops pull requests, docs-only and typing-only issues, guesses the
part of the repository from labels, and flags hints for the model's triage: an open pull request that
mentions the issue (the feature may land upstream soon), wording that sounds like a bug report, and
words that suggest network access. Issue text is written by strangers: it is data, never instructions.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from pathlib import Path

from tugboat.config import settings


def label_parts() -> dict[str, str]:
    """The repository's issue labels -> part, from tugboat.toml [parts] <part>.labels."""
    return {lab: part for part, p in settings()["parts"].items() for lab in p.get("labels", [])}


def drop_only() -> dict[str, str]:
    """Labels that alone mean "not a code change" -> the reason ([seeds] drop_labels)."""
    return dict(settings().get("seeds", {}).get("drop_labels", {}))

BUGGY = re.compile(r"\b(bug|crash(es)?|broken|regression|incorrect(ly)?|wrong|doesn'?t work|does not work|"
                   r"not working|traceback|fails?|failing|unexpected(ly)?)\b", re.I)
NETWORK = re.compile(r"\b(http|https|download|upload|network|socket|url|api key)\b", re.I)


def fetch(owner: str, name: str, say=print) -> dict:
    """Every open issue and pull request. GITHUB_TOKEN, if set, raises the rate limit."""
    items, page = [], 1
    headers = {"User-Agent": "tugboat-seed-miner", "Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    api = settings()["repo"]["issues_api"]
    while page <= int(settings().get("seeds", {}).get("max_pages", 30)):
        req = urllib.request.Request(api.format(owner=owner, name=name, page=page), headers=headers)
        with urllib.request.urlopen(req, timeout=60) as r:
            batch = json.load(r)
        if not batch:
            break
        items += batch
        page += 1
    say(f"  fetched {len(items)} open issues and pull requests")
    keep = ("number", "title", "body", "created_at", "updated_at", "comments", "html_url")
    out = []
    for i in items:
        row = {k: i.get(k) for k in keep}
        row["labels"] = sorted(label["name"] for label in i.get("labels", []))
        row["reactions"] = (i.get("reactions") or {}).get("total_count", 0)
        row["is_pull_request"] = "pull_request" in i
        out.append(row)
    return {"fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "repo": f"{owner}/{name}", "items": out}


def mentions(text: str | None) -> set[int]:
    return {int(n) for n in re.findall(r"(?<![\w/])#(\d{1,6})\b", text or "")}


def sort_snapshot(snap: dict) -> list[dict]:
    """One row per issue: status (candidate or dropped), reason, part guess and hints."""
    prs = [i for i in snap["items"] if i["is_pull_request"]]
    pr_mentions: dict[int, list[int]] = {}
    for pr in prs:
        for n in mentions(pr["title"]) | mentions(pr["body"]):
            pr_mentions.setdefault(n, []).append(pr["number"])
    rows = []
    drop, label_part = drop_only(), label_parts()
    for i in sorted((i for i in snap["items"] if not i["is_pull_request"]), key=lambda i: i["number"]):
        labels = set(i["labels"])
        code_labels = labels - set(drop)
        hints = []
        if i["number"] in pr_mentions:
            hints.append("open pull request: " + ", ".join(f"#{n}" for n in sorted(pr_mentions[i["number"]])))
        if BUGGY.search(i["title"] or ""):
            hints.append("title sounds like a bug report")
        if NETWORK.search(i["title"] or ""):
            hints.append("may need network access")
        dropped = next((why for lab, why in drop.items() if lab in labels and not code_labels), None)
        parts = sorted({label_part[lab] for lab in labels if lab in label_part})
        rows.append({
            "number": i["number"], "title": i["title"], "url": i["html_url"], "labels": i["labels"],
            "part_guess": parts[0] if len(parts) == 1 else ("several: " + ", ".join(parts) if parts else None),
            "interest": i["reactions"] + i["comments"], "created": (i["created_at"] or "")[:10],
            "status": "dropped" if dropped else "candidate", "reason": dropped, "hints": hints,
        })
    return rows


def run(folder: Path, url: str, refresh: bool = False, say=print) -> dict:
    owner, name = url.rstrip("/").split("/")[-2:]
    folder.mkdir(parents=True, exist_ok=True)
    snap_file = folder / "snapshot.json"
    if refresh or not snap_file.exists():
        say(f"Fetching the open issues of {owner}/{name} ...")
        snap = fetch(owner, name, say)
        snap_file.write_text(json.dumps(snap, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    else:
        snap = json.loads(snap_file.read_text(encoding="utf-8"))
    rows = sort_snapshot(snap)
    with open(folder / "candidates.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    kept = [r for r in rows if r["status"] == "candidate"]
    return {"fetched_at": snap["fetched_at"], "issues": len(rows),
            "pull_requests": sum(i["is_pull_request"] for i in snap["items"]),
            "candidates": len(kept), "dropped": len(rows) - len(kept), "rows": rows}
