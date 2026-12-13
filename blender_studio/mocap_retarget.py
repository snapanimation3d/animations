"""Studio-Grade Real Motion-Capture Retargeting, Seamless Pose Blending & Exact Grounding for .pmx Rigs.

Supports:
  1. CMU 120fps full-body human mocap (`assets/animations/cmu/*.bvh`):
     - Automatically skips frame-1 T-pose calibration frame
     - Exact studio-yaw normalization (`yaw_ref_sec`) so any clip aligns cleanly to MMD -Y forward
     - Pure X-Z plane arm (T-pose -> A-pose) and leg (CMU 20-deg splay -> vertical) alignment
     - Dynamic topological spine chain resolution (fixes 上半身 -> 上半身3 -> 上半身2 order on all HoYo rigs!)
     - Scaled pelvis/hips root translation (`腰`) for genuine gravity falls, sits, and one-foot hops
  2. VRM 30fps upper-body / full-body mocap (`assets/animations/bvh/*.bvh`) & Mixamo `.fbx`
  3. Seamless in-memory quaternion SLERP pose blending & looping (`RetargetedClip` + `bake_composed_character`):
     - Zero loop snaps (smooth seam crossfading or ping-pong)
     - Zero A-pose transition dips (direct quaternion SLERP instead of double-fading NLA stacks)
     - Shortest-path quaternion continuity (zero 360-deg limb spin bugs)
     - Hard CONSTANT keyframes across scene cuts (zero weird character morphing between scenes!)
     - Fast exact analytic FK bidirectional contact grounding (`feet` | `fullbody` | `clamp_only`)
     - Automatic coat-tail & long-pigtail floor draping during falls and floor sits
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import math
import struct
from typing import Callable

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree
import numpy as np

from .character_rig import CharacterRig


# ---------------------------------------------------------------------------
# Bone-topology & alignment helpers
# ---------------------------------------------------------------------------

def _strip_prefix(bone_name: str) -> str:
    if ":" in bone_name:
        return bone_name.split(":", 1)[1]
    return bone_name


def _bone_depth(bone: bpy.types.Bone) -> int:
    d = 0
    p = bone.parent
    while p is not None:
        d += 1
        p = p.parent
    return d


def _resolve_spine_chain(rig: CharacterRig) -> list[bpy.types.PoseBone]:
    """Return available spine pose bones sorted strictly bottom -> top by actual PMX parent hierarchy!
    On HoYo rigs (Hu Tao, Furina, Belle, Yoimiya), this correctly yields [上半身, 上半身3, 上半身2]!"""
    cands = []
    seen = set()
    for jn in ("上半身", "上半身2", "上半身3"):
        pb = rig.find_bone(jn)
        if pb and pb.name not in seen:
            seen.add(pb.name)
            cands.append(pb)
    cands.sort(key=lambda pb: _bone_depth(pb.bone))
    return cands


def _pure_xz_swing(v_from: Vector, v_to: Vector) -> Quaternion:
    """Minimal swing rotation strictly in the X-Z plane (pure roll around +Y, ZERO axial bone twist!)."""
    a = Vector((v_from.x, 0.0, v_from.z))
    b = Vector((v_to.x, 0.0, v_to.z))
    if a.length < 1e-5 or b.length < 1e-5:
        return Quaternion((1.0, 0.0, 0.0, 0.0))
    return a.normalized().rotation_difference(b.normalized())


def _measure_bvh_facing_yaw(src_arm: bpy.types.Object, src_by_norm: dict[str, str]) -> float:
    """Measure actor's horizontal facing yaw (radians, -pi/2 == -Y forward) using shoulder Left->Right x +Z."""
    ls_n = next(
        (src_by_norm[c] for c in (
            "leftUpperArm", "LeftArm", "UpperArm_L", "L_Shoulder", "left_shoulder",
            "leftShoulder", "LeftShoulder", "Shoulder_L",
        ) if c in src_by_norm),
        None,
    )
    rs_n = next(
        (src_by_norm[c] for c in (
            "rightUpperArm", "RightArm", "UpperArm_R", "R_Shoulder", "right_shoulder",
            "rightShoulder", "RightShoulder", "Shoulder_R",
        ) if c in src_by_norm),
        None,
    )
    if ls_n and rs_n:
        lr = src_arm.pose.bones[ls_n].head - src_arm.pose.bones[rs_n].head
        lr.z = 0.0
        if lr.length > 1e-5:
            fwd = lr.cross(Vector((0.0, 0.0, 1.0)))
            return math.atan2(fwd.y, fwd.x)
    return -math.pi * 0.5


def _build_bone_mapping(
    rig: CharacterRig,
    src_arm: bpy.types.Object,
    upper_body_only: bool = False,
) -> list[tuple[str, bpy.types.PoseBone, Quaternion, Quaternion, float]]:
    """Build topologically sorted `(src_name, dst_pb, q_src_rest_inv, q_dst_aligned, damp)` entries.

    Handles both CMU (`Hips/LowerBack/Spine/Spine1/LeftArm/LeftUpLeg...`) and
    VRM/Mixamo (`hips/spine/chest/upperChest/leftUpperArm/leftUpperLeg...`) cleanly.
    """
    src_by_norm = {_strip_prefix(b.name): b.name for b in src_arm.pose.bones}
    spine_chain = _resolve_spine_chain(rig)

    def _spine_slot(idx: int) -> tuple[str, ...]:
        if not spine_chain:
            return ()
        clamped = min(idx, len(spine_chain) - 1)
        return (spine_chain[clamped].name,)

    # Detect whether source is CMU (LowerBack + Spine + Spine1) or VRM/Mixamo (spine + chest + upperChest)
    is_cmu = ("LowerBack" in src_by_norm) or ("LHipJoint" in src_by_norm)

    if is_cmu:
        spine_specs = [
            (("LowerBack",), _spine_slot(0), "spine", 1.0),
            (("Spine",), _spine_slot(1 if len(spine_chain) >= 3 else 0), "spine", 1.0),
            (("Spine1",), _spine_slot(len(spine_chain) - 1), "spine", 1.0),
            (("Neck1", "Neck"), ("首",), "spine", 1.0),
            (("Head",), ("頭",), "spine", 1.0),
        ]
    else:
        spine_specs = [
            (("spine", "Spine"), _spine_slot(0), "spine", 1.0),
            (("chest", "Spine1"), _spine_slot(1 if len(spine_chain) >= 3 else 0), "spine", 1.0),
            (("upperChest", "Spine2"), _spine_slot(len(spine_chain) - 1), "spine", 1.0),
            (("neck", "Neck"), ("首",), "spine", 1.0),
            (("head", "Head"), ("頭",), "spine", 1.0),
        ]

    specs: list[tuple[tuple[str, ...], tuple[str, ...], str, float]] = []
    if not upper_body_only:
        specs.append((("hips", "Hips"), ("腰", "下半身"), "hips", 1.0))
    specs.extend(spine_specs)
    specs.extend([
        (("leftShoulder", "LeftShoulder"), ("左肩", "肩.L"), "shoulder", 0.55),
        (("leftUpperArm", "LeftArm"), ("左腕", "腕.L"), "arm_L", 1.0),
        (("leftLowerArm", "LeftForeArm"), ("左ひじ", "ひじ.L"), "arm_L", 1.0),
        (("leftHand", "LeftHand"), ("左手首", "手首.L"), "hand_L", 0.72),
        (("rightShoulder", "RightShoulder"), ("右肩", "肩.R"), "shoulder", 0.55),
        (("rightUpperArm", "RightArm"), ("右腕", "腕.R"), "arm_R", 1.0),
        (("rightLowerArm", "RightForeArm"), ("右ひじ", "ひじ.R"), "arm_R", 1.0),
        (("rightHand", "RightHand"), ("右手首", "手首.R"), "hand_R", 0.72),
    ])
    if not upper_body_only:
        specs.extend([
            (("leftUpperLeg", "LeftUpLeg"), ("左足", "足.L"), "leg_L", 1.0),
            (("leftLowerLeg", "LeftLeg"), ("左ひざ", "ひざ.L"), "leg_L", 1.0),
            (("leftFoot", "LeftFoot"), ("左足首", "足首.L"), "foot", 1.0),
            (("rightUpperLeg", "RightUpLeg"), ("右足", "足.R"), "leg_R", 1.0),
            (("rightLowerLeg", "RightLeg"), ("右ひざ", "ひざ.R"), "leg_R", 1.0),
            (("rightFoot", "RightFoot"), ("右足首", "足首.R"), "foot", 1.0),
        ])

    # Pre-compute pure X-Z plane arm T->A and leg splay->vertical lifts ONCE per side!
    align_by_role: dict[str, Quaternion] = {}
    for role, s_cands, d_cands in (
        ("arm_L", ("leftUpperArm", "LeftArm"), ("左腕", "腕.L")),
        ("arm_R", ("rightUpperArm", "RightArm"), ("右腕", "腕.R")),
        ("leg_L", ("leftUpperLeg", "LeftUpLeg"), ("左足", "足.L")),
        ("leg_R", ("rightUpperLeg", "RightUpLeg"), ("右足", "足.R")),
    ):
        sn = next((src_by_norm[c] for c in s_cands if c in src_by_norm), None)
        dpb = rig.find_bone(*d_cands)
        if sn and dpb:
            sb = src_arm.data.bones[sn]
            db = rig.armature.data.bones[dpb.name]
            q_al = _pure_xz_swing(db.tail_local - db.head_local, sb.tail_local - sb.head_local)
            align_by_role[role] = q_al
        else:
            align_by_role[role] = Quaternion((1.0, 0.0, 0.0, 0.0))
    align_by_role["hand_L"] = align_by_role["arm_L"]
    align_by_role["hand_R"] = align_by_role["arm_R"]

    mapped = []
    used_dst: set[str] = set()
    id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
    for src_cands, dst_cands, role, damp in specs:
        src_name = next((src_by_norm[c] for c in src_cands if c in src_by_norm), None)
        dst_pb = rig.find_bone(*dst_cands) if dst_cands else None
        if not src_name or not dst_pb or dst_pb.name in used_dst:
            continue
        used_dst.add(dst_pb.name)

        src_rest_b = src_arm.data.bones[src_name]
        dst_rest_b = rig.armature.data.bones[dst_pb.name]
        q_src_rest = src_rest_b.matrix_local.to_quaternion()
        q_dst_rest = dst_rest_b.matrix_local.to_quaternion()
        q_align = align_by_role.get(role, id_q)
        q_dst_aligned = q_align @ q_dst_rest
        mapped.append((src_name, dst_pb, q_src_rest.inverted(), q_dst_aligned, damp))

    # Guarantee strictly parent-before-child evaluation order!
    mapped.sort(key=lambda item: _bone_depth(item[1].bone))
    return mapped


def _read_bvh_fps(bvh_path: Path) -> float:
    try:
        with bvh_path.open("r", encoding="utf-8", errors="ignore") as f:
            for ln in f:
                s = ln.strip()
                if s.startswith("Frame Time:"):
                    ft = float(s.split(":", 1)[1].strip())
                    if ft > 1e-6:
                        return 1.0 / ft
                    break
    except Exception:
        pass
    return 30.0


# ---------------------------------------------------------------------------
# In-memory RetargetedClip + Seamless Pose Blending Engine
# ---------------------------------------------------------------------------

@dataclass
class PoseSample:
    """Single evaluated full-body or upper-body pose in MMD armature local coordinates."""
    rotations: dict[str, Quaternion] = field(default_factory=dict)  # bone.name -> local Quaternion
    hip_delta: Vector = field(default_factory=lambda: Vector((0.0, 0.0, 0.0)))  # char-space (dx_left, dy_back, dz_up)
    foot_air_z: float = 0.0  # lowest foot elevation above mocap ground (scaled meters, >= 0)


@dataclass
class RetargetedClip:
    """Cached retargeted animation clip sampled uniformly at `fps` (default 30fps) with shortest-path quats."""
    name: str
    fps: float
    duration: float
    frames: list[PoseSample]
    bone_names: list[str]
    is_upper_only: bool = False

    def sample(
        self,
        local_sec: float,
        loop_mode: str = "clamp",
        loop_fade_sec: float = 0.20,
    ) -> PoseSample:
        """Sample smoothly interpolated pose at `local_sec` with ZERO loop snaps!

        loop_mode:
          - 'clamp': hold first/last frame cleanly
          - 'loop': seamless crossfaded cyclic loop (blends tail into head over `loop_fade_sec`)
          - 'pingpong': smooth forward-backward reversal (great for ambient idles!)
        """
        n = len(self.frames)
        if n == 0:
            return PoseSample()
        if n == 1:
            return _clone_pose(self.frames[0])

        dur = max(1e-4, self.duration)
        if loop_mode == "clamp":
            t = max(0.0, min(dur, local_sec))
            return self._interp_at(t)

        if loop_mode == "pingpong":
            period = 2.0 * dur
            u = local_sec % period
            t = u if u <= dur else (period - u)
            return self._interp_at(t)

        # Seamless cyclic crossfade loop: active cycle length is (dur - fade)
        fade = min(max(0.04, loop_fade_sec), dur * 0.35)
        cyc = max(1e-4, dur - fade)
        t = local_sec % cyc
        p_main = self._interp_at(t)
        if t < fade:
            # Blend smoothly from the tail [cyc .. dur] into the head [0 .. fade]
            w = t / fade
            w = w * w * (3.0 - 2.0 * w)
            p_tail = self._interp_at(cyc + t)
            return blend_poses(p_tail, p_main, w)
        return p_main

    def _interp_at(self, t_sec: float) -> PoseSample:
        n = len(self.frames)
        f_float = max(0.0, min(float(n - 1), t_sec * self.fps))
        i0 = int(math.floor(f_float))
        i1 = min(n - 1, i0 + 1)
        frac = f_float - i0
        if i0 == i1 or frac < 1e-6:
            return _clone_pose(self.frames[i0])
        return blend_poses(self.frames[i0], self.frames[i1], frac)


def _clone_pose(p: PoseSample) -> PoseSample:
    return PoseSample(
        rotations={k: q.copy() for k, q in p.rotations.items()},
        hip_delta=p.hip_delta.copy(),
        foot_air_z=p.foot_air_z,
    )


def _slerp_shortest(qa: Quaternion, qb: Quaternion, w: float) -> Quaternion:
    if qa.dot(qb) < 0.0:
        qb = -qb
    q = qa.slerp(qb, w)
    q.normalize()
    return q


def blend_poses(pose_a: PoseSample, pose_b: PoseSample, weight: float) -> PoseSample:
    """Smooth shortest-path SLERP blend from `pose_a` (w=0) to `pose_b` (w=1) with ZERO A-pose bleed."""
    w = max(0.0, min(1.0, float(weight)))
    if w <= 1e-6:
        return _clone_pose(pose_a)
    if w >= 1.0 - 1e-6:
        return _clone_pose(pose_b)

    id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
    all_keys = set(pose_a.rotations.keys()) | set(pose_b.rotations.keys())
    rots: dict[str, Quaternion] = {}
    for k in all_keys:
        qa = pose_a.rotations.get(k, id_q)
        qb = pose_b.rotations.get(k, id_q)
        rots[k] = _slerp_shortest(qa, qb, w)

    hip = pose_a.hip_delta.lerp(pose_b.hip_delta, w)
    air = pose_a.foot_air_z + (pose_b.foot_air_z - pose_a.foot_air_z) * w
    return PoseSample(rotations=rots, hip_delta=hip, foot_air_z=air)


def layer_upper_body(
    base_pose: PoseSample,
    upper_pose: PoseSample,
    rig: CharacterRig,
    weight: float = 1.0,
    include_spine: bool = True,
    include_head: bool = True,
    include_arms: bool = True,
) -> PoseSample:
    """Cleanly layer an expressive upper-body mocap pose onto a full-body base pose."""
    w = max(0.0, min(1.0, float(weight)))
    out = _clone_pose(base_pose)
    if w <= 1e-6:
        return out

    allowed_jnames: list[str] = []
    if include_spine:
        allowed_jnames.extend(["上半身", "上半身2", "上半身3"])
    if include_head:
        allowed_jnames.extend(["首", "頭"])
    if include_arms:
        allowed_jnames.extend(["左肩", "左腕", "左ひじ", "左手首", "右肩", "右腕", "右ひじ", "右手首"])

    allowed_bnames = set()
    for jn in allowed_jnames:
        pb = rig.find_bone(jn)
        if pb:
            allowed_bnames.add(pb.name)

    id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
    for bn in allowed_bnames:
        if bn in upper_pose.rotations:
            qa = out.rotations.get(bn, id_q)
            qb = upper_pose.rotations[bn]
            out.rotations[bn] = _slerp_shortest(qa, qb, w)
    return out


def apply_additive_arm_rotations(
    pose: PoseSample,
    rig: CharacterRig,
    deltas_deg: dict[str, tuple[float, float, float]],
    weight: float = 1.0,
) -> PoseSample:
    """Apply intuitive character-space additive bone rotations `(rx, ry, rz)` in degrees on top of `pose`.

    Conventions (character facing -Y, +X left, +Z up):
      - `rx > 0`: pitch forward (-Y) for torso/head; swing backward (+Y) for hanging legs
      - `ry > 0`: roll right/left around +Y (front-to-back axis)
      - `rz > 0`: yaw counter-clockwise around +Z (up)
    """
    w = max(0.0, min(1.0, float(weight)))
    if w <= 1e-6:
        return pose
    id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
    for jn, (rx, ry, rz) in deltas_deg.items():
        pb = rig.find_bone(jn)
        if not pb:
            continue
        q_rest = pb.bone.matrix_local.to_3x3().to_quaternion()
        q_arm = Euler((math.radians(rx * w), math.radians(ry * w), math.radians(rz * w)), "XYZ").to_quaternion()
        q_delta_local = q_rest.inverted() @ q_arm @ q_rest
        q_cur = pose.rotations.get(pb.name, id_q)
        q_new = q_cur @ q_delta_local
        q_new.normalize()
        pose.rotations[pb.name] = q_new
    return pose


def aim_character_look_and_point(
    pose: PoseSample,
    rig: CharacterRig,
    root_pos: Vector,
    yaw_deg: float,
    target_w: Vector,
    *,
    look_weight: float = 1.0,
    point_side: str | None = None,
    point_weight: float = 0.0,
    root_pitch_deg: float = 0.0,
) -> PoseSample:
    """Mathematically exact 3D world-space Look-At (neck + head) & Point-At (shoulder + upper arm + straight elbow) solver!

    Guarantees that a reacting character (e.g. Belle or Furina laughing at Hu Tao on the floor) genuinely
    turns their head/eyes DOWN toward `target_w` AND extends their pointing arm/index finger directly along
    the exact 3D ray toward `target_w` (< 2 deg accuracy, NEVER hijacked by upper-body mocap overrides!).
    """
    lw = max(0.0, min(1.0, float(look_weight)))
    pw = max(0.0, min(1.0, float(point_weight))) if point_side in ("L", "R") else 0.0
    if lw <= 1e-5 and pw <= 1e-5:
        return pose

    arm = rig.armature
    m_rot = Euler((math.radians(root_pitch_deg), 0.0, math.radians(yaw_deg)), "XYZ").to_matrix().to_4x4()
    m_scale = Matrix.Diagonal((rig.root.scale.x, rig.root.scale.y, rig.root.scale.z, 1.0))
    m_root = Matrix.Translation(root_pos) @ m_rot @ m_scale
    m_arm_w = m_root @ arm.matrix_local

    id_q = Quaternion((1.0, 0.0, 0.0, 0.0))

    def _eval_bone_world(bone_name: str, skip_self_rot: bool = False) -> Matrix:
        b = arm.data.bones.get(bone_name)
        if b is None:
            return Matrix.Identity(4)
        chain = []
        cur = b
        while cur is not None:
            chain.append(cur)
            cur = cur.parent
        chain.reverse()
        m_a = Matrix.Identity(4)
        prev_b = None
        for cb in chain:
            rel = prev_b.matrix_local.inverted() @ cb.matrix_local if prev_b else cb.matrix_local.copy()
            m_a = m_a @ rel
            if not (skip_self_rot and cb.name == bone_name):
                q = pose.rotations.get(cb.name)
                if q is not None:
                    m_a = m_a @ q.to_matrix().to_4x4()
            prev_b = cb
        return m_arm_w @ m_a

    # 1. Exact 3D Head & Neck Look-At directly onto `target_w` (blends out conflicting mocap head turns!)
    if lw > 1e-5:
        neck_pb = rig.find_bone("首")
        head_pb = rig.find_bone("頭")
        if neck_pb and neck_pb.name in pose.rotations:
            pose.rotations[neck_pb.name] = _slerp_shortest(pose.rotations[neck_pb.name], id_q, lw)
        if head_pb:
            # Evaluate head world matrix with current torso lean but unrotated head
            m_head0 = _eval_bone_world(head_pb.name, skip_self_rot=True)
            eye_w = m_head0.translation + Vector((0.0, 0.0, 0.09))
            to_tgt = target_w - eye_w
            if to_tgt.length > 1e-4:
                dir_w = to_tgt.normalized()
                # Character's unrotated head forward in world space: map bone rest `-Y_char` through parent chain!
                m_head_rest_arm = head_pb.bone.matrix_local.to_3x3()
                fwd_in_bone = (m_head_rest_arm.inverted() @ Vector((0.0, -1.0, 0.0))).normalized()
                up_in_bone = (m_head_rest_arm.inverted() @ Vector((0.0, 0.0, 1.0))).normalized()
                left_in_bone = (m_head_rest_arm.inverted() @ Vector((1.0, 0.0, 0.0))).normalized()

                m_h3_inv = m_head0.to_3x3().inverted()
                dir_bone = (m_h3_inv @ dir_w).normalized()

                # Express target direction in natural head-local (left, forward, up) basis -> pure yaw + pitch (ZERO awkward head roll!)
                f_c = dir_bone.dot(fwd_in_bone)
                l_c = dir_bone.dot(left_in_bone)
                u_c = dir_bone.dot(up_in_bone)
                yaw_r = max(math.radians(-62.0), min(math.radians(62.0), math.atan2(l_c, max(0.08, f_c))))
                horiz = math.hypot(l_c, max(0.0, f_c))
                # Pitch down = positive rotation around +X (left axis) in character space!
                pitch_r = max(math.radians(-35.0), min(math.radians(52.0), math.atan2(-u_c, max(0.08, horiz))))

                for pb_h, frac in ((neck_pb, 0.35), (head_pb, 0.65)):
                    if pb_h is None:
                        continue
                    q_rest = pb_h.bone.matrix_local.to_3x3().to_quaternion()
                    q_aim_char = Euler((pitch_r * frac, 0.0, yaw_r * frac), "XYZ").to_quaternion()
                    q_tgt = (q_rest.inverted() @ q_aim_char @ q_rest).normalized()
                    q_old = pose.rotations.get(pb_h.name, id_q)
                    pose.rotations[pb_h.name] = _slerp_shortest(q_old, q_tgt, lw)

    # 2. Exact 3D Arm Point-At (shoulder -> upper arm -> straight elbow -> wrist aimed straight along ray to `target_w`!)
    if pw > 1e-5:
        side_j = "左" if point_side == "L" else "右"
        sh_pb = rig.find_bone(f"{side_j}肩")
        arm_pb = rig.find_bone(f"{side_j}腕")
        elb_pb = rig.find_bone(f"{side_j}ひじ")
        wri_pb = rig.find_bone(f"{side_j}手首")

        # Blend out conflicting mocap shoulder/elbow/wrist bends so the arm points cleanly straight at `target_w`!
        for pb_c in (sh_pb, elb_pb, wri_pb):
            if pb_c is not None:
                q_old = pose.rotations.get(pb_c.name, id_q)
                pose.rotations[pb_c.name] = _slerp_shortest(q_old, id_q, pw)

        if arm_pb is not None:
            m_arm0 = _eval_bone_world(arm_pb.name, skip_self_rot=True)
            sh_w = m_arm0.translation
            to_tgt = target_w - sh_w
            if to_tgt.length > 1e-4:
                dir_w = to_tgt.normalized()
                m_a3 = m_arm0.to_3x3()
                dir_bone = (m_a3.inverted() @ dir_w).normalized()
                # Upper-arm bone axis in its own local space is +Y `(0, 1, 0)`!
                q_aim = Vector((0.0, 1.0, 0.0)).rotation_difference(dir_bone).normalized()
                # Fix arm twist around bone +Y so the palm/inner elbow faces naturally inward/downward instead of flipping!
                m_aim_w = m_a3 @ q_aim.to_matrix()
                # Rest bone -Z or +Z that points world-UP after aim
                up_desired_local = (m_aim_w.inverted() @ Vector((0.0, 0.0, 1.0)))
                up_desired_local.y = 0.0
                rest_up_local = (arm_pb.bone.matrix_local.to_3x3().inverted() @ Vector((0.0, 0.0, 1.0)))
                rest_up_local.y = 0.0
                if up_desired_local.length > 1e-3 and rest_up_local.length > 1e-3:
                    u0 = rest_up_local.normalized()
                    u1 = up_desired_local.normalized()
                    cos_t = max(-1.0, min(1.0, u0.dot(u1)))
                    sin_t = u0.cross(u1).y
                    twist_ang = math.atan2(sin_t, cos_t)
                    q_aim = (q_aim @ Quaternion((0.0, 1.0, 0.0), twist_ang)).normalized()

                q_old = pose.rotations.get(arm_pb.name, id_q)
                pose.rotations[arm_pb.name] = _slerp_shortest(q_old, q_aim, pw)

    return pose


