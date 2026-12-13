import math

import pytest

from app.orbital_physics.earth import planets_eci_au, sun_unit_eci

# JPL Horizons geometric geocentric vectors (centre 500@399, ICRF, au) at JD 2461387.5 TDB = 2026-12-13.
HORIZONS = {
    "mercury": (-0.4756942, -1.1858895, -0.5111008),
    "venus": (-0.4138097, -0.2838450, -0.0970112),
    "mars": (-0.9755480, 0.3872629, 0.2220600),
    "jupiter": (-4.0538366, 2.4195545, 1.1275283),
    "saturn": (8.9907943, 1.2540165, 0.1056200),
    "uranus": (8.5114434, 15.0782454, 6.4851020),
    "neptune": (29.6634300, 0.8726655, -0.4068372),
}


def angle_deg(a, b):
    return math.degrees(math.acos(min(1.0, sum(x * y for x, y in zip(a, b)) / math.hypot(*a) / math.hypot(*b))))


@pytest.mark.parametrize("body", HORIZONS)
def test_planet_matches_jpl_horizons(body):
    got, ref = planets_eci_au(2461387.5)[body], HORIZONS[body]
    assert angle_deg(got, ref) < 0.1
    assert math.hypot(*got) == pytest.approx(math.hypot(*ref), rel=0.005)


def test_inner_planets_stay_near_the_sun():
    for day in range(0, 800, 20):
        jd = 2461387.5 + day
        p = planets_eci_au(jd)
        assert angle_deg(p["mercury"], sun_unit_eci(jd)) < 29
        assert angle_deg(p["venus"], sun_unit_eci(jd)) < 48.5
