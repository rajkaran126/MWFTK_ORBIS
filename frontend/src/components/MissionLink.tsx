// Mission Link (Phase 10 step 2): connection status per the roadmap table, pairing gate for an unpaired laptop,
// and the Ground Station's "Pair simulator" panel (six-digit code + one-click pairing link).
import { useEffect, useState } from "react";
import { deviceKey, useMission } from "../providers/MissionProvider";
import type { ClientRole } from "../types/mission";
import "./missionLink.css";

const LABEL: Record<string, string> = {
  synchronised: "Synchronised",
  synchronising: "Synchronising…",
  awaiting_ground_station: "Awaiting Ground Station",
  awaiting_simulator: "Awaiting Simulator",
  no_devices: "No devices connected",
  "FULLY SYNCHRONIZED": "Fully synchronized",
  "SYNCHRONIZATION IN PROGRESS": "Synchronizing…",
  "DEGRADED CONNECTION": "Degraded connection",
  "AWAITING GROUND STATION": "Awaiting Ground Station",
  "AWAITING SPACE SIMULATOR": "Awaiting Space Simulator",
  "NO DEVICES CONNECTED": "No devices connected",
};

/** One-line link status. Server unreachable = unknown / unknown (row 5 of the roadmap table). */
export function linkLabel(m: ReturnType<typeof useMission>): { text: string; tone: "ok" | "warn" | "bad" } {
  if (m.connection !== "open" || !m.link) return { text: "Server unreachable", tone: "bad" };
  const st = m.link.mission_state ?? m.link.state;
  const tone = m.link.all_systems_go || m.link.state === "synchronised"
    ? "ok"
    : m.link.mission_state === "DEGRADED CONNECTION"
      ? "bad"
      : "warn";
  return { text: LABEL[st] ?? st, tone };
}

export function LinkBadge() {
  const m = useMission();
  const { text, tone } = linkLabel(m);
  const r = m.link?.roles;
  const dot = (on?: boolean) => (m.connection !== "open" ? "?" : on ? "●" : "○");
  const rtt = m.latencyMs != null ? ` · ${(m.latencyMs * 2).toFixed(0)} ms RTT` : "";
  return (
    <span className={`link-pill ${tone}`} title={`Simulator ${dot(r?.simulator.online)} · Ground Station ${dot(r?.ground_station.online)} · revision ${m.link?.revision ?? "—"} · heartbeat ${m.link?.heartbeat_s ?? 2} s, degraded ${m.link?.degraded_s ?? 4} s, timeout ${m.link?.timeout_s ?? 6} s`}>
      LINK · {text} · SIM {dot(r?.simulator.online)} GS {dot(r?.ground_station.online)}{rtt}
    </span>
  );
}

async function post(path: string, body: unknown) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail ?? `HTTP ${r.status}`);
  return j;
}

