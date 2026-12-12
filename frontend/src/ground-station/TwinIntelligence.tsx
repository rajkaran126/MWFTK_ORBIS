import { useMemo, useState } from "react";
import { useMission, useMissionCommand } from "../providers/MissionProvider";
import { formatSimTime } from "../utils/format";
import { Plot } from "./Plot";
import { fmtPc } from "./phase06";

/* Phase 09E/F/G/H on the synthetic digital twin. Every number comes from the server (numerical twin / optimisers). */
type Opt = { methods: Record<string, Record<string, unknown>>; pareto_front: { x: number[]; dv_m_s: number; miss_km: number; delta_a_km: number; topsis: number | null }[];
  proposals: { method: string; dv_m_s: number; miss_km: number; delta_a_km: number; x: number[]; candidate_id?: string; validated_status?: string; numerical_miss_km?: number }[];
  weights: number[]; disclaimer: string; seconds_total?: number };
type Branch = { branch_id: string; kind: string; label: string; candidate_id: string | null; miss_km: number | null; tca_s: number | null; delta_v_m_s: number; status: string; collision_probability: number | null };
type Screen = { results: Record<string, { events: { object_id: string; tca_s: number; miss_km: number; planted: unknown }[]; population: number; step_s: number;
  search_radius_km: number; report_threshold_km: number; seconds: number; method: string; assumptions: string }>; label: string };

