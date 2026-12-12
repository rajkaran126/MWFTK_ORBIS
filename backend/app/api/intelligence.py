"""Historical CDM intelligence + model API. Historical CDM events are kept distinct from synthetic scenarios."""
import json

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.prediction.service import summary

router = APIRouter(prefix="/api")


def _svc(request: Request):
    return request.app.state.predictions


def _engine(request: Request):
    try:
        return _svc(request).require()
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))


@router.get("/cdm/events")
async def cdm_events(request: Request, split: str | None = None, high_risk: bool | None = None, limit: int = 200, offset: int = 0):
    return _engine(request).list_events(split, high_risk, max(1, min(limit, 1000)), max(0, offset))


@router.get("/cdm/events/{event_id}")
async def cdm_event(event_id: int, request: Request, horizon: float = 2.0):
    try:
        return _engine(request).event_history(event_id, horizon)
    except KeyError:
        raise HTTPException(404, f"unknown event {event_id}")


@router.get("/models")
async def models(request: Request):
    eng = _engine(request)
    return {"registry": eng.registry, "horizons": {f"{h:g}": {
        k: v for k, v in hz.card.items() if k not in ("scaler", "calibration", "results")} for h, hz in eng.horizons.items()}}


@router.get("/models/{horizon}/card")
async def model_card(horizon: float, request: Request):
    eng = _engine(request)
    if horizon not in eng.horizons:
        raise HTTPException(404, f"no models for horizon {horizon:g}")
    card = dict(eng.horizons[horizon].card)
    card.pop("scaler", None)
    return json.loads(json.dumps(card, default=float))


class PredictRequest(BaseModel):
    event_id: int
    horizon_days: float = Field(2.0, gt=0)


@router.post("/predict")
async def predict(body: PredictRequest, request: Request):
    """Genuine model inference. Also broadcast to the mission as PREDICTION_READY."""
    from intelligence.inference import InsufficientData
    svc = _svc(request)
    try:
        res = await svc.predict(body.event_id, body.horizon_days)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    except KeyError:
        raise HTTPException(404, f"unknown event {body.event_id}")
    except InsufficientData as exc:
        raise HTTPException(422, str(exc))
    await publish(request.app, res)
    return res


@router.get("/predictions/{prediction_id}")
async def get_prediction(prediction_id: str, request: Request):
    res = _svc(request).results.get(prediction_id)
    if res is None:
        raise HTTPException(404, "prediction not found (results are kept in memory, most recent 50)")
    return res


async def publish(app, res: dict) -> None:
    from app.websocket.mission import flush_events
    session = app.state.sessions.default
    s = summary(res)
    session.predictions.append(s)
    del session.predictions[:-20]
    session.log("PREDICTION_GENERATED",
                f"Event {res['event_id']} @ {res['horizon_days']:g} d: {res['model_version']} predicts final log10 risk "
                f"{s['predicted_final_log10_risk']:.2f}, P(dangerous)={s['danger_probability_calibrated']:.2f}"
                f"{' (in-sample event)' if res['in_sample'] else ' (held-out test event)'}",
                prediction_id=res["prediction_id"], cdm_event_id=res["event_id"])
    await app.state.hub.broadcast(session, "PREDICTION_READY", s)
    await flush_events(app.state.hub, session)


@router.post("/decision/cost-policy")
async def cost_policy(body: dict):
    """09B: re-optimise the cost-sensitive thresholds for operator-chosen relative weights.
    Thresholds are fitted on VALIDATION events; the returned test metrics are measured once on held-out TEST events."""
    import asyncio

    import numpy as np

    from intelligence import config as C
    from intelligence.decision import cost_policy as CP
    try:
        H = float(body.get("horizon_days", 2.0))
        w = {k: float((body.get("weights") or {}).get(k, CP.DEFAULT_WEIGHTS[k])) for k in ("fn", "fp", "hr")}
        cap = float(body.get("review_cap", CP.REVIEW_CAP))
        assert all(0 <= v <= 1000 for v in w.values()) and sum(w.values()) > 0 and 0 <= cap <= 1
    except (TypeError, ValueError, AssertionError):
        raise HTTPException(422, "weights fn/fp/hr must be numbers in [0, 1000]")
    path = C.MODELS_DIR / f"h{H:g}" / "policy_data.npz"
    if not path.exists():
        raise HTTPException(404, f"no policy data for horizon {H:g} d (run scripts/phase09-analysis.py)")
    d = np.load(path)

    def work():
        card = json.loads((C.MODELS_DIR / f"h{H:g}" / "model_card.json").read_text())
        pol = CP.optimise(d["val_p"], d["val_hi"], d["val_suff"], d["val_y"], w, review_cap=cap, baseline_thr=card["thresholds"][card["selected_model"]])
        suf = d["test_suff"] if pol.get("use_data_sufficiency", True) else np.ones(len(d["test_y"]), bool)
        dec = CP.decide(d["test_p"], d["test_hi"], suf, pol["t_alert"], pol["t_clear"], pol["use_uncertainty"])
        pol["test"] = CP.evaluate(dec, d["test_y"], w)
        card = json.loads((C.MODELS_DIR / f"h{H:g}" / "model_card.json").read_text())
        sel = card["selected_model"]
        pol["baseline_fixed_threshold_test"] = CP.baseline_fixed(d["test_p"], d["test_y"], card["thresholds"][sel], w)
        pol.update({"weights": w, "horizon_days": H, "model": sel})
        return pol
    return await asyncio.to_thread(work)


@router.get("/analysis/phase09")
async def phase09_results():
    """Stored results of scripts/phase09-analysis.py (measured on held-out test events)."""
    from intelligence import config as C
    p = C.ROOT / "docs" / "data" / "phase09_results.json"
    if not p.exists():
        raise HTTPException(404, "Phase 09 analysis has not been run (scripts/phase09-analysis.py)")
    return json.loads(p.read_text())
