"""The web app's run data, built from what Tugboat really wrote: task folders, evidence files, run
logs and the seed snapshot. Same shape as tugboat-ui/src/data.js, so every page can show it.

Each task also carries `marks` (one state per check: p passed, f failed, w waiting) and `vals` (what
each check found), because real checks need not finish in order: G6 can wait for an API key while
G7 has passed.
"""

from __future__ import annotations

import json
import re
import time
import tomllib
from pathlib import Path

from tugboat import review
from tugboat.config import ROOT, settings
from tugboat.gates.g6_fairness import requirements, test_tags

CHECKS = ["G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7"]
KINDS = {"new-capability": "New capability", "new-rule": "New rule on old behaviour",
         "environment-rule": "New rule on old behaviour", "new-interaction": "New interaction",
         "opt-in": "Opt-in change", "opt-in-change": "Opt-in change"}
WAITING = {"G6": "Waiting for the API key: the second-model solve"}


def title_case(slug: str | None) -> str:
    text = (slug or "").replace("-", " ").strip()
    return text[:1].upper() + text[1:]


def part_title(part: str | None) -> str:
    """A part's name in the web app: tugboat.toml [parts] <part>.title, else the key in title case."""
    return settings().get("parts", {}).get(part or "", {}).get("title") or title_case(part)


def hhmm(stamp: str | None) -> str:
    m = re.search(r"(\d{2}):(\d{2})", stamp or "")
    return f"{m.group(1)}:{m.group(2)}" if m else "--:--"


def read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def patch_files(patch: str) -> list[list]:
    files: dict[str, list[int]] = {}
    current = None
    for line in patch.splitlines():
        if line.startswith("+++ "):
            current = line[4:].strip().removeprefix("b/")
            files.setdefault(current, [0, 0])
        elif current and line.startswith("+") and not line.startswith("+++"):
            files[current][0] += 1
        elif current and line.startswith("-") and not line.startswith("---"):
            files[current][1] += 1
    return [[f, a, r] for f, (a, r) in files.items()]


def check_value(code: str, gate: dict | None, task_tests: dict) -> str | None:
    if not gate or not gate.get("passed"):
        return None
    d = gate.get("detail", {})
    if code == "G0":
        return "No errors"
    if code == "G1":
        return "Scored 0.0"
    if code == "G2":
        n = len(d.get("rewards", []))
        return f"1.0 on {n} of {n} runs"
    if code == "G3":
        guards = sum(t["kind"] == "guard" for t in task_tests.values())
        return f"{d.get('fail_to_pass', 0)} feature, {guards} guard"
    if code in ("G4", "G5"):
        return str(d.get("caught", "")).replace(" of ", " of ") + " caught"
    if code == "G6":
        return f"{d.get('requirements', 0)} of {d.get('requirements', 0)} rules traced"
    if code == "G7":
        near = d.get("nearest")
        return f"Distance {near['distance']:.2f}" if near else "New upstream; first task"
    return "Passed"


