import { debrisOrbits, setDebrisOrbits, WATCH_COLORS } from "../../rendering/LiveLayer";
import { classColor } from "../../simulation/catalogue";
import { ContextPanel, ScenarioContext } from "./ContextPanel";
import type { InspectPair } from "../../types/mission";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { LinkBadge, PairingGate } from "../../components/MissionLink";
import { CAMERA_MODES, canonicalMode, OrbitalScene, setTracking, tracking, QUALITY, type CameraMode, type Overlays, type PerfSample } from "../../rendering/OrbitalScene";
import { useMission, useMissionCommand } from "../../providers/MissionProvider";
import { formatSimTime, simUtc } from "../../utils/format";
import { ErrorBoundary, webglAvailable } from "../../components/ErrorBoundary";
import "./simulator.css";
import { Benchmark } from "./Benchmark";
import { SandboxPanel } from "./SandboxPanel";
import { ViewHistory } from "./ViewHistory";

const R_EARTH = 6378.137;
const len = (v: number[]) => Math.hypot(v[0], v[1], v[2]);
const stored = (k: string, d: string) => (typeof localStorage !== "undefined" && localStorage.getItem(k)) || d;

/** Laptop 1: immersive orbital environment. Read-only view of the authoritative mission; the only
 *  command it may send is SELECT_OBJECT. Clock control belongs to the ground station operator. */
