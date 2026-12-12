import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
afterEach(cleanup);
import { MemoryRouter } from "react-router-dom";
import { App } from "../App";
import { MissionProvider, roleForPath } from "../providers/MissionProvider";

class FakeWS { readyState = 0; onopen?: () => void; onclose?: () => void; onmessage?: () => void; send() {} close() {} }
(globalThis as any).WebSocket = FakeWS;

const at = (path: string) =>
  render(<MemoryRouter initialEntries={[path]}><MissionProvider><App /></MissionProvider></MemoryRouter>);

describe("routes", () => {
  it.each([
    ["/", "SIMULATION"],
    ["/simulator", "ORBIS · Space Simulation"],
    ["/ground-station/cdm", "CDM Intelligence"],
    ["/ground-station/settings", "System settings"],
  ])("%s renders", (path, text) => {
    at(path);
    expect(screen.getAllByText(text).length).toBeGreaterThan(0);
  });

  it("maps paths to client roles", () => {
    expect(roleForPath("/simulator")).toBe("simulator");
    expect(roleForPath("/ground-station/logs")).toBe("ground_station");
    expect(roleForPath("/")).toBe("home");
  });

  it("shows genuine disconnected state before server responds", () => {
    at("/ground-station");
    expect(screen.getByText("connecting")).toBeTruthy();
  });
});
