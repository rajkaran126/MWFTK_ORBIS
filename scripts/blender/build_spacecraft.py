"""Procedurally build VYOMA's spacecraft models in Blender and export them as GLB.

Original work generated entirely by this script (no third-party meshes or textures).

Run (Blender 4.x):
    blender --background --factory-startup --python scripts/blender/build_spacecraft.py -- \
        --out frontend/public/assets/models [--previews assets/satellite_models/previews]

Outputs
    vyoma-primary.glb          primary spacecraft (box bus, gold MLI, two solar wings, HGA, thrusters)
    secondary-rocket-body.glb  secondary object: spent upper stage (cylindrical, engine bell)

Conventions (documented for the simulator):
    * Units: metres, true physical size (the simulator enlarges them for inspection and labels that).
    * Blender +X = spacecraft forward / velocity direction; +Z = zenith. The glTF exporter converts to
      glTF's +Y-up, so in three.js: forward = +X, up = +Y.
    * Named nodes the simulator can address: "solar_wing_L", "solar_wing_R", "hga_dish",
      "thruster_main" (empty at the main nozzle exit, pointing -X), "rcs_*".
"""
import math
import random
import sys
from pathlib import Path

import bpy

# ----------------------------------------------------------------------------- CLI
argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
def arg(name, default=None):
    return argv[argv.index(name) + 1] if name in argv else default

OUT = Path(arg("--out", "frontend/public/assets/models")).resolve()
PREVIEWS = arg("--previews")
OUT.mkdir(parents=True, exist_ok=True)
random.seed(42)  # reproducible textures


# ----------------------------------------------------------------------------- scene helpers
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"


def bsdf_input(bsdf, *names):
    for n in names:
        if n in bsdf.inputs:
            return bsdf.inputs[n]
    return None


def material(name, color, metallic=0.0, roughness=0.5, base_tex=None, normal_tex=None, normal_strength=1.0):
    m = bpy.data.materials.new(name)
    if hasattr(m, "use_nodes") and not m.use_nodes:
        m.use_nodes = True  # always on (and deprecated) in Blender 5+
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if base_tex is not None:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = base_tex
        nt.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
    if normal_tex is not None:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = normal_tex
        t.image.colorspace_settings.name = "Non-Color"
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = normal_strength
        nt.links.new(t.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf_input(bsdf, "Normal"))
    return m


def image(name, w, h, fn):
    """Create a packed image; fn(u, v) -> (r, g, b)."""
    img = bpy.data.images.new(name, w, h, alpha=False)
    px = [0.0] * (w * h * 4)
    for y in range(h):
        for x in range(w):
            r, g, b = fn(x / w, y / h)
            i = (y * w + x) * 4
            px[i], px[i + 1], px[i + 2], px[i + 3] = r, g, b, 1.0
    img.pixels.foreach_set(px)
    img.pack()
    return img


def solar_cells_texture(cols=6, rows=10):
    def fn(u, v):
        cu, cv = (u * cols) % 1.0, (v * rows) % 1.0
        if cu < 0.04 or cv < 0.04:  # silver interconnect grid
            return (0.62, 0.64, 0.68)
        # faint horizontal fingers + slight per-cell tint variation
        seed = int(u * cols) * 31 + int(v * rows) * 17
        tint = ((seed * 9301 + 49297) % 233280) / 233280 * 0.03
        finger = 0.035 if (cv * 14) % 1.0 < 0.08 else 0.0
        return (0.02 + tint + finger, 0.05 + tint + finger, 0.16 + tint + finger * 2)
    return image("solar_cells", 384, 512, fn)


