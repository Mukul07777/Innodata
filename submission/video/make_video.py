"""Tugboat demo video: animated light-theme scenes + real command output + Indian English narration.

Run from the scratchpad video folder:
  uv run --with playwright --with imageio-ffmpeg python make_video.py [--preview]
"""
import html, json, re, subprocess, sys, time
from pathlib import Path

import imageio_ffmpeg

HERE = Path(__file__).resolve().parent
REPO = Path("C:/Users/HP/Desktop/INNODATA")
EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
FPS = 30
FF = imageio_ffmpeg.get_ffmpeg_exe()
LEAD, TAIL = 0.6, 0.9  # silence before and after each scene's narration

dur = json.loads((HERE / "durations.json").read_text())
order = [n for n, _ in json.loads((HERE / "narration.json").read_text(encoding="utf-8"))]
scene_len = {n: round(dur[n] + LEAD + TAIL, 2) for n in order}
TOTAL = sum(scene_len.values())


def cap(name: str) -> str:
    text = (HERE / "cap" / name).read_text(encoding="utf-8", errors="replace")
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def term_lines(lines, start, end, cls=""):
    """Terminal output lines appearing evenly between start and end seconds."""
    out, n = [], max(1, len(lines))
    for i, ln in enumerate(lines):
        at = start + (end - start) * i / n
        c = "ok" if "[ok]" in ln else "warn" if "[!!]" in ln or "fix:" in ln else ""
        ln = esc(ln).replace("[ok]", '<b class="g">[ok]</b>').replace("[!!]", '<b class="a">[!!]</b>')
        out.append(f'<div class="ln {c} {cls}" data-at="{at:.2f}">{ln or "&nbsp;"}</div>')
    return "\n".join(out)


def terminal(cmd, lines_html, title="Windows Terminal  ·  INNODATA", cmd_at=0.8, h=760):
    return f'''<div class="term" style="height:{h}px" data-at="0.2">
  <div class="bar"><i></i><i></i><i></i><span>{title}</span></div>
  <div class="body"><div class="cmd"><span class="p">PS C:\\INNODATA&gt;</span> <span data-type="{cmd_at}" data-full="{esc(cmd)}"></span><span class="cur"></span></div>
  {lines_html}</div></div>'''


def scene(name, inner, chapter):
    return f'<section class="scene" data-name="{name}" data-dur="{scene_len[name]}" data-chapter="{esc(chapter)}">{inner}</section>'


# ---------------------------------------------------------------- scenes
S = []

S.append(scene("title", f'''
<div class="hero">
  <div class="kick" data-at="0.3">INNODATA AI HACKATHON · TRACK 1 · CODING TASK FACTORY</div>
  <h1 class="mega" data-at="0.7">Tugboat</h1>
  <p class="lead" data-at="1.4">Real feature requests in. Proven Harbor tasks out.</p>
  <div class="chips" data-at="2.4"><span>Team Avengers Assemble</span><span>Leader: Mukul</span><span>pallets/click 8.5.1</span><span>Harbor 0.25</span></div>
</div>
<svg class="waves" viewBox="0 0 3840 260" preserveAspectRatio="none" data-drift="60">
  <path d="M0 120 Q 240 60 480 120 T 960 120 T 1440 120 T 1920 120 T 2400 120 T 2880 120 T 3360 120 T 3840 120 V260 H0Z" fill="#DDF1F2"/>
  <path d="M0 170 Q 240 120 480 170 T 960 170 T 1440 170 T 1920 170 T 2400 170 T 2880 170 T 3360 170 T 3840 170 V260 H0Z" fill="#B9E3E6"/>
</svg>
<div class="boat" data-bob="1"><svg width="220" height="150" viewBox="0 0 220 150"><rect x="70" y="30" width="60" height="45" rx="6" fill="#0F1B2D"/><rect x="82" y="40" width="14" height="14" rx="3" fill="#FCD34D"/><rect x="104" y="40" width="14" height="14" rx="3" fill="#FCD34D"/><rect x="92" y="5" width="18" height="30" rx="3" fill="#0E7C86"/><path d="M10 75 H210 L180 130 H40 Z" fill="#0E7C86"/><rect x="10" y="72" width="200" height="8" rx="4" fill="#0F1B2D"/></svg></div>
''', "Introduction"))

