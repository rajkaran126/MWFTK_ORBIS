// Live-monitoring layer for the Space Simulator (God's Eye View integration).
// All positions are the server's SGP4 estimates (1 Hz, identical on every laptop). Between samples each object is
// dead-reckoned with its own state vector (two-body, <= 2 s) — interpolation only, never a new state.
// Rendering: every object is a round marker with a FIXED on-screen size (one draw call), colour = class. Markers are
// symbols, not to scale. The selected object gets its orbit and, within 3 km of the camera, its model at true size.
import { Suspense, useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { useFrame } from "@react-three/fiber";
import { useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { eciDirToScene, eciToScene, M_PER_UNIT, propagate } from "../simulation/orbit";
import { markerMaterial } from "./markers";
import { ClickSelect, GroundTrack, InspectLayer, LocalArc, OrbitRing, ProximityLines } from "./LiveExtras";
import type { MissionState, Vec3 } from "../types/mission";

/** Debris-watch highlight by Space-Track tier (objects in an upcoming debris conjunction). */
export const WATCH_COLORS: Record<string, string> = { HIGH: "#ff2d55", ELEVATED: "#ff9f0a", MONITOR: "#ffd60a" };
export const LIVE_KEY = "LIVE"; // key of the selected live object in the scene's per-frame state map

/** One timestamp per frame: every useFrame of a frame runs in one task, so the value is reset by a microtask after it.
 *  Camera, markers and model then all use the same instant (no metre-level disagreement at 7.6 km/s). */
let _frameNow: number | null = null;
export function frameNow(): number {
  if (_frameNow === null) { _frameNow = performance.now(); queueMicrotask(() => { _frameNow = null; }); }
  return _frameNow;
}

/** State of catalogue index i, dead-reckoned from the last authoritative sample. */
export function liveObjectState(m: MissionState, i: number, now = frameNow()): { r: Vec3; v: Vec3 } | null {
  const p = m.live?.payload;
  if (!p) return null;
  const r = [p.r_km[3 * i], p.r_km[3 * i + 1], p.r_km[3 * i + 2]];
  const v = [p.v_km_s[3 * i], p.v_km_s[3 * i + 1], p.v_km_s[3 * i + 2]];
  if (r.some((x) => x == null) || v.some((x) => x == null)) return null;
  const dt = Math.min(30, (now - (m.live?.receivedAt ?? now)) / 1000);
  const [rr, vv] = propagate(r as Vec3, v as Vec3, dt);
  return { r: rr, v: vv };
}

const _p = new THREE.Vector3(), _w = new THREE.Vector3();
const MIN_PX = 56, MAX_SCALE = 20000;
/** Enlargement that keeps a model of physical size `sizeM` at least MIN_PX tall at distance `dist` (scene units). */
function modelScale(dist: number, cam: THREE.PerspectiveCamera, sizeM: number): number {
  const h = typeof window !== "undefined" ? window.innerHeight : 900;
  const px = (sizeM / M_PER_UNIT) / (2 * dist * Math.tan(THREE.MathUtils.degToRad(cam.fov) / 2)) * h;
  return px >= MIN_PX ? 1 : MIN_PX / px;
}
const DOT_PX = 6, SELECTED_PX = 12;
const MU = 398600.4418; // km^3/s^2

export function LiveLayer({ mission, root, scaleRef }: {
  mission: MutableRefObject<MissionState>; root: MutableRefObject<THREE.Group | null>; scaleRef: MutableRefObject<number>;
}) {
  const ms = mission.current;
  const entries = ms.session?.live?.entries ?? [];
  const colors = ms.session?.live?.class_colors ?? {};
  const selected = ms.session?.live?.selected ?? null;
  const selIdx = useMemo(() => entries.findIndex((e) => e.norad_id === selected), [entries, selected]);
  const selEntry = selIdx >= 0 ? entries[selIdx] : null;
  const selSizeM = selected === 25544 ? 110 : selEntry && selEntry.class === "debris" && !/R\/B|ROCKET/i.test(selEntry.name) ? 1.2 : 11;
  // ONE Points object for the whole catalogue (one draw call): fixed-size round markers, colour = class.
  const points = useMemo(() => {
    const n = Math.max(1, entries.length);
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(n * 3), 3).setUsage(THREE.DynamicDrawUsage));
    geo.setAttribute("color", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
    geo.setAttribute("size", new THREE.BufferAttribute(new Float32Array(n), 1).setUsage(THREE.DynamicDrawUsage));
    const pts = new THREE.Points(geo, markerMaterial());
    pts.frustumCulled = false;
    return pts;
  }, [entries.length]);
  const selGroup = useRef<THREE.Group>(null);

  // screening hits (red) and stale element sets (dimmed) — God's Eye View-style data-quality styling
  const flagged = useMemo(() => new Set((ms.session?.live?.screening?.events ?? []).map((e) => e.norad_id)), [ms.session?.live?.screening]);
  const inspected = useMemo(() => new Set(ms.session?.live?.inspect?.norad_ids ?? []), [ms.session?.live?.inspect]);
  const index = useMemo(() => new Map(entries.map((e, i) => [e.norad_id, i])), [entries]);
  const baseSize = useMemo(() => entries.map((e, i) => (i === selIdx ? SELECTED_PX : inspected.has(e.norad_id) ? 11 : flagged.has(e.norad_id) ? 10 : e.debris_watch ? 9 : e.freshness === "stale" ? 4 : DOT_PX)), [entries, selIdx, flagged, inspected]);
  useEffect(() => {
    const col = points.geometry.getAttribute("color") as THREE.BufferAttribute;
    const c = new THREE.Color();
    entries.forEach((e, i) => {
      c.set(i === selIdx ? "#ffffff" : inspected.has(e.norad_id) ? "#ff4fd8" : flagged.has(e.norad_id) ? "#ff3b30" : e.debris_watch ? WATCH_COLORS[e.debris_watch.tier] : colors[e.class] ?? "#9aa3b8");
      if (e.freshness === "stale" && i !== selIdx) c.multiplyScalar(0.45);
      col.setXYZ(i, c.r, c.g, c.b);
    });
    col.needsUpdate = true;
  }, [entries, colors, selIdx, points, flagged, inspected]);

  useFrame(({ camera }) => {
    const m = mission.current, p = m.live?.payload;
    const pos = points.geometry.getAttribute("position") as THREE.BufferAttribute;
    const size = points.geometry.getAttribute("size") as THREE.BufferAttribute;
    if (!p || p.catalogue_version !== m.session?.live?.catalogue_version) { points.geometry.setDrawRange(0, 0); return; }
    const n = Math.min(entries.length, p.r_km.length / 3);
    const dt = Math.min(30, (frameNow() - (m.live?.receivedAt ?? 0)) / 1000); // keep moving if a sample is late (no freeze-then-jump)
    for (let i = 0; i < n; i++) {
      const x = p.r_km[3 * i], y = p.r_km[3 * i + 1], z = p.r_km[3 * i + 2];
      if (x == null || y == null || z == null) { size.setX(i, 0); continue; } // SGP4 failed for this object: not drawn
      const vx = p.v_km_s[3 * i] ?? 0, vy = p.v_km_s[3 * i + 1] ?? 0, vz = p.v_km_s[3 * i + 2] ?? 0;
      // Third-order Taylor dead reckoning between 1 Hz samples (God's Eye View motion.js model):
      // r + v t + a t^2/2 + j t^3/6 with two-body a = -mu r/|r|^3 and jerk j = -mu (v/|r|^3 - 3 (r.v) r/|r|^5).
      // Interpolation only: the server's SGP4 sample stays authoritative.
      const r2 = x * x + y * y + z * z, r1 = Math.sqrt(r2), k = -MU / (r2 * r1), rv = (3 * (x * vx + y * vy + z * vz)) / r2;
      const h = 0.5 * dt * dt, s6 = (h * dt) / 3;
      const sc = eciToScene([
        x + vx * dt + k * x * h + k * (vx - rv * x) * s6,
        y + vy * dt + k * y * h + k * (vy - rv * y) * s6,
        z + vz * dt + k * z * h + k * (vz - rv * z) * s6,
      ]);
      pos.setXYZ(i, sc[0], sc[1], sc[2]);
      size.setX(i, baseSize[i] ?? DOT_PX);
    }
    // hand the selected object over to its true-size model when the camera is close enough to see it
    if (selIdx >= 0 && selGroup.current) {
      _p.set(pos.getX(selIdx), pos.getY(selIdx), pos.getZ(selIdx));
      const off = root.current?.position;
      // the model replaces the dot while it is drawn at least MIN_PX tall (see modelScale); beyond that the dot returns
      if (off && modelScale(_w.copy(_p).add(off).distanceTo(camera.position), camera as THREE.PerspectiveCamera, selSizeM) < MAX_SCALE) size.setX(selIdx, 0);
    }
    points.geometry.setDrawRange(0, n);
    pos.needsUpdate = true;
    size.needsUpdate = true;
    const sg = selGroup.current;
    if (sg && selIdx >= 0) {
      const st = liveObjectState(m, selIdx);
      sg.visible = !!st;
      if (st) {
        const r = new THREE.Vector3(...eciToScene(st.r)), v = new THREE.Vector3(...eciDirToScene(st.v)).normalize();
        sg.position.copy(r);
        // LVLH-like attitude used by the ISS: x (model truss) along orbit normal, y along velocity, z zenith
        const zen = r.clone().normalize(), h = new THREE.Vector3().crossVectors(zen, v).normalize(), yv = new THREE.Vector3().crossVectors(zen, h).normalize().negate();
        sg.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(h, yv, zen));
        // God's Eye View / Cesium-style minimumPixelSize: true size up close; when zoomed out the model is enlarged just
        // enough to stay MIN_PX tall (labelled "not to scale" on the HUD), up to MAX_SCALE, after which the dot takes over.
        const dist = r.clone().add(root.current?.position ?? new THREE.Vector3()).distanceTo(camera.position);
        const k = modelScale(dist, camera as THREE.PerspectiveCamera, selSizeM);
        sg.scale.setScalar((scaleRef.current * Math.min(k, MAX_SCALE)) / M_PER_UNIT);
        (window as any).__vyomaModelScale = k;
      }
    } else if (sg) sg.visible = false;
  });

  const isIss = selected === 25544;
  const selState = () => (selIdx >= 0 ? liveObjectState(mission.current, selIdx) : null);
  return (
    <group>
      <primitive object={points} />
      <OrbitRing mission={mission} root={root} />
      <GroundTrack mission={mission} selState={selState} />
      <LocalArc selState={selState} />
      <ProximityLines mission={mission} selState={selState} index={index} positions={() => points.geometry.getAttribute("position") as THREE.BufferAttribute} />
      <InspectLayer mission={mission} index={index} positions={() => points.geometry.getAttribute("position") as THREE.BufferAttribute} />
      <ClickSelect mission={mission} root={root} positions={() => points.geometry.getAttribute("position") as THREE.BufferAttribute} />
      <group ref={selGroup} visible={false}>
        {selIdx >= 0 && (isIss ? <IssModel mission={mission} /> : <Suspense fallback={null}><CatalogueModel entry={entries[selIdx]} /></Suspense>)}
      </group>
    </group>
  );
}

