"""The validation report: Markdown made from the evidence files, so it never drifts from them.

    tugboat report      writes REPORT.md and MANUAL_FIXES.md next to the evidence

REPORT.md has the repository's census, the validation matrix (every task by checks G0 to G7, with numbers),
a section per task, and every candidate the pipeline rejected, with its reason. MANUAL_FIXES.md
lists every docked task whose files changed after the pipeline docked it: an edit that no run made.
Hand-built tasks are listed apart there, since no pipeline made them.
"""

from __future__ import annotations

import json
import os
import time
import tomllib
from pathlib import Path

from tugboat.agents.builder import task_digest
from tugboat.config import settings

CODES = ["G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7"]
NAMES = {"G0": "G0 package", "G1": "G1 empty agent", "G2": "G2 reference", "G3": "G3 test lists",
         "G4": "G4 mutation", "G5": "G5 sabotage", "G6": "G6 fairness", "G7": "G7 newness"}


def read_json(p: Path) -> dict | None:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def meta(task: Path) -> dict:
    with open(task / "task.toml", "rb") as f:
        t = tomllib.load(f)
    return {**t.get("metadata", {}), "description": t.get("task", {}).get("description", "")}


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def status(g: dict) -> str:
    return "ok" if g.get("passed") else "wait" if g.get("pending") else "FAIL"


def gates_of(evidence: Path) -> dict[str, dict]:
    """{"G0": gate, ...} from a task's gates.json."""
    body = read_json(evidence / "gates.json") or {}
    return {g["gate"].split()[0]: g for g in body.get("gates", [])}


def nearest(evidence: Path) -> dict | None:
    fp = read_json(evidence / "fingerprint.json") or {}
    others = fp.get("compared_with") or []
    return min(others, key=lambda o: o["distance"]) if others else None


def headline(code: str, g: dict) -> str:
    """The number that matters for one check, short enough for a table cell."""
    d = g.get("detail", {})
    if code == "G0":
        n = len(d.get("findings", []))
        return "clean" if not n else f"{n} findings"
    if code == "G1":
        return f"{d.get('reward')}"
    if code == "G2":
        r = d.get("rewards", [])
        return f"{r[0]} x{len(r)}" if r and len(set(r)) == 1 else ", ".join(map(str, r))
    if code == "G3":
        return f"{d.get('fail_to_pass')} / {d.get('pass_to_pass')}"
    if code in ("G4", "G5"):
        return d.get("caught", "")
    if code == "G6":
        total = d.get("requirements", 0)
        return f"{total - len(d.get('untested', []))} of {total} rules"
    if code == "G7":
        return "new" if g.get("passed") else "found upstream"
    return ""


def cell(code: str, g: dict | None) -> str:
    return "-" if g is None else f"{status(g)} · {headline(code, g)}"


def details(code: str, g: dict, evidence: Path) -> str:
    """One sentence per check for a task's own section."""
    d = g.get("detail", {})
    if code == "G0":
        found = d.get("findings", [])
        return "`harbor lint` and the schema check are clean" if not found else "findings: " + "; ".join(
            str(f) for f in found)
    if code == "G1":
        bad = d.get("fail_to_pass_not_failing", []) + d.get("pass_to_pass_not_passing", [])
        return (f"reward {d.get('reward')}; every fail_to_pass test fails and every pass_to_pass test passes"
                if not bad else f"reward {d.get('reward')}; out of place: " + ", ".join(bad[:5]))
    if code == "G2":
        same = "identical" if d.get("identical_per_test_results") else "DIFFERENT"
        return f"rewards {', '.join(map(str, d.get('rewards', [])))}; {same} per-test results"
    if code == "G3":
        extra = "" if not d.get("problems") else "; problems: " + "; ".join(map(str, d["problems"][:5]))
        return f"{d.get('fail_to_pass')} fail_to_pass, {d.get('pass_to_pass')} pass_to_pass{extra}"
    if code == "G4":
        text = f"{d.get('caught')} mutants of the patch's own lines lose reward"
        if d.get("plausible_wrong"):
            text += f"; model-written wrong versions caught: {d['plausible_wrong']}"
        return text
    if code == "G5":
        return f"{d.get('caught')} breaks of old code next to the change score 0.0"
    if code == "G6":
        total = d.get("requirements", 0)
        parts = [f"{total - len(d.get('untested', []))} of {total} rules have a test",
                 "every test names its rule" if not d.get("untraced_tests") else
                 f"untraced tests: {', '.join(d['untraced_tests'])}",
                 f"{d.get('leaked_lines', 0)} patch lines leaked into the statement"]
        solve = d.get("solve")
        limit = "rate limit" in (d.get("pending") or "")
        parts.append(f"independent solve waiting for {'the model rate limit' if limit else 'the API key'}"
                     if solve == "waiting" else f"independent solve: {solve}" if solve else "")
        return "; ".join(p for p in parts if p)
    if code == "G7":
        names = ", ".join(f"`{n}`" for n in d.get("new_names", []))
        near = nearest(evidence)
        main = (d.get("upstream_main") or "")[:7]
        text = f"new names absent from upstream main{f' ({main})' if main else ''}: {names}"
        if d.get("found_upstream"):
            text = f"found upstream: {d['found_upstream']}"
        if near:
            text += f"; nearest task {near['task']} at distance {near['distance']}"
        return text
    return ""