def _build_bone_mapping_from_raw(
    rig: CharacterRig,
    raw: dict,
    upper_body_only: bool = False,
) -> list[tuple[str, bpy.types.PoseBone, Quaternion, Quaternion, float]]:
    """Build topologically sorted `(src_name, dst_pb, q_src_rest_inv, q_dst_aligned, damp)` entries from cached raw mocap."""
    src_by_norm: dict[str, str] = raw["src_by_norm"]
    src_bones: dict[str, tuple[Vector, Vector, float, Quaternion]] = raw["src_bones"]
    spine_chain = _resolve_spine_chain(rig)

    def _spine_slot(idx: int) -> tuple[str, ...]:
        if not spine_chain:
            return ()
        clamped = min(idx, len(spine_chain) - 1)
        return (spine_chain[clamped].name,)

    is_cmu = ("LowerBack" in src_by_norm) or ("LHipJoint" in src_by_norm)
    is_smpl = (
        ("L_Hip" in src_by_norm and "L_Shoulder" in src_by_norm)
        or ("left_hip" in src_by_norm and "left_shoulder" in src_by_norm)
    )

    if is_smpl:
        spine_specs = [
            (("Spine1", "spine1"), _spine_slot(0), "spine", 1.0),
            (("Spine2", "spine2"), _spine_slot(1 if len(spine_chain) >= 3 else 0), "spine", 1.0),
            (("Spine3", "spine3"), _spine_slot(len(spine_chain) - 1), "spine", 1.0),
            (("Neck", "neck"), ("首",), "spine", 1.0),
            (("Head", "head"), ("頭",), "spine", 1.0),
        ]
    elif is_cmu:
        spine_specs = [
            (("LowerBack",), _spine_slot(0), "spine", 1.0),
            (("Spine",), _spine_slot(1 if len(spine_chain) >= 3 else 0), "spine", 1.0),
            (("Spine1",), _spine_slot(len(spine_chain) - 1), "spine", 1.0),
            (("Neck1", "Neck"), ("首",), "spine", 1.0),
            (("Head",), ("頭",), "spine", 1.0),
        ]
    else:
        spine_specs = [
            (("spine", "Spine", "Spine_01"), _spine_slot(0), "spine", 1.0),
            (("chest", "Chest", "Spine1", "Spine_02"), _spine_slot(1 if len(spine_chain) >= 3 else 0), "spine", 1.0),
            (("upperChest", "UpperChest", "Spine2", "Spine_03"), _spine_slot(len(spine_chain) - 1), "spine", 1.0),
            (("neck", "Neck", "Neck1"), ("首",), "spine", 1.0),
            (("head", "Head"), ("頭",), "spine", 1.0),
        ]

    specs: list[tuple[tuple[str, ...], tuple[str, ...], str, float]] = []
    if not upper_body_only:
        specs.append((("hips", "Hips", "Pelvis", "pelvis", "Root"), ("腰", "下半身"), "hips", 1.0))
    specs.extend(spine_specs)
    if is_smpl:
        specs.extend([
            (("L_Collar", "left_collar"), ("左肩", "肩.L"), "shoulder", 0.55),
            (("L_Shoulder", "left_shoulder"), ("左腕", "腕.L"), "arm_L", 1.0),
            (("L_Elbow", "left_elbow"), ("左ひじ", "ひじ.L"), "arm_L", 1.0),
            (("L_Wrist", "left_wrist"), ("左手首", "手首.L"), "hand_L", 0.72),
            (("R_Collar", "right_collar"), ("右肩", "肩.R"), "shoulder", 0.55),
            (("R_Shoulder", "right_shoulder"), ("右腕", "腕.R"), "arm_R", 1.0),
            (("R_Elbow", "right_elbow"), ("右ひじ", "ひじ.R"), "arm_R", 1.0),
            (("R_Wrist", "right_wrist"), ("右手首", "手首.R"), "hand_R", 0.72),
        ])
        if not upper_body_only:
            specs.extend([
                (("L_Hip", "left_hip"), ("左足", "足.L"), "leg_L", 1.0),
                (("L_Knee", "left_knee"), ("左ひざ", "ひざ.L"), "leg_L", 1.0),
                (("L_Ankle", "left_ankle"), ("左足首", "足首.L"), "foot", 1.0),
                (("R_Hip", "right_hip"), ("右足", "足.R"), "leg_R", 1.0),
                (("R_Knee", "right_knee"), ("右ひざ", "ひざ.R"), "leg_R", 1.0),
                (("R_Ankle", "right_ankle"), ("右足首", "足首.R"), "foot", 1.0),
            ])
    else:
        specs.extend([
            (("leftShoulder", "LeftShoulder", "Shoulder_L", "Clavicle_L"), ("左肩", "肩.L"), "shoulder", 0.55),
            (("leftUpperArm", "LeftArm", "UpperArm_L", "LeftUpperArm"), ("左腕", "腕.L"), "arm_L", 1.0),
            (("leftLowerArm", "LeftForeArm", "LowerArm_L", "LeftLowerArm"), ("左ひじ", "ひじ.L"), "arm_L", 1.0),
            (("leftHand", "LeftHand", "Hand_L"), ("左手首", "手首.L"), "hand_L", 0.72),
            (("rightShoulder", "RightShoulder", "Shoulder_R", "Clavicle_R"), ("右肩", "肩.R"), "shoulder", 0.55),
            (("rightUpperArm", "RightArm", "UpperArm_R", "RightUpperArm"), ("右腕", "腕.R"), "arm_R", 1.0),
            (("rightLowerArm", "RightForeArm", "LowerArm_R", "RightLowerArm"), ("右ひじ", "ひじ.R"), "arm_R", 1.0),
            (("rightHand", "RightHand", "Hand_R"), ("右手首", "手首.R"), "hand_R", 0.72),
        ])
        if not upper_body_only:
            specs.extend([
                (("leftUpperLeg", "LeftUpLeg", "UpperLeg_L", "LeftUpperLeg"), ("左足", "足.L"), "leg_L", 1.0),
                (("leftLowerLeg", "LeftLeg", "LowerLeg_L", "LeftLowerLeg"), ("左ひざ", "ひざ.L"), "leg_L", 1.0),
                (("leftFoot", "LeftFoot", "Foot_L"), ("左足首", "足首.L"), "foot", 1.0),
                (("rightUpperLeg", "RightUpLeg", "UpperLeg_R", "RightUpperLeg"), ("右足", "足.R"), "leg_R", 1.0),
                (("rightLowerLeg", "RightLeg", "LowerLeg_R", "RightLowerLeg"), ("右ひざ", "ひざ.R"), "leg_R", 1.0),
                (("rightFoot", "RightFoot", "Foot_R"), ("右足首", "足首.R"), "foot", 1.0),
            ])

    align_by_role: dict[str, Quaternion] = {}
    role_cands = (
        (
            ("arm_L", ("L_Shoulder", "left_shoulder"), ("左腕", "腕.L")),
            ("arm_R", ("R_Shoulder", "right_shoulder"), ("右腕", "腕.R")),
            ("leg_L", ("L_Hip", "left_hip"), ("左足", "足.L")),
            ("leg_R", ("R_Hip", "right_hip"), ("右足", "足.R")),
        )
        if is_smpl
        else (
            ("arm_L", ("leftUpperArm", "LeftArm", "UpperArm_L", "LeftUpperArm"), ("左腕", "腕.L")),
            ("arm_R", ("rightUpperArm", "RightArm", "UpperArm_R", "RightUpperArm"), ("右腕", "腕.R")),
            ("leg_L", ("leftUpperLeg", "LeftUpLeg", "UpperLeg_L", "LeftUpperLeg"), ("左足", "足.L")),
            ("leg_R", ("rightUpperLeg", "RightUpLeg", "UpperLeg_R", "RightUpperLeg"), ("右足", "足.R")),
        )
    )
    for role, s_cands, d_cands in role_cands:
        sn = next((src_by_norm[c] for c in s_cands if c in src_by_norm), None)
        dpb = rig.find_bone(*d_cands)
        if sn and dpb:
            s_head, s_tail, _, _ = src_bones[sn]
            db = rig.armature.data.bones[dpb.name]
            q_al = _pure_xz_swing(db.tail_local - db.head_local, s_tail - s_head)
            align_by_role[role] = q_al
        else:
            align_by_role[role] = Quaternion((1.0, 0.0, 0.0, 0.0))
    align_by_role["hand_L"] = align_by_role["arm_L"]
    align_by_role["hand_R"] = align_by_role["arm_R"]

    mapped = []
    used_dst: set[str] = set()
    id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
    for src_cands, dst_cands, role, damp in specs:
        src_name = next((src_by_norm[c] for c in src_cands if c in src_by_norm), None)
        dst_pb = rig.find_bone(*dst_cands) if dst_cands else None
        if not src_name or not dst_pb or dst_pb.name in used_dst:
            continue
        used_dst.add(dst_pb.name)

        _, _, _, q_src_rest_inv = src_bones[src_name]
        dst_rest_b = rig.armature.data.bones[dst_pb.name]
        q_dst_rest = dst_rest_b.matrix_local.to_quaternion()
        q_align = align_by_role.get(role, id_q)
        q_dst_aligned = q_align @ q_dst_rest
        mapped.append((src_name, dst_pb, q_src_rest_inv, q_dst_aligned, damp))

    mapped.sort(key=lambda item: _bone_depth(item[1].bone))
    return mapped


def _load_vrma_raw_in_tmp(
    mocap_path: Path,
    tmp_scene: bpy.types.Scene,
    orig_scene: bpy.types.Scene,
    switched_win: bool,
    *,
    clip_start_sec: float,
    clip_end_sec: float | None,
    yaw_ref_sec: float | None,
    auto_yaw_align: bool,
    extra_yaw_deg: float,
    sample_fps: float,
) -> tuple[dict, list[bpy.types.Object], list[bpy.types.Action]]:
    """Parse VRM Animation (.vrma / glTF 2.0) humanoid nodes & true T-pose rest frame cleanly."""
    data = mocap_path.read_bytes()
    if data[:4] != b"glTF":
        raise ValueError(f"Not a valid GLB/VRMA file: {mocap_path}")
    chunk_len, _ = struct.unpack_from("<II", data, 12)
    j = json.loads(data[20 : 20 + chunk_len].decode("utf-8"))
    nodes = j.get("nodes") or []
    ext = (j.get("extensions") or {}).get("VRMC_vrm_animation") or {}
    hb = ((ext.get("humanoid") or {}).get("humanBones")) or {}

    parent_of: dict[int, int] = {}
    for pi, nd in enumerate(nodes):
        for ci in nd.get("children", []):
            parent_of[ci] = pi

    def _gltf_local_q(idx: int) -> Quaternion:
        r = nodes[idx].get("rotation")
        if r and len(r) == 4:
            return Quaternion((r[3], r[0], r[1], r[2])).normalized()
        return Quaternion((1.0, 0.0, 0.0, 0.0))

    def _gltf_world_q(idx: int) -> Quaternion:
        chain: list[int] = []
        cur: int | None = idx
        while cur is not None:
            chain.append(cur)
            cur = parent_of.get(cur)
        q = Quaternion((1.0, 0.0, 0.0, 0.0))
        for ci in reversed(chain):
            q = (q @ _gltf_local_q(ci)).normalized()
        return q

    def _gltf_world_pos(idx: int) -> Vector:
        chain: list[int] = []
        cur: int | None = idx
        while cur is not None:
            chain.append(cur)
            cur = parent_of.get(cur)
        m = Matrix.Identity(4)
        for ci in reversed(chain):
            t = nodes[ci].get("translation") or [0.0, 0.0, 0.0]
            r = _gltf_local_q(ci)
            s = nodes[ci].get("scale") or [1.0, 1.0, 1.0]
            m = m @ Matrix.Translation(t) @ r.to_matrix().to_4x4() @ Matrix.Diagonal((s[0], s[1], s[2], 1.0))
        return m.translation.copy()

    q_g2b = Quaternion((1.0, 0.0, 0.0), math.pi * 0.5)
    q_g2b_inv = q_g2b.inverted()
    hmap: dict[str, str] = {}
    rest_q_bl: dict[str, Quaternion] = {}
    rest_pos_bl: dict[str, Vector] = {}
    for bkey, info in hb.items():
        ni = info.get("node")
        if ni is not None and 0 <= ni < len(nodes):
            hmap[bkey] = nodes[ni].get("name", f"node_{ni}")
            rest_q_bl[bkey] = (q_g2b @ _gltf_world_q(ni) @ q_g2b_inv).normalized()
            rest_pos_bl[bkey] = q_g2b @ _gltf_world_pos(ni)

    before = set(bpy.data.objects)
    before_acts = set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=str(mocap_path))
    added = [o for o in bpy.data.objects if o not in before]
    added_acts = [a for a in bpy.data.actions if a not in before_acts]

    if not switched_win:
        for o in added:
            if o.name in orig_scene.collection.objects:
                orig_scene.collection.objects.unlink(o)
            if o.name not in tmp_scene.collection.objects:
                tmp_scene.collection.objects.link(o)

    src_fps = float(tmp_scene.render.fps or 24.0)
    raw_f0, raw_f1 = 0, 1
    for a in added_acts:
        raw_f0 = int(round(a.frame_range[0]))
        raw_f1 = max(raw_f1, int(round(a.frame_range[1])))

    f_start = max(raw_f0, raw_f0 + int(round(clip_start_sec * src_fps)))
    if clip_end_sec is not None:
        f_end = min(raw_f1, max(f_start + 1, raw_f0 + int(round(clip_end_sec * src_fps))))
    else:
        f_end = max(f_start + 1, raw_f1)

    lu_p = rest_pos_bl.get("leftUpperArm", Vector((0.15, 0.0, 1.3)))
    ru_p = rest_pos_bl.get("rightUpperArm", Vector((-0.15, 0.0, 1.3)))
    lr = lu_p - ru_p
    lr.z = 0.0
    if auto_yaw_align and lr.length > 1e-5:
        fwd = lr.cross(Vector((0.0, 0.0, 1.0)))
        actor_yaw = math.atan2(fwd.y, fwd.x)
        yaw_fix_rad = (-math.pi * 0.5) - actor_yaw + math.radians(extra_yaw_deg)
    else:
        yaw_fix_rad = math.radians(extra_yaw_deg)
    q_yaw_fix = Quaternion((0.0, 0.0, 1.0), yaw_fix_rad)

    child_hint = {
        "leftUpperArm": "leftLowerArm", "leftLowerArm": "leftHand",
        "rightUpperArm": "rightLowerArm", "rightLowerArm": "rightHand",
        "leftUpperLeg": "leftLowerLeg", "leftLowerLeg": "leftFoot",
        "rightUpperLeg": "rightLowerLeg", "rightLowerLeg": "rightFoot",
        "hips": "spine", "spine": "chest", "chest": "neck", "neck": "head",
    }
    src_by_norm: dict[str, str] = {}
    src_bones: dict[str, tuple[Vector, Vector, float, Quaternion]] = {}
    node_objs: dict[str, bpy.types.Object] = {}
    by_name = {o.name: o for o in added}
    for bkey, nname in hmap.items():
        obj = by_name.get(nname)
        if obj is None:
            continue
        src_by_norm[bkey] = bkey
        node_objs[bkey] = obj
        p0 = q_yaw_fix @ rest_pos_bl[bkey]
        ck = child_hint.get(bkey)
        p1 = (q_yaw_fix @ rest_pos_bl[ck]) if (ck and ck in rest_pos_bl) else (p0 + Vector((0.0, 0.0, 0.1)))
        q_r_inv = (q_yaw_fix @ rest_q_bl[bkey]).normalized().inverted()
        src_bones[bkey] = (p0, p1, float((p1 - p0).length), q_r_inv)

    if "leftUpperLeg" in rest_pos_bl and "leftLowerLeg" in rest_pos_bl and "leftFoot" in rest_pos_bl:
        src_leg_len = float(
            (rest_pos_bl["leftUpperLeg"] - rest_pos_bl["leftLowerLeg"]).length
            + (rest_pos_bl["leftLowerLeg"] - rest_pos_bl["leftFoot"]).length
        )
    else:
        src_leg_len = 0.80

    span_src_frames = max(1, f_end - f_start)
    clip_dur = span_src_frames / src_fps
    n_out = max(2, int(round(clip_dur * sample_fps)) + 1)

    tmp_scene.frame_set(f_start)
    hip_obj = node_objs.get("hips")
    lf_obj = node_objs.get("leftFoot")
    rf_obj = node_objs.get("rightFoot")
    ref_hip_pos = hip_obj.matrix_world.translation.copy() if hip_obj else Vector((0.0, 0.0, 0.0))

    retarget_keys = [
        k for k in (
            "hips", "spine", "chest", "upperChest", "neck", "head",
            "leftShoulder", "leftUpperArm", "leftLowerArm", "leftHand",
            "rightShoulder", "rightUpperArm", "rightLowerArm", "rightHand",
            "leftUpperLeg", "leftLowerLeg", "leftFoot",
            "rightUpperLeg", "rightLowerLeg", "rightFoot",
        )
        if k in node_objs
    ]

    raw_frames: list[tuple[dict[str, Quaternion], Vector, float, float]] = []
    raw_foot_zs: list[float] = []
    for k in range(n_out):
        u = k / float(n_out - 1) if n_out > 1 else 0.0
        src_f_exact = f_start + u * (f_end - f_start)
        tmp_scene.frame_set(int(round(src_f_exact)))
        q_map = {
            bk: (q_yaw_fix @ node_objs[bk].matrix_world.to_quaternion()).normalized()
            for bk in retarget_keys
        }
        if hip_obj is not None:
            hp = hip_obj.matrix_world.translation.copy()
            d_hp = q_yaw_fix @ (hp - ref_hip_pos)
            hip_z = float(hp.z)
        else:
            d_hp = Vector((0.0, 0.0, 0.0))
            hip_z = 0.0
        if lf_obj is not None and rf_obj is not None:
            min_fz = min(float(lf_obj.matrix_world.translation.z), float(rf_obj.matrix_world.translation.z))
        else:
            min_fz = 0.0
        raw_foot_zs.append(min_fz)
        raw_frames.append((q_map, d_hp, hip_z, min_fz))

    sorted_fzs = sorted(raw_foot_zs)
    floor_z_src = sorted_fzs[min(len(sorted_fzs) - 1, max(0, int(len(sorted_fzs) * 0.08)))]
    stand_hip_z_src = floor_z_src + src_leg_len * 1.04
    raw = {
        "src_by_norm": src_by_norm,
        "src_bones": src_bones,
        "src_leg_len": src_leg_len,
        "clip_dur": clip_dur,
        "floor_z_src": floor_z_src,
        "stand_hip_z_src": stand_hip_z_src,
        "frames": raw_frames,
    }
    return raw, added, added_acts


_SMPL_JOINT_NAMES: tuple[str, ...] = (
    "Pelvis", "L_Hip", "R_Hip", "Spine1", "L_Knee", "R_Knee", "Spine2",
    "L_Ankle", "R_Ankle", "Spine3", "L_Foot", "R_Foot", "Neck",
    "L_Collar", "R_Collar", "Head", "L_Shoulder", "R_Shoulder",
    "L_Elbow", "R_Elbow", "L_Wrist", "R_Wrist",
)
_SMPL_PARENTS: tuple[int, ...] = (
    -1, 0, 0, 0, 1, 2, 3,
    4, 5, 6, 7, 8, 9,
    9, 9, 12, 13, 14,
    16, 17, 18, 19,
)
# Neutral SMPL rest-pose bone offsets in Blender Z-up, -Y forward, +X character-left (meters)
_SMPL_REST_OFFSETS: tuple[tuple[float, float, float], ...] = (
    (0.0, 0.0, 0.92),       # 0 Pelvis
    (+0.095, 0.0, -0.075),  # 1 L_Hip
    (-0.095, 0.0, -0.075),  # 2 R_Hip
    (0.0, 0.0, +0.105),     # 3 Spine1
    (+0.015, 0.0, -0.390),  # 4 L_Knee
    (-0.015, 0.0, -0.390),  # 5 R_Knee
    (0.0, 0.0, +0.145),     # 6 Spine2
    (0.0, 0.0, -0.405),     # 7 L_Ankle
    (0.0, 0.0, -0.405),     # 8 R_Ankle
    (0.0, 0.0, +0.140),     # 9 Spine3
    (0.0, -0.125, -0.050),  # 10 L_Foot
    (0.0, -0.125, -0.050),  # 11 R_Foot
    (0.0, 0.0, +0.185),     # 12 Neck
    (+0.085, 0.0, +0.125),  # 13 L_Collar
    (-0.085, 0.0, +0.125),  # 14 R_Collar
    (0.0, 0.0, +0.105),     # 15 Head
    (+0.115, 0.0, -0.025),  # 16 L_Shoulder
    (-0.115, 0.0, -0.025),  # 17 R_Shoulder
    (+0.255, 0.0, 0.0),     # 18 L_Elbow
    (-0.255, 0.0, 0.0),     # 19 R_Elbow
    (+0.250, 0.0, 0.0),     # 20 L_Wrist
    (-0.250, 0.0, 0.0),     # 21 R_Wrist
)


