"""Post-render FFmpeg compositor: crisp Shorts ASS captions (0 em-dashes!) + 48kHz stereo master audio mux + QA sheets."""
from pathlib import Path
import json
import re
import subprocess


def _fmt_ass_time(sec: float) -> str:
    cs = max(0, int(round(sec * 100)))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _hex_to_ass_bgr(hex_rgb: str) -> str:
    h = hex_rgb.lstrip("#")
    if len(h) != 6:
        return "&H00FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H00{b}{g}{r}".upper()


def build_shorts_ass_subtitles(
    timeline_json: Path,
    out_ass: Path,
    width: int = 1080,
    height: int = 1920,
    font_name: str = "Arial Black",
    font_size: int = 64,
    margin_v: int = 320,
    callouts_json: Path | None = None,
) -> Path:
    """Convert timeline.json captions + optional minimalist cutaway callout pills into rock-steady ASS subtitles (0 em-dashes, ZERO word-scale jumping!)."""
    tl = json.loads(timeline_json.read_text(encoding="utf-8"))
    captions = tl.get("captions", [])

    # Scale typography proportionally so Review (360x640) and Final (1080x1920) have identical visual framing!
    scale_h = height / 1920.0
    fs = max(16, int(round(font_size * scale_h)))
    mv = max(40, int(round(margin_v * scale_h)))
    mlr = max(18, int(round(72 * scale_h)))
    outl = max(2, int(round(6 * scale_h)))
    shad = max(1, int(round(2 * scale_h)))

    fs_pill = max(12, int(round(38 * scale_h)))
    outl_pill = max(2, int(round(5 * scale_h)))

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{fs},&H00FFFFFF,&H0000FFFF,&H00121218,&H80000000,-1,0,0,0,100,100,0,0,1,{outl},{shad},2,{mlr},{mlr},{mv},1
Style: Callout,Arial,{fs_pill},&H00FFFFFF,&H00FFFFFF,&H0018120E,&H60000000,-1,0,0,0,100,100,0.8,0,3,{outl_pill},0,5,10,10,10,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    all_words = tl.get("words", [])
    for c in captions:
        raw = str(c.get("text", ""))
        clean = re.sub(r"[\u2013\u2014]+", "", raw).strip()
        if not clean:
            continue
        c_start = float(c["start"])
        c_end = float(c["end"])
        c_words = c.get("words")
        if not c_words and all_words:
            c_words = [
                w for w in all_words
                if float(w.get("end", 0.0)) > c_start + 0.01 and float(w.get("start", 0.0)) < c_end - 0.01
            ]
        tokens = [re.sub(r"[\u2013\u2014]+", "", t).strip() for t in clean.split()]
        tokens = [t for t in tokens if t]

        # Precompute a single fixed balanced line break (if > 19 chars) so lines NEVER re-wrap or shift between words!
        break_after = -1
        if len(clean) > 19 and len(tokens) >= 2:
            best_i, best_diff = -1, 10**9
            for k in range(len(tokens) - 1):
                l1 = len(" ".join(tokens[: k + 1]))
                l2 = len(" ".join(tokens[k + 1 :]))
                if abs(l1 - l2) < best_diff:
                    best_diff = abs(l1 - l2)
                    best_i = k
            break_after = best_i

        def _join_fixed(parts_list: list[str]) -> str:
            if break_after >= 0 and break_after < len(parts_list) - 1:
                return " ".join(parts_list[: break_after + 1]) + "\\N" + " ".join(parts_list[break_after + 1 :])
            return " ".join(parts_list)

        if c_words and len(c_words) == len(tokens):
            for idx, w in enumerate(c_words):
                ws = max(c_start, float(w.get("start", c_start)))
                we = min(c_end, float(c_words[idx + 1].get("start", c_end)) if idx + 1 < len(c_words) else c_end)
                if we <= ws:
                    we = min(c_end, ws + 0.04)
                parts = []
                for j, tok in enumerate(tokens):
                    esc = tok.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
                    # PURE color highlight at constant 100% scale (ZERO \fscx124\fscy124 width/height jumping!)
                    if j == idx:
                        parts.append(f"{{\\1c&H0038E0FF&}}{esc}{{\\1c&H00FFFFFF&}}")
                    else:
                        parts.append(esc)
                lines.append(f"Dialogue: 1,{_fmt_ass_time(ws)},{_fmt_ass_time(we)},Default,,0,0,0,,{_join_fixed(parts)}\n")
        else:
            esc_toks = [t.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}") for t in tokens]
            lines.append(f"Dialogue: 1,{_fmt_ass_time(c_start)},{_fmt_ass_time(c_end)},Default,,0,0,0,,{_join_fixed(esc_toks)}\n")

    # Optional minimalist cutaway callout pills (used ONLY for mechanical cutaway labels in Beats 5-6)
    c_path = callouts_json or (timeline_json.parent / "_callouts.json")
    if c_path.exists():
        callouts = json.loads(c_path.read_text(encoding="utf-8"))
        for co in callouts:
            txt = re.sub(r"[\u2013\u2014]+", "", str(co.get("text", ""))).strip()
            if not txt:
                continue
            st = _fmt_ass_time(float(co["start"]))
            en = _fmt_ass_time(float(co["end"]))
            px = int(round(float(co.get("x_norm", 0.5)) * width))
            py = int(round(float(co.get("y_norm", 0.25)) * height))
            col = _hex_to_ass_bgr(str(co.get("color", "#FDE047")))
            lines.append(
                f"Dialogue: 0,{st},{en},Callout,,0,0,0,,{{\\pos({px},{py})\\1c{col}\\3c&H181410&\\fad(180,180)}} {txt} \n"
            )

    out_ass.write_text("".join(lines), encoding="utf-8")
    return out_ass


