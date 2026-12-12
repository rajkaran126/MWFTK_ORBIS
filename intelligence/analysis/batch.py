"""Batch inference of every saved model on the validation and test events of one horizon.

Reproduces the training pipeline's leakage-safe inputs exactly (same split seed, same horizon gate, same features and
training-fitted sequence scaler loaded from the model card) and runs the SAVED artifacts — no retraining. Used by the
Phase 09 analyses (cost-sensitive policy, multi-horizon warnings, shadow mode, ablation).
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from intelligence import config as C
from intelligence.deep_learning.gru import predict_gru
from intelligence.feature_engineering.features import FEATURE_NAMES, add_derived, build_features, sequences
from intelligence.inference import _Horizon
from intelligence.preprocessing.cdm import event_table, gate, load_raw, split_events
from intelligence.preprocessing.dating import event_dates
from intelligence.uncertainty import quantile as UQ


@lru_cache(maxsize=1)
def dataset():
    df = add_derived(load_raw())
    ev = event_table(df)
    split = split_events(ev[ev["target_reliable"]], event_dates(df))  # same chronological split as training
    rel = ev.loc[split.index]
    return df, ev, rel, split


def run(H: float, splits=("train", "val", "test")) -> dict:
    df, ev, rel, split = dataset()
    hz = _Horizon(C.MODELS_DIR / f"h{H:g}")
    gated = gate(df[df["event_id"].isin(rel.index)], H)
    feats = build_features(gated)
    out = {"H": H, "selected": hz.card["selected_model"], "thresholds": hz.thr}
    for s in splits:
        ids = np.array(sorted(i for i in feats.index if split.loc[i] == s))
        X = feats.loc[ids, FEATURE_NAMES].to_numpy(dtype=float)
        S = sequences(gated, hz.scaler, ids)
        n_cdm = gated.groupby("event_id").size().reindex(ids).to_numpy()
        comp = gated.groupby("event_id").apply(lambda g: float(g[[c for c in hz.card["seq_columns"] if c in g]].notna().to_numpy().mean()),
                                               include_groups=False).reindex(ids).to_numpy()
        pr, pc, emb = predict_gru(hz.gru, S)
        sc = {"B0": feats.loc[ids, "latest_risk"].to_numpy(), "B1": hz.models["b1_cls"].predict_proba(X)[:, 1], "B2": pc,
              "H": hz.models["h_cls"].predict_proba(np.hstack([X, emb]))[:, 1]}
        reg = {"B0": np.clip(feats.loc[ids, "latest_risk"].to_numpy(), C.REG_FLOOR, None),
               "B1": np.clip(hz.models["b1_reg"].predict(X), C.REG_FLOOR, None), "B2": np.clip(pr, C.REG_FLOOR, None),
               "H": np.clip(hz.models["h_reg"].predict(np.hstack([X, emb])), C.REG_FLOOR, None)}
        if hz.lstm is not None:
            lr_, lc_, _ = predict_gru(hz.lstm, S)
            sc["B3"], reg["B3"] = lc_, np.clip(lr_, C.REG_FLOOR, None)
        if hz.classic is not None:
            sc["RF"], reg["RF"] = hz.classic["rf_cls"].predict_proba(X)[:, 1], np.clip(hz.classic["rf_reg"].predict(X), C.REG_FLOOR, None)
            sc["LR"] = hz.classic["lr_cls"].predict_proba(X)[:, 1]
        p = {n: hz.cal[n](sc[n]) for n in sc if n in hz.cal}
        unc = None
        if hz.quantile is not None:
            u = hz.card["uncertainty"]
            q = UQ.predict_quantiles(hz.quantile, X, u.get("floor", C.RISK_FLOOR))
            lo, med, hi = UQ.interval(q, u["conformal_q"], u.get("floor", C.RISK_FLOOR))
            rm = hz.card.get("regression_model", hz.card["selected_model"])
            if reg.get(rm) is not None:  # same range the live prediction shows: anchored on the risk value
                lo, hi = UQ.anchor(lo, hi, reg[rm], C.REG_FLOOR)
            unc = {"lo": lo, "med": med, "hi": hi}
        out[s] = {"ids": ids, "X": X, "y_reg": rel.loc[ids, "y_reg"].to_numpy(), "y_final": rel.loc[ids, "final_risk"].to_numpy(),
                  "y": rel.loc[ids, "high_risk"].to_numpy(), "otype": rel.loc[ids, "c_object_type"].astype(str).to_numpy(),
                  "score": sc, "p": p, "reg": reg, "unc": unc, "n_cdm": n_cdm, "completeness": comp}
    return out
