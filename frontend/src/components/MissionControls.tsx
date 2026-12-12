import { useMission, useMissionCommand } from "../providers/MissionProvider";
import { TIME_SCALES } from "../types/mission";
import { formatSimTime } from "../utils/format";

/** Operator controls. Every action is a server command; the UI only reflects acknowledged state. */
export function MissionControls() {
  const { clock, session, stale, connection, lastCommand } = useMission();
  const send = useMissionCommand();
  const disabled = stale || connection !== "open" || !clock;
  const sc = session?.scenario;

  return (
    <section className="gs-panel controls" aria-label="Simulation controls">
      <div className="controls-row">
        <button className="btn primary" disabled={disabled} onClick={() => send(clock?.running ? "PAUSE" : "PLAY")}>
          {clock?.running ? "Pause" : "Play"}
        </button>
        <div className="seg" role="group" aria-label="Time acceleration">
          {TIME_SCALES.map((s) => (
            <button key={s} className={clock?.time_scale === s ? "on" : ""} disabled={disabled}
              onClick={() => send("SET_TIME_SCALE", { time_scale: s })}>{s}×</button>
          ))}
        </div>
        <select aria-label="Scenario" disabled={disabled} value={sc?.scenario_id ?? ""}
          onChange={(e) => send("LOAD_SCENARIO", { scenario_id: e.target.value })}>
          {session?.scenarios.map((s) => <option key={s.scenario_id} value={s.scenario_id}>{s.name}</option>)}
        </select>
        <button className="btn" disabled={disabled || !sc}
          onClick={() => send("SEEK_SIMULATION", { sim_time: Math.max(0, (sc?.design_tca_s ?? 0) - 120) })}>
          Jump to event (TCA − 2 min)
        </button>
        <button className="btn" disabled={disabled} onClick={() => send("RESET_SCENARIO", {}, { bindGeneration: true })}>Reset</button>
      </div>
      <div className="controls-row">
        <input type="range" aria-label="Timeline" className="timeline" disabled={disabled}
          min={0} max={clock?.duration ?? 0} step={1} value={clock?.sim_time ?? 0}
          onChange={() => {}} onMouseUp={(e) => send("SEEK_SIMULATION", { sim_time: Number((e.target as HTMLInputElement).value) })}
          onKeyUp={(e) => send("SEEK_SIMULATION", { sim_time: Number((e.target as HTMLInputElement).value) })} />
        <span className="mono">{clock ? `${formatSimTime(clock.sim_time)} / ${formatSimTime(clock.duration ?? 0)}` : "—"}</span>
      </div>
      <p className={`cmd-status ${lastCommand && !lastCommand.ok ? "err" : ""}`} aria-live="polite">
        {disabled ? (connection !== "open" ? "Disconnected — controls disabled until the mission server is reachable." : "State is stale — controls disabled.")
          : lastCommand ? `${lastCommand.type}: ${lastCommand.ok ? "acknowledged by server" : `rejected — ${lastCommand.reason}`}` : "Ready."}
      </p>
    </section>
  );
}
