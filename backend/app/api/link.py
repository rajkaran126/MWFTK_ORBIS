"""Mission Link REST endpoints: Ground Station claim, pairing code / QR, Simulator pairing,
presence, network performance metrics, connection history, presentation readiness, and unpairing.

Exposes both /api/link/* (Phase 9) and mission-scoped /api/missions/{mission_id}/* (Phase 10P)
backed by the exact same authoritative MissionLink and MissionSessionManager.
"""
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.link.manager import LinkError

router = APIRouter(tags=["mission-link"])


class Claim(BaseModel):
    operator_token: str
    device_name: str = "Ground Station"


class DeviceReq(BaseModel):
    device_token: str


class Pair(BaseModel):
    code: str
    device_name: str = "Space Simulator"


class Unpair(BaseModel):
    device_token: str
    role: str


def _err(e: LinkError) -> HTTPException:
    return HTTPException(403 if e.code in (4403, 4409) else 401, e.reason)


def _session(request: Request, mission_id: str | None = None):
    if mission_id is None:
        return request.app.state.sessions.default
    s = request.app.state.sessions.get(mission_id)
    if s is None:
        raise HTTPException(404, f"unknown mission '{mission_id}'")
    return s


def _status(request: Request, mission_id: str | None = None) -> dict:
    s = _session(request, mission_id)
    return request.app.state.link.status(s.revision, generation=s.generation)


def _readiness(request: Request, mission_id: str | None = None) -> dict:
    s = _session(request, mission_id)
    lluvia = getattr(request.app.state, "lluvia", None)
    return request.app.state.link.readiness(
        s,
        monitor=getattr(request.app.state, "live", None),
        predictions=getattr(request.app.state, "predictions", None),
        db_status="not_configured",
        gemini_available=bool(lluvia and lluvia.available),
    )


async def _broadcast(request: Request, mission_id: str | None = None) -> None:
    s = _session(request, mission_id)
    await request.app.state.hub.broadcast(
        s, "LINK_STATUS", request.app.state.link.status(s.revision, generation=s.generation)
    )


# ------------------------------------------------------------------ /api/link/* (Phase 9 compatible)
@router.post("/api/link/claim")
async def claim(body: Claim, request: Request):
    try:
        d = request.app.state.link.claim_ground_station(body.operator_token, device_name=body.device_name)
    except LinkError as e:
        request.app.state.sessions.default.log("LINK_REFUSED", "Ground Station claim refused (wrong operator token)")
        raise _err(e) from e
    request.app.state.sessions.default.log("LINK_PAIRED", "Ground Station claimed with the operator token")
    await _broadcast(request)
    return {"device_token": d.token, "role": d.role, "device_name": d.device_name}


@router.post("/api/link/code")
async def code(body: DeviceReq, request: Request):
    try:
        out = request.app.state.link.new_code(body.device_token)
    except LinkError as e:
        raise _err(e) from e
    request.app.state.sessions.default.log("LINK_CODE", "Pairing code issued for the Simulator (5 min, single use)")
    await _broadcast(request)
    return out


@router.post("/api/link/pair")
async def pair(body: Pair, request: Request):
    try:
        d = request.app.state.link.redeem(body.code, device_name=body.device_name)
    except LinkError as e:
        request.app.state.sessions.default.log("LINK_REFUSED", f"Simulator pairing refused: {e.reason}")
        raise _err(e) from e
    request.app.state.sessions.default.log("LINK_PAIRED", "Simulator paired with a pairing code")
    await _broadcast(request)
    return {"device_token": d.token, "role": d.role, "device_name": d.device_name}


@router.post("/api/link/unpair")
async def unpair(body: Unpair, request: Request):
    link = request.app.state.link
    dev = link.devices.get(body.device_token)
    if dev is None or dev.role != "ground_station" or body.role not in ("simulator", "ground_station"):
        raise HTTPException(403, "only the paired Ground Station can unpair a device")
    link.unpair(body.role)
    request.app.state.sessions.default.log("LINK_UNPAIRED", f"{body.role.replace('_', ' ')} unpaired by the Ground Station")
    await _broadcast(request)
    return _status(request)


@router.get("/api/link/status")
async def status(request: Request):
    return _status(request)


@router.get("/api/link/network")
async def network(request: Request):
    s = _session(request)
    return request.app.state.link.network_report(s.revision, generation=s.generation)


@router.get("/api/link/history")
async def history(request: Request, limit: int = 50):
    return {"events": request.app.state.link.history(limit)}


@router.get("/api/link/readiness")
async def readiness(request: Request):
    return _readiness(request)


# ------------------------------------------------------------------ /api/missions/{mission_id}/* (Phase 10P)
@router.get("/api/missions/{mission_id}/presence")
async def mission_presence(mission_id: str, request: Request):
    return _status(request, mission_id)


@router.get("/api/missions/{mission_id}/network")
async def mission_network(mission_id: str, request: Request):
    s = _session(request, mission_id)
    return request.app.state.link.network_report(s.revision, generation=s.generation)


@router.get("/api/missions/{mission_id}/readiness")
async def mission_readiness(mission_id: str, request: Request):
    return _readiness(request, mission_id)


@router.get("/api/missions/{mission_id}/snapshot")
async def mission_snapshot(mission_id: str, request: Request):
    s = _session(request, mission_id)
    return {**s.snapshot(), "link": request.app.state.link.status(s.revision, generation=s.generation)}


@router.post("/api/missions/{mission_id}/pairing-code")
async def mission_pairing_code(mission_id: str, body: DeviceReq, request: Request):
    _session(request, mission_id)
    try:
        out = request.app.state.link.new_code(body.device_token)
    except LinkError as e:
        raise _err(e) from e
    await _broadcast(request, mission_id)
    return out


@router.post("/api/missions/{mission_id}/devices/release")
async def mission_device_release(mission_id: str, body: Unpair, request: Request):
    _session(request, mission_id)
    link = request.app.state.link
    dev = link.devices.get(body.device_token)
    if dev is None or dev.role != "ground_station" or body.role not in ("simulator", "ground_station"):
        raise HTTPException(403, "only the paired Ground Station can release a device")
    link.unpair(body.role)
    await _broadcast(request, mission_id)
    return _status(request, mission_id)