def _escape_ffmpeg_filter_path(p: Path) -> str:
    """Escape Windows drive colons and backslashes for FFmpeg libass filter syntax."""
    s = str(p.resolve()).replace("\\", "/")
    return s.replace(":", "\\:")


def composite_final_video(
    raw_video: Path,
    master_audio: Path,
    timeline_json: Path,
    out_mp4: Path,
    width: int = 1080,
    height: int = 1920,
    burn_captions: bool = True,
) -> Path:
    """Burn crisp Shorts subtitles + mux 48kHz stereo master audio into the final broadcast MP4."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(raw_video), "-i", str(master_audio)]

    if burn_captions and timeline_json.exists():
        ass_path = raw_video.parent / "_captions.ass"
        build_shorts_ass_subtitles(timeline_json, ass_path, width=width, height=height)
        vf = f"ass='{_escape_ffmpeg_filter_path(ass_path)}'"
        cmd += ["-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]
    else:
        cmd += ["-c:v", "copy"]

    cmd += [
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-map", "0:v:0", "-map", "1:a:0",
        "-shortest",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)
    return out_mp4


def composite_frames_to_video(
    frames_dir: Path,
    master_audio: Path | None,
    timeline_json: Path | None,
    out_mp4: Path,
    fps: int = 30,
    width: int = 1080,
    height: int = 1920,
    burn_captions: bool = True,
    start_frame: int = 1,
    num_frames: int | None = None,
    pattern: str = "frame_%05d.png",
    crf: int = 18,
) -> Path:
    """Assemble cached PNG frame sequence (+ optional ASS captions & 48kHz stereo master audio) into MP4 in seconds."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-framerate", str(fps),
        "-start_number", str(start_frame),
        "-i", str(frames_dir / pattern),
    ]
    has_audio = master_audio is not None and master_audio.exists()
    if has_audio:
        if start_frame > 1:
            cmd += ["-ss", f"{(start_frame - 1) / float(fps):.4f}"]
        cmd += ["-i", str(master_audio)]

    if num_frames is not None and num_frames > 0:
        cmd += ["-frames:v", str(num_frames)]

    if burn_captions and timeline_json is not None and timeline_json.exists() and start_frame == 1 and num_frames is None:
        ass_path = timeline_json.parent / "_captions.ass"
        build_shorts_ass_subtitles(timeline_json, ass_path, width=width, height=height)
        vf = f"ass='{_escape_ffmpeg_filter_path(ass_path)}'"
        cmd += ["-vf", vf]

    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p"]

    if has_audio:
        cmd += [
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-map", "0:v:0", "-map", "1:a:0",
            "-shortest",
        ]
    else:
        cmd += ["-an"]

    cmd.append(str(out_mp4))
    subprocess.run(cmd, check=True)
    return out_mp4


def seed_frame_cache_from_video(
    raw_video: Path,
    frames_dir: Path,
    start_frame: int = 1,
    overwrite: bool = False,
    pattern: str = "frame_%05d.png",
) -> int:
    """Populate a per-frame PNG cache directory from an already-rendered raw MP4 (zero re-rendering!)."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    if not overwrite and any(frames_dir.glob("frame_*.png")):
        return len(list(frames_dir.glob("frame_*.png")))
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(raw_video),
            "-start_number", str(start_frame),
            "-compression_level", "3",
            str(frames_dir / pattern),
        ],
        check=True,
    )
    return len(list(frames_dir.glob("frame_*.png")))


def make_contact_sheet_from_video(video_path: Path, out_jpg: Path, cols: int = 4, rows: int = 2) -> Path:
    """Extract an evenly spaced cols x rows contact sheet JPEG from a rendered QA video for instant inspection."""
    probe = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(video_path),
        ],
        text=True,
    ).strip()
    dur = max(0.5, float(probe))
    n_tiles = cols * rows
    fps_sample = n_tiles / dur
    vf = f"fps={fps_sample:.5f},scale=360:-1,tile={cols}x{rows}"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(video_path), "-vf", vf, "-frames:v", "1", "-q:v", "3", str(out_jpg)],
        check=True,
    )
    return out_jpg
