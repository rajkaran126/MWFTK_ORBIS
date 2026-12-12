// Screen-space object markers: round, anti-aliased discs with a dark outline and a FIXED size in screen pixels.
// Rule used everywhere in the simulator: spacecraft models are always drawn at true physical size; when an object is
// too far away to be seen at true size, it is represented by one of these markers instead (a symbol, not to scale).
// Works with the logarithmic depth buffer, so markers behind the Earth are hidden.
import * as THREE from "three";

export const MODEL_VISIBLE_KM = 3; // within this camera distance a ~10-100 m model is a few pixels or more: show the model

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
