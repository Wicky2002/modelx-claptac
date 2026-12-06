import { usePoll, type Approval } from "../api";
import type { LiveStatus } from "./LiveRiver";
import { friendly, place, type Alert, type Incident, type Mission } from "../plain";

/* Pictures of the situation, drawn from what ATLAS has recorded. Every graphic says what it is drawn
 * from, and shows "no data" instead of inventing a value. Used by the role views (pages/views/). */

// ---------------------------------------------------------------------------- the shared data

interface MapArea { id: string; name: string; population: number; vulnerable: number; level: string; incident_id: string | null }
interface MapShelter { id: string; name: string; capacity: number; occupancy: number | null; expected: number }
interface MapTeam { id: string; name: string; kind: string; busy: boolean }
interface MapRoute { mission_id: string; title: string; status: string; team: string; people: number | null }
interface SituationMap { site: string; areas: MapArea[]; shelters: MapShelter[]; teams: MapTeam[]; routes: MapRoute[]; edges: unknown[]; likely_closed: number; observed_edges: number }
interface Sensor { node_id: string; sensor_type: string; value: number; unit: string; threshold: number | null; history?: number[]; observed_at?: number; reading_stale?: boolean }
interface Replay { state: string; scenario: string | null; sent: number; total: number }
interface Operation { incident_id: string; area_id: string; hazard: string; level: string; state: string; updated_at: string; cycle: number; needs_human: boolean }
export interface FieldReport {
  id: string; kind: string; title: string; reporter: string; created_at: string; note: string; status: string;
  location: { lat: number; lon: number; accuracy_m: number | null };
  road: { id: string; name: string | null; distance_m: number } | null; road_ids: string[]; area_id: string | null;
  has_photo: boolean; photo_taken: string | null;
  checks: { name: string; result: "supports" | "against" | "unknown"; detail: string }[];
  decision: { by: string; at: string; note: string } | null;
}

/** River thresholds published by the Irrigation Department for Ratnapura (also in the live feed). */
export const RATNAPURA = { alert_m: 5.2, minor_flood_m: 7.5, major_flood_m: 9.5 };
const M_PER_CM = 0.2; // tabletop centimetres to river metres (data/reference/sensor_map.yaml)

export const peopleIn = (title: string) => Number(title.match(/Evacuate (\d+) people/)?.[1]) || 0;
const DONE = ["completed"], OFF = ["cancelled", "failed"];

