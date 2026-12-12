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


def _groq_handler(gemini_status=500):
    """Gemini fails; Groq asks for one tool, then answers."""
    groq = [{"choices": [{"message": {"content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "get_data_provenance", "arguments": "{}"}}]}}]},
            {"choices": [{"message": {"content": "Data comes from CelesTrak."}}]}]
    seen = []

    def handler(req: httpx.Request):
        seen.append(req.url.host)
        if req.url.host == "api.groq.com":
            assert req.headers["authorization"] == "Bearer g-key"
            return httpx.Response(200, json=groq.pop(0))
        return httpx.Response(gemini_status, json={"error": {"message": "quota"}})
    return handler, seen


def test_groq_fallback_when_gemini_fails():
    h, seen = _groq_handler()
    ag = L.Lluvia("k", "gemini-test", httpx.MockTransport(h), groq_key="g-key", groq_model="groq-test")
    out = asyncio.run(ag.chat([{"role": "user", "text": "Where does the data come from?"}], Sess(), None))
    assert out["provider"] == "groq" and out["model"] == "groq-test" and "CelesTrak" in out["reply"]
    assert [t["tool"] for t in out["trace"]] == ["get_data_provenance"] and out["trace"][0]["ok"]
    assert "Gemini API error 500" in out["fallback_reason"] and seen[0] == "generativelanguage.googleapis.com"


def test_groq_only_and_status():
    h, seen = _groq_handler()
    ag = L.Lluvia("", "gemini-test", httpx.MockTransport(h), groq_key="g-key", groq_model="groq-test")
    assert ag.status()["available"] and ag.status()["providers"]["groq"]["configured"] and not ag.status()["providers"]["gemini"]["configured"]
    out = asyncio.run(ag.chat([{"role": "user", "text": "provenance?"}], Sess(), None))
    assert out["provider"] == "groq" and set(seen) == {"api.groq.com"}


def test_gemini_failure_without_groq_is_reported():
    h, _ = _groq_handler()
    ag = L.Lluvia("k", "gemini-test", httpx.MockTransport(h))
    with pytest.raises(L.LluviaUnavailable, match="Gemini API error 500"):
        asyncio.run(ag.chat([{"role": "user", "text": "x"}], Sess(), None))


def test_openrouter_after_gemini_and_groq_fail():
    seen = []

    def handler(req: httpx.Request):
        seen.append(req.url.host)
        if req.url.host == "openrouter.ai":
            assert req.headers["authorization"] == "Bearer or-key" and json.loads(req.content)["model"] == "or-test:free"
            return httpx.Response(200, json={"choices": [{"message": {"content": "Answer from OpenRouter."}}]})
        return httpx.Response(429, json={"error": {"message": "rate limited"}})

    ag = L.Lluvia("k", "gemini-test", httpx.MockTransport(handler), groq_key="g-key", groq_model="groq-test",
                  openrouter_key="or-key", openrouter_model="or-test:free")
    assert ag.status()["providers"]["openrouter"] == {"configured": True, "model": "or-test:free", "role": "fallback 2"}
    out = asyncio.run(ag.chat([{"role": "user", "text": "hi"}], Sess(), None))
    assert out["provider"] == "openrouter" and seen == ["generativelanguage.googleapis.com", "api.groq.com", "openrouter.ai"]
    assert "Gemini API error 429" in out["fallback_reason"] and "Groq API error 429" in out["fallback_reason"]


def test_website_guide_tool_covers_every_page_and_the_rule_is_fixed():
    from app.agent.guide import lookup, sections
    from app.agent.tools import run_tool
    titles = " ".join(sections())
    for page in ("Home page", "Pairing", "Simulator screen", "Mission Overview", "Live Monitoring", "CDM Intelligence",
                 "Current Conjunctions", "AI Risk Prediction", "Decision Center", "Orbital Digital Twin", "Risk Analytics",
                 "Event Logs", "System Settings", "LLUVIA", "glossary", "Troubleshooting"):
        assert page in titles, page
    assert "Pairing the laptops (Mission Link)" in lookup("how do I pair the simulator")["sections"]
    assert list(lookup("")["sections"]) == ["What VYOMA is", "Getting started (step by step)"]
    res, ev = run_tool("get_website_guide", {"topic": "digital twin burn"}, None, None)
    assert ev == [] and "Orbital Digital Twin page" in res["result"]["sections"]
    assert "get_website_guide" in L.SYSTEM and "simplest language" in L.SYSTEM


def test_answers_are_plain_text_without_markdown_marks():
    from app.agent.lluvia import plain
    out = plain("### Steps\n1. **Pick** an event, press **Run prediction**.\n* item\n*Remember: simulated.*\nSpeed ($\\Delta v$), `x`, 2 * 3 = 6")
    assert out == "Steps\n1. Pick an event, press Run prediction.\n- item\nRemember: simulated.\nSpeed (Δv), x, 2 * 3 = 6"
