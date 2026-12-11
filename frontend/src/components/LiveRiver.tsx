import { useState } from "react";
import { api, ApiError, usePoll } from "../api";

/* Live mode: today's real Kalu Ganga level at Ratnapura, the rain around it, and the river forecast.
 * Every number says where it came from and how old it is. When a source is silent, the card says so
 * instead of showing a number. Backend: atlas/ingest/live.py and atlas/learning/river_forecast.py. */

interface Point { t: string; level_m: number }
interface RainHour { t: string; mm: number; forecast: boolean }
interface Horizon { hours: number; at: string; low_m: number; mid_m: number; high_m: number }
interface Crossing { level_m: number; likely_within_h: number | null; possible_within_h: number | null }
interface Forecast {
  available: boolean; reason?: string; issued_at?: string; level_m?: number; horizons?: Horizon[];
  crossings?: Record<string, Crossing>; missing_inputs?: string[]; note?: string;
  model?: { version?: string; trained_on?: string; test?: Record<string, number | string> };
}
export interface LiveStatus {
  state: string; running: boolean; last_poll?: string; next_poll?: string; error?: string | null; sent?: number;
  station?: { name: string; river: string; alert_m: number; minor_flood_m: number; major_flood_m: number };
  gauge?: { ok: boolean; error: string | null; source?: string; latest_at: string | null; level_m: number | null; stage: string | null; change_3h_m: number | null; age_minutes?: number; stale?: boolean };
  rain?: { ok: boolean; error: string | null; source?: string; last_hour_mm: number | null; past_24h_mm: number; next_24h_mm: number };
  history?: Point[]; rain_hours?: RainHour[]; forecast?: Forecast | null;
}

const STAGE: Record<string, { text: string; tone: string }> = {
  normal: { text: "Normal", tone: "ok" }, alert: { text: "Alert level", tone: "warn" },
  minor_flood: { text: "Minor flood", tone: "bad" }, major_flood: { text: "Major flood", tone: "bad" },
};
const LEVEL_NAME: Record<string, string> = { alert: "the alert level", minor_flood: "minor flood level", major_flood: "major flood level" };

const age = (minutes?: number) =>
  minutes == null ? "" : minutes < 90 ? `${minutes} min ago` : `${Math.round(minutes / 60)} hours ago`;