S.append(scene("problem", '''
<h2 class="t" data-at="0.2">Why another way to make coding tasks?</h2>
<div class="two">
  <div class="card soft-red" data-at="1.0"><div class="ct">Typical benchmarks</div>
    <ul><li data-at="1.8">Reuse bug fixes that are already merged</li><li data-at="3.4">The answer may be in a model's training data</li><li data-at="5.0">Static: they age as models learn them</li></ul></div>
  <div class="card soft-teal" data-at="7.5"><div class="ct">Tugboat</div>
    <ul><li data-at="8.5">Starts from <b>open feature requests</b> the library does not have yet</li><li data-at="11">Makes fresh tasks on demand, from a tagged release</li><li data-at="13">Every task proven in Docker before it ships</li></ul></div>
</div>''', "The problem"))

flow_boxes = [("Open issues", "75 from GitHub", 1.0), ("Triage", "61 kept", 4.5), ("Spec + critic", "numbered rules", 9.5),
              ("Build + tests", "written blind", 15.5), ("Checks G0–G7", "in Docker", 22.5), ("Dock", "task + evidence", 26.5)]
fb = "".join(f'<div class="fbox{" end" if i == 5 else ""}" data-at="{at}"><b>{a}</b><span>{b}</span></div>'
             + (f'<div class="arrow" data-at="{at + 0.6}">→</div>' if i < 5 else "") for i, (a, b, at) in enumerate(flow_boxes))
gates = [("G0", "harbor lint"), ("G1", "empty agent scores 0"), ("G2", "reference scores 1"), ("G3", "test lists exact"),
         ("G4", "mutants caught"), ("G5", "old code guarded"), ("G6", "fresh agent solves"), ("G7", "not upstream")]
gb = "".join(f'<div class="gate" data-at="{23.0 + i * 0.35:.2f}"><b>{g}</b><span>{d}</span></div>' for i, (g, d) in enumerate(gates))
S.append(scene("flow", f'''
<h2 class="t" data-at="0.2">The pipeline, end to end</h2>
<div class="flow">{fb}</div>
<div class="repair" data-at="29.5"><span>failed? repaired at most twice</span> → <b>rejected, with its reason</b></div>
<div class="gates">{gb}</div>''', "How it works"))

stops = [("1", "Seeds", "Which requests become tasks"), ("2", "Statement", "Are the rules clear and testable?"),
         ("3", "Patch", "Is the reference change right?"), ("4", "Finished task", "Do the checks prove it?")]
sb = "".join(f'<div class="stop" data-at="{4.0 + i * 1.6:.1f}"><div class="num">{n}</div><b>{a}</b><span>{b}</span>'
             f'<div class="acts">approve · edit · redo · reject</div></div>' for i, (n, a, b) in enumerate(stops))
S.append(scene("human", f'''
<h2 class="t" data-at="0.2">A person stays in control</h2>
<p class="sub" data-at="1.2">The run stops at four points, and explains in plain words what to check.</p>
<div class="stops">{sb}</div>
<div class="note" data-at="12">Every decision, and its reason, is written to the run log.</div>''', "Human review"))

doc = [l for l in cap("doctor.txt").splitlines()]
S.append(scene("doctor", terminal("uv run python -m tugboat doctor", term_lines(doc, 3.0, 14.0)), "Live: tugboat doctor"))

st = [l for l in cap("status.txt").splitlines()]
S.append(scene("status", terminal("uv run python -m tugboat status --run groq-run-3", term_lines(st, 3.0, 13.0)),
               "Live: tugboat status"))

S.append(scene("review", '''
<h2 class="t" data-at="0.2">A real review stop: issue #742</h2>
<div class="two">
  <div class="card soft-red" data-at="1.0"><div class="ct">The model's statement</div>
   <p class="rule bad" data-at="3.0"><b>R1.</b> The parser should raise an error when a short option is followed directly by its argument, <u>unless require_space is True</u>.</p>
   <p class="why" data-at="5.0">Backwards: the setting should <b>turn on</b> the error. And R6 contradicts R1.</p></div>
  <div class="card soft-teal" data-at="7.5"><div class="ct">The reviewer's edit: 9 checkable rules</div>
   <p class="rule good" data-at="8.5"><b>R1.</b> With require_space=True, <code>-hlocalhost</code> exits with code 2 and prints <code>Error: Option '-h' requires a space before its value.</code></p>
   <p class="rule good" data-at="10">With require_space=True, <code>-h localhost</code> exits 0, value "localhost".</p>
   <p class="rule good" data-at="11.5">Long forms <code>--host=localhost</code> are not affected.</p></div>
</div>
<div class="mini" data-at="14"><span class="p">PS C:\\INNODATA&gt;</span> uv run python -m tugboat review seed-742.spec --edit-file seed-742.spec.json<br><b class="g">Recorded: seed-742.spec edit.</b></div>''',
               "Live: a review decision"))

