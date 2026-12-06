import { headline, LANES, missionPlace, peopleIn, PeopleMoved, RiverGauge, ShelterBars, TeamsAndRoads, useSituation } from "../../components/Graphics";
import { ago } from "../../plain";

/** Mission exceptions come from the engine as "not acknowledged within 300s"; say it in plain words. */
function plainException(text: string): string {
  const m = /not acknowledged within (\d+)\s*s/i.exec(text);
  return m ? `No reply from the team in ${Math.round(+m[1] / 60)} min` : text;
}

/* Evacuation lead: who is moving where, which shelters are filling, which roads are blocked. */
export function OperationsPage() {
  const s = useSituation(3000);
  const h = headline(s);
  const roadReports = s.reports.filter((r) => r.status === "reported");
  const problems = s.missions.filter((m) => m.exception && !["completed", "cancelled"].includes(m.status));

  return (
    <div className="page ops">
      <div className={`headline ${h.tone}`}>
        <div className="hl-body"><span className="kicker"><i />{h.kicker}</span><h2>{h.title}</h2><p>{h.text}</p></div>
        <div className="hl-actions">
          {roadReports.length > 0 && <a className="btn primary" href="#/field-reports">{roadReports.length} road report{roadReports.length > 1 ? "s" : ""} to check</a>}
          <a className="btn" href="#/map">Map</a>
        </div>
      </div>

      <div className="cols three">
        <div className="card"><div className="section-title"><h2>People</h2></div><PeopleMoved s={s} /></div>
        <div className="card"><div className="section-title"><h2>Shelters</h2></div><ShelterBars s={s} /></div>
        <div className="card"><div className="section-title"><h2>Teams and roads</h2></div><TeamsAndRoads s={s} /></div>
      </div>

      <div className="card" style={{ margin: "16px 0" }}>
        <div className="section-title"><h2>Missions</h2><a href="#/missions">Record a team's report</a></div>
        {s.missions.length === 0 ? <div className="empty-state">No missions yet. They appear when ATLAS plans an evacuation.</div> : (
          <div className="board">
            {LANES.map((lane) => {
              const items = s.missions.filter((m) => m.status === lane.key);
              return (
                <div className="lane" key={lane.key}>
                  <h3><span>{lane.label}</span><span>{items.length}</span></h3>
                  {items.map((m) => (
                    <a key={m.id} className={`ticket ${m.exception ? "problem" : ""}`} href="#/missions">
                      <b>{peopleIn(m.title) ? `${peopleIn(m.title)} people` : m.title}</b>
                      <span className="muted">{missionPlace(m)}</span>
                      {m.status === "in_progress" && (
                        <svg viewBox="0 0 100 6" width="100%" height={6} aria-label={`${m.progress}% done`}><rect width={100} height={6} rx={3} fill="var(--panel2)" /><rect width={m.progress} height={6} rx={3} fill="var(--water)" /></svg>
                      )}
                      {m.exception && <span className="ticket-flag">{plainException(m.exception)}</span>}
                      <span className="sm muted">updated {ago(m.updated_at)}</span>
                    </a>
                  ))}
                </div>
              );
            })}
          </div>
        )}
        {problems.length > 0 && <p className="sm" style={{ color: "var(--bad)", margin: "10px 0 0" }}>{problems.length} mission{problems.length > 1 ? "s have" : " has"} a problem: the team has not confirmed or reported trouble.</p>}
      </div>

      <div className="cols">
        <div className="card">
          <div className="section-title"><h2>Road reports from the field</h2><a href="#/field-reports">All reports</a></div>
          {s.reports.length === 0 ? <div className="empty-state">No reports yet. Field officers send them from their phones.</div> :
            s.reports.slice(0, 5).map((r) => (
              <div key={r.id} className="line-item">
                <span><b>{r.title}</b> <span className="muted sm">{r.road?.name ?? "unnamed road"} · {r.reporter} · {ago(r.created_at)}</span></span>
                <span className={`chip status-${r.status}`}>{r.status === "reported" ? "to check" : r.status}</span>
              </div>
            ))}
        </div>
        <div className="card"><div className="section-title"><h2>River</h2></div><RiverGauge r={s.river} compact /></div>
      </div>
    </div>
  );
}
