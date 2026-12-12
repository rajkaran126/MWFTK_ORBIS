"""Space-Track.org public CDM provider (class `cdm_public`), read-only, with a disk cache and conservative throttling.

  * Login: POST https://www.space-track.org/ajaxauth/login (identity, password) -> session cookie; credentials come only
    from .env (SPACETRACK_IDENTITY / SPACETRACK_PASSWORD) and are never logged or sent to the browser.
  * Query: /basicspacedata/query/class/cdm_public/CREATED/>now-<days>/orderby/CREATED desc/format/json
  * Space-Track's published API limits are < 30 requests/minute and < 300/hour; this client fetches at most once per
    hour (MIN_INTERVAL) and otherwise serves the cached copy, marked with its age.
These are CURRENT public CDMs (provenance "authorized_current_cdm"), kept separate from the historical ESA Kelvins
events the models were trained on; their field set differs, so they are displayed, never fed to the Kelvins models.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import httpx

from app.core.config import REPO_ROOT, get_settings
from app.core.logging import get_logger

log = get_logger("spacetrack")
BASE = "https://www.space-track.org"
CACHE = REPO_ROOT / "data" / "raw" / "spacetrack" / "cdm_public.json"
MIN_INTERVAL = 3600.0  # seconds between network fetches


class SpaceTrackError(RuntimeError):
    pass


def _read_cache(path: Path = CACHE) -> dict | None:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return None
    return None


async def fetch_cdm_public(path: Path = CACHE) -> dict:
    """Return {"fetched_utc_epoch", "query_days", "rows", "stale", "age_s"}; network at most once per MIN_INTERVAL."""
    st = get_settings()
    cached = _read_cache(path)
    if cached and time.time() - cached["fetched_utc_epoch"] < MIN_INTERVAL:
        return {**cached, "stale": False, "age_s": time.time() - cached["fetched_utc_epoch"]}
    if not st.spacetrack_configured:
        raise SpaceTrackError("Space-Track is not configured: set SPACETRACK_IDENTITY and SPACETRACK_PASSWORD in .env")
    q = f"/basicspacedata/query/class/cdm_public/CREATED/%3Enow-{int(st.spacetrack_cdm_days)}/orderby/CREATED%20desc/format/json"
    try:
        async with httpx.AsyncClient(base_url=BASE, timeout=60, headers={"User-Agent": "orbis-research-client"}) as c:
            r = await c.post("/ajaxauth/login", data={"identity": st.spacetrack_identity, "password": st.spacetrack_password})
            if r.status_code != 200 or "Failed" in r.text:
                raise SpaceTrackError("Space-Track login failed (check the credentials in .env)")
            r = await c.get(q)
            r.raise_for_status()
            rows = r.json()
            await c.get("/ajaxauth/logout")
    except (httpx.HTTPError, ValueError) as exc:
        if cached:
            log.warning("Space-Track fetch failed (%s); serving cached copy", type(exc).__name__)
            return {**cached, "stale": True, "age_s": time.time() - cached["fetched_utc_epoch"]}
        raise SpaceTrackError(f"Space-Track fetch failed: {type(exc).__name__}") from exc
    if not isinstance(rows, list):
        raise SpaceTrackError("unexpected Space-Track response (not a list of CDMs)")
    out = {"fetched_utc_epoch": time.time(), "query_days": st.spacetrack_cdm_days, "rows": rows}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out), encoding="utf-8")
    log.info("Space-Track cdm_public: %d CDMs cached", len(rows))
    return {**out, "stale": False, "age_s": 0.0}


GP_CACHE = REPO_ROOT / "data" / "raw" / "spacetrack" / "gp_debris_watch.json"


async def fetch_gp(norad_ids: list[int], path: Path = GP_CACHE) -> list[dict]:
    """Current published element sets (class gp, OMM JSON) for the given objects, one query, cached for MIN_INTERVAL.
    NORAD_CAT_ID is returned as an int so the records parse exactly like CelesTrak OMM JSON."""
    ids = sorted({int(i) for i in norad_ids})[:500]
    cached = _read_cache(path)
    if cached and cached.get("ids") == ids and time.time() - cached["fetched_utc_epoch"] < MIN_INTERVAL:
        return cached["rows"]
    st = get_settings()
    if not ids or not st.spacetrack_configured:
        return cached["rows"] if cached else []
    q = f"/basicspacedata/query/class/gp/NORAD_CAT_ID/{','.join(map(str, ids))}/format/json"
    try:
        async with httpx.AsyncClient(base_url=BASE, timeout=60, headers={"User-Agent": "orbis-research-client"}) as c:
            r = await c.post("/ajaxauth/login", data={"identity": st.spacetrack_identity, "password": st.spacetrack_password})
            if r.status_code != 200 or "Failed" in r.text:
                raise SpaceTrackError("Space-Track login failed (check the credentials in .env)")
            r = await c.get(q)
            r.raise_for_status()
            rows = r.json()
            await c.get("/ajaxauth/logout")
    except (httpx.HTTPError, ValueError, SpaceTrackError) as exc:
        log.warning("Space-Track gp fetch failed (%s)", type(exc).__name__)
        return cached["rows"] if cached else []
    rows = [{**x, "NORAD_CAT_ID": int(x["NORAD_CAT_ID"])} for x in rows if isinstance(x, dict) and str(x.get("NORAD_CAT_ID", "")).isdigit()]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fetched_utc_epoch": time.time(), "ids": ids, "rows": rows}), encoding="utf-8")
    return rows


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


MIRROR_WINDOW_S = 600


def _secs(t: str) -> float:
    from datetime import datetime
    return datetime.fromisoformat(t.replace(" ", "T")[:19]).timestamp()


def group_events(rows: list[dict]) -> list[dict]:
    """Group public CDMs into conjunction events: same object pair (either order) and the same TCA to the second.
    Space-Track publishes each conjunction from both objects' side and updates it over time. The two mirrored copies of
    one update carry the same Pc and range but CREATED times up to about a minute apart, so a copy with the same Pc and
    range within MIRROR_WINDOW_S of the previous kept update is dropped. Events are sorted by latest Pc (highest first)."""
    ev: dict[tuple, dict] = {}
    for r in rows:
        a, b = sorted([(str(r.get("SAT_1_ID")), r.get("SAT_1_NAME"), r.get("SAT1_OBJECT_TYPE")),
                       (str(r.get("SAT_2_ID")), r.get("SAT_2_NAME"), r.get("SAT2_OBJECT_TYPE"))])
        key = (a[0], b[0], str(r.get("TCA", ""))[:19])
        e = ev.setdefault(key, {"object_a": {"norad_id": a[0], "name": a[1], "type": a[2]},
                                "object_b": {"norad_id": b[0], "name": b[1], "type": b[2]},
                                "tca": str(r.get("TCA", "")), "updates": {}})
        e["updates"][str(r.get("CREATED", ""))[:19]] = {"created": str(r.get("CREATED", "")), "pc": _num(r.get("PC")),
                                                         "min_rng": _num(r.get("MIN_RNG")),
                                                         "emergency_reportable": r.get("EMERGENCY_REPORTABLE") == "Y"}
    out = []
    for e in ev.values():
        hist = []
        for u in sorted(e.pop("updates").values(), key=lambda u: u["created"]):
            p = hist[-1] if hist else None
            if p and (p["pc"], p["min_rng"]) == (u["pc"], u["min_rng"]) and _secs(u["created"]) - _secs(p["created"]) <= MIRROR_WINDOW_S:
                continue  # mirrored copy of the same update
            hist.append(u)
        last = hist[-1]
        out.append({**e, "n_updates": len(hist), "latest_pc": last["pc"], "latest_min_rng": last["min_rng"],
                    "max_pc": max((u["pc"] for u in hist if u["pc"] is not None), default=None),
                    "involves_debris": "DEBRIS" in (e["object_a"]["type"], e["object_b"]["type"]), "history": hist})
    return sorted(out, key=lambda e: -(e["latest_pc"] or 0))


HISTORY_DIR = REPO_ROOT / "data" / "raw" / "spacetrack" / "history"
HISTORY_MAX_AGE = 86400.0  # one gp_history query per object per day at most (Space-Track asks for sparing use)


async def fetch_history(norad_id: int, days: int = 365, folder: Path = HISTORY_DIR) -> dict:
    """Every element set Space-Track published for one object over the last `days` (class gp_history), cached per object."""
    path = folder / f"{int(norad_id)}_{int(days)}.json"
    cached = _read_cache(path)
    if cached and time.time() - cached["fetched_utc_epoch"] < HISTORY_MAX_AGE:
        return cached
    st = get_settings()
    if not st.spacetrack_configured:
        if cached:
            return cached
        raise SpaceTrackError("Space-Track is not configured (SPACETRACK_IDENTITY / SPACETRACK_PASSWORD in .env)")
    q = (f"/basicspacedata/query/class/gp_history/NORAD_CAT_ID/{int(norad_id)}/EPOCH/%3Enow-{int(days)}"
         "/orderby/EPOCH%20asc/format/json")
    try:
        async with httpx.AsyncClient(base_url=BASE, timeout=90, headers={"User-Agent": "orbis-research-client"}) as c:
            r = await c.post("/ajaxauth/login", data={"identity": st.spacetrack_identity, "password": st.spacetrack_password})
            if r.status_code != 200 or "Failed" in r.text:
                raise SpaceTrackError("Space-Track login failed (check the credentials in .env)")
            r = await c.get(q)
            r.raise_for_status()
            rows = r.json()
            await c.get("/ajaxauth/logout")
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Space-Track gp_history fetch failed (%s)", type(exc).__name__)
        if cached:
            return cached
        raise SpaceTrackError(f"Space-Track history unavailable ({type(exc).__name__})") from None
    keep = ("EPOCH", "MEAN_MOTION", "INCLINATION", "ECCENTRICITY", "OBJECT_NAME")
    out = {"fetched_utc_epoch": time.time(), "norad_id": int(norad_id), "days": int(days),
           "rows": [{k: x.get(k) for k in keep} for x in rows if isinstance(x, dict)]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out), encoding="utf-8")
    return out