tree = '''<div class="tree">
<div data-at="1.0">📁 tasks/click-cf19179/no-color-env/</div>
<div data-at="2.0" class="i1">📄 instruction.md <em>the only file the AI sees</em></div>
<div data-at="3.5" class="i1">📁 solution/ <em>solution.patch, solve.sh</em></div>
<div data-at="5.0" class="i1">📁 tests/</div>
<div data-at="5.6" class="i2">📄 fail_to_pass.json <em>5 feature tests</em></div>
<div data-at="6.2" class="i2">📄 pass_to_pass.json <em>2,442 old tests</em></div>
<div data-at="6.8" class="i2">📁 feature/ · guard/ · regression/ · test.sh</div>
<div data-at="8.5" class="i1">📁 environment/ <em>Dockerfile at the base commit</em></div>
<div data-at="10" class="i1">📄 task.toml <em>repo, base commit, license</em></div></div>'''
toml = '''<div class="code" data-at="10.5"><div class="ct2">task.toml</div><pre>[metadata]
<b>base_commit</b> = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
repo = "https://github.com/pallets/click"
repo_tag = "8.5.1"
license = "BSD-3-Clause"
upstream_request = ".../pallets/click/issues/3022"</pre></div>'''
S.append(scene("package", f'<h2 class="t" data-at="0.2">Every task is a Harbor 0.25 package</h2><div class="two">{tree}{toml}</div>',
               "The task package"))

nop_lines = ["  1/1 Mean: 0.000 ━━━━━━━━━━━━━━━━━━━━━━━━━━ 0:01:09", "┃ Trials ┃ Exceptions ┃  Mean ┃", "│      1 │          0 │ 0.000 │"]
ora_lines = ["  1/1 Mean: 1.000 ━━━━━━━━━━━━━━━━━━━━━━━━━━ 0:01:02", "┃ Trials ┃ Exceptions ┃  Mean ┃", "│      1 │          0 │ 1.000 │"]
tasks5 = ["exception-notes", "help-sections", "negative-numbers", "no-color-env", "option-separator"]
grid = "".join(f'<tr data-at="{14.5 + i * 0.6:.1f}"><td>{t}</td><td class="z">0.0</td><td class="o">1.0</td></tr>' for i, t in enumerate(tasks5))
S.append(scene("harbor", f'''
<h2 class="t" data-at="0.2">The official checks, the guide's exact commands</h2>
<div class="two w">
 <div class="term small" data-at="0.6"><div class="bar"><i></i><i></i><i></i><span>Harbor 0.25.0 in Docker</span></div><div class="body">
  <div class="cmd"><span class="p">$</span> <span data-type="1.5" data-full="harbor run -p no-color-env -a nop -k 1 --no-delete -y"></span></div>
  {term_lines(nop_lines, 4.0, 6.0)}
  <div class="cmd" data-at="7.0"><span class="p">$</span> <span data-type="7.2" data-full="harbor run -p no-color-env -a oracle -k 1 --no-delete -y"></span></div>
  {term_lines(ora_lines, 10.0, 12.0)}
 </div></div>
 <div class="card plain" data-at="13.5"><div class="ct">All five tasks</div>
  <table class="res"><tr><th>task</th><th>nop</th><th>oracle</th></tr>{grid}</table>
  <div class="big ok" data-at="18.5">10 / 10 as expected · 0 environment errors</div></div>
</div>''', "Official Harbor checks"))

