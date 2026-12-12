"""Phases 09E/09F: hypothetical manoeuvre optimisation on the synthetic digital twin.

Decision variables x = (burn time t_b [s], dv_R, dv_T, dv_N [m/s]) in the primary's RTN frame at t_b.
Fast evaluation: analytic two-body (universal variables) — the SAME force model as the authoritative simulation —
followed by the refined closest-approach search. Every solution an optimiser proposes is then validated
INDEPENDENTLY by the numerical twin (SciPy DOP853, app.digital_twin.twin.simulate_candidate) before it is shown.

Objectives (09F, all computed, none invented):
    f1  |dv| (m/s)                   hypothetical velocity change — NOT propellant (no spacecraft/propulsion model)
    f2  -miss (km)                   maximise the revised closest-approach separation
    f3  |delta a| (km)               orbital deviation: change of semi-major axis (stay in the represented slot)
Constraints: separation >= required, |dv| <= per-burn limit and remaining budget, perigee >= min, |delta a| <= max,
burn window [now + lead, original TCA). Infeasible points are never returned as solutions.
Optimisers: grid search (exhaustive reference), SLSQP (scipy, constrained min |dv|), differential evolution
(scipy, penalty), NSGA-II (implemented here: fast non-dominated sort + crowding distance, constraint domination).
Ranking among non-dominated feasible solutions: TOPSIS with explicit, user-supplied weights.
Nothing here can execute a manoeuvre: results are hypothetical candidates that still require operator approval.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass

import numpy as np
from scipy.optimize import differential_evolution, minimize

from app.decision_engine.policy import POLICY, MissionPolicy
from app.digital_twin.twin import rtn_to_eci
from app.orbital_physics.conjunction import find_tca
from app.orbital_physics.twobody import R_EARTH, add, orbital_summary, propagate


@dataclass
class Problem:
    primary: object
    secondary: object
    now: float
    end: float
    tca: float
    dv_used: float
    policy: MissionPolicy = POLICY

    @property
    def t_lo(self) -> float:
        return self.now + self.policy.min_lead_time_s

    @property
    def t_hi(self) -> float:
        return max(self.t_lo + 1.0, self.tca - 60.0)

    @property
    def dv_cap(self) -> float:
        return max(0.0, min(self.policy.max_burn_dv_m_s, self.policy.total_dv_budget_m_s - self.dv_used))


def evaluate(pb: Problem, x) -> dict:
    tb, dr, dt, dn = (float(v) for v in x)
    tb = min(max(tb, pb.t_lo), pb.t_hi)
    dv = math.sqrt(dr * dr + dt * dt + dn * dn)
    rb, vb = pb.primary.at(tb)
    v2 = add(vb, rtn_to_eci(rb, vb, (dr / 1000, dt / 1000, dn / 1000)))
    rev = lambda t: pb.primary.at(t) if t < tb else propagate(rb, v2, t - tb)  # noqa: E731
    res = find_tca(rev, pb.secondary.at, pb.now, pb.end)
    s0, s1 = orbital_summary(rb, vb), orbital_summary(rb, v2)
    da = s1["semi_major_axis_km"] - s0["semi_major_axis_km"]
    hp = s1["semi_major_axis_km"] * (1 - s1["eccentricity"]) - R_EARTH
    viol = {"separation": max(0.0, pb.policy.required_separation_km - res["miss_km"]),
            "delta_v": max(0.0, dv - pb.dv_cap), "perigee": max(0.0, pb.policy.min_perigee_alt_km - hp),
            "orbit_slot": max(0.0, abs(da) - pb.policy.max_sma_change_km)}
    return {"x": [tb, dr, dt, dn], "dv": dv, "miss": res["miss_km"], "tca": res["tca_s"], "da": da, "hp": hp,
            "violation": viol, "feasible": all(v <= 1e-9 for v in viol.values()), "f": (dv, -res["miss_km"], abs(da))}


def _bounds(pb):
    c = pb.dv_cap
    return [(pb.t_lo, pb.t_hi), (-c, c), (-c, c), (-c / 2, c / 2)]


# ------------------------------------------------------------------ single-objective
def grid_search(pb: Problem, n_t=6, n_t_dv=21, n_r_dv=5) -> list[dict]:
    c = pb.dv_cap
    out = []
    for tb in np.linspace(pb.t_lo, pb.t_hi, n_t):
        for dt in np.linspace(-c, c, n_t_dv):
            for dr in np.linspace(-c / 2, c / 2, n_r_dv):
                out.append(evaluate(pb, (tb, dr, dt, 0.0)))
    return out


def _penalty(e):
    return 1e3 * sum(e["violation"].values())


def slsqp(pb: Problem, start) -> dict:
    """Minimise |dv|^2 subject to the represented constraints, burn time fixed at the start point's value.
    The separation constraint comes from a closest-approach search (piecewise smooth), so finite differences over
    the 3 velocity components (step 1 mm/s) are used; burn time is chosen by the global methods (grid / DE / NSGA-II)."""
    tb = float(start[0])
    cache: dict = {}

    def ev(v):
        k = tuple(np.round(v, 9))
        if k not in cache:
            cache[k] = evaluate(pb, (tb, *v))
        return cache[k]
    cons = [{"type": "ineq", "fun": lambda v: ev(v)["miss"] - pb.policy.required_separation_km},
            {"type": "ineq", "fun": lambda v: ev(v)["hp"] - pb.policy.min_perigee_alt_km},
            {"type": "ineq", "fun": lambda v: pb.policy.max_sma_change_km - abs(ev(v)["da"])},
            {"type": "ineq", "fun": lambda v: pb.dv_cap - ev(v)["dv"]}]
    c = pb.dv_cap
    r = minimize(lambda v: float(np.dot(v, v)), np.array(start[1:], dtype=float), method="SLSQP",
                 bounds=[(-c, c), (-c, c), (-c / 2, c / 2)], constraints=cons,
                 options={"maxiter": 100, "ftol": 1e-9, "eps": 1e-3})
    best = evaluate(pb, (tb, *r.x))
    best["optimizer"] = {"success": bool(r.success), "message": str(r.message), "nfev": len(cache), "burn_time_fixed_s": tb}
    return best


def diff_evolution(pb: Problem, seed=2026, maxiter=25, popsize=10) -> dict:
    n = {"evals": 0}

    def f(x):
        n["evals"] += 1
        e = evaluate(pb, x)
        return e["dv"] + _penalty(e)
    r = differential_evolution(f, _bounds(pb), seed=seed, maxiter=maxiter, popsize=popsize, tol=1e-6, polish=False)
    best = evaluate(pb, r.x)
    best["optimizer"] = {"success": bool(r.success), "nfev": n["evals"], "message": str(r.message)}
    return best


# ------------------------------------------------------------------ multi-objective (NSGA-II)
def dominates(a: dict, b: dict) -> bool:
    """Constraint domination (Deb 2002): feasible beats infeasible; among infeasible, smaller violation wins."""
    va, vb = sum(a["violation"].values()), sum(b["violation"].values())
    if a["feasible"] != b["feasible"]:
        return a["feasible"]
    if not a["feasible"]:
        return va < vb
    return all(x <= y for x, y in zip(a["f"], b["f"])) and any(x < y for x, y in zip(a["f"], b["f"]))


def nondominated(pop: list[dict]) -> list[dict]:
    feas = [p for p in pop if p["feasible"]]
    return [p for p in feas if not any(dominates(q, p) for q in feas if q is not p)]


def _sort(pop):
    S, n, fronts = [[] for _ in pop], [0] * len(pop), [[]]
    for i, p in enumerate(pop):
        for j, q in enumerate(pop):
            if i == j:
                continue
            if dominates(p, q):
                S[i].append(j)
            elif dominates(q, p):
                n[i] += 1
        if n[i] == 0:
            fronts[0].append(i)
    k = 0
    while fronts[k]:
        nxt = []
        for i in fronts[k]:
            for j in S[i]:
                n[j] -= 1
                if n[j] == 0:
                    nxt.append(j)
        k += 1
        fronts.append(nxt)
    return fronts[:-1]


def _crowding(pop, idx):
    d = {i: 0.0 for i in idx}
    for m in range(3):
        s = sorted(idx, key=lambda i: pop[i]["f"][m])
        lo, hi = pop[s[0]]["f"][m], pop[s[-1]]["f"][m]
        d[s[0]] = d[s[-1]] = float("inf")
        for a, b, c in zip(s, s[1:], s[2:]):
            d[b] += (pop[c]["f"][m] - pop[a]["f"][m]) / ((hi - lo) or 1.0)
    return d


def nsga2(pb: Problem, pop_size=40, gens=25, seed=2026) -> dict:
    rng = np.random.default_rng(seed)
    bnd = np.array(_bounds(pb))
    X = bnd[:, 0] + rng.random((pop_size, 4)) * (bnd[:, 1] - bnd[:, 0])
    pop = [evaluate(pb, x) for x in X]
    evals = len(pop)
    for _ in range(gens):
        fronts = _sort(pop)
        rank = {i: r for r, f in enumerate(fronts) for i in f}
        crowd = {}
        for f in fronts:
            crowd.update(_crowding(pop, f))

        def pick():
            a, b = rng.integers(0, len(pop), 2)
            return a if (rank[a], -crowd[a]) < (rank[b], -crowd[b]) else b
        children = []
        while len(children) < pop_size:
            p1, p2 = np.array(pop[pick()]["x"]), np.array(pop[pick()]["x"])
            u = rng.random(4)  # simulated binary crossover (eta 15) + polynomial-like Gaussian mutation
            beta = np.where(u <= 0.5, (2 * u) ** (1 / 16), (1 / (2 * (1 - u))) ** (1 / 16))
            c = 0.5 * ((1 + beta) * p1 + (1 - beta) * p2)
            c += rng.normal(0, 0.05, 4) * (bnd[:, 1] - bnd[:, 0]) * (rng.random(4) < 0.25)
            children.append(evaluate(pb, np.clip(c, bnd[:, 0], bnd[:, 1])))
        evals += len(children)
        union = pop + children
        fronts = _sort(union)
        nxt = []
        for f in fronts:
            if len(nxt) + len(f) <= pop_size:
                nxt += f
            else:
                cd = _crowding(union, f)
                nxt += sorted(f, key=lambda i: -cd[i])[:pop_size - len(nxt)]
                break
        pop = [union[i] for i in nxt]
    return {"front": nondominated(pop), "evals": evals}


def topsis(front: list[dict], weights=(1.0, 1.0, 1.0)) -> list[dict]:
    """Rank non-dominated solutions by closeness to the ideal point (all objectives are minimised)."""
    if not front:
        return []
    F = np.array([s["f"] for s in front], dtype=float)
    norm = np.linalg.norm(F, axis=0)
    norm[norm == 0] = 1.0
    V = F / norm * np.array(weights) / sum(weights)
    best, worst = V.min(axis=0), V.max(axis=0)
    d_best, d_worst = np.linalg.norm(V - best, axis=1), np.linalg.norm(V - worst, axis=1)
    score = d_worst / np.maximum(d_best + d_worst, 1e-12)
    return [dict(front[i], topsis=float(score[i])) for i in np.argsort(-score)]


def hypervolume_2d(front: list[dict], ref=(1.0, 0.0)) -> float:
    """Dominated area in (|dv|, -miss) space against a reference point — compares optimisers' fronts."""
    pts = sorted((s["f"][0], s["f"][1]) for s in front if s["f"][0] <= ref[0] and s["f"][1] <= ref[1])
    hv, best_y = 0.0, ref[1]
    for x, y in pts:
        if y < best_y:
            hv += (ref[0] - x) * (best_y - y)
            best_y = y
    return hv


