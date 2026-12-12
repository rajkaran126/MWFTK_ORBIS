"""09E/F/H: optimisers, Pareto dominance, TOPSIS, independent validation, counterfactual branches, isolation."""
import uuid

import pytest

from app.digital_twin.optimize import Problem, dominates, evaluate, nondominated, optimise, topsis
from app.digital_twin.twin import fingerprint
from app.schemas.mission import Command
from app.sessions.manager import MissionSession


def sess():
    s = MissionSession("o")
    s.load_scenario("SYN-A")
    return s


def problem(s):
    p, q = s._primary_secondary()
    return Problem(p, q, 0.0, s.scenario.duration_s, s.conjunction["tca_s"], 0.0)


def cmd(s, type_, role="ground_station", **payload):
    return s.handle(Command(type=type_, command_id=uuid.uuid4().hex, session_id=s.session_id, generation=s.generation, payload=payload), role)


def test_evaluation_matches_numerical_twin_and_flags_infeasible():
    s = sess()
    pb = problem(s)
    e = evaluate(pb, (120.0, 0.0, 0.6, 0.0))
    c = s._simulate(120.0, (0.0, 0.6, 0.0))
    assert e["feasible"] and abs(e["miss"] - c["revised"]["miss_km"]) < 1e-3   # analytic search == numerical validation
    bad = evaluate(pb, (600.0, 0.0, 0.1, 0.0))
    assert not bad["feasible"] and bad["violation"]["separation"] > 1.0


def test_dominance_and_pareto_filter():
    f = lambda dv, miss, da, ok=True: {"f": (dv, -miss, da), "feasible": ok, "violation": {"x": 0.0 if ok else 1.0}}
    a, b, c = f(0.3, 2.5, 0.5), f(0.4, 2.4, 0.6), f(0.2, 2.1, 0.9)
    assert dominates(a, b) and not dominates(a, c) and not dominates(c, a)
    assert dominates(a, f(0.1, 9.0, 0.0, ok=False))       # feasible beats infeasible
    nd = nondominated([a, b, c, f(0.05, 5, 0, ok=False)])
    assert a in nd and c in nd and b not in nd and len(nd) == 2
    ranked = topsis([a, c], weights=(10, 0.1, 0.1))          # strongly prefer small dv
    assert ranked[0]["f"][0] == 0.2


def test_optimisers_find_feasible_validated_solutions_without_touching_state():
    s = sess()
    before = (fingerprint(s.objects["VYM-1"]), dict(s.conjunction), s.generation)
    rep = optimise(problem(s))
    assert rep["methods"]["slsqp"]["success"] and rep["methods"]["slsqp"]["feasible"]
    assert all(p["miss_km"] >= 2.0 - 1e-6 and p["dv_m_s"] <= 1.0 for p in rep["proposals"])
    assert rep["pareto_front"] and all(f["miss_km"] >= 2.0 - 1e-6 for f in rep["pareto_front"])
    s.apply_optimization(rep)
    assert (fingerprint(s.objects["VYM-1"]), s.conjunction, s.generation) == before   # original state unchanged
    statuses = {p["validated_status"] for p in rep["proposals"]}
    assert "validated" in statuses
    assert all(s.candidates[p["candidate_id"]]["status"] != "approved" for p in rep["proposals"])  # never auto-approved


def test_counterfactual_branches_and_synchronised_selection():
    s = sess()
    ref = s._simulate(120.0, (0.0, 0.6, 0.0))
    ok, _, ev = cmd(s, "BUILD_COUNTERFACTUALS", candidate_id=ref["candidate_id"])
    assert ok and ev[0][0] == "COUNTERFACTUALS_READY"
    kinds = {b["kind"] for b in s.counterfactuals["branches"]}
    assert {"no_manoeuvre", "reference", "delayed", "reduced"} <= kinds
    red = next(b for b in s.counterfactuals["branches"] if b["kind"] == "reduced")
    assert red["delta_v_m_s"] == pytest.approx(0.3, abs=1e-6) and red["miss_km"] < ref["revised"]["miss_km"]
    assert s.counterfactuals["original_state_ref"]["fingerprint"] == fingerprint(s.objects["VYM-1"])
    assert cmd(s, "SELECT_BRANCH", role="simulator", branch_id=f"BR-{ref['candidate_id']}")[0]
    assert not cmd(s, "SELECT_BRANCH", branch_id="BR-NOPE")[0]
    assert not cmd(s, "BUILD_COUNTERFACTUALS", role="simulator", candidate_id=ref["candidate_id"])[0]


def test_secondary_screening_kdtree_equals_bruteforce_and_finds_planted():
    from app.digital_twin.screening import population, screen
    s = sess()
    p, _ = s._primary_secondary()
    objs = population("SYN-A", p.at)
    a = screen(p.at, objs, 0, s.scenario.duration_s)
    b = screen(p.at, objs, 0, s.scenario.duration_s, use_kdtree=False)
    assert [(e["object_id"], round(e["miss_km"], 6)) for e in a["events"]] == [(e["object_id"], round(e["miss_km"], 6)) for e in b["events"]]
    planted = {e["object_id"]: e for e in a["events"] if e["planted"] and abs(e["tca_s"] - e["planted"]["t_close_s"]) < 1}
    assert len(planted) == 3
    for e in planted.values():
        assert e["miss_km"] == pytest.approx(e["planted"]["design_miss_km"], abs=1e-3)
    ref = s._simulate(120.0, (0.0, 0.6, 0.0))
    paths = s.screening_inputs(ref["candidate_id"])
    s.apply_screening({k: screen(f, objs, 0, s.scenario.duration_s) for k, f in paths.items()}, objs)
    assert s.candidates[ref["candidate_id"]]["secondary_screening"]["events"] >= 0 and s.state_payload()["secondary_objects"]
