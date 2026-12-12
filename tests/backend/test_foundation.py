

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def client():
    return TestClient(app)


def test_health():
    with client() as c:
        r = c.get("/api/health")
        assert r.status_code == 200 and r.json()["status"] == "ok"


def test_ready_reports_components():
    with client() as c:
        body = c.get("/api/ready").json()
        assert {"api", "database", "session_manager"} <= set(body["components"])
        assert body["components"]["models"]["status"] in {"loading", "ok", "unavailable"}


def test_default_session():
    with client() as c:
        assert c.get("/api/sessions/current").json()["session_id"] == "orbis-default"
        assert c.get("/api/sessions/nope").status_code == 404


def test_ws_two_clients_share_session():
    with client() as c:
        with c.websocket_connect("/ws/mission/orbis-default?role=simulator") as a:
            snap_a = a.receive_json()
            assert snap_a["type"] == "SESSION_SNAPSHOT"
            with c.websocket_connect("/ws/mission/orbis-default?role=ground_station") as b:
                snap_b = b.receive_json()
                assert snap_b["session_id"] == snap_a["session_id"]
                # presence (and Mission Link status) messages arrive in order; wait for the one after B joined
                while not ((pres := a.receive_json())["type"] == "CLIENT_PRESENCE" and pres["payload"].get("ground_station")):
                    pass
                assert pres["payload"] == {"simulator": 1, "ground_station": 1}
                b.send_json({"type": "HEARTBEAT", "client_ts": 1})
                while (m := b.receive_json())["type"] != "HEARTBEAT":
                    pass
                assert m["payload"]["client_ts"] == 1


def test_ws_unknown_session_rejected():
    with client() as c:
        with c.websocket_connect("/ws/mission/ghost") as ws:
            assert ws.receive_json()["type"] == "ERROR"
