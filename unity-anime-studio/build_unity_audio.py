"""Frame-accurate Unity Foley & Master Audio Mixer for Episode 2.

Reads Unity's exact bone-contact footstep & choreography impact timestamps from
`output/unity_foley_events.json` and mixes them with the clean read-only stems
(`narration.wav`, `score.wav`, `foley_amb_female.wav`, and individual foley clips)
from the 3danim library into `output/ep2_unity_master_audio.wav`.

ZERO modifications are ever made to the 3danim directory.
"""
from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path
import numpy as np

STUDIO_ROOT = Path(__file__).resolve().parent
FFMPEG_EXE = Path(r"C:\yt-dlp\ffmpeg.exe")
ANIM_REPO = Path(r"C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim")
EP2_BUILD = ANIM_REPO / "build" / "invented-escalator-blender-fluid"
FOLEY_DIR = ANIM_REPO / "assets" / "foley"

SR = 48000
TOTAL_DUR = 126.24


def load_audio_stereo(path: Path, max_sec: float | None = None) -> np.ndarray:
    """Decode any WAV/MP3 cleanly to float32 stereo [N, 2] @ 48 kHz via FFmpeg."""
    if not path.exists():
        return np.zeros((0, 2), dtype=np.float32)
    cmd = [str(FFMPEG_EXE), "-v", "error", "-i", str(path)]
    if max_sec is not None:
        cmd += ["-t", f"{max_sec:.3f}"]
    cmd += ["-ac", "2", "-ar", str(SR), "-f", "f32le", "pipe:1"]
    raw = subprocess.check_output(cmd)
    if not raw:
        return np.zeros((0, 2), dtype=np.float32)
    arr = np.frombuffer(raw, dtype=np.float32)
    n = len(arr) // 2
    return arr[: n * 2].reshape(n, 2).copy()


