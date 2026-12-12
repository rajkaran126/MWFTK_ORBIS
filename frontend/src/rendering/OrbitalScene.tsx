// The shared 3D orbital scene (full simulator on Laptop 1, compact view on the ground station).
// Positions come from the authoritative server state; between 10 Hz samples they are interpolated
// with the same two-body model purely for display. Camera-relative ("floating origin") rendering keeps
// metre-scale detail stable at planetary distances.
import { memo, Suspense, useCallback, useEffect, useMemo, useRef, useState, type MutableRefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Environment, Lightformer, Line, OrbitControls, useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { Earth, R_E, Stars, Sun } from "./Earth";
import { Moon, StarMapBackground } from "./Sky";
import { eciDirToScene, eciToScene, M_PER_UNIT, propagate } from "../simulation/orbit";
import type { MissionState, Vec3 } from "../types/mission";
import "./scene.css";
import { LIVE_KEY, LiveLayer, liveObjectState } from "./LiveLayer";
import { MODEL_VISIBLE_KM, markerMaterial } from "./markers";

export type CameraMode = "global" | "network" | "follow" | "conjunction" | "comparison" | "execution" | "free" | "cinematic" | "live_follow";
export const CAMERA_MODES: { id: CameraMode; label: string }[] = [
  { id: "global", label: "Global Earth" }, { id: "network", label: "Orbital network" },
  { id: "follow", label: "Satellite follow" }, { id: "conjunction", label: "Conjunction inspection" },
  { id: "comparison", label: "Manoeuvre comparison" }, { id: "execution", label: "Simulated execution" },
  { id: "free", label: "Free camera" }, { id: "cinematic", label: "Cinematic" },
  { id: "live_follow", label: "Live spacecraft follow" },
];
/** Visual enlargement of spacecraft models per camera mode (1 = true physical size). */
export const MODEL_SCALE: Record<CameraMode, number> = {
  global: 1, network: 1, conjunction: 1, comparison: 1, follow: 1, execution: 1, free: 1, cinematic: 1, live_follow: 1, // models are never enlarged
};

export interface Quality { dpr: number; segments: number; stars: number; clouds: boolean; label: string }
export const QUALITY: Record<string, Quality> = {
  low: { label: "Low", dpr: 1, segments: 64, stars: 2500, clouds: false },
  medium: { label: "Medium", dpr: 1.25, segments: 96, stars: 4500, clouds: true },
  high: { label: "High", dpr: 1.5, segments: 160, stars: 7000, clouds: true },
  ultra: { label: "Ultra", dpr: 2, segments: 256, stars: 10000, clouds: true },
};

export interface Overlays { labels: boolean; trajectories: boolean; velocity: boolean; tca: boolean; uncertainty: boolean }
export interface PerfSample { fps: number; minFps: number; p95FrameMs: number; frames: number }

// ?sky=off disables the real star map (procedural stars instead), e.g. on weak GPUs.
const SKY_ENABLED = typeof location === "undefined" || new URLSearchParams(location.search).get("sky") !== "off";
const COLORS = { primary: "#7952cc", secondary: "#f0a830", marker: "#ffffff", candidateOk: "#22d3ee", candidateBad: "#ff5a4f", candidateApproved: "#67e8f9" };
const MODEL_URL: Record<string, string> = {
  "vyoma-primary": "/assets/models/vyoma-primary.glb",
  "secondary-rocket-body": "/assets/models/secondary-rocket-body.glb",
};
Object.values(MODEL_URL).forEach((u) => useGLTF.preload(u));

interface Live { r: Vec3; v: Vec3 } // ECI km, km/s
type LiveMap = Record<string, Live>;

function liveStates(m: MissionState): LiveMap {
  const out: LiveMap = {};
  if (m.session?.operating_mode === "live_monitoring") {
    const entries = m.session.live?.entries ?? [];
    const i = entries.findIndex((e) => e.norad_id === m.session?.live?.selected);
    const st = i >= 0 ? liveObjectState(m, i) : null;
    if (st) out[LIVE_KEY] = st;
    return out; // the synthetic objects are not part of live monitoring
  }
  if (!m.clock || m.stateReceivedAt == null) return out;
  const dt = m.clock.running && !m.stale ? Math.min(3, (performance.now() - m.stateReceivedAt) / 1000) * m.clock.time_scale : 0;
  for (const o of m.objects) {
    const [r, v] = propagate(o.r_km, o.v_km_s, dt);
    out[o.object_id] = { r, v };
  }
  return out;
}

const v3 = (a: Vec3) => new THREE.Vector3(a[0], a[1], a[2]);

type LayerRef = MutableRefObject<HTMLDivElement | null>;
type EarthRef = MutableRefObject<THREE.Group | null>;

/** Screen-space label: a plain DOM element positioned every frame (no extra React roots).
 *  Hidden when behind the camera or occluded by the Earth. */
function ScreenLabel({ layer, earth, text, cls = "sc-label" }: { layer: LayerRef; earth: EarthRef; text: string; cls?: string }) {
  const anchor = useRef<THREE.Object3D>(null);
  const el = useMemo(() => { const d = document.createElement("div"); d.className = cls; return d; }, [cls]);
  useEffect(() => { el.textContent = text; }, [el, text]);
  useEffect(() => { layer.current?.appendChild(el); return () => el.remove(); }, [el, layer]);
  const tmp = useMemo(() => ({ p: new THREE.Vector3(), c: new THREE.Vector3(), d: new THREE.Vector3() }), []);
  useFrame(({ camera, size }) => {
    if (!anchor.current) return;
    anchor.current.getWorldPosition(tmp.p);
    // occlusion: does the camera->label segment pass through the Earth sphere?
    let hidden = false;
    if (earth.current) {
      earth.current.getWorldPosition(tmp.c);
      tmp.d.copy(tmp.p).sub(camera.position);
      const L = tmp.d.length(); tmp.d.divideScalar(L);
      const oc = tmp.c.clone().sub(camera.position);
      const t = oc.dot(tmp.d);
      if (t > 0 && t < L && oc.lengthSq() - t * t < R_E * R_E * 0.995) hidden = true;
    }
    const n = tmp.p.clone().project(camera);
    hidden ||= n.z > 1 || n.z < -1 || Math.abs(n.x) > 1.1 || Math.abs(n.y) > 1.1;
    el.style.display = hidden ? "none" : "";
    if (!hidden) el.style.transform = `translate(${(n.x * 0.5 + 0.5) * size.width}px, ${(-n.y * 0.5 + 0.5) * size.height}px) translate(-50%, -150%)`;
  });
  return <object3D ref={anchor} />;
}

/** Velocity-aligned attitude (assumed for display): +X along velocity, +Y toward zenith. */
function attitude(rScene: THREE.Vector3, vScene: THREE.Vector3, q: THREE.Quaternion) {
  const x = vScene.clone().normalize();
  const y = rScene.clone().normalize().sub(x.clone().multiplyScalar(rScene.clone().normalize().dot(x))).normalize();
  const z = new THREE.Vector3().crossVectors(x, y);
  q.setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, y, z));
}

