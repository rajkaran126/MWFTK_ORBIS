# God's Eye View integration: live spacecraft monitoring in VYOMA

**Reference:** https://github.com/bilawalsidhu/gods-eye-view, inspected at commit
`c4c9ecc3c5ad6a9338bcd416d03473fb12fa6e11` (2026-12-11, "Merge pull request #2321"). It was cloned read-only into an
isolated folder; none of its code was executed.
**Approach:** selective adaptation into VYOMA's existing FastAPI, React, TypeScript and Three.js architecture. No Vue or CesiumJS
application was added, and no completed VYOMA phase was rebuilt.

## 1. What was inspected and what was reused

| Upstream file | Findings | VYOMA use |
|---|---|---|
| `server/providers/space/celestrak.js` | OMM JSON GP proxy, SATCAT CSV, memory + disk cache (GP 6 h, SATCAT 24 h), serve-stale on failure, host-wide hold on 403/429 with Retry-After, per-feed hold on other failures, validation, 16 MB cap | **Policy adapted** in Python: `backend/app/live/celestrak.py`, plus a hard 2-hour minimum re-fetch interval |
| `src/data/spaceProviderRequests.js` | Upstream URLs (`gp.php?GROUP&FORMAT=json`, `satcat/records.php?GROUP&FORMAT=CSV`) | Same endpoints |
| `src/sources/orbitalElements.js` | OMM preferred over TLE (six-digit catalogue numbers); TLE still accepted; malformed records skipped | **Parsing rules adapted**: `backend/app/live/elements.py` (uses `sgp4.omm`) |
| `src/layers/satellites/classify.js`, `classes.js` | Class rules (stations, imaging, nav, telecom, starlink, probes, debris) from SATCAT type and status plus name patterns | **Ported** (simplified, no UCS join): `backend/app/live/classify.py`, MIT notice included |
| `server/providers/space/issTelemetry.js` | NASA ISSLive (Lightstreamer TLCP): item list, update decoding, station-clock signal, year-less time stamp, retry ladder, **off by default** (no terms of use) | **Protocol ported**: `backend/app/live/iss_telemetry.py`, also opt-in |
| `src/layers/satellites/issArticulation.js` | Joint axes: SARJ about the truss axis, BGA about each mast, TRRJ radiators; rate-limited turning | **Axis convention and rate limit reused**; geometry is VYOMA's own procedural model (`frontend/src/rendering/LiveLayer.tsx`) |
| `server/mcp/server.js` | Tool catalogue served over MCP, capped results with a `truncated` flag | **Pattern informed** the SENTINEL tool registry (`backend/app/agent/tools.py`) |
| `src/data/satellites.js`, `satellitePass.js`, layer rendering (Cesium) | Cesium-specific rendering and observer pass prediction | Not reused (Cesium-bound; pass prediction out of scope) |
| `DATA_SOURCES.md`, `LICENSE`, `THIRD_PARTY_NOTICES.md` | MIT covers code only; CelesTrak citation; ISSLive has no terms | Followed: see section 7 |

**Preserved, not duplicated:**
- VYOMA's TEME→J2000 conversion (`orbital_physics/sgp4_prop.py`); the vectorised propagator calls it.
- GMST and Sun/Moon ephemerides (`earth.py`).
- The Earth renderer, camera rig and floating origin.
- The whole SW-5 CDM pipeline, including the 48-hour gate, which is untouched.

## 2. Architecture

```
CelesTrak (OMM + SATCAT) ──► CelesTrak provider (cache · 2 h minimum · stale-serving · throttle hold)
                                   │
                              LiveMonitor  (ONE per server: catalogue + versions, SGP4 states on the UTC clock)
                                   │  1 Hz LIVE_STATE (same seq, same payload to every client)
NASA ISSLive (opt-in) ──► IssTelemetry ─┤
                                   ▼
            MissionSession: operating_mode (simulation | live_monitoring), live_selected, live_track
                                   │  WebSocket
            Space Simulator (laptop 1) ◄────────┴────────► Ground Station (laptop 2)
```

- **Two clocks:**
  - The simulation clock (synthetic scenarios) is held while in live mode.
  - Live mode runs on the UTC monitoring clock: the server's sample time is the reference, and clients extrapolate only between samples.