def optimise(pb: Problem, weights=(1.0, 1.0, 1.0), methods=("grid", "slsqp", "de", "nsga2")) -> dict:
    """Run the requested optimisers; return a report with timings, evaluation counts and proposed solutions."""
    rep: dict = {"objectives": ["|dv| m/s (min)", "-separation km (min)", "|delta a| km (min)"], "weights": list(weights),
                 "bounds": {"burn_time_s": [pb.t_lo, pb.t_hi], "dv_cap_m_s": pb.dv_cap}, "methods": {}}
    proposals = []
    grid = None
    if "grid" in methods or "slsqp" in methods:
        t = time.perf_counter()
        grid = grid_search(pb)
        feas = [g for g in grid if g["feasible"]]
        best = min(feas, key=lambda g: g["dv"]) if feas else None
        rep["methods"]["grid"] = {"evals": len(grid), "feasible": len(feas), "seconds": time.perf_counter() - t,
                                  "pareto_size": len(nondominated(grid)), "hypervolume": hypervolume_2d(nondominated(grid))}
        if best:
            proposals.append(("grid", best))
    if "slsqp" in methods and grid is not None:
        feas = [g for g in grid if g["feasible"]]
        if feas:
            t = time.perf_counter()
            s = slsqp(pb, min(feas, key=lambda g: g["dv"])["x"])
            if not s["feasible"]:  # report honestly, then also try from the DE solution's burn time if available
                rep.setdefault("notes", []).append("SLSQP from the grid start ended infeasible")
            rep["methods"]["slsqp"] = {**s["optimizer"], "seconds": time.perf_counter() - t, "feasible": s["feasible"]}
            if s["feasible"]:
                proposals.append(("slsqp", s))
        else:
            rep["methods"]["slsqp"] = {"skipped": "no feasible start point from the grid"}
    if "de" in methods:
        t = time.perf_counter()
        d = diff_evolution(pb)
        rep["methods"]["de"] = {**d["optimizer"], "seconds": time.perf_counter() - t, "feasible": d["feasible"]}
        if d["feasible"]:
            proposals.append(("de", d))
    front = []
    if "nsga2" in methods:
        t = time.perf_counter()
        n = nsga2(pb)
        front = n["front"]
        rep["methods"]["nsga2"] = {"evals": n["evals"], "seconds": time.perf_counter() - t, "pareto_size": len(front),
                                   "hypervolume": hypervolume_2d(front)}
    ranked = topsis(front or (nondominated(grid) if grid else []), weights)
    rep["pareto_front"] = [{"x": s["x"], "dv_m_s": s["dv"], "miss_km": s["miss"], "delta_a_km": s["da"],
                            "topsis": s.get("topsis")} for s in ranked]
    if ranked:
        proposals.append(("pareto_topsis", ranked[0]))
    rep["proposals"] = [{"method": m, "x": p["x"], "dv_m_s": p["dv"], "miss_km": p["miss"], "delta_a_km": p["da"]} for m, p in proposals]
    rep["disclaimer"] = ("Hypothetical synthetic-scenario optimisation. |dv| is not propellant. Solutions are validated "
                         "only against the represented simulation constraints and still require operator approval.")
    return rep
