import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import copy from "./copy.js";

/* The run every page reads. There is no made-up data: every task, number and log line comes from
   what Tugboat wrote.
   live:    the run data from Tugboat's local server (tugboat ui, or tugboat serve), kept up to date
            from the run log's event stream
   export:  the last export (run.json, written by `tugboat export`), when no server answers
   own:     data someone pasted in on the dashboard
   none:    no run data yet
   playing: the dashboard is replaying the run log's lines in the order they were written */
const RunContext = createContext(null);
export const useRun = () => useContext(RunContext);

const EMPTY = {
  run: { repo: "", release: "", commit: "", started: "--:--", now: "--:--", elapsed: "", budget: 0, target: 0, ideas: 0, workers: 0, dropped: [] },
  tasks: [],
  feed: [],
  stages: [],
  misses: [],
  broke: 0,
  pipeline: [],
  configs: [],
  models: [],
  parts: [],
  settings: {},
  reviews: [],
  source: null
};

/* Run data in the shape every page reads: the export, with the words that describe the checks,
   stations and terms filled in from its settings. */
export function shape(o) {
  const d = { ...EMPTY, ...o, run: { ...EMPTY.run, ...(o.run || {}) } };
  return { ...d, ...copy(d.settings) };
}

async function getJson(url) {
  try {
    const r = await fetch(url, { cache: "no-store" });
    if (!r.ok) return null;
    const o = await r.json();
    return Array.isArray(o.tasks) ? o : null;
  } catch {
    return null;
  }
}

export function RunProvider({ children }) {
  const [data, setData] = useState(() => shape({}));
  const [mode, setMode] = useState("none"); // live | export | own | none | playing
  const [live, setLive] = useState(false); // whether Tugboat's server answered
  const timer = useRef(0);
  const modeRef = useRef(mode);
  const before = useRef("none"); // the mode a replay returns to
  modeRef.current = mode;

  // The live run; returns true if the server answered with data.
  const fetchLive = useCallback(async () => {
    const o = await getJson("/api/run");
    if (!o) return false;
    setLive(true);
    if (["live", "export", "none"].includes(modeRef.current)) {
      setData(shape(o));
      setMode("live");
    }
    return true;
  }, []);

  // On load: the live data, else the last export; then follow the run log so pages update as Tugboat works.
  useEffect(() => {
    let source;
    let pending = 0;
    fetchLive().then(async ok => {
      if (!ok) {
        const o = await getJson(import.meta.env.BASE_URL + "run.json");
        if (o && modeRef.current === "none") {
          setData(shape(o));
          setMode("export");
        }
        return;
      }
      if (typeof EventSource === "undefined") return;
      source = new EventSource("/api/events");
      source.onmessage = () => {
        clearTimeout(pending);
        pending = setTimeout(() => modeRef.current === "live" && fetchLive(), 400);
      };
      source.onerror = () => {}; // the browser retries by itself
    });
    return () => {
      clearTimeout(pending);
      clearTimeout(timer.current);
      if (source) source.close();
    };
  }, [fetchLive]);

  const showLive = useCallback(() => {
    clearTimeout(timer.current);
    setMode("live");
    fetchLive();
  }, [fetchLive]);

  // Replays the run log: its lines appear again one by one, oldest first, as they were written.
  const play = useCallback(() => {
    if (mode === "playing" || !data.feed.length) return;
    const lines = [...data.feed].reverse();
    before.current = mode;
    setMode("playing");
    setData(d => ({ ...d, feed: [] }));
    let i = 0;
    const step = () => {
      const e = lines[i++];
      if (!e) {
        setMode(before.current);
        return;
      }
      setData(d => ({ ...d, feed: [e, ...d.feed] }));
      timer.current = setTimeout(step, 700);
    };
    timer.current = setTimeout(step, 400);
  }, [mode, data.feed]);

  // Reviews waiting for a person. With a server they are polled; without one they come from the run data (read-only).
  const [rv, setRv] = useState({ items: null, running: false });
  const refreshReviews = useCallback(async () => {
    try {
      const r = await fetch("/api/reviews", { cache: "no-store" });
      if (!r.ok) return;
      const o = await r.json();
      if (Array.isArray(o.items)) setRv({ items: o.items, running: !!o.running });
    } catch {
      /* no server: keep what we have */
    }
  }, []);
  useEffect(() => {
    if (!live) return;
    refreshReviews();
    const t = setInterval(refreshReviews, 5000);
    return () => clearInterval(t);
  }, [live, refreshReviews]);
  const reviews = {
    server: live,
    items: live && rv.items ? rv.items : Array.isArray(data.reviews) ? data.reviews : [],
    running: live && rv.running,
    refresh: refreshReviews
  };

  const loadOwn = useCallback(o => {
    clearTimeout(timer.current);
    setData(shape(o));
    setMode("own");
  }, []);

  return <RunContext.Provider value={{ data, mode, live, play, loadOwn, showLive, reviews }}>{children}</RunContext.Provider>;
}
