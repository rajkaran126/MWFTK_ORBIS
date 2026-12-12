# ORBIS algorithm audit (continuation brief §6, §8)

The status vocabulary and the before/after table are in [ALGORITHM_IMPLEMENTATION_MATRIX.md](ALGORITHM_IMPLEMENTATION_MATRIX.md). This file gives, for each algorithm that is actually used, its purpose, mathematics, integration path, evidence (tests) and measured performance.

All measurements were taken on the development PC (Intel, 16 logical CPUs) on 2026-12-12.

## Prediction pipeline (historical CDMs → final reported risk)

| Algorithm | Mathematics / purpose | File · function | Integration path | Evidence | Measured |
|---|---|---|---|---|---|
| Horizon gate | keep CDM rows with time_to_tca ≥ H (H ∈ {6,5,4,3,2} d) | `preprocessing/cdm.py gate` | training, inference, batch | `test_gate_keeps_only_cdms_available_at_horizon`, `test_future_cdms_cannot_change_features` | — |
| Event-disjoint chronological split | 70/15/15 by recovered TCA date (space-weather matching, `preprocessing/dating.py`) | `split_events(ev, dates)` | all models | `test_chronological_split_keeps_time_order`, `test_dating_recovers_a_known_date` | 9,156 dated reliable events |
| B0 persistence | ŷ = latest eligible log10 risk | `pipeline.run_horizon` | engine, analysis | `test_final_cdm_is_not_an_input` | 48 h test PR-AUC 0.249 |
| XGBoost reg / cls (B1) | gradient-boosted trees; squared error / logistic; `scale_pos_weight` = neg/pos; early stopping on the latest training events (by date) | `machine_learning/xgb.py` | engine (TreeSHAP), hybrid | artifacts test | 48 h PR-AUC 0.330 |
| GRU (B2) / LSTM (B3) | packed variable-length RNN, last hidden state h_T → linear heads; loss MSE + weighted BCE; Adam, clip 1.0, early stopping (patience 8) on the latest training events | `deep_learning/gru.py CdmGRU, CdmLSTM, train_gru` | engine, X-ray (integrated gradients) | artifacts test | 48 h PR-AUC GRU 0.244, LSTM 0.215 |
| Hybrid H | h_T from 5-fold out-of-fold GRUs ⊕ 36 engineered features → XGBoost | `pipeline` (cross-fit) | engine, ablation D | leakage tests | 48 h recall 0.73 at validation F2 threshold |
| Random forest / logistic regression | bagged trees (balanced subsample) / L2 logistic (balanced), median imputation fitted on training only | `machine_learning/classic.py` | engine, comparison | artifacts test | 48 h test PR-AUC RF 0.161 / LR 0.118; RF is the 48 h risk-value model (lowest cross-validated MAE) |
| Calibration | isotonic vs Platt chosen by validation Brier | `calibration/calibrate.py` | every model | `test_calibrators_are_monotone_bounded_probabilities` | ECE ≤ 0.011 on test, all models and horizons |
| F2 threshold | maximise F2 on validation | `f2_threshold` | flags, baseline policy | — | — |
| TreeSHAP | exact Shapley values for trees (`pred_contribs`) | `xgb.contributions` | engine `explanation` (labelled when not the selected model) | artifacts test | < 5 ms |
| Quantile regression + CQR (09A) | pinball loss τ ∈ {0.05, 0.5, 0.95}; conformity E = max(q̂_lo − y, y − q̂_hi); Q = ⌈(n+1)(1−α)⌉/n quantile; interval [q̂_lo − Q, q̂_hi + Q] on **unclipped** log10 risk | `uncertainty/quantile.py` | engine `uncertainty`, decision policy, ablation E | artifacts test (bounds ordered, coverage) | test coverage 91.4–92.7 % (nominal 90 %); dangerous-event coverage 0–18 % |
| Metrics | MAE, RMSE, P/R/F1/F2, PR-AUC (+ bootstrap CI), ROC-AUC, Brier, ECE, ESA score L = MSE_HR / F2 | `evaluation/metrics.py` | model cards, report | — | see MODEL_EVALUATION.md |
| Cost-sensitive policy (09B) | J = (W_FN·FN + W_FP·FP + W_HR·HR)/n, grid over (t_alert ≥ t_clear), uncertainty and sufficiency rules searched; constraints: review rate ≤ 10 %, alert recall ≥ baseline (validation) | `decision/cost_policy.py` | engine `cost_policy`, `/api/decision/cost-policy`, Decision Center panel | `test_phase09_policy_drift.py` | see PHASE_09_IMPLEMENTATION.md |
| Drift / novelty (09I) | PSI = Σ(a−e)·ln(a/e) on training-quantile bins; two-sample KS; Isolation Forest, novel if score < training 1st percentile | `reliability/drift.py` | engine `data_quality.novelty`, shadow mode | `test_psi_and_novelty` | test novelty 0.9–1.1 %; no feature with PSI > 0.1 |

