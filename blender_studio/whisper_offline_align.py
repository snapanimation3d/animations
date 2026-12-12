"""Isolated offline faster-whisper word aligner for Blender Studio (resolves local HF cache snapshot directly)."""
import argparse
import json
import os
import sys
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT / "scripts"))

from faster_whisper import WhisperModel
from whisper_align import align_script_to_whisper


def _find_local_whisper(model_name: str) -> str:
    hub_dir = Path.home() / ".cache" / "huggingface" / "hub" / f"models--Systran--faster-whisper-{model_name}" / "snapshots"
    snaps = sorted([p for p in hub_dir.iterdir() if p.is_dir()]) if hub_dir.exists() else []
    return str(snaps[-1]) if snaps else model_name


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", required=True)
    parser.add_argument("--script-file", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--model", default="small.en")
    args = parser.parse_args()

    script_text = Path(args.script_file).read_text(encoding="utf-8")
    try:
        import torch
        use_cuda = torch.cuda.is_available()
    except Exception:
        use_cuda = False

    device = "cuda" if use_cuda else "cpu"
    compute = "float16" if use_cuda else "int8"
    local_m = _find_local_whisper(args.model)
    print(f"[align-offline] Loading faster-whisper '{local_m}' on {device} ({compute})...", flush=True)
    wm = WhisperModel(local_m, device=device, compute_type=compute, local_files_only=True)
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

    # Guard against zero-duration words caused when Whisper assigns identical timestamps to adjacent words!
    min_word_dur = 0.08
    total_d = float(info.duration)
    for i, w in enumerate(aligned):
        s = float(w["start"])
        e = float(w["end"])
        if e - s < min_word_dur:
            nxt_s = float(aligned[i + 1]["start"]) if i + 1 < len(aligned) else total_d
            prev_e = float(aligned[i - 1]["end"]) if i > 0 else 0.0
            if nxt_s - s >= min_word_dur:
                e = min(nxt_s, s + min_word_dur)
            elif e - prev_e >= min_word_dur:
                s = max(prev_e, e - min_word_dur)
            else:
                mid = 0.5 * (s + e)
                s = max(prev_e, mid - min_word_dur * 0.5)
                e = min(total_d, max(s + 0.05, mid + min_word_dur * 0.5))
                if i + 1 < len(aligned) and float(aligned[i + 1]["start"]) < e:
                    aligned[i + 1]["start"] = round(e, 4)
            w["start"] = round(s, 4)
            w["end"] = round(e, 4)

    Path(args.out).write_text(json.dumps(aligned, indent=2), encoding="utf-8")
    print(f"[align-offline] Aligned {len(aligned)} script words from {len(whisper_words)} Whisper tokens (dur={info.duration:.2f}s) -> {args.out}", flush=True)


if __name__ == "__main__":
    main()
