import { Link } from "react-router-dom";
import { useMission } from "../providers/MissionProvider";
import type { Vec3 } from "../types/mission";
import { formatSimTime, simUtc } from "../utils/format";

const R_EARTH = 6378.137;
const len = (v: Vec3) => Math.hypot(v[0], v[1], v[2]);
const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const fmt = (v: Vec3, d = 3) => v.map((c) => c.toFixed(d)).join(", ");

/** Authoritative orbital state as received from the server (practice copy — not spacecraft telemetry). */
export function StateReadout({ compact = false }: { compact?: boolean }) {
  const { session, clock, objects, stale } = useMission();
  if (!session || !clock) return <section className="gs-panel"><p className="muted">Waiting for the mission server…</p></section>;
  const meta = Object.fromEntries(session.objects_meta.map((m) => [m.object_id, m]));
  const [a, b] = objects;
  const sep = a && b ? len(sub(a.r_km, b.r_km)) : null;
  const relV = a && b ? len(sub(a.v_km_s, b.v_km_s)) : null;

  return (
    <section className={`gs-panel readout${stale ? " is-stale" : ""}`} aria-label="Orbital state">
      <header className="readout-head">
        <div>
          <h2>{session.scenario?.name ?? "No scenario"}</h2>
          <p className="muted">
            <span className="tag">{session.operating_mode === "live_monitoring" ? "LIVE · PUBLIC ORBIT DATA" : "PRACTICE COPY"}</span> {session.frame.name} · {session.frame.position_unit}, {session.frame.velocity_unit}
            {stale && <span className="tag warn">STALE — last known state</span>}
          </p>
        </div>
        <dl className="kv">
          <div><dt>Sim time</dt><dd className="mono">{formatSimTime(clock.sim_time)}</dd></div>
          <div><dt>UTC (simulated)</dt><dd className="mono">{session.scenario ? simUtc(session.scenario.epoch_utc, clock.sim_time) : "N/A"}</dd></div>
          <div><dt>Rate</dt><dd className="mono">{clock.running ? `${clock.time_scale}×` : "paused"}</dd></div>
          <div><dt>Separation</dt><dd className="mono">{sep === null ? "N/A" : `${sep.toFixed(3)} km`}</dd></div>
          <div><dt>Relative speed</dt><dd className="mono">{relV === null ? "N/A" : `${relV.toFixed(3)} km/s`}</dd></div>
        </dl>
      </header>
      {!compact && (
        <table className="obj-table">
          <thead><tr><th>Object</th><th>Role</th><th>r (km)</th><th>v (km/s)</th><th>Alt (km)</th><th>|v| (km/s)</th><th>Inc (°)</th><th>Period (min)</th></tr></thead>
          <tbody>
            {objects.map((o) => {
              const m = meta[o.object_id];
              return (
                <tr key={o.object_id} className={session.selected_object === o.object_id ? "sel" : ""}>
                  <td>{m?.name ?? o.object_id}</td>
                  <td>{m?.role ?? "N/A"}</td>
                  <td className="mono">{fmt(o.r_km, 2)}</td>
                  <td className="mono">{fmt(o.v_km_s, 4)}</td>
                  <td className="mono">{(len(o.r_km) - R_EARTH).toFixed(2)}</td>
                  <td className="mono">{len(o.v_km_s).toFixed(4)}</td>
                  <td className="mono">{m ? m.summary.inclination_deg.toFixed(2) : "N/A"}</td>
                  <td className="mono">{m?.summary.period_s ? (m.summary.period_s / 60).toFixed(2) : "N/A"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      <p className="muted small">Altitude is above the WGS-84 equatorial radius (not geodetic). Inclination and period are from the scenario's initial orbit. Two-body propagation; perturbations arrive in Phase 03.</p>
    </section>
  );
}

export function EventFeed() {
  const { session } = useMission();
  const events = session?.events ?? [];
  const restored = events.filter((e) => e.restored).length;
  return (
    <section className="gs-panel" aria-label="Recent events">
      <header className="panel-head"><h2>Recent events</h2><Link to="/ground-station/logs" className="btn">Open event log</Link></header>
      {!session ? <p className="muted">Waiting for the mission server (pair this laptop to see the live log).</p>
        : events.length === 0 ? <p className="muted">No events recorded yet.</p> : (<>
        {restored > 0 && <p className="muted small">{restored} earlier event{restored === 1 ? "" : "s"} reloaded from Supabase (marked ↺).</p>}
        <ol className="events">
          {[...events].reverse().slice(0, 12).map((e, i) => (
            <li key={`${e.event_id ?? e.wall_time}-${i}`} className={e.restored ? "restored" : undefined}>
              <span className="mono muted">{e.restored ? "↺ " : ""}{new Date(e.wall_time * 1000).toLocaleTimeString()}</span>
              <span className="mono">{formatSimTime(e.sim_time)}</span>
              <b>{e.kind}</b>
              <span>{e.message}</span>
            </li>
          ))}
        </ol>
      </>)}
    </section>
  );
}
