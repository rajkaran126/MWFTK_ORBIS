import { useEffect, useState } from "react";

/** In-browser frame benchmark: /simulator?bench=30[&label=rtx4050-high]
 *  Measures real frame-to-frame times with requestAnimationFrame (3 s warm-up, then N seconds), reports
 *  average / minimum (1-s windows) FPS and the frame-time distribution, and stores the result on the server.
 *  A run during which the tab was hidden is marked INVALID (browsers throttle hidden tabs). */
export interface BenchResult {
  kind: "simulator_fps"; label: string; valid: boolean; invalid_reason?: string; seconds: number; frames: number;
  avg_fps: number; min_fps_1s: number; frame_ms: { p50: number; p95: number; p99: number; max: number };
  pct_frames_over_33ms: number; renderer: string; resolution: string; device_pixel_ratio: number; quality: string;
  camera: string; js_heap_mb: number | null; gpu_memory: string; user_agent: string; measured_at: string;
}

function renderer(): string {
  try {
    const gl = document.createElement("canvas").getContext("webgl2") ?? document.createElement("canvas").getContext("webgl");
    if (!gl) return "no WebGL";
    const ext = gl.getExtension("WEBGL_debug_renderer_info");
    return ext ? String(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL)) : String(gl.getParameter(gl.RENDERER));
  } catch { return "unknown"; }
}

const q = (xs: number[], p: number) => xs[Math.min(xs.length - 1, Math.round((p / 100) * (xs.length - 1)))];

export function Benchmark({ seconds, label, quality, camera }: { seconds: number; label: string; quality: string; camera: string }) {
  const [phase, setPhase] = useState<"warmup" | "running" | "done">("warmup");
  // warm-up waits for the tab to be visible, so a run started in a background tab still measures correctly
  const [res, setRes] = useState<BenchResult | null>(null);
  const [stored, setStored] = useState<string | null>(null);

  useEffect(() => {
    let raf = 0, last = performance.now(), start = 0, hidden = document.hidden;
    const dts: number[] = [], stamps: number[] = [];
    const warm = performance.now() + 3000;
    const onVis = () => { if (document.hidden) hidden = true; };
    document.addEventListener("visibilitychange", onVis);
    let warm2 = warm;
    const loop = (now: number) => {
      const dt = now - last; last = now;
      if (!start && document.hidden) warm2 = now + 3000; // restart the warm-up until the tab is shown
      if (now >= Math.max(warm, warm2)) {
        if (!start) { start = now; hidden = document.hidden; setPhase("running"); } // only the measured window counts
        else { dts.push(dt); stamps.push(now); }
      }
      if (start && now - start >= seconds * 1000) return finish(now);
      raf = requestAnimationFrame(loop);
    };
    const finish = (now: number) => {
      const sorted = dts.slice().sort((a, b) => a - b);
      const windows: number[] = [];
      for (let t = start; t + 1000 <= now; t += 1000) windows.push(stamps.filter((s) => s > t && s <= t + 1000).length);
      const mem = (performance as unknown as { memory?: { usedJSHeapSize: number } }).memory;
      const r: BenchResult = {
        kind: "simulator_fps", label, valid: !hidden, invalid_reason: hidden ? "tab was hidden during the run (throttled)" : undefined,
        seconds, frames: dts.length, avg_fps: +(dts.length / ((now - start) / 1000)).toFixed(1),
        min_fps_1s: windows.length ? Math.min(...windows) : 0,
        frame_ms: { p50: +q(sorted, 50).toFixed(2), p95: +q(sorted, 95).toFixed(2), p99: +q(sorted, 99).toFixed(2), max: +sorted[sorted.length - 1].toFixed(2) },
        pct_frames_over_33ms: +((100 * dts.filter((d) => d > 33.4).length) / dts.length).toFixed(2),
        renderer: renderer(), resolution: `${innerWidth}x${innerHeight}`, device_pixel_ratio: devicePixelRatio, quality, camera,
        js_heap_mb: mem ? +(mem.usedJSHeapSize / 2 ** 20).toFixed(1) : null,
        gpu_memory: "not exposed to web pages — read Task Manager > Performance > GPU > Dedicated GPU memory during the run",
        user_agent: navigator.userAgent, measured_at: new Date().toISOString(),
      };
      setRes(r); setPhase("done");
      fetch("/api/benchmarks", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(r) })
        .then((x) => x.json()).then((j) => setStored(j.stored ?? null)).catch(() => setStored(null));
    };
    raf = requestAnimationFrame(loop);
    return () => { cancelAnimationFrame(raf); document.removeEventListener("visibilitychange", onVis); };
  }, [seconds, label, quality, camera]);

  const download = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(res, null, 2)], { type: "application/json" }));
    a.download = `orbis-fps-${label}.json`;
    a.click();
  };
  return (
    <div className="bench" role="status">
      <b>FPS benchmark</b> · {label} · {quality} · camera {camera}
      {phase !== "done" ? <div>{phase === "warmup" ? "warming up (3 s)…" : `measuring ${seconds} s — keep this tab visible…`}</div> : res && (
        <>
          {!res.valid && <div className="bench-bad">INVALID: {res.invalid_reason}</div>}
          <div className="mono">avg {res.avg_fps} FPS · min (1 s) {res.min_fps_1s} FPS · {res.frames} frames</div>
          <div className="mono">frame ms p50 {res.frame_ms.p50} · p95 {res.frame_ms.p95} · p99 {res.frame_ms.p99} · max {res.frame_ms.max} · {res.pct_frames_over_33ms}% &gt; 33 ms</div>
          <div className="small">{res.renderer} · {res.resolution} @ {res.device_pixel_ratio}x · heap {res.js_heap_mb ?? "N/A"} MB</div>
          <div className="small">{stored ? `saved on server: data/benchmarks/${stored}` : "not saved on server"} · <button onClick={download}>Download JSON</button></div>
        </>
      )}
    </div>
  );
}
