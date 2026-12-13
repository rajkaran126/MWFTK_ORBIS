import {footprint,regime} from "../simulation/orbitalRegime";
// Live-monitoring presentation features adapted from God's Eye View's satellite layer (behaviour, not code):
// orbit direction chevrons, orbit segments behind the Earth dimmed, ground track + nadir line + coverage footprint,
// screen-space click-to-select, proximity lines to the nearest catalogued objects. Every position comes from the server's
// SGP4 estimates (orbit/ground track/nearest list); the client only draws them.
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import { useMissionCommand } from "../providers/MissionProvider";
import { setTracking, tracking } from "./tracking";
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
  return p.gmst_rad + OMEGA * Math.min(30, (performance.now() - (m.live?.receivedAt ?? performance.now())) / 1000);
}

/** Orbit ring of the selection: segments hidden by the Earth (seen from the camera) are dimmed; direction chevrons. */
export function OrbitRing({ mission, root, color = "#ffe457" }: { color?: string; mission: MutableRefObject<MissionState>; root: MutableRefObject<THREE.Group | null> }) {
  const track = mission.current.session?.live?.track ?? [];
  const pts = useMemo(() => track.map((p) => new THREE.Vector3(...eciToScene(p as Vec3))), [track]);
  // chevrons at uniform orbital-time steps (track samples are uniform in time): small cones pointing along the motion
  const chev = useMemo(() => {
    const step = 12, n = Math.max(0, Math.floor((pts.length - 1) / step));
    const m = new THREE.InstancedMesh(new THREE.ConeGeometry(0.32, 1, 3), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.8 }), Math.max(1, n));
    m.count = n;
    m.userData = { step, n };
    m.frustumCulled = false;
    return m;
  }, [pts, color]);
  const last = useRef(0);
  const _c = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera }) => {
    const est = mission.current.live?.payload?.selected;
    if (est && root.current) { // near the satellite the local arc takes over (the chords would float off the model)
      const far = new THREE.Vector3(...eciToScene(est.r_km)).add(root.current.position).distanceTo(camera.position) > 0.3;
      chev.visible = far;
    }
    if (!pts.length || performance.now() - last.current < 150) return;
    last.current = performance.now();
    const off = root.current?.position ?? _c.set(0, 0, 0);
    const cam = camera.position.clone().sub(off); // camera in Earth-centred scene coordinates
    // chevrons keep a constant on-screen size (~1.4 % of their distance to the camera), like the markers
    const { step, n } = chev.userData as { step: number; n: number };
    const q = new THREE.Quaternion(), mat = new THREE.Matrix4(), up = new THREE.Vector3(0, 1, 0), sc = new THREE.Vector3();
    for (let k = 0; k < n; k++) {
      const a = pts[k * step], b = pts[k * step + 1];
      q.setFromUnitVectors(up, b.clone().sub(a).normalize());
      const size = Math.max(1e-4, a.distanceTo(cam) * 0.009);
      mat.compose(a, q, sc.set(size, size, size));
      chev.setMatrixAt(k, mat);
    }
    chev.instanceMatrix.needsUpdate = true;
  });
  if (pts.length < 2) return null;
  return <primitive object={chev} />;
}

