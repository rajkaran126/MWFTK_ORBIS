# VYOMA: what still needs fixing (audit, 2026-12-12)

This audit covers the live collision monitor after Phase 10 step 2 (Mission Link). Items are ranked by impact. **Fixed now**
means the problem was found during this audit and corrected in the same change. Every other item is open.

## A. Mission Link (Phase 10 step 2): delivered in this change

| Requirement (roadmap PDF) | Status |
|---|---|
| Six-digit pairing code | Done. The Ground Station shows a code valid for 10 minutes and usable once. It is voided after 5 wrong attempts. |
| QR pairing | **Partly done.** A one-click pairing link (`/simulator?pair=123456`) works. A QR image needs a QR library, which is not installed (see C7). |
| UUID device tokens | Done. Each token is bound to one role. Pairing a new device for a role invalidates the old token. |
| Exclusive roles | Done. There is one Simulator and one Ground Station. A second device is refused with code 4409. The same device can reconnect and replaces its old connection. |
| Heartbeat 2 s, timeout 6 s | Done in both directions. The server drops a client silent for 6 s. A client closes and reconnects when it hears nothing for 6 s. |
| Revision ACKs | Done. Clients acknowledge each new session revision. "Synchronised" requires both laptops online and both ACKs at the current revision. |
| Snapshot recovery | Done. Each reconnect receives a full snapshot, and a stale connection from the same device is closed. |
| Connection status table | Done. Both screens show a LINK badge with these states: Synchronised, Synchronising, Awaiting Ground Station, Awaiting Simulator, No devices connected, and Server unreachable (unknown/unknown). |
| Ground Station authorisation | Done. The Ground Station claims its role with the operator token. If `.env` keeps the `change-me` placeholder, the server generates a one-time token at start-up and prints it in the server console. |

**How to pair:**
1. Open the Ground Station and enter the operator token.
2. Go to System Settings → Mission Link → **Pair simulator**.
3. On the Simulator laptop, type the code or open the link shown.

Pairing lives in server memory, so restarting the server requires pairing again.

**Fixed now (security):**
- The device token used to travel in the WebSocket URL, which uvicorn writes to its access log. It now travels in the WebSocket subprotocol header. The logged URL shows only the role, which was checked against the server log.
- Agent actions, manoeuvre approval and Mission Link now all check one effective operator token. The `change-me` placeholder is never accepted.

## B. Agent renamed: LLUVIA

The conversational agent is now **LLUVIA** (previously SENTINEL) in the tool layer, the API (`GET /api/agent/tools` returns
`"agent": "LLUVIA"`), the docs and the README. The satellite-classification rule matching the ESA *Sentinel* satellites is
unchanged, because it refers to satellites, not the agent.

**Update (Phase 10 step 3 delivered):** LLUVIA chat now exists. It needs `VYOMA_GEMINI_API_KEY` in the server's
`.env`; without it, LLUVIA shows an explicit "unavailable" state.

- **Where it lives:** on the Ground Station, behind the **LLUVIA** button at bottom right.
- **How it answers:** the server calls Gemini, which uses function calling over VYOMA's validated tools. Two collision tools were added: `get_nearest_objects` and `get_closest_approach` (2–4 objects).
- **What it may do:** read data, select or track a spacecraft, and open workspace pages. It has no tool that can authorise or execute a manoeuvre.
- **What it is told:** never to state a collision probability.
- **Limits:**
  - at most 6 tool rounds per question;
  - 20 questions a minute;
  - only the paired Ground Station may use it.
- **Traceability:** every answer lists the tools that produced it, and actions are written to the event log.
- **Tests:** a mocked Gemini covers it (no key and no network needed in tests).

Still open: LLUVIA voice (Gemini Live, Phase 10 step 4) and a test against the real Gemini API once a key exists.

## C. Open items

### High: blocks a roadmap phase or the demo

1. **LLUVIA voice (Phase 10 step 4) is not built. LLUVIA chat (step 3) is done; see B.** They need a Gemini API key, kept server-side only. The work includes:
   - a chat panel on the Ground Station;
   - the server-side Gemini function-calling loop over the existing tools;
   - push-to-talk Gemini Live.

   LLUVIA may select, track and navigate. It must never authorise or execute a manoeuvre.
2. **Collision intelligence is not connected to live pairs.** The ML/DL models (XGBoost, GRU, hybrid) and the 48 h forecast run on CDMs. Live catalogue pairs have no CDM and no covariance, so they get a miss distance only. The roadmap's mode 02 needs either:
   - authorised current CDMs for the monitored objects (Space-Track or the operator), or
   - a clearly labelled "no CDM available" state on each live pair.

   The labelled state already exists for Pc. It should also be shown on the prediction and decision pages for live pairs.
3. **The CDM Intelligence, AI Risk Prediction, Decision Center and Orbital Digital Twin pages still run on the synthetic scenarios (SYN-A/B/C).** The roadmap keeps these modes, but each page should say "historical ESA CDMs / synthetic scenario" in its header, or be re-pointed at live inspected pairs where that makes sense. Mission Overview still describes the synthetic scenario and should become a live-monitoring overview: catalogue, link status, top inspected pairs and recent events.
4. **Deployment and preflight (Phase 10 step 6) are not started.** This needs:
   - a fixed `VYOMA_OPERATOR_TOKEN` in a real `.env`;
   - a production build served by FastAPI;
   - a preflight script covering models, catalogue cache, link, ports and clock;
   - your approval before any cloud resource is created, so nothing incurs charges without it.
