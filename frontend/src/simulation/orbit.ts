// Display-side orbital helpers. The server is authoritative; this code only (a) maps the server's ECI
// frame into three.js scene coordinates and (b) interpolates between 10 Hz state samples for smooth
// 60 FPS rendering. It never changes physical state.
import type { Vec3 } from "../types/mission";

export const MU = 398600.4418; // km^3/s^2 — must match backend/app/orbital_physics/twobody.py
export const R_EARTH_KM = 6378.137;
export const KM_PER_UNIT = 1000; // 1 scene unit = 1000 km
export const M_PER_UNIT = KM_PER_UNIT * 1000;

/** ECI (x, y, z north) km -> three.js (x, y up, z) scene units. Proper rotation (det = +1). */
export const eciToScene = (r: Vec3): Vec3 => [r[0] / KM_PER_UNIT, r[2] / KM_PER_UNIT, -r[1] / KM_PER_UNIT];
export const eciDirToScene = (v: Vec3): Vec3 => [v[0], v[2], -v[1]];

const dot = (a: Vec3, b: Vec3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const norm = (a: Vec3) => Math.sqrt(dot(a, a));

function stumpff(psi: number): [number, number] {
  if (psi > 1e-6) { const s = Math.sqrt(psi); return [(1 - Math.cos(s)) / psi, (s - Math.sin(s)) / (s * s * s)]; }
  if (psi < -1e-6) { const s = Math.sqrt(-psi); return [(1 - Math.cosh(s)) / psi, (Math.sinh(s) - s) / (s * s * s)]; }
  return [0.5, 1 / 6];
}

/** Two-body universal-variable propagation (same model as the server) — for interpolation only. */
export function propagate(r0: Vec3, v0: Vec3, dt: number): [Vec3, Vec3] {
  if (dt === 0) return [r0, v0];
  const r0m = norm(r0), v0m = norm(v0), sq = Math.sqrt(MU);
  const alpha = 2 / r0m - (v0m * v0m) / MU;
  let chi = alpha > 1e-9 ? sq * dt * alpha : (sq * dt) / r0m;
  const rv = dot(r0, v0) / sq;
  let r = r0m;
  for (let i = 0; i < 40; i++) {
    const psi = chi * chi * alpha;
    const [c2, c3] = stumpff(psi);
    r = chi * chi * c2 + rv * chi * (1 - psi * c3) + r0m * (1 - psi * c2);
    const d = (sq * dt - chi ** 3 * c3 - rv * chi * chi * c2 - r0m * chi * (1 - psi * c3)) / r;
    chi += d;
    if (Math.abs(d) < 1e-9) break;
  }
  const psi = chi * chi * alpha;
  const [c2, c3] = stumpff(psi);
  r = chi * chi * c2 + rv * chi * (1 - psi * c3) + r0m * (1 - psi * c2);
  const f = 1 - (chi * chi / r0m) * c2, g = dt - (chi ** 3 / sq) * c3;
  const fd = (sq / (r * r0m)) * chi * (psi * c3 - 1), gd = 1 - (chi * chi / r) * c2;
  return [
    [f * r0[0] + g * v0[0], f * r0[1] + g * v0[1], f * r0[2] + g * v0[2]],
    [fd * r0[0] + gd * v0[0], fd * r0[1] + gd * v0[1], fd * r0[2] + gd * v0[2]],
  ];
}
