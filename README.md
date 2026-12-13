# ORBIS — Predict. Decide. Validate.

Satellite conjunction-risk prediction and mission-control platform for STAR FORGE (Software track, SW-5).
Team MWFTK (Mythical Warriors Forged Through Kaos).

Two browsers (space simulator + ground station) share **one** FastAPI server, **one** authoritative
mission session and **one** simulation clock. All simulated scenarios are synthetic; no real spacecraft
are commanded.

## Setting up ORBIS on your own laptop (for teammates)

Follow these steps in order. They work on Windows (PowerShell); macOS and Linux commands are given where they differ.
Some things are **not on GitHub** on purpose: secret keys, the training data and the trained models. These steps
tell you how to get each one.

### Step 1: Install the tools (once)

| Tool | Version | Where to get it |
|---|---|---|
| Git | any recent | https://git-scm.com/downloads |
| Python | **3.11** (3.11 or newer is required; the team uses 3.11.9) | https://www.python.org/downloads/ (tick "Add python.exe to PATH") |
| Node.js | **20 or newer** (the team uses 26) | https://nodejs.org/ |

Check them in a new terminal: `git --version`, `python --version`, `node --version`.

### Step 2: Download the project

```powershell
git clone https://github.com/rajkaran126/MWFTK_ORBIS.git
cd MWFTK_ORBIS
```

### Step 3: Install the Python and website packages

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r backend\requirements.txt
cd frontend; npm install; cd ..
```

macOS / Linux: `python3 -m venv .venv`, then `.venv/bin/python -m pip install -r backend/requirements.txt`.
(`scripts/start-orbis.ps1` also does this automatically the first time if you skip it.)

### Step 4: Create your settings file (`.env`)

The real `.env` is never shared or put on GitHub, because it holds passwords and keys. Make your own copy:

```powershell
copy .env.example .env        # macOS / Linux: cp .env.example .env
```

Open `.env` in a text editor and fill it in using this table. Only the operator token is needed to start;
everything else can stay empty and that feature simply switches off.

| Setting | What to put | Needed for |
|---|---|---|
| `ORBIS_OPERATOR_TOKEN` | Any secret word you choose (replace `change-me`). You type it on the Ground Station when pairing. | Pairing the two screens (**required**) |
| `ORBIS_GEMINI_API_KEY` | Free key from https://aistudio.google.com/apikey | LLUVIA chatbot (main) |
| `ORBIS_GROQ_API_KEY` | Free key from https://console.groq.com/keys | LLUVIA backup 1 |
| `ORBIS_OPENROUTER_API_KEY` | Free key from https://openrouter.ai/keys | LLUVIA backup 2 |
| `SPACETRACK_IDENTITY`, `SPACETRACK_PASSWORD` | Your **own** free Space-Track.org login (e-mail and password; sign up at https://www.space-track.org/auth/createAccount). Do not share logins: Space-Track's rules forbid it. | Current Conjunctions page and the debris watch colours |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | Either ask the team lead for the team project's URL and secret key (send privately, never in chat groups or GitHub), or create your own free project at https://supabase.com (see Step 8). | Saving the mission log between restarts |
| `DATABASE_URL` | Leave empty (only used for a plain PostgreSQL database when Supabase is not set). | — |
| All other settings | Keep the values from `.env.example`. | — |

You need at least one of the three LLUVIA keys for the chatbot to work; with none, the chatbot shows "unavailable".
Never put real keys in `.env.example`, in code, or in a commit.

### Step 5: Get the training data (not on GitHub, about 225 MB)

1. **ESA Kelvins collision-avoidance dataset.** Open https://kelvins.esa.int/collision-avoidance-challenge/data/,
   download `train_data.zip`, unzip it and put `train_data.csv` in `data/raw/kelvins/`
   (so the file is `data/raw/kelvins/train_data.csv`). Details and checksums: `data/metadata/kelvins_cac_train.md`.
2. **Space-weather record** (used to put the events in time order):
   ```powershell
   .\.venv\Scripts\python scripts\fetch-space-weather.py
   ```
   This writes `data/raw/space_weather/SW-All.csv`.

### Step 6: Train the AI models (not on GitHub)

```powershell
.\.venv\Scripts\python scripts\train-models.py          # all horizons: 6, 5, 4, 3 and 2 days
.\.venv\Scripts\python scripts\phase09-analysis.py      # decision policy, confidence labels, drift checks
```

Run them in this order; the second one needs the models from the first. They write `intelligence/trained_models/`
and `data/processed/`. The analysis step alone takes a few minutes. Without these steps the website still runs, but
the AI Risk Prediction, Decision Center and Risk Analytics pages show that the models are not available.

Shortcut: instead of training, you can copy the folders `intelligence/trained_models/` and `data/processed/` from a
teammate's laptop (USB or a private team drive) into the same places. Do not upload them to GitHub.

### Step 7 (optional): Earth, Moon and star pictures for the 3D view

The Earth and Moon pictures are already in the repository. The star background is optional; without it a generated
starfield is shown. To install it:

```powershell
node --use-system-ca scripts\fetch-assets.mjs                  # downloads the NASA pictures (star map is about 36 MB)
.\.venv\Scripts\python -m pip install OpenEXR pillow
.\.venv\Scripts\python scripts\convert-starmap.py              # turns the star map into a light JPEG
```

### Step 8 (optional): Your own Supabase database

Skip this if you use the team project's URL and key. To make your own: create a free project at
https://supabase.com, then in its **SQL editor** run these two files from `supabase/migrations/`, in this order:

1. `20261210000000_initial_schema.sql`
2. `20261212000000_lock_down_tables.sql`

Then put the project URL and its **secret** key (Project Settings → API keys) in `.env` as `SUPABASE_URL` and
`SUPABASE_SERVICE_ROLE_KEY`. System Settings shows `database ok` when it works.

### Step 9: Start ORBIS

```powershell
.\scripts\start-orbis.ps1          # development: API on :8000 + website on :3000
.\scripts\start-orbis.ps1 -Prod    # demo: one server on :3000 serving the built website (recommended for two laptops)
```

macOS / Linux: `./scripts/start-orbis.sh` (add `--prod` for the demo mode). The script first runs a preflight check
and stops with clear `FAIL` lines if something is missing (wrong Python or Node version, missing packages, and so on).

To start the two parts by hand instead (two terminals):

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
cd frontend; npm run dev
```

