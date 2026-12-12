import { propagate, type SatRec } from "satellite.js";
import type { Vec3 } from "../types/mission";

export function closingRate(r:Vec3,v:Vec3,p:Vec3,w:Vec3) {
  const d=p.map((x,i)=>x-r[i]);
  return d.reduce((sum,x,i)=>sum+x*(v[i]-w[i]),0)/(Math.hypot(...d)||1);
}

export function closest(distance:(dt:number)=>number) {
  const values=Array.from({length:61},(_,i)=>distance(i*30));
  if (!values.every(Number.isFinite)) return null;
  let seconds=values[60]<values[0]?1800:0, miss=values[seconds/30];
  // Refine each local minimum, including truncated minima at the window boundaries.
  for (let i=0;i<=60;i++) {
    if (values[i]>values[i-1] || values[i]>values[i+1] || (values[i]===values[i-1] && values[i]===values[i+1])) continue;
    let l=Math.max(0,i*30-30), h=Math.min(1800,i*30+30);
    for (let j=0;j<24;j++) {
      const a=l+(h-l)/3,b=h-(h-l)/3;
      if (distance(a)<distance(b)) h=b; else l=a;
    }
    const dt=(l+h)/2,d=distance(dt);
    if (d<miss) {miss=d;seconds=dt;}
  }
  return {seconds,miss,spread:Math.max(...values)-miss};
}

export function forecast(a:SatRec,b:SatRec,unix:number) {
  const result=closest(dt=>{
    const t=new Date((unix+dt)*1000);
    const p=propagate(a,t)?.position,q=propagate(b,t)?.position;
    return p && q ? Math.hypot(p.x-q.x,p.y-q.y,p.z-q.z) : NaN;
  });
  return result && {...result,tca:unix+result.seconds,colocated:result.miss+result.spread<.001,watch:result.miss<50,
    steady:result.miss>=50 && result.spread<1};
}
