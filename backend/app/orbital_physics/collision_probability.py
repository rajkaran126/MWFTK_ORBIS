"""Short-encounter (2-D) collision probability — computed ONLY when the physical inputs exist.

Method (Foster/Chan family, evaluated by direct numerical quadrature):
    1. Combine the two objects' position covariances (assumed uncorrelated) in ECI.
    2. Project onto the encounter plane (perpendicular to the relative velocity at TCA).
    3. Integrate the 2-D Gaussian of the relative position over the combined hard-body disc.

Assumptions (checked or stated): rectilinear relative motion during the encounter (high relative speed),
Gaussian position errors, constant covariance across the encounter, spherical hard bodies.
If covariance or object-size information is missing, the function returns None: miss distance alone is
never converted into a probability.
"""
from __future__ import annotations

import math

import numpy as np

from app.orbital_physics.twobody import Vec, cross, unit

MIN_REL_SPEED_KM_S = 0.5  # below this the short-encounter assumption is not defensible
METHOD = "2-D short-encounter Gaussian (Foster/Chan family), polar quadrature 96x192 over the hard-body disc"


def _rtn_matrix(r: Vec, v: Vec) -> np.ndarray:
    R = np.array(unit(r))
    N = np.array(unit(cross(r, v)))
    T = np.cross(N, R)
    return np.column_stack((R, T, N))


def collision_probability(rp: Vec, vp: Vec, rs: Vec, vs: Vec, sigma_p_rtn_km, sigma_s_rtn_km,
                          hard_body_radius_km: float | None) -> dict:
    """Return {"value": Pc | None, "method", "note", ...}. value is None when inputs are insufficient."""
    if sigma_p_rtn_km is None or sigma_s_rtn_km is None or not hard_body_radius_km:
        return {"value": None, "method": None,
                "note": "Collision probability unavailable — insufficient physical inputs (covariance and/or object size)."}
    d = np.array(rs) - np.array(rp)
    dv = np.array(vs) - np.array(vp)
    speed = float(np.linalg.norm(dv))
    if speed < MIN_REL_SPEED_KM_S:
        return {"value": None, "method": None,
                "note": f"Collision probability unavailable — relative speed {speed:.2f} km/s too low for the short-encounter method."}
    Mp, Ms = _rtn_matrix(rp, vp), _rtn_matrix(rs, vs)
    C = Mp @ np.diag(np.square(sigma_p_rtn_km)) @ Mp.T + Ms @ np.diag(np.square(sigma_s_rtn_km)) @ Ms.T
    z = dv / speed
    x = d - np.dot(d, z) * z
    x = x / np.linalg.norm(x) if np.linalg.norm(x) > 1e-12 else unit_perp(z)
    y = np.cross(z, x)
    P = np.vstack((x, y))
    C2 = P @ C @ P.T
    m = P @ d
    inv = np.linalg.inv(C2)
    det = float(np.linalg.det(C2))
    R = float(hard_body_radius_km)
    nr, nt = 96, 192
    rr = (np.arange(nr) + 0.5) * R / nr
    tt = (np.arange(nt) + 0.5) * 2 * math.pi / nt
    RR, TT = np.meshgrid(rr, tt, indexing="ij")
    px, py = RR * np.cos(TT) - m[0], RR * np.sin(TT) - m[1]
    q = inv[0, 0] * px * px + 2 * inv[0, 1] * px * py + inv[1, 1] * py * py
    dens = np.exp(-0.5 * q) / (2 * math.pi * math.sqrt(det))
    pc = float(np.sum(dens * RR) * (R / nr) * (2 * math.pi / nt))
    sig = np.sqrt(np.linalg.eigvalsh(C2))
    return {"value": pc, "method": METHOD, "hard_body_radius_km": R, "rel_speed_km_s": speed,
            "encounter_plane_sigma_km": [float(sig[0]), float(sig[1])],
            "note": "Computed from SYNTHETIC scenario covariance and object sizes; valid only under the stated assumptions."}


def unit_perp(z: np.ndarray) -> np.ndarray:
    a = np.array([1.0, 0.0, 0.0]) if abs(z[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    p = np.cross(z, a)
    return p / np.linalg.norm(p)
