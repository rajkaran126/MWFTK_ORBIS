# VYOMA: pending work and execution guide

This guide covers the state at commit `8b9aa4c` (Phase 10: LLUVIA) on `main`, 2026-12-12. Part 1 explains how to run what
exists today. Part 2 lists everything still pending, with who unblocks it and the steps to execute it.

---

## Part 1: run the system today

### 1.1 One-time setup (server laptop)

```powershell
cd C:\Users\KARAN\ORBIS
python -m venv .venv
.\.venv\Scripts\python -m pip install -r backend\requirements.txt
cd frontend; npm install; cd ..
Copy-Item .env.example .env      # then edit .env (see 1.2)
```

### 1.2 Settings in `.env`

`.env` is ignored by git and is never sent to a browser.

```
VYOMA_OPERATOR_TOKEN=<a long password you choose>   # unlocks the Ground Station; if unset, a one-time token is printed at each start
VYOMA_GEMINI_API_KEY=<key from aistudio.google.com/apikey>   # LLUVIA; leave empty to keep it "unavailable"
VYOMA_GEMINI_MODEL=gemini-3.5-flash-lite            # gemini-2.5-flash is closed to new users (checked 2026-12-12)
```

The other settings can stay at their defaults:
- live monitoring is the default mode;
- Mission Link pairing is on;
- the catalogue includes the Iridium-33 and Cosmos-2251 debris clouds.

### 1.3 Start the server

Use two terminals on the server laptop.

```powershell
cd C:\Users\KARAN\ORBIS; .\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

```powershell
cd C:\Users\KARAN\ORBIS\frontend; npm run dev
```

The web app listens on port 3000 on all network interfaces and forwards `/api` and `/ws` to the backend. The other laptop
opens `http://<server-laptop-IP>:3000`. Only private-network addresses are accepted, unless `VYOMA_ALLOW_PUBLIC_CLIENTS=true`.

### 1.4 Pair the two laptops (Mission Link)

Pairing lives in server memory, so repeat these steps after every server restart.

1. **Laptop 02 (Ground Station):** open `http://<server-IP>:3000/ground-station` and enter the operator token.
2. On the Ground Station, go to **System Settings → Mission Link → Pair simulator**. A six-digit code appears; it is valid for 10 minutes and works once.
3. **Laptop 01 (Simulator):** open `http://<server-IP>:3000/simulator` and enter the code. Alternatively, open the pairing link shown next to the code.
4. Both screens show the **LINK** badge. It should read **Synchronised**. Other states mean:

| Badge | Meaning |
|---|---|
| Awaiting Ground Station / Awaiting Simulator | The other laptop is offline. |
| No devices connected | Neither laptop is connected. |
| Server unreachable | This laptop cannot reach the server. |

If you get "role held by another device", close the other tab or laptop, or use **Unpair simulator**.

### 1.5 Use it

**Simulator**

| Action | How |
|---|---|
| Rotate the globe | Drag or two-finger swipe |
| Zoom | Pinch or mouse wheel |
| Track a satellite | Click it. The camera flies there and tracks it. |
| Stop tracking | Esc or **Stop tracking** |
| Conjunction inspection | Shift-click 2–4 objects |

Cameras: 1 Globe, 2 Conjunction inspection, 3 Manoeuvre comparison.

**Ground Station → Live Monitoring**
- Catalogue search and selection.
- Nearest objects and the 24 h screen.
- **Conjunction inspection** for 2–4 NORAD IDs.
- **Hypothetical what-if.** This works only after running an inspection. It is the Digital Twin and never commands a spacecraft.

**LLUVIA:** the button at bottom right of the Ground Station. It needs the Gemini key.

### 1.6 Verify

```powershell
cd C:\Users\KARAN\ORBIS; .\.venv\Scripts\python -m pytest -q
```

```powershell
cd C:\Users\KARAN\ORBIS\frontend; npm test; npm run typecheck
```

Expected results:
- backend: 120 passed;
- frontend: 26 passed;
- typecheck: clean.

### 1.7 Push (team rule)

1. Fetch first; rebase if a teammate pushed.
2. Never force-push.
3. Commit with the identity the user names for that push.

---

## Part 2: pending items

