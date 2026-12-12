import { expect, it } from "vitest";
import { joints, countdown, livePaths, crossings, initialCatalogue, projectOrbit, splitPath, spin, type GroundPath } from "../simulation/groundPaths";
import { selection } from "../simulation/catalogue";

it("starts a fresh view empty without mutating the shared selection",()=>{
  const previous={available:true,selected:44481,inspect:{norad_ids:[44481,25544],pairs:[],computed_utc:"",method:"",disclaimer:"",seconds:0}};
  expect(selection(initialCatalogue(previous))).toEqual([]);
  expect(selection(previous)).toEqual([44481,25544]);
});
it("draws across the date line without an artificial crossing through Greenwich",()=>{
  const segments=splitPath([[0.9,0.2],[0.1,0.6]]);
  expect(segments.length).toBe(2);
  expect(segments[0][1][0]).toBe(1);
  expect(segments[1][0][0]).toBe(0);
  expect(segments[1][0][1]).toBeCloseTo(0.4);
  expect(crossings([{id:"a",color:"red",segments},{id:"b",color:"blue",segments:[[[0.5,0],[0.5,1]]]}])).toEqual([]);
});
it("deduplicates a crossing at a shared sample vertex",()=>{
  const p:GroundPath[]=[{id:"1",color:"red",segments:[[[0,0],[0.5,0.5],[1,1]]]},
    {id:"2",color:"blue",segments:[[[0,1],[1,0]]]}];
  expect(crossings(p)).toEqual([[0.5,0.5]]);
});
it("keeps a geostationary point fixed in the rotating map",()=>{
  const track=projectOrbit([[1,0,0],[0,1,0],[-1,0,0]],0,Math.PI/spin);
  expect(track[0]).toEqual([[0.5,0.5],[0.5,0.5],[0.5,0.5]]);
});

it("keeps the two independent pass times across the date line",()=>{
  const a=splitPath([[.9,.5,100],[.1,.5,300]]);
  const b=splitPath([[.05,0,500],[.05,1,700]]);
  const hits=joints([{id:"1",color:"red",segments:a},{id:"2",color:"blue",segments:b}]);
  expect(hits).toHaveLength(1);
  expect(hits[0].times[0]).toBeCloseTo(250);
  expect(hits[0].times[1]).toBe(600);
  expect(countdown(-65)).toBe("1m 5s ago");
  expect(countdown(90000)).toBe("in 1d 1h");
});
it("does not project orbital paths for selected debris",()=>{
  const live={selected:1,entries:[{norad_id:1,class:"debris",element_set:{mean_motion_rev_day:12}}],ground_track:[[10,20],[20,30]]};
  expect(livePaths(live as Parameters<typeof livePaths>[0],{} as Parameters<typeof livePaths>[1])).toEqual([]);
});