export function useSituation(ms = 4000) {
  const map = usePoll<SituationMap>("/dev/map", ms);
  const incidents = usePoll<Incident[]>("/incidents", ms);
  const approvals = usePoll<Approval[]>("/approvals", ms);
  const missions = usePoll<Mission[]>("/missions", ms);
  const alerts = usePoll<Alert[]>("/alerts", ms);
  const sensors = usePoll<Sensor[]>("/sensors", ms);
  const replay = usePoll<Replay>("/play/scenarios/status", ms);
  const live = usePoll<LiveStatus>("/play/live", 10000);
  const reports = usePoll<FieldReport[]>("/field/reports", ms);
  const first = incidents.data?.[0];
  const op = usePoll<Operation>(first ? `/dev/operations/${encodeURIComponent(first.incident_id)}` : null, ms);

  const ms_ = missions.data ?? [];
  const people = {
    total: ms_.filter((m) => !OFF.includes(m.status)).reduce((n, m) => n + peopleIn(m.title), 0),
    sheltered: ms_.filter((m) => DONE.includes(m.status)).reduce((n, m) => n + peopleIn(m.title), 0),
    moving: ms_.filter((m) => ["acknowledged", "in_progress"].includes(m.status)).reduce((n, m) => n + peopleIn(m.title), 0),
  };

  // The river: the live gauge when live mode has a reading and no drill is on, else the replayed sensor.
  // A drill that is playing owns the picture; once it ends, the live gauge (if any) is the river again.
  const drill = replay.data && ["running", "paused"].includes(replay.data.state) && replay.data.scenario;
  const lg = live.data?.gauge;
  // Live mode's gauge is lk-irrigation/<station>-live; a replay's is lk-irrigation/<station>.
  const gauges = (sensors.data ?? []).filter((s) => s.node_id.startsWith("lk-irrigation/") && s.sensor_type === "water_level");
  const sensor = drill ? gauges.find((s) => !s.node_id.endsWith("-live")) : gauges.find((s) => s.node_id.endsWith("-live")) ?? gauges[0];
  const st = live.data?.station;
  const thresholds = st ? { alert_m: st.alert_m, minor_flood_m: st.minor_flood_m, major_flood_m: st.major_flood_m } : RATNAPURA;
  const river = !drill && lg?.level_m != null
    ? { level: lg.level_m, history: (live.data?.history ?? []).map((p) => p.level_m), source: "Live gauge", at: lg.latest_at, stale: !!lg.stale, ...thresholds }
    : sensor
      ? { level: +(sensor.value * M_PER_CM).toFixed(2), history: (sensor.history ?? []).map((v) => +(v * M_PER_CM).toFixed(2)), source: drill ? "Replayed gauge" : "Gauge", at: sensor.observed_at ? new Date(sensor.observed_at * 1000).toISOString() : null, stale: !!sensor.reading_stale, ...thresholds }
      : null;

  return {
    map: map.data, incidents: incidents.data ?? [], incident: first, op: op.data, approvals: approvals.data ?? [],
    missions: ms_, alerts: alerts.data ?? [], sensors: sensors.data ?? [], replay: replay.data, live: live.data,
    reports: reports.data ?? [], people, river, drill: !!drill,
    error: map.error ?? incidents.error,
  };
}
export type Situation = ReturnType<typeof useSituation>;

/** One sentence: what is happening, for the top of a page. */
export function headline(s: Situation): { tone: "ok" | "warn" | "bad"; kicker: string; title: string; text: string } {
  const r = s.river;
  const stage = r ? (r.level >= r.major_flood_m ? "above major flood level" : r.level >= r.minor_flood_m ? "above minor flood level" : r.level >= r.alert_m ? "above alert level" : null) : null;
  const where = s.incident ? place(s.incident.incident_id) : "the district";
  const waiting = s.approvals.length;
  if (!s.incident) {
    return stage
      ? { tone: "warn", kicker: "River watch", title: `The Kalu Ganga is ${stage} at Ratnapura`, text: "No incident is open yet. ATLAS is watching the gauge." }
      : { tone: "ok", kicker: "All quiet", title: "No incident is open", text: r ? `The Kalu Ganga at Ratnapura is at ${r.level.toFixed(2)} m, below the ${r.alert_m} m alert level.` : "Check that the data sources are reporting before relying on this." };
  }
  const hazard = s.op?.hazard ? `${s.op.hazard[0].toUpperCase()}${s.op.hazard.slice(1)}` : "Incident";
  return {
    tone: waiting ? "warn" : "bad",
    kicker: waiting ? "Open incident · decision needed" : "Open incident",
    title: `${hazard} at ${where}${s.op?.level ? `, level ${s.op.level}` : ""}`,
    text: [stage && `The river is ${stage}.`, s.people.total ? `${s.people.total} people are planned to move.` : "",
      waiting ? `${waiting} decision${waiting > 1 ? "s wait" : " waits"} for a person.` : "No decision is waiting."].filter(Boolean).join(" "),
  };
}

// ---------------------------------------------------------------------------- river gauge