def mli_normal_texture(size=256):
    """Crinkled multi-layer-insulation foil: random ridges -> tangent-space normal map."""
    waves = [(random.uniform(4, 22), random.uniform(0, 2 * math.pi), random.uniform(0, 2 * math.pi),
              random.uniform(0.3, 1.0)) for _ in range(14)]
    def height(u, v):
        h = 0.0
        for f, ang, ph, a in waves:
            h += a * abs(math.sin(f * (u * math.cos(ang) + v * math.sin(ang)) * 2 * math.pi + ph))
        return h
    e = 1.0 / size
    def fn(u, v):
        dx = (height(u + e, v) - height(u - e, v)) * 0.9
        dy = (height(u, v + e) - height(u, v - e)) * 0.9
        n = (-dx, -dy, 1.0)
        l = math.sqrt(sum(c * c for c in n))
        return tuple(c / l * 0.5 + 0.5 for c in n)
    return image("mli_normal", size, size, fn)


def finish(obj, mat, parent, bevel=0.0, smooth=False):
    if mat:
        obj.data.materials.append(mat)
    if bevel:
        mod = obj.modifiers.new("bevel", "BEVEL")
        mod.width = bevel
        mod.segments = 2
        mod.limit_method = "ANGLE"
    if smooth:
        for p in obj.data.polygons:
            p.use_smooth = True
    obj.parent = parent
    return obj


def box(name, size, loc, mat, parent, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    return finish(o, mat, parent, bevel)


def cyl(name, r, depth, loc, mat, parent, rot=(0, 0, 0), verts=32, r2=None, cap=True):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=depth, location=loc, rotation=rot,
                                            end_fill_type="NGON" if cap else "NOTHING")
    else:
        bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r, radius2=r2, depth=depth, location=loc,
                                        rotation=rot, end_fill_type="NGON" if cap else "NOTHING")
    o = bpy.context.active_object
    o.name = name
    return finish(o, mat, parent, smooth=True)


def shell(obj, thickness):
    mod = obj.modifiers.new("solidify", "SOLIDIFY")
    mod.thickness = thickness
    return obj


def empty(name, loc, parent, rot=(0, 0, 0)):
    o = bpy.data.objects.new(name, None)
    o.empty_display_type = "SINGLE_ARROW"
    o.location = loc
    o.rotation_euler = rot
    o.parent = parent
    bpy.context.scene.collection.objects.link(o)
    return o


def root(name, props):
    o = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(o)
    for k, v in props.items():
        o[k] = v  # exported as glTF "extras"
    return o


RY = (0, math.pi / 2, 0)   # rotate cylinder axis Z -> X
RX = (math.pi / 2, 0, 0)   # rotate cylinder axis Z -> Y


