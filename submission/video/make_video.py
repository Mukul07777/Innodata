"""Tugboat demo video: animated scenes, real command output, a natural Indian English voice, captions
that follow each spoken word, and a soft music bed.

  uv run --with edge-tts --with imageio-ffmpeg python tts.py      # voice + word timings
  uv run --with numpy python music.py 160                         # music bed
  uv run --with playwright --with imageio-ffmpeg python make_video.py [--preview]

Every animation is timed to the word that introduces it (words.json), so the picture follows the voice.
"""
import html, json, re, subprocess, sys, time
from pathlib import Path

import imageio_ffmpeg

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
FPS = 30
FF = imageio_ffmpeg.get_ffmpeg_exe()
LEAD, TAIL = 0.35, 0.55  # silence before and after each scene's voice

dur = json.loads((HERE / "durations.json").read_text())
WORDS = json.loads((HERE / "words.json").read_text())
order = [n for n, _ in json.loads((HERE / "narration.json").read_text(encoding="utf-8"))]
scene_len = {n: round(dur[n] + LEAD + TAIL, 2) for n in order}
TOTAL = sum(scene_len.values())


def cue(scene: str, word: str, nth: int = 1, d: float = 0.0) -> float:
    """Seconds into the scene when `word` (its nth match, by prefix, any case) starts being spoken."""
    want = word.lower()
    seen = 0
    for off, _, w in WORDS[scene]:
        if re.sub(r"[^\w-]", "", w.lower()).startswith(want):
            seen += 1
            if seen == nth:
                return round(off + LEAD + d, 2)
    raise KeyError(f"{scene}: no word {word!r} (#{nth})")


