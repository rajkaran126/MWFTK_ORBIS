"""Inference over historical CDM events with the trained, versioned models.

Every prediction applies the same information gate as training (time_to_tca >= H). The event's final reported risk
is returned separately as a retrospective reference and is never an input.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import xgboost as xgb

from intelligence import config as C
from intelligence.calibration.calibrate import Calibrator
from intelligence.deep_learning.gru import CdmGRU, CdmLSTM, predict_gru, xray
from intelligence.uncertainty import quantile as UQ
from intelligence.feature_engineering.features import SEQ_COLS, SeqScaler, add_derived, event_features
from intelligence.machine_learning.xgb import contributions

MODEL_LABELS = {"B0": "Latest eligible CDM (baseline)", "B1": "XGBoost", "B2": "GRU", "B3": "LSTM", "H": "Hybrid GRU + XGBoost",
                "RF": "Random forest", "LR": "Logistic regression (classification only)"}
LOW_COMPLETENESS, MIN_CDMS, WIDE_INTERVAL = 0.8, 3, 2.0  # data-sufficiency warnings (interval width in log10 units)


class InsufficientData(ValueError):
    pass


class _Horizon:
    def __init__(self, d: Path):
        self.card = json.loads((d / "model_card.json").read_text())
        self.features = self.card["feature_schema"]
        self.scaler = SeqScaler.from_json(self.card["scaler"])
        self.cal = {n: Calibrator.from_json(c) for n, c in self.card["calibration"].items()}
        self.thr = self.card["thresholds"]
        self.models = {}
        for k in ("b1_reg", "b1_cls", "h_reg", "h_cls"):
            m = xgb.XGBRegressor() if k.endswith("reg") else xgb.XGBClassifier()
            m.load_model(d / f"{k}.json")
            self.models[k] = m
        self.gru = CdmGRU(len(self.card["seq_columns"]), self.card["gru_hidden"])
        self.gru.load_state_dict(torch.load(d / "gru.pt", weights_only=True))
        self.gru.eval()
        # Optional artifacts (added by the continuation retraining; older registries simply lack them)
        self.lstm = None
        if (d / "lstm.pt").exists():
            self.lstm = CdmLSTM(len(self.card["seq_columns"]), self.card["gru_hidden"])
            self.lstm.load_state_dict(torch.load(d / "lstm.pt", weights_only=True))
            self.lstm.eval()
        self.classic = None
        if (d / "classic.joblib").exists():
            import joblib
            self.classic = joblib.load(d / "classic.joblib")
        self.policy = json.loads((d / "policy.json").read_text()) if (d / "policy.json").exists() else None
        self.decisions = json.loads((d / "decisions.json").read_text()) if (d / "decisions.json").exists() else {}
        self.novelty = None
        if (d / "drift.joblib").exists():
            import joblib
            self.novelty = joblib.load(d / "drift.joblib")
        self.quantile = None
        if (d / "quantile.json").exists() and self.card.get("uncertainty"):
            self.quantile = xgb.XGBRegressor()
            self.quantile.load_model(d / "quantile.json")


class Engine:
    def __init__(self, models_dir: Path = C.MODELS_DIR, processed: Path = C.PROCESSED):
        self.registry = json.loads((models_dir / "registry.json").read_text())
        self.cdm = add_derived(pd.read_pickle(processed / "cdm_compact.pkl.gz"))
        self.events = pd.read_pickle(processed / "events.pkl.gz")
        self.horizons = {float(h): _Horizon(models_dir / v["path"]) for h, v in self.registry["horizons"].items()}
        self._lock = threading.Lock()  # torch/xgboost inference is serialised (cheap, keeps memory predictable)
        self._groups = dict(tuple(self.cdm.groupby("event_id", sort=False)))

    # ------------------------------------------------------------------ queries
    def list_events(self, split: str | None = None, high_risk: bool | None = None, limit: int = 200, offset: int = 0) -> dict:
        ev = self.events
        if split:
            ev = ev[ev["split"] == split]
        if high_risk is not None:
            ev = ev[ev["high_risk"] == int(high_risk)]
        page = ev.iloc[offset:offset + limit]
        hz2 = self.horizons.get(C.MANDATORY_HORIZON)
        dec = hz2.decisions if hz2 else {}  # precomputed by scripts/phase09-analysis.py for validation and test events
        return {"total": int(len(ev)), "events": [
            {"event_id": int(i), "split": r.split, "n_cdm": int(r.n_cdm), "final_risk": float(r.final_risk),
             "final_ttca": float(r.final_ttca), "high_risk": bool(r.high_risk), "c_object_type": r.c_object_type,
             "target_reliable": bool(r.target_reliable),
             "recommendation_48h": dict(zip(("outcome", "confidence", "danger_probability_calibrated"), dec[str(i)])) if str(i) in dec else None}
            for i, r in page.iterrows()]}

    def event_history(self, event_id: int, horizon: float = C.MANDATORY_HORIZON) -> dict:
        g = self._groups.get(event_id)
        if g is None:
            raise KeyError(event_id)
        r = self.events.loc[event_id]
        cols = ["time_to_tca", "risk", "miss_distance", "relative_speed", "max_risk_estimate", "c_sigma_r", "t_sigma_r"]
        return {"event_id": event_id, "split": r.split, "c_object_type": r.c_object_type, "horizon_days": horizon,
                "final_risk": float(r.final_risk), "high_risk": bool(r.high_risk), "target_reliable": bool(r.target_reliable),
                "cdms": [{**{c: (None if pd.isna(v) else float(v)) for c, v in zip(cols, row)}, "eligible": bool(row[0] >= horizon)}
                         for row in g[cols].itertuples(index=False)]}

    # ------------------------------------------------------------------ prediction
    def predict(self, event_id: int, horizon: float = C.MANDATORY_HORIZON) -> dict:
        if horizon not in self.horizons:
            raise InsufficientData(f"no trained models for horizon {horizon:g} days (available: {sorted(self.horizons)})")
        g = self._groups.get(event_id)
        if g is None:
            raise KeyError(event_id)
        hz = self.horizons[horizon]
        elig = g[g["time_to_tca"] >= horizon]
        if elig.empty:
            raise InsufficientData(f"event {event_id} has no CDM available {horizon:g} days before TCA")
        f = event_features(elig)
        x = np.array([[f[n] for n in hz.features]], dtype=float)
        seq = hz.scaler.transform(elig)
        with self._lock:
            out = {}
            out["B0"] = (max(f["latest_risk"], C.REG_FLOOR), f["latest_risk"])
            out["B1"] = (max(float(hz.models["b1_reg"].predict(x)[0]), C.REG_FLOOR), float(hz.models["b1_cls"].predict_proba(x)[0, 1]))
            pr, pc, emb = predict_gru(hz.gru, [seq])
            out["B2"] = (max(float(pr[0]), C.REG_FLOOR), float(pc[0]))
            xh = np.hstack([x, emb])
            out["H"] = (max(float(hz.models["h_reg"].predict(xh)[0]), C.REG_FLOOR), float(hz.models["h_cls"].predict_proba(xh)[0, 1]))
            if hz.lstm is not None:
                lr_, lc_, _ = predict_gru(hz.lstm, [seq])
                out["B3"] = (max(float(lr_[0]), C.REG_FLOOR), float(lc_[0]))
            if hz.classic is not None:
                out["RF"] = (max(float(hz.classic["rf_reg"].predict(x)[0]), C.REG_FLOOR), float(hz.classic["rf_cls"].predict_proba(x)[0, 1]))
                out["LR"] = (None, float(hz.classic["lr_cls"].predict_proba(x)[0, 1]))
            uncertainty = None
            if hz.quantile is not None:
                u = hz.card["uncertainty"]
                fl = u.get("floor", C.RISK_FLOOR)
                q = UQ.predict_quantiles(hz.quantile, x, fl)
                lo, med, hi = UQ.interval(q, u["conformal_q"], fl)
                uncertainty = {"lower_log10": float(lo[0]), "median_log10": float(med[0]), "upper_log10": float(hi[0]),
                               "nominal_coverage": UQ.NOMINAL, "measured_test_coverage": u["test_conformal"]["coverage"],
                               "method": u["method"], "model_version": f"orbis-q-h{horizon:g}",
                               "note": "Statistical interval for the FINAL REPORTED log10 risk (unclipped; -30 = reported risk 0). "
                                       "It is not a physical collision probability."}
            scan = xray(hz.gru, seq)
            sel = hz.card["selected_model"]  # alarm model: danger probability and flag
            reg_m = hz.card.get("regression_model", sel)  # risk-value model (older cards: same as the alarm model)
            # Exact TreeSHAP for the model behind the risk value when it is tree-based XGBoost; otherwise for B1, labelled so.
            ex = reg_m if reg_m in ("B1", "H") else "B1"
            Xe = x if ex == "B1" else xh
            names = hz.features + ([f"emb_{i}" for i in range(emb.shape[1])] if ex == "H" else [])
            contrib = contributions(hz.models["b1_reg" if ex == "B1" else "h_reg"], Xe)[0]
            pairs = sorted(zip(names, contrib[:-1], Xe[0]), key=lambda t: -abs(t[1]))[:10]
            if True:
                explain = {"target": "predicted final log10 risk (regression model)", "bias": float(contrib[-1]),
                           "explains_model": ex, "matches_selected_model": ex == sel,
                           "top": [{"feature": n, "contribution": float(c), "value": None if np.isnan(v) else float(v),
                                    "kind": "learned GRU embedding" if n.startswith("emb_") else "engineered from eligible CDMs"}
                                   for n, c, v in pairs]}
        models = {}
        for n, (reg, score) in out.items():
            if n not in hz.cal:
                continue
            p = float(hz.cal[n](np.array([score]))[0])
            models[n] = {"label": MODEL_LABELS[n], "predicted_final_log10_risk": None if reg is None else float(reg), "raw_score": float(score),
                         "danger_probability_calibrated": p, "threshold": hz.thr[n], "flag_dangerous": p >= hz.thr[n],
                         "calibration_method": hz.cal[n].method,
                         "test_pr_auc": hz.card["results"][n]["test"]["classification"]["pr_auc"]}
        r = self.events.loc[event_id]
        vals = elig[[c for c in SEQ_COLS if c in elig.columns]].astype(float)
        completeness = float(vals.notna().to_numpy().mean()) if vals.size else 0.0
        warnings = []
        if len(elig) < MIN_CDMS:
            warnings.append(f"only {len(elig)} eligible CDM(s) (< {MIN_CDMS})")
        if completeness < LOW_COMPLETENESS:
            warnings.append(f"input completeness {completeness:.0%} (< {LOW_COMPLETENESS:.0%})")
        point = models[reg_m]["predicted_final_log10_risk"]
        point_src = reg_m
        if point is None and uncertainty:  # classification-only risk model: use the quantile median, labelled
            point, point_src = uncertainty["median_log10"], "quantile median (risk model has no regression head)"
        if uncertainty:
            if point_src == reg_m:  # one forecast: the range always contains the risk value shown
                lo_, hi_ = UQ.anchor([uncertainty["lower_log10"]], [uncertainty["upper_log10"]], [point], C.REG_FLOOR)
                uncertainty.update(lower_log10=float(lo_[0]), upper_log10=float(hi_[0]), anchored_on=reg_m,
                                   measured_test_coverage=(hz.policy or {}).get("interval_test_coverage", uncertainty["measured_test_coverage"]))
                uncertainty["note"] += (f" Widened where needed to contain the {reg_m} risk value, so the range and the risk value agree"
                                        " (widening never lowers coverage).")
            uncertainty.pop("median_log10", None)
        if uncertainty and uncertainty["upper_log10"] - uncertainty["lower_log10"] > WIDE_INTERVAL:
            warnings.append(f"wide uncertainty interval ({uncertainty['upper_log10'] - uncertainty['lower_log10']:.1f} log10 units)")
        novel = None
        if hz.novelty is not None:
            sc_, fl_ = hz.novelty.score(x)
            novel = {"anomaly_score": float(sc_[0]), "novel": bool(fl_[0]),
                     "note": "Isolation Forest vs training features; novelty is a review signal, not proof of error."}
            if fl_[0]:
                warnings.append("inputs unlike the training distribution (Isolation Forest)")
        shadow_flags = {n: m["flag_dangerous"] for n, m in models.items()}
        shadow = {"flags": shadow_flags, "agree": len(set(shadow_flags.values())) == 1,
                  "flagged_by": sorted(n for n, f in shadow_flags.items() if f),
                  "note": "Shadow mode: every model run on the identical eligible observations; nothing changes mission state."}
        cost = recommendation = None
        if hz.policy and uncertainty:
            from intelligence.decision import cost_policy as CP
            pol = hz.policy
            p_sel = models[sel]["danger_probability_calibrated"]
            d = int(CP.decide(np.array([p_sel]), np.array([uncertainty["upper_log10"]]),
                              np.array([(len(elig) >= MIN_CDMS and completeness >= LOW_COMPLETENESS) or not pol.get("use_data_sufficiency", True)]),
                              pol["t_alert"], pol["t_clear"], pol["use_uncertainty"])[0])
            cost = {"outcome": ("NO_MANOEUVRE", "MANOEUVRE_ASSESSMENT", "HUMAN_REVIEW")[d], "t_alert": pol["t_alert"],
                    "t_clear": pol["t_clear"], "use_uncertainty": pol["use_uncertainty"], "weights": CP.DEFAULT_WEIGHTS,
                    "test_metrics": pol["test"], "note": "Thresholds optimised on validation events for the stated relative weights."}
            data_warn = [w for w in warnings if not w.startswith("wide uncertainty interval")]  # the interval already decides High vs Medium
            lab = str(CP.confidence([d], [uncertainty["lower_log10"]], [uncertainty["upper_log10"]], [bool(data_warn)])[0])
            why = {0: f"calibrated P(dangerous) {p_sel:.3f} is below the clear threshold {pol['t_clear']:.3f}",
                   1: f"calibrated P(dangerous) {p_sel:.3f} is at or above the alert threshold {pol['t_alert']:.3f}",
                   2: "the evidence is between the clear and alert thresholds, or the data/uncertainty checks do not allow an automatic clear"}[d]
            reasons = [why] + warnings
            if lab == "High":
                reasons.append("the whole 90 % interval of the final risk is on the same side of 1e-6 as the recommendation")
            elif d != 2 and not warnings:
                reasons.append("the 90 % interval of the final risk crosses 1e-6")
            recommendation = {"outcome": cost["outcome"], "confidence": lab, "danger_probability_calibrated": p_sel,
                              "model": sel, "reasons": reasons,
                              "measured_on_test": (pol.get("confidence_test") or {}).get(lab),
                              "note": "Advisory per-event recommendation from historical CDMs; operators decide."}
        data_quality = {"n_eligible_cdms": int(len(elig)), "completeness": round(completeness, 4), "novelty": novel,
                        "latest_eligible_time_to_tca_days": float(elig["time_to_tca"].min()),
                        "earliest_eligible_time_to_tca_days": float(elig["time_to_tca"].max()),
                        "warnings": warnings, "low_confidence": bool(warnings)}
        return {
            "point_forecast_log10": point, "point_forecast_source": point_src,
            "uncertainty": uncertainty, "data_quality": data_quality, "shadow": shadow, "cost_policy": cost, "recommendation": recommendation,
            "event_id": event_id, "horizon_days": horizon, "split": r.split,
            "in_sample": r.split in ("train", "val"),
            "n_eligible_cdms": int(len(elig)), "n_total_cdms": int(len(g)),
            "eligible_time_to_tca": elig["time_to_tca"].round(4).tolist(), "eligible_risk": elig["risk"].round(4).tolist(),
            "models": models, "selected_model": sel, "regression_model": reg_m,
            "model_version": f"orbis-{sel.lower()}" + (f"+{reg_m.lower()}" if reg_m != sel else "") + f"-h{horizon:g}",
            "dataset_version": self.registry["dataset_version"], "explanation": explain,
            "xray": {**scan, "model": f"orbis-b2-h{horizon:g} (GRU)"},
            "retrospective": {"final_reported_log10_risk": float(r.final_risk), "final_cdm_time_to_tca": float(r.final_ttca),
                              "dangerous": bool(r.high_risk), "note": "Reference only — never an input to the models."},
            "representation": {"risk": "log10 collision probability", "regression_floor": C.REG_FLOOR,
                               "danger_probability": "calibrated probability that the final reported risk is >= 1e-6 (not a collision probability)"},
        }