export function SpaceSimulator() {
  const mission = useMission();
  const [chosen, setChosen] = useState<InspectPair | null>(null);
  const catalogue = mission.session?.live;
  const inspection = catalogue?.inspect;
  // A pair focus is local to this viewport. Preserve the shared server order.
  const displayed = chosen && mission.session && inspection?.pairs.includes(chosen)
    ? {...mission,session:{...mission.session,live:{...catalogue!,inspect:{...inspection,
        pairs:[chosen,...inspection.pairs.filter(p=>p!==chosen)]}}}} : mission;
  const send = useMissionCommand();
  const [mode, setMode] = useState<CameraMode>(canonicalMode(stored("orbis.cam", "global")));
  const q = "high"; // one graphics level (the selector was removed)
  const [bench] = useState(() => {
    const u = new URLSearchParams(location.search), sec = Number(u.get("bench"));
    return sec > 0 ? { seconds: Math.min(300, sec), label: (u.get("label") ?? "run").replace(/[^A-Za-z0-9_-]/g, "").slice(0, 40) || "run" } : null;
  });
  const [overlays, setOverlays] = useState<Overlays>({ labels: true, trajectories: true, velocity: false, tca: true, uncertainty: false });
  const [tex, setTex] = useState<{ day: boolean; night: boolean } | null>(null);
  const [sky, setSky] = useState<boolean | null>(null);
  const onSky = useCallback((ok: boolean) => setSky(ok), []);
  const [perf, setPerf] = useState<PerfSample | null>(null);

  const perfRef = useRef<PerfSample>({ fps: 0, minFps: 0, p95FrameMs: 0, frames: 0 });
  const rootRef = useRef<HTMLDivElement>(null);
  const [gl] = useState(webglAvailable);

  useEffect(() => { localStorage.setItem("orbis.cam", mode); }, [mode]);
  useEffect(() => {
    const id = setInterval(() => setPerf({ ...perfRef.current }), 1000);
    const key = (e: KeyboardEvent) => {
      const n = Number(e.key);
      if (e.target instanceof HTMLInputElement) return;
      if (e.key === "Escape") { setTracking(false); return; } // release the tracked satellite (God's Eye View)
      if (n >= 1 && n <= CAMERA_MODES.length) setMode(CAMERA_MODES[n - 1].id);
    };
    const pick = (e: Event) => setMode(canonicalMode(String((e as CustomEvent).detail)));
    addEventListener("keydown", key);
    addEventListener("orbis:camera", pick);
    return () => { clearInterval(id); removeEventListener("keydown", key); removeEventListener("orbis:camera", pick); };
  }, []);
  // Follow operator camera requests from the ground station (local changes remain possible afterwards).
  const camReq = mission.session?.camera_request?.command_id;
  useEffect(() => {
    const m = mission.session?.camera_request?.mode;
    if (camReq && m) {
      setMode(canonicalMode(m));
      if (m === "follow" || m === "live_follow") setTracking(true); // e.g. LLUVIA "track the ISS": Globe + tracking
    }
  }, [camReq]); // eslint-disable-line react-hooks/exhaustive-deps
  const onTex = useCallback((s: { day: boolean; night: boolean }) => setTex(s), []);

  const { session, clock, connection, stale, objects } = mission;
  const meta = session?.objects_meta ?? [];
  const sel = objects.find((o) => o.object_id === session?.selected_object) ?? objects[0];
  const selMeta = meta.find((m) => m.object_id === sel?.object_id);
  const conj = session?.conjunction;
  const live = session?.operating_mode === "live_monitoring";
  const toggle = (k: keyof Overlays) => setOverlays((o) => ({ ...o, [k]: !o[k] }));

  return (
    <div className="simx" ref={rootRef}>
      <PairingGate role="simulator" />
      {gl ? (
        <ErrorBoundary fallback={(e) => <div className="sim-fallback">3D rendering failed: {e.message}. Orbital state remains available on the Ground Station.</div>}>
          <OrbitalScene mission={displayed} mode={mode} quality={QUALITY[q]} overlays={overlays} perf={perfRef} onTextureStatus={onTex} onSkyStatus={onSky} />
        </ErrorBoundary>
      ) : (
        <div className="sim-fallback">WebGL is not available in this browser, so the 3D orbital view cannot render. The mission state below is still live.</div>
      )}

      {bench && <Benchmark seconds={bench.seconds} label={bench.label} quality={q} camera={mode} />}
      <header className="hud hud-tl">
        <Link to="/" className="hud-brand" style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
          <img src="/branding/orbis-mark.png" alt="" style={{ width: 22, height: 18, objectFit: "contain" }} />
          ORBIS · Space Simulation
        </Link>
        <div className="hud-row">
          <LinkBadge />
          <span className={`pill ${connection === "open" && !stale ? "ok" : "bad"}`}>{connection === "open" ? (stale ? "Stale state" : "Live") : connection}</span>
          <span>Session <b>{session?.session_id ?? "—"}</b></span>
          <span>Gen {session?.generation ?? "—"}</span>
        </div>
        {live ? <LiveClock /> : (<>
          <div className="hud-time mono">{clock ? formatSimTime(clock.sim_time) : "T+--:--:--"} · {clock?.running ? `${clock.time_scale}×` : "paused"}</div>
          <div className="hud-sub mono">{session?.scenario && clock ? simUtc(session.scenario.epoch_utc, clock.sim_time) : ""} (simulated UTC)</div>
        </>)}
        {session?.operating_mode === "live_monitoring"
          ? <div className="hud-tag live-tag">LIVE MONITORING — public data · SGP4 estimates from published elements · UTC</div>
          : <div className="hud-tag">PRACTICE COPY — {session?.scenario?.name ?? "none"} · built from real orbit data · nothing real is changed</div>}
        <ViewHistory mode={mode} setMode={setMode} />
      </header>

      <aside className="hud hud-tr">
        <label className="hud-field">Camera
          <select value={mode} onChange={(e) => setMode(e.target.value as CameraMode)}>
            {CAMERA_MODES.map((c, i) => <option key={c.id} value={c.id}>{i + 1}. {c.label}</option>)}
          </select>
        </label>
        <span className="hud-hint">{MODE_HINT[mode] ?? ""}</span>
        <TwinHud />
        {!live && <div className="hud-toggles">
          {(["labels", "trajectories", "velocity", "tca", "uncertainty"] as (keyof Overlays)[]).map((k) => (
            <button key={k} className={overlays[k] ? "on" : ""} onClick={() => toggle(k)} aria-pressed={overlays[k]}>
              {{ labels: "Labels", trajectories: "Orbits", velocity: "Velocity", tca: "Closest approach", uncertainty: "Uncertainty" }[k]}
            </button>
          ))}
        </div>}
        <div className="hud-perf mono">{perf && perf.frames ? `${perf.fps.toFixed(0)} FPS · min ${perf.minFps.toFixed(0)} · p95 ${perf.p95FrameMs.toFixed(1)} ms` : "measuring FPS…"}</div>
      </aside>

      {session?.operating_mode === "live_monitoring" ? <><LiveHud /><ContextPanel viewed={mode==="conjunction"?displayed.session?.live?.inspect?.pairs[0]:undefined} inspectPair={pair=>{setTracking(false);setChosen(pair);setMode("conjunction");}} /></> : (
      <section className="hud hud-bl">
        <div className="hud-objs">
          {meta.map((m) => (
            <button key={m.object_id} className={session?.selected_object === m.object_id ? "on" : ""}
              disabled={connection !== "open" || stale} onClick={() => send("SELECT_OBJECT", { object_id: m.object_id })}>
              <i style={{ background: m.role === "primary" ? "#7952cc" : "#f0a830" }} />{m.name}
            </button>
          ))}
        </div>
        {sel && selMeta && (
          <dl className="hud-kv mono">
            <div><dt>Altitude</dt><dd>{(len(sel.r_km) - R_EARTH).toFixed(1)} km</dd></div>
            <div><dt>Speed</dt><dd>{len(sel.v_km_s).toFixed(3)} km/s</dd></div>
            <div><dt>Inclination</dt><dd>{selMeta.summary.inclination_deg.toFixed(2)}°</dd></div>
            <div><dt>Period</dt><dd>{selMeta.summary.period_s ? (selMeta.summary.period_s / 60).toFixed(1) + " min" : "N/A"}</dd></div>
          </dl>
        )}
        {conj && (
          <div className="hud-conj">
            <b>Closest approach</b> T+{conj.tca_s.toFixed(1)} s ({clock ? formatSimTime(conj.tca_s - clock.sim_time).replace("T", "in ") : ""}) ·
            miss <b>{conj.miss_km.toFixed(3)} km</b> · rel. speed {conj.rel_speed_km_s.toFixed(2)} km/s
            <div className="hud-note">Collision probability: {conj.collision_probability ?? "unavailable — insufficient physical inputs"}</div>
          </div>
        )}
        {overlays.uncertainty && <div className="hud-note">Uncertainty regions are not drawn. Public orbit data publishes no uncertainty; a placed-object practice copy uses an assumed covariance only for its collision chance. No ellipsoid is shown, to avoid implying more than the data supports.</div>}
        <div className="hud-note">
          Spacecraft models are enlarged for visibility and zoom with the Earth (shown about 600 km across); very close up they are at true size.
          {" "}Earth: {tex === null ? "loading…" : tex.day ? "textured" : "procedural (Earth textures not installed)"} ·
          attitude assumed velocity-aligned · two-body orbits from server ·
          Sky: {sky === null ? "loading…" : sky ? "NASA SVS Deep Star Maps 2020 (Gaia DR2), true J2000 star positions" : "procedural starfield (star map not installed)"} ·
          Moon: low-precision ephemeris, true size and phase
        </div>
      </section>
      )}

      {!live && <ScenarioContext />}
      <SandboxPanel />
      <footer className="hud hud-br mono">
        Live UTC from the server · keys 1–3 switch camera · Esc stops tracking · Backspace goes back
        <br />Planets: real positions, enlarged for visibility · maps Solar System Scope (CC BY 4.0)
      </footer>
    </div>
  );
}

