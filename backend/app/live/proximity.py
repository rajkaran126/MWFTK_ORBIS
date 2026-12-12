"""Live-monitoring presentation analytics on PUBLIC catalogue data (propagated SGP4 estimates only).

    nearest(...)        k nearest catalogued objects to the selection at the current UTC sample (scipy cKDTree)
    upcoming(...)       preliminary close-approach screening of the selection against the whole catalogue over the next
                        hours: vectorised SGP4 on a time grid, KD-tree-free per-step distance (n x T), local minima
                        refined with bounded Brent on SGP4. Public GP data has no covariance: NO Pc, NO CDM is produced.
    passes(...)         next passes over a ground observer: elevation scan + bisection of rise/set, peak refined by
                        golden-section search; sunlit flag from ORBIS's Sun model and a cylindrical Earth shadow.
                        Pattern inspired by God's Eye View `src/data/satellitePass.js` (MIT, pinned c4c9ecc3).
    ground_track(...)   sub-satellite latitude/longitude over one orbit (for the Earth-fixed ground track).
Accuracy is that of SGP4 from published elements (≈1 km at epoch, growing ~1-3 km/day in LEO).
"""
from __future__ import annotations

import math
import time
from datetime import datetime, timedelta, timezone

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.spatial import cKDTree

from app.live.elements import geodetic, jd_of
from app.orbital_physics.earth import gmst_rad, sun_unit_eci
from app.orbital_physics.sgp4_prop import precession_mod_to_j2000

R_E, WGS84_F = 6378.137, 1 / 298.257223563
DISCLAIMER = ("Preliminary screening of SGP4 estimates from public GP data. No covariance: no collision probability and no "
              "CDM are produced; not an operational conjunction assessment.")


def nearest(monitor, norad_id: int, k: int = 6) -> list[dict]:
    s = monitor._last
    i = monitor.index.get(norad_id)
    if s is None or i is None or not bool(s["ok"][i]):
        return []
    ok = np.where(s["ok"])[0]
    tree = cKDTree(s["r"][ok])
    d, j = tree.query(s["r"][i], k=min(k + 12, len(ok)))
    out = []
    for dist, jj in zip(np.atleast_1d(d), np.atleast_1d(j)):
        idx = int(ok[jj])
        if idx == i or dist < 0.5:  # skip the object itself and docked modules/vehicles sharing its elements
            continue
        e = monitor.entries[idx]
        out.append({"norad_id": e["norad_id"], "name": e["name"], "class": e["class"], "distance_km": round(float(dist), 2),
                    "relative_speed_km_s": round(float(np.linalg.norm(s["v"][idx] - s["v"][i])), 3),
                    "r_km": [round(float(c), 2) for c in s["r"][idx]]})
    return out[:k]


def _teme_states(monitor, t0: datetime, seconds: float, step: float):
    """Positions (n, T, 3) in TEME for every catalogued object on a uniform UTC grid (vectorised SGP4)."""
    jd, fr = jd_of(t0)
    offs = np.arange(0.0, seconds + 1e-9, step)
    e, r, _ = monitor.prop._arr.sgp4(np.full(offs.shape, jd), fr + offs / 86400.0)
    return offs, r, e


