/* Plain helpers: numbers, task status and the eight checks. Pages pass in the run data (D). */

export const money = n => "$" + Number(n).toFixed(2);
export const avg = a => a.reduce((x, y) => x + Number(y), 0) / a.length;
export const mins = hm => {
  const p = String(hm || "0:0").split(":").map(Number);
  return (p[0] || 0) * 60 + (p[1] || 0);
};
export const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
export const short = check => check.name.replace(/ check$/, "");
// Who made the tasks and the manual fixes (edits after a task docked), from run.json; an older file has neither.
export const made = D => D.provenance || { manual_fixes: [], hand_built: [], pipeline_made: null };
export const madeNote = P => [P.pipeline_made ? plural(P.pipeline_made, "pipeline-made task") : "",
  P.hand_built.length ? `${P.hand_built.length} hand-built` : ""].filter(Boolean).join("; ");
export const total = (D, col) => D.stages.reduce((s, r) => s + Number(r[col]), 0);
export const latest = D => (D.feed[0] || [D.run.now || "00:00"])[0];
export const byTime = (a, b) => mins(b.time) - mins(a.time);
export const taskPath = t => "/tasks/" + encodeURIComponent(t.id);

/* status: [word on screen, icon, hover text] */
export const STATUS = {
  ready: ["Ready", "p", "Passed all eight checks and saved as a Harbor task"],
  checking: ["Being checked", "r", "Built, and now going through the checks"],
  building: ["Being built", "w", "The reference solution and the tests are still being written"],
  rejected: ["Rejected", "f", "Failed a check twice after repair; the reason is shown"]
};
export const WORD = { p: "passed", r: "running", f: "failed", w: "waiting" };

/* One letter per check: p passed, r running, f failed, w waiting. */
export function states(D, t) {
  if (Array.isArray(t.marks)) return D.checks.map((c, i) => t.marks[i] || "w");
  return D.checks.map((c, i) =>
    t.st === "ready" ? "p" : t.st === "building" ? "w" : i < t.at ? "p" : i > t.at ? "w" : t.st === "rejected" ? "f" : "r"
  );
}

const featureCount = t => t.req.filter(r => r[0] === "f").length;

/* What each passed check found, in words. */
export function values(t) {
  const f = featureCount(t);
  const n = t.req.length;
  const real = Array.isArray(t.vals) ? t.vals : [];
  return [
    "No errors",
    "Scored 0.0",
    "Passed",
    `${f} feature, ${n - f} guard`,
    t.m ? `${t.m[0]} of ${t.m[1]} caught` : "Passed",
    t.sab ? `${t.sab} of ${t.sab} caught` : "Passed",
    `${n} of ${n} rules traced`,
    t.dist ? `Distance ${Number(t.dist).toFixed(2)}` : "Passed"
  ].map((v, i) => real[i] || v);
}

export function cellText(D, t, i) {
  const s = states(D, t)[i];
  return s === "p" ? values(t)[i] : s === "w" ? "Waiting" : t.now;
}

/* Short values for the big table on the Checks page. */
export function mark(t, i, s) {
  if (s === "w") return "–";
  if (s === "r") return "running";
  if (s === "f") return "failed";
  const n = t.req.length;
  return [
    "ok",
    "0.0",
    "1.0 ×3",
    n + " sorted",
    t.m ? Math.round((100 * t.m[0]) / t.m[1]) + "%" : "ok",
    t.sab ? t.sab + "/" + t.sab : "ok",
    n + "/" + n,
    t.dist ? Number(t.dist).toFixed(2) : "ok"
  ][i];
}

/* The difficulty agent tests measured (Tugboat labels it with tugboat.toml's [trials] thresholds). */
export function difficulty(t) {
  if (t.diff) return t.diff[0].toUpperCase() + t.diff.slice(1);
  if (!t.tr) return "Not measured yet";
  return "Mean reward " + avg(t.tr.filter(x => x != null)).toFixed(2);
}

export function counts(D) {
  const c = { ready: 0, checking: 0, building: 0, rejected: 0 };
  D.tasks.forEach(t => {
    if (t.st in c) c[t.st]++;
  });
  // Seeds the pipeline turned down never dock, so they are counted from the runs' reports: each seed's latest outcome.
  const last = {};
  (D.pipeline || []).forEach(r => { last[r.seed] = r.status; });
  c.rejected += Object.values(last).filter(s => s === "rejected").length;
  return c;
}

/* One plain sentence about where a task is. */
export function sentence(D, t) {
  if (t.st === "ready") return "Passed all eight checks.";
  if (t.st === "building") return t.now + ".";
  const name = D.checks[t.at].name;
  return t.st === "rejected" ? `Stopped at the ${name.toLowerCase()}: ${t.now}.` : `${name}: ${t.now}.`;
}

/* Checks pasted run data before the app uses it; throws a plain message. */
const isNum = v => typeof v === "number" && isFinite(v);
export function checkData(o, D) {
  if (!o || typeof o !== "object" || !Array.isArray(o.tasks) || !o.tasks.length) throw new Error("it needs a tasks list");
  for (const t of o.tasks) {
    if (!t || typeof t.id !== "string" || typeof t.title !== "string" || !STATUS[t.st])
      throw new Error("each task needs an id, a title and a status (st)");
    const name = "task " + t.id;
    if (!Array.isArray(t.req) || !t.req.every(r => Array.isArray(r) && (r[0] === "f" || r[0] === "g") && typeof r[1] === "string"))
      throw new Error(name + ' needs req, a list of ["f" or "g", text]');
    if ((t.st === "checking" || t.st === "rejected") && !(Number.isInteger(t.at) && t.at >= 0 && t.at < D.checks.length))
      throw new Error(name + " needs at, a check number from 0 to 7");
    if (t.tr != null && !(Array.isArray(t.tr) && t.tr.length === D.configs.length && t.tr.every(isNum)))
      throw new Error(`${name} needs tr to be ${D.configs.length} numbers`);
    if (t.m != null && !(Array.isArray(t.m) && t.m.length === 2 && t.m.every(isNum)))
      throw new Error(name + " needs m to be two numbers");
    if (t.files != null && !(Array.isArray(t.files) && t.files.every(f => Array.isArray(f))))
      throw new Error(name + " needs files to be a list of [path, added, removed]");
  }
  for (const k of ["feed", "stages", "misses", "models"])
    if (o[k] != null && !(Array.isArray(o[k]) && o[k].every(r => Array.isArray(r)))) throw new Error(k + " must be a list of rows");
}