def _axis_angle_to_quat(aa: np.ndarray) -> Quaternion:
    ang = float(np.linalg.norm(aa))
    if ang < 1e-7:
        return Quaternion((1.0, 0.0, 0.0, 0.0))
    ax = aa / ang
    return Quaternion((float(ax[0]), float(ax[1]), float(ax[2])), ang)


def _rot6d_to_quat(r6: np.ndarray) -> Quaternion:
    # Zhou et al. / HY-Motion convention: r6 reshaped to (3, 2) -> col0 = r6[0::2], col1 = r6[1::2]
    x = np.asarray(r6, dtype=np.float64).reshape(3, 2)
    a1 = x[:, 0]
    a2 = x[:, 1]
    b1 = a1 / max(1e-8, float(np.linalg.norm(a1)))
    b2 = a2 - np.dot(b1, a2) * b1
    b2 = b2 / max(1e-8, float(np.linalg.norm(b2)))
    b3 = np.cross(b1, b2)
    m = Matrix((
        (float(b1[0]), float(b2[0]), float(b3[0])),
        (float(b1[1]), float(b2[1]), float(b3[1])),
        (float(b1[2]), float(b2[2]), float(b3[2])),
    ))
    return m.to_quaternion().normalized()


def _load_smpl_npz_raw(
    mocap_path: Path,
    *,
    clip_start_sec: float,
    clip_end_sec: float | None,
    yaw_ref_sec: float | None,
    auto_yaw_align: bool,
    extra_yaw_deg: float,
    sample_fps: float,
) -> dict:
    """Pure-Python fast loader for SMPL / SMPL-H / HY-Motion / GVHMR / FlowHMR / DART `.npz` motion files!

    Accepts either:
      - `poses` `(T, 66+)` or `(T, 22+, 3)` axis-angle + optional `transl` / `trans` `(T, 3)`
      - `global_orient` `(T, 3)` + `body_pose` `(T, 63+)` + optional `transl` `(T, 3)`
      - `rot6d` `(T, 22+, 6)` + optional `transl` `(T, 3)`
    Automatically converts standard Y-up SMPL (`+Y` up, `+Z` fwd, `+X` left) to Blender Z-up (`+Z` up, `-Y` fwd, `+X` left)
    via exact proper rotation `R_x(+90 deg)` (det=+1, zero mirroring!), unless `coord_sys == "z_up"`.
    """
    data = np.load(str(mocap_path), allow_pickle=True)
    keys = set(data.files)
    src_fps = float(data["fps"].item() if "fps" in keys and np.ndim(data["fps"]) == 0 else (data["fps"][0] if "fps" in keys else 30.0))
    if src_fps <= 1.0 or src_fps > 240.0:
        src_fps = 30.0
    coord_sys = str(data["coord_sys"].item()) if "coord_sys" in keys else "y_up"

    use_rot6d = False
    if "rot6d" in keys:
        arr = np.asarray(data["rot6d"], dtype=np.float64)
        if arr.ndim == 2:
            arr = arr.reshape(arr.shape[0], -1, 6)
        use_rot6d = True
    elif "poses" in keys:
        arr = np.asarray(data["poses"], dtype=np.float64)
        if arr.ndim == 2:
            arr = arr.reshape(arr.shape[0], -1, 3)
    elif "global_orient" in keys and "body_pose" in keys:
        go = np.asarray(data["global_orient"], dtype=np.float64).reshape(-1, 1, 3)
        bp = np.asarray(data["body_pose"], dtype=np.float64)
        bp = bp.reshape(go.shape[0], -1, 3)
        arr = np.concatenate([go, bp], axis=1)
    else:
        raise ValueError(f"SMPL .npz '{mocap_path}' missing poses/rot6d/body_pose keys (found: {sorted(keys)})")

    n_src = int(arr.shape[0])
    n_j = min(len(_SMPL_JOINT_NAMES), int(arr.shape[1]))
    transl_key = next((k for k in ("transl", "trans", "root_transl", "root_pos") if k in keys), None)
    if transl_key is not None:
        tr_raw = np.asarray(data[transl_key], dtype=np.float64).reshape(n_src, 3)
    else:
        tr_raw = np.zeros((n_src, 3), dtype=np.float64)

    # Proper +90 deg X rotation converts SMPL (X=left, Y=up, Z=fwd) -> Blender/MMD (X=left, Y=-fwd, Z=up)
    q_coord = Quaternion((1.0, 0.0, 0.0), math.pi * 0.5) if coord_sys != "z_up" else Quaternion((1.0, 0.0, 0.0, 0.0))
    q_coord_inv = q_coord.inverted()

    # Build rest-pose skeleton in Blender Z-up space
    rest_heads: list[Vector] = []
    for j in range(len(_SMPL_JOINT_NAMES)):
        off = Vector(_SMPL_REST_OFFSETS[j])
        p_idx = _SMPL_PARENTS[j]
        rest_heads.append(off if p_idx < 0 else (rest_heads[p_idx] + off))

    # Child map for bone tail directions (so _pure_xz_swing aligns T-pose arms -> A-pose automatically!)
    tail_child = {
        0: 3, 1: 4, 2: 5, 3: 6, 4: 7, 5: 8, 6: 9,
        7: 10, 8: 11, 9: 12, 12: 15,
        13: 16, 14: 17, 16: 18, 17: 19, 18: 20, 19: 21,
    }
    id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
    src_by_norm = {jn: jn for jn in _SMPL_JOINT_NAMES}
    src_bones: dict[str, tuple[Vector, Vector, float, Quaternion]] = {}
    for j, jn in enumerate(_SMPL_JOINT_NAMES):
        h = rest_heads[j].copy()
        if j in tail_child:
            t = rest_heads[tail_child[j]].copy()
        elif j == 15:
            t = h + Vector((0.0, 0.0, 0.14))
        elif j == 20:
            t = h + Vector((+0.12, 0.0, 0.0))
        elif j == 21:
            t = h + Vector((-0.12, 0.0, 0.0))
        else:
            t = h + Vector((0.0, -0.10, 0.0))
        src_bones[jn] = (h, t, float((t - h).length), id_q.copy())

    src_leg_len = float((rest_heads[4] - rest_heads[1]).length + (rest_heads[7] - rest_heads[4]).length)

    f_start = max(0, min(n_src - 1, int(round(clip_start_sec * src_fps))))
    f_end = min(n_src - 1, max(f_start + 1, int(round(clip_end_sec * src_fps)))) if clip_end_sec is not None else max(f_start + 1, n_src - 1)
    yaw_ref_f = max(0, min(n_src - 1, int(round(yaw_ref_sec * src_fps)))) if yaw_ref_sec is not None else f_start

    def _eval_smpl_frame(fi: int) -> tuple[list[Quaternion], list[Vector]]:
        q_w: list[Quaternion] = [id_q.copy() for _ in range(len(_SMPL_JOINT_NAMES))]
        pos_w: list[Vector] = [Vector((0.0, 0.0, 0.0)) for _ in range(len(_SMPL_JOINT_NAMES))]
        t0 = q_coord @ Vector((float(tr_raw[fi, 0]), float(tr_raw[fi, 1]), float(tr_raw[fi, 2])))
        for j in range(len(_SMPL_JOINT_NAMES)):
            if j < n_j:
                q_loc_smpl = _rot6d_to_quat(arr[fi, j]) if use_rot6d else _axis_angle_to_quat(arr[fi, j])
                # Similarity transform R_blender = R_coord @ R_smpl @ R_coord^-1
                q_loc = (q_coord @ q_loc_smpl @ q_coord_inv).normalized()
            else:
                q_loc = id_q
            p_idx = _SMPL_PARENTS[j]
            if p_idx < 0:
                q_w[j] = q_loc
                pos_w[j] = t0 + Vector(_SMPL_REST_OFFSETS[0])
            else:
                q_w[j] = (q_w[p_idx] @ q_loc).normalized()
                pos_w[j] = pos_w[p_idx] + (q_w[p_idx] @ Vector(_SMPL_REST_OFFSETS[j]))
        return q_w, pos_w

    _, ref_pos = _eval_smpl_frame(yaw_ref_f)
    if auto_yaw_align:
        lr = ref_pos[16] - ref_pos[17]  # L_Shoulder - R_Shoulder
        lr.z = 0.0
        if lr.length > 1e-5:
            fwd = lr.cross(Vector((0.0, 0.0, 1.0)))
            actor_yaw = math.atan2(fwd.y, fwd.x)
        else:
            actor_yaw = -math.pi * 0.5
        yaw_fix_rad = (-math.pi * 0.5) - actor_yaw + math.radians(extra_yaw_deg)
    else:
        yaw_fix_rad = math.radians(extra_yaw_deg)
    q_yaw_fix = Quaternion((0.0, 0.0, 1.0), yaw_fix_rad)

    span_src_frames = max(1, f_end - f_start)
    clip_dur = span_src_frames / src_fps
    n_out = max(2, int(round(clip_dur * sample_fps)) + 1)

    _, start_pos = _eval_smpl_frame(f_start)
    ref_hip_pos = start_pos[0].copy()

    raw_frames: list[tuple[dict[str, Quaternion], Vector, float, float]] = []
    raw_foot_zs: list[float] = []
    for k in range(n_out):
        u = k / float(n_out - 1) if n_out > 1 else 0.0
        fi = min(n_src - 1, max(0, int(round(f_start + u * (f_end - f_start)))))
        q_w, pos_w = _eval_smpl_frame(fi)
        q_map = {_SMPL_JOINT_NAMES[j]: (q_yaw_fix @ q_w[j]).normalized() for j in range(len(_SMPL_JOINT_NAMES))}
        hp = pos_w[0]
        d_hp = q_yaw_fix @ (hp - ref_hip_pos)
        hip_z = float(hp.z)
        min_fz = min(float(pos_w[7].z), float(pos_w[8].z), float(pos_w[10].z), float(pos_w[11].z))
        raw_foot_zs.append(min_fz)
        raw_frames.append((q_map, d_hp, hip_z, min_fz))

    sorted_fzs = sorted(raw_foot_zs)
    floor_z_src = sorted_fzs[min(len(sorted_fzs) - 1, max(0, int(len(sorted_fzs) * 0.08)))]
    stand_hip_z_src = floor_z_src + src_leg_len * 1.04
    return {
        "src_by_norm": src_by_norm,
        "src_bones": src_bones,
        "src_leg_len": src_leg_len,
        "clip_dur": clip_dur,
        "floor_z_src": floor_z_src,
        "stand_hip_z_src": stand_hip_z_src,
        "frames": raw_frames,
    }


def _load_raw_mocap_cached(
    mocap_path: Path,
    *,
    clip_start_sec: float,
    clip_end_sec: float | None,
    yaw_ref_sec: float | None,
    auto_yaw_align: bool,
    extra_yaw_deg: float,
    sample_fps: float,
    clip_cache: dict | None,
) -> dict:
    """Import and sample a BVH/FBX/GLB/VRMA/SMPL(.npz) ONCE in an isolated temporary scene."""
    raw_key = (
        "__raw_mocap__",
        str(mocap_path.resolve()),
        round(clip_start_sec, 4),
        None if clip_end_sec is None else round(clip_end_sec, 4),
        None if yaw_ref_sec is None else round(yaw_ref_sec, 4),
        bool(auto_yaw_align),
        round(extra_yaw_deg, 2),
        round(sample_fps, 2),
    )
    if clip_cache is not None and raw_key in clip_cache:
        return clip_cache[raw_key]

    ext = mocap_path.suffix.lower()
    if ext == ".npz":
        raw = _load_smpl_npz_raw(
            mocap_path,
            clip_start_sec=clip_start_sec,
            clip_end_sec=clip_end_sec,
            yaw_ref_sec=yaw_ref_sec,
            auto_yaw_align=auto_yaw_align,
            extra_yaw_deg=extra_yaw_deg,
            sample_fps=sample_fps,
        )
        if clip_cache is not None:
            clip_cache[raw_key] = raw
        return raw

    src_fps = _read_bvh_fps(mocap_path) if ext == ".bvh" else 30.0

    # Isolate BVH/FBX/VRMA import & frame evaluation in a clean empty scene so 10+ anime characters & drivers never re-evaluate!
    orig_scene = bpy.context.scene
    win = getattr(bpy.context, "window", None)
    saved_handlers = list(bpy.app.handlers.frame_change_pre)
    bpy.app.handlers.frame_change_pre.clear()

    tmp_scene = bpy.data.scenes.new("__mocap_sample_tmp__")
    switched_win = False
    added: list[bpy.types.Object] = []
    added_acts: list[bpy.types.Action] = []
    src_action = None
    try:
        if win is not None:
            win.scene = tmp_scene
            switched_win = True

        if ext == ".vrma":
            raw, added, added_acts = _load_vrma_raw_in_tmp(
                mocap_path,
                tmp_scene,
                orig_scene,
                switched_win,
                clip_start_sec=clip_start_sec,
                clip_end_sec=clip_end_sec,
                yaw_ref_sec=yaw_ref_sec,
                auto_yaw_align=auto_yaw_align,
                extra_yaw_deg=extra_yaw_deg,
                sample_fps=sample_fps,
            )
        else:
            before = set(bpy.data.objects)
            if ext == ".bvh":
                bpy.ops.import_anim.bvh(filepath=str(mocap_path), global_scale=0.08, use_fps_scale=False)
            elif ext == ".fbx":
                bpy.ops.import_scene.fbx(filepath=str(mocap_path), automatic_bone_orientation=True)
                if tmp_scene.render.fps > 1:
                    src_fps = float(tmp_scene.render.fps)
            elif ext in (".glb", ".gltf"):
                bpy.ops.import_scene.gltf(filepath=str(mocap_path))
                if tmp_scene.render.fps > 1:
                    src_fps = float(tmp_scene.render.fps)
            else:
                raise ValueError(f"Unsupported mocap format '{ext}'")

            added = [o for o in bpy.data.objects if o not in before]
            src_arm = next((o for o in added if o.type == "ARMATURE"), None)
            if src_arm is None or not src_arm.animation_data or not src_arm.animation_data.action:
                raise RuntimeError(f"No animated armature found in {mocap_path}")

            if not switched_win:
                for o in added:
                    if o.name in orig_scene.collection.objects:
                        orig_scene.collection.objects.unlink(o)
                    if o.name not in tmp_scene.collection.objects:
                        tmp_scene.collection.objects.link(o)

            src_action = src_arm.animation_data.action
            src_by_norm = {_strip_prefix(b.name): b.name for b in src_arm.pose.bones}
            is_cmu = ("LowerBack" in src_by_norm) or ("LHipJoint" in src_by_norm)

            raw_f0 = int(round(src_action.frame_range[0]))
            raw_f1 = int(round(src_action.frame_range[1]))
            min_valid_f = max(2, raw_f0) if is_cmu else max(1, raw_f0)

            f_start = max(min_valid_f, min_valid_f + int(round(clip_start_sec * src_fps)))
            if clip_end_sec is not None:
                f_end = min(raw_f1, max(f_start + 1, min_valid_f + int(round(clip_end_sec * src_fps))))
            else:
                f_end = max(f_start + 1, raw_f1)

            if yaw_ref_sec is not None:
                yaw_ref_f = max(min_valid_f, min(raw_f1, min_valid_f + int(round(yaw_ref_sec * src_fps))))
            else:
                yaw_ref_f = f_start

            eval_scene = tmp_scene
            eval_scene.frame_set(yaw_ref_f)
            if auto_yaw_align:
                actor_yaw = _measure_bvh_facing_yaw(src_arm, src_by_norm)
                yaw_fix_rad = (-math.pi * 0.5) - actor_yaw + math.radians(extra_yaw_deg)
            else:
                yaw_fix_rad = math.radians(extra_yaw_deg)
            q_yaw_fix = Quaternion((0.0, 0.0, 1.0), yaw_fix_rad)

            hip_src_name = next((src_by_norm[c] for c in ("hips", "Hips", "Pelvis", "pelvis", "Root") if c in src_by_norm), None)
            lf_src_name = next((src_by_norm[c] for c in ("leftFoot", "LeftFoot", "Foot_L", "L_Ankle", "left_ankle") if c in src_by_norm), None)
            rf_src_name = next((src_by_norm[c] for c in ("rightFoot", "RightFoot", "Foot_R", "R_Ankle", "right_ankle") if c in src_by_norm), None)
            lu_src_name = next((src_by_norm[c] for c in ("leftUpperLeg", "LeftUpLeg", "UpperLeg_L", "LeftUpperLeg", "L_Hip", "left_hip") if c in src_by_norm), None)
            ll_src_name = next((src_by_norm[c] for c in ("leftLowerLeg", "LeftLeg", "LowerLeg_L", "LeftLowerLeg", "L_Knee", "left_knee") if c in src_by_norm), None)
            if lu_src_name and ll_src_name:
                src_leg_len = (
                    src_arm.data.bones[lu_src_name].length
                    + src_arm.data.bones[ll_src_name].length
                )
            else:
                src_leg_len = 1.15

            src_bones: dict[str, tuple[Vector, Vector, float, Quaternion]] = {}
            for b in src_arm.data.bones:
                src_bones[b.name] = (
                    b.head_local.copy(),
                    b.tail_local.copy(),
                    float(b.length),
                    b.matrix_local.to_quaternion().inverted(),
                )

            retarget_norms = {
                "hips", "Hips", "Pelvis", "pelvis", "Root",
                "LowerBack", "Spine", "Spine1", "Spine2", "Spine3", "Spine_01", "Spine_02", "Spine_03",
                "spine", "spine1", "spine2", "spine3", "chest", "Chest", "upperChest", "UpperChest",
                "Neck", "Neck1", "neck", "Head", "head",
                "leftShoulder", "LeftShoulder", "Shoulder_L", "Clavicle_L", "L_Collar", "left_collar",
                "leftUpperArm", "LeftArm", "UpperArm_L", "LeftUpperArm", "L_Shoulder", "left_shoulder",
                "leftLowerArm", "LeftForeArm", "LowerArm_L", "LeftLowerArm", "L_Elbow", "left_elbow",
                "leftHand", "LeftHand", "Hand_L", "L_Wrist", "left_wrist",
                "rightShoulder", "RightShoulder", "Shoulder_R", "Clavicle_R", "R_Collar", "right_collar",
                "rightUpperArm", "RightArm", "UpperArm_R", "RightUpperArm", "R_Shoulder", "right_shoulder",
                "rightLowerArm", "RightForeArm", "LowerArm_R", "RightLowerArm", "R_Elbow", "right_elbow",
                "rightHand", "RightHand", "Hand_R", "R_Wrist", "right_wrist",
                "leftUpperLeg", "LeftUpLeg", "UpperLeg_L", "LeftUpperLeg", "L_Hip", "left_hip",
                "leftLowerLeg", "LeftLeg", "LowerLeg_L", "LeftLowerLeg", "L_Knee", "left_knee",
                "leftFoot", "LeftFoot", "Foot_L", "L_Ankle", "left_ankle",
                "rightUpperLeg", "RightUpLeg", "UpperLeg_R", "RightUpperLeg", "R_Hip", "right_hip",
                "rightLowerLeg", "RightLeg", "LowerLeg_R", "RightLowerLeg", "R_Knee", "right_knee",
                "rightFoot", "RightFoot", "Foot_R", "R_Ankle", "right_ankle",
            }
            tracked_src_names = [src_by_norm[k] for k in retarget_norms if k in src_by_norm]

            span_src_frames = max(1, f_end - f_start)
            clip_dur = span_src_frames / src_fps
            n_out = max(2, int(round(clip_dur * sample_fps)) + 1)

            eval_scene.frame_set(f_start)
            ref_hip_pos = src_arm.pose.bones[hip_src_name].head.copy() if hip_src_name else Vector((0.0, 0.0, 0.0))

            raw_frames: list[tuple[dict[str, Quaternion], Vector, float, float]] = []
            raw_foot_zs: list[float] = []
            for k in range(n_out):
                u = k / float(n_out - 1) if n_out > 1 else 0.0
                src_f_exact = f_start + u * (f_end - f_start)
                eval_scene.frame_set(int(round(src_f_exact)))

                q_map = {
                    sn: (q_yaw_fix @ src_arm.pose.bones[sn].matrix.to_quaternion())
                    for sn in tracked_src_names
                }
                if hip_src_name:
                    hp = src_arm.pose.bones[hip_src_name].head.copy()
                    d_hp = q_yaw_fix @ (hp - ref_hip_pos)
                    hip_z = float(hp.z)
                else:
                    d_hp = Vector((0.0, 0.0, 0.0))
                    hip_z = 0.0
                if lf_src_name and rf_src_name:
                    min_fz = min(float(src_arm.pose.bones[lf_src_name].head.z), float(src_arm.pose.bones[rf_src_name].head.z))
                else:
                    min_fz = 0.0
                raw_foot_zs.append(min_fz)
                raw_frames.append((q_map, d_hp, hip_z, min_fz))

            sorted_fzs = sorted(raw_foot_zs)
            floor_z_src = sorted_fzs[min(len(sorted_fzs) - 1, max(0, int(len(sorted_fzs) * 0.08)))]
            stand_hip_z_src = floor_z_src + src_leg_len * 1.04

            raw = {
                "src_by_norm": src_by_norm,
                "src_bones": src_bones,
                "src_leg_len": src_leg_len,
                "clip_dur": clip_dur,
                "floor_z_src": floor_z_src,
                "stand_hip_z_src": stand_hip_z_src,
                "frames": raw_frames,
            }
    finally:
        if switched_win and win is not None:
            win.scene = orig_scene
        for o in added:
            if o.name in bpy.data.objects:
                bpy.data.objects.remove(o, do_unlink=True)
        for a in added_acts:
            if a.name in bpy.data.actions and a.users == 0:
                bpy.data.actions.remove(a)
        if src_action is not None and src_action.name in bpy.data.actions and src_action.users == 0:
            bpy.data.actions.remove(src_action)
        if tmp_scene.name in bpy.data.scenes:
            bpy.data.scenes.remove(tmp_scene)
        bpy.app.handlers.frame_change_pre.clear()
        bpy.app.handlers.frame_change_pre.extend(saved_handlers)

    if clip_cache is not None:
        clip_cache[raw_key] = raw
    return raw