/** Ground track over one orbit, nadir line and the coverage footprint (horizon circle at 10 deg minimum elevation). */
export function GroundTrack({ mission, selState, multi }: { multi:boolean; mission: MutableRefObject<MissionState>; selState: () => { r: Vec3; v: Vec3 } | null }) {
  const gt = mission.current.session?.live?.ground_track ?? [];
  const track = useMemo(() => {
    const g = new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(new Float32Array(Math.max(1, gt.length) * 3), 3));
    const l = new THREE.Line(g, new THREE.LineDashedMaterial({ color: "#ffd166", dashSize: 0.05, gapSize: 0.04, transparent: true, opacity: 0.85 }));
    l.frustumCulled = false;
    return l;
  }, [gt]);
  const foot = useMemo(() => {
    const g = new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(new Float32Array(97 * 3), 3));
    const l = new THREE.Line(g, new THREE.LineDashedMaterial({ color: "#ffc54e", dashSize:.045, gapSize:.025, transparent:true, opacity:.92 }));
    l.frustumCulled = false;
    return l;
  }, []);
  const rays=useMemo(()=>{
    const geometry=new THREE.BufferGeometry().setAttribute("position",new THREE.BufferAttribute(new Float32Array(8*3),3));
    const lines=new THREE.LineSegments(geometry,new THREE.LineBasicMaterial({color:"#ffba37",transparent:true,opacity:.65}));
    lines.frustumCulled=false;
    return lines;
  },[]);
  const angle=useRef(0);
  useEffect(()=>{
    const onAngle=(event:Event)=>{
      const {id,angle:degrees}=(event as CustomEvent).detail;
      angle.current=id===mission.current.session?.live?.selected ? degrees : 0;
    };
    window.addEventListener("orbis:ona",onAngle);
    return ()=>window.removeEventListener("orbis:ona",onAngle);
  },[mission]);
  useEffect(()=>()=>{for(const obj of [rays,foot]) {obj.geometry.dispose();obj.material.dispose();}},[foot,rays]);
  useEffect(()=>()=>{track.geometry.dispose();track.material.dispose();},[track]);
  const lastSample=useRef<unknown>(null);
  const lastTime=useRef(-Infinity);
  const ends=useRef<THREE.Vector3[]>([]);
  useFrame(()=>{
    const m=mission.current, st=selState(), entry=m.session?.live?.selected_entry;
    rays.visible=foot.visible=!!st && !!entry;
    track.visible=!multi && gt.length>1 && !!st;
    if(!st || !entry) return;
    if(track.visible && (lastSample.current!==m.live?.payload || track.userData.gt!==gt)){
      lastSample.current=m.live?.payload;
      track.userData.gt=gt;
      const gm=liveGmst(m), pos=track.geometry.getAttribute("position") as THREE.BufferAttribute;
      gt.forEach(([la,lo],i)=>{const p=ecefToScene(la,lo,8,gm);pos.setXYZ(i,p.x,p.y,p.z);});
      pos.needsUpdate=true;track.computeLineDistances();
    }
    // Rays anchored at the satellite, vertices relative to it: far from Earth an absolute 32-bit start point lands
    // metres off the model (see InspectionPaths).
    const lines=rays.geometry.getAttribute("position") as THREE.BufferAttribute;
    rays.position.set(...eciToScene(st.r));
    if(performance.now()-lastTime.current>=65) {
      lastTime.current=performance.now();
      const edge=foot.geometry.getAttribute("position") as THREE.BufferAttribute;
      footprint(st.r,st.v,regime(entry.element_set),angle.current,96).forEach((p,k)=>{
        const end=new THREE.Vector3(...eciToScene(p)).setLength(R_E_UNITS+.009);
        edge.setXYZ(k,end.x,end.y,end.z);
        if(k<96 && k%24===0) ends.current[k/24]=end;
      });
      edge.needsUpdate=true;foot.computeLineDistances();
    }
    ends.current.forEach((end,k)=>{
      lines.setXYZ(k*2,0,0,0);
      lines.setXYZ(k*2+1,end.x-rays.position.x,end.y-rays.position.y,end.z-rays.position.z);
    });
    lines.needsUpdate=true;
  });
  return <group><primitive object={track}/><primitive object={foot}/><primitive object={rays}/></group>;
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
export function LocalArc({ selState, debris = false, color }: { debris?: boolean; color?: string; selState: () => { r: Vec3; v: Vec3 } | null }) {
  const N = debris ? 32 : 201, SPAN = debris ? 90 : 150;
  const g = useRef<THREE.Group>(null);
  const line = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(N * 3), 3).setUsage(THREE.DynamicDrawUsage));
    const l = new THREE.Line(geo, new THREE.LineBasicMaterial({ color: color ?? (debris ? "#ff485b" : "#ffe457"), transparent: true, opacity: 0.9 }));
    l.frustumCulled = false;
    return l;
  }, [debris, N, color]);
  useFrame(({camera}) => {
    const st = selState();
    if (!g.current) return;
    g.current.visible = !!st;
    if (!st) return;
    const c = new THREE.Vector3(...eciToScene(st.r));
    g.current.position.copy(c);
    if (!debris && camera.position.distanceTo(g.current.getWorldPosition(new THREE.Vector3())) > 0.3) {
      g.current.visible = false;
      return;
    }
    const pos = line.geometry.getAttribute("position") as THREE.BufferAttribute;
    for (let i = 0; i < N; i++) {
      const u = (2 * i) / (N - 1) - 1, t = debris ? (u - 1) * SPAN / 2 : Math.sign(u) * SPAN * u * u;
      const p = eciToScene(propagate(st.r, st.v, t)[0]);
      pos.setXYZ(i, p[0] - c.x, p[1] - c.y, p[2] - c.z);
    }
    pos.needsUpdate = true;
  });
  return <group ref={g}><primitive object={line} /></group>;
}

