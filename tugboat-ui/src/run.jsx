import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import SAMPLE from "./data.js";

/* The run every page reads: the sample data, then the dashboard's replay, or data someone pasted in. */
const RunContext = createContext(null);
export const useRun = () => useContext(RunContext);

export function RunProvider({ children }) {
  const [data, setData] = useState(() => structuredClone(SAMPLE));
  const [mode, setMode] = useState("sample"); // sample | playing | played | own
  const timer = useRef(0);

  useEffect(() => () => clearTimeout(timer.current), []);

  // Replays the recorded events: each one moves a task forward and adds a line to the activity feed.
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
    setData(d => {
      const next = { ...d, run: { ...d.run, ...(o.run || {}) }, feed: o.feed || [] };
      for (const k of ["tasks", "stages", "misses", "broke", "models"]) if (o[k] != null) next[k] = o[k];
      return next;
    });
    setMode("own");
  }, []);

  return <RunContext.Provider value={{ data, mode, play, loadOwn }}>{children}</RunContext.Provider>;
}
