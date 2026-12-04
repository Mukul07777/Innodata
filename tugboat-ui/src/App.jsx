import { Component, useEffect, useRef } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { RunProvider } from "./run.jsx";
import Home from "./pages/Home.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Tasks from "./pages/Tasks.jsx";
import TaskDetail from "./pages/TaskDetail.jsx";
import Checks from "./pages/Checks.jsx";
import AgentTests from "./pages/AgentTests.jsx";
import Costs from "./pages/Costs.jsx";
import HowItWorks from "./pages/HowItWorks.jsx";

const PAGES = [
  ["/dashboard", "Dashboard"],
  ["/tasks", "Tasks"],
  ["/checks", "Checks"],
  ["/agent-tests", "Agent tests"],
  ["/costs", "Costs"],
  ["/how-it-works", "How it works"]
];

function Logo() {
  return (
    <svg viewBox="0 0 40 26" width="40" height="26" aria-hidden="true">
      <path d="M2 15h29l-4 8H7z" fill="#d13f14" />
      <path d="M4 20h25l-2 3H7z" fill="#0e2430" />
      <rect x="12" y="8" width="14" height="7" rx="1" fill="#0e2430" />
      <rect x="16" y="3" width="9" height="5" rx="1" fill="#0e2430" />
      <rect x="6" y="5" width="4" height="10" fill="#ffc21a" />
      <rect x="6" y="5" width="4" height="2" fill="#0e2430" />
      <rect x="31" y="13" width="5" height="9" rx="1.5" fill="#0e2430" />
    </svg>
  );
}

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
        <h1>This page could not be drawn</h1>
        <p className="sub">
          The loaded data does not fit this page ({String(this.state.error.message || this.state.error)}). Reload the
          page to go back to the sample data.
        </p>
      </section>
    );
  }
}

function NotFound() {
  return (
    <section className="wrap page">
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
  const first = useRef(true);

  // New page: start at the top and move focus to it, so keyboard and screen reader users land on the new content.
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    window.scrollTo(0, 0);
    view.current?.focus({ preventScroll: true });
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
      <header className="top">
        <div className="wrap">
          <Link className="logo" to="/" aria-label="Tugboat home">
            <Logo />
            Tugboat
          </Link>
          <nav className="nav" aria-label="Pages">
            {PAGES.map(([to, label]) => (
              <NavLink key={to} to={to}>
                {label}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      <main id="view" tabIndex={-1} ref={view}>
        <PageGuard key={pathname}>
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/dashboard" element={<Dashboard />} />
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
        <div className="wrap fgrid">
          <div>
            <Link className="logo" to="/">
              Tugboat
            </Link>
            <p style={{ marginTop: 10 }}>
              Fresh, proven coding tasks for AI agents, made from real feature requests. Built for the Innodata AI
              Hackathon 2026, Track 1: Coding Task Factory.
            </p>
            <p style={{ marginTop: 10 }}>
              This version shows sample data. The plan, research and progress notes are in the tugboat-docs folder.
            </p>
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
