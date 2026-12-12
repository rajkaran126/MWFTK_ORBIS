import { json2satrec,twoline2satrec,propagate,gstime,eciToGeodetic,type SatRec } from "satellite.js";
import { useEffect,useState } from "react";
import type { LiveEntry } from "../types/mission";
import { splitPath,type XY } from "./groundPaths";
import { regime } from "./orbitalRegime";

const cache=new Map<string,SatRec>();
const key=(e:LiveEntry)=>e.norad_id+"@"+e.element_set.version;
export function useElements(entries:LiveEntry[]) {
  const [revision,notify]=useState(0);
  const signature=entries.map(key).sort().join(",");
  useEffect(()=>{
    const abort=new AbortController();
    const queue=entries.filter(e=>!cache.has(key(e)));
    async function load() {
      while(queue.length && !abort.signal.aborted) {
        const entry=queue.shift()!;
        try {
          const res=await fetch("/api/live/objects/"+entry.norad_id,{signal:abort.signal});
          if (!res.ok) continue;
          const {entry:source,elements}=await res.json();
          if (key(source)!==key(entry)) continue;
          const sat=elements.line1 ? twoline2satrec(elements.line1,elements.line2) : json2satrec(elements);
          if (!sat.error && Number.isFinite(sat.no)) {
            if(cache.size>=1024) cache.delete(cache.keys().next().value!);
            cache.set(key(entry),sat);
            if (!abort.signal.aborted) notify(x=>x+1);
          }
        } catch { /* Missing element sets remain explicitly unforecast. */ }
      }
    }
    for (let i=0;i<3;i++) void load();
    return ()=>abort.abort();
  },[signature]);
  return revision;
}
export const record=(entry?:LiveEntry)=>entry && cache.get(key(entry));
export function arcs(entry:LiveEntry,now:number) {
  const sat=record(entry);
  if (!sat || entry.class==="debris") return;
  const kind=regime(entry.element_set);
  const duration=kind==="GEO"?86400:kind==="MEO"?43200:86400/entry.element_set.mean_motion_rev_day;
  const samples=(span:number,n:number)=>{
    const points:XY[]=[];
    for(let i=0;i<=n;i++) {
      const t=now+span*i/n, date=new Date(t*1000);
      const p=propagate(sat,date)?.position;
      if (!p) return [];
      const {longitude,latitude}=eciToGeodetic(p,gstime(date));
      if (!Number.isFinite(latitude+longitude)) return [];
      points.push([.5+longitude/(2*Math.PI),.5-latitude/Math.PI,t]);
    }
    return splitPath(points);
  };
  const future=samples(duration,360);
  return future.length ? {future,past:kind==="LEO"?samples(-duration*.45,150):[]} : undefined;
}
