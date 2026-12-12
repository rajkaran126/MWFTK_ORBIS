# ORBIS — Development Progress

Status values: PASS (verified), PARTIAL (built, not fully verified), BLOCKED, PENDING.

## Phase 00 — Foundation — PASS (with one PARTIAL item)

Verified 2026-12-10 on the dev machine (Windows 11, Python 3.13.7, Node 26.3).

| Acceptance criterion | Result | Evidence |
|---|---|---|
| Frontend starts | PASS | `npm run dev` serves :3000; `tsc -b` clean |
| Backend starts | PASS | uvicorn :8000, JSON structured logs |
| Health / readiness endpoints | PASS | `/api/health` ok; `/api/ready` reports per-component status |
| Application routes exist | PASS | all 10 routes render (vitest + live browser) |
| Database configuration verified | PARTIAL | Migration written; `/api/ready` reports `not_configured` honestly. **Not applied**: no Postgres/Docker installed, and a SQL-parser check was blocked by Windows Application Control |
| Local network access | PASS (config) | Vite binds 0.0.0.0:3000 and proxies `/api` + `/ws` same-origin; not yet tested from a second physical laptop |
| Secrets excluded from Git | PASS | `.env` gitignored; `.env.example` only |
| Initial automated tests | PASS | backend pytest 5/5, frontend vitest 6/6 |

Live check: a `/simulator` tab and a `/ground-station` tab joined the same session `orbis-default`
and each showed the other as online. Measured heartbeat latency (localhost): ~1.4 ms.

Known limitations / dependencies
- Database not exercised end-to-end until Postgres (Docker or native) or local Supabase is installed.
  Then: set `DATABASE_URL`, run `python scripts/apply-migrations.py`, re-check `/api/ready`.
- Frontend unit tests live in `frontend/src/__tests__` (Vite cannot resolve deps for files outside `frontend/`).
- WebSocket commands are rejected with `COMMAND_REJECTED` until Phase 02.

Suggested commit: `feat: Phase 00 foundation — FastAPI server, mission WS, React routes, DB schema`

## Phase 01 — Cinematic Homepage — PASS (built on the "Planet Jumping" spec)

Revised 2026-12-10 at the user's request: the homepage follows the Planet Jumping spec (exact CSS values,
preloader, canvas mask with fake 3D, travel transition, custom cursor) with only two states:

| State | Title | Background | Portal / travel footage | Opens |
|---|---|---|---|---|
| Mars | SIMULATION | MARS_BG (preloader TO_MARS arrival frame) | TO_EARTH | `/simulator` |
| Earth | WORKSPACE | arrival frame of TO_EARTH | TO_MARS | `/ground-station` |

The portal travels Mars ↔ Earth (both directions). "Enter Simulation" / "Enter Workspace" (and the nav)
open the workspace and join the existing mission session. Facts describe ORBIS, not planets.

Verified in the in-app browser (1440×900, 768×1024, 375×812; the pane forces reduced motion):

| Check | Result |
|---|---|
| Preloader: Mars approach video, thin counter, centred logo (`?intro=1`) | PASS — counter advances with playback; ~2.5 s initial buffer from CloudFront |
| Logo docks; header, list, mask, title, facts reveal | PASS |
| Portal shows screen-locked footage and tilts toward the pointer | PASS (tilt/projection maths unit-tested) |
| Travel Mars → Earth → Mars | PASS — ≈6 s each (transition video at 1.3×); title, "Next: [01]/[02]" and list update |
| Enter → `/ground-station`; homepage cleans up (body classes, media `src`, rAF loops) | PASS |
| No scrollbars at 375 / 768 / 1440 px; title auto-fits beside the facts | PASS |
| Console errors | none |
| Live mission status (server, session, simulator, workspace, sync) | PASS — from the mission WebSocket |
| Media-failure fallback (canvas previews / background) | PASS in jsdom; not tried with the network disabled in a real browser |
| Animated transitions at full motion | PARTIAL — pane forces reduced motion; spec timings implemented, not watched |

Tests: frontend vitest 12/12, backend pytest 5/5.

Notes / limitations
- Media streams from the user-supplied CloudFront URLs. For offline LAN demos, mirror the files and set
  `VITE_ORBIS_MEDIA_BASE`. The footage is not committed; its licence is the team's responsibility.
