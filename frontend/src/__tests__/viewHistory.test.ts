import { describe, expect, it } from "vitest";
import { StepStack, type Snapshot } from "../pages/SpaceSimulator/ViewHistory";

const v = (o: Partial<Snapshot> = {}): Snapshot => ({ mode: "global", track: false, practice: false, selected: "", inspect: "", ...o });

describe("Simulator Back history", () => {
  it("records one step per click, even when a click arrives as several updates", () => {
    const s = new StepStack();
    s.observe(v());                                   // starting view
    s.observe(v({ selected: "25544" }));              // click: selection arrives…
    s.observe(v({ selected: "25544", track: true })); // …then tracking, same burst
    s.settle(v({ selected: "25544", track: true }));
    s.observe(v({ selected: "25544", track: true, mode: "conjunction" }));
    s.settle(v({ selected: "25544", track: true, mode: "conjunction" }));
    expect(s.size).toBe(2);
    const now = v({ selected: "25544", track: true, mode: "conjunction" });
    expect(s.pop(now)).toEqual(v({ selected: "25544", track: true }));
    expect(s.pop(v({ selected: "25544", track: true }))).toEqual(v());
    expect(s.pop(v())).toBeNull();
  });

  it("goes from a practice copy back to the live view it came from", () => {
    const s = new StepStack();
    s.observe(v({ selected: "25544" }));
    s.observe(v({ practice: true, selected: "SANDBOX-A" }));
    s.settle(v({ practice: true, selected: "SANDBOX-A" }));
    expect(s.pop(v({ practice: true, selected: "SANDBOX-A" }))).toEqual(v({ selected: "25544" }));
  });

  it("skips practice-copy steps once the practice copy has been left", () => {
    const s = new StepStack();
    s.observe(v());
    s.observe(v({ practice: true, selected: "A" })); s.settle(v({ practice: true, selected: "A" }));
    s.observe(v({ selected: "20580" })); s.settle(v({ selected: "20580" }));
    expect(s.pop(v({ selected: "20580" }))).toEqual(v());
  });
});
