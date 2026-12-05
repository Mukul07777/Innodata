import { Link } from "react-router-dom";
import { useRun } from "../run.jsx";
import { counts, mark, plural, short, states, taskPath } from "../lib.js";
import { DataNote, Explain, Icon, NextLink, Pill, useTitle } from "../ui.jsx";

export default function Checks() {
  useTitle("Checks | Tugboat");
  const { data: D } = useRun();
  const c = counts(D);

  return (
    <section className="wrap page">
      <div className="head">
        <div>
          <p className="kicker">Checks</p>
          <h1>
            Eight checks kept {plural(c.ready, "task")} and stopped {c.rejected}
          </h1>
          <p className="sub">
            A check is an automatic test of the task itself (<Explain term="G0">G0</Explain> to <Explain term="G7">G7</Explain>). Each one answers a plain question, and a task is kept only
            when all eight say yes. They use <Explain term="Harbor">Harbor</Explain>, the <Explain term="empty agent">empty agent</Explain>, the <Explain term="oracle">oracle</Explain>, <Explain term="mutant">mutants</Explain> and <Explain term="sabotage">sabotage</Explain>.
          </p>
        </div>
      </div>

      <div className="cgrid">
        {D.checks.map((ch, i) => (
          <article className="cc" key={ch.name}>
            <span className="num">{i}</span>
            <h3>{ch.name}</h3>
            <p className="q">{ch.q}</p>
            <p>{ch.how}</p>
            <p className="rule">
              <b>Pass rule:</b> {ch.rule}
            </p>
          </article>
        ))}
      </div>

      <section className="sec">
        <h2>Every task, every check</h2>
        <p className="sub">Green passed, blue is running, red failed, and a dash is waiting. Open a task for its full numbers.</p>
        <div className="scroll" style={{ marginTop: 14 }}>
          <table className="tbl">
            <thead>
              <tr>
                <th scope="col">Task</th>
                {D.checks.map((ch, i) => (
                  <th scope="col" key={ch.name}>
                    {i} {short(ch)}
                  </th>
                ))}
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {D.tasks.map(t => {
                const s = states(D, t);
                return (
                  <tr key={t.id}>
                    <th scope="row">
                      <Link to={taskPath(t)}>{t.id}</Link>
                    </th>
                    {s.map((x, i) => (
                      <td key={i} className={"m " + x}>
                        <Icon k={x} />
                        <span>{mark(t, i, x)}</span>
                      </td>
                    ))}
                    <td>
                      <Pill t={t} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <NextLink to="/agent-tests" title="Agent tests" line="How hard the tasks are for real agents" />
      <DataNote />
    </section>
  );
}