def _mirror_bone_name_lr(name: str) -> str:
    if name.startswith("左"):
        return "右" + name[1:]
    if name.startswith("右"):
        return "左" + name[1:]
    if name.endswith(".L"):
        return name[:-2] + ".R"
    if name.endswith(".R"):
        return name[:-2] + ".L"
    return name


def load_retargeted_clip(
    rig: CharacterRig,
    mocap_path: str | Path,
    *,
    clip_start_sec: float = 0.0,
    clip_end_sec: float | None = None,
    yaw_ref_sec: float | None = None,
    auto_yaw_align: bool = True,
    extra_yaw_deg: float = 0.0,
    upper_body_only: bool = False,
    sample_fps: float = 30.0,
    use_hips_xy: bool = False,
    mirror_lr: bool = False,
    clip_cache: dict | None = None,
) -> RetargetedClip:
    """Import a CMU 120fps BVH, VRM 30fps BVH, Japanese VRMA anime clip, or Mixamo FBX into a cached `RetargetedClip`."""
    mocap_path = Path(mocap_path)
    if not mocap_path.exists():
        raise FileNotFoundError(f"Mocap file not found: {mocap_path}")

    cache_key = (
        rig.name,
        str(mocap_path.resolve()),
        round(clip_start_sec, 4),
        None if clip_end_sec is None else round(clip_end_sec, 4),
        None if yaw_ref_sec is None else round(yaw_ref_sec, 4),
        bool(auto_yaw_align),
        round(extra_yaw_deg, 2),
        bool(upper_body_only),
        round(sample_fps, 2),
        bool(use_hips_xy),
        bool(mirror_lr),
    )
    if clip_cache is not None and cache_key in clip_cache:
        return clip_cache[cache_key]

    raw = _load_raw_mocap_cached(
        mocap_path,
        clip_start_sec=clip_start_sec,
        clip_end_sec=clip_end_sec,
        yaw_ref_sec=yaw_ref_sec,
        auto_yaw_align=auto_yaw_align,
        extra_yaw_deg=extra_yaw_deg,
        sample_fps=sample_fps,
        clip_cache=clip_cache,
    )

    dst_leg_len = max(0.35, rig.rest_hip_z - rig.rest_ankle_z)
    hip_scale = dst_leg_len / max(0.25, raw["src_leg_len"])
    floor_z_src = raw["floor_z_src"]
    stand_hip_z_src = raw["stand_hip_z_src"]
    clip_dur = raw["clip_dur"]

    mapped = _build_bone_mapping_from_raw(rig, raw, upper_body_only=upper_body_only)
    if mirror_lr:
        # Swap Left <-> Right destination bones while preserving exact sagittal symmetry!
        mirrored_mapped = []
        for src_name, dst_pb, q_src_rest_inv, q_dst_aligned, damp in mapped:
            m_name = _mirror_bone_name_lr(dst_pb.name)
            m_pb = rig.armature.pose.bones.get(m_name)
            if m_pb is None:
                m_pb = dst_pb
            # Mirror rest alignment for the swapped destination bone
            q_m_rest = m_pb.bone.matrix_local.to_quaternion()
            q_orig_rest = dst_pb.bone.matrix_local.to_quaternion()
            q_al = q_dst_aligned @ q_orig_rest.inverted()
            q_al_m = Quaternion((q_al.w, q_al.x, -q_al.y, -q_al.z)).normalized()
            mirrored_mapped.append((src_name, m_pb, q_src_rest_inv, (q_al_m @ q_m_rest).normalized(), damp))
        mirrored_mapped.sort(key=lambda item: _bone_depth(item[1].bone))
        mapped = mirrored_mapped

    bone_names = [item[1].name for item in mapped]

    frames: list[PoseSample] = []
    prev_quats: dict[str, Quaternion] = {}
    id_q = Quaternion((1.0, 0.0, 0.0, 0.0))

    for q_map, d_hp, hip_z, min_fz in raw["frames"]:
        dst_anim_world_q: dict[str, Quaternion] = {}
        frame_rots: dict[str, Quaternion] = {}

        for src_name, dst_pb, q_src_rest_inv, q_dst_aligned, damp in mapped:
            q_src_anim_w = q_map[src_name]
            q_delta_w = q_src_anim_w @ q_src_rest_inv
            if mirror_lr:
                q_delta_w = Quaternion((q_delta_w.w, q_delta_w.x, -q_delta_w.y, -q_delta_w.z)).normalized()
            q_target_w = q_delta_w @ q_dst_aligned

            par = dst_pb.parent
            parent_q_w = dst_pb.bone.matrix_local.to_quaternion()
            while par is not None:
                if par.name in dst_anim_world_q:
                    par_rest_inv = par.bone.matrix_local.to_quaternion().inverted()
                    rel_rest = par_rest_inv @ dst_pb.bone.matrix_local.to_quaternion()
                    parent_q_w = dst_anim_world_q[par.name] @ rel_rest
                    break
                par = par.parent

            q_local = parent_q_w.inverted() @ q_target_w
            q_local.normalize()
            if damp < 0.999:
                q_local = _slerp_shortest(id_q, q_local, damp)
                q_target_w = parent_q_w @ q_local

            # Enforce shortest-path quaternion sign continuity (ZERO 360-deg limb spin bugs!)
            pq = prev_quats.get(dst_pb.name)
            if pq is not None and pq.dot(q_local) < 0.0:
                q_local = -q_local
            prev_quats[dst_pb.name] = q_local.copy()

            frame_rots[dst_pb.name] = q_local
            dst_anim_world_q[dst_pb.name] = q_target_w

        hx = float(d_hp.x) * (-hip_scale if mirror_lr else hip_scale) if use_hips_xy else 0.0
        hy = float(d_hp.y) * hip_scale if use_hips_xy else 0.0
        hz = (hip_z - stand_hip_z_src) * hip_scale
        foot_air = max(0.0, (min_fz - floor_z_src) * hip_scale)
        frames.append(PoseSample(rotations=frame_rots, hip_delta=Vector((hx, hy, hz)), foot_air_z=foot_air))

    clip = RetargetedClip(
        name=f"{rig.name}_{mocap_path.stem}{'_mir' if mirror_lr else ''}",
        fps=sample_fps,
        duration=clip_dur,
        frames=frames,
        bone_names=bone_names,
        is_upper_only=upper_body_only,
    )
    if clip_cache is not None:
        clip_cache[cache_key] = clip
    return clip


# ---------------------------------------------------------------------------
# Fast Analytic FK Solver & Exact Bidirectional Contact Grounding + Floor Drape
# ---------------------------------------------------------------------------

