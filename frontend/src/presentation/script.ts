// Presentation script shared by both laptops. Stage progression itself is owned by the server.
import type { MissionState, PresentationStage } from "../types/mission";

export interface StageScript { title: string; window: string; narration: string }

export const STAGE_SCRIPT: Record<PresentationStage, StageScript> = {
  READY: { title: "Ready", window: "", narration: "" },
  INTRO: { title: "System activation", window: "00:00–00:15",
    narration: "Welcome to VYOMA. These two systems represent the simulated space environment and its ground control station. Both are connected to a single server, sharing the same authoritative orbital state." },
  CONJUNCTION: { title: "Potential conjunction", window: "00:15–00:30",
    narration: "A potential conjunction has been identified. The projected trajectories bring these two objects into close proximity, requiring further assessment of the available risk information." },
  PREDICTION: { title: "Hybrid AI risk prediction", window: "00:30–00:50",
    narration: "VYOMA analyses historical conjunction messages available at least forty-eight hours before closest approach. The validated prediction model generates an early risk estimate and an explainable recommendation for the operator." },
  CANDIDATE_VALIDATION: { title: "Orbital digital twin validation", window: "00:50–01:20",
    narration: "Before taking action, VYOMA evaluates hypothetical trajectory changes using its physics-based orbital digital twin. Unsuitable candidates are rejected, while candidates satisfying the represented simulation constraints proceed to operator review." },
  AWAITING_APPROVAL: { title: "Judge-controlled manoeuvre", window: "01:20–01:50",
    narration: "I would now like you to authorise the simulated manoeuvre from the ground station. Notice how the other laptop receives the action through our shared server and visualises its simulated consequences in space." },
  SIMULATED_EXECUTION: { title: "Simulated execution", window: "01:20–01:50",
    narration: "The approval travelled through the shared server: the burn is applied to the authoritative orbital state at its scheduled time, and both laptops show the same revised trajectory." },
  RESULTS: { title: "Results", window: "01:50–02:00", narration: "Here are the numerical before-and-after results of the simulated manoeuvre." },
  ALTERNATIVE_SCENARIOS: { title: "Not every conjunction needs action", window: "02:00–02:15",
    narration: "VYOMA does not recommend intervention for every conjunction. Low-risk events continue monitoring, while uncertain events are escalated for human assessment. Every recommendation and simulated outcome is recorded." },
  COMPLETE: { title: "Predict. Decide. Validate.", window: "02:15–02:30",
    narration: "VYOMA connects predictive intelligence, explainable decision-making and physics-based orbital simulation through one synchronised mission-control ecosystem. Predict the risk. Support the decision. Validate the response." },
};

export const STAGE_ORDER: PresentationStage[] = ["INTRO", "CONJUNCTION", "PREDICTION", "CANDIDATE_VALIDATION", "AWAITING_APPROVAL",
  "SIMULATED_EXECUTION", "RESULTS", "ALTERNATIVE_SCENARIOS", "COMPLETE"];

/** Seconds into the current stage: server value at its last broadcast plus local time since (when running). */
export function stageElapsed(m: MissionState, now = performance.now()): number {
  const p = m.session?.presentation;
  if (!p?.active) return 0;
  const base = p.stage_elapsed_s ?? 0;
  return p.paused || p.finished || m.presentationAt == null ? base : base + (now - m.presentationAt) / 1000;
}

export function fmtClock(s: number): string {
  const v = Math.max(0, Math.floor(s));
  return `${String(Math.floor(v / 60)).padStart(2, "0")}:${String(v % 60).padStart(2, "0")}`;
}