def upcoming(monitor, norad_id: int, hours: float = 24.0, step: float = 30.0, report_km: float = 50.0) -> dict:
    t_start = time.perf_counter()
    i = monitor.index.get(norad_id)
    if i is None or monitor.prop._arr is None:
        return {"events": [], "note": "object not in catalogue"}
    t0 = datetime.now(timezone.utc)
    offs, r, e = _teme_states(monitor, t0, hours * 3600, step)
    d = np.linalg.norm(r - r[i][None, :, :], axis=2)  # (n, T); frame-independent distances (TEME is fine)
    d[e != 0] = np.inf
    d[i] = np.inf
    sat_i = monitor.sets[i].satrec
    jd, fr = jd_of(t0)
    events, colocated = [], []
    finite = np.where(np.isfinite(d), d, np.nan)
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # rows where SGP4 failed at every sample are all-NaN
        dmax = np.nanmax(finite, axis=1)
    # Docked / formation objects share (nearly) the selection's elements: distance never exceeds 5 km in the window.
    # They are listed separately and are NOT reported as conjunctions.
    for j in np.where(np.isfinite(dmax) & (dmax < 5.0))[0]:
        ej = monitor.entries[j]
        colocated.append({"norad_id": ej["norad_id"], "name": ej["name"], "max_separation_km": round(float(dmax[j]), 3)})
    cand = np.where((np.min(d, axis=1) < report_km + 7.8 * 2 * step) & ~(np.isfinite(dmax) & (dmax < 5.0)))[0]
    for j in cand:
        row = d[j]
        mins = [k for k in range(1, len(row) - 1) if np.isfinite(row[k]) and row[k] < row[k - 1] and row[k] <= row[k + 1]]
        mins += [k for k in (0, len(row) - 1) if np.isfinite(row[k]) and row[k] < report_km]  # window edges
        sat_j = monitor.sets[j].satrec

        def dist(t, sat_j=sat_j):
            f = fr + t / 86400.0
            e1, r1, _ = sat_i.sgp4(jd, f)
            e2, r2, _ = sat_j.sgp4(jd, f)
            return math.dist(r1, r2) if e1 == 0 and e2 == 0 else float("inf")
        for k in mins:
            lo, hi = offs[max(0, k - 1)], offs[min(len(offs) - 1, k + 1)]
            res = minimize_scalar(dist, bounds=(lo, hi), method="bounded", options={"xatol": 0.01})
            if res.fun <= report_km and not any(ev["norad_id"] == monitor.entries[j]["norad_id"] and abs(ev["_t"] - res.x) < 2 * step for ev in events):
                ej = monitor.entries[j]
                tca = t0 + timedelta(seconds=float(res.x))
                f = fr + float(res.x) / 86400.0
                _, r1, v1 = sat_i.sgp4(jd, f)
                _, r2, v2 = sat_j.sgp4(jd, f)
                p1, p2 = _j2000(jd + f, r1), _j2000(jd + f, r2)
                lat, lon, alt = geodetic(((p1 + p2) / 2).tolist(), tca)  # where: midpoint of the two objects at closest approach
                events.append({"norad_id": ej["norad_id"], "name": ej["name"], "class": ej["class"],
                               "tca_utc": tca.isoformat(), "miss_km": round(float(res.fun), 3),
                               "rel_speed_km_s": round(float(np.linalg.norm(np.subtract(v1, v2))), 3),
                               "where": {"latitude_deg": round(float(lat), 2), "longitude_deg": round(float(lon), 2), "altitude_km": round(float(alt), 1)},
                               "r_a_tca_km": [round(float(c), 3) for c in p1], "r_b_tca_km": [round(float(c), 3) for c in p2],
                               "official": _official(monitor, monitor.entries[i], ej),
                               "element_ages_days": [monitor.entries[i]["epoch_age_days"], ej["epoch_age_days"]], "_t": float(res.x)})
    for ev in events:
        ev.pop("_t", None)
    events.sort(key=lambda x: x["miss_km"])
    return {"selected": norad_id, "window_hours": hours, "step_s": step, "report_threshold_km": report_km,
            "population": len(monitor.entries), "events": events[:100], "co_located": colocated, "computed_utc": t0.isoformat(),
            "seconds": round(time.perf_counter() - t_start, 3), "method": "vectorised SGP4 grid + bounded Brent refinement",
            "provenance": "propagated_estimate", "disclaimer": DISCLAIMER}


def _ecef_observer(lat, lon, h_km=0.0):
    la, lo = math.radians(lat), math.radians(lon)
    e2 = WGS84_F * (2 - WGS84_F)
    n = R_E / math.sqrt(1 - e2 * math.sin(la) ** 2)
    return np.array([(n + h_km) * math.cos(la) * math.cos(lo), (n + h_km) * math.cos(la) * math.sin(lo), (n * (1 - e2) + h_km) * math.sin(la)])


def _elevation(sat, jd, fr_t, obs, lat, lon):
    """Elevation (deg) of the satellite from the observer. TEME -> pseudo-Earth-fixed via GMST (nutation neglected)."""
    e, r, _ = sat.sgp4(jd, fr_t)
    if e != 0:
        return -90.0, None
    th = gmst_rad(jd + fr_t)
    x, y, z = r
    pef = np.array([x * math.cos(th) + y * math.sin(th), -x * math.sin(th) + y * math.cos(th), z])
    rho = pef - obs
    la, lo = math.radians(lat), math.radians(lon)
    up = np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
    return math.degrees(math.asin(np.dot(rho, up) / np.linalg.norm(rho))), np.array(r)