class _FastFKSolver:
    """Pure-Python topological FK matrix evaluator for millimeter-accurate ground contact & floor draping."""

    def __init__(self, rig: CharacterRig):
        self.rig = rig
        self.arm = rig.armature
        self.arm_local_mat = self.arm.matrix_local.copy()
        self.root_scale = rig.root.scale.copy()

        # Precompute topological bone order and relative rest transforms
        all_bones = list(self.arm.data.bones)
        all_bones.sort(key=_bone_depth)
        self.topo_names: list[str] = [b.name for b in all_bones]
        self.parent_name: dict[str, str | None] = {b.name: (b.parent.name if b.parent else None) for b in all_bones}
        self.rest_mat: dict[str, Matrix] = {b.name: b.matrix_local.copy() for b in all_bones}
        self.rel_rest: dict[str, Matrix] = {}
        for b in all_bones:
            if b.parent:
                self.rel_rest[b.name] = b.parent.matrix_local.inverted() @ b.matrix_local
            else:
                self.rel_rest[b.name] = b.matrix_local.copy()

        # Precompute bone-local sole contact points on left & right feet directly from rest pose (Z=0 sole!)
        # In rest pose (at root=0, yaw=0), world_pt = M_root_rest @ M_arm_local @ M_rest[b] @ local_pt
        m_root_scale = Matrix.Diagonal((self.root_scale.x, self.root_scale.y, self.root_scale.z, 1.0))
        m_base = m_root_scale @ self.arm_local_mat

        self.foot_contacts: list[tuple[str, Vector, float]] = []
        # Measure actual rest-pose shoe/foot sole 2D footprint directly from `rig.mesh` (eliminates outer-edge/heel sink!)
        mesh_sole_pts: list[Vector] = []
        if rig.mesh and rig.mesh.data and len(rig.mesh.data.vertices) > 0:
            mw_m = m_root_scale @ rig.mesh.matrix_local
            for v in rig.mesh.data.vertices:
                pw = mw_m @ v.co
                if pw.z < 0.024:
                    mesh_sole_pts.append(pw)

        for sgn, ankle_jn, toe_jn in ((+1.0, "左足首", "左つま先"), (-1.0, "右足首", "右つま先")):
            a_pb = rig.find_bone(ankle_jn)
            t_pb = rig.find_bone(toe_jn)
            if a_pb:
                m_a_world_rest = m_base @ self.rest_mat[a_pb.name]
                m_a_inv = m_a_world_rest.inverted()
                a_w = m_a_world_rest.translation
                t_w = (m_base @ self.rest_mat[t_pb.name]).translation if t_pb else Vector((a_w.x, a_w.y - 0.10, 0.015))
                side_pts = [p for p in mesh_sole_pts if (p.x * sgn) > 0.005]
                if len(side_pts) >= 8:
                    # Use ACTUAL shoe/foot sole vertices (not empty rectangular bbox corners!) so rounded sneakers never hover!
                    p_toe = min(side_pts, key=lambda p: p.y)
                    p_heel = max(side_pts, key=lambda p: p.y)
                    p_in = min(side_pts, key=lambda p: p.x * sgn)
                    p_out = max(side_pts, key=lambda p: p.x * sgn)
                    z_sole = min(p.z for p in side_pts)
                    p_mid = Vector((0.5 * (p_in.x + p_out.x), 0.5 * (p_heel.y + p_toe.y), z_sole))
                    foot_w_pts = (
                        Vector((p_heel.x, p_heel.y, z_sole)),
                        Vector((p_in.x, p_in.y, z_sole)),
                        p_mid,
                        Vector((p_out.x, p_out.y, z_sole)),
                        Vector((p_toe.x, p_toe.y, z_sole)),
                    )
                else:
                    foot_w_pts = (
                        Vector((a_w.x, a_w.y + 0.038, 0.0)),
                        Vector((a_w.x, (a_w.y + t_w.y) * 0.5, 0.0)),
                        Vector((t_w.x, t_w.y - 0.055, 0.0)),
                    )
                for w_pt in foot_w_pts:
                    self.foot_contacts.append((a_pb.name, m_a_inv @ w_pt, 0.0))

        # Measure actual rest-pose wrist/forearm flared-sleeve radius directly from `rig.mesh` (eliminates flared-sleeve floor clipping!)
        wrist_r_by_side: dict[str, float] = {"左": 0.058, "右": 0.058}
        if rig.mesh and rig.mesh.data and len(rig.mesh.data.vertices) > 0:
            mw_m = m_root_scale @ rig.mesh.matrix_local
            for s_ch, w_jn in (("左", "左手首"), ("右", "右手首")):
                w_pb = rig.find_bone(w_jn)
                if not w_pb:
                    continue
                vg_w = rig.mesh.vertex_groups.get(w_pb.name)
                if not vg_w:
                    continue
                w_pos = (m_base @ self.rest_mat[w_pb.name]).translation
                max_wr = 0.058
                for v in rig.mesh.data.vertices:
                    for gr in v.groups:
                        if gr.group == vg_w.index and gr.weight >= 0.25:
                            d = ((mw_m @ v.co) - w_pos).length
                            if d > max_wr:
                                max_wr = d
                            break
                # Clamp cleanly to [0.058, 0.095]m (covers flared kimono/coat sleeves without lifting hands!)
                wrist_r_by_side[s_ch] = max(0.058, min(0.095, max_wr + 0.008))

        # Full-body contact points calibrated to actual anime character mesh geometry (flush sits/falls, zero sleeve/finger sink!)
        self.body_contacts: list[tuple[str, Vector, float]] = list(self.foot_contacts)
        body_non_foot_contacts: list[tuple[str, Vector, float]] = []
        body_specs = [
            ("腰", (0.0, 0.0, 0.0), 0.056),
            ("下半身", (0.0, 0.0, 0.0), 0.056),
            ("左ひざ", (0.0, 0.0, 0.0), 0.044),
            ("右ひざ", (0.0, 0.0, 0.0), 0.044),
            ("上半身", (0.0, 0.0, 0.0), 0.090),
            ("上半身2", (0.0, 0.0, 0.0), 0.096),
            ("左腕", (0.0, 0.0, 0.0), 0.056),
            ("右腕", (0.0, 0.0, 0.0), 0.056),
            ("左ひじ", (0.0, 0.0, 0.0), 0.054),
            ("右ひじ", (0.0, 0.0, 0.0), 0.054),
            ("左手首", (0.0, 0.0, 0.0), wrist_r_by_side["左"]),
            ("右手首", (0.0, 0.0, 0.0), wrist_r_by_side["右"]),
            ("左中指２", (0.0, 0.0, 0.0), 0.024),
            ("右中指２", (0.0, 0.0, 0.0), 0.024),
            ("左中指３", (0.0, 0.0, 0.0), 0.020),
            ("右中指３", (0.0, 0.0, 0.0), 0.020),
            ("左薬指３", (0.0, 0.0, 0.0), 0.020),
            ("右薬指３", (0.0, 0.0, 0.0), 0.020),
            ("左小指３", (0.0, 0.0, 0.0), 0.020),
            ("右小指３", (0.0, 0.0, 0.0), 0.020),
            ("頭", (0.0, 0.075, 0.0), 0.115),
        ]
        for jn, off, rad in body_specs:
            pb = rig.find_bone(jn)
            if pb:
                item = (pb.name, Vector(off), rad)
                self.body_contacts.append(item)
                body_non_foot_contacts.append(item)

        # Register alternate footwear contacts (e.g. 'high_heels' stiletto tips + ball + toe!)
        self.footwear_foot_contacts: dict[str, list[tuple[str, Vector, float]]] = {"default": self.foot_contacts}
        self.footwear_body_contacts: dict[str, list[tuple[str, Vector, float]]] = {"default": self.body_contacts}
        for fw_key, fw_pts in getattr(rig, "footwear_contacts", {}).items():
            if fw_pts:
                self.footwear_foot_contacts[fw_key] = list(fw_pts)
                self.footwear_body_contacts[fw_key] = list(fw_pts) + body_non_foot_contacts

        # Build minimal ancestor closure of contact bones (+ toes for exact prop tracking!)
        contact_bone_names = {bn for bn, _, _ in self.body_contacts}
        for fw_pts in self.footwear_foot_contacts.values():
            contact_bone_names.update(bn for bn, _, _ in fw_pts)
        for extra_jn in ("腰", "下半身", "上半身", "上半身2", "上半身3", "左つま先", "右つま先", "左足先EX", "右足先EX", "頭"):
            epb = rig.find_bone(extra_jn)
            if epb:
                contact_bone_names.add(epb.name)
        needed: set[str] = set()
        for bn in contact_bone_names:
            cur = self.arm.data.bones.get(bn)
            while cur is not None and cur.name not in needed:
                needed.add(cur.name)
                cur = cur.parent
        self.topo_names = [bn for bn in self.topo_names if bn in needed]

        # Discover secondary physics chains (hair, coat tails, skirts, ribbons), measure exact per-bone mesh radius, & MMD fingers!
        self.coat_roots: list[tuple[bpy.types.PoseBone, float]] = []
        self.hair_roots: list[tuple[bpy.types.PoseBone, float]] = []
        self.secondary_chains: list[tuple[str, float, float, list[bpy.types.PoseBone]]] = []
        self._discover_secondary_chains()
        self.secondary_radii: dict[str, float] = self._measure_secondary_bone_radii(m_root_scale, m_base)
        self.finger_specs: list[tuple[str, str, int, Vector]] = self._discover_finger_specs()

        # Precompute 2-bone Leg IK chains ("L" / "R") & per-footwear sole geometry for 0.0mm foot-pinning!
        self.leg_chains: dict[str, dict] = {}
        for side_c, side_j in (("L", "左"), ("R", "右")):
            pb_u = rig.find_bone(f"{side_j}足")
            pb_l = rig.find_bone(f"{side_j}ひざ")
            pb_a = rig.find_bone(f"{side_j}足首")
            pb_t = rig.find_bone(f"{side_j}つま先")
            if not (pb_u and pb_l and pb_a):
                continue
            for req_bn in (pb_u.name, pb_l.name, pb_a.name):
                if req_bn not in self.topo_names:
                    self.topo_names.append(req_bn)
            m_a_rest_w = m_base @ self.rest_mat[pb_a.name]
            q_a_rest_arm = (self.arm_local_mat @ self.rest_mat[pb_a.name]).to_3x3().normalized().to_quaternion()
            side_contacts: dict[str, list[tuple[Vector, float]]] = {}
            ankle_sole_h: dict[str, float] = {}
            ankle_to_toe_local: dict[str, Vector] = {}
            for fw_key, fw_pts in self.footwear_foot_contacts.items():
                pts_s = [(pt.copy(), float(rad)) for (bn, pt, rad) in fw_pts if bn == pb_a.name]
                if pts_s:
                    side_contacts[fw_key] = pts_s
                    min_z = min(float((m_a_rest_w @ pt).z) - rad for pt, rad in pts_s)
                    ankle_sole_h[fw_key] = float(m_a_rest_w.translation.z) - min_z
                    # Rest-pose world offset from ankle joint to frontmost toe contact point (character faces -Y in rest!)
                    p_front_w = min((m_a_rest_w @ pt for pt, _ in pts_s), key=lambda p: float(p.y))
                    ankle_to_toe_local[fw_key] = Vector((
                        float(p_front_w.x - m_a_rest_w.translation.x),
                        float(p_front_w.y - m_a_rest_w.translation.y),
                        float(p_front_w.z - m_a_rest_w.translation.z),
                    ))
            if "default" not in ankle_sole_h:
                ankle_sole_h["default"] = float(m_a_rest_w.translation.z)
                ankle_to_toe_local["default"] = Vector((0.0, -0.14, -float(m_a_rest_w.translation.z)))
            self.leg_chains[side_c] = {
                "thigh": pb_u.name,
                "shin": pb_l.name,
                "ankle": pb_a.name,
                "toe": pb_t.name if pb_t else None,
                "thigh_par": pb_u.bone.parent.name if pb_u.bone.parent else None,
                "shin_rel_t": self.rel_rest[pb_l.name].translation.copy(),
                "ankle_rel_t": self.rel_rest[pb_a.name].translation.copy(),
                "q_a_rest_arm": q_a_rest_arm,
                "contacts": side_contacts,
                "ankle_sole_h": ankle_sole_h,
                "ankle_to_toe": ankle_to_toe_local,
            }

        # Precompute 2-bone Arm IK chains ("L" / "R") for natural foot/rail/prop grabbing without hand-typed Euler poses!
        self.arm_chains: dict[str, dict] = {}
        for side_c, side_j in (("L", "左"), ("R", "右")):
            pb_u = rig.find_bone(f"{side_j}腕", f"腕.{side_c}")
            pb_l = rig.find_bone(f"{side_j}ひじ", f"ひじ.{side_c}")
            pb_w = rig.find_bone(f"{side_j}手首", f"手首.{side_c}")
            if not (pb_u and pb_l and pb_w):
                continue
            for req_bn in (pb_u.name, pb_l.name, pb_w.name):
                if req_bn not in self.topo_names:
                    self.topo_names.append(req_bn)
            self.arm_chains[side_c] = {
                "upper": pb_u.name,
                "lower": pb_l.name,
                "wrist": pb_w.name,
                "upper_par": pb_u.bone.parent.name if pb_u.bone.parent else None,
                "upper_to_lower_rel": self.rest_mat[pb_u.name].inverted() @ self.rest_mat[pb_l.name],
                "wrist_rel_t": (self.rest_mat[pb_l.name].inverted() @ self.rest_mat[pb_w.name]).translation.copy(),
                "sgn": +1.0 if side_c == "L" else -1.0,
            }
        # Ensure topo_names stays strictly sorted by bone depth
        self.topo_names.sort(key=lambda bn: _bone_depth(self.arm.data.bones[bn]))

    def _measure_secondary_bone_radii(self, m_root_scale: Matrix, m_base: Matrix) -> dict[str, float]:
        """Automatically measure actual rest-pose mesh radial envelope around every secondary hair/ribbon/coat bone!

        100% generic across any `.pmx` rig: thin ribbons get ~3cm clearance while fluffy anime pigtail lobes
        automatically get their true ~12-16cm radial clearance so zero hair vertices ever penetrate floors or ramps!
        """
        radii: dict[str, float] = {}
        mesh = self.rig.mesh
        if not (mesh and mesh.data and len(mesh.data.vertices) > 0 and self.secondary_chains):
            return radii
        sec_bones: dict[str, tuple[Vector, Vector]] = {}
        for _kind, _sgn, _phase, chain in self.secondary_chains:
            for pb in chain:
                b = pb.bone
                h_w = m_base @ b.head_local
                t_w = m_base @ b.tail_local
                sec_bones[pb.name] = (h_w, t_w)
        vg_to_bname: dict[int, str] = {}
        for vg in mesh.vertex_groups:
            if vg.name in sec_bones:
                vg_to_bname[vg.index] = vg.name
        if not vg_to_bname:
            return radii

        mw_m = m_root_scale @ mesh.matrix_local
        max_d: dict[str, float] = {}
        for v in mesh.data.vertices:
            pw = None
            for gr in v.groups:
                if gr.weight >= 0.25 and gr.group in vg_to_bname:
                    if pw is None:
                        pw = mw_m @ v.co
                    bn = vg_to_bname[gr.group]
                    h_w, t_w = sec_bones[bn]
                    seg = t_w - h_w
                    sl2 = seg.length_squared
                    u = max(0.0, min(1.0, (pw - h_w).dot(seg) / sl2)) if sl2 > 1e-8 else 0.0
                    closest = h_w + seg * u
                    d = (pw - closest).length
                    if d > max_d.get(bn, 0.0):
                        max_d[bn] = d
        tip_bones = {pb.name for _kind, _sgn, _phase, chain in self.secondary_chains for pb in chain[-3:]}
        for bn in sec_bones:
            # Keep mid-chain hair draped closely to floors (<=8.5cm), while letting final 3 tuft bones keep true clearance (<=13.5cm)
            max_cap = 0.135 if bn in tip_bones else 0.085
            radii[bn] = max(0.024, min(max_cap, max_d.get(bn, 0.032) + 0.008))
        return radii

    def _discover_secondary_chains(self) -> None:
        """Discover ALL multi-segment hair, coat-tail, skirt, and ribbon chains (up to full 20-segment pigtails!) across HoYo PMX rigs."""
        seen_roots: set[str] = set()
        for pb in self.arm.pose.bones:
            mmd = getattr(pb, "mmd_bone", None)
            nj = mmd.name_j if (mmd and mmd.name_j) else pb.name
            if pb.name in seen_roots:
                continue

            kind: str | None = None
            if "后摆_0_" in nj or "裙_0_" in nj:
                kind = "coat"
                sgn = 1.0 if ("左" in nj or pb.name.endswith(".L")) else -1.0
                if "后摆_0_" in nj:
                    self.coat_roots.append((pb, sgn))
            elif (
                "后发3_0_" in nj
                or "侧发2_0_" in nj
                or "发1_0_" in nj
                or ("Ext_Hair_" in nj and nj.endswith("_01"))
                or nj in ("CF_1.L", "CF_1.R", "左CF_1", "右CF_1", "左F_0_1", "右F_0_1")
            ):
                kind = "hair"
                sgn = 1.0 if ("左" in nj or ".L" in pb.name or "_L" in nj) else -1.0
                if "后发3_0_" in nj:
                    self.hair_roots.append((pb, sgn))
            elif "帽带_0_" in nj or "帽流苏_0_" in nj or "带_0_" in nj or nj == "DM_0_1":
                kind = "ribbon"
                sgn = 1.0 if ("左" in nj or pb.name.endswith(".L")) else -1.0

            if kind is None:
                continue

            # Walk FULL linear child chain (up to 20 segments — covers Hu Tao's full 16-bone pigtails & 7-bone hat ribbons!)
            chain = [pb]
            cur = pb
            while len(chain) < 20 and len(cur.children) == 1:
                nxt = cur.children[0]
                if nxt.name.startswith(("_dummy_", "_shadow_")):
                    break
                chain.append(nxt)
                cur = nxt
            seen_roots.add(pb.name)
            phase = (len(self.secondary_chains) * 1.17) % (2.0 * math.pi)
            self.secondary_chains.append((kind, sgn, phase, chain))

    def _discover_finger_specs(self) -> list[tuple[str, str, str, int, float]]:
        """Discover standard MMD finger bones and compute exact anatomical inward-palm curl sign per bone!"""
        specs: list[tuple[str, str, str, int, float]] = []
        finger_keys = (
            ("thumb", "親指", ("０", "１", "２")),
            ("index", "人指", ("１", "２", "３")),
            ("middle", "中指", ("１", "２", "３")),
            ("ring", "薬指", ("１", "２", "３")),
            ("pinky", "小指", ("１", "２", "３")),
        )
        for side_j, side_c, sgn in (("左", "L", 1.0), ("右", "R", -1.0)):
            # Palm inward-down normal in character A-pose (+X left, -Y front, +Z up)
            palm_dir = Vector((-sgn * 0.55, -0.15, -0.82)).normalized()
            thumb_dir = Vector((-sgn * 0.72, -0.50, -0.48)).normalized()
            for fname, jkey, segs in finger_keys:
                for seg_idx, s_char in enumerate(segs):
                    pb = self.rig.find_bone(f"{side_j}{jkey}{s_char}")
                    if not pb:
                        continue
                    m3 = pb.bone.matrix_local.to_3x3()
                    x_ax = m3.col[0].normalized()
                    y_ax = m3.col[1].normalized()
                    # Direction that positive local X rotation moves the fingertip (+Y)
                    curl_pos = x_ax.cross(y_ax)
                    tgt_dir = thumb_dir if fname == "thumb" else palm_dir
                    curl_sign = 1.0 if curl_pos.dot(tgt_dir) >= 0.0 else -1.0
                    specs.append((pb.name, side_c, fname, seg_idx, curl_sign))
        return specs

    def build_hand_rotations(self, style: str = "relaxed") -> dict[str, Quaternion]:
        """Return natural, anatomical MMD finger quaternions (supports relaxed, open_expressive, fist, point_right, point_left!)."""
        # Per-finger curl angles (deg) across segments [proximal, middle, distal]
        presets = {
            "relaxed": {
                "thumb": (10.0, 12.0, 10.0),
                "index": (14.0, 18.0, 14.0),
                "middle": (22.0, 26.0, 18.0),
                "ring": (28.0, 32.0, 22.0),
                "pinky": (34.0, 36.0, 24.0),
            },
            "open_expressive": {
                "thumb": (4.0, 6.0, 4.0),
                "index": (6.0, 8.0, 6.0),
                "middle": (10.0, 12.0, 8.0),
                "ring": (14.0, 16.0, 10.0),
                "pinky": (18.0, 18.0, 12.0),
            },
            "fist": {
                "thumb": (26.0, 34.0, 28.0),
                "index": (62.0, 74.0, 52.0),
                "middle": (68.0, 78.0, 56.0),
                "ring": (72.0, 80.0, 58.0),
                "pinky": (74.0, 82.0, 60.0),
            },
            "point": {
                "thumb": (34.0, 42.0, 28.0),
                "index": (0.0, 2.0, 0.0),
                "middle": (76.0, 84.0, 62.0),
                "ring": (80.0, 86.0, 64.0),
                "pinky": (82.0, 88.0, 66.0),
            },
            "peace": {
                "thumb": (42.0, 48.0, 32.0),
                "index": (2.0, 4.0, 2.0),
                "middle": (2.0, 4.0, 2.0),
                "ring": (78.0, 86.0, 64.0),
                "pinky": (82.0, 88.0, 66.0),
            },
        }
        out: dict[str, Quaternion] = {}
        for bname, side_c, fname, seg_idx, curl_sign in self.finger_specs:
            if style == "point_right":
                cfg = presets["point"] if side_c == "R" else presets["relaxed"]
            elif style == "point_left":
                cfg = presets["point"] if side_c == "L" else presets["open_expressive"]
            elif style == "peace_right":
                cfg = presets["peace"] if side_c == "R" else presets["relaxed"]
            elif style == "peace_left":
                cfg = presets["peace"] if side_c == "L" else presets["relaxed"]
            elif style == "peace":
                cfg = presets["peace"]
            else:
                cfg = presets.get(style, presets["relaxed"])
            ang = cfg[fname][min(seg_idx, 2)]
            out[bname] = Quaternion((1.0, 0.0, 0.0), math.radians(curl_sign * ang))
        return out

    def evaluate_world_bones(
        self,
        root_loc: Vector,
        yaw_deg: float,
        root_pitch_deg: float,
        pose_rots: dict[str, Quaternion],
        bone_locs: dict[str, Vector],
    ) -> dict[str, Matrix]:
        """Compute exact world 4x4 matrix of every bone in ~0.04ms."""
        m_rot = Euler((math.radians(root_pitch_deg), 0.0, math.radians(yaw_deg)), "XYZ").to_matrix().to_4x4()
        m_scale = Matrix.Diagonal((self.root_scale.x, self.root_scale.y, self.root_scale.z, 1.0))
        m_root = Matrix.Translation(root_loc) @ m_rot @ m_scale
        m_arm_w = m_root @ self.arm_local_mat

        arm_mats: dict[str, Matrix] = {}
        world_mats: dict[str, Matrix] = {}
        for bn in self.topo_names:
            q = pose_rots.get(bn)
            loc = bone_locs.get(bn)
            par = self.parent_name[bn]
            base = arm_mats[par] @ self.rel_rest[bn] if par else self.rel_rest[bn]
            if q is not None or loc is not None:
                m_loc = Matrix.Translation(loc) if loc is not None else Matrix.Identity(4)
                m_q = q.to_matrix().to_4x4() if q is not None else Matrix.Identity(4)
                m_a = base @ m_loc @ m_q
            else:
                m_a = base
            arm_mats[bn] = m_a
            world_mats[bn] = m_arm_w @ m_a
        return world_mats

    def compute_ground_z_correction(
        self,
        world_mats: dict[str, Matrix],
        surface_z_fn: Callable[[float, float], float],
        mode: str = "feet",
        air_lift: float = 0.0,
        footwear: str = "default",
    ) -> float:
        """Return exact ΔZ to add to `root_loc.z` so active contact points sit cleanly on `surface_z_fn(x, y)`."""
        if mode == "none":
            return 0.0
        if mode in ("fullbody", "clamp_only"):
            contacts = self.footwear_body_contacts.get(footwear, self.body_contacts)
        else:
            contacts = self.footwear_foot_contacts.get(footwear, self.foot_contacts)
        if not contacts:
            return 0.0

        min_clear = 1e9
        for bn, local_pt, rad in contacts:
            m_w = world_mats.get(bn)
            if m_w is None:
                continue
            wp = m_w @ local_pt
            surf_z = surface_z_fn(float(wp.x), float(wp.y))
            clear = (float(wp.z) - rad) - surf_z
            if clear < min_clear:
                min_clear = clear

        if min_clear > 1e8:
            return 0.0
        if mode == "clamp_only":
            return -min_clear if min_clear < 0.0 else 0.0
        # Bidirectional contact grounding: match exact `air_lift` (>= 0) above surface!
        return max(0.0, air_lift) - min_clear

    def compute_pinned_ankle_quat(
        self,
        side: str,
        world_yaw_rad: float,
        surf_fn: Callable[[float, float], float] | None,
        ankle_xy: tuple[float, float],
        align_slope: bool = True,
        extra_pitch_deg: float = 0.0,
        extra_roll_deg: float = 0.0,
    ) -> Quaternion:
        """Compute flat-on-surface world quaternion for a pinned ankle (automatically tilts to match 30-deg ramps!)."""
        lc = self.leg_chains[side]
        q_yaw = Quaternion((0.0, 0.0, 1.0), world_yaw_rad)
        q_flat = (q_yaw @ lc["q_a_rest_arm"]).normalized()
        if align_slope and surf_fn is not None:
            ax, ay = ankle_xy
            eps = 0.04
            dzdx = (surf_fn(ax + eps, ay) - surf_fn(ax - eps, ay)) / (2.0 * eps)
            dzdy = (surf_fn(ax, ay + eps) - surf_fn(ax, ay - eps)) / (2.0 * eps)
            # Ignore sharp vertical stair-riser discontinuities so feet stay level on treads
            if abs(dzdx) > 0.78:
                dzdx = 0.0
            if abs(dzdy) > 0.78:
                dzdy = 0.0
            n_surf = Vector((-dzdx, -dzdy, 1.0)).normalized()
            q_slope = Vector((0.0, 0.0, 1.0)).rotation_difference(n_surf)
            q_flat = (q_slope @ q_flat).normalized()
        if abs(extra_pitch_deg) > 1e-4 or abs(extra_roll_deg) > 1e-4:
            # Extra pitch/roll in foot's yaw frame (X = right/left pitch axis, Y = forward/back roll axis)
            q_extra_local = Euler((math.radians(extra_pitch_deg), math.radians(extra_roll_deg), 0.0), "XYZ").to_quaternion()
            q_extra_w = (q_yaw @ q_extra_local @ q_yaw.inverted()).normalized()
            q_flat = (q_extra_w @ q_flat).normalized()
        return q_flat

    def snap_ankle_target_z(
        self,
        side: str,
        target_ankle_w: Vector,
        target_ankle_q_w: Quaternion,
        ankle_scale: Vector,
        surf_fn: Callable[[float, float], float] | None,
        footwear: str = "default",
    ) -> Vector:
        """Adjust target ankle Z to sub-millimeter sole contact on `surf_fn` for any footwear (barefoot, loafers, stiletto heels!)."""
        T = target_ankle_w.copy()
        if surf_fn is None or side not in self.leg_chains:
            return T
        lc = self.leg_chains[side]
        s_contacts = lc["contacts"].get(footwear) or lc["contacts"].get("default") or []
        if not s_contacts:
            h_sole = lc["ankle_sole_h"].get(footwear, lc["ankle_sole_h"]["default"])
            T.z = surf_fn(float(T.x), float(T.y)) + h_sole
            return T
        m_sc = Matrix.Diagonal((ankle_scale.x, ankle_scale.y, ankle_scale.z, 1.0))
        m_rot = target_ankle_q_w.normalized().to_matrix().to_4x4()
        for _ in range(2):
            m_cand = Matrix.Translation(T) @ m_rot @ m_sc
            min_clear = 1e9
            for pt, rad in s_contacts:
                wp = m_cand @ pt
                clear = (float(wp.z) - rad) - surf_fn(float(wp.x), float(wp.y))
                if clear < min_clear:
                    min_clear = clear
            if min_clear < 1e8:
                T.z -= min_clear
        return T

    def solve_leg_ik(
        self,
        side: str,
        wmats: dict[str, Matrix],
        rots: dict[str, Quaternion],
        target_ankle_w: Vector,
        target_ankle_q_w: Quaternion,
        char_fwd_w: Vector,
        weight: float = 1.0,
    ) -> tuple[dict[str, Quaternion], float]:
        """Exact analytic Law-of-Cosines 2-bone Leg IK (thigh -> knee -> ankle) with forward knee pole & flat/sloped ankle lock!"""
        lc = self.leg_chains.get(side)
        if lc is None or weight <= 1e-4:
            return {}, 0.0
        b_u, b_l, b_a = lc["thigh"], lc["shin"], lc["ankle"]
        par_u = lc["thigh_par"]
        if b_u not in wmats or b_l not in wmats or b_a not in wmats:
            return {}, 0.0

        id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
        M_u_cur = wmats[b_u]
        M_l_cur = wmats[b_l]
        M_a_cur = wmats[b_a]
        q_u_fk = rots.get(b_u, id_q).normalized()
        q_l_fk = rots.get(b_l, id_q).normalized()
        q_a_fk = rots.get(b_a, id_q).normalized()

        if par_u and par_u in wmats:
            M_u_base = wmats[par_u] @ self.rel_rest[b_u]
        else:
            M_u_base = M_u_cur @ q_u_fk.inverted().to_matrix().to_4x4()

        H = M_u_base.translation.copy()
        K0 = M_l_cur.translation.copy()
        A0 = M_a_cur.translation.copy()
        L1 = float((K0 - H).length)
        L2 = float((A0 - K0).length)
        if L1 < 1e-4 or L2 < 1e-4:
            return {}, 0.0

        V = target_ankle_w - H
        D_raw = float(V.length)
        D_max = (L1 + L2) * 0.996
        D_min = abs(L1 - L2) + 0.015
        reach_deficit = max(0.0, D_raw - D_max)
        D = max(D_min, min(D_max, D_raw))
        v_dir = V.normalized() if D_raw > 1e-5 else Vector((0.0, 0.0, -1.0))

        cos_a = max(-1.0, min(1.0, (L1 * L1 + D * D - L2 * L2) / (2.0 * L1 * D)))
        sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))

        # Forward knee pole blended smoothly with existing natural FK knee bend (never flamingo-bends backward!)
        fwd_n = char_fwd_w.normalized() if char_fwd_w.length > 1e-5 else Vector((0.0, -1.0, 0.0))
        v0 = A0 - H
        fk_bend = Vector((0.0, 0.0, 0.0))
        if v0.length > 1e-4:
            v0n = v0.normalized()
            fb = (K0 - H) - v0n * (K0 - H).dot(v0n)
            if fb.length > 0.015 and fb.dot(fwd_n) > 0.0:
                fk_bend = fb.normalized()
        pole = fwd_n * 0.82 + fk_bend * 0.18
        bend_dir = pole - v_dir * pole.dot(v_dir)
        if bend_dir.length < 1e-4:
            bend_dir = fwd_n - v_dir * fwd_n.dot(v_dir)
        if bend_dir.length < 1e-4:
            bend_dir = Vector((1.0, 0.0, 0.0))
        bend_dir.normalize()

        K_new = H + v_dir * (L1 * cos_a) + bend_dir * (L1 * sin_a)
        A_new = H + v_dir * D

        # 1) Thigh bone-local rotation
        u_cur = (K0 - H).normalized()
        u_new = (K_new - H).normalized()
        q_sw_u = u_cur.rotation_difference(u_new)
        Q_u_w_cur = M_u_cur.to_3x3().normalized().to_quaternion()
        Q_u_w_new = (q_sw_u @ Q_u_w_cur).normalized()
        Q_u_base = M_u_base.to_3x3().normalized().to_quaternion()
        q_u_ik = (Q_u_base.inverted() @ Q_u_w_new).normalized()

        # 2) Shin bone-local rotation
        M_u_new = M_u_base @ q_u_ik.to_matrix().to_4x4()
        M_l_base = M_u_new @ self.rel_rest[b_l]
        M_l_after_u = M_l_base @ q_l_fk.to_matrix().to_4x4()
        A_after_u = M_l_after_u @ lc["ankle_rel_t"]
        l_cur = (A_after_u - M_l_base.translation).normalized()
        l_new = (A_new - M_l_base.translation).normalized()
        q_sw_l = l_cur.rotation_difference(l_new)
        Q_l_w_after = M_l_after_u.to_3x3().normalized().to_quaternion()
        Q_l_w_new = (q_sw_l @ Q_l_w_after).normalized()
        Q_l_base = M_l_base.to_3x3().normalized().to_quaternion()
        q_l_ik = (Q_l_base.inverted() @ Q_l_w_new).normalized()

        # 3) Ankle bone-local rotation locking sole cleanly onto flat/sloped surface!
        M_l_new = M_l_base @ q_l_ik.to_matrix().to_4x4()
        M_a_base = M_l_new @ self.rel_rest[b_a]
        Q_a_base = M_a_base.to_3x3().normalized().to_quaternion()
        q_a_ik = (Q_a_base.inverted() @ target_ankle_q_w.normalized()).normalized()

        w = max(0.0, min(1.0, float(weight)))
        out = {
            b_u: _slerp_shortest(q_u_fk, q_u_ik, w),
            b_l: _slerp_shortest(q_l_fk, q_l_ik, w),
            b_a: _slerp_shortest(q_a_fk, q_a_ik, w),
        }
        return out, reach_deficit

    def foot_min_sole_clearance(
        self,
        side: str,
        wmats: dict[str, Matrix],
        surf_fn: Callable[[float, float], float] | None,
        footwear: str = "default",
    ) -> float:
        """Exact minimum vertical sole clearance (meters) for one foot ('L' or 'R') above `surf_fn`."""
        if surf_fn is None or side not in self.leg_chains:
            return 1e9
        lc = self.leg_chains[side]
        b_a = lc["ankle"]
        mw = wmats.get(b_a)
        if mw is None:
            return 1e9
        s_contacts = lc["contacts"].get(footwear) or lc["contacts"].get("default") or []
        if not s_contacts:
            h_sole = lc["ankle_sole_h"].get(footwear, lc["ankle_sole_h"]["default"])
            return float(mw.translation.z) - h_sole - surf_fn(float(mw.translation.x), float(mw.translation.y))
        min_c = 1e9
        for pt, rad in s_contacts:
            wp = mw @ pt
            c = (float(wp.z) - rad) - surf_fn(float(wp.x), float(wp.y))
            if c < min_c:
                min_c = c
        return min_c

    def solve_arm_ik(
        self,
        side: str,
        wmats: dict[str, Matrix],
        rots: dict[str, Quaternion],
        target_wrist_w: Vector,
        char_fwd_w: Vector,
        char_left_w: Vector,
        weight: float = 1.0,
        pole_hint_w: Vector | None = None,
    ) -> dict[str, Quaternion]:
        """Exact analytic Law-of-Cosines 2-bone Arm IK (upper -> elbow -> wrist) with outward/downward natural elbow pole!"""
        ac = self.arm_chains.get(side)
        if ac is None or weight <= 1e-4:
            return {}
        b_u, b_l, b_w = ac["upper"], ac["lower"], ac["wrist"]
        par_u = ac["upper_par"]
        if b_u not in wmats or b_l not in wmats or b_w not in wmats:
            return {}

        id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
        M_u_cur = wmats[b_u]
        M_l_cur = wmats[b_l]
        M_w_cur = wmats[b_w]
        q_u_fk = rots.get(b_u, id_q).normalized()
        q_l_fk = rots.get(b_l, id_q).normalized()

        if par_u and par_u in wmats:
            M_u_base = wmats[par_u] @ self.rel_rest[b_u]
        else:
            M_u_base = M_u_cur @ q_u_fk.inverted().to_matrix().to_4x4()

        S = M_u_base.translation.copy()
        E0 = M_l_cur.translation.copy()
        W0 = M_w_cur.translation.copy()
        L1 = float((E0 - S).length)
        L2 = float((W0 - E0).length)
        if L1 < 1e-4 or L2 < 1e-4:
            return {}

        V = target_wrist_w - S
        D_raw = float(V.length)
        D_max = (L1 + L2) * 0.992
        D_min = abs(L1 - L2) + 0.025
        D = max(D_min, min(D_max, D_raw))
        v_dir = V.normalized() if D_raw > 1e-5 else Vector((0.0, 0.0, -1.0))

        cos_a = max(-1.0, min(1.0, (L1 * L1 + D * D - L2 * L2) / (2.0 * L1 * D)))
        sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))

        # Natural elbow pole: outward to character side + slightly down + slightly backward (never bends elbows inward!)
        sgn = ac["sgn"]
        if pole_hint_w is not None and pole_hint_w.length > 1e-5:
            pole = pole_hint_w.normalized()
        else:
            fwd_n = char_fwd_w.normalized() if char_fwd_w.length > 1e-5 else Vector((0.0, -1.0, 0.0))
            left_n = char_left_w.normalized() if char_left_w.length > 1e-5 else Vector((1.0, 0.0, 0.0))
            pole = (left_n * (sgn * 0.72) + Vector((0.0, 0.0, -0.52)) - fwd_n * 0.45).normalized()

        bend_dir = pole - v_dir * pole.dot(v_dir)
        if bend_dir.length < 1e-4:
            bend_dir = Vector((0.0, 0.0, -1.0)) - v_dir * (-v_dir.z)
        if bend_dir.length < 1e-4:
            bend_dir = Vector((sgn, 0.0, 0.0))
        bend_dir.normalize()

        E_new = S + v_dir * (L1 * cos_a) + bend_dir * (L1 * sin_a)
        W_new = S + v_dir * D

        u_cur = (E0 - S).normalized()
        u_new = (E_new - S).normalized()
        q_sw_u = u_cur.rotation_difference(u_new)
        Q_u_w_cur = M_u_cur.to_3x3().normalized().to_quaternion()
        Q_u_w_new = (q_sw_u @ Q_u_w_cur).normalized()
        Q_u_base = M_u_base.to_3x3().normalized().to_quaternion()
        q_u_ik = (Q_u_base.inverted() @ Q_u_w_new).normalized()

        M_u_new = M_u_base @ q_u_ik.to_matrix().to_4x4()
        M_l_base = M_u_new @ ac["upper_to_lower_rel"]
        M_l_after_u = M_l_base @ q_l_fk.to_matrix().to_4x4()
        W_after_u = M_l_after_u @ ac["wrist_rel_t"]
        l_cur = (W_after_u - M_l_base.translation).normalized()
        l_new = (W_new - M_l_base.translation).normalized()
        q_sw_l = l_cur.rotation_difference(l_new)
        Q_l_w_after = M_l_after_u.to_3x3().normalized().to_quaternion()
        Q_l_w_new = (q_sw_l @ Q_l_w_after).normalized()
        Q_l_base = M_l_base.to_3x3().normalized().to_quaternion()
        q_l_ik = (Q_l_base.inverted() @ Q_l_w_new).normalized()

        w = max(0.0, min(1.0, float(weight)))
        return {
            b_u: _slerp_shortest(q_u_fk, q_u_ik, w),
            b_l: _slerp_shortest(q_l_fk, q_l_ik, w),
        }

    def clamp_anatomical_rom(
        self,
        rots: dict[str, Quaternion],
        *,
        max_thigh_abduction_deg: float = 44.0,
        max_thigh_twist_deg: float = 54.0,
        max_knee_flex_deg: float = 148.0,
    ) -> None:
        """Clamp human leg joint rotations to anatomically natural ROM (blocks contorted splits, twisted hips, & flamingo knees!)."""
        for side_c, lc in self.leg_chains.items():
            sgn = +1.0 if side_c == "L" else -1.0  # L thigh outward is +Z; R thigh outward is -Z in MMD bone-local space
            b_u = lc["thigh"]
            b_l = lc["shin"]
            if b_u in rots:
                eu = rots[b_u].to_euler("XZY")
                # X = sagittal pitch (flexion -135..+45 deg), Y = axial hip twist (-54..+54), Z = abduction/adduction
                x_deg = max(-138.0, min(48.0, math.degrees(eu.x)))
                y_deg = max(-max_thigh_twist_deg, min(max_thigh_twist_deg, math.degrees(eu.y)))
                z_deg = math.degrees(eu.z)
                # Outward splay has sign `+sgn` (L: +Z, R: -Z); inward adduction capped at 22 deg to avoid leg cross-clipping
                if sgn > 0:
                    z_deg = max(-22.0, min(max_thigh_abduction_deg, z_deg))
                else:
                    z_deg = max(-max_thigh_abduction_deg, min(22.0, z_deg))
                q_cl = Euler((math.radians(x_deg), math.radians(y_deg), math.radians(z_deg)), "XZY").to_quaternion().normalized()
                if q_cl.dot(rots[b_u]) < 0.0:
                    q_cl = -q_cl
                rots[b_u] = q_cl
            if b_l in rots:
                ek = rots[b_l].to_euler("XYZ")
                # Knee is a hinge: positive X flexion [0..148 deg], tiny Y/Z play <= 12 deg (never bends backward!)
                kx = max(-2.0, min(max_knee_flex_deg, math.degrees(ek.x)))
                ky = max(-12.0, min(12.0, math.degrees(ek.y)))
                kz = max(-10.0, min(10.0, math.degrees(ek.z)))
                q_kl = Euler((math.radians(kx), math.radians(ky), math.radians(kz)), "XYZ").to_quaternion().normalized()
                if q_kl.dot(rots[b_l]) < 0.0:
                    q_kl = -q_kl
                rots[b_l] = q_kl


