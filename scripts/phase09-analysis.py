"""Phase 09 analyses on the SAVED models (no retraining): 09B cost-sensitive policy, 09C multi-horizon reliable-warning
lead time, 09I shadow mode / drift / novelty, 09J ablation. Thresholds and policies are fitted on VALIDATION events
only; every reported number is measured on held-out TEST events.

    python scripts/phase09-analysis.py

Writes intelligence/trained_models/h*/policy.json, decisions.json and drift.joblib, and docs/data/phase09_results.json.
"""
import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from intelligence import config as C  # noqa: E402
from intelligence.analysis.batch import run  # noqa: E402
from intelligence.decision import cost_policy as CP  # noqa: E402
from intelligence.evaluation.metrics import classification, expected_calibration_error, regression  # noqa: E402
from intelligence.feature_engineering.features import FEATURE_NAMES  # noqa: E402
from intelligence.inference import LOW_COMPLETENESS, MIN_CDMS  # noqa: E402
from intelligence.reliability.drift import NoveltyDetector, disagreement, feature_drift  # noqa: E402
from intelligence.uncertainty.quantile import evaluate as interval_eval  # noqa: E402


def suff(d):
    return (d["n_cdm"] >= 3) & (d["completeness"] >= 0.8)


def main():
    t0 = time.time()
    results = {"weights_default": CP.DEFAULT_WEIGHTS, "horizons": {}}
    per_h = {}
    for H in C.HORIZONS_DAYS:
        print(f"H={H:g} d: batch inference")
        b = run(H)
        per_h[H] = b
        sel, va, te = b["selected"], b["val"], b["test"]
        thr = b["thresholds"]
        # ---- 09B
        pol = CP.optimise(va["p"][sel], va["unc"]["hi"], suff(va), va["y"], baseline_thr=thr[sel])
        d_te = CP.decide(te["p"][sel], te["unc"]["hi"], suff(te) if pol.get("use_data_sufficiency", True) else np.ones(len(te["y"]), bool),
                         pol["t_alert"], pol["t_clear"], pol["use_uncertainty"])
        pol["test"] = CP.evaluate(d_te, te["y"])
        pol["baseline_fixed_threshold_test"] = CP.baseline_fixed(te["p"][sel], te["y"], thr[sel])
        pol["model"] = sel
        hd = C.MODELS_DIR / f"h{H:g}"
        (hd / "policy.json").write_text(json.dumps({k: v for k, v in pol.items()}, indent=1, default=float))
        np.savez_compressed(hd / "policy_data.npz", val_p=va["p"][sel], val_hi=va["unc"]["hi"], val_suff=suff(va), val_y=va["y"],
                            test_p=te["p"][sel], test_hi=te["unc"]["hi"], test_suff=suff(te), test_y=te["y"])
        # ---- 09I
        tr = b["train"]
        nd = NoveltyDetector().fit(tr["X"])
        joblib.dump(nd, hd / "drift.joblib")
        _, nov_te = nd.score(te["X"])
        # confidence label of every test decision (same rule and warnings as the API), measured against the true outcome
        pol["interval_test_coverage"] = interval_eval(te["unc"]["lo"], te["unc"]["hi"], te["y_final"])["coverage"]  # anchored range
        low = (te["n_cdm"] < MIN_CDMS) | (te["completeness"] < LOW_COMPLETENESS) | nov_te  # wide interval is not a data warning
        lab_te = CP.confidence(d_te, te["unc"]["lo"], te["unc"]["hi"], low)
        pol["confidence_test"] = CP.confidence_report(lab_te, d_te, te["y"])
        # per-event decisions for the event list (validation + test events only; training events are in-sample)
        d_va = CP.decide(va["p"][sel], va["unc"]["hi"], suff(va) if pol.get("use_data_sufficiency", True) else np.ones(len(va["y"]), bool),
                         pol["t_alert"], pol["t_clear"], pol["use_uncertainty"])
        low_va = (va["n_cdm"] < MIN_CDMS) | (va["completeness"] < LOW_COMPLETENESS) | nd.score(va["X"])[1]
        lab_va = CP.confidence(d_va, va["unc"]["lo"], va["unc"]["hi"], low_va)
        names = ("NO_MANOEUVRE", "MANOEUVRE_ASSESSMENT", "HUMAN_REVIEW")
        (hd / "decisions.json").write_text(json.dumps({str(int(i)): [names[int(dd)], str(lb), round(float(pp), 4)]
                                                       for part, dv, lv in ((va, d_va, lab_va), (te, d_te, lab_te))
                                                       for i, dd, lb, pp in zip(part["ids"], dv, lv, part["p"][sel])}))
        (hd / "policy.json").write_text(json.dumps({k: v for k, v in pol.items()}, indent=1, default=float))
        flags = {m: te["p"][m] >= thr[m] for m in te["p"]}
        drift = feature_drift(tr["X"], te["X"], FEATURE_NAMES)
        shadow = {"disagreement_test": disagreement(flags), "novel_rate_test": float(nov_te.mean()),
                  "novel_dangerous_test": int((nov_te & (te["y"] == 1)).sum()),
                  "psi_top": drift[:8], "features_psi_gt_0_1": int(sum(1 for d in drift if d["psi"] == d["psi"] and d["psi"] > 0.1)),
                  "completeness_mean_test": float(np.nanmean(te["completeness"]))}
        results["horizons"][f"{H:g}"] = {"selected_model": sel, "policy": pol, "shadow": shadow}
        print(f"  09B test cost {pol['test']['cost_per_event']:.4f} vs baseline {pol['baseline_fixed_threshold_test']['cost_per_event']:.4f}; "
              f"reviews {pol['test']['review_rate']:.3f}; 09I novel {shadow['novel_rate_test']:.3f}")

    # ---- 09C multi-horizon reliable warning (test events eligible at every horizon)
    Hs = sorted(C.HORIZONS_DAYS, reverse=True)
    common = set(per_h[Hs[0]]["test"]["ids"])
    for H in Hs[1:]:
        common &= set(per_h[H]["test"]["ids"])
    common = np.array(sorted(common))
    y = per_h[Hs[-1]]["test"]["y"][np.searchsorted(per_h[Hs[-1]]["test"]["ids"], common)]
    models = sorted(set.intersection(*[set(per_h[H]["test"]["p"]) for H in Hs]))
    warn = {}
    for m in models + ["UQ_upper"]:
        mat = []
        for H in Hs:
            t = per_h[H]["test"]
            idx = np.searchsorted(t["ids"], common)
            mat.append(t["unc"]["hi"][idx] >= -6.0 if m == "UQ_upper" else t["p"][m][idx] >= per_h[H]["thresholds"][m])
        warn[m] = np.vstack(mat)  # rows: horizons (6 -> 2 d)
    lead = {}
    for m, W in warn.items():
        reliable = np.zeros(W.shape[1])
        for k, H in enumerate(Hs):
            ok = W[k:].all(axis=0)  # warning at H persists at every later horizon
            reliable = np.where((reliable == 0) & ok, H, reliable)
        pos, neg = y == 1, y == 0
        lead[m] = {"dangerous_with_reliable_warning": float((reliable[pos] > 0).mean()) if pos.any() else None,
                   "mean_lead_days_dangerous": float(reliable[pos].mean()) if pos.any() else None,
                   "warned_by_horizon_dangerous": {f"{H:g}": float(W[k][pos].mean()) for k, H in enumerate(Hs)},
                   "false_reliable_warning_rate_safe": float((reliable[neg] > 0).mean()),
                   "warning_flip_rate": float((np.diff(W.astype(int), axis=0) != 0).any(axis=0).mean())}
    results["multi_horizon"] = {"population": int(len(common)), "dangerous": int(y.sum()), "horizons_days": Hs,
                                "criterion": "reliable warning at H = model warns at H AND at every later horizon (thresholds from validation)",
                                "models": lead}

    # ---- 09J ablation at 48 h (test)
    b = per_h[C.MANDATORY_HORIZON]
    te, thr, sel = b["test"], b["thresholds"], b["selected"]
    dl = max(("B2", "B3"), key=lambda m: json.loads((C.MODELS_DIR / "h2" / "model_card.json").read_text())["results"].get(m, {}).get("val", {}).get("classification", {}).get("pr_auc", -1))
    pol = json.loads((C.MODELS_DIR / "h2" / "policy.json").read_text())
    unc = te["unc"]
    abl = {}

    def row(name, m, decisions=None):
        y = te["y"]
        c = classification(y, te["score"][m], te["p"][m], thr[m])
        r = regression(te["y_reg"], te["reg"][m], y == 1) if m in te["reg"] else None
        d = decisions if decisions is not None else np.where(te["p"][m] >= thr[m], CP.ALERT, CP.NO)
        ev = CP.evaluate(d, y)
        abl[name] = {"model": m, "recall": ev["recall_alert_only"], "recall_alert_or_review": ev["recall_alert_or_review"],
                     "f2": ev["f2_alert"], "pr_auc": c["pr_auc"], "fpr": ev["fpr_alert"], "mae": None if r is None else r["mae"],
                     "rmse": None if r is None else r["rmse"], "ece": expected_calibration_error(y, te["p"][m]),
                     "review_rate": ev["review_rate"], "weighted_cost": ev["cost_per_event"],
                     "reliable_warning_lead_days": lead.get(m, {}).get("mean_lead_days_dangerous")}
    row("A latest eligible CDM", "B0")
    row("B standalone ML (XGBoost)", "B1")
    row(f"C standalone DL ({'GRU' if dl == 'B2' else 'LSTM'})", dl)
    row("D hybrid GRU+XGBoost", "H")
    spans = (unc["lo"] < -6.0) & (unc["hi"] >= -6.0)
    d_e = np.where(te["p"][sel] >= thr[sel], CP.ALERT, np.where(spans, CP.REVIEW, CP.NO))
    row(f"E uncertainty-aware ({sel} + review when the 90% interval spans -6)", sel, d_e)
    abl["E uncertainty-aware (" + sel + " + review when the 90% interval spans -6)"]["interval_coverage"] = interval_eval(unc["lo"], unc["hi"], te["y_final"])["coverage"]
    d_f = CP.decide(te["p"][sel], unc["hi"], suff(te) if pol.get("use_data_sufficiency", True) else np.ones(len(te["y"]), bool),
                    pol["t_alert"], pol["t_clear"], pol["use_uncertainty"])
    row(f"F cost-sensitive uncertainty-aware ({sel}, validation-optimised)", sel, d_f)
    results["ablation_48h"] = abl
    results["seconds"] = time.time() - t0
    out = ROOT / "docs" / "data"
    out.mkdir(parents=True, exist_ok=True)
    (out / "phase09_results.json").write_text(json.dumps(results, indent=1, default=float))
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
