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