/** Full-screen gate shown when the server refused this laptop (not paired, or the role is held by another device). */
export function PairingGate({ role }: { role: ClientRole }) {
  const m = useMission();
  const [value, setValue] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const isSim = role === "simulator";
  const submit = async (v: string) => {
    setBusy(true); setErr(null);
    try {
      const j = isSim ? await post("/api/link/pair", { code: v }) : await post("/api/link/claim", { operator_token: v });
      localStorage.setItem(deviceKey(role), j.device_token);
      location.replace(location.pathname); // reconnect with the new device token (drops ?pair=)
    } catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  // QR / link pairing: /simulator?pair=123456
  useEffect(() => {
    const code = new URLSearchParams(location.search).get("pair");
    if (isSim && code && /^\d{6}$/.test(code) && m.linkRefused) void submit(code);
  }, [m.linkRefused]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!m.linkRefused) return null;
  const held = m.linkRefused.code === 4409;
  const moved = m.linkRefused.code === 4000; // taken over by another tab of the same role
  return (
    <div className="link-gate" role="dialog" aria-label="Mission Link pairing">
      <div className="link-card">
        <h2>Mission Link · {isSim ? "Simulator (Laptop 01)" : "Ground Station (Laptop 02)"}</h2>
        {moved ? <p>{m.linkRefused.reason}, so this tab stopped. Keep one tab per role; to use this tab instead, take the role back (the other tab then stops).</p>
          : held ? <p>{m.linkRefused.reason}. Close it on the other device, or unpair it from the Ground Station, then retry.</p> : isSim ? (
          <p>Enter the six-digit code shown on the Ground Station (Mission Link → Pair simulator).</p>
        ) : (
          <p>Enter the operator token to claim the Ground Station role. It is set as <code>ORBIS_OPERATOR_TOKEN</code> on the server,
            or printed in the server console for this run.</p>
        )}
        {!held && !moved && (
          <form onSubmit={(e) => { e.preventDefault(); void submit(value); }}>
            <input autoFocus inputMode={isSim ? "numeric" : "text"} maxLength={isSim ? 6 : 128} placeholder={isSim ? "123456" : "operator token"}
              type={isSim ? "text" : "password"} value={value} onChange={(e) => setValue(isSim ? e.target.value.replace(/\D/g, "") : e.target.value)} />
            <button className="btn primary" disabled={busy || (isSim ? value.length !== 6 : !value)}>{isSim ? "Pair" : "Claim"}</button>
          </form>
        )}
        {held && <button className="btn" onClick={() => location.reload()}>Retry</button>}
        {moved && <button className="btn primary" onClick={() => location.reload()}>Use this tab</button>}
        {err && <p className="error small">{err}</p>}
        <p className="muted small">Roles are exclusive: one Simulator and one Ground Station. Heartbeat every 2 s; a laptop silent for 6 s is
          treated as disconnected and recovers from a fresh snapshot when it returns.</p>
      </div>
    </div>
  );
}

/** Ground Station: issue a pairing code for the Simulator, unpair devices, inspect live network & preflight. */
export function PairSimulatorPanel() {
  const m = useMission();
  const [code, setCode] = useState<{ code: string; until: number } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [history, setHistory] = useState<{ event_id: string; event_type: string; event_timestamp: string; role: string | null }[]>([]);
  const [readiness, setReadiness] = useState<{ ready: boolean; items: { id: string; label: string; status: string; required: boolean; detail: string }[] } | null>(null);
  const [, tick] = useState(0);
  useEffect(() => { const id = setInterval(() => tick((n) => n + 1), 1000); return () => clearInterval(id); }, []);
  useEffect(() => {
    let alive = true;
    const load = () => {
      fetch("/api/link/history?limit=10").then((r) => r.ok ? r.json() : null).then((j) => alive && j?.events && setHistory(j.events)).catch(() => {});
      fetch("/api/link/readiness").then((r) => r.ok ? r.json() : null).then((j) => alive && j?.items && setReadiness(j)).catch(() => {});
    };
    load();
    const id = setInterval(load, 5000);
    return () => { alive = false; clearInterval(id); };
  }, [m.link?.connected_count, m.link?.state]);
  const token = localStorage.getItem(deviceKey("ground_station")) ?? "";
  const issue = async () => {
    setErr(null);
    try { const j = await post("/api/link/code", { device_token: token }); setCode({ code: j.code, until: Date.now() + j.expires_in_s * 1000 }); }
    catch (e) { setErr((e as Error).message); }
  };
  const unpair = async (role: "simulator" | "ground_station") => {
    setErr(null);
    try { await post("/api/link/unpair", { device_token: token, role }); if (role === "ground_station") { localStorage.removeItem(deviceKey("ground_station")); location.reload(); } }
    catch (e) { setErr((e as Error).message); }
  };
  const copy = async (label: string, text: string) => {
    try { await navigator.clipboard.writeText(text); setCopied(label); setTimeout(() => setCopied(null), 1500); } catch { /* clipboard unavailable */ }
  };
  const left = code ? Math.max(0, Math.round((code.until - Date.now()) / 1000)) : 0;
  const url = code ? `${location.protocol}//${location.host}/simulator?pair=${code.code}` : "";
  const r = m.link?.roles;
  const count = m.link?.connected_count ?? ((r?.simulator.online ? 1 : 0) + (r?.ground_station.online ? 1 : 0));
  const fmtRole = (role?: typeof r extends undefined ? never : NonNullable<typeof r>["simulator"]) => {
    if (!role) return "—";
    const parts: string[] = [role.connection_state ?? (role.online ? "ONLINE" : "OFFLINE")];
    if (role.sync_state) parts.push(role.sync_state);
    if (role.network_quality) parts.push(role.network_quality);
    if (role.rtt_ms != null) parts.push(`${role.rtt_ms.toFixed(1)} ms RTT`);
    if (role.revision_lag != null) parts.push(`lag ${role.revision_lag}`);
    if (role.clock_offset_ms != null) parts.push(`offset ~${role.clock_offset_ms.toFixed(1)} ms`);
    return parts.join(" · ");
  };
  return (
    <section className="gs-panel">
      <h2>Mission Link · {count}/2 DEVICES CONNECTED</h2>
      <p>
        <LinkBadge />{" "}
        {m.link?.all_systems_go && <span className="link-pill ok">ALL SYSTEMS GO.</span>}
      </p>
      <dl className="kv">
        <dt>Mission ID</dt><dd className="mono">{m.session?.session_id ?? "orbis-default"} · gen {m.session?.generation ?? "—"}</dd>
        <dt>Simulator</dt><dd>{fmtRole(r?.simulator)} · ack rev {r?.simulator.acked_revision ?? "—"}</dd>
        <dt>Ground Station</dt><dd>{fmtRole(r?.ground_station)} · ack rev {r?.ground_station.acked_revision ?? "—"}</dd>
        <dt>Session revision</dt><dd className="mono">{m.link?.revision ?? "—"}</dd>
        <dt>Heartbeats</dt><dd>interval {m.link?.heartbeat_s ?? 2} s · degraded {m.link?.degraded_s ?? 4} s · timeout {m.link?.timeout_s ?? 6} s</dd>
      </dl>
      <div className="panel-tools">
        <button className="btn primary" onClick={() => void issue()} disabled={m.link?.required === false}>Pair simulator</button>
        <button className="btn" onClick={() => void unpair("simulator")} disabled={!r?.simulator.paired}>Unpair simulator</button>
      </div>
      {m.link?.required === false && <p className="muted small">Pairing is disabled on this server (ORBIS_LINK_REQUIRED=false).</p>}
      {code && left > 0 && (
        <div className="pair-code">
          <div className="mono" style={{ fontSize: 40, letterSpacing: 8 }}>{code.code}</div>
          <div className="small">Valid for {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")} · single use (SHA-256 verifier stored server-side)</div>
          <div className="panel-tools" style={{ marginTop: 8 }}>
            <button className="btn" type="button" onClick={() => void copy("code", code.code)}>{copied === "code" ? "Copied code" : "Copy code"}</button>
            <button className="btn" type="button" onClick={() => void copy("link", url)}>{copied === "link" ? "Copied link" : "Copy invite link"}</button>
          </div>
          <div className="small" style={{ marginTop: 6 }}>or open on the Simulator laptop: <a className="mono" href={url}>{url}</a></div>
        </div>
      )}
      {readiness && (
        <div style={{ marginTop: 12 }}>
          <div className="small"><strong>Preflight readiness:</strong> {readiness.ready ? "PRESENTATION READY" : "NOT READY"}</div>
          <ul className="small" style={{ margin: "6px 0 0", paddingLeft: 18 }}>
            {readiness.items.map((i) => (
              <li key={i.id}><strong>{i.status}</strong> — {i.label}{i.required ? "" : " (optional)"}: {i.detail}</li>
            ))}
          </ul>
        </div>
      )}
      {history.length > 0 && (
        <div style={{ marginTop: 12 }}>
          <div className="small"><strong>Recent connection events</strong></div>
          <ul className="small mono" style={{ margin: "6px 0 0", paddingLeft: 18 }}>
            {history.slice(0, 6).map((e) => (
              <li key={e.event_id}>{e.event_timestamp.slice(11, 19)}Z · {e.event_type}{e.role ? ` (${e.role})` : ""}</li>
            ))}
          </ul>
        </div>
      )}
      {err && <p className="error small">{err}</p>}
    </section>
  );
}