def survivors(gates: dict[str, dict]) -> list[str]:
    out = []
    for code in ("G4", "G5"):
        for s in (gates.get(code) or {}).get("detail", {}).get("survivors", []):
            why = f" ({s['mistake']})" if s.get("mistake") else ""
            out.append(f"{code} {s['id']}: {s['operator']} at line {s['line']}{why}")
    return out


def pipeline_results(runs: Path) -> list[dict]:
    out = []
    for f in sorted(runs.glob("*/pipeline.json")):
        body = read_json(f) or {}
        out += [{**r, "run": body.get("run")} for r in body.get("results", [])]
    return out


def manual_fixes(tasks: Path, runs: Path) -> list[dict]:
    """Docked tasks whose files no longer match the digest recorded when they docked (latest dock wins)."""
    docked: dict[str, dict] = {}
    for r in pipeline_results(runs):
        if r.get("status") in ("docked", "rebuilt") and r.get("task") and r.get("digest"):
            docked[r["task"]] = r
    out = []
    for name, r in sorted(docked.items()):
        folder = tasks / name
        now = task_digest(folder) if (folder / "task.toml").exists() else None
        if now != r["digest"]:
            out.append({"task": name, "run": r.get("run"), "docked": r["digest"][:12],
                        "now": now[:12] if now else "deleted"})
    return out


def task_rows(tasks: Path, evidence: Path) -> list[dict]:
    rows = []
    for folder in sorted(p for p in tasks.iterdir() if (p / "task.toml").exists()):
        m = meta(folder)
        g = gates_of(evidence / folder.name)
        checked = read_json(evidence / folder.name / "gates.json") or {}
        rows.append({"task": folder.name, "meta": m, "gates": g, "checked_at": checked.get("checked_at", ""),
                     "verdict": ("FAIL" if any(status(x) == "FAIL" for x in g.values()) else
                                 "wait" if any(status(x) == "wait" for x in g.values()) else
                                 "ok" if len(g) == len(CODES) else "not checked")})
    return rows


