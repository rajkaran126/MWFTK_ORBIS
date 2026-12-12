// Live-monitoring presentation features adapted from God's Eye View's satellite layer (behaviour, not code):
// orbit direction chevrons, orbit segments behind the Earth dimmed, ground track + nadir line + coverage footprint,
// screen-space click-to-select, proximity lines to the nearest catalogued objects. Every position comes from the server's
// SGP4 estimates (orbit/ground track/nearest list); the client only draws them.
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import { useMissionCommand } from "../providers/MissionProvider";
import { setTracking } from "./tracking";
import { eciToScene, propagate } from "../simulation/orbit";
import type { MissionState, Vec3 } from "../types/mission";

const R_E_UNITS = 6.378137; // Earth radius in scene units (1 unit = 1000 km)
const OMEGA = 7.2921159e-5;
const DEG = Math.PI / 180;

/** Earth-fixed (lat, lon, height km) -> scene coordinates at sidereal angle `gmst` (same convention as the Earth mesh). */
export function ecefToScene(latDeg: number, lonDeg: number, hKm: number, gmst: number): THREE.Vector3 {
  const r = 6378.137 + hKm, la = latDeg * DEG, lo = lonDeg * DEG + gmst;
  return new THREE.Vector3(...eciToScene([r * Math.cos(la) * Math.cos(lo), r * Math.cos(la) * Math.sin(lo), r * Math.sin(la)] as Vec3));
}

function liveGmst(m: MissionState): number {
  const p = m.live?.payload;
  if (!p) return 0;
  return p.gmst_rad + OMEGA * Math.min(3, (performance.now() - (m.live?.receivedAt ?? performance.now())) / 1000);
}

/** Orbit ring of the selection: segments hidden by the Earth (seen from the camera) are dimmed; direction chevrons. */
export function OrbitRing({ mission, root }: { mission: MutableRefObject<MissionState>; root: MutableRefObject<THREE.Group | null> }) {
  const track = mission.current.session?.live?.track ?? [];
  const pts = useMemo(() => track.map((p) => new THREE.Vector3(...eciToScene(p as Vec3))), [track]);
  const line = useMemo(() => {
    const g = new THREE.BufferGeometry().setFromPoints(pts.length ? pts : [new THREE.Vector3()]);
    g.setAttribute("color", new THREE.BufferAttribute(new Float32Array(Math.max(1, pts.length) * 3), 3));
    const l = new THREE.Line(g, new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.9 }));
    l.frustumCulled = false;
    return l;
  }, [pts]);
  // chevrons at uniform orbital-time steps (track samples are uniform in time): small cones pointing along the motion
  const chev = useMemo(() => {
    const step = 12, n = Math.max(0, Math.floor((pts.length - 1) / step));
    const m = new THREE.InstancedMesh(new THREE.ConeGeometry(0.32, 1, 3), new THREE.MeshBasicMaterial({ color: "#ffffff", transparent: true, opacity: 0.8 }), Math.max(1, n));
    m.count = n;
    m.userData = { step, n };
    m.frustumCulled = false;
    return m;
  }, [pts]);
  const last = useRef(0);
  const _c = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera }) => {
    const est = mission.current.live?.payload?.selected;
    if (est && root.current) { // near the satellite the local arc takes over (the chords would float off the model)
      const far = new THREE.Vector3(...eciToScene(est.r_km)).add(root.current.position).length() > 0.3;
      line.visible = chev.visible = far;
    }
    if (!pts.length || performance.now() - last.current < 150) return;
    last.current = performance.now();
    const off = root.current?.position ?? _c.set(0, 0, 0);
    const cam = camera.position.clone().sub(off); // camera in Earth-centred scene coordinates
    const col = line.geometry.getAttribute("color") as THREE.BufferAttribute;
    pts.forEach((p, i) => {
      // occluded when the segment camera->point passes inside the Earth sphere
      const d = p.clone().sub(cam), L = d.length();
      d.divideScalar(L);
      const t = -cam.dot(d);
      const hidden = t > 0 && t < L && cam.clone().add(d.multiplyScalar(t)).length() < R_E_UNITS;
      const v = hidden ? 0.28 : 1.0;
      col.setXYZ(i, v, v, v);
    });
    col.needsUpdate = true;
    // chevrons keep a constant on-screen size (~1.4 % of their distance to the camera), like the markers
    const { step, n } = chev.userData as { step: number; n: number };
    const q = new THREE.Quaternion(), mat = new THREE.Matrix4(), up = new THREE.Vector3(0, 1, 0), sc = new THREE.Vector3();
    for (let k = 0; k < n; k++) {
      const a = pts[k * step], b = pts[k * step + 1];
      q.setFromUnitVectors(up, b.clone().sub(a).normalize());
      const size = Math.max(1e-4, a.distanceTo(cam) * 0.014);
      mat.compose(a, q, sc.set(size, size, size));
      chev.setMatrixAt(k, mat);
    }
    chev.instanceMatrix.needsUpdate = true;
  });
  if (pts.length < 2) return null;
  return <group><primitive object={line} /><primitive object={chev} /></group>;
}