const clock = (iso?: string | null) => (iso ? new Date(iso).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" }) : "");

/* What the forecast means for the officer, in one sentence. */
export function forecastSentence(f: Forecast | null | undefined): { text: string; tone: string } | null {
  if (!f?.available || !f.crossings) return null;
  const order = ["major_flood", "minor_flood", "alert"];
  for (const key of order) {
    const c = f.crossings[key];
    if (c?.likely_within_h != null) return { tone: "bad", text: `Likely to reach ${LEVEL_NAME[key]} (${c.level_m} m) within ${c.likely_within_h} hours.` };
  }
  for (const key of order) {
    const c = f.crossings[key];
    if (c?.possible_within_h != null) return { tone: "warn", text: `Could reach ${LEVEL_NAME[key]} (${c.level_m} m) within ${c.possible_within_h} hours, on the high end of the forecast range.` };
  }
  const last = f.horizons?.[f.horizons.length - 1];
  return { tone: "ok", text: `Expected to stay below the alert level for the next ${last?.hours ?? 12} hours (likely ${last?.low_m}–${last?.high_m} m by ${clock(last?.at)}).` };
}

function Chart({ s }: { s: LiveStatus }) {
  const hist = (s.history ?? []).map((p) => ({ t: Date.parse(p.t), v: p.level_m }));
  const hz = s.forecast?.available ? s.forecast.horizons ?? [] : [];
  if (hist.length < 2 || !s.station) return null;
  const st = s.station;
  const t0 = hist[0].t, last = hist[hist.length - 1];
  const t1 = hz.length ? Date.parse(hz[hz.length - 1].at) : last.t;
  const values = [...hist.map((p) => p.v), ...hz.flatMap((h) => [h.low_m, h.high_m]), st.alert_m];
  const lo = Math.max(0, Math.min(...values) - 0.3), hi = Math.max(...values) + 0.3;
  const W = 640, H = 180;
  const x = (t: number) => ((t - t0) / Math.max(1, t1 - t0)) * W;
  const y = (v: number) => H - 6 - ((v - lo) / (hi - lo)) * (H - 12);
  const band = hz.length
    ? [`${x(last.t)},${y(last.v)}`, ...hz.map((h) => `${x(Date.parse(h.at))},${y(h.high_m)}`), ...[...hz].reverse().map((h) => `${x(Date.parse(h.at))},${y(h.low_m)}`)].join(" ")
    : "";
  const lines = [
    { v: st.alert_m, label: `alert ${st.alert_m} m`, color: "var(--warn)" },
    { v: st.minor_flood_m, label: `minor flood ${st.minor_flood_m} m`, color: "var(--bad)" },
    { v: st.major_flood_m, label: `major flood ${st.major_flood_m} m`, color: "var(--bad)" },
  ].filter((l) => l.v <= hi);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: 200 }} role="img"
      aria-label={`River level over the last ${Math.round((last.t - t0) / 3.6e6)} hours${hz.length ? ", with the forecast range" : ""}`}>
      {lines.map((l) => (
        <g key={l.label}>
          <line x1={0} x2={W} y1={y(l.v)} y2={y(l.v)} stroke={l.color} strokeDasharray="5 4" strokeWidth={1} />
          <text x={4} y={y(l.v) - 3} fontSize={10} fill={l.color}>{l.label}</text>
        </g>
      ))}
      {band && <polygon points={band} fill="var(--accent)" opacity={0.18} />}
      <polyline points={hist.map((p) => `${x(p.t)},${y(p.v)}`).join(" ")} fill="none" stroke="var(--accent)" strokeWidth={2} />
      {hz.length > 0 && (
        <polyline points={[`${x(last.t)},${y(last.v)}`, ...hz.map((h) => `${x(Date.parse(h.at))},${y(h.mid_m)}`)].join(" ")}
          fill="none" stroke="var(--accent)" strokeWidth={2} strokeDasharray="6 4" />
      )}
      <line x1={x(last.t)} x2={x(last.t)} y1={0} y2={H} stroke="currentColor" opacity={0.25} />
      <text x={x(last.t) + 4} y={12} fontSize={10} fill="currentColor" opacity={0.7}>last reading</text>
    </svg>
  );
}

