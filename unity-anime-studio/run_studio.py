"""End-to-end headless automation driver for unity-anime-studio.

Usage:
    python run_studio.py --stage-char fugue --recipe recipes/poc_fugue_vertical.json
    python run_studio.py --recipe recipes/poc_fugue_vertical.json --skip-unity   (re-encode existing frames)
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent
THREE_D_ANIM_CHARS = Path(r"C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\assets\characters")
FFMPEG_EXE = Path(r"C:\yt-dlp\ffmpeg.exe")
DEFAULT_UNITY_EXE = Path(r"C:\Users\MainUser\AppData\Local\UnityEditors\6000.0.85f2\Editor\Unity.exe")


def find_unity_exe() -> Path:
    candidates = [
        DEFAULT_UNITY_EXE,
        *sorted(Path(r"C:\Program Files\Unity\Hub\Editor").glob("*/Editor/Unity.exe"), reverse=True),
        *sorted(Path(r"C:\Users\MainUser\AppData\Local\UnityEditors").glob("*/Editor/Unity.exe"), reverse=True),
    ]
    for c in candidates:
        if c.exists():
            return c
    raise FileNotFoundError("Unity.exe not found. Install Unity 6 LTS first.")


def stage_character(char_key: str) -> None:
    src = THREE_D_ANIM_CHARS / char_key
    if not src.exists():
        raise FileNotFoundError(f"Source character folder not found: {src}")
    dst = STUDIO_ROOT / "Assets" / "StudioAssets" / char_key
    if dst.exists():
        print(f"[stage] Character already staged at {dst}")
        return
    print(f"[stage] Copying {src} -> {dst} (keeping 3danim untouched)...")
    shutil.copytree(src, dst)
    print("[stage] Done.")


def ensure_face_sdf() -> None:
    sdf_path = STUDIO_ROOT / "Assets" / "StudioAssets" / "face_sdf.png"
    if not sdf_path.exists():
        subprocess.check_call([sys.executable, str(STUDIO_ROOT / "tools" / "generate_face_sdf.py"), "--out", str(sdf_path)])


def run_unity_render(unity_exe: Path, recipe_path: Path, log_path: Path, gfx_flag: str = "-force-d3d12") -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(unity_exe),
        "-batchmode",
    ]
    if gfx_flag:
        cmd.append(gfx_flag)
    cmd += [
        "-projectPath", str(STUDIO_ROOT),
        "-executeMethod", "AnimeStudio.Editor.AnimeStudioCli.BuildAndRender",
        "-recipe", str(recipe_path),
        "-logFile", str(log_path),
    ]
    print("[unity] Launching headless Unity render:")
    print("        " + " ".join(f'"{x}"' if " " in x else x for x in cmd))
    t0 = time.time()
    proc = subprocess.run(
        cmd,
        cwd=str(STUDIO_ROOT),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    dt = time.time() - t0
    print(f"[unity] Exited with code {proc.returncode} in {dt:.1f}s (log: {log_path})")
    if proc.returncode != 0:
        if log_path.exists():
            tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-60:]
            print("\n--- Unity log tail ---")
            print("\n".join(tail))
        raise RuntimeError(f"Unity exited with code {proc.returncode}")


def encode_mp4(frames_dir: Path, out_mp4: Path, fps: int, crf: int = 16) -> None:
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    pattern = str(frames_dir / "frame_%05d.png")
    cmd = [
        str(FFMPEG_EXE), "-y",
        "-framerate", str(fps),
        "-i", pattern,
        "-c:v", "libx264",
        "-preset", "slow",
        "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    print(f"[ffmpeg] Encoding {out_mp4}...")
    subprocess.check_call(cmd)
    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    print(f"[ffmpeg] Wrote {out_mp4} ({size_mb:.2f} MB)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--recipe", required=True)
    ap.add_argument("--stage-char", default=None, help="Character folder name from 3danim/assets/characters/")
    ap.add_argument("--crf", type=int, default=16)
    ap.add_argument("--gfx", default="", help="Optional Graphics API flag (-force-d3d11, -force-d3d12, -force-vulkan)")
    ap.add_argument("--skip-unity", action="store_true")
    args = ap.parse_args()

    recipe_path = (STUDIO_ROOT / args.recipe).resolve() if not Path(args.recipe).is_absolute() else Path(args.recipe)
    recipe = json.loads(recipe_path.read_text(encoding="utf-8"))

    if args.stage_char:
        stage_character(args.stage_char)
    ensure_face_sdf()

    frames_dir = STUDIO_ROOT / recipe["outputFramesDir"]
    if not args.skip_unity:
        if frames_dir.exists():
            shutil.rmtree(frames_dir)
        frames_dir.mkdir(parents=True, exist_ok=True)
        unity_exe = find_unity_exe()
        log_path = STUDIO_ROOT / "output" / f"{recipe['shotName']}_unity.log"
        run_unity_render(unity_exe, recipe_path, log_path, gfx_flag=args.gfx)

    out_mp4 = STUDIO_ROOT / "output" / f"{recipe['shotName']}_{recipe['width']}x{recipe['height']}.mp4"
    encode_mp4(frames_dir, out_mp4, recipe["fps"], crf=args.crf)

    stats_path = frames_dir / "render_stats.json"
    if stats_path.exists():
        print("[stats]", stats_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
