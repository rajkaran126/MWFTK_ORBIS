"""Phase 08 scientific gap tests: Pc against closed forms, frame transforms, decision thresholds,
calibration behaviour and trained-artifact compatibility."""
import json
import math

import numpy as np
import pytest

from app.decision_engine.policy import POLICY, decide
from app.digital_twin.twin import rtn_to_eci
from app.orbital_physics.collision_probability import collision_probability
from app.orbital_physics.conjunction import rtn_components
from intelligence import config as C
from intelligence.calibration.calibrate import Calibrator, fit_calibrator

R0, V0 = (7000.0, 0.0, 0.0), (0.0, 7.5, 0.0)


def _encounter(miss_km):
    # secondary crosses perpendicular to the primary: relative velocity along z, miss along x (radial)
    rs, vs = (7000.0 + miss_km, 0.0, 0.0), (0.0, 0.0, 7.5)
    return R0, V0, rs, vs


def test_pc_zero_miss_matches_rayleigh_closed_form():
    # isotropic combined sigma s in the encounter plane, zero miss: Pc = 1 - exp(-R^2 / 2 s^2)
    s = 0.1 / math.sqrt(2)  # each object 0.1/sqrt(2) -> combined 0.1 km per axis
    R = 0.02
    pc = collision_probability(*_encounter(0.0), (s, s, s), (s, s, s), R)["value"]
    assert pc == pytest.approx(1 - math.exp(-R**2 / (2 * 0.1**2)), rel=1e-3)


def test_pc_small_body_offset_matches_density_times_area():
    s, R, miss = 0.1 / math.sqrt(2), 0.005, 0.15
    pc = collision_probability(*_encounter(miss), (s, s, s), (s, s, s), R)["value"]
    approx = math.pi * R**2 * math.exp(-miss**2 / (2 * 0.1**2)) / (2 * math.pi * 0.1**2)
    assert pc == pytest.approx(approx, rel=1e-2)


def test_pc_refuses_without_physical_inputs_or_at_low_speed():
    assert collision_probability(*_encounter(0.1), None, (0.1, 0.1, 0.1), 0.01)["value"] is None
    assert collision_probability(*_encounter(0.1), (0.1,) * 3, (0.1,) * 3, None)["value"] is None
    rp, vp, rs, _ = _encounter(0.1)
    assert collision_probability(rp, vp, rs, (0.0, 7.6, 0.0), (0.1,) * 3, (0.1,) * 3, 0.01)["value"] is None


def test_rtn_round_trip_is_orthonormal():
    r, v = (6000.0, 3000.0, 1500.0), (-2.0, 6.0, 3.5)
    for d in [(1, 0, 0), (0, 1, 0), (0, 0, 1), (0.3, -0.4, 0.2)]:
        e = rtn_to_eci(r, v, d)
        assert rtn_components(r, v, e) == pytest.approx(d, abs=1e-12)
        assert math.dist((0, 0, 0), e) == pytest.approx(math.dist((0, 0, 0), d), rel=1e-12)


def _conj(pc):
    return {"conjunction_id": "X", "miss_km": 1.0, "tca_s": 10.0, "rel_speed_km_s": 7.0, "collision_probability": pc,
            "collision_probability_note": None if pc is not None else "Collision probability unavailable"}


@pytest.mark.parametrize("pc,outcome", [
    (POLICY.pc_manoeuvre_threshold, "MANOEUVRE_ASSESSMENT"),            # boundary is inclusive
    (POLICY.pc_manoeuvre_threshold * 0.999, "HUMAN_REVIEW"),
    (POLICY.pc_no_action_threshold, "NO_MANOEUVRE"),                     # boundary is inclusive
    (POLICY.pc_no_action_threshold * 1.001, "HUMAN_REVIEW"),
    (None, "HUMAN_REVIEW"),
])
def test_decision_thresholds(pc, outcome):
    assert decide(_conj(pc), None, True)["outcome"] == outcome


def test_calibrators_are_monotone_bounded_probabilities():
    rng = np.random.default_rng(0)
    s = rng.uniform(-3, 3, 4000)
    y = (rng.uniform(size=s.size) < 1 / (1 + np.exp(-2 * s))).astype(int)
    cal, info = fit_calibrator(s, y)
    grid = np.linspace(-5, 5, 201)
    p = cal(grid)
    assert np.all((p >= 0) & (p <= 1)) and np.all(np.diff(p) >= -1e-12)
    assert info["chosen"] in ("isotonic", "platt")
    rt = Calibrator.from_json(cal.to_json())
    assert np.allclose(rt(grid), p)


@pytest.mark.skipif(not (C.MODELS_DIR / "registry.json").exists(), reason="trained models not present")
def test_trained_artifacts_match_the_feature_code():
    from intelligence.feature_engineering.features import SEQ_COLS
    reg = json.loads((C.MODELS_DIR / "registry.json").read_text())
    for h, v in reg["horizons"].items():
        card = json.loads((C.MODELS_DIR / v["path"] / "model_card.json").read_text())
        assert card["seq_columns"] == list(SEQ_COLS), f"horizon {h}: sequence schema drifted"
        assert card["selected_model"] in ("B0", "B1", "B2", "B3", "H", "RF", "LR")
        for name in ("b1_reg.json", "b1_cls.json", "h_reg.json", "h_cls.json", "gru.pt", "lstm.pt", "classic.joblib", "quantile.json"):
            assert (C.MODELS_DIR / v["path"] / name).exists()
