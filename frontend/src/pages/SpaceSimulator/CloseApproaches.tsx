import { useEffect, useState } from "react";
import { useMission, useMissionCommand } from "../../providers/MissionProvider";
import { api } from "../../ground-station/api";
import { fuelKg } from "./SandboxPanel";

/** Every catalogued object that comes within 50 km of the selected satellite in the next 24 h (real public data,
 *  SGP4 from published elements). Tick objects to compare their paths; plan an avoidance on a practice copy. */
interface Approach {
  norad_id: number; name: string; class: string; tca_utc: string; miss_km: number; rel_speed_km_s?: number;
  where?: { latitude_deg: number; longitude_deg: number; altitude_km: number };
  official?: { pc: number | null; tier?: string; source: string } | null;
}
const CLOSE_KM = 5;
const until = (iso: string) => {
  const s = Math.max(0, (Date.parse(iso) - Date.now()) / 1000), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h ? `in ${h} h ${m} min` : `in ${m} min`;
};
export const place = (w?: Approach["where"]) => w
  ? `${Math.abs(w.latitude_deg).toFixed(1)}°${w.latitude_deg >= 0 ? "N" : "S"} ${Math.abs(w.longitude_deg).toFixed(1)}°${w.longitude_deg >= 0 ? "E" : "W"}, ${w.altitude_km.toFixed(0)} km up`
  : "";

export function CloseApproaches({ selected }: { selected: number }) {
  const { session } = useMission();
  const send = useMissionCommand();
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const scr = session?.live?.screening as { selected: number; events: Approach[]; computed_utc: string; co_located?: unknown[] } | null | undefined;
  const fresh = scr?.selected === selected ? scr : null;
  const compared = (session?.live?.inspect?.norad_ids ?? []).filter((n) => n !== selected);
  const toggle = async (id: number) => { // the selected satellite stays selected; up to 3 others are compared with it
    const others = compared.includes(id) ? compared.filter((n) => n !== id) : [...compared, id].slice(-3);
    const r = await send("LIVE_INSPECT", { norad_ids: others.length ? [selected, ...others] : [] });
    if (!r.ok) setMsg(r.reason ?? "comparison unavailable");
  };
  useEffect(() => { // screen automatically whenever a new satellite is selected
    if (fresh) return;
    setMsg("");
    void send("LIVE_SCREEN", { hours: 24 }).then((r) => { if (!r.ok) setMsg(r.reason ?? "screening unavailable"); });
  }, [selected]); // eslint-disable-line react-hooks/exhaustive-deps

  const plan = async (a: Approach) => {
    setBusy(String(a.norad_id)); setMsg("");
    const r = await send("LOAD_SANDBOX", { norad_id: selected, partner_norad_id: a.norad_id, tca_utc: a.tca_utc, lead_min: 90 });
    setBusy("");
    if (!r.ok) { setMsg(r.reason ?? "rejected"); return; }
    window.dispatchEvent(new CustomEvent("orbis:avoidance", { detail: { official: a.official ?? null } }));
    window.dispatchEvent(new CustomEvent("orbis:camera", { detail: "conjunction" }));
  };

  return <section className="ctx-approaches">
    <div className="ctx-row"><small>Close approaches · next 24 h · within 50 km</small>
      <button title="Check again" onClick={() => void send("LIVE_SCREEN", { hours: 24 })}>↻</button></div>
    {!fresh && !msg && <p>Checking every catalogued object…</p>}
    {msg && <p role="alert">{msg}</p>}
    {fresh && !fresh.events.length && <p>No object comes within 50 km in the next 24 h.</p>}
    {fresh?.events.map((a) => (
      <div key={a.norad_id + a.tca_utc} className={"ctx-appr" + (a.miss_km < CLOSE_KM ? " near" : "")}>
        <label title="Compare paths (up to 4 objects)">
          <input type="checkbox" checked={compared.includes(a.norad_id)} onChange={() => toggle(a.norad_id)} />
          <span><b>{a.name}</b> <small>{a.class}</small></span>
        </label>
        <span><strong>{a.miss_km.toFixed(2)} km</strong> · {a.tca_utc.slice(11, 19)} UTC ({until(a.tca_utc)})</span>
        <small>{place(a.where)}{a.rel_speed_km_s != null ? ` · ${a.rel_speed_km_s.toFixed(1)} km/s` : ""}</small>
        {a.official && <small className="ctx-official">Space-Track warning · collision chance {a.official.pc != null ? a.official.pc.toExponential(1) : "n/a"}</small>}
        <button disabled={!!busy} onClick={() => plan(a)}>{busy === String(a.norad_id) ? "Preparing…" : "Plan avoidance →"}</button>
      </div>
    ))}
    {fresh && <small>Real public orbits (SGP4, about 1 km accurate at epoch). Collision chance only where Space-Track publishes one.</small>}
  </section>;
}

interface FuelHistory {
  name: string | null; element_sets: number; span_days?: number; total_dv_m_s: number; caveats: string[];
  manoeuvres: { between_utc: [string, string]; delta_a_km: number; dv_m_s: number; kind: string }[];
}
/** Fuel used so far: manoeuvres found in the object's published orbit history (Space-Track), fetched on request. */
export function FuelUsed({ norad }: { norad: number }) {
  const [d, setD] = useState<FuelHistory | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [craft, setCraft] = useState({ mass: "500", isp: "220" });
  useEffect(() => { setD(null); setErr(""); }, [norad]);
  const load = () => {
    setBusy(true); setErr("");
    api<FuelHistory>(`/api/live/fuel/${norad}`).then(setD).catch((e) => setErr((e as Error).message)).finally(() => setBusy(false));
  };
  const kg = d ? fuelKg(d.total_dv_m_s, Number(craft.mass) || 0, Number(craft.isp) || 1) : 0;
  return <details className="ctx-fuel"><summary>Fuel used so far (estimate)</summary>
    {!d && <button disabled={busy} onClick={load}>{busy ? "Reading a year of orbit history…" : "Estimate from orbit history"}</button>}
    {err && <p role="alert">{err}</p>}
    {d && <>
      <div className="ctx-row"><small>Manoeuvres found · {d.span_days ?? 0} days · {d.element_sets} orbit records</small><strong>{d.manoeuvres.length}</strong></div>
      <div className="ctx-row"><small>Velocity change used (at least)</small><strong>{d.total_dv_m_s.toFixed(2)} m/s</strong></div>
      <div className="ctx-row"><label>Mass, kg (assumed)<input value={craft.mass} onChange={(e) => setCraft({ ...craft, mass: e.target.value })} /></label>
        <label>Isp, s (assumed)<input value={craft.isp} onChange={(e) => setCraft({ ...craft, isp: e.target.value })} /></label></div>
      <div className="ctx-row"><small>Fuel used (at least)</small><strong>{kg < 1 ? (kg * 1000).toFixed(0) + " g" : kg.toFixed(1) + " kg"}</strong></div>
      {d.manoeuvres.slice(-6).reverse().map((m) => <small key={m.between_utc[1]}>{m.between_utc[1].slice(0, 10)} · {m.kind} {m.delta_a_km > 0 ? "+" : ""}{m.delta_a_km.toFixed(2)} km · {m.dv_m_s.toFixed(2)} m/s</small>)}
      <small>Space-Track orbit history. {d.caveats.join(" ")}</small>
    </>}
  </details>;
}
