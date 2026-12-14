"""Comprehensive Single-Pass Real-Mesh, Biomechanical, NPC-Behavior & Visual-Strip QA Runner for Episode 2 Fluid Edition.

Usage (inside Blender):
  tools\\blender\\blender.exe -b --python blender_studio/audit_fluid_episode.py -- ^
      --beats ALL --step 3 --out-dir build/invented-escalator-blender-fluid/qa_audit --render-qa
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

STUDIO_ROOT = Path(__file__).resolve().parent.parent
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))
EP_DIR = STUDIO_ROOT / "episodes" / "invented-escalator-blender"
if str(EP_DIR) not in sys.path:
    sys.path.insert(0, str(EP_DIR))

from blender_studio.scene_audit import (
    audit_coplanar_overlaps,
    audit_full_scene_single_pass,
    render_transition_strip,
)
from blender_studio.scene_setup import configure_eevee_studio, reset_scene
import blender_scene_fluid as bsf


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(description="Full Single-Pass Real-Mesh & Visual QA Auditor for Episode 2 Fluid Edition")
    p.add_argument("--beats", default="ALL", help="Comma-separated beat IDs (e.g. B1,B2,B3,B8) or ALL")
    p.add_argument("--step", type=int, default=3, help="Frame sampling stride for single-pass real-mesh audit")
    p.add_argument("--out-dir", default="build/invented-escalator-blender-fluid/qa_audit")
    p.add_argument("--render-qa", action="store_true", help="Render low-res QA MP4 clips & close-up diagnostic strips")
    p.add_argument("--qa-samples", type=int, default=8, help="Eevee TAA samples for fast QA renders")
    p.add_argument("--tag", default="v1", help="Tag prefix for QA video outputs")
    return p.parse_args(argv)


def _find_char_objs(prefix: str):
    root = bpy.data.objects.get(f"{prefix}_Root")
    arm = bpy.data.objects.get(f"{prefix}_Armature")
    mesh = bpy.data.objects.get(f"{prefix}_Mesh")
    if root is None or arm is None or mesh is None:
        print(f"[audit_fluid] WARNING: Missing expected objects for {prefix} (root={root}, arm={arm}, mesh={mesh})", flush=True)
        return None, None, None, []
    extras = [
        o for o in bpy.data.objects
        if o.type == "MESH" and (o.name == f"{prefix}_HighHeels" or (o.parent == arm and "HighHeels" in o.name))
    ]
    return root, arm, mesh, extras


def _collect_scene_surfaces_and_obstacles():
    """Gather REAL Blender scene meshes for ground/ramp/steps vs solid obstacles."""
    surface_tokens = (
        "LobbyFloor", "GroundFloorCollider", "UpperDeck", "UpperFloorCollider",
        "BackGalleryDeck", "TopAccessHatch", "RigidLandingEdge",
        "BeltSurface", "BeltBotApron", "BeltTopApron",
        "CombPlate", "CombBase", "CombYellow", "CombTooth", "CombBar", "GapWarn",
        "StepBody_", "StepCleats_", "StepSmooth_", "PitCover",
    )
    obstacle_tokens = (
        "MallCol_", "MallColBase_", "MallBench_", "FountainBasin", "FountainRim",
        "GlassRail", "BrassRail", "BackGalleryGlass", "BackGalleryRail",
        "BeltRail_", "BalGlass", "BalRail", "MallPalm_",
    )
    surfaces = []
    obstacles = []
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        nm = o.name
        if any(tok in nm for tok in surface_tokens):
            surfaces.append(o)
        if any(tok in nm for tok in obstacle_tokens):
            obstacles.append(o)
    return surfaces, obstacles


def _render_mp4_segment(scene, f0: int, f1: int, out_mp4: Path, fps: int = 30, cam_obj=None, w: int = 360, h: int = 640, samples: int = 8):
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    orig_cam = scene.camera
    if cam_obj is not None:
        scene.camera = cam_obj
    scene.render.resolution_x = w
    scene.render.resolution_y = h
    scene.render.resolution_percentage = 100
    scene.eevee.taa_render_samples = samples
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "MEDIUM"
    scene.render.filepath = str(out_mp4)
    scene.frame_start = f0
    scene.frame_end = f1
    bpy.ops.render.render(animation=True)
    scene.camera = orig_cam


def _make_diag_camera(scene, name: str, loc: tuple[float, float, float], target: tuple[float, float, float], lens: float = 35.0):
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens
    cam_obj = bpy.data.objects.new(name, cam_data)
    cam_obj.location = Vector(loc)
    scene.collection.objects.link(cam_obj)
    direction = Vector(target) - cam_obj.location
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return cam_obj


def main():
    t0_wall = time.time()
    args = _parse_args()
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = STUDIO_ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    tl_path = STUDIO_ROOT / "build" / "invented-escalator-blender-fluid" / "timeline.json"
    timeline = json.loads(tl_path.read_text(encoding="utf-8"))
    fps = 30
    dur = float(timeline.get("duration") or 161.095)
    total_f = int(math.ceil(dur * fps))
    beats_map = bsf.get_beats(timeline, fps)

    if args.beats.strip().upper() == "ALL":
        req_ranges = [(1, total_f)]
        sel_beats = list(beats_map.keys())
    else:
        sel_beats = [b.strip().upper() for b in args.beats.split(",") if b.strip()]
        req_ranges = []
        for bid in sel_beats:
            if bid not in beats_map:
                raise ValueError(f"Unknown beat {bid}; valid: {list(beats_map.keys())}")
            t0, t1 = beats_map[bid]
            f0 = max(1, int(round(t0 * fps)) + 1)
            f1 = total_f if t1 >= dur - 1e-3 else min(total_f, int(round(t1 * fps)))
            req_ranges.append((f0, f1))
        req_ranges.sort()

    scene = reset_scene(fps=fps)
    configure_eevee_studio(scene, mode="qa")
    scene.render.fps = fps
    bsf.build_scene(scene, timeline, fps=fps, mode="qa", render_ranges=None if args.beats.strip().upper() == "ALL" else req_ranges)
    print(f"[audit_fluid] Scene built in {time.time() - t0_wall:.1f}s", flush=True)

    cuts = bsf._compute_scene_cuts(timeline)
    t_b2, t_b3, t_b4, t_b5a, t_b5b, t_b5c, t_b6a, t_b6b, t_b6c, t_b7a, t_b7b, t_b8 = cuts
    cut_frames = {int(round(c * fps)) + 1 for c in cuts}
    t_pinch = bsf._find_phrase_sec(timeline, "right up until", (t_b7a + t_b7b) * 0.5, search_from=t_b7a + 2.5)
    t_pinch = bsf.clamp(t_pinch, t_b7a + 4.0, t_b7b - 7.10)
    t_bf_foot_hold_end = t_pinch + 1.20
    t_bf_face_arrive = t_bf_foot_hold_end + 0.30
    t_bf_face_end = t_bf_face_arrive + 0.90
    t_bf_pop = t_bf_face_end + 0.82
    t_bf_hop_end = t_bf_pop + 0.40 + 1.38
    t_bf_sit = t_bf_hop_end + 0.85  # Continuous knee-bend sit-down -> butt contact + settle bounce!

    t_b1_skid = bsf._find_phrase_sec(timeline, "heels lose grip", 16.18, search_from=5.0)
    t_b1_wipe = bsf._find_phrase_sec(timeline, "feet fly out", 17.82, search_from=10.0)
    t_b3_catch = bsf._find_phrase_sec(timeline, "catch a toe", 51.60, search_from=t_b3 + 4.0)

    surfaces, obstacles = _collect_scene_surfaces_and_obstacles()
    print(f"[audit_fluid] Collected {len(surfaces)} real surface meshes & {len(obstacles)} obstacle meshes", flush=True)

    ht_air_wins = [
        (t_b1_wipe - 0.1, t_b1_wipe + 2.8),
        (t_b3_catch - 0.2, t_b3_catch + 2.2),
    ]
    # Floor-rest windows (pelvis MUST sit flush <= 4.2cm on floor & feet MUST NOT hover >22cm for >=1.6s!)
    # End 0.02s before hard-cut frames (F_B2=752, F_B4=1820) so post-cut standing frames aren't audited as seated
    # while still keeping the final pre-cut frame (f1819=60.60s) inside seat_wins!
    ht_floor_rest_wins = [
        (t_b1_wipe + 3.5, t_b2 - 0.02),
        (t_b3_catch + 2.4, t_b4 - 0.02),
    ]
    ht_seat_wins = [
        (t_b1_wipe + 1.8, t_b2 - 0.02),
        (t_b3_catch + 1.0, t_b4 - 0.02),
    ]
    bf_air_wins = [(t_bf_pop - 0.04, t_bf_hop_end)]
    bf_seat_wins = [(t_bf_hop_end, t_b7b)]
    bf_floor_rest_wins = [(t_bf_sit + 0.20, t_b7b)]
    # Beat 7A intentionally wedges Hu Tao's bare right big toe +28mm UNDER GapWarnLip during the catch, foot-hold, face reaction & yanks!
    bf_allowed_contacts = [(t_pinch - 0.18, t_bf_pop + 0.08, "R", "GapWarn")]

    # Real moving carrier velocity for Hu Tao (moving rubber belt in Beat 1; moving steps in Beats 2-3 & 7B)
    belt_sx_approx = -2.46
    belt_vx_approx = bsf.V_BELT * math.cos(math.radians(21.0))

    def _ht_carrier_vel(t_s: float, rx_w: float, _ry_w: float) -> tuple[float, float]:
        if t_s < t_b2 and rx_w >= belt_sx_approx - 0.04:
            return (belt_vx_approx, 0.0)
        if t_b2 <= t_s < t_b3:
            return (bsf.V_ESC * 0.18 * math.cos(math.radians(30.0)), 0.0)
        return (0.0, 0.0)

    char_names = [
        "HuTao", "HuTaoBarefoot", "Belle", "Furina", "Yoimiya",
        "Burnice", "Amber", "Ellen", "March7th", "Anby", "SilverWolf",
    ]
    char_entries = []
    for cn in char_names:
        r, a, m, ex = _find_char_objs(cn)
        if r is not None and a is not None and m is not None:
            char_entries.append({
                "name": cn, "root": r, "arm": a, "mesh": m, "extras": ex,
                "airborne_windows": ht_air_wins if cn == "HuTao" else (bf_air_wins if cn == "HuTaoBarefoot" else []),
                "seated_windows": ht_seat_wins if cn == "HuTao" else (bf_seat_wins if cn == "HuTaoBarefoot" else ([(0.0, dur)] if cn == "SilverWolf" else [])),
                "floor_rest_windows": ht_floor_rest_wins if cn == "HuTao" else (bf_floor_rest_wins if cn == "HuTaoBarefoot" else []),
                "dance_windows": [(t_b8, dur)] if cn == "HuTao" else [],
                "allowed_contacts": bf_allowed_contacts if cn == "HuTaoBarefoot" else [],
                "allowed_obstacles": ["MallBench"] if cn == "SilverWolf" else [],
                "carrier_vel_fn": _ht_carrier_vel if cn == "HuTao" else None,
            })

    calm_windows = [
        (0.0, max(0.5, t_b1_wipe - 0.15)),         # Beat 1 before Hu Tao's feet actually fly out (ZERO premature turns/stares!)
        (t_b2, t_b3),                              # All of Beat 2 (normal escalator ride!)
        (t_b3, max(t_b3 + 0.5, t_b3_catch - 0.25)), # Beat 3 before toe catch
        (t_b4, t_b7a),                             # Beats 4..6C
        (t_b7a, max(t_b7a + 0.5, t_pinch - 0.20)), # Beat 7A before toe pinch
        (t_b7b, t_b8),                             # Beat 7B smooth comb plate
        (t_b8, dur),                               # Beat 8 Macarena solo finale (normal mall life!)
    ]

    t_aud0 = time.time()
    coplanar = audit_coplanar_overlaps(axes=("Y",))
    sp = audit_full_scene_single_pass(
        scene, char_entries, surfaces, obstacles, req_ranges,
        fps=fps, step=args.step, cut_frames=cut_frames,
        calm_windows=calm_windows, finale_start_sec=t_b8,
    )
    print(f"[audit_fluid] Single-pass audit finished in {time.time() - t_aud0:.1f}s!", flush=True)
    print(f"=== AUDIT SUMMARY ({args.tag}) | OVERALL OK={sp['ok'] and coplanar['ok']} | coplanar_overlaps={coplanar['overlap_count']} ===", flush=True)
    for cn, cr in sp["characters"].items():
        if cr["frames_checked"] == 0:
            continue
        print(
            f"  {cn:13s} ok={str(cr['ok']):5s} | L={str(cr['worst_L_cm']):>6s}cm(f{cr['worst_L_frame']:4d},{cr['worst_L_surf']}) "
            f"R={str(cr['worst_R_cm']):>6s}cm(f{cr['worst_R_frame']:4d},{cr['worst_R_surf']}) "
            f"flt={str(cr['worst_float_cm']):>5s}cm(f{cr['worst_float_frame']:4d}) "
            f"body={str(cr['worst_body_cm']):>6s}cm hair={str(cr['worst_hair_cm']):>6s}cm | "
            f"clips(L/R/B/H)={cr['L_clip_count']}/{cr['R_clip_count']}/{cr['body_clip_count']}/{cr['hair_clip_count']} "
            f"flt={cr['float_count']}/sflt={cr.get('seated_float_count', 0)}/hov={len(cr.get('rest_hover_spans', []))} "
            f"obs={cr['obs_hit_count']} vz={cr['vz_spike_count']} "
            f"snaps={cr['bone_snap_count']}/{cr['root_snap_count']} frz={len(cr['frozen_spans'])} "
            f"sky={cr.get('sky_stare_count', 0)}({cr.get('max_sky_pitch_deg', 0.0)}deg) "
            f"slide={cr.get('max_foot_slide_mps', 0.0)}m/s march={cr.get('marching_count', 0)}({cr.get('max_walk_thigh_deg', 0.0)}deg)",
            flush=True,
        )
    print(f"  PAIR COLLISIONS: ok={sp['pair_collisions']['ok']} min_sep={sp['pair_collisions']['min_pair_sep_cm']}cm hits={sp['pair_collisions']['hit_count']}", flush=True)
    print(
        f"  NPC BEHAVIOR:    ok={sp['npc_behavior']['ok']} calm_stares={sp['npc_behavior']['calm_stare_count']} "
        f"sky_stares={sp['npc_behavior'].get('sky_stare_count', 0)} finale_dance={len(sp['npc_behavior']['finale_dance_flags'])}",
        flush=True,
    )
    for sv in sp["npc_behavior"]["calm_stare_violations"]:
        print(f"     STARE:        {sv}", flush=True)
    for sk in sp["npc_behavior"].get("sky_stare_violations", []):
        print(f"     SKY_STARE:    {sk}", flush=True)
    for df in sp["npc_behavior"]["finale_dance_flags"]:
        print(f"     FINALE_DANCE: {df}", flush=True)

    full_rep = {"tag": args.tag, "beats": sel_beats, "coplanar": coplanar, **sp}
    rep_path = out_dir / f"audit_report_{args.tag}.json"
    rep_path.write_text(json.dumps(full_rep, indent=2), encoding="utf-8")
    print(f"[audit_fluid] Saved report -> {rep_path}", flush=True)

    if args.render_qa:
        tag = args.tag
        if "B1" in sel_beats or args.beats.strip().upper() == "ALL":
            _render_mp4_segment(scene, 1, int(4.6 * fps), out_dir / f"qa_{tag}_b1_board.mp4", fps=fps, samples=args.qa_samples)
            render_transition_strip(out_dir / f"qa_{tag}_b1_board.mp4", out_dir / f"strip_{tag}_b1_board.png", 1.0, 3.8, strip_fps=6.0, cols=6, tile_w=240)
            cam_ramp = _make_diag_camera(scene, "DiagCam_RampSide", (-1.90, -2.85, 0.55), (-2.25, 0.0, 0.42), lens=38.0)
            _render_mp4_segment(scene, int(1.2 * fps), int(3.8 * fps), out_dir / f"qa_{tag}_b1_ramp_closeup.mp4", fps=fps, cam_obj=cam_ramp, w=480, h=360, samples=args.qa_samples)
            render_transition_strip(out_dir / f"qa_{tag}_b1_ramp_closeup.mp4", out_dir / f"strip_{tag}_b1_ramp_closeup.png", 0.0, 2.5, strip_fps=7.0, cols=6, tile_w=250)
            _render_mp4_segment(scene, int(10.0 * fps), int(t_b2 * fps), out_dir / f"qa_{tag}_b1_slip_crowd.mp4", fps=fps, samples=args.qa_samples)
        if "B2" in sel_beats or args.beats.strip().upper() == "ALL":
            _render_mp4_segment(scene, int(t_b2 * fps) + 1, int(t_b3 * fps), out_dir / f"qa_{tag}_b2.mp4", fps=fps, samples=args.qa_samples)
        if "B3" in sel_beats or args.beats.strip().upper() == "ALL":
            _render_mp4_segment(scene, int(t_b3 * fps) + 1, int(t_b4 * fps), out_dir / f"qa_{tag}_b3.mp4", fps=fps, samples=args.qa_samples)
        if "B4" in sel_beats or args.beats.strip().upper() == "ALL":
            _render_mp4_segment(scene, int(t_b4 * fps) + 1, min(int(t_b5a * fps), int((t_b4 + 6.0) * fps)), out_dir / f"qa_{tag}_b4.mp4", fps=fps, samples=args.qa_samples)
        if "B6B" in sel_beats or args.beats.strip().upper() == "ALL":
            _render_mp4_segment(scene, int(t_b6b * fps) + 1, min(int(t_b6c * fps), int((t_b6b + 6.0) * fps)), out_dir / f"qa_{tag}_b6b.mp4", fps=fps, samples=args.qa_samples)
        if "B7A" in sel_beats or args.beats.strip().upper() == "ALL":
            b7a_mp4 = out_dir / f"qa_{tag}_b7a.mp4"
            _render_mp4_segment(scene, int(t_b7a * fps) + 1, int(t_b7b * fps), b7a_mp4, fps=fps, samples=args.qa_samples)
            # 10fps contact sheet of ONLY the two transition windows (Stuck -> Hop and Hop -> Sit) stacked cleanly!
            import subprocess
            w1_t0 = max(0.0, (t_bf_pop - 0.35) - t_b7a)
            w1_t1 = max(w1_t0 + 0.2, (t_bf_pop + 0.65) - t_b7a)
            w2_t0 = max(0.0, (t_bf_hop_end - 0.15) - t_b7a)
            w2_t1 = max(w2_t0 + 0.2, (t_bf_sit + 0.30) - t_b7a)
            tmp_s1 = out_dir / f"_tmp_{tag}_t1.png"
            tmp_s2 = out_dir / f"_tmp_{tag}_t2.png"
            out_trans = out_dir / f"strip_{tag}_b7a_transitions.png"
            render_transition_strip(b7a_mp4, tmp_s1, w1_t0, w1_t1, strip_fps=10.0, cols=6, tile_w=220)
            render_transition_strip(b7a_mp4, tmp_s2, w2_t0, w2_t1, strip_fps=10.0, cols=6, tile_w=220)
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(tmp_s1), "-i", str(tmp_s2), "-filter_complex", "vstack=inputs=2", str(out_trans)],
                check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            for p_tmp in (tmp_s1, tmp_s2):
                if p_tmp.exists():
                    p_tmp.unlink()
        if "B7B" in sel_beats or args.beats.strip().upper() == "ALL":
            _render_mp4_segment(scene, int(t_b7b * fps) + 1, int(t_b8 * fps), out_dir / f"qa_{tag}_b7b.mp4", fps=fps, samples=args.qa_samples)
        if "B8" in sel_beats or args.beats.strip().upper() == "ALL":
            _render_mp4_segment(scene, int(t_b8 * fps) + 1, total_f, out_dir / f"qa_{tag}_b8_macarena.mp4", fps=fps, samples=args.qa_samples)
            render_transition_strip(out_dir / f"qa_{tag}_b8_macarena.mp4", out_dir / f"strip_{tag}_b8_macarena.png", 0.0, min(9.8, dur - t_b8), strip_fps=3.0, cols=6, tile_w=240)
            # Optional close-up check of Hu Tao doing the Macarena (separate diagnostic camera, not main Shot 7!)
            ht_r = bpy.data.objects.get("HuTao_Root") or bpy.data.objects.get("HuTao")
            if ht_r is not None:
                scene.frame_set(int(t_b8 * fps) + 30)
                hp = ht_r.matrix_world.translation
                cam_mac = _make_diag_camera(scene, "DiagCam_MacarenaCU", (float(hp.x) + 0.35, float(hp.y) - 2.65, float(hp.z) + 1.05), (float(hp.x), float(hp.y), float(hp.z) + 0.90), lens=38.0)
                _render_mp4_segment(scene, int(t_b8 * fps) + 1, total_f, out_dir / f"qa_{tag}_b8_macarena_cu.mp4", fps=fps, cam_obj=cam_mac, w=360, h=540, samples=args.qa_samples)
                render_transition_strip(out_dir / f"qa_{tag}_b8_macarena_cu.mp4", out_dir / f"strip_{tag}_b8_macarena_cu.png", 0.0, min(9.8, dur - t_b8), strip_fps=3.0, cols=6, tile_w=220)


if __name__ == "__main__":
    main()
