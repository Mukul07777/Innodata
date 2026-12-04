import { Link } from "react-router-dom";
import { useRun } from "../run.jsx";
import { avg, difficulty, plural, taskPath } from "../lib.js";
import { Bar, DataNote, Fig, NextLink, useTitle } from "../ui.jsx";

export default function AgentTests() {
  useTitle("Agent tests | Tugboat");
  const { data: D } = useRun();
  const ready = D.tasks.filter(t => t.st === "ready" && t.tr);

  if (!ready.length)
    return (
      <section className="wrap page">
        <p className="kicker">Agent tests</p>
        <h1>No agent tests yet</h1>
        <p className="sub">Agent tests start when the first task is ready.</p>
        <NextLink to="/costs" title="Costs" line="What one ready task costs to make" />
      </section>
    );

  const means = D.configs.map((c, i) => avg(ready.map(t => t.tr[i])));
  const top = D.misses[0];
  const broke = Number(D.broke) || 0;
  const title =
    (top ? `Agents miss ${String(top[0]).toLowerCase()} most` : `Agents tried ${plural(ready.length, "ready task")}`) +
    (broke > 0 ? `, and 1 try in ${Math.round(100 / broke)} breaks old behaviour` : "");

  return (
    <section className="wrap page">
      <div className="head">
        <div>
          <p className="kicker">Agent tests</p>
        <h1>{title}</h1>
          <p className="sub">
            After a task is ready, real AI agents try it three times each. This measures how hard the task is. It never
            decides whether a task is valid: the checks do that.
          </p>
        </div>
      </div>

      <div className="figs">
        {means.map((m, i) => (
          <Fig key={D.configs[i]} hot={i === 0} big={m.toFixed(2)} label={D.configs[i]} note={`Mean reward on ${plural(ready.length, "task")}`} />
        ))}
        <Fig big={`${broke}%`} label="Tries that broke old behaviour" note="Those tries score 0.0" />
      </div>

      <div className="grid2">
        <div className="panel">
          <h2>Reward by task and agent</h2>
          <p className="sub" style={{ marginTop: 4 }}>
            Darker is better. 1.00 means every feature test passed in every try.
          </p>
          <div className="scroll">
            <table className="tbl" style={{ marginTop: 12 }}>
              <thead>
                <tr>
                  <th scope="col">Task</th>
                  {D.configs.map(c => (
                    <th scope="col" className="n" key={c}>
                      {c}
                    </th>
                  ))}
                  <th scope="col" className="n">
                    Mean
                  </th>
                  <th scope="col">Difficulty</th>
                </tr>
              </thead>
              <tbody>
                {ready.map(t => (
                  <tr key={t.id}>
                    <th scope="row">
                      <Link to={taskPath(t)}>{t.id}</Link>
                    </th>
                    {t.tr.map((v, i) => (
                      <td key={i} className={"heat" + (v > 0.55 ? " hi" : "")} style={{ "--v": v }}>
                        {Number(v).toFixed(2)}
                      </td>
                    ))}
                    <td className="n">
                      <b>{avg(t.tr).toFixed(2)}</b>
                    </td>
                    <td>{difficulty(t)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div className="panel">
          <h2>What agents miss</h2>
          <p className="sub" style={{ marginTop: 4 }}>
            Share of failed feature tests, by the kind of rule each test checks.
          </p>
          <div className="bars" style={{ marginTop: 14 }}>
            {D.misses.map(m => (
              <Bar key={m[0]} label={m[0]} value={m[1]} max={top ? top[1] : 1} text={`${m[1]}%`} />
            ))}
          </div>
        </div>
      </div>

      <NextLink to="/costs" title="Costs" line="What one ready task costs to make" />
      <DataNote>Easy means a mean reward of 0.67 or more, medium 0.34 to 0.66, hard 0.33 or less.</DataNote>
    </section>
  );
}
