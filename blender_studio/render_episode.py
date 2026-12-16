"""Unified Blender 4.5 LTS Episode Runner with Incremental Per-Scene / Per-Frame Rendering.

Supports true production incremental rendering so unchanged scenes NEVER need to be re-rendered:
  - Per-frame lossless PNG sequence cache (`build/<slug>/frames_final/frame_00001.png` ...)
  - Named beat updates (`--beats B3,B7A`) with automatic range-scoped character baking (10x faster startup!)
  - Arbitrary time/frame range updates (`--start-sec`/`--end-sec` or `--start-frame`/`--end-frame`)
  - Automatic crash-resumption (`--skip-existing` default on full renders; `--overwrite` default on targeted edits)
  - Instant re-assembly without Blender (`--assemble-only`, `--list-beats`, `--seed-cache-from <raw_mp4>`)

Usage:
  # List named beats & cache coverage (no Blender required, or via Blender):
  python blender_studio/render_episode.py --episode episodes/invented-escalator-blender --mode final --list-beats

  # Full incremental 1080p render (auto-skips already-cached frames, resumes cleanly after interruption):
  tools\\blender\\blender.exe -b --python blender_studio/render_episode.py -- ^
      --episode episodes/invented-escalator-blender --mode final --no-physics-bake --save-blend

  # Re-render ONLY beats B3 and B7A, overwrite those frames in cache, & auto-reassemble full 1080p MP4 in ~25s:
  tools\\blender\\blender.exe -b --python blender_studio/render_episode.py -- ^
      --episode episodes/invented-escalator-blender --mode final --beats B3,B7A --no-physics-bake

  # Re-assemble full 1080p MP4 from cached PNGs + updated audio/captions in ~25s (zero re-rendering!):
  python blender_studio/render_episode.py --episode episodes/invented-escalator-blender --mode final --assemble-only

  # Seed PNG frame cache from an existing raw MP4 (zero re-rendering!):
  python blender_studio/render_episode.py --episode episodes/invented-escalator-blender --mode final ^
      --seed-cache-from build/invented-escalator-blender/_invented-escalator-blender_final_raw.mp4
"""
import argparse
import importlib.util
import inspect
import json
import math
import sys
from pathlib import Path

try:
    import bpy  # type: ignore
except ImportError:
    bpy = None

STUDIO_ROOT = Path(__file__).resolve().parent.parent
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))

from blender_studio.config import BUILD_DIR, OUTPUT_DIR, RENDER_PRESETS
from blender_studio.hud_compositor import (
    composite_final_video,
    composite_frames_to_video,
    make_contact_sheet_from_video,
    seed_frame_cache_from_video,
)


def _parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    elif bpy is not None:
        argv = []
    else:
        argv = argv[1:]
    p = argparse.ArgumentParser(description="Render or incrementally update a Blender 4.5 LTS 3D Educational Short.")
    p.add_argument("--episode", required=True, help="Episode directory containing blender_scene.py")
    p.add_argument("--scene-file", default="blender_scene.py", help="Scene Python filename inside --episode (default blender_scene.py)")
    p.add_argument("--build-dir", default=None, help="Override build directory containing timeline.json & master_audio.wav")
    p.add_argument("--mode", choices=["qa", "preview", "final", "thumb"], default="qa")
    p.add_argument("--style", choices=["sunlit_anime", "witness_noir"], default="sunlit_anime", help="Visual look style preset (default: sunlit_anime)")
    p.add_argument("--beats", default=None, help="Comma-separated beat IDs to render/update (e.g. B3,B7A)")
    p.add_argument("--list-beats", action="store_true", help="Print episode beat table & PNG cache status, then exit")
    p.add_argument("--start-sec", type=float, default=None, help="Optional trim start time in seconds")
    p.add_argument("--end-sec", type=float, default=None, help="Optional trim end time in seconds")
    p.add_argument("--start-frame", type=int, default=None, help="Optional 1-based start frame")
    p.add_argument("--end-frame", type=int, default=None, help="Optional 1-based inclusive end frame")
    p.add_argument("--cache-dir", default=None, help="Override PNG frame cache directory (default build/<slug>/frames_<mode>)")
    cache_grp = p.add_mutually_exclusive_group()
    cache_grp.add_argument("--use-frame-cache", action="store_true", help="Render/cache per-frame PNGs (default ON for final/preview)")
    cache_grp.add_argument("--no-frame-cache", action="store_true", help="Disable PNG cache and render directly to monolithic MP4")
    ow_grp = p.add_mutually_exclusive_group()
    ow_grp.add_argument("--overwrite", action="store_true", help="Overwrite existing cached frames in requested range(s)")
    ow_grp.add_argument("--skip-existing", action="store_true", help="Skip already-rendered non-empty PNG frames")
    p.add_argument("--assemble-only", action="store_true", help="Assemble/mux final MP4 from cached PNGs without rendering")
    p.add_argument("--seed-cache-from", default=None, help="Seed PNG cache from an existing raw MP4 without re-rendering")
    p.add_argument("--save-blend", action="store_true", help="Save .blend file into build/<slug>/ for GUI inspection")
    p.add_argument("--no-physics-bake", action="store_true", help="Skip Bullet rigid-body bake")
    p.add_argument("--out", default=None, help="Override output MP4 path")
    return p.parse_args(argv)


