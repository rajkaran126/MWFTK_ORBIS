"""Classical comparison models (recommended by the continuation brief): Random Forest (regression + classification)
and Logistic Regression (classification). Median imputation and (for LR) standardisation are fitted on training
events only; class imbalance is handled with balanced class weights (no resampling)."""
from __future__ import annotations

from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def train_classic(Xtr, yreg_tr, ycls_tr, seed: int):
    rf_reg = make_pipeline(SimpleImputer(strategy="median"),
                           RandomForestRegressor(n_estimators=400, min_samples_leaf=3, n_jobs=-1, random_state=seed))
    rf_reg.fit(Xtr, yreg_tr)
    rf_cls = make_pipeline(SimpleImputer(strategy="median"),
                           RandomForestClassifier(n_estimators=400, min_samples_leaf=3, class_weight="balanced_subsample",
                                                  n_jobs=-1, random_state=seed))
    rf_cls.fit(Xtr, ycls_tr)
    lr_cls = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                           LogisticRegression(class_weight="balanced", max_iter=3000, C=0.5))
    lr_cls.fit(Xtr, ycls_tr)
    return rf_reg, rf_cls, lr_cls
