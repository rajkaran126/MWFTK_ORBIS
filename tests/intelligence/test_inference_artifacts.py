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
    assert u["lower_log10"] <= u["median_log10"] <= u["upper_log10"] and 0.85 <= u["measured_test_coverage"] <= 1.0
    assert 0.0 <= a["data_quality"]["completeness"] <= 1.0 and set(a["shadow"]["flags"]) == set(a["models"])
    assert a["explanation"]["explains_model"] in ("B1", "H")


def test_final_cdm_is_not_an_input(engine):
    # B0 must equal the latest ELIGIBLE CDM risk, never the final reported risk (unless they coincide by gating)
    hist = engine.event_history(engine.list_events(split="test", limit=1)["events"][0]["event_id"], 2.0)
    eligible = [c for c in hist["cdms"] if c["eligible"]]
    p = engine.predict(hist["event_id"], 2.0)
    assert p["models"]["B0"]["raw_score"] == pytest.approx(eligible[-1]["risk"])


def test_insufficient_data_is_refused(engine):
    from intelligence.inference import InsufficientData
    import pandas as pd
    ev = engine.events
    cdm = engine.cdm
    max_ttca = cdm.groupby("event_id")["time_to_tca"].max()
    late_only = [int(e) for e in max_ttca[max_ttca < 2.0].index[:1]]
    if late_only:
        with pytest.raises(InsufficientData):
            engine.predict(late_only[0], 2.0)
