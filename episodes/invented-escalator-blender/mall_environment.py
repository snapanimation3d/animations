"""High-Budget Anime Film Sunlit 2-Story Shopping Mall Atrium Architecture for Blender 4.5 LTS.

Makoto Shinkai / Modern Japanese Mall Aesthetic:
  - Large-format veined cream travertine marble floors with subtle champagne grout & glossy clearcoat
  - Extended recessed escalator pit opening (ZERO return steps or rails clipping through marble tiles!)
  - Arched white-steel & glass barrel-vault skylight roof overhead + diagonal golden sunbeam shafts
  - Smooth-shaded 48-seg architectural columns cleanly forward of balcony glass (ZERO column-glass clipping!)
  - 6 genuinely distinct, funny deadpan anime mall boutiques (each with unique facade architecture,
    custom sign geometry — pill marquee, chamfered billboard, wood café lantern, floating brass channel
    letters, medical cross lightbox, art-deco bulb marquee — bespoke canopies, and 3D window displays!)
  - Mathematically zero coplanar face overlaps anywhere (ZERO Eevee Next Z-fighting flicker!)
"""
import math
from pathlib import Path
import bpy
import bmesh
from mathutils import Matrix, Vector

from blender_studio.anime_shader import make_anime_marble_floor_material, make_anime_pbr_material
from blender_studio.scene_setup import add_passive_collider


def _shade_smooth(obj: bpy.types.Object) -> bpy.types.Object:
    if obj.type == "MESH" and obj.data:
        for poly in obj.data.polygons:
            poly.use_smooth = True
    return obj


def _add_bevel(obj: bpy.types.Object, width: float = 0.012, segments: int = 2) -> bpy.types.Object:
    mod = obj.modifiers.new(name="Bevel", type="BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    mod.angle_limit = math.radians(32.0)
    return obj


def _hex_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def _box(
    name: str,
    size: tuple[float, float, float],
    loc: tuple[float, float, float],
    mat,
    parent=None,
    rot_x: float = 0.0,
    rot_y: float = 0.0,
    rot_z: float = 0.0,
    bevel: float = 0.0,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(loc)
    obj.rotation_euler = (rot_x, rot_y, rot_z)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    if parent:
        obj.parent = parent
    if bevel > 0.0:
        _add_bevel(obj, width=bevel, segments=2)
        _shade_smooth(obj)
    return obj


def _cyl_z(
    name: str,
    r1: float,
    r2: float,
    h: float,
    loc: tuple[float, float, float],
    mat,
    parent=None,
    segs: int = 36,
    smooth: bool = True,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=h)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(loc)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    if parent:
        obj.parent = parent
    if smooth:
        _shade_smooth(obj)
    return obj


def _cyl_y(
    name: str,
    radius: float,
    depth: float,
    loc: tuple[float, float, float],
    mat,
    parent=None,
    segs: int = 32,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=radius, radius2=radius, depth=depth)
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi * 0.5, 3, "X"), verts=bm.verts)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(loc)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    if parent:
        obj.parent = parent
    _shade_smooth(obj)
    return obj


def _pill_plate_y(
    name: str,
    width: float,
    height: float,
    depth: float,
    loc: tuple[float, float, float],
    mat,
    parent=None,
    segs: int = 16,
) -> bpy.types.Object:
    """Create a sleek rounded-capsule / stadium marquee plate facing -Y (completely distinct from boxy signs!)."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    r = height * 0.5
    hx = max(0.01, width * 0.5 - r)
    hy = depth * 0.5
    pts_2d: list[tuple[float, float]] = []
    for i in range(segs + 1):
        a = -math.pi * 0.5 + (i / segs) * math.pi
        pts_2d.append((hx + math.cos(a) * r, math.sin(a) * r))
    for i in range(segs + 1):
        a = math.pi * 0.5 + (i / segs) * math.pi
        pts_2d.append((-hx + math.cos(a) * r, math.sin(a) * r))

    vf = [bm.verts.new((px, -hy, pz)) for px, pz in pts_2d]
    vb = [bm.verts.new((px, +hy, pz)) for px, pz in pts_2d]
    n = len(pts_2d)
    for i in range(n):
        ni = (i + 1) % n
        bm.faces.new((vf[i], vf[ni], vb[ni], vb[i]))
    bm.faces.new(vf)
    bm.faces.new(list(reversed(vb)))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(loc)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    if parent:
        obj.parent = parent
    _shade_smooth(obj)
    return obj


def _chamfer_plate_y(
    name: str,
    width: float,
    height: float,
    depth: float,
    chamfer: float,
    loc: tuple[float, float, float],
    mat,
    parent=None,
) -> bpy.types.Object:
    """Create an octagonal chamfered industrial billboard plate facing -Y."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    hw = width * 0.5
    hh = height * 0.5
    c = min(chamfer, hw * 0.4, hh * 0.4)
    hy = depth * 0.5
    pts_2d = [
        (-hw + c, -hh), (hw - c, -hh), (hw, -hh + c), (hw, hh - c),
        (hw - c, hh), (-hw + c, hh), (-hw, hh - c), (-hw, -hh + c),
    ]
    vf = [bm.verts.new((px, -hy, pz)) for px, pz in pts_2d]
    vb = [bm.verts.new((px, +hy, pz)) for px, pz in pts_2d]
    for i in range(8):
        ni = (i + 1) % 8
        bm.faces.new((vf[i], vf[ni], vb[ni], vb[i]))
    bm.faces.new(vf)
    bm.faces.new(list(reversed(vb)))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(loc)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    if parent:
        obj.parent = parent
    return obj


def _add_3d_text(
    name: str,
    body: str,
    size: float,
    loc: tuple[float, float, float],
    mat,
    parent: bpy.types.Object,
    font_path: str = "C:/Windows/Fonts/arialbd.ttf",
    align_x: str = "CENTER",
    extrude: float = 0.012,
) -> bpy.types.Object:
    bfont = bpy.data.fonts.load(font_path, check_existing=True) if Path(font_path).exists() else None
    cu = bpy.data.curves.new(name, type="FONT")
    cu.body = body
    cu.align_x = align_x
    cu.align_y = "CENTER"
    cu.size = size
    cu.extrude = extrude
    cu.bevel_depth = 0.0022
    if bfont:
        cu.font = bfont
    cu.materials.append(mat)
    to = bpy.data.objects.new(name, cu)
    to.location = Vector(loc)
    to.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
    to.parent = parent
    bpy.context.scene.collection.objects.link(to)
    return to


def _build_bespoke_sign(
    sname: str,
    style: str,
    title: str,
    subtitle: str,
    bg_hex: str,
    fg_hex: str,
    acc_hex: str,
    mats: dict,
    parent: bpy.types.Object,
) -> None:
    """Build 6 genuinely distinct, non-overlapping architectural mall signs (ZERO cloned rectangles, ZERO Z-fighting!).

    All sign layers step cleanly outward in -Y (`Hdr` front = -0.25 -> bezel = -0.27 -> plate = -0.30 -> text = -0.34)
    and sit strictly at `z in [1.76, 2.40]` so canopies below `z = 1.64` NEVER clip subtitles!
    """
    bg_mat = make_anime_pbr_material(f"{sname}_Bg", _hex_rgb(bg_hex), roughness=0.28, coat_weight=0.35, ao_strength=0.14)
    fg_rgb = _hex_rgb(fg_hex)
    acc_rgb = _hex_rgb(acc_hex)
    fg_mat = make_anime_pbr_material(f"{sname}_Fg", fg_rgb, roughness=0.18, ao_strength=0.0, emission_color=fg_rgb, emission_strength=1.35)
    acc_mat = make_anime_pbr_material(f"{sname}_Acc", acc_rgb, roughness=0.20, ao_strength=0.0, emission_color=acc_rgb, emission_strength=1.05)

    # Distinct Windows fonts for authentic boutique typography variety!
    font_serif = "C:/Windows/Fonts/georgiab.ttf" if Path("C:/Windows/Fonts/georgiab.ttf").exists() else "C:/Windows/Fonts/arialbd.ttf"
    font_impact = "C:/Windows/Fonts/impact.ttf" if Path("C:/Windows/Fonts/impact.ttf").exists() else "C:/Windows/Fonts/arialbd.ttf"
    font_bold = "C:/Windows/Fonts/arialbd.ttf"
    font_clean = "C:/Windows/Fonts/trebucbd.ttf" if Path("C:/Windows/Fonts/trebucbd.ttf").exists() else font_bold

    if style == "pill_boutique":
        # HINDSIGHT (OPTICAL) — Sleek Parisian brass-bezel oval luxury eyewear marquee with tiny subtitle!
        _pill_plate_y(f"{sname}_Bezel", 3.18, 0.58, 0.04, (0.0, -0.275, 2.08), mats["brass"], parent)
        _pill_plate_y(f"{sname}_Face", 3.04, 0.48, 0.04, (0.0, -0.312, 2.08), bg_mat, parent)
        _add_3d_text(f"{sname}_Title", title, 0.235, (0.0, -0.352, 2.13), fg_mat, parent, font_path=font_serif)
        if subtitle:
            _add_3d_text(f"{sname}_Sub", subtitle, 0.074, (0.0, -0.352, 1.94), acc_mat, parent, font_path=font_serif)

    elif style == "hazard_billboard":
        # LEG DAY FITNESS — Permanent bold industrial billboard + SEPARATELY tacked-on crooked vinyl "PERMANENTLY CLOSED" banner!
        crisp_fg = make_anime_pbr_material(f"{sname}_FgCrisp", fg_rgb, roughness=0.18, ao_strength=0.0, emission_color=fg_rgb, emission_strength=1.05)
        _chamfer_plate_y(f"{sname}_Bezel", 3.36, 0.60, 0.04, 0.14, (0.0, -0.275, 2.08), acc_mat, parent)
        _chamfer_plate_y(f"{sname}_Face", 3.22, 0.48, 0.04, 0.12, (0.0, -0.315, 2.08), bg_mat, parent)
        for sx in (-1.36, 1.36):
            _box(f"{sname}_Bar_{sx}", (0.09, 0.02, 0.34), (sx, -0.345, 2.08), acc_mat, parent, bevel=0.004)
        # Permanent centered gym title (looks like a normal operating gym sign before closing!)
        _add_3d_text(f"{sname}_Title", title, 0.245, (0.0, -0.355, 2.09), crisp_fg, parent, font_path=font_bold)
        # Separately tacked-on crooked red-and-white vinyl banner slapped across lower-right corner of the sign!
        if subtitle:
            banner_root = bpy.data.objects.new(f"{sname}_TackedBanner", None)
            banner_root.location = Vector((0.36, -0.405, 1.88))
            banner_root.rotation_euler = (0.0, math.radians(-5.5), 0.0)
            banner_root.parent = parent
            bpy.context.scene.collection.objects.link(banner_root)
            banner_red = make_anime_pbr_material(f"{sname}_BannerRed", (0.78, 0.08, 0.10), roughness=0.45, ao_strength=0.20)
            banner_wht = make_anime_pbr_material(f"{sname}_BannerWht", (0.97, 0.96, 0.93), roughness=0.35, ao_strength=0.10)
            tape_mat = make_anime_pbr_material(f"{sname}_TapeMat", (0.90, 0.86, 0.72), roughness=0.55, ao_strength=0.12)
            # White vinyl backing border + red printed banner face + 4 corner masking-tape strips!
            _box(f"{sname}_BanBorder", (1.88, 0.014, 0.26), (0.0, 0.008, 0.0), banner_wht, banner_root, bevel=0.003)
            _box(f"{sname}_BanFace", (1.80, 0.014, 0.205), (0.0, -0.004, 0.0), banner_red, banner_root, bevel=0.002)
            for tx_c, tz_c, r_t in ((-0.88, 0.10, 0.42), (0.88, 0.10, -0.38), (-0.88, -0.10, -0.35), (0.88, -0.10, 0.40)):
                _box(f"{sname}_Tape_{tx_c}_{tz_c}", (0.14, 0.008, 0.055), (tx_c, -0.016, tz_c), tape_mat, banner_root, rot_y=r_t)
            _add_3d_text(f"{sname}_BanTxt", subtitle, 0.112, (0.0, -0.018, 0.0), banner_wht, banner_root, font_path=font_bold, extrude=0.004)
        for lx in (-0.95, 0.95):
            _box(f"{sname}_SpotArm_{lx}", (0.03, 0.22, 0.03), (lx, -0.36, 2.40), mats["dark_steel"], parent)
            _cyl_z(f"{sname}_SpotCan_{lx}", 0.075, 0.045, 0.11, (lx, -0.46, 2.34), mats["dark_steel"], parent, segs=16)

    elif style == "cafe_lantern":
        # ROCK BOTTOM — Warm slatted cedar wood signboard + glowing round Japanese CAFE lantern (CLEAN TITLE ONLY!)
        for k in range(3):
            _box(f"{sname}_Slat_{k}", (2.68, 0.04, 0.16), (0.34, -0.285, 1.88 + k * 0.185), mats["wood_dark"], parent, bevel=0.008)
        _cyl_y(f"{sname}_LanternRing", 0.28, 0.05, (-1.30, -0.285, 2.07), mats["brass"], parent, segs=28)
        _cyl_y(f"{sname}_LanternGlow", 0.23, 0.05, (-1.30, -0.322, 2.07), mats["lamp_glow"], parent, segs=28)
        _add_3d_text(f"{sname}_BadgeTxt", "CAFE", 0.105, (-1.30, -0.360, 2.07), mats["wood_dark"], parent, font_path=font_serif, extrude=0.006)
        _add_3d_text(f"{sname}_Title", title, 0.265, (0.34, -0.325, 2.07), fg_mat, parent, font_path=font_clean)

    elif style == "floating_channel":
        # SOFT LANDING — Frameless luxury floating brushed-gold channel letters on fluted dark emerald (TITLE ONLY!)
        for fi in range(17):
            fx = -1.60 + fi * 0.20
            _box(f"{sname}_Flute_{fi}", (0.045, 0.025, 0.62), (fx, -0.268, 2.08), bg_mat, parent, bevel=0.004)
        _box(f"{sname}_NeonBar", (2.85, 0.024, 0.024), (0.0, -0.305, 1.90), acc_mat, parent, bevel=0.006)
        _add_3d_text(f"{sname}_Title", title, 0.285, (0.0, -0.325, 2.11), fg_mat, parent, font_path=font_serif, extrude=0.022)

    elif style == "clinic_cross":
        # MEZZANINE CLINIC — Crisp Tokyo clinic rounded lightbox + high-contrast dark navy letters + glowing coral 3D cross!
        _pill_plate_y(f"{sname}_Box", 3.30, 0.56, 0.05, (0.0, -0.285, 2.08), bg_mat, parent)
        _box(f"{sname}_CrossV", (0.10, 0.036, 0.30), (-1.26, -0.328, 2.08), acc_mat, parent, bevel=0.008)
        _box(f"{sname}_CrossH", (0.30, 0.030, 0.10), (-1.26, -0.328, 2.08), acc_mat, parent, bevel=0.008)
        dark_txt_mat = make_anime_pbr_material(f"{sname}_DarkTxt", (0.04, 0.08, 0.16), roughness=0.22, ao_strength=0.10)
        deep_red_sub = make_anime_pbr_material(f"{sname}_DeepRedSub", (0.74, 0.06, 0.10), roughness=0.20, ao_strength=0.05, emission_color=(0.74, 0.06, 0.10), emission_strength=0.20)
        _add_3d_text(f"{sname}_Title", title, 0.195, (0.20, -0.328, 2.14), dark_txt_mat, parent, font_path=font_clean)
        if subtitle:
            _add_3d_text(f"{sname}_Sub", subtitle, 0.095, (0.20, -0.328, 1.94), deep_red_sub, parent, font_path=font_bold)

    else:
        # PEARSON & COLE (PERSONAL INJURY LAW) — Prestigious Art-Deco stepped indigo & warm-gold marquee with bulbs!
        _box(f"{sname}_StepBot", (3.26, 0.04, 0.44), (0.0, -0.275, 2.02), mats["brass"], parent, bevel=0.008)
        _box(f"{sname}_StepTop", (2.30, 0.04, 0.18), (0.0, -0.275, 2.33), mats["brass"], parent, bevel=0.008)
        _box(f"{sname}_PlateMain", (3.12, 0.04, 0.36), (0.0, -0.312, 2.02), bg_mat, parent, bevel=0.006)
        _box(f"{sname}_PlateTop", (2.16, 0.04, 0.12), (0.0, -0.312, 2.33), bg_mat, parent, bevel=0.006)
        for bi in range(9):
            bx = -0.96 + bi * 0.24
            _cyl_y(f"{sname}_Bulb_{bi}", 0.028, 0.03, (bx, -0.342, 2.33), mats["lamp_glow"], parent, segs=12)
        _add_3d_text(f"{sname}_Title", title, 0.210, (0.0, -0.352, 2.07), fg_mat, parent, font_path=font_serif)
        if subtitle:
            _add_3d_text(f"{sname}_Sub", subtitle, 0.088, (0.0, -0.352, 1.91), acc_mat, parent, font_path=font_clean)