/** Ground track over one orbit, nadir line and the coverage footprint (horizon circle at 10 deg minimum elevation). */
export function GroundTrack({ mission, selState }: { mission: MutableRefObject<MissionState>; selState: () => { r: Vec3; v: Vec3 } | null }) {
  const gt = mission.current.session?.live?.ground_track ?? [];
  const track = useMemo(() => {
    const g = new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(new Float32Array(Math.max(1, gt.length) * 3), 3));
    const l = new THREE.Line(g, new THREE.LineDashedMaterial({ color: "#ffd166", dashSize: 0.05, gapSize: 0.04, transparent: true, opacity: 0.85 }));
    l.frustumCulled = false;
    return l;
  }, [gt]);
  const foot = useMemo(() => {
    const g = new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(new Float32Array(97 * 3), 3));
    const l = new THREE.LineLoop(g, new THREE.LineBasicMaterial({ color: "#4fd8ff", transparent: true, opacity: 0.9 }));
    l.frustumCulled = false;
    return l;
  }, []);
  const nadir = useMemo(() => {
    const g = new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(new Float32Array(6), 3));
    const l = new THREE.Line(g, new THREE.LineBasicMaterial({ color: "#4fd8ff", transparent: true, opacity: 0.6 }));
    l.frustumCulled = false;
    return l;
  }, []);
  const lastSample = useRef<unknown>(null);
  const ng = useRef<THREE.Group>(null);
  useFrame(() => {
    const m = mission.current;
    // nadir line: from the satellite's per-frame position straight down to the surface (relative to the satellite)
    const st = selState();
    nadir.visible = !!st;
    if (st && ng.current) {
      const r = new THREE.Vector3(...eciToScene(st.r)), down = r.clone().setLength(R_E_UNITS + 0.005).sub(r);
      ng.current.position.copy(r);
      const np = nadir.geometry.getAttribute("position") as THREE.BufferAttribute;
      np.setXYZ(0, 0, 0, 0); np.setXYZ(1, down.x, down.y, down.z); np.needsUpdate = true;
    }
    // ground geometry only changes with each 1 Hz sample: rebuild then, not every frame
    if (m.live?.payload === lastSample.current && lastSample.current !== null && track.userData.gt === gt) return;
    lastSample.current = m.live?.payload ?? null; track.userData.gt = gt;
    const gm = liveGmst(m);
    const pos = track.geometry.getAttribute("position") as THREE.BufferAttribute;
    gt.forEach(([la, lo], i) => { const v = ecefToScene(la, lo, 8, gm); pos.setXYZ(i, v.x, v.y, v.z); });
    pos.needsUpdate = true;
    track.computeLineDistances();
    const est = m.live?.payload.selected;
    foot.visible = !!est;
    if (!est) return;
    // footprint: Earth-central angle lambda for 10 deg minimum elevation
    const eps = 10 * DEG, rho = Math.asin(6378.137 / (6378.137 + est.altitude_km));
    const lam = Math.PI / 2 - eps - Math.asin(Math.sin(rho) * Math.cos(eps)) * 1;
    const lat0 = est.latitude_deg * DEG, lon0 = est.longitude_deg * DEG;
    const fp = foot.geometry.getAttribute("position") as THREE.BufferAttribute;
    for (let k = 0; k <= 96; k++) {
      const az = (2 * Math.PI * k) / 96;
      const la = Math.asin(Math.sin(lat0) * Math.cos(lam) + Math.cos(lat0) * Math.sin(lam) * Math.cos(az));
      const lo = lon0 + Math.atan2(Math.sin(az) * Math.sin(lam) * Math.cos(lat0), Math.cos(lam) - Math.sin(lat0) * Math.sin(la));
      const v = ecefToScene(la / DEG, lo / DEG, 5, gm);
      fp.setXYZ(k, v.x, v.y, v.z);
    }
    fp.needsUpdate = true;
  });
  return <group><primitive object={track} /><primitive object={foot} /><group ref={ng}><primitive object={nadir} /></group></group>;
}

