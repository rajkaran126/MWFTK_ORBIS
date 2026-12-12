// Real sky: NASA SVS Deep Star Maps 2020 (Gaia DR2 / Hipparcos-2 / Tycho-2) in celestial J2000 coordinates,
// used as the scene background so stars sit at their true right ascension / declination. The Moon is placed at
// the server's lunar-ephemeris position at true size, lit by the Sun (correct phase), near side toward Earth.
// Both are optional assets; without them the procedural starfield and a plain grey Moon are used.
import { useEffect, useMemo, useRef, useState, type MutableRefObject } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import { eciToScene } from "../simulation/orbit";
import type { Vec3 } from "../types/mission";

// 8-bit sRGB conversion of the HDR EXR (scripts/convert-starmap.py): a 4K float texture ran at 1.3 FPS on an
// integrated GPU and its decode stalled the main thread; the JPEG keeps identical star positions.
const STARMAP_URL = "/assets/sky/starmap_2020_4k.jpg";
const MOON_URL = "/assets/moon/lroc_color_2k.jpg";
export const MOON_RADIUS_UNITS = 1737.4 / 1000;

/** Equirectangular star map as an infinitely distant background. Scene axes are ECI J2000 (x, z, -y), and the
 *  map is centred on RA 0h with RA increasing to the left, which matches three.js's equirect mapping directly. */
export function StarMapBackground({ onStatus }: { onStatus: (loaded: boolean) => void }) {
  const { scene } = useThree();
  useEffect(() => {
    let alive = true, tex: THREE.Texture | null = null;
    new THREE.TextureLoader().load(STARMAP_URL, (t) => {
      if (!alive) return t.dispose();
      t.mapping = THREE.EquirectangularReflectionMapping;
      t.colorSpace = THREE.SRGBColorSpace;
      tex = t;
      scene.background = t;
      scene.backgroundIntensity = 0.012;
      onStatus(true);
    }, undefined, () => alive && onStatus(false));
    return () => {
      alive = false;
      if (scene.background === tex) scene.background = null;
      tex?.dispose();
    };
  }, [scene, onStatus]);
  return null;
}

export function Moon({ moon, segments }: { moon: MutableRefObject<Vec3 | null>; segments: number }) {
  const mesh = useRef<THREE.Mesh>(null);
  const [tex, setTex] = useState<THREE.Texture | null>(null);
  useEffect(() => {
    let alive = true;
    new THREE.TextureLoader().load(MOON_URL, (t) => {
      if (!alive) return t.dispose();
      t.colorSpace = THREE.SRGBColorSpace;
      setTex(t);
    }, undefined, () => alive && setTex(null));
    return () => { alive = false; setTex((t) => (t?.dispose(), null)); };
  }, []);
  const mat = useMemo(() => new THREE.MeshStandardMaterial({ color: tex ? 0xffffff : 0x8a8a8a, roughness: 1, metalness: 0, map: tex, envMapIntensity: 0 }), [tex]);
  useEffect(() => () => mat.dispose(), [mat]);
  const tmp = useMemo(() => ({ x: new THREE.Vector3(), y: new THREE.Vector3(), z: new THREE.Vector3(), m: new THREE.Matrix4() }), []);
  useFrame(() => {
    const m = mesh.current, p = moon.current;
    if (!m || !p) return;
    const s = eciToScene(p);
    m.position.set(s[0], s[1], s[2]);
    // tidal lock: texture longitude 0 (local +X) faces Earth; local +Y toward celestial north
    tmp.x.set(-s[0], -s[1], -s[2]).normalize();
    tmp.z.crossVectors(tmp.x, new THREE.Vector3(0, 1, 0)).normalize();
    tmp.y.crossVectors(tmp.z, tmp.x);
    m.quaternion.setFromRotationMatrix(tmp.m.makeBasis(tmp.x, tmp.y, tmp.z));
  });
  return (
    <mesh ref={mesh} material={mat}>
      <sphereGeometry args={[MOON_RADIUS_UNITS, segments, segments / 2]} />
    </mesh>
  );
}
