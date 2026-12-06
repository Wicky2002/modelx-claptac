import { usePoll } from "../../api";
import { Icon } from "../../components/Icon";
import { AreaRisk, headline, PeopleMoved, ResponseSteps, RiverGauge, ShelterBars, useSituation } from "../../components/Graphics";
import type { Sitrep } from "../../plain";

/* Report reader: the situation as a document, top to bottom, ready to print. Read-only. */
export function BriefingPage() {
  const s = useSituation(8000);
  const sitreps = usePoll<Sitrep[]>("/sitreps", 10000);
  const h = headline(s);
  const latest = (sitreps.data ?? []).slice(-1)[0];
  const alerts = s.alerts.filter((a) => a.status === "active");
  const confirmed = s.reports.filter((r) => r.status === "confirmed");
  const at = new Date();

  return (
    <div className="page">
      <div className="no-print" style={{ maxWidth: 880, margin: "0 auto 12px", display: "flex", justifyContent: "flex-end", gap: 8 }}>
        <button className="btn" onClick={() => window.print()}><Icon name="print" size={16} /> Print or save as PDF</button>
      </div>
      <article className="brief">
        <div className="dateline">
          <span>ATLAS situation briefing · Ratnapura district</span>
          <span>{s.drill ? "Practice drill, not a real emergency · " : ""}Prepared {at.toLocaleString([], { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" })}</span>
        </div>
        <h1>{h.title}</h1>
        <p className="standfirst">{h.text}</p>

        <div className="facts">
          <div><b>{s.people.total}</b><small>people planned to move</small></div>
          <div><b>{s.people.sheltered}</b><small>reported in a shelter</small></div>
          <div><b>{alerts.length}</b><small>public alerts in force</small></div>
          <div><b>{s.map?.likely_closed ?? 0}</b><small>road segments likely closed</small></div>
        </div>

        <h2>The response so far</h2>
        {s.incident ? <ResponseSteps s={s} /> : <p>No incident is open.</p>}

        <h2>The river</h2>
        <RiverGauge r={s.river} />
        <p className="sm muted">Levels are the Irrigation Department's gauge at Ratnapura against its published alert (5.2 m), minor flood (7.5 m) and major flood (9.5 m) levels.</p>

        <h2>People and shelters</h2>
        <PeopleMoved s={s} />
        <div style={{ marginTop: 16 }}><ShelterBars s={s} /></div>

        <h2>Areas</h2>
        <AreaRisk s={s} />

        <h2>Public alerts</h2>
        {alerts.length === 0 ? <p>No public alert is in force.</p> : alerts.map((a) => (
          <div key={a.id} style={{ marginBottom: 12 }}>
            <p style={{ margin: 0 }}><b>{a.texts?.en?.headline ?? a.event}</b> · {a.severity} · {a.area}</p>
            {a.texts?.en?.instruction && <p className="sm" style={{ margin: "2px 0 0" }}>{a.texts.en.instruction}</p>}
          </div>
        ))}

        <h2>Confirmed reports from the field</h2>
        {confirmed.length === 0 ? <p>None confirmed yet.</p> : (
          <ul>{confirmed.map((r) => <li key={r.id}>{r.title}: {r.road?.name ?? "unnamed road"}, reported by {r.reporter}, confirmed by {r.decision?.by}.</li>)}</ul>
        )}

        <h2>Latest situation report</h2>
        {latest ? <p style={{ whiteSpace: "pre-wrap" }}>{latest.texts.en ?? Object.values(latest.texts)[0]}</p> : <p>No situation report yet.</p>}

        <p className="sm muted" style={{ marginTop: 32, borderTop: "1px solid var(--line)", paddingTop: 12 }}>
          Drawn from what ATLAS has recorded: gauge readings, the agents' plans, teams' mission reports and confirmed field reports.
          Numbers about people come from the plan and the teams' reports, not a headcount.
        </p>
      </article>
    </div>
  );
}
