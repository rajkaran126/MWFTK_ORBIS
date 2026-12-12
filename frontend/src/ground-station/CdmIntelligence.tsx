import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, type CdmEventRow, type CdmHistory } from "./api";
import { Plot } from "./Plot";

const PAGE = 50;

/** Historical ESA Kelvins CDM events (real conjunction data messages — distinct from the synthetic orbital scenarios). */
export function CdmIntelligence() {
  const [split, setSplit] = useState("test");
  const [danger, setDanger] = useState<"all" | "1" | "0">("all");
  const [page, setPage] = useState(0);
  const [rows, setRows] = useState<{ total: number; events: CdmEventRow[] } | null>(null);
  const [sel, setSel] = useState<number | null>(null);
  const [hist, setHist] = useState<CdmHistory | null>(null);
  const [horizon, setHorizon] = useState(2);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    const q = new URLSearchParams({ split, limit: String(PAGE), offset: String(page * PAGE) });
    if (danger !== "all") q.set("high_risk", danger === "1" ? "true" : "false");
    api<{ total: number; events: CdmEventRow[] }>(`/api/cdm/events?${q}`).then((r) => { setRows(r); setErr(null); if (sel === null && r.events[0]) setSel(r.events[0].event_id); })
      .catch((e) => setErr(e.message));
  }, [split, danger, page]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (sel === null) return;
    api<CdmHistory>(`/api/cdm/events/${sel}?horizon=${horizon}`).then(setHist).catch((e) => setErr(e.message));
  }, [sel, horizon]);

  const chart = useMemo(() => {
    if (!hist) return null;
    const el = hist.cdms.filter((c) => c.eligible), fut = hist.cdms.filter((c) => !c.eligible);
    return {
      data: [
        { x: el.map((c) => c.time_to_tca), y: el.map((c) => c.risk), mode: "lines+markers", name: `Available ≥ ${horizon} d before TCA`, line: { color: "#7952cc" }, marker: { size: 7 } },
        { x: fut.map((c) => c.time_to_tca), y: fut.map((c) => c.risk), mode: "markers", name: "Later CDMs (future at forecast time)", marker: { size: 7, color: "#fff", line: { color: "#9aa3b5", width: 1.5 } } },
      ],
      layout: {
        xaxis: { title: { text: "Days before TCA" }, autorange: "reversed", gridcolor: "#eef0f4" },
        yaxis: { title: { text: "Risk (log10 Pc)" }, gridcolor: "#eef0f4" },
        shapes: [
          { type: "rect", xref: "x", yref: "paper", x0: horizon, x1: 0, y0: 0, y1: 1, fillcolor: "rgba(240,168,48,.10)", line: { width: 0 } },
          { type: "line", xref: "x", yref: "paper", x0: horizon, x1: horizon, y0: 0, y1: 1, line: { color: "#f0a830", width: 2, dash: "dash" } },
          { type: "line", xref: "paper", x0: 0, x1: 1, y0: -6, y1: -6, line: { color: "#b42318", width: 1, dash: "dot" } },
        ],
        annotations: [{ x: horizon, y: 1, yref: "paper", text: `${horizon * 24} h information gate`, showarrow: false, xanchor: "left", font: { color: "#b45309" } }],
      },
    };
  }, [hist, horizon]);

  return (
    <div className="cdm">
      <section className="gs-panel">
        <header className="panel-head">
          <h1>CDM intelligence</h1>
          <span className="tag">HISTORICAL ESA KELVINS DATA · NOT THE SYNTHETIC SCENARIO</span>
        </header>
        <p className="muted small">Each event is a series of conjunction data messages (CDMs). Risk is log10 of the collision probability (−30 is the dataset floor). Only events whose final CDM is within 1 day of TCA are used (reliable target). Split is by event in time order (dates recovered from space weather): train before validation before test, so predictions on <b>test</b> events are genuine out-of-sample. The 48 h recommendation shows "—" when an event has no message 2 days or more before closest approach.</p>
        {err && <p className="warn-text">{err}</p>}
        <div className="panel-tools">
          <select value={split} onChange={(e) => { setSplit(e.target.value); setPage(0); }} aria-label="Split">
            {["test", "val", "train", "excluded_unreliable_target"].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <select value={danger} onChange={(e) => { setDanger(e.target.value as any); setPage(0); }} aria-label="Final risk class">
            <option value="all">All events</option><option value="1">Dangerous (final ≥ 1e-6)</option><option value="0">Not dangerous</option>
          </select>
          <span className="muted small">{rows ? `${rows.total} events` : "…"}</span>
          <button className="btn" disabled={page === 0} onClick={() => setPage(page - 1)}>Prev</button>
          <button className="btn" disabled={!rows || (page + 1) * PAGE >= rows.total} onClick={() => setPage(page + 1)}>Next</button>
        </div>
      </section>
      <div className="cdm-grid">
        <section className="gs-panel cdm-list">
          <table className="log-table">
            <thead><tr><th>Event</th><th>CDMs</th><th>Object</th><th>Final risk</th><th></th><th title="Cost-sensitive recommendation 48 h before closest approach (validation and test events)">Recommendation (48 h)</th></tr></thead>
            <tbody>
              {rows?.events.map((r) => (
                <tr key={r.event_id} className={sel === r.event_id ? "sel" : ""} onClick={() => setSel(r.event_id)} style={{ cursor: "pointer" }}>
                  <td className="mono">{r.event_id}</td><td className="mono">{r.n_cdm}</td><td>{r.c_object_type}</td>
                  <td className="mono">{r.final_risk.toFixed(2)}</td><td>{r.high_risk && <span className="kind k-command">DANGER</span>}</td>
                  <td>{r.recommendation_48h ? <span className={`chip chip-${r.recommendation_48h.outcome === "NO_MANOEUVRE" ? "pass" : r.recommendation_48h.outcome === "HUMAN_REVIEW" ? "warn" : "fail"}`}
                    title={`calibrated P(dangerous) ${r.recommendation_48h.danger_probability_calibrated.toFixed(3)}`}>
                    {r.recommendation_48h.outcome.replace(/_/g, " ")} · {r.recommendation_48h.confidence}</span> : <span className="muted small">{r.split === "train" ? "training event" : "—"}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        <section className="gs-panel">
          {hist && chart ? (
            <>
              <header className="panel-head">
                <h2>Event {hist.event_id} · {hist.c_object_type} · {hist.split}</h2>
                <div className="panel-tools">
                  <label className="muted small">Horizon&nbsp;
                    <select value={horizon} onChange={(e) => setHorizon(Number(e.target.value))}>{[6, 5, 4, 3, 2].map((h) => <option key={h} value={h}>{h} days</option>)}</select>
                  </label>
                  <Link className="btn primary" to={`/ground-station/prediction?event=${hist.event_id}&horizon=${horizon}`}>Predict this event</Link>
                </div>
              </header>
              <Plot data={chart.data} layout={chart.layout} height={300} label={`Risk history of event ${hist.event_id}`} />
              <p className="muted small">Final reported risk (retrospective, never a model input): <b className="mono">{hist.final_risk.toFixed(2)}</b> · {hist.cdms.filter((c) => c.eligible).length} of {hist.cdms.length} CDMs available at the {horizon * 24} h gate · red dotted line = 1e-6 danger threshold.</p>
            </>
          ) : <p className="muted">Select an event.</p>}
        </section>
      </div>
    </div>
  );
}
