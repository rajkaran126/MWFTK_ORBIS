import { useEffect, useMemo, useRef, useState, type MutableRefObject } from "react";
import { useFrame } from "@react-three/fiber";
import { Line } from "@react-three/drei";
import * as THREE from "three";
import { eciToScene } from "../simulation/orbit";
import { liveObjectState } from "./LiveLayer";
import type { LiveMeta, MissionState, Vec3 } from "../types/mission";

import { classColor, colorFor, completeTrack, selection } from "../simulation/catalogue";
const earthRadius = 6.378137;

// Far from Earth (MMS: ~170,000 km) a 32-bit vertex only resolves ~15 m, so paths drawn in Earth-centred coordinates
// miss a metre-sized model. Vertices are stored relative to an anchor kept within REANCHOR of the camera focus instead.
const REANCHOR = 0.5; // scene units (500 km)

export function InspectionPaths({ mission, index, mode, root }: {
  mission: MutableRefObject<MissionState>; index: Map<number, number>; mode: string; root: MutableRefObject<THREE.Group | null>;
}) {
  const [anchor, setAnchor] = useState<Vec3>([0, 0, 0]);
  useFrame(() => {
    const r = root.current?.position; // floating origin = -focus
    if (r && Math.hypot(r.x + anchor[0], r.y + anchor[1], r.z + anchor[2]) > REANCHOR) setAnchor([-r.x, -r.y, -r.z]);
  });
  const rel = (p: Vec3): Vec3 => [p[0] - anchor[0], p[1] - anchor[1], p[2] - anchor[2]];
  const live = mission.current.session?.live;
  const ready = mission.current.live?.payload.catalogue_version;
  const paths = useMemo(() => selection(live).map((id,i) => {
    const idx = index.get(id) ?? -1;
    const debris = live?.entries?.[idx]?.class === "debris";
    const track = live ? completeTrack(live,mission.current.live?.payload,idx) : [];
    const pair = live?.inspect?.pairs[0];
    const arc = pair?.a === id ? pair.arc_a : pair?.b === id ? pair.arc_b : undefined;
    // one object: its legend colour; 2-4 compared objects keep distinct colours so the paths can be told apart
    const color = live?.inspect?.norad_ids.length ? colorFor(i,debris) : classColor(live,live?.entries?.[idx]?.class);
    return { id, color, pts:track.map(p => rel(eciToScene(p))), arc:arc?.map(p => rel(eciToScene(p))) };
  }),[live, index, ready, mission, anchor]); // eslint-disable-line react-hooks/exhaustive-deps
  return <group position={anchor}>{paths.map(({id,color,pts,arc}) => <group key={id}>
    {pts.length>1 && <>
      <Line points={pts} color={color} transparent opacity={0.31} lineWidth={1.3}
        depthTest={false} depthWrite={false} renderOrder={1} />
      <Line points={pts} color={color} transparent opacity={0.96} lineWidth={1.8}
        depthWrite={false} renderOrder={2} />
    </>}
    {mode==="conjunction" && arc && arc.length>1 &&
      <Line points={arc} color={color} lineWidth={3} depthWrite={false} />}
  </group>)}</group>;
}