- Fonts: SF Pro / Aalto via `local()` only; otherwise Arial / Arial Narrow.
- `?intro=1` replays the opening; otherwise it plays once per browser session (skipped under reduced motion).

Suggested commit: `feat(home): Planet Jumping homepage — Mars = Simulation, Earth = Workspace`

## Phase 02 — Central Synchronization Engine — PASS

Verified 2026-12-10. One authoritative session (`orbis-default`) on one FastAPI worker; a 10 Hz tick advances the
shared clock, propagates both objects (two-body, ECI J2000 axes, km / km/s / s) and broadcasts `STATE_UPDATE`.

| Acceptance criterion | Result | Evidence |
|---|---|---|
| Two clients join the same session | PASS | `test_two_clients_receive_identical_state_samples`; live simulator + ground-station tabs |
| Identical timestamps and orbital samples | PASS | 0 / 100 payload mismatches for shared seq numbers (`scripts/measure-sync.py`); tabs both showed T+00:19:50 at 600× |
| Pause / speed / scenario affect both | PASS | sync tests + live (Play, 600× from the ground station → simulator tab) |
| Time acceleration drives physics | PASS | ~600 s sim per wall second measured from server timestamps; scheduled actions applied exactly at their time even at 3600× |
| Refresh does not reset the mission | PASS | test + live: simulator tab reloaded and resumed at the server's T+01:10:00 |
| Reconnection restores state | PASS | server stopped → "reconnecting", "State stale", controls disabled; restarted → auto-reconnect ≈ 7 s (backoff) |
| Duplicate commands rejected safely | PASS | repeated `command_id` returns the original result, `duplicate: true`, nothing re-applied |
| Stale generation / revision rejected | PASS | test |
| Operator role enforced | PASS | simulator role cannot PLAY/seek/load |
| Latency measured | PASS | see below |

Measured (`python scripts/measure-sync.py`, server + both clients on one Windows laptop, localhost):
state rate 9.1 msg/s · broadcast latency median 0.75 ms (p95 1.02) · cross-client skew median 0.15 ms (p95 0.21) ·
command → ACK 0.7–1.2 ms · command → other client's CLOCK_UPDATE 1.1–1.4 ms.
**Not yet measured across two physical laptops over Wi-Fi.**

Tests: backend 19 / 19 (physics 6, sync 8, foundation 5), frontend 12 / 12.

Also delivered: `orbital_physics/twobody.py` (universal-variable propagator), three provisional synthetic scenarios
(SYN-A/B/C, constructed to meet at a design TCA), `/ground-station` overview with controls, state readout and
event feed; read-only state readout on `/simulator`.

Limitations
- Mission state is in memory: restarting the server starts a fresh mission (DB persistence pending a database).
- Role is declared by the client's route; operator commands are not yet token-protected (planned with approvals in Phase 06).
- Two-body only; SGP4, perturbations and numerical closest-approach refinement are Phase 03.

Suggested commit: `feat(sync): Phase 02 authoritative mission engine, shared clock, typed commands, reconnection`

## Spacecraft models (Blender) — DONE

Blender 5.3.1 installed via winget. `scripts/blender/build_spacecraft.py` generates two original GLB models
(ORBIS-1 primary, spent upper stage secondary) plus preview renders; see `assets/satellite_models/README.md`.
Two geometry defects found in the first preview (inverted dish, oversized nose ring) were fixed and re-rendered.

## Proposed addition — Onboard vision module

See `docs/VISION_MODULE_PLAN.md`. Not built; awaiting confirmation to add it after Phase 05.

## Agreed design decisions

- **2026-12-10 — AI Prediction page uses a data-driven "X-ray scan" of the DL model (Phase 05).** Rendered in the
  browser from the trained LSTM's real outputs for the event being assessed: hidden-state heat strip per eligible
  CDM, per-message attribution (integrated gradients), risk trend, the 48 h cutoff with post-cutoff CDMs greyed
  out, and readouts (predicted final risk, calibrated P(dangerous), latest-CDM baseline, decision). Exact values
  on hover. Deterministic, offline, reproducible. AI image generation is NOT used for analysis visuals.
  Optional: a server-side LLM (Gemini/OpenAI key kept server-side) may write a plain-language summary of the
  real values, labelled "AI-written summary"; the panel must work without it.

