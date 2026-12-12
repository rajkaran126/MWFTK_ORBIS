from datetime import datetime, timezone

from app.live import debris as D


def _ev(a, b, pcs, tca="2026-12-20T00:00:00"):
    return {"object_a": a, "object_b": b, "tca": tca, "latest_min_rng": 50.0, "n_updates": len(pcs),
            "history": [{"created": f"2026-12-1{i}", "pc": p, "min_rng": 50.0} for i, p in enumerate(pcs)]}


SAT = {"norad_id": "1", "name": "NOAA 13", "type": "PAYLOAD"}
DEB = {"norad_id": "2", "name": "FENGYUN 1C DEB", "type": "DEBRIS"}
DEB2 = {"norad_id": "3", "name": "COSMOS 2251 DEB", "type": "DEBRIS"}
RB = {"norad_id": "4", "name": "SL-8 R/B", "type": "ROCKET BODY"}


def test_fragmentation_source_parsing():
    assert D.fragmentation_source("FENGYUN 1C DEB") == "FENGYUN 1C"
    assert D.fragmentation_source("cosmos 2251 deb") == "COSMOS 2251"
    assert D.fragmentation_source("SL-8 R/B") is None and D.fragmentation_source(None) is None


def test_tiers_sources_and_targets():
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    evs = [_ev(SAT, DEB, [2e-4, 3e-3]),             # HIGH: latest >= 1e-3
           _ev(RB, DEB2, [1e-5, 2e-4]),             # HIGH: >= 1e-4 and rose 20x
           _ev(SAT, DEB2, [5e-4, 4e-4]),            # ELEVATED
           _ev(DEB, DEB2, [5e-5], tca="2026-12-01T00:00:00"),  # MONITOR, already past
           _ev(SAT, RB, [1e-2])]                    # no debris: ignored
    r = D.analyse(evs, now)
    assert r["summary"]["debris_conjunctions"] == 4 and r["summary"]["upcoming"] == 3
    assert r["summary"]["upcoming_by_tier"] == {"HIGH": 2, "ELEVATED": 1, "MONITOR": 0}
    assert r["summary"]["upcoming_threatening_active_payloads"] == 2
    assert [c["tier"] for c in r["conjunctions"]] == ["HIGH", "HIGH", "ELEVATED", "MONITOR"]
    src = {s["source"]: s for s in r["sources"]}
    assert src["COSMOS 2251"]["events"] == 3 and src["FENGYUN 1C"]["events"] == 2
    assert r["threatened_payloads"][0]["name"] == "NOAA 13" and r["threatened_payloads"][0]["events"] == 2
    dd = [c for c in r["conjunctions"] if c["threatened"]["type"] == "DEBRIS"][0]  # debris on debris
    assert [o["name"] for o in dd["debris"]] == ["FENGYUN 1C DEB"] and dd["threatened"]["name"] == "COSMOS 2251 DEB"
    assert sorted(dd["sources"]) == ["COSMOS 2251", "FENGYUN 1C"] and r["summary"]["distinct_debris_objects"] == 2


def test_lluvia_tool_reads_cached_conjunctions(monkeypatch):
    import pytest
    from app.agent import tools as T
    from app.live import spacetrack as ST
    row = {"TCA": "2099-01-01T00:00:00", "CREATED": "2098-12-31 00:00:00", "PC": "0.002", "MIN_RNG": "40", "EMERGENCY_REPORTABLE": "Y",
           "SAT_1_ID": "1", "SAT_1_NAME": "NOAA 13", "SAT1_OBJECT_TYPE": "PAYLOAD", "SAT_2_ID": "2", "SAT_2_NAME": "FENGYUN 1C DEB", "SAT2_OBJECT_TYPE": "DEBRIS"}
    monkeypatch.setattr(ST, "_read_cache", lambda path=None: {"fetched_utc_epoch": 0.0, "rows": [row]})
    res, ev = T.run_tool("get_current_conjunctions", {"query": "noaa"}, None, None)
    out = res["result"]
    assert ev == [] and out["count"] == 1 and out["conjunctions"][0]["tier"] == "HIGH" and out["conjunctions"][0]["sources"] == ["FENGYUN 1C"]
    assert T.run_tool("get_current_conjunctions", {"query": "nothing-like-this"}, None, None)[0]["result"]["count"] == 0
    with pytest.raises(T.ToolError):
        T.run_tool("get_current_conjunctions", {"limit": 99}, None, None)


def test_watch_roles_marks_upcoming_debris_and_targets():
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    r = D.analyse([_ev(SAT, DEB, [2e-4, 3e-3]), _ev(SAT, DEB2, [5e-4, 4e-4]),
                   _ev(RB, DEB2, [5e-5], tca="2026-12-01T00:00:00")], now)  # last one is past: ignored
    roles = D.watch_roles(r)
    assert set(roles) == {1, 2, 3}
    assert roles[1]["role"] == "threatened" and roles[1]["tier"] == "HIGH" and roles[1]["partner"] == "FENGYUN 1C DEB"  # worst wins
    assert roles[2] == {"role": "debris", "tier": "HIGH", "partner": "NOAA 13", "tca": "2026-12-20T00:00:00", "pc": 3e-3, "sources": ["FENGYUN 1C"]}


def test_live_monitor_adds_watch_objects(tmp_path):
    import asyncio
    import json

    from app.live.celestrak import CelesTrak
    from app.live.monitor import LiveMonitor

    omm = {"OBJECT_NAME": "FENGYUN 1C DEB", "OBJECT_ID": "1999-025ABC", "EPOCH": "2026-12-11T12:00:00.000000", "MEAN_MOTION": "14.1",
           "ECCENTRICITY": "0.004", "INCLINATION": "98.6", "RA_OF_ASC_NODE": "10", "ARG_OF_PERICENTER": "20", "MEAN_ANOMALY": "30",
           "EPHEMERIS_TYPE": "0", "CLASSIFICATION_TYPE": "U", "NORAD_CAT_ID": 2, "ELEMENT_SET_NO": "999", "REV_AT_EPOCH": "1000",
           "BSTAR": "0.0001", "MEAN_MOTION_DOT": "0", "MEAN_MOTION_DDOT": "0"}

    async def watch():
        return json.loads(json.dumps([omm])), {2: {"role": "debris", "tier": "ELEVATED", "partner": "NOAA 13", "tca": "x", "pc": 2e-4, "sources": []}}
    m = LiveMonitor(CelesTrak(tmp_path), [], False, watch=watch)
    asyncio.run(m.refresh())
    e = m.entry(2)
    assert e["class"] == "debris" and e["debris_watch"]["partner"] == "NOAA 13" and "debris-watch" in e["groups"]
    assert m.meta()["debris_watch"]["objects"] == 1
