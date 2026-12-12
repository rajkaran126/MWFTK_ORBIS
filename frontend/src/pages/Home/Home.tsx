import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMission } from "../../providers/MissionProvider";
import { INTRO_KEY, mountExperience, type ExperienceHandle } from "./experience";
import "./home.css";

type Panel = null | "about" | "menu";

const reducedMotion = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * Homepage: two features — Mars = SIMULATION, Earth = WORKSPACE (ground station).
 * Clicking the portal travels between them; "Enter …" opens the workspace and joins the
 * existing mission session (the homepage never creates one).
 * Static DOM is rendered here; ./experience.ts drives media, canvas and animation.
 */
export function Home() {
  const navigate = useNavigate();
  const rootRef = useRef<HTMLElement>(null);
  const ctl = useRef<ExperienceHandle | null>(null);
  const [panel, setPanel] = useState<Panel>(null);
  const nav = useRef(navigate);
  nav.current = navigate;

  useLayoutEffect(() => {
    const reduced = reducedMotion();
    // ?intro=1 replays the opening explicitly (e.g. right before a demo).
    const force = new URLSearchParams(location.search).get("intro") === "1";
    const playIntro = force || (!reduced && sessionStorage.getItem(INTRO_KEY) !== "1");
    const h = mountExperience(rootRef.current!, { playIntro, reducedMotion: reduced, onEnter: (r) => nav.current(r) });
    ctl.current = h;
    return () => {
      h.destroy();
      ctl.current = null;
    };
  }, []);

  const enter = (route: string) => {
    setPanel(null);
    ctl.current?.enter(route);
  };

  return (
    <main className="experience" data-planet="mars" ref={rootRef}>
      <div className="backgrounds" aria-hidden="true">
        <video id="mars-background" className="background is-visible" muted playsInline preload="auto" />
        <video id="earth-background" className="background" muted playsInline preload="auto" />
      </div>
      <div className="preloader" id="preloader" aria-label="Loading ORBIS">
        <video id="preloader-video" muted playsInline preload="auto" />
        <div className="preloader-shade" />
      </div>
      <img className="floating-logo" id="floating-logo" src="/branding/orbis-logo.svg" alt="ORBIS" />
      <div className="preloader-count" id="preloader-count" aria-live="polite" aria-label="Intro sequence">
        <span id="preloader-value">0</span>
        <span className="percent">%</span>
      </div>
      <button className="skip-intro" id="skip-intro" type="button">Skip intro</button>
      <canvas id="scene-canvas" className="scene-canvas" aria-hidden="true" />
      <div className="shade" aria-hidden="true" />

      <header className="header chrome">
        <StatusPill />
        <div className="header-actions">
          <nav className="nav" aria-label="Primary navigation">
            <button className={panel === "about" ? "active" : ""} onClick={() => setPanel(panel === "about" ? null : "about")}>About</button>
            <button onClick={() => enter("/simulator")}>Simulation</button>
            <button onClick={() => enter("/ground-station")}>Workspace</button>
          </nav>
          <button className="menu" type="button" aria-expanded={panel === "menu"} onClick={() => setPanel(panel === "menu" ? null : "menu")}>
            Menu
          </button>
        </div>
      </header>

      <aside className="planet-list chrome" aria-label="Features" />

      <canvas id="portal-canvas" className="portal-canvas" aria-hidden="true" />
      <section className="portal-wrap chrome" aria-label="Next destination">
        <div className="portal-heading">
          <span>Next:</span>
          <span>
            <span id="next-number">[02]</span> <strong id="next-name">Workspace</strong>
          </span>
        </div>
        <button className="portal" id="portal" type="button" aria-label="Travel to Workspace">
          <video id="portal-video" muted playsInline preload="auto" />
        </button>
      </section>

      <section className="planet-content chrome" aria-live="polite">
        <h1 id="planet-title">SIMULATION</h1>
        <div className="side">
          <dl id="facts" />
          <button className="enter-cta" id="enter-cta" type="button">Enter Simulation</button>
        </div>
      </section>

      <div className="transition-layer" aria-hidden="true">
        <video id="transition-video" muted playsInline preload="auto" />
      </div>
      <div className="loading" aria-hidden="true">Preparing orbit…</div>
      {panel && <InfoPanel kind={panel} onClose={() => setPanel(null)} onEnter={enter} />}
      <div className="custom-cursor" aria-hidden="true">
        <span className="cursor-orbit" />
        <span className="cursor-dot" />
        <span className="cursor-label">Enter</span>
      </div>
    </main>
  );
}

function StatusPill() {
  const { connection, session, presence } = useMission();
  const synced = connection === "open" && !!session;
  const dot = (on: boolean) => <i className={`dot ${on ? "on" : "off"}`} />;
  return (
    <div className="status-pill" aria-label="Mission status">
      <span><b>SW-5</b></span>
      <span>{dot(connection === "open")}Server: {connection}</span>
      <span className="extra">Session <b>{session?.session_id ?? "—"}</b></span>
      <span>{dot(connection === "open" && !!presence.simulator)}Simulator</span>
      <span>{dot(connection === "open" && !!presence.ground_station)}Workspace</span>
      <span className="extra">{synced ? "Synchronized" : connection === "reconnecting" ? "Reconnecting — stale" : "Not synchronized"}</span>
    </div>
  );
}

function InfoPanel({ kind, onClose, onEnter }: { kind: Exclude<Panel, null>; onClose: () => void; onEnter: (r: string) => void }) {
  const { connection, session, presence, latencyMs } = useMission();
  const [ready, setReady] = useState<Record<string, { status: string }> | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (kind !== "menu") return;
    fetch("/api/ready")
      .then((r) => r.json())
      .then((b) => setReady(b.components))
      .catch((e) => setErr(String(e)));
  }, [kind]);
  return (
    <div className="home-panel" role="dialog" aria-label={kind}>
      <button className="close" onClick={onClose} aria-label="Close">×</button>
      {kind === "about" ? (
        <>
          <h2>ORBIS — Predict. Decide. Validate.</h2>
          <p>Satellite collision-risk prediction for STAR FORGE (SW-5), by team MWFTK.</p>
          <p>One server holds the authoritative mission. The Simulation shows its orbital environment; the Workspace
            predicts risk, recommends a decision and validates simulated manoeuvres that only an operator can authorise.
            No real spacecraft are commanded.</p>
        </>
      ) : (
        <>
          <h2>Mission</h2>
          <ul>
            <li><span>Session</span>{session?.session_id ?? "—"}</li>
            <li><span>Server</span>{connection}</li>
            <li><span>Simulator</span>{presence.simulator ? "online" : "offline"}</li>
            <li><span>Workspace</span>{presence.ground_station ? "online" : "offline"}</li>
            <li><span>Latency</span>{latencyMs == null ? "N/A" : `${latencyMs.toFixed(1)} ms`}</li>
          </ul>
          <h2 style={{ marginTop: 14 }}>System readiness</h2>
          <ul>
            {err && <li>Server unreachable: {err}</li>}
            {!ready && !err && <li>Checking…</li>}
            {ready && Object.entries(ready).map(([k, v]) => <li key={k}><span>{k}</span>{v.status}</li>)}
          </ul>
          <div className="links">
            <button onClick={() => onEnter("/simulator")}>Simulation</button>
            <button onClick={() => onEnter("/ground-station")}>Workspace</button>
          </div>
        </>
      )}
    </div>
  );
}