**Who unblocks:** **Dev** = can be done now, no keys needed. **You** = needs a key, account, hardware or approval from you.

### A. Roadmap Phase 10

| # | Item | Who | Size |
|---|---|---|---|
| A1 | Reports and labelling (step 5) | **Done** | — |
| A2 | Preflight and local deployment (step 6) | **Done** | — |
| A3 | LLUVIA voice: Gemini Live push-to-talk (step 4) | You (Gemini key), then Dev | M |
| A4 | Test LLUVIA against the real Gemini API | You (key) | S |
| A5 | QR image for pairing | You (approve a QR library), then Dev | S |

**A1: done.** Ground Station → Event Logs → **Export report** (Markdown) or **Report (JSON)**.
- **Server:** `GET /api/reports/session?format=md|json` (paired Ground Station only).
- **Labels:** every figure is marked ESTIMATE, PREDICTION, HYPOTHETICAL or LOG.
- **Contents:** pairing events, link timeouts and LLUVIA exchanges are now recorded so the report can include them.
- **Example:** `docs/sample-session-report.md`.

Original plan, kept for reference:

**A1: Reports and labelling (step 5)**
1. Add a server endpoint `GET /api/reports/session` that builds a fixed-format report (Markdown, plus PDF if wanted). It contains:
   - catalogue version and freshness;
   - inspected pairs: miss distance, TCA, relative speed, method and disclaimer;
   - what-if results with their constraint checks;
   - Mission Link history (connects, drops, pairings);
   - the event log;
   - LLUVIA answers with their tool traces.
2. Label every figure with its source, epoch and kind: estimate, prediction or hypothetical.
3. Add an **Export report** button on the Ground Station (Event Logs page).
4. Test: the same session state must give an identical report (deterministic).

**A2: done.**
- **Preflight:** `.\.venv\Scripts\python scripts\preflight.py [--online] [--prod] [--gemini]`. It checks Python, packages, Node, `.env`, operator token, Gemini key, Mission Link, network exposure, models, catalogue cache, ports and the production build, plus CelesTrak and clock skew with `--online`. Exit 1 on any FAIL.
- **Start script:** `.\scripts\start-vyoma.ps1 -Prod [-Online]` builds the frontend, runs preflight and stops on failure, then serves everything from one process on port 3000. Use `-SkipPreflight` to override.

Original plan, kept for reference:

**A2: Preflight and local deployment (step 6)**
1. Write `scripts/preflight.py`. It checks:
   - Python and Node versions;
   - `.env` exists and the operator token is not the placeholder;
   - models load;
   - the CelesTrak cache exists or the network is reachable;
   - ports 8000 and 3000 are free;
   - the system clock is within 2 s of NTP;
   - the Gemini key works (one tiny call, only if a key is set).
2. Add a production mode: `npm run build`, then FastAPI serves `frontend/dist`. One process and one URL; no Vite in production.
3. Add a start script (`scripts/start.ps1`) that runs preflight, then the server.
4. No cloud resources without your approval.

**A3: LLUVIA voice (step 4)**
- The server holds the key and opens a short-lived Gemini Live session for the Ground Station.
- Push-to-talk button: audio is sent only while it is pressed.
- It uses the same tools as chat, so it can never authorise or execute.
- Show a transcript with tool traces.
- Verify the current Live API model name before building.

**A4: Real-API test.** Put the key in `.env`, restart, and ask:
- "nearest objects to the ISS";
- "closest approach between HST, COSMOS 1975, COSMOS 1536";
- "track Hubble".

Check that the numbers match the Live Monitoring page and that the tool chips appear under each answer.

**A5: QR image.** Add `qrcode` (npm) and render the pairing link as a QR next to the six-digit code.

### B. Collision intelligence (roadmap mode 02)

| # | Item | Who | Size |
|---|---|---|---|
| B1 | Live pairs have no CDM, covariance, Pc or 48 h ML forecast | You (Space-Track account, or a decision), then Dev | L / S |
| B2 | Label or re-point the CDM, Prediction, Decision and Digital Twin pages | Dev | S |

**B1: Live pairs have no CDM**
- **Option 1 (data):** a Space-Track.org account.
  1. Fetch the public CDMs available to the account for monitored objects.
  2. Map them into the existing CDM pipeline, so they feed the trained models and calibration.
  3. Show "authorised CDM" provenance.
