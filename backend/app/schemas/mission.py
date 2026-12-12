"""Typed mission protocol. Mirrored in frontend/src/types/mission.ts."""
from typing import Any, Literal

from pydantic import BaseModel, Field

CommandType = Literal[
    "PLAY", "PAUSE", "SET_TIME_SCALE", "LOAD_SCENARIO", "RESET_SCENARIO", "SEEK_SIMULATION",
    "SELECT_OBJECT", "SELECT_CONJUNCTION", "RUN_PREDICTION", "SIMULATE_CANDIDATE",
    "APPROVE_MANOEUVRE", "REJECT_MANOEUVRE", "START_PRESENTATION", "PAUSE_PRESENTATION",
    "RESUME_PRESENTATION", "NEXT_PRESENTATION_STAGE", "REQUEST_CAMERA", "ASSESS_DECISION", "EXIT_PRESENTATION",
    "SET_OPERATING_MODE", "LIVE_SELECT", "LIVE_REFRESH",
    "OPTIMIZE_MANOEUVRE", "LOAD_SANDBOX", "BUILD_COUNTERFACTUALS", "SELECT_BRANCH", "RUN_SCREENING", "LIVE_SCREEN", "LIVE_INSPECT", "LIVE_WHATIF",
]

EventType = Literal[
    "SESSION_SNAPSHOT", "CLIENT_PRESENCE", "CLOCK_UPDATE", "STATE_UPDATE", "SCENARIO_CHANGED",
    "CONJUNCTION_DETECTED", "PREDICTION_READY", "DECISION_UPDATED", "CANDIDATE_GENERATED",
    "CANDIDATE_VALIDATED", "MANOEUVRE_AUTHORISED", "MANOEUVRE_EXECUTED", "PRESENTATION_STAGE_CHANGED",
    "SIMULATION_RESET", "COMMAND_ACK", "COMMAND_REJECTED", "HEARTBEAT", "ERROR",
    # ORBIS additions beyond the base protocol:
    "CAMERA_REQUESTED", "EVENT_LOGGED", "MANOEUVRE_REJECTED",
    "MODE_CHANGED", "LIVE_CATALOGUE", "LIVE_STATE", "LIVE_SELECTED", "UI_NAVIGATE",
    "OPTIMIZATION_READY", "COUNTERFACTUALS_READY", "BRANCH_SELECTED", "SCREENING_READY", "LIVE_SCREENING", "LIVE_INSPECT", "LIVE_WHATIF",
]


class Command(BaseModel):
    """Client → server. Authorisation comes from the server-side connection role, never the payload."""
    type: CommandType
    command_id: str = Field(min_length=8, max_length=64)
    session_id: str
    generation: int | None = None  # if given, must equal the current simulation generation
    expected_revision: int | None = None  # if given, must equal the current state revision
    issued_at: float | None = None  # client wall clock (ms since epoch), informational
    payload: dict[str, Any] = Field(default_factory=dict)


class ObjectState(BaseModel):
    object_id: str
    r_km: tuple[float, float, float]
    v_km_s: tuple[float, float, float]
