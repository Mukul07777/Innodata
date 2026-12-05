import { Component, useEffect, useRef, useState } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { RunProvider, useRun } from "./run.jsx";
import PixelScene from "./PixelScene.jsx";
import { PixelTug, sourceText } from "./ui.jsx";
import Home from "./pages/Home.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Tasks from "./pages/Tasks.jsx";
import TaskDetail from "./pages/TaskDetail.jsx";
import Checks from "./pages/Checks.jsx";
import AgentTests from "./pages/AgentTests.jsx";
import Costs from "./pages/Costs.jsx";
import Review from "./pages/Review.jsx";
import HowItWorks from "./pages/HowItWorks.jsx";

const PAGES = [
  ["/dashboard", "Dashboard"],
  ["/review", "Your review"],
  ["/tasks", "Tasks"],
  ["/checks", "Checks"],
  ["/agent-tests", "Agent tests"],
  ["/costs", "Costs"],
  ["/how-it-works", "How it works"]
];

/* If loaded data does not fit a page, show a plain message instead of a blank screen. */
class PageGuard extends Component {
  state = { error: null };
  static getDerivedStateFromError(error) {
    return { error };
  }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <section className="wrap page">
        <p className="kicker">Something went wrong</p>
        <h1>This page could not be drawn</h1>
        <p className="sub">
          The loaded data does not fit this page ({String(this.state.error.message || this.state.error)}). Reload the
          page to go back to Tugboat's own run data.
        </p>
      </section>
    );
  }
}

function NotFound() {
  return (
    <section className="wrap page">
      <p className="kicker">Page not found</p>
      <h1>There is no page here</h1>
      <p className="sub">
        <Link to="/">Go to the home page</Link> or pick a page from the menu.
      </p>
    </section>
  );
}

export default function App() {
  const { pathname } = useLocation();
  const view = useRef(null);
  const head = useRef(null);
  const footIn = useRef(null);
  const first = useRef(true);
  const [stuck, setStuck] = useState(false);
  const home = pathname === "/";

  // New page: start at the top and move focus to it, so keyboard and screen reader users land on the new content.
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    window.scrollTo(0, 0);
    view.current?.focus({ preventScroll: true });
  }, [pathname]);

  // Once the picture at the top has scrolled away, the menu stays at the top of the window as a cream bar.
  useEffect(() => {
    setStuck(false);
    const end = document.querySelector("[data-top-end]");
    if (!end) return;
    const io = new IntersectionObserver(([e]) => setStuck(!e.isIntersecting && e.boundingClientRect.top < 0));
    io.observe(end);
    return () => io.disconnect();
  }, [pathname]);

  const skip = e => {
    e.preventDefault();
    view.current?.focus();
  };

  return (
    <RunProvider>
      <a className="skip" href="#view" onClick={skip}>
        Skip to content
      </a>
      <header className={"top" + (stuck ? " stuck" : "")} ref={head}>
        <div className="wrap">
          <Link className="logo" to="/" aria-label="Tugboat home">
            <PixelTug />
            Tugboat
          </Link>
          <nav className="nav" aria-label="Pages">
            {PAGES.map(([to, label]) => (
              <NavLink key={to} to={to}>
                {label}
                {to === "/review" && <Badge />}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      {!home && (
        <div className="band-top">
          <PixelScene kind="band" safeRef={head} />
          <div data-top-end aria-hidden="true" />
        </div>
      )}
      <main id="view" tabIndex={-1} ref={view}>
        <PageGuard key={pathname}>
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/review" element={<Review />} />
            <Route path="/tasks" element={<Tasks />} />
            <Route path="/tasks/:id" element={<TaskDetail />} />
            <Route path="/checks" element={<Checks />} />
            <Route path="/agent-tests" element={<AgentTests />} />
            <Route path="/costs" element={<Costs />} />
            <Route path="/how-it-works" element={<HowItWorks />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </PageGuard>
      </main>
      <footer className="foot">
        <PixelScene kind="footer" safeRef={footIn} />
        <div className="wrap fgrid" ref={footIn}>
          <div>
            <Link className="logo" to="/">
              <PixelTug />
              Tugboat
            </Link>
            <p>
              Fresh, proven coding tasks for AI agents, made from real feature requests. Built for the Innodata AI
              Hackathon 2026, Track 1: Coding Task Factory.
            </p>
            <FootData />
          </div>
          <nav aria-label="Footer">
            <Link to="/">Home</Link>
            {PAGES.map(([to, label]) => (
              <Link key={to} to={to}>
                {label}
              </Link>
            ))}
          </nav>
        </div>
      </footer>
    </RunProvider>
  );
}

function Badge() {
  const { reviews } = useRun();
  const n = reviews.items.filter(i => !i.decision).length;
  return n ? <span className="badge" aria-label={`${n} waiting`}>{n}</span> : null;
}

function FootData() {
  const { mode, data } = useRun();
  return (
    <p>
      {sourceText(mode, data)} The plan, research and progress notes are in the tugboat-docs folder.
    </p>
  );
}