S.append(scene("gates", '''
<h2 class="t" data-at="0.2">Proof that the tests mean something</h2>
<div class="stats">
 <div class="stat" data-at="2.5"><div class="n"><span data-count="91" data-at2="2.5">0</span><small> / 93</small></div><span>deliberately wrong versions caught (mutation testing)</span></div>
 <div class="stat" data-at="6.5"><div class="n"><span data-count="88" data-at2="6.5">0</span><small> / 88</small></div><span>breaks of old code caught</span></div>
 <div class="stat" data-at="10.5"><div class="n"><span data-count="2459" data-at2="10.5">0</span></div><span>of click's own tests guard every task</span></div>
</div>''', "Mutation testing"))

S.append(scene("webapp", '''
<h2 class="t" data-at="0.2">A web app anyone can follow</h2>
<div class="shots">
 <div class="browser" data-at="0.8"><div class="bbar"><i></i><i></i><i></i><span>localhost:5173 / tasks / no-color-env</span></div><img src="SHOT_TASK"></div>
 <div class="browser b2" data-at="2.2"><div class="bbar"><i></i><i></i><i></i><span>localhost:5173</span></div><img src="SHOT_HOME"></div>
</div>''', "The web app"))

S.append(scene("models", '''
<h2 class="t" data-at="0.2">Runs on three kinds of model</h2>
<div class="three">
 <div class="card plain" data-at="1.0"><div class="ct">Claude</div><p>Opus 5.5 writes,<br>Sonnet 5.5 solves blind</p></div>
 <div class="card plain" data-at="2.0"><div class="ct">Groq free plan</div><p>gpt-oss-120b and 20b,<br>budget guard at 75% of the cap</p></div>
 <div class="card plain" data-at="3.0"><div class="ct">Your own GPU</div><p>Ollama, qwen2.5-coder 7B,<br>fully on an RTX 4050</p></div>
</div>
<div class="card honest" data-at="5.5"><div class="ct">To be transparent</div>
 <p>The five submitted tasks were built by hand with Claude Code's help, to prove the format and every check; each task.toml says so.
 The pipeline runs end to end on real issues, and its own builds continue as the token budget allows.</p></div>''',
               "Models, honestly"))

S.append(scene("close", '''
<div class="hero">
  <h1 class="mega" data-at="0.3">Tugboat</h1>
  <p class="lead" data-at="1.0">Fresh, verified coding tasks, with a person in control.</p>
  <div class="chips" data-at="2.0"><span>github.com/Mukul07777/Innodata</span><span>Team Avengers Assemble</span></div>
  <p class="thanks" data-at="4.0">Thank you!</p>
</div>
<svg class="waves" viewBox="0 0 3840 260" preserveAspectRatio="none" data-drift="60">
  <path d="M0 120 Q 240 60 480 120 T 960 120 T 1440 120 T 1920 120 T 2400 120 T 2880 120 T 3360 120 T 3840 120 V260 H0Z" fill="#DDF1F2"/>
  <path d="M0 170 Q 240 120 480 170 T 960 170 T 1440 170 T 1920 170 T 2400 170 T 2880 170 T 3360 170 T 3840 170 V260 H0Z" fill="#B9E3E6"/>
</svg>''', "Thank you"))

