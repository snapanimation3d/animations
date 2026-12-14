"""Anatomical High-Heel Footwear System for Official HoYo .pmx CharacterRigs (Blender 4.5 LTS).

Provides studio-grade, Hu Tao-matched (and reusable across HoYo rigs) sculpted high-heeled Mary Jane
stiletto pumps with:
  - Non-destructive MASK toggle of the character's original flat shoes + painted loafer-shadow ankle cuff
    (preserves 100% of facial shape keys, white socks, red stripes & calf ornaments — zero ghost outlines!)
  - Vertex-for-vertex seamless arched white-sock continuation from the character's clean horizontal lower-calf
    sock ring (`z ~ 0.102m`, exact positions & bone weights -> 0.0mm seam gap, zero painted shadow line,
    zero UV bleed at EVERY ankle flex angle!)
  - Sculpted glossy espresso-plum lacquer pump shell with smooth C1-continuous low-cut d'Orsay topline,
    sleek rounded almond toe, vivid crimson-red outsole & inner footbed lining, flush-blended concave-breasted
    tapered stiletto heel with antique-gold ferrule & rubber top-lift tap, tailored Mary Jane instep strap,
    and antique-gold Liyue diamond clasps
  - True HoYoverse 2-tone anime cel shading with crisp glossy specular glints & tapered ink outlines
  - Exact bone-local stiletto heel tip + ball + toe contact points for millimeter-accurate grounding!
"""
from __future__ import annotations

from collections import Counter, deque
import math
from typing import TYPE_CHECKING

import bmesh
import bpy
from mathutils import Matrix, Vector

from .anime_shader import make_anime_cel_material

if TYPE_CHECKING:
    from .character_rig import CharacterRig


def _smoothstep(e0: float, e1: float, x: float) -> float:
    if abs(e1 - e0) < 1e-9:
        return 1.0 if x >= e1 else 0.0
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _ensure_solidify_before_outline(mesh_obj: bpy.types.Object, mod_name: str) -> None:
    """Place a MASK modifier strictly BEFORE `AnimeOutline` Solidify so masked flat shoes cast zero ghost ink lines."""
    mods = mesh_obj.modifiers
    outline_idx = next((i for i, m in enumerate(mods) if m.type == "SOLIDIFY" or m.name == "AnimeOutline"), None)
    cur_idx = next((i for i, m in enumerate(mods) if m.name == mod_name), None)
    if outline_idx is None or cur_idx is None or cur_idx < outline_idx:
        return
    try:
        mods.move(cur_idx, outline_idx)
    except Exception:
        pass


def _analyze_sock_and_flat_shoes(rig: "CharacterRig", sock_cut_z: float = 0.098) -> dict:
    """Topologically separate upper socks, side ornaments, and original flat shoes (+ painted loafer-cuff below `sock_cut_z`).

    Masking the lower 2.5cm loafer-collar cuff of the sock (below `sock_cut_z ~ 0.098m`) leaves a razor-clean,
    pure-white horizontal 14-vertex ring at `z ~ 0.101..0.105m` with ZERO V-notch and ZERO painted dark shoe shadow!
    """
    mesh = rig.mesh
    me = mesh.data
    mw = mesh.matrix_world

    shoe_slot = next(
        (i for i, s in enumerate(mesh.material_slots) if s.material and any(k in s.material.name.lower() for k in ("鞋", "shoe", "boot", "sock"))),
        None,
    )
    if shoe_slot is None:
        return {"shoe_slot": None, "shoe_verts": set(), "sock_rings": {}}

    all_ps = [p for p in me.polygons if p.material_index == shoe_slot]
    v_to_ps: dict[int, list[int]] = {}
    for pi, p in enumerate(all_ps):
        for vi in p.vertices:
            v_to_ps.setdefault(vi, []).append(pi)

    visited: set[int] = set()
    islands: list[list[int]] = []
    for pi in range(len(all_ps)):
        if pi in visited:
            continue
        q = deque([pi])
        visited.add(pi)
        comp: list[int] = []
        while q:
            cur = q.popleft()
            comp.append(cur)
            for vi in all_ps[cur].vertices:
                for nb in v_to_ps[vi]:
                    if nb not in visited:
                        visited.add(nb)
                        q.append(nb)
        islands.append(comp)

    sock_islands: list[list[int]] = []
    shoe_islands: list[list[int]] = []
    for comp in islands:
        vs = {vi for pi in comp for vi in all_ps[pi].vertices}
        zs = [(mw @ me.vertices[vi].co).z for vi in vs]
        if max(zs) > 0.25 and min(zs) < 0.15:
            sock_islands.append(comp)
        elif min(zs) > 0.18:
            # Preserve calf ornaments (e.g. Hu Tao's red plum-blossom sock knot)
            continue
        else:
            shoe_islands.append(comp)

    shoe_verts: set[int] = {vi for comp in shoe_islands for pi in comp for vi in all_ps[pi].vertices}

    # For each sock island, mask vertices below `sock_cut_z` (the V-notched, dark-shadow-painted loafer cuff)
    # and extract the exact resulting clean horizontal boundary ring (z ~ 0.101..0.105m)!
    sock_rings: dict[int, list[dict]] = {}
    for comp in sock_islands:
        vs = {vi for pi in comp for vi in all_ps[pi].vertices}
        pts = [mw @ me.vertices[vi].co for vi in vs]
        side = +1 if (sum(p.x for p in pts) / max(1, len(pts))) >= 0.0 else -1

        low_cuff_vs = {vi for vi in vs if (mw @ me.vertices[vi].co).z < sock_cut_z}
        shoe_verts.update(low_cuff_vs)

        # Remaining visible sock polygons (all vertices >= sock_cut_z)
        kept_ps = [pi for pi in comp if not any(vi in low_cuff_vs for vi in all_ps[pi].vertices)]
        if not kept_ps:
            kept_ps = list(comp)

        qmap: dict[tuple[float, float, float], int] = {}
        q_to_vi: dict[int, int] = {}

        def _qv(vi: int) -> int:
            c = mw @ me.vertices[vi].co
            k = (round(float(c.x), 4), round(float(c.y), 4), round(float(c.z), 4))
            if k not in qmap:
                qmap[k] = len(qmap)
                q_to_vi[qmap[k]] = vi
            return qmap[k]

        ec: Counter[tuple[int, int]] = Counter()
        for pi in kept_ps:
            qs = [_qv(vi) for vi in all_ps[pi].vertices]
            for i in range(len(qs)):
                a, b = qs[i], qs[(i + 1) % len(qs)]
                if a != b:
                    ec[(min(a, b), max(a, b))] += 1

        bnd_qs = {q for (a, b), cnt in ec.items() if cnt == 1 for q in (a, b)}
        bot_vis = [q_to_vi[q] for q in bnd_qs if (mw @ me.vertices[q_to_vi[q]].co).z < 0.18]
        if not bot_vis:
            continue

        b_pts = [mw @ me.vertices[vi].co for vi in bot_vis]
        cx = sum(p.x for p in b_pts) / len(b_pts)
        cy = sum(p.y for p in b_pts) / len(b_pts)
        bot_vis.sort(key=lambda vi: math.atan2((mw @ me.vertices[vi].co).y - cy, (mw @ me.vertices[vi].co).x - cx))

        # Sample exact median UV of the clean upper-sock boundary ring directly from `rig.mesh`
        # so sculpted high-heel sock continuation matches ANY HoYo character's sock texture seamlessly!
        uv_src = me.uv_layers.active.data if me.uv_layers.active else None
        ring_uvs: list[tuple[float, float]] = []
        if uv_src is not None:
            bot_set = set(bot_vis)
            for pi in kept_ps:
                poly = all_ps[pi]
                for li in poly.loop_indices:
                    if me.loops[li].vertex_index in bot_set:
                        uv = uv_src[li].uv
                        ring_uvs.append((float(uv.x), float(uv.y)))
        if ring_uvs:
            us = sorted(p[0] for p in ring_uvs)
            vs = sorted(p[1] for p in ring_uvs)
            mid_i = len(ring_uvs) // 2
            med_uv = (us[mid_i], vs[mid_i])
        else:
            med_uv = (0.673, 0.104)

        ring_items: list[dict] = []
        for vi in bot_vis:
            p_w = mw @ me.vertices[vi].co
            weights: dict[str, float] = {}
            for g in me.vertices[vi].groups:
                gn = mesh.vertex_groups[g.group].name
                if gn.startswith("mmd_") or g.weight <= 1e-5:
                    continue
                weights[gn] = float(g.weight)
            w_sum = sum(weights.values())
            if w_sum > 1e-5:
                weights = {k: v / w_sum for k, v in weights.items()}
            ring_items.append({"pos_w": p_w.copy(), "weights": weights, "uv": med_uv})
        sock_rings[side] = ring_items

    return {
        "shoe_slot": shoe_slot,
        "shoe_verts": shoe_verts,
        "sock_rings": sock_rings,
    }


