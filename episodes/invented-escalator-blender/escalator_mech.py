"""Exact Parametric C2 Dual-Track 3D Escalator + Precision Meshing Roller Chains & Pocketed Sprockets + Grounded 1896 Rubber Conveyor Belt.

Coordinate System (Blender Z-up):
  +X = uphill / escalator forward travel
  +Z = world UP
  -Y = front (toward camera)
  +Y = back (toward mall storefronts)

Upgrades enforced:
  - Precision ANSI/ISO pocketed sprockets with true semicircular roller-seat pockets & sculpted involute teeth
  - Real articulated alternating figure-8 inner & outer steel chain link plates + central cylindrical rollers + riveted pins
    for BOTH the main 18T Gold step drive chains (y = ±0.525) AND the outboard 24T Bull Gear <-> 12T Motor Pinion drive chain (y = -0.615)!
  - Exact mathematical angular phase lock: EVERY roller seats dead-center inside a sprocket tooth valley with 0.0mm clipping!
  - Full-depth sleek architectural side-truss & under-soffit enclosure (Beat 4 side view has ZERO return steps/rails clipping into the ground floor!)
  - Exact 1.0x conveyor belt slat velocity matching V_BELT (zero disconnect between belt surface and character feet!)
"""
import math
import bpy
import bmesh
from mathutils import Matrix, Vector

from blender_studio.scene_setup import add_passive_collider, make_pbr_material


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
    """C2-continuous quintic smootherstep (zero 1st AND 2nd derivatives at endpoints -> zero rail kinks/snaps!)."""
    if e1 == e0:
        return 1.0 if x >= e1 else 0.0
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


_TIME_LUT_CACHE: dict[tuple, tuple[float, list[float]]] = {}


def integrate_monotonic_time(t: float, windows: list[dict]) -> float:
    """Exact piecewise-smooth monotonic time integrator with O(1) cached LUT lookup."""
    if t <= 0.0:
        return 0.0
    key = tuple((w["start"], w["end"], w["scale"], w.get("ramp", 0.45)) for w in windows)
    dt = 0.02
    entry = _TIME_LUT_CACHE.get(key)
    if entry is None:
        max_t = 220.0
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


class EscalatorSpec:
    """Exact C2 closed-loop dual-track geometry matching real Otis/Schindler escalator kinematics."""

    def __init__(self):
        self.H_FLOOR = 2.75
        self.THETA = math.radians(30.0)
        self.COS_T = math.cos(self.THETA)
        self.SIN_T = math.sin(self.THETA)
        self.TAN_T = math.tan(self.THETA)

        self.STEP_PITCH = 0.400
        self.LINKS_PER_STEP = 3
        self.CHAIN_PITCH = self.STEP_PITCH / self.LINKS_PER_STEP
        self.SPROCKET_TEETH = 18
        self.R_SP = (self.SPROCKET_TEETH * self.CHAIN_PITCH) / (2.0 * math.pi)  # 0.3820m -> exact 1-tooth per chain pitch!
        self.Y_AXLE_OFF = 0.200
        self.WHEEL_SEP = 0.340
        self.TREAD_CX = 0.173

        self.STEP_CLEAR_BELOW_FLOOR = 0.018
        self.Z_BOT = -self.Y_AXLE_OFF
        self.Z_TOP = (self.H_FLOOR - self.STEP_CLEAR_BELOW_FLOOR) - self.Y_AXLE_OFF
        self.R_FIL = 1.05

        self.X0 = -3.35
        self.X_BOT_END = -2.10
        self.X_SLOPE_START = self.X_BOT_END + self.R_FIL * self.SIN_T
        self.Z_SLOPE_START = self.Z_BOT + self.R_FIL * (1.0 - self.COS_T)

        z_span = (self.Z_TOP - self.R_FIL * (1.0 - self.COS_T)) - self.Z_SLOPE_START
        self.L_SLOPE = z_span / self.SIN_T
        self.X_SLOPE_END = self.X_SLOPE_START + self.L_SLOPE * self.COS_T
        self.Z_SLOPE_END = self.Z_SLOPE_START + self.L_SLOPE * self.SIN_T
        self.X_TOP_START = self.X_SLOPE_END + self.R_FIL * self.SIN_T
        self.X_COMB = self.X_TOP_START + 1.38
        self.X_DROP_START = self.X_COMB - 0.10
        self.DROP_Z = 0.000
        self.X_TOP_SP = self.X_COMB + 0.90
        self.Z_SP_TOP = self.Z_TOP - self.DROP_Z

        self.TOP_SP_CX = self.X_TOP_SP
        self.TOP_SP_CZ = self.Z_SP_TOP - self.R_SP
        self.BOT_SP_CX = self.X0
        self.BOT_SP_CZ = self.Z_BOT - self.R_SP

        pts: list[tuple[float, float, str]] = []

        def add_line(x1, z1, x2, z2, n, zone):
            for i in range(n):
                u = i / n
                pts.append((lerp(x1, x2, u), lerp(z1, z2, u), zone))

        def add_arc(cx, cz, r, a0, a1, n, zone):
            for i in range(n):
                a = lerp(a0, a1, i / n)
                pts.append((cx + r * math.cos(a), cz + r * math.sin(a), zone))

        add_line(self.X0, self.Z_BOT, self.X_BOT_END, self.Z_BOT, 16, "bot_flat")
        add_arc(self.X_BOT_END, self.Z_BOT + self.R_FIL, self.R_FIL, -math.pi * 0.5, -math.pi * 0.5 + self.THETA, 28, "bot_curve")
        add_line(self.X_SLOPE_START, self.Z_SLOPE_START, self.X_SLOPE_END, self.Z_SLOPE_END, 48, "slope")
        add_arc(self.X_TOP_START, self.Z_TOP - self.R_FIL, self.R_FIL, math.pi * 0.5 + self.THETA, math.pi * 0.5, 28, "top_curve")
        add_line(self.X_TOP_START, self.Z_TOP, self.X_DROP_START, self.Z_TOP, 24, "top_flat")
        for i in range(32):
            u = i / 32.0
            pts.append((lerp(self.X_DROP_START, self.X_TOP_SP, u), self.Z_TOP - self.DROP_Z * smootherstep(0.0, 1.0, u), "top_dive"))
        add_arc(self.TOP_SP_CX, self.TOP_SP_CZ, self.R_SP, math.pi * 0.5, -math.pi * 0.5, 72, "top_sp")
        dz_ret = -2.0 * self.R_SP
        z_ret_sp = self.Z_SP_TOP + dz_ret
        z_ret_main = self.Z_TOP + dz_ret
        for i in range(32):
            u = i / 32.0
            pts.append((lerp(self.X_TOP_SP, self.X_TOP_START, u), lerp(z_ret_sp, z_ret_main, smootherstep(0.0, 1.0, u)), "ret_top"))
        add_arc(self.X_TOP_START, self.Z_TOP - self.R_FIL + dz_ret, self.R_FIL, math.pi * 0.5, math.pi * 0.5 + self.THETA, 24, "ret_tc")
        add_line(self.X_SLOPE_END, self.Z_SLOPE_END + dz_ret, self.X_SLOPE_START, self.Z_SLOPE_START + dz_ret, 44, "ret_slope")
        add_arc(self.X_BOT_END, self.Z_BOT + self.R_FIL + dz_ret, self.R_FIL, -math.pi * 0.5 + self.THETA, -math.pi * 0.5, 24, "ret_bc")
        add_line(self.X_BOT_END, self.Z_BOT + dz_ret, self.X0, self.Z_BOT + dz_ret, 14, "ret_bot")
        add_arc(self.BOT_SP_CX, self.BOT_SP_CZ, self.R_SP, -math.pi * 0.5, -math.pi * 1.5, 64, "bot_sp")

        self.pts = pts
        # Compute per-segment lengths: keep 18T sprocket arcs (`top_sp`, `bot_sp`) 100% UNSCALED (`1.0x` exact R_SP * dtheta)
        # and absorb the tiny loop-closure adjustment ONLY on non-sprocket runs -> 0.000mm roller-to-valley meshing!
        seg_lens: list[float] = []
        arc_len = 0.0
        non_arc_len = 0.0
        for i in range(len(pts)):
            a = pts[i]
            b = pts[(i + 1) % len(pts)]
            if a[2] in ("top_sp", "bot_sp"):
                # Exact circular arc length (eliminates 72-gon chord shortening!)
                n_sp = 72 if a[2] == "top_sp" else 64
                d_s = (math.pi * self.R_SP) / float(n_sp)
                seg_lens.append(d_s)
                arc_len += d_s
            else:
                d_s = math.hypot(b[0] - a[0], b[1] - a[1])
                seg_lens.append(d_s)
                non_arc_len += d_s
        raw_total = arc_len + non_arc_len

        # Ensure N_CHAIN = N_STEPS * LINKS_PER_STEP is EVEN so alternating inner/outer roller links close seamlessly!
        n_steps_est = max(36, int(round(raw_total / self.STEP_PITCH)))
        if (n_steps_est * self.LINKS_PER_STEP) % 2 != 0:
            n_steps_est += 1
        self.N_STEPS = n_steps_est
        self.L_TOTAL = self.N_STEPS * self.STEP_PITCH
        non_arc_scale = (self.L_TOTAL - arc_len) / max(1e-6, non_arc_len)

        cum = [0.0]
        for i, d_s in enumerate(seg_lens):
            if pts[i][2] in ("top_sp", "bot_sp"):
                cum.append(cum[-1] + d_s)
            else:
                cum.append(cum[-1] + d_s * non_arc_scale)
        self.cum = cum

        self.s1 = next(self.cum[i] for i, p in enumerate(pts) if p[2] == "bot_curve")
        self.s2 = next(self.cum[i] for i, p in enumerate(pts) if p[2] == "slope")
        self.s3 = next(self.cum[i] for i, p in enumerate(pts) if p[2] == "top_curve")
        self.s4 = next(self.cum[i] for i, p in enumerate(pts) if p[2] == "top_flat")
        self.s_dive0 = next(self.cum[i] for i, p in enumerate(pts) if p[2] == "top_dive")
        self.s_top_sp0 = next(self.cum[i] for i, p in enumerate(pts) if p[2] == "top_sp")
        self.s_ret0 = next(self.cum[i] for i, p in enumerate(pts) if p[2] == "ret_top")
        self.s_bot_sp0 = next(self.cum[i] for i, p in enumerate(pts) if p[2] == "bot_sp")

        self.S_TOP_ROLL0 = self.s_dive0 - 0.10
        self.S_TOP_ROLL1 = self.s_ret0 + 0.45
        self.S_BOT_ROLL0 = self.s_bot_sp0 - 0.40
        self.S_BOT_ROLL_END_WRAP = 0.45
        self.S_BOT_ROLL_LEN = (self.L_TOTAL - self.S_BOT_ROLL0) + self.S_BOT_ROLL_END_WRAP

    def sample_gold(self, raw_s: float) -> dict:
        s = raw_s % self.L_TOTAL
        lo, hi = 0, len(self.pts) - 1
        while lo < hi:
            mid = (lo + hi + 1) >> 1
            if self.cum[mid] <= s:
                lo = mid
            else:
                hi = mid - 1
        a = self.pts[lo]
        b = self.pts[(lo + 1) % len(self.pts)]
        seg = max(1e-6, self.cum[lo + 1] - self.cum[lo])
        u = (s - self.cum[lo]) / seg
        x = lerp(a[0], b[0], u)
        z = lerp(a[1], b[1], u)
        dx = b[0] - a[0]
        dz = b[1] - a[1]
        dlen = max(1e-6, math.hypot(dx, dz))
        tx, tz = dx / dlen, dz / dlen
        zone = a[2]

        if self.S_TOP_ROLL0 <= s <= self.S_TOP_ROLL1:
            phi = -math.pi * smootherstep(self.S_TOP_ROLL0, self.S_TOP_ROLL1, s)
        elif self.S_TOP_ROLL1 < s < self.S_BOT_ROLL0:
            phi = -math.pi
        elif s >= self.S_BOT_ROLL0 or s <= self.S_BOT_ROLL_END_WRAP:
            ds_b = (s - self.S_BOT_ROLL0) if s >= self.S_BOT_ROLL0 else (s + self.L_TOTAL - self.S_BOT_ROLL0)
            phi = -math.pi - math.pi * smootherstep(0.0, self.S_BOT_ROLL_LEN, ds_b)
        else:
            phi = 0.0

        cx = x + self.WHEEL_SEP * math.cos(phi)
        cz = z + self.WHEEL_SEP * math.sin(phi)
        return {"x": x, "z": z, "tx": tx, "tz": tz, "phi": phi, "cx": cx, "cz": cz, "zone": zone}


