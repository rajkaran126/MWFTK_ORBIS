import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { App } from "../App";
import { MissionProvider } from "../providers/MissionProvider";
import { STATES } from "../pages/Home/experience";

class FakeWS { readyState = 0; send() {} close() {} }
(globalThis as any).WebSocket = FakeWS;
afterEach(cleanup);
beforeEach(() => sessionStorage.setItem("orbis.introSeen", "1"));

function Where() { return <output data-testid="path">{useLocation().pathname}</output>; }
const mount = () => render(<MemoryRouter><MissionProvider><App /><Where /></MissionProvider></MemoryRouter>);

describe("homepage (Mars = Simulation, Earth = Workspace)", () => {
  it("starts on the Simulation feature with its project facts", () => {
    mount();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("SIMULATION");
    expect(screen.getByRole("button", { name: "Travel to Workspace" })).toBeTruthy();
    expect(document.querySelectorAll("#facts .fact")).toHaveLength(4);
    expect(screen.getByText(/Laptop 01/)).toBeTruthy();
    expect(document.querySelector(".planet-item.active")?.textContent).toBe("Simulation");
    expect(document.querySelectorAll(".planet-item")).toHaveLength(2);
  });

  it("uses exactly the Mars and Earth features and chains them both ways", () => {
    expect(Object.keys(STATES)).toEqual(["mars", "earth"]);
    expect(STATES.mars.next).toBe("earth");
    expect(STATES.earth.next).toBe("mars");
    expect(STATES.mars.title).toBe("SIMULATION");
    expect(STATES.earth.title).toBe("WORKSPACE");
  });

  it("skips the intro once seen this session", () => {
    mount();
    expect((document.getElementById("preloader") as HTMLElement).hidden).toBe(true);
  });

  it.each([["Enter Simulation", "/simulator"], ["Workspace", "/ground-station"]])(
    "%s navigates even without canvas/media", async (name, path) => {
      mount();
      fireEvent.click(screen.getByRole("button", { name }));
      await waitFor(() => expect(screen.getByTestId("path").textContent).toBe(path), { timeout: 2500 });
    });

  it("cleans up body classes when leaving the homepage", async () => {
    mount();
    expect(document.body.classList.contains("orbis-home")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Enter Simulation" }));
    await waitFor(() => expect(document.body.classList.contains("orbis-home")).toBe(false), { timeout: 2500 });
  });
});
