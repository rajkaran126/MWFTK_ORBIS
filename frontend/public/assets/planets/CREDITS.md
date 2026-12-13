# Sun, Moon and planet credits

The `.glb` models are built by `scripts/blender/build_planets.py` (Blender 5.3): plain spheres (plus Saturn's ring) with
the maps below embedded unmodified.

**Solar System Scope** textures, https://www.solarsystemscope.com/textures/ , licence
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Their page states they are based on NASA elevation and imagery
data, with colours tuned to true-colour photos from Messenger, Viking, Cassini and the Hubble Space Telescope.
Downloaded 2026-12-13 from `https://www.solarsystemscope.com/textures/download/<file>`:

| Model | Source file | Size | Bytes |
|---|---|---|---|
| `sun.glb` | `2k_sun.jpg` | 2048×1024 | 822,427 |
| `mercury.glb` | `2k_mercury.jpg` | 2048×1024 | 872,555 |
| `venus.glb` | `2k_venus_atmosphere.jpg` | 2048×1024 | 229,696 |
| `mars.glb` | `2k_mars.jpg` | 2048×1024 | 750,547 |
| `jupiter.glb` | `2k_jupiter.jpg` | 2048×1024 | 498,976 |
| `saturn.glb` | `2k_saturn.jpg` | 2048×1024 | 199,916 |
| `saturn.glb` (ring) | `2k_saturn_ring_alpha.png` | 2048×125 | 12,119 |
| `uranus.glb` | `2k_uranus.jpg` | 2048×1024 | 77,751 |
| `neptune.glb` | `2k_neptune.jpg` | 2048×1024 | 241,580 |

`moon.glb` uses `../moon/lroc_color_2k.jpg`. Credit: **NASA's Scientific Visualization Studio** (see `../moon/CREDITS.md`).

Positions: JPL "Approximate Positions of the Planets" (https://ssd.jpl.nasa.gov/planets/approx_pos.html).
Pole directions: NASA NAIF `pck00011.tpc`.
