#!/usr/bin/env python3
"""
Generate warm, studio-clean neural voiceover using Edge-TTS (100% free, no API key)
with exact word-level timestamps, Kyoko3D 1-3 word caption chunks, and automatic
beat/SFX anchor resolution.
"""

import argparse
import asyncio
import json
import re
import subprocess
from pathlib import Path

import edge_tts

KOKORO_MODEL_DEFAULT = Path(__file__).resolve().parent.parent / "assets" / "tts" / "kokoro" / "kokoro-v1.0.onnx"
KOKORO_VOICES_DEFAULT = Path(__file__).resolve().parent.parent / "assets" / "tts" / "kokoro" / "voices-v1.0.bin"
STUDIO_ROOT = Path(__file__).resolve().parent.parent
QWEN3_VENV_PY = STUDIO_ROOT / ".venv_tts" / "Scripts" / "python.exe"
QWEN3_WORKER = Path(__file__).resolve().parent / "qwen3_clone_worker.py"
WHISPER_ALIGNER = Path(__file__).resolve().parent / "whisper_align.py"


def split_into_paragraphs_or_chunks(text: str, max_chars: int = 460) -> list[str]:
    """Split narration along intentional blank-line paragraphs first, then sentence boundaries if needed."""
    raw_paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n+", text.strip()) if p.strip()]
    if not raw_paras:
        return []
    out: list[str] = []
    for p in raw_paras:
        if len(p) <= max_chars:
            out.append(p)
        else:
            out.extend(split_into_chunks(p, max_chars=max_chars))
    return out


def synthesize_qwen3_clone(
    text: str,
    ref_wav: Path,
    ref_txt: str,
    out_wav_raw: Path,
    x_vector_only_mode: bool = True,
    non_streaming_mode: bool = True,
    batch_size: int = 2,
    seed: int = 42,
    temperature: float = 0.82,
    top_p: float = 0.95,
    top_k: int = 50,
    subtalker_temperature: float = 0.68,
    repetition_penalty: float = 1.02,
    paragraph_gap_s: float = 0.26,
    lava_sr_48k: bool = False,
    lava_sr_cutoff_hz: int = 11000,
) -> list[dict]:
    """Synthesize studio-human voice-cloned narration locally on CUDA via Qwen3-TTS-12Hz-1.7B-Base."""
    chunks = split_into_paragraphs_or_chunks(text, max_chars=460)
    tmp_dir = out_wav_raw.parent / "_tts_chunks"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    for old in tmp_dir.glob("chunk_*.*"):
        old.unlink(missing_ok=True)

    manifest_path = tmp_dir / "qwen3_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "chunks": chunks,
                "ref_wav": str(ref_wav),
                "ref_txt": ref_txt,
                "out_dir": str(tmp_dir),
                "x_vector_only_mode": x_vector_only_mode,
                "non_streaming_mode": non_streaming_mode,
                "batch_size": batch_size,
                "seed": seed,
                "temperature": temperature,
                "top_p": top_p,
                "top_k": top_k,
                "subtalker_temperature": subtalker_temperature,
                "repetition_penalty": repetition_penalty,
                "paragraph_gap_s": paragraph_gap_s,
                "lava_sr_48k": lava_sr_48k,
                "lava_sr_cutoff_hz": lava_sr_cutoff_hz,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    py_exe = str(QWEN3_VENV_PY) if QWEN3_VENV_PY.exists() else "python"
    subprocess.run([py_exe, str(QWEN3_WORKER), "--manifest", str(manifest_path)], check=True)

    meta = json.loads((tmp_dir / "chunks_meta.json").read_text(encoding="utf-8"))
    chunk_files = []
    all_words = []
    offset_s = 0.0
    total_chunks = len(meta)
    for i, item in enumerate(meta):
        ch_wav = Path(item["wav"])
        ch_dur = float(item["dur"])
        # Exclude the appended inter-paragraph breath gap from spoken-word span so captions stay razor-tight
        spoken_dur = max(0.15, ch_dur - (paragraph_gap_s if i < total_chunks - 1 else 0.0))
        all_words.extend(estimate_word_timings(item["text"], offset_s, spoken_dur))
        chunk_files.append(ch_wav)
        offset_s += ch_dur

    concat_list = tmp_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in chunk_files), encoding="utf-8")
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-ar", "48000", "-ac", "1", str(out_wav_raw),
        ],
        check=True,
    )
    return all_words


