import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { OrbitalScene, QUALITY, CAMERA_MODES, type CameraMode, type Overlays, type PerfSample } from "../rendering/OrbitalScene";
import { ErrorBoundary, webglAvailable } from "../components/ErrorBoundary";
import { EventFeed } from "../components/StateReadout";
import { useMission, useMissionCommand } from "../providers/MissionProvider";
import { useReadiness } from "../hooks/useReadiness";
import { formatSimTime } from "../utils/format";
import { RangeChart } from "./RangeChart";
import type { Vec3 } from "../types/mission";

const R_EARTH = 6378.137;
const len = (v: Vec3) => Math.hypot(v[0], v[1], v[2]);
const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const vec = (v: Vec3, d: number) => `[${v.map((c) => c.toFixed(d)).join(", ")}]`;
const COMPACT = { ...QUALITY.low, label: "Compact", dpr: 1, segments: 64, stars: 1500, clouds: false };
const OVERLAYS: Overlays = { labels: false, trajectories: true, velocity: false, tca: true, uncertainty: false };

function Kpi({ label, value, note }: { label: string; value: React.ReactNode; note?: string }) {
  return (
    <div className="kpi">
      <span>{label}</span>
      <b>{value}</b>
      {note && <small>{note}</small>}
    </div>
  );
}

export function EmptyState({ title, body, phase }: { title: string; body: string; phase: string }) {
  return (
    <section className="gs-panel empty">
      <h2>{title}</h2>
      <p>{body}</p>
      <span className="tag">Arrives in {phase}</span>
    </section>
  );
}

