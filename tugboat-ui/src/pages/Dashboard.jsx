import { useState } from "react";
import { Link } from "react-router-dom";
import { useRun } from "../run.jsx";
import { byTime, checkData, counts, latest, made, madeNote, mins, money, plural, sentence, short, states, taskPath, total, WORD } from "../lib.js";
import { DataNote, Explain, Fig, NextLink, Pill, sourceText, useTitle } from "../ui.jsx";

/* Plain answers from the latest run's results: what Tugboat is doing, what needs a person, what comes next. */
function Needs() {
  const { data: D, reviews } = useRun();
  const rows = Array.isArray(D.pipeline) ? D.pipeline : [];
  const run = rows.length ? rows[rows.length - 1].run : (reviews.items[0] || {}).run;
  const mine = rows.filter(r => r.run === run);
  const n = st => mine.filter(r => r.status === st).length;
  const waits = mine.filter(r => r.status === "waiting");
  const secs = waits.map(r => {
    const m = /try again in (?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?/i.exec(r.reason || "");
    return m ? (+m[1] || 0) * 3600 + (+m[2] || 0) * 60 + (+m[3] || 0) : null;
  }).filter(x => x != null);
  const minutes = secs.length ? Math.max(1, Math.ceil(Math.max(...secs) / 60)) : null;
  const pend = reviews.items.filter(i => !i.decision);
  const said = [];
  if (!run) said.push("Nothing has run yet.");
  else {
    if (n("docked")) said.push(`${plural(n("docked"), "task")} finished and saved.`);
    if (waits.length) said.push(`${plural(waits.length, "task")} ${waits.length === 1 ? "is" : "are"} waiting for the model's daily limit${minutes ? `, which frees up in about ${minutes} ${minutes === 1 ? "minute" : "minutes"}` : ""}.`);
    if (n("review")) said.push(`${plural(n("review"), "task")} stopped for your review.`);
    if (n("rejected")) said.push(`${plural(n("rejected"), "request")} turned down by the pipeline.`);
    if (n("error")) said.push(`${plural(n("error"), "request")} hit an error.`);
    if (!said.length) said.push("The run has no results yet.");
  }
  const next = pend.length ? "Decide on the waiting items, then continue the run." : waits.length ? "Run the same run again once the limit frees up; it picks up where it stopped." : "Start a run, or open a task to see its proof.";
  const cmd = run ? `uv run python -m tugboat run --run ${run}` : "uv run python -m tugboat run";
  return (
    <div className="need">
      <div>
        <h2>What is Tugboat doing?</h2>
        {run && <p className="note" style={{ marginTop: 0 }}>Latest run: {run}</p>}
        <ul>{said.map(x => <li key={x}>{x}</li>)}</ul>
        {waits.length > 0 && <p className="note"><Explain term="rate limit">What is a daily limit?</Explain></p>}
      </div>
      <div>
        <h2>What needs you?</h2>
        {pend.length ? (
          <p>{plural(pend.length, "item")} waiting for your review. <Link to="/review">Open your review</Link></p>
        ) : (
          <p>Nothing right now.</p>
        )}
      </div>
      <div>
        <h2>What happens next?</h2>
        <p>{next}</p>
        <div className="cmd"><code>{cmd}</code></div>
      </div>
    </div>
  );
}

function OwnData() {
  const { data, loadOwn } = useRun();
  const [text, setText] = useState("");
  const [msg, setMsg] = useState("");

  const load = () => {
    let o;
    try {
      o = JSON.parse(text);
      checkData(o, data);
    } catch (e) {
      setMsg("That is not usable run data: " + (e instanceof SyntaxError ? "the text is not valid JSON." : e.message + "."));
      return;
    }
    loadOwn(o);
    const missing = ["stages", "misses", "models"].filter(k => o[k] == null);
    setMsg(`Loaded ${plural(o.tasks.length, "task")}.` + (missing.length ? ` Not in it, so shown empty: ${missing.join(", ")}.` : ""));
  };

  return (
    <details className="own">
      <summary>Use your own run data</summary>
      <p className="sub">
        Paste a run export (what `tugboat export` writes to run.json): a JSON object with a tasks list, and optionally
        run, feed, stages, misses, broke, models and settings. It stays in this page until you reload.
      </p>
      <label htmlFor="own-json">Run data (JSON)</label>
      <textarea id="own-json" rows={6} spellCheck={false} value={text} onChange={e => setText(e.target.value)} />
      <div className="row" style={{ marginTop: 10 }}>
        <button className="btn alt" type="button" onClick={load}>
          Load the data
        </button>
        <p role="status">{msg}</p>
      </div>
    </details>
  );
}

export default function Dashboard() {
  useTitle("Dashboard | Tugboat");
  const { data: D, mode, live, play, showLive } = useRun();
  const P = made(D);
  const c = counts(D);
  const spend = total(D, 6);
  const now = latest(D);
  const hour = D.feed.filter(f => f[2] === "ready" && mins(now) - mins(f[0]) <= 60).length;
  const lanes = [
    ...D.tasks.filter(t => t.st === "checking"),
    ...D.tasks.filter(t => t.st === "building"),
    ...D.tasks.filter(t => t.st === "ready").sort(byTime).slice(0, 3),
    ...D.tasks.filter(t => t.st === "rejected").sort(byTime).slice(0, 1)
  ];
  const rejected = D.tasks.filter(t => t.st === "rejected").sort(byTime);
  const used = D.run.budget ? Math.min(100, (spend / D.run.budget) * 100) : 0;
  const canPlay = (mode === "live" || mode === "export") && D.feed.length > 0;
  const label = mode === "playing" ? "Replaying the run log…" : canPlay ? "Replay the run log" : mode === "own" ? "Showing your data" : "No run log to replay";

  return (
    <section className="wrap page">
      <div className="head">
        <div>
          <p className="kicker">Dashboard</p>
          <h1>{plural(c.ready, "task")} ready, {P.manual_fixes.length ? `${P.manual_fixes.length} fixed by hand` : "none fixed by hand"}</h1>
          <p className="sub">
            {sourceText(mode, D)} {D.run.repo ? `${D.run.repo} ${D.run.release} (commit ${D.run.commit}), ` : ""}first logged at{" "}
            {D.run.started}, last update at {now}.
          </p>
        </div>
        <div className="cta-row">
          <button className="btn" type="button" aria-disabled={!canPlay} onClick={canPlay ? play : undefined}>
            {label}
          </button>
          {live && mode !== "live" && (
            <button className="btn alt" type="button" onClick={showLive}>
              Back to live data
            </button>
          )}
        </div>
      </div>

      <Needs />

      <div className="figs">
        <Fig hot big={c.ready} label="Ready" note={(hour ? `+${hour} in the last hour, ` : "") + `target ${D.run.target}`} />
        <Fig big={c.checking + c.building} label="In progress" note={`${c.checking} being checked, ${c.building} being built`} />
        <Fig big={c.rejected} label="Rejected" note="Each with its reason" />
        <Fig big={money(spend)} label="Spent" note={`of the ${money(D.run.budget)} budget`} />
        <Fig big={P.manual_fixes.length} label="Manual fixes" note={madeNote(P) || "Edits after a task docked"} />
      </div>

      <div className="grid2">
        <div className="panel">
          <h2>Channel board</h2>
          <p className="sub" style={{ marginTop: 4 }}>
            Each row is a task and each buoy is one of the eight checks: green passed, blue is running, red failed, white is waiting.
          </p>
          <div className="legend">
            {D.checks.map((ch, i) => (
              <span key={ch.name} title={ch.q}>
                <span className="num">{i}</span>
                {short(ch)}
              </span>
            ))}
          </div>
          {lanes.map(t => {
            const s = states(D, t);
            return (
              <div className="lane" key={t.id}>
                <div className="who">
                  <Link to={taskPath(t)}>{t.id}</Link>
                  <Pill t={t} />
                </div>
                <div className="track" role="img" aria-label={`${s.filter(x => x === "p").length} of ${s.length} checks passed`}>
                  {s.map((x, i) => (
                    <span key={i} className={"num " + x} title={`${D.checks[i].name}: ${WORD[x]}`}>
                      {i}
                    </span>
                  ))}
                </div>
                <p className="say">{sentence(D, t)}</p>
              </div>
            );
          })}
          <p className="note">
            <Link to="/tasks">See all {plural(D.tasks.length, "task")}</Link>
          </p>
        </div>
        <aside className="panel feed">
          <h2>What just happened</h2>
          <ol>
            {D.feed.length ? (
              D.feed.slice(0, 8).map(f => (
                <li key={f[0] + f[1] + f[3]}>
                  <time>{f[0]}</time>
                  <span>{f[3]}</span>
                </li>
              ))
            ) : (
              <li>
                <span />
                <span>Nothing has happened yet.</span>
              </li>
            )}
          </ol>
        </aside>
      </div>

      <div className="grid2 even">
        <div className="panel">
          <h2>Budget</h2>
          <p className="sub" style={{ marginTop: 4 }}>
            {money(spend)} of {money(D.run.budget)} spent. The run stops itself before the budget runs out.
          </p>
          <div className="meter" role="img" aria-label={`${Math.round(used)}% of the budget spent`}>
            <i style={{ width: used.toFixed(1) + "%" }} />
          </div>
          <p className="note">
            {money(D.run.budget - spend)} left. <Link to="/costs">See costs by stage</Link>
          </p>
        </div>
        <div className="panel">
          <h2>Why tasks were rejected</h2>
          <ul className="rej">
            {rejected.length ? (
              rejected.map(t => (
                <li key={t.id}>
                  <Link to={taskPath(t)}>{t.id}</Link>
                  <span>
                    {D.checks[t.at].name}. {t.why}
                  </span>
                </li>
              ))
            ) : (
              <li>No task has been rejected yet.</li>
            )}
          </ul>
        </div>
      </div>

      <NextLink to="/tasks" title="Tasks" line="Every task, with its proof" />
      <DataNote>The live dashboard streams this view from the run log.</DataNote>
      <OwnData />
    </section>
  );
}