def task_row(task: Path, evidence: Path, heroes: set[str], cols: list[str] | None = None) -> dict:
    meta = tomllib.loads((task / "task.toml").read_text(encoding="utf-8"))
    info, m = meta.get("task", {}), meta.get("metadata", {})
    instruction = (task / "instruction.md").read_text(encoding="utf-8")
    title = next((line[2:].strip() for line in instruction.splitlines() if line.startswith("# ")), task.name)
    tests = test_tags(task)
    reqs = requirements(instruction)
    req = [["f" if any(r in t["requirements"] and t["kind"] == "feature" for t in tests.values()) else "g", text]
           for r, text in reqs.items()]
    issue = re.search(r"/issues/(\d+)", m.get("upstream_request", "") or "")
    row = {"id": task.name, "hero": task.name in heroes, "title": title,
           "issue": int(issue.group(1)) if issue else None,
           "part": part_title(m.get("surface")),
           "kind": KINDS.get(m.get("change_kind"), title_case(m.get("change_kind"))),
           "sum": info.get("description", ""), "req": req,
           # one entry per rule, in the rules' order: every hidden test that names it
           "tests": [sorted(n for n, t in tests.items() if r in t["requirements"]) for r in reqs],
           "files": patch_files((task / "solution" / "solution.patch").read_text(encoding="utf-8")),
           "patch": (task / "solution" / "solution.patch").read_text(encoding="utf-8"),
           "path": task.relative_to(ROOT).as_posix() + "/" if task.is_relative_to(ROOT) else task.name + "/"}
    report = read_json(evidence / task.name / "gates.json")
    gates = {g["gate"].split()[0]: g for g in (report or {}).get("gates", [])}
    marks = ["p" if gates.get(c, {}).get("passed") else "f" if c in gates and not gates[c].get("pending") else "w"
             for c in CHECKS]
    row["marks"] = marks
    row["vals"] = [check_value(c, gates.get(c), tests) for c in CHECKS]
    row["time"] = hhmm((report or {}).get("checked_at"))
    if "f" in marks:
        first = marks.index("f")
        row.update(st="rejected", at=first, now=f"{CHECKS[first]} failed",
                   why=f"Failed {gates[CHECKS[first]]['gate']}: {json.dumps(gates[CHECKS[first]]['detail'])[:160]}")
    elif all(x == "p" for x in marks):
        row.update(st="ready", at=len(CHECKS))
    else:
        first = marks.index("w")
        row.update(st="checking", at=first,
                   now=WAITING.get(CHECKS[first], "Not run yet") if CHECKS[first] in gates else "Not run yet")
    g4, g5, g7 = gates.get("G4", {}).get("detail", {}), gates.get("G5", {}).get("detail", {}), gates.get("G7", {})
    if "caught" in g4:
        a, b = (int(x) for x in g4["caught"].split(" of "))
        row["m"] = [a, b]
    if "caught" in g5:
        row["sab"] = int(g5["caught"].split(" of ")[0])
    near = g7.get("detail", {}).get("nearest") if g7 else None
    row["dist"] = near["distance"] if near else None
    trials = read_json(evidence / task.name / "trials.json")
    if trials and trials.get("configs"):
        row["tr"] = [trials["configs"].get(c, {}).get("mean_reward") for c in (cols or list(trials["configs"]))]
        row["diff"] = trials.get("difficulty")
    return row


def config_labels() -> dict[str, str]:
    """Trial configuration -> its label, from tugboat.toml [trials.configs]."""
    from tugboat.trials import configs

    return {name: c.get("label", name) for name, c in configs().items()}


def trial_columns(evidence: Path, task_ids: list[str]) -> list[str]:
    """The agent-test columns: every configuration some trials.json measured, in tugboat.toml's
    order, else the ones the current provider would run."""
    from tugboat.trials import default_configs

    seen: list[str] = []
    for name in task_ids:
        for c in (read_json(evidence / name / "trials.json") or {}).get("configs") or {}:
            if c not in seen:
                seen.append(c)
    order = list(config_labels())
    return sorted(seen, key=lambda c: order.index(c) if c in order else len(order)) or default_configs()
MISS_LABELS = {"edge-case": "Edge cases", "interaction": "Interactions between features",
               "precedence": "Precedence rules", "error-text": "Error text", "core": "Core behaviour",
               "compatibility": "Backward compatibility", "unlabelled": "Rules without a type (hand-built tasks)"}


def trial_summary(evidence: Path, task_ids: list[str]) -> tuple[list[list], int | None]:
    """What agents miss most, by requirement type, and the share of tries that broke old tests."""
    misses: dict[str, int] = {}
    breaks, tries = 0.0, 0
    for name in task_ids:
        body = read_json(evidence / name / "trials.json")
        for c in (body or {}).get("configs", {}).values():
            for kind, n in c.get("missed_by_type", {}).items():
                label = MISS_LABELS.get(kind, title_case(kind))
                misses[label] = misses.get(label, 0) + n
            breaks += c.get("regression_break_rate", 0) * c.get("attempts", 0)
            tries += c.get("attempts", 0)
    ranked = sorted(([k, v] for k, v in misses.items()), key=lambda x: -x[1])
    return ranked, (round(100 * breaks / tries) if tries else None)


def pipeline_results(runs_dir: Path) -> list[dict]:
    """Every seed outcome of every `tugboat run` (docked, rejected, waiting), newest run last."""
    out = []
    for f in sorted(runs_dir.glob("*/pipeline.json")):
        body = read_json(f) or {}
        for r in body.get("results", []):
            out.append({**r, "run": body.get("run")})
    return out