- **Shared by both laptops:** catalogue identifiers, the catalogue version (`cat-<hash>` of every NORAD id and element-set version), each element-set version (`OMM@<epoch>`), the reference time (`utc`), every SGP4 estimate, the selected spacecraft and its track, the telemetry, the operating mode and the simulation branch (generation). There is no client-side SGP4.
- **Rendering between samples:** markers use linear dead reckoning; the selected object uses two-body propagation, at most 2 s ahead. This is interpolation only.
- **New commands:**
  - `SET_OPERATING_MODE`: operator only.
  - `LIVE_SELECT`: either laptop.
  - `LIVE_REFRESH`: operator only; the provider still enforces the 2-hour minimum.
  - `REQUEST_CAMERA` with `live_follow`.
- **New events:** `MODE_CHANGED`, `LIVE_CATALOGUE`, `LIVE_STATE`, `LIVE_SELECTED`, `UI_NAVIGATE`.
- **REST:** `/api/live/status`, `/api/live/catalogue`, `/api/live/objects/{norad}` (includes the published elements verbatim).

## 3. Scientific separation

| Kind | Label in payloads and UI | Source |
|---|---|---|
| Published orbital data | `published_orbital_elements` | CelesTrak OMM/TLE, with epoch and element-set version |
| Position estimates | `propagated_estimate` | SGP4 (Vallado) at a UTC instant, TEME→J2000 with IAU-76 precession; accuracy note shown |
| Received public telemetry | `public_telemetry` | NASA ISSLive (ISS joints only, opt-in) |
| Historical CDMs | `historical_cdm` | ESA Kelvins; SW-5 pipeline and 48-hour gate unchanged |
| Authorised current CDMs | `authorized_current_cdm` | **Not connected.** Nothing is shown or fabricated |
| Hypothetical simulation | `hypothetical_simulation` | Synthetic scenarios and the digital twin |

**Guarantees:**
- No collision probability or CDM is derived from catalogue data.
- `SIMULATE_CANDIDATE`, `APPROVE_MANOEUVRE` and `ASSESS_DECISION` are **refused in live mode** ("synthetic scenarios only").
- Starting a presentation returns to Simulation mode.
- Switching modes does not touch the simulation objects, generation or conjunction (tested).

**Freshness:**
- Per object: element epoch age, where fresh is under 3 days, aging under 7 days and stale beyond. SGP4 error grows roughly 1–3 km per day in LEO.
- Per feed: source (network, memory, stale or none), age and error.
- Provider throttling status is also shown.

## 4. SENTINEL tool layer (agent-ready, no agent yet)

`backend/app/agent/tools.py` and `/api/agent/tools` (GET returns the declarations plus Gemini-ready `functionDeclarations`).

| Tool | Kind | Returns |
|---|---|---|
| `get_catalogue(query?, spacecraft_class?, limit?)` | read | identifiers, class, element-set version, freshness, `truncated` |
| `identify_spacecraft(query)` | read | best matches: exact NORAD, name or COSPAR first, then prefix, then substring |
| `get_estimated_state(norad_id)` | read | SGP4 estimate now: ECI, latitude/longitude, WGS-84 altitude, speed, accuracy note |
| `get_data_freshness(norad_id?)` | read | element age, or catalogue and feed status |
| `get_public_telemetry(norad_id)` | read | ISS joints if enabled and live; otherwise says plainly that none is available |
| `get_data_provenance()` | read | data kinds, attribution, what is **not** available |
| `select_spacecraft(norad_id)` | action | `LIVE_SELECT` on both laptops |
| `track_spacecraft_camera(norad_id)` | action | `LIVE_SELECT` + `REQUEST_CAMERA live_follow` |
| `navigate_workspace(page)` | action | `UI_NAVIGATE` (the ground station changes page) |

**Rules:**
- Arguments are validated: types, enums, required fields, no extra fields.
- Read tools return the engines' numbers, and the test asserts equality with `LiveMonitor.estimate`.
- Actions run through `MissionSession.handle()` as ground-station commands, so all checks and audit-log entries apply. Over REST they need `X-Operator-Token`.
- Actions are limited to selection, camera and navigation. No manoeuvre, approval or presentation control is exposed.

**Gemini Live itself is not implemented yet** (your decision). Wiring it means passing `gemini_function_declarations()` to the
model, then executing returned calls with `POST /api/agent/tools/{name}`. The key would stay server-side in `.env`.

## 5. GPU visualisation (Space Simulator)

