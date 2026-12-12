"""Database connectivity check (PostgreSQL / Supabase).

The app runs without a database; readiness reports the real status instead.
"""
import asyncio

from app.core.config import get_settings


def _check_sync(url: str) -> tuple[str, str | None]:
    import psycopg

    try:
        with psycopg.connect(url, connect_timeout=3) as conn:
            with conn.cursor() as cur:
                cur.execute("select 1")
                cur.fetchone()
                cur.execute(
                    "select count(*) from information_schema.tables "
                    "where table_schema='public' and table_name='mission_sessions'"
                )
                migrated = cur.fetchone()[0] == 1
        return ("ok" if migrated else "unmigrated", None)
    except Exception as exc:  # report, don't hide
        return ("error", f"{type(exc).__name__}: {exc}".splitlines()[0])


async def check_database() -> dict:
    url = get_settings().database_url
    if not url:
        return {"status": "not_configured", "detail": "DATABASE_URL is empty"}
    status, detail = await asyncio.to_thread(_check_sync, url)
    return {"status": status, "detail": detail}
