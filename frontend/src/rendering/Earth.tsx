// Earth, atmosphere, clouds, stars and Sun. Earth rotation (GMST) and Sun direction come from the
// server so every client shows the same day/night terminator. Real textures are used when installed
// in /assets/earth/ (day.jpg, night.jpg, clouds.jpg); otherwise a labelled procedural Earth is drawn.
import { useEffect, useMemo, useRef, useState } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";
import { R_EARTH_KM, KM_PER_UNIT } from "../simulation/orbit";

export const R_E = R_EARTH_KM / KM_PER_UNIT;

const NOISE = /* glsl */ `
float hash(vec3 p){ p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float noise(vec3 x){ vec3 i = floor(x); vec3 f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(hash(i), hash(i + vec3(1,0,0)), f.x), mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
             mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x), mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y), f.z); }
float fbm(vec3 p){ float a = 0.5, s = 0.0; for (int i = 0; i < 6; i++) { s += a * noise(p); p *= 2.03; a *= 0.5; } return s; }
`;

const EARTH_VS = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_vertex>
varying vec3 vN; varying vec3 vLocal; varying vec2 vUv; varying vec3 vView;
void main(){
  vUv = uv; vLocal = position;
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vN = normalize(mat3(modelMatrix) * normal);
  vView = cameraPosition - wp.xyz;
  gl_Position = projectionMatrix * viewMatrix * wp;
  #include <logdepthbuf_vertex>
}`;

const EARTH_FS = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_fragment>
uniform vec3 sunDir; uniform sampler2D dayMap; uniform sampler2D nightMap; uniform float hasDay; uniform float hasNight;
varying vec3 vN; varying vec3 vLocal; varying vec2 vUv; varying vec3 vView;
${NOISE}
void main(){
  #include <logdepthbuf_fragment>
  vec3 n = normalize(vN); vec3 s = normalize(sunDir); vec3 v = normalize(vView);
  float l = dot(n, s);
  float day = smoothstep(-0.10, 0.22, l);
  vec3 p = normalize(vLocal);
  float h = fbm(p * 2.3 + 3.1);
  float land = smoothstep(0.52, 0.555, h);
  float ice = smoothstep(0.80, 0.88, abs(p.y));
  vec3 proc = mix(vec3(0.015, 0.07, 0.19), mix(vec3(0.11, 0.26, 0.10), vec3(0.42, 0.36, 0.23), smoothstep(0.58, 0.72, h)), land);
  proc = mix(proc, vec3(0.9), ice);
  vec3 dayCol = hasDay > 0.5 ? texture2D(dayMap, vUv).rgb : proc;
  float ocean = hasDay > 0.5 ? smoothstep(0.02, 0.0, dayCol.g - dayCol.b * 0.75) : (1.0 - land) * (1.0 - ice);
  vec3 col = dayCol * (0.13 + 1.35 * sqrt(max(l, 0.0)));
  vec3 hv = normalize(s + v);
  float shin = hasDay > 0.5 ? 260.0 : 70.0;
  col += vec3(1.0, 0.94, 0.82) * pow(max(dot(n, hv), 0.0), shin) * ocean * day * (hasDay > 0.5 ? 0.28 : 0.55);
  vec3 lights = hasNight > 0.5 ? texture2D(nightMap, vUv).rgb * 1.6
                               : vec3(1.0, 0.78, 0.42) * land * (1.0 - ice) * smoothstep(0.62, 0.7, fbm(p * 22.0)) * 0.35;
  col += lights * (1.0 - day);
  float rim = pow(1.0 - max(dot(n, v), 0.0), 3.0);
  col += vec3(0.28, 0.52, 1.0) * rim * 0.4 * smoothstep(-0.25, 0.4, l);
  gl_FragColor = vec4(col, 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

const ATMO_VS = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_vertex>
varying vec3 vN; varying vec3 vView;
void main(){
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vN = normalize(mat3(modelMatrix) * normal); vView = cameraPosition - wp.xyz;
  gl_Position = projectionMatrix * viewMatrix * wp;
  #include <logdepthbuf_vertex>
}`;
const ATMO_FS = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_fragment>
uniform vec3 sunDir; varying vec3 vN; varying vec3 vView;
void main(){
  #include <logdepthbuf_fragment>
  vec3 n = normalize(vN); vec3 v = normalize(vView);
  float i = pow(clamp(1.0 + dot(n, v), 0.0, 1.0), 6.0);
  float lit = smoothstep(-0.3, 0.45, dot(n, normalize(sunDir)));
  vec3 col = vec3(0.22, 0.48, 1.0) * i * (0.08 + 0.9 * lit) * 1.4;
  gl_FragColor = vec4(col, 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

const CLOUD_FS = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_fragment>
uniform vec3 sunDir; uniform sampler2D cloudMap; uniform float hasClouds; uniform float t;
varying vec3 vN; varying vec3 vLocal; varying vec2 vUv; varying vec3 vView;
${NOISE}
void main(){
  #include <logdepthbuf_fragment>
  vec3 p = normalize(vLocal);
  float c = hasClouds > 0.5 ? texture2D(cloudMap, vUv).r : smoothstep(0.55, 0.78, fbm(p * 18.0 + vec3(t * 0.004, 0.0, 0.0)));
  float l = max(dot(normalize(vN), normalize(sunDir)), 0.0);
  gl_FragColor = vec4(vec3(0.95) * (0.05 + l), c * (hasClouds > 0.5 ? 0.38 : 0.12) * smoothstep(-0.2, 0.15, dot(normalize(vN), normalize(sunDir)) + 0.2));
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

function useOptionalTexture(url: string) {
  const [tex, setTex] = useState<THREE.Texture | null>(null);
  useEffect(() => {
    let alive = true;
    new THREE.TextureLoader().load(url, (t) => {
      if (!alive) return t.dispose();
      t.colorSpace = THREE.SRGBColorSpace;
      t.anisotropy = 8;
      setTex(t);
    }, undefined, () => alive && setTex(null));
    return () => { alive = false; setTex((t) => (t?.dispose(), null)); };
  }, [url]);
  return tex;
}

export interface EarthProps {
  segments: number;
  clouds: boolean;
  orientation: React.MutableRefObject<{ gmst: number; sun: THREE.Vector3 }>;
  onTextureStatus?: (s: { day: boolean; night: boolean }) => void;
}

export function Earth({ segments, clouds, orientation, onTextureStatus }: EarthProps) {
  const day = useOptionalTexture("/assets/earth/day.jpg");
  const night = useOptionalTexture("/assets/earth/night.jpg");
  const cloudTex = useOptionalTexture("/assets/earth/clouds.jpg");
  const earth = useRef<THREE.Mesh>(null);
  const cloudMesh = useRef<THREE.Mesh>(null);
  const uniforms = useMemo(() => ({
    sunDir: { value: new THREE.Vector3(1, 0, 0) }, dayMap: { value: null as THREE.Texture | null },
    nightMap: { value: null as THREE.Texture | null }, hasDay: { value: 0 }, hasNight: { value: 0 },
  }), []);
  const atmoU = useMemo(() => ({ sunDir: uniforms.sunDir }), [uniforms]);
  const cloudU = useMemo(() => ({ sunDir: uniforms.sunDir, cloudMap: { value: null as THREE.Texture | null }, hasClouds: { value: 0 }, t: { value: 0 } }), [uniforms]);
  // Build the materials ourselves so the uniform objects we update ARE the ones the GPU program reads
  // (passing `uniforms` as a JSX prop gives the material its own copy, and updates would be lost).
  const mats = useMemo(() => ({
    earth: new THREE.ShaderMaterial({ vertexShader: EARTH_VS, fragmentShader: EARTH_FS, uniforms }),
    clouds: new THREE.ShaderMaterial({ vertexShader: EARTH_VS, fragmentShader: CLOUD_FS, uniforms: cloudU, transparent: true, depthWrite: false }),
    atmo: new THREE.ShaderMaterial({ vertexShader: ATMO_VS, fragmentShader: ATMO_FS, uniforms: atmoU, side: THREE.BackSide,
      transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }),
  }), [uniforms, cloudU, atmoU]);
  useEffect(() => () => Object.values(mats).forEach((m) => m.dispose()), [mats]);

  useEffect(() => {
    uniforms.dayMap.value = day; uniforms.hasDay.value = day ? 1 : 0;
    uniforms.nightMap.value = night; uniforms.hasNight.value = night ? 1 : 0;
    cloudU.cloudMap.value = cloudTex; cloudU.hasClouds.value = cloudTex ? 1 : 0;
    onTextureStatus?.({ day: !!day, night: !!night });
  }, [day, night, cloudTex, uniforms, cloudU, onTextureStatus]);

  useFrame((_, dt) => {
    const o = orientation.current;
    uniforms.sunDir.value.copy(o.sun);
    if (earth.current) earth.current.rotation.y = o.gmst; // ECEF prime meridian at GMST from ECI x
    if (cloudMesh.current) cloudMesh.current.rotation.y = o.gmst;
    cloudU.t.value += dt;
  });

  return (
    <group>
      <mesh ref={earth} material={mats.earth}>
        <sphereGeometry args={[R_E, segments, segments / 2]} />
      </mesh>
      {clouds && (
        <mesh ref={cloudMesh} material={mats.clouds}>
          <sphereGeometry args={[R_E * 1.006, segments, segments / 2]} />
        </mesh>
      )}
      <mesh material={mats.atmo}>
        <sphereGeometry args={[R_E * 1.022, segments, segments / 2]} />
      </mesh>
    </group>
  );
}

export function Stars({ count }: { count: number }) {
  const geo = useMemo(() => {
    let seed = 7;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    const pos = new Float32Array(count * 3), col = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const u = rnd() * 2 - 1, th = rnd() * Math.PI * 2, r = 900, s = Math.sqrt(1 - u * u);
      pos.set([r * s * Math.cos(th), r * u, r * s * Math.sin(th)], i * 3);
      const b = 0.35 + rnd() ** 3 * 0.65, warm = rnd();
      col.set([b * (0.85 + 0.15 * warm), b * 0.9, b * (1.05 - 0.2 * warm)], i * 3);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.BufferAttribute(col, 3));
    return g;
  }, [count]);
  useEffect(() => () => geo.dispose(), [geo]);
  return (
    <points geometry={geo}>
      <pointsMaterial size={1.4} sizeAttenuation={false} vertexColors depthWrite={false} toneMapped={false} />
    </points>
  );
}

/** Sun disc at its true angular size (0.53 deg) in the server-provided direction. */
export function Sun({ orientation }: { orientation: React.MutableRefObject<{ sun: THREE.Vector3 }> }) {
  const m = useRef<THREE.Mesh>(null);
  useFrame(() => m.current?.position.copy(orientation.current.sun).multiplyScalar(800));
  return (
    <mesh ref={m}>
      <sphereGeometry args={[800 * Math.tan((0.265 * Math.PI) / 180), 24, 12]} />
      <meshBasicMaterial color={[6, 5.6, 4.8]} toneMapped={false} />
    </mesh>
  );
}
