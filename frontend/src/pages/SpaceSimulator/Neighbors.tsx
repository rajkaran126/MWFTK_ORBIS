import {useMemo,useState} from "react";
import {vector,nearby} from "../../simulation/catalogue";
import {countdown} from "../../simulation/groundPaths";
import {record} from "../../simulation/contextOrbit";
import {closingRate,forecast} from "../../simulation/conjunctionMath";
import type {LiveEntry,LiveStatePayload} from "../../types/mission";

type Neighbors=ReturnType<typeof nearby>;
export function Neighbors({inside,beyond,entry,limit,index,sample,select,revision}:{
  inside:Neighbors;beyond:Neighbors;entry:LiveEntry;limit:number;index:Map<number,number>;
  sample:LiveStatePayload;select:(id:number)=>void;revision:number;
}) {
  const [show,setShow]=useState(false);
  const unix=sample.unix, id=entry.norad_id;
  const key=inside.map(row=>row.entry.norad_id).sort().join(",");
  const predictions=useMemo(()=>{
    const a=record(entry);
    return new Map(inside.map(({entry:e})=>{
      const b=record(e);
      return [e.norad_id,a && b ? forecast(a,b,unix) : null] as const;
    }));
  },[id,key,revision,Math.floor(unix/5),entry]);
  const i=index.get(id) ?? -1;
  const r=vector(sample.r_km,i),v=vector(sample.v_km_s,i);
  const rows=inside.map(row=>{
    const j=index.get(row.entry.norad_id) ?? -1;
    const p=vector(sample.r_km,j),w=vector(sample.v_km_s,j);
    const rate=r && v && p && w ? closingRate(r,v,p,w) : null;
    const f=predictions.get(row.entry.norad_id);
    const watch=!f?.colocated && (f?.watch || row.distance<50);
    const steady=!watch && f?.steady && rate!=null && Math.abs(rate)<.002;
    return {...row,rate,f,watch,steady};
  }).sort((a,b)=>Number(!!b.watch)-Number(!!a.watch) || (a.f?.miss??Infinity)-(b.f?.miss??Infinity) || a.distance-b.distance);
  const hidden=rows.filter(row=>row.steady).length;
  return <>
    <h4>Near {entry.name} · {rows.length}</h4>
    <small>SGP4 · 30 min · + closing / − opening</small>
    {!!hidden && <button onClick={()=>setShow(!show)}>{show?"Hide":"Show"} steady neighbours · {hidden}</button>}
    {rows.filter(row=>show || !row.steady).map(({entry:e,distance,rate,f,watch})=>
      <button key={e.norad_id} className={"ctx-near ctx-rate"+(watch?Math.min(f?.miss??Infinity,distance)<10?" urgent":" watch":"")} onClick={()=>select(e.norad_id)}>
        <span>{e.name} · {distance.toFixed(2)} km</span>
        {f?.colocated && <b>CO-LOCATED · SHARED TRACK</b>}
        {watch && <b>CONJUNCTION WATCH</b>}
        <span>{rate==null?"—":(rate>0?"+":"")+rate.toFixed(3)+" km/s"} · TCA {f?.colocated?"shared track":f?countdown(Math.max(0,f.tca-unix)):"unavailable"}</span>
        {f && <small>{f.miss.toFixed(3)} km minimum{f.seconds===1800?" · window end":""}</small>}
      </button>)}
    {!!beyond.length && <small>Beyond {limit} km</small>}
    {beyond.map(({entry:e,distance})=><button key={e.norad_id} className="ctx-near" onClick={()=>select(e.norad_id)}>
      <span>{e.name}</span><b>{distance.toFixed(1)} km</b>
    </button>)}
  </>;
}
