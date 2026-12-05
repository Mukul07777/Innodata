import { useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useRun } from "./run.jsx";
import { STATUS, states } from "./lib.js";

export function useTitle(title) {
  useEffect(() => {
    document.title = title;
  }, [title]);
}

const LINE = { fill: "none", stroke: "currentColor", strokeLinecap: "round", strokeLinejoin: "round" };

/* Status icons, so status is never shown by colour alone. */
export function Icon({ k }) {
  if (k === "p")
    return (
      <svg viewBox="0 0 16 16" aria-hidden="true">
        <path d="M3 8.6l3.2 3.1L13 4.9" {...LINE} strokeWidth="2.4" />
      </svg>
    );
  if (k === "f")
    return (
      <svg viewBox="0 0 16 16" aria-hidden="true">
        <path d="M4.6 4.6l6.8 6.8M11.4 4.6l-6.8 6.8" {...LINE} strokeWidth="2.4" />
      </svg>
    );
  if (k === "r")
    return (
      <svg viewBox="0 0 16 16" aria-hidden="true">
        <circle cx="8" cy="8" r="5.6" {...LINE} strokeWidth="2" />
        <path d="M8 4.9V8l2.1 1.5" {...LINE} strokeWidth="2" />
      </svg>
    );
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true">
      <circle cx="8" cy="8" r="5.6" {...LINE} strokeWidth="2" strokeDasharray="2.3 2.3" />
    </svg>
  );
}

const W = { fill: "none", stroke: "#fff", strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round" };
const STATIONS = [
  <path {...W} d="M3 6.5l6-2.5 6 2.5 6-2.5v13.5l-6 2.5-6-2.5-6 2.5zM9 4v13.5M15 6.5V20" />,
  <>
    <circle {...W} cx="10.5" cy="10.5" r="6" />
    <path {...W} d="M15 15l5.5 5.5" />
  </>,
  <path {...W} d="M6 3h9l4 4v14H6zM14 3v5h5M9 12.5h7M9 16.5h5" />,
  <path {...W} d="M8.5 7L3.5 12l5 5M15.5 7l5 5-5 5M13.5 5l-3 14" />,
  <path {...W} d="M4 6.5l1.8 1.8L9 5M12 7h8M4 12.5l1.8 1.8L9 11M12 13h8M4 19h5M12 19h8" />,
  <path {...W} d="M3.5 7.5L12 3l8.5 4.5v9L12 21l-8.5-4.5zM3.5 7.5L12 12l8.5-4.5M12 12v9" />,
  <>
    <path {...W} d="M5 20.5h14M8.5 20.5l1.6-10.5h3.8l1.6 10.5M9.4 15.5h5.2M12 10V6.2" />
    <circle {...W} cx="12" cy="4.4" r="1.7" />
  </>,
  <>
    <circle {...W} cx="12" cy="5" r="2" />
    <path {...W} d="M12 7v14M5 13.5a7 7 0 0 0 14 0M8.5 10.5h7" />
  </>
];

/* Map, search, document, code, checklist, box, buoy, anchor: one per station. */
export function StationIcon({ i }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      {STATIONS[i] || STATIONS[0]}
    </svg>
  );
}

/* The logo: the tug and its task, as a 12 by 8 pixel picture. */
const TUG_ICON = ["....m.......", "...bbb......", "..wyyw.UUUU.", "k.wwww.CCCC.", "k.wwww.CCCC.", "ooooooofGGGG", "rrrrrrrfgggg", ".ddddd...gg."];
const ICON_COLOUR = { m: "#8f86a8", b: "#3a3352", w: "#efe3d0", y: "#ffd36b", U: "#ffd37a", C: "#f2b33d", k: "#1b1530", o: "#f2733f", f: "#15101f", G: "#4a4466", r: "#d9472b", g: "#2c2645", d: "#a8321f" };
const ICON_CELLS = TUG_ICON.flatMap((row, y) => [...row].map((ch, x) => ICON_COLOUR[ch] && <rect key={x + "-" + y} x={x} y={y} width="1" height="1" fill={ICON_COLOUR[ch]} />).filter(Boolean));

