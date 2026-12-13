import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { PLANETS, planetToSun, poleToScene } from "../rendering/SolarSystem";
import { eciDirToScene } from "../simulation/orbit";
import type { Vec3 } from "../types/mission";

// JPL Horizons, 2026-12-13 (same reference as tests/physics/test_planets.py)
const SUN = new THREE.Vector3(...eciDirToScene([-0.160769, -0.891222, -0.386326])).normalize();
const litFraction = (p: Vec3) => {
  const toEarth = new THREE.Vector3(...eciDirToScene(p)).normalize().negate();
  return (1 + planetToSun(p, SUN).dot(toEarth)) / 2;
};

describe("solar system", () => {
  it("gives each planet its real phase", () => {
    expect(litFraction([-4.0538366, 2.4195545, 1.1275283])).toBeGreaterThan(0.98); // Jupiter is always nearly full
    expect(litFraction([-0.4138097, -0.283845, -0.0970112])).toBeLessThan(0.5); // Venus, 0.51 au away: a crescent
    expect(litFraction([-0.4756942, -1.1858895, -0.5111008])).toBeGreaterThan(0.8); // Mercury beyond the Sun
  });

  it("points the poles in scene axes (celestial north is +Y)", () => {
    expect(poleToScene([0, 90]).y).toBeCloseTo(1);
    expect(poleToScene([90, 0]).z).toBeCloseTo(-1);
    expect(PLANETS).toHaveLength(7);
  });
});
