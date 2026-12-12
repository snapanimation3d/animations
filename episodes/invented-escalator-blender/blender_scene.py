"""Episode 2 (Blender 4.5 LTS Workflow): How Escalators Fold Solid Steel Stairs Flat (< 3 Minutes Edition).

Fully isolated Blender Eevee Next (Screen-Space Raytracing + Makoto Shinkai 2-Tone Cel Shader) +
Real 120fps CMU Full-Body Mocap + Varied VRM Acting + True Newtonian Gravity & Coulomb Friction +
Precision Meshing Pocketed Sprockets & Articulated Figure-8 Roller Chains + Toggleable Sculpted High Heels!

Standards enforced:
  - Strictly < 180s mastered duration with 100% dynamic timeline.json word-locked choreography & cuts
  - Beat 1: Toggleable sculpted anime high heels (`hu_tao.equip_high_heels`), 1.0x belt-locked standing ride,
    realistic upward-ramp gravity heel-slip & flush belt/floor impact (ZERO floating, ZERO fake treadmill running!)
  - Toggleable outfit parts (`outfit_parts={"coattails": False}` on shod & barefoot Hu Tao)
  - Beat 4: Enclosed brushed-steel escalator side truss & soffit -> ZERO return steps/rails clipping into ground floor!
  - Beats 5-6: Real pocketed 18T/24T/12T sprockets + articulated alternating figure-8 roller chains meshing cleanly (0.0mm clip)
  - Beat 7A: Zero-clip bare-toe pinch + outward-abducted one-foot hop (ZERO leg-into-leg clipping!) + hilarious `><` agony reaction!
  - Beat 7B: Exact spatial comb-tooth surface glide (ZERO foot-into-comb clipping, silky smooth lift-off + natural stride-off!)
  - Expressive reactive cast everywhere (Belle & Furina gasping in shock & cracking up laughing at Hu Tao's wipeouts!)
  - 6 funny, distinct, zero-flicker mall storefronts (ZERO coplanar Z-fighting anywhere!)
"""
import math
import re
import sys
from pathlib import Path

import bpy
from mathutils import Vector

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
from blender_studio.scene_setup import create_studio_camera, setup_sunlit_world

EP_DIR = Path(__file__).resolve().parent
if str(EP_DIR) not in sys.path:
    sys.path.insert(0, str(EP_DIR))

from escalator_mech import build_escalator_and_belt, clamp, integrate_monotonic_time, lerp, smoothstep
from mall_environment import build_mall_atrium


CMU_DIR = ASSETS_DIR / "animations" / "cmu"
VRM_DIR = ASSETS_DIR / "animations" / "bvh"