CSS = '''
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:1920px;height:1080px;overflow:hidden;background:#F7F9FC;font-family:"Segoe UI",system-ui,sans-serif;color:#0F1B2D}
.scene{position:absolute;inset:0;padding:120px 140px 90px;display:none}
.brand{position:absolute;left:60px;top:36px;font-weight:800;font-size:28px;color:#0F1B2D;z-index:5;letter-spacing:.5px}
.brand i{display:inline-block;width:14px;height:14px;border-radius:4px;background:#0E7C86;margin-right:10px}
.chap{position:absolute;right:60px;top:40px;font-size:22px;letter-spacing:3px;color:#0E7C86;font-weight:600;text-transform:uppercase;z-index:5}
.prog{position:absolute;left:0;bottom:0;height:8px;background:#0E7C86;z-index:6}
.progbg{position:absolute;left:0;right:0;bottom:0;height:8px;background:#E3E9F1;z-index:5}
h2.t{font-size:64px;font-weight:800;letter-spacing:-1px;margin-bottom:50px}
.sub{font-size:32px;color:#475569;margin:-30px 0 40px}
.hero{position:absolute;left:180px;top:220px;right:180px}
.kick{font-size:26px;letter-spacing:5px;color:#0E7C86;font-weight:600}
.mega{font-size:220px;font-weight:900;letter-spacing:-6px;line-height:1.05;margin:20px 0}
.lead{font-size:46px;color:#334155}
.chips{margin-top:50px;display:flex;gap:18px;flex-wrap:wrap}
.chips span{background:#fff;border:2px solid #D6E2EE;border-radius:40px;padding:14px 28px;font-size:28px;font-weight:600;box-shadow:0 6px 20px rgba(15,27,45,.06)}
.thanks{font-size:60px;font-weight:800;color:#0E7C86;margin-top:50px}
.waves{position:absolute;left:0;bottom:0;width:3840px;height:260px}
.boat{position:absolute;right:300px;bottom:120px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:50px}
.two.w{grid-template-columns:1.15fr 1fr}
.three{display:grid;grid-template-columns:repeat(3,1fr);gap:40px;margin-bottom:40px}
.card{background:#fff;border-radius:24px;padding:44px 48px;box-shadow:0 18px 50px rgba(15,27,45,.08);border:2px solid #E6ECF3}
.card .ct{font-size:36px;font-weight:800;margin-bottom:26px}
.card p{font-size:30px;line-height:1.5;color:#334155}
.card ul{list-style:none}.card li{font-size:32px;line-height:1.45;margin:18px 0;padding-left:44px;position:relative;color:#1E293B}
.soft-red li:before{content:"✕";position:absolute;left:0;color:#DC2626;font-weight:800}
.soft-teal li:before{content:"✓";position:absolute;left:0;color:#0E7C86;font-weight:800}
.soft-red{border-color:#FBD5D5;background:#FFF8F8}.soft-teal{border-color:#BEE5E8;background:#F3FBFB}
.honest{border-color:#FDE7B0;background:#FFFBEF}
.flow{display:flex;align-items:center;gap:14px;margin-top:20px}
.fbox{background:#fff;border:3px solid #0E7C86;border-radius:22px;padding:30px 14px;flex:1;white-space:nowrap;text-align:center;box-shadow:0 12px 34px rgba(14,124,134,.12)}
.fbox b{display:block;font-size:28px}.fbox span{font-size:22px;color:#475569}
.fbox.end{background:#0E7C86;color:#fff}.fbox.end span{color:#D9F3F4}
.arrow{font-size:40px;color:#0E7C86;font-weight:800}
.repair{margin:40px 0 0 560px;font-size:28px;color:#B45309;background:#FFF7E6;border:2px solid #FCD9A0;border-radius:16px;padding:16px 26px;display:inline-block}
.gates{display:grid;grid-template-columns:repeat(8,1fr);gap:16px;margin-top:60px}
.gate{background:#fff;border-radius:18px;padding:22px 16px;text-align:center;border:2px solid #E6ECF3}
.gate b{display:block;font-size:34px;color:#0E7C86}.gate span{font-size:20px;color:#475569}
.stops{display:grid;grid-template-columns:repeat(4,1fr);gap:34px}
.stop{background:#fff;border-radius:24px;padding:40px 34px;border:2px solid #E6ECF3;box-shadow:0 16px 44px rgba(15,27,45,.07)}
.stop .num{width:64px;height:64px;border-radius:50%;background:#0E7C86;color:#fff;font-size:34px;font-weight:800;display:flex;align-items:center;justify-content:center;margin-bottom:22px}
.stop b{display:block;font-size:36px;margin-bottom:10px}.stop span{font-size:26px;color:#475569}
.stop .acts{margin-top:24px;font-size:22px;color:#0E7C86;font-weight:600}
.note{margin-top:60px;font-size:34px;font-weight:600;color:#0F1B2D;background:#fff;border-left:8px solid #0E7C86;padding:24px 34px;border-radius:12px;display:inline-block}
.term{background:#FFFFFF;border-radius:20px;box-shadow:0 24px 70px rgba(15,27,45,.12);border:2px solid #E1E7EF;overflow:hidden}
.term .bar{height:56px;background:#EEF2F7;display:flex;align-items:center;padding:0 22px;gap:10px;border-bottom:2px solid #E1E7EF}
.term .bar i,.bbar i{width:16px;height:16px;border-radius:50%;background:#F87171}.term .bar i:nth-child(2),.bbar i:nth-child(2){background:#FBBF24}.term .bar i:nth-child(3),.bbar i:nth-child(3){background:#34D399}
.term .bar span{margin-left:16px;font-size:20px;color:#64748B}
.term .body{padding:26px 34px;font-family:"Cascadia Mono",Consolas,monospace;font-size:23px;line-height:1.5;color:#1E293B}
.ln{white-space:pre-wrap;min-height:1.5em}
.term.small .body{font-size:22px}
.cmd{font-weight:700;margin-bottom:14px}.p{color:#0E7C86;font-weight:700}
.cur{display:inline-block;width:12px;height:26px;background:#0E7C86;vertical-align:middle;margin-left:4px}
.ln.warn{color:#92400E}.g{color:#059669}.a{color:#D97706}
.rule{font-size:28px!important;line-height:1.5;margin:14px 0;padding:16px 20px;border-radius:12px}
.rule.bad{background:#FEE2E2}.rule.bad u{text-decoration-color:#DC2626;text-decoration-thickness:3px}
.rule.good{background:#DCF5F3}.why{color:#B91C1C!important;font-weight:600}
code{font-family:"Cascadia Mono",Consolas,monospace;font-size:24px;background:rgba(15,27,45,.06);padding:2px 8px;border-radius:6px}
.mini{margin-top:40px;font-family:"Cascadia Mono",Consolas,monospace;font-size:24px;background:#fff;border:2px solid #E1E7EF;border-radius:16px;padding:20px 30px;line-height:1.6}
.tree{background:#fff;border-radius:24px;padding:40px 44px;border:2px solid #E6ECF3;font-size:30px;line-height:1.9;box-shadow:0 18px 50px rgba(15,27,45,.08)}
.tree .i1{padding-left:50px}.tree .i2{padding-left:100px}.tree em{font-style:normal;color:#0E7C86;font-size:24px;margin-left:12px}
.code{background:#fff;border-radius:24px;border:2px solid #E6ECF3;padding:36px 40px;box-shadow:0 18px 50px rgba(15,27,45,.08);align-self:start}
.code .ct2{font-size:30px;font-weight:800;margin-bottom:18px}
.code pre{font-family:"Cascadia Mono",Consolas,monospace;font-size:24px;line-height:1.7;white-space:pre-wrap}
.code b{color:#0E7C86;background:#DCF5F3;padding:0 6px;border-radius:6px}
.res{width:100%;border-collapse:collapse;font-size:28px}.res th{text-align:left;color:#64748B;font-weight:600;padding:8px 0;font-size:24px}
.res td{padding:12px 0;border-top:2px solid #EEF2F7}.res .z{color:#475569;font-weight:700}.res .o{color:#059669;font-weight:800}
.big{margin-top:28px;font-size:30px;font-weight:800}.big.ok{color:#059669}
.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:44px;margin-top:40px}
.stat{background:#fff;border-radius:28px;padding:60px 46px;border:2px solid #E6ECF3;box-shadow:0 18px 50px rgba(15,27,45,.08)}
.stat .n{font-size:120px;font-weight:900;color:#0E7C86;letter-spacing:-3px;line-height:1}
.stat .n small{font-size:56px;color:#94A3B8}.stat span{display:block;margin-top:22px;font-size:30px;color:#334155}
.shots{position:relative;height:760px}
.browser{position:absolute;left:0;top:0;width:980px;border-radius:18px;overflow:hidden;box-shadow:0 30px 80px rgba(15,27,45,.18);border:2px solid #E1E7EF;background:#fff}
.browser.b2{left:660px;top:110px;width:980px}
.bbar{height:48px;background:#EEF2F7;display:flex;align-items:center;gap:9px;padding:0 18px}
.bbar span{margin-left:14px;font-size:18px;color:#64748B;background:#fff;border-radius:8px;padding:4px 14px}
.browser img{display:block;width:100%}
'''

