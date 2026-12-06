"""Rebuild the light-theme Tugboat deck.
Run from the repo root:  uv run --with python-pptx --with pillow python submission/build_deck_light.py
Writes submission/deck/*.html + *.png, submission/Tugboat-deck.pdf and submission/Tugboat-deck.pptx
(full-bleed slide pictures, key text in the speaker notes). Needs Microsoft Edge (headless) for rendering.
The previous template-based deck is kept as submission/Tugboat-deck-template.pptx.
"""
import subprocess, html, shutil
from pathlib import Path
from PIL import Image
from pptx import Presentation
from pptx.util import Emu

SUB = Path(__file__).resolve().parent
D = SUB / "deck"; D.mkdir(exist_ok=True)
EDGE = r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
for n in ("home", "dashboard", "task"):
    shutil.copy(SUB / "shots" / f"{n}.png", D / f"{n}.png")

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{width:1920px;height:1080px;background:#F7F9FC;font-family:Inter,'Segoe UI',Arial,sans-serif;color:#0F1B2D;position:relative;overflow:hidden}
.band{position:absolute;left:0;top:0;width:1920px;height:150px;background:#fff;border-bottom:2px solid #E3E9F1}
.band:before{content:'';position:absolute;left:0;top:0;width:14px;height:150px;background:#0E7C86}
h1{position:absolute;left:100px;top:38px;font-size:60px;font-weight:700;letter-spacing:-1px}
.kicker{position:absolute;right:100px;top:58px;font-size:24px;color:#0E7C86;font-weight:600;letter-spacing:2px;text-transform:uppercase}
.foot{position:absolute;left:100px;bottom:28px;font-size:20px;color:#6B7A90}
.num{position:absolute;right:100px;bottom:28px;font-size:20px;color:#6B7A90;font-weight:600}
.abs{position:absolute}
.card{background:#fff;border:2px solid #E3E9F1;border-radius:22px;box-shadow:0 8px 28px rgba(15,27,45,.06);padding:32px}
.card h3{font-size:30px;margin-bottom:12px}
.card p{font-size:25px;line-height:1.42;color:#41506A}
.badge{width:54px;height:54px;border-radius:50%;background:#0E7C86;color:#fff;font-weight:700;font-size:28px;display:flex;align-items:center;justify-content:center;margin-bottom:18px}
.teal{color:#0E7C86}.soft{background:#E6F4F5}
.box{position:absolute;border-radius:18px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;font-size:25px;line-height:1.3;padding:10px}
.box b{font-size:29px;margin-bottom:4px}
.arr{position:absolute;height:4px;background:#0E7C86}
.arr:after{content:'';position:absolute;right:-2px;top:-9px;border-left:20px solid #0E7C86;border-top:11px solid transparent;border-bottom:11px solid transparent}
.dot{display:inline-block;width:26px;height:26px;border-radius:50%}
.p{background:#1E8E4E}.w{background:#C3CCD9}
"""
def page(title, body, n, kicker=""):
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<div class="band"><h1>{title}</h1><div class="kicker">{kicker}</div></div>{body}
<div class="foot">Tugboat · Avengers Assemble</div><div class="num">{n}</div></body></html>"""

slides = []  # (html, notes)

# 1 cover
slides.append(("""<!DOCTYPE html><html><head><meta charset="utf-8"><style>%s</style></head><body style="background:#fff">
<div class="abs" style="left:0;top:0;width:700px;height:1080px;background:#0F1B2D"></div>
<div class="abs" style="left:100px;top:120px;font-size:34px;color:#7FD4DB;letter-spacing:6px;font-weight:600">INNODATA AI HACKATHON</div>
<div class="abs" style="left:100px;top:200px;font-size:128px;font-weight:800;color:#fff;letter-spacing:-3px">Tugboat</div>
<div class="abs" style="left:100px;top:400px;width:520px;font-size:34px;line-height:1.4;color:#B9C6D8">Real feature requests in. Proven Harbor tasks out.</div>
<div class="abs" style="left:100px;top:880px;width:520px;height:6px;background:#0E7C86"></div>
<div class="abs" style="left:820px;top:200px;width:1000px">
 <div style="font-size:26px;color:#6B7A90;letter-spacing:3px;font-weight:600">TEAM NAME</div>
 <div style="font-size:72px;font-weight:700;margin:10px 0 70px">Avengers Assemble</div>
 <div style="font-size:26px;color:#6B7A90;letter-spacing:3px;font-weight:600">PROBLEM STATEMENT</div>
 <div style="font-size:48px;font-weight:600;margin:10px 0 70px;line-height:1.25">Track 1, Coding Task Factory<br><span class="teal" style="font-size:36px;font-weight:500">our solution: Tugboat</span></div>
 <div style="font-size:26px;color:#6B7A90;letter-spacing:3px;font-weight:600">TEAM LEADER NAME</div>
 <div style="font-size:72px;font-weight:700;margin-top:10px">Mukul</div></div>
</body></html>""" % CSS, "Team Name: Avengers Assemble. Problem Statement: Track 1, Coding Task Factory; our solution: Tugboat. Team Leader Name: Mukul."))

# 2 idea
def three(items, top=250, h=620):
    out = ""
    for i, (t, p) in enumerate(items):
        out += f'<div class="card abs" style="left:{100+i*590}px;top:{top}px;width:550px;height:{h}px"><div class="badge">{i+1}</div><h3>{t}</h3><p>{p}</p></div>'
    return out
slides.append((page("Brief about the idea", """
<div class="abs" style="left:100px;top:185px;width:1720px;font-size:34px;line-height:1.4;color:#0F1B2D">Tugboat turns real, still-open feature requests for <b class="teal">click 8.5.1</b> into <b class="teal">Harbor 0.25.0</b> task packages, and proves every package with 8 automatic checks before it docks.</div>"""
+ three([("Forward features only","Every task starts from an open click issue for a feature click does not have yet. No model can have seen the answer, and a check confirms it is still absent upstream."),
("Blind build, blind tests","One session writes the reference patch from the statement; another writes the tests from the same statement. Neither sees the other's work, so the tests cannot just mirror the patch."),
("Proof for every task","An empty agent scores 0.0 and the reference 1.0, 3 times over. Mutants and broken old code are caught, and a fresh session must solve the task from the statement alone.")], top=400, h=470), 2, "The idea"),
"Brief about the idea. Forward features only; blind build and blind tests; proof for every task (8 checks)."))

# 3 opportunity
cols = [("How is it different from existing ideas?","Benchmarks such as SWE-bench reuse fixes that are already merged, so models may have seen them, and 2026 audits by OpenAI and Epoch AI found flawed tests. Tugboat writes tasks for features that do not exist yet, and attacks every test suite with wrong versions before a task is accepted."),
("How will it solve the problem?","It makes fresh, verified tasks on demand from a tagged release: run it again when a benchmark goes stale. 61 of 75 open click issues passed triage as buildable features, and the tasks spread over 5 parts of click and 4 kinds of change."),
("USP of the proposed solution","Every task ships with its own evidence, and judges re-run all of it with one docker compose command. A recorded run replays with no API key and no cost, so the whole batch can be rebuilt and compared.")]
b = ""
for i,(t,p) in enumerate(cols):
    hl = "background:#0E7C86;border-color:#0E7C86;" if i==2 else ""
    tc = "color:#fff" if i==2 else ""
    pc = "color:#E6F4F5" if i==2 else ""
    b += f'<div class="card abs" style="left:{100+i*590}px;top:230px;width:550px;height:640px;{hl}"><div style="width:70px;height:8px;background:{"#7FD4DB" if i==2 else "#0E7C86"};border-radius:4px;margin-bottom:30px"></div><h3 style="font-size:34px;{tc}">{t}</h3><p style="font-size:27px;margin-top:18px;{pc}">{p}</p></div>'
slides.append((page("Opportunity", b, 3, "Why it matters"), "Opportunity. "+" ".join(t+": "+p for t,p in cols)))

# 4 features
feats = [("Seed triage","A model sorts 75 open click issues; 61 are buildable, testable features. Every drop has a recorded reason."),
("Spec writer and critic","Turns a request into a statement with numbered rules; a second reader sends back anything an agent could read two ways."),
("Blind builder and tests","A Harbor agent writes the reference patch in the real image; a separate writer adds feature and guard tests."),
("8 checks with repairs","G0 to G7 run in Docker. Up to 2 repair rounds, then the task docks or is rejected with its reason."),
("Sea trials","Real agents attempt each task 3 times; the mean reward sets its difficulty."),
("Judge mode, replay, web app","One docker compose command re-checks every task. Replay rebuilds a run with no key. The web app shows each check.")]
b = ""
for i,(t,p) in enumerate(feats):
    b += f'<div class="card abs" style="left:{100+(i%3)*590}px;top:{200+(i//3)*410}px;width:550px;height:380px;padding:28px 32px"><div class="badge" style="width:48px;height:48px;font-size:24px;margin-bottom:12px">{i+1}</div><h3>{t}</h3><p>{p}</p></div>'
slides.append((page("List of features offered by the solution", b, 4, "Features"), "Features: "+"; ".join(t+" - "+p for t,p in feats)))

# 5 flow
steps = [("Open issues","75 from GitHub"),("Triage","61 kept"),("Spec + critic","numbered rules"),("Build + tests","written blind"),("Checks G0–G7","in Docker"),("Dock","task + evidence")]
b = ""
for i,(t,s) in enumerate(steps):
    x = 100+i*290
    last = i==5
    st = "background:#0E7C86;color:#fff" if last else "background:#fff;border:2px solid #0E7C86;box-shadow:0 8px 24px rgba(15,27,45,.07)"
    b += f'<div class="box" style="left:{x}px;top:210px;width:230px;height:150px;{st}"><b>{t}</b><span style="{"color:#E6F4F5" if last else "color:#41506A"}">{s}</span></div>'
    if i<5: b += f'<div class="arr" style="left:{x+232}px;top:283px;width:48px"></div>'
b += '<div class="abs" style="left:1000px;top:385px;width:300px;text-align:center;font-size:22px;color:#B26A00;font-weight:600">failed? repair up to 2x, then</div>'
b += '<div class="abs" style="left:1040px;top:362px;width:5px;height:0"></div>'
b += '<div class="box" style="left:1000px;top:425px;width:300px;height:70px;background:#FFF4E0;border:2px solid #F2C46B;font-size:24px">Reject + reason</div>'
b += '<div class="abs" style="left:100px;top:545px;font-size:30px;font-weight:700">What the checks prove</div>'
gates = [("G0","package passes harbor lint"),("G1","empty agent scores 0.0"),("G2","reference scores 1.0 every run"),("G3","feature and old-test lists exact"),("G4","wrong versions are caught"),("G5","breaking old code scores 0"),("G6","rules tested; a fresh agent solves it"),("G7","not upstream; unlike other tasks")]
for i,(g,t) in enumerate(gates):
    b += f'<div class="card abs" style="left:{100+(i%4)*435}px;top:{600+(i//4)*180}px;width:405px;height:160px;padding:20px 26px"><div class="teal" style="font-size:34px;font-weight:800">{g}</div><div style="font-size:24px;color:#41506A;margin-top:6px;line-height:1.3">{t}</div></div>'
slides.append((page("Process flow diagram", b, 5, "How it works"), "Process flow: "+" > ".join(t for t,_ in steps)+". Repair up to 2 times, else reject with reason. "+"; ".join(g+" "+t for g,t in gates)))

# 6 wireframes
shots = [("home","Home: what Tugboat does, at a glance"),("dashboard","Dashboard: tasks, checks and the live log"),("task","A task: its rules, tests, patch and checks")]
b = ""
for i,(n,c) in enumerate(shots):
    x = 100+i*590
    b += f'<div class="abs" style="left:{x}px;top:200px;width:550px;border-radius:14px;overflow:hidden;background:#fff;border:2px solid #D5DDE8;box-shadow:0 20px 50px rgba(15,27,45,.18)"><div style="height:36px;background:#EEF2F7;display:flex;align-items:center;gap:8px;padding-left:16px"><i style="width:12px;height:12px;border-radius:50%;background:#FF6B62"></i><i style="width:12px;height:12px;border-radius:50%;background:#FFC24A"></i><i style="width:12px;height:12px;border-radius:50%;background:#3FCB5D"></i></div><img src="{n}.png" style="width:550px;display:block"></div>'
    b += f'<div class="abs" style="left:{x}px;top:{200+36+344+30}px;width:550px;font-size:25px;font-weight:600">{c}</div>'
b += '<div class="abs" style="left:100px;top:790px;width:1720px;font-size:28px;line-height:1.5;color:#41506A;background:#E6F4F5;border-radius:18px;padding:30px 40px">Plain words for anyone. Eight pages: home, dashboard, tasks, task detail, checks, agent tests, costs and how it works. Every number is read from the run log and the evidence files: <b>tugboat export</b> writes them for the page, and <b>tugboat serve</b> feeds a run as it happens.</div>'
slides.append((page("Wireframes of the solution: the web app", b, 6, "Wireframes"), "Wireframes: home, dashboard, task detail of the React web app. Numbers come from the run log and evidence files."))

# 7 architecture
b = '<div class="box" style="left:100px;top:185px;width:1720px;height:110px;background:#FFF4E0;border:2px solid #F2C46B;font-size:24px"><b style="font-size:26px">Model provider  (tugboat.toml [models] provider = "auto")</b>Claude: claude-opus-5-5 writes, claude-sonnet-5-5 solves  ·  Groq: gpt-oss-120b / gpt-oss-20b  ·  Local: qwen2.5-coder:7b via Ollama (RTX 4050)</div>'
b += '<div class="abs" style="left:100px;top:325px;font-size:24px;color:#6B7A90;font-weight:700;letter-spacing:2px">INPUTS</div>'
b += '<div class="box card" style="left:100px;top:370px;width:400px;height:150px"><b>click 8.5.1</b>commit cf19179; 2,459 tests pass</div>'
b += '<div class="box card" style="left:100px;top:550px;width:400px;height:150px"><b>GitHub issues</b>75 open requests, 61 kept</div>'
b += '<div class="arr" style="left:510px;top:555px;width:70px"></div>'
b += '<div class="abs" style="left:600px;top:340px;width:700px;height:400px;border-radius:22px;background:#fff;border:3px solid #0E7C86"></div><div class="abs" style="left:630px;top:355px;font-size:28px;font-weight:700" ><span class="teal">Tugboat</span>  Python CLI, one command per step</div>'
mods=[("chart","census, code map"),("seeds","issues, triage"),("agents","spec, build, tests, judges"),("gates","G0–G7 checks"),("dock","Harbor packages"),("ledger","run log, replay")]
for i,(m,d) in enumerate(mods):
    b += f'<div class="box soft" style="left:{630+(i%2)*330}px;top:{410+(i//2)*105}px;width:310px;height:90px;font-size:21px;padding:6px"><b style="font-size:26px;margin:0" class="teal">{m}</b>{d}</div>'
b += '<div class="arr" style="left:1310px;top:555px;width:70px"></div>'
b += '<div class="abs" style="left:1400px;top:325px;font-size:24px;color:#6B7A90;font-weight:700;letter-spacing:2px">RUNS ON</div>'
b += '<div class="box card" style="left:1400px;top:370px;width:420px;height:150px"><b>Harbor 0.25.0</b>nop, oracle and agent runs; the verifier</div>'
b += '<div class="box card" style="left:1400px;top:550px;width:420px;height:150px"><b>Docker</b>task images pinned by digest</div>'
b += '<div class="arr" style="left:960px;top:752px;width:0;height:0;display:none"></div>'
b += '<div class="box" style="left:100px;top:790px;width:1720px;height:150px;background:#0E7C86;color:#fff;font-size:26px"><b>Out</b>tasks/click-cf19179/ (Harbor tasks)  ·  evidence/click-cf19179/ and REPORT.md  ·  run.json for the React web app</div>'
slides.append((page("Architecture diagram of the proposed solution", b, 7, "Architecture"), "Architecture: inputs (click 8.5.1 at cf19179, 75 open issues) feed the Tugboat Python CLI (chart, seeds, agents, gates, dock, ledger), which runs on Harbor 0.25.0 and Docker, and outputs tasks, evidence and run.json. Providers: Claude, Groq, local Ollama."))

# 8 tech
tech=[("Python 3.12","the pipeline, a Typer command line"),("SQLite","the run log: every call, replayable"),("Harbor 0.25.0","the task format and runner"),("Docker","images pinned by digest"),("pytest 9.0.2","the version click pins"),("LiteLLM","inside Harbor's agents"),("React 19 + Vite","the web app, in JavaScript"),("GitHub REST API","the open issues")]
b=""
for i,(t,p) in enumerate(tech):
    b += f'<div class="card abs" style="left:{100+(i%4)*435}px;top:{190+(i//4)*165}px;width:405px;height:145px;padding:20px 26px"><div class="teal" style="font-size:30px;font-weight:700">{t}</div><div style="font-size:23px;color:#41506A;margin-top:8px">{p}</div></div>'
b += '<div class="card abs" style="left:100px;top:540px;width:1720px;height:440px"><h3 style="font-size:32px" class="teal">Models, declared</h3><p style="font-size:25px;line-height:1.55">On Claude: claude-opus-5-5 writes; claude-sonnet-5-5 solves blind.<br>On Groq (free plan): gpt-oss-120b writes and solves; gpt-oss-20b sorts the issues; a daily-budget guard stops at 95% of the cap and falls back between them.<br>Local: qwen2.5-coder:7b through Ollama, fully on the RTX 4050 at 40 tokens/s. Tried; it could not write these code changes, and we say so.<br>Agents: claude-code (Claude) or terminus-2 (Groq), both in Harbor. Also: tugboat dataset (SWE-bench format export), tugboat doctor (machine check), 147 automated tests.<br>Built with: Claude Code. Keys stay in .env; docs/MODELS.md lists every model.</p></div>'
slides.append((page("Technologies used in the solution", b, 8, "Stack"), "Technologies: "+"; ".join(t+" - "+p for t,p in tech)+". Three providers: Claude, Groq free plan, local Ollama qwen2.5-coder:7b (could not write these changes). 147 tests pass."))

# 9 cost
stats=[("$0.00","spent so far","every run log's cost meter; Groq's free plan bills nothing"),("439k","tokens used so far","60 model calls and agent jobs on Groq"),("3","agent jobs paused","by Groq's daily cap, after up to 49k tokens; a rerun resumes")]
b=""
for i,(v,l,s) in enumerate(stats):
    b += f'<div class="card abs" style="left:{100+i*590}px;top:200px;width:550px;height:290px"><div class="teal" style="font-size:96px;font-weight:800;line-height:1">{v}</div><div style="font-size:30px;font-weight:700;margin-top:12px">{l}</div><div style="font-size:22px;color:#41506A;margin-top:8px;line-height:1.35">{s}</div></div>'
b += '<div class="abs" style="left:100px;top:530px;font-size:28px;font-weight:700">Tokens by stage: run logs and agent trajectories</div>'
bars=[("build","174k · 27x",174),("spec","118k · 19x",118),("build (agent)","85k · 3x",85),("critic","63k · 11x",63)]
for i,(n,l,v) in enumerate(bars):
    y=590+i*62
    b += f'<div class="abs" style="left:100px;top:{y}px;width:200px;font-size:24px;line-height:46px">{n}</div><div class="abs" style="left:300px;top:{y}px;width:{v/174*900:.0f}px;height:46px;border-radius:10px;background:{"#0E7C86" if i==0 else "#7FC2C8"}"></div><div class="abs" style="left:{320+v/174*900:.0f}px;top:{y}px;font-size:24px;line-height:46px;color:#41506A">{l}</div>'
b += '<div class="abs" style="left:100px;top:860px;width:1720px;font-size:25px;line-height:1.45;color:#41506A;background:#E6F4F5;border-radius:18px;padding:24px 36px">The same calls at Claude\'s list prices in tugboat.toml would cost about $2.91. On Groq\'s free plan the daily token cap allows about one agent job a day, so a full batch needs Groq\'s Developer plan or a Claude key; replaying a run costs nothing.</div>'
slides.append((page("Estimated implementation cost", b, 9, "Cost"), "Cost: $0.00 spent so far; 439k tokens, 60 calls and agent jobs on Groq; 3 agent jobs paused by the daily cap. Tokens by stage: build 174k, spec 118k, build agent 85k, critic 63k. At Claude list prices about $2.91."))

# 10 deliverables
dl=[("✓","Runnable source","One command per step: tugboat run, judge, replay"),("✓","Sample outputs","5 task packages in Harbor 0.25.0 format"),("✓","Validation evidence","Every check per task, with its logs"),("✓","Technical explanation","Design, models, limits: docs/"),("✓","Demo video","2.5-minute narrated walkthrough: submission/Tugboat-demo.mp4"),("✓","AI tools declared","Every model and tool used")]
b=""
for i,(m,t,p) in enumerate(dl):
    c="#1E8E4E" if m=="✓" else "#C3CCD9"
    b += f'<div class="abs" style="left:100px;top:{190+i*82}px;width:36px;height:36px;border-radius:50%;background:{c};color:#fff;font-weight:700;font-size:22px;text-align:center;line-height:36px">{m}</div><div class="abs" style="left:156px;top:{184+i*82}px;width:640px"><div style="font-size:26px;font-weight:700">{t}</div><div style="font-size:21px;color:#41506A">{p}</div></div>'
tasks=["exception-notes","help-sections","negative-numbers","no-color-env","option-separator"]
b += '<div class="card abs" style="left:830px;top:180px;width:990px;height:500px;padding:24px 30px"><div style="font-size:28px;font-weight:700;margin-bottom:12px">Every check, every task</div><div style="display:grid;grid-template-columns:260px repeat(8,1fr);row-gap:10px;align-items:center;text-align:center;font-size:22px">'
b += '<div></div>'+"".join(f'<div class="teal" style="font-weight:700">G{j}</div>' for j in range(8))
for t in tasks:
    b += f'<div style="text-align:left;font-size:21px">{t}</div>'+"".join(f'<div><span class="dot {"w" if j==6 else "p"}"></span></div>' for j in range(8))
b += '</div><div style="font-size:21px;color:#41506A;margin-top:18px;line-height:1.4"><span style="color:#1E8E4E">●</span> passed  <span style="color:#A9B4C2">●</span> waiting (G6: a second model solving blind needs model tokens)<br>Wrong versions caught: 91 of 93. Breaks of old code caught: 88 of 88. 2,459 of click\'s own tests guard each task.</div></div>'
b += '<div class="card abs" style="left:830px;top:705px;width:490px;height:250px;padding:24px 28px;background:#E6F4F5"><div style="font-size:26px;font-weight:700;color:#0E7C86">Official Harbor check, 6 Dec 2026</div><div style="font-size:23px;line-height:1.4;margin-top:8px;color:#0F1B2D">harbor run -a nop = 0.0 and -a oracle = 1.0 on all 5 tasks: 10 of 10, no environment errors.</div></div>'
b += '<div class="card abs" style="left:1340px;top:705px;width:480px;height:250px;padding:24px 28px"><div style="font-size:26px;font-weight:700">Plainly</div><div style="font-size:22px;line-height:1.4;margin-top:8px;color:#41506A">The 5 tasks were built by hand with Claude Code\'s help (each task.toml says so). The pipeline runs end to end on real issues, but on Groq\'s free plan its builds have not yet produced a task passing every gate.</div></div>'
b += '<div class="abs" style="left:100px;top:700px;width:680px;font-size:22px;line-height:1.5;color:#41506A">Human review stops (seeds, spec, patch, dock) with plain-language explanations; every decision is logged. <b>tugboat dataset</b> exports in SWE-bench format; <b>tugboat doctor</b> checks the machine; 147 tests pass.</div>'
slides.append((page("As the hackathon asks: deliverables and evidence", b, 10, "Evidence"), "Deliverables. Official Harbor checks (harbor run -p task -a nop|oracle -k 1): nop 0.0 and oracle 1.0 on all 5 tasks, 10 of 10 (evidence/official-check-2026-12-06/). Gates G0-G5 and G7 pass on all five; G6 waits for model tokens. Mutation: 91 of 93 wrong versions caught, 88 of 88 breaks caught, 2,459 click tests guard each task. Honest note: the five tasks were built by hand with Claude Code's help; the pipeline runs end to end on real issues but on Groq's free plan has not yet produced a task passing every gate."))

# 11 closing
slides.append(("""<!DOCTYPE html><html><head><meta charset="utf-8"><style>%s</style></head><body style="background:#0F1B2D">
<div class="abs" style="left:0;top:0;width:1920px;height:1080px;background:#0F1B2D"></div>
<div class="abs" style="left:0;top:0;width:1920px;text-align:center;top:300px;font-size:130px;font-weight:800;color:#fff;letter-spacing:-3px">Thank you</div>
<div class="abs" style="left:810px;top:490px;width:300px;height:6px;background:#0E7C86"></div>
<div class="abs" style="left:0;width:1920px;text-align:center;top:540px;font-size:44px;color:#B9C6D8">Tugboat · Team Avengers Assemble · Leader: Mukul</div>
<div class="abs" style="left:0;width:1920px;text-align:center;top:620px;font-size:30px;color:#7FD4DB">Real feature requests in. Proven Harbor tasks out.</div>
</body></html>""" % CSS, "Thank you. Tugboat, Team Avengers Assemble, leader Mukul."))

pngs=[]
for i,(h,_) in enumerate(slides,1):
    f=D/f"s{i:02d}.html"; f.write_text(h,encoding="utf-8")
    png=D/f"s{i:02d}.png"
    subprocess.run([EDGE,"--headless=new","--hide-scrollbars","--window-size=1920,1080",f"--screenshot={png}",f.as_uri()],check=True,capture_output=True)
    pngs.append(png)
imgs=[Image.open(p).convert("RGB") for p in pngs]
imgs[0].save(SUB/"Tugboat-deck.pdf",save_all=True,append_images=imgs[1:],resolution=144)
prs=Presentation(); prs.slide_width=Emu(12192000); prs.slide_height=Emu(6858000)
for p,(_,n) in zip(pngs,slides):
    s=prs.slides.add_slide(prs.slide_layouts[6])
    s.shapes.add_picture(str(p),0,0,prs.slide_width,prs.slide_height)
    s.notes_slide.notes_text_frame.text=n
prs.save(SUB/"Tugboat-deck.pptx")
print("done",len(slides))
