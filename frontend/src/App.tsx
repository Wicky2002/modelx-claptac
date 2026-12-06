import { lazy, Suspense, useEffect, useState } from "react";
import { ReplayBanner } from "./components/Information";
import { LiveBanner } from "./components/LiveRiver";
import { token, usePoll, type Approval } from "./api";
import { Icon, type IconName } from "./components/Icon";
import { VIEWS, viewAs, viewFor, type RoleView } from "./roles";
import { BriefingPage } from "./pages/views/Briefing";
import { FieldPage } from "./pages/views/Field";
import { FieldReportsPage } from "./pages/views/FieldReports";
import { OperationsPage } from "./pages/views/Operations";
import { SituationPage } from "./pages/views/Situation";
import "./looks.css";
import { AgentsPage } from "./pages/Agents";
import { AlertsPage } from "./pages/Alerts";
import { ApprovalsPage } from "./pages/Approvals";
import { AskPage } from "./pages/Ask";
import { AuditPage } from "./pages/Audit";
import { BenchmarksPage } from "./pages/Benchmarks";
import { ModelReviewPage } from "./pages/review/ModelReview";
import { DataPage } from "./pages/Data";
import { DecisionsPage } from "./pages/Decisions";
import { EvaluationsPage } from "./pages/Evaluations";
import { GraphPage } from "./pages/Graph";
import { GuardrailsPage } from "./pages/Guardrails";
import { IntelligencePage } from "./pages/Intelligence";
import { LLMSettingsPage } from "./pages/LLMSettings";
import { MetricsPage } from "./pages/Metrics";
import { MissionsPage } from "./pages/Missions";
import { IncidentsPage } from "./pages/Incidents";
import "./pages/operations.css";
import { OverviewPage } from "./pages/Overview";
import { Playground } from "./pages/Playground";
import { PracticePage } from "./pages/Practice";
import { RunDetail } from "./pages/RunDetail";
import { Runs } from "./pages/Runs";
import { TimelinePage } from "./pages/Timeline";

// The map pulls in a map engine; load it only when someone opens it.
const MapPage = lazy(() => import("./pages/MapView").then((m) => ({ default: m.MapPage })));

interface Item { path: string; label: string; icon: IconName; title: string }

// The full console, for admins, the incident commander and technical staff.
const OPERATIONS: Item[] = [
  { path: "overview", label: "Overview", icon: "overview", title: "Situation now" },
  { path: "incidents", label: "Incidents", icon: "incident", title: "Incident assessment and response gaps" },
  { path: "map", label: "Map", icon: "map", title: "Situation map" },
  { path: "decisions", label: "Decisions", icon: "decision", title: "Decisions waiting for you" },
  { path: "field-reports", label: "Field reports", icon: "camera", title: "Reports and photos from the field" },
  { path: "alerts", label: "Alerts and reports", icon: "alert", title: "Public alerts and situation reports" },
  { path: "missions", label: "Teams and missions", icon: "team", title: "Teams and missions" },
  { path: "ask", label: "Ask ATLAS", icon: "ask", title: "Ask ATLAS" },
  { path: "practice", label: "Practice drills", icon: "drill", title: "Practice with real past disasters" },
];

// For the people building and checking the system.
const TECHNICAL: Item[] = [
  { path: "runs", label: "Runs and traces", icon: "tech", title: "Runs: every incident, step by step" },
  { path: "timeline", label: "Event timeline", icon: "clock", title: "Every message between agents" },
  { path: "graph", label: "Agent graph", icon: "tech", title: "How the agents talk to each other" },
  { path: "agents", label: "Agents", icon: "tech", title: "The agents: what each does, pause and resume" },
  { path: "intelligence", label: "Intelligence (advanced)", icon: "ask", title: "AI advice with evidence" },
  { path: "evaluations", label: "Evaluations", icon: "check", title: "Automatic quality and safety checks" },
  { path: "benchmarks", label: "Benchmarks", icon: "tech", title: "Ten repeatable test exercises" },
  { path: "playground", label: "Playground", icon: "drill", title: "Replays, what-if and red team" },
  { path: "metrics", label: "Metrics", icon: "overview", title: "Speed, autonomy and cost" },
  { path: "guardrails", label: "Safety rules", icon: "shield", title: "What each agent may and may not do" },
  { path: "approvals", label: "Approvals (advanced)", icon: "decision", title: "Approvals with editable details" },
  { path: "audit", label: "Audit log", icon: "report", title: "Who changed what, and when" },
  { path: "data", label: "Data & history", icon: "wave", title: "Where the data comes from" },
  { path: "model-review", label: "Model review", icon: "eye", title: "Model metrics, drift and promotion history" },
  { path: "llm-settings", label: "AI model settings", icon: "settings", title: "Which AI model ATLAS may use" },
];

