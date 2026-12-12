"""LLUVIA (Phase 10 step 3): Gemini function-calling loop over the validated tools. Gemini is mocked (no key, no network)."""
import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent import lluvia as L
from app.agent.tools import AGENT_NAME, gemini_function_declarations
from app.main import app


class FakeGemini:
    """Replies with the queued responses; records every request body."""

    def __init__(self, replies):
        self.replies, self.bodies, self.keys = list(replies), [], []

    def handler(self, req: httpx.Request):
        self.bodies.append(json.loads(req.content))
        self.keys.append(req.headers.get("x-goog-api-key"))
        return httpx.Response(200, json=self.replies.pop(0))


def call(name, args):
    return {"candidates": [{"content": {"role": "model", "parts": [{"functionCall": {"name": name, "args": args}}]}}]}


def text(t):
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": t}]}, "finishReason": "STOP"}]}


class Sess:
    session_id = "s"
    operating_mode = "live_monitoring"

    def __init__(self):
        self.logs = []

    def log(self, kind, msg, **_):
        self.logs.append((kind, msg))


def test_agent_name_and_declarations_have_no_manoeuvre_tools():
    assert AGENT_NAME == "LLUVIA"
    names = {d["name"] for d in gemini_function_declarations()}
    assert {"get_closest_approach", "get_nearest_objects", "navigate_workspace"} <= names
    assert not any(w in n for n in names for w in ("manoeuvre", "maneuver", "authoris", "execute", "approve"))


def test_function_calling_loop_runs_tools_and_returns_trace():
    fake = FakeGemini([call("get_data_provenance", {}), call("navigate_workspace", {"page": "live"}), text("Done. Data is from CelesTrak.")])
    ag = L.Lluvia("k-test", "gemini-test", httpx.MockTransport(fake.handler))
    s = Sess()
    out = asyncio.run(ag.chat([{"role": "user", "text": "Where does the data come from? Then open live."}], s, None))
    assert out["reply"].startswith("Done")
    assert [t["tool"] for t in out["trace"]] == ["get_data_provenance", "navigate_workspace"] and all(t["ok"] for t in out["trace"])
    assert out["events"] == [("UI_NAVIGATE", {"page": "live", "source": "agent"})]
    assert fake.keys == ["k-test"] * 3  # key sent as a header, never in the URL
    last = fake.bodies[-1]["contents"]
    assert last[-1]["parts"][0]["functionResponse"]["name"] == "navigate_workspace"
    assert "never state or imply a collision probability" in fake.bodies[0]["systemInstruction"]["parts"][0]["text"]
    assert any(k == "LLUVIA_ACTION" for k, _ in s.logs)


def test_tool_errors_are_returned_to_the_model_not_raised():
    fake = FakeGemini([call("get_estimated_state", {"norad_id": "x"}), call("no_such_tool", {}), text("Could not get that.")])
    ag = L.Lluvia("k", "m", httpx.MockTransport(fake.handler))
    out = asyncio.run(ag.chat([{"role": "user", "text": "state?"}], Sess(), None))
    assert [t["ok"] for t in out["trace"]] == [False, False]
    assert "error" in fake.bodies[1]["contents"][-1]["parts"][0]["functionResponse"]["response"]


def test_unavailable_without_key_and_rate_limit():
    ag = L.Lluvia("", "m")
    assert ag.status()["available"] is False
    with pytest.raises(L.LluviaUnavailable):
        asyncio.run(ag.chat([{"role": "user", "text": "hi"}], Sess(), None))
    ag2 = L.Lluvia("k", "m", httpx.MockTransport(FakeGemini([text("ok")] * 30).handler))
    for _ in range(L.RATE_PER_MIN):
        asyncio.run(ag2.chat([{"role": "user", "text": "hi"}], Sess(), None))
    with pytest.raises(L.LluviaUnavailable):
        asyncio.run(ag2.chat([{"role": "user", "text": "hi"}], Sess(), None))


def test_tool_round_limit():
    fake = FakeGemini([call("get_data_provenance", {})] * 20)
    out = asyncio.run(L.Lluvia("k", "m", httpx.MockTransport(fake.handler)).chat([{"role": "user", "text": "loop"}], Sess(), None))
    assert "too many tool calls" in out["reply"] and len(fake.bodies) <= L.MAX_TOOL_ROUNDS + 1


def test_chat_endpoint_requires_ground_station_when_link_on_and_reports_unavailable():
    with TestClient(app) as c:
        assert c.get("/api/agent/status").json()["agent"] == "LLUVIA"
        r = c.post("/api/agent/chat", json={"messages": [{"role": "user", "text": "hi"}]})
        assert r.status_code == 503  # no key configured in tests
        app.state.link.required = True
        try:
            assert c.post("/api/agent/chat", json={"messages": [{"role": "user", "text": "hi"}]}).status_code == 403
        finally:
            app.state.link.required = False
