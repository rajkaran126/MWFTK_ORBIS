import { expect, it } from "vitest";
import { displayDelta, MarkerMotion } from "../simulation/display";
import { eciToScene, propagate } from "../simulation/orbit";

it("bounds accelerated playback by both the sample age and scenario end", () => {
  const clock = { sim_time: 99, duration: 100, running: true, time_scale: 3600 };
  const m = { clock, stale: false, stateReceivedAt: 500 };
  expect(displayDelta(m, 600)).toBe(1);
  expect(displayDelta(m, 400)).toBe(0);
  expect(displayDelta({ ...m, clock: { ...clock, duration: null } }, 5000)).toBe(10800);
  expect(displayDelta({ ...m, stale: true }, 600)).toBe(0);
  expect(displayDelta({ ...m, clock: { ...clock, running: false } }, 600)).toBe(0);
  expect(displayDelta({ ...m, stateReceivedAt: null }, 600)).toBe(0);
});

it("reuses one sample and follows two-body motion in scene coordinates", () => {
  const motion = new MarkerMotion(1);
  const sample = { r_km: [6800, 300, -500], v_km_s: [-0.5, 7, 3] };
  const out = new Float32Array(3);
  expect(motion.prepare(sample)).toBe(true);
  expect(motion.prepare(sample)).toBe(false);
  for (const dt of [0, 0.5, 1, 30]) {
    motion.render(dt, out);
    const expected = eciToScene(propagate([6800, 300, -500], [-0.5, 7, 3], dt)[0]);
    expected.forEach((x, i) => expect(Math.abs(out[i] - x)).toBeLessThan(1e-6));
  }
});

it("clears failed estimates and ignores incomplete vectors after catalogue updates", () => {
  const motion = new MarkerMotion(2);
  const out = new Float32Array(6).fill(1);
  const sample = { r_km: [7000, 0, 0, 1, 2, 3], v_km_s: [0, 7, 0, 1, 2, 3] };
  motion.prepare(sample);
  expect(motion.valid(1)).toBe(true);
  motion.prepare({ ...sample, v_km_s: [null, 7, 0, 1] });
  motion.render(1, out);
  expect(motion.count).toBe(1);
  expect(motion.valid(0)).toBe(false);
  expect(motion.valid(1)).toBe(false);
  expect(Array.from(out.slice(0, 3))).toEqual([0, 0, 0]);
});
