import { useEffect, useRef, useState } from "react";
import { setTracking, tracking, type CameraMode } from "../../rendering/OrbitalScene";
import { useMission, useMissionCommand } from "../../providers/MissionProvider";

/** One step of the Simulator view: what is selected, compared and shown, and how the camera looks at it. */
export interface Snapshot { mode: CameraMode; track: boolean; practice: boolean; selected: string; inspect: string }

export const sameView = (a: Snapshot, b: Snapshot) =>
  a.mode === b.mode && a.track === b.track && a.practice === b.practice && a.selected === b.selected && a.inspect === b.inspect;

/** Changes closer together than this belong to one click (a selection arrives as several server updates). */
const SETTLE_MS = 700;
const MAX_STEPS = 40;

/** Records the view before each user step; Back pops the latest one, so every feature can be undone in order. */
export class StepStack {
  private steps: Snapshot[] = [];
  private stable: Snapshot | null = null;
  private burst = false;
  get size() { return this.steps.length; }
  /** A new view was observed. Returns true when it started a new step (the view before it was recorded). */
  observe(view: Snapshot): boolean {
    if (!this.stable) { this.stable = view; return false; }
    if (this.burst || sameView(view, this.stable)) return false;
    this.steps.push(this.stable);
    if (this.steps.length > MAX_STEPS) this.steps.shift();
    this.burst = true;
    return true;
  }
  /** The burst is over: the current view becomes the reference for the next step. */
  settle(view: Snapshot) { this.stable = view; this.burst = false; }
  /** Latest recorded view that can still be shown (a practice copy, once left, cannot be re-entered from here). */
  pop(current: Snapshot): Snapshot | null {
    while (this.steps.length) {
      const s = this.steps.pop()!;
      if (s.practice && !current.practice) continue;
      if (!sameView(s, current)) return s;
    }
    return null;
  }
  clear(view: Snapshot) { this.steps = []; this.stable = view; this.burst = false; }
}

/** Back / Original view controls of the Simulator (top-left panel). */
export function ViewHistory({ mode, setMode }: { mode: CameraMode; setMode: (m: CameraMode) => void }) {
  const m = useMission(), send = useMissionCommand();
  const [track, setTrack] = useState(tracking.on);
  useEffect(() => {
    const f = (e: Event) => setTrack(Boolean((e as CustomEvent).detail));
    addEventListener("orbis:tracking", f);
    return () => removeEventListener("orbis:tracking", f);
  }, []);
  const live = m.session?.live, practice = m.session?.operating_mode !== "live_monitoring";
  const view: Snapshot = {
    mode, track, practice,
    selected: String((practice ? m.session?.selected_object : live?.selected) ?? ""),
    inspect: practice ? "" : (live?.inspect?.norad_ids ?? []).join(","),
  };
  const stack = useRef(new StepStack());
  const [, redraw] = useState(0);
  const restoring = useRef(false);
  const timer = useRef(0);
  const current = useRef(view);
  current.current = view;
  const key = JSON.stringify(view);
  useEffect(() => {
    if (!m.session) return;
    if (!restoring.current) stack.current.observe(view);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => { stack.current.settle(current.current); restoring.current = false; redraw((n) => n + 1); }, SETTLE_MS);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const run = async (target: Snapshot, home: boolean) => {
    setBusy(true); setError(""); restoring.current = true;
    try {
      const now = current.current;
      if (now.practice && !target.practice) {
        const r = await send("SET_OPERATING_MODE", { mode: "live_monitoring" });
        if (!r.ok) throw new Error(r.reason ?? "could not leave the practice copy");
      }
      if (target.practice) {
        if (target.selected && target.selected !== now.selected) await send("SELECT_OBJECT", { object_id: target.selected });
      } else {
        const ids = target.inspect ? target.inspect.split(",").map(Number) : [];
        if (target.inspect !== now.inspect || (now.practice && ids.length)) {
          const r = await send("LIVE_INSPECT", { norad_ids: ids.length > 1 ? ids : [] });
          if (!r.ok) throw new Error(r.reason ?? "could not restore the comparison");
        }
        if (target.selected !== now.selected || now.practice) {
          const r = await send("LIVE_SELECT", { norad_id: target.selected ? Number(target.selected) : null });
          if (!r.ok) throw new Error(r.reason ?? "could not restore the selection");
        }
      }
      setTracking(target.track);
      setMode(target.mode);
      if (home) window.dispatchEvent(new Event("orbis:home"));
      else if (!target.track && target.mode === "global" && (target.selected || target.inspect)) window.dispatchEvent(new Event("orbis:fit"));
      else if (!target.track && target.mode === "global") window.dispatchEvent(new Event("orbis:home"));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => { stack.current.settle(current.current); restoring.current = false; redraw((n) => n + 1); }, SETTLE_MS);
    }
  };
  const back = () => { const t = stack.current.pop(current.current); redraw((n) => n + 1); if (t) void run(t, false); };
  const original = () => {
    stack.current.clear(current.current);
    void run({ mode: "global", track: false, practice: false, selected: "", inspect: "" }, true);
  };
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Backspace" || e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement) return;
      e.preventDefault(); back();
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }); // re-bound each render so it sees the latest view

  const atOrigin = !view.practice && !view.selected && !view.inspect && !view.track && view.mode === "global";
  return (
    <div className="hud-row hud-nav">
      <button className="hud-btn" onClick={back} disabled={busy || !stack.current.size} title="Undo the last step (Backspace)">← Back</button>
      <button className="hud-btn" onClick={original} disabled={busy || atOrigin} title="Leave any practice copy, clear the selection and return the camera to the starting globe view">⌂ Original view</button>
      {busy ? <span className="muted-hud">returning…</span> : error ? <span className="hud-nav-err">{error}</span> : null}
    </div>
  );
}
