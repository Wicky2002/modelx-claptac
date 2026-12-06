import { Icon } from "../../components/Icon";
import { AreaRisk, Freshness, headline, PeopleMoved, ResponseSteps, RiverGauge, ShelterBars, TeamsAndRoads, useSituation } from "../../components/Graphics";
import { LiveRiver } from "../../components/LiveRiver";
import { ago, describeAction } from "../../plain";

/* District officer: the whole district at a glance, and what needs a decision. */
export function SituationPage() {
  const s = useSituation();
  const h = headline(s);
  const waiting = s.approvals;
  const toCheck = s.reports.filter((r) => r.status === "reported");
  const activeAlerts = s.alerts.filter((a) => a.status === "active");

  return (
    <div className="page ops">
      <div className={`headline ${h.tone}`}>
        <span className="hl-icon"><Icon name={h.tone === "ok" ? "check" : "incident"} size={22} /></span>
        <div><h2>{h.title}</h2><p>{h.text}</p></div>
        <div className="hl-actions">
          {waiting.length > 0 && <a className="btn primary" href="#/decisions">Review {waiting.length} decision{waiting.length > 1 ? "s" : ""}</a>}
          <a className="btn" href="#/map">Open the map</a>
        </div>
      </div>

      <div className="stats">
        <a className={`stat ${waiting.length ? "warn" : ""}`} href="#/decisions"><span className="label"><Icon name="decision" size={15} />Decisions waiting</span><span className="value">{waiting.length}</span><span className="sub">{waiting[0] ? ago(waiting[0].created_at) : "nothing to approve"}</span></a>
        <a className={`stat ${toCheck.length ? "warn" : ""}`} href="#/field-reports"><span className="label"><Icon name="camera" size={15} />Field reports to check</span><span className="value">{toCheck.length}</span><span className="sub">{s.reports.length} received in total</span></a>
        <a className="stat" href="#/alerts"><span className="label"><Icon name="alert" size={15} />Alerts in force</span><span className="value">{activeAlerts.length}</span><span className="sub">Sinhala, Tamil and English</span></a>
        <a className="stat" href="#/incidents"><span className="label"><Icon name="team" size={15} />Missions active</span><span className="value">{s.missions.filter((m) => !["completed", "cancelled", "failed"].includes(m.status)).length}</span><span className="sub">{s.people.total} people planned</span></a>
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <div className="section-title"><h2>Where the response is</h2>{s.incident && <a href="#/incidents">Incident details</a>}</div>
        {s.incident ? <ResponseSteps s={s} /> : <div className="empty-state">No incident is open. The steps appear when ATLAS opens one.</div>}
      </div>

      <div className="cols">
        <div className="stack">
          <div className="card">
            <div className="section-title"><h2>The river at Ratnapura</h2><span className="sm muted">Irrigation Department lines</span></div>
            <RiverGauge r={s.river} />
          </div>
          <div className="card"><div className="section-title"><h2>People</h2></div><PeopleMoved s={s} /></div>
          <div className="card"><div className="section-title"><h2>Areas at risk</h2></div><AreaRisk s={s} /></div>
        </div>
        <div className="stack">
          {waiting.length > 0 && (
            <div className="card" style={{ borderColor: "var(--warn)" }}>
              <div className="section-title"><h2>Needs your decision</h2><a href="#/decisions">All decisions</a></div>
              {waiting.slice(0, 3).map((a) => <p key={a.id} style={{ margin: "0 0 8px" }}>{describeAction(a.action)}</p>)}
            </div>
          )}
          <div className="card"><div className="section-title"><h2>Shelters</h2></div><ShelterBars s={s} /></div>
          <div className="card"><div className="section-title"><h2>Teams and roads</h2></div><TeamsAndRoads s={s} /></div>
          <div className="card"><div className="section-title"><h2>Is the data fresh?</h2></div><Freshness s={s} /></div>
        </div>
      </div>
      {!s.drill && <div style={{ marginTop: 16 }}><LiveRiver /></div>}
    </div>
  );
}
