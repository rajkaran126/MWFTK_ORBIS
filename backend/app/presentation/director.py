"""150-second presentation mode: ONE server-side state machine that both laptops follow.

The server owns the stage, its timer and the camera cues; clients never advance stages on their own timers.
Every number shown is produced by the normal engines (session physics, digital twin, prediction service):
there is no separate "fake" presentation path. Judge approval is mandatory: the AWAITING_APPROVAL stage
holds indefinitely (clock paused) until an authorised approval arrives, and it cannot be skipped.
"""
from __future__ import annotations

import time
import uuid

STAGES = ("READY", "INTRO", "CONJUNCTION", "PREDICTION", "CANDIDATE_VALIDATION", "AWAITING_APPROVAL",
          "SIMULATED_EXECUTION", "RESULTS", "ALTERNATIVE_SCENARIOS", "COMPLETE")
# Target stage lengths (s) from the 150-s script. None = event-driven (held until something happens).
DURATION = {"INTRO": 15, "CONJUNCTION": 15, "PREDICTION": 20, "CANDIDATE_VALIDATION": 30, "AWAITING_APPROVAL": None,
            "SIMULATED_EXECUTION": None, "RESULTS": 10, "ALTERNATIVE_SCENARIOS": 15, "COMPLETE": 15}
TARGET_TOTAL_S = 150
EXECUTION_DWELL_S = 6.0  # time spent on the execution view after the burn has been applied
# Simulator camera cues: (seconds into stage, camera mode). Sent as ordinary REQUEST_CAMERA-style requests.
CUES = {"INTRO": [(0, "global"), (6, "follow")], "CONJUNCTION": [(0, "conjunction")],
        "CANDIDATE_VALIDATION": [(0, "comparison")], "SIMULATED_EXECUTION": [(0, "execution")],
        "RESULTS": [(0, "follow")], "ALTERNATIVE_SCENARIOS": [(0, "network")], "COMPLETE": [(0, "cinematic")]}
DEMO_HORIZON_DAYS = 2.0  # the 48-hour information gate
CANDIDATE_A_DV = (0.0, 0.1, 0.0)  # in-track, m/s — expected to fail separation (verified numerically, not assumed)
CANDIDATE_B_TRIALS = ((0.0, 0.6, 0.0), (0.0, 0.8, 0.0), (0.0, 1.0, 0.0))
BURN_LEAD_S = 100.0  # burn time = sim time at candidate stage + lead (covers the 30-s stage at 1x plus margin)


def idle() -> dict:
    return {"active": False, "state": "READY", "run_id": None, "paused": False, "finished": False}


def _cam(s, mode: str) -> tuple[str, dict]:
    s.camera_request = {"mode": mode, "command_id": f"pres-{uuid.uuid4().hex[:10]}", "sim_time": s.clock.sim_time,
                        "source": "presentation"}
    return ("CAMERA_REQUESTED", s.camera_request)


def public(p: dict) -> dict:
    return {k: v for k, v in p.items() if not k.startswith("_")}


def start(s, prepared: dict) -> list[tuple[str, dict]]:
    """Fresh generation of Scenario A (invalidates every old candidate/approval), then INTRO."""
    s.operating_mode = "simulation"  # the presentation is a synthetic-scenario demonstration
    s.load_scenario("SYN-A")
    s.generation += 1
    s.revision += 1
    s.decisions[-1]["generation"] = s.generation
    s.clock.time_scale, s.clock.running = 1, True  # normal simulated orbital operation
    now = time.time()
    s.presentation = {
        "active": True, "run_id": uuid.uuid4().hex[:8], "state": "INTRO", "paused": False, "finished": False,
        "started_at": now, "stage_elapsed_s": 0.0, "active_elapsed_s": 0.0, "stage_log": [],
        "target_total_s": TARGET_TOTAL_S, "durations": DURATION, "readiness": prepared["readiness"],
        "prediction": prepared.get("prediction"), "prediction_note": prepared.get("prediction_note"),
        "candidate_a": None, "candidate_b": None, "alternatives": None, "execution": None, "measured": None,
        "_cues_done": set(), "_clock_was_running": True, "_exec_seen_at": None,
    }
    s.log("PRESENTATION_STARTED", f"Presentation run {s.presentation['run_id']} started (fresh generation {s.generation})")
    return [("SIMULATION_RESET", s.snapshot()), *_enter(s, "INTRO")]