def cap(name: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*m", "", (HERE / "cap" / name).read_text(encoding="utf-8", errors="replace"))


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def term_lines(lines, start, end):
    out, n = [], max(1, len(lines))
    for i, ln in enumerate(lines):
        at = start + (end - start) * i / n
        cls = "warn" if "[!!]" in ln or "fix:" in ln else "dim" if ln.startswith("  ") and "[" not in ln else ""
        ln = esc(ln).replace("[ok]", '<b class="g">✔ ok</b>').replace("[!!]", '<b class="a">▲ !!</b>')
        out.append(f'<div class="ln {cls}" data-at="{at:.2f}" data-anim="fade">{ln or "&nbsp;"}</div>')
    return "\n".join(out)


def terminal(cmd, body, cmd_at, title="PowerShell  ·  C:\\INNODATA"):
    return f'''<div class="term" data-at="0.15">
  <div class="bar"><i></i><i></i><i></i><span>{title}</span></div>
  <div class="body"><div class="cmd"><span class="p">❯</span> <span data-type="{cmd_at}" data-full="{esc(cmd)}"></span><span class="cur"></span></div>
  {body}</div></div>'''


def scene(name, inner, chapter, kind=""):
    return (f'<section class="scene {kind}" data-name="{name}" data-dur="{scene_len[name]}" '
            f'data-chapter="{esc(chapter)}">{inner}</section>')


S = []
shots = REPO / "submission" / "shots"

# ---------------------------------------------------------------- 1 title: the pixel harbour, then the name
S.append(scene("title", f'''
<div class="full" data-kb="1" data-out="{cue('title', 'and', 1, -0.3)}"><img src="{(shots / 'home.png').as_uri()}"></div>
<div class="hero" >
  <div class="kick" data-at="{cue('title', 'and', 1)}">INNODATA AI HACKATHON 2026 · TRACK 1</div>
  <h1 class="mega grad" data-at="{cue('title', 'Tugboat')}">Tugboat</h1>
  <p class="lead" data-at="{cue('title', 'factory')}">Real feature requests in. <b>Proven coding tasks</b> out.</p>
  <div class="chips" data-at="{cue('title', 'AI')}"><span>🛡 Team Avengers Assemble</span><span>Leader: Mukul</span><span>pallets/click 8.5.1</span><span>Harbor 0.25</span></div>
</div>''', "Introduction", "dark-start"))

# ---------------------------------------------------------------- 2 problem
S.append(scene("problem", f'''
<h2 class="t" data-at="0.1">Why build coding tasks <span class="hl">differently?</span></h2>
<div class="two">
  <div class="card red" data-at="{cue('problem', 'Most')}"><div class="ct"><span class="ico">✕</span> Typical benchmarks</div>
    <ul><li data-at="{cue('problem', 'recycle')}">Recycle old, merged bug fixes</li>
        <li data-at="{cue('problem', 'seen')}">The model may have <b>already seen the answer</b></li></ul></div>
  <div class="card teal" data-at="{cue('problem', 'Tugboat')}"><div class="ct"><span class="ico">✓</span> Tugboat</div>
    <ul><li data-at="{cue('problem', 'fresh')}">Fresh tasks, made on demand</li>
        <li data-at="{cue('problem', 'features')}">From <b>features that don't exist yet</b></li></ul></div>
</div>''', "The problem"))

# ---------------------------------------------------------------- 3 flow
flow = [("📥", "Open issues", "75 read", cue("flow", "reads")), ("🧭", "Triage", "61 kept", cue("flow", "sixty")),
        ("📝", "Spec", "numbered rules", cue("flow", "spec")), ("🛠", "Solution", "written blind", cue("flow", "solution")),
        ("🧪", "Hidden tests", "written blind", cue("flow", "hidden")), ("🚢", "Ship", "only if proven", cue("flow", "ships"))]
fb = "".join(f'<div class="fbox{" end" if i == 5 else ""}" data-at="{at}"><div class="em">{e}</div><b>{a}</b><span>{b}</span></div>'
             + (f'<div class="arrow" data-at="{at + 0.3}">➜</div>' if i < 5 else "") for i, (e, a, b, at) in enumerate(flow))
gates = ["lint", "nop = 0", "oracle = 1", "test lists", "mutants", "sabotage", "blind solve", "newness"]
g0 = cue("flow", "eight")
gb = "".join(f'<div class="gate" data-at="{g0 + i * 0.16:.2f}"><b>G{i}</b><span>{d}</span></div>' for i, d in enumerate(gates))
S.append(scene("flow", f'''
<h2 class="t" data-at="0.1">How it works</h2>
<div class="flow">{fb}</div>
<div class="gwrap" data-at="{g0 - 0.2}"><div class="glabel">8 checks in Docker, network off</div><div class="gates">{gb}</div></div>''',
               "The pipeline"))

# ---------------------------------------------------------------- 4 human
stops = [("Seeds", "Which issues?", "issues"), ("Spec", "Is it clear?", "spec"), ("Patch", "Is the code right?", "code"),
         ("Dock", "Should it ship?", "ship")]
sb = "".join(f'<div class="stop" data-at="{cue("human", w)}"><div class="num">{i + 1}</div><b>{a}</b><span>{b}</span>'
             f'<div class="acts">approve · edit · redo · reject</div></div>' for i, (a, b, w) in enumerate(stops))
S.append(scene("human", f'''
<h2 class="t" data-at="0.1">Not a black box: <span class="hl">you decide</span></h2>
<div class="stops">{sb}</div>''', "Human in control"))

# ---------------------------------------------------------------- 5-6 live terminals
doc = cap("doctor.txt").splitlines()
S.append(scene("doctor", terminal("uv run python -m tugboat doctor",
                                  term_lines(doc, cue("doctor", "checks"), scene_len["doctor"] - 1.2), 0.5),
               "Live · tugboat doctor"))
st = cap("status.txt").splitlines()
S.append(scene("status", terminal("uv run python -m tugboat status --run groq-run-3",
                                  term_lines(st, cue("status", "explains"), scene_len["status"] - 1.0), 0.3),
               "Live · tugboat status"))

# ---------------------------------------------------------------- 7 review
S.append(scene("review", f'''
<h2 class="t" data-at="0.1">A real review stop · <span class="hl">issue #742</span></h2>
<div class="two">
  <div class="card red" data-at="{cue('review', 'model')}"><div class="ct">The model wrote</div>
   <p class="rule bad">R1. Raise an error when a short option is followed by its value, <u>unless require_space is True</u>.</p>
   <div class="stamp" data-at="{cue('review', 'backwards')}" data-anim="stamp">BACKWARDS</div></div>
  <div class="card teal" data-at="{cue('review', 'rewrote')}"><div class="ct">The reviewer's fix: 9 testable rules</div>
   <p class="rule good">With <code>require_space=True</code>, <code>-hlocalhost</code> exits 2 with a clear error</p>
   <p class="rule good"><code>-h localhost</code> still works</p>
   <p class="rule good"><code>--host=localhost</code> is not affected</p></div>
</div>
<div class="mini" data-at="{cue('review', 'log')}"><span class="p">❯</span> tugboat review seed-742.spec --edit-file seed-742.spec.json &nbsp; <b class="g">✔ Recorded, with the reason</b></div>''',
               "Live · review decision"))

# ---------------------------------------------------------------- 8 package
items = [("instruction.md", "the only file the agent sees", "instruction"), ("solution/", "the reference patch", "solution"),
         ("tests/", "fail_to_pass.json · pass_to_pass.json", "tests"), ("environment/Dockerfile", "click at the base commit", "Dockerfile"),
         ("task.toml", "repo, commit, licence, source request", "metadata")]
ib = "".join(f'<div class="file" data-at="{cue("package", w)}"><b>{a}</b><span>{b}</span></div>' for a, b, w in items)
S.append(scene("package", f'''
<h2 class="t" data-at="0.1">Every task: a complete <span class="hl">Harbor package</span></h2>
<div class="two w2"><div class="files"><div class="folder" data-at="0.3">📁 tasks/click-cf19179/no-color-env/</div>{ib}</div>
<div class="code" data-at="{cue('package', 'pinned')}"><div class="ct2">task.toml</div><pre>[metadata]
<b>base_commit</b> = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
repo = "https://github.com/pallets/click"
repo_tag = "8.5.1"
license = "BSD-3-Clause"
upstream_request = ".../click/issues/3022"</pre></div></div>''', "The task package"))

# ---------------------------------------------------------------- 9 harbor
tasks5 = ["exception-notes", "help-sections", "negative-numbers", "no-color-env", "option-separator"]
t5 = cue("harbor", "five")
grid = "".join(f'<tr data-at="{t5 + i * 0.22:.2f}"><td>{t}</td><td class="z">0.0</td><td class="o">1.0 ✔</td></tr>'
               for i, t in enumerate(tasks5))
S.append(scene("harbor", f'''
<h2 class="t" data-at="0.1">The official check, <span class="hl">exactly as the guide says</span></h2>
<div class="two w">
 <div class="term" data-at="0.2"><div class="bar"><i></i><i></i><i></i><span>Harbor 0.25.0</span></div><div class="body">
  <div class="cmd"><span class="p">❯</span> <span data-type="{cue('harbor', 'nop', 1, -0.6)}" data-full="harbor run -p no-color-env -a nop -k 1 -y"></span></div>
  <div class="res-line" data-at="{cue('harbor', 'zero')}">reward <b class="big0">0.0</b> <span class="dim">· empty agent fails</span></div>
  <div class="cmd" style="margin-top:34px"><span class="p">❯</span> <span data-type="{cue('harbor', 'oracle', 1, -0.6)}" data-full="harbor run -p no-color-env -a oracle -k 1 -y"></span></div>
  <div class="res-line" data-at="{cue('harbor', 'one')}">reward <b class="big1">1.0</b> <span class="dim">· reference solves it</span></div>
 </div></div>
 <div class="card plain" data-at="{t5 - 0.2}"><div class="ct">All five tasks</div>
  <table class="res"><tr><th>task</th><th>nop</th><th>oracle</th></tr>{grid}</table>
  <div class="score" data-at="{cue('harbor', 'ten')}" data-anim="stamp">10 / 10</div></div>
</div>''', "Official Harbor checks"))

# ---------------------------------------------------------------- 10 gates
S.append(scene("gates", f'''
<h2 class="t" data-at="0.1">Proof the tests <span class="hl">really mean something</span></h2>
<div class="stats">
 <div class="stat" data-at="{cue('gates', 'Ninety')}"><div class="n"><span class="cnt" data-count="91" data-at2="{cue('gates', 'Ninety')}">0</span><small>/93</small></div><span>wrong solutions caught<br><em>mutation testing</em></span></div>
 <div class="stat" data-at="{cue('gates', 'Eighty')}"><div class="n"><span class="cnt" data-count="88" data-at2="{cue('gates', 'Eighty')}">0</span><small>/88</small></div><span>broken old features caught<br><em>sabotage testing</em></span></div>
 <div class="stat hi" data-at="{cue('gates', 'two', 1)}"><div class="n"><span class="cnt" data-count="2459" data-at2="{cue('gates', 'two', 1)}">0</span></div><span>of click's own tests guard<br><em>every single task</em></span></div>
</div>''', "Mutation testing"))

# ---------------------------------------------------------------- 11 web app
S.append(scene("webapp", f'''
<h2 class="t" data-at="0.1">A web app <span class="hl">anyone can follow</span></h2>
<div class="shots">
 <div class="browser" data-at="0.4"><div class="bbar"><i></i><i></i><i></i><span>localhost / tasks / no-color-env</span></div><img src="{(shots / 'task.png').as_uri()}"></div>
 <div class="browser b2" data-at="{cue('webapp', 'every', 1)}"><div class="bbar"><i></i><i></i><i></i><span>localhost</span></div><img src="{(shots / 'home.png').as_uri()}"></div>
</div>''', "The web app"))

# ---------------------------------------------------------------- 12 models + honesty
S.append(scene("models", f'''
<h2 class="t" data-at="0.1">Runs on <span class="hl">any model</span></h2>
<div class="three">
 <div class="card plain m" data-at="{cue('models', 'Claude')}"><div class="mi">✦</div><div class="ct">Claude</div><p>Opus 5.5 writes,<br>Sonnet 5.5 solves blind</p></div>
 <div class="card plain m" data-at="{cue('models', 'Groq')}"><div class="mi">⚡</div><div class="ct">Groq free plan</div><p>gpt-oss-120b and 20b,<br>with a daily budget guard</p></div>
 <div class="card plain m" data-at="{cue('models', 'GPU')}"><div class="mi">🖥</div><div class="ct">Your own GPU</div><p>qwen2.5-coder 7B<br>via Ollama, RTX 4050</p></div>
</div>
<div class="card honest" data-at="{cue('models', 'honest')}"><div class="ct">🤝 To be honest</div>
 <p>These five tasks were hand-built with Claude Code to prove every check; each task.toml says so.
 The pipeline runs end to end, and is ready to make them on its own.</p></div>''', "Models, honestly"))

# ---------------------------------------------------------------- 13 close
S.append(scene("close", f'''
<div class="full" data-kb="1"><img src="{(shots / 'home.png').as_uri()}"></div>
<div class="fullshade"></div>
<div class="hero light">
  <h1 class="mega" data-at="0.2">Tugboat</h1>
  <p class="lead" data-at="{cue('close', 'Fresh')}">Fresh, verified coding tasks, with a <b>human in control</b>.</p>
  <div class="chips" data-at="{cue('close', 'human')}"><span>github.com/Mukul07777/Innodata</span><span>Team Avengers Assemble</span></div>
  <p class="thanks" data-at="{cue('close', 'Thank')}" data-anim="stamp">Thank you!</p>
</div>''', "Thank you", "dark"))

CSS = '''
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:1920px;height:1080px;overflow:hidden;background:#F5F7FB;font-family:"Segoe UI Variable Display","Segoe UI",system-ui,sans-serif;color:#0F1B2D}
.bg{position:absolute;inset:0;overflow:hidden}
.blob{position:absolute;border-radius:50%;filter:blur(90px);opacity:.55}
.b1{width:900px;height:900px;background:#99F6E4;left:-200px;top:-300px}
.b2{width:800px;height:800px;background:#DDD6FE;right:-200px;top:200px}
.b3{width:700px;height:700px;background:#FED7AA;left:600px;bottom:-450px}
.dots{position:absolute;inset:0;background-image:radial-gradient(rgba(15,27,45,.07) 1.6px,transparent 1.6px);background-size:36px 36px}
.scene{position:absolute;inset:0;padding:130px 140px 150px;display:none}
.brand{position:absolute;left:60px;top:40px;font-weight:800;font-size:28px;z-index:5;display:flex;align-items:center;gap:12px}
.brand i{width:30px;height:30px;border-radius:9px;background:linear-gradient(135deg,#0E9F9A,#6D5BD0)}
.chap{position:absolute;right:60px;top:42px;font-size:20px;letter-spacing:3px;font-weight:700;text-transform:uppercase;z-index:5;
  background:#fff;border-radius:30px;padding:10px 22px;box-shadow:0 6px 20px rgba(15,27,45,.08);color:#0E7C86}
.prog{position:absolute;left:0;bottom:0;height:7px;background:linear-gradient(90deg,#0E9F9A,#6D5BD0,#F97316);z-index:9}
.wipe{position:absolute;top:0;bottom:0;width:2400px;z-index:20;background:linear-gradient(90deg,#0E9F9A,#6D5BD0);transform:skewX(-12deg)}
.capbar{position:absolute;left:50%;bottom:44px;transform:translateX(-50%);z-index:8;background:rgba(15,20,36,.86);color:#E2E8F0;
  border-radius:18px;padding:14px 30px;font-size:34px;font-weight:600;white-space:nowrap;box-shadow:0 12px 40px rgba(0,0,0,.25)}
.capbar .w{opacity:.45}.capbar .w.on{opacity:1;color:#fff}.capbar .w.now{color:#5EEAD4}
h2.t{font-size:68px;font-weight:800;letter-spacing:-1.5px;margin-bottom:56px}
.hl{background:linear-gradient(90deg,#0E9F9A,#6D5BD0);-webkit-background-clip:text;color:transparent}
.grad{background:linear-gradient(90deg,#0F1B2D 20%,#0E9F9A 60%,#6D5BD0);-webkit-background-clip:text;color:transparent;padding-bottom:.18em;margin-bottom:-.18em!important}
.full{position:absolute;inset:0;overflow:hidden}.full img{width:100%;height:100%;object-fit:cover}.dark .full img{filter:blur(14px)}
.fullfade{position:absolute;inset:0;background:rgba(245,247,251,.94)}
.fullshade{position:absolute;inset:0;background:linear-gradient(90deg,rgba(14,10,40,.97) 0%,rgba(14,10,40,.9) 50%,rgba(14,10,40,.35) 100%)}
.hero{position:absolute;left:180px;top:230px;right:180px}
.kick{font-size:26px;letter-spacing:5px;color:#0E7C86;font-weight:700}
.mega{font-size:230px;font-weight:900;letter-spacing:-8px;line-height:1.05;margin:14px 0}
.lead{font-size:50px;color:#334155}.lead b{color:#0E7C86}
.hero.light .mega{color:#fff}.hero.light .lead{color:#E2E8F0}.hero.light .lead b{color:#5EEAD4}
.chips{margin-top:46px;display:flex;gap:18px;flex-wrap:wrap}
.chips span{background:#fff;border:2px solid #E2E8F0;border-radius:40px;padding:14px 28px;font-size:28px;font-weight:600;box-shadow:0 8px 24px rgba(15,27,45,.08)}
.thanks{font-size:72px;font-weight:900;color:#FCD34D;margin-top:50px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:50px}.two.w{grid-template-columns:1.1fr 1fr}.two.w2{grid-template-columns:1fr 1.05fr}
.three{display:grid;grid-template-columns:repeat(3,1fr);gap:40px;margin-bottom:40px}
.card{background:rgba(255,255,255,.92);border-radius:28px;padding:44px 48px;box-shadow:0 24px 60px rgba(15,27,45,.10);border:2px solid #EEF2F7;position:relative}
.card .ct{font-size:38px;font-weight:800;margin-bottom:26px;display:flex;align-items:center;gap:16px}
.ico{width:52px;height:52px;border-radius:14px;display:inline-flex;align-items:center;justify-content:center;font-size:30px;color:#fff}
.red .ico{background:#EF4444}.teal .ico{background:#0E9F9A}
.card p{font-size:30px;line-height:1.5;color:#334155}
.card ul{list-style:none}.card li{font-size:36px;line-height:1.4;margin:22px 0;color:#1E293B}
.red{border-top:8px solid #EF4444}.teal{border-top:8px solid #0E9F9A}
.honest{border-top:8px solid #F59E0B;background:#FFFBEB}
.m{text-align:center}.mi{font-size:64px;margin-bottom:10px;color:#6D5BD0}.m .ct{justify-content:center}
.flow{display:flex;align-items:stretch;gap:12px}
.fbox{background:#fff;border-radius:24px;padding:28px 10px;flex:1;text-align:center;box-shadow:0 16px 40px rgba(15,27,45,.10);border:2px solid #EEF2F7}
.fbox .em{font-size:54px}.fbox b{display:block;font-size:29px;margin-top:6px}.fbox span{font-size:21px;color:#64748B}
.fbox.end{background:linear-gradient(135deg,#0E9F9A,#6D5BD0);color:#fff;border:none}.fbox.end span{color:#E0F2F1}
.arrow{font-size:38px;color:#6D5BD0;align-self:center}
.gwrap{margin-top:56px}.glabel{font-size:26px;font-weight:700;color:#64748B;margin-bottom:16px;letter-spacing:1px}
.gates{display:grid;grid-template-columns:repeat(8,1fr);gap:14px}
.gate{background:#0F1424;border-radius:18px;padding:20px 10px;text-align:center}
.gate b{display:block;font-size:34px;color:#5EEAD4}.gate span{font-size:20px;color:#CBD5E1}
.stops{display:grid;grid-template-columns:repeat(4,1fr);gap:34px;margin-top:20px}
.stop{background:#fff;border-radius:28px;padding:44px 34px;box-shadow:0 20px 50px rgba(15,27,45,.10);border:2px solid #EEF2F7}
.stop .num{width:76px;height:76px;border-radius:22px;background:linear-gradient(135deg,#0E9F9A,#6D5BD0);color:#fff;font-size:40px;font-weight:900;display:flex;align-items:center;justify-content:center;margin-bottom:26px}
.stop b{display:block;font-size:42px;margin-bottom:10px}.stop span{font-size:30px;color:#475569}
.stop .acts{margin-top:26px;font-size:21px;color:#0E7C86;font-weight:700;background:#F0FDFA;border-radius:12px;padding:10px 14px}
.term{background:#0F1424;border-radius:24px;box-shadow:0 30px 80px rgba(15,20,36,.35);overflow:hidden;border:1px solid #1E293B}
.term .bar{height:54px;background:#1A2036;display:flex;align-items:center;padding:0 22px;gap:10px}
.term .bar i,.bbar i{width:15px;height:15px;border-radius:50%;background:#F87171}.term .bar i:nth-child(2),.bbar i:nth-child(2){background:#FBBF24}.term .bar i:nth-child(3),.bbar i:nth-child(3){background:#34D399}
.term .bar span{margin-left:16px;font-size:19px;color:#94A3B8}
.term .body{padding:28px 36px;font-family:"Cascadia Code","Cascadia Mono",Consolas,monospace;font-size:24px;line-height:1.55;color:#E2E8F0}
.ln{white-space:pre;min-height:1.55em}.ln.warn{color:#FBBF24}.ln.dim,.dim{color:#94A3B8}
.cmd{font-weight:600;margin-bottom:16px;color:#fff}.p{color:#5EEAD4;font-weight:800}
.cur{display:inline-block;width:12px;height:28px;background:#5EEAD4;vertical-align:middle;margin-left:4px}
.g{color:#34D399}.a{color:#FBBF24}
.res-line{font-size:30px}.big0{font-size:54px;color:#F87171}.big1{font-size:54px;color:#34D399}
.rule{font-size:29px!important;line-height:1.5;margin:14px 0;padding:16px 22px;border-radius:14px}
.rule.bad{background:#FEF2F2}.rule.bad u{text-decoration-color:#EF4444;text-decoration-thickness:4px}.rule.good{background:#F0FDFA}
.stamp{position:absolute;right:40px;bottom:36px;font-size:46px;font-weight:900;color:#EF4444;border:6px solid #EF4444;border-radius:14px;padding:4px 20px;transform:rotate(-8deg);letter-spacing:3px}
code{font-family:"Cascadia Code",Consolas,monospace;font-size:25px;background:rgba(15,27,45,.07);padding:2px 8px;border-radius:7px}
.mini{margin-top:40px;font-family:"Cascadia Code",Consolas,monospace;font-size:25px;background:#0F1424;color:#E2E8F0;border-radius:18px;padding:22px 32px;display:inline-block}
.files{display:flex;flex-direction:column;gap:14px}
.folder{font-size:30px;font-weight:800;margin-bottom:6px}
.file{background:#fff;border-radius:18px;padding:18px 26px;border-left:8px solid #0E9F9A;box-shadow:0 10px 30px rgba(15,27,45,.08)}
.file b{font-family:"Cascadia Code",Consolas,monospace;font-size:28px}.file span{display:block;font-size:23px;color:#64748B;margin-top:4px}
.code{background:#0F1424;border-radius:24px;padding:36px 40px;box-shadow:0 30px 80px rgba(15,20,36,.3);align-self:center}
.code .ct2{font-size:24px;font-weight:700;margin-bottom:16px;color:#94A3B8}
.code pre{font-family:"Cascadia Code",Consolas,monospace;font-size:25px;line-height:1.75;white-space:pre-wrap;color:#E2E8F0}
.code b{color:#0F1424;background:#5EEAD4;padding:0 8px;border-radius:6px}
.res{width:100%;border-collapse:collapse;font-size:29px}.res th{text-align:left;color:#94A3B8;font-weight:600;padding:8px 0;font-size:23px}
.res td{padding:12px 0;border-top:2px solid #F1F5F9}.res .z{color:#64748B;font-weight:700}.res .o{color:#059669;font-weight:800}
.score{display:inline-block;margin-top:26px;font-size:64px;font-weight:900;color:#fff;background:linear-gradient(135deg,#0E9F9A,#059669);border-radius:20px;padding:6px 26px;transform:rotate(4deg)}
.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:44px;margin-top:30px}
.stat{background:#fff;border-radius:32px;padding:60px 46px;box-shadow:0 24px 60px rgba(15,27,45,.10);border:2px solid #EEF2F7}
.stat.hi{background:linear-gradient(135deg,#0E9F9A,#6D5BD0);color:#fff;border:none}
.stat .n{font-size:136px;font-weight:900;letter-spacing:-4px;line-height:1;color:#0E7C86}.stat.hi .n{color:#fff}
.stat .n small{font-size:60px;color:#94A3B8}.stat.hi .n small{color:#E0F2F1}.stat>span{display:block;margin-top:24px;font-size:32px;line-height:1.35}
.stat em{font-style:normal;color:#64748B;font-size:26px}.stat.hi em{color:#E0F2F1}
.shots{position:relative;height:720px}
.browser{position:absolute;left:0;top:0;width:1000px;border-radius:20px;overflow:hidden;box-shadow:0 34px 90px rgba(15,27,45,.22);background:#fff}
.browser.b2{left:640px;top:90px}
.bbar{height:46px;background:#EEF2F7;display:flex;align-items:center;gap:9px;padding:0 18px}
.bbar span{margin-left:14px;font-size:17px;color:#64748B;background:#fff;border-radius:8px;padding:4px 14px}
.browser img{display:block;width:100%}
body.dk .brand{color:#fff}
'''

JS = '''
const S=[...document.querySelectorAll('.scene')];let starts=[],acc=0;S.forEach(s=>{starts.push(acc);acc+=+s.dataset.dur});
const TOTAL=acc;const cl=x=>Math.min(1,Math.max(0,x));
const out3=x=>1-Math.pow(1-cl(x),3);
const back=x=>{x=cl(x);const c=1.6;return 1+(c+1)*Math.pow(x-1,3)+c*Math.pow(x-1,2)};
const W=window.WORDS;
function caption(name,lt){
 const ws=W[name]||[];if(!ws.length)return '';
 // phrases: break on a pause or every 7 words
 let ph=[],cur=[];ws.forEach((w,i)=>{if(cur.length&&(cur.length>=7||w[0]-(ws[i-1][0]+ws[i-1][1])>0.28)){ph.push(cur);cur=[]}cur.push(w)});if(cur.length)ph.push(cur);
 const t=lt-LEAD;let p=ph[0];for(const q of ph){if(t>=q[0][0]-0.15)p=q}
 const last=p[p.length-1];if(t>last[0]+last[1]+0.9)return '';
 return p.map(w=>`<span class="w ${t>=w[0]?'on':''} ${t>=w[0]&&t<w[0]+w[1]+0.05?'now':''}">${w[2]}</span>`).join(' ');
}
function render(t){
 let ci=0;S.forEach((s,i)=>{if(t>=starts[i])ci=i});
 S.forEach((s,i)=>{
  const lt=t-starts[i],d=+s.dataset.dur,vis=i===ci;s.style.display=vis?'block':'none';if(!vis)return;
  s.style.opacity=1-cl((lt-(d-0.3))/0.3);
  s.querySelectorAll('[data-at]').forEach(e=>{const x=(lt-+e.dataset.at)/0.5;
    if(e.dataset.anim==='fade'){const k=out3(x*2);e.style.opacity=k;e.style.transform=`translateX(${(1-k)*-12}px)`;return}
    if(e.dataset.anim==='stamp'){const k=back(x);e.style.opacity=cl(x*3);e.style.transform=`scale(${2.2-1.2*k}) rotate(${e.classList.contains('score')?4:-8}deg)`;return}
    const k=back(x);e.style.opacity=cl(x*1.6);e.style.transform=`translateY(${(1-k)*40}px) scale(${0.94+0.06*k})`});
  s.querySelectorAll('[data-type]').forEach(e=>{const n=Math.max(0,Math.floor((lt-+e.dataset.type)*40));e.textContent=e.dataset.full.slice(0,n)});
  s.querySelectorAll('.cur').forEach(e=>{e.style.opacity=(Math.floor(lt*2.2)%2)?0:1});
  s.querySelectorAll('[data-count]').forEach(e=>{const k=out3((lt-+e.dataset.at2)/1.3);e.textContent=Math.round(k*+e.dataset.count).toLocaleString('en-US')});
  s.querySelectorAll('[data-kb]').forEach(e=>{e.style.transform=`scale(${1.02+lt*0.012}) translateX(${-lt*6}px)`});
  s.querySelectorAll('[data-out]').forEach(e=>{e.style.opacity=1-out3((lt-+e.dataset.out)/0.7)});
  document.getElementById('chap').textContent=s.dataset.chapter;
  document.body.classList.toggle('dk',s.classList.contains('dark')||(s.classList.contains('dark-start')&&lt<+s.querySelector('[data-out]').dataset.out));
  document.getElementById('cap').innerHTML=caption(s.dataset.name,lt);
  document.getElementById('cap').style.opacity=document.getElementById('cap').innerHTML?1:0;
 });
 // wipe across each scene change
 let wx=-3000;starts.slice(1).forEach(st=>{const k=(t-(st-0.28))/0.56;if(k>0&&k<1)wx=-2600+k*5000});
 document.getElementById('wipe').style.left=wx+'px';
 const b=document.querySelectorAll('.blob');b.forEach((e,j)=>{e.style.transform=`translate(${Math.sin(t*0.25+j*2)*120}px,${Math.cos(t*0.2+j)*90}px)`});
 document.getElementById('prog').style.width=(100*t/TOTAL)+'%';
}
window.render=render;window.TOTAL=TOTAL;
'''

page = f'''<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<div class="bg"><div class="blob b1"></div><div class="blob b2"></div><div class="blob b3"></div><div class="dots"></div></div>
<div class="brand"><i></i>Tugboat</div><div class="chap" id="chap"></div>
{"".join(S)}
<div class="capbar" id="cap"></div><div class="wipe" id="wipe"></div><div class="prog" id="prog"></div>
<script>window.WORDS={json.dumps(WORDS)};const LEAD={LEAD};{JS}</script></body></html>'''
(HERE / "player.html").write_text(page, encoding="utf-8")
print(f"{len(order)} scenes, {TOTAL:.1f} s")

# ---------------------------------------------------------------- audio: voice, music ducked under it
parts = []
for n in order:
    wav = HERE / "audio" / f"{n}.wav"
    subprocess.run([FF, "-y", "-loglevel", "error", "-i", str(HERE / "audio" / f"{n}.mp3"), "-af",
                    f"adelay={int(LEAD * 1000)}:all=1,apad=whole_dur={scene_len[n]}", "-ar", "48000", "-ac", "2",
                    str(wav)], check=True)
    parts.append(wav)
(HERE / "audio" / "list.txt").write_text("".join(f"file '{p.as_posix()}'\n" for p in parts))
voice = HERE / "audio" / "voice.wav"
subprocess.run([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(HERE / "audio" / "list.txt"),
                "-c:a", "pcm_s16le", str(voice)], check=True)
music = HERE / "audio" / "music.wav"
track = HERE / "audio" / "track.wav"
if music.exists():
    subprocess.run([FF, "-y", "-loglevel", "error", "-i", str(voice), "-i", str(music), "-filter_complex",
                    "[1:a]volume=0.22[m];[m][0:a]sidechaincompress=threshold=0.02:ratio=6:attack=20:release=400[d];"
                    "[0:a]volume=1.0[v];[v][d]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95",
                    "-ar", "48000", str(track)], check=True)
else:
    track = voice

# ---------------------------------------------------------------- frames
from playwright.sync_api import sync_playwright

preview = "--preview" in sys.argv
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EDGE, headless=True)
    pg = b.new_page(viewport={"width": 1920, "height": 1080})
    pg.goto((HERE / "player.html").as_uri())
    pg.wait_for_timeout(1000)
    if preview:  # one still late in every scene
        t = 0
        for n in order:
            pg.evaluate(f"render({t + scene_len[n] * 0.8})")
            pg.screenshot(path=str(HERE / f"prev-{n}.png"))
            t += scene_len[n]
        sys.exit(0)
    out = REPO / "submission" / "Tugboat-demo.mp4"
    enc = subprocess.Popen([FF, "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg",
                            "-i", "-", "-i", str(track), "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                            "-vf", "scale=in_range=full:out_range=tv,format=yuv420p", "-color_range", "tv",
                            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)],
                           stdin=subprocess.PIPE)
    frames = int(TOTAL * FPS)
    t0 = time.time()
    for i in range(frames):
        pg.evaluate(f"render({i / FPS})")
        enc.stdin.write(pg.screenshot(type="jpeg", quality=93))
        if i % 900 == 0:
            print(f"frame {i}/{frames}  {time.time() - t0:.0f}s", flush=True)
    enc.stdin.close()
    enc.wait()
    b.close()
print("wrote", out)
