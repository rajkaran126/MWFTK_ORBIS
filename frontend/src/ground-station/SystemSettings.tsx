import { PairSimulatorPanel } from "../components/MissionLink";
import { useMission } from "../providers/MissionProvider";
import { useReadiness } from "../hooks/useReadiness";

export function SystemSettings() {
  const { connection, session, latencyMs, seq, presence, stale } = useMission();
  const ready = useReadiness(5000);
  const row = (k: string, v: React.ReactNode) => <tr key={k}><th>{k}</th><td>{v}</td></tr>;
  return (
    <div className="settings">
      <PairSimulatorPanel />
      <section className="gs-panel">
        <h1>System settings</h1>
        <p className="muted small">Read-only status. Configuration lives in the server's <code>.env</code> (see <code>.env.example</code>).</p>
        <h2>Server components</h2>
        {ready === null ? <p className="muted">Checking…</p> : ready === "error" ? <p className="warn-text">Mission server unreachable.</p> : (
          <table className="kv-table"><tbody>
            {Object.entries(ready.components).map(([k, c]) => row(k, <><b className={c.status === "ok" ? "ok" : c.status === "error" ? "bad" : "warn"}>{c.status}</b>{c.detail ? <span className="muted"> — {c.detail}</span> : null}</>))}
            {row("Overall", ready.ready ? "ready" : "not ready")}
          </tbody></table>
        )}
      </section>
      <section className="gs-panel">
        <h2>This client</h2>
        <table className="kv-table"><tbody>
          {row("Role", "ground_station (operator)")}
          {row("Client id", session?.client_id ?? "—")}
          {row("Connection", `${connection}${stale ? " (stale)" : ""}`)}
          {row("Session / generation / revision", session ? `${session.session_id} / ${session.generation} / ${session.revision}` : "—")}
          {row("Last message seq", seq || "—")}
          {row("Heartbeat latency (½ RTT)", latencyMs == null ? "N/A" : `${latencyMs.toFixed(1)} ms`)}
          {row("Connected clients", Object.entries(presence).map(([r, n]) => `${r}: ${n}`).join(", ") || "—")}
          {row("Frame / units", session ? `${session.frame.name}; ${session.frame.position_unit}, ${session.frame.velocity_unit}; ${session.frame.time}` : "—")}
        </tbody></table>
      </section>
      <section className="gs-panel">
        <h2>Data and safety policy</h2>
        <ul className="policy">
          <li>Live monitoring uses real public orbit data (CelesTrak, Space-Track). Positions are SGP4 estimates, not on-board telemetry.</li>
          <li>Practice copies (Avoidance planner) start from real orbit data and are labelled; they never change live data or spacecraft.</li>
          <li>Historical CDM data (Phase 05) is kept distinct from practice copies.</li>
          <li>AI recommendations never execute manoeuvres; simulated execution requires explicit operator authorisation (Phase 06).</li>
          <li>No commands are ever sent to real spacecraft.</li>
        </ul>
      </section>
    </div>
  );
}
