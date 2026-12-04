import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import SAMPLE from "./data.js";

/* The run every page reads.
   live:   Tugboat's real run data from its local server (tugboat ui, or tugboat serve), kept up to date
           from the run log's event stream
   sample: the built-in sample run, which the dashboard can replay; used when no server answers
   own:    data someone pasted in on the dashboard */
const RunContext = createContext(null);
export const useRun = () => useContext(RunContext);

/* Merge a run export into the page data. Descriptive parts (checks, parts, kinds, glossary) stay. */
function merge(d, o) {
  const next = { ...d, run: { ...d.run, ...(o.run || {}) }, feed: o.feed || [] };
  for (const k of ["tasks", "stages", "misses", "broke", "models", "source"]) if (o[k] != null) next[k] = o[k];
  return next;
}

export function RunProvider({ children }) {
  const [data, setData] = useState(() => structuredClone(SAMPLE));
  const [mode, setMode] = useState("sample"); // live | sample | playing | played | own
  const [live, setLive] = useState(false); // whether Tugboat's server answered
  const timer = useRef(0);
  const modeRef = useRef(mode);
  modeRef.current = mode;

  // Fetch the real run; returns true if the server answered with data.
  const fetchLive = useCallback(async () => {
    try {
      const r = await fetch("/api/run", { cache: "no-store" });
      if (!r.ok) return false;
      const o = await r.json();
      if (!Array.isArray(o.tasks)) return false;
      setLive(true);
      if (modeRef.current === "live" || modeRef.current === "sample") {
        setData(merge(structuredClone(SAMPLE), o));
        setMode("live");
      }
      return true;
    } catch {
      return false;
    }
  }, []);

  // On load: try the live data, then follow the run log so pages update as Tugboat works.
  useEffect(() => {
    let source;
    let pending = 0;
    fetchLive().then(ok => {
      if (!ok || typeof EventSource === "undefined") return;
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

  const showSample = useCallback(() => {
    clearTimeout(timer.current);
    setData(structuredClone(SAMPLE));
    setMode("sample");
  }, []);

  const showLive = useCallback(() => {
    clearTimeout(timer.current);
    setMode("live");
    fetchLive();
  }, [fetchLive]);

  // Replays the recorded sample events: each one moves a task forward and adds a line to the feed.
  const play = useCallback(() => {
    if (mode !== "sample") return;
    setMode("playing");
    let i = 0;
    const step = () => {
      const e = SAMPLE.events[i++];
      if (!e) {
        setMode("played");
        return;
      }
      setData(d => ({
        ...d,
        tasks: d.tasks.map(t => (t.id === e[1] ? { ...t, ...e[2] } : t)),
        feed: [[e[0], e[1], e[2].st === "ready" ? "ready" : "run", e[3]], ...d.feed]
      }));
      timer.current = setTimeout(step, 1200);
    };
    timer.current = setTimeout(step, 500);
  }, [mode]);

  const loadOwn = useCallback(o => {
    clearTimeout(timer.current);
    setData(d => merge(d, o));
    setMode("own");
  }, []);

  return (
    <RunContext.Provider value={{ data, mode, live, play, loadOwn, showSample, showLive }}>{children}</RunContext.Provider>
  );
}
