"""Practice scenarios built from real orbit data (the sandbox copies); never real telemetry, never live data.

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


def _build(scenario_id, name, category, description, miss_km, crossing_deg, tca_s, sec_name, notes=(), covariance=None,
           primary=None, epoch_utc="2026-12-10T00:00:00Z", sec_model="secondary-rocket-body", provenance="synthetic_scenario",
           sec_speed=1.0):
    # primary: optional (name, r0, v0) start state; default is the synthetic ORBIS-1 circular orbit
    p_name, r_p0, v_p0 = primary or ("ORBIS-1 (synthetic)", *circular_state(alt_km=550.0, inc_deg=53.0, raan_deg=40.0, arg_lat_deg=0.0))
    r_tca, v_tca = propagate(r_p0, v_p0, tca_s)
    r_hat, h_hat = unit(r_tca), unit(cross(r_tca, v_tca))
    b_hat = cross(r_hat, h_hat)
    th = math.radians(crossing_deg)
    h2 = add(scale(h_hat, math.cos(th)), scale(b_hat, math.sin(th)))
    r_s = add(r_tca, scale(r_hat, miss_km))  # radial offset at TCA
    # sec_speed < 1: the encounter point is the object's apogee, so it does not meet the primary again every half orbit
    v_s = scale(unit(cross(h2, unit(r_s))), sec_speed * math.sqrt(MU_EARTH / norm(r_s)))
    r_s0, v_s0 = propagate(r_s, v_s, -tca_s)
    return Scenario(
        scenario_id=scenario_id, name=name, category=category, description=description,
        epoch_utc=epoch_utc, duration_s=tca_s + 1800.0, design_tca_s=tca_s,
        design_miss_km=miss_km,
        objects=(
            ObjectDef("VYM-1", p_name, "primary", r_p0, v_p0, "orbis-primary"),
            ObjectDef("OBJ-2", sec_name, "secondary", r_s0, v_s0, sec_model),
        ),
        notes=list(notes), covariance=covariance, provenance=provenance,
    )


def pair_scenario(name_a: str, ra, va, name_b: str, b_is_debris: bool, rb, vb, tca_utc: str, lead_s: float) -> Scenario:
    """Practice copy of a REAL close approach: both objects' SGP4 states AT the real closest approach, run back `lead_s`
    with two-body motion. Running forward again reproduces the real meeting time, place and distance exactly; the
    avoidance engine then works on this copy. Nothing touches live data or any spacecraft."""
    from datetime import datetime, timedelta
    ra0, va0 = propagate(tuple(ra), tuple(va), -lead_s)
    rb0, vb0 = propagate(tuple(rb), tuple(vb), -lead_s)
    miss = norm(tuple(x - y for x, y in zip(ra, rb)))
    epoch = (datetime.fromisoformat(tca_utc) - timedelta(seconds=lead_s)).isoformat()
    return Scenario(
        scenario_id=SANDBOX_ID, name=f"Practice plan — {name_a} vs {name_b}", category="sandbox",
        description=f"Practice copy of a real close approach: {name_a} and {name_b} pass {miss:.3f} km apart at {tca_utc[:19]} UTC "
                    f"(SGP4 from published elements). The copy starts {lead_s / 60:g} min before that meeting.",
        epoch_utc=epoch, duration_s=lead_s + 1800.0, design_tca_s=lead_s, design_miss_km=miss,
        objects=(ObjectDef("VYM-1", f"{name_a} (practice copy)", "primary", ra0, va0, "orbis-primary"),
                 ObjectDef("OBJ-2", f"{name_b} (practice copy)", "secondary", rb0, vb0,
                           "secondary-rocket-body" if b_is_debris else "orbis-primary")),
        provenance="sandbox_scenario", covariance=None,
        notes=["Real encounter geometry (SGP4 at the real closest approach); motion around it is two-body.",
               "Public orbit data has no uncertainty (covariance), so ORBIS computes no collision probability here; "
               "an official Space-Track value is shown when one is published."])


SANDBOX_ID = "SANDBOX"
SANDBOX_LIMITS = {"miss_km": (0.01, 50.0), "crossing_deg": (5.0, 175.0), "tca_min": (5.0, 120.0)}


def sandbox_scenario(sat_name: str, r0, v0, epoch_utc: str, miss_km: float, crossing_deg: float, tca_min: float,
                     kind: str) -> Scenario:
    """Judges' sandbox: a COPY of a real satellite's current state (two-body from here on) and a user-placed object
    that passes it at the chosen distance, angle and time. The live catalogue and real data are never changed."""
    what = "Debris fragment" if kind == "debris" else "Satellite"
    return _build(SANDBOX_ID, f"Sandbox — {sat_name} vs placed {what.lower()}", "sandbox",
                  f"Practice scenario: copy of {sat_name}'s current orbit with a {what.lower()} placed by the user "
                  f"to pass {miss_km:g} km away in {tca_min:g} min at a {crossing_deg:g} deg crossing angle.",
                  miss_km=miss_km, crossing_deg=crossing_deg, tca_s=tca_min * 60.0,
                  sec_name=f"{what} (placed by user)", covariance=SYNTHETIC_COVARIANCE,
                  primary=(f"{sat_name} (sandbox copy)", tuple(r0), tuple(v0)), epoch_utc=epoch_utc,
                  sec_model="secondary-rocket-body" if kind == "debris" else "orbis-primary",
                  provenance="sandbox_scenario", sec_speed=0.995,  # perigee ~135 km lower: one meeting, like real debris
                  notes=["Sandbox: the satellite is a copy of a real satellite's current orbit; the other object is placed "
                         "by the user. Nothing here changes the live catalogue or any real data.",
                         "Positions use two-body motion from the copied state; the covariance is synthetic (for Pc)."])


# The app ships no made-up scenarios: the only practice scenario is the sandbox (a copy of a real satellite).
# The test suite registers its own fixtures here (tests/conftest.py) to exercise the physics engine.
SCENARIOS: dict[str, Scenario] = {}
DEFAULT_SCENARIO = "SYN-A"  # loaded at start-up only if registered (tests)