def _build_architectural_palm(name: str, loc: tuple[float, float, float], scale: float, mats: dict, parent) -> bpy.types.Object:
    """Lush modern stone-planter indoor palm with smooth sculpted fronds & beveled stone rim."""
    root = bpy.data.objects.new(name, None)
    root.location = Vector(loc)
    root.parent = parent
    bpy.context.scene.collection.objects.link(root)

    _box(f"{name}_Box", (0.76 * scale, 0.76 * scale, 0.52 * scale), (0, 0, 0.30 * scale), mats["column"], root, bevel=0.025)
    _box(f"{name}_Plinth", (0.82 * scale, 0.82 * scale, 0.08 * scale), (0, 0, 0.04 * scale), mats["marble_dark"], root, bevel=0.01)
    _box(f"{name}_Rim", (0.84 * scale, 0.84 * scale, 0.05 * scale), (0, 0, 0.57 * scale), mats["brass"], root, bevel=0.01)
    _box(f"{name}_Soil", (0.66 * scale, 0.66 * scale, 0.03 * scale), (0, 0, 0.555 * scale), mats["bark"], root)

    frond_mesh = bpy.data.meshes.new(f"{name}_FrondMesh")
    bm = bmesh.new()
    n_seg = 8
    prev_pair = None
    for i in range(n_seg + 1):
        u = i / n_seg
        r_len = u * 1.10 * scale
        half_w = math.sin(u * math.pi) * 0.125 * scale
        arch_z = math.sin(u * math.pi * 0.78) * 0.40 * scale - u * u * 0.30 * scale
        if i == 0 or i == n_seg:
            v = bm.verts.new((0.0, r_len, arch_z))
            if prev_pair:
                bm.faces.new((prev_pair[0], prev_pair[1], v))
            prev_pair = (v, v)
        else:
            vl = bm.verts.new((-half_w, r_len, arch_z))
            vr = bm.verts.new((half_w, r_len, arch_z))
            if prev_pair[0] == prev_pair[1]:
                bm.faces.new((prev_pair[0], vr, vl))
            else:
                bm.faces.new((prev_pair[0], prev_pair[1], vr, vl))
            prev_pair = (vl, vr)
    bm.to_mesh(frond_mesh)
    bm.free()
    for p in frond_mesh.polygons:
        p.use_smooth = True
    frond_mesh.materials.append(mats["palm_green"])

    stems = [
        (0.0, 0.0, 1.54, 0.046, 11),
        (-0.14, 0.10, 1.16, 0.036, 8),
        (0.15, -0.09, 1.26, 0.038, 8),
    ]
    for si, (sx, sy, sh, sr, nf) in enumerate(stems):
        _cyl_z(f"{name}_Stem_{si}", sr * scale, sr * 0.70 * scale, sh * scale, (sx * scale, sy * scale, (0.55 + sh * 0.5) * scale), mats["bark"], root, segs=16)
        for fi in range(nf):
            a = (fi / nf) * 2.0 * math.pi + si * 0.65
            lf = bpy.data.objects.new(f"{name}_Leaf_{si}_{fi}", frond_mesh)
            lf.location = Vector((sx * scale, sy * scale, (0.53 + sh - (fi % 2) * 0.08) * scale))
            lf.rotation_euler = (math.radians(16 + (fi % 2) * 16), 0.0, a)
            lf.scale = Vector((1.0, 1.0, 1.0)) * (0.98 if si == 0 else 0.80)
            lf.parent = root
            bpy.context.scene.collection.objects.link(lf)
    return root


def _build_slatted_bench(name: str, loc: tuple[float, float, float], mats: dict, parent) -> bpy.types.Object:
    """Beveled designer timber & blackened-steel shopping mall bench."""
    root = bpy.data.objects.new(name, None)
    root.location = Vector(loc)
    root.parent = parent
    bpy.context.scene.collection.objects.link(root)

    for i in range(4):
        _box(f"{name}_Seat_{i}", (1.72, 0.092, 0.034), (0, -0.165 + i * 0.11, 0.43), mats["wood"], root, bevel=0.008)
    for i in range(3):
        _box(f"{name}_Back_{i}", (1.72, 0.028, 0.088), (0, 0.23 + i * 0.026, 0.57 + i * 0.11), mats["wood"], root, rot_x=0.20, bevel=0.006)
    for bx in (-0.70, 0.0, 0.70):
        _box(f"{name}_LegF_{bx}", (0.048, 0.048, 0.40), (bx, -0.16, 0.212), mats["dark_steel"], root, bevel=0.006)
        _box(f"{name}_LegB_{bx}", (0.048, 0.048, 0.40), (bx, 0.18, 0.212), mats["dark_steel"], root, bevel=0.006)
        _box(f"{name}_Pad_{bx}", (0.10, 0.46, 0.016), (bx, 0.01, 0.008), mats["brass"], root, bevel=0.004)
        if bx != 0.0:
            _box(f"{name}_Arm_{bx}", (0.048, 0.42, 0.034), (bx, 0.01, 0.62), mats["wood_dark"], root, bevel=0.008)
            _box(f"{name}_ArmP_{bx}", (0.036, 0.036, 0.17), (bx, -0.16, 0.525), mats["dark_steel"], root, bevel=0.004)
    return root


def _build_skylight_vault_and_sunbeams(mall_root: bpy.types.Object, mats: dict, scene: bpy.types.Scene) -> None:
    """Build a grand arched white-steel & glass barrel-vault mall skylight roof + diagonal Makoto Shinkai sunbeams!"""
    vault_root = bpy.data.objects.new("SkylightVault_Root", None)
    vault_root.parent = mall_root
    scene.collection.objects.link(vault_root)

    y_start = -5.4
    y_end = 5.8
    z_base = 5.48
    arch_h = 2.05
    n_arc = 12
    # Continuous smooth-extruded arched barrel-vault ribs (ZERO overlapping box segments -> ZERO ceiling Z-fighting!)
    for rx in (-6.4, -1.8, 3.0, 7.8):
        rib_mesh = bpy.data.meshes.new(f"VaultRib_{rx}")
        bm = bmesh.new()
        hw_x = 0.08
        hh_n = 0.065
        n_pts = 24
        arc_pts = [
            (
                y_start + (k / n_pts) * (y_end - y_start),
                z_base + math.sin((k / n_pts) * math.pi) * arch_h,
            )
            for k in range(n_pts + 1)
        ]
        rings = []
        for k, (py, pz) in enumerate(arc_pts):
            p0 = arc_pts[max(0, k - 1)]
            p2 = arc_pts[min(n_pts, k + 1)]
            ty, tz = p2[0] - p0[0], p2[1] - p0[1]
            tl = max(1e-6, math.hypot(ty, tz))
            ny, nz = -tz / tl, ty / tl
            rings.append([
                bm.verts.new((-hw_x, py + ny * hh_n, pz + nz * hh_n)),
                bm.verts.new((+hw_x, py + ny * hh_n, pz + nz * hh_n)),
                bm.verts.new((+hw_x, py - ny * hh_n, pz - nz * hh_n)),
                bm.verts.new((-hw_x, py - ny * hh_n, pz - nz * hh_n)),
            ])
        for k in range(n_pts):
            r0, r1 = rings[k], rings[k + 1]
            for j in range(4):
                jn = (j + 1) % 4
                bm.faces.new((r0[j], r0[jn], r1[jn], r1[j]))
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(rib_mesh)
        bm.free()
        rib_obj = bpy.data.objects.new(f"VaultRib_{rx}", rib_mesh)
        rib_obj.location = Vector((rx, 0.0, 0.0))
        rib_obj.data.materials.append(mats["skylight"])
        rib_obj.parent = vault_root
        scene.collection.objects.link(rib_obj)

    # Purlins offset +0.09m above rib centerlines so they NEVER coplanar-overlap with VaultRib faces!
    for u in (0.18, 0.38, 0.56, 0.74, 0.90):
        py = y_start + u * (y_end - y_start)
        pz = z_base + math.sin(u * math.pi) * arch_h + 0.105
        _box(f"VaultPurlin_{u:.2f}", (24.0, 0.075, 0.075), (0.8, py, pz), mats["skylight"], vault_root)

    beam_mat = bpy.data.materials.new("AnimeSunbeamMat")
    beam_mat.use_nodes = True
    if hasattr(beam_mat, "surface_render_method"):
        beam_mat.surface_render_method = "BLENDED"
    nt = beam_mat.node_tree
    nt.nodes.clear()
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])

    rmp_x = nt.nodes.new("ShaderNodeValToRGB")
    rmp_x.color_ramp.interpolation = "B_SPLINE"
    rmp_x.color_ramp.elements[0].position = 0.05
    rmp_x.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    e_mid = rmp_x.color_ramp.elements.new(0.50)
    e_mid.color = (1.0, 1.0, 1.0, 1.0)
    rmp_x.color_ramp.elements[2].position = 0.95
    rmp_x.color_ramp.elements[2].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(sep.outputs["X"], rmp_x.inputs["Fac"])

    rmp_y = nt.nodes.new("ShaderNodeValToRGB")
    rmp_y.color_ramp.interpolation = "B_SPLINE"
    rmp_y.color_ramp.elements[0].position = 0.05
    rmp_y.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ey_mid = rmp_y.color_ramp.elements.new(0.60)
    ey_mid.color = (0.065, 0.065, 0.065, 1.0)
    rmp_y.color_ramp.elements[2].position = 0.96
    rmp_y.color_ramp.elements[2].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(sep.outputs["Y"], rmp_y.inputs["Fac"])

    mul_xy = nt.nodes.new("ShaderNodeMath")
    mul_xy.operation = "MULTIPLY"
    nt.links.new(rmp_x.outputs["Color"], mul_xy.inputs[0])
    nt.links.new(rmp_y.outputs["Color"], mul_xy.inputs[1])

    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.95, 0.80, 1.0)
    em.inputs["Strength"].default_value = 1.5
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(mul_xy.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])

    for idx, bx in enumerate((-3.0, 1.2, 5.4)):
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(bx, 2.18 + idx * 0.16, 4.1))
        pl = bpy.context.active_object
        pl.name = f"SunbeamShaft_{idx}"
        pl.scale = Vector((2.1, 6.8, 1.0))
        pl.rotation_euler = (math.radians(82), math.radians(-26), 0.0)
        pl.data.materials.append(beam_mat)
        pl.parent = vault_root


