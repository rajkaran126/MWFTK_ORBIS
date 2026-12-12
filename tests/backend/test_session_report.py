"""Session report (Phase 10 step 5): deterministic, labelled, Ground Station only when Mission Link is on."""
import json

from fastapi.testclient import TestClient

from app.main import app
from app.reports.session_report import KIND, collect, to_json, to_markdown

INSPECT = {"norad_ids": [1, 2], "computed_utc": "2026-12-12T10:00:00+00:00", "method": "pairwise SGP4", "seconds": 0.01,
           "disclaimer": "No covariance: no collision probability.",
           "pairs": [{"a": 1, "b": 2, "name_a": "SAT-A", "name_b": "DEB-B", "miss_km": 5.414, "tca_utc": "2026-12-12T14:39:05+00:00",
                      "rel_speed_km_s": 0.93, "current_distance_km": 786.0, "r_a_tca_km": [0, 0, 0], "r_b_tca_km": [0, 0, 0], "window_hours": 24}]}
WHATIF = {"id": "WI-TEST", "primary": 1, "secondary": 2, "name_primary": "SAT-A", "name_secondary": "DEB-B", "target_km": 10.0,
          "burn_utc": "2026-12-12T10:10:00+00:00", "dv_rtn_m_s": [-0.001, -0.09, -0.001], "dv_m_s": 0.0897,
          "original": {"miss_km": 5.83, "tca_utc": "2026-12-12T14:39:00+00:00", "r_a_tca_km": [], "r_b_tca_km": []},
          "revised": {"miss_km": 10.0, "tca_utc": "2026-12-12T14:39:00+00:00", "r_a_tca_km": [], "r_b_tca_km": []},
          "sgp4_reference": {"miss_km": 5.41, "tca_utc": "2026-12-12T14:39:05+00:00"}, "twin_vs_sgp4_km": 0.42, "representative": True,
          "constraints": [{"constraint": "separation_target", "passed": True, "detail": "10.000 km vs target 10.000 km"}],
          "disclaimer": "HYPOTHETICAL branch. No real spacecraft is commanded."}


def _session():
    from app.sessions.manager import MissionSession
    s = MissionSession("report-test")
    s.live_inspect, s.live_whatif = INSPECT, WHATIF
    s.lluvia_log = [{"utc": "2026-12-12T10:05:00Z", "question": "closest approach?", "answer": "5.41 km at 14:39 UTC.",
                     "tools": ["get_closest_approach"]}]
    s.log("LINK_PAIRED", "Simulator paired with a pairing code")
    return s


LINK = {"state": "synchronised", "revision": 7, "required": True, "pairing_code_active": False, "heartbeat_s": 2.0, "timeout_s": 6.0,
        "roles": {"simulator": {"online": True, "paired": True, "acked_revision": 7, "last_seen_s": 0.4},
                  "ground_station": {"online": True, "paired": True, "acked_revision": 7, "last_seen_s": 0.2}}}


def test_report_is_deterministic_and_labelled():
    s = _session()
    d1 = collect(s, None, LINK, {"available": False, "reason": "ORBIS_GEMINI_API_KEY is not set on the server"})
    d2 = collect(s, None, LINK, {"available": False, "reason": "ORBIS_GEMINI_API_KEY is not set on the server"})
    md1, md2 = to_markdown(d1, "2026-12-12T10:30:00Z"), to_markdown(d2, "2026-12-12T10:30:00Z")
    assert md1 == md2  # same data -> byte-identical report
    for heading in ("Mission Link", "Catalogue", "Conjunction inspection (PREDICTION)", "Hypothetical what-if (HYPOTHETICAL)",
                    "LLUVIA", "Event log"):
        assert heading in md1
    assert all(k in md1 for k in KIND)
    assert "SAT-A / DEB-B" in md1 and "5.414 km" in md1 and "0.0897 m/s" in md1 and "synchronised" in md1
    assert "get_closest_approach" in md1 and "Simulator paired" in md1
    assert "No collision probability" in md1 and "No real spacecraft is commanded" in md1
    assert "collision probability of" not in md1.lower()
    j = json.loads(to_json(d1, "2026-12-12T10:30:00Z"))
    assert j["inspection"]["pairs"][0]["miss_km"] == 5.414 and j["generated_utc"] == "2026-12-12T10:30:00Z"


def test_empty_session_reports_unavailable_states():
    from app.sessions.manager import MissionSession
    md = to_markdown(collect(MissionSession("empty"), None, None, None), "2026-12-12T00:00:00Z")
    assert "Live catalogue not loaded." in md and "No inspection run." in md and "No what-if run." in md
    assert "|" not in md.split("## 1. Mission Link")[1].split("## 2.")[0]  # no invented link table


def test_report_endpoint_formats_and_access():
    with TestClient(app) as c:
        r = c.get("/api/reports/session")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown")
        assert "attachment" in r.headers["content-disposition"] and r.text.startswith("# ORBIS session report")
        assert c.get("/api/reports/session?format=json").json()["session"]["session_id"] == "orbis-default"
        assert c.get("/api/reports/session?format=pdf").status_code == 422
        app.state.link.required = True
        try:
            assert c.get("/api/reports/session").status_code == 403
        finally:
            app.state.link.required = False
