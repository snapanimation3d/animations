"""Reusable Poly Haven CC0 2K PBR Texture & GLTF 3D Prop Loader for Blender 4.5.

Features:
  - Seamless Object-space BOX-projected 2K PBR materials (Diffuse + Normal GL + Roughness + AO)
    that wrap cleanly onto ANY mesh without UV stretching, with optional tint & clearcoat!
  - Crisp UV-mapped emissive/diffuse graphic panel materials (for Hong Kong neon blade signs,
    mall directory kiosks, vending machine fronts, shop interior backdrops & skyline).
  - Auto-grounded, auto-scaled GLTF 3D prop importer with fast mesh instancing (zero floating!).
"""
from __future__ import annotations

import math
from pathlib import Path
import bpy
import bmesh
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
PH_TEX_DIR = ROOT / "assets" / "textures" / "polyhaven"
PH_PROP_DIR = ROOT / "assets" / "props" / "polyhaven"


def _load_image_cached(path: Path, colorspace: str = "sRGB") -> bpy.types.Image | None:
    if not path.exists():
        return None
    img = bpy.data.images.load(str(path), check_existing=True)
    try:
        img.colorspace_settings.name = colorspace
    except Exception:
        pass
    return img


def make_polyhaven_pbr_material(
    name: str,
    asset_id: str,
    tile_size_m: float = 1.6,
    tint: tuple[float, float, float] = (1.0, 1.0, 1.0),
    tint_strength: float = 0.35,
    roughness_scale: float = 1.0,
    roughness_bias: float = 0.0,
    normal_strength: float = 0.85,
    metallic: float = 0.0,
    coat_weight: float = 0.0,
    coat_roughness: float = 0.06,
    ao_strength: float = 0.32,
    use_world_pos: bool = False,
    wet_variation: bool = False,
) -> bpy.types.Material | None:
    """Create a studio-grade seamless BOX-projected 2K Poly Haven PBR material (Diffuse + Normal + Roughness + AO)."""
    tdir = PH_TEX_DIR / asset_id
    diff_p = next((tdir / f"diffuse{e}" for e in (".jpg", ".png") if (tdir / f"diffuse{e}").exists()), None)
    if diff_p is None:
        return None
    nor_p = next((tdir / f"nor_gl{e}" for e in (".jpg", ".png") if (tdir / f"nor_gl{e}").exists()), None)
    rgh_p = next((tdir / f"rough{e}" for e in (".jpg", ".png") if (tdir / f"rough{e}").exists()), None)
    ao_p = next((tdir / f"ao{e}" for e in (".jpg", ".png") if (tdir / f"ao{e}").exists()), None)

    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")

    inv_s = 1.0 / max(0.05, float(tile_size_m))
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (inv_s, inv_s, inv_s)
    if use_world_pos:
        geom = nt.nodes.new("ShaderNodeNewGeometry")
        nt.links.new(geom.outputs["Position"], mp.inputs["Vector"])
    else:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    # 1. Diffuse albedo (box-projected, Cubic interpolation for zero temporal shimmer!)
    tex_d = nt.nodes.new("ShaderNodeTexImage")
    tex_d.image = _load_image_cached(diff_p, "sRGB")
    tex_d.interpolation = "Cubic"
    tex_d.projection = "BOX"
    tex_d.projection_blend = 0.26
    nt.links.new(mp.outputs["Vector"], tex_d.inputs["Vector"])
    col_out = tex_d.outputs["Color"]

    # Optional AO map multiply (also reused for smooth flicker-free cavity bump!)
    tex_ao = None
    if ao_p is not None:
        tex_ao = nt.nodes.new("ShaderNodeTexImage")
        tex_ao.image = _load_image_cached(ao_p, "Non-Color")
        tex_ao.interpolation = "Cubic"
        tex_ao.projection = "BOX"
        tex_ao.projection_blend = 0.26
        nt.links.new(mp.outputs["Vector"], tex_ao.inputs["Vector"])
        m_ao = nt.nodes.new("ShaderNodeMix")
        m_ao.data_type = "RGBA"
        m_ao.blend_type = "MULTIPLY"
        m_ao.inputs["Factor"].default_value = 0.65
        nt.links.new(col_out, m_ao.inputs["A"])
        nt.links.new(tex_ao.outputs["Color"], m_ao.inputs["B"])
        col_out = m_ao.outputs["Result"]

    # Optional color tint for neon-noir palette cohesion
    if tint_strength > 0.001 and tint != (1.0, 1.0, 1.0):
        m_t = nt.nodes.new("ShaderNodeMix")
        m_t.data_type = "RGBA"
        m_t.blend_type = "MULTIPLY"
        m_t.inputs["Factor"].default_value = tint_strength
        nt.links.new(col_out, m_t.inputs["A"])
        m_t.inputs["B"].default_value = (*tint, 1.0)
        col_out = m_t.outputs["Result"]

    # HEAVILY STYLIZED 'THE WITNESS' 3D-LOCKED HAND-PAINTED OIL BRUSHSTROKE LAYER (100% object/world-space -> ZERO flicker!)
    mp_br = nt.nodes.new("ShaderNodeMapping")
    mp_br.inputs["Scale"].default_value = (4.8, 1.6, 3.2)
    nt.links.new(mp.outputs["Vector"], mp_br.inputs["Vector"])
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "F1"
    vor.inputs["Scale"].default_value = 3.6
    vor.inputs["Randomness"].default_value = 0.85
    nt.links.new(mp_br.outputs["Vector"], vor.inputs["Vector"])
    br_rmp = nt.nodes.new("ShaderNodeValToRGB")
    br_rmp.color_ramp.interpolation = "CONSTANT"
    br_rmp.color_ramp.elements[0].position = 0.0
    br_rmp.color_ramp.elements[0].color = (0.76, 0.74, 0.88, 1.0)
    e_mid = br_rmp.color_ramp.elements.new(0.36)
    e_mid.color = (0.98, 0.96, 1.00, 1.0)
    br_rmp.color_ramp.elements[2].position = 0.74
    br_rmp.color_ramp.elements[2].color = (1.16, 1.10, 1.06, 1.0)
    nt.links.new(vor.outputs["Color"], br_rmp.inputs["Fac"])
    m_br = nt.nodes.new("ShaderNodeMix")
    m_br.data_type = "RGBA"
    m_br.blend_type = "MULTIPLY"
    m_br.inputs["Factor"].default_value = 0.42 if not use_world_pos else 0.24
    nt.links.new(col_out, m_br.inputs["A"])
    nt.links.new(br_rmp.outputs["Color"], m_br.inputs["B"])
    col_out = m_br.outputs["Result"]

    # Boost graphic-novel color saturation & painted contrast on stylized surfaces
    hsv_p = nt.nodes.new("ShaderNodeHueSaturation")
    hsv_p.inputs["Saturation"].default_value = 1.24
    hsv_p.inputs["Value"].default_value = 1.06
    nt.links.new(col_out, hsv_p.inputs["Color"])
    col_out = hsv_p.outputs["Color"]

    # Crevice ambient occlusion (16 samples for zero stochastic flicker!)
    if ao_strength > 0.0:
        ao_n = nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao_n.samples = 16
        ao_n.inputs["Distance"].default_value = 0.55
        ao_rmp = nt.nodes.new("ShaderNodeValToRGB")
        ao_rmp.color_ramp.elements[0].position = 0.0
        ao_rmp.color_ramp.elements[0].color = (0.34, 0.38, 0.54, 1.0)
        ao_rmp.color_ramp.elements[1].position = 0.90
        ao_rmp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        nt.links.new(ao_n.outputs["AO"], ao_rmp.inputs["Fac"])
        m_c = nt.nodes.new("ShaderNodeMix")
        m_c.data_type = "RGBA"
        m_c.blend_type = "MULTIPLY"
        m_c.inputs["Factor"].default_value = ao_strength
        nt.links.new(col_out, m_c.inputs["A"])
        nt.links.new(ao_rmp.outputs["Color"], m_c.inputs["B"])
        col_out = m_c.outputs["Result"]

    nt.links.new(col_out, bsdf.inputs["Base Color"])

    # 2. Roughness map (Cubic interpolation for zero specular shimmer!)
    tex_r = None
    if rgh_p is not None:
        tex_r = nt.nodes.new("ShaderNodeTexImage")
        tex_r.image = _load_image_cached(rgh_p, "Non-Color")
        tex_r.interpolation = "Cubic"
        tex_r.projection = "BOX"
        tex_r.projection_blend = 0.26
        nt.links.new(mp.outputs["Vector"], tex_r.inputs["Vector"])

        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.clamp = True
        mr.inputs["From Min"].default_value = 0.0
        mr.inputs["From Max"].default_value = 1.0
        mr.inputs["To Min"].default_value = max(0.03, roughness_bias)
        mr.inputs["To Max"].default_value = min(0.96, roughness_bias + roughness_scale)
        nt.links.new(tex_r.outputs["Color"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = max(0.05, min(0.95, roughness_bias + 0.4 * roughness_scale))

    # 3. Physically clean, flicker-free tactile micro-relief from true scalar AO/Roughness height (NEVER derivative normal.G -> Bump!)
    if normal_strength > 0.0:
        height_src = tex_ao.outputs["Color"] if tex_ao is not None else (tex_r.outputs["Color"] if tex_r is not None else None)
        if height_src is not None:
            bmp = nt.nodes.new("ShaderNodeBump")
            bmp.inputs["Strength"].default_value = min(0.22, normal_strength * 0.16)
            bmp.inputs["Distance"].default_value = 0.008
            nt.links.new(height_src, bmp.inputs["Height"])
            nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Metallic"].default_value = metallic
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat_weight
        if wet_variation:
            # Organic subtle buffed-stone / damp Hong Kong mall floor sheen variation (eliminates sterile uniform mirror!)
            ns_w = nt.nodes.new("ShaderNodeTexNoise")
            ns_w.inputs["Scale"].default_value = 0.55
            ns_w.inputs["Detail"].default_value = 5.0
            ns_w.inputs["Roughness"].default_value = 0.62
            nt.links.new(mp.outputs["Vector"], ns_w.inputs["Vector"])
            mr_c = nt.nodes.new("ShaderNodeMapRange")
            mr_c.clamp = True
            mr_c.inputs["From Min"].default_value = 0.28
            mr_c.inputs["From Max"].default_value = 0.72
            mr_c.inputs["To Min"].default_value = max(0.015, coat_roughness)
            mr_c.inputs["To Max"].default_value = min(0.32, coat_roughness + 0.16)
            nt.links.new(ns_w.outputs["Fac"], mr_c.inputs["Value"])
            nt.links.new(mr_c.outputs["Result"], bsdf.inputs["Coat Roughness"])
        else:
            bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    return mat


def make_graphic_panel_material(
    name: str,
    img_path: Path,
    emission_strength: float = 1.65,
    roughness: float = 0.14,
    coat_weight: float = 0.65,
    diffuse_weight: float = 1.0,
) -> bpy.types.Material:
    """Create a crisp 1:1 UV-mapped luminous graphic panel material (neon signs, kiosks, vending displays, shop backdrops)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    img = _load_image_cached(img_path, "sRGB")
    if img is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        tex.interpolation = "Cubic"
        tex.extension = "CLIP"
        if diffuse_weight >= 0.99:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        else:
            mix_d = nt.nodes.new("ShaderNodeMix")
            mix_d.data_type = "RGBA"
            mix_d.blend_type = "MULTIPLY"
            mix_d.inputs["Factor"].default_value = 1.0
            nt.links.new(tex.outputs["Color"], mix_d.inputs["A"])
            mix_d.inputs["B"].default_value = (diffuse_weight, diffuse_weight, diffuse_weight, 1.0)
            nt.links.new(mix_d.outputs["Result"], bsdf.inputs["Base Color"])
        if emission_strength > 0.0:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = emission_strength
    bsdf.inputs["Roughness"].default_value = roughness
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat_weight
        bsdf.inputs["Coat Roughness"].default_value = 0.04
    return mat


def create_uv_quad_y(
    name: str,
    width: float,
    height: float,
    loc: tuple[float, float, float],
    mat: bpy.types.Material,
    parent=None,
    rot_x: float = 0.0,
    rot_y: float = 0.0,
    rot_z: float = 0.0,
    facing_pos_y: bool = False,
) -> bpy.types.Object:
    """Create a cleanly UV-mapped vertical quad facing -Y (or +Y if facing_pos_y=True) for crisp graphic textures."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    hw, hh = width * 0.5, height * 0.5
    if not facing_pos_y:
        # Normal points toward -Y (facing the viewer at y < 0): left = -X, right = +X, bottom = -Z, top = +Z
        v0 = bm.verts.new((-hw, 0.0, -hh))
        v1 = bm.verts.new((+hw, 0.0, -hh))
        v2 = bm.verts.new((+hw, 0.0, +hh))
        v3 = bm.verts.new((-hw, 0.0, +hh))
    else:
        # Normal points toward +Y: mirror X so text reads left-to-right from +Y
        v0 = bm.verts.new((+hw, 0.0, -hh))
        v1 = bm.verts.new((-hw, 0.0, -hh))
        v2 = bm.verts.new((-hw, 0.0, +hh))
        v3 = bm.verts.new((+hw, 0.0, +hh))
    face = bm.faces.new((v0, v1, v2, v3))
    uv_layer = bm.loops.layers.uv.new("UVMap")
    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    for loop, uv in zip(face.loops, uvs):
        loop[uv_layer].uv = uv
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(loc)
    obj.rotation_euler = (rot_x, rot_y, rot_z)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    if parent:
        obj.parent = parent
    return obj


# Cache imported GLTF template mesh hierarchies per session (reset when scene resets)
_GLTF_TEMPLATE_CACHE: dict[str, tuple[list[tuple[bpy.types.Mesh, Matrix, str]], float]] = {}


def _find_gltf_path(asset_id: str) -> Path | None:
    pdir = PH_PROP_DIR / asset_id
    if not pdir.exists():
        return None
    hits = sorted(pdir.glob("*.gltf")) + sorted(pdir.glob("*.glb"))
    return hits[0] if hits else None


def _ensure_gltf_template(asset_id: str) -> tuple[list[tuple[bpy.types.Mesh, Matrix, str]], float] | None:
    """Import a Poly Haven GLTF once, normalize bottom-center to (0,0,0) with raw height H, and cache mesh+xform tuples."""
    cached = _GLTF_TEMPLATE_CACHE.get(asset_id)
    if cached is not None:
        # Verify cached meshes still exist in current bpy.data.meshes (in case scene was reset)
        if cached[0] and all(m.name in bpy.data.meshes for m, _, _ in cached[0]):
            return cached
        _GLTF_TEMPLATE_CACHE.pop(asset_id, None)

    gpath = _find_gltf_path(asset_id)
    if gpath is None:
        return None

    prev_objs = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(gpath))
    new_objs = [o for o in bpy.data.objects if o not in prev_objs]
    bpy.context.view_layer.update()

    mesh_objs = [o for o in new_objs if o.type == "MESH" and o.data and len(o.data.vertices) > 0]
    if not mesh_objs:
        for o in new_objs:
            bpy.data.objects.remove(o, do_unlink=True)
        return None

    # Compute exact world AABB across all imported mesh pieces
    xs, ys, zs = [], [], []
    for o in mesh_objs:
        mw = o.matrix_world.copy()
        for corner in o.bound_box:
            wc = mw @ Vector(corner)
            xs.append(wc.x)
            ys.append(wc.y)
            zs.append(wc.z)

    cx = 0.5 * (min(xs) + max(xs))
    cy = 0.5 * (min(ys) + max(ys))
    min_z = min(zs)
    raw_h = max(1e-4, max(zs) - min_z)
    shift = Matrix.Translation(Vector((-cx, -cy, -min_z)))

    entries: list[tuple[bpy.types.Mesh, Matrix, str]] = []
    for o in mesh_objs:
        rel_m = shift @ o.matrix_world.copy()
        entries.append((o.data, rel_m, o.name))
        # Ensure materials are kept alive and clean
        for m in o.data.materials:
            if m and m.use_nodes:
                bsdf = m.node_tree.nodes.get("Principled BSDF")
                if bsdf and "Roughness" in bsdf.inputs and not bsdf.inputs["Roughness"].is_linked:
                    bsdf.inputs["Roughness"].default_value = max(0.12, bsdf.inputs["Roughness"].default_value)

    # Remove temporary imported objects (keep mesh & material datablocks!)
    for o in new_objs:
        bpy.data.objects.remove(o, do_unlink=True)

    _GLTF_TEMPLATE_CACHE[asset_id] = (entries, raw_h)
    return entries, raw_h


def place_polyhaven_prop(
    asset_id: str,
    name: str,
    loc: tuple[float, float, float],
    target_height_m: float,
    rot_z_deg: float = 0.0,
    rot_x_deg: float = 0.0,
    rot_y_deg: float = 0.0,
    parent=None,
    visible_shadow: bool = True,
) -> bpy.types.Object | None:
    """Place a grounded, auto-scaled instance of a Poly Haven CC0 3D GLTF model at `loc` (bottom-center rests at loc.z!)."""
    tmpl = _ensure_gltf_template(asset_id)
    if tmpl is None:
        return None
    entries, raw_h = tmpl
    sc = float(target_height_m) / max(1e-4, raw_h)

    root = bpy.data.objects.new(name, None)
    root.location = Vector(loc)
    root.rotation_euler = (math.radians(rot_x_deg), math.radians(rot_y_deg), math.radians(rot_z_deg))
    root.scale = Vector((sc, sc, sc))
    bpy.context.scene.collection.objects.link(root)
    if parent:
        root.parent = parent

    for idx, (mesh, rel_m, orig_nm) in enumerate(entries):
        ob = bpy.data.objects.new(f"{name}_m{idx}", mesh)
        ob.matrix_local = rel_m
        ob.parent = root
        ob.visible_shadow = visible_shadow
        bpy.context.scene.collection.objects.link(ob)

    return root
