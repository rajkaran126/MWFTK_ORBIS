import math
import random

from app.orbital_physics.twobody import (MU_EARTH, R_EARTH, circular_state, cross, dot, norm, orbital_summary,
                                         propagate, sub)
from app.simulation.scenarios import SCENARIOS


def energy(r, v):
    return dot(v, v) / 2 - MU_EARTH / norm(r)


def test_circular_orbit_returns_after_one_period():
    r0, v0 = circular_state(550, 53, 40, 0)
    period = 2 * math.pi * math.sqrt(norm(r0) ** 3 / MU_EARTH)
    r1, v1 = propagate(r0, v0, period)
    assert norm(sub(r1, r0)) < 1e-6 and norm(sub(v1, v0)) < 1e-9


def test_quarter_period_moves_90_degrees():
    r0, v0 = circular_state(700, 98, 10, 0)
    period = 2 * math.pi * math.sqrt(norm(r0) ** 3 / MU_EARTH)
    r1, _ = propagate(r0, v0, period / 4)
    assert abs(dot(r0, r1) / (norm(r0) * norm(r1))) < 1e-9


def test_energy_and_momentum_conserved_eccentric():
    r0, v0 = (7000.0, 0.0, 0.0), (0.0, 8.2, 1.1)  # e ~ 0.2
    e0, h0 = energy(r0, v0), cross(r0, v0)
    rng = random.Random(1)
    for _ in range(50):
        r, v = propagate(r0, v0, rng.uniform(-50000, 50000))
        assert abs(energy(r, v) - e0) < 1e-9
        assert norm(sub(cross(r, v), h0)) < 1e-6


def test_forward_then_backward_is_identity():
    r0, v0 = circular_state(550, 53, 40, 33)
    r1, v1 = propagate(*propagate(r0, v0, 12345.6), -12345.6)
    assert norm(sub(r1, r0)) < 1e-6 and norm(sub(v1, v0)) < 1e-9


def test_summary_of_circular_orbit():
    s = orbital_summary(*circular_state(550, 53, 40, 0))
    assert abs(s["altitude_km"] - 550) < 1e-9
    assert abs(s["inclination_deg"] - 53) < 1e-9
    assert s["eccentricity"] < 1e-9
    assert abs(s["period_s"] - 5739.0) < 5  # ~95.7 min at 550 km


def test_scenarios_meet_at_design_tca():
    for sc in SCENARIOS.values():
        p, s = sc.objects
        rp, _ = propagate(p.r0_km, p.v0_km_s, sc.design_tca_s)
        rs, _ = propagate(s.r0_km, s.v0_km_s, sc.design_tca_s)
        assert abs(norm(sub(rs, rp)) - sc.design_miss_km) < 1e-6, sc.scenario_id
        # far apart at the start: an actual approach, not a co-located pair
        assert norm(sub(s.r0_km, p.r0_km)) > 500
        assert norm(p.r0_km) - R_EARTH > 500