def build_mall_atrium(scene: bpy.types.Scene, spec, tex_dir: Path) -> dict:
    """Build the entire high-budget sunlit anime 2-story shopping mall atrium with ZERO coplanar Z-fighting."""
    mall_root = bpy.data.objects.new("MallAtrium_Root", None)
    scene.collection.objects.link(mall_root)

    from blender_studio.look_style import is_witness_noir
    _witness = is_witness_noir()
    _wtex: dict[str, Path] = {}
    if _witness:
        from blender_studio.witness_textures import ensure_witness_textures
        from blender_studio.polyhaven_loader import (
            make_polyhaven_pbr_material,
            make_graphic_panel_material,
            create_uv_quad_y,
            place_polyhaven_prop,
        )
        _wtex = ensure_witness_textures(force=False)

    terrazzo = (
        make_polyhaven_pbr_material(
            "WitnessMarbleFloorMat", "granite_tile_02", tile_size_m=2.1,
            tint=(0.48, 0.54, 0.72), tint_strength=0.62,
            roughness_scale=0.36, roughness_bias=0.05, normal_strength=0.72,
            coat_weight=0.86, coat_roughness=0.028, ao_strength=0.40, use_world_pos=True, wet_variation=True,
        )
        if _witness else None
    ) or make_anime_marble_floor_material("AnimeLuxuryMarbleMat")
    if not _witness:
        mats = {
            "floor": terrazzo,
            "wall_warm": make_anime_pbr_material("MallWallWarm", (0.92, 0.87, 0.80), roughness=0.58, ao_strength=0.35, noise_scale=2.2, noise_amount=0.05),
            "slate": make_anime_pbr_material("MallSlate", (0.16, 0.21, 0.30), roughness=0.36, metallic=0.28, coat_weight=0.25, ao_strength=0.32),
            "ivory_stone": make_anime_pbr_material("MallIvoryStone", (0.95, 0.91, 0.84), roughness=0.32, coat_weight=0.30, ao_strength=0.26),
            "emerald_wall": make_anime_pbr_material("MallEmeraldWall", (0.05, 0.26, 0.19), roughness=0.34, coat_weight=0.28, ao_strength=0.28),
            "clinic_white": make_anime_pbr_material("MallClinicWhite", (0.95, 0.97, 0.99), roughness=0.24, coat_weight=0.38, ao_strength=0.20),
            "indigo_deco": make_anime_pbr_material("MallIndigoDeco", (0.09, 0.13, 0.28), roughness=0.30, coat_weight=0.35, ao_strength=0.28),
            "column": make_anime_pbr_material("MallColumn", (0.93, 0.89, 0.83), roughness=0.26, coat_weight=0.35, ao_strength=0.36, noise_scale=1.8, noise_amount=0.06),
            "marble_dark": make_anime_pbr_material("MallMarbleDark", (0.20, 0.22, 0.26), roughness=0.18, coat_weight=0.55, ao_strength=0.28),
            "wood": make_anime_pbr_material("MallWood", (0.62, 0.38, 0.19), roughness=0.38, coat_weight=0.25, ao_strength=0.34, noise_scale=6.0, noise_amount=0.10),
            "wood_dark": make_anime_pbr_material("MallWoodDark", (0.34, 0.19, 0.09), roughness=0.45, ao_strength=0.32),
            "brass": make_anime_pbr_material("MallBrass", (0.88, 0.68, 0.26), roughness=0.18, metallic=0.92, ao_strength=0.22),
            "skylight": make_anime_pbr_material("SkylightSteel", (0.94, 0.96, 0.99), roughness=0.24, metallic=0.45, ao_strength=0.28),
            "brushed_steel": make_anime_pbr_material("MallBrushedSteel", (0.80, 0.84, 0.88), roughness=0.20, metallic=0.90, ao_strength=0.24),
            "dark_steel": make_anime_pbr_material("MallDarkSteel", (0.11, 0.14, 0.19), roughness=0.36, metallic=0.78, ao_strength=0.28),
            "bark": make_anime_pbr_material("PalmBark", (0.34, 0.21, 0.12), roughness=0.82, ao_strength=0.36, noise_scale=8.0, noise_amount=0.14),
            "palm_green": make_anime_pbr_material("PalmGreen", (0.14, 0.56, 0.30), roughness=0.48, coat_weight=0.18, ao_strength=0.35, noise_scale=4.0, noise_amount=0.12),
            "water": make_anime_pbr_material("FountainWater", (0.10, 0.78, 0.95), roughness=0.06, coat_weight=0.8, ao_strength=0.0, emission_color=(0.06, 0.58, 0.78), emission_strength=0.55),
            "glow_warm": make_anime_pbr_material("ShopGlowWarm", (1.0, 0.93, 0.78), roughness=0.25, ao_strength=0.0, emission_color=(1.0, 0.82, 0.45), emission_strength=0.82),
            "glow_cool": make_anime_pbr_material("ShopGlowCool", (0.85, 0.94, 1.0), roughness=0.25, ao_strength=0.0, emission_color=(0.55, 0.80, 1.0), emission_strength=0.70),
            "glow_rose": make_anime_pbr_material("ShopGlowRose", (1.0, 0.90, 0.92), roughness=0.25, ao_strength=0.0, emission_color=(1.0, 0.72, 0.78), emission_strength=0.72),
            "glow_xray": make_anime_pbr_material("ShopGlowXray", (0.52, 0.88, 1.0), roughness=0.15, ao_strength=0.0, emission_color=(0.30, 0.78, 1.0), emission_strength=1.55),
            "led_cove": make_anime_pbr_material("LedCoveStrip", (1.0, 0.95, 0.82), roughness=0.1, ao_strength=0.0, emission_color=(1.0, 0.88, 0.58), emission_strength=2.2),
            "awn_royal": make_anime_pbr_material("AwnRoyal", (0.14, 0.38, 0.82), roughness=0.62, ao_strength=0.34),
            "awn_crimson": make_anime_pbr_material("AwnCrimson", (0.64, 0.11, 0.16), roughness=0.58, ao_strength=0.34),
            "awn_cream": make_anime_pbr_material("AwnCream", (0.96, 0.91, 0.82), roughness=0.58, ao_strength=0.28),
            "awn_coral": make_anime_pbr_material("AwnCoral", (0.90, 0.34, 0.24), roughness=0.58, ao_strength=0.32),
            "awn_emerald": make_anime_pbr_material("AwnEmerald", (0.09, 0.56, 0.28), roughness=0.62, ao_strength=0.34),
            "awn_teal": make_anime_pbr_material("AwnTeal", (0.07, 0.48, 0.52), roughness=0.56, ao_strength=0.32),
            "cone_orange": make_anime_pbr_material("SafetyConeOrange", (0.96, 0.32, 0.04), roughness=0.32, ao_strength=0.22),
            "caution_yellow": make_anime_pbr_material("CautionYellow", (0.96, 0.78, 0.06), roughness=0.28, ao_strength=0.22),
            "lamp_glow": make_anime_pbr_material("LampGlow", (1.0, 0.96, 0.82), roughness=0.12, ao_strength=0.0, emission_color=(1.0, 0.84, 0.42), emission_strength=2.4),
            "pit_dark": make_anime_pbr_material("PitConcrete", (0.07, 0.09, 0.14), roughness=0.88, ao_strength=0.40),
            "prop_book1": make_anime_pbr_material("PropBookRed", (0.82, 0.24, 0.26), roughness=0.5, ao_strength=0.25),
            "prop_book2": make_anime_pbr_material("PropBookBlue", (0.22, 0.48, 0.82), roughness=0.5, ao_strength=0.25),
            "prop_pastry": make_anime_pbr_material("PropPastry", (0.92, 0.68, 0.32), roughness=0.45, ao_strength=0.25),
        }
    else:
        def _ph_or(nm, aid, fb, **kw):
            return make_polyhaven_pbr_material(nm, aid, **kw) or fb
        mats = {
            "floor": terrazzo,
            "wall_warm": _ph_or("MallWallWarm", "blue_plaster_weathered",
                                make_anime_pbr_material("MallWallWarmFB", (0.44, 0.42, 0.52), roughness=0.46, ao_strength=0.42),
                                tile_size_m=2.6, tint=(0.68, 0.64, 0.82), tint_strength=0.48, roughness_scale=0.55, roughness_bias=0.28, normal_strength=0.95, ao_strength=0.42),
            "slate": _ph_or("MallSlate", "metal_plate_02",
                            make_anime_pbr_material("MallSlateFB", (0.20, 0.24, 0.35), roughness=0.30, metallic=0.35),
                            tile_size_m=1.6, tint=(0.45, 0.52, 0.72), tint_strength=0.55, roughness_scale=0.38, roughness_bias=0.18, normal_strength=0.80, metallic=0.48, coat_weight=0.35),
            "ivory_stone": _ph_or("MallIvoryStone", "terrazzo_tiles",
                                  make_anime_pbr_material("MallIvoryStoneFB", (0.50, 0.48, 0.56), roughness=0.28, coat_weight=0.48),
                                  tile_size_m=1.8, tint=(0.76, 0.70, 0.82), tint_strength=0.42, roughness_scale=0.35, roughness_bias=0.14, normal_strength=0.70, coat_weight=0.45),
            "emerald_wall": _ph_or("MallEmeraldWall", "blue_plaster_weathered",
                                   make_anime_pbr_material("MallEmeraldWallFB", (0.08, 0.34, 0.34), roughness=0.28, coat_weight=0.42),
                                   tile_size_m=2.0, tint=(0.14, 0.62, 0.56), tint_strength=0.78, roughness_scale=0.42, roughness_bias=0.18, normal_strength=0.85, coat_weight=0.35),
            "clinic_white": _ph_or("MallClinicWhite", "marble_tiles",
                                   make_anime_pbr_material("MallClinicWhiteFB", (0.64, 0.72, 0.82), roughness=0.22, coat_weight=0.45),
                                   tile_size_m=1.5, tint=(0.78, 0.88, 0.98), tint_strength=0.38, roughness_scale=0.28, roughness_bias=0.10, normal_strength=0.60, coat_weight=0.52),
            "indigo_deco": _ph_or("MallIndigoDeco", "blue_plaster_weathered",
                                  make_anime_pbr_material("MallIndigoDecoFB", (0.16, 0.20, 0.40), roughness=0.26, coat_weight=0.48),
                                  tile_size_m=1.8, tint=(0.24, 0.34, 0.66), tint_strength=0.76, roughness_scale=0.38, roughness_bias=0.16, normal_strength=0.82, coat_weight=0.45),
            "column": _ph_or("MallColumn", "brushed_concrete_03",
                             make_anime_pbr_material("MallColumnFB", (0.46, 0.44, 0.54), roughness=0.22, coat_weight=0.55),
                             tile_size_m=1.7, tint=(0.74, 0.72, 0.86), tint_strength=0.46, roughness_scale=0.46, roughness_bias=0.20, normal_strength=0.92, coat_weight=0.28, ao_strength=0.44),
            "marble_dark": _ph_or("MallMarbleDark", "granite_tile_02",
                                  make_anime_pbr_material("MallMarbleDarkFB", (0.14, 0.16, 0.22), roughness=0.12, coat_weight=0.80),
                                  tile_size_m=1.4, tint=(0.24, 0.28, 0.40), tint_strength=0.75, roughness_scale=0.24, roughness_bias=0.06, normal_strength=0.60, coat_weight=0.78),
            "wood": _ph_or("MallWood", "american_walnut_veneer",
                           make_anime_pbr_material("MallWoodFB", (0.48, 0.26, 0.14), roughness=0.34, coat_weight=0.35),
                           tile_size_m=1.4, tint=(0.92, 0.74, 0.58), tint_strength=0.32, roughness_scale=0.40, roughness_bias=0.18, normal_strength=0.78, coat_weight=0.38),
            "wood_dark": _ph_or("MallWoodDark", "dark_wood",
                                make_anime_pbr_material("MallWoodDarkFB", (0.26, 0.14, 0.08), roughness=0.40),
                                tile_size_m=1.2, tint=(0.82, 0.68, 0.58), tint_strength=0.30, roughness_scale=0.45, roughness_bias=0.22, normal_strength=0.82, coat_weight=0.24),
            "brass": make_anime_pbr_material("MallBrass", (0.94, 0.68, 0.20), roughness=0.16, metallic=0.94, ao_strength=0.26),
            "skylight": _ph_or("SkylightSteel", "metal_plate_02",
                               make_anime_pbr_material("SkylightSteelFB", (0.24, 0.28, 0.38), roughness=0.24, metallic=0.65),
                               tile_size_m=2.0, tint=(0.40, 0.48, 0.68), tint_strength=0.60, roughness_scale=0.35, roughness_bias=0.16, normal_strength=0.65, metallic=0.72),
            "brushed_steel": _ph_or("MallBrushedSteel", "metal_plate_02",
                                    make_anime_pbr_material("MallBrushedSteelFB", (0.72, 0.78, 0.86), roughness=0.18, metallic=0.92),
                                    tile_size_m=1.2, tint=(0.88, 0.94, 1.0), tint_strength=0.25, roughness_scale=0.28, roughness_bias=0.10, normal_strength=0.62, metallic=0.92),
            "dark_steel": _ph_or("MallDarkSteel", "metal_plate_02",
                                 make_anime_pbr_material("MallDarkSteelFB", (0.12, 0.15, 0.22), roughness=0.30, metallic=0.82),
                                 tile_size_m=1.2, tint=(0.24, 0.28, 0.40), tint_strength=0.76, roughness_scale=0.36, roughness_bias=0.16, normal_strength=0.72, metallic=0.84),
            "bark": make_anime_pbr_material("PalmBark", (0.30, 0.18, 0.11), roughness=0.82, ao_strength=0.40, noise_scale=8.0, noise_amount=0.18),
            "palm_green": make_anime_pbr_material("PalmGreen", (0.10, 0.48, 0.32), roughness=0.42, coat_weight=0.24, ao_strength=0.40, noise_scale=4.0, noise_amount=0.16),
            "water": make_anime_pbr_material("FountainWater", (0.04, 0.88, 1.0), roughness=0.05, coat_weight=0.9, ao_strength=0.0, emission_color=(0.04, 0.85, 1.0), emission_strength=2.6),
            "glow_warm": make_anime_pbr_material("ShopGlowWarm", (1.0, 0.72, 0.24), roughness=0.20, ao_strength=0.0, emission_color=(1.0, 0.60, 0.14), emission_strength=4.2),
            "glow_cool": make_anime_pbr_material("ShopGlowCool", (0.08, 0.92, 1.0), roughness=0.20, ao_strength=0.0, emission_color=(0.06, 0.92, 1.0), emission_strength=4.8),
            "glow_rose": make_anime_pbr_material("ShopGlowRose", (1.0, 0.12, 0.56), roughness=0.20, ao_strength=0.0, emission_color=(1.0, 0.10, 0.52), emission_strength=5.2),
            "glow_xray": make_anime_pbr_material("ShopGlowXray", (0.06, 0.94, 1.0), roughness=0.12, ao_strength=0.0, emission_color=(0.06, 0.94, 1.0), emission_strength=5.2),
            "led_cove": make_anime_pbr_material("LedCoveStrip", (1.0, 0.16, 0.58), roughness=0.08, ao_strength=0.0, emission_color=(1.0, 0.12, 0.54), emission_strength=6.8),
            "awn_royal": make_anime_pbr_material("AwnRoyal", (0.12, 0.34, 0.84), roughness=0.58, ao_strength=0.40),
            "awn_crimson": make_anime_pbr_material("AwnCrimson", (0.80, 0.10, 0.26), roughness=0.52, ao_strength=0.40),
            "awn_cream": make_anime_pbr_material("AwnCream", (0.80, 0.72, 0.66), roughness=0.54, ao_strength=0.36),
            "awn_coral": make_anime_pbr_material("AwnCoral", (0.96, 0.26, 0.38), roughness=0.54, ao_strength=0.38),
            "awn_emerald": make_anime_pbr_material("AwnEmerald", (0.08, 0.56, 0.36), roughness=0.58, ao_strength=0.40),
            "awn_teal": make_anime_pbr_material("AwnTeal", (0.06, 0.54, 0.64), roughness=0.52, ao_strength=0.38),
            "cone_orange": make_anime_pbr_material("SafetyConeOrange", (1.0, 0.34, 0.06), roughness=0.28, ao_strength=0.26),
            "caution_yellow": make_anime_pbr_material("CautionYellow", (1.0, 0.82, 0.06), roughness=0.24, ao_strength=0.26),
            "lamp_glow": make_anime_pbr_material("LampGlow", (1.0, 0.84, 0.44), roughness=0.10, ao_strength=0.0, emission_color=(1.0, 0.70, 0.20), emission_strength=4.2),
            "pit_dark": _ph_or("PitConcrete", "brushed_concrete_03",
                               make_anime_pbr_material("PitConcreteFB", (0.12, 0.15, 0.22), roughness=0.84, ao_strength=0.40),
                               tile_size_m=1.8, tint=(0.24, 0.28, 0.38), tint_strength=0.75, roughness_scale=0.45, roughness_bias=0.45, normal_strength=0.85),
            "prop_book1": make_anime_pbr_material("PropBookRed", (0.86, 0.22, 0.28), roughness=0.48, ao_strength=0.28),
            "prop_book2": make_anime_pbr_material("PropBookBlue", (0.20, 0.52, 0.88), roughness=0.48, ao_strength=0.28),
            "prop_pastry": make_anime_pbr_material("PropPastry", (0.94, 0.70, 0.30), roughness=0.44, ao_strength=0.28),
        }

    glass_m = bpy.data.materials.new("MallGlassMat")
    glass_m.use_nodes = True
    if hasattr(glass_m, "surface_render_method"):
        glass_m.surface_render_method = "BLENDED"
    if hasattr(glass_m, "use_raytrace_refraction"):
        glass_m.use_raytrace_refraction = False
    gb = glass_m.node_tree.nodes.get("Principled BSDF")
    gb.inputs["Base Color"].default_value = (0.72, 0.88, 1.0, 1.0)
    gb.inputs["Roughness"].default_value = 0.08
    gb.inputs["Alpha"].default_value = 0.14
    if "Specular IOR Level" in gb.inputs:
        gb.inputs["Specular IOR Level"].default_value = 0.25
    mats["glass"] = glass_m

    # ---------------- 1. LUXURY MARBLE GROUND FLOOR WITH FULL-CLEARANCE RECESSED ESCALATOR PIT ----------------
    # Pit extends cleanly past where the underside return track & return steps rise above Z = +0.04m
    # (`spec.X_SLOPE_START + 1.85`), guaranteeing ZERO return steps or rails EVER clip through marble floor tiles!
    pit_x0 = spec.X0 - 0.56
    pit_x1 = spec.X_SLOPE_START + 1.85
    pit_len = pit_x1 - pit_x0
    _box("GF_Left", (pit_x0 + 17.5, 18.0, 0.20), (-17.5 + (pit_x0 + 17.5) * 0.5, 0.0, -0.10), terrazzo, mall_root)
    _box("GF_Right", (15.0 - pit_x1, 18.0, 0.20), (pit_x1 + (15.0 - pit_x1) * 0.5, 0.0, -0.10), terrazzo, mall_root)
    _box("GF_Back", (pit_len, 8.34, 0.20), ((pit_x0 + pit_x1) * 0.5, 4.83, -0.10), terrazzo, mall_root)
    _box("GF_Front", (pit_len, 8.34, 0.20), ((pit_x0 + pit_x1) * 0.5, -4.83, -0.10), terrazzo, mall_root)
    _box("GF_PitBottom", (pit_len + 0.4, 1.50, 0.12), ((pit_x0 + pit_x1) * 0.5, 0.0, -1.20), mats["pit_dark"], mall_root)
    _box("GF_PitWallBack", (pit_len + 0.14, 0.06, 1.11), ((pit_x0 + pit_x1) * 0.5, 0.696, -0.648), mats["pit_dark"], mall_root)
    _box("GF_PitWallLeft", (0.06, 1.38, 1.11), (pit_x0 - 0.03, 0.0, -0.648), mats["pit_dark"], mall_root)
    _box("GF_PitWallRight", (0.06, 1.38, 1.11), (pit_x1 + 0.03, 0.0, -0.648), mats["pit_dark"], mall_root)
    pit_cover = _box("GF_PitCover", (pit_len, 1.32, 0.20), ((pit_x0 + pit_x1) * 0.5, 0.0, -0.10), terrazzo, mall_root)

    # Flush architectural brass floor inlays cleanly broken around MallFountain & MallBench (ZERO bottom-Z overlaps!)
    _box("GF_BrassInlay_L", (4.10, 0.07, 0.004), (-9.15, 2.05, 0.002), mats["brass"], mall_root)
    _box("GF_BrassInlay_R", (14.90, 0.07, 0.004), (5.35, 2.05, 0.002), mats["brass"], mall_root)

    ground_collider = _box("GroundFloorCollider", (30.0, 20.0, 0.04), (0.0, 0.0, -0.02), terrazzo, mall_root)
    ground_collider.hide_render = True
    add_passive_collider(ground_collider, friction=0.6)

    # ---------------- 2. SECOND-FLOOR MEZZANINE + WARM LED FASCIA + TOGGLEABLE FRONT CORNER ----------------
    bay_x0 = spec.X_COMB + 0.34
    bay_x_split = spec.X_COMB + 0.62
    bay_x1 = spec.X_TOP_SP + 1.85
    bay_len = bay_x1 - bay_x0
    bay_front_len = bay_x_split - bay_x0
    bay_main_len = bay_x1 - bay_x_split
    side_x0 = spec.X_COMB + 0.16
    side_len = bay_x1 - side_x0
    u_far_w = 12.5 - bay_len
    # Terminate UpperDeckBack & UpperDeckFar cleanly at y = 3.495 where BackGalleryDeck begins (ZERO coplanar Z-fighting!)
    _box("UpperDeckFar", (u_far_w, 10.495, 0.22), (bay_x1 + u_far_w * 0.5, -1.7525, spec.H_FLOOR - 0.11), terrazzo, mall_root)
    _box("UpperDeckBack", (side_len, 2.835, 0.22), ((side_x0 + bay_x1) * 0.5, 2.0775, spec.H_FLOOR - 0.11), terrazzo, mall_root)

    top_hatch_front = bpy.data.objects.new("TopAccessHatchFront_Root", None)
    top_hatch_front.parent = mall_root
    scene.collection.objects.link(top_hatch_front)
    _box("TopAccessHatchFront", (bay_front_len, 1.32, 0.016), ((bay_x0 + bay_x_split) * 0.5, 0.0, spec.H_FLOOR - 0.008), terrazzo, top_hatch_front)
    _box("TopAccessHatchTrimFront", (bay_front_len, 0.030, 0.074), ((bay_x0 + bay_x_split) * 0.5, -0.645, spec.H_FLOOR - 0.044), mats["brass"], top_hatch_front, bevel=0.006)

    top_hatch_root = bpy.data.objects.new("TopAccessHatch_Root", None)
    top_hatch_root.parent = mall_root
    scene.collection.objects.link(top_hatch_root)
    _box("TopAccessHatch", (bay_main_len, 1.32, 0.016), ((bay_x_split + bay_x1) * 0.5, 0.0, spec.H_FLOOR - 0.008), terrazzo, top_hatch_root)
    _box("TopAccessHatchTrim", (bay_main_len, 0.030, 0.074), ((bay_x_split + bay_x1) * 0.5, -0.645, spec.H_FLOOR - 0.044), mats["brass"], top_hatch_root, bevel=0.006)

    rigid_lip = _box("RigidLandingEdge", (0.32, 1.32, 0.22), (spec.X_COMB + 0.18, 0.0, spec.H_FLOOR - 0.11), mats["brushed_steel"], mall_root, bevel=0.006)
    rigid_lip.hide_viewport = True
    rigid_lip.hide_render = True

    upper_collider = _box("UpperFloorCollider", (14.0, 14.0, 0.04), (spec.X_COMB + 6.8, 0.0, spec.H_FLOOR - 0.02), terrazzo, mall_root)
    upper_collider.hide_render = True
    add_passive_collider(upper_collider, friction=0.6)

    # Mezzanine void-edge fascia & railing terminate cleanly at BackGallery edge y = 3.495 / 3.55 (crisp 90-deg L-corner, ZERO storefront clipping!)
    _box("FasciaBack", (0.20, 2.835, 0.32), (spec.X_COMB + 0.06, 2.0775, spec.H_FLOOR - 0.162), mats["wood"], mall_root, bevel=0.012)
    # Exact 0.0mm flush 90-deg L-corner miter with BackGalleryLED (identical Z = H_FLOOR - 0.22, meets at y=3.495, x=X_COMB-0.036!)
    _box("FasciaBackLED", (0.044, 2.835, 0.032), (spec.X_COMB - 0.058, 2.0775, spec.H_FLOOR - 0.22), mats["led_cove"], mall_root)
    for _ro in (
        _box("GlassRailBack", (0.03, 2.87, 0.94), (spec.X_COMB + 0.06, 2.095, spec.H_FLOOR + 0.47), mats["glass"], mall_root),
        _box("BrassRailBack", (0.065, 2.86, 0.048), (spec.X_COMB + 0.06, 2.090, spec.H_FLOOR + 0.968), mats["brass"], mall_root, bevel=0.01),
    ):
        _ro.visible_shadow = False
    for k, py in enumerate((0.85, 2.18, 3.50)):
        _box(f"StanchionBack_{k}", (0.052, 0.046, 0.94), (spec.X_COMB + 0.06, py, spec.H_FLOOR + 0.47), mats["brass"], mall_root, bevel=0.006)

    front_mezz_root = bpy.data.objects.new("FrontMezzCorner_Root", None)
    front_mezz_root.parent = mall_root
    scene.collection.objects.link(front_mezz_root)
    _box("UpperDeckFront", (side_len, 6.34, 0.22), ((side_x0 + bay_x1) * 0.5, -3.83, spec.H_FLOOR - 0.11), terrazzo, front_mezz_root)
    _box("FasciaFront", (0.20, 3.80, 0.32), (spec.X_COMB + 0.06, -2.56, spec.H_FLOOR - 0.162), mats["wood"], front_mezz_root, bevel=0.012)
    front_mezz_rail = bpy.data.objects.new("FrontMezzRail_Root", None)
    front_mezz_rail.parent = front_mezz_root
    scene.collection.objects.link(front_mezz_rail)
    for _ro in (
        _box("GlassRailFront", (0.03, 3.70, 0.94), (spec.X_COMB + 0.06, -2.61, spec.H_FLOOR + 0.47), mats["glass"], front_mezz_rail),
        _box("BrassRailFront", (0.065, 3.736, 0.048), (spec.X_COMB + 0.06, -2.628, spec.H_FLOOR + 0.968), mats["brass"], front_mezz_rail, bevel=0.01),
    ):
        _ro.visible_shadow = False
    for k in range(3):
        py = -0.85 - k * 1.45
        _box(f"StanchionFront_{k}", (0.052, 0.046, 0.94), (spec.X_COMB + 0.06, py, spec.H_FLOOR + 0.47), mats["brass"], front_mezz_rail, bevel=0.006)

    # ---------------- 3. 2-STORY DISTINCT & FUNNY ANIME MALL STOREFRONTS (ZERO COPLANAR OVERLAP!) ----------------
    # BackMallWall front face sits cleanly at y = 5.98 - 0.16 = 5.82 (strictly behind all shop interiors y <= 5.66!)
    # Extend far-left architecture cleanly to x = -16.0 in witness_noir so Shot 1 NEVER sees an incomplete mall edge!
    _bm_w, _bm_cx = (38.0, -1.0) if _witness else (26.0, 0.8)
    _bg_w, _bg_cx = (36.0, -1.0) if _witness else (24.0, 0.8)
    _box("BackMallWall", (_bm_w, 0.32, 5.56), (_bm_cx, 5.98, 2.78), mats["wall_warm"], mall_root)
    _box("BackGalleryDeck", (_bg_w, 2.25, 0.24), (_bg_cx, 4.62, spec.H_FLOOR - 0.12), mats["wood"], mall_root, bevel=0.015)
    # Gallery void-edge LED & safety balustrade span strictly across open atrium drop-off (x <= X_COMB + 0.06) meeting GlassRailBack cleanly!
    gal_x0 = -15.5 if _witness else -11.2
    gal_x1 = spec.X_COMB + 0.06
    gal_len = gal_x1 - gal_x0
    gal_cx = 0.5 * (gal_x0 + gal_x1)
    # Miters 0.0mm flush into FasciaBackLED at (x = X_COMB - 0.036, y = 3.473, z = H_FLOOR - 0.22)!
    led_x1 = spec.X_COMB - 0.036
    led_len = led_x1 - gal_x0
    led_cx = 0.5 * (gal_x0 + led_x1)
    _box("BackGalleryLED", (led_len, 0.044, 0.032), (led_cx, 3.473, spec.H_FLOOR - 0.22), mats["led_cove"], mall_root)
    for _ro in (
        _box("BackGalleryGlass", (gal_len, 0.028, 0.94), (gal_cx, 3.55, spec.H_FLOOR + 0.47), mats["glass"], mall_root),
        _box("BackGalleryRail", (gal_len + 0.032, 0.072, 0.048), (gal_cx + 0.016, 3.55, spec.H_FLOOR + 0.968), mats["brass"], mall_root, bevel=0.012),
    ):
        _ro.visible_shadow = False
    _st_start = -14.8 if _witness else -9.5
    for k in range(16 if _witness else 11):
        px = _st_start + k * 1.44
        if px <= gal_x1 - 0.10:
            _box(f"GalStanchion_{k}", (0.046, 0.048, 0.94), (px, 3.55, spec.H_FLOOR + 0.47), mats["brass"], mall_root, bevel=0.006)
    _box("UpperCorniceBeam", (_bg_w + 0.5, 0.44, 0.30), (_bg_cx, 5.40, 5.42), mats["column"], mall_root, bevel=0.02)

    shops = [
        # (sx, sz, name, title, subtitle, bg, fg, acc, sign_style, facade_mat, win_mat, kind)
        # 6 completely distinct, realistic, dry-humor mall businesses (NO repetitive subtitles or repeated jokes!)
        (-4.2, 0.0, "Shop_Hindsight", "HINDSIGHT", "O P T I C A L",
         "#4c0519", "#fffbeb", "#fcd34d", "pill_boutique", mats["ivory_stone"], mats["glow_rose"], "optical"),
        (0.6, 0.0, "Shop_LegDay", "LEG DAY FITNESS", "PERMANENTLY CLOSED",
         "#111827", "#f8fafc", "#f59e0b", "hazard_billboard", mats["dark_steel"], mats["glow_warm"], "gym"),
        (5.4, 0.0, "Shop_RockBottom", "ROCK BOTTOM", "",
         "#451a03", "#fffbeb", "#fbbf24", "cafe_lantern", mats["wood"], mats["glow_warm"], "cafe"),
        (-4.2, spec.H_FLOOR, "Shop_SoftLanding", "SOFT LANDING", "",
         "#064e3b", "#fde68a", "#34d399", "floating_channel", mats["emerald_wall"], mats["glow_cool"], "bedding"),
        (0.6, spec.H_FLOOR, "Shop_MezzClinic", "MEZZANINE CLINIC", "WALK-INS WELCOME",
         "#f8fafc", "#0f172a", "#ef4444", "clinic_cross", mats["clinic_white"], mats["glow_cool"], "clinic"),
        (5.4, spec.H_FLOOR, "Shop_Law", "PEARSON & COLE", "PERSONAL INJURY LAW",
         "#0f172a", "#fef3c7", "#38bdf8", "artdeco_marquee", mats["indigo_deco"], mats["glow_warm"], "law"),
    ]
    if _witness:
        # Complete BOTH far-left (Shot 1) AND far-right (Beats 4-6C side-panel) promenades with lit neon storefronts (ZERO black void spawn/vanish!)
        shops.extend([
            (-9.0, 0.0, "Shop_KowloonArcade", "KOWLOON ARCADE", "OPEN 24 HOURS",
             "#2e0648", "#fef08a", "#38bdf8", "pill_boutique", mats["indigo_deco"], mats["glow_rose"], "optical"),
            (-9.0, spec.H_FLOOR, "Shop_MidnightRamen", "MIDNIGHT RAMEN", "NOODLE BAR",
             "#450a0a", "#fef3c7", "#fb923c", "artdeco_marquee", mats["wood_dark"], mats["glow_warm"], "cafe"),
            (10.2, 0.0, "Shop_MetroBooks", "METRO BOOKS", "OPEN LATE",
             "#1e1b4b", "#fef08a", "#38bdf8", "pill_boutique", mats["indigo_deco"], mats["glow_warm"], "optical"),
            (10.2, spec.H_FLOOR, "Shop_AtriumGallery", "ATRIUM GALLERY", "2F EAST",
             "#064e3b", "#fde68a", "#34d399", "artdeco_marquee", mats["emerald_wall"], mats["glow_cool"], "law"),
        ])

    for sx, sz, sname, title, sub, bg, fg, acc, sign_style, fac_mat, win_m, kind in shops:
        sg = bpy.data.objects.new(sname, None)
        sg.location = Vector((sx, 5.38, sz))
        sg.parent = mall_root
        scene.collection.objects.link(sg)

        # STRICTLY NON-OVERLAPPING ARCHITECTURAL PORTAL (ZERO COPLANAR Z-FIGHTING!):
        #   - Pilasters: z in [0.00, 1.66], x in [-1.95,-1.69] & [+1.69,+1.95]
        #   - Header fascia: z in [1.68, 2.46] (2cm crisp reveal ABOVE pilasters -> ZERO overlap!)
        #   - Kickplate: x in [-1.67, +1.67], z in [0.00, 0.28] (2cm gap from pilasters -> ZERO overlap!)
        #   - Glowing interior back wall: y_local = +0.24 (world y = 5.62, 20cm clear in front of BackMallWall!)
        _box(f"{sname}_PilL", (0.26, 0.36, 1.66), (-1.82, -0.06, 0.83), fac_mat, sg, bevel=0.012)
        _box(f"{sname}_PilR", (0.26, 0.36, 1.66), (1.82, -0.06, 0.83), fac_mat, sg, bevel=0.012)
        _box(f"{sname}_Hdr", (3.90, 0.36, 0.78), (0.0, -0.06, 2.07), fac_mat, sg, bevel=0.014)
        _box(f"{sname}_Kick", (3.34, 0.28, 0.28), (0.0, -0.05, 0.14), mats["marble_dark"], sg, bevel=0.008)

        if _witness and f"shop_interior_{kind}" in _wtex:
            int_mat = make_graphic_panel_material(f"{sname}_IntMat", _wtex[f"shop_interior_{kind}"], emission_strength=1.55, roughness=0.24, coat_weight=0.20)
            create_uv_quad_y(f"{sname}_Glow", 3.32, 1.38, (0.0, 0.22, 0.98), int_mat, sg)
        else:
            _box(f"{sname}_Glow", (3.32, 0.03, 1.38), (0.0, 0.24, 0.98), win_m, sg)
        _box(f"{sname}_IntLED", (3.12, 0.10, 0.035), (0.0, 0.06, 1.62), mats["led_cove"], sg)

        # Bespoke 3D Window Display & Architectural Canopy per Store (EVERY store completely unique!)
        if kind == "optical":
            # HINDSIGHT OPTICAL: Illuminated marble eyewear pedestals with sleek designer glasses + striped Parisian awning!
            for idx_p, (px, ph) in enumerate(((-1.05, 0.42), (-0.35, 0.62), (0.35, 0.54), (1.05, 0.38))):
                _cyl_z(f"{sname}_Ped_{idx_p}", 0.18, 0.18, ph, (px, 0.02, 0.28 + ph * 0.5), mats["ivory_stone"], sg, segs=24)
                _cyl_z(f"{sname}_PedRim_{idx_p}", 0.19, 0.19, 0.025, (px, 0.02, 0.28 + ph + 0.012), mats["brass"], sg, segs=24)
                # Stylized designer eyeglasses resting on pedestal (twin round lenses + gold bridge)
                gz = 0.28 + ph + 0.065
                _cyl_y(f"{sname}_LensL_{idx_p}", 0.042, 0.016, (px - 0.055, -0.02, gz), mats["dark_steel"], sg, segs=18)
                _cyl_y(f"{sname}_LensR_{idx_p}", 0.042, 0.016, (px + 0.055, -0.02, gz), mats["dark_steel"], sg, segs=18)
                _box(f"{sname}_Bridge_{idx_p}", (0.036, 0.014, 0.014), (px, -0.02, gz + 0.008), mats["brass"], sg)
            for si in range(9):
                ax = -1.60 + si * 0.40
                amat = mats["awn_crimson"] if si % 2 == 0 else mats["awn_cream"]
                _box(f"{sname}_AwnS_{si}", (0.39, 0.66, 0.08), (ax, -0.44, 1.54), amat, sg, rot_x=-0.22, bevel=0.012)

        elif kind == "gym":
            # LEG DAY FITNESS (PERMANENTLY CLOSED): Abandoned stair-stepper machines & dumbbell rack inside window!
            for si, sx_m in enumerate((-0.92, -0.14)):
                # Stylized dark-steel stair-stepper silhouette
                _box(f"{sname}_StepBase_{si}", (0.48, 0.34, 0.14), (sx_m, 0.04, 0.35), mats["dark_steel"], sg, bevel=0.008)
                for k in range(3):
                    _box(f"{sname}_Stp_{si}_{k}", (0.36, 0.10, 0.04), (sx_m, 0.02 + k * 0.06, 0.48 + k * 0.11), mats["brushed_steel"], sg)
                _box(f"{sname}_ConsoleP_{si}", (0.05, 0.05, 0.62), (sx_m - 0.18, 0.02, 0.72), mats["dark_steel"], sg)
                _box(f"{sname}_Console_{si}", (0.28, 0.12, 0.18), (sx_m - 0.16, 0.02, 1.04), mats["dark_steel"], sg, rot_x=0.35, bevel=0.008)
            # Dumbbell rack on right
            _box(f"{sname}_Rack", (0.96, 0.28, 0.32), (0.86, 0.04, 0.44), mats["dark_steel"], sg, bevel=0.008)
            for di in range(4):
                dx = 0.50 + di * 0.24
                _cyl_y(f"{sname}_Bell_{di}", 0.065, 0.18, (dx, 0.04, 0.66), mats["brushed_steel"], sg, segs=16)
            _box(f"{sname}_Canopy", (3.64, 0.68, 0.07), (0.0, -0.44, 1.56), mats["dark_steel"], sg, bevel=0.008)
            _box(f"{sname}_CanopyEdge", (3.66, 0.03, 0.05), (0.0, -0.78, 1.56), mats["caution_yellow"], sg)

        elif kind == "cafe":
            # LIQUID ANXIETY: Pastry display case + chrome espresso machine + slatted cedar timber pergola canopy!
            _box(f"{sname}_Base", (2.86, 0.40, 0.48), (0.0, 0.04, 0.52), mats["wood"], sg, bevel=0.012)
            _box(f"{sname}_CaseGlass", (1.65, 0.36, 0.38), (-0.52, 0.04, 0.96), mats["glass"], sg)
            for pi in range(4):
                px = -1.10 + pi * 0.38
                _cyl_z(f"{sname}_Tray_{pi}", 0.14, 0.13, 0.025, (px, 0.04, 0.78), mats["clinic_white"], sg, segs=18)
                _cyl_z(f"{sname}_Pastry_{pi}", 0.10, 0.07, 0.08, (px, 0.04, 0.84), mats["prop_pastry"], sg, segs=16)
            _box(f"{sname}_Espresso", (0.58, 0.34, 0.38), (0.86, 0.04, 0.96), mats["brushed_steel"], sg, bevel=0.015)
            _box(f"{sname}_EspTop", (0.52, 0.28, 0.04), (0.86, 0.04, 1.18), mats["awn_crimson"], sg, bevel=0.008)
            _box(f"{sname}_PergBeam", (3.62, 0.08, 0.08), (0.0, -0.74, 1.58), mats["wood_dark"], sg, bevel=0.006)
            for si in range(7):
                sx_b = -1.50 + si * 0.50
                _box(f"{sname}_PergSlat_{si}", (0.07, 0.58, 0.07), (sx_b, -0.45, 1.58), mats["wood"], sg, bevel=0.005)
            for bi in (-1.0, 0.0, 1.0):
                _cyl_z(f"{sname}_Bulb_{bi}", 0.06, 0.04, 0.09, (bi, -0.58, 1.44), mats["lamp_glow"], sg, segs=14)

        elif kind == "bedding":
            # SOFT LANDING: Plush luxury linen/bedding showroom — folded cashmere throws, pillow stack & glass-and-brass canopy!
            _box(f"{sname}_BedBase", (1.60, 0.44, 0.26), (-0.54, 0.06, 0.41), mats["wood"], sg, bevel=0.012)
            _box(f"{sname}_Mattress", (1.54, 0.42, 0.20), (-0.54, 0.06, 0.64), mats["awn_cream"], sg, bevel=0.032)
            _box(f"{sname}_Throw", (0.72, 0.44, 0.07), (-0.22, 0.05, 0.76), mats["awn_emerald"], sg, bevel=0.024)
            for pi, px_p in enumerate((-1.08, -0.78)):
                _box(f"{sname}_Pillow_{pi}", (0.28, 0.26, 0.16), (px_p, 0.08, 0.82), mats["clinic_white"], sg, rot_y=-0.28, bevel=0.045)
            # Stacked luxury folded linen & gift boxes on right
            for bi in range(4):
                bmat = (mats["awn_cream"], mats["awn_emerald"], mats["awn_cream"], mats["brass"])[bi]
                _box(f"{sname}_LinenStack_{bi}", (0.44 - bi * 0.03, 0.28, 0.14), (0.94, 0.06, 0.36 + bi * 0.15), bmat, sg, rot_z=0.10 * (bi - 1.5), bevel=0.022)
            _box(f"{sname}_GlassCan", (3.58, 0.64, 0.025), (0.0, -0.46, 1.57), mats["glass"], sg)
            _box(f"{sname}_BrassCanF", (3.62, 0.05, 0.05), (0.0, -0.78, 1.57), mats["brass"], sg, bevel=0.006)
            for bx in (-1.50, 0.0, 1.50):
                _box(f"{sname}_BrassRib_{bx}", (0.04, 0.58, 0.04), (bx, -0.46, 1.57), mats["brass"], sg)

        elif kind == "clinic":
            # DR. GOOD ENOUGH: Sleek Tokyo white curved reception counter + glowing cyan chart + white architectural louver canopy!
            _box(f"{sname}_RecDesk", (1.90, 0.38, 0.56), (-0.42, 0.02, 0.56), mats["clinic_white"], sg, bevel=0.015)
            _box(f"{sname}_RecTrim", (1.84, 0.02, 0.06), (-0.42, -0.18, 0.72), mats["awn_coral"], sg)
            _box(f"{sname}_ChartFrame", (0.72, 0.04, 0.88), (0.98, 0.16, 1.02), mats["dark_steel"], sg, bevel=0.008)
            _box(f"{sname}_ChartGlow", (0.62, 0.02, 0.78), (0.98, 0.13, 1.02), mats["glow_xray"], sg)
            for li in range(4):
                _box(f"{sname}_Louver_{li}", (3.58, 0.12, 0.036), (0.0, -0.28 - li * 0.15, 1.58), mats["clinic_white"], sg, bevel=0.006)
            for sx_l in (-1.78, 1.78):
                _box(f"{sname}_LouverSide_{sx_l}", (0.05, 0.62, 0.06), (sx_l, -0.50, 1.58), mats["awn_coral"], sg, bevel=0.006)

        else:
            # PEARSON & COLE (PERSONAL INJURY LAW): Real studio CC0 leather sofa & encyclopedia set in witness_noir, clean timber bookcase!
            if _witness and place_polyhaven_prop("sofa_03", f"{sname}_SofaCC0", (-0.64, 0.04, 0.29), target_height_m=0.72, rot_z_deg=0.0, parent=sg, visible_shadow=False):
                pass
            else:
                _box(f"{sname}_SofaSeat", (1.46, 0.42, 0.24), (-0.64, 0.04, 0.42), mats["awn_teal"], sg, bevel=0.025)
                _box(f"{sname}_SofaBack", (1.46, 0.14, 0.44), (-0.64, 0.18, 0.73), mats["awn_teal"], sg, bevel=0.022)
            # Law library mahogany bookcase lined with colorful legal volumes on right!
            _box(f"{sname}_CaseBack", (1.10, 0.28, 1.18), (0.86, 0.10, 0.87), mats["wood_dark"], sg, bevel=0.010)
            for row in range(3):
                rz_b = 0.48 + row * 0.34
                _box(f"{sname}_Shelf_{row}", (1.02, 0.26, 0.03), (0.86, 0.08, rz_b), mats["wood"], sg)
                if _witness and place_polyhaven_prop("book_encyclopedia_set_01", f"{sname}_BooksCC0_{row}", (0.86, 0.04, rz_b + 0.016), target_height_m=0.24, rot_z_deg=0.0, parent=sg, visible_shadow=False):
                    continue
                for bi in range(7):
                    bx_b = 0.44 + bi * 0.14
                    bmat = (mats["prop_book1"], mats["prop_book2"], mats["awn_emerald"], mats["wood"], mats["prop_book1"], mats["awn_royal"], mats["prop_book2"])[(bi + row * 2) % 7]
                    _box(f"{sname}_Vol_{row}_{bi}", (0.10, 0.18, 0.22 + (bi % 2) * 0.03), (bx_b, 0.06, rz_b + 0.13), bmat, sg)
            _box(f"{sname}_Awn", (3.64, 0.68, 0.08), (0.0, -0.44, 1.78), mats["awn_teal"], sg, rot_x=0.0, bevel=0.012)
            _box(f"{sname}_AwnTrim", (3.66, 0.03, 0.045), (0.0, -0.78, 1.75), mats["brass"], sg)

        # Clean brass window mullions & glass pane (strictly inside portal cavity, ZERO overlap with pilasters/kickplate!)
        for mx in (-0.68, 0.68):
            _box(f"{sname}_Mul_{mx}", (0.038, 0.045, 1.34), (mx, -0.17, 0.96), mats["brass"], sg)
        _box(f"{sname}_WinGlass", (3.30, 0.014, 1.32), (0.0, -0.19, 0.96), mats["glass"], sg)

        _build_bespoke_sign(f"{sname}_Sign", sign_style, title, sub, bg, fg, acc, mats, sg)

    # ---------------- 4. SMOOTH 48-SEG ARCHITECTURAL COLUMNS (STRICTLY CLEAR OF GALLERY GLASS!) ----------------
    # Columns sit at y = 3.06 (max back edge y = 3.28 < BackGalleryDeck front y = 3.495 -> ZERO column-glass clipping!)
    _col_xs = (-11.0, -6.4, -1.8, 3.0, 7.8) if _witness else (-6.4, -1.8, 3.0, 7.8)
    for cx in _col_xs:
        _cyl_z(f"MallCol_{cx}", 0.22, 0.20, 5.26, (cx, 3.06, 2.75), mats["column"], mall_root, segs=48)
        _cyl_z(f"MallColBase_{cx}", 0.28, 0.26, 0.24, (cx, 3.06, 0.12), mats["marble_dark"], mall_root, segs=48)
        _cyl_z(f"MallColRing_{cx}", 0.26, 0.26, 0.07, (cx, 3.06, 0.275), mats["brass"], mall_root, segs=48)
        _cyl_z(f"MallColMid_{cx}", 0.25, 0.25, 0.09, (cx, 3.06, spec.H_FLOOR - 0.12), mats["brass"], mall_root, segs=48)
        # Sleek brass architectural tie-bracket linking column cleanly to gallery deck edge!
        _box(f"MallColTie_{cx}", (0.14, 0.24, 0.14), (cx, 3.36, spec.H_FLOOR - 0.12), mats["brass"], mall_root, bevel=0.008)
        _cyl_z(f"MallColCap_{cx}", 0.22, 0.30, 0.20, (cx, 3.06, 5.38), mats["column"], mall_root, segs=48)

    _build_skylight_vault_and_sunbeams(mall_root, mats, scene)

    # Smooth Glowing Designer Pendant Globes aligned cleanly with structural bays (NEVER blocking store signs!)
    for i, bx in enumerate(_col_xs):
        _cyl_z(f"LampCord_{i}", 0.014, 0.014, 0.90, (bx, 2.72, 5.08), mats["brass"], mall_root, segs=12)
        if _witness and place_polyhaven_prop("modern_ceiling_lamp_01", f"LampFixtureCC0_{i}", (bx, 2.72, 4.40), target_height_m=0.46, rot_z_deg=i * 35.0, parent=mall_root, visible_shadow=False):
            bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=14, radius=0.085, location=(bx, 2.72, 4.50))
            gl = bpy.context.active_object
            gl.name = f"LampGlobe_{i}"
            _shade_smooth(gl)
            gl.data.materials.append(mats["lamp_glow"])
            gl.parent = mall_root
        else:
            _cyl_z(f"LampCap_{i}", 0.06, 0.09, 0.07, (bx, 2.72, 4.74), mats["brass"], mall_root, segs=24)
            bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=20, radius=0.155, location=(bx, 2.72, 4.56))
            gl = bpy.context.active_object
            gl.name = f"LampGlobe_{i}"
            _shade_smooth(gl)
            gl.data.materials.append(mats["lamp_glow"])
            gl.parent = mall_root

    # Smooth Sparkling Turquoise Atrium Water Fountain (cleanly clear of MallCol_-6.4, MallBench & promenade!)
    f_root = bpy.data.objects.new("MallFountain", None)
    f_root.location = Vector((-5.50, 1.50, 0.0))
    f_root.parent = mall_root
    scene.collection.objects.link(f_root)
    _cyl_z("FountainBasin", 1.28, 1.18, 0.40, (0, 0, 0.20), mats["column"], f_root, segs=48)
    _cyl_z("FountainRim", 1.30, 1.30, 0.055, (0, 0, 0.428), mats["brass"], f_root, segs=48)
    _cyl_z("FountainWater", 1.05, 1.05, 0.05, (0, 0, 0.37), mats["water"], f_root, segs=48)
    _cyl_z("FountainPillar", 0.26, 0.18, 1.08, (0, 0, 0.56), mats["column"], f_root, segs=36)
    _cyl_z("FountainBowl", 0.24, 0.48, 0.16, (0, 0, 1.12), mats["column"], f_root, segs=36)
    _cyl_z("FountainJet", 0.12, 0.05, 0.55, (0, 0, 1.42), mats["water"], f_root, segs=24)

    _build_slatted_bench("MallBench", (-3.4, 2.25, 0.0), mats, mall_root)
    # Positioned strictly in open architectural bays >= 1.65m clear of ALL 4 columns (-6.4, -1.8, 3.0, 7.8, y=3.06),
    # BackGalleryDeck soffit (z=2.63m), MallFountain, MallBench, and walking lanes -> ZERO leaf-column or plinth clips!
    _ph_plants = ("pachira_aquatica_01", "calathea_orbifolia_01", "pachira_aquatica_01", "potted_plant_04", "potted_plant_04", "calathea_orbifolia_01")
    for idx, (tx, ty, tz, ts) in enumerate((
        (-8.20, 2.75, 0.0, 0.90),
        (0.65, 3.22, 0.0, 0.65),
        (5.40, 2.95, 0.0, 0.72),
        (9.50, 2.75, 0.0, 0.90),
        (spec.X_COMB + 2.28, 2.86, spec.H_FLOOR, 0.74),
        (-8.35, 4.42, spec.H_FLOOR, 0.68),
    )):
        if _witness:
            pid = _ph_plants[idx % len(_ph_plants)]
            p_h = 1.85 * ts if pid == "pachira_aquatica_01" else 1.25 * ts
            if place_polyhaven_prop(pid, f"MallPlantCC0_{idx}", (tx, ty, tz), target_height_m=p_h, rot_z_deg=idx * 57.0, parent=mall_root):
                continue
        _build_architectural_palm(f"MallPalm_{idx}", (tx, ty, tz), ts, mats, mall_root)

    # ---------------- 5. HONG KONG NEON-NOIR 'THE WITNESS' STUDIO-GRADE ASSETS & GRAPHICS (witness_noir ONLY!) ----------------
    if _witness:
        # 5A) Nocturnal Hong Kong Neon Skyscraper Backdrop visible through the arched atrium skylight (eliminates dead black sky!)
        if "hk_skyline_backdrop" in _wtex:
            sky_mat = make_graphic_panel_material("WitnessHKSkylineMat", _wtex["hk_skyline_backdrop"], emission_strength=1.85, roughness=0.85, coat_weight=0.0)
            create_uv_quad_y("HKSkylineBackdrop", 44.0, 14.0, (-1.5, 9.6, 8.8), sky_mat, mall_root, rot_x=math.radians(14.0))

        # 5A-West) Architectural West-End Neon Glass Atrium Facade at x = -12.6 (closes off far-left view completely — ZERO black void in Shot 1!)
        _box("WestAtriumWall", (0.28, 12.6, 5.60), (-12.6, 0.2, 2.80), mats["slate"], mall_root)
        _box("WestAtriumGlowBand1", (0.06, 11.4, 0.055), (-12.44, 0.2, spec.H_FLOOR - 0.22), mats["led_cove"], mall_root)
        _box("WestAtriumGlowBand2", (0.06, 11.4, 0.045), (-12.44, 0.2, 5.15), mats["glow_cool"], mall_root)
        for wy_i, wy in enumerate((-4.0, -1.6, 0.8, 3.2, 5.2)):
            _box(f"WestMul_{wy_i}", (0.16, 0.14, 5.50), (-12.42, wy, 2.75), mats["dark_steel"], mall_root, bevel=0.008)
            _cyl_z(f"WestNeonRib_{wy_i}", 0.018, 0.018, 4.80, (-12.34, wy, 2.65), mats["glow_rose"] if wy_i % 2 == 0 else mats["glow_cool"], mall_root, segs=10)
        # Extra glowing neon directory kiosk & bench on the far-left promenade so Shot 1 foreground/midground feels rich & lived-in!
        _build_slatted_bench("MallBenchWest", (-8.6, 1.55, 0.0), mats, mall_root)

        # 5B) Crisp Bilingual Hong Kong Vertical Neon Blade Signs (UV-mapped graphic-novel neon + steel brackets + side neon tube!)
        for idx, cx in enumerate((-11.0, -6.4, -1.8, 3.0, 7.8)):
            nb = bpy.data.objects.new(f"NeonBlade_{idx}", None)
            # Mount overhead (Z=4.62 -> bottom edge 3.96m, 26cm cleanly above ALL 2F handrails at 3.70m!)
            nb.location = Vector((cx + 0.44, 3.06, 4.62))
            nb.parent = mall_root
            scene.collection.objects.link(nb)
            _box(f"NB_BrkTop_{idx}", (0.24, 0.04, 0.04), (-0.18, 0.0, 0.48), mats["dark_steel"], nb)
            _box(f"NB_BrkBot_{idx}", (0.24, 0.04, 0.04), (-0.18, 0.0, -0.48), mats["dark_steel"], nb)
            _box(f"NB_Frame_{idx}", (0.44, 0.075, 1.32), (0.08, 0.0, 0.0), mats["dark_steel"], nb, bevel=0.012)
            bkey = f"neon_blade_{idx % 4}"
            if bkey in _wtex:
                bmat = make_graphic_panel_material(f"NeonBladeMat_{idx}", _wtex[bkey], emission_strength=3.10, roughness=0.14, coat_weight=0.65)
                create_uv_quad_y(f"NB_FaceF_{idx}", 0.39, 1.24, (0.08, -0.044, 0.0), bmat, nb, facing_pos_y=False)
                create_uv_quad_y(f"NB_FaceB_{idx}", 0.39, 1.24, (0.08, +0.044, 0.0), bmat, nb, facing_pos_y=True)
            _cyl_z(f"NB_Tube_{idx}", 0.012, 0.012, 1.28, (0.31, 0.0, 0.0), mats["glow_cool"] if idx % 2 == 0 else mats["glow_rose"], nb, segs=12)

        # 5C) Illuminated Hong Kong Drink Vending Machines with crisp graphic drink display panels (clear of all walking lanes!)
        for idx, (vx, vy, vz, vkey) in enumerate((
            (-7.15, 4.78, 0.0, "vending_front_0"),
            (3.85, 4.78, 0.0, "vending_front_1"),
            (spec.X_COMB + 3.60, 4.78, spec.H_FLOOR, "vending_front_0"),
        )):
            vm = bpy.data.objects.new(f"NeonVending_{idx}", None)
            vm.location = Vector((vx, vy, vz))
            vm.parent = mall_root
            scene.collection.objects.link(vm)
            _box(f"VM_Body_{idx}", (0.96, 0.58, 1.92), (0.0, 0.0, 0.96), mats["dark_steel"], vm, bevel=0.022)
            _box(f"VM_SideTrimL_{idx}", (0.03, 0.60, 1.90), (-0.48, 0.0, 0.96), mats["brushed_steel"], vm, bevel=0.006)
            _box(f"VM_SideTrimR_{idx}", (0.03, 0.60, 1.90), (+0.48, 0.0, 0.96), mats["brushed_steel"], vm, bevel=0.006)
            if vkey in _wtex:
                vmat = make_graphic_panel_material(f"VendingMat_{idx}", _wtex[vkey], emission_strength=1.55, roughness=0.10, coat_weight=0.78)
                create_uv_quad_y(f"VM_Panel_{idx}", 0.84, 1.28, (0.0, -0.300, 1.22), vmat, vm, facing_pos_y=False)
            _box(f"VM_Slot_{idx}", (0.68, 0.08, 0.24), (0.0, -0.265, 0.34), mats["marble_dark"], vm, bevel=0.01)
            _box(f"VM_TopNeon_{idx}", (0.92, 0.04, 0.045), (0.0, -0.295, 1.89), mats["glow_warm"] if idx % 2 == 0 else mats["glow_rose"], vm)

        # 5D) Real Studio CC0 Metal Trash Bins, Asian Fire Extinguishers, CCTV Security Cameras & Fire Alarms!
        for idx, (bx, by, bz) in enumerate(((-6.95, 2.95, 0.0), (2.45, 2.95, 0.0), (spec.X_COMB + 3.45, 3.18, spec.H_FLOOR))):
            if not place_polyhaven_prop("metal_trash_can", f"MallBinCC0_{idx}", (bx, by, bz), target_height_m=0.76, rot_z_deg=idx * 40.0, parent=mall_root):
                _cyl_z(f"MallBin_{idx}", 0.18, 0.16, 0.72, (bx, by, bz + 0.36), mats["brushed_steel"], mall_root, segs=24)
                _cyl_z(f"MallBinLid_{idx}", 0.19, 0.19, 0.05, (bx, by, bz + 0.73), mats["dark_steel"], mall_root, segs=24)

        for idx, (fx, fy, fz, fyaw) in enumerate((
            (-6.68, 3.12, 0.0, -25.0),
            (spec.X_COMB + 3.28, 3.08, spec.H_FLOOR, -15.0),
        )):
            place_polyhaven_prop("korean_fire_extinguisher_01", f"FireExtCC0_{idx}", (fx, fy, fz), target_height_m=0.56, rot_z_deg=fyaw, parent=mall_root)

        # Realistic CCTV placement: ONLY 2 cameras mounted plumb-flush against column front face (y=2.68 -> plate seats into pillar y=2.85,
        # rot_x=0 keeps wall bracket vertical while built-in gimbal aims realistically downward across the escalator & lobby!)
        for idx, (cx, cyaw) in enumerate(((-1.8, +22.0), (3.0, -22.0))):
            place_polyhaven_prop("security_camera_01", f"CCTV_Col_{idx}", (cx, 2.68, 3.38), target_height_m=0.22, rot_z_deg=cyaw, rot_x_deg=0.0, parent=mall_root, visible_shadow=False)
        # Single realistic fire alarm pull-station on far-left exit column (NOT spammed on every pillar!)
        place_polyhaven_prop("fire_alarm", "FireAlarm_Col_0", (-6.4, 2.84, 1.48), target_height_m=0.16, rot_z_deg=0.0, parent=mall_root, visible_shadow=False)

        # 5E) Crisp Interactive-Looking Glowing Hong Kong Mall Directory Kiosks on 1F & 2F (ZERO blank flat glow blocks!)
        for idx, (kx, ky, kz, kkey) in enumerate((
            (-0.55, 2.85, 0.0, "kiosk_directory_0"),
            (spec.X_COMB + 2.75, 2.55, spec.H_FLOOR, "kiosk_directory_1"),
        )):
            dk = bpy.data.objects.new(f"NeonKiosk_{idx}", None)
            dk.location = Vector((kx, ky, kz))
            dk.parent = mall_root
            scene.collection.objects.link(dk)
            _box(f"DK_Base_{idx}", (0.76, 0.28, 0.08), (0.0, 0.0, 0.04), mats["dark_steel"], dk, bevel=0.012)
            _box(f"DK_Frame_{idx}", (0.70, 0.13, 1.78), (0.0, 0.0, 0.93), mats["dark_steel"], dk, bevel=0.016)
            _box(f"DK_SideRailL_{idx}", (0.025, 0.14, 1.74), (-0.35, 0.0, 0.93), mats["brushed_steel"], dk, bevel=0.005)
            _box(f"DK_SideRailR_{idx}", (0.025, 0.14, 1.74), (+0.35, 0.0, 0.93), mats["brushed_steel"], dk, bevel=0.005)
            if kkey in _wtex:
                kmat = make_graphic_panel_material(f"KioskScreenMat_{idx}", _wtex[kkey], emission_strength=1.55, roughness=0.08, coat_weight=0.85)
                create_uv_quad_y(f"DK_ScreenF_{idx}", 0.62, 1.12, (0.0, -0.074, 1.12), kmat, dk, facing_pos_y=False)
                create_uv_quad_y(f"DK_ScreenB_{idx}", 0.62, 1.12, (0.0, +0.074, 1.12), kmat, dk, facing_pos_y=True)
            _box(f"DK_Accent_{idx}", (0.64, 0.14, 0.04), (0.0, 0.0, 1.82), mats["glow_cool"] if idx == 0 else mats["glow_rose"], dk)

        # 5G) Hong Kong Neon Bokeh Fairy Bulbs along 2F gallery fascia, storefront eaves & skylight vault (BLAZING oval bokeh in dark noir!)
        bokeh_mats = (
            make_anime_pbr_material("BokehPink", (1.0, 0.14, 0.58), roughness=0.1, ao_strength=0.0, emission_color=(1.0, 0.12, 0.56), emission_strength=16.0),
            make_anime_pbr_material("BokehCyan", (0.06, 0.94, 1.0), roughness=0.1, ao_strength=0.0, emission_color=(0.06, 0.92, 1.0), emission_strength=16.0),
            make_anime_pbr_material("BokehGold", (1.0, 0.78, 0.18), roughness=0.1, ao_strength=0.0, emission_color=(1.0, 0.72, 0.14), emission_strength=15.0),
        )
        bulb_mesh = bpy.data.meshes.new("WitnessBokehBulbMesh")
        bm_b = bmesh.new()
        bmesh.ops.create_uvsphere(bm_b, u_segments=12, v_segments=8, radius=0.024)
        bm_b.to_mesh(bulb_mesh)
        bm_b.free()
        for p in bulb_mesh.polygons:
            p.use_smooth = True
        b_idx = 0
        # 1) String of vibrant Hong Kong neon bulbs spanning the entire mall including far-left AND far-right promenades!
        for row_y, row_z, x_vals in (
            (3.48, spec.H_FLOOR - 0.10, [x * 0.85 for x in range(-15, 15)]),
            (4.85, 1.62, [x * 0.95 for x in range(-13, 14)]),
            (4.85, spec.H_FLOOR + 1.62, [x * 0.95 for x in range(-13, 14)]),
            (4.20, 5.28, [x * 1.15 for x in range(-11, 12)]),
        ):
            for bx in x_vals:
                bm_obj = bpy.data.objects.new(f"WitnessBokehBulb_{b_idx}", bulb_mesh.copy())
                bm_obj.location = Vector((bx, row_y, row_z))
                bm_obj.data.materials.append(bokeh_mats[b_idx % 3])
                bm_obj.visible_shadow = False
                bm_obj.parent = mall_root
                scene.collection.objects.link(bm_obj)
                b_idx += 1

        # 5F) Studio-Grade Upright Yellow Wet-Floor Caution Sign (Real CC0 Photogrammetry `WetFloorSign_01`, + upright fallback!)
        for idx, (sx, sy, sz, syaw) in enumerate(((-3.98, 1.42, 0.0, 22.0), (spec.X_COMB + 0.34, 1.94, spec.H_FLOOR, -22.0))):
            if place_polyhaven_prop("WetFloorSign_01", f"CautionSignCC0_{idx}", (sx, sy, sz), target_height_m=0.62, rot_z_deg=syaw, parent=mall_root):
                continue
            # Upright A-frame fallback (`rot_x = -0.22` leans top of -Y leg toward +Y peak, `+0.22` leans +Y leg toward -Y peak!)
            cs = bpy.data.objects.new(f"CautionSign_{idx}", None)
            cs.location = Vector((sx, sy, sz))
            cs.rotation_euler = (0.0, 0.0, math.radians(syaw))
            cs.parent = mall_root
            scene.collection.objects.link(cs)
            _box(f"CS_A_{idx}", (0.28, 0.016, 0.56), (0.0, -0.072, 0.27), mats["caution_yellow"], cs, rot_x=-0.22, bevel=0.004)
            _box(f"CS_B_{idx}", (0.28, 0.016, 0.56), (0.0, +0.072, 0.27), mats["caution_yellow"], cs, rot_x=+0.22, bevel=0.004)
            _box(f"CS_Hinge_{idx}", (0.28, 0.040, 0.032), (0.0, 0.0, 0.545), mats["caution_yellow"], cs, bevel=0.006)
            if "caution_wet_floor" in _wtex:
                cmat = make_graphic_panel_material(f"CautionFaceMat_{idx}", _wtex["caution_wet_floor"], emission_strength=0.0, roughness=0.28, coat_weight=0.30)
                create_uv_quad_y(f"CS_FaceF_{idx}", 0.26, 0.50, (0.0, -0.083, 0.27), cmat, cs, rot_x=-0.22, facing_pos_y=False)
                create_uv_quad_y(f"CS_FaceB_{idx}", 0.26, 0.50, (0.0, +0.083, 0.27), cmat, cs, rot_x=+0.22, facing_pos_y=True)

        # Soft warm 1F under-gallery concourse soffit lights so shoppers behind/beneath the escalator NEVER emerge from pitch darkness!
        for l_i, lx_s in enumerate((1.5, 7.6)):
            ld = bpy.data.lights.new(f"Concourse1FSoffit_{l_i}", type="AREA")
            ld.energy = 58.0
            ld.color = (1.0, 0.90, 0.78)
            ld.shape = "RECTANGLE"
            ld.size = 4.2
            ld.size_y = 1.6
            if hasattr(ld, "use_shadow"):
                ld.use_shadow = False
            lo = bpy.data.objects.new(f"Concourse1FSoffit_{l_i}", ld)
            lo.location = Vector((lx_s, 4.10, 2.94))
            lo.rotation_euler = (0.0, 0.0, 0.0)
            lo.parent = mall_root
            scene.collection.objects.link(lo)

        # 5H) FULL 360-DEGREE BEAT 8 NEON-NOIR ATRIUM ENCLOSURE (South -Y + East +X facades, columns, neon blades, bokeh & skylight ribs!)
        # Parented to `beat8_360_root` so Beats 1-7 stay 100% unobstructed, then unhidden cleanly on hard cut `F_B7B` for the 360-deg dance orbit!
        beat8_360_root = bpy.data.objects.new("Beat8_360Enclosure_Root", None)
        beat8_360_root.parent = mall_root
        scene.collection.objects.link(beat8_360_root)

        # South Mall Wall & 2F South Gallery Deck (y = -6.70, facing +Y toward Hu Tao at y = 0.14!)
        _box("SouthMallWall", (26.0, 0.32, 5.60), (1.0, -6.78, 2.80), mats["wall_warm"], beat8_360_root)
        # Terminate SouthGalleryDeck cleanly at x = X_COMB + 0.16 (ZERO 0.000mm coplanar Z-fighting with UpperDeckFront & UpperDeckFar!)
        _sg_dx0 = -11.25
        _sg_dx1 = spec.X_COMB + 0.16
        _box("SouthGalleryDeck", (_sg_dx1 - _sg_dx0, 2.10, 0.24), (0.5 * (_sg_dx0 + _sg_dx1), -5.50, spec.H_FLOOR - 0.12), mats["wood"], beat8_360_root, bevel=0.015)
        _box("SouthUpperCornice", (25.0, 0.44, 0.30), (1.0, -6.20, 5.42), mats["column"], beat8_360_root, bevel=0.02)
        # Terminate South gallery balustrade cleanly at atrium void edge x = X_COMB + 0.06 (crisp 90-deg L-corner!)
        sg_x0 = -10.0
        sg_x1 = spec.X_COMB + 0.06
        sg_len = sg_x1 - sg_x0
        sg_cx = 0.5 * (sg_x0 + sg_x1)
        _box("SouthGalleryLED", (sg_len - 0.02, 0.045, 0.032), (sg_cx - 0.01, -4.42, spec.H_FLOOR - 0.22), mats["led_cove"], beat8_360_root)
        for _ro in (
            _box("SouthGalleryGlass", (sg_len, 0.028, 0.94), (sg_cx, -4.46, spec.H_FLOOR + 0.47), mats["glass"], beat8_360_root),
            _box("SouthGalleryRail", (sg_len + 0.036, 0.072, 0.048), (sg_cx + 0.018, -4.46, spec.H_FLOOR + 0.968), mats["brass"], beat8_360_root, bevel=0.012),
            _box("SouthGalleryShoe", (sg_len + 0.028, 0.085, 0.06), (sg_cx + 0.014, -4.46, spec.H_FLOOR + 0.03), mats["dark_steel"], beat8_360_root),
        ):
            _ro.visible_shadow = False
        for _pi in range(16):
            _px = -9.5 + _pi * 1.44
            if _px <= sg_x1 - 0.10:
                _pst = _box(f"SouthGalleryPost_{_pi}", (0.046, 0.060, 0.96), (_px, -4.46, spec.H_FLOOR + 0.48), mats["dark_steel"], beat8_360_root, bevel=0.006)
                _pst.visible_shadow = False

        # East Mall Wall (x = +10.45, facing -X toward Hu Tao at x ~ 4.1!)
        _box("EastMallWall", (0.32, 13.6, 5.60), (10.55, -0.40, 2.80), mats["wall_warm"], beat8_360_root)
        _box("EastUpperCornice", (0.44, 13.4, 0.30), (10.05, -0.40, 5.42), mats["column"], beat8_360_root, bevel=0.02)

        def _place_360_shop(loc_xyz, rot_z_rad, sname, title, sub, bg, fg, acc, sign_style, fac_mat, win_m, kind):
            sg3 = bpy.data.objects.new(sname, None)
            sg3.location = Vector(loc_xyz)
            sg3.rotation_euler = (0.0, 0.0, rot_z_rad)
            sg3.parent = beat8_360_root
            scene.collection.objects.link(sg3)
            _box(f"{sname}_PilL", (0.26, 0.36, 1.66), (-1.82, -0.06, 0.83), fac_mat, sg3, bevel=0.012)
            _box(f"{sname}_PilR", (0.26, 0.36, 1.66), (1.82, -0.06, 0.83), fac_mat, sg3, bevel=0.012)
            _box(f"{sname}_Hdr", (3.90, 0.36, 0.78), (0.0, -0.06, 2.07), fac_mat, sg3, bevel=0.014)
            _box(f"{sname}_Kick", (3.34, 0.28, 0.28), (0.0, -0.05, 0.14), mats["marble_dark"], sg3, bevel=0.008)
            if f"shop_interior_{kind}" in _wtex:
                imat = make_graphic_panel_material(f"{sname}_IntMat", _wtex[f"shop_interior_{kind}"], emission_strength=1.55, roughness=0.24, coat_weight=0.20)
                create_uv_quad_y(f"{sname}_Glow", 3.32, 1.38, (0.0, 0.22, 0.98), imat, sg3)
            else:
                _box(f"{sname}_Glow", (3.32, 0.03, 1.38), (0.0, 0.24, 0.98), win_m, sg3)
            _box(f"{sname}_IntLED", (3.12, 0.10, 0.035), (0.0, 0.06, 1.62), mats["led_cove"], sg3)
            for mx in (-0.68, 0.68):
                _box(f"{sname}_Mul_{mx}", (0.038, 0.045, 1.34), (mx, -0.17, 0.96), mats["brass"], sg3)
            _box(f"{sname}_WinGlass", (3.30, 0.014, 1.32), (0.0, -0.19, 0.96), mats["glass"], sg3)
            _build_bespoke_sign(f"{sname}_Sign", sign_style, title, sub, bg, fg, acc, mats, sg3)

        # South 2F & 1F neon storefronts (facing +Y -> rot_z = pi)
        for sx_s, sz_s, sn, ti, su, bg, fg, ac, ss, fm, wm, kd in (
            (-3.2, spec.H_FLOOR, "Shop360_S_Vinyl", "SKYLINE VINYL", "RECORDS & HI-FI", "#2e0648", "#fef08a", "#38bdf8", "pill_boutique", mats["indigo_deco"], mats["glow_rose"], "optical"),
            (1.8,  spec.H_FLOOR, "Shop360_S_Tea",   "MIDNIGHT TEA",  "BOBA & MATCHA",   "#064e3b", "#fde68a", "#34d399", "artdeco_marquee", mats["emerald_wall"], mats["glow_cool"], "cafe"),
            (6.8,  spec.H_FLOOR, "Shop360_S_Neon",  "NEON BAZAAR",   "OPEN LATE",       "#4c0519", "#fffbeb", "#fcd34d", "pill_boutique", mats["ivory_stone"], mats["glow_rose"], "law"),
            (1.8,  0.0,          "Shop360_S1_Arc",  "STARLIGHT ARCADE", "24H",          "#0f172a", "#fef3c7", "#38bdf8", "artdeco_marquee", mats["dark_steel"], mats["glow_cool"], "gym"),
            (6.8,  0.0,          "Shop360_S1_Caf",  "VELVET ESPRESSO", "",              "#451a03", "#fffbeb", "#fbbf24", "cafe_lantern", mats["wood"], mats["glow_warm"], "cafe"),
        ):
            _place_360_shop((sx_s, -6.18, sz_s), math.pi, sn, ti, su, bg, fg, ac, ss, fm, wm, kd)

        # East 2F neon storefronts (facing -X -> rot_z = -pi/2)
        for sy_e, sn, ti, su, bg, fg, ac, ss, fm, wm, kd in (
            (-2.6, "Shop360_E_Cinema", "ATRIUM CINEMA", "NOW SHOWING", "#4c0519", "#fef08a", "#fb923c", "artdeco_marquee", mats["indigo_deco"], mats["glow_rose"], "law"),
            (+2.2, "Shop360_E_Ramen",  "MIDNIGHT BAR",  "2F LOUNGE",   "#0f172a", "#fffbeb", "#38bdf8", "pill_boutique", mats["wood_dark"], mats["glow_warm"], "cafe"),
        ):
            _place_360_shop((9.95, sy_e, spec.H_FLOOR), -0.5 * math.pi, sn, ti, su, bg, fg, ac, ss, fm, wm, kd)

        # South & East Structural Mall Columns + Hong Kong Vertical Neon Blades + Bokeh Fairy Bulbs
        for c_i, (cx3, cy3, rot_b) in enumerate((
            (-1.2, -3.95, math.pi),
            (3.6,  -3.95, math.pi),
            (8.2,  -3.95, math.pi),
            (8.8,  -0.20, -0.5 * math.pi),
            (8.8,  +3.06, -0.5 * math.pi),
        )):
            _cyl_z(f"Col360_{c_i}", 0.22, 0.20, 5.26, (cx3, cy3, 2.75), mats["column"], beat8_360_root, segs=32)
            _cyl_z(f"Col360Ring_{c_i}", 0.25, 0.25, 0.09, (cx3, cy3, spec.H_FLOOR - 0.12), mats["brass"], beat8_360_root, segs=32)
            _cyl_z(f"Col360Cap_{c_i}", 0.22, 0.30, 0.20, (cx3, cy3, 5.38), mats["column"], beat8_360_root, segs=32)
            bkey3 = f"neon_blade_{c_i % 4}"
            if bkey3 in _wtex:
                nb3 = bpy.data.objects.new(f"NeonBlade360_{c_i}", None)
                nb3.location = Vector((cx3, cy3, spec.H_FLOOR + 1.55))
                nb3.rotation_euler = (0.0, 0.0, rot_b)
                nb3.parent = beat8_360_root
                scene.collection.objects.link(nb3)
                _box(f"NB360_Brk_{c_i}", (0.36, 0.04, 0.04), (0.18, 0.0, 0.0), mats["dark_steel"], nb3)
                _box(f"NB360_Frm_{c_i}", (0.44, 0.075, 1.30), (0.42, 0.0, 0.0), mats["dark_steel"], nb3, bevel=0.01)
                bmat3 = make_graphic_panel_material(f"Blade360Mat_{c_i}", _wtex[bkey3], emission_strength=2.2, roughness=0.14, coat_weight=0.6)
                create_uv_quad_y(f"NB360_F_{c_i}", 0.39, 1.24, (0.42, -0.044, 0.0), bmat3, nb3, facing_pos_y=False)
                create_uv_quad_y(f"NB360_B_{c_i}", 0.39, 1.24, (0.42, +0.044, 0.0), bmat3, nb3, facing_pos_y=True)

        # Glowing Neon Bokeh Fairy Bulbs along South & East 2F eaves so 360-deg orbit sparkles at every angle!
        for b_k, bx_s in enumerate([x * 1.15 for x in range(-6, 10)]):
            bm3 = bpy.data.objects.new(f"Bokeh360_S_{b_k}", bulb_mesh.copy())
            bm3.location = Vector((bx_s, -5.65, spec.H_FLOOR + 1.62))
            bm3.data.materials.append(bokeh_mats[b_k % 3])
            bm3.visible_shadow = False
            bm3.parent = beat8_360_root
            scene.collection.objects.link(bm3)
        for b_k, by_e in enumerate([-4.5, -3.2, -1.9, -0.6, 0.7, 2.0, 3.3, 4.6]):
            bm3 = bpy.data.objects.new(f"Bokeh360_E_{b_k}", bulb_mesh.copy())
            bm3.location = Vector((9.45, by_e, spec.H_FLOOR + 1.62))
            bm3.data.materials.append(bokeh_mats[(b_k + 1) % 3])
            bm3.visible_shadow = False
            bm3.parent = beat8_360_root
            scene.collection.objects.link(bm3)
    else:
        beat8_360_root = None

    return {
        "mall_root": mall_root,
        "pit_cover": pit_cover,
        "top_hatch": top_hatch_root,
        "top_hatch_front": top_hatch_front,
        "rigid_lip": rigid_lip,
        "front_mezz_root": front_mezz_root,
        "front_mezz_rail": front_mezz_rail,
        "beat8_360_root": beat8_360_root,
        "ground_collider": ground_collider,
        "upper_collider": upper_collider,
    }
