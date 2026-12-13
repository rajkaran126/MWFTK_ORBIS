// The shared 3D orbital scene (full simulator on Laptop 1, compact view on the ground station).
// Positions come from the authoritative server state; between 10 Hz samples they are interpolated
// with the same two-body model purely for display. Camera-relative ("floating origin") rendering keeps
// metre-scale detail stable at planetary distances.
import { memo, Suspense, useCallback, useEffect, useMemo, useRef, useState, type MutableRefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Environment, Lightformer, Line, OrbitControls, useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { Earth, R_E, Stars } from "./Earth";
import { StarMapBackground } from "./Sky";
import { Moon, SunAndPlanets, type SkyState } from "./SolarSystem";
import { eciDirToScene, eciToScene, M_PER_UNIT, propagate } from "../simulation/orbit";
import type { MissionState, Vec3 } from "../types/mission";
import "./scene.css";
import { displayDelta } from "../simulation/display";
import { frameNow, LIVE_KEY, LiveLayer, liveObjectState } from "./LiveLayer";
import { tracking } from "./tracking";
export { setTracking, tracking } from "./tracking";
import { markerMaterial, modelDisplayUnits } from "./markers";

export type CameraMode = "global" | "network" | "follow" | "conjunction" | "comparison" | "execution" | "free" | "cinematic" | "live_follow";
export const CAMERA_MODES: { id: CameraMode; label: string }[] = [
  { id: "global", label: "Globe (click a satellite to track it)" },
  { id: "conjunction", label: "Conjunction inspection" }, { id: "comparison", label: "Manoeuvre comparison (hypothetical)" },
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
  "orbis-primary": "/assets/models/orbis-primary.glb",
  "secondary-rocket-body": "/assets/models/secondary-rocket-body.glb",
};
Object.values(MODEL_URL).forEach((u) => useGLTF.preload(u));

interface Live { r: Vec3; v: Vec3 } // ECI km, km/s
type LiveMap = Record<string, Live>;

function liveStates(m: MissionState, dt: number): LiveMap {
  const out: LiveMap = {};
  if (m.session?.operating_mode === "live_monitoring") {
    const entries = m.session.live?.entries ?? [];
    const i = entries.findIndex((e) => e.norad_id === m.session?.live?.selected);
    const st = i >= 0 ? liveObjectState(m, i) : null;
    if (st) out[LIVE_KEY] = st;
    return out; // the synthetic objects are not part of live monitoring
  }
  if (!m.clock || m.stateReceivedAt == null) return out;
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
  const _w = useMemo(() => new THREE.Vector3(), []);
  const { scene } = useGLTF(MODEL_URL[model] ?? MODEL_URL["orbis-primary"]);
  const obj = useMemo(() => scene.clone(true), [scene]);
  // longest side of the model in metres (model units), measured once
  const spanM = useMemo(() => { const s = new THREE.Box3().setFromObject(obj).getSize(new THREE.Vector3()); return Math.max(s.x, s.y, s.z) || 10; }, [obj]);
  const g = useRef<THREE.Group>(null);
  const body = useRef<THREE.Group>(null);
  const arrow = useMemo(() => new THREE.ArrowHelper(new THREE.Vector3(1, 0, 0), new THREE.Vector3(), 1, 0x5dcaf0), []);
  useFrame(({ camera, size: viewport }) => {
    const s = live.current[id];
    if (!s || !g.current || !body.current) return;
    const r = v3(eciToScene(s.r)), vel = v3(eciDirToScene(s.v));
    g.current.position.copy(r);
    attitude(r, vel, body.current.quaternion);
    // zooms like the Earth (modelDisplayUnits), never below true size
    const depth = Math.max(1e-9, -g.current.getWorldPosition(_w).applyMatrix4(camera.matrixWorldInverse).z);
    const k = Math.max(1, modelDisplayUnits(depth, viewport.height, camera) * M_PER_UNIT / spanM);
    body.current.scale.setScalar(k * scaleRef.current / M_PER_UNIT);
    arrow.visible = showVelocity;
    arrow.setDirection(vel.clone().normalize());
    const len = Math.max(0.25, scaleRef.current * 20 / M_PER_UNIT);
    arrow.setLength(len, len * 0.2, len * 0.08);
  });
  return (
    <group ref={g}>
      <group ref={body}><primitive object={obj} /></group>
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

export const FREE_ZOOM_PRESETS_KM = [0.03, 1, 100, 2000, 30000];

/** Camera modes for the live collision monitor. Legacy names (from older server cues) map onto these. */
export function canonicalMode(m: string): CameraMode {
  if (m === "network" || m === "free") return "global";
  return (["global", "conjunction", "comparison"].includes(m) ? m : "global") as CameraMode; // follow is tracking inside Globe
}

/** Focus point and local frame for the current mode, from the server's authoritative state (no smoothing). */
function rigFrame(m: MissionState, live: LiveMap) {
  const liveMode = m.session?.operating_mode === "live_monitoring";
  const meta = m.session?.objects_meta ?? [];
  const primId = liveMode ? LIVE_KEY : m.session?.selected_object ?? meta.find((o) => o.role === "primary")?.object_id;
  const prim = primId ? live[primId] : undefined;
  const secId = meta.find((o) => o.role === "secondary")?.object_id;
  const sec = !liveMode && secId ? live[secId] : undefined;
  const pr = prim ? v3(eciToScene(prim.r)) : new THREE.Vector3();
  const pv = prim ? v3(eciDirToScene(prim.v)).normalize() : new THREE.Vector3(1, 0, 0);
  const up = pr.lengthSq() ? pr.clone().normalize() : new THREE.Vector3(0, 1, 0);
  const side = new THREE.Vector3().crossVectors(pv, up).normalize();
  let mid = pr.clone(), sepKm = 1;
  const pair = liveMode ? m.session?.live?.inspect?.pairs?.[0] : undefined;
  const wi = liveMode ? m.session?.live?.whatif : undefined;
  if (pair) { mid = v3(eciToScene(pair.r_a_tca_km)).add(v3(eciToScene(pair.r_b_tca_km))).multiplyScalar(0.5); sepKm = pair.miss_km; }
  else if (!liveMode && m.session?.conjunction) {
    const c = m.session.conjunction;
    mid = v3(eciToScene(c.r_primary_km)).add(v3(eciToScene(c.r_secondary_km))).multiplyScalar(0.5); sepKm = c.miss_km;
  } else if (sec) mid = pr.clone().add(v3(eciToScene(sec.r))).multiplyScalar(0.5);
  let cmp = mid.clone(), cmpSep = sepKm;
  if (wi?.revised) { cmp = v3(eciToScene(wi.revised.r_a_tca_km)).add(v3(eciToScene(wi.revised.r_b_tca_km))).multiplyScalar(0.5); cmpSep = Math.max(wi.revised.miss_km, wi.original.miss_km); }
  const mUp = mid.lengthSq() ? mid.clone().normalize() : new THREE.Vector3(0, 1, 0);
  const mSide = new THREE.Vector3().crossVectors(mUp, Math.abs(mUp.y) > 0.95 ? new THREE.Vector3(1, 0, 0) : new THREE.Vector3(0, 1, 0)).normalize();
  return { pr, pv, up, side, mid, sepKm, cmp, cmpSep, hasPrim: !!prim, hasPair: !!pair || (!liveMode && !!m.session?.conjunction), hasWhatif: !!wi?.revised,
           midFrame: { up: mUp, side: mSide, pv: new THREE.Vector3().crossVectors(mSide, mUp) }, key: `${primId}:${m.session?.live?.selected ?? ""}:${!!prim}|${pair ? pair.a + "-" + pair.b : ""}|${wi?.id ?? ""}` };
}


const ease = (u: number) => (u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2);

function CameraRig({ mode, live, mission, focusRef, scaleRef, root }: {
  mode: CameraMode; freeTarget?: FreeTarget; freeZoom?: { km: number; n: number }; live: MutableRefObject<LiveMap>; mission: MutableRefObject<MissionState>;
  focusRef: MutableRefObject<THREE.Vector3>; scaleRef: MutableRefObject<number>; root: MutableRefObject<THREE.Group | null>;
}) {
  const { camera, gl } = useThree();
  const placed = useRef("");
  const introduced = useRef(false);
  const fit = useRef(false);
  const closeUp = useRef(false);
  useEffect(()=>{
    const request = ()=>{closeUp.current=true; fit.current=false;};
    window.addEventListener("orbis:model",request);
    return ()=>window.removeEventListener("orbis:model",request);
  },[]);
  const previousSet = useRef("");
  const groundTarget = useRef<[number,number] | null>(null);
  useEffect(()=>{
    const aim = (event:Event)=>{groundTarget.current=(event as CustomEvent).detail;};
    window.addEventListener("orbis:ground",aim);
    return ()=>window.removeEventListener("orbis:ground",aim);
  },[]);
  useEffect(()=>{
    const request = ()=>{fit.current=true;};
    window.addEventListener("orbis:fit",request);
    return ()=>window.removeEventListener("orbis:fit",request);
  },[]);
  const home = useRef(false); // "Original view": fly back to the starting globe position
  useEffect(()=>{
    const request = ()=>{home.current=true; fit.current=false; closeUp.current=false;};
    window.addEventListener("orbis:home",request);
    return ()=>window.removeEventListener("orbis:home",request);
  },[]);
  const trackedSel = useRef<number | null>(null);
  const transition=useRef<THREE.Vector3 | null>(null);
  // eased flight between two camera offsets (relative to the current focus): direction slerped, distance lerped in log space
  const flight = useRef<{ t0: number; dur: number; from: THREE.Vector3; to: THREE.Vector3 } | null>(null);
  useEffect(() => { placed.current = ""; }, [mode]);
  useEffect(() => { // any user input cancels a flight (like God's Eye View)
    const el = gl.domElement, stop = () => { flight.current = null; };
    el.addEventListener("pointerdown", stop); el.addEventListener("wheel", stop, { passive: true });
    return () => { el.removeEventListener("pointerdown", stop); el.removeEventListener("wheel", stop); };
  }, [gl]);
  const fly = (to: THREE.Vector3, dur = 1.6) => { flight.current = { t0: performance.now(), dur: dur * 1000, from: camera.position.clone(), to }; };
  useFrame(() => {
    const m = mission.current;
    const f = rigFrame(m, live.current);
    scaleRef.current = 1;
    const km = 1 / 1000;
    const sel = m.session?.operating_mode === "live_monitoring" ? m.session.live?.selected ?? null : null;
    let focus = new THREE.Vector3();
    if (mode === "global") {
      const want = tracking.on && f.hasPrim && (m.session?.operating_mode !== "live_monitoring" || sel != null);
      focus = want ? f.pr : new THREE.Vector3();
      if (want !== tracking.applied || (want && sel !== trackedSel.current)) {
        // re-base the camera on the new focus so nothing jumps, then fly
        transition.current=want && tracking.applied ? focusRef.current.clone() : null;
        if (!transition.current) camera.position.add(focusRef.current).sub(focus);
        if (want) {
          // Approach from above the orbital plane. Keep Earth's limb in view.
          const high = f.pr.length() > 16;
          const range = high ? f.pr.length() * 1.12 : f.pr.length() * 0.38;
          const offset = f.up.clone().multiplyScalar(high ? 0.76 : 0.52)
            .addScaledVector(f.pv, high ? -0.64 : -0.82).addScaledVector(f.side, high ? -0.34 : 0.23);
          fly(offset.normalize().multiplyScalar(range), 2.6);
        } else fly(camera.position.clone().setLength(23), 1.4); // back out to the whole globe
        tracking.applied = want; trackedSel.current = sel;
      }
      if (placed.current !== "global") {
        placed.current = "global";
        if (!tracking.applied) {
          camera.position.set(0, 7, 24);
          camera.up.set(0, 1, 0);
        }
      }
      if (closeUp.current && want) {
        closeUp.current = false;
        const distance = sel === 25544 ? 0.00034 : 0.000034;
        fly(f.up.clone().multiplyScalar(0.86).addScaledVector(f.pv,0.46)
          .addScaledVector(f.side,0.24).normalize().multiplyScalar(distance),2.15);
      }
      const liveMeta = m.session?.operating_mode === "live_monitoring" ? m.session.live : undefined;
      const group = liveMeta?.inspect?.norad_ids.join(",") ?? (liveMeta?.selected != null ? String(liveMeta.selected) : "");
      if (fit.current || (group && group !== previousSet.current && !want)) {
        fit.current = false;
        const tracks = !liveMeta ? Object.values(m.session?.trajectories ?? {}) : liveMeta.inspect?.norad_ids.length ? Object.values(liveMeta.inspect.tracks ?? {}) : [liveMeta.track ?? []];
        let radius = R_E * 1.12;
        for (const track of tracks) for (const r of track) radius = Math.max(radius,Math.hypot(...r)/1000);
        const lens = camera as THREE.PerspectiveCamera;
        const angle = Math.atan(Math.tan(lens.fov*Math.PI/360)*Math.min(1,lens.aspect*0.52));
        const direction = camera.position.clone().normalize();
        if (tracks[0]?.length > 4) {
          const normal = v3(eciToScene(tracks[0][0])).cross(v3(eciToScene(tracks[0][Math.floor(tracks[0].length/4)]))).normalize();
          if (direction.dot(normal)<0) normal.negate();
          direction.lerp(normal,0.65).normalize();
        }
        fly(direction.multiplyScalar(Math.min(395,radius*1.23/Math.sin(angle))),1.35);
      }
      previousSet.current = group;
      if (home.current && !want) {
        home.current = false;
        camera.up.set(0, 1, 0);
        fly(new THREE.Vector3(0, 7, 24), 1.4);
      }
      if (groundTarget.current) {
        const [x,y]=groundTarget.current;
        groundTarget.current=null;
        const lon=(x-.5)*2*Math.PI+((liveMeta ? m.live?.payload.gmst_rad : m.orientation?.gmst_rad) ?? 0);
        const lat=(.5-y)*Math.PI;
        fly(new THREE.Vector3(Math.cos(lat)*Math.cos(lon), Math.sin(lat), -Math.cos(lat)*Math.sin(lon)).setLength(18),1.2);
      }
      if (!introduced.current && m.session?.operating_mode === "live_monitoring" && m.live) {
        introduced.current = true;
        if (!want && !m.session.live?.inspect && !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
          // Vary the opening longitude on the illuminated hemisphere only.
          const sun = v3(eciDirToScene(m.live.payload.sun_eci));
          const az = Math.atan2(sun.x, sun.z) + (Math.random() - 0.5) * 1.5;
          const end = new THREE.Vector3(Math.sin(az), 0.36, Math.cos(az)).setLength(23);
          camera.position.copy(end).applyAxisAngle(new THREE.Vector3(0, 1, 0), -0.32).setLength(32);
          fly(end, 3.2);
        }
      }
    } else {
      tracking.applied = false; trackedSel.current = null; flight.current = null;
      focus = mode === "conjunction" && f.hasPair ? f.mid : mode === "comparison" && (f.hasWhatif || f.hasPair) ? f.cmp : new THREE.Vector3();
      const key = `${mode}|${f.key}`;
      if (placed.current !== key) { // new mode or new pair: hard cut to a default view of the closest approach
        placed.current = key;
        camera.up.set(0, 1, 0);
        if (f.hasPair || f.hasWhatif) {
          const d = THREE.MathUtils.clamp((mode === "comparison" ? f.cmpSep : f.sepKm) * 2.6 * km, 0.02, 260);
          camera.position.copy(f.midFrame.up.clone().multiplyScalar(d * 0.8).add(f.midFrame.side.clone().multiplyScalar(d)));
        } else camera.position.set(0, 7, 24);
        camera.lookAt(0, 0, 0);
      }
    }
    focusRef.current.copy(focus); // exact, every frame (no lerp, no lag)
    const fl = flight.current;
    if (!fl) transition.current=null;
    if (fl) {
      const u = Math.min(1, (performance.now() - fl.t0) / fl.dur), e = ease(u);
      if(transition.current && tracking.applied) {
        focusRef.current.lerpVectors(transition.current,focus,e);
        if(u>=1) transition.current=null;
      }
      const d0 = Math.max(fl.from.length(), 1e-9), d1 = Math.max(fl.to.length(), 1e-9);
      const q = new THREE.Quaternion().setFromUnitVectors(fl.from.clone().divideScalar(d0), fl.to.clone().divideScalar(d1));
      const dir = fl.from.clone().divideScalar(d0).applyQuaternion(new THREE.Quaternion().slerp(q, e));
      camera.position.copy(dir.multiplyScalar(Math.exp(Math.log(d0) + (Math.log(d1) - Math.log(d0)) * e)));
      camera.lookAt(0, 0, 0);
      if (u >= 1) flight.current = null;
    }
    if (root.current) root.current.position.copy(focusRef.current).negate(); // floating origin
    (window as any).__orbisCam = { mode, cam: camera.position.toArray(), focus: focusRef.current.toArray(), scale: 1, hasPrim: f.hasPrim,
      tracking: tracking.applied, flying: !!flight.current };
  });
  return <RigControls mode={mode} flying={flight} focusRef={focusRef} />;
}

/** Direct, damping-free orbit controls (instant response). Globe (not tracking): Earth-centred, zoom toward the origin,
 *  altitude-scaled speed, slow auto-rotation when idle. Tracking / inspection: orbit the target, zoom from metres to
 *  the whole Earth. A 30 km ground guard applies everywhere. Trackpad swipe rotates; pinch / mouse wheel zooms. */
function RigControls({ mode, flying, focusRef }: { mode: CameraMode; flying: MutableRefObject<unknown>; focusRef: MutableRefObject<THREE.Vector3> }) {
  const ctl = useRef<any>(null);
  const { camera, gl } = useThree();
  const idleSince = useRef(performance.now());
  const busy = useRef(false);
  const earthCentred = () => mode === "global" && !tracking.applied;
  useFrame(() => {
    const c = ctl.current;
    if (!c) return;
    c.enabled = !flying.current;
    const ec = earthCentred();
    c.zoomToCursor = false;
    c.target.set(0,0,0);
    c.screenSpacePanning = !ec;
    c.minDistance = ec ? R_E * 1.005 : 0.000004; // 4 m from the tracked object
    if (ec) {
      const d = camera.position.length(), alt = Math.max(0, d - R_E);
      const k = THREE.MathUtils.clamp((alt / d) * 1.4, 0.25, 1.0);
      c.rotateSpeed = k; c.panSpeed = k; c.zoomSpeed = THREE.MathUtils.clamp(alt / 2 + 2.0, 2.0, 4);
      if (d < R_E + 0.03) camera.position.setLength(R_E + 0.03);
    } else {
      c.rotateSpeed = 0.8; c.panSpeed = 0.8; c.zoomSpeed = 5; // ~1.3x per wheel notch: metres to the whole Earth in ~45 notches
      const w = camera.position.clone().add(focusRef.current); // camera in Earth-centred coordinates
      if (w.length() < R_E + 0.03) camera.position.copy(w.setLength(R_E + 0.03).sub(focusRef.current));
    }
    c.autoRotate = ec && !busy.current && !flying.current && performance.now() - idleSince.current > 12000;
  });
  useEffect(() => {
    const el = gl.domElement;
    const onWheel = (e: WheelEvent) => {
      const c = ctl.current;
      if (!c || e.ctrlKey) return; // pinch: OrbitControls zooms
      const mouseNotch = e.deltaX === 0 && Math.abs(e.deltaY) >= 50 && Number.isInteger(e.deltaY);
      if (mouseNotch) return;
      e.preventDefault(); e.stopImmediatePropagation();
      const ec = earthCentred();
      const target = c.target as THREE.Vector3, off = camera.position.clone().sub(target);
      const d = off.length(), alt = ec ? Math.max(0.02, d - R_E) : d;
      const k = (ec ? THREE.MathUtils.clamp(alt / d, 0.05, 1) : 1) * 0.004;
      const sph = new THREE.Spherical().setFromVector3(off.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(camera.up, new THREE.Vector3(0, 1, 0))));
      sph.theta -= e.deltaX * k; sph.phi = THREE.MathUtils.clamp(sph.phi - e.deltaY * k, 0.01, Math.PI - 0.01);
      const nOff = new THREE.Vector3().setFromSpherical(sph).applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), camera.up));
      camera.position.copy(target).add(nOff);
      camera.lookAt(target);
      busy.current = false; idleSince.current = performance.now();
      c.update();
    };
    const markActive = () => { idleSince.current = performance.now(); };
    el.addEventListener("pointermove", markActive);
    el.addEventListener("wheel", onWheel, { passive: false, capture: true });
    return () => {
      el.removeEventListener("pointermove", markActive);
      el.removeEventListener("wheel", onWheel, true);
    };
  }, [gl, camera, mode]); // eslint-disable-line react-hooks/exhaustive-deps
  return <OrbitControls ref={ctl} key={mode} makeDefault target={[0, 0, 0]} enablePan={false} enableDamping={false} autoRotateSpeed={0.15}
    onStart={() => { busy.current = true; }} onEnd={() => { busy.current = false; idleSince.current = performance.now(); }}
    maxDistance={400} zoomSpeed={3} />;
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
      (window as any).__orbisPerf = out.current;
      frames.current = [];
    }
  });
  return null;
}