def build(tasks: Path, evidence: Path, runs: Path, repo: dict) -> tuple[str, str]:
    """(REPORT.md, MANUAL_FIXES.md) as text."""
    rows = task_rows(tasks, evidence)
    census = (read_json(evidence / "chart" / "census.json") or {})
    now = time.strftime("%Y-%m-%d %H:%M")
    base = repo["base_commit"]
    lines = [
        "# Validation report",
        "",
        f"Made by `tugboat report` on {now} from the evidence files in this folder; rerun it after any check.",
        f"Base: [{repo['name']}]({repo['url']}) {repo['tag']}, commit `{base}`.",
        "",
    ]
    if census:
        out = ", ".join(f"{v} {k}" for k, v in census.get("outcomes", {}).items())
        lines += [f"**Census.** {census.get('selected')} of {repo['name']}'s own tests run at the base commit in the "
                  f"task image ({out}); every test passes: **{census.get('every_test_passes')}**. "
                  "Evidence: [chart/census.json](chart/census.json).", ""]
    ok = sum(r["verdict"] == "ok" for r in rows)
    wait = sum(r["verdict"] == "wait" for r in rows)
    g = settings()["gates"]
    lines += ["## Matrix", "",
              f"{len(rows)} tasks: {ok} pass every check, {wait} pass every check that can run without an API key "
              "(G6's independent solve waits for one), "
              f"{sum(r['verdict'] == 'FAIL' for r in rows)} fail a check.", "",
              f"G1 is the empty agent's reward (must be 0.0); G2 the reference's, {g['reference_runs']} runs (must "
              "be 1.0 every time); G3 the fail_to_pass / pass_to_pass test counts; G4 the mutants that lose reward "
              f"(at least {g['mutation_catch_share']:.0%}); G5 the breaks of old code that score 0.0 (all); G6 the "
              "rules with a test; G7 whether the feature is new upstream.", "",
              "| Task | Part | Kind | " + " | ".join(CODES) + " |",
              "| --- | --- | --- | " + " | ".join("---" for _ in CODES) + " |"]
    for r in rows:
        lines.append(f"| [{r['task']}](#{r['task']}) | {r['meta'].get('surface', '')} | "
                     f"{r['meta'].get('change_kind', '')} | " + " | ".join(cell(c, r["gates"].get(c)) for c in CODES)
                     + " |")
    lines += ["", "## Tasks", ""]
    for r in rows:
        m = r["meta"]
        ev = evidence / r["task"]
        lines += [f"### {r['task']}", "", m.get("description", ""), ""]
        facts = [f"part `{m.get('surface', '')}`", f"kind `{m.get('change_kind', '')}`"]
        if m.get("upstream_request"):
            number = m["upstream_request"].rstrip("/").rsplit("/", 1)[-1]
            facts.append(f"asked for in [{repo['name']}#{number}]({m['upstream_request']})")
        if m.get("generator"):
            facts.append(f"made by {m['generator']}")
        if r["checked_at"]:
            facts.append(f"checked {r['checked_at']}")
        lines += ["; ".join(facts) + ".", ""]
        if not r["gates"]:
            lines += ["Not checked yet: run `tugboat gates` on it.", ""]
            continue
        lines += ["| Check | Result | Detail |", "| --- | --- | --- |"]
        for c in CODES:
            g = r["gates"].get(c)
            if g:
                lines.append(f"| {NAMES[c]} | {status(g)} | {details(c, g, ev)} |")
        left = survivors(r["gates"])
        if left:
            lines += ["", "Survivors: " + "; ".join(left) + "."]
        task_link = Path(os.path.relpath(tasks / r["task"], evidence)).as_posix()
        lines += ["", f"Evidence: [{r['task']}/]({r['task']}/) · the task: [{task_link}/]({task_link}/)", ""]
    results = pipeline_results(runs)
    rejected = [x for x in results if x.get("status") == "rejected"]
    lines += ["## Rejected candidates", ""]
    if rejected:
        lines += ["| Run | Seed | Task | Reason |", "| --- | --- | --- | --- |"]
        lines += [f"| {x.get('run')} | {x.get('seed')} | {x.get('task') or '-'} | {x.get('reason', '')} |"
                  for x in rejected]
    elif results:
        lines.append("None: every candidate of every `tugboat run` docked or is waiting.")
    else:
        lines.append("None yet: no `tugboat run` has finished. Each rejection lands here with its reason.")
    lines.append("")
    report = "\n".join(lines)

    fixes = manual_fixes(tasks, runs)
    hand = [r for r in rows if "hand-built" in (r["meta"].get("generator") or "")]
    made = {x["task"] for x in results if x.get("status") in ("docked", "rebuilt")}
    f = ["# Manual fixes", "",
         f"Made by `tugboat report` on {now}. A manual fix is any change to a docked task's files after the pipeline "
         "docked it. Each docked task's digest (SHA-256 over its files) is recorded in the run log when it docks; "
         "this list compares it with the files now.", "",
         f"**{plural(len(fixes), 'manual fix', 'manual fixes')}** across "
         f"{plural(len(made), 'pipeline-made task', 'pipeline-made tasks')}.", ""]
    if fixes:
        f += ["| Task | Docked in run | Digest when docked | Digest now |", "| --- | --- | --- | --- |"]
        f += [f"| {x['task']} | {x['run']} | `{x['docked']}` | `{x['now']}` |" for x in fixes]
        f.append("")
    if hand:
        f += ["## Hand-built tasks", "",
              "These were written by hand (with Claude Code's help) to prove the task format and the checks, so no "
              "run log covers them. They pass the same checks as every other task.", ""]
        f += [f"- {r['task']}: {r['meta'].get('generator')}" for r in hand]
        f.append("")
    return report, "\n".join(f)


def write(tasks: Path, evidence: Path, runs: Path, repo: dict) -> list[Path]:
    report, fixes = build(tasks, evidence, runs, repo)
    evidence.mkdir(parents=True, exist_ok=True)
    out = [evidence / "REPORT.md", evidence / "MANUAL_FIXES.md"]
    for p, text in zip(out, (report, fixes)):
        p.write_text(text, encoding="utf-8", newline="\n")
    return out