/** Digital-twin status on the simulator laptop (same server state as the ground station). */
function TwinHud() {
  const { session } = useMission();
  const live = (session?.candidates ?? []).filter((c) => c.generation === session?.generation);
  const approved = live.find((c) => c.status === "approved");
  const last = session?.manoeuvres?.length ? session.manoeuvres[session.manoeuvres.length - 1] : null;
  if (session?.operating_mode === "live_monitoring" || (!live.length && !last)) return null;
  const n = (st: string) => live.filter((c) => c.status === st).length;
  return (
    <div className="hud-twin">
      <b>Digital twin</b> · <span className="ok">{n("validated")} validated</span> · <span className="bad">{n("rejected_by_validation")} rejected</span>
      {approved && <div className="mono">Approved {approved.candidate_id}: simulated burn at {formatSimTime(approved.manoeuvre_time_s)}</div>}
      {last && <div className="mono">Executed {last.candidate_id}: miss {last.miss_before_km.toFixed(3)} → {last.miss_after_km.toFixed(3)} km</div>}
      <div className="hud-hint" title="Orbit lines appear when the camera is more than 20 km from the focus.">Dashed: candidates (cyan valid · red rejected) · purple: original orbit</div>
    </div>
  );
}

/** Selected live object: the server's SGP4 estimate (same numbers as the ground station). */
function LiveHud() {
  const m = useMission();
  const live = m.session?.live;
  const est = m.live?.payload.selected;
  const e = live?.selected_entry;
  const utc = m.live ? new Date(m.live.payload.unix * 1000 + (performance.now() - m.live.receivedAt)) : null;
  return (
    <section className="hud hud-bl" aria-label="Live selection">
      <div className="mono small">{utc ? `${utc.toISOString().slice(0, 19).replace("T", " ")} UTC` : "waiting for live state…"} · catalogue {live?.catalogue_version ?? "—"} · {live?.objects ?? 0} objects</div>
      <div className="live-legend" aria-label="Marker legend">
        {Object.entries(live?.classes ?? {}).map(([k, n]) => (
          <span key={k}><i style={{ background: classColor(live, k) }} />{CLASS_NAMES[k] ?? k} <b>{n}</b></span>))}
        <label className="legend-switch"><input type="checkbox" defaultChecked={debrisOrbits.on} onChange={(e) => setDebrisOrbits(e.target.checked)} /> Show every debris orbit</label>
      </div>
      <div className="small muted-hud">Each dot is one real object from the public CelesTrak catalogue at its SGP4-estimated position. Dots are symbols with a fixed on-screen size;
        the selected object is drawn as its model. Dots behind the Earth are hidden and cannot be picked.</div>
      {!e ? <div className="small">Click any dot to fly to it and track it · Shift-click 2–4 dots to inspect their conjunctions (camera 2).</div> : (
        <>
          {e.class !== "debris" && <TrackBar name={e.name} />}
          <div><b>{e.name}</b> <span className="mono">NORAD {e.norad_id}</span> · {e.class}</div>
          {e.debris_watch && <div className="small"><b style={{ color: WATCH_COLORS[e.debris_watch.tier] }}>DEBRIS WATCH {e.debris_watch.tier}</b>{" "}
            {e.debris_watch.role === "debris" ? "debris fragment" : "threatened"} · with {e.debris_watch.partner} · TCA {e.debris_watch.tca.slice(0, 16).replace("T", " ")} UTC
            {e.debris_watch.pc != null ? ` · Pc ${e.debris_watch.pc.toExponential(1)} (Space-Track)` : ""}</div>}
          {est && est.norad_id === e.norad_id ? (
            <div className="mono small">alt {est.altitude_km.toFixed(1)} km · {est.speed_km_s.toFixed(3)} km/s · lat {est.latitude_deg.toFixed(2)}° lon {est.longitude_deg.toFixed(2)}°</div>
          ) : <div className="small">estimate pending…</div>}
          <div className="small">Elements {e.element_set.format} epoch {e.element_set.epoch_utc.slice(0, 16)}Z · age {e.epoch_age_days.toFixed(2)} d ({e.freshness}) · propagated estimate, not an observation</div>
          {e.norad_id === 25544 && <div className="small">ISS model: {m.live?.payload.iss_telemetry.status === "live" ? "articulated from NASA ISSLive joint telemetry" : "nominal pose (public telemetry not available)"}</div>}
        </>)}
    </section>
  );
}

