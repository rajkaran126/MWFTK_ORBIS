import {AdaptiveMap} from "./AdaptiveMap";
import {Neighbors} from "./Neighbors";
import {CloseApproaches, FuelUsed, place} from "./CloseApproaches";
import {useElements} from "../../simulation/contextOrbit";
import {regime} from "../../simulation/orbitalRegime";
import {patrolStops,writeTarget} from "../../simulation/patrol";
import { GroundMap } from "./GroundMap";
import { scenarioPaths, countdown, type Joint } from "../../simulation/groundPaths";
import { useEffect, useMemo, useState, useRef } from "react";
import { useMission, useMissionCommand } from "../../providers/MissionProvider";
import { setTracking, tracking } from "../../rendering/tracking";
import { colorFor, mapPoint, nearby, selection, vector } from "../../simulation/catalogue";
import type { InspectPair } from "../../types/mission";
import "./context.css";

function aimAt(hit:Joint) {
  setTracking(false);
  window.dispatchEvent(new CustomEvent("orbis:camera",{detail:"global"}));
  window.dispatchEvent(new CustomEvent("orbis:ground",{detail:hit.point}));
}
function Encounter({hit,now,names,close,pair,inspect,scenario}:{
  hit?:Joint; now:number; names:Map<string,string>; close:()=>void;
  pair?:InspectPair; inspect?:()=>void; scenario?:{tca_s:number;miss_km:number};
}) {
  const tca=pair ? Date.parse(pair.tca_utc)/1000 : scenario?.tca_s;
  const miss=pair?.miss_km ?? scenario?.miss_km;
  return <section className="ctx-encounter" role="dialog" aria-label="Encounter details">
    <div className="ctx-row"><b>{hit?"Ground crossing":"Closest approach"}</b><button aria-label="Close details" onClick={close}>×</button></div>
    {hit && <>
      <small>{((.5-hit.point[1])*180).toFixed(2)}° · {((hit.point[0]-.5)*360).toFixed(2)}°</small>
      {hit.ids.map((id,i)=>{
        const t=hit.times[i];
        return <p key={id}>{names.get(id) ?? id}<br/><strong>{t==null?"ETA unavailable":"≈ "+countdown(t-now)}</strong>
          {t!=null && !scenario && <> · {new Date(t*1000).toISOString().slice(11,19)} UTC</>}</p>;
      })}
      <small>Projected passes · altitude may differ</small>
    </>}
    {!hit && pair && <p>{pair.name_a} / {pair.name_b}</p>}
    {tca!=null && miss!=null ? <>
      <p>Closest approach · {countdown(tca-now)}<br/>
        {pair && <>{pair.tca_utc.slice(5,19).replace("T"," ")} UTC<br/></>}
        <strong>{miss.toFixed(3)} km</strong> predicted separation</p>
      <p>{miss===0?"Possible overlap at forecast precision":"Predicted centres remain separated"}. Collision probability unavailable.</p>
      {hit && inspect && <button onClick={inspect}>View closest approach ↗</button>}
    </> : <p>No pair forecast · collision risk unknown</p>}
  </section>;
}

function Trend({label,values,unit}: {label:string; values:number[]; unit:string}) {
  if (!values.length) return null;
  const lo = Math.min(...values), hi = Math.max(...values), span = Math.max(hi-lo,0.02);
  const pts = values.map((v,i) => [100*i/Math.max(1,values.length-1),18-16*(v-(lo+hi)/2)/span]);
  const end = pts[pts.length-1], delta = values[values.length-1]-values[0];
  return <div className="ctx-stat">
    <div><small>{label}</small><strong>{values[values.length-1].toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2})} {unit}</strong></div>
    <svg viewBox="0 0 100 36" preserveAspectRatio="none" aria-hidden>
      <path d="M0 18H100" stroke="#ffffff25" strokeWidth=".5"/>
      <polyline points={pts.map(p=>p.join(",")).join(" ")} stroke="currentColor" strokeWidth="1.7" fill="none" vectorEffect="non-scaling-stroke"/>
      <ellipse cx={end[0]} cy={end[1]} rx="1.1" ry="3" fill="currentColor"/>
    </svg>
    <div><small>Up to 3 min</small><small>Δ {delta>0?"+":""}{delta.toFixed(3)} {unit}</small></div>
  </div>;
}