const ROLE_PAGES: Item[] = Object.values(VIEWS).flatMap((v) => v.nav);

function useHash(): [string[], (h: string) => void] {
  const parse = () => window.location.hash.replace(/^#\/?/, "").split("?")[0].split("/").filter(Boolean).map(decodeURIComponent);
  const [parts, setParts] = useState<string[]>(parse());
  useEffect(() => {
    const on = () => setParts(parse());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return [parts, (h) => (window.location.hash = h)];
}

function remember(key: string, fallback: boolean): [boolean, (v: boolean) => void] {
  const [v, setV] = useState(() => { try { const s = localStorage.getItem(key); return s == null ? fallback : s === "1"; } catch { return fallback; } });
  return [v, (next) => { setV(next); try { localStorage.setItem(key, next ? "1" : "0"); } catch { /* private window */ } }];
}

function SignIn() {
  const me = usePoll<{ name: string; role: string; dev_mode: boolean }>("/am/v1/me", 15000);
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState(token.get());
  if (me.data?.dev_mode && !open) return <div className="who">Open demo mode · <a onClick={() => setOpen(true)}>Sign in</a></div>;
  return (
    <div className="who">
      {me.data && !me.data.dev_mode && <div>Signed in: <b>{me.data.name}</b> ({me.data.role})</div>}
      {(open || !me.data || !me.data.dev_mode) && (
        <form onSubmit={(e) => { e.preventDefault(); token.set(value.trim()); setOpen(false); window.location.reload(); }} className="row">
          <input type="password" placeholder="Access code" value={value} onChange={(e) => setValue(e.target.value)} style={{ width: 120 }} />
          <button className="btn">OK</button>
        </form>
      )}
    </div>
  );
}

interface Me { name: string; role: string; dev_mode: boolean; permissions: string[] }

/* In open demo mode everyone is an admin; this picks whose view to show. It changes the view only. */
function ViewAs({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <label className="role-card">
      <span>View as</span>
      <select value={value} onChange={(e) => onChange(e.target.value)} aria-label="Show the console as this person sees it">
        <option value="">Full console (admin)</option>
        {Object.values(VIEWS).map((v) => <option key={v.role} value={v.role}>{v.label}</option>)}
      </select>
    </label>
  );
}

export function App() {
  const [parts, go] = useHash();
  const me = usePoll<Me>("/am/v1/me", 15000);
  const [preview, setPreviewState] = useState(viewAs.get());
  const setPreview = (role: string) => { viewAs.set(role); setPreviewState(role); go(`#/${viewFor(role)?.home ?? "overview"}`); };
  const view: RoleView | null = viewFor(me.data?.dev_mode ? preview : me.data?.role);
  const look = view?.look ?? "full";
  const page = parts[0] ?? view?.home ?? "overview";
  const pending = usePoll<Approval[]>(view && !view.nav.some((n) => n.path === "decisions") ? null : "/approvals", 3000);
  const health = usePoll<{ status: string }>("/health", 5000);
  const [techOpen, setTechOpen] = remember("atlas-tech-open", false);
  const isTech = !view && TECHNICAL.some((i) => i.path === page);
  const allowed = view ? view.nav.some((n) => n.path === page) : true;
  const item = [...(view?.nav ?? []), ...OPERATIONS, ...TECHNICAL, ...ROLE_PAGES].find((i) => i.path === page);
  const who = me.data ? (me.data.dev_mode ? `${view?.label ?? "Admin"} (demo)` : `${me.data.name}, ${view?.label ?? me.data.role}`) : "";

  // A shaped view only shows its own pages; an old link to another page lands on its home.
  useEffect(() => { if (view && !allowed) go(`#/${view.home}`); }, [view?.role, allowed]); // eslint-disable-line react-hooks/exhaustive-deps

  if (look === "field") {
    return (
      <div className="lk lk-field" style={{ height: "100%", overflow: "auto" }}>
        <ReplayBanner />
        <FieldPage who={who} />
        <div className="field-body" style={{ paddingTop: 0 }}>
          {me.data?.dev_mode ? <ViewAs value={preview} onChange={setPreview} /> : <SignIn />}
        </div>
      </div>
    );
  }

  let body;
  if (page === "situation") body = <SituationPage />;
  else if (page === "operations") body = <OperationsPage />;
  else if (page === "briefing") body = <BriefingPage />;
  else if (page === "field-reports") body = <FieldReportsPage />;
  else if (page === "field") body = <FieldPage who={who} />;
  else if (page === "overview") body = <OverviewPage />;
  else if (page === "incidents") body = <IncidentsPage key={parts[1]} id={parts[1]} />;
  else if (page === "map") body = <Suspense fallback={<div className="page muted">Loading the map…</div>}><MapPage /></Suspense>;
  else if (page === "decisions") body = <DecisionsPage />;
  else if (page === "alerts") body = <AlertsPage />;
  else if (page === "missions") body = <MissionsPage />;
  else if (page === "ask") body = <AskPage />;
  else if (page === "practice") body = <PracticePage />;
  else if (page === "runs" && parts[1]) body = <RunDetail id={parts.slice(1).join("/")} back={() => go("#/runs")} />;
  else if (page === "runs") body = <Runs open={(id) => go(`#/runs/${encodeURIComponent(id)}`)} />;
  else if (page === "benchmarks" && parts[1] && parts[2]) {
    const base = `/benchmark/runs/${encodeURIComponent(parts[1])}/cases/${encodeURIComponent(parts[2])}`;
    body = <TimelinePage key={base} basePath={base} evidencePath={`${base}/evidence`} benchmarkRun={parts[1]} />;
  } else if (page === "benchmarks") body = <BenchmarksPage key={parts[1] ?? "catalog"} selectedRun={parts[1]} />;
  else if (page === "timeline") body = <TimelinePage />;
  else if (page === "intelligence") body = <IntelligencePage />;
  else if (page === "llm-settings") body = <LLMSettingsPage />;
  else if (page === "graph") body = <GraphPage />;
  else if (page === "approvals") body = <ApprovalsPage />;
  else if (page === "metrics") body = <MetricsPage />;
  else if (page === "playground") body = <Playground />;
  else if (page === "data") body = <DataPage />;
  else if (page === "model-review") body = <ModelReviewPage />;
  else if (page === "agents") body = <AgentsPage />;
  else if (page === "evaluations") body = <EvaluationsPage />;
  else if (page === "guardrails") body = <GuardrailsPage />;
  else if (page === "audit") body = <AuditPage />;
  else body = <div className="page empty">That page does not exist. <a href={`#/${view?.home ?? "overview"}`}>Go back</a>.</div>;

  const link = (i: Item) => (
    <a key={i.path} className={page === i.path ? "on" : ""} onClick={() => go(`#/${i.path}`)} title={i.title}>
      <span className="ni"><Icon name={i.icon} /></span>
      {i.label}
      {i.path === "decisions" && (pending.data?.length ?? 0) > 0 && <span className="badge">{pending.data!.length}</span>}
    </a>
  );

  return (
    <div className={`shell lk lk-${look}`}>
      <nav className="nav">
        <div className="brand">
          <span className="mark"><Icon name="shield" size={18} /></span>
          <span>ATLAS<small>Ratnapura district</small></span>
        </div>
        {view ? view.nav.map(link) : OPERATIONS.map(link)}
        {!view && (
          <>
            <button className="navsec" onClick={() => setTechOpen(!techOpen)} aria-expanded={techOpen || isTech}>
              {techOpen || isTech ? "▾" : "▸"} For technical staff
            </button>
            {(techOpen || isTech) && <div className="tech">{TECHNICAL.map(link)}</div>}
          </>
        )}
        <div className="sp" />
        {me.data?.dev_mode && <ViewAs value={preview} onChange={setPreview} />}
        <SignIn />
        <div className="foot">
          <span className={`dot ${health.data?.status === "ok" ? "" : "bad"}`} /> {health.data?.status === "ok" ? "System online" : "Cannot reach the system"}
        </div>
      </nav>
      <div className="main">
        <ReplayBanner />
        <LiveBanner />
        {item && page !== "map" && (
          <header className="topbar">
            <div><h1>{item.title}</h1>{view && page === view.home && <p>{view.blurb}</p>}</div>
            <span className="sp" />
            {isTech && <span className="chip">technical</span>}
            {view && <span className="viewer"><Icon name="user" size={15} />{view.label}{me.data?.dev_mode ? " view" : ""}</span>}
          </header>
        )}
        {body}
      </div>
    </div>
  );
}
