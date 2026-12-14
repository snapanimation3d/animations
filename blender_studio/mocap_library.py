"""Curated Tier-1 Real Optical Mocap Library, Auto-Speed Calibration & Locomotion Curves.

Systemic workflow pillar for `3danim`:
  - Tier 1 (Preferred): Real optical mocap (Bandai Namco Japanese actor BVHs, Ubisoft LAFAN1 BVHs,
    Mixamo FBXs, native Japanese `.vrma`, CMU 120fps BVHs, VRM BVHs).
  - Tier 2 (Bespoke stunts only): Audited Flagship 1.0B `HY-Motion-1.0` `.npz` takes when no real
    optical mocap clip exists (NEVER for gentle ramp walks or iconic named dances like Macarena!).
  - Tier 3 (Banned): Hand-typed procedural IK dances or static full-body Euler poses.

Provides:
  - `MOCAP_CATALOG`: verified paths & retarget defaults across Bandai / LAFAN1 / Mixamo / VRMA / CMU / VRM
  - `measure_clip_walk_speed(clip)`: measures exact forward speed (m/s) directly from retargeted hip delta
  - `load_catalog_clip(rig, key, ...)`: loads + caches any curated clip with automatic speed measurement
  - `smooth_decel_ramp_profile(...)`: exact C1-continuous deceleration integral for boarding moving belts/walkways
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from mathutils import Euler, Vector

from .character_rig import CharacterRig
from .config import ASSETS_DIR
from .mocap_retarget import PoseSample, RetargetedClip, load_retargeted_clip

ANIM_DIR = ASSETS_DIR / "animations"
BANDAI_D1 = ANIM_DIR / "bandai" / "dataset" / "Bandai-Namco-Research-Motiondataset-1" / "data"
BANDAI_D2 = ANIM_DIR / "bandai" / "dataset" / "Bandai-Namco-Research-Motiondataset-2" / "data"
LAFAN_DIR = ANIM_DIR / "lafan1" / "bvh"
MIXAMO_DIR = ANIM_DIR / "mixamo"
CMU_DIR = ANIM_DIR / "cmu"
VRM_DIR = ANIM_DIR / "bvh"
VRMA_DIR = ANIM_DIR / "vrma"
GEN_DIR = ANIM_DIR / "generated"


# Curated, verified Tier-1 optical mocap catalog (Bandai Namco, LAFAN1, Mixamo, VRMA, CMU, VRM)
MOCAP_CATALOG: dict[str, dict[str, Any]] = {
    # --- Bandai Namco Research Motiondataset (Real Japanese Actors — 30fps Optical Mocap) ---
    "walk_feminine": {
        "path": BANDAI_D1 / "dataset-1_walk_feminine_001.bvh",
        "clip_start_sec": 0.30, "clip_end_sec": 5.50, "yaw_ref_sec": 1.00,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    "walk_feminine_brisk": {
        # Replaced curved 50-deg yaw-drift dataset-1_walk_feminine_002 with dead-straight Bandai D2 (straight=0.996, 3.3cm lat)!
        "path": BANDAI_D2 / "dataset-2_walk_feminine_002.bvh",
        "clip_start_sec": 0.60, "clip_end_sec": 6.80, "yaw_ref_sec": 1.40,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    "walk_feminine_d2": {
        "path": BANDAI_D2 / "dataset-2_walk_feminine_001.bvh",
        "clip_start_sec": 0.60, "clip_end_sec": 6.80, "yaw_ref_sec": 1.40,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    "walk_feminine_calm": {
        "path": BANDAI_D2 / "dataset-2_walk_feminine_006.bvh",
        "clip_start_sec": 0.60, "clip_end_sec": 6.80, "yaw_ref_sec": 1.40,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    "walk_happy": {
        "path": BANDAI_D1 / "dataset-1_walk_happy_001.bvh",
        "clip_start_sec": 0.30, "clip_end_sec": 5.50, "yaw_ref_sec": 1.00,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    "walk_happy_2": {
        "path": BANDAI_D2 / "dataset-2_walk_youthful_006.bvh",
        "clip_start_sec": 0.60, "clip_end_sec": 6.60, "yaw_ref_sec": 1.40,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    "walk_normal": {
        "path": BANDAI_D2 / "dataset-2_walk_normal_001.bvh",
        "clip_start_sec": 0.60, "clip_end_sec": 7.40, "yaw_ref_sec": 1.50,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    "walk_normal_2": {
        # Replaced broken 0.70s dataset-1_walk_normal_002 stub with full 8.8s straight Bandai D2 normal walk!
        "path": BANDAI_D2 / "dataset-2_walk_normal_002.bvh",
        "clip_start_sec": 0.60, "clip_end_sec": 7.20, "yaw_ref_sec": 1.50,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    "walk_normal_3": {
        "path": BANDAI_D2 / "dataset-2_walk_normal_008.bvh",
        "clip_start_sec": 0.60, "clip_end_sec": 7.00, "yaw_ref_sec": 1.50,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    "walk_active": {
        "path": BANDAI_D2 / "dataset-2_walk_normal_007.bvh",
        "clip_start_sec": 0.50, "clip_end_sec": 6.20, "yaw_ref_sec": 1.30,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    "walk_proud": {
        "path": BANDAI_D1 / "dataset-1_walk_proud_001.bvh",
        "clip_start_sec": 0.30, "clip_end_sec": 6.00, "yaw_ref_sec": 1.00,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    "walk_tired": {
        "path": BANDAI_D1 / "dataset-1_walk_tired_001.bvh",
        "clip_start_sec": 0.30, "clip_end_sec": 5.50, "yaw_ref_sec": 1.00,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    # --- Ubisoft LAFAN1 (Real AAA Optical Mocap — Natural Walk-to-Stop) ---
    "lafan_walk_to_stop": {
        "path": LAFAN_DIR / "walk2_subject1.bvh",
        "clip_start_sec": 24.55, "clip_end_sec": 28.85, "yaw_ref_sec": 25.20,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    # --- Mixamo Real Optical Mocap (.fbx) ---
    "macarena": {
        "path": MIXAMO_DIR / "Macarena_Dance.fbx",
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    # --- Native Japanese `.vrma` Anime Mocap ---
    "look_around": {"path": VRMA_DIR / "LookAround.vrma", "auto_yaw_align": False},
    "thinking": {"path": VRMA_DIR / "Thinking.vrma", "auto_yaw_align": False},
    "surprised": {"path": VRMA_DIR / "Surprised.vrma", "auto_yaw_align": False},
    "blush": {"path": VRMA_DIR / "Blush.vrma", "auto_yaw_align": False},
    "peace_sign": {"path": VRMA_DIR / "peace_sign.vrma", "auto_yaw_align": False},
    "greeting": {"path": VRMA_DIR / "greeting.vrma", "auto_yaw_align": False},
    # --- CMU 120fps Optical Mocap ---
    "walk_casual_cmu": {
        "path": CMU_DIR / "walk_casual.bvh",
        "clip_start_sec": 0.05, "clip_end_sec": 2.55, "yaw_ref_sec": 0.50,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    "walk_jaunty_cmu": {
        "path": CMU_DIR / "walk_jaunty.bvh",
        "clip_start_sec": 0.05, "clip_end_sec": 2.55, "yaw_ref_sec": 0.50,
        "auto_yaw_align": True, "use_hips_xy": True,
    },
    "sit_on_ground_cmu": {
        "path": CMU_DIR / "sit_on_ground.bvh",
        "clip_start_sec": 0.50, "clip_end_sec": 5.50, "yaw_ref_sec": 0.60,
        "auto_yaw_align": True,
    },
    # --- VRM Mocap (Bench Sits & Upper-Body Expressive Layers) ---
    "sit_bench": {"path": VRM_DIR / "sit_idle2.bvh", "clip_start_sec": 1.50, "auto_yaw_align": False},
    "amusement_u": {"path": VRM_DIR / "amusement.bvh", "upper_body_only": True, "auto_yaw_align": False},
    "approval_u": {"path": VRM_DIR / "approval.bvh", "upper_body_only": True, "auto_yaw_align": False},
    "disgust_u": {"path": VRM_DIR / "disgust.bvh", "upper_body_only": True, "auto_yaw_align": False},
    "pride_u": {"path": VRM_DIR / "pride.bvh", "upper_body_only": True, "auto_yaw_align": False},
    "relief_u": {"path": VRM_DIR / "relief.bvh", "upper_body_only": True, "auto_yaw_align": False},
    "disappointment_u": {"path": VRM_DIR / "disappointment.bvh", "upper_body_only": True, "auto_yaw_align": False},
    "fear_u": {"path": VRM_DIR / "fear.bvh", "upper_body_only": True, "auto_yaw_align": False},
    "realization_u": {"path": VRM_DIR / "realization.bvh", "upper_body_only": True, "auto_yaw_align": False},
}


def measure_clip_walk_speed(clip: RetargetedClip, default_mps: float = 1.10) -> float:
    """Measure true forward locomotion speed (m/s) directly from retargeted `-hip_delta.y` (MMD -Y forward).

    Eliminates guessed walk-speed constants and prevents foot skating / moonwalking on any rig height!
    """
    if not clip.frames or clip.duration <= 0.15:
        return default_mps
    # Trim first/last 5% to avoid edge acceleration noise
    n = len(clip.frames)
    i0 = min(n - 1, max(0, int(n * 0.05)))
    i1 = min(n - 1, max(i0 + 1, int(n * 0.95)))
    dt = (i1 - i0) * clip.duration / max(1, n - 1)
    if dt <= 0.05:
        return default_mps
    fwd_m = float(clip.frames[i0].hip_delta.y - clip.frames[i1].hip_delta.y)
    if fwd_m <= 0.08:
        return default_mps
    return max(0.35, min(2.40, fwd_m / dt))


def _clone_retargeted_clip(clip: RetargetedClip) -> RetargetedClip:
    return RetargetedClip(
        name=clip.name,
        fps=clip.fps,
        duration=clip.duration,
        frames=[
            PoseSample(
                rotations={k: q.copy() for k, q in fr.rotations.items()},
                hip_delta=fr.hip_delta.copy(),
                foot_air_z=fr.foot_air_z,
            )
            for fr in clip.frames
        ],
        bone_names=list(clip.bone_names),
        is_upper_only=clip.is_upper_only,
    )


def _stabilize_straight_walk_clip(rig: CharacterRig, clip: RetargetedClip, trim_phase: bool = True) -> None:
    """Eliminate cumulative yaw drift / sideways crab-walk and trim to an exact matched stride phase for seamless looping."""
    n = len(clip.frames)
    if n < 12:
        return
    # 1) Remove constant yaw bias & linear heading drift from hip bone while preserving natural pelvic walk sway!
    pb_hip = rig.find_bone("腰", "下半身")
    if pb_hip is not None:
        hname = pb_hip.name
        r_rest = pb_hip.bone.matrix_local.to_3x3()
        r_rest_inv = r_rest.inverted()
        q_rest = r_rest.to_quaternion()
        q_rest_inv = q_rest.inverted()
        fwd_loc = r_rest_inv @ Vector((0.0, -1.0, 0.0))

        yaws: list[float] = []
        for fr in clip.frames:
            qh = fr.rotations.get(hname)
            if qh is None:
                yaws.append(0.0)
                continue
            fwd_arm = (r_rest @ qh.to_matrix()) @ fwd_loc
            yaws.append(math.atan2(float(fwd_arm.x), -float(fwd_arm.y)))
        # Unwrap yaw continuity
        for i in range(1, n):
            dy = yaws[i] - yaws[i - 1]
            while dy > math.pi:
                yaws[i] -= 2.0 * math.pi
                dy -= 2.0 * math.pi
            while dy < -math.pi:
                yaws[i] += 2.0 * math.pi
                dy += 2.0 * math.pi

        # Least-squares linear trend y_lin(i) = a + b * i (preserves cyclic sway, zeros bias & drift!)
        mean_i = 0.5 * (n - 1)
        mean_y = sum(yaws) / n
        num = sum((i - mean_i) * (yaws[i] - mean_y) for i in range(n))
        den = sum((i - mean_i) ** 2 for i in range(n)) or 1.0
        slope = num / den
        for i, fr in enumerate(clip.frames):
            qh = fr.rotations.get(hname)
            if qh is None:
                continue
            y_trend = mean_y + slope * (i - mean_i)
            qz = Euler((0.0, 0.0, -y_trend), "XYZ").to_quaternion()
            q_fix = (q_rest_inv @ qz @ q_rest).normalized()
            fr.rotations[hname] = (q_fix @ qh).normalized()

    # 2) Trim loop end to the closest stride-phase match with frame 0 so looping NEVER swaps left/right legs mid-step!
    if trim_phase and clip.duration >= 2.2:
        leg_bns = [
            pb.name
            for jn in ("左足", "右足", "左ひざ", "右ひざ")
            if (pb := rig.find_bone(jn)) is not None
        ]
        if leg_bns:
            i_lo = max(int(1.6 * clip.fps), int(n * 0.55))
            i_hi = n - 1
            if i_hi > i_lo + 4:
                f0 = clip.frames[0].rotations
                best_i = i_hi
                best_cost = 1e9
                for idx in range(i_lo, i_hi + 1):
                    fi = clip.frames[idx].rotations
                    cost = 0.0
                    for bn in leg_bns:
                        q0 = f0.get(bn)
                        qi = fi.get(bn)
                        if q0 is not None and qi is not None:
                            cost += 1.0 - abs(float(q0.dot(qi)))
                    if cost < best_cost:
                        best_cost = cost
                        best_i = idx
                if best_i < n - 1:
                    clip.frames = clip.frames[: best_i + 1]
                    clip.duration = (len(clip.frames) - 1) / max(1.0, float(clip.fps))


def load_catalog_clip(
    rig: CharacterRig,
    key: str,
    *,
    clip_cache: dict | None = None,
    strip_hips_xy: bool = False,
    stabilize_walk: bool | None = None,
    **overrides: Any,
) -> tuple[RetargetedClip, float]:
    """Load a curated Tier-1 mocap clip from `MOCAP_CATALOG` and return `(clip, native_speed_mps)`."""
    if key not in MOCAP_CATALOG:
        raise KeyError(f"Unknown mocap catalog key {key!r}; valid keys: {sorted(MOCAP_CATALOG)}")
    spec = dict(MOCAP_CATALOG[key])
    path: Path = spec.pop("path")
    spec.update(overrides)
    raw_clip = load_retargeted_clip(rig, path, clip_cache=clip_cache, **spec)
    nat_spd = measure_clip_walk_speed(raw_clip)
    do_stab = bool(stabilize_walk) if stabilize_walk is not None else ("walk" in key and "lafan" not in key)
    if strip_hips_xy or do_stab:
        clip = _clone_retargeted_clip(raw_clip)
        if do_stab:
            _stabilize_straight_walk_clip(rig, clip, trim_phase=strip_hips_xy)
        if strip_hips_xy:
            for fr in clip.frames:
                fr.hip_delta.x = 0.0
                fr.hip_delta.y = 0.0
        return clip, nat_spd
    return raw_clip, nat_spd


def smooth_decel_ramp_profile(
    t: float,
    t_end: float,
    v_walk: float,
    v_carrier: float = 0.0,
    decel_dur: float = 0.75,
) -> tuple[float, float, float]:
    """Exact C1-continuous locomotion profile transitioning from `v_walk` -> `v_carrier` over `[t_end - decel_dur, t_end]`.

    Returns `(dist_m, phase_sec, total_dist_m)`:
      - `dist_m`: exact cumulative forward displacement at time `t` (with zero velocity jump at `t == t_end`!)
      - `phase_sec`: synchronized walk-cycle phase time matching instantaneous ground speed
      - `total_dist_m`: exact displacement at `t == t_end` (so callers can anchor `start_x = entry_x - total_dist_m`)
    """
    T_d = max(0.10, min(decel_dur, t_end * 0.6))
    t_dec0 = max(0.0, t_end - T_d)
    total_dist = v_walk * t_dec0 + T_d * (v_carrier + (v_walk - v_carrier) * 0.5)
    t_c = max(0.0, min(t, t_end))
    if t_c <= t_dec0:
        return (v_walk * t_c, t_c, total_dist)
    u = (t_c - t_dec0) / T_d
    # Analytical integral of (1 - smoothstep(0, 1, s)) = (1 - 3s^2 + 2s^3) from 0..u is: u - u^3 + 0.5*u^4
    int_s = u - (u * u * u) + 0.5 * (u * u * u * u)
    dist_cur = v_walk * t_dec0 + T_d * (v_carrier * u + (v_walk - v_carrier) * int_s)
    # Slow walk phase smoothly as she brings trailing foot up beside leading foot
    phase_cur = t_dec0 + T_d * (0.26 * u + 0.74 * int_s)
    return (dist_cur, phase_cur, total_dist)


def build_true_root_boarding_trajectory(
    clip: RetargetedClip,
    t_ride_start: float,
    entry_x: float,
    carrier_vx: float = 0.0,
    decel_dur: float = 0.80,
    dt_step: float = 0.005,
    carrier_start_x: float | None = None,
    clip_phase_offset: float = 0.0,
    incline_stride_scale: float = 1.0,
):
    """Build a C1-smooth true-root-motion boarding trajectory preserving the mocap actor's real stride cadence.

    Unlike constant-speed linear locomotion (`rx = lerp(...)`, which forces legs to fight the floor),
    this integrates the optical mocap clip's actual instantaneous hip velocity while smoothly decelerating
    its playback rate to 0 at `t_ride_start` (exact C1 velocity match into `carrier_vx`!).
    When `carrier_start_x` is given, `carrier_vx` and optional `incline_stride_scale` engage ONLY once the
    character actually reaches the moving carrier (preventing flat-floor pre-skating!).

    Returns `(sample_fn, start_x)` where `sample_fn(t) -> (rx, clip_phase_sec)` with `rx(t_ride_start) == entry_x`.
    """
    t0_ph = max(0.0, min(max(0.0, clip.duration - 0.1), float(clip_phase_offset)))
    p0_y = float(clip.sample(t0_ph, loop_mode="clamp").hip_delta.y) if clip.frames else 0.0

    def _raw_fwd(t_c: float) -> float:
        return -(float(clip.sample(t_c, loop_mode="clamp").hip_delta.y) - p0_y)

    def _ss(e0: float, e1: float, x: float) -> float:
        u = max(0.0, min(1.0, (x - e0) / max(1e-6, e1 - e0)))
        return u * u * (3.0 - 2.0 * u)

    n_steps = max(2, int(t_ride_start / dt_step) + 2)
    start_x = entry_x - 2.5
    xs_i: list[float] = [0.0]
    phs_i: list[float] = [t0_ph]
    n_iters = 5 if carrier_start_x is not None else 1
    for _ in range(n_iters):
        xs_i = [0.0]
        phs_i = [t0_ph]
        for k in range(1, n_steps):
            tk = k * dt_step
            w_dec = _ss(t_ride_start - decel_dur, t_ride_start, tk)
            # Decay walk playback cleanly to 0.0 at t_ride_start for exact C1 velocity continuity into carrier_vx!
            ph_rate = max(0.0, 1.0 - w_dec)
            ph_prev = phs_i[-1]
            ph_cur = min(clip.duration, ph_prev + ph_rate * dt_step)
            v_mocap = (_raw_fwd(ph_cur) - _raw_fwd(ph_prev)) / dt_step
            if carrier_start_x is not None:
                x_est = start_x + xs_i[-1]
                w_car = _ss(carrier_start_x - 0.08, carrier_start_x + 0.18, x_est)
                stride_sc = 1.0 - (1.0 - incline_stride_scale) * w_car
                v_tot = v_mocap * stride_sc + carrier_vx * w_car * w_dec
            else:
                v_tot = v_mocap + carrier_vx * w_dec
            xs_i.append(xs_i[-1] + v_tot * dt_step)
            phs_i.append(ph_cur)

        u_end = t_ride_start / dt_step
        i_end = min(len(xs_i) - 2, int(u_end))
        f_end = u_end - i_end
        total_disp = xs_i[i_end] * (1.0 - f_end) + xs_i[i_end + 1] * f_end
        start_x = entry_x - total_disp

    def sample(t: float) -> tuple[float, float]:
        u = max(0.0, min(t, t_ride_start)) / dt_step
        idx = min(len(xs_i) - 2, int(u))
        frac = u - idx
        return (
            start_x + xs_i[idx] * (1.0 - frac) + xs_i[idx + 1] * frac,
            phs_i[idx] * (1.0 - frac) + phs_i[idx + 1] * frac,
        )

    return sample, start_x

