import { useEffect, useMemo, useState } from "react";
import { deviceKey, useMission } from "../providers/MissionProvider";
import { formatSimTime } from "../utils/format";
import type { MissionEvent } from "../types/mission";

/** Full mission event log: loaded from /api/sessions/{id}/events, then kept live via EVENT_LOGGED. */
export function EventLogs() {
  const { session, connection } = useMission();
  const [history, setHistory] = useState<MissionEvent[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [kind, setKind] = useState("all");
  const [q, setQ] = useState("");

  useEffect(() => {
    if (!session) return;
    fetch(`/api/sessions/${session.session_id}/events?limit=2000`)
      .then((r) => r.json()).then((b) => { setHistory(b.events); setErr(null); })
      .catch((e) => setErr(String(e)));
  }, [session?.session_id, connection]); // eslint-disable-line react-hooks/exhaustive-deps

  // merge REST history with live events, de-duplicated by event_id
  const events = useMemo(() => {
    const byId = new Map<number | string, MissionEvent>();
    for (const e of [...history, ...(session?.events ?? [])]) byId.set(e.event_id ?? `${e.wall_time}-${e.kind}`, e);
    return [...byId.values()].sort((a, b) => (a.event_id ?? 0) - (b.event_id ?? 0) || a.wall_time - b.wall_time);
  }, [history, session?.events]);
  const kinds = useMemo(() => [...new Set(events.map((e) => e.kind))].sort(), [events]);
  const shown = events.filter((e) => (kind === "all" || e.kind === kind) && (!q || e.message.toLowerCase().includes(q.toLowerCase()))).reverse();

  // Session report (Phase 10 step 5): deterministic Markdown / JSON built by the server, labelled by kind of figure
  const [repErr, setRepErr] = useState<string | null>(null);
  const exportReport = async (format: "md" | "json") => {
    setRepErr(null);
    try {
      const r = await fetch(`/api/reports/session?format=${format}`, { headers: { "X-Device-Token": localStorage.getItem(deviceKey("ground_station")) ?? "" } });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `HTTP ${r.status}`);
      const name = /filename="([^"]+)"/.exec(r.headers.get("content-disposition") ?? "")?.[1] ?? `orbis-report.${format}`;
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await r.blob());
      a.download = name;
      a.click();
      URL.revokeObjectURL(a.href);
    } catch (e) { setRepErr((e as Error).message); }
  };
  const exportCsv = () => {
    const rows = [["event_id", "wall_time_utc", "sim_time_s", "kind", "scenario_id", "generation", "message"],
      ...shown.map((e) => [e.event_id ?? "", new Date(e.wall_time * 1000).toISOString(), e.sim_time.toFixed(1), e.kind, e.scenario_id ?? "", e.generation, e.message])];
    const csv = rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(",")).join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.download = `orbis-events-${session?.session_id ?? "session"}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <section className="gs-panel logs">
      <header className="panel-head">
        <h1>Event logs</h1>
        <div className="panel-tools">
          <select aria-label="Filter by event kind" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="all">All kinds ({events.length})</option>
            {kinds.map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
          <input type="search" placeholder="Search messages" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search messages" />
          <button className="btn" onClick={exportCsv} disabled={!shown.length}>Export CSV</button>
          <button className="btn primary" onClick={() => void exportReport("md")} title="Full session report: link, catalogue, screening, inspection, what-if, LLUVIA, events">Export report</button>
          <button className="btn" onClick={() => void exportReport("json")}>Report (JSON)</button>
          {repErr && <span className="error small">{repErr}</span>}
        </div>
      </header>
      {err && <p className="warn-text">Could not load history: {err}. Showing live events only.</p>}
      <p className="muted small">Recorded by the mission server. Times: local wall clock and simulation time since scenario epoch. Nothing here is fabricated; later phases add prediction, decision and manoeuvre events.</p>
      <div className="table-scroll"><table className="log-table">
        <thead><tr><th>#</th><th>Wall time</th><th>Sim time</th><th>Kind</th><th>Scenario</th><th>Gen</th><th>Message</th><th>Ref</th></tr></thead>
        <tbody>
          {shown.length === 0 ? <tr><td colSpan={8} className="muted">No events match.</td></tr> : shown.map((e, i) => (
            <tr key={e.event_id ?? i}>
              <td className="mono">{e.event_id ?? "—"}</td>
              <td className="mono">{new Date(e.wall_time * 1000).toLocaleTimeString()}</td>
              <td className="mono">{formatSimTime(e.sim_time)}</td>
              <td><span className={`kind k-${e.kind.split("_")[0].toLowerCase()}`}>{e.kind}</span></td>
              <td>{e.scenario_id ?? "—"}</td>
              <td className="mono">{e.generation}</td>
              <td>{e.message}</td>
              <td className="mono small">{String(e.command_id ?? e.conjunction_id ?? e.client_id ?? "").slice(0, 12) || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table></div>
    </section>
  );
}
