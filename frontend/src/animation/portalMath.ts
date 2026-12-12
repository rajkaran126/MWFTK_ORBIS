// Pure math for the homepage portal effect (unit-tested).

export const PERSPECTIVE = 850;
export const TILT_Y_MAX = 37.4; // deg, driven by normalised pointer X
export const TILT_X_MAX = -33; // deg, driven by normalised pointer Y

/** CSS-equivalent cubic-bezier easing (Newton–Raphson on x). */
export function cubicBezier(x1: number, y1: number, x2: number, y2: number) {
  const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
  const cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
  const sx = (t: number) => ((ax * t + bx) * t + cx) * t;
  const sy = (t: number) => ((ay * t + by) * t + cy) * t;
  const dx = (t: number) => (3 * ax * t + 2 * bx) * t + cx;
  return (x: number) => {
    if (x <= 0) return 0;
    if (x >= 1) return 1;
    let t = x;
    for (let i = 0; i < 8; i++) {
      const e = sx(t) - x, d = dx(t);
      if (Math.abs(e) < 1e-6 || Math.abs(d) < 1e-6) break;
      t -= e / d;
    }
    return sy(Math.min(1, Math.max(0, t)));
  };
}

/** The reference's cinematic easing: cubic-bezier(.16,1,.3,1). */
export const cinematic = cubicBezier(0.16, 1, 0.3, 1);

export const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

/** Frame-rate independent exponential damping. dt in seconds. */
export const damp = (current: number, target: number, rate: number, dt: number) =>
  current + (target - current) * (1 - Math.exp(-rate * dt));

/** Rounded-rectangle boundary, centred on the origin, clockwise from the top edge. */
export function roundedRectPoints(w: number, h: number, r: number, samples = 10): [number, number][] {
  r = Math.max(0, Math.min(r, w / 2, h / 2));
  const hw = w / 2, hh = h / 2;
  const corners: [number, number, number][] = [
    [hw - r, -hh + r, -Math.PI / 2],
    [hw - r, hh - r, 0],
    [-hw + r, hh - r, Math.PI / 2],
    [-hw + r, -hh + r, Math.PI],
  ];
  const pts: [number, number][] = [];
  for (const [cx, cy, a0] of corners)
    for (let i = 0; i <= samples; i++) {
      const a = a0 + (i / samples) * (Math.PI / 2);
      pts.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]);
    }
  return pts;
}

/** Reference projection: rotate about X/Y (degrees), then perspective-divide. */
export function project(x: number, y: number, rotX: number, rotY: number): [number, number] {
  const ax = (rotX * Math.PI) / 180, ay = (rotY * Math.PI) / 180;
  const xx = x * Math.cos(ay);
  const yy = y * Math.cos(ax);
  const z = x * Math.sin(ay) - y * Math.sin(ax);
  const p = PERSPECTIVE / (PERSPECTIVE + z);
  return [xx * p, yy * p];
}

/** Pointer position normalised to [-0.5, 0.5] across the portal → tilt targets (deg). */
export const tiltTargets = (nx: number, ny: number) => ({ x: ny * TILT_X_MAX, y: nx * TILT_Y_MAX });