# Default cut timestamps (automatically updated dynamically from timeline.json word anchors inside `get_beats()` & `build_scene()`!)
SCENE_CUT_SECS = [
    29.340,   # B1 -> B2 (high heels belt fail -> rigid metal stairs on twin chains)
    44.280,   # B2 -> B3 (slope climb -> jagged top rigid landing & lobby faceplant)
    65.980,   # B3 -> B4 (lobby faceplant -> sunlit mall crane reveal -> glass peel & freeze)
    82.480,   # B4 -> B5A (wide freeze -> Hero step gold outer chain wheels macro)
    89.020,   # B5A -> B5B (gold wheels -> top electric motor, 24T bull gear & 18T spoked sprocket)
    94.020,   # B5B -> B5C (motor -> cyan inboard guide wheels 3/4 macro)
    99.760,   # B5C -> B6A (cyan wheel -> "Now hit play" 30-deg climb, cyan LOWER than gold)
    107.620,  # B6A -> B6B (climb -> top rails converging flush into flat moving sidewalk)
    119.420,  # B6B -> B6C (flat floor -> silky C2 cam-guided 18T sprocket rollover)
    125.000,  # B6C -> B7A (sprocket -> barefoot bare-toe open pinch seam & one-foot hop)
    139.700,  # B7A -> B7B (barefoot hop -> 17-tooth interlocking steel comb plate safe glide)
    155.700,  # B7B -> B8 (comb plate -> sunlit mall atrium cutaway finale)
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
    """Resolve exact word-level start timestamp of `phrase` in `timeline['words']` (logs warning on miss)."""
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
    print(f"[blender_scene] WARNING: phrase anchor '{phrase}' (after {search_from:.2f}s) not found; using fallback {default:.2f}s", flush=True)
    if strict:
        raise ValueError(f"Required phrase anchor '{phrase}' not found after {search_from:.2f}s")
    return float(default)


def _compute_scene_cuts(timeline: dict | None) -> list[float]:
    """Compute exact editorial scene-cut timestamps dynamically locked to `timeline.json` beats & word anchors."""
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

    t_b5b = _find_phrase_sec(timeline, "at the top", lerp(t_b5a, t_b6a, 0.36), search_from=t_b5a + 1.5)
    t_b5c = _find_phrase_sec(timeline, "behind them", lerp(t_b5b, t_b6a, 0.50), search_from=t_b5b + 1.5)
    t_b6b = _find_phrase_sec(timeline, "at the top floor", lerp(t_b6a, t_b7a, 0.32), search_from=t_b6a + 2.0)
    t_b6c = _find_phrase_sec(timeline, "past the landing", lerp(t_b6b, t_b7a, 0.68), search_from=t_b6b + 2.0)
    t_b7b = _find_phrase_sec(timeline, "thankfully by 1921", lerp(t_b7a, t_b8, 0.48), search_from=t_b7a + 4.0)

    cuts = [t_b2, t_b3, t_b4, t_b5a, t_b5b, t_b5c, t_b6a, t_b6b, t_b6c, t_b7a, t_b7b, t_b8]
    # Guarantee strictly increasing monotonic cut times
    for i in range(1, len(cuts)):
        cuts[i] = max(cuts[i], cuts[i - 1] + 0.50)
    return [round(c, 3) for c in cuts]


def get_beats(timeline: dict | None = None, fps: int = 30) -> dict[str, tuple[float, float]]:
    """Beat table for incremental per-beat rendering (dynamically synced to current timeline.json!)."""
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


V_ESC = 0.62   # Nominal escalator speed (m/s)
V_BELT = 0.25  # 1896 sloped conveyor belt speed (m/s) — locked 1.0x identically to rubber slats (reaches 51% at "halfway up"!)
WALK_CASUAL_SPEED_MPS = 1.38
GRAVITY = 9.81


def _f(sec: float, fps: int) -> int:
    return max(1, int(round(sec * fps)) + 1)


def _set_root_visible_keyframe(rig: CharacterRig, visible: bool, frame: int) -> None:
    for obj in (rig.mesh, rig.armature, rig.root):
        obj.hide_viewport = not visible
        obj.hide_render = not visible
        obj.keyframe_insert(data_path="hide_viewport", frame=frame)
        obj.keyframe_insert(data_path="hide_render", frame=frame)
        ad = getattr(obj, "animation_data", None)
        if ad and ad.action:
            for fc in ad.action.fcurves:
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
    """Integrate true 1D Newtonian ramp-gravity acceleration + realistic flat-marble Coulomb skid & small settle bounce."""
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
    # Realistic small thud/settle hop off bottom steel apron (apex ~1.4cm, NOT a floaty moon bounce!)
    vz_bounce = 0.52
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
        for fc in ad.action.fcurves:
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
        cam_fcs = [cam.animation_data.action.fcurves.find("location", index=i) for i in range(3)]
        tgt_fcs = [tgt.animation_data.action.fcurves.find("location", index=i) for i in range(3)]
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
            for fc in (*cam_fcs, *tgt_fcs):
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
    """Build the complete Blender 4.5 LTS Episode 2 scene (dynamically timeline-synced & < 180s!)."""
    duration = float(timeline.get("duration") or 170.0)
    cuts = _compute_scene_cuts(timeline)
    t_b2, t_b3, t_b4, t_b5a, t_b5b, t_b5c, t_b6a, t_b6b, t_b6c, t_b7a, t_b7b, t_b8 = cuts

    build_dir = BUILD_DIR / EP_DIR.name
    tex_dir = build_dir / "_textures"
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

    # 2. Build Exact Parametric Escalator (with Meshing Chains/Sprockets & Enclosed Truss!) + Funny Mall Atrium
    mech = build_escalator_and_belt(scene)
    spec = mech["spec"]
    rigid_spec = mech["rigid_spec"]
    mall = build_mall_atrium(scene, spec, tex_dir=tex_dir)

    # 3. Load Official .pmx Cast (toggle coattails OFF cleanly + equip sculpted High Heels on Hu Tao for Beat 1!)
    hu_tao = CharacterRig.load(
        "hu_tao", name="HuTao", target_height=1.56,
        outfit_parts={"coattails": False},
        add_outline=True, enable_physics=False,
    )
    hu_tao.equip_high_heels(heel_height=0.076, initial_visible=True, add_outline=True)

    hu_tao_bf = CharacterRig.load(
        "hu_tao_barefoot", name="HuTaoBarefoot", target_height=1.56,
        outfit_parts={"coattails": False},
        add_outline=True, enable_physics=False,
    )
    belle = CharacterRig.load("belle", name="Belle", target_height=1.58, add_outline=True, enable_physics=False)
    furina = CharacterRig.load("furina", name="Furina", target_height=1.56, add_outline=True, enable_physics=False)
    yoimiya = CharacterRig.load("yoimiya", name="Yoimiya", target_height=1.57, add_outline=True, enable_physics=False)

    clip_cache: dict = {}

    # Exact word-locked milestone timestamps from locked approved timeline.json!
    t_peel0 = _find_phrase_sec(timeline, "pull off the glass", lerp(t_b4, t_b5a, 0.78), search_from=t_b4 + 3.0)
    t_peel1 = min(t_b5a - 0.80, t_peel0 + 1.45)
    t_freeze0 = _find_phrase_sec(timeline, "freeze it", t_peel1 + 0.10, search_from=t_peel0)

    T_B3_CATCH = _find_phrase_sec(timeline, "catch a toe", lerp(t_b3, t_b4, 0.52), search_from=t_b3 + 4.0)
    T_B3_IMPACT = _find_phrase_sec(timeline, "eating shit", T_B3_CATCH + 1.45, search_from=T_B3_CATCH + 0.5)
    T_B3_LAUNCH = T_B3_IMPACT - 0.36   # Crisp 0.36s ballistic forward trip arc -> solid marble collision right on "eating shit"!
    T_B3_STEP_OFF = min(T_B3_CATCH - 0.45, T_B3_LAUNCH - 1.45)

    T_TOE_PINCH = _find_phrase_sec(timeline, "sharp steel lip", lerp(t_b7a, t_b7b, 0.72), search_from=t_b7a + 4.0) - 0.18
    T_TOE_HOLD_END = T_TOE_PINCH + 0.26
    T_TOE_YANK = T_TOE_HOLD_END + 0.24
    T_HOP_LAND = T_TOE_YANK + 0.34

    t_slide_under = _find_phrase_sec(timeline, "slide under your sole", lerp(t_b7b, t_b8, 0.76), search_from=t_b7b + 4.0)
    # Start comb glide smoothly as "As the step dives away, those teeth slide under your sole" begins (~1.3s before "slide under")
    # leaving generous room for silky velocity-locked glide (~1.85s) + crisp walking stride onto solid tile (~1.4s) + proud wink (~1.3s)!
    T_COMB_GLIDE_START = min(t_slide_under - 1.30, t_b8 - 4.70)
    T_COMB_GLIDE_END = T_COMB_GLIDE_START + 1.85
    T_COMB_STRIDE_END = min(t_b8 - 1.30, T_COMB_GLIDE_END + 1.40)

    slowmo_windows = [
        {"start": t_b2, "end": T_B3_STEP_OFF + 0.60, "scale": 0.18, "ramp": 0.25},
        {"start": t_freeze0, "end": t_b5b - 0.08, "scale": 0.00, "ramp": 0.20},
        {"start": t_b5b, "end": t_b5c - 0.08, "scale": 0.26, "ramp": 0.15},
        {"start": t_b5c, "end": t_b6a + 0.10, "scale": 0.00, "ramp": 0.15},
        {"start": t_b6a + 0.20, "end": t_b6b - 0.05, "scale": 0.38, "ramp": 0.22},
        {"start": t_b6b, "end": t_b6c - 0.05, "scale": 0.28, "ramp": 0.25},
        {"start": t_b6c, "end": t_b7a - 0.04, "scale": 0.30, "ramp": 0.22},
        {"start": t_b7a, "end": t_b7b - 0.04, "scale": 0.19, "ramp": 0.25},
        {"start": t_b7b, "end": t_b8 - 1.20, "scale": 0.15, "ramp": 0.25},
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

    def modern_step_gold_cyan(step_idx: int, t: float) -> dict:
        td = travel_at(t)
        return spec.sample_gold(step_idx * spec.STEP_PITCH + td)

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

    # Beat 7A exact bare-toe pinch alignment (zero-clip millimeter precision!)
    X_GAP_LIP = spec.X_COMB + 0.50
    TARGET_BF_MID_X = spec.X_COMB + 0.440
    STEP_BAREFOOT = find_modern_step_at_x(TARGET_BF_MID_X, T_TOE_PINCH)
    b7a_win = slowmo_windows[7]
    for _ in range(18):
        cur_x = modern_step_world_xz(STEP_BAREFOOT, T_TOE_PINCH)[0]
        err_x = TARGET_BF_MID_X - cur_x
        if abs(err_x) < 1e-4:
            break
        b7a_win["scale"] = clamp(b7a_win["scale"] + err_x / max(0.2, V_ESC * (T_TOE_PINCH - b7a_win["start"])), 0.10, 0.34)

    # Beat 7B exact comb-plate approach alignment so Hu Tao's front shoe toes (`root + 0.16`) arrive
    # millimeter-exact at the start of the 17 chrome comb teeth (`X_COMB - 0.116`) right at `T_COMB_GLIDE_START`!
    TARGET_COMB_X = spec.X_COMB - 0.28
    STEP_COMB = find_modern_step_at_x(TARGET_COMB_X, T_COMB_GLIDE_START)
    b7b_win = slowmo_windows[8]
    b7b_win["scale"] = 0.24
    for _ in range(18):
        cur_x = modern_step_world_xz(STEP_COMB, T_COMB_GLIDE_START)[0]
        err_x = TARGET_COMB_X - cur_x
        if abs(err_x) < 1e-4:
            break
        b7b_win["scale"] = clamp(b7b_win["scale"] + err_x / max(0.2, V_ESC * (T_COMB_GLIDE_START - b7b_win["start"])), 0.12, 0.36)

    top_slope_tread_x = rigid_spec.TOP_SP_CX - rigid_spec.R_SP * 0.5 + rigid_spec.TREAD_CX
    STEP_RIGID_B23 = find_rigid_step_at_x(top_slope_tread_x - 0.04, T_B3_STEP_OFF)

    b23_off_x, b23_off_z, _, _ = rigid_step_world_xz(STEP_RIGID_B23, T_B3_STEP_OFF)
    bf_pinch_mid_x, bf_pinch_mid_z, _ = modern_step_world_xz(STEP_BAREFOOT, T_TOE_PINCH)
    BF_ROOT_OFFSET_X = -0.106
    bf_pinch_rx = bf_pinch_mid_x + BF_ROOT_OFFSET_X
    comb_start_x, comb_start_z, _ = modern_step_world_xz(STEP_COMB, T_COMB_GLIDE_START)
    # Match comb-glide velocity 1:1 to `STEP_COMB` local horizontal velocity (`V_ESC * b7b_win["scale"]`)!
    V_COMB_STEP = max(0.11, V_ESC * b7b_win["scale"])
    COMB_GLIDE_END_X = spec.X_COMB + 0.18
    T_COMB_GLIDE_END = min(t_b8 - 2.65, T_COMB_GLIDE_START + max(1.25, (COMB_GLIDE_END_X - comb_start_x) / V_COMB_STEP))
    T_COMB_STRIDE_END = min(t_b8 - 1.25, T_COMB_GLIDE_END + 1.35)

    total_f = max(1, int(math.ceil(duration * fps)))
    F_B2 = _f(t_b2, fps)
    F_B3 = _f(t_b3, fps)
    F_B4 = _f(t_b4, fps)
    F_PEEL_START = _f(t_peel0, fps)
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
    belle_ranges = _intersect_ranges(render_ranges, [(1, F_B3 - 1)])
    fur_ranges = _intersect_ranges(render_ranges, [(F_B3, _f(t_b4 + 9.5, fps) - 1), (F_B8, total_f)])
    yoi_ranges = _intersect_ranges(render_ranges, [(F_B4, _f(t_b5a - 0.5, fps) - 1)])

    # ---------------- 4. LOAD REAL 120FPS CMU & VARIED VRM MOCAP LIBRARIES ----------------
    ht_c = {
        "walk": load_retargeted_clip(hu_tao, CMU_DIR / "walk_casual.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "idle2": load_retargeted_clip(hu_tao, VRM_DIR / "neutral_idle2.bvh", auto_yaw_align=False, clip_cache=clip_cache),
        "pride_u": load_retargeted_clip(hu_tao, VRM_DIR / "pride.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "confusion_u": load_retargeted_clip(hu_tao, VRM_DIR / "confusion.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "approval_u": load_retargeted_clip(hu_tao, VRM_DIR / "approval.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "realization_u": load_retargeted_clip(hu_tao, VRM_DIR / "realization.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "joy2_u": load_retargeted_clip(hu_tao, VRM_DIR / "joy2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "relief_u": load_retargeted_clip(hu_tao, VRM_DIR / "relief.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "stumble": load_retargeted_clip(hu_tao, CMU_DIR / "stumble_walk.bvh", clip_start_sec=0.45, clip_end_sec=1.95, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "balance_u": load_retargeted_clip(hu_tao, CMU_DIR / "balance_one_leg.bvh", clip_start_sec=0.80, clip_end_sec=6.20, upper_body_only=True, yaw_ref_sec=1.00, clip_cache=clip_cache),
        "fear_u": load_retargeted_clip(hu_tao, VRM_DIR / "fear.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "banana_slip": load_retargeted_clip(hu_tao, CMU_DIR / "banana_peel_slip.bvh", clip_start_sec=1.40, clip_end_sec=4.85, yaw_ref_sec=1.50, use_hips_xy=False, clip_cache=clip_cache),
        "sprawl_fwd": load_retargeted_clip(hu_tao, CMU_DIR / "trip_fall_forward.bvh", clip_start_sec=3.80, clip_end_sec=5.60, yaw_ref_sec=4.60, extra_yaw_deg=0.0, use_hips_xy=False, clip_cache=clip_cache),
        "sit_floor": load_retargeted_clip(hu_tao, CMU_DIR / "sit_on_ground.bvh", clip_start_sec=0.50, clip_end_sec=5.50, yaw_ref_sec=0.60, clip_cache=clip_cache),
    } if ht_ranges else {}
    bf_c = {
        "idle2": load_retargeted_clip(hu_tao_bf, VRM_DIR / "neutral_idle2.bvh", auto_yaw_align=False, clip_cache=clip_cache),
        "admiration_u": load_retargeted_clip(hu_tao_bf, VRM_DIR / "admiration.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "hop": load_retargeted_clip(hu_tao_bf, CMU_DIR / "hop_one_foot.bvh", clip_start_sec=8.20, clip_end_sec=11.95, yaw_ref_sec=8.30, clip_cache=clip_cache),
    } if bf_ranges else {}
    belle_c = {
        "walk": load_retargeted_clip(belle, CMU_DIR / "walk_casual.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "idle2": load_retargeted_clip(belle, VRM_DIR / "neutral_idle2.bvh", auto_yaw_align=False, clip_cache=clip_cache),
        "confusion_u": load_retargeted_clip(belle, VRM_DIR / "confusion.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "surprise2_u": load_retargeted_clip(belle, VRM_DIR / "surprise2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "amusement_u": load_retargeted_clip(belle, VRM_DIR / "amusement.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "joy2_u": load_retargeted_clip(belle, VRM_DIR / "joy2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
    } if belle_ranges else {}
    fur_c = {
        "walk": load_retargeted_clip(furina, CMU_DIR / "walk_casual.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "idle2": load_retargeted_clip(furina, VRM_DIR / "neutral_idle2.bvh", auto_yaw_align=False, clip_cache=clip_cache),
        "confusion_u": load_retargeted_clip(furina, VRM_DIR / "confusion.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "surprise2_u": load_retargeted_clip(furina, VRM_DIR / "surprise2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "amusement_u": load_retargeted_clip(furina, VRM_DIR / "amusement.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "approval_u": load_retargeted_clip(furina, VRM_DIR / "approval.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
        "joy2_u": load_retargeted_clip(furina, VRM_DIR / "joy2.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
    } if fur_ranges else {}
    yoi_c = {
        "walk": load_retargeted_clip(yoimiya, CMU_DIR / "walk_casual.bvh", clip_start_sec=0.05, clip_end_sec=2.55, yaw_ref_sec=0.50, clip_cache=clip_cache),
        "admiration_u": load_retargeted_clip(yoimiya, VRM_DIR / "admiration.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache),
    } if yoi_ranges else {}

    # ---------------- 5. SHOD + HIGH-HEELED HU TAO CHOREOGRAPHY (BEATS 1-3, 7B, 8) ----------------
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
        """EXACT spatial surface elevation of the grooved top step -> angled 17-tooth chrome comb -> solid top tile!
        Matches actual `CombTooth` top ramp (`x = [X_COMB - 0.116 .. X_COMB + 0.023]`) + 2mm crisp sole clearance -> ZERO clipping!
        """
        u = clamp((wx - (spec.X_COMB - 0.116)) / 0.139, 0.0, 1.0)
        return lerp(spec.H_FLOOR - spec.STEP_CLEAR_BELOW_FLOOR + 0.0010, spec.H_FLOOR + 0.0020, u)

    # Audio-locked Beat 1 high-heel ramp milestones (1.0x belt-locked ride -> lose balance on belt -> banana_peel_slip -> ass-first slide!)
    # ZERO weird upright backward skiing on heels!
    B1_WALK_START_X = -5.45
    B1_BELT_ENTRY_X = belt_sx + 0.22  # -2.23
    B1_RIDE_T0 = 4.60
    B1_ANKLE_WOB_T = _find_phrase_sec(timeline, "carries you halfway", lerp(B1_RIDE_T0, t_b2, 0.62), search_from=B1_RIDE_T0 + 2.0)
    B1_SKID_T0 = _find_phrase_sec(timeline, "heels slip off", lerp(B1_ANKLE_WOB_T, t_b2, 0.20), search_from=B1_ANKLE_WOB_T + 0.5)
    B1_WIPEOUT_T = _find_phrase_sec(timeline, "feet fly out", lerp(B1_SKID_T0, t_b2, 0.25), search_from=B1_SKID_T0 + 0.5)
    # Clamp milestones cleanly inside Beat 1 with generous Newtonian ass-first slide + Belle laughing lobby beat!
    B1_WIPEOUT_T = clamp(B1_WIPEOUT_T - 0.12, B1_RIDE_T0 + 8.0, t_b2 - 6.00)
    B1_SKID_T0 = clamp(B1_SKID_T0, B1_RIDE_T0 + 5.0, B1_WIPEOUT_T - 1.25)

    def _b1_skid_x(t: float) -> float:
        """Heels stay 100.0% LOCKED to `V_BELT` going UP right up to `B1_WIPEOUT_T` (ZERO velocity snap, ZERO backward skiing!)."""
        return B1_BELT_ENTRY_X + (t - B1_RIDE_T0) * V_BELT * math.cos(belt_ang)

    # Exact X reached while standing 100.0% LOCKED to V_BELT going UP (0.000mm continuity at B1_WIPEOUT_T!)
    B1_PEAK_X = _b1_skid_x(B1_SKID_T0)
    B1_SLIP_START_X = _b1_skid_x(B1_WIPEOUT_T)
    B1_FALL_DONE_T = B1_WIPEOUT_T + 1.35   # Exact timing of real 120fps CMU banana_peel_slip (raw 2.65s -> 4.00s!)
    B1_FALL_END_X = max(belt_sx + 1.15, B1_SLIP_START_X - 0.35)
    # Sit cleanly at -3.82 (35cm clear of BeltBotApron edge -2.83 -> ZERO stiletto-into-apron clipping!)
    B1_SIT_X = -3.82

    ramp_sim = _build_ramp_slide_physics(
        x_start=B1_FALL_END_X,
        x_belt_edge=belt_sx,
        x_stop=B1_SIT_X,
        t_start=B1_FALL_DONE_T,
        belt_ang=belt_ang,
        vx0=-0.92,
        mu_belt=0.11,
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
            # Carries slight upward belt momentum into mid-air slip -> decelerates & starts sliding downhill on impact!
            return lerp(B1_SLIP_START_X, B1_FALL_END_X, u * u)
        elif t < B1_SLIDE_END_T:
            return ramp_sim["sample"](t)[0]
        return B1_SIT_X

    def _hu_tao_b1_world_target(t: float) -> Vector:
        """Exact 3D world torso/face center of Hu Tao throughout Beat 1 for Belle's exact 3D gaze & pointing ray!"""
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
        # ==================== BEAT 1 (HIGH HEELS ON 1896 SLOPED RUBBER RAMP!) ====================
        if t < T_B2:
            if t < B1_RIDE_T0:
                u = t / B1_RIDE_T0
                dist_total = B1_BELT_ENTRY_X - B1_WALK_START_X
                u_pos = smoothstep(0.0, 1.0, u) * 0.22 + u * 0.78
                rx = B1_WALK_START_X + dist_total * u_pos
                walk_phase = (rx - B1_WALK_START_X) / WALK_CASUAL_SPEED_MPS
                p_walk = ht_c["walk"].sample(walk_phase, loop_mode="loop", loop_fade_sec=0.22)
                p_stand = layer_upper_body(
                    ht_c["idle2"].sample(t, loop_mode="pingpong"),
                    ht_c["pride_u"].sample(t * 0.78, loop_mode="pingpong"),
                    hu_tao,
                    weight=0.78,
                )
                w_stop = smoothstep(B1_RIDE_T0 - 0.55, B1_RIDE_T0, t)
                pose = blend_poses(p_walk, p_stand, w_stop)
                on_belt = smoothstep(belt_sx - 0.06, belt_sx + 0.20, rx)
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "左足": (-15.0 * w_stop, 0.0, 0.0),
                        "左ひざ": (22.0 * w_stop, 0.0, 0.0),
                        "左足首": (-belt_ang_deg * 0.92, 0.0, 0.0),
                        "右足": (3.0 * w_stop, 0.0, 0.0),
                        "右足首": (-belt_ang_deg * 0.95, 0.0, 0.0),
                        "上半身": (8.0, 0.0, 0.0),
                    },
                    weight=on_belt,
                )
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": belt_top_z(rx),
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "relaxed",
                    "ground_mode": "feet", "surface_z_fn": belt_surface_fn,
                    "footwear": "high_heels",
                }

            elif t < B1_SKID_T0:
                # 100% LOCKED TO EXACT BELT SURFACE SPEED `V_BELT` (ZERO disconnect between heels & rubber slats!)
                dt = t - B1_RIDE_T0
                rx = B1_BELT_ENTRY_X + dt * V_BELT * math.cos(belt_ang)
                p_idle = ht_c["idle2"].sample(t * 0.85, loop_mode="pingpong")
                p_pride = ht_c["pride_u"].sample(dt * 0.72, loop_mode="pingpong")
                p_conf = ht_c["confusion_u"].sample(max(0.0, t - B1_ANKLE_WOB_T + 0.5) * 0.76, loop_mode="pingpong")
                p_bal = ht_c["balance_u"].sample(max(0.0, t - B1_ANKLE_WOB_T) * 0.85, loop_mode="pingpong")
                p_upper = blend_poses(p_pride, p_conf, smoothstep(B1_ANKLE_WOB_T - 0.8, B1_ANKLE_WOB_T + 0.5, t))
                w_bal = smoothstep(B1_ANKLE_WOB_T + 1.2, B1_SKID_T0 - 0.2, t)
                p_upper = blend_poses(p_upper, p_bal, w_bal)
                pose = layer_upper_body(p_idle, p_upper, hu_tao, weight=0.88)
                smug_turn = math.sin(clamp((t - (B1_RIDE_T0 + 2.4)) / 2.2, 0.0, 1.0) * math.pi) * (-24.0) if (B1_RIDE_T0 + 2.4) <= t <= (B1_RIDE_T0 + 4.6) else 0.0
                # Natural poised upright posture during smooth ascent -> light curious glance down & ankle wobble on "carries you halfway"!
                w_wob = smoothstep(B1_ANKLE_WOB_T - 0.4, B1_SKID_T0 - 0.1, t)
                ank_roll = math.sin(dt * 6.5) * 4.5 * w_wob
                look_dn = 12.0 * smoothstep(B1_ANKLE_WOB_T - 0.2, B1_ANKLE_WOB_T + 1.0, t)
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "左足": (-15.0 - 4.0 * w_bal, 0.0, 0.0),
                        "左ひざ": (22.0 + 7.0 * w_bal, 0.0, 0.0),
                        "左足首": (-32.0, ank_roll, 0.0),
                        "右足": (3.0 - 6.0 * w_bal, 0.0, 0.0),
                        "右ひざ": (3.0 + 10.0 * w_bal, 0.0, 0.0),
                        "右足首": (-34.0, -ank_roll, 0.0),
                        "上半身": (5.0 + 3.0 * w_bal, ank_roll * 0.35, 0.0),
                        "頭": (look_dn, 0.0, smug_turn),
                    },
                    weight=1.0,
                )
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": belt_top_z(rx),
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "open_expressive" if w_wob > 0.45 else "relaxed",
                    "ground_mode": "feet", "surface_z_fn": belt_surface_fn,
                    "footwear": "high_heels",
                }

            elif t < B1_WIPEOUT_T:
                # 100% REALISTIC ON-BELT HIGH-HEEL BALANCE LOSS (STILL 1.0x LOCKED TO V_BELT — ZERO weird backward skiing!):
                # Ankles visibly wobble/teeter on the steep 30-deg moving rubber slant, arms windmill wildly trying to save balance
                # right before her heels slip out from under her into `banana_peel_slip.bvh`!
                dt = t - B1_SKID_T0
                dur_sk = max(0.2, B1_WIPEOUT_T - B1_SKID_T0)
                u = clamp(dt / dur_sk, 0.0, 1.0)
                rx = _b1_skid_x(t)
                p_idle = ht_c["idle2"].sample(t * 0.85, loop_mode="pingpong")
                p_bal = ht_c["balance_u"].sample((t - B1_ANKLE_WOB_T) * 1.25, loop_mode="pingpong")
                p_fear = ht_c["fear_u"].sample(dt * 1.20, loop_mode="pingpong")
                p_up = blend_poses(p_bal, p_fear, smoothstep(0.30, 0.85, u) * 0.65)
                pose = layer_upper_body(p_idle, p_up, hu_tao, weight=0.94)
                # Escalating teetering ankle wobble + tipping weight shift ON THE MOVING BELT (heels stay glued to belt stripe!)
                wob = math.sin(dt * 7.5) * (0.45 + 0.55 * u)
                tip_back = -18.0 * (u * u)
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "左足": (-20.0 - 4.0 * wob, 0.0, 0.0),
                        "左ひざ": (30.0 + 6.0 * wob, 0.0, 0.0),
                        "左足首": (-32.0, wob * 11.0, 0.0),
                        "右足": (-6.0 + 4.0 * wob, 0.0, 0.0),
                        "右ひざ": (18.0 - 6.0 * wob, 0.0, 0.0),
                        "右足首": (-34.0, -wob * 11.0, 0.0),
                        "上半身": (10.0 + tip_back, wob * 12.0, 0.0),
                        "左腕": (-14.0 * u + math.sin(dt * 11.0) * 24.0 * u, -26.0 * u, 0.0),
                        "右腕": (-14.0 * u - math.sin(dt * 11.5) * 24.0 * u, 26.0 * u, 0.0),
                        "頭": (14.0 * (1.0 - u), wob * 9.0, 0.0),
                    },
                    weight=1.0 - smoothstep(B1_WIPEOUT_T - 0.38, B1_WIPEOUT_T, t),
                )
                # Seamless blend right into real 120fps CMU `banana_peel_slip.bvh` pre-slip frame (local_t=1.25s = raw 2.65s!)
                w_to_slip = smoothstep(B1_WIPEOUT_T - 0.38, B1_WIPEOUT_T, t)
                if w_to_slip > 0.0:
                    pose = blend_poses(pose, ht_c["banana_slip"].sample(1.25, loop_mode="clamp"), w_to_slip)
                return {
                    "root_x": rx, "root_y": wob * 0.022 * (1.0 - w_to_slip), "root_z": belt_top_z(rx),
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "open_expressive",
                    "ground_mode": "feet", "surface_z_fn": belt_surface_fn,
                    "footwear": "high_heels",
                }

            elif t < B1_FALL_DONE_T:
                # 100% REAL 120FPS HUMAN `banana_peel_slip.bvh` WIPEOUT (raw 2.65s -> 4.10s)!
                # Front stiletto genuinely shoots forward/up into the air, body drops naturally under gravity
                # FLUSH onto her butt & back on the rubber belt with organic human leg motion (ZERO stiff planks, ZERO floating!)
                dt = t - B1_WIPEOUT_T
                dur_f = max(0.1, B1_FALL_DONE_T - B1_WIPEOUT_T)
                u = clamp(dt / dur_f, 0.0, 1.0)
                rx = lerp(B1_SLIP_START_X, B1_FALL_END_X, u * u)
                p_slip = ht_c["banana_slip"].sample(1.25 + dt * 1.00, loop_mode="clamp")
                # Pitch body cleanly to EXACT -belt_ang_deg right as her butt impacts the belt (raw t=3.20..3.65 -> dt=0.55..1.00)!
                pitch_slope = -belt_ang_deg * smoothstep(B1_WIPEOUT_T + 0.42, B1_WIPEOUT_T + 0.96, t)
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": belt_top_z(rx),
                    "yaw_deg": 90.0, "root_pitch_deg": pitch_slope,
                    "pose": p_slip, "hand_pose": "open_expressive",
                    "ground_mode": "fullbody", "surface_z_fn": belt_surface_fn,
                    "footwear": "high_heels",
                }

            elif t < B1_SLIDE_END_T:
                # NATURAL NEWTONIAN GRAVITY ASS-FIRST RAMP SLIDE -> SMALL THUD OFF APRON -> FLUSH MARBLE SIT!
                # Legs stay kicked playfully UP above the 20-deg ramp while sliding ass-first (ZERO heels snagging uphill belt & jacking butt off ramp!),
                # then smoothly settle into seated high-heel posture on the lobby floor so her butt stays 100% FLUSH!
                rx, bounce = ramp_sim["sample"](t)
                p_slip_end = ht_c["banana_slip"].sample(2.60 + (t - B1_FALL_DONE_T) * 0.60, loop_mode="clamp")
                p_sit = ht_c["sit_floor"].sample((t - B1_FALL_DONE_T) * 0.88, loop_mode="clamp")
                w_sit = smoothstep(B1_FALL_DONE_T, B1_APRON_EXIT_T + 0.15, t)
                pose = blend_poses(p_slip_end, p_sit, w_sit)
                on_ramp = smoothstep(belt_sx - 0.30, belt_sx + 0.22, rx)
                # Kick legs up cleanly during ramp slide & transition across crease, then settle into flush seated leg-lift!
                leg_lift = lerp(-14.0, -34.0, on_ramp)
                knee_bend = lerp(10.0, 18.0, on_ramp)
                ankle_flex = lerp(-22.0, -18.0, on_ramp)
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "左足": (leg_lift, 0.0, 0.0),
                        "右足": (leg_lift, 0.0, 0.0),
                        "左ひざ": (knee_bend, 0.0, 0.0),
                        "右ひざ": (knee_bend, 0.0, 0.0),
                        "左足首": (ankle_flex, 0.0, 0.0),
                        "右足首": (ankle_flex, 0.0, 0.0),
                    },
                    weight=w_sit,
                )
                pitch_slope = -belt_ang_deg * on_ramp
                yaw = lerp(90.0, 52.0, smoothstep(B1_APRON_EXIT_T, B1_SLIDE_END_T, t))
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": belt_top_z(rx) + bounce,
                    "yaw_deg": yaw, "root_pitch_deg": pitch_slope,
                    "pose": pose, "hand_pose": "open_expressive",
                    "ground_mode": "fullbody", "air_lift": bounce, "surface_z_fn": belt_surface_fn,
                    "footwear": "high_heels",
                }

            else:
                # FLUSH MARBLE LOBBY SIT (stays inside sit_on_ground's clean open-legged seated breath window -> ZERO leg-crossing,
                # BOTH butt (0.0cm) AND crimson heels rest cleanly flush on the marble floor — ZERO floating!)
                dt = t - B1_SLIDE_END_T
                sit_t = 1.72 + 0.24 * (1.0 - math.cos(dt * 1.45))
                pose = ht_c["sit_floor"].sample(sit_t, loop_mode="clamp")
                sway = math.sin(dt * 4.5) * 9.5
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {
                        "左足": (-14.0, 0.0, 0.0),
                        "右足": (-14.0, 0.0, 0.0),
                        "左ひざ": (10.0, 0.0, 0.0),
                        "右ひざ": (10.0, 0.0, 0.0),
                        "左足首": (-22.0, 0.0, 0.0),
                        "右足首": (-22.0, 0.0, 0.0),
                        "上半身": (4.0, sway * 0.4, 0.0),
                        "頭": (6.0, sway, -8.0),
                    },
                    weight=1.0,
                )
                return {
                    "root_x": B1_SIT_X, "root_y": 0.0, "root_z": 0.0,
                    "yaw_deg": 52.0, "pose": pose, "hand_pose": "relaxed",
                    "ground_mode": "fullbody", "surface_z_fn": flat_ground_surface_fn,
                    "footwear": "high_heels",
                }

        # ==================== BEATS 2-3: RIGID STAIRS -> BALLISTIC FORWARD TRIP & FLUSH MARBLE FACEPLANT ====================
        elif t < T_B4:
            if t < T_B3_STEP_OFF:
                sx, sz, _alpha, _zone = rigid_step_world_xz(STEP_RIGID_B23, t)
                p_idle = ht_c["idle2"].sample(max(0.0, t - t_b2) * 0.85, loop_mode="pingpong")
                if t < T_B3:
                    p_pr = ht_c["pride_u"].sample(max(0.0, t - t_b2) * 0.68, loop_mode="pingpong")
                    pose = layer_upper_body(p_idle, p_pr, hu_tao, weight=0.86)
                    nod_t0 = max(t_b2 + 2.0, t_b3 - 3.2)
                    nod = math.sin(clamp((t - nod_t0) / 2.2, 0.0, 1.0) * math.pi * 2.0) * 10.0 if nod_t0 <= t <= nod_t0 + 2.2 else 0.0
                    smug_yaw = math.sin(clamp((t - nod_t0) / 2.8, 0.0, 1.0) * math.pi) * (-24.0) if nod_t0 <= t <= nod_t0 + 2.8 else math.sin((t - t_b2) * 1.15) * 12.0
                    apply_additive_arm_rotations(
                        pose, hu_tao,
                        {"左足": (9.0, 0.0, 0.0), "右足": (-8.0, 0.0, 0.0), "頭": (-4.0 + nod, 0.0, smug_yaw)},
                        weight=1.0,
                    )
                else:
                    p_conf = ht_c["confusion_u"].sample(max(0.0, t - t_b3) * 0.65, loop_mode="pingpong")
                    p_rl = ht_c["realization_u"].sample(max(0.0, t - (T_B3_STEP_OFF - 4.0)) * 0.72, loop_mode="pingpong")
                    p_up = blend_poses(p_conf, p_rl, smoothstep(T_B3_STEP_OFF - 4.2, T_B3_STEP_OFF - 2.6, t))
                    pose = layer_upper_body(p_idle, p_up, hu_tao, weight=0.68)
                    w_look = smoothstep(T_B3_STEP_OFF - 4.8, T_B3_STEP_OFF - 2.0, t)
                    apply_additive_arm_rotations(
                        pose, hu_tao,
                        {"左足": (9.0, 0.0, 0.0), "右足": (-8.0, 0.0, 0.0), "頭": (18.0 * w_look, 0.0, 0.0), "上半身": (7.0 * w_look, 0.0, 0.0)},
                        weight=1.0,
                    )
                w_step = smoothstep(T_B3_STEP_OFF - 0.35, T_B3_STEP_OFF, t)
                if w_step > 0.0:
                    pose = blend_poses(pose, ht_c["walk"].sample(0.0, loop_mode="loop"), w_step)
                return {
                    "root_x": sx, "root_y": 0.0, "root_z": sz,
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "relaxed",
                    "ground_mode": "feet", "surface_z_fn": (lambda _x, _y, z_step=sz: z_step),
                    "footwear": "default",
                }

            elif t < T_B3_LAUNCH:
                dt = t - T_B3_STEP_OFF
                dur_st = max(0.1, T_B3_LAUNCH - T_B3_STEP_OFF)
                u = clamp(dt / dur_st, 0.0, 1.0)
                rx = lerp(b23_off_x, spec.X_COMB + 0.56, smoothstep(0.0, 1.0, u) * 0.45 + u * 0.55)
                rz = lerp(b23_off_z, spec.H_FLOOR, smoothstep(T_B3_STEP_OFF, T_B3_STEP_OFF + 0.38, t))
                p_walk = ht_c["walk"].sample(dt * 1.25, loop_mode="loop")
                p_stumble = ht_c["stumble"].sample(max(0.0, dt - 0.25) * 1.08, loop_mode="clamp")
                w_st = smoothstep(T_B3_STEP_OFF + 0.18, T_B3_STEP_OFF + 0.52, t)
                pose = blend_poses(p_walk, p_stumble, w_st)
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {"上半身": (14.0, 0.0, 0.0), "左腕": (-26.0, 0.0, -14.0), "右腕": (-26.0, 0.0, 14.0)},
                    weight=smoothstep(T_B3_STEP_OFF + 0.55, T_B3_LAUNCH, t),
                )
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": rz,
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "open_expressive",
                    "ground_mode": "feet", "surface_z_fn": (lambda _x, _y, z_cur=rz: z_cur),
                    "footwear": "default",
                }

            else:
                x_launch = spec.X_COMB + 0.56
                x_imp = spec.X_COMB + 1.06
                if t < T_B3_IMPACT:
                    dt_air = t - T_B3_LAUNCH
                    dur_air = max(0.1, T_B3_IMPACT - T_B3_LAUNCH)
                    u = clamp(dt_air / dur_air, 0.0, 1.0)
                    rx = lerp(x_launch, x_imp, u)
                    vz_toe = 0.5 * GRAVITY * dur_air
                    air_arc = max(0.0, vz_toe * dt_air - 0.5 * GRAVITY * dt_air * dt_air)
                    p_st_end = ht_c["stumble"].sample(max(0.0, T_B3_LAUNCH - T_B3_STEP_OFF - 0.25) * 1.08, loop_mode="clamp")
                    p_sprawl0 = ht_c["sprawl_fwd"].sample(0.0, loop_mode="clamp")
                    pose = blend_poses(p_st_end, p_sprawl0, u * u)
                    return {
                        "root_x": rx, "root_y": 0.0, "root_z": spec.H_FLOOR + air_arc,
                        "yaw_deg": 90.0, "pose": pose, "hand_pose": "open_expressive",
                        "ground_mode": "fullbody", "air_lift": air_arc,
                        "surface_z_fn": flat_upper_surface_fn, "footwear": "default",
                    }
                else:
                    # REALISTIC IMPACT & FLUSH MARBLE SPRAWL (slim body contact radii -> ZERO floating light gap under body!)
                    dt_imp = t - T_B3_IMPACT
                    v_skid0 = 1.12
                    a_skid = 0.17 * GRAVITY
                    t_skid_stop = v_skid0 / a_skid
                    dt_s = min(dt_imp, t_skid_stop)
                    rx = x_imp + v_skid0 * dt_s - 0.5 * a_skid * dt_s * dt_s
                    vz_b = 0.38  # Crisp, heavy realistic marble thud settle (~7mm rebound, NOT floaty!)
                    imp_b = max(0.0, vz_b * dt_imp - 0.5 * GRAVITY * dt_imp * dt_imp)
                    pose = ht_c["sprawl_fwd"].sample(dt_imp * 0.92, loop_mode="clamp")
                    w_groan = smoothstep(T_B3_IMPACT + 1.3, T_B3_IMPACT + 2.1, t)
                    if w_groan > 0.0:
                        gt = t - (T_B3_IMPACT + 1.3)
                        apply_additive_arm_rotations(
                            pose, hu_tao,
                            {"頭": (-14.0 + math.sin(gt * 3.6) * 6.0, math.sin(gt * 2.8) * 12.0, 0.0)},
                            weight=w_groan,
                        )
                    return {
                        "root_x": rx, "root_y": 0.0, "root_z": spec.H_FLOOR + imp_b,
                        "yaw_deg": 90.0, "pose": pose, "hand_pose": "open_expressive",
                        "ground_mode": "fullbody", "air_lift": imp_b,
                        "surface_z_fn": flat_upper_surface_fn, "footwear": "default",
                    }

        # ==================== BEATS 4-7A: HIDDEN ====================
        elif t < T_B7B:
            sx, sz, _ = modern_step_world_xz(STEP_COMB, t_b7b)
            return {
                "root_x": sx, "root_y": 0.0, "root_z": sz,
                "yaw_deg": 90.0, "pose": ht_c["idle2"].sample(0.0, loop_mode="clamp"),
                "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "footwear": "default",
            }

        # ==================== BEAT 7B: SILKY ZERO-CLIP 17-TOOTH STEEL COMB PLATE GLIDE! ====================
        elif t < T_B8:
            if t < T_COMB_GLIDE_START:
                # Calm poised glide riding ON `STEP_COMB` with flat soles dead-level on the grooved steel cleats!
                sx, sz, _ = modern_step_world_xz(STEP_COMB, t)
                dt = max(0.0, t - t_b7b)
                p_idle = ht_c["idle2"].sample(dt * 0.80, loop_mode="pingpong")
                p_ap = ht_c["approval_u"].sample(dt * 0.65, loop_mode="pingpong")
                pose = layer_upper_body(p_idle, p_ap, hu_tao, weight=0.60)
                # Side-by-side escalator riding stance with dead-flat soles so BOTH shoes glide up the 17 comb teeth in unison!
                for jn in ("左足", "左ひざ", "左足首", "右足", "右ひざ", "右足首"):
                    pb = hu_tao.find_bone(jn)
                    if pb and pb.name in pose.rotations:
                        del pose.rotations[pb.name]
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {"左足": (1.5, 0.0, 0.0), "左ひざ": (3.0, 0.0, 0.0), "左足首": (-4.5, 0.0, 0.0),
                     "右足": (-2.0, 0.0, 0.0), "右ひざ": (3.0, 0.0, 0.0), "右足首": (-1.0, 0.0, 0.0),
                     "頭": (15.0, 0.0, 0.0)},
                    weight=1.0,
                )
                return {
                    "root_x": sx, "root_y": 0.0, "root_z": sz,
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "relaxed",
                    "ground_mode": "feet",
                    "surface_z_fn": (lambda wx, _wy, z_s=sz: comb_surface_fn(wx, _wy) if wx >= spec.X_COMB - 0.116 else z_s),
                    "footwear": "default",
                }
            elif t < T_COMB_GLIDE_END:
                # STAGE 1: Smooth velocity-locked comb-tooth scoop & glide!
                # Both flat soles glide TOGETHER smoothly up the angled 17 chrome comb teeth (+1.8 cm) onto solid tile (ZERO clipping!)
                u = clamp((t - T_COMB_GLIDE_START) / max(0.1, T_COMB_GLIDE_END - T_COMB_GLIDE_START), 0.0, 1.0)
                rx = lerp(comb_start_x, COMB_GLIDE_END_X, u)
                dt = t - t_b7b
                p_idle = ht_c["idle2"].sample(dt * 0.80, loop_mode="pingpong")
                p_ap = ht_c["approval_u"].sample(dt * 0.65, loop_mode="pingpong")
                pose = layer_upper_body(p_idle, p_ap, hu_tao, weight=0.60)
                for jn in ("左足", "左ひざ", "左足首", "右足", "右ひざ", "右足首"):
                    pb = hu_tao.find_bone(jn)
                    if pb and pb.name in pose.rotations:
                        del pose.rotations[pb.name]
                apply_additive_arm_rotations(
                    pose, hu_tao,
                    {"左足": (1.5, 0.0, 0.0), "左ひざ": (3.0, 0.0, 0.0), "左足首": (-4.5, 0.0, 0.0),
                     "右足": (-2.0, 0.0, 0.0), "右ひざ": (3.0, 0.0, 0.0), "右足首": (-1.0, 0.0, 0.0),
                     "頭": (lerp(15.0, 4.0, u), 0.0, 0.0)},
                    weight=1.0,
                )
                # Smooth blend into first natural walking stride in last 0.25s once BOTH shoes are solidly past the comb lip!
                w_walk0 = smoothstep(T_COMB_GLIDE_END - 0.25, T_COMB_GLIDE_END, t)
                if w_walk0 > 0.0:
                    pose = blend_poses(pose, ht_c["walk"].sample(0.0, loop_mode="loop"), w_walk0)
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": comb_surface_fn(rx, 0.0),
                    "yaw_deg": 90.0, "pose": pose, "hand_pose": "relaxed",
                    "ground_mode": "feet", "surface_z_fn": comb_surface_fn, "footwear": "default",
                }
            elif t < T_COMB_STRIDE_END:
                # STAGE 2: Crisp, grounded, zero-skate natural walking stride onto mezzanine & turn to camera!
                u = clamp((t - T_COMB_GLIDE_END) / max(0.1, T_COMB_STRIDE_END - T_COMB_GLIDE_END), 0.0, 1.0)
                u_pos = smoothstep(0.0, 1.0, u) * 0.28 + u * 0.72
                rx = lerp(COMB_GLIDE_END_X, spec.X_COMB + 0.94, u_pos)
                walk_phase = max(0.0, (rx - COMB_GLIDE_END_X) / WALK_CASUAL_SPEED_MPS)
                p_walk = ht_c["walk"].sample(walk_phase, loop_mode="loop", loop_fade_sec=0.22)
                p_relief = layer_upper_body(
                    ht_c["idle2"].sample(t - T_COMB_GLIDE_END, loop_mode="pingpong"),
                    ht_c["relief_u"].sample(max(0.0, t - T_COMB_GLIDE_END) * 0.85, loop_mode="pingpong"),
                    hu_tao,
                    weight=0.88,
                )
                w_stop = smoothstep(T_COMB_STRIDE_END - 0.52, T_COMB_STRIDE_END, t)
                pose = blend_poses(p_walk, p_relief, w_stop)
                yaw = lerp(90.0, 10.0, smoothstep(T_COMB_GLIDE_END + 0.25, T_COMB_STRIDE_END, t))
                return {
                    "root_x": rx, "root_y": 0.0, "root_z": spec.H_FLOOR,
                    "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed",
                    "ground_mode": "feet", "surface_z_fn": comb_surface_fn, "footwear": "default",
                }
            else:
                dt = t - T_COMB_STRIDE_END
                p_idle = ht_c["idle2"].sample(dt * 0.85, loop_mode="pingpong")
                p_rel = ht_c["relief_u"].sample(1.0 + dt * 0.75, loop_mode="pingpong")
                p_pr = ht_c["pride_u"].sample(dt * 0.82, loop_mode="pingpong")
                p_up = blend_poses(p_rel, p_pr, smoothstep(T_COMB_STRIDE_END, T_COMB_STRIDE_END + 0.90, t))
                pose = layer_upper_body(p_idle, p_up, hu_tao, weight=0.90)
                return {
                    "root_x": spec.X_COMB + 0.94, "root_y": 0.0, "root_z": spec.H_FLOOR,
                    "yaw_deg": 10.0, "pose": pose, "hand_pose": "open_expressive",
                    "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "footwear": "default",
                }

        # ==================== BEAT 8: JOYFUL SUNLIT MALL FINALE ====================
        else:
            dt = t - t_b8
            p_idle = ht_c["idle2"].sample(dt * 0.85, loop_mode="pingpong")
            p_pr = ht_c["pride_u"].sample(dt * 0.72, loop_mode="pingpong")
            p_joy = ht_c["joy2_u"].sample(max(0.0, dt - 3.2) * 0.82, loop_mode="pingpong")
            p_up = blend_poses(p_pr, p_joy, smoothstep(t_b8 + 3.2, t_b8 + 4.4, t))
            pose = layer_upper_body(p_idle, p_up, hu_tao, weight=0.92)
            return {
                "root_x": spec.X_COMB + 0.88, "root_y": 0.05, "root_z": spec.H_FLOOR,
                "yaw_deg": 8.0, "pose": pose, "hand_pose": "open_expressive",
                "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn, "footwear": "default",
            }

    hu_tao_tracks: dict[str, dict[int, Vector]] = {}
    if ht_ranges:
        bake_composed_character(
            hu_tao, fps, duration, hu_tao_eval, "HuTao",
            scene_cut_secs=cuts,
            track_bones=["頭", "右足首", "右足先EX", "右つま先"],
            out_tracks=hu_tao_tracks,
            frame_ranges=ht_ranges,
        )

    # High-impact expressive anime faces synced cleanly to every comedic beat!
    ht_exprs = [
        (0.00, "playful_grin", True),
        (B1_RIDE_T0 + 2.2, "wink_proud", False),
        (B1_ANKLE_WOB_T - 0.6, "curious", False),
        (B1_ANKLE_WOB_T + 1.0, "shock", False),
        (B1_SKID_T0, "panic", False),
        (B1_WIPEOUT_T, "shock_extreme", False),
        (B1_WIPEOUT_T + 0.55, "panic", False),
        (B1_SLIDE_END_T - 0.10, "dizzy", False),
        (t_b2, "playful_grin", True),
        (max(t_b2 + 2.0, t_b3 - 3.4), "wink_proud", False),
        (t_b3, "curious", True),
        (T_B3_STEP_OFF - 2.2, "shock", False),
        (T_B3_STEP_OFF, "panic", False),
        (T_B3_LAUNCH, "shock_extreme", False),
        (T_B3_IMPACT + 0.35, "dizzy", False),
        (t_b7b, "curious", True),
        (T_COMB_GLIDE_START + 0.6, "playful_grin", False),
        (T_COMB_STRIDE_END - 0.2, "wink_proud", False),
        (t_b8 - 1.2, "tehepero", False),
        (t_b8, "wink_proud", True),
        (t_b8 + 3.6, "laugh_joy", False),
    ]
    for sec, expr, stepped in ht_exprs:
        if 0.0 <= sec <= duration:
            hu_tao.set_expression(expr, _f(sec, fps), fade_frames=max(2, int(0.14 * fps)), stepped=stepped)
    hu_tao.add_auto_blinks(1, _f(duration, fps), interval_frames=max(24, int(3.2 * fps)))

    # Keyframe Hu Tao's footwear toggle cleanly (High Heels in Beat 1 -> Default Loafers from Beat 2 onward!)
    hu_tao.set_footwear("high_heels", frame=1)
    hu_tao.set_footwear("default", frame=F_B2)

    _set_root_visible_keyframe(hu_tao, True, 1)
    _set_root_visible_keyframe(hu_tao, False, F_B4)
    _set_root_visible_keyframe(hu_tao, True, F_B7B)

    # ---------------- 6. BAREFOOT HU TAO (BEAT 7A: ZERO-CLIP PINCH + ZERO-LEG-CLIP HILARIOUS ONE-FOOT HOP!) ----------------
    _BF_LEG_BONES = ("左足", "左ひざ", "左足首", "右足", "右ひざ", "右足首")

    def _clear_bf_legs(pose_sample) -> None:
        for jn in _BF_LEG_BONES:
            pb = hu_tao_bf.find_bone(jn)
            if pb and pb.name in pose_sample.rotations:
                del pose_sample.rotations[pb.name]

    def barefoot_eval(t: float) -> dict:
        if t < T_TOE_PINCH:
            t_s = clamp(t, t_b7a, T_TOE_PINCH)
            sx, sz, _ = modern_step_world_xz(STEP_BAREFOOT, t_s)
            rx = sx + BF_ROOT_OFFSET_X
            dt = max(0.0, t_s - t_b7a)
            p_idle = bf_c["idle2"].sample(dt * 0.80, loop_mode="pingpong")
            p_adm = bf_c["admiration_u"].sample(dt * 0.55, loop_mode="pingpong")
            w_jam = smoothstep(T_TOE_PINCH - 0.42, T_TOE_PINCH, t_s)
            pose = layer_upper_body(p_idle, p_adm, hu_tao_bf, weight=0.60 * (1.0 - w_jam))
            _clear_bf_legs(pose)
            smp_cur = spec.sample_gold(STEP_BAREFOOT * spec.STEP_PITCH + travel_at(t_s))
            step_pitch_deg = -math.degrees(smp_cur["phi"])
            apply_additive_arm_rotations(
                pose, hu_tao_bf,
                {
                    "左足": (8.0 + 2.0 * w_jam, 0.0, 0.0),
                    "左ひざ": (16.0, 0.0, 0.0),
                    "左足首": (-10.0, 0.0, 0.0),
                    "右足": (-10.0, 0.0, 0.0),
                    "右ひざ": (6.0, 0.0, 0.0),
                    "右足首": (4.0 + step_pitch_deg, 0.0, 0.0),
                    "上半身": (16.0 * w_jam, 0.0, 0.0),
                    "頭": (lerp(-6.0, 38.0, w_jam), 0.0, math.sin(dt * 0.9) * 14.0 * (1.0 - w_jam)),
                    "左腕": (0.0, -22.0 * w_jam, 18.0 * w_jam),
                    "右腕": (0.0, 22.0 * w_jam, -18.0 * w_jam),
                },
                weight=1.0,
            )
            return {
                "root_x": rx, "root_y": 0.0, "root_z": sz,
                "yaw_deg": 90.0, "pose": pose, "hand_pose": "open_expressive" if w_jam > 0.35 else "relaxed",
                "ground_mode": "feet",
                "surface_z_fn": (lambda wx, _wy, ts=t_s: modern_step_surface_z_at(STEP_BAREFOOT, ts, wx)),
            }

        elif t < T_TOE_HOLD_END:
            # 0.26s COMEDIC AGONY JAM FREEZE + VIOLENT PAIN SHUDDER!
            u_h = clamp((t - T_TOE_PINCH) / max(0.05, T_TOE_HOLD_END - T_TOE_PINCH), 0.0, 1.0)
            p_hold = bf_c["idle2"].sample((T_TOE_PINCH - t_b7a) * 0.80, loop_mode="pingpong")
            _clear_bf_legs(p_hold)
            smp_p = spec.sample_gold(STEP_BAREFOOT * spec.STEP_PITCH + travel_at(T_TOE_PINCH))
            step_pitch_deg = -math.degrees(smp_p["phi"])
            shudder = math.sin(u_h * math.pi * 7.0) * 6.5
            apply_additive_arm_rotations(
                p_hold, hu_tao_bf,
                {
                    "左足": (10.0, 0.0, 0.0),
                    "左ひざ": (16.0 + 6.0 * u_h, 0.0, 0.0),
                    "左足首": (-10.0, 0.0, 0.0),
                    "右足": (-10.0, 0.0, 0.0),
                    "右ひざ": (6.0, 0.0, 0.0),
                    "右足首": (4.0 + step_pitch_deg, 0.0, 0.0),
                    "上半身": (16.0 - 6.0 * u_h, shudder, 0.0),
                    "頭": (38.0, shudder * 1.1, 0.0),
                    "左腕": (0.0, -34.0, 26.0),
                    "右腕": (0.0, 34.0, -26.0),
                    "左ひじ": (0.0, -16.0, 28.0),
                    "右ひじ": (0.0, 16.0, -28.0),
                },
                weight=1.0,
            )
            return {
                "root_x": bf_pinch_rx, "root_y": 0.0, "root_z": bf_pinch_mid_z,
                "yaw_deg": 90.0, "pose": p_hold, "hand_pose": "open_expressive",
                "ground_mode": "feet",
                "surface_z_fn": (lambda wx, _wy: modern_step_surface_z_at(STEP_BAREFOOT, T_TOE_PINCH, wx)),
            }

        elif t < T_TOE_YANK:
            # 0.24s BACKWARD EXTRACTION (-X) cleanly OUT from under yellow lip!
            u_y = clamp((t - T_TOE_HOLD_END) / max(0.05, T_TOE_YANK - T_TOE_HOLD_END), 0.0, 1.0)
            p_prev = bf_c["idle2"].sample((T_TOE_PINCH - t_b7a) * 0.80, loop_mode="pingpong")
            _clear_bf_legs(p_prev)
            smp_p = spec.sample_gold(STEP_BAREFOOT * spec.STEP_PITCH + travel_at(T_TOE_PINCH))
            step_pitch_deg = -math.degrees(smp_p["phi"])
            u_back = smoothstep(0.0, 0.72, u_y)
            u_crouch = smoothstep(0.60, 1.0, u_y)
            apply_additive_arm_rotations(
                p_prev, hu_tao_bf,
                {
                    "左足": (lerp(10.0, -10.0, u_crouch), 0.0, 0.0),
                    "左ひざ": (lerp(22.0, 34.0, u_crouch), 0.0, 0.0),
                    "左足首": (lerp(-10.0, -16.0, u_crouch), 0.0, 0.0),
                    "右足": (lerp(-10.0, 10.0, u_back), 14.0 * u_crouch, 0.0),
                    "右ひざ": (lerp(6.0, 26.0, u_crouch), 0.0, 0.0),
                    "右足首": (lerp(4.0 + step_pitch_deg, 12.0, u_back), 0.0, 0.0),
                    "上半身": (lerp(10.0, -6.0, u_back), 0.0, 0.0),
                    "頭": (lerp(38.0, 8.0, u_back), 0.0, 0.0),
                    "左腕": (0.0, -32.0, 22.0),
                    "右腕": (0.0, 32.0, -22.0),
                    "左ひじ": (0.0, -18.0, 26.0),
                    "右ひじ": (0.0, 18.0, -26.0),
                },
                weight=1.0,
            )
            rx = lerp(bf_pinch_rx, bf_pinch_rx - 0.12, u_back)
            return {
                "root_x": rx, "root_y": 0.0, "root_z": bf_pinch_mid_z,
                "yaw_deg": lerp(90.0, 70.0, u_crouch), "pose": p_prev, "hand_pose": "open_expressive",
                "ground_mode": "feet",
                "surface_z_fn": (lambda wx, _wy: modern_step_surface_z_at(STEP_BAREFOOT, T_TOE_PINCH, wx)),
            }

        elif t < T_HOP_LAND:
            # 0.34s CRISP NEWTONIAN RECOIL HOP onto 2nd-floor marble with ZERO LEG CLIPPING!
            dt_h = clamp(t - T_TOE_YANK, 0.0, T_HOP_LAND - T_TOE_YANK)
            dur_h = max(0.1, T_HOP_LAND - T_TOE_YANK)
            u = dt_h / dur_h
            vz0 = 0.5 * GRAVITY * dur_h
            arc_z = max(0.0, vz0 * dt_h - 0.5 * GRAVITY * dt_h * dt_h)
            rx = lerp(bf_pinch_rx - 0.14, spec.X_COMB + 0.92, u)
            z_base = lerp(bf_pinch_mid_z, spec.H_FLOOR, smoothstep(0.0, 0.60, u))
            p_hop0 = bf_c["hop"].sample(0.0, loop_mode="loop", loop_fade_sec=0.25)
            # Clear mocap right-leg adduction & pose raised sore right leg cleanly OUTWARD & FORWARD (+18 deg clear of left leg!)
            for jn in ("右足", "右ひざ", "右足首"):
                pb = hu_tao_bf.find_bone(jn)
                if pb and pb.name in p_hop0.rotations:
                    del p_hop0.rotations[pb.name]
            apply_additive_arm_rotations(
                p_hop0, hu_tao_bf,
                {
                    "右足": (-46.0, 22.0, -14.0),   # Lifted FORWARD + clearly ABDUCTED OUTWARD (-X) -> ZERO leg clipping!
                    "右ひざ": (72.0, 0.0, 0.0),      # Knee bent cleanly holding sore foot up in front-right!
                    "右足首": (-18.0, 0.0, 0.0),
                    "左腕": (0.0, -34.0, 22.0),
                    "右腕": (26.0, 12.0, -10.0),     # Right hand reaching frantically down toward sore raised foot!
                    "左ひじ": (0.0, -18.0, 26.0),
                    "右ひじ": (0.0, 20.0, -28.0),
                },
                weight=1.0,
            )
            return {
                "root_x": rx, "root_y": 0.0, "root_z": z_base + arc_z,
                "yaw_deg": lerp(70.0, 14.0, smoothstep(0.0, 1.0, u)), "pose": p_hop0, "hand_pose": "open_expressive",
                "ground_mode": "feet", "air_lift": arc_z,
                "surface_z_fn": (lambda _wx, _wy, zb=z_base: zb),
            }

        else:
            # HILARIOUS ZERO-CLIP ONE-FOOT AGONY HOP!
            # Standing left leg runs real CMU `hop_one_foot.bvh`; raised sore right leg is held clearly UP & OUTWARD
            # (`ry=+24 deg` abduction!) while right hand reaches down clutching toward her throbbing bare toes & left arm flails!
            dt = t - T_HOP_LAND
            pose = bf_c["hop"].sample(dt * 1.15, loop_mode="loop", loop_fade_sec=0.25)
            for jn in ("右足", "右ひざ", "右足首"):
                pb = hu_tao_bf.find_bone(jn)
                if pb and pb.name in pose.rotations:
                    del pose.rotations[pb.name]
            hop_bob = math.sin(dt * 11.5)
            wince_roll = math.sin(dt * 10.2) * 14.0
            wave_arm = math.sin(dt * 9.5) * 18.0
            apply_additive_arm_rotations(
                pose, hu_tao_bf,
                {
                    # Hurt right leg bent up in front-right (`~22cm` clear of standing left leg -> ZERO clipping!)
                    # while right hand reaches FORWARD & DOWN (`rx < 0`) clutching toward her sore bare foot & head stays UP showing `><` face!
                    "右足": (-64.0 + hop_bob * 9.0, 20.0, -14.0),
                    "右ひざ": (96.0 - hop_bob * 12.0, 0.0, 0.0),
                    "右足首": (-22.0 + hop_bob * 14.0, 0.0, 0.0),
                    "左腕": (-16.0 + math.cos(dt * 9.5) * 18.0, -42.0 + wave_arm, 22.0),
                    "右腕": (-38.0 + hop_bob * 8.0, 26.0, -4.0),
                    "左ひじ": (-12.0, -16.0, 28.0),
                    "右ひじ": (-38.0, 8.0, -14.0),
                    "上半身": (10.0 + hop_bob * 6.0, -5.0 + wince_roll * 0.45, 0.0),
                    "頭": (-5.0 + hop_bob * 6.0, wince_roll, 4.0),
                },
                weight=1.0,
            )
            return {
                "root_x": spec.X_COMB + 0.90 + math.sin(dt * 3.6) * 0.06, "root_y": 0.0, "root_z": spec.H_FLOOR,
                "yaw_deg": 12.0 + math.sin(dt * 4.2) * 8.0,
                "pose": pose, "hand_pose": "open_expressive",
                "ground_mode": "feet", "use_clip_air": True,
                "surface_z_fn": flat_upper_surface_fn,
            }

    bf_tracks: dict[str, dict[int, Vector]] = {}
    if bf_ranges:
        bake_composed_character(
            hu_tao_bf, fps, duration, barefoot_eval, "HuTaoBarefoot",
            scene_cut_secs=cuts,
            track_bones=["右足首", "右足先EX", "右つま先"],
            out_tracks=bf_tracks,
            frame_ranges=bf_ranges,
        )
    # HILARIOUS OVER-THE-TOP ANIME AGONY SEQUENCE (`playful_grin` -> `shock_extreme` -> sustained screaming `><` `agony_wince`!)
    hu_tao_bf.set_expression("playful_grin", F_B7A, stepped=True)
    hu_tao_bf.set_expression("shock_extreme", _f(T_TOE_PINCH - 0.25, fps), fade_frames=2)
    hu_tao_bf.set_expression("agony_wince", _f(T_TOE_HOLD_END, fps), fade_frames=2)
    _set_root_visible_keyframe(hu_tao_bf, False, 1)
    _set_root_visible_keyframe(hu_tao_bf, True, F_B7A)
    _set_root_visible_keyframe(hu_tao_bf, False, F_B7B)

    # ---------------- 7. SUPER-EXPRESSIVE REACTIVE BACKGROUND MALL SHOPPERS ----------------
    # Belle strolls LEFTWARD along the open sunlit promenade (`x=+3.80 -> -2.42, y=1.50`), 100% clear of MallFountain, MallBench, columns & belt!
    B1_BELLE_STOP_T = min(B1_ANKLE_WOB_T - 1.0, 11.5)
    BELLE_B1_START_X = 3.80
    BELLE_B1_X = -2.42
    BELLE_B1_Y = 1.50

    def belle_eval(t: float) -> dict:
        if t < B1_BELLE_STOP_T:
            u = t / max(0.1, B1_BELLE_STOP_T)
            u_pos = smoothstep(0.0, 1.0, u) * 0.22 + u * 0.78
            rx = lerp(BELLE_B1_START_X, BELLE_B1_X, u_pos)
            walk_phase = abs(rx - BELLE_B1_START_X) / WALK_CASUAL_SPEED_MPS
            p_walk = belle_c["walk"].sample(walk_phase, loop_mode="loop", loop_fade_sec=0.22)
            p_st = layer_upper_body(
                belle_c["idle2"].sample(t * 0.80, loop_mode="pingpong"),
                belle_c["confusion_u"].sample(t * 0.65, loop_mode="pingpong"),
                belle, weight=0.78,
            )
            w_stop = smoothstep(B1_BELLE_STOP_T - 0.95, B1_BELLE_STOP_T, t)
            pose = blend_poses(p_walk, p_st, w_stop)
            # Smoothly turn from walking left (-90 deg) through front (0 deg) toward Hu Tao on the ramp (+42 deg)!
            ht_stop = _hu_tao_b1_world_target(B1_BELLE_STOP_T)
            stop_yaw = clamp(math.degrees(math.atan2(float(ht_stop.x) - BELLE_B1_X, -(float(ht_stop.y) - BELLE_B1_Y))), -44.0, 48.0)
            yaw = lerp(-90.0, stop_yaw, smoothstep(B1_BELLE_STOP_T - 1.25, B1_BELLE_STOP_T, t))
            return {"root_x": rx, "root_y": BELLE_B1_Y, "root_z": 0.0, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn}
        elif t < T_B2:
            # MATHEMATICALLY EXACT 3D GAZE & INDEX-FINGER POINTING AT HU TAO!!
            # Tracks Hu Tao across the ramp -> gasps in shock at wipeout -> bends forward & points straight at dizzy Hu Tao laughing!
            p_idle = belle_c["idle2"].sample(t * 0.85, loop_mode="pingpong")
            p_conf = belle_c["confusion_u"].sample((t - B1_BELLE_STOP_T) * 0.65, loop_mode="pingpong")
            p_surp = belle_c["surprise2_u"].sample(max(0.0, t - B1_WIPEOUT_T + 0.15) * 0.85, loop_mode="pingpong")
            p_amus = belle_c["amusement_u"].sample(max(0.0, t - B1_APRON_EXIT_T) * 0.85, loop_mode="pingpong")
            p_up = blend_poses(p_conf, p_surp, smoothstep(B1_WIPEOUT_T - 0.25, B1_WIPEOUT_T + 0.25, t))
            p_up = blend_poses(p_up, p_amus, smoothstep(B1_APRON_EXIT_T - 0.1, B1_APRON_EXIT_T + 0.45, t))
            pose = layer_upper_body(p_idle, p_up, belle, weight=0.88)

            ht_tgt = _hu_tao_b1_world_target(t)
            dx_ht = float(ht_tgt.x) - BELLE_B1_X
            dy_ht = float(ht_tgt.y) - BELLE_B1_Y
            # Turn body squarely toward Hu Tao (0 deg = facing -Y, -43 deg = facing Hu Tao sitting at (-3.82, 0)!)
            target_yaw = math.degrees(math.atan2(dx_ht, -dy_ht))
            yaw = clamp(target_yaw, -50.0, 48.0)

            w_laugh = smoothstep(B1_APRON_EXIT_T, B1_SLIDE_END_T - 0.05, t)
            laugh_bob = math.sin(t * 14.0) * 5.5 * w_laugh
            # Lean forward laughing & clutch belly/hip with left hand while right arm & head are laser-locked onto Hu Tao!
            apply_additive_arm_rotations(
                pose, belle,
                {
                    "上半身": (12.0 * w_laugh + laugh_bob * 0.55, 0.0, 0.0),
                    "左腕": (-22.0 * w_laugh, -18.0 * w_laugh, -22.0 * w_laugh),
                    "左ひじ": (-48.0 * w_laugh, 0.0, 0.0),
                },
                weight=1.0,
            )
            aim_character_look_and_point(
                pose, belle, Vector((BELLE_B1_X, BELLE_B1_Y, 0.0)), yaw, ht_tgt,
                look_weight=1.0,
                point_side="R",
                point_weight=w_laugh,
            )
            return {
                "root_x": BELLE_B1_X, "root_y": BELLE_B1_Y, "root_z": 0.0,
                "yaw_deg": yaw, "pose": pose,
                "hand_pose": "point_right" if w_laugh > 0.35 else "open_expressive",
                "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn,
            }
        else:
            # Beat 2 promenade walk cleanly at y = 1.85 (93cm clear in front of MallCol_3.0 & 123cm behind escalator!)
            dt = max(0.0, t - t_b2)
            rx = -1.60 + dt * 0.86
            walk_phase = (rx - (-1.60)) / WALK_CASUAL_SPEED_MPS
            pose = belle_c["walk"].sample(walk_phase, loop_mode="loop", loop_fade_sec=0.22)
            return {"root_x": rx, "root_y": 1.85, "root_z": 0.0, "yaw_deg": 90.0, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn}

    if belle_ranges:
        bake_composed_character(belle, fps, duration, belle_eval, "Belle", scene_cut_secs=cuts, frame_ranges=belle_ranges)
    belle.set_expression("playful_grin", 1, stepped=True)
    belle.set_expression("curious", _f(B1_BELLE_STOP_T, fps), fade_frames=5)
    belle.set_expression("gasp_shock", _f(B1_WIPEOUT_T - 0.10, fps), fade_frames=3)
    belle.set_expression("mock_laugh", _f(B1_APRON_EXIT_T + 0.10, fps), fade_frames=4)
    belle.set_expression("playful_grin", F_B2, stepped=True)
    _set_root_visible_keyframe(belle, True, 1)
    _set_root_visible_keyframe(belle, False, F_B3)

    T_FUR_STOP = min(T_B3_STEP_OFF - 2.0, t_b3 + 5.8)

    def furina_eval(t: float) -> dict:
        if t < T_B3:
            return {"root_x": spec.X_COMB + 5.2, "root_y": 0.95, "root_z": spec.H_FLOOR, "yaw_deg": -90.0, "pose": fur_c["idle2"].sample(0.0, loop_mode="clamp"), "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn}
        elif t < T_FUR_STOP:
            u = (t - t_b3) / max(0.1, T_FUR_STOP - t_b3)
            u_pos = smoothstep(0.0, 1.0, u) * 0.22 + u * 0.78
            rx = lerp(spec.X_COMB + 4.45, spec.X_COMB + 2.28, u_pos)
            walk_phase = abs(rx - (spec.X_COMB + 4.45)) / WALK_CASUAL_SPEED_MPS
            p_walk = fur_c["walk"].sample(walk_phase, loop_mode="loop", loop_fade_sec=0.22)
            p_st = layer_upper_body(
                fur_c["idle2"].sample(t * 0.80, loop_mode="pingpong"),
                fur_c["confusion_u"].sample(t * 0.65, loop_mode="pingpong"),
                furina, weight=0.78,
            )
            w_stop = smoothstep(T_FUR_STOP - 0.95, T_FUR_STOP, t)
            pose = blend_poses(p_walk, p_st, w_stop)
            yaw = lerp(-90.0, -56.0, smoothstep(T_FUR_STOP - 1.05, T_FUR_STOP, t))
            return {"root_x": rx, "root_y": 0.95, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn}
        elif t < T_B4:
            # MATHEMATICALLY EXACT 3D GAZE & INDEX-FINGER POINTING AT FACEPLANTED HU TAO!!
            # Tracks Hu Tao tripping -> gasps in shock -> leans forward staring straight DOWN at Hu Tao & points straight at her laughing!
            p_idle = fur_c["idle2"].sample(t * 0.84, loop_mode="pingpong")
            p_conf = fur_c["confusion_u"].sample((t - T_FUR_STOP) * 0.65, loop_mode="pingpong")
            p_surp = fur_c["surprise2_u"].sample(max(0.0, t - T_B3_LAUNCH + 0.15) * 0.85, loop_mode="pingpong")
            p_amus = fur_c["amusement_u"].sample(max(0.0, t - T_B3_IMPACT - 0.5) * 0.86, loop_mode="pingpong")
            p_up = blend_poses(p_conf, p_surp, smoothstep(T_B3_LAUNCH - 0.20, T_B3_LAUNCH + 0.25, t))
            p_up = blend_poses(p_up, p_amus, smoothstep(T_B3_IMPACT + 0.45, T_B3_IMPACT + 1.05, t))
            pose = layer_upper_body(p_idle, p_up, furina, weight=0.88)

            # Exact 3D world position of Hu Tao during Beat 3 trip & marble faceplant!
            fur_x, fur_y = spec.X_COMB + 2.28, 0.95
            if t < T_B3_STEP_OFF:
                ht3_x, ht3_z, _, _ = rigid_step_world_xz(STEP_RIGID_B23, t)
                ht3_tgt = Vector((ht3_x, 0.0, ht3_z + 1.15))
            elif t < T_B3_LAUNCH:
                u3 = clamp((t - T_B3_STEP_OFF) / max(0.1, T_B3_LAUNCH - T_B3_STEP_OFF), 0.0, 1.0)
                ht3_x = lerp(b23_off_x, spec.X_COMB + 0.56, u3)
                ht3_tgt = Vector((ht3_x, 0.0, spec.H_FLOOR + 1.05))
            elif t < T_B3_IMPACT:
                u3 = clamp((t - T_B3_LAUNCH) / max(0.1, T_B3_IMPACT - T_B3_LAUNCH), 0.0, 1.0)
                ht3_x = lerp(spec.X_COMB + 0.56, spec.X_COMB + 1.06, u3)
                ht3_tgt = Vector((ht3_x, 0.0, spec.H_FLOOR + lerp(0.95, 0.28, u3)))
            else:
                dt_i = t - T_B3_IMPACT
                dt_s = min(dt_i, 1.12 / (0.17 * GRAVITY))
                ht3_x = (spec.X_COMB + 1.06) + 1.12 * dt_s - 0.5 * (0.17 * GRAVITY) * dt_s * dt_s
                ht3_tgt = Vector((ht3_x + 0.24, 0.0, spec.H_FLOOR + 0.22))

            dx_f = float(ht3_tgt.x) - fur_x
            dy_f = float(ht3_tgt.y) - fur_y
            yaw_aim = clamp(math.degrees(math.atan2(dx_f, -dy_f)), -62.0, -28.0)

            w_shk = smoothstep(T_B3_LAUNCH - 0.1, T_B3_IMPACT + 0.2, t)
            w_laugh = smoothstep(T_B3_IMPACT + 0.45, T_B3_IMPACT + 1.05, t)
            laugh_bob = math.sin(t * 13.5) * 5.5 * w_laugh
            apply_additive_arm_rotations(
                pose, furina,
                {
                    "上半身": (10.0 * w_laugh - 8.0 * w_shk * (1.0 - w_laugh) + laugh_bob * 0.55, 0.0, 0.0),
                    # Left hand tucked neatly on hip/belly while FRONT (camera-facing) RIGHT arm points laser-straight at Hu Tao!
                    "左腕": (-16.0 * w_laugh, -18.0 * w_laugh, -20.0 * w_laugh),
                    "左ひじ": (-48.0 * w_laugh, 0.0, 0.0),
                },
                weight=1.0,
            )
            # Aim gaze slightly toward Hu Tao's head (+0.28m) so Furina looks straight at Hu Tao with laughing eyes clearly visible!
            aim_character_look_and_point(
                pose, furina, Vector((fur_x, fur_y, spec.H_FLOOR)), yaw_aim, ht3_tgt + Vector((0.0, 0.0, 0.22)),
                look_weight=1.0,
                point_side=None,
                point_weight=0.0,
            )
            aim_character_look_and_point(
                pose, furina, Vector((fur_x, fur_y, spec.H_FLOOR)), yaw_aim, ht3_tgt,
                look_weight=0.0,
                point_side="R",
                point_weight=w_laugh,
            )
            return {
                "root_x": fur_x, "root_y": fur_y, "root_z": spec.H_FLOOR,
                "yaw_deg": yaw_aim, "pose": pose,
                "hand_pose": "point_right" if w_laugh > 0.35 else "open_expressive",
                "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn,
            }
        elif t < t_b4 + 9.5:
            dt = max(0.0, t - t_b4)
            rx = (spec.X_COMB + 2.65) + dt * 0.82
            walk_phase = (rx - (spec.X_COMB + 2.65)) / WALK_CASUAL_SPEED_MPS
            pose = fur_c["walk"].sample(walk_phase, loop_mode="loop", loop_fade_sec=0.22)
            return {"root_x": rx, "root_y": 1.45, "root_z": spec.H_FLOOR, "yaw_deg": 90.0, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn}
        elif t < T_B8:
            return {"root_x": spec.X_COMB + 4.30, "root_y": 0.45, "root_z": spec.H_FLOOR, "yaw_deg": -90.0, "pose": fur_c["idle2"].sample(0.0, loop_mode="clamp"), "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn}
        elif t < t_b8 + 4.4:
            u = (t - t_b8) / 4.4
            u_pos = smoothstep(0.0, 1.0, u) * 0.22 + u * 0.78
            rx = lerp(spec.X_COMB + 4.15, spec.X_COMB + 1.62, u_pos)
            walk_phase = abs(rx - (spec.X_COMB + 4.15)) / WALK_CASUAL_SPEED_MPS
            p_walk = fur_c["walk"].sample(walk_phase, loop_mode="loop", loop_fade_sec=0.22)
            p_ap = layer_upper_body(
                fur_c["idle2"].sample(t - t_b8, loop_mode="pingpong"),
                fur_c["approval_u"].sample(max(0.0, t - t_b8 - 3.0) * 0.72, loop_mode="pingpong"),
                furina, weight=0.86,
            )
            w_stop = smoothstep(t_b8 + 3.4, t_b8 + 4.4, t)
            pose = blend_poses(p_walk, p_ap, w_stop)
            yaw = lerp(-90.0, -14.0, smoothstep(t_b8 + 3.2, t_b8 + 4.4, t))
            return {"root_x": rx, "root_y": 0.42, "root_z": spec.H_FLOOR, "yaw_deg": yaw, "pose": pose, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn}
        else:
            dt = t - (t_b8 + 4.4)
            p_idle = fur_c["idle2"].sample(dt * 0.80, loop_mode="pingpong")
            p_ap = fur_c["approval_u"].sample(1.0 + dt * 0.68, loop_mode="pingpong")
            p_joy = fur_c["joy2_u"].sample(max(0.0, dt - 1.4) * 0.75, loop_mode="pingpong")
            p_up = blend_poses(p_ap, p_joy, smoothstep(t_b8 + 5.6, t_b8 + 6.8, t))
            pose = layer_upper_body(p_idle, p_up, furina, weight=0.90)
            return {"root_x": spec.X_COMB + 1.62, "root_y": 0.42, "root_z": spec.H_FLOOR, "yaw_deg": -14.0, "pose": pose, "hand_pose": "open_expressive", "ground_mode": "feet", "surface_z_fn": flat_upper_surface_fn}

    if fur_ranges:
        bake_composed_character(furina, fps, duration, furina_eval, "Furina", scene_cut_secs=cuts, frame_ranges=fur_ranges)
    furina.set_expression("curious", F_B3, stepped=True)
    furina.set_expression("gasp_shock", _f(T_B3_LAUNCH - 0.15, fps), fade_frames=3)
    furina.set_expression("mock_laugh", _f(T_B3_IMPACT + 0.60, fps), fade_frames=4)
    furina.set_expression("playful_grin", F_B4, stepped=True)
    furina.set_expression("playful_grin", F_B8, stepped=True)
    furina.set_expression("laugh_joy", _f(t_b8 + 5.8, fps), fade_frames=5)
    _set_root_visible_keyframe(furina, False, 1)
    _set_root_visible_keyframe(furina, True, F_B3)
    _set_root_visible_keyframe(furina, False, _f(t_b4 + 9.5, fps))
    _set_root_visible_keyframe(furina, True, F_B8)

    def yoimiya_eval(t: float) -> dict:
        # Strolls along the open promenade IN FRONT of MallBench (y=1.45 vs bench y>=1.97) starting clear of MallFountain (-4.05 > -4.20)!
        dt = max(0.0, t - t_b4)
        rx = -4.05 + dt * 0.85
        walk_phase = (rx - (-4.05)) / WALK_CASUAL_SPEED_MPS
        p_walk = yoi_c["walk"].sample(walk_phase, loop_mode="loop", loop_fade_sec=0.22)
        # Turns head cheerfully toward the sleek modern escalator as she walks past!
        apply_additive_arm_rotations(p_walk, yoimiya, {"頭": (-10.0, 0.0, -24.0)}, weight=0.85)
        return {"root_x": rx, "root_y": 1.45, "root_z": 0.0, "yaw_deg": 90.0, "pose": p_walk, "hand_pose": "relaxed", "ground_mode": "feet", "surface_z_fn": flat_ground_surface_fn}

    if yoi_ranges:
        bake_composed_character(yoimiya, fps, duration, yoimiya_eval, "Yoimiya", scene_cut_secs=cuts, frame_ranges=yoi_ranges)
    yoimiya.set_expression("playful_grin", F_B4, stepped=True)
    yoimiya.set_expression("laugh_joy", _f(t_b4 + 4.0, fps), fade_frames=6)
    _set_root_visible_keyframe(yoimiya, False, 1)
    _set_root_visible_keyframe(yoimiya, True, F_B4)
    _set_root_visible_keyframe(yoimiya, False, _f(t_b5a - 0.5, fps))

    # ---------------- 8. DYNAMIC ANIME CINEMATOGRAPHY & PHYSICS-LOCKED FRAMING ----------------
    cam, tgt = create_studio_camera(scene, "MainCamera", location=(-5.6, -4.3, 1.15), target=(-4.0, 0.0, 0.94), lens=32.0, use_dof=True, fstop=4.5)

    hero_idx = mech["HERO_STEP_IDX"]
    t_5a_mid = lerp(t_b5a, t_b5b, 0.25)
    t_5c_mid = lerp(t_b5c, t_b6a, 0.25)
    h_5a = modern_step_world_xz(hero_idx, t_5a_mid)
    if h_5a[2] not in ("bot_curve", "slope") or h_5a[0] < -0.5 or h_5a[0] > 1.8:
        best_hero = find_modern_step_at_x(0.55, t_5a_mid)
        old_b = list(mech["steps"][hero_idx]["root"].children)
        new_b = list(mech["steps"][best_hero]["root"].children)
        for ob, nb in zip(old_b, new_b):
            if ob.type == "MESH" and nb.type == "MESH":
                ob.data, nb.data = nb.data, ob.data
        hero_idx = best_hero

    h5a_smp = modern_step_gold_cyan(hero_idx, t_5a_mid)
    h5c_smp = modern_step_gold_cyan(hero_idx, t_5c_mid)
    b2_0 = rigid_step_world_xz(STEP_RIGID_B23, t_b2)
    b2_mid = rigid_step_world_xz(STEP_RIGID_B23, lerp(t_b2, t_b3, 0.50))
    b2_1 = rigid_step_world_xz(STEP_RIGID_B23, t_b3 - 0.06)
    b3_0 = rigid_step_world_xz(STEP_RIGID_B23, t_b3)
    bf_0 = modern_step_world_xz(STEP_BAREFOOT, t_b7a)
    cb_0 = modern_step_world_xz(STEP_COMB, t_b7b)

    s_t1 = lerp(B1_FALL_DONE_T, B1_APRON_EXIT_T, 0.50)
    s_x1, _ = ramp_sim["sample"](s_t1)
    s_x2, _ = ramp_sim["sample"](B1_APRON_EXIT_T)

    cam_shots = [
        # SHOT 1 — Beat 1: High Heels on 1896 Ramp -> Exact Belt-Speed Ride -> Realistic Backward Heel Skid -> Flush Slide & Laughing Belle!
        [
            (0.00, (-5.75, -4.35, 1.15), (-4.05, 0.0, 0.94), 32.0),
            (B1_RIDE_T0, (-2.65, -4.45, 1.25), (-2.15, 0.0, 0.96), 34.0),
            (lerp(B1_RIDE_T0, B1_SKID_T0, 0.50), (_hu_tao_b1_x_approx(lerp(B1_RIDE_T0, B1_SKID_T0, 0.50)) + 0.35, -3.85, belt_top_z(_hu_tao_b1_x_approx(lerp(B1_RIDE_T0, B1_SKID_T0, 0.50))) + 0.96), (_hu_tao_b1_x_approx(lerp(B1_RIDE_T0, B1_SKID_T0, 0.50)), 0.0, belt_top_z(_hu_tao_b1_x_approx(lerp(B1_RIDE_T0, B1_SKID_T0, 0.50))) + 0.68), 37.0),
            (B1_SKID_T0, (B1_PEAK_X + 0.35, -4.15, belt_top_z(B1_PEAK_X) + 0.96), (B1_PEAK_X - 0.05, 0.0, belt_top_z(B1_PEAK_X) + 0.62), 36.0),
            (lerp(B1_SKID_T0, B1_WIPEOUT_T, 0.50), (_b1_skid_x(lerp(B1_SKID_T0, B1_WIPEOUT_T, 0.50)) + 0.35, -3.95, belt_top_z(_b1_skid_x(lerp(B1_SKID_T0, B1_WIPEOUT_T, 0.50))) + 0.90), (_b1_skid_x(lerp(B1_SKID_T0, B1_WIPEOUT_T, 0.50)), 0.0, belt_top_z(_b1_skid_x(lerp(B1_SKID_T0, B1_WIPEOUT_T, 0.50))) + 0.60), 36.0),
            (B1_WIPEOUT_T, (B1_SLIP_START_X + 0.50, -4.05, belt_top_z(B1_SLIP_START_X) + 0.85), (B1_SLIP_START_X, 0.0, belt_top_z(B1_SLIP_START_X) + 0.45), 35.0),
            (B1_FALL_DONE_T, (B1_FALL_END_X + 0.25, -4.25, belt_top_z(B1_FALL_END_X) + 0.68), (B1_FALL_END_X, 0.0, belt_top_z(B1_FALL_END_X) + 0.32), 34.0),
            (s_t1, (s_x1 + 0.22, -4.20, belt_top_z(s_x1) + 0.68), (s_x1, 0.0, belt_top_z(s_x1) + 0.32), 34.0),
            (B1_APRON_EXIT_T, (s_x2 + 0.20, -4.00, belt_top_z(s_x2) + 0.72), (s_x2, 0.0, belt_top_z(s_x2) + 0.34), 35.0),
            (B1_SLIDE_END_T + 0.12, (-2.85, -3.72, 0.96), (-3.25, 0.42, 0.66), 33.0),
            (t_b2 - 0.06, (-2.72, -3.58, 0.94), (-3.22, 0.44, 0.68), 34.0),
        ],
        # SHOT 2 — Beat 2: Rigid Metal Stairs on Twin Chains
        [
            (t_b2, (b2_0[0] + 0.52, -4.05, b2_0[1] + 0.92), (b2_0[0] + 0.14, 0.0, b2_0[1] + 0.88), 32.0),
            (lerp(t_b2, t_b3, 0.50), (b2_mid[0] + 0.52, -3.85, b2_mid[1] + 1.00), (b2_mid[0] + 0.12, 0.0, b2_mid[1] + 0.90), 34.0),
            (t_b3 - 0.06, (b2_1[0] + 0.60, -3.55, b2_1[1] + 1.08), (b2_1[0] + 0.08, 0.0, b2_1[1] + 0.96), 37.0),
        ],
        # SHOT 3 — Beat 3: Jagged Rigid Steps -> Ballistic Faceplant & Laughing Furina!
        [
            (t_b3, (b3_0[0] + 1.45, -4.95, spec.H_FLOOR + 1.28), (b3_0[0] + 0.45, 0.10, b3_0[1] + 0.72), 29.0),
            (T_B3_STEP_OFF - 2.6, (spec.X_COMB + 0.95, -4.05, spec.H_FLOOR + 1.18), (spec.X_COMB - 0.35, 0.12, spec.H_FLOOR + 0.46), 33.0),
            (T_B3_LAUNCH - 0.8, (spec.X_COMB + 1.85, -3.55, spec.H_FLOOR + 0.96), (spec.X_COMB + 0.55, 0.18, spec.H_FLOOR + 0.56), 33.0),
            (T_B3_IMPACT + 0.45, (spec.X_COMB + 2.42, -3.45, spec.H_FLOOR + 0.68), (spec.X_COMB + 1.62, 0.32, spec.H_FLOOR + 0.56), 31.0),
            (t_b4 - 0.06, (spec.X_COMB + 2.52, -3.35, spec.H_FLOOR + 0.74), (spec.X_COMB + 1.66, 0.34, spec.H_FLOOR + 0.58), 32.0),
        ],
        # SHOT 4 — Beat 4: Enclosed Modern Escalator Side Crane Reveal (ZERO Floor Clipping!) -> Glass Peel & Freeze!
        [
            (t_b4, (-1.60, -8.85, 4.35), (0.65, 0.25, 1.45), 26.0),
            (lerp(t_b4, t_peel0, 0.55), (0.55, -7.85, 3.60), (0.65, 0.18, 1.45), 28.0),
            (t_peel0, (1.15, -6.70, 2.95), (0.75, 0.08, 1.42), 30.0),
            (t_b5a - 0.06, (h5a_smp["x"] + 0.25, -4.35, h5a_smp["z"] + 0.68), (h5a_smp["x"] + 0.12, -0.25, h5a_smp["z"] + 0.08), 37.0),
        ],
        # SHOT 5 — Beat 5A: Frozen Hero Step Gold Outer Chain Wheel Macro
        [
            (t_b5a, (h5a_smp["x"] + 0.34, -2.02, h5a_smp["z"] + 0.30), (h5a_smp["x"] + 0.06, -0.48, h5a_smp["z"] + 0.04), 45.0),
            (t_b5b - 0.06, (h5a_smp["x"] - 0.10, -1.96, h5a_smp["z"] + 0.20), (h5a_smp["x"] + 0.06, -0.48, h5a_smp["z"] + 0.04), 47.0),
        ],
        # SHOT 6 — Beat 5B: Top Machine Room (Precision Meshing 18T Gold Sprocket + 24T Bull Gear + 12T Pinion + Real Roller Chains!)
        [
            (t_b5b, (spec.TOP_SP_CX + 0.52, -3.88, spec.TOP_SP_CZ + 0.14), (spec.TOP_SP_CX + 0.62, -0.52, spec.TOP_SP_CZ - 0.04), 35.0),
            (t_b5c - 0.06, (spec.TOP_SP_CX + 0.78, -3.65, spec.TOP_SP_CZ + 0.08), (spec.TOP_SP_CX + 0.62, -0.52, spec.TOP_SP_CZ - 0.04), 37.0),
        ],
        # SHOT 7 — Beat 5C: Frozen Hero Step Cyan Inboard Guide Wheel 3/4 Macro
        [
            (t_b5c, (h5c_smp["cx"] + 0.62, -1.98, h5c_smp["cz"] + 0.36), (h5c_smp["cx"] - 0.04, -0.42, h5c_smp["cz"] + 0.04), 44.0),
            (t_b6a - 0.06, (h5c_smp["cx"] + 0.30, -1.90, h5c_smp["cz"] + 0.28), (h5c_smp["cx"] - 0.04, -0.42, h5c_smp["cz"] + 0.04), 46.0),
        ],
        # SHOT 8 — Beat 6A: "Now Hit Play!" 30-deg Climb (Cyan LOWER than Gold!)
        [
            (t_b6a, (-0.30, -3.50, 1.58), (0.05, -0.38, 1.18), 40.0),
            (t_b6b - 0.06, (1.85, -3.45, 2.70), (1.72, -0.38, 2.22), 41.0),
        ],
        # SHOT 9 — Beat 6B: Hero Top Transition Macro (Gold levels first while Cyan rises flush!)
        [
            (t_b6b, (spec.X_TOP_START + 0.10, -2.80, spec.Z_TOP + 0.34), (spec.X_TOP_START + 0.24, -0.44, spec.Z_TOP - 0.02), 45.0),
            (t_b6c - 0.06, (spec.X_TOP_START + 0.68, -2.58, spec.Z_TOP + 0.24), (spec.X_TOP_START + 0.58, -0.44, spec.Z_TOP - 0.02), 47.0),
        ],
        # SHOT 10 — Beat 6C: Smooth C2 Cam-Guided Top Turnaround Rollover around Precision 18T Sprocket!
        [
            (t_b6c, (spec.TOP_SP_CX + 0.10, -3.15, spec.TOP_SP_CZ + 0.08), (spec.TOP_SP_CX - 0.08, -0.42, spec.TOP_SP_CZ + 0.04), 38.0),
            (t_b7a - 0.06, (spec.TOP_SP_CX - 0.18, -3.05, spec.TOP_SP_CZ + 0.14), (spec.TOP_SP_CX - 0.05, -0.42, spec.TOP_SP_CZ + 0.02), 39.0),
        ],
        # SHOT 11 — Beat 7A: Bare-Toe Pinch Seam Macro -> Hilarious Zero-Clip One-Foot Agony Hop!
        [
            (t_b7a, (bf_0[0] + 0.65, -2.75, spec.H_FLOOR + 0.88), (bf_0[0] + 0.14, 0.0, spec.H_FLOOR + 0.58), 35.0),
            (T_TOE_PINCH - 2.6, (spec.X_COMB - 0.08, -1.15, spec.H_FLOOR + 0.36), (X_GAP_LIP - 0.08, -0.02, spec.H_FLOOR + 0.02), 36.0),
            (T_TOE_PINCH - 1.3, (X_GAP_LIP + 0.01, -0.62, spec.H_FLOOR + 0.065), (X_GAP_LIP - 0.05, -0.04, spec.H_FLOOR - 0.025), 32.0),
            (T_TOE_YANK - 0.02, (X_GAP_LIP + 0.02, -0.62, spec.H_FLOOR + 0.065), (X_GAP_LIP - 0.03, -0.04, spec.H_FLOOR - 0.025), 34.0),
            # Crisp closer full-body framing showing BOTH Hu Tao's hilarious `><` agony face AND her clutched raised bare foot!
            (T_HOP_LAND + 0.55, (spec.X_COMB + 1.38, -2.52, spec.H_FLOOR + 0.96), (spec.X_COMB + 0.88, 0.0, spec.H_FLOOR + 0.86), 41.0),
            (t_b7b - 0.06, (spec.X_COMB + 1.44, -2.58, spec.H_FLOOR + 0.98), (spec.X_COMB + 0.90, 0.0, spec.H_FLOOR + 0.88), 42.0),
        ],
        # SHOT 12 — Beat 7B: Unobstructed 17-Tooth Comb Plate Glide Macro -> Crisp Natural Stride-Off & Proud Wink!
        [
            (t_b7b, (cb_0[0] + 0.68, -2.78, spec.H_FLOOR + 0.90), (cb_0[0] + 0.14, 0.0, spec.H_FLOOR + 0.56), 34.0),
            (T_COMB_GLIDE_START - 2.2, (spec.X_COMB - 0.38, -1.18, spec.H_FLOOR + 0.38), (spec.X_COMB - 0.02, -0.02, spec.H_FLOOR + 0.04), 36.0),
            (T_COMB_GLIDE_START - 0.4, (spec.X_COMB - 0.28, -0.58, spec.H_FLOOR + 0.13), (spec.X_COMB + 0.02, -0.02, spec.H_FLOOR + 0.00), 36.0),
            (T_COMB_GLIDE_END + 0.1, (spec.X_COMB - 0.12, -0.62, spec.H_FLOOR + 0.18), (spec.X_COMB + 0.18, -0.02, spec.H_FLOOR + 0.04), 36.0),
            (T_COMB_STRIDE_END + 0.2, (spec.X_COMB + 1.55, -2.72, spec.H_FLOOR + 1.10), (spec.X_COMB + 0.88, 0.0, spec.H_FLOOR + 0.86), 38.0),
            (t_b8 - 0.06, (spec.X_COMB + 1.48, -2.62, spec.H_FLOOR + 1.16), (spec.X_COMB + 0.90, 0.0, spec.H_FLOOR + 0.92), 40.0),
        ],
        # SHOT 13 — Beat 8: Grand Theatrical Makoto Shinkai Sunlit Mall Atrium Cutaway Crane Finale!
        [
            (t_b8, (spec.X_COMB + 1.45, -4.65, spec.H_FLOOR + 1.32), (spec.X_COMB + 1.15, 0.20, spec.H_FLOOR + 0.88), 33.0),
            (lerp(t_b8, duration, 0.48), (3.85, -8.75, 3.40), (3.55, 0.30, 2.45), 26.0),
            (duration, (3.30, -11.00, 3.95), (3.15, 0.35, 2.42), 24.0),
        ],
    ]

    impact_shakes = [
        (B1_WIPEOUT_T + 0.65, 0.055),
        (B1_APRON_EXIT_T + 0.14, 0.048),
        (T_B3_IMPACT, 0.075),
        (T_TOE_PINCH, 0.022),
    ]
    _keyframe_camera_shots(cam, tgt, cam_shots, fps, impact_shakes=impact_shakes)

    # ---------------- 9. DETERMINISTIC PER-FRAME MECHANICAL & SLAPSTICK FX HANDLER ----------------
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
        t = (fr - 1) / float(scn.render.fps)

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
            # EXACT 1.0x BELT SURFACE VELOCITY MATCH (`-t * V_BELT` in object-meter space -> ZERO speed disconnect!)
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
                mech["bal_front"].location = Vector((0.0, -3.8 * peel, 0.0))
            set_vis(mech["bal_back"], not rigid_bug)
            # Sleek under-truss soffit & perimeter floor curb stay CLOSED before glass peel -> ZERO ground clipping in Beat 4!
            show_soffit = (F_B4 <= fr < F_PEEL_START) or (F_B7A <= fr < F_B8)
            set_vis(mech["soffit_root"], show_soffit)

            cutaway_mezz = (F_B5A <= fr < F_B7A) or (fr >= F_B8)
            hide_front_rail = cutaway_mezz or (F_B3 <= fr < F_B4) or (F_B7A <= fr < F_B8)
            _set_obj_hidden(mall["front_mezz_root"], cutaway_mezz)
            for ch in mall["front_mezz_root"].children:
                if ch == mall["front_mezz_rail"]:
                    set_vis(ch, not hide_front_rail)
                else:
                    _set_obj_hidden(ch, cutaway_mezz)

            # Pit stays recessed & open underneath the escalator (NEVER clips return steps through marble tiles!)
            _set_obj_hidden(mall["pit_cover"], True)

            hide_top_hatch = F_B5A <= fr < F_B7A
            set_vis(mall["top_hatch"], not hide_top_hatch)
            set_vis(mall["top_hatch_front"], (not hide_top_hatch) and (not smooth_tread))
            _set_obj_hidden(mall["rigid_lip"], not rigid_bug)

            set_vis(mech["gap_root"], smooth_tread)
            set_vis(mech["comb_root"], (not smooth_tread) and (not rigid_bug))

        # 3D Cartoon Slapstick FX: Tracked 5-Pt Golden Dizzy Stars & Impact Dust Clouds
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
            dust_pos = (spec.X_COMB + 1.18, 0.0, spec.H_FLOOR + 0.12)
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
            {"name": "thumb_01_barefoot_toe_hop_9x16.png", "time": T_HOP_LAND + 1.5, "horizontal": False},
            {"name": "thumb_02_dual_track_cutaway_9x16.png", "time": lerp(t_b6b, t_b6c, 0.45), "horizontal": False},
            {"name": "thumb_03_mall_finale_16x9.png", "time": lerp(t_b8, duration, 0.72), "horizontal": True},
        ],
    }