def _load_scene_module(scene_py: Path):
    spec = importlib.util.spec_from_file_location("episode_blender_scene", str(scene_py))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not import {scene_py}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _extract_beats_from_timeline(timeline: dict, dur_sec: float) -> dict[str, tuple[float, float]]:
    """Fallback beat lookup from timeline.json (`beats` or `segments`) when scene module omits `get_beats()`."""
    beats: dict[str, tuple[float, float]] = {}
    raw_beats = timeline.get("beats")
    if isinstance(raw_beats, dict):
        for k, v in raw_beats.items():
            if isinstance(v, (list, tuple)) and len(v) >= 2:
                beats[str(k)] = (float(v[0]), float(v[1]))
            elif isinstance(v, dict) and "start" in v and "end" in v:
                beats[str(k)] = (float(v["start"]), float(v["end"]))
    elif isinstance(raw_beats, list):
        for i, item in enumerate(raw_beats, start=1):
            if isinstance(item, dict) and "start" in item and "end" in item:
                bid = str(item.get("id") or item.get("name") or f"B{i}")
                beats[bid] = (float(item["start"]), float(item["end"]))
    elif isinstance(timeline.get("segments"), list):
        for i, seg in enumerate(timeline["segments"], start=1):
            if isinstance(seg, dict) and "start" in seg and "end" in seg:
                bid = str(seg.get("id") or f"S{i}")
                beats[bid] = (float(seg["start"]), float(seg["end"]))
    if not beats:
        beats["FULL"] = (0.0, dur_sec)
    return beats


def _extract_beats_lightweight(scene_py: Path, timeline: dict, fps: int, dur_sec: float) -> dict[str, tuple[float, float]]:
    """Resolve named beat map without requiring full scene construction (supports plain Python --list-beats!)."""
    if bpy is not None:
        mod = _load_scene_module(scene_py)
        if hasattr(mod, "get_beats"):
            return dict(mod.get_beats(timeline, fps))
    else:
        # Pure-Python safe AST/source lookup for SCENE_CUT_SECS + BEAT_IDS when running outside Blender!
        try:
            src = scene_py.read_text(encoding="utf-8")
            import ast
            tree = ast.parse(src)
            cuts, bids = None, None
            for node in tree.body:
                if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                    if node.targets[0].id == "SCENE_CUT_SECS":
                        cuts = ast.literal_eval(node.value)
                    elif node.targets[0].id == "BEAT_IDS":
                        bids = ast.literal_eval(node.value)
            if cuts is not None and bids is not None and len(bids) == len(cuts) + 1:
                edges = [0.0] + [float(c) for c in cuts] + [dur_sec]
                return {str(bid): (edges[i], edges[i + 1]) for i, bid in enumerate(bids)}
        except Exception:
            pass
    return _extract_beats_from_timeline(timeline, dur_sec)


def _beat_sec_to_frame_range(t0: float, t1: float, dur_sec: float, fps: int, total_frames: int) -> tuple[int, int]:
    """Convert beat [t0, t1) seconds to exact non-overlapping, gapless 1-based [f0, f1] inclusive frames."""
    f0 = max(1, int(round(t0 * fps)) + 1)
    if t1 >= dur_sec - 1e-3:
        f1 = total_frames
    else:
        f1 = min(total_frames, max(f0, int(round(t1 * fps))))
    return (f0, f1)


