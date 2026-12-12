#!/usr/bin/env python3
"""
Local GPU worker for Qwen3-TTS-12Hz-1.7B-Base voice cloning (runs inside .venv_tts on CUDA).
Locks permanently to the saved velvet_alto_5_silky21s.wav speaker embedding using:
  - x_vector_only_mode=True (preserves full uncompressed studio air & velvety breathiness!)
  - non_streaming_mode=True (full-sentence lookahead prosody & natural 0.65-0.85s pauses!)
  - temperature=0.82, top_p=0.95, top_k=50, subtalker_temperature=0.78, repetition_penalty=1.04
  - ZERO silenceremove (only 15ms click-free edge fades + gentle paragraph breath gap!)
"""

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel


def get_dur(wav_path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(wav_path),
        ],
        text=True,
    ).strip()
    return float(out)


def apply_click_free_edges(wav: np.ndarray, sr: int, fade_ms: float = 15.0) -> np.ndarray:
    """Apply subtle 15ms cosine fade-in/out on chunk edges without cutting natural breaths."""
    out = np.asarray(wav, dtype=np.float32).copy()
    n = int(sr * fade_ms / 1000.0)
    if n > 0 and len(out) > n * 2:
        t = np.linspace(0.0, np.pi * 0.5, n, dtype=np.float32)
        out[:n] *= np.sin(t) ** 2
        out[-n:] *= np.cos(t) ** 2
    return out


