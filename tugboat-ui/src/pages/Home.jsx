import { useRef } from "react";
import { Link } from "react-router-dom";
import { useRun } from "../run.jsx";
import { counts, difficulty, money, plural, STATUS, taskPath, total } from "../lib.js";
import { Bar, useTitle } from "../ui.jsx";
import PixelScene from "../PixelScene.jsx";

/* A small terminal picture of each first task, so a visitor sees the feature before reading about it.
   [card colour, window style, lines]; each line is [kind, text]: p command, o output, g coloured output,
   d note, c code. */
const SHOTS = {
  "no-color-env": ["dusk", "dark", [["p", "NO_COLOR=1 greet"], ["o", "Hello, Ada"], ["p", "FORCE_COLOR=1 greet | cat"], ["g", "Hello, Ada"]]],
  "exception-notes": ["lilac", "light", [["p", "sync --server eu-1"], ["o", "Error: Could not reach eu-1."], ["d", "Tried 3 times in 30 seconds."], ["d", "Check the network, then sync again."]]],
  "negative-numbers": ["sand", "dark", [["p", "calc add 5 -3"], ["o", "2"], ["p", "calc scale -0.5"], ["o", "-0.5"]]],
  "option-separator": ["sky", "light", [["c", '@click.option("--tags", separator=",")'], ["p", "post --tags news,ai,click"], ["o", "('news', 'ai', 'click')"]]],
  "help-sections": ["rose", "dark", [["p", "deploy --help"], ["o", "Connection:"], ["o", "  --host TEXT"], ["o", "  --port INTEGER"], ["o", "Output:"], ["o", "  --json"]]]
};

const STEPS = [
  ["Find a real request", "Tugboat starts from feature requests that click users opened on GitHub, and keeps only features click does not have yet."],
  ["Build it twice, blind", "One agent writes the solution and another writes the tests, both from the same instruction. Neither sees the other's work."],
  ["Pass eight checks", "Automatic checks prove the tests fail without the feature, pass with it, catch almost-right code and protect old behaviour."],
  ["Dock and measure", "Ready tasks are saved in Harbor's format with their proof. Then real AI agents try them, to measure how hard they are."]
];

function Work({ t }) {
  const [tint, tone, lines] = SHOTS[t.id] || ["lilac", "light", [["o", t.id]]];
  const files = (t.files || []).map(f => f[0].split("/").pop()).join(" · ");
  const status = (STATUS[t.st] || STATUS.building)[0];
  return (
    <Link className="work" to={taskPath(t)}>
      <div className={"shot " + tint} aria-hidden="true">
        <div className={"win " + tone}>
          <span className="bar3">
            <i />
            <i />
            <i />
          </span>
          <pre>
            {lines.map(([k, x], i) => (
              <span key={i} className={"k-" + k}>
                {k === "p" && <b>$ </b>}
                {x}
              </span>
            ))}
          </pre>
        </div>
      </div>
      <div className="wbody">
        <p className="wmeta">
          <span>{t.part}</span>
          <span>{t.issue ? "#" + t.issue : "Idea"}</span>
        </p>
        <h3>{t.title}</h3>
        <p className="desc">{t.sum}</p>
        {files && <p className="wfiles">{files}</p>}
        <p className="wend">
          <span>
            See the proof <span aria-hidden="true">→</span>
          </span>
          <span className="mono">{status + (t.tr ? " · " + difficulty(t) : "")}</span>
        </p>
      </div>
    </Link>
  );
}

