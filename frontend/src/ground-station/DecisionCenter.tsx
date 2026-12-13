import { Note } from "./Note";
import { Fragment, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMission, useMissionCommand } from "../providers/MissionProvider";
import { formatSimTime } from "../utils/format";
import { api, type Prediction } from "./api";
import { ShapBars } from "./Prediction";
import { CostPolicyPanel } from "./CostPolicyPanel";
import { fmtPc, OUTCOME_LABEL, OUTCOME_TONE, PC_UNAVAILABLE } from "./phase06";

/** Intelligent Decision Center: MANOEUVRE ASSESSMENT / NO MANOEUVRE / HUMAN REVIEW (recommendation only). */
export function DecisionCenter() {
  const state = useMission();
  const sendCommand = useMissionCommand();
  const s = state.session;
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [full, setFull] = useState<Prediction | null>(null);
  const d = s?.decisions?.length ? s.decisions[s.decisions.length - 1] : null;
  const linkedId = d?.evidence.model?.prediction_id ?? null;

  useEffect(() => {
    setFull(null);
    if (!linkedId) return;
    api<Prediction>(`/api/predictions/${linkedId}`).then(setFull).catch(() => setFull(null));
  }, [linkedId]);

  const assess = async () => {
    setBusy(true); setMsg(null);
    const r = await sendCommand("ASSESS_DECISION", link ? { prediction_id: link } : {});
    setBusy(false);
    if (!r.ok) setMsg(r.reason ?? "rejected");
  };
  if (!s) return <section className="gs-panel"><h1>Decision Center</h1><p className="muted">Waiting for the mission server…</p></section>;
  const phys = d?.evidence.physical;
  const model = d?.evidence.model;
  const sel = full ? full.models[full.selected_model] : null;

  return (
    <div className="pred">
      <section className="gs-panel">
        <header className="panel-head">
          <h1>Intelligent Decision Center</h1>
          <span className="tag">RECOMMENDATION ONLY · NEVER AN EXECUTION AUTHORISATION</span>
        </header>
        <p className="muted small">Active practice copy: <b>{s.scenario?.name ?? "none (open “Plan avoidance” in the Simulator)"}</b>. The policy weighs the physical screening of this copy and,
          optionally, a genuine model prediction on a historical CDM event — that pairing is <b>illustrative</b>, because a practice copy has no CDM history.</p>
        <div className="panel-tools">
          <label>Link prediction&nbsp;
            <select value={link} onChange={(e) => setLink(e.target.value)}>
              <option value="">None — physical screening only</option>
              {[...(s.predictions ?? [])].reverse().map((p) => (
                <option key={p.prediction_id} value={p.prediction_id}>CDM event {p.event_id} · {p.horizon_days} d · {p.model_version}</option>))}
            </select>
          </label>
          <button className="btn primary" disabled={busy || state.stale} onClick={assess}>{busy ? "Assessing…" : "Assess decision"}</button>
          {!s.predictions?.length && <Link className="btn" to="/ground-station/prediction">Run a prediction first (optional)</Link>}
        </div>
        {msg && <p className="warn-text">{msg}</p>}
      </section>

      {!d ? <section className="gs-panel"><p className="muted">No decision has been assessed yet.</p></section> : (
        <>
          <section className={`gs-panel decision decision-${OUTCOME_TONE[d.outcome]}`}>
            <div className="decision-head">
              <div><span className="muted small">Outcome</span><div className="decision-outcome">{OUTCOME_LABEL[d.outcome]}</div></div>
              <div className="muted small">{d.decision_id} · assessed at sim {formatSimTime(d.sim_time)} · generation {d.generation}
                {d.generation !== s.generation && <b className="warn-text"> · stale (timeline changed)</b>}</div>
            </div>
            <p className="small">{d.authorisation}</p>
            {d.outcome === "MANOEUVRE_ASSESSMENT" && <Link className="btn primary" to="/ground-station/digital-twin">Assess candidate manoeuvres in the digital twin →</Link>}
            {d.outcome === "HUMAN_REVIEW" && <p className="small"><b>Escalated:</b> data or confidence is insufficient for an automated recommendation — an operator must review the evidence below.</p>}
          </section>

          <div className="cdm-grid dc-grid">
            <section className="gs-panel">
              <h2>Policy checks</h2>
              <table className="log-table"><thead><tr><th>Check</th><th>Status</th><th>Detail</th></tr></thead>
                <tbody>{d.reasons.map((r, i) => (
                  <tr key={i}><td className="mono">{r.check}</td><td><span className={`chip chip-${r.status}`}>{r.status}</span></td><td className="small">{r.detail}</td></tr>))}</tbody></table>
            </section>
            <section className="gs-panel">
              <h2>Evidence</h2>
              <h3>Physical (practice copy)</h3>
              {phys ? (
                <dl className="kv">
                  <dt>Conjunction</dt><dd className="mono">{phys.conjunction_id}</dd>
                  <dt>Refined miss distance</dt><dd className="mono">{phys.miss_km.toFixed(3)} km</dd>
                  <dt>TCA</dt><dd className="mono">{formatSimTime(phys.tca_s)}</dd>
                  <dt>Collision probability</dt><dd>{phys.collision_probability === null ? <b className="warn-text">{PC_UNAVAILABLE}</b>
                    : <span className="mono">{fmtPc(phys.collision_probability)} <span className="muted small">(assumed covariance &amp; sizes)</span></span>}</dd>
                </dl>) : <p className="muted">No conjunction.</p>}
              <h3>Model (historical CDM event)</h3>
              {model ? (
                <dl className="kv">
                  <dt>Pairing</dt><dd><b>{model.pairing}</b></dd>
                  <dt>Model version</dt><dd className="mono">{model.model_version}</dd>
                  <dt>Predicted final log10 risk</dt><dd className="mono">{model.predicted_final_log10_risk?.toFixed(2)}</dd>
                  <dt>Calibrated P(dangerous)</dt><dd className="mono">{model.danger_probability_calibrated?.toFixed(2)}</dd>
                  <dt>Reliability (test PR-AUC)</dt><dd className="mono">{model.selected_test_pr_auc?.toFixed(3) ?? "N/A"}</dd>
                  <dt>Eligible CDMs</dt><dd className="mono">{model.n_eligible_cdms}{model.in_sample ? " · in-sample event" : " · held-out event"}</dd>
                </dl>) : <p className="muted small">No model prediction linked to this decision.</p>}
            </section>
          </div>

          <section className="gs-panel">
            <h2>Explainability — linked prediction</h2>
            {!model ? <p className="muted small">Link a prediction to see which features drove the model's output.</p>
              : !full ? <p className="muted small">Loading the full prediction (kept in server memory, most recent 50)…</p>
              : full.explanation ? (
                <>
                  <Note>Exact TreeSHAP contributions of the {full.explanation.explains_model} risk-value model ({full.explanation.target}; base value {full.explanation.bias.toFixed(2)}).
                    Feature kinds: <b>engineered from eligible CDMs</b> = transformed raw CDM fields; <b>learned GRU embedding</b> = learned representation.
                    Reliability: test PR-AUC {sel?.test_pr_auc.toFixed(3)}, {sel?.calibration_method} calibration. SHAP explains the model — it does not establish physical causation.</Note>
                  <ShapBars e={full.explanation} />
                </>)
              : <p className="muted small">The selected model ({full.selected_model}) is not tree-based, so TreeSHAP is not available; see the X-ray scan on the AI Risk Prediction page for GRU attributions.</p>}
          </section>

          <CostPolicyPanel />
          <section className="gs-panel">
            <h2>Mission decision policy</h2>
            <dl className="kv kv-cols">{Object.entries(d.policy).map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd className="mono">{String(v)}</dd></Fragment>)}</dl>
          </section>
        </>
      )}
    </div>
  );
}
