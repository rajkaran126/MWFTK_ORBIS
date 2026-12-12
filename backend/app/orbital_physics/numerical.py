"""Numerical state propagation with SciPy (Cowell's method: direct integration of the equations of motion).

Frame: ECI (J2000 axes); units km, km/s, s. Constants: MU_EARTH 398600.4418 km^3/s^2, R_EARTH 6378.137 km, J2 1.08262668e-3.
Force models: "two_body" (central gravity) or "j2" (central gravity + J2 zonal harmonic). No drag, SRP or third bodies.
Integrators: DOP853 (default, 8th-order Dormand-Prince, rtol 1e-11, atol 1e-9 km) and RK45 (comparison).
Validated against the analytic two-body solution, the analytic J2 nodal-regression rate and a tolerance-convergence
study (tests/physics). Time is simulation seconds: results never depend on rendering frame rate.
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


def integrate(r0, v0, t0: float, t1: float, force: str = "two_body", method: str = "DOP853", rtol: float = 1e-11,
              atol: float = 1e-9):
    """Dense Cowell solution on [t0, t1]; returns a callable t -> (r, v). Raises on integrator failure."""
    if force not in ("two_body", "j2") or method not in ("DOP853", "RK45"):
        raise ValueError("force must be two_body|j2 and method DOP853|RK45")
    y0 = np.array([*r0, *v0], dtype=float)
    if t1 <= t0:
        return lambda t: (tuple(y0[:3]), tuple(y0[3:]))
    sol = solve_ivp(_rhs(force == "j2"), (t0, t1), y0, method=method, rtol=rtol, atol=atol, dense_output=True)
    if not sol.success:
        raise ArithmeticError(f"integration failed: {sol.message}")

    def state(t: float):
        y = sol.sol(min(max(t, t0), t1))
        return tuple(y[:3]), tuple(y[3:])
    state.nfev = sol.nfev  # type: ignore[attr-defined]
    return state