export function PixelTug() {
  return (
    <svg className="ptug" viewBox="0 0 12 8" width="36" height="24" shapeRendering="crispEdges" aria-hidden="true">
      {ICON_CELLS}
    </svg>
  );
}

export function ArrowLeft() {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
      <path d="M10 3L5 8l5 5" {...LINE} strokeWidth="2.2" />
    </svg>
  );
}

export function Pill({ t }) {
  const s = STATUS[t.st] || STATUS.building;
  return (
    <span className={"pill " + t.st} title={s[2]}>
      <Icon k={s[1]} />
      {s[0]}
    </span>
  );
}

export function Dots({ D, t }) {
  const s = states(D, t);
  const n = s.filter(x => x === "p").length;
  return (
    <span className="dots" role="img" aria-label={`${n} of ${s.length} checks passed`}>
      {s.map((x, i) => (
        <i key={i} className={x} />
      ))}
    </span>
  );
}

export function IssueLink({ t }) {
  const { data } = useRun();
  if (!t.issue) return "Capability idea";
  const n = Number(t.issue);
  const repo = (data.settings && data.settings.repo_url) || "";
  return repo ? <a href={`${repo.replace(/\/$/, "")}/issues/${n}`}>#{n}</a> : `#${n}`;
}

export function Bar({ label, value, max, text, low }) {
  const pct = Math.max(0, Math.min(100, (Number(value) / (Number(max) || 1)) * 100));
  return (
    <div className={"bar" + (low ? " low" : "")}>
      <span className="l">{label}</span>
      <span className="t">
        <i style={{ width: pct.toFixed(1) + "%" }} />
      </span>
      <span className="v">{text}</span>
    </div>
  );
}

export function Fig({ big, label, note, hot }) {
  return (
    <div className={"fc" + (hot ? " key" : "")}>
      <b>{big}</b>
      <span>{label}</span>
      <em>{note}</em>
    </div>
  );
}

/* The link at the foot of each page, so a first-time visitor can walk the app in order. */
export function NextLink({ to, kicker = "Next page", title, line }) {
  return (
    <Link className="next" to={to}>
      <span>
        <small>{kicker}</small>
        <b>{title}</b>
        {line && <em>{line}</em>}
      </span>
      <svg viewBox="0 0 16 16" aria-hidden="true">
        <path d="M6 3l5 5-5 5" {...LINE} strokeWidth="2.2" />
      </svg>
    </Link>
  );
}

/* Where the data on screen comes from, in words. */
export function sourceText(mode, data) {
  const made = data && data.source && data.source.made_at ? ` made at ${data.source.made_at.replace("T", " ")}` : "";
  return {
    own: "Your data, kept in this page until you reload.",
    live: "Live data from Tugboat's run log and evidence files.",
    playing: "Replaying the run log's lines in the order Tugboat wrote them.",
    export: `Tugboat's last export of its run log and evidence files (run.json${made}).`,
    none: "No run data yet: run `tugboat ui`, or `tugboat export` to write run.json."
  }[mode];
}

export function DataNote({ children }) {
  const { mode, data } = useRun();
  return (
    <p className="note">
      {sourceText(mode, data)}
      {children ? " " : ""}
      {children}
    </p>
  );
}

/* A word with a dotted underline and a small plain-words popover (click, tap, Enter or Space; Escape closes). */
export function Explain({ term, children }) {
  const { data } = useRun();
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  const id = useId();
  const text = data.explain && (data.explain[term] || data.explain[String(term).toLowerCase()]);
  useEffect(() => {
    if (!open) return;
    const away = e => box.current && !box.current.contains(e.target) && setOpen(false);
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);
  if (!text) return children;
  return (
    <span className="expl" ref={box} onKeyDown={e => e.key === "Escape" && setOpen(false)}>
      <button type="button" className="expl-b" aria-expanded={open} aria-controls={id} onClick={() => setOpen(o => !o)}>
        {children}
      </button>
      {open && (
        <span className="expl-p" id={id} role="note">
          {text}
        </span>
      )}
    </span>
  );
}