function Spacecraft({ id, model, live, scaleRef, label, showLabel, showVelocity, layer, earth, color }: {
  id: string; model: string; live: MutableRefObject<LiveMap>; scaleRef: MutableRefObject<number>;
  label: string; showLabel: boolean; showVelocity: boolean; layer: LayerRef; earth: EarthRef; color: string;
}) {
  // fixed-size marker shown only when the true-size model is too far away to be seen
  const marker = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    const c = new THREE.Color(color);
    geo.setAttribute("position", new THREE.Float32BufferAttribute([0, 0, 0], 3));
    geo.setAttribute("color", new THREE.Float32BufferAttribute([c.r, c.g, c.b], 3));
    geo.setAttribute("size", new THREE.Float32BufferAttribute([10], 1));
    const pts = new THREE.Points(geo, markerMaterial());
    pts.frustumCulled = false;
    return pts;
  }, [color]);
  const _w = useMemo(() => new THREE.Vector3(), []);
  const { scene } = useGLTF(MODEL_URL[model] ?? MODEL_URL["vyoma-primary"]);
  const obj = useMemo(() => scene.clone(true), [scene]);
  const g = useRef<THREE.Group>(null);
  const body = useRef<THREE.Group>(null);
  const arrow = useMemo(() => new THREE.ArrowHelper(new THREE.Vector3(1, 0, 0), new THREE.Vector3(), 1, 0x5dcaf0), []);
  useFrame(({ camera }) => {
    const s = live.current[id];
    if (!s || !g.current || !body.current) return;
    marker.visible = g.current.getWorldPosition(_w).distanceTo(camera.position) > MODEL_VISIBLE_KM / 1000;
    const r = v3(eciToScene(s.r)), vel = v3(eciDirToScene(s.v));
    g.current.position.copy(r);
    attitude(r, vel, body.current.quaternion);
    body.current.scale.setScalar(scaleRef.current / M_PER_UNIT);
    arrow.visible = showVelocity;
    arrow.setDirection(vel.clone().normalize());
    const len = Math.max(0.25, scaleRef.current * 20 / M_PER_UNIT);
    arrow.setLength(len, len * 0.2, len * 0.08);
  });
  return (
    <group ref={g}>
      <group ref={body}><primitive object={obj} /></group>
      <primitive object={marker} />
      <primitive object={arrow} />
      {showLabel && <ScreenLabel layer={layer} earth={earth} text={label} />}
    </group>
  );
}

export type FreeTarget = "primary" | "secondary" | "earth" | "tca";
export const FREE_TARGETS: { id: FreeTarget; label: string }[] = [
  { id: "primary", label: "Selected spacecraft" }, { id: "secondary", label: "Secondary object" },
  { id: "earth", label: "Earth" }, { id: "tca", label: "Closest-approach point" },
];