## Phase 03 — GPU Space Simulator — PASS (with PARTIAL items)

Verified 2026-12-10 in the in-app browser (1440×900) on this development laptop: **Intel UHD integrated GPU**
(ANGLE/D3D11) — not the RTX 4050 target, which has not been tested yet.

| Acceptance criterion | Result | Evidence |
|---|---|---|
| Detailed Earth rendering | PASS | NASA Blue Marble (Dec, 5400×2700) day map + Black Marble 2016 (3600×1800) night lights, day/night terminator, ocean glint, atmospheric limb, procedural clouds, Earth rotation (server GMST) and Sun direction (server ephemeris). Credits: `frontend/public/assets/earth/CREDITS.md` |
| Spacecraft models render | PASS | Blender GLBs at true scale in follow/cinematic views; enlarged ×4,000–25,000 elsewhere with a "not to scale" notice |
| Trajectories from the server | PASS | Orbit polylines are the server's `trajectories`; positions are server states interpolated with the same two-body model for display only |
| Camera controls | PASS | 8 modes (keys 1–8): global, network, follow, conjunction, comparison, execution, free (orbit controls), cinematic; damped, log-distance interpolation |
| Ground station commands affect simulator | PASS | ground-station Play @ 60× → simulator clock T+00:01:05 → T+00:03:09 in 2 s; spacecraft moved |
| Same orbital state on both clients | PASS | Shared session (Phase 02 tests); simulator renders only server state |
| Quality settings | PASS | Low/Medium/High/Ultra (DPR, sphere segments, stars, clouds); persisted |
| Numerical propagation tested | PASS | SciPy DOP853 vs analytic < 10 cm/orbit; J2 nodal regression within 3 %; TEME→J2000 matches Vallado Ex. 3-15 within 1 km; SGP4 reference TLE; TCA refinement recovers each scenario's design encounter |
| Performance measured | PASS (this GPU) | High preset: 60.3 FPS avg, min 34–43, p95 frame 22–27 ms (global/network views, 1440×900 emulated) |
| Synthetic scenarios labelled | PASS | HUD banner, object names "(synthetic)", collision probability shown as unavailable |

Also: closest approach computed server-side (coarse scan + bounded Brent; SYN-A: miss 0.180 km at T+2400.0 s,
7.81 km/s) and shown as a marker; velocity vectors; Earth-occluded screen labels; camera-relative (floating
origin) rendering with logarithmic depth; WebGL check + error boundary; `SELECT_CONJUNCTION` implemented.
Tests: backend 26 / 26, frontend 20 / 20.

Limitations / not done
- No NASA cloud layer was available (procedural clouds used). Textures are 5400/3600 px, not 8K. No bloom post-processing (kept off for clarity).
- Fixed during texture install: shader uniforms passed as JSX props were copied by the material, so texture and Sun-direction updates never reached the GPU; materials are now built explicitly.
- Uncertainty regions are not drawn: scenarios have no covariance, so the toggle explains this instead of
  showing a schematic ellipsoid.
- Spacecraft attitude is assumed velocity-aligned (display only). No shadows/eclipse lighting of the models.
- Orbit lines are hidden in true-scale close-up views (polyline chords are ~km off the true path at metre scale).
- Scenarios still use two-body propagation; SGP4 and the J2 integrator are implemented and tested but not yet
  used by a scenario (digital twin in Phase 06 will use the integrator). No TLE-based scenario yet.
- Manoeuvre comparison / execution views exist; candidate trajectories and thruster effect arrive in Phase 06.
- Not yet measured on the RTX 4050 laptop or in Chrome/Edge at full motion.

Suggested commit: `feat(simulator): Phase 03 GPU orbital simulator, TCA refinement, SGP4/J2 propagators`

## Phase 04 — Ground Station Mission Control — PASS

Verified 2026-12-10 in the in-app browser (1440×900) with a simulator tab open alongside.

