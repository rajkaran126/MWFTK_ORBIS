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
from intelligence.deep_learning.gru import CdmGRU, predict_gru, xray
from intelligence.feature_engineering.features import SEQ_COLS, SeqScaler, add_derived, event_features
from intelligence.machine_learning.xgb import contributions

MODEL_LABELS = {"B0": "Latest eligible CDM (baseline)", "B1": "XGBoost", "B2": "GRU", "H": "Hybrid GRU + XGBoost"}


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
        return {"total": int(len(ev)), "events": [
            {"event_id": int(i), "split": r.split, "n_cdm": int(r.n_cdm), "final_risk": float(r.final_risk),
             "final_ttca": float(r.final_ttca), "high_risk": bool(r.high_risk), "c_object_type": r.c_object_type,
             "target_reliable": bool(r.target_reliable)} for i, r in page.iterrows()]}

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
            scan = xray(hz.gru, seq)
            sel = hz.card["selected_model"]
            explain = None
            if sel in ("B1", "H"):
                Xe = x if sel == "B1" else xh
                names = hz.features + ([f"emb_{i}" for i in range(emb.shape[1])] if sel == "H" else [])
                contrib = contributions(hz.models["b1_reg" if sel == "B1" else "h_reg"], Xe)[0]
                pairs = sorted(zip(names, contrib[:-1], Xe[0]), key=lambda t: -abs(t[1]))[:10]
                explain = {"target": "predicted final log10 risk (regression model)", "bias": float(contrib[-1]),
                           "top": [{"feature": n, "contribution": float(c), "value": None if np.isnan(v) else float(v),
                                    "kind": "learned GRU embedding" if n.startswith("emb_") else "engineered from eligible CDMs"}
                                   for n, c, v in pairs]}
        models = {}
        for n, (reg, score) in out.items():
            p = float(hz.cal[n](np.array([score]))[0])
            models[n] = {"label": MODEL_LABELS[n], "predicted_final_log10_risk": float(reg), "raw_score": float(score),
                         "danger_probability_calibrated": p, "threshold": hz.thr[n], "flag_dangerous": p >= hz.thr[n],
                         "calibration_method": hz.cal[n].method,
                         "test_pr_auc": hz.card["results"][n]["test"]["classification"]["pr_auc"]}
        r = self.events.loc[event_id]
        return {
            "event_id": event_id, "horizon_days": horizon, "split": r.split,
            "in_sample": r.split in ("train", "val"),
            "n_eligible_cdms": int(len(elig)), "n_total_cdms": int(len(g)),
            "eligible_time_to_tca": elig["time_to_tca"].round(4).tolist(), "eligible_risk": elig["risk"].round(4).tolist(),
            "models": models, "selected_model": sel, "model_version": f"vyoma-{sel.lower()}-h{horizon:g}",
            "dataset_version": self.registry["dataset_version"], "explanation": explain,
            "xray": {**scan, "model": f"vyoma-b2-h{horizon:g} (GRU)"},
            "retrospective": {"final_reported_log10_risk": float(r.final_risk), "final_cdm_time_to_tca": float(r.final_ttca),
                              "dangerous": bool(r.high_risk), "note": "Reference only — never an input to the models."},
            "representation": {"risk": "log10 collision probability", "regression_floor": C.REG_FLOOR,
                               "danger_probability": "calibrated probability that the final reported risk is >= 1e-6 (not a collision probability)"},
        }