/** Screen-space click-to-select: the nearest marker within 12 px of the click becomes the shared live selection. */
export function ClickSelect({ mission, root, positions, mode }: {
  mode:string;
  mission: MutableRefObject<MissionState>; root: MutableRefObject<THREE.Group | null>; positions: () => THREE.BufferAttribute | null;
}) {
  const { camera, gl } = useThree();
  const send = useMissionCommand();
  const press = useRef<{x:number;y:number}|null>(null);
  useEffect(() => {
    const el = gl.domElement;
    let down = press.current;
    const onDown = (e: PointerEvent) => {
      down = e.isPrimary && e.button===0 ? { x:e.clientX,y:e.clientY } : null;
    };
    const onMove = (e:PointerEvent) => {
      if (down && Math.hypot(e.clientX-down.x,e.clientY-down.y)>4) down=null;
    };
    const onUp = (e: PointerEvent) => {
      if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4) return; // a drag, not a click
      down = null;
      const pos = positions(), entries = mission.current.session?.live?.entries ?? [];
      if (!pos || mission.current.live?.payload.catalogue_version !== mission.current.session?.live?.catalogue_version) return;
      const rect = el.getBoundingClientRect(), off = root.current?.position ?? new THREE.Vector3();
      let best = -1, bestD = e.pointerType === "touch" ? 12 : 7;
      const v = new THREE.Vector3();
      const camE = camera.position.clone().sub(off); // camera in Earth-centred scene coordinates
      const w = new THREE.Vector3();
      for (let i = 0; i < Math.min(entries.length, pos.count); i++) {
        w.set(pos.getX(i), pos.getY(i), pos.getZ(i));
        v.copy(w).add(off).project(camera);
        if (v.z > 1 || v.z < -1 || w.lengthSq() < 1) continue;
        // objects hidden behind the Earth cannot be picked (God's Eye View behaviour)
        const dvec = w.clone().sub(camE), L = dvec.length(); dvec.divideScalar(L);
        const t = -camE.dot(dvec);
        if (t > 0 && t < L && camE.clone().addScaledVector(dvec, t).length() < R_E_UNITS) continue;
        const sx = ((v.x + 1) / 2) * rect.width + rect.left, sy = ((1 - v.y) / 2) * rect.height + rect.top;
        const d = Math.hypot(sx - e.clientX, sy - e.clientY);
        if (d < bestD) { bestD = d; best = i; }
      }
      const live = mission.current.session?.live;
      const pair = live?.inspect?.pairs[0];
      if (pair && (mode !== "global" || pair.miss_km < 50)) {
        const a = new THREE.Vector3(...eciToScene(pair.r_a_tca_km));
        const b = new THREE.Vector3(...eciToScene(pair.r_b_tca_km));
        for (const p of [a,b,a.clone().lerp(b,.5)]) {
          const ray=p.clone().sub(camE), t=-camE.dot(ray)/ray.lengthSq();
          if (p.length()<R_E_UNITS || (t>0 && t<1 && camE.clone().addScaledVector(ray,t).length()<R_E_UNITS)) continue;
          p.add(off).project(camera);
          if (Math.abs(p.z)<=1 && Math.hypot((p.x+1)*rect.width/2+rect.left-e.clientX,
              (1-p.y)*rect.height/2+rect.top-e.clientY)<14) {
            window.dispatchEvent(new CustomEvent("orbis:encounter",{detail:pair}));
            return;
          }
        }
      }
      if (best < 0) {
        if (live?.selected==null && !live?.inspect) return;
        setTracking(false);
        window.dispatchEvent(new CustomEvent("orbis:camera",{detail:"global"}));
        if (live.inspect) void send("LIVE_INSPECT",{norad_ids:[]});
        void send("LIVE_SELECT",{norad_id:null});
        return;
      }
      const nid = entries[best].norad_id;
      if (tracking.pin || e.shiftKey || e.ctrlKey || e.metaKey) { // build a multi-satellite conjunction-inspection set
        const cur = mission.current.session?.live?.inspect?.norad_ids ?? [];
        const sel = mission.current.session?.live?.selected;
        const base = cur.length ? cur : sel != null ? [sel] : [];
        const next = base.includes(nid) ? base.filter((x) => x !== nid) : [...base, nid].slice(-4);
        setTracking(false);
        if (next.length < 2) {
          if (cur.length) void send("LIVE_INSPECT", { norad_ids: [] });
          void send("LIVE_SELECT", { norad_id: next[0] ?? null });
        } else {
          void send("LIVE_INSPECT", { norad_ids: next });
          if (sel == null || !next.includes(sel)) void send("LIVE_SELECT", { norad_id: next[0] });
        }
        window.dispatchEvent(new CustomEvent("orbis:camera", { detail: "global" }));
      } else {
        const again = mission.current.session?.live?.selected === nid;
        if (mission.current.session?.live?.inspect?.norad_ids.length) void send("LIVE_INSPECT", { norad_ids: [] });
        if (!again) void send("LIVE_SELECT", { norad_id: nid });
        window.dispatchEvent(new CustomEvent("orbis:camera", { detail: "global" }));
        setTracking(false);
        if (again) window.dispatchEvent(new Event("orbis:fit"));
      }
    };
    el.addEventListener("pointerdown", onDown);
    el.addEventListener("pointerup", onUp);
    el.addEventListener("pointermove", onMove);
    return () => { press.current=down; el.removeEventListener("pointermove", onMove); el.removeEventListener("pointerdown", onDown); el.removeEventListener("pointerup", onUp); };
  }, [camera, gl, mission, positions, root, send, mode]);
  return null;
}

