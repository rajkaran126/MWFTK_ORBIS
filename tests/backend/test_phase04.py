import uuid

from fastapi.testclient import TestClient

from app.main import app

WS = "/ws/mission/orbis-default?role="


def send(ws, t, **kw):
    cid = uuid.uuid4().hex
    ws.send_json({"type": t, "command_id": cid, "session_id": "orbis-default", **kw})
    return cid


def until(ws, *types, limit=400):
    for _ in range(limit):
        m = ws.receive_json()
        if m["type"] in types:
            return m
    raise AssertionError(types)


def test_range_profile_matches_refined_tca():
    with TestClient(app) as c, c.websocket_connect(WS + "observer") as ws:
        conj = until(ws, "SESSION_SNAPSHOT")["payload"]["conjunction"]
        prof = conj["range_profile"]
        assert len(prof) == 241 and prof[0][0] == 0.0
        assert min(r for _, r in prof) >= conj["miss_km"] - 1e-6  # refined minimum is never above the sampled one


def test_camera_request_is_operator_only_and_broadcast():
    with TestClient(app) as c, c.websocket_connect(WS + "simulator") as sim, c.websocket_connect(WS + "ground_station") as gs:
        until(sim, "SESSION_SNAPSHOT"); until(gs, "SESSION_SNAPSHOT")
        send(sim, "REQUEST_CAMERA", payload={"mode": "follow"})
        assert until(sim, "COMMAND_REJECTED")["payload"]["reason"].endswith("operator role")
        send(gs, "REQUEST_CAMERA", payload={"mode": "warp"})
        assert "mode must be one of" in until(gs, "COMMAND_REJECTED")["payload"]["reason"]
        send(gs, "REQUEST_CAMERA", payload={"mode": "conjunction"})
        assert until(sim, "CAMERA_REQUESTED")["payload"]["mode"] == "conjunction"


def test_events_are_pushed_live_and_queryable():
    with TestClient(app) as c, c.websocket_connect(WS + "ground_station") as gs:
        until(gs, "SESSION_SNAPSHOT")
        send(gs, "SET_TIME_SCALE", payload={"time_scale": 60})
        logged = until(gs, "EVENT_LOGGED")["payload"]["events"]
        assert any(e["kind"] == "SET_TIME_SCALE" for e in logged)
        ids = [e["event_id"] for e in logged]
        assert ids == sorted(ids)
        body = c.get("/api/sessions/orbis-default/events", params={"kind": "SET_TIME_SCALE"}).json()
        assert body["total"] >= 1 and all(e["kind"] == "SET_TIME_SCALE" for e in body["events"])
        assert c.get("/api/sessions/ghost/events").status_code == 404