// Model axes inside the selection group (x = orbit normal, y = velocity, z = zenith): the Blender assets use
// +X forward and +Y up (glTF), so rotate them to forward = velocity, up = zenith.
const GLB_BASIS = new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(
  new THREE.Vector3(0, 1, 0), new THREE.Vector3(0, 0, 1), new THREE.Vector3(1, 0, 0)));

/** The selected catalogue object "pops out" as a model at true size: the VYOMA Blender satellite for payloads,
 *  the Blender rocket body for rocket bodies, a small neutral fragment for other debris. */
function CatalogueModel({ entry }: { entry: { name: string; class: string } }) {
  const rocket = /R\/B|ROCKET/i.test(entry.name);
  if (entry.class === "debris" && !rocket) {
    return <mesh><icosahedronGeometry args={[0.6, 0]} /><meshStandardMaterial color="#8d8f96" metalness={0.5} roughness={0.6} flatShading /></mesh>;
  }
  return <GlbModel url={rocket ? "/assets/models/secondary-rocket-body.glb" : "/assets/models/vyoma-primary.glb"} />;
}

function GlbModel({ url }: { url: string }) {
  const { scene } = useGLTF(url);
  const obj = useMemo(() => scene.clone(true), [scene]);
  return <group quaternion={GLB_BASIS}><primitive object={obj} /></group>;
}