type History = Record<number,{t:number; alt:number; speed:number}[]>;

export function ContextPanel({inspectPair,viewed}: {viewed?:InspectPair; inspectPair:(pair:InspectPair)=>void}) {
  const m = useMission(), send = useMissionCommand();
  const live = m.session?.live;
  const entries = live?.entries ?? [];
  const sample = m.live?.payload.catalogue_version === live?.catalogue_version ? m.live?.payload : undefined;
  const ids = selection(live), key = ids.join(",");
  const index = useMemo(()=>new Map(entries.map((e,i)=>[e.norad_id,i])),[entries]);
  const active = ids.find(id=>id===live?.selected) ?? ids[0];
  const entry = entries[index.get(active) ?? -1];
  const [search,setSearch] = useState(false), [query,setQuery] = useState("");
  const [expanded,setExpanded] = useState(false), [collapsed,setCollapsed] = useState(false);
  const [following,setFollowing] = useState(tracking.on);
  const [pin,setPin] = useState(false), [radius,setRadius] = useState(3);
  const kind=entry && regime(entry.element_set);
  const radii=kind==="LEO" ? [25,50,100,250,500,1000] : [100,250,750,1500,2500,5000];
  const [ona,setOna]=useState(0);
  useEffect(()=>{setRadius(3);setOna(0);},[active,kind]);
  useEffect(()=>{
    window.dispatchEvent(new CustomEvent("orbis:ona",{detail:{id:active,angle:kind==="LEO"?ona:0}}));
  },[active,kind,ona]);
  const [history,setHistory] = useState<History>({});
  const [notes,setNotes] = useState<Record<number,string>>({}), [writing,setWriting] = useState(false);
  const [playing,setPlaying] = useState(false);
  const [error,setError] = useState("");
  useEffect(()=>{
    const sync = ()=>setFollowing(tracking.on);
    window.addEventListener("orbis:tracking",sync);
    return ()=>window.removeEventListener("orbis:tracking",sync);
  },[]);
  useEffect(()=>{
    if (!sample) return;
    setHistory(old=>{
      const next:History = {};
      for (const id of ids) {
        const i = index.get(id) ?? -1, r = vector(sample.r_km,i), v = vector(sample.v_km_s,i);
        const prev = old[id] ?? [];
        next[id] = !r || !v || prev.at(-1)?.t===sample.unix ? prev :
          [...prev.filter(p=>p.t>=sample.unix-180 && p.t<sample.unix),{t:sample.unix,alt:Math.hypot(...r)-6378.137,speed:Math.hypot(...v)}];
      }
      return next;
    });
  },[sample,key,index]);
  useEffect(()=>{ if (!key) setPin(false); setCollapsed(false); },[key]);
  useEffect(()=>{
    tracking.pin = pin;
    return ()=>{ tracking.pin = false; };
  },[pin]);
  const near = useMemo(()=>live && sample && active != null ? nearby(live,sample,active) : [],[live,sample,active]);
  const limit = radii[radius], inside = near.filter(o=>o.distance<=limit);
  const revision=useElements([...ids.map(n=>entries[index.get(n) ?? -1]).filter(Boolean),...inside.map(row=>row.entry).filter(e=>!ids.includes(e.norad_id))]);
  const series = history[active] ?? [];
  const globe = ()=>window.dispatchEvent(new CustomEvent("orbis:camera",{detail:"global"}));
  const choose = async (id:number|null, add=false) => {
    setPlaying(false);
    setError("");
    setTracking(false);
    globe();
    const next = add && id!=null ? ids.includes(id) ? ids.filter(n=>n!==id) : [...ids,id].slice(-4) : id==null ? [] : [id];
    if (next.length>1 || live?.inspect) {
      const result=await send("LIVE_INSPECT",{norad_ids:next.length>1?next:[]});
      if (!result.ok) { setError(result.reason ?? "Inspection unavailable"); return; }
    }
    const target = id!=null && next.includes(id) ? id : next[0] ?? null;
    if (target!==live?.selected) {
      const result=await send("LIVE_SELECT",{norad_id:target});
      if (!result.ok) setError(result.reason ?? "Selection unavailable");
    }
    setSearch(false); setQuery("");
  };
  const focus = (id:number) => {
    setError("");
    void send("LIVE_SELECT",{norad_id:id}).then(r=>{ if (!r.ok) setError(r.reason ?? "Selection unavailable"); });
  };
  const [stop,setStop]=useState<ReturnType<typeof patrolStops>[number]>();
  const requested=useRef<number | undefined>(undefined);
  const initial=useRef(true);
  useEffect(()=>{
    if(!entries.length) return;
    if(initial.current) {
      initial.current=false;
      const match=new URLSearchParams(window.location.hash.slice(1)).get("lo")?.match(/^s[.]t[.](\d+)$/);
      if(match && index.has(Number(match[1]))) {focus(Number(match[1]));return;}
    }
    writeTarget(active);
    if(playing && requested.current!=null && active!==requested.current) setPlaying(false);
  },[active,live?.catalogue_version]);
  useEffect(()=>{
    if(!playing || !live || !sample) return;
    const route=patrolStops(live,sample);
    if(!route.length){setPlaying(false);return;}
    let cancelled=false, cursor=0, timer=0;
    const selectedAtStart=active;
    const advance=async()=>{
      const next=route[cursor++%route.length];
      requested.current=next.id;
      setStop(next);
      const result=await send("LIVE_SELECT",{norad_id:next.id});
      if(!cancelled && !result.ok){setError(result.reason ?? "Patrol unavailable");setPlaying(false);}
    };
    const start=async()=>{
      if(live.inspect){
        const cleared=await send("LIVE_INSPECT",{norad_ids:[]});
        if(!cleared.ok){setPlaying(false);return;}
      }
      if(cancelled) return;
      if(route.length>1 && route[0].id===selectedAtStart) cursor=1;
      globe();void advance();timer=window.setInterval(advance,8000);
    };
    void start();
    return ()=>{cancelled=true;window.clearInterval(timer);requested.current=undefined;};
  },[playing,live?.catalogue_version]);
  const matches = search ? entries.filter(e=>(e.name+" "+e.norad_id).toLowerCase().includes(query.toLowerCase())).slice(0,12) : [];
  const isDebris = entry?.class==="debris";
  const [detail,setDetail]=useState<{hit?:Joint;pair?:InspectPair} | null>(null);
  const dismiss=()=>{
    setDetail(null);
    window.dispatchEvent(new CustomEvent("orbis:ground",{detail:null}));
  };
  useEffect(()=>{dismiss();},[key,live?.inspect?.computed_utc]);
  useEffect(()=>{
    const show=(event:Event)=>{
      const pair=(event as CustomEvent<InspectPair>).detail;
      setCollapsed(false);setSearch(false);setPlaying(false);
      setDetail({pair});inspectPair(pair);
      document.querySelector(".ctx-body")?.scrollTo(0,0);
    };
    window.addEventListener("orbis:encounter",show);
    return ()=>window.removeEventListener("orbis:encounter",show);
  },[inspectPair]);
  const openPair=(pair:InspectPair)=>window.dispatchEvent(new CustomEvent("orbis:encounter",{detail:pair}));
  const pick=(hit:Joint)=>{
    const pair=live?.inspect?.pairs.find(p=>hit.ids.includes(String(p.a)) && hit.ids.includes(String(p.b)));
    setPlaying(false);setDetail({hit,pair});aimAt(hit);
  };
  return <aside aria-label="Context" className={["ctx",expanded?"ctx-wide":"",collapsed?"ctx-closed":"",isDebris?"ctx-red":""].join(" ")}>
    <header>
      <button className="ctx-title" aria-expanded={!collapsed} onClick={()=>setCollapsed(!collapsed)}>CONTEXT {collapsed?"＋":"−"}</button>
      <button title="Search catalogue" aria-label="Search catalogue" onClick={()=>{setSearch(!search);setCollapsed(false);document.querySelector(".ctx-body")?.scrollTo(0,0)}}>⌕</button>
      <button title="Expand panel" aria-label="Expand panel" onClick={()=>{setExpanded(!expanded);setCollapsed(false)}}>⤢</button>
      <button title="Orbital patrol" aria-label="Orbital patrol" disabled={!sample || !entries.length} aria-pressed={playing} onClick={()=>{setPlaying(!playing);setCollapsed(false);setSearch(false);setPin(false);document.querySelector(".ctx-body")?.scrollTo(0,0)}}>{playing?"Ⅱ":"▶"}</button>
    </header>
    {!collapsed && <div className="ctx-body">
      {error && <p role="alert">{error}</p>}
      {search && <div className="ctx-results"><input autoFocus value={query} placeholder="Name or NORAD ID" onChange={e=>setQuery(e.target.value)}/>
        {matches.map(e=><button key={e.norad_id} onClick={event=>choose(e.norad_id,(event.shiftKey || pin) && !ids.includes(e.norad_id))}>{e.name} · {e.norad_id}</button>)}
      </div>}
      {playing && stop && <div className="ctx-patrol" key={stop.id}>
        <strong>{stop.kind} · {stop.name}</strong><br/>{stop.reason}<div/>
      </div>}
      <AdaptiveMap {...{live,sample,entry,ids,index,ona,setOna,revision}} onPick={pick}/>
      {detail && sample && <Encounter {...detail} now={sample.unix} names={new Map(ids.map(id=>[String(id),entries[index.get(id) ?? -1]?.name ?? String(id)]))}
        close={dismiss} inspect={detail.pair ? ()=>openPair(detail.pair!) : undefined}/>}
      <div className="ctx-row"><small>Selected · {ids.length} / 4</small>{!!ids.length && <button onClick={()=>choose(null)}>Clear</button>}</div>
      {ids.map((id,i)=>{
        const e=entries[index.get(id) ?? -1];
        return e && <div key={id} className={"ctx-choice "+(e.class==="debris"?"danger":"")} style={{color:colorFor(i,e.class==="debris")}}>
          <button aria-pressed={id===active} onClick={()=>focus(id)}>● {e.name} <small>{e.class}</small></button>
          <button aria-label={"Remove "+e.name} onClick={()=>choose(id,true)}>×</button>
        </div>;
      })}
      {!entry ? <button className="ctx-action" onClick={()=>setSearch(true)}>Search satellites and debris →</button> : <>
        <small>CelesTrak · NORAD {active}</small>
        <div className="ctx-stat"><div><small>Inclination</small><strong>{entry.element_set.inclination_deg.toFixed(2)}°</strong></div></div>
        <button className="ctx-action" onClick={()=>{setTracking(false);globe();window.dispatchEvent(new Event("orbis:fit"));}}>Orbital view ↗</button>
        {!isDebris && <button className="ctx-action" onClick={async()=>{
          if (live?.selected!==active && !(await send("LIVE_SELECT",{norad_id:active})).ok) return;
          globe(); setTracking(true); window.dispatchEvent(new Event("orbis:model"));
        }}>3D model ↗</button>}
        <div className="ctx-tools">
          <button aria-pressed={following} onClick={()=>{globe();if(live?.selected!==active)focus(active);setTracking(!following)}}>{following?"Following":"Follow"}</button>
          <button aria-pressed={pin} title="Keep the selection when clicking another object" onClick={()=>setPin(!pin)}>Pin</button>
          <button aria-pressed={writing} onClick={()=>setWriting(!writing)}>Note</button>
        </div>
        {writing && <textarea aria-label="Session note" placeholder="Session note" value={notes[active]??""} onChange={e=>setNotes({...notes,[active]:e.target.value})}/>}
        {!!live?.inspect && <section>
          <small>Closest approaches · 24 h · UTC</small>
          {!live.inspect.pairs.length && <p>No valid forecast</p>}
          {live.inspect.pairs.map(pair=><button className="ctx-pair" aria-pressed={pair===viewed} key={pair.a+"-"+pair.b} onClick={()=>openPair(pair)}>
            {pair.name_a} / {pair.name_b}<br/>
            {pair.miss_km<=5?"Paths meet":"Closest point"}: <strong>{pair.miss_km.toFixed(3)} km</strong> · {pair.tca_utc.slice(5,19).replace("T"," ")} UTC ↗
            {pair.where && <><br/><small>at {place(pair.where)}</small></>}
          </button>)}
          <small>SGP4 miss distances · collision probability unavailable</small>
        </section>}
        {live?.selected===active && !isDebris && <><CloseApproaches selected={active}/><FuelUsed norad={active}/></>}
        <details open><summary>More details</summary>
          <Trend label="Altitude" values={series.map(v=>v.alt)} unit="km"/>
          <Trend label="Speed" values={series.map(v=>v.speed)} unit="km/s"/>
          <div className="ctx-row"><small>Radius</small><strong>{limit} km</strong></div>
          <input aria-label="Radius in kilometres" type="range" min={0} max={5} value={radius} onChange={e=>setRadius(+e.target.value)}/>
          <div className="ctx-row">{radii.map(r=><small key={r}>{r}</small>)}</div>
          {sample && <Neighbors {...{inside,entry,limit,index,sample,revision}} beyond={near.slice(inside.length,inside.length+4)}
            select={id=>ids.includes(id)?focus(id):choose(id,true)}/>}
        </details>
      </>}
    </div>}
  </aside>;
}

