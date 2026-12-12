import { useEffect, useRef, useState } from "react";
import type { Conjunction } from "../types/mission";

/** Range between primary and secondary over the scenario window (server two-body states), with the
 *  refined TCA and the current simulation time. Plotly is loaded lazily to keep the main bundle small. */
export function RangeChart({ conj, simTime }: { conj: Conjunction; simTime: number }) {
  const el = useRef<HTMLDivElement>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    import("plotly.js-basic-dist-min").then(({ default: Plotly }) => {
      if (!alive || !el.current) return;
      const t = conj.range_profile.map((p) => p[0] / 60), r = conj.range_profile.map((p) => p[1]);
      Plotly.react(el.current, [
        { x: t, y: r, type: "scatter", mode: "lines", line: { color: "#7952cc", width: 2 }, name: "Range", hovertemplate: "T+%{x:.1f} min<br>%{y:.1f} km<extra></extra>" },
        { x: [conj.tca_s / 60], y: [conj.miss_km], type: "scatter", mode: "markers", marker: { color: "#f0a830", size: 9, line: { color: "#fff", width: 2 } },
          name: "Refined TCA", hovertemplate: `TCA T+${conj.tca_s.toFixed(1)} s<br>miss ${conj.miss_km.toFixed(3)} km<extra></extra>` },
      ], {
        margin: { l: 56, r: 16, t: 8, b: 40 }, height: 230, showlegend: false, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
        font: { family: "-apple-system, Segoe UI, sans-serif", size: 11, color: "#3c4a63" },
        xaxis: { title: { text: "Simulation time (min)" }, gridcolor: "#eef0f4", zeroline: false },
        yaxis: { title: { text: "Range (km), log" }, type: "log", gridcolor: "#eef0f4" },
        shapes: [{ type: "line", x0: simTime / 60, x1: simTime / 60, yref: "paper", y0: 0, y1: 1, line: { color: "#3977c8", width: 1.5, dash: "dot" } }],
      }, { displayModeBar: false, responsive: true });
    }).catch((e) => alive && setErr(String(e)));
    return () => { alive = false; };
  }, [conj, simTime]);
  useEffect(() => () => { if (el.current) import("plotly.js-basic-dist-min").then(({ default: P }) => el.current && P.purge(el.current)); }, []);
  return err ? <p className="muted">Chart unavailable: {err}</p> : <div ref={el} className="range-chart" role="img" aria-label="Range between objects versus simulation time" />;
}
