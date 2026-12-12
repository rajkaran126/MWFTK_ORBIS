"""Mission Link (Phase 10 step 2): pairing, exclusive roles, recovery, heartbeat timeout, revision ACKs, status table."""
import time

import pytest
from fastapi.testclient import TestClient

from app.link.manager import LinkError, MissionLink
from app.main import app

TOKEN = "op-secret"


def link_unit():
    return MissionLink(TOKEN, required=True)


def test_pairing_flow_code_is_single_use_and_operator_token_required():
    lk = link_unit()
    with pytest.raises(LinkError):
        lk.claim_ground_station("wrong")
    gs = lk.claim_ground_station(TOKEN)
    with pytest.raises(LinkError):
        lk.new_code("not-a-device")
    code = lk.new_code(gs.token)["code"]
    assert len(code) == 6 and code.isdigit()
    sim = lk.redeem(code)
    assert sim.role == "simulator"
    with pytest.raises(LinkError):
        lk.redeem(code)  # single use
    code = lk.new_code(gs.token)["code"]
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"
    for _ in range(5):
        with pytest.raises(LinkError):
            lk.redeem(wrong)
    with pytest.raises(LinkError):
        lk.redeem(code)  # voided after 5 wrong attempts


def test_exclusive_roles_recovery_and_status_table():
    lk = link_unit()
    gs = lk.claim_ground_station(TOKEN)
    sim = lk.redeem(lk.new_code(gs.token)["code"])
    assert lk.status(0)["state"] == "no_devices"
    with pytest.raises(LinkError) as e:
        lk.admit("c0", "simulator", None)  # unpaired
    assert e.value.code == 4401
    assert lk.admit("c1", "simulator", sim.token) is None
    assert lk.status(0)["state"] == "awaiting_ground_station"
    with pytest.raises(LinkError) as e:
        lk.admit("cX", "ground_station", sim.token)  # token bound to another role
    assert lk.admit("c2", "ground_station", gs.token) is None
    assert lk.status(3)["state"] == "synchronising"  # online but nothing acknowledged
    assert lk.ack("c1", 3) and lk.ack("c2", 3) and not lk.ack("c2", 2)
    assert lk.status(3)["state"] == "synchronised"
    assert lk.status(4)["state"] == "synchronising"  # a newer revision is not yet acknowledged
    # same device reconnects: the old connection is replaced (snapshot recovery)
    assert lk.admit("c3", "simulator", sim.token) == "c1"
    # a newly paired simulator device makes the old token invalid
    sim2 = lk.redeem(lk.new_code(gs.token)["code"])
    with pytest.raises(LinkError):
        lk.admit("c4", "simulator", sim.token)
    lk.leave("c3"); lk.leave("c1")
    assert lk.admit("c5", "simulator", sim2.token) is None
    lk.leave("c5")
    assert lk.status(4)["state"] == "awaiting_simulator"


def test_heartbeat_timeout_detection():
    lk = link_unit()
    gs = lk.claim_ground_station(TOKEN)
    lk.admit("g", "ground_station", gs.token)
    lk.peers["g"].last_seen -= 7.0
    assert lk.timed_out() == ["g"]
    lk.heartbeat("g")
    assert lk.timed_out() == []


def test_websocket_requires_pairing_when_enabled():
    with TestClient(app) as c:
        lk = app.state.link
        lk.required, lk._operator_token = True, TOKEN
        try:
            with c.websocket_connect("/ws/mission/orbis-default?role=simulator") as ws:
                m = ws.receive_json()
                assert m["type"] == "LINK_REFUSED" and m["payload"]["code"] == 4401
            r = c.post("/api/link/claim", json={"operator_token": TOKEN})
            gs = r.json()["device_token"]
            code = c.post("/api/link/code", json={"device_token": gs}).json()["code"]
            sim = c.post("/api/link/pair", json={"code": code}).json()["device_token"]
            assert c.post("/api/link/pair", json={"code": code}).status_code == 403
            with c.websocket_connect("/ws/mission/orbis-default?role=simulator", subprotocols=["orbis", f"device.{sim}"]) as ws:
                snap = ws.receive_json()
                assert snap["type"] == "SESSION_SNAPSHOT" and snap["payload"]["link"]["roles"]["simulator"]["online"]
                ws.send_json({"type": "ACK", "revision": snap["revision"]})
                st = c.get("/api/link/status").json()
                assert st["state"] == "awaiting_ground_station"
        finally:
            lk.required = False
            lk.devices.clear(); lk.holder.clear()
        time.sleep(0)


