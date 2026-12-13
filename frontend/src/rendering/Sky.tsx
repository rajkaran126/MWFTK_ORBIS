// Real sky: NASA SVS Deep Star Maps 2020 (Gaia DR2 / Hipparcos-2 / Tycho-2) in celestial J2000 coordinates,
// used as the scene background so stars sit at their true right ascension / declination.
// It is an optional asset; without it the procedural starfield is used.
import { useEffect } from "react";
import { useThree } from "@react-three/fiber";
import * as THREE from "three";

// 8-bit sRGB conversion of the HDR EXR (scripts/convert-starmap.py): a 4K float texture ran at 1.3 FPS on an
// integrated GPU and its decode stalled the main thread; the JPEG keeps identical star positions.
const STARMAP_URL = "/assets/sky/starmap_2020_4k.jpg";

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
