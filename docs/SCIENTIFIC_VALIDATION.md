# Scientific validation

**Validation rules:**
- **Horizons:** 144/120/96/72/48 h; eligible CDMs satisfy time-to-TCA ≥ H. The final reported risk is the target and never a feature (tested).
- **Partitioning:** event-disjoint and chronological by recovered TCA date ([DATING.md](DATING.md)); training-only preprocessing; early stopping on the latest training events; calibration and thresholds on validation; model selection by forward-chaining cross-validation over train + validation; the test set is touched once.
- **Metrics:** MAE, RMSE, precision, recall, F1, F2, PR-AUC (bootstrap CI), ROC-AUC, Brier, ECE, missed dangerous events, false-alert proxy, interval coverage and the ESA score (L = MSE_HR/F2) on the held-out split. These are not comparable to the challenge leaderboard.
- **Log risk vs Pc:** log risk is not the same as a raw Pc, and the final reported risk is not an observed collision outcome.

Full per-model tables: [MODEL_EVALUATION.md](MODEL_EVALUATION.md).

**Protocol:**
- Thresholds, calibrators and policies are fitted on VALIDATION events only.
- Every number below was measured once on held-out TEST events (Kelvins CAC training release, event-disjoint 70/15/15 split, seed 2026).
- Raw results: `docs/data/phase09_results.json` (from `scripts/phase09-analysis.py`) and `intelligence/trained_models/h*/model_card.json` (from `scripts/train-models.py`).
- Horizons: 144, 120, 96, 72 and 48 h (6, 5, 4, 3, 2 days). Test dangerous events per horizon: 6, 8, 9, 9, 11. This is too few for firm model-ranking conclusions, and confidence intervals are reported.

## 09A Uncertainty-aware prediction — DONE
- **Method:** an XGBoost multi-quantile model (0.05 / 0.50 / 0.95) on the **unclipped** final log10 risk, with split-conformal (CQR) calibration on validation. Quantile crossing is removed by sorting.
- **Why unclipped:** 99.2 % of clipped targets sit at the −6.001 floor, which makes a clipped interval degenerate. This was found and corrected during the work.
- **Test coverage (nominal 90 %):** 92.5 % / 92.7 % / 91.4 % / 91.5 % / 92.3 % across the five horizons. Mean width 13.5 → 7.7 log10 units, shrinking as TCA approaches.
- **Limitation:** coverage of dangerous events is only 0–18 %. Marginal coverage holds, but class-conditional coverage does not, and there are too few positives to calibrate per class.
- **Served by the engine:** lower and upper bounds, measured coverage, completeness, number of eligible CDMs, an Isolation Forest novelty flag and low-confidence warnings. The range is widened where needed to contain the deployed risk value (B1 or RF), so the risk value and the range never disagree; widening can only raise coverage (measured on test: 93.4-98.1 %), and the policy and confidence labels use this same range.
- **In the decision policy:** a confident model whose interval spans 1e-6 escalates to human review.
- **UI:** the Prediction page shows an uncertainty bar and a reliability panel.

## 09B Cost-sensitive decision optimisation — DONE (trade-off justified at 72–120 h only)
- **Objective:** J = (50·FN + 1·FP + 0.25·HR)/n. These are relative penalties, not money, and operators can change them in the UI.
- **Constraints (validation):** review rate ≤ 10 %, and alert recall ≥ the fixed-threshold baseline.
- **Searched:** whether the uncertainty rule and the data-sufficiency rule are used.
- **First, unconstrained run:** it cut cost by referring up to 40 % of events with zero alerts — "hiding errors behind referrals". It was rejected and the constraints were added.

| Horizon | Model | Policy cost | Baseline cost | Missed (policy / baseline) | False-alert rate (policy / baseline) | Review rate |
|---|---|---|---|---|---|---|
| 144 h | B1 | 0.240 | 0.225 | 4 / 4 of 6 | 0.33 % / 0.33 % | 6.0 % |
| 120 h | RF | **0.334** | 0.374 | 6 / 7 of 8 | 1.75 % / 1.75 % | 4.5 % |
| 96 h | RF | **0.178** | 0.343 | **2 / 7** of 9 | 6.68 % / 1.69 % | 7.3 % |
| 72 h | H | **0.196** | 0.313 | 4 / 7 of 9 | 1.05 % / 1.05 % | 4.9 % |
| 48 h | RF | 0.223 | 0.221 | 5 / 5 of 11 | 2.03 % / 2.03 % | 0.6 % |