export function RiverGauge({ r, compact = false }: { r: Situation["river"]; compact?: boolean }) {
  if (!r) return <div className="empty-state">No river reading yet.</div>;
  const top = Math.max(r.major_flood_m + 1.5, r.level + 0.8, ...r.history);
  const H = compact ? 170 : 220, W = 230, x0 = 56, w = 44;
  const y = (v: number) => H - 8 - (Math.max(0, v) / top) * (H - 16);
  const bands = [
    { from: r.major_flood_m, to: top, fill: "var(--bad-soft)", line: "var(--bad)", label: `Major flood ${r.major_flood_m} m` },
    { from: r.minor_flood_m, to: r.major_flood_m, fill: "color-mix(in srgb, var(--hot) 14%, transparent)", line: "var(--hot)", label: `Minor flood ${r.minor_flood_m} m` },
    { from: r.alert_m, to: r.minor_flood_m, fill: "var(--warn-soft)", line: "var(--warn)", label: `Alert ${r.alert_m} m` },
  ];
  const trend = r.history.length >= 4 ? r.level - r.history[Math.max(0, r.history.length - 4)] : null;
  const tone = r.level >= r.major_flood_m ? "var(--bad)" : r.level >= r.alert_m ? "var(--warn)" : "var(--water)";
  return (
    <div style={{ display: "flex", gap: 16, alignItems: "center" }}>
      <svg className="graphic" viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="img"
        aria-label={`River level ${r.level.toFixed(2)} metres; alert ${r.alert_m}, minor flood ${r.minor_flood_m}, major flood ${r.major_flood_m}`}>
        {bands.map((b) => (
          <g key={b.label}>
            <rect x={x0} y={y(b.to)} width={w} height={y(b.from) - y(b.to)} fill={b.fill} />
            <line x1={x0 - 6} x2={x0 + w + 6} y1={y(b.from)} y2={y(b.from)} stroke={b.line} strokeDasharray="4 3" />
            <text x={x0 + w + 10} y={y(b.from) + 4} fontSize={11} fill="var(--mut)">{b.label}</text>
          </g>
        ))}
        <rect x={x0} y={y(r.level)} width={w} height={H - 8 - y(r.level)} fill={tone} opacity={0.75} />
        <rect x={x0} y={8} width={w} height={H - 16} fill="none" stroke="var(--line)" rx={3} />
        <line x1={x0 - 10} x2={x0} y1={y(r.level)} y2={y(r.level)} stroke="var(--ink)" strokeWidth={2} />
        <text x={x0 - 14} y={y(r.level) + 4} fontSize={13} fontWeight={600} fill="var(--ink)" textAnchor="end">{r.level.toFixed(1)}</text>
        <text x={x0 + w / 2} y={H - 0} fontSize={10} fill="var(--mut)" textAnchor="middle">0 m</text>
      </svg>
      <div style={{ display: "grid", gap: 4 }}>
        <div className="value" style={{ fontSize: 30, fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>{r.level.toFixed(2)} m</div>
        <div className="sm muted">{r.source}{r.at ? `, ${new Date(r.at).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}` : ""}</div>
        {trend != null && <div className="sm" style={{ color: trend > 0.05 ? "var(--warn)" : trend < -0.05 ? "var(--ok)" : "var(--mut)" }}>{trend > 0.05 ? "Rising" : trend < -0.05 ? "Falling" : "Steady"} {trend >= 0 ? "+" : ""}{trend.toFixed(2)} m over the last readings</div>}
        {r.stale && <span className="chip warn" style={{ width: "fit-content" }}>Reading is old</span>}
        {!compact && r.history.length > 2 && <Spark values={r.history.slice(-48)} lines={[r.alert_m, r.major_flood_m]} />}
      </div>
    </div>
  );
}

function Spark({ values, lines }: { values: number[]; lines: number[] }) {
  const lo = Math.min(...values, ...lines) - 0.3, hi = Math.max(...values, ...lines) + 0.3, W = 220, H = 56;
  const x = (i: number) => (i / (values.length - 1)) * W, y = (v: number) => H - 2 - ((v - lo) / (hi - lo)) * (H - 4);
  return (
    <svg className="graphic" viewBox={`0 0 ${W} ${H}`} width={W} height={H} aria-hidden>
      {lines.map((l, i) => <line key={l} x1={0} x2={W} y1={y(l)} y2={y(l)} stroke={i ? "var(--bad)" : "var(--warn)"} strokeDasharray="3 3" strokeWidth={1} />)}
      <polyline points={values.map((v, i) => `${x(i)},${y(v)}`).join(" ")} fill="none" stroke="var(--water)" strokeWidth={2} strokeLinejoin="round" />
    </svg>
  );
}

// ---------------------------------------------------------------------------- response steps

export function ResponseSteps({ s }: { s: Situation }) {
  const t = (iso?: string | null) => (iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "");
  const firstMission = [...s.missions].sort((a, b) => a.created_at.localeCompare(b.created_at))[0];
  const alert = s.alerts.find((a) => a.status === "active");
  const steps = [
    { label: "Detected", at: s.incident?.first_seen, done: !!s.incident },
    { label: "Assessed", at: s.op?.updated_at && s.incident ? s.incident.first_seen : null, done: !!s.op },
    { label: "Planned", at: firstMission?.created_at, done: s.missions.length > 0 },
    { label: s.approvals.length ? "Waiting for you" : "Approved", at: null, done: !!s.incident && !s.approvals.length && s.missions.length > 0, now: s.approvals.length > 0 },
    { label: "People alerted", at: alert?.sent_at, done: !!alert },
  ];
  const current = steps.findIndex((x) => !x.done);
  const W = 600, step = W / (steps.length - 1);
  return (
    <svg className="graphic" viewBox={`-50 0 ${W + 100} 70`} width="100%" style={{ maxWidth: 760, height: 76, display: "block", margin: "0 auto" }} role="img"
      aria-label={`Response: ${steps.map((x) => `${x.label} ${x.done ? "done" : "not yet"}`).join(", ")}`}>
      <line x1={0} x2={W} y1={18} y2={18} stroke="var(--line)" strokeWidth={4} strokeLinecap="round" />
      {current !== 0 && <line x1={0} x2={(current < 0 ? steps.length - 1 : current) * step} y1={18} y2={18} stroke="var(--ok)" strokeWidth={4} strokeLinecap="round" />}
      {steps.map((x, i) => {
        const isNow = i === current;
        const fill = x.done ? "var(--ok)" : isNow ? (x.now ? "var(--warn-fill, var(--warn))" : "var(--accent)") : "var(--panel)";
        return (
          <g key={x.label} transform={`translate(${i * step},0)`}>
            <circle cx={0} cy={18} r={9} fill={fill} stroke={x.done || isNow ? fill : "var(--line)"} strokeWidth={2} />
            {x.done && <path d="M-4 18l3 3 5-6" stroke="#fff" strokeWidth={2} fill="none" strokeLinecap="round" />}
            <text x={0} y={46} fontSize={13} textAnchor="middle" fill={isNow ? "var(--ink)" : "var(--mut)"} fontWeight={isNow ? 600 : 400}>{x.label}</text>
            <text x={0} y={63} fontSize={11} textAnchor="middle" fill="var(--mut)">{x.done ? t(x.at) : isNow ? "now" : ""}</text>
          </g>
        );
      })}
    </svg>
  );
}

// ---------------------------------------------------------------------------- people and shelters

export function PeopleMoved({ s }: { s: Situation }) {
  const { total, sheltered, moving } = s.people;
  if (!total) return <div className="empty-state">No evacuation is planned.</div>;
  const toReach = Math.max(0, total - sheltered - moving);
  const parts = [
    { n: sheltered, label: "In a shelter", color: "var(--ok)" },
    { n: moving, label: "On the way", color: "var(--water)" },
    { n: toReach, label: "Not reached yet", color: "var(--warn-fill, var(--warn))" },
  ];
  let x = 0;
  return (
    <div>
      <div style={{ display: "flex", alignItems: "baseline", gap: 8, marginBottom: 8 }}>
        <span style={{ fontSize: 28, fontWeight: 600 }}>{total}</span><span className="muted">people planned to move</span>
      </div>
      <svg className="graphic" viewBox="0 0 400 22" width="100%" height={22} role="img" aria-label={parts.map((p) => `${p.n} ${p.label}`).join(", ")}>
        {parts.map((p) => {
          const w = (p.n / total) * 400; const el = w > 0 ? <rect key={p.label} x={x} y={0} width={Math.max(0, w - 2)} height={22} rx={3} fill={p.color} /> : null; x += w; return el;
        })}
      </svg>
      <div className="legend-row">{parts.map((p) => <span key={p.label}><i style={{ background: p.color }} />{p.n} {p.label.toLowerCase()}</span>)}</div>
      <p className="sm muted" style={{ margin: "8px 0 0" }}>From the teams' mission tickets, so it counts only what teams have reported.</p>
    </div>
  );
}

export function ShelterBars({ s }: { s: Situation }) {
  const shelters = (s.map?.shelters ?? []).filter((x) => x.capacity > 0);
  if (!shelters.length) return <div className="empty-state">No shelters on record.</div>;
  return (
    <div style={{ display: "grid", gap: 12 }}>
      {shelters.map((x) => {
        const used = x.occupancy ?? x.expected ?? 0, pct = used / x.capacity;
        const color = pct > 1 ? "var(--bad)" : pct >= 0.85 ? "var(--warn-fill, var(--warn))" : "var(--ok)";
        return (
          <div key={x.id}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 4 }}>
              <span>{x.name}</span><span className="muted">{used} / {x.capacity} {x.occupancy == null ? "expected" : "inside"}</span>
            </div>
            <svg className="graphic" viewBox="0 0 300 10" width="100%" height={10} role="img" aria-label={`${x.name} ${Math.round(pct * 100)} percent of capacity`}>
              <rect x={0} y={0} width={300} height={10} rx={5} fill="var(--panel2)" stroke="var(--line)" />
              <rect x={0} y={0} width={Math.min(1, pct) * 300} height={10} rx={5} fill={color} />
            </svg>
          </div>
        );
      })}
      <p className="sm muted" style={{ margin: 0 }}>Expected counts come from the plan; a shelter reports who is inside when it can.</p>
    </div>
  );
}

