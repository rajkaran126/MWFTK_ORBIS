import { describe, expect, it } from "vitest";
import { fmtClock, stageElapsed, STAGE_ORDER, STAGE_SCRIPT } from "../presentation/script";
import type { MissionState } from "../types/mission";

const state = (presentation: object, presentationAt: number | null) =>
  ({ session: { presentation }, presentationAt } as unknown as MissionState);

describe("presentation script", () => {
  it("extrapolates the server stage time only while running", () => {
    expect(stageElapsed(state({ active: true, paused: false, stage_elapsed_s: 4 }, 1000), 3000)).toBeCloseTo(6);
    expect(stageElapsed(state({ active: true, paused: true, stage_elapsed_s: 4 }, 1000), 3000)).toBe(4);
    expect(stageElapsed(state({ active: false }, 1000), 3000)).toBe(0);
  });
  it("covers every server stage and formats clocks", () => {
    expect(STAGE_ORDER.every((s) => STAGE_SCRIPT[s].title)).toBe(true);
    expect(fmtClock(150)).toBe("02:30");
  });
});
