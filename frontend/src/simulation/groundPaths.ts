import type { LiveMeta, LiveStatePayload, MissionState, Vec3 } from "../types/mission";
import { colorFor, completeTrack, mapPoint, selection, vector } from "./catalogue";
import { propagate } from "./orbit";

export type XY = [number, number, number?];
export type GroundPath = { id:string; color:string; segments: XY[][] };
export const spin = 7.2921159e-5;

// Split at the date line, extending each side to the edge of the map.
export function splitPath(points: XY[]): XY[][] {
  if (!points.length) return [];
  const parts: XY[][] = [[points[0]]];
  for (let i=1;i<points.length;i++) {
    const [x,y] = points[i], [a,b] = points[i-1];
    if (Math.abs(x-a)>0.5) {
      const edge = a>x ? 1 : 0;
      const dx = x-a + (edge ? 1 : -1);
      const lat = dx === 0 ? b : b + (y-b)*(edge-a)/dx;
      const from=points[i-1][2], to=points[i][2];
      const seam=(side:number):XY=>from==null || to==null ? [side,lat] :
        [side,lat,from+(to-from)*(dx===0 ? 0 : (edge-a)/dx)];
      parts.at(-1)!.push(seam(edge));
      parts.push([seam(1-edge)]);
    }
    parts.at(-1)!.push(points[i]);
  }
  return parts;
}

export function projectOrbit(track:Vec3[], startAngle:number, period:number, epoch?:number) {
  return splitPath(track.map((p,i):XY=>{
    const dt=period*i/Math.max(1,track.length-1);
    const [x,y]=mapPoint(p,startAngle+spin*dt);
    return epoch==null ? [x,y] : [x,y,epoch+dt];
  }));
}

export function livePaths(live:LiveMeta, sample:LiveStatePayload):GroundPath[] {
  if (live.catalogue_version!==sample.catalogue_version) return [];
  return selection(live).flatMap((id,rank)=>{
    const idx = live.entries?.findIndex(e=>e.norad_id===id) ?? -1;
    const e = live.entries?.[idx];
    if (!e || e.class==="debris" || !(e.element_set.mean_motion_rev_day>0)) return [];
    const period = 86400/e.element_set.mean_motion_rev_day;
    const color = colorFor(rank,false);
    const result = (segments: XY[][]) => [{id:String(id),color,segments}];
    if (!live.inspect && live.ground_track && live.ground_track.length>1 && period<=86400) {
      return result(splitPath(live.ground_track.map(([lat,lon])=>[(lon+180)/360,(90-lat)/180])));
    }
    const epoch = Date.parse(live.inspect?.computed_utc ?? "")/1000;
    if (live.inspect?.tracks?.[id]?.length && Number.isFinite(epoch) && period<=86400) {
      return result(projectOrbit(completeTrack(live,sample,idx),sample.gmst_rad+spin*(epoch-sample.unix),period,epoch));
    }
    // A server without a dated forecast can still supply a current state vector.
    const r=vector(sample.r_km,idx), v=vector(sample.v_km_s,idx);
    if (!r || !v) return [];
    const track=Array.from({length:241},(_,i)=>propagate(r,v,i*period/240)[0]);
    return result(projectOrbit(track,sample.gmst_rad,period,sample.unix));
  });
}

export function scenarioPaths(m:MissionState):GroundPath[] {
  const session=m.session;
  if (!session || !m.orientation) return [];
  const gmst=m.orientation.gmst_rad;
  return session.objects_meta.flatMap(e=>{
    const state=m.objects.find(o=>o.object_id===e.object_id);
    const period=e.summary.period_s;
    if (!state || !period) return [];
    const points=Array.from({length:181},(_,i)=>propagate(state.r_km,state.v_km_s,i*period/180)[0]);
    return [{id:e.object_id,color:e.role==="secondary"?"#ff636e":"#c09afc",segments:projectOrbit(points,gmst,period,m.clock?.sim_time)}];
  });
}

// A two-dimensional crossing has no implication for altitude or simultaneous occupancy.
export type Joint = {point:XY; ids:[string,string]; times:[number|undefined,number|undefined]};
function interpolate(a:XY,b:XY,t:number) {
  return a[2]==null || b[2]==null ? undefined : a[2]+(b[2]-a[2])*t;
}
export function joints(paths:GroundPath[]):Joint[] {
  const out:Joint[]=[];
  for (let i=0;i<paths.length;i++) for (let j=i+1;j<paths.length;j++) {
    for (const a of paths[i].segments) for (const b of paths[j].segments) {
      for (let k=1;k<a.length;k++) {
        const [x,y]=a[k-1], dx=a[k][0]-x, dy=a[k][1]-y;
        const minX=Math.min(x,x+dx),maxX=Math.max(x,x+dx);
        for (let l=1;l<b.length;l++) {
          const u=b[l-1][0], end=b[l][0];
          if (Math.max(u,end)<minX || Math.min(u,end)>maxX) continue;
          const v=b[l-1][1], ex=end-u,ey=b[l][1]-v;
          const det=dx*ey-dy*ex;
          if (Math.abs(det)<1e-14) continue;
          const t=((u-x)*ey-(v-y)*ex)/det, s=((u-x)*dy-(v-y)*dx)/det;
          if (t<0 || t>1 || s<0 || s>1) continue;
          const px=x+t*dx,py=y+t*dy;
          if (!out.some(({point:[a,b],ids})=>ids[0]===paths[i].id && ids[1]===paths[j].id &&
              Math.hypot(2*(a-px),b-py)<1e-6)) {
            out.push({point:[px,py],ids:[paths[i].id,paths[j].id],
              times:[interpolate(a[k-1],a[k],t),interpolate(b[l-1],b[l],s)]});
          }
        }
      }
    }
  }
  return out;
}

export const crossings=(paths:GroundPath[])=>joints(paths).map(j=>j.point);

export function countdown(seconds:number) {
  const n=Math.round(Math.abs(seconds));
  if (!n) return "now";
  const units=[Math.floor(n/86400),Math.floor(n/3600)%24,Math.floor(n/60)%60,n%60];
  const time=units.map((v,i)=>v ? v+["d","h","m","s"][i] : "").filter(Boolean).slice(0,2).join(" ");
  return seconds<0 ? time+" ago" : "in "+time;
}

export function initialCatalogue(live:LiveMeta): LiveMeta {
  return {...live,selected:null,selected_entry:null,track:[],ground_track:[],inspect:null,
    whatif:null,screening:null,passes:undefined};
}