const CLASS_NAMES: Record<string, string> = {
  stations: "Crewed stations & visitors", imaging: "Earth observation / weather", nav: "Navigation (GPS etc.)", telecom: "Communications",
  starlink: "Starlink", probes: "Science / other payloads", debris: "Rocket bodies & debris",
};

const MODE_HINT: Partial<Record<CameraMode, string>> = {
  global: "Drag / two-finger swipe rotates · pinch / wheel zooms · click a satellite to fly to it and track it · Esc releases",
  conjunction: "Shift-click 2–4 dots to inspect their closest approaches · drag / wheel to inspect",
  comparison: "Hypothetical what-if for the inspected pair (Ground Station → Live Monitoring) · never moves a real spacecraft",
};

/** Live UTC clock (the server's live-monitoring sample time, advanced locally between 1 Hz samples). */
function LiveClock() {
  const m = useMission();
  const [, tick] = useState(0);
  useEffect(() => { const id = setInterval(() => tick((n) => n + 1), 500); return () => clearInterval(id); }, []);
  if (!m.live) return <div className="hud-time mono">waiting for live state…</div>;
  const t = new Date(m.live.payload.unix * 1000 + (performance.now() - m.live.receivedAt));
  return <div className="hud-time mono">{t.toISOString().slice(0, 19).replace("T", " ")} UTC · live</div>;
}

/** Tracking status and controls for the selected satellite (God's Eye View-style tracked entity). */
function TrackBar({ name }: { name: string }) {
  const [on, setOn] = useState(tracking.on);
  const [scale, setScale] = useState(1);
  useEffect(() => {
    const f = (e: Event) => setOn(Boolean((e as CustomEvent).detail));
    addEventListener("orbis:tracking", f);
    const id = setInterval(() => setScale((window as any).__orbisModelScale ?? 1), 300);
    return () => { removeEventListener("orbis:tracking", f); clearInterval(id); };
  }, []);
  return (
    <div className="hud-row small">
      {on ? <><span className="pill ok">TRACKING</span><span>{name}</span><button className="hud-btn" onClick={() => setTracking(false)}>Stop tracking (Esc)</button></>
        : <button className="hud-btn" onClick={() => { window.dispatchEvent(new CustomEvent("orbis:camera", { detail: "global" })); setTracking(true); }}>Track {name}</button>}
      <span className="muted-hud">{scale > 1.05 ? `model enlarged ×${scale < 100 ? scale.toFixed(1) : Math.round(scale).toLocaleString()} to stay visible — not to scale` : "model at true size"}</span>
    </div>
  );
}
