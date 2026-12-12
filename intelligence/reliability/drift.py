"""Phase 09I: drift and novelty indicators (signals for review, NOT proof of model error).

PSI  (population stability index) per feature against the TRAINING distribution, 10 bins on training quantiles:
     PSI = sum (a_i - e_i) * ln(a_i / e_i);  common reading: < 0.1 stable, 0.1-0.25 moderate, > 0.25 major shift.
KS   two-sample Kolmogorov-Smirnov statistic and p-value per feature.
Isolation Forest fitted on training features (median-imputed); an event is "novel" when its anomaly score is below
the training 1st percentile. Feature completeness = fraction of non-missing engineered features.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import ks_2samp
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer

EPS = 1e-4


def psi(ref, cur, bins=10) -> float:
    ref, cur = np.asarray(ref, float), np.asarray(cur, float)
    ref, cur = ref[np.isfinite(ref)], cur[np.isfinite(cur)]
    if len(ref) < 20 or len(cur) < 20:
        return float("nan")
    edges = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:
        return 0.0
    e = np.histogram(np.clip(ref, edges[0], edges[-1]), edges)[0] / len(ref)
    a = np.histogram(np.clip(cur, edges[0], edges[-1]), edges)[0] / len(cur)
    e, a = np.maximum(e, EPS), np.maximum(a, EPS)
    return float(np.sum((a - e) * np.log(a / e)))


def feature_drift(X_ref, X_cur, names) -> list[dict]:
    out = []
    for j, n in enumerate(names):
        r, c = X_ref[:, j], X_cur[:, j]
        rr, cc = r[np.isfinite(r)], c[np.isfinite(c)]
        ks = ks_2samp(rr, cc) if len(rr) > 1 and len(cc) > 1 else None
        out.append({"feature": n, "psi": psi(r, c), "ks_stat": None if ks is None else float(ks.statistic),
                    "ks_p": None if ks is None else float(ks.pvalue),
                    "missing_ref": float(np.mean(~np.isfinite(r))), "missing_cur": float(np.mean(~np.isfinite(c)))})
    return sorted(out, key=lambda d: -(d["psi"] if d["psi"] == d["psi"] else -1))


class NoveltyDetector:
    def __init__(self, seed=2026):
        self.imp = SimpleImputer(strategy="median")
        self.iso = IsolationForest(n_estimators=300, random_state=seed)
        self.threshold = None

    def fit(self, X):
        Z = self.imp.fit_transform(X)
        self.iso.fit(Z)
        self.threshold = float(np.quantile(self.iso.score_samples(Z), 0.01))
        return self

    def score(self, X):
        s = self.iso.score_samples(self.imp.transform(X))
        return s, s < self.threshold


def disagreement(flags: dict[str, np.ndarray]) -> dict:
    names = list(flags)
    pair = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            pair[f"{a}|{b}"] = float(np.mean(flags[a] != flags[b]))
    stack = np.vstack([flags[n] for n in names])
    any_dis = float(np.mean(stack.min(0) != stack.max(0)))
    return {"pairwise": pair, "any_disagreement_rate": any_dis}