## Orbital mechanics and twin

| Algorithm | Mathematics / purpose | File · function | Evidence | Measured |
|---|---|---|---|---|
| Two-body (universal variables, Stumpff) | exact Kepler propagation of the authoritative state | `orbital_physics/twobody.py propagate` | energy/momentum/reversibility tests | 0.004 ms |
| Cowell DOP853 / RK45 (two-body, J2) | r̈ = −μr/r³ (+ J2 term) | `numerical.py integrate, propagate_numeric` | Kepler agreement < 1 cm, RK45 agrees < 1 m, J2 nodal rate | 6 ms (two-body) / 8 ms (J2) per orbit |
| SGP4 (+SDP4) and TEME→J2000 (IAU-76 precession) | published-element propagation | `sgp4_prop.py`, `live/elements.py Propagator` | Vallado 00005 TEME to 1e-6 km; vectorised path = scalar path < 1 m | 848 objects in 0.69 ms |
| Geodetic (WGS-84, pole-safe) | iterative latitude, h = p·cosφ + z·sinφ − a·√(1−e²sin²φ) | `live/elements.py geodetic` | pole and equator tests (defect fixed) | — |
| Closest approach | coarse scan + bounded Brent on d(t) = ‖r_s − r_p‖, all local minima | `conjunction.find_tca` | design encounter recovered; grid-independent | about 3 ms |
| 2-D Pc (Foster-type quadrature) | ∫ over disc of N(m, C₂), combined covariance projected to the encounter plane | `collision_probability.py` | Rayleigh and density × area closed forms (< 1e-3 / 1e-2 relative) | < 5 ms |
| Digital twin candidate | clone, Δv in RTN, DOP853, refined TCA, constraints, Pc, J2 sensitivity | `digital_twin/twin.py` | Phase 06/09 tests | 29 ms (+ J2 sensitivity) |
| Optimisers (09E/F) | grid; SLSQP min ‖Δv‖² s.t. constraints; DE with penalty; NSGA-II with constraint domination and crowding; TOPSIS closeness | `digital_twin/optimize.py` | `test_phase09_optimization.py` | SLSQP 0.313 m/s in 38 evaluations (0.14 s); grid 630 evaluations 2.6 s; NSGA-II hypervolume 2.728 vs grid 2.473 |
| Secondary screening (09G) | per-sample cKDTree ball query, radius = report + v_rel,max·h/2; Brent refinement | `digital_twin/screening.py` | KD-tree = brute force; 3 planted approaches recovered to 1 m | 403 objects, 0.87 s (not faster than brute force at this size) |
| Live proximity | cKDTree k-NN on SGP4 states; 24 h vectorised SGP4 screening + Brent; co-located (docked) exclusion; passes by bisection | `live/proximity.py` | `test_proximity_excludes_docked_objects_and_finds_planted_approach` | k-NN 7.6 ms; 24 h × 848 screening about 2 s; passes 0.1 s |

## Decision and synchronisation

The rest is unchanged from Phases 06–08, and its tests still pass:
- the three-outcome decision policy;
- the authoritative session with seq, revision and generation counters;
- the presentation state machine;
- the private-network guard.

**Test suite after this pass:** pytest 104 + 15 new and vitest 26, all passing.
