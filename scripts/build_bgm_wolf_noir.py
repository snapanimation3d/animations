#!/usr/bin/env python3
"""
Synthesize a moody 1980s neon-noir synth score inspired by Jared Emerson-Johnson's
'The Wolf Among Us' OST (John Carpenter / Drive nocturnal investigation vibe).

Musical Design:
  - 48 kHz stereo 16-bit PCM WAV, exact 126.24s (matches Episode 2 raw timeline)
  - 84 BPM, D Minor / D Harmonic Minor (tension) -> D Dorian (Bittersweet resolution)
  - Progression: Dm -> Bbmaj7 -> Gm6 -> A7sus4 / A7 (Fabletown nocturnal brooding tension)
  - Instruments (analog-style DSP, zero cheesy stock MIDI):
      * Pulsing 8th-note Moog/Juno analog synth bass (warm sawtooth + resonant 4-pole pluck LP!)
      * Smoky detuned CS-80/Prophet neon-noir pad swells (stereo chorus warmth)
      * Sparse dark-gated 80s heartbeat kick + muted rim/toms (NO bright harsh hats/claps!)
      * Subtle eerie Harmonic-Minor glassy electric-key motif in Beat 7A comb-hazard suspense
      * Gently opens filter + adds driving retro pulse in Beat 8 neon mall dance finale
  - Narration-safe spectral pocket: HP 58 Hz, warm LP <= 2200 Hz (carves speech presence wide open!)
"""
from pathlib import Path
import wave
import numpy as np
from scipy.signal import butter, sosfilt, sosfiltfilt

SR = 48000
DUR = 126.24
N = int(round(DUR * SR))
OUT_WAV = Path(r"C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\build\invented-escalator-blender-fluid\bgm_wolf_noir.wav")

BPM = 84.0
BEAT_S = 60.0 / BPM          # 0.7143s
EIGHTH_S = BEAT_S * 0.5      # 0.3571s
BAR_S = BEAT_S * 4.0         # 2.8571s


def m2f(m: float) -> float:
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))


def band_limited_saw(phase: np.ndarray, harmonics: int = 8) -> np.ndarray:
    """Warm analog sawtooth with natural high-harmonic softening (zero digital aliasing)."""
    out = np.zeros_like(phase)
    for k in range(1, harmonics + 1):
        # Slight analog roll-off above k=4 so it sounds like vintage Prophet/Juno brass, not harsh fizz
        roll = 1.0 / (k * (1.0 + 0.08 * (k ** 1.4)))
        out += roll * np.sin(k * phase)
    return out * 0.68


def dynamic_lp_2pole(x: np.ndarray, cutoff_hz: np.ndarray, q_res: float = 0.0) -> np.ndarray:
    """Fast chunked resonant-capable 2-pole low-pass filter (time-varying cutoff, zero clicks)."""
    y2 = np.empty_like(x)
    blk = 128
    z1 = 0.0
    z2 = 0.0
    fb = min(0.45, max(0.0, q_res))
    for i0 in range(0, len(x), blk):
        i1 = min(len(x), i0 + blk)
        fc = float(np.clip(cutoff_hz[i0], 85.0, 4200.0))
        a = float(1.0 - np.exp(-2.0 * np.pi * fc / SR))
        seg = x[i0:i1]
        out = np.empty_like(seg)
        for k in range(len(seg)):
            inp = seg[k] - fb * z2
            z1 += a * (inp - z1)
            z2 += a * (z1 - z2)
            out[k] = z2
        y2[i0:i1] = out
    return y2