def extract_single_hits(clip: np.ndarray, pre_ms: float = 8.0, post_ms: float = 155.0, min_sep_ms: float = 280.0, max_hits: int = 8) -> list[np.ndarray]:
    """Automatically extract clean isolated single footstep transients (peak-aligned at pre_ms)."""
    if len(clip) < int(SR * 0.1):
        return []
    mono = np.abs(clip).mean(axis=1)
    # Short-window RMS envelope (6ms)
    win = max(1, int(SR * 0.006))
    kernel = np.ones(win, dtype=np.float32) / win
    env = np.convolve(mono, kernel, mode="same")
    peak_global = float(env.max())
    if peak_global < 1e-5:
        return []

    thresh = peak_global * 0.30
    min_sep = int(SR * min_sep_ms / 1000.0)
    pre = int(SR * pre_ms / 1000.0)
    post = int(SR * post_ms / 1000.0)

    hits: list[np.ndarray] = []
    i = pre
    n = len(clip)
    while i < n - post and len(hits) < max_hits:
        if env[i] >= thresh:
            # Find local maximum within next 60ms
            end_w = min(n - post, i + int(SR * 0.060))
            pk = i + int(np.argmax(env[i:end_w]))
            s0 = max(0, pk - pre)
            s1 = min(n, pk + post)
            seg = clip[s0:s1].copy()
            # Smooth 5ms attack & 35ms exponential tail fade so zero clicks!
            fade_in = min(len(seg), int(SR * 0.005))
            fade_out = min(len(seg), int(SR * 0.035))
            if fade_in > 1:
                seg[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)[:, None]
            if fade_out > 1:
                seg[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)[:, None]
            # Normalize peak gently to 0.85
            p_max = float(np.abs(seg).max())
            if p_max > 1e-5:
                seg *= 0.85 / p_max
            hits.append(seg)
            i = pk + min_sep
        else:
            i += max(1, win // 2)
    return hits


def mix_at(dst: np.ndarray, src: np.ndarray, t_sec: float, gain: float = 1.0, pan: float = 0.0, fade_in_s: float = 0.005, fade_out_s: float = 0.020) -> None:
    """Add stereo `src` into `dst` at exact `t_sec` with stereo pan (-1..+1) and click-free fades."""
    if len(src) == 0 or gain <= 0.0:
        return
    idx0 = int(round(t_sec * SR))
    if idx0 >= len(dst) or idx0 + len(src) <= 0:
        return
    seg = src.copy()
    fi = min(len(seg), int(fade_in_s * SR))
    fo = min(len(seg), int(fade_out_s * SR))
    if fi > 1:
        seg[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    if fo > 1:
        seg[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]

    # Constant-power stereo pan
    gl = gain * np.sqrt(max(0.0, 0.5 * (1.0 - pan)))
    gr = gain * np.sqrt(max(0.0, 0.5 * (1.0 + pan)))
    seg[:, 0] *= gl
    seg[:, 1] *= gr

    src_s = max(0, -idx0)
    dst_s = max(0, idx0)
    count = min(len(seg) - src_s, len(dst) - dst_s)
    if count > 0:
        dst[dst_s : dst_s + count] += seg[src_s : src_s + count]


def synth_panel_whoosh(dur: float = 0.85) -> np.ndarray:
    """Crisp, click-free metallic glass-panel drop-away whoosh."""
    n = int(SR * dur)
    rng = np.random.default_rng(42)
    t = np.linspace(0.0, dur, n, dtype=np.float32)
    noise = rng.standard_normal(n).astype(np.float32)
    # Smooth 24-sample moving average lowpass so zero harsh high-freq static spikes!
    k = np.ones(24, dtype=np.float32) / 24.0
    smooth_n = np.convolve(noise, k, mode="same")
    env = np.maximum(0.0, np.sin(np.pi * (t / dur))) ** 1.5
    tone = np.sin(2.0 * np.pi * (210.0 - 95.0 * (t / dur)) * t) * 0.22
    sig = (smooth_n * 0.45 + tone) * env * 0.36
    return np.stack([sig, sig * 0.96], axis=1).astype(np.float32)


def synth_comb_brush(dur: float = 1.25) -> np.ndarray:
    """Silky, click-free subtle metallic comb-plate glide sound under Hu Tao's loafers."""
    n = int(SR * dur)
    rng = np.random.default_rng(77)
    t = np.linspace(0.0, dur, n, dtype=np.float32)
    noise = rng.standard_normal(n).astype(np.float32)
    # Band-limited smooth air-brush texture (32-sample lowpass minus 96-sample lowpass -> silky ~500-1500Hz brush, ZERO static clicks!)
    lp_hi = np.convolve(noise, np.ones(32, dtype=np.float32) / 32.0, mode="same")
    lp_lo = np.convolve(noise, np.ones(96, dtype=np.float32) / 96.0, mode="same")
    band = lp_hi - lp_lo
    env = np.maximum(0.0, np.sin(np.pi * (t / dur))) ** 1.4
    sig = band * env * 0.22
    return np.stack([sig, sig * 0.98], axis=1).astype(np.float32)


def write_wav_16bit(path: Path, stereo: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(stereo, -0.99, 0.99)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def build_synced_audio(events_json: Path, out_wav: Path) -> Path:
    data = json.loads(events_json.read_text(encoding="utf-8"))
    ev = data.get("events", {})
    footsteps = data.get("footsteps", [])

    n_total = int(round(TOTAL_DUR * SR))
    mix_nar = np.zeros((n_total, 2), dtype=np.float32)
    mix_bed = np.zeros((n_total, 2), dtype=np.float32)
    mix_sfx = np.zeros((n_total, 2), dtype=np.float32)

    # 1. Load clean read-only stems from 3danim
    nar = load_audio_stereo(EP2_BUILD / "narration.wav", max_sec=TOTAL_DUR)
    score = load_audio_stereo(EP2_BUILD / "score.wav", max_sec=TOTAL_DUR)
    amb = load_audio_stereo(EP2_BUILD / "foley_amb_female.wav", max_sec=TOTAL_DUR)

    mix_at(mix_nar, nar, 0.0, gain=1.00, fade_in_s=0.01, fade_out_s=0.05)
    mix_at(mix_bed, score, 0.0, gain=0.46, fade_in_s=0.25, fade_out_s=0.80)
    mix_at(mix_bed, amb, 0.0, gain=0.18, fade_in_s=0.25, fade_out_s=0.80)

    # 2. Extract crisp single-hit footstep transients from real recordings
    heel_hits = extract_single_hits(load_audio_stereo(FOLEY_DIR / "hq_jp" / "real_heels.wav", max_sec=8.0), pre_ms=6.0, post_ms=140.0)
    loafer_hits = extract_single_hits(load_audio_stereo(FOLEY_DIR / "footsteps_hard.mp3", max_sec=8.0), pre_ms=6.0, post_ms=155.0)
    if not loafer_hits:
        loafer_hits = heel_hits

    # Place EVERY SINGLE Unity bone-detected footstep at its exact millisecond!
    print(f"[audio] Syncing {len(footsteps)} frame-accurate Unity footstep strikes...")
    for idx, step in enumerate(footsteps):
        t_step = float(step["t"])
        kind = step.get("kind", "heel_marble")
        foot = step.get("foot", "L")
        pan = -0.10 if foot == "L" else 0.10
        if kind == "heel_marble" and heel_hits:
            hit = heel_hits[idx % len(heel_hits)]
            mix_at(mix_sfx, hit, max(0.0, t_step - 0.006), gain=0.58, pan=pan, fade_in_s=0.002, fade_out_s=0.025)
        elif kind == "loafer_marble" and loafer_hits:
            hit = loafer_hits[idx % len(loafer_hits)]
            mix_at(mix_sfx, hit, max(0.0, t_step - 0.006), gain=0.42, pan=pan, fade_in_s=0.002, fade_out_s=0.025)
        elif kind == "loafer_dance" and loafer_hits:
            hit = loafer_hits[idx % len(loafer_hits)]
            mix_at(mix_sfx, hit, max(0.0, t_step - 0.006), gain=0.24, pan=pan, fade_in_s=0.002, fade_out_s=0.025)

    # 3. Mechanical escalator hum bed aligned strictly to active escalator shots
    esc_raw = load_audio_stereo(FOLEY_DIR / "hq_jp" / "real_escalator.wav", max_sec=20.0)
    if len(esc_raw) > SR:
        # Build tiled escalator hum loop
        reps = int(np.ceil(n_total / len(esc_raw))) + 1
        esc_loop = np.tile(esc_raw, (reps, 1))[:n_total]
        for (a, b, g) in [
            (ev.get("b1_belt_step_on", 4.20), ev.get("b1_lobby_land", 20.05), 0.13),
            (ev.get("b2_start", 24.70), ev.get("b3_trip_start", 38.96), 0.14),
            (ev.get("b4_start", 46.00), ev.get("b7a_sit_agony", 95.60), 0.17),
            (ev.get("b7b_start", 99.04), ev.get("b7b_comb_end", 113.00), 0.13),
        ]:
            s0 = max(0, int(a * SR))
            s1 = min(n_total, int(b * SR))
            if s1 > s0:
                mix_at(mix_bed, esc_loop[s0:s1], a, gain=g, fade_in_s=0.35, fade_out_s=0.35)

    # 4. Frame-accurate Unity choreography impact & crowd reaction SFX
    rubber_slide = load_audio_stereo(FOLEY_DIR / "hq_jp_sfx2" / "rubber_slide.wav", max_sec=2.5)
    fall_1 = load_audio_stereo(FOLEY_DIR / "hq_jp_sfx" / "heavy_fall_1.wav", max_sec=1.5)
    fall_2 = load_audio_stereo(FOLEY_DIR / "hq_jp_sfx" / "heavy_fall_2.wav", max_sec=1.5)
    gasp = load_audio_stereo(FOLEY_DIR / "hq_jp_sfx2" / "female_gasp.wav", max_sec=1.2)
    ouch = load_audio_stereo(FOLEY_DIR / "hq_jp_sfx2" / "female_ouch.wav", max_sec=1.2)
    metal_snap = load_audio_stereo(FOLEY_DIR / "hq_jp" / "real_metal_snap.wav", max_sec=0.8)
    pinch_crunch = load_audio_stereo(FOLEY_DIR / "hq_jp_sfx" / "bone_crunch_pinch.wav", max_sec=0.8)
    laugh_1 = load_audio_stereo(FOLEY_DIR / "hq_jp_laughs" / "girls_giggle_1.wav", max_sec=3.6)
    laugh_2 = load_audio_stereo(FOLEY_DIR / "hq_jp_laughs" / "anime_girl_laugh_3.wav", max_sec=3.8)
    laugh_3 = load_audio_stereo(FOLEY_DIR / "hq_jp_laughs" / "crowd_girls_laugh_4.wav", max_sec=3.2)

    # Beat 1 skid, wipeout, lobby thud & Yoimiya/Furina laughing
    mix_at(mix_sfx, rubber_slide, ev.get("b1_skid_start", 16.50), gain=0.44)
    mix_at(mix_sfx, gasp, ev.get("b1_wipeout", 18.20), gain=0.38, pan=-0.10)
    mix_at(mix_sfx, rubber_slide, ev.get("b1_wipeout", 18.20) + 0.15, gain=0.34)
    mix_at(mix_sfx, fall_1, ev.get("b1_lobby_land", 20.05), gain=0.58)
    mix_at(mix_sfx, laugh_1, ev.get("b1_crowd_laugh", 20.30), gain=0.32, pan=0.20, fade_in_s=0.12, fade_out_s=0.45)

    # Beat 3 trip gasp, faceplant slam & Furina laughing
    mix_at(mix_sfx, gasp, ev.get("b3_trip_start", 38.96) + 0.08, gain=0.36)
    mix_at(mix_sfx, fall_2, ev.get("b3_faceplant", 40.22), gain=0.66)
    mix_at(mix_sfx, laugh_2, ev.get("b3_crowd_laugh", 40.45), gain=0.30, pan=-0.18, fade_in_s=0.12, fade_out_s=0.45)

    # Beat 4 side panel drop-away whoosh
    mix_at(mix_sfx, synth_panel_whoosh(0.95), ev.get("b4_panel_peel", 49.22), gain=0.55)

    # Beat 7A bare big toe catch under brushed-steel lip + Burnice & Amber laughing
    t_pinch = ev.get("b7a_toe_pinch", 93.15)
    mix_at(mix_sfx, metal_snap, t_pinch, gain=0.55)
    mix_at(mix_sfx, pinch_crunch, t_pinch + 0.02, gain=0.38)
    mix_at(mix_sfx, ouch, t_pinch + 0.14, gain=0.46)
    mix_at(mix_sfx, laugh_3, ev.get("b7a_crowd_laugh", 95.85), gain=0.30, pan=-0.22, fade_in_s=0.12, fade_out_s=0.45)

    # Beat 7B steel comb-plate loafer glide
    mix_at(mix_sfx, synth_comb_brush(1.30), ev.get("b7b_comb_start", 111.50), gain=0.55)

    # 5. Gentle voice-priority sidechain ducking on background bed so narration stays razor-clear
    nar_env = np.abs(mix_nar).mean(axis=1)
    win = int(SR * 0.18)
    nar_smooth = np.convolve(nar_env, np.ones(win, dtype=np.float32) / win, mode="same")
    duck = 1.0 - 0.38 * np.clip(nar_smooth / 0.06, 0.0, 1.0)

    master = mix_nar + mix_bed * duck[:, None] + mix_sfx * (0.85 + 0.15 * duck[:, None])
    master = np.nan_to_num(master, nan=0.0, posinf=0.0, neginf=0.0)
    # Soft studio limiter & YouTube-broadcast loudness mastering (-14.5 LUFS, peak -1.0 dBFS, ZERO clipping!)
    tmp_wav = out_wav.with_suffix(".pre_loudnorm.wav")
    write_wav_16bit(tmp_wav, master)
    subprocess.check_call([
        str(FFMPEG_EXE), "-y", "-v", "error",
        "-i", str(tmp_wav),
        "-af", "loudnorm=I=-14.5:TP=-1.0:LRA=9:linear=false",
        "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le",
        str(out_wav),
    ])
    if tmp_wav.exists():
        tmp_wav.unlink()
    print(f"[audio] Mastered YouTube-loud (-14.5 LUFS) Unity-synced audio -> {out_wav} ({TOTAL_DUR:.2f}s, {len(footsteps)} synced footsteps)")
    return out_wav


if __name__ == "__main__":
    ev_path = STUDIO_ROOT / "output" / "unity_foley_events.json"
    out_path = STUDIO_ROOT / "output" / "ep2_unity_master_audio.wav"
    build_synced_audio(ev_path, out_path)