- **Option 2 (honest default):** keep miss distance only, and show "No CDM / covariance available: prediction not applicable" on each live pair, in the Prediction and Decision pages.

**B2: Label the scenario pages.** These four pages still run on the ESA historical CDMs and the synthetic SYN-A/B/C scenarios:
1. Add a header tag ("Historical ESA CDMs" or "Synthetic scenario").
2. Where useful, add a "from live inspection" entry point that shows the honest unavailable state.

### C. Product clean-up

| # | Item | Who | Size |
|---|---|---|---|
| C1 | Rebuild Mission Overview for live monitoring | Dev | M |
| C2 | Remove unused synthetic and presentation server code | Dev | M |
| C3 | What-if: choose the pair and which object manoeuvres | Dev | S |
| C4 | What-if twin: add drag | Dev | M |
| C5 | HUD says "representative model" for non-ISS satellites | Dev | XS |
| C6 | HUD says the visible spin is camera auto-rotation | Dev | XS |
| C7 | Remove the Benchmark overlay (`?bench=`) | Dev | XS |

- **C1:** show catalogue size and freshness, the LINK status, top inspected pairs, latest screening hits, LLUVIA status and recent events.
- **C2:** remove `presentation/director.py`, the presentation, scenario and clock commands and the old camera modes, together with their tests. Then run the suite.
- **C3:** add selectors in the what-if panel; the server already accepts any pair.
- **C4:** add atmospheric drag using the element set's BSTAR, so more low-perigee pairs pass the 2 km agreement check against SGP4.
- **C6:** the true sidereal rotation is real but slow.

### D. Robustness and scale

| # | Item | Who | Size |
|---|---|---|---|
| D1 | Pairings are lost on server restart | Dev | S |
| D2 | Live payload (~100–150 KB/s per client) | Dev | M |
| D3 | Two-laptop test on a real network | You (hardware) | S |
| D4 | Automated test for click-to-pick on a dot | Dev | S |

- **D1:** persist device tokens (hashed) in SQLite or Postgres.
- **D2:** send positions as binary Float32 arrays, or as deltas. This is needed before adding Fengyun-1C debris (+~2,000 objects).
- **D3:** run this checklist:
  1. pair the two laptops;
  2. switch Wi-Fi off and on, and check that recovery reaches "Synchronised";
  3. check that a third browser is refused;
  4. watch the heartbeat drop after 6 s;
  5. check selections sync both ways.
- **D4:** add a test hook that projects a known object to screen coordinates.

### E. Housekeeping

| # | Item | Who | Size |
|---|---|---|---|
| E1 | `.gitattributes` (`* text=auto eol=lf`) to stop the CRLF warnings | Dev | XS |
| E2 | Update `README.md`, `DEVELOPMENT_GAP_ANALYSIS.md` and `ALGORITHM_IMPLEMENTATION_MATRIX.md` to the live-monitor design | Dev | S |
| E3 | Frontend tests: tracking, minimum pixel size, pairing gate, LINK badge | Dev | S |

### F. Keys, accounts and approvals

| Needed | For | Status |
|---|---|---|
| `VYOMA_GEMINI_API_KEY` | LLUVIA chat (A4) and voice (A3) | **Missing.** Required. |
| `VYOMA_OPERATOR_TOKEN` | Ground Station claim and approvals | Recommended (otherwise a new token at each start) |
| Space-Track.org account | B1 option 1 | Optional |
| Approval: QR library | A5 | Pending |
| Approval: cloud / Supabase | Hosting and persistence beyond the LAN | Pending (can incur charges) |

---

## Suggested order

1. ~~**A1** reports and **A2** preflight and local deployment~~: done.
2. Quick wins: **B2**, **C1**, **C5**, **C6**, **E1**, **E2**.
3. Once the key exists: **A4**, then **A3**.
4. Decide **B1**: Space-Track account, or the explicit unavailable state.
5. **D3** two-laptop rehearsal, then **D2** if more debris is wanted.
6. Clean-up: **C2**, **C3**, **C4**, **D1**, **D4**, **E3**.
