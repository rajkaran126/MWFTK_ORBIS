"""Procedurally build VYOMA's spacecraft models in Blender and export them as GLB.

Original work generated entirely by this script (no third-party meshes or textures).

Run (Blender 4.x):
    blender --background --factory-startup --python scripts/blender/build_spacecraft.py -- \
        --out frontend/public/assets/models [--previews assets/satellite_models/previews]

Outputs
    vyoma-primary.glb          primary spacecraft v2 (aluminium bus, gold MLI bands, camera, large HGA, bright arrays)
    secondary-rocket-body.glb  secondary object: spent upper stage (cylindrical, engine bell)

Conventions (documented for the simulator):
    * Units: metres, true physical size (the simulator always draws models at true size).
    * Blender +X = spacecraft forward / velocity direction; +Z = zenith. The glTF exporter converts to
      glTF's +Y-up, so in three.js: forward = +X, up = +Y.
    * Named nodes the simulator can address: "solar_wing_L", "solar_wing_R", "hga_dish",
      "thruster_main" (empty at the main nozzle exit, under the bus, pointing -Z / nadir), "rcs_*".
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


# ----------------------------------------------------------------------------- primary spacecraft (v2)
# Look matched to the user's reference render (Dec 2026): brushed-aluminium bus with panel seams and rivets, gold MLI
# bands top/bottom, gold propellant lines, large silver imaging camera, big parabolic dish on a mount, tall mast + GPS
# puck, bright blue solar arrays with silver cell grid and gold hinge brackets, silver nozzle underneath.
def bus_panel_texture(size=512):
    """Brushed aluminium with panel seams and rivet rows (base colour)."""
    def fn(u, v):
        base = 0.70 + 0.05 * math.sin(v * 900.0 + math.sin(u * 40.0) * 2.0)  # brushing streaks
        gu, gv = (u * 3) % 1.0, (v * 3) % 1.0
        if gu < 0.012 or gv < 0.012:            # panel seams
            return (0.22, 0.23, 0.25)
        du, dv = min(gu, 1 - gu), min(gv, 1 - gv)
        if (du < 0.05 or dv < 0.05) and ((u * 3 * 18) % 1.0 < 0.18 if dv < 0.05 else (v * 3 * 18) % 1.0 < 0.18):
            return (0.45, 0.46, 0.48)            # rivet rows just inside each seam
        return (base, base + 0.01, base + 0.03)
    return image("bus_panels", size, size, fn)


def bright_cells_texture(cols=20, rows=26):
    def fn(u, v):
        cu, cv = (u * cols) % 1.0, (v * rows) % 1.0
        if cu < 0.07 or cv < 0.07:               # silver busbars / cell gaps
            return (0.85, 0.87, 0.92)
        if (cv * 6) % 1.0 < 0.08:                 # fine fingers
            return (0.22, 0.34, 0.80)
        seed = int(u * cols) * 31 + int(v * rows) * 17
        tint = ((seed * 9301 + 49297) % 233280) / 233280 * 0.05
        return (0.04 + tint, 0.10 + tint, 0.48 + tint * 2)
    return image("solar_cells_bright", 1024, 1280, fn)


def grille_texture():
    def fn(u, v):
        return (0.02, 0.02, 0.025) if (u * 24) % 1.0 < 0.55 and (v * 24) % 1.0 < 0.55 else (0.35, 0.36, 0.38)
    return image("vent_grille", 128, 128, fn)


def pipe(name, pts, r, mat, parent):
    """Propellant line through points (straight runs + spherical elbows)."""
    for i in range(len(pts) - 1):
        (x0, y0, z0), (x1, y1, z1) = pts[i], pts[i + 1]
        d = (x1 - x0, y1 - y0, z1 - z0)
        L = math.sqrt(sum(c * c for c in d))
        rot = (0, 0, 0)
        if abs(d[0]) > 1e-6:
            rot = RY
        elif abs(d[1]) > 1e-6:
            rot = RX
        cyl(f"{name}_{i}", r, L, ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), mat, parent, rot=rot, verts=12)
    for i, q in enumerate(pts[1:-1]):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r * 1.25, location=q, segments=12, ring_count=8)
        o = bpy.context.active_object
        o.name = f"{name}_elbow_{i}"
        finish(o, mat, parent, smooth=True)


def parabolic_dish(name, radius, depth, loc, rot, mat, parent, rings=16, segs=64, thickness=0.012):
    """True paraboloid reflector z = depth * (r / radius)^2, opening toward local +Z."""
    import bmesh
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    rows = []
    for i in range(rings + 1):
        r = radius * i / rings
        z = depth * (r / radius) ** 2
        if i == 0:
            rows.append([bm.verts.new((0, 0, 0))])
            continue
        rows.append([bm.verts.new((r * math.cos(2 * math.pi * k / segs), r * math.sin(2 * math.pi * k / segs), z)) for k in range(segs)])
    for k in range(segs):
        bm.faces.new((rows[0][0], rows[1][k], rows[1][(k + 1) % segs]))
    for i in range(1, rings):
        for k in range(segs):
            bm.faces.new((rows[i][k], rows[i + 1][k], rows[i + 1][(k + 1) % segs], rows[i][(k + 1) % segs]))
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    o.location, o.rotation_euler = loc, rot
    finish(o, mat, parent, smooth=True)
    shell(o, thickness)
    return o


def build_primary():
    gold = material("mli_gold", (0.86, 0.62, 0.20), metallic=1.0, roughness=0.28,
                    normal_tex=mli_normal_texture(), normal_strength=0.7)
    alu = material("bus_aluminium", (1, 1, 1), metallic=0.85, roughness=0.32, base_tex=bus_panel_texture())
    silver = material("polished_silver", (0.88, 0.89, 0.91), metallic=1.0, roughness=0.12)
    satin = material("satin_aluminium", (0.78, 0.79, 0.81), metallic=1.0, roughness=0.3)
    dark = material("black_anodised", (0.03, 0.03, 0.035), metallic=0.4, roughness=0.4)
    goldpipe = material("gold_tubing", (0.95, 0.70, 0.30), metallic=1.0, roughness=0.18)
    cells = material("solar_cells", (1, 1, 1), metallic=0.55, roughness=0.12, base_tex=bright_cells_texture())
    panel_back = material("panel_substrate", (0.20, 0.21, 0.23), metallic=0.3, roughness=0.55)
    lens = material("lens_glass", (0.16, 0.08, 0.35), metallic=0.6, roughness=0.03)
    lens_inner = material("lens_inner", (0.01, 0.01, 0.02), metallic=0.0, roughness=0.3)
    grille = material("vent_grille", (1, 1, 1), metallic=0.6, roughness=0.4, base_tex=grille_texture())
    nozzle = material("nozzle_silver", (0.80, 0.80, 0.82), metallic=1.0, roughness=0.2)

    R = root("VYOMA_PRIMARY", {"vyoma_role": "primary", "units": "m", "forward": "+X",
                               "source": "scripts/blender/build_spacecraft.py (v2)"})
    W, D, H = 1.5, 1.5, 1.7  # bus x, y, z (m)

    # --- bus: aluminium panel box, gold MLI bands at top and bottom, decks
    box("bus_panels", (W, D, H * 0.72), (0, 0, 0), alu, R, bevel=0.02)
    box("mli_band_top", (W + 0.03, D + 0.03, H * 0.14), (0, 0, H * 0.43), gold, R, bevel=0.02)
    box("mli_band_bottom", (W + 0.03, D + 0.03, H * 0.14), (0, 0, -H * 0.43), gold, R, bevel=0.02)
    box("deck_top", (W + 0.06, D + 0.06, 0.04), (0, 0, H * 0.52), satin, R, bevel=0.01)
    box("deck_bottom", (W + 0.06, D + 0.06, 0.04), (0, 0, -H * 0.52), satin, R, bevel=0.01)
    # raised equipment panels / boxes on the faces
    box("equip_panel_fwd", (0.03, 0.55, 0.7), (W / 2 + 0.015, -0.42, 0.05), satin, R, bevel=0.008)
    box("vent_grille", (0.02, 0.32, 0.4), (W / 2 + 0.035, -0.42, 0.12), grille, R)
    box("equip_box_side", (0.45, 0.04, 0.35), (-0.2, D / 2 + 0.02, -0.25), satin, R, bevel=0.01)
    box("small_array_top", (0.38, 0.30, 0.02), (-0.35, 0.35, H * 0.55), cells, R)
    # gold propellant lines along the faces
    x = W / 2 + 0.03
    pipe("prop_line_a", [(x, 0.62, -0.6), (x, 0.62, 0.55), (x, 0.2, 0.55)], 0.018, goldpipe, R)
    pipe("prop_line_b", [(x, -0.68, -0.55), (x, -0.68, 0.45)], 0.014, goldpipe, R)
    pipe("prop_line_c", [(-0.5, D / 2 + 0.03, -0.6), (-0.5, D / 2 + 0.03, 0.5), (0.5, D / 2 + 0.03, 0.5)], 0.016, goldpipe, R)

    # --- imaging payload: large silver camera on the +X face + two small cameras
    cyl("camera_mount", 0.36, 0.08, (W / 2 + 0.04, 0.22, -0.1), satin, R, rot=RY, verts=48)
    cyl("camera_barrel", 0.30, 0.48, (W / 2 + 0.3, 0.22, -0.1), silver, R, rot=RY, verts=64)
    cyl("camera_ring", 0.315, 0.05, (W / 2 + 0.5, 0.22, -0.1), satin, R, rot=RY, verts=64)
    hood = cyl("camera_hood", 0.29, 0.2, (W / 2 + 0.63, 0.22, -0.1), silver, R, rot=RY, verts=64, cap=False)
    shell(hood, 0.02)
    cyl("camera_inner", 0.27, 0.02, (W / 2 + 0.53, 0.22, -0.1), lens_inner, R, rot=RY, verts=64)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.2, location=(W / 2 + 0.55, 0.22, -0.1), segments=48, ring_count=24)
    o = bpy.context.active_object
    o.name = "camera_lens"
    o.scale = (0.25, 1, 1)
    bpy.ops.object.transform_apply(scale=True)
    finish(o, lens, R, smooth=True)
    for i, (y, z) in enumerate(((-0.12, 0.42), (0.55, -0.55))):
        box(f"aux_camera_body_{i}", (0.16, 0.16, 0.16), (W / 2 + 0.08, y, z), dark, R, bevel=0.015)
        cyl(f"aux_camera_lens_{i}", 0.05, 0.04, (W / 2 + 0.18, y, z), lens, R, rot=RY, verts=24)

    # --- solar wings along +-Y: yoke with braces + 3 bright panels each
    for side, sy in (("L", 1), ("R", -1)):
        wing = empty(f"solar_wing_{side}", (0, sy * D / 2, 0), R)
        cyl(f"yoke_{side}", 0.035, 0.7, (0, sy * 0.35, 0), satin, wing, rot=RX)
        cyl(f"drive_{side}", 0.1, 0.14, (0, sy * 0.07, 0), dark, wing, rot=RX)
        for i in range(3):
            y = sy * (1.05 + i * 1.32)
            box(f"panel_{side}{i}", (1.62, 1.28, 0.035), (0, y, 0), panel_back, wing, bevel=0.004)
            box(f"frame_{side}{i}", (1.66, 1.30, 0.012), (0, y, -0.012), satin, wing)
            box(f"cells_{side}{i}", (1.56, 1.22, 0.004), (0, y, 0.02), cells, wing)
            for j, dx in enumerate((-0.82, 0.82)):  # gold hinge brackets at panel corners
                box(f"bracket_{side}{i}{j}", (0.06, 0.08, 0.05), (dx, y - sy * 0.62, 0), goldpipe, wing, bevel=0.005)
        for i in range(2):
            cyl(f"hinge_{side}{i}", 0.016, 1.62, (0, sy * (1.71 + i * 1.32), 0), satin, wing, rot=RY, verts=12)

    # --- high-gain antenna: gimbal mount + large silver parabolic dish with ribs, feed tripod
    cyl("hga_mast", 0.06, 0.45, (0.2, -0.15, H * 0.52 + 0.22), satin, R)
    box("hga_gimbal", (0.18, 0.18, 0.14), (0.2, -0.15, H * 0.52 + 0.48), dark, R, bevel=0.015)
    dish_c = (0.2, -0.15, H * 0.52 + 0.62)
    dish_rot = (math.radians(-30), math.radians(22), 0)
    parabolic_dish("hga_dish", 0.8, 0.26, dish_c, dish_rot, silver, R)
    import mathutils
    rmat = mathutils.Euler(dish_rot).to_matrix()
    c = mathutils.Vector(dish_c)
    bpy.ops.mesh.primitive_torus_add(major_radius=0.8, minor_radius=0.018, location=c + rmat @ mathutils.Vector((0, 0, 0.26)),
                                     rotation=dish_rot, major_segments=64, minor_segments=8)
    finish(bpy.context.active_object, satin, R, smooth=True)
    bpy.context.active_object.name = "hga_rim"
    feed = c + rmat @ mathutils.Vector((0, 0, 0.62))  # focal point f = r^2 / (4 depth)
    for k in range(3):  # feed support struts from the rim to the focus
        a_ = 2 * math.pi * k / 3
        rim = c + rmat @ mathutils.Vector((0.78 * math.cos(a_), 0.78 * math.sin(a_), 0.25))
        mid, d = (rim + feed) / 2, feed - rim
        bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.012, depth=d.length, location=mid)
        st = bpy.context.active_object
        st.name = f"hga_strut_{k}"
        st.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
        finish(st, satin, R)
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.06, depth=0.14, location=feed, rotation=dish_rot)
    finish(bpy.context.active_object, silver, R, smooth=True)
    bpy.context.active_object.name = "hga_feed"

    # --- tall antenna mast + GPS puck
    cyl("comm_mast", 0.028, 1.5, (-0.45, 0.45, H * 0.52 + 0.75), satin, R, verts=12)
    cyl("comm_mast_tip", 0.03, 0.08, (-0.45, 0.45, H * 0.52 + 1.52), silver, R, verts=12)
    cyl("gps_post", 0.04, 0.28, (-0.5, -0.45, H * 0.52 + 0.14), satin, R, verts=16)
    cyl("gps_puck", 0.14, 0.08, (-0.5, -0.45, H * 0.52 + 0.32), silver, R, verts=40)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.14, location=(-0.5, -0.45, H * 0.52 + 0.36), segments=32, ring_count=12)
    o = bpy.context.active_object
    o.name = "gps_dome"
    o.scale = (1, 1, 0.45)
    bpy.ops.object.transform_apply(scale=True)
    finish(o, silver, R, smooth=True)
    for i, (sx, sy) in enumerate(((0.55, 0.55), (-0.6, -0.1))):
        cyl(f"star_tracker_{i}", 0.07, 0.16, (sx, sy, H * 0.52 + 0.08), dark, R, verts=24)

    # --- main engine: silver nozzle under the bus (thrust along +Z), sensor pods, RCS
    box("engine_mount", (0.4, 0.4, 0.12), (0, 0, -H * 0.52 - 0.08), satin, R, bevel=0.01)
    bell = cyl("main_engine_bell", 0.10, 0.36, (0, 0, -H * 0.52 - 0.32), nozzle, R, r2=0.24, cap=False, verts=48)
    bell.rotation_euler = (math.pi, 0, 0)
    shell(bell, 0.008)
    empty("thruster_main", (0, 0, -H * 0.52 - 0.5), R, rot=(math.pi, 0, 0))
    for i, (sx, sy) in enumerate(((0.45, 0.45), (-0.45, -0.45))):
        box(f"sensor_pod_{i}", (0.22, 0.22, 0.14), (sx, sy, -H * 0.52 - 0.1), satin, R, bevel=0.012)
    for i, (sx, sy) in enumerate(((1, 1), (1, -1), (-1, 1), (-1, -1))):
        base = (sx * (W / 2 - 0.08), sy * (D / 2 - 0.08), -H * 0.52 - 0.05)
        cyl(f"rcs_nozzle_{i}", 0.03, 0.08, base, nozzle, R, r2=0.015, cap=False, verts=12)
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


def preview(r, filename, dist, hero=False):
    """Cycles preview. hero=True: composition matched to the reference (Earth below, stars, low camera, strong sun).
    The Earth sphere and stars are preview-only and are NOT part of the exported model."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 128 if hero else 48
    if hasattr(scene.cycles, "use_denoising"):
        scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = (1448, 1086) if hero else (960, 600)
    scene.render.film_transparent = False
    world = bpy.data.worlds.new("space")
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes["Background"]
    bg.inputs["Color"].default_value = (0.002, 0.003, 0.006, 1)
    if hero:  # camera rays see a star field; reflection rays see a soft environment (Earth glow below, grey sky)
        lp = nt.nodes.new("ShaderNodeLightPath")
        env = nt.nodes.new("ShaderNodeBackground")
        grad_tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        env_ramp = nt.nodes.new("ShaderNodeValToRGB")
        env_ramp.color_ramp.elements[0].position = 0.35
        env_ramp.color_ramp.elements[0].color = (0.10, 0.22, 0.55, 1)   # earthshine below
        env_ramp.color_ramp.elements[1].position = 0.6
        env_ramp.color_ramp.elements[1].color = (0.30, 0.32, 0.36, 1)   # neutral above
        maprange = nt.nodes.new("ShaderNodeMapRange")
        maprange.inputs["From Min"].default_value = -1.0
        nt.links.new(grad_tc.outputs["Generated"], sep.inputs["Vector"])
        nt.links.new(grad_tc.outputs["Normal"], sep.inputs["Vector"])
        nt.links.new(sep.outputs["Z"], maprange.inputs["Value"])
        nt.links.new(maprange.outputs["Result"], env_ramp.inputs["Fac"])
        nt.links.new(env_ramp.outputs["Color"], env.inputs["Color"])
        env.inputs["Strength"].default_value = 0.9
        mix = nt.nodes.new("ShaderNodeMixShader")
        out = nt.nodes["World Output"]
        nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
        nt.links.new(env.outputs["Background"], mix.inputs[1])
        nt.links.new(bg.outputs["Background"], mix.inputs[2])
        nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
        tc = nt.nodes.new("ShaderNodeTexCoord")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 900.0
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.72
        ramp.color_ramp.elements[0].color = (0.002, 0.003, 0.006, 1)
        ramp.color_ramp.elements[1].position = 0.78
        ramp.color_ramp.elements[1].color = (0.9, 0.92, 1.0, 1)
        nt.links.new(tc.outputs["Generated"], noise.inputs["Vector"])
        nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    scene.world = world
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 6.5 if hero else 4.5
    sun.data.angle = math.radians(0.6)
    if hero:
        import mathutils
        sun.rotation_euler = mathutils.Vector((0.75, -0.15, 0.65)).to_track_quat("Z", "Y").to_euler()  # sun front-upper-left
    else:
        sun.rotation_euler = (math.radians(50), math.radians(-20), math.radians(35))
    scene.collection.objects.link(sun)
    fill = bpy.data.objects.new("earthshine", bpy.data.lights.new("earthshine", "SUN"))
    fill.data.energy = 1.0 if hero else 0.6
    fill.data.color = (0.45, 0.6, 1.0)
    fill.rotation_euler = (math.radians(-120), 0, math.radians(-140))
    scene.collection.objects.link(fill)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.lens = 35 if hero else 50
    scene.collection.objects.link(cam)
    track = cam.constraints.new("TRACK_TO")
    track.target = r
    if hero:
        cam.location = (dist * 0.95, -dist * 0.55, -dist * 0.12)  # slightly below, looking up past the camera face
        for w in ("solar_wing_L", "solar_wing_R"):  # preview only: turn the arrays (beta) so the cells face the viewer
            if w in bpy.data.objects:
                bpy.data.objects[w].rotation_euler = (0, math.radians(78), 0)
        earth_tex = Path("frontend/public/assets/earth/day.jpg").resolve()
        bpy.ops.mesh.primitive_uv_sphere_add(radius=120, location=(-40, 35, -128), segments=128, ring_count=64)
        earth = bpy.context.active_object
        earth.name = "preview_earth"
        em = bpy.data.materials.new("preview_earth")
        if hasattr(em, "use_nodes") and not em.use_nodes:
            em.use_nodes = True
        bsdf = em.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Roughness"].default_value = 0.7
        if earth_tex.exists():
            t = em.node_tree.nodes.new("ShaderNodeTexImage")
            t.image = bpy.data.images.load(str(earth_tex))
            em.node_tree.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
        else:
            bsdf.inputs["Base Color"].default_value = (0.05, 0.15, 0.45, 1)
        earth.data.materials.append(em)
        for p in earth.data.polygons:
            p.use_smooth = True
        earth.rotation_euler = (math.radians(90), 0, math.radians(75))  # equator (ocean, clouds) on top, toward the camera
        bpy.ops.mesh.primitive_uv_sphere_add(radius=121.6, location=(-40, 35, -128), segments=128, ring_count=64)
        atm = bpy.context.active_object
        atm.name = "preview_atmosphere"
        am = bpy.data.materials.new("preview_atmosphere")
        if hasattr(am, "use_nodes") and not am.use_nodes:
            am.use_nodes = True
        ant = am.node_tree
        for n in list(ant.nodes):
            if n.type != "OUTPUT_MATERIAL":
                ant.nodes.remove(n)
        lw = ant.nodes.new("ShaderNodeLayerWeight")
        lw.inputs["Blend"].default_value = 0.06
        emi = ant.nodes.new("ShaderNodeEmission")
        emi.inputs["Color"].default_value = (0.25, 0.55, 1.0, 1)
        emi.inputs["Strength"].default_value = 0.8
        tr = ant.nodes.new("ShaderNodeBsdfTransparent")
        mx = ant.nodes.new("ShaderNodeMixShader")
        ant.links.new(lw.outputs["Facing"], mx.inputs["Fac"])
        ant.links.new(tr.outputs["BSDF"], mx.inputs[1])
        ant.links.new(emi.outputs["Emission"], mx.inputs[2])
        ant.links.new(mx.outputs["Shader"], ant.nodes["Material Output"].inputs["Surface"])
        atm.data.materials.append(am)
        for p in atm.data.polygons:
            p.use_smooth = True
    else:
        cam.location = (dist * 0.75, -dist * 0.85, dist * 0.45)
    scene.camera = cam
    scene.render.filepath = str(Path(PREVIEWS).resolve() / filename)
    bpy.ops.render.render(write_still=True)
    print(f"[vyoma] preview {scene.render.filepath}")


ONLY = arg("--only")  # "primary" | "secondary" | None (both)
for key, build, glb, png, dist in (("primary", build_primary, "vyoma-primary.glb", "vyoma-primary.png", 11),
                                   ("secondary", build_secondary, "secondary-rocket-body.glb", "secondary-rocket-body.png", 15)):
    if ONLY and ONLY != key:
        continue
    reset_scene()
    r = build()
    export(r, glb)  # exported BEFORE any preview-only objects (Earth, stars) are added
    if PREVIEWS:
        Path(PREVIEWS).mkdir(parents=True, exist_ok=True)
        preview(r, png, dist, hero=(key == "primary"))
print("[vyoma] done")
