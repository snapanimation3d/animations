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
from blender_studio.mocap_retarget import (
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

    t_b5b = _find_phrase_sec(timeline, "electric motor", lerp(t_b5a, t_b6a, 0.34), search_from=t_b5a + 1.5)
    t_b5c = _find_phrase_sec(timeline, "farther back", lerp(t_b5b, t_b6a, 0.50), search_from=t_b5b + 1.5)
    t_b6b = _find_phrase_sec(timeline, "at the top floor", lerp(t_b6a, t_b7a, 0.34), search_from=t_b6a + 2.0)
    t_b6c = _find_phrase_sec(timeline, "past the landing", lerp(t_b6b, t_b7a, 0.68), search_from=t_b6b + 2.0)
    t_b7b = _find_phrase_sec(timeline, "thankfully by 1921", lerp(t_b7a, t_b8, 0.48), search_from=t_b7a + 4.0)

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


def _set_bone_local_rotations(pose, rig: CharacterRig, local_deg_map: dict[str, tuple[float, float, float]]) -> None:
    """Directly set exact bone-local XYZ Euler rotations (degrees) on `pose.rotations` for millimeter-accurate IK-solved grips."""
    for jn, (rx, ry, rz) in local_deg_map.items():
        pb = rig.find_bone(jn)
        if pb is not None:
            pose.rotations[pb.name] = Euler((math.radians(rx), math.radians(ry), math.radians(rz)), "XYZ").to_quaternion().normalized()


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
    shots: list[list[tuple[float, tuple[float, float, float], tuple[float, float, float], float]]],
    fps: int,
    impact_shakes: list[tuple[float, float]] | None = None,
) -> None:
    """Keyframe multi-shot anime camera choreography with HARD 1-frame CONSTANT cuts & damped impact shakes."""
    all_keys: list[tuple[int, tuple, tuple, float, bool]] = []
    for s_idx, shot in enumerate(shots):
        is_last_shot = s_idx == len(shots) - 1
        next_shot_f0 = _f(shots[s_idx + 1][0][0], fps) if not is_last_shot else None
        for k_idx, (sec, loc, look, lens) in enumerate(shot):
            fr = _f(sec, fps)
            is_shot_end = (k_idx == len(shot) - 1) and (not is_last_shot)
            if next_shot_f0 is not None:
                if is_shot_end:
                    fr = next_shot_f0 - 1
                else:
                    fr = min(fr, next_shot_f0 - 2)
            all_keys.append((fr, loc, look, lens, is_shot_end))

    for fr, loc, look, lens, _ in all_keys:
        cam.location = Vector(loc)
        cam.keyframe_insert(data_path="location", frame=fr)
        tgt.location = Vector(look)
        tgt.keyframe_insert(data_path="location", frame=fr)
        cam.data.lens = lens
        cam.data.keyframe_insert(data_path="lens", frame=fr)

    cut_end_frames = {fr for fr, _, _, _, is_end in all_keys if is_end}
    for anim_obj in (cam, tgt, cam.data):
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

    if impact_shakes and cam.animation_data and cam.animation_data.action and tgt.animation_data and tgt.animation_data.action:
        cam_fcs = [next((fc for fc in iter_action_fcurves(cam.animation_data.action) if fc.data_path == "location" and fc.array_index == i), None) for i in range(3)]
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
                    cam.location = c_pos
                    cam.keyframe_insert(data_path="location", frame=fr_s)
                    tgt.location = t_pos
                    tgt.keyframe_insert(data_path="location", frame=fr_s)
            for anim_obj in (cam, tgt):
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
    hard_cuts = [t_b2, t_b3, t_b4, t_b7a, t_b7b, t_b8]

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

    # 3. Load Official Approved 10-Character Roster (ALL without capes or coat tails, NO Ukinami Yuzuha!)
    NO_CAPE_COAT = {"coattails": False, "cape": False}
    hu_tao = CharacterRig.load("hu_tao", name="HuTao", target_height=1.56, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False)
    hu_tao.equip_high_heels(heel_height=0.076, initial_visible=True, add_outline=True)

    hu_tao_bf = CharacterRig.load("hu_tao_barefoot", name="HuTaoBarefoot", target_height=1.56, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False)
    belle = CharacterRig.load("belle", name="Belle", target_height=1.58, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False)
    furina = CharacterRig.load("furina", name="Furina", target_height=1.56, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False)
    yoimiya = CharacterRig.load("yoimiya", name="Yoimiya", target_height=1.57, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False)
    burnice = CharacterRig.load("burnice", name="Burnice", target_height=1.58, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False)
    amber = CharacterRig.load("amber", name="Amber", target_height=1.58, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False)
    ellen = CharacterRig.load("ellen", name="Ellen", target_height=1.58, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False)
    march7 = CharacterRig.load("march_7th", name="March7th", target_height=1.58, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False)
    anby = CharacterRig.load("anby", name="Anby", target_height=1.56, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False)
    silver_wolf = CharacterRig.load("silver_wolf", name="SilverWolf", target_height=1.52, outfit_parts=NO_CAPE_COAT, add_outline=True, enable_physics=False)

    clip_cache: dict = {}

    # Exact word-locked milestone timestamps from upgraded Fluid narration timeline.json!
    t_peel0 = _find_phrase_sec(timeline, "pull off the side", lerp(t_b4, t_b5a, 0.80), search_from=t_b4 + 3.0)
    t_peel1 = min(t_b5a - 0.35, t_peel0 + 1.25)

    T_B3_CATCH = _find_phrase_sec(timeline, "catch a toe", lerp(t_b3, t_b4, 0.52), search_from=t_b3 + 4.0)
    T_B3_IMPACT = _find_phrase_sec(timeline, "eating shit", T_B3_CATCH + 1.15, search_from=T_B3_CATCH + 0.4)
    # Crisp true-gravity 120fps CMU trip_fall_forward (~0.92s from snagging the jagged lip -> flush 2F marble impact!)
    T_B3_TRIP_START = clamp(T_B3_CATCH - 0.04, t_b3 + 4.0, T_B3_IMPACT - 0.88)
    T_B3_STEP_OFF = max(t_b3 + 3.6, T_B3_TRIP_START - 0.42)

    # Beat 7A BAIT-AND-SWITCH 4-ACT COMEDY:
    #   Act 0: Carefree barefoot ride (both feet flat inside ONE step!) -> right big toe nudges cleanly to X_GAP_LIP
    #   Act 1 (0.26s): Crisp shock freeze right at the lip (ZERO slab clipping, ZERO tacky 3D starburst!)
    #   Act 2 (0.96s): Hilarious 2-yank tug-of-war leaning way back with healthy left heel planted!
    #   Act 3 (0.36s pop + 2.15s = ~3 frantic off-balance hops): Both hands clutching raised bare RIGHT foot, hopping ONLY on LEFT foot!
    #   Act 4 (~3.0s): Loses balance on hop 3 -> plops onto butt furiously cradling & nursing her throbbing right big toe!
    T_TOE_PINCH = _find_phrase_sec(timeline, "right up until", lerp(t_b7a, t_b7b, 0.50), search_from=t_b7a + 2.5)
    T_TOE_PINCH = clamp(T_TOE_PINCH, t_b7a + 4.0, t_b7b - 5.40)
    T_TOE_FREEZE_END = T_TOE_PINCH + 0.26
    T_TOE_TUG_END = T_TOE_FREEZE_END + 0.96
    T_HOP_LAND = T_TOE_TUG_END + 0.36
    T_HOP_COLLAPSE = min(t_b7b - 2.35, T_HOP_LAND + 2.15)
    T_SIT_SETTLE = T_HOP_COLLAPSE + 0.34

    t_slide_under = _find_phrase_sec(timeline, "slide under your sole", lerp(t_b7b, t_b8, 0.76), search_from=t_b7b + 4.0)
    T_COMB_GLIDE_START = min(t_slide_under - 1.30, t_b8 - 4.70)
    T_COMB_GLIDE_END = T_COMB_GLIDE_START + 1.85
    T_COMB_STRIDE_END = min(t_b8 - 1.30, T_COMB_GLIDE_END + 1.40)

    # ZERO `scale=0.00` pauses anywhere! Escalator stays smoothly alive throughout Beats 4 -> 6C!
    slowmo_windows = [
        {"start": t_b2, "end": T_B3_STEP_OFF + 0.60, "scale": 0.18, "ramp": 0.25},      # 0: Rigid stairs climb
        {"start": t_b4, "end": t_peel0 - 0.10, "scale": 0.52, "ramp": 0.25},             # 1: Beat 4 wide side demo
        {"start": t_peel0, "end": t_b6a - 0.12, "scale": 0.16, "ramp": 0.35},            # 2: Beats 5A-5C living slow-mo (NO FREEZE!)
        {"start": t_b6a, "end": t_b6b - 0.08, "scale": 0.56, "ramp": 0.30},              # 3: Beat 6A "Now hit play!" crisp ramp-up!
        {"start": t_b6b, "end": t_b6c - 0.08, "scale": 0.44, "ramp": 0.28},              # 4: Beat 6B smooth top flattening
        {"start": t_b6c, "end": t_b7a - 0.06, "scale": 0.42, "ramp": 0.25},              # 5: Beat 6C sprocket rollover
        {"start": t_b7a, "end": t_b7b - 0.04, "scale": 0.19, "ramp": 0.25},              # 6: Beat 7A bare-toe pinch (auto-tuned below!)
        {"start": t_b7b, "end": t_b8 - 1.20, "scale": 0.16, "ramp": 0.25},               # 7: Beat 7B comb glide (auto-tuned below!)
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
            if smp["zone"] == "slope":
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
    b7a_win = slowmo_windows[6]
    for _ in range(18):
        cur_x = modern_step_world_xz(STEP_BAREFOOT, T_TOE_PINCH)[0]
        err_x = TARGET_BF_MID_X - cur_x
        if abs(err_x) < 1e-4:
            break
        b7a_win["scale"] = clamp(b7a_win["scale"] + err_x / max(0.2, V_ESC * (T_TOE_PINCH - b7a_win["start"])), 0.10, 0.34)

    # Beat 7B exact comb-plate approach alignment
    TARGET_COMB_X = spec.X_COMB - 0.28
    STEP_COMB = find_modern_step_at_x(TARGET_COMB_X, T_COMB_GLIDE_START)
    b7b_win = slowmo_windows[7]
    b7b_win["scale"] = 0.24
    for _ in range(18):
        cur_x = modern_step_world_xz(STEP_COMB, T_COMB_GLIDE_START)[0]
        err_x = TARGET_COMB_X - cur_x
        if abs(err_x) < 1e-4:
            break
        b7b_win["scale"] = clamp(b7b_win["scale"] + err_x / max(0.2, V_ESC * (T_COMB_GLIDE_START - b7b_win["start"])), 0.10, 0.34)

    # Align rigid step so Hu Tao reaches the jagged top lip (`X_COMB - 0.28`) right at T_B3_STEP_OFF -> toe catches RIGHT ON THE LIP!
    STEP_RIGID_B23 = find_rigid_step_at_x(spec.X_COMB - 0.28, T_B3_STEP_OFF)
    b23_off_x, b23_off_z, _, _ = rigid_step_world_xz(STEP_RIGID_B23, T_B3_STEP_OFF)
    bf_pinch_mid_x, bf_pinch_mid_z, _ = modern_step_world_xz(STEP_BAREFOOT, T_TOE_PINCH)
    BF_ROOT_OFFSET_X = -0.080
    bf_pinch_rx = bf_pinch_mid_x + BF_ROOT_OFFSET_X
    comb_start_x, comb_start_z, _ = modern_step_world_xz(STEP_COMB, T_COMB_GLIDE_START)
    V_COMB_STEP = max(0.11, V_ESC * b7b_win["scale"])
    COMB_GLIDE_END_X = spec.X_COMB + 0.18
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
    bf_ranges = _intersect_ranges(render_ranges, [(F_B7A, F_B7B - 1)])
    belle_ranges = _intersect_ranges(render_ranges, [(1, F_B3 - 1), (F_B8, total_f)])
    fur_ranges = _intersect_ranges(render_ranges, [(F_B3, _f(t_b4 + 9.5, fps) - 1), (F_B8, total_f)])
    yoi_ranges = _intersect_ranges(render_ranges, [(F_B4, _f(t_b5a - 0.5, fps) - 1), (F_B8, total_f)])
    burnice_ranges = _intersect_ranges(render_ranges, [(1, F_B2 - 1), (F_B7A, total_f)])
    amber_ranges = _intersect_ranges(render_ranges, [(1, F_B2 - 1), (F_B7A, total_f)])
    ellen_ranges = _intersect_ranges(render_ranges, [(F_B2, F_B3 - 1), (F_B8, total_f)])
    march_ranges = _intersect_ranges(render_ranges, [(F_B3, F_B4 - 1), (F_B8, total_f)])
    anby_ranges = _intersect_ranges(render_ranges, [(F_B4, _f(t_b5a - 0.5, fps) - 1), (F_B8, total_f)])
    sw_ranges = _intersect_ranges(render_ranges, [(1, F_B2 - 1), (F_B4, _f(t_b5a - 0.5, fps) - 1), (F_B8, total_f)])

    # ---------------- 4. LOAD NATIVE JAPANESE `.vrma` + 120FPS CMU + VRM MOCAP LIBRARIES ----------------
    # Note: NEVER use `Relax.vrma` (wide airplane stretch) or `hello.vrma` (15s overhead windmill) as standing idles!
    # `LookAround.vrma` (L_arm_Y=[-0.95..-0.90]) & `greeting.vrma` keep arms genuinely natural at real-time speed!
    ht_c = {
        "walk": load_retargeted_clip(hu_tao, CMU_DIR / "walk_casual.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "relax": load_retargeted_clip(hu_tao, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "look": load_retargeted_clip(hu_tao, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "think": load_retargeted_clip(hu_tao, VRMA_DIR / "Thinking.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "peace": load_retargeted_clip(hu_tao, VRMA_DIR / "peace_sign.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "clap": load_retargeted_clip(hu_tao, VRMA_DIR / "Clapping.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "pride_u": load_retargeted_clip(hu_tao, VRM_DIR / "pride.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "confusion_u": load_retargeted_clip(hu_tao, VRM_DIR / "confusion.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "realization_u": load_retargeted_clip(hu_tao, VRM_DIR / "realization.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "joy2_u": load_retargeted_clip(hu_tao, VRM_DIR / "joy2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "relief_u": load_retargeted_clip(hu_tao, VRM_DIR / "relief.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "balance": load_retargeted_clip(hu_tao, CMU_DIR / "balance_one_leg.bvh", clip_start_sec=0.80, clip_end_sec=5.80, yaw_ref_sec=1.00, clip_cache=clip_cache),
        "fear_u": load_retargeted_clip(hu_tao, VRM_DIR / "fear.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "banana_slip": load_retargeted_clip(hu_tao, CMU_DIR / "banana_peel_slip.bvh", clip_start_sec=1.40, clip_end_sec=4.85, yaw_ref_sec=1.50, use_hips_xy=False, clip_cache=clip_cache),
        # FULL continuous real human forward trip: raw 2.35s toe catch -> 2.8s lunge -> 3.2s dive -> 3.6s crash -> 5.8s sprawl!
        "trip_full": load_retargeted_clip(hu_tao, CMU_DIR / "trip_fall_forward.bvh", clip_start_sec=2.35, clip_end_sec=5.80, yaw_ref_sec=2.45, use_hips_xy=False, clip_cache=clip_cache),
        "sit_floor": load_retargeted_clip(hu_tao, CMU_DIR / "sit_on_ground.bvh", clip_start_sec=0.50, clip_end_sec=5.50, yaw_ref_sec=0.60, clip_cache=clip_cache),
    } if ht_ranges else {}

    bf_c = {
        "relax": load_retargeted_clip(hu_tao_bf, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "look": load_retargeted_clip(hu_tao_bf, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        # Pure LEFT-foot one-foot hop window (8.20s..10.15s: LEFT foot stays cleanly on floor hopping, RIGHT foot stays high!)
        "hop_left": load_retargeted_clip(hu_tao_bf, CMU_DIR / "hop_one_foot.bvh", clip_start_sec=8.20, clip_end_sec=10.15, yaw_ref_sec=8.30, mirror_lr=False, clip_cache=clip_cache),
        # Act 4 collapse onto marble floor to nurse & inspect her throbbing bare right big toe!
        "sit_floor": load_retargeted_clip(hu_tao_bf, CMU_DIR / "sit_on_ground.bvh", clip_start_sec=1.60, clip_end_sec=4.00, yaw_ref_sec=1.70, clip_cache=clip_cache),
    } if bf_ranges else {}

    belle_c = {
        "walk": load_retargeted_clip(belle, CMU_DIR / "walk_casual.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "relax": load_retargeted_clip(belle, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "look": load_retargeted_clip(belle, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "surp": load_retargeted_clip(belle, VRMA_DIR / "Surprised.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "hello": load_retargeted_clip(belle, VRMA_DIR / "greeting.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "amusement_u": load_retargeted_clip(belle, VRM_DIR / "amusement.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
    } if belle_ranges else {}

    fur_c = {
        "walk": load_retargeted_clip(furina, CMU_DIR / "walk_jaunty.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "relax": load_retargeted_clip(furina, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "surp": load_retargeted_clip(furina, VRMA_DIR / "Surprised.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "clap": load_retargeted_clip(furina, VRMA_DIR / "Clapping.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "amusement_u": load_retargeted_clip(furina, VRM_DIR / "amusement.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
    } if fur_ranges else {}

    yoi_c = {
        "walk": load_retargeted_clip(yoimiya, CMU_DIR / "walk_jaunty.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "bye": load_retargeted_clip(yoimiya, VRMA_DIR / "greeting.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "jump": load_retargeted_clip(yoimiya, VRMA_DIR / "Jump.vrma", auto_yaw_align=False, clip_cache=clip_cache),
    } if yoi_ranges else {}

    burnice_c = {
        "walk": load_retargeted_clip(burnice, CMU_DIR / "walk_jaunty.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "relax": load_retargeted_clip(burnice, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "surp": load_retargeted_clip(burnice, VRMA_DIR / "Surprised.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "clap": load_retargeted_clip(burnice, VRMA_DIR / "Clapping.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "jump": load_retargeted_clip(burnice, VRMA_DIR / "Jump.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "approval_u": load_retargeted_clip(burnice, VRM_DIR / "approval.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "amusement_u": load_retargeted_clip(burnice, VRM_DIR / "amusement.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
    } if burnice_ranges else {}

    amber_c = {
        "walk": load_retargeted_clip(amber, CMU_DIR / "walk_casual.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "relax": load_retargeted_clip(amber, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "surp": load_retargeted_clip(amber, VRMA_DIR / "Surprised.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "bye": load_retargeted_clip(amber, VRMA_DIR / "greeting.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "disgust_u": load_retargeted_clip(amber, VRM_DIR / "disgust.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "pride_u": load_retargeted_clip(amber, VRM_DIR / "pride.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "relief_u": load_retargeted_clip(amber, VRM_DIR / "relief.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
    } if amber_ranges else {}

    ellen_c = {
        "walk": load_retargeted_clip(ellen, CMU_DIR / "walk_casual.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "sleepy": load_retargeted_clip(ellen, VRMA_DIR / "Sleepy.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "look": load_retargeted_clip(ellen, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "relax": load_retargeted_clip(ellen, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
    } if ellen_ranges else {}

    march_c = {
        "walk": load_retargeted_clip(march7, CMU_DIR / "walk_jaunty.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "relax": load_retargeted_clip(march7, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "surp": load_retargeted_clip(march7, VRMA_DIR / "Surprised.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "bye": load_retargeted_clip(march7, VRMA_DIR / "greeting.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "excitement_u": load_retargeted_clip(march7, VRM_DIR / "excitement.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
    } if march_ranges else {}

    anby_c = {
        "walk": load_retargeted_clip(anby, CMU_DIR / "walk_casual.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "think": load_retargeted_clip(anby, VRMA_DIR / "Thinking.vrma", auto_yaw_align=False, clip_cache=clip_cache),
        "relax": load_retargeted_clip(anby, VRMA_DIR / "LookAround.vrma", auto_yaw_align=False, clip_cache=clip_cache),
    } if anby_ranges else {}

    sw_c = {
        "walk": load_retargeted_clip(silver_wolf, CMU_DIR / "walk_casual.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "sit_bench": load_retargeted_clip(silver_wolf, VRM_DIR / "sit_idle2.bvh", clip_start_sec=1.50, auto_yaw_align=False, clip_cache=clip_cache),
        "disappointment_u": load_retargeted_clip(silver_wolf, VRM_DIR / "disappointment.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
    } if sw_ranges else {}

    # ---------------- 5. SHOD + HIGH-HEELED HU TAO FLUID CHOREOGRAPHY (BEATS 1-3, 7B, 8) ----------------
    belt_sx = mech["belt_start_x"]
    belt_ang = mech["belt_ang"]
    belt_ang_deg = math.degrees(belt_ang)
    belt_top_z = mech["belt_top_z"]

    def belt_surface_fn(wx: float, _wy: float) -> float:
        return belt_top_z(wx)

    def flat_upper_surface_fn(_wx: float, _wy: float) -> float:
        return spec.H_FLOOR

    def flat_ground_surface_fn(_wx: float, _wy: float) -> float:
        return 0.0

    def comb_surface_fn(wx: float, _wy: float) -> float:
        u = clamp((wx - (spec.X_COMB - 0.116)) / 0.139, 0.0, 1.0)
        return lerp(spec.H_FLOOR - spec.STEP_CLEAR_BELOW_FLOOR + 0.0010, spec.H_FLOOR + 0.0020, u)

    B1_WALK_START_X = -6.05
    B1_BELT_ENTRY_X = belt_sx + 0.22
    B1_RIDE_T0 = 3.10
    B1_ANKLE_WOB_T = _find_phrase_sec(timeline, "drags you halfway", lerp(B1_RIDE_T0, t_b2, 0.62), search_from=B1_RIDE_T0 + 2.0)
    B1_SKID_T0 = _find_phrase_sec(timeline, "heels lose grip", lerp(B1_ANKLE_WOB_T, t_b2, 0.20), search_from=B1_ANKLE_WOB_T + 0.5)
    B1_WIPEOUT_T = _find_phrase_sec(timeline, "feet fly out", lerp(B1_SKID_T0, t_b2, 0.25), search_from=B1_SKID_T0 + 0.5)
    B1_WIPEOUT_T = clamp(B1_WIPEOUT_T - 0.10, B1_RIDE_T0 + 8.5, t_b2 - 5.60)
    B1_SKID_T0 = clamp(B1_SKID_T0, B1_RIDE_T0 + 5.0, B1_WIPEOUT_T - 1.15)

    def _b1_skid_x(t: float) -> float:
        return B1_BELT_ENTRY_X + (t - B1_RIDE_T0) * V_BELT * math.cos(belt_ang)

    B1_PEAK_X = _b1_skid_x(B1_SKID_T0)
    B1_SLIP_START_X = _b1_skid_x(B1_WIPEOUT_T)
    # Crisp true-gravity banana_peel_slip (1.05s from heel slip -> belt crash, ZERO Moon-gravity float!)
    B1_FALL_DONE_T = B1_WIPEOUT_T + 1.05
    B1_FALL_END_X = max(belt_sx + 1.15, B1_SLIP_START_X - 0.34)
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
            u = clamp(t / B1_RIDE_T0, 0.0, 1.0)
            return lerp(B1_WALK_START_X, B1_BELT_ENTRY_X, smoothstep(0.0, 1.0, u) * 0.22 + u * 0.78)
        elif t < B1_WIPEOUT_T:
            return B1_BELT_ENTRY_X + (t - B1_RIDE_T0) * V_BELT * math.cos(belt_ang)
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
        # ==================== BEAT 1: FLUID WALK -> BELT-CATCH INERTIA -> REAL SLIP -> RAMP SLIDE ====================
        if t < T_B2:
            if t < B1_RIDE_T0:
                u = t / B1_RIDE_T0
                dist_total = B1_BELT_ENTRY_X - B1_WALK_START_X
                u_pos = smoothstep(0.0, 1.0, u) * 0.22 + u * 0.78
                rx = B1_WALK_START_X + dist_total * u_pos
                walk_phase = (rx - B1_WALK_START_X) / WALK_CASUAL_SPEED_MPS
                p_walk = ht_c["walk"].sample(walk_phase, loop_mode="loop", loop_fade_sec=0.22)
                p_stand = ht_c["relax"].sample(t * 1.02, loop_mode="loop", loop_fade_sec=0.45)
                w_stop = smoothstep(B1_RIDE_T0 - 0.45, B1_RIDE_T0, t)
                pose = blend_poses(p_walk, p_stand, w_stop)
                on_belt = smoothstep(belt_sx - 0.08, belt_sx + 0.20, rx)
                # Disney Principle #2/#5: gentle backward torso inertia catch & knee settle as heels board the moving belt!
                catch_pulse = math.sin(smoothstep(B1_RIDE_T0 - 0.55, B1_RIDE_T0, t) * math.pi)
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "左足": (-14.0 * w_stop, 0.0, 0.0),
                        "左ひざ": (22.0 * w_stop + 6.0 * catch_pulse, 0.0, 0.0),
                        "左足首": (-belt_ang_deg * 0.92, 0.0, 0.0),
                        "右足": (3.0 * w_stop, 0.0, 0.0),
                        "右ひざ": (5.0 * catch_pulse, 0.0, 0.0),
                        "右足首": (-belt_ang_deg * 0.95, 0.0, 0.0),
                        "上半身": (7.5 - 6.5 * catch_pulse, 0.0, 0.0),
                    },
                    weight=on_belt,
                )
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": belt_top_z(rx),
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "relaxed",
                    "ground_mode": "feet", "surface_z_fn": belt_surface_fn,
                    "footwear": "high_heels", "living_weight": 0.45,
                }

            elif t < B1_SKID_T0:
                dt = t - B1_RIDE_T0
                rx = B1_BELT_ENTRY_X + dt * V_BELT * math.cos(belt_ang)
                p_rel = ht_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                p_look = ht_c["look"].sample(max(0.0, dt - 1.0) * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                p_think = ht_c["think"].sample(max(0.0, t - (B1_ANKLE_WOB_T - 1.2)) * 1.06, loop_mode="loop", loop_fade_sec=0.45)
                p_bal = ht_c["balance"].sample(max(0.0, t - B1_ANKLE_WOB_T) * 1.08, loop_mode="loop", loop_fade_sec=0.40)

                pose = blend_poses(p_rel, p_look, smoothstep(B1_RIDE_T0 + 1.2, B1_RIDE_T0 + 2.4, t) * (1.0 - smoothstep(B1_ANKLE_WOB_T - 1.2, B1_ANKLE_WOB_T, t)))
                pose = blend_poses(pose, p_think, smoothstep(B1_ANKLE_WOB_T - 1.2, B1_ANKLE_WOB_T, t) * 0.72)
                w_bal = smoothstep(B1_ANKLE_WOB_T + 0.6, B1_SKID_T0 - 0.15, t)
                pose = layer_upper_body(pose, p_bal, hu_tao, weight=w_bal * 0.90)

                w_wob = smoothstep(B1_ANKLE_WOB_T - 0.3, B1_SKID_T0 - 0.1, t)
                ank_roll = math.sin(dt * 6.5) * 4.8 * w_wob
                look_dn = 13.0 * smoothstep(B1_ANKLE_WOB_T - 0.2, B1_ANKLE_WOB_T + 0.9, t)
                ank_slope = -belt_ang_deg * 0.94
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "左足": (-14.0 - 4.0 * w_bal, 0.0, 0.0),
                        "左ひざ": (22.0 + 7.0 * w_bal, 0.0, 0.0),
                        "左足首": (ank_slope, ank_roll, 0.0),
                        "右足": (3.0 - 5.0 * w_bal, 0.0, 0.0),
                        "右ひざ": (3.0 + 9.0 * w_bal, 0.0, 0.0),
                        "右足首": (ank_slope - 1.5, -ank_roll, 0.0),
                        "上半身": (5.0 + 3.0 * w_bal, ank_roll * 0.35, 0.0),
                        "頭": (look_dn, 0.0, 0.0),
                    },
                    weight=1.0,
                )
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": belt_top_z(rx),
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "open_expressive" if w_wob > 0.45 else "relaxed",
                    "ground_mode": "feet", "surface_z_fn": belt_surface_fn,
                    "footwear": "high_heels", "living_weight": 0.85,
                }

            elif t < B1_WIPEOUT_T:
                dt = t - B1_SKID_T0
                dur_sk = max(0.2, B1_WIPEOUT_T - B1_SKID_T0)
                u = clamp(dt / dur_sk, 0.0, 1.0)
                u_in = smoothstep(0.0, 0.30, dt)
                rx = _b1_skid_x(t)
                p_rel = ht_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                bal_phase0 = max(0.0, B1_SKID_T0 - B1_ANKLE_WOB_T) * 1.08
                p_bal = ht_c["balance"].sample(bal_phase0 + dt * 1.25, loop_mode="loop", loop_fade_sec=0.40)
                p_fear = ht_c["fear_u"].sample(dt * 1.20, loop_mode="loop", loop_fade_sec=0.35)
                pose = blend_poses(p_rel, p_bal, lerp(0.55, 0.90, u_in))
                pose = layer_upper_body(pose, p_fear, hu_tao, weight=smoothstep(0.25, 0.85, u) * 0.60)
                wob = math.sin(dt * 7.8) * (0.45 + 0.55 * u) * u_in
                ank_r = wob * 11.5
                tip_back = -18.0 * (u * u)
                ank_slope = -belt_ang_deg * 0.94
                w_fade_out = 1.0 - smoothstep(B1_WIPEOUT_T - 0.40, B1_WIPEOUT_T, t)
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "左足": (-18.0 - 4.0 * wob, 0.0, 0.0),
                        "左ひざ": (29.0 + 6.0 * wob, 0.0, 0.0),
                        "左足首": (ank_slope, ank_r, 0.0),
                        "右足": (-2.0 + 4.0 * wob, 0.0, 0.0),
                        "右ひざ": (12.0 + 5.0 * u_in - 6.0 * wob, 0.0, 0.0),
                        "右足首": (ank_slope - 1.5, -ank_r, 0.0),
                        "上半身": (8.0 + 2.0 * u_in + tip_back, wob * 11.0, 0.0),
                        "頭": (lerp(12.0, 14.0 * (1.0 - u), u_in), wob * 9.0, 0.0),
                    },
                    weight=w_fade_out,
                )
                # Seamless snappy blend into FULL real human banana_peel_slip anticipation (local 0.85s = raw 2.25s!)
                w_to_slip = smoothstep(B1_WIPEOUT_T - 0.24, B1_WIPEOUT_T, t)
                if w_to_slip > 0.0:
                    pose = blend_poses(pose, ht_c["banana_slip"].sample(0.85, loop_mode="clamp"), w_to_slip)
                return {
                    "root_x": rx, "root_y": wob * 0.018 * (1.0 - w_to_slip), "root_z": belt_top_z(rx),
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "open_expressive",
                    "ground_mode": "feet", "surface_z_fn": belt_surface_fn,
                    "footwear": "high_heels", "living_weight": 0.40,
                }

            elif t < B1_FALL_DONE_T:
                # CRISP TRUE-GRAVITY 120FPS HUMAN `banana_peel_slip.bvh` (1.05s from heel slip -> belt impact!)
                dt = t - B1_WIPEOUT_T
                dur_f = max(0.1, B1_FALL_DONE_T - B1_WIPEOUT_T)
                u = clamp(dt / dur_f, 0.0, 1.0)
                rx = lerp(B1_SLIP_START_X, B1_FALL_END_X, u * u)
                p_slip = ht_c["banana_slip"].sample(0.85 + u * 1.75, loop_mode="clamp")
                w_tuck = smoothstep(0.10, 0.30, dt) * (1.0 - smoothstep(dur_f - 0.20, dur_f, dt))
                if w_tuck > 0.0:
                    apply_additive_arm_rotations(
                        p_slip, hu_tao,
                        {
                            "右腕": (-24.0, 56.0, -32.0), "右ひじ": (-40.0, 0.0, 0.0),
                            "左腕": (-24.0, -56.0, 32.0), "左ひじ": (-40.0, 0.0, 0.0),
                        },
                        weight=w_tuck,
                    )
                pitch_slope = -belt_ang_deg * smoothstep(B1_WIPEOUT_T + 0.35, B1_WIPEOUT_T + 0.78, t)
                fb_blend = smoothstep(0.08, 0.40, dt)
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": belt_top_z(rx),
                    "yaw_deg": 90.0, "root_pitch_deg": pitch_slope,
                    "pose": p_slip, "hand_pose": "open_expressive",
                    "ground_mode": "feet_to_fullbody", "fullbody_blend": fb_blend, "max_z_step": 0.065,
                    "surface_z_fn": belt_surface_fn, "footwear": "high_heels",
                    "living_weight": 0.15, "fluid_stiffness": 1.45,
                }

            elif t < B1_SLIDE_END_T:
                rx, bounce = ramp_sim["sample"](t)
                p_slip_end = ht_c["banana_slip"].sample(2.60 + (t - B1_FALL_DONE_T) * 0.85, loop_mode="clamp")
                p_sit = ht_c["sit_floor"].sample((t - B1_FALL_DONE_T) * 1.05, loop_mode="clamp")
                w_sit = smoothstep(B1_FALL_DONE_T, B1_APRON_EXIT_T + 0.15, t)
                pose = blend_poses(p_slip_end, p_sit, w_sit)
                on_ramp = smoothstep(belt_sx - 0.55, belt_sx + 0.16, rx)
                leg_lift = lerp(-16.0, -54.0, on_ramp)
                knee_bend = lerp(12.0, 26.0, on_ramp)
                ankle_flex = lerp(-11.0, -14.0, on_ramp)
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "左足": (leg_lift, 0.0, 0.0), "右足": (leg_lift, 0.0, 0.0),
                        "左ひざ": (knee_bend, 0.0, 0.0), "右ひざ": (knee_bend, 0.0, 0.0),
                        "左足首": (ankle_flex, 0.0, 0.0), "右足首": (ankle_flex, 0.0, 0.0),
                    },
                    weight=w_sit,
                )
                pitch_slope = -belt_ang_deg * smoothstep(belt_sx - 0.30, belt_sx + 0.22, rx)
                yaw = lerp(90.0, 52.0, smoothstep(B1_APRON_EXIT_T, B1_SLIDE_END_T, t))
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": belt_top_z(rx) + bounce,
                    "yaw_deg": yaw, "root_pitch_deg": pitch_slope,
                    "pose": pose, "hand_pose": "open_expressive",
                    "ground_mode": "fullbody", "air_lift": bounce, "surface_z_fn": belt_surface_fn,
                    "footwear": "high_heels", "living_weight": 0.30,
                }

            else:
                dt = t - B1_SLIDE_END_T
                sit_t0 = (B1_SLIDE_END_T - B1_FALL_DONE_T) * 1.05
                sit_t = sit_t0 + 0.26 * (1.0 - math.cos(dt * 1.75))
                pose = ht_c["sit_floor"].sample(sit_t, loop_mode="clamp")
                w_sw = smoothstep(0.0, 0.45, dt)
                sway = math.sin(dt * 3.8) * 8.5 * w_sw
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "左足": (-16.0, 0.0, 0.0), "右足": (-16.0, 0.0, 0.0),
                        "左ひざ": (12.0, 0.0, 0.0), "右ひざ": (12.0, 0.0, 0.0),
                        "左足首": (-11.0, 0.0, 0.0), "右足首": (-11.0, 0.0, 0.0),
                        "上半身": (4.0 * w_sw, sway * 0.4, 0.0), "頭": (6.0 * w_sw, sway, -8.0 * w_sw),
                    },
                    weight=1.0,
                )
                return {
                    "root_x": B1_SIT_X, "root_y": 0.0, "root_z": 0.0,
                    "yaw_deg": 52.0, "pose": pose, "hand_pose": "relaxed",
                    "ground_mode": "fullbody", "surface_z_fn": flat_ground_surface_fn,
                    "footwear": "high_heels", "living_weight": 0.90,
                }

        # ==================== BEATS 2-3: CRISP REAL-TIME RIGID RIDE -> JAGGED-LIP TOE CATCH & TRIP ====================
        elif t < T_B4:
            if t < T_B3_STEP_OFF:
                sx, sz, _alpha, _zone = rigid_step_world_xz(STEP_RIGID_B23, t)
                p_rel = ht_c["relax"].sample(max(0.0, t - t_b2) * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                if t < T_B3:
                    p_look = ht_c["look"].sample(max(0.0, t - t_b2) * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                    p_pr = ht_c["pride_u"].sample(max(0.0, t - t_b2) * 1.02, loop_mode="loop", loop_fade_sec=0.40)
                    pose = blend_poses(p_rel, p_look, 0.45)
                    pose = layer_upper_body(pose, p_pr, hu_tao, weight=0.65)
                else:
                    p_think = ht_c["think"].sample(max(0.0, t - t_b3) * 1.06, loop_mode="loop", loop_fade_sec=0.45)
                    p_rl = ht_c["realization_u"].sample(max(0.0, t - (T_B3_STEP_OFF - 3.0)) * 1.06, loop_mode="loop", loop_fade_sec=0.40)
                    pose = blend_poses(p_rel, p_think, smoothstep(t_b3, t_b3 + 1.0, t) * 0.78)
                    pose = layer_upper_body(pose, p_rl, hu_tao, weight=smoothstep(T_B3_STEP_OFF - 2.8, T_B3_STEP_OFF - 1.4, t) * 0.72)
                    w_look = smoothstep(T_B3_STEP_OFF - 3.6, T_B3_STEP_OFF - 1.0, t)
                    apply_additive_arm_rotations(
                        pose, hu_tao,
                        {"頭": (18.0 * w_look, 0.0, 0.0), "上半身": (7.0 * w_look, 0.0, 0.0)},
                        weight=1.0,
                    )
                w_step = smoothstep(T_B3_STEP_OFF - 0.28, T_B3_STEP_OFF, t)
                if w_step > 0.0:
                    pose = blend_poses(pose, ht_c["walk"].sample(0.0, loop_mode="loop", loop_fade_sec=0.20), w_step)
                return {
                    "root_x": sx - 0.060, "root_y": 0.0, "root_z": sz,
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "relaxed",
                    "ground_mode": "feet", "surface_z_fn": (lambda _x, _y, z_step=sz: z_step),
                    "footwear": "default", "living_weight": 1.0,
                }

            elif t < T_B3_TRIP_START:
                # Snappy step forward RIGHT ONTO THE JAGGED RIGID LIP (`spec.X_COMB - 0.06`) where her front toe visibly snags!
                dt = t - T_B3_STEP_OFF
                dur_st = max(0.12, T_B3_TRIP_START - T_B3_STEP_OFF)
                u = clamp(dt / dur_st, 0.0, 1.0)
                rx = lerp(b23_off_x - 0.060, spec.X_COMB - 0.06, u)
                rz = lerp(b23_off_z, spec.H_FLOOR, smoothstep(0.0, 0.65, u))
                p_walk = ht_c["walk"].sample(dt * 1.25, loop_mode="loop", loop_fade_sec=0.20)
                p_trip0 = ht_c["trip_full"].sample(0.0, loop_mode="clamp")
                w_catch = smoothstep(T_B3_TRIP_START - 0.22, T_B3_TRIP_START, t)
                pose = blend_poses(p_walk, p_trip0, w_catch)
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": rz,
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "open_expressive" if w_catch > 0.3 else "relaxed",
                    "ground_mode": "feet", "surface_z_fn": (lambda _x, _y, z_cur=rz: z_cur),
                    "footwear": "default", "living_weight": 0.30,
                }

            elif t < T_B3_IMPACT:
                # CRISP TRUE-GRAVITY 120FPS HUMAN TRIP (~0.92s): toe snags RIGHT at `X_COMB - 0.06` -> forward stumble -> low realistic dive -> marble impact!
                dt = t - T_B3_TRIP_START
                dur_tr = max(0.25, T_B3_IMPACT - T_B3_TRIP_START)
                u = clamp(dt / dur_tr, 0.0, 1.0)
                rx = lerp(spec.X_COMB - 0.06, spec.X_COMB + 0.96, u)
                # Subtle 3cm natural stumble lift (ZERO trampoline float — real CMU gravity!)
                u_air = clamp((u - 0.48) / 0.52, 0.0, 1.0)
                air_arc = math.sin(u_air * math.pi) * 0.03 if u > 0.48 else 0.0
                pose = ht_c["trip_full"].sample(u * 1.25, loop_mode="clamp")
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": spec.H_FLOOR + air_arc,
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "open_expressive",
                    "ground_mode": "feet_to_fullbody", "fullbody_blend": smoothstep(0.42, 0.90, u),
                    "air_lift": air_arc, "surface_z_fn": flat_upper_surface_fn,
                    "footwear": "default", "living_weight": 0.10, "fluid_stiffness": 1.45,
                }

            else:
                # SEAMLESS CONTINUATION OF `trip_full` AT CRISP REAL-TIME SPEED (1.10x): crash -> short marble skid -> dazed groan!
                dt_imp = t - T_B3_IMPACT
                v_skid0 = 1.18
                a_skid = 0.20 * GRAVITY
                t_skid_stop = v_skid0 / a_skid
                dt_s = min(dt_imp, t_skid_stop)
                rx = (spec.X_COMB + 0.96) + v_skid0 * dt_s - 0.5 * a_skid * dt_s * dt_s
                vz_b = 0.30
                imp_b = max(0.0, vz_b * dt_imp - 0.5 * GRAVITY * dt_imp * dt_imp)
                pose = ht_c["trip_full"].sample(1.25 + dt_imp * 1.10, loop_mode="clamp")
                w_groan = smoothstep(T_B3_IMPACT + 1.1, T_B3_IMPACT + 1.8, t)
                if w_groan > 0.0:
                    gt = t - (T_B3_IMPACT + 1.1)
                    apply_additive_arm_rotations(
                        pose, hu_tao,
                        {"頭": (-12.0 + math.sin(gt * 4.2) * 5.5, math.sin(gt * 3.2) * 11.0, 0.0)},
                        weight=w_groan,
                    )
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": spec.H_FLOOR + imp_b,
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "relaxed",
                    "ground_mode": "fullbody", "air_lift": imp_b, "surface_z_fn": flat_upper_surface_fn,
                    "footwear": "default", "living_weight": 0.65,
                }

        elif t < T_B7B:
            return {
                "root_x": spec.X_COMB - 1.2, "root_y": 0.0, "root_z": spec.H_FLOOR,
                "yaw_deg": 90.0, "pose": ht_c["relax"].sample(0.0, loop_mode="clamp"),
                "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "footwear": "default",
            }

        # ==================== BEAT 7B: CRISP REAL-TIME COMB SCOOP -> SILKY WALK-OFF -> `peace_sign.vrma` WINK! ====================
        elif t < T_B8:
            if t < T_COMB_GLIDE_START:
                sx, sz, _ = modern_step_world_xz(STEP_COMB, t)
                dt = max(0.0, t - t_b7b)
                pose = ht_c["look"].sample(dt * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                apply_additive_arm_rotations(pose, hu_tao, {"頭": (12.0, 0.0, 0.0)}, weight=1.0)
                return {
                    "root_x": sx, "root_y": 0.0, "root_z": comb_surface_fn(sx, 0.0),
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "relaxed",
                    "ground_mode": "feet", "surface_z_fn": comb_surface_fn,
                    "footwear": "default", "living_weight": 1.0,
                }
            elif t < T_COMB_GLIDE_END:
                u = clamp((t - T_COMB_GLIDE_START) / max(0.1, T_COMB_GLIDE_END - T_COMB_GLIDE_START), 0.0, 1.0)
                rx = lerp(comb_start_x, COMB_GLIDE_END_X, u)
                dt = t - t_b7b
                pose = ht_c["look"].sample(dt * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                scoop = math.sin(clamp((rx - (spec.X_COMB - 0.14)) / 0.24, 0.0, 1.0) * math.pi)
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "左ひざ": (5.5 * scoop, 0.0, 0.0), "右ひざ": (5.5 * scoop, 0.0, 0.0),
                        "左足首": (-4.5 * scoop, 0.0, 0.0), "右足首": (-4.5 * scoop, 0.0, 0.0),
                        "頭": (lerp(12.0, 2.0, u), 0.0, 0.0),
                    },
                    weight=1.0,
                )
                w_step = smoothstep(T_COMB_GLIDE_END - 0.30, T_COMB_GLIDE_END, t)
                if w_step > 0.0:
                    pose = blend_poses(pose, ht_c["walk"].sample(0.0, loop_mode="loop", loop_fade_sec=0.20), w_step)
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": comb_surface_fn(rx, 0.0),
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "relaxed",
                    "ground_mode": "feet", "surface_z_fn": comb_surface_fn,
                    "footwear": "default", "living_weight": 0.85,
                }
            elif t < T_COMB_STRIDE_END:
                u = clamp((t - T_COMB_GLIDE_END) / max(0.1, T_COMB_STRIDE_END - T_COMB_GLIDE_END), 0.0, 1.0)
                u_pos = smoothstep(0.0, 1.0, u) * 0.22 + u * 0.78
                rx = lerp(COMB_GLIDE_END_X, spec.X_COMB + 0.94, u_pos)
                walk_phase = max(0.0, (rx - COMB_GLIDE_END_X) / WALK_CASUAL_SPEED_MPS)
                p_walk = ht_c["walk"].sample(walk_phase, loop_mode="loop", loop_fade_sec=0.20)
                p_peace = ht_c["peace"].sample(max(0.0, t - (T_COMB_STRIDE_END - 0.45)) * 1.06, loop_mode="loop", loop_fade_sec=0.45)
                w_stop = smoothstep(T_COMB_STRIDE_END - 0.48, T_COMB_STRIDE_END, t)
                pose = blend_poses(p_walk, p_peace, w_stop)
                yaw = lerp(90.0, 10.0, smoothstep(T_COMB_GLIDE_END + 0.16, T_COMB_STRIDE_END, t))
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": spec.H_FLOOR,
                    "yaw_deg": yaw, "pose": pose,
                    "hand_pose": "peace_right" if w_stop > 0.55 else "relaxed",
                    "ground_mode": "feet", "surface_z_fn": comb_surface_fn,
                    "footwear": "default", "living_weight": 0.80,
                }
            else:
                dt = t - T_COMB_STRIDE_END
                pose = ht_c["peace"].sample(0.45 + dt * 1.06, loop_mode="loop", loop_fade_sec=0.45)
                return {
                    "root_x": spec.X_COMB + 0.94, "root_y": 0.0, "root_z": spec.H_FLOOR,
                    "yaw_deg": 10.0, "pose": pose, "hand_pose": "peace_right",
                    "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn,
                    "footwear": "default", "living_weight": 1.0,
                }

        # ==================== BEAT 8: CRISP REAL-TIME `peace_sign.vrma` -> `Clapping.vrma` FINALE ====================
        else:
            dt = t - t_b8
            p_peace = ht_c["peace"].sample(dt * 1.06, loop_mode="loop", loop_fade_sec=0.45)
            p_clap = ht_c["clap"].sample(max(0.0, dt - 2.6) * 1.08, loop_mode="loop", loop_fade_sec=0.45)
            w_cl = smoothstep(t_b8 + 2.6, t_b8 + 3.4, t)
            pose = blend_poses(p_peace, p_clap, w_cl)
            return {
                "root_x": spec.X_COMB + 0.88, "root_y": 0.05, "root_z": spec.H_FLOOR,
                "yaw_deg": 8.0, "pose": pose,
                "hand_pose": "open_expressive" if w_cl > 0.45 else "peace_right",
                "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn,
                "footwear": "default", "living_weight": 1.0,
            }

    hu_tao_tracks: dict[str, dict[int, Vector]] = {}
    if ht_ranges:
        bake_composed_character(
            hu_tao, fps, duration, hu_tao_eval, "HuTao",
            scene_cut_secs=hard_cuts,
            track_bones=["頭", "右足首", "右足先EX", "右つま先"],
            out_tracks=hu_tao_tracks,
            frame_ranges=ht_ranges,
            fluid_pass=True,
            living_motion=True,
        )

    ht_exprs = [
        (0.00, "playful_grin", True),
        (B1_RIDE_T0 + 2.2, "wink_proud", False),
        (B1_ANKLE_WOB_T - 0.6, "curious", False),
        (B1_ANKLE_WOB_T + 1.0, "shock", False),
        (B1_SKID_T0, "panic", False),
        (B1_WIPEOUT_T, "shock_extreme", False),
        (B1_WIPEOUT_T + 0.65, "panic", False),
        (B1_SLIDE_END_T - 0.10, "dizzy", False),
        (t_b2, "playful_grin", True),
        (max(t_b2 + 2.0, t_b3 - 3.4), "wink_proud", False),
        (t_b3, "curious", True),
        (T_B3_STEP_OFF - 2.2, "shock", False),
        (T_B3_STEP_OFF, "panic", False),
        (T_B3_TRIP_START, "shock_extreme", False),
        (T_B3_IMPACT + 0.35, "dizzy", False),
        (t_b7b, "curious", True),
        (T_COMB_GLIDE_START + 0.6, "playful_grin", False),
        (T_COMB_STRIDE_END - 0.2, "wink_proud", False),
        (t_b8 - 1.2, "tehepero", False),
        (t_b8, "wink_proud", True),
        (t_b8 + 3.4, "laugh_joy", False),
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

    # ---------------- 6. BAREFOOT HU TAO (BEAT 7A: FLAT PLANTED FEET -> ZERO-CLIP LIP CATCH -> 4-ACT NON-REPETITIVE SLAPSTICK!) ----------------
    BF_HOP_BASE_X = spec.X_COMB + 1.42
    _BF_UPPER_AND_RLEG = (
        "上半身", "上半身2", "首", "頭",
        "左肩", "左腕", "左ひじ", "左手首",
        "右肩", "右腕", "右ひじ", "右手首",
        "右足", "右ひざ", "右足首",
    )

    def _apply_act3_clutch_pose(pose, hop_bob: float, wince_roll: float, toe_throb: float, off_bal_lean: float) -> None:
        for jn in _BF_UPPER_AND_RLEG:
            pb = hu_tao_bf.find_bone(jn)
            if pb and pb.name in pose.rotations:
                del pose.rotations[pb.name]
        # Exact bone-local millimeter-solved figure-4 stubbed-toe clutch (`L=3mm, R=6.6mm` right onto raised bare RIGHT ankle/foot!)
        _set_bone_local_rotations(
            pose, hu_tao_bf,
            {
                "上半身": (28.0 + hop_bob * 4.5, -4.0 + wince_roll * 0.35, off_bal_lean * 0.55),
                "上半身2": (24.0 + hop_bob * 3.5, -3.0 + wince_roll * 0.25, off_bal_lean * 0.45),
                "首": (-14.0, 4.0 + wince_roll * 0.4, 0.0),
                "頭": (-18.0 + hop_bob * 4.0, 6.0 + wince_roll, 4.0 - off_bal_lean * 0.35),
                "右足": (-145.0 + hop_bob * 2.5, -15.0, -65.0),
                "右ひざ": (111.0 - hop_bob * 3.0, 0.0, 0.0),
                "右足首": (-12.0 + toe_throb, 0.0, 0.0),
                "左肩": (-2.0, 0.0, -11.0),
                "左腕": (41.0 + hop_bob * 1.5, 57.0, -34.0),
                "左ひじ": (31.0, 15.0, -32.0),
                "右肩": (-3.0, 2.0, -22.0),
                "右腕": (2.0 + hop_bob * 1.5, 6.0, -70.0),
                "右ひじ": (0.0, 0.0, -36.0),
            },
        )

    def _apply_act4_seated_nurse_pose(pose, dt_sit: float) -> None:
        for jn in _BF_UPPER_AND_RLEG:
            pb = hu_tao_bf.find_bone(jn)
            if pb and pb.name in pose.rotations:
                del pose.rotations[pb.name]
        rock = math.sin(dt_sit * 5.8) * 6.5
        head_shake = math.sin(dt_sit * 8.2) * 14.0
        toe_wiggle = math.sin(dt_sit * 13.0) * 11.0
        # Exact bone-local millimeter-solved seated toe-nursing clutch (`L~2cm, R~4cm` cradling bare RIGHT foot on lap, clear face!)
        _set_bone_local_rotations(
            pose, hu_tao_bf,
            {
                "上半身": (29.0 + rock * 0.60, -4.0 + head_shake * 0.20, rock * 0.25),
                "上半身2": (23.0 + rock * 0.45, -3.0 + head_shake * 0.15, 0.0),
                "首": (-14.0, 4.0 + head_shake * 0.35, 0.0),
                "頭": (-20.0 + rock * 0.40, 6.0 + head_shake, 4.0 + rock * 0.30),
                "右足": (-130.0 + rock * 0.35, 9.0, -22.0),
                "右ひざ": (124.0 - rock * 0.35, 0.0, 0.0),
                "右足首": (-12.0 + toe_wiggle, 0.0, 0.0),
                "左肩": (2.0, 0.0, -22.0),
                "左腕": (2.0 + rock * 0.25, -12.0, -64.0),
                "左ひじ": (0.0, 0.0, -30.0),
                "右肩": (-2.0, 0.0, -22.0),
                "右腕": (2.0 + rock * 0.25, 4.0, -66.0),
                "右ひじ": (0.0, 0.0, -20.0),
            },
        )

    def _build_tug_pose(u_pull: float, strain: float, step_pitch_deg: float):
        p = bf_c["look"].sample((T_TOE_PINCH - t_b7a) * 1.02, loop_mode="loop", loop_fade_sec=0.45)
        apply_additive_arm_rotations(
            p, hu_tao_bf,
            {
                # Healthy LEFT foot planted FLAT & solid on the step tread for tug-of-war leverage (zero raised heel!)
                "左足": (lerp(1.0, 6.5, u_pull), 0.0, 0.0),
                "左ひざ": (lerp(3.0, 19.0, u_pull), 0.0, 0.0),
                "左足首": (lerp(-1.5, -8.5, u_pull), 0.0, 0.0),
                # Trapped RIGHT leg stretches taut at the lip edge as she yanks backward!
                "右足": (lerp(-8.0, -22.0, u_pull), 4.0 * u_pull, 0.0),
                "右ひざ": (lerp(6.0, 8.0, u_pull), 0.0, 0.0),
                "右足首": (lerp(2.0 + step_pitch_deg, 4.0 + step_pitch_deg, u_pull), 0.0, 0.0),
                # Torso leans WAY back yanking with BOTH arms!
                "上半身": (lerp(12.0, -24.0, u_pull), strain, 0.0),
                "頭": (lerp(36.0, 22.0, u_pull), -strain * 0.9, 0.0),
                "左腕": (lerp(-14.0, -48.0, u_pull), lerp(-34.0, -16.0, u_pull), lerp(24.0, -16.0, u_pull)),
                "右腕": (lerp(-14.0, -48.0, u_pull), lerp(34.0, 16.0, u_pull), lerp(-24.0, 16.0, u_pull)),
                "左ひじ": (lerp(-20.0, -34.0, u_pull), -10.0, 14.0),
                "右ひじ": (lerp(-20.0, -34.0, u_pull), 10.0, -14.0),
            },
            weight=1.0,
        )
        return p

    def barefoot_eval(t: float) -> dict:
        if t < T_TOE_PINCH:
            # Act 0: Carefree barefoot ride — BOTH bare feet planted FLAT & centered inside ONE single flat step tread!
            # Only in the final 0.36s right at "right up until", she lazily slides her RIGHT bare toe +4.2cm to kiss X_GAP_LIP!
            t_s = clamp(t, t_b7a, T_TOE_PINCH)
            sx, sz, _ = modern_step_world_xz(STEP_BAREFOOT, t_s)
            rx = sx + BF_ROOT_OFFSET_X
            dt = max(0.0, t_s - t_b7a)
            pose = bf_c["look"].sample(dt * 1.02, loop_mode="loop", loop_fade_sec=0.45)
            w_nudge = smoothstep(T_TOE_PINCH - 0.36, T_TOE_PINCH, t_s)
            w_jam = smoothstep(T_TOE_PINCH - 0.14, T_TOE_PINCH, t_s)
            smp_cur = spec.sample_gold(STEP_BAREFOOT * spec.STEP_PITCH + travel_at(t_s))
            step_pitch_deg = -math.degrees(smp_cur["phi"])
            if w_nudge > 0.0:
                apply_additive_arm_rotations(
                    pose, hu_tao_bf,
                    {
                        # LEFT foot stays 100% flat & grounded; ONLY RIGHT toe glides gently +4.2cm to touch the lip!
                        "右足": (-8.0 * w_nudge, 0.0, 0.0),
                        "右ひざ": (6.0 * w_nudge, 0.0, 0.0),
                        "右足首": ((2.0 + step_pitch_deg) * w_nudge, 0.0, 0.0),
                        "上半身": (12.0 * w_jam, 0.0, 0.0),
                        "頭": (lerp(0.0, 36.0, w_jam), 0.0, 0.0),
                        "左腕": (-14.0 * w_jam, -34.0 * w_jam, 24.0 * w_jam),
                        "右腕": (-14.0 * w_jam, 34.0 * w_jam, -24.0 * w_jam),
                    },
                    weight=1.0,
                )
            return {
                "root_x": rx, "root_y": 0.0, "root_z": sz,
                "yaw_deg": 90.0, "pose": pose,
                "hand_pose": "open_expressive" if w_jam > 0.30 else "relaxed",
                "ground_mode": "feet",
                "surface_z_fn": (lambda wx, _wy, ts=t_s: modern_step_surface_z_at(STEP_BAREFOOT, ts, wx)),
                "living_weight": 0.90 * (1.0 - w_jam),
            }

        elif t < T_TOE_FREEZE_END:
            # Act 1 (0.26s): Crisp anime SHOCK-FREEZE + micro-shudder right as her bare right big toe wedges cleanly at X_GAP_LIP!
            u_f = clamp((t - T_TOE_PINCH) / max(0.05, T_TOE_FREEZE_END - T_TOE_PINCH), 0.0, 1.0)
            smp_p = spec.sample_gold(STEP_BAREFOOT * spec.STEP_PITCH + travel_at(T_TOE_PINCH))
            step_pitch_deg = -math.degrees(smp_p["phi"])
            shud = math.sin(u_f * math.pi * 8.0) * 6.5 * math.sin(u_f * math.pi)
            pose = _build_tug_pose(0.0, shud, step_pitch_deg)
            return {
                "root_x": bf_pinch_rx, "root_y": 0.0, "root_z": bf_pinch_mid_z,
                "yaw_deg": 90.0, "pose": pose, "hand_pose": "open_expressive",
                "ground_mode": "feet", "living_weight": 0.05, "fluid_stiffness": 1.65,
                "surface_z_fn": (lambda wx, _wy: modern_step_surface_z_at(STEP_BAREFOOT, T_TOE_PINCH, wx)),
            }

        elif t < T_TOE_TUG_END:
            # Act 2 (0.96s): TWO-YANK COMEDIC TUG-OF-WAR! (Yank 1 -> still stuck! -> Bigger desperate Yank 2 -> POP!!)
            u_t = clamp((t - T_TOE_FREEZE_END) / max(0.05, T_TOE_TUG_END - T_TOE_FREEZE_END), 0.0, 1.0)
            smp_p = spec.sample_gold(STEP_BAREFOOT * spec.STEP_PITCH + travel_at(T_TOE_PINCH))
            step_pitch_deg = -math.degrees(smp_p["phi"])
            # Two unmistakable comic tug pulses: yank 1 peaks at u=0.32 (0.72), drops to 0.35 at u=0.52, desperate yank 2 peaks 1.0 at u=0.92!
            if u_t < 0.52:
                u_pull = 0.72 * math.sin(clamp(u_t / 0.52, 0.0, 1.0) * math.pi)
                u_pull = max(u_pull, 0.32 * smoothstep(0.0, 0.20, u_t))
            else:
                u_pull = lerp(0.32, 1.00, smoothstep(0.52, 0.90, u_t))
            strain = math.sin(u_t * math.pi * 10.0) * 5.5 * u_pull
            pose = _build_tug_pose(u_pull, strain, step_pitch_deg)
            rx = lerp(bf_pinch_rx, bf_pinch_rx - 0.13, u_pull)
            return {
                "root_x": rx, "root_y": 0.0, "root_z": bf_pinch_mid_z,
                "yaw_deg": lerp(90.0, 72.0, smoothstep(0.70, 1.0, u_t)),
                "pose": pose, "hand_pose": "fist",
                "ground_mode": "feet", "living_weight": 0.10, "fluid_stiffness": 1.45,
                "surface_z_fn": (lambda wx, _wy: modern_step_surface_z_at(STEP_BAREFOOT, T_TOE_PINCH, wx)),
            }

        elif t < T_HOP_LAND:
            # Act 3A (0.36s): EXPLOSIVE CARTOON POP-FREE SPRING onto open 2F marble, yanking bare RIGHT foot right into BOTH HANDS!
            dt_h = clamp(t - T_TOE_TUG_END, 0.0, T_HOP_LAND - T_TOE_TUG_END)
            dur_h = max(0.1, T_HOP_LAND - T_TOE_TUG_END)
            u = dt_h / dur_h
            arc_z = math.sin(u * math.pi) * 0.30
            rx = lerp(bf_pinch_rx - 0.13, BF_HOP_BASE_X, smoothstep(0.0, 1.0, u) * 0.30 + u * 0.70)
            z_base = lerp(bf_pinch_mid_z, spec.H_FLOOR, smoothstep(0.0, 0.55, u))

            smp_p = spec.sample_gold(STEP_BAREFOOT * spec.STEP_PITCH + travel_at(T_TOE_PINCH))
            p_tug_end = _build_tug_pose(1.0, 0.0, -math.degrees(smp_p["phi"]))
            p_hop0 = bf_c["hop_left"].sample(0.0, loop_mode="loop", loop_fade_sec=0.30)
            _apply_act3_clutch_pose(p_hop0, 0.0, 0.0, 0.0, 0.0)
            pose = blend_poses(p_tug_end, p_hop0, smoothstep(0.0, 0.48, u))
            return {
                "root_x": rx, "root_y": 0.0, "root_z": z_base + arc_z,
                "yaw_deg": lerp(72.0, 14.0, smoothstep(0.0, 1.0, u)),
                "pose": pose, "hand_pose": "fist",
                "ground_mode": "feet", "air_lift": arc_z,
                "surface_z_fn": (lambda _wx, _wy, zb=z_base: zb),
                "living_weight": 0.10, "fluid_stiffness": 1.45,
            }

        elif t < T_HOP_COLLAPSE:
            # Act 3B (2.15s — ONLY ~3 DISTINCT FRANTIC OFF-BALANCE HOPS, ZERO REPETITIVE LOOPING!):
            # Exclusively on healthy LEFT foot while BOTH HANDS tightly clutch her raised bare RIGHT ankle/foot!
            dt = t - T_HOP_LAND
            dur_hop = max(0.1, T_HOP_COLLAPSE - T_HOP_LAND)
            u_prog = clamp(dt / dur_hop, 0.0, 1.0)
            pose = bf_c["hop_left"].sample(dt * 1.32, loop_mode="loop", loop_fade_sec=0.25)
            hop_bob = math.sin(dt * 13.5)
            wince_roll = math.sin(dt * 10.5) * 14.0
            toe_throb = math.sin(dt * 18.0) * 14.0
            # Progressive off-balance lean building up toward her comic collapse onto her butt at u_prog -> 1.0!
            off_bal_lean = math.sin(u_prog * math.pi * 2.5) * (6.0 + 14.0 * u_prog)
            _apply_act3_clutch_pose(pose, hop_bob, wince_roll, toe_throb, off_bal_lean)
            # Short zig-zag off-balance stumble (~3 hops: right -> back-left -> stumble right before collapsing!)
            amp = smoothstep(0.0, 0.25, dt)
            r_x = BF_HOP_BASE_X + amp * (0.14 * math.sin(u_prog * math.pi * 1.5) + 0.10 * u_prog)
            r_y = amp * (0.11 * math.sin(u_prog * math.pi * 2.0))
            yaw_panic = 14.0 + amp * (math.sin(u_prog * math.pi * 2.5) * 24.0 - 8.0 * u_prog)
            return {
                "root_x": r_x, "root_y": r_y, "root_z": spec.H_FLOOR,
                "yaw_deg": yaw_panic, "pose": pose, "hand_pose": "fist",
                "ground_mode": "feet", "use_clip_air": True,
                "surface_z_fn": flat_upper_surface_fn,
                "living_weight": 0.15, "fluid_stiffness": 1.40,
            }

        else:
            # Act 4 (~2.5s): HILARIOUS SLAPSTICK PAYOFF — Loses balance on hop 3 -> plops hard onto her butt on 2F marble,
            # keeps her hurt bare RIGHT foot pulled up & cradled tightly in BOTH HANDS while rocking & wincing in disbelief!
            dt_c = t - T_HOP_COLLAPSE
            u_lin = clamp(dt_c / max(0.1, T_SIT_SETTLE - T_HOP_COLLAPSE), 0.0, 1.0)
            u_drop = u_lin ** 1.45  # Snappy gravity-accelerated butt-plop (zero mid-air hang!)
            # Match exact Act-3B end coordinates `(BF_HOP_BASE_X - 0.04, 0.0, yaw=6.0)` -> smooth backward butt-plop skid (+0.08m)!
            end_x0 = BF_HOP_BASE_X + (0.14 * math.sin(math.pi * 1.5) + 0.10)
            rx = lerp(end_x0, end_x0 + 0.06, smoothstep(0.0, 1.0, u_drop))
            ry = lerp(0.0, 0.08, smoothstep(0.0, 1.0, u_drop))
            yaw = lerp(6.0, 14.0, smoothstep(0.0, 1.0, u_drop))

            # Little 4cm impact bounce as her butt hits the marble floor right at T_SIT_SETTLE!
            dt_b = max(0.0, t - T_SIT_SETTLE)
            butt_bounce = max(0.0, 0.34 * dt_b - 0.5 * GRAVITY * dt_b * dt_b) if t >= T_SIT_SETTLE else 0.0

            p_hop_end = bf_c["hop_left"].sample((T_HOP_COLLAPSE - T_HOP_LAND) * 1.32, loop_mode="loop", loop_fade_sec=0.25)
            _apply_act3_clutch_pose(p_hop_end, 0.0, 0.0, 0.0, 16.0)
            p_sit = bf_c["sit_floor"].sample(min(2.3, 0.4 + dt_c * 1.45), loop_mode="clamp")
            _apply_act4_seated_nurse_pose(p_sit, max(0.0, dt_c - 0.25))
            pose = blend_poses(p_hop_end, p_sit, smoothstep(0.0, 0.90, u_drop))
            return {
                "root_x": rx, "root_y": ry, "root_z": spec.H_FLOOR + butt_bounce,
                "yaw_deg": yaw, "pose": pose, "hand_pose": "fist",
                "ground_mode": "feet_to_fullbody" if u_drop < 1.0 else "fullbody",
                "fullbody_blend": smoothstep(0.15, 0.95, u_drop),
                "air_lift": butt_bounce,
                "surface_z_fn": flat_upper_surface_fn,
                "living_weight": 0.35, "fluid_stiffness": 1.35,
            }

    bf_tracks: dict[str, dict[int, Vector]] = {}
    if bf_ranges:
        bake_composed_character(
            hu_tao_bf, fps, duration, barefoot_eval, "HuTaoBarefoot",
            scene_cut_secs=hard_cuts,
            track_bones=["右足首", "右足先EX", "右つま先", "左足首"],
            out_tracks=bf_tracks,
            frame_ranges=bf_ranges,
            fluid_pass=True,
            living_motion=True,
        )
    hu_tao_bf.set_expression("playful_grin", F_B7A, stepped=True)
    hu_tao_bf.set_expression("shock_extreme", _f(T_TOE_PINCH - 0.10, fps), fade_frames=2)
    hu_tao_bf.set_expression("agony_wince", _f(T_TOE_FREEZE_END, fps), fade_frames=2)
    hu_tao_bf.add_auto_blinks(F_B7A, F_B7B - 1, interval_frames=max(24, int(2.9 * fps)))
    _set_root_visible_keyframe(hu_tao_bf, False, 1)
    _set_root_visible_keyframe(hu_tao_bf, True, F_B7A)
    _set_root_visible_keyframe(hu_tao_bf, False, F_B7B)

    # ---------------- 7. ALL 9 BACKGROUND CHARACTERS — CRISP REAL-TIME SPEEDS + `.vrma` FULL-BODY ACTING ----------------
    # 1) BELLE (B1 brisk 1.22 m/s lobby walk -> crisp `Surprised.vrma` -> belly laugh; B8 open sunlit left atrium!)
    B1_BELLE_STOP_T = min(B1_ANKLE_WOB_T - 0.8, 10.6)
    B1_BELLE_START_T = max(0.0, B1_BELLE_STOP_T - 5.0)
    BELLE_B1_START_X, BELLE_B1_X, BELLE_B1_Y = 3.70, -2.42, 1.50

    def belle_eval(t: float) -> dict:
        if t < B1_BELLE_STOP_T:
            u = clamp((t - B1_BELLE_START_T) / max(0.1, B1_BELLE_STOP_T - B1_BELLE_START_T), 0.0, 1.0)
            u_pos = smoothstep(0.0, 1.0, u) * 0.16 + u * 0.84
            rx = lerp(BELLE_B1_START_X, BELLE_B1_X, u_pos)
            p_walk = belle_c["walk"].sample(abs(rx - BELLE_B1_START_X) / WALK_CASUAL_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
            p_st = belle_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            w_stop = smoothstep(B1_BELLE_STOP_T - 0.65, B1_BELLE_STOP_T, t)
            pose = blend_poses(p_walk, p_st, w_stop)
            ht_stop = _hu_tao_b1_world_target(B1_BELLE_STOP_T)
            stop_yaw = clamp(math.degrees(math.atan2(float(ht_stop.x) - BELLE_B1_X, -(float(ht_stop.y) - BELLE_B1_Y))), -44.0, 48.0)
            yaw = lerp(-90.0, stop_yaw, smoothstep(B1_BELLE_STOP_T - 0.85, B1_BELLE_STOP_T, t))
            return {"root_x": rx, "root_y": BELLE_B1_Y, "root_z": 0.0, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.70}
        elif t < T_B2:
            dt_st = max(0.0, t - B1_BELLE_STOP_T)
            w_in = smoothstep(0.0, 0.25, dt_st)
            p_rel = belle_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            p_surp = belle_c["surp"].sample(max(0.0, t - B1_WIPEOUT_T + 0.10) * 1.08, loop_mode="clamp")
            p_amus = belle_c["amusement_u"].sample(max(0.0, t - B1_APRON_EXIT_T) * 1.08, loop_mode="loop", loop_fade_sec=0.35)
            w_surp = smoothstep(B1_WIPEOUT_T - 0.12, B1_WIPEOUT_T + 0.16, t) * (1.0 - smoothstep(B1_APRON_EXIT_T - 0.10, B1_APRON_EXIT_T + 0.30, t))
            pose = blend_poses(p_rel, p_surp, w_surp * 0.85)
            w_laugh = smoothstep(B1_APRON_EXIT_T - 0.05, B1_SLIDE_END_T - 0.05, t)
            pose = layer_upper_body(pose, p_amus, belle, weight=w_laugh * 0.85)
            ht_tgt = _hu_tao_b1_world_target(t)
            yaw = clamp(math.degrees(math.atan2(float(ht_tgt.x) - BELLE_B1_X, -(float(ht_tgt.y) - BELLE_B1_Y))), -50.0, 48.0)
            laugh_bob = math.sin(t * 14.5) * 5.5 * w_laugh
            apply_additive_arm_rotations(
                pose, belle,
                {
                    "上半身": (12.0 * w_laugh + laugh_bob * 0.55, 0.0, 0.0),
                    "左ひざ": (6.0 * w_laugh + abs(laugh_bob) * 0.5, 0.0, 0.0),
                    "右ひざ": (6.0 * w_laugh + abs(laugh_bob) * 0.5, 0.0, 0.0),
                    "左腕": (-22.0 * w_laugh, -18.0 * w_laugh, -22.0 * w_laugh),
                    "左ひじ": (-48.0 * w_laugh, 0.0, 0.0),
                },
                weight=1.0,
            )
            aim_character_look_and_point(pose, belle, Vector((BELLE_B1_X, BELLE_B1_Y, 0.0)), yaw, ht_tgt, look_weight=w_in, point_side="R", point_weight=w_laugh)
            return {"root_x": BELLE_B1_X, "root_y": BELLE_B1_Y, "root_z": 0.0, "yaw_deg": yaw, "pose": pose, "hand_pose": "point_right" if w_laugh > 0.35 else "open_expressive", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.90}
        elif t < T_B8:
            dt = max(0.0, t - t_b2)
            t_p0, t_p1 = 2.8, 7.6
            if dt < t_p0:
                u = dt / t_p0
                rx = lerp(-2.70, 0.55, smoothstep(0.0, 1.0, u) * 0.16 + u * 0.84)
                dist_w, w_pause = rx - (-2.70), smoothstep(t_p0 - 0.55, t_p0, dt)
            elif dt < t_p1:
                rx, dist_w, w_pause = 0.55, 0.55 - (-2.70), 1.0
            else:
                u = clamp((dt - t_p1) / 3.4, 0.0, 1.0)
                rx = lerp(0.55, 4.65, smoothstep(0.0, 0.18, u) * 0.12 + u * 0.88)
                dist_w, w_pause = rx - (-2.70), 1.0 - smoothstep(t_p1, t_p1 + 0.55, dt)
            p_walk = belle_c["walk"].sample(dist_w / WALK_CASUAL_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
            p_look = belle_c["look"].sample(dt * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            pose = blend_poses(p_walk, p_look, w_pause)
            yaw = lerp(90.0, 22.0, w_pause)
            if w_pause > 0.02:
                ht2_x, ht2_z, _, _ = rigid_step_world_xz(STEP_RIGID_B23, t)
                aim_character_look_and_point(pose, belle, Vector((rx, 1.85, 0.0)), yaw, Vector((ht2_x, 0.0, ht2_z + 1.10)), look_weight=w_pause)
            return {"root_x": rx, "root_y": 1.85, "root_z": 0.0, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.90}
        else:
            # Beat 8: Open sunlit left atrium floor (NEVER hidden behind/underneath the escalator belly!)
            dt = max(0.0, t - t_b8)
            t_meet = 2.6
            u = clamp(dt / t_meet, 0.0, 1.0)
            rx = lerp(-5.00, -2.05, smoothstep(0.0, 1.0, u) * 0.18 + u * 0.82)
            p_walk = belle_c["walk"].sample(abs(rx - (-5.00)) / WALK_CASUAL_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
            p_wave = belle_c["hello"].sample(max(0.0, dt - t_meet + 0.4) * 1.06, loop_mode="loop", loop_fade_sec=0.45)
            w_stop = smoothstep(t_meet - 0.60, t_meet, dt)
            pose = blend_poses(p_walk, p_wave, w_stop)
            return {"root_x": rx, "root_y": 1.75, "root_z": 0.0, "yaw_deg": lerp(90.0, 24.0, w_stop), "pose": pose, "hand_pose": "open_expressive" if w_stop > 0.5 else "relaxed", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.90}

    if belle_ranges:
        bake_composed_character(belle, fps, duration, belle_eval, "Belle", scene_cut_secs=hard_cuts, frame_ranges=belle_ranges, fluid_pass=True, living_motion=True)
    for sec, expr, st in [(0.0, "playful_grin", True), (B1_BELLE_STOP_T, "curious", False), (B1_WIPEOUT_T - 0.10, "gasp_shock", False), (B1_APRON_EXIT_T + 0.10, "mock_laugh", False), (t_b2, "playful_grin", True), (t_b2 + 5.2, "smug_amused", False), (t_b8, "playful_grin", True), (t_b8 + 3.4, "laugh_joy", False)]:
        belle.set_expression(expr, _f(sec, fps), fade_frames=4, stepped=st)
    belle.add_auto_blinks(1, _f(duration, fps), interval_frames=max(24, int(3.4 * fps)))
    _set_root_visible_keyframe(belle, True, 1)
    _set_root_visible_keyframe(belle, False, F_B3)
    _set_root_visible_keyframe(belle, True, F_B8)

    # 2) FURINA (Crisp real-time jaunty walk + snappy `Surprised` -> mock laugh!)
    T_FUR_STOP = min(T_B3_STEP_OFF - 1.6, t_b3 + 7.2)
    T_FUR_START = max(t_b3, T_FUR_STOP - 2.4)
    FUR_B3_X, FUR_B3_Y = spec.X_COMB + 2.45, 1.18

    def _hu_tao_b3_world_target(t: float) -> Vector:
        if t < T_B3_STEP_OFF:
            ht3_x, ht3_z, _, _ = rigid_step_world_xz(STEP_RIGID_B23, t)
            return Vector((ht3_x - 0.060, 0.0, ht3_z + 1.15))
        elif t < T_B3_TRIP_START:
            u3 = clamp((t - T_B3_STEP_OFF) / max(0.1, T_B3_TRIP_START - T_B3_STEP_OFF), 0.0, 1.0)
            return Vector((lerp(b23_off_x - 0.060, spec.X_COMB - 0.06, u3), 0.0, spec.H_FLOOR + 1.05))
        elif t < T_B3_IMPACT:
            u3 = clamp((t - T_B3_TRIP_START) / max(0.1, T_B3_IMPACT - T_B3_TRIP_START), 0.0, 1.0)
            return Vector((lerp(spec.X_COMB - 0.06, spec.X_COMB + 0.96, u3), 0.0, spec.H_FLOOR + lerp(0.95, 0.28, u3)))
        dt_i = t - T_B3_IMPACT
        dt_s = min(dt_i, 1.18 / (0.20 * GRAVITY))
        ht3_x = (spec.X_COMB + 0.96) + 1.18 * dt_s - 0.5 * (0.20 * GRAVITY) * dt_s * dt_s
        return Vector((ht3_x + 0.24, 0.0, spec.H_FLOOR + 0.22))

    def furina_eval(t: float) -> dict:
        if t < T_B3:
            return {"root_x": spec.X_COMB + 5.2, "root_y": FUR_B3_Y, "root_z": spec.H_FLOOR, "yaw_deg": -90.0, "pose": fur_c["relax"].sample(0.0, loop_mode="clamp"), "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn}
        elif t < T_FUR_STOP:
            u = clamp((t - T_FUR_START) / max(0.1, T_FUR_STOP - T_FUR_START), 0.0, 1.0)
            u_pos = smoothstep(0.0, 1.0, u) * 0.16 + u * 0.84
            rx = lerp(spec.X_COMB + 4.55, FUR_B3_X, u_pos)
            p_walk = fur_c["walk"].sample(abs(rx - (spec.X_COMB + 4.55)) / WALK_JAUNTY_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
            p_st = fur_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            w_stop = smoothstep(T_FUR_STOP - 0.60, T_FUR_STOP, t)
            pose = blend_poses(p_walk, p_st, w_stop)
            ht_stop = _hu_tao_b3_world_target(T_FUR_STOP)
            stop_yaw = clamp(math.degrees(math.atan2(float(ht_stop.x) - FUR_B3_X, -(float(ht_stop.y) - FUR_B3_Y))), -64.0, -28.0)
            yaw = lerp(-90.0, stop_yaw, smoothstep(T_FUR_STOP - 0.70, T_FUR_STOP, t))
            return {"root_x": rx, "root_y": FUR_B3_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.80}
        elif t < T_B4:
            dt_st = max(0.0, t - T_FUR_STOP)
            w_in = smoothstep(0.0, 0.25, dt_st)
            p_rel = fur_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            p_surp = fur_c["surp"].sample(max(0.0, t - T_B3_TRIP_START + 0.08) * 1.08, loop_mode="clamp")
            p_amus = fur_c["amusement_u"].sample(max(0.0, t - T_B3_IMPACT - 0.30) * 1.08, loop_mode="loop", loop_fade_sec=0.35)
            w_shk = smoothstep(T_B3_TRIP_START - 0.10, T_B3_TRIP_START + 0.18, t) * (1.0 - smoothstep(T_B3_IMPACT + 0.22, T_B3_IMPACT + 0.65, t))
            w_laugh = smoothstep(T_B3_IMPACT + 0.28, T_B3_IMPACT + 0.72, t)
            pose = blend_poses(p_rel, p_surp, w_shk * 0.85)
            pose = layer_upper_body(pose, p_amus, furina, weight=w_laugh * 0.86)
            ht3_tgt = _hu_tao_b3_world_target(t)
            yaw_aim = clamp(math.degrees(math.atan2(float(ht3_tgt.x) - FUR_B3_X, -(float(ht3_tgt.y) - FUR_B3_Y))), -64.0, -28.0)
            laugh_bob = math.sin(t * 14.0) * 5.5 * w_laugh
            apply_additive_arm_rotations(
                pose, furina,
                {
                    "上半身": (10.0 * w_laugh + laugh_bob * 0.55, 0.0, 0.0),
                    "左ひざ": (5.0 * w_laugh + abs(laugh_bob) * 0.45, 0.0, 0.0),
                    "右ひざ": (5.0 * w_laugh + abs(laugh_bob) * 0.45, 0.0, 0.0),
                    "左腕": (-16.0 * w_laugh, -18.0 * w_laugh, -20.0 * w_laugh),
                    "左ひじ": (-48.0 * w_laugh, 0.0, 0.0),
                },
                weight=1.0,
            )
            aim_character_look_and_point(pose, furina, Vector((FUR_B3_X, FUR_B3_Y, spec.H_FLOOR)), yaw_aim, ht3_tgt + Vector((0.0, 0.0, 0.22)), look_weight=w_in)
            aim_character_look_and_point(pose, furina, Vector((FUR_B3_X, FUR_B3_Y, spec.H_FLOOR)), yaw_aim, ht3_tgt, look_weight=0.0, point_side="R", point_weight=w_laugh)
            return {"root_x": FUR_B3_X, "root_y": FUR_B3_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw_aim, "pose": pose, "hand_pose": "point_right" if w_laugh > 0.35 else "open_expressive", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.90}
        elif t < t_b4 + 9.5:
            dt = max(0.0, t - t_b4)
            rx = (spec.X_COMB + 0.55) + dt * 1.02
            pose = fur_c["walk"].sample((rx - (spec.X_COMB + 0.55)) / WALK_JAUNTY_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
            apply_additive_arm_rotations(pose, furina, {"頭": (8.0, 0.0, 26.0)}, weight=0.80)
            return {"root_x": rx, "root_y": 1.35, "root_z": spec.H_FLOOR, "yaw_deg": 90.0, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.70}
        elif t < T_B8:
            return {"root_x": spec.X_COMB + 4.30, "root_y": 0.45, "root_z": spec.H_FLOOR, "yaw_deg": -90.0, "pose": fur_c["relax"].sample(0.0, loop_mode="clamp"), "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn}
        elif t < t_b8 + 2.8:
            u = (t - t_b8) / 2.8
            u_pos = smoothstep(0.0, 1.0, u) * 0.16 + u * 0.84
            rx = lerp(spec.X_COMB + 4.35, spec.X_COMB + 1.62, u_pos)
            p_walk = fur_c["walk"].sample(abs(rx - (spec.X_COMB + 4.35)) / WALK_JAUNTY_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
            p_clap = fur_c["clap"].sample(max(0.0, t - t_b8 - 2.0) * 1.08, loop_mode="loop", loop_fade_sec=0.40)
            w_stop = smoothstep(t_b8 + 2.1, t_b8 + 2.8, t)
            pose = blend_poses(p_walk, p_clap, w_stop)
            yaw = lerp(-90.0, -14.0, smoothstep(t_b8 + 2.0, t_b8 + 2.8, t))
            return {"root_x": rx, "root_y": 0.42, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "open_expressive" if w_stop > 0.5 else "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.90}
        else:
            dt = t - (t_b8 + 2.8)
            pose = fur_c["clap"].sample(0.8 + dt * 1.08, loop_mode="loop", loop_fade_sec=0.40)
            return {"root_x": spec.X_COMB + 1.62, "root_y": 0.42, "root_z": spec.H_FLOOR, "yaw_deg": -14.0, "pose": pose, "hand_pose": "open_expressive", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 1.0}

    if fur_ranges:
        bake_composed_character(furina, fps, duration, furina_eval, "Furina", scene_cut_secs=hard_cuts, frame_ranges=fur_ranges, fluid_pass=True, living_motion=True)
    for sec, expr, st in [(t_b3, "curious", True), (T_B3_TRIP_START - 0.05, "gasp_shock", False), (T_B3_IMPACT + 0.55, "mock_laugh", False), (t_b4, "playful_grin", True), (t_b8, "playful_grin", True), (t_b8 + 4.6, "laugh_joy", False)]:
        furina.set_expression(expr, _f(sec, fps), fade_frames=4, stepped=st)
    furina.add_auto_blinks(F_B3, _f(duration, fps), interval_frames=max(24, int(3.7 * fps)))
    _set_root_visible_keyframe(furina, False, 1)
    _set_root_visible_keyframe(furina, True, F_B3)
    _set_root_visible_keyframe(furina, False, _f(t_b4 + 9.5, fps))
    _set_root_visible_keyframe(furina, True, F_B8)

    # 3) YOIMIYA (Brisk 1.12 m/s B4 stroll; B8 greets Belle in open sunlit left lobby — NEVER under escalator!)
    def yoimiya_eval(t: float) -> dict:
        if t < T_B8:
            dt = max(0.0, t - t_b4)
            rx = -5.20 + dt * 1.12
            p_walk = yoi_c["walk"].sample((rx - (-5.20)) / WALK_JAUNTY_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
            apply_additive_arm_rotations(p_walk, yoimiya, {"頭": (-10.0, 0.0, -24.0)}, weight=0.85)
            return {"root_x": rx, "root_y": 1.45, "root_z": 0.0, "yaw_deg": 90.0, "pose": p_walk, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.70}
        dt = max(0.0, t - t_b8)
        t_meet = 2.6
        u = clamp(dt / t_meet, 0.0, 1.0)
        rx = lerp(1.60, -1.15, smoothstep(0.0, 1.0, u) * 0.18 + u * 0.82)
        p_walk = yoi_c["walk"].sample(abs(rx - 1.60) / WALK_JAUNTY_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
        p_bye = yoi_c["bye"].sample(max(0.0, dt - t_meet + 0.4) * 1.08, loop_mode="loop", loop_fade_sec=0.45)
        w_stop = smoothstep(t_meet - 0.60, t_meet, dt)
        pose = blend_poses(p_walk, p_bye, w_stop)
        return {"root_x": rx, "root_y": 1.75, "root_z": 0.0, "yaw_deg": lerp(-90.0, -24.0, w_stop), "pose": pose, "hand_pose": "open_expressive" if w_stop > 0.5 else "relaxed", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.95}

    if yoi_ranges:
        bake_composed_character(yoimiya, fps, duration, yoimiya_eval, "Yoimiya", scene_cut_secs=hard_cuts, frame_ranges=yoi_ranges, fluid_pass=True, living_motion=True)
    for sec, expr, st in [(t_b4, "playful_grin", True), (t_b4 + 4.0, "laugh_joy", False), (t_b8, "playful_grin", True), (t_b8 + 3.2, "laugh_joy", False)]:
        yoimiya.set_expression(expr, _f(sec, fps), fade_frames=5, stepped=st)
    yoimiya.add_auto_blinks(F_B4, _f(duration, fps), interval_frames=max(24, int(2.8 * fps)))
    _set_root_visible_keyframe(yoimiya, False, 1)
    _set_root_visible_keyframe(yoimiya, True, F_B4)
    _set_root_visible_keyframe(yoimiya, False, _f(t_b5a - 0.5, fps))
    _set_root_visible_keyframe(yoimiya, True, F_B8)

    # 4) BURNICE (Crisp B1 walk & clap; B7A positioned RIGHT IN FRAME behind Hu Tao cracking up at her toe hop & sit!)
    BURN_B1_STOP_T = min(B1_ANKLE_WOB_T + 0.2, 11.4)
    BURN_B1_START_T = max(0.0, BURN_B1_STOP_T - 4.0)
    BURN_B1_X, BURN_B1_Y = -0.55, 1.92
    BURN_B7_X, BURN_B7_Y = spec.X_COMB + 2.02, 1.65

    def burnice_eval(t: float) -> dict:
        if t < T_B2:
            if t < BURN_B1_STOP_T:
                u = clamp((t - BURN_B1_START_T) / max(0.1, BURN_B1_STOP_T - BURN_B1_START_T), 0.0, 1.0)
                rx = lerp(3.60, BURN_B1_X, smoothstep(0.0, 1.0, u) * 0.16 + u * 0.84)
                p_walk = burnice_c["walk"].sample(abs(rx - 3.60) / WALK_JAUNTY_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
                p_st = burnice_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                w_stop = smoothstep(BURN_B1_STOP_T - 0.60, BURN_B1_STOP_T, t)
                pose = blend_poses(p_walk, p_st, w_stop)
                ht_s = _hu_tao_b1_world_target(BURN_B1_STOP_T)
                stop_yaw = clamp(math.degrees(math.atan2(float(ht_s.x) - BURN_B1_X, -(float(ht_s.y) - BURN_B1_Y))), -52.0, 48.0)
                yaw = lerp(-90.0, stop_yaw, smoothstep(BURN_B1_STOP_T - 0.75, BURN_B1_STOP_T, t))
                return {"root_x": rx, "root_y": BURN_B1_Y, "root_z": 0.0, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.80}
            dt_st = max(0.0, t - BURN_B1_STOP_T)
            w_in = smoothstep(0.0, 0.25, dt_st)
            p_rel = burnice_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            p_surp = burnice_c["surp"].sample(max(0.0, t - B1_WIPEOUT_T) * 1.08, loop_mode="clamp")
            p_clap = burnice_c["clap"].sample(max(0.0, t - B1_APRON_EXIT_T) * 1.10, loop_mode="loop", loop_fade_sec=0.35)
            w_surp = smoothstep(B1_WIPEOUT_T - 0.10, B1_WIPEOUT_T + 0.18, t) * (1.0 - smoothstep(B1_APRON_EXIT_T - 0.10, B1_APRON_EXIT_T + 0.30, t))
            w_glee = smoothstep(B1_APRON_EXIT_T - 0.05, B1_APRON_EXIT_T + 0.32, t)
            pose = blend_poses(p_rel, p_surp, w_surp * 0.88)
            pose = blend_poses(pose, p_clap, w_glee * 0.88)
            ht_t = _hu_tao_b1_world_target(t)
            yaw = clamp(math.degrees(math.atan2(float(ht_t.x) - BURN_B1_X, -(float(ht_t.y) - BURN_B1_Y))), -54.0, 48.0)
            aim_character_look_and_point(pose, burnice, Vector((BURN_B1_X, BURN_B1_Y, 0.0)), yaw, ht_t, look_weight=w_in)
            return {"root_x": BURN_B1_X, "root_y": BURN_B1_Y, "root_z": 0.0, "yaw_deg": yaw, "pose": pose, "hand_pose": "open_expressive", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.95}
        elif t < T_B8:
            # Animated chat with Amber -> whips around (`Surprised.vrma`) then cracks up pointing at Hu Tao's hop & collapse!
            p_rel = burnice_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            p_chat = burnice_c["approval_u"].sample(t * 1.02, loop_mode="loop", loop_fade_sec=0.40)
            p_surp = burnice_c["surp"].sample(max(0.0, t - T_TOE_PINCH) * 1.08, loop_mode="clamp")
            p_amus = burnice_c["amusement_u"].sample(max(0.0, t - T_HOP_LAND) * 1.10, loop_mode="loop", loop_fade_sec=0.35)
            w_sh = smoothstep(T_TOE_PINCH - 0.08, T_TOE_PINCH + 0.16, t) * (1.0 - smoothstep(t_b7b - 0.25, t_b7b + 0.35, t))
            w_lgh = smoothstep(T_HOP_LAND + 0.10, T_HOP_LAND + 0.45, t) * (1.0 - smoothstep(t_b7b - 0.25, t_b7b + 0.35, t))
            pose = layer_upper_body(p_rel, p_chat, burnice, weight=0.70 * (1.0 - w_sh))
            pose = blend_poses(pose, p_surp, w_sh * (1.0 - w_lgh) * 0.85)
            pose = layer_upper_body(pose, p_amus, burnice, weight=w_lgh * 0.88)
            yaw = lerp(74.0, -34.0, w_sh)
            if w_sh > 0.01:
                tgt_z = spec.H_FLOOR + (0.45 if t >= T_HOP_COLLAPSE else 0.92)
                aim_character_look_and_point(
                    pose, burnice, Vector((BURN_B7_X, BURN_B7_Y, spec.H_FLOOR)), yaw,
                    Vector((BF_HOP_BASE_X, 0.0, tgt_z)),
                    look_weight=w_sh, point_side="R", point_weight=w_lgh * 0.85,
                )
            return {"root_x": BURN_B7_X, "root_y": BURN_B7_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "point_right" if w_lgh > 0.35 else "open_expressive", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.95}
        dt = max(0.0, t - t_b8)
        pose = burnice_c["clap"].sample(dt * 1.10, loop_mode="loop", loop_fade_sec=0.40)
        return {"root_x": spec.X_COMB + 2.85, "root_y": 1.98, "root_z": spec.H_FLOOR, "yaw_deg": -24.0, "pose": pose, "hand_pose": "open_expressive", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 1.0}

    if burnice_ranges:
        bake_composed_character(burnice, fps, duration, burnice_eval, "Burnice", scene_cut_secs=hard_cuts, frame_ranges=burnice_ranges, fluid_pass=True, living_motion=True)
    for sec, expr, st in [(0.0, "playful_grin", True), (B1_WIPEOUT_T, "gasp_shock", False), (B1_APRON_EXIT_T + 0.20, "laugh_joy", False), (t_b7a, "playful_grin", True), (T_TOE_PINCH, "gasp_shock", False), (T_HOP_LAND + 0.3, "mock_laugh", False), (t_b7b, "playful_grin", True), (t_b8, "laugh_joy", True)]:
        burnice.set_expression(expr, _f(sec, fps), fade_frames=4, stepped=st)
    burnice.add_auto_blinks(1, _f(duration, fps), interval_frames=max(24, int(2.7 * fps)))
    _set_root_visible_keyframe(burnice, True, 1)
    _set_root_visible_keyframe(burnice, False, F_B2)
    _set_root_visible_keyframe(burnice, True, F_B7A)

    # 5) AMBER (Crisp B1 balcony stride; B7A visible right next to Burnice wincing in sympathy!)
    AMB_B1_STOP_T = min(B1_ANKLE_WOB_T - 0.4, 10.8)
    AMB_B1_START_T = max(0.0, AMB_B1_STOP_T - 3.6)
    AMB_B1_X, AMB_B1_Y = -1.35, 3.98
    AMB_B7_X, AMB_B7_Y = spec.X_COMB + 2.52, 1.82

    def amber_eval(t: float) -> dict:
        if t < T_B2:
            if t < AMB_B1_STOP_T:
                u = clamp((t - AMB_B1_START_T) / max(0.1, AMB_B1_STOP_T - AMB_B1_START_T), 0.0, 1.0)
                rx = lerp(-5.70, AMB_B1_X, smoothstep(0.0, 1.0, u) * 0.16 + u * 0.84)
                p_walk = amber_c["walk"].sample(abs(rx - (-5.70)) / WALK_CASUAL_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
                p_st = amber_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                w_stop = smoothstep(AMB_B1_STOP_T - 0.60, AMB_B1_STOP_T, t)
                pose = blend_poses(p_walk, p_st, w_stop)
                yaw = lerp(90.0, 0.0, smoothstep(AMB_B1_STOP_T - 0.70, AMB_B1_STOP_T, t))
                return {"root_x": rx, "root_y": AMB_B1_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.80}
            dt_st = max(0.0, t - AMB_B1_STOP_T)
            w_in = smoothstep(0.0, 0.25, dt_st)
            p_rel = amber_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            p_surp = amber_c["surp"].sample(max(0.0, t - B1_WIPEOUT_T) * 1.06, loop_mode="clamp")
            p_disg = amber_c["disgust_u"].sample(max(0.0, t - B1_APRON_EXIT_T) * 1.04, loop_mode="loop", loop_fade_sec=0.40)
            w_shk = smoothstep(B1_WIPEOUT_T - 0.10, B1_WIPEOUT_T + 0.20, t) * (1.0 - smoothstep(B1_APRON_EXIT_T - 0.10, B1_APRON_EXIT_T + 0.30, t))
            w_cr = smoothstep(B1_APRON_EXIT_T - 0.05, B1_APRON_EXIT_T + 0.35, t)
            pose = blend_poses(p_rel, p_surp, w_shk * 0.85)
            pose = layer_upper_body(pose, p_disg, amber, weight=w_cr * 0.84)
            apply_additive_arm_rotations(pose, amber, {"左ひざ": (7.0 * w_cr, 0.0, 0.0), "右ひざ": (7.0 * w_cr, 0.0, 0.0), "左肩": (0.0, 10.0 * w_cr, 0.0), "右肩": (0.0, -10.0 * w_cr, 0.0)}, weight=1.0)
            ht_t = _hu_tao_b1_world_target(t)
            yaw = clamp(math.degrees(math.atan2(float(ht_t.x) - AMB_B1_X, -(float(ht_t.y) - AMB_B1_Y))), -42.0, 42.0) * w_in
            aim_character_look_and_point(pose, amber, Vector((AMB_B1_X, AMB_B1_Y, spec.H_FLOOR)), yaw, ht_t, look_weight=w_in)
            return {"root_x": AMB_B1_X, "root_y": AMB_B1_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "open_expressive", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.90}
        elif t < T_B8:
            p_rel = amber_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            p_chat = amber_c["pride_u"].sample(t * 1.02, loop_mode="loop", loop_fade_sec=0.40)
            p_surp = amber_c["surp"].sample(max(0.0, t - T_TOE_PINCH) * 1.06, loop_mode="clamp")
            p_cringe = amber_c["disgust_u"].sample(max(0.0, t - T_TOE_FREEZE_END) * 1.06, loop_mode="loop", loop_fade_sec=0.40)
            p_ok = amber_c["relief_u"].sample(max(0.0, t - t_b7b) * 1.02, loop_mode="loop", loop_fade_sec=0.40)
            w_sh = smoothstep(T_TOE_PINCH - 0.08, T_TOE_PINCH + 0.18, t) * (1.0 - smoothstep(t_b7b - 0.25, t_b7b + 0.35, t))
            p_base = blend_poses(p_chat, p_ok, smoothstep(t_b7b, t_b7b + 0.6, t))
            pose = layer_upper_body(p_rel, p_base, amber, weight=0.72 * (1.0 - w_sh))
            pose = blend_poses(pose, p_surp, w_sh * (1.0 - smoothstep(T_HOP_LAND, T_HOP_LAND + 0.35, t)) * 0.78)
            pose = layer_upper_body(pose, p_cringe, amber, weight=w_sh * smoothstep(T_TOE_FREEZE_END, T_HOP_LAND + 0.20, t) * 0.86)
            yaw = lerp(-108.0, -44.0, w_sh)
            if w_sh > 0.01:
                tgt_z = spec.H_FLOOR + (0.45 if t >= T_HOP_COLLAPSE else 0.92)
                aim_character_look_and_point(pose, amber, Vector((AMB_B7_X, AMB_B7_Y, spec.H_FLOOR)), yaw, Vector((BF_HOP_BASE_X, 0.0, tgt_z)), look_weight=w_sh)
            return {"root_x": AMB_B7_X, "root_y": AMB_B7_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "open_expressive", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.90}
        pose = amber_c["bye"].sample(max(0.0, t - t_b8) * 1.06, loop_mode="loop", loop_fade_sec=0.45)
        return {"root_x": spec.X_COMB + 3.48, "root_y": 2.12, "root_z": spec.H_FLOOR, "yaw_deg": -38.0, "pose": pose, "hand_pose": "open_expressive", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 1.0}

    if amber_ranges:
        bake_composed_character(amber, fps, duration, amber_eval, "Amber", scene_cut_secs=hard_cuts, frame_ranges=amber_ranges, fluid_pass=True, living_motion=True)
    for sec, expr, st in [(0.0, "playful_grin", True), (B1_WIPEOUT_T, "shock", False), (B1_APRON_EXIT_T, "agony_wince", False), (t_b7a, "playful_grin", True), (T_TOE_PINCH, "agony_wince", False), (t_b7b, "playful_grin", True), (t_b8, "laugh_joy", True)]:
        amber.set_expression(expr, _f(sec, fps), fade_frames=4, stepped=st)
    amber.add_auto_blinks(1, _f(duration, fps), interval_frames=max(24, int(3.9 * fps)))
    _set_root_visible_keyframe(amber, True, 1)
    _set_root_visible_keyframe(amber, False, F_B2)
    _set_root_visible_keyframe(amber, True, F_B7A)

    # 6) ELLEN (Native `Sleepy.vrma` + brisk real-time walks!)
    def ellen_eval(t: float) -> dict:
        if t < T_B3:
            dt = max(0.0, t - t_b2)
            t_p0, t_p1 = 2.8, 8.2
            if dt < t_p0:
                u = dt / t_p0
                rx = lerp(3.00, -0.35, smoothstep(0.0, 1.0, u) * 0.16 + u * 0.84)
                dist_w, w_pause = abs(rx - 3.00), smoothstep(t_p0 - 0.55, t_p0, dt)
            elif dt < t_p1:
                rx, dist_w, w_pause = -0.35, abs(-0.35 - 3.00), 1.0
            else:
                u = clamp((dt - t_p1) / 2.8, 0.0, 1.0)
                rx = lerp(-0.35, -3.70, smoothstep(0.0, 0.18, u) * 0.12 + u * 0.88)
                dist_w, w_pause = abs(rx - 3.00), 1.0 - smoothstep(t_p1, t_p1 + 0.55, dt)
            p_walk = ellen_c["walk"].sample(dist_w / WALK_CASUAL_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
            p_slp = ellen_c["sleepy"].sample(max(0.0, dt - t_p0 + 0.4) * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            pose = blend_poses(p_walk, p_slp, w_pause)
            yaw = lerp(-90.0, -14.0, w_pause)
            if w_pause > 0.02:
                ht2_x, ht2_z, _, _ = rigid_step_world_xz(STEP_RIGID_B23, t)
                aim_character_look_and_point(pose, ellen, Vector((rx, 4.02, spec.H_FLOOR)), yaw, Vector((ht2_x, 0.0, ht2_z + 1.10)), look_weight=w_pause)
            return {"root_x": rx, "root_y": 4.02, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.95}
        dt = max(0.0, t - t_b8)
        t_st = 3.2
        u = clamp(dt / t_st, 0.0, 1.0)
        rx = lerp(-3.40, 0.45, smoothstep(0.0, 1.0, u) * 0.18 + u * 0.82)
        p_walk = ellen_c["walk"].sample(abs(rx - (-3.40)) / WALK_CASUAL_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
        p_rel = ellen_c["relax"].sample(dt * 1.04, loop_mode="loop", loop_fade_sec=0.45)
        w_stop = smoothstep(t_st - 0.60, t_st, dt)
        pose = blend_poses(p_walk, p_rel, w_stop)
        yaw = lerp(90.0, 8.0, w_stop)
        return {"root_x": rx, "root_y": 4.12, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.95}

    if ellen_ranges:
        bake_composed_character(ellen, fps, duration, ellen_eval, "Ellen", scene_cut_secs=hard_cuts, frame_ranges=ellen_ranges, fluid_pass=True, living_motion=True)
    for sec, expr, st in [(t_b2, "deadpan", True), (t_b2 + 5.2, "curious", False), (t_b2 + 7.4, "deadpan", False), (t_b8, "playful_grin", True)]:
        ellen.set_expression(expr, _f(sec, fps), fade_frames=6, stepped=st)
    ellen.add_auto_blinks(F_B2, _f(duration, fps), interval_frames=max(24, int(4.2 * fps)))
    _set_root_visible_keyframe(ellen, False, 1)
    _set_root_visible_keyframe(ellen, True, F_B2)
    _set_root_visible_keyframe(ellen, False, F_B3)
    _set_root_visible_keyframe(ellen, True, F_B8)

    # 7) MARCH 7TH (Natural calm `LookAround` wait + crisp `Surprised.vrma` recoil in B3 + `greeting.vrma` in B8!)
    MAR_B3_STOP_T = min(T_B3_STEP_OFF - 1.2, t_b3 + 7.4)
    MAR_B3_START_T = max(t_b3, MAR_B3_STOP_T - 4.0)
    MAR_B3_X, MAR_B3_Y = spec.X_COMB + 0.88, 1.85

    def march_eval(t: float) -> dict:
        if t < T_B4:
            if t < MAR_B3_STOP_T:
                u = clamp((t - MAR_B3_START_T) / max(0.1, MAR_B3_STOP_T - MAR_B3_START_T), 0.0, 1.0)
                rx = lerp(spec.X_COMB + 5.10, MAR_B3_X, smoothstep(0.0, 1.0, u) * 0.16 + u * 0.84)
                p_walk = march_c["walk"].sample(abs(rx - (spec.X_COMB + 5.10)) / WALK_JAUNTY_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
                p_st = march_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
                w_stop = smoothstep(MAR_B3_STOP_T - 0.60, MAR_B3_STOP_T, t)
                pose = blend_poses(p_walk, p_st, w_stop)
                ht_s = _hu_tao_b3_world_target(MAR_B3_STOP_T)
                stop_yaw = clamp(math.degrees(math.atan2(float(ht_s.x) - MAR_B3_X, -(float(ht_s.y) - MAR_B3_Y))), -42.0, 46.0)
                yaw = lerp(-90.0, stop_yaw, smoothstep(MAR_B3_STOP_T - 0.70, MAR_B3_STOP_T, t))
                return {"root_x": rx, "root_y": MAR_B3_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.85}
            dt_st = max(0.0, t - MAR_B3_STOP_T)
            w_in = smoothstep(0.0, 0.25, dt_st)
            p_rel = march_c["relax"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            p_surp = march_c["surp"].sample(max(0.0, t - T_B3_TRIP_START + 0.06) * 1.08, loop_mode="clamp")
            p_exc = march_c["excitement_u"].sample(max(0.0, t - T_B3_IMPACT - 0.25) * 1.06, loop_mode="loop", loop_fade_sec=0.35)
            w_shk = smoothstep(T_B3_TRIP_START - 0.10, T_B3_TRIP_START + 0.18, t) * (1.0 - smoothstep(T_B3_IMPACT + 0.25, T_B3_IMPACT + 0.70, t))
            w_exc = smoothstep(T_B3_IMPACT + 0.30, T_B3_IMPACT + 0.75, t)
            pose = blend_poses(p_rel, p_surp, w_shk * 0.88)
            pose = layer_upper_body(pose, p_exc, march7, weight=w_exc * 0.86)
            ht_t = _hu_tao_b3_world_target(t)
            yaw = clamp(math.degrees(math.atan2(float(ht_t.x) - MAR_B3_X, -(float(ht_t.y) - MAR_B3_Y))), -42.0, 46.0)
            aim_character_look_and_point(pose, march7, Vector((MAR_B3_X, MAR_B3_Y, spec.H_FLOOR)), yaw, ht_t + Vector((0.0, 0.0, 0.20)), look_weight=w_in)
            return {"root_x": MAR_B3_X, "root_y": MAR_B3_Y, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "open_expressive", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.90}
        dt = max(0.0, t - t_b8)
        t_st = 2.8
        u = clamp(dt / t_st, 0.0, 1.0)
        rx = lerp(2.50, -0.45, smoothstep(0.0, 1.0, u) * 0.18 + u * 0.82)
        p_walk = march_c["walk"].sample(abs(rx - 2.50) / WALK_JAUNTY_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
        p_wave = march_c["bye"].sample(max(0.0, dt - t_st + 0.4) * 1.08, loop_mode="loop", loop_fade_sec=0.45)
        w_stop = smoothstep(t_st - 0.60, t_st, dt)
        pose = blend_poses(p_walk, p_wave, w_stop)
        yaw = lerp(-90.0, -8.0, w_stop)
        return {"root_x": rx, "root_y": 4.12, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "open_expressive" if w_stop > 0.5 else "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.95}

    if march_ranges:
        bake_composed_character(march7, fps, duration, march_eval, "March7th", scene_cut_secs=hard_cuts, frame_ranges=march_ranges, fluid_pass=True, living_motion=True)
    for sec, expr, st in [(t_b3, "curious", True), (T_B3_TRIP_START - 0.05, "shock_extreme", False), (T_B3_IMPACT + 0.60, "laugh_joy", False), (t_b8, "playful_grin", True), (t_b8 + 4.2, "wink_proud", False)]:
        march7.set_expression(expr, _f(sec, fps), fade_frames=4, stepped=st)
    march7.add_auto_blinks(F_B3, _f(duration, fps), interval_frames=max(24, int(3.0 * fps)))
    _set_root_visible_keyframe(march7, False, 1)
    _set_root_visible_keyframe(march7, True, F_B3)
    _set_root_visible_keyframe(march7, False, F_B4)
    _set_root_visible_keyframe(march7, True, F_B8)

    # 8) ANBY (Crisp 1.24 m/s balcony walk -> `Thinking.vrma` + brisk B8 stroll!)
    def anby_eval(t: float) -> dict:
        if t < T_B8:
            dt = max(0.0, t - t_b4)
            t_win = 3.2
            u = clamp(dt / t_win, 0.0, 1.0)
            rx = lerp(-3.60, 0.35, smoothstep(0.0, 1.0, u) * 0.16 + u * 0.84)
            p_walk = anby_c["walk"].sample(abs(rx - (-3.60)) / WALK_CASUAL_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
            p_th = anby_c["think"].sample(max(0.0, dt - t_win + 0.4) * 1.04, loop_mode="loop", loop_fade_sec=0.45)
            w_stop = smoothstep(t_win - 0.60, t_win, dt)
            pose = blend_poses(p_walk, p_th, w_stop)
            yaw = lerp(90.0, 165.0, smoothstep(t_win - 0.70, t_win, dt))
            return {"root_x": rx, "root_y": 4.30, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "living_weight": 0.90}
        dt = max(0.0, t - t_b8)
        rx = 6.20 - dt * 1.22
        pose = anby_c["walk"].sample(abs(rx - 6.20) / WALK_CASUAL_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
        return {"root_x": rx, "root_y": 1.58, "root_z": 0.0, "yaw_deg": -90.0, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.75}

    if anby_ranges:
        bake_composed_character(anby, fps, duration, anby_eval, "Anby", scene_cut_secs=hard_cuts, frame_ranges=anby_ranges, fluid_pass=True, living_motion=True)
    anby.set_expression("curious", F_B4, stepped=True)
    anby.set_expression("playful_grin", F_B8, stepped=True)
    anby.add_auto_blinks(F_B4, _f(duration, fps), interval_frames=max(24, int(3.8 * fps)))
    _set_root_visible_keyframe(anby, False, 1)
    _set_root_visible_keyframe(anby, True, F_B4)
    _set_root_visible_keyframe(anby, False, _f(t_b5a - 0.5, fps))
    _set_root_visible_keyframe(anby, True, F_B8)

    # 9) SILVER WOLF (Smooth forward-looping `sit_idle2` on MallBench — ZERO pingpong!)
    SW_BENCH_X, SW_BENCH_Y = -3.45, 2.28

    def sw_eval(t: float) -> dict:
        if t < T_B2:
            p_sit = sw_c["sit_bench"].sample(t * 1.04, loop_mode="loop", loop_fade_sec=0.50)
            w_watch = smoothstep(B1_SKID_T0 - 0.3, B1_WIPEOUT_T, t)
            w_dry = smoothstep(B1_APRON_EXIT_T - 0.1, B1_SLIDE_END_T + 0.2, t)
            p_dis = sw_c["disappointment_u"].sample(max(0.0, t - B1_APRON_EXIT_T) * 1.04, loop_mode="loop", loop_fade_sec=0.40)
            pose = layer_upper_body(p_sit, p_dis, silver_wolf, weight=0.68 * w_dry, include_spine=False, include_head=False, include_arms=True)
            if w_watch > 0.01:
                aim_character_look_and_point(pose, silver_wolf, Vector((SW_BENCH_X, SW_BENCH_Y, 0.0)), 0.0, _hu_tao_b1_world_target(t), look_weight=w_watch)
            return {"root_x": SW_BENCH_X, "root_y": SW_BENCH_Y, "root_z": 0.0, "yaw_deg": 0.0, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.90, "living_weight_shift": False}
        elif t < T_B8:
            dt = max(0.0, t - t_b4)
            rx = 6.80 - dt * 1.24
            pose = sw_c["walk"].sample(abs(rx - 6.80) / WALK_CASUAL_SPEED_MPS, loop_mode="loop", loop_fade_sec=0.20)
            apply_additive_arm_rotations(pose, silver_wolf, {"頭": (-6.0, 0.0, 22.0)}, weight=0.75)
            return {"root_x": rx, "root_y": 1.72, "root_z": 0.0, "yaw_deg": -90.0, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.75}
        dt = max(0.0, t - t_b8)
        p_sit = sw_c["sit_bench"].sample(3.0 + dt * 1.04, loop_mode="loop", loop_fade_sec=0.50)
        return {"root_x": SW_BENCH_X, "root_y": SW_BENCH_Y, "root_z": 0.0, "yaw_deg": 0.0, "pose": p_sit, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn, "living_weight": 0.90, "living_weight_shift": False}

    if sw_ranges:
        bake_composed_character(silver_wolf, fps, duration, sw_eval, "SilverWolf", scene_cut_secs=hard_cuts, frame_ranges=sw_ranges, fluid_pass=True, living_motion=True)
    for sec, expr, st in [(0.0, "deadpan", True), (B1_APRON_EXIT_T, "smug_amused", False), (t_b4, "smug_amused", True), (t_b8, "playful_grin", True)]:
        silver_wolf.set_expression(expr, _f(sec, fps), fade_frames=5, stepped=st)
    silver_wolf.add_auto_blinks(1, _f(duration, fps), interval_frames=max(24, int(4.1 * fps)))
    _set_root_visible_keyframe(silver_wolf, True, 1)
    _set_root_visible_keyframe(silver_wolf, False, F_B2)
    _set_root_visible_keyframe(silver_wolf, True, F_B4)
    _set_root_visible_keyframe(silver_wolf, False, _f(t_b5a - 0.5, fps))
    _set_root_visible_keyframe(silver_wolf, True, F_B8)

    # ---------------- 8. CINEMATOGRAPHY: CONTINUOUS PULLED-BACK DUAL-TRACK CRANE TOUR! ----------------
    cam, tgt = create_studio_camera(scene, "MainCamera", location=(-5.6, -4.3, 1.15), target=(-4.0, 0.0, 0.94), lens=32.0, use_dof=True, fstop=5.0)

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

    h5a_w = modern_step_world_xz(hero_idx, lerp(t_b5a, t_b5b, 0.40))
    h5c_w = modern_step_world_xz(hero_idx, lerp(t_b5c, t_b6a, 0.45))
    b2_0 = rigid_step_world_xz(STEP_RIGID_B23, t_b2)
    b2_mid = rigid_step_world_xz(STEP_RIGID_B23, lerp(t_b2, t_b3, 0.50))
    b2_1 = rigid_step_world_xz(STEP_RIGID_B23, t_b3 - 0.06)
    b3_0 = rigid_step_world_xz(STEP_RIGID_B23, t_b3)
    b3_mid = rigid_step_world_xz(STEP_RIGID_B23, lerp(t_b3, T_B3_STEP_OFF, 0.55))
    bf_0 = modern_step_world_xz(STEP_BAREFOOT, t_b7a)
    cb_0 = modern_step_world_xz(STEP_COMB, t_b7b)

    s_t1 = lerp(B1_FALL_DONE_T, B1_APRON_EXIT_T, 0.50)
    s_x1, _ = ramp_sim["sample"](s_t1)
    s_x2, _ = ramp_sim["sample"](B1_APRON_EXIT_T)

    cam_shots = [
        # SHOT 1 — Beat 1: High Heels on 1896 Sloped Rubber Ramp -> Full Slip -> Ramp Slide & Laughing Belle + Silver Wolf!
        [
            (0.00, (-5.75, -4.35, 1.15), (-4.05, 0.0, 0.94), 32.0),
            (B1_RIDE_T0, (-2.65, -4.45, 1.25), (-2.15, 0.0, 0.96), 34.0),
            (lerp(B1_RIDE_T0, B1_SKID_T0, 0.50), (_hu_tao_b1_x_approx(lerp(B1_RIDE_T0, B1_SKID_T0, 0.50)) + 0.35, -3.85, belt_top_z(_hu_tao_b1_x_approx(lerp(B1_RIDE_T0, B1_SKID_T0, 0.50))) + 0.96), (_hu_tao_b1_x_approx(lerp(B1_RIDE_T0, B1_SKID_T0, 0.50)), 0.0, belt_top_z(_hu_tao_b1_x_approx(lerp(B1_RIDE_T0, B1_SKID_T0, 0.50))) + 0.68), 37.0),
            (B1_SKID_T0, (B1_PEAK_X + 0.35, -4.15, belt_top_z(B1_PEAK_X) + 0.96), (B1_PEAK_X - 0.05, 0.0, belt_top_z(B1_PEAK_X) + 0.62), 36.0),
            (B1_WIPEOUT_T, (B1_SLIP_START_X + 0.50, -4.10, belt_top_z(B1_SLIP_START_X) + 0.86), (B1_SLIP_START_X, 0.0, belt_top_z(B1_SLIP_START_X) + 0.48), 35.0),
            (B1_FALL_DONE_T, (B1_FALL_END_X + 0.25, -4.25, belt_top_z(B1_FALL_END_X) + 0.68), (B1_FALL_END_X, 0.0, belt_top_z(B1_FALL_END_X) + 0.32), 34.0),
            (s_t1, (s_x1 + 0.22, -4.20, belt_top_z(s_x1) + 0.68), (s_x1, 0.0, belt_top_z(s_x1) + 0.32), 34.0),
            (B1_APRON_EXIT_T, (s_x2 + 0.20, -4.00, belt_top_z(s_x2) + 0.72), (s_x2, 0.0, belt_top_z(s_x2) + 0.34), 35.0),
            (B1_SLIDE_END_T + 0.12, (-2.85, -3.72, 0.96), (-3.25, 0.42, 0.66), 33.0),
            (t_b2 - 0.06, (-2.72, -3.58, 0.94), (-3.22, 0.44, 0.68), 34.0),
        ],
        # SHOT 2 — Beat 2: Rigid Metal Stairs on Twin Chains (with Sleepy Ellen & Observing Belle!)
        [
            (t_b2, (b2_0[0] + 0.52, -4.05, b2_0[1] + 0.92), (b2_0[0] + 0.14, 0.0, b2_0[1] + 0.88), 32.0),
            (lerp(t_b2, t_b3, 0.50), (b2_mid[0] + 0.52, -3.85, b2_mid[1] + 1.00), (b2_mid[0] + 0.12, 0.0, b2_mid[1] + 0.90), 34.0),
            (t_b3 - 0.06, (b2_1[0] + 0.60, -3.55, b2_1[1] + 1.08), (b2_1[0] + 0.08, 0.0, b2_1[1] + 0.96), 37.0),
        ],
        # SHOT 3 — Beat 3: Tracks Hu Tao smoothly ALL THE WAY UP the rigid stairs (never off-screen!) -> Jagged-Lip Toe Snag & Real-Gravity Faceplant!
        [
            (t_b3, (b3_0[0] + 0.90, -4.85, b3_0[1] + 1.15), (b3_0[0] + 0.25, 0.05, b3_0[1] + 0.78), 30.0),
            (lerp(t_b3, T_B3_STEP_OFF, 0.55), (b3_mid[0] + 1.05, -4.65, b3_mid[1] + 1.12), (b3_mid[0] + 0.45, 0.08, b3_mid[1] + 0.74), 30.0),
            (T_B3_STEP_OFF, (spec.X_COMB + 1.05, -4.15, spec.H_FLOOR + 1.08), (spec.X_COMB + 0.10, 0.10, spec.H_FLOOR + 0.62), 31.0),
            (T_B3_TRIP_START, (spec.X_COMB + 1.55, -3.75, spec.H_FLOOR + 0.98), (spec.X_COMB + 0.45, 0.16, spec.H_FLOOR + 0.56), 32.0),
            (T_B3_IMPACT + 0.40, (spec.X_COMB + 2.35, -3.52, spec.H_FLOOR + 0.72), (spec.X_COMB + 1.48, 0.30, spec.H_FLOOR + 0.54), 31.0),
            (t_b4 - 0.06, (spec.X_COMB + 2.45, -3.42, spec.H_FLOOR + 0.76), (spec.X_COMB + 1.54, 0.32, spec.H_FLOOR + 0.56), 32.0),
        ],
        # SHOT 4 — CONTINUOUS PULLED-BACK NON-PAUSING DUAL-TRACK CRANE TOUR (BEATS 4 -> 5A -> 5B -> 5C -> 6A -> 6B -> 6C!)
        # ZERO teleport cuts, ZERO pauses, ZERO confusing hyper-zoom macro shots — ALWAYS clear architectural spatial context!
        [
            # Beat 4: Full wide sunlit mall side view showing bottom flat -> 30-deg stairs -> top flat; glass lifts cleanly away!
            (t_b4, (-1.20, -8.80, 4.10), (0.75, 0.20, 1.50), 26.0),
            (t_peel0, (0.65, -7.20, 2.95), (0.80, 0.05, 1.55), 27.0),
            (t_peel1, (0.50, -5.65, 2.25), (0.65, -0.15, 1.45), 28.0),
            # Beat 5A: Medium-wide 3/4 view (4-5 full climbing steps visible + Hero Step + Gold nose wheels pinned to moving Gold chain!)
            (t_b5a + 0.4, (h5a_w[0] + 0.35, -4.35, h5a_w[1] + 0.85), (h5a_w[0] + 0.15, -0.25, h5a_w[1] + 0.05), 30.0),
            (t_b5b - 0.6, (h5a_w[0] + 0.70, -4.30, h5a_w[1] + 0.98), (h5a_w[0] + 0.30, -0.25, h5a_w[1] + 0.12), 30.0),
            # Beat 5B: Smooth crane up-right along the moving chain to Top Motor + 18T Gold Sprocket + arriving top stairs still visible on left!
            (t_b5b + 0.6, (spec.TOP_SP_CX + 0.10, -4.45, spec.TOP_SP_CZ + 0.55), (spec.TOP_SP_CX + 0.15, -0.35, spec.TOP_SP_CZ + 0.08), 30.0),
            (t_b5c - 0.5, (spec.TOP_SP_CX + 0.35, -4.40, spec.TOP_SP_CZ + 0.45), (spec.TOP_SP_CX + 0.20, -0.35, spec.TOP_SP_CZ + 0.05), 30.0),
            # Beat 5C: Smooth crane back-left to elevated oblique 3/4 view showing 4-5 full steps with Gold outer track & Cyan inner track clearly separated in depth!
            (t_b5c + 0.6, (h5c_w[0] + 0.85, -4.25, h5c_w[1] + 1.15), (h5c_w[0] + 0.10, -0.20, h5c_w[1] + 0.02), 30.0),
            (t_b6a - 0.4, (h5c_w[0] + 0.55, -4.35, h5c_w[1] + 1.05), (h5c_w[0] + 0.10, -0.20, h5c_w[1] + 0.02), 29.0),
            # Beat 6A: "Now hit play!" — Escalator accelerates smoothly to 0.56x! Wide clean side ride along 5-6 climbing stairs (Cyan clearly LOWER than Gold!)
            (t_b6a + 0.5, (0.30, -5.00, 2.05), (0.45, -0.25, 1.45), 28.0),
            (t_b6b - 0.5, (1.10, -5.05, 2.55), (1.10, -0.25, 1.95), 28.0),
            # Beat 6B: THE MONEY SHOT — Pulled back cleanly at the top bend showing diagonal stairs on left -> Gold flattening first -> Cyan curving UP -> flat sidewalk on right!
            (t_b6b + 0.7, (spec.X_TOP_START + 0.05, -5.15, spec.Z_TOP + 0.92), (spec.X_TOP_START + 0.18, -0.25, spec.Z_TOP + 0.02), 28.0),
            (t_b6c - 0.5, (spec.X_TOP_START + 0.35, -5.05, spec.Z_TOP + 0.88), (spec.X_TOP_START + 0.35, -0.25, spec.Z_TOP + 0.02), 28.0),
            # Beat 6C: Smooth pan right to follow the flat top steps smoothly flipping upside-down around the big 18T sprocket!
            (t_b6c + 0.6, (spec.TOP_SP_CX - 0.45, -4.75, spec.TOP_SP_CZ + 0.72), (spec.TOP_SP_CX - 0.08, -0.30, spec.TOP_SP_CZ + 0.08), 29.0),
            (t_b7a - 0.06, (spec.TOP_SP_CX - 0.55, -4.65, spec.TOP_SP_CZ + 0.65), (spec.TOP_SP_CX - 0.05, -0.30, spec.TOP_SP_CZ + 0.04), 29.0),
        ],
        # SHOT 5 — Beat 7A BAIT-AND-SWITCH 4-ACT COMEDY:
        #   Carefree flat-footed barefoot ride -> clean lip catch close-up -> 2-yank tug-of-war -> 3 wild clutched left-foot hops -> butt-plop seated toe-nursing + Burnice & Amber!
        [
            # Act 0: Carefree sunny medium full-body ride showing BOTH bare feet planted flat inside one step!
            (t_b7a, (bf_0[0] + 0.65, -3.15, spec.H_FLOOR + 0.94), (bf_0[0] + 0.10, 0.0, spec.H_FLOOR + 0.76), 35.0),
            (T_TOE_PINCH - 1.25, (spec.X_COMB + 0.05, -2.55, spec.H_FLOOR + 0.84), (X_GAP_LIP - 0.22, 0.0, spec.H_FLOOR + 0.62), 35.0),
            # Act 1: Crisp drop down to her bare RIGHT big toe catching cleanly AT the sharp yellow/steel lip (ZERO slab clip!)
            (T_TOE_PINCH - 0.16, (X_GAP_LIP - 0.02, -0.84, spec.H_FLOOR + 0.16), (X_GAP_LIP - 0.04, -0.02, spec.H_FLOOR + 0.03), 34.0),
            (T_TOE_FREEZE_END + 0.06, (X_GAP_LIP - 0.02, -0.86, spec.H_FLOOR + 0.17), (X_GAP_LIP - 0.04, -0.02, spec.H_FLOOR + 0.03), 34.0),
            # Act 2: Pull back dynamically so we savor her hilarious 2-yank tug-of-war leaning all the way back!
            (T_TOE_FREEZE_END + 0.42, (spec.X_COMB + 0.55, -2.55, spec.H_FLOOR + 0.92), (spec.X_COMB + 0.35, 0.0, spec.H_FLOOR + 0.68), 33.0),
            (T_TOE_TUG_END, (spec.X_COMB + 0.75, -2.65, spec.H_FLOOR + 0.92), (spec.X_COMB + 0.55, 0.0, spec.H_FLOOR + 0.68), 33.0),
            # Act 3: Hero comedy shot — Hu Tao clutching her raised bare RIGHT foot tightly with BOTH hands hopping wildly on her LEFT foot (+ Burnice & Amber right behind!)
            (T_HOP_LAND + 0.28, (BF_HOP_BASE_X + 0.42, -3.15, spec.H_FLOOR + 0.98), (BF_HOP_BASE_X + 0.26, 0.35, spec.H_FLOOR + 0.80), 33.0),
            (T_HOP_COLLAPSE, (BF_HOP_BASE_X + 0.46, -3.12, spec.H_FLOOR + 0.94), (BF_HOP_BASE_X + 0.28, 0.35, spec.H_FLOOR + 0.74), 33.0),
            # Act 4: Gentle drop-in as she plops onto her butt furiously cradling & nursing her bare right big toe while Burnice laughs & Amber winces!
            (T_SIT_SETTLE + 0.22, (BF_HOP_BASE_X + 0.44, -2.95, spec.H_FLOOR + 0.68), (BF_HOP_BASE_X + 0.26, 0.38, spec.H_FLOOR + 0.52), 34.0),
            (t_b7b - 0.06, (BF_HOP_BASE_X + 0.48, -2.88, spec.H_FLOOR + 0.66), (BF_HOP_BASE_X + 0.26, 0.38, spec.H_FLOOR + 0.50), 35.0),
        ],
        # SHOT 6 — Beat 7B: Unobstructed 17-Tooth Comb Plate Glide -> Natural Stride-Off & `peace_sign.vrma` Wink!
        [
            (t_b7b, (cb_0[0] + 0.68, -2.78, spec.H_FLOOR + 0.90), (cb_0[0] + 0.14, 0.0, spec.H_FLOOR + 0.56), 34.0),
            (T_COMB_GLIDE_START - 2.2, (spec.X_COMB - 0.38, -1.18, spec.H_FLOOR + 0.38), (spec.X_COMB - 0.02, -0.02, spec.H_FLOOR + 0.04), 36.0),
            (T_COMB_GLIDE_START - 0.4, (spec.X_COMB - 0.28, -0.58, spec.H_FLOOR + 0.13), (spec.X_COMB + 0.02, -0.02, spec.H_FLOOR + 0.00), 36.0),
            (T_COMB_GLIDE_END + 0.1, (spec.X_COMB - 0.12, -0.62, spec.H_FLOOR + 0.18), (spec.X_COMB + 0.18, -0.02, spec.H_FLOOR + 0.04), 36.0),
            (T_COMB_STRIDE_END + 0.2, (spec.X_COMB + 1.55, -2.72, spec.H_FLOOR + 1.10), (spec.X_COMB + 0.88, 0.0, spec.H_FLOOR + 0.86), 38.0),
            (t_b8 - 0.06, (spec.X_COMB + 1.48, -2.62, spec.H_FLOOR + 1.16), (spec.X_COMB + 0.90, 0.0, spec.H_FLOOR + 0.92), 40.0),
        ],
        # SHOT 7 — Beat 8: Grand Sunlit Mall Atrium Cutaway Finale (All 10 Characters Alive & Celebrating!)
        [
            (t_b8, (spec.X_COMB + 1.45, -4.65, spec.H_FLOOR + 1.32), (spec.X_COMB + 1.15, 0.20, spec.H_FLOOR + 0.88), 33.0),
            (lerp(t_b8, duration, 0.48), (3.85, -8.75, 3.40), (3.55, 0.30, 2.45), 26.0),
            (duration, (3.30, -11.00, 3.95), (3.15, 0.35, 2.42), 24.0),
        ],
    ]

    impact_shakes = [
        (B1_WIPEOUT_T + 0.52, 0.055),
        (B1_APRON_EXIT_T + 0.12, 0.048),
        (T_B3_IMPACT, 0.075),
        (T_TOE_PINCH, 0.022),
        (T_TOE_TUG_END, 0.028),
        (T_SIT_SETTLE, 0.036),
    ]
    _keyframe_camera_shots(cam, tgt, cam_shots, fps, impact_shakes=impact_shakes)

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

    prev_is_belt: list[bool | None] = [None]

    def _on_frame_change(scn: bpy.types.Scene):
        fr = scn.frame_current
        t = (fr - 1) / float(fps)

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
            mech["belt_mapping_node"].inputs["Location"].default_value[0] = -t * V_BELT
            for rg in mech["belt_rollers"]:
                rg.rotation_euler = (0.0, t * V_BELT / 0.082, 0.0)
            _set_obj_hidden(mall["rigid_lip"], True)
            set_vis(mall["top_hatch"], True)
            set_vis(mall["top_hatch_front"], True)
            _set_obj_hidden(mall["pit_cover"], False)
            set_vis(mall["front_mezz_root"], True)
        else:
            rigid_bug = F_B2 <= fr < F_B4
            smooth_tread = F_B7A <= fr < F_B7B
            td = travel_at(t)
            mech["update_mechanics"](td, rigid_stair_bug=rigid_bug, smooth_tread=smooth_tread, tuck_under_hatch=False)

            peel = smoothstep(t_peel0, t_peel1, t)
            show_front_bal = (F_B4 <= fr < F_PEEL_END)
            set_vis(mech["bal_front"], show_front_bal)
            if show_front_bal:
                mech["bal_front"].location = Vector((0.0, -0.75 * peel, 3.60 * peel))
            set_vis(mech["bal_back"], not rigid_bug)

            # Open the cutaway cleanly right as the glass lifts away (`F_PEEL_OPEN`) -> ZERO abrupt pops across Beats 4..6C!
            show_soffit = (F_B4 <= fr < F_PEEL_START) or (F_B7A <= fr < F_B8)
            set_vis(mech["soffit_root"], show_soffit)

            cutaway_mezz = (F_PEEL_OPEN <= fr < F_B7A) or (fr >= F_B8)
            hide_front_rail = cutaway_mezz or (F_B3 <= fr < F_B4) or (F_B7A <= fr < F_B8)
            _set_obj_hidden(mall["front_mezz_root"], cutaway_mezz)
            for ch in mall["front_mezz_root"].children:
                if ch == mall["front_mezz_rail"]:
                    set_vis(ch, not hide_front_rail)
                else:
                    _set_obj_hidden(ch, cutaway_mezz)

            _set_obj_hidden(mall["pit_cover"], True)

            hide_top_hatch = F_PEEL_OPEN <= fr < F_B7A
            set_vis(mall["top_hatch"], not hide_top_hatch)
            set_vis(mall["top_hatch_front"], (not hide_top_hatch) and (not smooth_tread))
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
