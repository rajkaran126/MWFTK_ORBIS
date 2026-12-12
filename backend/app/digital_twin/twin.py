"""Physics-based orbital digital twin: evaluate a hypothetical manoeuvre WITHOUT touching the active state.

Procedure per candidate (master prompt 11.4):
    1 preserve the original state (the authoritative objects are only read)   2 clone initial conditions
    3 hypothetical burn time   4 delta-v vector (primary RTN frame at burn)   5 apply it to the cloned state
    6 propagate the revised primary numerically (SciPy DOP853)   7 propagate the secondary consistently
    8 refined closest approach   9 compare with the original   10 constraints   11 validation result
Force model: two-body point-mass gravity — identical to the authoritative propagator, so original and revised
outcomes are directly comparable and an executed manoeuvre reproduces the candidate's prediction.
"""
from __future__ import annotations

import hashlib
import math
import time
import uuid

import numpy as np
from scipy.integrate import solve_ivp

from app.decision_engine.policy import POLICY, MissionPolicy
from app.orbital_physics.collision_probability import collision_probability
from app.orbital_physics.conjunction import find_tca
from app.orbital_physics.numerical import _rhs
from app.orbital_physics.twobody import MU_EARTH, R_EARTH, add, cross, norm, orbital_summary, propagate, scale, unit

TRAJ_SAMPLES = 180


def fingerprint(obj) -> str:
    """Identity of an object's authoritative reference state (changes when a manoeuvre is executed)."""
    raw = f"{obj.object_id}|{obj.ref_time:.6f}|" + ",".join(f"{c:.9f}" for c in (*obj.r_ref, *obj.v_ref))
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def rtn_to_eci(r, v, dv_rtn_km_s):
    R = unit(r)
    N = unit(cross(r, v))
    T = cross(N, R)
    return add(add(scale(R, dv_rtn_km_s[0]), scale(T, dv_rtn_km_s[1])), scale(N, dv_rtn_km_s[2]))


def _perigee_alt(r, v) -> float:
    s = orbital_summary(r, v)
    return s["semi_major_axis_km"] * (1 - s["eccentricity"]) - R_EARTH


def _energy(r, v) -> float:
    return 0.5 * norm(v) ** 2 - MU_EARTH / norm(r)


def _c(name: str, passed: bool, value, limit, detail: str) -> dict:
    return {"constraint": name, "passed": bool(passed), "value": value, "limit": limit, "detail": detail}


