"""Live-monitoring REST endpoints and the LLUVIA tool API (read-only tools open on the private network;
UI actions require the operator token in X-Operator-Token)."""
import hmac

from fastapi import APIRouter, Header, HTTPException, Request

from app.agent.tools import DECLARATIONS, ToolError, gemini_function_declarations, run_tool
from app.core.config import get_settings

router = APIRouter(prefix="/api")


def _mon(request: Request):
    return request.app.state.live


@router.get("/live/status")
async def live_status(request: Request):
    return _mon(request).meta()


@router.get("/live/catalogue")
async def live_catalogue(request: Request, q: str = "", cls: str | None = None, limit: int = 50):
    m = _mon(request)
    limit = max(1, min(limit, 500))
    rows = m.search(q[:60], cls, limit + 1)
    return {"catalogue_version": m.version, "truncated": len(rows) > limit, "objects": rows[:limit]}


@router.get("/live/objects/{norad_id}")
async def live_object(norad_id: int, request: Request):
    m = _mon(request)
    e = m.entry(norad_id)
    if e is None:
        raise HTTPException(404, f"NORAD {norad_id} not in the live catalogue")
    m.compute()
    return {"entry": e, "estimate": m.estimate(norad_id), "elements": m.sets[m.index[norad_id]].raw}


@router.get("/agent/tools")
async def agent_tools():
    from app.agent.tools import AGENT_NAME
    return {"agent": AGENT_NAME, "tools": DECLARATIONS, "gemini_function_declarations": gemini_function_declarations()}


@router.post("/agent/tools/{name}")
async def agent_call(name: str, body: dict, request: Request, x_operator_token: str | None = Header(default=None)):
    from app.websocket.mission import flush_events
    decl = next((d for d in DECLARATIONS if d["name"] == name), None)
    if decl is None:
        raise HTTPException(404, f"unknown tool '{name}'")
    if decl["kind"] == "action" and not hmac.compare_digest(x_operator_token or "", request.app.state.link._operator_token):
        raise HTTPException(403, "UI actions require the operator token (X-Operator-Token)")
    session = request.app.state.sessions.default
    try:
        result, events = run_tool(name, body.get("arguments", {}), session, _mon(request))
    except ToolError as exc:
        raise HTTPException(422, str(exc))
    for kind, payload in events:
        await request.app.state.hub.broadcast(session, kind, payload)
    await flush_events(request.app.state.hub, session)
    return result
