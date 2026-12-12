# Development gap analysis (continuation brief)

## 1. Checkpoint

| Item | Evidence |
|---|---|
| Phases completed | 00–08 and the live-monitoring extension (commits `2ef1d15`, `8c12d0d`, `554cdf8`, `383bb6a`, `90cacf7`; `docs/DEVELOPMENT_PROGRESS.md`) |
| Tests at checkpoint | pytest 94, vitest 26, all passing |
| Database | Supabase/PostgreSQL schema in `supabase/migrations`; **not configured** (`DATABASE_URL` empty) |
| LLM | none; agent tool layer only (`backend/app/agent/tools.py`) |
| Credentials present | none (`.env` absent) |

## 2. Gaps found and closed in this pass (Phase 09 essentials)

These were essential or recommended algorithms that were missing. They are now implemented, integrated and tested: see `ALGORITHM_IMPLEMENTATION_MATRIX.md` and `ALGORITHM_AUDIT.md`.

- **Comparison models:** LSTM, Random Forest, Logistic Regression.
- **Metrics:** official ESA score (held-out), ECE, ROC-AUC.
- **Uncertainty:** quantile regression with conformal intervals, and uncertainty-aware decisions.
- **Decisions:** cost-sensitive three-outcome policy (validation-fitted), with an API and UI for operator weights.
- **Reliability:** shadow mode, drift (PSI, KS) and novelty (Isolation Forest).
- **Multi-horizon:** reliable-warning lead-time analysis.
- **Numerical engine:** J2 sensitivity, an RK45 comparison, and convergence tests.
- **Optimisation:** grid search, SLSQP, differential evolution, NSGA-II, Pareto dominance and TOPSIS.
- **Counterfactual digital twin:** branches with synchronised selection.
- **Screening:** KD-tree secondary screening on a synthetic multi-object population.

**Defects found and corrected while doing this:**
- A quantile interval in clipped risk space is degenerate: 99.2 % of targets sit on the floor. The model now uses unclipped final log10 risk.
- A float32 comparison artefact made coverage read 0 %. Fixed with a tolerance.
- SLSQP with a free burn time did not converge. It now runs with burn time fixed by the global methods.
- Model selection crashed on a classification-only model. Fixed.

## 3. Remaining gaps

| Area | Gap | Blocker / reason | Needed from the team |
|---|---|---|---|
| 10A Gemini integration | No LLM calls | **GEMINI_API_KEY absent** | Key in `.env`; choose GEMINI_MODEL / GEMINI_LIVE_MODEL / GEMINI_EMBEDDING_MODEL |
| 10D RAG | No embeddings or vector store | Gemini embedding key; **Supabase project credentials** (pgvector) | Supabase URL + service-role key (server-side only) |
| 10E voice | No Gemini Live session | Gemini key with Live API access | same key |
| 10F Space-Track | CelesTrak only | Space-Track account and terms acceptance | account (operator decision) |
| 10G authorised current CDMs | No authorised feed | authorised data source | operator-authorised CCSDS CDMs (upload path can be built and tested with synthetic CCSDS files) |
| 10M auth / RBAC | Role by URL + operator token | **Supabase Auth credentials** | Supabase project |
| 10N cloud deployment | Local/LAN only | billable provisioning requires approval | explicit approval + target (e.g. Cloud Run) |
| Hyperparameter optimisation | fixed parameters | statistical: about 11 positives per split makes validation tuning unreliable | — (documented) |
| Two-laptop hardware tests, RTX 4050 FPS | not measured | hardware access | run `docs/TEST_REPORT.md` checklist |

## 4. Brief requirements that conflict with the current system (need a decision)

- **"No offline database fallback":** VYOMA currently runs without a database, and all mission state lives in the authoritative server. Making Supabase mandatory requires the credentials above.
- **"No offline application mode":** the earlier deployment guide documents offline LAN operation. Under the new brief this becomes "LAN without internet = live monitoring and LLM unavailable, reported explicitly", which is what the code already does.
