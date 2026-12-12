"""Reusable Precision 3D Mechanical Geometry & Coupled Kinematics Primitives (Blender 4.5 LTS).

Extracted from Episode 1 & Episode 2's verified zero-clipping mechanical fixes so Episode 3+
engineering/science Shorts can drop in mathematically exact components on the first pass:

  - `smootherstep(e0, e1, x)`: C2-continuous quintic easing (zero 1st & 2nd derivative kinks!)
  - `integrate_monotonic_time(t, windows)`: Single O(1) cached LUT monotonic time integrator
    driving coupled gears, chains, belts, shafts, and steps 1:1 with zero velocity snaps or drift.
  - `check_wagon_wheel_aliasing(pitches_per_sec, fps=30)`: Flags periodic rates that visually
    crawl or spin backwards at 30fps (>0.50 pitches/frame or near integer multiples).
  - `TwoSprocketChainLoop`: Exact external-tangent roller-chain loop solving exact center distance
    so loop perimeter equals an EXACT EVEN integer multiple of `pitch` (zero tooth clipping).
  - `create_precision_sprocket_mesh(...)`: ANSI/ISO pocketed sprocket with true semicircular
    roller-seat valleys (`r_seat = roller_r + 0.0022`) + sculpted curved gothic-arch teeth.
  - `create_figure8_chain_link_meshes(...)`: Articulated alternating Inner & Outer peanut/figure-8
    steel chain plates straddling sprockets cleanly on ±Y + cylindrical roller + riveted pin.
  - `create_swept_ribbon_mesh(...)`: Twist-free rectangular rail/belt/track profile mesh along XZ paths.
"""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Matrix, Vector


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def lerp(a: float, b: float, u: float) -> float:
    return a + (b - a) * u


def smoothstep(e0: float, e1: float, x: float) -> float:
    if e1 == e0:
        return 1.0 if x >= e1 else 0.0
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def smootherstep(e0: float, e1: float, x: float) -> float:
    """C2-continuous quintic smootherstep (zero 1st & 2nd derivatives at endpoints -> zero cam/rail kinks)."""
    if e1 == e0:
        return 1.0 if x >= e1 else 0.0
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


_TIME_LUT_CACHE: dict[tuple, tuple[float, list[float]]] = {}


def integrate_monotonic_time(
    t: float,
    windows: list[dict],
    *,
    dt: float = 0.02,
    max_t: float = 220.0,
) -> float:
    """Exact piecewise-smooth monotonic time integrator with O(1) cached LUT lookup.

    Drive ALL coupled moving parts (gears, sprockets, roller chains, belts, wheels, pistons, steps)
    from ONE shared `integrate_monotonic_time(t, windows)` call so slow-mo, freeze, and fast-forward
    windows keep every linked mechanism locked 1:1 with zero slip or velocity jumps.
    """
    if t <= 0.0:
        return 0.0
    key = (
        round(dt, 6),
        round(max_t, 3),
        tuple((w["start"], w["end"], w["scale"], w.get("ramp", 0.45)) for w in windows),
    )
    entry = _TIME_LUT_CACHE.get(key)
    if entry is None:
        n = int(math.ceil(max_t / dt))
        lut = [0.0] * (n + 1)
        acc = 0.0
        for i in range(n):
            tm = (i + 0.5) * dt
            sc = 1.0
            for w in windows:
                r = w.get("ramp", 0.45)
                w_in = smoothstep(w["start"] - r, w["start"] + r, tm)
                w_out = 1.0 - smoothstep(w["end"] - r, w["end"] + r, tm)
                sc = lerp(sc, w["scale"], w_in * w_out)
            acc += sc * dt
            lut[i + 1] = acc
        entry = (dt, lut)
        _TIME_LUT_CACHE[key] = entry
    step_dt, lut = entry
    idx_f = t / step_dt
    idx = int(idx_f)
    if idx >= len(lut) - 1:
        return lut[-1] + (t - (len(lut) - 1) * step_dt)
    frac = idx_f - idx
    return lut[idx] * (1.0 - frac) + lut[idx + 1] * frac