5. **Reports (Phase 10 step 5) are not built.** The roadmap asks for deterministic, exportable reports: inspected pairs, what-if results, link history and event log, with source, epoch and labels.

### Medium: correctness, robustness or honesty

6. **Mission Link state is in memory only.** Pairings, the code and holders are lost on server restart. That is acceptable for a demo; persisting device tokens (hashed) in the database would avoid re-pairing.
7. **QR image for pairing.** Showing a QR image needs a library such as `qrcode` (npm) or `segno` (Python). Not added without your OK.
8. **Clicking a dot to track it was not verified end-to-end by automation.** Tracking was verified through the Track button and the Ground Station selection. Your manual click on FENGYUN 3E worked earlier. An automated pick test would need a test hook.
9. **The two-laptop flow was not tested across two machines.** It was tested only in one browser on one machine. A LAN test should cover pairing, exclusive role refusal, Wi-Fi drop and recovery, and heartbeat timeout.
10. **The what-if twin uses J2 only (no drag or SRP).** For low perigees it can diverge from SGP4. Such cases are flagged by the representativeness check (more than 2 km), but the burn is then only illustrative. Adding drag would widen coverage.
11. **The what-if covers only the closest inspected pair.** Choosing which pair, and which object manoeuvres, is not exposed.
12. **The default target separation is 5 km, a screening-style threshold rather than an operational standard.** The UI lets the operator change it. It should be documented as a demo assumption.
13. **Live payload size.** 1,538 objects × position and velocity as JSON at 1 Hz is roughly 100–150 KB/s per client. That is fine on a LAN, but a binary (Float32) or delta encoding is needed if more debris groups are added. Fengyun-1C alone adds about 2,000.
14. **Every payload satellite uses the same VYOMA Blender model.** The model shows a selection, not that satellite's real shape; the ISS is the exception. The HUD should say "representative model".
15. **The server keeps unused synthetic-scenario and presentation code.** `presentation/director.py`, the presentation commands and the clock commands are no longer reachable from the UI, but tests depend on them. Remove them together with their tests in a dedicated clean-up.

### Low: polish and hygiene

16. **Line-ending warnings on every commit (LF → CRLF).** Add a `.gitattributes` with `* text=auto eol=lf`.
17. **Docs are partly out of date.**
    - `README.md` still describes synthetic scenarios and Presentation Mode as primary features.
    - `DEVELOPMENT_GAP_ANALYSIS.md` and `ALGORITHM_IMPLEMENTATION_MATRIX.md` predate the live-monitor rework.
18. **Frontend tests have not caught up with recent features.** There are no tests for tracking, minimum pixel size, the pairing gate or the link badge. Backend coverage of Mission Link is good (5 tests).
19. **The `Benchmark` overlay (`?bench=`) remains in the simulator.** It is a developer tool, harmless but unused.
20. **The Earth rotates at the real sidereal rate in live mode** (correct but slow). The visible spin is the idle camera auto-rotation. This is intentional, but it should be stated in the HUD so nobody mistakes it for real rotation.

**Fixed now (UI):** the overlay toggles (Labels, Orbits, Velocity, Closest approach, Uncertainty) only affect the synthetic scenario and did nothing in live mode. They are now hidden in live mode.

## D. Verification of this change

- **Backend:** 114 tests pass, including the Mission Link tests: pairing, single-use code, attempt lockout, exclusive roles, recovery, ACK sync, status table, heartbeat timeout, and a refused then paired WebSocket.
- **Frontend:** 24 tests pass; the typecheck is clean.
- **Browser:**
  - the unpaired Simulator and the unpaired Ground Station both show the pairing gate;
  - the WebSocket connects with the subprotocol header;
  - access logs contain no device token.
- **Not yet done:** the full pairing flow in the browser. It requires the run's operator token, which belongs to you; the same flow is covered by the automated WebSocket test.

## E. API keys and credentials

| Key | Needed for | Where it comes from | Status |
|---|---|---|---|
| `VYOMA_GEMINI_API_KEY` | LLUVIA chat (step 3) and LLUVIA voice (Gemini Live, step 4) | Google AI Studio (aistudio.google.com/apikey) | **Required now**: LLUVIA is unavailable without it. The free tier has rate limits; paid usage can incur charges. |
| `VYOMA_OPERATOR_TOKEN` | Ground Station claim, agent actions, manoeuvre approval | Not an API key: a secret you choose | Recommended. Without it the server prints a new one-time token at every start. |
| `SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY` (or `DATABASE_URL`) | Cloud persistence (roadmap: Supabase Cloud) | Supabase project settings | Optional for the demo. The app runs without a database; cloud use needs your approval (charges). |
| Space-Track.org account | Authorised current CDMs for live pairs (mode 02) | space-track.org (free account; CDM access depends on its terms) | Optional. Without it, live pairs show miss distance only. |
| none | CelesTrak catalogue, ESA historical CDMs, NASA ISSLive | public, no key | Working |

All keys stay in the server's `.env`, which git ignores. They are never sent to a browser.
