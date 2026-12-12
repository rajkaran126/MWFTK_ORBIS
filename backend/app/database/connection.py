"""Database connectivity check: Supabase (SUPABASE_URL + key, preferred) or plain PostgreSQL (DATABASE_URL).

The app runs without a database; readiness reports the real status instead.
`check_database()` returns a status mapping with one of:
`"ok"`, `"unmigrated"`, `"not_configured"`, or `"error"`.
"""
import asyncio

from app.core.config import get_settings

_MIGRATION_SENTINEL_TABLE = "mission_sessions"
_DEFAULT_CONNECT_TIMEOUT_S = 3


def _check_sync(url: str) -> tuple[str, str | None]:
    """Verify PostgreSQL connectivity and whether the initial schema is applied."""
    import psycopg

    try:
        with psycopg.connect(url, connect_timeout=_DEFAULT_CONNECT_TIMEOUT_S) as conn:
            with conn.cursor() as cur:
                cur.execute("select 1")
                cur.fetchone()
                cur.execute(
                    "select count(*) from information_schema.tables "
                    "where table_schema='public' and table_name=%s",
                    (_MIGRATION_SENTINEL_TABLE,),
                )
                migrated = cur.fetchone()[0] == 1
        return ("ok" if migrated else "unmigrated", None)
    except Exception as exc:  # report, don't hide
        return ("error", f"{type(exc).__name__}: {exc}".splitlines()[0])


_store = None


def get_store():
    """The process-wide Supabase store (configured or not)."""
    global _store
    if _store is None:
        from app.database.supabase import SupabaseStore
        s = get_settings()
        _store = SupabaseStore(s.supabase_url, s.supabase_service_role_key)
    return _store


async def check_database() -> dict[str, str | None]:
    """Return the current database readiness status without raising on connection errors."""
    store = get_store()
    if store.configured:
        status, detail = await store.check()
        return {"status": status, "detail": detail}
    url = get_settings().database_url
    if not url:
        return {"status": "not_configured", "detail": "neither SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY nor DATABASE_URL is set"}
    status, detail = await asyncio.to_thread(_check_sync, url)
    return {"status": status, "detail": detail}
