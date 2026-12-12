import { useState } from "react";
import { api } from "./api";

interface Ev { cost_per_event: number; fn_missed: number; fp_alerts: number; reviews: number; review_rate: number; coverage_auto_decided: number;
  recall_alert_only: number; recall_alert_or_review: number; fpr_alert: number; f2_alert: number; positives: number; n: number;
  confusion: Record<"alert" | "review" | "clear", { dangerous: number; safe: number }> }
interface Pol { t_alert: number; t_clear: number; use_uncertainty: boolean; use_data_sufficiency?: boolean; review_cap?: number; fallback?: string; model: string; test: Ev; baseline_fixed_threshold_test: Ev; val: Ev }

const HORIZONS = [6, 5, 4, 3, 2];
const pct = (v: number) => `${(v * 100).toFixed(1)} %`;

/** 09B: cost-sensitive decision optimisation with operator-chosen relative weights (validation-fitted, test-measured). */
export function CostPolicyPanel() {
  const [h, setH] = useState(2);
  const [w, setW] = useState({ fn: 50, fp: 1, hr: 0.25 });
  const [cap, setCap] = useState(0.1);
  const [res, setRes] = useState<Pol | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true); setErr(null);
    try { setRes(await api<Pol>("/api/decision/cost-policy", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ horizon_days: h, weights: w, review_cap: cap }) })); }
    catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };
  const row = (label: string, e: Ev) => (
    <tr><td>{label}</td><td className="mono">{e.cost_per_event.toFixed(4)}</td><td className="mono">{pct(e.recall_alert_only)}</td><td className="mono">{pct(e.recall_alert_or_review)}</td>
      <td className="mono">{e.fn_missed}/{e.positives}</td><td className="mono">{pct(e.fpr_alert)}</td><td className="mono">{pct(e.review_rate)}</td><td className="mono">{e.f2_alert.toFixed(3)}</td></tr>);
  return (
    <section className="gs-panel">
      <h2>Cost-sensitive decision policy (historical CDM predictions)</h2>
      <p className="muted small">J = W<sub>FN</sub>·missed + W<sub>FP</sub>·false alerts + W<sub>HR</sub>·reviews. Weights are relative penalties, not money. Thresholds are fitted on validation events; the table is measured once on held-out test events.
        Referrals are a cost, never a correct answer: recall is shown with and without them.</p>
      <div className="panel-tools twin-form">
        <label>Horizon<select value={h} onChange={(e) => setH(Number(e.target.value))}>{HORIZONS.map((x) => <option key={x} value={x}>{x * 24} h</option>)}</select></label>
        {(["fn", "fp", "hr"] as const).map((k) => (
          <label key={k}>W<sub>{k.toUpperCase()}</sub><input type="number" min={0} step={k === "hr" ? 0.05 : 1} value={w[k]} onChange={(e) => setW((o) => ({ ...o, [k]: Number(e.target.value) }))} /></label>))}
        <label>Review cap<input type="number" min={0} max={1} step={0.05} value={cap} onChange={(e) => setCap(Number(e.target.value))} /></label>
        <button className="btn primary" disabled={busy} onClick={run}>{busy ? "Optimising…" : "Optimise thresholds"}</button>
      </div>
      {err && <p className="warn-text">{err}</p>}
      {res && (<>
        <p className="small">Model <b>{res.model}</b>: alert if P ≥ <span className="mono">{res.t_alert.toFixed(4)}</span>, clear if P &lt; <span className="mono">{res.t_clear.toFixed(4)}</span>
          {res.use_uncertainty ? " and the 90 % upper bound < 1e-6" : ""}{res.use_data_sufficiency ? " and data are sufficient" : ""}, otherwise human review.
          Constraints on validation: review rate ≤ {((res.review_cap ?? cap) * 100).toFixed(0)} % and alert recall ≥ the fixed baseline.{res.fallback ? ` Fallback: ${res.fallback}.` : ""}</p>
        <table className="log-table"><thead><tr><th>Policy (test)</th><th>Cost / event</th><th>Recall (alerts)</th><th>Recall (alerts + reviews)</th><th>Missed</th><th>False-alert rate</th><th>Review rate</th><th>F2 (alerts)</th></tr></thead>
          <tbody>{row("Optimised 3-outcome policy", res.test)}{row("Fixed-threshold baseline (2 outcomes)", res.baseline_fixed_threshold_test)}</tbody></table>
        <p className="small muted">Confusion (test, optimised): alert {res.test.confusion.alert.dangerous} dangerous / {res.test.confusion.alert.safe} safe · review {res.test.confusion.review.dangerous} / {res.test.confusion.review.safe} · clear {res.test.confusion.clear.dangerous} / {res.test.confusion.clear.safe}.</p>
      </>)}
    </section>
  );
}
