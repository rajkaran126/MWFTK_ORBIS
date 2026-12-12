"""God's Eye View integration: parsing, SGP4 reference accuracy, frames, provider policy, telemetry decoding,
live/simulation isolation, SENTINEL tools and two-client live sync. Offline: CelesTrak is mocked."""
import asyncio
import json
import math
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sgp4.api import Satrec
from sgp4.exporter import export_omm

from app.agent.tools import ToolError, gemini_function_declarations, run_tool
from app.digital_twin.twin import fingerprint
from app.live.celestrak import MIN_INTERVAL_S, CelesTrak, parse_satcat
from app.live.classify import classify
from app.live.elements import Propagator, geodetic, parse_omm_json, parse_tle_text
from app.live.iss_telemetry import feed_time_ms, parse_tlcp_update
from app.live.monitor import LiveMonitor
from app.orbital_physics.sgp4_prop import TleObject
from app.schemas.mission import Command
from app.sessions.manager import MissionSession

# Vallado et al. 2006 ("Revisiting Spacetrack Report #3") verification case, satellite 00005.
L1 = "1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753"
L2 = "2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667"
REF_R0 = (7022.46529266, -1400.08296755, 0.03995155)  # TEME km at t = 0
REF_V0 = (1.893841015, 6.405893759, 4.534807250)


def omm_body(specs):
    """OMM JSON catalogue built by exporting real TLE-derived satrecs (name, norad overrides for fixtures)."""
    out = []
    for name, nid in specs:
        sat = Satrec.twoline2rv(L1, L2)
        d = export_omm(sat, name)
        d["NORAD_CAT_ID"] = nid
        d["OBJECT_ID"] = "1998-067A" if nid == 25544 else "1958-002B"
        for k in ("MEAN_MOTION", "ECCENTRICITY", "INCLINATION", "RA_OF_ASC_NODE", "ARG_OF_PERICENTER", "MEAN_ANOMALY",
                  "BSTAR", "MEAN_MOTION_DOT", "MEAN_MOTION_DDOT"):
            d[k] = float(d[k])
        for k in ("EPHEMERIS_TYPE", "ELEMENT_SET_NO", "REV_AT_EPOCH"):
            d[k] = int(d[k])
        out.append(d)
    return json.dumps(out)


CAT = omm_body([("ISS (ZARYA)", 25544), ("VANGUARD 1", 5), ("STARLINK-1234", 44000), ("NAVSTAR 81", 48859), ("CZ-2C R/B", 99990)])
SATCAT = "OBJECT_NAME,OBJECT_ID,NORAD_CAT_ID,OBJECT_TYPE,OPS_STATUS_CODE,OWNER,LAUNCH_DATE,LAUNCH_SITE,DECAY_DATE,PERIOD,INCLINATION,APOGEE,PERIGEE,RCS\n" \
         "VANGUARD 1,1958-002B,5,PAY,-,US,1958-03-17,AFETR,,132.7,34.2,3800,650,0.1\n"


# ------------------------------------------------------------------ parsing, SGP4, frames
def test_sgp4_reference_case_and_omm_tle_equivalence():
    tle = parse_tle_text(f"VANGUARD 1\n{L1}\n{L2}\n", "test")[0]
    e, r, v = tle.satrec.sgp4_tsince(0.0)
    assert e == 0 and all(abs(a - b) < 1e-6 for a, b in zip(r, REF_R0)) and all(abs(a - b) < 1e-8 for a, b in zip(v, REF_V0))
    omm = parse_omm_json(omm_body([("VANGUARD 1", 5)]), "test")[0]
    assert omm.source_format == "OMM" and omm.norad_id == 5 and abs((omm.epoch_utc - tle.epoch_utc).total_seconds()) < 1e-3
    t = tle.epoch_utc + timedelta(hours=7)
    _, ra, va, _ = Propagator([tle]).states(t)
    _, rb, vb, _ = Propagator([omm]).states(t)
    assert math.dist(ra[0], rb[0]) < 1e-3  # same elements, either format: < 1 m


