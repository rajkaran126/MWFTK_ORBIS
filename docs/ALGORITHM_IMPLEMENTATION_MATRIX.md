# Algorithm implementation matrix: before and after the continuation brief

**Checkpoint (from repository evidence, 2026-12-12):**
- Phases 00–08 are complete, plus a live-monitoring extension (God's Eye View integration). Commits: `2ef1d15` Phase 1, `8c12d0d` Phase 2, `554cdf8` Phase 3, then two changes (`383bb6a`, `90cacf7`).
- Phases 09 and 10 had not been started.

**Status vocabulary** (brief §6.1): VERIFIED = verified and functional; UNVERIFIED = implemented but unverified; PARTIAL; NOT-INTEGRATED; INCORRECT; PLACEHOLDER; NOT-IMPL = not implemented; NOT-REQ = not required; BLOCKED = blocked by missing data or access.

**Evidence** means a file and function plus a test or a measured run. An import or a visualisation is never counted as evidence.

## Machine learning (§7.1)
| Algorithm | Req. | Before | Evidence / file | Action | After |
|---|---|---|---|---|---|
| Latest eligible CDM persistence (B0) | mandatory | VERIFIED | `training/pipeline.py run_horizon` (B0) | preserve | VERIFIED |
| XGBoost regression (final log10 risk) | mandatory | VERIFIED | `machine_learning/xgb.py train_xgb`; early stopping | preserve | VERIFIED |
| XGBoost classification (dangerous) | mandatory | VERIFIED | `train_xgb` with `scale_pos_weight` | preserve | VERIFIED |
| Random Forest (reg + cls) | recommended | NOT-IMPL | — | implemented, balanced class weights | VERIFIED (`machine_learning/classic.py`) |
| Logistic Regression (cls) | recommended | NOT-IMPL | — | implemented, balanced, scaled | VERIFIED (`classic.py`) |
| LightGBM / CatBoost / SVM | optional | NOT-IMPL | — | rejected: not installed; no evidence they would beat XGBoost/RF on about 11 positives per split | NOT-REQ |
| Hyperparameter optimisation | recommended | NOT-IMPL | fixed parameters | deferred: with this few positives a validation search risks overfitting the validation set | PARTIAL (early stopping only) |

## Deep learning (§7.2)
| Algorithm | Req. | Before | Evidence / file | Action | After |
|---|---|---|---|---|---|
| GRU (packed variable-length, masking, two heads) | mandatory (LSTM or GRU) | VERIFIED | `deep_learning/gru.py CdmGRU, train_gru` | preserve | VERIFIED |
| LSTM | compare both | NOT-IMPL | — | `CdmLSTM`, trained as B3 | VERIFIED |
| TCN / Transformer / TFT / Autoencoder | optional | NOT-IMPL | — | rejected: sequences of about 2–20 CDMs and about 11 test positives; no measurable benefit expected | NOT-REQ |

## Hybrid (§7.3)
| Cross-fitted GRU embeddings + features → XGBoost (H) | mandatory | VERIFIED | `pipeline.py` 5-fold out-of-fold embeddings | preserve | VERIFIED |
|---|---|---|---|---|---|

## Data engineering (§7.4)
| Item | Before | After |
|---|---|---|
| Event grouping, temporal sort, horizon gate, event-disjoint chronological split (recovered dates), training-only scaler | VERIFIED (`preprocessing/cdm.py`, tests/intelligence) | VERIFIED |
| Imputation (median for sequences; native NaN in XGBoost; median imputer for RF/LR) | PARTIAL | VERIFIED |
| Chronological split | VERIFIED: dates recovered from the CDMs' space-weather values (`preprocessing/dating.py`, docs/DATING.md); split and forward-chaining selection follow them | VERIFIED (approximate dates, documented) |
| Class weighting; no oversampling of validation/test; no SMOTE | VERIFIED | VERIFIED |

## Orbital mechanics (§7.5, 7.6)
| Algorithm | Before | After |
|---|---|---|
| SGP4 (incl. deep-space SDP4 in `sgp4` library) + TEME→J2000 | VERIFIED (`sgp4_prop.py`, Vallado test) | VERIFIED |
| Vectorised SGP4 for catalogues | VERIFIED (`live/elements.py`) | VERIFIED |
| Keplerian (universal variables) reference | VERIFIED (`twobody.py`) | VERIFIED |
| Cowell DOP853 (twin) | VERIFIED (`digital_twin/twin.py`) | VERIFIED |
| J2 | UNVERIFIED in twin (tested only in `numerical.py`) | VERIFIED + integrated as sensitivity (`twin.j2_sensitivity`) |
| RK45 | NOT-IMPL | VERIFIED (`numerical.integrate`, agreement test) |
| RK4 | NOT-IMPL | NOT-REQ (adaptive DOP853/RK45 dominate) |
| Closest approach: coarse scan + Brent, multiple minima | VERIFIED (`conjunction.find_tca`) | VERIFIED (+ grid-independence test) |
| KD-tree screening | NOT-IMPL | VERIFIED (`digital_twin/screening.py`, equals brute force) |
| State-transition-matrix covariance propagation | NOT-IMPL | NOT-REQ: no covariance source for propagation |

## Collision probability and state estimation (§7.7)
| Foster-type 2-D Pc (quadrature) | VERIFIED (closed-form tests) | VERIFIED |
|---|---|---|
| Alfano / Patera | NOT-IMPL | NOT-REQ: same 2-D integral, already verified to closed forms |
| Monte Carlo / importance sampling | NOT-IMPL | NOT-REQ (quadrature exact for the stated model) |
| Kalman / EKF / UKF | NOT-IMPL | BLOCKED: no tracking measurements |

## Optimisation (§7.8)
| Grid search | PARTIAL (fixed presets) | VERIFIED (`optimize.grid_search`) |
|---|---|---|
| SLSQP | NOT-IMPL | VERIFIED (converges on the active separation constraint) |
| Differential evolution | NOT-IMPL | VERIFIED |
| NSGA-II, Pareto dominance, TOPSIS | NOT-IMPL | VERIFIED (dominance and TOPSIS tests; hypervolume measured) |
| GA / PSO / Bayesian optimisation / MPC / PPO / SAC | NOT-IMPL | NOT-REQ (no added value over NSGA-II and DE for 4 variables) |

## Explainability and uncertainty (§7.9)
| SHAP (TreeSHAP) | VERIFIED for B1/H; none when RF is selected | VERIFIED + labelled B1 fallback when the selected model is not XGBoost |
|---|---|---|
| Platt / isotonic (by validation Brier) | VERIFIED | VERIFIED |
| Quantile regression (XGBoost multi-quantile) | NOT-IMPL | VERIFIED (`uncertainty/quantile.py`) |
| Conformal (CQR) | NOT-IMPL | VERIFIED |
| Reliability diagram, Brier | VERIFIED | VERIFIED |
| ECE, ROC-AUC, official ESA score | NOT-IMPL | VERIFIED (`evaluation/metrics.py`) |
| PSI, KS, Isolation Forest | NOT-IMPL | VERIFIED (`reliability/drift.py`) |

## Decision intelligence (§7.10)
| Three outcomes, human-review escalation, model disagreement, data quality | VERIFIED (`decision_engine/policy.py`) | VERIFIED + uncertainty-aware escalation |
|---|---|---|
| Validation-based (F2) thresholds | VERIFIED | VERIFIED |
| Cost-sensitive thresholds / selective classification | NOT-IMPL | VERIFIED (`decision/cost_policy.py`, API, UI) |

## Rendering and synchronisation (§7.11)
| Item | Status |
|---|---|
| LERP / slerp-equivalent attitude, snapshot interpolation | VERIFIED |
| Camera-relative (floating origin) rendering, logarithmic depth | VERIFIED |
| Point markers (one draw call) | VERIFIED |
| Frustum culling | VERIFIED (three.js default; disabled only on full-catalogue Points) |
| PBR models | VERIFIED |
| Adaptive pixel ratio | PARTIAL: quality presets, not automatic |
| Texture compression | NOT-IMPL (JPEG, about 4 MB total; NOT-REQ at measured 60 FPS) |
| Rayleigh/Mie scattering | PARTIAL: Fresnel rim atmosphere, not a physical scattering model |
| Authoritative state machine | VERIFIED |

## Agentic AI (§7.12)
- Tool registry, validation and permission-scoped UI actions: VERIFIED (`agent/tools.py`).
- Gemini function calling, RAG, voice and the other §7.12 items: Phase 10, BLOCKED by missing GEMINI_API_KEY and Supabase credentials (see the gap analysis).
