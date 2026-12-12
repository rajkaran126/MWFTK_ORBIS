import { useEffect, useRef, useState } from "react";
import type { Prediction } from "./api";

/** Data-driven "X-ray scan" of the GRU for one prediction: hidden-state activations per eligible CDM (heat strip),
 *  integrated-gradients attribution per CDM (bars) and the risk trend, with the information-gate cut-off.
 *  Every cell is a real value returned by the server for this event; nothing is illustrative. */
export function XrayScan({ p }: { p: Prediction }) {
  const cv = useRef<HTMLCanvasElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const H = p.xray.hidden_states, A = p.xray.attribution, T = H.length;
  const ttca = p.eligible_time_to_tca, risk = p.eligible_risk;
  const maxAbsH = Math.max(1e-6, ...H.flat().map(Math.abs));
  const maxAbsA = Math.max(1e-6, ...A.map(Math.abs));
  const totAbs = A.reduce((s, a) => s + Math.abs(a), 0) || 1;

  useEffect(() => {
    const c = cv.current;
    if (!c) return;
    const w = c.clientWidth, h = 300, d = Math.min(2, devicePixelRatio || 1);
    c.width = w * d; c.height = h * d; c.style.height = `${h}px`;
    const g = c.getContext("2d");
    if (!g) return;
    g.setTransform(d, 0, 0, d, 0, 0);
    g.fillStyle = "#05080f"; g.fillRect(0, 0, w, h);
    const L = 54, R = 96, top = 66, hh = 140, colW = (w - L - R) / T;
    g.font = "11px ui-monospace, Consolas, monospace";
    g.fillStyle = "#7f9bbf";
    g.fillText("risk", 8, 30); g.fillText("hidden", 8, top + 14); g.fillText("state", 8, top + 28); g.fillText("IG", 8, top + hh + 34);
    // risk trend (log10) of eligible CDMs
    const rMin = Math.min(...risk) - 0.5, rMax = Math.max(...risk) + 0.5; // fit to this event's range
    g.strokeStyle = "#5dcaf0"; g.lineWidth = 2; g.beginPath();
    risk.forEach((r, i) => { const x = L + colW * (i + 0.5), y = 10 + (1 - (r - rMin) / (rMax - rMin || 1)) * 46; i ? g.lineTo(x, y) : g.moveTo(x, y); });
    g.stroke();
    // hidden-state heat strip: rows = units, cols = CDMs; brightness = |activation|, hue = sign
    const U = H[0]?.length ?? 0, uh = hh / Math.max(1, U);
    for (let i = 0; i < T; i++) for (let u = 0; u < U; u++) {
      const v = H[i][u] / maxAbsH, a = Math.abs(v);
      g.fillStyle = v >= 0 ? `rgba(${90 + 165 * a | 0},${170 + 85 * a | 0},255,${0.08 + 0.92 * a})` : `rgba(255,${150 + 60 * (1 - a) | 0},${80 + 60 * (1 - a) | 0},${0.08 + 0.92 * a})`;
      g.fillRect(L + colW * i + 1, top + u * uh, Math.max(1, colW - 2), Math.max(1, uh - 0.6));
    }
    // integrated-gradients attribution per CDM (toward higher / lower predicted risk)
    const base = top + hh + 44;
    A.forEach((a, i) => {
      const bh = (Math.abs(a) / maxAbsA) * 34;
      g.fillStyle = i === hover ? "#ffffff" : a >= 0 ? "#f0b429" : "#7f9bbf";
      g.fillRect(L + colW * i + colW * 0.22, a >= 0 ? base - bh : base, colW * 0.56, bh);
    });
    g.strokeStyle = "#2a3550"; g.beginPath(); g.moveTo(L, base); g.lineTo(w - R, base); g.stroke();
    // x labels: days before TCA
    g.fillStyle = "#b8c8dd";
    const every = Math.ceil(T / 12);
    ttca.forEach((t, i) => i % every === 0 && g.fillText(`${t.toFixed(1)}d`, L + colW * i + 2, h - 6));
    // information gate at the right edge: everything shown is >= horizon
    g.strokeStyle = "#f0b429"; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(w - R + 6, 4); g.lineTo(w - R + 6, h - 18); g.stroke(); g.setLineDash([]);
    g.fillStyle = "#f0b429"; g.fillText(`${p.horizon_days * 24} h cut-off`, w - R + 10, 18);
    g.fillStyle = "#56627a"; g.fillText(`${p.n_total_cdms - p.n_eligible_cdms} later`, w - R + 10, top + 30); g.fillText("CDMs not", w - R + 10, top + 44); g.fillText("used", w - R + 10, top + 58);
    if (hover !== null) { g.strokeStyle = "#fff"; g.lineWidth = 1; g.strokeRect(L + colW * hover + 0.5, top - 4, colW - 1, hh + 84); }
  }, [p, hover, H, A, T, ttca, risk, maxAbsH, maxAbsA]);

  const onMove = (e: React.MouseEvent) => {
    const c = cv.current!, r = c.getBoundingClientRect(), L = 54, R = 96, colW = (r.width - L - R) / T;
    const i = Math.floor((e.clientX - r.left - L) / colW);
    setHover(i >= 0 && i < T ? i : null);
  };
  return (
    <section className="gs-panel xray">
      <header className="panel-head">
        <h2>Deep-learning X-ray scan</h2>
        <span className="muted small">{p.xray.model} · event {p.event_id} · {p.n_eligible_cdms} eligible CDMs</span>
      </header>
      <div className="xray-canvas"><canvas ref={cv} onMouseMove={onMove} onMouseLeave={() => setHover(null)} role="img"
        aria-label="GRU hidden-state activations and per-message attribution for the eligible CDMs of this event" /></div>
      <p className="muted small xray-cap">
        {hover === null
          ? "Hover a column to read that message. Blue/orange cells: positive/negative GRU hidden-state activation. Bars: integrated-gradients contribution of each CDM to the predicted final risk (amber raises it, grey lowers it)."
          : `CDM ${hover + 1}: ${ttca[hover].toFixed(2)} days before TCA · risk log10 ${risk[hover].toFixed(2)} · attribution ${A[hover] >= 0 ? "+" : ""}${A[hover].toFixed(3)} (${Math.round((100 * Math.abs(A[hover])) / totAbs)}% of total |attribution|)`}
      </p>
    </section>
  );
}