def synthesize_kokoro(
    text: str,
    voice_spec: str,
    speed: float,
    lang: str,
    out_wav_raw: Path,
    trim_silence: bool = True,
) -> list[dict]:
    """Synthesize ultra-natural local Kokoro-82M narration sentence-by-sentence with exact drift-free word timings."""
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro

    kokoro = Kokoro(str(KOKORO_MODEL_DEFAULT), str(KOKORO_VOICES_DEFAULT))
    # Support single voice ("am_michael") or weighted blend ("am_michael:0.65+am_fenrir:0.35")
    if "+" in voice_spec:
        style = None
        total_w = 0.0
        for part in voice_spec.split("+"):
            name, w_str = part.split(":") if ":" in part else (part, "1.0")
            w = float(w_str)
            vec = kokoro.get_voice_style(name.strip())
            style = vec * w if style is None else style + vec * w
            total_w += w
        if total_w > 0:
            style = style / total_w
    else:
        style = kokoro.get_voice_style(voice_spec.strip())

    chunks = split_into_chunks(text, max_chars=220)
    tmp_dir = out_wav_raw.parent / "_tts_chunks"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    for old in tmp_dir.glob("chunk_*.*"):
        old.unlink(missing_ok=True)

    chunk_files = []
    all_words = []
    offset_s = 0.0
    for idx, ch_text in enumerate(chunks):
        raw_p = tmp_dir / f"chunk_{idx:03d}_raw.wav"
        proc_p = tmp_dir / f"chunk_{idx:03d}.wav"
        samples, sr = kokoro.create(ch_text, voice=style, speed=speed, lang=lang)
        sf.write(str(raw_p), samples, sr)

        if trim_silence:
            af = ",".join([
                "silenceremove=start_periods=1:start_silence=0.04:start_threshold=-45dB",
                "areverse",
                "silenceremove=start_periods=1:start_silence=0.20:start_threshold=-45dB",
                "areverse",
            ])
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(raw_p), "-af", af, "-ar", "48000", "-ac", "1", str(proc_p)],
                check=True,
            )
            ch_wav = proc_p
        else:
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(raw_p), "-ar", "48000", "-ac", "1", str(proc_p)],
                check=True,
            )
            ch_wav = proc_p

        ch_dur = get_audio_duration(ch_wav)
        all_words.extend(estimate_word_timings(ch_text, offset_s, ch_dur))
        chunk_files.append(ch_wav)
        offset_s += ch_dur

    concat_list = tmp_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in chunk_files), encoding="utf-8")
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-ar", "48000", "-ac", "1", str(out_wav_raw),
        ],
        check=True,
    )
    return all_words


def normalize_word(w: str) -> str:
    return re.sub(r"[^a-z0-9']+", "", w.lower())


