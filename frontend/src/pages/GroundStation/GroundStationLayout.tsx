import { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { MissionControls } from "../../components/MissionControls";
import { useMission } from "../../providers/MissionProvider";
import { useReadiness } from "../../hooks/useReadiness";
import { formatSimTime, simUtc } from "../../utils/format";
import "../../ground-station/gs.css";

export const GS_MODULES = [
  { path: "presentation", label: "Presentation Mode", icon: "▶" },
  { path: "", label: "Mission Overview", icon: "◎" },
  { path: "live", label: "Live Monitoring", icon: "◉" },
  { path: "cdm", label: "CDM Intelligence", icon: "≡" },
  { path: "prediction", label: "AI Risk Prediction", icon: "∿" },
  { path: "decision", label: "Decision Center", icon: "◇" },
  { path: "digital-twin", label: "Orbital Digital Twin", icon: "⊕" },
  { path: "analytics", label: "Risk Analytics", icon: "▤" },
  { path: "logs", label: "Event Logs", icon: "☰" },
  { path: "settings", label: "System Settings", icon: "⚙" },
] as const;

/** Top status bar — every value is read from the mission connection or /api/ready. */
function TopBar() {
  const { connection, stale, session, presence, clock, latencyMs } = useMission();
  const ready = useReadiness();
  const live = connection === "open" && !stale;
  const models = ready && ready !== "error" ? ready.components.models?.status : null;
  const item = (label: string, value: React.ReactNode, tone?: "ok" | "bad" | "warn") => (
    <div className="tb-item"><span>{label}</span><b className={tone}>{value}</b></div>
  );
  return (
    <header className="gs-topbar" aria-label="Mission status">
      <div className="tb-title">VYOMA Ground Station</div>
      {item("Session", session?.session_id ?? "—")}
      {item("Scenario", session?.scenario ? `${session.scenario.scenario_id} · synthetic` : "—")}
      {item("Server", connection === "open" ? (stale ? "stale" : "connected") : connection, live ? "ok" : "bad")}
      {item("Simulator", connection !== "open" ? "unknown" : presence.simulator ? "online" : "offline", connection === "open" && presence.simulator ? "ok" : "warn")}
      {item("Sim time", clock ? <span className="mono">{formatSimTime(clock.sim_time)}</span> : "—")}
      {item("UTC (sim)", session?.scenario && clock ? <span className="mono">{simUtc(session.scenario.epoch_utc, clock.sim_time).slice(11)}</span> : "—")}
      {item("Rate", clock ? (clock.running ? `${clock.time_scale}×` : "paused") : "—")}
      {item("Latency", latencyMs == null ? "N/A" : <span className="mono">{latencyMs.toFixed(1)} ms</span>)}
      {item("Models", models === null ? (ready === "error" ? "unknown" : "…") : models === "ok" ? "ready" : "not available", models === "ok" ? "ok" : "warn")}
      {session?.operating_mode === "live_monitoring" && item("Live UTC", <LiveUtc />, "ok")}
      {item("Mode", session?.operating_mode === "live_monitoring" ? "Live monitoring" : session?.presentation?.active ? `Presentation · ${session.presentation.state.replace(/_/g, " ").toLowerCase()}` : "Research", session?.presentation?.active ? "warn" : undefined)}
    </header>
  );
}

function LiveUtc() {
  const { live } = useMission();
  const [, tick] = useState(0);
  useEffect(() => { const id = setInterval(() => tick((n) => n + 1), 500); return () => clearInterval(id); }, []);
  if (!live) return <span className="mono">…</span>;
  const t = new Date(live.payload.unix * 1000 + (performance.now() - live.receivedAt));
  return <span className="mono">{t.toISOString().slice(11, 19)}</span>;
}

/** Agent-initiated workspace navigation (UI_NAVIGATE from the server, validated there). */
function useAgentNavigation() {
  const { navigate: req } = useMission();
  const nav = useNavigate();
  useEffect(() => {
    if (req) nav(`/ground-station/${req.page === "overview" ? "" : req.page}`.replace(/\/$/, ""));
  }, [req?.at]); // eslint-disable-line react-hooks/exhaustive-deps
}

export function GroundStationLayout() {
  useAgentNavigation();
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("vyoma.gsNav") === "collapsed");
  useEffect(() => localStorage.setItem("vyoma.gsNav", collapsed ? "collapsed" : "open"), [collapsed]);
  return (
    <div className={`gs${collapsed ? " is-collapsed" : ""}`}>
      <aside className="gs-nav">
        <div className="gs-nav-head">
          <NavLink to="/" className="gs-brand" title="Back to homepage">{collapsed ? "V" : "VYOMA"}</NavLink>
          <button className="gs-collapse" onClick={() => setCollapsed((c) => !c)} aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}>
            {collapsed ? "»" : "«"}
          </button>
        </div>
        <nav aria-label="Ground station modules">
          {GS_MODULES.map((m) => (
            <NavLink key={m.path} end to={`/ground-station/${m.path}`.replace(/\/$/, "")} title={m.label}>
              <i aria-hidden>{m.icon}</i><span>{m.label}</span>
            </NavLink>
          ))}
        </nav>
        <p className="gs-nav-foot">SW-5 · synthetic scenarios · no real spacecraft are commanded</p>
      </aside>
      <div className="gs-body">
        <TopBar />
        <main className="gs-main"><Outlet /></main>
        <footer className="gs-dock"><MissionControls /></footer>
      </div>
    </div>
  );
}

export function ModulePlaceholder({ title, phase }: { title: string; phase: string }) {
  return (
    <section className="gs-panel">
      <h1>{title}</h1>
      <p className="muted">Not yet available — implemented in {phase}.</p>
    </section>
  );
}
