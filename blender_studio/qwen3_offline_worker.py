"""Isolated offline Qwen3-TTS local-snapshot worker for Blender Studio (zero network calls, identical parameters)."""
import argparse
import json
import os
import subprocess
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import numpy as np
import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel


def _find_local_hf_snapshot(repo_dir_name: str) -> str:
    hub_dir = Path.home() / ".cache" / "huggingface" / "hub" / repo_dir_name / "snapshots"
    snaps = sorted([p for p in hub_dir.iterdir() if p.is_dir()]) if hub_dir.exists() else []
    if not snaps:
        raise FileNotFoundError(f"No local HF snapshot found under {hub_dir}")
    return str(snaps[-1])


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
    out = np.asarray(wav, dtype=np.float32).copy()
    n = int(sr * fade_ms / 1000.0)
    if n > 0 and len(out) > n * 2:
        t = np.linspace(0.0, np.pi * 0.5, n, dtype=np.float32)
        out[:n] *= np.sin(t) ** 2
        out[-n:] *= np.cos(t) ** 2
    return out


def trim_excessive_leading_dead_air(wav: np.ndarray, sr: int, max_lead_s: float = 0.20) -> np.ndarray:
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
    parser.add_argument("--manifest", required=True)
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
    local_qwen = _find_local_hf_snapshot("models--Qwen--Qwen3-TTS-12Hz-1.7B-Base")
    print(f"[qwen3-offline] Loading local snapshot {local_qwen} on {device} ({dtype})...", flush=True)

    model = Qwen3TTSModel.from_pretrained(
        local_qwen,
        device_map=device,
        dtype=dtype,
        local_files_only=True,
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
            local_lava = _find_local_hf_snapshot("models--YatharthS--LavaSR")
            print(f"[qwen3-offline] Loading LavaEnhance2 from {local_lava} on {lava_dev}...", flush=True)
            lava_enhancer = LavaEnhance2(model_path=local_lava, device=lava_dev)
            lava_enhancer.bwe_model.lr_refiner = FastLRMerge(device=lava_dev, cutoff=lava_sr_cutoff_hz, transition_bins=1024)
        except Exception as e:
            try:
                from LavaSR.model import LavaEnhance2
                from LavaSR.enhancer.linkwitz_merge import FastLRMerge
                lava_dev = "cuda" if torch.cuda.is_available() else "cpu"
                lava_enhancer = LavaEnhance2(device=lava_dev)
                lava_enhancer.bwe_model.lr_refiner = FastLRMerge(device=lava_dev, cutoff=lava_sr_cutoff_hz, transition_bins=1024)
            except Exception as e2:
                print(f"[qwen3-offline] Warning: LavaEnhance2 unavailable ({e} / {e2}); using 48kHz ffmpeg resample.", flush=True)
                lava_enhancer = None

    import time as _time
    chunk_meta = []
    total = len(chunks)
    for b_start in range(0, total, batch_size):
        t_ch0 = _time.perf_counter()
        b_texts = chunks[b_start : b_start + batch_size]
        b_len = len(b_texts)
        torch.manual_seed(seed + b_start)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed + b_start)
            torch.cuda.empty_cache()

        batch_max_words = max(max(1, len(t.split())) for t in b_texts)
        batch_max_tokens = min(640, max(240, int(batch_max_words * 9 + 95)))
        print(f"[qwen3-offline] Generating chunk {b_start+1}/{total} ({batch_max_words}w, cap={batch_max_tokens}tok)...", flush=True)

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
            max_new_tokens=batch_max_tokens,
        )

        for j, (ch_text, wav_arr) in enumerate(zip(b_texts, wavs)):
            idx = b_start + j
            raw_p = out_dir / f"chunk_{idx:03d}_raw.wav"
            proc_p = out_dir / f"chunk_{idx:03d}.wav"

            n_words = max(1, len(ch_text.split()))
            raw_dur = len(wav_arr) / float(sr)
            max_ok_dur = n_words * 0.72 + 4.0
            for retry_k in range(2):
                if not (raw_dur < n_words * 0.22 or raw_dur > max_ok_dur):
                    break
                print(f"[qwen3-offline] Chunk {idx} duration anomaly ({raw_dur:.2f}s for {n_words}w) -> retrying solo #{retry_k+1}...", flush=True)
                torch.manual_seed(seed + 1000 * (retry_k + 1) + idx)
                if torch.cuda.is_available():
                    torch.cuda.manual_seed_all(seed + 1000 * (retry_k + 1) + idx)
                r_wavs, r_sr = model.generate_voice_clone(
                    text=ch_text,
                    language="English",
                    voice_clone_prompt=[single_prompt],
                    non_streaming_mode=non_streaming,
                    do_sample=True,
                    temperature=max(0.78, temperature - 0.04 * retry_k),
                    top_p=top_p,
                    top_k=top_k,
                    subtalker_temperature=max(0.72, subtalker_temperature - 0.04 * retry_k),
                    repetition_penalty=max(repetition_penalty, 1.04),
                    max_new_tokens=min(620, max(240, int(n_words * 10 + 95))),
                )
                wav_arr, sr = r_wavs[0], r_sr
                raw_dur = len(wav_arr) / float(sr)

            clean_wav = trim_excessive_leading_dead_air(wav_arr, sr, max_lead_s=0.14 if idx == 0 else 0.10)
            # Append 45ms trailing silence pad BEFORE edge fade-out so final voiceless fricatives (/f/, /s/, /t/) NEVER attenuate!
            trail_pad = np.zeros(int(round(sr * 0.045)), dtype=np.float32)
            clean_wav = np.concatenate([np.asarray(clean_wav, dtype=np.float32), trail_pad])
            clean_wav = apply_click_free_edges(clean_wav, sr, fade_ms=15.0)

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
                sr_pad = np.zeros(int(round(48000 * 0.030)), dtype=np.float32)
                clean_wav = apply_click_free_edges(np.concatenate([sr_arr, sr_pad]), 48000, fade_ms=12.0)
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
            print(f"[qwen3-offline] Chunk {idx+1}/{total} ({n_words}w) -> {dur:.2f}s", flush=True)

    meta_path = out_dir / "chunks_meta.json"
    meta_path.write_text(json.dumps(chunk_meta, indent=2), encoding="utf-8")
    print(f"[qwen3-offline] Complete: {total} chunks -> {meta_path}", flush=True)


if __name__ == "__main__":
    main()
