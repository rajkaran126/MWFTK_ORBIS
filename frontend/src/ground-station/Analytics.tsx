import { Phase09Analytics } from "./Phase09Analytics";
import { formatSimTime } from "../utils/format";
import { fmtPc, OUTCOME_LABEL, OUTCOME_TONE, STATUS_LABEL, STATUS_TONE } from "./phase06";
import { useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { Plot } from "./Plot";
import { useMission } from "../providers/MissionProvider";
import { useReadiness } from "../hooks/useReadiness";

type Split = { regression: Record<string, number>; classification: any; reliability: { mean_predicted: number; observed_rate: number; count: number }[] };
interface Card { horizon_days: number; selected_model: string; regression_model?: string; coverage: any; excluded_no_eligible_cdm: number; results: Record<string, { val: Split; test: Split; calibration: any }> }
const NAMES: Record<string, string> = { B0: "B0 latest CDM", B1: "B1 XGBoost", B2: "B2 GRU", H: "H hybrid", B3: "B3 LSTM", RF: "RF random forest", LR: "LR logistic" };
const COLORS: Record<string, string> = { B0: "#9aa3b5", B1: "#3977c8", B2: "#00a888", H: "#7952cc", B3: "#e07a3f", RF: "#d4558f", LR: "#8a7a3c" };
const f = (x: number | undefined, d = 3) => (x === undefined || x === null || Number.isNaN(x) ? "n/a" : x.toFixed(d));

/** Measured model performance only — every number comes from the saved model cards of an actual training run. */
export function Analytics() {
  const ready = useReadiness();
  const { session } = useMission();
  const [cards, setCards] = useState<Card[]>([]);
  const [h, setH] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const ok = ready && ready !== "error" && ready.components.models?.status === "ok";

  useEffect(() => {
    if (!ok) return;
    api<{ registry: { horizons: Record<string, unknown> } }>("/api/models").then(async (m) => {
      const hs = Object.keys(m.registry.horizons).map(Number).sort((a, b) => b - a);
      const cs = await Promise.all(hs.map((x) => api<Card>(`/api/models/${x}/card`)));
      setCards(cs); setH(hs.includes(2) ? 2 : hs[0]);
    }).catch((e) => setErr(e.message));
  }, [ok]);

  const card = cards.find((c) => c.horizon_days === h);
  const relData = useMemo(() => card ? [
    { x: [0, 1], y: [0, 1], mode: "lines", name: "Perfect calibration", line: { color: "#c2c2c2", dash: "dot" } },
    ...Object.entries(card.results).map(([n, r]) => ({ x: r.test.reliability.map((b) => b.mean_predicted), y: r.test.reliability.map((b) => b.observed_rate),
      text: r.test.reliability.map((b) => `n=${b.count}`), mode: "lines+markers", name: NAMES[n], line: { color: COLORS[n] } })),
  ] : [], [card]);
  // Headline comparison: the four detection scores per model, deployed model marked.
  const cmpData = useMemo(() => card ? Object.entries(card.results).map(([n, r]) => {
    const c = r.test.classification, ys = [c.pr_auc, c.recall, c.precision, c.f2];
    return { type: "bar", orientation: "v", name: NAMES[n] + (n === card.selected_model ? " ★ deployed" : ""), x: ["PR-AUC", "Recall", "Precision", "F2"], y: ys,
      text: ys.map((v: number) => f(v, 2)), textposition: "outside", cliponaxis: false, marker: { color: COLORS[n] ?? "#b8bfcc", line: { color: n === card.selected_model ? "#1d1f3a" : "rgba(0,0,0,0)", width: 2 } },
      hovertemplate: `${NAMES[n]}<br>%{x}: %{y:.3f}<extra></extra>` };
  }) : [], [card]);
  const missData = useMemo(() => card ? [{ type: "bar", orientation: "h", y: Object.keys(card.results).map((n) => NAMES[n]),
    x: Object.values(card.results).map((r) => r.test.classification.missed_dangerous_events), text: Object.values(card.results).map((r) => `${r.test.classification.missed_dangerous_events} / ${r.test.classification.positives}`),
    textposition: "outside", cliponaxis: false, marker: { color: Object.keys(card.results).map((n) => COLORS[n] ?? "#b8bfcc") }, hovertemplate: "%{y}: %{text} missed<extra></extra>" }] : [], [card]);
  const hzData = useMemo(() => cards.length > 1 ? Object.keys(NAMES).map((n) => {
    const pts = [...cards].sort((a, b) => b.horizon_days - a.horizon_days).filter((c) => c.results[n]);
    return { x: pts.map((c) => c.horizon_days), y: pts.map((c) => c.results[n].test.classification.pr_auc), name: NAMES[n], mode: "lines+markers", line: { color: COLORS[n] },
      error_y: { type: "data", symmetric: false, array: pts.map((c) => (c.results[n].test.classification.pr_auc_ci95?.[1] ?? NaN) - c.results[n].test.classification.pr_auc),
        arrayminus: pts.map((c) => c.results[n].test.classification.pr_auc - (c.results[n].test.classification.pr_auc_ci95?.[0] ?? NaN)), thickness: 1, width: 3 } };
  }) : [], [cards]);

  if (!ok) return <section className="gs-panel empty"><h1>Risk analytics</h1><p>No trained models are loaded, so there are no measured results to show.</p></section>;
  return (
    <div className="analytics">
      <section className="gs-panel">
        <header className="panel-head">
          <h1>Risk analytics</h1>
          <div className="panel-tools">
            <select value={h ?? ""} onChange={(e) => setH(Number(e.target.value))} aria-label="Horizon">
              {cards.map((c) => <option key={c.horizon_days} value={c.horizon_days}>{c.horizon_days} days{c.horizon_days === 2 ? " (48 h)" : ""}</option>)}
            </select>
          </div>
        </header>
        {err && <p className="warn-text">{err}</p>}
        {card && (
          <>
            <div className="kpis">
              <div className="kpi"><span>Held-out test events</span><b>{card.coverage.test.events_eligible}</b><small>{card.results.B0.test.classification.positives} dangerous</small></div>
              <div className="kpi"><span>Deployed alarm model</span><b>{NAMES[card.selected_model]}</b><small>risk value: {NAMES[card.regression_model ?? card.selected_model]}</small></div>
              <div className="kpi"><span>PR-AUC (deployed)</span><b>{f(card.results[card.selected_model]?.test.classification.pr_auc, 2)}</b><small>baseline B0: {f(card.results.B0?.test.classification.pr_auc, 2)}</small></div>
              <div className="kpi"><span>Dangerous events missed</span><b>{card.results[card.selected_model]?.test.classification.missed_dangerous_events} / {card.results[card.selected_model]?.test.classification.positives}</b><small>by the deployed model</small></div>
            </div>
            <div className="ov-lower">
              <div><h2>Detection scores by model (higher is better)</h2>
                <Plot data={cmpData} label="Detection scores by model" height={300} layout={{ barmode: "group", yaxis: { range: [0, 1.12], title: { text: "Score (0–1)" } }, legend: { orientation: "h", y: 1.18 } }} /></div>
              <div><h2>Dangerous events missed (lower is better)</h2>
                <Plot data={missData} label="Dangerous events missed by model" height={300} layout={{ showlegend: false, margin: { l: 130, r: 40, t: 10, b: 36 }, xaxis: { title: { text: "Missed dangerous events" }, rangemode: "tozero" }, yaxis: { autorange: "reversed" } }} /></div>
            </div>
            <details className="more"><summary>Show full metrics table</summary>
            <p className="muted small">Excluded for having no CDM ≥ {card.horizon_days} d before TCA: {card.excluded_no_eligible_cdm}. Regression in log10 risk with values clipped at −6.001.</p>
            <table className="log-table">
              <thead><tr><th>Model</th><th>MAE</th><th>RMSE</th><th>MAE dangerous</th><th>PR-AUC [95% CI]</th><th>val PR-AUC</th><th>Precision</th><th>Recall</th><th>F2</th><th>Missed dangerous</th><th>FP proxy</th><th>Brier</th></tr></thead>
              <tbody>{Object.entries(card.results).map(([n, r]) => { const c = r.test.classification, g = r.test.regression; return (
                <tr key={n} className={n === card.selected_model || n === card.regression_model ? "sel" : ""}>
                  <td><b>{NAMES[n]}</b></td><td className="mono">{f(g?.mae)}</td><td className="mono">{f(g?.rmse)}</td><td className="mono">{f(g?.mae_high_risk)}</td>
                  <td className="mono">{f(c.pr_auc)} [{f(c.pr_auc_ci95?.[0])}, {f(c.pr_auc_ci95?.[1])}]</td><td className="mono">{f(r.val.classification.pr_auc)}</td>
                  <td className="mono">{f(c.precision)}</td><td className="mono">{f(c.recall)}</td><td className="mono">{f(c.f2)}</td>
                  <td className="mono">{c.missed_dangerous_events} / {c.positives}</td><td className="mono">{c.false_positive_recommendation_proxy}</td><td className="mono">{f(c.brier, 4)}</td>
                </tr>); })}</tbody>
            </table>
            <p className="muted small">"FP proxy" counts events flagged dangerous whose final risk was below 1e-6 — a proxy for unnecessary assessments on this dataset, not real manoeuvres or propellant. Overlapping confidence intervals mean differences are not conclusive.</p>
            </details>
          </>
        )}
      </section>
      <div className="ov-lower">
        <section className="gs-panel"><h2>Reliability (test, calibrated)</h2>{card ? <Plot data={relData} label="Reliability diagram" height={300}
          layout={{ xaxis: { title: { text: "Mean predicted P(dangerous)" }, range: [0, 1] }, yaxis: { title: { text: "Observed dangerous rate" }, range: [0, 1] } }} /> : null}</section>
        <section className="gs-panel"><h2>PR-AUC by forecast horizon (test, 95% CI)</h2>
          {hzData.length ? <Plot data={hzData} label="PR-AUC by horizon" height={300} layout={{ xaxis: { title: { text: "Days before TCA" }, autorange: "reversed" }, yaxis: { title: { text: "PR-AUC" }, range: [0, 1] } }} />
            : <p className="muted">Only one horizon has been trained so far.</p>}</section>
      </div>
      <Phase09Analytics />
      <section className="gs-panel">
        <h2>Prediction history (this session)</h2>
        {!session?.predictions?.length ? <p className="muted">No predictions have been run yet.</p> : (
          <table className="log-table"><thead><tr><th>Time</th><th>Event</th><th>Split</th><th>Horizon</th><th>Model</th><th>Predicted</th><th>P(dangerous)</th><th>Retrospective final</th></tr></thead>
            <tbody>{[...session.predictions].reverse().map((p) => (
              <tr key={p.prediction_id}><td className="mono">{new Date(p.created_at * 1000).toLocaleTimeString()}</td><td className="mono">{p.event_id}</td><td>{p.split}</td>
                <td>{p.horizon_days} d</td><td>{p.model_version}</td><td className="mono">{p.predicted_final_log10_risk.toFixed(2)}</td>
                <td className="mono">{p.danger_probability_calibrated.toFixed(2)}</td><td className="mono">{p.retrospective_final_log10_risk.toFixed(2)}</td></tr>))}</tbody></table>
        )}
      </section>
      <section className="gs-panel">
        <h2>Decision history (this session)</h2>
        {!session?.decisions?.length ? <p className="muted">No decisions yet.</p> : (
          <table className="log-table"><thead><tr><th>Decision</th><th>Scenario</th><th>Sim time</th><th>Outcome</th><th>Miss</th><th>Pc</th><th>Linked prediction</th></tr></thead>
            <tbody>{[...session.decisions].reverse().map((d) => (
              <tr key={d.decision_id}><td className="mono">{d.decision_id}</td><td>{d.scenario_id}</td><td className="mono">{formatSimTime(d.sim_time)}</td>
                <td><span className={`chip chip-${OUTCOME_TONE[d.outcome]}`}>{OUTCOME_LABEL[d.outcome]}</span></td>
                <td className="mono">{d.evidence.physical ? `${d.evidence.physical.miss_km.toFixed(3)} km` : "—"}</td>
                <td className="mono">{d.evidence.physical ? fmtPc(d.evidence.physical.collision_probability) : "—"}</td>
                <td>{d.evidence.model ? `CDM ${d.evidence.model.event_id} (illustrative)` : "none"}</td></tr>))}</tbody></table>)}
      </section>
      <section className="gs-panel">
        <h2>Manoeuvre candidates &amp; simulated executions</h2>
        {!session?.candidates?.length ? <p className="muted">No candidates have been simulated.</p> : (
          <table className="log-table"><thead><tr><th>Candidate</th><th>Burn</th><th>|Δv|</th><th>Original miss</th><th>Revised miss</th><th>Failed constraints</th><th>Status</th></tr></thead>
            <tbody>{[...session.candidates].reverse().map((c) => (
              <tr key={c.candidate_id}><td className="mono">{c.candidate_id}</td><td className="mono">{formatSimTime(c.manoeuvre_time_s)}</td>
                <td className="mono">{c.delta_v_m_s.toFixed(3)} m/s</td><td className="mono">{c.original.miss_km.toFixed(3)} km</td><td className="mono">{c.revised.miss_km.toFixed(3)} km</td>
                <td>{c.constraints.filter((k) => !k.passed).map((k) => k.constraint).join(", ") || "none"}</td>
                <td><span className={`chip chip-${STATUS_TONE[c.status]}`}>{STATUS_LABEL[c.status]}</span></td></tr>))}</tbody></table>)}
        <p className="muted small">Executions this session: {session?.manoeuvres?.length ?? 0}. Details on the Orbital Digital Twin page.</p>
      </section>
    </div>
  );
}