def _enter(s, state: str) -> list[tuple[str, dict]]:
    p = s.presentation
    p["state"], p["stage_elapsed_s"], p["_cues_done"] = state, 0.0, set()
    p["stage_log"].append({"state": state, "at_active_s": round(p["active_elapsed_s"], 2),
                           "at_wall_s": round(time.time() - p["started_at"], 2)})
    out: list[tuple[str, dict]] = []
    if state == "CONJUNCTION":
        s._log_conjunction()
    elif state == "PREDICTION":
        pred = p.get("prediction")
        if pred and not any(x["prediction_id"] == pred["prediction_id"] for x in s.predictions):
            s.predictions.append(pred)
            del s.predictions[:-20]
            s.log("PREDICTION_GENERATED", f"Historical CDM event {pred['event_id']} @ {pred['horizon_days']:g} d: "
                  f"{pred['model_version']} predicts final log10 risk {pred['predicted_final_log10_risk']:.2f}, "
                  f"P(dangerous)={pred['danger_probability_calibrated']:.2f}", prediction_id=pred["prediction_id"])
            out.append(("PREDICTION_READY", pred))
        d = s._decide(pred)
        s.log("DECISION_UPDATED", f"Decision {d['outcome'].replace('_', ' ')}"
              + (f" (illustrative link: CDM event {pred['event_id']})" if pred else " (fallback: physical screening only)"),
              decision_id=d["decision_id"])
        out.append(("DECISION_UPDATED", s.decision_state()))
    elif state == "CANDIDATE_VALIDATION":
        burn = round(s.clock.sim_time + BURN_LEAD_S)
        a = s._simulate(burn, CANDIDATE_A_DV)
        p["candidate_a"] = a["candidate_id"]
        for dv in CANDIDATE_B_TRIALS:  # the first trial that passes every represented check (all computed)
            b = s._simulate(burn, dv)
            if b["status"] == "validated":
                p["candidate_b"] = b["candidate_id"]
                break
        out.append(("CANDIDATE_VALIDATED", s.decision_state()))
    elif state == "AWAITING_APPROVAL":
        p["_clock_was_running"] = s.clock.running
        s.clock.running = False  # hold: the burn time must not pass while the judge decides
        out.append(("CLOCK_UPDATE", {"clock": s.clock.to_dict()}))
    elif state == "SIMULATED_EXECUTION":
        s.clock.time_scale, s.clock.running = 10, True
        out.append(("CLOCK_UPDATE", {"clock": s.clock.to_dict()}))
    elif state == "ALTERNATIVE_SCENARIOS":
        p["alternatives"] = alternatives()
    elif state == "COMPLETE":
        pass
    s.revision += 1
    s.log("PRESENTATION_STAGE", f"Presentation stage: {state.replace('_', ' ').title()}")
    out.append(("PRESENTATION_STAGE_CHANGED", {"presentation": public(p)}))
    out.extend(_cues(s))
    return out


def _cues(s) -> list[tuple[str, dict]]:
    p = s.presentation
    out = []
    for i, (t, mode) in enumerate(CUES.get(p["state"], [])):
        if i not in p["_cues_done"] and p["stage_elapsed_s"] >= t:
            p["_cues_done"].add(i)
            out.append(_cam(s, mode))
    return out


def alternatives() -> list[dict]:
    """Decisions for the low-risk and uncertain scenarios, computed on independent sessions (the active one is untouched)."""
    from app.sessions.manager import MissionSession
    res = []
    for sid in ("SYN-B", "SYN-C"):
        t = MissionSession(f"alt-{sid}")
        t.load_scenario(sid)
        d, c = t.decisions[-1], t.conjunction
        res.append({"scenario_id": sid, "name": t.scenario.name, "outcome": d["outcome"], "miss_km": c["miss_km"],
                    "tca_s": c["tca_s"], "collision_probability": c["collision_probability"],
                    "collision_probability_note": c["collision_probability_note"],
                    "reasons": [r for r in d["reasons"] if r["status"] in ("pass", "fail", "escalate")]})
    return res


