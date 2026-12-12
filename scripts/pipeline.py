#!/usr/bin/env python3
"""
Kyoko3D Studio — End-to-End Educational 3D Shorts Pipeline
Single command: Script (episode.json) -> Free Edge-TTS + Word Timing ->
Procedural SFX Mix -> Deterministic 3D Cel-Shaded Render -> Final 9:16 MP4.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent


def run(cmd: list[str]) -> None:
    print(f"\n>>> {' '.join(cmd)}")
    subprocess.run(cmd, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a Kyoko3D-style 3D educational Short")
    parser.add_argument("--episode", required=True, help="Path to episode.json")
    parser.add_argument("--preview", action="store_true", help="Fast preview render (540x960 @ 15fps)")
    parser.add_argument("--stills-only", action="store_true", help="Only render QA stills for each beat")
    parser.add_argument("--fps", type=int, default=30, help="Frame rate (default: 30)")
    parser.add_argument("--width", type=int, default=1080, help="Video width (default: 1080)")
    parser.add_argument("--height", type=int, default=1920, help="Video height (default: 1920)")
    args = parser.parse_args()

    ep_path = Path(args.episode).resolve()
    ep_dir = ep_path.parent
    ep = json.loads(ep_path.read_text(encoding="utf-8"))
    slug = ep["slug"]
    build_dir = STUDIO_ROOT / "build" / slug
    build_dir.mkdir(parents=True, exist_ok=True)

    width = 540 if args.preview else args.width
    height = 960 if args.preview else args.height
    fps = 15 if args.preview else args.fps

    # Step 1: Free Edge-TTS Voiceover + Word-Level Timeline + Beat/SFX Anchor Sync
    run(
        [
            sys.executable,
            str(STUDIO_ROOT / "scripts" / "tts_generate.py"),
            "--episode",
            str(ep_path),
            "--out-dir",
            str(build_dir),
        ]
    )

    # Step 2: Procedural Foley/SFX Synthesis + -14 LUFS Master Mix
    run(
        [
            sys.executable,
            str(STUDIO_ROOT / "scripts" / "sfx_generate.py"),
            "--timeline",
            str(build_dir / "timeline.json"),
            "--narration",
            str(build_dir / "narration.wav"),
            "--out-dir",
            str(build_dir),
        ]
    )

    # Step 3: Deterministic 3D Cel-Shaded Render + Captions + FFmpeg MP4 Encode
    out_name = f"{slug}_preview.mp4" if args.preview else f"{slug}_1080x1920.mp4"
    render_cmd = [
        "node",
        str(STUDIO_ROOT / "scripts" / "render_video.mjs"),
        "--episode-dir",
        str(ep_dir),
        "--build-dir",
        str(build_dir),
        "--out",
        str(build_dir / out_name),
        "--width",
        str(width),
        "--height",
        str(height),
        "--fps",
        str(fps),
    ]
    if args.stills_only:
        render_cmd.append("--stills-only")

    run(render_cmd)
    print(f"\n[pipeline] All done! Output directory: {build_dir}")


if __name__ == "__main__":
    main()
