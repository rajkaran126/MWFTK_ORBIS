"""Phase 09A: uncertainty intervals for the predicted final log10 risk.

Method: one XGBoost multi-quantile regressor (pinball loss, quantiles 0.05 / 0.50 / 0.95) on the engineered
features, then split-conformal calibration (CQR, Romano et al. 2019) so the nominal 90 % interval has finite-sample
marginal coverage on exchangeable data.
Leakage-safe data use:
    training events      -> fit (early stopping on an INTERNAL 15 % slice of the training events)
    validation events    -> conformal calibration only (never used to fit the quantile model)
    test events          -> reported coverage and width
Quantile crossing is removed by sorting the three predictions per event (monotone rearrangement).
Target: the UNCLIPPED final reported log10 risk (dataset floor -30 = reported risk 0). In the clipped space used for
point regression (floor -6.001) 99 % of events sit exactly on the floor, so a 90 % interval there is trivially
[floor, floor] and uninformative; the unclipped space keeps the information. Comparisons use a 1e-6 tolerance because
XGBoost predicts in float32.
"""
from __future__ import annotations

import numpy as np
import xgboost as xgb

QUANTILES = (0.05, 0.5, 0.95)
NOMINAL = 0.90


def train_quantile(Xtr, ytr, seed: int):
    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(ytr))
    cut = int(len(idx) * 0.85)
    fit, es = idx[:cut], idx[cut:]
    m = xgb.XGBRegressor(objective="reg:quantileerror", quantile_alpha=np.array(QUANTILES), n_estimators=1500,
                         learning_rate=0.03, max_depth=5, subsample=0.8, colsample_bytree=0.8, min_child_weight=2,
                         tree_method="hist", early_stopping_rounds=80, random_state=seed)
    m.fit(Xtr[fit], ytr[fit], eval_set=[(Xtr[es], ytr[es])], verbose=False)
    return m


def predict_quantiles(model, X, floor: float):
    q = np.sort(np.asarray(model.predict(X)).reshape(len(X), -1), axis=1)  # crossing fix
    return np.maximum(q, floor)


def conformal_q(q_val, y_val, alpha: float = 1 - NOMINAL) -> float:
    """CQR conformity scores E = max(lo - y, y - hi); returns the (1-alpha)(1+1/n) empirical quantile."""
    e = np.maximum(q_val[:, 0] - y_val, y_val - q_val[:, 2])
    n = len(e)
    level = min(1.0, np.ceil((n + 1) * (1 - alpha)) / n)
    return float(np.quantile(e, level, method="higher"))


EPS = 1e-6


def interval(q, Q, floor: float):
    lo = np.maximum(q[:, 0] - Q, floor)
    return lo, q[:, 1], q[:, 2] + Q


def anchor(lo, hi, point, reg_floor: float):
    """Widen the interval so it contains the deployed risk-value forecast, so the two never disagree.
    The risk value is clipped at reg_floor (= "below 1e-6"), so a point AT the floor only needs part of the
    interval below the floor; a point above it is added to the interval. Widening never lowers coverage."""
    lo, hi, point = (np.asarray(a, dtype=float) for a in (lo, hi, point))
    above = point > reg_floor
    return np.where(above, np.minimum(lo, point), np.minimum(lo, reg_floor)), np.where(above, np.maximum(hi, point), hi)


def evaluate(lo, hi, y, groups: dict | None = None) -> dict:
    cov = (y >= lo - EPS) & (y <= hi + EPS)
    out = {"nominal": NOMINAL, "coverage": float(cov.mean()), "mean_width": float((hi - lo).mean()),
           "median_width": float(np.median(hi - lo)), "n": int(len(y))}
    for name, mask in (groups or {}).items():
        if mask.any():
            out[f"coverage_{name}"] = float(cov[mask].mean())
            out[f"width_{name}"] = float((hi - lo)[mask].mean())
            out[f"n_{name}"] = int(mask.sum())
    return out
