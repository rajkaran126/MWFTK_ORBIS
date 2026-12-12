"""Two-body (central-body gravity) propagation — the documented minimum physical model.

Frame and units (used everywhere on the server):
    * Earth-centred inertial frame, J2000/GCRF axes (no precession/nutation applied).
    * Position in km, velocity in km/s, time in seconds.
    * mu = 398600.4418 km^3/s^2 (WGS-84 / EGM-96 GM).
Perturbations (J2, drag, SRP) are NOT modelled here; SGP4 and numerical integration with
perturbations arrive in Phase 03 and are validated separately.

Propagation uses the universal-variable formulation with Lagrange f/g coefficients
(Vallado, "Fundamentals of Astrodynamics and Applications", Algorithm 8), which is non-singular
for circular and equatorial orbits.
"""
from __future__ import annotations

import math

MU_EARTH = 398600.4418  # km^3 / s^2
R_EARTH = 6378.137  # km, WGS-84 equatorial radius

Vec = tuple[float, float, float]


def dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def norm(a: Vec) -> float:
    return math.sqrt(dot(a, a))


def scale(a: Vec, k: float) -> Vec:
    return (a[0] * k, a[1] * k, a[2] * k)


def add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def unit(a: Vec) -> Vec:
    return scale(a, 1.0 / norm(a))


def _stumpff(psi: float) -> tuple[float, float]:
    if psi > 1e-6:
        s = math.sqrt(psi)
        return (1 - math.cos(s)) / psi, (s - math.sin(s)) / (s**3)
    if psi < -1e-6:
        s = math.sqrt(-psi)
        return (1 - math.cosh(s)) / psi, (math.sinh(s) - s) / (s**3)
    return 0.5, 1.0 / 6.0


def propagate(r0: Vec, v0: Vec, dt: float, mu: float = MU_EARTH) -> tuple[Vec, Vec]:
    """State after dt seconds (dt may be negative)."""
    if dt == 0:
        return r0, v0
    r0m, v0m = norm(r0), norm(v0)
    alpha = 2.0 / r0m - v0m * v0m / mu  # 1/a
    sqmu = math.sqrt(mu)
    if alpha > 1e-9:  # elliptical: reduce to within one period for robust convergence
        period = 2 * math.pi / (sqmu * alpha**1.5)
        dt = math.fmod(dt, period)
        if dt == 0:
            return r0, v0
        chi = sqmu * dt * alpha
    else:
        chi = sqmu * dt / r0m
    rv = dot(r0, v0) / sqmu
    for _ in range(60):
        psi = chi * chi * alpha
        c2, c3 = _stumpff(psi)
        r = chi * chi * c2 + rv * chi * (1 - psi * c3) + r0m * (1 - psi * c2)
        delta = (sqmu * dt - chi**3 * c3 - rv * chi * chi * c2 - r0m * chi * (1 - psi * c3)) / r
        chi += delta
        if abs(delta) < 1e-9:
            break
    else:  # pragma: no cover - indicates a numerical problem worth surfacing
        raise ArithmeticError("universal-variable propagation did not converge")
    psi = chi * chi * alpha
    c2, c3 = _stumpff(psi)
    r = chi * chi * c2 + rv * chi * (1 - psi * c3) + r0m * (1 - psi * c2)
    f = 1 - chi * chi / r0m * c2
    g = dt - chi**3 / sqmu * c3
    fdot = sqmu / (r * r0m) * chi * (psi * c3 - 1)
    gdot = 1 - chi * chi / r * c2
    return add(scale(r0, f), scale(v0, g)), add(scale(r0, fdot), scale(v0, gdot))


def orbital_summary(r: Vec, v: Vec, mu: float = MU_EARTH) -> dict:
    """Derived quantities for display (altitude above the equatorial radius — not geodetic)."""
    rm, vm = norm(r), norm(v)
    h = cross(r, v)
    energy = vm * vm / 2 - mu / rm
    a = -mu / (2 * energy) if energy < 0 else None
    inc = math.degrees(math.acos(max(-1.0, min(1.0, h[2] / norm(h)))))
    e_vec = sub(scale(cross(v, h), 1 / mu), scale(r, 1 / rm))
    return {
        "altitude_km": rm - R_EARTH,
        "speed_km_s": vm,
        "inclination_deg": inc,
        "eccentricity": norm(e_vec),
        "semi_major_axis_km": a,
        "period_s": 2 * math.pi * math.sqrt(a**3 / mu) if a else None,
    }


def circular_state(alt_km: float, inc_deg: float, raan_deg: float, arg_lat_deg: float) -> tuple[Vec, Vec]:
    """Circular orbit state from altitude, inclination, RAAN and argument of latitude."""
    rm = R_EARTH + alt_km
    vm = math.sqrt(MU_EARTH / rm)
    i, O, u = map(math.radians, (inc_deg, raan_deg, arg_lat_deg))
    cO, sO, ci, si, cu, su = math.cos(O), math.sin(O), math.cos(i), math.sin(i), math.cos(u), math.sin(u)
    r = (rm * (cO * cu - sO * su * ci), rm * (sO * cu + cO * su * ci), rm * su * si)
    v = (vm * (-cO * su - sO * cu * ci), vm * (-sO * su + cO * cu * ci), vm * cu * si)
    return r, v
