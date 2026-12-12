"""End-to-end training & evaluation: B0 (latest CDM), B1 (XGBoost), B2 (GRU), B3 (LSTM), H (GRU embedding + features
-> XGBoost), RF (random forest), LR (logistic regression, classification only), and 09A quantile intervals.

Protocol (see docs/SCIENTIFIC_METHODOLOGY.md):
  * Event-level split (train/val/test), stratified by the dangerous label; no event crosses partitions.
  * Only events with a reliable final-risk target (final CDM < 1 day before TCA) are used.
  * For horizon H only CDMs with time_to_tca >= H enter features/sequences; events with none are excluded (reported).
  * Preprocessing (sequence scaler) fitted on training events only.
  * Validation: early stopping, calibration (isotonic vs Platt by Brier), F2 threshold, model selection (PR-AUC).
  * Test: touched once per horizon, for the reported metrics.
  * Hybrid: training-set embeddings are OUT-OF-FOLD (5-fold cross-fitting) so XGBoost never sees in-sample GRU outputs.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import torch

from intelligence import config as C
from intelligence.calibration.calibrate import f2_threshold, fit_calibrator
from intelligence.deep_learning.gru import HIDDEN, predict_gru, train_gru
import joblib

from intelligence.evaluation.metrics import classification, esa_score, regression, reliability
from intelligence.machine_learning.classic import train_classic
from intelligence.uncertainty import quantile as UQ
from intelligence.feature_engineering.features import FEATURE_NAMES, SEQ_COLS, SeqScaler, add_derived, build_features, sequences
from intelligence.machine_learning.xgb import PARAMS, train_xgb
from intelligence.preprocessing.cdm import event_table, gate, load_raw, split_events

KEEP_COLS = ["event_id", "time_to_tca", "risk", "mission_id", "c_object_type", "miss_distance", "relative_speed",
             "relative_position_r", "relative_position_t", "relative_position_n", "max_risk_estimate", "max_risk_scaling",
             "mahalanobis_distance", "c_rcs_estimate", "F10", "AP"] + [f"{o}_sigma_{a}" for o in "tc" for a in "rtn"]


def _folds(ids: np.ndarray, labels: np.ndarray, k: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    fold = np.empty(len(ids), dtype=int)
    for lab in (0, 1):
        idx = np.where(labels == lab)[0]
        rng.shuffle(idx)
        fold[idx] = np.arange(len(idx)) % k
    return fold


def _evaluate(name, yreg, ycls, high, reg_pred, score, cal, thr):
    p = cal(score)
    out = {"model": name, "classification": classification(ycls, score, p, thr), "reliability": reliability(ycls, p)}
    if reg_pred is not None:
        out["regression"] = regression(yreg, reg_pred, high)
        out["esa_score_heldout"] = esa_score(yreg, reg_pred)
    else:
        out["regression"] = None  # classification-only model (logistic regression)
    return out


def run_horizon(df, ev, split, H, out_dir, log=print):
    t0 = time.time()
    rel = ev[ev["target_reliable"]]
    gated = gate(df[df["event_id"].isin(rel.index)], H)
    feats = build_features(gated)
    eligible = feats.index
    cov = {s: {"events_reliable": int((split == s).sum()), "events_eligible": int((split.loc[eligible] == s).sum())} for s in ("train", "val", "test")}
    excluded = int(len(rel) - len(eligible))
    log(f"  H={H} d: eligible events {len(eligible)} / {len(rel)} reliable (excluded {excluded}: no CDM >= {H} d before TCA)")
    ids = {s: np.array(sorted(i for i in eligible if split.loc[i] == s)) for s in ("train", "val", "test")}
    Y = {s: (rel.loc[ids[s], "y_reg"].to_numpy(), rel.loc[ids[s], "high_risk"].to_numpy()) for s in ids}
    X = {s: feats.loc[ids[s], FEATURE_NAMES].to_numpy(dtype=float) for s in ids}

    scaler = SeqScaler().fit(gated[gated["event_id"].isin(ids["train"])])
    S = {s: sequences(gated, scaler, ids[s]) for s in ids}

    preds = {}  # model -> split -> (reg_pred, raw score)
    # B0 — latest eligible CDM risk
    preds["B0"] = {s: (np.clip(feats.loc[ids[s], "latest_risk"].to_numpy(), C.REG_FLOOR, None), feats.loc[ids[s], "latest_risk"].to_numpy()) for s in ids}
    # B1 — XGBoost on engineered features
    b1_reg, b1_cls, b1_info = train_xgb(X["train"], *Y["train"], X["val"], *Y["val"], seed=C.SEED)
    preds["B1"] = {s: (np.clip(b1_reg.predict(X[s]), C.REG_FLOOR, None), b1_cls.predict_proba(X[s])[:, 1]) for s in ids}
    # B2 — GRU on eligible CDM sequences
    log("  training B2 (GRU, full training set)")
    gru, gru_info = train_gru(S["train"], *Y["train"], S["val"], *Y["val"], seed=C.SEED, log=log)
    out = {s: predict_gru(gru, S[s]) for s in ids}
    preds["B2"] = {s: (np.clip(out[s][0], C.REG_FLOOR, None), out[s][1]) for s in ids}
    # B3 — LSTM on the same sequences (GRU vs LSTM comparison)
    log("  training B3 (LSTM, full training set)")
    lstm, lstm_info = train_gru(S["train"], *Y["train"], S["val"], *Y["val"], seed=C.SEED, log=log, cell="lstm")
    out_l = {s: predict_gru(lstm, S[s]) for s in ids}
    preds["B3"] = {s: (np.clip(out_l[s][0], C.REG_FLOOR, None), out_l[s][1]) for s in ids}
    # H — cross-fitted embeddings + engineered features -> XGBoost
    folds = _folds(ids["train"], Y["train"][1], 5, C.SEED)
    oof = np.zeros((len(ids["train"]), HIDDEN), dtype=np.float32)
    for k in range(5):
        log(f"  hybrid cross-fit fold {k + 1}/5")
        tr = np.where(folds != k)[0]
        ho = np.where(folds == k)[0]
        m, _ = train_gru([S["train"][i] for i in tr], Y["train"][0][tr], Y["train"][1][tr], S["val"], *Y["val"], seed=C.SEED + k + 1, log=log)
        oof[ho] = predict_gru(m, [S["train"][i] for i in ho])[2]
    E = {"train": oof, "val": out["val"][2], "test": out["test"][2]}
    XH = {s: np.hstack([X[s], E[s]]) for s in ids}
    h_reg, h_cls, h_info = train_xgb(XH["train"], *Y["train"], XH["val"], *Y["val"], seed=C.SEED)
    preds["H"] = {s: (np.clip(h_reg.predict(XH[s]), C.REG_FLOOR, None), h_cls.predict_proba(XH[s])[:, 1]) for s in ids}
    # RF / LR — classical comparisons on the same engineered features
    rf_reg, rf_cls, lr_cls = train_classic(X["train"], *Y["train"], seed=C.SEED)
    preds["RF"] = {s: (np.clip(rf_reg.predict(X[s]), C.REG_FLOOR, None), rf_cls.predict_proba(X[s])[:, 1]) for s in ids}
    preds["LR"] = {s: (None, lr_cls.predict_proba(X[s])[:, 1]) for s in ids}
    # 09A — quantile intervals (fit on train, conformal on validation, coverage on test)
    YQ = {s: rel.loc[ids[s], "final_risk"].to_numpy(dtype=float) for s in ids}  # unclipped final log10 risk
    qm = UQ.train_quantile(X["train"], YQ["train"], seed=C.SEED)
    qv, qt = UQ.predict_quantiles(qm, X["val"], C.RISK_FLOOR), UQ.predict_quantiles(qm, X["test"], C.RISK_FLOOR)
    Qc = UQ.conformal_q(qv, YQ["val"])
    groups = {"high_risk": Y["test"][1] == 1, "low_risk": Y["test"][1] == 0}
    otype = rel.loc[ids["test"], "c_object_type"].astype(str).to_numpy()
    for t in sorted(set(otype)):
        groups[f"type_{t.replace(' ', '_').lower()}"] = otype == t
    raw_lo, raw_hi = qt[:, 0], qt[:, 2]
    lo, med, hi = UQ.interval(qt, Qc, C.RISK_FLOOR)
    uncertainty = {"method": "XGBoost multi-quantile (0.05/0.5/0.95) on unclipped final log10 risk + split-conformal (CQR) on validation",
                   "target": f"unclipped final log10 risk (floor {C.RISK_FLOOR})", "floor": C.RISK_FLOOR,
                   "conformal_q": Qc, "best_iteration": int(qm.best_iteration),
                   "test_raw_quantiles": UQ.evaluate(raw_lo, raw_hi, YQ["test"]),
                   "test_conformal": UQ.evaluate(lo, hi, YQ["test"], groups),
                   "test_median_mae": float(np.abs(med - YQ["test"]).mean()),
                   "test_upper_flags_dangerous_recall": float(((hi >= C.HIGH_RISK_LOG10) & (Y["test"][1] == 1)).sum() / max(1, Y["test"][1].sum())),
                   "test_upper_flags_rate": float((hi >= C.HIGH_RISK_LOG10).mean()),
                   "crossing_before_fix": int((np.asarray(qm.predict(X["test"])).reshape(len(X["test"]), -1)[:, 0] >
                                               np.asarray(qm.predict(X["test"])).reshape(len(X["test"]), -1)[:, 2]).sum())}
    log(f"  09A interval coverage (test, nominal 0.90): raw {uncertainty['test_raw_quantiles']['coverage']:.3f}, "
        f"conformal {uncertainty['test_conformal']['coverage']:.3f}, mean width {uncertainty['test_conformal']['mean_width']:.2f}")

    # calibration + threshold on validation, evaluation on validation (selection) and test (reporting)
    results, calibs, thresholds = {}, {}, {}
    for name, pr in preds.items():
        cal, cinfo = fit_calibrator(pr["val"][1], Y["val"][1])
        thr = f2_threshold(cal(pr["val"][1]), Y["val"][1])
        calibs[name], thresholds[name] = cal, thr
        hi_va, hi_te = Y["val"][1] == 1, Y["test"][1] == 1
        results[name] = {
            "calibration": cinfo,
            "val": _evaluate(name, Y["val"][0], Y["val"][1], hi_va, pr["val"][0], pr["val"][1], cal, thr),
            "test": _evaluate(name, Y["test"][0], Y["test"][1], hi_te, pr["test"][0], pr["test"][1], cal, thr),
        }
    selected = max(results, key=lambda n: (results[n]["val"]["classification"]["pr_auc"],
                                           -(results[n]["val"]["regression"] or {}).get("mae", float("inf"))))
    log(f"  selected on validation PR-AUC: {selected}  ({time.time() - t0:.0f}s)")

    # artifacts
    hd = out_dir / f"h{H:g}"
    hd.mkdir(parents=True, exist_ok=True)
    b1_reg.save_model(hd / "b1_reg.json"); b1_cls.save_model(hd / "b1_cls.json")
    h_reg.save_model(hd / "h_reg.json"); h_cls.save_model(hd / "h_cls.json")
    torch.save(gru.state_dict(), hd / "gru.pt")
    torch.save(lstm.state_dict(), hd / "lstm.pt")
    joblib.dump({"rf_reg": rf_reg, "rf_cls": rf_cls, "lr_cls": lr_cls}, hd / "classic.joblib")
    qm.save_model(hd / "quantile.json")
    meta = {
        "horizon_days": H, "dataset_version": C.DATASET_VERSION, "created_utc": datetime.now(timezone.utc).isoformat(),
        "feature_schema": FEATURE_NAMES, "seq_columns": SEQ_COLS, "gru_hidden": HIDDEN, "scaler": scaler.to_json(),
        "calibration": {n: calibs[n].to_json() for n in calibs}, "thresholds": thresholds, "selected_model": selected,
        "risk_representation": f"log10 collision probability; regression target and predictions clipped at {C.REG_FLOOR}",
        "danger_label": f"final log10 risk >= {C.HIGH_RISK_LOG10}",
        "uncertainty": uncertainty,
        "training": {"xgb_params": {k: v for k, v in PARAMS.items()}, "b1": b1_info, "h": h_info, "gru": gru_info, "lstm": lstm_info,
                     "seed": C.SEED, "cross_fit_folds": 5, "split_fractions": C.SPLIT_FRACTIONS},
        "coverage": cov, "excluded_no_eligible_cdm": excluded,
        "results": results,
    }
    (hd / "model_card.json").write_text(json.dumps(meta, indent=1, default=float))
    return meta


def main(horizons=C.HORIZONS_DAYS, log=print):
    out_dir = C.MODELS_DIR
    log(f"loading {C.RAW_CSV}")
    df = add_derived(load_raw())
    ev = event_table(df)
    rel = ev[ev["target_reliable"]]
    split = split_events(rel)
    C.PROCESSED.mkdir(parents=True, exist_ok=True)
    keep = [c for c in KEEP_COLS if c in df.columns]
    compact = df[keep].copy()
    compact["split"] = compact["event_id"].map(split).fillna("excluded_unreliable_target")
    compact.to_pickle(C.PROCESSED / "cdm_compact.pkl.gz")
    ev.assign(split=split.reindex(ev.index).fillna("excluded_unreliable_target")).to_pickle(C.PROCESSED / "events.pkl.gz")
    log(f"events {len(ev)}, reliable target {len(rel)} (excluded {len(ev) - len(rel)}), "
        f"split train/val/test = {[(split == s).sum() for s in ('train', 'val', 'test')]}, high-risk {int(rel['high_risk'].sum())}")
    reg_path = out_dir / "registry.json"
    registry = json.loads(reg_path.read_text()) if reg_path.exists() else {"horizons": {}}
    if registry.get("dataset_version") not in (None, C.DATASET_VERSION):
        registry = {"horizons": {}}  # different data: start a fresh registry
    registry.update({"dataset_version": C.DATASET_VERSION, "updated_utc": datetime.now(timezone.utc).isoformat()})
    for H in horizons:
        meta = run_horizon(df, ev, split, H, out_dir, log=log)
        registry["horizons"][f"{H:g}"] = {
            "path": f"h{H:g}", "selected_model": meta["selected_model"],
            "models": {n: {"model_id": f"vyoma-{n.lower()}-h{H:g}", "test_pr_auc": meta["results"][n]["test"]["classification"]["pr_auc"],
                           "val_pr_auc": meta["results"][n]["val"]["classification"]["pr_auc"],
                           "test_mae": (meta["results"][n]["test"]["regression"] or {}).get("mae")} for n in meta["results"]},
        }
        (out_dir / "registry.json").write_text(json.dumps(registry, indent=1, default=float))
    return registry