Then open **http://localhost:3000**:

* `http://localhost:3000/simulator`: the 3D Simulator (Laptop 01)
* `http://localhost:3000/ground-station`: the Ground Station (Laptop 02)

### Step 10: Pair the two screens

1. On the Ground Station, type your `ORBIS_OPERATOR_TOKEN` and press **Claim**.
2. Go to **System Settings → Mission Link → Pair simulator** to get a six-digit code.
3. On the Simulator, type the code and press **Pair**.

Pairing is remembered after restarts. Keep one tab per screen. For the full guide to every page, see
[docs/USER_GUIDE.md](docs/USER_GUIDE.md), or ask the LLUVIA chatbot on the Ground Station.

### Using two laptops

Run ORBIS on one laptop (the host, ideally with `-Prod`). The script prints the host's address, for example
`http://192.168.1.20:3000`. Both laptops must be on the same Wi-Fi. On the second laptop open
`http://<host-ip>:3000/ground-station` (or `/simulator`). On a Windows host, set the Wi-Fi network to **Private**
and allow port 3000 once, in an administrator PowerShell:

```powershell
New-NetFirewallRule -DisplayName "ORBIS 3000" -Direction Inbound -Protocol TCP -LocalPort 3000 -Profile Private -Action Allow
```

### Check that everything works

```powershell
.\.venv\Scripts\python -m pytest       # backend tests
cd frontend; npm test; cd ..           # website tests
.\.venv\Scripts\python scripts\preflight.py
```

Tests that need the training data or trained models are skipped (not failed) until Steps 5 and 6 are done.

### Common problems

| Problem | Fix |
|---|---|
| `python` or `node` is not recognised | Reinstall it with "Add to PATH" ticked, then open a new terminal. |
| `start-orbis.ps1 cannot be loaded because running scripts is disabled` | Run once: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| Port 8000 or 3000 is already in use | Close the other ORBIS window, or restart the laptop. |
| Every page shows dashes / "Waiting for the mission server" | The API is not running, or this screen is not paired (Step 10). |
| LLUVIA says "unavailable" | Add at least one LLUVIA key to `.env` and restart the API. |
| Current Conjunctions is empty | Add your Space-Track login to `.env` and restart the API. |
| AI pages say the models are not available | Do Steps 5 and 6, or copy the trained models from a teammate. |
| `fetch-assets.mjs` fails with a certificate error | Keep the `--use-system-ca` flag as shown. |

