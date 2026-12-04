import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { useRun } from "../run.jsx";
import { drawScene } from "../scene.js";
import { difficulty, taskPath } from "../lib.js";
import { Bar, IssueLink, StationIcon, useTitle } from "../ui.jsx";

function HarborScene() {
  const box = useRef(null);
  const svg = useRef(null);
  useEffect(() => {
    let stop = () => {};
    const sceneRO = new ResizeObserver(() => {
      stop();
      stop = drawScene(box.current, svg.current);
    });
    sceneRO.observe(box.current);
    return () => {
      sceneRO.disconnect();
      stop();
    };
  }, []);
  return (
    <div
      className="scene"
      ref={box}
      role="img"
      aria-label="A tugboat pushes a task past eight buoys, one for each check, to the dock where ready tasks are kept. Each buoy turns green as the task passes it."
    >
      <svg ref={svg} aria-hidden="true" />
    </div>
  );
}

const STEPS = [
  [1, "Find a real request", "Tugboat starts from feature requests that click users opened on GitHub, and keeps only features click does not have yet."],
  [3, "Build it twice, blind", "One agent writes the solution and another writes the tests, both from the same instruction. Neither sees the other's work."],
  [6, "Pass eight checks", "Automatic checks prove the tests fail without the feature, pass with it, catch almost-right code and protect old behaviour."],
  [7, "Dock and measure", "Ready tasks are saved in Harbor's format with their proof. Then real AI agents try them, to measure how hard they are."]
];

export default function Home() {
  useTitle("Tugboat: proven coding tasks for AI");
  const { data: D } = useRun();
  const heroes = D.tasks.filter(t => t.hero);

  return (
    <>
      <section className="hero wrap">
        <div className="hero-grid">
          <h1>Tugboat turns real feature requests into proven coding tasks for AI</h1>
          <p className="lede">
            It reads open feature requests for the click library, writes a clear task, builds a solution and its tests
            separately, then runs eight automatic checks. Only tasks that pass all eight are kept, ready for any AI
            coding agent.
          </p>
          <div className="cta">
            <Link className="btn" to="/dashboard">
              Open the dashboard
            </Link>
            <Link className="btn alt" to="/how-it-works">
              How it works
            </Link>
          </div>
        </div>
      </section>

      <HarborScene />
      <p className="wrap caption">Each buoy is one check. A task reaches the dock only when all eight turn green.</p>

      <section className="band tint">
        <div className="wrap split">
          <div>
            <h2>AI coding scores drop on fresh feature work</h2>
            <p className="sub">
              The best-known coding benchmarks are old, public and partly broken, so scores on them overstate what
              agents can do.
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

      <section className="band wrap">
        <h2>How it works, in four steps</h2>
        <div className="steps">
          {STEPS.map(([icon, title, text]) => (
            <div className="step" key={title}>
              <span className="tile">
                <StationIcon i={icon} />
              </span>
              <h3>{title}</h3>
              <p>{text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="band tint">
        <div className="wrap">
          <h2>Eight checks every task must pass</h2>
          <p className="sub">
            Think of each check as a buoy in a harbor channel. A task that misses one is repaired at most twice, then
            turned away with its reason.
          </p>
          <ul className="cl">
            {D.checks.map((c, i) => (
              <li key={c.name}>
                <span className="num">{i}</span>
                <div>
                  <b>{c.name}</b>
                  <p>{c.q}</p>
                  <p className="rule">Pass rule: {c.rule}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="band wrap">
        <h2>Five first tasks, five parts of click</h2>
        <p className="sub">
          Each hero task changes a different part of click, and each comes from a feature request people opened on
          GitHub.
        </p>
        <div className="scroll">
          <table className="tbl stack" style={{ marginTop: 16 }}>
            <thead>
              <tr>
                <th>Task</th>
                <th>Request</th>
                <th>Part of click</th>
                <th>Kind of change</th>
                <th>Difficulty</th>
              </tr>
            </thead>
            <tbody>
              {heroes.map(t => (
                <tr key={t.id}>
                  <td data-l="Task">
                    <Link to={taskPath(t)}>{t.title}</Link>
                  </td>
                  <td data-l="Request">
                    <IssueLink t={t} />
                  </td>
                  <td data-l="Part of click">{t.part}</td>
                  <td data-l="Kind of change">{t.kind}</td>
                  <td data-l="Difficulty">{difficulty(t)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="note">Difficulty comes from agent tests. The values shown here are sample data.</p>
      </section>

      <section className="band sea">
        <div className="wrap">
          <div className="head" style={{ margin: 0 }}>
            <div>
              <h2>Watch a run</h2>
              <p className="sub" style={{ color: "#dbeff3" }}>
                The dashboard shows every task moving through the checks, what it cost, and why any task was turned
                away.
              </p>
            </div>
            <Link className="btn" to="/dashboard">
              Open the dashboard
            </Link>
          </div>
        </div>
      </section>
    </>
  );
}
