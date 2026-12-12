# Onboard Vision Module — design proposal (not yet built)

Status: **proposed**, to be built after Phase 05. Nothing here is implemented yet.

## What it is, and what it is not

VYOMA's SW-5 core uses two model families on **historical CDM time series** (no images):

| Model | Input | Output | Where it shows up in the simulation |
|---|---|---|---|
| LSTM / GRU (deep learning) | sequence of CDMs available ≥ 48 h before TCA | temporal embedding + risk forecast | Prediction panel on the ground station; risk + model version on the simulator HUD |
| XGBoost (machine learning) | engineered CDM features (+ LSTM embedding in the hybrid) | predicted final risk, calibrated danger probability | Drives the Decision Center outcome, which the simulator visualises (conjunction view → candidate trajectories → approved burn) |

The onboard camera idea is a **third, separate deep-learning model** — a vision detector. It does not replace
the CDM models and must not be presented as the SW-5 risk predictor.

## Physical honesty first

* Real LEO conjunctions are found by **ground tracking** (radar/optical) → CDMs. A spacecraft's own camera is not
  how operators screen conjunctions.
* At typical crossing speeds (5–15 km/s) and miss distances (hundreds of metres to km), the secondary crosses a
  narrow camera field of view in **milliseconds** and is at most a few pixels. VYOMA's Scenario A (62° crossing,
  ~10 km/s) would show essentially nothing on a camera.
* So the vision demo needs a **low-relative-velocity (near co-orbital) scenario** — e.g. a defunct object drifting
  at tens of m/s relative speed — where an onboard camera genuinely sees it for minutes. This becomes an
  additional synthetic scenario (Scenario D), clearly labelled.

## Pipeline

1. **Camera** — a virtual onboard camera rigidly attached to VYOMA-1 (fixed FOV, e.g. 20°, 1280×720), rendered
   by the simulator from the server's authoritative state. Shown as a picture-in-picture "ONBOARD CAMERA
   (SIMULATED)" view.
2. **Training data (synthetic, auto-labelled)** — Blender (now installed) renders thousands of frames with the
   VYOMA models: random range (50 m–20 km), bearing, sun angle, Earth/limb/star backgrounds, motion blur,
   sensor noise. Because the scene is generated, exact bounding boxes / centroids come for free from projection.
   Includes negatives (stars, Earth limb, glints) and sub-pixel point targets.
3. **Model** — PyTorch detector, small enough for real time:
   * resolved targets: `torchvision` SSDLite/MobileNetV3 or Faster R-CNN MobileNet (permissive licences);
   * unresolved point/streak targets: a small CNN on frame-differenced crops.
   Trained with the same rules as Phase 05: held-out test set, no leakage, reported metrics only from runs.
4. **Inference** — the simulator sends a downscaled frame (2–5 Hz) to `POST /api/vision/detect` on the same
   host; the server runs the detector off the event loop and broadcasts `VISION_DETECTION`
   {bbox, confidence, estimated bearing, model version} to both laptops.
5. **Ground truth check (live)** — because the physics engine knows where the secondary really is, every
   detection is scored live: detected / missed, bearing error, range at first detection. This shows the model
   actually works rather than being a scripted overlay.
6. **Evaluation** — mAP@0.5, recall vs range and vs apparent size, false alarms per hour, latency. All on the
   synthetic test set, and labelled as such (sim-to-real gap acknowledged).

## Rules it must follow

* Detections are **situational awareness only**: they never set collision probability and never trigger or
  approve a manoeuvre. Decisions stay with the CDM models + operator.
* UI labels: "Simulated camera", "Synthetic-trained detector", model version, live accuracy vs ground truth.
* No claims about real-sensor performance.

## Effort estimate
Dataset generation script + training + endpoint + overlay ≈ one extra phase of work, after Phase 05
(so the ML infrastructure, registry and evaluation code already exist).
