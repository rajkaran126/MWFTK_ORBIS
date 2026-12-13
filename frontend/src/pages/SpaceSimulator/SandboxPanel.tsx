import { useEffect, useState } from "react";
import { useMission, useMissionCommand } from "../../providers/MissionProvider";

/** Avoidance planner on the Simulator. Works on a PRACTICE COPY, opened either from a real close approach (Close
 *  approaches list) or by placing debris / a satellite in a real satellite's path. Shows the risk and every avoidance
 *  path the optimisers find, with fuel and the burn back to the original orbit. Real data and spacecraft are untouched. */
interface Proposal { method: string; x: number[]; dv_m_s: number; delta_a_km: number; numerical_miss_km?: number; validated_status?: string; candidate_id?: string }
const METHOD: Record<string, string> = {
  grid: "Grid search · least fuel", slsqp: "SLSQP · least fuel, refined",
  de: "Differential evolution · global search", pareto_topsis: "NSGA-II + TOPSIS · best balance",
};
const OUTCOME: Record<string, string> = { MANOEUVRE_ASSESSMENT: "Manoeuvre needed", NO_MANOEUVRE: "No manoeuvre needed", HUMAN_REVIEW: "Human review (no collision chance available)" };
const MU = 398600.4418, G0 = 9.80665;

/** Burn back to the original orbit size (m/s): undoes the semi-major-axis change, dv = v |da| / (2a) for a near-circular orbit. */
export const returnDv = (daKm: number, aKm: number) => Math.sqrt(MU / aKm) * 1000 * Math.abs(daKm) / (2 * aKm);
/** Propellant (kg) for a velocity change, rocket equation: m0 (1 - exp(-dv / (Isp g0))). */
export const fuelKg = (dvMs: number, massKg: number, ispS: number) => massKg * (1 - Math.exp(-dvMs / (ispS * G0)));

