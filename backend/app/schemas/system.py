from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "orbis-backend"
    version: str


class ComponentStatus(BaseModel):
    status: str
    detail: str | None = None


class ReadinessResponse(BaseModel):
    ready: bool
    components: dict[str, ComponentStatus]


class SessionInfo(BaseModel):
    session_id: str
    generation: int
    revision: int
    created_at: float
    presence: dict[str, int]