// ---------------------------------------------------------------------------- areas, teams, roads

export function AreaRisk({ s }: { s: Situation }) {
  const areas = s.map?.areas ?? [];
  if (!areas.length) return <div className="empty-state">No areas on record.</div>;
  const max = Math.max(...areas.map((a) => a.population));
  const tone: Record<string, string> = { severe: "var(--bad)", warning: "var(--hot)", watch: "var(--warn)" };
  return (
    <div style={{ display: "grid", gap: 10 }}>
      {areas.map((a) => (
        <div key={a.id}>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 4, gap: 8 }}>
            <span>{a.name}</span>
            <span className={`chip ${a.level === "severe" ? "bad" : a.level === "warning" || a.level === "watch" ? "warn" : ""}`}>{a.level || "normal"}</span>
          </div>
          <svg className="graphic" viewBox="0 0 300 14" width="100%" height={14} role="img" aria-label={`${a.name}: ${a.population} people, ${a.vulnerable} vulnerable`}>
            <rect x={0} y={0} width={(a.population / max) * 300} height={14} rx={3} fill={tone[a.level] ?? "var(--water)"} opacity={0.35} />
            <rect x={0} y={0} width={(a.vulnerable / max) * 300} height={14} rx={3} fill={tone[a.level] ?? "var(--water)"} />
          </svg>
          <div className="sm muted" style={{ marginTop: 2 }}>{a.population.toLocaleString()} people, {a.vulnerable.toLocaleString()} vulnerable (darker)</div>
        </div>
      ))}
    </div>
  );
}