/** Cinematic director: a cycle of shots, each defined in the primary's local frame (velocity, zenith, side), with
 *  hard cuts between them. Purely a camera choreography over the authoritative state — it never moves objects. */
interface Shot { name: string; dur: number; scale: number; focus: "primary" | "mid"; offset: (u: number, f: Frame) => THREE.Vector3; look?: (u: number, f: Frame) => THREE.Vector3 }
interface Frame { pv: THREE.Vector3; up: THREE.Vector3; side: THREE.Vector3; mid: THREE.Vector3; midFrame: { pv: THREE.Vector3; up: THREE.Vector3; side: THREE.Vector3 } }
const M = 1e-6; // scene units per metre
const comb = (f: Frame, v: number, u: number, s: number) =>
  f.pv.clone().multiplyScalar(v).add(f.up.clone().multiplyScalar(u)).add(f.side.clone().multiplyScalar(s));
export const SHOTS: Shot[] = [
  { name: "Low chase", dur: 7, scale: 1, focus: "primary", offset: (u, f) => comb(f, -(34 - 10 * u) * M, -5 * M, 7 * M) },
  { name: "Side tracking", dur: 7, scale: 1, focus: "primary", offset: (u, f) => comb(f, (-12 + 24 * u) * M, 4 * M, 26 * M) },
  { name: "Top-down over Earth", dur: 6, scale: 1, focus: "primary", offset: (u, f) => comb(f, -6 * M, (38 + 8 * u) * M, 2 * M) },
  { name: "Fly-by", dur: 6, scale: 1, focus: "primary", offset: (u, f) => comb(f, (70 - 140 * u) * M, 3 * M, 11 * M) },
  { name: "Solar array close-up", dur: 6, scale: 1, focus: "primary", offset: (u, f) => comb(f, (3 - 2 * u) * M, 2.2 * M, (7.5 + u) * M) },
  // aim below the spacecraft so the Earth's limb (~23 deg below the local horizon at 550 km) is in frame
  { name: "Earth-limb wide", dur: 7, scale: 1, focus: "primary", offset: (u, f) => comb(f, -(2.4 - 0.4 * u) * 1e-3, 0.15e-3, 0.9e-3),
    look: (_u, f) => comb(f, 0, -0.45e-3, 0) }, // craft ~7 deg above centre, limb ~12 deg below (42 deg FOV)
  { name: "Conjunction overview", dur: 8, scale: 1, focus: "mid",
    offset: (u, f) => comb({ ...f, ...f.midFrame }, -0.8, 0.9 + 0.2 * u, 1.4) },
  { name: "Orbit overview", dur: 7, scale: 1, focus: "primary", offset: (u, f) => comb(f, -2.4 + u, 1.6, 2.2) },
];
const SHOT_CYCLE = SHOTS.reduce((a, s) => a + s.dur, 0);

/** Free camera: orbit/pan/zoom around a chosen target that is followed through the floating origin. Models stay at
 *  true physical size at every distance; distant objects are represented by fixed-size markers instead. */
function freeScale(_distUnits: number, _target: FreeTarget) {
  return 1;
}

export const FREE_ZOOM_PRESETS_KM = [0.03, 1, 100, 2000, 30000];