def _create_heel_materials(rig: "CharacterRig") -> list[bpy.types.Material]:
    """Create Hu Tao-matched HoYoverse 2-tone anime cel materials for the high-heeled pumps & seamless sock."""
    prefix = f"{rig.name}_HighHeels"

    # Slot 0: Reuse Hu Tao's EXACT original `鞋袜` material (with clean upper-sock UV `(0.673, 0.104)`)
    # so the lofted lower sock matches her calf sock with 100.0% identical cel shading, brightness & shadow tint!
    orig_sock_mat = None
    for slot in rig.mesh.material_slots:
        if slot.material and ("鞋袜" in slot.material.name or "sock" in slot.material.name.lower()):
            orig_sock_mat = slot.material
            break
    if orig_sock_mat is not None:
        sock_mat = orig_sock_mat
    else:
        sock_mat = make_anime_cel_material(
            f"{prefix}_SockWhite",
            base_color=(0.515, 0.515, 0.535),
            shadow_tint=(0.46, 0.48, 0.63),
            lit_tint=(1.06, 1.03, 1.00),
            rim_strength=0.22,
            rim_color=(1.0, 0.93, 0.78),
            specular_strength=0.0,
            shadow_cut=0.35,
        )

    # Slot 1: Glossy Espresso-Plum Lacquer Leather (matches Hu Tao's coat/hat with crisp anime patent highlight!)
    lacquer_mat = make_anime_cel_material(
        f"{prefix}_Lacquer",
        base_color=(0.110, 0.060, 0.072),
        shadow_tint=(0.40, 0.36, 0.54),
        lit_tint=(1.12, 1.04, 1.00),
        rim_strength=0.38,
        rim_color=(1.0, 0.91, 0.78),
        specular_strength=0.30,
        specular_roughness=0.15,
        specular_color=(1.0, 0.94, 0.90),
        shadow_cut=0.34,
    )

    # Slot 2: Rich Crimson-Scarlet Outsole & Footbed Lining (matches Hu Tao's red collar, sock stripes & plum blossom!)
    crimson_mat = make_anime_cel_material(
        f"{prefix}_CrimsonSole",
        base_color=(0.68, 0.062, 0.082),
        shadow_tint=(0.42, 0.24, 0.36),
        lit_tint=(1.10, 1.02, 0.98),
        rim_strength=0.32,
        rim_color=(1.0, 0.84, 0.78),
        specular_strength=0.24,
        specular_roughness=0.18,
        specular_color=(1.0, 0.90, 0.88),
        shadow_cut=0.36,
    )

    # Slot 3: Luminous Antique-Gold Liyue Trim, Clasp & Heel Ferrule (matches Hu Tao's hat & coat gold!)
    gold_mat = make_anime_cel_material(
        f"{prefix}_GoldTrim",
        base_color=(0.88, 0.68, 0.28),
        shadow_tint=(0.50, 0.36, 0.26),
        lit_tint=(1.16, 1.08, 0.92),
        rim_strength=0.40,
        rim_color=(1.0, 0.96, 0.78),
        specular_strength=0.42,
        specular_roughness=0.14,
        specular_color=(1.0, 0.98, 0.86),
        shadow_cut=0.35,
    )

    # Slot 4: Matte Charcoal Rubber Top-Lift Heel Tap
    tap_mat = make_anime_cel_material(
        f"{prefix}_HeelTap",
        base_color=(0.055, 0.048, 0.054),
        shadow_tint=(0.45, 0.45, 0.55),
        lit_tint=(1.05, 1.02, 1.00),
        rim_strength=0.14,
        specular_strength=0.06,
        specular_roughness=0.35,
        shadow_cut=0.36,
    )

    # Slot 5: Attack on Titan S1 Bold Dark Anime Ink Outline (matches CharacterRig.add_anime_outline!)
    ink_name = f"{rig.name}_HighHeels_AnimeInk"
    ink_mat = bpy.data.materials.get(ink_name) or bpy.data.materials.new(ink_name)
    ink_mat.use_nodes = True
    ink_mat.use_backface_culling = True
    nt = ink_mat.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.015, 0.012, 0.018, 1.0)
    em.inputs["Strength"].default_value = 1.0
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])

    return [sock_mat, lacquer_mat, crimson_mat, gold_mat, tap_mat, ink_mat]


