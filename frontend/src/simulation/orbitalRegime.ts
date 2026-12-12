import { Vector3 } from "three";
import type { LiveEntry, Vec3 } from "../types/mission";

export type Regime = "LEO"|"MEO"|"GEO"|"HEO";
export const earthKm=6378.137;
export const radians=Math.PI/180;

export function regime({mean_motion_rev_day:n,eccentricity:e}:Pick<LiveEntry["element_set"],"mean_motion_rev_day"|"eccentricity">):Regime {
  const height=Math.cbrt(398600.4418*(86400/(2*Math.PI*n))**2)-earthKm;
  if (height<2000) return "LEO";
  if (e>=.25) return "HEO";
  if (Math.abs(height-35786)<350 && e<.05) return "GEO";
  return height<35786 ? "MEO" : "HEO";
}
export function eclipse(r:Vec3,sun:Vec3) {
  const axis=new Vector3(...sun).normalize(), point=new Vector3(...r);
  const depth=-point.dot(axis);
  return depth>0 && point.addScaledVector(axis,depth).length()<earthKm-depth*(695700-earthKm)/149597870.7;
}

// Intersect a circular sensor cone with a spherical Earth. Assumed half-angles,
// not measured payload pointing. Positive ONA points to the right of flight.
export function footprint(r:Vec3,v:Vec3,kind:Regime,ona=0,steps=64):Vec3[] {
  const origin=new Vector3(...r), down=origin.clone().normalize().negate();
  const right=down.clone().cross(new Vector3(...v)).normalize();
  const forward=right.clone().cross(down).normalize();
  const limb=Math.asin(Math.min(1,earthKm/origin.length()));
  const half=Math.min((kind==="GEO"?5:kind==="MEO"?11:18)*radians,limb*.9);
  const tilt=Math.min(Math.max(0,ona*radians),limb-half-.001);
  const centre=down.clone().multiplyScalar(Math.cos(tilt)).addScaledVector(right,Math.sin(tilt));
  const side=right.multiplyScalar(Math.cos(tilt)).addScaledVector(down,-Math.sin(tilt));
  return Array.from({length:steps+1},(_,i)=>{
    const a=i*2*Math.PI/steps;
    const ray=centre.clone().multiplyScalar(Math.cos(half))
      .addScaledVector(forward,Math.sin(half)*Math.cos(a)).addScaledVector(side,Math.sin(half)*Math.sin(a));
    const b=-origin.dot(ray);
    return ray.multiplyScalar(b-Math.sqrt(Math.max(0,b*b-origin.lengthSq()+earthKm**2))).add(origin).toArray() as Vec3;
  });
}
