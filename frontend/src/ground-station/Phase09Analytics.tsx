import { Note } from "./Note";
import { useEffect, useState } from "react";
import { api } from "./api";
import { Plot } from "./Plot";

type Lead = { dangerous_with_reliable_warning: number | null; mean_lead_days_dangerous: number | null; false_reliable_warning_rate_safe: number;
  warning_flip_rate: number; warned_by_horizon_dangerous: Record<string, number> };
type Abl = { model: string; recall: number; recall_alert_or_review: number; f2: number; pr_auc: number; fpr: number; mae: number | null; ece: number;
  review_rate: number; weighted_cost: number; interval_coverage?: number; reliable_warning_lead_days?: number | null };
type Res = { multi_horizon: { population: number; dangerous: number; horizons_days: number[]; criterion: string; models: Record<string, Lead> };
  ablation_48h: Record<string, Abl>; horizons: Record<string, { selected_model: string; shadow: { disagreement_test: { any_disagreement_rate: number };
    novel_rate_test: number; features_psi_gt_0_1: number; completeness_mean_test: number } }> };

const f = (v: number | null | undefined, d = 3) => (v == null || Number.isNaN(v) ? "—" : v.toFixed(d));

/** Phase 09 results (09C multi-horizon, 09I shadow/drift, 09J ablation) — measured on held-out test events. */
export function Phase09Analytics() {
  const [r, setR] = useState<Res | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api<Res>("/api/analysis/phase09").then(setR).catch((e) => setErr(String(e))); }, []);
  if (err) return <section className="gs-panel"><h2>Phase 09 analysis</h2><p className="muted">{err}</p></section>;
  if (!r) return null;
  const mh = r.multi_horizon;
  const series = Object.entries(mh.models).map(([m, v]) => ({ type: "scatter", mode: "lines+markers", name: m,
    x: mh.horizons_days.map((h) => h * 24), y: mh.horizons_days.map((h) => v.warned_by_horizon_dangerous[`${h}`] ?? null) }));
  const ab = Object.entries(r.ablation_48h), names = ab.map(([k]) => k);
  const METRICS: [keyof Abl, string, string][] = [["recall_alert_or_review", "Recall incl. reviews", "#7952cc"], ["f2", "F2", "#3977c8"], ["pr_auc", "PR-AUC", "#00a888"]];
  const ablScores = METRICS.map(([k, label, color]) => ({ type: "bar", orientation: "h", name: label, y: names, x: ab.map(([, v]) => v[k] as number),
    marker: { color }, hovertemplate: `%{y}<br>${label}: %{x:.3f}<extra></extra>` }));
  const ablCost = [{ type: "bar", orientation: "h", y: names, x: ab.map(([, v]) => v.weighted_cost), text: ab.map(([, v]) => f(v.weighted_cost, 4)), textposition: "outside", cliponaxis: false,
    marker: { color: "#f0a830" }, hovertemplate: "%{y}<br>weighted cost %{x:.4f}<extra></extra>" }];
  const left = Math.min(260, 7 * Math.max(...names.map((n) => n.length)));
  return (
    <>
      <section className="gs-panel">
        <h2>Multi-horizon warnings (09C)</h2>
        <Note>{mh.population} held-out events eligible at every horizon ({mh.dangerous} dangerous — too few for firm conclusions). {mh.criterion}.</Note>
        <Plot data={series} label="Share of dangerous events warned by horizon" height={260}
          layout={{ xaxis: { title: { text: "hours before TCA" }, autorange: "reversed" }, yaxis: { title: { text: "dangerous events warned" }, range: [0, 1] } }} />
        <table className="log-table"><thead><tr><th>Model</th><th>Dangerous with reliable warning</th><th>Mean lead (days)</th><th>False reliable warnings (safe)</th><th>Warning flip rate</th></tr></thead>
          <tbody>{Object.entries(mh.models).map(([m, v]) => <tr key={m}><td className="mono">{m}</td><td className="mono">{f(v.dangerous_with_reliable_warning, 2)}</td>
            <td className="mono">{f(v.mean_lead_days_dangerous, 2)}</td><td className="mono">{f(v.false_reliable_warning_rate_safe, 4)}</td><td className="mono">{f(v.warning_flip_rate, 3)}</td></tr>)}</tbody></table>
      </section>
      <section className="gs-panel">
        <h2>Ablation at 48 h (09J)</h2>
        <div className="ov-lower">
          <div><h3 className="chart-title">Detection scores (higher is better)</h3>
            <Plot data={ablScores} label="Ablation detection scores" height={70 + 46 * names.length} layout={{ barmode: "group", margin: { l: left, r: 16, t: 10, b: 36 }, xaxis: { range: [0, 1] }, yaxis: { autorange: "reversed" }, legend: { orientation: "h", y: 1.14 } }} /></div>
          <div><h3 className="chart-title">Weighted decision cost (lower is better)</h3>
            <Plot data={ablCost} label="Ablation weighted cost" height={70 + 46 * names.length} layout={{ showlegend: false, margin: { l: left, r: 60, t: 10, b: 36 }, xaxis: { rangemode: "tozero" }, yaxis: { autorange: "reversed" } }} /></div>
        </div>
        <details className="more"><summary>Show full ablation table</summary>
        <table className="log-table"><thead><tr><th>Experiment</th><th>Recall</th><th>Recall incl. reviews</th><th>F2</th><th>PR-AUC</th><th>False-alert rate</th><th>MAE</th><th>ECE</th><th>Reviews</th><th>Weighted cost</th></tr></thead>
          <tbody>{Object.entries(r.ablation_48h).map(([k, v]) => <tr key={k}><td className="small">{k}</td><td className="mono">{f(v.recall, 2)}</td><td className="mono">{f(v.recall_alert_or_review, 2)}</td>
            <td className="mono">{f(v.f2)}</td><td className="mono">{f(v.pr_auc)}</td><td className="mono">{f(v.fpr, 4)}</td><td className="mono">{f(v.mae)}</td><td className="mono">{f(v.ece, 4)}</td>
            <td className="mono">{f(v.review_rate)}</td><td className="mono">{f(v.weighted_cost, 4)}</td></tr>)}</tbody></table>
        </details>
        <Note>Measured once on held-out test events (11 dangerous). The agentic layer is not credited with any predictive gain.</Note>
      </section>
      <section className="gs-panel">
        <h2>Shadow mode &amp; drift (09I)</h2>
        <table className="log-table"><thead><tr><th>Horizon</th><th>Deployed</th><th>Model disagreement</th><th>Novel inputs</th><th>Features with PSI &gt; 0.1</th><th>Mean completeness</th></tr></thead>
          <tbody>{Object.entries(r.horizons).map(([h, v]) => <tr key={h}><td className="mono">{Number(h) * 24} h</td><td className="mono">{v.selected_model}</td>
            <td className="mono">{(v.shadow.disagreement_test.any_disagreement_rate * 100).toFixed(1)} %</td><td className="mono">{(v.shadow.novel_rate_test * 100).toFixed(1)} %</td>
            <td className="mono">{v.shadow.features_psi_gt_0_1}</td><td className="mono">{(v.shadow.completeness_mean_test * 100).toFixed(0)} %</td></tr>)}</tbody></table>
        <Note>Drift and novelty are review signals, not proof of error.</Note>
      </section>
    </>
  );
}