// The root translates with the floating origin. Its local zero is always the Earth centre.
const axes = [
  { label:"X", end:eciToScene([8400,0,0]), color:"#ed888b" },
  { label:"Y", end:eciToScene([0,8400,0]), color:"#7ad9ac" },
  { label:"Z", end:eciToScene([0,0,8400]), color:"#85b6ff" },
];
function EarthAxes({layer,earth}:{layer:LayerRef;earth:EarthRef}) {
  const [visible,setVisible] = useState(!tracking.applied);
  useEffect(()=>{
    const refresh = ()=>setVisible(!tracking.on);
    refresh();
    window.addEventListener("orbis:tracking",refresh);
    return ()=>window.removeEventListener("orbis:tracking",refresh);
  },[]);
  if (!visible) return null;
  return <group>{axes.map(({label,end,color})=><group key={label}>
    <Line points={[[0,0,0],end]} color={color} transparent opacity={0.68} depthWrite={false} lineWidth={1.35}/>
    <group position={end}><ScreenLabel layer={layer} earth={earth} text={label}/></group>
  </group>)}</group>;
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
  const orientation = useRef<SkyState & { gmst: number }>({ gmst: 0, sun: new THREE.Vector3(1, 0, 0), moon: null, planets: null });
  const [skyMap, setSkyMap] = useState<boolean | null>(null);
  const onSky = useCallback((ok: boolean) => { setSkyMap(ok); onSkyStatus?.(ok); }, [onSkyStatus]);
  const focusRef = useRef(new THREE.Vector3());
  const scaleRef = useRef(MODEL_SCALE[mode]);
  const root = useRef<THREE.Group>(null);
  const session = missionRef.current.session;

  useFrame(() => {
    const ms = missionRef.current;
    const now = frameNow();
    const dt = displayDelta(ms, now);
    live.current = liveStates(ms, dt);
    const lp = ms.session?.operating_mode === "live_monitoring" ? ms.live?.payload : undefined;
    if (lp) { // live monitoring runs on the UTC clock: Earth rotation, Sun and Moon from the server's live sample
      const dt = Math.max(0, Math.min(30, (now - (ms.live?.receivedAt ?? now)) / 1000));
      orientation.current.gmst = lp.gmst_rad + 7.2921159e-5 * dt;
      orientation.current.sun.set(...eciDirToScene(lp.sun_eci));
      orientation.current.moon = lp.moon_eci_km;
      orientation.current.planets = lp.planets_eci_au ?? null;
      return;
    }
    const or = ms.orientation;
    if (or) {
      const gm = or.gmst_rad, sun = or.sun_eci;
      // interpolate Earth rotation with the same display clock (sidereal rate)
      orientation.current.gmst = gm + 7.2921159e-5 * dt;
      orientation.current.sun.set(...eciDirToScene(sun));
      orientation.current.moon = or.moon_eci_km ?? null;
      orientation.current.planets = or.planets_eci_au ?? null;
    }
  }, -2); // Publish this frame's positions before camera controls, models and labels.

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
        <Suspense fallback={null}>
          <SunAndPlanets sky={orientation} label={(name) => overlays.labels && <ScreenLabel layer={layer} earth={root} text={name} cls="sc-label sky" />} />
        </Suspense>
      </SkyFollowsCamera>
      <ambientLight intensity={liveMode ? 0.55 : 0.05} />
      {/* Local reflection environment for metallic spacecraft materials (no network HDRI):
          a bright sun-like source plus dim blue earthshine. Affects only standard materials (the models). */}
      <Environment resolution={64} frames={1} backgroundIntensity={0.012}>
        <Lightformer form="circle" intensity={6} position={[12, 6, 4]} scale={5} />
        <Lightformer form="rect" intensity={0.8} color="#4a7bd8" position={[0, -12, 0]} rotation-x={Math.PI / 2} scale={[40, 40, 1]} />
        <Lightformer form="rect" intensity={0.15} position={[0, 12, 0]} rotation-x={-Math.PI / 2} scale={[40, 40, 1]} />
      </Environment>
      <SunLight orientation={orientation} />
      <group ref={root}>
        {mode === "global" && (liveMode ? session?.live?.selected != null || !!session?.live?.inspect : !!session?.selected_object) &&
          <EarthAxes layer={layer} earth={root}/>}

        <Earth segments={quality.segments} clouds={quality.clouds} orientation={orientation} onTextureStatus={onTextureStatus} />
        <Suspense fallback={null}>
          <Moon sky={orientation}>{overlays.labels && <ScreenLabel layer={layer} earth={root} text="Moon" cls="sc-label sky" />}</Moon>
        </Suspense>
        {overlays.trajectories && <TrajVisibility scaleRef={scaleRef}>{meta.map((o) => traj[o.object_id] && (
          <Line key={o.object_id} points={traj[o.object_id]} color={o.role === "primary" ? COLORS.primary : COLORS.secondary}
            lineWidth={1.6} transparent opacity={0.9} />
        ))}{cands.map((c) => (
          <Line key={c.id} points={c.pts} dashed dashSize={0.06} gapSize={0.04} lineWidth={c.status === "approved" ? 2.2 : 1.4} transparent opacity={0.95}
            color={c.status === "approved" ? COLORS.candidateApproved : c.status === "validated" ? COLORS.candidateOk : COLORS.candidateBad} />
        ))}{branchPts && <Line points={branchPts} color="#ffffff" lineWidth={3} transparent opacity={0.95} />}</TrajVisibility>}
        {!liveMode && <SecondaryMarkers mission={missionRef} />}
        {liveMode && <LiveLayer layer={layer} mode={mode} mission={missionRef} root={root} scaleRef={scaleRef} />}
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
  useEffect(() => () => { (window as any).__orbisPerf = undefined; }, []);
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
  const previous = useRef<MissionState["secondary"] | null>(null);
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
    const sec = mission.current.secondary;
    if (previous.current === sec) return;
    previous.current = sec;
    if (!sec) { pts.geometry.setDrawRange(0, 0); return; }
    const pos = pts.geometry.getAttribute("position") as THREE.BufferAttribute;
    sec.slice(0, 30).forEach((o, i) => { const s = eciToScene(o.r_km); pos.setXYZ(i, s[0], s[1], s[2]); });
    pos.needsUpdate = true;
    pts.geometry.setDrawRange(0, Math.min(30, sec.length));
  });
  return <primitive object={pts} />;
}
