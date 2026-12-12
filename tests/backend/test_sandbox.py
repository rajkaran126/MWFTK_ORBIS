"""Judges' sandbox: a copy of a real satellite's state plus a user-placed object; real data stays untouched."""
import copy
import uuid

from app.orbital_physics.twobody import circular_state
from app.schemas.mission import Command
from app.sessions.manager import MissionSession


class FakeMonitor:
    """Stands in for the live catalogue: one object with a current ECI state."""
    def __init__(self):
        r, v = circular_state(alt_km=420.0, inc_deg=51.6, raan_deg=10.0, arg_lat_deg=30.0)
        self.state = {"norad_id": 25544, "name": "ISS (ZARYA)", "utc": "2026-12-13T10:00:00+00:00",
                      "r_km": list(r), "v_km_s": list(v)}

    entries = []

    def meta(self):
        return {}

    def entry(self, norad_id):
        return None

    def estimate(self, norad_id):
        return copy.deepcopy(self.state) if norad_id == 25544 else None


def cmd(s, type_, role="simulator", **payload):
    return s.handle(Command(type=type_, command_id=uuid.uuid4().hex, session_id=s.session_id, payload=payload), role)


def sandbox(**over):
    return {"norad_id": 25544, "miss_km": 0.3, "crossing_deg": 60.0, "tca_min": 30.0, "kind": "debris", **over}


def test_sandbox_places_the_object_at_the_requested_pass():
    s = MissionSession("t")
    s.live_monitor = mon = FakeMonitor()
    s.operating_mode = "live_monitoring"
    before = copy.deepcopy(mon.state)
    ok, ack, events = cmd(s, "LOAD_SANDBOX", **sandbox())
    assert ok, ack
    assert s.operating_mode == "simulation" and s.scenario.provenance == "sandbox_scenario"
    assert s.objects["VYM-1"].name == "ISS (ZARYA) (sandbox copy)"
    assert abs(s.conjunction["miss_km"] - 0.3) < 0.05 and abs(s.conjunction["tca_s"] - 1800) < 60
    assert s.conjunction["collision_probability"] is not None  # synthetic covariance -> Pc computed
    assert events[0][0] == "SCENARIO_CHANGED"
    assert mon.state == before  # the real (copied) data is never modified
    assert cmd(s, "RESET_SCENARIO", role="ground_station")[0]  # reset reloads the same sandbox
    assert s.scenario.scenario_id == "SANDBOX"


def test_sandbox_validates_inputs_and_roles():
    s = MissionSession("t")
    s.live_monitor = FakeMonitor()
    assert not cmd(s, "LOAD_SANDBOX", role="observer", **sandbox())[0]
    assert not cmd(s, "LOAD_SANDBOX", **sandbox(miss_km=0))[0]
    assert not cmd(s, "LOAD_SANDBOX", **sandbox(tca_min=500))[0]
    assert not cmd(s, "LOAD_SANDBOX", **sandbox(kind="planet"))[0]
    ok, ack, _ = cmd(s, "LOAD_SANDBOX", **sandbox(norad_id=1))
    assert not ok and "no current position" in ack["reason"]
    assert cmd(s, "LOAD_SANDBOX", role="ground_station", **sandbox(kind="satellite"))[0]


def test_official_warning_matches_either_side_of_the_pair():
    from types import SimpleNamespace
    from app.live.proximity import _official
    m = SimpleNamespace(watch_roles={7: {"partner": "ISS (ZARYA)", "pc": 2.1e-4, "tca": "2026-12-14T01:00:00", "tier": "HIGH"}})
    iss, deb, other = {"norad_id": 25544, "name": "ISS (ZARYA)"}, {"norad_id": 7, "name": "FENGYUN 1C DEB"}, {"norad_id": 9, "name": "X"}
    assert _official(m, iss, deb)["pc"] == 2.1e-4 and _official(m, deb, iss)["tier"] == "HIGH"
    assert _official(m, iss, other) is None


def test_practice_plan_reproduces_the_real_meeting(monkeypatch):
    """Copy of a real pair: states at the real closest approach, run back 90 min -> meets again at the same place."""
    import app.live.proximity as P
    ra, va = circular_state(alt_km=550.0, inc_deg=53.0, raan_deg=40.0, arg_lat_deg=10.0)
    import math
    from app.orbital_physics.twobody import add, cross, norm, scale, unit
    rh = unit(ra)
    rb = add(ra, scale(rh, 0.25))  # 250 m radial offset at the real closest approach
    vb = scale(add(scale(va, math.cos(1.0)), scale(cross(rh, va), math.sin(1.0))), math.sqrt(norm(ra) / norm(rb)))  # crossing
    states = {25544: (list(ra), list(va)), 7: (list(rb), list(vb))}
    monkeypatch.setattr(P, "state_at", lambda m, n, t: states.get(n))
    mon = FakeMonitor()
    mon.entry = lambda n: {25544: {"name": "ISS (ZARYA)", "class": "payload"}, 7: {"name": "FENGYUN 1C DEB", "class": "debris"}}.get(n)
    s = MissionSession("t")
    s.live_monitor = mon
    ok, ack, _ = cmd(s, "LOAD_SANDBOX", norad_id=25544, partner_norad_id=7, tca_utc="2026-12-14T03:00:00+00:00", lead_min=90)
    assert ok, ack
    assert abs(s.conjunction["miss_km"] - 0.25) < 0.01 and abs(s.conjunction["tca_s"] - 5400) < 5
    assert s.scenario.epoch_utc.startswith("2026-12-14T01:30") and s.objects["OBJ-2"].model == "secondary-rocket-body"
    assert s.conjunction["collision_probability"] is None  # no real covariance -> ORBIS invents no Pc
    assert not cmd(s, "LOAD_SANDBOX", norad_id=25544, partner_norad_id=99, tca_utc="2026-12-14T03:00:00+00:00")[0]


def test_fuel_history_finds_reboosts_and_ignores_bad_element_sets():
    """Synthetic history: slow drag decay, two reboosts (+1.5 km, +0.8 km) and one bad element set (out and back)."""
    import math
    from datetime import datetime, timedelta
    from app.live.fuel import MU, detect
    t0, a, rows, rng = datetime(2026, 1, 1), 6795.0, [], __import__("random").Random(1)
    for k in range(300):
        a -= 0.05 + rng.gauss(0, 0.005)  # drag
        if k in (100, 200):
            a += {100: 1.5, 200: 0.8}[k]
        aa = a + (4.0 if k == 150 else 0.0)  # one corrupt element set
        n = math.sqrt(MU / aa ** 3) * 86400 / (2 * math.pi)
        rows.append({"EPOCH": (t0 + timedelta(hours=8 * k)).isoformat(), "MEAN_MOTION": n, "INCLINATION": 51.64})
    r = detect(rows)
    assert [m["kind"] for m in r["manoeuvres"]] == ["raise", "raise"]
    v = math.sqrt(MU / 6795) * 1000
    expect = v * (1.55 + 0.85) / (2 * 6795)  # jump minus the median decay step, both burns
    assert abs(r["total_dv_m_s"] - expect) < 0.05 * expect
    assert detect(rows[:5])["manoeuvres"] == []
