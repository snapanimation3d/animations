#!/usr/bin/env python3
"""
Synthesize a subtle, warm, dark lo-fi chill ambient synth-pad & soft muted pulse bed
tailored to sit far underneath educational narration with ZERO royalty-free melody clutter.

Specs:
  - 48 kHz stereo 16-bit PCM WAV, exact 126.24s (matches ep2 narration/manifest)
  - 78 BPM mellow jazzy maj9/min9 chord progression (warm analog detuned voices)
  - Time-varying warm low-pass filter (darker under Beat 4..6C cutaway, gently airier in Beat 8)
  - Soft muted sub-pulse (<105 Hz), lush dark stereo diffusion, subtle tape warmth & vinyl-like air
  - Clean spectral pocket above 1.2 kHz so narration presence stays 100% clear
"""
from pathlib import Path
import wave
import numpy as np
from scipy.signal import butter, sosfiltfilt, sosfilt

SR = 48000
DUR = 126.24
N = int(round(DUR * SR))
OUT_WAV = Path(r"C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\build\invented-escalator-blender-fluid\bgm_lofi_pad.wav")

BPM = 78.0
BEAT_S = 60.0 / BPM
BAR_S = BEAT_S * 4.0

# MIDI -> Hz
def m2f(m: float) -> float:
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))

# Warm, mellow, non-cheesy lo-fi chord progression (2 bars = 6.154s each)
# Key center: Fmaj / Dm9 (deep, calm, modern, slightly nocturnal mall vibe)
CHORDS = [
    [50, 57, 60, 64, 67],   # Dm9      (D3, A3, C4, E4, G4)
    [43, 53, 57, 60, 64],   # G13sus4  (G2, F3, A3, C4, E4)
    [48, 55, 59, 62, 64],   # Cmaj9    (C3, G3, B3, D4, E4)
    [45, 52, 55, 59, 62],   # Am9      (A2, E3, G3, B3, D4)
    [41, 52, 55, 57, 60],   # Fmaj9    (F2, E3, G3, A3, C4)
    [40, 50, 55, 57, 62],   # Em7add11 (E2, D3, G3, A3, D4)
    [50, 57, 60, 64, 67],   # Dm9
    [45, 55, 58, 61, 64],   # A7(b9/no5)-lite warm dim resolve (A2, G3, Bb3, C#4, E4)
]

def soft_analog_wave(phase: np.ndarray) -> np.ndarray:
    # Warm band-limited saw/triangle blend (rich low harmonics, zero harsh digital fizz)
    return (
        0.58 * np.sin(phase)
        + 0.24 * np.sin(2.0 * phase)
        + 0.11 * np.sin(3.0 * phase)
        + 0.045 * np.sin(4.0 * phase)
        + 0.020 * np.sin(5.0 * phase)
    )

def apply_one_pole_dynamic_lp(x: np.ndarray, cutoff_hz: np.ndarray) -> np.ndarray:
    # Vectorized-chunk 2-pole cascaded smooth low-pass filter (time-varying cutoff, zero clicks!)
    y = np.empty_like(x)
    y2 = np.empty_like(x)
    # Process in 256-sample blocks for fast silky filter movement
    blk = 256
    z1 = 0.0
    z2 = 0.0
    for i0 in range(0, len(x), blk):
        i1 = min(len(x), i0 + blk)
        fc = float(np.clip(cutoff_hz[i0], 140.0, 2400.0))
        a = float(1.0 - np.exp(-2.0 * np.pi * fc / SR))
        seg = x[i0:i1]
        out1 = np.empty_like(seg)
        out2 = np.empty_like(seg)
        for k in range(len(seg)):
            z1 += a * (seg[k] - z1)
            z2 += a * (z1 - z2)
            out1[k] = z1
            out2[k] = z2
        y[i0:i1] = out1
        y2[i0:i1] = out2
    return y2

