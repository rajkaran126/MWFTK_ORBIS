import {useMemo} from "react";
import {GroundMap} from "./GroundMap";
import {colorFor,mapPoint,vector} from "../../simulation/catalogue";
import {arcs} from "../../simulation/contextOrbit";
import {livePaths,type XY,type Joint} from "../../simulation/groundPaths";
import {regime,eclipse,footprint,earthKm} from "../../simulation/orbitalRegime";
import type {LiveMeta,LiveStatePayload,LiveEntry,Vec3} from "../../types/mission";

const wrap=(x:number)=>x-Math.round(x);
const coords=(points:XY[])=>points.map(([x,y])=>x.toFixed(3)+","+y.toFixed(3)).join(" ");
function Night({sun,angle}:{sun:Vec3;angle:number}) {
  const [x,y]=mapPoint(sun,angle),dec=(.5-y)*Math.PI, edge=dec>0?180:0;
  const curve=Array.from({length:181},(_,i):XY=>{
    const latitude=Math.atan(-Math.cos((i/180-x)*Math.PI*2)/(Math.tan(dec)||1e-9));
    return [2*i,90-latitude*180/Math.PI];
  });
  return <polygon points={"0,"+edge+" "+coords(curve)+" 360,"+edge} fill="#000514" opacity=".56"/>;
}

function Drift({points,centre}:{points:XY[];centre:number}) {
  if (!points.length) return null;
  const xy=points.map(([x,y])=>[wrap(x-centre)*360,(.5-y)*180]);
  const xs=xy.map(p=>p[0]),ys=xy.map(p=>p[1]);
  const w=Math.max(.05,...xs.map(Math.abs)),h=Math.max(.05,...ys.map(Math.abs));
  return <div className="ctx-drift">
    <svg viewBox="0 0 110 66" aria-label="24 hour longitude and latitude drift">
      <path d="M0 33H110 M55 0V66" stroke="#537081" strokeDasharray="3 3"/>
      <rect x={55-2.5/w} y={33-1.4/h} width={5/w} height={2.8/h} fill="#5deaff0f" stroke="#65e5fa"/>
      <polyline points={coords(xy.map(([x,y])=>[55+50*x/w,33-28*y/h]))} stroke="#ffca56" strokeWidth="1.6" fill="none"/>
      <circle cx={55+50*xs[0]/w} cy={33-28*ys[0]/h} r="3" fill="white"/>
    </svg>
    <small>24 h drift<br/>Lon ±{w.toFixed(3)}°<br/>Lat ±{h.toFixed(3)}°<br/>Box ±0.05° ref.</small>
  </div>;
}

// Position dilution of precision for visible navigation satellites at the subsatellite point.
// Solve the normal matrix with pivoting, using a 10 degree elevation mask.
export function pdop(sample:LiveStatePayload,entries:LiveEntry[],r:Vec3) {
  const up=r.map(x=>x/Math.hypot(...r));
  const a=Array.from({length:4},(_,i)=>Array.from({length:8},(_,j):number=>Number(j===i+4)));
  let count=0;
  entries.forEach((entry,i)=>{
    if(entry.class!=="nav") return;
    const p=vector(sample.r_km,i);
    if(!p) return;
    const d=p.map((x,j)=>x-up[j]*earthKm),len=Math.hypot(...d);
    if(!len || d.reduce((s,x,j)=>s+x*up[j],0)/len<Math.sin(Math.PI/18)) return;
    count++;
    const row=[...d.map(x=>x/len),1];
    row.forEach((x,j)=>row.forEach((y,k)=>a[j][k]+=x*y));
  });
  if(count<4) return;
  for(let k=0;k<4;k++){
    for(let i=k+1;i<4;i++) if(Math.abs(a[i][k])>Math.abs(a[k][k])) [a[k],a[i]]=[a[i],a[k]];
    if(Math.abs(a[k][k])<1e-9) return;
    a[k]=a[k].map(x=>x/a[k][k]);
    for(let i=0;i<4;i++) if(i!==k) a[i]=a[i].map((x,j)=>x-a[k][j]*a[i][k]);
  }
  return Math.sqrt(a[0][4]+a[1][5]+a[2][6]);
}

