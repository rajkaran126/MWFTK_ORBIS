"""Authoritative live-monitoring service: ONE catalogue, ONE UTC clock, ONE set of SGP4 estimates for every client.

Separation of kinds (never mixed, every value carries its label):
    published_orbital_elements  CelesTrak OMM/TLE as published (epoch, element-set version)
    propagated_estimate         SGP4 position/velocity at a UTC instant computed by this server
    public_telemetry            values directly received from NASA ISSLive
    (historical CDMs, synthetic scenarios and hypothetical twin results stay in their own modules)
No collision probability or CDM is ever derived from this public catalogue data.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from datetime import datetime, timezone

import numpy as np

from app.core.logging import get_logger
from app.live.celestrak import CelesTrak, parse_satcat
from app.live.classify import CLASS_COLORS, classify
from app.live.elements import ElementSet, Propagator, geodetic, parse_elements
from app.live.iss_telemetry import IssTelemetry
from app.orbital_physics.earth import gmst_rad, moon_eci_km, sun_unit_eci

log = get_logger("live")

FRESH_DAYS, STALE_DAYS = 3.0, 7.0  # SGP4 error grows roughly 1-3 km/day from epoch for LEO
ATTRIBUTION = [
    {"source": "CelesTrak (celestrak.org), Dr. T.S. Kelso", "use": "GP element sets (OMM JSON) and SATCAT records",
     "terms": "US-government-origin data, no licence; citation requested"},
    {"source": "NASA ISSLive via Lightstreamer", "use": "ISS joint angles (opt-in)", "terms": "no published terms; off by default"},
    {"source": "God's Eye View (Bilawal Sidhu), MIT", "use": "adapted provider policy, parsing and classification code",
     "terms": "MIT — notice retained in THIRD_PARTY_NOTICES.md"},
]


def freshness(epoch: datetime, now: datetime) -> tuple[float, str]:
    age = (now - epoch).total_seconds() / 86400.0
    return age, ("future_epoch" if age < -1 else "fresh" if age < FRESH_DAYS else "aging" if age < STALE_DAYS else "stale")


class LiveMonitor:
    def __init__(self, provider: CelesTrak, groups: list[str], iss_enabled: bool, watch=None):
        self.provider, self.groups = provider, groups
        self.watch = watch  # optional async () -> (OMM rows, {norad_id: debris-watch role}); Space-Track debris watch
        self.watch_roles: dict[int, dict] = {}
        self.iss = IssTelemetry(iss_enabled)
        self.sets: list[ElementSet] = []
        self.index: dict[int, int] = {}
        self.entries: list[dict] = []
        self.version: str | None = None
        self.feeds: dict[str, dict] = {}
        self.prop = Propagator([])
        self.loaded_at: float | None = None
        self.loading = False
        self._last: dict | None = None

    # ------------------------------------------------------------------ catalogue
    async def refresh(self, force: bool = False) -> dict:
        self.loading = True
        try:
            by_id: dict[int, ElementSet] = {}
            groups_of: dict[int, list[str]] = {}
            satcat: dict[int, dict] = {}
            for g in self.groups:
                gp = await self.provider.get("gp", g, force)
                sc = await self.provider.get("satcat", g, force)
                sets = parse_elements(gp.body, g) if gp.body else []
                self.feeds[g] = {"group": g, "records": len(sets), "source": gp.source, "fetched_at": gp.fetched_at,
                                 "age_s": None if gp.age_s is None else round(gp.age_s), "error": gp.error,
                                 "satcat_source": sc.source, "satcat_error": sc.error}
                satcat.update(parse_satcat(sc.body))
                for s in sets:
                    groups_of.setdefault(s.norad_id, []).append(g)
                    if s.norad_id not in by_id or s.epoch_utc > by_id[s.norad_id].epoch_utc:
                        by_id[s.norad_id] = s  # newest element set per object
            if self.watch is not None:  # objects in upcoming Space-Track debris conjunctions, added if not already loaded
                try:
                    rows, self.watch_roles = await self.watch()
                except Exception as exc:  # the debris watch must never break the catalogue
                    log.warning("debris watch unavailable: %s", type(exc).__name__)
                    rows = []
                ws = parse_elements(json.dumps(rows), "debris-watch") if rows else []
                self.feeds["debris-watch"] = {"group": "debris-watch", "records": len(ws), "source": "Space-Track gp (cached hourly)",
                                              "fetched_at": None, "age_s": None, "error": None, "satcat_source": None, "satcat_error": None}
                for s in ws:
                    groups_of.setdefault(s.norad_id, []).append("debris-watch")
                    if s.norad_id not in by_id or s.epoch_utc > by_id[s.norad_id].epoch_utc:
                        by_id[s.norad_id] = s
            sets = sorted(by_id.values(), key=lambda s: (s.norad_id != 25544, s.name))
            now = datetime.now(timezone.utc)
            entries = []
            for s in sets:
                meta = satcat.get(s.norad_id)
                cls = classify(s.norad_id, s.name, groups_of[s.norad_id][0], meta,
                               int(s.cospar_id[:4]) if s.cospar_id else None, now.year)
                age, fresh = freshness(s.epoch_utc, now)
                entries.append({"norad_id": s.norad_id, "name": s.name, "class": cls, "groups": groups_of[s.norad_id],
                                "cospar_id": s.cospar_id or (meta or {}).get("OBJECT_ID"),
                                "element_set": {"format": s.source_format, "epoch_utc": s.epoch_utc.isoformat(),
                                                "version": f"{s.source_format}@{s.epoch_utc.strftime('%Y%m%dT%H%M%S')}",
                                                "mean_motion_rev_day": round(s.mean_motion_rev_day, 6),
                                                "eccentricity": s.satrec.ecco, "inclination_deg": round(math.degrees(s.satrec.inclo), 4)},
                                "epoch_age_days": round(age, 3), "freshness": fresh,
                                "satcat": None if meta is None else {k: meta.get(k) for k in ("OBJECT_TYPE", "OPS_STATUS_CODE", "OWNER", "LAUNCH_DATE", "LAUNCH_SITE", "RCS")},
                                "provenance": "published_orbital_elements",
                                "debris_watch": self.watch_roles.get(s.norad_id)})
            self.sets, self.entries = sets, entries
            self.index = {s.norad_id: i for i, s in enumerate(sets)}
            self.prop = Propagator(sets)
            digest = hashlib.sha256("|".join(f"{e['norad_id']}:{e['element_set']['version']}" for e in entries).encode()).hexdigest()[:10]
            self.version = f"cat-{digest}" if entries else None
            self.loaded_at = time.time()
            log.info("live catalogue loaded", extra={"ctx": {"objects": len(entries), "version": self.version}})
            return self.meta()
        finally:
            self.loading = False

    def meta(self) -> dict:
        counts: dict[str, int] = {}
        fresh: dict[str, int] = {}
        for e in self.entries:
            counts[e["class"]] = counts.get(e["class"], 0) + 1
            fresh[e["freshness"]] = fresh.get(e["freshness"], 0) + 1
        return {"catalogue_version": self.version, "objects": len(self.entries), "classes": counts, "class_colors": CLASS_COLORS,
                "freshness": fresh, "freshness_rule": f"element epoch age: fresh < {FRESH_DAYS:g} d, aging < {STALE_DAYS:g} d, stale beyond",
                "feeds": list(self.feeds.values()), "provider": self.provider.status(), "loaded_at": self.loaded_at,
                "loading": self.loading, "attribution": ATTRIBUTION,
                "debris_watch": {"objects": sum(1 for e in self.entries if e.get("debris_watch")),
                                 "source": "Space-Track cdm_public (upcoming debris conjunctions) + gp elements",
                                 "note": "Highlight = object in an upcoming debris conjunction; Pc is Space-Track's published value."}}

    def entry(self, norad_id: int) -> dict | None:
        i = self.index.get(norad_id)
        return None if i is None else self.entries[i]

    def search(self, query: str = "", cls: str | None = None, limit: int = 50) -> list[dict]:
        q = query.strip().lower()
        out = []
        for e in self.entries:
            if cls and e["class"] != cls:
                continue
            if q and not (q in e["name"].lower() or q == str(e["norad_id"]) or (e["cospar_id"] or "").lower() == q):
                continue
            out.append(e)
            if len(out) >= limit:
                break
        return out

    # ------------------------------------------------------------------ states
    def compute(self, t: datetime | None = None) -> dict:
        """SGP4 estimates for every catalogued object at one UTC instant (shared by all clients)."""
        t = t or datetime.now(timezone.utc)
        ids, r, v, ok = self.prop.states(t)
        jd = t.timestamp() / 86400.0 + 2440587.5
        self._last = {"utc": t.isoformat(), "unix": t.timestamp(), "catalogue_version": self.version,
                      "ids": ids, "r": r, "v": v, "ok": ok,
                      "orientation": {"gmst_rad": round(gmst_rad(jd), 7), "sun_eci": [round(c, 6) for c in sun_unit_eci(jd)],
                                      "moon_eci_km": [round(c, 1) for c in moon_eci_km(jd)]}}
        return self._last

    def state_payload(self, selected: int | None) -> dict | None:
        s = self._last
        if s is None or self.version is None:
            return None
        pos = np.where(s["ok"][:, None], np.round(s["r"], 3), np.nan)
        vel = np.where(s["ok"][:, None], np.round(s["v"], 5), np.nan)
        return {"utc": s["utc"], "unix": s["unix"], "catalogue_version": s["catalogue_version"], **s["orientation"],
                "provenance": "propagated_estimate", "method": "SGP4 (published elements) -> TEME -> J2000 (IAU-76 precession)",
                "r_km": [None if math.isnan(x) else x for x in pos.ravel().tolist()],
                "v_km_s": [None if math.isnan(x) else x for x in vel.ravel().tolist()],
                "selected": self.estimate(selected) if selected is not None else None,
                "iss_telemetry": self.iss.snapshot() if selected == 25544 else {"status": self.iss.status()},
                "nearest": _nearest(self, selected) if selected is not None else []}

    def estimate(self, norad_id: int) -> dict | None:
        """Estimated state of one object at the last computed instant, with geodetic altitude and speed."""
        i, s = self.index.get(norad_id), self._last
        if i is None or s is None or not bool(s["ok"][i]):
            return None
        r, v = s["r"][i].tolist(), s["v"][i].tolist()
        t = datetime.fromisoformat(s["utc"])
        lat, lon, alt = geodetic(r, t)
        e = self.entries[i]
        return {"norad_id": norad_id, "name": e["name"], "utc": s["utc"], "provenance": "propagated_estimate",
                "r_km": [round(c, 3) for c in r], "v_km_s": [round(c, 5) for c in v], "frame": "ECI (J2000 axes)",
                "latitude_deg": round(lat, 4), "longitude_deg": round(lon, 4), "altitude_km": round(alt, 2),
                "speed_km_s": round(float(np.linalg.norm(v)), 4), "element_set_version": e["element_set"]["version"],
                "epoch_age_days": round((t - datetime.fromisoformat(e["element_set"]["epoch_utc"])).total_seconds() / 86400, 3),
                "freshness": e["freshness"],
                "accuracy_note": "SGP4 estimate from published elements: typically ~1 km at epoch, growing by ~1-3 km per day "
                                 "for LEO; not an observed position."}

    def track(self, norad_id: int, t: datetime | None = None) -> list[list[float]]:
        i = self.index.get(norad_id)
        if i is None:
            return []
        period = 86400.0 / max(self.sets[i].mean_motion_rev_day, 0.05)
        return self.prop.track(i, t or datetime.now(timezone.utc), min(period, 86400.0))


def _nearest(monitor, selected):
    from app.live.proximity import nearest
    return nearest(monitor, selected)
