"""NASA's public ISS telemetry (ISSLive, served by Lightstreamer) — joint angles for the ISS model.

Protocol handling (TLCP update decoding, the station-clock signal check, the feed's year-less time stamp, the retry
ladder) is ported from God's Eye View `server/providers/space/issTelemetry.js` (pinned
c4c9ecc3c5ad6a9338bcd416d03473fb12fa6e11). Original work Copyright (c) 2026 Bilawal Sidhu, MIT License
(full notice in THIRD_PARTY_NOTICES.md).

OFF BY DEFAULT, like upstream: the feed publishes no terms of use, so ORBIS contacts it only when the operator sets
ORBIS_ISS_TELEMETRY_ENABLED=1, holds at most ONE connection for the whole server, and only while live monitoring is
active. Nothing is stored. Values are labelled `public_telemetry` — directly received, never estimated.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from urllib.parse import quote, unquote

from app.core.logging import get_logger

log = get_logger("iss-telemetry")

FEED_URL = "wss://push.lightstreamer.com/lightstreamer"
FEED_PROTOCOL = "TLCP-2.4.0.lightstreamer.com"
ADAPTER_SET = "ISSLIVE"
CLIENT_ID = "mgQkwtwdysogQz2BJ4Ji%20kOj2Bg"  # the id Lightstreamer assigns to custom TLCP clients (from upstream)
SIGNAL_ITEM = "TIME_000001"
SIGNAL_CLASS = "24"
# item -> (joint key used by the ORBIS ISS model, human label)
ITEMS = {
    "S0000004": ("sarj_port", "Port SARJ (alpha)"), "S0000003": ("sarj_stbd", "Starboard SARJ (alpha)"),
    "P4000007": ("bga_2a", "Array 2A beta"), "P4000008": ("bga_4a", "Array 4A beta"),
    "P6000008": ("bga_2b", "Array 2B beta"), "P6000007": ("bga_4b", "Array 4B beta"),
    "S4000007": ("bga_1a", "Array 1A beta"), "S4000008": ("bga_3a", "Array 3A beta"),
    "S6000008": ("bga_1b", "Array 1B beta"), "S6000007": ("bga_3b", "Array 3B beta"),
    "S0000002": ("trrj_port", "Port radiator (TRRJ)"), "S0000001": ("trrj_stbd", "Starboard radiator (TRRJ)"),
    SIGNAL_ITEM: ("station_clock", "Station clock (signal)"),
}
ITEM_ORDER = list(ITEMS)
FIELDS = ("TimeStamp", "Value", "Status.Class")
SIGNAL_STALE_S, RETRY_LADDER_S, HANDSHAKE_TIMEOUT_S = 20.0, (5, 15, 60, 300), 10.0


def feed_time_ms(hours: float, now_ms: float) -> float | None:
    """Feed stamp (hours since the day before Jan 1, no year) -> epoch ms; steps back a year if it would be future."""
    if not isinstance(hours, (int, float)) or hours < 0:
        return None
    year = datetime.fromtimestamp(now_ms / 1000, timezone.utc).year
    base = datetime(year, 1, 1, tzinfo=timezone.utc).timestamp() * 1000 - 86_400_000
    at = base + hours * 3_600_000
    if at > now_ms + 86_400_000:
        base = datetime(year - 1, 1, 1, tzinfo=timezone.utc).timestamp() * 1000 - 86_400_000
        at = base + hours * 3_600_000
    return at


def parse_tlcp_update(line: str, previous: dict[int, list], field_count: int):
    """Decode `U,<sub>,<item>,<f1|f2|...>`: '' unchanged, '#' null, '$' empty, '^n' n unchanged, else %-encoded."""
    if not line.startswith("U,"):
        return None
    parts = line.split(",", 3)
    if len(parts) < 4 or not parts[2].isdigit() or int(parts[2]) < 1:
        return None
    item = int(parts[2])
    prev = previous.get(item, [])
    fields: list = []
    for raw in parts[3].split("|"):
        if len(fields) >= field_count:
            return None
        if raw == "":
            fields.append(prev[len(fields)] if len(fields) < len(prev) else None)
        elif raw == "#":
            fields.append(None)
        elif raw == "$":
            fields.append("")
        elif raw[0] == "^":
            if not raw[1:].isdigit() or int(raw[1:]) < 1 or len(fields) + int(raw[1:]) > field_count:
                return None
            for _ in range(int(raw[1:])):
                fields.append(prev[len(fields)] if len(fields) < len(prev) else None)
        else:
            fields.append(unquote(raw))
    return (item, fields) if len(fields) == field_count else None


class IssTelemetry:
    def __init__(self, enabled: bool):
        self.enabled = enabled
        self.values: dict[str, dict] = {}
        self.raw: dict[int, list] = {}
        self.status_detail = "disabled (set ORBIS_ISS_TELEMETRY_ENABLED=1; the feed publishes no terms of use)" if not enabled else "idle"
        self.signal_at: float | None = None
        self.last_frame: float | None = None
        self._task: asyncio.Task | None = None
        self.failures = 0

    def status(self) -> str:
        if not self.enabled:
            return "disabled"
        if self._task is None:
            return "idle"
        if self.signal_at and time.time() - self.signal_at < SIGNAL_STALE_S:
            return "live"
        return "no_signal" if self.last_frame else "connecting"

    def snapshot(self) -> dict:
        return {"enabled": self.enabled, "status": self.status(), "detail": self.status_detail,
                "provenance": "public_telemetry", "source": "NASA ISSLive via Lightstreamer (public subset)",
                "joints": {ITEMS[k][0]: {**v, "label": ITEMS[k][1]} for k, v in self.values.items() if k != SIGNAL_ITEM},
                "signal_age_s": None if self.signal_at is None else round(time.time() - self.signal_at, 1)}

    def start(self) -> None:
        if self.enabled and self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None
            self.status_detail = "idle (live monitoring off)"

    def on_line(self, line: str, ws_send) -> None:
        if line.startswith("CONOK,"):
            ws_send("control\r\nLS_reqId=1&LS_op=add&LS_subId=1&LS_mode=MERGE"
                    f"&LS_group={quote(' '.join(ITEM_ORDER))}&LS_schema={quote(' '.join(FIELDS))}&LS_snapshot=true")
            return
        if line.split(",", 1)[0] in ("CONERR", "END", "LOOP", "REQERR"):
            raise ConnectionError(line[:80])
        upd = parse_tlcp_update(line, self.raw, len(FIELDS))
        if not upd:
            return
        item, fields = upd
        self.raw[item] = fields
        name = ITEM_ORDER[item - 1] if item <= len(ITEM_ORDER) else None
        if name is None:
            return
        self.last_frame = time.time()
        if name == SIGNAL_ITEM:
            if fields[2] == SIGNAL_CLASS:
                self.signal_at = time.time()
            return
        try:
            val = float(fields[1])
        except (TypeError, ValueError):
            return
        try:
            stamp = feed_time_ms(float(fields[0]), time.time() * 1000)
        except (TypeError, ValueError):
            stamp = None
        self.values[name] = {"value_deg": val, "feed_time_ms": stamp, "received_at": time.time()}

    async def _run(self) -> None:
        import websockets
        while True:
            try:
                self.status_detail = "connecting to NASA ISSLive"
                async with websockets.connect(FEED_URL, subprotocols=[FEED_PROTOCOL], open_timeout=HANDSHAKE_TIMEOUT_S,
                                              max_size=64 * 1024) as ws:
                    pending: list[str] = []
                    await ws.send(f"create_session\r\nLS_adapter_set={ADAPTER_SET}&LS_cid={CLIENT_ID}&LS_send_sync=false&LS_cause=api")
                    started = time.time()
                    async for data in ws:
                        for line in str(data).split("\r\n"):
                            if line:
                                self.on_line(line, pending.append)
                        while pending:
                            await ws.send(pending.pop(0))
                        if time.time() - started > 60:
                            self.failures = 0
                        self.status_detail = "connected"
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.status_detail = f"feed unavailable: {type(exc).__name__}: {str(exc)[:80]}"
                log.warning("iss telemetry connection ended", extra={"ctx": {"error": self.status_detail}})
            await asyncio.sleep(RETRY_LADDER_S[min(self.failures, len(RETRY_LADDER_S) - 1)])
            self.failures += 1