class RigidStairSpec:
    """True naive rigid-staircase prototype (Beats 2-3): straight 30-deg climb on twin chains with NO top flattening."""

    def __init__(self, base: EscalatorSpec):
        self.H_FLOOR = base.H_FLOOR
        self.THETA = base.THETA
        self.COS_T = base.COS_T
        self.SIN_T = base.SIN_T
        self.STEP_PITCH = base.STEP_PITCH
        self.LINKS_PER_STEP = base.LINKS_PER_STEP
        self.CHAIN_PITCH = base.CHAIN_PITCH
        self.R_SP = base.R_SP
        self.Y_AXLE_OFF = base.Y_AXLE_OFF
        self.TREAD_CX = base.TREAD_CX

        a_up = math.pi * 0.5 + self.THETA
        a_dn = -math.pi * 0.5 + self.THETA

        step_corners = [(-0.025, 0.0), (0.371, 0.0), (0.371, self.Y_AXLE_OFF), (-0.025, self.Y_AXLE_OFF)]
        max_x_off = 0.0
        for k in range(181):
            ang = lerp(a_up, a_dn, k / 180.0)
            phi = -(a_up - ang)
            alpha = -phi
            ca, sa = math.cos(alpha), math.sin(alpha)
            gx = self.R_SP * math.cos(ang)
            for lx, lz in step_corners:
                wx = gx + lx * ca + lz * sa
                if wx > max_x_off:
                    max_x_off = wx

        self.X_LANDING_EDGE = base.X_COMB + 0.02
        self.TOP_SP_CX = self.X_LANDING_EDGE - max_x_off - 0.035
        self.TOP_SP_CZ = self.H_FLOOR + 0.07 - self.Y_AXLE_OFF - self.R_SP * math.sin(a_up)

        z_bot_cz = -self.Y_AXLE_OFF - self.R_SP * math.sin(a_up)
        dz_centers = self.TOP_SP_CZ - z_bot_cz
        self.L_SLOPE = dz_centers / self.SIN_T
        self.BOT_SP_CX = self.TOP_SP_CX - self.L_SLOPE * self.COS_T
        self.BOT_SP_CZ = z_bot_cz

        x_bt = self.BOT_SP_CX + self.R_SP * math.cos(a_up)
        z_bt = self.BOT_SP_CZ + self.R_SP * math.sin(a_up)
        x_tt = self.TOP_SP_CX + self.R_SP * math.cos(a_up)
        z_tt = self.TOP_SP_CZ + self.R_SP * math.sin(a_up)
        x_td = self.TOP_SP_CX + self.R_SP * math.cos(a_dn)
        z_td = self.TOP_SP_CZ + self.R_SP * math.sin(a_dn)
        x_bd = self.BOT_SP_CX + self.R_SP * math.cos(a_dn)
        z_bd = self.BOT_SP_CZ + self.R_SP * math.sin(a_dn)

        pts: list[tuple[float, float, str]] = []

        def add_line(x1, z1, x2, z2, n, zone):
            for i in range(n):
                u = i / n
                pts.append((lerp(x1, x2, u), lerp(z1, z2, u), zone))

        def add_arc(cx, cz, r, a0, a1, n, zone):
            for i in range(n):
                a = lerp(a0, a1, i / n)
                pts.append((cx + r * math.cos(a), cz + r * math.sin(a), zone))

        add_line(x_bt, z_bt, x_tt, z_tt, 64, "slope")
        add_arc(self.TOP_SP_CX, self.TOP_SP_CZ, self.R_SP, a_up, a_dn, 56, "top_sp")
        add_line(x_td, z_td, x_bd, z_bd, 56, "ret_slope")
        add_arc(self.BOT_SP_CX, self.BOT_SP_CZ, self.R_SP, a_dn, a_dn - math.pi, 56, "bot_sp")

        self.pts = pts
        # Keep 18T sprocket arcs (`top_sp`, `bot_sp`) 100% UNSCALED (`1.0x`) -> 0.000mm roller-valley meshing!
        seg_lens: list[float] = []
        arc_len = 0.0
        non_arc_len = 0.0
        for i in range(len(pts)):
            a = pts[i]
            b = pts[(i + 1) % len(pts)]
            if a[2] in ("top_sp", "bot_sp"):
                d_s = (math.pi * self.R_SP) / 56.0
                seg_lens.append(d_s)
                arc_len += d_s
            else:
                d_s = math.hypot(b[0] - a[0], b[1] - a[1])
                seg_lens.append(d_s)
                non_arc_len += d_s
        raw_total = arc_len + non_arc_len

        n_est = max(24, min(base.N_STEPS, int(round(raw_total / self.STEP_PITCH))))
        if (n_est * self.LINKS_PER_STEP) % 2 != 0:
            n_est = max(24, n_est - 1)
        self.N_STEPS = n_est
        self.L_TOTAL = self.N_STEPS * self.STEP_PITCH
        non_arc_scale = (self.L_TOTAL - arc_len) / max(1e-6, non_arc_len)

        cum = [0.0]
        for i, d_s in enumerate(seg_lens):
            if pts[i][2] in ("top_sp", "bot_sp"):
                cum.append(cum[-1] + d_s)
            else:
                cum.append(cum[-1] + d_s * non_arc_scale)
        self.cum = cum
        self.a_up = a_up
        self.a_dn = a_dn

        self.s_top0 = next(self.cum[i] for i, p in enumerate(pts) if p[2] == "top_sp")
        self.s_ret0 = next(self.cum[i] for i, p in enumerate(pts) if p[2] == "ret_slope")
        self.s_bot0 = next(self.cum[i] for i, p in enumerate(pts) if p[2] == "bot_sp")
        self.S_TOP_ROLL0 = self.s_top0 - 0.10
        self.S_TOP_ROLL1 = self.s_ret0 + 0.34
        self.S_BOT_ROLL0 = self.s_bot0 - 0.30
        self.S_BOT_ROLL_END = 0.14
        self.S_BOT_ROLL_LEN = (self.L_TOTAL - self.S_BOT_ROLL0) + self.S_BOT_ROLL_END

    def sample(self, raw_s: float) -> dict:
        s = raw_s % self.L_TOTAL
        lo, hi = 0, len(self.pts) - 1
        while lo < hi:
            mid = (lo + hi + 1) >> 1
            if self.cum[mid] <= s:
                lo = mid
            else:
                hi = mid - 1
        a = self.pts[lo]
        b = self.pts[(lo + 1) % len(self.pts)]
        seg = max(1e-6, self.cum[lo + 1] - self.cum[lo])
        u = (s - self.cum[lo]) / seg
        x = lerp(a[0], b[0], u)
        z = lerp(a[1], b[1], u)
        dx = b[0] - a[0]
        dz = b[1] - a[1]
        dlen = max(1e-6, math.hypot(dx, dz))
        tx, tz = dx / dlen, dz / dlen
        zone = a[2]

        if self.S_TOP_ROLL0 <= s <= self.S_TOP_ROLL1:
            phi = -math.pi * smootherstep(self.S_TOP_ROLL0, self.S_TOP_ROLL1, s)
        elif self.S_TOP_ROLL1 < s < self.S_BOT_ROLL0:
            phi = -math.pi
        elif s >= self.S_BOT_ROLL0 or s <= self.S_BOT_ROLL_END:
            ds_b = (s - self.S_BOT_ROLL0) if s >= self.S_BOT_ROLL0 else (s + self.L_TOTAL - self.S_BOT_ROLL0)
            phi = -math.pi - math.pi * smootherstep(0.0, self.S_BOT_ROLL_LEN, ds_b)
        else:
            phi = 0.0

        return {"x": x, "z": z, "tx": tx, "tz": tz, "phi": phi, "zone": zone}


