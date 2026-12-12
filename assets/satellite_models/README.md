# Spacecraft models

Original models, generated entirely by [`scripts/blender/build_spacecraft.py`](../../scripts/blender/build_spacecraft.py)
(no third-party meshes or textures). Rebuild:

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --factory-startup --python scripts\blender\build_spacecraft.py -- --out frontend\public\assets\models --previews assets\satellite_models\previews
```

| File (served from `/assets/models/`) | Object | Size | Notes |
|---|---|---|---|
| `vyoma-primary.glb` (~360 KiB) | VYOMA-1 primary spacecraft | bus 1.6 × 1.2 × 1.2 m, span ≈ 9 m | gold MLI (procedural normal map), 2 × 3 solar panels, HGA, main engine, 4 RCS, instrument, star trackers |
| `secondary-rocket-body.glb` (~100 KiB) | spent upper stage (secondary object) | Ø 2.4 m × ≈ 7.5 m | banded tank, dome + adapter, engine bell, ullage motors |

Conventions: metres at true scale; glTF +Y up; spacecraft forward/velocity = +X. Addressable nodes:
`solar_wing_L`, `solar_wing_R`, `hga_dish`, `thruster_main` (empty at the main nozzle exit, pointing −X), `rcs_*`.
Root nodes carry glTF extras (`vyoma_role`, `units`, `forward`, `source`).

When the simulator enlarges models for inspection it must label them "not to scale".
Previews (Cycles CPU renders) are in `previews/`.
