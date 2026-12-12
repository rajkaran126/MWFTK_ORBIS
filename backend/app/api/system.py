from fastapi import APIRouter, HTTPException, Request

from app import __version__
from app.database.connection import check_database
from app.schemas.system import (
    ComponentStatus,
    HealthResponse,
    ReadinessResponse,
    SessionInfo,
)

router = APIRouter(prefix="/api")


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(version=__version__)


@router.get("/ready", response_model=ReadinessResponse)
async def ready(request: Request) -> ReadinessResponse:
    db = await check_database()
    components = {
        "api": ComponentStatus(status="ok"),
        "session_manager": ComponentStatus(
            status="ok" if request.app.state.sessions else "error"
        ),
        "database": ComponentStatus(**db),
        # Filled in by later phases; reported honestly until then.
        "orbital_engine": ComponentStatus(status="ok", detail="two-body (central gravity); SGP4/perturbations in Phase 03"),
        "models": ComponentStatus(status=request.app.state.predictions.status, detail=request.app.state.predictions.detail),
    }
    # The app can operate without a DB in Phase 00; only hard failures block readiness.
    ready_flag = all(c.status not in ("error",) for c in components.values())
    return ReadinessResponse(ready=ready_flag, components=components)


@router.get("/sessions/current", response_model=SessionInfo)
async def current_session(request: Request) -> SessionInfo:
    return SessionInfo(**request.app.state.sessions.default.snapshot())


@router.get("/sessions/{session_id}/events")
async def session_events(session_id: str, request: Request, limit: int = 500, kind: str | None = None) -> dict:
    """Recorded mission events (newest last). Optional exact-match filter on kind."""
    session = request.app.state.sessions.get(session_id)
    if session is None:
        raise HTTPException(404, f"Unknown session '{session_id}'")
    events = [e for e in session.events if kind is None or e["kind"] == kind]
    limit = max(1, min(limit, 2000))
    return {"session_id": session_id, "total": len(events), "events": events[-limit:]}


@router.get("/sessions/{session_id}", response_model=SessionInfo)
async def get_session(session_id: str, request: Request) -> SessionInfo:
    session = request.app.state.sessions.get(session_id)
    if session is None:
        raise HTTPException(404, f"Unknown session '{session_id}'")
    return SessionInfo(**session.snapshot())