| Acceptance criterion | Result | Evidence |
|---|---|---|
| Ground station loads from the same application | PASS | `/ground-station/*` in the same React app, same mission connection |
| Compact simulation is synchronized | PASS | Reuses `OrbitalScene` (compact quality: 64 segments, no clouds, DPR 1) on the same server state |
| Operational metrics from backend data | PASS | KPIs derived from session state (objects, conjunction TCA vs sim time, candidates = none) and `/api/ready`; "—" when unknown |
| Shared controls operate | PASS | Persistent control dock (Play/Pause, 1–3600×, scenario, jump to event, timeline, reset); camera request → simulator switched to "conjunction", ACK shown |
| All module workspaces exist | PASS | Overview, Event Logs, Settings implemented; CDM, Prediction, Decision, Digital Twin, Analytics show explicit empty states naming their dependency and phase |
| Connection state accurate | PASS | Top bar: server, simulator peer ("unknown" when disconnected), latency, sim time, rate, model readiness, mode |
| Meaningful empty states | PASS | No placeholder numbers; prediction/decision panels say what will appear and why it is absent |
| No independent ground-station simulation | PASS | Only server state is rendered; telemetry labelled "SYNTHETIC · NOT REAL TELEMETRY" |

Added: live event log (`EVENT_LOGGED` push + `GET /api/sessions/{id}/events`), `REQUEST_CAMERA` operator command
(`CAMERA_REQUESTED` event), conjunction range profile (241 samples) plotted with Plotly (lazy-loaded basic bundle),
simulated telemetry panel with units/frame/provenance and N/A for covariance, collapsible sidebar (persisted),
event-log filter/search/CSV export. Tests: backend 29 / 29, frontend 24 / 24. No console errors on overview or logs.

Limitations
- In development mode React mounts components twice, which logs an extra CLIENT_CONNECTED/DISCONNECTED pair per
  page load; production builds do not do this.
- "Events requiring assessment" = active conjunctions with no prediction yet (no prediction engine until Phase 05).
- Presentation Mode controls are not shown yet (Phase 07); the mode indicator reads "Research".
- Event log persists in memory only (2,000 entries) until a database is connected.

Suggested commit: `feat(ground-station): Phase 04 mission control dashboard, live event log, camera requests`

## Phase 05 — Historical CDM Intelligence and Hybrid AI — PASS (results are weak and noisy; reported as measured)

Verified 2026-12-10. Dataset: ESA Kelvins CAC training set (provenance + SHA-256 in `data/metadata/kelvins_cac_train.md`).
Method: `docs/SCIENTIFIC_METHODOLOGY.md`. Full generated results: `docs/MODEL_EVALUATION.md`.

| Acceptance criterion | Result | Evidence |
|---|---|---|
| Historical CDMs imported | PASS | 162,634 CDMs / 13,154 events; 9,463 with reliable final-risk target |
| Event grouping | PASS | Chronological per event (decreasing time_to_tca) |
| Mandatory 48 h filtering | PASS | `time_to_tca >= 2`; 8,293 eligible events, 1,170 excluded and counted |
| No future information in inference | PASS | Leakage tests: tampering with future CDMs leaves features unchanged; B0 equals latest *eligible* CDM |
| Partitions isolated | PASS | Event-level stratified split, disjointness tested; scaler fitted on training events only (tested) |
| Candidate models trained and compared | PASS | B0, B1 (XGBoost), B2 (GRU), H (cross-fitted hybrid) at 6/5/4/3/2 days on identical event sets |
| Metrics from actual experiments | PASS | Generated from model cards; bootstrap 95 % CIs |
| Versioned artifacts | PASS | `intelligence/trained_models/h*/` + `registry.json` (model ids `orbis-<model>-h<H>`) |
| Inference integrated | PASS | `/api/cdm/*`, `/api/models`, `/api/predict`, `RUN_PREDICTION`; `PREDICTION_READY` broadcast; ~0.4 s per prediction |
| Ground station shows genuine outputs | PASS | CDM Intelligence, AI Prediction (with X-ray scan + TreeSHAP), Risk Analytics, overview history |
| Limitations documented | PASS | Methodology §4 and below |

Test PR-AUC (held-out events; selection on validation PR-AUC):

| Horizon | B0 latest CDM | B1 XGBoost | B2 GRU | H hybrid | Selected (val) |
|---|---|---|---|---|---|
| 6 d | 0.084 | 0.126 | 0.296 | 0.292 | B1 |
| 5 d | 0.070 | 0.062 | 0.150 | 0.092 | B1 |
| 4 d | 0.160 | 0.074 | 0.136 | 0.085 | H |
| 3 d | 0.143 | 0.113 | 0.131 | 0.108 | H |
| 2 d (48 h) | 0.249 | 0.330 | 0.244 | 0.146 | B2 |

