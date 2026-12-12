import { useMemo } from "react";
import { joints, type Joint, type GroundPath } from "../../simulation/groundPaths";

export function GroundMap({paths,onPick}:{paths:GroundPath[];onPick:(joint:Joint)=>void}) {
  const hits = useMemo(()=>joints(paths),[paths]);
  return <svg viewBox="0 0 360 180" className="ground-paths" aria-label="Ground tracks and projected crossings">
    {paths.map(path=><g key={path.id} stroke={path.color} fill="none" strokeLinejoin="round" strokeLinecap="round">
      {path.segments.length>0 && [path.segments[0][0],path.segments.at(-1)!.at(-1)!].map(([x,y],i)=>
        <circle key={i} cx={x*360} cy={y*180} r="2.7" strokeWidth="1.4" fill={i?"#091520":path.color}>
          <title>{i?"End of one orbit":"Start of one orbit"}</title>
        </circle>)}
      {path.segments.map((part,i)=>{
        const coords=part.map(([x,y])=>(x*360).toFixed(2)+","+(y*180).toFixed(2)).join(" ");
        return <g key={i}>
          <polyline points={coords} stroke="#050b14" strokeWidth="3.6" opacity=".65"/>
          <polyline points={coords} strokeWidth="1.8"/>
        </g>;
      })}
    </g>)}
    {hits.map((hit,i)=>{
      const [x,y]=hit.point;
      return <g key={i} role="button" tabIndex={0} className="ctx-hit"
        aria-label={"Inspect crossing "+(i+1)+" · "+hit.ids.join(" / ")}
        onClick={()=>onPick(hit)} onKeyDown={e=>{if(e.key==="Enter" || e.key===" "){e.preventDefault();onPick(hit);}}} transform={"translate("+x*360+" "+y*180+")"}>
      <circle r="10" fill="transparent"/>
      <circle r="7" fill="#ff183b" opacity=".23"/>
      <circle r="3.6" fill="#ff2037" stroke="#ffe7de" strokeWidth="1"/>
      <title>Ground-track crossing · separate from the predicted closest approach</title>
    </g>;})}
  </svg>;
}