## Layout
`frontend/` React+TS+Vite · `backend/` FastAPI · `intelligence/` ML pipeline · `supabase/migrations/` schema ·
`scenarios/` synthetic demo scenarios · `scripts/` startup & tooling · `docs/` documentation · `tests/` test suites.

---

# Feature guide — what ORBIS does today and why

This section explains every feature built so far (Phases 00–08 and the live-monitoring extension): what you see, why it exists, and what the
numbers mean. Two rules apply everywhere:

* **Synthetic vs historical are never mixed.** The orbital scenarios in the simulator are *synthetic*
  (invented, reproducible test cases). The AI models are trained and evaluated on *historical* collision-risk
  messages (ESA Kelvins CDM dataset). When the two are shown together, the link is labelled **illustrative**.
* **Nothing commands a real spacecraft.** Every manoeuvre is simulated and needs explicit human approval.

## 1. The big picture

```
 Laptop 1: Space Simulator  ─┐                       ┌─ Laptop 2: Ground Station
   (3-D view of the orbit)   │   WebSocket, 10 Hz    │   (mission control)
                             ▼                       ▼
                 ┌─────────────────────────────────────────┐
                 │  ONE FastAPI server · ONE mission session │
                 │  clock · orbital state · decisions · log  │
                 │  physics engine · trained AI models       │
                 └─────────────────────────────────────────┘
```

**Why one server?** If each laptop ran its own simulation, the two screens would slowly drift apart and could
disagree about what happened. Here the server owns the *single authoritative state*; both laptops only display
it and send commands. Every message carries counters:

| Counter | Meaning | Why it exists |
|---|---|---|
| `seq` | increases with every broadcast | a laptop drops old or duplicate messages |
| `revision` | increases on every state change | detects commands based on an outdated view |
| `generation` | increases on scenario load / reset / seek | invalidates candidates and approvals from an old timeline |

Commands are **idempotent** (re-sending the same command id never applies it twice) and **role-checked**
(only the ground station may control the clock, run predictions or approve manoeuvres).

## 2. Homepage (`/`)

A "planet jumping" landing page with two worlds:

* **Earth → "Enter Workspace"** opens the Ground Station (laptop 2, mission control).
* **Mars → "Enter Simulation"** opens the Space Simulator (laptop 1, the 3-D space view).

*Why:* the judges immediately see that ORBIS is two cooperating systems, and each laptop knows which one to open.

## 3. Synthetic scenarios (shared by both laptops)

| Scenario | Set-up | Expected decision | Why it exists |
|---|---|---|---|
| **A — close crossing** | 180 m radial miss, 62° crossing, 7.8 km/s relative speed, synthetic covariance | Manoeuvre assessment | shows a dangerous case end-to-end |
| **B — distant pass** | 9.5 km miss, synthetic covariance | No manoeuvre | shows ORBIS does **not** act on every alert |
| **C — incomplete information** | 1.4 km miss, **no covariance** | Human review | shows honest escalation when data is missing |

All three start at epoch 2026-12-10 00:00 UTC, with the closest approach designed for T+40 min (2,400 s). Each is built by
placing the second object at the desired miss distance at closest approach and propagating it backwards. That
makes them exactly reproducible.

## 4. Physics engine (server)

| Component | What it does | Why |
|---|---|---|
| Two-body propagator (universal variables) | exact Kepler motion for the authoritative state | fast, exact, deterministic |
| SciPy DOP853 integrator (optional J2) | numerical propagation for the digital twin | independent numerical check of manoeuvres |
| SGP4 + TEME→J2000 | real-TLE propagation support | standard for catalogued objects |
| Closest-approach finder | coarse 20 s scan, then Brent refinement to 0.1 ms | avoids missing the true minimum between frames |
| Earth rotation (GMST), Sun, Moon and planet positions | correct day/night side, Moon and planets in their true place | visual realism tied to the simulated time |
| Collision probability (Pc) | 2-D short-encounter Gaussian integrated over the combined hard-body disc | the standard way operators express risk; **only computed when covariance and object sizes exist** |