def test_pairing_code_uses_hashed_verifier_and_5min_ttl():
    lk = link_unit()
    gs = lk.claim_ground_station(TOKEN)
    issued = lk.new_code(gs.token)
    assert issued["expires_in_s"] == 300.0
    assert lk._code_rec is not None
    assert issued["code"] not in lk._code_rec.verifier  # SHA-256 salted verifier, never plaintext
    assert any(e["event_type"] == "CODE_ISSUED" for e in lk.history())


def test_degraded_heartbeat_network_quality_and_metrics():
    lk = link_unit()
    gs = lk.claim_ground_station(TOKEN)
    sim = lk.redeem(lk.new_code(gs.token)["code"])
    lk.admit("g1", "ground_station", gs.token)
    lk.admit("s1", "simulator", sim.token)
    lk.ack("g1", 5, generation=1)
    lk.ack("s1", 5, generation=1)
    lk.heartbeat("g1", rtt_ms=12.4, clock_offset_ms=1.5, applied_revision=5, generation=1)
    lk.heartbeat("s1", rtt_ms=180.0, clock_offset_ms=-3.2, applied_revision=5, generation=1)
    st = lk.status(5, generation=1)
    assert st["all_systems_go"] is True
    assert st["mission_state"] == "FULLY SYNCHRONIZED"
    assert st["roles"]["ground_station"]["network_quality"] == "EXCELLENT"
    assert st["roles"]["simulator"]["network_quality"] == "DEGRADED"
    assert st["roles"]["ground_station"]["rtt_p50_ms"] == 12.4
    assert st["roles"]["ground_station"]["clock_offset_ms"] == 1.5
    # simulate delayed heartbeat (>= 4 s, <= 6 s)
    lk.peers["s1"].last_seen -= 4.5
    assert "s1" in lk.degraded()
    st_deg = lk.status(5, generation=1)
    assert st_deg["roles"]["simulator"]["connection_state"] == "DEGRADED"
    assert st_deg["mission_state"] == "DEGRADED CONNECTION"
    assert st_deg["all_systems_go"] is False
    assert any(e["event_type"] == "HEARTBEAT_DEGRADED" for e in lk.history())
    # simulate timeout (> 6 s)
    lk.peers["s1"].last_seen -= 2.5
    assert "s1" in lk.timed_out()
    lk.leave("s1", reason="timeout")
    assert any(e["event_type"] == "DEVICE_TIMEOUT" for e in lk.history())


def test_mission_scoped_endpoints_and_lluvia_link_tools():
    from app.agent.tools import run_tool
    with TestClient(app) as c:
        lk = app.state.link
        lk.required, lk._operator_token = True, TOKEN
        try:
            gs = c.post("/api/link/claim", json={"operator_token": TOKEN}).json()["device_token"]
            code_res = c.post("/api/missions/orbis-default/pairing-code", json={"device_token": gs})
            assert code_res.status_code == 200 and len(code_res.json()["code"]) == 6
            assert c.get("/api/missions/orbis-default/presence").status_code == 200
            assert c.get("/api/missions/orbis-default/network").status_code == 200
            assert c.get("/api/missions/orbis-default/readiness").status_code == 200
            snap = c.get("/api/missions/orbis-default/snapshot")
            assert snap.status_code == 200 and "link" in snap.json()
            assert c.get("/api/missions/unknown-id/presence").status_code == 404
            assert c.get("/api/link/history").status_code == 200
            # LLUVIA read-only Mission Link tools
            s = app.state.sessions.default
            for tool, args in [
                ("get_device_connection_status", {}),
                ("get_mission_network_status", {}),
                ("get_synchronization_status", {}),
                ("get_device_latency", {}),
                ("get_current_state_revision", {}),
                ("get_presentation_readiness", {}),
                ("get_connection_history", {"limit": 5}),
                ("get_server_health", {}),
            ]:
                out, ev = run_tool(tool, args, s, app.state.live, link=lk)
                assert out["kind"] == "read" and ev == []
        finally:
            lk.required = False
            lk.devices.clear(); lk.holder.clear()
