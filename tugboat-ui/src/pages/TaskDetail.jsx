import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useRun } from "../run.jsx";
import { cellText, difficulty, states, STATUS, taskPath } from "../lib.js";
import { ArrowLeft, Bar, DataNote, Icon, IssueLink, NextLink, Pill, useTitle } from "../ui.jsx";

/* The reference diff for the first hero task, shown as an example of the proof. */
const DIFF = [
  "--- a/src/click/_compat.py",
  "+++ b/src/click/_compat.py",
  " def should_strip_ansi(",
  "     stream: t.IO[t.Any] | None = None, color: bool | None = None",
  " ) -> bool:",
  "     if color is None:",
  "+        env = _color_from_env()",
  "+        if env is not None:",
  "+            return not env",
  "         if stream is None:",
  "             stream = sys.stdin",
  "         return not isatty(stream) and not _is_jupyter_kernel_output(stream)",
  "     return not color",
  "+",
  "+",
  "+def _color_from_env() -> bool | None:",
  '+    """NO_COLOR wins over FORCE_COLOR; empty values count as unset."""',
  '+    if os.environ.get("NO_COLOR"):',
  "+        return False",
  '+    if os.environ.get("FORCE_COLOR"):',
  "+        return True",
  "+    return None"
].join("\n");
const lineClass = l => (l.startsWith("+++") || l.startsWith("---") ? "h" : l[0] === "+" ? "a" : l[0] === "-" ? "d" : "c");

export default function TaskDetail() {
  const { id } = useParams();
  const { data: D } = useRun();
  const t = D.tasks.find(x => x.id === id);
  const [copied, setCopied] = useState("");
  useTitle((t ? t.title : "Task not found") + " | Tugboat");
  useEffect(() => setCopied(""), [id]);

  if (!t)
    return (
      <section className="wrap page">
        <h1>No task called {id}</h1>
        <p className="sub">
          It may have been renamed or removed. <Link to="/tasks">See all tasks</Link>
        </p>
      </section>
    );

  const s = states(D, t);
  const next = D.tasks[(D.tasks.indexOf(t) + 1) % D.tasks.length];
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(DIFF);
      setCopied("Copied");
    } catch {
      setCopied("Copy was blocked");
    }
  };
  const tree = [
    `tasks/click-${D.run.commit}/${t.id}/`,
    "├── instruction.md",
    "├── task.toml",
    "├── environment/Dockerfile",
    "├── solution/solve.sh, solution.patch",
    "└── tests/test.sh, fail_to_pass.json, pass_to_pass.json,",
    "          feature/, guard/, regression/, harness/"
  ].join("\n");

  return (
    <section className="wrap page">
      <Link className="back" to="/tasks">
        <ArrowLeft />
        All tasks
      </Link>
      <h1 style={{ marginTop: 6 }}>{t.title}</h1>
      <div className="idrow">
        <Pill t={t} />
        <span className="mono">{t.id}</span>
        <span>
          <IssueLink t={t} />
        </span>
        <span>{t.part}</span>
        <span>{t.kind}</span>
      </div>
      <p className="sub" style={{ fontSize: 18 }}>
        {t.sum}
      </p>

      {t.st === "rejected" && (
        <p className="call rejected">
          <Icon k="f" />
          <span>
            Rejected at the {D.checks[t.at].name.toLowerCase()}. {t.why} Rejected tasks ship in the evidence folder as
            failure cases.
          </span>
        </p>
      )}
      {t.st === "building" && (
        <p className="call building">
          <Icon k="w" />
          <span>{t.now}. The checks start when the patch and the tests are both done.</span>
        </p>
      )}
      {t.st === "checking" && (
        <p className="call checking">
          <Icon k={t.marks && t.marks[t.at] === "w" ? "w" : "r"} />
          <span>
            {t.marks && t.marks[t.at] === "w" ? "Waiting on the" : "Now running the"} {D.checks[t.at].name.toLowerCase()}:{" "}
            {t.now}.
          </span>
        </p>
      )}

      <div className="cks">
        {D.checks.map((c, i) => (
          <div key={c.name} className={"ck " + s[i]}>
            <span className={"num " + s[i]}>{i}</span>
            <b>{c.name}</b>
            <span>
              <Icon k={s[i]} />
              {cellText(D, t, i)}
            </span>
          </div>
        ))}
      </div>

      <div className="grid2">
        <div className="panel">
          <h2>What the AI must build</h2>
          <p className="sub" style={{ marginTop: 4 }}>
            Every rule in the instruction has a test that proves it.
          </p>
          <div className="scroll">
            <table className="tbl stack" style={{ marginTop: 12 }}>
              <thead>
                <tr>
                  <th>Rule</th>
                  <th>Requirement</th>
                  <th>Test</th>
                  <th>It must</th>
                </tr>
              </thead>
              <tbody>
                {t.req.map((r, i) => (
                  <tr key={i}>
                    <td data-l="Rule" className="mono">
                      R{i + 1}
                    </td>
                    <td data-l="Requirement">{r[1]}</td>
                    <td data-l="Test">
                      <span>
                        {r[0] === "f" ? "Feature test" : "Guard test"}
                        {t.tests &&
                          t.tests[i] &&
                          [].concat(t.tests[i]).map(name => (
                            <span key={name}>
                              <br />
                              <code>{name}</code>
                            </span>
                          ))}
                      </span>
                    </td>
                    <td data-l="It must">{r[0] === "f" ? "Fail before, pass after" : "Pass before and after"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {t.id === "no-color-env" && (
            <>
              <div className="row" style={{ justifyContent: "space-between", marginTop: 18 }}>
                <h3>Reference diff</h3>
                <button className="btn alt" type="button" style={{ minHeight: 44 }} onClick={copy}>
                  {copied || "Copy the diff"}
                </button>
              </div>
              <pre>
                {DIFF.split("\n").map((l, i) => (
                  <span key={i} className={lineClass(l)}>
                    {l || " "}
                  </span>
                ))}
              </pre>
            </>
          )}
        </div>

        <div style={{ display: "grid", gap: 20, alignContent: "start" }}>
          <div className="panel">
            <h2>Agent tests</h2>
            {t.tr ? (
              <>
                <div className="bars" style={{ marginTop: 12 }}>
                  {D.configs.map((c, i) => (
                    <Bar key={c} label={c} value={t.tr[i]} max={1} text={Number(t.tr[i]).toFixed(2)} />
                  ))}
                </div>
                <p className="note">Mean reward over 3 tries per agent. Difficulty: {difficulty(t)}.</p>
              </>
            ) : (
              <p className="note">Agent tests run after a task is ready.</p>
            )}
          </div>
          <div className="panel">
            <h2>Reference change</h2>
            {t.files ? (
              <ul className="files">
                {t.files.map(f => (
                  <li key={f[0]}>
                    <code>{f[0]}</code>
                    <span className="add">+{f[1]}</span>
                    <span className="del">−{f[2]}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="note">{t.st === "building" ? "No patch yet: the Builder is still at work." : "No file list in this data."}</p>
            )}
          </div>
          <div className="panel">
            <h2>Package files</h2>
            <pre>{tree}</pre>
          </div>
        </div>
      </div>

      <NextLink to={taskPath(next)} kicker="Next task" title={next.title} line={(STATUS[next.st] || STATUS.building)[0]} />
      <DataNote />
    </section>
  );
}