def passes(monitor, norad_id: int, lat: float, lon: float, hours: float = 24.0, min_elev: float = 10.0) -> dict:
    i = monitor.index.get(norad_id)
    if i is None:
        return {"passes": [], "note": "object not in catalogue"}
    sat = monitor.sets[i].satrec
    t0 = datetime.now(timezone.utc)
    jd, fr = jd_of(t0)
    obs = _ecef_observer(lat, lon)
    el = lambda t: _elevation(sat, jd, fr + t / 86400.0, obs, lat, lon)[0]  # noqa: E731
    out, step, t, prev = [], 30.0, 0.0, el(0.0)
    end = hours * 3600

    def bisect(a, b, rising):
        for _ in range(40):
            m = (a + b) / 2
            if (el(m) >= min_elev) == rising:
                b = m
            else:
                a = m
        return (a + b) / 2
    while t < end and len(out) < 10:
        t2 = min(end, t + step)
        cur = el(t2)
        if prev < min_elev <= cur:
            rise = bisect(t, t2, True)
            s = t2
            while s < end + 3600 and el(s) >= min_elev:
                s += step
            set_ = bisect(s - step, s, False)
            pk = minimize_scalar(lambda u: -el(u), bounds=(rise, set_), method="bounded")
            _, rpk = _elevation(sat, jd, fr + pk.x / 86400.0, obs, lat, lon)
            sun = np.array(sun_unit_eci(jd + fr + pk.x / 86400.0))
            m = np.array(precession_mod_to_j2000(jd + fr + pk.x / 86400.0))
            rj = m @ rpk if rpk is not None else None
            sunlit = None if rj is None else bool(np.dot(rj, sun) > 0 or np.linalg.norm(rj - np.dot(rj, sun) * sun) > R_E)
            out.append({"rise_utc": (t0 + timedelta(seconds=rise)).isoformat(), "peak_utc": (t0 + timedelta(seconds=float(pk.x))).isoformat(),
                        "set_utc": (t0 + timedelta(seconds=set_)).isoformat(), "max_elevation_deg": round(-float(pk.fun), 1),
                        "duration_s": round(set_ - rise, 1), "satellite_sunlit_at_peak": sunlit})
            t, prev = s, el(s)
            continue
        t, prev = t2, cur
    return {"selected": norad_id, "observer": {"lat_deg": lat, "lon_deg": lon}, "min_elevation_deg": min_elev, "window_hours": hours,
            "passes": out, "provenance": "propagated_estimate",
            "method": "SGP4 elevation scan (30 s) + bisection rise/set + bounded peak search; cylindrical Earth shadow"}


def ground_track(monitor, norad_id: int, samples: int = 180) -> list[list[float]]:
    i = monitor.index.get(norad_id)
    if i is None:
        return []
    sat = monitor.sets[i].satrec
    period = 86400.0 / max(monitor.sets[i].mean_motion_rev_day, 0.05)
    t0 = datetime.now(timezone.utc)
    jd, fr = jd_of(t0)
    pts = []
    for k in range(samples + 1):
        dt = min(period, 86400.0) * k / samples
        e, r, _ = sat.sgp4(jd, fr + dt / 86400.0)
        if e != 0:
            continue
        m = np.array(precession_mod_to_j2000(jd + fr + dt / 86400.0 + 69.184 / 86400.0))
        lat, lon, _ = geodetic(m @ np.array(r), t0 + timedelta(seconds=dt))
        pts.append([round(lat, 3), round(lon, 3)])
    return pts


def state_at(monitor, norad_id: int, t: datetime):
    """SGP4 position (km) and velocity (km/s) of one catalogued object at time t, ECI J2000 axes; None if unavailable."""
    i = monitor.index.get(norad_id)
    if i is None:
        return None
    jd, fr = jd_of(t)
    e, r, v = monitor.sets[i].satrec.sgp4(jd, fr)
    if e != 0:
        return None
    return _j2000(jd + fr, r).tolist(), _j2000(jd + fr, v).tolist()


def _official(monitor, a: dict, b: dict) -> dict | None:
    """Space-Track public conjunction (real Pc) for this pair, if one is published (the debris watch keeps the worst per object)."""
    for x, y in ((a, b), (b, a)):
        w = getattr(monitor, "watch_roles", {}).get(x["norad_id"])
        if w and w.get("partner") == y["name"]:
            return {"pc": w.get("pc"), "tca_utc": w.get("tca"), "tier": w.get("tier"), "source": "Space-Track public CDM"}
    return None


def _j2000(jd_full: float, r_teme) -> np.ndarray:
    m = np.array(precession_mod_to_j2000(jd_full + 69.184 / 86400.0))
    return m @ np.asarray(r_teme, dtype=float)


