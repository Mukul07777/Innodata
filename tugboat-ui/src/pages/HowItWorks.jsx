import { useRun } from "../run.jsx";
import { NextLink, StationIcon, useTitle } from "../ui.jsx";

export default function HowItWorks() {
  useTitle("How it works | Tugboat");
  const { data: D } = useRun();

  return (
    <section className="wrap page">
      <div className="head">
        <div>
          <p className="kicker">How it works</p>
          <h1>From a feature request to a proven task, in eight stations</h1>
          <p className="sub">
            Tugboat is a pipeline. Each station does one job and writes everything it does to the run log, so any run
            can be replayed without API keys.
          </p>
        </div>
      </div>

      <div className="grid2">
        <ol className="route">
          {D.stations.map((s, i) => (
            <li key={s[0]}>
              <span className="ic">
                <StationIcon i={i} />
              </span>
              <div>
                <h3>{s[0]}</h3>
                <p className="role">{s[1]}</p>
                <p>{s[2]}</p>
                <p className="out">Output: {s[3]}</p>
              </div>
            </li>
          ))}
        </ol>
        <div style={{ display: "grid", gap: 20, alignContent: "start" }}>
          <div className="panel">
            <h2>Why two blind agents</h2>
            <p className="sub">
              The Builder and the Test Writer work from the same instruction but never see each other's work. When a
              solution and tests written apart agree, both are probably right. When they disagree, a judge reads the
              instruction and decides which side to fix, so tests are never written to fit one solution.
            </p>
          </div>
          <div className="panel">
            <h2>Why build inside Harbor</h2>
            <p className="sub">
              The reference solution is written inside the same Docker image the judges use for grading, so it is proven
              in the exact place it will be checked.
            </p>
          </div>
          <div className="panel">
            <h2>After the dock</h2>
            <p className="sub">
              Ready tasks go to agent tests, where real AI agents try them. The results set each task's difficulty and
              show which kinds of rules agents miss.
            </p>
          </div>
        </div>
      </div>

      <section className="sec">
        <h2>Words used in this app</h2>
        <div className="scroll" style={{ marginTop: 12 }}>
          <table className="tbl">
            <thead>
              <tr>
                <th scope="col">Word</th>
                <th scope="col">What it means</th>
              </tr>
            </thead>
            <tbody>
              {D.terms.map(t => (
                <tr key={t[0]}>
                  <th scope="row">{t[0]}</th>
                  <td>{t[1]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <NextLink to="/" kicker="Back to the start" title="Tugboat home" line="The whole idea on one page" />
    </section>
  );
}
