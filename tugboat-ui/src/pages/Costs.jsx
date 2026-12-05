import { useRun } from "../run.jsx";
import { counts, made, madeNote, money, total } from "../lib.js";
import { Bar, Explain, DataNote, Fig, NextLink, useTitle } from "../ui.jsx";

const tokens = v => (Number(v) ? (Number(v) >= 10 ? Number(v).toFixed(1) : Number(v).toFixed(2)) + "M" : "–");

/* The prices the cost meter uses, from tugboat.toml's [prices] table. */
function priceText(s) {
  const p = (s && s.prices) || {};
  const names = Object.keys(p);
  if (!names.length) return "";
  const each = names.map(m => (p[m].input || p[m].output ? `${m} at $${p[m].input} in and $${p[m].output} out` : `${m} free`));
  return `Prices per million tokens: ${each.join(", ")}.`;
}

export default function Costs() {
  useTitle("Costs | Tugboat");
  const { data: D } = useRun();
  const P = made(D);
  const c = counts(D);
  const spend = total(D, 6);
  const agent = D.stages.filter(s => s[0] === "Agent tests").reduce((x, s) => x + Number(s[6]), 0);
  const per = c.ready ? (spend - agent) / c.ready : 0;
  const perAll = c.ready ? spend / c.ready : 0;
  const workerMinutes = c.ready ? total(D, 7) / c.ready : 0;
  const funnel = [
    ["Ideas found", D.run.ideas],
    ["Specs written", D.tasks.length],
    ["Built and tested", D.tasks.filter(t => t.st !== "building").length],
    ["Checks finished", c.ready + c.rejected],
    ["Ready", c.ready]
  ];
  const most = Math.max(1, ...D.stages.map(s => Number(s[6])));
  const dropped = (D.run.dropped || []).map(d => `${d[0]} (${d[1]})`).join(", ");

  return (
    <section className="wrap page">
      <div className="head">
        <div>
          <p className="kicker">Costs</p>
          <h1>{c.ready ? `${money(per)} per ready task, before agent tests` : `No ready tasks yet, ${money(spend)} spent`}</h1>
          <p className="sub">
            All spending divided by the number of <Explain term="docked">ready</Explain> tasks, so rejected and unfinished work is included.{" "}
            {priceText(D.settings)}
          </p>
        </div>
      </div>

      <div className="figs">
        <Fig hot big={money(per)} label="Per ready task" note="Making and checking" />
        <Fig big={money(perAll)} label="With agent tests" note="3 agents, 3 tries each" />
        <Fig big={Math.round(workerMinutes)} label="Worker minutes per task" note={`${D.run.workers} workers in parallel`} />
        <Fig big={money(spend)} label="Spent so far" note={`of ${money(D.run.budget)}`} />
        <Fig big={P.manual_fixes.length} label="Manual fixes" note={madeNote(P) || "Edits after a task docked"} />
      </div>

      <div className="grid2 even">
        <div className="panel">
          <h2>From idea to ready task</h2>
          <div className="bars" style={{ marginTop: 14 }}>
            {funnel.map(([label, n]) => (
              <Bar key={label} label={label} value={n} max={funnel[0][1]} text={n} />
            ))}
          </div>
          {dropped && <p className="note">Dropped before a spec: {dropped}.</p>}
        </div>
        <div className="panel">
          <h2>Where the money goes</h2>
          <div className="bars" style={{ marginTop: 14 }}>
            {D.stages.map(s => (
              <Bar key={s[0]} label={s[0]} value={s[6]} max={most} text={money(s[6])} />
            ))}
          </div>
        </div>
      </div>

      <section className="sec">
        <h2>Every stage in the <Explain term="run log">run log</Explain></h2>
        <div className="scroll" style={{ marginTop: 12 }}>
          <table className="tbl stack">
            <thead>
              <tr>
                <th>Stage</th>
                <th>Model</th>
                <th className="n">Calls</th>
                <th className="n">Input tokens</th>
                <th className="n">Of which cached</th>
                <th className="n">Output tokens</th>
                <th className="n">Cost</th>
                <th className="n">Worker minutes</th>
              </tr>
            </thead>
            <tbody>
              {D.stages.map(s => (
                <tr key={s[0]}>
                  <td data-l="Stage">{s[0]}</td>
                  <td data-l="Model">{s[1]}</td>
                  <td data-l="Calls" className="n">
                    {Number(s[2]) || "–"}
                  </td>
                  <td data-l="Input tokens" className="n">
                    {tokens(s[3])}
                  </td>
                  <td data-l="Of which cached" className="n">
                    {tokens(s[4])}
                  </td>
                  <td data-l="Output tokens" className="n">
                    {tokens(s[5])}
                  </td>
                  <td data-l="Cost" className="n">
                    {money(s[6])}
                  </td>
                  <td data-l="Worker minutes" className="n">
                    {s[7]}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="sec">
        <h2>Every AI model and tool, declared</h2>
        <div className="scroll" style={{ marginTop: 12 }}>
          <table className="tbl stack">
            <thead>
              <tr>
                <th>Model or tool</th>
                <th>Used for</th>
                <th>Setting</th>
              </tr>
            </thead>
            <tbody>
              {D.models.map(m => (
                <tr key={m[0]}>
                  <td data-l="Model or tool">
                    <code>{m[0]}</code>
                  </td>
                  <td data-l="Used for">{m[1]}</td>
                  <td data-l="Setting">{m[2]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="sec">
        <h2>Manual fixes</h2>
        <p className="empty" style={{ marginTop: 12 }}>
          {P.manual_fixes.length
            ? `Changed by hand after the pipeline docked them: ${P.manual_fixes.join(", ")}. MANUAL_FIXES.md says what changed.`
            : "No manual fixes: no task the pipeline docked was edited afterwards. Any edit would be listed here."}
          {P.hand_built.length ? ` ${P.hand_built.length === 1 ? "One task was" : `${P.hand_built.length} tasks were`} built by
            hand, with Claude Code's help, to prove the task format and the checks: ${P.hand_built.join(", ")}. They pass
            the same checks and are not counted as the pipeline's work.` : ""}
        </p>
      </section>

      <NextLink to="/how-it-works" title="How it works" line="The eight stations, step by step" />
      <DataNote />
    </section>
  );
}