Reference frame: ECI J2000, km and km/s. Without covariance the app shows
*"Collision probability unavailable — insufficient physical inputs"*. A miss distance is never turned into a probability.

## 5. Space Simulator (`/simulator`, laptop 1)

### What is drawn
* **Earth:** NASA Blue Marble day texture, city-lights night texture on the dark side, clouds and an atmosphere
  rim. The sun direction is computed from the simulated time, so the terminator is in the right place.
* **Real star background:** NASA SVS star map in correct celestial orientation, with the **Moon** at its computed
  position, true size and tidal locking.
* **Sun and planets:** Blender models with real maps, in their real directions and phases for the current time (JPL
  approximate elements, within about 0.1° of JPL Horizons). The Sun has its true angular size; planets are enlarged to
  8 pixels, because at true size they are smaller than one pixel.
* **Spacecraft:** ORBIS-1 (purple, primary) and the secondary object (orange, a spent upper stage), modelled in Blender.
* **Orbit lines:** one orbital period of each object's current orbit.
* **Closest-approach marker:** where and when the two objects come nearest.
* **Digital-twin candidates (dashed):** cyan = passed validation, red = rejected, bright cyan (thicker) = approved; the original orbit is purple. These are
  hypothetical; the real orbit is unchanged until an approved burn executes.

*Why true-scale handling matters:* a satellite is about 10 m across and Earth is 12,742 km. The renderer uses a
floating origin and a logarithmic depth buffer so both are visible without flicker. **Models are always drawn at true
physical size; they never grow or shrink with zoom.** An object too far away to be seen at true size (beyond about 3 km)
is shown instead as a round marker with a fixed on-screen size: a symbol, not to scale. Orbit and candidate lines appear
when the camera is more than 20 km from its focus. Closer than that, a line's kilometre-level sampling error would sit visibly
beside the true-size spacecraft.

### Camera modes (keys 1–8)
| # | Mode | Shows / why |
|---|---|---|
| 1 | Global Earth | the whole planet and both orbits, for context |
| 2 | Orbital network | both objects in their orbital plane |
| 3 | Satellite follow | chase camera on the selected spacecraft |
| 4 | Conjunction inspection | frames the closest-approach point between the two objects |
| 5 | Manoeuvre comparison | the encounter region, to compare original and candidate orbits |
| 6 | Simulated execution | close on the primary, for the burn |
| 7 | Free camera | you choose a target (spacecraft, secondary, Earth, closest-approach point), drag to orbit, zoom presets 30 m / 1 km / 100 km / 2,000 km / 30,000 km; models stay true size, distant objects become markers |
| 8 | Cinematic | an automatic director cutting between 8 shots: low chase, side tracking, top-down, fly-by, solar-array close-up, Earth-limb wide, conjunction overview, orbit overview |

The ground station can also *request* a camera mode on the simulator. That keeps the presenter's laptop in
control during a demo.

### HUD (heads-up display)
* **Top-left:** connection status, simulated time and UTC, rate (paused / 60× …), and the "SYNTHETIC SCENARIO" tag.
* **Top-right:** camera, free-camera target and zoom, cinematic shot name, digital-twin status (number of
  validated and rejected candidates, approved burn time, executed result), graphics quality (Low → Ultra), overlay
  toggles (Labels, Orbits, Velocity vectors, Closest approach, Uncertainty) and Fullscreen.
* **Bottom:** the selected object's altitude, speed, inclination and period, plus the closest approach (miss,
  time of closest approach, relative speed) and Pc.
* The **Uncertainty** toggle intentionally draws nothing and explains why. Drawing an invented ellipsoid would
  suggest data we do not have.

The simulator never runs its own clock. It smoothly interpolates between server updates (10 per second), so
motion looks continuous while staying identical to the ground station.

## 6. Ground Station (`/ground-station`, laptop 2)

**Top bar (every page):** session id, active scenario, server connection, whether the simulator laptop is online,
simulated time and UTC, rate, link latency, AI-model status and mode. *Why:* the operator must always know
whether what they see is live and trustworthy. Stale data is flagged and controls are disabled.