export function AdaptiveMap({live,sample,ids,entry,index,onPick,ona,setOna,revision}:{
  live?:LiveMeta;sample?:LiveStatePayload;ids:number[];entry?:LiveEntry;index:Map<number,number>;
  onPick:(hit:Joint)=>void;ona:number;setOna:(angle:number)=>void;revision:number;
}) {
  const entries=live?.entries ?? [];
  const kind=entry && regime(entry.element_set);
  const now=sample?.unix ?? 0;
  const tracks=useMemo(()=>ids.map(id=> {
    const e=entries[index.get(id) ?? -1];
    return e && arcs(e,now);
  }),[ids.join(","),entries,index,now,revision]);
  const paths=useMemo(()=>{
    if(!live || !sample) return [];
    const fallback=tracks.some(t=>!t)?livePaths(live,sample):[];
    return ids.flatMap((id,i)=>{
      const t=tracks[i];
      return t?[{id:String(id),color:colorFor(i,false),segments:t.future}]:fallback.filter(p=>p.id===String(id));
    });
  },[tracks,live,sample]);
  const i=entry ? index.get(entry.norad_id) ?? -1 : -1;
  const r=sample && vector(sample.r_km,i), v=sample && vector(sample.v_km_s,i);
  const gm=sample?.gmst_rad ?? 0;
  const loc=r && mapPoint(r,gm);
  const payload=entry && entry.class!=="debris";
  const regional=!!(payload && loc && kind==="GEO" && ids.length===1);
  const centre=(regional ? tracks[0]?.future[0][0][0] : undefined) ?? loc?.[0] ?? .5, scale=regional?2:1;
  const project=([x,y]:number[]):XY=>[regional?180+720*wrap(x-centre):360*x,90+180*(y-.5)*scale];
  const ring=(points:Vec3[])=>{
    let last=centre;
    return points.map(p=>{
      const [x,y]=mapPoint(p,gm);
      last+=wrap(x-last);
      return [(regional?180-720*centre:0)+last*360*scale,90+180*(y-.5)*scale] as XY;
    });
  };
  const beam=r && v && payload && kind ? ring(footprint(r,v,kind,kind==="LEO"?ona:0)) : [];
  const dop=kind==="MEO" && r && sample ? pdop(sample,entries,r) : undefined;
  const active=tracks[ids.indexOf(entry?.norad_id ?? -1)];
  return <>
    {kind && r && sample && <div className="ctx-regime"><b>{kind}</b>
      <small>{eclipse(r,sample.sun_eci)?"Umbra (eclipse)":"Sunlight"}</small>
      <small>{!payload?"Debris":!active?"Track preview":kind==="MEO"?"12 h · SGP4":kind==="GEO"?"24 h · SGP4":"1 orbit · SGP4"}</small>
    </div>}
    <div className={"ctx-map"+(regional?" ctx-region":"")}>
      <svg className="ctx-coverage" viewBox="0 0 360 180">
        {regional ? [-1,0,1].map(n=><image key={n} href="/assets/earth/day.jpg" x={180+720*(n-centre)} y="-90" width="720" height="360" opacity=".52" style={{filter:"grayscale(1)"}}/>) :
          sample && <Night sun={sample.sun_eci} angle={gm}/>}
        {!!beam.length && [-1,0,1].map(n=><polygon key={n} points={coords(beam)} transform={"translate("+n*360*scale+" 0)"} fill="#ffd35b28" stroke="#ffc554" strokeDasharray="4 3" strokeWidth="1.6"/>)}
        {!regional && tracks.map((track,j)=>track?.past.map((part,k)=><polyline key={j+"-"+k} points={coords(part.map(([x,y])=>[360*x,180*y]))}
          fill="none" stroke={colorFor(j,false)} opacity=".68" strokeDasharray="4 4" strokeWidth="1.6"/>))}
      </svg>
      {!regional && <GroundMap paths={paths} onPick={onPick}/>}
      {ids.map((id,j)=>{
        const idx=index.get(id) ?? -1, e=entries[idx],pos=sample && vector(sample.r_km,idx);
        if(!pos || !e) return null;
        const start=tracks[j]?.future[0][0];
        const [x,y]=project(start?[start[0],start[1]]:mapPoint(pos,gm));
        return <i key={id} title={e.name} style={{left:x/3.6+"%",top:y/1.8+"%",color:colorFor(j,e.class==="debris")}}/>;
      })}
      <span>{loc?((.5-loc[1])*180).toFixed(2)+"° · "+((loc[0]-.5)*360).toFixed(2)+"°":"Earth"}</span>
    </div>
    {paths.length>1 && <small className="ctx-cross">● Ground-track crossings · 2D</small>}
    {payload && kind==="LEO" && <>
      <small>{active?"Dashed past · Solid forecast":"Orbit preview"} · Est. swath</small>
      <label className="ctx-ona">ONA {ona}°<input type="range" aria-label="Off-nadir angle" min="0" max="30" value={ona} onChange={e=>setOna(+e.target.value)}/></label>
    </>}
    {payload && kind==="MEO" && <small>Est. coverage · PDOP {dop?.toFixed(2) ?? "unavailable"} · Nav sample</small>}
    {payload && kind==="GEO" && <>
      <small>Estimated beam · 5° half-angle</small>
      {active && <Drift points={active.future.flat()} centre={active.future[0][0][0]}/>}
    </>}
  </>;
}