Honest reading
- Only ~11 dangerous events per test set: confidence intervals are wide and overlap (48 h: every model's CI spans
  roughly 0.1–0.6). No model is conclusively better than the latest-CDM baseline.
- Validation-based selection does not transfer reliably: at 4 d and 3 d the selected hybrid scores **below B0** on
  test; at 48 h the selected GRU is ≈ B0 while XGBoost scored highest. The hybrid architecture is not shown to help.
- The selection rule was fixed before seeing test results and has not been changed after; improving it (e.g. repeated
  cross-validation for selection, or more positive events) is future work, not a reason to re-pick on test.
- Tests: backend + intelligence 38 / 38 (6 synthetic leakage tests, 3 real-artifact tests), frontend 24 / 24.

Suggested commit: `feat(intelligence): Phase 05 CDM pipeline, B0/B1/B2/hybrid models, inference API and AI workspaces`

## Simulator enhancement — real sky and Moon (2026-12-10, user request)

- Background: NASA SVS Deep Star Maps 2020 (Gaia DR2/Hipparcos-2/Tycho-2) as an equirectangular background in the
  scene's J2000 frame, so stars and the Milky Way sit at true RA/Dec. Converted from the 36 MB HDR EXR to a 2.85 MB
  8-bit sRGB JPEG (`scripts/convert-starmap.py`) because decoding the EXR stalled the browser for several seconds.
  `?sky=off` falls back to the procedural starfield.
- Moon: server low-precision lunar ephemeris (Astronomical Almanac) in the orientation payload; rendered at true size
  and distance, lit by the Sun (correct phase), near side toward Earth, NASA LROC 2025 colour map.
  Tests: full moon 2024-01-25 elongation > 174°, new moon 2024-02-09 < 6°, distance 350–410 thousand km.
- Assets fetched and verified by `scripts/fetch-assets.mjs` (size + signature); credits in `frontend/public/assets/*/CREDITS.md`.
- **Not measured:** frame rate with the star map. Measurements in the in-app browser were throttled (≈2.7 FPS with the
  sky both on and off, i.e. throttling, not the sky), because the app window was not in view. Earlier High-preset runs
  with the window visible gave ~60 FPS without the star map. Needs a check with the window visible.

## Simulator enhancement — free camera and cinematic director (2026-12-10, user request)

- **Free camera:** orbit / pan / zoom (OrbitControls) around a chosen target that is *followed* via the floating
  origin — selected spacecraft, secondary object, Earth, or the closest-approach point. One-click distance presets
  (30 m, 1 km, 100 km, 2,000 km, 30,000 km) and faster wheel zoom cover metre-to-planet scales. Spacecraft scale adapts
  to viewing distance (true size within ~400 m, enlarged beyond, max ×25,000) and the HUD always states the scale.
- **Cinematic:** a director cycling eight shots with hard cuts — low chase, side tracking, top-down over Earth, fly-by,
  solar-array close-up, Earth-limb wide (×40), conjunction overview (×4,000), orbit overview (×25,000). Shot name and
  enlargement are shown in the HUD. Camera choreography only; object states remain the server's.
- Fixed while testing: conjunction/comparison views built their frame from the primary's *current* position, which
  put the camera on the wrong side when the primary was far from the closest-approach point; they now use a frame at
  that point. Orbit lines now show whenever objects are enlarged (×50+), including during cinematic shots.
- Verified in the in-app browser: shot cuts at 0/7/14/20 s…, Earth-limb and conjunction-overview framing, free camera
  at 28 m (true scale) and 2,000 km preset (auto-enlarged). Frame rate not measurable (pane throttled).

## Phase 06 — Intelligent decisions and orbital digital twin — COMPLETE

