# ORBIS user guide

Plain-language guide to every screen of ORBIS. LLUVIA, the assistant, answers "how do I…" questions from this guide.
Each `## ` section is one topic.

## What ORBIS is

ORBIS watches satellites and space debris, predicts how risky a close approach between two objects is, and helps an
operator decide what to do. It is a research and demonstration system: it never sends commands to real spacecraft.

ORBIS has two screens, normally on two laptops:

- **Simulator (Laptop 01)**: a 3D view of Earth with satellites and debris moving around it.
- **Ground Station (Laptop 02)**: the control room. It has a left-hand menu with ten pages, plus the LLUVIA assistant.

Both screens are connected to the same server, so they always show the same moment. Something you do on the Ground
Station (for example, picking a satellite) also appears on the Simulator.

ORBIS works with three kinds of data, always kept apart and labelled:

1. **Practice copies**: a copy of a real close approach, or of a real satellite with an object you place in its path,
   for trying avoidance plans. Labelled PRACTICE COPY; they never change live data or a spacecraft.
2. **Historical CDM data**: real past warning messages from the European Space Agency's Kelvins dataset, used to train
   and test the AI models.
3. **Live public data**: today's real satellite positions (from CelesTrak) and today's real conjunction warnings (from
   Space-Track).

## Getting started (step by step)

1. Open the website. The **Home** page plays a short intro (press **Skip intro** to jump past it).
2. On the Ground Station laptop choose **Workspace**. On the Simulator laptop choose **Simulation** (**Enter Simulation**).
3. Pair the two laptops (see "Pairing the laptops"): the Ground Station enters the operator token, then gives the
   Simulator a six-digit code.
4. On the Ground Station, start at **Mission Overview**. Use the left menu to move between pages.
5. To see real satellites, open **Live Monitoring** and press **Start live monitoring**.
6. To see today's real collision warnings and debris threats, open **Current Conjunctions**.
7. To try the AI, open **AI Risk Prediction**, press **Random held-out dangerous event**, then **Run prediction**.
8. Stuck? Press the **LLUVIA** button (bottom right of the Ground Station) and ask in your own words.

## Home page

The first page. It shows the project name, a short intro animation and two ways in:

- **Simulation**: opens the 3D Simulator (use this on Laptop 01).
- **Workspace**: opens the Ground Station (use this on Laptop 02).
- **About**: what the project is. **System readiness** shows whether the server, models and data are ready.
- **Skip intro** skips the animation. The top menu (Simulation, Workspace, About) works at any time.

## Pairing the laptops (Mission Link)

ORBIS allows exactly **one Simulator and one Ground Station** at a time. Pairing decides which laptops those are.

1. **Ground Station first**: when the Workspace opens, a box asks for the **operator token**. Type the token the team set
   in the server's `.env` file (`ORBIS_OPERATOR_TOKEN`) and press **Claim**.
2. **Then the Simulator**: on the Ground Station open **System Settings**, find **Mission Link** and press
   **Pair simulator**. A six-digit code appears (valid for 5 minutes, single use; there is also a one-click link).
   On the Simulator laptop, type the code in the pairing box and press **Pair**.
3. Done. The top bar shows the link as synchronised.

Good to know:

- Pairing is remembered, even after the server restarts, so you normally pair only once.
- **Unpair simulator** (System Settings → Mission Link) removes the Simulator's pairing.
- Keep **one tab per role**. If you open a second Ground Station (or Simulator) tab on the same computer, the newer tab
  takes over and the older one shows "This role is now open in another tab". Press **Use this tab** to take the role back.
- The laptops send a heartbeat every 2 seconds. A laptop silent for 6 seconds counts as disconnected and catches up
  automatically when it comes back.

## Simulator screen (Laptop 01)

A full-screen 3D view of Earth. What is on it:

- **Top left**: ORBIS logo (back to Home), the link badge, a **Live** / **Stale state** pill (Live = receiving fresh
  data), the session name, the simulation clock (or the live UTC clock in live mode) and a tag saying whether you see a
  **PRACTICE COPY** or **LIVE MONITORING**.
- **Top right, Camera menu** (keyboard keys **1-3**):
  1. **Globe**: the whole Earth. Click a satellite to fly to it and follow it.
  2. **Conjunction inspection**: zooms to the two objects that come close.
  3. **Manoeuvre comparison (hypothetical)**: shows the original orbit and the "what if we fire the engine" orbits.
