"""Review stops: places where a run waits for a person's decision.

A stop writes one item file, runs/<run>/review/<id>.json. The person decides (the `tugboat review`
command or the web app's Review page); the decision is written into the same file, and the run, when
it is run again, reads it and goes on. The pipeline, the command and the server all use this module.

Stops, in the order a seed meets them: seeds (the run's list, before any seed is worked), spec (the
task statement), patch (the reference patch) and dock (the checked task, before it is written into
the tasks folder).
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from tugboat import explain
from tugboat.config import settings

STOPS = ("seeds", "spec", "patch", "dock")
EDITABLE = ("title", "summary", "interface", "requirements", "examples", "out_of_scope")
lock = threading.Lock()


class ReviewError(ValueError):
    """A decision that cannot be taken: the message says why in plain words."""

    status = 400


class NotFound(ReviewError):
    status = 404


class AlreadyDecided(ReviewError):
    status = 409


def stamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def review_settings(auto: bool = False) -> dict:
    """{"mode", "stops"} from tugboat.toml [review]; `auto` turns every stop off for this run."""
    cfg = settings().get("review", {})
    if auto:
        return {"mode": "auto", "stops": []}
    return {"mode": cfg.get("mode", "auto"), "stops": list(cfg.get("stops", []))}


# ---------------------------------------------------------------------- files


def folder_of(run_dir: Path) -> Path:
    return Path(run_dir) / "review"


def item_file(run_dir: Path, item_id: str) -> Path:
    if not item_id or "/" in item_id or "\\" in item_id or ".." in item_id:
        raise NotFound(f"'{item_id}' is not a review item")
    return folder_of(run_dir) / f"{item_id}.json"


def write_json(file: Path, body: dict) -> None:
    tmp = file.with_name(file.name + ".tmp")
    tmp.write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, file)


def write_item(run_dir: Path, item: dict) -> bool:
    """Write a new item; False (and nothing changed) when one with this id exists already."""
    file = item_file(run_dir, item["id"])
    with lock:
        if file.exists():
            return False
        file.parent.mkdir(parents=True, exist_ok=True)
        write_json(file, item)
    return True


def read(run_dir: Path, item_id: str) -> dict | None:
    file = item_file(run_dir, item_id)
    if not file.exists():
        return None
    return json.loads(file.read_text(encoding="utf-8"))


def load(item_id: str, run_dir: Path) -> dict:
    item = read(run_dir, item_id)
    if item is None:
        raise NotFound(f"There is no review item '{item_id}' in run {Path(run_dir).name}.")
    return item


def items(run_dir: Path) -> list[dict]:
    """Every item of a run, oldest first."""
    found = []
    for f in folder_of(run_dir).glob("*.json"):
        try:
            found.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(found, key=lambda i: (i.get("created", ""), i["id"]))


def pending(run_dir: Path) -> list[dict]:
    return [i for i in items(run_dir) if not i.get("decision")]


def run_folders(runs_dir: Path) -> list[Path]:
    """Run folders, newest first (by when the run log last changed)."""
    folders = [p for p in Path(runs_dir).glob("*") if (p / "ledger.sqlite").exists()]
    return sorted(folders, key=lambda p: (p / "ledger.sqlite").stat().st_mtime, reverse=True)


def all_items(runs_dir: Path) -> list[dict]:
    """Every item of every run: pending first, newest run first, oldest item first inside a run."""
    out = []
    for folder in run_folders(runs_dir):
        out += items(folder)
    return sorted(out, key=lambda i: bool(i.get("decision")))  # stable: keeps the run order


def default_run(runs_dir: Path) -> Path | None:
    """The run to look at when none is named: the newest run that made tasks (it has seeds in its
    settings) or review items, else None."""
    marker = Path(runs_dir) / "latest.txt"
    named = [marker.read_text(encoding="utf-8").strip()] if marker.exists() else []
    candidates = [Path(runs_dir) / n for n in named] + run_folders(runs_dir)
    for f in candidates:
        if (f / "ledger.sqlite").exists() and ((f / "pipeline.json").exists() or folder_of(f).exists()
                                               or (f / "work" / "outcomes").exists()):
            return f
    return None


def find(runs_dir: Path, item_id: str, run: str | None = None) -> tuple[Path, dict]:
    """The run folder and item with this id: in the named run, else the newest run that has it."""
    folders = [Path(runs_dir) / run] if run else run_folders(runs_dir)
    for f in folders:
        item = read(f, item_id) if f.exists() else None
        if item is not None:
            return f, item
    raise NotFound(f"There is no review item '{item_id}'" + (f" in run {run}." if run else "."))


# ---------------------------------------------------------------------- deciding


def check_edits(edits) -> dict:
    if not isinstance(edits, dict) or not edits:
        raise ReviewError("Choose what to change: the title, summary, interface, requirements, examples or what is out of scope.")
    bad = sorted(set(edits) - set(EDITABLE))
    if bad:
        raise ReviewError(f"You can edit {', '.join(EDITABLE)}; not {', '.join(bad)}.")
    for key in ("title", "summary", "interface"):
        if key in edits and not (isinstance(edits[key], str) and edits[key].strip()):
            raise ReviewError(f"The {key} cannot be empty.")
    if "examples" in edits and not (isinstance(edits["examples"], list)
                                    and all(isinstance(x, str) and x.strip() for x in edits["examples"])):
        raise ReviewError("The examples must be a list of code snippets (an empty list removes them).")
    for key in ("requirements", "out_of_scope"):
        if key in edits:
            v = edits[key]
            if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
                raise ReviewError(f"The {key.replace('_', ' ')} must be a list of non-empty lines.")
            if key == "requirements" and not v:
                raise ReviewError("A task needs at least one requirement.")
    return {k: edits[k] for k in EDITABLE if k in edits}


def check_keep(item: dict, keep) -> list[int]:
    numbers = {int(s["number"]) for s in item["content"]["seeds"]}
    try:
        keep = [int(k) for k in keep]
    except (TypeError, ValueError):
        raise ReviewError("The issues to keep must be a list of issue numbers.") from None
    unknown = sorted(set(keep) - numbers)
    if unknown:
        raise ReviewError(f"Issue(s) {', '.join(map(str, unknown))} are not in this list.")
    if not keep:
        raise ReviewError("Keep at least one issue, or reject the list.")
    return keep


def decide(item_id: str, run_dir: Path, action: str, reason: str = "", edits=None, keep=None) -> dict:
    """Write a person's decision into an item and return the item. Raises ReviewError (bad input),
    NotFound or AlreadyDecided; an item is never decided twice."""
    with lock:
        item = load(item_id, run_dir)
        if item.get("decision"):
            raise AlreadyDecided(f"'{item_id}' was already decided ({item['decision']['action']}); "
                                 "a decision cannot be changed.")
        if action not in item["choices"]:
            raise ReviewError(f"'{action}' is not a choice here. Choose one of: {', '.join(item['choices'])}.")
        reason = (reason or "").strip()
        if action in ("reject", "redo") and not reason:
            raise ReviewError("Say why, in a few words: it is written into the run log.")
        clean_edits, clean_keep = None, None
        if action == "edit":
            clean_edits = check_edits(edits)
        elif action == "approve" and item["stop"] == "seeds" and keep is not None:
            clean_keep = check_keep(item, keep)
        item["decision"] = {"action": action, "reason": reason, "at": stamp(), "edits": clean_edits,
                            "keep": clean_keep}
        write_json(item_file(run_dir, item_id), item)
    return item


def post_decision(runs_dir: Path, item_id: str, run: str | None, body) -> tuple[int, dict]:
    """What the server answers to a decision sent from the web app: (status code, JSON body)."""
    try:
        if not isinstance(body, dict):
            raise ReviewError("Send the decision as a JSON object: action, reason, edits, keep.")
        folder, _ = find(runs_dir, item_id, run)
        item = decide(item_id, folder, str(body.get("action") or ""), str(body.get("reason") or ""),
                      body.get("edits"), body.get("keep"))
        return 200, {"item": item}
    except ReviewError as e:
        return e.status, {"error": str(e)}


def apply_spec_edits(spec: dict, edits: dict | None) -> dict:
    """A copy of a spec with a person's edits: new title, summary, interface, examples, out of scope, and requirement texts
    (types are kept by position; added ones are "core")."""
    new = json.loads(json.dumps(spec))
    edits = edits or {}
    for key in ("title", "summary", "interface", "examples", "out_of_scope"):
        if key in edits:
            new[key] = edits[key]
    if "requirements" in edits:
        old = spec["requirements"]
        new["requirements"] = [{"id": f"R{i}", "type": old[i - 1]["type"] if i <= len(old) else "core",
                                "text": " ".join(text.split())} for i, text in enumerate(edits["requirements"], 1)]
    return new


# ---------------------------------------------------------------------- building items


def base_item(run: str, seed: str | None, task: str, stop: str, item_id: str, title: str, summary: str,
              check: list[str], choices: list[str], content: dict) -> dict:
    return {"id": item_id, "run": run, "seed": seed, "task": task, "stop": stop, "created": stamp(),
            "title": title, "summary": summary, "what_to_check": check, "choices": choices, "content": content,
            "decision": None}


def seeds_item(run: str, seeds: list[dict]) -> dict:
    rows = [{"number": s["number"], "title": s.get("title", ""), "url": s.get("url") or "", "part": s.get("part", ""),
             "kind": s.get("change_kind") or s.get("kind") or "", "reason": s.get("reason", ""),
             "difficulty_guess": s.get("difficulty_guess", ""), "interest": s.get("interest", 0)} for s in seeds]
    return base_item(
        run, None, "", "seeds", "run.seeds", "Check the requests Tugboat wants to turn into tasks",
        f"This run starts from {len(rows)} real feature requests from the library's GitHub page, picked so that "
        "no part of the library takes too many. Nothing is made until you approve. After you decide, the run "
        "writes a task statement for each request you keep.",
        ["Are these requests worth turning into tasks?", "Is any of them a bug report or something that cannot be "
         "tested without a network or a screen?", "Drop the ones you do not want and keep the rest."],
        ["approve", "reject"], {"seeds": rows})


def spec_item(run: str, key: str, name: str, seed: dict, spec: dict, instruction: str) -> dict:
    flagged = sum(len(r.get("issues") or []) for r in spec.get("critic", [])[-1:])
    check = ["Does each requirement say one clear thing that a test could check?",
             "Is anything the request asked for missing, or anything you did not want included?",
             "Does the statement describe what to build without giving away how to write it?"]
    if flagged:
        check.insert(0, f"The ambiguity checker still flagged {explain.plural(flagged, 'unclear point')}: read them below.")
    return base_item(
        run, key, name, "spec", f"{key}.spec", f"Check the task statement for {name}",
        f"Tugboat read the request \"{seed.get('title', '')}\" and wrote this task statement for it, "
        f"with {explain.plural(len(spec['requirements']), 'numbered requirement')}. Hidden tests will be "
        "written from the requirements alone. After you approve, Tugboat writes the code change and the tests.",
        check, ["approve", "reject", "edit"],
        {"issue": {"number": seed.get("number"), "title": seed.get("title", ""), "url": seed.get("url") or "",
                   "body_excerpt": (seed.get("body") or "")[:1500]},
         "instruction": instruction,
         "requirements": [{"id": r["id"], "type": r["type"], "text": r["text"]} for r in spec["requirements"]],
         "interface": spec.get("interface", ""), "out_of_scope": list(spec.get("out_of_scope") or []),
         "critic": [{"clear": bool(c.get("clear")), "issues": c.get("issues", [])} for c in spec.get("critic", [])]})


def patch_item(run: str, key: str, name: str, b: dict, n: int = 1) -> dict:
    from tugboat.export import patch_files

    attempts = b.get("attempts")
    plan = ""
    if isinstance(attempts, list):
        plan = next((a.get("plan", "") for a in reversed(attempts) if isinstance(a, dict) and a.get("plan")), "")
        attempts = len(attempts)
    repo = settings()["repo"]["name"]
    again = "" if n == 1 else f" This is attempt {n} after your advice."
    return base_item(
        run, key, name, "patch", f"{key}.patch" if n == 1 else f"{key}.patch-{n}", f"Check the code change for {name}",
        f"Tugboat wrote this change to {repo} as the task's reference solution: the answer an agent is "
        f"measured against. It was built in {explain.plural(attempts or 1, 'attempt')}.{again} After you approve, "
        "Tugboat writes the hidden tests without looking at it.",
        ["Does the change do what the statement says, and nothing more?", "Is it a change you would accept in the "
         "library?", "Not happy with it? Choose 'redo' and say what to do differently."],
        ["approve", "reject", "redo"],
        {"patch": b["patch"], "files": patch_files(b["patch"]), "plan": plan, "attempts": attempts or 1,
         "old_tests": f"All of {repo}'s own tests still pass with this change."})


def dock_item(run: str, key: str, name: str, res: dict, task: Path) -> dict:
    checks = []
    for g in res["gates"]:
        code = g["gate"].split()[0]
        checks.append({"code": code, "name": explain.GATES.get(code, g["gate"]), "passed": bool(g["passed"]),
                       "pending": bool(g["pending"]),
                       "plain": explain.check_sentence(code, g["detail"], g["passed"], g["pending"])})

    def count(folder: str) -> int:
        return sum(len(re.findall(r"^def test_", f.read_text(encoding="utf-8"), re.M))
                   for f in (task / "tests" / folder).glob("test_*.py"))

    patch = (task / "solution" / "solution.patch")
    waiting = [c["code"] for c in checks if c["pending"]]
    return base_item(
        run, key, name, "dock", f"{key}.dock", f"Approve {name} before it is added to your tasks",
        f"{name} passed its checks" + (f" except {', '.join(waiting)}, which is still waiting" if waiting else "")
        + ". Approving writes the task and its evidence into the tasks folder; rejecting leaves nothing behind.",
        ["Read the check results below: each says what it proved for this task.",
         "Read the final statement once more as an agent would.", "Approve only a task you would hand to an agent."],
        ["approve", "reject"],
        {"checks": checks, "feature_tests": count("feature"), "guard_tests": count("guard"),
         "instruction": (task / "instruction.md").read_text(encoding="utf-8"),
         "patch_lines": patch.read_text(encoding="utf-8").count("\n") if patch.exists() else 0})


# ---------------------------------------------------------------------- showing items


def paint(text: str, colour: str, on: bool) -> str:
    return f"\033[{colour}m{text}\033[0m" if on else text


def diff_text(patch: str, on: bool) -> str:
    lines = []
    for line in patch.splitlines():
        colour = ("32" if line.startswith("+") and not line.startswith("+++") else
                  "31" if line.startswith("-") and not line.startswith("---") else "36" if line.startswith("@@") else "")
        lines.append(paint(line, colour, on) if colour else line)
    return "\n".join(lines)


def describe(item: dict, colour: bool = False) -> str:
    """An item as a block of plain text for the terminal."""
    c = item["content"]
    out = [paint(f"{item['title']}  [{item['id']}]", "1", colour), "", item["summary"], "", "What to check:"]
    out += [f"  - {x}" for x in item["what_to_check"]]
    out.append("")
    if item["stop"] == "seeds":
        for s in c["seeds"]:
            out.append(f"  #{s['number']:<6} {s['part']:<16} {s['title']}")
            if s.get("reason"):
                out.append(f"          why: {s['reason']}")
    elif item["stop"] == "spec":
        out += ["The task statement:", "", c["instruction"].rstrip()]
        flagged = [i for r in c["critic"] for i in r["issues"]][-5:] if c["critic"] and not c["critic"][-1]["clear"] else []
        for i in flagged:
            out.append(f"\n  Unclear (checker): {i.get('requirement', '')}: {i.get('problem', '')}")
    elif item["stop"] == "patch":
        out += [f"Files: " + ", ".join(f"{p} (+{a} -{r})" for p, a, r in c["files"])]
        if c.get("plan"):
            out += ["Plan: " + c["plan"]]
        out += [c["old_tests"], "", diff_text(c["patch"], colour).rstrip()]
    elif item["stop"] == "dock":
        for k in c["checks"]:
            mark = "wait" if k["pending"] else "ok  " if k["passed"] else "FAIL"
            out.append(f"  {mark} {k['code']} {k['name']}: {k['plain']}")
        out.append(f"\n  {explain.plural(c['feature_tests'], 'feature test')}, {explain.plural(c['guard_tests'], 'guard test')}, "
                   f"a {c['patch_lines']}-line reference patch.")
    d = item.get("decision")
    if d:
        out += ["", f"Decided {d['at']}: {d['action']}" + (f" ({d['reason']})" if d.get("reason") else "")]
    return "\n".join(out)


# ---------------------------------------------------------------------- status


def outcomes(run_dir: Path) -> list[tuple[dict, float]]:
    """What became of each seed of a run, with when it was written: from the files the run writes as
    it goes, else from its finished report."""
    rows = [(json.loads(f.read_text(encoding="utf-8")), f.stat().st_mtime)
            for f in sorted((Path(run_dir) / "work" / "outcomes").glob("*.json"))]
    report = Path(run_dir) / "pipeline.json"
    if not rows and report.exists():
        body = json.loads(report.read_text(encoding="utf-8"))
        rows = [(r, report.stat().st_mtime) for r in body.get("results", [])]
    return rows


def status_lines(run_dir: Path) -> list[str]:
    """A plain-English report of a run: one line per seed, what waits for the person, what waits for
    the model provider, and the one command to run next."""
    name = Path(run_dir).name
    rows = outcomes(run_dir)
    todo = pending(run_dir)
    out = [f"Run {name}: {explain.plural(len(rows), 'seed')} so far."] if rows else [f"Run {name} has not worked on any seed yet."]
    # a waiting seed's sentence names the wait Groq gave when it stopped, which is stale by now: the
    # clock time it frees up comes below, so the sentence leaves the duration out
    out += [f"  {explain.status_sentence(r, since=t)}" for r, t in rows]
    if todo:
        out += ["", f"Waiting for your decision ({len(todo)}):"]
        out += [f"  {i['id']}: {i['title']}  ->  {explain.COMMAND} review {i['id']}" for i in todo]
    limited = [(r, t) for r, t in rows if r.get("status") == "waiting" and explain.wait_seconds(r.get("reason", ""))]
    if limited:
        out += ["", "Paused by the model provider's usage limit:"]
        for r, t in limited:
            free = t + explain.wait_seconds(r["reason"])
            out.append(f"  {r.get('task') or r.get('seed')}: frees up around {time.strftime('%H:%M', time.localtime(free))}"
                       f" (in about {explain.duration(max(0, int(free - time.time())))} from now)")
    waiting_other = [r for r, _ in rows if r.get("status") == "waiting" and not explain.wait_seconds(r.get("reason", ""))]
    done = [r for r, _ in rows if r.get("status") in ("docked", "rebuilt")]
    again = f"{explain.COMMAND} run --run {name}"
    if todo:
        nxt = f"{explain.COMMAND} review (decide what is waiting for you), then {again}"
    elif limited:
        nxt = f"{again} (once the limit has freed up; it carries on where it stopped)"
    elif waiting_other:
        nxt = f"{again} (after adding the model key to the .env file)"
    elif done:
        nxt = f"{explain.COMMAND} ui (see the finished tasks in the web app)"
    elif rows:
        nxt = f"{explain.COMMAND} log {name} (see what happened, step by step)"
    else:
        nxt = f"{explain.COMMAND} run --run {name}"
    return out + ["", f"Next: {nxt}"]
