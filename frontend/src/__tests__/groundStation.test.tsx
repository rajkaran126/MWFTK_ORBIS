import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { App } from "../App";
import { MissionProvider } from "../providers/MissionProvider";

class FakeWS { readyState = 0; send() {} close() {} }
(globalThis as any).WebSocket = FakeWS;
(globalThis as any).fetch = () => Promise.reject(new Error("offline in test"));
afterEach(cleanup);
const at = (p: string) => render(<MemoryRouter initialEntries={[p]}><MissionProvider><App /></MissionProvider></MemoryRouter>);

describe("ground station", () => {
  it("overview shows KPIs, honest empty states and no fabricated values while disconnected", () => {
    at("/ground-station");
    for (const k of ["Tracked objects", "Active conjunctions", "Pending operator reviews", "Model availability"]) expect(screen.getByText(k)).toBeTruthy();
    expect(screen.getAllByText("—").length).toBeGreaterThan(3); // unknown, not invented
    expect(screen.getByText("Prediction history")).toBeTruthy();
    expect(screen.getByText("Decision status")).toBeTruthy();
    expect(screen.getByText(/pair this laptop to see the live state/)).toBeTruthy(); // waiting, not a fake decision
  });

  it("top bar reports genuine connection state", () => {
    at("/ground-station");
    expect(screen.getByText("ORBIS Ground Station")).toBeTruthy();
    expect(screen.getAllByText("connecting").length).toBeGreaterThan(0);
  });

  it("sidebar collapses and remembers it", () => {
    localStorage.removeItem("orbis.gsNav");
    at("/ground-station");
    fireEvent.click(screen.getByLabelText("Collapse navigation"));
    expect(document.querySelector(".gs")?.classList.contains("is-collapsed")).toBe(true);
    expect(localStorage.getItem("orbis.gsNav")).toBe("collapsed");
  });

  it("event logs render and the synthetic clock controls are gone", () => {
    at("/ground-station/logs");
    expect(screen.queryByRole("button", { name: "Play" })).toBeNull();
    expect(screen.getByText("Event logs")).toBeTruthy();
  });
});