export function SandboxPanel() {
  const { session, connection } = useMission();
  const send = useMissionCommand();
  const [open, setOpen] = useState(false);
  const [practice, setPractice] = useState(false);
  const [official, setOfficial] = useState<{ pc: number | null } | null>(null);
  const [form, setForm] = useState({ norad_id: String(session?.live?.selected ?? 25544), kind: "debris", miss_km: "0.2", crossing_deg: "60", tca_min: "45" });
  const [craft, setCraft] = useState({ mass: "500", isp: "220" });
  const [busy, setBusy] = useState<"" | "place" | "paths" | "live">("");
  const [msg, setMsg] = useState("");
  // The server keeps the last practice scenario loaded after returning to live monitoring, so check the mode too.
  const active = session?.operating_mode === "simulation" && session?.scenario?.provenance === "sandbox_scenario";
  const realPair = active && session?.scenario?.name.startsWith("Practice plan");
  const opt = session?.optimization as { generation: number; proposals: Proposal[] } | null | undefined;
  const proposals = active && opt?.generation === session?.generation ? opt.proposals : null;
  useEffect(() => { if (proposals) setBusy((b) => (b === "paths" ? "" : b)); }, [proposals]);
  useEffect(() => { if (active) setOpen(true); }, [active, session?.generation]);
  // Leaving the practice copy (← Back, ⌂ Original view, Back to live) closes the planner and drops its stale results.
  useEffect(() => { if (!active) { setOpen(false); setPractice(false); setOfficial(null); setMsg(""); } }, [active]);
  useEffect(() => {
    const on = (e: Event) => { setOfficial((e as CustomEvent).detail?.official ?? null); setOpen(true); setPractice(false); };
    addEventListener("orbis:avoidance", on);
    return () => removeEventListener("orbis:avoidance", on);
  }, []);
  const conj = active ? session?.conjunction : null;
  const decision = active ? session?.decisions?.[session.decisions.length - 1] : undefined;
  const pol = session?.policy ?? {};
  const aKm = session?.objects_meta?.[0]?.summary?.semi_major_axis_km ?? 6900;
  const mass = Number(craft.mass) || 0, isp = Number(craft.isp) || 1;
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const place = async () => {
    setBusy("place"); setMsg(""); setOfficial(null);
    const r = await send("LOAD_SANDBOX", { ...form, norad_id: Number(form.norad_id), miss_km: Number(form.miss_km),
      crossing_deg: Number(form.crossing_deg), tca_min: Number(form.tca_min) });
    setBusy("");
    if (!r.ok) { setMsg(r.reason ?? "rejected"); return; }
    setPractice(false);
    window.dispatchEvent(new CustomEvent("orbis:camera", { detail: "conjunction" }));
  };
  const paths = async () => {
    setBusy("paths"); setMsg("");
    const r = await send("OPTIMIZE_MANOEUVRE", { weights: [1, 1, 1] });
    if (!r.ok) { setBusy(""); setMsg(r.reason ?? "rejected"); }
  };
  const backToLive = async () => {
    setBusy("live"); setMsg("");
    const r = await send("SET_OPERATING_MODE", { mode: "live_monitoring" });
    setBusy("");
    if (!r.ok) setMsg(r.reason ?? "rejected"); else window.dispatchEvent(new CustomEvent("orbis:camera", { detail: "global" }));
  };

  if (!open) return <button className="hud sbx-open" onClick={() => setOpen(true)}>Avoidance planner</button>;
  const off = connection !== "open" || !!busy;
  return (
    <section className="hud sbx" aria-label="Avoidance planner">
      <header><b>Avoidance planner</b><button className="sbx-x" onClick={() => setOpen(false)} aria-label="Close">×</button></header>
      <p className="sbx-note">{active
        ? (realPair ? "Practice copy of a REAL close approach (same meeting time, place and distance). " : "Practice copy of a real satellite with an object you placed. ")
          + "Real data and spacecraft are not changed."
        : "Open it from a close approach (“Plan avoidance” in the Context panel), or place an object yourself below."}</p>

      {active && conj && <div className="sbx-risk">
        <div><b>{session?.objects_meta?.map((o) => o.name).join(" vs ")}</b></div>
        <div>Closest approach <b>{conj.miss_km.toFixed(3)} km</b> in {(conj.tca_s / 60).toFixed(0)} min (copy starts before the meeting) · {conj.rel_speed_km_s.toFixed(2)} km/s</div>
        <div>Collision chance <b>{conj.collision_probability != null ? conj.collision_probability.toExponential(2)
          : official?.pc != null ? `${official.pc.toExponential(2)} (Space-Track)` : "not published"}</b>
          {decision && <> · <span className={decision.outcome === "MANOEUVRE_ASSESSMENT" ? "sbx-bad" : ""}>{OUTCOME[decision.outcome] ?? decision.outcome}</span></>}</div>
        <div className="sbx-grid">
          <label>Spacecraft mass (kg, assumed)<input value={craft.mass} onChange={(e) => setCraft({ ...craft, mass: e.target.value })} inputMode="decimal" /></label>
          <label>Engine Isp (s, assumed)<input value={craft.isp} onChange={(e) => setCraft({ ...craft, isp: e.target.value })} inputMode="decimal" /></label>
        </div>
        <button className="sbx-go" disabled={off} onClick={paths}>{busy === "paths" ? "Searching paths…" : "Find avoidance paths"}</button>
      </div>}

      {proposals && <div className="sbx-paths">
        {proposals.length === 0 ? <p className="sbx-err">No path meets all the rules. Usually the warning is too short for the burn limit.</p> : proposals.map((p, i) => {
          const back = returnDv(p.delta_a_km, aKm), total = p.dv_m_s + back;
          return <div key={i} className={p.validated_status === "validated" ? "ok" : "bad"}>
            <b>{i + 1}. {METHOD[p.method] ?? p.method}</b>
            <span>Dodge burn {p.dv_m_s.toFixed(3)} m/s at {(p.x[0] / 60).toFixed(1)} min → new gap {(p.numerical_miss_km ?? 0).toFixed(2)} km</span>
            <span>Return burn {back.toFixed(3)} m/s (orbit back to original size, {Math.abs(p.delta_a_km).toFixed(2)} km change undone)</span>
            <span>Total {total.toFixed(3)} m/s · fuel ≈ <b>{(fuelKg(total, mass, isp) * 1000).toFixed(1)} g</b></span>
            <span>{p.validated_status === "validated" ? "Checked by the numerical twin" : `Not valid (${p.validated_status ?? "unchecked"})`}</span>
          </div>;
        })}
        <p className="sbx-note">Cyan paths in the 3D view. Rules: at least {String(pol.required_separation_km ?? 2)} km apart,
          at most {String(pol.max_burn_dv_m_s ?? 1)} m/s per burn ({String(pol.total_dv_budget_m_s ?? 2)} m/s total), lowest point above {String(pol.min_perigee_alt_km ?? 300)} km,
          orbit change at most {String(pol.max_sma_change_km ?? 10)} km. Fuel uses the rocket equation with the assumed mass and Isp above
          (real fuel levels are not published). Approving a burn stays with the Ground Station.</p>
      </div>}

      {active && <button className="sbx-go sbx-live" disabled={off} onClick={backToLive}>{busy === "live" ? "Switching…" : "← Back to live monitoring"}</button>}
      <button className="sbx-link" onClick={() => setPractice(!practice)}>{practice ? "Hide" : "Practice: place an object yourself"}</button>
      {practice && <>
        <div className="sbx-grid">
          <label>Satellite (NORAD)<input value={form.norad_id} onChange={set("norad_id")} inputMode="numeric" /></label>
          <label>Place<select value={form.kind} onChange={set("kind")}><option value="debris">Debris</option><option value="satellite">Satellite</option></select></label>
          <label>Passes at (km)<input value={form.miss_km} onChange={set("miss_km")} inputMode="decimal" /></label>
          <label>Crossing angle (°)<input value={form.crossing_deg} onChange={set("crossing_deg")} inputMode="decimal" /></label>
          <label>In (minutes)<input value={form.tca_min} onChange={set("tca_min")} inputMode="decimal" /></label>
        </div>
        <p className="sbx-note">For example 25544 = ISS, 20580 = Hubble. Limits: 0.01–50 km, 5–175°, 5–120 min.</p>
        <button className="sbx-go" disabled={off} onClick={place}>{busy === "place" ? "Placing…" : "Place object and check risk"}</button>
      </>}
      {msg && <p className="sbx-err">{msg}</p>}
    </section>
  );
}