/** Lines from the selection to its nearest catalogued objects (server KD-tree), coloured by distance. Anchored at the
 *  selection's per-frame position (same instant as its model) with vertices relative to it, so they meet the model exactly. */
export function ProximityLines({ mission, selState, positions, index }: {
  mission: MutableRefObject<MissionState>; selState: () => { r: Vec3; v: Vec3 } | null; positions: () => THREE.BufferAttribute; index: Map<number, number>;
}) {
  const g = useRef<THREE.Group>(null);
  const lines = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(12 * 3), 3));
    geo.setAttribute("color", new THREE.BufferAttribute(new Float32Array(12 * 3), 3));
    const l = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.85 }));
    l.frustumCulled = false;
    return l;
  }, []);
  useFrame(() => {
    const near = mission.current.live?.payload?.nearest ?? [], st = selState();
    const pos = lines.geometry.getAttribute("position") as THREE.BufferAttribute, col = lines.geometry.getAttribute("color") as THREE.BufferAttribute;
    if (!st || !g.current) { lines.geometry.setDrawRange(0, 0); return; }
    const a = new THREE.Vector3(...eciToScene(st.r)), src = positions(), c = new THREE.Color();
    g.current.position.copy(a);
    let k = 0;
    for (const o of near.slice(0, 6)) {
      const i = index.get(o.norad_id);
      if (i == null) continue;
      pos.setXYZ(k, 0, 0, 0); pos.setXYZ(k + 1, src.getX(i) - a.x, src.getY(i) - a.y, src.getZ(i) - a.z);
      c.set(o.distance_km < 100 ? "#ff5a4f" : o.distance_km < 500 ? "#ffb347" : "#9aa3b8");
      col.setXYZ(k, c.r, c.g, c.b); col.setXYZ(k + 1, c.r, c.g, c.b); k += 2;
    }
    pos.needsUpdate = col.needsUpdate = true;
    lines.geometry.setDrawRange(0, k);
  });
  return <group ref={g}><primitive object={lines} /></group>;
}

/** Local orbit arc through the satellite's CURRENT position: its own state propagated +-10 min (two-body), sampled
 *  densely near the satellite (quadratic spacing) and drawn relative to it, so the path passes exactly through the model.
 *  The coarse full-orbit ring (server track, ~180 chords, up to ~1 km sag) is hidden while the camera is near. */
