import { useEffect, useState } from "react";
import { useMission, useMissionCommand } from "../providers/MissionProvider";
import { fmtClock, stageElapsed, STAGE_ORDER, STAGE_SCRIPT } from "../presentation/script";
import type { Candidate, MissionState } from "../types/mission";
import { formatSimTime } from "../utils/format";
import { fmtPc, OUTCOME_LABEL, OUTCOME_TONE, PC_UNAVAILABLE } from "./phase06";

function useTick(ms = 250) {
  const [, set] = useState(0);
  useEffect(() => { const id = setInterval(() => set((n) => n + 1), ms); return () => clearInterval(id); }, [ms]);
}

/** Ground-station side of the 150-s presentation. The server owns the stage; this page only displays and commands. */
export function PresentationMode() {
  useTick();
  const m = useMission();
  const send = useMissionCommand();
  const s = m.session;
  const p = s?.presentation;
  const [token, setToken] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (!s) return <section className="gs-panel"><h1>Presentation Mode</h1><p className="muted">Waiting for the mission server…</p></section>;

  const act = async (type: Parameters<typeof send>[0], payload: Record<string, unknown> = {}, bind = false) => {
    setMsg(null); setBusy(true);
    const r = await send(type, payload, { bindGeneration: bind });
    setBusy(false);
    if (!r.ok) setMsg(r.reason ?? "rejected");
    return r;
  };
  const start = () => act("START_PRESENTATION", { operator_token: token });
  const active = !!p?.active;
  const st = p?.state ?? "READY";
  const el = stageElapsed(m);
  const dur = p?.durations?.[st] ?? null;
  const total = (p?.active_elapsed_s ?? 0) + (active && !p?.paused && !p?.finished && m.presentationAt != null ? (performance.now() - m.presentationAt) / 1000 : 0);

  return (
    <div className="pres">
      <section className="gs-panel pres-bar">
        <div className="pres-controls">
          {!active ? (
            <>
              <label>Operator token <input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} /></label>
              <button className="btn primary" disabled={!token || busy || m.stale} onClick={start}>{busy ? "Preparing…" : "Start presentation"}</button>
              <span className="muted small">Starting preloads the scenarios, warms up genuine model inference and resets Scenario A to a fresh generation.</span>
            </>
          ) : (
            <>
              {p?.paused ? <button className="btn primary" onClick={() => act("RESUME_PRESENTATION")}>Resume</button>
                : <button className="btn" onClick={() => act("PAUSE_PRESENTATION")}>Pause</button>}
              <button className="btn" onClick={() => act("NEXT_PRESENTATION_STAGE")}>Next stage</button>
              <button className="btn" disabled={!token || busy} title={token ? "" : "enter the operator token to restart"} onClick={start}>Restart</button>
              {!token && <input className="pres-token" type="password" placeholder="token to restart" value={token} onChange={(e) => setToken(e.target.value)} />}
              <button className="btn" onClick={() => act("EXIT_PRESENTATION")}>Exit to Research Mode</button>
            </>
          )}
          <span className="pres-timer mono" title="stage time / target · total active time">
            {active ? `${fmtClock(el)}${dur ? ` / ${fmtClock(dur)}` : ""} · total ${fmtClock(total)}${p?.paused ? " · paused" : ""}${p?.finished ? " · finished" : ""}` : "not running"}
          </span>
        </div>
        {msg && <p className="warn-text">{msg}</p>}
        <ol className="pres-steps">{STAGE_ORDER.map((k) => {
          const i = STAGE_ORDER.indexOf(k), cur = STAGE_ORDER.indexOf(st);
          return <li key={k} className={!active ? "" : i < cur ? "done" : i === cur ? "now" : ""}>{STAGE_SCRIPT[k].title}</li>;
        })}</ol>
      </section>

      {active && <section className="gs-panel pres-narration"><span className="muted small">{STAGE_SCRIPT[st].window} · presenter narration</span><p>{STAGE_SCRIPT[st].narration}</p></section>}
      {!active ? <Readiness m={m} /> : <StageBody m={m} onAuthorise={(c) => act("APPROVE_MANOEUVRE", { candidate_id: c.candidate_id, presentation_run_id: p?.run_id }, true)} busy={busy} />}
    </div>
  );
}

