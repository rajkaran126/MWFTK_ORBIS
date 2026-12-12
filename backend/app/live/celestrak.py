"""CelesTrak GP (OMM JSON) and SATCAT provider with provider-compliant caching.

Policy adapted from God's Eye View `server/providers/space/celestrak.js` (pinned c4c9ecc3c5ad6a9338bcd416d03473fb12fa6e11,
MIT, Copyright (c) 2026 Bilawal Sidhu — see THIRD_PARTY_NOTICES.md), re-implemented in Python for FastAPI:
  * OMM JSON (`gp.php?GROUP=<g>&FORMAT=json`) — the only GP format that carries six-digit catalogue numbers.
  * CelesTrak asks clients not to re-fetch GP data more often than about every 2 h: memory + disk cache, TTL 6 h for
    GP and 24 h for SATCAT, and a hard minimum interval of 2 h between network fetches of the same feed even when an
    operator forces a refresh.
  * Throttling (403/429) is per client, so it holds EVERY feed off (Retry-After honoured, else 1 h); any other failure
    holds off only that feed (15 min). On failure the freshest cached copy is served and marked stale.
  * Bodies are validated (an error page parses to zero records and is rejected) and capped at 16 MB.
Data: CelesTrak (celestrak.org), Dr. T.S. Kelso — US-government-origin data, citation requested.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import re
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

from app.core.logging import get_logger
from app.live.elements import parse_elements

log = get_logger("celestrak")

GP_URL = "https://celestrak.org/NORAD/elements/gp.php"
SATCAT_URL = "https://celestrak.org/satcat/records.php"
GP_TTL_S, SATCAT_TTL_S, MIN_INTERVAL_S = 6 * 3600, 24 * 3600, 2 * 3600
THROTTLE_HOLD_S, FAILURE_HOLD_S = 3600, 15 * 60
MAX_BYTES = 16 * 1024 * 1024
GROUP_RE = re.compile(r"^[A-Za-z0-9-]{1,40}$")
USER_AGENT = "ORBIS-mission-server (educational satellite monitoring; cached per CelesTrak guidance)"


@dataclass
class FeedResult:
    kind: str
    group: str
    body: str | None
    fetched_at: float | None   # when the body was obtained from CelesTrak (unix s)
    source: str                # network | memory | disk | stale | none
    error: str | None = None

    @property
    def age_s(self) -> float | None:
        return None if self.fetched_at is None else time.time() - self.fetched_at


def _retry_after(resp: httpx.Response) -> float:
    raw = (resp.headers.get("retry-after") or "").strip()
    if re.fullmatch(r"\d+(\.\d+)?", raw):
        return float(raw)
    try:
        return max(0.0, parsedate_to_datetime(raw).timestamp() - time.time())
    except (TypeError, ValueError):
        return THROTTLE_HOLD_S


class CelesTrak:
    def __init__(self, cache_dir: Path, transport: httpx.AsyncBaseTransport | None = None, now=time.time):
        self.dir = cache_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.transport, self.now = transport, now
        self.mem: dict[tuple[str, str], dict] = {}
        self.host_hold_until = 0.0
        self.feed_hold_until: dict[tuple[str, str], float] = {}
        self.last_attempt: dict[tuple[str, str], float] = {}
        self.locks: dict[tuple[str, str], asyncio.Lock] = {}

    def _path(self, kind, group) -> Path:
        return self.dir / f"{kind}-{group}.json"

    def _read_disk(self, kind, group) -> dict | None:
        try:
            d = json.loads(self._path(kind, group).read_text(encoding="utf-8"))
            return d if isinstance(d.get("body"), str) and isinstance(d.get("at"), (int, float)) else None
        except (OSError, ValueError):
            return None

    def _write_disk(self, kind, group, entry) -> None:
        tmp = self._path(kind, group).with_suffix(".tmp")
        tmp.write_text(json.dumps(entry), encoding="utf-8")
        tmp.replace(self._path(kind, group))  # atomic

    @staticmethod
    def _valid(kind, group, body: str) -> bool:
        if kind == "gp":
            return body.lstrip().startswith("[") and len(parse_elements(body, group)) > 0
        return body.startswith("OBJECT_NAME,")

    def status(self) -> dict:
        n = self.now()
        return {"throttled_until": self.host_hold_until if self.host_hold_until > n else None,
                "feeds_on_hold": {f"{k}:{g}": round(t - n) for (k, g), t in self.feed_hold_until.items() if t > n}}

    async def get(self, kind: str, group: str, force: bool = False) -> FeedResult:
        if kind not in ("gp", "satcat") or not GROUP_RE.match(group):
            raise ValueError(f"invalid feed {kind}:{group}")
        key = (kind, group)
        async with self.locks.setdefault(key, asyncio.Lock()):  # coalesce concurrent requests
            ttl = GP_TTL_S if kind == "gp" else SATCAT_TTL_S
            entry = self.mem.get(key) or self._read_disk(kind, group)
            if entry:
                self.mem[key] = entry
            n = self.now()
            fresh = entry is not None and n - entry["at"] < ttl
            recently = n - max(self.last_attempt.get(key, 0), entry["at"] if entry else 0) < MIN_INTERVAL_S
            held = n < max(self.host_hold_until, self.feed_hold_until.get(key, 0))
            if entry and (fresh and not force or recently or held):
                return FeedResult(kind, group, entry["body"], entry["at"], "memory" if fresh else "stale",
                                  None if fresh else ("provider on hold" if held else "minimum re-fetch interval (2 h) not reached"))
            if held:
                return FeedResult(kind, group, None, None, "none", "provider on hold after a failure")
            self.last_attempt[key] = n
            err = await self._fetch(kind, group)
            if isinstance(err, dict):
                self.mem[key] = err
                self._write_disk(kind, group, err)
                return FeedResult(kind, group, err["body"], err["at"], "network")
            log.warning("celestrak fetch failed", extra={"ctx": {"feed": f"{kind}:{group}", "error": err}})
            if entry:
                return FeedResult(kind, group, entry["body"], entry["at"], "stale", err)
            return FeedResult(kind, group, None, None, "none", err)

    async def _fetch(self, kind, group) -> dict | str:
        url = GP_URL if kind == "gp" else SATCAT_URL
        params = {"GROUP": group, "FORMAT": "json" if kind == "gp" else "CSV"}
        try:
            async with httpx.AsyncClient(transport=self.transport, timeout=30, headers={"User-Agent": USER_AGENT},
                                         follow_redirects=True) as c:
                async with c.stream("GET", url, params=params) as r:
                    if r.status_code in (403, 429):
                        self.host_hold_until = self.now() + _retry_after(r)
                        return f"throttled by CelesTrak (HTTP {r.status_code})"
                    if r.status_code != 200:
                        self.feed_hold_until[(kind, group)] = self.now() + FAILURE_HOLD_S
                        return f"HTTP {r.status_code}"
                    chunks, size = [], 0
                    async for ch in r.aiter_bytes():
                        size += len(ch)
                        if size > MAX_BYTES:
                            self.feed_hold_until[(kind, group)] = self.now() + FAILURE_HOLD_S
                            return "response larger than 16 MB"
                        chunks.append(ch)
            body = b"".join(chunks).decode("utf-8", errors="replace")
        except httpx.HTTPError as exc:
            self.feed_hold_until[(kind, group)] = self.now() + FAILURE_HOLD_S
            return f"{type(exc).__name__}: {exc}"
        if not self._valid(kind, group, body):
            self.feed_hold_until[(kind, group)] = self.now() + FAILURE_HOLD_S
            return "invalid response (no records)"
        return {"at": self.now(), "body": body, "url": f"{url}?GROUP={group}&FORMAT={params['FORMAT']}"}


def parse_satcat(body: str | None) -> dict[int, dict]:
    if not body:
        return {}
    out = {}
    for row in csv.DictReader(io.StringIO(body)):
        try:
            out[int(row["NORAD_CAT_ID"])] = {k: row.get(k) for k in ("OBJECT_NAME", "OBJECT_ID", "OBJECT_TYPE", "OPS_STATUS_CODE",
                                                                    "OWNER", "LAUNCH_DATE", "LAUNCH_SITE", "DECAY_DATE",
                                                                    "PERIOD", "INCLINATION", "APOGEE", "PERIGEE", "RCS")}
        except (KeyError, ValueError, TypeError):
            continue
    return out