def pair_tca(monitor, a: int, b: int, hours: float = 24.0, step: float = 30.0) -> dict | None:
    """Closest approach between two catalogued objects over the next `hours` (SGP4 grid + bounded Brent)."""
    ia, ib = monitor.index.get(a), monitor.index.get(b)
    if ia is None or ib is None or ia == ib:
        return None
    sa, sb = monitor.sets[ia].satrec, monitor.sets[ib].satrec
    t0 = datetime.now(timezone.utc)
    jd, fr = jd_of(t0)
    offs = np.arange(0.0, hours * 3600 + 1e-9, step)
    ea, ra, va = sa.sgp4_array(np.full(offs.shape, jd), fr + offs / 86400.0)
    eb, rb, vb = sb.sgp4_array(np.full(offs.shape, jd), fr + offs / 86400.0)
    d = np.linalg.norm(ra - rb, axis=1)
    d[(ea != 0) | (eb != 0)] = np.inf
    if not np.isfinite(d).any():
        return None
    def dist(t):
        e1, r1, _ = sa.sgp4(jd, fr + t / 86400.0)
        e2, r2, _ = sb.sgp4(jd, fr + t / 86400.0)
        return math.dist(r1, r2) if e1 == 0 and e2 == 0 else float("inf")
    # A coarse grid can straddle the true minimum (15 km/s x 30 s = 450 km between samples): refine EVERY local minimum
    # that could hide a closer approach, then keep the best.
    vrel = float(np.nanmax(np.linalg.norm(va - vb, axis=1)[np.isfinite(d)])) if np.isfinite(d).any() else 15.0
    reach = float(np.min(d)) + vrel * step
    cands = [k for k in range(len(d)) if np.isfinite(d[k]) and d[k] <= reach and (k == 0 or d[k] <= d[k - 1]) and (k == len(d) - 1 or d[k] <= d[k + 1])]
    res = min((minimize_scalar(dist, bounds=(offs[max(0, k - 1)], offs[min(len(offs) - 1, k + 1)]), method="bounded", options={"xatol": 0.01})
               for k in cands), key=lambda r: r.fun)
    t = float(res.x)
    _, r1, v1 = sa.sgp4(jd, fr + t / 86400.0)
    _, r2, v2 = sb.sgp4(jd, fr + t / 86400.0)
    jt = jd + fr + t / 86400.0
    ea_, rr = monitor.entries[ia], monitor.entries[ib]
    # Dense samples near the minimum keep the two forecast arcs on their own TCA endpoints.
    def encounter_arc(sat):
        points = []
        for u in range(-16, 17):
            offset = t + math.copysign(60 * (u / 16) ** 2, u)
            err, r, _ = sat.sgp4(jd, fr + offset / 86400.0)
            if err:
                return []
            points.append([round(float(c), 3) for c in _j2000(jd + fr + offset / 86400.0, r)])
        return points

    return {"arc_a": encounter_arc(sa), "arc_b": encounter_arc(sb),
            "a": a, "b": b, "name_a": ea_["name"], "name_b": rr["name"], "tca_utc": (t0 + timedelta(seconds=t)).isoformat(), "tca_offset_s": t,
            "miss_km": round(float(res.fun), 3), "rel_speed_km_s": round(float(np.linalg.norm(np.subtract(v1, v2))), 3),
            "r_a_tca_km": [round(float(c), 3) for c in _j2000(jt, r1)], "r_b_tca_km": [round(float(c), 3) for c in _j2000(jt, r2)],
            "current_distance_km": round(float(d[0]), 2), "window_hours": hours,
            "where": dict(zip(("latitude_deg", "longitude_deg", "altitude_km"), (round(float(x), 2) for x in geodetic(
                ((_j2000(jt, r1) + _j2000(jt, r2)) / 2).tolist(), t0 + timedelta(seconds=t)))))}


def inspect(monitor, norad_ids: list[int], hours: float = 24.0) -> dict:
    t = time.perf_counter()
    ids = [n for n in dict.fromkeys(norad_ids) if n in monitor.index][:4]
    pairs = [p for i, a in enumerate(ids) for b in ids[i + 1:] if (p := pair_tca(monitor, a, b, hours))]
    pairs.sort(key=lambda p: p["miss_km"])
    epoch = datetime.now(timezone.utc)
    tracks = {str(n): monitor.track(n, epoch) for n in ids}
    return {"norad_ids": ids, "tracks": tracks, "pairs": pairs, "computed_utc": datetime.now(timezone.utc).isoformat(),
            "method": "pairwise SGP4 (30 s grid) + bounded Brent refinement over the next 24 h",
            "disclaimer": DISCLAIMER, "seconds": round(time.perf_counter() - t, 3)}
