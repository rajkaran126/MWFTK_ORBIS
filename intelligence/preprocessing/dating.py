"""Approximate absolute dates for Kelvins events, recovered from the space-weather values each CDM carries.

The dataset gives only `time_to_tca` (days before closest approach), but every CDM also records that day's solar and
geomagnetic indices (F10, SSN, AP integers and F3M). Matching them against the public daily record (CelesTrak
SW-All.csv) dates the event: for every candidate TCA day D, each CDM is compared with the record of its creation day
D - floor(time_to_tca); the event takes the best-scoring D.

Calibrated on this data (see docs/DATING.md): F10 = floor(observed F10.7), SSN = ISN, AP = daily Ap, and
F3M = floor(trailing 90-day mean of observed F10.7, one day earlier). F3M is matched with a tolerance because it is
exact only ~81 % of the time. Dates are an ESTIMATE: during the 2018-2019 solar minimum many days look identical, so
each event also gets a plausible range (all days scoring within TOL of the best) and a margin over the next distinct date.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from intelligence import config as C

SW_URL = "https://celestrak.org/SpaceData/SW-All.csv"
TOL = 0.02  # score tolerance defining the plausible date range
CANDIDATES = ("2015-01-01", "2020-01-10")  # dataset: CDMs received by ESA 2015-2019


def load_space_weather(path: Path = C.SPACE_WEATHER_CSV) -> pd.DataFrame:
    if not Path(path).exists():
        raise FileNotFoundError(f"{path} missing: run `python scripts/fetch-space-weather.py` (public CelesTrak data)")
    sw = pd.read_csv(path, parse_dates=["DATE"])
    sw = sw[(sw["DATE"] >= "2014-06-01") & (sw["DATE"] <= "2020-01-31")].reset_index(drop=True)
    f = sw["F10.7_OBS"]
    return pd.DataFrame({"DATE": sw["DATE"], "F10": np.floor(f), "SSN": sw["ISN"], "AP": sw["AP_AVG"],
                         "F3M": np.floor(f.rolling(90, min_periods=90).mean().shift(1))})


def recover_dates(df: pd.DataFrame, sw: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per event: tca_date (best), tca_earliest / tca_latest (plausible range), margin, n_cdm_used."""
    sw = load_space_weather() if sw is None else sw
    ref = {c: sw[c].to_numpy() for c in ("F10", "SSN", "AP", "F3M")}
    R = np.arange((sw["DATE"] >= CANDIDATES[0]).idxmax(), (sw["DATE"] >= CANDIDATES[1]).idxmax())
    rows = {}
    x = df[["event_id", "time_to_tca", "F10", "SSN", "AP", "F3M"]].dropna()
    for ev, g in x.groupby("event_id", sort=False):
        c = R[:, None] - np.floor(g["time_to_tca"].to_numpy())[None, :].astype(int)  # creation day per CDM, per candidate
        exact = sum((ref[k][c] == g[k].to_numpy()) for k in ("F10", "SSN", "AP")).mean(1) / 3
        sc = exact - 0.1 * np.nan_to_num(np.abs(ref["F3M"][c] - g["F3M"].to_numpy()), nan=50.0).mean(1)
        b = int(np.argmax(sc))
        near = R[sc >= sc[b] - TOL]
        far = sc[np.abs(R - R[b]) > 3]
        rows[ev] = (sw["DATE"][R[b]], sw["DATE"][near.min()], sw["DATE"][near.max()],
                    float(sc[b] - far.max()) if len(far) else 1.0, len(g))
    return pd.DataFrame.from_dict(rows, orient="index", columns=["tca_date", "tca_earliest", "tca_latest", "margin", "n_cdm_used"]).rename_axis("event_id")


def event_dates(df: pd.DataFrame, cache: Path = C.PROCESSED / "event_dates.csv") -> pd.DataFrame:
    if cache.exists():
        return pd.read_csv(cache, index_col="event_id", parse_dates=["tca_date", "tca_earliest", "tca_latest"])
    d = recover_dates(df)
    cache.parent.mkdir(parents=True, exist_ok=True)
    d.to_csv(cache)
    return d
