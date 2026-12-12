"""Phase 08 security/reliability: private-network guard, readiness warnings, API input validation."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.core.network import PrivateNetworkOnly, is_private
from app.main import app


@pytest.mark.parametrize("host,ok", [
    ("127.0.0.1", True), ("::1", True), ("192.168.1.100", True), ("10.0.0.5", True), ("172.20.3.4", True),
    ("169.254.10.1", True), ("fd00::1", True), ("::ffff:192.168.0.7", True),
    ("8.8.8.8", False), ("2001:4860:4860::8888", False), ("::ffff:8.8.8.8", False), (None, False), ("not-an-ip", False),
])
def test_private_network_classification(host, ok):
    assert is_private(host) is ok


def _call(mw, scope):
    sent = []

    async def receive():
        return {"type": "http.request"}

    async def send(m):
        sent.append(m)

    asyncio.run(mw(scope, receive, send))
    return sent


def test_public_clients_refused_for_http_and_websocket():
    async def inner(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})

    mw = PrivateNetworkOnly(inner)
    assert _call(mw, {"type": "http", "client": ("8.8.8.8", 1), "path": "/api/ready"})[0]["status"] == 403
    assert _call(mw, {"type": "websocket", "client": ("8.8.8.8", 1), "path": "/ws/x"})[0] == {"type": "websocket.close", "code": 4403}
    assert _call(mw, {"type": "http", "client": ("192.168.1.20", 1), "path": "/api/ready"})[0]["status"] == 200
    assert _call(PrivateNetworkOnly(inner, allow_public=True), {"type": "http", "client": ("8.8.8.8", 1), "path": "/"})[0]["status"] == 200


def test_readiness_reports_token_and_network_and_metrics_are_live():
    with TestClient(app) as c:
        comp = c.get("/api/ready").json()["components"]
        assert comp["operator_token"]["status"] in ("ok", "warning")
        assert comp["network"]["detail"] == "private-network clients only"
        m = c.get("/api/system/metrics").json()
        assert m["rss_mb"] > 0 and m["threads"] > 0


def test_benchmark_store_validates_input():
    with TestClient(app) as c:
        assert c.post("/api/benchmarks", json={"kind": "anything"}).status_code == 422
        assert c.post("/api/benchmarks", json={"kind": "simulator_fps", "pad": "x" * 300_000}).status_code == 422
        assert c.post("/api/predict", json={"event_id": "abc"}).status_code == 422
