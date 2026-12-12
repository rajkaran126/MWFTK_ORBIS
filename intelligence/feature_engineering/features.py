"""Event-level engineered features and per-CDM sequences, computed ONLY from gated (eligible) CDMs."""
from __future__ import annotations

import numpy as np
import pandas as pd

from intelligence import config as C

SEQ_COLS = [  # per-CDM inputs to the recurrent model (log-scaled where heavy-tailed)
    "risk", "time_to_tca", "log_miss", "relative_speed", "relative_position_r", "relative_position_t",
    "relative_position_n", "log_max_risk_estimate", "log_max_risk_scaling", "log_t_sigma_r", "log_t_sigma_t",
    "log_t_sigma_n", "log_c_sigma_r", "log_c_sigma_t", "log_c_sigma_n", "log_mahalanobis", "gap_days",
]


def _log10(x):
    return np.log10(np.clip(np.asarray(x, dtype=float), 1e-12, None))


def add_derived(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d["log_miss"] = _log10(d["miss_distance"])
    d["log_max_risk_estimate"] = d["max_risk_estimate"]  # already log10 in the dataset
    d["log_max_risk_scaling"] = _log10(d["max_risk_scaling"])
    for o in ("t", "c"):
        for a in ("r", "t", "n"):
            d[f"log_{o}_sigma_{a}"] = _log10(d[f"{o}_sigma_{a}"])
    if "mahalanobis_distance" not in d:
        d["mahalanobis_distance"] = np.nan
    d["log_mahalanobis"] = np.log10(1.0 + d["mahalanobis_distance"].clip(lower=0))
    d["gap_days"] = (-d.groupby("event_id")["time_to_tca"].diff()).fillna(0.0)
    return d


def _slope(x, y):
    if len(x) < 2 or np.ptp(x) == 0:
        return 0.0
    return float(np.polyfit(x, y, 1)[0])


FEATURE_NAMES: list[str] = []


def event_features(g: pd.DataFrame) -> dict:
    """Features for one event from its ELIGIBLE CDMs only (g sorted chronologically)."""
    r, t = g["risk"].to_numpy(), g["time_to_tca"].to_numpy()
    lm = g["log_miss"].to_numpy()
    last = g.iloc[-1]
    f = {
        "latest_risk": r[-1], "mean_risk": r.mean(), "max_risk": r.max(), "min_risk": r.min(),
        "std_risk": r.std() if len(r) > 1 else 0.0,
        "risk_slope_per_day": -_slope(t, r),  # positive = risk increasing toward TCA
        "last_risk_change": r[-1] - r[-2] if len(r) > 1 else 0.0,
        "n_eligible": len(r), "latest_ttca": t[-1], "first_ttca": t[0], "span_days": t[0] - t[-1],
        "mean_gap_days": (t[0] - t[-1]) / (len(t) - 1) if len(t) > 1 else 0.0,
        "latest_log_miss": lm[-1], "mean_log_miss": lm.mean(), "std_log_miss": lm.std() if len(lm) > 1 else 0.0,
        "miss_slope_per_day": -_slope(t, lm),
        "latest_rel_speed": last["relative_speed"],
        "latest_max_risk_estimate": last["max_risk_estimate"], "latest_log_max_risk_scaling": last["log_max_risk_scaling"],
        "latest_mahalanobis": last["mahalanobis_distance"],
        "latest_c_rcs_estimate": last.get("c_rcs_estimate", np.nan),
        "latest_F10": last.get("F10", np.nan), "latest_AP": last.get("AP", np.nan),
    }
    for o in ("t", "c"):
        for a in ("r", "t", "n"):
            col = g[f"log_{o}_sigma_{a}"].to_numpy()
            f[f"latest_log_{o}_sigma_{a}"] = col[-1]
        f[f"{o}_sigma_shrink"] = g[f"log_{o}_sigma_r"].iloc[-1] - g[f"log_{o}_sigma_r"].iloc[0]
    for ot in C.OBJECT_TYPES:
        f[f"obj_{ot.replace(' ', '_').lower()}"] = float(last["c_object_type"] == ot)
    return f


def build_features(gated: pd.DataFrame) -> pd.DataFrame:
    rows = {eid: event_features(g) for eid, g in gated.groupby("event_id", sort=True)}
    out = pd.DataFrame.from_dict(rows, orient="index")
    out.index.name = "event_id"
    FEATURE_NAMES[:] = list(out.columns)
    return out


class SeqScaler:
    """Median-impute + standardise per-CDM inputs. Fitted on TRAINING events only."""

    def fit(self, gated_train: pd.DataFrame) -> "SeqScaler":
        x = gated_train[SEQ_COLS].astype(float)
        self.median = x.median().fillna(0.0)
        z = x.fillna(self.median)
        self.mean, self.std = z.mean(), z.std().replace(0, 1.0).fillna(1.0)
        return self

    def transform(self, g: pd.DataFrame) -> np.ndarray:
        z = (g[SEQ_COLS].astype(float).fillna(self.median) - self.mean) / self.std
        return np.nan_to_num(z.to_numpy(dtype=np.float32))

    def to_json(self) -> dict:
        return {k: getattr(self, k).to_dict() for k in ("median", "mean", "std")}

    @classmethod
    def from_json(cls, d: dict) -> "SeqScaler":
        s = cls()
        for k in ("median", "mean", "std"):
            setattr(s, k, pd.Series(d[k])[SEQ_COLS])
        return s


def sequences(gated: pd.DataFrame, scaler: SeqScaler, event_ids) -> list[np.ndarray]:
    groups = dict(tuple(gated.groupby("event_id", sort=False)))
    return [scaler.transform(groups[e]) for e in event_ids]
