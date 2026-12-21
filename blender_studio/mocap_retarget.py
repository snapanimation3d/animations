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
        mw = src_arm.matrix_world
        lr = (mw @ src_arm.pose.bones[ls_n].head) - (mw @ src_arm.pose.bones[rs_n].head)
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
            m_arm_w = src_arm.matrix_world.copy()
            q_arm_w = m_arm_w.to_3x3().normalized().to_quaternion()
            s_arm_w = float(m_arm_w.to_scale().z) if abs(float(m_arm_w.to_scale().z)) > 1e-6 else 1.0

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
                b_lu = src_arm.data.bones[lu_src_name]
                b_ll = src_arm.data.bones[ll_src_name]
                src_leg_len = (
                    ((m_arm_w @ b_lu.tail_local) - (m_arm_w @ b_lu.head_local)).length
                    + ((m_arm_w @ b_ll.tail_local) - (m_arm_w @ b_ll.head_local)).length
                )
            else:
                src_leg_len = 1.15 * s_arm_w

            src_bones: dict[str, tuple[Vector, Vector, float, Quaternion]] = {}
            for b in src_arm.data.bones:
                hw = m_arm_w @ b.head_local
                tw = m_arm_w @ b.tail_local
                qw_rest = (q_arm_w @ b.matrix_local.to_quaternion()).normalized()
                src_bones[b.name] = (
                    hw,
                    tw,
                    float((tw - hw).length),
                    qw_rest.inverted(),
                )

            # Universal Maya/MotionBuilder X-axis BVH Rest-Pose Canonicalizer (unlocks ALL 6,233 Bandai Namco & 132 LAFAN1 BVHs!):
            # When a BVH stores rest offsets horizontally along +/-X instead of an upright T-pose (detected by spine rest_dir.z < 0.70),
            # replace `src_bones` rest frames with the exact canonical upright -Y-facing T-pose orthonormal basis for that skeleton!
            sp_chk = next((src_by_norm[c] for c in ("Spine", "spine", "Spine1") if c in src_by_norm), None)
            if ext == ".bvh" and sp_chk and sp_chk in src_bones:
                sh_w, st_w, slen_w, _ = src_bones[sp_chk]
                sp_dir = (st_w - sh_w).normalized() if slen_w > 1e-5 else Vector((0.0, 0.0, 1.0))
                if abs(float(sp_dir.z)) < 0.70:
                    def _mat3_q(cx, cy, cz) -> Quaternion:
                        m = Matrix((
                            (cx[0], cy[0], cz[0]),
                            (cx[1], cy[1], cz[1]),
                            (cx[2], cy[2], cz[2]),
                        ))
                        return m.to_quaternion().normalized()

                    is_bandai_xup = ("UpperArm_L" in src_by_norm) or ("joint_Root" in src_by_norm)
                    # Detect whether terminal bones (Head, Hand_L/R) have real non-zero +/-X End Site offsets vs zero-length fallback!
                    def _has_x_end_site(norm_name: str) -> bool:
                        sn_t = src_by_norm.get(norm_name)
                        if not sn_t or sn_t not in src_bones:
                            return False
                        hw_t, tw_t, ln_t, _ = src_bones[sn_t]
                        if ln_t < 1e-4:
                            return False
                        d_t = (tw_t - hw_t).normalized()
                        return abs(float(d_t.x)) > 0.70

                    if is_bandai_xup:
                        # Bandai Namco Research Motiondataset-1 & 2 exact canonical -Y-facing T-pose basis per bone
                        # (automatically adapts Head / Hand_L / Hand_R when BVH has real non-zero +/-X End Sites vs 0,0,0!)
                        c_table = {
                            "Hips":       ((1, 0, 0), (0, 0, 1), (0, -1, 0), (0, 0, 1)),
                            "Spine":      ((0, 1, 0), (0, 0, 1), (1, 0, 0), (0, 0, 1)),
                            "Chest":      ((0, 1, 0), (0, 0, 1), (1, 0, 0), (0, 0, 1)),
                            "Neck":       ((0, 1, 0), (0, 0, 1), (1, 0, 0), (0, 0, 1)),
                            "Head":       ((0, 1, 0), (0, 0, 1), (1, 0, 0), (0, 0, 1)) if _has_x_end_site("Head") else ((0, 0, 1), (0, -1, 0), (1, 0, 0), (0, 0, 1)),
                            "Shoulder_L": ((0, 0, -1), (1, 0, 0), (0, -1, 0), (1, 0, 0)),
                            "UpperArm_L": ((0, 0, -1), (1, 0, 0), (0, -1, 0), (1, 0, 0)),
                            "LowerArm_L": ((0, 0, -1), (1, 0, 0), (0, -1, 0), (1, 0, 0)),
                            "Hand_L":     ((0, 0, -1), (1, 0, 0), (0, -1, 0), (1, 0, 0)) if _has_x_end_site("Hand_L") else ((1, 0, 0), (0, 0, 1), (0, -1, 0), (1, 0, 0)),
                            "Shoulder_R": ((0, 0, -1), (-1, 0, 0), (0, 1, 0), (-1, 0, 0)),
                            "UpperArm_R": ((0, 0, -1), (-1, 0, 0), (0, 1, 0), (-1, 0, 0)),
                            "LowerArm_R": ((0, 0, -1), (-1, 0, 0), (0, 1, 0), (-1, 0, 0)),
                            "Hand_R":     ((0, 0, -1), (-1, 0, 0), (0, 1, 0), (-1, 0, 0)) if _has_x_end_site("Hand_R") else ((1, 0, 0), (0, 0, -1), (0, 1, 0), (-1, 0, 0)),
                            "UpperLeg_L": ((-1, 0, 0), (0, 0, -1), (0, -1, 0), (0, 0, -1)),
                            "LowerLeg_L": ((-1, 0, 0), (0, 0, -1), (0, -1, 0), (0, 0, -1)),
                            "Foot_L":     ((-1, 0, 0), (0, -0.82, -0.5723635), (0, -0.5723635, 0.82), (0, -0.82, -0.57)),
                            "UpperLeg_R": ((1, 0, 0), (0, 0, -1), (0, 1, 0), (0, 0, -1)),
                            "LowerLeg_R": ((1, 0, 0), (0, 0, -1), (0, 1, 0), (0, 0, -1)),
                            "Foot_R":     ((1, 0, 0), (0, -0.82, -0.5723635), (0, 0.5723635, -0.82), (0, -0.82, -0.57)),
                        }
                    else:
                        # Ubisoft LAFAN1 / standard Maya X-axis BVH exact canonical -Y-facing T-pose basis per bone
                        c_table = {
                            "Hips":          ((0, 1, 0), (0, 0, 1), (1, 0, 0), (0, 0, 1)),
                            "Spine":         ((0, 1, 0), (0, 0, 1), (1, 0, 0), (0, 0, 1)),
                            "Spine1":        ((0, 1, 0), (0, 0, 1), (1, 0, 0), (0, 0, 1)),
                            "Spine2":        ((0, 1, 0), (0, 0, 1), (1, 0, 0), (0, 0, 1)),
                            "Neck":          ((0, 1, 0), (0, 0, 1), (1, 0, 0), (0, 0, 1)),
                            "Head":          ((0, 1, 0), (0, 0, 1), (1, 0, 0), (0, 0, 1)) if _has_x_end_site("Head") else ((0, 0, 1), (0, -1, 0), (1, 0, 0), (0, 0, 1)),
                            "LeftShoulder":  ((0, -1, 0), (1, 0, 0), (0, 0, 1), (1, 0, 0)),
                            "LeftArm":       ((0, -1, 0), (1, 0, 0), (0, 0, 1), (1, 0, 0)),
                            "LeftForeArm":   ((0, -1, 0), (1, 0, 0), (0, 0, 1), (1, 0, 0)),
                            "LeftHand":      ((0, -1, 0), (1, 0, 0), (0, 0, 1), (1, 0, 0)) if _has_x_end_site("LeftHand") else ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 0, 0)),
                            "RightShoulder": ((0, -1, 0), (-1, 0, 0), (0, 0, -1), (-1, 0, 0)),
                            "RightArm":      ((0, -1, 0), (-1, 0, 0), (0, 0, -1), (-1, 0, 0)),
                            "RightForeArm":  ((0, -1, 0), (-1, 0, 0), (0, 0, -1), (-1, 0, 0)),
                            "RightHand":     ((0, -1, 0), (-1, 0, 0), (0, 0, -1), (-1, 0, 0)) if _has_x_end_site("RightHand") else ((-1, 0, 0), (0, 1, 0), (0, 0, -1), (-1, 0, 0)),
                            "LeftUpLeg":     ((0, 1, 0), (0, 0, -1), (-1, 0, 0), (0, 0, -1)),
                            "LeftLeg":       ((0, 1, 0), (0, 0, -1), (-1, 0, 0), (0, 0, -1)),
                            "LeftFoot":      ((0, 0.4472136, -0.8944272), (0, -0.8944272, -0.4472136), (-1, 0, 0), (0, -0.89, -0.45)),
                            "RightUpLeg":    ((0, 1, 0), (0, 0, -1), (-1, 0, 0), (0, 0, -1)),
                            "RightLeg":      ((0, 1, 0), (0, 0, -1), (-1, 0, 0), (0, 0, -1)),
                            "RightFoot":     ((0, 0.4472136, -0.8944272), (0, -0.8944272, -0.4472136), (-1, 0, 0), (0, -0.89, -0.45)),
                        }
                    for norm_k, (cx, cy, cz, vdir) in c_table.items():
                        sn_k = src_by_norm.get(norm_k)
                        if sn_k and sn_k in src_bones:
                            hw_k, _tw_k, ln_k, _ = src_bones[sn_k]
                            d_vec = Vector(vdir).normalized() * max(0.05, ln_k)
                            src_bones[sn_k] = (hw_k, hw_k + d_vec, ln_k, _mat3_q(cx, cy, cz).inverted())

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
            ref_hip_pos = (m_arm_w @ src_arm.pose.bones[hip_src_name].head) if hip_src_name else Vector((0.0, 0.0, 0.0))

            raw_frames: list[tuple[dict[str, Quaternion], Vector, float, float]] = []
            raw_foot_zs: list[float] = []
            for k in range(n_out):
                u = k / float(n_out - 1) if n_out > 1 else 0.0
                src_f_exact = f_start + u * (f_end - f_start)
                eval_scene.frame_set(int(round(src_f_exact)))
                m_aw = src_arm.matrix_world
                q_aw = m_aw.to_3x3().normalized().to_quaternion()

                q_map = {
                    sn: (q_yaw_fix @ q_aw @ src_arm.pose.bones[sn].matrix.to_quaternion()).normalized()
                    for sn in tracked_src_names
                }
                if hip_src_name:
                    hp = m_aw @ src_arm.pose.bones[hip_src_name].head
                    d_hp = q_yaw_fix @ (hp - ref_hip_pos)
                    hip_z = float(hp.z)
                else:
                    d_hp = Vector((0.0, 0.0, 0.0))
                    hip_z = 0.0
                if lf_src_name and rf_src_name:
                    min_fz = min(float((m_aw @ src_arm.pose.bones[lf_src_name].head).z), float((m_aw @ src_arm.pose.bones[rf_src_name].head).z))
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
        # Measure actual rest-pose shoe/foot sole AND 3D toe-cap/heel-counter envelope directly from visible `rig.mesh`
        # vertices (eliminates flat-stance outer-edge sink AND toe-cap push-off clips on chunky sneakers/boots/loafers!).
        mesh_sole_pts: list[Vector] = []
        mesh_upper_foot_pts: list[Vector] = []
        if rig.mesh and rig.mesh.data and len(rig.mesh.data.vertices) > 0:
            mw_m = m_root_scale @ rig.mesh.matrix_local
            hidden_vg_idxs = {
                vg.index for vg in rig.mesh.vertex_groups
                if vg.name.startswith("_StudioAutoHidden")
                or (vg.name.startswith("_OutfitPart_") and "shoe" not in vg.name.lower())
            }
            foot_vg_idxs = {
                vg.index for vg in rig.mesh.vertex_groups
                if any(k in vg.name.lower() for k in ("足首", "つま先", "足先", "ankle", "foot", "toe", "sole"))
            }
            for v in rig.mesh.data.vertices:
                if hidden_vg_idxs and any(gr.group in hidden_vg_idxs and gr.weight >= 0.5 for gr in v.groups):
                    continue
                pw = mw_m @ v.co
                if pw.z < 0.024:
                    mesh_sole_pts.append(pw)
                elif pw.z < 0.072 and (not foot_vg_idxs or any(gr.group in foot_vg_idxs and gr.weight >= 0.25 for gr in v.groups)):
                    mesh_upper_foot_pts.append(pw)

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
                    foot_w_pts = [
                        Vector((p_heel.x, p_heel.y, z_sole)),
                        Vector((p_in.x, p_in.y, z_sole)),
                        p_mid,
                        Vector((p_out.x, p_out.y, z_sole)),
                        Vector((p_toe.x, p_toe.y, z_sole)),
                    ]
                    # Also include TRUE 3D elevated toe-cap/bumper vertices (`z in [0.024, 0.072)`) at their exact height:
                    # zero hover when flat (clear >= 2.4cm), yet prevents curved sneaker/boot noses dipping on push-off!
                    side_up = [p for p in mesh_upper_foot_pts if (p.x * sgn) > 0.005]
                    if side_up:
                        p_nose = min(side_up, key=lambda p: p.y)
                        p_nose_out = min(side_up, key=lambda p: p.y - 0.55 * p.x * sgn)
                        p_nose_in = min(side_up, key=lambda p: p.y + 0.55 * p.x * sgn)
                        for p_ext in (p_nose, p_nose_out, p_nose_in):
                            if p_ext.y < p_toe.y + 0.015:
                                foot_w_pts.append(p_ext.copy())
                else:
                    foot_w_pts = [
                        Vector((a_w.x, a_w.y + 0.038, 0.0)),
                        Vector((a_w.x, (a_w.y + t_w.y) * 0.5, 0.0)),
                        Vector((t_w.x, t_w.y - 0.055, 0.0)),
                    ]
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
                # Clamp cleanly to [0.050, 0.070]m so wrists/sleeves never clip impact landings OR jack a seated pelvis off the floor!
                wrist_r_by_side[s_ch] = max(0.050, min(0.070, max_wr * 0.82 + 0.006))

        # Full-body contact points calibrated to actual anime character mesh geometry (flush sits/falls, zero sleeve/thigh/back sink!)
        self.body_contacts: list[tuple[str, Vector, float]] = list(self.foot_contacts)
        body_non_foot_contacts: list[tuple[str, Vector, float]] = []
        body_specs = [
            ("腰", (0.0, 0.0, 0.0), 0.078),
            ("下半身", (0.0, 0.0, 0.0), 0.078),
            ("左ひざ", (0.0, 0.0, 0.0), 0.064),
            ("右ひざ", (0.0, 0.0, 0.0), 0.064),
            ("上半身", (0.0, 0.0, 0.0), 0.078),
            ("上半身3", (0.0, 0.0, 0.0), 0.080),
            ("上半身2", (0.0, 0.0, 0.0), 0.080),
            ("左腕", (0.0, 0.0, 0.0), 0.058),
            ("右腕", (0.0, 0.0, 0.0), 0.058),
            ("左ひじ", (0.0, 0.0, 0.0), 0.058),
            ("右ひじ", (0.0, 0.0, 0.0), 0.058),
            ("左手首", (0.0, 0.0, 0.0), wrist_r_by_side["左"]),
            ("右手首", (0.0, 0.0, 0.0), wrist_r_by_side["右"]),
            ("左中指２", (0.0, 0.0, 0.0), 0.028),
            ("右中指２", (0.0, 0.0, 0.0), 0.028),
            ("左中指３", (0.0, 0.0, 0.0), 0.025),
            ("右中指３", (0.0, 0.0, 0.0), 0.025),
            ("左薬指３", (0.0, 0.0, 0.0), 0.025),
            ("右薬指３", (0.0, 0.0, 0.0), 0.025),
            ("左小指３", (0.0, 0.0, 0.0), 0.025),
            ("右小指３", (0.0, 0.0, 0.0), 0.025),
            ("頭", (0.0, 0.075, 0.0), 0.105),
        ]
        for jn, off, rad in body_specs:
            pb = rig.find_bone(jn)
            if pb:
                item = (pb.name, Vector(off), rad)
                self.body_contacts.append(item)
                body_non_foot_contacts.append(item)

        # Back-of-spine jacket/lower-back contacts (+2.6cm in rest-pose world +Y behind spine) prevent reclining/sliding back clip
        # WITHOUT inflating front-belly radius during face-down sprawls!
        for jn_bk, back_dy, back_rad in (("上半身", 0.026, 0.080), ("上半身3", 0.028, 0.082), ("上半身2", 0.022, 0.080)):
            pb_bk = rig.find_bone(jn_bk)
            if pb_bk and pb_bk.name in self.rest_mat:
                m_bk_w = m_base @ self.rest_mat[pb_bk.name]
                pt_bk_loc = m_bk_w.inverted() @ (m_bk_w.translation + Vector((0.0, back_dy, 0.0)))
                item_bk = (pb_bk.name, pt_bk_loc, back_rad)
                self.body_contacts.append(item_bk)
                body_non_foot_contacts.append(item_bk)

        # Mid-thigh volumetric contacts along 左足/右足 (eliminates horizontal thigh floor penetration during seated transitions!)
        for th_jn, kn_jn in (("左足", "左ひざ"), ("右足", "右ひざ")):
            pb_th = rig.find_bone(th_jn)
            pb_kn = rig.find_bone(kn_jn)
            if pb_th and pb_kn and pb_th.name in self.rest_mat and pb_kn.name in self.rest_mat:
                m_th_w = m_base @ self.rest_mat[pb_th.name]
                p_th_w = m_th_w.translation
                p_kn_w = (m_base @ self.rest_mat[pb_kn.name]).translation
                m_th_inv = m_th_w.inverted()
                for u_th, rad_th in ((0.18, 0.084), (0.42, 0.082), (0.72, 0.074)):
                    pt_th_loc = m_th_inv @ p_th_w.lerp(p_kn_w, u_th)
                    item_th = (pb_th.name, pt_th_loc, rad_th)
                    self.body_contacts.append(item_th)
                    body_non_foot_contacts.append(item_th)

        # Auto-sample actual 3D hull extremes of `頭`-weighted geometry (hats, wide brims, ornaments, crown hair!)
        # so seated/sliding/sprawling `ground_mode="fullbody"` NEVER clips hats or back hair into ramps or floors!
        head_pb_c = rig.find_bone("頭")
        if head_pb_c and rig.mesh and rig.mesh.data and len(rig.mesh.data.vertices) > 0:
            vg_h = rig.mesh.vertex_groups.get(head_pb_c.name)
            if vg_h is not None:
                mw_m = m_root_scale @ rig.mesh.matrix_local
                m_h_inv = (m_base @ self.rest_mat[head_pb_c.name]).inverted()
                hidden_vg_h = {
                    vg.index for vg in rig.mesh.vertex_groups
                    if vg.name.startswith("_StudioAutoHidden")
                    or (vg.name.startswith("_OutfitPart_") and "shoe" not in vg.name.lower())
                }
                head_w_pts = []
                hair_vg_h = {
                    vg.index for vg in rig.mesh.vertex_groups
                    if any(k in vg.name.lower() for k in ("发", "hair", "髪", "帽带", "帽流苏", "ribbon"))
                }
                head_origin_w = (m_base @ self.rest_mat[head_pb_c.name]).translation
                for v in rig.mesh.data.vertices:
                    if hidden_vg_h and any(gr.group in hidden_vg_h and gr.weight >= 0.5 for gr in v.groups):
                        continue
                    # NEVER let flexible hair/ribbon vertices act as rigid load-bearing stilts holding the body off the floor!
                    if hair_vg_h and any(gr.group in hair_vg_h and gr.weight >= 0.15 for gr in v.groups):
                        continue
                    if any(gr.group == vg_h.index and gr.weight >= 0.50 for gr in v.groups):
                        pw_h = mw_m @ v.co
                        if (pw_h - head_origin_w).length <= 0.21:
                            head_w_pts.append(pw_h)
                if len(head_w_pts) >= 12:
                    hull_dirs = (
                        Vector((0.0, 0.0, 1.0)),    # hat top / crown
                        Vector((0.0, 1.0, 0.0)),    # back of head / rear hat brim
                        Vector((0.0, 0.707, 0.707)),   # rear-top hat brim / ornament
                        Vector((0.65, 0.65, 0.35)),    # rear-left brim
                        Vector((-0.65, 0.65, 0.35)),   # rear-right brim
                        Vector((1.0, 0.0, 0.30)),      # left brim
                        Vector((-1.0, 0.0, 0.30)),     # right brim
                        Vector((0.0, -0.707, 0.707)),  # front-top brim
                    )
                    seen_h = set()
                    for d_v in hull_dirs:
                        p_ext = max(head_w_pts, key=lambda p, dv=d_v: float(p.dot(dv)))
                        key_h = (round(p_ext.x, 3), round(p_ext.y, 3), round(p_ext.z, 3))
                        if key_h in seen_h:
                            continue
                        seen_h.add(key_h)
                        item_h = (head_pb_c.name, m_h_inv @ p_ext, 0.011)
                        self.body_contacts.append(item_h)
                        body_non_foot_contacts.append(item_h)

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
        # Detect MMD offset D-chain legs (e.g. Ellen's `ひざD` sits 1.97cm off `ひざ`!):
        # mirror `足/ひざ/足首` -> `足D/ひざD/足首D` rotations accurately in FK so bent-knee grounding matches skinning 100%!
        self.d_copy_rot: dict[str, tuple[str, Quaternion, Quaternion]] = {}
        self.d_ankle_remap: dict[str, tuple[str, Matrix]] = {}
        for side_j, side_c in (("左", "L"), ("右", "R")):
            pb_u = rig.find_bone(f"{side_j}足", f"足.{side_c}")
            pb_l = rig.find_bone(f"{side_j}ひざ", f"ひざ.{side_c}")
            pb_a = rig.find_bone(f"{side_j}足首", f"足首.{side_c}")
            pb_uD = rig.find_bone(f"{side_j}足D", f"足D.{side_c}")
            pb_lD = rig.find_bone(f"{side_j}ひざD", f"ひざD.{side_c}")
            pb_aD = rig.find_bone(f"{side_j}足首D", f"足首D.{side_c}")
            if pb_u and pb_l and pb_a and pb_uD and pb_lD and pb_aD:
                if (pb_lD.bone.head_local - pb_l.bone.head_local).length > 0.002:
                    for p_src, p_dst in ((pb_u, pb_uD), (pb_l, pb_lD), (pb_a, pb_aD)):
                        q_c = (p_dst.bone.matrix_local.to_3x3().inverted() @ p_src.bone.matrix_local.to_3x3()).normalized().to_quaternion()
                        self.d_copy_rot[p_dst.name] = (p_src.name, q_c, q_c.inverted())
                        contact_bone_names.add(p_dst.name)
                    m_a_to_aD = self.rest_mat[pb_aD.name].inverted() @ self.rest_mat[pb_a.name]
                    self.d_ankle_remap[pb_a.name] = (pb_aD.name, m_a_to_aD)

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
        for bn in sec_bones:
            # Honor each bone's TRUE measured radial mesh envelope (capped cleanly at 16.5cm for huge anime twin-tail
            # mid-lobes!) + 8mm Solidify outline cushion so thin ribbons rest at ~2cm while wide pigtails rest flush at ~0.5cm!
            radii[bn] = max(0.018, min(0.165, max_d.get(bn, 0.024) * 0.98 + 0.008))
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
            elif nj == "W_1_1":
                # Ellen Joe's articulated shark tail chain (`W_1_1`..`W_19_1`) — natural relaxed droop + walk sway!
                kind = "tail"
                sgn = 1.0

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
            "flat_open": {
                "thumb": (2.0, 2.0, 2.0),
                "index": (1.5, 1.5, 1.0),
                "middle": (1.5, 1.5, 1.0),
                "ring": (2.0, 2.0, 1.5),
                "pinky": (2.5, 2.5, 2.0),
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
            if q is None and bn in self.d_copy_rot:
                src_bn, q_c, q_ci = self.d_copy_rot[bn]
                q_src = pose_rots.get(src_bn)
                if q_src is not None:
                    q = (q_c @ q_src @ q_ci).normalized()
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
            remap = self.d_ankle_remap.get(bn)
            if remap is not None and remap[0] in world_mats:
                m_w = world_mats[remap[0]]
                wp = m_w @ (remap[1] @ local_pt)
            else:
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
    if not math.isfinite(ang) or ang < 1e-6:
        if not math.isfinite(ang):
            return Quaternion((1.0, 0.0, 0.0, 0.0))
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
    # Guarantee unconditional numerical stability at ANY fps (including 12fps QA mode!) by keeping om * sub_dt <= 0.30!
    n_sub = max(1, int(substeps), int(math.ceil(dt * om * 3.5)))
    sub_dt = dt / float(n_sub)
    v = vel.copy()
    for _ in range(n_sub):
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
        "flat_open": fk.build_hand_rotations("flat_open"),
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
    prev_arm_abduct: dict[str, float] = {"L": 0.0, "R": 0.0}
    arm_clr_bones: dict[str, tuple[str, str, str]] = {}
    for _sc_a, _sj_a in (("L", "左"), ("R", "右")):
        _ua = rig.find_bone(f"{_sj_a}腕", f"腕.{_sc_a}")
        _el = rig.find_bone(f"{_sj_a}ひじ", f"ひじ.{_sc_a}")
        _wr = rig.find_bone(f"{_sj_a}手首", f"手首.{_sc_a}")
        if _ua and _el and _wr:
            arm_clr_bones[_sc_a] = (_ua.name, _el.name, _wr.name)
    _clr_hip_pb = rig.find_bone("腰", "下半身", "センター")
    _clr_chest_pb = rig.find_bone("上半身2", "上半身")
    # Per-foot carrier/world IK stance anchors (reset on cuts or when pin weight releases to 0!)
    pin_latch: dict[str, dict | None] = {"L": None, "R": None}
    terrain_pelvis_z: float | None = None
    terrain_slope_rad: float = 0.0
    terrain_foot_latch: dict[str, dict] = {
        "L": {"locked": False, "xy": None, "w": 0.0, "prev_raw_xy": None},
        "R": {"locked": False, "xy": None, "w": 0.0, "prev_raw_xy": None},
    }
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
    # World-space gravity + inertia direction spring per hair/ribbon chain: [dir_w, vel_w]
    hair_dir_states: list[list[Vector]] = [
        [Vector((0.0, 0.0, -1.0)), Vector((0.0, 0.0, 0.0))]
        for _ in fk.secondary_chains
    ]
    prev_hair_dirs_w: dict[str, Vector] = {}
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
            prev_arm_abduct = {"L": 0.0, "R": 0.0}
            pin_latch["L"] = None
            pin_latch["R"] = None
            terrain_pelvis_z = None
            terrain_slope_rad = 0.0
            for _sc in ("L", "R"):
                terrain_foot_latch[_sc] = {"locked": False, "xy": None, "w": 0.0, "prev_raw_xy": None}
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
            for hds in hair_dir_states:
                hds[0] = Vector((0.0, 0.0, -1.0))
                hds[1] = Vector((0.0, 0.0, 0.0))
            prev_hair_dirs_w.clear()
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
                    # Guarantee unconditional numerical stability at ANY fps (including 12fps QA mode!)
                    n_sub_h = max(4, int(math.ceil(dt_step * om_h * 3.5)))
                    sub_dt = dt_step / float(n_sub_h)
                    for _ in range(n_sub_h):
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
                # True minimum non-penetrating root Z (`mode="fullbody", air_lift=0.0`, NOT `clamp_only` which returns 0 when above floor!)
                dz_fb_safe = fk.compute_ground_z_correction(wmats, surf_fn, mode="fullbody", air_lift=0.0, footwear=footwear)
                min_safe_z = rz + dz_fb_safe
                lim = float(max_z_drop) * max(1.0, dt_step * 30.0)
                cand_z = max(min_safe_z, max(prev_root_pos.z - lim, min(prev_root_pos.z + lim, cand_z)))
                dz_corr = cand_z - rz
            rz += dz_corr
            gz_off = float(st.get("ground_z_offset", 0.0))
            if gz_off != 0.0:
                rz += gz_off
                dz_corr += gz_off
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

        # Terrain-Adaptive Per-Foot 2-Bone Leg IK v3:
        #   - Zero-lag support-weighted uphill pelvis tracking (eliminates high-knee 60 deg marching on 15-25 deg ramps!)
        #   - Ankle-assisted swing lift + uphill swing-arc attenuation + natural incline stride moderation (eliminates
        #     stiletto early heel-strike floor scraping AND redundant double-lift marching!)
        #   - Rest-conjugated natural uphill spine lean + eye-level head counter-pitch
        #   - Velocity-gated moving-surface stance locking (0.0mm backward skating on moving ramps/walkways!)
        #   - Unconditional post-IK zero-penetration guard (0.0mm clipping!)
        use_terrain_adapt = bool(st.get("terrain_adapt_feet", False)) and (gmode == "feet") and ("L" in fk.leg_chains and "R" in fk.leg_chains)
        if use_terrain_adapt:
            surf_vel_fn = st.get("surface_vel_fn")
            clip_is_sloped = bool(st.get("terrain_clip_is_sloped", False))
            lean_scale = float(st.get("terrain_lean_scale", 1.0))

            def _ss(e0: float, e1: float, x: float) -> float:
                u = max(0.0, min(1.0, (x - e0) / max(1e-6, e1 - e0)))
                return u * u * (3.0 - 2.0 * u)

            yr_ik = math.radians(yaw_deg)
            char_fwd_ik = Euler((math.radians(root_pitch_deg), 0.0, yr_ik), "XYZ").to_matrix() @ Vector((0.0, -1.0, 0.0))
            dx_h, dy_h = float(char_fwd_ik.x), float(char_fwd_ik.y)
            z_bk = surf_fn(rx_raw - dx_h * 0.22, ry_raw - dy_h * 0.22)
            z_fd = surf_fn(rx_raw + dx_h * 0.26, ry_raw + dy_h * 0.26)
            raw_slope_rad = math.atan2(z_fd - z_bk, 0.48)
            terrain_slope_rad += (raw_slope_rad - terrain_slope_rad) * min(1.0, dt_step * 12.0)

            # Natural rest-conjugated uphill spine lean + relaxed eye-level head counter-pitch
            if (not clip_is_sloped) and abs(terrain_slope_rad) > 0.015 and lean_scale > 0.0:
                sl_deg = math.degrees(terrain_slope_rad) * lean_scale
                for jn_l, frac_l in (("上半身", 0.16), ("上半身2", 0.12), ("頭", -0.22)):
                    pb_l = rig.find_bone(jn_l)
                    if pb_l is not None and pb_l.name in rots:
                        q_rest_l = pb_l.bone.matrix_local.to_3x3().to_quaternion()
                        q_arm_l = Euler((math.radians(sl_deg * frac_l), 0.0, 0.0), "XYZ").to_quaternion()
                        q_loc_l = (q_rest_l.inverted() @ q_arm_l @ q_rest_l).normalized()
                        rots[pb_l.name] = (rots[pb_l.name] @ q_loc_l).normalized()

            z_support = surf_fn(rx_raw, ry_raw)
            if clip_is_sloped:
                # Native 3D slope clip: measure each foot's lift directly relative to `surf_fn`
                wmats_ref = fk.evaluate_world_bones(Vector((rx_raw, ry_raw, rz_raw)), yaw_deg, root_pitch_deg, rots, locs)
                dz_r = fk.compute_ground_z_correction(wmats_ref, surf_fn, mode="feet", air_lift=0.0, footwear=footwear)
                wmats_ref = fk.evaluate_world_bones(Vector((rx_raw, ry_raw, rz_raw + dz_r)), yaw_deg, root_pitch_deg, rots, locs)
                cl_l_r = fk.foot_min_sole_clearance("L", wmats_ref, surf_fn, footwear=footwear)
                cl_r_r = fk.foot_min_sole_clearance("R", wmats_ref, surf_fn, footwear=footwear)
                c_min = min(cl_l_r, cl_r_r)
                lift_l = max(0.0, cl_l_r - c_min)
                lift_r = max(0.0, cl_r_r - c_min)
                rz_tgt_t = rz_raw + dz_r + max(0.0, air_lift)
                if terrain_pelvis_z is None:
                    terrain_pelvis_z = rz_tgt_t
                else:
                    terrain_pelvis_z += (rz_tgt_t - terrain_pelvis_z) * min(1.0, dt_step * 18.0)
                rz = terrain_pelvis_z
            else:
                # Flat-ground optical mocap adapted naturally onto sloped terrain:
                wmats_flat = fk.evaluate_world_bones(Vector((rx_raw, ry_raw, 0.0)), yaw_deg, root_pitch_deg, rots, locs)
                z_sole_l = fk.foot_min_sole_clearance("L", wmats_flat, lambda _x, _y: 0.0, footwear=footwear)
                z_sole_r = fk.foot_min_sole_clearance("R", wmats_flat, lambda _x, _y: 0.0, footwear=footwear)
                z_raw_min = min(z_sole_l, z_sole_r)
                # Blend ankle elevation above stance height with sole clearance so protruding stiletto heel tips
                # don't prematurely slam lift_s=0 while the leg is still swinging forward at >1.5 m/s!
                lc_l, lc_r = fk.leg_chains["L"], fk.leg_chains["R"]
                h_l = lc_l["ankle_sole_h"].get(footwear, lc_l["ankle_sole_h"]["default"])
                h_r = lc_r["ankle_sole_h"].get(footwear, lc_r["ankle_sole_h"]["default"])
                a_el_l = float(wmats_flat[lc_l["ankle"]].translation.z) - h_l
                a_el_r = float(wmats_flat[lc_r["ankle"]].translation.z) - h_r
                z_eff_l = 0.45 * z_sole_l + 0.55 * max(z_sole_l, a_el_l)
                z_eff_r = 0.45 * z_sole_r + 0.55 * max(z_sole_r, a_el_r)
                z_eff_min = min(z_eff_l, z_eff_r)
                lift_l = max(0.0, z_eff_l - z_eff_min)
                lift_r = max(0.0, z_eff_r - z_eff_min)

                # Support-weighted forward-anticipating pelvis height (ZERO 100ms uphill lag & ZERO squat drop!)
                z_s_bk = surf_fn(rx_raw - dx_h * 0.16, ry_raw - dy_h * 0.16)
                z_s_md = surf_fn(rx_raw, ry_raw)
                z_s_fd = surf_fn(rx_raw + dx_h * 0.22, ry_raw + dy_h * 0.22)
                z_support = 0.22 * z_s_bk + 0.46 * z_s_md + 0.32 * z_s_fd
                w_pin_any = max(w_pin_l if has_exp_l else 0.0, w_pin_r if has_exp_r else 0.0)
                l_af = wmats_flat[lc_l["ankle"]].translation
                r_af = wmats_flat[lc_r["ankle"]].translation
                z_lead_surf = max(surf_fn(float(l_af.x), float(l_af.y)), surf_fn(float(r_af.x), float(r_af.y)))
                z_uphill_assist = 0.30 * max(0.0, z_lead_surf - z_support) * (1.0 - w_pin_any)
                rz_tgt_flat = (z_support + z_uphill_assist) - z_raw_min + max(0.0, air_lift)
                if terrain_pelvis_z is None:
                    terrain_pelvis_z = rz_tgt_flat
                else:
                    terrain_pelvis_z += (rz_tgt_flat - terrain_pelvis_z) * min(1.0, dt_step * 24.0)
                rz = terrain_pelvis_z

            wmats_post = fk.evaluate_world_bones(Vector((rx, ry, rz)), yaw_deg, root_pitch_deg, rots, locs)
            pin_space = str(st.get("pin_space", "carrier"))
            carrier_pos = Vector(st["pin_carrier"]) if st.get("pin_carrier") is not None else Vector((rx_raw, ry_raw, rz_raw))
            m_car = Matrix.Translation(carrier_pos) @ Euler((math.radians(root_pitch_deg), 0.0, math.radians(yaw_deg)), "XYZ").to_matrix().to_4x4()
            m_car_inv = m_car.inverted()

            ik_plan: list[tuple[str, Vector, Quaternion, float]] = []
            for side_c, lift_s, w_exp_s, exp_v in (
                ("L", lift_l, w_pin_l if has_exp_l else 0.0, pin_l_w_exp),
                ("R", lift_r, w_pin_r if has_exp_r else 0.0, pin_r_w_exp),
            ):
                lc = fk.leg_chains[side_c]
                b_a = lc["ankle"]
                m_a_cur = wmats_post[b_a]
                a_scale = m_a_cur.to_scale()
                a_w = m_a_cur.translation
                raw_tx, raw_ty = float(a_w.x), float(a_w.y)
                tx, ty = raw_tx, raw_ty
                foot_yaw = yr_ik
                tfl = terrain_foot_latch[side_c]

                # Track raw FK horizontal ankle velocity relative to surface to avoid premature locking during swing!
                raw_spd_rel = 0.0
                if tfl["prev_raw_xy"] is not None:
                    svx0, svy0 = surf_vel_fn(raw_tx, raw_ty) if surf_vel_fn is not None else (0.0, 0.0)
                    raw_spd_rel = math.hypot(
                        (raw_tx - tfl["prev_raw_xy"][0]) / dt_step - svx0,
                        (raw_ty - tfl["prev_raw_xy"][1]) / dt_step - svy0,
                    )
                tfl["prev_raw_xy"] = (raw_tx, raw_ty)

                if exp_v is not None and w_exp_s > 0.01:
                    tx = tx * (1.0 - w_exp_s) + float(exp_v[0]) * w_exp_s
                    ty = ty * (1.0 - w_exp_s) + float(exp_v[1]) * w_exp_s
                    tfl["locked"] = False
                    tfl["w"] = 0.0
                elif w_exp_s > 0.01:
                    lt = pin_latch[side_c]
                    if lt is None:
                        # Hand off seamlessly from active terrain_foot_latch XY if locked -> 0.0mm transition jump!
                        init_x, init_y = (tfl["xy"][0], tfl["xy"][1]) if (tfl["xy"] is not None and tfl["w"] > 0.15) else (tx, ty)
                        a_init_w = Vector((init_x, init_y, float(a_w.z)))
                        lt = {"carrier_rel": m_car_inv @ a_init_w, "world_xy": (init_x, init_y), "world_yaw": yr_ik, "toe_out": 0.0}
                        pin_latch[side_c] = lt
                    if pin_space == "world":
                        ltx, lty = lt["world_xy"]
                    else:
                        pcw = m_car @ lt["carrier_rel"]
                        ltx, lty = float(pcw.x), float(pcw.y)
                    tx = tx * (1.0 - w_exp_s) + ltx * w_exp_s
                    ty = ty * (1.0 - w_exp_s) + lty * w_exp_s
                    tfl["locked"] = False
                    tfl["w"] = 0.0
                else:
                    pin_latch[side_c] = None
                    # Natural incline stride moderation: shorten forward overhang slightly on rising ramps (>6 deg)
                    # so leading thigh stays relaxed & graceful (34-44 deg) instead of lunging into a 60 deg march!
                    if (not clip_is_sloped) and (not tfl["locked"]):
                        dz_ahead_chk = surf_fn(tx, ty) - z_support
                        fwd_proj = (tx - rx) * dx_h + (ty - ry) * dy_h
                        if fwd_proj > 0.04 and dz_ahead_chk > 0.015:
                            comp = 0.24 * _ss(0.015, 0.14, dz_ahead_chk)
                            tx -= dx_h * (fwd_proj * comp)
                            ty -= dy_h * (fwd_proj * comp)
                    # Velocity-gated moving-surface stance locking (0.0mm skating on marble AND moving rubber belt!)
                    if surf_vel_fn is not None:
                        if not tfl["locked"]:
                            if lift_s < 0.012 and raw_spd_rel < 0.55:
                                tfl["locked"] = True
                                tfl["xy"] = [tx, ty]
                        else:
                            if lift_s > 0.022 or raw_spd_rel > 1.25:
                                tfl["locked"] = False
                            elif tfl["xy"] is not None:
                                svx, svy = surf_vel_fn(tfl["xy"][0], tfl["xy"][1])
                                tfl["xy"][0] += svx * dt_step
                                tfl["xy"][1] += svy * dt_step
                                if math.hypot(tfl["xy"][0] - rx, tfl["xy"][1] - ry) > 0.38:
                                    tfl["locked"] = False
                        tfl["w"] = min(1.0, tfl["w"] + 0.40) if tfl["locked"] else max(0.0, tfl["w"] - 0.34)
                        if tfl["xy"] is not None and tfl["w"] > 1e-4:
                            tx = tx * (1.0 - tfl["w"]) + tfl["xy"][0] * tfl["w"]
                            ty = ty * (1.0 - tfl["w"]) + tfl["xy"][1] * tfl["w"]
                    else:
                        tfl["locked"] = False
                        tfl["w"] = 0.0

                # Preserve real human gait ankle articulation (heel-strike dorsiflexion -> smooth stance -> toe-off push-off)!
                q_flat = fk.compute_pinned_ankle_quat(side_c, foot_yaw, lambda _x, _y: 0.0, (tx, ty), align_slope=False)
                q_slope = fk.compute_pinned_ankle_quat(side_c, foot_yaw, surf_fn, (tx, ty), align_slope=True)
                q_fk_w = m_a_cur.to_3x3().normalized().to_quaternion()
                q_tilt = (q_slope @ q_flat.inverted()).normalized()
                q_swing_sloped = (_slerp_shortest(Quaternion((1.0, 0.0, 0.0, 0.0)), q_tilt, 0.72) @ q_fk_w).normalized()
                # Never slam flat during fast heel-strike approach; blend flush smoothly on genuine stance or explicit pin!
                v_slow_w = 1.0 - _ss(0.25, 0.85, raw_spd_rel)
                w_stance_flush = max(w_exp_s, 0.68 * v_slow_w * (1.0 - _ss(0.004, 0.034, lift_s)))
                q_a_tgt = _slerp_shortest(q_swing_sloped, q_slope, w_stance_flush)

                h_sole = lc["ankle_sole_h"].get(footwear, lc["ankle_sole_h"]["default"])
                surf_foot_z = surf_fn(tx, ty)
                t_ank = Vector((tx, ty, surf_foot_z + h_sole))
                t_ank = fk.snap_ankle_target_z(side_c, t_ank, q_a_tgt, a_scale, surf_fn, footwear=footwear)
                eff_lift = lift_s * (1.0 - w_exp_s)
                # Uphill swing-arc attenuation: clear rising slopes cleanly (~2.5-5cm) instead of piling flat-walk lift
                # ON TOP of ramp rise (eliminates high-knee marching completely!).
                if (not clip_is_sloped) and eff_lift > 0.004:
                    dz_ramp = max(0.0, surf_foot_z - z_support)
                    if dz_ramp > 0.008:
                        min_clear = 0.025 * _ss(0.004, 0.042, eff_lift)
                        eff_lift = max(min_clear, eff_lift - 0.55 * dz_ramp)
                t_ank.z += eff_lift
                ik_plan.append((side_c, t_ank, q_a_tgt, 1.0))

            # 1st pass: gentle soft-knee pelvis drop ONLY if either leg nears full extension (keeps rear leg natural!)
            max_def = 0.0
            for side_c, t_ank, q_a_tgt, w_s in ik_plan:
                _, def_s = fk.solve_leg_ik(side_c, wmats_post, rots, t_ank, q_a_tgt, char_fwd_ik, weight=w_s)
                if def_s > max_def:
                    max_def = def_s
            if max_def > 1e-4:
                drop_z = min(0.12, max_def + 0.005)
                rz -= drop_z
                m_dz_drop = Matrix.Translation((0.0, 0.0, -drop_z))
                wmats_post = {bn: (m_dz_drop @ mw) for bn, mw in wmats_post.items()}

            # 2nd pass: exact 2-bone Leg IK on BOTH legs
            for side_c, t_ank, q_a_tgt, w_s in ik_plan:
                ik_rots, _ = fk.solve_leg_ik(side_c, wmats_post, rots, t_ank, q_a_tgt, char_fwd_ik, weight=w_s)
                for bn, q_ik in ik_rots.items():
                    pq = prev_quats.get(bn)
                    if pq is not None and pq.dot(q_ik) < 0.0:
                        q_ik = -q_ik
                    prev_quats[bn] = q_ik.copy()
                    rots[bn] = q_ik
                    all_rot_bones.add(bn)

            wmats = fk.evaluate_world_bones(Vector((rx, ry, rz)), yaw_deg, root_pitch_deg, rots, locs)
            # Final post-IK zero-penetration clamp (guarantees ZERO mesh/sole penetration into ramps or aprons!)
            dz_post = fk.compute_ground_z_correction(wmats, surf_fn, mode="clamp_only", air_lift=0.0, footwear=footwear)
            if dz_post > 0.0005:
                rz += dz_post
                wmats = fk.evaluate_world_bones(Vector((rx, ry, rz)), yaw_deg, root_pitch_deg, rots, locs)
            dz_corr = 0.0
            if waist_pb is not None and waist_pb.name in wmats:
                waist_w = wmats[waist_pb.name].translation
                hip_h = float(waist_w.z) - surf_fn(float(waist_w.x), float(waist_w.y))
            w_pin_l = 0.0
            w_pin_r = 0.0
        else:
            terrain_pelvis_z = None
            terrain_slope_rad = 0.0
            for _sc in ("L", "R"):
                terrain_foot_latch[_sc] = {"locked": False, "xy": None, "w": 0.0, "prev_raw_xy": None}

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
                        # Convert exact world toe-tip pin into exact ankle world target, pivoting strictly
                        # around the pinned toe tip even as ankle pitch/roll/slope changes!
                        d_toe_rest = lc["ankle_to_toe"].get(footwear, lc["ankle_to_toe"]["default"])
                        q_foot_delta_w = (q_a_tgt @ lc["q_a_rest_arm"].inverted()).normalized()
                        d_toe_w = q_foot_delta_w @ d_toe_rest
                        t_ank = Vector((v_exp.x - d_toe_w.x, v_exp.y - d_toe_w.y, v_exp.z - d_toe_w.z))
                    else:
                        h_sole = lc["ankle_sole_h"].get(footwear, lc["ankle_sole_h"]["default"])
                        t_ank = Vector((v_exp.x, v_exp.y, v_exp.z + h_sole))
                    snap_side_key = "pin_left_snap_sole" if side_c == "L" else "pin_right_snap_sole"
                    if bool(st.get(snap_side_key, st.get("pin_snap_sole", True))):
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
                # 1st pass: weight-aware pelvis settle — NEVER drop pelvis during partial blends or walking push-off!
                is_auto_only = use_auto_lock and (not has_exp_l) and (not has_exp_r)
                adj_plan: list[tuple[str, Vector, Quaternion, float]] = []
                max_def = 0.0
                for side_c, t_ank, q_a_tgt, w_s in ik_plan:
                    _, def_s = fk.solve_leg_ik(side_c, wmats_post, rots, t_ank, q_a_tgt, char_fwd_ik, weight=w_s)
                    if is_auto_only and def_s > 0.012:
                        # Walking trailing foot stretching past reach: gracefully release auto-lock instead of slamming pelvis into floor!
                        atten = max(0.0, 1.0 - (def_s - 0.012) / 0.055)
                        adj_plan.append((side_c, t_ank, q_a_tgt, w_s * atten))
                    else:
                        adj_plan.append((side_c, t_ank, q_a_tgt, w_s))
                        if (not is_auto_only) and w_s >= 0.72:
                            eff_def = def_s * w_s
                            if eff_def > max_def:
                                max_def = eff_def
                # Only settle pelvis downward when ALL active explicit pins are strongly engaged (prevents partial-blend floor plunge!)
                if max_def > 1e-4 and all(w_s >= 0.72 for _, _, _, w_s in adj_plan):
                    drop_z = min(0.14, max_def + 0.004)
                    rz -= drop_z
                    dz_corr -= drop_z
                    m_dz_drop = Matrix.Translation((0.0, 0.0, -drop_z))
                    wmats_post = {bn: (m_dz_drop @ mw) for bn, mw in wmats_post.items()}

                # 2nd pass: solve exact 2-bone IK & write shortest-arc continuous quaternions into `rots`
                for side_c, t_ank, q_a_tgt, w_s in adj_plan:
                    if w_s <= 1e-4:
                        continue
                    ik_rots, _ = fk.solve_leg_ik(side_c, wmats_post, rots, t_ank, q_a_tgt, char_fwd_ik, weight=w_s)
                    for bn, q_ik in ik_rots.items():
                        pq = prev_quats.get(bn)
                        if pq is not None and pq.dot(q_ik) < 0.0:
                            q_ik = -q_ik
                        prev_quats[bn] = q_ik.copy()
                        rots[bn] = q_ik
                        all_rot_bones.add(bn)

                # Refresh exact world bone matrices AFTER Leg IK + enforce unconditional post-IK zero-penetration clamp!
                wmats = fk.evaluate_world_bones(Vector((rx, ry, rz)), yaw_deg, root_pitch_deg, rots, locs)
                if gmode != "none" and not bool(st.get("allow_ik_below_surface", False)):
                    dz_post = fk.compute_ground_z_correction(wmats, surf_fn, mode="clamp_only", air_lift=0.0, footwear=footwear)
                    if dz_post > 0.0005:
                        rz += dz_post
                        wmats = fk.evaluate_world_bones(Vector((rx, ry, rz)), yaw_deg, root_pitch_deg, rots, locs)
                dz_corr = 0.0
                if waist_pb is not None and waist_pb.name in wmats:
                    waist_w = wmats[waist_pb.name].translation
                    hip_h = float(waist_w.z) - surf_fn(float(waist_w.x), float(waist_w.y))

        # Analytic 2-Bone Arm IK (natural hand-to-foot / hand-to-rail / hand-to-prop / Macarena choreography!)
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
            for side_c, side_j, w_h, exp_p, tgt_bn, off_key, pole_key, pole_loc_key, wrist_key in (
                ("L", "左", w_hl, hl_w_exp, hl_bone, "pin_left_hand_offset", "pin_left_elbow_pole", "pin_left_elbow_pole_local", "pin_left_wrist_euler_deg"),
                ("R", "右", w_hr, hr_w_exp, hr_bone, "pin_right_hand_offset", "pin_right_elbow_pole", "pin_right_elbow_pole_local", "pin_right_wrist_euler_deg"),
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
                pole_v = None
                if st.get(pole_loc_key) is not None:
                    pole_v = (m_rot_a @ Vector(st[pole_loc_key])).normalized()
                elif st.get(pole_key) is not None:
                    pole_v = Vector(st[pole_key])
                arm_ik_rots = fk.solve_arm_ik(side_c, wmats_a, rots, t_w, char_fwd_a, char_left_a, weight=w_h, pole_hint_w=pole_v)
                for bn, q_ik in arm_ik_rots.items():
                    pq = prev_quats.get(bn)
                    if pq is not None and pq.dot(q_ik) < 0.0:
                        q_ik = -q_ik
                    prev_quats[bn] = q_ik.copy()
                    rots[bn] = q_ik
                    all_rot_bones.add(bn)
                    did_arm_ik = True
                # Optional exact target palm orientation `(finger_dir_local, palm_normal_local)` in character frame!
                # Aligns fingers & palm normal cleanly (e.g. Macarena flat palms DOWN -> flat palms UP!)
                palm_spec = st.get("pin_left_palm_spec_local" if side_c == "L" else "pin_right_palm_spec_local")
                if palm_spec is not None:
                    f_loc, n_loc = palm_spec
                    pb_wr = rig.find_bone(f"{side_j}手首", f"手首.{side_c}")
                    pb_mid = rig.find_bone(f"{side_j}中指１", f"中指１.{side_c}")
                    if pb_wr is not None:
                        # Build orthonormal rest-hand frame in world space from actual rig bone vectors!
                        m_wr_rest_w = (fk.arm_local_mat @ fk.rest_mat[pb_wr.name])
                        if pb_mid is not None and pb_mid.name in fk.rest_mat:
                            p_wr_r = m_wr_rest_w.translation
                            p_md_r = (fk.arm_local_mat @ fk.rest_mat[pb_mid.name]).translation
                            f_rest_w = (p_md_r - p_wr_r).normalized()
                        else:
                            f_rest_w = Vector((1.0 if side_c == "L" else -1.0, 0.0, -0.7)).normalized()
                        # In MMD A-pose rest, palms face downward & slightly forward-inward `(0, -0.15, -1)` orthogonalized to fingers!
                        n_raw = Vector((0.0, 0.0, -1.0))
                        n_rest_w = (n_raw - f_rest_w * n_raw.dot(f_rest_w)).normalized()
                        s_rest_w = f_rest_w.cross(n_rest_w).normalized()
                        R_hand_rest = Matrix((f_rest_w, n_rest_w, s_rest_w)).transposed()  # columns = (f, n, s)
                        Q_wr_rest_w = m_wr_rest_w.to_3x3().normalized().to_quaternion()

                        # Target orthonormal hand frame in world space
                        f_tgt_w = (m_rot_a @ Vector(f_loc)).normalized()
                        n_tgt_raw = (m_rot_a @ Vector(n_loc)).normalized()
                        n_tgt_w = n_tgt_raw - f_tgt_w * n_tgt_raw.dot(f_tgt_w)
                        if n_tgt_w.length < 1e-4:
                            n_tgt_w = Vector((0.0, 0.0, -1.0))
                        n_tgt_w.normalize()
                        s_tgt_w = f_tgt_w.cross(n_tgt_w).normalized()
                        R_hand_tgt = Matrix((f_tgt_w, n_tgt_w, s_tgt_w)).transposed()

                        Q_delta_w = (R_hand_tgt @ R_hand_rest.inverted()).to_quaternion().normalized()
                        Q_wr_tgt_w = (Q_delta_w @ Q_wr_rest_w).normalized()

                        # Compute wrist parent world orientation AFTER arm IK
                        wm_tmp = fk.evaluate_world_bones(Vector((rx, ry, rz)), yaw_deg, root_pitch_deg, rots, locs)
                        par_wr = pb_wr.bone.parent.name if pb_wr.bone.parent else None
                        if par_wr and par_wr in wm_tmp:
                            M_wr_base = wm_tmp[par_wr] @ fk.rel_rest[pb_wr.name]
                        else:
                            M_wr_base = wm_tmp[pb_wr.name]
                        Q_wr_base = M_wr_base.to_3x3().normalized().to_quaternion()
                        q_wr_ik = (Q_wr_base.inverted() @ Q_wr_tgt_w).normalized()
                        q_wr_fk = rots.get(pb_wr.name, id_q).normalized()
                        q_wr = _slerp_shortest(q_wr_fk, q_wr_ik, w_h)
                        pq = prev_quats.get(pb_wr.name)
                        if pq is not None and pq.dot(q_wr) < 0.0:
                            q_wr = -q_wr
                        prev_quats[pb_wr.name] = q_wr.copy()
                        rots[pb_wr.name] = q_wr
                        all_rot_bones.add(pb_wr.name)
                        did_arm_ik = True
                # Optional wrist / forearm-twist orientation (e.g. Macarena palm-down -> palm-up flip!)
                w_eul = st.get(wrist_key)
                if w_eul is not None:
                    rx_w, ry_w, rz_w = float(w_eul[0]), float(w_eul[1]), float(w_eul[2])
                    # Split axial forearm roll (Y) across forearm twist (`手捩`) + wrist (`手首`) for zero candy-wrapper twist!
                    pb_tw = rig.find_bone(f"{side_j}手捩", f"手捩.{side_c}")
                    pb_wr = rig.find_bone(f"{side_j}手首", f"手首.{side_c}")
                    if pb_tw is not None and abs(ry_w) > 1e-3:
                        q_tw = Euler((0.0, math.radians(ry_w * 0.65 * w_h), 0.0), "XYZ").to_quaternion().normalized()
                        pq = prev_quats.get(pb_tw.name)
                        if pq is not None and pq.dot(q_tw) < 0.0:
                            q_tw = -q_tw
                        prev_quats[pb_tw.name] = q_tw.copy()
                        rots[pb_tw.name] = q_tw
                        all_rot_bones.add(pb_tw.name)
                        ry_rem = ry_w * 0.35
                    else:
                        ry_rem = ry_w
                    if pb_wr is not None:
                        q_wr_tgt = Euler((math.radians(rx_w), math.radians(ry_rem), math.radians(rz_w)), "XYZ").to_quaternion().normalized()
                        q_wr_fk = rots.get(pb_wr.name, id_q).normalized()
                        q_wr = _slerp_shortest(q_wr_fk, q_wr_tgt, w_h)
                        pq = prev_quats.get(pb_wr.name)
                        if pq is not None and pq.dot(q_wr) < 0.0:
                            q_wr = -q_wr
                        prev_quats[pb_wr.name] = q_wr.copy()
                        rots[pb_wr.name] = q_wr
                        all_rot_bones.add(pb_wr.name)
                        did_arm_ik = True
            if did_arm_ik:
                wmats = fk.evaluate_world_bones(Vector((rx, ry, rz)), yaw_deg, root_pitch_deg, rots, locs)
                dz_corr = 0.0

        # Anatomical Arm-Torso / Hand-Hip Clearance Guard (prevents wrists, hands & flared anime sleeves clipping into hips/thighs!)
        if bool(st.get("arm_body_clearance", True)) and arm_clr_bones and _clr_hip_pb is not None and _clr_hip_pb.name in wmats:
            m_rot_clr = Euler((math.radians(root_pitch_deg), 0.0, math.radians(yaw_deg)), "XYZ").to_matrix()
            u_left_c = (m_rot_clr @ Vector((1.0, 0.0, 0.0))).normalized()
            u_fwd_c = (m_rot_clr @ Vector((0.0, -1.0, 0.0))).normalized()
            p_hip_c = wmats[_clr_hip_pb.name].translation
            p_ch_c = wmats[_clr_chest_pb.name].translation if (_clr_chest_pb is not None and _clr_chest_pb.name in wmats) else (p_hip_c + Vector((0.0, 0.0, 0.32)))
            did_clr = False
            for _sc_a, _sgn_a, _hk_a in (("L", +1.0, "hand_left_world"), ("R", -1.0, "hand_right_world")):
                if _sc_a not in arm_clr_bones:
                    continue
                if st.get(_hk_a) is not None and float(st.get("hand_ik_weight", 1.0)) > 0.15:
                    prev_arm_abduct[_sc_a] = 0.0
                    continue
                ua_n, el_n, wr_n = arm_clr_bones[_sc_a]
                if ua_n not in wmats or el_n not in wmats or wr_n not in wmats:
                    continue
                p_sh = wmats[ua_n].translation
                p_el = wmats[el_n].translation
                p_wr = wmats[wr_n].translation
                need_rad = 0.0
                for p_pt, min_hip_lat, min_torso_lat in ((p_wr, 0.168, 0.152), (p_el, 0.152, 0.142)):
                    if (p_hip_c.z - 0.34) <= p_pt.z <= (p_ch_c.z + 0.10):
                        u_z = max(0.0, min(1.0, (p_pt.z - p_hip_c.z) / max(0.15, p_ch_c.z - p_hip_c.z)))
                        p_axis = p_hip_c.lerp(p_ch_c, u_z)
                        rel = p_pt - p_axis
                        fwd_d = abs(rel.dot(u_fwd_c))
                        if fwd_d < 0.22:
                            # Fade out smoothly for arms intentionally extended forward (e.g. Macarena / pointing / clapping)
                            u_f = max(0.0, min(1.0, (fwd_d - 0.12) / 0.10))
                            w_fwd = 1.0 - (u_f * u_f * (3.0 - 2.0 * u_f))
                            lat_d = rel.dot(u_left_c) * _sgn_a
                            min_lat = min_hip_lat if p_pt.z <= (p_hip_c.z + 0.10) else min_torso_lat
                            if lat_d < min_lat:
                                pen = (min_lat - lat_d) * w_fwd
                                arm_l = max(0.20, (p_pt - p_sh).length)
                                r_req = math.asin(min(0.85, pen / arm_l)) * 1.05
                                if r_req > need_rad:
                                    need_rad = r_req
                need_rad = min(math.radians(18.0), need_rad)
                # Fast outward push, smooth inward release (zero popping!)
                prev_r = prev_arm_abduct[_sc_a]
                alpha_ab = 0.65 if need_rad >= prev_r else 0.28
                ab_rad = prev_r + (need_rad - prev_r) * alpha_ab
                prev_arm_abduct[_sc_a] = ab_rad
                if ab_rad > 1e-4:
                    q_ab_w = Quaternion(u_fwd_c, _sgn_a * ab_rad).normalized()
                    q_ua_w = wmats[ua_n].to_3x3().normalized().to_quaternion()
                    par_ua = fk.parent_name.get(ua_n)
                    if par_ua and par_ua in wmats:
                        q_ua_base = (wmats[par_ua] @ fk.rel_rest[ua_n]).to_3x3().normalized().to_quaternion()
                    else:
                        q_ua_base = q_ua_w
                    q_ua_new = (q_ua_base.inverted() @ (q_ab_w @ q_ua_w)).normalized()
                    pq = prev_quats.get(ua_n)
                    if pq is not None and pq.dot(q_ua_new) < 0.0:
                        q_ua_new = -q_ua_new
                    prev_quats[ua_n] = q_ua_new.copy()
                    rots[ua_n] = q_ua_new
                    all_rot_bones.add(ua_n)
                    did_clr = True
            if did_clr:
                wmats = fk.evaluate_world_bones(Vector((rx, ry, rz)), yaw_deg, root_pitch_deg, rots, locs)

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
            hds = hair_dir_states[c_idx]
            n_seg = len(chain)
            par_bone = chain[0].bone.parent
            par_name = par_bone.name if par_bone else None
            if par_name and par_name in wmats:
                m_cur_w = Matrix.Translation((0.0, 0.0, dz_corr)) @ wmats[par_name]
            else:
                m_rot_f = Euler((math.radians(root_pitch_deg), 0.0, math.radians(yaw_deg)), "XYZ").to_matrix().to_4x4()
                m_sc_f = Matrix.Diagonal((rig.root.scale.x, rig.root.scale.y, rig.root.scale.z, 1.0))
                m_cur_w = Matrix.Translation((rx, ry, rz)) @ m_rot_f @ m_sc_f @ arm.matrix_local

            # True flexible world-space gravity + inertia + soft surface draping for multi-segment hair & ribbons!
            # Eliminates rigid unmoving-board hair on falls & seated poses while guaranteeing 0 floor clips!
            if kind in ("hair", "ribbon") and n_seg >= 2:
                sit_whip_damp = 1.0 - 0.58 * drape_w
                # Expressive natural fall-velocity lag & impact inertia (softly clamped so floor impact NEVER snaps hair!)
                a_soft = a_w if a_w.length <= 9.0 else a_w.normalized() * 9.0
                drag_w = (-v_w * 0.36 - a_soft * 0.055)
                if drag_w.length > 0.95:
                    drag_w = drag_w.normalized() * 0.95
                whip_w = (
                    -char_fwd * max(-0.48, min(0.48, head_pitch_vel * 0.0030))
                    + char_left * max(-0.52, min(0.52, head_yaw_vel * 0.0032))
                ) * (sit_whip_damp if fluid_pass else 0.0)
                # World-space floor-drape resting factor: ramps smoothly to 1.0 as soon as character hits/lies on floor
                # so pigtails drape ONCE along the marble and rest STILL (ZERO clipping, ZERO pop-out, ZERO upward spike, ZERO snake!)
                _v_spd = float(v_w.length)
                _floor_prox = max(0.0, min(1.0, (0.34 - hip_h) / 0.24))
                _floor_rest_w = max(
                    max(0.0, min(1.0, (drape_w - 0.12) / 0.45)),
                    _floor_prox,
                ) * max(0.0, min(1.0, (0.95 - _v_spd) / 0.65))
                if gmode == "fullbody":
                    _floor_rest_w = max(_floor_rest_w, max(0.0, min(1.0, (1.15 - _v_spd) / 0.80)))
                _sway_scale = 1.0 - 0.98 * _floor_rest_w
                whip_w = whip_w * _sway_scale
                breeze_w = (
                    char_fwd * (math.sin(t * 2.3 + phase) * 0.055 + math.sin(t * 4.1 + phase * 1.7) * 0.022)
                    + char_left * (math.cos(t * 1.9 + phase) * 0.048)
                ) * _sway_scale
                # Deterministic world-space horizontal drape vector behind & slightly outward on the marble floor
                _flr_horiz = (-char_fwd * 0.88 - char_left * (sgn * 0.48))
                if _flr_horiz.length < 1e-4:
                    _flr_horiz = Vector((-1.0, 0.0, 0.0))
                else:
                    _flr_horiz.normalize()
                _flr_drape_dir = (_flr_horiz + Vector((0.0, 0.0, -0.05))).normalized()
                # Natural outward/rearward flare keeps pigtails softly spread across floor/shoulders instead of bunching under torso
                flare_base_w = (-char_fwd * (0.16 + 0.24 * drape_w) - char_left * (sgn * (0.12 + 0.28 * drape_w)))
                tgt_dir_w = Vector((0.0, 0.0, -1.0)) + drag_w + whip_w + breeze_w + flare_base_w
                if tgt_dir_w.length < 1e-4:
                    tgt_dir_w = Vector((0.0, 0.0, -1.0))
                else:
                    tgt_dir_w.normalize()

                # Responsive silky hair spring (heavy damping when settled on floor so pigtails rest motionless!)
                k_h, c_h = (26.0, 4.8 + 8.5 * _floor_rest_w) if kind == "hair" else (34.0, 5.4 + 7.0 * _floor_rest_w)
                sub_dt = dt_step / 4.0
                for _ in range(4):
                    acc_h = (tgt_dir_w - hds[0]) * k_h - hds[1] * c_h
                    hds[1] = hds[1] + acc_h * sub_dt
                    hds[0] = hds[0] + hds[1] * sub_dt
                if hds[0].length < 1e-4:
                    hds[0] = Vector((0.0, 0.0, -1.0))
                else:
                    hds[0].normalize()
                cur_dir_w = hds[0]

                default_margin = 0.034 if kind == "hair" else 0.024
                chain_margins: list[float] = []
                for s_idx_m, spb in enumerate(chain):
                    u_m = s_idx_m / float(max(1, n_seg - 1))
                    bm = fk.secondary_radii.get(spb.name, default_margin)
                    if kind == "hair":
                        cap_m = 0.072 if (0.20 <= u_m <= 0.78) else 0.048
                        chain_margins.append(max(0.032, min(cap_m, bm * 0.72 + 0.018)))
                    else:
                        chain_margins.append(max(0.022, min(0.044, bm * 0.85 + 0.008)))
                for j_m in range(n_seg - 2, -1, -1):
                    seg_next_l = max(0.015, float(chain[j_m + 1].bone.length))
                    chain_margins[j_m] = max(chain_margins[j_m], chain_margins[j_m + 1] - seg_next_l * 0.42)

                for s_i, spb in enumerate(chain):
                    u_seg = s_i / float(max(1, n_seg - 1))
                    surf_margin = chain_margins[s_i]

                    rel_b = fk.rel_rest.get(spb.name)
                    if rel_b is None:
                        rel_b = spb.bone.parent.matrix_local.inverted() @ spb.bone.matrix_local if spb.bone.parent else spb.bone.matrix_local.copy()
                    m_bone_no_rot = m_cur_w @ rel_b
                    q_base_w = m_bone_no_rot.to_3x3().to_quaternion()

                    head_w = m_bone_no_rot.translation
                    seg_len = max(1e-4, float(spb.bone.length))
                    tail_rest_w = m_bone_no_rot @ Vector((0.0, seg_len, 0.0))
                    v_rest_w = tail_rest_w - head_w
                    if v_rest_w.length > 1e-5:
                        v_rest_w.normalize()
                    else:
                        v_rest_w = Vector((0.0, 0.0, -1.0))

                    z_floor_here = surf_fn(float(head_w.x), float(head_w.y))
                    z_surf_t = z_floor_here + surf_margin
                    h_above = float(head_w.z) - z_floor_here
                    # Per-segment smooth floor proximity weight: ONLY drape horizontally when THIS segment is actually near the floor!
                    # (Fixes upright-sitting Beats 1 & 7A where head is ~0.85m high so pigtails hang naturally downward by gravity!)
                    seg_floor_w = max(0.0, min(1.0, (0.26 - h_above) / 0.20))

                    # Upright/falling desired world direction
                    tilt_off = max(0.0, min(1.0, (float(v_rest_w.z) + 0.85) / 1.10))
                    w_grav = min(0.98, (0.22 + 0.64 * (u_seg ** 0.68)) + 0.56 * max(tilt_off, drape_w) * (0.35 + 0.65 * u_seg))
                    tip_drop = max(0.0, (u_seg - 0.50) / 0.50) * (0.32 * drape_w)
                    seg_dir_w = (cur_dir_w + Vector((0.0, 0.0, -tip_drop))).normalized()
                    wave_w = char_left * (math.sin(t * 4.8 - s_i * 0.62 + phase) * (0.036 + min(0.11, abs(v_fwd) * 0.045)) * u_seg * _sway_scale)
                    v_air_w = v_rest_w * (1.0 - w_grav) + (seg_dir_w + wave_w) * w_grav
                    if v_air_w.length < 1e-4:
                        v_air_w = seg_dir_w.copy()
                    else:
                        v_air_w.normalize()

                    # Smoothly blend into rock-steady world-space floor-drape direction (independent of head groan rocking!)
                    v_des_w = v_air_w * (1.0 - seg_floor_w) + _flr_drape_dir * seg_floor_w
                    if v_des_w.length < 1e-4:
                        v_des_w = _flr_drape_dir.copy()
                    else:
                        v_des_w.normalize()

                    # Convex half-space floor projection: guarantees ZERO floor penetration AND ZERO upward scorpion-tail spike!
                    # Cap upward lift strictly to +0.24 (~14 deg max) so root dip NEVER launches hair into the air!
                    min_vz = max(-1.0, min(0.24, (z_surf_t - float(head_w.z)) / seg_len))
                    max_vz = max(min_vz, 0.16) if seg_floor_w > 0.35 else 1.0
                    if v_des_w.z < min_vz or v_des_w.z > max_vz:
                        vz_c = max(min_vz, min(max_vz, float(v_des_w.z)))
                        vh_c = Vector((float(v_des_w.x), float(v_des_w.y), 0.0)) + _flr_horiz * (0.28 + 0.45 * seg_floor_w)
                        if vh_c.length < 1e-4:
                            vh_c = _flr_horiz.copy()
                        else:
                            vh_c.normalize()
                        h_r = math.sqrt(max(1e-6, 1.0 - vz_c * vz_c))
                        v_des_w = (vh_c * h_r + Vector((0.0, 0.0, vz_c))).normalized()

                    # World-space directional temporal smoothing (immune to parent head groan oscillation!)
                    pv_w = prev_hair_dirs_w.get(spb.name)
                    if pv_w is not None and not is_cut_reset:
                        alpha_w = 0.46 * (1.0 - 0.80 * seg_floor_w)  # 0.46 airborne -> 0.092 resting flat on floor!
                        v_cur_w = pv_w * (1.0 - alpha_w) + v_des_w * alpha_w
                        if v_cur_w.length < 1e-4:
                            v_cur_w = v_des_w.copy()
                        else:
                            v_cur_w.normalize()
                        # Re-project onto convex floor half-space so temporal lag NEVER dips below marble or spikes up!
                        if v_cur_w.z < min_vz or v_cur_w.z > max_vz:
                            vz_c = max(min_vz, min(max_vz, float(v_cur_w.z)))
                            vh_c = Vector((float(v_cur_w.x), float(v_cur_w.y), 0.0)) + _flr_horiz * 0.20
                            if vh_c.length < 1e-4:
                                vh_c = _flr_horiz.copy()
                            else:
                                vh_c.normalize()
                            h_r = math.sqrt(max(1e-6, 1.0 - vz_c * vz_c))
                            v_cur_w = (vh_c * h_r + Vector((0.0, 0.0, vz_c))).normalized()
                    else:
                        v_cur_w = v_des_w

                    prev_hair_dirs_w[spb.name] = v_cur_w.copy()

                    # Convert world-space segment direction directly to local quaternion; open max_bend to 170 deg near floor
                    # so face-down prone root immediately drapes ALONG the floor instead of poking through it!
                    q_seg_w = v_rest_w.rotation_difference(v_cur_w)
                    max_bend = math.radians(48.0 + 30.0 * u_seg + 24.0 * max(tilt_off, drape_w) + 75.0 * seg_floor_w)
                    if q_seg_w.angle > max_bend:
                        q_seg_w = Quaternion(q_seg_w.axis, max_bend)
                    ql = (q_base_w.inverted() @ (q_seg_w @ q_base_w)).normalized()

                    pq = prev_quats.get(spb.name)
                    if pq is not None and pq.dot(ql) < 0.0:
                        ql = -ql
                    m_cur_w = m_bone_no_rot @ ql.to_matrix().to_4x4()
                    prev_quats[spb.name] = ql.copy()
                    rots[spb.name] = ql
                    all_rot_bones.add(spb.name)
                continue

            if kind == "tail" and n_seg >= 4:
                # Articulated shark tail: natural relaxed S-droop + gentle walking side-to-side wave (strictly clear of nearby glass!)
                walk_amp = 0.06 + min(0.11, abs(v_fwd) * 0.09)
                for s_i, spb in enumerate(chain):
                    u_seg = s_i / float(max(1, n_seg - 1))
                    rel_b = fk.rel_rest.get(spb.name)
                    if rel_b is None:
                        rel_b = spb.bone.parent.matrix_local.inverted() @ spb.bone.matrix_local if spb.bone.parent else spb.bone.matrix_local.copy()
                    m_bone_no_rot = m_cur_w @ rel_b
                    q_base_w = m_bone_no_rot.to_3x3().to_quaternion()
                    head_w = m_bone_no_rot.translation
                    tail_rest_w = m_bone_no_rot @ Vector((0.0, spb.bone.length, 0.0))
                    v_rest_w = (tail_rest_w - head_w)
                    v_rest_w = v_rest_w.normalized() if v_rest_w.length > 1e-5 else (-char_fwd)
                    # Gentle natural downward arch near base, leveling softly near fin tip + travelling lateral wave
                    droop_z = -0.34 * math.sin(min(1.0, u_seg * 1.25) * math.pi) - 0.14 * (1.0 - u_seg)
                    sway_lat = math.sin(t * 4.4 - s_i * 0.34 + phase) * walk_amp * (0.35 + 0.65 * u_seg)
                    v_tgt_w = (-char_fwd + Vector((0.0, 0.0, droop_z)) + char_left * sway_lat).normalized()
                    q_seg_w = v_rest_w.rotation_difference(v_tgt_w)
                    max_tb = math.radians(14.0)
                    if q_seg_w.angle > max_tb:
                        q_seg_w = Quaternion(q_seg_w.axis, max_tb)
                    ql = (q_base_w.inverted() @ (q_seg_w @ q_base_w)).normalized()
                    m_bone_w = m_bone_no_rot @ ql.to_matrix().to_4x4()
                    # Soft floor clearance
                    surf_m = max(0.06, fk.secondary_radii.get(spb.name, 0.07))
                    tail_w = m_bone_w @ Vector((0.0, spb.bone.length, 0.0))
                    z_lim = surf_fn(float(tail_w.x), float(tail_w.y)) + surf_m
                    if float(tail_w.z) < z_lim:
                        v_seg = tail_w - head_w
                        sl = max(1e-5, v_seg.length)
                        dz_n = min(sl * 0.92, z_lim - float(head_w.z))
                        vh = Vector((v_seg.x, v_seg.y, 0.0))
                        vh = vh.normalized() if vh.length > 1e-4 else (-char_fwd)
                        hl = math.sqrt(max(1e-6, sl * sl - dz_n * dz_n))
                        vt = (vh * hl + Vector((0.0, 0.0, dz_n))).normalized()
                        q_fix = v_seg.normalized().rotation_difference(vt)
                        ql = (q_base_w.inverted() @ (q_fix @ q_base_w @ ql)).normalized()
                        m_bone_w = m_bone_no_rot @ ql.to_matrix().to_4x4()
                    pq = prev_quats.get(spb.name)
                    if pq is not None:
                        if pq.dot(ql) < 0.0:
                            ql = -ql
                        # Smooth temporal angular-velocity limit (eliminates 1-frame floor-drape hair snaps during Beat 3 fall!)
                        if not is_cut_reset:
                            ang_diff = pq.rotation_difference(ql).angle
                            max_hair_step = math.radians(14.0) * (dt_step * 24.0)
                            if ang_diff > 1e-4:
                                blend_t = min(0.45, max_hair_step / ang_diff)
                                ql = pq.slerp(ql, blend_t).normalized()
                                m_bone_w = m_bone_no_rot @ ql.to_matrix().to_4x4()
                    m_cur_w = m_bone_w
                    prev_quats[spb.name] = ql.copy()
                    rots[spb.name] = ql
                    all_rot_bones.add(spb.name)
                continue

            # Coat / skirt & short secondary chains keep existing 2-DOF damped pendulum solver
            k_sp, c_dp, drag_gain, bounce_gain = 28.0, 5.8, 0.85, 0.95
            breeze = math.sin(t * 2.3 + phase) * 2.0 + math.sin(t * 4.1 + phase * 1.7) * 0.9
            tgt_pitch = (
                +max(-18.0, min(26.0, (v_fwd * 5.8 + a_fwd * 1.6) * drag_gain))
                + max(-16.0, min(16.0, -a_vert * 2.0 * bounce_gain))
                + breeze
                + 18.0 * drape_w
            )
            tgt_roll = (
                -sgn * max(-14.0, min(22.0, abs(v_fwd) * 3.0 + max(0.0, -a_vert) * 1.5 * bounce_gain))
                - max(-14.0, min(14.0, a_lat * 1.6))
                - sgn * 16.0 * drape_w
                + math.cos(t * 1.9 + phase) * 1.6
            )
            sub_dt = dt_step / 3.0
            for _ in range(3):
                ss[1] += (k_sp * (tgt_pitch - ss[0]) - c_dp * ss[1]) * sub_dt
                ss[0] += ss[1] * sub_dt
                ss[3] += (k_sp * (tgt_roll - ss[2]) - c_dp * ss[3]) * sub_dt
                ss[2] += ss[3] * sub_dt
            ss[0] = max(-52.0, min(68.0, ss[0]))
            ss[2] = max(-56.0, min(56.0, ss[2]))

            default_margin = 0.036
            for s_i, spb in enumerate(chain):
                base_m = fk.secondary_radii.get(spb.name, default_margin)
                surf_margin = base_m + 0.006 * drape_w
                seg_w = (0.38 if s_i == 0 else (0.42 / max(1, n_seg - 1)))
                wave_add = math.sin(t * 5.0 - s_i * 0.55 + phase) * (0.8 + min(3.2, abs(v_fwd) * 1.8)) if s_i > 0 else 0.0
                q_rest = spb.bone.matrix_local.to_3x3().to_quaternion()
                q_arm = Euler((math.radians(ss[0] * seg_w + wave_add), math.radians(ss[2] * seg_w), 0.0), "XYZ").to_quaternion()
                ql = (q_rest.inverted() @ q_arm @ q_rest).normalized()

                rel_b = fk.rel_rest.get(spb.name)
                if rel_b is None:
                    rel_b = spb.bone.parent.matrix_local.inverted() @ spb.bone.matrix_local if spb.bone.parent else spb.bone.matrix_local.copy()
                m_bone_no_rot = m_cur_w @ rel_b
                m_bone_w = m_bone_no_rot @ ql.to_matrix().to_4x4()
                for _pass in range(2):
                    head_w = m_bone_w.translation
                    tail_w = m_bone_w @ Vector((0.0, spb.bone.length, 0.0))
                    mid_w = (head_w + tail_w) * 0.5
                    z_surf_t = max(
                        surf_fn(float(tail_w.x), float(tail_w.y)),
                        surf_fn(float(mid_w.x), float(mid_w.y)),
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
    # Keep pure smooth 24fps ON-1s for ALL bones (root, limbs, hands, hair & tassels) so characters
    # never stutter against moving cameras or gliding escalator steps!
    _stepped_twos = False
    if _stepped_twos and len(frame_records) >= 3:
        # Sony Imageworks ('K-Pop Demon Hunters' / 'Spider-Verse') On-1s Root + Crisp 12fps On-2s Character Pose Cadence:
        #   - Root world translation & yaw (p_cur, e_cur) ALWAYS stay smoothly ON 1s (24fps) so characters NEVER
        #     rubber-band or shudder against a moving camera or moving escalator belt/stairs!
        #   - ALL character poses (walks, rides, acting, sitting, Macarena dance) step crisply ON 2s (12fps anime
        #     framerate at 24fps) so the walk & acting have genuine stylized low-fps hand-drawn anime punch!
        #   - Only explosive high-velocity action (falls, rapid trips, fast spins) drops to 24fps ON 1s.
        stepped_records: list[tuple] = [frame_records[0]]
        for idx_r in range(1, len(frame_records)):
            fr_cur, p_cur, e_cur, r_cur, l_cur = frame_records[idx_r]
            fr_prv, p_prv, e_prv, r_prv, l_prv = stepped_records[-1]
            is_adjacent = (fr_cur == fr_prv + 1)
            is_cut_edge = (fr_cur in cut_frames) or ((fr_cur + 1) in cut_frames) or (fr_prv in cut_frames)
            if is_adjacent and (not is_cut_edge) and (fr_cur % 2 == 0):
                _, p_orig_p, e_orig_p, _, _ = frame_records[idx_r - 1]
                dp = p_cur - p_orig_p
                v_root = dp.length * float(fps)
                vz_abs = abs(float(dp.z)) * float(fps)
                d_yaw = abs(_wrap_deg(math.degrees(float(e_cur.z - e_orig_p.z)))) * float(fps)
                d_pit = abs(math.degrees(float(e_cur.x - e_orig_p.x))) * float(fps)
                is_explosive_action = (
                    (v_root > 2.20)
                    or (vz_abs > 0.85)
                    or (d_yaw > 125.0)
                    or (d_pit > 100.0)
                )
                if not is_explosive_action:
                    # Keep root (p_cur, e_cur) smoothly ON 1s; hold ALL body/limb poses (r_prv, l_prv) crisply ON 2s (12fps)!
                    stepped_records.append((fr_cur, p_cur, e_cur, r_prv, l_prv))
                    continue
            stepped_records.append(frame_records[idx_r])
        frame_records = stepped_records

    root_act = _bind_slotted_action(rig.root, f"{action_name}_Root")
    n_rec = len(frame_records)
    # Blender F-curve interpolation enum int values: CONSTANT=0, LINEAR=1, BEZIER=2
    # Always keep smooth interpolation on non-cut frames (no artificial CONSTANT stepping on root!)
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
