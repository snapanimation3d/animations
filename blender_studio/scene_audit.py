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
        and len(frozen_spans) == 0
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


def _classify_foot_side_for_mesh(obj, me, arm_obj=None) -> list[int]:
    """Classify every vertex in `me` as 0=non-foot, 1=left_foot, 2=right_foot (handles JP/EN/mmd_tools renamed bones!)."""
    n_v = len(me.vertices)
    out = [0] * n_v
    l_foot_names: set[str] = set()
    r_foot_names: set[str] = set()
    foot_keys = ("足首", "つま先", "足先", "ankle", "foot", "toe", "heel", "sole")
    if arm_obj is not None and arm_obj.type == "ARMATURE":
        for pb in arm_obj.pose.bones:
            nj = getattr(getattr(pb, "mmd_bone", None), "name_j", "") or ""
            both = f"{pb.name} {nj}".lower()
            if not any(k in both for k in foot_keys):
                continue
            if "左" in both or ".l" in both or "_l" in both or "left" in both:
                l_foot_names.add(pb.name)
            elif "右" in both or ".r" in both or "_r" in both or "right" in both:
                r_foot_names.add(pb.name)
    l_vgs = set()
    r_vgs = set()
    for vg in obj.vertex_groups:
        vn = vg.name
        vl = vn.lower()
        if vn in l_foot_names:
            l_vgs.add(vg.index)
        elif vn in r_foot_names:
            r_vgs.add(vg.index)
        elif any(k in vl for k in foot_keys):
            if "左" in vl or ".l" in vl or "_l" in vl or "left" in vl:
                l_vgs.add(vg.index)
            elif "右" in vl or ".r" in vl or "_r" in vl or "right" in vl:
                r_vgs.add(vg.index)
    if not l_vgs and not r_vgs:
        return out
    for vi, v in enumerate(me.vertices):
        lw = 0.0
        rw = 0.0
        for g in v.groups:
            if g.group in l_vgs:
                lw += g.weight
            elif g.group in r_vgs:
                rw += g.weight
        if lw >= 0.25 and lw >= rw:
            out[vi] = 1
        elif rw >= 0.25:
            out[vi] = 2
    return out


def _precompute_mesh_part_indices(mesh_obj, extra_foot_objs: list | None = None):
    """Precompute static vertex index buckets once per character (20x faster per-frame depsgraph evaluation!)."""
    hair_slots, shoe_slots = classify_character_material_slots(mesh_obj)
    me = mesh_obj.data
    n_v = len(me.vertices)
    v_role = [0] * n_v  # 0=body, 1=hair, 2=shoe, 3=ink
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

    foot_side = _classify_foot_side_for_mesh(mesh_obj, me)
    m_l, m_r, m_body, m_hair = [], [], [], []
    for vi in range(n_v):
        r = v_role[vi]
        if r == 3:
            continue
        fs = foot_side[vi]
        if fs == 1:
            m_l.append(vi)
        elif fs == 2:
            m_r.append(vi)
        elif r == 1:
            m_hair.append(vi)
        elif r == 2:
            m_l.append(vi)
        else:
            m_body.append(vi)

    extra_buckets = []
    for fo in (extra_foot_objs or []):
        if fo is None:
            continue
        fme = fo.data
        f_ink = (
            len(fme.materials) - 1
            if (len(fme.materials) > 0 and fme.materials[-1] and "Ink" in fme.materials[-1].name)
            else -1
        )
        f_skip = set()
        if f_ink >= 0:
            for p in fme.polygons:
                if p.material_index == f_ink:
                    f_skip.update(p.vertices)
        f_side = _classify_foot_side_for_mesh(fo, fme)
        el, er = [], []
        for vi in range(len(fme.vertices)):
            if vi in f_skip:
                continue
            if f_side[vi] == 1:
                el.append(vi)
            elif f_side[vi] == 2:
                er.append(vi)
            else:
                el.append(vi)
        extra_buckets.append((fo, el, er))

    return {
        "n_base": n_v,
        "m_l": m_l,
        "m_r": m_r,
        "m_body": m_body,
        "m_hair": m_hair,
        "extras": extra_buckets,
    }


def _eval_character_parts_world_fast(mesh_obj, buckets: dict):
    """Fast per-frame world vertex evaluation using precomputed vertex-index buckets + numpy transform."""
    import bpy
    import numpy as np

    dg = bpy.context.evaluated_depsgraph_get()
    eo = mesh_obj.evaluated_get(dg)
    me = eo.to_mesh()
    n_eval = len(me.vertices)
    # Note: Solidify outline appends vertices at the end; MASK modifier may reduce count!
    # If MASK modifier changed vertex count, fall back cleanly to direct role eval.
    if n_eval < buckets["n_base"]:
        eo.to_mesh_clear()
        return _eval_character_parts_world(mesh_obj, [fo for fo, _, _ in buckets["extras"]])

    coords = np.empty(n_eval * 3, dtype=np.float32)
    me.vertices.foreach_get("co", coords)
    coords = coords.reshape(n_eval, 3)
    mw = np.array(eo.matrix_world, dtype=np.float32)
    rot = mw[:3, :3].T
    tr = mw[:3, 3]
    world_all = coords @ rot + tr
    eo.to_mesh_clear()

    l_arrs = [world_all[buckets["m_l"]]] if buckets["m_l"] else []
    r_arrs = [world_all[buckets["m_r"]]] if buckets["m_r"] else []
    body_arr = world_all[buckets["m_body"]] if buckets["m_body"] else np.empty((0, 3), dtype=np.float32)
    hair_arr = world_all[buckets["m_hair"]] if buckets["m_hair"] else np.empty((0, 3), dtype=np.float32)

    for fo, el, er in buckets["extras"]:
        if fo is None or fo.hide_render:
            continue
        efo = fo.evaluated_get(dg)
        fme = efo.to_mesh()
        nf = len(fme.vertices)
        fc = np.empty(nf * 3, dtype=np.float32)
        fme.vertices.foreach_get("co", fc)
        fc = fc.reshape(nf, 3)
        fmw = np.array(efo.matrix_world, dtype=np.float32)
        fw = fc @ fmw[:3, :3].T + fmw[:3, 3]
        efo.to_mesh_clear()
        if el:
            el_ok = [i for i in el if i < nf]
            if el_ok:
                l_arrs.append(fw[el_ok])
        if er:
            er_ok = [i for i in er if i < nf]
            if er_ok:
                r_arrs.append(fw[er_ok])

    l_arr = np.concatenate(l_arrs, axis=0) if l_arrs else np.empty((0, 3), dtype=np.float32)
    r_arr = np.concatenate(r_arrs, axis=0) if r_arrs else np.empty((0, 3), dtype=np.float32)
    return l_arr, r_arr, body_arr, hair_arr


def _build_buckets_from_eval_mesh(mesh_obj, me_eval, hair_slots: set[int], shoe_slots: set[int]) -> dict:
    """Build vertex-index buckets on an evaluated mesh (handles MASK modifiers cleanly, cached by vertex count!)."""
    n_v = len(me_eval.vertices)
    v_role = [0] * n_v  # 0=body, 1=hair, 2=shoe, 3=ink
    ink_slot = (
        len(me_eval.materials) - 1
        if (len(me_eval.materials) > 0 and me_eval.materials[-1] and "Ink" in me_eval.materials[-1].name)
        else -1
    )
    for p in me_eval.polygons:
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

    foot_side = _classify_foot_side_for_mesh(mesh_obj, me_eval, arm_obj=mesh_obj.parent)
    m_l, m_r, m_body, m_hair = [], [], [], []
    for vi in range(n_v):
        r = v_role[vi]
        if r == 3:
            continue
        fs = foot_side[vi]
        if fs == 1:
            m_l.append(vi)
        elif fs == 2:
            m_r.append(vi)
        elif r == 1:
            m_hair.append(vi)
        elif r == 2:
            m_l.append(vi)
        else:
            m_body.append(vi)
    return {"m_l": m_l, "m_r": m_r, "m_body": m_body, "m_hair": m_hair}


def _eval_character_parts_cached(mesh_obj, extra_foot_objs: list | None, cache: dict):
    """Blazing-fast cached numpy per-frame vertex evaluator returning (l_arr, r_arr, body_arr, hair_arr) as Nx3 float32."""
    import bpy
    import numpy as np

    if "hair_slots" not in cache:
        cache["hair_slots"], cache["shoe_slots"] = classify_character_material_slots(mesh_obj)
        cache["body_by_n"] = {}
        cache["extra_by_id"] = {}

    dg = bpy.context.evaluated_depsgraph_get()
    eo = mesh_obj.evaluated_get(dg)
    me = eo.to_mesh()
    n_eval = len(me.vertices)
    bk = cache["body_by_n"].get(n_eval)
    if bk is None:
        bk = _build_buckets_from_eval_mesh(mesh_obj, me, cache["hair_slots"], cache["shoe_slots"])
        cache["body_by_n"][n_eval] = bk

    coords = np.empty(n_eval * 3, dtype=np.float32)
    me.vertices.foreach_get("co", coords)
    coords = coords.reshape(n_eval, 3)
    mw = np.array(eo.matrix_world, dtype=np.float32)
    world_all = coords @ mw[:3, :3].T + mw[:3, 3]
    eo.to_mesh_clear()

    l_arrs = [world_all[bk["m_l"]]] if bk["m_l"] else []
    r_arrs = [world_all[bk["m_r"]]] if bk["m_r"] else []
    body_arr = world_all[bk["m_body"]] if bk["m_body"] else np.empty((0, 3), dtype=np.float32)
    hair_arr = world_all[bk["m_hair"]] if bk["m_hair"] else np.empty((0, 3), dtype=np.float32)

    for fo in (extra_foot_objs or []):
        if fo is None or fo.hide_render:
            continue
        efo = fo.evaluated_get(dg)
        fme = efo.to_mesh()
        nf = len(fme.vertices)
        key = (fo.name, nf)
        ebk = cache["extra_by_id"].get(key)
        if ebk is None:
            f_ink = (
                len(fme.materials) - 1
                if (len(fme.materials) > 0 and fme.materials[-1] and "Ink" in fme.materials[-1].name)
                else -1
            )
            f_skip = set()
            if f_ink >= 0:
                for p in fme.polygons:
                    if p.material_index == f_ink:
                        f_skip.update(p.vertices)
            f_side = _classify_foot_side_for_mesh(fo, fme, arm_obj=fo.parent)
            el = [vi for vi in range(nf) if vi not in f_skip and f_side[vi] != 2]
            er = [vi for vi in range(nf) if vi not in f_skip and f_side[vi] == 2]
            ebk = (el, er)
            cache["extra_by_id"][key] = ebk
        fc = np.empty(nf * 3, dtype=np.float32)
        fme.vertices.foreach_get("co", fc)
        fc = fc.reshape(nf, 3)
        fmw = np.array(efo.matrix_world, dtype=np.float32)
        fw = fc @ fmw[:3, :3].T + fmw[:3, 3]
        efo.to_mesh_clear()
        el, er = ebk
        if el:
            l_arrs.append(fw[el])
        if er:
            r_arrs.append(fw[er])

    l_arr = np.concatenate(l_arrs, axis=0) if l_arrs else np.empty((0, 3), dtype=np.float32)
    r_arr = np.concatenate(r_arrs, axis=0) if r_arrs else np.empty((0, 3), dtype=np.float32)
    return l_arr, r_arr, body_arr, hair_arr


