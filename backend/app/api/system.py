from fastapi import APIRouter, HTTPException, Request

from app import __version__
from app.core.config import get_settings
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
        "orbital_engine": ComponentStatus(status="ok", detail="two-body authoritative state; DOP853 (+J2 optional) digital twin; SGP4/TEME available"),
        "models": ComponentStatus(status=request.app.state.predictions.status, detail=request.app.state.predictions.detail),
        "operator_token": ComponentStatus(status="warning" if get_settings().operator_token_is_default else "ok",
                                          detail="default token in use — set ORBIS_OPERATOR_TOKEN in .env" if get_settings().operator_token_is_default else "custom token configured"),
        "network": ComponentStatus(status="ok", detail="public clients allowed" if get_settings().orbis_allow_public_clients else "private-network clients only"),
    }
    # The app can operate without a DB; only hard failures block readiness (warnings are shown, not blocking).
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


_PROC = None


@router.get("/system/metrics")
async def metrics() -> dict:
    """Measured resource use of THIS server process (for benchmarking; values are live samples, not targets)."""
    import os
    import psutil
    global _PROC
    if _PROC is None or _PROC.pid != os.getpid():
        _PROC = psutil.Process(os.getpid())
        _PROC.cpu_percent(interval=None)  # first call only primes the counter
    p = _PROC
    with p.oneshot():
        mem = p.memory_info()
        return {"pid": p.pid, "rss_mb": round(mem.rss / 2**20, 1), "threads": p.num_threads(),
                "cpu_percent_one_core_since_last_call": p.cpu_percent(interval=None), "cpu_count": psutil.cpu_count(),
                "system_memory_used_percent": psutil.virtual_memory().percent}


@router.post("/benchmarks")
async def store_benchmark(body: dict) -> dict:
    """Store a client-side benchmark (simulator FPS run) as JSON under data/benchmarks/. Size-limited, validated."""
    import json
    import re
    import time as _t
    from app.core.config import REPO_ROOT
    kind = str(body.get("kind", ""))
    if kind not in ("simulator_fps",) or len(json.dumps(body)) > 200_000:
        raise HTTPException(422, "unsupported benchmark payload")
    d = REPO_ROOT / "data" / "benchmarks"
    d.mkdir(parents=True, exist_ok=True)
    label = re.sub(r"[^A-Za-z0-9_-]", "", str(body.get("label", "")))[:40] or "run"
    path = d / f"{kind}-{label}-{int(_t.time())}.json"
    path.write_text(json.dumps(body, indent=2), encoding="utf-8")
    return {"stored": path.name}