**Conclusion:** the policy helps at 72–120 h and gives no gain at 48 h or 144 h. No per-horizon choice was made using these test results, to avoid test tuning.

## 09C Multi-horizon forecasting — DONE
- **Population:** 904 held-out events eligible at all five horizons, of which only **6** are dangerous, so these results are anecdotal.
- **Reliable warning:** a warning at horizon H that persists at every later horizon, with thresholds from validation.
- **Results:**
  - Mean lead time for dangerous events: LSTM 2.33 days, GRU and RF 1.67 days, XGBoost and the quantile upper bound 1.5 days, hybrid 1.33 days.
  - Share of dangerous events with a reliable warning: 3/6 for most models, 2/6 for the latest-CDM baseline.
  - False reliable-warning rate among safe events: 0.9–3.1 %. Warning flip rate: 3–11 %.

## 09D Numerical orbital engine — DONE
- Cowell integration via `numerical.integrate`: DOP853 or RK45, two-body or J2.
- Tolerance convergence reaches under 1 cm against Kepler; RK45 agrees with DOP853 to under 1 m.
- The closest approach is independent of the scan grid, and results never depend on rendering frame rate.
- Each candidate reports its two-body vs J2 sensitivity. The authoritative state stays two-body, for consistency with execution.

## 09E Manoeuvre optimisation — DONE
Grid search, SLSQP (burn time from the global methods, Δv by finite differences) and differential evolution on the synthetic digital twin. Every proposal is re-validated by the numerical twin and never auto-approved.

**Scenario A:**
- SLSQP: **0.313 m/s**, sitting on the 2.0 km separation constraint (38 evaluations, 0.14 s).
- Differential evolution: 0.322 m/s.
- Grid: 0.39 m/s (630 evaluations, 2.6 s).

## 09F Pareto intelligence — DONE (NSGA-II retained)
- NSGA-II (constraint domination, crowding), a Pareto filter and TOPSIS with explicit weights.
- Objectives: |Δv| (not propellant), separation, and |Δa| (orbital deviation).
- NSGA-II's front hypervolume is 2.728 against the grid's 2.473, so it adds measurable value and is retained.

## 09G Secondary screening — DONE
- **Synthetic scenarios:** a 403-object population with a per-sample cKDTree and Brent refinement. Results equal brute force; the three planted approaches are recovered to 1 m. The KD-tree is not faster at this population size (propagation dominates).
- **Public catalogue:** 24 h vectorised-SGP4 screening, with docked objects separated. Labelled preliminary: no Pc, no CDM.

## 09H Counterfactual digital twin — DONE
- Branches: no manoeuvre, reference, delayed, reduced Δv, and the presentation's candidates A/B.
- The original-state fingerprint is immutable, and branch selection is shared by both laptops.

## 09I Shadow mode and reliability — DONE
- All seven models run on identical observations, with no state change. Test disagreement is 6–12 %.
- No engineered feature shifted (PSI > 0.1 for none); 0.9–1.1 % of test events are novel (Isolation Forest).
- Drift is reported as a review signal, not as proof of error.

## 09J Innovation validation (48 h, test)
| Experiment | Recall | F2 | PR-AUC | False-alert rate | ECE | Weighted cost |
|---|---|---|---|---|---|---|
| A latest eligible CDM | 0.36 | 0.339 | 0.249 | 0.89 % | 0.0046 | 0.290 |
| B XGBoost | 0.55 | 0.411 | 0.330 | 1.86 % | 0.0050 | 0.219 |
| C GRU | 0.55 | 0.395 | 0.244 | 2.11 % | 0.0060 | 0.222 |
| D hybrid | **0.73** | 0.388 | 0.146 | 4.13 % | 0.0049 | **0.161** |
| E uncertainty-aware (RF) | 0.55 | 0.400 | **0.441** | 2.03 % | 0.0081 | 0.223 |
| F cost-sensitive uncertainty-aware (RF) | 0.55 | 0.400 | 0.441 | 2.03 % | 0.0081 | 0.223 |

**Reading:**
- Every learned model beats the latest-CDM baseline on recall and cost.
- The hybrid catches the most dangerous events; the Random Forest ranks best (PR-AUC).
- With 11 positives, none of these differences is statistically conclusive. The agentic layer (H) is not credited with any predictive gain.
