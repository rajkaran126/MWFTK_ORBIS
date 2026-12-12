"""Synthetic demonstration scenarios (NOT real satellites, NOT real telemetry).

Each scenario is built so the two objects meet near a chosen time of closest approach (TCA):
    1. Propagate the primary's circular orbit to TCA.
    2. Place the secondary at TCA a chosen offset away, on a circular orbit whose plane is rotated
       by a crossing angle about the primary's position vector.
    3. Propagate the secondary back to t = 0 to obtain its initial state.
With two-body motion this reproduces the encounter exactly; the precise closest approach and its
time are refined numerically. Initial conditions are deterministic (fully reproducible); provenance is
'synthetic_scenario' and they are never mixed with historical CDM events.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.orbital_physics.twobody import MU_EARTH, Vec, add, circular_state, cross, norm, propagate, scale, unit


@dataclass(frozen=True)
class ObjectDef:
    object_id: str
    name: str
    role: str  # primary | secondary
    r0_km: Vec
    v0_km_s: Vec
    model: str  # visual model key for the renderer


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    name: str
    category: str  # high_risk | low_risk | uncertain_risk
    description: str
    epoch_utc: str  # ISO-8601 time corresponding to sim_time = 0
    duration_s: float
    design_tca_s: float  # TCA the scenario was constructed around (refined in Phase 03)
    design_miss_km: float
    objects: tuple[ObjectDef, ...]
    provenance: str = "synthetic_scenario"
    notes: list[str] = field(default_factory=list)
    # Synthetic 1-sigma position uncertainties (km, each object's own RTN frame) and combined hard-body radius.
    # None => collision probability cannot be computed (Scenario C).
    covariance: dict | None = None


SYNTHETIC_COVARIANCE = {"primary_sigma_rtn_km": (0.04, 0.20, 0.04), "secondary_sigma_rtn_km": (0.08, 0.45, 0.08),
                        "hard_body_radius_km": 0.015, "provenance": "synthetic — chosen for demonstration, not from any catalogue"}


def _build(scenario_id, name, category, description, miss_km, crossing_deg, tca_s, sec_name, notes=(), covariance=None):
    r_p0, v_p0 = circular_state(alt_km=550.0, inc_deg=53.0, raan_deg=40.0, arg_lat_deg=0.0)
    r_tca, v_tca = propagate(r_p0, v_p0, tca_s)
    r_hat, h_hat = unit(r_tca), unit(cross(r_tca, v_tca))
    b_hat = cross(r_hat, h_hat)
    th = math.radians(crossing_deg)
    h2 = add(scale(h_hat, math.cos(th)), scale(b_hat, math.sin(th)))
    r_s = add(r_tca, scale(r_hat, miss_km))  # radial offset at TCA
    v_s = scale(unit(cross(h2, unit(r_s))), math.sqrt(MU_EARTH / norm(r_s)))
    r_s0, v_s0 = propagate(r_s, v_s, -tca_s)
    return Scenario(
        scenario_id=scenario_id, name=name, category=category, description=description,
        epoch_utc="2026-12-10T00:00:00Z", duration_s=tca_s + 1800.0, design_tca_s=tca_s,
        design_miss_km=miss_km,
        objects=(
            ObjectDef("VYM-1", "VYOMA-1 (synthetic)", "primary", r_p0, v_p0, "vyoma-primary"),
            ObjectDef("OBJ-2", sec_name, "secondary", r_s0, v_s0, "secondary-rocket-body"),
        ),
        notes=list(notes), covariance=covariance,
    )


SCENARIOS: dict[str, Scenario] = {
    s.scenario_id: s
    for s in (
        _build("SYN-A", "Scenario A — close crossing", "high_risk",
               "Potentially dangerous synthetic conjunction: small radial miss, high-speed crossing.",
               miss_km=0.18, crossing_deg=62.0, tca_s=2400.0, sec_name="Spent upper stage (synthetic)",
               covariance=SYNTHETIC_COVARIANCE,
               notes=["Synthetic covariance and object sizes supplied, so a 2-D collision probability is computed."]),
        _build("SYN-B", "Scenario B — distant pass", "low_risk",
               "Low-risk synthetic conjunction: comfortable separation, monitoring only.",
               miss_km=9.5, crossing_deg=48.0, tca_s=2400.0, sec_name="Spent upper stage (synthetic)",
               covariance=SYNTHETIC_COVARIANCE),
        _build("SYN-C", "Scenario C — incomplete information", "uncertain_risk",
               "Synthetic conjunction with no covariance information available: assessment uncertain.",
               miss_km=1.4, crossing_deg=55.0, tca_s=2400.0, sec_name="Unidentified object (synthetic)",
               notes=["No covariance provided — collision probability cannot be computed."]),
    )
}
DEFAULT_SCENARIO = "SYN-A"
