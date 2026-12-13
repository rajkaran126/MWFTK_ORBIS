"""Earth orientation and Sun direction for rendering day/night consistently on every client.

* GMST: IAU-82 expression (Vallado eq. 3-47). UT1 is approximated by UTC (|UT1-UTC| < 0.9 s,
  i.e. < 0.004 deg of Earth rotation) — adequate for visualisation.
* Sun: low-precision solar ephemeris from the Astronomical Almanac (accuracy ~0.01 deg), returned as a
  unit vector in the same ECI (J2000 axes, mean equator) frame as the orbital states.
* Planets: JPL approximate Keplerian elements (Standish), J2000 axes. For visualisation only.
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


# JPL "Approximate Positions of the Planets", Table 1, valid 1800-2050 (https://ssd.jpl.nasa.gov/planets/approx_pos.html).
# a [au], e, I, L, longitude of perihelion, longitude of node [deg]; then the rates per Julian century.
_ELEMENTS = {
    "mercury": ((0.38709927, 0.20563593, 7.00497902, 252.25032350, 77.45779628, 48.33076593),
                (0.00000037, 0.00001906, -0.00594749, 149472.67411175, 0.16047689, -0.12534081)),
    "venus": ((0.72333566, 0.00677672, 3.39467605, 181.97909950, 131.60246718, 76.67984255),
              (0.00000390, -0.00004107, -0.00078890, 58517.81538729, 0.00268329, -0.27769418)),
    "earth": ((1.00000261, 0.01671123, -0.00001531, 100.46457166, 102.93768193, 0.0),  # Earth-Moon barycentre
              (0.00000562, -0.00004392, -0.01294668, 35999.37244981, 0.32327364, 0.0)),
    "mars": ((1.52371034, 0.09339410, 1.84969142, -4.55343205, -23.94362959, 49.55953891),
             (0.00001847, 0.00007882, -0.00813131, 19140.30268499, 0.44441088, -0.29257343)),
    "jupiter": ((5.20288700, 0.04838624, 1.30439695, 34.39644051, 14.72847983, 100.47390909),
                (-0.00011607, -0.00013253, -0.00183714, 3034.74612775, 0.21252668, 0.20469106)),
    "saturn": ((9.53667594, 0.05386179, 2.48599187, 49.95424423, 92.59887831, 113.66242448),
               (-0.00125060, -0.00050991, 0.00193609, 1222.49362201, -0.41897216, -0.28867794)),
    "uranus": ((19.18916464, 0.04725744, 0.77263783, 313.23810451, 170.95427630, 74.01692503),
               (-0.00196176, -0.00004397, -0.00242939, 428.48202785, 0.40805281, 0.04240589)),
    "neptune": ((30.06992276, 0.00859048, 1.77004347, -55.12002969, 44.96476227, 131.78422574),
                (0.00026291, 0.00005105, 0.00035372, 218.45945325, -0.32241464, -0.00508664)),
}


def _heliocentric_au(body: str, jd: float) -> tuple[float, float, float]:
    """Heliocentric position [au], ECI J2000 axes."""
    t = (jd - JD_J2000) / 36525.0
    a, e, inc, L, peri, node = (x + rate * t for x, rate in zip(*_ELEMENTS[body]))
    m = math.radians((L - peri + 180) % 360 - 180)
    E = m + e * math.sin(m)
    for _ in range(10):  # Newton: e <= 0.21, so this converges to rounding error
        E -= (E - e * math.sin(E) - m) / (1 - e * math.cos(E))
    xp, yp = a * (math.cos(E) - e), a * math.sqrt(1 - e * e) * math.sin(E)
    w, n, i = math.radians(peri - node), math.radians(node), math.radians(inc)
    cw, sw, cn, sn, ci, si = math.cos(w), math.sin(w), math.cos(n), math.sin(n), math.cos(i), math.sin(i)
    x = (cw * cn - sw * sn * ci) * xp + (-sw * cn - cw * sn * ci) * yp
    y = (cw * sn + sw * cn * ci) * xp + (-sw * sn + cw * cn * ci) * yp
    z = sw * si * xp + cw * si * yp
    eps = math.radians(23.43928)
    return (x, math.cos(eps) * y - math.sin(eps) * z, math.sin(eps) * y + math.cos(eps) * z)


def planets_eci_au(jd: float) -> dict[str, tuple[float, float, float]]:
    """Geocentric planet positions [au], ECI J2000 axes (light time and aberration neglected, < 0.02 deg)."""
    ex, ey, ez = _heliocentric_au("earth", jd)
    return {b: (p[0] - ex, p[1] - ey, p[2] - ez)
            for b in _ELEMENTS if b != "earth" for p in (_heliocentric_au(b, jd),)}


def sky_payload(jd: float) -> dict:
    """Earth rotation, Sun, Moon and planets at one instant, as sent to every renderer."""
    return {"gmst_rad": round(gmst_rad(jd), 7), "sun_eci": [round(c, 6) for c in sun_unit_eci(jd)],
            "moon_eci_km": [round(c, 1) for c in moon_eci_km(jd)],
            "planets_eci_au": {b: [round(c, 5) for c in p] for b, p in planets_eci_au(jd).items()}}
