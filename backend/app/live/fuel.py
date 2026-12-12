"""Fuel used so far, estimated from an object's published orbit history (Space-Track gp_history).

Operators do not publish fuel levels. What IS public is every element set over time. Air drag only ever shrinks an
orbit slowly and smoothly; a sudden change in orbit size (semi-major axis) or tilt (inclination) between two
consecutive element sets is a manoeuvre. Each one is converted to a velocity change:
  * size change:  dv = v |da| / (2a)            (tangential burn, near-circular orbit; Gauss / vis-viva)
  * tilt change:  dv = 2 v sin(|di| / 2)         (plane change)
The total is a LOWER BOUND: burns that cancel between two element sets, eccentricity-only burns and burns smaller than
the element-set noise are invisible. Fuel mass then follows from the rocket equation with an assumed mass and Isp
(done in the browser, where both are editable). Method after the TLE manoeuvre-detection literature (e.g. ESA SDC9).
"""
from __future__ import annotations

import math
from datetime import datetime

import numpy as np

MU = 398600.4418  # km^3/s^2
FLOOR_DA_KM = 0.1  # smaller size changes are within element-set noise for most LEO objects
FLOOR_DI_DEG = 0.01


def _a_km(mean_motion_rev_day: float) -> float:
    n = mean_motion_rev_day * 2 * math.pi / 86400.0
    return (MU / n ** 2) ** (1 / 3)


def _threshold(x: np.ndarray, floor: float, k: float = 6.0) -> tuple[float, float]:
    med = float(np.median(x))
    mad = float(np.median(np.abs(x - med))) * 1.4826
    return med, max(floor, k * mad)


def detect(rows: list[dict]) -> dict:
    pts, seen = [], set()
    for r in rows:
        try:
            ep, n, inc = str(r["EPOCH"]), float(r["MEAN_MOTION"]), float(r["INCLINATION"])
        except (KeyError, TypeError, ValueError):
            continue
        if ep in seen or n <= 0:
            continue
        seen.add(ep)
        pts.append((ep, _a_km(n), inc))
    pts.sort()
    if len(pts) < 10:
        return {"element_sets": len(pts), "manoeuvres": [], "total_dv_m_s": 0.0, "note": "too few element sets to judge"}
    a = np.array([p[1] for p in pts])
    inc = np.array([p[2] for p in pts])
    da, di = np.diff(a), np.diff(inc)
    med_a, thr_a = _threshold(da, FLOOR_DA_KM)
    med_i, thr_i = _threshold(di, FLOOR_DI_DEG)
    flag = (np.abs(da - med_a) > thr_a) | (np.abs(di - med_i) > thr_i)
    out, k = [], 0
    while k < len(da):
        if not flag[k]:
            k += 1
            continue
        # One bad element set looks like a jump out and straight back: skip both steps.
        if k + 1 < len(da) and flag[k + 1] and abs(da[k] + da[k + 1] - 2 * med_a) < thr_a and abs(di[k] + di[k + 1] - 2 * med_i) < thr_i:
            k += 2
            continue
        am = (a[k] + a[k + 1]) / 2
        v = math.sqrt(MU / am) * 1000  # m/s
        dva = v * abs(da[k] - med_a) / (2 * am)
        dvi = 2 * v * math.sin(math.radians(abs(di[k] - med_i)) / 2) if abs(di[k] - med_i) > thr_i else 0.0
        out.append({"between_utc": [pts[k][0], pts[k + 1][0]], "delta_a_km": round(float(da[k]), 3),
                    "delta_i_deg": round(float(di[k]), 4), "dv_m_s": round(math.hypot(dva, dvi), 3),
                    "kind": "raise" if da[k] > 0 else "lower" if abs(da[k] - med_a) > thr_a else "plane change"})
        k += 1
    span = (datetime.fromisoformat(pts[-1][0]) - datetime.fromisoformat(pts[0][0])).total_seconds() / 86400
    return {"element_sets": len(pts), "first_utc": pts[0][0], "last_utc": pts[-1][0], "span_days": round(span, 1),
            "altitude_now_km": round(float(a[-1]) - 6378.137, 1), "manoeuvres": out,
            "total_dv_m_s": round(sum(m["dv_m_s"] for m in out), 3),
            "thresholds": {"delta_a_km": round(thr_a, 3), "delta_i_deg": round(thr_i, 4)}}
