"""Apply supabase/migrations/*.sql to DATABASE_URL (idempotent SQL). Usage: python scripts/apply-migrations.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.config import get_settings  # noqa: E402

import psycopg  # noqa: E402

url = get_settings().database_url
if not url:
    sys.exit("DATABASE_URL is not set (see .env.example)")
with psycopg.connect(url, autocommit=True) as conn:
    for f in sorted((ROOT / "supabase" / "migrations").glob("*.sql")):
        conn.execute(f.read_text(encoding="utf-8"))
        print("applied", f.name)
