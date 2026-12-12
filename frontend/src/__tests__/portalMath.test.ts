import { describe, expect, it } from "vitest";
import { cinematic, damp, project, roundedRectPoints, tiltTargets } from "../animation/portalMath";

describe("portal math", () => {
  it("samples ~10 arc points per corner and stays on the rect boundary", () => {
    const pts = roundedRectPoints(320, 350, 90);
    expect(pts).toHaveLength(44);
    for (const [x, y] of pts) {
      expect(Math.abs(x)).toBeLessThanOrEqual(160 + 1e-9);
      expect(Math.abs(y)).toBeLessThanOrEqual(175 + 1e-9);
    }
  });
  it("projection is identity at zero rotation", () => {
    expect(project(100, -50, 0, 0)).toEqual([100, -50]);
  });
  it("matches the reference formula under rotation", () => {
    const [x, y] = project(100, 0, 0, 30);
    const z = 100 * Math.sin(Math.PI / 6);
    expect(x).toBeCloseTo(100 * Math.cos(Math.PI / 6) * (850 / (850 + z)));
    expect(y).toBeCloseTo(0);
  });
  it("tilt targets use the reference gains", () => {
    expect(tiltTargets(0.5, 0.5)).toEqual({ x: -16.5, y: 18.7 });
  });
  it("cinematic easing is monotonic from 0 to 1", () => {
    let prev = 0;
    for (let i = 1; i <= 20; i++) {
      const v = cinematic(i / 20);
      expect(v).toBeGreaterThanOrEqual(prev);
      prev = v;
    }
    expect(cinematic(0)).toBe(0);
    expect(cinematic(1)).toBe(1);
  });
  it("damping converges and is frame-rate independent", () => {
    let a = 0, b = 0;
    for (let i = 0; i < 60; i++) a = damp(a, 1, 7, 1 / 60);
    for (let i = 0; i < 30; i++) b = damp(b, 1, 7, 1 / 30);
    expect(a).toBeCloseTo(b, 6);
  });
});
