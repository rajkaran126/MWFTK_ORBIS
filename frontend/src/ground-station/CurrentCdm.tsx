import { useEffect, useState } from "react";
import { api } from "./api";

interface Upd { created: string; pc: number | null; min_rng: number | null; emergency_reportable: boolean }
interface Obj { norad_id: string; name: string; type: string }
interface StEvent { object_a: Obj; object_b: Obj; tca: string; n_updates: number; latest_pc: number | null; latest_min_rng: number | null;
  max_pc: number | null; involves_debris: boolean; history: Upd[] }
interface DebrisRow { tca: string; upcoming: boolean; tier: "HIGH" | "ELEVATED" | "MONITOR"; debris: Obj[]; threatened: Obj;
  threatened_is_active_payload: boolean; sources: string[]; latest_pc: number | null; pc_trend: number | null; latest_min_rng: number | null }
interface Debris { rule: { high_pc: number; elevated_pc: number; rise_factor: number; note: string };
  summary: { debris_conjunctions: number; upcoming: number; upcoming_by_tier: Record<string, number>; upcoming_threatening_active_payloads: number; distinct_debris_objects: number };
  sources: { source: string; events: number; upcoming: number; max_pc: number; fragments_seen: number }[];
  threatened_payloads: { norad_id: string; name: string; events: number; max_latest_pc: number }[]; conjunctions: DebrisRow[] }
interface StResp { source: string; query_days: number; fetched_utc_epoch: number; age_s: number; stale: boolean; count: number;
  events: StEvent[]; debris: Debris; notes: Record<string, string> }

const TIER_CHIP: Record<string, string> = { HIGH: "fail", ELEVATED: "warn", MONITOR: "info" };

/** Catalogue-based debris detection: who is threatened, by which breakup's fragments, and how the Pc is moving. */
function DebrisWatch({ d }: { d: Debris }) {
  const s = d.summary, up = d.conjunctions.filter((c) => c.upcoming);
  return (
    <section className="gs-panel">
      <h2>Debris watch</h2>
      <p className="small"><b>{s.debris_conjunctions}</b> conjunctions involve <b>{s.distinct_debris_objects}</b> debris objects; <b>{s.upcoming}</b> are still upcoming
        (<span className="chip chip-fail">HIGH {s.upcoming_by_tier.HIGH}</span> <span className="chip chip-warn">ELEVATED {s.upcoming_by_tier.ELEVATED}</span> <span className="chip chip-info">MONITOR {s.upcoming_by_tier.MONITOR}</span>),
        {" "}<b>{s.upcoming_threatening_active_payloads}</b> of them against active payloads.</p>
      <div className="cdm-grid">
        <div>
          <h3 className="small">Breakup sources (fragments named after their parent)</h3>
          <table className="log-table"><thead><tr><th>Source</th><th>Conjunctions</th><th>Upcoming</th><th>Fragments</th><th>Max Pc</th></tr></thead>
            <tbody>{d.sources.slice(0, 8).map((x) => <tr key={x.source}><td>{x.source}</td><td className="mono">{x.events}</td><td className="mono">{x.upcoming}</td>
              <td className="mono">{x.fragments_seen}</td><td className="mono">{pcFmt(x.max_pc)}</td></tr>)}</tbody></table>
        </div>
        <div>
          <h3 className="small">Upcoming debris threats</h3>
          <table className="log-table"><thead><tr><th>Tier</th><th>Debris → threatened object</th><th>TCA (UTC)</th><th>Pc</th><th>Trend</th></tr></thead>
            <tbody>{up.slice(0, 10).map((c) => <tr key={`${c.debris[0].norad_id}-${c.threatened.norad_id}-${c.tca}`}>
              <td><span className={`chip chip-${TIER_CHIP[c.tier]}`}>{c.tier}</span></td>
              <td>{c.debris.map((o) => o.name).join(" + ")} → <b>{c.threatened.name}</b>{c.threatened_is_active_payload ? " (payload)" : ` (${c.threatened.type.toLowerCase()})`}</td>
              <td className="mono">{c.tca.slice(0, 16).replace("T", " ")}</td><td className="mono">{pcFmt(c.latest_pc)}</td>
              <td className="mono">{c.pc_trend == null ? "—" : `${c.pc_trend >= 1 ? "↑" : "↓"} ${c.pc_trend.toFixed(1)}×`}</td></tr>)}</tbody></table>
        </div>
      </div>
      <p className="muted small">Tiers: HIGH if Pc ≥ {d.rule.high_pc.toExponential(0)}, or ≥ {d.rule.elevated_pc.toExponential(0)} and rising ≥ {d.rule.rise_factor}× across updates; ELEVATED if Pc ≥ {d.rule.elevated_pc.toExponential(0)}. {d.rule.note}</p>
    </section>
  );
}

const pcFmt = (p: number | null) => (p == null ? "—" : p.toExponential(1));

