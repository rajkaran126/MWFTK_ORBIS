"""Earth orientation and Sun direction for rendering day/night consistently on every client.

* GMST: IAU-82 expression (Vallado eq. 3-47). UT1 is approximated by UTC (|UT1-UTC| < 0.9 s,
  i.e. < 0.004 deg of Earth rotation) — adequate for visualisation.
* Sun: low-precision solar ephemeris from the Astronomical Almanac (accuracy ~0.01 deg), returned as a
  unit vector in the same ECI (J2000 axes, mean equator) frame as the orbital states.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

JD_J2000 = 2451545.0


def jd_from_iso(iso: str, offset_s: float = 0.0) -> float:
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc)
    unix = dt.timestamp() + offset_s
    return unix / 86400.0 + 2440587.5


def gmst_rad(jd_ut1: float) -> float:
    t = (jd_ut1 - JD_J2000) / 36525.0
    sec = 67310.54841 + (876600 * 3600 + 8640184.812866) * t + 0.093104 * t * t - 6.2e-6 * t**3
    return math.radians((sec % 86400) / 240.0) % (2 * math.pi)


def sun_unit_eci(jd: float) -> tuple[float, float, float]:
    n = jd - JD_J2000
    L = math.radians((280.460 + 0.9856474 * n) % 360)
    g = math.radians((357.528 + 0.9856003 * n) % 360)
    lam = L + math.radians(1.915) * math.sin(g) + math.radians(0.020) * math.sin(2 * g)
    eps = math.radians(23.439 - 4.0e-7 * n)
    return (math.cos(lam), math.cos(eps) * math.sin(lam), math.sin(eps) * math.sin(lam))


def moon_eci_km(jd: float) -> tuple[float, float, float]:
    """Geocentric Moon position (km) in ECI (equator/equinox of date ~ J2000 axes).

    Low-precision lunar ephemeris from the Astronomical Almanac (accuracy ~0.3 deg in longitude,
    ~0.2 deg in latitude, ~0.2 Earth radii in distance). Adequate for visualising the Moon's direction,
    phase and apparent size; not for navigation.
    """
    t = (jd - JD_J2000) / 36525.0
    d = math.radians
    lam = (218.32 + 481267.881 * t
           + 6.29 * math.sin(d(135.0 + 477198.87 * t)) - 1.27 * math.sin(d(259.3 - 413335.36 * t))
           + 0.66 * math.sin(d(235.7 + 890534.22 * t)) + 0.21 * math.sin(d(269.9 + 954397.74 * t))
           - 0.19 * math.sin(d(357.5 + 35999.05 * t)) - 0.11 * math.sin(d(186.5 + 966404.03 * t)))
    beta = (5.13 * math.sin(d(93.3 + 483202.02 * t)) + 0.28 * math.sin(d(228.2 + 960400.89 * t))
            - 0.28 * math.sin(d(318.3 + 6003.15 * t)) - 0.17 * math.sin(d(217.6 - 407332.21 * t)))
    par = (0.9508 + 0.0518 * math.cos(d(135.0 + 477198.87 * t)) + 0.0095 * math.cos(d(259.3 - 413335.36 * t))
           + 0.0078 * math.cos(d(235.7 + 890534.22 * t)) + 0.0028 * math.cos(d(269.9 + 954397.74 * t)))
    r = 6378.137 / math.sin(d(par))
    lam, beta, eps = d(lam), d(beta), d(23.439 - 1.3e-2 * t)
    x = math.cos(beta) * math.cos(lam)
    y = math.cos(eps) * math.cos(beta) * math.sin(lam) - math.sin(eps) * math.sin(beta)
    z = math.sin(eps) * math.cos(beta) * math.sin(lam) + math.cos(eps) * math.sin(beta)
    return (r * x, r * y, r * z)
