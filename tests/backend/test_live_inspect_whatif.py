"""Multi-satellite conjunction inspection and the hypothetical what-if (live mode). Offline: two synthetic element sets
built at the current epoch so that they meet near their common ascending node about one hour from now."""
import math
from datetime import datetime, timezone
from types import SimpleNamespace

from sgp4.api import WGS72, Satrec, jday

from app.live import proximity as P
from app.live.whatif import whatif

MU = 398600.4418
A = 6378.137 + 520.0
N_RAD_S = math.sqrt(MU / A**3)
T_MEET = 3600.0


def _sat(norad, incl_deg, dm_rad=0.0):
    now = datetime.now(timezone.utc)
    jd, fr = jday(now.year, now.month, now.day, now.hour, now.minute, now.second + now.microsecond / 1e6)
    s = Satrec()
    m0 = (-N_RAD_S * T_MEET + dm_rad) % (2 * math.pi)  # reaches the ascending node after T_MEET
    s.sgp4init(WGS72, "i", norad, jd + fr - 2433281.5, 0.0, 0.0, 0.0, 1e-5, 0.0, math.radians(incl_deg), m0, N_RAD_S * 60.0, math.radians(40.0))
    return s


def _monitor(miss_km=3.0):
    sats = [_sat(90001, 51.0), _sat(90002, 63.0, miss_km / A)]
    return SimpleNamespace(
        track=lambda n, epoch: [[n, 0, 0]],
        index={90001: 0, 90002: 1, 90003: 2},
        sets=[SimpleNamespace(satrec=s) for s in sats + [_sat(90003, 97.0, 1.0)]],
        entries=[{"name": "SYNTH-A"}, {"name": "SYNTH-B"}, {"name": "SYNTH-C"}],
    )


def test_pair_tca_finds_the_planted_approach_and_inspect_covers_all_pairs():
    m = _monitor()
    p = P.pair_tca(m, 90001, 90002, hours=3.0)
    assert p is not None and p["miss_km"] < 15.0
    # equal periods: they meet at both nodes, i.e. every half orbit (first at T_MEET - P/2)
    half = math.pi / N_RAD_S
    assert min(abs(p["tca_offset_s"] - (T_MEET - k * half)) for k in (0, 1)) < 120.0
    assert p["rel_speed_km_s"] > 1.0  # 12 degree crossing at ~7.6 km/s
    r = P.inspect(m, [90001, 90002, 90003, 90001])  # duplicate ignored
    assert set(r["tracks"]) == {"90001", "90002", "90003"}
    for pair in r["pairs"]:
        assert pair["arc_a"][16] == pair["r_a_tca_km"]
        assert pair["arc_b"][16] == pair["r_b_tca_km"]
    assert r["norad_ids"] == [90001, 90002, 90003] and len(r["pairs"]) == 3
    assert r["pairs"] == sorted(r["pairs"], key=lambda q: q["miss_km"])
    assert "No covariance" in r["disclaimer"]
    assert P.pair_tca(m, 90001, 90001) is None and P.pair_tca(m, 90001, 12345) is None


def test_whatif_reaches_target_with_bounded_dv_and_reports_no_burn_when_not_needed():
    m = _monitor()
    w = whatif(m, 90001, 90002, lead_s=120.0, target_km=2.5)
    assert w["revised"] is not None and w["revised"]["miss_km"] >= 2.5 - 0.05
    assert 0 < w["dv_m_s"] <= 1.0
    assert {c["constraint"] for c in w["constraints"]} >= {"feasible_within_limits", "separation_target", "delta_v_limit", "perigee_altitude", "twin_representative"}
    assert "HYPOTHETICAL" in w["disclaimer"] and len(w["trajectory_revised"]) == 181
    w0 = whatif(m, 90001, 90002, lead_s=120.0, target_km=0.001)
    assert w0["revised"] is None and w0["dv_m_s"] == 0.0 and w0["burn_utc"] is None
