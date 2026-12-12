import {vector} from "./catalogue";
import {eclipse,regime} from "./orbitalRegime";
import type {LiveMeta,LiveStatePayload} from "../types/mission";

export function patrolStops(live:LiveMeta,sample:LiveStatePayload) {
  const priority=new Map<number,number>();
  const watch=(id:number,km:number)=>priority.set(id,Math.min(priority.get(id)??Infinity,km));
  for(const p of live.inspect?.pairs ?? []) if(p.miss_km<50) {
    watch(p.a,p.miss_km);watch(p.b,p.miss_km);
  }
  for(const p of live.screening?.events ?? []) if(p.miss_km<50) {
    watch(p.norad_id,p.miss_km);watch(live.screening!.selected,p.miss_km);
  }
  const rows=(live.entries??[]).flatMap((e,i)=>{
    const r=vector(sample.r_km,i),v=vector(sample.v_km_s,i);
    if (!r || !v || e.class==="debris") return [];
    const speed=Math.hypot(...v), shadow=eclipse(r,sample.sun_eci);
    const miss=priority.get(e.norad_id);
    const kind=regime(e.element_set);
    const radial=Math.abs(r.reduce((sum,x,j)=>sum+x*v[j],0)/Math.hypot(...r));
    return [{id:e.norad_id,group:kind+"-"+e.class+"-"+shadow,kind,name:e.name,
      score:miss!=null?1000-miss:radial*4+speed+(shadow?2:0),
      reason:miss!=null?"Watch · "+miss.toFixed(2)+" km":(shadow?"Eclipse":"Sunlight")+" · "+speed.toFixed(2)+" km/s"}];
  }).sort((a,b)=>b.score-a.score);
  const seen=new Set<string>();
  const tour=rows.filter(x=>{
    if(seen.has(x.group) && x.score<900) return false;
    seen.add(x.group);return true;
  });
  return (tour.length<2?rows:tour).slice(0,16);
}

export function writeTarget(id?:number) {
  const hash=new URLSearchParams(location.hash.slice(1));
  if(id!=null) hash.set("lo","s.t."+id);
  else if(hash.get("lo")?.startsWith("s.t.")) hash.delete("lo");
  else return;
  window.history.replaceState(window.history.state,"",location.pathname+location.search+(hash.size?"#"+hash:""));
}