def tick(s, dt: float) -> list[tuple[str, dict]]:
    p = s.presentation
    if not p.get("active") or p.get("paused") or p.get("finished"):
        return []  # finished: the measured duration and the stage timer are frozen
    p["stage_elapsed_s"] += dt
    p["active_elapsed_s"] += dt
    out = _cues(s)
    st = p["state"]
    if st == "SIMULATED_EXECUTION":
        b = s.candidates.get(p["candidate_b"] or "")
        if b and b["status"] == "executed" and p["_exec_seen_at"] is None:
            p["_exec_seen_at"] = p["stage_elapsed_s"]
            p["execution"] = s.manoeuvres[-1] if s.manoeuvres else None
            out.append(("PRESENTATION_STAGE_CHANGED", {"presentation": public(p)}))
        if p["_exec_seen_at"] is not None and p["stage_elapsed_s"] - p["_exec_seen_at"] >= EXECUTION_DWELL_S:
            out += _enter(s, "RESULTS")
        return out
    dur = DURATION.get(st)
    if st == "COMPLETE":
        if not p["finished"] and p["stage_elapsed_s"] >= dur:
            p["finished"] = True
            p["measured"] = {"active_s": round(p["active_elapsed_s"], 2), "wall_s": round(time.time() - p["started_at"], 2),
                             "awaiting_approval_s": _stage_len(p, "AWAITING_APPROVAL"), "target_s": TARGET_TOTAL_S}
            s.log("PRESENTATION_COMPLETE", f"Presentation finished: {p['measured']['active_s']:.1f} s active "
                  f"({p['measured']['wall_s']:.1f} s wall incl. pauses; {p['measured']['awaiting_approval_s']:.1f} s awaiting the judge)")
            out.append(("PRESENTATION_STAGE_CHANGED", {"presentation": public(p)}))
        return out
    if dur is not None and p["stage_elapsed_s"] >= dur:
        out += _enter(s, STAGES[STAGES.index(st) + 1])
    return out


def _stage_len(p: dict, state: str) -> float:
    log = p["stage_log"]
    for i, e in enumerate(log):
        if e["state"] == state:
            end = log[i + 1]["at_active_s"] if i + 1 < len(log) else p["active_elapsed_s"]
            return round(end - e["at_active_s"], 2)
    return 0.0


def on_approved(s, cid: str) -> list[tuple[str, dict]]:
    p = s.presentation
    if p.get("active") and p["state"] == "AWAITING_APPROVAL" and cid == p.get("candidate_b"):
        return _enter(s, "SIMULATED_EXECUTION")
    return []


def command(s, kind: str) -> list[tuple[str, dict]]:
    """PAUSE / RESUME / NEXT / EXIT. Raises ValueError with an operator-readable reason."""
    p = s.presentation
    if not p.get("active"):
        raise ValueError("no presentation is running")
    if kind == "PAUSE_PRESENTATION":
        if p["paused"]:
            raise ValueError("presentation already paused")
        p["paused"], p["_clock_was_running"] = True, s.clock.running
        s.clock.running = False
    elif kind == "RESUME_PRESENTATION":
        if not p["paused"]:
            raise ValueError("presentation is not paused")
        p["paused"] = False
        s.clock.running = p["_clock_was_running"] and p["state"] != "AWAITING_APPROVAL"
    elif kind == "NEXT_PRESENTATION_STAGE":
        st = p["state"]
        if st == "AWAITING_APPROVAL" and p.get("candidate_b"):
            raise ValueError("judge authorisation is mandatory — this stage cannot be skipped")
        if st == "SIMULATED_EXECUTION" and p["_exec_seen_at"] is None:
            raise ValueError("waiting for the scheduled simulated burn to execute")
        if st == "COMPLETE":
            raise ValueError("presentation is complete — restart or exit")
        nxt = "RESULTS" if st == "AWAITING_APPROVAL" else STAGES[STAGES.index(st) + 1]
        return _enter(s, nxt)
    elif kind == "EXIT_PRESENTATION":
        s.presentation = idle()
        s.clock.running = False
        s.log("PRESENTATION_EXITED", "Returned to Research Mode")
        s.revision += 1
        return [("PRESENTATION_STAGE_CHANGED", {"presentation": public(s.presentation)}),
                ("CLOCK_UPDATE", {"clock": s.clock.to_dict()})]
    s.revision += 1
    s.log(kind, kind.replace("_", " ").title())
    return [("PRESENTATION_STAGE_CHANGED", {"presentation": public(p)}), ("CLOCK_UPDATE", {"clock": s.clock.to_dict()})]