# ----------------------------------------------------------------------------- primary spacecraft
def build_primary():
    gold = material("mli_gold", (0.83, 0.58, 0.18), metallic=1.0, roughness=0.32,
                    normal_tex=mli_normal_texture(), normal_strength=0.6)
    silver = material("aluminium", (0.80, 0.81, 0.83), metallic=1.0, roughness=0.28)
    white = material("white_paint", (0.86, 0.86, 0.84), roughness=0.55)
    dark = material("black_anodised", (0.03, 0.03, 0.035), metallic=0.4, roughness=0.45)
    cells = material("solar_cells", (1, 1, 1), metallic=0.3, roughness=0.22, base_tex=solar_cells_texture())
    panel_back = material("panel_substrate", (0.18, 0.19, 0.2), metallic=0.2, roughness=0.6)
    nozzle = material("niobium_nozzle", (0.32, 0.3, 0.28), metallic=1.0, roughness=0.42)

    R = root("VYOMA_PRIMARY", {"vyoma_role": "primary", "units": "m", "forward": "+X",
                               "source": "scripts/blender/build_spacecraft.py"})

    # Bus with gold MLI and aluminium decks
    box("bus_mli", (1.6, 1.2, 1.2), (0, 0, 0), gold, R, bevel=0.035)
    box("deck_top", (1.64, 1.24, 0.04), (0, 0, 0.62), silver, R, bevel=0.01)
    box("deck_bottom", (1.64, 1.24, 0.04), (0, 0, -0.62), silver, R, bevel=0.01)
    for sx in (-1, 1):  # radiator panels on ±X faces
        box(f"radiator_{'fwd' if sx > 0 else 'aft'}", (0.02, 0.9, 0.9), (sx * 0.81, 0, 0), white, R)

    # Solar wings along ±Y: yoke + 3 panels each
    for side, sy in (("L", 1), ("R", -1)):
        wing = empty(f"solar_wing_{side}", (0, sy * 0.6, 0), R)
        cyl(f"yoke_{side}", 0.035, 0.75, (0, sy * 0.375, 0), silver, wing, rot=RX)
        cyl(f"drive_{side}", 0.09, 0.12, (0, sy * 0.06, 0), dark, wing, rot=RX)
        for i in range(3):
            y = sy * (0.85 + i * 1.07)
            box(f"panel_{side}{i}", (1.15, 1.02, 0.03), (0, y, 0), panel_back, wing)  # substrate (edges/back)
            box(f"cells_{side}{i}", (1.1, 0.97, 0.004), (0, y, 0.017), cells, wing)
        for i in range(2):  # hinge bars between panels
            cyl(f"hinge_{side}{i}", 0.015, 1.15, (0, sy * (1.385 + i * 1.07), 0), silver, wing, rot=RY)

    # High-gain antenna on a boom above the top deck
    cyl("hga_boom", 0.03, 0.55, (0.35, 0, 0.9), silver, R)
    dish = cyl("hga_dish", 0.06, 0.16, (0.35, 0, 1.22), white, R, r2=0.48, cap=False, verts=48)  # opens toward +Z
    shell(dish, 0.012)
    cyl("hga_feed", 0.02, 0.3, (0.35, 0, 1.33), dark, R)
    cyl("hga_subreflector", 0.07, 0.02, (0.35, 0, 1.48), white, R)

    # Main engine on the aft face + thruster marker
    cyl("main_engine_bell", 0.2, 0.34, (-0.98, 0, 0), nozzle, R, rot=RY, r2=0.09, cap=False, verts=40)
    shell(bpy.data.objects["main_engine_bell"], 0.008)
    cyl("main_engine_throat", 0.1, 0.1, (-0.86, 0, 0), dark, R, rot=RY)
    empty("thruster_main", (-1.16, 0, 0), R, rot=(0, -math.pi / 2, 0))

    # RCS quads at the four aft corners
    for i, (sy, sz) in enumerate(((1, 1), (1, -1), (-1, 1), (-1, -1))):
        base = (-0.74, sy * 0.56, sz * 0.56)
        box(f"rcs_block_{i}", (0.1, 0.1, 0.1), base, dark, R, bevel=0.01)
        cyl(f"rcs_nozzle_{i}", 0.03, 0.07, (base[0] - 0.08, base[1], base[2]), nozzle, R, rot=RY, r2=0.015, cap=False)

    # Payload: forward-looking instrument + star trackers + whip antennas
    cyl("instrument_barrel", 0.2, 0.35, (0.98, 0.15, -0.2), dark, R, rot=RY)
    cyl("instrument_lens", 0.16, 0.02, (1.16, 0.15, -0.2), material("lens", (0.02, 0.05, 0.12), metallic=0.0, roughness=0.05), R, rot=RY)
    for i, sy in enumerate((0.35, -0.35)):
        cyl(f"star_tracker_{i}", 0.06, 0.16, (-0.3, sy, 0.72), dark, R)
        cyl(f"star_baffle_{i}", 0.08, 0.1, (-0.3, sy, 0.82), dark, R, r2=0.06, cap=False)
    for i, (sx, sy) in enumerate(((0.6, 0.5), (-0.6, -0.5))):
        cyl(f"whip_antenna_{i}", 0.006, 0.6, (sx, sy, -0.95), silver, R)
    return R