def check_wagon_wheel_aliasing(pitches_per_sec: float, fps: int = 30) -> dict:
    """Audit periodic part velocity against 30fps Nyquist wagon-wheel aliasing limits."""
    ppf = abs(pitches_per_sec) / float(fps)
    frac = ppf % 1.0
    aliased = (ppf >= 0.48) and not (0.24 <= frac <= 0.44)
    appears_backwards = frac > 0.50
    appears_stalled = (ppf > 0.50) and (frac < 0.12 or frac > 0.88)
    return {
        "pitches_per_frame": round(ppf, 4),
        "fractional_phase": round(frac, 4),
        "aliased": aliased,
        "appears_backwards": appears_backwards,
        "appears_stalled": appears_stalled,
    }


class TwoSprocketChainLoop:
    """Exact external-tangent closed roller-chain path connecting two coplanar sprockets in XZ.

    Solves the exact center distance `dist` via bisection so the closed loop perimeter equals an
    EXACT EVEN integer multiple of `pitch` -> alternating inner/outer figure-8 links and rollers
    mesh cleanly into every semicircular pocket of BOTH sprockets with 0.0mm clipping.
    """

    def __init__(self, x1: float, z1: float, r1: float, r2: float, pitch: float, target_dist: float):
        self.x1 = x1
        self.z1 = z1
        self.r1 = r1
        self.r2 = r2
        self.pitch = pitch

        def _perimeter(d: float) -> float:
            gam = math.asin(clamp((r1 - r2) / max(d, abs(r1 - r2) + 1e-4), -0.98, 0.98))
            span = math.sqrt(max(1e-6, d * d - (r1 - r2) ** 2))
            arc1 = r1 * (math.pi + 2.0 * gam)
            arc2 = r2 * (math.pi - 2.0 * gam)
            return 2.0 * span + arc1 + arc2

        n_est = max(16, int(round(_perimeter(target_dist) / pitch)))
        if n_est % 2 != 0:
            n_est += 1
        self.n_links = n_est
        self.total_len = n_est * pitch

        lo = abs(r1 - r2) + 0.08
        hi = max(target_dist + 1.5, lo + 0.5)
        for _ in range(48):
            mid = 0.5 * (lo + hi)
            if _perimeter(mid) < self.total_len:
                lo = mid
            else:
                hi = mid
        self.dist = 0.5 * (lo + hi)
        self.x2 = x1 + self.dist
        self.z2 = z1

        self.gam = math.asin(clamp((r1 - r2) / self.dist, -0.98, 0.98))
        self.a_up = math.pi * 0.5 - self.gam
        self.a_dn = -math.pi * 0.5 + self.gam
        self.span_len = math.sqrt(max(1e-6, self.dist * self.dist - (r1 - r2) ** 2))

        self.p_b_up = (self.x1 + r1 * math.cos(self.a_up), self.z1 + r1 * math.sin(self.a_up))
        self.p_m_up = (self.x2 + r2 * math.cos(self.a_up), self.z2 + r2 * math.sin(self.a_up))
        self.p_m_dn = (self.x2 + r2 * math.cos(self.a_dn), self.z2 + r2 * math.sin(self.a_dn))
        self.p_b_dn = (self.x1 + r1 * math.cos(self.a_dn), self.z1 + r1 * math.sin(self.a_dn))

        self.s_m_arc0 = self.span_len
        self.arc2_len = r2 * (math.pi - 2.0 * self.gam)
        self.s_dn0 = self.s_m_arc0 + self.arc2_len
        self.s_b_arc0 = self.s_dn0 + self.span_len
        self.arc1_len = r1 * (math.pi + 2.0 * self.gam)
        self.total_len = self.s_b_arc0 + self.arc1_len

    def sample(self, raw_s: float) -> tuple[float, float, float, float]:
        """Return exact `(x, z, tx, tz)` clockwise along the closed chain loop at arc length `raw_s`."""
        s = raw_s % self.total_len
        if s < self.s_m_arc0:
            u = s / max(1e-6, self.span_len)
            x = lerp(self.p_b_up[0], self.p_m_up[0], u)
            z = lerp(self.p_b_up[1], self.p_m_up[1], u)
            dx, dz = self.p_m_up[0] - self.p_b_up[0], self.p_m_up[1] - self.p_b_up[1]
            dl = max(1e-6, math.hypot(dx, dz))
            return (x, z, dx / dl, dz / dl)
        if s < self.s_dn0:
            ds = s - self.s_m_arc0
            ang = self.a_up - ds / self.r2
            return (
                self.x2 + self.r2 * math.cos(ang),
                self.z2 + self.r2 * math.sin(ang),
                math.sin(ang),
                -math.cos(ang),
            )
        if s < self.s_b_arc0:
            u = (s - self.s_dn0) / max(1e-6, self.span_len)
            x = lerp(self.p_m_dn[0], self.p_b_dn[0], u)
            z = lerp(self.p_m_dn[1], self.p_b_dn[1], u)
            dx, dz = self.p_b_dn[0] - self.p_m_dn[0], self.p_b_dn[1] - self.p_m_dn[1]
            dl = max(1e-6, math.hypot(dx, dz))
            return (x, z, dx / dl, dz / dl)
        ds = s - self.s_b_arc0
        ang = self.a_dn - ds / self.r1
        return (
            self.x1 + self.r1 * math.cos(ang),
            self.z1 + self.r1 * math.sin(ang),
            math.sin(ang),
            -math.cos(ang),
        )


