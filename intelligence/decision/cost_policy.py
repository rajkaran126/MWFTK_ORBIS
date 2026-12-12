"""Phase 09B: cost-sensitive, uncertainty-aware decision policy for CDM risk predictions.

Outcomes per event: 0 = NO MANOEUVRE, 1 = MANOEUVRE ASSESSMENT (alert), 2 = HUMAN REVIEW.
    alert  if  p >= t_alert
    clear  if  p <  t_clear  AND (not use_uncertainty or upper < -6)  AND  data sufficient
    review otherwise
Objective (per event):  J = (W_FN * FN + W_FP * FP + W_HR * HR) / n
    FN = dangerous events cleared (missed), FP = non-dangerous events alerted, HR = events referred to review.
Weights are RELATIVE penalties chosen by the operator, not monetary losses. Thresholds are optimised on VALIDATION
events only and evaluated once on TEST events. A referral is counted as a cost, never as a correct decision: recall is
reported both for alerts alone and for alerts-or-referrals so referrals cannot hide errors.
"""
from __future__ import annotations

import numpy as np

DEFAULT_WEIGHTS = {"fn": 50.0, "fp": 1.0, "hr": 0.25}
NO, ALERT, REVIEW = 0, 1, 2


def decide(p, upper, sufficient, t_alert, t_clear, use_uncertainty=True):
    p = np.asarray(p, dtype=float)
    up_ok = np.ones_like(p, dtype=bool) if (upper is None or not use_uncertainty) else (np.asarray(upper) < -6.0)
    d = np.full(p.shape, REVIEW, dtype=int)
    d[(p < t_clear) & up_ok & np.asarray(sufficient, dtype=bool)] = NO
    d[p >= t_alert] = ALERT
    return d


def evaluate(d, y, w=DEFAULT_WEIGHTS) -> dict:
    y = np.asarray(y).astype(bool)
    fn, fp, hr = int((y & (d == NO)).sum()), int((~y & (d == ALERT)).sum()), int((d == REVIEW).sum())
    tp = int((y & (d == ALERT)).sum())
    pos, neg, n = int(y.sum()), int((~y).sum()), len(y)
    prec = tp / max(1, int((d == ALERT).sum()))
    rec = tp / max(1, pos)
    f2 = 5 * prec * rec / (4 * prec + rec) if prec + rec else 0.0
    return {"cost_per_event": (w["fn"] * fn + w["fp"] * fp + w["hr"] * hr) / max(1, n), "fn_missed": fn, "fp_alerts": fp,
            "reviews": hr, "review_rate": hr / max(1, n), "coverage_auto_decided": 1 - hr / max(1, n),
            "recall_alert_only": rec, "recall_alert_or_review": int((y & (d != NO)).sum()) / max(1, pos),
            "fpr_alert": fp / max(1, neg), "precision_alert": prec, "f2_alert": f2, "positives": pos, "n": n,
            "confusion": {"alert": {"dangerous": tp, "safe": fp}, "review": {"dangerous": int((y & (d == REVIEW)).sum()),
                          "safe": int((~y & (d == REVIEW)).sum())}, "clear": {"dangerous": fn, "safe": int((~y & (d == NO)).sum())}}}


REVIEW_CAP = 0.10  # at most 10 % of events may be referred (prevents "hide every error behind a referral")


def optimise(p, upper, sufficient, y, w=DEFAULT_WEIGHTS, n_grid=60, review_cap=REVIEW_CAP, baseline_thr=None) -> dict:
    """Grid over (t_alert >= t_clear) on validation quantiles of p, with and without the uncertainty rule.
    Constraints (validation): review rate <= review_cap, and alert-only recall >= the fixed-threshold baseline's, so the
    policy cannot buy a lower cost by converting alerts into referrals."""
    p = np.asarray(p, dtype=float)
    floor_recall = 0.0
    if baseline_thr is not None:
        floor_recall = evaluate(np.where(p >= baseline_thr, ALERT, NO), y, w)["recall_alert_only"]
    cand = np.unique(np.quantile(p, np.linspace(0, 1, n_grid)))
    # p is concentrated near 0 (rare positives): add the baseline threshold and the positives' own scores so the
    # baseline policy is always admissible and the optimum can never be worse than it on validation
    extra = [0.0, 1.0 + 1e-9] + ([baseline_thr] if baseline_thr is not None else []) + list(p[np.asarray(y) == 1])
    cand = np.unique(np.concatenate([cand, extra]))
    best = None
    all_ok = np.ones_like(p, dtype=bool)
    for use_s in (True, False):  # whether insufficient data forces a referral (searched, reported)
        suf = sufficient if use_s else all_ok
        for use_u in ((True, False) if upper is not None else (False,)):
          for ta in cand:
            for tc in cand[cand <= ta]:
                r = evaluate(decide(p, upper, suf, ta, tc, use_u), y, w)
                if r["review_rate"] > review_cap or r["recall_alert_only"] + 1e-12 < floor_recall:
                    continue
                key = (r["cost_per_event"], r["reviews"])
                if best is None or key < best[0]:
                    best = (key, {"t_alert": float(ta), "t_clear": float(tc), "use_uncertainty": use_u,
                                  "use_data_sufficiency": use_s, "val": r})
    if best is None:  # no admissible policy: fall back to the fixed baseline threshold, two outcomes
        ta = float(baseline_thr if baseline_thr is not None else 0.5)
        return {"t_alert": ta, "t_clear": ta, "use_uncertainty": False, "val": evaluate(decide(p, None, np.ones_like(p, bool), ta, ta, False), y, w),
                "fallback": "no threshold pair met the review cap and recall floor"}
    best[1].update({"review_cap": review_cap, "recall_floor_val": floor_recall})
    return best[1]


def baseline_fixed(p, y, thr, w=DEFAULT_WEIGHTS) -> dict:
    """Two-outcome baseline (no review): alert if p >= validation F2 threshold."""
    d = np.where(np.asarray(p) >= thr, ALERT, NO)
    return evaluate(d, y, w)


def confidence(d, lower, upper, low_data):
    """Confidence label per decision: 'Low' for referrals or data warnings (too few / incomplete CDMs, novel inputs); 'High' when the whole 90 % interval of the
    final log10 risk lies on the recommendation's side of 1e-6; otherwise 'Medium'. Vectorised over events."""
    d, lower, upper, low_data = (np.asarray(a) for a in (d, lower, upper, low_data))
    agrees = ((d == NO) & (upper < -6.0)) | ((d == ALERT) & (lower >= -6.0))
    return np.where((d == REVIEW) | low_data.astype(bool), "Low", np.where(agrees, "High", "Medium"))


def confidence_report(labels, d, y) -> dict:
    """Measured on held-out events: per label, how many decisions and how often the automatic decision was right
    (alert on a dangerous event, clear on a safe one). Referrals have no right/wrong; their dangerous share is shown."""
    labels, d, y = np.asarray(labels), np.asarray(d), np.asarray(y).astype(bool)
    out = {}
    for lab in ("High", "Medium", "Low"):
        m = labels == lab
        auto = m & (d != REVIEW)
        right = (auto & (((d == ALERT) & y) | ((d == NO) & ~y))).sum()
        out[lab] = {"n": int(m.sum()), "auto_decided": int(auto.sum()),
                    "correct_rate": float(right / auto.sum()) if auto.any() else None,
                    "missed_dangerous": int((m & (d == NO) & y).sum()), "referrals": int((m & (d == REVIEW)).sum()),
                    "referrals_dangerous": int((m & (d == REVIEW) & y).sum())}
    return out