export function ScenarioContext() {
  const mission = useMission();
  const {session,objects,orientation} = mission;
  const paths = useMemo(()=>scenarioPaths(mission),[objects,orientation,session?.objects_meta]);
  const send = useMissionCommand();
  const [closed,setClosed] = useState(false);
  const [hit,setHit]=useState<Joint>();
  const selected = session?.selected_object;
  const list = session?.objects_meta ?? [];
  const active = list.find(o=>o.object_id===selected) ?? list[0];
  const conj = session?.conjunction;
  if (!active) return null;
  const view = (detail:string) => window.dispatchEvent(new CustomEvent("orbis:camera",{detail}));
  return <aside className={"ctx ctx-scenario "+(closed?"ctx-closed ":"")+(active.role==="secondary"?"ctx-red":"")} aria-label="Context">
    <header><button className="ctx-title" aria-expanded={!closed} onClick={()=>setClosed(!closed)}>CONTEXT {closed?"＋":"−"}</button></header>
    {!closed && <div className="ctx-body">
      <div className="ctx-map"><GroundMap paths={paths} onPick={j=>{setHit(j);aimAt(j)}}/>{list.map(o=>{
        const state=objects.find(s=>s.object_id===o.object_id);
        if (!state || !orientation) return null;
        const [x,y]=mapPoint(state.r_km,orientation.gmst_rad);
        return <i key={o.object_id} style={{left:x*100+"%",top:y*100+"%",color:o.role==="secondary"?"#ff636e":"#c09afc"}}/>;
      })}</div>
      {paths.length>1 && <small className="ctx-cross">● Ground-track crossings · 2D</small>}
      {hit && <Encounter hit={hit} now={mission.clock?.sim_time ?? 0} names={new Map(list.map(o=>[o.object_id,o.name]))}
        close={()=>setHit(undefined)} scenario={conj ?? undefined} inspect={conj ? ()=>view("conjunction") : undefined}/>}
      {list.map(o=><div className={"ctx-choice "+(o.role==="secondary"?"danger":"")} key={o.object_id}>
        <button aria-pressed={active===o} onClick={()=>{setTracking(false);void send("SELECT_OBJECT",{object_id:o.object_id})}}>● {o.name} <small>{o.role}</small></button>
      </div>)}
      <button className="ctx-action" onClick={()=>{setTracking(false);view("global");window.dispatchEvent(new Event("orbis:fit"))}}>Orbital view ↗</button>
      <button className="ctx-action" onClick={()=>{view("global");setTracking(true);window.dispatchEvent(new Event("orbis:model"))}}>3D model ↗</button>
      {conj && <button className="ctx-pair" onClick={()=>{setTracking(false);view("conjunction")}}>Closest approach · T+{conj.tca_s.toFixed(1)} s · {conj.miss_km.toFixed(3)} km ↗</button>}
    </div>}
  </aside>;
}
