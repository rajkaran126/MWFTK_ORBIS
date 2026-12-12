"""LLUVIA: VYOMA's conversational agent (Phase 10 step 3). Gemini function calling over the validated tool layer,
with Groq (OpenAI-compatible chat completions, same tools and rules) as the fallback when Gemini fails or has no key.

Rules enforced here, not left to the model:
  * API keys stay on the server (VYOMA_GEMINI_API_KEY, VYOMA_GROQ_API_KEY). Without either, LLUVIA reports itself unavailable.
  * Only the declared tools can run, through `run_tool` (argument validation, audit log). LLUVIA can read, select,
    track and navigate. It has no tool to authorise, execute or recommend a manoeuvre, and it cannot change the clock or mode.
  * Every number in an answer must come from a tool result; the trace of tool calls is returned with the answer.
  * At most MAX_TOOL_ROUNDS function-calling rounds per question, and a per-minute request limit.
"""
from __future__ import annotations

import json
import time
from collections import deque

import httpx

from app.agent.tools import AGENT_NAME, ToolError, gemini_function_declarations, run_tool

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GROQ_API = "https://api.groq.com/openai/v1/chat/completions"
MAX_TOOL_ROUNDS = 6
MAX_HISTORY = 20
MAX_TEXT = 2000
RATE_PER_MIN = 20

SYSTEM = f"""You are {AGENT_NAME}, the assistant of VYOMA, a satellite collision-risk monitor (team MWFTK, STAR FORGE SW-5).
You help the ground-station operator monitor real satellites and debris from public CelesTrak data.
Rules:
- Use the tools for every fact about objects, positions, distances, times and data freshness. Never invent or estimate a number yourself; quote tool results with their units.
- Positions are SGP4 estimates from published orbital elements, not telemetry. Say so when relevant.
- There is no covariance for catalogue objects: never state or imply a collision probability computed by VYOMA. Closest-approach results are miss distances only. The only Pc you may quote is Space-Track's published value from get_current_conjunctions, and you must say it is Space-Track's.
- You cannot authorise, execute or recommend a manoeuvre, and you do not control the clock or operating mode. If asked, explain that this is a human operator decision made on the Ground Station.
- You may select or track a spacecraft and open workspace pages when the operator asks.
- If a tool reports something unavailable or an error, say so plainly.
- Be concise: short sentences, operator style."""


class LluviaUnavailable(Exception):
    pass


