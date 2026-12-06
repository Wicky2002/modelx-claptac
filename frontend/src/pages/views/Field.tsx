import { useEffect, useState } from "react";
import { api, ApiError, usePoll } from "../../api";
import type { FieldReport } from "../../components/Graphics";
import { Icon } from "../../components/Icon";
import { readPhoto, ReportPhoto } from "../../components/Photo";
import { ago, type Alert } from "../../plain";

/* Field officer, on a phone: photograph a blocked road and send it. Nothing changes in the response
 * until a person at the district confirms it (atlas/ingest/field_reports.py). */

interface Road { id: string; name: string | null; distance_m: number }
type Where = { lat: number; lon: number; accuracy_m: number | null; how: string };

// Ratnapura town, near the riverside settlements: for a demo on a laptop without location.
const DEMO_SPOT = { lat: 6.6828, lon: 80.3992 };

export function FieldPage({ who }: { who: string }) {
  const [kind, setKind] = useState<"road_blocked" | "road_open">("road_blocked");
  const [photo, setPhoto] = useState<string | null>(null);
  const [where, setWhere] = useState<Where | null>(null);
  const [locating, setLocating] = useState(false);
  const [locError, setLocError] = useState<string | null>(null);
  const [roads, setRoads] = useState<Road[]>([]);
  const [road, setRoad] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [msg, setMsg] = useState<{ tone: string; text: string } | null>(null);
  const mine = usePoll<FieldReport[]>("/field/reports?mine=1", 5000);
  const alerts = usePoll<Alert[]>("/alerts", 15000);
  const active = (alerts.data ?? []).filter((a) => a.status === "active");

  useEffect(() => {
    if (!where) return;
    api<Road[]>(`/field/roads?lat=${where.lat}&lon=${where.lon}`).then((r) => { setRoads(r); setRoad(r[0]?.id ?? null); }).catch(() => setRoads([]));
  }, [where]);

  const locate = () => {
    setLocError(null);
    if (!window.isSecureContext || !navigator.geolocation) {
      setLocError("This page needs a secure (https) address to read your location. Use the demo location, or open ATLAS through its https link.");
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (p) => { setWhere({ lat: p.coords.latitude, lon: p.coords.longitude, accuracy_m: Math.round(p.coords.accuracy), how: "your phone's location" }); setLocating(false); },
      (e) => { setLocError(e.code === 1 ? "Location permission was refused. Allow it in the browser, or use the demo location." : "Could not read your location. Try again outside, or use the demo location."); setLocating(false); },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 30000 },
    );
  };

  const send = async () => {
    if (!where) { setMsg({ tone: "warn", text: "Add where you are first." }); return; }
    setSending(true); setMsg(null);
    try {
      await api<FieldReport>("/field/reports", { method: "POST", json: { kind, lat: where.lat, lon: where.lon, accuracy_m: where.accuracy_m, note, photo, road_id: road } });
      setMsg({ tone: "ok", text: "Sent. The district will check it; you will see the result below." });
      setPhoto(null); setNote(""); setWhere(null); setRoads([]); setRoad(null);
      mine.reload();
    } catch (e) {
      setMsg({ tone: "bad", text: e instanceof ApiError ? (e.status === 403 ? "Your access code cannot send reports. Sign in as a field officer." : e.message) : "Could not send. Check your signal and try again; nothing was lost." });
    } finally { setSending(false); }
  };

  return (
    <div className="field-shell">
      <div className="field-top">
        <Icon name="shield" size={22} />
        <div><b>ATLAS field report</b><small>{who}</small></div>
      </div>
      <div className="field-body">
        {active.length > 0 && (
          <div className="banner bad" style={{ margin: 0 }}><b>{active[0].texts?.en?.headline ?? "Alert in force"}</b>{active[0].texts?.en?.instruction ? `. ${active[0].texts.en.instruction}` : ""}</div>
        )}

        <section className="field-step">
          <h2><span className="n">1</span>What did you see?</h2>
          <div className="choice-row">
            <button className={`choice ${kind === "road_blocked" ? "on" : ""}`} onClick={() => setKind("road_blocked")}><b>Road blocked</b><small>water, slip, tree, debris</small></button>
            <button className={`choice ${kind === "road_open" ? "on" : ""}`} onClick={() => setKind("road_open")}><b>Road open again</b><small>safe to drive</small></button>
          </div>
        </section>

        <section className="field-step">
          <h2><span className="n">2</span>Take a photo</h2>
          {photo ? (
            <>
              <img className="shot" src={photo} alt="Your photo" />
              <button className="btn" onClick={() => setPhoto(null)}>Take another</button>
            </>
          ) : (
            <label className="shoot">
              <Icon name="camera" size={34} />
              Open the camera
              <span className="sm muted" style={{ fontWeight: 400 }}>Show the road and what blocks it</span>
              <input type="file" accept="image/*" capture="environment"
                onChange={async (e) => { const f = e.target.files?.[0]; if (f) { try { setPhoto(await readPhoto(f)); } catch { setMsg({ tone: "bad", text: "That file could not be read as a photo." }); } } }} />
            </label>
          )}
        </section>

        <section className="field-step">
          <h2><span className="n">3</span>Where is it?</h2>
          {where ? (
            <p style={{ margin: 0 }}><Icon name="pin" size={16} /> Using {where.how}{where.accuracy_m ? `, accurate to ${where.accuracy_m} m` : ""}. <a onClick={() => { setWhere(null); setRoads([]); }}>Change</a></p>
          ) : (
            <div style={{ display: "grid", gap: 8 }}>
              <button className="btn primary" onClick={locate} disabled={locating}>{locating ? "Finding you…" : "Use my location"}</button>
              <button className="btn" onClick={() => setWhere({ ...DEMO_SPOT, accuracy_m: null, how: "the demo location in Ratnapura town" })}>Use the demo location (Ratnapura)</button>
              {locError && <p className="sm" style={{ color: "var(--warn)", margin: 0 }}>{locError}</p>}
            </div>
          )}
          {roads.length > 0 && (
            <div className="road-pick">
              <span className="sm muted">Which road? Nearest first.</span>
              {roads.slice(0, 5).map((r) => (
                <label key={r.id} className={road === r.id ? "on" : ""}>
                  <input type="radio" name="road" checked={road === r.id} onChange={() => setRoad(r.id)} />
                  <span>{r.name ?? "Unnamed road"} <span className="muted sm">· {r.distance_m} m away</span></span>
                </label>
              ))}
            </div>
          )}
          {where && roads.length === 0 && <p className="sm muted" style={{ margin: 0 }}>No mapped road nearby. Your report is still useful; say where in the note.</p>}
        </section>

        <section className="field-step">
          <h2><span className="n">4</span>Anything to add?</h2>
          <textarea rows={3} maxLength={280} placeholder="Water knee-deep across the road near the bridge" value={note} onChange={(e) => setNote(e.target.value)} />
        </section>

        {msg && <div className={`banner ${msg.tone}`} style={{ margin: 0 }}>{msg.text}</div>}
        <button className="btn primary big-send" onClick={send} disabled={sending}><Icon name="send" size={18} /> {sending ? "Sending…" : "Send report"}</button>
        <p className="sm muted" style={{ margin: 0, textAlign: "center" }}>A person at the district checks every report before ATLAS changes any route.</p>

        <section className="field-step">
          <h2>Your reports</h2>
          {(mine.data ?? []).length === 0 ? <p className="muted sm" style={{ margin: 0 }}>None yet.</p> : (mine.data ?? []).map((r) => (
            <div key={r.id} className="my-report">
              {r.has_photo ? <ReportPhoto id={r.id} alt={r.title} /> : <div className="noimg" />}
              <div>
                <b>{r.title}</b> <span className={`chip status-${r.status}`}>{r.status === "reported" ? "being checked" : r.status}</span>
                <div className="sm muted">{r.road?.name ?? "unnamed road"} · {ago(r.created_at)}</div>
                {r.decision && <div className="sm">{r.status === "confirmed" ? "Confirmed" : "Not used"} by {r.decision.by}{r.decision.note ? `: ${r.decision.note}` : ""}</div>}
              </div>
            </div>
          ))}
        </section>
      </div>
    </div>
  );
}
