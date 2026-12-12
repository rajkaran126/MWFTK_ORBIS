"""Phase 09G: secondary conjunction screening for multi-object SYNTHETIC scenarios (KD-tree + Brent refinement).

Population: deterministic synthetic objects (seeded from the scenario id) on circular orbits 450-650 km, plus a few
PLANTED objects constructed to pass near the primary at known times (so detection is reproducible and testable).
None of these objects exist; they are labelled synthetic everywhere.

Algorithm (per time sample t_k on [t0, t1], step h):
    1. analytic two-body positions of every population object;
    2. scipy cKDTree over the population; query_ball_point around the primary with radius
       R = report_km + v_rel_max * h / 2  (so no approach closer than report_km can fall between samples);
    3. for each flagged object, bounded Brent refinement of |r_s(t) - r_p(t)| on [t_k - h, t_k + h];
    4. keep refined minima below report_km (several minima per object are possible).
Validated against brute-force pairwise distances (tests). Limitations: two-body motion; synthetic population; screening
is a preliminary filter, never a safety guarantee; no covariance -> no Pc for secondary approaches.
"""
from __future__ import annotations

import math
import time

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.spatial import cKDTree

from app.orbital_physics.twobody import MU_EARTH, R_EARTH, add, circular_state, cross, norm, propagate, scale, sub, unit

V_REL_MAX = 15.6  # km/s, head-on LEO upper bound


def planted(primary_at, t_close: float, miss_km: float, crossing_deg: float, name: str) -> dict:
    """Object built to pass `miss_km` (radially) from the primary at t_close, crossing at `crossing_deg`."""
    r, v = primary_at(t_close)
    rh, hh = unit(r), unit(cross(r, v))
    bh = cross(rh, hh)
    th = math.radians(crossing_deg)
    h2 = add(scale(hh, math.cos(th)), scale(bh, math.sin(th)))
    rs = add(r, scale(rh, miss_km))
    vs = scale(unit(cross(h2, unit(rs))), math.sqrt(MU_EARTH / norm(rs)))
    r0, v0 = propagate(rs, vs, -t_close)
    return {"id": name, "r0": r0, "v0": v0, "planted": {"t_close_s": t_close, "design_miss_km": miss_km}}


def population(scenario_id: str, primary_at, n: int = 400) -> list[dict]:
    seed = sum(ord(c) for c in scenario_id) * 7919
    rng = np.random.default_rng(seed)
    objs = []
    for i in range(n):
        r0, v0 = circular_state(alt_km=float(rng.uniform(450, 650)), inc_deg=float(rng.uniform(0, 100)),
                                raan_deg=float(rng.uniform(0, 360)), arg_lat_deg=float(rng.uniform(0, 360)))
        objs.append({"id": f"SYN-POP-{i:03d}", "r0": r0, "v0": v0, "planted": None})
    for k, (t, m, c) in enumerate(((900.0, 6.0, 70.0), (1600.0, 18.0, 110.0), (3000.0, 0.9, 45.0))):
        objs.append(planted(primary_at, t, m, c, f"SYN-PLANT-{k}"))
    return objs


def _positions(objs, t):
    return np.array([propagate(o["r0"], o["v0"], t)[0] for o in objs])


def screen(primary_at, objs, t0: float, t1: float, report_km: float = 25.0, step: float = 10.0, use_kdtree: bool = True) -> dict:
    t_start = time.perf_counter()
    radius = report_km + V_REL_MAX * step / 2
    times = np.arange(t0, t1 + 1e-9, step)
    flagged: dict[int, list[float]] = {}
    pairs_checked = 0
    for t in times:
        P = _positions(objs, t)
        rp = np.array(primary_at(t)[0])
        if use_kdtree:
            idx = cKDTree(P).query_ball_point(rp, radius)
        else:
            idx = list(np.where(np.linalg.norm(P - rp, axis=1) <= radius)[0])
        pairs_checked += len(objs) if not use_kdtree else len(idx)
        for i in idx:
            flagged.setdefault(int(i), []).append(float(t))
    events = []
    for i, ts in flagged.items():
        o = objs[i]
        dist = lambda t, o=o: norm(sub(propagate(o["r0"], o["v0"], t)[0], primary_at(t)[0]))  # noqa: E731
        seen = []
        for t in ts:
            lo, hi = max(t0, t - step), min(t1, t + step)
            r = minimize_scalar(dist, bounds=(lo, hi), method="bounded", options={"xatol": 1e-3})
            if r.fun <= report_km and not any(abs(r.x - s) < step for s in seen):
                seen.append(float(r.x))
                events.append({"object_id": o["id"], "tca_s": float(r.x), "miss_km": float(r.fun),
                               "planted": o["planted"], "provenance": "synthetic_population"})
    events.sort(key=lambda e: e["miss_km"])
    return {"events": events, "population": len(objs), "interval_s": [t0, t1], "step_s": step, "search_radius_km": radius,
            "report_threshold_km": report_km, "samples": int(len(times)), "flagged_objects": len(flagged),
            "seconds": time.perf_counter() - t_start, "method": "cKDTree ball query per sample + bounded Brent refinement"
            if use_kdtree else "brute-force distances per sample + bounded Brent refinement",
            "assumptions": "Two-body motion for all objects; synthetic population; no covariance (no Pc). "
                           "Preliminary screening only — not a complete safety guarantee."}