- **Markers:** a single `THREE.Points` object holds every catalogue object (one draw call). Each is a round, anti-aliased, outlined marker with a **fixed on-screen size** (6 px; 12 px when selected), coloured by class, and hidden behind the Earth (logarithmic depth). A legend in the simulator explains the colours. *(Revised after user feedback: the first version used flat octahedrons scaled with camera distance and had no legend.)*
- **Level of detail:** models are always at true physical size and never enlarged. The selected object's marker hands over to its model within 3 km of the camera.
- **Selected object:** orbit track (an SGP4 forecast of one orbit, computed on the server), plus a model when the camera is close. The ISS uses a procedural model (truss, 8 solar wings, radiators) articulated from ISSLive joints when telemetry is live (rate-limited to 10°/s), otherwise a **labelled nominal pose**. Other objects use a neutral generic stand-in, never a specific spacecraft's likeness.
- **Free camera:** the focus is also locked to its target. Smoothing a moving live target left the ISS more than 1 km off-centre at the 1 km preset (found during the UI fix).
- **Live follow:** camera mode 9 (`live_follow`) tracks the selected object. Its focus is locked to the authoritative position; smoothing a 7.7 km/s target lagged by about 100 km and cut inside the orbit (found and fixed during verification).
- **Live orientation:** Earth rotation, Sun and Moon come from the live UTC sample.
- **Unchanged:** the homepage, Earth environment, ground-station design and synthetic-simulation rendering. Live elements appear only in live mode.

## 5b. Presentation features ported from God's Eye View's satellite layer (behaviour re-implemented)

These features were added after the user asked for the simulation features "of great potential to present", excluding flight/vehicle layers, Earth textures and satellite models (VYOMA keeps its own).

| God's Eye View feature (module) | VYOMA implementation | What it shows |
|---|---|---|
| Orbit direction chevrons (`orbitChevrons.js`) | `rendering/LiveExtras.tsx OrbitRing`: instanced cones at uniform orbital-time steps of the server's SGP4 track, constant on-screen size | prograde/retrograde direction at a glance |
| Orbits behind the Earth (`orbits.js`, `orbitsBehindEarth` tests) | per-vertex dimming of track segments whose line of sight passes inside the Earth sphere | depth: which part of the orbit is on the far side |
| Click selection (`interaction.js`, `clickSelect` tests) | `ClickSelect`: screen-space pick of the nearest marker within 12 px, sent as `LIVE_SELECT` (server-authoritative, both laptops follow) | point-and-select in 3-D |
| Nearest positions (`nearestPositions` tests) | `live/proximity.py nearest` (cKDTree over the shared SGP4 states, 1 Hz) + `ProximityLines` coloured by distance | the closest catalogued objects right now, with relative speed |
| Sensor / footprint (`sensors.js`) | `GroundTrack`: nadir line and the coverage footprint (Earth-central angle for 10° minimum elevation). No imaging-sensor pack is used | where the spacecraft can see / be seen |
| Pass prediction (`src/data/satellitePass.js`) | `live/proximity.py passes`: SGP4 elevation scan, bisection rise/set, bounded peak, cylindrical-shadow sunlit flag; observer configurable (`VYOMA_GROUND_STATION_*`) | next passes over the ground station |
| Stale data (`stale` tests) | stale element sets drawn dimmer and smaller | data-quality at a glance |
| — (VYOMA addition for SW-5) | `live/proximity.py upcoming`: 24 h vectorised-SGP4 screening of the selection against the catalogue + Brent refinement; docked/co-located objects separated; hits drawn red | upcoming close approaches from public data (preliminary, no Pc, no CDM) |

