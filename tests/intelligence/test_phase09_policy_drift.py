"""09B cost policy constraints, 09I drift/novelty indicators (synthetic, deterministic data)."""
import numpy as np

from intelligence.decision import cost_policy as CP
from intelligence.reliability.drift import NoveltyDetector, disagreement, psi


def _data(seed=0, n=3000, pos=40):
    rng = np.random.default_rng(seed)
    y = np.zeros(n, int); y[:pos] = 1
    p = np.clip(rng.beta(1, 30, n) + y * rng.uniform(0.05, 0.6, n), 0, 1)
    hi = np.where(y == 1, rng.uniform(-8, -3, n), rng.uniform(-30, -5, n))
    return p, hi, np.ones(n, bool), y


def test_policy_respects_review_cap_and_recall_floor_and_beats_baseline_on_validation():
    p, hi, suf, y = _data()
    thr = 0.2
    pol = CP.optimise(p, hi, suf, y, baseline_thr=thr)
    base = CP.baseline_fixed(p, y, thr)
    assert pol["val"]["review_rate"] <= CP.REVIEW_CAP + 1e-12
    assert pol["val"]["recall_alert_only"] >= base["recall_alert_only"] - 1e-12
    assert pol["val"]["cost_per_event"] <= base["cost_per_event"] + 1e-12   # baseline is always admissible


def test_referrals_are_costs_not_hidden_successes():
    p, hi, suf, y = _data()
    d = np.full(len(y), CP.REVIEW)
    r = CP.evaluate(d, y)
    assert r["recall_alert_only"] == 0 and r["recall_alert_or_review"] == 1 and r["review_rate"] == 1
    assert r["cost_per_event"] == CP.DEFAULT_WEIGHTS["hr"]


def test_psi_and_novelty():
    rng = np.random.default_rng(1)
    a, b = rng.normal(0, 1, 5000), rng.normal(0, 1, 5000)
    assert psi(a, b) < 0.02 and psi(a, b + 2) > 0.25
    X = rng.normal(0, 1, (2000, 4))
    nd = NoveltyDetector().fit(X)
    _, flag = nd.score(np.vstack([X[:10], np.full((5, 4), 9.0)]))
    assert flag[-5:].all() and flag[:10].mean() < 0.5
    dis = disagreement({"a": np.array([1, 0, 1]), "b": np.array([1, 1, 1])})
    assert dis["any_disagreement_rate"] == 1 / 3