function Readiness({ m }: { m: MissionState }) {
  const p = m.session?.presentation;
  return (
    <section className="gs-panel">
      <h2>Readiness</h2>
      <p className="muted small">Simulator laptop: {m.presence.simulator ? "connected" : "NOT connected"} · ground station: {m.presence.ground_station ? "connected" : "—"}.
        The full preload (scenarios, inference warm-up, digital-twin dry run, database) runs and is timed when you press Start.</p>
      {p?.measured && <p className="small">Last run: <b>{p.measured.active_s.toFixed(1)} s</b> active (target {p.measured.target_s} s) · {p.measured.wall_s.toFixed(1)} s wall including pauses · {p.measured.awaiting_approval_s.toFixed(1)} s waiting for the judge.</p>}
    </section>
  );
}

function CandCard({ c, label }: { c: Candidate; label: string }) {
  const failed = c.constraints.filter((k) => !k.passed);
  return (
    <div className={`pres-cand ${c.status === "rejected_by_validation" ? "bad" : "ok"}`}>
      <div className="muted small">{label} · {c.candidate_id}</div>
      <div className="pres-big">{c.status === "rejected_by_validation" ? "REJECTED" : c.status === "executed" ? "EXECUTED" : c.status === "approved" ? "APPROVED" : "PASSED CHECKS"}</div>
      <div className="mono">Δv {c.delta_v_m_s.toFixed(2)} m/s in-track · burn {formatSimTime(c.manoeuvre_time_s)}</div>
      <div className="mono">miss {c.original.miss_km.toFixed(3)} → <b>{c.revised.miss_km.toFixed(3)} km</b></div>
      <div className="mono">Pc {fmtPc(c.original.collision_probability)} → {fmtPc(c.revised.collision_probability)}</div>
      <div className="constraints">{c.constraints.map((k) => <span key={k.constraint} className={`chip chip-${k.passed ? "pass" : "fail"}`}>{k.passed ? "✓" : "✗"} {k.constraint.replace(/_/g, " ")}</span>)}</div>
      {failed.length > 0 && <div className="small">Failed: {failed.map((k) => `${k.constraint.replace(/_/g, " ")} (${typeof k.value === "number" ? k.value : JSON.stringify(k.value)} vs ${JSON.stringify(k.limit)})`).join("; ")}</div>}
    </div>
  );
}

