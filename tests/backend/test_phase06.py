"""Phase 06 acceptance: decisions, digital twin isolation, validation, approval, simulated execution."""
import uuid

import pytest

from app.core.config import get_settings
from app.digital_twin.twin import fingerprint
from app.schemas.mission import Command
from app.sessions.manager import MissionSession

TOKEN = get_settings().vyoma_operator_token
GOOD = {"manoeuvre_time_s": 120.0, "delta_v_rtn_m_s": [0.0, 0.6, 0.0]}


def cmd(s, type_, role="ground_station", gen=True, **payload):
    c = Command(type=type_, command_id=uuid.uuid4().hex, session_id=s.session_id,
                generation=s.generation if gen else None, payload=payload)
    return s.handle(c, role)


def session(sid="SYN-A"):
    s = MissionSession("t")
    s.load_scenario(sid)
    return s


def last_candidate(s):
    return list(s.candidates.values())[-1]


@pytest.mark.parametrize("sid,outcome", [("SYN-A", "MANOEUVRE_ASSESSMENT"), ("SYN-B", "NO_MANOEUVRE"), ("SYN-C", "HUMAN_REVIEW")])
def test_three_decision_outcomes(sid, outcome):
    s = session(sid)
    ok, _, _ = cmd(s, "ASSESS_DECISION")
    assert ok and s.decisions[-1]["outcome"] == outcome
    assert "not an execution authorisation" in s.decisions[-1]["authorisation"]


def test_collision_probability_only_with_physical_inputs():
    assert session("SYN-A").conjunction["collision_probability"] > 0
    c = session("SYN-C").conjunction
    assert c["collision_probability"] is None and "insufficient physical inputs" in c["collision_probability_note"]


def test_low_confidence_model_is_advisory_and_disagreement_escalates():
    s = session("SYN-B")
    pred = {"prediction_id": "p1", "event_id": 7, "horizon_days": 2.0, "model_version": "x", "selected_model": "B2",
            "predicted_final_log10_risk": -4.0, "danger_probability_calibrated": 0.9, "flag_dangerous": True,
            "selected_test_pr_auc": 0.30, "n_eligible_cdms": 5, "in_sample": False}
    s.predictions.append(pred)
    s.models_ready = lambda: True
    cmd(s, "ASSESS_DECISION", prediction_id="p1")
    d = s.decisions[-1]
    assert d["outcome"] == "HUMAN_REVIEW" and d["evidence"]["model"]["pairing"].startswith("illustrative")
    s.predictions[-1] = {**pred, "selected_test_pr_auc": 0.05}
    cmd(s, "ASSESS_DECISION", prediction_id="p1")
    assert s.decisions[-1]["outcome"] == "NO_MANOEUVRE"  # low-confidence model cannot override physics


def test_candidate_preview_leaves_active_state_unchanged():
    s = session()
    prim = s.objects["VYM-1"]
    before = (fingerprint(prim), s.trajectories["VYM-1"][:3], dict(s.conjunction))
    ok, _, ev = cmd(s, "SIMULATE_CANDIDATE", **GOOD)
    assert ok and ev[0][0] == "CANDIDATE_VALIDATED"
    assert (fingerprint(prim), s.trajectories["VYM-1"][:3], s.conjunction) == before
    c = last_candidate(s)
    assert c["status"] == "validated" and c["revised"]["miss_km"] > c["original"]["miss_km"]
    for key in ("candidate_id", "initial_state_ref", "manoeuvre_time_s", "delta_v_m_s", "delta_v_rtn_m_s", "reference_frame",
                "original", "revised", "validation", "constraints"):
        assert key in c


def test_invalid_candidates_rejected_and_not_approvable():
    s = session()
    cmd(s, "SIMULATE_CANDIDATE", manoeuvre_time_s=600.0, delta_v_rtn_m_s=[0, 0.1, 0])
    small = last_candidate(s)
    cmd(s, "SIMULATE_CANDIDATE", manoeuvre_time_s=600.0, delta_v_rtn_m_s=[0, 3.0, 0])
    big = last_candidate(s)
    assert small["status"] == big["status"] == "rejected_by_validation"
    assert not next(c for c in small["constraints"] if c["constraint"] == "geometric_separation")["passed"]
    assert not next(c for c in big["constraints"] if c["constraint"] == "delta_v_budget")["passed"]
    ok, ack, _ = cmd(s, "APPROVE_MANOEUVRE", candidate_id=big["candidate_id"], operator_token=TOKEN)
    assert not ok and "only validated" in ack["reason"]


def test_approval_checks_and_single_execution():
    s = session()
    cmd(s, "SIMULATE_CANDIDATE", **GOOD)
    cid = last_candidate(s)["candidate_id"]
    assert not cmd(s, "APPROVE_MANOEUVRE", role="simulator", candidate_id=cid, operator_token=TOKEN)[0]
    assert "operator token" in cmd(s, "APPROVE_MANOEUVRE", candidate_id=cid, operator_token="wrong")[1]["reason"]
    assert "generation" in cmd(s, "APPROVE_MANOEUVRE", gen=False, candidate_id=cid, operator_token=TOKEN)[1]["reason"]
    assert cmd(s, "APPROVE_MANOEUVRE", candidate_id=cid, operator_token=TOKEN)[0]
    assert "already approved" in cmd(s, "APPROVE_MANOEUVRE", candidate_id=cid, operator_token=TOKEN)[1]["reason"]
    s.clock.running = True
    s.clock.time_scale = 100
    fired = s.advance(5.0)  # 500 s of sim time — passes the 120 s burn
    assert [e["kind"] for e in fired].count("MANOEUVRE_EXECUTED") == 1
    assert last_candidate(s)["status"] == "executed" and len(s.manoeuvres) == 1
    rec = s.manoeuvres[0]
    assert abs(rec["miss_after_km"] - rec["predicted_miss_km"]) < 1e-3  # authoritative outcome == twin prediction
    assert abs(rec["executed_sim_time_s"] - 120.0) < 1e-9
    assert not [e for e in s.advance(5.0) if e["kind"] == "MANOEUVRE_EXECUTED"]  # never twice


def test_stale_candidates_after_seek_and_after_execution():
    s = session()
    cmd(s, "SIMULATE_CANDIDATE", **GOOD)
    cid = last_candidate(s)["candidate_id"]
    cmd(s, "SEEK_SIMULATION", sim_time=30.0)
    assert s.candidates[cid]["status"] == "invalidated"
    ok, ack, _ = cmd(s, "APPROVE_MANOEUVRE", candidate_id=cid, operator_token=TOKEN)
    assert not ok
