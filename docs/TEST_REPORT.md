# VYOMA — Test and benchmark report (Phase 08)

Every number here was **measured**. Targets are labelled as targets. Each result names its machine and conditions.

## 1. Automated test suites

| Suite | Count | Command |
|---|---|---|
| Backend, physics, intelligence, synchronisation (pytest) | **83 passed** | `.\.venv\Scripts\python -m pytest` |
| Frontend (vitest) | **26 passed** | `cd frontend; npm test` |

### 1.1 Scientific coverage (master prompt 14.1)

| Area | Tests |
|---|---|
| Dataset preprocessing, event grouping, partition separation | `tests/intelligence/test_leakage.py` (event-level split, disjoint; chronological split keeps time order; dating recovers a known date) |
| Horizon filtering, information-leakage prevention | `test_gate_keeps_only_cdms_available_at_horizon`, `test_future_cdms_cannot_change_features`, `test_final_risk_target_is_not_an_input`, scaler fitted on training rows only |
| Risk transformations | `test_risk_transform_and_labels` |
| Model artefact compatibility | `tests/physics/test_phase08_science.py::test_trained_artifacts_match_the_feature_code` |
| Model inference | `tests/intelligence/test_inference_artifacts.py` (deterministic, gated, refuses insufficient data) |
| Probability calibration | `test_calibrators_are_monotone_bounded_probabilities` (bounded, monotone, serialisation round trip) |
| Decision thresholds | `test_decision_thresholds` (both Pc boundaries inclusive; missing Pc → human review), Phase 06 outcome tests |
| Collision probability | Pc equals the Rayleigh closed form at zero miss and density × area for a small body; refused without covariance or size, or at low relative speed |
| Reference frames | TEME→J2000 (Vallado example 3-15), RTN↔ECI round trip is orthonormal, GMST at J2000 |
| Orbital propagation | universal-variable two-body (period, energy, momentum, reversibility); DOP853 against analytic; J2 nodal regression against the analytic rate; SGP4 |
| Closest approach | refinement recovers the designed encounter; range profile matches |
| Candidate validation, simulated execution | `tests/backend/test_phase06.py`, `test_phase07.py` |

### 1.2 Synchronisation (14.2): automated simulated clients

These are **not** two-physical-device tests. Two WebSocket clients (simulator + ground station) connect to one in-process server.

| Requirement | Verified by |
|---|---|
| Same session; identical state samples | `test_two_clients_receive_identical_state_samples` |
| Pause/resume, time acceleration, scenario selection | `test_operator_role_required_and_pause_play_sync`, `test_time_scale_drives_physics`, `test_stale_generation_rejected_and_scenario_change_broadcast` |
| Prediction updates | `test_prediction_updates_are_broadcast_to_both` |
| Candidate preview, operator approval, simulated execution | `test_candidate_approval_and_execution_reach_both_laptops_once` (same seq and payload on both clients) |
| Duplicate approval rejected | the same test, plus `test_duplicate_command_is_idempotent` |
| Browser refresh keeps the session | `test_refresh_reconnects_to_same_mission_state` |
| Presentation start and restart | `test_presentation_start_and_restart_sync` (fresh generation on both) |
| Network interruption detected | measured against a **real** server with real sockets (`scripts/benchmark.py`): abrupt TCP drop seen by the other client in **2.1 ms**. The in-process TestClient cannot close one socket while another stays open without blocking, so this case is not in pytest |
| Client-side stale detection and reconnection | provider stale watchdog and exponential reconnect (frontend); safe command retry reuses the same `command_id`, so the server applies it at most once |

### 1.3 Two physical laptops: manual checklist (still to do on the real hardware)

Run `scripts\start-vyoma.ps1 -Prod` on Laptop 1, open the URLs it prints on Laptop 2, then tick each item:

- [ ] Both laptops show the same session ID, scenario and simulation time
- [ ] Pause and play from Laptop 2: Laptop 1 stops and starts
- [ ] 60× and 600×: both clocks agree
- [ ] Load scenarios B and C: both views change
- [ ] Run a prediction: it appears on Laptop 1's log
- [ ] Simulate candidates: dashed cyan or red lines appear on Laptop 1
- [ ] Approve: the burn executes on both; approving twice is refused
- [ ] Refresh Laptop 2 mid-scenario: the same state returns
- [ ] Pull Laptop 1's Wi-Fi for 5 s: Laptop 2 shows "stale" or "reconnecting", then recovers
- [ ] Presentation: run, restart, exit
- [ ] Run `python scripts\benchmark.py --host <laptop1-ip>:3000` **from Laptop 2** and record the command round trip (the cross-machine latency)