def stereo_noir_reverb(l_in: np.ndarray, r_in: np.ndarray, wet: float = 0.42, lp_hz: float = 1950.0) -> tuple[np.ndarray, np.ndarray]:
    """Lush dark 80s plate/alley reverb (diffuse multi-tap + cross-feedback, low-passed)."""
    taps_l = [(0.041, 0.30), (0.079, 0.25), (0.131, 0.21), (0.197, 0.16), (0.281, 0.12), (0.389, 0.08)]
    taps_r = [(0.047, 0.30), (0.089, 0.25), (0.149, 0.21), (0.211, 0.16), (0.307, 0.12), (0.419, 0.08)]
    mid = 0.5 * (l_in + r_in)
    wl = np.zeros_like(l_in)
    wr = np.zeros_like(r_in)
    for d, g in taps_l:
        k = int(d * SR)
        wl[k:] += (0.62 * l_in[:-k] + 0.38 * mid[:-k]) * g
    for d, g in taps_r:
        k = int(d * SR)
        wr[k:] += (0.62 * r_in[:-k] + 0.38 * mid[:-k]) * g
    sos = butter(2, lp_hz, btype="low", fs=SR, output="sos")
    wl = sosfilt(sos, wl)
    wr = sosfilt(sos, wr)
    # Second cross-diffused dark tail
    wl2 = np.zeros_like(wl)
    wr2 = np.zeros_like(wr)
    k1, k2 = int(0.181 * SR), int(0.241 * SR)
    wl2[k1:] += wr[:-k1] * 0.36
    wr2[k2:] += wl[:-k2] * 0.36
    wl2 = sosfilt(sos, wl2)
    wr2 = sosfilt(sos, wr2)
    return (1.0 - wet * 0.45) * l_in + wet * (wl + wl2), (1.0 - wet * 0.45) * r_in + wet * (wr + wr2)


# Wolf Among Us–style brooding chord cycle (2 bars per chord = 5.714s)
# Progression A (Beats 1-7A): D minor / Harmonic minor neon-noir tension
PROG_NOIR = [
    {"bass": 38, "arp": [38, 45, 50, 45], "pad": [50, 57, 62, 65]},          # Dm      (D2, A2, D3 / D3-A3-D4-F4)
    {"bass": 34, "arp": [34, 41, 46, 41], "pad": [46, 53, 57, 62]},          # Bbmaj7  (Bb1, F2, Bb2 / Bb2-F3-A3-D4)
    {"bass": 43, "arp": [43, 50, 55, 52], "pad": [43, 50, 55, 58, 64]},      # Gm6     (eerie noir minor 6th!)
    {"bass": 33, "arp": [33, 40, 45, 49], "pad": [45, 52, 55, 61]},          # A7      (C# harmonic minor pull back to Dm!)
]
# Progression B (Beat 7B resolution & Beat 8 neon synthwave dance bloom): D Dorian cool stride
PROG_DORIAN = [
    {"bass": 38, "arp": [38, 45, 50, 48], "pad": [50, 57, 60, 64, 65]},      # Dm9
    {"bass": 43, "arp": [43, 50, 53, 55], "pad": [43, 53, 55, 59, 64]},      # G13sus -> Dorian lift!
    {"bass": 34, "arp": [34, 41, 46, 45], "pad": [46, 53, 57, 62]},          # Bbmaj7
    {"bass": 33, "arp": [33, 40, 45, 43], "pad": [45, 52, 55, 62]},          # A7sus4
]