**Bottom dock (every page):** Play / Pause, time scale (1×, 10×, 60×, 600×, 3600×), scenario selector, Reset and seeking.
All of these are commands to the server, which then updates both laptops.

### 6.1 Mission Overview
* **Synchronised orbital view:** a compact 3-D view driven by the same server state as laptop 1.
* **Simulated telemetry:** position, velocity, altitude and orbital elements for each object (labelled simulated).
* **Status tiles:** tracked objects, active conjunctions, latest decision, pending operator reviews (validated
  candidates awaiting approval, plus an open human-review decision), simulation time and AI-model availability.
* **Range evolution chart:** distance between the objects over the scenario window, with the dip at closest approach.
* **Camera requests:** the operator can switch the simulator laptop's camera from here.

### 6.2 CDM Intelligence (historical data)
Browse the **ESA Kelvins** collision-avoidance dataset: real Conjunction Data Messages (CDMs) grouped into events.
For an event you see how the reported risk, miss distance and uncertainties evolved as closest approach neared.
CDMs available at least *H* days before closest approach are marked **eligible**. *Why:* this is the raw evidence
operators actually receive, and the "information gate" ensures the model only uses what would have been known at
decision time.

### 6.3 AI Risk Prediction
Runs **genuine model inference** on a chosen historical event and forecast horizon (6, 5, 4, 3 or 2 days before closest approach).

| Model | Type | Role |
|---|---|---|
| B0 | latest eligible CDM | baseline: "just trust the last message" |
| B1 | XGBoost (machine learning) | learns from 36 engineered features (risk trend, miss distance, uncertainties…) |
| B2 | GRU (deep learning) | reads the CDM sequence in time order |
| H | Hybrid GRU + XGBoost | XGBoost using the GRU's learned summary as extra features |

What each output means:
* **Predicted final log10 risk:** the model's estimate of the *last* reported risk before closest approach
  (e.g. −4.2 means a 6×10⁻⁵ chance), made days in advance.
* **Calibrated P(dangerous):** the probability that the final risk will be ≥ 10⁻⁶ (the danger threshold). This is
  *not* a collision probability.
* **Flag:** whether that probability exceeds the threshold tuned on validation data.
* **Retrospective reference:** the event's true final risk, shown *after* prediction for comparison only. It is never
  an input to the model.
* **In-sample warning:** shown if the event was used in training. Use held-out **test** events for honest results.
* **Feature contributions (TreeSHAP):** which features pushed the prediction up (orange) or down (blue). These
  explain the model, not physical cause and effect.
* **Deep-learning X-ray scan:** a data-driven image of the GRU's internal state across the CDM sequence, plus
  integrated-gradient attributions. It shows *which messages* the deep model focused on. It is generated from the
  model itself (no AI image generator), so it is faithful to what the model computed.

### 6.4 Decision Center
The policy turns evidence into one of three **recommendations**:

| Outcome | When | Meaning |
|---|---|---|
| **Manoeuvre assessment** | Pc ≥ 1×10⁻⁴ (and the evidence agrees) | evaluate avoidance options in the digital twin |
| **No manoeuvre** | Pc ≤ 1×10⁻⁷ and nothing contradicts it | keep monitoring |
| **Human review** | data missing (e.g. no covariance), Pc between the thresholds, low data quality, or model and physics disagree | an operator must judge |

* **Policy checks table:** every rule, with pass / fail / info / escalate, so the reasoning is auditable.
* **Evidence:** physical (miss, closest-approach time, Pc) and, optionally, a linked AI prediction. The link is labelled
  *illustrative* because synthetic scenarios have no CDM history.
* **Confidence requirement:** a model whose test PR-AUC is below 0.20 is *advisory only* and cannot change the outcome.
* **Mission decision policy:** all thresholds and limits, visible and configurable.
* Every decision states *"Recommendation only — not an execution authorisation."*

### 6.5 Orbital Digital Twin
A "what-if" laboratory for avoidance burns that **never touches the real orbit** while you experiment.

1. Choose a burn time and a velocity change (Δv) in the spacecraft's own frame: **R** radial (up/down), **T**
   in-track (forward/back), **N** orbit-normal (sideways). Or use a preset.
2. The server clones the state, applies the Δv, propagates numerically (DOP853), propagates the other object
   consistently, and recomputes the closest approach and Pc.