def test_vectorised_frame_matches_existing_vyoma_sgp4_module():
    tle = parse_tle_text(f"{L1}\n{L2}\n", "test")[0]
    t = tle.epoch_utc + timedelta(days=1, minutes=13)
    _, r, v, ok = Propagator([tle]).states(t)
    ref_r, ref_v = TleObject(L1, L2).state_eci(t.timestamp() / 86400 + 2440587.5)
    assert ok[0] and math.dist(r[0], ref_r) < 1e-3 and math.dist(v[0], ref_v) < 1e-6


def test_geodetic_altitude_at_pole_and_equator():
    import numpy as np
    from app.orbital_physics.sgp4_prop import precession_mod_to_j2000
    t = datetime(2026, 12, 12, tzinfo=timezone.utc)
    jd = t.timestamp() / 86400 + 2440587.5
    pole_of_date = np.array(precession_mod_to_j2000(jd + 69.184 / 86400)) @ np.array([0.0, 0.0, 6356.752 + 400.0])
    lat, _, alt = geodetic(pole_of_date, t)  # the 2026 pole is ~0.15 deg from the J2000 z axis (precession)
    assert lat == pytest.approx(90, abs=1e-3) and alt == pytest.approx(400, abs=0.5)
    assert geodetic((0.0, 0.0, 6356.752 + 400.0), t)[0] == pytest.approx(89.85, abs=0.02)
    lat, _, alt = geodetic((6378.137 + 550.0, 0.0, 0.0), t)
    assert abs(lat) < 0.2 and alt == pytest.approx(550, abs=1.0)


def test_bad_records_are_skipped_not_fatal():
    body = json.loads(CAT)
    body.insert(1, {"OBJECT_NAME": "BROKEN", "NORAD_CAT_ID": "x"})
    assert len(parse_omm_json(json.dumps(body), "g")) == 5
    assert parse_omm_json("<html>error</html>", "g") == []


def test_classification():
    assert classify(25544, "ISS (ZARYA)") == "stations"
    assert classify(99990, "CZ-2C R/B") == "debris"
    assert classify(48859, "NAVSTAR 81 (USA 309)") == "nav"
    assert classify(44000, "STARLINK-1234") == "starlink"
    assert classify(5, "VANGUARD 1", satcat={"OBJECT_TYPE": "PAY", "OPS_STATUS_CODE": "-"}) == "debris"  # non-operational


# ------------------------------------------------------------------ provider policy (mocked CelesTrak)
class Fake:
    def __init__(self):
        self.calls, self.mode = [], "ok"

    def handler(self, req: httpx.Request):
        self.calls.append(str(req.url))
        if self.mode == "throttle":
            return httpx.Response(429, headers={"retry-after": "120"})
        if self.mode == "down":
            raise httpx.ConnectError("offline")
        if self.mode == "garbage":
            return httpx.Response(200, text="<html>maintenance</html>")
        return httpx.Response(200, text=SATCAT if "satcat" in str(req.url) else CAT)


def provider(tmp_path, fake, clock):
    return CelesTrak(tmp_path, httpx.MockTransport(fake.handler), now=lambda: clock[0])


def test_cache_ttl_min_interval_and_stale_serving(tmp_path):
    fake, clock = Fake(), [1_000_000.0]
    p = provider(tmp_path, fake, clock)
    r = asyncio.run(p.get("gp", "stations"))
    assert r.source == "network" and len(fake.calls) == 1
    assert asyncio.run(p.get("gp", "stations")).source == "memory" and len(fake.calls) == 1
    assert asyncio.run(p.get("gp", "stations", force=True)).source == "memory" and len(fake.calls) == 1  # < 2 h
    clock[0] += 7 * 3600  # past the 6 h TTL
    fake.mode = "down"
    r = asyncio.run(p.get("gp", "stations"))
    assert r.source == "stale" and r.body and "ConnectError" in r.error and len(fake.calls) == 2
    p2 = provider(tmp_path, fake, clock)  # restart: disk cache survives
    assert asyncio.run(p2.get("gp", "stations")).body


