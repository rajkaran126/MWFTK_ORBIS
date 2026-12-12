// Screen-space object markers: round, anti-aliased discs with a dark outline and a FIXED size in screen pixels.
// Catalogue dots use these markers (symbols, not to scale); spacecraft models are sized by modelDisplayUnits() below.
// Works with the logarithmic depth buffer, so markers behind the Earth are hidden.
import * as THREE from "three";

/** Spacecraft models zoom like the Earth: a fixed display size relative to the planet, so they grow and shrink with
 *  every zoom step. Never smaller than MIN_PX (stays visible far out), never bigger than MAX_FRAC of the screen (so two
 *  objects in a close pass stay apart). Callers never draw a model below its true size, so very close up the real
 *  size takes over and keeps growing. */
export const MODEL_DISPLAY_KM = 600; // about 4.7 % of the Earth's diameter
const MIN_PX = 14, MAX_FRAC = 0.15;
/** Scene units (1 unit = 1000 km) a model should span when it is `depth` units in front of the camera. */
export function modelDisplayUnits(depth: number, viewportH: number, camera: THREE.Camera): number {
  const pxPerUnit = viewportH * camera.projectionMatrix.elements[5] / (2 * depth);
  const px = THREE.MathUtils.clamp(MODEL_DISPLAY_KM / 1000 * pxPerUnit, MIN_PX, MAX_FRAC * viewportH);
  return px / pxPerUnit;
}

export function markerMaterial(): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    uniforms: { uPixelRatio: { value: Math.min(window.devicePixelRatio || 1, 2) } },
    vertexShader: /* glsl */ `
      #include <common>
      #include <logdepthbuf_pars_vertex>
      attribute float size;
      attribute vec3 color;
      uniform float uPixelRatio;
      varying vec3 vColor;
      void main() {
        vColor = color;
        vec4 mv = modelViewMatrix * vec4(position, 1.0);
        gl_Position = size > 0.0 ? projectionMatrix * mv : vec4(2., 2., 2., 1.);
        gl_PointSize = size * uPixelRatio;
        #include <logdepthbuf_vertex>
      }`,
    fragmentShader: /* glsl */ `
      #include <common>
      #include <logdepthbuf_pars_fragment>
      varying vec3 vColor;
      void main() {
        #include <logdepthbuf_fragment>
        vec2 p = gl_PointCoord * 2.0 - 1.0;
        float r = length(p);
        float aa = fwidth(r);
        float disc = 1.0 - smoothstep(1.0 - aa, 1.0, r);           // anti-aliased edge
        float core = 1.0 - smoothstep(0.62 - aa, 0.62, r);         // coloured centre
        if (disc <= 0.0) discard;
        vec3 col = mix(vec3(0.03, 0.04, 0.08), vColor, core);      // dark outline keeps dots readable on Earth and space
        gl_FragColor = vec4(col, disc);
        #include <colorspace_fragment>
      }`,
  });
}
