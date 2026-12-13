import { describe, expect, it } from "vitest";
import { classColor, colorFor, completeTrack, DEBRIS_COLOR, mapPoint, nearby, selection } from "../simulation/catalogue";
import type { LiveMeta, LiveStatePayload } from "../types/mission";

const live = { available:true, catalogue_version:"a", selected:1,
  entries:[1,2,3,4].map(norad_id=>({norad_id,element_set:{mean_motion_rev_day:15}})),
  inspect:{norad_ids:[1,2,3,4],pairs:[],tracks:{"2":[[1,2,3],[3,4,5]]}}
} as unknown as LiveMeta;
const sample = {catalogue_version:"a",r_km:[6900,0,0,6900,3,4,null,null,null,6901,0,0],
  v_km_s:[0,7.6,0,0,7.6,0,null,null,null,0,7.6,0]} as LiveStatePayload;
describe("catalogue selection",()=>{
  it("keeps each inspection member and its own forecast",()=>{
    expect(selection(live)).toEqual([1,2,3,4]);
    expect(completeTrack(live,sample,1)).toEqual(live.inspect!.tracks!["2"]);
    expect(completeTrack(live,sample,0)).toHaveLength(361);
    expect(completeTrack(live,sample,2)).toEqual([]);
    expect(selection({...live,inspect:null})).toEqual([1]);
    expect(colorFor(0,true)).toBe(DEBRIS_COLOR);
    // a selected object's orbit uses its legend colour
    expect(classColor({class_colors:{nav:"#5fe3c0"}} as unknown as LiveMeta,"nav")).toBe("#5fe3c0");
    expect(classColor(live,"debris")).toBe(DEBRIS_COLOR);
  });
  it("sorts 3D neighbours and omits unavailable or mismatched samples",()=>{
    expect(nearby(live,sample,1).map(x=>x.distance)).toEqual([1,5]);
    expect(nearby(live,{...sample,catalogue_version:"b"},1)).toEqual([]);
  });
  it("maps rotating Earth coordinates across the date line",()=>{
    expect(mapPoint([1,0,0],0)).toEqual([0.5,0.5]);
    expect(mapPoint([1,0,0],Math.PI)).toEqual([0,0.5]);
  });
});