JS = '''
const S=[...document.querySelectorAll('.scene')];let starts=[],acc=0;S.forEach(s=>{starts.push(acc);acc+=+s.dataset.dur});
const TOTAL=acc;const ease=x=>{x=Math.min(1,Math.max(0,x));return 1-Math.pow(1-x,3)};
function render(t){
 let cur=0;S.forEach((s,i)=>{if(t>=starts[i])cur=i});
 S.forEach((s,i)=>{
  const lt=t-starts[i],d=+s.dataset.dur,vis=i===cur;s.style.display=vis?'block':'none';if(!vis)return;
  s.style.opacity=Math.min(ease(lt/0.4),1-Math.max(0,(lt-(d-0.35))/0.35));
  s.querySelectorAll('[data-at]').forEach(e=>{const k=ease((lt-+e.dataset.at)/0.55);e.style.opacity=k;e.style.transform=`translateY(${(1-k)*26}px)`});
  s.querySelectorAll('[data-type]').forEach(e=>{const n=Math.max(0,Math.floor((lt-+e.dataset.type)*32));e.textContent=e.dataset.full.slice(0,n)});
  s.querySelectorAll('.cur').forEach(e=>{e.style.opacity=(Math.floor(lt*2)%2)?0:1});
  s.querySelectorAll('[data-count]').forEach(e=>{const k=ease((lt-+e.dataset.at2)/1.6);e.textContent=Math.round(k*+e.dataset.count).toLocaleString('en-US')});
  s.querySelectorAll('[data-drift]').forEach(e=>{e.style.transform=`translateX(${-((lt*+e.dataset.drift)%1920)}px)`});
  s.querySelectorAll('[data-bob]').forEach(e=>{e.style.transform=`translateY(${Math.sin(lt*2)*8}px) rotate(${Math.sin(lt*1.6)*2}deg)`});
  document.getElementById('chap').textContent=s.dataset.chapter;
 });
 document.getElementById('prog').style.width=(100*t/TOTAL)+'%';
}
window.render=render;window.TOTAL=TOTAL;
'''