export default function Home() {
  useTitle("Tugboat: proven coding tasks for AI");
  const { data: D, mode } = useRun();
  const copy = useRef(null);
  const c = counts(D);
  const heroes = D.tasks.filter(t => t.hero);
  const picks = (heroes.length ? heroes : D.tasks.filter(t => t.st === "ready")).slice(0, 5);
  const spend = total(D, 6);
  const agent = D.stages.filter(s => s[0] === "Agent tests").reduce((x, s) => x + Number(s[6]), 0);
  const per = c.ready ? (spend - agent) / c.ready : 0;

  return (
    <>
      <section className="hero">
        <PixelScene
          kind="hero"
          safeRef={copy}
          label="Pixel-art harbor at sunset. A tugboat pushes a container marked TASK past eight channel buoys, one for each check, and each buoy's light turns green as the task passes it."
        />
        <div className="wrap hero-in">
          <div className="hero-copy" ref={copy}>
            <h1>From real feature requests to proven coding tasks.</h1>
            <p className="eyebrow">Coding task factory for AI agents / Innodata AI Hackathon 2026</p>
            <div className="cta">
              <Link className="btn light" to="/dashboard">
                Open the dashboard <span className="ar" aria-hidden="true">→</span>
              </Link>
              <Link className="txt" to="/how-it-works">
                How it works
              </Link>
            </div>
          </div>
        </div>
        <div data-top-end aria-hidden="true" />
      </section>

      <section className="wrap sect">
        <div className="intro">
          <div>
            <p className="kicker">What it is</p>
            <h2>Fresh coding tasks for AI, each proven end to end.</h2>
          </div>
          <div>
            <p className="lede">
              Tugboat reads open feature requests for the click library, writes a clear task, builds a solution and its
              tests separately, then runs eight automatic checks. Only tasks that pass all eight are kept, ready for any
              AI coding agent.
            </p>
            <p className="lede">
              In the picture above, the tug pushes a task past eight buoys, one for each check. Each light turns green as
              the task passes it.
            </p>
          </div>
        </div>
        <div className="stats">
          <div>
            <b>{c.ready}</b>
            <span>{c.ready === 1 ? "Task ready" : "Tasks ready"}</span>
          </div>
          <div>
            <b>8</b>
            <span>Checks per task</span>
          </div>
          <div>
            <b>0</b>
            <span>Fixed by hand</span>
          </div>
          <div>
            <b>{c.ready ? money(per) : "–"}</b>
            <span>Per ready task</span>
          </div>
        </div>
      </section>

      <section className="wrap sect">
        <p className="kicker">First tasks</p>
        <h2>Real requests, each built end to end.</h2>
        <p className="lede">
          Each first task changes a different part of click, and each comes from a feature request people opened on
          GitHub. Open one to see its proof.
        </p>
        <div className="works">
          {picks.map(t => (
            <Work key={t.id} t={t} />
          ))}
          <Link className="work all" to="/tasks">
            <span className="kicker">All tasks</span>
            <span className="big">{plural(D.tasks.length, "task")} so far</span>
            <span className="small">
              {c.ready} ready, {c.checking + c.building} in progress and {c.rejected} rejected, each with its reason.
            </span>
            <span className="wend">
              <span>
                Open the task list <span aria-hidden="true">→</span>
              </span>
            </span>
          </Link>
        </div>
        <p className="note">
          Difficulty comes from agent tests.{" "}
          {mode === "live" ? "These are live values from Tugboat's run log." : "The values shown here are sample data."}
        </p>
      </section>

      <section className="wrap sect">
        <div className="split">
          <div>
            <p className="kicker">The problem</p>
            <h2>AI coding scores drop on fresh feature work.</h2>
            <p className="lede">
              The best-known coding benchmarks are old, public and partly broken, so scores on them overstate what agents
              can do.
            </p>
            <ul className="facts">
              <li>
                OpenAI stopped reporting SWE-bench Verified in February 2026. In the problems it audited, at least 59.4%
                had tests that reject correct fixes.{" "}
                <a href="https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/">OpenAI</a>
              </li>
              <li>
                In SWE-bench, 32.67% of successful patches copied a fix that was already written in the issue or its
                comments. <a href="https://arxiv.org/abs/2410.06992">SWE-Bench+</a>
              </li>
              <li>Tugboat makes tasks from features that do not exist yet, and proves each one before it ships.</li>
            </ul>
          </div>
          <div className="panel">
            <p className="kicker">Known benchmark, then fresh tasks</p>
            {D.evidence.map(e => (
              <div className="pair" key={e[0]}>
                <p className="who">{e[0]}</p>
                <div className="bars">
                  <Bar label={e[1]} value={e[2]} max={80} text={e[3]} />
                  <Bar label={e[4]} value={e[5]} max={80} text={e[6]} low />
                </div>
                <p className="src">
                  Source: <a href={e[8]}>{e[7]}</a>
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="wrap sect">
        <p className="kicker">How it works</p>
        <h2>Four steps, from request to ready.</h2>
        <div className="steps">
          {STEPS.map(([title, text], i) => (
            <div className="step" key={title}>
              <span className="n">0{i + 1}</span>
              <h3>{title}</h3>
              <p>{text}</p>
            </div>
          ))}
        </div>
        <p className="more">
          <Link to="/how-it-works">
            The eight stations, step by step <span aria-hidden="true">→</span>
          </Link>
        </p>
      </section>

      <section className="wrap sect">
        <p className="kicker">The checks</p>
        <h2>Eight checks every task must pass.</h2>
        <p className="lede">
          Think of each check as a buoy in a harbor channel. A task that misses one is repaired at most twice, then turned
          away with its reason.
        </p>
        <ul className="cl">
          {D.checks.map((ch, i) => (
            <li key={ch.name}>
              <span className="g">G{i}</span>
              <div>
                <b>{ch.name}</b>
                <p>{ch.q}</p>
                <p className="rule">Pass rule: {ch.rule}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section className="wrap">
        <div className="closing">
          <div>
            <p className="kicker">Watch a run</p>
            <h2>See every task move through the checks.</h2>
            <p className="lede">The dashboard shows what each task is doing, what it cost, and why any task was turned away.</p>
          </div>
          <Link className="btn" to="/dashboard">
            Open the dashboard <span className="ar" aria-hidden="true">→</span>
          </Link>
        </div>
      </section>
    </>
  );
}