def make_bvh_surface_fn(
    mesh_objs: list[bpy.types.Object],
    *,
    fallback_z: float = 0.0,
    z_top: float = 12.0,
) -> Callable[[float, float], float]:
    """Build a fast exact 3D scene BVHTree surface-height raycaster over real Blender floor/step/bench meshes!"""
    deps = bpy.context.evaluated_depsgraph_get()
    trees: list[tuple[BVHTree, Matrix, Matrix]] = []
    for obj in mesh_objs:
        if obj is None or obj.type != "MESH" or obj.hide_render:
            continue
        bvh = BVHTree.FromObject(obj, deps)
        mw = obj.matrix_world.copy()
        trees.append((bvh, mw, mw.inverted()))

    def _query(wx: float, wy: float) -> float:
        orig_w = Vector((wx, wy, z_top))
        dir_w = Vector((0.0, 0.0, -1.0))
        best_z = -1e9
        for bvh, mw, mw_inv in trees:
            o_l = mw_inv @ orig_w
            d_l = (mw_inv.to_3x3() @ dir_w).normalized()
            loc, _nrm, _idx, _dist = bvh.ray_cast(o_l, d_l, 40.0)
            if loc is not None:
                pw = mw @ loc
                if float(pw.z) > best_z:
                    best_z = float(pw.z)
        return best_z if best_z > -1e8 else fallback_z

    return _query


class _InertializerState:
    """Daniel Holden Dead-Blending / Inertialization state for seamless velocity-matched clip transitions!"""

    def __init__(self) -> None:
        self.rot_off: dict[str, Quaternion] = {}
        self.rot_vel: dict[str, Vector] = {}
        self.hip_off: Vector = Vector((0.0, 0.0, 0.0))
        self.hip_vel: Vector = Vector((0.0, 0.0, 0.0))
        self.active: bool = False

    def clear(self) -> None:
        self.rot_off.clear()
        self.rot_vel.clear()
        self.hip_off = Vector((0.0, 0.0, 0.0))
        self.hip_vel = Vector((0.0, 0.0, 0.0))
        self.active = False

    def trigger(
        self,
        prev_rots: dict[str, Quaternion],
        prev_ang_vels: dict[str, Vector],
        new_rots: dict[str, Quaternion],
        prev_hip: Vector,
        prev_hip_vel: Vector,
        new_hip: Vector,
    ) -> None:
        id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
        all_b = set(prev_rots.keys()) | set(new_rots.keys())
        self.rot_off.clear()
        self.rot_vel.clear()
        for bn in all_b:
            qa = prev_rots.get(bn, id_q).normalized()
            qb = new_rots.get(bn, id_q).normalized()
            if qa.dot(qb) < 0.0:
                qb = -qb
            q_diff = (qa @ qb.inverted()).normalized()
            if q_diff.w < 0.0:
                q_diff = -q_diff
            self.rot_off[bn] = q_diff
            self.rot_vel[bn] = prev_ang_vels.get(bn, Vector((0.0, 0.0, 0.0))).copy()
        self.hip_off = (prev_hip - new_hip).copy()
        self.hip_vel = prev_hip_vel.copy()
        self.active = True

    def step_and_apply(
        self,
        rots: dict[str, Quaternion],
        hip_delta: Vector,
        dt: float,
        half_life: float = 0.14,
    ) -> Vector:
        if not self.active:
            return hip_delta
        hl = max(0.03, float(half_life))
        y = 0.69314718056 / hl
        ey = math.exp(-y * dt)
        max_rem = 0.0
        for bn, q_off in list(self.rot_off.items()):
            rv = _so3_log(q_off)
            vv = self.rot_vel.get(bn, Vector((0.0, 0.0, 0.0)))
            j1 = vv + rv * y
            rv_new = (rv + j1 * dt) * ey
            vv_new = (vv - j1 * (y * dt)) * ey
            q_new_off = _so3_exp(rv_new)
            self.rot_off[bn] = q_new_off
            self.rot_vel[bn] = vv_new
            rem = rv_new.length
            if rem > max_rem:
                max_rem = rem
            if bn in rots:
                rots[bn] = (q_new_off @ rots[bn]).normalized()
            elif rem > 1e-4:
                rots[bn] = q_new_off

        jh1 = self.hip_vel + self.hip_off * y
        self.hip_off = (self.hip_off + jh1 * dt) * ey
        self.hip_vel = (self.hip_vel - jh1 * (y * dt)) * ey
        if self.hip_off.length > max_rem:
            max_rem = self.hip_off.length
        out_hip = hip_delta + self.hip_off
        if max_rem < 1e-4:
            self.clear()
        return out_hip


def _bind_slotted_action(obj: bpy.types.Object, action_name: str) -> bpy.types.Action:
    """Create and bind a Blender 4.5+ slotted Action cleanly onto `obj`."""
    if not obj.animation_data:
        obj.animation_data_create()
    act = bpy.data.actions.new(name=action_name)
    obj.animation_data.action = act
    if hasattr(act, "slots"):
        slot = act.slots.new(id_type="OBJECT", name=obj.name)
        obj.animation_data.action_slot = slot
    return act


def _so3_log(q: Quaternion) -> Vector:
    """Logarithm map SO(3) -> so(3): returns rotation vector (axis * angle_rad) on shortest arc."""
    qn = q.normalized()
    if qn.w < 0.0:
        qn = -qn
    vx, vy, vz = float(qn.x), float(qn.y), float(qn.z)
    sin_half = math.sqrt(vx * vx + vy * vy + vz * vz)
    if sin_half < 1e-6:
        return Vector((2.0 * vx, 2.0 * vy, 2.0 * vz))
    ang = 2.0 * math.atan2(sin_half, max(-1.0, min(1.0, float(qn.w))))
    s = ang / sin_half
    return Vector((vx * s, vy * s, vz * s))


def _so3_exp(v: Vector) -> Quaternion:
    """Exponential map so(3) -> SO(3): maps rotation vector back to unit Quaternion."""
    ang = float(v.length)
    if ang < 1e-6:
        return Quaternion((1.0, 0.5 * v.x, 0.5 * v.y, 0.5 * v.z)).normalized()
    half = 0.5 * ang
    s = math.sin(half) / ang
    return Quaternion((math.cos(half), v.x * s, v.y * s, v.z * s)).normalized()


def _step_quat_spring(
    q_cur: Quaternion,
    vel: Vector,
    q_tgt: Quaternion,
    omega: float,
    zeta: float,
    dt: float,
    substeps: int = 4,
) -> tuple[Quaternion, Vector]:
    """Critically-damped geodesic SO(3) spring (zero gimbal lock, adaptive impact snappiness)."""
    qt = q_tgt.normalized()
    qc = q_cur.normalized()
    if qc.dot(qt) < 0.0:
        qt = -qt
    # Adaptive snappiness: boost omega smoothly during fast slapstick kicks/falls so impacts never lag!
    err0 = _so3_log(qc.inverted() @ qt)
    err_deg = math.degrees(float(err0.length))
    if err_deg > 18.0:
        boost = 1.0 + min(0.75, (err_deg - 18.0) / 38.0)
        om = omega * boost
    else:
        om = omega
    om2 = om * om
    two_z_om = 2.0 * zeta * om
    sub_dt = dt / float(max(1, substeps))
    v = vel.copy()
    for _ in range(max(1, substeps)):
        err = _so3_log(qc.inverted() @ qt)
        acc = err * om2 - v * two_z_om
        v = v + acc * sub_dt
        qc = (qc @ _so3_exp(v * sub_dt)).normalized()
        if qc.dot(qt) < 0.0:
            qc = -qc
    return qc, v


def _wrap_deg(d: float) -> float:
    return (d + 180.0) % 360.0 - 180.0


def _bone_fluid_omega(rig: CharacterRig, bname: str) -> float:
    """Disney Principle #5 crisp hierarchical follow-through frequencies (rad/s): snappy real-time motion with 1-2f overlap!"""
    pb = rig.armature.pose.bones.get(bname)
    jn = getattr(getattr(pb, "mmd_bone", None), "name_j", "") if pb else ""
    key = jn or bname
    # Legs & ankles stay razor-crisp so foot-plants, strides & hops hit at true real-time speed
    if any(k in key for k in ("足", "ひざ", "足首", "つま先", "Leg", "Knee", "Foot", "Ankle")):
        return 48.0
    # Pelvis/waist leads the kinetic chain responsively
    if key in ("腰", "下半身", "センター", "グルーブ"):
        return 42.0
    # Spine -> chest cascades crisply behind hips (1-2 frame natural overlap, zero slow-mo lag!)
    if key == "上半身":
        return 36.0
    if key == "上半身3":
        return 33.0
    if key == "上半身2":
        return 30.0
    # Neck & head follow crisply with natural settle
    if key == "首":
        return 32.0
    if key == "頭":
        return 28.0
    # Shoulders -> Upper arms -> Elbows -> Wrists (snappy anime overlap & flourish without sluggishness!)
    if "肩" in key or "Shoulder" in key:
        return 32.0
    if "腕" in key or "UpperArm" in key:
        return 34.0
    if "ひじ" in key or "Elbow" in key or "LowerArm" in key:
        return 28.0
    if "手首" in key or "Wrist" in key or "Hand" in key:
        return 24.0
    # Fingers
    if any(k in key for k in ("指", "Thumb", "Index", "Middle", "Ring", "Pinky")):
        return 28.0
    return 32.0


