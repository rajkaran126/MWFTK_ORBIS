import type { LiveStatePayload, MissionState } from "../types/mission";
import { KM_PER_UNIT, MU } from "./orbit";

export function displayDelta(m: Pick<MissionState, "clock" | "stateReceivedAt" | "stale">, now: number) {
  const { clock, stateReceivedAt } = m;
  if (!clock?.running || m.stale || stateReceivedAt == null) return 0;
  const elapsed = Math.max(0, Math.min(3, (now - stateReceivedAt) / 1000));
  const remaining = clock.duration == null ? Infinity : Math.max(0, clock.duration - clock.sim_time);
  return Math.min(elapsed * clock.time_scale, remaining);
}

type Sample = Pick<LiveStatePayload, "r_km" | "v_km_s">;

/** One cache per catalogue layer. Server samples are immutable and replaced at 1 Hz. */
export class MarkerMotion {
  private sample?: Sample;
  private readonly gravity: Float64Array;
  private readonly radial: Float64Array;
  count = 0;

  constructor(capacity: number) {
    this.gravity = new Float64Array(capacity);
    this.radial = new Float64Array(capacity);
  }

  prepare(sample: Sample) {
    if (sample === this.sample) return false;
    const { r_km: r, v_km_s: v } = sample;
    this.sample = sample;
    this.count = Math.min(this.gravity.length, Math.floor(Math.min(r.length, v.length) / 3));
    for (let i = 0; i < this.count; i++) {
      const j = 3 * i;
      const x = r[j], y = r[j+1], z = r[j+2], vx = v[j], vy = v[j+1], vz = v[j+2];
      this.gravity[i] = 0;
      if (x == null || y == null || z == null || vx == null || vy == null || vz == null) continue;
      const r2 = x*x + y*y + z*z;
      if (r2 === 0) continue;
      this.gravity[i] = -MU / (r2 * Math.sqrt(r2));
      this.radial[i] = 3 * (x*vx + y*vy + z*vz) / r2;
    }
    return true;
  }

  valid(i: number) {
    return i >= 0 && i < this.count && this.gravity[i] !== 0;
  }

  /** Third-order Taylor expansion, grouped by r and v. Write directly in scene coordinates. */
  render(dt: number, out: Float32Array) {
    if (!this.sample) return;
    const { r_km: r, v_km_s: v } = this.sample;
    const half = dt * dt / 2, sixth = half * dt / 3;
    for (let i = 0; i < this.count; i++) {
      const j = 3 * i, k = this.gravity[i];
      if (!k) {
        out[j] = out[j+1] = out[j+2] = 0;
        continue;
      }
      const a = (1 + k * (half - this.radial[i] * sixth)) / KM_PER_UNIT;
      const b = (dt + k * sixth) / KM_PER_UNIT;
      out[j] = a * r[j]! + b * v[j]!;
      out[j+1] = a * r[j+2]! + b * v[j+2]!;
      out[j+2] = -(a * r[j+1]! + b * v[j+1]!);
    }
  }
}
