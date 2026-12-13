"""Reusable Blender 4.5 LTS Automated Scene, Mesh-Contact, Coplanar-Flicker & Audio QA Auditor.

Built from hard-won Episode 1 & Episode 2 lessons so Episode 3+ catches clipping, floating,
Z-fighting flicker, and subtitle/duration regressions BEFORE committing hours to 1080p renders:

  1. `audit_coplanar_overlaps(...)`:
     Scans all visible meshes for flat coplanar face overlaps (<2.5mm gap with >3cm overlap)
     that trigger Eevee Next Z-fighting and SSRT shimmer.
  2. `audit_character_every_frame(...)`:
     Evaluates the real deformed Blender depsgraph mesh (`obj.evaluated_get(dg).to_mesh()`)
     across an entire frame range (NOT random stills!) separating hair/hat/ribbons, body/hands,
     and shoes/soles against any `surface_z_fn(x, y)` to catch hair clipping, hand sink, and
     floating pelvis/soles mathematically.
  3. `audit_timeline_and_captions(...)`:
     Verifies `< 180.0s` runtime cap, `0` em-dashes / en-dashes in `timeline.json` and
     `captions.srt`, and `0` suspicious Whisper word gaps.

CLI usage:
  # Fast audio/subtitle/duration QA gate (pure Python, no Blender required):
  python blender_studio/scene_audit.py --build-dir build/<slug>

  # Coplanar Z-fighting & flicker scan on any saved .blend file:
  tools\\blender\\blender.exe -b build/<slug>/<slug>.blend --python blender_studio/scene_audit.py -- --coplanar-axes Y
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable


def audit_timeline_and_captions(
    build_dir: str | Path,
    max_duration_sec: float = 180.0,
    max_opening_gap_sec: float = 1.2,
    max_word_gap_sec: float = 2.2,
) -> dict:
    """Validate duration (<180s), zero em/en-dashes, beat coverage, and Whisper alignment health."""
    bdir = Path(build_dir)
    tl_path = bdir / "timeline.json"
    srt_path = bdir / "captions.srt"

    report: dict = {
        "ok": True,
        "build_dir": str(bdir),
        "duration_sec": None,
        "beat_count": 0,
        "caption_count": 0,
        "em_dash_count": 0,
        "en_dash_count": 0,
        "max_mid_gap_sec": 0.0,
        "suspicious_gaps": [],
        "errors": [],
    }

    if not tl_path.exists():
        report["ok"] = False
        report["errors"].append(f"Missing timeline.json at {tl_path}")
        return report

    tl = json.loads(tl_path.read_text(encoding="utf-8"))
    dur = float(tl.get("duration") or tl.get("duration_sec") or 0.0)
    report["duration_sec"] = round(dur, 3)
    beats = tl.get("beats") or []
    report["beat_count"] = len(beats)
    captions = tl.get("captions") or []
    report["caption_count"] = len(captions)

    if dur <= 0.0:
        report["ok"] = False
        report["errors"].append("Invalid timeline duration <= 0s")
    elif dur >= max_duration_sec:
        report["ok"] = False
        report["errors"].append(f"Duration {dur:.3f}s exceeds cap {max_duration_sec:.1f}s")

    if not beats:
        report["ok"] = False
        report["errors"].append("timeline.json has 0 beats")

    # Em-dash / en-dash check across timeline captions AND captions.srt
    em_cnt = 0
    en_cnt = 0
    for c in captions:
        txt = str(c.get("text") or "")
        em_cnt += txt.count("\u2014")
        en_cnt += txt.count("\u2013")
    if srt_path.exists():
        srt_txt = srt_path.read_text(encoding="utf-8")
        em_cnt += srt_txt.count("\u2014")
        en_cnt += srt_txt.count("\u2013")
    else:
        report["errors"].append(f"Missing captions.srt at {srt_path}")
        report["ok"] = False

    report["em_dash_count"] = em_cnt
    report["en_dash_count"] = en_cnt
    if em_cnt > 0 or en_cnt > 0:
        report["ok"] = False
        report["errors"].append(f"Found forbidden dashes in subtitles: em={em_cnt}, en={en_cnt}")

    # Check Whisper word timeline for suspicious alignment gaps (e.g., initial_prompt skipping opening words)
    words = tl.get("words") or []
    if words:
        first_start = float(words[0].get("start", 0.0))
        if first_start > max_opening_gap_sec:
            report["suspicious_gaps"].append(
                {"where": "opening", "start": 0.0, "end": round(first_start, 3), "gap": round(first_start, 3)}
            )
        max_mid = 0.0
        for i in range(1, len(words)):
            prev_end = float(words[i - 1].get("end", 0.0))
            cur_start = float(words[i].get("start", 0.0))
            gap = cur_start - prev_end
            if gap > max_mid:
                max_mid = gap
            if gap > max_word_gap_sec:
                w_prev = words[i - 1].get("text") or words[i - 1].get("word") or ""
                w_cur = words[i].get("text") or words[i].get("word") or ""
                report["suspicious_gaps"].append(
                    {
                        "where": f"{w_prev} -> {w_cur}",
                        "start": round(prev_end, 3),
                        "end": round(cur_start, 3),
                        "gap": round(gap, 3),
                    }
                )
        report["max_mid_gap_sec"] = round(max_mid, 3)
        zero_dur = [
            {"idx": i, "text": w.get("text") or w.get("word") or "", "start": w.get("start"), "end": w.get("end")}
            for i, w in enumerate(words)
            if float(w.get("end", 0.0)) - float(w.get("start", 0.0)) < 0.035
        ]
        report["zero_duration_words"] = zero_dur
        if zero_dur:
            report["ok"] = False
            report["errors"].append(f"Found {len(zero_dur)} near-zero duration words (<35ms)")
        if report["suspicious_gaps"]:
            report["ok"] = False
            report["errors"].append(
                f"Found {len(report['suspicious_gaps'])} suspicious Whisper word gaps"
            )

    return report


def _is_under_root(obj, root_obj) -> bool:
    if root_obj is None:
        return True
    cur = obj
    while cur is not None:
        if cur == root_obj:
            return True
        cur = cur.parent
    return False


def audit_coplanar_overlaps(
    root_obj=None,
    *,
    axes: tuple[str, ...] = ("Y",),
    min_overlap_m: float = 0.03,
    plane_tol_m: float = 0.0025,
    exclude_substrings: tuple[str, ...] = ("Leaf", "Foliage", "Ink", "Outline"),
) -> dict:
    """Detect coplanar face overlaps across visible meshes that cause Eevee Next Z-fighting/flicker.

    Args:
        root_obj: Optional parent Empty/object to restrict the scan (None scans all visible meshes).
        axes: Axis planes to test ("Y" catches storefront/wall planes; ("X", "Y", "Z") scans all 3).
        min_overlap_m: Minimum 2D bounding-box overlap on the two orthogonal axes to flag.
        plane_tol_m: Maximum plane separation (meters) considered coplanar (default 2.5mm).
        exclude_substrings: Object name tokens to ignore (e.g., dense foliage leaves).
    """
    import bpy
    from mathutils import Vector

    bpy.context.view_layer.update()
    meshes = [
        o for o in bpy.data.objects
        if o.type == "MESH"
        and not o.hide_render
        and _is_under_root(o, root_obj)
        and not any(tok in o.name for tok in exclude_substrings)
    ]

    bboxes = []
    for o in meshes:
        mw = o.matrix_world
        cs = [mw @ Vector(c) for c in o.bound_box]
        xs = [c.x for c in cs]
        ys = [c.y for c in cs]
        zs = [c.z for c in cs]
        bboxes.append((o.name, min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)))

    hits: list[dict] = []
    ax_upper = tuple(a.upper() for a in axes)
    n = len(bboxes)
    for i in range(n):
        n1, x1a, x1b, y1a, y1b, z1a, z1b = bboxes[i]
        for j in range(i + 1, n):
            n2, x2a, x2b, y2a, y2b, z2a, z2b = bboxes[j]
            ox = min(x1b, x2b) - max(x1a, x2a)
            oy = min(y1b, y2b) - max(y1a, y2a)
            oz = min(z1b, z2b) - max(z1a, z2a)

            if "Y" in ax_upper and ox > min_overlap_m and oz > min_overlap_m:
                d_lo, d_hi = abs(y1a - y2a), abs(y1b - y2b)
                if d_lo < plane_tol_m or d_hi < plane_tol_m:
                    hits.append({
                        "axis": "Y", "obj_a": n1, "obj_b": n2,
                        "d_min_mm": round(min(d_lo, d_hi) * 1000.0, 2),
                        "overlap_m": (round(ox, 3), round(oz, 3)),
                    })
            if "X" in ax_upper and oy > min_overlap_m and oz > min_overlap_m:
                d_lo, d_hi = abs(x1a - x2a), abs(x1b - x2b)
                if d_lo < plane_tol_m or d_hi < plane_tol_m:
                    hits.append({
                        "axis": "X", "obj_a": n1, "obj_b": n2,
                        "d_min_mm": round(min(d_lo, d_hi) * 1000.0, 2),
                        "overlap_m": (round(oy, 3), round(oz, 3)),
                    })
            if "Z" in ax_upper and ox > min_overlap_m and oy > min_overlap_m:
                d_lo, d_hi = abs(z1a - z2a), abs(z1b - z2b)
                if d_lo < plane_tol_m or d_hi < plane_tol_m:
                    hits.append({
                        "axis": "Z", "obj_a": n1, "obj_b": n2,
                        "d_min_mm": round(min(d_lo, d_hi) * 1000.0, 2),
                        "overlap_m": (round(ox, 3), round(oy, 3)),
                    })

    return {
        "ok": len(hits) == 0,
        "audited_meshes": len(meshes),
        "axes": list(ax_upper),
        "overlap_count": len(hits),
        "hits": hits,
    }


def classify_character_material_slots(mesh_obj) -> tuple[set[int], set[int]]:
    """Classify HoYo / MMD material slots into (hair_hat_ribbon_slots, shoe_sock_slots)."""
    hair_slots: set[int] = set()
    shoe_slots: set[int] = set()
    for i, slot in enumerate(mesh_obj.material_slots):
        if not slot.material:
            continue
        mn = slot.material.name.lower()
        if any(k in mn for k in ("髪", "髮", "发", "毛", "hair", "hat", "帽", "饰", "ribbon", "帯", "带", "流苏")):
            hair_slots.add(i)
        elif any(k in mn for k in ("鞋", "袜", "襪", "shoe", "sock", "boot", "heel")):
            shoe_slots.add(i)
    return hair_slots, shoe_slots


def _eval_mesh_by_role(obj, hair_slots: set[int], shoe_slots: set[int]):
    import bpy

    dg = bpy.context.evaluated_depsgraph_get()
    eo = obj.evaluated_get(dg)
    me = eo.to_mesh()
    mw = eo.matrix_world
    n_v = len(me.vertices)
    v_role = [0] * n_v  # 0=body, 1=hair/hat/ribbon, 2=shoe/sock, 3=ink_outline
    ink_slot = (
        len(me.materials) - 1
        if (len(me.materials) > 0 and me.materials[-1] and "Ink" in me.materials[-1].name)
        else -1
    )
    for p in me.polygons:
        mi = p.material_index
        if mi == ink_slot:
            r = 3
        elif mi in hair_slots:
            r = 1
        elif mi in shoe_slots:
            r = 2
        else:
            r = 0
        for vi in p.vertices:
            if v_role[vi] == 0 or r in (1, 2):
                v_role[vi] = r

    # ZZZ/HSR fallback: when sneakers share the main `体` material slot, classify ankle/toe vertex groups as shoes!
    if not shoe_slots:
        foot_vg_idxs = {
            vg.index
            for vg in obj.vertex_groups
            if any(k in vg.name.lower() for k in ("足首", "つま先", "足先", "ankle", "foot", "toe"))
        }
        if foot_vg_idxs:
            for vi, v in enumerate(me.vertices):
                if v_role[vi] == 0 and any(g.group in foot_vg_idxs and g.weight >= 0.25 for g in v.groups):
                    v_role[vi] = 2

    body_pts, hair_pts, shoe_pts = [], [], []
    for vi, v in enumerate(me.vertices):
        r = v_role[vi]
        if r == 3:
            continue
        pw = mw @ v.co
        if r == 1:
            hair_pts.append(pw)
        elif r == 2:
            shoe_pts.append(pw)
        else:
            body_pts.append(pw)
    eo.to_mesh_clear()
    return body_pts, hair_pts, shoe_pts


def _eval_visible_mesh_pts(obj):
    import bpy

    dg = bpy.context.evaluated_depsgraph_get()
    eo = obj.evaluated_get(dg)
    me = eo.to_mesh()
    mw = eo.matrix_world
    ink_slot = (
        len(me.materials) - 1
        if (len(me.materials) > 0 and me.materials[-1] and "Ink" in me.materials[-1].name)
        else -1
    )
    skip = set()
    if ink_slot >= 0:
        for p in me.polygons:
            if p.material_index == ink_slot:
                skip.update(p.vertices)
    pts = [mw @ v.co for vi, v in enumerate(me.vertices) if vi not in skip]
    eo.to_mesh_clear()
    return pts


def _eval_bone_world_head(arm_obj, bone_names: tuple[str, ...]):
    import bpy

    dg = bpy.context.evaluated_depsgraph_get()
    ea = arm_obj.evaluated_get(dg)
    for bname in bone_names:
        pb = ea.pose.bones.get(bname)
        if pb is None:
            for b in ea.pose.bones:
                mmd = getattr(b, "mmd_bone", None)
                if mmd and mmd.name_j == bname:
                    pb = b
                    break
        if pb is not None:
            return ea.matrix_world @ pb.head
    return None


def audit_character_every_frame(
    scene,
    mesh_obj,
    arm_obj,
    frame_start: int,
    frame_end: int,
    surface_z_fn: Callable[[float, float], float],
    *,
    fps: int = 30,
    step: int = 2,
    extra_foot_objs: list | None = None,
    hair_clip_tol_m: float = -0.015,
    body_clip_tol_m: float = -0.015,
    foot_clip_tol_m: float = -0.010,
    foot_float_tol_m: float = 0.020,
    check_standing_float: bool = False,
    check_pelvis_float_after_sec: float | None = None,
    pelvis_float_tol_m: float = 0.030,
) -> dict:
    """Exhaustive evaluated-mesh vertex clipping & floating audit across a full frame range.

    Replaces fragile random-still checks with real per-vertex Blender depsgraph measurement so
    hair/ribbon/hat clipping, hand/sleeve floor sink, and floating feet/pelvis are caught
    quantitatively BEFORE running 1080p production renders.
    """
    hair_slots, shoe_slots = classify_character_material_slots(mesh_obj)
    extra_foot_objs = extra_foot_objs or []

    worst_hair = (99.0, 0, 0.0)
    worst_body = (99.0, 0, 0.0)
    worst_foot_pen = (99.0, 0, 0.0)
    worst_foot_float = (-99.0, 0, 0.0)
    worst_pelvis_float = (-99.0, 0, 0.0)

    hair_clip_frames: list[tuple[int, float, float]] = []
    body_clip_frames: list[tuple[int, float, float]] = []
    foot_clip_frames: list[tuple[int, float, float]] = []
    float_frames: list[tuple[int, float, str, float]] = []

    checked = 0
    for fr in range(int(frame_start), int(frame_end) + 1, max(1, int(step))):
        scene.frame_set(fr)
        if mesh_obj.hide_render:
            continue
        checked += 1
        t = (fr - 1) / float(fps)
        body_pts, hair_pts, shoe_pts = _eval_mesh_by_role(mesh_obj, hair_slots, shoe_slots)
        all_foot = list(shoe_pts)
        for fo in extra_foot_objs:
            if fo is not None and not fo.hide_render:
                all_foot.extend(_eval_visible_mesh_pts(fo))
        if not all_foot:
            all_foot = body_pts

        min_h = min((p.z - surface_z_fn(p.x, p.y) for p in hair_pts), default=99.0)
        min_b = min((p.z - surface_z_fn(p.x, p.y) for p in body_pts), default=99.0)
        min_f = min((p.z - surface_z_fn(p.x, p.y) for p in all_foot), default=99.0)

        if min_h < worst_hair[0]:
            worst_hair = (min_h, fr, t)
        if min_b < worst_body[0]:
            worst_body = (min_b, fr, t)
        if min_f < worst_foot_pen[0]:
            worst_foot_pen = (min_f, fr, t)
        if min_f > worst_foot_float[0]:
            worst_foot_float = (min_f, fr, t)

        if min_h < hair_clip_tol_m:
            hair_clip_frames.append((fr, round(t, 2), round(min_h * 100.0, 2)))
        if min_b < body_clip_tol_m:
            body_clip_frames.append((fr, round(t, 2), round(min_b * 100.0, 2)))
        if min_f < foot_clip_tol_m:
            foot_clip_frames.append((fr, round(t, 2), round(min_f * 100.0, 2)))
        if check_standing_float and min_f > foot_float_tol_m:
            float_frames.append((fr, round(t, 2), "FEET", round(min_f * 100.0, 2)))

        if check_pelvis_float_after_sec is not None and t >= check_pelvis_float_after_sec and arm_obj is not None:
            pelv = _eval_bone_world_head(arm_obj, ("腰", "下半身", "Hips"))
            if pelv is not None:
                near_pts = [p for p in body_pts if abs(p.x - pelv.x) < 0.25 and abs(p.y - pelv.y) < 0.25]
                p_gap = min((p.z - surface_z_fn(p.x, p.y) for p in near_pts), default=99.0)
                if p_gap > worst_pelvis_float[0]:
                    worst_pelvis_float = (p_gap, fr, t)
                if p_gap > pelvis_float_tol_m:
                    float_frames.append((fr, round(t, 2), "PELVIS", round(p_gap * 100.0, 2)))

    ok = (
        len(hair_clip_frames) == 0
        and len(body_clip_frames) == 0
        and len(foot_clip_frames) == 0
        and len(float_frames) == 0
    )
    return {
        "ok": ok,
        "character": mesh_obj.name,
        "frames_checked": checked,
        "worst_hair_cm": round(worst_hair[0] * 100.0, 2) if worst_hair[1] else None,
        "worst_hair_frame": worst_hair[1],
        "worst_body_cm": round(worst_body[0] * 100.0, 2) if worst_body[1] else None,
        "worst_body_frame": worst_body[1],
        "worst_foot_pen_cm": round(worst_foot_pen[0] * 100.0, 2) if worst_foot_pen[1] else None,
        "worst_foot_pen_frame": worst_foot_pen[1],
        "worst_foot_float_cm": round(worst_foot_float[0] * 100.0, 2) if worst_foot_float[1] else None,
        "worst_pelvis_float_cm": round(worst_pelvis_float[0] * 100.0, 2) if worst_pelvis_float[1] else None,
        "hair_clip_count": len(hair_clip_frames),
        "body_clip_count": len(body_clip_frames),
        "foot_clip_count": len(foot_clip_frames),
        "float_count": len(float_frames),
        "hair_clip_sample": hair_clip_frames[:10],
        "body_clip_sample": body_clip_frames[:10],
        "foot_clip_sample": foot_clip_frames[:10],
        "float_sample": float_frames[:10],
    }


def audit_character_pose_snaps(
    scene,
    root_obj,
    arm_obj,
    frame_start: int,
    frame_end: int,
    *,
    cut_frames: set[int] | None = None,
    max_bone_deg: float = 24.0,
    max_root_jump_cm: float = 12.0,
    fps: int = 30,
) -> dict:
    """Detect mid-shot 1-frame bone rotation snaps (>max_bone_deg) or root teleports (>max_root_jump_cm) outside scene cuts!"""
    import math

    cuts = set(cut_frames or set())
    major_tokens = ("腰", "上半身", "首", "頭", "肩", "腕", "ひじ", "足", "ひざ")
    track_bones = []
    for pb in arm_obj.pose.bones:
        mmd = getattr(pb, "mmd_bone", None)
        nj = mmd.name_j if (mmd and mmd.name_j) else pb.name
        if any(tok in nj for tok in major_tokens) and "捩" not in nj and "指" not in nj and "ＩＫ" not in nj:
            track_bones.append(pb.name)

    prev_vis = False
    prev_root = None
    prev_quats = {}
    bone_snaps = []
    root_snaps = []

    for fr in range(int(frame_start), int(frame_end) + 1):
        scene.frame_set(fr)
        vis = (not root_obj.hide_render) and (not arm_obj.hide_render)
        if not vis:
            prev_vis = False
            continue
        cur_root = root_obj.matrix_world.translation.copy()
        cur_quats = {bn: arm_obj.pose.bones[bn].rotation_quaternion.normalized() for bn in track_bones}

        if prev_vis and fr not in cuts and (fr - 1) not in cuts:
            jump_cm = (cur_root - prev_root).length * 100.0
            if jump_cm > max_root_jump_cm:
                root_snaps.append((fr, round((fr - 1) / float(fps), 2), round(jump_cm, 2)))
            worst_deg = 0.0
            worst_bn = ""
            for bn in track_bones:
                qa = prev_quats[bn]
                qb = cur_quats[bn]
                dot = min(1.0, abs(float(qa.dot(qb))))
                deg = math.degrees(2.0 * math.acos(dot))
                if deg > worst_deg:
                    worst_deg = deg
                    worst_bn = bn
            if worst_deg > max_bone_deg:
                bone_snaps.append((fr, round((fr - 1) / float(fps), 2), worst_bn, round(worst_deg, 1)))

        prev_vis = True
        prev_root = cur_root
        prev_quats = cur_quats

    return {
        "ok": len(bone_snaps) == 0 and len(root_snaps) == 0,
        "character": arm_obj.name,
        "bone_snap_count": len(bone_snaps),
        "root_snap_count": len(root_snaps),
        "bone_snaps": bone_snaps[:15],
        "root_snaps": root_snaps[:15],
    }


def audit_character_biomechanics(
    scene,
    root_obj,
    arm_obj,
    frame_start: int,
    frame_end: int,
    surface_z_fn: Callable[[float, float], float],
    *,
    fps: int = 30,
    cut_frames: set[int] | None = None,
    carrier_vel_fn: Callable[[float], tuple[float, float]] | None = None,
    max_thigh_abduction_deg: float = 48.0,
    max_bilateral_straddle_deg: float = 72.0,
    max_thigh_twist_deg: float = 62.0,
    max_foot_slide_mps: float = 0.08,
    frozen_statue_sec: float = 1.5,
    obstacle_objs: list | None = None,
) -> dict:
    """Biomechanical & physical-realism QA gate — catches wide-straddle splits, twisted hips,
    knee hyperextension, grounded foot sliding, frozen-mannequin beats, and 3D obstacle collisions!
    """
    import math
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    cuts = set(cut_frames or set())
    dt = 1.0 / float(max(1, fps))

    def _find_bn(*cands: str) -> str | None:
        for c in cands:
            if c in arm_obj.pose.bones:
                return c
            for pb in arm_obj.pose.bones:
                mmd = getattr(pb, "mmd_bone", None)
                if mmd and mmd.name_j == c:
                    return pb.name
        return None

    bn_lu = _find_bn("左足", "足.L")
    bn_ru = _find_bn("右足", "足.R")
    bn_lk = _find_bn("左ひざ", "ひざ.L")
    bn_rk = _find_bn("右ひざ", "ひざ.R")
    bn_la = _find_bn("左足首", "足首.L")
    bn_ra = _find_bn("右足首", "足首.R")
    bn_lw = _find_bn("左手首", "手首.L")
    bn_rw = _find_bn("右手首", "手首.R")
    bn_ub = _find_bn("上半身", "上半身2")

    obs_trees = []
    if obstacle_objs:
        deps = scene.view_layers[0].depsgraph if hasattr(scene, "view_layers") else None
        import bpy
        deps = bpy.context.evaluated_depsgraph_get()
        for o in obstacle_objs:
            if o is not None and o.type == "MESH" and not o.hide_render:
                mw = o.matrix_world.copy()
                obs_trees.append((o.name, BVHTree.FromObject(o, deps), mw.inverted()))

    rom_violations: list[tuple[int, float, str, float]] = []
    slide_violations: list[tuple[int, float, str, float]] = []
    obstacle_hits: list[tuple[int, float, str, str]] = []
    frozen_spans: list[tuple[float, float]] = []

    prev_ank: dict[str, Vector | None] = {"L": None, "R": None}
    prev_grounded: dict[str, bool] = {"L": False, "R": False}
    prev_pose_qs: dict[str, object] = {}
    frozen_run_start: float | None = None
    frozen_run_frames = 0

    check_bns = [b for b in (bn_lu, bn_ru, bn_lk, bn_rk, bn_ub, bn_lw, bn_rw) if b]

    for fr in range(int(frame_start), int(frame_end) + 1):
        scene.frame_set(fr)
        if root_obj.hide_render or arm_obj.hide_render:
            prev_ank["L"] = prev_ank["R"] = None
            prev_grounded["L"] = prev_grounded["R"] = False
            prev_pose_qs.clear()
            frozen_run_start = None
            frozen_run_frames = 0
            continue

        t = (fr - 1) / float(fps)
        is_cut = fr in cuts or (fr - 1) in cuts
        if is_cut:
            prev_ank["L"] = prev_ank["R"] = None
            prev_grounded["L"] = prev_grounded["R"] = False
            prev_pose_qs.clear()
            frozen_run_start = None
            frozen_run_frames = 0

        # 1) Anatomical ROM checks (thigh abduction / straddle / hip twist / knee hyperextension)
        l_abd = 0.0
        r_abd = 0.0
        if bn_lu:
            eu = arm_obj.pose.bones[bn_lu].rotation_quaternion.to_euler("XZY")
            l_abd = max(0.0, math.degrees(eu.z))
            l_tw = abs(math.degrees(eu.y))
            if l_abd > max_thigh_abduction_deg:
                rom_violations.append((fr, round(t, 2), "L_thigh_abduction", round(l_abd, 1)))
            if l_tw > max_thigh_twist_deg:
                rom_violations.append((fr, round(t, 2), "L_thigh_twist", round(l_tw, 1)))
        if bn_ru:
            eu = arm_obj.pose.bones[bn_ru].rotation_quaternion.to_euler("XZY")
            r_abd = max(0.0, -math.degrees(eu.z))
            r_tw = abs(math.degrees(eu.y))
            if r_abd > max_thigh_abduction_deg:
                rom_violations.append((fr, round(t, 2), "R_thigh_abduction", round(r_abd, 1)))
            if r_tw > max_thigh_twist_deg:
                rom_violations.append((fr, round(t, 2), "R_thigh_twist", round(r_tw, 1)))
        if (l_abd + r_abd) > max_bilateral_straddle_deg:
            rom_violations.append((fr, round(t, 2), "bilateral_straddle", round(l_abd + r_abd, 1)))
        for side_s, bn_k in (("L", bn_lk), ("R", bn_rk)):
            if bn_k:
                kx = math.degrees(arm_obj.pose.bones[bn_k].rotation_quaternion.to_euler("XYZ").x)
                if kx < -6.0:
                    rom_violations.append((fr, round(t, 2), f"{side_s}_knee_hyperext", round(kx, 1)))

        # 2) Grounded foot-slide velocity check
        cvx, cvy = carrier_vel_fn(t) if carrier_vel_fn is not None else (0.0, 0.0)
        for side_s, bn_a in (("L", bn_la), ("R", bn_ra)):
            if not bn_a:
                continue
            aw = arm_obj.matrix_world @ arm_obj.pose.bones[bn_a].head
            surf_z = surface_z_fn(float(aw.x), float(aw.y))
            grounded = (float(aw.z) - surf_z) < 0.135
            if grounded and prev_grounded[side_s] and prev_ank[side_s] is not None:
                vx = (float(aw.x) - float(prev_ank[side_s].x)) / dt - cvx
                vy = (float(aw.y) - float(prev_ank[side_s].y)) / dt - cvy
                spd = math.hypot(vx, vy)
                if spd > max_foot_slide_mps:
                    slide_violations.append((fr, round(t, 2), f"{side_s}_foot_slide_mps", round(spd, 3)))
            prev_ank[side_s] = aw.copy()
            prev_grounded[side_s] = grounded

        # 3) Frozen-mannequin detector (flags wooden static hero poses)
        cur_qs = {bn: arm_obj.pose.bones[bn].rotation_quaternion.normalized() for bn in check_bns}
        if prev_pose_qs and check_bns:
            tot_dps = 0.0
            for bn in check_bns:
                dot = min(1.0, abs(float(prev_pose_qs[bn].dot(cur_qs[bn]))))
                tot_dps += math.degrees(2.0 * math.acos(dot)) / dt
            mean_dps = tot_dps / len(check_bns)
            if mean_dps < 2.2:
                if frozen_run_start is None:
                    frozen_run_start = t
                    frozen_run_frames = 1
                else:
                    frozen_run_frames += 1
            else:
                if frozen_run_start is not None and (frozen_run_frames * dt) >= frozen_statue_sec:
                    frozen_spans.append((round(frozen_run_start, 2), round(t, 2)))
                frozen_run_start = None
                frozen_run_frames = 0
        prev_pose_qs = cur_qs

        # 4) 3D Obstacle penetration check (limb joints inside solid obstacles)
        if obs_trees:
            for lbl, bn in (("L_ankle", bn_la), ("R_ankle", bn_ra), ("L_knee", bn_lk), ("R_knee", bn_rk), ("L_wrist", bn_lw), ("R_wrist", bn_rw)):
                if not bn:
                    continue
                pw = arm_obj.matrix_world @ arm_obj.pose.bones[bn].head
                for oname, bvh, mw_inv in obs_trees:
                    pl = mw_inv @ pw
                    loc, nrm, _idx, dist = bvh.find_nearest(pl, 0.035)
                    if loc is not None and nrm is not None and (pl - loc).dot(nrm) < -0.004:
                        obstacle_hits.append((fr, round(t, 2), lbl, oname))

    if frozen_run_start is not None and (frozen_run_frames * dt) >= frozen_statue_sec:
        frozen_spans.append((round(frozen_run_start, 2), round((frame_end - 1) / float(fps), 2)))

    ok = (
        len(rom_violations) == 0
        and len(obstacle_hits) == 0
    )
    return {
        "ok": ok,
        "character": arm_obj.name,
        "rom_violation_count": len(rom_violations),
        "rom_sample": rom_violations[:12],
        "foot_slide_count": len(slide_violations),
        "foot_slide_sample": slide_violations[:12],
        "obstacle_hit_count": len(obstacle_hits),
        "obstacle_sample": obstacle_hits[:12],
        "frozen_statue_spans": frozen_spans,
    }


def render_transition_strip(
    video_path: str | Path,
    out_png: str | Path,
    t_start: float,
    t_end: float,
    *,
    strip_fps: float = 6.0,
    cols: int = 5,
    tile_w: int = 216,
) -> Path:
    """Render a high-FPS (6-8fps) tiled contact sheet of a transition/gag window so 0.3s mid-air glitches never hide!"""
    import math
    import subprocess

    video_path = Path(video_path)
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    dur = max(0.2, float(t_end) - float(t_start))
    n_tiles = max(2, int(math.ceil(dur * strip_fps)))
    rows = max(1, int(math.ceil(n_tiles / float(cols))))
    vf = (
        f"fps={strip_fps:.2f},"
        f"scale={tile_w}:-2,"
        f"tile={cols}x{rows}:padding=4:color=0x181818"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-ss", f"{t_start:.3f}", "-t", f"{dur:.3f}",
            "-i", str(video_path), "-frames:v", "1", "-vf", vf, str(out_png),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return out_png


def audit_character_material_shaders(mesh_obj) -> dict:
    """Verify no unmasked opaque `.spa`/`+` black-helmet shells or hidden alpha=0 weapon materials remain."""
    issues = []
    for idx, slot in enumerate(mesh_obj.material_slots):
        m = slot.material
        if not m or not m.use_nodes:
            continue
        mn = m.name.lower()
        mn_base = mn.split(".", 1)[0] if "." in mn and mn.rsplit(".", 1)[-1].isdigit() else mn
        nt = m.node_tree
        has_em = any(n.type == "EMISSION" for n in nt.nodes)
        has_tr = any(n.type == "BSDF_TRANSPARENT" for n in nt.nodes)
        if has_em and not has_tr:
            if mn_base.endswith("+") and any(k in mn_base for k in ("髪", "髮", "发", "sph", "spa")):
                issues.append(f"slot[{idx}] {m.name!r}: opaque additive hair shell (risk of black helmet!)")
            for n in nt.nodes:
                if n.type == "TEX_IMAGE" and n.image:
                    bn = n.image.name.lower()
                    if any(k in bn for k in ("spa_", "sph+", "sh.png", "sh.tga")):
                        issues.append(f"slot[{idx}] {m.name!r}: opaque shader using additive map {n.image.name!r}")
    return {"ok": len(issues) == 0, "character": mesh_obj.name, "issues": issues}


def _parse_cli_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(description="Blender 4.5 LTS Reusable Scene & Audio QA Auditor")
    p.add_argument("--build-dir", default="", help="Check timeline.json & captions.srt in this build directory")
    p.add_argument("--max-duration", type=float, default=180.0, help="Maximum allowed runtime in seconds")
    p.add_argument("--coplanar-axes", default="", help="Comma-separated axes to scan inside Blender (e.g. Y or X,Y,Z)")
    p.add_argument("--coplanar-root", default="", help="Optional root object name restricting coplanar scan")
    return p.parse_args(argv)


def main() -> None:
    args = _parse_cli_args()
    exit_code = 0

    if args.build_dir:
        rep = audit_timeline_and_captions(args.build_dir, max_duration_sec=args.max_duration)
        print("[scene_audit] Timeline & Captions:", json.dumps(rep, indent=2))
        if not rep["ok"]:
            exit_code = 1

    if args.coplanar_axes:
        import bpy

        axes = tuple(a.strip().upper() for a in args.coplanar_axes.split(",") if a.strip())
        root_obj = bpy.data.objects.get(args.coplanar_root) if args.coplanar_root else None
        rep = audit_coplanar_overlaps(root_obj=root_obj, axes=axes)
        print(
            f"[scene_audit] Coplanar ({','.join(axes)}): audited {rep['audited_meshes']} meshes -> "
            f"{rep['overlap_count']} overlaps (<2.5mm)"
        )
        for h in rep["hits"][:20]:
            print(f"  [{h['axis']}] {h['obj_a']} <-> {h['obj_b']}: d={h['d_min_mm']}mm, overlap={h['overlap_m']}m")
        if not rep["ok"]:
            exit_code = 1

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
