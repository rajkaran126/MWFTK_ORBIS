import { useMission } from "../providers/MissionProvider";
import { formatSimTime } from "../utils/format";

/** Genuine connection/presence indicators — every value comes from server state. */
export function StatusBadges() {
  const { connection, session, presence, latencyMs, stale, clock } = useMission();
  const live = connection === "open";
  // Presence is only known while connected; never show a stale "online".
  const peer = (n?: number) => (!live ? "unknown" : n ? "online" : "offline");
  const dot = (on: boolean) => <span className={`dot ${on ? "on" : "off"}`} aria-hidden />;
  return (
    <ul className="status-badges" aria-label="Mission status">
      <li>{dot(connection === "open")}Server: {connection}</li>
      <li>Session: {session?.session_id ?? "—"}</li>
      <li>{dot(live && !!presence.simulator)}Simulator {peer(presence.simulator)}</li>
      <li>{dot(live && !!presence.ground_station)}Ground station {peer(presence.ground_station)}</li>
      <li>Latency: {latencyMs == null ? "N/A" : `${latencyMs.toFixed(1)} ms`}</li>
      <li>{dot(!stale)}{stale ? "State stale" : "State live"}</li>
      <li>Sim: {clock ? `${formatSimTime(clock.sim_time)} · ${clock.running ? `${clock.time_scale}×` : "paused"}` : "N/A"}</li>
      <li>Gen {session?.generation ?? "—"}</li>
      <li>SW-5</li>
    </ul>
  );
}
