"""Orbital element parsing (CelesTrak OMM JSON and TLE text) and vectorised SGP4 states in VYOMA's ECI frame.

Parsing rules adapted from God's Eye View `src/sources/orbitalElements.js` (pinned commit c4c9ecc3c5ad6a9338bcd416d03473fb12fa6e11):
OMM JSON is preferred because only OMM carries catalogue numbers above 99999; TLE text is still accepted;
a record without a catalogue number or epoch is skipped without dropping the records that follow.
Original work Copyright (c) 2026 Bilawal Sidhu, MIT License (see THIRD_PARTY_NOTICES.md).

SGP4 itself is the `sgp4` library (Vallado et al.); TEME -> J2000 reuses VYOMA's existing conversion
(app.orbital_physics.sgp4_prop). Nothing here invents a state: every position is an SGP4 estimate from
published elements, and is labelled as such.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np
from sgp4 import omm as sgp4_omm
from sgp4.api import Satrec, SatrecArray

from app.orbital_physics.earth import gmst_rad
from app.orbital_physics.sgp4_prop import precession_mod_to_j2000

WGS84_A, WGS84_F = 6378.137, 1 / 298.257223563


@dataclass
class ElementSet:
    norad_id: int
    name: str
    epoch_utc: datetime
    source_format: str            # "OMM" | "TLE"
    group: str
    satrec: Satrec
    cospar_id: str | None = None
    raw: dict = field(default_factory=dict)  # OMM fields or {"line1","line2"} (published data, kept verbatim)

    @property
    def mean_motion_rev_day(self) -> float:
        return self.satrec.no_kozai * 720.0 / math.pi


def _epoch(text: str) -> datetime:
    t = text.strip().rstrip("Z")
    if "." not in t:
        t += ".000000"
    return datetime.strptime(t, "%Y-%m-%dT%H:%M:%S.%f").replace(tzinfo=timezone.utc)


def parse_omm_json(body: str, group: str) -> list[ElementSet]:
    try:
        records = json.loads(body)
    except json.JSONDecodeError:
        return []
    if not isinstance(records, list):
        return []
    out = []
    for r in records:
        if not isinstance(r, dict) or not isinstance(r.get("NORAD_CAT_ID"), int) or not isinstance(r.get("EPOCH"), str):
            continue
        try:
            fields = {k: str(v) for k, v in r.items()}
            ep = _epoch(fields["EPOCH"])
            fields["EPOCH"] = ep.strftime("%Y-%m-%dT%H:%M:%S.%f")
            sat = Satrec()
            sgp4_omm.initialize(sat, fields)
        except (KeyError, ValueError):
            continue
        cid = str(r.get("OBJECT_ID", "")).strip()
        out.append(ElementSet(r["NORAD_CAT_ID"], str(r.get("OBJECT_NAME", "")).strip(), ep, "OMM", group, sat,
                              cid if re.fullmatch(r"\d{4}-\d{3}[A-Z]{1,3}", cid) else None, r))
    return out


def parse_tle_text(body: str, group: str) -> list[ElementSet]:
    lines = [l.rstrip() for l in body.splitlines() if l.strip()]
    out, i = [], 0
    while i < len(lines):
        if lines[i].startswith("1 ") and i + 1 < len(lines) and lines[i + 1].startswith("2 "):
            name, l1, l2, i = "", lines[i], lines[i + 1], i + 2
        elif i + 2 < len(lines) and lines[i + 1].startswith("1 ") and lines[i + 2].startswith("2 "):
            name, l1, l2, i = lines[i].removeprefix("0 ").strip(), lines[i + 1], lines[i + 2], i + 3
        else:
            i += 1
            continue
        try:
            sat = Satrec.twoline2rv(l1, l2)
        except Exception:
            continue
        yr = sat.epochyr + (2000 if sat.epochyr < 57 else 1900)
        ep = datetime(yr, 1, 1, tzinfo=timezone.utc).timestamp() + (sat.epochdays - 1) * 86400
        out.append(ElementSet(sat.satnum, name, datetime.fromtimestamp(ep, timezone.utc), "TLE", group, sat, None,
                              {"line1": l1, "line2": l2}))
    return out


def parse_elements(body: str, group: str) -> list[ElementSet]:
    return parse_omm_json(body, group) if body.lstrip().startswith("[") else parse_tle_text(body, group)


def jd_of(t: datetime) -> tuple[float, float]:
    jd = t.timestamp() / 86400.0 + 2440587.5
    whole = math.floor(jd - 0.5) + 0.5
    return whole, jd - whole


class Propagator:
    """Vectorised SGP4 for a catalogue version. States are ECI (J2000 axes), km and km/s."""

    def __init__(self, sets: list[ElementSet]):
        self.sets = sets
        self.ids = np.array([s.norad_id for s in sets], dtype=np.int64)
        self._arr = SatrecArray([s.satrec for s in sets]) if sets else None

    def states(self, t: datetime):
        if self._arr is None:
            return self.ids, np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0, dtype=bool)
        jd, fr = jd_of(t)
        e, r, v = self._arr.sgp4(np.array([jd]), np.array([fr]))
        r, v, ok = r[:, 0, :], v[:, 0, :], (e[:, 0] == 0)
        m = np.array(precession_mod_to_j2000(jd + fr + 69.184 / 86400.0))
        return self.ids, r @ m.T, v @ m.T, ok & np.all(np.isfinite(r), axis=1)

    def track(self, idx: int, t0: datetime, seconds: float, samples: int = 180) -> list[list[float]]:
        """Predicted path of one object (published elements + SGP4) — a forecast, not observed positions."""
        sat = self.sets[idx].satrec
        jd, fr = jd_of(t0)
        frs = fr + np.linspace(0, seconds, samples + 1) / 86400.0
        e, r, _ = sat.sgp4_array(np.full(frs.shape, jd), frs)
        m = np.array(precession_mod_to_j2000(jd + fr + 69.184 / 86400.0))
        pts = r @ m.T
        return [[round(float(c), 2) for c in p] for p, err in zip(pts, e) if err == 0]


def geodetic(r_eci, t: datetime) -> tuple[float, float, float]:
    """Latitude, longitude (deg) and WGS-84 ellipsoidal altitude (km) of an ECI position (iterative, pole-safe)."""
    jd = t.timestamp() / 86400.0 + 2440587.5
    th = gmst_rad(jd)
    m = np.array(precession_mod_to_j2000(jd + 69.184 / 86400.0))
    x, y, z = m.T @ np.asarray(r_eci, dtype=float)  # J2000 -> mean-of-date (nutation neglected, ~20 arcsec)
    xe, ye = x * math.cos(th) + y * math.sin(th), -x * math.sin(th) + y * math.cos(th)
    lon = math.atan2(ye, xe)
    p = math.hypot(xe, ye)
    e2 = WGS84_F * (2 - WGS84_F)
    lat = math.atan2(z, p * (1 - e2))
    alt = 0.0
    for _ in range(5):
        n = WGS84_A / math.sqrt(1 - e2 * math.sin(lat) ** 2)
        lat = math.atan2(z, p * (1 - e2 * n / (n + alt)))
        # singularity-free height (valid at the poles, unlike p / cos(lat) - N)
        alt = p * math.cos(lat) + z * math.sin(lat) - WGS84_A * math.sqrt(1 - e2 * math.sin(lat) ** 2)
    return math.degrees(lat), math.degrees(lon), alt
