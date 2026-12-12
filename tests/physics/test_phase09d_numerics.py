"""09D: numerical engine — tolerance convergence, integrator agreement, J2 effect, frame/time independence."""
import math

import pytest

from app.orbital_physics.conjunction import find_tca
from app.orbital_physics.numerical import integrate
from app.orbital_physics.twobody import circular_state, propagate
from app.sessions.manager import MissionSession

R0, V0 = circular_state(550, 53, 40, 0)


def test_dop853_matches_analytic_kepler_and_converges_with_tolerance():
    ref = propagate(R0, V0, 6000.0)[0]
    errs = []
    for rtol in (1e-6, 1e-8, 1e-10, 1e-12):
        st = integrate(R0, V0, 0, 6000, rtol=rtol, atol=rtol * 1e-2)
        errs.append(math.dist(st(6000)[0], ref))
    assert errs[-1] < 1e-5            # < 1 cm at the tightest tolerance
    assert errs[0] > errs[-1]        # error shrinks as tolerance tightens


def test_rk45_and_dop853_agree():
    a = integrate(R0, V0, 0, 6000, method="DOP853")(6000)[0]
    b = integrate(R0, V0, 0, 6000, method="RK45", rtol=1e-11, atol=1e-9)(6000)[0]
    assert math.dist(a, b) < 1e-3


def test_j2_effect_is_real_and_bounded_over_one_orbit():
    two = integrate(R0, V0, 0, 5700, force="two_body")(5700)[0]
    j2 = integrate(R0, V0, 0, 5700, force="j2")(5700)[0]
    d = math.dist(two, j2)
    assert 1.0 < d < 100.0  # J2 moves a 550 km orbit by kilometres to tens of km per revolution


def test_closest_approach_independent_of_sampling_grid():
    s = MissionSession("n")
    s.load_scenario("SYN-A")
    p, q = s._primary_secondary()
    a = find_tca(p.at, q.at, 0, s.scenario.duration_s, step=20.0)
    b = find_tca(p.at, q.at, 0, s.scenario.duration_s, step=7.0)
    assert abs(a["miss_km"] - b["miss_km"]) < 1e-6 and abs(a["tca_s"] - b["tca_s"]) < 1e-3


def test_candidate_reports_j2_sensitivity():
    s = MissionSession("n")
    s.load_scenario("SYN-A")
    c = s._simulate(120.0, (0.0, 0.6, 0.0))
    fs = c["force_model_sensitivity"]
    assert abs(fs["two_body"]["miss_km"] - c["revised"]["miss_km"]) < 1e-3  # numerical two-body == twin result
    assert fs["j2"]["miss_km"] != pytest.approx(fs["two_body"]["miss_km"], abs=1e-9)
