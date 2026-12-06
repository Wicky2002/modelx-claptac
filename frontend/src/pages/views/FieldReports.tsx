import { useState } from "react";
import { api, ApiError, usePoll } from "../../api";
import type { FieldReport } from "../../components/Graphics";
import { ReportPhoto } from "../../components/Photo";
import { ago } from "../../plain";

/* District officer and evacuation lead: look at what field officers sent, with ATLAS's checks, and
 * confirm or reject it. A confirmed road report changes routes; nothing else does. */

const MARK = { supports: "✓", against: "✗", unknown: "?" } as const;

export function FieldReportsPage() {
  const reports = usePoll<FieldReport[]>("/field/reports", 4000);
  const me = usePoll<{ name: string; permissions: string[] }>("/am/v1/me", 30000);
  const canDecide = me.data?.permissions.includes("fieldreport:verify") ?? false;
  const [reviewer, setReviewer] = useState(() => localStorage.getItem("atlas-reviewer") ?? "");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [zoom, setZoom] = useState<string | null>(null);
  const [show, setShow] = useState<"open" | "all">("open");
  const list = (reports.data ?? []).filter((r) => show === "all" || r.status === "reported");

  const decide = async (r: FieldReport, decision: "confirm" | "reject") => {
    if (!reviewer.trim()) { setMsg("Type your name first; it is recorded with the decision."); return; }
    localStorage.setItem("atlas-reviewer", reviewer.trim());
    setBusy(r.id); setMsg(null);
    try {
      await api(`/field/reports/${r.id}/decide`, { method: "POST", json: { decision, reviewer: reviewer.trim(), note: notes[r.id] ?? "" } });
      reports.reload();
    } catch (e) { setMsg(e instanceof ApiError ? e.message : String(e)); } finally { setBusy(null); }
  };

  return (
    <div className="page ops">
      <p className="lead">Photos and reports sent by field officers. ATLAS places each one on its road map and checks it against the river data; you look at the photo. A confirmed road report goes to the evacuation agent, which routes around the road; a rejected one changes nothing.</p>
      <div className="row" style={{ marginBottom: 14, justifyContent: "space-between" }}>
        <div className="row">
          <button className={`btn ${show === "open" ? "primary" : ""}`} onClick={() => setShow("open")}>To check ({(reports.data ?? []).filter((r) => r.status === "reported").length})</button>
          <button className={`btn ${show === "all" ? "primary" : ""}`} onClick={() => setShow("all")}>All ({reports.data?.length ?? 0})</button>
        </div>
        {canDecide && <label className="f" style={{ minWidth: 240 }}>Your name (recorded with each decision)<input value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="K. Perera, District Secretariat" /></label>}
      </div>
      {msg && <div className="banner warn">{msg}</div>}
      {list.length === 0 && <div className="empty-state">{show === "open" ? "Nothing to check. New reports appear here as field officers send them." : "No reports yet."}</div>}
      <div className="fr-list">
        {list.map((r) => (
          <div key={r.id} className="card fr">
            {r.has_photo ? <ReportPhoto id={r.id} alt={`${r.title}, sent by ${r.reporter}`} onClick={setZoom} /> : <div className="noimg">No photo</div>}
            <div style={{ display: "grid", gap: 8, alignContent: "start" }}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <b style={{ fontSize: 16 }}>{r.title}: {r.road?.name ?? (r.road ? "unnamed road" : "not on a mapped road")}</b>
                <span className={`chip status-${r.status}`}>{r.status === "reported" ? "to check" : r.status}</span>
              </div>
              <span className="sm muted">Sent by {r.reporter} · {ago(r.created_at)}{r.photo_taken ? ` · camera time ${r.photo_taken}` : ""} · {r.location.lat.toFixed(5)}, {r.location.lon.toFixed(5)}</span>
              {r.note && <p style={{ margin: 0 }}>“{r.note}”</p>}
              <div>
                {r.checks.map((c) => (
                  <div key={c.name} className={`check ${c.result}`}><span className="mk">{MARK[c.result]}</span><span><b>{c.name}</b>: {c.detail}</span></div>
                ))}
              </div>
              {r.decision && <p className="sm" style={{ margin: 0 }}>{r.status === "confirmed" ? "Confirmed" : "Rejected"} by <b>{r.decision.by}</b> {ago(r.decision.at)}{r.decision.note ? `: ${r.decision.note}` : ""}.{r.status === "confirmed" && r.kind === "road_blocked" ? " Routes now avoid this road." : ""}</p>}
              {r.status === "reported" && canDecide && (
                <div className="row">
                  <input style={{ flex: 1, minWidth: 180 }} placeholder="Note (optional)" value={notes[r.id] ?? ""} onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })} />
                  <button className="btn primary" disabled={busy === r.id || !r.road_ids.length} title={r.road_ids.length ? "" : "Not on a mapped road"} onClick={() => decide(r, "confirm")}>Confirm</button>
                  <button className="btn danger" disabled={busy === r.id} onClick={() => decide(r, "reject")}>Reject</button>
                </div>
              )}
              {r.status === "reported" && !canDecide && <p className="sm muted" style={{ margin: 0 }}>A district officer or evacuation lead confirms reports.</p>}
            </div>
          </div>
        ))}
      </div>
      {zoom && <div className="zoom" onClick={() => setZoom(null)}><img src={zoom} alt="Report photo, enlarged" /></div>}
    </div>
  );
}