function CameraRig({ mode, freeTarget, freeZoom, live, mission, focusRef, scaleRef, root }: {
  mode: CameraMode; freeTarget: FreeTarget; freeZoom?: { km: number; n: number }; live: MutableRefObject<LiveMap>; mission: MutableRefObject<MissionState>;
  focusRef: MutableRefObject<THREE.Vector3>; scaleRef: MutableRefObject<number>; root: MutableRefObject<THREE.Group | null>;
}) {
  const { camera } = useThree();
  const t0 = useRef(performance.now());
  const offset = useRef(new THREE.Vector3(0, 6, 22));
  const lastShot = useRef(-1);
  const prevMode = useRef(mode);
  // free-camera distance presets: move along the current view direction to the requested distance
  useEffect(() => {
    if (mode !== "free" || !freeZoom) return;
    const minD = freeTarget === "earth" ? R_E * 1.08 : 12 * M;
    const dir = camera.position.lengthSq() ? camera.position.clone().normalize() : new THREE.Vector3(0, 0.3, 1).normalize();
    camera.position.copy(dir.multiplyScalar(Math.max(minD, freeZoom.km / 1000)));
  }, [freeZoom?.n]); // eslint-disable-line react-hooks/exhaustive-deps
  useFrame((_, dtRaw) => {
    const dt = Math.min(dtRaw, 0.1);
    const m = mission.current;
    const meta = m.session?.objects_meta ?? [];
    const liveMode = m.session?.operating_mode === "live_monitoring";
    const primId = liveMode ? LIVE_KEY : m.session?.selected_object ?? meta.find((o) => o.role === "primary")?.object_id;
    const prim = primId ? live.current[primId] : undefined;
    const secId = meta.find((o) => o.role === "secondary")?.object_id;
    const sec = secId ? live.current[secId] : undefined;
    const pr = prim ? v3(eciToScene(prim.r)) : new THREE.Vector3();
    const pv = prim ? v3(eciDirToScene(prim.v)).normalize() : new THREE.Vector3(1, 0, 0);
    const up = pr.lengthSq() ? pr.clone().normalize() : new THREE.Vector3(0, 1, 0);
    const side = new THREE.Vector3().crossVectors(pv, up).normalize();
    const c = m.session?.conjunction;
    const mid = c ? v3(eciToScene(c.r_primary_km)).add(v3(eciToScene(c.r_secondary_km))).multiplyScalar(0.5)
      : sec ? pr.clone().add(v3(eciToScene(sec.r))).multiplyScalar(0.5) : pr.clone();
    // local frame at the closest-approach point (independent of where the primary currently is)
    const mUp = mid.lengthSq() ? mid.clone().normalize() : new THREE.Vector3(0, 1, 0);
    const mSide = new THREE.Vector3().crossVectors(mUp, Math.abs(mUp.y) > 0.95 ? new THREE.Vector3(1, 0, 0) : new THREE.Vector3(0, 1, 0)).normalize();
    const midFrame = { up: mUp, side: mSide, pv: new THREE.Vector3().crossVectors(mSide, mUp) };
    const km = 1 / 1000;
    const k = 1 - Math.exp(-dt * 2.5);
    let lookAt = new THREE.Vector3();
    let focus = new THREE.Vector3();
    let want = offset.current.clone();
    let targetScale = MODEL_SCALE[mode];
    let snap = false;
    let shotName: string | null = null;

    if (prevMode.current !== mode) {
      if (mode === "cinematic") { t0.current = performance.now(); lastShot.current = -1; }
      prevMode.current = mode;
    }
    switch (mode) {
      case "global": want.set(0, 6, 24); break;
      case "network": want.set(9, 13, 12); break;
      case "live_follow": focus = pr; want = pv.clone().multiplyScalar(-0.25 * km).add(up.clone().multiplyScalar(0.07 * km)).add(side.clone().multiplyScalar(0.12 * km)); break;
      case "follow": focus = pr; want = pv.clone().multiplyScalar(-0.035 * km).add(up.clone().multiplyScalar(0.012 * km)).add(side.clone().multiplyScalar(0.01 * km)); break;
      case "execution": focus = pr; want = side.clone().multiplyScalar(0.03 * km).add(up.clone().multiplyScalar(0.008 * km)).add(pv.clone().multiplyScalar(-0.012 * km)); break;
      case "cinematic": {
        let t = ((performance.now() - t0.current) / 1000) % SHOT_CYCLE, i = 0;
        while (t >= SHOTS[i].dur) { t -= SHOTS[i].dur; i++; }
        const shot = SHOTS[i];
        const f: Frame = { pv, up, side, mid, midFrame };
        focus = shot.focus === "mid" ? mid : pr;
        want = shot.offset(t / shot.dur, f);
        if (shot.look) lookAt = shot.look(t / shot.dur, f);
        targetScale = shot.scale;
        shotName = shot.name;
        if (i !== lastShot.current) { snap = true; lastShot.current = i; } // hard cut between shots
        break;
      }
      case "conjunction":
      case "comparison": {
        focus = mid;
        want = mode === "comparison"
          ? midFrame.up.clone().multiplyScalar(1.6).add(midFrame.side.clone().multiplyScalar(0.6))
          : midFrame.up.clone().multiplyScalar(0.9).add(midFrame.side.clone().multiplyScalar(1.4)).add(midFrame.pv.clone().multiplyScalar(-0.8));
        break;
      }
      case "free": {
        focus = freeTarget === "earth" ? new THREE.Vector3() : freeTarget === "tca" ? mid
          : freeTarget === "secondary" && sec ? v3(eciToScene(sec.r)) : pr;
        targetScale = freeScale(camera.position.length(), freeTarget);
        break;
      }
    }
    if (snap) {
      focusRef.current.copy(focus);
      scaleRef.current = targetScale;
    } else {
      // free mode follows its target tightly so the orbit centre does not lag a fast-moving spacecraft
      focusRef.current.lerp(focus, mode === "free" || mode === "cinematic" || mode === "live_follow" ? 1 : k); // free / live: lock onto the target (smoothing a 7.7 km/s target lags it by kilometres)
      scaleRef.current += (targetScale - scaleRef.current) * (mode === "free" ? 1 - Math.exp(-dt * 6) : k);
    }
    if (root.current) root.current.position.copy(focusRef.current).negate(); // floating origin
    if (mode !== "free") {
      if (snap || mode === "cinematic") offset.current.copy(want);
      else {
        // Distances span ~1e-5 to ~1e1 units: interpolate direction and log(distance) separately so the
        // camera actually arrives at metre-scale offsets instead of lagging by kilometres.
        const curD = Math.max(offset.current.length(), 1e-9), wantD = Math.max(want.length(), 1e-9);
        const dir = offset.current.clone().divideScalar(curD).lerp(want.clone().divideScalar(wantD), k).normalize();
        const d = Math.exp(Math.log(curD) + (Math.log(wantD) - Math.log(curD)) * k);
        offset.current.copy(dir.multiplyScalar(d));
      }
      camera.position.copy(offset.current);
      camera.up.copy(mode === "global" || mode === "network" ? new THREE.Vector3(0, 1, 0)
        : mode === "conjunction" || mode === "comparison" ? midFrame.up : up);
      camera.lookAt(lookAt);
    } else {
      offset.current.copy(camera.position); // so leaving free mode continues from the current view
    }
    (window as any).__vyomaCam = { mode, cam: camera.position.toArray(), focus: focusRef.current.toArray(), scale: scaleRef.current,
      hasPrim: !!prim, shot: shotName, freeTarget: mode === "free" ? freeTarget : null };
  });
  if (mode !== "free") return null;
  return <GlobeControls freeTarget={freeTarget} mission={mission} />;
}

