"""Prediction service: loads the intelligence Engine off the event loop and runs inference in worker threads."""
from __future__ import annotations

import asyncio
import sys
import threading
import time
import uuid
from collections import OrderedDict

from app.core.config import REPO_ROOT
from app.core.logging import get_logger

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

log = get_logger("prediction")


class PredictionService:
    def __init__(self) -> None:
        self.engine = None
        self.status = "loading"
        self.detail: str | None = None
        self.results: OrderedDict[str, dict] = OrderedDict()  # prediction_id -> full result (bounded)
        self._demo: dict[str, tuple[int | None, str]] = {}
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self) -> None:
        t = time.time()
        try:
            from intelligence import config as C
            if not (C.MODELS_DIR / "registry.json").exists():
                self.status, self.detail = "unavailable", "no trained models — run scripts/train-models.py"
                return
            from intelligence.inference import Engine
            self.engine = Engine()
            hs = sorted(self.engine.horizons)
            self.status = "ok"
            self.detail = f"horizons {', '.join(f'{h:g} d' for h in hs)}; dataset {self.engine.registry['dataset_version']}"
            log.info("models loaded", extra={"ctx": {"seconds": round(time.time() - t, 1), "horizons": hs}})
        except Exception as exc:  # surface, don't hide
            self.status, self.detail = "error", f"{type(exc).__name__}: {exc}"
            log.exception("model loading failed")

    def require(self):
        if self.engine is None:
            raise RuntimeError(f"models {self.status}: {self.detail}")
        return self.engine

    async def predict(self, event_id: int, horizon: float) -> dict:
        eng = self.require()
        res = await asyncio.to_thread(eng.predict, event_id, horizon)
        pid = uuid.uuid4().hex[:12]
        res = {"prediction_id": pid, "created_at": time.time(), **res}
        self.results[pid] = res
        while len(self.results) > 50:
            self.results.popitem(last=False)
        return res

    async def demo_event(self, horizon: float) -> tuple[int | None, str]:
        """Deterministic presentation event (cached): the first held-out TEST event whose final reported risk was
        dangerous and which the deployed model flags at this horizon. A showcase choice, disclosed as such —
        accuracy claims come only from the test-set metrics."""
        key = f"demo-{horizon:g}"
        if key not in self._demo:
            self._demo[key] = await asyncio.to_thread(_pick_demo, self.require(), horizon)
        return self._demo[key]


def _pick_demo(eng, horizon: float) -> tuple[int | None, str]:
    from intelligence.inference import InsufficientData
    ev = eng.events
    ids = sorted(int(i) for i in ev[(ev["split"] == "test") & (ev["high_risk"] == 1)].index)
    first = None
    for eid in ids[:80]:
        try:
            r = eng.predict(eid, horizon)
        except InsufficientData:
            continue
        if r["n_eligible_cdms"] < 3:
            continue
        first = first if first is not None else eid
        if r["models"][r["selected_model"]]["flag_dangerous"]:
            return eid, "first held-out dangerous test event (>= 3 eligible CDMs) that the deployed model flags"
    return first, "first held-out dangerous test event (>= 3 eligible CDMs); the deployed model does not flag it"


_SERVICE: PredictionService | None = None


def get_service() -> PredictionService:
    """One service per process (models load once, even across test clients)."""
    global _SERVICE
    if _SERVICE is None:
        _SERVICE = PredictionService()
    return _SERVICE


def summary(res: dict) -> dict:
    """Compact form for broadcasts / prediction history (no X-ray arrays)."""
    sel = res["models"][res["selected_model"]]
    return {"prediction_id": res["prediction_id"], "created_at": res["created_at"], "event_id": res["event_id"],
            "horizon_days": res["horizon_days"], "split": res["split"], "in_sample": res["in_sample"],
            "selected_model": res["selected_model"], "model_version": res["model_version"],
            "predicted_final_log10_risk": res.get("point_forecast_log10", sel["predicted_final_log10_risk"]),
            "uncertainty_lower_log10": (res.get("uncertainty") or {}).get("lower_log10"),
            "uncertainty_upper_log10": (res.get("uncertainty") or {}).get("upper_log10"),
            "data_completeness": (res.get("data_quality") or {}).get("completeness"),
            "low_confidence": (res.get("data_quality") or {}).get("low_confidence"),
            "danger_probability_calibrated": sel["danger_probability_calibrated"], "flag_dangerous": sel["flag_dangerous"],
            "selected_test_pr_auc": sel["test_pr_auc"], "n_eligible_cdms": res["n_eligible_cdms"],
            "retrospective_final_log10_risk": res["retrospective"]["final_reported_log10_risk"]}
