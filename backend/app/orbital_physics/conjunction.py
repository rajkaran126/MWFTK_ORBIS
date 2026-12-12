"""Closest-approach (TCA) estimation between two propagated objects.

Method: sample the range on a coarse grid (step << half the synodic period) to bracket every local
minimum, then refine each bracket with bounded Brent minimisation (xatol 1e-4 s). This avoids the
error of picking the minimum from coarse frame samples. Returns the global minimum in the window.
"""
from __future__ import annotations

import math
from typing import Callable

from scipy.optimize import minimize_scalar

from app.orbital_physics.twobody import Vec, cross, dot, norm, sub, unit

StateFn = Callable[[float], tuple[Vec, Vec]]


def rtn_components(r_p: Vec, v_p: Vec, d: Vec) -> tuple[float, float, float]:
    """Express relative position d in the primary's radial / transverse(in-track) / normal frame."""
    R = unit(r_p)
    N = unit(cross(r_p, v_p))
    T = cross(N, R)
    return dot(d, R), dot(d, T), dot(d, N)


def find_tca(primary: StateFn, secondary: StateFn, t0: float, t1: float, step: float = 20.0) -> dict:
    def rng(t: float) -> float:
        return norm(sub(secondary(t)[0], primary(t)[0]))

    n = max(2, int(math.ceil((t1 - t0) / step)))
    ts = [t0 + (t1 - t0) * i / n for i in range(n + 1)]
    ds = [rng(t) for t in ts]
    candidates = [0, n] + [i for i in range(1, n) if ds[i] <= ds[i - 1] and ds[i] <= ds[i + 1]]
    best = None
    for i in candidates:
        lo, hi = ts[max(0, i - 1)], ts[min(n, i + 1)]
        res = minimize_scalar(rng, bounds=(lo, hi), method="bounded", options={"xatol": 1e-4})
        if best is None or res.fun < best[1]:
            best = (float(res.x), float(res.fun))
    tca, miss = best
    rp, vp = primary(tca)
    rs, vs = secondary(tca)
    d, dv = sub(rs, rp), sub(vs, vp)
    return {
        "tca_s": tca,
        "miss_km": miss,
        "rel_speed_km_s": norm(dv),
        "rtn_km": rtn_components(rp, vp, d),
        "r_primary_km": rp,
        "r_secondary_km": rs,
        "window_s": [t0, t1],
        "method": f"coarse {step:.0f}s scan + bounded Brent refinement (xatol 1e-4 s)",
        "at_window_edge": tca <= t0 + 1e-3 or tca >= t1 - 1e-3,
    }