/** God's Eye View-style globe controls (behaviour adapted from its Cesium camera handling, re-implemented on three.js):
 *  zoom toward the cursor on the Earth, rotate/pan speed scaled by altitude, a ground guard (eye >= 30 km above the
 *  surface), long inertia, and an eased fly-to when the live selection changes, cancelled by any manual input. */
function GlobeControls({ freeTarget, mission }: { freeTarget: FreeTarget; mission: MutableRefObject<MissionState> }) {
  const ctl = useRef<any>(null);
  const { camera, gl } = useThree();
  const earth = freeTarget === "earth";
  const flight = useRef<{ t0: number; from: number; to: number } | null>(null);
  const selected = mission.current.session?.live?.selected ?? null;
  useEffect(() => { // fly-to on a new live selection (target "selected spacecraft"): ease the range to a framing distance
    if (earth || selected == null) return;
    flight.current = { t0: performance.now(), from: camera.position.length(), to: 0.35 };
  }, [selected]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { // switching to the Earth target starts from a whole-globe view if the eye is too close
    if (earth && camera.position.length() < R_E * 1.5) flight.current = { t0: performance.now(), from: Math.max(camera.position.length(), R_E * 1.01), to: R_E * 3 };
  }, [earth]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { // any manual input cancels an automatic camera motion (God's Eye View's cancelFlight reflex)
    const el = gl.domElement, stop = () => { flight.current = null; };
    el.addEventListener("pointerdown", stop); el.addEventListener("wheel", stop, { passive: true }); el.addEventListener("touchstart", stop, { passive: true });
    return () => { el.removeEventListener("pointerdown", stop); el.removeEventListener("wheel", stop); el.removeEventListener("touchstart", stop); };
  }, [gl]);
  useFrame(() => {
    const c = ctl.current;
    if (!c) return;
    const d = camera.position.length();
    if (earth) {
      const alt = Math.max(0, d - R_E);                       // scene units (1 = 1000 km)
      const k = THREE.MathUtils.clamp(alt / d * 1.4, 0.02, 1.0);
      c.rotateSpeed = k; c.panSpeed = k; c.zoomSpeed = THREE.MathUtils.clamp(alt / 2 + 2.0, 2.0, 4);
      const minR = R_E + 0.03;                                // ground guard: 30 km above the surface
      if (d < minR) camera.position.setLength(minR);
    }
    const f = flight.current;
    if (f) {
      const u = Math.min(1, (performance.now() - f.t0) / 1600), e = u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2;
      camera.position.setLength(f.from + (f.to - f.from) * e);
      if (u >= 1) flight.current = null;
    }
  });
  const minD = earth ? R_E * 1.005 : 12 * M;
  return <OrbitControls ref={ctl} key={freeTarget} makeDefault target={[0, 0, 0]} enableDamping dampingFactor={0.06}
    minDistance={minD} maxDistance={400} screenSpacePanning={!earth} zoomSpeed={3} zoomToCursor={earth} />;
}

function PerfProbe({ out }: { out: MutableRefObject<PerfSample> }) {
  const frames = useRef<number[]>([]);
  const last = useRef(performance.now());
  const total = useRef(0);
  useFrame(() => {
    const now = performance.now();
    frames.current.push(now - last.current);
    last.current = now;
    total.current++;
    if (frames.current.length >= 60) {
      const f = frames.current.slice().sort((a, b) => a - b);
      const avg = f.reduce((a, b) => a + b, 0) / f.length;
      out.current = { fps: 1000 / avg, minFps: 1000 / f[f.length - 1], p95FrameMs: f[Math.floor(f.length * 0.95)], frames: total.current };
      (window as any).__vyomaPerf = out.current;
      frames.current = [];
    }
  });
  return null;
}

function SkyFollowsCamera({ children }: { children: React.ReactNode }) {
  const g = useRef<THREE.Group>(null);
  const { camera } = useThree();
  useFrame(() => g.current?.position.copy(camera.position));
  return <group ref={g}>{children}</group>;
}