export function LocalArc({ selState }: { selState: () => { r: Vec3; v: Vec3 } | null }) {
  const N = 401, SPAN = 600;
  const g = useRef<THREE.Group>(null);
  const line = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(N * 3), 3).setUsage(THREE.DynamicDrawUsage));
    const l = new THREE.Line(geo, new THREE.LineBasicMaterial({ color: "#ffffff", transparent: true, opacity: 0.9 }));
    l.frustumCulled = false;
    return l;
  }, []);
  useFrame(() => {
    const st = selState();
    if (!g.current) return;
    g.current.visible = !!st;
    if (!st) return;
    const c = new THREE.Vector3(...eciToScene(st.r));
    g.current.position.copy(c);
    const pos = line.geometry.getAttribute("position") as THREE.BufferAttribute;
    for (let i = 0; i < N; i++) {
      const u = (2 * i) / (N - 1) - 1, t = Math.sign(u) * SPAN * u * u;
      const p = eciToScene(propagate(st.r, st.v, t)[0]);
      pos.setXYZ(i, p[0] - c.x, p[1] - c.y, p[2] - c.z);
    }
    pos.needsUpdate = true;
  });
  return <group ref={g}><primitive object={line} /></group>;
}

/** Screen-space click-to-select: the nearest marker within 12 px of the click becomes the shared live selection. */
export function ClickSelect({ mission, root, positions }: {
  mission: MutableRefObject<MissionState>; root: MutableRefObject<THREE.Group | null>; positions: () => THREE.BufferAttribute | null;
}) {
  const { camera, gl } = useThree();
  const send = useMissionCommand();
  useEffect(() => {
    const el = gl.domElement;
    let down: { x: number; y: number } | null = null;
    const onDown = (e: PointerEvent) => { down = { x: e.clientX, y: e.clientY }; };
    const onUp = (e: PointerEvent) => {
      if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4) return; // a drag, not a click
      const pos = positions(), entries = mission.current.session?.live?.entries ?? [];
      if (!pos) return;
      const rect = el.getBoundingClientRect(), off = root.current?.position ?? new THREE.Vector3();
      let best = -1, bestD = 12;
      const v = new THREE.Vector3();
      const camE = camera.position.clone().sub(off); // camera in Earth-centred scene coordinates
      const w = new THREE.Vector3();
      for (let i = 0; i < Math.min(entries.length, pos.count); i++) {
        w.set(pos.getX(i), pos.getY(i), pos.getZ(i));
        v.copy(w).add(off).project(camera);
        if (v.z > 1) continue;
        // objects hidden behind the Earth cannot be picked (God's Eye View behaviour)
        const dvec = w.clone().sub(camE), L = dvec.length(); dvec.divideScalar(L);
        const t = -camE.dot(dvec);
        if (t > 0 && t < L && camE.clone().addScaledVector(dvec, t).length() < R_E_UNITS) continue;
        const sx = ((v.x + 1) / 2) * rect.width + rect.left, sy = ((1 - v.y) / 2) * rect.height + rect.top;
        const d = Math.hypot(sx - e.clientX, sy - e.clientY);
        if (d < bestD) { bestD = d; best = i; }
      }
      if (best < 0) return;
      const nid = entries[best].norad_id;
      if (e.shiftKey || e.ctrlKey || e.metaKey) { // build a multi-satellite conjunction-inspection set
        const cur = mission.current.session?.live?.inspect?.norad_ids ?? [];
        const sel = mission.current.session?.live?.selected;
        const base = cur.length ? cur : sel != null ? [sel] : [];
        const next = base.includes(nid) ? base.filter((x) => x !== nid) : [...base, nid].slice(-4);
        void send("LIVE_INSPECT", { norad_ids: next });
        window.dispatchEvent(new CustomEvent("orbis:camera", { detail: "conjunction" }));
      } else {
        // God's Eye View: clicking a satellite selects it, flies the camera to it and tracks it (Esc releases)
        void send("LIVE_SELECT", { norad_id: nid });
        window.dispatchEvent(new CustomEvent("orbis:camera", { detail: "global" }));
        setTracking(true);
      }
    };
    el.addEventListener("pointerdown", onDown);
    el.addEventListener("pointerup", onUp);
    return () => { el.removeEventListener("pointerdown", onDown); el.removeEventListener("pointerup", onUp); };
  }, [camera, gl, mission, positions, root, send]);
  return null;
}