def simulate_candidate(primary, secondary, now: float, end: float, burn_time_s: float, dv_rtn_m_s, original: dict,
                       covariance: dict | None, dv_used_m_s: float, revision: int, generation: int,
                       policy: MissionPolicy = POLICY) -> dict:
    cid = f"CAND-{uuid.uuid4().hex[:6].upper()}"
    dv_rtn = tuple(float(c) for c in dv_rtn_m_s)
    dv_mag = math.sqrt(sum(c * c for c in dv_rtn))
    constraints: list[dict] = []
    validation: list[dict] = []

    # (1-2) clone — the authoritative object is only read
    burn_ok = math.isfinite(burn_time_s) and now + policy.min_lead_time_s <= burn_time_s < min(original["tca_s"], end)
    tb = min(max(burn_time_s, now), end)
    rb, vb = primary.at(tb)
    state_ok = all(math.isfinite(c) for c in (*rb, *vb)) and norm(rb) > R_EARTH
    constraints.append(_c("valid_initial_state", burn_ok and state_ok, round(burn_time_s, 3),
                          [round(now + policy.min_lead_time_s, 1), round(original["tca_s"], 1)],
                          "Burn time must be >= now + lead time and before the original TCA; cloned state finite and above the surface."))
    # (3-5) apply the hypothetical delta-v in the primary's RTN frame at burn time
    dv_eci = rtn_to_eci(rb, vb, tuple(c / 1000.0 for c in dv_rtn))
    vb2 = add(vb, dv_eci)
    # (6) numerical propagation of the revised primary
    sol = solve_ivp(_rhs(False), (tb, end), np.array([*rb, *vb2]), method="DOP853", rtol=1e-11, atol=1e-9,
                    dense_output=True)
    integ_ok = bool(sol.success)

    def revised(t: float):
        if t < tb:
            return primary.at(t)
        y = sol.sol(min(t, end))
        return tuple(y[:3]), tuple(y[3:])

    # numerical-stability evidence: integrate the UNBURNED clone and compare with the analytic solution
    ref = solve_ivp(_rhs(False), (tb, end), np.array([*rb, *vb]), method="DOP853", rtol=1e-11, atol=1e-9)
    ra, _ = primary.at(end)
    err_km = float(np.linalg.norm(ref.y[:3, -1] - np.array(ra))) if ref.success else float("inf")
    yf = sol.y[:, -1]
    drift = abs(_energy(tuple(yf[:3]), tuple(yf[3:])) - _energy(rb, vb2)) / abs(_energy(rb, vb2))
    stable = integ_ok and err_km <= policy.stability_tolerance_km and drift < 1e-9
    validation.append({"check": "numerical_stability", "passed": stable,
                       "detail": f"DOP853 {'converged' if integ_ok else 'FAILED'}; analytic agreement {err_km * 1000:.3f} m over "
                                 f"{end - tb:.0f} s (tol {policy.stability_tolerance_km * 1000:.1f} m); relative energy drift {drift:.1e}."})
    constraints.append(_c("numerical_stability", stable, round(err_km * 1000, 4), policy.stability_tolerance_km * 1000,
                          "Integrator converged and reproduces the analytic two-body solution (m)."))

    # (7-8) secondary on the same force model; refined closest approach of the revised pair
    new = find_tca(revised, secondary.at, now, end)
    # (10) constraints
    constraints.append(_c("delta_v_budget", dv_mag <= policy.max_burn_dv_m_s and dv_used_m_s + dv_mag <= policy.total_dv_budget_m_s,
                          round(dv_mag, 4), {"per_burn": policy.max_burn_dv_m_s, "remaining": round(policy.total_dv_budget_m_s - dv_used_m_s, 4)},
                          "Delta-v magnitude within the per-burn limit and the remaining scenario budget (m/s)."))
    constraints.append(_c("geometric_separation", new["miss_km"] >= policy.required_separation_km, round(new["miss_km"], 4),
                          policy.required_separation_km, "Revised closest approach over the scenario window (km)."))
    s_old, s_new = orbital_summary(rb, vb), orbital_summary(rb, vb2)
    hp = _perigee_alt(rb, vb2)
    dsma = s_new["semi_major_axis_km"] - s_old["semi_major_axis_km"]
    constraints.append(_c("perigee_altitude", hp >= policy.min_perigee_alt_km, round(hp, 2), policy.min_perigee_alt_km,
                          "Revised perigee altitude above the equatorial radius (km)."))
    constraints.append(_c("orbit_slot", abs(dsma) <= policy.max_sma_change_km, round(dsma, 3), policy.max_sma_change_km,
                          "Semi-major-axis change (km) — keeps the represented orbital slot."))
    passed = all(c["passed"] for c in constraints)

    pc_new = None if covariance is None else collision_probability(
        new["r_primary_km"], revised(new["tca_s"])[1], new["r_secondary_km"], secondary.at(new["tca_s"])[1],
        covariance["primary_sigma_rtn_km"], covariance["secondary_sigma_rtn_km"], covariance["hard_body_radius_km"])
    period = s_new["period_s"] or 5700.0
    traj = []
    for i in range(TRAJ_SAMPLES + 1):
        t = tb + period * i / TRAJ_SAMPLES
        if t <= end:
            p = revised(t)[0]
        else:  # beyond the scenario window: analytic continuation of the same two-body orbit (display only)
            p = propagate(tuple(yf[:3]), tuple(yf[3:]), t - end)[0]
        traj.append([round(c, 3) for c in p])

    sensitivity = j2_sensitivity(primary, secondary, now, end, tb, dv_eci)
    return {
        "candidate_id": cid, "created_at": time.time(), "generation": generation,
        "force_model_sensitivity": sensitivity,
        "initial_state_ref": {"object_id": primary.object_id, "fingerprint": fingerprint(primary), "revision": revision,
                              "ref_time_s": primary.ref_time},
        "manoeuvre_time_s": burn_time_s, "delta_v_m_s": round(dv_mag, 6), "delta_v_rtn_m_s": list(dv_rtn),
        "delta_v_eci_m_s": [round(c * 1000, 6) for c in dv_eci],
        "reference_frame": "Primary RTN at burn time (R radial, T in-track, N orbit normal); ECI J2000 vector also given",
        "burn_state_eci": {"r_km": list(rb), "v_km_s_after": list(vb2)},
        "original": {"miss_km": original["miss_km"], "tca_s": original["tca_s"],
                     "collision_probability": original.get("collision_probability")},
        "revised": {"miss_km": new["miss_km"], "tca_s": new["tca_s"], "rel_speed_km_s": new["rel_speed_km_s"],
                    "rtn_km": new["rtn_km"], "collision_probability": None if pc_new is None else pc_new["value"],
                    "collision_probability_note": (pc_new or {}).get("note",
                        "Collision probability unavailable — insufficient physical inputs.")},
        "validation": validation, "constraints": constraints,
        "status": "validated" if passed else "rejected_by_validation",
        "validation_scope": "Validated only against the represented simulation checks — not a guarantee of operational safety.",
        "propagation": "Two-body, SciPy DOP853 (rtol 1e-11, atol 1e-9 km); secondary via the same force model (analytic).",
        "trajectory": traj,
    }


def j2_sensitivity(primary, secondary, now: float, end: float, tb: float, dv_eci) -> dict:
    """09D: how much the J2 perturbation changes this candidate's outcome. Both objects are propagated numerically
    from their states at `now` under two-body AND J2 (same force model for both objects in each run); the burn is
    applied at tb in both runs. Informational only: the authoritative state and execution stay two-body."""
    from app.orbital_physics.numerical import integrate
    out = {}
    rp, vp = primary.at(now)
    rs, vs = secondary.at(now)
    for force in ("two_body", "j2"):
        pre = integrate(rp, vp, now, tb, force)
        rb, vb = pre(tb)
        post = integrate(rb, add(vb, dv_eci), tb, end, force)
        sec = integrate(rs, vs, now, end, force)
        prim = lambda t, pre=pre, post=post: pre(t) if t < tb else post(t)
        res = find_tca(prim, sec, now, end)
        out[force] = {"miss_km": res["miss_km"], "tca_s": res["tca_s"]}
    out["delta_miss_km"] = out["j2"]["miss_km"] - out["two_body"]["miss_km"]
    out["delta_tca_s"] = out["j2"]["tca_s"] - out["two_body"]["tca_s"]
    out["note"] = ("Numerical (DOP853) two-body vs J2 for the revised trajectory over the scenario window. "
                   "The authoritative simulation uses two-body; J2 shows the sensitivity of this assessment to oblateness.")
    return out
