import { classColor, DEBRIS_COLOR, selection, vector } from "../simulation/catalogue";
import { CatalogueOverlay, InspectionPaths } from "./CatalogueOverlay";
import { MarkerMotion } from "../simulation/display";
// Live-monitoring layer for the Space Simulator (God's Eye View integration).
// All positions are the server's SGP4 estimates (1 Hz, identical on every laptop). Between samples each object is
// dead-reckoned with its own state vector (two-body, <= 30 s) — interpolation only, never a new state.
// Rendering: every object is a round marker with a FIXED on-screen size (one draw call), colour = class. Markers are
// symbols, not to scale. The selected object gets its orbit and, its velocity-aligned model at a fixed display size.
import { Suspense, useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { useFrame } from "@react-three/fiber";
import { useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { eciDirToScene, eciToScene, M_PER_UNIT, propagate } from "../simulation/orbit";
import { markerMaterial, modelDisplayUnits } from "./markers";
import { ClickSelect, GroundTrack, InspectLayer, LocalArc, OrbitRing } from "./LiveExtras";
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
  if (!p || p.catalogue_version !== m.session?.live?.catalogue_version) return null;
  const r = [p.r_km[3 * i], p.r_km[3 * i + 1], p.r_km[3 * i + 2]];
  const v = [p.v_km_s[3 * i], p.v_km_s[3 * i + 1], p.v_km_s[3 * i + 2]];
  if (r.some((x) => x == null) || v.some((x) => x == null)) return null;
  const dt = Math.min(30, (now - (m.live?.receivedAt ?? now)) / 1000);
  const [rr, vv] = propagate(r as Vec3, v as Vec3, dt);
  return { r: rr, v: vv };
}


// Size by optical depth, not Euclidean range (see modelDisplayUnits): off-centre targets keep the same angular size.
const DOT_PX = 5.5, SELECTED_PX = 10;


export function LiveLayer({ mission, root, scaleRef, layer, mode }: {
  layer: MutableRefObject<HTMLDivElement | null>; mode: string;
  mission: MutableRefObject<MissionState>; root: MutableRefObject<THREE.Group | null>; scaleRef: MutableRefObject<number>;
}) {
  const ms = mission.current;
  const entries = ms.session?.live?.entries ?? [];
  const colors = ms.session?.live?.class_colors ?? {};
  const selected = ms.session?.live?.selected ?? null;
  const selIdx = useMemo(() => entries.findIndex((e) => e.norad_id === selected), [entries, selected]);
  const selEntry = selIdx >= 0 ? entries[selIdx] : null;
  const debris = selEntry?.class === "debris";
  const multi = !!ms.session?.live?.inspect?.norad_ids.length;
  const ids = selection(ms.session?.live);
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
  const motion = useMemo(() => new MarkerMotion(entries.length), [entries.length]);
  const lastSizes = useRef<number[] | null>(null);


  // screening hits (red) and stale element sets (dimmed) — God's Eye View-style data-quality styling
  const flagged = useMemo(() => new Set((ms.session?.live?.screening?.events ?? []).map((e) => e.norad_id)), [ms.session?.live?.screening]);
  const inspected = useMemo(() => new Set(ms.session?.live?.inspect?.norad_ids ?? []), [ms.session?.live?.inspect]);
  const index = useMemo(() => new Map(entries.map((e, i) => [e.norad_id, i])), [entries]);
  const baseSize = useMemo(() => entries.map((e, i) => (i === selIdx ? SELECTED_PX : inspected.has(e.norad_id) ? 11 : flagged.has(e.norad_id) ? 10 : e.debris_watch ? 9 : e.freshness === "stale" ? 4 : DOT_PX)), [entries, selIdx, flagged, inspected]);
  useEffect(() => {
    const col = points.geometry.getAttribute("color") as THREE.BufferAttribute;
    const c = new THREE.Color();
    entries.forEach((e, i) => {
      c.set(e.class === "debris" ? DEBRIS_COLOR : i === selIdx ? "#ffffff" : inspected.has(e.norad_id) ? "#ff4fd8" : flagged.has(e.norad_id) ? "#ff3b30" : colors[e.class] ?? "#9aa3b8");
      if (e.freshness === "stale" && i !== selIdx) c.multiplyScalar(0.45);
      col.setXYZ(i, c.r, c.g, c.b);
    });
    col.needsUpdate = true;
  }, [entries, colors, selIdx, points, flagged, inspected]);

  useFrame(({ camera }) => {
    const m = mission.current, p = m.live?.payload;
    const pos = points.geometry.getAttribute("position") as THREE.BufferAttribute;
    const size = points.geometry.getAttribute("size") as THREE.BufferAttribute;
    if (!p || p.catalogue_version !== m.session?.live?.catalogue_version) {
      points.geometry.setDrawRange(0, 0);

      return;
    }
    const changed = motion.prepare(p);
    const n = motion.count;
    const dt = Math.min(30, (frameNow() - (m.live?.receivedAt ?? 0)) / 1000);
    motion.render(dt, pos.array as Float32Array);
    if (changed || lastSizes.current !== baseSize) {
      for (let i = 0; i < n; i++) size.setX(i, motion.valid(i) ? baseSize[i] : 0);
      lastSizes.current = baseSize;
      size.needsUpdate = true;
    }
    points.geometry.setDrawRange(0, n);
    pos.needsUpdate = true;
  });
  useEffect(() => () => { points.geometry.dispose(); points.material.dispose(); }, [points]);
  const selState = () => (selIdx >= 0 ? liveObjectState(mission.current, selIdx) : null);
  return (
    <group>
      <primitive object={points} />
      <CatalogueOverlay layer={layer} mode={mode} root={root} mission={mission} points={points} index={index} />
      <InspectionPaths mission={mission} index={index} mode={mode} root={root} />
      <DebrisOrbits mission={mission} />
      {selIdx>=0 && !multi && <OrbitRing mission={mission} root={root} color={classColor(ms.session?.live, selEntry?.class)} />}
      {selIdx>=0 && !multi && <LocalArc key={String(selected)} selState={selState} debris={debris} color={classColor(ms.session?.live, selEntry?.class)} />}
      {selIdx>=0 && !debris && <GroundTrack key={"foot-"+selected} mission={mission} selState={selState} multi={multi} />}
      <InspectLayer mission={mission} mode={mode} />
      <ClickSelect mode={mode} mission={mission} root={root} positions={() => points.geometry.getAttribute("position") as THREE.BufferAttribute} />
      {ids.map(id => {
        const i = index.get(id);
        if (i == null || entries[i].class === "debris") return null;
        return <SelectedModel key={id} mission={mission} i={i} entry={entries[i]} root={root}
          points={points} active={id === selected} scaleRef={scaleRef} />;
      })}
    </group>
  );
}

/** Switch for the all-debris orbit layer (the legend's checkbox). On by default. */
export const debrisOrbits = { on: true };
export function setDebrisOrbits(on: boolean) { debrisOrbits.on = on; dispatchEvent(new CustomEvent("orbis:debris-orbits", { detail: on })); }

/** One orbit for every debris object: two-body from its current SGP4 state, refreshed every 30 s (display only, one draw call). */
function DebrisOrbits({ mission }: { mission: MutableRefObject<MissionState> }) {
  const SEG = 48;
  const lines = useMemo(() => {
    const l = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: DEBRIS_COLOR, transparent: true, opacity: 0.12, depthWrite: false }));
    l.frustumCulled = false;
    return l;
  }, []);
  const last = useRef({ at: -Infinity, version: "" });
  useEffect(() => {
    const f = () => { lines.visible = debrisOrbits.on; };
    f(); addEventListener("orbis:debris-orbits", f);
    return () => { removeEventListener("orbis:debris-orbits", f); lines.geometry.dispose(); lines.material.dispose(); };
  }, [lines]);
  useFrame(() => {
    const m = mission.current, live = m.session?.live, p = m.live?.payload;
    if (!lines.visible || !live?.entries || !p || p.catalogue_version !== live.catalogue_version) return;
    if (last.current.version === p.catalogue_version && performance.now() - last.current.at < 30000) return;
    last.current = { at: performance.now(), version: p.catalogue_version };
    const out: number[] = [];
    live.entries.forEach((e, i) => {
      const rate = e.element_set.mean_motion_rev_day, r = vector(p.r_km, i), v = vector(p.v_km_s, i);
      if (e.class !== "debris" || !(rate > 0) || !r || !v) return;
      const period = 86400 / rate;
      let a = eciToScene(r);
      for (let k = 1; k <= SEG; k++) {
        const b = eciToScene(propagate(r, v, (k * period) / SEG)[0]);
        out.push(a[0], a[1], a[2], b[0], b[1], b[2]); a = b;
      }
    });
    lines.geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(out), 3));
    lines.geometry.computeBoundingSphere();
  });
  return <primitive object={lines} />;
}