const World = memo(function World({ missionRef, mode, freeTarget, freeZoom, quality, overlays, perf, onTextureStatus, layer, onSkyStatus }: {
  missionRef: MutableRefObject<MissionState>; sessionKey: unknown; layer: LayerRef; onSkyStatus?: (ok: boolean) => void; freeTarget: FreeTarget; freeZoom?: { km: number; n: number }; mode: CameraMode; quality: Quality; overlays: Overlays;
  perf: MutableRefObject<PerfSample>; onTextureStatus?: (s: { day: boolean; night: boolean }) => void;
}) {
  const live = useRef<LiveMap>({});
  const orientation = useRef({ gmst: 0, sun: new THREE.Vector3(1, 0, 0) });
  const moon = useRef<Vec3 | null>(null);
  const [skyMap, setSkyMap] = useState<boolean | null>(null);
  const onSky = useCallback((ok: boolean) => { setSkyMap(ok); onSkyStatus?.(ok); }, [onSkyStatus]);
  const focusRef = useRef(new THREE.Vector3());
  const scaleRef = useRef(MODEL_SCALE[mode]);
  const root = useRef<THREE.Group>(null);
  const session = missionRef.current.session;

  useFrame(() => {
    const ms = missionRef.current;
    live.current = liveStates(ms);
    const lp = ms.session?.operating_mode === "live_monitoring" ? ms.live?.payload : undefined;
    if (lp) { // live monitoring runs on the UTC clock: Earth rotation, Sun and Moon from the server's live sample
      const dt = Math.min(3, (performance.now() - (ms.live?.receivedAt ?? performance.now())) / 1000);
      orientation.current.gmst = lp.gmst_rad + 7.2921159e-5 * dt;
      orientation.current.sun.set(...eciDirToScene(lp.sun_eci));
      moon.current = lp.moon_eci_km;
      return;
    }
    const or = ms.orientation;
    if (or) {
      const gm = or.gmst_rad, sun = or.sun_eci;
      // interpolate Earth rotation with the same display clock (sidereal rate)
      const dt = ms.clock?.running && !ms.stale && ms.stateReceivedAt != null ? Math.min(3, (performance.now() - ms.stateReceivedAt) / 1000) * ms.clock.time_scale : 0;
      orientation.current.gmst = gm + 7.2921159e-5 * dt;
      orientation.current.sun.set(...eciDirToScene(sun));
      moon.current = or.moon_eci_km ?? null;
    }
  });

  const traj = useMemo(() => {
    const t = session?.trajectories ?? {};
    return Object.fromEntries(Object.entries(t).map(([id, pts]) => [id, pts.map((p) => eciToScene(p as Vec3))]));
  }, [session?.trajectories]);
  const liveMode = session?.operating_mode === "live_monitoring";
  const meta = liveMode ? [] : session?.objects_meta ?? [];
  const conj = liveMode ? null : session?.conjunction;
  // Digital-twin candidates (hypothetical) — the active orbit is drawn separately and never altered by them.
  const cands = useMemo(() => (liveMode ? [] : session?.candidates ?? [])
    .filter((c) => c.generation === session?.generation && ["validated", "rejected_by_validation", "approved"].includes(c.status))
    .map((c) => ({ id: c.candidate_id, status: c.status, pts: c.trajectory.map((p) => eciToScene(p as Vec3)) })),
  [session?.candidates, session?.generation, liveMode]);
  // 09H: the counterfactual branch selected on either laptop (server state) is drawn prominently on both
  const branchCand = session?.counterfactuals?.branches.find((b) => b.branch_id === session?.selected_branch)?.candidate_id ?? null;
  const branchPts = useMemo(() => {
    const c = (session?.candidates ?? []).find((x) => x.candidate_id === branchCand);
    return c ? c.trajectory.map((p) => eciToScene(p as Vec3)) : null;
  }, [session?.candidates, branchCand]);

  return (
    <>
      {SKY_ENABLED ? <StarMapBackground onStatus={onSky} /> : null}
      <SkyFollowsCamera>
        {skyMap !== true && <Stars count={quality.stars} />}
        <Sun orientation={orientation} />
      </SkyFollowsCamera>
      <ambientLight intensity={0.05} />
      {/* Local reflection environment for metallic spacecraft materials (no network HDRI):
          a bright sun-like source plus dim blue earthshine. Affects only standard materials (the models). */}
      <Environment resolution={64} frames={1}>
        <Lightformer form="circle" intensity={6} position={[12, 6, 4]} scale={5} />
        <Lightformer form="rect" intensity={0.8} color="#4a7bd8" position={[0, -12, 0]} rotation-x={Math.PI / 2} scale={[40, 40, 1]} />
        <Lightformer form="rect" intensity={0.15} position={[0, 12, 0]} rotation-x={-Math.PI / 2} scale={[40, 40, 1]} />
      </Environment>
      <SunLight orientation={orientation} />
      <group ref={root}>
        <Earth segments={quality.segments} clouds={quality.clouds} orientation={orientation} onTextureStatus={onTextureStatus} />
        <Moon moon={moon} segments={Math.max(48, quality.segments / 2)} />
        {overlays.trajectories && <TrajVisibility scaleRef={scaleRef}>{meta.map((o) => traj[o.object_id] && (
          <Line key={o.object_id} points={traj[o.object_id]} color={o.role === "primary" ? COLORS.primary : COLORS.secondary}
            lineWidth={1.6} transparent opacity={0.9} />
        ))}{cands.map((c) => (
          <Line key={c.id} points={c.pts} dashed dashSize={0.06} gapSize={0.04} lineWidth={c.status === "approved" ? 2.2 : 1.4} transparent opacity={0.95}
            color={c.status === "approved" ? COLORS.candidateApproved : c.status === "validated" ? COLORS.candidateOk : COLORS.candidateBad} />
        ))}{branchPts && <Line points={branchPts} color="#ffffff" lineWidth={3} transparent opacity={0.95} />}</TrajVisibility>}
        {!liveMode && <SecondaryMarkers mission={missionRef} />}
        {liveMode && <LiveLayer mission={missionRef} root={root} scaleRef={scaleRef} />}
        <ThrusterEffect live={live} scaleRef={scaleRef} primary={meta.find((o) => o.role === "primary")?.object_id} manoeuvres={session?.manoeuvres} />
        {overlays.tca && conj && <TcaMarker conj={conj} showLabel={overlays.labels} layer={layer} earth={root} />}
        <Suspense fallback={null}>
          {meta.map((o) => (
            <Spacecraft key={o.object_id} id={o.object_id} model={o.model} live={live} scaleRef={scaleRef}
              color={o.role === "primary" ? COLORS.primary : COLORS.secondary}
              label={o.name} showLabel={overlays.labels} showVelocity={overlays.velocity} layer={layer} earth={root} />
          ))}
        </Suspense>
      </group>
      <CameraRig mode={mode} freeTarget={freeTarget} freeZoom={freeZoom} live={live} mission={missionRef} focusRef={focusRef} scaleRef={scaleRef} root={root} />
      <PerfProbe out={perf} />
    </>
  );
});