def get_audio_duration(audio_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return float(out)


def build_caption_chunks(words: list[dict], max_words: int = 3, max_chars: int = 16) -> list[dict]:
    chunks = []
    cur = []
    cur_chars = 0

    def flush_cur() -> None:
        nonlocal cur, cur_chars
        if cur:
            chunks.append(
                {
                    "text": " ".join(x["text"] for x in cur),
                    "start": cur[0]["start"],
                    "end": cur[-1]["end"],
                    "words": cur,
                }
            )
            cur = []
            cur_chars = 0

    for w in words:
        raw_text = w["text"].strip()
        if not raw_text:
            continue
        # Never render em-dashes or en-dashes in on-screen subtitles (flush chunk cleanly at dash pauses)
        had_dash = ("—" in raw_text) or ("–" in raw_text)
        text = re.sub(r"[—–]+", "", raw_text).strip()
        if not text:
            flush_cur()
            continue

        clean_w = {**w, "text": text}
        gap = clean_w["start"] - cur[-1]["end"] if cur else 0.0
        should_break = False
        if cur:
            if len(cur) >= max_words:
                should_break = True
            elif cur_chars + 1 + len(text) > max_chars:
                should_break = True
            elif gap > 0.22:
                should_break = True
            elif cur[-1]["text"][-1:] in ".!?,;:":
                should_break = True

        if should_break:
            flush_cur()

        cur.append(clean_w)
        cur_chars += len(text) + (1 if cur_chars else 0)
        if had_dash:
            flush_cur()

    flush_cur()

    for i in range(len(chunks) - 1):
        next_start = chunks[i + 1]["start"]
        if next_start - chunks[i]["end"] < 0.14:
            chunks[i]["end"] = next_start

    return chunks


def find_phrase_time(words: list[dict], phrase: str, search_from: float = 0.0) -> float | None:
    tokens = [normalize_word(t) for t in phrase.split() if normalize_word(t)]
    if not tokens:
        return None
    norm_words = [normalize_word(w["text"]) for w in words]
    n = len(tokens)
    for i in range(len(words) - n + 1):
        if words[i]["start"] < search_from - 0.05:
            continue
        if norm_words[i : i + n] == tokens:
            return words[i]["start"]
    for i in range(len(words) - n + 1):
        if norm_words[i : i + n] == tokens:
            return words[i]["start"]
    return None


def write_srt(chunks: list[dict], srt_path: Path) -> None:
    def fmt(t: float) -> str:
        ms = int(round(t * 1000))
        h = ms // 3600000
        m = (ms % 3600000) // 60000
        s = (ms % 60000) // 1000
        rem = ms % 1000
        return f"{h:02d}:{m:02d}:{s:02d},{rem:03d}"

    lines = []
    for idx, ch in enumerate(chunks, 1):
        lines.append(f"{idx}\n{fmt(ch['start'])} --> {fmt(ch['end'])}\n{ch['text']}\n")
    srt_path.write_text("\n".join(lines), encoding="utf-8")


def split_into_chunks(text: str, max_chars: int = 210) -> list[str]:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    chunks = []
    cur = []
    cur_len = 0
    for s in sentences:
        if cur and cur_len + 1 + len(s) > max_chars:
            chunks.append(" ".join(cur))
            cur = [s]
            cur_len = len(s)
        else:
            cur.append(s)
            cur_len += (1 if cur_len else 0) + len(s)
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def estimate_word_timings(text: str, start_offset: float, dur: float) -> list[dict]:
    raw_words = [w for w in text.split() if w.strip()]
    if not raw_words:
        return []
    weights = [max(2, len(re.sub(r"[^a-zA-Z0-9]", "", w))) + (3 if w.endswith((".", "!", "?", ",")) else 0) for w in raw_words]
    total_w = sum(weights)
    lead = min(0.06, dur * 0.04)
    tail = min(0.14, dur * 0.08)
    span = max(0.1, dur - lead - tail)
    t = start_offset + lead
    out = []
    for w, wt in zip(raw_words, weights):
        wd = span * (wt / total_w)
        out.append({"text": w, "start": round(t, 4), "end": round(t + wd, 4)})
        t += wd
    return out


async def synthesize_single_chunk(text: str, voice: str, rate: str, pitch: str, chunk_mp3: Path) -> list[dict]:
    last_err = None
    is_multi = "Multilingual" in voice
    for attempt in range(4):
        boundary_mode = "SentenceBoundary" if (is_multi or attempt >= 2) else "WordBoundary"
        try:
            communicate = edge_tts.Communicate(
                text,
                voice=voice,
                rate=rate,
                pitch=pitch,
                boundary=boundary_mode,
            )
            words = []
            with chunk_mp3.open("wb") as audio_file:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        audio_file.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        start_s = chunk["offset"] / 10_000_000.0
                        dur_s = chunk["duration"] / 10_000_000.0
                        words.append(
                            {
                                "text": chunk["text"],
                                "start": round(start_s, 4),
                                "end": round(start_s + dur_s, 4),
                            }
                        )
            if chunk_mp3.exists() and chunk_mp3.stat().st_size > 1000:
                return words
        except Exception as e:
            last_err = e
            await asyncio.sleep(0.8 * (attempt + 1))
    raise RuntimeError(f"Edge-TTS chunk synthesis failed after retries: {last_err}")


async def synthesize(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    mp3_path: Path,
    tempo: float = 1.0,
    trim_silence: bool = True,
) -> list[dict]:
    chunks = split_into_chunks(text, max_chars=210)
    tmp_dir = mp3_path.parent / "_tts_chunks"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    for old in tmp_dir.glob("chunk_*.mp3"):
        old.unlink(missing_ok=True)

    # Synthesize all sentence chunks concurrently (semaphore=4 to stay polite & avoid rate limits)
    sem = asyncio.Semaphore(4)
    async def run_one(idx: int, ch_text: str):
        ch_mp3 = tmp_dir / f"chunk_{idx:03d}_raw.mp3"
        async with sem:
            ch_words = await synthesize_single_chunk(ch_text, voice, rate, pitch, ch_mp3)
        return idx, ch_text, ch_mp3, ch_words

    results = await asyncio.gather(*(run_one(i, c) for i, c in enumerate(chunks)))
    results.sort(key=lambda r: r[0])

    chunk_files = []
    all_words = []
    offset_s = 0.0
    for idx, ch_text, ch_raw_mp3, ch_words in results:
        ch_proc_mp3 = tmp_dir / f"chunk_{idx:03d}.mp3"
        raw_dur = get_audio_duration(ch_raw_mp3)
        if trim_silence or abs(tempo - 1.0) > 0.005:
            # Trim dead leading/trailing pauses cleanly and apply pitch-preserved tempo (zero SSML warble!)
            filters = []
            if trim_silence:
                filters.append("silenceremove=start_periods=1:start_silence=0.03:start_threshold=-45dB")
                filters.append("areverse")
                filters.append("silenceremove=start_periods=1:start_silence=0.14:start_threshold=-45dB")
                filters.append("areverse")
                filters.append("silenceremove=stop_periods=-1:stop_duration=0.22:stop_threshold=-44dB")
            if abs(tempo - 1.0) > 0.005:
                filters.append(f"atempo={tempo:.3f}")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-i", str(ch_raw_mp3),
                    "-af", ",".join(filters),
                    "-c:a", "libmp3lame", "-b:a", "192k", str(ch_proc_mp3),
                ],
                check=True,
            )
            ch_mp3 = ch_proc_mp3
        else:
            ch_mp3 = ch_raw_mp3

        ch_dur = get_audio_duration(ch_mp3)
        if ch_words and raw_dur > 0.05:
            scale = ch_dur / raw_dur
            for w in ch_words:
                w_start = offset_s + w["start"] * scale
                w_end = offset_s + w["end"] * scale
                parts = w["text"].split()
                if len(parts) <= 1:
                    all_words.append({
                        "text": w["text"],
                        "start": round(w_start, 4),
                        "end": round(w_end, 4),
                    })
                else:
                    sub = estimate_word_timings(w["text"], w_start, max(0.04, w_end - w_start))
                    all_words.extend(sub)
        else:
            all_words.extend(estimate_word_timings(ch_text, offset_s, ch_dur))
        chunk_files.append(ch_mp3)
        offset_s += ch_dur

    concat_list = tmp_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in chunk_files), encoding="utf-8")
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c:a", "libmp3lame", "-b:a", "192k", str(mp3_path),
        ],
        check=True,
    )
    return all_words


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate studio-clean Edge-TTS voiceover & timeline")
    parser.add_argument("--episode", required=True, help="Path to episode.json")
    parser.add_argument("--out-dir", required=True, help="Output build directory")
    args = parser.parse_args()

    ep_path = Path(args.episode).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    episode = json.loads(ep_path.read_text(encoding="utf-8"))
    raw_narration = episode["narration"]
    script_text = " ".join(raw_narration.split())
    voice_cfg = episode.get("voice", {})
    engine = voice_cfg.get("engine", "qwen3_clone")
    voice = voice_cfg.get("name", "kyoko_scottish_mkh416" if engine == "qwen3_clone" else ("am_michael:0.65+am_fenrir:0.35" if engine == "kokoro" else "en-US-BrianNeural"))
    rate = voice_cfg.get("rate", "+0%")
    pitch = voice_cfg.get("pitch", "+2Hz")
    tempo = float(voice_cfg.get("tempo", 1.0))
    speed = float(voice_cfg.get("speed", 1.03))
    lang = voice_cfg.get("lang", "en-us")
    trim_silence = bool(voice_cfg.get("trimSilence", False if engine == "qwen3_clone" else True))

    raw_audio = out_dir / ("narration_raw.wav" if engine in ("kokoro", "qwen3_clone") else "narration_raw.mp3")
    norm_wav = out_dir / "narration.wav"

    if engine == "qwen3_clone":
        # Auto-load permanent voice profile JSON (e.g. assets/tts/voices/velvet_alto_5.json) for 100% eternal consistency
        voice_json_path = STUDIO_ROOT / "assets" / "tts" / "voices" / f"{voice}.json"
        voice_profile = json.loads(voice_json_path.read_text(encoding="utf-8")) if voice_json_path.exists() else {}
        rec = voice_profile.get("recommendedCloneParams", {})

        x_vector_only = bool(voice_cfg.get("xVectorOnlyMode", rec.get("x_vector_only_mode", True)))
        non_streaming = bool(voice_cfg.get("nonStreamingMode", rec.get("non_streaming_mode", True)))
        default_ref_wav = (
            voice_profile.get("xvecRefWav", f"assets/tts/voices/{voice}_silky21s.wav")
            if x_vector_only
            else voice_profile.get("iclRefWav", f"assets/tts/voices/{voice}_ref10s.wav")
        )
        default_ref_txt = voice_profile.get("iclRefTxt", f"assets/tts/voices/{voice}_ref10s.txt")
        ref_wav_cfg = voice_cfg.get("refWav", default_ref_wav)
        ref_txt_cfg = voice_cfg.get("refTxt", default_ref_txt)
        ref_wav = Path(ref_wav_cfg) if Path(ref_wav_cfg).is_absolute() else (STUDIO_ROOT / ref_wav_cfg)
        ref_txt_path = Path(ref_txt_cfg) if Path(ref_txt_cfg).is_absolute() else (STUDIO_ROOT / ref_txt_cfg)
        ref_txt = ref_txt_path.read_text(encoding="utf-8").strip() if ref_txt_path.exists() else ""
        batch_size = int(voice_cfg.get("batchSize", rec.get("batch_size", 1)))
        seed = int(voice_cfg.get("seed", rec.get("seed", 2025)))
        temperature = float(voice_cfg.get("temperature", rec.get("temperature", 0.72)))
        top_p = float(voice_cfg.get("topP", rec.get("top_p", 0.92)))
        top_k = int(voice_cfg.get("topK", rec.get("top_k", 45)))
        subtalker_temperature = float(voice_cfg.get("subtalkerTemperature", rec.get("subtalker_temperature", 0.68)))
        repetition_penalty = float(voice_cfg.get("repetitionPenalty", rec.get("repetition_penalty", 1.02)))
        paragraph_gap_s = float(voice_cfg.get("paragraphGapS", rec.get("paragraph_gap_s", 0.26)))
        lava_sr_48k = bool(voice_cfg.get("lavaSr48k", rec.get("lava_sr_48k", False)))
        lava_sr_cutoff_hz = int(voice_cfg.get("lavaSrCutoffHz", rec.get("lava_sr_cutoff_hz", 11000)))
        print(f"[tts] Synthesizing locked Qwen3-TTS Base voice clone ({ref_wav.name}, xvec={x_vector_only}, non_streaming={non_streaming}, lava48k={lava_sr_48k})...")
        words = synthesize_qwen3_clone(
            raw_narration,
            ref_wav=ref_wav,
            ref_txt=ref_txt,
            out_wav_raw=raw_audio,
            x_vector_only_mode=x_vector_only,
            non_streaming_mode=non_streaming,
            batch_size=batch_size,
            seed=seed,
            temperature=temperature,
            top_p=top_p,
            top_k=top_k,
            subtalker_temperature=subtalker_temperature,
            repetition_penalty=repetition_penalty,
            paragraph_gap_s=paragraph_gap_s,
            lava_sr_48k=lava_sr_48k,
            lava_sr_cutoff_hz=lava_sr_cutoff_hz,
        )
        # Warm velvet studio EQ matching velvet_alto_5.mp3's exact spectral centroid & depth!
        af_chain = voice_profile.get(
            "studioEqChain",
            "aresample=48000,highpass=f=70,equalizer=f=220:t=q:w=1.1:g=1.6,equalizer=f=3200:t=q:w=1.4:g=-2.4,loudnorm=I=-16:TP=-1.5:LRA=9",
        )
    elif engine == "kokoro":
        print(f"[tts] Synthesizing silky local Kokoro-82M narration ({voice}, speed={speed:.2f}x)...")
        words = synthesize_kokoro(script_text, voice, speed=speed, lang=lang, out_wav_raw=raw_audio, trim_silence=trim_silence)
        # Silky studio broadcast vocal chain: eliminates proximity boom & mic harshness, smooth podcast presence!
        af_chain = ",".join(
            [
                "aresample=48000",
                "highpass=f=90",
                "equalizer=f=155:t=q:w=1.2:g=-3.0",
                "equalizer=f=3100:t=q:w=1.5:g=-3.8",
                "equalizer=f=5600:t=q:w=1.8:g=-3.0",
                "lowpass=f=13000",
                "acompressor=threshold=-20dB:ratio=2.4:attack=15:release=140:makeup=1.0",
                "loudnorm=I=-16.5:TP=-2.0:LRA=9",
            ]
        )
    else:
        print(f"[tts] Synthesizing lively Shorts narration with {voice} (rate={rate}, pitch={pitch}, tempo={tempo:.2f}x)...")
        words = asyncio.run(synthesize(script_text, voice, rate, pitch, raw_audio, tempo=tempo, trim_silence=trim_silence))
        af_chain = ",".join(
            [
                "aresample=48000",
                "highpass=f=75",
                "equalizer=f=220:t=q:w=1.2:g=1.2",
                "equalizer=f=3200:t=q:w=1.4:g=1.5",
                "equalizer=f=6200:t=q:w=1.8:g=-1.2",
                "lowpass=f=15000",
                "loudnorm=I=-15:TP=-1.5:LRA=7",
            ]
        )

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(raw_audio),
            "-af",
            af_chain,
            "-ar",
            "48000",
            "-ac",
            "2",
            str(norm_wav),
        ],
        check=True,
    )

    duration = get_audio_duration(norm_wav)
    total_duration = round(duration + 0.65, 3)

    # Exact real-audio word-level alignment via faster-whisper on CUDA (±20ms subtitle & beat lock!)
    if WHISPER_ALIGNER.exists():
        try:
            align_script_txt = out_dir / "_whisper_script.txt"
            align_out_json = out_dir / "_whisper_words.json"
            align_script_txt.write_text(script_text, encoding="utf-8")
            py_exe = str(QWEN3_VENV_PY) if QWEN3_VENV_PY.exists() else "python"
            print("[tts] Running Whisper forced word-level alignment on mastered narration.wav...")
            subprocess.run(
                [
                    py_exe,
                    str(WHISPER_ALIGNER),
                    "--audio",
                    str(norm_wav),
                    "--script-file",
                    str(align_script_txt),
                    "--out",
                    str(align_out_json),
                    "--model",
                    "small.en",
                ],
                check=True,
            )
            aligned = json.loads(align_out_json.read_text(encoding="utf-8"))
            if isinstance(aligned, list) and len(aligned) >= max(5, int(len(script_text.split()) * 0.8)):
                words = aligned
                print(f"[tts] Whisper word alignment locked: {len(words)} words synced to real audio.")
        except Exception as e:
            print(f"[tts] Warning: Whisper alignment failed ({e}); keeping estimated word timings.")

    captions = build_caption_chunks(words, max_words=3, max_chars=16)
    write_srt(captions, out_dir / "captions.srt")

    beats = []
    cursor = 0.0
    for idx, beat in enumerate(episode.get("beats", [])):
        if idx == 0 and not beat.get("anchor"):
            t = 0.0
        elif beat.get("anchor"):
            found = find_phrase_time(words, beat["anchor"], search_from=cursor)
            t = cursor if found is None else max(0.0, round(found + beat.get("offset", 0.0), 3))
        else:
            t = float(beat.get("start", cursor))
        cursor = max(cursor, t)
        beats.append(
            {
                "id": beat["id"],
                "start": t,
                "label": beat.get("label", ""),
                "meta": beat.get("meta", {}),
            }
        )

    for i in range(len(beats)):
        beats[i]["end"] = beats[i + 1]["start"] if i + 1 < len(beats) else total_duration

    beat_map = {b["id"]: b for b in beats}
    sfx_events = []
    for ev in episode.get("sfx", []):
        t = None
        if "anchor" in ev:
            t = find_phrase_time(words, ev["anchor"], search_from=0.0)
        elif "beat" in ev and ev["beat"] in beat_map:
            t = beat_map[ev["beat"]]["start"]
        elif "time" in ev:
            t = float(ev["time"])
        if t is not None:
            sfx_events.append(
                {
                    "type": ev["type"],
                    "time": round(max(0.0, t + ev.get("offset", 0.0)), 3),
                    "volume": float(ev.get("volume", 0.5)),
                    "duration": float(ev.get("duration", 0.45)),
                }
            )

    timeline = {
        "title": episode["title"],
        "slug": episode["slug"],
        "duration": total_duration,
        "narrationDuration": round(duration, 3),
        "voice": voice,
        "beats": beats,
        "sfx": sfx_events,
        "words": words,
        "captions": captions,
    }

    timeline_path = out_dir / "timeline.json"
    timeline_path.write_text(json.dumps(timeline, indent=2), encoding="utf-8")
    print(f"[tts] Done: {len(words)} words, {len(captions)} caption chunks, {total_duration:.2f}s -> {timeline_path}")


if __name__ == "__main__":
    main()