class TwoSprocketChainLoop:
    """Exact tangent-to-tangent closed roller-chain path connecting two coplanar sprockets (Bull Gear <-> Motor Pinion).

    Automatically solves exact center distance `dist` so the closed loop perimeter equals an EXACT EVEN integer
    multiple of `pitch` -> alternating inner/outer figure-8 links & rollers mesh cleanly into EVERY tooth valley of BOTH cogs!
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

        # Choose nearest EVEN integer link count for seamless alternating inner/outer link wrap!
        n_est = max(16, int(round(_perimeter(target_dist) / pitch)))
        if n_est % 2 != 0:
            n_est += 1
        self.n_links = n_est
        self.total_len = n_est * pitch

        # Bisection solve for exact center distance `dist`
        lo = abs(r1 - r2) + 0.15
        hi = target_dist + 1.5
        for _ in range(48):
            mid = 0.5 * (lo + hi)
            if _perimeter(mid) < self.total_len:
                lo = mid
            else:
                hi = mid
        self.dist = 0.5 * (lo + hi)
        self.x2 = x1 + self.dist
        self.z2 = z1

        # Exact tangent angles (outward normal to upper & lower tangent spans)
        self.gam = math.asin(clamp((r1 - r2) / self.dist, -0.98, 0.98))
        self.a_up = math.pi * 0.5 - self.gam          # Top tangent contact angle on BOTH sprockets!
        self.a_dn = -math.pi * 0.5 + self.gam         # Bottom tangent contact angle on BOTH sprockets!
        self.span_len = math.sqrt(max(1e-6, self.dist * self.dist - (r1 - r2) ** 2))

        # Exact clockwise loop segments starting at Bull Gear top tangent (a_up):
        # 1) Upper straight tangent: Bull(a_up) -> Motor(a_up)
        # 2) Motor pinion clockwise arc: a_up -> a_dn (angle sweep = pi - 2*gam)
        # 3) Lower straight tangent: Motor(a_dn) -> Bull(a_dn)
        # 4) Bull gear clockwise arc: a_dn -> a_up - 2*pi (wait: clockwise from a_dn goes down/left/up to a_up - 2*pi, sweep = pi + 2*gam!)
        self.p_b_up = (self.x1 + r1 * math.cos(self.a_up), self.z1 + r1 * math.sin(self.a_up))
        self.p_m_up = (self.x2 + r2 * math.cos(self.a_up), self.z2 + r2 * math.sin(self.a_up))
        self.p_m_dn = (self.x2 + r2 * math.cos(self.a_dn), self.z2 + r2 * math.sin(self.a_dn))
        self.p_b_dn = (self.x1 + r1 * math.cos(self.a_dn), self.z1 + r1 * math.sin(self.a_dn))

        self.s_m_arc0 = self.span_len
        self.arc2_len = r2 * (math.pi - 2.0 * self.gam)
        self.s_dn0 = self.s_m_arc0 + self.arc2_len
        self.s_b_arc0 = self.s_dn0 + self.span_len
        self.arc1_len = r1 * (math.pi + 2.0 * self.gam)
        # Exact total length check
        self.total_len = self.s_b_arc0 + self.arc1_len

    def sample(self, raw_s: float) -> tuple[float, float, float, float]:
        """Return exact `(x, z, tx, tz)` clockwise along the chain loop at arc length `raw_s`."""
        s = raw_s % self.total_len
        if s < self.s_m_arc0:
            u = s / max(1e-6, self.span_len)
            x = lerp(self.p_b_up[0], self.p_m_up[0], u)
            z = lerp(self.p_b_up[1], self.p_m_up[1], u)
            dx, dz = self.p_m_up[0] - self.p_b_up[0], self.p_m_up[1] - self.p_b_up[1]
            dl = max(1e-6, math.hypot(dx, dz))
            return (x, z, dx / dl, dz / dl)
        elif s < self.s_dn0:
            ds = s - self.s_m_arc0
            ang = self.a_up - ds / self.r2
            return (self.x2 + self.r2 * math.cos(ang), self.z2 + self.r2 * math.sin(ang), math.sin(ang), -math.cos(ang))
        elif s < self.s_b_arc0:
            u = (s - self.s_dn0) / max(1e-6, self.span_len)
            x = lerp(self.p_m_dn[0], self.p_b_dn[0], u)
            z = lerp(self.p_m_dn[1], self.p_b_dn[1], u)
            dx, dz = self.p_b_dn[0] - self.p_m_dn[0], self.p_b_dn[1] - self.p_m_dn[1]
            dl = max(1e-6, math.hypot(dx, dz))
            return (x, z, dx / dl, dz / dl)
        else:
            ds = s - self.s_b_arc0
            # Clockwise from a_dn (-pi/2 + gam) around left side (pi) up to a_up (pi/2 - gam) -> angle decreases!
            ang = self.a_dn - ds / self.r1
            return (self.x1 + self.r1 * math.cos(ang), self.z1 + self.r1 * math.sin(ang), math.sin(ang), -math.cos(ang))


def _create_swept_ribbon_mesh(
    name: str,
    pts_xz: list[tuple[float, float]],
    y_pos: float,
    half_y: float,
    half_n: float,
    mat,
    closed: bool = True,
) -> bpy.types.Object:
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
        ring = [
            bm.verts.new((p1[0] + nx * half_n, y_pos - half_y, p1[1] + nz * half_n)),
            bm.verts.new((p1[0] + nx * half_n, y_pos + half_y, p1[1] + nz * half_n)),
            bm.verts.new((p1[0] - nx * half_n, y_pos + half_y, p1[1] - nz * half_n)),
            bm.verts.new((p1[0] - nx * half_n, y_pos - half_y, p1[1] - nz * half_n)),
        ]
        rings.append(ring)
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


def _create_profile_panel_mesh(
    name: str,
    top_pts: list[tuple[float, float]],
    bot_pts: list[tuple[float, float]],
    y_pos: float,
    thickness_y: float,
    mat,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    hy = thickness_y * 0.5
    n = len(top_pts)
    tf, tb, bf, bb = [], [], [], []
    for (tx, tz), (bx, bz) in zip(top_pts, bot_pts):
        tf.append(bm.verts.new((tx, y_pos - hy, tz)))
        tb.append(bm.verts.new((tx, y_pos + hy, tz)))
        bf.append(bm.verts.new((bx, y_pos - hy, bz)))
        bb.append(bm.verts.new((bx, y_pos + hy, bz)))
    for i in range(n - 1):
        bm.faces.new((bf[i], bf[i + 1], tf[i + 1], tf[i]))
        bm.faces.new((tb[i], tb[i + 1], bb[i + 1], bb[i]))
        bm.faces.new((tf[i], tf[i + 1], tb[i + 1], tb[i]))
        bm.faces.new((bb[i], bb[i + 1], bf[i + 1], bf[i]))
    bm.faces.new((bf[0], tf[0], tb[0], bb[0]))
    bm.faces.new((bb[-1], tb[-1], tf[-1], bf[-1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _create_precision_sprocket_mesh(
    name: str,
    teeth: int,
    pitch_r: float,
    roller_r: float,
    thickness: float,
    bore_r: float,
    mat,
    spoked: bool = True,
    valley0_angle: float = math.pi * 0.5,
) -> bpy.types.Object:
    """Create a true ANSI/ISO roller-chain sprocket with semicircular roller-seat valleys & curved gothic-arch teeth!

    Valley `k` is centered EXACTLY at `angle = valley0_angle + k * (2*pi / teeth)` on circle `pitch_r` with
    pocket clearance `roller_r + 0.002` so every chain roller seats dead-center in a pocket with ZERO clipping!
    """
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    hy = thickness * 0.5
    d_ang = (2.0 * math.pi) / float(teeth)
    r_seat = roller_r + 0.0022
    r_tip = pitch_r + roller_r * 0.80
    r_root = max(bore_r + 0.015, pitch_r - r_seat)

    # Build smooth 2D perimeter of all `teeth` semicircular roller pockets + tapered involute-style teeth!
    # Per tooth period (starting at valley k center -> rising tooth flank -> rounded tooth tip -> falling flank -> valley k+1):
    # 10 profile samples per tooth -> super crisp machined cog silhouette!
    perim_xz: list[tuple[float, float]] = []
    # Half angular width of the roller pocket seat on the pitch circle
    a_seat = math.asin(clamp(r_seat / max(pitch_r, r_seat + 0.01), 0.05, 0.42))
    # Angular width of sculpted tooth flank & tip
    a_tip_half = max(0.03 * d_ang, (d_ang * 0.5 - a_seat) * 0.28)

    for k in range(teeth):
        th_v = valley0_angle + k * d_ang
        th_t = th_v + d_ang * 0.5
        # 5 points tracing the true concave circular pocket centered at `(pitch_r, th_v)`!
        vx, vz = pitch_r * math.cos(th_v), pitch_r * math.sin(th_v)
        # Local inward radial & tangent basis at valley `k`
        rx, rz = math.cos(th_v), math.sin(th_v)
        tx, tz = -math.sin(th_v), math.cos(th_v)
        for j in range(5):
            # Pocket arc from -68 deg (left flank) through 0 deg (bottom of seat) to +68 deg (right flank)
            pa = lerp(-math.radians(66.0), math.radians(66.0), j / 4.0)
            px = vx + (-rx * math.cos(pa) + tx * math.sin(pa)) * r_seat
            pz = vz + (-rz * math.cos(pa) + tz * math.sin(pa)) * r_seat
            perim_xz.append((px, pz))

        # Sculpted curved tooth rising cleanly between valley `k` and valley `k+1`!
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
        for i, (px, pz) in enumerate(perim_xz):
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

        # Central machined hub boss
        ret = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=32, radius1=r_hub, radius2=r_hub, depth=thickness * 1.75)
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi * 0.5, 3, "X"), verts=ret["verts"])

        # 6 crisp machined radial spokes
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
        # Solid web pinion with recessed hub boss (12T copper motor pinion!)
        r_hub = max(bore_r * 1.45, pitch_r * 0.36)
        front_v = [bm.verts.new((px, -hy, pz)) for px, pz in perim_xz]
        back_v = [bm.verts.new((px, hy, pz)) for px, pz in perim_xz]
        for i in range(n_p):
            ni = (i + 1) % n_p
            bm.faces.new((front_v[i], front_v[ni], back_v[ni], back_v[i]))
        bm.faces.new(front_v)
        bm.faces.new(list(reversed(back_v)))
        ret = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=24, radius1=r_hub, radius2=r_hub, depth=thickness * 1.55)
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi * 0.5, 3, "X"), verts=ret["verts"])

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _make_figure8_roller_link_meshes(
    prefix: str,
    pitch: float,
    roller_r: float,
    sprocket_thick: float,
    plate_mat,
    roller_mat,
) -> tuple[bpy.types.Mesh, bpy.types.Mesh]:
    """Create TRUE articulated ANSI/ISO roller chain link meshes (alternating Inner & Outer peanut/figure-8 plates + rollers + pins!).

    Origin `(0, 0, 0)` sits at the link's LEADING roller center, and the link plates span from `x = 0` to `x = +pitch`
    (so every roller sits dead-center at `x = 0` inside the sprocket pocket while plates straddle cleanly on ±Y!).
    """
    plate_t = max(0.0030, sprocket_thick * 0.22)
    r_end = roller_r * 1.28
    waist_z = roller_r * 0.88
    in_y = sprocket_thick * 0.5 + plate_t * 0.5 + 0.0028   # Clear 2.8mm gap on BOTH sides of sprocket teeth!
    out_y = in_y + plate_t + 0.0012
    roller_w = sprocket_thick + 0.0035
    pin_len = (out_y + plate_t * 0.72) * 2.0
    pin_r = roller_r * 0.46

    def _add_figure8_plate(bm: bmesh.types.BMesh, y_center: float, mat_idx: int):
        """Extrude a sleek dog-bone / figure-8 steel chain link plate spanning x = [0 .. +pitch] centered at `y_center`."""
        hy = plate_t * 0.5
        pts_2d: list[tuple[float, float]] = []
        # Left circular lobe centered at (0, 0) from +62 deg -> +298 deg
        for j in range(9):
            a = lerp(math.radians(58.0), math.radians(302.0), j / 8.0)
            pts_2d.append((math.cos(a) * r_end, math.sin(a) * r_end))
        # Bottom pinched waist midpoint
        pts_2d.append((pitch * 0.5, -waist_z))
        # Right circular lobe centered at (+pitch, 0) from -122 deg -> +122 deg
        for j in range(9):
            a = lerp(math.radians(-122.0), math.radians(122.0), j / 8.0)
            pts_2d.append((pitch + math.cos(a) * r_end, math.sin(a) * r_end))
        # Top pinched waist midpoint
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
        # 1) Twin figure-8 steel side plates straddling the sprocket cleanly on -Y and +Y
        _add_figure8_plate(bm, -y_pl, mat_idx=0)
        _add_figure8_plate(bm, +y_pl, mat_idx=0)
        # 2) Central cylindrical steel roller at x = 0 (meshes directly INTO every sprocket tooth valley!)
        ret_r = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=16, radius1=roller_r, radius2=roller_r, depth=roller_w)
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi * 0.5, 3, "X"), verts=ret_r["verts"])
        for v in ret_r["verts"]:
            for f in v.link_faces:
                f.material_index = 1
                f.smooth = True
        # 3) Riveted steel pin spanning full chain width at x = 0!
        ret_p = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=12, radius1=pin_r, radius2=pin_r, depth=pin_len)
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


def _create_box(name: str, size: tuple[float, float, float], loc: tuple[float, float, float], mat, parent=None, rot_y: float = 0.0) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(loc)
    obj.rotation_euler = (0.0, rot_y, 0.0)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    if parent:
        obj.parent = parent
    return obj


def _create_cyl_y(name: str, radius: float, length: float, loc: tuple[float, float, float], mat, parent=None, segs: int = 36) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=radius, radius2=radius, depth=length)
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi * 0.5, 3, "X"), verts=bm.verts)
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(loc)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    if parent:
        obj.parent = parent
    return obj


def _build_step_template_meshes(mats: dict, y_axle_off: float = 0.200, wheel_sep: float = 0.340, tread_cx: float = 0.173) -> dict:
    """Build reusable grooved escalator step meshes with cleanly layered axles (Cyan ±0.415, Gold wheel ±0.482, Gold chain ±0.525!)."""
    W = 0.396
    Y_FULL = 0.88
    CLEAT_COUNT = 16
    CLEAT_STEP_Y = 0.048
    Y_START = -((CLEAT_COUNT - 1) * CLEAT_STEP_Y) * 0.5
    Z0 = y_axle_off

    def make_multi_box_mesh(name, boxes, mat, cyls=None):
        mesh = bpy.data.meshes.new(name)
        bm = bmesh.new()
        for sz, loc in boxes:
            ret = bmesh.ops.create_cube(bm, size=1.0)
            bmesh.ops.scale(bm, vec=Vector(sz), verts=ret["verts"])
            bmesh.ops.translate(bm, vec=Vector(loc), verts=ret["verts"])
        for rad, length, loc in (cyls or []):
            ret = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=16, radius1=rad, radius2=rad, depth=length)
            bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi * 0.5, 3, "X"), verts=ret["verts"])
            bmesh.ops.translate(bm, vec=Vector(loc), verts=ret["verts"])
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(mat)
        return mesh

    body_boxes = [
        ((W, Y_FULL, 0.022), (tread_cx, 0.0, Z0 - 0.0265)),
        ((0.026, Y_FULL - 0.02, 0.188), (tread_cx - W * 0.5 + 0.013, 0.0, Z0 - 0.116)),
        ((wheel_sep + 0.05, 0.022, y_axle_off - 0.03), (wheel_sep * 0.5, -0.340, y_axle_off * 0.48)),
        ((wheel_sep + 0.05, 0.022, y_axle_off - 0.03), (wheel_sep * 0.5, 0.340, y_axle_off * 0.48)),
    ]
    axle_cyls = [
        (0.013, 1.11, (0.0, 0.0, 0.0)),           # Gold axle pin extending cleanly through Gold wheel & Gold chain at y = ±0.528!
        (0.012, 0.86, (wheel_sep, 0.0, 0.0)),     # Cyan axle shaft extending cleanly through Cyan wheel at y = ±0.402
    ]
    nose_x0 = tread_cx - W * 0.5
    nose_x1 = nose_x0 + 0.020
    back_x1 = tread_cx + W * 0.5
    back_w = back_x1 - nose_x1
    back_cx = (nose_x1 + back_x1) * 0.5

    cleat_boxes = [((back_w - 0.004, 0.020, 0.015), (back_cx, Y_START + i * CLEAT_STEP_Y, Z0 - 0.0075)) for i in range(CLEAT_COUNT)]
    yellow_boxes = [
        ((back_w, 0.032, 0.015), (back_cx, -Y_FULL * 0.5 + 0.016, Z0 - 0.0075)),
        ((back_w, 0.032, 0.015), (back_cx, Y_FULL * 0.5 - 0.016, Z0 - 0.0075)),
        ((0.020, Y_FULL, 0.015), ((nose_x0 + nose_x1) * 0.5, 0.0, Z0 - 0.0075)),
    ]

    return {
        "body_std": make_multi_box_mesh("StepBodyStd", body_boxes, mats["step_metal"], axle_cyls),
        "body_hero": make_multi_box_mesh("StepBodyHero", body_boxes, mats["hero_step"], axle_cyls),
        "cleats_std": make_multi_box_mesh("StepCleatsStd", cleat_boxes, mats["step_cleat"]),
        "cleats_hero": make_multi_box_mesh("StepCleatsHero", cleat_boxes, mats["hero_cleat"]),
        "smooth_cover": make_multi_box_mesh("StepSmoothCover", [((back_w, Y_FULL - 0.064, 0.015), (back_cx, 0.0, Z0 - 0.0075))], mats["brushed_steel"]),
        "yellow_trim": make_multi_box_mesh("StepYellowTrim", yellow_boxes, mats["safety_yellow"]),
        "cleat_count": CLEAT_COUNT,
        "cleat_step_y": CLEAT_STEP_Y,
        "y_start": Y_START,
        "y_full": Y_FULL,
    }


def _make_wheel_mesh(name: str, radius: float, thickness: float, mat, spoke_mat=None) -> bpy.types.Mesh:
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    ret = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=32, radius1=radius, radius2=radius, depth=thickness)
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi * 0.5, 3, "X"), verts=ret["verts"])
    ret2 = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=20, radius1=radius * 0.42, radius2=radius * 0.42, depth=thickness * 1.38)
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi * 0.5, 3, "X"), verts=ret2["verts"])
    # High-contrast cross spokes protruding slightly past the wheel face so wheel rotation is unmistakably visible!
    spoke_idx = 1 if spoke_mat is not None else 0
    for ang in (0.0, math.pi * 0.5):
        ret_s = bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=Vector((radius * 1.82, thickness * 1.24, radius * 0.22)), verts=ret_s["verts"])
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(ang, 3, "Y"), verts=ret_s["verts"])
        for v in ret_s["verts"]:
            for f in v.link_faces:
                f.material_index = spoke_idx
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = True
    mesh.materials.append(mat)
    if spoke_mat is not None:
        mesh.materials.append(spoke_mat)
    return mesh


def build_escalator_and_belt(scene: bpy.types.Scene) -> dict:
    """Build the grounded 1896 rubber conveyor belt + full dual-track escalator with TRUE meshing sprockets & roller chains."""
    spec = EscalatorSpec()
    rigid_spec = RigidStairSpec(spec)

    from blender_studio.look_style import is_witness_noir
    _witness_mech = is_witness_noir()
    if _witness_mech:
        from blender_studio.polyhaven_loader import make_polyhaven_pbr_material as _ph_pbr
        _m_truss = _ph_pbr("TrussSteel", "metal_plate_02", tile_size_m=1.4, tint=(0.24, 0.28, 0.38), tint_strength=0.72, roughness_scale=0.38, roughness_bias=0.18, normal_strength=0.78, metallic=0.84)
        _m_panel = _ph_pbr("TrussPanelSilver", "metal_plate_02", tile_size_m=1.3, tint=(0.76, 0.82, 0.92), tint_strength=0.35, roughness_scale=0.30, roughness_bias=0.12, normal_strength=0.68, metallic=0.90)
        _m_brush = _ph_pbr("BrushedSteel", "metal_plate_02", tile_size_m=1.1, tint=(0.88, 0.92, 0.98), tint_strength=0.22, roughness_scale=0.26, roughness_bias=0.10, normal_strength=0.62, metallic=0.92)
    else:
        _m_truss = _m_panel = _m_brush = None

    mats = {
        "truss_steel": _m_truss or make_pbr_material("TrussSteel", (0.14, 0.17, 0.22), roughness=0.38, metallic=0.82),
        "truss_girder": (
            make_pbr_material("TrussGirderSteel", (0.26, 0.30, 0.36), roughness=0.40, metallic=0.68, emission_color=(0.14, 0.20, 0.28), emission_strength=0.05)
            if _witness_mech
            else make_pbr_material("TrussGirderSteel", (0.34, 0.38, 0.44), roughness=0.34, metallic=0.80)
        ),
        "truss_panel": _m_panel or make_pbr_material("TrussPanelSilver", (0.58, 0.62, 0.68), roughness=0.26, metallic=0.88),
        "dark_steel": make_pbr_material("DarkSteel", (0.08, 0.10, 0.14), roughness=0.36, metallic=0.86),
        "brushed_steel": _m_brush or make_pbr_material("BrushedSteel", (0.76, 0.79, 0.84), roughness=0.20, metallic=0.92),
        "chrome": make_pbr_material("Chrome", (0.90, 0.93, 0.96), roughness=0.10, metallic=0.98),
        "step_metal": make_pbr_material("StepMetal", (0.30, 0.34, 0.40), roughness=0.28, metallic=0.86),
        "step_cleat": make_pbr_material("StepCleat", (0.60, 0.65, 0.72), roughness=0.20, metallic=0.92),
        "hero_step": make_pbr_material("HeroStep", (0.48, 0.62, 0.78), roughness=0.28, metallic=0.68, emission_color=(0.16, 0.56, 0.82), emission_strength=0.015),
        "hero_cleat": make_pbr_material("HeroCleat", (0.52, 0.66, 0.80), roughness=0.24, metallic=0.78, emission_color=(0.16, 0.56, 0.82), emission_strength=0.012),
        "safety_yellow": make_pbr_material("SafetyYellow", (0.95, 0.74, 0.04), roughness=0.26, metallic=0.18),
        "gold_rail": make_pbr_material("GoldRail", (0.94, 0.66, 0.10), roughness=0.16, metallic=0.94, emission_color=(0.90, 0.56, 0.04), emission_strength=0.05),
        "gold_wheel_bright": make_pbr_material("GoldWheelBright", (0.99, 0.78, 0.16), roughness=0.14, metallic=0.95, emission_color=(0.95, 0.62, 0.05), emission_strength=0.08),
        "cyan_rail": make_pbr_material("CyanRail", (0.06, 0.74, 0.90), roughness=0.16, metallic=0.90, emission_color=(0.04, 0.58, 0.78), emission_strength=0.08),
        "cyan_wheel_bright": make_pbr_material("CyanWheelBright", (0.26, 0.88, 1.0), roughness=0.13, metallic=0.92, emission_color=(0.08, 0.68, 0.88), emission_strength=0.12),
        "chain_plate": make_pbr_material("ChainPlate", (0.72, 0.44, 0.08), roughness=0.24, metallic=0.92),
        "chain_roller": make_pbr_material("ChainRollerSteel", (0.82, 0.85, 0.90), roughness=0.14, metallic=0.96),
        "drive_chain": make_pbr_material("DriveChain", (0.22, 0.26, 0.34), roughness=0.26, metallic=0.90),
        "motor_teal": make_pbr_material("MotorTeal", (0.05, 0.48, 0.46), roughness=0.26, metallic=0.78),
        "copper": make_pbr_material("Copper", (0.88, 0.48, 0.12), roughness=0.18, metallic=0.96),
        "handrail_black": make_pbr_material("HandrailBlack", (0.05, 0.06, 0.08), roughness=0.38, metallic=0.20),
        "danger_red": make_pbr_material("DangerRed", (0.92, 0.16, 0.16), roughness=0.22, metallic=0.18, emission_color=(0.88, 0.12, 0.12), emission_strength=0.45),
        "pit_dark": make_pbr_material("PitDark", (0.05, 0.06, 0.09), roughness=0.88, metallic=0.05),
    }

    # Striped procedural rubber conveyor belt material (1.0x object-meter coords -> exact V_BELT surface speed!)
    belt_mat = bpy.data.materials.new("RubberBeltMat")
    belt_mat.use_nodes = True
    nt = belt_mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "X"
    wave.inputs["Scale"].default_value = 4.5
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color = (0.10, 0.12, 0.17, 1.0) if _witness_mech else (0.08, 0.10, 0.13, 1.0)
    ramp.color_ramp.elements[1].position = 0.75
    ramp.color_ramp.elements[1].color = (0.28, 0.34, 0.44, 1.0) if _witness_mech else (0.20, 0.25, 0.32, 1.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], wave.inputs["Vector"])
    nt.links.new(wave.outputs["Color"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    if _witness_mech:
        # Smooth flicker-free ribbed rubber tread bump + subtle satin sheen!
        bmp_b = nt.nodes.new("ShaderNodeBump")
        bmp_b.inputs["Strength"].default_value = 0.16
        bmp_b.inputs["Distance"].default_value = 0.008
        nt.links.new(wave.outputs["Fac"], bmp_b.inputs["Height"])
        nt.links.new(bmp_b.outputs["Normal"], bsdf.inputs["Normal"])
        bsdf.inputs["Roughness"].default_value = 0.46
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = 0.18
            bsdf.inputs["Coat Roughness"].default_value = 0.28
    else:
        bsdf.inputs["Roughness"].default_value = 0.72
    mats["rubber_belt"] = belt_mat
    belt_mapping_node = mp

    glass_mat = bpy.data.materials.new("TemperedGlassMat")
    glass_mat.use_nodes = True
    if hasattr(glass_mat, "surface_render_method"):
        glass_mat.surface_render_method = "BLENDED"
    if hasattr(glass_mat, "use_raytrace_refraction"):
        glass_mat.use_raytrace_refraction = False
    g_bsdf = glass_mat.node_tree.nodes.get("Principled BSDF")
    g_bsdf.inputs["Base Color"].default_value = (0.72, 0.90, 1.0, 1.0)
    g_bsdf.inputs["Roughness"].default_value = 0.06
    g_bsdf.inputs["Alpha"].default_value = 0.06
    if "Specular IOR Level" in g_bsdf.inputs:
        g_bsdf.inputs["Specular IOR Level"].default_value = 0.08
    mats["glass"] = glass_mat

    # ---------------- 1. GROUNDED 1896 SLOPED RUBBER CONVEYOR BELT (BEAT 1) ----------------
    belt_root = bpy.data.objects.new("Belt1896_Root", None)
    scene.collection.objects.link(belt_root)

    belt_start_x = spec.X_BOT_END - 0.35
    belt_end_x = spec.X_COMB + 0.02
    belt_dx = belt_end_x - belt_start_x
    belt_dz = spec.H_FLOOR
    belt_len = math.hypot(belt_dx, belt_dz)
    belt_ang = math.atan2(belt_dz, belt_dx)
    belt_mid_x = (belt_start_x + belt_end_x) * 0.5
    belt_mid_z = belt_dz * 0.5

    def belt_top_z(x: float) -> float:
        if x > belt_start_x:
            return (x - belt_start_x) * math.tan(belt_ang) + 0.012
        if x > belt_start_x - 0.38:
            return 0.022 * smoothstep(belt_start_x - 0.38, belt_start_x - 0.24, x)
        return 0.0

    _create_box("BeltFrame", (belt_len, 1.06, 0.22), (belt_mid_x, 0.0, belt_mid_z - 0.12), mats["truss_steel"], belt_root, rot_y=-belt_ang)
    belt_surface = _create_box("BeltSurface", (belt_len, 0.94, 0.036), (belt_mid_x, 0.0, belt_mid_z - 0.008), mats["rubber_belt"], belt_root, rot_y=-belt_ang)
    add_passive_collider(belt_surface, friction=0.15)

    for sgn in (-1, 1):
        _create_box(f"BeltRail_{sgn}", (belt_len, 0.048, 0.10), (belt_mid_x, sgn * 0.53, belt_mid_z + 0.045), mats["brushed_steel"], belt_root, rot_y=-belt_ang)

    for idx, frac in enumerate((0.28, 0.58, 0.88)):
        sx = lerp(belt_start_x, belt_end_x, frac)
        sz = max(0.24, (sx - belt_start_x) * math.tan(belt_ang) - 0.14)
        for sgn in (-1, 1):
            _create_box(f"BeltPost_{idx}_{sgn}", (0.10, 0.09, sz), (sx, sgn * 0.48, sz * 0.5), mats["dark_steel"], belt_root)
            _create_box(f"BeltPad_{idx}_{sgn}", (0.22, 0.18, 0.03), (sx, sgn * 0.48, 0.015), mats["truss_steel"], belt_root)
        _create_box(f"BeltCross_{idx}", (0.07, 1.00, 0.07), (sx, 0.0, sz * 0.52), mats["dark_steel"], belt_root)

    _create_box("BeltBotApron", (0.44, 1.04, 0.022), (belt_start_x - 0.16, 0.0, 0.011), mats["brushed_steel"], belt_root)
    _create_box("BeltTopApron", (0.32, 1.04, 0.028), (belt_end_x + 0.14, 0.0, spec.H_FLOOR - 0.014), mats["brushed_steel"], belt_root)
    belt_rollers = []
    for idx, (rx, rz) in enumerate(((belt_start_x + 0.06, -0.075), (belt_end_x - 0.04, spec.H_FLOOR - 0.13))):
        rg = bpy.data.objects.new(f"BeltRoller_{idx}", None)
        rg.location = Vector((rx, 0.0, rz))
        rg.parent = belt_root
        scene.collection.objects.link(rg)
        _create_cyl_y(f"BeltDrum_{idx}", 0.082, 0.96, (0, 0, 0), mats["chrome"], rg)
        _create_box(f"BeltStripe_{idx}", (0.15, 0.98, 0.018), (0, 0, 0), mats["danger_red"], rg)
        belt_rollers.append(rg)

    # ---------------- 2. MAIN DUAL-TRACK 3D ESCALATOR ASSEMBLY (CLEAN Y-LAYERING & UNDER-WHEEL RAILS!) ----------------
    # Front (-Y) clearance stack:
    #   Cyan wheel + Cyan rail directly beneath tire: y = ±0.402 (R_CYAN = 0.048m -> ZERO axle skewering!)
    #   Gold wheel + Gold rail directly beneath tire: y = ±0.468 (R_GOLD = 0.056m -> extends +21mm above/below sleek chain!)
    #   18T Gold Sprocket + Articulated Gold Roller Chain: BOTH at y = ±0.528 (22mm clean gap outside Gold wheel!)
    #   Outboard 24T Chrome Bull Gear + Articulated Steel Motor Drive Chain + 12T Copper Pinion: ALL at y = -0.618!
    R_GOLD_WHEEL = 0.056
    R_CYAN_WHEEL = 0.048
    Y_CYAN_RAIL = 0.394
    Y_CYAN_WHEEL = 0.394
    Y_GOLD_RAIL = 0.508
    Y_GOLD_WHEEL = 0.508
    Y_MAIN_CHAIN = 0.452
    Y_MOTOR_CHAIN = -0.618

    esc_root = bpy.data.objects.new("Escalator_Root", None)
    scene.collection.objects.link(esc_root)

    def _offset_closed_loop_inward(pts_xz: list[tuple[float, float]], offset_m: float) -> list[tuple[float, float]]:
        """Offset a clockwise XZ wheel-axle loop inward by `offset_m` so wheels roll ON TOP OF the rail (ZERO axle skewering!)."""
        n = len(pts_xz)
        out_pts = []
        for i in range(n):
            p0 = pts_xz[(i - 2) % n]
            p2 = pts_xz[(i + 2) % n]
            tx = p2[0] - p0[0]
            tz = p2[1] - p0[1]
            tl = max(1e-6, math.hypot(tx, tz))
            # Clockwise loop: inward normal is (+tz/tl, -tx/tl) -> points -Z on top climb/landing & +Z on return!
            nx, nz = tz / tl, -tx / tl
            out_pts.append((pts_xz[i][0] + nx * offset_m, pts_xz[i][1] + nz * offset_m))
        return out_pts

    N_RAIL = 480
    gold_axle_pts = []
    cyan_axle_pts = []
    for i in range(N_RAIL):
        smp = spec.sample_gold((i / N_RAIL) * spec.L_TOTAL)
        gold_axle_pts.append((smp["x"], smp["z"]))
        cyan_axle_pts.append((smp["cx"], smp["cz"]))
    # Real escalator enclosed C-channel tracks: BOTH inner & outer retaining guide rails trap every wheel on the climb AND upside-down return!
    RAIL_HALF_H = 0.014
    gold_pts = _offset_closed_loop_inward(gold_axle_pts, R_GOLD_WHEEL + RAIL_HALF_H)
    gold_outer_pts = _offset_closed_loop_inward(gold_axle_pts, -(R_GOLD_WHEEL + RAIL_HALF_H))
    cyan_pts = _offset_closed_loop_inward(cyan_axle_pts, R_CYAN_WHEEL + RAIL_HALF_H)
    cyan_outer_pts = _offset_closed_loop_inward(cyan_axle_pts, -(R_CYAN_WHEEL + RAIL_HALF_H))
    gold_rails = []
    cyan_rails = []
    for sgn in (-1, 1):
        gr = _create_swept_ribbon_mesh(f"GoldRail_{sgn}", gold_pts, sgn * Y_GOLD_RAIL, 0.015, RAIL_HALF_H, mats["gold_rail"], closed=True)
        gr_out = _create_swept_ribbon_mesh(f"GoldRailOuter_{sgn}", gold_outer_pts, sgn * Y_GOLD_RAIL, 0.015, RAIL_HALF_H * 0.85, mats["gold_rail"], closed=True)
        cr = _create_swept_ribbon_mesh(f"CyanRail_{sgn}", cyan_pts, sgn * Y_CYAN_RAIL, 0.015, RAIL_HALF_H, mats["cyan_rail"], closed=True)
        cr_out = _create_swept_ribbon_mesh(f"CyanRailOuter_{sgn}", cyan_outer_pts, sgn * Y_CYAN_RAIL, 0.015, RAIL_HALF_H * 0.85, mats["cyan_rail"], closed=True)
        for obj in (gr, gr_out):
            obj.parent = esc_root
            gold_rails.append(obj)
        for obj in (cr, cr_out):
            obj.parent = esc_root
            cyan_rails.append(obj)

    rigid_axle_pts = []
    for i in range(220):
        rsmp = rigid_spec.sample((i / 220.0) * rigid_spec.L_TOTAL)
        rigid_axle_pts.append((rsmp["x"], rsmp["z"]))
    rigid_rail_pts = _offset_closed_loop_inward(rigid_axle_pts, R_GOLD_WHEEL + RAIL_HALF_H)
    rigid_outer_pts = _offset_closed_loop_inward(rigid_axle_pts, -(R_GOLD_WHEEL + RAIL_HALF_H))
    rigid_rails = []
    for sgn in (-1, 1):
        rr = _create_swept_ribbon_mesh(f"RigidRail_{sgn}", rigid_rail_pts, sgn * Y_GOLD_RAIL, 0.015, RAIL_HALF_H, mats["gold_rail"], closed=True)
        rr_out = _create_swept_ribbon_mesh(f"RigidRailOuter_{sgn}", rigid_outer_pts, sgn * Y_GOLD_RAIL, 0.015, RAIL_HALF_H * 0.85, mats["gold_rail"], closed=True)
        for robj in (rr, rr_out):
            robj.parent = esc_root
            robj.hide_viewport = True
            robj.hide_render = True
            rigid_rails.append(robj)

    rigid_pit = bpy.data.objects.new("RigidPitHousing_Root", None)
    rigid_pit.parent = esc_root
    scene.collection.objects.link(rigid_pit)
    _create_box("RigidPitBottom", (1.18, 1.24, 0.08), (rigid_spec.TOP_SP_CX + 0.14, 0.0, spec.H_FLOOR - 1.18), mats["pit_dark"], rigid_pit)
    _create_box("RigidPitBackWall", (0.10, 1.32, 1.12), (rigid_spec.X_LANDING_EDGE + 0.06, 0.0, spec.H_FLOOR - 0.58), mats["dark_steel"], rigid_pit)
    _create_box("RigidPitSideBack", (1.20, 0.06, 1.10), (rigid_spec.TOP_SP_CX + 0.14, 0.64, spec.H_FLOOR - 0.59), mats["dark_steel"], rigid_pit)

    # Flush bottom entry deck plate & full REALISTIC ARCHITECTURAL STEEL WARREN TRUSS + SUPPORT PIERS + RAIL BRACKETS!
    # Built on the rear side (`Y = +0.575`, plus under-return cross-ties) so viewers clearly see WHAT HOLDS THE STAIRS & RAILS UP
    # without ever blocking the front cutaway view of the Gold/Cyan rails & spoked wheels!
    for sgn in (-1, 1):
        _create_box(
            f"TrussBeam_{sgn}",
            (spec.L_SLOPE + 0.65, 0.042, 0.072),
            ((spec.X_SLOPE_START + spec.X_SLOPE_END) * 0.5, sgn * 0.558, (spec.Z_SLOPE_START + spec.Z_SLOPE_END) * 0.5 - 0.88),
            mats["truss_steel"],
            esc_root,
            rot_y=-spec.THETA,
        )
    # 1) Rear Upper & Lower Steel Chord Beams (slope + top horizontal landing!)
    # Placed at Y = +0.542 (cleanly IN FRONT OF rear SkirtProfile_1 at +0.594 and cleanly BEHIND rear Gold Rail at +0.508!)
    _y_tr = 0.542
    _create_box(
        "TrussBeam_RearUpperSlope",
        (spec.L_SLOPE + 0.55, 0.044, 0.092),
        ((spec.X_SLOPE_START + spec.X_SLOPE_END) * 0.5, _y_tr, (spec.Z_SLOPE_START + spec.Z_SLOPE_END) * 0.5 + 0.06),
        mats["truss_girder"],
        esc_root,
        rot_y=-spec.THETA,
    )
    _create_box(
        "TrussBeam_RearLowerSlope",
        (spec.L_SLOPE + 0.65, 0.044, 0.092),
        ((spec.X_SLOPE_START + spec.X_SLOPE_END) * 0.5, _y_tr, (spec.Z_SLOPE_START + spec.Z_SLOPE_END) * 0.5 - 0.86),
        mats["truss_girder"],
        esc_root,
        rot_y=-spec.THETA,
    )
    _top_tr_x0 = spec.X_TOP_START - 0.25
    # Extend the REAL welded escalator steel truss cleanly all the way across the upper machine-room bay (under the electric motor!)
    # Real Otis/Kone escalators are self-supporting steel bridge trusses resting ONLY on the 1F floor pit & 2F mezzanine slab — NO 4-legged tables on the 1F floor!
    _top_tr_x1 = spec.TOP_SP_CX + 1.98
    _top_tr_len = _top_tr_x1 - _top_tr_x0
    _top_tr_cx = (_top_tr_x0 + _top_tr_x1) * 0.5
    _create_box("TrussBeam_RearUpperTop", (_top_tr_len, 0.052, 0.095), (_top_tr_cx, _y_tr, spec.Z_TOP + 0.06), mats["truss_girder"], esc_root)
    _create_box("TrussBeam_RearLowerTop", (_top_tr_len + 0.16, 0.052, 0.095), (_top_tr_cx - 0.04, _y_tr, spec.Z_TOP - 0.90), mats["truss_girder"], esc_root)
    # Matching front lower truss chord under the top machine-room bay so the electric motor sits inside a real structural steel truss box!
    _create_box("TrussBeam_FrontLowerTop", (_top_tr_len - 0.10, 0.050, 0.088), (_top_tr_cx + 0.05, -0.558, spec.Z_TOP - 0.90), mats["truss_girder"], esc_root)

    # 2) Realistic Industrial Steel Warren-Truss Web Struts + Vertical Posts + Gusset Plates + Rail-Mounting Brackets + Cross-Ties!
    def _truss_z_up(wx: float) -> float:
        if wx <= spec.X_SLOPE_START:
            return spec.Z_BOT + 0.06
        if wx >= spec.X_TOP_START:
            return spec.Z_TOP + 0.06
        u_tx = (wx - spec.X_SLOPE_START) / max(1e-5, spec.X_TOP_START - spec.X_SLOPE_START)
        return lerp(spec.Z_SLOPE_START + 0.06, spec.Z_TOP + 0.06, u_tx)

    _tr_xs = [lerp(spec.X_SLOPE_START + 0.10, _top_tr_x1 - 0.08, k / 12.0) for k in range(13)]
    for k_t, tx in enumerate(_tr_xs):
        zu = _truss_z_up(tx)
        zl = zu - 0.96
        # Vertical rear web post + bolted steel gusset plates at chord joints
        _create_box(f"TrussBeam_Post_{k_t}", (0.060, 0.044, 0.96), (tx, _y_tr, (zu + zl) * 0.5), mats["truss_girder"], esc_root)
        _create_box(f"TrussBeam_GussetTop_{k_t}", (0.13, 0.054, 0.12), (tx, _y_tr, zu - 0.04), mats["dark_steel"], esc_root)
        _create_box(f"TrussBeam_GussetBot_{k_t}", (0.13, 0.054, 0.12), (tx, _y_tr, zl + 0.04), mats["dark_steel"], esc_root)
        # Horizontal under-return cross-tie spanning from rear truss (`Y=+0.54`) forward to front truss chord (`Y=-0.56`)
        _create_box(f"TrussBeam_CrossTie_{k_t}", (0.058, 1.14, 0.056), (tx, -0.01, zl), mats["truss_girder"], esc_root)
        if tx <= spec.TOP_SP_CX + 0.30:
            # Keep rear rail brackets cleanly behind InnerSkirt_1 (Y=+0.480) so nothing pokes into Beat 2 step gap!
            _create_box(f"TrussBeam_RearRailBrk_{k_t}", (0.054, 0.055, 0.044), (tx, 0.515, zu - 0.12), mats["truss_girder"], esc_root)
            _create_box(f"TrussBeam_LowRailBrk_{k_t}", (0.054, 0.055, 0.044), (tx, 0.515, zl + 0.12), mats["truss_girder"], esc_root)
        if k_t < len(_tr_xs) - 1:
            tx2 = _tr_xs[k_t + 1]
            zu2 = _truss_z_up(tx2)
            zl2 = zu2 - 0.96
            p_a = (tx, zl) if (k_t % 2 == 0) else (tx, zu)
            p_b = (tx2, zu2) if (k_t % 2 == 0) else (tx2, zl2)
            dx_d, dz_d = p_b[0] - p_a[0], p_b[1] - p_a[1]
            d_len = math.hypot(dx_d, dz_d)
            d_ang = math.atan2(dz_d, dx_d)
            _create_box(
                f"TrussBeam_Diag_{k_t}",
                (d_len, 0.038, 0.056),
                ((p_a[0] + p_b[0]) * 0.5, _y_tr, (p_a[1] + p_b[1]) * 0.5),
                mats["truss_girder"],
                esc_root,
                rot_y=-d_ang,
            )

    # 3) REAL-WORLD 2F MEZZANINE STRUCTURAL BEARING SEAT: Heavy dark-steel architectural bearing I-beam & cantilevered support bracket
    #    anchored into the 2F mezzanine structural deck at `X = _top_tr_x1` (real escalators rest directly on the 2F floor slab ledge — zero awkward 1F floor scaffolding!)
    _seat_z = spec.Z_TOP - 0.98
    _create_box("TrussMezzBearingSeat", (0.48, 1.38, 0.14), (_top_tr_x1 + 0.10, 0.0, _seat_z), mats["dark_steel"], esc_root)
    _create_box("TrussMezzBearingBracket", (0.68, 1.24, 0.18), (_top_tr_x1 + 0.34, 0.0, _seat_z + 0.48), mats["truss_steel"], esc_root)
    # Single realistic structural steel mid-span hanger/column ONLY at the 2F mezzanine transition lip (aligned cleanly with real mall architecture)
    _col_x = spec.X_TOP_START + 0.12
    _col_h = max(0.30, _seat_z - 0.03)
    _create_box("TrussMezzSupportBeam", (0.20, 1.32, 0.14), (_col_x, 0.0, _seat_z), mats["dark_steel"], esc_root)
    _create_cyl_z = None
    for _cy in (0.56,):
        _create_box(f"TrussMezzRearCol", (0.18, 0.18, _col_h), (_col_x, _cy, _col_h * 0.5), mats["dark_steel"], esc_root)
        _create_box(f"TrussMezzRearColBase", (0.34, 0.34, 0.04), (_col_x, _cy, 0.02), mats["truss_steel"], esc_root)

    _create_box("EscBotDeckPlate", (0.64, 1.18, 0.026), (spec.X0 - 0.34, 0.0, -0.011), mats["brushed_steel"], esc_root)

    # ---------------- 3. PRECISION MESHING TOP MACHINE ROOM (18T GOLD + 24T BULL GEAR + 12T MOTOR PINION!) ----------------
    MAIN_ROLLER_R = spec.CHAIN_PITCH * 0.165   # Sleek chain profile tucked cleanly behind outer Gold Wheel so wheel-to-step connections stay 100% unobstructed!
    MAIN_SP_THICK = 0.016

    BULL_TEETH, MOT_TEETH = 24, 12
    MOT_CHAIN_PITCH = 0.068
    MOT_ROLLER_R = MOT_CHAIN_PITCH * 0.265     # 0.0180m roller radius
    MOT_SP_THICK = 0.016
    BULL_R = (BULL_TEETH * MOT_CHAIN_PITCH) / (2.0 * math.pi)  # 0.2597m
    MOT_R = (MOT_TEETH * MOT_CHAIN_PITCH) / (2.0 * math.pi)    # 0.1299m

    # Solve exact center distance so motor drive chain has EXACT EVEN integer link count & 0.0mm tooth phase drift!
    mot_loop = TwoSprocketChainLoop(
        x1=spec.TOP_SP_CX,
        z1=spec.TOP_SP_CZ,
        r1=BULL_R,
        r2=MOT_R,
        pitch=MOT_CHAIN_PITCH,
        target_dist=1.22,
    )
    MOT_X = mot_loop.x2
    MOT_Z = mot_loop.z2

    # 18T Main Top Drive Shaft (valley0 at +pi/2 so rot_y = (td - s_top_sp0)/R_SP locks EVERY roller to 0.000mm!)
    main_shaft = bpy.data.objects.new("TopDriveShaft", None)
    main_shaft.location = Vector((spec.TOP_SP_CX, 0.0, spec.TOP_SP_CZ))
    main_shaft.parent = esc_root
    scene.collection.objects.link(main_shaft)
    _create_cyl_y("TopAxle", 0.044, 1.48, (0, -0.04, 0), mats["chrome"], main_shaft)
    for sgn in (-1, 1):
        sp = _create_precision_sprocket_mesh(
            f"TopSprocket_{sgn}", spec.SPROCKET_TEETH, spec.R_SP, MAIN_ROLLER_R, MAIN_SP_THICK, 0.052,
            mats["gold_rail"], spoked=True, valley0_angle=math.pi * 0.5,
        )
        sp.location = Vector((0.0, sgn * Y_MAIN_CHAIN, 0.0))
        sp.parent = main_shaft

    # 24T Chrome Bull Gear on its own phase-synced child node so Bull Gear valley 0 aligns EXACTLY to mot_loop.a_up!
    bull_hub = bpy.data.objects.new("BullGearHub", None)
    bull_hub.location = Vector((spec.TOP_SP_CX, Y_MOTOR_CHAIN, spec.TOP_SP_CZ))
    bull_hub.parent = esc_root
    scene.collection.objects.link(bull_hub)
    bull_gear = _create_precision_sprocket_mesh(
        "BullGear24T", BULL_TEETH, BULL_R, MOT_ROLLER_R, MOT_SP_THICK, 0.048,
        mats["chrome"], spoked=True, valley0_angle=mot_loop.a_up,
    )
    bull_gear.parent = bull_hub

    # Electric Motor + Lowered Bedplate + Clean Rear Bearing Pedestal (12cm clear beneath upside-down rolling steps!)
    BED_Z = spec.TOP_SP_CZ - spec.R_SP - 0.56
    motor_group = bpy.data.objects.new("ElectricMotor", None)
    motor_group.location = Vector((MOT_X, -0.18, MOT_Z))
    motor_group.parent = esc_root
    scene.collection.objects.link(motor_group)
    _create_cyl_y("MotorStator", 0.20, 0.48, (0, 0, 0), mats["motor_teal"], motor_group, segs=32)
    _create_cyl_y("MotorCopper", 0.165, 0.07, (0, -0.23, 0), mats["copper"], motor_group, segs=28)
    # Cooling fins along motor housing for crisp industrial anime detail!
    for fk in range(8):
        fa = (fk / 8.0) * 2.0 * math.pi
        _create_box(f"MotorFin_{fk}", (0.022, 0.42, 0.032), (math.cos(fa) * 0.205, 0.0, math.sin(fa) * 0.205), mats["dark_steel"], motor_group, rot_y=-fa)
    mot_ped_h = max(0.12, (MOT_Z - 0.16) - (BED_Z + 0.03))
    _create_box("MotorFoot", (0.38, 0.46, mot_ped_h), (0.0, 0.0, -0.16 - mot_ped_h * 0.5), mats["dark_steel"], motor_group)
    # Integrated upper machine-room steel bedplate welded DIRECTLY onto the escalator steel truss lower chords (NO freestanding 4-legged table on the 1F floor!)
    _create_box("MachineBedPlate", (1.92, 1.18, 0.075), (-0.46, 0.18, (spec.Z_TOP - 0.90) - MOT_Z), mats["dark_steel"], motor_group)
    # Bolted steel motor mounting cradle & vibration isolator pads resting cleanly on MachineBedPlate
    _cradle_z0 = (spec.Z_TOP - 0.90) + 0.038
    _cradle_h = max(0.10, (MOT_Z - 0.16) - _cradle_z0)
    _create_box("MotorCradleBase", (0.48, 0.54, _cradle_h), (0.0, 0.0, (_cradle_z0 + _cradle_h * 0.5) - MOT_Z), mats["truss_girder"], motor_group)
    ped_h = max(0.20, (spec.TOP_SP_CZ - 0.04) - (BED_Z + 0.03))
    _create_box("ShaftPedestal_Back", (0.18, 0.12, ped_h), (spec.TOP_SP_CX - MOT_X, 0.66 + 0.18, (BED_Z + 0.03 + ped_h * 0.5) - MOT_Z), mats["dark_steel"], motor_group)
    _create_cyl_y("ShaftBearing_Back", 0.085, 0.14, (spec.TOP_SP_CX - MOT_X, 0.66 + 0.18, spec.TOP_SP_CZ - MOT_Z), mats["truss_steel"], motor_group, segs=24)

    # 12T Copper Motor Pinion (valley0 at mot_loop.a_up -> phase-locked to every motor chain roller!)
    motor_shaft = bpy.data.objects.new("MotorDriveShaft", None)
    motor_shaft.location = Vector((MOT_X, Y_MOTOR_CHAIN, MOT_Z))
    motor_shaft.parent = esc_root
    scene.collection.objects.link(motor_shaft)
    _create_cyl_y("MotorAxle", 0.032, 0.46, (0, 0.20, 0), mats["chrome"], motor_shaft)
    mpin = _create_precision_sprocket_mesh(
        "MotorPinion12T", MOT_TEETH, MOT_R, MOT_ROLLER_R, MOT_SP_THICK, 0.034,
        mats["copper"], spoked=False, valley0_angle=mot_loop.a_up,
    )
    mpin.parent = motor_shaft

    # REAL ARTICULATED MOTOR ROLLER CHAIN (alternating figure-8 inner/outer steel plates + rollers + pins around 24T & 12T cogs!)
    mot_in_mesh, mot_out_mesh = _make_figure8_roller_link_meshes(
        "MotorRollerLink", MOT_CHAIN_PITCH, MOT_ROLLER_R, MOT_SP_THICK, mats["drive_chain"], mats["chain_roller"]
    )
    mot_chain_root = bpy.data.objects.new("MotorRollerChain_Root", None)
    mot_chain_root.parent = esc_root
    scene.collection.objects.link(mot_chain_root)
    mot_chain_links = []
    for i in range(mot_loop.n_links):
        ml = bpy.data.objects.new(f"MotChainLink_{i:03d}", mot_out_mesh if (i % 2 == 1) else mot_in_mesh)
        ml.parent = mot_chain_root
        scene.collection.objects.link(ml)
        mot_chain_links.append(ml)

    # Rigid-Stair Prototype Sprockets (Beats 2-3, phase-locked to rigid_spec.a_up!)
    rigid_top_shaft = bpy.data.objects.new("RigidTopShaft", None)
    rigid_top_shaft.location = Vector((rigid_spec.TOP_SP_CX, 0.0, rigid_spec.TOP_SP_CZ))
    rigid_top_shaft.parent = esc_root
    scene.collection.objects.link(rigid_top_shaft)
    _create_cyl_y("RigidTopAxle", 0.044, 1.24, (0, 0, 0), mats["chrome"], rigid_top_shaft)
    for sgn in (-1, 1):
        rsp = _create_precision_sprocket_mesh(
            f"RigidTopSprocket_{sgn}", spec.SPROCKET_TEETH, spec.R_SP, MAIN_ROLLER_R, MAIN_SP_THICK, 0.05,
            mats["gold_rail"], spoked=True, valley0_angle=rigid_spec.a_up,
        )
        rsp.location = Vector((0.0, sgn * Y_MAIN_CHAIN, 0.0))
        rsp.parent = rigid_top_shaft

    rigid_bot_shaft = bpy.data.objects.new("RigidBotShaft", None)
    rigid_bot_shaft.location = Vector((rigid_spec.BOT_SP_CX, 0.0, rigid_spec.BOT_SP_CZ))
    rigid_bot_shaft.parent = esc_root
    scene.collection.objects.link(rigid_bot_shaft)
    _create_cyl_y("RigidBotAxle", 0.036, 1.18, (0, 0, 0), mats["chrome"], rigid_bot_shaft)
    for sgn in (-1, 1):
        rbsp = _create_precision_sprocket_mesh(
            f"RigidBotSprocket_{sgn}", spec.SPROCKET_TEETH, spec.R_SP, MAIN_ROLLER_R, MAIN_SP_THICK, 0.042,
            mats["gold_rail"], spoked=True, valley0_angle=rigid_spec.a_dn,
        )
        rbsp.location = Vector((0.0, sgn * Y_MAIN_CHAIN, 0.0))
        rbsp.parent = rigid_bot_shaft

    # Bottom Tension 18T Sprocket (valley0 at -pi/2 -> phase-locked to s_bot_sp0!)
    bot_shaft = bpy.data.objects.new("BotTensionShaft", None)
    bot_shaft.location = Vector((spec.BOT_SP_CX, 0.0, spec.BOT_SP_CZ))
    bot_shaft.parent = esc_root
    scene.collection.objects.link(bot_shaft)
    _create_cyl_y("BotAxle", 0.036, 1.22, (0, 0, 0), mats["chrome"], bot_shaft)
    for sgn in (-1, 1):
        sp = _create_precision_sprocket_mesh(
            f"BotSprocket_{sgn}", spec.SPROCKET_TEETH, spec.R_SP, MAIN_ROLLER_R, MAIN_SP_THICK, 0.042,
            mats["gold_rail"], spoked=True, valley0_angle=-math.pi * 0.5,
        )
        sp.location = Vector((0.0, sgn * Y_MAIN_CHAIN, 0.0))
        sp.parent = bot_shaft

    # ---------------- 4. INSTANCED GROOVED STEPS + TRUE ARTICULATED GOLD ROLLER CHAINS ----------------
    HERO_STEP_IDX = 14
    step_tpl = _build_step_template_meshes(mats, y_axle_off=spec.Y_AXLE_OFF, wheel_sep=spec.WHEEL_SEP, tread_cx=spec.TREAD_CX)
    g_wheel_mesh = _make_wheel_mesh("GoldWheelMesh", R_GOLD_WHEEL, 0.024, mats["gold_wheel_bright"], spoke_mat=mats["dark_steel"])
    c_wheel_mesh = _make_wheel_mesh("CyanWheelMesh", R_CYAN_WHEEL, 0.024, mats["cyan_wheel_bright"], spoke_mat=mats["dark_steel"])

    steps = []
    for i in range(spec.N_STEPS):
        is_hero = (i == HERO_STEP_IDX)
        st_root = bpy.data.objects.new(f"Step_{i:02d}", None)
        st_root.parent = esc_root
        scene.collection.objects.link(st_root)

        body = bpy.data.objects.new(f"StepBody_{i:02d}", step_tpl["body_hero" if is_hero else "body_std"])
        body.parent = st_root
        scene.collection.objects.link(body)

        cleats = bpy.data.objects.new(f"StepCleats_{i:02d}", step_tpl["cleats_hero" if is_hero else "cleats_std"])
        cleats.parent = st_root
        scene.collection.objects.link(cleats)

        smooth = bpy.data.objects.new(f"StepSmooth_{i:02d}", step_tpl["smooth_cover"])
        smooth.parent = st_root
        smooth.hide_viewport = True
        smooth.hide_render = True
        scene.collection.objects.link(smooth)

        ytrim = bpy.data.objects.new(f"StepYellow_{i:02d}", step_tpl["yellow_trim"])
        ytrim.parent = st_root
        scene.collection.objects.link(ytrim)

        gws = []
        cws = []
        for sgn in (-1, 1):
            gw = bpy.data.objects.new(f"GW_{i:02d}_{sgn}", g_wheel_mesh)
            gw.location = Vector((0.0, sgn * Y_GOLD_WHEEL, 0.0))
            gw.parent = st_root
            scene.collection.objects.link(gw)
            gws.append(gw)

            cw = bpy.data.objects.new(f"CW_{i:02d}_{sgn}", c_wheel_mesh)
            cw.location = Vector((spec.WHEEL_SEP, sgn * Y_CYAN_WHEEL, 0.0))
            cw.parent = st_root
            scene.collection.objects.link(cw)
            cws.append(cw)

        steps.append({"root": st_root, "base_objs": [st_root, body, ytrim, *gws], "cleats": cleats, "smooth": smooth, "gws": gws, "cws": cws})

    # Twin Articulated Gold Roller Step Chains centered EXACTLY on `y = ±Y_MAIN_CHAIN` (0.0mm lateral offset from 18T sprockets!)
    N_CHAIN = spec.N_STEPS * spec.LINKS_PER_STEP
    main_in_mesh, main_out_mesh = _make_figure8_roller_link_meshes(
        "MainGoldRollerLink", spec.CHAIN_PITCH, MAIN_ROLLER_R, MAIN_SP_THICK, mats["chain_plate"], mats["chain_roller"]
    )
    chain_links_f = []
    chain_links_b = []
    for i in range(N_CHAIN):
        lm = main_out_mesh if (i % 2 == 1) else main_in_mesh
        lf = bpy.data.objects.new(f"ChainF_{i:03d}", lm)
        lb = bpy.data.objects.new(f"ChainB_{i:03d}", lm)
        lf.location.y = -Y_MAIN_CHAIN
        lb.location.y = +Y_MAIN_CHAIN
        lf.parent = esc_root
        lb.parent = esc_root
        scene.collection.objects.link(lf)
        scene.collection.objects.link(lb)
        chain_links_f.append(lf)
        chain_links_b.append(lb)

    # Interlocking 17-Tooth Stainless Steel Comb Plate & Open Pinch Gap
    comb_root = bpy.data.objects.new("CombPlate_Root", None)
    comb_root.parent = esc_root
    scene.collection.objects.link(comb_root)
    Y_FULL = step_tpl["y_full"]
    _create_box("CombYellow", (0.036, Y_FULL + 0.04, 0.015), (spec.X_COMB + 0.038, 0.0, spec.H_FLOOR - 0.0075), mats["safety_yellow"], comb_root)
    _create_box("CombBase", (0.284, Y_FULL + 0.04, 0.015), (spec.X_COMB + 0.198, 0.0, spec.H_FLOOR - 0.0075), mats["brushed_steel"], comb_root)
    CLEAT_COUNT = step_tpl["cleat_count"]
    CLEAT_STEP_Y = step_tpl["cleat_step_y"]
    Y_START = step_tpl["y_start"]
    for i in range(CLEAT_COUNT + 1):
        yg = Y_START + (i - 0.5) * CLEAT_STEP_Y
        _create_box(f"CombTooth_{i:02d}", (0.14, 0.021, 0.011), (spec.X_COMB - 0.045, yg, spec.H_FLOOR - 0.016), mats["chrome"], comb_root, rot_y=-0.145)

    gap_root = bpy.data.objects.new("OpenGapHazard_Root", None)
    gap_root.parent = esc_root
    scene.collection.objects.link(gap_root)
    _create_box("GapWarnLip", (0.032, Y_FULL + 0.04, 0.010), (spec.X_COMB + 0.516, 0.0, spec.H_FLOOR - 0.005), mats["safety_yellow"], gap_root)
    _create_box("GapEdge", (0.088, Y_FULL + 0.04, 0.010), (spec.X_COMB + 0.576, 0.0, spec.H_FLOOR - 0.005), mats["dark_steel"], gap_root)
    _create_box("GapDeepPitBack", (1.15, Y_FULL + 0.10, 0.04), (spec.X_COMB + 0.58, 0.0, spec.H_FLOOR - 0.88), mats["pit_dark"], gap_root)
    _create_box("GapPitBackShadow", (0.04, Y_FULL + 0.08, 0.72), (spec.X_COMB + 1.02, 0.0, spec.H_FLOOR - 0.42), mats["pit_dark"], gap_root)

    # ---------------- 5. FULL-DEPTH ARCHITECTURAL TRUSS ENCLOSURE & C1 GLASS BALUSTRADES (ZERO BEAT 4 FLOOR CLIPPING!) ----------------
    bal_back = bpy.data.objects.new("BalustradeBack", None)
    bal_back.parent = esc_root
    scene.collection.objects.link(bal_back)
    bal_front = bpy.data.objects.new("BalustradeFront", None)
    bal_front.parent = esc_root
    scene.collection.objects.link(bal_front)

    H_RAIL = 0.94
    prof_tread: list[tuple[float, float]] = []
    n_prof = 80
    for i in range(n_prof + 1):
        u = i / n_prof
        # Terminate GlassProfile / HandrailC1 / GlassBaseTrim cleanly flush with comb plate (X_COMB + 0.01)
        # so the dark-gray rail NEVER overshoots past the escalator into the 2F walkway!
        s_samp = lerp(0.0, spec.s4 + (spec.X_COMB + 0.01 - spec.X_TOP_START), u)
        smp = spec.sample_gold(s_samp)
        prof_tread.append((smp["x"], smp["z"] + spec.Y_AXLE_OFF))

    rail_pts = [(x, z + H_RAIL) for (x, z) in prof_tread]
    glass_top = [(x, z + H_RAIL - 0.03) for (x, z) in prof_tread]
    glass_bot = [(x, z + 0.10) for (x, z) in prof_tread]
    # Full-depth architectural truss enclosure covering 100% of wheels, chains, bull gear, & return steps down to Z = 0.000!
    # Above the 2F floor (Z = spec.H_FLOOR = 2.750), stop SkirtProfile / TrussClad FLUSH at X_COMB + 0.01 (4.575)
    # so ZERO pointless barrier curb protrudes onto the 2nd floor; drop cleanly below Z = 2.730 past X_COMB!
    _end_x, _end_z = prof_tread[-1]
    _full_x1 = spec.TOP_SP_CX + 1.35
    _cap_z = spec.H_FLOOR - 0.020
    skirt_top = [(x, z + 0.14) for (x, z) in prof_tread]
    skirt_bot = [(x, max(0.0, z - 1.32)) for (x, z) in prof_tread]
    clad_top = [(x, z + 0.08) for (x, z) in prof_tread]
    clad_bot = [(x, max(0.0, z - 1.30)) for (x, z) in prof_tread]
    if _full_x1 > _end_x:
        # Flush 90-degree vertical step-down right at X_COMB + 0.01 below the 2F floor slab
        skirt_top.append((_end_x, _cap_z))
        skirt_bot.append((_end_x, max(0.0, _end_z - 1.32)))
        clad_top.append((_end_x, _cap_z))
        clad_bot.append((_end_x, max(0.0, _end_z - 1.30)))
        for k in range(2, 9):
            _xk = lerp(_end_x, _full_x1, (k - 1) / 7.0)
            skirt_top.append((_xk, _cap_z))
            skirt_bot.append((_xk, max(0.0, _end_z - 1.32)))
            clad_top.append((_xk, _cap_z))
            clad_bot.append((_xk, max(0.0, _end_z - 1.30)))
    # Inner brushed-steel skirt guard right along ±0.482 closes the gap between steps (±0.46) & Gold/Cyan wheels (±0.508)
    # so ZERO round gold wheel protrusions peek out of either escalator wall before the cutaway!
    inner_top = [(x, z + 0.14) for (x, z) in prof_tread]
    inner_bot = [(x, max(0.0, z - 0.18)) for (x, z) in prof_tread]

    for sgn, parent_g in ((1, bal_back), (-1, bal_front)):
        _sk_y = sgn * 0.656  # cleanly outside Y_MOTOR_CHAIN (±0.618) & GoldWheel (±0.530)!
        sk_p = _create_profile_panel_mesh(f"SkirtProfile_{sgn}", skirt_top, skirt_bot, _sk_y, 0.048, mats["truss_steel"])
        sk_p.parent = parent_g
        cl_p = _create_profile_panel_mesh(f"TrussClad_{sgn}", clad_top, clad_bot, sgn * 0.684, 0.014, mats["truss_panel"])
        cl_p.parent = parent_g
        in_p = _create_profile_panel_mesh(f"InnerSkirt_{sgn}", inner_top, inner_bot, sgn * 0.480, 0.022, mats["truss_steel"])
        in_p.parent = parent_g
        gl_p = _create_profile_panel_mesh(f"GlassProfile_{sgn}", glass_top, glass_bot, sgn * 0.582, 0.022, mats["glass"])
        gl_p.parent = parent_g
        # Cleanly inset glass base trim resting ON TOP of skirt_top (ZERO coplanar side-face overlap with SkirtProfile/TrussClad!)
        trim_pts = [(x, z + 0.152) for (x, z) in prof_tread]
        tr_p = _create_swept_ribbon_mesh(f"GlassBaseTrim_{sgn}", trim_pts, sgn * 0.582, 0.017, 0.016, mats["brushed_steel"], closed=False)
        tr_p.parent = parent_g
        hr_p = _create_swept_ribbon_mesh(f"HandrailC1_{sgn}", rail_pts, sgn * 0.582, 0.042, 0.026, mats["handrail_black"], closed=False)
        hr_p.parent = parent_g

    # Sloped stainless-steel underside soffit panel cleanly recessed inside side panels (±0.578 -> width 1.14, ZERO coplanar overlap!)
    soffit_root = bpy.data.objects.new("TrussSoffit_Root", None)
    soffit_root.parent = esc_root
    scene.collection.objects.link(soffit_root)
    sof_x0 = spec.X_SLOPE_START + 1.48
    sof_x1 = spec.X_COMB + 0.14
    sof_z0 = 0.0
    sof_z1 = spec.H_FLOOR - 1.14
    sof_len = math.hypot(sof_x1 - sof_x0, sof_z1 - sof_z0)
    sof_ang = math.atan2(sof_z1 - sof_z0, sof_x1 - sof_x0)
    _create_box(
        "TrussUnderSoffit",
        (sof_len, 1.14, 0.055),
        ((sof_x0 + sof_x1) * 0.5, 0.0, (sof_z0 + sof_z1) * 0.5),
        mats["truss_panel"],
        soffit_root,
        rot_y=-sof_ang,
    )
    # Flush brushed-steel floor perimeter curb sealing the tiny gap between enclosed escalator truss (±0.58) & pit edge (±0.66)!
    curb_x0 = spec.X0 - 0.56
    curb_x1 = spec.X_SLOPE_START + 1.85
    for sgn in (-1, 1):
        _create_box(
            f"TrussFloorCurb_{sgn}",
            (curb_x1 - curb_x0, 0.14, 0.016),
            ((curb_x0 + curb_x1) * 0.5, sgn * 0.62, 0.008),
            mats["brushed_steel"],
            soffit_root,
        )

    # ---------------- 6. 3D CARTOON SLAPSTICK FX ----------------
    star_mat = make_pbr_material("DizzyStarGold", (0.99, 0.84, 0.12), roughness=0.2, metallic=0.4, emission_color=(0.98, 0.74, 0.05), emission_strength=1.35)
    star_mesh = bpy.data.meshes.new("DizzyStar5PtMesh")
    sbm = bmesh.new()
    vf_c = sbm.verts.new((0.0, -0.016, 0.0))
    vb_c = sbm.verts.new((0.0, 0.016, 0.0))
    ring_v = []
    for k in range(10):
        a = (k / 10.0) * 2.0 * math.pi + math.pi * 0.5
        r = 0.082 if k % 2 == 0 else 0.036
        ring_v.append(sbm.verts.new((math.cos(a) * r, 0.0, math.sin(a) * r)))
    for k in range(10):
        nk = (k + 1) % 10
        sbm.faces.new((vf_c, ring_v[k], ring_v[nk]))
        sbm.faces.new((vb_c, ring_v[nk], ring_v[k]))
    bmesh.ops.recalc_face_normals(sbm, faces=sbm.faces)
    sbm.to_mesh(star_mesh)
    sbm.free()
    star_mesh.materials.append(star_mat)

    dizzy_root = bpy.data.objects.new("DizzyStars_FX", None)
    scene.collection.objects.link(dizzy_root)
    dizzy_stars = []
    for i in range(3):
        st = bpy.data.objects.new(f"DizzyStar_{i}", star_mesh)
        st.parent = dizzy_root
        scene.collection.objects.link(st)
        dizzy_stars.append(st)

    dust_mat = bpy.data.materials.new("DustPuffMat")
    dust_mat.use_nodes = True
    if hasattr(dust_mat, "surface_render_method"):
        dust_mat.surface_render_method = "BLENDED"
    d_bsdf = dust_mat.node_tree.nodes.get("Principled BSDF")
    d_bsdf.inputs["Base Color"].default_value = (0.98, 0.97, 0.95, 1.0)
    d_bsdf.inputs["Roughness"].default_value = 0.96
    d_bsdf.inputs["Alpha"].default_value = 0.20
    dust_root = bpy.data.objects.new("DustCloud_FX", None)
    scene.collection.objects.link(dust_root)
    dust_puffs = []
    for i in range(7):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.085, location=(0, 0, 0))
        pf = bpy.context.active_object
        pf.name = f"DustPuff_{i}"
        pf.data.materials.append(dust_mat)
        pf.parent = dust_root
        dust_puffs.append(pf)

    def set_group_visible(root_obj: bpy.types.Object, visible: bool):
        hide = not visible
        if root_obj.hide_viewport != hide:
            root_obj.hide_viewport = hide
        if root_obj.hide_render != hide:
            root_obj.hide_render = hide
        for ch in root_obj.children_recursive:
            if ch.hide_viewport != hide:
                ch.hide_viewport = hide
            if ch.hide_render != hide:
                ch.hide_render = hide

    def _set_obj_hidden(obj: bpy.types.Object, hide: bool):
        if obj.hide_viewport != hide:
            obj.hide_viewport = hide
        if obj.hide_render != hide:
            obj.hide_render = hide

    def update_mechanics(travel_dist: float, rigid_stair_bug: bool = False, smooth_tread: bool = False, tuck_under_hatch: bool = False, explode_gold: float = 0.0):
        # Exact phase-locked angular rotation for ALL 6 sprockets so EVERY roller seats dead-center in a tooth valley!
        sp_ang_top = (travel_dist - spec.s_top_sp0) / spec.R_SP
        sp_ang_bot = (travel_dist - spec.s_bot_sp0) / spec.R_SP
        main_shaft.rotation_euler = (0.0, sp_ang_top, 0.0)
        bot_shaft.rotation_euler = (0.0, sp_ang_bot, 0.0)

        # Bull Gear & Motor Pinion & Articulated Motor Drive Chain (exact 0.0mm tooth phase synchronization!)
        td_mot = sp_ang_top * BULL_R
        bull_hub.rotation_euler = (0.0, td_mot / BULL_R, 0.0)
        motor_shaft.rotation_euler = (0.0, (td_mot - mot_loop.s_m_arc0) / MOT_R, 0.0)

        rigid_top_shaft.rotation_euler = (0.0, (travel_dist - rigid_spec.s_top0) / rigid_spec.R_SP, 0.0)
        rigid_bot_shaft.rotation_euler = (0.0, (travel_dist - rigid_spec.s_bot0) / rigid_spec.R_SP, 0.0)

        for gr in gold_rails:
            _set_obj_hidden(gr, rigid_stair_bug)
            if gr.name.endswith("_-1"):
                gr.location = Vector((0.0, -0.46 * explode_gold, 0.40 * explode_gold))
        for cr in cyan_rails:
            _set_obj_hidden(cr, rigid_stair_bug)
        for rr in rigid_rails:
            _set_obj_hidden(rr, not rigid_stair_bug)

        set_group_visible(main_shaft, not rigid_stair_bug)
        set_group_visible(bull_hub, not rigid_stair_bug)
        set_group_visible(bot_shaft, not rigid_stair_bug)
        set_group_visible(motor_group, not rigid_stair_bug)
        set_group_visible(motor_shaft, not rigid_stair_bug)
        set_group_visible(mot_chain_root, not rigid_stair_bug)
        set_group_visible(rigid_top_shaft, rigid_stair_bug)
        set_group_visible(rigid_bot_shaft, rigid_stair_bug)
        set_group_visible(rigid_pit, rigid_stair_bug)

        # Update articulated motor roller chain links (each link spans cleanly from roller i -> roller i+1!)
        if not rigid_stair_bug:
            for i, ml in enumerate(mot_chain_links):
                s0 = i * MOT_CHAIN_PITCH + td_mot
                s1 = (i + 1) * MOT_CHAIN_PITCH + td_mot
                x0, z0, _, _ = mot_loop.sample(s0)
                x1, z1, _, _ = mot_loop.sample(s1)
                ang_m = -math.atan2(z1 - z0, x1 - x0)
                ml.location = Vector((x0, Y_MOTOR_CHAIN, z0))
                ml.rotation_euler = (0.0, ang_m, 0.0)

        hero_smp = None
        if rigid_stair_bug:
            n_rig = rigid_spec.N_STEPS
            for i, st in enumerate(steps):
                active = i < n_rig
                for bo in st["base_objs"]:
                    _set_obj_hidden(bo, not active)
                _set_obj_hidden(st["cleats"], not active)
                _set_obj_hidden(st["smooth"], True)
                for cw in st["cws"]:
                    _set_obj_hidden(cw, True)
                if not active:
                    continue
                smp = rigid_spec.sample(i * rigid_spec.STEP_PITCH + travel_dist)
                st["root"].location = Vector((smp["x"], 0.0, smp["z"]))
                st["root"].rotation_euler = (0.0, -smp["phi"], 0.0)
                w_ang_g = travel_dist / R_GOLD_WHEEL
                for gw in st["gws"]:
                    gw.rotation_euler = (0.0, w_ang_g, 0.0)

            n_rig_chain = n_rig * rigid_spec.LINKS_PER_STEP
            for i in range(N_CHAIN):
                active = i < n_rig_chain
                _set_obj_hidden(chain_links_f[i], not active)
                _set_obj_hidden(chain_links_b[i], not active)
                if not active:
                    continue
                s0 = i * rigid_spec.CHAIN_PITCH + travel_dist
                s1 = (i + 1) * rigid_spec.CHAIN_PITCH + travel_dist
                p0 = rigid_spec.sample(s0)
                p1 = rigid_spec.sample(s1)
                ang = -math.atan2(p1["z"] - p0["z"], p1["x"] - p0["x"])
                chain_links_f[i].location = Vector((p0["x"], -Y_MAIN_CHAIN - 0.46 * explode_gold, p0["z"] + 0.40 * explode_gold))
                chain_links_f[i].rotation_euler = (0.0, ang, 0.0)
                chain_links_b[i].location = Vector((p0["x"], +Y_MAIN_CHAIN, p0["z"]))
                chain_links_b[i].rotation_euler = (0.0, ang, 0.0)
            return None

        # MODERN DUAL-TRACK ESCALATOR (Beats 4-8)
        for i, st in enumerate(steps):
            for bo in st["base_objs"]:
                _set_obj_hidden(bo, False)
            _set_obj_hidden(st["cleats"], smooth_tread)
            _set_obj_hidden(st["smooth"], not smooth_tread)
            for cw in st["cws"]:
                _set_obj_hidden(cw, False)
            s_step = i * spec.STEP_PITCH + travel_dist
            smp = spec.sample_gold(s_step)
            phi = -smp["phi"]
            st["root"].location = Vector((smp["x"], 0.0, smp["z"]))
            st["root"].rotation_euler = (0.0, phi, 0.0)
            w_ang_g = travel_dist / R_GOLD_WHEEL
            w_ang_c = travel_dist / R_CYAN_WHEEL
            for gw in st["gws"]:
                gw.rotation_euler = (0.0, w_ang_g, 0.0)
            for cw in st["cws"]:
                cw.rotation_euler = (0.0, w_ang_c, 0.0)
            if i == HERO_STEP_IDX:
                hero_smp = smp

        # Update articulated figure-8 Gold roller chain links: EVERY link connects exact roller[i] -> roller[i+1]!
        for i in range(N_CHAIN):
            _set_obj_hidden(chain_links_f[i], False)
            _set_obj_hidden(chain_links_b[i], False)
            s0 = i * spec.CHAIN_PITCH + travel_dist
            s1 = (i + 1) * spec.CHAIN_PITCH + travel_dist
            p0 = spec.sample_gold(s0)
            p1 = spec.sample_gold(s1)
            ang = -math.atan2(p1["z"] - p0["z"], p1["x"] - p0["x"])
            chain_links_f[i].location = Vector((p0["x"], -Y_MAIN_CHAIN - 0.46 * explode_gold, p0["z"] + 0.40 * explode_gold))
            chain_links_f[i].rotation_euler = (0.0, ang, 0.0)
            chain_links_b[i].location = Vector((p0["x"], +Y_MAIN_CHAIN, p0["z"]))
            chain_links_b[i].rotation_euler = (0.0, ang, 0.0)

        return hero_smp

    return {
        "spec": spec,
        "rigid_spec": rigid_spec,
        "mats": mats,
        "belt_root": belt_root,
        "belt_surface": belt_surface,
        "belt_mapping_node": belt_mapping_node,
        "belt_rollers": belt_rollers,
        "belt_start_x": belt_start_x,
        "belt_end_x": belt_end_x,
        "belt_ang": belt_ang,
        "belt_top_z": belt_top_z,
        "esc_root": esc_root,
        "steps": steps,
        "HERO_STEP_IDX": HERO_STEP_IDX,
        "comb_root": comb_root,
        "gap_root": gap_root,
        "bal_front": bal_front,
        "bal_back": bal_back,
        "soffit_root": soffit_root,
        "dizzy_root": dizzy_root,
        "dizzy_stars": dizzy_stars,
        "dust_root": dust_root,
        "dust_puffs": dust_puffs,
        "set_group_visible": set_group_visible,
        "update_mechanics": update_mechanics,
    }
