"""Numerical state propagation with SciPy (used for hypothetical manoeuvre assessment).

Force model: central-body gravity, optionally plus the J2 zonal harmonic (Earth oblateness).
Integrator: DOP853 (8th-order Runge-Kutta), rtol 1e-11, atol 1e-9 km. Validated against the analytic
two-body solution and the analytic J2 nodal-regression rate (tests/physics).
"""
from __future__ import annotations

import numpy as np
from scipy.integrate import solve_ivp

from app.orbital_physics.twobody import MU_EARTH, R_EARTH

J2 = 1.08262668e-3  # EGM-96 / WGS-84


def _rhs(j2: bool):
    def f(_t, y):
        r = y[:3]
        rm = np.linalg.norm(r)
        a = -MU_EARTH * r / rm**3
        if j2:
            x, yy, z = r
            k = 1.5 * J2 * MU_EARTH * R_EARTH**2 / rm**5
            zr2 = 5 * z * z / (rm * rm)
            a = a + k * np.array([x * (zr2 - 1), yy * (zr2 - 1), z * (zr2 - 3)])
        return np.concatenate((y[3:], a))
    return f


def propagate_numeric(r0, v0, dt: float, j2: bool = False, samples: int = 0):
    """State after dt seconds. If samples > 0 also return (t, positions) on an even grid."""
    y0 = np.array([*r0, *v0], dtype=float)
    if dt == 0:
        return tuple(y0[:3]), tuple(y0[3:]), None
    t_eval = np.linspace(0, dt, samples + 1) if samples else None
    sol = solve_ivp(_rhs(j2), (0.0, dt), y0, method="DOP853", rtol=1e-11, atol=1e-9, t_eval=t_eval)
    if not sol.success:
        raise ArithmeticError(f"integration failed: {sol.message}")
    yf = sol.y[:, -1]
    track = (sol.t, sol.y[:3].T) if samples else None
    return tuple(yf[:3]), tuple(yf[3:]), track