def _eval_character_parts_world(mesh_obj, extra_foot_objs: list | None = None):
    """Evaluate deformed world vertices split into (left_foot, right_foot, body, hair), skipping Ink outlines."""
    import bpy

    dg = bpy.context.evaluated_depsgraph_get()
    hair_slots, shoe_slots = classify_character_material_slots(mesh_obj)

    eo = mesh_obj.evaluated_get(dg)
    me = eo.to_mesh()
    mw = eo.matrix_world
    n_v = len(me.vertices)
    v_role = [0] * n_v  # 0=body, 1=hair, 2=shoe, 3=ink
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

    foot_side = _classify_foot_side_for_mesh(mesh_obj, me)
    l_pts, r_pts, body_pts, hair_pts = [], [], [], []
    for vi, v in enumerate(me.vertices):
        r = v_role[vi]
        if r == 3:
            continue
        pw = mw @ v.co
        fs = foot_side[vi]
        if fs == 1:
            l_pts.append(pw)
        elif fs == 2:
            r_pts.append(pw)
        elif r == 1:
            hair_pts.append(pw)
        elif r == 2:
            # Shoe material without L/R vertex group fallback
            l_pts.append(pw)
        else:
            body_pts.append(pw)
    eo.to_mesh_clear()

    # Include visible extra footwear meshes (e.g. HuTao_HighHeels) split cleanly into L/R!
    for fo in (extra_foot_objs or []):
        if fo is None or fo.hide_render:
            continue
        efo = fo.evaluated_get(dg)
        fme = efo.to_mesh()
        fmw = efo.matrix_world
        f_ink = (
            len(fme.materials) - 1
            if (len(fme.materials) > 0 and fme.materials[-1] and "Ink" in fme.materials[-1].name)
            else -1
        )
        f_skip = set()
        if f_ink >= 0:
            for p in fme.polygons:
                if p.material_index == f_ink:
                    f_skip.update(p.vertices)
        f_side = _classify_foot_side_for_mesh(fo, fme)
        for vi, v in enumerate(fme.vertices):
            if vi in f_skip:
                continue
            pw = fmw @ v.co
            if f_side[vi] == 1:
                l_pts.append(pw)
            elif f_side[vi] == 2:
                r_pts.append(pw)
            else:
                l_pts.append(pw)
        efo.to_mesh_clear()

    return l_pts, r_pts, body_pts, hair_pts


