import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { LluviaPanel } from "../components/Lluvia";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const json = (body: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

describe("LLUVIA panel", () => {
  it("shows an explicit unavailable state when the server has no Gemini key", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json({ agent: "LLUVIA", available: false, model: null, reason: "ORBIS_GEMINI_API_KEY is not set on the server" })));
    render(<LluviaPanel />);
    fireEvent.click(screen.getByRole("button", { name: "LLUVIA assistant" }));
    await waitFor(() => expect(screen.getByText(/LLUVIA is unavailable/)).toBeTruthy());
    expect((screen.getByPlaceholderText("unavailable") as HTMLInputElement).disabled).toBe(true);
  });

  it("sends the question with the device token and shows the reply with its tool trace", async () => {
    localStorage.setItem("orbis.device.ground_station", "dev-1");
    const f = vi.fn((url: string, init?: RequestInit) => url.endsWith("/status")
      ? json({ agent: "LLUVIA", available: true, model: "gemini-test", reason: null })
      : json({ reply: "COSMOS 1975 is 15.27 km from HST at TCA.", trace: [{ tool: "get_closest_approach", ok: true }], model: "gemini-test", _h: init?.headers }));
    vi.stubGlobal("fetch", f);
    render(<LluviaPanel />);
    fireEvent.click(screen.getByRole("button", { name: "LLUVIA assistant" }));
    await waitFor(() => expect(screen.getByText(/online · gemini-test/)).toBeTruthy());
    fireEvent.change(screen.getByPlaceholderText(/Ask anything/), { target: { value: "closest approach?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    // the answer types in word by word; the tool trace appears once it has finished
    await waitFor(() => expect(screen.getByText(/get_closest_approach/)).toBeTruthy(), { timeout: 3000 });
    expect(screen.getByText(/COSMOS 1975 is 15.27 km from HST at TCA\./)).toBeTruthy();
    const chat = f.mock.calls.find(([u]) => String(u).endsWith("/chat"))!;
    expect((chat[1]!.headers as Record<string, string>)["X-Device-Token"]).toBe("dev-1");
    expect(JSON.parse(String(chat[1]!.body)).messages).toEqual([{ role: "user", text: "closest approach?" }]);
  });
});