## 2. Benchmarks (14.3)

### 2.1 Backend: development PC (Intel, 16 logical CPUs, Windows 11, Python 3.13), 2026-12-12

`python scripts/benchmark.py --host 127.0.0.1:3000` → `data/benchmarks/backend-*.json`

| Measure | Result |
|---|---|
| Two-body analytic propagation | 0.004 ms mean |
| Numerical propagation, one orbit, DOP853 (with J2) | 6.1 ms (8.4 ms) mean |
| Scenario load (A / B / C) | 8.8 / 9.0 / 7.7 ms |
| Candidate validation (digital twin, complete) | 29.1 ms mean, 31.3 ms p95 |
| Model loading (all horizons) | 1.78 s |
| Model inference (2-day horizon, 30 test events) | 136 ms mean, 183 ms p95 |
| State broadcast rate | 9.13 msg/s (configured 10 Hz) |
| Broadcast latency (same host) | 0.94 ms mean, 1.14 ms p95 |
| Cross-client skew | 0.18 ms mean, 0.23 ms p95 |
| Payload mismatches between clients | 0 / 101 |
| Command round trip (ground station → ACK) | 0.91 ms mean |
| Disconnect detection | 2.1 ms |
| Server memory (RSS) / threads | 594 MB / 61 (models loaded) |
| Server CPU while idle-broadcasting | 1.3 % of one core |

Run-to-run variance: an earlier run on the same machine measured roughly 3× slower engine timings (DOP853 21 ms, candidate 87 ms) under background load. Expect this order of variation on a laptop.

### 2.2 Simulator frame rate

Run with `/simulator?bench=30&label=<name>` (3 s warm-up, then 30 s). The run is invalid if the tab is hidden while measuring.

| Machine / conditions | Avg FPS | Min FPS (1 s) | Frame ms p50 / p95 / p99 / max | > 33 ms |
|---|---|---|---|---|
| Dev PC, Intel UHD Graphics (D3D11), High, cinematic camera, 646×734 @ 1.25× (app browser pane) | **59.6** | 44 | 16.6 / 16.8 / 16.8 / 265.8 | 0.11 % |

The display caps the rate at 60 Hz. The single 266 ms frame is a one-off hitch, most likely a shot change. **Still to measure:** the RTX 4050 host laptop, full screen, at High and Ultra.
GPU memory is not visible to web pages; read it from Task Manager → Performance → GPU during the run.

### 2.3 Presentation runtime

| Run | Active time | Waiting for judge | Target |
|---|---|---|---|
| Dev PC, two tabs, 2026-12-12 | **149.6 s** | 16.1 s | 150 s |

## 3. Reliability and security (14.4, 14.5)

| Item | Implementation |
|---|---|
| Frontend error boundaries | Simulator 3-D view and pages (`ErrorBoundary`) |
| Structured logging | JSON logs (`app/core/logging.py`) |
| Database recovery | The database is optional; `/api/ready` reports `not_configured` or an error without blocking |
| Model availability checks | `/api/ready` → models; prediction refused with a reason; presentation falls back, clearly labelled |
| Media-loading fallback | Earth and Moon textures fall back to procedural; homepage videos fall back to canvas |
| WebSocket reconnection, heartbeat, stale indicators | Exponential backoff, 2 s heartbeat, stale watchdog greys out controls |
| Safe retries, idempotent authorisation | One retry with the same `command_id`; server de-duplicates; approval checks status, generation and state fingerprint |
| One-click reset | Reset button (ground-station dock) |
| Secrets server-side, environment variables | `.env` (git-ignored); the operator token is checked server-side in constant time |
| Input validation | Pydantic for REST and WebSocket commands; per-command payload checks; benchmark upload validated and size-limited |
| Role separation | Clock, prediction, candidates and approvals: ground-station role only; approval and presentation start also need the operator token |
| Private network only | ASGI guard on HTTP **and** WebSocket: loopback, RFC 1918, link-local and ULA only (`VYOMA_ALLOW_PUBLIC_CLIENTS=false`) |
| Default-token warning | `/api/ready` → `operator_token: warning`; the start script warns too |
| No duplicate execution | Status machine plus idempotent commands (tested) |

**Known limitations**
- The client's role is declared by its URL. Anyone on the LAN can open the ground station and use clock and scenario controls. Only approvals and presentation start are token-protected.
- In dev mode the Vite proxy hides real client addresses from the guard. Use `-Prod` for the demo.