export function LiveRiver({ compact = false }: { compact?: boolean }) {
  const live = usePoll<LiveStatus>("/play/live", 5000);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const s = live.data;
  const act = async (path: string) => {
    setBusy(true); setMsg(null);
    try { await api(path, { method: "POST" }); live.reload(); } catch (e) { setMsg(e instanceof ApiError ? e.message : String(e)); } finally { setBusy(false); }
  };
  const g = s?.gauge, stage = g?.stage ? STAGE[g.stage] : null;
  const sentence = forecastSentence(s?.forecast);
  // Version 2 reports coverage on days after training (fresh_*); version 1 on its test months.
  const test = s?.forecast?.model?.test;
  const fresh = typeof test?.fresh_coverage_80_6h === "number";
  const cov = fresh ? test?.fresh_coverage_80_6h : test?.test_coverage_80_6h;
  const coverage = typeof cov === "number" ? Math.round(cov * 100) : null;

  return (
    <div className="card live-river">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
        <h2 style={{ margin: 0 }}>Live now: {s?.station ? `${s.station.river} at ${s.station.name}` : "Kalu Ganga at Ratnapura"}</h2>
        <span className="row" style={{ gap: 6 }}>
          {s?.running
            ? <><span className="chip ok">live mode on</span>
                <button className="btn" disabled={busy} onClick={() => act("/play/live/refresh")}>{busy ? "Fetching…" : "Fetch now"}</button>
                <button className="btn" disabled={busy} onClick={() => act("/play/live/stop")}>Stop</button></>
            : <button className="btn primary" disabled={busy} onClick={() => act("/play/live/start")}>{busy ? "Starting…" : "Start live mode"}</button>}
        </span>
      </div>
      {msg && <div className="banner warn">{msg}</div>}
      {!s?.running && !g && (
        <p className="muted">Live mode reads today's real river gauge (Irrigation Department) and rainfall for Ratnapura every 10 minutes, sends them through the same checks as any sensor, and forecasts the river for the next 12 hours.</p>
      )}
      {g && (
        <>
          <div className="grid g3" style={{ margin: "10px 0" }}>
            <div>
              <div className="kpi">{g.level_m != null ? `${g.level_m.toFixed(2)} m` : "no reading"}<small>river level</small></div>
              {stage && <span className={`chip ${stage.tone}`}>{stage.text}</span>}{" "}
              {g.change_3h_m != null && <span className="muted sm">{g.change_3h_m >= 0 ? "+" : ""}{g.change_3h_m.toFixed(2)} m in 3 h</span>}
              <p className="sm" style={{ margin: "6px 0 0" }}>
                {g.stale ? <span className="chip warn">STALE</span> : <span className="chip ok">fresh</span>}{" "}
                measured {age(g.age_minutes)}{g.stale && ": the station has not reported since then."}
              </p>
              {!g.ok && <p className="sm" style={{ color: "var(--warn)" }}>Could not reach the gauge feed just now; showing the last reading we have.</p>}
            </div>
            <div>
              <div className="kpi">{s?.rain?.past_24h_mm != null ? `${s.rain.past_24h_mm} mm` : "—"}<small>rain, last 24 h</small></div>
              <p className="sm muted" style={{ margin: 0 }}>{s?.rain?.next_24h_mm != null ? `${s.rain.next_24h_mm} mm expected in the next 24 h` : ""}</p>
              <p className="sm muted" style={{ margin: "6px 0 0" }}>Weather-model estimate, not a rain gauge.</p>
            </div>
            <div>
              {sentence
                ? <>
                    <div className={`banner ${sentence.tone}`} style={{ margin: 0 }}><b>Forecast:</b> {sentence.text}</div>
                    {coverage != null && <p className="sm muted" style={{ margin: "6px 0 0" }}>{fresh
                      ? `On the days after it was trained, the shaded 80% range held the real 6-hour level ${coverage}% of the time; it is set to err wide.`
                      : `On held-out months the shaded range held the real level ${coverage}% of the time, so treat it as narrower than it looks.`}</p>}
                  </>
                : <p className="muted sm">No forecast: {s?.forecast?.reason ?? "not available"}.</p>}
            </div>
          </div>
          <Chart s={s!} />
          {!compact && (
            <p className="muted sm">
              Solid line: measured. Dashed line and shaded band: the model's forecast, middle estimate and 80% range. The forecast never raises or holds back an alarm; A1's rules on the measured level decide that.
              {" "}Sources: {g.source}; {s?.rain?.source}.{s?.last_poll && ` Last checked ${clock(s.last_poll)}.`}
            </p>
          )}
        </>
      )}
    </div>
  );
}

export function LiveBanner() {
  const { data } = usePoll<LiveStatus>("/play/live", 10000);
  if (!data?.running) return null;
  const g = data.gauge;
  return (
    <div className="live-banner" role="status">
      <strong>LIVE · REAL DATA</strong>
      <span>{data.station ? `${data.station.river} at ${data.station.name}` : "Ratnapura"} · gauge {g?.latest_at ? `measured ${age(g.age_minutes)}` : "no reading yet"}{g?.stale ? " (stale)" : ""}</span>
    </div>
  );
}