3. Six **constraints** are checked:

| Constraint | Meaning |
|---|---|
| valid initial state | burn at least 60 s in the future and before closest approach |
| numerical stability | integrator matches the analytic solution to < 1 m; energy conserved |
| delta-v budget | ≤ 1 m/s per burn, ≤ 2 m/s total (fuel is limited) |
| geometric separation | new miss distance ≥ 2 km |
| perigee altitude | orbit stays above 300 km |
| orbit slot | semi-major axis changes ≤ 10 km (satellite stays in its assigned orbit) |

Measured results in Scenario A (computed live, not scripted):
* +0.6 m/s in-track, 2 min ahead → miss **0.180 → 2.985 km**, Pc 3.95e-4 → < 1e-12 → **validated**.
* +0.1 m/s → miss only 0.189 km and Pc *rises* to 1.9e-3 → **rejected** (shows a bad idea is caught).
* +3 m/s → **rejected**, over the fuel budget.

**Approval (human in the loop).** Approving requires the ground-station role, the operator token (set
`ORBIS_OPERATOR_TOKEN` in `.env`) and a confirmation tick. The server re-checks the session, the timeline generation,
the candidate's status, that the orbit hasn't changed since the candidate was simulated, that the burn time is still
in the future, and that no other burn is pending. Duplicate or stale approvals are refused.

**Simulated execution.** At the exact burn time the server applies the Δv to the authoritative orbit, recomputes
the conjunction and a new decision, and sends a full update to both laptops. The execution history shows miss before,
miss after and the twin's prediction; they agree to within 1 m. *Why:* this proves the preview and the real
(simulated) outcome come from the same physics.

### 6.6 Risk Analytics
* **Reliability diagram:** whether a predicted 30 % really happens about 30 % of the time (calibration).
* **PR-AUC by horizon with 95 % confidence intervals:** how well each model separates dangerous from safe events, 2–6 days out.
* **Prediction history, decision history, manoeuvre candidates and executions** for this session.

Honest status: the test set has only about 11 dangerous events per horizon, so the confidence intervals are wide and no
model is reliably best; the hybrid is **not** shown to be superior. See [docs/MODEL_EVALUATION.md](docs/MODEL_EVALUATION.md).

### 6.7 Event Logs
A time-stamped audit trail of everything: connections, scenario changes, commands (including rejected ones and why),
predictions, decisions, candidates, approvals and executions. It can be filtered by event type and searched, and both laptops receive it live.
*Why:* in mission operations every decision must be traceable.

### 6.8 System Settings
Server component health (API, database, models with loaded horizons), this client's connection and role, and the
data and safety policy (synthetic vs historical, no real commands, secrets stay server-side).

### 6.9 Presentation Mode (150-second judge demo)
A guided, **server-driven** run of the whole workflow. The server owns the stage and its timer, and both laptops follow it. It uses the same engines as Research Mode.

| Stage | Time | Simulator laptop | Ground-station laptop |
|---|---|---|---|
| 1 System activation | 0:00–0:15 | Earth reveal, then follow the satellite | Shared session, connections, live metrics, preload results |
| 2 Potential conjunction | 0:15–0:30 | Conjunction inspection | Time of closest approach, miss distance, relative speed |
| 3 AI risk prediction | 0:30–0:50 | Stays on the conjunction | Genuine inference on a historical CDM event (48-hour gate) next to the synthetic recommendation |
| 4 Digital-twin validation | 0:50–1:20 | Original orbit purple, candidates cyan | Candidate A **rejected**, candidate B **passes** (both computed) |
| 5 Judge authorisation | 1:20–… | "Awaiting authorisation" | **AUTHORISE SIMULATED MANOEUVRE**. The demo holds (clock paused) until the judge presses it and can never skip it |
| 6 Execution and results | | Execution camera, thruster plume, Δv arrow, revised orbit | Approval, execution, before and after numbers |
| 7 Alternatives | ~2:00 | Network view | Scenario B → no manoeuvre, Scenario C → human review |
| 8 Finale | ~2:15–2:30 | Cinematic view, "ORBIS — PREDICT. DECIDE. VALIDATE." | Mission summary and the **measured** duration |