export function TwinIntelligence() {
  const m = useMission();
  const send = useMissionCommand();
  const s = m.session as unknown as Record<string, unknown> & { candidates?: { candidate_id: string; generation: number; status: string; origin?: string }[]; generation: number; selected_branch?: string | null };
  const opt = s?.optimization as Opt | null | undefined;
  const cf = s?.counterfactuals as { set_id: string; branches: Branch[]; assumptions: string; original_state_ref: { fingerprint: string } } | null | undefined;
  const scr = s?.screening as Screen | null | undefined;
  const [w, setW] = useState([1, 1, 1]);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [ref, setRef] = useState("");
  const live = (s?.candidates ?? []).filter((c) => c.generation === s?.generation);
  const act = async (label: string, type: Parameters<typeof send>[0], payload: Record<string, unknown> = {}) => {
    setBusy(label); setMsg(null);
    const r = await send(type, payload);
    setBusy(null);
    if (!r.ok) setMsg(r.reason ?? "rejected");
  };
  const frontPlot = useMemo(() => opt?.pareto_front?.length ? [{
    type: "scatter", mode: "markers", name: "non-dominated (feasible)", x: opt.pareto_front.map((p) => p.dv_m_s), y: opt.pareto_front.map((p) => p.miss_km),
    text: opt.pareto_front.map((p) => `|Δa| ${p.delta_a_km.toFixed(2)} km · burn T+${p.x[0].toFixed(0)} s · TOPSIS ${p.topsis?.toFixed(3) ?? "—"}`),
    marker: { size: 9, color: opt.pareto_front.map((p) => Math.abs(p.delta_a_km)), colorscale: "Viridis", showscale: true, colorbar: { title: { text: "|Δa| km" } } },
  }, { type: "scatter", mode: "markers", name: "proposals", x: opt.proposals.map((p) => p.dv_m_s), y: opt.proposals.map((p) => p.miss_km), text: opt.proposals.map((p) => p.method),
    marker: { size: 13, symbol: "diamond-open", color: "#c8372d", line: { width: 2 } } }] : [], [opt]);

  return (
    <>
      <section className="gs-panel">
        <h2>Manoeuvre optimisation (hypothetical)</h2>
        <p className="muted small">Grid search, SLSQP, differential evolution and NSGA-II search burn time and Δv against the represented constraints. Objectives: |Δv| (not propellant), separation, orbital deviation |Δa|.
          Every proposal is re-validated by the numerical twin and still needs operator approval.</p>
        <div className="panel-tools twin-form">
          {["|Δv|", "separation", "|Δa|"].map((n, i) => <label key={n}>TOPSIS weight {n}<input type="number" min={0} max={10} step={0.5} value={w[i]} onChange={(e) => setW((o) => o.map((x, j) => (j === i ? Number(e.target.value) : x)))} /></label>)}
          <button className="btn primary" disabled={!!busy || m.stale} onClick={() => act("opt", "OPTIMIZE_MANOEUVRE", { weights: w })}>{busy === "opt" ? "Optimising (~15 s)…" : "Run optimisers"}</button>
        </div>
        {msg && <p className="warn-text">{msg}</p>}
        {opt && (<>
          <table className="log-table"><thead><tr><th>Method</th><th>Evaluations</th><th>Seconds</th><th>Result</th></tr></thead>
            <tbody>{Object.entries(opt.methods).map(([k, v]) => <tr key={k}><td className="mono">{k}</td><td className="mono">{String(v.evals ?? v.nfev ?? "—")}</td>
              <td className="mono">{typeof v.seconds === "number" ? v.seconds.toFixed(2) : "—"}</td>
              <td className="small">{v.skipped ? String(v.skipped) : `feasible ${String(v.feasible ?? "—")}${v.pareto_size !== undefined ? ` · Pareto ${v.pareto_size} · hypervolume ${Number(v.hypervolume).toFixed(3)}` : ""}${v.message ? ` · ${String(v.message)}` : ""}`}</td></tr>)}</tbody></table>
          {frontPlot.length > 0 && <Plot data={frontPlot} label="Pareto frontier: delta-v against separation" height={300}
            layout={{ xaxis: { title: { text: "|Δv| (m/s, hypothetical)" } }, yaxis: { title: { text: "revised closest approach (km)" } } }} />}
          <table className="log-table"><thead><tr><th>Proposal</th><th>Burn</th><th>|Δv|</th><th>Miss (search)</th><th>Miss (numerical twin)</th><th>|Δa|</th><th>Validation</th></tr></thead>
            <tbody>{opt.proposals.map((p) => <tr key={p.method + (p.candidate_id ?? "")}><td className="mono">{p.method}</td><td className="mono">{formatSimTime(p.x[0])}</td>
              <td className="mono">{p.dv_m_s.toFixed(3)} m/s</td><td className="mono">{p.miss_km.toFixed(3)} km</td><td className="mono">{p.numerical_miss_km?.toFixed(3) ?? "—"} km</td>
              <td className="mono">{Math.abs(p.delta_a_km).toFixed(2)} km</td><td><span className={`chip chip-${p.validated_status === "validated" ? "pass" : "fail"}`}>{p.validated_status ?? "—"}</span> <span className="mono small">{p.candidate_id}</span></td></tr>)}</tbody></table>
          <p className="muted small">{opt.disclaimer}</p>
        </>)}
      </section>

      <section className="gs-panel">
        <h2>Counterfactual digital twin</h2>
        <div className="panel-tools twin-form">
          <label>Reference candidate<select value={ref} onChange={(e) => setRef(e.target.value)}>
            <option value="">choose…</option>{live.map((c) => <option key={c.candidate_id} value={c.candidate_id}>{c.candidate_id} · {c.origin ?? "operator"} · {c.status}</option>)}</select></label>
          <button className="btn primary" disabled={!ref || !!busy} onClick={() => act("cf", "BUILD_COUNTERFACTUALS", { candidate_id: ref })}>Build branches</button>
        </div>
        {cf && (<>
          <table className="log-table"><thead><tr><th>Branch</th><th>|Δv|</th><th>Closest approach</th><th>TCA</th><th>Pc</th><th>Status</th><th></th></tr></thead>
            <tbody>{cf.branches.map((b) => <tr key={b.branch_id} className={b.branch_id === s?.selected_branch ? "sel" : ""}><td>{b.label}</td><td className="mono">{b.delta_v_m_s.toFixed(3)} m/s</td>
              <td className="mono">{b.miss_km?.toFixed(3) ?? "—"} km</td><td className="mono">{b.tca_s != null ? formatSimTime(b.tca_s) : "—"}</td><td className="mono">{fmtPc(b.collision_probability)}</td>
              <td className="small">{b.status}</td><td><button className="btn" onClick={() => act("br", "SELECT_BRANCH", { branch_id: b.branch_id })}>{b.branch_id === s?.selected_branch ? "Shown on both laptops" : "Show"}</button></td></tr>)}</tbody></table>
          <p className="muted small">{cf.assumptions} Original state {cf.original_state_ref.fingerprint} is never modified.</p>
        </>)}
      </section>

      <section className="gs-panel">
        <h2>Secondary conjunction screening (synthetic population)</h2>
        <div className="panel-tools twin-form">
          <button className="btn primary" disabled={!!busy} onClick={() => act("scr", "RUN_SCREENING", ref ? { candidate_id: ref } : {})}>{busy === "scr" ? "Screening…" : ref ? `Screen original + ${ref}` : "Screen original trajectory"}</button>
        </div>
        {scr && Object.entries(scr.results).map(([k, r]) => (
          <div key={k}><h3>{k === "original" ? "Original trajectory" : `Candidate ${k}`}</h3>
            <table className="log-table"><thead><tr><th>Object</th><th>Approach time</th><th>Distance</th><th>Note</th></tr></thead>
              <tbody>{r.events.map((e, i) => <tr key={i}><td className="mono">{e.object_id}</td><td className="mono">{formatSimTime(e.tca_s)}</td><td className="mono">{e.miss_km.toFixed(3)} km</td>
                <td className="small muted">{e.planted ? "planted test object" : "random synthetic object"}</td></tr>)}</tbody></table>
            <p className="muted small">{r.population} synthetic objects · {r.method} · step {r.step_s} s · search radius {r.search_radius_km.toFixed(0)} km · report &lt; {r.report_threshold_km} km · {r.seconds.toFixed(2)} s. {r.assumptions}</p>
          </div>))}
        {scr && <p className="warn-text small">{scr.label}</p>}
      </section>
    </>
  );
}
