import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { modelDisplayUnits } from "../rendering/markers";

const cam = new THREE.PerspectiveCamera(42, 16 / 9, 1e-7, 3000);
const px = (depth: number, h = 900) => modelDisplayUnits(depth, h, cam) * h * cam.projectionMatrix.elements[5] / (2 * depth);

describe("model size follows the zoom like the Earth", () => {
  it("doubles on screen when the camera is twice as close (mid range)", () => {
    expect(px(6) / px(12)).toBeCloseTo(2, 5);
    expect(modelDisplayUnits(12, 900, cam)).toBeCloseTo(0.6, 5); // fixed 600 km relative to the Earth
  });
  it("never drops below 14 px far away, never exceeds 15 % of the screen close up", () => {
    expect(px(300)).toBeCloseTo(14, 5);
    expect(px(0.001)).toBeCloseTo(0.15 * 900, 5);
  });
});