page = f'''<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<div class="brand"><i></i>Tugboat</div><div class="chap" id="chap"></div><div class="progbg"></div><div class="prog" id="prog"></div>
{"".join(S)}
<script>{JS}</script></body></html>'''
shots = REPO / "submission" / "shots"
page = page.replace("SHOT_TASK", (shots / "task.png").as_uri()).replace("SHOT_HOME", (shots / "home.png").as_uri())
(HERE / "player.html").write_text(page, encoding="utf-8")
print(f"{len(order)} scenes, {TOTAL:.1f} s")

# ---------------------------------------------------------------- audio track
parts = []
for n in order:
    wav = HERE / "audio" / f"{n}.wav"
    subprocess.run([FF, "-y", "-loglevel", "error", "-i", str(HERE / "audio" / f"{n}.mp3"), "-af",
                    f"adelay={int(LEAD * 1000)}:all=1,apad=whole_dur={scene_len[n]}", "-ar", "48000", "-ac", "2",
                    str(wav)], check=True)
    parts.append(wav)
(HERE / "audio" / "list.txt").write_text("".join(f"file '{p.as_posix()}'\n" for p in parts))
subprocess.run([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(HERE / "audio" / "list.txt"),
                "-c:a", "pcm_s16le", str(HERE / "audio" / "track.wav")], check=True)

# ---------------------------------------------------------------- frames
from playwright.sync_api import sync_playwright

preview = "--preview" in sys.argv
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EDGE, headless=True)
    pg = b.new_page(viewport={"width": 1920, "height": 1080})
    pg.goto((HERE / "player.html").as_uri())
    pg.wait_for_timeout(800)
    if preview:  # one still from the middle of every scene
        t = 0
        for n in order:
            pg.evaluate(f"render({t + scene_len[n] * 0.75})")
            pg.screenshot(path=str(HERE / f"prev-{n}.png"))
            t += scene_len[n]
        sys.exit(0)
    out = REPO / "submission" / "Tugboat-demo.mp4"
    enc = subprocess.Popen([FF, "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg",
                            "-i", "-", "-i", str(HERE / "audio" / "track.wav"), "-c:v", "libx264", "-preset", "medium",
                            "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest",
                            "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    frames = int(TOTAL * FPS)
    t0 = time.time()
    for i in range(frames):
        pg.evaluate(f"render({i / FPS})")
        enc.stdin.write(pg.screenshot(type="jpeg", quality=93))
        if i % 600 == 0:
            print(f"frame {i}/{frames}  {time.time() - t0:.0f}s", flush=True)
    enc.stdin.close()
    enc.wait()
    b.close()
print("wrote", out)