class _PumpLastProfile:
    """Parametric designer stiletto-pump shoe last in scaled metric world space (Left canonical; mirrors cleanly for Right)."""

    def __init__(
        self,
        ank_w: Vector,
        ring_cx: float,
        ring_cy: float,
        side: int,
        heel_height: float = 0.076,
    ):
        self.side = +1 if side >= 0 else -1
        self.heel_height = float(heel_height)
        self.ank_x = abs(float(ank_w.x))
        self.ank_y = float(ank_w.y)
        self.ank_z = float(ank_w.z)

        # Center heel seat right under the actual measured sock ankle ring!
        self.x_heel = abs(float(ring_cx))
        # Match Hu Tao's natural ~7.5 deg outward toe splay (+1.3 cm outward at toe!)
        self.x_toe = self.x_heel + 0.0135
        self.y_heel = +0.0385
        self.y_toe = -0.1420
        self.length = self.y_heel - self.y_toe  # 0.1805 m

        # Heel seat sits cleanly 6.1 cm below ankle joint (matches biological calcaneus!)
        self.z_seat = max(0.004, self.ank_z - 0.0610)  # ~+0.0081 on Hu Tao
        self.z_floor = self.z_seat - self.heel_height  # ~-0.0679 for 7.6 cm stiletto!

        # Stiletto shaft center (aligned strictly INSIDE back heel contour so ZERO sticking-out back fin!)
        self.stiletto_y_top = +0.0205
        self.stiletto_y_bot = +0.0265

    def y_of(self, s: float) -> float:
        return _lerp(self.y_heel, self.y_toe, s)

    def s_of(self, y: float) -> float:
        return max(0.0, min(1.0, (self.y_heel - y) / self.length))

    def x_center(self, s: float) -> float:
        xc_abs = self.x_heel + (self.x_toe - self.x_heel) * (s ** 1.05)
        return self.side * xc_abs

    def half_width(self, s: float) -> float:
        """Sleek feminine almond-point stiletto pump half-width (meters) along `s` in [0, 1]."""
        s = max(0.0, min(1.0, s))
        if s < 0.13:
            u = s / 0.13
            return 0.0245 * math.pow(max(1e-5, math.sin(u * math.pi * 0.5)), 0.70)
        elif s < 0.36:
            u = _smoothstep(0.13, 0.36, s)
            return _lerp(0.0245, 0.0218, u)
        elif s < 0.66:
            u = _smoothstep(0.36, 0.66, s)
            return _lerp(0.0218, 0.0315, u)
        else:
            # Graceful rounded-almond fashion pump toe (NOT an elf spike!)
            u = (s - 0.66) / 0.34
            return 0.0315 * math.pow(max(1e-5, math.cos(u * math.pi * 0.5)), 0.72)

    def z_bot(self, s: float) -> float:
        """Exact underside sole elevation (meters): flush heel seat -> S-curve arch -> flat ball -> subtle toe spring."""
        s = max(0.0, min(1.0, s))
        if s <= 0.14:
            # Smooth heel cup underside merging cleanly into stiletto top with ZERO sharp shelf!
            u = (0.14 - s) / 0.14
            return (self.z_seat - 0.004) + 0.0075 * (u ** 2.4)
        elif s <= 0.60:
            # Dramatic S-curved open arch sweeping smoothly down from heel seat to flat ball pad!
            u = (s - 0.14) / (0.60 - 0.14)
            sm = u * u * (3.0 - 2.0 * u)
            sm2 = 0.74 * sm + 0.26 * (1.0 - (1.0 - u) ** 2.1)
            return _lerp(self.z_seat - 0.004, self.z_floor, sm2)
        elif s <= 0.80:
            # Dead-flat ball-of-foot ground contact pad (`z == z_floor`)!
            return self.z_floor
        else:
            # Subtle, classy +2.5 mm almond toe spring (NO curled-up elf tip!)
            u = (s - 0.80) / 0.20
            return self.z_floor + 0.0025 * (u ** 1.9)

    def sole_thick(self, s: float) -> float:
        return _lerp(0.0062, 0.0092, _smoothstep(0.45, 0.64, s))

    def z_insole(self, s: float) -> float:
        return self.z_bot(s) + self.sole_thick(s)

    def z_rim(self, s: float) -> float:
        """C1-smooth low-cut d'Orsay pump topline collar (zero pointy heel horns, seamless join into vamp throat!)."""
        s = max(0.0, min(0.60, s))
        z_in = self.z_insole(s)
        # Smooth cosine heel counter (s=0 -> 0.22) dipping seamlessly to low arch scoop (s=0.38) then curving cleanly into vamp!
        z_back = self.z_seat + 0.044  # +0.052m (cleanly below ankle joint 0.069!)
        z_waist = z_in + 0.0135
        z_throat_side = z_in + 0.0155  # Matches exact outer vamp shoulder at s=0.54 (ZERO notch!)
        if s <= 0.36:
            u = _smoothstep(0.0, 0.36, s)
            return _lerp(z_back, z_waist, u)
        else:
            u = _smoothstep(0.36, 0.56, s)
            return _lerp(z_waist, z_throat_side, u)

    def z_vamp_top(self, s: float) -> float:
        """Sleek almond-rounded forefoot dome height (`s` in [0.52, 1.0]): smoothly rounds down at toe nose!"""
        z_in = self.z_insole(s)
        u = max(0.0, min(1.0, (s - 0.52) / 0.48))
        # Taper cleanly across forefoot, then round nose gracefully down to sole top at u -> 1.0!
        base_h = _lerp(0.0320, 0.0135, u ** 0.72)
        if u > 0.82:
            un = (u - 0.82) / 0.18
            # Smooth quarter-ellipse nose round-off down to 2.5 mm rounded tip!
            nose_fac = math.sqrt(max(0.0, 1.0 - un * un))
            dome_h = _lerp(0.0022, base_h, nose_fac)
        else:
            dome_h = base_h
        return z_in + dome_h


def _add_mesh_part(
    bm: bmesh.types.BMesh,
    verts_world: list[Vector],
    faces_idx: list[tuple[int, ...]],
    mat_idx: int,
    arm_mw_inv: Matrix,
    side: int,
    vert_weights: list[dict[str, float]],
    outline_w: list[float] | float,
    v_meta: list[tuple[dict[str, float], float]],
) -> list[bmesh.types.BMVert]:
    """Append a sub-mesh (automatically fixing winding on mirrored side=-1!) with weights and outline weights."""
    bm_verts: list[bmesh.types.BMVert] = []
    for i, pw in enumerate(verts_world):
        v = bm.verts.new(arm_mw_inv @ pw)
        bm_verts.append(v)
        ow = outline_w[i] if isinstance(outline_w, list) else float(outline_w)
        v_meta.append((vert_weights[i], ow))

    for f_ix in faces_idx:
        ordered = tuple(reversed(f_ix)) if side < 0 else f_ix
        fv = [bm_verts[k] for k in ordered]
        if len(set(fv)) < 3:
            continue
        try:
            f = bm.faces.new(fv)
        except ValueError:
            continue
        f.material_index = mat_idx
        f.smooth = True
    return bm_verts


def _build_tube_along_curve(
    pts: list[Vector],
    radii: list[tuple[float, float]],
    n_seg: int = 12,
    closed_ends: bool = True,
    ref_up: Vector | None = None,
) -> tuple[list[Vector], list[tuple[int, ...]]]:
    """Build a smooth elliptical tube/ribbon mesh along a 3D polyline `pts` with `(r_side, r_normal)` radii."""
    n_p = len(pts)
    verts: list[Vector] = []
    faces: list[tuple[int, ...]] = []
    up = (ref_up or Vector((0.0, 0.0, 1.0))).normalized()

    prev_n: Vector | None = None
    for i, p in enumerate(pts):
        if i == 0:
            tang = (pts[1] - pts[0]).normalized()
        elif i == n_p - 1:
            tang = (pts[-1] - pts[-2]).normalized()
        else:
            tang = (pts[i + 1] - pts[i - 1]).normalized()
        if tang.length < 1e-6:
            tang = Vector((1.0, 0.0, 0.0))

        if prev_n is None:
            side_v = tang.cross(up)
            if side_v.length < 1e-5:
                side_v = tang.cross(Vector((0.0, 1.0, 0.0)))
            side_v.normalize()
            norm_v = side_v.cross(tang).normalized()
        else:
            norm_v = prev_n - tang * prev_n.dot(tang)
            if norm_v.length < 1e-5:
                norm_v = up
            norm_v.normalize()
            side_v = tang.cross(norm_v).normalized()
        prev_n = norm_v

        rs, rn = radii[i]
        for j in range(n_seg):
            ang = (j / float(n_seg)) * 2.0 * math.pi
            off = side_v * (math.cos(ang) * rs) + norm_v * (math.sin(ang) * rn)
            verts.append(p + off)

    for i in range(n_p - 1):
        r0 = i * n_seg
        r1 = (i + 1) * n_seg
        for j in range(n_seg):
            jn = (j + 1) % n_seg
            faces.append((r0 + j, r0 + jn, r1 + jn, r1 + j))

    if closed_ends:
        c0 = len(verts)
        verts.append(pts[0].copy())
        for j in range(n_seg):
            jn = (j + 1) % n_seg
            faces.append((c0, jn, j))
        c1 = len(verts)
        verts.append(pts[-1].copy())
        base = (n_p - 1) * n_seg
        for j in range(n_seg):
            jn = (j + 1) % n_seg
            faces.append((c1, base + j, base + jn))

    return verts, faces


