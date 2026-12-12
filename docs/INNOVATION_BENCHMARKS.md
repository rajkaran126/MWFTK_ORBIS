# Innovation benchmarks (measured; development PC, 2026-12-12)

| Innovation | Baseline | Measured result | Cost |
|---|---|---|---|
| Hybrid temporal-tabular model (D) | latest CDM (A) | 48 h recall 0.73 vs 0.36; weighted cost 0.161 vs 0.290 (11 test positives) | 5-fold cross-fit training, about 2 min per horizon |
| Random Forest (deployed at 48/96/120 h) | XGBoost | 48 h PR-AUC 0.441 vs 0.330 | about 3 s training |
| Conformal uncertainty (09A) | none | 91.4–92.7 % coverage at nominal 90 %; 0–18 % on dangerous events | < 1 ms per prediction |
| Constrained cost-sensitive policy (09B) | fixed F2 threshold | cost −48 % at 96 h, −37 % at 72 h, −11 % at 120 h; +7 % at 144 h; ≈ 0 at 48 h | grid search, about 20 s per horizon |
| Multi-horizon reliable warning (09C) | latest CDM | LSTM mean lead 2.33 d vs 1.5 d (6 dangerous events only) | batch inference, about 30 s per horizon |
| SLSQP / DE / NSGA-II (09E/F) | grid search | Δv 0.313 vs 0.390 m/s (−20 %); NSGA-II hypervolume +10 % | 0.14 s / 4.5 s / 5.2 s |
| KD-tree screening (09G) | brute force | identical events; not faster at 403 objects | 0.87 s vs 0.82 s |
| Public-catalogue 24 h screening | none | 848 objects in about 2.0 s; docked objects separated | vectorised SGP4 |
| Numerical engine checks (09D) | — | DOP853 vs Kepler < 1 cm; RK45 agreement < 1 m; J2 sensitivity per candidate | +about 60 ms per candidate |

**Regressions and limitations:**
- The cost policy gives no gain at 48/144 h.
- Class-conditional interval coverage is poor.
- The KD-tree gives no speed-up at this population size.
- All model comparisons rest on 6–11 test positives per horizon.

No global-superiority claim is made.