export function TeamsAndRoads({ s }: { s: Situation }) {
  const teams = s.map?.teams ?? [];
  const busy = teams.filter((t) => t.busy).length;
  const roads = s.map?.edges.length ?? 0, closed = s.map?.likely_closed ?? 0;
  const confirmed = s.reports.filter((r) => r.status === "confirmed" && r.kind === "road_blocked").length;
  const Ring = ({ part, whole, color, label }: { part: number; whole: number; color: string; label: string }) => {
    const r = 30, c = 2 * Math.PI * r, f = whole ? part / whole : 0;
    return (
      <div style={{ display: "grid", justifyItems: "center", gap: 4 }}>
        <svg className="graphic" viewBox="0 0 80 80" width={84} height={84} role="img" aria-label={`${part} of ${whole} ${label}`}>
          <circle cx={40} cy={40} r={r} fill="none" stroke="var(--panel2)" strokeWidth={10} />
          <circle cx={40} cy={40} r={r} fill="none" stroke={color} strokeWidth={10} strokeDasharray={`${f * c} ${c}`} transform="rotate(-90 40 40)" strokeLinecap="butt" />
          <text x={40} y={45} fontSize={16} fontWeight={600} textAnchor="middle" fill="var(--ink)">{part}</text>
        </svg>
        <span className="sm muted" style={{ textAlign: "center" }}>{label}<br />of {whole}</span>
      </div>
    );
  };
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-around", gap: 8 }}>
        <Ring part={busy} whole={teams.length} color="var(--water)" label="teams busy" />
        <Ring part={closed} whole={roads} color="var(--bad)" label="road segments likely closed" />
      </div>
      <p className="sm muted" style={{ margin: "8px 0 0" }}>Roads are inferred from river readings{confirmed ? ` and ${confirmed} confirmed field report${confirmed > 1 ? "s" : ""}` : ""}; teams are the demo fleet.</p>
    </div>
  );
}