def main() -> None:
    rng = np.random.default_rng(19841011)
    t = np.arange(N, dtype=np.float64) / SR

    # Classic analog tape drift (~0.22 Hz slow flutter -> smoky Fabletown VHS/cassette mood)
    drift = 1.0 + 0.0019 * np.sin(2.0 * np.pi * 0.22 * t) + 0.0008 * np.sin(2.0 * np.pi * 0.59 * t + 0.7)

    # ---- 1. SMOKY CS-80 / PROPHET NEON-NOIR PADS ----
    pad_l = np.zeros(N, dtype=np.float64)
    pad_r = np.zeros(N, dtype=np.float64)
    chord_dur = BAR_S * 2.0   # 5.714s per chord
    overlap = 1.25
    n_chords = int(np.ceil(DUR / chord_dur)) + 1

    for ci in range(n_chords):
        t0 = ci * chord_dur - (0.5 * overlap if ci > 0 else 0.0)
        t1 = (ci + 1) * chord_dur + 0.5 * overlap
        mid_t = 0.5 * (t0 + t1)
        chord = (PROG_DORIAN if mid_t >= 99.0 else PROG_NOIR)[ci % 4]

        i0 = max(0, int(round(t0 * SR)))
        i1 = min(N, int(round(t1 * SR)))
        if i1 <= i0:
            continue
        seg_n = i1 - i0
        tt = t[i0:i1]
        att = np.clip((tt - t0) / min(overlap, 0.30 * (t1 - t0)), 0.0, 1.0)
        rel = np.clip((t1 - tt) / min(overlap, 0.30 * (t1 - t0)), 0.0, 1.0)
        env = np.sin(0.5 * np.pi * att) * np.sin(0.5 * np.pi * rel)
        dt_w = drift[i0:i1] / SR

        cl = np.zeros(seg_n, dtype=np.float64)
        cr = np.zeros(seg_n, dtype=np.float64)
        for vi, note in enumerate(chord["pad"]):
            bf = m2f(note)
            amp = 0.20 if vi == 0 else (0.16 if vi <= 2 else 0.12)
            # Lush Juno-style chorus detuning (+/- 7.5 cents + stereo opposition)
            for di, cents in enumerate((-7.5, 0.0, 7.8)):
                f = bf * (2.0 ** (cents / 1200.0))
                ph = rng.uniform(0, 2 * np.pi) + 2.0 * np.pi * f * np.cumsum(dt_w)
                w = band_limited_saw(ph, harmonics=7)
                if di == 0:
                    cl += w * amp * 0.42; cr += w * amp * 0.14
                elif di == 2:
                    cl += w * amp * 0.14; cr += w * amp * 0.42
                else:
                    cl += w * amp * 0.22; cr += w * amp * 0.22
        pad_l[i0:i1] += cl * env
        pad_r[i0:i1] += cr * env

    # Section-aware warm low-pass sweep for pads (smoky/readable on laptop+headphones, blooms cleanly in Beat 8!)
    pad_fc = np.full(N, 1250.0)
    pad_fc += 210.0 * np.sin(2.0 * np.pi * 0.08 * t - 0.6)
    w_cut = np.clip((t - 44.5) / 2.5, 0.0, 1.0) * np.clip((87.0 - t) / 2.8, 0.0, 1.0)
    pad_fc -= 320.0 * w_cut
    w_sus = np.clip((t - 85.4) / 2.0, 0.0, 1.0) * np.clip((99.5 - t) / 2.0, 0.0, 1.0)
    pad_fc += 260.0 * w_sus
    w_b8 = np.clip((t - 115.2) / 2.0, 0.0, 1.0)
    pad_fc += 780.0 * w_b8
    pad_l = dynamic_lp_2pole(pad_l, pad_fc, q_res=0.16)
    pad_r = dynamic_lp_2pole(pad_r, pad_fc, q_res=0.16)

    # ---- 2. PULSING 8TH-NOTE ANALOG NOIR BASS (John Carpenter / Wolf Among Us signature!) ----
    bass_l = np.zeros(N, dtype=np.float64)
    bass_r = np.zeros(N, dtype=np.float64)
    bass_fc = np.full(N, 320.0)
    t_step = 0.0
    step_idx = 0
    while t_step < DUR - 0.4:
        ci = int(t_step // chord_dur)
        chord = (PROG_DORIAN if t_step >= 99.0 else PROG_NOIR)[ci % 4]
        in_intro = t_step < 12.0
        in_cut = (46.0 <= t_step <= 85.4)
        in_sus = (85.4 < t_step < 99.0)
        in_b8 = (t_step >= 115.5)

        # In cutaway, hold hypnotic low pedal root with gentler octave pulse (never busy!)
        if in_cut:
            note = chord["bass"] if (step_idx % 4 != 2) else chord["bass"] + 12
            vel = 0.28 if (step_idx % 2 == 0) else 0.14
            peak_fc = 680.0
        elif in_intro:
            note = chord["bass"]
            vel = 0.30 if (step_idx % 2 == 0) else 0.18
            peak_fc = 740.0
        elif in_b8:
            # Driving classic 80s neon synthwave arpeggio!
            note = chord["arp"][step_idx % 4]
            vel = 0.46 if (step_idx % 2 == 0) else 0.32
            peak_fc = 1480.0
        elif in_sus:
            # Creeping noir suspense pulse
            note = chord["arp"][step_idx % 4] if (step_idx % 2 == 0) else chord["bass"]
            vel = 0.38 if (step_idx % 2 == 0) else 0.24
            peak_fc = 960.0
        else:
            note = chord["arp"][step_idx % 4] if (step_idx % 4 in (0, 2, 3)) else chord["bass"]
            vel = 0.36 if (step_idx % 2 == 0) else 0.24
            peak_fc = 900.0

        s_len = int(EIGHTH_S * 0.94 * SR)
        i0 = int(round(t_step * SR))
        i1 = min(N, i0 + s_len)
        if i1 > i0:
            st = np.arange(i1 - i0, dtype=np.float64) / SR
            f = m2f(note)
            # Slight fat Moog unison detune (+/- 3.5 cents)
            ph1 = 2.0 * np.pi * f * (2.0 ** (-3.5 / 1200.0)) * st
            ph2 = 2.0 * np.pi * f * (2.0 ** (3.5 / 1200.0)) * st
            osc = 0.5 * (band_limited_saw(ph1, 9) + band_limited_saw(ph2, 9)) + 0.38 * np.sin(0.5 * (ph1 + ph2))
            amp_env = (1.0 - np.exp(-st / 0.008)) * np.exp(-st / (0.26 if not in_cut else 0.30))
            val = osc * amp_env * vel
            # Subtle stereo width on bass overtones while keeping fundamental tight
            pan_alt = -0.08 if (step_idx % 2 == 0) else 0.08
            bass_l[i0:i1] += val * (1.0 - pan_alt)
            bass_r[i0:i1] += val * (1.0 + pan_alt)
            # Pluck filter envelope sweeps peak_fc -> 260Hz on every 8th note!
            bass_fc[i0:i1] = 260.0 + (peak_fc - 260.0) * np.exp(-st / 0.115)

        t_step += EIGHTH_S
        step_idx += 1

    bass_l = dynamic_lp_2pole(bass_l, bass_fc, q_res=0.28)
    bass_r = dynamic_lp_2pole(bass_r, bass_fc, q_res=0.28)

    # ---- 3. EERIE NOIR ELECTRIC-KEY / GLASSY MOTIF (Sparse, Beat 7A suspense + Beat 1/8 accents!) ----
    # Classic Wolf Among Us fairytale-meets-noir contrast (very sparse, dark LP < 1.9kHz, never cheesy!)
    motif_l = np.zeros(N, dtype=np.float64)
    motif_r = np.zeros(N, dtype=np.float64)
    motif_events = [
        # Intro moody Fabletown whisper (D5 -> F5 -> E5 -> A4)
        (2.86, 74, 0.14), (5.71, 77, 0.11), (11.43, 76, 0.12), (17.14, 69, 0.11),
        # Beat 3 brooding echo
        (34.28, 70, 0.10), (39.99, 69, 0.10),
        # Beat 7A comb-hazard eerie Harmonic Minor tension (F5 -> E5 -> C#5 -> D5!)
        (86.20, 77, 0.16), (87.63, 76, 0.14), (89.06, 73, 0.17), (90.49, 74, 0.15),
        (93.35, 70, 0.15), (94.78, 69, 0.15), (96.21, 73, 0.18), (97.64, 74, 0.14),
        # Beat 7B cool Dorian resolve (E5 -> D5 -> A4)
        (102.0, 76, 0.12), (105.5, 74, 0.12), (110.0, 69, 0.11),
        # Beat 8 neon synthwave glints (A4 -> C5 -> D5 -> F5)
        (117.0, 69, 0.15), (118.43, 72, 0.15), (119.86, 74, 0.16), (121.29, 77, 0.15),
        (122.72, 76, 0.14), (124.15, 74, 0.13),
    ]
    for ts, mn, vel in motif_events:
        i0 = int(round(ts * SR))
        mlen = int(2.6 * SR)
        i1 = min(N, i0 + mlen)
        if i1 <= i0:
            continue
        mt = np.arange(i1 - i0, dtype=np.float64) / SR
        f = m2f(mn)
        # Warm muted Rhodes / analog tine (fundamental + gentle decaying 2nd harmonic — ZERO harsh bell clang!)
        tone = (
            0.78 * np.sin(2.0 * np.pi * f * mt)
            + 0.22 * np.sin(2.0 * np.pi * f * 2.0 * mt) * np.exp(-mt / 0.35)
            + 0.06 * np.sin(2.0 * np.pi * f * 3.0 * mt) * np.exp(-mt / 0.14)
        )
        menv = (1.0 - np.exp(-mt / 0.016)) * np.exp(-mt / 0.92)
        pan = -0.35 if (int(ts) % 2 == 0) else 0.35
        motif_l[i0:i1] += tone * menv * vel * (0.65 - 0.35 * pan)
        motif_r[i0:i1] += tone * menv * vel * (0.65 + 0.35 * pan)
    sos_m = butter(2, 1850.0, btype="low", fs=SR, output="sos")
    motif_l = sosfilt(sos_m, motif_l)
    motif_r = sosfilt(sos_m, motif_r)

    # ---- 4. DARK-GATED 80s NOIR DRUM PULSE (heartbeat kick + muted rim, ZERO bright hiss!) ----
    drum_l = np.zeros(N, dtype=np.float64)
    drum_r = np.zeros(N, dtype=np.float64)
    t_b = 0.0
    b_idx = 0
    while t_b < DUR - 0.4:
        in_cut = (46.0 <= t_b <= 85.4)
        in_b8 = (t_b >= 115.6)
        in_sus = (85.4 < t_b < 99.0)
        beat_in_bar = b_idx % 4

        # Soft dark analog kick (1 & 3 in main/suspense, steady 4-on-floor softly in Beat 8, very sparse in cutaway)
        do_kick = (beat_in_bar == 0) if in_cut else ((beat_in_bar in (0, 2)) if not in_b8 else True)
        if do_kick:
            kv = 0.12 if in_cut else (0.30 if in_b8 else (0.24 if in_sus else 0.20))
            klen = int(0.32 * SR)
            i0 = int(round(t_b * SR))
            i1 = min(N, i0 + klen)
            if i1 > i0:
                kt = np.arange(i1 - i0, dtype=np.float64) / SR
                inst_f = 46.0 + 58.0 * np.exp(-kt / 0.030)
                kph = 2.0 * np.pi * np.cumsum(inst_f / SR)
                kenv = (1.0 - np.exp(-kt / 0.004)) * np.exp(-kt / 0.13)
                kick = np.sin(kph) * kenv * kv
                drum_l[i0:i1] += kick
                drum_r[i0:i1] += kick

        # Soft dark-gated 80s rim/snare-body thud on beat 2 & 4 (ONLY Beats 2-3, 7A, and Beat 8 — super muted!)
        if (not in_cut) and (t_b >= 24.7) and (beat_in_bar in (1, 3)):
            rv = 0.16 if in_b8 else 0.08
            rlen = int(0.24 * SR)
            i0 = int(round(t_b * SR))
            i1 = min(N, i0 + rlen)
            if i1 > i0:
                rt = np.arange(i1 - i0, dtype=np.float64) / SR
                # Dark gated-reverb noise burst + warm 185Hz body (band-limited 220..1250 Hz -> zero harsh snap!)
                nz = rng.standard_normal(i1 - i0)
                sos_r = butter(2, [220.0, 1250.0], btype="band", fs=SR, output="sos")
                nz = sosfilt(sos_r, nz)
                # Classic abrupt gated envelope (~0.13s sustain then tight drop!)
                gate = (1.0 - np.exp(-rt / 0.003)) * np.where(rt < 0.11, 1.0, np.exp(-(rt - 0.11) / 0.035))
                body = np.sin(2.0 * np.pi * 182.0 * rt) * np.exp(-rt / 0.065)
                rim = (0.65 * nz + 0.35 * body) * gate * rv
                drum_l[i0:i1] += rim * 0.96
                drum_r[i0:i1] += rim * 1.04

        t_b += BEAT_S
        b_idx += 1

    # ---- 5. SUBTLE NOCTURNAL TAPE/RAIN AIR (dark BP 220..950 Hz, ultra quiet) ----
    rain_l = rng.standard_normal(N) * 0.0032
    rain_r = rng.standard_normal(N) * 0.0032
    sos_rain = butter(2, [220.0, 950.0], btype="band", fs=SR, output="sos")
    rain_l = sosfiltfilt(sos_rain, rain_l)
    rain_r = sosfiltfilt(sos_rain, rain_r)

    # ---- 6. REVERB, SUM & ANALOG MASTERING ----
    pad_wl, pad_wr = stereo_noir_reverb(pad_l, pad_r, wet=0.46, lp_hz=1850.0)
    mot_wl, mot_wr = stereo_noir_reverb(motif_l, motif_r, wet=0.58, lp_hz=2050.0)
    drm_wl, drm_wr = stereo_noir_reverb(drum_l, drum_r, wet=0.22, lp_hz=1200.0)

    mix_l = pad_wl * 1.15 + bass_l * 0.72 + mot_wl * 1.35 + drm_wl * 0.52 + rain_l
    mix_r = pad_wr * 1.15 + bass_r * 0.72 + mot_wr * 1.35 + drm_wr * 0.52 + rain_r

    # Narration-safe spectral contour: HP 80 Hz (clean on phone+laptop, tight noir low-end), warm LP 2350 Hz
    sos_hp = butter(2, 80.0, btype="high", fs=SR, output="sos")
    sos_lp = butter(3, 2350.0, btype="low", fs=SR, output="sos")
    mix_l = sosfiltfilt(sos_lp, sosfiltfilt(sos_hp, mix_l))
    mix_r = sosfiltfilt(sos_lp, sosfiltfilt(sos_hp, mix_r))

    # Gentle analog tape saturation glue
    mix_l = np.tanh(mix_l * 1.22) / 1.22
    mix_r = np.tanh(mix_r * 1.22) / 1.22

    # Normalize to calm steady RMS = 0.095 (-20.4 dBFS)
    rms_now = float(np.sqrt(0.5 * (np.mean(mix_l ** 2) + np.mean(mix_r ** 2))))
    g = 0.095 / max(1e-8, rms_now)
    mix_l *= g
    mix_r *= g
    pk = float(max(np.max(np.abs(mix_l)), np.max(np.abs(mix_r))))
    if pk > 0.72:
        s = 0.72 / pk
        mix_l *= s; mix_r *= s

    # Clean fade-in / fade-out
    fi = int(0.85 * SR)
    fo = int(1.65 * SR)
    mix_l[:fi] *= np.linspace(0.0, 1.0, fi) ** 1.4
    mix_r[:fi] *= np.linspace(0.0, 1.0, fi) ** 1.4
    mix_l[-fo:] *= np.linspace(1.0, 0.0, fo) ** 1.5
    mix_r[-fo:] *= np.linspace(1.0, 0.0, fo) ** 1.5

    inter = np.empty(N * 2, dtype=np.int16)
    inter[0::2] = np.clip(np.round(mix_l * 32767.0), -32767, 32767).astype(np.int16)
    inter[1::2] = np.clip(np.round(mix_r * 32767.0), -32767, 32767).astype(np.int16)
    with wave.open(str(OUT_WAV), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(inter.tobytes())

    mono = 0.5 * (mix_l + mix_r)
    rms_f = float(np.sqrt(np.mean(mono ** 2)))
    pk_f = float(np.max(np.abs(np.concatenate([mix_l, mix_r]))))
    spec = np.abs(np.fft.rfft(mono)) ** 2
    freqs = np.fft.rfftfreq(len(mono), 1.0 / SR)
    centroid = float(np.sum(freqs * spec) / max(1e-12, np.sum(spec)))
    b_sub = float(np.sum(spec[(freqs >= 20) & (freqs < 120)]) / np.sum(spec)) * 100
    b_low = float(np.sum(spec[(freqs >= 120) & (freqs < 400)]) / np.sum(spec)) * 100
    b_mid = float(np.sum(spec[(freqs >= 400) & (freqs < 1200)]) / np.sum(spec)) * 100
    b_hi  = float(np.sum(spec[freqs >= 1200]) / np.sum(spec)) * 100

    print(f"Wrote {OUT_WAV} ({DUR:.2f}s, {SR}Hz stereo, {OUT_WAV.stat().st_size/1e6:.1f} MB)")
    print(f"  Style: 84 BPM D minor / Harmonic minor -> D Dorian (Wolf Among Us neon-noir)")
    print(f"  RMS={rms_f:.4f} ({20*np.log10(max(1e-9,rms_f)):.1f} dBFS)  Peak={pk_f:.4f} ({20*np.log10(max(1e-9,pk_f)):.1f} dBFS)")
    print(f"  Spectral centroid={centroid:.0f} Hz")
    print(f"  Band energy: sub(20-120)={b_sub:.1f}%  low-mid(120-400)={b_low:.1f}%  mid(400-1.2k)={b_mid:.1f}%  high(1.2k+)={b_hi:.1f}%")


if __name__ == "__main__":
    main()