def audit_character_vs_real_meshes(
    scene,
    root_obj,
    mesh_obj,
    arm_obj,
    frame_start: int,
    frame_end: int,
    surface_objs: list,
    obstacle_objs: list | None = None,
    *,
    fps: int = 30,
    step: int = 2,
    extra_foot_objs: list | None = None,
    dynamic_surface_prefixes: tuple[str, ...] = ("Step", "RigidStep"),
    cut_frames: set[int] | None = None,
    airborne_windows: list[tuple[float, float]] | None = None,
    seated_windows: list[tuple[float, float]] | None = None,
    foot_clip_tol_m: float = -0.006,
    both_feet_float_tol_m: float = 0.032,
    body_clip_tol_m: float = -0.014,
    hair_clip_tol_m: float = -0.015,
    obstacle_pen_tol_m: float = 0.015,
    max_root_vz_mps: float = 2.0,
) -> dict:
    """REAL evaluated-mesh vs REAL evaluated-scene-mesh contact, clipping, floating & obstacle auditor.

    Unlike analytic `surface_z_fn` checks (which can pass even when the formula disagrees with actual
    3D geometry), this raycasts and tests BVHTrees against the ACTUAL visible Blender scene meshes!
    Separately audits Left foot, Right foot, Body, Hair, Both-feet floating, Heel/Toe slope mismatch,
    and 3D volumetric obstacle collisions.
    """
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    cuts = set(cut_frames or set())
    air_wins = list(airborne_windows or [])
    seat_wins = list(seated_windows or [])
    obstacle_objs = [o for o in (obstacle_objs or []) if o is not None and o.type == "MESH"]
    surface_objs = [o for o in surface_objs if o is not None and o.type == "MESH"]

    def _in_wins(t_s: float, wins: list[tuple[float, float]]) -> bool:
        return any(a <= t_s <= b for a, b in wins)

    def _build_local_bvh(obj):
        me = obj.data
        verts = [v.co.copy() for v in me.vertices]
        polys = [tuple(p.vertices) for p in me.polygons]
        if not verts or not polys:
            return None
        return BVHTree.FromPolygons(verts, polys)

    # Separate static vs dynamic (moving escalator step) surfaces so static BVHs build ONCE!
    static_surfs = [o for o in surface_objs if not o.name.startswith(dynamic_surface_prefixes)]
    dyn_surfs = [o for o in surface_objs if o.name.startswith(dynamic_surface_prefixes)]

    scene.frame_set(int(frame_start))
    static_bvh_cache: dict[str, tuple[object, object, object, object, tuple]] = {}
    for o in static_surfs:
        bvh = _build_local_bvh(o)
        if bvh is None:
            continue
        mw = o.matrix_world.copy()
        cs = [mw @ Vector(c) for c in o.bound_box]
        bb = (min(c.x for c in cs), max(c.x for c in cs), min(c.y for c in cs), max(c.y for c in cs))
        static_bvh_cache[o.name] = (o, bvh, mw, mw.inverted(), bb)

    obs_bvh_cache: list[tuple[object, object, object, object, tuple]] = []
    for o in obstacle_objs:
        bvh = _build_local_bvh(o)
        if bvh is None:
            continue
        mw = o.matrix_world.copy()
        cs = [mw @ Vector(c) for c in o.bound_box]
        bb = (
            min(c.x for c in cs) - 0.06, max(c.x for c in cs) + 0.06,
            min(c.y for c in cs) - 0.06, max(c.y for c in cs) + 0.06,
            min(c.z for c in cs) - 0.06, max(c.z for c in cs) + 0.06,
        )
        obs_bvh_cache.append((o, bvh, mw, mw.inverted(), bb))

    # For dynamic steps, build local-space BVH ONCE per unique mesh datablock and reuse with current matrix_world!
    dyn_mesh_bvhs: dict[int, BVHTree] = {}
    for o in dyn_surfs:
        mid = o.data.as_pointer()
        if mid not in dyn_mesh_bvhs:
            bvh = _build_local_bvh(o)
            if bvh is not None:
                dyn_mesh_bvhs[mid] = bvh

    def _query_real_surface_z(wx: float, wy: float, ref_z: float, active_surfs: list) -> tuple[float, str]:
        """Find highest visible real mesh surface <= ref_z + 0.45m directly under (wx, wy)."""
        best_z = -1e9
        best_name = "None"
        z_cap = ref_z + 0.42
        for o, bvh, mw, mwi, (x0, x1, y0, y1) in active_surfs:
            if wx < x0 - 0.02 or wx > x1 + 0.02 or wy < y0 - 0.02 or wy > y1 + 0.02:
                continue
            ro = mwi @ Vector((wx, wy, z_cap))
            rd = (mwi.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
            loc, _nrm, _idx, _dist = bvh.ray_cast(ro, rd, 2.5)
            if loc is not None:
                pw = mw @ loc
                if pw.z <= z_cap and pw.z > best_z:
                    best_z = float(pw.z)
                    best_name = o.name
        if best_z < -1e8:
            return (0.0, "FloorFallback")
        return (best_z, best_name)

    l_clips: list[tuple[int, float, float, str]] = []
    r_clips: list[tuple[int, float, float, str]] = []
    float_hits: list[tuple[int, float, float, float]] = []
    body_clips: list[tuple[int, float, float, str]] = []
    hair_clips: list[tuple[int, float, float, str]] = []
    obs_hits: list[tuple[int, float, str, float]] = []
    vz_spikes: list[tuple[int, float, float]] = []

    worst_l = (99.0, 0, "")
    worst_r = (99.0, 0, "")
    worst_float = (-99.0, 0)
    worst_body = (99.0, 0, "")
    worst_hair = (99.0, 0, "")

    prev_rz = None
    prev_fr = None
    checked = 0
    eval_cache: dict = {}

    import numpy as np

    def _select_lowest_band(arr: np.ndarray, band_m: float = 0.20, max_pts: int = 160) -> np.ndarray:
        if len(arr) == 0:
            return arr
        z_min = float(arr[:, 2].min())
        sub = arr[arr[:, 2] <= (z_min + band_m)]
        if len(sub) > max_pts:
            # Always keep the absolute lowest 40 vertices + strided coverage across the band (catches sloped ramps!)
            idx_low = np.argpartition(sub[:, 2], 40)[:40]
            step_s = max(1, len(sub) // (max_pts - 40))
            idx_rest = np.arange(0, len(sub), step_s)
            idx_all = np.unique(np.concatenate([idx_low, idx_rest]))
            return sub[idx_all]
        return sub

    for fr in range(int(frame_start), int(frame_end) + 1, max(1, int(step))):
        scene.frame_set(fr)
        if root_obj.hide_render or mesh_obj.hide_render:
            prev_rz = None
            prev_fr = None
            continue
        checked += 1
        t = (fr - 1) / float(fps)
        rz_cur = float(root_obj.matrix_world.translation.z)
        if prev_rz is not None and prev_fr is not None and fr not in cuts and (fr - 1) not in cuts:
            dt_f = (fr - prev_fr) / float(fps)
            if dt_f > 0 and not _in_wins(t, air_wins):
                vz = abs(rz_cur - prev_rz) / dt_f
                if vz > max_root_vz_mps:
                    vz_spikes.append((fr, round(t, 2), round(vz, 2)))
        prev_rz = rz_cur
        prev_fr = fr

        # Collect currently visible surface entries near character X/Y
        rx_c = float(root_obj.matrix_world.translation.x)
        ry_c = float(root_obj.matrix_world.translation.y)
        active_surfs = []
        for entry in static_bvh_cache.values():
            o, _bvh, _mw, _mwi, (x0, x1, y0, y1) = entry
            if not o.hide_render and (x0 - 1.4 <= rx_c <= x1 + 1.4) and (y0 - 1.4 <= ry_c <= y1 + 1.4):
                active_surfs.append(entry)
        for o in dyn_surfs:
            if o.hide_render:
                continue
            mid = o.data.as_pointer()
            if mid not in dyn_mesh_bvhs:
                continue
            ox, oy = float(o.matrix_world.translation.x), float(o.matrix_world.translation.y)
            if abs(ox - rx_c) > 1.6 or abs(oy - ry_c) > 1.6:
                continue
            mw = o.matrix_world.copy()
            cs = [mw @ Vector(c) for c in o.bound_box]
            bb = (min(c.x for c in cs), max(c.x for c in cs), min(c.y for c in cs), max(c.y for c in cs))
            active_surfs.append((o, dyn_mesh_bvhs[mid], mw, mw.inverted(), bb))

        l_arr, r_arr, body_arr, hair_arr = _eval_character_parts_cached(mesh_obj, extra_foot_objs, eval_cache)

        def _min_clearance_np(arr: np.ndarray, band_m: float = 0.22, max_pts: int = 160) -> tuple[float, str]:
            sub = _select_lowest_band(arr, band_m=band_m, max_pts=max_pts)
            mc = 99.0
            mn = ""
            for row in sub:
                px, py, pz = float(row[0]), float(row[1]), float(row[2])
                sz, sn = _query_real_surface_z(px, py, pz, active_surfs)
                cl = pz - sz
                if cl < mc:
                    mc = cl
                    mn = sn
            return mc, mn

        cl_l, sn_l = _min_clearance_np(l_arr, band_m=0.22, max_pts=140)
        cl_r, sn_r = _min_clearance_np(r_arr, band_m=0.22, max_pts=140)
        cl_b, sn_b = _min_clearance_np(body_arr, band_m=0.35, max_pts=120)
        cl_h, sn_h = _min_clearance_np(hair_arr, band_m=0.35, max_pts=90)

        if cl_l < worst_l[0]:
            worst_l = (cl_l, fr, sn_l)
        if cl_r < worst_r[0]:
            worst_r = (cl_r, fr, sn_r)
        if cl_b < worst_body[0]:
            worst_body = (cl_b, fr, sn_b)
        if cl_h < worst_hair[0]:
            worst_hair = (cl_h, fr, sn_h)

        if cl_l < foot_clip_tol_m:
            l_clips.append((fr, round(t, 2), round(cl_l * 100.0, 2), sn_l))
        if cl_r < foot_clip_tol_m:
            r_clips.append((fr, round(t, 2), round(cl_r * 100.0, 2), sn_r))
        if cl_b < body_clip_tol_m:
            body_clips.append((fr, round(t, 2), round(cl_b * 100.0, 2), sn_b))
        if cl_h < hair_clip_tol_m:
            hair_clips.append((fr, round(t, 2), round(cl_h * 100.0, 2), sn_h))

        both_min = min(cl_l, cl_r)
        if not _in_wins(t, air_wins) and not _in_wins(t, seat_wins):
            if both_min < 50.0 and both_min > worst_float[0]:
                worst_float = (both_min, fr)
            if both_min < 50.0 and both_min > both_feet_float_tol_m:
                float_hits.append((fr, round(t, 2), round(cl_l * 100.0, 2), round(cl_r * 100.0, 2)))

        # Volumetric 3D solid obstacle penetration test using fast numpy bbox filtering!
        if obs_bvh_cache and not _in_wins(t, seat_wins):
            s_parts = []
            if len(l_arr):
                s_parts.append(l_arr[::6])
            if len(r_arr):
                s_parts.append(r_arr[::6])
            if len(body_arr):
                s_parts.append(body_arr[::36])
            sample_np = np.concatenate(s_parts, axis=0) if s_parts else np.empty((0, 3), dtype=np.float32)
            if len(sample_np):
                for o, bvh, _mw, mwi, (x0, x1, y0, y1, z0, z1) in obs_bvh_cache:
                    if o.hide_render:
                        continue
                    if rx_c < x0 - 0.9 or rx_c > x1 + 0.9 or ry_c < y0 - 0.9 or ry_c > y1 + 0.9:
                        continue
                    mask = (
                        (sample_np[:, 0] >= x0) & (sample_np[:, 0] <= x1)
                        & (sample_np[:, 1] >= y0) & (sample_np[:, 1] <= y1)
                        & (sample_np[:, 2] >= z0) & (sample_np[:, 2] <= z1)
                    )
                    if not mask.any():
                        continue
                    max_pen = 0.0
                    for row in sample_np[mask]:
                        pl = mwi @ Vector((float(row[0]), float(row[1]), float(row[2])))
                        loc, nrm, _idx, dist = bvh.find_nearest(pl, 0.08)
                        if loc is not None and nrm is not None and (pl - loc).dot(nrm) < -obstacle_pen_tol_m:
                            if dist > max_pen:
                                max_pen = float(dist)
                    if max_pen > obstacle_pen_tol_m:
                        obs_hits.append((fr, round(t, 2), o.name, round(max_pen * 100.0, 2)))

    ok = (
        len(l_clips) == 0
        and len(r_clips) == 0
        and len(float_hits) == 0
        and len(body_clips) == 0
        and len(hair_clips) == 0
        and len(obs_hits) == 0
        and len(vz_spikes) == 0
    )
    return {
        "ok": ok,
        "character": mesh_obj.name,
        "frames_checked": checked,
        "worst_L_foot_cm": round(worst_l[0] * 100.0, 2) if worst_l[1] else None,
        "worst_L_foot_frame": worst_l[1],
        "worst_L_surface": worst_l[2],
        "worst_R_foot_cm": round(worst_r[0] * 100.0, 2) if worst_r[1] else None,
        "worst_R_foot_frame": worst_r[1],
        "worst_R_surface": worst_r[2],
        "worst_both_float_cm": round(worst_float[0] * 100.0, 2) if worst_float[1] else None,
        "worst_both_float_frame": worst_float[1],
        "worst_body_cm": round(worst_body[0] * 100.0, 2) if worst_body[1] else None,
        "worst_hair_cm": round(worst_hair[0] * 100.0, 2) if worst_hair[1] else None,
        "L_foot_clip_count": len(l_clips),
        "R_foot_clip_count": len(r_clips),
        "both_float_count": len(float_hits),
        "body_clip_count": len(body_clips),
        "hair_clip_count": len(hair_clips),
        "obstacle_hit_count": len(obs_hits),
        "vz_spike_count": len(vz_spikes),
        "L_clip_sample": l_clips[:8],
        "R_clip_sample": r_clips[:8],
        "float_sample": float_hits[:8],
        "body_clip_sample": body_clips[:8],
        "hair_clip_sample": hair_clips[:8],
        "obstacle_sample": obs_hits[:8],
        "vz_spike_sample": vz_spikes[:8],
    }


def audit_character_pair_collisions(
    scene,
    char_roots: list[tuple[str, object]],
    frame_start: int,
    frame_end: int,
    *,
    fps: int = 30,
    step: int = 4,
    min_xy_sep_m: float = 0.44,
    max_z_diff_m: float = 1.25,
) -> dict:
    """Detect any pair of visible characters walking into or overlapping each other."""
    import math

    hits: list[dict] = []
    min_seen = 99.0
    for fr in range(int(frame_start), int(frame_end) + 1, max(1, int(step))):
        scene.frame_set(fr)
        vis = []
        for name, root in char_roots:
            if root is not None and not root.hide_render:
                p = root.matrix_world.translation
                vis.append((name, float(p.x), float(p.y), float(p.z)))
        t = (fr - 1) / float(fps)
        for i in range(len(vis)):
            n1, x1, y1, z1 = vis[i]
            for j in range(i + 1, len(vis)):
                n2, x2, y2, z2 = vis[j]
                if abs(z1 - z2) > max_z_diff_m:
                    continue
                d = math.hypot(x1 - x2, y1 - y2)
                if d < min_seen:
                    min_seen = d
                if d < min_xy_sep_m:
                    hits.append({
                        "frame": fr, "sec": round(t, 2),
                        "a": n1, "b": n2, "dist_cm": round(d * 100.0, 1),
                    })
    return {
        "ok": len(hits) == 0,
        "min_pair_sep_cm": round(min_seen * 100.0, 1) if min_seen < 90.0 else None,
        "collision_count": len(hits),
        "sample_hits": hits[:15],
    }


def audit_npc_natural_behavior(
    scene,
    hero_arms: list[tuple[object, object]],
    npc_specs: list[tuple[str, object, object]],
    calm_windows: list[tuple[float, float]],
    frame_start: int,
    frame_end: int,
    *,
    fps: int = 30,
    step: int = 3,
    stare_dot_thresh: float = 0.84,
    stare_max_dist_m: float = 11.0,
    stationary_speed_mps: float = 0.08,
    max_calm_stare_sec: float = 1.25,
    finale_start_sec: float | None = None,
    finale_max_hip_bounce_m: float = 0.08,
) -> dict:
    """Detect unnatural NPC behavior: standing still & staring at the hero during calm windows,
    frozen statues, or non-hero NPCs dancing/bouncing during a solo-dance finale!
    """
    import bpy
    import math
    from mathutils import Vector

    def _in_calm(t_s: float) -> bool:
        return any(a <= t_s <= b for a, b in calm_windows)

    def _head_pos_and_fwd(arm_obj):
        dg = bpy.context.evaluated_depsgraph_get()
        ea = arm_obj.evaluated_get(dg)
        pb = ea.pose.bones.get("頭") or ea.pose.bones.get("Head")
        if pb is None:
            for b in ea.pose.bones:
                if getattr(getattr(b, "mmd_bone", None), "name_j", "") == "頭":
                    pb = b
                    break
        if pb is None:
            p = ea.matrix_world.translation + Vector((0.0, 0.0, 1.38))
            f = (ea.matrix_world.to_3x3() @ Vector((0.0, -1.0, 0.0))).normalized()
            return p, f
        mw = ea.matrix_world @ pb.matrix
        # MMD head faces -Y in rest world space; transform local equivalent of rest -Y
        head_fwd_local = (pb.bone.matrix_local.to_3x3().inverted() @ Vector((0.0, -1.0, 0.0))).normalized()
        fwd_w = (mw.to_3x3() @ head_fwd_local).normalized()
        return mw.translation.copy(), fwd_w

    dt_s = max(1, int(step)) / float(fps)
    stare_runs: dict[str, list[float | None]] = {name: [None, 0.0] for name, _, _ in npc_specs}
    prev_pos: dict[str, Vector | None] = {name: None for name, _, _ in npc_specs}
    stare_violations: list[dict] = []
    finale_hip_z: dict[str, list[float]] = {name: [] for name, _, _ in npc_specs}

    for fr in range(int(frame_start), int(frame_end) + 1, max(1, int(step))):
        scene.frame_set(fr)
        t = (fr - 1) / float(fps)
        in_calm = _in_calm(t)

        # Find currently active hero head/torso position
        hero_pos = None
        for h_root, h_arm in hero_arms:
            if h_root is not None and not h_root.hide_render:
                hero_pos, _ = _head_pos_and_fwd(h_arm)
                break

        for name, n_root, n_arm in npc_specs:
            if n_root is None or n_root.hide_render or n_arm.hide_render:
                # Close any active stare run
                sr = stare_runs[name]
                if sr[0] is not None and sr[1] >= max_calm_stare_sec:
                    stare_violations.append({"npc": name, "start_sec": round(sr[0], 2), "dur_sec": round(sr[1], 2)})
                sr[0], sr[1] = None, 0.0
                prev_pos[name] = None
                continue

            cur_p = n_root.matrix_world.translation.copy()
            spd = 0.0
            if prev_pos[name] is not None:
                spd = math.hypot(cur_p.x - prev_pos[name].x, cur_p.y - prev_pos[name].y) / dt_s
            prev_pos[name] = cur_p

            if finale_start_sec is not None and t >= finale_start_sec:
                hp = _eval_bone_world_head(n_arm, ("腰", "下半身", "Hips"))
                if hp is not None:
                    finale_hip_z[name].append(float(hp.z))

            is_staring = False
            if in_calm and hero_pos is not None and spd < stationary_speed_mps:
                nh_pos, nh_fwd = _head_pos_and_fwd(n_arm)
                to_hero = hero_pos - nh_pos
                dist = float(to_hero.length)
                if 0.35 < dist < stare_max_dist_m:
                    dot = float(nh_fwd.dot(to_hero.normalized()))
                    if dot >= stare_dot_thresh:
                        is_staring = True

            sr = stare_runs[name]
            if is_staring:
                if sr[0] is None:
                    sr[0] = t
                    sr[1] = dt_s
                else:
                    sr[1] += dt_s
            else:
                if sr[0] is not None and sr[1] >= max_calm_stare_sec:
                    stare_violations.append({"npc": name, "start_sec": round(sr[0], 2), "dur_sec": round(sr[1], 2)})
                sr[0], sr[1] = None, 0.0

    for name, sr in stare_runs.items():
        if sr[0] is not None and sr[1] >= max_calm_stare_sec:
            stare_violations.append({"npc": name, "start_sec": round(sr[0], 2), "dur_sec": round(sr[1], 2)})

    finale_dance_flags = []
    if finale_start_sec is not None:
        for name, zs in finale_hip_z.items():
            if len(zs) >= 6:
                span = max(zs) - min(zs)
                if span > finale_max_hip_bounce_m:
                    finale_dance_flags.append({"npc": name, "hip_z_span_cm": round(span * 100.0, 2)})

    return {
        "ok": len(stare_violations) == 0 and len(finale_dance_flags) == 0,
        "calm_stare_count": len(stare_violations),
        "calm_stare_violations": stare_violations,
        "finale_dance_flags": finale_dance_flags,
    }


def audit_full_scene_single_pass(
    scene,
    char_entries: list[dict],
    surface_objs: list,
    obstacle_objs: list,
    frame_ranges: list[tuple[int, int]],
    *,
    fps: int = 30,
    step: int = 2,
    hero_names: tuple[str, ...] = ("HuTao", "HuTaoBarefoot"),
    cut_frames: set[int] | None = None,
    calm_windows: list[tuple[float, float]] | None = None,
    finale_start_sec: float | None = None,
    dynamic_surface_prefixes: tuple[str, ...] = ("Step", "RigidStep"),
    foot_clip_tol_m: float = -0.006,
    both_feet_float_tol_m: float = 0.022,
    body_clip_tol_m: float = -0.014,
    hair_clip_tol_m: float = -0.015,
    obstacle_pen_tol_m: float = 0.015,
    max_root_vz_mps: float = 2.0,
    max_bone_deg: float = 26.0,
    max_root_jump_cm: float = 14.0,
    min_pair_sep_m: float = 0.44,
    stare_dot_thresh: float = 0.84,
    stare_max_dist_m: float = 11.0,
    stationary_speed_mps: float = 0.08,
    max_calm_stare_sec: float = 1.25,
    max_sky_pitch_deg: float = 24.0,
    max_sky_stare_sec: float = 1.0,
    max_seated_pelvis_gap_m: float = 0.042,
    max_rest_foot_hover_sec: float = 1.6,
    finale_max_hip_bounce_m: float = 0.08,
    frozen_statue_sec: float = 2.2,
    max_foot_slide_mps: float = 0.42,
    max_walk_thigh_deg: float = 48.0,
    npc_mesh_stride: int | None = None,
) -> dict:
    """Single-pass O(N_frames) comprehensive real-mesh + biomechanics + pose-snap + pair-collision + NPC-behavior auditor.

    Builds all scene BVHTrees ONCE and calls `scene.frame_set(fr)` ONCE per audited frame across all
    characters (~25x faster than per-character multi-pass loops while testing actual deformed meshes!).
    """
    import bpy
    import math
    import numpy as np
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    cuts = set(cut_frames or set())
    calm_wins = list(calm_windows or [])
    hero_set = set(hero_names)
    dt_step = max(1, int(step)) / float(fps)
    eff_npc_stride = (1 if int(step) <= 1 else 2) if npc_mesh_stride is None else max(1, int(npc_mesh_stride))

    def _in_wins(t_s: float, wins: list[tuple[float, float]]) -> bool:
        return any(a <= t_s <= b for a, b in wins)

    def _build_local_bvh(obj):
        me = obj.data
        verts = [v.co.copy() for v in me.vertices]
        polys = [tuple(p.vertices) for p in me.polygons]
        if not verts or not polys:
            return None
        return BVHTree.FromPolygons(verts, polys)

    # 1) Build ALL scene BVHs ONCE
    static_surfs = [o for o in surface_objs if o is not None and o.type == "MESH" and not o.name.startswith(dynamic_surface_prefixes)]
    dyn_surfs = [o for o in surface_objs if o is not None and o.type == "MESH" and o.name.startswith(dynamic_surface_prefixes)]

    scene.frame_set(frame_ranges[0][0])
    static_bvh_cache: list[tuple[object, object, object, object, tuple]] = []
    for o in static_surfs:
        bvh = _build_local_bvh(o)
        if bvh is None:
            continue
        mw = o.matrix_world.copy()
        cs = [mw @ Vector(c) for c in o.bound_box]
        bb = (min(c.x for c in cs), max(c.x for c in cs), min(c.y for c in cs), max(c.y for c in cs))
        static_bvh_cache.append((o, bvh, mw, mw.inverted(), bb))

    obs_bvh_cache: list[tuple[object, object, object, object, tuple, float]] = []
    for o in obstacle_objs:
        if o is None or o.type != "MESH" or any(k in o.name for k in ("Frond", "Leaf", "Foliage")):
            continue
        bvh = _build_local_bvh(o)
        if bvh is None:
            continue
        mw = o.matrix_world.copy()
        cs = [mw @ Vector(c) for c in o.bound_box]
        x0_r, x1_r = min(c.x for c in cs), max(c.x for c in cs)
        y0_r, y1_r = min(c.y for c in cs), max(c.y for c in cs)
        z0_r, z1_r = min(c.z for c in cs), max(c.z for c in cs)
        min_dim = max(0.004, min(x1_r - x0_r, y1_r - y0_r, z1_r - z0_r))
        bb = (
            x0_r - 0.06, x1_r + 0.06,
            y0_r - 0.06, y1_r + 0.06,
            z0_r - 0.06, z1_r + 0.06,
        )
        obs_bvh_cache.append((o, bvh, mw, mw.inverted(), bb, min_dim))

    dyn_mesh_bvhs: dict[int, BVHTree] = {}
    for o in dyn_surfs:
        mid = o.data.as_pointer()
        if mid not in dyn_mesh_bvhs:
            bvh = _build_local_bvh(o)
            if bvh is not None:
                dyn_mesh_bvhs[mid] = bvh

    def _query_real_surface_z(wx: float, wy: float, ref_z: float, active_surfs: list) -> tuple[float, str]:
        best_z = -1e9
        best_name = "None"
        z_cap = ref_z + 0.42
        for o, bvh, mw, mwi, (x0, x1, y0, y1) in active_surfs:
            if wx < x0 - 0.02 or wx > x1 + 0.02 or wy < y0 - 0.02 or wy > y1 + 0.02:
                continue
            ro = mwi @ Vector((wx, wy, z_cap))
            rd = (mwi.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
            loc, _nrm, _idx, _dist = bvh.ray_cast(ro, rd, 2.5)
            if loc is not None:
                pw = mw @ loc
                if pw.z <= z_cap and pw.z > best_z:
                    best_z = float(pw.z)
                    best_name = o.name
        return (best_z, best_name) if best_z > -1e8 else (0.0, "FloorFallback")

    def _select_lowest_band(arr: np.ndarray, band_m: float = 0.20, max_pts: int = 96) -> np.ndarray:
        if len(arr) == 0:
            return arr
        z_min = float(arr[:, 2].min())
        sub = arr[arr[:, 2] <= (z_min + band_m)]
        if len(sub) > max_pts:
            k_low = min(28, len(sub) - 1)
            idx_low = np.argpartition(sub[:, 2], k_low)[:k_low]
            step_s = max(1, len(sub) // max(1, max_pts - k_low))
            idx_rest = np.arange(0, len(sub), step_s)
            return sub[np.unique(np.concatenate([idx_low, idx_rest]))]
        return sub

    # 2) Per-character tracking state
    major_tokens = ("腰", "上半身", "首", "頭", "肩", "腕", "ひじ", "足", "ひざ")
    states: dict[str, dict] = {}
    for ce in char_entries:
        name = ce["name"]
        arm = ce["arm"]
        track_bns = []
        head_bn = None
        hip_bn = None
        l_ank_bn = None
        r_ank_bn = None
        l_th_bn = None
        r_th_bn = None
        for pb in arm.pose.bones:
            mmd = getattr(pb, "mmd_bone", None)
            nj = mmd.name_j if (mmd and mmd.name_j) else pb.name
            if nj == "頭" or pb.name in ("頭", "Head"):
                head_bn = pb.name
            if hip_bn is None and (nj in ("腰", "下半身") or pb.name in ("腰", "下半身", "Hips")):
                hip_bn = pb.name
            if l_ank_bn is None and (nj in ("左足首", "足首.L") or pb.name in ("左足首", "足首.L", "LeftFoot")):
                l_ank_bn = pb.name
            if r_ank_bn is None and (nj in ("右足首", "足首.R") or pb.name in ("右足首", "足首.R", "RightFoot")):
                r_ank_bn = pb.name
            if l_th_bn is None and (nj in ("左足", "足.L") or pb.name in ("左足", "足.L", "LeftUpLeg")):
                l_th_bn = pb.name
            if r_th_bn is None and (nj in ("右足", "足.R") or pb.name in ("右足", "足.R", "RightUpLeg")):
                r_th_bn = pb.name
            if any(tok in nj for tok in major_tokens) and "捩" not in nj and "指" not in nj and "ＩＫ" not in nj:
                track_bns.append(pb.name)
        head_fwd_local = None
        if head_bn and head_bn in arm.data.bones:
            head_fwd_local = (arm.data.bones[head_bn].matrix_local.to_3x3().inverted() @ Vector((0.0, -1.0, 0.0))).normalized()
        states[name] = {
            "entry": ce,
            "cache": {},
            "track_bns": track_bns,
            "upper_bns": [bn for bn in track_bns if not any(k in bn for k in ("足", "ひざ", "足首", "つま先", "Leg", "Foot"))],
            "head_bn": head_bn,
            "head_fwd_local": head_fwd_local,
            "hip_bn": hip_bn,
            "l_ank_bn": l_ank_bn,
            "r_ank_bn": r_ank_bn,
            "l_th_bn": l_th_bn,
            "r_th_bn": r_th_bn,
            "prev_fr": None,
            "prev_pos": None,
            "prev_vel": None,
            "prev_quats": None,
            "prev_l_ank": None,
            "prev_r_ank": None,
            "prev_l_cl": None,
            "prev_r_cl": None,
            "prev_ank_fr": None,
            "checked": 0,
            "worst_l": (99.0, 0, ""),
            "worst_r": (99.0, 0, ""),
            "worst_float": (-99.0, 0),
            "worst_body": (99.0, 0, ""),
            "worst_hair": (99.0, 0, ""),
            "worst_seated_pelvis": (-99.0, 0),
            "max_sky_pitch": (-99.0, 0),
            "max_foot_slide": (0.0, 0, ""),
            "max_walk_thigh": (0.0, 0, ""),
            "foot_slides": [],
            "marching_hits": [],
            "seated_float_hits": [],
            "rest_hover_run": [None, 0.0],
            "rest_hover_spans": [],
            "sky_run": [None, 0.0, 0.0],
            "sky_violations": [],
            "intentional_contacts": [],
            "l_clips": [],
            "r_clips": [],
            "float_hits": [],
            "body_clips": [],
            "hair_clips": [],
            "obs_hits": [],
            "vz_spikes": [],
            "bone_snaps": [],
            "root_snaps": [],
            "stare_run": [None, 0.0],
            "stare_violations": [],
            "frozen_run": [None, 0.0],
            "frozen_spans": [],
            "finale_hip_z": [],
            "shaders": audit_character_material_shaders(ce["mesh"]),
        }

    pair_hits: list[dict] = []
    min_pair_sep = 999.0

    # Flatten frame list
    frames: list[int] = []
    for a, b in frame_ranges:
        frames.extend(range(int(a), int(b) + 1, max(1, int(step))))

    for f_idx, fr in enumerate(frames):
        scene.frame_set(fr)
        t = (fr - 1) / float(fps)
        in_calm = _in_wins(t, calm_wins)
        dg = bpy.context.evaluated_depsgraph_get()

        # Pre-collect visible characters & active hero head position on this frame
        vis_positions: list[tuple[str, float, float, float]] = []
        hero_head_pos = None

        # Precompute dynamic step world bboxes ONCE per frame
        vis_dyn_surfs = []
        for o in dyn_surfs:
            if o.hide_render:
                continue
            mid = o.data.as_pointer()
            if mid not in dyn_mesh_bvhs:
                continue
            mw = o.matrix_world.copy()
            cs = [mw @ Vector(c) for c in o.bound_box]
            bb = (min(c.x for c in cs), max(c.x for c in cs), min(c.y for c in cs), max(c.y for c in cs))
            vis_dyn_surfs.append((o, dyn_mesh_bvhs[mid], mw, mw.inverted(), bb))

        # Pass A: positions + hero head pos
        for name, st in states.items():
            r = st["entry"]["root"]
            m = st["entry"]["mesh"]
            a = st["entry"]["arm"]
            if r.hide_render or m.hide_render or a.hide_render:
                continue
            p = r.matrix_world.translation
            vis_positions.append((name, float(p.x), float(p.y), float(p.z)))
            if hero_head_pos is None and name in hero_set:
                ea = a.evaluated_get(dg)
                if st["head_bn"] and st["head_bn"] in ea.pose.bones:
                    hero_head_pos = (ea.matrix_world @ ea.pose.bones[st["head_bn"]].matrix).translation.copy()
                else:
                    hero_head_pos = p + Vector((0.0, 0.0, 1.35))

        # Pairwise collision check on this frame
        for i in range(len(vis_positions)):
            n1, x1, y1, z1 = vis_positions[i]
            for j in range(i + 1, len(vis_positions)):
                n2, x2, y2, z2 = vis_positions[j]
                if abs(z1 - z2) > 1.25:
                    continue
                d = math.hypot(x1 - x2, y1 - y2)
                if d < min_pair_sep:
                    min_pair_sep = d
                if d < min_pair_sep_m:
                    pair_hits.append({"frame": fr, "sec": round(t, 2), "a": n1, "b": n2, "dist_cm": round(d * 100.0, 1)})

        # Pass B: per-character mesh, pose-snap, frozen, NPC gaze checks
        for name, st in states.items():
            ce = st["entry"]
            r, a, m, ex = ce["root"], ce["arm"], ce["mesh"], ce.get("extras") or []
            if r.hide_render or m.hide_render or a.hide_render:
                # Close open stare/frozen runs
                if st["stare_run"][0] is not None and st["stare_run"][1] >= max_calm_stare_sec:
                    st["stare_violations"].append({"npc": name, "start_sec": round(st["stare_run"][0], 2), "dur_sec": round(st["stare_run"][1], 2)})
                st["stare_run"][0], st["stare_run"][1] = None, 0.0
                if st["frozen_run"][0] is not None and st["frozen_run"][1] >= frozen_statue_sec:
                    st["frozen_spans"].append((round(st["frozen_run"][0], 2), round(st["frozen_run"][0] + st["frozen_run"][1], 2)))
                st["frozen_run"][0], st["frozen_run"][1] = None, 0.0
                if st["sky_run"][0] is not None and st["sky_run"][1] >= max_sky_stare_sec:
                    st["sky_violations"].append({"npc": name, "start_sec": round(st["sky_run"][0], 2), "dur_sec": round(st["sky_run"][1], 2), "max_deg": round(st["sky_run"][2], 1)})
                st["sky_run"][0], st["sky_run"][1], st["sky_run"][2] = None, 0.0, 0.0
                if st["rest_hover_run"][0] is not None and st["rest_hover_run"][1] >= max_rest_foot_hover_sec:
                    st["rest_hover_spans"].append((round(st["rest_hover_run"][0], 2), round(st["rest_hover_run"][0] + st["rest_hover_run"][1], 2)))
                st["rest_hover_run"][0], st["rest_hover_run"][1] = None, 0.0
                st["prev_fr"] = None
                st["prev_pos"] = None
                st["prev_vel"] = None
                st["prev_quats"] = None
                st["prev_l_ank"] = None
                st["prev_r_ank"] = None
                st["prev_l_cl"] = None
                st["prev_r_cl"] = None
                st["prev_ank_fr"] = None
                continue

            st["checked"] += 1
            cur_p = r.matrix_world.translation.copy()
            rx_c, ry_c, rz_c = float(cur_p.x), float(cur_p.y), float(cur_p.z)
            air_w = ce.get("airborne_windows") or []
            seat_w = ce.get("seated_windows") or []
            floor_rest_w = ce.get("floor_rest_windows") or []
            dance_w = ce.get("dance_windows") or []
            allowed_contacts = ce.get("allowed_contacts") or []
            allowed_obstacles = tuple(ce.get("allowed_obstacles") or ())
            carrier_vel_fn = ce.get("carrier_vel_fn")
            is_cut = (fr in cuts) or (st["prev_fr"] is None) or any(c in cuts for c in range(st["prev_fr"] + 1, fr + 1))

            # Pose snaps, root jumps (distinguishing real teleports from smooth gravity slides), root-Z velocity, frozen-mannequin check
            cur_quats = {bn: a.pose.bones[bn].rotation_quaternion.normalized() for bn in st["track_bns"]}
            spd_xy = 0.0
            cur_vel = None
            if not is_cut and st["prev_pos"] is not None and st["prev_quats"] is not None:
                dt_f = (fr - st["prev_fr"]) / float(fps)
                if dt_f > 0.0:
                    dp = cur_p - st["prev_pos"]
                    cur_vel = dp / dt_f
                    jump_cm = dp.length * 100.0
                    spd_3d = dp.length / dt_f
                    dv_mps = (cur_vel - st["prev_vel"]).length if st["prev_vel"] is not None else 0.0
                    # Flag true teleports: extreme instantaneous speed (>5.8 m/s) OR sudden velocity discontinuity (>4.5 m/s)
                    if (spd_3d > 5.8) or (st["prev_vel"] is not None and dv_mps > 4.5 and jump_cm > max_root_jump_cm):
                        st["root_snaps"].append((fr, round(t, 2), round(jump_cm, 2)))
                    spd_xy = math.hypot(rx_c - float(st["prev_pos"].x), ry_c - float(st["prev_pos"].y)) / dt_f
                    if not _in_wins(t, air_w):
                        vz = abs(rz_c - float(st["prev_pos"].z)) / dt_f
                        if vz > max_root_vz_mps:
                            st["vz_spikes"].append((fr, round(t, 2), round(vz, 2)))
                    worst_deg = 0.0
                    worst_bn = ""
                    tot_dps = 0.0
                    seated_now = _in_wins(t, seat_w)
                    life_bns = st["upper_bns"] if (seated_now and st["upper_bns"]) else st["track_bns"]
                    life_set = set(life_bns)
                    for bn in st["track_bns"]:
                        dot = min(1.0, abs(float(st["prev_quats"][bn].dot(cur_quats[bn]))))
                        deg = math.degrees(2.0 * math.acos(dot))
                        if bn in life_set:
                            tot_dps += deg / dt_f
                        if deg > worst_deg:
                            worst_deg = deg
                            worst_bn = bn
                    if worst_deg > max_bone_deg * max(1.0, (fr - st["prev_fr"]) * 0.90):
                        st["bone_snaps"].append((fr, round(t, 2), worst_bn, round(worst_deg, 1)))
                    mean_dps = tot_dps / max(1, len(life_bns))
                    if mean_dps < 2.0 and spd_xy < 0.05:
                        if st["frozen_run"][0] is None:
                            st["frozen_run"][0] = t
                            st["frozen_run"][1] = dt_f
                        else:
                            st["frozen_run"][1] += dt_f
                    else:
                        if st["frozen_run"][0] is not None and st["frozen_run"][1] >= frozen_statue_sec:
                            st["frozen_spans"].append((round(st["frozen_run"][0], 2), round(t, 2)))
                        st["frozen_run"][0], st["frozen_run"][1] = None, 0.0
            else:
                st["frozen_run"][0], st["frozen_run"][1] = None, 0.0
                st["prev_l_ank"] = None
                st["prev_r_ank"] = None
                st["prev_l_cl"] = None
                st["prev_r_cl"] = None
                st["prev_ank_fr"] = None

            st["prev_fr"] = fr
            st["prev_pos"] = cur_p
            st["prev_vel"] = cur_vel
            st["prev_quats"] = cur_quats

            # NPC calm-window stationary stare (3D + horizontal XY), sky-staring head pitch, & Beat 8 dance check
            if name not in hero_set:
                ea = a.evaluated_get(dg)
                # Track Beat 8 hip bounce ONLY when stationary/dancing in place (spd_xy < 0.45 m/s) so natural
                # walking stride vertical bob (~6-8.5cm at 1.1 m/s) is never misflagged as dancing!
                if finale_start_sec is not None and t >= finale_start_sec and spd_xy < 0.45 and st["hip_bn"] and st["hip_bn"] in ea.pose.bones:
                    hp = ea.matrix_world @ ea.pose.bones[st["hip_bn"]].head
                    st["finale_hip_z"].append(float(hp.z))
                is_staring = False
                is_sky_staring = False
                pitch_up_deg = 0.0
                if st["head_bn"] and st["head_bn"] in ea.pose.bones and st["head_fwd_local"] is not None:
                    hmw = ea.matrix_world @ ea.pose.bones[st["head_bn"]].matrix
                    nh_pos = hmw.translation
                    nh_fwd = (hmw.to_3x3() @ st["head_fwd_local"]).normalized()
                    pitch_up_deg = math.degrees(math.asin(max(-1.0, min(1.0, float(nh_fwd.z)))))
                    if pitch_up_deg > st["max_sky_pitch"][0]:
                        st["max_sky_pitch"] = (pitch_up_deg, fr)
                    if pitch_up_deg > max_sky_pitch_deg:
                        is_sky_staring = True
                    if in_calm and hero_head_pos is not None and spd_xy < stationary_speed_mps:
                        to_h = hero_head_pos - nh_pos
                        dist = float(to_h.length)
                        if 0.35 < dist < stare_max_dist_m:
                            dot3 = float(nh_fwd.dot(to_h.normalized()))
                            h_len = math.hypot(float(to_h.x), float(to_h.y))
                            f_len = math.hypot(float(nh_fwd.x), float(nh_fwd.y))
                            dot_xy = (
                                (float(nh_fwd.x) * float(to_h.x) + float(nh_fwd.y) * float(to_h.y)) / (h_len * f_len)
                                if (h_len > 0.35 and f_len > 0.25)
                                else 0.0
                            )
                            head_pitch_ok = (float(nh_fwd.z) > -0.22) or (float(to_h.z) < -0.50)
                            if dot3 >= stare_dot_thresh or (head_pitch_ok and dot_xy >= 0.90 and abs(float(to_h.z)) / max(0.35, h_len) < 0.75):
                                is_staring = True
                sr = st["stare_run"]
                if is_staring:
                    if sr[0] is None:
                        sr[0], sr[1] = t, dt_step
                    else:
                        sr[1] += dt_step
                else:
                    if sr[0] is not None and sr[1] >= max_calm_stare_sec:
                        st["stare_violations"].append({"npc": name, "start_sec": round(sr[0], 2), "dur_sec": round(sr[1], 2)})
                    sr[0], sr[1] = None, 0.0

                skr = st["sky_run"]
                if is_sky_staring:
                    if skr[0] is None:
                        skr[0], skr[1], skr[2] = t, dt_step, pitch_up_deg
                    else:
                        skr[1] += dt_step
                        if pitch_up_deg > skr[2]:
                            skr[2] = pitch_up_deg
                else:
                    if skr[0] is not None and skr[1] >= max_sky_stare_sec:
                        st["sky_violations"].append({"npc": name, "start_sec": round(skr[0], 2), "dur_sec": round(skr[1], 2), "max_deg": round(skr[2], 1)})
                    skr[0], skr[1], skr[2] = None, 0.0, 0.0

            # Real-mesh surface & obstacle clearance check
            # (Hero audited every stepped frame; NPCs audited every `eff_npc_stride` stepped frames — 100% at step=1!)
            if (name not in hero_set) and (f_idx % eff_npc_stride != 0):
                continue

            active_surfs = [
                e for e in static_bvh_cache
                if (not e[0].hide_render) and (e[4][0] - 1.3 <= rx_c <= e[4][1] + 1.3) and (e[4][2] - 1.3 <= ry_c <= e[4][3] + 1.3)
            ]
            for e in vis_dyn_surfs:
                if (e[4][0] - 1.3 <= rx_c <= e[4][1] + 1.3) and (e[4][2] - 1.3 <= ry_c <= e[4][3] + 1.3):
                    active_surfs.append(e)

            l_arr, r_arr, body_arr, hair_arr = _eval_character_parts_cached(m, ex, st["cache"])

            def _min_cl(arr: np.ndarray, band_m: float, max_pts: int) -> tuple[float, str]:
                sub = _select_lowest_band(arr, band_m=band_m, max_pts=max_pts)
                mc, mn = 99.0, ""
                for row in sub:
                    px, py, pz = float(row[0]), float(row[1]), float(row[2])
                    sz, sn = _query_real_surface_z(px, py, pz, active_surfs)
                    cl = pz - sz
                    if cl < mc:
                        mc, mn = cl, sn
                return mc, mn

            cl_l, sn_l = _min_cl(l_arr, 0.22, 96)
            cl_r, sn_r = _min_cl(r_arr, 0.22, 96)
            cl_b, sn_b = _min_cl(body_arr, 0.35, 80)
            cl_h, sn_h = _min_cl(hair_arr, 0.35, 64)

            def _is_allowed_contact(side_tag: str, surf_name: str) -> bool:
                for t0_a, t1_a, s_a, tok_a in allowed_contacts:
                    if t0_a <= t <= t1_a and (s_a in (side_tag, "BOTH")) and (tok_a in surf_name):
                        return True
                return False

            if cl_l < foot_clip_tol_m:
                if _is_allowed_contact("L", sn_l):
                    st["intentional_contacts"].append((fr, round(t, 2), "L", round(cl_l * 100.0, 2), sn_l))
                else:
                    if cl_l < st["worst_l"][0]:
                        st["worst_l"] = (cl_l, fr, sn_l)
                    st["l_clips"].append((fr, round(t, 2), round(cl_l * 100.0, 2), sn_l))
            elif cl_l < st["worst_l"][0]:
                st["worst_l"] = (cl_l, fr, sn_l)

            if cl_r < foot_clip_tol_m:
                if _is_allowed_contact("R", sn_r):
                    st["intentional_contacts"].append((fr, round(t, 2), "R", round(cl_r * 100.0, 2), sn_r))
                else:
                    if cl_r < st["worst_r"][0]:
                        st["worst_r"] = (cl_r, fr, sn_r)
                    st["r_clips"].append((fr, round(t, 2), round(cl_r * 100.0, 2), sn_r))
            elif cl_r < st["worst_r"][0]:
                st["worst_r"] = (cl_r, fr, sn_r)

            if cl_b < st["worst_body"][0]:
                st["worst_body"] = (cl_b, fr, sn_b)
            if cl_h < st["worst_hair"][0]:
                st["worst_hair"] = (cl_h, fr, sn_h)

            if cl_b < body_clip_tol_m:
                st["body_clips"].append((fr, round(t, 2), round(cl_b * 100.0, 2), sn_b))
            if cl_h < hair_clip_tol_m:
                st["hair_clips"].append((fr, round(t, 2), round(cl_h * 100.0, 2), sn_h))

            # Gait naturalness metrics: grounded sole-contact foot-slide speed & forward marching knee-lift detector!
            ea_g = a.evaluated_get(dg)
            cur_l_ank = (ea_g.matrix_world @ ea_g.pose.bones[st["l_ank_bn"]].head).copy() if (st["l_ank_bn"] and st["l_ank_bn"] in ea_g.pose.bones) else None
            cur_r_ank = (ea_g.matrix_world @ ea_g.pose.bones[st["r_ank_bn"]].head).copy() if (st["r_ank_bn"] and st["r_ank_bn"] in ea_g.pose.bones) else None
            # Track lowest actual sole vertex XY (stable during heel-to-toe roll!) when available
            cur_l_sole = Vector(l_arr[int(np.argmin(l_arr[:, 2]))].tolist()) if len(l_arr) else cur_l_ank
            cur_r_sole = Vector(r_arr[int(np.argmin(r_arr[:, 2]))].tolist()) if len(r_arr) else cur_r_ank
            if (not is_cut) and st["prev_ank_fr"] is not None and (not _in_wins(t, air_w)) and (not _in_wins(t, seat_w)):
                dt_a = (fr - st["prev_ank_fr"]) / float(fps)
                if dt_a > 0.0:
                    cvx, cvy = carrier_vel_fn(t, rx_c, ry_c) if carrier_vel_fn is not None else (0.0, 0.0)
                    for s_tag, cur_a, prev_a, cl_a, prev_cl in (
                        ("L", cur_l_sole, st["prev_l_ank"], cl_l, st["prev_l_cl"]),
                        ("R", cur_r_sole, st["prev_r_ank"], cl_r, st["prev_r_cl"]),
                    ):
                        # Require BOTH consecutive audited frames solidly planted (<8mm) so swing touchdown isn't miscounted!
                        if (
                            cur_a is not None
                            and prev_a is not None
                            and prev_cl is not None
                            and cl_a < 0.008
                            and prev_cl < 0.008
                        ):
                            vx_rel = (float(cur_a.x) - float(prev_a.x)) / dt_a - cvx
                            vy_rel = (float(cur_a.y) - float(prev_a.y)) / dt_a - cvy
                            sl_spd = math.hypot(vx_rel, vy_rel)
                            if sl_spd > st["max_foot_slide"][0]:
                                st["max_foot_slide"] = (sl_spd, fr, s_tag)
                            if sl_spd > max_foot_slide_mps:
                                st["foot_slides"].append((fr, round(t, 2), s_tag, round(sl_spd, 2)))
            st["prev_l_ank"] = cur_l_sole
            st["prev_r_ank"] = cur_r_sole
            st["prev_l_cl"] = cl_l
            st["prev_r_cl"] = cl_r
            st["prev_ank_fr"] = fr

            if spd_xy > 0.25 and (not _in_wins(t, air_w)) and (not _in_wins(t, seat_w)) and (not _in_wins(t, dance_w)):
                char_fwd_xy = (ea_g.matrix_world.to_3x3() @ Vector((0.0, -1.0, 0.0)))
                char_fwd_xy.z = 0.0
                if char_fwd_xy.length > 1e-4:
                    char_fwd_xy.normalize()
                for s_tag, th_bn in (("L", st["l_th_bn"]), ("R", st["r_th_bn"])):
                    if th_bn and th_bn in ea_g.pose.bones:
                        pb_t = ea_g.pose.bones[th_bn]
                        th_dir = ((ea_g.matrix_world @ pb_t.tail) - (ea_g.matrix_world @ pb_t.head)).normalized()
                        fwd_proj = max(0.0, float(th_dir.x * char_fwd_xy.x + th_dir.y * char_fwd_xy.y))
                        lift_deg = math.degrees(math.atan2(fwd_proj, max(1e-4, -float(th_dir.z))))
                        if lift_deg > st["max_walk_thigh"][0]:
                            st["max_walk_thigh"] = (lift_deg, fr, s_tag)
                        if lift_deg > max_walk_thigh_deg:
                            st["marching_hits"].append((fr, round(t, 2), s_tag, round(lift_deg, 1)))

            # Seated / floor-lying pelvis float & suspended-calves realism gate!
            if _in_wins(t, floor_rest_w) and len(body_arr) > 0 and st["hip_bn"] and st["hip_bn"] in ea_g.pose.bones:
                pelv_w = ea_g.matrix_world @ ea_g.pose.bones[st["hip_bn"]].head
                d2_p = (body_arr[:, 0] - float(pelv_w.x)) ** 2 + (body_arr[:, 1] - float(pelv_w.y)) ** 2
                near_p = body_arr[d2_p <= (0.24 * 0.24)]
                if len(near_p) > 0:
                    low_pz = float(near_p[:, 2].min())
                    surf_pz, _ = _query_real_surface_z(float(pelv_w.x), float(pelv_w.y), float(pelv_w.z), active_surfs)
                    pelv_gap = low_pz - surf_pz
                    if pelv_gap > st["worst_seated_pelvis"][0]:
                        st["worst_seated_pelvis"] = (pelv_gap, fr)
                    if pelv_gap > max_seated_pelvis_gap_m:
                        st["seated_float_hits"].append((fr, round(t, 2), round(pelv_gap * 100.0, 2)))
                dt_mesh_s = dt_step * (1 if name in hero_set else eff_npc_stride)
                rhr = st["rest_hover_run"]
                if max(cl_l, cl_r) > 0.22:
                    if rhr[0] is None:
                        rhr[0], rhr[1] = t, dt_mesh_s
                    else:
                        rhr[1] += dt_mesh_s
                else:
                    if rhr[0] is not None and rhr[1] >= max_rest_foot_hover_sec:
                        st["rest_hover_spans"].append((round(rhr[0], 2), round(rhr[0] + rhr[1], 2)))
                    rhr[0], rhr[1] = None, 0.0
            else:
                rhr = st["rest_hover_run"]
                if rhr[0] is not None and rhr[1] >= max_rest_foot_hover_sec:
                    st["rest_hover_spans"].append((round(rhr[0], 2), round(rhr[0] + rhr[1], 2)))
                rhr[0], rhr[1] = None, 0.0

            both_min = min(cl_l, cl_r)
            if not _in_wins(t, air_w) and not _in_wins(t, seat_w):
                if both_min < 50.0 and both_min > st["worst_float"][0]:
                    st["worst_float"] = (both_min, fr)
                if both_min < 50.0 and both_min > both_feet_float_tol_m:
                    st["float_hits"].append((fr, round(t, 2), round(cl_l * 100.0, 2), round(cl_r * 100.0, 2)))

            # Volumetric + thin-wall/glass pass-through obstacle collision audit (runs on ALL characters including seated,
            # excluding only explicit `allowed_obstacles` like MallBench for bench-sitters!)
            if obs_bvh_cache:
                s_parts = []
                if len(l_arr):
                    s_parts.append(l_arr[::6])
                if len(r_arr):
                    s_parts.append(r_arr[::6])
                if len(body_arr):
                    s_parts.append(body_arr[::16])
                if len(hair_arr):
                    s_parts.append(hair_arr[::16])
                sample_np = np.concatenate(s_parts, axis=0) if s_parts else np.empty((0, 3), dtype=np.float32)

                # Core anchor + mesh extreme points for segment raycast pass-through check (catches 2cm glass slices!)
                if st["hip_bn"] and st["hip_bn"] in ea_g.pose.bones:
                    p_core = (ea_g.matrix_world @ ea_g.pose.bones[st["hip_bn"]].head).copy()
                else:
                    p_core = Vector((rx_c, ry_c, rz_c + 0.88))
                ext_pts: list[Vector] = []
                for arr_e in (body_arr, hair_arr, l_arr, r_arr):
                    if len(arr_e) == 0:
                        continue
                    for ax_i in (0, 1, 2):
                        ext_pts.append(Vector(arr_e[int(np.argmin(arr_e[:, ax_i]))].tolist()))
                        ext_pts.append(Vector(arr_e[int(np.argmax(arr_e[:, ax_i]))].tolist()))

                if len(sample_np):
                    for o, bvh, mw_o, mwi, (x0, x1, y0, y1, z0, z1), min_dim in obs_bvh_cache:
                        if o.hide_render:
                            continue
                        if allowed_obstacles and any(tok in o.name for tok in allowed_obstacles):
                            continue
                        if _in_wins(t, seat_w) and not allowed_obstacles:
                            continue
                        if rx_c < x0 - 1.55 or rx_c > x1 + 1.55 or ry_c < y0 - 1.55 or ry_c > y1 + 1.55:
                            continue
                        eff_tol = min(obstacle_pen_tol_m, max(0.005, 0.35 * min_dim))
                        hit_recorded = False
                        mask = (
                            (sample_np[:, 0] >= x0) & (sample_np[:, 0] <= x1)
                            & (sample_np[:, 1] >= y0) & (sample_np[:, 1] <= y1)
                            & (sample_np[:, 2] >= z0) & (sample_np[:, 2] <= z1)
                        )
                        if mask.any():
                            max_pen = 0.0
                            for row in sample_np[mask]:
                                pl = mwi @ Vector((float(row[0]), float(row[1]), float(row[2])))
                                loc, nrm, _idx, dist = bvh.find_nearest(pl, 0.08)
                                if loc is not None and nrm is not None and (pl - loc).dot(nrm) < -eff_tol:
                                    if dist > max_pen:
                                        max_pen = float(dist)
                            if max_pen > eff_tol:
                                st["obs_hits"].append((fr, round(t, 2), o.name, round(max_pen * 100.0, 2)))
                                hit_recorded = True
                        if not hit_recorded and ext_pts:
                            # Segment pass-through check: catches limbs/tails/hair slicing completely through thin glass!
                            max_over = 0.0
                            pc_l = mwi @ p_core
                            for pe in ext_pts:
                                if (
                                    max(min(p_core.x, pe.x), x0) > min(max(p_core.x, pe.x), x1)
                                    or max(min(p_core.y, pe.y), y0) > min(max(p_core.y, pe.y), y1)
                                    or max(min(p_core.z, pe.z), z0) > min(max(p_core.z, pe.z), z1)
                                ):
                                    continue
                                pe_l = mwi @ pe
                                dv = pe_l - pc_l
                                slen = float(dv.length)
                                if slen < 0.08:
                                    continue
                                loc, _nrm, _idx, _hd = bvh.ray_cast(pc_l, dv / slen, slen - 0.020)
                                if loc is not None:
                                    hit_w = mw_o @ loc
                                    over_m = float((pe - hit_w).length)
                                    if over_m > max_over:
                                        max_over = over_m
                            if max_over > 0.030:
                                st["obs_hits"].append((fr, round(t, 2), f"{o.name}:PASSTHROUGH", round(max_over * 100.0, 2)))

        if (f_idx + 1) % 300 == 0:
            print(f"  [single_pass] audited {f_idx + 1}/{len(frames)} frames (t={t:.1f}s)...", flush=True)

    # Flush trailing stare/frozen/sky/hover runs & assemble report
    char_reports = {}
    all_stares = []
    all_sky_stares = []
    finale_dance_flags = []
    for name, st in states.items():
        if st["stare_run"][0] is not None and st["stare_run"][1] >= max_calm_stare_sec:
            st["stare_violations"].append({"npc": name, "start_sec": round(st["stare_run"][0], 2), "dur_sec": round(st["stare_run"][1], 2)})
        if st["sky_run"][0] is not None and st["sky_run"][1] >= max_sky_stare_sec:
            st["sky_violations"].append({"npc": name, "start_sec": round(st["sky_run"][0], 2), "dur_sec": round(st["sky_run"][1], 2), "max_deg": round(st["sky_run"][2], 1)})
        if st["frozen_run"][0] is not None and st["frozen_run"][1] >= frozen_statue_sec:
            st["frozen_spans"].append((round(st["frozen_run"][0], 2), round(st["frozen_run"][0] + st["frozen_run"][1], 2)))
        if st["rest_hover_run"][0] is not None and st["rest_hover_run"][1] >= max_rest_foot_hover_sec:
            st["rest_hover_spans"].append((round(st["rest_hover_run"][0], 2), round(st["rest_hover_run"][0] + st["rest_hover_run"][1], 2)))
        all_stares.extend(st["stare_violations"])
        all_sky_stares.extend(st["sky_violations"])
        if finale_start_sec is not None and len(st["finale_hip_z"]) >= 6:
            span = max(st["finale_hip_z"]) - min(st["finale_hip_z"])
            if span > finale_max_hip_bounce_m:
                finale_dance_flags.append({"npc": name, "hip_z_span_cm": round(span * 100.0, 2)})

        rm_ok = (
            len(st["l_clips"]) == 0
            and len(st["r_clips"]) == 0
            and len(st["float_hits"]) == 0
            and len(st["seated_float_hits"]) == 0
            and len(st["rest_hover_spans"]) == 0
            and len(st["body_clips"]) == 0
            and len(st["hair_clips"]) == 0
            and len(st["obs_hits"]) == 0
            and len(st["vz_spikes"]) == 0
            and len(st["marching_hits"]) == 0
        )
        char_reports[name] = {
            "ok": rm_ok and len(st["bone_snaps"]) == 0 and len(st["root_snaps"]) == 0 and len(st["frozen_spans"]) == 0 and len(st["sky_violations"]) == 0,
            "frames_checked": st["checked"],
            "shaders_ok": st["shaders"]["ok"],
            "worst_L_cm": round(st["worst_l"][0] * 100.0, 2) if st["worst_l"][1] else None,
            "worst_L_frame": st["worst_l"][1],
            "worst_L_surf": st["worst_l"][2],
            "worst_R_cm": round(st["worst_r"][0] * 100.0, 2) if st["worst_r"][1] else None,
            "worst_R_frame": st["worst_r"][1],
            "worst_R_surf": st["worst_r"][2],
            "worst_float_cm": round(st["worst_float"][0] * 100.0, 2) if st["worst_float"][1] else None,
            "worst_float_frame": st["worst_float"][1],
            "worst_seated_pelvis_cm": round(st["worst_seated_pelvis"][0] * 100.0, 2) if st["worst_seated_pelvis"][1] else None,
            "worst_seated_pelvis_frame": st["worst_seated_pelvis"][1],
            "worst_body_cm": round(st["worst_body"][0] * 100.0, 2) if st["worst_body"][1] else None,
            "worst_body_frame": st["worst_body"][1],
            "worst_hair_cm": round(st["worst_hair"][0] * 100.0, 2) if st["worst_hair"][1] else None,
            "worst_hair_frame": st["worst_hair"][1],
            "max_sky_pitch_deg": round(st["max_sky_pitch"][0], 1) if st["max_sky_pitch"][1] else 0.0,
            "L_clip_count": len(st["l_clips"]),
            "R_clip_count": len(st["r_clips"]),
            "float_count": len(st["float_hits"]),
            "seated_float_count": len(st["seated_float_hits"]),
            "rest_hover_spans": st["rest_hover_spans"],
            "body_clip_count": len(st["body_clips"]),
            "hair_clip_count": len(st["hair_clips"]),
            "obs_hit_count": len(st["obs_hits"]),
            "vz_spike_count": len(st["vz_spikes"]),
            "bone_snap_count": len(st["bone_snaps"]),
            "root_snap_count": len(st["root_snaps"]),
            "frozen_spans": st["frozen_spans"],
            "sky_stare_count": len(st["sky_violations"]),
            "max_foot_slide_mps": round(st["max_foot_slide"][0], 2) if st["max_foot_slide"][1] else 0.0,
            "foot_slide_count": len(st["foot_slides"]),
            "max_walk_thigh_deg": round(st["max_walk_thigh"][0], 1) if st["max_walk_thigh"][1] else 0.0,
            "marching_count": len(st["marching_hits"]),
            "intentional_contact_count": len(st["intentional_contacts"]),
            "L_clip_sample": st["l_clips"][:8],
            "R_clip_sample": st["r_clips"][:8],
            "float_sample": st["float_hits"][:8],
            "seated_float_sample": st["seated_float_hits"][:8],
            "body_clip_sample": st["body_clips"][:8],
            "hair_clip_sample": st["hair_clips"][:8],
            "obs_sample": st["obs_hits"][:8],
            "vz_sample": st["vz_spikes"][:8],
            "bone_snap_sample": st["bone_snaps"][:8],
            "root_snap_sample": st["root_snaps"][:8],
            "foot_slide_sample": st["foot_slides"][:8],
            "marching_sample": st["marching_hits"][:8],
            "sky_stare_sample": st["sky_violations"][:8],
            "intentional_contact_sample": st["intentional_contacts"][:6],
        }

    return {
        "ok": all(c["ok"] for c in char_reports.values()) and len(pair_hits) == 0 and len(all_stares) == 0 and len(all_sky_stares) == 0 and len(finale_dance_flags) == 0,
        "characters": char_reports,
        "pair_collisions": {
            "ok": len(pair_hits) == 0,
            "min_pair_sep_cm": round(min_pair_sep * 100.0, 1) if min_pair_sep < 900.0 else None,
            "hit_count": len(pair_hits),
            "sample_hits": pair_hits[:15],
        },
        "npc_behavior": {
            "ok": len(all_stares) == 0 and len(all_sky_stares) == 0 and len(finale_dance_flags) == 0,
            "calm_stare_count": len(all_stares),
            "calm_stare_violations": all_stares,
            "sky_stare_count": len(all_sky_stares),
            "sky_stare_violations": all_sky_stares,
            "finale_dance_flags": finale_dance_flags,
        },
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


def audit_character_scene_collisions(
    scene,
    mesh_obj,
    arm_obj,
    obstacle_objs: list,
    frame_start: int,
    frame_end: int,
    *,
    fps: int = 30,
    step: int = 3,
    penetration_tol_m: float = 0.015,
) -> dict:
    """Detect real 3D limb/body penetrations into scene obstacles (glass balustrades, walls, pillars, benches) via BVHTree."""
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    deps = bpy.context.evaluated_depsgraph_get()
    obs_trees: list[tuple[str, BVHTree, object, object]] = []
    for o in obstacle_objs:
        if o is None or o.type != "MESH" or o.hide_render:
            continue
        bvh = BVHTree.FromObject(o, deps)
        mw = o.matrix_world.copy()
        obs_trees.append((o.name, bvh, mw, mw.inverted()))

    check_bones = (
        "左足首", "右足首", "左ひざ", "右ひざ", "左手首", "右手首",
        "左ひじ", "右ひじ", "左肩", "右肩", "腰", "上半身2", "頭",
    )
    hits: list[dict] = []
    for fr in range(int(frame_start), int(frame_end) + 1, max(1, int(step))):
        scene.frame_set(fr)
        if mesh_obj.hide_render:
            continue
        deps = bpy.context.evaluated_depsgraph_get()
        ea = arm_obj.evaluated_get(deps)
        t = (fr - 1) / float(fps)
        for jn in check_bones:
            pb = ea.pose.bones.get(jn)
            if pb is None:
                for b in ea.pose.bones:
                    if getattr(getattr(b, "mmd_bone", None), "name_j", "") == jn:
                        pb = b
                        break
            if pb is None:
                continue
            pw = ea.matrix_world @ pb.head
            for oname, bvh, mw, mw_inv in obs_trees:
                pl = mw_inv @ pw
                loc, nrm, _idx, dist = bvh.find_nearest(pl, 0.08)
                if loc is None:
                    continue
                # Inside closed/thick mesh if vector from surface to point opposes outward face normal
                if (pl - loc).dot(nrm) < -penetration_tol_m:
                    hits.append({
                        "frame": fr,
                        "sec": round(t, 2),
                        "bone": jn,
                        "obstacle": oname,
                        "pen_cm": round(dist * 100.0, 2),
                    })
    return {
        "ok": len(hits) == 0,
        "character": mesh_obj.name,
        "hit_count": len(hits),
        "sample_hits": hits[:25],
    }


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
