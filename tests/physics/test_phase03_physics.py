import math

from app.orbital_physics.conjunction import find_tca
from app.orbital_physics.earth import gmst_rad, jd_from_iso, sun_unit_eci, JD_J2000
from app.orbital_physics.numerical import J2, propagate_numeric
from app.orbital_physics.sgp4_prop import TleObject, precession_mod_to_j2000
from app.orbital_physics.twobody import MU_EARTH, R_EARTH, circular_state, cross, norm, propagate, sub, unit
from app.simulation.scenarios import SCENARIOS


def test_numeric_matches_analytic_two_body_over_one_orbit():
    r0, v0 = circular_state(550, 53, 40, 10)
    T = 2 * math.pi * math.sqrt(norm(r0) ** 3 / MU_EARTH)
    rn, vn, _ = propagate_numeric(r0, v0, T)
    ra, va = propagate(r0, v0, T)
    assert norm(sub(rn, ra)) < 1e-4  # < 10 cm
    assert norm(sub(vn, va)) < 1e-7


def test_j2_nodal_regression_matches_analytic_rate():
    alt, inc = 550.0, 53.0
    r0, v0 = circular_state(alt, inc, 40, 0)
    a = R_EARTH + alt
    n = math.sqrt(MU_EARTH / a**3)
    rate = -1.5 * n * J2 * (R_EARTH / a) ** 2 * math.cos(math.radians(inc))  # rad/s (circular)
    day = 86400.0
    r1, v1, _ = propagate_numeric(r0, v0, day, j2=True)
    def raan(r, v):
        h = cross(r, v)
        return math.atan2(h[0], -h[1])
    d = (raan(r1, v1) - raan(r0, v0) + math.pi) % (2 * math.pi) - math.pi
    assert abs(d - rate * day) / abs(rate * day) < 0.03  # within 3% (short-period terms)


def test_gmst_at_j2000_epoch():
    assert abs(math.degrees(gmst_rad(JD_J2000)) - 280.46061837) < 1e-6


def test_sun_declination_equinox_and_solstice():
    def dec(iso):
        s = sun_unit_eci(jd_from_iso(iso))
        return math.degrees(math.asin(s[2]))
    assert abs(dec("2026-03-20T14:46:00Z")) < 0.3
    assert abs(dec("2026-06-21T08:24:00Z") - 23.44) < 0.3


def test_teme_to_j2000_vallado_example_3_15():
    # Vallado, Fundamentals of Astrodynamics, Example 3-15 (2004-04-06 07:51:28.386 UTC).
    r_teme = (5094.18016210, 6127.64465950, 6380.34453270)
    r_j2000_ref = (5102.5096, 6123.01152, 6378.1363)
    jd = jd_from_iso("2004-04-06T07:51:28.386Z")
    m = precession_mod_to_j2000(jd + 64.184 / 86400)
    r = tuple(sum(m[i][k] * r_teme[k] for k in range(3)) for i in range(3))
    assert norm(sub(r, r_j2000_ref)) < 1.0  # km; nutation neglected (documented)


def test_sgp4_wrapper_runs_on_reference_tle():
    # Vallado verification TLE (catalogue 00005) — a public test case, not used in any scenario.
    obj = TleObject("1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753",
                    "2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667")
    r, v = obj.state_teme(2451722.5, 0.78495062)  # TLE epoch: 2000 day 179.78495062
    assert abs(r[0] - 7022.465) < 0.01 and abs(r[1] + 1400.083) < 0.01
    re, _ = obj.state_eci(2451723.28495062)
    assert abs(norm(re) - norm(r)) < 1e-3  # rotation preserves length (JD split rounding ~mm)


def test_tca_refinement_recovers_design_encounter():
    for sc in SCENARIOS.values():
        p, s = sc.objects
        res = find_tca(lambda t: propagate(p.r0_km, p.v0_km_s, t), lambda t: propagate(s.r0_km, s.v0_km_s, t),
                       0.0, sc.duration_s)
        assert res["miss_km"] <= sc.design_miss_km + 1e-6, sc.scenario_id
        assert abs(res["tca_s"] - sc.design_tca_s) < 1.0, sc.scenario_id
        assert not res["at_window_edge"]
