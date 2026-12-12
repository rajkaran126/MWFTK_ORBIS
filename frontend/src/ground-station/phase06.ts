// Shared formatting for the Decision Center, Digital Twin and analytics (Phase 06).
import type { CandidateStatus, DecisionOutcome } from "../types/mission";

export const PC_UNAVAILABLE = "Collision probability unavailable — insufficient physical inputs.";

export function fmtPc(v: number | null | undefined): string {
  if (v === null || v === undefined) return "unavailable";
  if (v < 1e-12) return "< 1e-12";
  return v.toExponential(2);
}

export const OUTCOME_LABEL: Record<DecisionOutcome, string> = {
  MANOEUVRE_ASSESSMENT: "Manoeuvre assessment", NO_MANOEUVRE: "No manoeuvre", HUMAN_REVIEW: "Human review",
};
export const OUTCOME_TONE: Record<DecisionOutcome, "bad" | "ok" | "warn"> = {
  MANOEUVRE_ASSESSMENT: "bad", NO_MANOEUVRE: "ok", HUMAN_REVIEW: "warn",
};
export const STATUS_LABEL: Record<CandidateStatus, string> = {
  validated: "Validated (awaiting operator)", rejected_by_validation: "Rejected by validation", approved: "Approved — scheduled",
  executed: "Executed (simulated)", rejected_by_operator: "Rejected by operator", invalidated: "Invalidated (stale)", aborted: "Aborted",
};
export const STATUS_TONE: Record<CandidateStatus, "ok" | "bad" | "warn" | "info"> = {
  validated: "ok", rejected_by_validation: "bad", approved: "info", executed: "info", rejected_by_operator: "warn", invalidated: "warn", aborted: "bad",
};
