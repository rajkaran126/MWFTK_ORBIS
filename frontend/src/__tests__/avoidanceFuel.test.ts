import { describe, expect, it } from "vitest";
import { fuelKg, returnDv } from "../pages/SpaceSimulator/SandboxPanel";

describe("avoidance fuel", () => {
  it("return burn undoes the orbit-size change (vis-viva, near-circular)", () => {
    // ISS-like orbit, a = 6798 km, v = 7.657 km/s: a 1 km change of a needs ~0.563 m/s
    expect(returnDv(1, 6798)).toBeCloseTo(0.5632, 3);
    expect(returnDv(-1, 6798)).toBeCloseTo(returnDv(1, 6798), 9);
  });
  it("rocket equation: 0.2 m/s on 500 kg with Isp 220 s is about 46 g", () => {
    expect(fuelKg(0.2, 500, 220) * 1000).toBeCloseTo(46.35, 1);
    expect(fuelKg(0, 500, 220)).toBe(0);
  });
});
