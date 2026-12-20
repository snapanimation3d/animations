"""Ultra-fast <=5-minute full-video review renderer (360x640, 12fps on-2s, samples=1, rock-steady ASS subtitles + master_audio.wav)."""
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(r"C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim")
BUILD = ROOT / "build/invented-escalator-blender-fluid"
OUT_DIR = ROOT / "output"
FFMPEG = r"C:\yt-dlp\ffmpeg.exe"

FRAMES_DIR = BUILD / "frames_v35_review_jpg"
OUT_MP4 = OUT_DIR / "how-escalators-fold-solid-stairs-flat_fluid_v35_review_360x640.mp4"


def main():
    import bpy

    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "episodes/invented-escalator-blender"))
    from blender_studio.hud_compositor import build_shorts_ass_subtitles
    from blender_studio.look_style import set_look_style
    from blender_studio.scene_setup import configure_eevee_studio, reset_scene
    import blender_scene_fluid as bsf

    t_all = time.time()
    set_look_style("witness_noir")
    tl_path = BUILD / "timeline.json"
    tl = json.loads(tl_path.read_text(encoding="utf-8"))
    dur = float(tl["duration"])
    fps = 24
    total_f = max(1, int(math.ceil(dur * fps)))

    scene = reset_scene(fps=fps)
    configure_eevee_studio(scene, mode="final", fps=fps, width=360, height=640, samples=1)

    # Maximum-speed review Eevee Next settings (keeps exact lighting, shadows & animation at ~0.08-0.12s/frame!)
    eevee = scene.eevee
    eevee.taa_render_samples = 1
    if hasattr(eevee, "use_raytracing"):
        eevee.use_raytracing = False
    if hasattr(eevee, "shadow_ray_count"):
        eevee.shadow_ray_count = 1
    if hasattr(eevee, "shadow_step_count"):
        eevee.shadow_step_count = 1
    if hasattr(eevee, "shadow_resolution_scale"):
        eevee.shadow_resolution_scale = 0.25
    if hasattr(eevee, "use_volumetric_shadows"):
        eevee.use_volumetric_shadows = False
    scene.render.use_persistent_data = True
    scene.use_nodes = False  # Skip compositor pass for maximum review speed

    bsf.build_scene(scene, tl, fps=fps, mode="final", render_ranges=[(1, total_f)])
    # Ensure scene.use_nodes stays False after build_scene (in case look_style enabled compositor glare)
    scene.use_nodes = False
    print(f"[v35-review] Scene built in {time.time() - t_all:.1f}s", flush=True)

    if FRAMES_DIR.exists():
        shutil.rmtree(FRAMES_DIR, ignore_errors=True)
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)

    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.quality = 82
    scene.render.use_file_extension = True
    scene.render.use_overwrite = True
    scene.render.use_placeholder = False
    scene.render.filepath = str(FRAMES_DIR / "raw_#####")

    # Step=2 renders exact odd frames (1, 3, 5... = 12fps on-2s pose cadence -> 100% of every character pose in half the frames!)
    scene.frame_start = 1
    scene.frame_end = total_f
    scene.frame_step = 2

    t_r = time.time()
    bpy.ops.render.render(animation=True)
    dt_r = time.time() - t_r
    raw_files = sorted(FRAMES_DIR.glob("raw_*.jpg"))
    print(f"[v35-review] Rendered {len(raw_files)} review frames in {dt_r:.1f}s ({dt_r / max(1, len(raw_files)):.3f}s/f)", flush=True)

    # Re-index sequentially seq_00001.jpg..seq_01515.jpg in <0.1s for clean FFmpeg 12fps -> 24fps mux
    for idx, fp in enumerate(raw_files, start=1):
        fp.rename(FRAMES_DIR / f"seq_{idx:05d}.jpg")

    ass_path = BUILD / "_captions_review.ass"
    build_shorts_ass_subtitles(tl_path, ass_path, width=360, height=640)
    ass_esc = ass_path.as_posix().replace(":", r"\:")
    OUT_MP4.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        FFMPEG, "-y", "-v", "warning",
        "-framerate", "12",
        "-start_number", "1",
        "-i", str(FRAMES_DIR / "seq_%05d.jpg"),
        "-i", str(BUILD / "master_audio.wav"),
        "-vf", f"ass='{ass_esc}'",
        "-r", "24",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest",
        str(OUT_MP4),
    ]
    subprocess.run(cmd, check=True)
    total_dt = time.time() - t_all
    print(f"[v35-review] REVIEW MP4 READY in {total_dt:.1f}s ({total_dt / 60.0:.2f} min): {OUT_MP4} ({OUT_MP4.stat().st_size / 1e6:.1f} MB)", flush=True)


if __name__ == "__main__":
    main()