def _merge_ranges(ranges: list[tuple[int, int]], total_frames: int) -> list[tuple[int, int]]:
    norm: list[tuple[int, int]] = []
    for a, b in sorted(ranges):
        lo = max(1, int(a))
        hi = min(total_frames, int(b))
        if lo <= hi:
            if norm and lo <= norm[-1][1] + 1:
                norm[-1] = (norm[-1][0], max(norm[-1][1], hi))
            else:
                norm.append((lo, hi))
    return norm


def _resolve_requested_ranges(
    args: argparse.Namespace,
    beats_map: dict[str, tuple[float, float]],
    dur_sec: float,
    fps: int,
    total_frames: int,
) -> tuple[list[tuple[int, int]], bool]:
    """Return `(merged_frame_ranges, is_partial_request)` from CLI beat/time/frame selectors."""
    is_partial = any(
        x is not None for x in (args.beats, args.start_sec, args.end_sec, args.start_frame, args.end_frame)
    )
    if not is_partial:
        return ([(1, total_frames)], False)

    ranges: list[tuple[int, int]] = []
    if args.beats:
        lookup = {k.upper(): (k, v) for k, v in beats_map.items()}
        for tok in [s.strip() for s in args.beats.split(",") if s.strip()]:
            hit = lookup.get(tok.upper())
            if hit is None:
                avail = ", ".join(beats_map.keys())
                raise ValueError(f"Unknown beat '{tok}'. Available beats: {avail}")
            _, (t0, t1) = hit
            ranges.append(_beat_sec_to_frame_range(t0, t1, dur_sec, fps, total_frames))

    if args.start_sec is not None or args.end_sec is not None:
        t0 = 0.0 if args.start_sec is None else float(args.start_sec)
        t1 = dur_sec if args.end_sec is None else float(args.end_sec)
        ranges.append(_beat_sec_to_frame_range(t0, t1, dur_sec, fps, total_frames))

    if args.start_frame is not None or args.end_frame is not None:
        f0 = 1 if args.start_frame is None else int(args.start_frame)
        f1 = total_frames if args.end_frame is None else int(args.end_frame)
        ranges.append((f0, f1))

    return (_merge_ranges(ranges, total_frames), True)


def _frame_path(frames_dir: Path, fr: int) -> Path:
    return frames_dir / f"frame_{fr:05d}.png"


def _is_cached(frames_dir: Path, fr: int) -> bool:
    p = _frame_path(frames_dir, fr)
    return p.exists() and p.stat().st_size > 0


