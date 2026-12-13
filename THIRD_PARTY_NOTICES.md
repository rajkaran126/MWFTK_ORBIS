# Third-party notices

## God's Eye View — MIT License

ORBIS adapts selected source code from **God's Eye View** (https://github.com/bilawalsidhu/gods-eye-view),
inspected at commit `c4c9ecc3c5ad6a9338bcd416d03473fb12fa6e11` (2026-12-11). Adapted files carry a header naming
the upstream file. See docs/GODS_EYE_VIEW_INTEGRATION.md for the full list.

```
MIT License

Copyright (c) 2026 Bilawal Sidhu

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

The MIT licence covers that project's source code only. No upstream data, models, branding or assets were copied
(the upstream ISS glTF model was **not** used; ORBIS's ISS model is procedural and original).

## Data sources used at runtime (not MIT; their own terms)

| Source | Use in ORBIS | Terms |
|---|---|---|
| CelesTrak (celestrak.org), Dr. T.S. Kelso | GP element sets (OMM JSON) and SATCAT records | US-government-origin data, no licence; citation requested. Cached per CelesTrak's guidance (no re-fetch under 2 h) |
| NASA ISSLive via Lightstreamer | ISS joint angles | No published terms of use, so **off by default** (`ORBIS_ISS_TELEMETRY_ENABLED=1` to opt in) |
| ESA Kelvins Collision Avoidance Challenge | Historical CDM training data | See data/metadata/kelvins_cac_train.md |
| Solar System Scope (solarsystemscope.com) | Sun and planet textures | CC BY 4.0, attribution required. See frontend/public/assets/planets/CREDITS.md |
| NASA SVS / Blue Marble / LRO | Earth, star map and Moon textures | See frontend/public/assets/*/CREDITS.md |

## Python and JavaScript libraries

`sgp4` (MIT), FastAPI (MIT), NumPy and SciPy (BSD), httpx (BSD), websockets (BSD), psutil (BSD), three.js (MIT), React (MIT),
@react-three/fiber and drei (MIT). See backend/requirements.txt and frontend/package.json.