def test_throttle_holds_every_feed_and_garbage_is_rejected(tmp_path):
    fake, clock = Fake(), [2_000_000.0]
    p = provider(tmp_path, fake, clock)
    fake.mode = "throttle"
    r = asyncio.run(p.get("gp", "stations"))
    assert r.source == "none" and "throttled" in r.error
    n = len(fake.calls)
    assert asyncio.run(p.get("satcat", "visual")).source == "none" and len(fake.calls) == n  # host-wide hold
    clock[0] += 121 + MIN_INTERVAL_S
    fake.mode = "garbage"
    assert asyncio.run(p.get("gp", "weather")).error == "invalid response (no records)"
    with pytest.raises(ValueError):
        asyncio.run(p.get("gp", "../etc"))
    assert parse_satcat(SATCAT)[5]["OWNER"] == "US"


# ------------------------------------------------------------------ ISS telemetry decoding (port of upstream tests' cases)
def test_tlcp_update_decoding_and_feed_time():
    prev = {}
    first = parse_tlcp_update("U,1,3,8424.5|12.5%20deg|24", prev, 3)
    assert first == (3, ["8424.5", "12.5 deg", "24"])
    prev[3] = first[1]
    assert parse_tlcp_update("U,1,3,|13.0|", prev, 3) == (3, ["8424.5", "13.0", "24"])
    assert parse_tlcp_update("U,1,3,^2|#", prev, 3) == (3, ["8424.5", "12.5 deg", None])
    assert parse_tlcp_update("U,1,3,$|1|2", prev, 3) == (3, ["", "1", "2"])
    assert parse_tlcp_update("U,1,3,1|2", prev, 3) is None and parse_tlcp_update("CONOK,x", prev, 3) is None
    jan2 = datetime(2027, 1, 2, tzinfo=timezone.utc).timestamp() * 1000
    dec31 = feed_time_ms(365 * 24 + 1, jan2)  # stamp from late December read on Jan 2 -> previous year
    assert datetime.fromtimestamp(dec31 / 1000, timezone.utc).year == 2026


# ------------------------------------------------------------------ monitor, isolation, tools
def monitor(tmp_path):
    fake, clock = Fake(), [time.time()]
    m = LiveMonitor(provider(tmp_path, fake, clock), ["stations"], False)
    asyncio.run(m.refresh())
    return m


def cmd(s, type_, role="ground_station", **payload):
    return s.handle(Command(type=type_, command_id=uuid.uuid4().hex, session_id=s.session_id, generation=s.generation,
                            payload=payload), role)


def test_live_mode_is_isolated_from_the_simulation_branch(tmp_path):
    s = MissionSession("t")
    s.load_scenario("SYN-A")
    s.live_monitor = monitor(tmp_path)
    before = fingerprint(s.objects["VYM-1"]), s.generation, dict(s.conjunction)
    assert not cmd(s, "SET_OPERATING_MODE", role="simulator", mode="live_monitoring")[0]
    assert cmd(s, "SET_OPERATING_MODE", mode="live_monitoring")[0]
    assert cmd(s, "LIVE_SELECT", role="simulator", norad_id=25544)[0]  # selection allowed from either laptop
    assert not cmd(s, "LIVE_SELECT", norad_id=123456)[0]
    ok, ack, _ = cmd(s, "SIMULATE_CANDIDATE", manoeuvre_time_s=120.0, delta_v_rtn_m_s=[0, 0.6, 0])
    assert not ok and "synthetic scenarios only" in ack["reason"]
    assert (fingerprint(s.objects["VYM-1"]), s.generation, s.conjunction) == before
    assert len(s.live_track) > 100 and s.live_snapshot()["entries"]
    assert s.live_snapshot()["selected_entry"]["provenance"] == "published_orbital_elements"


