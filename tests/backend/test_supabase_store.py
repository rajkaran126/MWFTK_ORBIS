import asyncio
import json

import httpx

from app.database.supabase import SupabaseStore, persist_loop, restore
from app.sessions.manager import SessionManager


class FakeSupabase:
    def __init__(self, migrated=True):
        self.rows, self.migrated, self.fail_next = [], migrated, False

    def handler(self, req: httpx.Request):
        assert req.headers["apikey"] == "sb_secret_test" and req.headers["authorization"] == "Bearer sb_secret_test"
        table = req.url.path.rsplit("/", 1)[-1]
        if not self.migrated:
            return httpx.Response(404, json={"code": "PGRST205", "message": "Could not find the table"})
        if self.fail_next:
            self.fail_next = False
            return httpx.Response(503, json={})
        if req.method == "POST":
            if table == "simulation_events":
                self.rows += json.loads(req.content)
            return httpx.Response(201)
        if "session_id" in req.url.params:
            sel = [r for r in self.rows if r["session_id"] == req.url.params["session_id"][3:]]
            return httpx.Response(200, json=[{"payload": r["payload"]} for r in reversed(sel)][: int(req.url.params["limit"])])
        return httpx.Response(200, json=[])


def _store(fake):
    return SupabaseStore("https://x.supabase.co/", "sb_secret_test", httpx.MockTransport(fake.handler))


def test_check_reports_ok_and_unmigrated():
    assert asyncio.run(_store(FakeSupabase()).check())[0] == "ok"
    st, detail = asyncio.run(_store(FakeSupabase(migrated=False)).check())
    assert st == "unmigrated" and "migrations" in detail
    assert not SupabaseStore("", "").configured


def test_events_are_saved_retried_and_restored_after_restart():
    fake = FakeSupabase()
    store = _store(fake)
    s = SessionManager("vyoma-default").default
    s.log("PREDICTION_GENERATED", "event 294")
    fake.fail_next = True  # first save fails: the batch is kept and retried

    async def run(seconds):
        t = asyncio.create_task(persist_loop(store, [s]))
        await asyncio.sleep(seconds)
        t.cancel()
    import app.database.supabase as S
    S.FLUSH_S = 0.01
    asyncio.run(run(0.1))
    assert [r["event_type"] for r in fake.rows][-1] == "PREDICTION_GENERATED" and s._persist == []

    s2 = SessionManager("vyoma-default").default  # a fresh server
    asyncio.run(restore(store, [s2]))
    n_old = len(fake.rows)
    assert [e["kind"] for e in s2.events[:n_old]] == [r["event_type"] for r in fake.rows] and all(e["restored"] for e in s2.events[:n_old])
    ids = [e["event_id"] for e in s2.events] + [s2.log("LINK_PAIRED", "x")["event_id"]]
    assert ids == sorted(set(ids))  # unique and increasing across the restart