/** Brief simulated-thruster effect when the server reports an executed burn: an exhaust plume opposite the
 *  delta-v and a cyan arrow along it, attached to the primary. Purely visual; the orbit change is the server's. */
function ThrusterEffect({ live, scaleRef, primary, manoeuvres }: {
  live: MutableRefObject<LiveMap>; scaleRef: MutableRefObject<number>; primary?: string;
  manoeuvres?: { candidate_id: string; executed_at: number; delta_v_eci_m_s?: Vec3 }[];
}) {
  const DURATION = 2.6;
  const g = useRef<THREE.Group>(null);
  const plume = useRef<THREE.Mesh>(null);
  const mat = useMemo(() => new THREE.MeshBasicMaterial({ color: "#ffb347", transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false }), []);
  const geo = useMemo(() => { const c = new THREE.ConeGeometry(0.35, 1, 24, 1, true); c.translate(0, -0.5, 0); return c; }, []);
  const arrow = useMemo(() => new THREE.ArrowHelper(new THREE.Vector3(1, 0, 0), new THREE.Vector3(), 1, 0x22d3ee), []);
  const fx = useRef<{ id: string | null; t0: number; dir: THREE.Vector3 }>({ id: null, t0: -1e9, dir: new THREE.Vector3(1, 0, 0) });
  const last = manoeuvres?.length ? manoeuvres[manoeuvres.length - 1] : null;
  useEffect(() => {
    if (!last || last.candidate_id === fx.current.id) return;
    const fresh = Date.now() / 1000 - last.executed_at < 10; // never replay an old burn on (re)connect
    fx.current.id = last.candidate_id;
    if (fresh && last.delta_v_eci_m_s) {
      fx.current.t0 = performance.now();
      fx.current.dir = v3(eciDirToScene(last.delta_v_eci_m_s)).normalize();
    }
  }, [last]);
  useFrame(() => {
    const u = (performance.now() - fx.current.t0) / 1000 / DURATION;
    const s = primary ? live.current[primary] : undefined;
    if (!g.current) return;
    g.current.visible = u >= 0 && u < 1 && !!s;
    if (!g.current.visible || !s) return;
    g.current.position.copy(v3(eciToScene(s.r)));
    const k = scaleRef.current / M_PER_UNIT; // metres -> scene units at the current model enlargement
    const d = fx.current.dir;
    // plume points opposite the velocity change (exhaust), flickering and fading out
    plume.current!.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), d); // cone apex at origin, flaring along -d
    plume.current!.position.copy(d.clone().multiplyScalar(-2.2 * k));
    plume.current!.scale.set(2.2 * k, (9 + 3 * Math.sin(u * 60)) * k, 2.2 * k);
    mat.opacity = 0.85 * (1 - u) * (0.75 + 0.25 * Math.sin(u * 90));
    arrow.setDirection(d);
    const len = 16 * k;
    arrow.setLength(len, len * 0.25, len * 0.12);
  });
  return (
    <group ref={g} visible={false}>
      <mesh ref={plume} geometry={geo} material={mat} />
      <primitive object={arrow} />
    </group>
  );
}

