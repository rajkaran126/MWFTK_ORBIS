"""Supabase persistence over its REST API (PostgREST), using SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY.

Every session log entry (predictions, decisions, link, LLUVIA, manoeuvres...) is saved to `simulation_events`
in the background, and the most recent ones are reloaded when the server starts, so the log survives restarts.
The tables come from supabase/migrations (run once in the Supabase SQL editor); RLS is enabled there so only
the secret key (server side) can read or write. Saving never blocks or breaks the mission: failures are kept
in a bounded buffer, retried, and reported in readiness.
"""
from __future__ import annotations

import asyncio

import httpx

from app.core.logging import get_logger

log = get_logger("supabase")
TABLE = "simulation_events"
MAX_BUFFER = 2000
FLUSH_S = 2.0


class SupabaseStore:
    def __init__(self, url: str, key: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.url = url.strip().rstrip("/")
        self._key = key.strip()
        self._transport = transport
        self.last_error: str | None = None
        self.saved = 0

    @property
    def configured(self) -> bool:
        return bool(self.url and self._key)

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=f"{self.url}/rest/v1", timeout=10.0, transport=self._transport,
                                 headers={"apikey": self._key, "Authorization": f"Bearer {self._key}"})

    async def check(self) -> tuple[str, str | None]:
        """("ok" | "unmigrated" | "error", detail)."""
        try:
            async with self._client() as c:
                r = await c.get(f"/{TABLE}", params={"select": "id", "limit": "1"})
        except httpx.HTTPError as exc:
            return "error", f"Supabase unreachable ({type(exc).__name__})"
        if r.status_code == 200:
            return "ok", f"Supabase ({self.saved} events saved this run)" + (f"; last error: {self.last_error}" if self.last_error else "")
        if r.status_code == 404 and "PGRST205" in r.text:
            return "unmigrated", "Supabase reachable, tables missing: run supabase/migrations/*.sql in the SQL editor"
        return "error", f"Supabase HTTP {r.status_code}: {r.text[:160]}"

    async def ensure_session(self, session_id: str) -> None:
        async with self._client() as c:
            r = await c.post("/mission_sessions", json={"id": session_id},
                             headers={"Prefer": "resolution=ignore-duplicates,return=minimal"})
            r.raise_for_status()

    async def insert_events(self, session_id: str, events: list[dict]) -> None:
        rows = [{"session_id": session_id, "generation": int(e.get("generation") or 0), "revision": int(e["event_id"]),
                 "event_type": str(e["kind"]), "payload": e} for e in events]
        async with self._client() as c:
            r = await c.post(f"/{TABLE}", json=rows, headers={"Prefer": "return=minimal"})
            r.raise_for_status()
        self.saved += len(rows)

    async def recent_events(self, session_id: str, limit: int = 200) -> list[dict]:
        async with self._client() as c:
            r = await c.get(f"/{TABLE}", params={"select": "payload", "session_id": f"eq.{session_id}",
                                                 "order": "id.desc", "limit": str(limit)})
            r.raise_for_status()
        return [row["payload"] for row in reversed(r.json())]


async def restore(store: SupabaseStore, sessions) -> None:
    """Reload recent events into each session's log (marked restored) and continue numbering after them."""
    for s in sessions:
        try:
            await store.ensure_session(s.session_id)
            old = await store.recent_events(s.session_id)
        except httpx.HTTPError as exc:
            store.last_error = f"restore failed ({type(exc).__name__})"
            log.warning(store.last_error)
            continue
        if old:
            top = max(int(e.get("event_id", 0)) for e in old)
            for i, e in enumerate(s.events, 1):  # this run's start-up entries continue after the restored ones
                e["event_id"] = top + i          # (same dicts as the save/broadcast queues, so renumbered there too)
            s._event_seq = top + len(s.events)
            s.events[:0] = [{**e, "restored": True} for e in old]


async def persist_loop(store: SupabaseStore, sessions) -> None:
    while True:
        await asyncio.sleep(FLUSH_S)
        for s in sessions:
            batch, s._persist = s._persist, []
            if not batch:
                continue
            try:
                await store.insert_events(s.session_id, batch)
                store.last_error = None
            except httpx.HTTPError as exc:
                store.last_error = f"save failed ({type(exc).__name__}); {len(batch)} events kept for retry"
                s._persist[:0] = batch
                del s._persist[:-MAX_BUFFER]
