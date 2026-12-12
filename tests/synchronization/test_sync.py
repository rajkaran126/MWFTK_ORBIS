"""Automated simulated-client synchronization tests (two WebSocket clients, one server).
These are NOT two-physical-laptop tests; those are recorded separately in docs/TEST_REPORT.md."""
import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.sessions.manager import MissionSession, ScheduledAction

WS = "/ws/mission/orbis-default?role="


def cmd(ws, type_, **kw):
    cid = kw.pop("command_id", uuid.uuid4().hex)
    ws.send_json({"type": type_, "command_id": cid, "session_id": "orbis-default", **kw})
    return cid


def until(ws, *types, limit=400):
    for _ in range(limit):
        m = ws.receive_json()
        if m["type"] in types:
            return m
    raise AssertionError(f"no {types}")


def reply(ws, cid):
    for _ in range(400):
        m = ws.receive_json()
        if m["type"] in ("COMMAND_ACK", "COMMAND_REJECTED") and m["payload"].get("command_id") == cid:
            return m
    raise AssertionError("no reply")


def test_two_clients_receive_identical_state_samples():
    with TestClient(app) as c, c.websocket_connect(WS + "simulator") as sim, c.websocket_connect(WS + "ground_station") as gs:
        s1, s2 = until(sim, "SESSION_SNAPSHOT"), until(gs, "SESSION_SNAPSHOT")
        assert s1["payload"]["scenario"]["scenario_id"] == s2["payload"]["scenario"]["scenario_id"]
        a = {m["seq"]: m for m in (until(sim, "STATE_UPDATE") for _ in range(5))}
        b = {m["seq"]: m for m in (until(gs, "STATE_UPDATE") for _ in range(5))}
        common = set(a) & set(b)
        assert common, "both clients must see the same broadcasts"
        for seq in common:
            assert a[seq]["payload"] == b[seq]["payload"]


def test_operator_role_required_and_pause_play_sync():
    with TestClient(app) as c, c.websocket_connect(WS + "simulator") as sim, c.websocket_connect(WS + "ground_station") as gs:
        until(sim, "SESSION_SNAPSHOT"); until(gs, "SESSION_SNAPSHOT")
        r = reply(sim, cmd(sim, "PLAY"))
        assert r["type"] == "COMMAND_REJECTED" and "operator" in r["payload"]["reason"]
        assert reply(gs, cmd(gs, "PLAY"))["type"] == "COMMAND_ACK"
        assert until(sim, "CLOCK_UPDATE")["payload"]["clock"]["running"] is True
        assert reply(gs, cmd(gs, "PAUSE"))["type"] == "COMMAND_ACK"
        assert until(sim, "CLOCK_UPDATE")["payload"]["clock"]["running"] is False


def test_time_scale_drives_physics():
    with TestClient(app) as c, c.websocket_connect(WS + "ground_station") as gs:
        until(gs, "SESSION_SNAPSHOT")
        assert reply(gs, cmd(gs, "SET_TIME_SCALE", payload={"time_scale": 7}))["type"] == "COMMAND_REJECTED"
        assert reply(gs, cmd(gs, "SET_TIME_SCALE", payload={"time_scale": 600}))["type"] == "COMMAND_ACK"
        cmd(gs, "PLAY")
        a = until(gs, "STATE_UPDATE")
        for _ in range(5):
            b = until(gs, "STATE_UPDATE")
        rate = (b["payload"]["clock"]["sim_time"] - a["payload"]["clock"]["sim_time"]) / (b["server_time"] - a["server_time"])
        assert 500 < rate < 700  # physics advances ~600 s per wall second (tick jitter allowed)
        rp0, rp1 = a["payload"]["objects"][0]["r_km"], b["payload"]["objects"][0]["r_km"]
        assert rp0 != rp1  # the orbital state itself moved


def test_duplicate_command_is_idempotent():
    with TestClient(app) as c, c.websocket_connect(WS + "ground_station") as gs:
        until(gs, "SESSION_SNAPSHOT")
        first = reply(gs, cmd(gs, "RESET_SCENARIO", command_id="dup-command-0001"))
        again = reply(gs, cmd(gs, "RESET_SCENARIO", command_id="dup-command-0001"))
        assert first["type"] == again["type"] == "COMMAND_ACK"
        assert again["payload"]["duplicate"] is True
        assert again["payload"]["generation"] == first["payload"]["generation"]  # not applied twice


def test_stale_generation_rejected_and_scenario_change_broadcast():
    with TestClient(app) as c, c.websocket_connect(WS + "simulator") as sim, c.websocket_connect(WS + "ground_station") as gs:
        gen = until(gs, "SESSION_SNAPSHOT")["generation"]; until(sim, "SESSION_SNAPSHOT")
        assert reply(gs, cmd(gs, "LOAD_SCENARIO", payload={"scenario_id": "SYN-B"}))["type"] == "COMMAND_ACK"
        ev = until(sim, "SCENARIO_CHANGED")
        assert ev["payload"]["scenario"]["scenario_id"] == "SYN-B" and ev["generation"] == gen + 1
        r = reply(gs, cmd(gs, "PLAY", generation=gen))
        assert r["type"] == "COMMAND_REJECTED" and "stale generation" in r["payload"]["reason"]


def test_refresh_reconnects_to_same_mission_state():
    with TestClient(app) as c:
        with c.websocket_connect(WS + "ground_station") as gs:
            until(gs, "SESSION_SNAPSHOT")
            reply(gs, cmd(gs, "LOAD_SCENARIO", payload={"scenario_id": "SYN-C"}))
            reply(gs, cmd(gs, "SEEK_SIMULATION", payload={"sim_time": 1200}))
        with c.websocket_connect(WS + "ground_station") as again:  # "browser refresh"
            snap = until(again, "SESSION_SNAPSHOT")["payload"]
            assert snap["scenario"]["scenario_id"] == "SYN-C"
            assert abs(snap["clock"]["sim_time"] - 1200) < 1e-9


def test_seq_strictly_increasing():
    with TestClient(app) as c, c.websocket_connect(WS + "simulator") as sim:
        seqs = [sim.receive_json()["seq"] for _ in range(15)]
        assert all(b > a for a, b in zip(seqs, seqs[1:]))


def test_scheduled_actions_not_skipped_at_3600x():
    s = MissionSession("t")
    s.load_scenario("SYN-A")
    s.clock.time_scale, s.clock.running = 3600, True
    seen = []
    s.schedule.append(ScheduledAction(100.0, "burn", lambda ses: seen.append(ses.clock.sim_time) or {"kind": "X"}))
    s.advance(1.0)  # jumps 3600 s in one tick
    assert seen == [100.0] and s.clock.sim_time == 3600.0