def _missing_subranges(frames_dir: Path, ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    missing: list[tuple[int, int]] = []
    for a, b in ranges:
        cur_start: int | None = None
        for fr in range(a, b + 1):
            if not _is_cached(frames_dir, fr):
                if cur_start is None:
                    cur_start = fr
            else:
                if cur_start is not None:
                    missing.append((cur_start, fr - 1))
                    cur_start = None
        if cur_start is not None:
            missing.append((cur_start, b))
    return missing


def _count_cached(frames_dir: Path, a: int, b: int) -> int:
    return sum(1 for fr in range(a, b + 1) if _is_cached(frames_dir, fr))


def main() -> None:
    args = _parse_args()
    from blender_studio.look_style import set_look_style
    set_look_style(args.style)
    print(f"[blender_studio] Look Style -> {args.style}", flush=True)
    ep_dir = Path(args.episode)
    if not ep_dir.is_absolute():
        ep_dir = STUDIO_ROOT / ep_dir
    slug = ep_dir.name
    scene_py = ep_dir / args.scene_file
    if not scene_py.exists():
        raise FileNotFoundError(f"Missing Blender scene script: {scene_py}")

    build_dir = Path(args.build_dir) if args.build_dir else (BUILD_DIR / slug)
    if not build_dir.is_absolute():
        build_dir = STUDIO_ROOT / build_dir
    build_dir.mkdir(parents=True, exist_ok=True)
    timeline_json = build_dir / "timeline.json"
    master_audio = build_dir / "master_audio.wav"
    timeline = json.loads(timeline_json.read_text(encoding="utf-8")) if timeline_json.exists() else {}

    preset_key = "final" if args.mode == "thumb" else args.mode
    preset = RENDER_PRESETS[preset_key]
    fps = int(preset.get("fps", 30))
    dur_sec = float(timeline.get("duration") or 10.0)
    total_frames = max(1, int(math.ceil(dur_sec * fps)))

    frames_dir = Path(args.cache_dir) if args.cache_dir else (build_dir / f"frames_{args.mode}")
    if not frames_dir.is_absolute():
        frames_dir = STUDIO_ROOT / frames_dir
    frames_dir = frames_dir.resolve()
    out_mp4 = Path(args.out) if args.out else (OUTPUT_DIR / f"{slug}_1080x1920.mp4")
    if not out_mp4.is_absolute():
        out_mp4 = STUDIO_ROOT / out_mp4
    out_mp4 = out_mp4.resolve()

    # 1. Fast cache seeding from an existing raw MP4 (zero Blender launch needed!)
    if args.seed_cache_from:
        src_mp4 = Path(args.seed_cache_from)
        if not src_mp4.is_absolute():
            src_mp4 = STUDIO_ROOT / src_mp4
        if not src_mp4.exists():
            raise FileNotFoundError(f"Seed video not found: {src_mp4}")
        n_seeded = seed_frame_cache_from_video(src_mp4, frames_dir, start_frame=1, overwrite=args.overwrite)
        print(f"[blender_studio] Seeded {n_seeded}/{total_frames} cached PNG frames -> {frames_dir}", flush=True)
        if not args.assemble_only and not args.list_beats and args.beats is None and args.start_sec is None:
            return

    beats_map = _extract_beats_lightweight(scene_py, timeline, fps, dur_sec)

    # 2. Fast beat & cache inspection table (zero Blender launch needed!)
    if args.list_beats:
        print(f"[blender_studio] Beats for '{slug}' ({dur_sec:.3f}s, {total_frames} frames @ {fps}fps, cache={frames_dir}):")
        total_cached = 0
        for bid, (t0, t1) in beats_map.items():
            f0, f1 = _beat_sec_to_frame_range(t0, t1, dur_sec, fps, total_frames)
            n_b = f1 - f0 + 1
            n_c = _count_cached(frames_dir, f0, f1)
            total_cached += n_c
            status = "CACHED" if n_c == n_b else (f"PARTIAL {n_c}/{n_b}" if n_c > 0 else "EMPTY")
            print(f"  {bid:5s}  {t0:7.2f}s .. {t1:7.2f}s  frames {f0:5d}..{f1:5d} ({n_b:4d}f)  [{status}]")
        print(f"  TOTAL: {total_cached}/{total_frames} frames cached ({100.0 * total_cached / total_frames:.1f}%)")
        return

    # 3. Fast zero-Blender final assembly straight from cached PNGs!
    if args.assemble_only:
        missing = _missing_subranges(frames_dir, [(1, total_frames)])
        if missing:
            n_miss = sum(b - a + 1 for a, b in missing)
            raise RuntimeError(
                f"Cannot assemble full MP4: {n_miss}/{total_frames} frames missing in {frames_dir}. "
                f"First missing ranges: {missing[:6]}"
            )
        composite_frames_to_video(
            frames_dir, master_audio if master_audio.exists() else None,
            timeline_json if timeline_json.exists() else None,
            out_mp4, fps=fps, width=preset["width"], height=preset["height"],
            burn_captions=True, crf=int(preset.get("crf", 18)),
        )
        print(f"[blender_studio] Assembled Final Video from {total_frames} cached PNGs -> {out_mp4}", flush=True)
        return

    if bpy is None:
        raise RuntimeError("Rendering requires Blender (`tools\\blender\\blender.exe -b --python blender_studio/render_episode.py -- ...`).")

    from blender_studio.character_rig import bake_all_physics
    from blender_studio.scene_setup import configure_eevee_studio, reset_scene

    use_frame_cache = (
        True if args.use_frame_cache
        else (False if args.no_frame_cache else (args.mode in ("final", "preview")))
    )

    requested_ranges, is_partial = _resolve_requested_ranges(args, beats_map, dur_sec, fps, total_frames)
    overwrite = True if args.overwrite else (False if args.skip_existing else is_partial)

    # Pre-check cache BEFORE even loading Blender characters if skip-existing finds 0 missing frames!
    if args.mode != "thumb" and use_frame_cache and not overwrite:
        to_render = _missing_subranges(frames_dir, requested_ranges)
        if not to_render:
            print(f"[blender_studio] All requested frames already cached in {frames_dir} (0 frames to render)!", flush=True)
            if not _missing_subranges(frames_dir, [(1, total_frames)]):
                composite_frames_to_video(
                    frames_dir, master_audio if master_audio.exists() else None,
                    timeline_json if timeline_json.exists() else None,
                    out_mp4, fps=fps, width=preset["width"], height=preset["height"],
                    burn_captions=True, crf=int(preset.get("crf", 18)),
                )
                print(f"[blender_studio] Assembled Final Video -> {out_mp4}", flush=True)
            return
    else:
        to_render = requested_ranges

    scene = reset_scene(fps=fps)
    preset = configure_eevee_studio(scene, mode=preset_key)

    mod = _load_scene_module(scene_py)
    # Pass range-scoped `render_ranges` into build_scene() when supported -> 10x faster single-beat edits & crash-resumes!
    sig = inspect.signature(mod.build_scene)
    build_kwargs: dict = {"scene": scene, "timeline": timeline, "fps": fps, "mode": args.mode}
    if (
        "render_ranges" in sig.parameters
        and args.mode != "thumb"
        and (not args.save_blend)
        and to_render != [(1, total_frames)]
    ):
        build_kwargs["render_ranges"] = to_render
    ctx = mod.build_scene(**build_kwargs) or {}

    dur_sec = float(ctx.get("duration") or dur_sec)
    total_frames = max(1, int(math.ceil(dur_sec * fps)))
    if isinstance(ctx.get("beats"), dict) and ctx["beats"]:
        beats_map = {str(k): (float(v[0]), float(v[1])) for k, v in ctx["beats"].items()}
        requested_ranges, is_partial = _resolve_requested_ranges(args, beats_map, dur_sec, fps, total_frames)
        to_render = requested_ranges if overwrite else _missing_subranges(frames_dir, requested_ranges)

    scene.frame_start = to_render[0][0] if to_render else 1
    scene.frame_end = to_render[-1][1] if to_render else total_frames

    if not args.no_physics_bake:
        print(f"[blender_studio] Baking Bullet rigid-body physics (1..{scene.frame_end})...", flush=True)
        bake_all_physics(scene, 1, scene.frame_end)

    if args.save_blend:
        blend_path = build_dir / f"{slug}.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
        print(f"[blender_studio] Saved editable .blend -> {blend_path}", flush=True)

    if args.mode == "thumb":
        thumb_dir = OUTPUT_DIR / "thumbnails" / slug
        thumb_dir.mkdir(parents=True, exist_ok=True)
        shots = ctx.get("thumbnails") or [{"name": "thumb_01.png", "time": dur_sec * 0.5, "horizontal": False}]
        scene.render.image_settings.file_format = "PNG"
        for s in shots:
            horiz = bool(s.get("horizontal", False))
            tp = RENDER_PRESETS["thumb_horizontal" if horiz else "thumb_vertical"]
            scene.render.resolution_x = tp["width"]
            scene.render.resolution_y = tp["height"]
            scene.eevee.taa_render_samples = tp["samples"]
            scene.frame_set(max(1, int(round(float(s["time"]) * fps)) + 1))
            out_png = thumb_dir / s["name"]
            scene.render.filepath = str(out_png)
            bpy.ops.render.render(write_still=True)
            print(f"[blender_studio] Saved thumbnail -> {out_png}", flush=True)
        return

    # 4A. INCREMENTAL PER-FRAME PNG SEQUENCE CACHE RENDER (default for final & preview!)
    if use_frame_cache:
        frames_dir.mkdir(parents=True, exist_ok=True)
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGB"
        scene.render.image_settings.compression = 15
        scene.render.use_file_extension = True
        scene.render.use_overwrite = overwrite
        scene.render.use_placeholder = False
        scene.render.filepath = str(frames_dir / "frame_#####")

        n_todo = sum(b - a + 1 for a, b in to_render)
        print(
            f"[blender_studio] Incremental {args.mode} render: {n_todo} frames across {len(to_render)} range(s) "
            f"{to_render} @ {fps}fps ({preset['width']}x{preset['height']}, {preset['samples']} samples, "
            f"overwrite={overwrite}) -> {frames_dir}",
            flush=True,
        )
        for r0, r1 in to_render:
            scene.frame_start = r0
            scene.frame_end = r1
            bpy.ops.render.render(animation=True)

        missing_all = _missing_subranges(frames_dir, [(1, total_frames)])
        if not missing_all:
            if args.mode == "qa":
                qa_dir = build_dir / "qa"
                qa_dir.mkdir(parents=True, exist_ok=True)
                qa_mp4 = qa_dir / f"{slug}_qa_motion.mp4"
                composite_frames_to_video(
                    frames_dir, master_audio if master_audio.exists() else None,
                    timeline_json if timeline_json.exists() else None,
                    qa_mp4, fps=fps, width=preset["width"], height=preset["height"],
                    burn_captions=True, crf=int(preset.get("crf", 26)),
                )
                sheet_jpg = qa_dir / f"{slug}_qa_sheet.jpg"
                make_contact_sheet_from_video(qa_mp4, sheet_jpg, cols=4, rows=2)
                print(f"[blender_studio] QA Motion Video -> {qa_mp4}", flush=True)
            else:
                composite_frames_to_video(
                    frames_dir, master_audio if master_audio.exists() else None,
                    timeline_json if timeline_json.exists() else None,
                    out_mp4, fps=fps, width=preset["width"], height=preset["height"],
                    burn_captions=True, crf=int(preset.get("crf", 18)),
                )
                print(f"[blender_studio] Final Video (assembled from {total_frames} cached PNGs) -> {out_mp4}", flush=True)
        else:
            n_miss = sum(b - a + 1 for a, b in missing_all)
            print(
                f"[blender_studio] Partial cache updated ({total_frames - n_miss}/{total_frames} cached; "
                f"{n_miss} missing across {missing_all[:4]}). Run without --beats or with --assemble-only once full.",
                flush=True,
            )
            if len(requested_ranges) == 1:
                a, b = requested_ranges[0]
                tag = (args.beats or f"f{a}_{b}").replace(",", "_")
                partial_mp4 = build_dir / "qa" / f"partial_{args.mode}_{tag}.mp4"
                composite_frames_to_video(
                    frames_dir, master_audio if master_audio.exists() else None,
                    None, partial_mp4, fps=fps, width=preset["width"], height=preset["height"],
                    burn_captions=False, start_frame=a, num_frames=(b - a + 1),
                    crf=int(preset.get("crf", 22)),
                )
                print(f"[blender_studio] Partial Beat Preview -> {partial_mp4}", flush=True)
        return

    # 4B. LEGACY MONOLITHIC DIRECT-TO-MP4 PATH (default for fast QA trims)
    f_start = to_render[0][0]
    f_end = to_render[-1][1]
    scene.frame_start = f_start
    scene.frame_end = f_end
    raw_mp4 = build_dir / f"_{slug}_{args.mode}_raw.mp4"
    scene.render.filepath = str(raw_mp4)
    print(
        f"[blender_studio] Rendering {args.mode} ({f_end - f_start + 1} frames @ {fps}fps, "
        f"{preset['width']}x{preset['height']}, {preset['samples']} samples) -> {raw_mp4}",
        flush=True,
    )
    bpy.ops.render.render(animation=True)

    if args.mode == "qa":
        qa_dir = build_dir / "qa"
        qa_dir.mkdir(parents=True, exist_ok=True)
        qa_mp4 = qa_dir / f"{slug}_qa_motion.mp4"
        if master_audio.exists() and timeline_json.exists() and not is_partial:
            composite_final_video(
                raw_mp4, master_audio, timeline_json, qa_mp4,
                width=preset["width"], height=preset["height"], burn_captions=True,
            )
        else:
            qa_mp4.write_bytes(raw_mp4.read_bytes())
        sheet_jpg = qa_dir / f"{slug}_qa_sheet.jpg"
        make_contact_sheet_from_video(qa_mp4, sheet_jpg, cols=4, rows=2)
        print(f"[blender_studio] QA Motion Video -> {qa_mp4}", flush=True)
        print(f"[blender_studio] QA Contact Sheet -> {sheet_jpg}", flush=True)
    else:
        if master_audio.exists() and not is_partial:
            composite_final_video(
                raw_mp4, master_audio, timeline_json, out_mp4,
                width=preset["width"], height=preset["height"], burn_captions=True,
            )
        else:
            out_mp4.parent.mkdir(parents=True, exist_ok=True)
            out_mp4.write_bytes(raw_mp4.read_bytes())
        print(f"[blender_studio] Final Video -> {out_mp4}", flush=True)


if __name__ == "__main__":
    main()
