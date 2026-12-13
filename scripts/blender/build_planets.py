"""Build the solar-system GLBs (Sun, Moon, planets) from real equirectangular maps.

    blender --background --factory-startup --python scripts/blender/build_planets.py -- \
        --textures <folder with the 2k_*.jpg/png maps> --out frontend/public/assets/planets --previews <folder>

Sources and licences: frontend/public/assets/planets/CREDITS.md. The textures are embedded unmodified.
Equatorial radius 1. In the exported glTF: +Y = north pole, +X = longitude 0 (map centre), as three.js spheres.
"""
import argparse
import math
import os
import sys

import bpy

MOON_MAP = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "public", "assets", "moon", "lroc_color_2k.jpg")
# body: (texture, polar/equatorial radius ratio from the NASA planetary fact sheets)
BODIES = {
    "sun": ("2k_sun.jpg", 1.0), "moon": (MOON_MAP, 1.0), "mercury": ("2k_mercury.jpg", 1.0),
    "venus": ("2k_venus_atmosphere.jpg", 1.0), "mars": ("2k_mars.jpg", 0.9941), "jupiter": ("2k_jupiter.jpg", 0.9351),
    "saturn": ("2k_saturn.jpg", 0.9020), "uranus": ("2k_uranus.jpg", 0.9771), "neptune": ("2k_neptune.jpg", 0.9829),
}
# Ring strip extent in Saturn radii (60268 km), fitted to the B-ring edge (117580 km), Encke gap (133589 km)
# and A-ring edge (136775 km) visible in the texture: 69675 to 141027 km.
RING_IN, RING_OUT = 69675 / 60268, 141027 / 60268


def mesh_object(name, verts, faces, uvs, mat, normals=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    layer = me.uv_layers.new(name="UVMap")
    for loop in me.loops:
        layer.data[loop.index].uv = uvs[loop.vertex_index]
    me.materials.append(mat)
    me.shade_smooth()
    if normals:
        me.normals_split_custom_set_from_vertices(normals)  # exact: averaging would leave a visible line at the seam
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


def sphere(name, polar, mat, nu=64, nv=32):
    """UV sphere with a duplicated seam column, so the map wraps without a smeared strip."""
    verts, uvs, faces, normals = [], [], [], []
    for j in range(nv + 1):
        lat = math.pi * (j / nv - 0.5)
        for i in range(nu + 1):
            lon = 2 * math.pi * (i / nu - 0.5)
            verts.append((math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), polar * math.sin(lat)))
            x, y, z = verts[-1]
            s = math.sqrt(x * x + y * y + (z / polar**2) ** 2)
            normals.append((x / s, y / s, z / polar**2 / s))
            uvs.append((i / nu, j / nv))
    w = nu + 1
    for j in range(nv):
        for i in range(nu):
            a, b, c, d = j * w + i, j * w + i + 1, (j + 1) * w + i + 1, (j + 1) * w + i
            faces.append((a, c, d) if j == 0 else (a, b, c) if j == nv - 1 else (a, b, c, d))
    return mesh_object(name, verts, faces, uvs, mat, normals)


def ring(name, mat, n=128):
    verts, uvs = [], []
    for i in range(n + 1):
        a = 2 * math.pi * i / n
        for r, u in ((RING_IN, 0.0), (RING_OUT, 1.0)):
            verts.append((r * math.cos(a), r * math.sin(a), 0.0))
            uvs.append((u, 0.5))
    return mesh_object(name, verts, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(n)], uvs, mat)


def material(name, path, emissive=False, alpha=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = 1.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.0
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(os.path.abspath(path))
    if emissive:
        bsdf.inputs["Base Color"].default_value = (0, 0, 0, 1)
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 1.0
    else:
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if alpha:
        tex.extension = "EXTEND"
        nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        mat.surface_render_method = "BLENDED"
    mat.use_backface_culling = not alpha
    return mat


def preview(path):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 24
    sc.render.resolution_x = sc.render.resolution_y = 480
    sc.view_settings.view_transform = "Standard"
    sc.render.filepath = path
    sc.world = bpy.data.worlds.new("space")
    sc.world.use_nodes = True
    sc.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0, 0, 0, 1)
    # looking at longitude 180, where the map seam is, with the Sun off to one side
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 5.0 if "saturn" in path else 2.3
    cam.location = (-10, 0, 4.0)
    cam.rotation_euler = (math.atan2(10, 4.0), 0, -math.pi / 2)
    lamp = bpy.data.objects.new("lamp", bpy.data.lights.new("lamp", "SUN"))
    lamp.data.energy = 3.0
    lamp.rotation_euler = (math.radians(65), 0, math.radians(-125))
    for o in (cam, lamp):
        sc.collection.objects.link(o)
    sc.camera = cam
    bpy.ops.render.render(write_still=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--textures", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--previews")
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    os.makedirs(args.out, exist_ok=True)
    for body, (tex, polar) in BODIES.items():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sphere(body, polar, material(body, os.path.join(args.textures, tex), emissive=body == "sun"))
        if body == "saturn":
            ring("saturn_ring", material("saturn_ring", os.path.join(args.textures, "2k_saturn_ring_alpha.png"), alpha=True))
        out = os.path.abspath(os.path.join(args.out, f"{body}.glb"))
        bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_yup=True, export_apply=True)
        print(f"BUILT {body} {os.path.getsize(out)} bytes")
        if args.previews:
            preview(os.path.abspath(os.path.join(args.previews, f"{body}.png")))


main()