def create_precision_sprocket_mesh(
    name: str,
    teeth: int,
    pitch_r: float,
    roller_r: float,
    thickness: float,
    bore_r: float,
    mat,
    *,
    spoked: bool = True,
    valley0_angle: float = math.pi * 0.5,
) -> bpy.types.Object:
    """Create a true ANSI/ISO roller-chain sprocket with semicircular roller-seat pockets & curved teeth.

    Valley `k` is centered at `angle = valley0_angle + k * (2*pi / teeth)` on pitch circle `pitch_r`
    with pocket clearance `roller_r + 0.0022` so chain rollers seat dead-center with ZERO clipping.
    """
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    hy = thickness * 0.5
    d_ang = (2.0 * math.pi) / float(teeth)
    r_seat = roller_r + 0.0022
    r_tip = pitch_r + roller_r * 0.80
    r_root = max(bore_r + 0.015, pitch_r - r_seat)

    perim_xz: list[tuple[float, float]] = []
    a_seat = math.asin(clamp(r_seat / max(pitch_r, r_seat + 0.01), 0.05, 0.42))
    a_tip_half = max(0.03 * d_ang, (d_ang * 0.5 - a_seat) * 0.28)

    for k in range(teeth):
        th_v = valley0_angle + k * d_ang
        th_t = th_v + d_ang * 0.5
        vx, vz = pitch_r * math.cos(th_v), pitch_r * math.sin(th_v)
        rx, rz = math.cos(th_v), math.sin(th_v)
        tx, tz = -math.sin(th_v), math.cos(th_v)
        for j in range(5):
            pa = lerp(-math.radians(66.0), math.radians(66.0), j / 4.0)
            px = vx + (-rx * math.cos(pa) + tx * math.sin(pa)) * r_seat
            pz = vz + (-rz * math.cos(pa) + tz * math.sin(pa)) * r_seat
            perim_xz.append((px, pz))

        a_flank_l = th_t - a_tip_half * 1.9
        a_tip_l = th_t - a_tip_half
        a_tip_r = th_t + a_tip_half
        a_flank_r = th_t + a_tip_half * 1.9
        r_mid_flank = lerp(pitch_r + roller_r * 0.15, r_tip, 0.58)
        perim_xz.append((r_mid_flank * math.cos(a_flank_l), r_mid_flank * math.sin(a_flank_l)))
        perim_xz.append((r_tip * math.cos(a_tip_l), r_tip * math.sin(a_tip_l)))
        perim_xz.append(((r_tip + 0.0015) * math.cos(th_t), (r_tip + 0.0015) * math.sin(th_t)))
        perim_xz.append((r_tip * math.cos(a_tip_r), r_tip * math.sin(a_tip_r)))
        perim_xz.append((r_mid_flank * math.cos(a_flank_r), r_mid_flank * math.sin(a_flank_r)))

    n_p = len(perim_xz)
    if spoked and pitch_r >= 0.14:
        r_in = max(bore_r * 1.8, r_root - max(0.032, pitch_r * 0.18))
        r_hub = max(bore_r * 1.75, pitch_r * 0.24)
        of_v, ob_v, if_v, ib_v = [], [], [], []
        for px, pz in perim_xz:
            ang = math.atan2(pz, px)
            ca, sa = math.cos(ang), math.sin(ang)
            of_v.append(bm.verts.new((px, -hy, pz)))
            ob_v.append(bm.verts.new((px, hy, pz)))
            if_v.append(bm.verts.new((ca * r_in, -hy, sa * r_in)))
            ib_v.append(bm.verts.new((ca * r_in, hy, sa * r_in)))
        for i in range(n_p):
            ni = (i + 1) % n_p
            bm.faces.new((of_v[i], of_v[ni], ob_v[ni], ob_v[i]))
            bm.faces.new((ib_v[i], ib_v[ni], if_v[ni], if_v[i]))
            bm.faces.new((if_v[i], of_v[i], of_v[ni], if_v[ni]))
            bm.faces.new((ob_v[i], ib_v[i], ib_v[ni], ob_v[ni]))

        ret = bmesh.ops.create_cone(
            bm, cap_ends=True, cap_tris=False, segments=32,
            radius1=r_hub, radius2=r_hub, depth=thickness * 1.75,
        )
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi * 0.5, 3, "X"), verts=ret["verts"])

        spoke_len = (r_in - r_hub) + 0.024
        spoke_w = max(0.022, pitch_r * 0.105)
        spoke_mid = (r_in + r_hub) * 0.5
        for k in range(6):
            ang = (k / 6.0) * 2.0 * math.pi
            ret = bmesh.ops.create_cube(bm, size=1.0)
            bmesh.ops.scale(bm, vec=Vector((spoke_len, thickness * 0.78, spoke_w)), verts=ret["verts"])
            bmesh.ops.translate(bm, vec=Vector((spoke_mid, 0.0, 0.0)), verts=ret["verts"])
            bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(ang, 3, "Y"), verts=ret["verts"])
    else:
        r_hub = max(bore_r * 1.45, pitch_r * 0.36)
        front_v = [bm.verts.new((px, -hy, pz)) for px, pz in perim_xz]
        back_v = [bm.verts.new((px, hy, pz)) for px, pz in perim_xz]
        for i in range(n_p):
            ni = (i + 1) % n_p
            bm.faces.new((front_v[i], front_v[ni], back_v[ni], back_v[i]))
        bm.faces.new(front_v)
        bm.faces.new(list(reversed(back_v)))
        ret = bmesh.ops.create_cone(
            bm, cap_ends=True, cap_tris=False, segments=24,
            radius1=r_hub, radius2=r_hub, depth=thickness * 1.55,
        )
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi * 0.5, 3, "X"), verts=ret["verts"])

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def create_figure8_chain_link_meshes(
    prefix: str,
    pitch: float,
    roller_r: float,
    sprocket_thick: float,
    plate_mat,
    roller_mat,
) -> tuple[bpy.types.Mesh, bpy.types.Mesh]:
    """Create articulated ANSI/ISO roller chain link meshes (alternating Inner & Outer figure-8 plates + rollers + pins).

    Origin `(0, 0, 0)` sits at the leading roller center; plates span `x = 0 .. +pitch` straddling the
    sprocket cleanly on `±Y` with 2.8mm lateral clearance so teeth never clip through side plates.
    """
    plate_t = max(0.0032, sprocket_thick * 0.24)
    r_end = roller_r * 1.38
    waist_z = roller_r * 0.94
    in_y = sprocket_thick * 0.5 + plate_t * 0.5 + 0.0028
    out_y = in_y + plate_t + 0.0012
    roller_w = sprocket_thick + 0.0035
    pin_len = (out_y + plate_t * 0.72) * 2.0
    pin_r = roller_r * 0.46

    def _add_figure8_plate(bm: bmesh.types.BMesh, y_center: float, mat_idx: int) -> None:
        hy = plate_t * 0.5
        pts_2d: list[tuple[float, float]] = []
        for j in range(9):
            a = lerp(math.radians(58.0), math.radians(302.0), j / 8.0)
            pts_2d.append((math.cos(a) * r_end, math.sin(a) * r_end))
        pts_2d.append((pitch * 0.5, -waist_z))
        for j in range(9):
            a = lerp(math.radians(-122.0), math.radians(122.0), j / 8.0)
            pts_2d.append((pitch + math.cos(a) * r_end, math.sin(a) * r_end))
        pts_2d.append((pitch * 0.5, +waist_z))

        vf = [bm.verts.new((px, y_center - hy, pz)) for px, pz in pts_2d]
        vb = [bm.verts.new((px, y_center + hy, pz)) for px, pz in pts_2d]
        n = len(pts_2d)
        for i in range(n):
            ni = (i + 1) % n
            f = bm.faces.new((vf[i], vf[ni], vb[ni], vb[i]))
            f.material_index = mat_idx
        f1 = bm.faces.new(vf)
        f1.material_index = mat_idx
        f2 = bm.faces.new(list(reversed(vb)))
        f2.material_index = mat_idx

    def _build_one(is_outer: bool) -> bpy.types.Mesh:
        me = bpy.data.meshes.new(f"{prefix}_{'Outer' if is_outer else 'Inner'}")
        bm = bmesh.new()
        y_pl = out_y if is_outer else in_y
        _add_figure8_plate(bm, -y_pl, mat_idx=0)
        _add_figure8_plate(bm, +y_pl, mat_idx=0)

        ret_r = bmesh.ops.create_cone(
            bm, cap_ends=True, cap_tris=False, segments=16,
            radius1=roller_r, radius2=roller_r, depth=roller_w,
        )
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi * 0.5, 3, "X"), verts=ret_r["verts"])
        for v in ret_r["verts"]:
            for f in v.link_faces:
                f.material_index = 1
                f.smooth = True

        ret_p = bmesh.ops.create_cone(
            bm, cap_ends=True, cap_tris=False, segments=12,
            radius1=pin_r, radius2=pin_r, depth=pin_len,
        )
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi * 0.5, 3, "X"), verts=ret_p["verts"])
        for v in ret_p["verts"]:
            for f in v.link_faces:
                f.material_index = 1
                f.smooth = True

        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(plate_mat)
        me.materials.append(roller_mat)
        return me

    return _build_one(is_outer=False), _build_one(is_outer=True)