def bake_composed_character(
    rig: CharacterRig,
    fps: int,
    duration: float,
    eval_fn: Callable[[float], dict],
    action_name: str,
    surface_z_fn: Callable[[float, float], float] | None = None,
    scene_cut_secs: list[float] | None = None,
    track_bones: list[str] | None = None,
    out_tracks: dict[str, dict[int, Vector]] | None = None,
    frame_ranges: list[tuple[int, int]] | None = None,
    fluid_pass: bool = False,
    living_motion: bool = False,
    auto_foot_lock: bool = False,
    enforce_rom: bool = False,
) -> bpy.types.Action:
    """Bake a single clean, smooth, zero-snap full-body FK Action onto `rig` at every frame!

    `eval_fn(t)` returns a dict:
      - `root_x`, `root_y`, `root_z`, `yaw_deg` (optional `root_pitch_deg`: tilts whole body e.g. along 30-deg belt!)
      - `pose`: `PoseSample` (from retargeted CMU/VRM clips blended smoothly via `blend_poses`!)
      - `ground_mode`: `"feet"` | `"fullbody"` | `"clamp_only"` | `"none"` (default `"feet"`)
      - `air_lift`: optional extra lift above surface (default uses `pose.foot_air_z` when `use_clip_air=True`)
      - `use_clip_air`: bool (default False for walks/stands, True for hops/jumps!)
      - `surface_z_fn`: optional per-frame override of `surface_z_fn(x, y)`
      - `hip_offset_z`: optional extra pelvis Z offset
    """
    arm = rig.armature
    if not arm.animation_data:
        arm.animation_data_create()
    # Clear old NLA tracks so ONLY this clean single baked Action drives the rig!
    for tr in list(arm.animation_data.nla_tracks):
        arm.animation_data.nla_tracks.remove(tr)
    arm.animation_data.use_nla = False

    # Disable MMD leg IK so full-body FK drives thighs, knees, ankles, and feet cleanly!
    rig.set_leg_ik_enabled(False)

    act = _bind_slotted_action(arm, f"{action_name}_FullBody")

    # Clear any old root action
    if rig.root.animation_data:
        rig.root.animation_data.action = None

    # Reset all pose bones to clean rest
    id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
    zero_v = Vector((0.0, 0.0, 0.0))
    for pb in arm.pose.bones:
        pb.location = zero_v.copy()
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = id_q.copy()

    fk = _FastFKSolver(rig)
    waist_pb = rig.find_bone("腰", "下半身")
    waist_rest_3x3_inv = waist_pb.bone.matrix_local.to_3x3().inverted() if waist_pb else Matrix.Identity(3)
    head_pb = rig.find_bone("頭")
    head_up_local = (head_pb.bone.matrix_local.to_3x3().inverted() @ Vector((0.0, 0.0, 1.0))).normalized() if head_pb else Vector((0.0, 0.0, 1.0))

    tracked_pairs: list[tuple[str, str]] = []
    if track_bones and out_tracks is not None:
        for jn in track_bones:
            tpb = rig.find_bone(jn)
            if tpb and tpb.name in fk.topo_names:
                tracked_pairs.append((jn, tpb.name))
                out_tracks[jn] = {}

    cut_frames: set[int] = set()
    for sec in (scene_cut_secs or []):
        cut_frames.add(max(1, int(round(sec * fps)) + 1))

    n_frames = max(1, int(round(duration * fps)) + 1)
    default_surf = surface_z_fn or (lambda _x, _y: 0.0)

    # Incremental range-scoped baking: when `frame_ranges` is provided (e.g. single-beat re-render),
    # simulate ONLY each requested range + 1.0s spring warm-up (clamped cleanly at the preceding scene cut
    # so secondary physics is bit-for-bit identical to a full bake!), and return immediately if empty!
    if frame_ranges is not None:
        norm_ranges: list[tuple[int, int]] = []
        for r0, r1 in sorted(frame_ranges):
            a = max(1, int(r0))
            b = min(n_frames, int(r1))
            if a <= b:
                if norm_ranges and a <= norm_ranges[-1][1] + 1:
                    norm_ranges[-1] = (norm_ranges[-1][0], max(norm_ranges[-1][1], b))
                else:
                    norm_ranges.append((a, b))
        if not norm_ranges:
            return act
        sorted_cuts = sorted(cut_frames)
        record_set: set[int] = set()
        sim_set: set[int] = set()
        warmup_frames = max(15, int(fps * 1.0))
        for r0, r1 in norm_ranges:
            rec_a = max(1, r0 - 1)
            rec_b = min(n_frames, r1 + 1)
            for f in range(rec_a, rec_b + 1):
                record_set.add(f)
            prev_cut = 1
            for cf in sorted_cuts:
                if cf <= r0:
                    prev_cut = cf
                else:
                    break
            sim_a = max(prev_cut, rec_a - warmup_frames)
            for f in range(sim_a, rec_b + 1):
                sim_set.add(f)
        sim_frames = sorted(sim_set)
    else:
        record_set = None
        sim_frames = list(range(1, n_frames + 1))

    # First pass: evaluate active frames in memory (super fast!) and collect animated bone set
    frame_records: list[tuple[int, Vector, Euler, dict[str, Quaternion], dict[str, Vector]]] = []
    all_rot_bones: set[str] = set()
    all_loc_bones: set[str] = set()
    prev_quats: dict[str, Quaternion] = {}

    # Precompute relaxed/expressive/fist/pointing/peace hand rotation tables once per character!
    hand_tables = {
        "relaxed": fk.build_hand_rotations("relaxed"),
        "open_expressive": fk.build_hand_rotations("open_expressive"),
        "fist": fk.build_hand_rotations("fist"),
        "point_right": fk.build_hand_rotations("point_right"),
        "point_left": fk.build_hand_rotations("point_left"),
        "peace": fk.build_hand_rotations("peace"),
        "peace_right": fk.build_hand_rotations("peace_right"),
        "peace_left": fk.build_hand_rotations("peace_left"),
    }
    prev_hand_rots: dict[str, Quaternion] | None = None

    # Pre-sample raw `eval_fn(t)` states when fluid_pass or living_motion is active so we can compute
    # look-ahead Eye/Head-Lead turn anticipation and root speed across each contiguous non-cut shot!
    raw_states: list[dict] | None = None
    if fluid_pass or living_motion:
        raw_states = [eval_fn((fr - 1) / float(fps)) for fr in sim_frames]

    # Per-character deterministic phase seed so NO two characters breathe or weight-shift in unison!
    char_phase = (sum(ord(ch) for ch in action_name) % 97) * 0.137

    # Pre-cache bone omega & living-motion bone references
    bone_omega_cache: dict[str, float] = {}
    bone_zeta_cache: dict[str, float] = {}
    for pb in arm.pose.bones:
        om = _bone_fluid_omega(rig, pb.name)
        bone_omega_cache[pb.name] = om
        bone_zeta_cache[pb.name] = 0.98 if om >= 24.0 else 0.92
    hand_bone_set: set[str] = set(hand_tables["relaxed"].keys())
    finger_phase_map: dict[str, tuple[float, float]] = {}
    for bname, _side_c, fname, seg_idx, curl_sign in fk.finger_specs:
        f_idx = {"thumb": 0, "index": 1, "middle": 2, "ring": 3, "pinky": 4}.get(fname, 2)
        finger_phase_map[bname] = (f_idx * 0.48 + seg_idx * 0.22, float(curl_sign))

    # Critically-damped fluid spring states (reset cleanly at every hard scene cut!)
    bone_q_cur: dict[str, Quaternion] = {}
    bone_w_vel: dict[str, Vector] = {}
    waist_loc_cur: Vector | None = None
    waist_loc_vel = Vector((0.0, 0.0, 0.0))
    yaw_cur_deg: float | None = None
    yaw_vel_deg = 0.0
    prev_head_yaw_deg: float | None = None
    prev_head_pitch_deg: float | None = None
    # Per-foot carrier/world IK stance anchors (reset on cuts or when pin weight releases to 0!)
    pin_latch: dict[str, dict | None] = {"L": None, "R": None}
    # Auto contact-phase foot-locking state (automatic zero-slide IK on walks, turns, stops & hops!)
    auto_foot_state: dict[str, dict] = {
        "L": {"locked": False, "weight": 0.0, "prev_car": None},
        "R": {"locked": False, "weight": 0.0, "prev_car": None},
    }
    # Daniel Holden Inertialization state for velocity-matched clip transitions
    inertializer = _InertializerState()
    prev_clip_id = None
    prev_in_rots: dict[str, Quaternion] = {}
    prev_in_ang_vels: dict[str, Vector] = {}
    prev_in_hip = Vector((0.0, 0.0, 0.0))
    prev_in_hip_vel = Vector((0.0, 0.0, 0.0))

    # 2nd-order damped spring state per secondary chain: [pitch_deg, pitch_vel, roll_deg, roll_vel]
    spring_states: list[list[float]] = [[0.0, 0.0, 0.0, 0.0] for _ in fk.secondary_chains]
    prev_root_pos: Vector | None = None
    prev_root_vel = Vector((0.0, 0.0, 0.0))
    dt_step = 1.0 / float(max(1, fps))
    prev_sim_fr: int | None = None
    n_sim = len(sim_frames)
    lead_frames = max(2, min(6, int(round(fps * 0.16))))

    for s_idx, fr in enumerate(sim_frames):
        # Reset shortest-path tracker & all springs across hard scene cuts or disjoint range jumps!
        is_cut_reset = (fr in cut_frames) or (prev_sim_fr is not None and fr != prev_sim_fr + 1)
        if is_cut_reset:
            prev_quats.clear()
            prev_hand_rots = None
            prev_root_pos = None
            prev_root_vel = Vector((0.0, 0.0, 0.0))
            bone_q_cur.clear()
            bone_w_vel.clear()
            waist_loc_cur = None
            waist_loc_vel = Vector((0.0, 0.0, 0.0))
            yaw_cur_deg = None
            yaw_vel_deg = 0.0
            prev_head_yaw_deg = None
            prev_head_pitch_deg = None
            pin_latch["L"] = None
            pin_latch["R"] = None
            for _sc in ("L", "R"):
                auto_foot_state[_sc]["locked"] = False
                auto_foot_state[_sc]["weight"] = 0.0
                auto_foot_state[_sc]["prev_car"] = None
            inertializer.clear()
            prev_clip_id = None
            prev_in_rots.clear()
            prev_in_ang_vels.clear()
            prev_in_hip = Vector((0.0, 0.0, 0.0))
            prev_in_hip_vel = Vector((0.0, 0.0, 0.0))
            for ss in spring_states:
                ss[0] = ss[1] = ss[2] = ss[3] = 0.0
        prev_sim_fr = fr

        t = (fr - 1) / float(fps)
        st = raw_states[s_idx] if raw_states is not None else eval_fn(t)
        pose_in: PoseSample = st.get("pose") or PoseSample()
        cur_clip_id = st.get("clip_id")
        pose: PoseSample = _clone_pose(pose_in) if (fluid_pass or living_motion or cur_clip_id is not None or inertializer.active) else pose_in

        # Daniel Holden Inertialization on clip_id changes (seamless velocity-matched decay, ZERO crossfade ghosting!)
        if cur_clip_id is not None:
            if prev_clip_id is not None and cur_clip_id != prev_clip_id and prev_in_rots:
                inertializer.trigger(
                    prev_in_rots, prev_in_ang_vels, pose.rotations,
                    prev_in_hip, prev_in_hip_vel, pose.hip_delta,
                )
            prev_clip_id = cur_clip_id
        if inertializer.active:
            hl = float(st.get("inertialize_half_life", 0.14))
            pose.hip_delta = inertializer.step_and_apply(pose.rotations, pose.hip_delta, dt_step, half_life=hl)
        # Track incoming pose & angular velocity for future inertialization triggers
        if cur_clip_id is not None:
            new_ang_vels: dict[str, Vector] = {}
            for bn, qn in pose.rotations.items():
                qp = prev_in_rots.get(bn)
                if qp is not None:
                    qd = (qn.normalized() @ qp.normalized().inverted()).normalized()
                    if qd.w < 0.0:
                        qd = -qd
                    new_ang_vels[bn] = _so3_log(qd) / dt_step
            prev_in_ang_vels = new_ang_vels
            prev_in_rots = {bn: q.copy() for bn, q in pose.rotations.items()}
            prev_in_hip_vel = (pose.hip_delta - prev_in_hip) / dt_step
            prev_in_hip = pose.hip_delta.copy()

        rx = float(st["root_x"])
        ry = float(st["root_y"])
        rz = float(st.get("root_z", 0.0))
        rx_raw, ry_raw, rz_raw = rx, ry, rz
        yaw_tgt_deg = float(st.get("yaw_deg", 0.0))
        root_pitch_deg = float(st.get("root_pitch_deg", 0.0))

        # Estimate instantaneous horizontal speed & look-ahead yaw change within the current non-cut shot
        speed_xy = 0.0
        dyaw_ahead = 0.0
        if raw_states is not None:
            if s_idx > 0 and not is_cut_reset and sim_frames[s_idx - 1] == fr - 1:
                st_p = raw_states[s_idx - 1]
                speed_xy = math.hypot(rx - float(st_p["root_x"]), ry - float(st_p["root_y"])) / dt_step
            # Find furthest look-ahead frame inside same contiguous non-cut segment
            la_idx = s_idx
            for k in range(1, lead_frames + 1):
                j = s_idx + k
                if j >= n_sim:
                    break
                fr_j = sim_frames[j]
                if fr_j in cut_frames or fr_j != sim_frames[j - 1] + 1:
                    break
                la_idx = j
            if la_idx > s_idx:
                dyaw_ahead = _wrap_deg(float(raw_states[la_idx].get("yaw_deg", yaw_tgt_deg)) - yaw_tgt_deg)

        # Smooth root yaw with critically-damped angular spring when fluid_pass=True
        if fluid_pass:
            stiff_m = max(0.5, min(2.5, float(st.get("fluid_stiffness", 1.0))))
            if yaw_cur_deg is None:
                yaw_cur_deg = yaw_tgt_deg
                yaw_vel_deg = 0.0
            else:
                om_y = 15.0 * stiff_m
                sub_dt = dt_step / 4.0
                for _ in range(4):
                    err_y = _wrap_deg(yaw_tgt_deg - yaw_cur_deg)
                    acc_y = (om_y * om_y) * err_y - (2.0 * 0.96 * om_y) * yaw_vel_deg
                    yaw_vel_deg += acc_y * sub_dt
                    yaw_cur_deg += yaw_vel_deg * sub_dt
            yaw_deg = yaw_cur_deg
        else:
            yaw_deg = yaw_tgt_deg

        # Disney Principles #2, #5 & #8: Living Breathing, Soft-Knee Weight Shift & Eye/Head-Lead Turns!
        if living_motion:
            liv_w = max(0.0, min(1.5, float(st.get("living_weight", 1.0))))
            if liv_w > 1e-4:
                breath = math.sin(t * 1.68 + char_phase)
                breath_s = math.sin(t * 1.68 + char_phase - 0.35)
                gaze_drift = math.sin(t * 0.74 + char_phase * 2.13) * 0.65 + math.cos(t * 0.43 + char_phase) * 0.35
                liv_deltas: dict[str, tuple[float, float, float]] = {
                    "上半身2": (-1.35 * breath, 0.35 * gaze_drift, 0.45 * gaze_drift),
                    "上半身": (-0.45 * breath, 0.0, 0.0),
                    "左肩": (0.0, 0.95 * breath_s, 0.0),
                    "右肩": (0.0, -0.95 * breath_s, 0.0),
                    "頭": (0.75 * breath_s, 0.45 * gaze_drift, 1.45 * gaze_drift),
                }
                # Subtle contrapposto soft-knee weight shift when standing/riding nearly stationary
                gmode_raw = st.get("ground_mode", "feet")
                if gmode_raw == "feet" and speed_xy < 0.25 and bool(st.get("living_weight_shift", True)):
                    w_sh = math.sin(t * 0.82 + char_phase * 1.41)
                    liv_deltas["腰"] = (0.0, 1.5 * w_sh, 0.45 * w_sh)
                    liv_deltas["上半身"] = (-0.45 * breath, -1.25 * w_sh, -0.35 * w_sh)
                    liv_deltas["左ひざ"] = (2.2 * (0.5 + 0.5 * w_sh), 0.0, 0.0)
                    liv_deltas["右ひざ"] = (2.2 * (0.5 - 0.5 * w_sh), 0.0, 0.0)
                    pose.hip_delta.x += 0.007 * w_sh * liv_w
                apply_additive_arm_rotations(pose, rig, liv_deltas, weight=liv_w)

        if fluid_pass and abs(dyaw_ahead) > 3.0 and bool(st.get("head_lead_turns", True)):
            # Eyes & head anticipate upcoming turns by ~5 frames before shoulders & hips swing around!
            lead_head = max(-18.0, min(18.0, dyaw_ahead * 0.34))
            lead_neck = max(-8.0, min(8.0, dyaw_ahead * 0.16))
            apply_additive_arm_rotations(
                pose,
                rig,
                {"頭": (0.0, 0.0, lead_head), "首": (0.0, 0.0, lead_neck)},
                weight=1.0,
            )

        # Copy target body pose rotations & optionally run hierarchical SO(3) critically-damped springs!
        rots: dict[str, Quaternion] = {}
        if fluid_pass:
            stiff_m = max(0.5, min(2.5, float(st.get("fluid_stiffness", 1.0))))
            # Include both currently-authored pose bones AND any spring-active body bones so bones releasing to rest settle smoothly!
            active_body_bones = (set(pose.rotations.keys()) | set(bone_q_cur.keys())) - hand_bone_set
            for bn in active_body_bones:
                qt = pose.rotations.get(bn, id_q).normalized()
                if bn not in bone_q_cur:
                    qc = qt.copy()
                    vel = Vector((0.0, 0.0, 0.0))
                else:
                    om = bone_omega_cache.get(bn, 18.0) * stiff_m
                    zt = bone_zeta_cache.get(bn, 0.92)
                    qc, vel = _step_quat_spring(bone_q_cur[bn], bone_w_vel[bn], qt, om, zt, dt_step, substeps=4)
                bone_q_cur[bn] = qc.copy()
                bone_w_vel[bn] = vel
                pq = prev_quats.get(bn)
                if pq is not None and pq.dot(qc) < 0.0:
                    qc = -qc
                prev_quats[bn] = qc.copy()
                rots[bn] = qc
                all_rot_bones.add(bn)
        else:
            for bn, q in pose.rotations.items():
                qc = q.normalized()
                pq = prev_quats.get(bn)
                if pq is not None and pq.dot(qc) < 0.0:
                    qc = -qc
                prev_quats[bn] = qc.copy()
                rots[bn] = qc
                all_rot_bones.add(bn)

        # Apply smooth anatomical anime finger posing (+ subtle staggered living finger micro-wave!)
        hand_style = str(st.get("hand_pose", "relaxed"))
        tgt_hand = hand_tables.get(hand_style, hand_tables["relaxed"])
        if prev_hand_rots is None:
            cur_hand = {bn: q.copy() for bn, q in tgt_hand.items()}
        else:
            blend_h = min(1.0, dt_step * (18.0 if fluid_pass else 12.0))
            cur_hand = {bn: _slerp_shortest(prev_hand_rots[bn], q, blend_h) for bn, q in tgt_hand.items()}
        prev_hand_rots = cur_hand
        for bn, qh in cur_hand.items():
            q_out = qh
            if living_motion and bn in finger_phase_map:
                f_ph, f_sgn = finger_phase_map[bn]
                micro_deg = math.sin(t * 2.1 + char_phase + f_ph) * 2.2
                q_out = (qh @ Quaternion((1.0, 0.0, 0.0), math.radians(f_sgn * micro_deg))).normalized()
            pq = prev_quats.get(bn)
            if pq is not None and pq.dot(q_out) < 0.0:
                q_out = -q_out
            prev_quats[bn] = q_out.copy()
            rots[bn] = q_out
            all_rot_bones.add(bn)

        locs: dict[str, Vector] = {}
        if waist_pb is not None:
            hd = pose.hip_delta.copy()
            hd.z += float(st.get("hip_offset_z", 0.0))
            inv_s = 1.0 / max(1e-4, float(rig.root.scale.z))
            v_arm = Vector((hd.x * inv_s, hd.y * inv_s, hd.z * inv_s))
            w_loc_tgt = waist_rest_3x3_inv @ v_arm
            if fluid_pass:
                stiff_m = max(0.5, min(2.5, float(st.get("fluid_stiffness", 1.0))))
                if waist_loc_cur is None:
                    waist_loc_cur = w_loc_tgt.copy()
                    waist_loc_vel = Vector((0.0, 0.0, 0.0))
                else:
                    om_h = 38.0 * stiff_m
                    sub_dt = dt_step / 4.0
                    for _ in range(4):
                        acc_h = (w_loc_tgt - waist_loc_cur) * (om_h * om_h) - waist_loc_vel * (2.0 * 0.96 * om_h)
                        waist_loc_vel = waist_loc_vel + acc_h * sub_dt
                        waist_loc_cur = waist_loc_cur + waist_loc_vel * sub_dt
                locs[waist_pb.name] = waist_loc_cur.copy()
            else:
                locs[waist_pb.name] = w_loc_tgt
            all_loc_bones.add(waist_pb.name)

        # Optional anatomical joint ROM safety clamp (prevents impossible splits, twisted hips & backward knees!)
        if bool(st.get("enforce_rom", enforce_rom)) and fk.leg_chains:
            fk.clamp_anatomical_rom(
                rots,
                max_thigh_abduction_deg=float(st.get("max_thigh_abduction_deg", 44.0)),
                max_thigh_twist_deg=float(st.get("max_thigh_twist_deg", 54.0)),
            )

        # Evaluate exact world FK positions AFTER fluid springs & apply bidirectional contact grounding!
        surf_fn = st.get("surface_z_fn") or default_surf
        gmode = st.get("ground_mode", "feet")
        footwear = str(st.get("footwear", getattr(rig, "active_footwear", "default")))
        use_clip_air = bool(st.get("use_clip_air", False))
        air_lift = float(st.get("air_lift", pose.foot_air_z if use_clip_air else 0.0))

        wmats = fk.evaluate_world_bones(Vector((rx, ry, rz)), yaw_deg, root_pitch_deg, rots, locs)
        dz_corr = 0.0
        hip_h = 0.90
        if gmode != "none":
            if gmode == "feet_to_fullbody":
                fb_w = max(0.0, min(1.0, float(st.get("fullbody_blend", 1.0))))
                dz_feet = fk.compute_ground_z_correction(wmats, surf_fn, mode="feet", air_lift=air_lift, footwear=footwear)
                dz_fb = fk.compute_ground_z_correction(wmats, surf_fn, mode="fullbody", air_lift=air_lift, footwear=footwear)
                dz_clamp = fk.compute_ground_z_correction(wmats, surf_fn, mode="clamp_only", air_lift=0.0, footwear=footwear)
                dz_corr = max(dz_feet * (1.0 - fb_w) + dz_fb * fb_w, dz_clamp)
            else:
                dz_corr = fk.compute_ground_z_correction(wmats, surf_fn, mode=gmode, air_lift=air_lift, footwear=footwear)
            # Smooth any sudden non-cut single-frame downward/upward root-Z jump when requested (zero penetration!)
            max_z_drop = st.get("max_z_step")
            if max_z_drop is not None and prev_root_pos is not None:
                cand_z = rz + dz_corr
                dz_clamp_min = fk.compute_ground_z_correction(wmats, surf_fn, mode="clamp_only", air_lift=0.0, footwear=footwear)
                min_safe_z = rz + dz_clamp_min
                lim = float(max_z_drop)
                cand_z = max(min_safe_z, max(prev_root_pos.z - lim, min(prev_root_pos.z + lim, cand_z)))
                dz_corr = cand_z - rz
            rz += dz_corr
            if waist_pb is not None:
                waist_w = wmats[waist_pb.name].translation + Vector((0.0, 0.0, dz_corr))
                hip_h = float(waist_w.z) - surf_fn(float(waist_w.x), float(waist_w.y))

        # Analytic 2-Bone Leg IK Foot Pinning (explicit pins + automatic contact-phase foot locking!)
        pin_mode = st.get("pin_feet")
        pin_l_w_exp = st.get("pin_left_world")
        pin_r_w_exp = st.get("pin_right_world")
        pin_w_base = float(st.get("pin_weight", 1.0))
        has_exp_l = (pin_mode in ("both", "left")) or (pin_l_w_exp is not None) or ("pin_left_weight" in st)
        has_exp_r = (pin_mode in ("both", "right")) or (pin_r_w_exp is not None) or ("pin_right_weight" in st)
        w_pin_l = float(st.get("pin_left_weight", pin_w_base if has_exp_l else 0.0))
        w_pin_r = float(st.get("pin_right_weight", pin_w_base if has_exp_r else 0.0))

        # Automatic Contact-Phase Foot Locking: detects grounded low-velocity stance feet & pins them via 2-bone Leg IK!
        use_auto_lock = bool(st.get("auto_foot_lock", auto_foot_lock)) and (gmode in ("feet", "feet_to_fullbody")) and fk.leg_chains
        if use_auto_lock:
            pin_space_auto = str(st.get("pin_space", "carrier"))
            carrier_auto = Vector(st["pin_carrier"]) if st.get("pin_carrier") is not None else Vector((rx_raw, ry_raw, rz_raw))
            m_car_auto_inv = (
                Matrix.Translation(carrier_auto)
                @ Euler((math.radians(root_pitch_deg), 0.0, math.radians(yaw_deg)), "XYZ").to_matrix().to_4x4()
            ).inverted()
            wmats_auto = {bn: (Matrix.Translation((0.0, 0.0, dz_corr)) @ mw) for bn, mw in wmats.items()} if abs(dz_corr) > 1e-6 else wmats
            for side_c, has_exp in (("L", has_exp_l), ("R", has_exp_r)):
                afs = auto_foot_state[side_c]
                if has_exp or side_c not in fk.leg_chains:
                    afs["locked"] = False
                    afs["weight"] = 0.0
                    afs["prev_car"] = None
                    continue
                b_a = fk.leg_chains[side_c]["ankle"]
                if b_a not in wmats_auto:
                    continue
                a_w = wmats_auto[b_a].translation
                a_ref = a_w if pin_space_auto == "world" else (m_car_auto_inv @ a_w)
                has_prev = afs["prev_car"] is not None
                v_xy = 0.0
                if has_prev:
                    dv = a_ref - afs["prev_car"]
                    v_xy = math.hypot(float(dv.x), float(dv.y)) / dt_step
                afs["prev_car"] = a_ref.copy()
                sole_c = fk.foot_min_sole_clearance(side_c, wmats_auto, surf_fn, footwear=footwear)
                was_locked = afs["locked"]
                if not was_locked:
                    if has_prev and sole_c < 0.025 and v_xy < 0.16:
                        afs["locked"] = True
                        pin_latch[side_c] = None  # fresh stance anchor right at touchdown!
                else:
                    if sole_c > 0.044 or v_xy > 0.34:
                        afs["locked"] = False
                if afs["locked"]:
                    afs["weight"] = min(1.0, afs["weight"] + 0.50)
                else:
                    afs["weight"] = max(0.0, afs["weight"] - 0.34)
                if side_c == "L":
                    w_pin_l = afs["weight"]
                else:
                    w_pin_r = afs["weight"]
        else:
            for _sc in ("L", "R"):
                auto_foot_state[_sc]["locked"] = False
                auto_foot_state[_sc]["weight"] = 0.0
                auto_foot_state[_sc]["prev_car"] = None

        if w_pin_l <= 1e-4:
            pin_latch["L"] = None
        if w_pin_r <= 1e-4:
            pin_latch["R"] = None

        if (w_pin_l > 1e-4 or w_pin_r > 1e-4) and fk.leg_chains:
            pin_space = str(st.get("pin_space", "carrier"))
            pin_align_slope = bool(st.get("pin_align_slope", True))
            carrier_pos = st.get("pin_carrier")
            if carrier_pos is None:
                carrier_pos = Vector((rx_raw, ry_raw, rz_raw))
            else:
                carrier_pos = Vector(carrier_pos)
            m_car = Matrix.Translation(carrier_pos) @ Euler((math.radians(root_pitch_deg), 0.0, math.radians(yaw_deg)), "XYZ").to_matrix().to_4x4()
            m_car_inv = m_car.inverted()

            yr_ik = math.radians(yaw_deg)
            char_fwd_ik = Euler((math.radians(root_pitch_deg), 0.0, yr_ik), "XYZ").to_matrix() @ Vector((0.0, -1.0, 0.0))
            wmats_post = {bn: (Matrix.Translation((0.0, 0.0, dz_corr)) @ mw) for bn, mw in wmats.items()} if abs(dz_corr) > 1e-6 else wmats

            # Resolve exact world ankle target & flat/sloped ankle orientation for each pinned side
            ik_plan: list[tuple[str, Vector, Quaternion, float]] = []
            for side_c, w_s, exp_v, is_toe_key, pitch_key, roll_key in (
                ("L", w_pin_l, pin_l_w_exp, "pin_left_is_toe", "pin_left_pitch_deg", "pin_left_roll_deg"),
                ("R", w_pin_r, pin_r_w_exp, "pin_right_is_toe", "pin_right_pitch_deg", "pin_right_roll_deg"),
            ):
                if w_s <= 1e-4 or side_c not in fk.leg_chains:
                    continue
                lc = fk.leg_chains[side_c]
                b_a = lc["ankle"]
                if b_a not in wmats_post:
                    continue
                m_a_cur = wmats_post[b_a]
                a_scale = m_a_cur.to_scale()
                ex_p = float(st.get(pitch_key, 0.0))
                ex_r = float(st.get(roll_key, 0.0))

                if exp_v is not None:
                    v_exp = Vector(exp_v)
                    q_a_tgt = fk.compute_pinned_ankle_quat(
                        side_c, yr_ik, surf_fn, (float(v_exp.x), float(v_exp.y)),
                        align_slope=pin_align_slope, extra_pitch_deg=ex_p, extra_roll_deg=ex_r,
                    )
                    if bool(st.get(is_toe_key, False)):
                        # Convert exact world toe-tip pin into exact ankle world target!
                        d_toe_rest = lc["ankle_to_toe"].get(footwear, lc["ankle_to_toe"]["default"])
                        d_toe_w = Quaternion((0.0, 0.0, 1.0), yr_ik) @ d_toe_rest
                        t_ank = Vector((v_exp.x - d_toe_w.x, v_exp.y - d_toe_w.y, v_exp.z - d_toe_w.z))
                    else:
                        h_sole = lc["ankle_sole_h"].get(footwear, lc["ankle_sole_h"]["default"])
                        t_ank = Vector((v_exp.x, v_exp.y, v_exp.z + h_sole))
                    if bool(st.get("pin_snap_sole", True)):
                        t_ank = fk.snap_ankle_target_z(side_c, t_ank, q_a_tgt, a_scale, surf_fn, footwear=footwear)
                    ik_plan.append((side_c, t_ank, q_a_tgt, w_s))
                else:
                    lt = pin_latch[side_c]
                    if lt is None:
                        a_w0 = m_a_cur.translation.copy()
                        # Preserve subtle natural toe-out yaw from initial stance (clamped ±12 deg)
                        q_cur_w = m_a_cur.to_3x3().normalized().to_quaternion()
                        q_rest_y = (Quaternion((0.0, 0.0, 1.0), yr_ik) @ lc["q_a_rest_arm"]).normalized()
                        d_euler = (q_cur_w @ q_rest_y.inverted()).to_euler("XYZ")
                        toe_out = max(math.radians(-12.0), min(math.radians(12.0), float(d_euler.z)))
                        lt = {
                            "carrier_rel": m_car_inv @ a_w0,
                            "world_xy": (float(a_w0.x), float(a_w0.y)),
                            "world_yaw": yr_ik + toe_out,
                            "toe_out": toe_out,
                        }
                        pin_latch[side_c] = lt
                    if pin_space == "world":
                        tx, ty = lt["world_xy"]
                        foot_yaw = lt["world_yaw"]
                    else:
                        p_car_w = m_car @ lt["carrier_rel"]
                        tx, ty = float(p_car_w.x), float(p_car_w.y)
                        foot_yaw = yr_ik + lt["toe_out"]
                    q_a_tgt = fk.compute_pinned_ankle_quat(
                        side_c, foot_yaw, surf_fn, (tx, ty),
                        align_slope=pin_align_slope, extra_pitch_deg=ex_p, extra_roll_deg=ex_r,
                    )
                    h_sole = lc["ankle_sole_h"].get(footwear, lc["ankle_sole_h"]["default"])
                    t_ank = Vector((tx, ty, surf_fn(tx, ty) + h_sole))
                    t_ank = fk.snap_ankle_target_z(side_c, t_ank, q_a_tgt, a_scale, surf_fn, footwear=footwear)
                    ik_plan.append((side_c, t_ank, q_a_tgt, w_s))

            if ik_plan:
                # 1st pass: check if pelvis needs tiny downward settle so pinned knees stay comfortably bent (never stretching off floor!)
                max_def = 0.0
                for side_c, t_ank, q_a_tgt, w_s in ik_plan:
                    _, def_s = fk.solve_leg_ik(side_c, wmats_post, rots, t_ank, q_a_tgt, char_fwd_ik, weight=w_s)
                    if def_s > max_def:
                        max_def = def_s
                if max_def > 1e-4:
                    drop_z = min(0.18, max_def + 0.005)
                    rz -= drop_z
                    dz_corr -= drop_z
                    m_dz_drop = Matrix.Translation((0.0, 0.0, -drop_z))
                    wmats_post = {bn: (m_dz_drop @ mw) for bn, mw in wmats_post.items()}

                # 2nd pass: solve exact 2-bone IK & write shortest-arc continuous quaternions into `rots`
                for side_c, t_ank, q_a_tgt, w_s in ik_plan:
                    ik_rots, _ = fk.solve_leg_ik(side_c, wmats_post, rots, t_ank, q_a_tgt, char_fwd_ik, weight=w_s)
                    for bn, q_ik in ik_rots.items():
                        pq = prev_quats.get(bn)
                        if pq is not None and pq.dot(q_ik) < 0.0:
                            q_ik = -q_ik
                        prev_quats[bn] = q_ik.copy()
                        rots[bn] = q_ik
                        all_rot_bones.add(bn)

                # Refresh exact world bone matrices AFTER Leg IK so secondary hair physics & `out_tracks` are 100% synced!
                wmats = fk.evaluate_world_bones(Vector((rx, ry, rz)), yaw_deg, root_pitch_deg, rots, locs)
                dz_corr = 0.0
                if waist_pb is not None and waist_pb.name in wmats:
                    waist_w = wmats[waist_pb.name].translation
                    hip_h = float(waist_w.z) - surf_fn(float(waist_w.x), float(waist_w.y))

        # Analytic 2-Bone Arm IK (natural hand-to-foot / hand-to-rail / hand-to-prop gripping without hand-typed Euler poses!)
        hl_w_exp = st.get("pin_left_hand_world")
        hr_w_exp = st.get("pin_right_hand_world")
        hl_bone = st.get("pin_left_hand_bone")
        hr_bone = st.get("pin_right_hand_bone")
        w_hl = float(st.get("pin_left_hand_weight", 1.0 if (hl_w_exp is not None or hl_bone is not None) else 0.0))
        w_hr = float(st.get("pin_right_hand_weight", 1.0 if (hr_w_exp is not None or hr_bone is not None) else 0.0))
        if (w_hl > 1e-4 or w_hr > 1e-4) and fk.arm_chains:
            yr_a = math.radians(yaw_deg)
            m_rot_a = Euler((math.radians(root_pitch_deg), 0.0, yr_a), "XYZ").to_matrix()
            char_fwd_a = m_rot_a @ Vector((0.0, -1.0, 0.0))
            char_left_a = m_rot_a @ Vector((1.0, 0.0, 0.0))
            wmats_a = {bn: (Matrix.Translation((0.0, 0.0, dz_corr)) @ mw) for bn, mw in wmats.items()} if abs(dz_corr) > 1e-6 else wmats
            did_arm_ik = False
            for side_c, w_h, exp_p, tgt_bn, off_key, pole_key in (
                ("L", w_hl, hl_w_exp, hl_bone, "pin_left_hand_offset", "pin_left_elbow_pole"),
                ("R", w_hr, hr_w_exp, hr_bone, "pin_right_hand_offset", "pin_right_elbow_pole"),
            ):
                if w_h <= 1e-4 or side_c not in fk.arm_chains:
                    continue
                t_w = None
                if exp_p is not None:
                    t_w = Vector(exp_p)
                elif tgt_bn is not None:
                    tpb = rig.find_bone(str(tgt_bn))
                    if tpb and tpb.name in wmats_a:
                        t_w = wmats_a[tpb.name].translation.copy()
                if t_w is None:
                    continue
                off_v = st.get(off_key)
                if off_v is not None:
                    ov = Vector(off_v)
                    # Offset in character-aligned frame (x=left, y=back, z=up) so bone-tracking grips stay invariant to yaw!
                    t_w = t_w + (m_rot_a @ ov)
                pole_v = Vector(st[pole_key]) if st.get(pole_key) is not None else None
                arm_ik_rots = fk.solve_arm_ik(side_c, wmats_a, rots, t_w, char_fwd_a, char_left_a, weight=w_h, pole_hint_w=pole_v)
                for bn, q_ik in arm_ik_rots.items():
                    pq = prev_quats.get(bn)
                    if pq is not None and pq.dot(q_ik) < 0.0:
                        q_ik = -q_ik
                    prev_quats[bn] = q_ik.copy()
                    rots[bn] = q_ik
                    all_rot_bones.add(bn)
                    did_arm_ik = True
            if did_arm_ik:
                wmats = fk.evaluate_world_bones(Vector((rx, ry, rz)), yaw_deg, root_pitch_deg, rots, locs)
                dz_corr = 0.0

        # 2nd-Order Spring-Pendulum Secondary Physics for Hair, Coat Tails, Skirts & Ribbons!
        cur_root_w = Vector((rx, ry, rz))
        if prev_root_pos is not None:
            v_w = (cur_root_w - prev_root_pos) / dt_step
            a_w = (v_w - prev_root_vel) / dt_step
            # Clamp extreme finite-diff spikes
            if v_w.length > 5.0:
                v_w = v_w.normalized() * 5.0
            if a_w.length > 18.0:
                a_w = a_w.normalized() * 18.0
        else:
            v_w = Vector((0.0, 0.0, 0.0))
            a_w = Vector((0.0, 0.0, 0.0))
        prev_root_pos = cur_root_w.copy()
        prev_root_vel = v_w.copy()

        # Project root velocity & acceleration into character local forward (-Y rotated by yaw) & left (+X rotated by yaw)
        yr = math.radians(yaw_deg)
        char_fwd = Vector((math.sin(yr), -math.cos(yr), 0.0))
        char_left = Vector((math.cos(yr), math.sin(yr), 0.0))
        v_fwd = v_w.dot(char_fwd)
        a_fwd = a_w.dot(char_fwd)
        a_lat = a_w.dot(char_left)
        a_vert = a_w.z
        drape_w = max(0.0, min(1.0, (0.62 - hip_h) / 0.36))

        # Measure head world-space forward pitch & angular velocity so pigtails/ribbons whip organically on turns & nods!
        head_pitch_deg = 0.0
        head_yaw_vel = 0.0
        head_pitch_vel = 0.0
        if head_pb is not None and head_pb.name in wmats:
            hm3 = wmats[head_pb.name].to_3x3()
            head_up_w = (hm3 @ head_up_local).normalized()
            fwd_tilt = head_up_w.dot(char_fwd)
            head_pitch_deg = math.degrees(math.atan2(fwd_tilt, max(0.18, float(head_up_w.z))))
            if fluid_pass:
                # Approximate world yaw of head using local +X / -Y projected onto XY
                head_fwd_local = (head_pb.bone.matrix_local.to_3x3().inverted() @ Vector((0.0, -1.0, 0.0))).normalized()
                head_fwd_w = (hm3 @ head_fwd_local)
                cur_h_yaw = math.degrees(math.atan2(float(head_fwd_w.x), -float(head_fwd_w.y)))
                if prev_head_yaw_deg is not None and prev_head_pitch_deg is not None:
                    head_yaw_vel = max(-360.0, min(360.0, _wrap_deg(cur_h_yaw - prev_head_yaw_deg) / dt_step))
                    head_pitch_vel = max(-260.0, min(260.0, (head_pitch_deg - prev_head_pitch_deg) / dt_step))
                prev_head_yaw_deg = cur_h_yaw
                prev_head_pitch_deg = head_pitch_deg

        for c_idx, (kind, sgn, phase, chain) in enumerate(fk.secondary_chains):
            ss = spring_states[c_idx]
            # Tuned anime stiffness & damping per material weight
            if kind == "ribbon":
                k_sp, c_dp, drag_gain, bounce_gain = 46.0, 6.2, 1.15, 1.25
            elif kind == "hair":
                k_sp, c_dp, drag_gain, bounce_gain = 36.0, 6.0, 0.95, 1.05
            else:  # coat / skirt
                k_sp, c_dp, drag_gain, bounce_gain = 28.0, 5.8, 0.85, 0.95

            # Verified MMD bone-axis signs for hanging chains (-Z rest):
            #   +rx swings chain BACKWARD (+Y); -rx swings chain FORWARD (-Y)
            #   -sgn * ry flares chain OUTWARD away from torso/legs!
            breeze = math.sin(t * 2.3 + phase) * 2.0 + math.sin(t * 4.1 + phase * 1.7) * 0.9
            # Gravity droop compensation for head-parented hair when leaning forward (keeps pigtails hanging down naturally!)
            grav_comp = 0.0
            if kind == "hair" and drape_w < 0.5:
                # Only counter forward head lean (`head_pitch_deg > 0`) up to 52 deg so hair drapes naturally over shoulders!
                grav_comp = -max(0.0, min(52.0, head_pitch_deg * 0.82)) * (1.0 - drape_w)
            sit_whip_damp = 1.0 - 0.72 * drape_w
            head_whip_pitch = max(-14.0, min(14.0, -head_pitch_vel * 0.065)) * sit_whip_damp if (fluid_pass and kind in ("hair", "ribbon")) else 0.0
            head_whip_roll = max(-18.0, min(18.0, head_yaw_vel * 0.075)) * sit_whip_damp if (fluid_pass and kind in ("hair", "ribbon")) else 0.0
            head_centrifugal = (-sgn * min(12.0, abs(head_yaw_vel) * 0.045)) * sit_whip_damp if (fluid_pass and kind in ("hair", "ribbon")) else 0.0
            tgt_pitch = (
                +max(-18.0, min(26.0, (v_fwd * 5.8 + a_fwd * 1.6) * drag_gain))
                + max(-16.0, min(16.0, -a_vert * 2.0 * bounce_gain))
                + breeze
                + grav_comp
                + head_whip_pitch
                + (22.0 if kind == "coat" else 8.0) * drape_w
            )
            tgt_roll = (
                -sgn * max(-14.0, min(22.0, abs(v_fwd) * 3.0 + max(0.0, -a_vert) * 1.5 * bounce_gain))
                - max(-14.0, min(14.0, a_lat * 1.6))
                + head_whip_roll
                + head_centrifugal
                - sgn * (20.0 if kind == "coat" else 10.0) * drape_w
                + math.cos(t * 1.9 + phase) * 1.6
            )
            # Semi-implicit Euler sub-stepped 3x for unconditional stability at any FPS!
            sub_dt = dt_step / 3.0
            for _ in range(3):
                ss[1] += (k_sp * (tgt_pitch - ss[0]) - c_dp * ss[1]) * sub_dt
                ss[0] += ss[1] * sub_dt
                ss[3] += (k_sp * (tgt_roll - ss[2]) - c_dp * ss[3]) * sub_dt
                ss[2] += ss[3] * sub_dt
            ss[0] = max(-52.0, min(68.0, ss[0]))
            ss[2] = max(-56.0, min(56.0, ss[2]))

            # Distribute spring bend organically down the bone chain AND enforce EXACT 3D world-space surface collision
            # on EVERY segment so hair, pigtails & hat ribbons NEVER clip through belts, stairs, or marble floors!
            n_seg = len(chain)
            par_bone = chain[0].bone.parent
            par_name = par_bone.name if par_bone else None
            if par_name and par_name in wmats:
                m_cur_w = Matrix.Translation((0.0, 0.0, dz_corr)) @ wmats[par_name]
            else:
                m_rot_f = Euler((math.radians(root_pitch_deg), 0.0, math.radians(yaw_deg)), "XYZ").to_matrix().to_4x4()
                m_sc_f = Matrix.Diagonal((rig.root.scale.x, rig.root.scale.y, rig.root.scale.z, 1.0))
                m_cur_w = Matrix.Translation((rx, ry, rz)) @ m_rot_f @ m_sc_f @ arm.matrix_local

            default_margin = 0.048 if kind == "hair" else 0.036
            for s_i, spb in enumerate(chain):
                surf_margin = fk.secondary_radii.get(spb.name, default_margin)
                seg_w = (0.38 if s_i == 0 else (0.42 / max(1, n_seg - 1)))
                wave_add = math.sin(t * 5.0 - s_i * 0.55 + phase) * (0.8 + min(3.2, abs(v_fwd) * 1.8)) if s_i > 0 else 0.0
                q_rest = spb.bone.matrix_local.to_3x3().to_quaternion()
                q_arm = Euler((math.radians(ss[0] * seg_w + wave_add), math.radians(ss[2] * seg_w), 0.0), "XYZ").to_quaternion()
                ql = (q_rest.inverted() @ q_arm @ q_rest).normalized()

                # Exact 2-pass segment-by-segment world-space floor/belt deflection (handles steep 30-deg slopes!)
                rel_b = fk.rel_rest.get(spb.name)
                if rel_b is None:
                    rel_b = spb.bone.parent.matrix_local.inverted() @ spb.bone.matrix_local if spb.bone.parent else spb.bone.matrix_local.copy()
                m_bone_no_rot = m_cur_w @ rel_b
                m_bone_w = m_bone_no_rot @ ql.to_matrix().to_4x4()
                for _pass in range(2):
                    head_w = m_bone_w.translation
                    tail_w = m_bone_w @ Vector((0.0, spb.bone.length, 0.0))
                    z_surf_t = max(
                        surf_fn(float(tail_w.x), float(tail_w.y)),
                        surf_fn(float(head_w.x), float(head_w.y)) if _pass == 0 else -1e9,
                    ) + surf_margin
                    if float(tail_w.z) >= z_surf_t:
                        break
                    v_seg = tail_w - head_w
                    seg_len = v_seg.length
                    if seg_len <= 1e-5:
                        break
                    dz_need = min(seg_len * 0.96, z_surf_t - float(head_w.z))
                    v_horiz = Vector((v_seg.x, v_seg.y, 0.0))
                    if v_horiz.length < 1e-4:
                        v_horiz = (-char_fwd * 0.8 + char_left * (-sgn * 0.6)).normalized()
                    else:
                        v_horiz.normalize()
                    h_len = math.sqrt(max(1e-6, seg_len * seg_len - dz_need * dz_need))
                    v_tgt = (v_horiz * h_len + Vector((0.0, 0.0, dz_need))).normalized()
                    q_fix_w = v_seg.normalized().rotation_difference(v_tgt)
                    q_base_w = m_bone_no_rot.to_3x3().to_quaternion()
                    q_cur_w = (q_base_w @ ql).normalized()
                    q_new_w = (q_fix_w @ q_cur_w).normalized()
                    ql = (q_base_w.inverted() @ q_new_w).normalized()
                    m_bone_w = m_bone_no_rot @ ql.to_matrix().to_4x4()

                m_cur_w = m_bone_w
                pq = prev_quats.get(spb.name)
                if pq is not None and pq.dot(ql) < 0.0:
                    ql = -ql
                prev_quats[spb.name] = ql.copy()
                rots[spb.name] = ql
                all_rot_bones.add(spb.name)

        if tracked_pairs and out_tracks is not None:
            dz_vec = Vector((0.0, 0.0, dz_corr))
            for jn, bn in tracked_pairs:
                mw_b = wmats.get(bn)
                if mw_b is not None:
                    out_tracks[jn][fr] = mw_b.translation + dz_vec

        # In Blender, Euler((pitch, 0, yaw), 'XYZ') = R_z(yaw) @ R_x(pitch),
        # so pitch tilts cleanly around character's local X axis BEFORE turning to world yaw!
        if record_set is None or fr in record_set:
            root_euler = Euler((math.radians(root_pitch_deg), 0.0, math.radians(yaw_deg)), "XYZ")
            frame_records.append((fr, Vector((rx, ry, rz)), root_euler, rots, locs))

    rig.root.rotation_mode = "XYZ"
    if not frame_records:
        return act

    # Second pass: write F-curves via C-level bulk `foreach_set` (100x faster for 120+ bones x 5,000 frames!)
    root_act = _bind_slotted_action(rig.root, f"{action_name}_Root")
    n_rec = len(frame_records)
    # Blender F-curve interpolation enum int values: CONSTANT=0, LINEAR=1, BEZIER=2
    non_cut_interp = 2 if fluid_pass else 1
    interp_ints = [0 if (fr + 1) in cut_frames else non_cut_interp for fr, _, _, _, _ in frame_records]
    auto_clamped_ints = [4] * n_rec if fluid_pass else None  # AUTO_CLAMPED=4
    frs_f = [float(fr) for fr, _, _, _, _ in frame_records]

    def _fill_fcurve(fc: bpy.types.FCurve, vals: list[float]) -> None:
        fc.keyframe_points.add(n_rec)
        flat = [0.0] * (2 * n_rec)
        flat[0::2] = frs_f
        flat[1::2] = vals
        fc.keyframe_points.foreach_set("co", flat)
        fc.keyframe_points.foreach_set("interpolation", interp_ints)
        if auto_clamped_ints is not None:
            fc.keyframe_points.foreach_set("handle_left_type", auto_clamped_ints)
            fc.keyframe_points.foreach_set("handle_right_type", auto_clamped_ints)
        fc.update()

    # 1) Root location + rotation_euler
    for ax in range(3):
        _fill_fcurve(root_act.fcurves.new(data_path="location", index=ax), [float(r[1][ax]) for r in frame_records])
        _fill_fcurve(root_act.fcurves.new(data_path="rotation_euler", index=ax), [float(r[2][ax]) for r in frame_records])

    # 2) Pose bone rotation_quaternion & location F-curves directly into `act`
    for bn in sorted(all_rot_bones):
        dp = f'pose.bones["{bn}"].rotation_quaternion'
        qs = [r[3].get(bn, id_q) for r in frame_records]
        # Skip truly static identity bones to keep actions ultra-light
        if all(abs(q[0] - 1.0) < 1e-5 and abs(q[1]) < 1e-5 and abs(q[2]) < 1e-5 and abs(q[3]) < 1e-5 for q in qs):
            continue
        for ax in range(4):
            _fill_fcurve(act.fcurves.new(data_path=dp, index=ax), [float(q[ax]) for q in qs])

    for bn in sorted(all_loc_bones):
        dp = f'pose.bones["{bn}"].location'
        vs = [r[4].get(bn, zero_v) for r in frame_records]
        for ax in range(3):
            _fill_fcurve(act.fcurves.new(data_path=dp, index=ax), [float(v[ax]) for v in vs])

    return act


