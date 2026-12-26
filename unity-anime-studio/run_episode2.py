"""Automated headless runner for Episode 2 in Unity 6 URP.

Usage:
    python run_episode2.py --mode previews   # Fast Preview-First key-beat stills (1080x1920)
    python run_episode2.py --mode full       # Full 126.24s 24fps export + master_audio.wav + _captions.ass
"""
from __future__ import annotations

import argparse
import subprocess
import time
from pathlib import Path
from PIL import Image, ImageDraw

STUDIO_ROOT = Path(__file__).resolve().parent
UNITY_EXE = Path(r"C:\Users\MainUser\AppData\Local\UnityEditors\6000.0.85f2\Editor\Unity.exe")
FFMPEG_EXE = Path(r"C:\yt-dlp\ffmpeg.exe")
EP2_BUILD = Path(r"C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\build\invented-escalator-blender-fluid")
MASTER_AUDIO_FALLBACK = EP2_BUILD / "master_audio.wav"
UNITY_EVENTS_JSON = STUDIO_ROOT / "output" / "unity_foley_events.json"
UNITY_MASTER_AUDIO = STUDIO_ROOT / "output" / "ep2_unity_master_audio.wav"
CAPTIONS_ASS = EP2_BUILD / "_captions.ass"


def run_unity(method: str, log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(UNITY_EXE),
        "-batchmode",
        "-projectPath", str(STUDIO_ROOT),
        "-executeMethod", method,
        "-logFile", str(log_path),
    ]
    print("[unity] Running:", method)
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
    print(f"[unity] Exit {proc.returncode} in {dt:.1f}s (log: {log_path})")
    if proc.returncode != 0:
        if log_path.exists():
            tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-55:]
            print("\n".join(tail))
        raise RuntimeError(f"Unity failed with code {proc.returncode}")


def make_preview_sheet(preview_dir: Path, out_sheet: Path) -> None:
    files = sorted(preview_dir.glob("p*.png"))
    if not files:
        raise FileNotFoundError(f"No preview stills in {preview_dir}")
    tw, th = 360, 640
    cols = 4
    rows = (len(files) + cols - 1) // cols
    sheet = Image.new("RGB", (tw * cols, th * rows), (18, 20, 26))
    draw = ImageDraw.Draw(sheet)
    for i, p in enumerate(files):
        im = Image.open(p).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        r, c = divmod(i, cols)
        sheet.paste(im, (c * tw, r * th))
        draw.rectangle([c * tw + 4, r * th + 4, c * tw + 240, r * th + 28], fill=(0, 0, 0))
        draw.text((c * tw + 10, r * th + 9), p.stem, fill=(255, 240, 180))
    sheet.save(out_sheet, quality=93)
    print(f"[preview] Wrote contact sheet: {out_sheet} ({sheet.width}x{sheet.height})")


def encode_full_episode(frames_dir: Path, out_mp4: Path, audio_wav: Path, burn_captions: bool = True) -> None:
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(FFMPEG_EXE), "-y",
        "-framerate", "24",
        "-i", str(frames_dir / "frame_%05d.png"),
        "-i", str(audio_wav),
    ]
    if burn_captions and CAPTIONS_ASS.exists():
        ass_escaped = str(CAPTIONS_ASS).replace("\\", "/").replace(":", "\\:")
        cmd += ["-vf", f"ass='{ass_escaped}'"]
    cmd += [
        "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    print(f"[ffmpeg] Encoding Episode 2 MP4 -> {out_mp4}")
    subprocess.check_call(cmd)
    print(f"[ffmpeg] Done ({out_mp4.stat().st_size / (1024*1024):.1f} MB)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["previews", "full"], default="previews")
    args = ap.parse_args()

    if args.mode == "previews":
        prev_dir = STUDIO_ROOT / "output" / "ep2_previews"
        run_unity("AnimeStudio.Editor.Episode2Builder.RenderPreviews", STUDIO_ROOT / "output" / "ep2_previews.log")
        make_preview_sheet(prev_dir, prev_dir / "ep2_previews_sheet.jpg")
    else:
        frames_dir = STUDIO_ROOT / "output" / "ep2_frames"
        run_unity("AnimeStudio.Editor.Episode2Builder.RenderFullEpisode", STUDIO_ROOT / "output" / "ep2_full.log")
        audio_to_mux = MASTER_AUDIO_FALLBACK
        if UNITY_EVENTS_JSON.exists():
            from build_unity_audio import build_synced_audio
            audio_to_mux = build_synced_audio(UNITY_EVENTS_JSON, UNITY_MASTER_AUDIO)
        encode_full_episode(
            frames_dir,
            STUDIO_ROOT / "output" / "how-escalators-fold-solid-stairs-flat_unity_24fps_1080x1920.mp4",
            audio_to_mux,
        )


if __name__ == "__main__":
    main()
