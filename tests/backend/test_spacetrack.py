import json
import time

import pytest

from app.live import spacetrack as ST


def test_not_configured_raises_without_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(ST.get_settings(), "spacetrack_identity", "")
    with pytest.raises(ST.SpaceTrackError, match="not configured"):
        import asyncio
        asyncio.run(ST.fetch_cdm_public(path=tmp_path / "none.json"))


def test_fresh_cache_is_served_without_network(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"fetched_utc_epoch": time.time() - 60, "query_days": 3, "rows": [{"CDM_ID": "1"}]}))
    import asyncio
    d = asyncio.run(ST.fetch_cdm_public(path=p))
    assert d["rows"] == [{"CDM_ID": "1"}] and not d["stale"] and d["age_s"] < 120


def test_group_events_merges_mirrored_copies_and_updates():
    base = {"TCA": "2026-12-12T12:27:58.159000", "EMERGENCY_REPORTABLE": "Y"}
    a = {"SAT_1_ID": "1", "SAT_1_NAME": "SAT A", "SAT1_OBJECT_TYPE": "PAYLOAD", "SAT_2_ID": "2", "SAT_2_NAME": "DEB B", "SAT2_OBJECT_TYPE": "DEBRIS"}
    mirror = {"SAT_1_ID": "2", "SAT_1_NAME": "DEB B", "SAT1_OBJECT_TYPE": "DEBRIS", "SAT_2_ID": "1", "SAT_2_NAME": "SAT A", "SAT2_OBJECT_TYPE": "PAYLOAD"}
    rows = [{**base, **a, "CREATED": "2026-12-11 10:00:00", "PC": "0.0002", "MIN_RNG": "90"},
            {**base, **mirror, "CREATED": "2026-12-11 10:00:38", "PC": "0.0002", "MIN_RNG": "90"},
            {**base, **a, "CREATED": "2026-12-12 03:00:00", "PC": "0.03", "MIN_RNG": "37"},
            {**base, **a, "TCA": "2026-12-13T01:00:00", "CREATED": "2026-12-12 03:00:00", "PC": "0.0001", "MIN_RNG": "500"}]
    ev = ST.group_events(rows)
    assert len(ev) == 2 and ev[0]["n_updates"] == 2 and ev[0]["latest_pc"] == 0.03 and ev[0]["involves_debris"]
    assert [u["pc"] for u in ev[0]["history"]] == [0.0002, 0.03]