def trim_excessive_leading_dead_air(wav: np.ndarray, sr: int, max_lead_s: float = 0.20) -> np.ndarray:
    """Only cap abnormally long dead silence at start (>0.20s) without touching any soft breath."""
    abs_w = np.abs(wav)
    nz = np.where(abs_w > 0.0025)[0]
    if len(nz) == 0:
        return wav
    first_idx = int(nz[0])
    keep_lead = int(sr * max_lead_s)
    if first_idx > keep_lead:
        return wav[first_idx - keep_lead :]
    return wav


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True, help="JSON file with chunks, ref_wav, ref_txt, out_dir")
    args = parser.parse_args()

    cfg = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    chunks: list[str] = cfg["chunks"]
    ref_wav = str(cfg["ref_wav"])
    ref_txt = str(cfg.get("ref_txt", "")).strip()
    out_dir = Path(cfg["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    x_vector_only = bool(cfg.get("x_vector_only_mode", True))
    non_streaming = bool(cfg.get("non_streaming_mode", True))
    batch_size = int(cfg.get("batch_size", 2))
    seed = int(cfg.get("seed", 42))
    temperature = float(cfg.get("temperature", 0.82))
    top_p = float(cfg.get("top_p", 0.95))
    top_k = int(cfg.get("top_k", 50))
    subtalker_temperature = float(cfg.get("subtalker_temperature", 0.68))
    repetition_penalty = float(cfg.get("repetition_penalty", 1.02))
    paragraph_gap_s = float(cfg.get("paragraph_gap_s", 0.26))
    lava_sr_48k = bool(cfg.get("lava_sr_48k", False))
    lava_sr_cutoff_hz = int(cfg.get("lava_sr_cutoff_hz", 11000))

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if device.startswith("cuda") else torch.float32
    print(f"[qwen3-clone] Loading Qwen/Qwen3-TTS-12Hz-1.7B-Base on {device} ({dtype})...", flush=True)

    try:
        model = Qwen3TTSModel.from_pretrained(
            "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
            device_map=device,
            dtype=dtype,
            local_files_only=True,
        )
    except Exception:
        model = Qwen3TTSModel.from_pretrained(
            "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
            device_map=device,
            dtype=dtype,
        )

    mode_str = "x-vector" if x_vector_only else "ICL"
    print(
        f"[qwen3-clone] Locking permanent {mode_str} voice prompt from {Path(ref_wav).name} "
        f"(non_streaming={non_streaming}, temp={temperature}, sub_temp={subtalker_temperature}, top_p={top_p}, top_k={top_k}, rep={repetition_penalty})...",
        flush=True,
    )
    prompt_items = model.create_voice_clone_prompt(
        ref_audio=ref_wav,
        ref_text=None if x_vector_only else ref_txt,
        x_vector_only_mode=x_vector_only,
    )
    single_prompt = prompt_items[0]

    lava_enhancer = None
    if lava_sr_48k:
        try:
            import torchaudio
            from LavaSR.model import LavaEnhance2
            from LavaSR.enhancer.linkwitz_merge import FastLRMerge

            lava_dev = "cuda" if torch.cuda.is_available() else "cpu"
            print(f"[qwen3-clone] Loading LavaEnhance2 48kHz studio-mic super-resolution on {lava_dev} (cutoff={lava_sr_cutoff_hz}Hz)...", flush=True)
            lava_enhancer = LavaEnhance2(device=lava_dev)
            lava_enhancer.bwe_model.lr_refiner = FastLRMerge(device=lava_dev, cutoff=lava_sr_cutoff_hz, transition_bins=1024)
        except Exception as e:
            print(f"[qwen3-clone] Warning: LavaEnhance2 unavailable ({e}); falling back to 48kHz ffmpeg resample.", flush=True)
            lava_enhancer = None

    chunk_meta = []
    total = len(chunks)
    for b_start in range(0, total, batch_size):
        b_texts = chunks[b_start : b_start + batch_size]
        b_len = len(b_texts)
        torch.manual_seed(seed + b_start)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed + b_start)

        wavs, sr = model.generate_voice_clone(
            text=b_texts,
            language=["English"] * b_len,
            voice_clone_prompt=[single_prompt] * b_len,
            non_streaming_mode=non_streaming,
            do_sample=True,
            temperature=temperature,
            top_p=top_p,
            top_k=top_k,
            subtalker_temperature=subtalker_temperature,
            repetition_penalty=repetition_penalty,
            max_new_tokens=1536,
        )

        for j, (ch_text, wav_arr) in enumerate(zip(b_texts, wavs)):
            idx = b_start + j
            raw_p = out_dir / f"chunk_{idx:03d}_raw.wav"
            proc_p = out_dir / f"chunk_{idx:03d}.wav"

            # Sanity-check duration vs word count (~0.24s to 1.05s per word)
            n_words = max(1, len(ch_text.split()))
            raw_dur = len(wav_arr) / float(sr)
            if raw_dur < n_words * 0.22 or raw_dur > n_words * 1.10 + 4.5:
                print(
                    f"[qwen3-clone] Chunk {idx} duration anomaly ({raw_dur:.2f}s for {n_words}w) -> retrying solo...",
                    flush=True,
                )
                torch.manual_seed(seed + 1000 + idx)
                if torch.cuda.is_available():
                    torch.cuda.manual_seed_all(seed + 1000 + idx)
                r_wavs, r_sr = model.generate_voice_clone(
                    text=ch_text,
                    language="English",
                    voice_clone_prompt=[single_prompt],
                    non_streaming_mode=non_streaming,
                    do_sample=True,
                    temperature=temperature,
                    top_p=top_p,
                    top_k=top_k,
                    subtalker_temperature=subtalker_temperature,
                    repetition_penalty=repetition_penalty,
                    max_new_tokens=1536,
                )
                wav_arr, sr = r_wavs[0], r_sr

            # Preserve 100% of natural breaths & trailing decay (ZERO silenceremove!)
            clean_wav = trim_excessive_leading_dead_air(wav_arr, sr, max_lead_s=0.14 if idx == 0 else 0.10)
            clean_wav = apply_click_free_edges(clean_wav, sr, fade_ms=18.0)

            out_sr = sr
            if lava_enhancer is not None:
                import torchaudio
                lava_dev = "cuda" if torch.cuda.is_available() else "cpu"
                wt = torch.from_numpy(np.asarray(clean_wav, dtype=np.float32)).unsqueeze(0).to(lava_dev)
                wt48 = torchaudio.functional.resample(wt, sr, 48000)
                with torch.no_grad():
                    sr_arr = lava_enhancer.bwe_model.infer(wt48).reshape(-1).cpu().numpy()
                peak = float(np.max(np.abs(sr_arr))) + 1e-8
                if peak > 0.95:
                    sr_arr = sr_arr * (0.92 / peak)
                clean_wav = apply_click_free_edges(sr_arr, 48000, fade_ms=15.0)
                out_sr = 48000

            if idx < total - 1 and paragraph_gap_s > 0.0:
                pad = np.zeros(int(round(out_sr * paragraph_gap_s)), dtype=np.float32)
                clean_wav = np.concatenate([clean_wav, pad])
            sf.write(str(raw_p), clean_wav, out_sr, subtype="PCM_24")

            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(raw_p), "-ar", "48000", "-ac", "1", "-c:a", "pcm_s24le", str(proc_p)],
                check=True,
            )

            dur = get_dur(proc_p)
            chunk_meta.append({"idx": idx, "text": ch_text, "wav": str(proc_p), "dur": dur})
            print(f"[qwen3-clone] Chunk {idx+1}/{total} ({n_words}w) -> {dur:.2f}s", flush=True)

    meta_path = out_dir / "chunks_meta.json"
    meta_path.write_text(json.dumps(chunk_meta, indent=2), encoding="utf-8")
    print(f"[qwen3-clone] Complete: {total} chunks -> {meta_path}", flush=True)


if __name__ == "__main__":
    main()
