"""End-to-end training & evaluation: B0 (latest CDM), B1 (XGBoost), B2 (GRU), B3 (LSTM), H (GRU embedding + features
-> XGBoost), RF (random forest), LR (logistic regression, classification only), and 09A quantile intervals.

Protocol (see docs/SCIENTIFIC_METHODOLOGY.md):
  * Event-level CHRONOLOGICAL split (train/val/test) by recovered TCA date; no event crosses partitions.
  * Only events with a reliable final-risk target (final CDM < 1 day before TCA) are used.
  * For horizon H only CDMs with time_to_tca >= H enter features/sequences; events with none are excluded (reported).
  * Preprocessing (sequence scaler) fitted on training events only.
  * Early stopping on the latest slice (by date) of TRAINING events; validation: calibration (isotonic vs Platt by Brier), F2 threshold.
  * Model selection: forward-chaining CV over train+val (train on earlier blocks, score the next); test never used.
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
from sklearn.metrics import average_precision_score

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
from intelligence.preprocessing.dating import event_dates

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


def _es_split(ids: np.ndarray, ycls: np.ndarray, dates: pd.Series):
    """Early-stopping slice = the LATEST events by date (>= ES_FRACTION, extended back to hold >= 2 dangerous events)."""
    o = np.lexsort((ids, dates.reindex(ids).to_numpy().astype("int64")))
    n_es = max(1, int(round(len(o) * C.ES_FRACTION)))
    while ycls[o[-n_es:]].sum() < 2 and n_es < len(o) // 3:
        n_es += 1
    return np.sort(ids[o[:-n_es]]), np.sort(ids[o[-n_es:]])


def _fit_all(gated, feats, tab, train_ids, dates, seed, log, tag=""):
    """Fit every model on `train_ids`; returns (predict(ids) -> {model: (reg, raw score)}, parts)."""
    Xof = lambda i: feats.loc[i, FEATURE_NAMES].to_numpy(dtype=float)
    Yof = lambda i: (tab.loc[i, "y_reg"].to_numpy(), tab.loc[i, "high_risk"].to_numpy())
    fid, eid = _es_split(train_ids, tab.loc[train_ids, "high_risk"].to_numpy(), dates)
    scaler = SeqScaler().fit(gated[gated["event_id"].isin(train_ids)])
    Sf, Se = sequences(gated, scaler, fid), sequences(gated, scaler, eid)
    Xf, Xe, Yf, Ye = Xof(fid), Xof(eid), Yof(fid), Yof(eid)
    log(f"  {tag}fitting events {len(fid)}; early-stopping events (latest by date) {len(eid)} ({int(Ye[1].sum())} dangerous)")
    b1_reg, b1_cls, b1_info = train_xgb(Xf, *Yf, Xe, *Ye, seed=seed)
    log(f"  {tag}training B2 (GRU)")
    gru, gru_info = train_gru(Sf, *Yf, Se, *Ye, seed=seed, log=log)
    log(f"  {tag}training B3 (LSTM)")
    lstm, lstm_info = train_gru(Sf, *Yf, Se, *Ye, seed=seed, log=log, cell="lstm")
    # hybrid: out-of-fold GRU embeddings for the fitting events; early-stopping events get the main GRU's embeddings
    folds = _folds(fid, Yf[1], 5, seed)
    oof = np.zeros((len(fid), HIDDEN), dtype=np.float32)
    for k in range(5):
        log(f"  {tag}hybrid cross-fit fold {k + 1}/5")
        tr, ho = np.where(folds != k)[0], np.where(folds == k)[0]
        m, _ = train_gru([Sf[i] for i in tr], Yf[0][tr], Yf[1][tr], Se, *Ye, seed=seed + k + 1, log=log)
        oof[ho] = predict_gru(m, [Sf[i] for i in ho])[2]
    h_reg, h_cls, h_info = train_xgb(np.hstack([Xf, oof]), *Yf, np.hstack([Xe, predict_gru(gru, Se)[2]]), *Ye, seed=seed)
    rf_reg, rf_cls, lr_cls = train_classic(Xof(train_ids), *Yof(train_ids), seed=seed)
    clip = lambda v: np.clip(v, C.REG_FLOOR, None)

    def predict(ids):  # held-out events (hybrid uses the main GRU's embeddings)
        X, S = Xof(ids), sequences(gated, scaler, ids)
        g, l = predict_gru(gru, S), predict_gru(lstm, S)
        XH, lat = np.hstack([X, g[2]]), feats.loc[ids, "latest_risk"].to_numpy()
        return {"B0": (clip(lat), lat), "B1": (clip(b1_reg.predict(X)), b1_cls.predict_proba(X)[:, 1]),
                "B2": (clip(g[0]), g[1]), "B3": (clip(l[0]), l[1]), "H": (clip(h_reg.predict(XH)), h_cls.predict_proba(XH)[:, 1]),
                "RF": (clip(rf_reg.predict(X)), rf_cls.predict_proba(X)[:, 1]), "LR": (None, lr_cls.predict_proba(X)[:, 1])}
    parts = {"scaler": scaler, "b1_reg": b1_reg, "b1_cls": b1_cls, "gru": gru, "lstm": lstm, "h_reg": h_reg, "h_cls": h_cls,
             "rf_reg": rf_reg, "rf_cls": rf_cls, "lr_cls": lr_cls, "n_fit": int(len(fid)), "n_es": int(len(eid)),
             "infos": {"b1": b1_info, "h": h_info, "gru": gru_info, "lstm": lstm_info}}
    return predict, parts


def _forward_cv(gated, feats, tab, pool_ids, dates, log):
    """Forward-chaining CV: pool sorted by date into CV_BLOCKS blocks; fold k trains on blocks < k, scores block k.
    Out-of-fold predictions are pooled per model (PR-AUC on raw scores, MAE on the clipped target)."""
    o = pool_ids[np.lexsort((pool_ids, dates.reindex(pool_ids).to_numpy().astype("int64")))]
    blocks = np.array_split(o, C.CV_BLOCKS)
    got, folds = {}, []
    for k in range(1, C.CV_BLOCKS):
        tr, te = np.sort(np.concatenate(blocks[:k])), np.sort(blocks[k])
        predict, _ = _fit_all(gated, feats, tab, tr, dates, C.SEED, log, tag=f"[cv {k}/{C.CV_BLOCKS - 1}] ")
        y = tab.loc[te, "high_risk"].to_numpy()
        folds.append({"train_events": int(len(tr)), "scored_events": int(len(te)), "scored_dangerous": int(y.sum()),
                      "scored_from": str(dates[te].min().date()), "scored_to": str(dates[te].max().date())})
        for n, (reg, sc) in predict(te).items():
            g = got.setdefault(n, {"reg": [], "sc": [], "yr": [], "y": []})
            g["sc"].append(sc); g["y"].append(y); g["yr"].append(tab.loc[te, "y_reg"].to_numpy())
            g["reg"].append(reg)
    models = {}
    for n, g in got.items():
        y, sc = np.concatenate(g["y"]), np.concatenate(g["sc"])
        mae = None if g["reg"][0] is None else float(np.abs(np.concatenate(g["reg"]) - np.concatenate(g["yr"])).mean())
        models[n] = {"pr_auc": float(average_precision_score(y, np.nan_to_num(sc, nan=-1e9))), "mae": mae}
    log("  forward-chaining CV (pooled out-of-fold): " + ", ".join(f"{n} {m['pr_auc']:.3f}" for n, m in models.items()))
    return {"method": f"forward-chaining CV over train+val, {C.CV_BLOCKS} date-ordered blocks", "folds": folds,
            "dangerous_scored": int(sum(f["scored_dangerous"] for f in folds)), "models": models}


def _evaluate(name, yreg, ycls, high, reg_pred, score, cal, thr):
    p = cal(score)
    out = {"model": name, "classification": classification(ycls, score, p, thr), "reliability": reliability(ycls, p)}
    if reg_pred is not None:
        out["regression"] = regression(yreg, reg_pred, high)
        out["esa_score_heldout"] = esa_score(yreg, reg_pred)
    else:
        out["regression"] = None  # classification-only model (logistic regression)
    return out


def run_horizon(df, ev, split, H, out_dir, dates, log=print):
    t0 = time.time()
    rel = ev.loc[split.index]  # reliable-target events that have a recovered date
    gated = gate(df[df["event_id"].isin(rel.index)], H)
    feats = build_features(gated)
    eligible = feats.index
    cov = {s: {"events_reliable": int((split == s).sum()), "events_eligible": int((split.loc[eligible] == s).sum())} for s in ("train", "val", "test")}
    excluded = int(len(rel) - len(eligible))
    log(f"  H={H} d: eligible events {len(eligible)} / {len(rel)} reliable (excluded {excluded}: no CDM >= {H} d before TCA)")
    ids = {s: np.array(sorted(i for i in eligible if split.loc[i] == s)) for s in ("train", "val", "test")}
    Y = {s: (rel.loc[ids[s], "y_reg"].to_numpy(), rel.loc[ids[s], "high_risk"].to_numpy()) for s in ids}
    X = {s: feats.loc[ids[s], FEATURE_NAMES].to_numpy(dtype=float) for s in ids}

    # Model selection by FORWARD-CHAINING cross-validation over train+val (date order kept: always train on the past,
    # score on the next block), then the deployed models are fitted on the training events.
    cv = _forward_cv(gated, feats, rel, np.concatenate([ids["train"], ids["val"]]), dates, log)
    predict, parts = _fit_all(gated, feats, rel, ids["train"], dates, C.SEED, log)
    preds = {}  # model -> split -> (reg_pred, raw score)
    for s_ in ("val", "test"):
        for n, v in predict(ids[s_]).items():
            preds.setdefault(n, {})[s_] = v
    scaler = parts["scaler"]
    b1_reg, b1_cls, gru, lstm, h_reg, h_cls = (parts[k] for k in ("b1_reg", "b1_cls", "gru", "lstm", "h_reg", "h_cls"))
    rf_reg, rf_cls, lr_cls = parts["rf_reg"], parts["rf_cls"], parts["lr_cls"]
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
    # Selection on the forward-chaining CV only (never on test): alarm = best pooled PR-AUC, risk value = lowest pooled MAE.
    selected = max(cv["models"], key=lambda n: cv["models"][n]["pr_auc"])
    regression = min((n for n in cv["models"] if cv["models"][n]["mae"] is not None), key=lambda n: cv["models"][n]["mae"])
    log(f"  selected by forward-chaining CV: alarm {selected} (PR-AUC {cv['models'][selected]['pr_auc']:.3f}), "
        f"risk value {regression} (MAE {cv['models'][regression]['mae']:.4f})  ({time.time() - t0:.0f}s)")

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
        "calibration": {n: calibs[n].to_json() for n in calibs}, "thresholds": thresholds, "selected_model": selected, "regression_model": regression,
        "risk_representation": f"log10 collision probability; regression target and predictions clipped at {C.REG_FLOOR}",
        "danger_label": f"final log10 risk >= {C.HIGH_RISK_LOG10}",
        "uncertainty": uncertainty,
        "selection": cv,
        "training": {"xgb_params": {k: v for k, v in PARAMS.items()}, **parts["infos"],
                     "seed": C.SEED, "cross_fit_folds": 5, "split_fractions": C.SPLIT_FRACTIONS,
                     "early_stopping_events": parts["n_es"], "fitting_events": parts["n_fit"],
                     "split_method": "chronological by recovered TCA date (space-weather matching)"},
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
    dates = event_dates(df)
    ev = ev.join(dates)  # recovered TCA date estimate + plausible range, kept for display and audit
    split = split_events(ev[ev["target_reliable"]], dates)
    rel = ev.loc[split.index]
    log(f"chronological split by recovered TCA date: train to {dates.tca_date[split[split == 'train'].index].max().date()}, "
        f"val to {dates.tca_date[split[split == 'val'].index].max().date()}, test to {dates.tca_date[split[split == 'test'].index].max().date()}; "
        f"reliable events without a date: {int(ev['target_reliable'].sum() - len(split))}")
    C.PROCESSED.mkdir(parents=True, exist_ok=True)
    keep = [c for c in KEEP_COLS if c in df.columns]
    compact = df[keep].copy()
    compact["split"] = compact["event_id"].map(split).fillna("excluded")
    compact.to_pickle(C.PROCESSED / "cdm_compact.pkl.gz")
    ev.assign(split=split.reindex(ev.index).fillna("excluded")).to_pickle(C.PROCESSED / "events.pkl.gz")
    log(f"events {len(ev)}, reliable target {len(rel)} (excluded {len(ev) - len(rel)}), "
        f"split train/val/test = {[(split == s).sum() for s in ('train', 'val', 'test')]}, high-risk {int(rel['high_risk'].sum())}")
    reg_path = out_dir / "registry.json"
    registry = json.loads(reg_path.read_text()) if reg_path.exists() else {"horizons": {}}
    if registry.get("dataset_version") not in (None, C.DATASET_VERSION):
        registry = {"horizons": {}}  # different data: start a fresh registry
    registry.update({"dataset_version": C.DATASET_VERSION, "updated_utc": datetime.now(timezone.utc).isoformat()})
    for H in horizons:
        meta = run_horizon(df, ev, split, H, out_dir, dates.tca_date, log=log)
        registry["horizons"][f"{H:g}"] = {
            "path": f"h{H:g}", "selected_model": meta["selected_model"], "regression_model": meta["regression_model"],
            "models": {n: {"model_id": f"vyoma-{n.lower()}-h{H:g}", "test_pr_auc": meta["results"][n]["test"]["classification"]["pr_auc"],
                           "val_pr_auc": meta["results"][n]["val"]["classification"]["pr_auc"],
                           "test_mae": (meta["results"][n]["test"]["regression"] or {}).get("mae")} for n in meta["results"]},
        }
        (out_dir / "registry.json").write_text(json.dumps(registry, indent=1, default=float))
    return registry