**Controls:** start (with the operator token), pause, resume, next stage, restart (a fresh timeline that invalidates old approvals), and exit to Research Mode. The presenter's narration is shown on the ground station.
*Why:* judges see the complete workflow in about 2.5 minutes without waiting, but nothing is faked or pre-recorded.
Human authorisation stays mandatory. A measured run took **149.6 s** of active time, including 16.1 s while the judge decided.

### 6.10 Live Monitoring (public spacecraft data)
A second operating mode next to the synthetic simulation. The server loads **public orbital data from CelesTrak** (about 850
objects) and estimates every position with **SGP4** once a second on a real **UTC** clock. Both laptops show exactly these
samples.

* **Ground station → Live Monitoring:**
  * switch between Simulation and Live monitoring, and see the live UTC clock;
  * catalogue search by name, NORAD number or COSPAR id, with a class filter;
  * data freshness: how old each element set is, and when each provider feed was fetched;
  * a selected-spacecraft card: published elements, estimated latitude/longitude/altitude/speed, provenance labels;
  * ISS public telemetry (opt-in);
  * attribution.
* **Simulator:** every object drawn as a coloured marker (one GPU draw call), the selected object's orbit and model, a procedural ISS
  whose solar arrays and radiators turn with NASA's public telemetry, and camera key **9** to follow the selection.
* **Kept separate:** live mode never mixes with synthetic scenarios, historical CDMs or hypothetical manoeuvres. No collision probability or CDM is
  derived from catalogue data.
* **Agent-ready tools:** validated read-only functions and authorised UI actions for the planned LLUVIA agent (`/api/agent/tools`).

*Why:* operators see real spacecraft with honest labels: published data, estimates and telemetry are never presented as each other.
Details, attribution and measurements: [docs/GODS_EYE_VIEW_INTEGRATION.md](docs/GODS_EYE_VIEW_INTEGRATION.md).

### 6.11 Current Conjunctions (Space-Track, real and current)

* Public conjunction data messages from Space-Track.org (`cdm_public`, last 3 days), fetched by the server at most once
  an hour with the credentials in `.env` (`SPACETRACK_IDENTITY`, `SPACETRACK_PASSWORD`) and cached in
  `data/raw/spacetrack/`. Endpoint: `/api/spacetrack/cdm`.
* Messages are grouped into conjunction events (same object pair and TCA; the two mirrored copies of each update are
  kept once), each with its published Pc history; a filter shows debris conjunctions only.
* Pc and minimum range are Space-Track's published values, not ORBIS outputs. These messages have no covariance, so
  they are displayed, never fed to the Kelvins-trained models. Space-Track's user agreement limits redistribution.

**Debris watch (catalogue-based debris detection, `backend/app/live/debris.py`).** On the same Space-Track events:
every conjunction with an object typed DEBRIS is detected; the threatened object is identified (active payload, rocket
body or other debris); each fragment is traced to its breakup source from its designation ("FENGYUN 1C DEB" ->
FENGYUN 1C) and sources are ranked; the published Pc trend gives a display tier (HIGH: Pc >= 1e-3, or >= 1e-4 and
rising >= 10x; ELEVATED: Pc >= 1e-4; MONITOR otherwise). The tiers are ORBIS's display rule, not an operational
standard. LLUVIA can query it with the read-only tool `get_current_conjunctions` (cached data, no network call).

**In the 3D views.** The objects in upcoming debris conjunctions (fragments and the objects they threaten) are added
to the live catalogue from Space-Track's current element sets (class `gp`, one query cached for an hour) and drawn in
the tier colour (orange ELEVATED, red HIGH) on the simulator globe and the ground-station view. Selecting one shows
its partner, TCA, Space-Track Pc and breakup source.

### 6.12 Saving the mission log (Supabase)

