"""Load Kelvins CDMs, group them into events, define targets, apply the information gate, split by event.

Conventions (from the dataset documentation):
  * `risk` is log10 of the collision probability; -30 is the dataset's floor value. Never used as a raw probability.
  * `time_to_tca` is positive before TCA, in days. A CDM is available at forecast horizon H iff time_to_tca >= H.
  * The final reported risk (risk of the CDM with the smallest time_to_tca) is the supervised target and the
    retrospective reference. It is NEVER an inference input.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from intelligence import config as C


def load_raw(path=C.RAW_CSV) -> pd.DataFrame:
    df = pd.read_csv(path)
    # chronological order within an event = decreasing time_to_tca (stable, keeps file order for ties)
    return df.sort_values(["event_id", "time_to_tca"], ascending=[True, False], kind="stable").reset_index(drop=True)


def event_table(df: pd.DataFrame) -> pd.DataFrame:
    """One row per event: final risk target, labels, and reliability flag."""
    last = df.groupby("event_id", sort=True).tail(1).set_index("event_id")
    ev = pd.DataFrame({
        "final_risk": last["risk"],
        "final_ttca": last["time_to_tca"],
        "n_cdm": df.groupby("event_id").size(),
        "c_object_type": last["c_object_type"],
        "mission_id": last["mission_id"],
    })
    ev["high_risk"] = (ev["final_risk"] >= C.HIGH_RISK_LOG10).astype(int)
    ev["target_reliable"] = ev["final_ttca"] < C.TARGET_MAX_FINAL_TTCA
    ev["y_reg"] = ev["final_risk"].clip(lower=C.REG_FLOOR)
    return ev


def gate(df: pd.DataFrame, horizon_days: float) -> pd.DataFrame:
    """Information gate: only CDMs available at least `horizon_days` before TCA."""
    return df[df["time_to_tca"] >= horizon_days]


def split_events(ev: pd.DataFrame, dates: pd.DataFrame | None = None, seed: int = C.SEED) -> pd.Series:
    """Event-level train/val/test split.

    With `dates` (recovered TCA dates, intelligence.preprocessing.dating): CHRONOLOGICAL -- the earliest 70 % of
    events train, the next 15 % validate, the latest 15 % test (ties by event_id). Events without a date are left out.
    Without dates (synthetic unit tests only): random, stratified by the dangerous-event label."""
    if dates is not None:
        d = dates["tca_date"].reindex(ev.index).dropna()
        order = pd.DataFrame({"t": d, "id": d.index}).sort_values(["t", "id"]).index.to_numpy()
        n = len(order)
        a, b = int(round(n * C.SPLIT_FRACTIONS[0])), int(round(n * (C.SPLIT_FRACTIONS[0] + C.SPLIT_FRACTIONS[1])))
        return pd.concat([pd.Series("train", index=order[:a]), pd.Series("val", index=order[a:b]),
                          pd.Series("test", index=order[b:])]).sort_index().rename("split")
    rng = np.random.default_rng(seed)
    parts = []
    for _, g in ev.groupby("high_risk"):
        ids = g.index.to_numpy().copy()
        rng.shuffle(ids)
        n = len(ids)
        a, b = int(round(n * C.SPLIT_FRACTIONS[0])), int(round(n * (C.SPLIT_FRACTIONS[0] + C.SPLIT_FRACTIONS[1])))
        parts.append(pd.Series("train", index=ids[:a]))
        parts.append(pd.Series("val", index=ids[a:b]))
        parts.append(pd.Series("test", index=ids[b:]))
    return pd.concat(parts).sort_index().rename("split")
