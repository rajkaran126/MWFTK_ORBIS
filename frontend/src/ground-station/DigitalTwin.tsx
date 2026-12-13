import { useState } from "react";
import { useMission, useMissionCommand } from "../providers/MissionProvider";
import type { Candidate } from "../types/mission";
import { formatSimTime } from "../utils/format";
import { fmtPc, PC_UNAVAILABLE, STATUS_LABEL, STATUS_TONE } from "./phase06";
import { TwinIntelligence } from "./TwinIntelligence";

// Demonstration presets (burn offset from the current sim time, delta-v in the primary's RTN frame, m/s).
// Outcomes are NOT hard-coded: every preset is propagated and validated by the server like any custom candidate.
const PRESETS: { label: string; lead: number; dv: [number, number, number] }[] = [
  { label: "In-track +0.6 m/s, in 2 min", lead: 120, dv: [0, 0.6, 0] },
  { label: "In-track +0.1 m/s, in 10 min", lead: 600, dv: [0, 0.1, 0] },
  { label: "In-track +3 m/s, in 2 min", lead: 120, dv: [0, 3, 0] },
  { label: "Radial +0.5 m/s, in 10 min", lead: 600, dv: [0.5, 0, 0] },
];

/** Orbital digital twin: hypothetical manoeuvres evaluated without touching the active orbit; operator approval. */
export function DigitalTwin() {
  const state = useMission();
  const sendCommand = useMissionCommand();
  const s = state.session;
  const clock = state.clock;
  const now = clock?.sim_time ?? 0;
  const [clockMsg, setClockMsg] = useState<string | null>(null);
  const [burn, setBurn] = useState<string>("");
  const [dv, setDv] = useState<[string, string, string]>(["0", "0.6", "0"]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [approving, setApproving] = useState<string | null>(null);
  const [token, setToken] = useState("");
  const [ack, setAck] = useState(false);
  if (!s) return <section className="gs-panel"><h1>Orbital Digital Twin</h1><p className="muted">Waiting for the mission server…</p></section>;

  const conj = s.conjunction;
  const policy = s.policy ?? {};
  const budget = Number(policy.total_dv_budget_m_s ?? 0);
  const used = s.dv_used_m_s ?? 0;
  const cands = [...(s.candidates ?? [])].reverse();

  const simulate = async (lead?: number, vec?: [number, number, number]) => {
    const t = lead !== undefined ? Math.round(now + lead) : Number(burn || Math.round(now + 120));
    const v = vec ?? (dv.map(Number) as [number, number, number]);
    if (lead !== undefined && vec) { setBurn(String(t)); setDv(vec.map(String) as [string, string, string]); }
    setBusy(true); setMsg(null);
    const r = await sendCommand("SIMULATE_CANDIDATE", { manoeuvre_time_s: t, delta_v_rtn_m_s: v });
    setBusy(false);
    if (!r.ok) setMsg(r.reason ?? "rejected");
  };
  const approve = async (c: Candidate) => {
    setMsg(null);
    const r = await sendCommand("APPROVE_MANOEUVRE", { candidate_id: c.candidate_id, operator_token: token }, { bindGeneration: true });
    if (r.ok) { setApproving(null); setToken(""); setAck(false); } else setMsg(`Approval refused: ${r.reason}`);
  };
  const clockCmd = async (type: "PLAY" | "PAUSE" | "SET_TIME_SCALE", payload: Record<string, unknown> = {}) => {
    setClockMsg(null);
    const r = await sendCommand(type, payload);
    if (!r.ok) setClockMsg(r.reason ?? "rejected");
  };
  const reject = async (c: Candidate) => {
    const r = await sendCommand("REJECT_MANOEUVRE", { candidate_id: c.candidate_id });
    if (!r.ok) setMsg(r.reason ?? "rejected");
  };

  return (
    <div className="pred">
      <section className="gs-panel">
        <header className="panel-head">
          <h1>Orbital Digital Twin</h1>
          <span className="tag">HYPOTHETICAL · ACTIVE ORBIT UNCHANGED UNTIL AN APPROVED BURN EXECUTES (SIMULATED)</span>
        </header>
        <div className="kpis">
          <div className="kpi"><span>Active closest approach</span><b className="mono">{conj ? `${conj.miss_km.toFixed(3)} km` : "—"}</b></div>
          <div className="kpi"><span>TCA</span><b className="mono">{conj ? formatSimTime(conj.tca_s) : "—"}</b></div>
          <div className="kpi"><span>Collision probability</span><b className="mono">{conj ? fmtPc(conj.collision_probability) : "—"}</b></div>
          <div className="kpi"><span>Delta-v used / budget</span><b className="mono">{used.toFixed(3)} / {budget.toFixed(1)} m/s</b></div>
        </div>
        {conj && conj.collision_probability === null && <p className="warn-text small">{PC_UNAVAILABLE} Miss distance alone is never converted into a probability.</p>}
        {s.operating_mode === "simulation" && <div className="panel-tools">
          <span className="mono">Simulation clock {formatSimTime(now)} · {clock?.running ? `${clock.time_scale}× running` : "paused"}</span>
          <button className="btn primary" disabled={state.stale} onClick={() => clockCmd(clock?.running ? "PAUSE" : "PLAY")}>{clock?.running ? "❚❚ Pause" : "▶ Play"}</button>
          <label className="small">Speed <select value={clock?.time_scale ?? 1} disabled={state.stale}
            onChange={(e) => clockCmd("SET_TIME_SCALE", { time_scale: Number(e.target.value) })}>
            {[1, 10, 60].map((x) => <option key={x} value={x}>{x}×</option>)}</select></label>
          <span className="muted small">An approved burn executes when the clock reaches its burn time.</span>
        </div>}
        {clockMsg && <p className="warn-text small">{clockMsg}</p>}
      </section>

      <section className="gs-panel">
        <h2>Candidate manoeuvre</h2>
        <p className="muted small">Burn time is simulation time (s since epoch; now {formatSimTime(now)}). Delta-v is in the primary's RTN frame at burn time:
          R radial, T in-track, N orbit-normal. The server clones the state, applies the delta-v, propagates numerically (SciPy DOP853) and validates.</p>
        <div className="panel-tools twin-form">
          <label>Burn at (s)<input type="number" value={burn} placeholder={String(Math.round(now + 120))} onChange={(e) => setBurn(e.target.value)} /></label>
          {(["R", "T", "N"] as const).map((ax, i) => (
            <label key={ax}>Δv {ax} (m/s)<input type="number" step="0.05" value={dv[i]}
              onChange={(e) => setDv((d) => d.map((x, j) => (j === i ? e.target.value : x)) as [string, string, string])} /></label>))}
          <button className="btn primary" disabled={busy || state.stale} onClick={() => simulate()}>{busy ? "Propagating…" : "Simulate candidate (preview)"}</button>
        </div>
        <div className="panel-tools">
          <span className="muted small">Presets:</span>
          {PRESETS.map((p) => <button key={p.label} className="btn" disabled={busy || state.stale} onClick={() => simulate(p.lead, p.dv)}>{p.label}</button>)}
          <button className="btn" onClick={() => sendCommand("REQUEST_CAMERA", { mode: "comparison" })}>Show comparison on simulator</button>
        </div>
        {msg && <p className="warn-text">{msg}</p>}
      </section>

      {!cands.length ? <section className="gs-panel"><p className="muted">No candidates yet. Candidate trajectories appear on both laptops as soon as they are simulated.</p></section>
        : cands.map((c) => (
        <section key={c.candidate_id} className={`gs-panel cand cand-${STATUS_TONE[c.status]}`}>
          <div className="decision-head">
            <div><b className="mono">{c.candidate_id}</b> <span className={`chip chip-${STATUS_TONE[c.status]}`}>{STATUS_LABEL[c.status]}</span></div>
            <span className="muted small">burn {formatSimTime(c.manoeuvre_time_s)} · |Δv| {c.delta_v_m_s.toFixed(3)} m/s · RTN [{c.delta_v_rtn_m_s.map((x) => x.toFixed(2)).join(", ")}] m/s
              · state {c.initial_state_ref.fingerprint} (rev {c.initial_state_ref.revision}, gen {c.generation})</span>
          </div>
          <table className="log-table compare"><thead><tr><th></th><th>Original</th><th>Revised (twin)</th></tr></thead>
            <tbody>
              <tr><td>Closest approach</td><td className="mono">{c.original.miss_km.toFixed(3)} km</td><td className="mono"><b>{c.revised.miss_km.toFixed(3)} km</b></td></tr>
              <tr><td>TCA</td><td className="mono">{formatSimTime(c.original.tca_s)}</td><td className="mono">{formatSimTime(c.revised.tca_s)}</td></tr>
              <tr><td>Collision probability</td><td className="mono">{fmtPc(c.original.collision_probability)}</td>
                <td className="mono">{c.revised.collision_probability === null ? <span className="warn-text">{PC_UNAVAILABLE}</span> : fmtPc(c.revised.collision_probability)}</td></tr>
            </tbody></table>
          <div className="constraints">{c.constraints.map((k) => (
            <span key={k.constraint} className={`chip chip-${k.passed ? "pass" : "fail"}`} title={`${k.detail} value ${JSON.stringify(k.value)} · limit ${JSON.stringify(k.limit)}`}>
              {k.passed ? "✓" : "✗"} {k.constraint.replace(/_/g, " ")}: {typeof k.value === "number" ? k.value : JSON.stringify(k.value)}</span>))}</div>
          <p className="muted small">{c.validation.map((v) => v.detail).join(" ")} {c.propagation} {c.validation_scope}</p>
          {c.status_detail && <p className="small">{c.status_detail}</p>}
          {c.status === "validated" && (approving === c.candidate_id ? (
            <div className="approve-box">
              <p className="small"><b>Operator authorisation.</b> Approving schedules a <b>simulated</b> burn at {formatSimTime(c.manoeuvre_time_s)} in the shared simulation.
                No command is sent to any real spacecraft. A validated candidate has only passed the represented simulation checks.</p>
              <label>Operator token <input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} /></label>
              <label className="small"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> I authorise this simulated manoeuvre</label>
              <button className="btn primary" disabled={!ack || !token || state.stale} onClick={() => approve(c)}>Confirm approval</button>
              <button className="btn" onClick={() => { setApproving(null); setToken(""); setAck(false); }}>Cancel</button>
            </div>
          ) : (
            <div className="panel-tools">
              <button className="btn primary" disabled={state.stale} onClick={() => { setApproving(c.candidate_id); setMsg(null); }}>Approve…</button>
              <button className="btn" disabled={state.stale} onClick={() => reject(c)}>Reject</button>
            </div>))}
          {c.status === "rejected_by_validation" && <div className="panel-tools"><button className="btn" onClick={() => reject(c)}>Dismiss (record operator rejection)</button></div>}
        </section>))}

      <TwinIntelligence />

      <section className="gs-panel">
        <h2>Simulated execution history</h2>
        {!s.manoeuvres?.length ? <p className="muted">No manoeuvre has been executed in this session.</p> : (
          <table className="log-table"><thead><tr><th>Candidate</th><th>Executed at</th><th>|Δv|</th><th>Miss before</th><th>Miss after</th><th>Twin predicted</th><th>Pc after</th></tr></thead>
            <tbody>{[...s.manoeuvres].reverse().map((m) => (
              <tr key={m.candidate_id}><td className="mono">{m.candidate_id}</td><td className="mono">{formatSimTime(m.executed_sim_time_s)}</td>
                <td className="mono">{m.delta_v_m_s.toFixed(3)} m/s</td><td className="mono">{m.miss_before_km.toFixed(3)} km</td>
                <td className="mono">{m.miss_after_km.toFixed(3)} km</td><td className="mono">{m.predicted_miss_km.toFixed(3)} km</td>
                <td className="mono">{fmtPc(m.collision_probability_after)}</td></tr>))}</tbody></table>)}
        <p className="muted small">Simulated execution only. Increased geometric separation does not by itself guarantee operational safety.</p>
      </section>
    </div>
  );
}
