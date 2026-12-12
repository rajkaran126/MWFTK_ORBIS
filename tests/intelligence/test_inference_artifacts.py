"""Integration checks on the real trained artifacts (skipped when models/dataset are not present)."""
import pytest

from intelligence import config as C

pytestmark = pytest.mark.skipif(not (C.MODELS_DIR / "registry.json").exists() or not (C.PROCESSED / "cdm_compact.pkl.gz").exists(),
                                reason="trained models not available (run scripts/train-models.py)")


@pytest.fixture(scope="module")
def engine():
    from intelligence.inference import Engine
    return Engine()


def test_prediction_is_deterministic_and_gated(engine):
    ev = engine.list_events(split="test", limit=5)["events"][0]["event_id"]
    a, b = engine.predict(ev, 2.0), engine.predict(ev, 2.0)
    assert a["models"]["B1"]["predicted_final_log10_risk"] == b["models"]["B1"]["predicted_final_log10_risk"]
    assert all(t >= 2.0 for t in a["eligible_time_to_tca"])
    assert a["n_eligible_cdms"] == len(a["xray"]["attribution"]) == len(a["xray"]["hidden_states"])
    assert set(a["models"]) == {"B0", "B1", "B2", "B3", "H", "RF", "LR"}
    for m in a["models"].values():
        assert 0.0 <= m["danger_probability_calibrated"] <= 1.0
        assert m["predicted_final_log10_risk"] is None or m["predicted_final_log10_risk"] >= C.REG_FLOOR
    u = a["uncertainty"]
    assert u["lower_log10"] <= u["upper_log10"] and 0.85 <= u["measured_test_coverage"] <= 1.0 and "median_log10" not in u
    # one forecast: the range contains the risk value shown (a value at the -6.001 floor means "below 1e-6")
    pt = a["point_forecast_log10"]
    assert u["lower_log10"] <= pt <= u["upper_log10"] or (pt <= -6.0 and u["lower_log10"] <= pt)
    assert 0.0 <= a["data_quality"]["completeness"] <= 1.0 and set(a["shadow"]["flags"]) == set(a["models"])
    assert a["explanation"]["explains_model"] in ("B1", "H")


def test_alarm_and_risk_value_come_from_the_validation_selected_models(engine):
    from intelligence.inference import InsufficientData
    ev = engine.list_events(split="test", limit=5)["events"][0]["event_id"]
    for h, hz in engine.horizons.items():
        try:
            p = engine.predict(ev, h)
        except InsufficientData:  # event has no CDM this early before TCA
            continue
        reg = hz.card["regression_model"]
        assert p["selected_model"] == hz.card["selected_model"] and p["regression_model"] == reg
        assert p["point_forecast_log10"] == p["models"][reg]["predicted_final_log10_risk"]
        assert p["explanation"]["explains_model"] == (reg if reg in ("B1", "H") else "B1")


def test_confidence_rule():
    from intelligence.decision import cost_policy as CP
    d = [CP.NO, CP.NO, CP.ALERT, CP.ALERT, CP.REVIEW, CP.NO]
    lo = [-20, -20, -5, -8, -20, -20]
    hi = [-8, -5, -2, -2, -8, -8]
    low = [False, False, False, False, False, True]
    assert list(CP.confidence(d, lo, hi, low)) == ["High", "Medium", "High", "Medium", "Low", "Low"]
    rep = CP.confidence_report(["High", "High", "Low"], [CP.NO, CP.ALERT, CP.REVIEW], [0, 0, 1])
    assert rep["High"]["correct_rate"] == 0.5 and rep["Low"]["referrals_dangerous"] == 1 and rep["Medium"]["n"] == 0


def test_every_prediction_carries_a_recommendation(engine):
    from intelligence.inference import InsufficientData
    ev = engine.list_events(split="test", limit=5)["events"][0]["event_id"]
    for h, hz in engine.horizons.items():
        if hz.policy is None:
            continue
        try:
            p = engine.predict(ev, h)
        except InsufficientData:
            continue
        r = p["recommendation"]
        assert r["outcome"] == p["cost_policy"]["outcome"] and r["confidence"] in ("High", "Medium", "Low")
        assert 0.0 <= r["danger_probability_calibrated"] <= 1.0 and r["reasons"]
