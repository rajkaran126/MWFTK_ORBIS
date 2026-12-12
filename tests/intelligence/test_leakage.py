"""Information-leakage and preprocessing tests on synthetic CDM tables (no dataset required)."""
import numpy as np
import pandas as pd

from intelligence import config as C
from intelligence.feature_engineering.features import SEQ_COLS, SeqScaler, add_derived, build_features, event_features, sequences
from intelligence.preprocessing.cdm import event_table, gate, split_events


def synth(n_events=60, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for e in range(n_events):
        times = np.sort(rng.uniform(0.0, 7.0, rng.integers(4, 12)))[::-1]
        for k, t in enumerate(times):
            row = {"event_id": e, "time_to_tca": t, "risk": float(rng.uniform(-30, -3)), "mission_id": 1,
                   "c_object_type": "DEBRIS", "miss_distance": rng.uniform(100, 5e4), "relative_speed": rng.uniform(100, 15000),
                   "relative_position_r": 1.0, "relative_position_t": 2.0, "relative_position_n": 3.0,
                   "max_risk_estimate": -5.0, "max_risk_scaling": 10.0, "mahalanobis_distance": 50.0,
                   "c_rcs_estimate": np.nan, "F10": 70.0, "AP": 5.0}
            for o in "tc":
                for a in "rtn":
                    row[f"{o}_sigma_{a}"] = rng.uniform(1, 1e3)
            rows.append(row)
    df = pd.DataFrame(rows).sort_values(["event_id", "time_to_tca"], ascending=[True, False], kind="stable")
    return add_derived(df.reset_index(drop=True))


def test_gate_keeps_only_cdms_available_at_horizon():
    df = synth()
    g = gate(df, 2.0)
    assert (g["time_to_tca"] >= 2.0).all()
    assert len(g) == int((df["time_to_tca"] >= 2.0).sum())


def test_future_cdms_cannot_change_features():
    df = synth()
    base = build_features(gate(df, 2.0))
    tampered = df.copy()
    future = tampered["time_to_tca"] < 2.0
    tampered.loc[future, ["risk", "miss_distance", "relative_speed"]] = [-1.0, 1.0, 1.0]  # extreme future values
    tampered = add_derived(tampered.drop(columns=[c for c in tampered.columns if c.startswith("log_") or c == "gap_days"]))
    after = build_features(gate(tampered, 2.0))
    pd.testing.assert_frame_equal(base, after)


def test_final_risk_target_is_not_an_input():
    df = synth()
    ev = event_table(df)
    feats = build_features(gate(df, 2.0))
    # the final CDM is always after the 2-day gate in these events -> its risk must not appear as latest_risk
    for eid in feats.index:
        g = df[df["event_id"] == eid]
        if g["time_to_tca"].iloc[-1] < 2.0:
            assert feats.loc[eid, "latest_risk"] == g[g["time_to_tca"] >= 2.0]["risk"].iloc[-1]
            assert ev.loc[eid, "final_risk"] == g["risk"].iloc[-1]


def test_event_level_split_is_disjoint_and_stratified():
    ev = event_table(synth(400))
    s = split_events(ev, seed=3)
    parts = {k: set(s[s == k].index) for k in ("train", "val", "test")}
    assert not (parts["train"] & parts["val"]) and not (parts["train"] & parts["test"]) and not (parts["val"] & parts["test"])
    assert sum(len(p) for p in parts.values()) == len(ev)
    assert abs(len(parts["train"]) / len(ev) - 0.70) < 0.03


def test_scaler_fitted_on_training_rows_only():
    df = synth()
    ev = event_table(df)
    s = split_events(ev)
    g = gate(df, 2.0)
    train_rows = g[g["event_id"].isin(s[s == "train"].index)]
    sc = SeqScaler().fit(train_rows)
    expected = train_rows[SEQ_COLS].astype(float).fillna(train_rows[SEQ_COLS].astype(float).median()).mean()
    pd.testing.assert_series_equal(sc.mean, expected, check_names=False)
    seqs = sequences(g, sc, [int(g["event_id"].iloc[0])])
    assert seqs[0].dtype == np.float32 and not np.isnan(seqs[0]).any()


def test_risk_transform_and_labels():
    df = synth()
    ev = event_table(df)
    assert (ev["y_reg"] >= C.REG_FLOOR).all()
    assert ((ev["final_risk"] >= -6.0) == (ev["high_risk"] == 1)).all()
    low = ev[ev["final_risk"] < C.REG_FLOOR]
    assert (low["y_reg"] == C.REG_FLOOR).all()