def runs_info(runs_dir: Path) -> tuple[list[dict], list[str]]:
    """Every event of every run (oldest first) and the run names, in the order the runs started."""
    events, started = [], {}
    for folder in sorted(p for p in runs_dir.glob("*") if (p / "events.jsonl").exists()):
        mine = []
        for line in (folder / "events.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                mine.append(json.loads(line))
            except ValueError:
                continue
        events += mine
        started[folder.name] = min((e.get("at", "") for e in mine), default="")
    events.sort(key=lambda e: e.get("at", ""))
    return events, sorted(started, key=lambda name: (started[name], name))


def feed(events: list[dict], task_ids: set[str], limit: int = 40) -> list[list]:
    """The newest task events: a finished check run is "ready" when every check passed, "rejected"
    when one failed, and "run" otherwise (a step done, or a check waiting)."""
    out = []
    for e in reversed(events):
        if e.get("kind") in ("dock", "reject") and e.get("stage") == "dock":
            out.append([hhmm(e["at"]), e.get("task") or e.get("data", {}).get("seed", ""),
                        "ready" if e["kind"] == "dock" else "rejected", e["message"]])
            if len(out) >= limit:
                break
            continue
        if e.get("kind") not in ("pass", "fail", "wait", "done", "error") or e.get("task") not in task_ids:
            continue
        if e.get("stage") == "gates":
            # "ready" only when all eight checks ran and passed; early runs had fewer checks
            full = e["message"].count(" ok") + e["message"].count(" wait") + e["message"].count(" FAIL") >= 8
            kind = ("ready" if e["kind"] == "pass" and full
                    else "rejected" if "FAIL" in e["message"] else "run")
        else:
            kind = "rejected" if e["kind"] == "error" else "run"
        message = e["message"]
        if e.get("stage") == "gates" and "FAIL" not in message:  # older logs called a wait a failure
            message = message.replace("failed a check", "passed every check so far")
        out.append([hhmm(e["at"]), e["task"], kind, message])
        if len(out) >= limit:
            break
    return out


def stages(runs_dir: Path, events: list[dict]) -> list[list]:
    import sqlite3

    rows: dict[tuple[str, str], list[float]] = {}
    for db in sorted(runs_dir.glob("*/ledger.sqlite")):
        con = sqlite3.connect(db)
        try:
            for stage, model, calls, tin, tcache, tout, cost, secs in con.execute(
                    "SELECT stage, model, COUNT(*), SUM(input_tokens), SUM(cache_read_tokens), SUM(output_tokens),"
                    " SUM(cost_usd), SUM(seconds) FROM calls GROUP BY stage, model"):
                r = rows.setdefault((stage, model), [0, 0, 0, 0, 0, 0])
                for i, v in enumerate((calls, tin, tcache, tout, cost, secs)):
                    r[i] += v or 0
        finally:
            con.close()
    out = [[stage, model, int(r[0]), round((r[1] + r[2]) / 1e6, 3), round(r[2] / 1e6, 3), round(r[3] / 1e6, 3),
            round(r[4], 2), round(r[5] / 60)] for (stage, model), r in rows.items()]
    check_minutes = sum(e.get("data", {}).get("seconds", 0) or 0 for e in events
                        if e.get("kind") in ("pass", "fail", "wait", "done") and e.get("stage") != "gates") / 60
    out.append(["Docker check runs (G0 to G7)", "No model", 0, 0, 0, 0, 0, round(check_minutes)])
    return out


def build(tasks_dir: Path, evidence: Path, runs_dir: Path, seeds_dir: Path) -> dict:
    s = settings()
    repo = s["repo"]
    heroes = set(s["targets"].get("hero_tasks", []))
    folders = [t for t in sorted(tasks_dir.iterdir()) if (t / "task.toml").exists()]
    cols = trial_columns(evidence, [t.name for t in folders])
    tasks = [task_row(t, evidence, heroes, cols) for t in folders]
    events, names = runs_info(runs_dir) if runs_dir.exists() else ([], [])
    misses, broke = trial_summary(evidence, [t["id"] for t in tasks])
    candidates = []
    cand_file = seeds_dir / "candidates.jsonl"
    if cand_file.exists():
        candidates = [json.loads(line) for line in cand_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    dropped: dict[str, int] = {}
    for c in candidates:
        if c["status"] == "dropped":
            dropped[title_case(c["reason"])] = dropped.get(title_case(c["reason"]), 0) + 1
    started, now = (hhmm(events[0]["at"]), hhmm(events[-1]["at"])) if events else ("--:--", "--:--")
    from tugboat.model import harbor_agent, model_id, provider

    g, p, t = s["gates"], s["pipeline"], s["trials"]
    models = [model_id("generator"), model_id("solver")]
    prices = {m: s["prices"][m] for m in models if isinstance(s["prices"].get(m), dict)}
    shown = {  # what the web app's words say about how Tugboat is set up: all from tugboat.toml
        "repo_name": repo["name"], "repo_url": repo["url"], "release": repo["tag"], "commit": repo["base_commit"][:7],
        "harbor": s["harbor"]["version"], "tasks_path": s["paths"]["tasks"],
        "reference_runs": g["reference_runs"], "mutants_per_file": g["mutants_per_file"],
        "sabotages_per_file": g["sabotages_per_file"], "mutation_catch_share": g["mutation_catch_share"],
        "novelty_distance": g["novelty_distance"], "hang_seconds": g["hang_seconds"],
        "check_repairs": p["check_repairs"], "trial_attempts": t["attempts"],
        "easy_from": t["easy_from"], "medium_from": t["medium_from"],
        "provider": provider(), "generator": models[0], "solver": models[1],
        "builder_agent": harbor_agent("generator")[0], "prices": prices,
    }

    data = {
        "settings": shown,
        "parts": [part_title(name) for name in s["parts"]],
        "source": {"made_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "runs": names, "latest_run": names[-1] if names else None},
        "run": {"repo": repo["url"].split("github.com/")[-1], "release": repo["tag"], "commit": repo["base_commit"][:7],
                "started": started, "now": now, "elapsed": f"{len(names)} run logs", "budget": s["budget"]["usd_total"],
                "target": s["targets"]["ready_tasks"][0], "ideas": sum(c["status"] == "candidate" for c in candidates),
                "workers": s["gates"]["reference_runs"], "dropped": sorted(dropped.items(), key=lambda x: -x[1])},
        "tasks": tasks,
        "feed": feed(events, {t["id"] for t in tasks}),
        "stages": stages(runs_dir, events) if runs_dir.exists() else [],
        "misses": misses,
        "broke": broke if broke is not None else 0,
        "pipeline": pipeline_results(runs_dir) if runs_dir.exists() else [],
        "configs": [config_labels().get(c, c) for c in cols],
        "models": model_rows(s),
        "provenance": provenance(folders, runs_dir),
        "reviews": review.all_items(runs_dir) if runs_dir.exists() else [],  # read-only in the static app
    }
    return hidden(data)


def provenance(folders: list[Path], runs_dir: Path) -> dict:
    """Who made each task, and the manual fixes: changes to a docked task's files after the pipeline
    docked it (the digest in the run log against the files now, as in MANUAL_FIXES.md)."""
    from tugboat.report import manual_fixes

    hand = [t.name for t in folders
            if "hand-built" in (tomllib.loads((t / "task.toml").read_text(encoding="utf-8"))
                                .get("metadata", {}).get("generator") or "")]
    fixes = manual_fixes(folders[0].parent, runs_dir) if folders and runs_dir.exists() else []
    return {"manual_fixes": [f["task"] for f in fixes], "hand_built": hand, "pipeline_made": len(folders) - len(hand)}


def model_rows(s: dict) -> list[list[str]]:
    """The web app's model table, from tugboat.toml: who does what, and at which reasoning effort."""
    from tugboat.model import harbor_agent, model_id, provider

    effort, agent_effort = s["models"]["effort"], ""
    if provider() == "groq":
        effort = s["groq"]["effort"].get(effort, effort)  # [groq.effort]
        agent_effort = s["groq"]["agent_kwargs"].get("reasoning_effort", "")
    builder, solver = harbor_agent("generator")[0], harbor_agent("solver")[0]
    inside = f", {agent_effort} inside {builder}" if agent_effort else ""
    return [[model_id("generator"), "Specs, tests, reference patches (through " + builder + "), judges, almost-right "
             "versions" + (" (on Groq)" if provider() == "groq" else ""), f"Reasoning effort {effort}{inside}"],
            [model_id("solver"), f"Independent solve for the fairness check, through {solver}",
             f"Reasoning effort {agent_effort}" if agent_effort else "The agent's default effort"]]


def hidden(data: dict) -> dict:
    """The run data with every Groq organization id hidden: error messages quote it, and run.json is
    published with the web app."""
    from tugboat.groq import hide

    return json.loads(hide(json.dumps(data, ensure_ascii=False)))