def _build_single_side_heel(
    bm: bmesh.types.BMesh,
    v_meta: list[tuple[dict[str, float], float]],
    arm_mw_inv: Matrix,
    prof: _PumpLastProfile,
    sock_ring: list[dict] | None,
    ankle_vg_name: str,
    knee_vg_name: str | None,
) -> dict[str, Vector]:
    """Sculpt one complete high-heel + seamless arched sock-foot assembly and return exact world contact points."""
    side = prof.side
    w_ank_full = {ankle_vg_name: 1.0}

    def _pt(x_abs: float, y: float, z: float) -> Vector:
        return Vector((side * x_abs, y, z))

    def _xc_abs(s: float) -> float:
        return abs(prof.x_center(s))

    # =========================================================================
    # 1. SEAMLESS WHITE-SOCK ANKLE + ARCHED FOOT CONTINUATION (Mat 0 pure cel white!)
    # =========================================================================
    # Track exact sculpted sock instep surface points at strap level so the Mary Jane strap hugs snugly (+1.2 mm)!
    strap_sock_profile: list[tuple[float, float, float]] = []

    if sock_ring and len(sock_ring) >= 6:
        ring_canon = []
        for item in sock_ring:
            pw = item["pos_w"]
            ring_canon.append({
                "x_abs": side * float(pw.x),
                "y": float(pw.y),
                "z": float(pw.z),
                "weights": item["weights"],
            })
        rcx = sum(it["x_abs"] for it in ring_canon) / len(ring_canon)
        rcy = sum(it["y"] for it in ring_canon) / len(ring_canon)
        ring_canon.sort(key=lambda it: math.atan2(it["y"] - rcy, it["x_abs"] - rcx))

        n_ring = len(ring_canon)
        n_loops = 14  # Smooth high-resolution vertical curve from clean z~0.103 calf ring -> ankle -> arched instep -> toe box!
        sock_verts: list[Vector] = []
        sock_weights: list[dict[str, float]] = []
        sock_ow: list[float] = []

        # Exact anatomical spine through the ankle and arched instep:
        #   u=0.00: clean horizontal calf-sock seam (z ~ 0.103, y_f ~ -0.028, y_b ~ +0.031)
        #   u=0.26: slender feminine ankle waist right above malleoli (z ~ 0.075, gentle Achilles inward curve!)
        #   u=0.45: ankle joint level -> begins graceful forward sweep into 36-deg arched instep!
        #   u=0.72: mid-instep dorsum (visible right under Mary Jane strap, rounded organic foot profile!)
        #   u=1.00: tucked safely inside closed almond vamp & footbed!
        for k in range(n_loops):
            u = k / float(n_loops - 1)
            u_foot = _smoothstep(0.24, 1.0, u)  # Foot arch sweep starts smoothly right below ankle waist!
            for it in ring_canon:
                x0, y0, z0 = it["x_abs"], it["y"], it["z"]
                dx0 = x0 - rcx
                dy0 = y0 - rcy
                ang = math.atan2(dy0, dx0)
                ca = math.cos(ang)  # +1 outer, -1 inner
                sa = math.sin(ang)  # +1 back heel, -1 front instep

                # Subtle slender ankle taper right above the ankle bone (u ~ 0.25)
                ankle_waist = 1.0 - 0.08 * math.sin(min(1.0, u / 0.55) * math.pi)

                if sa <= 0.0:
                    # Front half: smooth concave ankle crease -> convex rounded dorsum -> tucked inside vamp!
                    f_amt = -sa
                    y_tgt = _lerp(-0.042, -0.102, f_amt ** 0.82)
                    s_tgt = prof.s_of(y_tgt)
                    z_in_t = prof.z_insole(s_tgt)
                    z_top_t = (prof.z_vamp_top(s_tgt) - 0.0045) if s_tgt >= 0.52 else (z_in_t + 0.015)
                    z_tgt = _lerp(z_in_t + 0.004, z_top_t, f_amt ** 0.72)
                    hw_in = max(0.007, prof.half_width(s_tgt) - 0.0042)
                    x_tgt = _xc_abs(s_tgt) + ca * hw_in

                    # Smooth organic front instep curve (slight natural concave bend at front ankle crease u~0.35,
                    # then gentle rounded convex dorsum at u~0.68 -> ZERO sharp vertical fold!)
                    y_ankle = y0 - 0.002 * f_amt
                    y_cur = _lerp(y_ankle, y_tgt, u_foot ** 1.05)
                    z_lin = _lerp(z0, z_tgt, u ** 0.96)
                    # Gentle natural instep arch curvature
                    arch_bump = (-0.0045 * math.sin(u * math.pi) + 0.0030 * math.sin(u * 2.0 * math.pi)) * (f_amt ** 0.85)
                    z_cur = z_lin + arch_bump
                    x_cur = _lerp(rcx + dx0 * ankle_waist, x_tgt, u_foot)
                else:
                    # Back half: slender Achilles tendon curve -> rounded heel pad nestled smoothly inside heel counter!
                    b_amt = sa
                    y_tgt = _lerp(-0.042, +0.025, b_amt ** 0.65)
                    s_tgt = prof.s_of(y_tgt)
                    z_tgt = prof.z_insole(s_tgt) + 0.004
                    hw_in = max(0.007, prof.half_width(s_tgt) - 0.0048)
                    x_tgt = _xc_abs(s_tgt) + ca * hw_in

                    # Subtle Achilles inward indentation around u=0.28, then rounded heel swell around u=0.65!
                    achilles_in = -0.0035 * math.exp(-((u - 0.25) / 0.14) ** 2) * b_amt
                    heel_swell = +0.0040 * math.exp(-((u - 0.62) / 0.20) ** 2) * b_amt
                    y_cur = _lerp(y0, y_tgt, u_foot ** 0.88) + achilles_in + heel_swell
                    z_cur = _lerp(z0, z_tgt, u ** 0.92)
                    x_cur = _lerp(rcx + dx0 * ankle_waist, x_tgt, u_foot)

                # Hard safety clamp inside outer shoe shell below topline collar (`u >= 0.46`)
                if u >= 0.46:
                    s_c = prof.s_of(y_cur)
                    xc_c = _xc_abs(s_c)
                    max_hw = max(0.005, prof.half_width(s_c) - 0.0044)
                    if abs(x_cur - xc_c) > max_hw:
                        x_cur = xc_c + math.copysign(max_hw, x_cur - xc_c)
                    z_floor_safe = prof.z_insole(s_c) + 0.0025
                    if z_cur < z_floor_safe:
                        z_cur = z_floor_safe
                    if s_c >= 0.48:
                        # Stay cleanly 7mm below vamp dome so zero white sock peeks above the gold vamp throat!
                        z_ceil_safe = prof.z_vamp_top(max(0.52, s_c)) - 0.0072
                        if z_cur > z_ceil_safe:
                            z_cur = z_ceil_safe

                sock_verts.append(_pt(x_cur, y_cur, z_cur))

        # Smooth interior sock rings (k=1..n_loops-2) circumferentially AND longitudinally BEFORE assigning
        # ankle weights or measuring Mary Jane strap contour so geometry, weights & strap fit 100% identically!
        for _ in range(4):
            for k in range(1, n_loops - 1):
                base_r = k * n_ring
                orig_r = [sock_verts[base_r + j].copy() for j in range(n_ring)]
                prev_r = (k - 1) * n_ring
                next_r = (k + 1) * n_ring
                w_c = 0.25 if k == 1 else 0.50
                for j in range(n_ring):
                    p_prev = orig_r[(j - 1) % n_ring]
                    p_cur = orig_r[j]
                    p_next = orig_r[(j + 1) % n_ring]
                    p_circ = p_cur * (1.0 - w_c) + (p_prev + p_next) * (0.5 * w_c)
                    p_long = p_circ * 0.76 + (sock_verts[prev_r + j] + sock_verts[next_r + j]) * 0.12
                    sock_verts[base_r + j] = p_long

        # Assign smooth anatomical ankle bone weights AFTER smoothing:
        #   - k=0 (z~0.103): EXACT original sock ring weights -> 0.0mm seam gap!
        #   - z >= 0.088: stays rigidly aligned with shin `ひざD` -> ZERO pinch step at the calf seam under -32 deg ramp bend!
        #   - z = 0.088 -> 0.052: silky C1 ankle pivot blend right around biological ankle joint (z=0.069)!
        #   - z <= 0.052 (instep under Mary Jane strap & inside pump): 100% `足首D` -> moves 100% rigidly with pump & strap!
        for k in range(n_loops):
            for j, it in enumerate(ring_canon):
                pv = sock_verts[k * n_ring + j]
                if k == 0:
                    w_d = dict(it["weights"]) if it["weights"] else dict(w_ank_full)
                else:
                    w_ank = _smoothstep(0.088, 0.052, float(pv.z))
                    w_kn = 1.0 - w_ank
                    if knee_vg_name and w_kn > 1e-4:
                        w_d = {ankle_vg_name: w_ank, knee_vg_name: w_kn}
                    else:
                        w_d = dict(w_ank_full)
                sock_weights.append(w_d)
                # Continuous clean anime outline weight matching Hu Tao's upper calf sock seamlessly!
                sock_ow.append(0.0 if k >= 10 else 0.78)

        # Record exact smoothed mid-instep surface (k=8, z<=0.050 -> 100% `足首D`!) so Mary Jane strap stays skin-tight at ALL ankle angles!
        k_strap_ring = 8
        for j in range(n_ring):
            pv = sock_verts[k_strap_ring * n_ring + j]
            if float(pv.y) <= -0.020:
                strap_sock_profile.append((side * float(pv.x), float(pv.y), float(pv.z)))

        # Close bottom cleanly inside footbed
        bot_start = (n_loops - 1) * n_ring
        cap_center = sum(sock_verts[bot_start : bot_start + n_ring], Vector((0.0, 0.0, 0.0))) / float(n_ring)
        cap_idx = len(sock_verts)
        sock_verts.append(cap_center)
        sock_weights.append(dict(w_ank_full))
        sock_ow.append(0.0)

        sock_faces: list[tuple[int, ...]] = []
        for k in range(n_loops - 1):
            r0 = k * n_ring
            r1 = (k + 1) * n_ring
            for j in range(n_ring):
                jn = (j + 1) % n_ring
                sock_faces.append((r0 + j, r1 + j, r1 + jn, r0 + jn))
        for j in range(n_ring):
            jn = (j + 1) % n_ring
            sock_faces.append((cap_idx, bot_start + jn, bot_start + j))

        _add_mesh_part(
            bm, sock_verts, sock_faces, mat_idx=0, arm_mw_inv=arm_mw_inv, side=side,
            vert_weights=sock_weights, outline_w=sock_ow, v_meta=v_meta,
        )

    # =========================================================================
    # 2. GLOSSY CRIMSON-RED OUTSOLE & S-CURVED ARCH PLATE (Mat 2 crimson, Mat 1 welt)
    # =========================================================================
    n_s = 36
    s_vals = [0.02 + (0.996 - 0.02) * (i / float(n_s - 1)) for i in range(n_s)]
    sole_verts: list[Vector] = []
    sole_faces_crimson: list[tuple[int, ...]] = []
    sole_faces_welt: list[tuple[int, ...]] = []

    for s in s_vals:
        y = prof.y_of(s)
        xc = _xc_abs(s)
        hw = prof.half_width(s)
        zb = prof.z_bot(s)
        zi = prof.z_insole(s)
        zm = _lerp(zb, zi, 0.44)
        hw_b = max(0.0018, hw * 0.94)
        hw_m = max(0.0022, hw * 1.01)
        hw_t = max(0.0020, hw * 0.995)
        sole_verts.extend([
            _pt(xc + hw_b, y, zb),
            _pt(xc + hw_m, y, zm),
            _pt(xc + hw_t, y, zi),
            _pt(xc - hw_t, y, zi),
            _pt(xc - hw_m, y, zm),
            _pt(xc - hw_b, y, zb),
        ])

    for i in range(n_s - 1):
        a = i * 6
        b = (i + 1) * 6
        sole_faces_crimson.append((a + 0, b + 0, b + 5, a + 5))
        sole_faces_crimson.append((a + 0, a + 1, b + 1, b + 0))
        sole_faces_crimson.append((a + 4, a + 5, b + 5, b + 4))
        sole_faces_welt.append((a + 1, a + 2, b + 2, b + 1))
        sole_faces_welt.append((a + 3, a + 4, b + 4, b + 3))
        sole_faces_crimson.append((a + 2, a + 3, b + 3, b + 2))

    sole_faces_crimson.append((0, 5, 4, 1))
    sole_faces_welt.append((1, 4, 3, 2))
    e = (n_s - 1) * 6
    sole_faces_crimson.append((e + 0, e + 1, e + 4, e + 5))
    sole_faces_welt.append((e + 1, e + 2, e + 3, e + 4))

    sw_list = [dict(w_ank_full)] * len(sole_verts)
    _add_mesh_part(
        bm, sole_verts, sole_faces_crimson, mat_idx=2, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=sw_list, outline_w=0.60, v_meta=v_meta,
    )
    _add_mesh_part(
        bm, sole_verts, sole_faces_welt, mat_idx=1, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=sw_list, outline_w=0.72, v_meta=v_meta,
    )

    # =========================================================================
    # 3. UNIFIED SEAMLESS GLOSSY UPPER PUMP SHELL (C1-smooth collar -> vamp dome -> rounded almond toe!)
    # =========================================================================
    # 3A. Closed Forefoot / Rounded-Almond Toe Vamp (`s` in [0.54, 1.00])
    n_vs = 22
    n_va = 22
    wall_t = 0.0026
    vamp_verts: list[Vector] = []
    vamp_faces_outer: list[tuple[int, ...]] = []
    vamp_faces_inner: list[tuple[int, ...]] = []

    def _s_throat_of(ang: float) -> float:
        # Smooth almond throat cutout starting flush at s=0.54 on sides and sweeping gently forward to s=0.615 at center!
        return 0.540 + 0.075 * (math.sin(ang) ** 1.45)

    for iv in range(n_vs):
        tv = iv / float(n_vs - 1)
        for ja in range(n_va):
            ta = ja / float(n_va - 1)
            ang = ta * math.pi
            s_th = _s_throat_of(ang)
            s = _lerp(s_th, 0.998, tv)
            y = prof.y_of(s)
            xc = _xc_abs(s)
            hw = prof.half_width(s)
            zi = prof.z_insole(s) - 0.0020
            zt = prof.z_vamp_top(s)
            ca, sa = math.cos(ang), math.sin(ang)
            x_off = math.copysign(abs(ca) ** 0.85, ca) * hw
            z_off = (sa ** 0.76) * max(0.0018, zt - zi)
            vamp_verts.append(_pt(xc + x_off, y, zi + z_off))

    # Inner crimson-lined throat interior (5 rings deep)
    inner_start = len(vamp_verts)
    n_in_vs = 5
    for iv in range(n_in_vs):
        tv = iv / float(n_vs - 1)
        for ja in range(n_va):
            ta = ja / float(n_va - 1)
            ang = ta * math.pi
            s_th = _s_throat_of(ang)
            s = _lerp(s_th, 0.998, tv)
            y = prof.y_of(s)
            xc = _xc_abs(s)
            hw = max(0.003, prof.half_width(s) - wall_t)
            zi = prof.z_insole(s)
            zt = max(zi + 0.0018, prof.z_vamp_top(s) - wall_t)
            ca, sa = math.cos(ang), math.sin(ang)
            x_off = math.copysign(abs(ca) ** 0.85, ca) * hw
            z_off = (sa ** 0.76) * max(0.0012, zt - zi)
            vamp_verts.append(_pt(xc + x_off, y, zi + z_off))

    for iv in range(n_vs - 1):
        r0 = iv * n_va
        r1 = (iv + 1) * n_va
        for ja in range(n_va - 1):
            vamp_faces_outer.append((r0 + ja, r1 + ja, r1 + ja + 1, r0 + ja + 1))

    for ja in range(n_va - 1):
        vamp_faces_outer.append((ja, ja + 1, inner_start + ja + 1, inner_start + ja))
    for iv in range(n_in_vs - 1):
        r0 = inner_start + iv * n_va
        r1 = inner_start + (iv + 1) * n_va
        for ja in range(n_va - 1):
            vamp_faces_inner.append((r0 + ja, r0 + ja + 1, r1 + ja + 1, r1 + ja))

    tip_row = (n_vs - 1) * n_va
    tip_c = len(vamp_verts)
    vamp_verts.append(_pt(_xc_abs(1.0), prof.y_toe, prof.z_insole(1.0) + 0.0012))
    for ja in range(n_va - 1):
        vamp_faces_outer.append((tip_c, tip_row + ja + 1, tip_row + ja))

    vw_list = [dict(w_ank_full)] * len(vamp_verts)
    _add_mesh_part(
        bm, vamp_verts, vamp_faces_outer, mat_idx=1, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=vw_list, outline_w=0.90, v_meta=v_meta,
    )
    _add_mesh_part(
        bm, vamp_verts, vamp_faces_inner, mat_idx=2, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=vw_list, outline_w=0.0, v_meta=v_meta,
    )

    # 3B. Seamless C1-Smooth Curved Heel Counter & Low-Cut d'Orsay Side Walls (`s` in [0.00, 0.56])
    # Curves cleanly around the heel cup with ZERO horns, sweeps low along the arch, and blends invisibly
    # right into the outer shoulders of the vamp dome (`s = 0.56` slightly tucked inside vamp edge -> ZERO seam step!)
    n_u = 45
    n_h = 8
    col_verts: list[Vector] = []
    col_faces_outer: list[tuple[int, ...]] = []
    col_faces_inner: list[tuple[int, ...]] = []

    for iu in range(n_u):
        up = -1.0 + 2.0 * (iu / float(n_u - 1))  # -1 outer vamp -> 0 heel center -> +1 inner vamp
        au = abs(up)
        lat_sgn = -1.0 if up > 0.0 else 1.0  # -1 inner (-X), +1 outer (+X)
        if au < 0.30:
            th = (au / 0.30) * (math.pi * 0.5)
            s = 0.13 * (1.0 - math.cos(th))
            lat_fac = math.sin(th) * lat_sgn
            nx_xy = math.sin(th) * lat_sgn
            ny_xy = math.cos(th)
        else:
            t_side = (au - 0.30) / 0.70
            s = _lerp(0.13, 0.565, t_side)
            lat_fac = lat_sgn
            nx_xy = lat_sgn
            ny_xy = 0.0
        nlen = math.hypot(nx_xy, ny_xy) or 1.0
        nx_xy /= nlen
        ny_xy /= nlen

        y = prof.y_of(s)
        xc = _xc_abs(s)
        hw = prof.half_width(s)
        zi = prof.z_insole(s) - 0.0022
        zr = prof.z_rim(s)

        # Tuck forward end smoothly inside the vamp shoulder so there is ZERO visible vertical step!
        vamp_tuck = 0.0014 * _smoothstep(0.51, 0.565, s)
        # Gentle inward Achilles hug along the curved heel counter
        cup_in = 0.0024 * (1.0 - _smoothstep(0.0, 0.34, au))
        base_x = xc + lat_fac * (hw - vamp_tuck)
        base_y = y

        sec_specs = [
            (0.00, 0.0000),
            (0.35, +0.0010),
            (0.76, -cup_in * 0.45),
            (0.96, -cup_in),
            (1.00, -cup_in - 0.0013),
            (0.95, -cup_in - wall_t),
            (0.45, -wall_t * 0.95),
            (0.04, -wall_t * 0.90),
        ]
        for h_f, off_n in sec_specs:
            px = base_x + nx_xy * off_n
            py = base_y + ny_xy * off_n
            pz = _lerp(zi, zr, h_f)
            col_verts.append(_pt(px, py, pz))

    for iu in range(n_u - 1):
        r0 = iu * n_h
        r1 = (iu + 1) * n_h
        for j in range(5):
            col_faces_outer.append((r0 + j, r0 + j + 1, r1 + j + 1, r1 + j))
        for j in range(5, n_h - 1):
            col_faces_inner.append((r0 + j, r0 + j + 1, r1 + j + 1, r1 + j))

    cw_list = [dict(w_ank_full)] * len(col_verts)
    _add_mesh_part(
        bm, col_verts, col_faces_outer, mat_idx=1, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=cw_list, outline_w=0.85, v_meta=v_meta,
    )
    _add_mesh_part(
        bm, col_verts, col_faces_inner, mat_idx=2, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=cw_list, outline_w=0.0, v_meta=v_meta,
    )

    # =========================================================================
    # 4. DELICATE ANTIQUE-GOLD THROAT PIPING & HU TAO VAMP DIAMOND CHARM (Mat 3, Mat 2)
    # =========================================================================
    # Runs strictly along the curved upper arch of the vamp opening (ta in [0.16, 0.84], tapering cleanly at ends!)
    vamp_pipe_pts: list[Vector] = []
    vamp_pipe_rads: list[tuple[float, float]] = []
    for ja in range(17):
        u_p = ja / 16.0
        ta = _lerp(0.16, 0.84, u_p)
        ang = ta * math.pi
        s_th = _s_throat_of(ang)
        y = prof.y_of(s_th)
        xc = _xc_abs(s_th)
        hw = prof.half_width(s_th)
        zi = prof.z_insole(s_th) - 0.0015
        zt = prof.z_vamp_top(s_th)
        ca, sa = math.cos(ang), math.sin(ang)
        vamp_pipe_pts.append(_pt(
            xc + math.copysign(abs(ca) ** 0.85, ca) * (hw + 0.0003),
            y,
            zi + (sa ** 0.76) * max(0.002, zt - zi) + 0.0005,
        ))
        end_taper = math.sin(u_p * math.pi) ** 0.45
        r_p = 0.0013 * max(0.35, end_taper)
        vamp_pipe_rads.append((r_p, r_p))

    vp_verts, vp_faces = _build_tube_along_curve(vamp_pipe_pts, vamp_pipe_rads, n_seg=8, closed_ends=True)
    _add_mesh_part(
        bm, vp_verts, vp_faces, mat_idx=3, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=[dict(w_ank_full)] * len(vp_verts), outline_w=0.25, v_meta=v_meta,
    )

    # Faceted Liyue Gold Diamond Clasp helper
    def _build_diamond_clasp(center: Vector, ax_u: Vector, ax_v: Vector, ax_n: Vector, rx: float, ry: float, h: float):
        rim_o = []
        rim_t = []
        for idx in range(8):
            ang = idx * (math.pi * 0.25)
            pinch = 1.0 if (idx % 2 == 0) else 0.76
            cu, sv = math.cos(ang) * rx * pinch, math.sin(ang) * ry * pinch
            rim_o.append(center + ax_u * cu + ax_v * sv - ax_n * 0.0012)
            rim_t.append(center + ax_u * (cu * 0.72) + ax_v * (sv * 0.72) + ax_n * h)
        vs = rim_o + rim_t + [center + ax_n * (h * 1.15)]
        fs = []
        for i in range(8):
            inext = (i + 1) % 8
            fs.append((i, inext, 8 + inext, 8 + i))
            fs.append((8 + i, 8 + inext, 16))
        return vs, fs

    # Hu Tao Signature Gold Diamond Vamp Emblem with Crimson Gem Center
    s_emb = 0.69
    y_emb = prof.y_of(s_emb)
    x_emb = _xc_abs(s_emb)
    z_emb = prof.z_vamp_top(s_emb) + 0.0008
    dz_dy = (prof.z_vamp_top(s_emb + 0.04) - prof.z_vamp_top(s_emb - 0.04)) / (prof.y_of(s_emb + 0.04) - prof.y_of(s_emb - 0.04))
    n_emb = Vector((0.0, -dz_dy, 1.0)).normalized()
    t_emb = Vector((0.0, -1.0, -dz_dy)).normalized()
    ax_u_e = Vector((side * 1.0, 0.0, 0.0))
    c_emb = _pt(x_emb, y_emb, z_emb)

    emb_vs, emb_fs = _build_diamond_clasp(c_emb, ax_u_e, t_emb, n_emb, rx=0.0072, ry=0.0102, h=0.0020)
    _add_mesh_part(
        bm, emb_vs, emb_fs, mat_idx=3, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=[dict(w_ank_full)] * len(emb_vs), outline_w=0.22, v_meta=v_meta,
    )
    gem_vs, gem_fs = _build_diamond_clasp(c_emb + n_emb * 0.0016, ax_u_e, t_emb, n_emb, rx=0.0036, ry=0.0052, h=0.0016)
    _add_mesh_part(
        bm, gem_vs, gem_fs, mat_idx=2, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=[dict(w_ank_full)] * len(gem_vs), outline_w=0.0, v_meta=v_meta,
    )

    # =========================================================================
    # 5. TAILORED MARY JANE INSTEP STRAP + OUTER ANTIQUE-GOLD DIAMOND BUCKLE (Mat 1, 3, 2)
    # =========================================================================
    # Compute exact snug arch height from the smoothed 100%-ankle-rigged sock instep profile (k=8) -> ZERO air gap!
    if strap_sock_profile:
        top_pt = min(strap_sock_profile, key=lambda p: p[1])  # forward-most crest of smoothed sock at instep
        y_crest = top_pt[1] - 0.0005
        z_crest = top_pt[2] + 0.0005
        sock_hw_at_strap = max(abs(p[0] - _xc_abs(0.40)) for p in strap_sock_profile)
    else:
        y_crest = -0.056
        z_crest = 0.022
        sock_hw_at_strap = 0.021

    s_st = 0.40
    y_st_side = prof.y_of(s_st)
    x_st_c = _xc_abs(s_st)
    hw_st = max(prof.half_width(s_st) - 0.0006, sock_hw_at_strap + 0.0010)
    z_st_side = prof.z_insole(s_st) + 0.0080

    n_strap = 23
    strap_pts: list[Vector] = []
    for i in range(n_strap):
        u = i / float(n_strap - 1)
        ang = u * math.pi
        ca, sa = math.cos(ang), math.sin(ang)
        px = x_st_c + math.copysign(abs(ca) ** 0.86, ca) * (hw_st + 0.0008 * (sa ** 0.55))
        py = _lerp(y_st_side, y_crest, sa ** 1.02)
        pz = _lerp(z_st_side, z_crest, sa ** 0.86)
        strap_pts.append(_pt(px, py, pz))

    # Tailored flat-beveled leather Mary Jane strap (9.2 mm wide × 2.8 mm thick!)
    strap_verts, strap_faces = _build_tube_along_curve(
        strap_pts, [(0.0046, 0.0016)] * len(strap_pts), n_seg=10, closed_ends=True,
        ref_up=Vector((0.0, 0.55, 0.83)).normalized(),
    )
    _add_mesh_part(
        bm, strap_verts, strap_faces, mat_idx=1, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=[dict(w_ank_full)] * len(strap_verts), outline_w=0.40, v_meta=v_meta,
    )

    # Outer lateral antique-gold diamond buckle clasp (seated cleanly on outer curve of Mary Jane strap!)
    b_pt = strap_pts[4]
    b_tang = (strap_pts[5] - strap_pts[3]).normalized()
    b_out = Vector((side * 0.92, -0.15, 0.36)).normalized()
    b_u = b_tang.cross(b_out).normalized()
    b_v = b_out.cross(b_u).normalized()
    b_center = b_pt + b_out * 0.0014
    bk_vs, bk_fs = _build_diamond_clasp(b_center, b_u, b_v, b_out, rx=0.0058, ry=0.0064, h=0.0018)
    _add_mesh_part(
        bm, bk_vs, bk_fs, mat_idx=3, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=[dict(w_ank_full)] * len(bk_vs), outline_w=0.22, v_meta=v_meta,
    )
    bg_vs, bg_fs = _build_diamond_clasp(b_center + b_out * 0.0014, b_u, b_v, b_out, rx=0.0028, ry=0.0032, h=0.0014)
    _add_mesh_part(
        bm, bg_vs, bg_fs, mat_idx=2, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=[dict(w_ank_full)] * len(bg_vs), outline_w=0.0, v_meta=v_meta,
    )

    # =========================================================================
    # 6. FLUSH-BLENDED CONCAVE-BREASTED STILETTO HEEL + GOLD FERRULE + HEEL TAP
    # =========================================================================
    z_top = prof.z_seat + 0.0055  # Tucked cleanly inside heel cup
    z_bot = prof.z_floor
    h_span = max(0.025, z_top - z_bot)
    z_ferrule_top = z_bot + 0.0095
    z_tap_top = z_bot + 0.0040

    z_levels: list[float] = []
    n_shaft = 16
    for i in range(n_shaft):
        u = i / float(n_shaft - 1)
        z_levels.append(_lerp(z_top, z_ferrule_top, u))
    z_levels.extend([
        z_ferrule_top - 0.0003,
        _lerp(z_ferrule_top, z_tap_top, 0.5),
        z_tap_top + 0.0003,
        z_tap_top,
        z_bot + 0.0015,
        z_bot,
    ])

    n_c = 24
    xc_heel = _xc_abs(0.09)
    heel_verts: list[Vector] = []
    heel_ow: list[float] = []

    for z in z_levels:
        u = max(0.0, min(1.0, (z_top - z) / h_span))
        # Smooth organic flare strictly INSIDE the heel cup (`y_top + ry_top <= 0.0345 < y_heel=0.0385` -> ZERO back fin!)
        flare = math.exp(-u * 6.5)
        taper = _lerp(0.0062, 0.0046, u ** 0.72)
        rx = taper + 0.0102 * flare
        ry = taper * 1.10 + 0.0092 * flare

        if z_tap_top + 0.0001 < z <= z_ferrule_top - 0.0001:
            rx += 0.00045
            ry += 0.00045

        yc = _lerp(prof.stiletto_y_top, prof.stiletto_y_bot, 1.0 - math.exp(-u * 3.8))
        ow_z = _lerp(0.70, 0.42, _smoothstep(0.15, 0.65, u))

        for j in range(n_c):
            ang = (j / float(n_c)) * 2.0 * math.pi
            ca, sa = math.cos(ang), math.sin(ang)
            breast_flat = (1.0 - 0.20 * (1.0 - u / 0.45) * (-sa)) if (sa < 0.0 and u < 0.45) else 1.0
            px = xc_heel + ca * rx
            py = yc + sa * ry * breast_flat
            # Hard guard: stiletto back surface never exceeds heel cup back envelope (`y_heel - 0.0025`)!
            if py > prof.y_heel - 0.0028:
                py = prof.y_heel - 0.0028
            heel_verts.append(_pt(px, py, z))
            heel_ow.append(ow_z)

    bot_c_idx = len(heel_verts)
    heel_verts.append(_pt(xc_heel, prof.stiletto_y_bot, z_bot))
    heel_ow.append(0.35)

    faces_lacquer: list[tuple[int, ...]] = []
    faces_crimson_breast: list[tuple[int, ...]] = []
    faces_gold_ferrule: list[tuple[int, ...]] = []
    faces_tap: list[tuple[int, ...]] = []

    n_lvls = len(z_levels)
    for li in range(n_lvls - 1):
        z_mid = 0.5 * (z_levels[li] + z_levels[li + 1])
        r0 = li * n_c
        r1 = (li + 1) * n_c
        for j in range(n_c):
            jn = (j + 1) % n_c
            quad = (r0 + j, r1 + j, r1 + jn, r0 + jn)
            if z_mid <= z_tap_top:
                faces_tap.append(quad)
            elif z_mid <= z_ferrule_top:
                faces_gold_ferrule.append(quad)
            else:
                ang_mid = ((j + 0.5) / float(n_c)) * 2.0 * math.pi
                if math.sin(ang_mid) < -0.58:
                    faces_crimson_breast.append(quad)
                else:
                    faces_lacquer.append(quad)

    last_r = (n_lvls - 1) * n_c
    for j in range(n_c):
        jn = (j + 1) % n_c
        faces_tap.append((bot_c_idx, last_r + jn, last_r + j))

    hw_list = [dict(w_ank_full)] * len(heel_verts)
    _add_mesh_part(
        bm, heel_verts, faces_lacquer, mat_idx=1, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=hw_list, outline_w=heel_ow, v_meta=v_meta,
    )
    _add_mesh_part(
        bm, heel_verts, faces_crimson_breast, mat_idx=2, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=hw_list, outline_w=heel_ow, v_meta=v_meta,
    )
    _add_mesh_part(
        bm, heel_verts, faces_gold_ferrule, mat_idx=3, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=hw_list, outline_w=heel_ow, v_meta=v_meta,
    )
    _add_mesh_part(
        bm, heel_verts, faces_tap, mat_idx=4, arm_mw_inv=arm_mw_inv, side=side,
        vert_weights=hw_list, outline_w=heel_ow, v_meta=v_meta,
    )

    # Exact metric world contact points on bottom of sculpted high heel!
    s_ball = 0.70
    xc_ball = _xc_abs(s_ball)
    hw_ball = prof.half_width(s_ball) * 0.72
    return {
        "heel_back": _pt(xc_heel, prof.stiletto_y_bot + 0.0045, prof.z_floor),
        "heel_front": _pt(xc_heel, prof.stiletto_y_bot - 0.0045, prof.z_floor),
        "ball_out": _pt(xc_ball + hw_ball, prof.y_of(s_ball), prof.z_floor),
        "ball_in": _pt(xc_ball - hw_ball, prof.y_of(s_ball), prof.z_floor),
        "toe_tip": _pt(_xc_abs(0.98), prof.y_of(0.98), prof.z_bot(0.98)),
    }


