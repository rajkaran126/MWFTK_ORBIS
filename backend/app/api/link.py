"""Mission Link REST endpoints: Ground Station claim, pairing code / QR, Simulator pairing, status and unpairing."""
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.link.manager import LinkError

router = APIRouter(prefix="/api/link", tags=["mission-link"])


class Claim(BaseModel):
    operator_token: str


class DeviceReq(BaseModel):
    device_token: str


class Pair(BaseModel):
    code: str


class Unpair(BaseModel):
    device_token: str
    role: str


def _err(e: LinkError) -> HTTPException:
    return HTTPException(403 if e.code in (4403, 4409) else 401, e.reason)


def _status(request: Request) -> dict:
    s = request.app.state.sessions.default
    return request.app.state.link.status(s.revision)


@router.post("/claim")
async def claim(body: Claim, request: Request):
    try:
        d = request.app.state.link.claim_ground_station(body.operator_token)
    except LinkError as e:
        request.app.state.sessions.default.log("LINK_REFUSED", "Ground Station claim refused (wrong operator token)")
        raise _err(e) from e
    request.app.state.sessions.default.log("LINK_PAIRED", "Ground Station claimed with the operator token")
    await _broadcast(request)
    return {"device_token": d.token, "role": d.role}


@router.post("/code")
async def code(body: DeviceReq, request: Request):
    try:
        out = request.app.state.link.new_code(body.device_token)
    except LinkError as e:
        raise _err(e) from e
    request.app.state.sessions.default.log("LINK_CODE", "Pairing code issued for the Simulator (10 min, single use)")
    await _broadcast(request)
    return out


@router.post("/pair")
async def pair(body: Pair, request: Request):
    try:
        d = request.app.state.link.redeem(body.code)
    except LinkError as e:
        request.app.state.sessions.default.log("LINK_REFUSED", f"Simulator pairing refused: {e.reason}")
        raise _err(e) from e
    request.app.state.sessions.default.log("LINK_PAIRED", "Simulator paired with a pairing code")
    await _broadcast(request)
    return {"device_token": d.token, "role": d.role}


@router.post("/unpair")
async def unpair(body: Unpair, request: Request):
    link = request.app.state.link
    dev = link.devices.get(body.device_token)
    if dev is None or dev.role != "ground_station" or body.role not in ("simulator", "ground_station"):
        raise HTTPException(403, "only the paired Ground Station can unpair a device")
    link.unpair(body.role)
    request.app.state.sessions.default.log("LINK_UNPAIRED", f"{body.role.replace('_', ' ')} unpaired by the Ground Station")
    await _broadcast(request)
    return _status(request)


@router.get("/status")
async def status(request: Request):
    return _status(request)


async def _broadcast(request: Request) -> None:
    s = request.app.state.sessions.default
    await request.app.state.hub.broadcast(s, "LINK_STATUS", request.app.state.link.status(s.revision))