// ------------------------------------------------------------------ procedural ISS (original VYOMA model)
// Simplified geometry in metres (truss ~109 m along x, pressurised modules along y, zenith z). Joint axes follow the
// public ISS configuration also used by God's Eye View's articulation: SARJ (alpha) turns each outboard truss about
// the truss axis; each array's BGA (beta) turns the wing about its mast; TRRJ turns the main radiators.
const deg = Math.PI / 180;
const WINGS: { key: string; x: number; side: 1 | -1 }[] = [
  { key: "bga_2a", x: -38, side: 1 }, { key: "bga_4a", x: -38, side: -1 }, { key: "bga_2b", x: -52, side: 1 }, { key: "bga_4b", x: -52, side: -1 },
  { key: "bga_1a", x: 38, side: 1 }, { key: "bga_3a", x: 38, side: -1 }, { key: "bga_1b", x: 52, side: 1 }, { key: "bga_3b", x: 52, side: -1 },
];

/** Joint angles (deg) from directly received public telemetry, or null -> nominal pose. */
export function issJoints(m: MissionState): Record<string, number> | null {
  const t = m.live?.payload.iss_telemetry;
  return t?.status === "live" && t.joints ? Object.fromEntries(Object.entries(t.joints).map(([k, v]) => [k, v.value_deg])) : null;
}