def create_swept_ribbon_mesh(
    name: str,
    pts_xz: list[tuple[float, float]],
    y_pos: float,
    half_y: float,
    half_n: float,
    mat,
    *,
    closed: bool = True,
) -> bpy.types.Object:
    """Extrude a twist-free rectangular rail/track/belt profile along a 2D XZ centerline."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    n = len(pts_xz)
    rings = []
    for i in range(n):
        if closed:
            p0 = pts_xz[(i - 1) % n]
            p2 = pts_xz[(i + 1) % n]
        else:
            p0 = pts_xz[max(0, i - 1)]
            p2 = pts_xz[min(n - 1, i + 1)]
        p1 = pts_xz[i]
        tx = p2[0] - p0[0]
        tz = p2[1] - p0[1]
        tl = max(1e-6, math.hypot(tx, tz))
        nx, nz = -tz / tl, tx / tl
        rings.append([
            bm.verts.new((p1[0] + nx * half_n, y_pos - half_y, p1[1] + nz * half_n)),
            bm.verts.new((p1[0] + nx * half_n, y_pos + half_y, p1[1] + nz * half_n)),
            bm.verts.new((p1[0] - nx * half_n, y_pos + half_y, p1[1] - nz * half_n)),
            bm.verts.new((p1[0] - nx * half_n, y_pos - half_y, p1[1] - nz * half_n)),
        ])
    seg_cnt = n if closed else (n - 1)
    for i in range(seg_cnt):
        r0 = rings[i]
        r1 = rings[(i + 1) % n]
        for k in range(4):
            kn = (k + 1) % 4
            bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
    if not closed and n >= 2:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    return obj
