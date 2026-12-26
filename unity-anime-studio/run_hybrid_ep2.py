"""One-command Hybrid Studio Runner: Blender Bake -> Unity 6 URP 17 GPU Render!

Usage:
  python run_hybrid_ep2.py --mode previews   # 8 key 1080x1920 stills (~15s in Unity!) + contact sheet
  python run_hybrid_ep2.py --mode review     # Full 2m06s 540x960 24fps review MP4 w/ audio & steady subtitles (~35s in Unity!)
  python run_hybrid_ep2.py --mode full       # Full 2m06s 1080x1920 24fps 4xMSAA YouTube MP4 (~75s in Unity!)
  python run_hybrid_ep2.py --rebake --mode full  # Re-export verified Blender scene first, then GPU-render in Unity
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path
from PIL import Image, ImageDraw

STUDIO_ROOT = Path(r"C:\Users\MainUser\.gemini\antigravity\scratch\unity-anime-studio")
BLENDER_REPO = Path(r"C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim")
BLENDER_EXE = BLENDER_REPO / "tools/blender/blender.exe"
UNITY_EXE = Path(r"C:\Users\MainUser\AppData\Local\UnityEditors\6000.0.85f2\Editor\Unity.exe")
EP2_BUILD = BLENDER_REPO / "build/invented-escalator-blender-fluid"
OUT_BLENDER = BLENDER_REPO / "output"

sys.path.insert(0, str(BLENDER_REPO))


def ensure_steady_subtitles() -> tuple[Path, Path]:
    from blender_studio.hud_compositor import build_shorts_ass_subtitles
    tl_path = EP2_BUILD / "timeline.json"
    ass_1080 = EP2_BUILD / "_captions.ass"
    ass_rev = EP2_BUILD / "_captions_hybrid_review.ass"
    build_shorts_ass_subtitles(tl_path, ass_1080, width=1080, height=1920)
    build_shorts_ass_subtitles(tl_path, ass_rev, width=540, height=960)
    return ass_1080, ass_rev


def run_blender_export() -> None:
    print("[hybrid] Baking verified Blender v35 scene -> ep2_hybrid/ ...")
    t0 = time.time()
    subprocess.run(
        [str(BLENDER_EXE), "-b", "--python", str(BLENDER_REPO / "scripts/export_ep2_to_unity_hybrid.py")],
        check=True,
    )
    print(f"[hybrid] Blender export finished in {time.time() - t0:.1f}s")


def run_unity_hybrid(mode: str, out_path: Path, ass_path: Path, rebuild: bool = False, preview_frames: str = "") -> None:
    method_map = {
        "previews": "AnimeStudio.Editor.HybridSceneBuilder.RenderPreviews",
        "review":   "AnimeStudio.Editor.HybridSceneBuilder.RenderReview",
        "full":     "AnimeStudio.Editor.HybridSceneBuilder.RenderFull",
    }
    log_path = STUDIO_ROOT / "output" / f"ep2_hybrid_{mode}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(UNITY_EXE),
        "-batchmode",
        "-projectPath", str(STUDIO_ROOT),
        "-executeMethod", method_map[mode],
        "-hybridOut", str(out_path),
        "-hybridAss", str(ass_path),
        "-hybridAudio", str(EP2_BUILD / "master_audio.wav"),
        "-logFile", str(log_path),
    ]
    if rebuild:
        cmd.append("-rebuildScene")
    if preview_frames:
        cmd.extend(["-previewFrames", preview_frames])
    print(f"[hybrid-unity] Launching {method_map[mode]} -> {out_path}")
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=str(STUDIO_ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    dt = time.time() - t0
    print(f"[hybrid-unity] Exit {proc.returncode} in {dt:.1f}s (log: {log_path})")
    if proc.returncode != 0:
        if log_path.exists():
            tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-60:]
            print("\n".join(tail))
        raise RuntimeError(f"Unity failed with exit code {proc.returncode}")


def make_preview_sheet(prev_dir: Path, out_sheet: Path) -> None:
    files = sorted(prev_dir.glob("frame_*.png"))
    if not files:
        raise FileNotFoundError(f"No hybrid preview PNGs in {prev_dir}")
    cw, ch = 360, 640
    cols = 4
    rows = (len(files) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cw, rows * ch), (14, 14, 18))
    draw = ImageDraw.Draw(sheet)
    for i, fp in enumerate(files):
        im = Image.open(fp).convert("RGB").resize((cw, ch), Image.Resampling.LANCZOS)
        r, c = divmod(i, cols)
        sheet.paste(im, (c * cw, r * ch))
        draw.rectangle([c * cw, r * ch, c * cw + 200, r * ch + 28], fill=(0, 0, 0))
        draw.text((c * cw + 8, r * ch + 6), f"UNITY HYBRID {fp.stem}", fill=(120, 255, 220))
    sheet.save(out_sheet, quality=92)
    print(f"[hybrid] Saved preview contact sheet: {out_sheet}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["previews", "review", "full"], default="previews")
    ap.add_argument("--rebake", action="store_true")
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--out", default="")
    ap.add_argument("--preview-frames", default="")
    args = ap.parse_args()

    if args.rebake:
        run_blender_export()

    ass_1080, ass_rev = ensure_steady_subtitles()
    if args.mode == "previews":
        pdir = STUDIO_ROOT / "output/ep2_hybrid_previews"
        if pdir.exists():
            for old_png in pdir.glob("frame_*.png"):
                old_png.unlink()
        run_unity_hybrid("previews", pdir, ass_1080, rebuild=args.rebuild, preview_frames=args.preview_frames)
        make_preview_sheet(pdir, pdir / "hybrid_previews_sheet.jpg")
    elif args.mode == "review":
        out_mp4 = Path(args.out) if args.out else (OUT_BLENDER / "how-escalators-fold-solid-stairs-flat_hybrid_v1_review_540x960.mp4")
        run_unity_hybrid("review", out_mp4, ass_rev, rebuild=args.rebuild)
        print(f"[hybrid] REVIEW MP4 READY: {out_mp4} ({out_mp4.stat().st_size / 1e6:.1f} MB)")
    else:
        out_mp4 = Path(args.out) if args.out else (OUT_BLENDER / "how-escalators-fold-solid-stairs-flat_hybrid_v1_24fps_1080x1920.mp4")
        run_unity_hybrid("full", out_mp4, ass_1080, rebuild=args.rebuild)
        print(f"[hybrid] FINAL 1080x1920 MP4 READY: {out_mp4} ({out_mp4.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