def test_tools_validate_and_return_engine_values(tmp_path):
    s = MissionSession("t")
    s.load_scenario("SYN-A")
    m = s.live_monitor = monitor(tmp_path)
    decl = gemini_function_declarations()
    assert all("kind" not in d and d["parameters"]["type"] == "object" for d in decl)
    for bad in [("get_estimated_state", {}), ("get_estimated_state", {"norad_id": "25544"}),
                ("get_catalogue", {"limit": 0}), ("get_catalogue", {"spacecraft_class": "ufo"}),
                ("navigate_workspace", {"page": "/etc"}), ("nope", {}), ("get_catalogue", {"sql": "x"})]:
        with pytest.raises(ToolError):
            run_tool(*bad, s, m)
    res, ev = run_tool("identify_spacecraft", {"query": "iss"}, s, m)
    assert res["result"]["matches"][0]["norad_id"] == 25544 and ev == []
    st, _ = run_tool("get_estimated_state", {"norad_id": 25544}, s, m)
    assert st["result"]["provenance"] == "propagated_estimate"
    assert st["result"]["r_km"] == m.estimate(25544)["r_km"]  # exactly the engine's numbers
    tel, _ = run_tool("get_public_telemetry", {"norad_id": 5}, s, m)
    assert tel["result"]["available"] is False
    prov, _ = run_tool("get_data_provenance", {}, s, m)
    assert "authorized_current_cdm" in prov["result"]["kinds"]
    with pytest.raises(ToolError):  # actions need live mode
        run_tool("track_spacecraft_camera", {"norad_id": 25544}, s, m)
    cmd(s, "SET_OPERATING_MODE", mode="live_monitoring")
    res, ev = run_tool("track_spacecraft_camera", {"norad_id": 25544}, s, m)
    assert [k for k, _ in ev] == ["LIVE_SELECTED", "CAMERA_REQUESTED"] and s.camera_request["mode"] == "live_follow"
    _, ev = run_tool("navigate_workspace", {"page": "live"}, s, m)
    assert ev == [("UI_NAVIGATE", {"page": "live", "source": "agent"})]


def test_two_clients_share_live_states_and_actions_need_token(tmp_path):
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import app
    with TestClient(app) as c:
        m = monitor(tmp_path)
        app.state.live = m
        for s in app.state.sessions.all():
            s.live_monitor = m
        assert c.post("/api/agent/tools/select_spacecraft", json={"arguments": {"norad_id": 25544}}).status_code == 403
        assert c.post("/api/agent/tools/get_catalogue", json={"arguments": {"query": "starlink"}}).json()["result"]["count"] == 1
        sim, gs = c.websocket_connect("/ws/mission/vyoma-default?role=simulator"), c.websocket_connect("/ws/mission/vyoma-default?role=ground_station")
        sim.__enter__(); gs.__enter__()
        gs.send_json({"type": "SET_OPERATING_MODE", "command_id": uuid.uuid4().hex, "session_id": "vyoma-default",
                      "payload": {"mode": "live_monitoring"}})

        def first(ws, kind):
            for _ in range(500):
                msg = ws.receive_json()
                if msg["type"] == kind:
                    return msg
            raise AssertionError(kind)
        a, b = first(sim, "LIVE_STATE"), first(gs, "LIVE_STATE")
        if a["seq"] != b["seq"]:
            a = first(sim, "LIVE_STATE") if a["seq"] < b["seq"] else a
            b = first(gs, "LIVE_STATE") if b["seq"] < a["seq"] else b
        assert a["seq"] == b["seq"] and a["payload"] == b["payload"]
        assert a["payload"]["catalogue_version"] == m.version and a["payload"]["provenance"] == "propagated_estimate"
        r = c.post("/api/agent/tools/track_spacecraft_camera", json={"arguments": {"norad_id": 25544}},
                   headers={"X-Operator-Token": get_settings().vyoma_operator_token})
        assert r.status_code == 200
        assert first(sim, "LIVE_SELECTED")["payload"]["selected"] == 25544
        assert first(sim, "CAMERA_REQUESTED")["payload"]["mode"] == "live_follow"
        sim.__exit__(None, None, None); gs.__exit__(None, None, None)


def test_proximity_excludes_docked_objects_and_finds_planted_approach(tmp_path):
    from app.live import proximity as P
    m = monitor(tmp_path)
    m.compute()
    near = P.nearest(m, 25544)
    assert all(o["distance_km"] >= 0.5 for o in near)  # fixture objects share elements with "ISS": co-located, skipped
    u = P.upcoming(m, 25544, hours=2.0, step=60.0)
    assert {c["norad_id"] for c in u["co_located"]} == {5, 44000, 48859, 99990} and u["events"] == []
    assert "No covariance" in u["disclaimer"]
    ps = P.passes(m, 5, 13.0, 77.5, hours=24.0)
    for p in ps["passes"]:
        assert p["rise_utc"] < p["peak_utc"] < p["set_utc"] and p["max_elevation_deg"] >= ps["min_elevation_deg"]
    assert len(P.ground_track(m, 5)) > 100