- **Overlay buttons** (practice copy): **Labels**, **Orbits**, **Velocity**, **Closest approach**, **Uncertainty**.
  Click to switch each one on or off.
- **FPS counter**: how smoothly the 3D view runs.
- **Bottom left (practice copy)**: one button per object (click to select it), its altitude, speed, inclination and
  orbit period, and the **Closest approach** box: when it happens, the miss distance in km and the relative speed.
- **Context panel (right side, live mode)**: **⌕** searches the catalogue; the selected objects (up to 4) are listed with
  their colour. For a selected satellite it shows **Close approaches** (every object within 50 km in the next 24 hours),
  **Fuel used so far (estimate)**, a ground map, **Follow**, **Pin** (keep the selection when clicking another object),
  **Note**, and nearby objects within a radius you choose. See "Close approaches, avoidance planner and fuel used".
- **Avoidance planner** button: opens the planner for practice copies (see "Close approaches, avoidance planner and
  fuel used").
- **Bottom left (live mode)**: the colour legend, the selected object's details, **Track** / **Stop tracking (Esc)**.
  Click any dot to fly to it and follow it. **Shift-click 2-4 dots** to inspect their closest approaches.
- **Debris watch colours (live mode)**: objects in an upcoming real debris conjunction from Space-Track are drawn larger,
  orange for ELEVATED and red for HIGH. Click one to see its partner, the time of closest approach and the published Pc.
- Dots are symbols with a fixed size. The selected object is drawn as a 3D model that grows as you zoom in, like the
  Earth does. It never gets smaller than a clearly visible size or than its true size.
- **Esc** stops following an object.

## Ground Station layout

- **Left menu**: the ten pages (Mission Overview, Live Monitoring, CDM Intelligence, Current Conjunctions, AI Risk
  Prediction, Decision Center, Orbital Digital Twin, Risk Analytics, Event Logs, System Settings). The **«** button
  collapses the menu to icons.
- **Top bar**: link badge; **Session**; **Server** (connected / stale / reconnecting); **Simulator** (online or offline);
  **Latency** (how fast messages travel); **Models** (ready or not); **Mode** (live monitoring or not); **Live UTC**.
- **LLUVIA** button (bottom right): opens the assistant.
- If one page ever fails, only that page shows a short error notice with **Reload page**; the rest keeps working.

## Mission Overview page

The home page of the Ground Station: a summary of everything at once.

- **Top tiles**: in live mode, **Tracked objects** (size of the live catalogue) and **Close approaches < 50 km** (for the
  satellite selected in the Simulator, next 24 hours, with how many are under 5 km); with a practice copy loaded,
  its objects and its conjunction. Then Latest decision, Pending operator reviews, Simulation time and Model
  availability. A dash (—) means "not known yet", never a made-up value.
- **Synchronized orbital view**: a small 3D view of the same scene as the Simulator. Pick a local camera, or press
  **Request on simulator** to switch the Simulator's camera too. Scrolling over it scrolls the page; pinch to zoom.
- **Practice copy state**: position and speed numbers of the selected object in the practice copy (estimates from real
  orbit data, not on-board telemetry). With no practice copy loaded it says so.
- **Range evolution**: a chart of the distance between the two objects of the practice copy over time, with the
  closest approach marked. In live mode, close approaches are listed in the Simulator's Context panel instead.
- **Prediction history**: the latest AI predictions. **Open AI prediction** goes to that page.
- **Decision status**: the latest decision, manoeuvre candidates (generated, validated, approved, rejected), simulated
  executions and fuel used (Δv). **Open Decision Center** goes there.
- **Recent events**: the last 12 things that happened. Events saved before a restart are marked ↺.
  **Open event log** shows the full list.

## Live Monitoring page

Real satellites, right now, from public data.

1. Press **Start live monitoring**. Both laptops switch to live mode with a real UTC clock.
2. **Catalogue & data freshness**: how many objects are loaded, how old their orbit data is (fresh, aging, stale), the
   object classes and their colours, and where each group came from. **Refresh catalogue** reloads it.
3. **Spacecraft catalogue**: type a name, NORAD number or COSPAR id in **Search**, or filter by class, then click a row.
4. **Selected spacecraft**: its details. **Track on simulator** makes the Simulator fly to it and follow it; **Clear**
   deselects. In live mode the estimated position (latitude, longitude, altitude, speed) updates every second.
   For objects on the debris watch, a **Debris watch** line shows the conjunction they are in.
5. **Nearest objects now**: the closest catalogued objects to the selected one, right now.
6. **Passes over** a ground location: when the object can be seen from there.
7. **Upcoming close approaches (preliminary)**: screens the next 24 hours for close passes to the selected object.
8. **Conjunction inspection (2-4 objects)**: type 2-4 NORAD numbers (for example `20580, 19573, 14699`) and press
   **Inspect** to compute their closest approaches over 24 hours (miss distance only; no collision probability).
9. **Hypothetical what-if**: choose a **Lead** time and a **Target** distance, then **Run what-if** to see what a small
   engine burn would do. It is a "what if", never a real command.
10. **ISS public telemetry** (only for the ISS, if switched on) and **Data provenance & attribution** (where data comes from).

Positions are estimates computed with SGP4 from published orbit data, not live tracking. ORBIS never invents a collision
probability for these objects because the public data has no uncertainty information.

## CDM Intelligence page

Browse the historical warning messages (CDMs) the AI learned from (ESA Kelvins dataset).

- A **CDM** (Conjunction Data Message) is a warning that two objects will pass close. Each event is a series of CDMs
  sent over several days as the prediction gets better.
- **Filters**: by split (**train**, **val**, **test**, or excluded) and by final risk (all, dangerous, not dangerous).
  An event is "dangerous" if its final risk is 1 in a million (10⁻⁶) or more.
- The table shows each event's number of CDMs, the object type, its final risk (as log10; −30 means zero) and the
  **Recommendation (48 h)**: what ORBIS would have advised two days before closest approach, with a confidence label.
  "—" means the event had no message two days or more before closest approach.
- **Prev / Next** turn pages. Click an event to see its risk history.
- The data was split in time order (training, then validation, then test), so the test events really are "unseen future"
  events for the AI.

## Current Conjunctions page

Today's real close-approach warnings from Space-Track.org.

- The header says how many messages were received in the last 3 days and how old the data is (refreshed at most hourly).
- **Debris watch**: conjunctions that involve debris. It shows how many are still to come, their **tier** (HIGH,
  ELEVATED, MONITOR), which **breakup** the debris came from (for example "FENGYUN 1C DEB" comes from the FENGYUN 1C
  break-up) and which object is threatened.
  - HIGH: published Pc ≥ 1e-3, or ≥ 1e-4 and rising at least 10 times across updates. ELEVATED: Pc ≥ 1e-4.
  - These tiers are ORBIS's display rule, not an official standard.
- **Debris conjunctions only** switch: hide or show conjunctions without debris.
- **Events table**: objects, time of closest approach (TCA, UTC), number of updates, latest Pc and miss distance.
  Click a row to see the Pc history chart of that event.
- Pc and miss distance are Space-Track's published numbers, not ORBIS's. These messages are shown, not fed into the AI.

## AI Risk Prediction page

Ask the trained AI about one historical event.

1. Type an **Event id**, or press **Random held-out dangerous event** / **Random held-out low-risk event**.
2. Choose the **horizon**: how many days before closest approach (6, 5, 4, 3 or **2 days = 48 h**, the main one).
3. Press **Run prediction**.

What you see:

- **Recommendation**: **NO MANOEUVRE**, **MANOEUVRE ASSESSMENT** (take a closer look and maybe plan a burn) or
  **HUMAN REVIEW** (a person must decide), with a confidence label:
  - **High**: the whole uncertainty range is on one side of the danger line. On test data these were right about 99 % of the time.
  - **Medium**: the range crosses the danger line, so be careful.
  - **Low**: human review, too few or incomplete messages, or unusual inputs.
  - Also shown: the calibrated probability of danger and the reasons.
- **Predicted final reported risk** (the risk value) and the **uncertainty range** that contains it (90 % range).
- **Model comparison on this event**: what each model (baseline, XGBoost, GRU, LSTM, hybrid, random forest, logistic) says.
- **Why — feature contributions**: which inputs pushed the risk value up or down (TreeSHAP). It explains the model,
  not the physics.
- **Deep-learning X-ray scan**: what the GRU neural network paid attention to across the message sequence.
- **Retrospective reference**: what really happened at the end of this past event, for comparison.
- Only messages sent before the chosen horizon are used, so the AI never "peeks" at the future.

## Decision Center page

Turns evidence into a recommended action for the current practice copy. Nothing is ever executed automatically.
It needs a practice copy: press **Plan avoidance** on a close approach in the Simulator (or place an object in the
Avoidance planner) first.

1. Optionally choose a prediction in **Link prediction** (one you ran on the AI Risk Prediction page).
2. Press **Assess decision**.
3. Read the result: the outcome (NO MANOEUVRE, MANOEUVRE ASSESSMENT or HUMAN REVIEW), the **Evidence** (physical:
   miss distance and time of closest approach from the scenario; model: the linked prediction), the **Policy checks**
   (pass / fail / escalate), and **Explainability** for the linked prediction.
- **Mission decision policy**: the thresholds the rules use.
- **Cost-sensitive decision policy**: weighs a missed danger, a false alarm and a human review. Choose a horizon and a
  review cap and press **Optimise thresholds** to see the best thresholds for those costs.

## Orbital Digital Twin page

Plan a hypothetical engine burn ("manoeuvre") safely before anything happens. It works on the loaded practice copy
(made with **Plan avoidance** in the Simulator); with none loaded, there is nothing to manoeuvre.

1. Set **Burn at (s)** (when, in simulation seconds) and the **Δv** (change of speed, m/s) in the R (radial),
   T (in-track) and N (cross-track) directions, or press a preset such as **In-track +0.6 m/s, in 2 min**.
2. Press **Simulate candidate (preview)**. The twin computes the new orbit and the new miss distance and runs safety checks.
3. **Show comparison on simulator** draws the original and new orbits on the Simulator.
4. To approve: **Approve…**, type the operator token, tick the acknowledgement, **Confirm approval**. The burn is then
   *simulated* at its time. **Reject** / **Dismiss** records that the operator said no.
5. **Simulated execution history** lists the burns that were simulated, with the miss distance before and after.

Extra tools lower on the page:

- **Manoeuvre optimisation**: set the TOPSIS weights and **Run optimisers** (about 15 s) to find good burns.
- **Counterfactual digital twin**: choose a reference candidate and **Build branches** to compare "what if" futures;
  click a branch to show it.
- **Secondary conjunction screening**: checks that a burn does not create a new close approach with other objects.

Increased separation alone does not guarantee real-world safety; everything here is simulated.

## Risk Analytics page

How good the AI models are, measured on unseen test events.

- Choose a **Horizon** at the top.
- **Model table**: for each model, error of the risk value (MAE, RMSE), how well it ranks dangerous events (PR-AUC with
  a 95 % confidence interval), precision, recall, F2, dangerous events missed, false alarms and Brier score.
  Highlighted rows are the deployed models: the alarm (B0 baseline) and the risk value (B1 XGBoost or RF).
- **Reliability chart**: are the predicted probabilities honest?
- **PR-AUC by forecast horizon**: how quality changes from 6 days to 2 days before closest approach.
- **Multi-horizon warnings**, **Ablation at 48 h**, **Shadow mode & drift**: deeper studies.
- **Prediction / decision history** and **manoeuvre candidates** for this session.
- Overlapping confidence intervals mean the difference between two models is not proven.

## Event Logs page

Everything the server recorded: pairing, predictions, decisions, manoeuvres, LLUVIA questions, connections.

- Filter by **event kind** or **search** the messages.
- **Export CSV** (spreadsheet), **Export report** (full Markdown report of the session) or **Report (JSON)**.
- The log is saved to the database (Supabase), so it survives restarts.

## System Settings page

- **Mission Link**: who is paired and online. **Pair simulator** gives a six-digit code; **Unpair simulator** removes it.
- **Server components**: health of the API, session manager, database, orbital engine, models, operator token and
  network. "ok" is good; "not_configured" or "error" needs attention.
- **This client**: this laptop's role, connection, latency and session details.
- **Data and safety policy**: the rules ORBIS always follows (no real commands, data kinds kept apart).

## LLUVIA assistant

The chat assistant on the Ground Station (button at the bottom right).

- Ask in plain words: about the website ("how do I run a prediction?"), satellites ("where is the ISS?"),
  debris ("which debris conjunction is most dangerous?"), or the data.
- It can also act for you: open a page, select a satellite or point the Simulator's camera at it.
- Under each answer it lists the tools it used, so you can see where the numbers came from.
- It cannot approve or execute manoeuvres, and it never invents a collision probability.
- It uses Google Gemini first, then Groq, then OpenRouter if one is busy.

## Close approaches, avoidance planner and fuel used

Which debris or satellites might hit (collide with) my satellite, how to compare their trajectories, and how to plan
a way around them (for example: "is anything going to collide with the ISS?" — select the ISS in the Simulator and
read its Close approaches list). Everything starts from real public data; nothing is staged.

- **Close approaches** (Context panel, after you select a satellite): every catalogued object that comes within 50 km
  in the next 24 hours, closest first, with the time, distance, place (latitude, longitude, height) and relative speed.
  Passes under 5 km are red. Where Space-Track publishes an official warning, its collision chance is shown.
- **Compare trajectories**: tick objects in that list (up to 3) to draw their paths with the selected satellite and see
  whether and where they meet: the time and the point in space of their closest approach.
- **Plan avoidance**: makes a practice copy of that real close approach (same meeting time, place and distance,
  starting 90 minutes before) and opens the **Avoidance planner**. **Find avoidance paths** runs four optimisers;
  every path is checked by the numerical twin and drawn in 3D (cyan = valid). Each path shows the dodge burn, the
  return burn back to the original orbit size and the fuel, from the rocket equation with a mass and engine Isp that
  you set (real values are not published). Approving a burn stays with the Ground Station.
- **Practice: place an object yourself**: copy any real satellite and put debris or a satellite in its path.
- **Fuel used so far**: reads a year of the satellite's published orbit history from Space-Track and finds sudden
  changes of orbit size or tilt that air drag cannot cause (manoeuvres). The total speed change is a lower bound.
- **Back to live monitoring** leaves the practice copy.

## Words explained (glossary)

- **Conjunction**: two objects in space passing close to each other.
- **TCA**: Time of Closest Approach.
- **Miss distance**: how far apart they are at TCA.
- **Pc**: probability of collision, between 0 and 1 (1e-4 means 1 in 10,000).
- **log10 risk**: Pc written as a power of ten (−6 means 10⁻⁶ = 1 in a million; −30 means zero).
- **CDM**: Conjunction Data Message, the official warning for one conjunction, updated over several days.
- **Horizon**: how many days before TCA the prediction is made (48 h = 2 days is the main one).
- **Debris**: dead objects and fragments, for example pieces from a satellite break-up.
- **Manoeuvre / burn**: firing a satellite's engine to change its orbit. **Δv** (delta-v) is the speed change, in m/s.
- **RTN**: directions relative to the satellite: Radial (up/down), Transverse or in-track (forward/back), Normal (sideways).
- **Practice copy**: a copy of a real close approach (or of a real satellite with an object you place) used to try
  avoidance burns. Labelled PRACTICE COPY; it never changes live data or any spacecraft.
- **SGP4**: the standard method for computing a satellite's position from its published orbit data.
- **NORAD number**: a satellite's catalogue number (the ISS is 25544).
- **PR-AUC**: a 0-1 score of how well a model ranks dangerous events above safe ones; higher is better.
- **Confidence label**: High, Medium or Low (see AI Risk Prediction).

## Troubleshooting

- **A page shows "hit an error and was stopped"**: press **Reload page**. Only that page stopped.
- **"Waiting for the mission server" / dashes everywhere**: this laptop is not connected or not paired. Pair it (see
  "Pairing the laptops") and check that the server is running.
- **"This role is now open in another tab"**: two tabs of the same role are open. Close one, or press **Use this tab**.
- **Disconnected, or the top bar says "reconnecting" or "stale"**: the connection dropped. ORBIS reconnects by itself and
  catches up. If it keeps happening, check for a second tab of the same role and that the server is running.
- **LLUVIA says "unavailable"**: the AI keys are missing on the server, or all three providers are busy. Try again in a minute.
- **Current Conjunctions is empty or shows an error**: the Space-Track login is not set on the server, or Space-Track is busy.
- **Live Monitoring shows 0 objects**: the catalogue is still loading; wait a few seconds or press **Refresh catalogue**.
- **Close approaches says no object comes within 50 km**: that is the real answer for the next 24 hours; nothing is
  made up. Try another satellite (busy orbits such as Starlink or the ISS have more).
- **Fuel used so far shows an error**: it needs the Space-Track login on the server; the history is read at most once a
  day per satellite.
- **Avoidance planner finds no path**: the warning time is too short for the burn limit (1 m/s). Start the practice
  copy earlier (more minutes before the meeting).
- **Digital Twin or Decision Center are empty**: no practice copy is loaded. Use **Plan avoidance** in the Simulator.