function StageBody({ m, onAuthorise, busy }: { m: MissionState; onAuthorise: (c: Candidate) => void; busy: boolean }) {
  const s = m.session!;
  const p = s.presentation!;
  const st = p.state;
  const conj = s.conjunction;
  const cand = (id?: string | null) => (s.candidates ?? []).find((c) => c.candidate_id === id);
  const a = cand(p.candidate_a), b = cand(p.candidate_b);
  const d = s.decisions?.length ? s.decisions[s.decisions.length - 1] : null;
  const pred = p.prediction;
  const prim = m.objects.find((o) => o.object_id === conj?.primary);
  const alt = Math.hypot(...(prim?.r_km ?? [0, 0, 0])) - 6378.137;

  if (st === "INTRO") return (
    <section className="gs-panel"><div className="kpis">
      <div className="kpi"><span>Shared session</span><b className="mono">{s.session_id}</b></div>
      <div className="kpi"><span>Connections</span><b>{m.presence.simulator ? "simulator ✓" : "simulator ✗"} · {m.presence.ground_station ? "ground ✓" : "ground ✗"}</b></div>
      <div className="kpi"><span>Simulation time</span><b className="mono">{m.clock ? formatSimTime(m.clock.sim_time) : "—"}</b></div>
      <div className="kpi"><span>VYOMA-1 altitude</span><b className="mono">{prim ? `${alt.toFixed(1)} km` : "—"}</b></div>
      <div className="kpi"><span>Link latency</span><b className="mono">{m.latencyMs == null ? "N/A" : `${m.latencyMs.toFixed(1)} ms`}</b></div>
    </div><p className="muted small">Synthetic scenario A · simulated orbital metrics · one authoritative server state.</p>
      {p.readiness && <table className="log-table pres-ready"><thead><tr><th>Preload / readiness</th><th>Status</th><th>Detail</th><th>Time</th></tr></thead>
        <tbody>{p.readiness.map((r) => <tr key={r.check}><td className="mono">{r.check}</td><td><span className={`chip chip-${r.status === "ok" ? "pass" : r.status === "warn" ? "warn" : "fail"}`}>{r.status}</span></td>
          <td className="small">{r.detail}</td><td className="mono">{r.ms.toFixed(0)} ms</td></tr>)}</tbody></table>}
    </section>);

  if (st === "CONJUNCTION") return (
    <section className="gs-panel"><span className="tag">SYNTHETIC CONJUNCTION EVENT</span><div className="kpis">
      <div className="kpi"><span>Time of closest approach</span><b className="mono">{conj ? formatSimTime(conj.tca_s) : "—"}</b></div>
      <div className="kpi"><span>Miss distance</span><b className="mono">{conj ? `${conj.miss_km.toFixed(3)} km` : "—"}</b></div>
      <div className="kpi"><span>Relative velocity</span><b className="mono">{conj ? `${conj.rel_speed_km_s.toFixed(2)} km/s` : "—"}</b></div>
      <div className="kpi"><span>Objects</span><b>{conj ? `${conj.primary} / ${conj.secondary}` : "—"}</b></div>
    </div></section>);

  if (st === "PREDICTION") return (
    <div className="cdm-grid">
      <section className="gs-panel"><span className="tag">HISTORICAL CDM EVENT · GENUINE INFERENCE</span>
        {pred ? (<dl className="kv">
          <dt>Event</dt><dd className="mono">{pred.event_id} ({pred.split} split)</dd>
          <dt>Information gate</dt><dd>{pred.horizon_days * 24} h before TCA · {pred.n_eligible_cdms} eligible CDMs</dd>
          <dt>Model</dt><dd className="mono">{pred.model_version}</dd>
          <dt>Predicted final log10 risk</dt><dd className="mono pres-big-num">{pred.predicted_final_log10_risk.toFixed(2)}</dd>
          <dt>Calibrated P(dangerous)</dt><dd className="mono pres-big-num">{pred.danger_probability_calibrated.toFixed(2)}</dd>
          <dt>Test PR-AUC (reliability)</dt><dd className="mono">{pred.selected_test_pr_auc?.toFixed(3) ?? "N/A"}</dd>
        </dl>) : <p className="warn-text">{p.prediction_note}</p>}
        {pred?.selection && <p className="muted small">Event selection: {pred.selection}. Showcase only — accuracy is reported from the test-set metrics in Risk Analytics.</p>}
      </section>
      <section className="gs-panel"><span className="tag">SYNTHETIC SCENARIO A · RECOMMENDATION</span>
        {d && <div className={`decision decision-${OUTCOME_TONE[d.outcome]} pres-decision`}><div className="decision-outcome">{OUTCOME_LABEL[d.outcome]}</div>
          <ul className="small">{d.reasons.filter((r) => r.status !== "info").map((r, i) => <li key={i}><b>{r.status}</b> — {r.detail}</li>)}</ul>
          <p className="muted small">Pairing of the historical prediction with the synthetic scenario is illustrative. Recommendation only — not an authorisation.</p></div>}
      </section>
    </div>);

  if (st === "CANDIDATE_VALIDATION" || st === "AWAITING_APPROVAL") return (
    <>
      <div className="cdm-grid">
        {a && <CandCard c={a} label="Candidate A" />}
        {b ? <CandCard c={b} label="Candidate B" /> : <section className="gs-panel"><p>No candidate passed the represented checks — there is nothing to authorise.</p></section>}
      </div>
      {st === "AWAITING_APPROVAL" && b && (
        <section className="gs-panel pres-authorise">
          <p className="small">Approving schedules a <b>simulated</b> burn of candidate B at {formatSimTime(b.manoeuvre_time_s)}. No command reaches any real spacecraft. The clock is held until the judge decides.</p>
          <button className="pres-auth-btn" disabled={busy || m.stale || b.status !== "validated"} onClick={() => onAuthorise(b)}>AUTHORISE SIMULATED MANOEUVRE</button>
        </section>)}
    </>);

  if (st === "SIMULATED_EXECUTION" || st === "RESULTS") {
    const ex = p.execution ?? (s.manoeuvres?.length ? s.manoeuvres[s.manoeuvres.length - 1] : null);
    return (
      <section className="gs-panel">
        <div className="kpis">
          <div className="kpi"><span>Authorisation</span><b>{b?.status === "approved" || b?.status === "executed" ? "approved by judge" : b?.status ?? "—"}</b></div>
          <div className="kpi"><span>Execution</span><b>{ex ? `executed at ${formatSimTime(ex.executed_sim_time_s)}` : b ? `scheduled for ${formatSimTime(b.manoeuvre_time_s)}` : "—"}</b></div>
          <div className="kpi"><span>Closest approach</span><b className="mono">{ex ? `${ex.miss_before_km.toFixed(3)} → ${ex.miss_after_km.toFixed(3)} km` : "—"}</b></div>
          <div className="kpi"><span>Collision probability</span><b className="mono">{ex ? `${fmtPc(b?.original.collision_probability)} → ${fmtPc(ex.collision_probability_after)}` : "—"}</b></div>
          <div className="kpi"><span>Δv used</span><b className="mono">{ex ? `${ex.delta_v_m_s.toFixed(2)} m/s` : "—"}</b></div>
        </div>
        {ex && <p className="small">Twin prediction {ex.predicted_miss_km.toFixed(3)} km vs executed {ex.miss_after_km.toFixed(3)} km — the preview and the authoritative outcome come from the same physics. Simulated only; increased separation does not by itself guarantee operational safety.</p>}
      </section>);
  }

  if (st === "ALTERNATIVE_SCENARIOS") return (
    <div className="cdm-grid">{(p.alternatives ?? []).map((x) => (
      <section key={x.scenario_id} className={`gs-panel decision decision-${OUTCOME_TONE[x.outcome]}`}>
        <span className="tag">{x.scenario_id} · SYNTHETIC</span><h3>{x.name}</h3>
        <div className="decision-outcome">{OUTCOME_LABEL[x.outcome]}</div>
        <p className="mono">miss {x.miss_km.toFixed(3)} km · Pc {x.collision_probability === null ? "unavailable" : fmtPc(x.collision_probability)}</p>
        <p className="small">{x.outcome === "NO_MANOEUVRE" ? "The orbital state remains unchanged and monitoring continues." : x.collision_probability === null ? `${PC_UNAVAILABLE} Further assessment is required.` : "Further assessment is required."}</p>
      </section>))}</div>);

  // COMPLETE
  const ex = p.execution;
  return (
    <section className="gs-panel pres-final">
      <div className="pres-reveal"><div className="pres-logo">VYOMA</div><div className="pres-tag">PREDICT. DECIDE. VALIDATE.</div></div>
      <ul className="small">
        {pred && <li>Prediction: CDM event {pred.event_id}, {pred.model_version} → log10 risk {pred.predicted_final_log10_risk.toFixed(2)}, P(dangerous) {pred.danger_probability_calibrated.toFixed(2)}</li>}
        {d && <li>Latest decision (Scenario A): {OUTCOME_LABEL[d.outcome]}</li>}
        {ex && <li>Simulated manoeuvre {ex.candidate_id}: miss {ex.miss_before_km.toFixed(3)} → {ex.miss_after_km.toFixed(3)} km with {ex.delta_v_m_s.toFixed(2)} m/s</li>}
        {(p.alternatives ?? []).map((x) => <li key={x.scenario_id}>{x.scenario_id}: {OUTCOME_LABEL[x.outcome]}</li>)}
        <li>{(s.events ?? []).length} events recorded in the mission log</li>
        {p.measured ? <li>Measured duration: <b>{p.measured.active_s.toFixed(1)} s</b> active (target {p.measured.target_s} s), {p.measured.awaiting_approval_s.toFixed(1)} s waiting for the judge</li>
          : <li className="muted">Duration is recorded when the finale ends.</li>}
      </ul>
    </section>);
}