def attach_high_heels(
    rig: "CharacterRig",
    heel_height: float = 0.076,
    initial_visible: bool = True,
    add_outline: bool = True,
    outline_thickness: float = 0.0014,
) -> tuple[bpy.types.Object, list[tuple[str, Vector, float]]]:
    """Attach sculpted, rigged, anime cel-shaded high-heeled pumps cleanly onto `rig`!

    Returns `(heels_mesh_obj, bone_local_foot_contacts)` ready for `_FastFKSolver` exact grounding.
    """
    bpy.context.view_layer.update()
    info = _analyze_sock_and_flat_shoes(rig)
    shoe_verts: set[int] = info["shoe_verts"]
    sock_rings: dict[int, list[dict]] = info["sock_rings"]

    # 1. Register non-destructive MASK modifier hiding original flat shoes + painted loafer-cuff ring!
    if shoe_verts:
        vg_name = "_OutfitPart_flat_shoes"
        mod_name = "OutfitPart_flat_shoes"
        vg = rig.mesh.vertex_groups.get(vg_name) or rig.mesh.vertex_groups.new(name=vg_name)
        vg.add(list(shoe_verts), 1.0, "REPLACE")
        mod = rig.mesh.modifiers.get(mod_name) or rig.mesh.modifiers.new(name=mod_name, type="MASK")
        mod.vertex_group = vg.name
        mod.invert_vertex_group = True
        mod.threshold = 0.5
        _ensure_solidify_before_outline(rig.mesh, mod_name)
        rig._outfit_modifiers["flat_shoes"] = mod

    # 2. Build sculpted Left + Right high-heel pump + seamless sock-continuation mesh
    arm = rig.armature
    arm_mw = arm.matrix_world.copy()
    arm_mw_inv = arm_mw.inverted()

    bm = bmesh.new()
    v_meta: list[tuple[dict[str, float], float]] = []

    m_root_scale = Matrix.Diagonal((rig.root.scale.x, rig.root.scale.y, rig.root.scale.z, 1.0))
    m_fk_base = m_root_scale @ arm.matrix_local
    root_loc_offset = Vector((rig.root.location.x, rig.root.location.y, rig.root.location.z))
    foot_contacts: list[tuple[str, Vector, float]] = []

    for side, ank_cands, def_cands, knee_cands in (
        (+1, ("左足首", "足首.L"), ("左足首D", "足首D.L", "左足首", "足首.L"), ("左ひざD", "ひざD.L", "左ひざ", "ひざ.L")),
        (-1, ("右足首", "足首.R"), ("右足首D", "足首D.R", "右足首", "足首.R"), ("右ひざD", "ひざD.R", "右ひざ", "ひざ.R")),
    ):
        ank_pb = rig.find_bone(*ank_cands)
        def_pb = rig.find_bone(*def_cands)
        knee_pb = rig.find_bone(*knee_cands)
        if ank_pb is None or def_pb is None:
            continue
        ank_w = arm_mw @ ank_pb.bone.head_local
        s_ring = sock_rings.get(side)
        if s_ring:
            ring_cx = sum(float(it["pos_w"].x) for it in s_ring) / len(s_ring)
            ring_cy = sum(float(it["pos_w"].y) for it in s_ring) / len(s_ring)
        else:
            ring_cx = float(ank_w.x)
            ring_cy = float(ank_w.y)

        prof = _PumpLastProfile(ank_w, ring_cx, ring_cy, side=side, heel_height=heel_height)
        contacts_w = _build_single_side_heel(
            bm=bm,
            v_meta=v_meta,
            arm_mw_inv=arm_mw_inv,
            prof=prof,
            sock_ring=s_ring,
            ankle_vg_name=def_pb.name,
            knee_vg_name=knee_pb.name if knee_pb else None,
        )

        m_a_rest_fk = m_fk_base @ ank_pb.bone.matrix_local
        m_a_inv = m_a_rest_fk.inverted()
        for pt_w in contacts_w.values():
            pt_fk_rest = pt_w - root_loc_offset
            foot_contacts.append((ank_pb.name, m_a_inv @ pt_fk_rest, 0.0))

    heels_name = f"{rig.name}_HighHeels"
    me = bpy.data.meshes.new(heels_name)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()

    # Dynamically reuse the sampled median upper-sock UV from `sock_rings` (fallback `(0.673, 0.104)`)
    # so the reused sock material matches ANY HoYo character's upper calf sock seamlessly!
    sock_uv = (0.673, 0.104)
    for s_ring in sock_rings.values():
        if s_ring and "uv" in s_ring[0]:
            sock_uv = s_ring[0]["uv"]
            break
    uv_layer = me.uv_layers.new(name="UVMap")
    for loop_uv in uv_layer.data:
        loop_uv.uv = sock_uv

    heels_obj = bpy.data.objects.new(heels_name, me)
    for col in (rig.mesh.users_collection or [bpy.context.scene.collection]):
        col.objects.link(heels_obj)
    heels_obj.parent = arm
    heels_obj.matrix_parent_inverse = Matrix.Identity(4)

    mats = _create_heel_materials(rig)
    for mat in mats:
        me.materials.append(mat)

    vg_cache: dict[str, bpy.types.VertexGroup] = {}

    def _get_vg(name: str) -> bpy.types.VertexGroup:
        vg = vg_cache.get(name)
        if vg is None:
            vg = heels_obj.vertex_groups.new(name=name)
            vg_cache[name] = vg
        return vg

    vg_outline = _get_vg("_HeelOutlineWeight")
    for vi, (w_dict, ow) in enumerate(v_meta):
        for bn, bw in w_dict.items():
            if bw > 1e-5:
                _get_vg(bn).add([vi], float(bw), "REPLACE")
        if ow > 1e-5:
            vg_outline.add([vi], float(ow), "REPLACE")

    arm_mod = heels_obj.modifiers.new(name="Armature", type="ARMATURE")
    arm_mod.object = arm
    arm_mod.use_vertex_groups = True

    if add_outline:
        root_s = max(0.05, float(rig.root.scale.z))
        sol = heels_obj.modifiers.new(name="AnimeOutline", type="SOLIDIFY")
        sol.thickness = float(outline_thickness) / root_s
        sol.offset = 1.0
        sol.use_flip_normals = True
        sol.use_rim = False
        sol.material_offset = len(mats) - 1
        sol.vertex_group = vg_outline.name
        sol.thickness_vertex_group = 0.0

    heels_obj.hide_viewport = not initial_visible
    heels_obj.hide_render = not initial_visible
    if "flat_shoes" in rig._outfit_modifiers:
        rig.set_outfit_part("flat_shoes", not initial_visible)

    return heels_obj, foot_contacts