// ---------------------------------------------------------------------------- freshness

const SOURCE: Record<string, string> = { "lk-irrigation": "River gauge", "open-meteo": "Weather model", bench: "Bench sensor" };

export function Freshness({ s }: { s: Situation }) {
  const now = Date.now();
  const rows: { name: string; at: number | null; staleMin: number }[] = [];
  for (const x of s.sensors) {
    if (!x.observed_at) continue;
    const hourly = x.node_id.startsWith("lk-irrigation/") || x.node_id.startsWith("open-meteo/");
    const src = (SOURCE[x.node_id.split("/")[0]] ?? friendly(x.node_id)) + (x.node_id.endsWith("-live") ? " (live)" : x.node_id.startsWith("lk-irrigation/") ? " (replay)" : "");
    rows.push({ name: `${src}, ${x.sensor_type.replace(/_/g, " ")}`, at: x.observed_at * 1000, staleMin: hourly ? 120 : 5 });
  }
  const rep = s.reports[0];
  if (rep) rows.push({ name: "Latest field report", at: Date.parse(rep.created_at), staleMin: 24 * 60 });
  if (!rows.length) return <div className="empty-state">No source has reported yet.</div>;
  const label = (m: number) => (m < 90 ? `${Math.round(m)} min` : m < 48 * 60 ? `${Math.round(m / 60)} h` : `${Math.round(m / 1440)} days`);
  return (
    <div style={{ display: "grid", gap: 10 }}>
      {rows.slice(0, 6).map((r) => {
        const age = r.at ? Math.max(0, (now - r.at) / 60000) : Infinity, f = Math.min(1, age / (r.staleMin * 2)), stale = age > r.staleMin;
        return (
          <div key={r.name} style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) 120px 70px", gap: 10, alignItems: "center", fontSize: 13 }}>
            <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{r.name}</span>
            <svg className="graphic" viewBox="0 0 120 8" width={120} height={8} aria-hidden>
              <rect x={0} y={0} width={120} height={8} rx={4} fill="var(--panel2)" />
              <rect x={0} y={0} width={Math.max(4, f * 120)} height={8} rx={4} fill={stale ? "var(--bad)" : "var(--ok)"} />
            </svg>
            <span style={{ color: stale ? "var(--bad)" : "var(--mut)" }}>{label(age)}</span>
          </div>
        );
      })}
      <p className="sm muted" style={{ margin: 0 }}>How long ago each source last reported. Red means older than it should be. In a drill, times are the drill's.</p>
    </div>
  );
}

// ---------------------------------------------------------------------------- missions board

export const LANES = [
  { key: "created", label: "Waiting for a team" },
  { key: "acknowledged", label: "Team confirmed" },
  { key: "in_progress", label: "Under way" },
  { key: "completed", label: "Done" },
];

export function missionPlace(m: Mission) {
  return `${friendly(m.team)} to ${friendly(m.destination) || "the destination"}`;
}
