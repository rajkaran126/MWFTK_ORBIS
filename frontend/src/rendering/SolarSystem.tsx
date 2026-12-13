// Sun, Moon and planets: models built in Blender from real maps (scripts/blender/build_planets.py, credits in
// /assets/planets/CREDITS.md), placed at the server's ephemeris positions. The Sun and Moon have their true angular
// size; planets are enlarged to PLANET_PX on screen, because at true size every planet is smaller than a pixel.
import { useEffect, useMemo, useRef, type MutableRefObject, type ReactNode } from "react";
import { useFrame } from "@react-three/fiber";
import { useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { eciDirToScene, eciToScene } from "../simulation/orbit";
import type { PlanetPositions, Vec3 } from "../types/mission";

export interface SkyState { sun: THREE.Vector3; moon: Vec3 | null; planets: PlanetPositions | null }
type SkyRef = MutableRefObject<SkyState>;

const PLANET_PX = 8; // globe diameter on screen (Saturn's rings extend beyond it)
const SKY_DISTANCE = 900; // scene units from the camera, beyond the farthest the Moon can be (~805)
const MOON_RADIUS_UNITS = 1737.4 / 1000;
const url = (body: string) => `/assets/planets/${body}.glb`;

/** IAU north pole [right ascension, declination] in degrees, J2000 (leading terms, NAIF pck00011.tpc). */
// shortcut: spin phase is not modelled, add the IAU W angle if planets are ever drawn large enough to see features
const POLES: Record<string, [number, number]> = {
  mercury: [281.0103, 61.4155], venus: [272.76, 67.16], mars: [317.2692, 54.4325], jupiter: [268.0566, 64.4953],
  saturn: [40.589, 83.537], uranus: [257.311, -15.175], neptune: [299.36, 43.46],
};
export const PLANETS = Object.keys(POLES);

export function poleToScene([ra, dec]: [number, number]): THREE.Vector3 {
  const a = THREE.MathUtils.degToRad(ra), d = THREE.MathUtils.degToRad(dec);
  return new THREE.Vector3(...eciDirToScene([Math.cos(d) * Math.cos(a), Math.cos(d) * Math.sin(a), Math.sin(d)]));
}

/** Scene direction from a planet to the Sun. Not the Earth-to-Sun direction: that would give wrong phases.
 *  The Earth-Sun distance is taken as 1 au (true value within 1.7 %). */
export function planetToSun(planetAu: Vec3, sunDir: THREE.Vector3, out = new THREE.Vector3()): THREE.Vector3 {
  return out.copy(sunDir).sub(new THREE.Vector3(...eciDirToScene(planetAu))).normalize();
}

const VS = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_vertex>
varying vec3 vN; varying vec2 vUv;
void main(){
  vUv = uv; vN = normalize(mat3(modelMatrix) * normal);
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  #include <logdepthbuf_vertex>
}`;
// Sunlight only: the scene's ambient and environment light (for spacecraft) must not brighten a body's night side.
const FS = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_fragment>
uniform vec3 sunDir; uniform sampler2D map; uniform float ring;
varying vec3 vN; varying vec2 vUv;
void main(){
  #include <logdepthbuf_fragment>
  vec4 t = texture2D(map, vUv);
  float l = ring > 0.5 ? 1.0 : max(dot(normalize(vN), sunDir), 0.0); // ring particles scatter light almost evenly
  gl_FragColor = vec4(t.rgb * 1.5 * l, ring > 0.5 ? t.a : 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

function useSunlitBody(body: string) {
  const { scene } = useGLTF(url(body));
  const built = useMemo(() => {
    const sunDir = { value: new THREE.Vector3(1, 0, 0) };
    const obj = scene.clone(true), mats: THREE.Material[] = [];
    obj.traverse((o) => {
      if (!(o instanceof THREE.Mesh)) return;
      const ring = o.name.includes("ring");
      o.material = new THREE.ShaderMaterial({ vertexShader: VS, fragmentShader: FS, transparent: ring, depthWrite: !ring,
        side: ring ? THREE.DoubleSide : THREE.FrontSide,
        uniforms: { sunDir, map: { value: (o.material as THREE.MeshStandardMaterial).map }, ring: { value: ring ? 1 : 0 } } });
      // keep our uniform object: the material must read the vector we update
      (o.material as THREE.ShaderMaterial).uniforms.sunDir = sunDir;
      mats.push(o.material);
    });
    return { obj, sunDir, mats };
  }, [scene]);
  useEffect(() => () => built.mats.forEach((m) => m.dispose()), [built]);
  return built;
}

function Planet({ body, sky, children }: { body: string; sky: SkyRef; children?: ReactNode }) {
  const { obj, sunDir } = useSunlitBody(body);
  const g = useRef<THREE.Group>(null);
  const tilt = useMemo(() => new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), poleToScene(POLES[body])), [body]);
  useFrame(({ camera, size }) => {
    const p = sky.current.planets?.[body];
    if (!g.current) return;
    g.current.visible = !!p;
    if (!p) return;
    g.current.position.set(...eciDirToScene(p)).setLength(SKY_DISTANCE);
    planetToSun(p, sky.current.sun, sunDir.value);
    const fov = THREE.MathUtils.degToRad((camera as THREE.PerspectiveCamera).fov);
    obj.scale.setScalar(SKY_DISTANCE * Math.tan(fov / 2) * PLANET_PX / size.height);
  });
  return <group ref={g} visible={false}><primitive object={obj} quaternion={tilt} />{children}</group>;
}

/** Sun at its true angular size (0.53 deg) with a soft glow. Unlit. */
function Sun({ sky, children }: { sky: SkyRef; children?: ReactNode }) {
  const { scene } = useGLTF(url("sun"));
  const g = useRef<THREE.Group>(null);
  const built = useMemo(() => {
    const obj = scene.clone(true);
    let mat = new THREE.MeshBasicMaterial();
    obj.traverse((o) => {
      if (!(o instanceof THREE.Mesh)) return;
      mat = new THREE.MeshBasicMaterial({ map: (o.material as THREE.MeshStandardMaterial).emissiveMap, color: new THREE.Color(8, 14, 50), toneMapped: false,
        depthWrite: false }); // lets the glow draw over the disc: near-white, as the Sun looks from space
      o.material = mat;
    });
    obj.scale.setScalar(SKY_DISTANCE * Math.tan(THREE.MathUtils.degToRad(0.265)));
    obj.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), poleToScene([286.13, 63.87]));
    const c = document.createElement("canvas");
    c.width = c.height = 128;
    const ctx = c.getContext("2d");
    if (ctx) {
      const grad = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
      [[0, 1], [0.12, 0.6], [0.25, 0.22], [0.5, 0.06], [1, 0]].forEach(([r, a]) => grad.addColorStop(r, `rgba(255,244,224,${a})`));
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, 128, 128);
    }
    const glow = new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false });
    return { obj, mat, glow };
  }, [scene]);
  useEffect(() => () => { built.mat.dispose(); built.glow.map?.dispose(); built.glow.dispose(); }, [built]);
  useFrame(() => { g.current?.position.copy(sky.current.sun).setLength(SKY_DISTANCE); });
  return <group ref={g}><primitive object={built.obj} /><sprite material={built.glow} scale={SKY_DISTANCE * 0.07} />{children}</group>;
}

/** Sun and planets: directions on the sky. Mount inside a group that follows the camera. */
export function SunAndPlanets({ sky, label }: { sky: SkyRef; label: (name: string) => ReactNode }) {
  return <>
    <Sun sky={sky}>{label("Sun")}</Sun>
    {PLANETS.map((b) => <Planet key={b} body={b} sky={sky}>{label(b[0].toUpperCase() + b.slice(1))}</Planet>)}
  </>;
}

/** Moon at its real position and true size. Mount inside the Earth-centred root. */
export function Moon({ sky, children }: { sky: SkyRef; children?: ReactNode }) {
  const { obj, sunDir } = useSunlitBody("moon");
  const g = useRef<THREE.Group>(null);
  const tmp = useMemo(() => ({ x: new THREE.Vector3(), y: new THREE.Vector3(), z: new THREE.Vector3(), m: new THREE.Matrix4() }), []);
  useFrame(() => {
    const p = sky.current.moon;
    if (!g.current) return;
    g.current.visible = !!p;
    if (!p) return;
    g.current.position.set(...eciToScene(p));
    sunDir.value.copy(sky.current.sun); // the Sun is ~390 times farther than the Moon
    // tidal lock: map longitude 0 (local +X) faces Earth; local +Y toward celestial north
    tmp.x.copy(g.current.position).negate().normalize();
    tmp.z.crossVectors(tmp.x, tmp.y.set(0, 1, 0)).normalize();
    tmp.y.crossVectors(tmp.z, tmp.x);
    obj.quaternion.setFromRotationMatrix(tmp.m.makeBasis(tmp.x, tmp.y, tmp.z));
  });
  return <group ref={g} visible={false}><primitive object={obj} scale={MOON_RADIUS_UNITS} />{children}</group>;
}