/** Orbit polylines (180 samples per orbit, ~1 km chord error) are shown when the camera is more than 20 km from the
 *  focus; closer than that the sampling error would sit visibly beside a true-size spacecraft.
 *  would sit visibly beside the spacecraft, so they are hidden below ×50. */
function TrajVisibility({ children }: { scaleRef?: MutableRefObject<number>; children: React.ReactNode }) {
  const g = useRef<THREE.Group>(null);
  useFrame(({ camera }) => { if (g.current) g.current.visible = camera.position.length() > 0.02; }); // 20 km (floating origin: camera is relative to focus)
  return <group ref={g}>{children}</group>;
}

function SunLight({ orientation }: { orientation: MutableRefObject<{ sun: THREE.Vector3 }> }) {
  const l = useRef<THREE.DirectionalLight>(null);
  useFrame(({ camera }) => {
    if (!l.current) return;
    l.current.position.copy(camera.position).add(orientation.current.sun);
    l.current.target.position.copy(camera.position);
    l.current.target.updateMatrixWorld();
  });
  return <directionalLight ref={l} intensity={3.2} color="#fff6ea" />;
}

function TcaMarker({ conj, showLabel, layer, earth }: { conj: NonNullable<NonNullable<MissionState["session"]>["conjunction"]>; showLabel: boolean; layer: LayerRef; earth: EarthRef }) {
  const a = eciToScene(conj.r_primary_km), b = eciToScene(conj.r_secondary_km);
  const mid: Vec3 = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2];
  return (
    <group position={mid}>
      <mesh>
        <ringGeometry args={[0.06, 0.075, 48]} />
        <meshBasicMaterial color={COLORS.marker} side={THREE.DoubleSide} transparent opacity={0.9} toneMapped={false} />
      </mesh>
      {showLabel && <ScreenLabel layer={layer} earth={earth} cls="sc-label tca"
        text={`Closest approach · T+${conj.tca_s.toFixed(1)} s · ${conj.miss_km.toFixed(3)} km`} />}
    </group>
  );
}

export function OrbitalScene({ mission, mode, freeTarget = "primary", freeZoom, quality, overlays, perf, onTextureStatus, onSkyStatus, compact = false }: {
  mission: MissionState; mode: CameraMode; freeTarget?: FreeTarget; freeZoom?: { km: number; n: number }; quality: Quality; overlays: Overlays;
  perf: MutableRefObject<PerfSample>; onTextureStatus?: (s: { day: boolean; night: boolean }) => void;
  onSkyStatus?: (ok: boolean) => void; compact?: boolean;
}) {
  const ref = useRef(mission);
  ref.current = mission; // the scene reads the latest authoritative state every frame
  const layer = useRef<HTMLDivElement>(null);
  useEffect(() => () => { (window as any).__vyomaPerf = undefined; }, []);
  return (
    <div className="scene-wrap">
    <Canvas
      dpr={[1, quality.dpr]}
      gl={{ antialias: !compact, logarithmicDepthBuffer: true, powerPreference: "high-performance" }}
      camera={{ fov: 42, near: 1e-7, far: 3000, position: [0, 6, 24] }}
      onCreated={({ gl }) => { gl.toneMapping = THREE.ACESFilmicToneMapping; gl.toneMappingExposure = 1.05; }}
      style={{ background: "#000" }}
    >
      <World missionRef={ref} sessionKey={mission.session} mode={mode} freeTarget={freeTarget} freeZoom={freeZoom} quality={quality} overlays={overlays} perf={perf}
        onTextureStatus={onTextureStatus} layer={layer} onSkyStatus={onSkyStatus} />
    </Canvas>
    <div className="label-layer" ref={layer} />
    </div>
  );
}

export { R_E };

/** 09G: screened synthetic secondary objects, at the server's positions (10 Hz), as fixed-size orange-red markers. */
function SecondaryMarkers({ mission }: { mission: MutableRefObject<MissionState> }) {
  const pts = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(30 * 3), 3));
    const c = new THREE.Color("#ff8a50");
    geo.setAttribute("color", new THREE.BufferAttribute(new Float32Array(Array.from({ length: 30 }, () => [c.r, c.g, c.b]).flat()), 3));
    geo.setAttribute("size", new THREE.BufferAttribute(new Float32Array(30).fill(7), 1));
    const p = new THREE.Points(geo, markerMaterial());
    p.frustumCulled = false;
    return p;
  }, []);
  useFrame(() => {
    const sec = mission.current.secondary ?? [];
    const pos = pts.geometry.getAttribute("position") as THREE.BufferAttribute;
    sec.slice(0, 30).forEach((o, i) => { const s = eciToScene(o.r_km); pos.setXYZ(i, s[0], s[1], s[2]); });
    pos.needsUpdate = true;
    pts.geometry.setDrawRange(0, Math.min(30, sec.length));
  });
  return <primitive object={pts} />;
}
