import { useState } from "react";
import { Link } from "react-router-dom";
import { useRun } from "../run.jsx";
import { Explain, useTitle } from "../ui.jsx";

const STOPS = {
  seeds: "Which requests to build",
  spec: "The written instructions",
  patch: "The reference solution",
  dock: "The final checks"
};

const cmdFor = run => `uv run python -m tugboat run --run ${run}`;

function Copy({ text }) {
  const [ok, setOk] = useState(false);
  return (
    <button
      className="btn alt"
      type="button"
      onClick={() => navigator.clipboard?.writeText(text).then(() => setOk(true), () => {})}
    >
      {ok ? "Copied" : "Copy"}
    </button>
  );
}

function Diff({ patch }) {
  const files = String(patch || "").split(/^(?=diff --git )/m).filter(Boolean);
  if (!files.length) return <pre>{patch || "No patch."}</pre>;
  return files.map((f, i) => {
    const lines = f.split("\n");
    const name = (lines[0].match(/ b\/(.+)$/) || [, lines[0]])[1];
    return (
      <details className="f" key={i} open={files.length === 1}>
        <summary>{name}</summary>
        <div className="diff">
          {lines.map((l, j) => (
            <span key={j} className={l.startsWith("@@") ? "h" : l.startsWith("+") && !l.startsWith("+++") ? "a" : l.startsWith("-") && !l.startsWith("---") ? "d" : ""}>
              {l || " "}
            </span>
          ))}
        </div>
      </details>
    );
  });
}

function Seeds({ c, keep, setKeep }) {
  const seeds = c.seeds || [];
  return (
    <div>
      {seeds.map(s => (
        <label className="seed" key={s.number}>
          <input
            type="checkbox"
            disabled={!setKeep}
            checked={keep.includes(s.number)}
            onChange={e => setKeep(e.target.checked ? [...keep, s.number] : keep.filter(n => n !== s.number))}
          />
          <span>
            <b>
              #{s.number} {s.title}
            </b>
            {s.url && (
              <>
                {" "}
                <a href={s.url}>open on GitHub</a>
              </>
            )}
            <br />
            <small>
              {[s.kind, s.part, s.difficulty_guess && "guessed " + s.difficulty_guess].filter(Boolean).join(" · ")}. {s.reason}
            </small>
          </span>
        </label>
      ))}
      {!seeds.length && <p>No requests in this item.</p>}
    </div>
  );
}

function ListEditor({ label, items, setItems, disabled }) {
  return (
    <div className="sd">
      <b>{label}</b>
      {items.map((t, i) => (
        <div className="rl" key={i}>
          <input type="text" aria-label={`${label} ${i + 1}`} disabled={disabled} value={t} onChange={e => setItems(items.map((x, j) => (j === i ? e.target.value : x)))} />
          {!disabled && (
            <button className="btn alt" type="button" onClick={() => setItems(items.filter((_, j) => j !== i))}>
              Remove
            </button>
          )}
        </div>
      ))}
      {!disabled && (
        <div>
          <button className="btn alt" type="button" onClick={() => setItems([...items, ""])}>
            Add one
          </button>
        </div>
      )}
    </div>
  );
}

