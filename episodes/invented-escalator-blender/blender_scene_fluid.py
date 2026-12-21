"""Episode 2 FLUID EDITION (Blender 4.5 LTS): How Escalators Fold Solid Steel Stairs Flat.

Dedicated alternate edition (`how-escalators-fold-solid-stairs-flat_fluid_1080x1920.mp4`) engineered around
the 12 Principles of Professional Animation:
  - Hierarchical SO(3) critically-damped follow-through springs, look-ahead eye/head-lead turns, living
    breathing & soft-knee contrapposto weight shifts, head-angular-velocity hair whip, auto-blinks on ALL
    10 cast members, and BEZIER AUTO_CLAMPED F-curves (`fluid_pass=True, living_motion=True`).
  - Zero `pingpong` backwards-time reversals & zero frozen deleted-leg mannequin stances anywhere.
  - Native Japanese `.vrma` anime mocap (`Relax`, `LookAround`, `Thinking`, `Surprised`, `Clapping`,
    `Goodbye`, `Sleepy`, `peace_sign`, `Jump`) blended smoothly with full continuous 120fps CMU falls
    (`banana_peel_slip.bvh` from raw 2.25s, `trip_fall_forward.bvh` from raw 2.35s).
  - Crystal-clear, NON-PAUSING, pulled-back continuous architectural crane tour across Beats 4 -> 6C
    (ZERO `scale=0.00` freezes, ZERO disorienting hyper-zoom macro cuts — always clear spatial context!).
  - Hilarious Beat 7A bare-toe pinch & left-foot agony hop: RIGHT bare big toe wedges under steel lip ->
    0.22s shock-freeze + 3D glowing pulsing red cartoon pain-throb starburst on her pinched RIGHT toe ->
    comedic tug-of-war leaning back -> explosive spring pop-free -> clutching her raised, throbbing RIGHT
    shin/foot with BOTH hands while hopping frantically in panic circles EXCLUSIVELY on her HEALTHY LEFT FOOT!
  - Exact approved 10-character roster (Hu Tao + barefoot, Belle, Furina, Yoimiya, Burnice, Amber, Ellen,
    March 7th, Anby, Silver Wolf — ALL dressed without capes or coat tails, NO Ukinami Yuzuha).
"""
import math
import re
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

from blender_studio.character_rig import CharacterRig
from blender_studio.config import ASSETS_DIR, BUILD_DIR
from blender_studio.mocap_library import (
    build_true_root_boarding_trajectory,
    load_catalog_clip,
)
from blender_studio.mocap_retarget import (
    PoseSample,
    aim_character_look_and_point,
    apply_additive_arm_rotations,
    bake_composed_character,
    blend_poses,
    layer_upper_body,
    load_retargeted_clip,
)
from blender_studio.scene_setup import create_studio_camera, iter_action_fcurves, setup_sunlit_world

EP_DIR = Path(__file__).resolve().parent
if str(EP_DIR) not in sys.path:
    sys.path.insert(0, str(EP_DIR))

from escalator_mech import build_escalator_and_belt, clamp, integrate_monotonic_time, lerp, smoothstep
from mall_environment import build_mall_atrium


CMU_DIR = ASSETS_DIR / "animations" / "cmu"
VRM_DIR = ASSETS_DIR / "animations" / "bvh"
VRMA_DIR = ASSETS_DIR / "animations" / "vrma"

SCENE_CUT_SECS = [
    29.340,   # B1 -> B2
    44.280,   # B2 -> B3
    65.980,   # B3 -> B4
    82.480,   # B4 -> B5A (continuous crane glide — no hard camera cut!)
    89.020,   # B5A -> B5B (continuous crane glide)
    94.020,   # B5B -> B5C (continuous crane glide)
    99.760,   # B5C -> B6A (continuous crane glide)
    107.620,  # B6A -> B6B (continuous crane glide)
    119.420,  # B6B -> B6C (continuous crane glide)
    125.000,  # B6C -> B7A
    139.700,  # B7A -> B7B
    155.700,  # B7B -> B8
]

BEAT_IDS = [
    "B1", "B2", "B3", "B4", "B5A", "B5B", "B5C", "B6A", "B6B", "B6C", "B7A", "B7B", "B8",
]


def _norm_tok(s: str) -> str:
    return re.sub(r"[^a-z0-9']+", "", s.lower())


def _find_phrase_sec(
    timeline: dict | None,
    phrase: str,
    default: float,
    search_from: float = 0.0,
    strict: bool = False,
) -> float:
    words = (timeline or {}).get("words") or []
    target = [_norm_tok(t) for t in phrase.split() if _norm_tok(t)]
    if not words or not target:
        return float(default)
    n = len(target)
    norm_w = [_norm_tok(str(w.get("text", ""))) for w in words]
    for i in range(len(words) - n + 1):
        if float(words[i].get("start", 0.0)) < search_from - 0.05:
            continue
        if norm_w[i : i + n] == target:
            return float(words[i]["start"])
    print(f"[blender_scene_fluid] WARNING: phrase anchor '{phrase}' (after {search_from:.2f}s) not found; using fallback {default:.2f}s", flush=True)
    if strict:
        raise ValueError(f"Required phrase anchor '{phrase}' not found after {search_from:.2f}s")
    return float(default)


def _compute_scene_cuts(timeline: dict | None) -> list[float]:
    if not timeline or not timeline.get("beats"):
        return list(SCENE_CUT_SECS)
    bmap = {b["id"]: float(b["start"]) for b in timeline.get("beats", []) if "id" in b and "start" in b}
    t_b2 = bmap.get("rigid_chain", SCENE_CUT_SECS[0])
    t_b3 = bmap.get("landing_trip", SCENE_CUT_SECS[1])
    t_b4 = bmap.get("dual_track_intro", SCENE_CUT_SECS[2])
    t_b5a = bmap.get("two_wheels", SCENE_CUT_SECS[3])
    t_b6a = bmap.get("rail_converge", SCENE_CUT_SECS[6])
    t_b7a = bmap.get("comb_hazard", SCENE_CUT_SECS[9])
    t_b8 = bmap.get("finale", SCENE_CUT_SECS[11])

    t_b5b = _find_phrase_sec(timeline, "cranked nonstop", lerp(t_b5a, t_b6a, 0.34), search_from=t_b5a + 1.5)
    t_b5c = _find_phrase_sec(timeline, "farther back", lerp(t_b5b, t_b6a, 0.50), search_from=t_b5b + 1.5)
    t_b6b = _find_phrase_sec(timeline, "at the top", lerp(t_b6a, t_b7a, 0.28), search_from=t_b6a + 1.5)
    t_b6c = _find_phrase_sec(timeline, "past the landing", lerp(t_b6b, t_b7a, 0.68), search_from=t_b6b + 2.0)
    t_b7b = _find_phrase_sec(timeline, "by 1921", lerp(t_b7a, t_b8, 0.48), search_from=t_b7a + 4.0)

    cuts = [t_b2, t_b3, t_b4, t_b5a, t_b5b, t_b5c, t_b6a, t_b6b, t_b6c, t_b7a, t_b7b, t_b8]
    for i in range(1, len(cuts)):
        cuts[i] = max(cuts[i], cuts[i - 1] + 0.50)
    return [round(c, 3) for c in cuts]


def get_beats(timeline: dict | None = None, fps: int = 30) -> dict[str, tuple[float, float]]:
    dur = float((timeline or {}).get("duration") or 170.0)
    cuts = _compute_scene_cuts(timeline)
    edges = [0.0] + cuts + [dur]
    return {bid: (float(edges[i]), float(edges[i + 1])) for i, bid in enumerate(BEAT_IDS)}


def _intersect_ranges(
    render_ranges: list[tuple[int, int]] | None,
    vis_ranges: list[tuple[int, int]],
) -> list[tuple[int, int]]:
    if render_ranges is None:
        return vis_ranges
    out: list[tuple[int, int]] = []
    for a0, a1 in render_ranges:
        for b0, b1 in vis_ranges:
            lo, hi = max(a0, b0), min(a1, b1)
            if lo <= hi:
                out.append((lo, hi))
    return out


V_ESC = 0.62
V_BELT = 0.25
WALK_CASUAL_SPEED_MPS = 1.38
WALK_JAUNTY_SPEED_MPS = 0.64
GRAVITY = 9.81


def _f(sec: float, fps: int) -> int:
    return max(1, int(round(sec * fps)) + 1)


def _shortest_angle_diff(from_deg: float, to_deg: float) -> float:
    """Return signed shortest angular delta in [-180, +180] degrees."""
    return ((to_deg - from_deg + 180.0) % 360.0) - 180.0


def _natural_turn_state(
    t: float,
    t_start: float,
    start_yaw: float,
    target_yaw: float,
    turn_dur: float = 0.68,
    head_lead: float = 0.14,
) -> tuple[float, float, float, float]:
    """Smooth shortest-arc head-lead + foot-stepped turn state (NEVER robotic spin-in-place!).

    Returns `(yaw_deg, w_head_look, w_step_blend, step_phase_sec)`:
      - `w_head_look`: head/eyes whip toward the event FIRST starting at `t_start`
      - `yaw_deg`: body/hips follow `head_lead` seconds later along the SHORTEST angular arc
      - `w_step_blend`: bell-curve weight to blend real optical-mocap foot-stepping while turning
      - `step_phase_sec`: foot-step phase proportional to degrees turned (~1 crisp pivot step per 65 deg)
    """
    d_yaw = _shortest_angle_diff(start_yaw, target_yaw)
    w_look = smoothstep(t_start, t_start + head_lead + 0.22, t)
    t_b0 = t_start + head_lead
    t_b1 = t_b0 + max(0.32, turn_dur)
    u_b = clamp((t - t_b0) / max(0.10, t_b1 - t_b0), 0.0, 1.0)
    w_b = smoothstep(0.0, 1.0, u_b)
    yaw_cur = start_yaw + d_yaw * w_b
    mag = clamp((abs(d_yaw) - 18.0) / 68.0, 0.0, 1.0)
    w_step = math.sin(u_b * math.pi) * 0.72 * mag if (0.0 < u_b < 1.0) else 0.0
    step_phase = (abs(d_yaw) / 90.0) * 0.58 * w_b
    return yaw_cur, w_look, w_step, step_phase


def _set_bone_local_rotations(pose, rig: CharacterRig, local_deg_map: dict[str, tuple[float, float, float]]) -> None:
    """Directly set exact bone-local XYZ Euler rotations (degrees) on `pose.rotations` for millimeter-accurate IK-solved grips."""
    for jn, (rx, ry, rz) in local_deg_map.items():
        pb = rig.find_bone(jn)
        if pb is not None:
            pose.rotations[pb.name] = Euler((math.radians(rx), math.radians(ry), math.radians(rz)), "XYZ").to_quaternion().normalized()


def _clamp_slip_extremes(pose, rig: CharacterRig, max_hip_back_deg: float = 76.0, max_leg_fwd_deg: float = 68.0) -> None:
    """Keep banana_peel_slip's lively arm flailing & torso twist while eliminating 180-deg splits & upside-down neck rolls."""
    pb_hip = rig.find_bone("腰", "下半身")
    if pb_hip and pb_hip.name in pose.rotations:
        e = pose.rotations[pb_hip.name].to_euler("XYZ")
        # Positive or negative X tilts backward depending on rig; banana_peel_slip rolls X down to -150 deg!
        min_x = -math.radians(max_hip_back_deg)
        if e.x < min_x:
            e.x = min_x
        pose.rotations[pb_hip.name] = e.to_quaternion().normalized()
    for jn, leg_lim in (("左足", max_leg_fwd_deg), ("右足", max_leg_fwd_deg * 0.85)):
        pb_l = rig.find_bone(jn)
        if pb_l and pb_l.name in pose.rotations:
            e = pose.rotations[pb_l.name].to_euler("XYZ")
            e.x = max(-math.radians(leg_lim), min(math.radians(18.0), e.x))
            e.z = max(-math.radians(24.0), min(math.radians(24.0), e.z))
            pose.rotations[pb_l.name] = e.to_quaternion().normalized()
    for jn in ("左ひざ", "右ひざ"):
        pb_k = rig.find_bone(jn)
        if pb_k and pb_k.name in pose.rotations:
            e = pose.rotations[pb_k.name].to_euler("XYZ")
            e.x = max(math.radians(22.0), min(math.radians(92.0), e.x))
            pose.rotations[pb_k.name] = e.to_quaternion().normalized()


def _set_root_visible_keyframe(rig: CharacterRig, visible: bool, frame: int) -> None:
    for obj in (rig.mesh, rig.armature, rig.root):
        obj.hide_viewport = not visible
        obj.hide_render = not visible
        obj.keyframe_insert(data_path="hide_viewport", frame=frame)
        obj.keyframe_insert(data_path="hide_render", frame=frame)
        ad = getattr(obj, "animation_data", None)
        if ad and ad.action:
            for fc in iter_action_fcurves(ad.action):
                if fc.data_path in ("hide_viewport", "hide_render"):
                    for kp in fc.keyframe_points:
                        kp.interpolation = "CONSTANT"
                    fc.update()


def _build_ramp_slide_physics(
    x_start: float,
    x_belt_edge: float,
    x_stop: float,
    t_start: float,
    belt_ang: float,
    vx0: float = -0.55,
    mu_belt: float = 0.14,
) -> dict:
    sin_a = math.sin(belt_ang)
    cos_a = math.cos(belt_ang)
    a_slope = GRAVITY * max(0.08, sin_a - mu_belt * cos_a)
    ax_ramp = -a_slope * cos_a

    dt = 0.002
    x = x_start
    vx = vx0
    t = 0.0
    xs: list[float] = [x]
    bounces: list[float] = [0.0]

    while x > x_belt_edge and t < 4.0:
        vx += ax_ramp * dt
        x += vx * dt
        t += dt
        xs.append(x)
        bounces.append(0.0)
    t_exit = t
    vx_exit = min(-0.85, vx)

    d_floor = max(0.25, x - x_stop)
    ax_floor = (vx_exit * vx_exit) / (2.0 * d_floor)
    vz_bounce = 0.36
    t_bounce = 0.0
    while vx < -1e-4 and t < 6.0:
        vx = min(0.0, vx + ax_floor * dt)
        x = max(x_stop, x + vx * dt)
        t += dt
        t_bounce += dt
        bz = max(0.0, vz_bounce * t_bounce - 0.5 * GRAVITY * t_bounce * t_bounce)
        xs.append(x)
        bounces.append(bz)

    t_rest = t_start + t

    def sample(t_world: float) -> tuple[float, float]:
        local = max(0.0, t_world - t_start)
        idx_f = local / dt
        idx = int(idx_f)
        if idx >= len(xs) - 1:
            return (xs[-1], 0.0)
        frac = idx_f - idx
        return (
            xs[idx] * (1.0 - frac) + xs[idx + 1] * frac,
            bounces[idx] * (1.0 - frac) + bounces[idx + 1] * frac,
        )

    return {"sample": sample, "t_exit": t_start + t_exit, "t_rest": t_rest, "mu_floor": ax_floor / GRAVITY}


def _make_emissive_mat(name: str, rgba: tuple[float, float, float, float], strength: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = rgba
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def _build_toe_pain_fx(scene: bpy.types.Scene) -> dict:
    """Build 3D glowing anime cartoon pain-throb FX (pulsing crimson core, shock rings & starburst rays)."""
    root = bpy.data.objects.new("ToePainFX_Root", None)
    scene.collection.objects.link(root)

    mat_red = _make_emissive_mat("ToePainRed", (1.0, 0.09, 0.03, 1.0), 7.5)
    mat_gold = _make_emissive_mat("ToePainGold", (1.0, 0.72, 0.08, 1.0), 6.5)

    # 1) Glowing scarlet throb core
    me_core = bpy.data.meshes.new("ToePainCore")
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.044)
    bm.to_mesh(me_core)
    bm.free()
    core = bpy.data.objects.new("ToePainCore", me_core)
    core.data.materials.append(mat_red)
    core.parent = root
    scene.collection.objects.link(core)

    # 2) Two expanding cartoon shockwave rings
    rings: list[bpy.types.Object] = []
    for r_idx, r_mat in enumerate((mat_red, mat_gold)):
        me_r = bpy.data.meshes.new(f"ToePainRing_{r_idx}")
        bm = bmesh.new()
        n_maj, n_min = 24, 10
        R, r = 0.085, 0.0085
        verts_grid = []
        for i in range(n_maj):
            th = (i / n_maj) * 2.0 * math.pi
            ring_v = []
            for j in range(n_min):
                ph = (j / n_min) * 2.0 * math.pi
                rr = R + r * math.cos(ph)
                vx = rr * math.cos(th)
                vy = r * math.sin(ph)
                vz = rr * math.sin(th)
                ring_v.append(bm.verts.new((vx, vy, vz)))
            verts_grid.append(ring_v)
        for i in range(n_maj):
            ni = (i + 1) % n_maj
            for j in range(n_min):
                nj = (j + 1) % n_min
                bm.faces.new((verts_grid[i][j], verts_grid[ni][j], verts_grid[ni][nj], verts_grid[i][nj]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me_r)
        bm.free()
        obj_r = bpy.data.objects.new(f"ToePainRing_{r_idx}", me_r)
        obj_r.data.materials.append(r_mat)
        obj_r.parent = root
        scene.collection.objects.link(obj_r)
        rings.append(obj_r)

    # 3) 6 spiky manga pain-starburst rays radiating around the pinched/clutched right big toe
    spikes: list[bpy.types.Object] = []
    for s_idx in range(6):
        me_s = bpy.data.meshes.new(f"ToePainSpike_{s_idx}")
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=4, radius1=0.015, radius2=0.001, depth=0.115)
        bmesh.ops.translate(bm, vec=Vector((0.0, 0.0, 0.095)), verts=bm.verts)
        bm.to_mesh(me_s)
        bm.free()
        obj_s = bpy.data.objects.new(f"ToePainSpike_{s_idx}", me_s)
        obj_s.data.materials.append(mat_gold if s_idx % 2 == 0 else mat_red)
        obj_s.parent = root
        scene.collection.objects.link(obj_s)
        spikes.append(obj_s)

    return {"root": root, "core": core, "rings": rings, "spikes": spikes}


def _keyframe_camera_shots(
    cam: bpy.types.Object,
    tgt: bpy.types.Object,
    shots: list[list[tuple]],
    fps: int,
    impact_shakes: list[tuple[float, float]] | None = None,
    rig_obj: bpy.types.Object | None = None,
) -> None:
    """Keyframe multi-shot anime/cinema camera choreography with HARD 1-frame CONSTANT cuts, Dutch roll, dynamic bokeh f-stop & damped impact shakes."""
    mover = rig_obj or cam
    all_keys: list[tuple[int, tuple, tuple, float, float | None, float | None, bool]] = []
    for s_idx, shot in enumerate(shots):
        is_last_shot = s_idx == len(shots) - 1
        next_shot_f0 = _f(shots[s_idx + 1][0][0], fps) if not is_last_shot else None
        for k_idx, wp in enumerate(shot):
            sec, loc, look, lens = wp[0], wp[1], wp[2], wp[3]
            roll_deg = float(wp[4]) if len(wp) >= 5 and wp[4] is not None else None
            fstop_v = float(wp[5]) if len(wp) >= 6 and wp[5] is not None else None
            fr = _f(sec, fps)
            is_shot_end = (k_idx == len(shot) - 1) and (not is_last_shot)
            if next_shot_f0 is not None:
                if is_shot_end:
                    fr = next_shot_f0 - 1
                else:
                    fr = min(fr, next_shot_f0 - 2)
            all_keys.append((fr, loc, look, lens, roll_deg, fstop_v, is_shot_end))

    for fr, loc, look, lens, roll_deg, fstop_v, _ in all_keys:
        mover.location = Vector(loc)
        mover.keyframe_insert(data_path="location", frame=fr)
        tgt.location = Vector(look)
        tgt.keyframe_insert(data_path="location", frame=fr)
        cam.data.lens = lens
        cam.data.keyframe_insert(data_path="lens", frame=fr)
        if rig_obj is not None and roll_deg is not None:
            cam.rotation_euler = (0.0, 0.0, math.radians(roll_deg))
            cam.keyframe_insert(data_path="rotation_euler", frame=fr)
        if fstop_v is not None:
            cam.data.dof.aperture_fstop = fstop_v
            cam.data.keyframe_insert(data_path="dof.aperture_fstop", frame=fr)

    cut_end_frames = {fr for fr, _, _, _, _, _, is_end in all_keys if is_end}
    for anim_obj in (mover, cam, tgt, cam.data):
        ad = getattr(anim_obj, "animation_data", None)
        if not (ad and ad.action):
            continue
        for fc in iter_action_fcurves(ad.action):
            for kp in fc.keyframe_points:
                kf = int(round(kp.co.x))
                if kf in cut_end_frames:
                    kp.interpolation = "CONSTANT"
                else:
                    kp.interpolation = "BEZIER"
                    kp.handle_left_type = "AUTO_CLAMPED"
                    kp.handle_right_type = "AUTO_CLAMPED"
            fc.update()

    if impact_shakes and mover.animation_data and mover.animation_data.action and tgt.animation_data and tgt.animation_data.action:
        cam_fcs = [next((fc for fc in iter_action_fcurves(mover.animation_data.action) if fc.data_path == "location" and fc.array_index == i), None) for i in range(3)]
        tgt_fcs = [next((fc for fc in iter_action_fcurves(tgt.animation_data.action) if fc.data_path == "location" and fc.array_index == i), None) for i in range(3)]
        if all(cam_fcs) and all(tgt_fcs):
            for t_hit, amp in impact_shakes:
                f0 = _f(t_hit, fps)
                step = max(1, int(round(fps / 24.0)))
                offsets = [
                    (-step, 0.0, 0.0),
                    (0, amp * 0.55, -amp),
                    (step, -amp * 0.45, amp * 0.62),
                    (2 * step, amp * 0.22, -amp * 0.30),
                    (3 * step, -amp * 0.08, amp * 0.12),
                    (4 * step, 0.0, 0.0),
                ]
                sampled = []
                for df, dx, dz in offsets:
                    fr_s = f0 + df
                    if fr_s in cut_end_frames or (fr_s + 1) in cut_end_frames or (fr_s - 1) in cut_end_frames:
                        continue
                    c_base = Vector((cam_fcs[0].evaluate(fr_s), cam_fcs[1].evaluate(fr_s), cam_fcs[2].evaluate(fr_s)))
                    t_base = Vector((tgt_fcs[0].evaluate(fr_s), tgt_fcs[1].evaluate(fr_s), tgt_fcs[2].evaluate(fr_s)))
                    sampled.append((fr_s, c_base + Vector((dx, 0.0, dz)), t_base + Vector((dx * 0.65, 0.0, dz * 0.75))))
                for fr_s, c_pos, t_pos in sampled:
                    mover.location = c_pos
                    mover.keyframe_insert(data_path="location", frame=fr_s)
                    tgt.location = t_pos
                    tgt.keyframe_insert(data_path="location", frame=fr_s)
            for anim_obj in (mover, tgt):
                for fc in iter_action_fcurves(anim_obj.animation_data.action):
                    for kp in fc.keyframe_points:
                        kf = int(round(kp.co.x))
                        if kf in cut_end_frames:
                            kp.interpolation = "CONSTANT"
                        else:
                            kp.interpolation = "BEZIER"
                            kp.handle_left_type = "AUTO_CLAMPED"
                            kp.handle_right_type = "AUTO_CLAMPED"
                    fc.update()


def build_scene(
    scene: bpy.types.Scene,
    timeline: dict,
    fps: int = 30,
    mode: str = "final",
    render_ranges: list[tuple[int, int]] | None = None,
) -> dict:
    """Build the complete Blender 4.5 LTS Episode 2 FLUID Edition (12 Principles + Continuous Dual-Track Tour!)."""
    duration = float(timeline.get("duration") or 170.0)
    cuts = _compute_scene_cuts(timeline)
    t_b2, t_b3, t_b4, t_b5a, t_b5b, t_b5c, t_b6a, t_b6b, t_b6c, t_b7a, t_b7b, t_b8 = cuts
    # Only hard editorial cuts reset springs — Beats 4..6C form ONE silky continuous crane tour!
    hard_cuts = [t_b2, t_b4, t_b7a, t_b7b]

    build_dir = BUILD_DIR / "invented-escalator-blender-fluid"
    tex_dir = build_dir / "_textures"
    tex_dir.mkdir(parents=True, exist_ok=True)
    stale_callouts = build_dir / "_callouts.json"
    if stale_callouts.exists():
        stale_callouts.unlink()

    # 1. Theatrical Makoto Shinkai Sunlit Anime World & High-Contrast Studio Lighting
    setup_sunlit_world(scene, sun_elevation_deg=36.0, sun_azimuth_deg=34.0, sun_energy=4.0)

    atrium_lgt = bpy.data.lights.new("AtriumOverheadFill", type="AREA")
    atrium_lgt.energy = 68.0
    atrium_lgt.color = (1.0, 0.95, 0.88)
    atrium_lgt.size = 10.0
    atrium_obj = bpy.data.objects.new("AtriumOverheadFill", atrium_lgt)
    atrium_obj.location = Vector((0.8, -1.2, 6.2))
    scene.collection.objects.link(atrium_obj)

    # 2. Build Exact Parametric Escalator + Funny Mall Atrium + Cartoon Toe-Pain FX
    mech = build_escalator_and_belt(scene)
    spec = mech["spec"]
    rigid_spec = mech["rigid_spec"]
    mall = build_mall_atrium(scene, spec, tex_dir=tex_dir)
    toe_fx = _build_toe_pain_fx(scene)

    # 3. Compute Timeline Milestones & Active Frame Ranges BEFORE Loading PMX Rigs (fast lazy load on beat subsets!)
    clip_cache: dict = {}

    # Exact word-locked milestone timestamps from upgraded Fluid narration timeline.json!
    t_peel0 = _find_phrase_sec(timeline, "rip off the side", lerp(t_b4, t_b5a, 0.55), search_from=t_b4 + 0.8)
    t_peel1 = min(t_b5a - 0.12, t_peel0 + 1.05)

    # Beat 2 -> Beat 3 ONE continuous shot: Hu Tao rides up during "Except those steps are bolted rigid, so at the top they can't flatten out",
    # then trips RIGHT ON "dump you over a moving cliff" so only the tight 4.5s punchline plays after she hits the floor!
    T_B3_DUMP_PHRASE = _find_phrase_sec(timeline, "dump you", t_b3 + 4.0, search_from=t_b3)
    T_B3_IMPACT_PHRASE = _find_phrase_sec(timeline, "eating shit", t_b3 + 5.5, search_from=t_b3)
    T_B3_TRIP_START = clamp(T_B3_DUMP_PHRASE - 0.12, t_b3 + 2.5, t_b4 - 5.20)
    T_B3_IMPACT = T_B3_TRIP_START + 0.98
    T_B3_STEP_OFF = max(t_b2 + 4.0, T_B3_TRIP_START - 0.42)

    # Beat 7A — ONE SINGLE CONTINUOUS CAMERA SHOT & TIGHT NARRATION-DRIVEN CHOREOGRAPHY:
    #   Foot gets caught FIRST with loud unmistakable crunch/snap SFX -> THEN "right up until the floor edge catches your foot
    #   and tries to rip your big toe clean off" plays RIGHT OVER the face reaction, yank-free, hopping & fall (ZERO awkward dead air!)
    T_RIGHT_UP_UNTIL = _find_phrase_sec(timeline, "right up until", lerp(t_b7a, t_b7b, 0.56), search_from=t_b7a + 2.5)
    T_TOE_PINCH = clamp(T_RIGHT_UP_UNTIL - 0.82, t_b7a + 4.0, t_b7b - 5.30)
    T_FOOT_HOLD_END = T_TOE_PINCH + 0.80    # 0.80s HOLD on caught foot right on the crunch SFX (BEFORE "right up until"!)
    T_FACE_ARRIVE = T_FOOT_HOLD_END + 0.22  # Quick whip-tilt up to shocked face right as "right up until the floor edge" hits!
    T_FACE_END = T_FACE_ARRIVE + 0.58       # 0.58s scream & realization
    T_TOE_LURCH_END = T_FOOT_HOLD_END
    T_TOE_FREEZE_END = T_FACE_ARRIVE + 0.26
    T_TOE_POP = T_FACE_END + 0.42           # Yanks bare toe FREE right on "catches your foot"!
    T_TOE_TUG_END = T_TOE_POP
    T_HOP_LAND = T_TOE_POP
    T_HOP_STUMBLE_END = T_TOE_POP + 0.28    # Crisp stumble recovery into hops
    T_HOP_END = T_HOP_STUMBLE_END + 1.15    # 3 hops right during "and tries to rip your big toe"!
    T_B7A_SIT_HIT = T_HOP_END + 0.55        # Drops onto floor right on "clean off."!
    T_B7A_5D_RAW = T_B7A_SIT_HIT
    F_B7A_5D = _f(T_B7A_5D_RAW, fps)
    T_B7A_5D = (F_B7A_5D - 1) / float(fps)
    T_B7A_5D_CUT = T_B7A_5D
    T_HOP_COLLAPSE = T_B7A_SIT_HIT
    T_SIT_SETTLE = T_B7A_SIT_HIT
    hard_cuts = [t_b2, t_b4, t_b7a, t_b7b]

    t_slide_under = _find_phrase_sec(timeline, "slide under your sole", lerp(t_b7b, t_b8, 0.76), search_from=t_b7b + 4.0)
    T_COMB_GLIDE_START = min(t_slide_under - 1.30, t_b8 - 4.70)
    T_COMB_GLIDE_END = T_COMB_GLIDE_START + 1.85
    T_COMB_STRIDE_END = min(t_b8 - 1.30, T_COMB_GLIDE_END + 1.40)

    # Smooth, consistent showcase pace across Beats 4 -> 6C (ZERO jarring speed jumps, ZERO `scale=0.00` pauses!).
    # Beat 7A toe-pinch & Beat 7B comb-glide stay auto-solved below to millimeter-exact positions!
    slowmo_windows = [
        {"start": t_b2,    "end": T_B3_STEP_OFF + 0.60, "scale": 0.24, "ramp": 0.40},      # 0: Rigid stairs climb
        {"start": t_b4,    "end": t_b7a - 0.06,         "scale": 0.42, "ramp": 0.45},      # 1: Steady constant side-panel cutaway pace (Beats 4-6C!)
        {"start": t_b7a,   "end": t_b7b - 0.04,         "scale": 0.28, "ramp": 0.35},      # 2: Beat 7A bare-toe pinch (auto-tuned below!)
        {"start": t_b7b,   "end": t_b8 - 1.20,          "scale": 0.20, "ramp": 0.35},      # 3: Beat 7B comb glide (auto-tuned below!)
    ]

    def travel_at(t: float) -> float:
        return integrate_monotonic_time(t, slowmo_windows) * V_ESC

    def rigid_step_world_xz(step_idx: int, t: float) -> tuple[float, float, float, str]:
        td = travel_at(t)
        smp = rigid_spec.sample(step_idx * rigid_spec.STEP_PITCH + td)
        alpha = -smp["phi"]
        lx, lz = rigid_spec.TREAD_CX, rigid_spec.Y_AXLE_OFF
        wx = smp["x"] + lx * math.cos(alpha) + lz * math.sin(alpha)
        wz = smp["z"] - lx * math.sin(alpha) + lz * math.cos(alpha)
        return (wx, wz, alpha, smp["zone"])

    def modern_step_world_xz(step_idx: int, t: float) -> tuple[float, float, str]:
        td = travel_at(t)
        smp = spec.sample_gold(step_idx * spec.STEP_PITCH + td)
        alpha = -smp["phi"]
        lx, lz = spec.TREAD_CX, spec.Y_AXLE_OFF
        wx = smp["x"] + lx * math.cos(alpha) + lz * math.sin(alpha)
        wz = smp["z"] - lx * math.sin(alpha) + lz * math.cos(alpha)
        return (wx, wz, smp["zone"])

    def modern_step_surface_z_at(step_idx: int, t: float, wx: float) -> float:
        td = travel_at(t)
        smp = spec.sample_gold(step_idx * spec.STEP_PITCH + td)
        alpha = -smp["phi"]
        ca, sa = math.cos(alpha), math.sin(alpha)
        nx = smp["x"] + spec.Y_AXLE_OFF * sa
        nz = smp["z"] + spec.Y_AXLE_OFF * ca
        slope = -math.tan(alpha) if abs(alpha) < 1.2 else 0.0
        return nz + (wx - nx) * slope

    def find_rigid_step_at_x(target_x: float, t_ref: float) -> int:
        td = travel_at(t_ref)
        best_i, best_d = 0, 1e9
        for i in range(rigid_spec.N_STEPS):
            smp = rigid_spec.sample(i * rigid_spec.STEP_PITCH + td)
            if smp["zone"] in ("slope", "top_sp") and abs(smp["phi"]) < math.radians(6.0):
                d = abs((smp["x"] + rigid_spec.TREAD_CX) - target_x)
                if d < best_d:
                    best_d = d
                    best_i = i
        return best_i

    def find_modern_step_at_x(target_x: float, t_ref: float) -> int:
        td = travel_at(t_ref)
        best_i, best_d = 0, 1e9
        for i in range(spec.N_STEPS):
            smp = spec.sample_gold(i * spec.STEP_PITCH + td)
            if smp["zone"] in ("bot_flat", "bot_curve", "slope", "top_curve", "top_flat", "top_dive"):
                d = abs((smp["x"] + spec.TREAD_CX) - target_x)
                if d < best_d:
                    best_d = d
                    best_i = i
        return best_i

    # Beat 7A exact bare-toe pinch alignment:
    #   With LookAround.vrma flat barefoot span [-0.018..+0.180] and BF_ROOT_OFFSET_X=-0.080, BOTH feet sit centered inside
    #   ONE 39.6cm step tread! When TARGET_BF_MID_X = X_COMB + 0.365, root_x = X_COMB + 0.285 -> LEFT foot sits flat on step
    #   [X_COMB+0.267..X_COMB+0.465] safely before X_GAP_LIP (X_COMB+0.500), and her nudged RIGHT big toe touches X_GAP_LIP
    #   at +7mm with ZERO solid apron-slab clipping!
    X_GAP_LIP = spec.X_COMB + 0.50
    TARGET_BF_MID_X = spec.X_COMB + 0.365
    STEP_BAREFOOT = find_modern_step_at_x(TARGET_BF_MID_X, T_TOE_PINCH)
    b7a_win = slowmo_windows[2]
    for _ in range(18):
        cur_x = modern_step_world_xz(STEP_BAREFOOT, T_TOE_PINCH)[0]
        err_x = TARGET_BF_MID_X - cur_x
        if abs(err_x) < 1e-4:
            break
        b7a_win["scale"] = clamp(b7a_win["scale"] + err_x / max(0.2, V_ESC * (T_TOE_PINCH - b7a_win["start"])), 0.16, 0.36)

    # Beat 7B exact comb-plate approach alignment
    TARGET_COMB_X = spec.X_COMB - 0.28
    STEP_COMB = find_modern_step_at_x(TARGET_COMB_X, T_COMB_GLIDE_START)
    b7b_win = slowmo_windows[3]
    b7b_win["scale"] = 0.24
    for _ in range(18):
        cur_x = modern_step_world_xz(STEP_COMB, T_COMB_GLIDE_START)[0]
        err_x = TARGET_COMB_X - cur_x
        if abs(err_x) < 1e-4:
            break
        b7b_win["scale"] = clamp(b7b_win["scale"] + err_x / max(0.2, V_ESC * (T_COMB_GLIDE_START - b7b_win["start"])), 0.10, 0.34)

    # Align rigid step cleanly at the top crest (`X_COMB - 0.54`, z ≈ 2.84m, flat <3 deg!) so Hu Tao rides all the way to the top
    # and steps smoothly forward onto the jagged landing (ZERO 22cm stair-cliff jump, ZERO StepCleats clip, ZERO VZ spike!)
    STEP_RIGID_B23 = find_rigid_step_at_x(spec.X_COMB - 0.54, T_B3_STEP_OFF)
    b23_off_x, b23_off_z, _, _ = rigid_step_world_xz(STEP_RIGID_B23, T_B3_STEP_OFF)
    bf_pinch_mid_x, bf_pinch_mid_z, _ = modern_step_world_xz(STEP_BAREFOOT, T_TOE_PINCH)
    BF_ROOT_OFFSET_X = -0.080
    bf_pinch_rx = bf_pinch_mid_x + BF_ROOT_OFFSET_X
    comb_start_x, comb_start_z, _ = modern_step_world_xz(STEP_COMB, T_COMB_GLIDE_START)
    # Measured LookAround.vrma yaw=90 shoe X center = +0.104m -> shift root by -0.104m so BOTH loafers sit centered inside ONE step!
    HT_STEP_CENTER_DX = -0.104
    comb_start_x = comb_start_x + HT_STEP_CENTER_DX
    V_COMB_STEP = max(0.11, V_ESC * b7b_win["scale"])
    COMB_GLIDE_END_X = spec.X_COMB + 0.02
    T_COMB_GLIDE_END = min(t_b8 - 2.65, T_COMB_GLIDE_START + max(1.25, (COMB_GLIDE_END_X - comb_start_x) / V_COMB_STEP))
    T_COMB_STRIDE_END = min(t_b8 - 1.25, T_COMB_GLIDE_END + 1.35)

    total_f = max(1, int(math.ceil(duration * fps)))
    F_B2 = _f(t_b2, fps)
    F_B3 = _f(t_b3, fps)
    F_B4 = _f(t_b4, fps)
    F_PEEL_START = _f(t_peel0, fps)
    F_PEEL_OPEN = _f(t_peel0 + 0.35, fps)
    F_PEEL_END = _f(t_peel1, fps)
    F_B5A = _f(t_b5a, fps)
    F_B7A = _f(t_b7a, fps)
    F_B7B = _f(t_b7b, fps)
    F_B8 = _f(t_b8, fps)

    T_B2 = (F_B2 - 1) / float(fps) - 1e-4
    T_B3 = (F_B3 - 1) / float(fps) - 1e-4
    T_B4 = (F_B4 - 1) / float(fps) - 1e-4
    T_B7B = (F_B7B - 1) / float(fps) - 1e-4
    T_B8 = (F_B8 - 1) / float(fps) - 1e-4

    ht_ranges = _intersect_ranges(render_ranges, [(1, F_B4 - 1), (F_B7B, total_f)])
    bf_ranges = _intersect_ranges(render_ranges, [(max(1, F_B7A - 6), F_B7B - 1)])
    belle_ranges = _intersect_ranges(render_ranges, [(1, F_B2 - 1), (F_B7B, total_f)])
    # Keep Furina & March 7th alive across continuous Shot 2+3 (from F_B2 so ZERO pop-in at F_B3 and already settled BEFORE trip!)
    # Keep ALL Beat 4..6C background characters alive continuously until the hard cut at F_B7A, and ALL Beat 8 NPCs alive from F_B7B (ZERO pop-in at F_B8!)
    fur_ranges = _intersect_ranges(render_ranges, [(F_B2, F_B7A - 1), (F_B7B, total_f)])
    yoi_ranges = _intersect_ranges(render_ranges, [(F_B4, F_B7A - 1), (F_B7B, total_f)])
    burnice_ranges = _intersect_ranges(render_ranges, [(1, F_B2 - 1), (F_B7A, total_f)])
    amber_ranges = _intersect_ranges(render_ranges, [(1, F_B2 - 1), (F_B7A, total_f)])
    ellen_ranges = _intersect_ranges(render_ranges, [(F_B2, F_B4 - 1), (F_B7B, total_f)])
    march_ranges = _intersect_ranges(render_ranges, [(F_B2, F_B4 - 1), (F_B7B, total_f)])
    anby_ranges = _intersect_ranges(render_ranges, [(F_B4, F_B7A - 1), (F_B7B, total_f)])
    sw_ranges = _intersect_ranges(render_ranges, [(1, F_B2 - 1), (F_B4, F_B7A - 1), (F_B7B, total_f)])

    # ---------------- 4. LOAD OFFICIAL APPROVED 10-CHARACTER ROSTER + TIER-1 REAL OPTICAL MOCAP LIBRARIES ----------------
    # Tier-1 optical mocap (Bandai Namco Japanese actor BVHs, Mixamo FBX, native `.vrma`, VRM, CMU) + audited 1.0B HY-Motion stunts.
    # Beat 8 finale: ONLY Hu Tao dances (genuine Mixamo optical mocap `Macarena_Dance.fbx`); all 9 NPCs live normal mall lives!
    NO_CAPE_COAT = {"coattails": False, "cape": False}
    hu_tao = CharacterRig.load("hu_tao", name="HuTao", target_height=1.56, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False) if ht_ranges else None
    if hu_tao is not None:
        hu_tao.equip_high_heels(heel_height=0.076, initial_visible=True, add_outline=True)
    hu_tao_bf = CharacterRig.load("hu_tao_barefoot", name="HuTaoBarefoot", target_height=1.56, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False) if bf_ranges else None
    belle = CharacterRig.load("belle", name="Belle", target_height=1.58, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False) if belle_ranges else None
    furina = CharacterRig.load("furina", name="Furina", target_height=1.56, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False) if fur_ranges else None
    yoimiya = CharacterRig.load("yoimiya", name="Yoimiya", target_height=1.57, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False) if yoi_ranges else None
    burnice = CharacterRig.load("burnice", name="Burnice", target_height=1.58, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False) if burnice_ranges else None
    amber = CharacterRig.load("amber", name="Amber", target_height=1.58, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False) if amber_ranges else None
    ellen = CharacterRig.load("ellen", name="Ellen", target_height=1.58, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False) if ellen_ranges else None
    march7 = CharacterRig.load("march_7th", name="March7th", target_height=1.58, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False) if march_ranges else None
    anby = CharacterRig.load("anby", name="Anby", target_height=1.56, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False) if anby_ranges else None
    silver_wolf = CharacterRig.load("silver_wolf", name="SilverWolf", target_height=1.52, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False) if sw_ranges else None

    GEN_DIR = CMU_DIR.parent / "generated"
    if ht_ranges and hu_tao is not None:
        # Upright Bandai Dataset-2 walk (`chest_pitch=+1.5 deg`, `straight=0.996` -> ZERO backward lean on flat floor!)
        ht_b1_walk, _ = load_catalog_clip(hu_tao, "walk_feminine_brisk", clip_cache=clip_cache)
        ht_walk, HT_WALK_SPD = load_catalog_clip(hu_tao, "walk_feminine_d2", clip_cache=clip_cache, strip_hips_xy=True)
        ht_macarena, _ = load_catalog_clip(hu_tao, "macarena", clip_cache=clip_cache)
        ht_c = {
            "b1_board": ht_b1_walk,
            "walk": ht_walk,
            "macarena": ht_macarena,
            "sit_floor": load_retargeted_clip(hu_tao, GEN_DIR / "b7a_1b_sit_lap_s11.npz", auto_yaw_align=True, use_hips_xy=False, clip_cache=clip_cache),
            "relax": load_retargeted_clip(hu_tao, VRM_DIR / "neutral_idle.bvh", auto_yaw_align=False, clip_cache=clip_cache),
            "look": load_retargeted_clip(hu_tao, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "think": load_retargeted_clip(hu_tao, VRMA_DIR / "Thinking.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "surp": load_retargeted_clip(hu_tao, VRMA_DIR / "Surprised.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "peace": load_retargeted_clip(hu_tao, VRMA_DIR / "peace_sign.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "pride_u": load_retargeted_clip(hu_tao, VRM_DIR / "pride.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "realization_u": load_retargeted_clip(hu_tao, VRM_DIR / "realization.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "fear_u": load_retargeted_clip(hu_tao, VRM_DIR / "fear.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "b1_slip": load_retargeted_clip(hu_tao, GEN_DIR / "b1_v10_wind_slip_s27.npz", auto_yaw_align=True, use_hips_xy=False, clip_cache=clip_cache),
            "b3_trip": load_retargeted_clip(hu_tao, GEN_DIR / "b3_1b_trip_splat_s42.npz", auto_yaw_align=True, use_hips_xy=False, clip_cache=clip_cache),
        }
    else:
        HT_WALK_SPD = 1.24
        ht_c = {}

    def _validate_b7a_clip_leg_limits(
        rig: CharacterRig,
        clip,
        label: str,
        *,
        max_r_foot_m: float = 0.56,
        max_r_hip_flex_deg: float = 95.0,
        check_end_sec: float | None = None,
    ):
        """Biomechanical gate: REJECT any generated/mocap hop clip whose right foot kicks excessively high (>clamp)!"""
        from blender_studio.mocap_retarget import _FastFKSolver
        fk_chk = _FastFKSolver(rig)
        pb_th = rig.find_bone("右足")
        pb_kn = rig.find_bone("右ひざ")
        pb_an = rig.find_bone("右足首")
        if not (pb_th and pb_kn and pb_an):
            return clip
        worst_rf, worst_flex = 0.0, 0.0
        n_lim = len(clip.frames) if check_end_sec is None else min(len(clip.frames), int(math.ceil(check_end_sec * clip.fps)) + 1)
        for fi in range(n_lim):
            p = clip.frames[fi]
            wm = fk_chk.evaluate_world_bones(Vector((0.0, 0.0, 0.0)), 0.0, 0.0, p.rotations, {})
            dz = fk_chk.compute_ground_z_correction(wm, lambda _x, _y: 0.0, mode="feet", air_lift=0.0)
            rf_z = float(wm[pb_an.name].translation.z) + dz - 0.069
            th_d = (wm[pb_kn.name].translation - wm[pb_th.name].translation).normalized()
            r_flex = math.degrees(math.atan2(-float(th_d.y), max(1e-4, -float(th_d.z))))
            if rf_z > worst_rf:
                worst_rf = rf_z
            if r_flex > worst_flex:
                worst_flex = r_flex
        if worst_rf > max_r_foot_m or worst_flex > max_r_hip_flex_deg:
            raise ValueError(
                f"[Beat 7A Motion Rejector] Clip '{label}' EXCEEDED natural leg clamp "
                f"(max_r_foot={worst_rf:.2f}m > {max_r_foot_m:.2f}m or max_r_hip_flex={worst_flex:.1f}deg > {max_r_hip_flex_deg:.1f}deg)!"
            )
        print(
            f"[Beat 7A Motion Gate] PASS '{label}': max_r_foot={worst_rf:.2f}m (<= {max_r_foot_m:.2f}m), "
            f"max_r_hip_flex={worst_flex:.1f}deg (<= {max_r_hip_flex_deg:.1f}deg)",
            flush=True,
        )
        return clip

    if bf_ranges and hu_tao_bf is not None:
        bf_c = {
            "relax": load_retargeted_clip(hu_tao_bf, VRM_DIR / "neutral_idle2.bvh", auto_yaw_align=False, clip_cache=clip_cache),
            "look": load_retargeted_clip(hu_tao_bf, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "surp": load_retargeted_clip(hu_tao_bf, VRMA_DIR / "Surprised.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "surp2_u": load_retargeted_clip(hu_tao_bf, VRM_DIR / "surprise2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "fear_u": load_retargeted_clip(hu_tao_bf, VRM_DIR / "fear.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "stumble": load_retargeted_clip(hu_tao_bf, CMU_DIR / "stumble_walk.bvh", auto_yaw_align=True, use_hips_xy=False, clip_cache=clip_cache),
            "tug": _validate_b7a_clip_leg_limits(
                hu_tao_bf,
                load_retargeted_clip(hu_tao_bf, GEN_DIR / "b7a_1b_tug_recoil_s11.npz", auto_yaw_align=True, use_hips_xy=False, clip_cache=clip_cache),
                "b7a_1b_tug_recoil_s11 (0..1.35s)",
                max_r_foot_m=0.45,
                max_r_hip_flex_deg=80.0,
                check_end_sec=1.35,
            ),
            # Real 120fps CMU optical mocap of hopping exclusively on the LEFT foot with upright torso & natural knee height!
            "hop_l": _validate_b7a_clip_leg_limits(
                hu_tao_bf,
                load_retargeted_clip(hu_tao_bf, CMU_DIR / "hop_one_foot.bvh", clip_start_sec=9.80, clip_end_sec=12.15, auto_yaw_align=True, use_hips_xy=False, clip_cache=clip_cache),
                "cmu/hop_one_foot (9.80..12.15s)",
                max_r_foot_m=0.56,
                max_r_hip_flex_deg=92.0,
            ),
            "sit_lap": _validate_b7a_clip_leg_limits(
                hu_tao_bf,
                load_retargeted_clip(hu_tao_bf, GEN_DIR / "b7a_1b_sit_lap_s11.npz", auto_yaw_align=True, use_hips_xy=False, clip_cache=clip_cache),
                "b7a_1b_sit_lap_s11",
                max_r_foot_m=0.25,
                max_r_hip_flex_deg=95.0,
            ),
        }
    else:
        bf_c = {}

    if belle_ranges and belle is not None:
        belle_w, BELLE_WALK_SPD = load_catalog_clip(belle, "walk_normal", clip_cache=clip_cache, strip_hips_xy=True)
        belle_c = {
            "walk": belle_w,
            "relax": load_retargeted_clip(belle, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "look": load_retargeted_clip(belle, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "think": load_retargeted_clip(belle, VRMA_DIR / "Thinking.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "surp": load_retargeted_clip(belle, VRMA_DIR / "Surprised.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "surp2_u": load_retargeted_clip(belle, VRM_DIR / "surprise2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "amusement_u": load_retargeted_clip(belle, VRM_DIR / "amusement.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "joy2_u": load_retargeted_clip(belle, VRM_DIR / "joy2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        }
    else:
        BELLE_WALK_SPD = 1.25
        belle_c = {}

    if fur_ranges and furina is not None:
        fur_w, FUR_WALK_SPD = load_catalog_clip(furina, "walk_feminine_brisk", clip_cache=clip_cache, strip_hips_xy=True)
        fur_c = {
            "walk": fur_w,
            "relax": load_retargeted_clip(furina, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "think": load_retargeted_clip(furina, VRMA_DIR / "Thinking.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "surp": load_retargeted_clip(furina, VRMA_DIR / "Surprised.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "surp2_u": load_retargeted_clip(furina, VRM_DIR / "surprise2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "pride_u": load_retargeted_clip(furina, VRM_DIR / "pride.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "amusement_u": load_retargeted_clip(furina, VRM_DIR / "amusement.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "joy2_u": load_retargeted_clip(furina, VRM_DIR / "joy2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        }
    else:
        FUR_WALK_SPD = 1.24
        fur_c = {}

    if yoi_ranges and yoimiya is not None:
        yoi_w, YOI_WALK_SPD = load_catalog_clip(yoimiya, "walk_feminine_d2", clip_cache=clip_cache, strip_hips_xy=True)
        yoi_c = {
            "walk": yoi_w,
            "look": load_retargeted_clip(yoimiya, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "think": load_retargeted_clip(yoimiya, VRMA_DIR / "Thinking.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        }
    else:
        YOI_WALK_SPD = 1.27
        yoi_c = {}

    if burnice_ranges and burnice is not None:
        burn_w, BURN_WALK_SPD = load_catalog_clip(burnice, "walk_happy_2", clip_cache=clip_cache, strip_hips_xy=True)
        burnice_c = {
            "walk": burn_w,
            "relax": load_retargeted_clip(burnice, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "think": load_retargeted_clip(burnice, VRMA_DIR / "Thinking.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "surp": load_retargeted_clip(burnice, VRMA_DIR / "Surprised.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "surp2_u": load_retargeted_clip(burnice, VRM_DIR / "surprise2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "approval_u": load_retargeted_clip(burnice, VRM_DIR / "approval.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "amusement_u": load_retargeted_clip(burnice, VRM_DIR / "amusement.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "excite_u": load_retargeted_clip(burnice, VRM_DIR / "excitement.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        }
    else:
        BURN_WALK_SPD = 1.38
        burnice_c = {}

    if amber_ranges and amber is not None:
        amb_w, AMB_WALK_SPD = load_catalog_clip(amber, "walk_active", clip_cache=clip_cache, strip_hips_xy=True)
        amber_c = {
            "walk": amb_w,
            "relax": load_retargeted_clip(amber, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "think": load_retargeted_clip(amber, VRMA_DIR / "Thinking.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "surp": load_retargeted_clip(amber, VRMA_DIR / "Surprised.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "disgust_u": load_retargeted_clip(amber, VRM_DIR / "disgust.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "fear_u": load_retargeted_clip(amber, VRM_DIR / "fear.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "pride_u": load_retargeted_clip(amber, VRM_DIR / "pride.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "relief_u": load_retargeted_clip(amber, VRM_DIR / "relief.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        }
    else:
        AMB_WALK_SPD = 1.33
        amber_c = {}

    if ellen_ranges and ellen is not None:
        ell_w, ELLEN_WALK_SPD = load_catalog_clip(ellen, "walk_normal_3", clip_cache=clip_cache, strip_hips_xy=True)
        ellen_c = {
            "walk": ell_w,
            "think": load_retargeted_clip(ellen, VRMA_DIR / "Thinking.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "look": load_retargeted_clip(ellen, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        }
    else:
        ELLEN_WALK_SPD = 1.22
        ellen_c = {}

    if march_ranges and march7 is not None:
        mar_w, MARCH_WALK_SPD = load_catalog_clip(march7, "walk_feminine_d2", clip_cache=clip_cache, strip_hips_xy=True)
        march_c = {
            "walk": mar_w,
            "relax": load_retargeted_clip(march7, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "surp": load_retargeted_clip(march7, VRMA_DIR / "Surprised.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "surp2_u": load_retargeted_clip(march7, VRM_DIR / "surprise2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "fear_u": load_retargeted_clip(march7, VRM_DIR / "fear.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
            "think": load_retargeted_clip(march7, VRMA_DIR / "Thinking.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "blush": load_retargeted_clip(march7, VRMA_DIR / "Blush.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "joy2_u": load_retargeted_clip(march7, VRM_DIR / "joy2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        }
    else:
        MARCH_WALK_SPD = 1.27
        march_c = {}

    if anby_ranges and anby is not None:
        anb_w, ANBY_WALK_SPD = load_catalog_clip(anby, "walk_normal_2", clip_cache=clip_cache, strip_hips_xy=True)
        anby_c = {
            "walk": anb_w,
            "think": load_retargeted_clip(anby, VRMA_DIR / "Thinking.vrma", auto_yaw_align=False, clip_cache=clip_cache),
            "relax": load_retargeted_clip(anby, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        }
    else:
        ANBY_WALK_SPD = 1.16
        anby_c = {}

    sw_c = {
        "look": load_retargeted_clip(silver_wolf, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "sit_bench": load_retargeted_clip(silver_wolf, VRM_DIR / "sit_idle2.bvh", clip_start_sec=1.50, auto_yaw_align=False, clip_cache=clip_cache),
        "clap_u": load_retargeted_clip(silver_wolf, VRMA_DIR / "Clapping.vrma", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "disappointment_u": load_retargeted_clip(silver_wolf, VRM_DIR / "disappointment.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
    } if (sw_ranges and silver_wolf is not None) else {}

    # ---------------- 5. SHOD + HIGH-HEELED HU TAO FLUID CHOREOGRAPHY (BEATS 1-3, 7B, 8) ----------------
    belt_sx = mech["belt_start_x"]
    belt_ang = mech["belt_ang"]
    belt_ang_deg = math.degrees(belt_ang)
    belt_top_z = mech["belt_top_z"]

    def belt_surface_fn(wx: float, _wy: float) -> float:
        # True continuous upper envelope matching REAL LobbyFloor (0.0), BeltBotApron (0.022), and BeltSurface (+0.0125)!
        z_apron = 0.022 * smoothstep(belt_sx - 0.39, belt_sx - 0.33, wx) if wx <= belt_sx + 0.08 else 0.0
        z_belt = ((wx - belt_sx) * math.tan(belt_ang) + 0.0125) if wx > belt_sx else 0.0
        return max(0.0, z_apron, z_belt)

    def flat_upper_surface_fn(_wx: float, _wy: float) -> float:
        return spec.H_FLOOR

    def flat_ground_surface_fn(_wx: float, _wy: float) -> float:
        return 0.0

    def _comb_mesh_top_z(x: float) -> float:
        z_step = spec.H_FLOOR - spec.STEP_CLEAR_BELOW_FLOOR
        if x >= spec.X_COMB + 0.020:
            return spec.H_FLOOR + 0.0025
        if x >= spec.X_COMB - 0.115:
            u_c = (x - (spec.X_COMB - 0.115)) / 0.135
            return max(z_step, lerp(spec.H_FLOOR - 0.017, spec.H_FLOOR + 0.0025, u_c))
        return z_step

    def comb_surface_fn(wx: float, _wy: float) -> float:
        # Tight +2.5cm toe-cap lookahead only near the comb teeth so trailing foot past X_COMB never floats over StepSmooth!
        if wx >= spec.X_COMB + 0.04:
            return spec.H_FLOOR + 0.0025
        return max(_comb_mesh_top_z(wx), _comb_mesh_top_z(wx + 0.025))

    def rigid_top_surface_fn(t_now: float, wx: float, _wy: float) -> float:
        """Exact upper surface envelope across adjacent moving rigid steps + 2F top landing (ZERO StepCleats clipping, ZERO float!)."""
        z_max = spec.H_FLOOR if wx >= spec.X_COMB - 0.06 else 0.0
        for d_idx in (-1, 0, 1, 2):
            si = (STEP_RIGID_B23 + d_idx) % rigid_spec.N_STEPS
            cx, cz, alpha, _zone = rigid_step_world_xz(si, t_now)
            if (cx - 0.24) <= wx <= (cx + 0.24):
                slope = -math.tan(alpha) if abs(alpha) < 1.05 else 0.0
                z_step_top = cz + clamp(wx - cx, -0.22, 0.22) * slope + 0.001
                if z_step_top > z_max:
                    z_max = z_step_top
        return z_max

    B1_BELT_ENTRY_X = belt_sx + 0.56
    B1_RIDE_T0 = 3.20
    B1_BELT_VX = V_BELT * math.cos(belt_ang)
    if "b1_board" in ht_c:
        b1_board_traj, B1_WALK_START_X = build_true_root_boarding_trajectory(
            ht_c["b1_board"],
            t_ride_start=B1_RIDE_T0,
            entry_x=B1_BELT_ENTRY_X,
            carrier_vx=B1_BELT_VX,
            decel_dur=0.72,
            carrier_start_x=belt_sx,
            incline_stride_scale=0.80,
        )
    else:
        B1_WALK_START_X = B1_BELT_ENTRY_X - 2.60
        b1_board_traj = lambda t: (lerp(B1_WALK_START_X, B1_BELT_ENTRY_X, clamp(t / B1_RIDE_T0, 0.0, 1.0)), t)
    B1_ANKLE_WOB_T = _find_phrase_sec(timeline, "drags you halfway", lerp(B1_RIDE_T0, t_b2, 0.62), search_from=B1_RIDE_T0 + 2.0)
    B1_SKID_T0 = _find_phrase_sec(timeline, "heels give up", lerp(B1_ANKLE_WOB_T, t_b2, 0.20), search_from=B1_ANKLE_WOB_T + 0.5)
    B1_WIPEOUT_T = _find_phrase_sec(timeline, "feet fly out", lerp(B1_SKID_T0, t_b2, 0.25), search_from=B1_SKID_T0 + 0.5)
    B1_WIPEOUT_T = clamp(B1_WIPEOUT_T - 0.10, B1_RIDE_T0 + 8.5, t_b2 - 5.60)
    B1_SKID_T0 = clamp(B1_SKID_T0, B1_RIDE_T0 + 5.0, B1_WIPEOUT_T - 1.15)

    def _b1_skid_x(t: float) -> float:
        return B1_BELT_ENTRY_X + (t - B1_RIDE_T0) * B1_BELT_VX

    B1_PEAK_X = _b1_skid_x(B1_SKID_T0)
    B1_SLIP_START_X = _b1_skid_x(B1_WIPEOUT_T)
    # Audited 1.0B HY-Motion real-gravity wide-arm balance -> seated butt-drop (`b1_v10_wind_slip_s27`: 0.95s..1.55s = 0.60s crisp drop, ZERO upside-down flip!)
    B1_FALL_DONE_T = B1_WIPEOUT_T + 0.60
    B1_FALL_END_X = max(belt_sx + 1.12, B1_SLIP_START_X - 0.34)
    B1_SIT_X = -3.82

    ramp_sim = _build_ramp_slide_physics(
        x_start=B1_FALL_END_X,
        x_belt_edge=belt_sx,
        x_stop=B1_SIT_X,
        t_start=B1_FALL_DONE_T,
        belt_ang=belt_ang,
        vx0=-1.12,
        mu_belt=0.10,
    )
    B1_APRON_EXIT_T = ramp_sim["t_exit"]
    B1_SLIDE_END_T = ramp_sim["t_rest"]

    def _hu_tao_b1_x_approx(t: float) -> float:
        if t < B1_RIDE_T0:
            return b1_board_traj(t)[0]
        elif t < B1_WIPEOUT_T:
            return B1_BELT_ENTRY_X + (t - B1_RIDE_T0) * B1_BELT_VX
        elif t < B1_FALL_DONE_T:
            u = clamp((t - B1_WIPEOUT_T) / max(0.1, B1_FALL_DONE_T - B1_WIPEOUT_T), 0.0, 1.0)
            return lerp(B1_SLIP_START_X, B1_FALL_END_X, u * u)
        elif t < B1_SLIDE_END_T:
            return ramp_sim["sample"](t)[0]
        return B1_SIT_X

    def _hu_tao_b1_world_target(t: float) -> Vector:
        hx = _hu_tao_b1_x_approx(t)
        if t < B1_WIPEOUT_T:
            hz = belt_top_z(hx) + 1.05
        elif t < B1_FALL_DONE_T:
            u = clamp((t - B1_WIPEOUT_T) / max(0.1, B1_FALL_DONE_T - B1_WIPEOUT_T), 0.0, 1.0)
            hz = belt_top_z(hx) + lerp(1.00, 0.38, smoothstep(0.25, 0.85, u))
        elif t < B1_SLIDE_END_T:
            hz = belt_top_z(hx) + 0.42
        else:
            hz = 0.56
        return Vector((hx, 0.0, hz))

    def hu_tao_eval(t: float) -> dict:
        # ==================== BEAT 1: FLUID WALK -> IK-PINNED 30-DEG RIDE -> REAL HEEL SLIP -> RAMP SLIDE ====================
        if t < T_B2:
            if t < B1_RIDE_T0:
                # TRUE ROOT-MOTION BANDAI OPTICAL MOCAP (`dataset-1_walk_feminine_001.bvh`) + TERRAIN-ADAPTIVE LEG IK v3:
                # Zero-lag support-weighted pelvis rise, incline stride/swing moderation (<=44 deg thigh, ZERO marching!),
                # real moving-belt surface velocity locking (ZERO backward skating!), and seamless handoff into stance!
                rx, walk_phase = b1_board_traj(t)
                pose = ht_c["b1_board"].sample(walk_phase, loop_mode="clamp")
                ry = float(pose.hip_delta.x) * 0.16 * (1.0 - smoothstep(B1_RIDE_T0 - 0.72, B1_RIDE_T0 - 0.08, t))
                pose.hip_delta.x = 0.0
                pose.hip_delta.y = 0.0
                w_stop = smoothstep(B1_RIDE_T0 - 0.72, B1_RIDE_T0 - 0.06, t)
                if w_stop > 0.0:
                    p_stand = ht_c["relax"].sample(t * 1.02, loop_mode="loop", loop_fade_sec=0.45)
                    pose = blend_poses(pose, p_stand, w_stop)
                w_pin = smoothstep(B1_RIDE_T0 - 0.18, B1_RIDE_T0, t)
                return {
                    "root_x": rx, "root_y": ry, "root_z": belt_surface_fn(rx, ry),
                    "yaw_deg": 90.0, "pose": pose, "clip_id": "b1_board", "hand_pose": "relaxed",
                    "ground_mode": "feet", "surface_z_fn": belt_surface_fn,
                    "surface_vel_fn": (lambda wx, _wy: (B1_BELT_VX, 0.0) if wx >= belt_sx - 0.04 else (0.0, 0.0)),
                    "terrain_adapt_feet": True, "terrain_clip_is_sloped": False,
                    "footwear": "high_heels", "living_weight": 0.30,
                    "pin_feet": "both" if w_pin > 0.01 else None,
                    "pin_weight": w_pin, "pin_space": "carrier", "pin_align_slope": True,
                    "enforce_rom": True,
                }

            elif t < B1_SKID_T0:
                # 0.000mm FOOT SLIDING via 2-bone Leg IK on the rising 21-deg belt!
                # Clean confident ride (`LookAround.vrma`, relaxed arms — ZERO chin-rubbing or zombie chest hands!),
                # smoothly anticipating wide balance-arm spread right before `B1_SKID_T0`!
                dt = t - B1_RIDE_T0
                rx = B1_BELT_ENTRY_X + dt * V_BELT * math.cos(belt_ang)
                p_rel = ht_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                p_pr = ht_c["pride_u"].sample(max(0.0, dt) * 0.95, loop_mode="loop", loop_fade_sec=0.45)
                pose = layer_upper_body(p_rel, p_pr, hu_tao, weight=0.42 * (1.0 - smoothstep(B1_ANKLE_WOB_T - 0.5, B1_ANKLE_WOB_T + 0.3, t)))
                w_wob = smoothstep(B1_ANKLE_WOB_T, B1_SKID_T0, t)
                if w_wob > 0.0:
                    p_bal0 = ht_c["b1_slip"].sample(0.05 + w_wob * 0.20, loop_mode="clamp")
                    pose = blend_poses(pose, p_bal0, w_wob * 0.78)

                ank_roll = math.sin(dt * 7.2) * 7.5 * w_wob
                look_dn = 12.0 * smoothstep(B1_ANKLE_WOB_T - 0.2, B1_ANKLE_WOB_T + 0.7, t) * (1.0 - 0.5 * w_wob)
                w_settle = smoothstep(0.0, 0.45, dt)
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "上半身": (lerp(3.4, 5.5, w_settle) * (1.0 - 0.6 * w_wob), ank_roll * 0.40, 0.0),
                        "上半身2": (lerp(2.5, 0.0, w_settle), 0.0, 0.0),
                        "頭": (lerp(-4.6, 0.0, w_settle) + look_dn, -ank_roll * 0.30, 0.0),
                    },
                    weight=1.0,
                )
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": belt_top_z(rx),
                    "yaw_deg": 90.0, "pose": pose, "clip_id": "b1_ride", "inertialize_half_life": 0.10,
                    "hand_pose": "open_expressive" if w_wob > 0.45 else "relaxed",
                    "ground_mode": "feet", "surface_z_fn": belt_surface_fn,
                    "footwear": "high_heels", "living_weight": 0.85 * (1.0 - 0.5 * w_wob),
                    "pin_feet": "both", "pin_weight": 1.0, "pin_space": "carrier", "pin_align_slope": True,
                    "pin_left_roll_deg": ank_roll, "pin_right_roll_deg": -ank_roll,
                }

            elif t < B1_WIPEOUT_T:
                # "your heels lose grip" — unmistakable wide-arm windmilling balance struggle (`b1_v10_wind_slip_s27`: 0.05s..0.95s)
                # Chest upright, both arms flung wide out to the sides waving to keep balance -> flows seamlessly into the butt drop!
                dt = t - B1_SKID_T0
                dur_sk = max(0.2, B1_WIPEOUT_T - B1_SKID_T0)
                u = clamp(dt / dur_sk, 0.0, 1.0)
                rx = _b1_skid_x(t) - 0.22 * (u * u)
                p_bal = ht_c["b1_slip"].sample(0.05 + u * 0.90, loop_mode="clamp")
                w_in = smoothstep(0.0, 0.24, u)
                if w_in < 1.0:
                    p_rel = ht_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                    pose = blend_poses(p_rel, p_bal, 0.72 + 0.28 * w_in)
                else:
                    pose = p_bal
                wob = math.sin(dt * 8.5) * (0.40 + 0.60 * u)
                ank_r = wob * 11.0
                w_pin_rel = 1.0 - smoothstep(0.10, 0.62, u)
                return {
                    "root_x": rx, "root_y": wob * 0.018 * (1.0 - u), "root_z": belt_surface_fn(rx, 0.0),
                    "yaw_deg": 90.0 + wob * 4.5 * (1.0 - u), "pose": pose,
                    "clip_id": "b1_slip", "inertialize_half_life": 0.09, "hand_pose": "open_expressive",
                    "ground_mode": "feet", "surface_z_fn": belt_surface_fn,
                    "footwear": "high_heels", "living_weight": 0.20,
                    "pin_feet": "both" if w_pin_rel > 0.0 else None,
                    "pin_weight": w_pin_rel, "pin_space": "carrier", "pin_align_slope": True,
                    "pin_left_roll_deg": ank_r, "pin_right_roll_deg": -ank_r,
                    "enforce_rom": True,
                }

            elif t < B1_FALL_DONE_T:
                # SEAMLESS REAL-GRAVITY BUTT-DROP (`b1_v10_wind_slip_s27`: 0.95s -> 1.55s = 0.60s true gravity, lands cleanly on butt!)
                dt = t - B1_WIPEOUT_T
                dur_f = max(0.1, B1_FALL_DONE_T - B1_WIPEOUT_T)
                u = clamp(dt / dur_f, 0.0, 1.0)
                rx = lerp(B1_SLIP_START_X - 0.22, B1_FALL_END_X, u * u)
                p_fall = ht_c["b1_slip"].sample(0.95 + u * 0.60, loop_mode="clamp")
                pitch_slope = -belt_ang_deg * 0.74 * smoothstep(0.22, 0.85, u)
                fb_blend = smoothstep(0.20, 0.72, u)
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": belt_surface_fn(rx, 0.0),
                    "yaw_deg": 90.0, "root_pitch_deg": pitch_slope,
                    "pose": p_fall, "clip_id": "b1_slip", "inertialize_half_life": 0.08,
                    "hand_pose": "open_expressive",
                    "ground_mode": "feet_to_fullbody", "fullbody_blend": fb_blend, "air_lift": 0.0, "max_z_step": 0.085,
                    "surface_z_fn": belt_surface_fn, "footwear": "high_heels",
                    "enforce_rom": True, "living_weight": 0.06, "fluid_stiffness": 1.50,
                }

            elif t < B1_SLIDE_END_T:
                # FLUSH SEATED BUTT-SLIDE DOWN THE RUBBER BELT ONTO MARBLE (`b1_v10_wind_slip_s27`: 1.55s -> 3.00s!)
                # Upright/semi-reclined butt-slide (ZERO upside-down neck somersault!) -> slides cleanly onto lobby marble!
                rx, bounce_exit = ramp_sim["sample"](t)
                dt_sl = t - B1_FALL_DONE_T
                dur_sl = max(0.2, B1_SLIDE_END_T - B1_FALL_DONE_T)
                t_clip = min(3.00, 1.55 + (dt_sl / dur_sl) * 1.45)
                pose = ht_c["b1_slip"].sample(t_clip, loop_mode="clamp")
                on_ramp = smoothstep(belt_sx - 0.45, belt_sx + 0.30, rx)
                on_rail = smoothstep(belt_sx - 0.78, belt_sx - 0.15, rx)
                kick_l = math.sin(dt_sl * 10.5) * 6.5 * on_ramp
                kick_r = math.sin(dt_sl * 10.5 + 2.6) * 6.5 * on_ramp
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "左ひざ": (kick_l, 0.0, 0.0),
                        "右ひざ": (kick_r, 0.0, 0.0),
                        # Keep bracing hands comfortably inside belt handrails all the way off the bottom apron (ZERO BeltRail clips!)
                        "左腕": (0.0, 0.0, -24.0 * on_rail),
                        "右腕": (0.0, 0.0, +24.0 * on_rail),
                        "頭": (6.0 * on_ramp, math.sin(dt_sl * 7.5) * 5.0 * on_ramp, 0.0),
                    },
                    weight=1.0,
                )
                pitch_slope = -belt_ang_deg * 0.74 * on_ramp
                w_clear_rails = 1.0 - smoothstep(B1_SIT_X + 0.12, belt_sx - 0.62, rx)
                yaw = lerp(90.0, 56.0, w_clear_rails)
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": belt_surface_fn(rx, 0.0) + bounce_exit * 0.25 + 0.008,
                    "yaw_deg": yaw, "root_pitch_deg": pitch_slope,
                    "pose": pose, "clip_id": "b1_slip",
                    "hand_pose": "open_expressive",
                    "ground_mode": "fullbody", "air_lift": bounce_exit * 0.25 + 0.008, "max_z_step": 0.065, "surface_z_fn": belt_surface_fn,
                    "footwear": "high_heels", "enforce_rom": True, "living_weight": 0.12, "fluid_stiffness": 1.35,
                }

            else:
                # DEAD-FLUSH DAZED FLOOR-SIT RECOVERY (`b1_v10_wind_slip_s27` 3.00s -> `b7a_1b_sit_lap_s11`, ZERO snap-up!)
                dt = t - B1_SLIDE_END_T
                p_sl_end = ht_c["b1_slip"].sample(3.00, loop_mode="clamp")
                p_sit = ht_c["sit_floor"].sample(min(ht_c["sit_floor"].duration, dt * 0.85), loop_mode="clamp")
                p_sit.hip_delta.x = 0.0
                p_sit.hip_delta.y = 0.0
                w_sit = smoothstep(0.0, 0.60, dt)
                pose = blend_poses(p_sl_end, p_sit, w_sit)
                w_sw = smoothstep(0.45, 0.95, dt)
                w_glare = smoothstep(1.55, 2.35, dt)
                daze_shake = math.sin(dt * 4.2) * 10.0 * w_sw * (1.0 - w_glare)
                # Upright dazed head-shake -> annoyed deadpan glare, with arms abducted cleanly outside thighs (ZERO arm/thigh clipping!)
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "上半身": (-3.0 * w_glare, daze_shake * 0.25 + 8.0 * w_glare, 0.0),
                        "左腕": (6.0, -26.0, +16.0),
                        "右腕": (6.0, +26.0, -16.0),
                        "左ひじ": (-14.0, 0.0, 0.0),
                        "右ひじ": (-14.0, 0.0, 0.0),
                        "首": (0.0, 10.0 * w_glare, 0.0),
                        "頭": (lerp(6.0, -4.0, w_glare) * w_sw, daze_shake + 30.0 * w_glare, 0.0),
                    },
                    weight=1.0,
                )
                b1_rec_lift = 0.008 * (1.0 - smoothstep(0.0, 0.65, dt))
                return {
                    "root_x": B1_SIT_X, "root_y": 0.0, "root_z": b1_rec_lift,
                    "yaw_deg": 56.0, "pose": pose, "clip_id": "b1_sit_rec", "inertialize_half_life": 0.14,
                    "hand_pose": "relaxed", "ground_mode": "fullbody", "air_lift": b1_rec_lift,
                    "surface_z_fn": flat_ground_surface_fn, "footwear": "high_heels",
                    "enforce_rom": False, "living_weight": 0.45,
                }

        # ==================== BEATS 2-3: IK-PINNED RIGID RIDE -> REALISTIC LOW JAGGED-LIP TRIP ====================
        elif t < T_B4:
            if t < T_B3_STEP_OFF:
                sx, sz, _alpha, _zone = rigid_step_world_xz(STEP_RIGID_B23, t)
                p_rel = ht_c["relax"].sample(max(0.0, t - t_b2) * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                if t < T_B3:
                    p_thk = ht_c["think"].sample(max(0.0, t - t_b2) * 0.96, loop_mode="loop", loop_fade_sec=0.45)
                    p_pr = ht_c["pride_u"].sample(max(0.0, t - t_b2) * 0.92, loop_mode="loop", loop_fade_sec=0.40)
                    pose = blend_poses(p_rel, p_thk, 0.35)
                    pose = layer_upper_body(pose, p_pr, hu_tao, weight=0.48)
                else:
                    p_think = ht_c["think"].sample(max(0.0, t - t_b3) * 1.06, loop_mode="loop", loop_fade_sec=0.45)
                    pose = blend_poses(p_rel, p_think, smoothstep(t_b3, t_b3 + 1.0, t) * 0.62)
                    w_look = smoothstep(T_B3_STEP_OFF - 3.2, T_B3_STEP_OFF - 0.8, t)
                    apply_additive_arm_rotations(
                        pose, hu_tao,
                        {"頭": (16.0 * w_look, 0.0, 0.0), "上半身": (6.0 * w_look, 0.0, 0.0)},
                        weight=1.0,
                    )
                w_step = smoothstep(T_B3_STEP_OFF - 0.28, T_B3_STEP_OFF, t)
                if w_step > 0.0:
                    pose = blend_poses(pose, ht_c["walk"].sample(0.0, loop_mode="loop", loop_fade_sec=0.20), w_step)
                w_pin = 1.0 - smoothstep(T_B3_STEP_OFF - 0.26, T_B3_STEP_OFF, t)
                # Shift root -0.158m back from step center so front loafer toe clears next step riser strictly (`0.0mm` clip!)
                return {
                    "root_x": sx - 0.158, "root_y": 0.0, "root_z": sz,
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "relaxed",
                    "ground_mode": "feet", "surface_z_fn": (lambda _x, _y, z_step=sz: z_step),
                    "footwear": "default", "living_weight": 1.0,
                    "pin_feet": "both" if w_pin > 0.0 else None,
                    "pin_weight": w_pin, "pin_space": "carrier", "pin_align_slope": False,
                }

            elif t < T_B3_TRIP_START:
                # Snappy step forward RIGHT ONTO THE JAGGED RIGID LIP (`spec.X_COMB - 0.02`) using exact multi-step cleat envelope!
                dt = t - T_B3_STEP_OFF
                dur_st = max(0.12, T_B3_TRIP_START - T_B3_STEP_OFF)
                u = clamp(dt / dur_st, 0.0, 1.0)
                u_pos = smoothstep(0.0, 1.0, u)
                rx = lerp(b23_off_x - 0.158, spec.X_COMB - 0.02, u_pos)
                _, sz_cur, _, _ = rigid_step_world_xz(STEP_RIGID_B23, t)
                w_env = smoothstep(0.0, 0.08, dt)
                step_off_surf_fn = (lambda wx, wy, ts=t, zc=sz_cur, we=w_env: lerp(zc, rigid_top_surface_fn(ts, wx, wy), we))
                rz = step_off_surf_fn(rx, 0.0)
                p_walk = ht_c["walk"].sample(dt * 1.15, loop_mode="loop", loop_fade_sec=0.20)
                p_trip0 = ht_c["b3_trip"].sample(0.78, loop_mode="clamp")
                w_catch = smoothstep(T_B3_TRIP_START - 0.18, T_B3_TRIP_START, t)
                pose = blend_poses(p_walk, p_trip0, w_catch)
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": rz,
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "open_expressive" if w_catch > 0.3 else "relaxed",
                    "ground_mode": "feet", "max_z_step": 0.064, "surface_z_fn": step_off_surf_fn,
                    "footwear": "default", "living_weight": 0.25, "enforce_rom": True,
                }

            elif t < T_B3_IMPACT:
                # CRISP 1.02x REAL-TIME GRAVITY TOE-CATCH & HEAD-FIRST FLAT FACEPLANT (`b3_1b_trip_splat_s42`: 0.78s -> 1.78s over 0.98s!)
                # ZERO slow-mo, ZERO mid-air squat ball, ZERO hands-and-knees push-up!
                dt = t - T_B3_TRIP_START
                dur_tr = max(0.25, T_B3_IMPACT - T_B3_TRIP_START)
                u = clamp(dt / dur_tr, 0.0, 1.0)
                rx = lerp(spec.X_COMB - 0.02, spec.X_COMB + 1.04, u * 0.65 + (u * u) * 0.35)
                pose = ht_c["b3_trip"].sample(0.78 + u * 1.00, loop_mode="clamp")
                fb_blend = smoothstep(0.32, 0.80, u)
                trip_surf_fn = (lambda wx, wy, ts=t: max(spec.H_FLOOR, rigid_top_surface_fn(ts, wx, wy)))
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": trip_surf_fn(rx, 0.0),
                    "yaw_deg": 90.0, "pose": pose, "clip_id": "b3_trip", "inertialize_half_life": 0.08,
                    "hand_pose": "open_expressive",
                    "ground_mode": "feet_to_fullbody", "fullbody_blend": fb_blend, "air_lift": 0.0, "max_z_step": 0.085,
                    "surface_z_fn": trip_surf_fn, "enforce_rom": True,
                    "footwear": "default", "living_weight": 0.06, "fluid_stiffness": 1.55,
                }

            else:
                # SEAMLESS FLAT FACEPLANT SPRAWL ON 2F MARBLE (`b3_1b_trip_splat_s42`: 1.78s -> 2.57s, BOTH legs naturally flat!)
                dt_imp = t - T_B3_IMPACT
                v_skid0 = 0.94
                a_skid = 0.28 * GRAVITY
                t_skid_stop = v_skid0 / a_skid
                dt_s = min(dt_imp, t_skid_stop)
                rx = (spec.X_COMB + 1.04) + v_skid0 * dt_s - 0.5 * a_skid * dt_s * dt_s
                t_clip = min(ht_c["b3_trip"].duration, 1.78 + dt_imp * 0.95)
                pose = ht_c["b3_trip"].sample(t_clip, loop_mode="clamp")
                w_groan = smoothstep(T_B3_IMPACT + 0.65, T_B3_IMPACT + 1.35, t)
                w_leg_rel = smoothstep(T_B3_IMPACT + 0.15, T_B3_IMPACT + 0.75, t)
                gt = max(0.0, t - (T_B3_IMPACT + 0.65))
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        # Relax hips/legs & splay arms flat outward so belly, thighs, shins & boots lie DEAD-FLUSH on 2F marble (ZERO floating!)
                        "左足": (-14.0 * w_leg_rel, 0.0, -5.0 * w_leg_rel),
                        "右足": (-14.0 * w_leg_rel, 0.0, +5.0 * w_leg_rel),
                        "左ひざ": (-12.0 * w_leg_rel, 0.0, 0.0),
                        "右ひざ": (-10.0 * w_leg_rel, 0.0, 0.0),
                        "上半身": (math.sin(gt * 2.8) * 2.8 * w_groan, math.sin(gt * 2.1) * 3.2 * w_groan, 0.0),
                        "上半身2": (math.cos(gt * 2.5) * 2.4 * w_groan, math.sin(gt * 1.9) * 2.6 * w_groan, 0.0),
                        "頭": (-6.0 * w_leg_rel + math.sin(gt * 3.4) * 4.5 * w_groan, math.sin(gt * 2.6) * 14.0 * w_groan, 0.0),
                        "左腕": (-8.0 * w_leg_rel + math.sin(gt * 2.5) * 2.5 * w_groan, -28.0 * w_leg_rel, math.cos(gt * 2.1) * 3.0 * w_groan),
                        "右腕": (-8.0 * w_leg_rel + math.cos(gt * 2.7) * 2.5 * w_groan, +28.0 * w_leg_rel, -math.sin(gt * 2.0) * 3.0 * w_groan),
                        "左ひじ": (math.sin(gt * 3.1) * 4.5 * w_groan, 0.0, 0.0),
                        "右ひじ": (math.cos(gt * 2.9) * 4.5 * w_groan, 0.0, 0.0),
                    },
                    weight=1.0,
                )
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": spec.H_FLOOR,
                    "yaw_deg": 90.0, "pose": pose, "clip_id": "b3_trip", "hand_pose": "relaxed",
                    "ground_mode": "fullbody", "air_lift": 0.0, "ground_z_offset": -0.090 * smoothstep(0.0, 0.25, dt_imp),
                    "surface_z_fn": flat_upper_surface_fn,
                    "footwear": "default", "enforce_rom": False, "living_weight": 0.45,
                }

        elif t < T_B7B:
            return {
                "root_x": spec.X_COMB - 1.2, "root_y": 0.0, "root_z": spec.H_FLOOR,
                "yaw_deg": 90.0, "pose": ht_c["relax"].sample(0.0, loop_mode="clamp"),
                "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "footwear": "default",
            }

        # ==================== BEAT 7B: IK-PINNED COMB SCOOP -> SILKY WALK-OFF -> `peace_sign.vrma` WINK! ====================
        elif t < T_B8:
            if t < T_COMB_GLIDE_START:
                sx, sz, _ = modern_step_world_xz(STEP_COMB, t)
                rx = sx + HT_STEP_CENTER_DX
                dt = max(0.0, t - t_b7b)
                pose = ht_c["relax"].sample(dt * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                apply_additive_arm_rotations(pose, hu_tao, {"頭": (14.0, 0.0, 0.0), "上半身": (4.0, 0.0, 0.0)}, weight=1.0)
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": comb_surface_fn(rx, 0.0),
                    "yaw_deg": 90.0, "pose": pose, "clip_id": "b7b_ride", "hand_pose": "relaxed",
                    "ground_mode": "feet", "surface_z_fn": comb_surface_fn,
                    "footwear": "default", "living_weight": 1.0,
                    "pin_feet": "both", "pin_weight": 1.0, "pin_space": "carrier", "pin_align_slope": True,
                    "enforce_rom": True,
                }
            elif t < T_COMB_GLIDE_END:
                u = clamp((t - T_COMB_GLIDE_START) / max(0.1, T_COMB_GLIDE_END - T_COMB_GLIDE_START), 0.0, 1.0)
                rx = lerp(comb_start_x, COMB_GLIDE_END_X, u)
                dt = t - t_b7b
                pose = ht_c["relax"].sample(dt * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {"頭": (lerp(12.0, 2.0, u), 0.0, 0.0)},
                    weight=1.0,
                )
                w_step = smoothstep(T_COMB_GLIDE_END - 0.30, T_COMB_GLIDE_END, t)
                if w_step > 0.0:
                    pose = blend_poses(pose, ht_c["walk"].sample(0.0, loop_mode="loop", loop_fade_sec=0.20), w_step)
                w_pin = 1.0 - smoothstep(T_COMB_GLIDE_END - 0.34, T_COMB_GLIDE_END - 0.08, t)
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": comb_surface_fn(rx, 0.0),
                    "yaw_deg": 90.0, "pose": pose, "clip_id": "b7b_ride", "hand_pose": "relaxed",
                    "ground_mode": "feet", "surface_z_fn": comb_surface_fn,
                    "footwear": "default", "living_weight": 0.85,
                    "pin_feet": "both" if w_pin > 0.0 else None,
                    "pin_weight": w_pin, "pin_space": "carrier", "pin_align_slope": True,
                    "enforce_rom": True,
                }
            elif t < T_COMB_STRIDE_END:
                u = clamp((t - T_COMB_GLIDE_END) / max(0.1, T_COMB_STRIDE_END - T_COMB_GLIDE_END), 0.0, 1.0)
                u_pos = smoothstep(0.0, 1.0, u) * 0.22 + u * 0.78
                rx = lerp(COMB_GLIDE_END_X, spec.X_COMB + 1.05, u_pos)
                walk_phase = max(0.0, (rx - COMB_GLIDE_END_X) / HT_WALK_SPD)
                p_walk = ht_c["walk"].sample(walk_phase, loop_mode="loop", loop_fade_sec=0.20)
                p_peace = ht_c["peace"].sample(max(0.0, t - (T_COMB_STRIDE_END - 0.45)) * 1.06, loop_mode="loop", loop_fade_sec=0.45)
                w_stop = smoothstep(T_COMB_STRIDE_END - 0.48, T_COMB_STRIDE_END, t)
                pose = blend_poses(p_walk, p_peace, w_stop)
                yaw = lerp(90.0, 10.0, smoothstep(T_COMB_GLIDE_END + 0.18, T_COMB_STRIDE_END, t))
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": spec.H_FLOOR,
                    "yaw_deg": yaw, "pose": pose, "clip_id": "b7b_ride", "inertialize_half_life": 0.12,
                    "hand_pose": "peace_right" if w_stop > 0.55 else "relaxed",
                    "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": comb_surface_fn,
                    "max_z_step": 0.025,
                    "footwear": "default", "enforce_rom": True, "living_weight": 0.75,
                }
            else:
                dt = t - T_COMB_STRIDE_END
                pose = ht_c["peace"].sample(0.45 + dt * 1.06, loop_mode="loop", loop_fade_sec=0.45)
                return {
                    "root_x": spec.X_COMB + 1.05, "root_y": 0.0, "root_z": spec.H_FLOOR,
                    "yaw_deg": 10.0, "pose": pose, "clip_id": "b7b_peace", "hand_pose": "peace_right",
                    "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn,
                    "footwear": "default", "living_weight": 1.0,
                    "pin_feet": "both", "pin_weight": smoothstep(0.0, 0.16, dt), "pin_space": "world",
                    "enforce_rom": True,
                }

        # ==================== BEAT 8: SEAMLESS CONTINUOUS TRANSITION INTO HU TAO SOLO MACARENA FINALE! ====================
        else:
            dt = max(0.0, t - t_b8)
            w_m = smoothstep(0.0, 0.85, dt)
            # 0.88x fits ONE full uninterrupted Macarena routine across Beat 8 with silky-smooth elbow swings!
            p_mac = ht_c["macarena"].sample(dt * 0.88, loop_mode="loop", loop_fade_sec=0.55)
            dx_m = clamp(float(p_mac.hip_delta.x), -0.35, 0.35) * w_m
            dy_m = clamp(float(p_mac.hip_delta.y), -0.35, 0.35) * w_m
            p_mac.hip_delta.x = 0.0
            p_mac.hip_delta.y = 0.0
            if w_m < 0.999:
                p_prev = ht_c["peace"].sample(0.45 + max(0.0, t_b8 - T_COMB_STRIDE_END) * 1.06, loop_mode="loop", loop_fade_sec=0.45)
                pose = blend_poses(p_prev, p_mac, w_m)
            else:
                pose = p_mac
            # Hard-clamp Macarena's upward head/neck tilt so Hu Tao's chin NEVER lifts up toward the lens (ZERO double chin!)
            for jn_h, min_down_deg, max_down_deg in (("首", 4.0, 14.0), ("頭", 7.0, 18.0)):
                pb_h = hu_tao.find_bone(jn_h)
                if pb_h and pb_h.name in pose.rotations:
                    eh = pose.rotations[pb_h.name].to_euler("XYZ")
                    cur_x = math.degrees(eh.x)
                    tgt_x = clamp(cur_x + (10.0 if jn_h == "頭" else 5.0), min_down_deg, max_down_deg)
                    eh.x = math.radians(lerp(cur_x, tgt_x, w_m))
                    eh.y = eh.y * (1.0 - 0.35 * w_m)
                    qh = eh.to_quaternion().normalized()
                    if qh.dot(pose.rotations[pb_h.name]) < 0.0:
                        qh = -qh
                    pose.rotations[pb_h.name] = qh
            rx = lerp(spec.X_COMB + 1.05, spec.X_COMB + 1.25, w_m) + dx_m
            ry = lerp(0.0, 0.10, w_m) + dy_m
            yaw = lerp(10.0, 6.0, w_m)
            return {
                "root_x": rx, "root_y": ry, "root_z": spec.H_FLOOR,
                "yaw_deg": yaw, "pose": pose, "clip_id": "b7b_peace",
                "hand_pose": "flat_open" if w_m > 0.35 else "peace_right",
                "ground_mode": "feet", "auto_foot_lock": False, "use_clip_air": False,
                "surface_z_fn": flat_upper_surface_fn,
                "pin_feet": "both" if w_m < 0.85 else None, "pin_weight": 1.0 - w_m, "pin_space": "world",
                "footwear": "default", "living_weight": lerp(1.0, 0.18, w_m), "living_weight_shift": False,
                "enforce_rom": True, "fluid_stiffness": 0.92,
            }

    hu_tao_tracks: dict[str, dict[int, Vector]] = {}
    if ht_ranges and hu_tao is not None:
        bake_composed_character(
            hu_tao, fps, duration, hu_tao_eval, "HuTao",
            scene_cut_secs=hard_cuts,
            track_bones=["頭", "右足首", "左足首", "右足先EX", "右つま先"],
            out_tracks=hu_tao_tracks,
            frame_ranges=ht_ranges,
            fluid_pass=True,
            living_motion=True,
        )

        ht_exprs = [
            (0.00, "normal_closed", True),
            (B1_ANKLE_WOB_T - 0.6, "curious", False),
            (B1_ANKLE_WOB_T + 1.0, "shock", False),
            (B1_SKID_T0, "panic", False),
            (B1_WIPEOUT_T, "shock_extreme", False),
            (B1_WIPEOUT_T + 0.65, "panic", False),
            (B1_SLIDE_END_T - 0.10, "dizzy", False),
            (t_b2, "normal_closed", True),
            (T_B3_STEP_OFF - 2.2, "shock", False),
            (T_B3_STEP_OFF, "panic", False),
            (T_B3_TRIP_START, "shock_extreme", False),
            (T_B3_IMPACT + 0.35, "dizzy", False),
            (t_b7b, "normal_closed", True),
            (T_COMB_STRIDE_END - 0.2, "playful_grin", False),
            (t_b8 - 1.2, "tehepero", False),
            (t_b8, "cheerful_dance", True),
            (t_b8 + 2.8, "happy_dance_grin", False),
            (t_b8 + 5.0, "wink_cute", False),
            (t_b8 + 7.2, "cheerful_dance", False),
        ]
        for sec, expr, stepped in ht_exprs:
            if 0.0 <= sec <= duration:
                hu_tao.set_expression(expr, _f(sec, fps), fade_frames=max(2, int(0.14 * fps)), stepped=stepped)
        hu_tao.add_auto_blinks(1, _f(duration, fps), interval_frames=max(24, int(3.1 * fps)))
        hu_tao.set_footwear("high_heels", frame=1)
        hu_tao.set_footwear("default", frame=F_B2)
        _set_root_visible_keyframe(hu_tao, True, 1)
        _set_root_visible_keyframe(hu_tao, False, F_B4)
        _set_root_visible_keyframe(hu_tao, True, F_B7B)

    # ---------------- 6. BAREFOOT HU TAO (BEAT 7A: 1 CONTINUOUS SHOT — REAL TOE TRAP -> FOOT-HOLD/TUG 1 -> FACE DOUBLE-TAKE/SCREAM -> YANK-FREE -> HOPS -> CONTINUOUS SIT!) ----------------
    BF_SIT_X = spec.X_COMB + 1.24
    BF_SIT_Y = 0.22
    BF_SIT_YAW_DEG = 22.0
    # Measured exact left-ankle world offset of `b7a_1b_sit_lap_s11(0.0)` vs `cmu/hop_one_foot(1.73)` at yaw=22 deg:
    # Locking LEFT foot at `BF_L_SIT_LOCK` from Hop 3 touchdown until butt contact guarantees 0.0mm foot slide & 0.0mm root pop!
    BF_L_SIT_LOCK = Vector((BF_SIT_X + 0.151, BF_SIT_Y - 0.527, spec.H_FLOOR))
    BF_HOP_LAND_X = BF_SIT_X + 0.167
    BF_HOP_LAND_Y = BF_SIT_Y - 0.522

    # Exact world anchors for sub-millimeter right-big-toe trap UNDER GapWarnLip (X=[5.0747..5.1067], Z=[2.740..2.750])!
    # Right big toe tip slides 2.8cm cleanly UNDER GapWarnLip (X=5.1027, Z_sole=2.711 -> toe top <= 2.735 < 2.740!).
    BF_L_FOOT_DX = -0.045
    BF_L_FOOT_Y = +0.095
    BF_R_TOE_IDLE_DX = +0.168
    BF_R_FOOT_Y = -0.088
    BF_PINCH_L_X = bf_pinch_rx + BF_L_FOOT_DX
    BF_PINCH_R_TOE_X = X_GAP_LIP + 0.028
    BF_TOE_TRAP_Z = 2.711
    BF_TOE_TRAP_WORLD = Vector((BF_PINCH_R_TOE_X, BF_R_FOOT_Y, BF_TOE_TRAP_Z))
    # Explicit scene IK-target empty locked on the comb-lip catch position for the whole caught window!
    toe_trap_empty = bpy.data.objects.new("B7A_ToeTrap_IKTarget", None)
    toe_trap_empty.empty_display_type = "PLAIN_AXES"
    toe_trap_empty.empty_display_size = 0.08
    toe_trap_empty.location = BF_TOE_TRAP_WORLD.copy()
    scene.collection.objects.link(toe_trap_empty)
    # Left foot plants solidly on 2F TopAccessHatch (past GapEdge 5.1947) during forward lurch, face reaction & yanks!
    BF_L_PLANT_X = spec.X_COMB + 0.625
    BF_L_PLANT_Y = +0.105
    BF_PINCH_L_STEP_Z = modern_step_surface_z_at(STEP_BAREFOOT, T_TOE_PINCH, BF_PINCH_L_X)

    def _cubic_hermite(p0: float, v0: float, p1: float, v1: float, dur: float, dt: float) -> float:
        """Exact C1-continuous cubic Hermite interpolation matching position AND velocity at both endpoints."""
        s = clamp(dt / max(1e-4, dur), 0.0, 1.0)
        s2 = s * s
        s3 = s2 * s
        return (
            (2.0 * s3 - 3.0 * s2 + 1.0) * p0
            + (s3 - 2.0 * s2 + s) * (v0 * dur)
            + (-2.0 * s3 + 3.0 * s2) * p1
            + (s3 - s2) * (v1 * dur)
        )

    # C1-continuous root trajectory waypoints from Tug 3 release -> Backward Stumble Step -> 3 Hops -> Hop 3 Touchdown!
    # At T_TOE_POP, root passes cleanly through `BF_L_PLANT_X` (5.20m) so releasing the left-foot IK pin over 5 frames has ZERO foot teleport!
    _B7A_POP_X = BF_L_PLANT_X - 0.02
    _B7A_POP_Y = 0.052
    _B7A_POP_YAW = 56.0
    _B7A_POP_VX = 0.60
    _B7A_POP_VY = -0.05
    _B7A_POP_VYAW = -28.0

    _B7A_STUM_X = BF_L_PLANT_X + 0.24
    _B7A_STUM_Y = 0.010
    _B7A_STUM_YAW = 44.0
    _B7A_STUM_VX = 0.50
    _B7A_STUM_VY = -0.22
    _B7A_STUM_VYAW = -22.0

    def _b7a_stumble_hop_root(ts: float) -> tuple[float, float, float]:
        """Strictly C1-continuous (rx, ry, yaw) across Tug 3 release -> Stumble Step -> 3 Hops -> Hop 3 Touchdown."""
        t_tug3_mid = T_FACE_END + 0.42
        if ts < T_TOE_POP:
            dur = max(0.05, T_TOE_POP - t_tug3_mid)
            dt = clamp(ts - t_tug3_mid, 0.0, dur)
            rx = _cubic_hermite(bf_pinch_rx + 0.14, 0.0, _B7A_POP_X, _B7A_POP_VX, dur, dt)
            ry = _cubic_hermite(0.044, 0.0, _B7A_POP_Y, _B7A_POP_VY, dur, dt)
            yaw = _cubic_hermite(70.0, 0.0, _B7A_POP_YAW, _B7A_POP_VYAW, dur, dt)
            return rx, ry, yaw
        elif ts < T_HOP_STUMBLE_END:
            dur = max(0.05, T_HOP_STUMBLE_END - T_TOE_POP)
            dt = clamp(ts - T_TOE_POP, 0.0, dur)
            rx = _cubic_hermite(_B7A_POP_X, _B7A_POP_VX, _B7A_STUM_X, _B7A_STUM_VX, dur, dt)
            ry = _cubic_hermite(_B7A_POP_Y, _B7A_POP_VY, _B7A_STUM_Y, _B7A_STUM_VY, dur, dt)
            yaw = _cubic_hermite(_B7A_POP_YAW, _B7A_POP_VYAW, _B7A_STUM_YAW, _B7A_STUM_VYAW, dur, dt)
            return rx, ry, yaw
        else:
            dur = max(0.05, T_HOP_END - T_HOP_STUMBLE_END)
            dt = clamp(ts - T_HOP_STUMBLE_END, 0.0, dur)
            rx = _cubic_hermite(_B7A_STUM_X, _B7A_STUM_VX, BF_HOP_LAND_X, 0.0, dur, dt)
            ry = _cubic_hermite(_B7A_STUM_Y, _B7A_STUM_VY, BF_HOP_LAND_Y, 0.0, dur, dt)
            yaw = _cubic_hermite(_B7A_STUM_YAW, _B7A_STUM_VYAW, BF_SIT_YAW_DEG, 0.0, dur, dt)
            return rx, ry, yaw

    _B7A_SIT_CONTACT_T = T_HOP_END + 0.88 * (T_B7A_SIT_HIT - T_HOP_END)

    # v13: "Hurt-foot hop" hold — right knee points DOWN, right foot tucked up BEHIND (~0.55-0.65m), right hand grips the ankle
    # (quad-stretch style). Natural, readable, never a high kick, and keeps her torso upright so her face stays visible.
    _B7A_QH_THIGH = Euler((math.radians(2.0), 0.0, math.radians(-4.0)), "XZY").to_quaternion().normalized()
    _B7A_QH_KNEE = Euler((math.radians(98.0), 0.0, 0.0), "XYZ").to_quaternion().normalized()
    _B7A_QH_ANKLE = Euler((math.radians(24.0), 0.0, 0.0), "XYZ").to_quaternion().normalized()

    def _quad_hold_right_leg(pose, rig: CharacterRig, w: float, wobble: float = 0.0) -> None:
        if w <= 1e-4:
            return
        for bn_j, q_t in (("右足", _B7A_QH_THIGH), ("右ひざ", _B7A_QH_KNEE), ("右足首", _B7A_QH_ANKLE)):
            pb = rig.find_bone(bn_j)
            if not pb or pb.name not in pose.rotations:
                continue
            q_tt = q_t
            if wobble and bn_j == "右ひざ":
                q_tt = (Euler((math.radians(wobble), 0.0, 0.0), "XYZ").to_quaternion() @ q_t).normalized()
            q_c = pose.rotations[pb.name]
            if q_c.dot(q_tt) < 0.0:
                q_tt = -q_tt
            pose.rotations[pb.name] = q_c.slerp(q_tt, clamp(w, 0.0, 1.0)).normalized()

    _B7A_QH_HAND_OFF = (-0.045, 0.010, 0.075)     # char frame (x=left, y=back, z=up): grip just above/outside the ankle
    _B7A_QH_ELBOW_POLE = (-0.55, 0.85, -0.10)     # right elbow points back & out (natural reach-behind grip)

    def _clamp_right_leg_natural(
        pose,
        rig: CharacterRig,
        *,
        max_hip_flex_deg: float = 64.0,
        min_knee_flex_deg: float = 62.0,
        max_knee_flex_deg: float = 112.0,
    ) -> None:
        """Hard biomechanical clamp on injured right leg during stumble & one-foot hops:
        keeps right knee <= hip height and right foot naturally at ~knee height (<=0.45m), NEVER near chest!"""
        pb_th = rig.find_bone("右足")
        pb_kn = rig.find_bone("右ひざ")
        pb_an = rig.find_bone("右足首")
        if pb_th and pb_th.name in pose.rotations:
            eu = pose.rotations[pb_th.name].to_euler("XZY")
            # In MMD bone-local XZY, negative X = forward thigh flexion; clamp flexion to [-max_hip_flex_deg, +18 deg]
            x_d = max(-max_hip_flex_deg, min(18.0, math.degrees(eu.x)))
            y_d = max(-22.0, min(22.0, math.degrees(eu.y)))
            z_d = max(-24.0, min(10.0, math.degrees(eu.z)))
            q_new = Euler((math.radians(x_d), math.radians(y_d), math.radians(z_d)), "XZY").to_quaternion().normalized()
            if q_new.dot(pose.rotations[pb_th.name]) < 0.0:
                q_new = -q_new
            pose.rotations[pb_th.name] = q_new
        if pb_kn and pb_kn.name in pose.rotations:
            ek = pose.rotations[pb_kn.name].to_euler("XYZ")
            # Positive X = natural knee flexion (shin tucks back/down so foot hangs cleanly at knee height ~0.34-0.44m!)
            kx = max(min_knee_flex_deg, min(max_knee_flex_deg, math.degrees(ek.x)))
            ky = max(-8.0, min(8.0, math.degrees(ek.y)))
            kz = max(-8.0, min(8.0, math.degrees(ek.z)))
            q_kn = Euler((math.radians(kx), math.radians(ky), math.radians(kz)), "XYZ").to_quaternion().normalized()
            if q_kn.dot(pose.rotations[pb_kn.name]) < 0.0:
                q_kn = -q_kn
            pose.rotations[pb_kn.name] = q_kn
        if pb_an and pb_an.name in pose.rotations:
            # Slight relaxed plantarflexion (hurt toe hanging down naturally instead of stiff flexed boot!)
            ea = pose.rotations[pb_an.name].to_euler("XYZ")
            ax = max(-8.0, min(28.0, math.degrees(ea.x)))
            q_an = Euler((math.radians(ax), ea.y * 0.5, ea.z * 0.5), "XYZ").to_quaternion().normalized()
            if q_an.dot(pose.rotations[pb_an.name]) < 0.0:
                q_an = -q_an
            pose.rotations[pb_an.name] = q_an

    def _b7a_step_env_z(ts: float, wx: float) -> float:
        """Bounded non-extrapolating top surface of active steps near GapWarnLip + solid 2F floor past GapEdge.
        Never extrapolates tilted diving steps skyward (prevents any levitation/VZ spikes at pop!)."""
        if wx >= X_GAP_LIP + 0.06:
            return spec.H_FLOOR
        z_best = BF_TOE_TRAP_Z
        td = travel_at(ts)
        for d_i in (-2, -1, 0, 1):
            si = (STEP_BAREFOOT + d_i) % spec.N_STEPS
            smp = spec.sample_gold(si * spec.STEP_PITCH + td)
            alpha = -smp["phi"]
            if abs(alpha) > 0.55:
                continue
            ca, sa = math.cos(alpha), math.sin(alpha)
            cx = smp["x"] + spec.TREAD_CX * ca + spec.Y_AXLE_OFF * sa
            cz = smp["z"] - spec.TREAD_CX * sa + spec.Y_AXLE_OFF * ca
            if (cx - 0.21) <= wx <= (cx + 0.21):
                z_st = cz + clamp(wx - cx, -0.20, 0.20) * (-math.tan(alpha))
                if z_st > z_best:
                    z_best = z_st
        return clamp(z_best, BF_TOE_TRAP_Z, spec.H_FLOOR - spec.STEP_CLEAR_BELOW_FLOOR)

    def barefoot_eval(t: float) -> dict:
        # ==================== PHASE 1: CAREFREE BAREFOOT RIDE -> BIG TOE SLIDES UNDER LIP ====================
        if t < T_TOE_PINCH:
            t_s = clamp(t, t_b7a, T_TOE_PINCH)
            sx, sz, _ = modern_step_world_xz(STEP_BAREFOOT, t_s)
            rx = sx + BF_ROOT_OFFSET_X
            dt = max(0.0, t_s - t_b7a)
            pose = bf_c["relax"].sample(dt * 0.88, loop_mode="loop", loop_fade_sec=0.50)
            w_pre = smoothstep(T_TOE_PINCH - 0.55, T_TOE_PINCH, t_s)
            w_jam = smoothstep(T_TOE_PINCH - 0.14, T_TOE_PINCH, t_s)
            if w_jam > 0.0:
                p_st0 = bf_c["stumble"].sample(0.42, loop_mode="clamp")
                pose = blend_poses(pose, p_st0, w_jam * 0.30)
            apply_additive_arm_rotations(
                pose, hu_tao_bf,
                {
                    "上半身": (-3.0 * (1.0 - w_pre) + math.sin(dt * 2.4) * 2.2, math.sin(dt * 1.6) * 3.5 * (1.0 - w_pre), 0.0),
                    "頭": (-4.0 * (1.0 - w_pre) + math.sin(dt * 2.0) * 3.0, math.sin(dt * 1.4) * 8.0 * (1.0 - w_pre), 0.0),
                },
                weight=1.0,
            )
            lx = rx + BF_L_FOOT_DX
            r_toe_x = lerp(rx + BF_R_TOE_IDLE_DX, BF_PINCH_R_TOE_X, smoothstep(T_TOE_PINCH - 0.45, T_TOE_PINCH, t_s))
            surf_fn_cur = (lambda wx, _wy, ts=t_s: modern_step_surface_z_at(STEP_BAREFOOT, ts, wx))
            z_r_step = surf_fn_cur(r_toe_x, BF_R_FOOT_Y)
            w_under = smoothstep(T_TOE_PINCH - 0.20, T_TOE_PINCH, t_s)
            r_toe_z = lerp(z_r_step, BF_TOE_TRAP_Z, w_under)
            return {
                "root_x": rx, "root_y": 0.0, "root_z": sz,
                "yaw_deg": 90.0, "pose": pose, "clip_id": "b7a_ride",
                "hand_pose": "open_expressive" if w_jam > 0.35 else "relaxed",
                "ground_mode": "feet",
                "surface_z_fn": surf_fn_cur,
                "pin_left_world": Vector((lx, BF_L_FOOT_Y, surf_fn_cur(lx, BF_L_FOOT_Y))),
                "pin_right_world": Vector((r_toe_x, BF_R_FOOT_Y, r_toe_z)),
                "pin_right_is_toe": True,
                "pin_right_snap_sole": (w_under < 0.05),
                "pin_weight": 1.0, "pin_align_slope": (w_under < 0.15),
                "pin_right_pitch_deg": 3.5 * w_under,
                "allow_ik_below_surface": (w_under > 0.05),
                "living_weight": 0.85 * (1.0 - 0.6 * w_jam),
            }

        # ==================== PHASE 2A: FOOT CLOSE-UP HOLD (1.20s) — CATCH LURCH + TUG 1 RIGHT IN FOOT SHOT! ====================
        elif t < T_FOOT_HOLD_END:
            dt = clamp(t - T_TOE_PINCH, 0.0, max(0.05, T_FOOT_HOLD_END - T_TOE_PINCH))
            dur = max(0.05, T_FOOT_HOLD_END - T_TOE_PINCH)
            u = dt / dur
            # First 0.48s (u: 0..0.40): escalator carries hips forward while bare right big toe stays HARD-PINNED under GapWarnLip
            # and LEFT foot steps cleanly off moving step onto solid 2F marble (`BF_L_PLANT_X`).
            # Next 0.72s (u: 0.40..1.00): TUG 1 right inside the foot close-up shot — right ankle & calf pull taut against the yellow lip!
            u_lurch = smoothstep(0.0, 0.40, u)
            u_t1 = smoothstep(0.42, 0.98, u)
            tug1 = math.sin(u_t1 * math.pi)
            rx = lerp(bf_pinch_rx, bf_pinch_rx + 0.18, u_lurch) - 0.12 * tug1
            ry = 0.036 * u_lurch + 0.014 * tug1
            yaw = lerp(90.0, 82.0, smoothstep(0.10, 0.60, u)) - 4.0 * tug1

            u_step = smoothstep(0.0, 0.36, u)
            l_x = lerp(BF_PINCH_L_X, BF_L_PLANT_X, u_step)
            l_y = lerp(BF_L_FOOT_Y, BF_L_PLANT_Y, u_step)
            l_arc_z = math.sin(u_step * math.pi) * 0.075 if (0.0 < u_step < 1.0) else 0.0
            l_base_z = lerp(BF_PINCH_L_STEP_Z + 0.004, spec.H_FLOOR, smoothstep(0.18, 0.36, u))
            l_world = Vector((l_x, l_y, l_base_z + l_arc_z))

            # Layered real mocap: smooth entry from ride -> stumble -> low-foot tug effort (NO premature face double-take yet!)
            p_lk = bf_c["look"].sample(((T_TOE_PINCH - t_b7a) * 0.82) % 3.2, loop_mode="loop", loop_fade_sec=0.50)
            p_st = bf_c["stumble"].sample(0.42 + dt * 0.45, loop_mode="clamp")
            p_tg = bf_c["tug"].sample(min(0.48, 0.06 + max(0.0, dt - 0.45) * 0.52), loop_mode="clamp")
            pose = blend_poses(p_lk, p_st, lerp(0.30, 1.0, smoothstep(0.0, 0.16, u)))
            pose = blend_poses(pose, p_tg, smoothstep(0.36, 0.62, u) * 0.65)

            lurch_wave = math.sin(clamp(u / 0.44, 0.0, 1.0) * math.pi)
            arm_bal = smoothstep(0.05, 0.32, u)
            look_dn = smoothstep(0.28, 0.58, u)
            apply_additive_arm_rotations(
                pose, hu_tao_bf,
                {
                    "上半身": (18.0 * lurch_wave - 14.0 * tug1 + 6.0 * look_dn * (1.0 - tug1), -4.0 * lurch_wave + 5.0 * tug1, 0.0),
                    "上半身2": (8.0 * lurch_wave - 8.0 * tug1, 0.0, 0.0),
                    "左腕": (-6.0 * arm_bal + 12.0 * tug1, -46.0 * arm_bal, -8.0 * arm_bal),
                    "右腕": (-6.0 * arm_bal + 14.0 * tug1, +46.0 * arm_bal, +8.0 * arm_bal),
                    "左ひじ": (-20.0 * arm_bal - 24.0 * tug1, 0.0, 0.0),
                    "右ひじ": (-20.0 * arm_bal - 28.0 * tug1, 0.0, 0.0),
                    "首": (14.0 * look_dn, 0.0, 0.0),
                    "頭": (26.0 * look_dn - 6.0 * tug1, math.sin(dt * 8.0) * 3.0 * tug1, 0.0),
                },
                weight=1.0,
            )
            r_pitch = lerp(3.5, 13.5, u_lurch) - 6.0 * tug1
            return {
                "root_x": rx, "root_y": ry, "root_z": spec.H_FLOOR - 0.05,
                "hip_offset_z": -0.055 * u_lurch - 0.032 * tug1,
                "yaw_deg": yaw, "pose": pose, "clip_id": "b7a_caught",
                "hand_pose": "fist" if tug1 > 0.35 else "open_expressive",
                "ground_mode": "feet",
                "surface_z_fn": (lambda wx, _wy, ts=t: _b7a_step_env_z(ts, wx)),
                "pin_left_world": l_world,
                "pin_left_snap_sole": (u_step >= 0.92),
                "pin_right_world": BF_TOE_TRAP_WORLD,
                "pin_right_is_toe": True,
                "pin_right_snap_sole": False,
                "pin_weight": 1.0,
                "pin_align_slope": False,
                "pin_right_pitch_deg": r_pitch,
                "allow_ik_below_surface": True,
                "enforce_rom": False,
                "living_weight": 0.22,
                "fluid_stiffness": 1.45,
            }

        # ==================== PHASE 2B: CAMERA TILTS UP (0.30s) -> FACE DOUBLE-TAKE & SCREAM REACTION (0.90s)! ====================
        elif t < T_FACE_END:
            dt_phase = clamp(t - T_FOOT_HOLD_END, 0.0, max(0.05, T_FACE_END - T_FOOT_HOLD_END))
            u_tilt = clamp((t - T_FOOT_HOLD_END) / max(0.05, T_FACE_ARRIVE - T_FOOT_HOLD_END), 0.0, 1.0)
            u_face = clamp((t - T_FACE_ARRIVE) / max(0.05, T_FACE_END - T_FACE_ARRIVE), 0.0, 1.0)

            # Face double-take & scream START RIGHT WHEN CAMERA ARRIVES AT HER FACE (`T_FACE_ARRIVE`) — NOT BEFORE!
            w_dt = smoothstep(0.0, 0.24, u_face)       # Crisp anime double-take snap-up!
            w_hold = w_dt * (1.0 - smoothstep(0.34, 0.50, u_face))  # Short comedic realization hold beat!
            w_scream = smoothstep(0.36, 0.56, u_face)  # Full panic scream + wide balance arm flail!
            w_settle = smoothstep(0.84, 1.00, u_face)

            rx = lerp(bf_pinch_rx + 0.18, bf_pinch_rx + 0.16, smoothstep(0.0, 1.0, u_face)) - 0.025 * w_scream * (1.0 - w_settle)
            ry = lerp(0.036, 0.042, smoothstep(0.0, 1.0, u_face))
            yaw = lerp(82.0, 74.0, smoothstep(0.0, 1.0, u_tilt)) - 6.0 * w_dt + 6.0 * w_settle

            # Base mocap: `tug` + `stumble` + `fear_u` (NO face-blocking `Surprised.vrma` sleeves over her face!)
            p_st = bf_c["stumble"].sample(0.96, loop_mode="clamp")
            p_tg = bf_c["tug"].sample(0.45, loop_mode="clamp")
            p_fr = bf_c["fear_u"].sample(max(0.0, t - T_FACE_ARRIVE) * 1.10, loop_mode="loop", loop_fade_sec=0.30)
            pose = blend_poses(p_st, p_tg, 0.65 + 0.15 * w_settle)
            pose = layer_upper_body(pose, p_fr, hu_tao_bf, weight=0.38 * w_scream)

            # Wide expressive balance arms kept BELOW chin height so her shocked/screaming face stays 100% UNOBSTRUCTED!
            tremble = math.sin(dt_phase * 40.0) * 1.8 * w_hold
            flail_l = math.sin(dt_phase * 18.0) * 16.0 * w_scream * (1.0 - 0.5 * w_settle)
            flail_r = math.sin(dt_phase * 18.0 + 2.2) * 16.0 * w_scream * (1.0 - 0.5 * w_settle)
            look_dn_rem = 1.0 - w_dt
            apply_additive_arm_rotations(
                pose, hu_tao_bf,
                {
                    "上半身": (6.0 * look_dn_rem - 10.0 * w_dt + math.sin(dt_phase * 12.0) * 3.5 * w_scream, -4.0 * w_dt, 3.0 * math.sin(dt_phase * 10.0) * w_scream),
                    "上半身2": (-5.0 * w_dt - 3.0 * w_scream, 0.0, -4.0 * w_hold),
                    "左肩": (0.0, -8.0 * w_dt, 0.0),
                    "右肩": (0.0, +8.0 * w_dt, 0.0),
                    "左腕": (-6.0 * look_dn_rem + 4.0 * w_dt, -46.0 - 10.0 * w_dt + flail_l, -8.0),
                    "右腕": (-6.0 * look_dn_rem + 4.0 * w_dt, +46.0 + 10.0 * w_dt + flail_r, +8.0),
                    "左ひじ": (-20.0 - 10.0 * w_scream - flail_l * 0.4, 0.0, 0.0),
                    "右ひじ": (-20.0 - 10.0 * w_scream - flail_r * 0.4, 0.0, 0.0),
                    "首": (14.0 * look_dn_rem - 6.0 * w_dt, -10.0 * w_dt + tremble, 0.0),
                    "頭": (26.0 * look_dn_rem - 10.0 * w_dt + math.sin(dt_phase * 15.0) * 4.0 * w_scream, -22.0 * w_dt + tremble * 1.3 + math.sin(dt_phase * 13.0) * 5.0 * w_scream, 5.0 * w_dt),
                },
                weight=1.0,
            )
            return {
                "root_x": rx, "root_y": ry, "root_z": spec.H_FLOOR - 0.05,
                "hip_offset_z": lerp(-0.055, -0.060, smoothstep(0.0, 1.0, u_face)),
                "yaw_deg": yaw, "pose": pose, "clip_id": "b7a_caught",
                "hand_pose": "open_expressive",
                "ground_mode": "feet",
                "surface_z_fn": (lambda wx, _wy, ts=t: _b7a_step_env_z(ts, wx)),
                "pin_left_world": Vector((BF_L_PLANT_X, BF_L_PLANT_Y, spec.H_FLOOR)),
                "pin_left_snap_sole": True,
                "pin_right_world": BF_TOE_TRAP_WORLD,
                "pin_right_is_toe": True,
                "pin_right_snap_sole": False,
                "pin_weight": 1.0,
                "pin_align_slope": False,
                "pin_right_pitch_deg": lerp(13.5, 13.0, smoothstep(0.0, 1.0, u_face)),
                "allow_ik_below_surface": True,
                "enforce_rom": False,
                "living_weight": 0.22,
                "fluid_stiffness": 1.45,
            }

        # ==================== PHASE 2C: TUGS 2 & 3 -> 5-FRAME WEIGHTED IK RELEASE & 0.36s CROSSFADE! ====================
        elif t < T_TOE_POP:
            dt = clamp(t - T_FACE_END, 0.0, max(0.05, T_TOE_POP - T_FACE_END))
            dur = max(0.05, T_TOE_POP - T_FACE_END)
            u = dt / dur

            # Tug 2 (0.00..0.42s): crisp backward weight-shift yank.
            # Tug 3 (0.42..0.82s): all-out yank carrying C1-continuous momentum across BF_L_PLANT into the stumble step!
            t_tug3 = 0.42
            if dt < t_tug3:
                u2 = smoothstep(0.0, 1.0, dt / t_tug3)
                pull = 0.86 * math.sin(u2 * math.pi)
                rx = lerp(bf_pinch_rx + 0.16, bf_pinch_rx + 0.14, u2) - 0.10 * pull
                ry = lerp(0.042, 0.044, u2) + 0.022 * pull
                yaw = lerp(74.0, 70.0, u2) - 10.0 * pull
            else:
                u3 = clamp((dt - t_tug3) / max(0.05, dur - t_tug3), 0.0, 1.0)
                pull = math.sin(clamp(u3 / 0.85, 0.0, 1.0) * math.pi) * 0.95 + smoothstep(0.55, 1.0, u3) * 0.20
                rx, ry, yaw = _b7a_stumble_hop_root(t)

            # v13: softer weighted toe-pin IK release (~9 frames) — no 13cm/frame right-foot pop!
            w_pin_r = 1.0 - smoothstep(T_TOE_POP - 0.20, T_TOE_POP + 0.10, t)
            # Continuous 0.36s crossfade from `tug` directly into `hop_l` (`T_TOE_POP - 0.14s .. T_TOE_POP + 0.22s`)!
            w_xf = smoothstep(T_TOE_POP - 0.14, T_TOE_POP + 0.22, t)

            p_tug = bf_c["tug"].sample(min(0.95, 0.45 + dt * 0.62), loop_mode="clamp")
            p_fr = bf_c["fear_u"].sample(dt * 1.15, loop_mode="loop", loop_fade_sec=0.30)
            pose = layer_upper_body(p_tug, p_fr, hu_tao_bf, weight=0.30 * (1.0 - w_xf))
            if w_xf > 0.0:
                p_hop0 = bf_c["hop_l"].sample(0.27, loop_mode="clamp")
                p_hop0.hip_delta.x = 0.0
                p_hop0.hip_delta.y = 0.0
                _clamp_right_leg_natural(p_hop0, hu_tao_bf, max_hip_flex_deg=54.0, min_knee_flex_deg=74.0)
                pose = blend_poses(pose, p_hop0, w_xf)

            w_effort = 1.0 - w_xf
            apply_additive_arm_rotations(
                pose, hu_tao_bf,
                {
                    "上半身": (-20.0 * pull * w_effort + 6.0 * w_xf, 6.0 * pull * w_effort, -6.0 * pull * w_effort),
                    "上半身2": (-10.0 * pull * w_effort, 0.0, 0.0),
                    "左腕": (16.0 * pull * w_effort - 8.0 * (1.0 - pull * w_effort), -46.0 - 8.0 * w_xf, -8.0 * w_effort),
                    "右腕": (18.0 * pull * w_effort - 8.0 * (1.0 - pull * w_effort), +46.0 + 8.0 * w_xf, +8.0 * w_effort),
                    "左ひじ": (-44.0 * pull * w_effort - 18.0, 0.0, 0.0),
                    "右ひじ": (-48.0 * pull * w_effort - 18.0, 0.0, 0.0),
                    "首": (-6.0 * pull * w_effort + 4.0 * w_xf, -8.0 * w_effort, 0.0),
                    "頭": (-8.0 * pull * w_effort + 10.0 * w_xf, -14.0 * w_effort + math.sin(dt * 16.0) * 5.0 * w_effort, 0.0),
                },
                weight=1.0,
            )
            r_pitch = lerp(13.0, 6.0, clamp(pull, 0.0, 1.0)) * w_pin_r
            return {
                "root_x": rx, "root_y": ry, "root_z": spec.H_FLOOR - 0.05 * (1.0 - w_xf),
                "hip_offset_z": lerp(-0.060, -0.088, clamp(pull, 0.0, 1.0)) * (1.0 - w_xf),
                "yaw_deg": yaw, "pose": pose, "clip_id": "b7a_caught",
                "hand_pose": "fist" if (pull > 0.40 and w_xf < 0.35) else "open_expressive",
                "ground_mode": "feet",
                "max_z_step": 0.045,
                "surface_z_fn": (lambda wx, _wy, ts=t: _b7a_step_env_z(ts, wx)),
                "pin_left_world": Vector((BF_L_PLANT_X, BF_L_PLANT_Y, spec.H_FLOOR)),
                "pin_left_snap_sole": True,
                "pin_right_world": BF_TOE_TRAP_WORLD if w_pin_r > 0.01 else None,
                "pin_right_is_toe": True,
                "pin_right_snap_sole": False,
                "pin_left_weight": 1.0,
                "pin_right_weight": w_pin_r,
                "pin_align_slope": False,
                "pin_right_pitch_deg": r_pitch,
                "allow_ik_below_surface": (w_pin_r > 0.30),
                "enforce_rom": False,
                "living_weight": 0.16,
                "fluid_stiffness": 1.45,
            }

        # ==================== PHASE 3A: SMOOTH POP-FREE BACKWARD STUMBLE STEP (C1 ROOT + 0.36s CROSSFADE!) ====================
        elif t < T_HOP_STUMBLE_END:
            dt = clamp(t - T_TOE_POP, 0.0, max(0.05, T_HOP_STUMBLE_END - T_TOE_POP))
            dur = max(0.05, T_HOP_STUMBLE_END - T_TOE_POP)
            u = dt / dur
            rx, ry, yaw = _b7a_stumble_hop_root(t)

            # Finish weighted 5-frame IK release on BOTH right toe (smooth tail to 0) AND planted left foot (`0..0.18s`)
            # while root passes cleanly over `BF_L_PLANT_X` -> ZERO 21cm left-foot teleport & ZERO right-foot yoyo!
            w_pin_r = 1.0 - smoothstep(T_TOE_POP - 0.20, T_TOE_POP + 0.10, t)
            w_pin_l = 1.0 - smoothstep(0.0, 0.18, dt)
            # v13: right foot tucks up behind & right hand reaches back to grip the ankle as she recovers into the hops
            # Both ramps reach exactly 1.0 at T_HOP_STUMBLE_END (Phase 3B holds 1.0) -> no 35deg/frame arm pop at the boundary.
            w_qh = smoothstep(T_TOE_POP + 0.04, T_HOP_STUMBLE_END, t)
            w_grip = smoothstep(T_TOE_POP + 0.10, T_HOP_STUMBLE_END, t)
            # Finish continuous 0.36s crossfade `tug -> hop_l(0.27)` smoothly (NO downward dip into stumble_walk!)
            w_xf = smoothstep(T_TOE_POP - 0.14, T_TOE_POP + 0.22, t)

            p_tug = bf_c["tug"].sample(0.95, loop_mode="clamp")
            p_hop0 = bf_c["hop_l"].sample(0.27, loop_mode="clamp")
            p_hop0.hip_delta.x = 0.0
            p_hop0.hip_delta.y = 0.0
            _clamp_right_leg_natural(p_hop0, hu_tao_bf, max_hip_flex_deg=54.0, min_knee_flex_deg=74.0)
            pose = blend_poses(p_tug, p_hop0, w_xf)
            pose.hip_delta.x = 0.0
            pose.hip_delta.y = 0.0
            if w_xf > 0.35:
                _clamp_right_leg_natural(pose, hu_tao_bf, max_hip_flex_deg=54.0, min_knee_flex_deg=74.0)
            _quad_hold_right_leg(pose, hu_tao_bf, w_qh)

            # Stumble balance wave with arms flung WIDE OUT & torso upright (face stays readable, no hat-over-face head drop)
            recoil_wave = math.sin(u * math.pi)
            apply_additive_arm_rotations(
                pose, hu_tao_bf,
                {
                    "上半身": (6.0 + 5.0 * recoil_wave, -6.0 * recoil_wave, 0.0),
                    "左腕": (-8.0, -54.0 - 4.0 * recoil_wave, 0.0),
                    "右腕": (-8.0, +54.0 + 4.0 * recoil_wave, 0.0),
                    "左ひじ": (-18.0, 0.0, 0.0),
                    "右ひじ": (-20.0, 0.0, 0.0),
                    "首": (0.0, -4.0 * (1.0 - u), 0.0),
                    "頭": (2.0, -6.0 * (1.0 - u), 0.0),
                },
                weight=1.0,
            )
            return {
                "root_x": rx, "root_y": ry, "root_z": spec.H_FLOOR,
                "hip_offset_z": lerp(-0.025, 0.0, smoothstep(0.0, 0.55, u)) * (1.0 - w_xf),
                "yaw_deg": yaw, "pose": pose, "clip_id": "b7a_caught",
                "hand_pose": "open_expressive",
                "ground_mode": "feet",
                "air_lift": math.sin(clamp((u - 0.35) / 0.65, 0.0, 1.0) * math.pi) * 0.020,
                "use_clip_air": False,
                "auto_foot_lock": False,
                "max_z_step": 0.045,
                "surface_z_fn": flat_upper_surface_fn,
                "pin_left_world": Vector((BF_L_PLANT_X, BF_L_PLANT_Y, spec.H_FLOOR)) if w_pin_l > 0.01 else None,
                "pin_left_snap_sole": True,
                "pin_left_weight": w_pin_l,
                "pin_right_world": BF_TOE_TRAP_WORLD if w_pin_r > 0.01 else None,
                "pin_right_is_toe": True,
                "pin_right_snap_sole": False,
                "pin_right_weight": w_pin_r,
                "pin_align_slope": False,
                "allow_ik_below_surface": (w_pin_r > 0.30),
                "pin_right_hand_bone": "右足首" if w_grip > 0.01 else None,
                "pin_right_hand_weight": w_grip,
                "pin_right_hand_offset": _B7A_QH_HAND_OFF,
                "pin_right_elbow_pole_local": _B7A_QH_ELBOW_POLE,
                "enforce_rom": False,
                "living_weight": 0.16,
                "fluid_stiffness": 1.38,
            }

        # ==================== PHASE 3B: 3 SMALL NATURAL ONE-FOOT HOPS ON LEFT FOOT (ENDING FLUSH AT LEFT-FOOT TOUCHDOWN!) ====================
        elif t < T_HOP_END:
            dt = clamp(t - T_HOP_STUMBLE_END, 0.0, max(0.05, T_HOP_END - T_HOP_STUMBLE_END))
            dur = max(0.05, T_HOP_END - T_HOP_STUMBLE_END)
            u = dt / dur
            # Ends cleanly on raw t_clip=1.73s (`air=0.000`, left foot planted squarely under pelvis -> 0.0mm pop into sit!)
            t_clip = 0.27 + u * 1.46
            pose = bf_c["hop_l"].sample(t_clip, loop_mode="clamp")
            pose.hip_delta.x = 0.0
            pose.hip_delta.y = 0.0
            _clamp_right_leg_natural(pose, hu_tao_bf, max_hip_flex_deg=54.0, min_knee_flex_deg=74.0, max_knee_flex_deg=110.0)
            hop_bob = math.sin(u * 3.0 * 2.0 * math.pi)
            # v13: right foot held up BEHIND her by the right hand for all 3 hops (small knee wobble = she's clutching it while bouncing)
            _quad_hold_right_leg(pose, hu_tao_bf, 1.0, wobble=4.0 * hop_bob)

            rx, ry, yaw = _b7a_stumble_hop_root(t)
            # Taper air_lift cleanly to 0 right into Hop 3 touchdown (`u >= 0.90`)
            hop_air = clamp(pose.foot_air_z * 0.55, 0.0, 0.068) * (1.0 - smoothstep(0.86, 0.98, u))

            # Upright hurt-foot hop: LEFT arm flails out for balance, RIGHT hand grips the ankle behind (IK), face up & readable
            w_bal = 1.0 - smoothstep(0.82, 1.00, u)
            hop_bob = hop_bob * w_bal
            apply_additive_arm_rotations(
                pose, hu_tao_bf,
                {
                    "上半身": (9.0 * w_bal + hop_bob * 2.5, hop_bob * 3.5, -3.0 * w_bal),
                    "左腕": (-8.0 * w_bal + hop_bob * 6.0, -58.0 * w_bal - hop_bob * 14.0, 0.0),
                    "左ひじ": (-22.0 * w_bal + hop_bob * 10.0, 0.0, 0.0),
                    "首": (-2.0 * w_bal, -6.0 * w_bal, 0.0),
                    "頭": (-3.0 * w_bal + hop_bob * 2.0, -10.0 * w_bal + math.sin(dt * 8.0) * 4.0 * w_bal, 0.0),
                },
                weight=1.0,
            )
            # Smoothly engage left-foot IK lock on Hop 3 touchdown (`u: 0.90..1.00`, ~4 frames) right onto `BF_L_SIT_LOCK`!
            w_lock_l = smoothstep(0.90, 1.00, u)
            return {
                "root_x": rx, "root_y": ry, "root_z": spec.H_FLOOR,
                "yaw_deg": yaw, "pose": pose, "clip_id": "b7a_caught",
                "ground_mode": "feet",
                "air_lift": hop_air,
                "use_clip_air": False,
                "auto_foot_lock": False,
                "max_z_step": 0.045,
                "surface_z_fn": flat_upper_surface_fn,
                "pin_left_world": BF_L_SIT_LOCK if w_lock_l > 0.01 else None,
                "pin_left_snap_sole": True,
                "pin_left_weight": w_lock_l,
                "pin_align_slope": False,
                "pin_right_hand_bone": "右足首",
                "pin_right_hand_weight": 1.0,
                "pin_right_hand_offset": _B7A_QH_HAND_OFF,
                "pin_right_elbow_pole_local": _B7A_QH_ELBOW_POLE,
                "hand_pose": "fist",
                "enforce_rom": False,
                "living_weight": 0.14,
                "fluid_stiffness": 1.35,
            }

        # ==================== PHASE 3C: NATURAL 2-STAGE KNEE-BUCKLE COLLAPSE -> SEATED FLOOR DROP (ZERO AWKWARD HOVER!) ====================
        elif t < T_B7A_SIT_HIT:
            dt = clamp(t - T_HOP_END, 0.0, max(0.05, T_B7A_SIT_HIT - T_HOP_END))
            dur = max(0.05, T_B7A_SIT_HIT - T_HOP_END)
            u = dt / dur

            # Stage 1 (u: 0..0.38): Lose balance on left ankle -> knee buckles downward, right leg releases cleanly outward-forward
            # Stage 2 (u: 0.38..0.86): Crisp real-gravity butt-drop onto 2F marble as hands brace & sweep to clutch sore toe!
            # Stage 3 (u: 0.86..1.00): Cushioned butt contact bounce settling flush into sit_lap(0.0)!
            p_h_end = bf_c["hop_l"].sample(1.73, loop_mode="clamp")
            p_h_end.hip_delta.x = 0.0
            p_h_end.hip_delta.y = 0.0
            _clamp_right_leg_natural(p_h_end, hu_tao_bf, max_hip_flex_deg=54.0, min_knee_flex_deg=74.0, max_knee_flex_deg=110.0)
            # Release the behind-back quad hold smoothly in the first 35% so right leg swings cleanly OUTWARD-FORWARD (never through left leg!)
            w_qh_rel = 1.0 - smoothstep(0.0, 0.36, u)
            if w_qh_rel > 0.01:
                _quad_hold_right_leg(p_h_end, hu_tao_bf, w_qh_rel)

            p_lap0 = bf_c["sit_lap"].sample(0.0, loop_mode="clamp")
            p_lap0.hip_delta.x = 0.0
            p_lap0.hip_delta.y = 0.0

            # Accelerating gravity drop curve (s_d**1.90) so pelvis drops cleanly with real weight instead of mid-air frog-squat hover!
            s_d = clamp(u / 0.84, 0.0, 1.0)
            w_sit_upper = smoothstep(0.08, 0.92, s_d)
            w_sit_legs = smoothstep(0.18, 0.96, s_d)
            u_grav = s_d ** 1.90
            pose = blend_poses(p_h_end, p_lap0, w_sit_legs)
            pose = layer_upper_body(pose, p_lap0, hu_tao_bf, weight=w_sit_upper)
            pose.hip_delta.x = 0.0
            pose.hip_delta.y = 0.0
            pose.hip_delta.z = lerp(p_h_end.hip_delta.z, p_lap0.hip_delta.z, u_grav)

            # Root glides smoothly back-and-down toward seated floor spot behind planted left foot
            u_rxy = smoothstep(0.0, 1.0, s_d)
            rx = lerp(BF_HOP_LAND_X, BF_SIT_X, u_rxy)
            ry = lerp(BF_HOP_LAND_Y, BF_SIT_Y, u_rxy)
            yaw = BF_SIT_YAW_DEG

            # Knee-buckle & outward right-thigh swing arc during transition (`w_arc`) + left-hand floor catch brace (`w_brace`)!
            w_arc = math.sin(clamp(u / 0.72, 0.0, 1.0) * math.pi)
            w_brace = math.sin(clamp((u - 0.10) / 0.74, 0.0, 1.0) * math.pi) if u > 0.10 else 0.0
            dt_b = max(0.0, t - _B7A_SIT_CONTACT_T)
            bounce = (math.exp(-dt_b * 12.0) * math.sin(dt_b * (math.pi / 0.12))) if (t >= _B7A_SIT_CONTACT_T and dt_b < 0.24) else 0.0
            apply_additive_arm_rotations(
                pose, hu_tao_bf,
                {
                    # Slight backward-balance lean as knee buckles, then crisp forward-curl toward sore foot upon landing!
                    "上半身": (-10.0 * w_arc + 12.0 * w_brace + 4.0 * bounce, -6.0 * w_arc, 0.0),
                    # Swing right thigh slightly outward during un-tuck so right calf NEVER passes through left shin!
                    "右足": (0.0, 0.0, +16.0 * w_arc),
                    # Left hand reaches down-back to cushion fall; right hand sweeps clear outside thigh to grab sore foot!
                    "左腕": (28.0 * w_brace, -48.0 * w_brace - 18.0 * w_sit_upper, +16.0 * w_brace + 10.0 * w_sit_upper),
                    "右腕": (18.0 * w_brace, +44.0 * w_brace + 18.0 * w_sit_upper, -16.0 * w_brace - 10.0 * w_sit_upper),
                    "左ひじ": (-20.0 * w_brace - 10.0 * w_sit_upper, 0.0, 0.0),
                    "右ひじ": (-22.0 * w_brace - 10.0 * w_sit_upper, 0.0, 0.0),
                    "頭": (8.0 * w_brace + 5.0 * bounce, -6.0 * w_arc, 0.0),
                },
                weight=1.0,
            )

            # Smoothly release left-foot IK pin during sit-down (`u: 0.35..0.78`) so her seated bare left foot NEVER bends unnaturally!
            w_pin_l = 1.0 - smoothstep(0.35, 0.78, u)
            w_grip = 1.0 - smoothstep(0.0, 0.28, u)
            # Smoothly shift from feet grounding -> fullbody grounding along real-gravity descent (prevents hovering!)
            fb_blend_sit = smoothstep(0.32, 0.82, s_d)
            return {
                "root_x": rx, "root_y": ry, "root_z": spec.H_FLOOR,
                "yaw_deg": yaw, "pose": pose, "clip_id": "b7a_caught",
                "hand_pose": "fist" if w_grip > 0.5 else "open_expressive",
                "pin_right_hand_bone": "右足首" if w_grip > 0.01 else None,
                "pin_right_hand_weight": w_grip,
                "pin_right_hand_offset": _B7A_QH_HAND_OFF,
                "pin_right_elbow_pole_local": _B7A_QH_ELBOW_POLE,
                "ground_mode": "feet_to_fullbody",
                "fullbody_blend": fb_blend_sit,
                "air_lift": max(0.0, 0.014 * bounce),
                "use_clip_air": False,
                "auto_foot_lock": False,
                "max_z_step": 0.065,
                "pin_left_world": BF_L_SIT_LOCK if w_pin_l > 0.01 else None,
                "pin_left_snap_sole": (w_pin_l > 0.30),
                "pin_left_weight": w_pin_l,
                "pin_align_slope": False,
                "enforce_rom": False,
                "surface_z_fn": flat_upper_surface_fn,
                "living_weight": 0.12,
                "fluid_stiffness": 1.38,
            }

        # ==================== PHASE 4: EXPRESSIVE SEATED PAIN ACTING — CLUTCHING & RUBBING THROBBING BARE TOE IN AGONY! ====================
        else:
            dt_sit = max(0.0, t - T_B7A_SIT_HIT)
            p_lap = bf_c["sit_lap"].sample(min(bf_c["sit_lap"].duration, dt_sit * 1.05), loop_mode="clamp")
            p_lap.hip_delta.x = 0.0
            p_lap.hip_delta.y = 0.0
            # Relax both bare ankles naturally in sit_lap (NO forced left-foot floor pin that bent her ankle sideways!)
            pb_la = hu_tao_bf.find_bone("左足首")
            if pb_la and pb_la.name in p_lap.rotations:
                ela = p_lap.rotations[pb_la.name].to_euler("XYZ")
                ela.x = math.radians(clamp(math.degrees(ela.x), -14.0, 20.0))
                ela.y = math.radians(clamp(math.degrees(ela.y), -10.0, 10.0))
                ela.z = math.radians(clamp(math.degrees(ela.z), -10.0, 10.0))
                qla = ela.to_quaternion().normalized()
                if qla.dot(p_lap.rotations[pb_la.name]) < 0.0:
                    qla = -qla
                p_lap.rotations[pb_la.name] = qla
            dt_b = max(0.0, t - _B7A_SIT_CONTACT_T)
            bounce = (math.exp(-dt_b * 12.0) * math.sin(dt_b * (math.pi / 0.12))) if dt_b < 0.24 else 0.0
            # Expressive throbbing-toe pain acting: hunched shoulders, rapid pained torso rocking, grimacing head shakes, & foot clutching!
            w_pain = smoothstep(0.0, 0.16, dt_sit)
            wince_rock = math.sin(dt_sit * 7.8) * 7.5 * w_pain
            shudder = math.sin(dt_sit * 14.5) * 2.8 * w_pain
            apply_additive_arm_rotations(
                p_lap, hu_tao_bf,
                {
                    "上半身": (7.5 * w_pain + wince_rock * 0.65 + 3.5 * bounce, math.sin(dt_sit * 5.2) * 3.8 * w_pain, shudder),
                    "上半身2": (4.0 * w_pain + wince_rock * 0.35, 0.0, -shudder * 0.5),
                    "左肩": (0.0, -6.0 * w_pain, 6.0 * w_pain),
                    "右肩": (0.0, +6.0 * w_pain, -6.0 * w_pain),
                    # MMD bone convention: +Z on 左腕 / -Z on 右腕 abducts arms cleanly WIDE OUTSIDE her knees (ZERO thigh clipping!)
                    "左腕": (-18.0 * w_pain + math.sin(dt_sit * 8.5) * 3.0 * w_pain, -24.0 * w_pain, +30.0 * w_pain),
                    "右腕": (-18.0 * w_pain + math.cos(dt_sit * 8.5) * 3.0 * w_pain, +24.0 * w_pain, -30.0 * w_pain),
                    "左ひじ": (-24.0 - math.sin(dt_sit * 9.0) * 4.5 * w_pain, 0.0, 0.0),
                    "右ひじ": (-24.0 - math.cos(dt_sit * 9.0) * 4.5 * w_pain, 0.0, 0.0),
                    "首": (2.0 * w_pain, math.sin(dt_sit * 6.5) * 8.0 * w_pain, 0.0),
                    "頭": (-4.0 * w_pain + math.sin(dt_sit * 7.8) * 5.0 * w_pain + 4.0 * bounce, math.sin(dt_sit * 9.2) * 14.0 * w_pain, math.cos(dt_sit * 6.0) * 5.5 * w_pain),
                },
                weight=1.0,
            )
            return {
                "root_x": BF_SIT_X,
                "root_y": BF_SIT_Y,
                "root_z": spec.H_FLOOR,
                "yaw_deg": BF_SIT_YAW_DEG,
                "pose": p_lap,
                "clip_id": "b7a_caught",
                "hand_pose": "fist",
                "ground_mode": "fullbody",
                "air_lift": max(0.0, 0.012 * bounce),
                "max_z_step": 0.052,
                "use_clip_air": False,
                "pin_left_world": None,
                "pin_align_slope": False,
                "enforce_rom": False,
                "surface_z_fn": flat_upper_surface_fn,
                "living_weight": 0.25,
                "fluid_stiffness": 1.25,
            }

    bf_tracks: dict[str, dict[int, Vector]] = {}
    if bf_ranges and hu_tao_bf is not None:
        bake_composed_character(
            hu_tao_bf, fps, duration, barefoot_eval, "HuTaoBarefoot",
            scene_cut_secs=hard_cuts,
            track_bones=["頭", "右足首", "右足先EX", "右つま先", "左足首"],
            out_tracks=bf_tracks,
            frame_ranges=bf_ranges,
            fluid_pass=True,
            living_motion=True,
        )
        hu_tao_bf.set_expression("normal_closed", F_B7A, stepped=True)
        # Keep mild surprise during foot hold, then SNAP to `shock_extreme` -> `panic` RIGHT WHEN CAMERA ARRIVES AT HER FACE!
        hu_tao_bf.set_expression("gasp_shock", _f(T_TOE_PINCH + 0.10, fps), fade_frames=3)
        hu_tao_bf.set_expression("shock_extreme", _f(T_FACE_ARRIVE - 0.02, fps), fade_frames=2)
        hu_tao_bf.set_expression("panic", _f(T_TOE_FREEZE_END, fps), fade_frames=2)
        hu_tao_bf.set_expression("agony_wince", _f(T_TOE_POP - 0.04, fps), fade_frames=2)
        # Keep genuine clenched-eyes pain expression ALL THE WAY through her seated toe-clutch (NO blank deadpan!)
        hu_tao_bf.set_expression("agony_wince", _f(T_B7A_SIT_HIT, fps), fade_frames=3)
        hu_tao_bf.add_auto_blinks(F_B7A, F_B7B - 1, interval_frames=max(24, int(2.9 * fps)))
        _set_root_visible_keyframe(hu_tao_bf, False, 1)
        _set_root_visible_keyframe(hu_tao_bf, True, F_B7A)
        _set_root_visible_keyframe(hu_tao_bf, False, F_B7B)

    # ---------------- 7. ALL 9 BACKGROUND CHARACTERS — REAL BANDAI OPTICAL MOCAP + NATURAL MALL LIFE (ZERO CALM STARING, ZERO B8 NPC DANCING!) ----------------
    # 1) BELLE (B1 stroll -> chats naturally with Silver Wolf on MallBench -> reacts ONLY at B1_SKID_T0; B2 strolls 1F storefront promenade & reads LEG DAY FITNESS closed sign; B8 calm 1F foreground stroll!)
    # Belle walks CONTINUOUSLY at natural 1.18 m/s from t=0 all the way until B1_WIPEOUT_T (ZERO standing idle before fall!)
    B1_BELLE_STOP_T = B1_WIPEOUT_T
    BELLE_B1_X, BELLE_B1_Y = -2.10, 3.85
    BELLE_B1_START_X = BELLE_B1_X + 1.18 * B1_BELLE_STOP_T

    def belle_eval(t: float) -> dict:
        if t < B1_BELLE_STOP_T:
            u = clamp(t / max(0.1, B1_BELLE_STOP_T), 0.0, 1.0)
            u_pos = smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86
            rx = lerp(BELLE_B1_START_X, BELLE_B1_X, u_pos)
            p_walk = belle_c["walk"].sample(abs(rx - BELLE_B1_START_X) / BELLE_WALK_SPD, loop_mode="loop", loop_fade_sec=0.22)
            p_chat = belle_c["look"].sample(t * 1.02, loop_mode="loop", loop_fade_sec=0.45)
            w_stop = smoothstep(B1_BELLE_STOP_T - 0.65, B1_BELLE_STOP_T, t)
            pose = blend_poses(p_walk, p_chat, w_stop)
            # Turns smoothly from -90 deg to -180 deg browsing HINDSIGHT optical window (NOT staring at Silver Wolf's bench!)
            yaw = lerp(-90.0, -180.0, smoothstep(B1_BELLE_STOP_T - 0.75, B1_BELLE_STOP_T, t))
            return {"root_x": rx, "root_y": BELLE_B1_Y, "root_z": 0.0, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.70}
        elif t < T_B2:
            dt_st = max(0.0, t - B1_BELLE_STOP_T)
            p_rel = blend_poses(
                belle_c["look"].sample(t * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                belle_c["think"].sample(dt_st * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                0.45,
            )
            # ONLY reacts AFTER Hu Tao actually wipes out (`B1_WIPEOUT_T + 0.10s`) — NEVER prematurely before the fall!
            # Smooth shortest-arc head-lead + foot-stepped turn -> big startled recoil -> doubled-over pointing-down laugh!
            t_b1_be = B1_WIPEOUT_T + 0.10
            ht_tgt = _hu_tao_b1_world_target(t)
            react_yaw = clamp(math.degrees(math.atan2(float(ht_tgt.x) - BELLE_B1_X, -(float(ht_tgt.y) - BELLE_B1_Y))), -58.0, 52.0)
            yaw, w_look, w_step, step_ph = _natural_turn_state(t, t_b1_be, -180.0, react_yaw, turn_dur=0.60, head_lead=0.12)
            p_surp = belle_c["surp"].sample(max(0.0, t - t_b1_be) * 1.15, loop_mode="clamp")
            p_surp2 = belle_c["surp2_u"].sample(max(0.0, t - t_b1_be) * 1.15, loop_mode="clamp")
            p_amus = belle_c["amusement_u"].sample(max(0.0, t - B1_APRON_EXIT_T) * 1.15, loop_mode="loop", loop_fade_sec=0.35)
            p_joy2 = belle_c["joy2_u"].sample(max(0.0, t - B1_APRON_EXIT_T) * 1.12, loop_mode="loop", loop_fade_sec=0.35)
            w_surp = smoothstep(t_b1_be + 0.08, t_b1_be + 0.35, t) * (1.0 - smoothstep(B1_APRON_EXIT_T - 0.12, B1_APRON_EXIT_T + 0.25, t))
            w_laugh = smoothstep(B1_APRON_EXIT_T - 0.05, B1_SLIDE_END_T - 0.05, t)
            pose = blend_poses(p_rel, p_surp, w_surp * 0.90)
            if w_step > 0.01:
                pose = blend_poses(pose, belle_c["walk"].sample(step_ph, loop_mode="loop", loop_fade_sec=0.18), w_step)
            pose = layer_upper_body(pose, p_surp2, belle, weight=w_surp * 0.65)
            # Natural amusement laugh (NO joy2 overhead arm-waving cheer dance!)
            pose = layer_upper_body(pose, p_amus, belle, weight=w_laugh * 0.90)
            # Visible comedic shock lean-back -> doubled-over rhythmic laughing torso bounce!
            lt_b = max(0.0, t - B1_APRON_EXIT_T)
            laugh_bob = math.sin(lt_b * 10.5) * 5.8 * w_laugh
            apply_additive_arm_rotations(
                pose, belle,
                {
                    "上半身": (-9.0 * w_surp + (15.0 + laugh_bob) * w_laugh, math.sin(lt_b * 5.2) * 4.5 * w_laugh, 0.0),
                    "上半身2": (-5.0 * w_surp + (8.0 + laugh_bob * 0.6) * w_laugh, 0.0, 0.0),
                },
                weight=1.0,
            )
            if w_look > 0.02:
                # Aim pointing ray clearly DOWNWARD onto seated Hu Tao (`z=0.22`) so arm never points horizontally over Silver Wolf!
                pt_tgt = Vector((float(ht_tgt.x), float(ht_tgt.y), min(float(ht_tgt.z), 0.24) if w_laugh > 0.25 else float(ht_tgt.z)))
                aim_character_look_and_point(
                    pose, belle, Vector((BELLE_B1_X, BELLE_B1_Y, 0.0)), yaw, pt_tgt,
                    look_weight=w_look, point_side="R", point_weight=w_laugh * 0.94,
                )
            w_unpin_b = smoothstep(t_b1_be, t_b1_be + 0.14, t) * (1.0 - smoothstep(t_b1_be + 0.72, t_b1_be + 0.92, t))
            w_pin_b = smoothstep(0.0, 0.20, dt_st) * (1.0 - w_unpin_b)
            return {
                "root_x": BELLE_B1_X, "root_y": BELLE_B1_Y, "root_z": 0.0, "yaw_deg": yaw, "pose": pose,
                "hand_pose": "point_right" if w_laugh > 0.35 else ("open_expressive" if w_look > 0.25 else "relaxed"),
                "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.90,
                "pin_feet": "both" if w_pin_b > 0.02 else None, "pin_weight": w_pin_b, "pin_space": "world",
            }
        elif t < T_B7B:
            # Beat 2 (100% calm ride — NO staring at Hu Tao!): strolls real 1F storefront promenade (y=4.05, clear behind columns/palms!)
            # directly up to LEG DAY FITNESS window (x=0.85), reads "PERMANENTLY CLOSED" sign, then strolls on to ROCK BOTTOM CAFE!
            dt = max(0.0, t - t_b2)
            t_p0, t_p1 = 4.2, 9.6
            if dt < t_p0:
                u = dt / t_p0
                rx = lerp(-2.80, 0.85, smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86)
                dist_w, w_pause, w_pin = abs(rx - (-2.80)), smoothstep(t_p0 - 0.55, t_p0, dt), 0.0
            elif dt < t_p1:
                rx, dist_w, w_pause = 0.85, 3.65, 1.0
                w_pin = smoothstep(t_p0, t_p0 + 0.18, dt) * (1.0 - smoothstep(t_p1 - 0.18, t_p1, dt))
            else:
                u = clamp((dt - t_p1) / max(1.0, (t_b3 - t_b2) - t_p1 + 0.4), 0.0, 1.0)
                rx = lerp(0.85, 5.80, smoothstep(0.0, 0.14, u) * 0.10 + u * 0.90)
                dist_w, w_pause, w_pin = 3.65 + abs(rx - 0.85), 1.0 - smoothstep(t_p1, t_p1 + 0.55, dt), 0.0
            p_walk = belle_c["walk"].sample(dist_w / BELLE_WALK_SPD, loop_mode="loop", loop_fade_sec=0.22)
            p_shop = blend_poses(
                belle_c["look"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                belle_c["think"].sample(max(0.0, dt - t_p0) * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                0.55,
            )
            pose = blend_poses(p_walk, p_shop, w_pause)
            yaw = lerp(90.0, 172.0, w_pause)
            return {
                "root_x": rx, "root_y": 4.05, "root_z": 0.0, "yaw_deg": yaw, "pose": pose,
                "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.85,
                "pin_feet": "both" if w_pin > 0.0 else None, "pin_weight": w_pin, "pin_space": "world",
            }
        else:
            # Beat 8: Natural casual 1F storefront promenade stroll L->R at exact 1.00x native stride speed (clear of bottom frame crop!)
            dt = max(0.0, t - t_b7b)
            rx = -2.40 + dt * BELLE_WALK_SPD
            pose = belle_c["walk"].sample(dt, loop_mode="loop", loop_fade_sec=0.18)
            return {
                "root_x": rx, "root_y": 4.05, "root_z": 0.0, "yaw_deg": 90.0, "pose": pose,
                "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False,
                "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.55,
            }

    if belle_ranges and belle is not None:
        bake_composed_character(belle, fps, duration, belle_eval, "Belle", scene_cut_secs=hard_cuts, frame_ranges=belle_ranges, fluid_pass=True, living_motion=True)
        for sec, expr, st in [(0.0, "playful_grin", True), (B1_BELLE_STOP_T, "curious", False), (B1_WIPEOUT_T + 0.12, "gasp_shock", False), (B1_APRON_EXIT_T + 0.10, "mock_laugh", False), (t_b2, "playful_grin", True), (t_b2 + 4.8, "curious", False), (t_b8, "playful_grin", True)]:
            belle.set_expression(expr, _f(sec, fps), fade_frames=4, stepped=st)
        belle.add_speech_lip_sync(_f(B1_APRON_EXIT_T + 0.15, fps), _f(t_b2 - 0.15, fps), syllable_period_frames=6, peak=0.92, trough=0.22)
        belle.add_auto_blinks(1, _f(duration, fps), interval_frames=max(24, int(3.4 * fps)))
        _set_root_visible_keyframe(belle, True, 1)
        _set_root_visible_keyframe(belle, False, F_B2)
        _set_root_visible_keyframe(belle, True, F_B7B)

    # 2) FURINA (B2->B3 strolls naturally into 2F chat spot and settles cleanly BEFORE T_B3_TRIP_START -> ZERO 0:40 leg jump or pop-in!; B4-6C browses PEARSON & COLE; B8 natural 2F stroll!)
    T_FUR_START = max(t_b2 + 5.2, T_B3_TRIP_START - 4.0)
    T_FUR_STOP = T_B3_TRIP_START - 1.15
    FUR_B3_X, FUR_B3_Y = spec.X_COMB + 0.52, 2.02

    def _hu_tao_b3_world_target(t: float) -> Vector:
        if t < T_B3_STEP_OFF:
            ht3_x, ht3_z, _, _ = rigid_step_world_xz(STEP_RIGID_B23, t)
            return Vector((ht3_x - 0.158, 0.0, ht3_z + 1.15))
        elif t < T_B3_TRIP_START:
            u3 = clamp((t - T_B3_STEP_OFF) / max(0.1, T_B3_TRIP_START - T_B3_STEP_OFF), 0.0, 1.0)
            return Vector((lerp(b23_off_x - 0.158, spec.X_COMB - 0.04, u3), 0.0, spec.H_FLOOR + 1.05))
        elif t < T_B3_IMPACT:
            u3 = clamp((t - T_B3_TRIP_START) / max(0.1, T_B3_IMPACT - T_B3_TRIP_START), 0.0, 1.0)
            return Vector((lerp(spec.X_COMB - 0.04, spec.X_COMB + 0.96, u3), 0.0, spec.H_FLOOR + lerp(0.95, 0.28, u3)))
        dt_i = t - T_B3_IMPACT
        dt_s = min(dt_i, 0.85 / (0.24 * GRAVITY))
        ht3_x = (spec.X_COMB + 0.96) + 0.85 * dt_s - 0.5 * (0.24 * GRAVITY) * dt_s * dt_s
        return Vector((ht3_x + 0.24, 0.0, spec.H_FLOOR + 0.22))

    def furina_eval(t: float) -> dict:
        if t < T_FUR_START:
            return {"root_x": spec.X_COMB + 4.40, "root_y": FUR_B3_Y, "root_z": spec.H_FLOOR, "yaw_deg": -90.0, "pose": fur_c["walk"].sample(0.0, loop_mode="clamp"), "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn}
        elif t < T_FUR_STOP:
            u = clamp((t - T_FUR_START) / max(0.1, T_FUR_STOP - T_FUR_START), 0.0, 1.0)
            u_pos = smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86
            rx = lerp(spec.X_COMB + 4.40, FUR_B3_X, u_pos)
            p_walk = fur_c["walk"].sample(abs(rx - (spec.X_COMB + 4.40)) / FUR_WALK_SPD, loop_mode="loop", loop_fade_sec=0.22)
            p_chat = layer_upper_body(fur_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45), fur_c["pride_u"].sample(t * 1.02, loop_mode="loop", loop_fade_sec=0.40), furina, weight=0.62)
            w_stop = smoothstep(T_FUR_STOP - 0.60, T_FUR_STOP, t)
            pose = blend_poses(p_walk, p_chat, w_stop)
            # Stops facing March 7th at (X_COMB + 1.32, 1.62) -> yaw = +62 deg (0.89m clear, BOTH cleanly framed left behind fallen Hu Tao!)
            yaw = lerp(-90.0, 62.0, smoothstep(T_FUR_STOP - 0.70, T_FUR_STOP, t))
            return {"root_x": rx, "root_y": FUR_B3_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.80}
        elif t < T_B4:
            dt_st = max(0.0, t - T_FUR_STOP)
            p_rel = fur_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            p_chat = layer_upper_body(p_rel, fur_c["pride_u"].sample(t * 1.02, loop_mode="loop", loop_fade_sec=0.40), furina, weight=0.65)
            t_b3_f = T_B3_TRIP_START + 0.08
            ht3_tgt = _hu_tao_b3_world_target(t)
            react_yaw = clamp(math.degrees(math.atan2(float(ht3_tgt.x) - FUR_B3_X, -(float(ht3_tgt.y) - FUR_B3_Y))), -40.0, 42.0)
            yaw, w_look, w_step, step_ph = _natural_turn_state(t, t_b3_f, 62.0, react_yaw, turn_dur=0.62, head_lead=0.12)
            p_surp = fur_c["surp"].sample(max(0.0, t - t_b3_f) * 1.15, loop_mode="clamp")
            p_surp2 = fur_c["surp2_u"].sample(max(0.0, t - t_b3_f) * 1.15, loop_mode="clamp")
            p_amus = fur_c["amusement_u"].sample(max(0.0, t - T_B3_IMPACT - 0.15) * 1.15, loop_mode="loop", loop_fade_sec=0.35)
            p_joy2 = fur_c["joy2_u"].sample(max(0.0, t - T_B3_IMPACT - 0.15) * 1.12, loop_mode="loop", loop_fade_sec=0.35)
            w_shk = smoothstep(t_b3_f + 0.04, t_b3_f + 0.28, t) * (1.0 - smoothstep(T_B3_IMPACT + 0.20, T_B3_IMPACT + 0.58, t))
            w_laugh = smoothstep(T_B3_IMPACT + 0.22, T_B3_IMPACT + 0.62, t)
            # Startled jump-back recoil (~10cm away from crashing Hu Tao!) -> theatrical pointing & cackling!
            recoil_d = 0.10 * smoothstep(t_b3_f + 0.08, t_b3_f + 0.36, t) * (1.0 - 0.50 * w_laugh)
            pose = blend_poses(p_chat, p_surp, w_shk * 0.92)
            if w_step > 0.01:
                pose = blend_poses(pose, fur_c["walk"].sample(step_ph, loop_mode="loop", loop_fade_sec=0.18), w_step)
            pose = layer_upper_body(pose, p_surp2, furina, weight=w_shk * 0.72)
            # Natural amused pointing laugh (NO joy2 cheer-wave dancing arms!)
            pose = layer_upper_body(pose, p_amus, furina, weight=w_laugh * 0.90)
            lt_f = max(0.0, t - (T_B3_IMPACT + 0.22))
            laugh_bob = math.sin(lt_f * 11.2) * 6.0 * w_laugh
            apply_additive_arm_rotations(
                pose, furina,
                {
                    "上半身": (-11.0 * w_shk + (15.0 + laugh_bob) * w_laugh, math.sin(lt_f * 5.6) * 4.5 * w_laugh, 0.0),
                    "上半身2": (-6.0 * w_shk + (8.0 + laugh_bob * 0.6) * w_laugh, 0.0, 0.0),
                },
                weight=1.0,
            )
            if w_look > 0.02:
                aim_character_look_and_point(
                    pose, furina, Vector((FUR_B3_X + recoil_d, FUR_B3_Y + recoil_d * 0.5, spec.H_FLOOR)), yaw,
                    Vector((float(ht3_tgt.x), float(ht3_tgt.y), spec.H_FLOOR + 0.14)),
                    look_weight=w_look, point_side="R", point_weight=w_laugh * 0.95,
                )
            w_unpin_f = smoothstep(t_b3_f, t_b3_f + 0.14, t) * (1.0 - smoothstep(t_b3_f + 0.74, t_b3_f + 0.96, t))
            w_pin_f = smoothstep(0.0, 0.18, dt_st) * (1.0 - w_unpin_f)
            return {
                "root_x": FUR_B3_X + recoil_d, "root_y": FUR_B3_Y + recoil_d * 0.5, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose,
                "hand_pose": "point_right" if w_laugh > 0.32 else ("open_expressive" if w_look > 0.25 else "relaxed"),
                "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.90,
                "pin_feet": "both" if w_pin_f > 0.02 else None, "pin_weight": w_pin_f, "pin_space": "world",
            }
        elif t < T_B7B:
            # Beats 4..6C: browses PEARSON & COLE law office directly outside its window (y=4.10, x=5.3..8.0 -> 3.4m+ clear of Anby, >1m behind columns/palm!)
            dt = max(0.0, t - t_b4)
            if dt < 3.6:
                u = dt / 3.6
                rx = lerp(spec.X_COMB + 3.40, spec.X_COMB + 0.85, smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86)
                dist_w, w_stop, w_pin, yaw = abs(rx - (spec.X_COMB + 3.40)), smoothstep(3.05, 3.6, dt), 0.0, lerp(-90.0, -190.0, smoothstep(3.05, 3.6, dt))
            elif dt < 19.0:
                rx, dist_w, w_stop, yaw = spec.X_COMB + 0.85, 2.55, 1.0, -190.0
                w_pin = smoothstep(3.6, 3.78, dt) * (1.0 - smoothstep(18.82, 19.0, dt))
            elif dt < 23.0:
                u = (dt - 19.0) / 4.0
                rx = lerp(spec.X_COMB + 0.85, spec.X_COMB + 2.35, smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86)
                w_st_e = max(1.0 - smoothstep(19.0, 19.55, dt), smoothstep(22.45, 23.0, dt))
                dist_w, w_stop, w_pin, yaw = 2.55 + abs(rx - (spec.X_COMB + 0.85)), w_st_e, 0.0, lerp(90.0, 168.0, w_st_e)
            elif dt < 38.0:
                rx, dist_w, w_stop, yaw = spec.X_COMB + 2.35, 4.05, 1.0, 168.0
                w_pin = smoothstep(23.0, 23.18, dt) * (1.0 - smoothstep(37.82, 38.0, dt))
            elif dt < 42.5:
                u = (dt - 38.0) / 4.5
                rx = lerp(spec.X_COMB + 2.35, spec.X_COMB + 0.70, smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86)
                w_st_e = max(1.0 - smoothstep(38.0, 38.55, dt), smoothstep(41.95, 42.5, dt))
                dist_w, w_stop, w_pin, yaw = 4.05 + abs(rx - (spec.X_COMB + 2.35)), w_st_e, 0.0, lerp(-90.0, -192.0, w_st_e)
            else:
                rx, dist_w, w_stop, yaw = spec.X_COMB + 0.70, 5.70, 1.0, -192.0
                w_pin = smoothstep(42.5, 42.68, dt)
            p_walk = fur_c["walk"].sample(dist_w / FUR_WALK_SPD, loop_mode="loop", loop_fade_sec=0.22)
            p_adm = blend_poses(
                fur_c["relax"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                fur_c["think"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                0.45,
            )
            pose = blend_poses(p_walk, p_adm, w_stop)
            return {
                "root_x": rx, "root_y": 4.92, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose,
                "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.85,
                "pin_feet": "both" if w_pin > 0.0 else None, "pin_weight": w_pin, "pin_space": "world",
            }
        else:
            # Beat 8: Natural casual 2F front promenade stroll L->R at exact 1.00x native stride speed,
            # easing smoothly to a casual browsing stop well inside UpperDeckFar (`x <= X_TOP_SP + 8.50 < 11.94`)!
            dt = max(0.0, t - t_b7b)
            fur_b8_x0 = spec.X_TOP_SP + 2.05
            t_walk = 5.20
            if dt < t_walk:
                u_w = dt / t_walk
                # Constant 1.00x native stride speed through 86% then gentle natural deceleration into stop
                dist_max = (t_walk - 0.35) * FUR_WALK_SPD
                t_eff = dt if dt < (t_walk - 0.70) else ((t_walk - 0.70) + 0.70 * (1.0 - (1.0 - (dt - (t_walk - 0.70)) / 0.70) ** 2) * 0.5)
                rx = fur_b8_x0 + min(dist_max, t_eff * FUR_WALK_SPD)
                w_stop = smoothstep(t_walk - 0.65, t_walk, dt)
                p_walk = fur_c["walk"].sample(max(0.0, (rx - fur_b8_x0) / FUR_WALK_SPD), loop_mode="loop", loop_fade_sec=0.18)
                p_idle = blend_poses(
                    fur_c["relax"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                    fur_c["think"].sample(dt * 1.00, loop_mode="loop", loop_fade_sec=0.45),
                    0.40,
                )
                pose = blend_poses(p_walk, p_idle, w_stop)
                yaw = lerp(90.0, 164.0, w_stop)
                return {
                    "root_x": rx, "root_y": -1.25, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose,
                    "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False,
                    "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.65,
                }
            rx_stop = fur_b8_x0 + (t_walk - 0.35) * FUR_WALK_SPD
            pose = blend_poses(
                fur_c["relax"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                fur_c["think"].sample(dt * 1.00, loop_mode="loop", loop_fade_sec=0.45),
                0.40,
            )
            return {
                "root_x": rx_stop, "root_y": -1.25, "root_z": spec.H_FLOOR, "yaw_deg": 164.0, "pose": pose,
                "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn,
                "living_weight": 0.85, "pin_feet": "both", "pin_weight": smoothstep(t_walk, t_walk + 0.18, dt), "pin_space": "world",
            }

    if fur_ranges and furina is not None:
        bake_composed_character(furina, fps, duration, furina_eval, "Furina", scene_cut_secs=hard_cuts, frame_ranges=fur_ranges, fluid_pass=True, living_motion=True)
        for sec, expr, st in [(t_b2, "playful_grin", True), (T_B3_TRIP_START + 0.08, "gasp_shock", False), (T_B3_IMPACT + 0.55, "mock_laugh", False), (t_b4, "playful_grin", True), (t_b8, "playful_grin", True)]:
            furina.set_expression(expr, _f(sec, fps), fade_frames=4, stepped=st)
        furina.add_speech_lip_sync(_f(T_B3_IMPACT + 0.56, fps), _f(t_b4 - 0.25, fps), syllable_period_frames=6, peak=0.90, trough=0.20)
        furina.add_auto_blinks(F_B2, _f(duration, fps), interval_frames=max(24, int(3.7 * fps)))
        _set_root_visible_keyframe(furina, False, 1)
        _set_root_visible_keyframe(furina, True, F_B2)
        _set_root_visible_keyframe(furina, False, F_B7A)
        _set_root_visible_keyframe(furina, True, F_B7B)

    # 3) YOIMIYA (B4-6C browses real 1F storefronts along y=4.05 right outside LEG DAY FITNESS & ROCK BOTTOM CAFE; B8 natural 1F promenade stroll R->L!)
    def yoimiya_eval(t: float) -> dict:
        if t < T_B7B:
            dt = max(0.0, t - t_b4)
            # Walks unobstructed 1F storefront promenade y=4.05 (clear behind columns y=3.06 & palms y=2.88!), browsing real shop windows!
            if dt < 4.5:
                u = dt / 4.5
                rx = lerp(-2.80, 0.55, smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86)
                dist_w, w_stop, w_pin, yaw = abs(rx - (-2.80)), smoothstep(3.95, 4.5, dt), 0.0, lerp(90.0, 172.0, smoothstep(3.95, 4.5, dt))
            elif dt < 16.5:
                rx, dist_w, w_stop, yaw = 0.55, 3.35, 1.0, 172.0
                w_pin = smoothstep(4.5, 4.68, dt) * (1.0 - smoothstep(16.32, 16.5, dt))
            elif dt < 22.0:
                u = (dt - 16.5) / 5.5
                rx = lerp(0.55, 5.25, smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86)
                w_st_e = max(1.0 - smoothstep(16.5, 17.05, dt), smoothstep(21.45, 22.0, dt))
                dist_w, w_stop, w_pin, yaw = 3.35 + abs(rx - 0.55), w_st_e, 0.0, lerp(90.0, 170.0, w_st_e)
            elif dt < 36.5:
                rx, dist_w, w_stop, yaw = 5.25, 8.05, 1.0, 170.0
                w_pin = smoothstep(22.0, 22.18, dt) * (1.0 - smoothstep(36.32, 36.5, dt))
            elif dt < 42.5:
                u = (dt - 36.5) / 6.0
                rx = lerp(5.25, 0.85, smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86)
                w_st_e = max(1.0 - smoothstep(36.5, 37.05, dt), smoothstep(41.95, 42.5, dt))
                dist_w, w_stop, w_pin, yaw = 8.05 + abs(rx - 5.25), w_st_e, 0.0, lerp(-90.0, -190.0, w_st_e)
            else:
                rx, dist_w, w_stop, yaw = 0.85, 12.45, 1.0, -190.0
                w_pin = smoothstep(42.5, 42.68, dt)
            p_walk = yoi_c["walk"].sample(dist_w / YOI_WALK_SPD, loop_mode="loop", loop_fade_sec=0.22)
            p_shop = blend_poses(
                yoi_c["look"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                yoi_c["think"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                0.50,
            )
            pose = blend_poses(p_walk, p_shop, w_stop)
            return {
                "root_x": rx, "root_y": 4.05, "root_z": 0.0, "yaw_deg": yaw, "pose": pose,
                "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.85,
                "pin_feet": "both" if w_pin > 0.0 else None, "pin_weight": w_pin, "pin_space": "world",
            }
        # Beat 8: Natural 1F back promenade stroll R->L at exact 1.00x native stride speed (stays >=1.0m clear of MallBench & SilverWolf!)
        dt = max(0.0, t - t_b7b)
        rx = 10.20 - dt * YOI_WALK_SPD
        pose = yoi_c["walk"].sample(dt, loop_mode="loop", loop_fade_sec=0.18)
        return {
            "root_x": rx, "root_y": 1.66, "root_z": 0.0, "yaw_deg": -90.0, "pose": pose,
            "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False,
            "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.55,
        }

    if yoi_ranges and yoimiya is not None:
        bake_composed_character(yoimiya, fps, duration, yoimiya_eval, "Yoimiya", scene_cut_secs=hard_cuts, frame_ranges=yoi_ranges, fluid_pass=True, living_motion=True)
        for sec, expr, st in [(t_b4, "playful_grin", True), (t_b4 + 6.0, "curious", False), (t_b8, "playful_grin", True)]:
            yoimiya.set_expression(expr, _f(sec, fps), fade_frames=5, stepped=st)
        yoimiya.add_auto_blinks(F_B4, _f(duration, fps), interval_frames=max(24, int(2.8 * fps)))
        _set_root_visible_keyframe(yoimiya, False, 1)
        _set_root_visible_keyframe(yoimiya, True, F_B4)
        _set_root_visible_keyframe(yoimiya, False, F_B7A)
        _set_root_visible_keyframe(yoimiya, True, F_B7B)

    # 4) BURNICE (B1 browses LEG DAY FITNESS — NEVER turns before Hu Tao falls! -> smooth head-lead foot-stepped turn + laughs & points; B7A side-by-side with Amber -> cracks up & points; B8 chats with Amber!)
    # Burnice walks CONTINUOUSLY at natural 1.18 m/s from t=0 all the way until B1_WIPEOUT_T (ZERO standing idle before fall!)
    BURN_B1_STOP_T = B1_WIPEOUT_T
    BURN_B1_X, BURN_B1_Y = -0.35, 4.05
    BURN_B1_START_X = BURN_B1_X + 1.18 * BURN_B1_STOP_T
    BURN_B7_X, BURN_B7_Y = BF_SIT_X - 0.14, BF_SIT_Y + 1.12

    def burnice_eval(t: float) -> dict:
        if t < T_B2:
            if t < BURN_B1_STOP_T:
                u = clamp(t / max(0.1, BURN_B1_STOP_T), 0.0, 1.0)
                rx = lerp(BURN_B1_START_X, BURN_B1_X, smoothstep(0.0, 1.0, u) * 0.08 + u * 0.92)
                p_walk = burnice_c["walk"].sample(abs(rx - BURN_B1_START_X) / BURN_WALK_SPD, loop_mode="loop", loop_fade_sec=0.22)
                p_st = burnice_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                w_stop = smoothstep(BURN_B1_STOP_T - 0.60, BURN_B1_STOP_T, t)
                pose = blend_poses(p_walk, p_st, w_stop)
                # Smooth shortest-arc turn into LEG DAY FITNESS window (-90 -> -190 deg = +170 deg)
                yaw = lerp(-90.0, -190.0, smoothstep(BURN_B1_STOP_T - 0.75, BURN_B1_STOP_T, t))
                return {"root_x": rx, "root_y": BURN_B1_Y, "root_z": 0.0, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.80}
            dt_st = max(0.0, t - BURN_B1_STOP_T)
            p_browse = blend_poses(
                burnice_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45),
                burnice_c["think"].sample(dt_st * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                0.50,
            )
            # CRITICAL: Burnice stays casually looking into LEG DAY FITNESS until AFTER Hu Tao actually wipes out (`B1_WIPEOUT_T + 0.16s`)!
            # Then turns via shortest-arc (-135 deg, NOT +225 deg!) head-lead + foot-stepped pivot -> shocked recoil -> laughs & points!
            t_b1_bu = B1_WIPEOUT_T + 0.16
            ht_t = _hu_tao_b1_world_target(t)
            react_yaw = clamp(math.degrees(math.atan2(float(ht_t.x) - BURN_B1_X, -(float(ht_t.y) - BURN_B1_Y))), -54.0, 48.0)
            yaw, w_look, w_step, step_ph = _natural_turn_state(t, t_b1_bu, -190.0, react_yaw, turn_dur=0.76, head_lead=0.14)
            p_surp = burnice_c["surp"].sample(max(0.0, t - t_b1_bu) * 1.15, loop_mode="clamp")
            p_surp2 = burnice_c["surp2_u"].sample(max(0.0, t - t_b1_bu) * 1.15, loop_mode="clamp")
            p_amus = burnice_c["amusement_u"].sample(max(0.0, t - B1_APRON_EXIT_T) * 1.12, loop_mode="loop", loop_fade_sec=0.40)
            p_exc = burnice_c["excite_u"].sample(max(0.0, t - B1_APRON_EXIT_T) * 1.10, loop_mode="loop", loop_fade_sec=0.40)
            w_surp = smoothstep(t_b1_bu + 0.12, t_b1_bu + 0.45, t) * (1.0 - smoothstep(B1_APRON_EXIT_T - 0.10, B1_APRON_EXIT_T + 0.28, t))
            w_glee = smoothstep(B1_APRON_EXIT_T - 0.05, B1_APRON_EXIT_T + 0.30, t)
            pose = blend_poses(p_browse, p_surp, w_surp * 0.90)
            if w_step > 0.01:
                pose = blend_poses(pose, burnice_c["walk"].sample(step_ph, loop_mode="loop", loop_fade_sec=0.18), w_step)
            pose = layer_upper_body(pose, p_surp2, burnice, weight=w_surp * 0.65)
            pose = layer_upper_body(pose, blend_poses(p_amus, p_exc, 0.50), burnice, weight=w_glee * 0.94)
            lt_bu = max(0.0, t - B1_APRON_EXIT_T)
            apply_additive_arm_rotations(
                pose, burnice,
                {"上半身": (-8.0 * w_surp + (12.0 + math.sin(lt_bu * 10.5) * 4.8) * w_glee, 0.0, 0.0)},
                weight=1.0,
            )
            if w_look > 0.02:
                aim_character_look_and_point(
                    pose, burnice, Vector((BURN_B1_X, BURN_B1_Y, 0.0)), yaw, ht_t,
                    look_weight=w_look, point_side="R", point_weight=w_glee * 0.92,
                )
            w_unpin_bu = smoothstep(t_b1_bu, t_b1_bu + 0.14, t) * (1.0 - smoothstep(t_b1_bu + 0.88, t_b1_bu + 1.08, t))
            w_pin_bu = smoothstep(0.0, 0.18, dt_st) * (1.0 - w_unpin_bu)
            return {
                "root_x": BURN_B1_X, "root_y": BURN_B1_Y, "root_z": 0.0, "yaw_deg": yaw, "pose": pose,
                "hand_pose": "point_right" if w_glee > 0.35 else ("open_expressive" if w_look > 0.30 else "relaxed"),
                "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.90,
                "pin_feet": "both" if w_pin_bu > 0.02 else None, "pin_weight": w_pin_bu, "pin_space": "world",
            }
        elif t < T_B7B:
            # Beat 7A: Clearly framed side-by-side with Amber (ZERO overlap!) -> chats facing Amber (+84 deg -> ZERO calm stare!) ->
            # AFTER T_TOE_PINCH (+0.14s) smooth head-lead foot-stepped turn -> bursts out pointing downward & laughing hysterically!
            p_rel = blend_poses(
                burnice_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45),
                burnice_c["think"].sample(t * 1.00, loop_mode="loop", loop_fade_sec=0.45),
                0.35,
            )
            p_chat = burnice_c["approval_u"].sample(t * 1.02, loop_mode="loop", loop_fade_sec=0.40)
            t_b7_bu = T_TOE_PINCH + 0.14
            # Exact yaw directly toward Hu Tao sitting at (BF_SIT_X, BF_SIT_Y) -> +7.1 deg (NOT -34 deg off to her side!)
            bu_aim_yaw = math.degrees(math.atan2(BF_SIT_X - BURN_B7_X, -(BF_SIT_Y - BURN_B7_Y)))
            yaw, w_look, w_step, step_ph = _natural_turn_state(t, t_b7_bu, 40.0, bu_aim_yaw, turn_dur=0.66, head_lead=0.14)
            p_surp = burnice_c["surp"].sample(max(0.0, t - t_b7_bu) * 1.15, loop_mode="clamp")
            p_surp2 = burnice_c["surp2_u"].sample(max(0.0, t - t_b7_bu) * 1.15, loop_mode="clamp")
            p_amus = burnice_c["amusement_u"].sample(max(0.0, t - T_HOP_LAND) * 1.15, loop_mode="loop", loop_fade_sec=0.35)
            p_exc = burnice_c["excite_u"].sample(max(0.0, t - T_HOP_LAND) * 1.12, loop_mode="loop", loop_fade_sec=0.35)
            w_sh = smoothstep(t_b7_bu + 0.04, t_b7_bu + 0.34, t)
            w_lgh = smoothstep(T_HOP_LAND + 0.35, T_HOP_LAND + 0.85, t)
            pose = layer_upper_body(p_rel, p_chat, burnice, weight=0.42 * (1.0 - w_sh))
            pose = blend_poses(pose, p_surp, w_sh * (1.0 - w_lgh) * 0.90)
            if w_step > 0.01:
                pose = blend_poses(pose, burnice_c["walk"].sample(step_ph, loop_mode="loop", loop_fade_sec=0.18), w_step)
            pose = layer_upper_body(pose, p_surp2, burnice, weight=w_sh * (1.0 - w_lgh) * 0.68)
            pose = layer_upper_body(pose, blend_poses(p_amus, p_exc, 0.52), burnice, weight=w_lgh * 0.95)
            lt_b7 = max(0.0, t - (T_HOP_LAND + 0.35))
            laugh_bob = math.sin(lt_b7 * 10.8) * 5.6 * w_lgh
            apply_additive_arm_rotations(
                pose, burnice,
                {
                    "上半身": (-9.0 * w_sh * (1.0 - w_lgh) + (14.0 + laugh_bob) * w_lgh, math.sin(lt_b7 * 5.4) * 4.2 * w_lgh, 0.0),
                    "上半身2": (7.0 * w_lgh + laugh_bob * 0.5, 0.0, 0.0),
                },
                weight=1.0,
            )
            if w_look > 0.02:
                tgt_z = spec.H_FLOOR + lerp(0.92, 0.44, smoothstep(T_HOP_COLLAPSE - 0.55, T_HOP_COLLAPSE + 0.15, t))
                aim_character_look_and_point(
                    pose, burnice, Vector((BURN_B7_X, BURN_B7_Y, spec.H_FLOOR)), yaw,
                    Vector((BF_SIT_X, BF_SIT_Y, tgt_z)),
                    look_weight=w_look, point_side="L", point_weight=w_lgh * 0.96,
                )
            w_unpin_b7 = smoothstep(t_b7_bu, t_b7_bu + 0.14, t) * (1.0 - smoothstep(t_b7_bu + 0.78, t_b7_bu + 0.98, t))
            w_pin_b7 = 1.0 - w_unpin_b7
            return {
                "root_x": BURN_B7_X, "root_y": BURN_B7_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose,
                "hand_pose": "point_left" if w_lgh > 0.30 else ("open_expressive" if w_look > 0.20 else "relaxed"),
                "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.90,
                "pin_feet": "both" if w_pin_b7 > 0.02 else None, "pin_weight": w_pin_b7, "pin_space": "world",
            }
        elif t < T_B7B:
            # Beat 7B (calm smooth comb ride): strolls casually right along 2F with Amber then browses +Y shop (ZERO calm staring!)
            dt = max(0.0, t - t_b7b)
            t_w = 5.5
            if dt < t_w:
                u = dt / t_w
                rx = lerp(BURN_B7_X, spec.X_COMB + 7.20, smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86)
                w_st = smoothstep(t_w - 0.55, t_w, dt)
                pose = blend_poses(burnice_c["walk"].sample(abs(rx - BURN_B7_X) / BURN_WALK_SPD, loop_mode="loop", loop_fade_sec=0.22), burnice_c["relax"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45), w_st)
                yaw = lerp(90.0, 166.0, w_st)
                return {"root_x": rx, "root_y": BURN_B7_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.80}
            pose = blend_poses(burnice_c["relax"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45), burnice_c["think"].sample(dt * 1.00, loop_mode="loop", loop_fade_sec=0.45), 0.45)
            return {"root_x": spec.X_COMB + 7.20, "root_y": BURN_B7_Y, "root_z": spec.H_FLOOR, "yaw_deg": 166.0, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.85, "pin_feet": "both", "pin_weight": smoothstep(t_w, t_w + 0.18, dt), "pin_space": "world"}
        # Beat 8: Relaxed casual mall conversation facing Amber at far-right 2F (NO dancing! Only Hu Tao dances Macarena!)
        dt = max(0.0, t - t_b7b)
        pose = layer_upper_body(
            blend_poses(burnice_c["relax"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45), burnice_c["think"].sample(dt * 1.00, loop_mode="loop", loop_fade_sec=0.45), 0.35),
            burnice_c["approval_u"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.40),
            burnice, weight=0.30,
        )
        return {
            "root_x": spec.X_COMB + 3.95, "root_y": 2.42, "root_z": spec.H_FLOOR, "yaw_deg": 10.0, "pose": pose,
            "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn,
            "living_weight": 0.85, "pin_feet": "both", "pin_weight": 1.0, "pin_space": "world",
        }

    if burnice_ranges and burnice is not None:
        bake_composed_character(burnice, fps, duration, burnice_eval, "Burnice", scene_cut_secs=hard_cuts, frame_ranges=burnice_ranges, fluid_pass=True, living_motion=True)
        for sec, expr, st in [(0.0, "playful_grin", True), (B1_WIPEOUT_T + 0.16, "gasp_shock", False), (B1_APRON_EXIT_T + 0.20, "laugh_joy", False), (t_b7a, "playful_grin", True), (T_TOE_PINCH + 0.14, "gasp_shock", False), (T_HOP_LAND + 0.40, "mock_laugh", False), (t_b7b, "playful_grin", True), (t_b8, "playful_grin", True)]:
            burnice.set_expression(expr, _f(sec, fps), fade_frames=4, stepped=st)
        burnice.add_speech_lip_sync(_f(B1_APRON_EXIT_T + 0.80, fps), _f(t_b2 - 0.20, fps), syllable_period_frames=5, peak=0.86, trough=0.16)
        burnice.add_speech_lip_sync(_f(T_B7A_SIT_HIT + 0.10, fps), _f(t_b7b - 0.12, fps), syllable_period_frames=5, peak=0.92, trough=0.18)
        burnice.add_auto_blinks(1, _f(duration, fps), interval_frames=max(24, int(2.7 * fps)))
        _set_root_visible_keyframe(burnice, True, 1)
        _set_root_visible_keyframe(burnice, False, F_B2)
        _set_root_visible_keyframe(burnice, True, F_B7A)

    # 5) AMBER (B1 2F gallery stroll -> browses SOFT LANDING -> turns ONLY AFTER B1_WIPEOUT_T via head-lead foot-stepped turn; B7A side-by-side with Burnice -> sympathetic pain cringe!; B7B strolls away; B8 chats with Burnice!)
    # Amber walks CONTINUOUSLY along 2F balcony at natural 1.15 m/s from t=0 all the way until B1_WIPEOUT_T (ZERO standing idle!)
    AMB_B1_STOP_T = B1_WIPEOUT_T
    AMB_B1_X, AMB_B1_Y = -3.65, 4.86
    AMB_B1_START_X = AMB_B1_X - 1.15 * AMB_B1_STOP_T
    AMB_B7_X, AMB_B7_Y = BF_SIT_X + 0.36, BF_SIT_Y + 1.36

    def amber_eval(t: float) -> dict:
        if t < T_B2:
            if t < AMB_B1_STOP_T:
                u = clamp(t / max(0.1, AMB_B1_STOP_T), 0.0, 1.0)
                rx = lerp(AMB_B1_START_X, AMB_B1_X, smoothstep(0.0, 1.0, u) * 0.08 + u * 0.92)
                p_walk = amber_c["walk"].sample(abs(rx - AMB_B1_START_X) / AMB_WALK_SPD, loop_mode="loop", loop_fade_sec=0.22)
                p_st = amber_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                w_stop = smoothstep(AMB_B1_STOP_T - 0.60, AMB_B1_STOP_T, t)
                pose = blend_poses(p_walk, p_st, w_stop)
                yaw = lerp(90.0, 170.0, smoothstep(AMB_B1_STOP_T - 0.70, AMB_B1_STOP_T, t))
                return {"root_x": rx, "root_y": AMB_B1_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.80}
            dt_st = max(0.0, t - AMB_B1_STOP_T)
            p_rel = blend_poses(
                amber_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45),
                amber_c["think"].sample(dt_st * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                0.45,
            )
            t_b1_am = B1_WIPEOUT_T + 0.22
            ht_t = _hu_tao_b1_world_target(t)
            react_yaw = clamp(math.degrees(math.atan2(float(ht_t.x) - AMB_B1_X, -(float(ht_t.y) - AMB_B1_Y))), -42.0, 52.0)
            yaw, w_look, w_step, step_ph = _natural_turn_state(t, t_b1_am, 170.0, react_yaw, turn_dur=0.78, head_lead=0.14)
            p_surp = amber_c["surp"].sample(max(0.0, t - t_b1_am) * 1.06, loop_mode="clamp")
            p_disg = amber_c["disgust_u"].sample(max(0.0, t - B1_APRON_EXIT_T) * 1.04, loop_mode="loop", loop_fade_sec=0.40)
            w_shk = smoothstep(t_b1_am + 0.12, t_b1_am + 0.45, t) * (1.0 - smoothstep(B1_APRON_EXIT_T - 0.10, B1_APRON_EXIT_T + 0.30, t))
            w_cr = smoothstep(B1_APRON_EXIT_T - 0.05, B1_APRON_EXIT_T + 0.35, t)
            pose = blend_poses(p_rel, p_surp, w_shk * 0.85)
            if w_step > 0.01:
                pose = blend_poses(pose, amber_c["walk"].sample(step_ph, loop_mode="loop", loop_fade_sec=0.18), w_step)
            pose = layer_upper_body(pose, p_disg, amber, weight=w_cr * 0.84)
            apply_additive_arm_rotations(pose, amber, {"左肩": (0.0, 10.0 * w_cr, 0.0), "右肩": (0.0, -10.0 * w_cr, 0.0)}, weight=1.0)
            if w_look > 0.02:
                aim_character_look_and_point(pose, amber, Vector((AMB_B1_X, AMB_B1_Y, spec.H_FLOOR)), yaw, ht_t, look_weight=w_look)
            w_unpin_am = smoothstep(t_b1_am, t_b1_am + 0.14, t) * (1.0 - smoothstep(t_b1_am + 0.90, t_b1_am + 1.10, t))
            w_pin_am = smoothstep(0.0, 0.18, dt_st) * (1.0 - w_unpin_am)
            return {
                "root_x": AMB_B1_X, "root_y": AMB_B1_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose,
                "hand_pose": "open_expressive" if w_look > 0.35 else "relaxed",
                "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.90,
                "pin_feet": "both" if w_pin_am > 0.02 else None, "pin_weight": w_pin_am, "pin_space": "world",
            }
        elif t < T_B7B:
            p_rel = amber_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            p_chat = amber_c["pride_u"].sample(t * 1.02, loop_mode="loop", loop_fade_sec=0.40)
            t_b7_am = T_TOE_PINCH + 0.18
            # Exact yaw directly toward Hu Tao sitting at (BF_SIT_X, BF_SIT_Y) -> ~-18.7 deg (NOT -58 deg off to her side!)
            am_aim_yaw = math.degrees(math.atan2(BF_SIT_X - (AMB_B7_X + 0.10), -(BF_SIT_Y - AMB_B7_Y)))
            yaw, w_look, w_step, step_ph = _natural_turn_state(t, t_b7_am, -140.0, am_aim_yaw, turn_dur=0.62, head_lead=0.12)
            p_surp = amber_c["surp"].sample(max(0.0, t - t_b7_am) * 1.15, loop_mode="clamp")
            p_cringe = amber_c["disgust_u"].sample(max(0.0, t - T_TOE_FREEZE_END) * 1.10, loop_mode="loop", loop_fade_sec=0.40)
            p_fear = amber_c["fear_u"].sample(max(0.0, t - T_TOE_FREEZE_END) * 1.10, loop_mode="loop", loop_fade_sec=0.35)
            w_sh = smoothstep(t_b7_am + 0.04, t_b7_am + 0.36, t)
            w_cr = smoothstep(T_TOE_FREEZE_END + 0.25, T_HOP_LAND + 0.30, t)
            recoil_a = 0.10 * w_sh
            pose = layer_upper_body(p_rel, p_chat, amber, weight=0.68 * (1.0 - w_sh))
            pose = blend_poses(pose, p_surp, w_sh * (1.0 - w_cr * 0.55) * 0.90)
            if w_step > 0.01:
                pose = blend_poses(pose, amber_c["walk"].sample(step_ph, loop_mode="loop", loop_fade_sec=0.18), w_step)
            pose = layer_upper_body(pose, blend_poses(p_cringe, p_fear, 0.50), amber, weight=w_sh * w_cr * 0.94)
            # Dramatic laughing & pointing down directly at Hu Tao alongside Burnice
            wt_a = max(0.0, t - (T_HOP_LAND + 0.20))
            w_algh = smoothstep(T_HOP_LAND + 0.20, T_HOP_LAND + 0.65, t)
            laugh_bob_a = math.sin(wt_a * 10.4) * 5.2 * w_algh
            apply_additive_arm_rotations(
                pose, amber,
                {
                    "上半身": (-8.0 * w_sh * (1.0 - w_algh) + (15.0 + laugh_bob_a) * w_algh, math.sin(wt_a * 5.0) * 4.0 * w_algh, 0.0),
                    "上半身2": (7.0 * w_algh + laugh_bob_a * 0.5, 0.0, 0.0),
                },
                weight=1.0,
            )
            if w_look > 0.02:
                tgt_z = spec.H_FLOOR + lerp(0.92, 0.44, smoothstep(T_HOP_COLLAPSE - 0.55, T_HOP_COLLAPSE + 0.15, t))
                aim_character_look_and_point(
                    pose, amber, Vector((AMB_B7_X + recoil_a, AMB_B7_Y, spec.H_FLOOR)), yaw,
                    Vector((BF_SIT_X, BF_SIT_Y, tgt_z)),
                    look_weight=w_look, point_side="R", point_weight=w_algh * 0.96,
                )
            w_unpin_a7 = smoothstep(t_b7_am, t_b7_am + 0.14, t) * (1.0 - smoothstep(t_b7_am + 0.70, t_b7_am + 0.90, t))
            w_pin_a7 = 1.0 - w_unpin_a7
            return {
                "root_x": AMB_B7_X + recoil_a, "root_y": AMB_B7_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose,
                "hand_pose": "point_right" if w_algh > 0.30 else ("open_expressive" if w_look > 0.20 else "relaxed"), "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.90,
                "pin_feet": "both" if w_pin_a7 > 0.02 else None, "pin_weight": w_pin_a7, "pin_space": "world",
            }
        elif t < T_B7B:
            # Beat 7B (calm smooth comb ride): strolls casually right alongside Burnice then browses +Y shop (ZERO calm staring!)
            dt = max(0.0, t - t_b7b)
            t_w = 5.5
            if dt < t_w:
                u = dt / t_w
                rx = lerp(AMB_B7_X, spec.X_COMB + 8.35, smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86)
                w_st = smoothstep(t_w - 0.55, t_w, dt)
                pose = blend_poses(amber_c["walk"].sample(abs(rx - AMB_B7_X) / AMB_WALK_SPD, loop_mode="loop", loop_fade_sec=0.22), amber_c["relax"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45), w_st)
                yaw = lerp(90.0, 168.0, w_st)
                return {"root_x": rx, "root_y": AMB_B7_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.80}
            pose = layer_upper_body(amber_c["relax"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45), amber_c["relief_u"].sample(dt * 1.00, loop_mode="loop", loop_fade_sec=0.40), amber, weight=0.60)
            return {"root_x": spec.X_COMB + 8.35, "root_y": AMB_B7_Y, "root_z": spec.H_FLOOR, "yaw_deg": 168.0, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.85, "pin_feet": "both", "pin_weight": smoothstep(t_w, t_w + 0.18, dt), "pin_space": "world"}
        # Beat 8: Relaxed casual mall chat facing +Y toward Burnice at far-right 2F (NO dancing, ZERO calm stare!)
        dt = max(0.0, t - t_b7b)
        pose = layer_upper_body(
            amber_c["relax"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45),
            amber_c["pride_u"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.40),
            amber, weight=0.62,
        )
        return {
            "root_x": spec.X_COMB + 3.85, "root_y": 1.52, "root_z": spec.H_FLOOR, "yaw_deg": 172.0, "pose": pose,
            "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn,
            "living_weight": 0.85, "pin_feet": "both", "pin_weight": 1.0, "pin_space": "world",
        }

    if amber_ranges and amber is not None:
        bake_composed_character(amber, fps, duration, amber_eval, "Amber", scene_cut_secs=hard_cuts, frame_ranges=amber_ranges, fluid_pass=True, living_motion=True)
        for sec, expr, st in [(0.0, "playful_grin", True), (B1_WIPEOUT_T + 0.22, "shock", False), (B1_APRON_EXIT_T, "agony_wince", False), (t_b7a, "playful_grin", True), (T_TOE_PINCH + 0.18, "gasp_shock", False), (T_HOP_LAND + 0.30, "laugh_joy", False), (t_b7b, "playful_grin", True), (t_b8, "playful_grin", True)]:
            amber.set_expression(expr, _f(sec, fps), fade_frames=4, stepped=st)
        amber.add_auto_blinks(1, _f(duration, fps), interval_frames=max(24, int(3.9 * fps)))
        _set_root_visible_keyframe(amber, True, 1)
        _set_root_visible_keyframe(amber, False, F_B2)
        _set_root_visible_keyframe(amber, True, F_B7A)

    # 6) ELLEN (B2->B3 continuous smooth 2F balcony stroll R->L at native stride speed -> ZERO 0:33 LookAround loop-seam teleport & ZERO B3 vanish!; B8 natural 2F back gallery stroll L->R!)
    def ellen_eval(t: float) -> dict:
        if t < T_B4:
            dt = max(0.0, t - t_b2)
            rx = 5.40 - dt * ELLEN_WALK_SPD * 0.88
            pose = ellen_c["walk"].sample(dt * 0.88, loop_mode="loop", loop_fade_sec=0.22)
            return {
                "root_x": rx, "root_y": 4.42, "root_z": spec.H_FLOOR, "yaw_deg": -90.0, "pose": pose,
                "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False,
                "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.65,
            }
        # Beat 8: Natural 2F back gallery stroll L->R at exact 1.00x native stride speed (41cm clear of glass & 64cm clear of March 7th!)
        dt = max(0.0, t - t_b7b)
        rx = -4.50 + dt * ELLEN_WALK_SPD
        pose = ellen_c["walk"].sample(dt, loop_mode="loop", loop_fade_sec=0.18)
        return {
            "root_x": rx, "root_y": 3.96, "root_z": spec.H_FLOOR, "yaw_deg": 90.0, "pose": pose,
            "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False,
            "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.55,
        }

    if ellen_ranges and ellen is not None:
        bake_composed_character(ellen, fps, duration, ellen_eval, "Ellen", scene_cut_secs=hard_cuts, frame_ranges=ellen_ranges, fluid_pass=True, living_motion=True)
        for sec, expr, st in [(t_b2, "deadpan", True), (t_b2 + 5.2, "curious", False), (t_b2 + 7.4, "deadpan", False), (t_b8, "deadpan", True)]:
            ellen.set_expression(expr, _f(sec, fps), fade_frames=6, stepped=st)
        ellen.add_auto_blinks(F_B2, _f(duration, fps), interval_frames=max(24, int(4.2 * fps)))
        _set_root_visible_keyframe(ellen, False, 1)
        _set_root_visible_keyframe(ellen, True, F_B2)
        _set_root_visible_keyframe(ellen, False, F_B4)
        _set_root_visible_keyframe(ellen, True, F_B7B)

    # 7) MARCH 7TH (B2->B3 strolls naturally into 2F chat spot LEFT next to Furina -> BOTH clearly framed behind fallen Hu Tao!; B8 natural 2F back gallery stroll R->L!)
    MAR_B3_START_T = max(t_b2 + 5.0, T_B3_TRIP_START - 4.2)
    MAR_B3_STOP_T = T_B3_TRIP_START - 1.35
    MAR_B3_X, MAR_B3_Y = spec.X_COMB + 1.32, 1.62

    def march_eval(t: float) -> dict:
        if t < T_B4:
            if t < MAR_B3_START_T:
                return {"root_x": spec.X_COMB + 5.60, "root_y": MAR_B3_Y, "root_z": spec.H_FLOOR, "yaw_deg": -90.0, "pose": march_c["walk"].sample(0.0, loop_mode="clamp"), "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn}
            if t < MAR_B3_STOP_T:
                u = clamp((t - MAR_B3_START_T) / max(0.1, MAR_B3_STOP_T - MAR_B3_START_T), 0.0, 1.0)
                rx = lerp(spec.X_COMB + 5.60, MAR_B3_X, smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86)
                p_walk = march_c["walk"].sample(abs(rx - (spec.X_COMB + 5.60)) / MARCH_WALK_SPD, loop_mode="loop", loop_fade_sec=0.22)
                p_st = march_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                w_stop = smoothstep(MAR_B3_STOP_T - 0.60, MAR_B3_STOP_T, t)
                pose = blend_poses(p_walk, p_st, w_stop)
                # Stops facing Furina at (X_COMB+0.52, 2.02) -> yaw = -118 deg (0.89m clear, ZERO arm overlap!)
                yaw = lerp(-90.0, -118.0, smoothstep(MAR_B3_STOP_T - 0.70, MAR_B3_STOP_T, t))
                return {"root_x": rx, "root_y": MAR_B3_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.85}
            dt_st = max(0.0, t - MAR_B3_STOP_T)
            p_rel = blend_poses(
                march_c["relax"].sample(t * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                march_c["think"].sample(dt_st * 1.00, loop_mode="loop", loop_fade_sec=0.45),
                0.40,
            )
            t_b3_m = T_B3_TRIP_START + 0.10
            ht_t = _hu_tao_b3_world_target(t)
            react_yaw = clamp(math.degrees(math.atan2(float(ht_t.x) - MAR_B3_X, -(float(ht_t.y) - MAR_B3_Y))), -58.0, 26.0)
            yaw, w_look, w_step, step_ph = _natural_turn_state(t, t_b3_m, -118.0, react_yaw, turn_dur=0.60, head_lead=0.12)
            p_surp = march_c["surp"].sample(max(0.0, t - t_b3_m) * 1.15, loop_mode="clamp")
            p_surp2 = march_c["surp2_u"].sample(max(0.0, t - t_b3_m) * 1.15, loop_mode="clamp")
            p_fear = march_c["fear_u"].sample(max(0.0, t - T_B3_IMPACT) * 1.04, loop_mode="loop", loop_fade_sec=0.40)
            p_think_w = march_c["think"].sample(max(0.0, t - (T_B3_IMPACT + 2.20)) * 0.95, loop_mode="loop", loop_fade_sec=0.45)
            w_shk = smoothstep(t_b3_m + 0.04, t_b3_m + 0.24, t) * (1.0 - smoothstep(T_B3_IMPACT + 0.25, T_B3_IMPACT + 0.70, t))
            w_wor = smoothstep(T_B3_IMPACT + 0.25, T_B3_IMPACT + 0.65, t)
            w_settle = smoothstep(T_B3_IMPACT + 2.50, T_B3_IMPACT + 3.20, t)
            recoil_m = 0.10 * smoothstep(t_b3_m + 0.06, t_b3_m + 0.34, t) * (1.0 - 0.45 * w_wor)
            pose = blend_poses(p_rel, p_surp, w_shk * 0.92)
            if w_step > 0.01:
                pose = blend_poses(pose, march_c["walk"].sample(step_ph, loop_mode="loop", loop_fade_sec=0.18), w_step)
            pose = layer_upper_body(pose, p_surp2, march7, weight=w_shk * 0.72)
            # Stay genuinely worried/sympathetic (NO joy2 cheer-wave dancing arms!) leaning slightly in as she says "大丈夫かな？"
            pose = layer_upper_body(pose, p_fear, march7, weight=w_wor * (1.0 - 0.45 * w_settle) * 0.88)
            pose = layer_upper_body(pose, p_think_w, march7, weight=w_settle * 0.55)
            apply_additive_arm_rotations(
                pose, march7,
                {
                    "上半身": (-10.0 * w_shk + (16.0 - 4.0 * w_settle) * w_wor, 0.0, 0.0),
                    "上半身2": (-5.0 * w_shk + (8.0 - 2.0 * w_settle) * w_wor, 0.0, 0.0),
                },
                weight=1.0,
            )
            if w_look > 0.02:
                aim_character_look_and_point(pose, march7, Vector((MAR_B3_X + recoil_m, MAR_B3_Y, spec.H_FLOOR)), yaw, ht_t + Vector((0.0, 0.0, 0.14)), look_weight=w_look)
            w_unpin_m = smoothstep(t_b3_m, t_b3_m + 0.14, t) * (1.0 - smoothstep(t_b3_m + 0.68, t_b3_m + 0.88, t))
            w_pin_m = smoothstep(0.0, 0.18, dt_st) * (1.0 - w_unpin_m)
            return {
                "root_x": MAR_B3_X + recoil_m, "root_y": MAR_B3_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose,
                "hand_pose": "open_expressive" if w_look > 0.25 else "relaxed",
                "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.90,
                "pin_feet": "both" if w_pin_m > 0.02 else None, "pin_weight": w_pin_m, "pin_space": "world",
            }
        # Beat 8: Natural 2F back gallery stroll R->L at exact 1.00x native stride speed (66cm clear of Ellen, >=1.8m clear of MallPalm_5!)
        dt = max(0.0, t - t_b7b)
        rx = 7.80 - dt * MARCH_WALK_SPD
        pose = march_c["walk"].sample(dt, loop_mode="loop", loop_fade_sec=0.18)
        return {
            "root_x": rx, "root_y": 4.62, "root_z": spec.H_FLOOR, "yaw_deg": -90.0, "pose": pose,
            "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False,
            "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.55,
        }

    if march_ranges and march7 is not None:
        bake_composed_character(march7, fps, duration, march_eval, "March7th", scene_cut_secs=hard_cuts, frame_ranges=march_ranges, fluid_pass=True, living_motion=True)
        for sec, expr, st in [(t_b2, "playful_grin", True), (T_B3_TRIP_START + 0.10, "shock_extreme", False), (T_B3_IMPACT + 0.50, "agony_wince", False), (T_B3_IMPACT + 2.45, "playful_grin", False), (t_b8, "playful_grin", True)]:
            march7.set_expression(expr, _f(sec, fps), fade_frames=4, stepped=st)
        march7.add_speech_lip_sync(_f(T_B3_IMPACT + 1.05, fps), _f(T_B3_IMPACT + 3.45, fps), syllable_period_frames=5, peak=0.86, trough=0.14)
        march7.add_auto_blinks(F_B2, _f(duration, fps), interval_frames=max(24, int(3.0 * fps)))
        _set_root_visible_keyframe(march7, False, 1)
        _set_root_visible_keyframe(march7, True, F_B2)
        _set_root_visible_keyframe(march7, False, F_B4)
        _set_root_visible_keyframe(march7, True, F_B7B)

    # 8) ANBY (B4-6C continuous 2F window-shopping stroll browsing SOFT LANDING & MEZZANINE CLINIC, >=3.4m clear of Furina!; B8 natural 1F foreground stroll R->L!)
    def anby_eval(t: float) -> dict:
        if t < T_B7B:
            dt = max(0.0, t - t_b4)
            if dt < 4.0:
                u = dt / 4.0
                rx = lerp(-4.80, -3.55, smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86)
                dist_w, w_stop, w_pin, yaw = abs(rx - (-4.80)), smoothstep(3.45, 4.0, dt), 0.0, lerp(90.0, 168.0, smoothstep(3.45, 4.0, dt))
            elif dt < 19.0:
                rx, dist_w, w_stop, yaw = -3.55, 1.25, 1.0, 168.0
                w_pin = smoothstep(4.0, 4.18, dt) * (1.0 - smoothstep(18.82, 19.0, dt))
            elif dt < 24.5:
                u = (dt - 19.0) / 5.5
                rx = lerp(-3.55, 0.75, smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86)
                w_st_e = max(1.0 - smoothstep(19.0, 19.55, dt), smoothstep(23.95, 24.5, dt))
                dist_w, w_stop, w_pin, yaw = 1.25 + abs(rx - (-3.55)), w_st_e, 0.0, lerp(90.0, 170.0, w_st_e)
            elif dt < 40.5:
                rx, dist_w, w_stop, yaw = 0.75, 5.55, 1.0, 170.0
                w_pin = smoothstep(24.5, 24.68, dt) * (1.0 - smoothstep(40.32, 40.5, dt))
            elif dt < 46.0:
                u = (dt - 40.5) / 5.5
                rx = lerp(0.75, -3.80, smoothstep(0.0, 1.0, u) * 0.14 + u * 0.86)
                w_st_e = max(1.0 - smoothstep(40.5, 41.05, dt), smoothstep(45.45, 46.0, dt))
                dist_w, w_stop, w_pin, yaw = 5.55 + abs(rx - 0.75), w_st_e, 0.0, lerp(-90.0, -192.0, w_st_e)
            else:
                rx, dist_w, w_stop, yaw = -3.80, 10.10, 1.0, -192.0
                w_pin = smoothstep(46.0, 46.18, dt)
            p_walk = anby_c["walk"].sample(dist_w / ANBY_WALK_SPD, loop_mode="loop", loop_fade_sec=0.22)
            p_shop = blend_poses(
                anby_c["think"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                anby_c["relax"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45),
                0.50,
            )
            pose = blend_poses(p_walk, p_shop, w_stop)
            return {
                "root_x": rx, "root_y": 4.92, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose,
                "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False, "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.90,
                "pin_feet": "both" if w_pin > 0.0 else None, "pin_weight": w_pin, "pin_space": "world",
            }
        # Beat 8: Natural 1F foreground stroll R->L at exact 1.00x native stride speed (83cm clear of Belle!)
        dt = max(0.0, t - t_b7b)
        rx = 6.50 - dt * ANBY_WALK_SPD
        pose = anby_c["walk"].sample(dt, loop_mode="loop", loop_fade_sec=0.18)
        return {
            "root_x": rx, "root_y": -2.45, "root_z": 0.0, "yaw_deg": -90.0, "pose": pose,
            "hand_pose": "relaxed", "ground_mode": "feet", "auto_foot_lock": False,
            "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.55,
        }

    if anby_ranges and anby is not None:
        bake_composed_character(anby, fps, duration, anby_eval, "Anby", scene_cut_secs=hard_cuts, frame_ranges=anby_ranges, fluid_pass=True, living_motion=True)
        anby.set_expression("curious", F_B4, stepped=True)
        anby.set_expression("playful_grin", F_B8, stepped=True)
        anby.add_auto_blinks(F_B4, _f(duration, fps), interval_frames=max(24, int(3.8 * fps)))
        _set_root_visible_keyframe(anby, False, 1)
        _set_root_visible_keyframe(anby, True, F_B4)
        _set_root_visible_keyframe(anby, False, F_B7A)
        _set_root_visible_keyframe(anby, True, F_B7B)

    # 9) SILVER WOLF (Exact 3D MallBench contact at (-3.40, 2.20, 0.078): chilling looking down at handheld -> ZERO calm staring, ZERO frozen statue!)
    SW_BENCH_X, SW_BENCH_Y, SW_BENCH_Z = -3.40, 2.20, 0.078
    SW_FOOT_L = Vector((SW_BENCH_X + 0.115, 1.79, 0.0))
    SW_FOOT_R = Vector((SW_BENCH_X - 0.115, 1.81, 0.0))

    def _add_sw_handheld_life(pose, t_now: float, look_down_w: float = 1.0, arm_hold_w: float | None = None) -> None:
        """Keep Silver Wolf naturally alive playing a handheld on MallBench (arms raised CLEAR above lap/thighs — ZERO hand/thigh clipping!)."""
        ah = look_down_w if arm_hold_w is None else arm_hold_w
        apply_additive_arm_rotations(
            pose, silver_wolf,
            {
                "上半身": (3.0 * look_down_w + math.sin(t_now * 1.75) * 3.0, math.sin(t_now * 1.25) * 4.5, math.cos(t_now * 1.45) * 2.2),
                "首": (6.0 * look_down_w + math.sin(t_now * 2.1) * 2.5, math.sin(t_now * 1.4) * 5.0, 0.0),
                "頭": (15.0 * look_down_w + math.sin(t_now * 2.6) * 4.0, math.sin(t_now * 1.65) * 7.5 * look_down_w, 0.0),
                "左腕": (-40.0 * ah + math.sin(t_now * 3.1) * 3.5, 16.0 * ah, 18.0 * ah),
                "右腕": (-40.0 * ah + math.cos(t_now * 2.9) * 3.5, -16.0 * ah, -18.0 * ah),
                "左ひじ": (-58.0 * ah + math.sin(t_now * 3.8) * 4.8, 0.0, 0.0),
                "右ひじ": (-58.0 * ah + math.cos(t_now * 3.5) * 4.8, 0.0, 0.0),
            },
            weight=1.0,
        )

    def sw_eval(t: float) -> dict:
        if t < T_B2:
            p_sit = sw_c["sit_bench"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.50)
            # ONLY looks up from her handheld AFTER Hu Tao's feet actually fly out (`B1_WIPEOUT_T + 0.16s`), NEVER before!
            # Hilarious deadpan sarcastic slow-clap (`Clapping.vrma` raised to chest height!) when Hu Tao slams onto the lobby floor!
            w_watch = smoothstep(B1_WIPEOUT_T + 0.16, B1_WIPEOUT_T + 0.52, t)
            w_clap = smoothstep(B1_APRON_EXIT_T + 0.05, B1_SLIDE_END_T + 0.10, t)
            p_clap = sw_c["clap_u"].sample(max(0.0, t - B1_APRON_EXIT_T) * 0.74, loop_mode="loop", loop_fade_sec=0.35)
            pose = layer_upper_body(p_sit, p_clap, silver_wolf, weight=0.94 * w_clap, include_spine=True, include_head=False, include_arms=True)
            _add_sw_handheld_life(pose, t, look_down_w=1.0 - w_watch, arm_hold_w=(1.0 - w_clap))
            if w_clap > 0.01:
                # Lean forward slightly and raise clapping hands clearly to chest height for unmistakable sarcastic slow-clap!
                apply_additive_arm_rotations(
                    pose, silver_wolf,
                    {
                        "上半身": (8.0 * w_clap, math.sin(t * 2.6) * 3.5 * w_clap, 0.0),
                        "左腕": (-14.0 * w_clap, 0.0, 0.0),
                        "右腕": (-14.0 * w_clap, 0.0, 0.0),
                    },
                    weight=1.0,
                )
            if w_watch > 0.01:
                aim_character_look_and_point(pose, silver_wolf, Vector((SW_BENCH_X, SW_BENCH_Y, 0.0)), 0.0, _hu_tao_b1_world_target(t), look_weight=w_watch)
            return {
                "root_x": SW_BENCH_X, "root_y": SW_BENCH_Y, "root_z": SW_BENCH_Z, "yaw_deg": 0.0,
                "pose": pose, "hand_pose": "open_expressive" if w_clap > 0.35 else "relaxed", "ground_mode": "none",
                "pin_left_world": SW_FOOT_L, "pin_right_world": SW_FOOT_R, "pin_weight": 1.0,
                "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.90, "living_weight_shift": False,
            }
        elif t < T_B8:
            dt = max(0.0, t - t_b4)
            p_sit = sw_c["sit_bench"].sample(1.5 + dt * 1.02, loop_mode="loop", loop_fade_sec=0.50)
            _add_sw_handheld_life(p_sit, t, look_down_w=1.0)
            return {
                "root_x": SW_BENCH_X, "root_y": SW_BENCH_Y, "root_z": SW_BENCH_Z, "yaw_deg": 0.0,
                "pose": p_sit, "hand_pose": "relaxed", "ground_mode": "none",
                "pin_left_world": SW_FOOT_L, "pin_right_world": SW_FOOT_R, "pin_weight": 1.0,
                "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.90, "living_weight_shift": False,
            }
        # Beat 8: Casually chilling on MallBench focused on handheld (NO dancing or music bobbing!)
        dt = max(0.0, t - t_b7b)
        p_sit = sw_c["sit_bench"].sample(3.0 + dt * 1.04, loop_mode="loop", loop_fade_sec=0.50)
        _add_sw_handheld_life(p_sit, t, look_down_w=1.0)
        return {
            "root_x": SW_BENCH_X, "root_y": SW_BENCH_Y, "root_z": SW_BENCH_Z, "yaw_deg": 0.0,
            "pose": p_sit, "hand_pose": "relaxed", "ground_mode": "none",
            "pin_left_world": SW_FOOT_L, "pin_right_world": SW_FOOT_R, "pin_weight": 1.0,
            "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.90, "living_weight_shift": False,
        }

    sw_tracks: dict[str, dict[int, Vector]] = {}
    if sw_ranges and silver_wolf is not None:
        bake_composed_character(
            silver_wolf, fps, duration, sw_eval, "SilverWolf",
            scene_cut_secs=hard_cuts,
            track_bones=["左手首", "右手首"],
            out_tracks=sw_tracks,
            frame_ranges=sw_ranges,
            fluid_pass=True,
            living_motion=True,
        )
        for sec, expr, st in [(0.0, "deadpan", True), (B1_APRON_EXIT_T, "smug_amused", False), (t_b4, "deadpan", True), (t_b8, "deadpan", True)]:
            silver_wolf.set_expression(expr, _f(sec, fps), fade_frames=5, stepped=st)
        silver_wolf.add_auto_blinks(1, _f(duration, fps), interval_frames=max(24, int(4.1 * fps)))
        _set_root_visible_keyframe(silver_wolf, True, 1)
        _set_root_visible_keyframe(silver_wolf, False, F_B2)
        _set_root_visible_keyframe(silver_wolf, True, F_B4)
        _set_root_visible_keyframe(silver_wolf, False, F_B7A)
        _set_root_visible_keyframe(silver_wolf, True, F_B7B)

    # ---------------- 7B. REALISTIC ZERO-CLIPPING, ZERO-POP-IN MALL CROWD + MILLIMETER-GROUNDED ESCALATOR RIDERS ----------------
    # STRICT ARCHITECTURAL & CINEMATOGRAPHY GUARANTEES:
    #   1) ZERO mid-shot visibility pop-ins/pop-outs: every character toggles visibility ONLY on hard cuts (F_B2, F_B4, F_B7A, F_B7B)!
    #   2) ZERO mid-floor teleport wrapping: every shopper wraps ONLY off-camera behind solid mall walls (x = -13.5 / +12.5)!
    #   3) ZERO opposing-lane head-on collisions: L->R inner lanes & R->L outer lanes separated by >= 0.76m!
    #   4) Window shoppers pull OFF the walking highway (y -> 4.86) while browsing so walkers behind glide smoothly past!
    #   5) LIVE core-cast obstacle avoidance + same-lane longitudinal car-following spacing (min_dist >= 0.72m)!
    #   6) Millimeter-grounded Escalator Riders using exact `modern_step_world_xz` + `modern_step_surface_z_at` + slowmo-synced idle!
    _bd_dir = ASSETS_DIR / "animations" / "bandai" / "dataset" / "Bandai-Namco-Research-Motiondataset-2" / "data"
    BANDAI_WALK_002 = _bd_dir / "dataset-2_walk_normal_002.bvh"
    BANDAI_WALK_006 = _bd_dir / "dataset-2_walk_normal_001.bvh"
    BANDAI_WALK_007 = _bd_dir / "dataset-2_walk_normal_007.bvh"
    BANDAI_WALK_008 = _bd_dir / "dataset-2_walk_normal_008.bvh"
    BANDAI_WALK_YOUTH = _bd_dir / "dataset-2_walk_youthful_006.bvh"
    _xc = spec.X_COMB
    _r_1f = [(1, F_B2 - 1), (F_B4, F_B7A - 1), (F_B7B, total_f)]
    _r_1f_open = [(1, F_B2 - 1), (F_B7B, total_f)]  # 1F_MID strictly OFF during side-panel cutaway (ZERO dark under-truss shadow walkers!)
    _r_2f = [(1, total_f)]

    # (key, name, height, floor_z, lane_id, y_pref, y_min, y_max, x_init, dir_x, speed, walk_bvh, active_ranges, browse_x, browse_dur)
    # Every lane_id is strictly ONE-DIRECTION with >= 2.8m initial spacing between shoppers in the same lane!
    _extra_crowd_specs = [
        # --- 1F INNER HIGHWAY L->R (y=3.66, clear of columns y=3.06 & R->L lane y=4.54 by 0.88m!) ---
        ("yae_miko",  "Crowd_YaeMiko",  1.64, 0.0, "1F_LR", 3.66, 3.48, 3.92, -10.5, +1, 1.06, BANDAI_WALK_006,   _r_1f, None, 0.0),
        ("himeko",    "Crowd_Himeko",   1.68, 0.0, "1F_LR", 3.66, 3.48, 3.92,  -5.2, +1, 1.05, BANDAI_WALK_008,   _r_1f, None, 0.0),
        ("lucia",     "Crowd_Lucia",    1.62, 0.0, "1F_LR", 3.66, 3.48, 3.92,   0.4, +1, 1.06, BANDAI_WALK_006,   _r_1f, None, 0.0),
        ("miyabi",    "Crowd_Miyabi",   1.61, 0.0, "1F_LR", 3.66, 3.48, 3.92,   5.8, +1, 1.06, BANDAI_WALK_002,   _r_1f, None, 0.0),
        ("grace",     "Crowd1F_Grace",  1.66, 0.0, "1F_LR", 3.66, 3.48, 3.92,  10.6, +1, 1.06, BANDAI_WALK_008,   _r_1f, None, 0.0),
        # --- 1F OUTER HIGHWAY R->L (y=4.54, smooth continuous motion, ZERO mid-lane stalls!) ---
        ("bronya",    "Crowd_Bronya",   1.62, 0.0, "1F_RL", 4.54, 4.30, 4.92,  10.2, -1, 1.06, BANDAI_WALK_002,   _r_1f, None, 0.0),
        ("chiori",    "Crowd_Chiori",   1.60, 0.0, "1F_RL", 4.54, 4.30, 4.92,   5.0, -1, 1.06, BANDAI_WALK_007,   _r_1f, None, 0.0),
        ("astra_yao", "Crowd_AstraYao", 1.64, 0.0, "1F_RL", 4.54, 4.30, 4.92,  -0.4, -1, 1.08, BANDAI_WALK_YOUTH, _r_1f, None, 0.0),
        ("lingsha",   "Crowd1F_Lingsha",1.63, 0.0, "1F_RL", 4.54, 4.30, 4.92,  -5.8, -1, 1.06, BANDAI_WALK_006,   _r_1f, None, 0.0),
        ("qingque",   "Crowd1F_Qingque",1.52, 0.0, "1F_RL", 4.54, 4.30, 4.92, -10.8, -1, 1.06, BANDAI_WALK_YOUTH, _r_1f, None, 0.0),
        # --- 1F MID CONCOURSE L->R (y=2.04, strictly east of lobby bench, loops off-camera x=-13.5..+12.5!) ---
        ("grace",     "Crowd_Grace",    1.66, 0.0, "1F_MID", 2.04, 1.88, 2.26,  1.2, +1, 1.08, BANDAI_WALK_006,   _r_1f_open, None, 0.0),
        ("koleda",    "Crowd_Koleda",   1.50, 0.0, "1F_MID", 2.04, 1.88, 2.26,  7.6, +1, 1.08, BANDAI_WALK_YOUTH, _r_1f_open, None, 0.0),
        # --- 2F BACK GALLERY INNER HIGHWAY L->R (y=3.92, natively 0.78m clear of 2F_RL y=4.70 & clear of glass rail y=3.55!) ---
        # Strictly tailless mall shoppers (NO yidhari/fugue/tingyun long tails!)
        ("mona",      "Crowd_Mona",     1.56, spec.H_FLOOR, "2F_LR", 3.92, 3.80, 4.06, -10.4, +1, 1.06, BANDAI_WALK_006,   _r_2f, None, 0.0),
        ("chiori",    "Crowd2F_Chiori", 1.60, spec.H_FLOOR, "2F_LR", 3.92, 3.80, 4.06,  -4.8, +1, 1.06, BANDAI_WALK_008,   _r_2f, None, 0.0),
        ("lingsha",   "Crowd2F_Lingsha",1.63, spec.H_FLOOR, "2F_LR", 3.92, 3.80, 4.06,   0.8, +1, 1.06, BANDAI_WALK_YOUTH, _r_2f, None, 0.0),
        ("qingque",   "Crowd_Qingque",  1.52, spec.H_FLOOR, "2F_LR", 3.92, 3.80, 4.06,   6.2, +1, 1.06, BANDAI_WALK_YOUTH, _r_2f, None, 0.0),
        ("grace",     "Crowd2F_GraceB", 1.66, spec.H_FLOOR, "2F_LR", 3.92, 3.80, 4.06,  11.4, +1, 1.06, BANDAI_WALK_008,   _r_2f, None, 0.0),
        # --- 2F BACK GALLERY OUTER HIGHWAY R->L (y=4.70, natively 0.78m clear of 2F_LR -> ZERO crossing slowdown!) ---
        ("anby",      "Crowd_Anby",     1.58, spec.H_FLOOR, "2F_RL", 4.70, 4.56, 4.84,  10.8, -1, 1.06, BANDAI_WALK_007,   _r_2f, None, 0.0),
        ("sushang",   "Crowd_Sushang",  1.57, spec.H_FLOOR, "2F_RL", 4.70, 4.56, 4.84,   5.4, -1, 1.06, BANDAI_WALK_002,   _r_2f, None, 0.0),
        ("seed",      "Crowd_Seed",     1.58, spec.H_FLOOR, "2F_RL", 4.70, 4.56, 4.84,  -0.2, -1, 1.06, BANDAI_WALK_007,   _r_2f, None, 0.0),
        ("astra_yao", "Crowd2F_Astra",  1.64, spec.H_FLOOR, "2F_RL", 4.70, 4.56, 4.84,  -5.6, -1, 1.06, BANDAI_WALK_006,   _r_2f, None, 0.0),
        ("himeko",    "Crowd2F_Himeko", 1.68, spec.H_FLOOR, "2F_RL", 4.70, 4.56, 4.84, -11.0, -1, 1.06, BANDAI_WALK_008,   _r_2f, None, 0.0),
        # --- 2F EAST MEZZANINE CURVED PROMENADE (ONE-WAY from BackGalleryDeck -> curves around x=X_COMB+2.4 -> walks east off-camera x=+12.5! ZERO mid-screen vanish!) ---
        ("lingsha",   "Crowd_Lingsha",  1.63, spec.H_FLOOR, "2F_EAST", 2.12, 1.92, 2.38,  -7.5, +1, 1.06, BANDAI_WALK_006, _r_2f, None, 0.0),
        ("grace",     "Crowd2F_Grace",  1.66, spec.H_FLOOR, "2F_EAST", 2.12, 1.92, 2.38,   1.8, +1, 1.06, BANDAI_WALK_002, _r_2f, None, 0.0),
        ("sweety",    "Crowd_Sweety",   1.58, spec.H_FLOOR, "2F_EAST", 2.12, 1.92, 2.38,   8.4, +1, 1.06, BANDAI_WALK_007, _r_2f, None, 0.0),
        # --- 2F SOUTH GALLERY SHOPPERS (STRICTLY BEAT 8 360-DEG ORBIT — ZERO OBSTRUCTION IN BEATS 1-7!) ---
        ("anby",      "CrowdS360_1",    1.58, spec.H_FLOOR, "2F_SOUTH", -4.85, -5.20, -4.55,  -2.0, +1, 1.04, BANDAI_WALK_008, [(F_B7B, total_f)], None, 0.0),
        ("chiori",    "CrowdS360_2",    1.60, spec.H_FLOOR, "2F_SOUTH", -4.85, -5.20, -4.55,   4.8, +1, 1.04, BANDAI_WALK_007, [(F_B7B, total_f)], None, 0.0),
        ("qingque",   "CrowdS360_3",    1.52, spec.H_FLOOR, "2F_SOUTH2", -5.55, -5.85, -5.25,  7.5, -1, 1.04, BANDAI_WALK_YOUTH, [(F_B7B, total_f)], None, 0.0),
    ]

    # Pre-sample LIVE core-cast positions at every frame so NO crowd shopper EVER walks through ANY core character!
    _core_live_1f: list[list[tuple[float, float]]] = [[] for _ in range(total_f + 2)]
    _core_live_2f: list[list[tuple[float, float]]] = [[] for _ in range(total_f + 2)]
    _core_eval_list = [
        (belle_eval if (belle_ranges and belle is not None) else None, [(1, F_B2 - 1), (F_B7B, total_f)]),
        (furina_eval if (fur_ranges and furina is not None) else None, [(F_B2, F_B7A - 1), (F_B7B, total_f)]),
        (yoimiya_eval if (yoi_ranges and yoimiya is not None) else None, [(F_B4, F_B7A - 1), (F_B7B, total_f)]),
        (burnice_eval if (burnice_ranges and burnice is not None) else None, [(1, F_B2 - 1), (F_B7A, total_f)]),
        (amber_eval if (amber_ranges and amber is not None) else None, [(1, F_B2 - 1), (F_B7A, total_f)]),
        (ellen_eval if (ellen_ranges and ellen is not None) else None, [(F_B2, F_B4 - 1), (F_B7B, total_f)]),
        (march_eval if (march_ranges and march7 is not None) else None, [(F_B2, F_B4 - 1), (F_B7B, total_f)]),
        (anby_eval if (anby_ranges and anby is not None) else None, [(F_B4, F_B7A - 1), (F_B7B, total_f)]),
    ]
    # Lightweight deterministic keyframe positions for core NPCs (sampled every 6 frames & held for blazing 0.05s setup)
    for _fr_c in range(total_f + 2):
        _tc = _fr_c / float(fps)
        # Always protect Silver Wolf bench, Hu Tao Beat 1/3/7A/8 zones, 2F planter, and structural columns!
        _core_live_1f[_fr_c].extend([(-3.3, 1.90), (-3.82, 0.0), (0.0, 3.06), (-4.0, 3.06), (4.0, 3.06)])
        _core_live_2f[_fr_c].extend([
            (_xc + 2.80, 3.00), (_xc + 1.24, 0.0), (_xc + 0.52, 2.02), (_xc + 1.32, 1.62),
            (BF_SIT_X - 0.14, BF_SIT_Y + 1.12), (BF_SIT_X + 0.36, BF_SIT_Y + 1.36),
        ])
        if _fr_c % 4 == 0:
            for _ev_fn, _ev_rngs in _core_eval_list:
                if _ev_fn is None:
                    continue
                if any(_ra <= (_fr_c + 1) <= _rb for _ra, _rb in _ev_rngs):
                    try:
                        _st_c = _ev_fn(_tc)
                        _cx_c, _cy_c, _cz_c = float(_st_c["root_x"]), float(_st_c["root_y"]), float(_st_c["root_z"])
                        if _cz_c > 1.0:
                            _core_live_2f[_fr_c].append((_cx_c, _cy_c))
                        else:
                            _core_live_1f[_fr_c].append((_cx_c, _cy_c))
                    except Exception:
                        pass
        elif _fr_c > 0:
            _core_live_1f[_fr_c] = _core_live_1f[_fr_c - 1]
            _core_live_2f[_fr_c] = _core_live_2f[_fr_c - 1]

    # --- 24FPS STRICT ONE-WAY CAR-FOLLOWING + SOCIAL-FORCE SIMULATOR (ZERO CLIPPING, ZERO POP-IN!) ---
    _dt_sim = 1.0 / float(fps)
    _n_sim = total_f + 2
    _n_ag = len(_extra_crowd_specs)
    _X_OFF_LO, _X_OFF_HI = -15.5, 14.8  # Strictly off-camera behind solid lit mall storefronts!

    def _lane_target_y(lane_id: str, x_pos: float, y_pref: float) -> float:
        # 2F_EAST smoothly transitions from 2F BackGalleryDeck (y=4.08) onto 2F East Mezzanine (y=2.12) ONLY for x >= X_COMB + 1.4 (zero void floating & zero teleport!)
        if lane_id == "2F_EAST":
            u_e = smoothstep(_xc + 1.4, _xc + 3.4, x_pos)
            return lerp(4.08, y_pref, u_e)
        return y_pref

    _ag_x = [float(s[8]) for s in _extra_crowd_specs]
    _ag_y = [_lane_target_y(s[4], float(s[8]), float(s[5])) for s in _extra_crowd_specs]
    _ag_vx = [float(s[9]) * float(s[10]) for s in _extra_crowd_specs]
    _ag_vy = [0.0] * _n_ag
    _ag_yaw = [90.0 if s[9] > 0 else -90.0 for s in _extra_crowd_specs]
    _ag_dist = [float((i * 1.37) % 4.0) for i in range(_n_ag)]
    _ag_browse_timer = [0.0] * _n_ag
    _ag_browsed = [False] * _n_ag
    _crowd_traj: list[list[tuple[float, float, float, float, float]]] = [[] for _ in range(_n_ag)]
    _min_pair_dist = 99.0

    for _fr_s in range(_n_sim):
        for _i, _sp in enumerate(_extra_crowd_specs):
            _cz = float(_sp[3])
            _lid = _sp[4]
            _yp, _ymin, _ymax = float(_sp[5]), float(_sp[6]), float(_sp[7])
            _dx_dir = float(_sp[9])
            _spd = float(_sp[10])
            _bx, _bdur = _sp[13], float(_sp[14])

            # Window-shopper pulls cleanly OFF the highway into storefront alcove (y=4.88) so walkers pass behind freely!
            if _bx is not None and not _ag_browsed[_i] and abs(_ag_x[_i] - float(_bx)) < 0.32:
                _ag_browse_timer[_i] = _bdur
                _ag_browsed[_i] = True

            if _ag_browse_timer[_i] > 0.0:
                _ag_browse_timer[_i] = max(0.0, _ag_browse_timer[_i] - _dt_sim)
                _dvx = 0.0
                _dvy = clamp((4.88 - _ag_y[_i]) * 1.8, -0.55, 0.55)
            else:
                _y_tgt = _lane_target_y(_lid, _ag_x[_i], _yp)
                # Constant, natural human walking pace in cleanly separated one-way lanes (ZERO stalling, ZERO walk-in-place, ZERO stuttering!)
                _dvx = _dx_dir * _spd
                _dvy = clamp((_y_tgt - _ag_y[_i]) * 1.4, -0.45, 0.45)

            # Gentle lateral-only avoidance from static core props/characters (never reverses or stalls forward walking!)
            _fx, _fy = 0.0, 0.0
            for _ox, _oy in (_core_live_2f[_fr_s] if _cz > 1.0 else _core_live_1f[_fr_s]):
                _ddx = _ag_x[_i] - _ox
                _ddy = _ag_y[_i] - _oy
                _d2 = _ddx * _ddx + _ddy * _ddy
                if 1e-6 < _d2 < 1.00:
                    _d = math.sqrt(_d2)
                    _push = ((1.00 - _d) / 1.00) * 1.4
                    _fy += (_ddy / _d if abs(_ddy) > 0.08 else 1.0) * _push

            # NEVER push 2F gallery walkers toward the glass railing (y=3.55)!
            if _cz > 1.0 and _lid != "2F_EAST" and _ag_y[_i] < 4.10:
                _fy = max(0.0, _fy)

            _nvx = _dvx + _fx
            _nvy = _dvy + _fy
            _nspd = math.hypot(_nvx, _nvy)
            if _nspd > _spd * 1.12:
                _nvx *= (_spd * 1.12) / _nspd
                _nvy *= (_spd * 1.12) / _nspd

            _ag_vx[_i] = lerp(_ag_vx[_i], _nvx, 0.16)
            _ag_vy[_i] = lerp(_ag_vy[_i], _nvy, 0.16)
            _ag_x[_i] += _ag_vx[_i] * _dt_sim
            # Smooth continuous corridor clamp for 2F_EAST (eliminates the 1-frame 1.3m teleport jump at x = X_COMB + 1.5!)
            if _lid == "2F_EAST":
                _y_c_cur = _lane_target_y(_lid, _ag_x[_i], _yp)
                _y_lo_c, _y_hi_c = _y_c_cur - 0.24, _y_c_cur + 0.24
            else:
                _y_lo_c, _y_hi_c = _ymin, _ymax
            _ag_y[_i] = clamp(_ag_y[_i] + _ag_vy[_i] * _dt_sim, _y_lo_c, _y_hi_c)

            # Wrap STRICTLY OFF-CAMERA behind solid mall walls (-13.5 / +12.5)!
            if _dx_dir > 0 and _ag_x[_i] > _X_OFF_HI:
                _ag_x[_i] = _X_OFF_LO
                _ag_y[_i] = _lane_target_y(_lid, _X_OFF_LO, _yp)
                _ag_browsed[_i] = False
            elif _dx_dir < 0 and _ag_x[_i] < _X_OFF_LO:
                _ag_x[_i] = _X_OFF_HI
                _ag_y[_i] = _lane_target_y(_lid, _X_OFF_HI, _yp)
                _ag_browsed[_i] = False

        # 3-iteration same-lane pair-separation pass (lanes are already >=0.78m apart -> ZERO opposing-lane braking!)
        for _pass_sep in range(3):
            for _i in range(_n_ag):
                _lid_i = _extra_crowd_specs[_i][4]
                for _j in range(_i + 1, _n_ag):
                    if _extra_crowd_specs[_j][4] != _lid_i:
                        continue
                    _ddx = _ag_x[_i] - _ag_x[_j]
                    _ddy = _ag_y[_i] - _ag_y[_j]
                    _d = math.hypot(_ddx, _ddy)
                    if 1e-5 < _d < 0.72:
                        _ov = 0.5 * (0.72 - _d)
                        _nx, _ny = _ddx / _d, _ddy / _d
                        _ag_x[_i] += _nx * _ov * 0.75
                        _ag_x[_j] -= _nx * _ov * 0.75
                        _ag_y[_i] += _ny * _ov * 0.45
                        _ag_y[_j] -= _ny * _ov * 0.45

        for _i, _sp in enumerate(_extra_crowd_specs):
            # Measure min visible pair distance for diagnostic verification
            if -9.0 <= _ag_x[_i] <= 9.0:
                for _j in range(_i + 1, _n_ag):
                    if abs(float(_extra_crowd_specs[_j][3]) - float(_sp[3])) < 0.5 and -9.0 <= _ag_x[_j] <= 9.0:
                        _d_chk = math.hypot(_ag_x[_i] - _ag_x[_j], _ag_y[_i] - _ag_y[_j])
                        if _d_chk < _min_pair_dist:
                            _min_pair_dist = _d_chk
            _spd_now = math.hypot(_ag_vx[_i], _ag_vy[_i])
            _ag_dist[_i] += _spd_now * _dt_sim
            if _ag_browse_timer[_i] > 0.0:
                _des_yaw = 176.0
            elif _spd_now > 0.16:
                _des_yaw = math.degrees(math.atan2(_ag_vx[_i], -_ag_vy[_i]))
                # On straight walkways, keep natural forward travel heading (<= +-10 deg) so NO shopper ever turns diagonally into a railing!
                if _sp[4] != "2F_EAST":
                    _base_yaw = 90.0 if float(_sp[9]) > 0 else -90.0
                    _d_lane = ((_des_yaw - _base_yaw + 180.0) % 360.0) - 180.0
                    _des_yaw = _base_yaw + clamp(_d_lane, -10.0, 10.0)
            else:
                _des_yaw = _ag_yaw[_i]
            _dyaw = ((_des_yaw - _ag_yaw[_i] + 180.0) % 360.0) - 180.0
            _ag_yaw[_i] += _dyaw * 0.14
            _crowd_traj[_i].append((_ag_x[_i], _ag_y[_i], _ag_yaw[_i], _ag_dist[_i], clamp(_spd_now / max(0.4, float(_sp[10])), 0.0, 1.0)))

    # Automated 0-teleport audit across all visible frames (-10.5 <= x <= 10.5):
    _max_vis_step = 0.0
    _tele_count = 0
    for _i_chk, _tr_chk in enumerate(_crowd_traj):
        for _k_chk in range(1, len(_tr_chk)):
            _x0c, _y0c = _tr_chk[_k_chk - 1][0], _tr_chk[_k_chk - 1][1]
            _x1c, _y1c = _tr_chk[_k_chk][0], _tr_chk[_k_chk][1]
            if -10.5 <= _x0c <= 10.5 and -10.5 <= _x1c <= 10.5:
                _ds_chk = math.hypot(_x1c - _x0c, _y1c - _y0c)
                if _ds_chk > _max_vis_step:
                    _max_vis_step = _ds_chk
                if _ds_chk > 0.14:
                    _tele_count += 1
    print(f"[blender_scene_fluid] Pedestrian sim complete: {_n_ag} one-way shoppers, min visible pair dist = {_min_pair_dist:.2f}m, max_1f_step={_max_vis_step:.3f}m, teleports={_tele_count}", flush=True)

    from blender_studio.look_style import get_look_style as _get_crowd_style
    import json as _json_crowd
    import time as _time_crowd
    _t_crowd0 = _time_crowd.time()
    _crowd_cache_dir = ASSETS_DIR.parent / "build" / "crowd_cache" / _get_crowd_style()

    def _load_crowd_rig_fast(ck: str, cn: str, ch: float) -> CharacterRig:
        c_blend = _crowd_cache_dir / f"{ck}.blend"
        c_meta = _crowd_cache_dir / f"{ck}.json"
        if c_blend.exists() and c_meta.exists():
            meta = _json_crowd.loads(c_meta.read_text(encoding="utf-8"))
            col_name = meta["collection"]
            with bpy.data.libraries.load(str(c_blend), link=False) as (data_from, data_to):
                if col_name in data_from.collections:
                    data_to.collections = [col_name]
            app_col = data_to.collections[0] if data_to.collections else None
            if app_col is not None:
                scene.collection.children.link(app_col)
                objs = list(app_col.objects)
                root_o = next((o for o in objs if o.parent is None and o.type == "EMPTY"), None)
                arm_o = next((o for o in objs if o.type == "ARMATURE"), None)
                meshes_o = [o for o in objs if o.type == "MESH"]
                mesh_o = max(meshes_o, key=lambda o: len(o.data.vertices)) if meshes_o else None
                if root_o is None and arm_o is not None:
                    root_o = arm_o.parent or arm_o
                if root_o is not None and arm_o is not None and mesh_o is not None:
                    root_o.name = f"{cn}_Root"
                    arm_o.name = f"{cn}_Armature"
                    mesh_o.name = f"{cn}_Mesh"
                    for _mo in meshes_o:
                        _mo.pass_index = 1
                    rig_c = CharacterRig(cn, root_o, arm_o, mesh_o)
                    rig_c.target_height = float(meta.get("target_height", ch))
                    rig_c.rest_sole_z = float(meta.get("rest_sole_z", 0.0))
                    rig_c.rest_ankle_z = float(meta.get("rest_ankle_z", 0.07))
                    rig_c.rest_toe_z = float(meta.get("rest_toe_z", 0.015))
                    rig_c.rest_hip_z = float(meta.get("rest_hip_z", 0.90))
                    if isinstance(meta.get("jname_map"), dict):
                        rig_c._jname_map.update(meta["jname_map"])
                    return rig_c
        return CharacterRig.load(ck, name=cn, target_height=ch, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False)

    _extra_crowd_rigs: list[tuple[CharacterRig, list[tuple[int, int]]]] = []
    for _ci, _sp in enumerate(_extra_crowd_specs):
        _ck, _cn, _ch, _cz = _sp[0], _sp[1], float(_sp[2]), float(_sp[3])
        _cbvh, _craw = _sp[11], _sp[12]
        _crngs = _intersect_ranges(render_ranges, _craw)
        if not _crngs:
            continue
        try:
            _crig = _load_crowd_rig_fast(_ck, _cn, _ch)
            _cclip = load_retargeted_clip(_crig, _cbvh, auto_yaw_align=True, use_hips_xy=False, clip_cache=clip_cache)
            _cidle = load_retargeted_clip(_crig, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache)
            _csurf = flat_upper_surface_fn if _cz > 1.0 else flat_ground_surface_fn
            _traj_i = _crowd_traj[_ci]

            def _make_crowd_eval(cl=_cclip, cl_i=_cidle, zf=_cz, sf=_csurf, nm=_cn, trj=_traj_i, idx=_ci):
                def _ev(t: float) -> dict:
                    fi = min(len(trj) - 1, max(0, int(round(t * fps))))
                    rx, ry, yaw, dist_w, spd_w = trj[fi]
                    p_w = cl.sample(dist_w / 1.08, loop_mode="loop", loop_fade_sec=0.22)
                    if spd_w < 0.92:
                        p_id = cl_i.sample(t * 0.92 + idx * 1.1, loop_mode="loop", loop_fade_sec=0.45)
                        pose = blend_poses(p_id, p_w, smoothstep(0.08, 0.85, spd_w))
                    else:
                        pose = p_w
                    return {
                        "root_x": rx, "root_y": ry, "root_z": zf, "yaw_deg": yaw,
                        "pose": pose, "clip_id": f"{nm}_walk", "ground_mode": "feet",
                        "auto_foot_lock": False, "surface_z_fn": sf, "living_weight": 0.0,
                    }
                return _ev

            bake_composed_character(_crig, fps, duration, _make_crowd_eval(), _cn, scene_cut_secs=hard_cuts, frame_ranges=_crngs, fluid_pass=False, living_motion=False)
            _crig.set_expression("playful_grin" if (_ci % 3 == 0) else "normal_closed", 1, stepped=True)
            _crig.add_auto_blinks(1, total_f, interval_frames=max(28, int((3.2 + (_ci % 5) * 0.45) * fps)))
            _set_root_visible_keyframe(_crig, False, 1)
            for _ra, _rb in _craw:
                _set_root_visible_keyframe(_crig, True, _ra)
                if _rb < total_f:
                    _set_root_visible_keyframe(_crig, False, _rb + 1)
            _extra_crowd_rigs.append((_crig, _crngs))
        except Exception as _ce:
            print(f"[blender_scene_fluid] WARN crowd '{_ck}' skipped: {_ce}", flush=True)

    # --- 1 MILLIMETER-GROUNDED ESCALATOR RIDER (EscRider1 ONLY, timed to walk off during "so you can just walk off like a normal person"!) ---
    # Solve exact step index so she crosses X_COMB - 0.14 right at t_target_exit (~75.5s raw, middle of "walk off" narration 73.76..78.78s!).
    _t_target_exit = min(t_b6c - 3.5, t_b6b + 4.35)
    _esc_rider_specs = [
        # (char_key, name, height, t_ref, x_ref, y_lane_esc, y_exit_2f, active_ranges)
        ("lucia",  "Crowd_EscRider1", 1.62, _t_target_exit, spec.X_COMB - 0.14, -0.06, 2.08, [(F_B4, F_B7A - 1)]),
    ]
    for _ridx, (_rk, _rn, _rh, _rt_ref, _rx_ref, _ry_esc, _ry_exit, _rranges) in enumerate(_esc_rider_specs):
        _rrngs = _intersect_ranges(render_ranges, _rranges)
        if not _rrngs:
            continue
        try:
            _rrig = _load_crowd_rig_fast(_rk, _rn, _rh)
            _rwalk = load_retargeted_clip(_rrig, BANDAI_WALK_006, auto_yaw_align=True, use_hips_xy=False, clip_cache=clip_cache)
            _ridle = load_retargeted_clip(_rrig, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache)
            _rstep = find_modern_step_at_x(_rx_ref, _rt_ref)

            # Find exact frame this step reaches the 2F comb exit (wx >= X_COMB - 0.14)
            _t_exit_esc = duration + 5.0
            for _ts_f in range(max(1, _rranges[0][0]), min(total_f, _rranges[-1][1]) + 1):
                _ts_sec = (_ts_f - 1) / float(fps)
                _wx_chk, _wz_chk, _zn_chk = modern_step_world_xz(_rstep, _ts_sec)
                if _zn_chk in ("top_flat", "top_dive") and _wx_chk >= (spec.X_COMB - 0.14):
                    _t_exit_esc = _ts_sec
                    break

            _neutral_stand = PoseSample(rotations={})

            def _make_rider_eval(st_i=_rstep, t_ex=_t_exit_esc, y_e=_ry_esc, y_2=_ry_exit, rw=_rwalk, ri=_ridle, rrig=_rrig, nm=_rn, idx=_ridx):
                t_ex_sl0 = integrate_monotonic_time(t_ex, slowmo_windows)
                wx_ex, wz_ex, _ = modern_step_world_xz(st_i, t_ex)
                # Pre-integrate a true constant-speed arc-length walk-off trajectory (ZERO dt*v_cur doubling,
                # ZERO 2.40 m/s rollerblade skating, smooth gentle exit veer after clearing the comb plate!)
                _dt_sub = 0.005
                _n_sub = int(8.0 / _dt_sub) + 1
                _tbl_x = [wx_ex - 0.085]
                _tbl_y = [y_e]
                _tbl_ph = [0.0]
                _tbl_yaw = [90.0]
                _v_walk = 1.04
                for _si in range(1, _n_sub):
                    _dt_s = _si * _dt_sub
                    _spd = lerp(V_ESC * 0.55, _v_walk, smoothstep(0.0, 0.75, _dt_s))
                    # Walk straight forward past the comb first, then gently curve up to ~32 deg into open 2F walkway
                    _ang_rad = math.radians(32.0 * smoothstep(0.55, 2.20, _dt_s))
                    _dir_y = 1.0 if y_2 >= y_e else -1.0
                    _vx = _spd * math.cos(_ang_rad)
                    _vy = _dir_y * _spd * math.sin(_ang_rad)
                    _tbl_x.append(_tbl_x[-1] + _vx * _dt_sub)
                    _tbl_y.append(_tbl_y[-1] + _vy * _dt_sub)
                    _tbl_ph.append(_tbl_ph[-1] + (_spd / _v_walk) * _dt_sub)
                    _tbl_yaw.append(math.degrees(math.atan2(_vx, -_vy)))

                def _ev(t: float) -> dict:
                    t_sl = integrate_monotonic_time(t, slowmo_windows)
                    # Dead-flat standing lower body + LookAround strictly on upper body -> BOTH boots stay 100% flat & level on the single step tread (ZERO heel float!)
                    p_look = ri.sample(t_sl * 0.65 + idx * 1.3, loop_mode="loop", loop_fade_sec=0.45)
                    p_ride = layer_upper_body(_neutral_stand, p_look, rrig, weight=0.72, include_spine=True, include_head=True, include_arms=True)
                    if t < t_ex:
                        wx, wz, _zn = modern_step_world_xz(st_i, t)
                        # Center BOTH boots cleanly inside the single 39.6cm flat step tread (root_x = wx - 0.085 puts heels at wx-0.105, toes at wx+0.125!)
                        rx = wx - 0.085
                        return {
                            "root_x": rx, "root_y": y_e, "root_z": wz - 0.008, "yaw_deg": 90.0,
                            "pose": p_ride, "clip_id": f"{nm}_ride", "ground_mode": "feet",
                            "auto_foot_lock": False,
                            "surface_z_fn": lambda x_q, _y_q, si=st_i, t_q=t: modern_step_surface_z_at(si, t_q, x_q) - 0.008,
                            "living_weight": 0.0,
                        }
                    # Natural REAL WALL-CLOCK 1.0x exit off top comb plate (speed-matched walk cycle, ZERO skating, ZERO pops!)
                    dt_ex = clamp(t - t_ex, 0.0, 7.99)
                    _fidx = dt_ex / _dt_sub
                    _i0 = min(len(_tbl_x) - 2, int(_fidx))
                    _frac = _fidx - _i0
                    rx = lerp(_tbl_x[_i0], _tbl_x[_i0 + 1], _frac)
                    ry = lerp(_tbl_y[_i0], _tbl_y[_i0 + 1], _frac)
                    yaw = lerp(_tbl_yaw[_i0], _tbl_yaw[_i0 + 1], _frac)
                    walk_ph = lerp(_tbl_ph[_i0], _tbl_ph[_i0 + 1], _frac)
                    w_walk = smoothstep(0.0, 0.55, dt_ex)
                    p_walk = rw.sample(walk_ph * 0.96, loop_mode="loop", loop_fade_sec=0.24)
                    pose = blend_poses(p_ride, p_walk, w_walk)
                    rz = lerp(wz_ex - 0.008, spec.H_FLOOR, smoothstep(0.0, 0.40, dt_ex))
                    return {
                        "root_x": rx, "root_y": ry, "root_z": rz, "yaw_deg": yaw,
                        "pose": pose, "clip_id": f"{nm}_ride", "ground_mode": "feet",
                        "auto_foot_lock": False, "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.0,
                    }
                return _ev

            bake_composed_character(_rrig, fps, duration, _make_rider_eval(), _rn, scene_cut_secs=hard_cuts, frame_ranges=_rrngs, fluid_pass=False, living_motion=False)
            _rrig.set_expression("normal_closed", 1, stepped=True)
            _rrig.add_auto_blinks(1, total_f, interval_frames=max(28, int(3.8 * fps)))
            _set_root_visible_keyframe(_rrig, False, 1)
            for _ra, _rb in _rranges:
                _set_root_visible_keyframe(_rrig, True, _ra)
                if _rb < total_f:
                    _set_root_visible_keyframe(_rrig, False, _rb + 1)
            _extra_crowd_rigs.append((_rrig, _rrngs))
        except Exception as _re:
            print(f"[blender_scene_fluid] WARN escalator rider '{_rk}' skipped: {_re}", flush=True)

    print(f"[blender_scene_fluid] Loaded {len(_extra_crowd_rigs)} zero-clip shoppers + grounded escalator riders in {_time_crowd.time() - _t_crowd0:.1f}s", flush=True)

    # --- EXPORT EXACT MILLISECOND-ACCURATE 3D FOOTSTEP & IMPACT FOLEY CUES TO `foley_cues_f*.json` (race-free!) ---
    try:
        _f0_tag = render_ranges[0][0] if render_ranges else 1
        _fc_path = ASSETS_DIR.parent / "build" / "invented-escalator-blender-fluid" / f"foley_cues_f{_f0_tag}.json"
        _fc = {}
        _fc["events"] = {
            "b1_ride_t0": round(float(B1_RIDE_T0), 4),
            "b1_skid_t0": round(float(B1_SKID_T0), 4),
            "b1_wipeout_t": round(float(B1_WIPEOUT_T), 4),
            "b1_belt_hit_t": round(float(B1_FALL_DONE_T), 4),
            "b1_apron_exit_t": round(float(B1_APRON_EXIT_T), 4),
            "b1_lobby_stop_t": round(float(B1_SLIDE_END_T), 4),
            "t_b2": round(float(t_b2), 4),
            "t_b3_step_off": round(float(T_B3_STEP_OFF), 4),
            "t_b3_trip_start": round(float(T_B3_TRIP_START), 4),
            "t_b3_impact": round(float(T_B3_IMPACT), 4),
            "t_b4": round(float(t_b4), 4),
            "t_peel0": round(float(t_peel0), 4),
            "t_b7a": round(float(t_b7a), 4),
            "t_toe_pinch": round(float(T_TOE_PINCH), 4),
            "t_toe_pop": round(float(T_TOE_POP), 4),
            "t_b7a_sit": round(float(T_B7A_SIT_HIT), 4),
            "t_b7b": round(float(t_b7b), 4),
            "t_comb_glide_end": round(float(T_COMB_GLIDE_END), 4),
            "t_b8": round(float(t_b8), 4),
        }

        def _detect_footsteps(tracks_dict: dict, bone_names: list[str], t_lo: float, t_hi: float, surf_fn_f, min_gap_s: float = 0.24, lift_delta: float = 0.028) -> list[float]:
            hits_s = []
            for bn in bone_names:
                tr = tracks_dict.get(bn)
                if not tr:
                    continue
                frs = sorted(fr for fr in tr.keys() if t_lo <= (fr - 1) / float(fps) <= t_hi)
                if len(frs) < 4:
                    continue
                hs = [float(tr[fr].z) - float(surf_fn_f((fr - 1) / float(fps), float(tr[fr].x), float(tr[fr].y))) for fr in frs]
                # Use relative baseline so heels (0.15m), loafers (0.09m), and bare feet (0.075m) all detect 100% accurately!
                base_h = sorted(hs)[max(0, int(len(hs) * 0.12))]
                in_air = False
                for k in range(1, len(frs) - 1):
                    hr = hs[k] - base_h
                    if hr >= lift_delta:
                        in_air = True
                    elif in_air and hr <= 0.016 and hs[k] <= hs[k - 1] + 0.004:
                        hits_s.append(round((frs[k] - 1) / float(fps), 4))
                        in_air = False
            hits_s.sort()
            dedup = []
            for ts in hits_s:
                if not dedup or ts - dedup[-1] >= min_gap_s:
                    dedup.append(ts)
            return dedup

        if hu_tao_tracks:
            _b1_w = _detect_footsteps(hu_tao_tracks, ["左足首", "右足首"], 0.05, B1_RIDE_T0 + 0.15, lambda t_q, x_q, y_q: belt_surface_fn(x_q, y_q), min_gap_s=0.26, lift_delta=0.026)
            if _b1_w:
                _fc["b1_walk_steps"] = _b1_w
            _b7b_w = _detect_footsteps(hu_tao_tracks, ["左足首", "右足首"], T_COMB_GLIDE_END - 0.1, t_b8 - 0.1, lambda t_q, x_q, y_q: spec.H_FLOOR, min_gap_s=0.26, lift_delta=0.024)
            if _b7b_w:
                _fc["b7b_exit_steps"] = _b7b_w
            _b8_w = _detect_footsteps(hu_tao_tracks, ["左足首", "右足首"], t_b8 + 0.1, duration - 0.2, lambda t_q, x_q, y_q: spec.H_FLOOR, min_gap_s=0.28, lift_delta=0.024)
            if _b8_w:
                _fc["b8_dance_steps"] = _b8_w
        if bf_tracks:
            _b7a_h = _detect_footsteps(bf_tracks, ["左足首", "右足首"], T_TOE_POP - 0.05, T_B7A_SIT_HIT - 0.10, lambda t_q, x_q, y_q: spec.H_FLOOR, min_gap_s=0.20, lift_delta=0.024)
            if _b7a_h:
                _fc["b7a_bare_hops"] = _b7a_h
        # Export Silver Wolf's exact 3D hand-palm clap contact timestamps in Beat 1 lobby (`20.0s..t_b2`)!
        if sw_tracks and "左手首" in sw_tracks and "右手首" in sw_tracks:
            _sw_l, _sw_r = sw_tracks["左手首"], sw_tracks["右手首"]
            _sw_frs = sorted(fr for fr in _sw_l.keys() if fr in _sw_r and (B1_APRON_EXIT_T + 0.10) <= (fr - 1) / float(fps) <= (t_b2 - 0.10))
            if len(_sw_frs) >= 5:
                _ds = [float((_sw_l[fr] - _sw_r[fr]).length) for fr in _sw_frs]
                _claps = []
                for k in range(1, len(_sw_frs) - 1):
                    if _ds[k] <= _ds[k - 1] and _ds[k] <= _ds[k + 1] and _ds[k] < 0.24:
                        ts_c = round((_sw_frs[k] - 1) / float(fps), 4)
                        if not _claps or ts_c - _claps[-1] >= 0.20:
                            _claps.append(ts_c)
                if _claps:
                    _fc["sw_b1_claps"] = _claps
        _fc_path.write_text(_json_crowd.dumps(_fc, indent=2), encoding="utf-8")
    except Exception as _fce:
        print(f"[blender_scene_fluid] WARN foley_cues export: {_fce}", flush=True)

    # Guarantee EVERY character mesh material (core cast, high heels, bare feet, & cached crowd!) emits `CharMask = 1.0` AOV
    # so Blender 4.5 EEVEE Next cleanly isolates 2D anime faces/bodies from environment-only Kuwahara & SOBEL Normal ink!
    _cm_tagged = set()
    for _obj in bpy.data.objects:
        if _obj.type != "MESH":
            continue
        _is_char_mesh = (_obj.pass_index == 1) or any(
            k in _obj.name.lower() for k in ("hutao", "heel", "barefoot", "toenail", "crowd", "furina", "march", "silverwolf", "belle", "amber", "burnice", "ellen", "robin", "sparkle")
        )
        if not _is_char_mesh:
            continue
        for _slot in _obj.material_slots:
            _m = _slot.material
            if not _m or _m.name in _cm_tagged or not _m.use_nodes or not _m.node_tree:
                continue
            _cm_tagged.add(_m.name)
            _nt = _m.node_tree
            if any(n.type == "BSDF_TRANSPARENT" for n in _nt.nodes) and not any(n.type in ("EMISSION", "BSDF_PRINCIPLED", "BSDF_DIFFUSE") for n in _nt.nodes):
                continue
            if not any(n.type == "OUTPUT_AOV" and getattr(n, "aov_name", "") == "CharMask" for n in _nt.nodes):
                _an = _nt.nodes.new("ShaderNodeOutputAOV")
                _an.aov_name = "CharMask"
                _an.inputs["Value"].default_value = 1.0

    # ---------------- 8. CINEMATOGRAPHY: DYNAMIC VERTICAL 9:16 3/4 DIAGONAL & CURVED CRANE SHOTS! ----------------
    from blender_studio.look_style import is_witness_noir as _is_witness_cam
    _witness_cine = _is_witness_cam()
    _cam_fstop = 1.4 if _witness_cine else 5.0
    cam, tgt = create_studio_camera(scene, "MainCamera", location=(-5.6, -4.3, 1.15), target=(-4.0, 0.0, 0.94), lens=32.0, use_dof=True, fstop=_cam_fstop)
    cam_rig = None
    if _witness_cine:
        # Gimbal-lock-free Dutch-Roll camera rig: `cam_rig` tracks `tgt` while child `cam` rolls purely around local lens Z-axis!
        cam_rig = bpy.data.objects.new("MainCamera_Rig", None)
        cam_rig.location = cam.location.copy()
        scene.collection.objects.link(cam_rig)
        for c_old in list(cam.constraints):
            cam.constraints.remove(c_old)
        trk_r = cam_rig.constraints.new(type="TRACK_TO")
        trk_r.target = tgt
        trk_r.track_axis = "TRACK_NEGATIVE_Z"
        trk_r.up_axis = "UP_Y"
        cam.parent = cam_rig
        cam.location = Vector((0.0, 0.0, 0.0))
        cam.rotation_euler = (0.0, 0.0, 0.0)

    # Highlight the bright Hero Step right on the lower-mid slope at Beat 5A so it rides visibly up through Beats 5A -> 5C -> 6B!
    hero_idx = mech["HERO_STEP_IDX"]
    best_hero = find_modern_step_at_x(0.30, t_b5a)
    if best_hero != hero_idx:
        old_b = list(mech["steps"][hero_idx]["root"].children)
        new_b = list(mech["steps"][best_hero]["root"].children)
        for ob, nb in zip(old_b, new_b):
            if ob.type == "MESH" and nb.type == "MESH":
                ob.data, nb.data = nb.data, ob.data
        hero_idx = best_hero

    h5a_0 = modern_step_world_xz(hero_idx, t_b5a + 0.4)
    h5a_1 = modern_step_world_xz(hero_idx, t_b5b - 0.5)
    h5c_0 = modern_step_world_xz(hero_idx, t_b5c + 0.5)
    h5c_1 = modern_step_world_xz(hero_idx, t_b6a - 0.4)
    b2_0 = rigid_step_world_xz(STEP_RIGID_B23, t_b2)
    b2_mid = rigid_step_world_xz(STEP_RIGID_B23, lerp(t_b2, T_B3_STEP_OFF, 0.55))
    b2_1 = rigid_step_world_xz(STEP_RIGID_B23, t_b3 - 0.06)
    b3_0 = rigid_step_world_xz(STEP_RIGID_B23, t_b3)
    b3_mid = rigid_step_world_xz(STEP_RIGID_B23, lerp(t_b3, T_B3_STEP_OFF, 0.55))
    bf_0 = modern_step_world_xz(STEP_BAREFOOT, t_b7a)
    cb_0 = modern_step_world_xz(STEP_COMB, t_b7b)

    s_t1 = lerp(B1_FALL_DONE_T, B1_APRON_EXIT_T, 0.50)
    s_x1, _ = ramp_sim["sample"](s_t1)
    s_x2, _ = ramp_sim["sample"](B1_APRON_EXIT_T)

    _b1_mid_t = lerp(B1_RIDE_T0, B1_SKID_T0, 0.50)
    _b1_mid_x = _hu_tao_b1_x_approx(_b1_mid_t)
    _t_toes_att = _find_phrase_sec(timeline, "toes attached", lerp(t_b8, duration, 0.48), search_from=t_b8)
    _t_b8_mid = lerp(t_b8, _t_toes_att, 0.52)

    if _witness_cine:
        # 'THE WITNESS' KINETIC CINEMA CHOREOGRAPHY: Seamless sweeping Beat 1 hero open (NO jarring 3.2s mid-stride cut!),
        # deliberate composed Beat 5B motor cut (ZERO whip-pan!), wide pulled-back Beat 6B flattening view, & lush oval bokeh!
        cam_shots = [
            # SHOT 1A (WALLPAPER-GRADE CONTINUOUS HERO ARC 0.0s -> B1_WIPEOUT_T!)
            # Tight floor-skimming leg & high-heel stride -> sweeping downhill-3/4 kinetic zoom onto her legs, high heels & striped 30-deg rubber ramp
            # (f/3.2-3.8 keeps Hu Tao 100% razor-sharp with ZERO doubling while preserving lush skyline bokeh!)
            [
                (0.00, (B1_WALK_START_X + 1.18, -1.35, 0.28), (B1_WALK_START_X + 0.04, 0.0, 0.36), 62.0, +3.0, 3.4),
                (2.55, (_hu_tao_b1_x_approx(2.55) - 0.85, -1.38, belt_surface_fn(_hu_tao_b1_x_approx(2.55), 0.0) + 0.52), (_hu_tao_b1_x_approx(2.55) + 0.14, 0.0, belt_surface_fn(_hu_tao_b1_x_approx(2.55), 0.0) + 0.36), 56.0, -4.0, 3.4),
                (B1_RIDE_T0 + 0.65, (_hu_tao_b1_x_approx(B1_RIDE_T0 + 0.65) - 0.88, -1.48, belt_top_z(_hu_tao_b1_x_approx(B1_RIDE_T0 + 0.65)) + 0.62), (_hu_tao_b1_x_approx(B1_RIDE_T0 + 0.65) + 0.12, 0.0, belt_top_z(_hu_tao_b1_x_approx(B1_RIDE_T0 + 0.65)) + 0.42), 52.0, -5.0, 3.4),
                (_b1_mid_t, (_b1_mid_x - 0.78, -1.68, belt_top_z(_b1_mid_x) + 0.76), (_b1_mid_x + 0.08, 0.02, belt_top_z(_b1_mid_x) + 0.52), 46.0, -4.0, 3.4),
                # Tight dramatic leg & slipping high-heel zoom (downhill-side 3/4 so BOTH slipping high heels & striped ramp stay 100% unobstructed!)
                (B1_SKID_T0, (B1_PEAK_X - 0.82, -1.52, belt_top_z(B1_PEAK_X) + 0.62), (B1_PEAK_X + 0.08, 0.0, belt_top_z(B1_PEAK_X) + 0.38), 54.0, -5.5, 3.4),
                (B1_WIPEOUT_T - 0.04, (B1_SLIP_START_X - 0.86, -1.68, belt_top_z(B1_SLIP_START_X) + 0.60), (B1_SLIP_START_X + 0.04, 0.0, belt_top_z(B1_SLIP_START_X) + 0.42), 48.0, -6.0, 3.4),
            ],
            # SHOT 1B — Beat 1 Butt-Slide & Lobby Payoff: VERY CLOSE directly behind Hu Tao as she slips & slides down toward the lens ->
            # stays VERY CLOSE right beside her thighs showing her dazed face, body & Silver Wolf, Belle & Amber reacting in the lobby!
            [
                (B1_WIPEOUT_T, (B1_SLIP_START_X - 0.88, -0.58, belt_top_z(B1_SLIP_START_X) + 0.34), (B1_SLIP_START_X + 0.10, 0.0, belt_top_z(B1_SLIP_START_X) + 0.42), 38.0, +4.0, 3.6),
                (B1_FALL_DONE_T, (B1_FALL_END_X - 0.86, -0.66, max(0.36, belt_top_z(B1_FALL_END_X) + 0.30)), (B1_FALL_END_X + 0.08, 0.0, belt_top_z(B1_FALL_END_X) + 0.36), 36.0, +3.0, 3.6),
                (s_t1, (s_x1 - 0.84, -0.78, max(0.34, belt_top_z(s_x1) + 0.28)), (s_x1 + 0.06, 0.0, belt_top_z(s_x1) + 0.34), 34.0, +2.0, 3.6),
                (B1_APRON_EXIT_T, (s_x2 - 0.72, -1.18, 0.36), (s_x2 + 0.12, 0.25, 0.42), 28.0, +1.5, 3.8),
                (B1_SLIDE_END_T + 0.22, (B1_SIT_X + 0.26, -1.30, 0.36), (B1_SIT_X + 0.38, 1.45, 0.66), 24.0, +1.5, 4.0),
                (t_b2 - 1.0 / fps, (B1_SIT_X + 0.32, -1.26, 0.38), (B1_SIT_X + 0.44, 1.52, 0.68), 24.5, +1.0, 4.0),
            ],
            # SHOT 2+3 MERGED (1 CONTINUOUS SHOT!) — LOW-ANGLE upward shot dead-centered directly behind Hu Tao's legs riding up the steel stairs ->
            # top-cliff reveal ("can't flatten out") -> drops VERY CLOSE & LOW to the ground MORE TO THE RIGHT looking UP at fallen Hu Tao + opaque Furina & March 7th!
            [
                (t_b2, (b2_0[0] - 1.05, 0.0, b2_0[1] + 0.14), (b2_0[0] + 0.12, 0.0, b2_0[1] + 0.56), 38.0, 0.0, 3.4),
                (t_b2 + 3.40, (rigid_step_world_xz(STEP_RIGID_B23, t_b2 + 3.40)[0] - 1.02, 0.0, rigid_step_world_xz(STEP_RIGID_B23, t_b2 + 3.40)[1] + 0.16), (rigid_step_world_xz(STEP_RIGID_B23, t_b2 + 3.40)[0] + 0.14, 0.0, rigid_step_world_xz(STEP_RIGID_B23, t_b2 + 3.40)[1] + 0.58), 38.0, 0.0, 3.4),
                (t_b3 - 0.20, (rigid_step_world_xz(STEP_RIGID_B23, t_b3 - 0.20)[0] + 1.35, -2.05, rigid_step_world_xz(STEP_RIGID_B23, t_b3 - 0.20)[1] + 0.85), (rigid_step_world_xz(STEP_RIGID_B23, t_b3 - 0.20)[0] + 0.10, 0.04, rigid_step_world_xz(STEP_RIGID_B23, t_b3 - 0.20)[1] + 0.62), 38.0, -1.0, 3.4),
                (T_B3_STEP_OFF, (spec.X_COMB + 1.32, -1.88, spec.H_FLOOR + 0.42), (spec.X_COMB - 0.12, 0.04, spec.H_FLOOR + 0.42), 34.0, +1.5, 3.6),
                (T_B3_TRIP_START, (spec.X_COMB + 1.52, -1.72, spec.H_FLOOR + 0.34), (spec.X_COMB + 0.18, 0.06, spec.H_FLOOR + 0.44), 32.0, +2.0, 3.6),
                # Low-to-ground, MORE TO THE RIGHT, VERY CLOSE to fallen Hu Tao looking UP toward shocked Furina & March 7th!
                (T_B3_IMPACT, (spec.X_COMB + 2.02, -1.36, spec.H_FLOOR + 0.18), (spec.X_COMB + 1.18, 0.32, spec.H_FLOOR + 0.56), 25.0, +2.0, 4.0),
                (T_B3_IMPACT + 0.90, (spec.X_COMB + 2.16, -1.26, spec.H_FLOOR + 0.15), (spec.X_COMB + 1.16, 0.52, spec.H_FLOOR + 0.62), 23.0, +1.5, 4.0),
                (t_b4 - 1.0 / fps, (spec.X_COMB + 2.22, -1.22, spec.H_FLOOR + 0.16), (spec.X_COMB + 1.14, 0.58, spec.H_FLOOR + 0.64), 23.5, +1.0, 4.0),
            ],
            # SHOT 4A — BEAT 4 -> 5A: Ultra-Wide 21mm Side Reveal -> Glass Peel -> Smooth 56mm f/1.15 Gold Wheel & Chain Macro!
            [
                (t_b4, (-3.35, -4.55, 0.68), (1.05, 0.05, 1.65), 21.0, -4.0, 2.6),
                (t_peel0, (-2.30, -4.05, 1.38), (1.00, -0.10, 1.52), 27.0, -1.5, 2.2),
                (t_peel1, (-1.50, -3.15, 1.62), (0.85, -0.25, 1.42), 34.0, 0.0, 1.8),
                (t_b5a + 0.35, (h5a_0[0] - 1.15, -1.75, h5a_0[1] - 0.14), (h5a_0[0] + 0.08, -0.46, h5a_0[1] - 0.05), 56.0, +3.5, 1.15),
                (t_b5b - 0.04, (h5a_1[0] - 0.92, -1.78, h5a_1[1] + 0.26), (h5a_1[0] + 0.10, -0.46, h5a_1[1] - 0.06), 54.0, +2.0, 1.2),
            ],
            # SHOT 4B — BEAT 5B: Dramatic, RAZOR-SHARP (f/5.6) diagonal low-3/4 angle looking down the copper motor & roller chain right into the 18T sprocket!
            [
                (t_b5b, (spec.TOP_SP_CX + 2.38, -2.18, spec.TOP_SP_CZ - 0.14), (spec.TOP_SP_CX + 0.42, -0.35, spec.TOP_SP_CZ + 0.02), 34.0, -4.0, 5.6),
                (t_b5c - 0.04, (spec.TOP_SP_CX + 2.02, -1.82, spec.TOP_SP_CZ + 0.18), (spec.TOP_SP_CX + 0.38, -0.35, spec.TOP_SP_CZ + 0.04), 37.0, -2.0, 5.6),
            ],
            # SHOT 4C — BEAT 5C -> 6C (CLEAN CUT TO CYAN GUIDE WHEEL -> PULLED-BACK 27.5mm FULL TOP-OF-STAIRS FLATTENING CURVE -> RETURN FLIP!)
            [
                (t_b5c, (h5c_0[0] + 1.24, -1.68, h5c_0[1] + 0.68), (h5c_0[0] + 0.20, -0.39, h5c_0[1] - 0.12), 52.0, -2.0, 1.2),
                (t_b6a - 0.25, (h5c_1[0] + 0.96, -1.72, h5c_1[1] + 0.56), (h5c_1[0] + 0.20, -0.39, h5c_1[1] - 0.12), 48.0, -1.0, 1.35),
                # Beat 6A -> 6B -> 6C (`1:15`): Tighter, bolder architectural cutaway (~20% closer & slightly higher so Warren truss,
                # flattening gold/cyan tracks, 180-deg sprocket wrap-around flip, AND electric motor chain read crisply on mobile!)
                (t_b6a + 0.40, (spec.X_TOP_START - 1.20, -3.85, spec.Z_TOP + 0.16), (spec.X_TOP_START + 0.65, -0.25, spec.Z_TOP - 0.12), 26.5, +1.0, 2.4),
                (t_b6b - 0.20, (spec.X_TOP_START + 1.56, -4.48, spec.TOP_SP_CZ + 0.34), (spec.X_TOP_START + 1.94, -0.22, spec.TOP_SP_CZ + 0.28), 25.0, 0.0, 3.0),
                (t_b6b + 0.55, (spec.X_TOP_START + 1.68, -4.52, spec.TOP_SP_CZ + 0.34), (spec.X_TOP_START + 2.02, -0.22, spec.TOP_SP_CZ + 0.28), 24.5, 0.0, 3.0),
                (t_b6c - 0.35, (spec.X_TOP_START + 1.76, -4.40, spec.TOP_SP_CZ + 0.30), (spec.X_TOP_START + 2.04, -0.22, spec.TOP_SP_CZ + 0.24), 25.0, 0.0, 3.0),
                (t_b6c + 0.6, (spec.X_TOP_START + 1.78, -4.18, spec.TOP_SP_CZ + 0.24), (spec.X_TOP_START + 1.92, -0.22, spec.TOP_SP_CZ + 0.20), 26.0, -0.8, 3.0),
                (t_b7a - 1.0 / fps, (spec.X_TOP_START + 1.88, -4.08, spec.TOP_SP_CZ + 0.20), (spec.X_TOP_START + 1.95, -0.22, spec.TOP_SP_CZ + 0.18), 26.5, 0.0, 3.0),
            ],
            # SHOT 5 (1 CONTINUOUS SHOT!) — BEAT 7A: Smooth Leg/Barefoot Glide (ZERO pre-pinch zoom jerk!) -> Macro Toe Hold ->
            # Dutch Whip-Up Scream -> Hop & Sit -> CLOSE low shot right by her bare feet showing her pained face AND Burnice/Amber reacting!
            [
                (t_b7a, (bf_0[0] + 1.38, -1.62, bf_0[1] + 0.36), (bf_0[0] + 0.06, 0.0, bf_0[1] + 0.44), 54.0, -2.0, 1.20),
                (T_TOE_PINCH - 2.60, (spec.X_COMB + 1.15, -1.48, spec.H_FLOOR + 0.28), (spec.X_COMB + 0.00, 0.0, spec.H_FLOOR + 0.36), 42.0, 0.0, 1.18),
                (T_TOE_PINCH - 1.00, (spec.X_COMB + 1.02, -1.04, spec.H_FLOOR + 0.10), (X_GAP_LIP - 0.04, -0.05, spec.H_FLOOR + 0.24), 29.0, +2.0, 1.08),
                (T_TOE_PINCH - 0.05, (spec.X_COMB + 0.98, -0.96, spec.H_FLOOR + 0.08), (X_GAP_LIP - 0.03, -0.05, spec.H_FLOOR + 0.23), 28.5, +3.0, 1.05),
                (T_TOE_PINCH + 0.58, (spec.X_COMB + 0.99, -0.98, spec.H_FLOOR + 0.09), (X_GAP_LIP - 0.02, -0.05, spec.H_FLOOR + 0.24), 29.0, +3.0, 1.05),
                (T_FOOT_HOLD_END, (spec.X_COMB + 1.00, -1.00, spec.H_FLOOR + 0.10), (X_GAP_LIP - 0.02, -0.05, spec.H_FLOOR + 0.25), 29.0, +2.5, 1.05),
                (T_FACE_ARRIVE, (spec.X_COMB + 1.32, -1.48, spec.H_FLOOR + 1.10), (bf_pinch_rx + 0.15, 0.04, spec.H_FLOOR + 1.15), 44.0, +6.5, 3.6),
                (T_FACE_END, (spec.X_COMB + 1.36, -1.50, spec.H_FLOOR + 1.08), (bf_pinch_rx + 0.18, 0.06, spec.H_FLOOR + 1.12), 42.0, +5.0, 3.6),
                # STAY AT THE EXACT SAME CLOSENESS following Hu Tao smoothly as she yanks free, hops, and falls (f/3.8 = razor-sharp Hu Tao!)
                (T_TOE_POP, (spec.X_COMB + 1.44, -1.52, spec.H_FLOOR + 1.04), (spec.X_COMB + 0.62, 0.12, spec.H_FLOOR + 1.04), 39.0, +2.5, 3.8),
                (T_HOP_END - 0.06, (BF_SIT_X + 0.36, -1.50, spec.H_FLOOR + 0.92), (BF_SIT_X + 0.04, 0.18, spec.H_FLOOR + 0.92), 36.0, +1.5, 3.8),
                # Follow her cleanly down onto the marble -> CLOSE & LOW hero focus on Hu Tao's thighs & agonizingly wincing face (feet NOT focus!), with BOTH laughing Burnice & cringing Amber cleanly visible on the LEFT side of the frame!
                (T_B7A_SIT_HIT + 0.12, (BF_SIT_X - 0.36, BF_SIT_Y - 0.92, spec.H_FLOOR + 0.20), (BF_SIT_X + 0.02, BF_SIT_Y - 0.02, spec.H_FLOOR + 0.44), 27.5, +1.5, 3.8),
                (t_b7b - 1.0 / fps, (BF_SIT_X - 0.32, BF_SIT_Y - 0.86, spec.H_FLOOR + 0.22), (BF_SIT_X + 0.02, BF_SIT_Y + 0.04, spec.H_FLOOR + 0.46), 28.5, +1.0, 4.0),
            ],
            # SHOT 6+7 MERGED (1 CONTINUOUS SHOT!) — Beat 7B -> Beat 8:
            # Starts STATICALLY from the top of the escalator, aligned STRAIGHT-ON with Hu Tao (`Y = 0.0`), tightly zoomed in on her FULL legs ->
            # adjusts smoothly down to the grooved steps & comb teeth for the dialogue -> flows into Wallpaper-Grade Diagonal Atrium Dance Angles!
            [
                # Static straight-on top-of-escalator leg zoom ("By 1921, the fix was stupidly simple:" — full legs + grooved steps + comb teeth!)
                (t_b7b, (spec.X_COMB + 1.58, 0.0, spec.H_FLOOR + 0.56), (spec.X_COMB - 1.35, 0.0, spec.H_FLOOR - 0.08), 50.0, 0.0, 3.6),
                (t_b7b + 3.10, (spec.X_COMB + 1.58, 0.0, spec.H_FLOOR + 0.56), (spec.X_COMB - 1.35, 0.0, spec.H_FLOOR - 0.08), 50.0, 0.0, 3.6),
                # Smooth adjustment down to grooved steps & steel comb teeth ("cut parallel grooves into every step, then bolt a steel comb plate...")
                (T_COMB_GLIDE_START - 2.4, (spec.X_COMB + 0.92, -0.26, spec.H_FLOOR + 0.30), (spec.X_COMB - 0.36, 0.0, spec.H_FLOOR - 0.04), 48.0, 0.0, 3.4),
                (T_COMB_GLIDE_START - 0.4, (spec.X_COMB - 0.26, -0.58, spec.H_FLOOR + 0.13), (spec.X_COMB + 0.02, -0.02, spec.H_FLOOR + 0.00), 38.0, 0.0, 3.2),
                (T_COMB_GLIDE_END + 0.1, (spec.X_COMB - 0.12, -0.62, spec.H_FLOOR + 0.18), (spec.X_COMB + 0.18, -0.02, spec.H_FLOOR + 0.04), 38.0, 0.0, 3.2),
                # Silky-smooth low-angle FULL 360-DEGREE ORBITAL SPIN around Hu Tao while she dances (ZERO quick pans!
                # Elliptical r_x=1.10m / r_y=1.46m keeps camera strictly inside GlassRailBack (x >= X_COMB+0.14 > X_COMB+0.06) at ALL 360 deg!)
                *[
                    (
                        lerp(T_COMB_STRIDE_END + 0.20, duration, k_o / 24.0),
                        (
                            (spec.X_COMB + 1.24) + 1.10 * math.cos(-0.48 * math.pi + 2.0 * math.pi * (k_o / 24.0)),
                            0.14 + 1.46 * math.sin(-0.48 * math.pi + 2.0 * math.pi * (k_o / 24.0)),
                            spec.H_FLOOR + 0.36 + 0.10 * math.sin(2.0 * math.pi * (k_o / 24.0)),
                        ),
                        (spec.X_COMB + 1.24, 0.14, spec.H_FLOOR + 0.78),
                        28.0,
                        1.5 * math.sin(2.0 * math.pi * (k_o / 24.0)),
                        3.6,
                    )
                    for k_o in range(25)
                ],
            ],
        ]
    else:
        cam_shots = [
            # SHOT 1 — Beat 1: Creative Kinetic Cinematography (Worm's-Eye Low Hero Walk-On -> High Diagonal Incline Crane -> Low Chase Slide -> Lobby Reveal!)
            [
                (0.00, (B1_WALK_START_X + 1.50, -3.10, 0.36), (B1_WALK_START_X + 0.52, 0.0, 0.96), 27.0),
                (B1_RIDE_T0, (-0.85, -3.35, 0.92), (-2.05, 0.0, 0.94), 33.0),
                (_b1_mid_t, (_b1_mid_x + 1.80, -2.75, belt_top_z(_b1_mid_x) + 1.52), (_b1_mid_x - 0.05, 0.0, belt_top_z(_b1_mid_x) + 0.64), 35.0),
                (B1_SKID_T0, (B1_PEAK_X + 1.35, -3.10, belt_top_z(B1_PEAK_X) + 0.96), (B1_PEAK_X - 0.05, 0.0, belt_top_z(B1_PEAK_X) + 0.60), 36.0),
                (B1_WIPEOUT_T, (B1_SLIP_START_X + 0.72, -3.55, belt_top_z(B1_SLIP_START_X) + 0.68), (B1_SLIP_START_X - 0.12, 0.0, belt_top_z(B1_SLIP_START_X) + 0.44), 33.0),
                (B1_FALL_DONE_T, (B1_FALL_END_X + 0.35, -3.85, belt_top_z(B1_FALL_END_X) + 0.50), (B1_FALL_END_X, 0.0, belt_top_z(B1_FALL_END_X) + 0.30), 32.0),
                (s_t1, (s_x1 + 0.22, -3.80, belt_top_z(s_x1) + 0.48), (s_x1, 0.0, belt_top_z(s_x1) + 0.30), 32.0),
                (B1_APRON_EXIT_T, (s_x2 + 0.25, -3.70, belt_top_z(s_x2) + 0.54), (s_x2, 0.0, belt_top_z(s_x2) + 0.34), 33.0),
                (B1_SLIDE_END_T + 0.12, (-2.45, -3.55, 0.74), (-3.25, 0.42, 0.68), 31.0),
                (t_b2 - 0.06, (-2.30, -3.42, 0.80), (-3.22, 0.44, 0.70), 32.0),
            ],
            # SHOT 2+3 MERGED — Beat 2 -> Beat 3: Dramatic Steep Low-Angle Upward Hero -> High-3/4 Cliff Crane -> Low Trip-First Hold & Pan!
            [
                (t_b2, (b2_0[0] + 2.15, -2.50, b2_0[1] + 0.30), (b2_0[0] + 0.08, 0.0, b2_0[1] + 0.94), 29.0),
                (lerp(t_b2, T_B3_STEP_OFF, 0.55), (b2_mid[0] + 1.95, -2.95, b2_mid[1] + 1.56), (b2_mid[0] + 0.12, 0.04, b2_mid[1] + 0.76), 33.0),
                (T_B3_STEP_OFF, (spec.X_COMB + 0.92, -3.20, spec.H_FLOOR + 0.62), (spec.X_COMB - 0.08, 0.06, spec.H_FLOOR + 0.54), 34.0),
                (T_B3_TRIP_START, (spec.X_COMB + 1.02, -3.05, spec.H_FLOOR + 0.54), (spec.X_COMB + 0.04, 0.08, spec.H_FLOOR + 0.46), 34.5),
                (T_B3_IMPACT, (spec.X_COMB + 1.35, -3.35, spec.H_FLOOR + 0.68), (spec.X_COMB + 0.48, 0.14, spec.H_FLOOR + 0.42), 32.0),
                (T_B3_IMPACT + 0.70, (spec.X_COMB + 1.65, -3.72, spec.H_FLOOR + 0.78), (spec.X_COMB + 0.88, 0.22, spec.H_FLOOR + 0.48), 28.5),
                (t_b4 - 0.06, (spec.X_COMB + 1.72, -3.65, spec.H_FLOOR + 0.82), (spec.X_COMB + 0.92, 0.24, spec.H_FLOOR + 0.50), 29.0),
            ],
            # SHOT 4 — CREATIVE 9:16 DIAGONAL CRANE & MACRO DUAL-TRACK TOUR (BEATS 4 -> 5A -> 5B -> 5C -> 6A -> 6B -> 6C!)
            [
                (t_b4, (-3.10, -4.85, 1.05), (1.05, 0.05, 1.65), 26.5),
                (t_peel0, (-2.30, -4.20, 1.48), (1.00, -0.10, 1.52), 30.0),
                (t_peel1, (-1.55, -3.25, 1.68), (0.85, -0.25, 1.42), 35.0),
                (t_b5a + 0.35, (h5a_0[0] - 1.08, -1.62, h5a_0[1] - 0.14), (h5a_0[0] + 0.08, -0.46, h5a_0[1] - 0.05), 52.0),
                (t_b5b - 0.45, (h5a_1[0] - 0.82, -1.68, h5a_1[1] + 0.34), (h5a_1[0] + 0.10, -0.46, h5a_1[1] - 0.06), 50.0),
                (t_b5b + 0.55, (spec.TOP_SP_CX + 1.72, -3.25, spec.TOP_SP_CZ - 0.32), (spec.TOP_SP_CX + 0.20, -0.32, spec.TOP_SP_CZ + 0.04), 33.0),
                (t_b5c - 0.45, (spec.TOP_SP_CX + 0.98, -3.45, spec.TOP_SP_CZ + 1.18), (spec.TOP_SP_CX + 0.20, -0.32, spec.TOP_SP_CZ + 0.06), 34.5),
                (t_b5c + 0.45, (h5c_0[0] + 1.22, -1.58, h5c_0[1] + 0.72), (h5c_0[0] + 0.22, -0.39, h5c_0[1] - 0.12), 48.0),
                (t_b6a - 0.35, (h5c_1[0] + 0.96, -1.56, h5c_1[1] + 0.58), (h5c_1[0] + 0.22, -0.39, h5c_1[1] - 0.12), 48.0),
                (t_b6a + 0.35, (spec.X_TOP_START - 2.35, -2.75, spec.Z_TOP + 0.18), (spec.X_TOP_START - 0.30, -0.44, spec.Z_TOP - 0.22), 39.0),
                (t_b6b - 0.25, (spec.X_TOP_START - 1.48, -2.42, spec.Z_TOP + 1.05), (spec.X_TOP_START + 0.28, -0.44, spec.Z_TOP - 0.04), 40.0),
                (t_b6b + 0.45, (spec.X_TOP_START - 1.08, -2.40, spec.Z_TOP + 1.12), (spec.X_TOP_START + 0.38, -0.44, spec.Z_TOP - 0.02), 39.0),
                (t_b6c - 0.45, (spec.X_TOP_START - 0.58, -2.48, spec.Z_TOP + 0.92), (spec.X_TOP_START + 0.45, -0.44, spec.Z_TOP - 0.02), 39.0),
                (t_b6c + 0.6, (spec.TOP_SP_CX + 1.82, -3.70, spec.TOP_SP_CZ + 0.85), (spec.TOP_SP_CX - 0.15, -0.25, spec.TOP_SP_CZ - 0.05), 31.0),
                (t_b7a - 0.06, (spec.TOP_SP_CX + 1.25, -3.55, spec.TOP_SP_CZ + 0.32), (spec.TOP_SP_CX - 0.12, -0.25, spec.TOP_SP_CZ - 0.06), 31.5),
            ],
            # SHOT 5 — BEAT 7A: ONE SINGLE CONTINUOUS ANIME-DIRECTOR 9:16 CAMERA SHOT (ZERO HARD CUTS!)
            [
                (t_b7a, (bf_0[0] + 1.52, -2.45, spec.H_FLOOR + 0.38), (bf_0[0] + 0.36, 0.0, spec.H_FLOOR + 0.60), 31.5),
                (T_TOE_PINCH - 3.10, (spec.X_COMB + 0.85, -2.18, spec.H_FLOOR + 0.44), (spec.X_COMB + 0.02, 0.0, spec.H_FLOOR + 0.54), 34.0),
                (T_TOE_PINCH - 1.05, (spec.X_COMB + 1.02, -1.04, spec.H_FLOOR + 0.11), (X_GAP_LIP - 0.04, -0.05, spec.H_FLOOR + 0.25), 27.5),
                (T_TOE_PINCH - 0.05, (spec.X_COMB + 0.98, -0.96, spec.H_FLOOR + 0.08), (X_GAP_LIP - 0.03, -0.05, spec.H_FLOOR + 0.23), 28.0),
                (T_TOE_PINCH + 0.58, (spec.X_COMB + 0.99, -0.98, spec.H_FLOOR + 0.09), (X_GAP_LIP - 0.02, -0.05, spec.H_FLOOR + 0.24), 28.5),
                (T_FOOT_HOLD_END, (spec.X_COMB + 1.00, -1.00, spec.H_FLOOR + 0.10), (X_GAP_LIP - 0.02, -0.05, spec.H_FLOOR + 0.25), 28.5),
                (T_FACE_ARRIVE, (spec.X_COMB + 1.28, -1.52, spec.H_FLOOR + 1.12), (bf_pinch_rx + 0.15, 0.04, spec.H_FLOOR + 1.14), 41.0),
                (T_FACE_END, (spec.X_COMB + 1.32, -1.58, spec.H_FLOOR + 1.10), (bf_pinch_rx + 0.14, 0.04, spec.H_FLOOR + 1.12), 40.0),
                (T_TOE_POP - 0.08, (spec.X_COMB + 1.55, -3.20, spec.H_FLOOR + 0.88), (spec.X_COMB + 0.72, 0.22, spec.H_FLOOR + 0.56), 29.5),
                (T_HOP_END - 0.10, (spec.X_COMB + 1.68, -3.55, spec.H_FLOOR + 0.82), (spec.X_COMB + 0.90, 0.28, spec.H_FLOOR + 0.50), 29.0),
                (T_B7A_SIT_HIT + 0.20, (spec.X_COMB + 1.65, -3.50, spec.H_FLOOR + 0.74), (spec.X_COMB + 0.92, 0.30, spec.H_FLOOR + 0.44), 29.0),
                (t_b7b - 0.06, (spec.X_COMB + 1.60, -3.40, spec.H_FLOOR + 0.72), (spec.X_COMB + 0.90, 0.30, spec.H_FLOOR + 0.42), 29.5),
            ],
            # SHOT 6+7 MERGED — Beat 7B -> Beat 8: ONE CONTINUOUS SHOT WITH HERO DANCE ORBIT & GRAND ATRIUM CRANE PULL-BACK!
            [
                (t_b7b, (cb_0[0] + 0.90, -2.65, spec.H_FLOOR + 0.76), (cb_0[0] + 0.14, 0.0, spec.H_FLOOR + 0.56), 34.0),
                (T_COMB_GLIDE_START - 2.2, (spec.X_COMB - 0.38, -1.18, spec.H_FLOOR + 0.38), (spec.X_COMB - 0.02, -0.02, spec.H_FLOOR + 0.04), 36.0),
                (T_COMB_GLIDE_START - 0.4, (spec.X_COMB - 0.28, -0.58, spec.H_FLOOR + 0.13), (spec.X_COMB + 0.02, -0.02, spec.H_FLOOR + 0.00), 36.0),
                (T_COMB_GLIDE_END + 0.1, (spec.X_COMB - 0.12, -0.62, spec.H_FLOOR + 0.18), (spec.X_COMB + 0.18, -0.02, spec.H_FLOOR + 0.04), 36.0),
                (T_COMB_STRIDE_END + 0.2, (spec.X_COMB + 2.02, -2.62, spec.H_FLOOR + 0.80), (spec.X_COMB + 1.08, 0.06, spec.H_FLOOR + 0.86), 36.5),
                (t_b8, (spec.X_COMB + 1.88, -2.72, spec.H_FLOOR + 0.88), (spec.X_COMB + 1.22, 0.10, spec.H_FLOOR + 0.86), 37.5),
                (_t_b8_mid, (spec.X_COMB + 1.56, -2.82, spec.H_FLOOR + 0.98), (spec.X_COMB + 1.22, 0.10, spec.H_FLOOR + 0.85), 37.5),
                (_t_toes_att, (spec.X_COMB + 1.38, -2.92, spec.H_FLOOR + 1.04), (spec.X_COMB + 1.20, 0.10, spec.H_FLOOR + 0.84), 37.0),
                (duration, (spec.X_COMB - 2.35, -8.35, spec.H_FLOOR + 0.55), (spec.X_COMB - 1.25, 0.15, spec.H_FLOOR - 0.35), 25.0),
            ],
        ]

    impact_shakes = [
        (B1_WIPEOUT_T + 0.56, 0.055),
        (B1_APRON_EXIT_T + 0.12, 0.048),
        (T_B3_IMPACT, 0.075),
        (T_TOE_PINCH + 0.02, 0.020),      # Subtle readable catch shake during foot close-up hold!
        (T_TOE_PINCH + 0.82, 0.012),      # Tiny Tug-1 strain micro-shake inside foot hold!
        (T_TOE_POP, 0.024),
        (_B7A_SIT_CONTACT_T + 0.02, 0.020),
    ]
    _keyframe_camera_shots(cam, tgt, cam_shots, fps, impact_shakes=impact_shakes, rig_obj=cam_rig)
    if _witness_cine:
        # Subtle Alberto Mielgo 'The Witness' handheld camera organic breathing drift (gentle 8mm float, zero jitter!)
        _drift_target = cam_rig or cam
        ad_cam = getattr(_drift_target, "animation_data", None)
        if ad_cam and ad_cam.action:
            for fc in iter_action_fcurves(ad_cam.action):
                if fc.data_path == "location" and fc.array_index in (0, 2):
                    nm = fc.modifiers.new(type="NOISE")
                    nm.scale = 28.0 if fc.array_index == 0 else 22.0
                    nm.strength = 0.008 if fc.array_index == 0 else 0.006
                    nm.depth = 2
                    nm.phase = 1.7 if fc.array_index == 0 else 4.3

    # Beat 7A Shallow DOF Focus Pull (smug face -> bare right big toe at GapWarnLip -> waist-up face -> deep medium-wide!)
    # Uses a dedicated focus empty that matches `tgt` on all other beats so Beats 1-6C, 7B, 8 remain 100% identical!
    focus_empty = bpy.data.objects.new("MainCamera_Focus", None)
    scene.collection.objects.link(focus_empty)
    cam.data.dof.focus_object = focus_empty
    # Default focus tracks `tgt` via Copy Location (influence=1 everywhere except Beat 7A where focus pulls independently!)
    c_foc = focus_empty.constraints.new(type="COPY_LOCATION")
    c_foc.target = tgt
    c_foc.influence = 1.0
    c_foc.keyframe_insert(data_path="influence", frame=1)
    c_foc.influence = 1.0
    c_foc.keyframe_insert(data_path="influence", frame=max(1, F_B7A - 1))
    c_foc.influence = 0.0
    c_foc.keyframe_insert(data_path="influence", frame=F_B7A)
    c_foc.influence = 0.0
    c_foc.keyframe_insert(data_path="influence", frame=max(F_B7A, F_B7B - 1))
    c_foc.influence = 1.0
    c_foc.keyframe_insert(data_path="influence", frame=F_B7B)

    if not _witness_cine:
        cam.data.dof.aperture_fstop = _cam_fstop
        cam.data.dof.keyframe_insert(data_path="aperture_fstop", frame=1)
        cam.data.dof.keyframe_insert(data_path="aperture_fstop", frame=max(1, F_B7A - 1))
        cam.data.dof.keyframe_insert(data_path="aperture_fstop", frame=F_B7B)

    b7a_dof_keys = [
        (t_b7a, (bf_0[0] + BF_ROOT_OFFSET_X, 0.0, spec.H_FLOOR + 1.34), 1.2 if _witness_cine else 3.6),
        (T_TOE_PINCH - 2.40, (spec.X_COMB - 0.15, 0.0, spec.H_FLOOR + 1.34), 1.3 if _witness_cine else 2.4),
        (T_TOE_PINCH - 0.85, (X_GAP_LIP + 0.02, BF_R_FOOT_Y, BF_TOE_TRAP_Z + 0.02), 1.0 if _witness_cine else 1.4),
        (T_FOOT_HOLD_END, (X_GAP_LIP + 0.02, BF_R_FOOT_Y, BF_TOE_TRAP_Z + 0.02), 1.0 if _witness_cine else 1.4),
        (T_FACE_ARRIVE, (bf_pinch_rx + 0.15, 0.04, spec.H_FLOOR + 1.28), 1.15 if _witness_cine else 2.2),
        (T_FACE_END, (bf_pinch_rx + 0.14, 0.04, spec.H_FLOOR + 1.26), 1.2 if _witness_cine else 2.4),
        (T_TOE_POP + 0.05, (spec.X_COMB + 0.90, 0.10, spec.H_FLOOR + 0.85), 2.0 if _witness_cine else 3.8),
        (T_B7A_SIT_HIT + 0.25, (BF_SIT_X, BF_SIT_Y, spec.H_FLOOR + 0.55), 2.2 if _witness_cine else 4.8),
        (t_b7b - 0.06, (BF_SIT_X, BF_SIT_Y, spec.H_FLOOR + 0.55), 2.2 if _witness_cine else 4.8),
    ]
    for sec_d, fl_pos, fstop_v in b7a_dof_keys:
        fr_d = _f(sec_d, fps)
        focus_empty.location = Vector(fl_pos)
        focus_empty.keyframe_insert(data_path="location", frame=fr_d)
        cam.data.dof.aperture_fstop = fstop_v
        cam.data.keyframe_insert(data_path="dof.aperture_fstop", frame=fr_d)
    for anim_o in (focus_empty, cam.data):
        ad = getattr(anim_o, "animation_data", None)
        if ad and ad.action:
            for fc in iter_action_fcurves(ad.action):
                if fc.data_path in ("location", "aperture_fstop"):
                    for kp in fc.keyframe_points:
                        kp.interpolation = "BEZIER"
                        kp.handle_left_type = "AUTO_CLAMPED"
                        kp.handle_right_type = "AUTO_CLAMPED"
                    fc.update()
                elif "influence" in fc.data_path:
                    for kp in fc.keyframe_points:
                        kp.interpolation = "CONSTANT"
                    fc.update()

    # ---------------- 9. DETERMINISTIC PER-FRAME MECHANICAL & CARTOON SLAPSTICK FX HANDLER ----------------
    set_vis = mech["set_group_visible"]

    def _set_obj_hidden(obj: bpy.types.Object, hide: bool):
        if obj.hide_viewport != hide:
            obj.hide_viewport = hide
        if obj.hide_render != hide:
            obj.hide_render = hide

    def _lookup_track(tracks: dict[str, dict[int, Vector]], keys: tuple[str, ...], fr: int) -> Vector | None:
        for k in keys:
            d = tracks.get(k)
            if d:
                v = d.get(fr)
                if v is not None:
                    return v
        return None

    # Gentle mechanical cutaway accent light (toned down to 20W so HeroStep & wheels NEVER blow out white!)
    # + subtle Beat 7B distant 1F mall depth wash (specular_factor=0.02 so ZERO glossy floor box!) so Beat 7B has moody depth instead of a black void
    cutaway_light = None
    b7b_bg_light = None
    if _is_witness_cam():
        cl_d = bpy.data.lights.new("CutawayMechAccent", type="AREA")
        cl_d.energy = 20.0
        cl_d.color = (0.94, 0.96, 1.0)
        cl_d.size = 4.6
        cl_d.use_shadow = False
        if hasattr(cl_d, "specular_factor"):
            cl_d.specular_factor = 0.04
        cutaway_light = bpy.data.objects.new("CutawayMechAccent", cl_d)
        cutaway_light.location = Vector((1.2, -3.4, 1.75))
        cutaway_light.rotation_euler = (math.radians(72.0), 0.0, 0.0)
        scene.collection.objects.link(cutaway_light)
        cutaway_light.hide_viewport = True
        cutaway_light.hide_render = True

        b7_d = bpy.data.lights.new("B7BDistantMallWash", type="AREA")
        b7_d.energy = 85.0
        b7_d.color = (0.85, 0.72, 1.0)
        b7_d.size = 6.5
        b7_d.use_shadow = False
        if hasattr(b7_d, "specular_factor"):
            b7_d.specular_factor = 0.02
        b7b_bg_light = bpy.data.objects.new("B7BDistantMallWash", b7_d)
        b7b_bg_light.location = Vector((-4.8, 0.0, 2.8))
        b7b_bg_light.rotation_euler = (0.0, math.radians(-78.0), 0.0)
        scene.collection.objects.link(b7b_bg_light)
        b7b_bg_light.hide_viewport = True
        b7b_bg_light.hide_render = True

    prev_is_belt: list[bool | None] = [None]

    # Collect (rig, active_ranges) for fast per-frame modifier culling (skips Armature+Solidify CPU skinning on hidden off-screen rigs!)
    _cull_rigs = []
    for _rg, _rngs in (
        (hu_tao, ht_ranges), (hu_tao_bf, bf_ranges), (belle, belle_ranges),
        (furina, fur_ranges), (yoimiya, yoi_ranges), (burnice, burnice_ranges),
        (amber, amber_ranges), (ellen, ellen_ranges), (march7, march_ranges),
        (anby, anby_ranges), (silver_wolf, sw_ranges),
        *_extra_crowd_rigs,
    ):
        if _rg is not None and _rngs:
            _meshes = [o for o in [_rg.mesh, *(_rg.root.children_recursive if _rg.root else [])] if o is not None and o.type == "MESH"]
            _seen_m = []
            for _m in _meshes:
                if _m not in _seen_m:
                    _seen_m.append(_m)
            _cull_rigs.append((_rg, list(_rngs), _seen_m, [None]))

    def _on_frame_change(scn: bpy.types.Scene):
        fr = scn.frame_current
        t = (fr - 1) / float(fps)

        # Cull Armature + Solidify modifiers on off-screen characters so hidden PMX rigs cost 0.0ms per frame!
        for _rg, _rngs, _meshes, _last in _cull_rigs:
            _vis = any(a <= fr <= b for a, b in _rngs)
            if _last[0] is not _vis:
                _last[0] = _vis
                for _mo in _meshes:
                    for _md in _mo.modifiers:
                        if _md.type in ("ARMATURE", "SOLIDIFY"):
                            _md.show_render = _vis
                            _md.show_viewport = _vis

        is_belt = fr < F_B2
        if prev_is_belt[0] is not is_belt:
            prev_is_belt[0] = is_belt
            set_vis(mech["belt_root"], is_belt)
            if is_belt:
                set_vis(mech["esc_root"], False)
            else:
                _set_obj_hidden(mech["esc_root"], False)
                for ch in mech["esc_root"].children:
                    if ch.name.startswith(("TrussBeam_", "EscBotDeckPlate")):
                        _set_obj_hidden(ch, False)

        if is_belt:
            if cutaway_light is not None:
                _set_obj_hidden(cutaway_light, True)
            if b7b_bg_light is not None:
                _set_obj_hidden(b7b_bg_light, True)
            mech["belt_mapping_node"].inputs["Location"].default_value[0] = -t * V_BELT
            for rg in mech["belt_rollers"]:
                rg.rotation_euler = (0.0, t * V_BELT / 0.082, 0.0)
            _set_obj_hidden(mall["rigid_lip"], True)
            set_vis(mall["top_hatch"], True)
            set_vis(mall["top_hatch_front"], True)
            _set_obj_hidden(mall["pit_cover"], False)
            set_vis(mall["front_mezz_root"], True)
            if mall.get("beat8_360_root") is not None:
                set_vis(mall["beat8_360_root"], False)
        else:
            rigid_bug = F_B2 <= fr < F_B4
            smooth_tread = F_B7A <= fr < F_B7B
            td = travel_at(t)
            # Keep all rails & wheels physically attached (NO fake detached rails!)
            mech["update_mechanics"](td, rigid_stair_bug=rigid_bug, smooth_tread=smooth_tread, tuck_under_hatch=False, explode_gold=0.0)

            peel = smoothstep(t_peel0, min(t_b5a - 0.05, t_peel0 + 1.15), t)
            show_front_bal = (F_B4 <= fr < F_PEEL_END)
            set_vis(mech["bal_front"], show_front_bal)
            if show_front_bal:
                # Pull side panel cleanly STRAIGHT OUTWARD toward viewer + slight lift/tilt away (NO sinking into floor, NO concrete wall flashing past lens!)
                mech["bal_front"].location = Vector((0.0, -3.40 * peel, +0.42 * peel))
                mech["bal_front"].rotation_euler = Euler((-0.14 * peel, 0.0, 0.0), 'XYZ')
            else:
                mech["bal_front"].location = Vector((0.0, 0.0, 0.0))
                mech["bal_front"].rotation_euler = Euler((0.0, 0.0, 0.0), 'XYZ')
            # Always show the back balustrade railing on BOTH rigid (25s) and modern escalators!
            set_vis(mech["bal_back"], True)

            # Pull the underside soffit shroud smoothly OUTWARD together with the front balustrade!
            show_soffit = (F_B4 <= fr < F_PEEL_END) or (fr >= F_B7A)
            set_vis(mech["soffit_root"], show_soffit)
            if F_B4 <= fr < F_PEEL_END:
                mech["soffit_root"].location = Vector((0.0, -3.40 * peel, +0.42 * peel))
            elif fr >= F_B7A:
                mech["soffit_root"].location = Vector((0.0, 0.0, 0.0))

            cutaway_mezz = (F_B4 <= fr < F_B7A)
            if cutaway_light is not None:
                _set_obj_hidden(cutaway_light, not (F_PEEL_OPEN <= fr < F_B7A))
            if b7b_bg_light is not None:
                _set_obj_hidden(b7b_bg_light, not (F_B7B <= fr < F_B8))
            # Hide front_mezz_root (UpperDeckFront) in BOTH cutaway AND Beat 2 rigid demo (F_B2..F_B3) so zero diagonal slab slices 0:34-0:36!
            # Keep front_mezz_root intact during Beat 3 (F_B3..F_B4) for Hu Tao's 2F floor reflection.
            hide_front_mezz = cutaway_mezz or (F_B2 <= fr < F_B3)
            hide_front_rail = cutaway_mezz or (F_B2 <= fr < F_B4) or (F_B7A <= fr < F_B7B)
            _set_obj_hidden(mall["front_mezz_root"], hide_front_mezz)
            for ch in mall["front_mezz_root"].children:
                if ch == mall["front_mezz_rail"]:
                    set_vis(ch, not hide_front_rail)
                else:
                    _set_obj_hidden(ch, hide_front_mezz)
            if mall.get("beat8_360_root") is not None:
                set_vis(mall["beat8_360_root"], fr >= F_B7B)

            _set_obj_hidden(mall["pit_cover"], True)

            # Keep TopAccessHatch (thin 1.6cm solid terrazzo landing floor x=4.92..7.33, y=-0.66..+0.66) VISIBLE during Beat 4..6C
            # so EscRider1 walks off onto REAL floor instead of walking on thin air (never blocks the motor/sprocket underneath!).
            set_vis(mall["top_hatch"], True)

            # Tasteful readable glow on Gold/Cyan wheels & rails (ZERO blown-out white glare!)
            def _pulse_mat(mat_name: str, base_e: float, hi_e: float, active: bool):
                m = bpy.data.materials.get(mat_name)
                if m and m.use_nodes:
                    bsdf = m.node_tree.nodes.get("Principled BSDF")
                    if bsdf and "Emission Strength" in bsdf.inputs:
                        val = (base_e + (hi_e - base_e) * (0.5 + 0.5 * math.sin(t * 9.0))) if active else base_e
                        bsdf.inputs["Emission Strength"].default_value = val
                        bsdf.inputs["Emission Strength"].keyframe_insert(data_path="default_value", frame=fr)
            f5b, f5c, f6a, f6c = _f(t_b5b, fps), _f(t_b5c, fps), _f(t_b6a, fps), _f(t_b6c, fps)
            in_5a = (F_B5A <= fr < f5b)
            in_5c = (f5c <= fr < f6a)
            in_6c = (f6c <= fr < F_B7A)
            if in_5a or in_5c or in_6c or fr in (1, F_B5A - 1, f5b, f5c - 1, f6a, f6c - 1, F_B7A):
                _pulse_mat("GoldWheelBright", 0.05, 0.38, in_5a or in_6c)
                _pulse_mat("GoldRail", 0.04, 0.28, in_5a or in_6c)
                _pulse_mat("CyanWheelBright", 0.06, 0.44, in_5c or in_6c)
                _pulse_mat("CyanRail", 0.04, 0.32, in_5c or in_6c)
            set_vis(mall["top_hatch_front"], not smooth_tread)
            _set_obj_hidden(mall["rigid_lip"], not rigid_bug)

            set_vis(mech["gap_root"], smooth_tread)
            set_vis(mech["comb_root"], (not smooth_tread) and (not rigid_bug))

        # 1) Keep floating 3D pain starburst hidden — authentic anime character acting & face work sell Beat 7A cleanly!
        set_vis(toe_fx["root"], False)

        # 2) Tracked 5-Pt Golden Dizzy Stars & Impact Dust Clouds
        dizzy_1 = (t >= B1_SLIDE_END_T - 0.05) and (fr < F_B2)
        dizzy_2 = (t >= T_B3_IMPACT + 0.95) and (fr < F_B4)
        set_vis(mech["dizzy_root"], dizzy_1 or dizzy_2)
        if dizzy_1 or dizzy_2:
            head_w = _lookup_track(hu_tao_tracks, ("頭",), fr)
            if head_w is not None:
                cx, cy, cz = float(head_w.x), float(head_w.y), float(head_w.z) + (0.30 if dizzy_1 else 0.28)
            else:
                cx, cy, cz = (B1_SIT_X, 0.0, 0.96) if dizzy_1 else (spec.X_COMB + 1.95, 0.0, spec.H_FLOOR + 0.48)
            mech["dizzy_root"].location = Vector((cx, cy, cz))
            for idx, st in enumerate(mech["dizzy_stars"]):
                a = t * 5.2 + idx * (2.0 * math.pi / 3.0)
                st.location = Vector((math.cos(a) * 0.22, math.sin(a) * 0.22, math.sin(a * 2.0) * 0.03))
                st.rotation_euler = (t * 3.0, t * 4.0, a)

        dust_u = -1.0
        dust_pos = (0.0, 0.0, 0.0)
        if not _witness_cine:
            b1_dust0 = B1_APRON_EXIT_T + 0.12
            if (b1_dust0 <= t <= b1_dust0 + 1.05) and (fr < F_B2):
                dust_u = (t - b1_dust0) / 1.05
                dust_pos = (B1_SIT_X + 0.22, 0.0, 0.12)
            elif (T_B3_IMPACT - 0.04 <= t <= T_B3_IMPACT + 1.15) and (fr < F_B4):
                dust_u = (t - (T_B3_IMPACT - 0.04)) / 1.19
                dust_pos = (spec.X_COMB + 1.24, 0.0, spec.H_FLOOR + 0.12)
        set_vis(mech["dust_root"], dust_u >= 0.0)
        if dust_u >= 0.0:
            mech["dust_root"].location = Vector(dust_pos)
            sc = max(0.01, math.sin(dust_u * math.pi) * 0.92)
            for idx, pf in enumerate(mech["dust_puffs"]):
                a = (idx / 7.0) * 2.0 * math.pi
                r = 0.10 + dust_u * 0.46
                pf.location = Vector((math.cos(a) * r, math.sin(a) * r * 0.65, dust_u * 0.15 + (idx % 2) * 0.05))
                pf.scale = Vector((sc, sc, sc))

    bpy.app.handlers.frame_change_pre.clear()
    bpy.app.handlers.frame_change_pre.append(_on_frame_change)
    scene.frame_set(1)
    _on_frame_change(scene)

    return {
        "duration": duration,
        "beats": get_beats(timeline, fps),
        "thumbnails": [
            {"name": "thumb_fluid_01_toe_hop_9x16.png", "time": T_HOP_LAND + 1.2, "horizontal": False},
            {"name": "thumb_fluid_02_dual_track_9x16.png", "time": lerp(t_b6b, t_b6c, 0.45), "horizontal": False},
            {"name": "thumb_fluid_03_mall_finale_16x9.png", "time": lerp(t_b8, duration, 0.72), "horizontal": True},
        ],
    }
