import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, type CdmEventRow, type Prediction } from "./api";
import { XrayScan } from "./XrayScan";
import { useReadiness } from "../hooks/useReadiness";

const ORDER = ["B0", "B1", "B2", "B3", "H", "RF", "LR"];

/** Genuine model inference on historical CDM events, behind the information gate. */
export function PredictionPage() {
  const [params, setParams] = useSearchParams();
  const ready = useReadiness();
  const [horizons, setHorizons] = useState<number[]>([]);
  const [eventId, setEventId] = useState(params.get("event") ?? "");
  const [horizon, setHorizon] = useState(Number(params.get("horizon") ?? 2));
  const [res, setRes] = useState<Prediction | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const modelsOk = ready && ready !== "error" && ready.components.models?.status === "ok";

  useEffect(() => {
    if (!modelsOk) return;
    api<{ registry: { horizons: Record<string, unknown> } }>("/api/models")
      .then((m) => setHorizons(Object.keys(m.registry.horizons).map(Number).sort((a, b) => b - a))).catch((e) => setErr(e.message));
  }, [modelsOk]);

  const run = async (id = eventId, h = horizon) => {
    if (!id) return setErr("Enter or pick an event id first.");
    setBusy(true); setErr(null);
    try {
      const r = await api<Prediction>("/api/predict", { method: "POST", body: JSON.stringify({ event_id: Number(id), horizon_days: h }) });
      setRes(r);
      setParams({ event: String(id), horizon: String(h) }, { replace: true });
    } catch (e) { setErr((e as Error).message); setRes(null); } finally { setBusy(false); }
  };
  const pick = async (dangerous: boolean) => {
    try {
      const r = await api<{ events: CdmEventRow[] }>(`/api/cdm/events?split=test&high_risk=${dangerous}&limit=1000`);
      if (!r.events.length) return setErr("No matching held-out events.");
      const e = r.events[Math.floor(Math.random() * r.events.length)];
      setEventId(String(e.event_id));
      run(String(e.event_id));
    } catch (e) { setErr((e as Error).message); }
  };
  useEffect(() => { if (modelsOk && params.get("event")) run(params.get("event")!, Number(params.get("horizon") ?? 2)); }, [modelsOk]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!modelsOk) {
    const st = ready && ready !== "error" ? ready.components.models : null;
    return <section className="gs-panel empty"><h1>AI risk prediction</h1><p>Models are not available: <b>{st ? `${st.status}${st.detail ? ` — ${st.detail}` : ""}` : "checking…"}</b>. No prediction is shown rather than a placeholder.</p></section>;
  }
  const sel = res ? res.models[res.selected_model] : null;
  return (
    <div className="pred">
      <section className="gs-panel">
        <header className="panel-head">
          <h1>AI risk prediction</h1>
          <span className="tag">HISTORICAL CDM EVENT · GENUINE MODEL INFERENCE</span>
        </header>
        <div className="panel-tools">
          <input aria-label="Event id" placeholder="Event id, e.g. 12" value={eventId} onChange={(e) => setEventId(e.target.value)} style={{ width: 150 }} />
          <select aria-label="Horizon" value={horizon} onChange={(e) => setHorizon(Number(e.target.value))}>
            {horizons.map((h) => <option key={h} value={h}>{h} days{h === 2 ? " (48 h, mandatory)" : ""}</option>)}
          </select>
          <button className="btn primary" disabled={busy} onClick={() => run()}>{busy ? "Running…" : "Run prediction"}</button>
          <button className="btn" disabled={busy} onClick={() => pick(true)}>Random held-out dangerous event</button>
          <button className="btn" disabled={busy} onClick={() => pick(false)}>Random held-out low-risk event</button>
        </div>
        {err && <p className="warn-text">{err}</p>}
      </section>

      {res && sel && (
        <>
          {res.in_sample && <p className="warn-text banner">Event {res.event_id} belongs to the <b>{res.split}</b> split — the models saw it during training/selection, so this is an in-sample prediction. Use test events for genuine out-of-sample results.</p>}
          <RecommendationCard res={res} />
          <div className="pred-top">
            <section className="gs-panel pred-hero">
              <span className="muted small">Deployed: <b>{res.model_version}</b> · alarm {sel.label} · risk value {res.models[res.regression_model ?? res.selected_model].label}</span>
              <div className="hero-row">
                <div><span>Predicted final reported risk</span><b className="mono">10<sup>{(res.point_forecast_log10 ?? sel.predicted_final_log10_risk ?? NaN).toFixed(2)}</sup></b></div>
                <div><span>Calibrated P(dangerous)</span><b className="mono">{sel.danger_probability_calibrated.toFixed(2)}</b></div>
                <div><span>Flag at validation threshold {sel.threshold.toFixed(2)}</span><b className={sel.flag_dangerous ? "bad" : "ok"}>{sel.flag_dangerous ? "Dangerous — assess" : "Below threshold"}</b></div>
              </div>
              <p className="muted small">{res.n_eligible_cdms} of {res.n_total_cdms} CDMs were available ≥ {res.horizon_days} days before TCA; the rest were excluded. P(dangerous) is the calibrated probability that the <i>final reported risk</i> will be ≥ 1e-6 — it is not a collision probability. Decisions are made in the Decision Center (Phase 06).</p>
            </section>
            <section className="gs-panel retro">
              <h2>Retrospective reference</h2>
              <p className="mono big">10<sup>{res.retrospective.final_reported_log10_risk.toFixed(2)}</sup></p>
              <p className="muted small">Final reported risk of this historical event ({res.retrospective.dangerous ? "dangerous" : "not dangerous"}), from its last CDM {res.retrospective.final_cdm_time_to_tca.toFixed(2)} days before TCA. {res.retrospective.note}</p>
            </section>
          </div>
          <UncertaintyPanel res={res} />
          <section className="gs-panel">
            <h2>Model comparison on this event</h2>
            <table className="log-table">
              <thead><tr><th>Model</th><th>Predicted final log10 risk</th><th>Calibrated P(dangerous)</th><th>Flag</th><th>Calibration</th><th>Test PR-AUC (all test events)</th></tr></thead>
              <tbody>{ORDER.filter((n) => res.models[n]).map((n) => { const m = res.models[n]; return (
                <tr key={n} className={n === res.selected_model || n === res.regression_model ? "sel" : ""}>
                  <td><b>{n}</b> {m.label}{n === res.selected_model && <span className="tag" style={{ marginLeft: 6 }}>alarm</span>}{n === (res.regression_model ?? res.selected_model) && <span className="tag" style={{ marginLeft: 6 }}>risk value</span>}</td>
                  <td className="mono">{m.predicted_final_log10_risk == null ? "— (classification only)" : m.predicted_final_log10_risk.toFixed(2)}</td><td className="mono">{m.danger_probability_calibrated.toFixed(3)}</td>
                  <td>{m.flag_dangerous ? <span className="kind k-command">DANGEROUS</span> : "—"}</td><td>{m.calibration_method}</td><td className="mono">{m.test_pr_auc.toFixed(3)}</td>
                </tr>); })}</tbody>
            </table>
          </section>
          <XrayScan p={res} />
          <section className="gs-panel">
            <h2>Why — feature contributions</h2>
            {res.explanation ? (
              <>
                <p className="muted small">Exact TreeSHAP contributions of the deployed XGBoost regressor (target: {res.explanation.target}; base value {res.explanation.bias.toFixed(2)}). Contributions explain the model, not physical causation.</p>
                <ShapBars e={res.explanation} />
              </>
            ) : <p className="muted small">The deployed model ({res.selected_model}) is not tree-based, so TreeSHAP is not available. The X-ray scan above shows the GRU's attributions instead.</p>}
          </section>
        </>
      )}
    </div>
  );
}

/** Signed TreeSHAP contributions (orange raises predicted risk, blue lowers it). */
export function ShapBars({ e }: { e: NonNullable<Prediction["explanation"]> }) {
  const max = Math.max(...e.top.map((x) => Math.abs(x.contribution)), 1e-9);
  return (
    <div className="shap">{e.top.map((t) => (
      <div key={t.feature} className="shap-row">
        <span className="mono">{t.feature}</span>
        <div className="shap-bar"><i className={t.contribution >= 0 ? "pos" : "neg"} style={{ width: `${Math.min(100, (Math.abs(t.contribution) / max) * 100)}%` }} /></div>
        <span className="mono">{t.contribution >= 0 ? "+" : ""}{t.contribution.toFixed(3)}</span>
        <span className="muted small">{t.value === null ? "N/A" : t.value.toFixed(3)} · {t.kind}</span>
      </div>))}</div>
  );
}

/** Primary per-event output: recommendation, confidence label, calibrated probability, reasons and risk history. */
function RecommendationCard({ res }: { res: Prediction }) {
  const r = res.recommendation;
  if (!r) return <section className="gs-panel"><h2>Recommendation</h2><p className="muted small">No recommendation: the cost-sensitive policy for this horizon has not been computed (run <span className="mono">scripts/phase09-analysis.py</span>).</p></section>;
  const tone = r.outcome === "NO_MANOEUVRE" ? "pass" : r.outcome === "HUMAN_REVIEW" ? "warn" : "fail";
  const m = r.measured_on_test;
  const t = res.eligible_time_to_tca, k = res.eligible_risk;
  const W = 320, Hh = 70, x0 = Math.max(...t), x1 = Math.min(...t), y0 = -30, y1 = 0;
  const px = (v: number) => (x0 === x1 ? W / 2 : ((x0 - v) / (x0 - x1)) * (W - 10) + 5), py = (v: number) => Hh - ((Math.max(v, y0) - y0) / (y1 - y0)) * (Hh - 10) - 5;
  return (
    <section className={`gs-panel rec rec-${tone}`} aria-label="Per-event recommendation">
      <div className="rec-row">
        <div>
          <span className="muted small">Recommendation for event {res.event_id} at {res.horizon_days} days before closest approach</span>
          <b className={`rec-outcome chip chip-${tone}`}>{r.outcome.replace(/_/g, " ")}</b>
          <p className="small">Confidence <b className={`conf conf-${r.confidence.toLowerCase()}`}>{r.confidence}</b> · calibrated P(dangerous) <b className="mono">{r.danger_probability_calibrated.toFixed(3)}</b> ({res.models[r.model]?.label ?? r.model})</p>
          <ul className="small">{r.reasons.map((x) => <li key={x}>{x}</li>)}</ul>
          {m && <p className="muted small">On held-out test events, <b>{r.confidence}</b>-confidence decisions at this horizon: {m.n} events
            {m.correct_rate != null ? `, automatic decisions right ${(m.correct_rate * 100).toFixed(1)} % of the time` : ""}, {m.missed_dangerous} dangerous missed, {m.referrals} referred ({m.referrals_dangerous} dangerous).</p>}
        </div>
        <figure className="rec-hist">
          <svg width={W} height={Hh} role="img" aria-label="Reported risk of each eligible CDM over time">
            <line x1={0} x2={W} y1={py(-6)} y2={py(-6)} className="rec-thr" />
            <polyline fill="none" className="rec-line" points={t.map((v, i) => `${px(v)},${py(k[i])}`).join(" ")} />
            {t.map((v, i) => <circle key={i} cx={px(v)} cy={py(k[i])} r={2.5} className="rec-dot" />)}
          </svg>
          <figcaption className="muted small">Risk history: reported log10 risk of the {t.length} eligible CDMs, {x0.toFixed(1)} → {x1.toFixed(1)} days before closest approach; dashed line = 1e-6.</figcaption>
        </figure>
      </div>
      <p className="muted small">{r.note}</p>
    </section>
  );
}

/** 09A/09B/09I: statistical interval, data sufficiency, novelty, cost-sensitive policy and shadow-mode agreement. */
function UncertaintyPanel({ res }: { res: Prediction }) {
  const u = res.uncertainty, dq = res.data_quality, cp = res.cost_policy, sh = res.shadow;
  if (!u && !dq) return null;
  const lo = -30, hi = 0, pct = (v: number) => `${((v - lo) / (hi - lo)) * 100}%`;
  return (
    <section className="gs-panel">
      <h2>Uncertainty &amp; reliability</h2>
      {u && (<>
        <div className="unc-bar" aria-label="90 percent interval of the final reported log10 risk">
          <div className="unc-range" style={{ left: pct(u.lower_log10), width: `calc(${pct(u.upper_log10)} - ${pct(u.lower_log10)})` }} />
          {res.point_forecast_log10 != null && <div className="unc-med" style={{ left: pct(res.point_forecast_log10) }} title={`risk value (${res.point_forecast_source})`} />}
          <div className="unc-thr" style={{ left: pct(-6) }} title="danger threshold 1e-6" />
          <span className="unc-axis l">10<sup>-30</sup> (reported 0)</span><span className="unc-axis t" style={{ left: pct(-6) }}>10<sup>-6</sup></span><span className="unc-axis r">10<sup>0</sup></span>
        </div>
        <p className="small"><b>90 % interval</b> of the final reported log10 risk: <span className="mono">[{u.lower_log10.toFixed(2)}, {u.upper_log10.toFixed(2)}]</span>, containing the risk value <span className="mono">{res.point_forecast_log10 != null ? res.point_forecast_log10.toFixed(2) : "—"}</span>{u.anchored_on ? ` (${u.anchored_on})` : ""}
          {u.lower_log10 < -6 && u.upper_log10 >= -6 ? <b className="warn-text"> — spans the danger threshold</b> : ""}.
          Measured held-out coverage {(u.measured_test_coverage * 100).toFixed(1)} % (nominal {(u.nominal_coverage * 100).toFixed(0)} %). <span className="muted">{u.note}</span></p>
      </>)}
      {dq && <p className="small"><b>Data sufficiency:</b> {dq.n_eligible_cdms} eligible CDMs, completeness {(dq.completeness * 100).toFixed(0)} %
        {dq.novelty ? `, ${dq.novelty.novel ? "NOVEL inputs (unlike training data)" : "inputs within the training distribution"}` : ""}.
        {dq.low_confidence ? <b className="warn-text"> Low confidence: {dq.warnings.join("; ")}.</b> : " No data-sufficiency warnings."}</p>}
      {cp && <p className="small"><b>Cost-sensitive policy:</b> <span className={`chip chip-${cp.outcome === "NO_MANOEUVRE" ? "pass" : cp.outcome === "HUMAN_REVIEW" ? "warn" : "fail"}`}>{cp.outcome.replace(/_/g, " ")}</span>
        {" "}(alert if P ≥ {cp.t_alert.toFixed(3)}, clear if P &lt; {cp.t_clear.toFixed(3)}{cp.use_uncertainty ? " and the upper bound is below 1e-6" : ""}; weights FN {cp.weights.fn} / FP {cp.weights.fp} / review {cp.weights.hr}). <span className="muted">{cp.note} Recommendation only.</span></p>}
      {sh && <p className="small"><b>Shadow mode:</b> {sh.agree ? "all models agree" : `models disagree — flagged by ${sh.flagged_by.join(", ") || "none"}`} ({Object.keys(sh.flags).length} models on identical observations).</p>}
    </section>
  );
}