/** Multi-satellite conjunction inspection (Cam 3) and hypothetical what-if (Cam 4). For every inspected pair: a live line
 *  between the two objects now (labelled by colour: red < 10 km, amber < 50 km, grey beyond), and at the predicted TCA
 *  both positions joined by a magenta miss-distance segment. What-if: the twin's original (grey) and hypothetical
 *  revised (green) arcs of the primary, plus both TCA segments. All geometry comes from the server. */
export function InspectLayer({ mission, positions, index }: {
  mission: MutableRefObject<MissionState>; positions: () => THREE.BufferAttribute; index: Map<number, number>;
}) {
  const MAXP = 6;
  const make = (n: number, mat: THREE.LineBasicMaterial) => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(n * 3), 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute("color", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
    const l = new THREE.LineSegments(g, mat); l.frustumCulled = false; return l;
  };
  const now = useMemo(() => make(MAXP * 2, new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.9 })), []);
  const tca = useMemo(() => make(MAXP * 2 + 4, new THREE.LineBasicMaterial({ vertexColors: true })), []);
  const arc = (color: string) => { const l = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.9 })); l.frustumCulled = false; return l; };
  const orig = useMemo(() => arc("#9aa3b8"), []), rev = useMemo(() => arc("#3ddc84"), []);
  const inspect = mission.current.session?.live?.inspect, wi = mission.current.session?.live?.whatif;
  useEffect(() => {
    const pos = tca.geometry.getAttribute("position") as THREE.BufferAttribute, col = tca.geometry.getAttribute("color") as THREE.BufferAttribute;
    const c = new THREE.Color("#ff4fd8"); let k = 0;
    const seg = (a: Vec3, b: Vec3, color: THREE.Color) => {
      const p = eciToScene(a), q = eciToScene(b);
      pos.setXYZ(k, p[0], p[1], p[2]); col.setXYZ(k++, color.r, color.g, color.b);
      pos.setXYZ(k, q[0], q[1], q[2]); col.setXYZ(k++, color.r, color.g, color.b);
    };
    (inspect?.pairs ?? []).slice(0, MAXP).forEach((p) => seg(p.r_a_tca_km, p.r_b_tca_km, c));
    if (wi?.revised) seg(wi.revised.r_a_tca_km, wi.revised.r_b_tca_km, new THREE.Color("#3ddc84"));
    pos.needsUpdate = col.needsUpdate = true; tca.geometry.setDrawRange(0, k);
    const pts = (t: Vec3[]) => new THREE.BufferGeometry().setFromPoints(t.map((r) => new THREE.Vector3(...eciToScene(r))));
    orig.geometry.dispose(); rev.geometry.dispose();
    orig.geometry = pts(wi?.trajectory_original ?? []); rev.geometry = pts(wi?.trajectory_revised ?? []);
  }, [inspect, wi, tca, orig, rev]);
  useFrame(() => {
    const src = positions(), pos = now.geometry.getAttribute("position") as THREE.BufferAttribute, col = now.geometry.getAttribute("color") as THREE.BufferAttribute;
    const pairs = mission.current.session?.live?.inspect?.pairs ?? [], c = new THREE.Color(); let k = 0;
    for (const p of pairs.slice(0, MAXP)) {
      const ia = index.get(p.a), ib = index.get(p.b);
      if (ia == null || ib == null) continue;
      c.set(p.miss_km < 10 ? "#ff3b30" : p.miss_km < 50 ? "#ffb347" : "#9aa3b8");
      for (const i of [ia, ib]) { pos.setXYZ(k, src.getX(i), src.getY(i), src.getZ(i)); col.setXYZ(k++, c.r, c.g, c.b); }
    }
    pos.needsUpdate = col.needsUpdate = true; now.geometry.setDrawRange(0, k);
  });
  return <group><primitive object={now} /><primitive object={tca} /><primitive object={orig} /><primitive object={rev} /></group>;
}
