"""Phase 07: server-driven presentation state machine (simulated clock, no websocket)."""
import uuid

from app.presentation import director
from app.schemas.mission import Command
from app.sessions.manager import MissionSession

PREP = {"readiness": [], "prediction": None, "prediction_note": "test fallback"}


def cmd(s, type_, role="ground_station", **payload):
    c = Command(type=type_, command_id=uuid.uuid4().hex, session_id=s.session_id, generation=s.generation, payload=payload)
    return s.handle(c, role)


def run(s, seconds, dt=0.1):
    seen = []
    for _ in range(int(round(seconds / dt))):
        s.advance(dt)
        for kind, payload in director.tick(s, dt):
            if kind == "PRESENTATION_STAGE_CHANGED":
                seen.append(payload["presentation"]["state"])
    return seen


def started():
    s = MissionSession("p")
    s.load_scenario("SYN-A")
    director.start(s, PREP)
    return s


def test_full_run_holds_for_the_judge_and_measures_duration():
    s = started()
    p = s.presentation
    assert p["state"] == "INTRO" and s.camera_request["mode"] == "global"
    run(s, 15 + 15 + 20 + 30 + 0.5)
    assert p["state"] == "AWAITING_APPROVAL" and not s.clock.running
    a, b = s.candidates[p["candidate_a"]], s.candidates[p["candidate_b"]]
    assert a["status"] == "rejected_by_validation" and b["status"] == "validated"  # computed, not scripted
    run(s, 30)  # the judge takes their time: nothing advances, nothing auto-approves
    assert p["state"] == "AWAITING_APPROVAL" and b["status"] == "validated"
    assert not cmd(s, "NEXT_PRESENTATION_STAGE")[0]
    assert not cmd(s, "APPROVE_MANOEUVRE", role="simulator", candidate_id=b["candidate_id"], presentation_run_id=p["run_id"])[0]
    assert not cmd(s, "APPROVE_MANOEUVRE", candidate_id=b["candidate_id"], presentation_run_id="other-run")[0]
    ok, _, ev = cmd(s, "APPROVE_MANOEUVRE", candidate_id=b["candidate_id"], presentation_run_id=p["run_id"])
    assert ok and p["state"] == "SIMULATED_EXECUTION" and s.camera_request["mode"] == "execution"
    run(s, 30)
    assert b["status"] == "executed" and len(s.manoeuvres) == 1
    assert p["execution"]["miss_after_km"] > 2.0
    run(s, 30)
    assert p["state"] == "COMPLETE"
    outcomes = {x["scenario_id"]: x["outcome"] for x in p["alternatives"]}
    assert outcomes == {"SYN-B": "NO_MANOEUVRE", "SYN-C": "HUMAN_REVIEW"}
    run(s, 16)
    m = p["measured"]
    assert p["finished"] and m["awaiting_approval_s"] >= 30 and m["active_s"] > 150
    assert [e["state"] for e in p["stage_log"]] == list(director.STAGES[1:])


def test_pause_freezes_stage_and_clock():
    s = started()
    run(s, 3)
    cmd(s, "PAUSE_PRESENTATION")
    t, e = s.clock.sim_time, s.presentation["stage_elapsed_s"]
    run(s, 20)
    assert s.clock.sim_time == t and s.presentation["stage_elapsed_s"] == e and s.presentation["state"] == "INTRO"
    cmd(s, "RESUME_PRESENTATION")
    assert s.clock.running


def test_restart_is_a_fresh_generation_and_research_commands_are_blocked():
    s = started()
    run(s, 81)
    old_gen, b = s.generation, s.presentation["candidate_b"]
    assert not cmd(s, "LOAD_SCENARIO", scenario_id="SYN-B")[0]
    director.start(s, PREP)
    assert s.generation == old_gen + 1 and s.candidates[b]["status"] == "invalidated"
    assert s.presentation["state"] == "INTRO"
    ok, _, _ = cmd(s, "EXIT_PRESENTATION")
    assert ok and not s.presentation["active"] and cmd(s, "LOAD_SCENARIO", scenario_id="SYN-B")[0]