/** Draw only the inspected forecast separation, never links between current positions. */
export function InspectLayer({ mission, mode }: {
  mission: MutableRefObject<MissionState>; mode: string;
}) {
  const make = (n: number, mat: THREE.LineBasicMaterial) => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(n * 3), 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute("color", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
    const l = new THREE.LineSegments(g, mat); l.frustumCulled = false; return l;
  };
  const tca = useMemo(() => make(4, new THREE.LineBasicMaterial({ vertexColors: true })), []);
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
    const pair = inspect?.pairs[0];
    if (pair && (mode !== "global" || pair.miss_km < 50)) seg(pair.r_a_tca_km,pair.r_b_tca_km,c);
    if (wi?.revised) seg(wi.revised.r_a_tca_km, wi.revised.r_b_tca_km, new THREE.Color("#3ddc84"));
    pos.needsUpdate = col.needsUpdate = true; tca.geometry.setDrawRange(0, k);
    const pts = (t: Vec3[]) => new THREE.BufferGeometry().setFromPoints(t.map((r) => new THREE.Vector3(...eciToScene(r))));
    orig.geometry.dispose(); rev.geometry.dispose();
    orig.geometry = pts(wi?.trajectory_original ?? []); rev.geometry = pts(wi?.trajectory_revised ?? []);
  }, [inspect, wi, tca, orig, rev, mode]);

  return <group><primitive object={tca} /><primitive object={orig} /><primitive object={rev} /></group>;
}
