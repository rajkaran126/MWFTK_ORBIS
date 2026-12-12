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
    expect(screen.getByText(/Arrives in Phase 06/)).toBeTruthy();
  });

  it("top bar reports genuine connection state", () => {
    at("/ground-station");
    expect(screen.getByText("VYOMA Ground Station")).toBeTruthy();
    expect(screen.getAllByText("connecting").length).toBeGreaterThan(0);
  });

  it("sidebar collapses and remembers it", () => {
    localStorage.removeItem("vyoma.gsNav");
    at("/ground-station");
    fireEvent.click(screen.getByLabelText("Collapse navigation"));
    expect(document.querySelector(".gs")?.classList.contains("is-collapsed")).toBe(true);
    expect(localStorage.getItem("vyoma.gsNav")).toBe("collapsed");
  });

  it("controls are disabled while disconnected", () => {
    at("/ground-station/logs");
    expect((screen.getByRole("button", { name: "Play" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Event logs")).toBeTruthy();
  });
});