function Card({ it, server, running, refresh }) {
  const c = it.content || {};
  const d = it.decision;
  const readOnly = !server;
  const [keep, setKeep] = useState((c.seeds || []).map(s => s.number));
  const [reqs, setReqs] = useState((c.requirements || []).map(r => r.text));
  const [oos, setOos] = useState(c.out_of_scope || []);
  const [mode, setMode] = useState(""); // "" | reject | redo | edit
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [started, setStarted] = useState("");
  const choices = it.choices || [];

  const send = async (action, extra = {}) => {
    setBusy(true);
    setErr("");
    try {
      const r = await fetch(`/api/reviews/${encodeURIComponent(it.id)}?run=${encodeURIComponent(it.run)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, reason, edits: null, keep: null, ...extra })
      });
      const o = await r.json().catch(() => ({}));
      if (!r.ok) setErr(o.error || "That did not go through.");
      else refresh();
    } catch {
      setErr("Could not reach the Tugboat server.");
    }
    setBusy(false);
  };

  const cont = async () => {
    setErr("");
    try {
      const r = await fetch(`/api/runs/${encodeURIComponent(it.run)}/continue`, { method: "POST" });
      const o = await r.json().catch(() => ({}));
      if (!r.ok) setErr(o.error || "Could not continue.");
      else setStarted("Started. The run is working again.");
      refresh();
    } catch {
      setErr("Could not reach the Tugboat server.");
    }
  };

  const needReason = mode === "reject" || mode === "redo";
  return (
    <article className={"rv" + (d ? "" : " pend")} aria-label={it.title}>
      <span className="stop">
        {STOPS[it.stop] || it.stop} · {it.task || it.seed || ""}
      </span>
      <h3>{it.title}</h3>
      <p>{it.summary}</p>
      {!!(it.what_to_check || []).length && (
        <>
          <b>What to check</b>
          <ul className="chk">
            {it.what_to_check.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </>
      )}

      {it.stop === "seeds" && <Seeds c={c} keep={keep} setKeep={!d && !readOnly ? setKeep : null} />}
      {it.stop === "spec" && (
        <>
          {c.issue && (
            <p>
              From request #{c.issue.number}: {c.issue.url ? <a href={c.issue.url}>{c.issue.title}</a> : c.issue.title}
            </p>
          )}
          {c.instruction && <details><summary>Instruction as written</summary><pre>{c.instruction}</pre></details>}
          {mode === "edit" || (!d && !readOnly) ? (
            <>
              <ListEditor label="Requirements" items={reqs} setItems={setReqs} disabled={!!d || readOnly} />
              <ListEditor label="Out of scope" items={oos} setItems={setOos} disabled={!!d || readOnly} />
            </>
          ) : (
            <>
              <ul className="chk">{(c.requirements || []).map(r => <li key={r.id}><b>{r.id}</b> {r.text}</li>)}</ul>
              {!!(c.out_of_scope || []).length && <p>Out of scope: {c.out_of_scope.join("; ")}</p>}
            </>
          )}
          {!!(c.critic || []).length && <p className="note">The critic said: {c.critic.map(k => (k.clear ? "clear" : "unclear") + (k.issues && k.issues.length ? " (" + [].concat(k.issues).join("; ") + ")" : "")).join(", then ")}.</p>}
        </>
      )}
      {it.stop === "patch" && (
        <>
          {c.plan && <p>Plan: {c.plan}</p>}
          <p className="note">{(c.attempts != null ? c.attempts + " attempt(s). " : "")}{(c.files || []).map(f => `${f[0]} +${f[1]} -${f[2]}`).join(", ")}</p>
          <Diff patch={c.patch} />
        </>
      )}
      {it.stop === "dock" && (
        <>
          <ul className="chk">
            {(c.checks || []).map(k => (
              <li key={k.code}>
                <b><Explain term={k.code}>{k.code}</Explain></b> {k.name}: {k.passed ? "passed" : k.pending ? "not run yet" : "failed"}. {k.plain}
              </li>
            ))}
          </ul>
          <p className="note">{c.feature_tests} <Explain term="feature test">feature tests</Explain>, {c.guard_tests} <Explain term="guard test">guard tests</Explain>, patch of {c.patch_lines} lines.</p>
        </>
      )}

      {d ? (
        <>
          <p className="done">
            You {d.action === "approve" ? "approved" : d.action === "reject" ? "rejected" : d.action === "redo" ? "asked for a redo of" : "edited and approved"} this at {d.at}.
            {d.reason ? ` Reason: ${d.reason}` : ""}
          </p>
          {!readOnly && (
            <div>
              <p>Next: continue the run so Tugboat uses your decision.</p>
              <div className="acts">
                <button className="btn" type="button" aria-disabled={running} onClick={running ? undefined : cont}>
                  {running ? "Running…" : "Continue the run"}
                </button>
                {started && <span role="status">{started}</span>}
              </div>
              <div className="cmd">
                Or in a terminal: <code>{cmdFor(it.run)}</code>
                <Copy text={cmdFor(it.run)} />
              </div>
            </div>
          )}
        </>
      ) : readOnly ? null : (
        <>
          {needReason && (
            <div>
              <label htmlFor={"r" + it.id}>{mode === "redo" ? "Advice for the builder (required)" : "Why reject it? (required)"}</label>
              <textarea id={"r" + it.id} rows={3} value={reason} onChange={e => setReason(e.target.value)} />
            </div>
          )}
          <div className="acts">
            {choices.includes("approve") && !needReason && (
              <button
                className="btn"
                type="button"
                disabled={busy || (it.stop === "seeds" && !keep.length)}
                onClick={() =>
                  send("approve", it.stop === "seeds" ? { keep } : it.stop === "spec" && choices.includes("edit") && (reqs.join("|") !== (c.requirements || []).map(r => r.text).join("|") || oos.join("|") !== (c.out_of_scope || []).join("|"))
                    ? { action: "edit", edits: { requirements: reqs.filter(Boolean), out_of_scope: oos.filter(Boolean) } } : {})
                }
              >
                {it.stop === "seeds" ? "Approve ticked requests" : "Approve"}
              </button>
            )}
            {choices.includes("redo") && !needReason && <button className="btn alt" type="button" onClick={() => setMode("redo")}>Redo with advice</button>}
            {choices.includes("reject") && !needReason && <button className="btn alt" type="button" onClick={() => setMode("reject")}>Reject</button>}
            {needReason && (
              <>
                <button className="btn" type="button" disabled={busy || !reason.trim()} onClick={() => send(mode)}>
                  {mode === "redo" ? "Send for redo" : "Reject"}
                </button>
                <button className="btn alt" type="button" onClick={() => setMode("")}>Cancel</button>
              </>
            )}
          </div>
        </>
      )}
      {err && <p className="err" role="alert">{err}</p>}
    </article>
  );
}

export default function Review() {
  useTitle("Your review | Tugboat");
  const { reviews, mode } = useRun();
  const items = reviews.items;
  const pending = items.filter(i => !i.decision);
  const decided = items.filter(i => i.decision);
  const group = list => {
    const m = {};
    list.forEach(i => (m[i.run] = m[i.run] || []).push(i));
    return Object.entries(m);
  };
  const card = i => <Card key={i.run + i.id} it={i} server={reviews.server} running={reviews.running} refresh={reviews.refresh} />;
  return (
    <section className="wrap page">
      <p className="kicker">Your review</p>
      <h1>{pending.length ? `${pending.length} ${pending.length === 1 ? "item needs" : "items need"} you` : "Nothing is waiting for you"}</h1>
      <p className="sub">
        Tugboat stops at four points and asks a person to look: the chosen <Explain term="seed">requests</Explain>, the written{" "}
        <Explain term="statement">instructions</Explain>, the <Explain term="reference patch">reference solution</Explain> and the final
        checks before a task is <Explain term="docked">docked</Explain>. Each card says what to look at.
      </p>
      {!reviews.server && (
        <p className="note" role="note">
          Start the app with <code>uv run python -m tugboat ui</code> to decide here, or run <code>uv run python -m tugboat review</code> in a
          terminal. These cards are read-only.
        </p>
      )}
      {!items.length && <p className="note">{mode === "none" ? "No run data yet." : "No review items yet. They appear when a run reaches a stop."}</p>}
      {group(pending).map(([run, list]) => (
        <div key={run}>
          <h2>Run {run}</h2>
          {list.map(card)}
        </div>
      ))}
      {!!decided.length && (
        <details>
          <summary>Decided ({decided.length})</summary>
          {group(decided).map(([run, list]) => (
            <div key={run}>
              <h2>Run {run}</h2>
              {list.map(card)}
            </div>
          ))}
        </details>
      )}
      <p className="note"><Link to="/dashboard">Back to the dashboard</Link></p>
    </section>
  );
}