function SelectedModel({ mission, i, entry, root, points, active, scaleRef }: {
  mission: MutableRefObject<MissionState>; i: number; entry: {norad_id:number; name:string; class:string};
  root: MutableRefObject<THREE.Group | null>; points: THREE.Points; active: boolean; scaleRef: MutableRefObject<number>;
}) {
  const group = useRef<THREE.Group>(null);
  const iss = entry.norad_id === 25544;
  const basis = useMemo(() => new THREE.Matrix4(), []);
  const corners=useRef<THREE.Vector3[]>([]);
  const screen=useMemo(()=>new THREE.Vector3(),[]);
  useFrame(({camera,size:viewport}) => {
    const g = group.current;
    if (!g) return;
    const st = liveObjectState(mission.current,i);
    g.visible = !!st;
    if (!st || !root.current) return;
    g.position.set(...eciToScene(st.r));
    const z = g.position.clone().normalize();
    const x = new THREE.Vector3().crossVectors(new THREE.Vector3(...eciDirToScene(st.v)),z).normalize();
    const y = new THREE.Vector3().crossVectors(z,x).normalize();
    g.quaternion.setFromRotationMatrix(basis.makeBasis(x,y,z));
    const depth=-g.position.clone().add(root.current.position).applyMatrix4(camera.matrixWorldInverse).z;
    if(depth<=0){g.visible=false;return;}
    const units=modelDisplayUnits(depth,viewport.height,camera);
    // Cache mesh bounds in the model frame. Measuring their projection also
    // compensates for the wings turning edge-on as the camera orbits.
    if(!corners.current.length && g.children.length) {
      g.updateWorldMatrix(true,true);
      const inverse=g.matrixWorld.clone().invert();
      g.traverse(node=>{
        if(!(node instanceof THREE.Mesh)) return;
        if(!node.geometry.boundingBox) node.geometry.computeBoundingBox();
        const box=node.geometry.boundingBox;
        if(!box) return;
        const local=inverse.clone().multiply(node.matrixWorld);
        for(const x of [box.min.x,box.max.x]) for(const y of [box.min.y,box.max.y]) for(const z of [box.min.z,box.max.z])
          corners.current.push(new THREE.Vector3(x,y,z).applyMatrix4(local));
      });
    }
    let radius=0;
    const view=basis.premultiply(camera.matrixWorldInverse);
    for(const corner of corners.current){
      screen.copy(corner).applyMatrix4(view);
      radius=Math.max(radius,Math.hypot(screen.x-view.elements[12],screen.y-view.elements[13]));
    }
    const k=Math.max(1,units*M_PER_UNIT/(radius>0?radius*2:iss?110:11)); // never below true size
    g.scale.setScalar(k * scaleRef.current / M_PER_UNIT);
    if (active) (window as any).__orbisModelScale = k;
    const size = points.geometry.getAttribute("size");
    if (size.getX(i) && g.children.length) { size.setX(i,0); size.needsUpdate = true; }
  });
  return <group ref={group}>
    <Suspense fallback={null}>{iss ? <IssModel mission={mission} /> : <CatalogueModel entry={entry} />}</Suspense>
  </group>;
}

