"""XGBoost regressor (final log10 risk) and classifier (dangerous event), early-stopped on validation."""
from __future__ import annotations

import numpy as np
import xgboost as xgb

PARAMS = dict(n_estimators=1200, learning_rate=0.03, max_depth=5, subsample=0.8, colsample_bytree=0.8,
              min_child_weight=2, tree_method="hist", early_stopping_rounds=60)


def train_xgb(Xtr, yreg_tr, ycls_tr, Xva, yreg_va, ycls_va, seed: int):
    reg = xgb.XGBRegressor(objective="reg:squarederror", random_state=seed, **PARAMS)
    reg.fit(Xtr, yreg_tr, eval_set=[(Xva, yreg_va)], verbose=False)
    spw = float((len(ycls_tr) - ycls_tr.sum()) / max(1, ycls_tr.sum()))
    cls = xgb.XGBClassifier(objective="binary:logistic", eval_metric="aucpr", scale_pos_weight=spw, random_state=seed, **PARAMS)
    cls.fit(Xtr, ycls_tr, eval_set=[(Xva, ycls_va)], verbose=False)
    return reg, cls, {"scale_pos_weight": spw, "reg_best_iteration": int(reg.best_iteration), "cls_best_iteration": int(cls.best_iteration)}


def contributions(model, X) -> np.ndarray:
    """Exact TreeSHAP contributions (XGBoost pred_contribs); last column is the bias term."""
    return model.get_booster().predict(xgb.DMatrix(X), pred_contribs=True)