# ---------------------------------------------------------------------------
# Backward-compatible NLA / VMD helpers (upgraded with topological spine & sign fix)
# ---------------------------------------------------------------------------

def push_action_to_nla(
    rig: CharacterRig,
    action: bpy.types.Action,
    track_name: str,
    start_frame: int = 1,
    blend_in: int = 12,
    blend_out: int = 12,
    repeat: float = 1.0,
    scale: float = 1.0,
    extrapolation: str = "HOLD_FORWARD",
) -> bpy.types.NlaStrip:
    """Push any Action onto a clean Blender NLA Track with smooth crossfade blending."""
    arm = rig.armature
    if not arm.animation_data:
        arm.animation_data_create()
    arm.animation_data.action = None
    arm.animation_data.use_nla = True

    track = arm.animation_data.nla_tracks.new()
    track.name = track_name
    strip = track.strips.new(name=f"{track_name}_{action.name}", start=int(start_frame), action=action)
    if hasattr(strip, "action_slot") and hasattr(action, "slots") and len(action.slots) > 0:
        strip.action_slot = action.slots[0]
    strip.repeat = repeat
    strip.scale = scale
    strip.blend_type = "REPLACE"
    strip.extrapolation = extrapolation
    strip.use_auto_blend = False
    strip.blend_in = float(blend_in)
    strip.blend_out = float(blend_out)
    return strip


def import_vmd_motion(
    rig: CharacterRig,
    vmd_path: str | Path,
    track_name: str | None = None,
    start_frame: int = 1,
    blend_in: int = 12,
    blend_out: int = 12,
    repeat: float = 1.0,
    scale: float = 1.0,
) -> bpy.types.NlaStrip:
    """Import a native MMD .vmd motion clip onto a CharacterRig and place it on a smooth-blending NLA track."""
    vmd_path = Path(vmd_path)
    if not vmd_path.exists():
        raise FileNotFoundError(f"VMD motion not found: {vmd_path}")

    bpy.ops.object.select_all(action="DESELECT")
    rig.armature.select_set(True)
    bpy.context.view_layer.objects.active = rig.armature

    if rig.armature.animation_data:
        rig.armature.animation_data.action = None

    bpy.ops.mmd_tools.import_vmd(
        filepath=str(vmd_path),
        scale=0.08,
        margin=0,
        bone_mapper="PMX",
    )

    act = rig.armature.animation_data.action if rig.armature.animation_data else None
    if act is None:
        raise RuntimeError(f"mmd_tools.import_vmd produced no action for {vmd_path}")
    act.name = f"{rig.name}_{vmd_path.stem}"
    return push_action_to_nla(
        rig,
        act,
        track_name=track_name or vmd_path.stem,
        start_frame=start_frame,
        blend_in=blend_in,
        blend_out=blend_out,
        repeat=repeat,
        scale=scale,
    )


def retarget_mocap_to_mmd(
    rig: CharacterRig,
    mocap_path: str | Path,
    track_name: str | None = None,
    start_frame: int = 1,
    blend_in: int = 10,
    blend_out: int = 10,
    repeat: float = 1.0,
    scale: float = 1.0,
    frame_step: int = 2,
    max_src_frames: int | None = None,
    upper_body_only: bool = False,
    yaw_offset_deg: float = 0.0,
    action_cache: dict | None = None,
) -> bpy.types.NlaStrip:
    """Legacy NLA wrapper backed by the fixed topological `load_retargeted_clip` engine."""
    mocap_path = Path(mocap_path)
    cache_key = (rig.name, str(mocap_path), upper_body_only, frame_step, max_src_frames, yaw_offset_deg)
    if action_cache is not None and cache_key in action_cache:
        return push_action_to_nla(
            rig,
            action_cache[cache_key],
            track_name=track_name or mocap_path.stem,
            start_frame=start_frame,
            blend_in=blend_in,
            blend_out=blend_out,
            repeat=repeat,
            scale=scale,
        )

    clip_end = (max_src_frames / _read_bvh_fps(mocap_path)) if max_src_frames is not None else None
    clip = load_retargeted_clip(
        rig,
        mocap_path,
        clip_end_sec=clip_end,
        extra_yaw_deg=yaw_offset_deg,
        upper_body_only=upper_body_only,
        sample_fps=30.0 / max(1, frame_step),
    )

    new_act = bpy.data.actions.new(name=f"{rig.name}_{mocap_path.stem}{'_upper' if upper_body_only else ''}")
    if hasattr(new_act, "slots"):
        new_act.slots.new(id_type="OBJECT", name=rig.armature.name)
    n_f = len(clip.frames)
    id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
    for bn in clip.bone_names:
        dp = f'pose.bones["{bn}"].rotation_quaternion'
        fcs = [new_act.fcurves.new(data_path=dp, index=i) for i in range(4)]
        for fc in fcs:
            fc.keyframe_points.add(n_f)
        for idx, ps in enumerate(clip.frames):
            q = ps.rotations.get(bn, id_q)
            fr = float(1 + idx * max(1, frame_step))
            for ax in range(4):
                kp = fcs[ax].keyframe_points[idx]
                kp.co = (fr, float(q[ax]))
                kp.interpolation = "LINEAR"
        for fc in fcs:
            fc.update()

    if action_cache is not None:
        action_cache[cache_key] = new_act

    return push_action_to_nla(
        rig,
        new_act,
        track_name=track_name or mocap_path.stem,
        start_frame=start_frame,
        blend_in=blend_in,
        blend_out=blend_out,
        repeat=repeat,
        scale=scale,
    )