**Motion and globe controls (adapted from God's Eye View):**
- **Satellite motion** (`layers/satellites/motion.js`): VYOMA now uses the same third-order Taylor dead reckoning between server SGP4 samples. Each marker moves as r + v·t + a·t²/2 + j·t³/6, with two-body acceleration a = −μr/|r|³ and jerk j = −μ(v/|r|³ − 3(r·v)r/|r|⁵). Upstream measured this to stay within metres of SGP4 for a minute; VYOMA's samples are 1 s apart. Code: `rendering/LiveLayer.tsx`.
- **Globe controls** (upstream: Cesium camera handling plus `cameraVerbs.js`, `cameraGroundGuard.js`), re-implemented on three.js in `rendering/OrbitalScene.tsx GlobeControls`:
  - zoom toward the cursor on the Earth;
  - rotate, pan and zoom speed scaled by altitude;
  - a ground guard keeping the eye at least 30 km above the surface;
  - long inertia;
  - an eased fly-to on a new selection, and a whole-globe start when targeting the Earth;
  - any pointer, wheel or touch input cancels an automatic motion (upstream's "cancelFlight reflex").
- **Verified in the browser:**
  - Targeting the Earth flew to 12,756 km.
  - Scrolling zoomed toward the cursor point.
  - The guard held at 31.9 km.

Measured on real CelesTrak data (848 objects):
- k-NN takes 7.6 ms.
- 24 h screening takes about 2.0 s.
- Passes take 0.1 s.
- The ground track takes 14 ms.

Example results: HST against the catalogue gave COSMOS 1975 at 15.27 km and 24.74 km, COSMOS 1536 at 27.59 km and SWARM B at 47.60 km. The ISS screen correctly lists 8 docked vehicles and modules as co-located instead of as approaches.

**Defects found and fixed:** docked objects first appeared as 0 km "conjunctions" at every sample, which also made screening take 15.9 s; chevrons first used a fixed 110 km size.

## 6. Validation and measured results (development PC, 2026-12-12)

| Check | Result |
|---|---|
| Genuine data retrieval | 6 CelesTrak groups (stations, visual, gps-ops, weather, science, geo) → **848 objects**, catalogue `cat-aeb3af2f93`; SATCAT joined; 837 fresh, 6 aging, 5 stale |
| OMM and TLE parsing | Same elements in either format give the same state to < 1 m; malformed records skipped (tests) |
| SGP4 reference accuracy | Vallado 2006 case 00005 at t = 0: TEME position within 1e-6 km, velocity within 1e-8 km/s (test) |
| Frame consistency | Vectorised path equals VYOMA's existing `TleObject.state_eci` to < 1 m; geodetic altitude correct at pole and equator. The J2000 z-axis lies 0.15° from the 2026 pole: precession is applied (test) |
| Plausibility (live) | ISS at 418.9 km, 7.667 km/s (published orbit ≈ 51.63°, 15.50 rev/day) |
| Data freshness | Per-object, per-feed and throttling status shown on the ground station, in the simulator HUD and in the tools |
| Provider failure handling | Mocked CelesTrak: TTL, 2-hour minimum, stale-serving when offline, disk cache survives restart, 429 holds every feed, garbage rejected, invalid group refused (tests) |
| ISS telemetry | TLCP decoding (unchanged, `^n`, `#`, `$`, percent-encoding) and year rollback tested. **Live feed not exercised**: it stays opt-in until you choose to enable it |
| Two-client sync | Same `seq` and identical `LIVE_STATE` payload on both clients (test). Browser: both laptops showed ISS 418.9 km, 7.667 km/s, 43.01°/−3.95° at 07:15:08 UTC |
| Gemini function calling | Declarations validated against the function-declaration schema; validation and execution tested. **No Gemini model call** (agent not built; no API key) |
| Live / simulation isolation | Live mode refuses twin and decision commands; simulation fingerprint, generation and conjunction unchanged (test) |
| Rendering performance | Live mode, 848 objects + ISS model: **60.0 FPS average, 59 FPS minimum, p99 17.2 ms**, 0 % frames > 33 ms (Intel UHD, 1246×734, app pane). **RTX 4050 not yet measured** |
| Backend cost | Catalogue build from cache 236 ms; SGP4 for 848 objects 0.69 ms (p95 1.0 ms); LIVE_STATE build 0.61 ms, 46.6 KB per second per client; ISS one-orbit track 0.85 ms; catalogue entries 429 KB (sent on mode change, snapshot or refresh) |
| Test suites | pytest **94 passed** (11 new in `tests/backend/test_live_integration.py`); vitest 26 passed |

## 7. Licensing and attribution

- Adapted code carries file headers naming the upstream file and commit. The full MIT notice is in `/THIRD_PARTY_NOTICES.md` and in `live/classify.py`.
- **Not copied:** upstream branding, its ISS and Tiangong glTF models, the UCS database, the TeleGeography, OSM and FIRMS datasets, and the amateur "classified" element sets.
- CelesTrak is cited in the UI (Live Monitoring → Data provenance) and in the docs. ISSLive is opt-in because it publishes no terms.

## 8. Original VYOMA contributions in this extension

- The authoritative live monitor: one SGP4 evaluation shared by all clients, catalogue versioning, operating modes and isolation from the simulation branch.
- Vectorised SGP4 with VYOMA's frame chain; pole-safe WGS-84 geodetic conversion.
- The live/simulation command guards and the presentation interaction.
- The SENTINEL tool registry, its validation and its audit-logged UI actions.
- The Live Monitoring workspace, the simulator live layer, the procedural articulated ISS model and the live-follow camera.
- The tests, measurements and this document.

## 9. Configuration (`.env`)

```
VYOMA_LIVE_GROUPS=stations,visual,gps-ops,weather,science,geo
VYOMA_LIVE_STATE_HZ=1
VYOMA_ISS_TELEMETRY_ENABLED=false     # opt-in: the feed publishes no terms of use
VYOMA_LIVE_AUTOLOAD=true              # tests set false: they never contact providers
```

## 10. Known limitations

- Joints come only from ISSLive. When it is off or has no signal, the ISS shows a nominal pose; there is no Sun-tracking estimate like upstream's.
- Canadarm2 is not modelled.
- Live mode uses one shared selection per session; there are no per-user views.
- The catalogue is sent whole (429 KB). For the `active` group (about 10,000 objects), send it in chunks.
- Pass prediction for a ground observer (upstream `satellitePass.js`) is not integrated.

## 7. Live collision monitor (simulator rework)

The simulator now starts in live monitoring (`VYOMA_DEFAULT_MODE=live_monitoring`; tests use `simulation`). Behaviour follows
God's Eye View's satellite handling: click a dot to open it and track it, the orbit is drawn through the object's live position,
and the globe turns under drag. Its hosted app requires a Google sign-in, so this is based on its public source, not a live session.

| Area | Behaviour |
|---|---|
| Tracking | Satellite follow is part of Globe, as in God's Eye View. Clicking a satellite selects it, flies the camera there in about 2 s and tracks it. Esc or "Stop tracking" flies back out to the whole Earth, and any input cancels a flight. While tracking you can orbit, swipe and zoom from 4 m out to the whole Earth (~1.3× per wheel notch). Objects behind the Earth cannot be picked. |
| Model size | Same idea as Cesium's `minimumPixelSize`: the model is at true size up close and is enlarged just enough to stay 56 px tall when zoomed out, up to ×20,000; beyond that it is shown as its dot. The HUD shows the enlargement factor and says "not to scale". |
| Cameras (superseded by the tracking row) | 1 Globe, 2 Satellite follow, 3 Conjunction inspection, 4 Manoeuvre comparison (hypothetical). Cinematic, free, network and the graphics selector were removed. Legacy camera names from older server cues map to these. |
| Controls | Damping-free orbit controls in every mode. A trackpad two-finger swipe (wheel event with fractional or sideways delta) rotates; a pinch (ctrl+wheel) and a notched mouse wheel zoom. The globe auto-rotates after 4 s idle. |
| Selection | Clicking a dot selects it and switches to follow. Payloads appear as the Blender VYOMA model and rocket bodies as the Blender rocket body, both at true size. Shift-click builds a 2–4 object inspection set. |
| Alignment | The camera, markers, model, orbit arc, nadir line and proximity lines all use one per-frame timestamp. The camera previously read last frame's position, which put it about 120 m behind at 60 fps and kilometres behind when frames were slow. Close-range lines are drawn relative to the satellite. A local ±10 min two-body arc with quadratic sampling replaces the coarse ring, whose chords sag up to about 1 km, while the camera is within 300 km. |
| Debris | The live catalogue adds CelesTrak's `iridium-33-debris` and `cosmos-2251-debris` groups (real fragment clouds). The catalogue grows from 848 to 1,538 objects; rocket bodies and debris go from 128 to 818. |
| Inspection | `LIVE_INSPECT` computes the pairwise SGP4 closest approach over 24 h for 2–4 objects. It uses a 30 s grid, and every local minimum that could hide a closer approach is refined with bounded Brent. Results show miss distance only: no covariance and no Pc. |
| What-if | `LIVE_WHATIF` (operator only) seeds a DOP853 + J2 twin from both objects' current SGP4 states and checks the twin against SGP4, flagging it as not representative if they differ by more than 2 km. SLSQP then finds the minimum delta-v for the separation target. Every result reports "no burn needed" or "no feasible burn within limits" explicitly. The what-if is hypothetical and never commands a spacecraft. |

Example (real catalogue, 2026-12-12): HST, COSMOS 1975 and COSMOS 1536 give a closest pair of COSMOS 1975 / COSMOS 1536 at
5.41 km. With a 10 km target the what-if needs 0.090 m/s, and the twin and SGP4 agree within 0.42 km.