The server saves every log entry (predictions, decisions, pairing, LLUVIA, manoeuvres) to Supabase table
`simulation_events` every 2 s and reloads the last 200 on start, so the Event Log and the Overview survive restarts.
Set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` (the secret key, server side only) in `.env`. Once per project, run
in the Supabase SQL editor, in order: `supabase/migrations/20261210000000_initial_schema.sql`, then
`supabase/migrations/20261212000000_lock_down_tables.sql` (enables Row Level Security, so the public key can read or
write nothing). System Settings shows `database ok` when it works; saving failures are retried and never block the app.
`DATABASE_URL` (plain PostgreSQL) is only used when Supabase is not set.

### 6.13 LLUVIA assistant providers

LLUVIA uses Google Gemini (`ORBIS_GEMINI_API_KEY`, default model `gemini-3.5-flash-lite`). If Gemini fails or is not
configured it falls back to Groq (`ORBIS_GROQ_API_KEY`, default `openai/gpt-oss-120b`), then to OpenRouter
(`ORBIS_OPENROUTER_API_KEY`, default `nvidia/nemotron-3-ultra-550b-a55b:free`; free models can be busy, so any `:free` model that supports tools can replace it); both use OpenAI-compatible chat completions with
the same validated tools and rules. The answer reports which provider replied. Keys stay on the server.

LLUVIA also answers any question about using the website. Its tool `get_website_guide` reads the matching sections of
[docs/USER_GUIDE.md](docs/USER_GUIDE.md), a plain-language guide to every page and feature of both screens. A fixed rule
tells LLUVIA to answer in simple steps and to name buttons exactly as they appear on screen. When a screen changes,
update the guide too.

Mission Link pairings are stored in `data/cache/link/paired_devices.json` (git-ignored) as SHA-256 fingerprints, never
the tokens themselves, so a server restart no longer requires pairing again.

## 7. Machine-learning protocol (why the numbers are trustworthy)

* **Target:** the final reported risk of an event (CDM log10 risk, floor −30). Dangerous means ≥ −6.
* **No leakage:** only CDMs at least *H* days before closest approach are used. The split is 70/15/15 by **event** (not
  by message) and **chronological**: dates are recovered from each CDM's space-weather values
  ([docs/DATING.md](docs/DATING.md)). Scalers are fitted on training data only.
* **Model selection** uses forward-chaining cross-validation over train + validation (always train on earlier events,
  score later ones); calibration and thresholds use validation; early stopping uses the latest training events. The test
  set is used once, for reporting. Result: the latest-CDM baseline won selection at every horizon and is the deployed
  alarm; the learned models run alongside it in shadow mode.
* **Per-event recommendation:** every prediction shows MANOEUVRE ASSESSMENT / NO MANOEUVRE / HUMAN REVIEW with a
  High / Medium / Low confidence label, the calibrated probability of danger, the reasons and the event's risk history.
* Every artefact (model card, scaler, calibration, thresholds) is versioned in `intelligence/trained_models/`.

Details: [docs/SCIENTIFIC_METHODOLOGY.md](docs/SCIENTIFIC_METHODOLOGY.md).

## 8. Measured so far

| Item | Result |
|---|---|
| Laptop sync on localhost | 9.1 msg/s, 0.75 ms median latency, 0.15 ms cross-client skew, 0/100 payload mismatches |
| Twin prediction vs executed burn | agree to < 1 m |
| Tests | 83 backend (pytest), 26 frontend (vitest) |
| Simulator FPS | 59.6 avg / 44 min FPS on High (Intel UHD, app pane, with star map); RTX laptop still to measure |
| Presentation runtime | 149.6 s measured (target 150 s) |

## 9. Testing, benchmarks and deployment (Phase 08)

* **109 automated tests** (83 backend, 26 frontend). They cover data leakage, calibration, decision thresholds, collision
  probability against closed-form answers, reference frames, propagation, closest approach, the digital twin, execution, and two-client sync.
* **Benchmarks you can rerun:** `python scripts/benchmark.py --host <ip>:3000` (server) and `/simulator?bench=30` (frame
  rate). Results are saved to `data/benchmarks/`.
* **Security:** only private-network clients are accepted, the operator token is checked on the server, the default token is flagged,
  and commands are validated and idempotent.
* **Still to measure on the real hardware:** RTX 4050 frame rate and the two-laptop checklist in docs/TEST_REPORT.md.


Deployment on two laptops: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) · Tests and measured benchmarks: [docs/TEST_REPORT.md](docs/TEST_REPORT.md).

Progress and honest acceptance results: [docs/DEVELOPMENT_PROGRESS.md](docs/DEVELOPMENT_PROGRESS.md).

## Contributors

* **Kodanda Rama M** (`rajkaran12666@gmail.com`)
* **Joel Jacob Roji** (`joeljacobroji06@gmail.com`)