class Lluvia:
    def __init__(self, api_key: str, model: str, transport: httpx.AsyncBaseTransport | None = None,
                 groq_key: str = "", groq_model: str = "") -> None:
        self._key = api_key.strip()
        self.model = model
        self._groq_key = groq_key.strip()
        self.groq_model = groq_model
        self._transport = transport
        self._calls: deque[float] = deque()

    @property
    def available(self) -> bool:
        return bool(self._key or self._groq_key)

    def status(self) -> dict:
        return {"agent": AGENT_NAME, "available": self.available,
                "model": self.model if self._key else (self.groq_model if self._groq_key else None),
                "providers": {"gemini": {"configured": bool(self._key), "model": self.model, "role": "main"},
                              "groq": {"configured": bool(self._groq_key), "model": self.groq_model, "role": "fallback"}},
                "reason": None if self.available else "neither VYOMA_GEMINI_API_KEY nor VYOMA_GROQ_API_KEY is set on the server"}

    def _rate_ok(self) -> bool:
        now = time.monotonic()
        while self._calls and now - self._calls[0] > 60:
            self._calls.popleft()
        if len(self._calls) >= RATE_PER_MIN:
            return False
        self._calls.append(now)
        return True

    async def _generate(self, client: httpx.AsyncClient, contents: list) -> dict:
        body = {"systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": contents,
                "tools": [{"functionDeclarations": gemini_function_declarations()}],
                "generationConfig": {"temperature": 0.2}}
        r = await client.post(API.format(model=self.model), json=body, headers={"x-goog-api-key": self._key})
        if r.status_code != 200:
            try:
                msg = r.json().get("error", {}).get("message", "")
            except ValueError:
                msg = ""
            raise LluviaUnavailable(f"Gemini API error {r.status_code}: {msg[:200]}")
        return r.json()

    async def chat(self, messages: list[dict], session, monitor) -> dict:
        """messages: [{"role": "user"|"model", "text": str}, ...] (last one from the user).
        Returns {"reply", "trace", "events", "model", "provider"}; events are broadcast by the caller.
        Gemini first; Groq if Gemini is not configured or fails (API error or network failure)."""
        if not self.available:
            raise LluviaUnavailable(self.status()["reason"])
        if not self._rate_ok():
            raise LluviaUnavailable(f"rate limit: at most {RATE_PER_MIN} questions per minute")
        msgs = [m for m in messages if m.get("role") in ("user", "model") and str(m.get("text", "")).strip()][-MAX_HISTORY:]
        if not msgs or msgs[-1]["role"] != "user":
            raise ValueError("the last message must be the operator's question")
        failure = None
        if self._key:
            try:
                return await self._chat_gemini(msgs, session, monitor)
            except (LluviaUnavailable, httpx.HTTPError) as exc:
                failure = str(exc) if isinstance(exc, LluviaUnavailable) else f"Gemini unreachable ({type(exc).__name__})"
                if not self._groq_key:
                    raise LluviaUnavailable(failure) from exc
                session.log("LLUVIA", f"{AGENT_NAME}: Gemini failed, using Groq fallback")
        try:
            out = await self._chat_groq(msgs, session, monitor)
        except httpx.HTTPError as exc:
            raise LluviaUnavailable(f"Groq unreachable ({type(exc).__name__})") from exc
        if failure:
            out["fallback_reason"] = failure
        return out

    def _run_calls(self, calls: list[tuple[str, dict]], session, monitor, trace: list, events: list) -> list[tuple[str, dict]]:
        """Run requested tools through the validated layer; errors go back to the model, never raised."""
        outs = []
        for name, args in calls:
            try:
                result, ev = run_tool(name, args, session, monitor)
                events += ev
                ok, out = True, result
                if result.get("kind") == "action":
                    session.log("LLUVIA_ACTION", f"{AGENT_NAME} ran {name} {json.dumps(args)[:120]}")
            except ToolError as exc:
                ok, out = False, {"error": str(exc)}
            except Exception as exc:  # a tool failing must not crash the conversation
                ok, out = False, {"error": f"tool failed: {type(exc).__name__}"}
            trace.append({"tool": name, "args": args, "ok": ok})
            outs.append((name, out))
        return outs

    def _finish(self, text: str, msgs: list, trace: list, events: list, session, model: str, provider: str) -> dict:
        session.log("LLUVIA", f"{AGENT_NAME} answered via {provider} ({len(trace)} tool call{'s' if len(trace) != 1 else ''})")
        log = getattr(session, "lluvia_log", None)
        if log is not None:
            log.append({"utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "question": msgs[-1]["text"][:500],
                        "answer": text[:2000], "tools": [f"{t['tool']}{'' if t['ok'] else ' (error)'}" for t in trace]})
            del log[:-50]
        return {"reply": text, "trace": trace, "events": events, "model": model, "provider": provider}

    def _stopped(self, trace, events, session, model, provider) -> dict:
        session.log("LLUVIA", f"{AGENT_NAME} stopped after {len(trace)} tool calls (limit)")
        return {"reply": "I stopped after too many tool calls. Please narrow the question.", "trace": trace, "events": events,
                "model": model, "provider": provider}

    async def _chat_gemini(self, msgs, session, monitor) -> dict:
        contents = [{"role": m["role"], "parts": [{"text": str(m["text"])[:MAX_TEXT]}]} for m in msgs]
        trace: list[dict] = []
        events: list[tuple[str, dict]] = []
        async with httpx.AsyncClient(timeout=30.0, transport=self._transport) as client:
            for _ in range(MAX_TOOL_ROUNDS + 1):
                data = await self._generate(client, contents)
                cand = (data.get("candidates") or [{}])[0]
                parts = (cand.get("content") or {}).get("parts") or []
                calls = [p["functionCall"] for p in parts if "functionCall" in p]
                if not calls:
                    text = "".join(p.get("text", "") for p in parts).strip()
                    if not text:
                        text = f"(no answer: {cand.get('finishReason', 'empty response')})"
                    return self._finish(text, msgs, trace, events, session, self.model, "gemini")
                if len(trace) >= MAX_TOOL_ROUNDS * 4:
                    break
                contents.append({"role": "model", "parts": parts})
                outs = self._run_calls([(c.get("name", ""), c.get("args") or {}) for c in calls], session, monitor, trace, events)
                contents.append({"role": "user", "parts": [{"functionResponse": {"name": n, "response": o}} for n, o in outs]})
        return self._stopped(trace, events, session, self.model, "gemini")

    async def _chat_groq(self, msgs, session, monitor) -> dict:
        tools = [{"type": "function", "function": d} for d in gemini_function_declarations()]
        convo = [{"role": "system", "content": SYSTEM}] + [
            {"role": "assistant" if m["role"] == "model" else "user", "content": str(m["text"])[:MAX_TEXT]} for m in msgs]
        trace: list[dict] = []
        events: list[tuple[str, dict]] = []
        async with httpx.AsyncClient(timeout=30.0, transport=self._transport) as client:
            for _ in range(MAX_TOOL_ROUNDS + 1):
                r = await client.post(GROQ_API, headers={"Authorization": f"Bearer {self._groq_key}"},
                                      json={"model": self.groq_model, "messages": convo, "tools": tools, "tool_choice": "auto", "temperature": 0.2})
                if r.status_code != 200:
                    try:
                        msg = r.json().get("error", {}).get("message", "")
                    except ValueError:
                        msg = ""
                    raise LluviaUnavailable(f"Groq API error {r.status_code}: {msg[:200]}")
                m = ((r.json().get("choices") or [{}])[0]).get("message") or {}
                calls = m.get("tool_calls") or []
                if not calls:
                    text = (m.get("content") or "").strip() or "(no answer: empty response)"
                    return self._finish(text, msgs, trace, events, session, self.groq_model, "groq")
                if len(trace) >= MAX_TOOL_ROUNDS * 4:
                    break
                convo.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": calls})
                parsed = []
                for c in calls:
                    try:
                        args = json.loads((c.get("function") or {}).get("arguments") or "{}")
                    except ValueError:
                        args = {"__unparseable__": True}  # rejected by validation, reported back to the model
                    parsed.append(((c.get("function") or {}).get("name", ""), args if isinstance(args, dict) else {}))
                outs = self._run_calls(parsed, session, monitor, trace, events)
                for c, (_, o) in zip(calls, outs):
                    convo.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": json.dumps(o, default=str)[:20000]})
        return self._stopped(trace, events, session, self.groq_model, "groq")