**Decision Center** (`backend/app/decision_engine/policy.py`, `/ground-station/decision`)
- Outcomes MANOEUVRE_ASSESSMENT / NO_MANOEUVRE / HUMAN_REVIEW from a configurable `MissionPolicy`, which covers:
  - the predicted final reported risk against the −6 threshold;
  - the calibrated P(dangerous);
  - data quality (eligible CDMs, and whether covariance is available);
  - model availability;
  - a confidence requirement (the selected model's test PR-AUC must be ≥ 0.20, otherwise the model is advisory only);
  - Pc thresholds (1e-4 to manoeuvre, 1e-7 for no action).
- Missing data, a probability between the two thresholds, or disagreement between the evidence sources escalates to HUMAN_REVIEW. Every decision says "Recommendation only — not an execution authorisation".
- A model prediction linked to a synthetic scenario is labelled **illustrative**, because synthetic scenarios have no CDM history.
- Explainability: TreeSHAP for the linked prediction, plus the feature kind (engineered or learned embedding), the model version, test PR-AUC and the calibration method. The page states that SHAP does not establish causation.
- Default outcomes: SYN-A → MANOEUVRE ASSESSMENT (Pc 3.95e-4), SYN-B → NO MANOEUVRE (Pc ≈ 0), SYN-C → HUMAN REVIEW (no covariance).

**Collision probability** (`orbital_physics/collision_probability.py`)
- Method: 2-D short-encounter Gaussian, by quadrature over the hard-body disc in the encounter plane.
- It is computed only when covariance and object sizes exist. SYN-A and SYN-B carry synthetic, labelled covariance with a 15 m hard-body radius; SYN-C has none.
- Otherwise the UI shows "Collision probability unavailable — insufficient physical inputs." A miss distance is never converted into a probability.

**Orbital digital twin** (`digital_twin/twin.py`, `/ground-station/digital-twin`)
- The twin clones the primary at the burn time and applies a delta-v in RTN. It propagates with SciPy DOP853 using the same two-body force model as the authoritative state, and propagates the secondary consistently. It then refines the closest approach and compares original against revised.
- It returns every field listed in 11.4, including the state fingerprint used as the initial-state reference.
- Constraints:
  - valid initial state and burn window;
  - numerical stability (agreement with the analytic solution < 1 m, energy drift < 1e-9);
  - delta-v budget (1 m/s per burn, 2 m/s in total);
  - separation ≥ 2 km;
  - perigee ≥ 300 km;
  - semi-major-axis change ≤ 10 km.
- Measured on SYN-A:

  | Candidate | Result |
  |---|---|
  | +0.6 m/s in-track at T+120 s | Validated; miss 0.180 → 2.985 km |
  | +0.1 m/s at T+600 s | Rejected (separation 0.189 km; Pc rises to 1.9e-3) |
  | +3 m/s | Rejected (delta-v budget) |

  These outcomes are computed live; none are hard-coded.

**Authorization and execution**
- APPROVE_MANOEUVRE checks:
  - ground-station role;
  - operator token (`ORBIS_OPERATOR_TOKEN`, constant-time compare);
  - session;
  - candidate ID;
  - bound generation;
  - validated status;
  - state fingerprint;
  - burn time still in the future;
  - no other approved burn pending.
- Duplicate or stale approvals are refused. A seek or scenario load invalidates candidates; an executed burn invalidates the remaining candidates.
- An approved burn is a `ScheduledAction` applied at its exact sim time. It updates the authoritative state, after which the server reassesses the conjunction and re-decides. `MANOEUVRE_EXECUTED` sends a full snapshot, so both laptops resync.
- The executed miss equals the twin's prediction (test tolerance 1 m). No real spacecraft command exists.
- Simulator: dashed candidate orbits (green valid, red rejected, blue approved) and a digital-twin HUD.
- Analytics: decision history, candidates and executions.

**Verification**
- Tests: pytest 50/50 (new `tests/backend/test_phase06.py`), vitest 24/24, tsc clean.
- Browser: decision outcome; three candidates; wrong token refused; correct token approved; burn executed at T+120 s; ground station and simulator both show the miss going from 0.180 to 2.985 km.

**Limitations**
- The decision recorded at server start can predate model loading (it then notes that the models are not loaded). Press "Assess decision" to re-evaluate.
- Candidate lines are only visible when objects are drawn enlarged (camera scale > ×50), like the orbit lines.
- Two-body force model in both the twin and the authoritative state (J2 is available in `numerical.py` but not used, to keep the two consistent).

Suggested commit: `feat(phase-06): decision center, Pc, orbital digital twin, operator approval and simulated execution`

## Phase 07 — 150-second cinematic presentation mode — PASS

**Server-owned state machine** (`backend/app/presentation/director.py`): READY → INTRO → CONJUNCTION → PREDICTION →
CANDIDATE_VALIDATION → AWAITING_APPROVAL → SIMULATED_EXECUTION → RESULTS → ALTERNATIVE_SCENARIOS → COMPLETE. The simulation
loop advances stage timers; clients only display (`PRESENTATION_STAGE_CHANGED`) and follow server camera cues
(`CAMERA_REQUESTED`: global → follow → conjunction → comparison → execution → follow → network → cinematic). No client timers.
It uses the normal engines: session physics, digital twin, prediction service and decision policy. There is no separate demo code path.

**Start / preload** (`START_PRESENTATION`, operator token): every item is timed and shown.
- Deterministic demo-event selection: the first held-out dangerous test event that the deployed 2-day model flags. This is disclosed on screen as a showcase choice.
- Genuine inference warm-up at the 48-hour gate. The run is labelled as a fallback if models are unavailable.
- All three scenarios are preloaded on independent sessions, plus a digital-twin dry run, a database check (optional) and a check of client roles.
- Then Scenario A is reset to a **fresh generation**, so a restart invalidates old candidates and approvals.

**Stages**
- **Prediction:** publishes the prediction and assesses the decision with the illustrative link.
- **Candidate validation:** computes candidate A (+0.1 m/s) and candidate B (the first of +0.6 / 0.8 / 1.0 m/s that passes). The burn is 100 s after the stage starts. All outcomes come from numerical calculation.
- **Awaiting approval:** holds indefinitely with the clock paused. "Next" is refused, and nothing auto-approves. The judge's
  button sends `APPROVE_MANOEUVRE` with the run id. It is accepted only from the ground-station role, in this stage, for the presented candidate of this run; the operator authenticated with the token at start. All Phase 06 checks still apply.
- **Execution:** clock at 10×. The scheduled burn applies to the authoritative state and the stage advances 6 s later.
- **Alternatives:** decisions for SYN-B and SYN-C are computed on independent sessions.
- **Finale:** the summary, then the measured duration (active and wall time, plus time spent waiting for the judge). The timer freezes when the run finishes.

**Controls:** start, pause/resume (freezes the stage timer and clock), next stage, restart (fresh generation), exit to Research Mode. A discreet stage timer is shown on both laptops. Research commands (load/reset/seek) are refused while a presentation runs.

**UI**
- Ground station → **Presentation Mode** page: stage timeline, presenter narration, readiness table and stage content (dashboard, conjunction, historical prediction next to the synthetic recommendation, candidate A/B cards, the pulsing **AUTHORISE SIMULATED MANOEUVRE** button, before/after results, alternatives, and the final reveal with summary).
- Simulator: stage caption and timer, "awaiting authorisation" indicator, a thruster plume plus a cyan Δv arrow on execution, candidates in cyan (rejected in red) against the purple original orbit, and a ORBIS reveal.

**Verified**
- pytest `tests/backend/test_phase07.py`: full run with a 30 s judge hold, pause, restart and generation invalidation, research commands blocked. Vitest timer test.
- Live browser run with two tabs (simulator and ground station on one PC):
  - Every preload item OK except the database (not configured).
  - Demo event 294: orbis-b2-h2 → log10 −5.82, P(dangerous) 0.13 (flagged); decision MANOEUVRE ASSESSMENT.
  - Candidate A rejected (separation); candidate B validated.
  - "Next" refused during the hold.
  - Judge approval executed at T+00:02:30: miss 0.180 → 2.896 km, matching the twin's prediction (2.896 km).
  - SYN-B → no manoeuvre, SYN-C → human review.
  - **Measured 149.6 s active (target 150 s), including 16.1 s waiting for the judge.**
  - Simulator camera and caption followed every server stage.

**Limitations**
- Measured on one PC with two tabs. Two-device timing belongs to Phase 08.
- When the stage sits in a background tab, the browser pauses rendering, so the 3-D view catches up when shown.
- The demo event is chosen because the model flags it. This is a showcase choice, not an accuracy claim.

Suggested commit: `feat(phase-07): server-driven 150-second presentation mode with judge-authorised simulated manoeuvre`

## Phase 08 — Integration, testing and deployment — PASS (with items that need the real two-laptop hardware)

- **Scientific gap tests** (`tests/physics/test_phase08_science.py`):
  - collision probability equals the Rayleigh closed form at zero miss and density × area for a small body, and is refused without inputs or at low speed;
  - RTN↔ECI round trip;
  - inclusive decision thresholds;
  - calibrators monotone and bounded, with a serialisation round trip;
  - trained artifacts match the feature code.
- **End-to-end WebSocket sync** (`tests/synchronization/test_phase08_e2e.py`): candidate, approval and execution arrive on both clients with the same sequence number and payload; duplicate approval refused; the simulator role cannot approve; prediction broadcast; presentation start and restart give both clients a fresh generation.
- **Benchmarks**:
  - `scripts/benchmark.py` measures in-process engine timings plus the live server: state rate, broadcast latency, cross-client skew, payload mismatches, command round trip, disconnect detection, process memory and CPU via `/api/system/metrics`.
  - The simulator's `?bench=N` mode measures avg and min FPS, the frame-time distribution, the renderer, heap use and validity (tab visible), and stores the result via `POST /api/benchmarks`.
- **Hardening**:
  - private-network-only ASGI guard for HTTP and WebSocket;
  - readiness reports the operator token (warning on the default) and the network policy;
  - safe single command retry with the same `command_id`;
  - LAN address detection by default gateway, plus profile, firewall and token warnings in `start-orbis.ps1`;
  - `psutil` added.
- **Docs**: [TEST_REPORT.md](TEST_REPORT.md) (coverage map, measured results, manual two-laptop checklist) and [DEPLOYMENT.md](DEPLOYMENT.md).
- **Results**:
  - pytest 83 passed, vitest 26 passed.
  - Dev PC: candidate validation 29 ms, inference 136 ms mean, broadcast latency 0.94 ms, skew 0.18 ms, 0/101 mismatches, disconnect detected in 2.1 ms.
  - Simulator 59.6 FPS average (minimum 44) on Intel UHD in the app pane.
  - Presentation 149.6 s.
- **Not yet measured (needs the user's hardware)**: RTX 4050 FPS at High and Ultra, GPU memory, the two-laptop checklist and cross-machine round trip.
- **Bug found while testing**: an early benchmark measured disconnect detection as 10 s. That was the client library's polite close timeout; an abrupt drop measures 2.1 ms. The CPU sampler also needed a persistent process object.


## Extension — God's Eye View integration (live monitoring) — PASS (agent model and RTX measurement pending)

See [GODS_EYE_VIEW_INTEGRATION.md](GODS_EYE_VIEW_INTEGRATION.md).

- Upstream commit pinned: `c4c9ecc3`.
- **Built:** CelesTrak OMM/SATCAT provider with compliant caching; vectorised SGP4 in ORBIS's frame; classification port; opt-in ISSLive relay; authoritative live monitor (UTC clock, catalogue versions, 1 Hz shared states); operating modes isolated from the simulation branch; LLUVIA tool layer (agent formerly SENTINEL); Live Monitoring workspace; simulator live layer (instancing, live follow, procedural articulated ISS).
- **Measured:** 848 real objects; ISS at 418.9 km and 7.667 km/s; SGP4 for all objects in 0.69 ms; 60 FPS with 848 objects on Intel UHD.
- **Tests:** pytest 94, vitest 26.
- **Bugs found and fixed:** geodetic altitude broke at the poles (cos-latitude singularity); live-follow focus lagged about 100 km behind a 7.7 km/s target.
- **Pending:** the Gemini Live agent (awaiting the LLUVIA spec and a key), enabling ISSLive (your decision), and RTX 4050 FPS.

## Change — ORBIS-1 model v2 (Blender)

- `scripts/blender/build_spacecraft.py` rebuilt the primary spacecraft to match the team's reference render.
  It is still fully procedural and original: aluminium bus with seams and rivets, gold MLI bands and piping, imaging camera, parabolic HGA, mast and GPS puck, bright solar arrays, and a nozzle under the bus.
- Preview: `assets/satellite_models/previews/orbis-primary.png` (Cycles, 128 samples, preview-only Earth and stars).
- GLB: 989 KiB. Verified in the simulator at true size.