function CompactView() {
  const mission = useMission();
  const send = useMissionCommand();
  const perf = useRef<PerfSample>({ fps: 0, minFps: 0, p95FrameMs: 0, frames: 0 });
  const [mode, setMode] = useState<CameraMode>("global");
  const [gl] = useState(webglAvailable);
  const canCommand = mission.connection === "open" && !mission.stale;
  return (
    <section className="gs-panel viewport-panel" aria-label="Synchronized orbital view">
      <header className="panel-head">
        <h2>Synchronized orbital view</h2>
        <div className="panel-tools">
          <select aria-label="Local camera" value={mode} onChange={(e) => setMode(e.target.value as CameraMode)}>
            {CAMERA_MODES.filter((c) => c.id !== "free").map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select>
          <button className="btn" disabled={!canCommand}
            onClick={() => send("REQUEST_CAMERA", { mode })}>Request on simulator</button>
        </div>
      </header>
      {/* A wheel over this small view scrolls the page instead of diving the camera to the ground (pinch still zooms). */}
      <div className="viewport" onWheelCapture={(e) => { if (!e.ctrlKey) e.stopPropagation(); }}>
        {gl ? (
          <ErrorBoundary fallback={(e) => <p className="vp-msg">3D view failed: {e.message}</p>}>
            <OrbitalScene mission={mission} mode={mode} quality={COMPACT} overlays={OVERLAYS} perf={perf} compact />
          </ErrorBoundary>
        ) : <p className="vp-msg">WebGL unavailable — telemetry below remains live.</p>}
        <span className="vp-tag">Same server state as the simulator · reduced graphics · objects enlarged, not to scale</span>
      </div>
    </section>
  );
}

function Telemetry() {
  const { session, objects, clock, stale } = useMission();
  const [selId, setSelId] = useState<string | null>(null);
  const send = useMissionCommand();
  if (!session || !clock) return <section className="gs-panel"><p className="muted">Waiting for the mission server…</p></section>;
  if (!session.scenario) return <section className="gs-panel"><header className="panel-head"><h2>Practice copy</h2></header>
    <p className="muted">No practice copy loaded. Real satellites and debris are on Live Monitoring; open “Plan avoidance” on a
      close approach in the Simulator to make a practice copy.</p></section>;
  const meta = session.objects_meta;
  const id = selId ?? session.selected_object ?? objects[0]?.object_id;
  const o = objects.find((x) => x.object_id === id);
  const m = meta.find((x) => x.object_id === id);
  const other = objects.find((x) => x.object_id !== id);
  const conj = session.conjunction;
  const row = (k: string, v: React.ReactNode) => <div><dt>{k}</dt><dd className="mono">{v}</dd></div>;
  return (
    <section className={`gs-panel telemetry${stale ? " is-stale" : ""}`} aria-label="Practice copy state">
      <header className="panel-head">
        <h2>Practice copy state</h2>
        <span className="tag">FROM REAL ORBIT DATA · NOT ON-BOARD TELEMETRY</span>
      </header>
      <div className="seg obj-seg">
        {meta.map((x) => (
          <button key={x.object_id} className={x.object_id === id ? "on" : ""}
            onClick={() => { setSelId(x.object_id); send("SELECT_OBJECT", { object_id: x.object_id }); }}>{x.object_id}</button>
        ))}
      </div>
      {o && m && (
        <dl className="tele">
          {row("Object", `${m.name} (${m.role})`)}
          {row("Frame", session.frame.name)}
          {row("Position r (km)", vec(o.r_km, 1))}
          {row("Velocity v (km/s)", vec(o.v_km_s, 3))}
          {row("Altitude", `${(len(o.r_km) - R_EARTH).toFixed(2)} km`)}
          {row("Inclination", `${m.summary.inclination_deg.toFixed(2)}°`)}
          {row("Orbital period", m.summary.period_s ? `${(m.summary.period_s / 60).toFixed(2)} min` : "N/A")}
          {row("Relative velocity", other ? `${len(sub(o.v_km_s, other.v_km_s)).toFixed(3)} km/s (now)` : "N/A")}
          {row("Est. closest approach", conj ? `${conj.miss_km.toFixed(3)} km` : "N/A")}
          {row("TCA", conj ? `T+${conj.tca_s.toFixed(1)} s (${formatSimTime(conj.tca_s)})` : "N/A")}
          {row("Covariance", session.scenario.covariance ? "assumed (for the collision chance)" : "N/A — not published for real objects")}
          {row("Provenance", session.scenario ? `${session.scenario.provenance} · ${session.scenario.scenario_id}` : "N/A")}
        </dl>
      )}
      {stale && <p className="warn-text">Showing last known state — connection stale.</p>}
    </section>
  );
}

function PredictionHistory() {
  const { session } = useMission();
  const preds = [...(session?.predictions ?? [])].reverse().slice(0, 6);
  return (
    <section className="gs-panel">
      <header className="panel-head"><h2>Prediction history</h2><Link to="/ground-station/prediction" className="btn">Open AI prediction</Link></header>
      {preds.length === 0 ? <p className="muted">No model predictions run in this session yet. Predictions use historical CDM events (not the practice copy).</p> : (
        <table className="log-table"><thead><tr><th>Event</th><th>Horizon</th><th>Model</th><th>Predicted log10</th><th>P(dangerous)</th><th>Split</th></tr></thead>
          <tbody>{preds.map((p) => (
            <tr key={p.prediction_id}><td className="mono">{p.event_id}</td><td>{p.horizon_days} d</td><td>{p.model_version}</td>
              <td className="mono">{p.predicted_final_log10_risk.toFixed(2)}</td><td className="mono">{p.danger_probability_calibrated.toFixed(2)}</td>
              <td>{p.in_sample ? `${p.split} (in-sample)` : "test"}</td></tr>))}</tbody></table>
      )}
    </section>
  );
}

const OUTCOME_CHIP: Record<string, string> = { NO_MANOEUVRE: "pass", HUMAN_REVIEW: "warn", MANOEUVRE_ASSESSMENT: "fail" };

/** Phase 06 state at a glance: latest decision, manoeuvre candidates and simulated executions (this scenario run). */
function DecisionStatus() {
  const { session } = useMission();
  const decisions = session?.decisions ?? [], cands = session?.candidates ?? [], done = session?.manoeuvres ?? [];
  const last = decisions.length ? decisions[decisions.length - 1] : null;
  const count = (st: string) => cands.filter((c) => c.status === st).length;
  return (
    <section className="gs-panel">
      <header className="panel-head"><h2>Decision status</h2><Link to="/ground-station/decision" className="btn">Open Decision Center</Link></header>
      {!session ? <p className="muted">Waiting for the mission server (pair this laptop to see the live state).</p> : !last ? (
        <p className="muted">No decision yet in this scenario run. Open the Decision Center to assess the conjunction; candidates and operator authorisations then appear here.</p>
      ) : (<>
        <p><span className={`chip chip-${OUTCOME_CHIP[last.outcome] ?? "info"}`}>{last.outcome.replace(/_/g, " ")}</span>{" "}
          <span className="muted small">at sim {formatSimTime(last.sim_time)} · {decisions.length} decision{decisions.length === 1 ? "" : "s"} this run · recommendation only, never executed automatically</span></p>
        {last.reasons?.length ? <ul className="small">{last.reasons.slice(0, 3).map((r, i) => <li key={i}><b>{r.check}</b>: {r.detail}</li>)}</ul> : null}
        <table className="kv-table"><tbody>
          <tr><th>Candidates</th><td className="mono">{cands.length} generated · {count("validated")} validated · {count("approved")} approved · {count("rejected")} rejected</td></tr>
          <tr><th>Simulated executions</th><td className="mono">{done.length}{done.length ? ` · miss ${done[done.length - 1].miss_before_km.toFixed(3)} → ${done[done.length - 1].miss_after_km.toFixed(3)} km` : ""}</td></tr>
          <tr><th>Δv used</th><td className="mono">{(session.dv_used_m_s ?? 0).toFixed(3)} m/s</td></tr>
        </tbody></table>
      </>)}
    </section>
  );
}

export function MissionOverview() {
  const { session, objects, clock, live: liveState } = useMission();
  const ready = useReadiness();
  const isLive = session?.operating_mode === "live_monitoring";
  const catalogue = liveState?.payload.r_km.length ?? 0;
  const screening = session?.live?.screening as { selected: number; events: { miss_km: number }[] } | null | undefined;
  const conj = session?.conjunction;
  const active = conj && clock ? conj.tca_s >= clock.sim_time : false;
  const models = ready && ready !== "error" ? ready.components.models?.status === "ok" : false;
  const lastDecision = session?.decisions?.length ? session.decisions[session.decisions.length - 1] : null;
  const pendingReviews = (session?.candidates ?? []).filter((c) => c.status === "validated" && c.generation === session?.generation).length
    + (lastDecision?.outcome === "HUMAN_REVIEW" ? 1 : 0);
  return (
    <div className="overview">
      <div className="kpis">
        {isLive ? <>
          <Kpi label="Tracked objects" value={catalogue || "—"} note="live public catalogue" />
          <Kpi label="Close approaches < 50 km" value={screening ? screening.events.length : "—"}
            note={screening ? `NORAD ${screening.selected} · next 24 h · ${screening.events.filter((e) => e.miss_km < 5).length} under 5 km` : "select a satellite in the Simulator"} />
        </> : <>
          <Kpi label="Tracked objects" value={session ? objects.length : "—"} note="practice copy" />
          <Kpi label="Active conjunctions" value={session ? (active ? 1 : 0) : "—"} note={conj ? (active ? "TCA ahead" : "TCA passed") : undefined} />
        </>}
        <Kpi label="Latest decision" value={lastDecision ? lastDecision.outcome.replace(/_/g, " ").toLowerCase() : "—"} note={lastDecision ? "recommendation only" : "not assessed"} />
        <Kpi label="Pending operator reviews" value={session ? pendingReviews : "—"} note={session ? `${(session.candidates ?? []).filter((c) => c.status === "approved").length} approved burn(s) scheduled` : undefined} />
        <Kpi label="Simulation time" value={clock ? <span className="mono">{formatSimTime(clock.sim_time)}</span> : "—"} note={clock ? (clock.running ? `${clock.time_scale}× running` : "paused") : undefined} />
        <Kpi label="Model availability" value={ready === null ? "…" : models ? "Ready" : "Not available"} note={models ? "CDM risk models loaded" : ready && ready !== "error" ? ready.components.models?.detail ?? undefined : undefined} />
      </div>
      <div className="ov-main">
        <CompactView />
        <Telemetry />
      </div>
      <div className="ov-lower">
        <section className="gs-panel">
          <header className="panel-head"><h2>Range evolution</h2>{conj && <span className="muted small">computed from server two-body states · refined TCA marked</span>}</header>
          {conj && clock ? <RangeChart conj={conj} simTime={clock.sim_time} /> : <p className="muted">{isLive ? "Live mode: close approaches for the selected satellite are listed in the Simulator's Context panel. This chart fills in when a practice copy is loaded." : "No conjunction in this practice copy."}</p>}
        </section>
        <PredictionHistory />
        <DecisionStatus />
        <EventFeed />
      </div>
    </div>
  );
}
