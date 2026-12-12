import { useEffect, useRef, useState } from "react";

/** Minimal lazy Plotly wrapper (basic bundle) shared by ground-station charts. */
export function Plot({ data, layout, height = 260, label }: { data: any[]; layout?: Record<string, any>; height?: number; label: string }) {
  const el = useRef<HTMLDivElement>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    import("plotly.js-basic-dist-min").then(({ default: Plotly }) => {
      if (!alive || !el.current) return;
      Plotly.react(el.current, data, {
        height, margin: { l: 56, r: 16, t: 10, b: 42 }, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
        font: { family: "-apple-system, Segoe UI, sans-serif", size: 11, color: "#3c4a63" }, showlegend: true,
        legend: { orientation: "h", y: 1.12 }, ...layout,
      }, { displayModeBar: false, responsive: true });
    }).catch((e) => alive && setErr(String(e)));
    return () => { alive = false; };
  }, [data, layout, height]);
  useEffect(() => () => { const n = el.current; if (n) import("plotly.js-basic-dist-min").then(({ default: P }) => P.purge(n)); }, []);
  return err ? <p className="muted">Chart unavailable: {err}</p> : <div ref={el} role="img" aria-label={label} />;
}
