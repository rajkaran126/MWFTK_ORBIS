"""Evaluation metrics. Regression in clipped log10-risk space (floor -6.001)."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss


def regression(y_true, y_pred, high_mask):
    e = np.asarray(y_pred) - np.asarray(y_true)
    out = {"mae": float(np.abs(e).mean()), "rmse": float(np.sqrt((e ** 2).mean()))}
    if high_mask.any():
        out.update({"mae_high_risk": float(np.abs(e[high_mask]).mean()), "rmse_high_risk": float(np.sqrt((e[high_mask] ** 2).mean()))})
    return out


def classification(y, score_raw, p_cal, threshold, seed=0, n_boot=1000):
    y = np.asarray(y)
    pred = p_cal >= threshold
    tp, fp = int((pred & (y == 1)).sum()), int((pred & (y == 0)).sum())
    fn, tn = int((~pred & (y == 1)).sum()), int((~pred & (y == 0)).sum())
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    f2 = 5 * prec * rec / (4 * prec + rec) if prec + rec else 0.0
    ap = float(average_precision_score(y, score_raw)) if y.sum() else float("nan")
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        i = rng.integers(0, len(y), len(y))
        if 0 < y[i].sum() < len(i):
            boots.append(average_precision_score(y[i], np.asarray(score_raw)[i]))
    return {
        "threshold": threshold, "precision": prec, "recall": rec, "f1": f1, "f2": f2,
        "pr_auc": ap, "pr_auc_ci95": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))] if boots else None,
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "missed_dangerous_events": fn,
        "false_positive_recommendation_proxy": fp,
        "brier": float(brier_score_loss(y, p_cal)),
        "positives": int(y.sum()), "n": int(len(y)),
    }


def reliability(y, p, bins=10):
    edges = np.linspace(0, 1, bins + 1)
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p >= lo) & (p < hi) if hi < 1 else (p >= lo) & (p <= hi)
        if m.any():
            out.append({"bin": [float(lo), float(hi)], "mean_predicted": float(p[m].mean()), "observed_rate": float(np.asarray(y)[m].mean()), "count": int(m.sum())})
    return out