export function IssModel({ mission }: { mission: MutableRefObject<MissionState> }) {
  const metal = useMemo(() => new THREE.MeshStandardMaterial({ color: "#c9ccd3", metalness: 0.55, roughness: 0.45 }), []);
  const array = useMemo(() => new THREE.MeshStandardMaterial({ color: "#b5863a", metalness: 0.35, roughness: 0.55, side: THREE.DoubleSide }), []);
  const rad = useMemo(() => new THREE.MeshStandardMaterial({ color: "#eef0f4", metalness: 0.1, roughness: 0.8, side: THREE.DoubleSide }), []);
  const g = useRef<Record<string, THREE.Group | null>>({});
  const set = (k: string) => (el: THREE.Group | null) => { g.current[k] = el; };
  // articulate every frame from the latest authoritative sample (smoothly, max 10 deg/s like upstream's rate limit)
  useFrame((_, dt) => {
    const j = issJoints(mission.current) ?? {};
    const step = 10 * deg * Math.min(dt, 0.1);
    const turn = (k: string, axis: "x" | "z") => {
      const el = g.current[k];
      if (!el) return;
      const target = (j[k] ?? 0) * deg;
      const cur = el.rotation[axis];
      const d = Math.atan2(Math.sin(target - cur), Math.cos(target - cur));
      el.rotation[axis] = cur + Math.max(-step, Math.min(step, d));
    };
    turn("sarj_port", "x"); turn("sarj_stbd", "x"); turn("trrj_port", "z"); turn("trrj_stbd", "z");
    WINGS.forEach((w) => turn(w.key, "z"));
  });
  const wing = (w: (typeof WINGS)[number]) => (
    <group key={w.key} ref={set(w.key)} position={[w.x, 0, 0]}>
      {/* mast along z; blanket ~35 m x 12 m on one side of the truss */}
      <mesh material={array} position={[0, 0, w.side * 19]}><boxGeometry args={[11.6, 0.08, 34]} /></mesh>
      <mesh material={metal} position={[0, 0, w.side * 19]}><boxGeometry args={[0.35, 0.35, 35]} /></mesh>
    </group>
  );
  return (
    <group>
      <mesh material={metal}><boxGeometry args={[109, 1.8, 1.8]} /></mesh>
      <mesh material={metal} position={[0, 0, -3.4]} rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[2.1, 2.1, 52, 20]} /></mesh>
      <mesh material={metal} position={[0, 14, -3.4]} rotation={[0, 0, Math.PI / 2]}><cylinderGeometry args={[2.1, 2.1, 22, 20]} /></mesh>
      <group ref={set("sarj_port")}>{WINGS.filter((w) => w.x < 0).map(wing)}</group>
      <group ref={set("sarj_stbd")}>{WINGS.filter((w) => w.x > 0).map(wing)}</group>
      <group position={[-14, 0, 0]}><group ref={set("trrj_port")}><mesh material={rad} position={[0, 0, -12]}><boxGeometry args={[3.4, 0.08, 22]} /></mesh></group></group>
      <group position={[14, 0, 0]}><group ref={set("trrj_stbd")}><mesh material={rad} position={[0, 0, -12]}><boxGeometry args={[3.4, 0.08, 22]} /></mesh></group></group>
    </group>
  );
}