// Labels share one screen-space canvas. Only a bounded number of names are drawn.
export function CatalogueOverlay({ layer, root, mission, points, index, mode }: {
  layer: MutableRefObject<HTMLDivElement | null>; root: MutableRefObject<THREE.Group | null>;
  mission: MutableRefObject<MissionState>; points: THREE.Points; index: Map<number, number>; mode: string;
}) {
  const canvas = useMemo(() => document.createElement("canvas"), []);
  const last = useRef(-Infinity);
  const target=useRef<number[] | null>(null);
  useEffect(()=>{
    const aim=(event:Event)=>{ target.current=(event as CustomEvent).detail; };
    window.addEventListener("orbis:ground",aim);
    return ()=>window.removeEventListener("orbis:ground",aim);
  },[]);
  useEffect(() => {
    canvas.style.cssText = "display:block;width:100%;height:100%;pointer-events:none";
    layer.current?.appendChild(canvas);
    return () => canvas.remove();
  }, [canvas, layer]);
  const [eye, ray, ndc, point] = useMemo(() => Array.from({ length: 4 }, () => new THREE.Vector3()), []);
  useFrame(({ camera, size, gl }) => {
    const now = performance.now();
    if (now - last.current < 32) return;
    last.current = now;
    const ctx = canvas.getContext("2d");
    if (!ctx || !root.current) return;
    const { width: w, height: h } = size, dpr = gl.getPixelRatio();
    if (canvas.width !== Math.round(w*dpr) || canvas.height !== Math.round(h*dpr)) {
      canvas.width = Math.round(w*dpr);
      canvas.height = Math.round(h*dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const m = mission.current, live = m.session?.live, sample = m.live?.payload;
    if (!live?.entries || !sample || live.catalogue_version !== sample.catalogue_version) return;
    const off = root.current.position;
    eye.copy(camera.position).sub(off);
    camera.updateMatrixWorld();
    const pos = points.geometry.getAttribute("position");
    const count = Math.min(points.geometry.drawRange.count, live.entries.length, pos.count);
    const used: number[][] = [];
    const project = (p: THREE.Vector3) => {
      ray.subVectors(p, eye);
      const t = -eye.dot(ray) / ray.lengthSq();
      if (t > 0 && t < 1 && ndc.copy(eye).addScaledVector(ray, t).lengthSq() < earthRadius ** 2) return false;
      ndc.copy(p).add(off).project(camera);
      if (Math.abs(ndc.x) > 1 || Math.abs(ndc.y) > 1 || Math.abs(ndc.z) > 1) return false;
      ndc.set((1+ndc.x)*w/2, (1-ndc.y)*h/2, 0);
      return true;
    };
    const tag = (label: string, color: string, radius: number, priority: boolean, debris = false) => {
      const x = ndc.x, y = ndc.y;
      ctx.font = priority ? "bold 11px Consolas, monospace" : "10px Consolas, monospace";
      const width = ctx.measureText(label).width + 10;
      const left = Math.min(w-width-3, Math.max(3, x-width/2));
      let top = y-radius-21;
      const overlaps = () => used.some(([a,b,c]) => left < c+5 && left+width+5 > a && Math.abs(top-b)<21);
      if (top < 2 || overlaps()) top = y+radius+5;
      if (!priority && (top+17 > h || overlaps())) return;
      used.push([left,top,left+width]);
      if (priority) used.push([x-radius,y,x+radius]);
      ctx.fillStyle = debris ? "#55121cba" : priority ? "#05121def" : "#100e22c4";
      ctx.fillRect(left,top,width,16);
      ctx.fillStyle = ctx.strokeStyle = color;
      if (debris) {
        ctx.strokeStyle = "#991b2c";
        ctx.strokeRect(left,top,width,16);
        ctx.lineWidth = 2;
      }
      ctx.fillText(label,left+5,top+12);
      ctx.beginPath();
      if (priority) ctx.arc(x,y,radius,0,Math.PI*2);
      else for (const dx of [-1,1]) for (const dy of [-1,1]) {
        ctx.moveTo(x+dx*3,y+dy*6); ctx.lineTo(x+dx*6,y+dy*6); ctx.lineTo(x+dx*6,y+dy*3);
      }
      if (debris) { ctx.fillStyle = "#f52d4525"; ctx.fill(); }
      ctx.stroke(); ctx.lineWidth = 1;
    };
    if (target.current && mode==="global") {
      const [x,y]=target.current, lon=(x-.5)*2*Math.PI+sample.gmst_rad, lat=(.5-y)*Math.PI;
      if (project(point.set(Math.cos(lat)*Math.cos(lon), Math.sin(lat), -Math.cos(lat)*Math.sin(lon)).multiplyScalar(earthRadius+.025))) {
        ctx.beginPath(); ctx.arc(ndc.x,ndc.y,5,0,2*Math.PI);
        ctx.fillStyle="#ff2037"; ctx.fill(); ctx.strokeStyle="#fff"; ctx.stroke();
      }
    }
    const ins = live.inspect;
    const pair = ins?.pairs[0];
    if (pair && (mode !== "global" || pair.miss_km < 50)) {
      const color = pair.miss_km < 10 ? "#ff766b" : pair.miss_km < 50 ? "#ffb654" : "#ffd6f4";
      const stamp = pair.tca_utc.slice(0,19).replace("T"," ")+" UTC";
      const label = "TCA · "+stamp+" · "+pair.miss_km.toFixed(3)+" km";
      point.set(...eciToScene(pair.r_a_tca_km)).lerp(ray.set(...eciToScene(pair.r_b_tca_km)),0.5);
      if (point.length() > earthRadius && project(point)) {
        if (pair.miss_km < 50) tag(label,color,13,true);
        else if (mode === "conjunction") tag(label,color,6,true);
      }
      {
        for (const [id,r] of [[pair.a,pair.r_a_tca_km],[pair.b,pair.r_b_tca_km]] as [number,Vec3][]) {
          if (project(point.set(...eciToScene(r)))) {
            ctx.beginPath(); ctx.arc(ndc.x,ndc.y,4,0,Math.PI*2);
            ctx.fillStyle = colorFor(ins!.norad_ids.indexOf(id),live.entries[index.get(id) ?? -1]?.class === "debris");
            ctx.fill();
            ctx.strokeStyle = "#ffffff";
            ctx.beginPath(); ctx.arc(ndc.x,ndc.y,7,0,Math.PI*2); ctx.stroke();
          }
        }
      }
    }
    const ids = selection(live);
    const draw = (i: number, rank: number) => {
      const entry = live.entries![i];
      if (!entry || i >= count || (rank < 0 && ids.includes(entry.norad_id))) return;
      const st = rank >= 0 ? liveObjectState(m, i) : null; // selected: full precision, same instant as its model
      if (st) point.set(...eciToScene(st.r)); else point.fromBufferAttribute(pos,i);
      if (point.lengthSq() < 1 || !project(point)) return;
      if (rank < 0 && used.some(([a,b,c]) => ndc.x > a-38 && ndc.x < c+38 && Math.abs(ndc.y-b)<90)) return;
      const selected = entry.norad_id === live.selected;
      const est = sample.selected;
      const alt = selected && est?.norad_id === entry.norad_id ? " · "+Math.round(est.altitude_km)+" km" : "";
      const debris = entry.class === "debris" && rank >= 0;
      tag(entry.name+alt,rank >= 0 && !live.inspect?.norad_ids.length ? classColor(live,entry.class) : colorFor(rank,debris),rank < 0 ? 6 : debris ? 13 : selected ? 46 : 39,rank >= 0,debris);
    };
    ids.forEach((id,i) => draw(index.get(id) ?? -1,i));
    const limit = Math.min(24, Math.ceil(w*h/56000)) + used.length;
    for (let i=0; i<count && used.length<limit; i++) draw(i,-1);
  });
  return null;
}
