"""Validation-set probability calibration (isotonic or Platt) and F2-optimal decision threshold."""
from __future__ import annotations

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss


class Calibrator:
    def __init__(self, method: str, params: dict):
        self.method, self.params = method, params

    def __call__(self, s):
        s = np.asarray(s, dtype=float)
        if self.method == "isotonic":
            return np.interp(s, self.params["x"], self.params["y"])
        return 1.0 / (1.0 + np.exp(-(self.params["a"] * s + self.params["b"])))

    def to_json(self):
        return {"method": self.method, "params": self.params}

    @classmethod
    def from_json(cls, d):
        return cls(d["method"], d["params"])


def fit_calibrator(score_va, y_va) -> tuple[Calibrator, dict]:
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(score_va, y_va)
    c_iso = Calibrator("isotonic", {"x": iso.X_thresholds_.tolist(), "y": iso.y_thresholds_.tolist()})
    lr = LogisticRegression(C=1e6, max_iter=1000).fit(np.asarray(score_va).reshape(-1, 1), y_va)
    c_pl = Calibrator("platt", {"a": float(lr.coef_[0, 0]), "b": float(lr.intercept_[0])})
    b_iso, b_pl = brier_score_loss(y_va, c_iso(score_va)), brier_score_loss(y_va, c_pl(score_va))
    best = c_iso if b_iso <= b_pl else c_pl
    return best, {"val_brier_isotonic": b_iso, "val_brier_platt": b_pl, "chosen": best.method}


def f2_threshold(p_va, y_va) -> float:
    """Threshold on calibrated probability maximising F2 (recall weighted: missed dangerous events cost more)."""
    best_t, best_f = 0.5, -1.0
    for t in np.unique(np.round(p_va, 6)):
        pred = p_va >= t
        tp, fp, fn = int((pred & (y_va == 1)).sum()), int((pred & (y_va == 0)).sum()), int((~pred & (y_va == 1)).sum())
        f2 = 5 * tp / (5 * tp + 4 * fn + fp) if tp else 0.0
        if f2 > best_f:
            best_t, best_f = float(t), f2
    return best_t