# ----------------------------------------------------------------------------- secondary object
def build_secondary():
    white = material("rb_white", (0.82, 0.82, 0.8), roughness=0.6)
    band = material("rb_band", (0.08, 0.08, 0.09), roughness=0.5)
    silver = material("rb_aluminium", (0.7, 0.71, 0.72), metallic=1.0, roughness=0.38)
    soot = material("rb_soot", (0.12, 0.1, 0.09), metallic=0.6, roughness=0.65)

    R = root("VYOMA_SECONDARY", {"vyoma_role": "secondary", "object_class": "rocket_body", "units": "m",
                                 "forward": "+X", "source": "scripts/blender/build_spacecraft.py"})
    # Spent upper stage: ~2.4 m diameter, ~6 m long, axis along X
    cyl("tank_body", 1.2, 4.6, (0, 0, 0), white, R, rot=RY, verts=64)
    for i, x in enumerate((-1.9, 0.0, 1.9)):
        cyl(f"band_{i}", 1.215, 0.18, (x, 0, 0), band, R, rot=RY, verts=64)
    cyl("forward_dome", 1.2, 0.7, (2.65, 0, 0), silver, R, rot=RY, r2=0.55, verts=64)
    cyl("payload_adapter_ring", 0.55, 0.1, (3.05, 0, 0), band, R, rot=RY, verts=48)
    cyl("aft_skirt", 1.2, 0.5, (-2.55, 0, 0), silver, R, rot=RY, r2=1.0, cap=False, verts=64)
    shell(bpy.data.objects["aft_skirt"], 0.02)
    cyl("thrust_structure", 0.55, 0.4, (-2.9, 0, 0), soot, R, rot=RY, r2=0.35)
    bell = cyl("engine_bell", 0.85, 1.3, (-3.65, 0, 0), soot, R, rot=RY, r2=0.3, cap=False, verts=64)
    shell(bell, 0.02)
    for i in range(4):  # ullage motors around the aft skirt
        a = i * math.pi / 2 + math.pi / 4
        cyl(f"ullage_{i}", 0.12, 0.7, (-2.2, 1.27 * math.cos(a), 1.27 * math.sin(a)), band, R, rot=RY)
    return R


# ----------------------------------------------------------------------------- export + preview
def select_tree(r):
    bpy.ops.object.select_all(action="DESELECT")
    for o in [r, *r.children_recursive]:
        o.select_set(True)
    bpy.context.view_layer.objects.active = r


def export(r, filename):
    select_tree(r)
    path = OUT / filename
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True,
                              export_apply=True, export_extras=True, export_yup=True)
    print(f"[vyoma] exported {path} ({path.stat().st_size / 1024:.0f} KiB)")


def preview(r, filename, dist):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 48
    scene.render.resolution_x, scene.render.resolution_y = 960, 600
    scene.render.film_transparent = False
    world = bpy.data.worlds.new("space")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.004, 0.005, 0.008, 1)
    scene.world = world
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 4.5
    sun.rotation_euler = (math.radians(50), math.radians(-20), math.radians(35))
    scene.collection.objects.link(sun)
    fill = bpy.data.objects.new("earthshine", bpy.data.lights.new("earthshine", "SUN"))
    fill.data.energy = 0.6
    fill.data.color = (0.45, 0.6, 1.0)
    fill.rotation_euler = (math.radians(-120), 0, math.radians(-140))
    scene.collection.objects.link(fill)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.lens = 50
    cam.location = (dist * 0.75, -dist * 0.85, dist * 0.45)
    track = cam.constraints.new("TRACK_TO")
    track.target = r
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.filepath = str(Path(PREVIEWS).resolve() / filename)
    bpy.ops.render.render(write_still=True)
    print(f"[vyoma] preview {scene.render.filepath}")


for build, glb, png, dist in ((build_primary, "vyoma-primary.glb", "vyoma-primary.png", 11),
                              (build_secondary, "secondary-rocket-body.glb", "secondary-rocket-body.png", 15)):
    reset_scene()
    r = build()
    export(r, glb)
    if PREVIEWS:
        Path(PREVIEWS).mkdir(parents=True, exist_ok=True)
        preview(r, png, dist)
print("[vyoma] done")