/** Current public conjunctions from Space-Track (cdm_public), grouped into events with their Pc history. */
export function CurrentCdm() {
  const [d, setD] = useState<StResp | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState(0);
  const [debrisOnly, setDebrisOnly] = useState(false);
  useEffect(() => { api<StResp>("/api/spacetrack/cdm").then(setD).catch((e) => setErr((e as Error).message)); }, []);
  if (err) return <section className="gs-panel empty"><h1>Current conjunctions</h1><p>Space-Track data is not available: <b>{err}</b>.</p></section>;
  if (!d) return <section className="gs-panel"><h1>Current conjunctions</h1><p className="muted">Loading from Space-Track…</p></section>;
  const evs = d.events.filter((e) => !debrisOnly || e.involves_debris);
  const e = evs[Math.min(sel, evs.length - 1)];
  return (
    <div className="pred">
      <section className="gs-panel">
        <header className="panel-head"><h1>Current conjunctions</h1><span className="tag">SPACE-TRACK.ORG · PUBLIC CDMs · REAL, CURRENT</span></header>
        <p className="muted small">{d.count} public CDMs created in the last {d.query_days} days, grouped into {d.events.length} conjunction events
          ({d.events.filter((x) => x.involves_debris).length} involve debris). Fetched {Math.round(d.age_s / 60)} min ago{d.stale ? " — STALE: the last fetch failed" : ""}.
          Pc and miss distance are Space-Track's published values, not ORBIS model outputs; these messages carry no covariance, so they are shown, not fed to the Kelvins-trained models.</p>
        <label className="small"><input type="checkbox" checked={debrisOnly} onChange={(x) => { setDebrisOnly(x.target.checked); setSel(0); }} /> Debris conjunctions only</label>
      </section>
      {d.debris && <DebrisWatch d={d.debris} />}
      <div className="cdm-grid">
        <section className="gs-panel cdm-list">
          <table className="log-table">
            <thead><tr><th>Objects</th><th>TCA (UTC)</th><th>Updates</th><th>Latest Pc</th><th>Min range</th></tr></thead>
            <tbody>
              {evs.map((x, i) => (
                <tr key={`${x.object_a.norad_id}-${x.object_b.norad_id}-${x.tca}`} className={e === x ? "sel" : ""} onClick={() => setSel(i)} style={{ cursor: "pointer" }}>
                  <td>{x.object_a.name} × {x.object_b.name}{x.involves_debris && <> <span className="chip chip-warn">DEBRIS</span></>}</td>
                  <td className="mono">{x.tca.slice(0, 16).replace("T", " ")}</td><td className="mono">{x.n_updates}</td>
                  <td className="mono">{pcFmt(x.latest_pc)}</td><td className="mono">{x.latest_min_rng ?? "—"} m</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        {e && <section className="gs-panel"><EventDetail e={e} /><p className="muted small">{d.notes.min_rng}. {d.notes.pc}.</p></section>}
      </div>
    </div>
  );
}

function EventDetail({ e }: { e: StEvent }) {
  const h = e.history.filter((u) => u.pc != null && u.pc > 0);
  const W = 560, H = 170, L = 44, t = h.map((u) => Date.parse(u.created.replace(" ", "T") + "Z")), lp = h.map((u) => Math.log10(u.pc!));
  const t0 = Math.min(...t), t1 = Math.max(...t), y0 = Math.floor(Math.min(-5, ...lp)), y1 = Math.ceil(Math.max(-1, ...lp));
  const px = (v: number) => (t1 === t0 ? (W + L) / 2 : ((v - t0) / (t1 - t0)) * (W - L - 20) + L + 10), py = (v: number) => H - ((v - y0) / (y1 - y0)) * (H - 24) - 12;
  const ticks = Array.from({ length: y1 - y0 + 1 }, (_, k) => y0 + k);
  return (
    <>
      <h2>{e.object_a.name} × {e.object_b.name}</h2>
      <p className="small">NORAD {e.object_a.norad_id} ({e.object_a.type}) and {e.object_b.norad_id} ({e.object_b.type}) · TCA <span className="mono">{e.tca.replace("T", " ").slice(0, 19)} UTC</span></p>
      <p className="small">Latest Pc <b className="mono">{pcFmt(e.latest_pc)}</b> · highest Pc <b className="mono">{pcFmt(e.max_pc)}</b> · latest min range <b className="mono">{e.latest_min_rng ?? "—"} m</b> · {e.n_updates} published update{e.n_updates === 1 ? "" : "s"}</p>
      {h.length > 0 && <figure className="rec-hist">
        <svg className="pc-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Published collision probability of each update over time">
          {ticks.map((k) => <g key={k}><line x1={L} x2={W} y1={py(k)} y2={py(k)} stroke="#eef0f4" />
            <text x={L - 6} y={py(k) + 3} textAnchor="end">1e{k}</text></g>)}
          <line x1={L} x2={W} y1={py(-4)} y2={py(-4)} className="rec-thr" />
          <polyline fill="none" className="rec-line" points={h.map((_, i) => `${px(t[i])},${py(lp[i])}`).join(" ")} />
          {h.map((_, i) => <circle key={i} cx={px(t[i])} cy={py(lp[i])} r={3} className="rec-dot"><title>{`${h[i].created} · Pc ${pcFmt(h[i].pc)}`}</title></circle>)}
        </svg>
        <figcaption className="muted small">Published Pc of each update, oldest to newest (log scale); dashed line = 1e-4.</figcaption>
      </figure>}
    </>
  );
}
