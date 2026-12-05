"""Build the hackathon submission deck from the organizers' template and Tugboat's own evidence.

    uv run --with python-pptx python submission/build_deck.py

The template is tugboat.toml [submission] deck_template (downloaded once into .cache/); the deck goes
to [submission] deck. The words are the team's; every number on the slides is read from the evidence
files, the run logs, the seeds and tugboat.toml, so rerunning it after a run brings the deck up to
date. The template's own design (backgrounds, logos, fonts) is kept; its sample text is replaced.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tugboat.config import path, settings  # noqa: E402
from tugboat.serve import run_data  # noqa: E402

# The template's colours: near-black text, Innodata blue and the orange of "engines" on its cover.
INK, MUTED, BLUE, ORANGE = "0F1016", "4A5261", "0074CC", "FB7500"
TINT, WARM, LINE, WHITE = "EEF4FB", "FFF3E8", "C5D5E8", "FFFFFF"
PASS, WAIT, FAIL = "1E8E4E", "A9B4C2", "D93025"
HEAD, BODY = "League Spartan Medium", "League Spartan"  # the template's fonts


# ---------------------------------------------------------------------------------------------- facts

def fraction(text: str) -> tuple[int, int]:
    """'26 of 27' as (26, 27)."""
    m = re.match(r"\s*(\d+)\s+of\s+(\d+)", str(text or ""))
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def thousands(n: float) -> str:
    return f"{n / 1000:.0f}k" if n >= 10_000 else f"{n / 1000:.1f}k" if n >= 1000 else str(int(n))


def usage(s: dict) -> dict:
    """Tokens of every `tugboat run` so far, from the run logs: by stage, per agent job, and what the
    same calls cost at the Claude list prices in tugboat.toml [prices]."""
    stages: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # stage -> [calls, tokens]
    agent_jobs, claude_usd, runs, spent = [], 0.0, [], 0.0
    claude = {"generator": s["models"]["generator"], "solver": s["models"]["solver"]}
    for db in sorted(path("runs").glob("*/ledger.sqlite")):
        con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            spent += con.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM calls").fetchone()[0] or 0.0
            row = con.execute("SELECT settings FROM runs LIMIT 1").fetchone()
            if not row or not json.loads(row[0] or "{}").get("pipeline", {}).get("seeds"):
                continue  # not a `tugboat run`
            runs.append(db.parent.name)
            for stage, req, i, cr, cw, o in con.execute(
                    "SELECT stage, request, input_tokens, cache_read_tokens, cache_write_tokens, output_tokens "
                    "FROM calls"):
                total = (i or 0) + (cr or 0) + (cw or 0) + (o or 0)
                stages[stage][0] += 1
                stages[stage][1] += total
                is_agent = bool(json.loads(req or "{}").get("agent"))
                if is_agent:
                    agent_jobs.append(total)
                price = s["prices"].get(claude["solver" if stage.startswith("G6") else "generator"], {})
                claude_usd += ((i or 0) + (cr or 0) + (cw or 0)) * price.get("input", 0) / 1e6 \
                    + (o or 0) * price.get("output", 0) / 1e6
        finally:
            con.close()
    # Agent jobs that stopped on the rate limit are not in the run log (a resumed run runs them again);
    # their tokens are in Harbor's trajectories under tugboat.toml [paths] jobs.
    from tugboat.agents.builder import rate_limit

    stopped, stopped_tokens = 0, []
    for job in sorted(p for p in path("jobs").iterdir() if p.is_dir()) if path("jobs").exists() else []:
        kind = "build (agent)" if "-build-" in job.name else "G6 solve (agent)" if "-g6-solve" in job.name else ""
        if not kind or not rate_limit(job):
            continue
        n = 0
        for f in job.glob("*/agent/trajectory*.json"):
            m = json.loads(f.read_text(encoding="utf-8")).get("final_metrics") or {}
            n += (m.get("total_prompt_tokens") or 0) + (m.get("total_completion_tokens") or 0)
        stopped += 1
        stopped_tokens.append(n)
        stages[kind][0] += 1
        stages[kind][1] += n
    return {"stages": dict(stages), "agent_jobs": agent_jobs, "stopped": stopped, "stopped_tokens": stopped_tokens, "claude_usd": claude_usd, "runs": runs,
            "spent": spent, "tokens": sum(v[1] for v in stages.values()), "calls": sum(v[0] for v in stages.values())}


def facts() -> dict:
    s = settings()
    D = run_data()
    ev = path("evidence")
    census = json.loads((ev / "chart" / "census.json").read_text(encoding="utf-8"))
    seeds = ROOT / "seeds" / s["repo"]["name"] / "triaged.jsonl"
    triaged = [json.loads(x) for x in seeds.read_text(encoding="utf-8").splitlines() if x.strip()]
    gates = {}
    for t in D["tasks"]:
        f = ev / t["id"] / "gates.json"
        if f.exists():
            gates[t["id"]] = {g["gate"].split()[0]: g for g in json.loads(f.read_text(encoding="utf-8"))["gates"]}
    names = [g["gate"] for g in json.loads((ev / D["tasks"][0]["id"] / "gates.json").read_text(
        encoding="utf-8"))["gates"]] if D["tasks"] else []
    caught = [fraction(g.get("G4", {}).get("detail", {}).get("caught")) for g in gates.values()]
    broke = [fraction(g.get("G5", {}).get("detail", {}).get("caught")) for g in gates.values()]
    sub = s["submission"]
    return {
        "s": s, "D": D, "census": census, "gates": gates, "gate_names": names,
        "triaged": len(triaged), "kept": sum(1 for r in triaged if r.get("keep")),
        "parts": sorted({t["part"] for t in D["tasks"]}), "kinds": sorted({t["kind"] for t in D["tasks"]}),
        "mutants": (sum(c for c, _ in caught), sum(n for _, n in caught)),
        "sabotage": (sum(c for c, _ in broke), sum(n for _, n in broke)),
        "f2p": [g.get("G3", {}).get("detail", {}).get("fail_to_pass", 0) for g in gates.values()],
        "p2p": [g.get("G3", {}).get("detail", {}).get("pass_to_pass", 0) for g in gates.values()],
        "usage": usage(s), "made": D["provenance"],
        "deliverables": [
            ("Runnable source", "README.md", "One command per step: tugboat run, judge, replay"),
            ("Sample outputs", s["paths"]["tasks"], f"{len(D['tasks'])} task packages in Harbor {s['harbor']['version']} "
                                                    "format"),
            ("Validation evidence", f"{s['paths']['evidence']}/REPORT.md", "Every check per task, with its logs"),
            ("Technical explanation", "docs/TECHNICAL.md", "Design, models, limits: docs/"),
            ("Demo video", sub.get("demo_video", ""), "A full run, narrated"),
            ("AI tools declared", "docs/MODELS.md", "Every model and tool used"),
        ],
    }


# ------------------------------------------------------------------------------------------- drawing

def rgb(hex_: str) -> RGBColor:
    return RGBColor.from_string(hex_)


def paragraphs(tf, paras, size, color, font, bold, align, spacing):
    """paras: a list of paragraphs; each is a string or a list of (text, {bold, color, size}) runs."""
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(spacing)
        p.line_spacing = 1.08
        for text, opt in ([(para, {})] if isinstance(para, str) else para):
            r = p.add_run()
            r.text = text
            f = r.font
            f.size = Pt(opt.get("size", size))
            f.bold = opt.get("bold", bold)
            f.name = opt.get("font", font)
            f.color.rgb = rgb(opt.get("color", color))


def text(slide, x, y, w, h, paras, size=12, color=INK, font=BODY, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, name="Text", spacing=4):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    paragraphs(tf, paras if isinstance(paras, list) else [paras], size, color, font, bold, align, spacing)
    return tb


def flat(shp):
    """No theme effects (the template's theme gives shapes a soft shadow): drop the shape's style."""
    shp.shadow.inherit = False
    style = shp._element.find(qn("p:style"))
    if style is not None:
        shp._element.remove(style)


def box(slide, x, y, w, h, fill=TINT, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08, name="Card"):
    shp = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.name = name
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        shp.adjustments[0] = radius
    if fill:
        shp.fill.solid()
        shp.fill.fore_color.rgb = rgb(fill)
    else:
        shp.fill.background()
    if line:
        shp.line.color.rgb = rgb(line)
        shp.line.width = Pt(1)
    else:
        shp.line.fill.background()
    flat(shp)
    shp.text_frame.text = ""
    return shp


def label(slide, x, y, w, h, paras, fill=TINT, size=11, color=INK, bold=False, align=PP_ALIGN.CENTER,
          line=None, name="Node", radius=0.12):
    """A box with centred text in it."""
    shp = box(slide, x, y, w, h, fill=fill, line=line, radius=radius, name=name)
    tf = shp.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.06)
    tf.margin_top = tf.margin_bottom = Inches(0.03)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraphs(tf, paras if isinstance(paras, list) else [paras], size, color, BODY, bold, align, 1)
    return shp


def badge(slide, x, y, d, sign, fill=BLUE, color=WHITE, size=13, name="Badge"):
    """A number or sign in a filled circle: the deck's one repeated motif."""
    shp = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    shp.name = name
    shp.fill.solid()
    shp.fill.fore_color.rgb = rgb(fill)
    shp.line.fill.background()
    flat(shp)
    tf = shp.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraphs(tf, [[(sign, {"bold": True})]], size, color, BODY, True, PP_ALIGN.CENTER, 0)
    return shp


def arrow(slide, x1, y1, x2, y2, color=BLUE, width=1.5, elbow=False, name="Arrow"):
    kind = MSO_CONNECTOR.ELBOW if elbow else MSO_CONNECTOR.STRAIGHT
    c = slide.shapes.add_connector(kind, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.name = name
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)
    ln = c.line._get_or_add_ln()
    tail = etree.SubElement(ln, qn("a:tailEnd"))
    tail.set("type", "triangle")
    tail.set("w", "med")
    tail.set("len", "med")
    return c


def title(slide, words):
    """Every content slide's title, where the template puts it: same place, font and size each time."""
    return text(slide, 0.42, 0.86, 9.2, 0.5, [[(words, {})]], size=20, font=HEAD, name="Title",
                anchor=MSO_ANCHOR.MIDDLE)


def notes(slide, words):
    slide.notes_slide.notes_text_frame.text = words


def clear(slide, keep=()):
    """Remove the template's sample text, keeping the background picture and empty placeholders."""
    for shp in list(slide.shapes):
        if shp.name in keep or shp.shape_type == 13:  # 13: picture
            continue
        if shp.has_text_frame and shp.text_frame.text.strip():
            shp._element.getparent().remove(shp._element)


def set_text(shp, words):
    """Replace a template box's text, keeping its own font, size and colour."""
    tf = shp.text_frame
    p0 = tf.paragraphs[0]
    if p0.runs:
        p0.runs[0].text = words
        for r in p0.runs[1:]:
            r._r.getparent().remove(r._r)
    else:
        p0.add_run().text = words
    for p in tf.paragraphs[1:]:
        p._p.getparent().remove(p._p)


# -------------------------------------------------------------------------------------------- slides

def cover(slide, F):
    sub = F["s"]["submission"]
    by = {shp.text_frame.text.split(":")[0].strip(): shp for shp in slide.shapes
          if shp.has_text_frame and ":" in shp.text_frame.text}
    set_text(by["Team Name"], f"Team Name : {sub['team_name']}".rstrip())
    set_text(by["Team Leader Name"], f"Team Leader Name : {sub['team_leader']}".rstrip())
    set_text(by["Problem Statement"], f"Problem Statement : {sub['track']}  ·  our solution: Tugboat")
    notes(slide, "Tugboat: a factory that turns real feature requests for an open-source library into proven "
                 "coding tasks for AI agents.")


def idea(slide, F):
    s, D = F["s"], F["D"]
    clear(slide)
    title(slide, "Brief about the idea")
    text(slide, 0.45, 1.46, 9.1, 0.62, [[
        ("Tugboat ", {"bold": True}),
        (f"turns real, still-open feature requests for {s['repo']['name']} {s['repo']['tag']} into Harbor "
         f"{s['harbor']['version']} task packages, and proves every package with "
         f"{len(F['gate_names'])} automatic checks before it docks.", {})]], size=14)
    cards = [
        ("1", "Forward features only",
         "Every task starts from an open click issue for a feature click does not have yet. No model can have "
         "seen the answer, and a check confirms it is still absent upstream."),
        ("2", "Blind build, blind tests",
         "One session writes the reference patch from the statement; another writes the tests from the same "
         "statement. Neither sees the other's work, so the tests cannot just mirror the patch."),
        ("3", "Proof for every task",
         f"An empty agent scores 0.0 and the reference 1.0, {F['s']['gates']['reference_runs']} times over. "
         "Mutants and broken old code are caught, and a fresh session must solve the task from the statement "
         "alone."),
    ]
    for i, (n, head, body) in enumerate(cards):
        x = 0.45 + i * 3.1
        box(slide, x, 2.28, 2.9, 2.86, fill=WARM if i == 2 else TINT, name=f"Idea {n}")
        badge(slide, x + 0.22, 2.48, 0.44, n, fill=ORANGE if i == 2 else BLUE)
        text(slide, x + 0.22, 3.04, 2.46, 0.32, [[(head, {"bold": True})]], size=14, name=f"Idea {n} head")
        text(slide, x + 0.22, 3.42, 2.46, 1.6, body, size=12, color=MUTED, name=f"Idea {n} body")
    notes(slide, "Three decisions carry the design: real requests that are not solved upstream, a blind split "
                 "between the patch and the tests, and evidence for every task instead of trust.")


def opportunity(slide, F):
    clear(slide)
    title(slide, "Opportunity")
    cols = [
        ("How is it different from existing ideas?",
         "Benchmarks such as SWE-bench reuse fixes that are already merged, so models may have seen them, and "
         "2026 audits by OpenAI and Epoch AI found flawed tests. Tugboat writes tasks for features that do not "
         "exist yet, and attacks every test suite with wrong versions before a task is accepted."),
        ("How will it solve the problem?",
         f"It makes fresh, verified tasks on demand from a tagged release: run it again when a benchmark goes "
         f"stale. {F['kept']} of {F['triaged']} open click issues passed triage as buildable features, and the "
         f"tasks spread over {len(F['parts'])} parts of click and {len(F['kinds'])} kinds of change."),
        ("USP of the proposed solution",
         "Every task ships with its own evidence, and judges re-run all of it with one docker compose command. "
         "A recorded run replays with no API key and no cost, so the whole batch can be rebuilt and compared."),
    ]
    for i, (q, a) in enumerate(cols):
        x = 0.45 + i * 3.1
        box(slide, x, 1.5, 2.9, 3.64, fill=WARM if i == 2 else TINT, name=f"Opportunity {i + 1}")
        text(slide, x + 0.22, 1.7, 2.46, 0.62, [[(q, {"bold": True, "color": ORANGE if i == 2 else BLUE})]],
             size=13.5, name=f"Question {i + 1}")
        text(slide, x + 0.22, 2.42, 2.46, 2.6, a, size=12, color=INK, name=f"Answer {i + 1}")
    notes(slide, "The gap: popular coding benchmarks are stale or contaminated. Tugboat's answer is fresh "
                 "feature tasks with proof attached.")


def features(slide, F):
    s = F["s"]
    clear(slide)
    title(slide, "List of features offered by the solution")
    items = [
        ("Seed triage", f"A model sorts {F['triaged']} open click issues; {F['kept']} are buildable, testable "
                        "features. Every drop has a recorded reason."),
        ("Spec writer and critic", "Turns a request into a statement with numbered rules; a second reader sends "
                                   "back anything an agent could read two ways."),
        ("Blind builder and tests", f"A Harbor agent writes the reference patch in the real image; a separate "
                                    f"writer adds feature and guard tests."),
        (f"{len(F['gate_names'])} checks with repairs", f"G0 to G{len(F['gate_names']) - 1} run in Docker. Up to "
                                                       f"{s['pipeline']['check_repairs']} repair rounds, then the "
                                                       "task docks or is rejected with its reason."),
        ("Sea trials", f"Real agents attempt each task {s['trials']['attempts']} times; the mean reward sets "
                       "its difficulty."),
        ("Judge mode, replay, web app", "One docker compose command re-checks every task. Replay rebuilds a "
                                        "run with no key. The web app shows each check."),
    ]
    for i, (head, body) in enumerate(items):
        x, y = 0.45 + (i % 3) * 3.1, 1.5 + (i // 3) * 1.86
        box(slide, x, y, 2.9, 1.72, name=f"Feature {i + 1}")
        badge(slide, x + 0.18, y + 0.2, 0.36, str(i + 1), size=11)
        text(slide, x + 0.66, y + 0.2, 2.1, 0.36, [[(head, {"bold": True})]], size=12.5, anchor=MSO_ANCHOR.MIDDLE,
             name=f"Feature {i + 1} head")
        text(slide, x + 0.18, y + 0.68, 2.56, 0.98, body, size=11.5, color=MUTED, name=f"Feature {i + 1} body")
    notes(slide, "Six features, from the raw issue list to the judge's one-command re-check.")


GATE_WORDS = {  # what each check proves, in a few words for the strip under the flow
    "G0": "package passes harbor lint", "G1": "empty agent scores 0.0", "G2": "reference scores 1.0 every run",
    "G3": "feature and old-test lists exact", "G4": "wrong versions are caught", "G5": "breaking old code scores 0",
    "G6": "rules tested; a fresh agent solves it", "G7": "not upstream; unlike other tasks",
}


def flow(slide, F):
    s = F["s"]
    clear(slide)
    title(slide, "Process flow diagram")
    nodes = [
        ("Open issues", f"{F['triaged']} from GitHub"), ("Triage", f"{F['kept']} kept"),
        ("Spec + critic", "numbered rules"), ("Build + tests", "written blind"),
        (f"Checks G0–G{len(F['gate_names']) - 1}", "in Docker"), ("Dock", "task + evidence"),
    ]
    w, gap, y = 1.36, 0.19, 1.55
    for i, (head, sub) in enumerate(nodes):
        x = 0.45 + i * (w + gap)
        last = i == len(nodes) - 1
        label(slide, x, y, w, 0.92, [[(head, {"bold": True, "color": WHITE if last else INK})],
                                     [(sub, {"size": 10, "color": WHITE if last else MUTED})]],
              fill=BLUE if last else TINT, size=12, name=f"Step {i + 1}")
        if i:
            arrow(slide, x - gap + 0.02, y + 0.46, x - 0.02, y + 0.46, name=f"Flow {i}")
    cx = 0.45 + 4 * (w + gap)  # the checks node
    bx = 0.45 + 3 * (w + gap)  # the build node
    label(slide, cx, 2.78, w, 0.5, [[(f"Repair, up to {s['pipeline']['check_repairs']}x", {"bold": True})]],
          fill=WARM, size=10.5, name="Repair")
    arrow(slide, cx + w / 2, y + 0.92, cx + w / 2, 2.78, color=ORANGE, name="To repair")
    arrow(slide, cx, 3.03, bx + w / 2, y + 0.94, color=ORANGE, elbow=True, name="Back to build")
    label(slide, cx + w + gap, 2.78, w, 0.5, [[("Reject + reason", {"bold": True})]], fill=WHITE, line=LINE,
          size=10.5, name="Reject")
    arrow(slide, cx + w, 3.03, cx + w + gap, 3.03, color=WAIT, name="To reject")
    text(slide, 0.45, 3.5, 9.1, 0.28, [[("What the checks prove", {"bold": True})]], size=12, name="Checks head")
    names = F["gate_names"] or list(GATE_WORDS)
    gw, gg = 1.07, 0.07
    for i, name in enumerate(names):
        code = name.split()[0]
        x = 0.45 + i * (gw + gg)
        box(slide, x, 3.84, gw, 1.24, fill=TINT, name=f"Gate {code}")
        text(slide, x + 0.1, 3.94, gw - 0.2, 0.3, [[(code, {"bold": True, "color": BLUE})]], size=13,
             name=f"Gate {code} code")
        text(slide, x + 0.1, 4.26, gw - 0.2, 0.78, GATE_WORDS.get(code, name), size=10, color=MUTED,
             name=f"Gate {code} words")
    notes(slide, "A seed becomes a task only if every check passes, after at most "
                 f"{s['pipeline']['check_repairs']} repair rounds; otherwise it is rejected with its reason.")


def wireframes(slide, F):
    clear(slide)
    title(slide, "Wireframes of the solution: the web app")
    shots = ROOT / F["s"]["submission"]["screenshots"]
    pages = [("home.png", "Home: what Tugboat does, at a glance"),
             ("dashboard.png", "Dashboard: tasks, checks and the live log"),
             ("task.png", "A task: its rules, tests, patch and checks")]
    w, gap = 2.96, 0.11
    for i, (file, caption) in enumerate(pages):
        x = 0.45 + i * (w + gap)
        f = shots / file
        if f.exists():
            pic = slide.shapes.add_picture(str(f), Inches(x), Inches(1.52), width=Inches(w))
            pic.name = f"Screenshot {file}"
            pic._element.nvPicPr.cNvPr.set("descr", caption)
            pic.line.color.rgb = rgb(LINE)
            pic.line.width = Pt(0.75)
        else:
            label(slide, x, 1.52, w, w * 900 / 1440, f"{file} not captured yet", fill=TINT, name="Missing shot")
        text(slide, x, 1.52 + w * 900 / 1440 + 0.12, w, 0.5, caption, size=11, color=MUTED, name=f"Caption {i + 1}")
    text(slide, 0.45, 4.25, 9.1, 0.85, [
        [("Plain words for anyone. ", {"bold": True}),
         ("Eight pages: home, dashboard, tasks, task detail, checks, agent tests, costs and how it works. Every "
          "number is read from the run log and the evidence files: tugboat export writes them for the page, and "
          "tugboat serve feeds a run as it happens.", {})]], size=12, name="Web app note")
    notes(slide, "The web app is React with JavaScript. It reads run.json, which tugboat export writes from the "
                 "run logs and evidence files.")


def architecture(slide, F):
    s = F["s"]
    clear(slide)
    title(slide, "Architecture diagram of the proposed solution")
    m = s["models"]
    g = s["groq"]
    label(slide, 2.62, 1.48, 4.76, 0.62, [
        [("Model provider ", {"bold": True}), (f"(tugboat.toml [models] provider = \"{m['provider']}\")",
                                               {"size": 9.5, "color": MUTED})],
        [(f"Claude: {m['generator']} writes, {m['solver']} solves  ·  Groq: {g['generator'].split('/')[-1]} "
          f"writes and solves, {g['triage'].split('/')[-1]} triages", {"size": 9.5})]],
        fill=WARM, size=11, name="Providers")
    # inputs
    text(slide, 0.45, 2.3, 1.95, 0.3, [[("Inputs", {"bold": True, "color": MUTED})]], size=11, name="Inputs head")
    label(slide, 0.45, 2.62, 1.95, 0.98, [[(f"{s['repo']['name']} {s['repo']['tag']}", {"bold": True})],
                                          [(f"commit {s['repo']['base_commit'][:7]}; "
                                            f"{F['census']['selected']:,} tests pass", {"size": 9.5})]],
          fill=TINT, size=11, name="Repo")
    label(slide, 0.45, 3.74, 1.95, 0.98, [[("GitHub issues", {"bold": True})],
                                          [(f"{F['triaged']} open requests, {F['kept']} kept", {"size": 9.5})]],
          fill=TINT, size=11, name="Issues")
    # tugboat
    box(slide, 2.62, 2.3, 4.76, 2.42, fill=WHITE, line=BLUE, radius=0.05, name="Tugboat")
    text(slide, 2.8, 2.38, 4.4, 0.3, [[("Tugboat", {"bold": True, "color": BLUE}),
                                       ("  Python CLI, one command per step", {"color": MUTED, "size": 10})]],
         size=12.5, name="Tugboat head")
    mods = [("chart", "census, code map"), ("seeds", "issues, triage"), ("agents", "spec, build, tests, judges"),
            ("gates", f"G0–G{len(F['gate_names']) - 1} checks"), ("dock", "Harbor packages"),
            ("ledger", "run log, replay")]
    for i, (name, role) in enumerate(mods):
        x, y = 2.8 + (i % 2) * 2.25, 2.78 + (i // 2) * 0.62
        label(slide, x, y, 2.1, 0.52, [[(name, {"bold": True}), (f"  {role}", {"size": 9.5, "color": MUTED})]],
              fill=TINT, size=11, name=f"Module {name}")
    # runs on
    text(slide, 7.6, 2.3, 1.95, 0.3, [[("Runs on", {"bold": True, "color": MUTED})]], size=11, name="Runs head")
    label(slide, 7.6, 2.62, 1.95, 0.98, [[(f"Harbor {s['harbor']['version']}", {"bold": True})],
                                         [("nop, oracle and agent runs; the verifier", {"size": 9.5})]],
          fill=TINT, size=11, name="Harbor")
    label(slide, 7.6, 3.74, 1.95, 0.98, [[("Docker", {"bold": True})],
                                         [("task images pinned by digest", {"size": 9.5})]],
          fill=TINT, size=11, name="Docker")
    # outputs
    label(slide, 0.45, 4.9, 9.1, 0.42, [[("Out: ", {"bold": True}),
                                         (f"{s['paths']['tasks']}/ (Harbor tasks)  ·  {s['paths']['evidence']}/ and "
                                          "REPORT.md  ·  run.json for the React web app", {})]],
          fill=BLUE, color=WHITE, size=11, name="Outputs")
    arrow(slide, 2.4, 3.11, 2.62, 3.11, name="Repo in")
    arrow(slide, 2.4, 4.23, 2.62, 4.23, name="Issues in")
    arrow(slide, 7.38, 3.11, 7.6, 3.11, name="To Harbor")
    arrow(slide, 7.6, 4.23, 7.38, 4.23, name="Results back")
    arrow(slide, 8.575, 3.6, 8.575, 3.74, name="Harbor to Docker")
    arrow(slide, 5.0, 2.1, 5.0, 2.3, color=ORANGE, name="Models")
    arrow(slide, 5.0, 4.72, 5.0, 4.9, name="To outputs")
    notes(slide, "Tugboat orchestrates; Harbor runs agents and verifiers inside Docker; a model provider writes. "
                 "Every model call and agent job is recorded, so a run can be replayed without a key.")


def technologies(slide, F):
    s = F["s"]
    c = F["census"]
    clear(slide)
    title(slide, "Technologies used in the solution")
    chips = [
        ("Python 3.12", "the pipeline, a Typer command line"), ("SQLite", "the run log: every call, replayable"),
        (f"Harbor {s['harbor']['version']}", "the task format and runner"), ("Docker", "images pinned by digest"),
        (f"pytest {c['pytest']}", f"the version {s['repo']['name']} pins"), ("LiteLLM", "inside Harbor's agents"),
        ("React 19 + Vite", "the web app, in JavaScript"), ("GitHub REST API", "the open issues"),
    ]
    for i, (name, role) in enumerate(chips):
        x, y = 0.45 + (i % 2) * 2.72, 1.5 + (i // 2) * 0.9
        box(slide, x, y, 2.6, 0.78, name=f"Tech {i + 1}")
        text(slide, x + 0.16, y + 0.1, 2.3, 0.3, [[(name, {"bold": True})]], size=12.5, name=f"Tech {i + 1} name")
        text(slide, x + 0.16, y + 0.42, 2.3, 0.3, role, size=10.5, color=MUTED, name=f"Tech {i + 1} role")
    m, g = s["models"], s["groq"]
    box(slide, 6.0, 1.5, 3.55, 3.48, fill=WARM, name="Models card")
    text(slide, 6.2, 1.66, 3.2, 0.3, [[("Models, declared", {"bold": True, "color": ORANGE})]], size=13,
         name="Models head")
    rows = [
        [("On Claude: ", {"bold": True}), (f"{m['generator']} writes; {m['solver']} solves blind.", {})],
        [("On Groq: ", {"bold": True}), (f"{g['generator'].split('/')[-1]} writes and solves; "
                                         f"{g['triage'].split('/')[-1]} sorts the issues.", {})],
        [("Agents: ", {"bold": True}), (f"{m['harbor_agent']} (Claude) or {g['harbor_agent']} (Groq), "
                                        "both in Harbor.", {})],
        [("Built with: ", {"bold": True}), ("Claude Code. Keys stay in .env; docs/MODELS.md lists every model.",
                                            {})],
    ]
    text(slide, 6.2, 2.06, 3.2, 2.85, rows, size=11.5, spacing=7, name="Models list")
    notes(slide, "Every model and tool is declared in docs/MODELS.md, as the hackathon asks. The provider is one "
                 "line in tugboat.toml.")


def cost(slide, F):
    s, u = F["s"], F["usage"]
    clear(slide)
    title(slide, "Estimated implementation cost")
    agent = sum(u["agent_jobs"]) / len(u["agent_jobs"]) if u["agent_jobs"] else 0
    figs = [
        (f"${u['spent']:.2f}", "spent so far", "every run log's cost meter; Groq's free plan bills nothing"),
        (thousands(u["tokens"]) if u["tokens"] else "0", "tokens used so far",
         f"{u['calls']} model calls and agent jobs on Groq"),
        (thousands(agent), "tokens per agent job", "a build or a blind solve, finished") if agent else
        (f"{u['stopped']}", "agent jobs paused",
         f"by Groq's daily cap, after up to {thousands(max(u['stopped_tokens'] or [0]))} tokens; a rerun resumes"),
    ]
    for i, (big, what, note) in enumerate(figs):
        y = 1.5 + i * 1.2
        box(slide, 0.45, y, 3.6, 1.06, fill=WARM if i == 0 else TINT, name=f"Figure {i + 1}")
        text(slide, 0.65, y + 0.1, 1.5, 0.6, [[(big, {"bold": True, "color": ORANGE if i == 0 else BLUE})]],
             size=26, anchor=MSO_ANCHOR.MIDDLE, name=f"Figure {i + 1} number")
        text(slide, 2.15, y + 0.16, 1.8, 0.8, [[(what, {"bold": True})], note], size=10.5, name=f"Figure {i + 1} words")
    text(slide, 4.35, 1.5, 5.2, 0.3, [[("Tokens by stage: run logs and agent trajectories", {"bold": True})]], size=12,
         name="Stages head")
    rows = sorted(u["stages"].items(), key=lambda kv: -kv[1][1])[:7]
    y = 1.88
    for stage, (calls, tokens) in rows:
        share = tokens / u["tokens"] if u["tokens"] else 0
        text(slide, 4.35, y, 1.55, 0.26, stage, size=10.5, name=f"Stage {stage}")
        box(slide, 5.95, y + 0.05, max(0.04, 2.4 * share), 0.17, fill=BLUE, radius=0.3, name=f"Bar {stage}")
        text(slide, 8.45, y, 1.1, 0.26, f"{thousands(tokens)} · {calls}x", size=10, color=MUTED, align=PP_ALIGN.RIGHT,
             name=f"Tokens {stage}")
        y += 0.32
    if not rows:
        text(slide, 4.35, 1.9, 5.2, 0.5, "No pipeline run recorded yet.", size=11, color=MUTED, name="No runs")
    claude = (f"The same calls at Claude's list prices in tugboat.toml would cost about ${u['claude_usd']:.2f}. "
              if u["tokens"] else "")
    text(slide, 4.35, 4.25, 5.2, 0.85, [
        claude + "On Groq's free plan the daily token cap allows about one agent job a day, so a full batch "
                 "needs Groq's Developer plan or a Claude key; replaying a run costs nothing."],
         size=11, color=MUTED, name="Cost note")
    notes(slide, "Costs come from the run log's meter, which prices each call with tugboat.toml [prices].")


def deliverables(slide, F):
    s, D = F["s"], F["D"]
    clear(slide)
    title(slide, "As the hackathon asks: deliverables and evidence")
    y = 1.5
    for name, rel, words in F["deliverables"]:
        ok = bool(rel) and (ROOT / rel).exists()
        badge(slide, 0.45, y + 0.04, 0.32, "✓" if ok else "…", fill=PASS if ok else WAIT, size=11,
              name=f"Status {name}")
        text(slide, 0.9, y, 3.6, 0.5, [[(name, {"bold": True})], [(words if ok else "in progress", {"size": 10,
                                                                                              "color": MUTED})]],
             size=12, spacing=0, name=f"Deliverable {name}")
        y += 0.6
    # the check matrix
    x0, w_name = 4.75, 1.75
    names = [n.split()[0] for n in F["gate_names"]]
    text(slide, x0, 1.5, 4.8, 0.3, [[("Every check, every task", {"bold": True})]], size=12, name="Matrix head")
    cell = (9.55 - x0 - w_name) / max(1, len(names))
    for j, code in enumerate(names):
        text(slide, x0 + w_name + j * cell, 1.84, cell, 0.24, [[(code, {"bold": True, "color": BLUE})]], size=10,
             align=PP_ALIGN.CENTER, name=f"Col {code}")
    rows = D["tasks"]
    rh = min(0.36, 2.7 / max(1, len(rows)))
    hand = set(F["made"]["hand_built"])
    for i, t in enumerate(rows):
        y = 2.14 + i * rh
        text(slide, x0, y, w_name, rh, [[(t["id"], {"bold": False}), (" (hand-built)" if t["id"] in hand else "",
                                                                       {"size": 8.5, "color": MUTED})]],
             size=10, anchor=MSO_ANCHOR.MIDDLE, name=f"Row {t['id']}")
        for j, mark in enumerate(t.get("marks", [])[:len(names)]):
            color = {"p": PASS, "f": FAIL}.get(mark, WAIT)
            d = min(0.2, rh - 0.1)
            dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x0 + w_name + j * cell + (cell - d) / 2),
                                         Inches(y + (rh - d) / 2), Inches(d), Inches(d))
            dot.name = f"{t['id']} {names[j]}"
            dot.fill.solid()
            dot.fill.fore_color.rgb = rgb(color)
            dot.line.fill.background()
            flat(dot)
    yl = 2.14 + len(rows) * rh + 0.12
    m, n = F["mutants"]
    b, bn = F["sabotage"]
    text(slide, x0, yl, 4.8, 1.0, [
        [("● passed  ", {"color": PASS}), ("● waiting  ", {"color": WAIT}), ("● failed", {"color": FAIL})],
        [(f"Wrong versions caught: {m} of {n}. Breaks of old code caught: {b} of {bn}. "
          f"{F['census']['selected']:,} of {s['repo']['name']}'s own tests guard each task.", {"color": MUTED})]],
         size=10, spacing=3, name="Matrix legend")
    notes(slide, "The matrix is read from each task's gates.json. A grey dot is waiting, not failed: the fairness "
                 "check's independent solve needs model time.")


SLIDES = [cover, idea, opportunity, features, flow, wireframes, architecture, technologies, cost, deliverables]


def template_file(url: str) -> Path:
    cache = ROOT / ".cache" / "deck"
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / "template.pptx"
    if not f.exists():
        req = urllib.request.Request(url, headers={"User-Agent": "tugboat/0.1"})
        with urllib.request.urlopen(req, timeout=120) as r:
            f.write_bytes(r.read())
    return f


def main() -> None:
    F = facts()
    sub = F["s"]["submission"]
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else template_file(sub["deck_template"])
    deck = Presentation(str(src))
    slides = list(deck.slides)
    if len(slides) < len(SLIDES) + 1:
        raise SystemExit(f"the template has {len(slides)} slides; this script fills {len(SLIDES)} and keeps the last")
    for fill, slide in zip(SLIDES, slides):
        fill(slide, F)
    out = ROOT / sub["deck"]
    out.parent.mkdir(parents=True, exist_ok=True)
    deck.save(str(out))
    print(f"wrote {out.relative_to(ROOT).as_posix()}: {len(slides)} slides")


if __name__ == "__main__":
    main()
