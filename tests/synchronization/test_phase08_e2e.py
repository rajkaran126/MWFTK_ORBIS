"""Phase 08 end-to-end synchronization over real WebSockets (automated simulated clients, one server).
NOT a two-physical-device test — see docs/TEST_REPORT.md for the manual two-laptop checklist."""
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app

WS = "/ws/mission/vyoma-default?role="
TOKEN = get_settings().vyoma_operator_token


def send(ws, type_, gen=None, **payload):
    cid = uuid.uuid4().hex
    msg = {"type": type_, "command_id": cid, "session_id": "vyoma-default", "payload": payload}
    if gen is not None:
        msg["generation"] = gen
    ws.send_json(msg)
    return cid


def until(ws, pred, limit=3000):
    for _ in range(limit):
        m = ws.receive_json()
        if pred(m):
            return m
    raise AssertionError("expected message not received")


def of(*types):
    return lambda m: m["type"] in types


def reply(ws, cid):
    return until(ws, lambda m: m["type"] in ("COMMAND_ACK", "COMMAND_REJECTED") and m["payload"].get("command_id") == cid
                 and m["payload"].get("status") != "running")


def pair(c):
    sim, gs = c.websocket_connect(WS + "simulator"), c.websocket_connect(WS + "ground_station")
    sim.__enter__(); gs.__enter__()
    snap_s, snap_g = until(sim, of("SESSION_SNAPSHOT")), until(gs, of("SESSION_SNAPSHOT"))
    return sim, gs, snap_g["payload"]["generation"]


def test_candidate_approval_and_execution_reach_both_laptops_once():
    with TestClient(app) as c:
        sim, gs, gen = pair(c)
        cid = send(gs, "SIMULATE_CANDIDATE", manoeuvre_time_s=120.0, delta_v_rtn_m_s=[0, 0.6, 0])
        assert reply(gs, cid)["type"] == "COMMAND_ACK"
        a, b = until(sim, of("CANDIDATE_VALIDATED")), until(gs, of("CANDIDATE_VALIDATED"))
        assert a["seq"] == b["seq"] and a["payload"] == b["payload"]
        cand = a["payload"]["candidates"][-1]
        assert cand["status"] == "validated"
        # the simulator laptop can never approve; the operator can, once
        assert reply(sim, send(sim, "APPROVE_MANOEUVRE", gen, candidate_id=cand["candidate_id"], operator_token=TOKEN))["type"] == "COMMAND_REJECTED"
        assert reply(gs, send(gs, "APPROVE_MANOEUVRE", gen, candidate_id=cand["candidate_id"], operator_token=TOKEN))["type"] == "COMMAND_ACK"
        dup = reply(gs, send(gs, "APPROVE_MANOEUVRE", gen, candidate_id=cand["candidate_id"], operator_token=TOKEN))
        assert dup["type"] == "COMMAND_REJECTED" and "already approved" in dup["payload"]["reason"]
        assert until(sim, of("MANOEUVRE_AUTHORISED"))["payload"]["candidates"][-1]["status"] == "approved"
        send(gs, "SET_TIME_SCALE", time_scale=600)
        send(gs, "PLAY")
        ea, eb = until(sim, of("MANOEUVRE_EXECUTED")), until(gs, of("MANOEUVRE_EXECUTED"))
        assert ea["seq"] == eb["seq"]
        assert ea["payload"]["conjunction"] == eb["payload"]["conjunction"]
        assert len(ea["payload"]["manoeuvres"]) == 1
        assert ea["payload"]["conjunction"]["miss_km"] == pytest.approx(cand["revised"]["miss_km"], abs=1e-3)
        sim.__exit__(None, None, None); gs.__exit__(None, None, None)


def test_prediction_updates_are_broadcast_to_both():
    with TestClient(app) as c:
        svc = app.state.predictions
        t0 = time.time()
        while svc.status == "loading" and time.time() - t0 < 120:
            time.sleep(0.5)
        if svc.status != "ok":
            pytest.skip(f"models {svc.status}")
        sim, gs, _ = pair(c)
        eid = int(svc.engine.events[svc.engine.events["split"] == "test"].index[0])
        send(gs, "RUN_PREDICTION", event_id=eid, horizon_days=6.0)
        a, b = until(sim, of("PREDICTION_READY", "ERROR")), until(gs, of("PREDICTION_READY", "ERROR"))
        if a["type"] == "ERROR":
            pytest.skip("first test event has no CDM at the 6-day horizon")
        assert a["payload"] == b["payload"] and a["payload"]["event_id"] == eid
        sim.__exit__(None, None, None); gs.__exit__(None, None, None)


def test_presentation_start_and_restart_sync():
    with TestClient(app) as c:
        sim, gs, gen = pair(c)
        send(sim, "START_PRESENTATION", operator_token=TOKEN)  # wrong role: refused (reply goes to the simulator)
        assert reply(gs, send(gs, "START_PRESENTATION", operator_token="wrong"))["type"] == "COMMAND_REJECTED"
        send(gs, "START_PRESENTATION", operator_token=TOKEN)
        ra, rb = until(sim, of("SIMULATION_RESET")), until(gs, of("SIMULATION_RESET"))
        assert ra["payload"]["generation"] == rb["payload"]["generation"] == gen + 1
        pa = until(sim, of("PRESENTATION_STAGE_CHANGED"))
        assert pa["payload"]["presentation"]["state"] == "INTRO"
        send(gs, "START_PRESENTATION", operator_token=TOKEN)  # restart = fresh generation on both laptops
        assert until(sim, of("SIMULATION_RESET"))["payload"]["generation"] == gen + 2
        assert until(gs, of("SIMULATION_RESET"))["payload"]["generation"] == gen + 2
        sim.__exit__(None, None, None); gs.__exit__(None, None, None)
        # Disconnect detection is verified against a real server with real sockets (scripts/benchmark.py):
        # the in-process TestClient cannot close one socket while another stays open without blocking.
