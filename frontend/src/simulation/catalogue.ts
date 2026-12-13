import type { LiveMeta, LiveStatePayload, Vec3 } from "../types/mission";
import { propagate } from "./orbit";

export const palette = ["#ffe356", "#52e5ff", "#ff92ce", "#90ff99"];
/** One debris red everywhere: legend dot, marker and orbit. */
export const DEBRIS_COLOR = "#ff5365";
export const colorFor = (rank: number, debris: boolean) => debris ? DEBRIS_COLOR : palette[rank] ?? "#d4c3ff";
/** The legend colour of a catalogue class: a single selected object's orbit is drawn in it. */
export const classColor = (live: LiveMeta | null | undefined, cls: string | undefined) =>
  cls === "debris" ? DEBRIS_COLOR : (cls && live?.class_colors?.[cls]) || "#d4c3ff";

export function selection(live?: LiveMeta | null) {
  if (live?.inspect?.norad_ids.length) return live.inspect.norad_ids;
  return live?.selected == null ? [] : [live.selected];
}

export function vector(values: (number | null)[], i: number): Vec3 | null {
  const j = 3*i, x = values[j], y = values[j+1], z = values[j+2];
  return i < 0 || x == null || y == null || z == null ? null : [x,y,z];
}

// An older backend can omit inspection tracks. Use a bounded two-body display
// orbit in that case. Never feed this approximation to the conjunction solver.
export function completeTrack(live: LiveMeta, sample: LiveStatePayload | undefined, i: number): Vec3[] {
  const entry = live.entries?.[i];
  if (!entry) return [];
  const id = entry.norad_id;
  const track = live.inspect?.tracks?.[id] ?? (id === live.selected ? live.track : undefined);
  const rate = entry.element_set.mean_motion_rev_day;
  if (track && track.length > 1 && rate >= 1) return track;
  if (!sample || sample.catalogue_version !== live.catalogue_version || !(rate > 0)) return track ?? [];
  const r = vector(sample.r_km,i), v = vector(sample.v_km_s,i);
  if (!r || !v) return track ?? [];
  return Array.from({length:361}, (_,n) => propagate(r,v,n*240/rate)[0]);
}

export function nearby(live: LiveMeta, sample: LiveStatePayload, active: number) {
  const entries = live.entries ?? [];
  const r = vector(sample.r_km,entries.findIndex(e => e.norad_id === active));
  if (!r || sample.catalogue_version !== live.catalogue_version) return [];
  return entries.flatMap((entry,i) => {
    const p = vector(sample.r_km,i);
    if (!p || entry.norad_id === active) return [];
    return [{entry, distance: Math.hypot(p[0]-r[0],p[1]-r[1],p[2]-r[2])}];
  }).sort((a,b) => a.distance-b.distance);
}

export function mapPoint(r: Vec3, gmst: number) {
  const lon = Math.atan2(r[1],r[0])-gmst;
  return [((lon/(2*Math.PI)+0.5)%1+1)%1, 0.5-Math.atan2(r[2],Math.hypot(r[0],r[1]))/Math.PI];
}
