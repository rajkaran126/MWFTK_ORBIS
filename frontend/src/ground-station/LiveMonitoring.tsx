import { WATCH_COLORS } from "../rendering/LiveLayer";
import { useEffect, useMemo, useState } from "react";
import { useMission, useMissionCommand } from "../providers/MissionProvider";
import type { LiveEntry } from "../types/mission";

const FRESH_TONE: Record<string, string> = { fresh: "pass", aging: "warn", stale: "fail", future_epoch: "fail" };
const ago = (s: number | null | undefined) => s == null ? "—" : s < 120 ? `${Math.round(s)} s` : s < 7200 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`;

function useNow(ms = 500) {
  const [, set] = useState(0);
  useEffect(() => { const id = setInterval(() => set((n) => n + 1), ms); return () => clearInterval(id); }, [ms]);
}

/** Live monitoring of PUBLIC spacecraft data. Everything shown comes from the server's single live monitor. */
export function LiveMonitoring() {
  useNow();
  const m = useMission();
  const send = useMissionCommand();
  const s = m.session;
  const live = s?.live;
  const mode = s?.operating_mode ?? "simulation";
  const [q, setQ] = useState("");
  const [cls, setCls] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const entries = live?.entries ?? [];
  const rows = useMemo(() => {
    const t = q.trim().toLowerCase();
    return entries.filter((e) => (!cls || e.class === cls) && (!t || e.name.toLowerCase().includes(t) || String(e.norad_id) === t || (e.cospar_id ?? "").toLowerCase() === t)).slice(0, 200);
  }, [entries, q, cls]);
  if (!s) return <section className="gs-panel"><h1>Live Monitoring</h1><p className="muted">Waiting for the mission server…</p></section>;

  const act = async (type: Parameters<typeof send>[0], payload: Record<string, unknown> = {}) => {
    setMsg(null);
    const r = await send(type, payload);
    if (!r.ok) setMsg(r.reason ?? "rejected");
  };
  const st = m.live?.payload;
  const utc = st ? new Date(st.unix * 1000 + (performance.now() - (m.live?.receivedAt ?? performance.now()))) : null;
  const sel = live?.selected_entry ?? null;
  const est = st?.selected && st.selected.norad_id === sel?.norad_id ? st.selected : null;
  const colors = live?.class_colors ?? {};

  return (
    <div className="pred live">
      <section className="gs-panel">
        <header className="panel-head">
          <h1>Live Monitoring</h1>
          <span className="tag">PUBLIC DATA · PUBLISHED ELEMENTS + SGP4 ESTIMATES · NOT CDMs</span>
        </header>
        <div className="panel-tools">
          {mode !== "live_monitoring" && <button className="btn primary" disabled={!live?.objects} onClick={() => act("SET_OPERATING_MODE", { mode: "live_monitoring" })}>Start live monitoring</button>}
          <span className="mono live-clock">{mode === "live_monitoring" ? (utc ? `${utc.toISOString().slice(0, 19).replace("T", " ")} UTC` : "waiting for first state…") : "live catalogue not active"}</span>
          <button className="btn" disabled={live?.loading} onClick={() => act("LIVE_REFRESH")}>{live?.loading ? "Refreshing…" : "Refresh catalogue"}</button>
        </div>
        {msg && <p className="warn-text">{msg}</p>}
        <p className="muted small">Live mode shows published orbital elements and positions VYOMA estimates from them with SGP4 on the UTC clock — the same samples on both laptops.
          Hypothetical what-if manoeuvres are kept separate from live state. No collision probability or CDM is derived from this catalogue.</p>
      </section>

      <div className="cdm-grid">
        <section className="gs-panel">
          <h2>Catalogue &amp; data freshness</h2>
          {!live?.available ? <p className="muted">Live monitor unavailable.</p> : (
            <>
              <div className="kpis">
                <div className="kpi"><span>Catalogue version</span><b className="mono">{live.catalogue_version ?? "not loaded"}</b></div>
                <div className="kpi"><span>Objects</span><b className="mono">{live.objects ?? 0}</b></div>
                <div className="kpi"><span>Element freshness</span><b className="small">{Object.entries(live.freshness ?? {}).map(([k, v]) => `${v} ${k}`).join(" · ") || "—"}</b></div>
              </div>
              <p className="muted small">{live.freshness_rule}. CelesTrak re-fetch at most every 2 h (cache 6 h; SATCAT 24 h){live.provider?.throttled_until ? " · provider is throttling — serving cached data" : ""}.</p>
              <div className="constraints">{Object.entries(live.classes ?? {}).map(([k, v]) => <span key={k} className="chip" style={{ borderLeft: `4px solid ${colors[k] ?? "#999"}` }}>{k} {v}</span>)}
                {live.debris_watch?.objects ? <span className="chip" style={{ borderLeft: `4px solid ${WATCH_COLORS.ELEVATED}` }} title={live.debris_watch.note}>debris watch {live.debris_watch.objects}</span> : null}</div>
              <table className="log-table"><thead><tr><th>Group</th><th>Records</th><th>Source</th><th>Age</th><th>Status</th></tr></thead>
                <tbody>{(live.feeds ?? []).map((f) => <tr key={f.group}><td className="mono">{f.group}</td><td className="mono">{f.records}</td><td>{f.source}</td><td className="mono">{ago(f.age_s)}</td>
                  <td className="small">{f.error ? <span className="warn-text">{f.error}</span> : "ok"}{f.satcat_error ? <span className="muted"> · SATCAT: {f.satcat_error}</span> : ""}</td></tr>)}</tbody></table>
            </>)}
        </section>

        <section className="gs-panel">
          <h2>Selected spacecraft</h2>
          {!sel ? <p className="muted">Select an object from the catalogue below.</p> : (
            <>
              <h3>{sel.name} <span className="mono muted">NORAD {sel.norad_id}</span></h3>
              <div className="panel-tools">
                <button className="btn primary" disabled={mode !== "live_monitoring"} onClick={async () => { await act("LIVE_SELECT", { norad_id: sel.norad_id }); await act("REQUEST_CAMERA", { mode: "live_follow" }); }}>Track on simulator</button>
                <button className="btn" onClick={() => act("LIVE_SELECT", { norad_id: null })}>Clear</button>
              </div>
              <dl className="kv">
                <dt>Class</dt><dd><span className="chip" style={{ borderLeft: `4px solid ${colors[sel.class] ?? "#999"}` }}>{sel.class}</span></dd>
                {sel.debris_watch && <><dt>Debris watch</dt><dd className="small"><span className="chip" style={{ borderLeft: `4px solid ${WATCH_COLORS[sel.debris_watch.tier]}` }}>{sel.debris_watch.tier}</span>{" "}
                  {sel.debris_watch.role === "debris" ? "debris fragment" : "threatened object"} in a conjunction with <b>{sel.debris_watch.partner}</b> at {sel.debris_watch.tca.slice(0, 16).replace("T", " ")} UTC
                  {sel.debris_watch.pc != null ? `, Pc ${sel.debris_watch.pc.toExponential(1)} (Space-Track)` : ""}{sel.debris_watch.sources.length ? ` · breakup source ${sel.debris_watch.sources.join(", ")}` : ""}</dd></>}
                <dt>COSPAR</dt><dd className="mono">{sel.cospar_id ?? "—"}</dd>
                <dt>SATCAT</dt><dd className="small">{sel.satcat ? `${sel.satcat.OBJECT_TYPE ?? "?"} · owner ${sel.satcat.OWNER ?? "?"} · launched ${sel.satcat.LAUNCH_DATE ?? "?"} · status ${sel.satcat.OPS_STATUS_CODE || "unknown"}` : "no SATCAT record"}</dd>
                <dt>Published elements</dt><dd className="small mono">{sel.element_set.format} epoch {sel.element_set.epoch_utc.slice(0, 19)}Z · i {sel.element_set.inclination_deg}° · e {sel.element_set.eccentricity.toFixed(5)} · n {sel.element_set.mean_motion_rev_day} rev/d</dd>
                <dt>Element age</dt><dd><span className={`chip chip-${FRESH_TONE[sel.freshness]}`}>{sel.freshness}</span> <span className="mono">{(est?.epoch_age_days ?? sel.epoch_age_days).toFixed(2)} d</span></dd>
              </dl>
              <h3>Estimated state <span className="tag">PROPAGATED ESTIMATE · SGP4</span></h3>
              {est ? (
                <dl className="kv">
                  <dt>At (UTC)</dt><dd className="mono">{est.utc.slice(0, 19)}Z</dd>
                  <dt>Latitude / longitude</dt><dd className="mono">{est.latitude_deg.toFixed(3)}°, {est.longitude_deg.toFixed(3)}°</dd>
                  <dt>Altitude (WGS-84)</dt><dd className="mono">{est.altitude_km.toFixed(1)} km</dd>
                  <dt>Speed (inertial)</dt><dd className="mono">{est.speed_km_s.toFixed(3)} km/s</dd>
                  <dt>Element set</dt><dd className="mono">{est.element_set_version}</dd>
                </dl>) : <p className="muted small">{mode === "live_monitoring" ? "Waiting for the next 1 Hz state…" : "Switch to live monitoring for estimates."}</p>}
              {est && <p className="muted small">{est.accuracy_note}</p>}
              {sel.norad_id === 25544 && <IssPanel />}
            </>)}
        </section>
      </div>

      {sel && mode === "live_monitoring" && <LiveAnalytics />}
      {mode === "live_monitoring" && <ConjunctionInspection />}

      <section className="gs-panel">
        <h2>Spacecraft catalogue</h2>
        <div className="panel-tools">
          <input placeholder="Search name, NORAD or COSPAR…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search catalogue" />
          <select value={cls} onChange={(e) => setCls(e.target.value)} aria-label="Class filter">
            <option value="">All classes</option>{Object.keys(live?.classes ?? {}).map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          <span className="muted small">{rows.length}{rows.length === 200 ? "+" : ""} shown of {entries.length}{mode !== "live_monitoring" ? " · switch to live monitoring to load the catalogue" : ""}</span>
        </div>
        <table className="log-table live-table"><thead><tr><th>Name</th><th>NORAD</th><th>Class</th><th>Element epoch age</th><th>Groups</th></tr></thead>
          <tbody>{rows.map((e: LiveEntry) => (
            <tr key={e.norad_id} className={e.norad_id === live?.selected ? "sel" : ""} onClick={() => act("LIVE_SELECT", { norad_id: e.norad_id })} style={{ cursor: "pointer" }}>
              <td>{e.name}</td><td className="mono">{e.norad_id}</td>
              <td><span className="chip" style={{ borderLeft: `4px solid ${colors[e.class] ?? "#999"}` }}>{e.class}</span></td>
              <td><span className={`chip chip-${FRESH_TONE[e.freshness]}`}>{e.epoch_age_days.toFixed(2)} d</span></td>
              <td className="small muted">{e.groups.join(", ")}</td></tr>))}</tbody></table>
      </section>

      <section className="gs-panel">
        <h2>Data provenance &amp; attribution</h2>
        <ul className="small">{(live?.attribution ?? []).map((a) => <li key={a.source}><b>{a.source}</b> — {a.use}. <span className="muted">{a.terms}</span></li>)}</ul>
      </section>
    </div>
  );
}

function IssPanel() {
  const m = useMission();
  const t = m.live?.payload.iss_telemetry;
  return (
    <div className="iss-tel">
      <h3>ISS public telemetry <span className="tag">PUBLIC TELEMETRY · NASA ISSLIVE</span></h3>
      {!t ? <p className="muted small">No state received yet.</p>
        : t.status === "disabled" ? <p className="muted small">Not enabled. NASA's ISSLive feed publishes no terms of use, so VYOMA connects only when the operator sets VYOMA_ISS_TELEMETRY_ENABLED=1. The ISS model then uses a nominal pose.</p>
        : (
          <>
            <p className="small">Status: <b>{t.status}</b>{t.signal_age_s != null ? ` · station clock ${t.signal_age_s.toFixed(0)} s ago` : ""} · {t.detail}</p>
            <table className="log-table"><tbody>{Object.entries(t.joints ?? {}).map(([k, j]) => <tr key={k}><td className="small">{j.label}</td><td className="mono">{j.value_deg.toFixed(2)}°</td></tr>)}</tbody></table>
          </>)}
    </div>
  );
}

/** Proximity, preliminary screening and ground-station passes for the selection (server SGP4 estimates only). */
function LiveAnalytics() {
  const m = useMission();
  const send = useMissionCommand();
  const live = m.session?.live;
  const near = m.live?.payload.nearest ?? [];
  const scr = live?.screening;
  const ps = live?.passes;
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const t = (iso: string) => iso.slice(0, 19).replace("T", " ") + " UTC";
  return (
    <div className="cdm-grid">
      <section className="gs-panel">
        <h2>Nearest objects now</h2>
        <p className="muted small">KD-tree over the shared SGP4 estimates, refreshed every second. Instantaneous separation — not a conjunction assessment.</p>
        <table className="log-table"><thead><tr><th>Object</th><th>Class</th><th>Distance</th><th>Relative speed</th></tr></thead>
          <tbody>{near.map((o) => <tr key={o.norad_id}><td>{o.name} <span className="mono muted">{o.norad_id}</span></td><td>{o.class}</td>
            <td className="mono">{o.distance_km.toFixed(1)} km</td><td className="mono">{o.relative_speed_km_s.toFixed(2)} km/s</td></tr>)}</tbody></table>
        <h2 style={{ marginTop: 14 }}>Upcoming close approaches (preliminary)</h2>
        <div className="panel-tools">
          <button className="btn primary" disabled={busy} onClick={async () => { setBusy(true); setMsg(null); const r = await send("LIVE_SCREEN", { hours: 24 }); setBusy(false); if (!r.ok) setMsg(r.reason ?? "rejected"); }}>
            {busy ? "Screening 24 h…" : "Screen next 24 h against the catalogue"}</button>
        </div>
        {msg && <p className="warn-text">{msg}</p>}
        {scr && (<>
          {scr.events.length ? (
            <table className="log-table"><thead><tr><th>Object</th><th>Closest approach</th><th>Distance</th><th>Element ages</th></tr></thead>
              <tbody>{scr.events.map((e, i) => <tr key={i}><td>{e.name} <span className="mono muted">{e.norad_id}</span></td><td className="mono">{t(e.tca_utc)}</td>
                <td className="mono">{e.miss_km.toFixed(2)} km</td><td className="mono small">{e.element_ages_days.map((a) => a.toFixed(1)).join(" / ")} d</td></tr>)}</tbody></table>
          ) : <p className="small">No catalogued object within {scr.report_threshold_km} km in the next {scr.window_hours} h.</p>}
          {scr.co_located.length > 0 && <p className="small muted">Excluded as co-located (docked or formation, always within 5 km): {scr.co_located.map((c) => c.name).join(", ")}.</p>}
          <p className="small muted">{scr.population} objects · {scr.method} · {scr.step_s} s grid · {scr.seconds.toFixed(1)} s. {scr.disclaimer}</p>
        </>)}
      </section>
      <section className="gs-panel">
        <h2>Passes over {ps?.observer_name ?? "the ground station"}</h2>
        {ps ? (<>
          <p className="muted small">Observer {ps.observer.lat_deg.toFixed(3)}°, {ps.observer.lon_deg.toFixed(3)}° · minimum elevation {ps.min_elevation_deg}° · next {ps.window_hours} h · {ps.method}</p>
          {ps.passes.length ? (
            <table className="log-table"><thead><tr><th>Rise</th><th>Peak</th><th>Max elevation</th><th>Duration</th><th>Sunlit at peak</th></tr></thead>
              <tbody>{ps.passes.map((p, i) => <tr key={i}><td className="mono">{t(p.rise_utc)}</td><td className="mono">{p.peak_utc.slice(11, 19)}</td>
                <td className="mono">{p.max_elevation_deg.toFixed(1)}°</td><td className="mono">{Math.round(p.duration_s / 60)} min {Math.round(p.duration_s % 60)} s</td>
                <td>{p.satellite_sunlit_at_peak == null ? "—" : p.satellite_sunlit_at_peak ? "yes" : "eclipsed"}</td></tr>)}</tbody></table>
          ) : <p className="small">No pass above {ps.min_elevation_deg}° in the next {ps.window_hours} h.</p>}
        </>) : <p className="muted small">Select a spacecraft to compute passes.</p>}
      </section>
    </div>
  );
}

/** Multi-satellite conjunction inspection (shared with the simulator's Cam 3) and a clearly separated hypothetical what-if. */
function ConjunctionInspection() {
  const m = useMission();
  const send = useMissionCommand();
  const live = m.session?.live;
  const ins = live?.inspect, wi = live?.whatif;
  const [ids, setIds] = useState("");
  const [lead, setLead] = useState(10);
  const [target, setTarget] = useState(5);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const near = m.live?.payload.nearest ?? [];
  const run = async (type: "LIVE_INSPECT" | "LIVE_WHATIF", payload: Record<string, unknown>) => {
    setBusy(type); setMsg(null);
    const r = await send(type, payload);
    setBusy(null); if (!r.ok) setMsg(r.reason ?? "rejected");
  };
  const t = (iso: string) => iso.slice(0, 19).replace("T", " ") + " UTC";
  const parsed = ids.split(/[\s,]+/).map(Number).filter((x) => Number.isInteger(x) && x > 0);
  return (
    <div className="cdm-grid">
      <section className="gs-panel">
        <h2>Conjunction inspection (2–4 objects)</h2>
        <p className="muted small">Enter NORAD IDs, or Shift-click dots on the simulator. Pairwise SGP4 closest approach over the next 24 h,
          shown on the simulator's “Conjunction inspection” camera. No covariance: miss distance only — no collision probability.</p>
        <div className="panel-tools">
          <input placeholder="e.g. 20580, 19573, 14699" value={ids} onChange={(e) => setIds(e.target.value)} />
          <button className="btn primary" disabled={!!busy || parsed.length < 2} onClick={() => run("LIVE_INSPECT", { norad_ids: parsed.slice(0, 4) })}>Inspect</button>
          {live?.selected != null && near.length > 0 && (
            <button className="btn" disabled={!!busy} onClick={() => run("LIVE_INSPECT", { norad_ids: [live.selected, ...near.slice(0, 2).map((o) => o.norad_id)] })}>Selected + 2 nearest</button>)}
          {ins && <button className="btn" disabled={!!busy} onClick={() => run("LIVE_INSPECT", { norad_ids: [] })}>Clear</button>}
        </div>
        {busy === "LIVE_INSPECT" && <p className="muted small">Computing…</p>}
        {ins && (<>
          <table className="log-table"><thead><tr><th>Pair</th><th>Miss distance</th><th>TCA</th><th>Rel. speed</th><th>Now</th></tr></thead>
            <tbody>{ins.pairs.map((p) => <tr key={`${p.a}-${p.b}`}><td>{p.name_a} / {p.name_b}</td>
              <td className="mono" style={{ color: p.miss_km < 10 ? "#ff6b61" : undefined }}>{p.miss_km.toFixed(2)} km</td>
              <td className="mono">{t(p.tca_utc)}</td><td className="mono">{p.rel_speed_km_s.toFixed(2)} km/s</td><td className="mono">{p.current_distance_km.toFixed(0)} km</td></tr>)}</tbody></table>
          <p className="muted small">{ins.method} · {ins.seconds.toFixed(2)} s · {ins.disclaimer}</p>
        </>)}
      </section>
      <section className="gs-panel">
        <h2>Hypothetical what-if <span className="pill">DIGITAL TWIN · NOT LIVE</span></h2>
        <p className="muted small">For the closest inspected pair: both objects' current SGP4 states seed a DOP853 + J2 twin; SLSQP finds the smallest
          delta-v (first object, burn after the lead time) that reaches the separation target. If the twin already exceeds the target, no burn is proposed.
          The twin is checked against SGP4 and flagged when it is not representative. No spacecraft is commanded.</p>
        <div className="panel-tools">
          <label>Lead <input type="number" min={1} max={360} value={lead} onChange={(e) => setLead(Number(e.target.value))} style={{ width: 64 }} /> min</label>
          <label>Target <input type="number" min={0.5} max={100} step={0.5} value={target} onChange={(e) => setTarget(Number(e.target.value))} style={{ width: 64 }} /> km</label>
          <button className="btn primary" disabled={!!busy || !ins?.pairs.length} onClick={() => run("LIVE_WHATIF", { lead_s: lead * 60, target_km: target })}>Run what-if</button>
        </div>
        {busy === "LIVE_WHATIF" && <p className="muted small">Integrating the twin and optimising…</p>}
        {wi && (<>
          <dl className="kv">
            <dt>Pair</dt><dd>{wi.name_primary} / {wi.name_secondary}</dd>
            <dt>SGP4 reference miss</dt><dd className="mono">{wi.sgp4_reference.miss_km.toFixed(2)} km at {t(wi.sgp4_reference.tca_utc)}</dd>
            <dt>Twin miss (no burn)</dt><dd className="mono">{wi.original.miss_km.toFixed(2)} km (twin vs SGP4 {wi.twin_vs_sgp4_km.toFixed(2)} km)</dd>
            <dt>Hypothetical burn</dt><dd className="mono">{wi.burn_utc && !wi.revised ? "no feasible burn within the limits (see checks)" : wi.burn_utc ? `${wi.dv_m_s.toFixed(3)} m/s RTN [${wi.dv_rtn_m_s.map((x) => x.toFixed(3)).join(", ")}] at ${t(wi.burn_utc)}` : "none required"}</dd>
            {wi.revised && <><dt>Twin miss after burn</dt><dd className="mono">{wi.revised.miss_km.toFixed(2)} km</dd></>}
          </dl>
          <ul className="small">{wi.constraints.map((c) => <li key={c.constraint} style={{ color: c.passed ? undefined : "#ff6b61" }}>{c.passed ? "✓" : "✗"} {c.constraint}: {c.detail}</li>)}</ul>
          <p className="muted small">{wi.disclaimer} · {wi.seconds.toFixed(1)} s</p>
        </>)}
        {msg && <p className="error small">{msg}</p>}
      </section>
    </div>
  );
}
