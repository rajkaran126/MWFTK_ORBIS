import {expect,it} from "vitest";
import {json2satrec} from "satellite.js";
import {regime,earthKm,footprint,eclipse} from "../simulation/orbitalRegime";
import {closest,closingRate,forecast} from "../simulation/conjunctionMath";
import {pdop} from "../pages/SpaceSimulator/AdaptiveMap";
import {patrolStops} from "../simulation/patrol";
import type {LiveStatePayload, LiveEntry} from "../types/mission";

it("separates low, navigation, synchronous and highly eccentric orbits",()=>{
  const check=(n:number,e=.001)=>regime({mean_motion_rev_day:n,eccentricity:e});
  expect([check(15),check(2),check(1.0027),check(2,.7),check(.7)]).toEqual(["LEO","MEO","GEO","HEO","HEO"]);
});
it("intersects the Earth and moves the swath to the right of flight",()=>{
  const points=footprint([7200,0,0],[0,7,0],"LEO",30);
  for(const p of points) expect(Math.hypot(...p)).toBeCloseTo(earthKm,6);
  expect(points[0][2]).toBeLessThan(0);
  expect(points[0][0]).toBeCloseTo(points.at(-1)![0],6);
});
it("separates night-side umbra from sunlight",()=>{
  expect(eclipse([-7200,0,0],[1,0,0])).toBe(true);
  expect(eclipse([7200,0,0],[1,0,0])).toBe(false);
  expect(eclipse([-7200,7200,0],[1,0,0])).toBe(false);
});
it("uses signed radial speed rather than relative speed magnitude",()=>{
  expect(closingRate([7000,0,0],[0,7,0],[7100,0,0],[-2,5,0])).toBe(2);
  expect(closingRate([7000,0,0],[0,7,0],[7100,0,0],[2,7,0])).toBe(-2);
});
it("refines sub-step approaches, handles window edges and fails closed",()=>{
  expect(closest(t=>Math.hypot(15*(t-15.75),2))?.seconds).toBeCloseTo(15.75,2);
  expect(closest(t=>1801-t)?.seconds).toBe(1800);
  expect(closest(t=>t)?.seconds).toBe(0);
  expect(closest(()=>NaN)).toBeNull();
});
it("distinguishes identical elements from separate SGP4 trajectories",()=>{
  const sat=(anomaly:number)=>json2satrec({NORAD_CAT_ID:1,EPOCH:"2026-01-01T00:00:00",MEAN_MOTION:15.5,
    INCLINATION:51,RA_OF_ASC_NODE:30,ECCENTRICITY:.001,ARG_OF_PERICENTER:5,MEAN_ANOMALY:anomaly,
    BSTAR:0,MEAN_MOTION_DOT:0,MEAN_MOTION_DDOT:0} as Parameters<typeof json2satrec>[0]);
  const t=Date.UTC(2026,0,1)/1000;
  expect(forecast(sat(0),sat(0),t)?.colocated).toBe(true);
  expect(forecast(sat(0),sat(.2),t)?.watch).toBe(true);
  expect(forecast(sat(0),sat(2),t)?.watch).toBe(false);
});
it("withholds PDOP for singular geometry",()=>{
  const entries=Array(4).fill({class:"nav"});
  expect(pdop({r_km:Array(4).fill([26000,0,0]).flat()} as LiveStatePayload,entries,[7000,0,0])).toBeUndefined();
});
it("prioritises known watches over other patrol targets",()=>{
  const entries=[1,2,3].map(norad_id=>({norad_id,element_set:{mean_motion_rev_day:15,eccentricity:0},class:"imaging"})) as LiveEntry[];
  const feed={r_km:[-7000,0,0,7000,0,0,7100,0,0],v_km_s:[0,8,0,0,7,0,0,7,0],sun_eci:[1,0,0]} as LiveStatePayload;
  const result=patrolStops({entries,available:true,inspect:{pairs:[{a:2,b:3,miss_km:12}]} as NonNullable<Parameters<typeof patrolStops>[0]["inspect"]>},feed);
  expect(result[0].id).toBe(2);
});
