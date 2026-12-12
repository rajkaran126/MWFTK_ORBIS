import math

from app.orbital_physics.earth import jd_from_iso, moon_eci_km, sun_unit_eci


def elongation_deg(iso):
    jd = jd_from_iso(iso)
    m, s = moon_eci_km(jd), sun_unit_eci(jd)
    n = math.sqrt(sum(c * c for c in m))
    return math.degrees(math.acos(sum(a * b for a, b in zip(m, s)) / n)), n


def test_full_moon_is_opposite_the_sun():
    e, _ = elongation_deg("2024-01-25T17:54:00Z")  # full moon (published lunar phase time)
    assert e > 174


def test_new_moon_is_near_the_sun():
    e, _ = elongation_deg("2024-02-09T22:59:00Z")  # new moon
    assert e < 6


def test_distance_within_lunar_orbit_range():
    for iso in ("2024-01-25T17:54:00Z", "2024-02-09T22:59:00Z", "2026-12-10T00:00:00Z"):
        _, r = elongation_deg(iso)
        assert 350_000 < r < 410_000