def make_stereo_plate(l_in: np.ndarray, r_in: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    # Multi-tap modulated-free dark stereo diffusion network (zero metallic ringing)
    taps_l = [(0.037, 0.28), (0.067, 0.24), (0.113, 0.20), (0.173, 0.16), (0.251, 0.12), (0.347, 0.09), (0.479, 0.06)]
    taps_r = [(0.043, 0.28), (0.079, 0.24), (0.127, 0.20), (0.191, 0.16), (0.277, 0.12), (0.379, 0.09), (0.509, 0.06)]
    mono_cross = 0.5 * (l_in + r_in)
    wl = np.zeros_like(l_in)
    wr = np.zeros_like(r_in)
    for d, g in taps_l:
        k = int(d * SR)
        wl[k:] += (0.65 * l_in[:-k] + 0.35 * mono_cross[:-k]) * g
    for d, g in taps_r:
        k = int(d * SR)
        wr[k:] += (0.65 * r_in[:-k] + 0.35 * mono_cross[:-k]) * g
    sos_rev = butter(2, 1650.0, btype="low", fs=SR, output="sos")
    wl = sosfilt(sos_rev, wl)
    wr = sosfilt(sos_rev, wr)
    # Cross-feed second reflection pass for lush ambient tail
    wl2 = np.zeros_like(wl)
    wr2 = np.zeros_like(wr)
    k1, k2 = int(0.211 * SR), int(0.293 * SR)
    wl2[k1:] += wr[:-k1] * 0.38
    wr2[k2:] += wl[:-k2] * 0.38
    wl2 = sosfilt(sos_rev, wl2)
    wr2 = sosfilt(sos_rev, wr2)
    return 0.55 * l_in + 0.48 * (wl + wl2), 0.55 * r_in + 0.48 * (wr + wr2)

def main() -> None:
    rng = np.random.default_rng(20261220)
    t = np.arange(N, dtype=np.float64) / SR

    # Subtle tape wow/flutter (~0.18 Hz slow drift, +/- 0.18% pitch -> authentic lo-fi analog warmth!)
    wow = 1.0 + 0.0018 * np.sin(2.0 * np.pi * 0.18 * t) + 0.0009 * np.sin(2.0 * np.pi * 0.47 * t + 1.1)

    pad_l = np.zeros(N, dtype=np.float64)
    pad_r = np.zeros(N, dtype=np.float64)
    sub_bus = np.zeros(N, dtype=np.float64)

    chord_dur = BAR_S * 2.0  # 6.154s per chord
    overlap = 1.65           # silky crossfade between chords (zero abrupt jumps!)
    n_chords = int(np.ceil(DUR / chord_dur)) + 1

    # Section energy map (matches ep2 raw timeline: 46.0..85.4 cutaway, 116.26..126.24 Beat 8 dance!)
    # Beat 8 gently lifts warmth and subtle pulse; cutaway stays super calm & dark.
    def section_cut_hz(tt: np.ndarray) -> np.ndarray:
        # Slightly darker/intimate during technical cutaway (46.0..85.4s)
        fc = np.full_like(tt, 880.0)
        # Slow gentle breathing LFO
        fc += 135.0 * np.sin(2.0 * np.pi * 0.065 * tt - 0.5)
        w_cut = np.clip((tt - 44.5) / 2.5, 0.0, 1.0) * np.clip((87.5 - tt) / 3.0, 0.0, 1.0)
        fc -= 170.0 * w_cut
        # Gently warmer & airier on Beat 8 dance finale (115.5..126.24s)
        w_b8 = np.clip((tt - 115.2) / 2.2, 0.0, 1.0)
        fc += 540.0 * w_b8
        return fc

    # Render overlapping warm chord pads
    for ci in range(n_chords):
        chord = CHORDS[ci % len(CHORDS)]
        t_start = ci * chord_dur - (0.5 * overlap if ci > 0 else 0.0)
        t_end = (ci + 1) * chord_dur + 0.5 * overlap
        i0 = max(0, int(round(t_start * SR)))
        i1 = min(N, int(round(t_end * SR)))
        if i1 <= i0:
            continue
        seg_len = i1 - i0
        tt = t[i0:i1]
        u = (tt - t_start) / max(1e-6, (t_end - t_start))
        # Smooth cosine-ish attack & release envelope
        att_s = min(overlap * 0.95, 0.35 * (t_end - t_start))
        rel_s = min(overlap * 0.95, 0.35 * (t_end - t_start))
        env_att = np.clip((tt - t_start) / att_s, 0.0, 1.0)
        env_rel = np.clip((t_end - tt) / rel_s, 0.0, 1.0)
        env = np.sin(0.5 * np.pi * env_att) * np.sin(0.5 * np.pi * env_rel)

        c_l = np.zeros(seg_len, dtype=np.float64)
        c_r = np.zeros(seg_len, dtype=np.float64)
        dt_w = wow[i0:i1] / SR

        for vi, midi_note in enumerate(chord):
            base_f = m2f(midi_note)
            # Root bass voice: centered warm tone; upper voices include gentle +1oct airy pad shimmer
            is_bass = (vi == 0)
            amp = 0.14 if is_bass else (0.18 if vi <= 2 else 0.19)
            pan = 0.0 if is_bass else (-0.52 if vi % 2 == 1 else 0.52)
            detunes = [-6.5, 0.0, 6.8] if not is_bass else [-2.5, 2.5]
            vl = np.zeros(seg_len, dtype=np.float64)
            vr = np.zeros(seg_len, dtype=np.float64)
            for di, cents in enumerate(detunes):
                f = base_f * (2.0 ** (cents / 1200.0))
                ph0 = rng.uniform(0.0, 2.0 * np.pi)
                ph = ph0 + 2.0 * np.pi * f * np.cumsum(dt_w)
                w = soft_analog_wave(ph) if not is_bass else (0.85 * np.sin(ph) + 0.15 * np.sin(2.0 * ph))
                if vi >= 2:
                    # Subtle airy octave-up sine/triangle shimmer so chords read warmly on laptop/phone speakers
                    w = w + 0.36 * np.sin(2.0 * ph + 0.4) + 0.10 * np.sin(3.0 * ph + 0.9)
                if di == 0:
                    vl += w * (0.72 - 0.12 * pan)
                    vr += w * (0.28 + 0.12 * pan)
                elif di == len(detunes) - 1:
                    vl += w * (0.28 - 0.12 * pan)
                    vr += w * (0.72 + 0.12 * pan)
                else:
                    vl += w * 0.50
                    vr += w * 0.50
            g = amp / len(detunes)
            c_l += vl * g
            c_r += vr * g

        pad_l[i0:i1] += c_l * env
        pad_r[i0:i1] += c_r * env

        # Soft subtle warm sub-bass sustain on chord root (kept light so phone/laptop speakers don't drown in sub!)
        sub_midi = chord[0]
        sub_f = m2f(sub_midi)
        sub_ph = rng.uniform(0, 2 * np.pi) + 2.0 * np.pi * sub_f * np.cumsum(dt_w)
        sub_bus[i0:i1] += 0.055 * np.sin(sub_ph) * env

    # Subtle mellow pulse (soft low heartbeat thump — NO clicky trap kick, NO snare/hats!)
    # Sparse half-bar pulse in Beats 1-3 & 7, almost off in cutaway 4-6C, gentle quarter-note groove in Beat 8!
    pulse_l = np.zeros(N, dtype=np.float64)
    pulse_r = np.zeros(N, dtype=np.float64)
    t_b = 0.0
    beat_idx = 0
    while t_b < DUR - 0.5:
        in_cut = (46.0 <= t_b <= 85.4)
        in_b8 = (t_b >= 115.6)
        do_hit = False
        vel = 0.0
        if in_b8:
            do_hit = True
            vel = 0.16 if (beat_idx % 2 == 0) else 0.08
        elif in_cut:
            do_hit = (beat_idx % 4 == 0)
            vel = 0.055
        else:
            do_hit = (beat_idx % 2 == 0)
            vel = 0.10 if (beat_idx % 4 == 0) else 0.06
        if do_hit:
            p_len = int(0.32 * SR)
            i0 = int(round(t_b * SR))
            i1 = min(N, i0 + p_len)
            if i1 > i0:
                pt = np.arange(i1 - i0, dtype=np.float64) / SR
                # Smooth pitch drop 82Hz -> 44Hz
                inst_f = 44.0 + 38.0 * np.exp(-pt / 0.042)
                ph = 2.0 * np.pi * np.cumsum(inst_f / SR)
                penv = (1.0 - np.exp(-pt / 0.010)) * np.exp(-pt / 0.125)
                thump = np.sin(ph) * penv * vel
                pulse_l[i0:i1] += thump
                pulse_r[i0:i1] += thump
        t_b += BEAT_S
        beat_idx += 1

    # Very subtle warm low-level analog tape hiss / room air (dark low-passed < 900 Hz, barely perceptible)
    air_l = rng.standard_normal(N) * 0.0028
    air_r = rng.standard_normal(N) * 0.0028
    sos_air = butter(2, [180.0, 920.0], btype="band", fs=SR, output="sos")
    air_l = sosfiltfilt(sos_air, air_l)
    air_r = sosfiltfilt(sos_air, air_r)

    # Dynamic warm low-pass on the synth pads
    fc = section_cut_hz(t)
    pad_l = apply_one_pole_dynamic_lp(pad_l, fc)
    pad_r = apply_one_pole_dynamic_lp(pad_r, fc)

    # Lush dark stereo plate diffusion
    wet_l, wet_r = make_stereo_plate(pad_l, pad_r)

    # Combine stems cleanly
    mix_l = wet_l + sub_bus + pulse_l + air_l
    mix_r = wet_r + sub_bus + pulse_r + air_r

    # Gentle high-pass at 82 Hz (clean, translates on laptop/phone without rumble!) & warm LP at 2150 Hz
    sos_hp = butter(2, 82.0, btype="high", fs=SR, output="sos")
    sos_lp = butter(3, 2150.0, btype="low", fs=SR, output="sos")
    mix_l = sosfiltfilt(sos_lp, sosfiltfilt(sos_hp, mix_l))
    mix_r = sosfiltfilt(sos_lp, sosfiltfilt(sos_hp, mix_r))

    # Gentle analog tape saturation warmth
    mix_l = np.tanh(mix_l * 1.15) / 1.15
    mix_r = np.tanh(mix_r * 1.15) / 1.15

    # Normalize to calm consistent RMS = 0.085 (steady bed, no sudden peaks)
    rms_now = float(np.sqrt(0.5 * (np.mean(mix_l ** 2) + np.mean(mix_r ** 2))))
    gain = 0.085 / max(1e-8, rms_now)
    mix_l *= gain
    mix_r *= gain

    # Soft peak safety
    pk = float(max(np.max(np.abs(mix_l)), np.max(np.abs(mix_r))))
    if pk > 0.65:
        s = 0.65 / pk
        mix_l *= s
        mix_r *= s

    # Clean fade in/out
    fi = int(0.90 * SR)
    fo = int(1.60 * SR)
    w_in = np.linspace(0.0, 1.0, fi) ** 1.5
    w_out = np.linspace(1.0, 0.0, fo) ** 1.5
    mix_l[:fi] *= w_in; mix_r[:fi] *= w_in
    mix_l[-fo:] *= w_out; mix_r[-fo:] *= w_out

    # Save 16-bit PCM stereo WAV
    inter = np.empty(N * 2, dtype=np.int16)
    inter[0::2] = np.clip(np.round(mix_l * 32767.0), -32767, 32767).astype(np.int16)
    inter[1::2] = np.clip(np.round(mix_r * 32767.0), -32767, 32767).astype(np.int16)
    with wave.open(str(OUT_WAV), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(inter.tobytes())

    # Acoustic measurements (honest reporting — cannot listen!)
    mono = 0.5 * (mix_l + mix_r)
    rms_final = float(np.sqrt(np.mean(mono ** 2)))
    pk_final = float(np.max(np.abs(np.concatenate([mix_l, mix_r]))))
    spec = np.abs(np.fft.rfft(mono))
    freqs = np.fft.rfftfreq(len(mono), 1.0 / SR)
    pwr = spec ** 2
    centroid = float(np.sum(freqs * pwr) / max(1e-12, np.sum(pwr)))
    b_sub = float(np.sum(pwr[(freqs >= 20) & (freqs < 120)]) / np.sum(pwr)) * 100
    b_low = float(np.sum(pwr[(freqs >= 120) & (freqs < 400)]) / np.sum(pwr)) * 100
    b_mid = float(np.sum(pwr[(freqs >= 400) & (freqs < 1200)]) / np.sum(pwr)) * 100
    b_hi  = float(np.sum(pwr[freqs >= 1200]) / np.sum(pwr)) * 100

    print(f"Wrote {OUT_WAV} ({DUR:.2f}s, {SR}Hz stereo, {OUT_WAV.stat().st_size/1e6:.1f} MB)")
    print(f"  RMS={rms_final:.4f} ({20*np.log10(max(1e-9,rms_final)):.1f} dBFS)  Peak={pk_final:.4f} ({20*np.log10(max(1e-9,pk_final)):.1f} dBFS)")
    print(f"  Spectral centroid={centroid:.0f} Hz")
    print(f"  Band energy: sub(20-120)={b_sub:.1f}%  low-mid(120-400)={b_low:.1f}%  mid(400-1.2k)={b_mid:.1f}%  high(1.2k+)={b_hi:.1f}%")
    print(f"  Narration-presence pocket (>1.2kHz): {b_hi:.1f}% (clean & dark!)")

if __name__ == "__main__":
    main()