// Model axes inside the selection group (x = orbit normal, y = velocity, z = zenith): the Blender assets use
// +X forward and +Y up (glTF), so rotate them to forward = velocity, up = zenith.
const GLB_BASIS = new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(
  new THREE.Vector3(0, 1, 0), new THREE.Vector3(0, 0, 1), new THREE.Vector3(1, 0, 0)));

/** The selected catalogue object "pops out" as a model at true size: the ORBIS Blender satellite for payloads,
 *  the Blender rocket body for rocket bodies, a small neutral fragment for other debris. */
function CatalogueModel({ entry }: { entry: { name: string; class: string } }) {
  const rocket = /R\/B|ROCKET/i.test(entry.name);
  if (entry.class === "debris" && !rocket) {
    return <mesh><icosahedronGeometry args={[0.6, 0]} /><meshStandardMaterial color="#8d8f96" metalness={0.5} roughness={0.6} flatShading /></mesh>;
  }
  return <GlbModel url={rocket ? "/assets/models/secondary-rocket-body.glb" : "/assets/models/orbis-primary.glb"} />;
}

function GlbModel({ url }: { url: string }) {
  const { scene } = useGLTF(url);
  // Keep the Blender textures and reflectance, with a small fill for dark-side inspection.
  const obj = useMemo(() => {
    const clone = scene.clone(true);
    const materials = new Map<THREE.MeshStandardMaterial, THREE.MeshStandardMaterial>();
    clone.traverse(node => {
      if (!(node instanceof THREE.Mesh) || !node.material?.isMeshStandardMaterial) return;
      const source = node.material as THREE.MeshStandardMaterial;
      if (!materials.has(source)) {
        const mat = source.clone();
        mat.emissive.copy(source.color).multiplyScalar(0.27).add(new THREE.Color(0.028,0.041,0.075));
        mat.emissiveMap = source.map;
        mat.envMapIntensity = 1.8;
        materials.set(source,mat);
      }
      node.material = materials.get(source)!;
    });
    return { clone, materials };
  },[scene]);
  useEffect(()=>()=>obj.materials.forEach(mat=>mat.dispose()),[obj]);
  return <group quaternion={GLB_BASIS}><primitive object={obj.clone} /></group>;
}

// ------------------------------------------------------------------ procedural ISS (original ORBIS model)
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
