import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, type CdmEventRow, type Prediction } from "./api";
import { XrayScan } from "./XrayScan";
import { useReadiness } from "../hooks/useReadiness";

const ORDER = ["B0", "B1", "B2", "H"];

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
          <div className="pred-top">
            <section className="gs-panel pred-hero">
              <span className="muted small">Selected model (by validation PR-AUC): <b>{res.model_version}</b> · {sel.label}</span>
              <div className="hero-row">
                <div><span>Predicted final reported risk</span><b className="mono">10<sup>{sel.predicted_final_log10_risk.toFixed(2)}</sup></b></div>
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
          <section className="gs-panel">
            <h2>Model comparison on this event</h2>
            <table className="log-table">
              <thead><tr><th>Model</th><th>Predicted final log10 risk</th><th>Calibrated P(dangerous)</th><th>Flag</th><th>Calibration</th><th>Test PR-AUC (all test events)</th></tr></thead>
              <tbody>{ORDER.filter((n) => res.models[n]).map((n) => { const m = res.models[n]; return (
                <tr key={n} className={n === res.selected_model ? "sel" : ""}>
                  <td><b>{n}</b> {m.label}{n === res.selected_model && <span className="tag" style={{ marginLeft: 6 }}>deployed</span>}</td>
                  <td className="mono">{m.predicted_final_log10_risk.toFixed(2)}</td><td className="mono">{m.danger_probability_calibrated.toFixed(3)}</td>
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
