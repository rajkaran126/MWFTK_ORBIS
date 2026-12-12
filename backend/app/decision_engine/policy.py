"""Intelligent Decision Center policy: MANOEUVRE ASSESSMENT / NO MANOEUVRE / HUMAN REVIEW.

A decision is a RECOMMENDATION. It never authorises execution: only an operator approval of a validated
digital-twin candidate can schedule a (simulated) manoeuvre.

Evidence considered:
    physical  — refined TCA / miss distance of the active synthetic scenario and, only when covariance and
                object sizes exist, the 2-D collision probability (Pc);
    model     — optionally, a genuine prediction on a HISTORICAL CDM event linked by the operator. Synthetic
                scenarios have no CDM history, so this pairing is ILLUSTRATIVE and labelled as such.
Insufficient data, unmet confidence requirements or disagreement between evidence escalate to HUMAN REVIEW.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass

OUTCOMES = ("MANOEUVRE_ASSESSMENT", "NO_MANOEUVRE", "HUMAN_REVIEW")


@dataclass(frozen=True)
class MissionPolicy:
    """Mission-specific decision and simulation constraints (configurable; values are demonstration defaults)."""
    risk_threshold_log10: float = -6.0          # dangerous if predicted final reported risk >= 1e-6
    pc_manoeuvre_threshold: float = 1e-4        # physical Pc at/above which a manoeuvre is assessed
    pc_no_action_threshold: float = 1e-7        # physical Pc at/below which no manoeuvre is needed
    min_eligible_cdms: int = 3                  # data-quality requirement for a linked model prediction
    min_model_test_pr_auc: float = 0.20         # confidence requirement for the model to influence the outcome
    require_model: bool = False                 # if True, no linked prediction => HUMAN REVIEW
    max_burn_dv_m_s: float = 1.0                # per-candidate delta-v limit
    total_dv_budget_m_s: float = 2.0            # scenario delta-v budget
    required_separation_km: float = 2.0         # revised miss distance requirement
    min_perigee_alt_km: float = 300.0           # represented orbital constraint
    max_sma_change_km: float = 10.0             # orbit-slot keeping (represented constraint)
    min_lead_time_s: float = 60.0               # burn must be at least this far in the future (sim time)
    stability_tolerance_km: float = 1e-3        # numerical vs analytic agreement for the twin's integrator

    def to_dict(self) -> dict:
        return asdict(self)


POLICY = MissionPolicy()


def _r(check: str, status: str, detail: str) -> dict:
    return {"check": check, "status": status, "detail": detail}  # status: pass | fail | info | escalate


def decide(conjunction: dict | None, prediction: dict | None, models_ready: bool, policy: MissionPolicy = POLICY,
           sim_time: float = 0.0, generation: int = 0, scenario_id: str | None = None) -> dict:
    reasons: list[dict] = []
    physical = None
    pc = None
    if conjunction is None:
        reasons.append(_r("conjunction", "escalate", "No assessed conjunction in the active scenario."))
    else:
        reasons.append(_r("conjunction", "info", f"Refined miss {conjunction['miss_km']:.3f} km at T+{conjunction['tca_s']:.1f} s, "
                                                 f"relative speed {conjunction['rel_speed_km_s']:.2f} km/s (synthetic scenario)."))
        pc = conjunction.get("collision_probability")
        if pc is None:
            reasons.append(_r("data_quality", "escalate", conjunction.get("collision_probability_note")
                              or "Collision probability unavailable — insufficient physical inputs."))
        elif pc >= policy.pc_manoeuvre_threshold:
            physical = "manoeuvre"
            reasons.append(_r("collision_probability", "fail", f"Pc {pc:.2e} >= manoeuvre threshold {policy.pc_manoeuvre_threshold:.0e}."))
        elif pc <= policy.pc_no_action_threshold:
            physical = "no_action"
            reasons.append(_r("collision_probability", "pass", f"Pc {pc:.2e} <= no-action threshold {policy.pc_no_action_threshold:.0e}."))
        else:
            reasons.append(_r("collision_probability", "escalate", f"Pc {pc:.2e} lies between the no-action and manoeuvre thresholds."))

    model = None
    if not models_ready:
        reasons.append(_r("model_availability", "escalate" if policy.require_model else "info", "Trained models are not loaded."))
    elif prediction is None:
        reasons.append(_r("model_availability", "escalate" if policy.require_model else "info",
                          "No model prediction linked; decision uses the physical screening only."))
    else:
        model = {k: prediction.get(k) for k in ("prediction_id", "event_id", "horizon_days", "model_version", "selected_model",
                                               "predicted_final_log10_risk", "danger_probability_calibrated", "flag_dangerous",
                                               "selected_test_pr_auc", "n_eligible_cdms", "in_sample", "uncertainty_lower_log10",
                                               "uncertainty_upper_log10", "data_completeness", "low_confidence")}
        model["pairing"] = "illustrative — historical CDM event linked to a synthetic scenario"
        reasons.append(_r("model_pairing", "info", f"Linked prediction on historical CDM event {prediction['event_id']} is ILLUSTRATIVE: "
                                                   "the synthetic scenario has no CDM history."))
        good_data = prediction["n_eligible_cdms"] >= policy.min_eligible_cdms
        reasons.append(_r("model_data_quality", "pass" if good_data else "escalate",
                          f"{prediction['n_eligible_cdms']} eligible CDMs (requirement >= {policy.min_eligible_cdms})."))
        auc = prediction.get("selected_test_pr_auc")
        confident = auc is not None and auc >= policy.min_model_test_pr_auc
        reasons.append(_r("model_confidence", "pass" if confident else "info",
                          f"Selected model test PR-AUC {auc if auc is None else round(auc, 3)} (requirement >= {policy.min_model_test_pr_auc}); "
                          + ("model may influence the outcome." if confident else "model is advisory only.")))
        risky = prediction["predicted_final_log10_risk"] >= policy.risk_threshold_log10
        flag = bool(prediction["flag_dangerous"])
        reasons.append(_r("predicted_risk", "fail" if risky else "pass",
                          f"Predicted final log10 risk {prediction['predicted_final_log10_risk']:.2f} vs threshold {policy.risk_threshold_log10}; "
                          f"calibrated P(dangerous) {prediction['danger_probability_calibrated']:.2f} ({'flagged' if flag else 'not flagged'})."))
        lo, hi = prediction.get("uncertainty_lower_log10"), prediction.get("uncertainty_upper_log10")
        if lo is not None and hi is not None:
            spans = lo < policy.risk_threshold_log10 <= hi
            reasons.append(_r("prediction_uncertainty", "escalate" if (spans and confident) else "info",
                              f"90 % interval [{lo:.2f}, {hi:.2f}] log10 "
                              + ("spans the danger threshold — the point forecast alone cannot settle the outcome."
                                 if spans else "lies on one side of the danger threshold.")))
        if prediction.get("low_confidence"):
            reasons.append(_r("prediction_data_sufficiency", "escalate" if confident else "info",
                              f"low-confidence input (completeness {prediction.get('data_completeness')})."))
        if good_data and confident:
            model_says = "manoeuvre" if (risky or flag) else "no_action"
            if risky != flag:
                reasons.append(_r("model_consistency", "escalate", "Regression risk and calibrated classifier disagree."))
            elif physical is not None and model_says != physical:
                reasons.append(_r("evidence_agreement", "escalate", "Model evidence and physical assessment disagree."))

    escalate = any(r["status"] == "escalate" for r in reasons)
    if escalate or physical is None:
        outcome = "HUMAN_REVIEW"
    else:
        outcome = "MANOEUVRE_ASSESSMENT" if physical == "manoeuvre" else "NO_MANOEUVRE"
    return {
        "decision_id": f"D-{uuid.uuid4().hex[:8]}", "created_at": time.time(), "sim_time": sim_time,
        "generation": generation, "scenario_id": scenario_id, "outcome": outcome, "reasons": reasons,
        "evidence": {"physical": None if conjunction is None else {
            "conjunction_id": conjunction["conjunction_id"], "miss_km": conjunction["miss_km"], "tca_s": conjunction["tca_s"],
            "collision_probability": pc, "collision_probability_note": conjunction.get("collision_probability_note")},
            "model": model},
        "policy": policy.to_dict(),
        "authorisation": "Recommendation only — not an execution authorisation. Operator approval of a validated candidate is required.",
    }
