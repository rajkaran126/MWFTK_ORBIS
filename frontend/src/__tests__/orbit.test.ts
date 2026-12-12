import { describe, expect, it } from "vitest";
import { eciToScene, MU, propagate, R_EARTH_KM } from "../simulation/orbit";
import type { Vec3 } from "../types/mission";

const norm = (a: Vec3) => Math.hypot(a[0], a[1], a[2]);

describe("display orbit helpers", () => {
  it("maps ECI to scene with a proper rotation (handedness preserved)", () => {
    const x = eciToScene([1000, 0, 0]), y = eciToScene([0, 1000, 0]), z = eciToScene([0, 0, 1000]);
    const det = x[0] * (y[1] * z[2] - y[2] * z[1]) - x[1] * (y[0] * z[2] - y[2] * z[0]) + x[2] * (y[0] * z[1] - y[1] * z[0]);
    expect(det).toBeCloseTo(1);
    expect(z).toEqual([0, 1, -0]); // ECI north -> scene up
  });

  it("matches the server's two-body model: circular orbit returns after one period", () => {
    const r = R_EARTH_KM + 550, v = Math.sqrt(MU / r);
    const r0: Vec3 = [r, 0, 0], v0: Vec3 = [0, v * Math.cos(0.925), v * Math.sin(0.925)];
    const T = 2 * Math.PI * Math.sqrt(r ** 3 / MU);
    const [r1] = propagate(r0, v0, T);
    expect(norm([r1[0] - r0[0], r1[1] - r0[1], r1[2] - r0[2]])).toBeLessThan(1e-6);
    const [rq] = propagate(r0, v0, T / 4);
    expect(Math.abs(rq[0])).toBeLessThan(1e-6); // 90 degrees later
  });
});
