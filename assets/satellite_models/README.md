# Spacecraft models

Original models, generated entirely by [`scripts/blender/build_spacecraft.py`](../../scripts/blender/build_spacecraft.py)
(no third-party meshes or textures). Rebuild:

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --factory-startup --python scripts\blender\build_spacecraft.py -- --out frontend\public\assets\models --previews assets\satellite_models\previews
```

| File (served from `/assets/models/`) | Object | Size | Notes |
|---|---|---|---|
| `orbis-primary.glb` (~990 KiB) | ORBIS-1 primary spacecraft (v2, look matched to the team's reference render) | bus 1.5 × 1.5 × 1.7 m, span ≈ 9.6 m | brushed-aluminium panels with seams and rivets, gold MLI bands, gold propellant lines, vent grille; large silver imaging camera with coated lens and 2 auxiliary cameras; 1.6 m parabolic HGA with rim, gimbal and feed struts; comms mast and GPS puck; 2 × 3 bright solar panels (fine cell grid, silver frames, gold hinge brackets); silver main nozzle under the bus, RCS, sensor pods, star trackers |
| `secondary-rocket-body.glb` (~100 KiB) | spent upper stage (secondary object) | Ø 2.4 m × ≈ 7.5 m | banded tank, dome + adapter, engine bell, ullage motors |

Conventions: metres at true scale; glTF +Y up; spacecraft forward/velocity = +X. Addressable nodes:
`solar_wing_L`, `solar_wing_R`, `hga_dish`, `thruster_main` (empty at the main nozzle exit, under the bus, pointing −Z / nadir), `rcs_*`.
Root nodes carry glTF extras (`orbis_role`, `units`, `forward`, `source`).

The simulator always draws models at true size (distant objects become fixed-size markers).
Previews (Cycles CPU renders) are in `previews/`. The primary's preview adds a preview-only Earth (NASA Blue Marble
texture from `frontend/public/assets/earth/`), atmosphere rim and star field; those are not part of the exported model.
Rebuild only the primary: add `--only primary` to the command above.
