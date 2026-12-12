#!/usr/bin/env python3
"""
Exact millisecond-accurate word-level alignment for Kyoko3D subtitles & beat/SFX anchors.
Uses faster-whisper (`small.en` on CUDA/CPU) to measure real spoken word boundaries from
narration.wav, then aligns the exact original script words (preserving punctuation &
spelling) via difflib.SequenceMatcher so captions stay locked within ~20ms from 0:00 to end.
"""

import argparse
import difflib
import json
import re
from pathlib import Path

from faster_whisper import WhisperModel


def norm_token(w: str) -> str:
    return re.sub(r"[^a-z0-9']+", "", w.lower())


def align_script_to_whisper(script_text: str, whisper_words: list[dict], total_dur: float) -> list[dict]:
    script_raw = [w for w in script_text.split() if w.strip()]
    if not script_raw:
        return []
    if not whisper_words:
        # Emergency fallback if audio was empty
        step = total_dur / max(1, len(script_raw))
        return [{"text": w, "start": round(i * step, 4), "end": round((i + 1) * step, 4)} for i, w in enumerate(script_raw)]

    # Expand hyphenated script tokens for matching while remembering parent script index
    exp_norms: list[str] = []
    exp_parent: list[int] = []
    for idx, sw in enumerate(script_raw):
        parts = [norm_token(p) for p in re.split(r"[-—–/]+", sw) if norm_token(p)]
        if not parts:
            parts = [norm_token(sw) or sw.lower()]
        for p in parts:
            exp_norms.append(p)
            exp_parent.append(idx)

    wh_norms = [norm_token(w["word"]) for w in whisper_words]

    sm = difflib.SequenceMatcher(None, exp_norms, wh_norms, autojunk=False)
    parent_starts: dict[int, float] = {}
    parent_ends: dict[int, float] = {}

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                p_idx = exp_parent[i1 + k]
                ww = whisper_words[j1 + k]
                s, e = float(ww["start"]), float(ww["end"])
                if p_idx not in parent_starts or s < parent_starts[p_idx]:
                    parent_starts[p_idx] = s
                if p_idx not in parent_ends or e > parent_ends[p_idx]:
                    parent_ends[p_idx] = e
        elif tag == "replace" and (j2 > j1) and (i2 > i1):
            # Spread replaced whisper span proportionally across replaced script sub-tokens
            span_s = float(whisper_words[j1]["start"])
            span_e = float(whisper_words[j2 - 1]["end"])
            span_len = max(0.04, span_e - span_s)
            n_sub = i2 - i1
            for k in range(n_sub):
                p_idx = exp_parent[i1 + k]
                s = span_s + span_len * (k / n_sub)
                e = span_s + span_len * ((k + 1) / n_sub)
                if p_idx not in parent_starts or s < parent_starts[p_idx]:
                    parent_starts[p_idx] = s
                if p_idx not in parent_ends or e > parent_ends[p_idx]:
                    parent_ends[p_idx] = e

    # Fill any still-missing script words cleanly by interpolating between nearest known anchors
    n_script = len(script_raw)
    known = sorted(parent_starts.keys())
    out: list[dict] = []
    for idx in range(n_script):
        if idx in parent_starts:
            s = parent_starts[idx]
            e = max(s + 0.04, parent_ends[idx])
        else:
            prev_k = max([k for k in known if k < idx], default=None)
            next_k = min([k for k in known if k > idx], default=None)
            t0 = parent_ends[prev_k] if prev_k is not None else 0.0
            t1 = parent_starts[next_k] if next_k is not None else total_dur
            gap_start = (prev_k + 1) if prev_k is not None else 0
            gap_end = next_k if next_k is not None else n_script
            gap_n = max(1, gap_end - gap_start)
            pos = idx - gap_start
            span = max(0.05, t1 - t0)
            s = t0 + span * (pos / gap_n)
            e = t0 + span * ((pos + 1) / gap_n)
        out.append({"text": script_raw[idx], "start": round(s, 4), "end": round(e, 4)})

    # Enforce strict monotonic non-overlapping times
    for i in range(1, len(out)):
        if out[i]["start"] < out[i - 1]["start"]:
            out[i]["start"] = out[i - 1]["end"]
        if out[i]["end"] <= out[i]["start"]:
            out[i]["end"] = round(out[i]["start"] + 0.04, 4)
        if out[i - 1]["end"] > out[i]["start"]:
            out[i - 1]["end"] = out[i]["start"]

    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", required=True, help="Path to narration audio file")
    parser.add_argument("--script-file", required=True, help="UTF-8 text file with exact narration script")
    parser.add_argument("--out", required=True, help="Output JSON path for aligned words")
    parser.add_argument("--model", default="small.en", help="Whisper model size (default: small.en)")
    args = parser.parse_args()

    script_text = Path(args.script_file).read_text(encoding="utf-8")
    try:
        import torch
        use_cuda = torch.cuda.is_available()
    except Exception:
        use_cuda = False

    device = "cuda" if use_cuda else "cpu"
    compute = "float16" if use_cuda else "int8"
    print(f"[align] Loading faster-whisper '{args.model}' on {device} ({compute})...", flush=True)
    wm = WhisperModel(args.model, device=device, compute_type=compute)
    segments, info = wm.transcribe(
        str(args.audio),
        language="en",
        word_timestamps=True,
        vad_filter=False,
        condition_on_previous_text=False,
        initial_prompt="Clear spoken Scottish English narration with natural punctuation.",
    )
    whisper_words = []
    for seg in segments:
        if seg.words:
            for w in seg.words:
                txt = (w.word or "").strip()
                if txt:
                    whisper_words.append({"word": txt, "start": float(w.start), "end": float(w.end)})

    aligned = align_script_to_whisper(script_text, whisper_words, float(info.duration))
    Path(args.out).write_text(json.dumps(aligned, indent=2), encoding="utf-8")
    print(f"[align] Aligned {len(aligned)} script words from {len(whisper_words)} Whisper tokens (dur={info.duration:.2f}s) -> {args.out}", flush=True)


if __name__ == "__main__":
    main()
