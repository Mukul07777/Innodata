import { Link, useSearchParams } from "react-router-dom";
import { useRun } from "../run.jsx";
import { counts, difficulty, plural, taskPath } from "../lib.js";
import { DataNote, Explain, Dots, NextLink, Pill, useTitle } from "../ui.jsx";

const SEG = [
  ["all", "All"],
  ["ready", "Ready"],
  ["progress", "In progress"],
  ["rejected", "Rejected"]
];

export default function Tasks() {
  useTitle("Tasks | Tugboat");
  const { data: D } = useRun();
  const [params, setParams] = useSearchParams();
  const st = params.get("status") || "all";
  const part = params.get("part") || "all";
  const q = params.get("q") || "";

  // Filters live in the address, so Back returns to the same list and a filtered view can be shared.
  const set = (key, value, fallback) => {
    const next = new URLSearchParams(params);
    if (value === fallback) next.delete(key);
    else next.set(key, value);
    setParams(next, { replace: true });
  };

  const needle = q.trim().toLowerCase();
  const list = D.tasks.filter(
    t =>
      (st === "all" || (st === "progress" ? t.st === "checking" || t.st === "building" : t.st === st)) &&
      (part === "all" || t.part === part) &&
      (!needle || `${t.id} ${t.title} ${t.sum || ""}`.toLowerCase().includes(needle))
  );
  const c = counts(D);

  return (
    <section className="wrap page">
      <div className="head">
        <div>
          <p className="kicker">Tasks</p>
          <h1>
            {plural(D.tasks.length, "task")} so far, {c.ready} ready
          </h1>
          <p className="sub">
            Every task comes from a real click feature request (a <Explain term="seed">seed</Explain>) or a gap at one of click's extension points. Open a card
            to see its proof.
          </p>
        </div>
      </div>

      <div className="filters">
        <div className="seg" role="group" aria-label="Status">
          {SEG.map(([key, label]) => (
            <button key={key} type="button" aria-pressed={st === key} onClick={() => set("status", key, "all")}>
              {label}
            </button>
          ))}
        </div>
        <label className="sel">
          Part of click
          <select value={part} onChange={e => set("part", e.target.value, "all")}>
            <option value="all">All parts</option>
            {D.parts.map(p => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </label>
        <label className="sel">
          Search
          <input type="search" value={q} placeholder="Name or feature" autoComplete="off" onChange={e => set("q", e.target.value, "")} />
        </label>
      </div>

      <div className="cards">
        {list.length ? (
          list.map(t => (
            <Link className="card" key={t.id} to={taskPath(t)}>
              <span className="row">
                <Pill t={t} />
                <span className="mono">{t.id}</span>
              </span>
              <h3>{t.title}</h3>
              <span className="meta">
                <span>{t.part}</span>
                <span>{t.kind}</span>
              </span>
              <span className="end">
                <Dots D={D} t={t} />
                <span>{t.st === "ready" ? difficulty(t) : t.issue ? `Request #${t.issue}` : "Capability idea"}</span>
              </span>
            </Link>
          ))
        ) : (
          <p className="empty" style={{ gridColumn: "1 / -1" }}>
            No tasks match these filters.{" "}
            <button type="button" className="link" onClick={() => setParams({}, { replace: true })}>
              Clear the filters
            </button>
          </p>
        )}
      </div>

      <section className="sec">
        <h2>Variety map</h2>
        <p className="sub">
          Each task sits in one cell: the part of click it changes and the kind of change. Outlined names are still
          being built or checked. The newness check also measures the distance between every pair of tasks, so two
          tasks in one cell must still behave differently.
        </p>
        <div className="scroll" style={{ marginTop: 12 }}>
          <table className="tbl vmap">
            <thead>
              <tr>
                <th scope="col">Part of click</th>
                {D.kinds.map(k => (
                  <th scope="col" key={k}>
                    {k}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {D.parts.map(p => (
                <tr key={p}>
                  <th scope="row">{p}</th>
                  {D.kinds.map(k => (
                    <td key={k}>
                      {D.tasks
                        .filter(t => t.part === p && t.kind === k && t.st !== "rejected")
                        .map(t => (
                          <Link key={t.id} className={"chip " + t.st} to={taskPath(t)}>
                            {t.id}
                          </Link>
                        ))}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <NextLink to="/checks" title="Checks" line="How every task is proven" />
      <DataNote />
    </section>
  );
}
