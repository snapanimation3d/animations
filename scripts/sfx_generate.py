#!/usr/bin/env python3
"""
Upbeat 122 BPM Anime-Adventure & Engineering Discovery Soundtrack + Silky Foley.
Uses FluidSynth + FluidR3_GM.sf2 real sampled instruments (Pizzicato Strings,
Bright Acoustic Piano, Marimba, Acoustic Bass, Crisp Light Percussion) so the
music sounds energetic, playful, crisp, and studio-produced — never sleepy or synthetic!
"""

import argparse
import json
import shutil
import subprocess
import wave
from pathlib import Path

import mido
import numpy as np
from scipy.signal import butter, sosfilt

SR = 48000
SOUNDFONT_CANDIDATES = [
    "/usr/share/sounds/sf2/FluidR3_GM.sf2",
    "/usr/local/share/sounds/sf2/FluidR3_GM.sf2",
    "C:/soundfonts/FluidR3_GM.sf2",
]


def lowpass(sig: np.ndarray, cutoff: float, order: int = 4) -> np.ndarray:
    sos = butter(order, min(cutoff, SR * 0.45), btype="low", fs=SR, output="sos")
    return sosfilt(sos, sig)


def bandpass(sig: np.ndarray, lo: float, hi: float, order: int = 3) -> np.ndarray:
    sos = butter(order, [max(20.0, lo), min(hi, SR * 0.45)], btype="band", fs=SR, output="sos")
    return sosfilt(sos, sig)


def apply_stereo_reverb(mono: np.ndarray, mix: float = 0.25) -> np.ndarray:
    n = len(mono)
    wet_l = np.zeros(n)
    wet_r = np.zeros(n)
    for d, g in [(0.027, 0.34), (0.051, 0.25), (0.083, 0.19), (0.129, 0.13)]:
        k = int(d * SR)
        if k < n:
            wet_l[k:] += mono[: n - k] * g
    for d, g in [(0.035, 0.33), (0.064, 0.24), (0.099, 0.18), (0.151, 0.12)]:
        k = int(d * SR)
        if k < n:
            wet_r[k:] += mono[: n - k] * g
    wet_l = lowpass(wet_l, 3400, order=2)
    wet_r = lowpass(wet_r, 3400, order=2)
    return np.column_stack([(1.0 - mix) * mono + mix * wet_l, (1.0 - mix) * mono + mix * wet_r])


def compose_upbeat_anime_midi(total_dur: float, midi_path: Path) -> None:
    """
    Compose a warm, smooth 92 BPM cozy-curious acoustic documentary groove tailored
    to sit cleanly underneath a warm alto narrator without rushing or cluttering:
      Ch 0: Soft Pizzicato Strings (GM 45) — gentle curious pulse
      Ch 1: Rosewood Marimba (GM 12) — sparse, melodic curiosity motif
      Ch 2: Warm Felt Acoustic Piano (GM 1) — lush sustained maj7/m7 voicings
      Ch 3: Upright Acoustic Bass (GM 32) — warm relaxed walking support
      Ch 9: Soft Brushed Percussion — minimal subtle groove
    """
    bpm = 116
    tpb = 480
    sec_per_beat = 60.0 / bpm
    total_beats = int(np.ceil(total_dur / sec_per_beat)) + 4

    mid = mido.MidiFile(ticks_per_beat=tpb)
    track = mido.MidiTrack()
    mid.tracks.append(track)

    track.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm), time=0))

    # Instrument program setup
    events: list[tuple[int, mido.Message]] = [
        (0, mido.Message("program_change", channel=0, program=45, time=0)),  # Pizzicato Strings
        (0, mido.Message("program_change", channel=1, program=12, time=0)),  # Marimba
        (0, mido.Message("program_change", channel=2, program=1, time=0)),   # Warm Acoustic Piano
        (0, mido.Message("program_change", channel=3, program=32, time=0)),  # Acoustic Bass
        (0, mido.Message("control_change", channel=0, control=7, value=78, time=0)),
        (0, mido.Message("control_change", channel=1, control=7, value=68, time=0)),
        (0, mido.Message("control_change", channel=2, control=7, value=74, time=0)),
        (0, mido.Message("control_change", channel=3, control=7, value=82, time=0)),
        (0, mido.Message("control_change", channel=9, control=7, value=54, time=0)),
    ]

    def add_note(ch: int, note: int, vel: int, start_beat: float, dur_beats: float) -> None:
        t0 = int(round(start_beat * tpb))
        t1 = int(round((start_beat + dur_beats) * tpb))
        events.append((t0, mido.Message("note_on", channel=ch, note=note, velocity=vel, time=0)))
        events.append((t1, mido.Message("note_off", channel=ch, note=note, velocity=0, time=0)))

    # Warm, curious documentary progression in D Major / B Minor (Gmaj7 -> A6 -> F#m7 -> Bm7 -> Em7 -> A7 -> Dmaj9 -> A9sus4)
    bars = [
        {"bass": 43, "fifth": 50, "pizz": [55, 59, 62, 66], "arp": [(0.0, 67), (1.0, 71), (1.5, 74), (2.5, 78), (3.5, 74)]},
        {"bass": 45, "fifth": 52, "pizz": [57, 61, 64, 66], "arp": [(0.0, 69), (1.0, 73), (2.0, 76), (3.0, 73)]},
        {"bass": 42, "fifth": 49, "pizz": [54, 57, 61, 64], "arp": [(0.0, 66), (1.0, 69), (1.5, 73), (2.5, 76), (3.5, 73)]},
        {"bass": 47, "fifth": 54, "pizz": [59, 62, 66, 69], "arp": [(0.0, 71), (1.0, 74), (2.0, 78), (3.0, 74)]},
        {"bass": 40, "fifth": 47, "pizz": [52, 55, 59, 62], "arp": [(0.0, 64), (1.0, 67), (1.5, 71), (2.5, 74), (3.5, 71)]},
        {"bass": 45, "fifth": 52, "pizz": [57, 61, 64, 67], "arp": [(0.0, 69), (1.0, 73), (2.0, 76), (3.0, 73)]},
        {"bass": 38, "fifth": 45, "pizz": [50, 54, 57, 64], "arp": [(0.0, 66), (1.0, 69), (1.5, 74), (2.5, 76), (3.5, 74)]},
        {"bass": 45, "fifth": 52, "pizz": [57, 62, 64, 67], "arp": [(0.0, 69), (1.5, 74), (2.5, 73), (3.5, 69)]},
    ]

    num_bars = (total_beats // 4) + 1
    for bar_idx in range(num_bars):
        b0 = bar_idx * 4.0
        ch = bars[bar_idx % len(bars)]

        # Warm, unhurried upright bass (beats 0.0 and 2.5)
        add_note(3, ch["bass"], 70, b0 + 0.0, 1.85)
        add_note(3, ch["fifth"], 58, b0 + 2.5, 1.25)

        # Gentle spacious pizzicato pulse
        for step, vel in [(0.0, 56), (1.5, 44), (2.0, 52), (3.0, 46)]:
            for n in ch["pizz"]:
                add_note(0, n, vel, b0 + step, 0.45)

        # Sparse, warm rosewood marimba curiosity motif (lots of breathing room!)
        for offset_b, n in ch["arp"]:
            add_note(1, n, 52, b0 + offset_b, 0.55)

        # Lush warm sustained piano chords (low velocity, cozy resonance)
        for n in ch["pizz"]:
            add_note(2, n, 46, b0 + 0.0, 2.2)
            add_note(2, n + 12, 36, b0 + 2.0, 1.8)

        # Subtle mellow brushed percussion groove (Ch 9)
        add_note(9, 36, 54, b0 + 0.0, 0.2)   # Soft brush kick
        add_note(9, 37, 38, b0 + 2.0, 0.15)  # Gentle rim tap
        add_note(9, 36, 42, b0 + 2.5, 0.2)   # Soft syncopated kick
        for h in [0, 2, 4, 6]:
            add_note(9, 70, 26, b0 + h * 0.5, 0.12)  # Whisper-light shaker

    # Sort and convert absolute ticks to MIDI delta times
    events.sort(key=lambda x: (x[0], 0 if x[1].type == "note_off" else 1))
    last_tick = 0
    for tick, msg in events:
        msg.time = max(0, tick - last_tick)
        track.append(msg)
        last_tick = tick

    mid.save(str(midi_path))


def _midi_to_hz(note: int) -> float:
    return 440.0 * (2.0 ** ((note - 69) / 12.0))


def _synth_pizzicato(freq: float, dur: float, vel: float) -> np.ndarray:
    """Warm acoustic plucked pizzicato string via damped Karplus-Strong + body resonance."""
    n = max(1, int(SR * (dur + 0.18)))
    t = np.linspace(0.0, n / SR, n, endpoint=False)
    # Bright plucked harmonics with fast high-frequency decay (natural gut/nylon pluck)
    sig = (
        1.00 * np.sin(2 * np.pi * freq * t) * np.exp(-t / 0.14)
        + 0.55 * np.sin(2 * np.pi * freq * 2.0 * t + 0.2) * np.exp(-t / 0.085)
        + 0.28 * np.sin(2 * np.pi * freq * 3.0 * t + 0.5) * np.exp(-t / 0.048)
        + 0.12 * np.sin(2 * np.pi * freq * 4.0 * t) * np.exp(-t / 0.028)
    )
    attack = 1.0 - np.exp(-t / 0.0025)
    return sig * attack * vel * 0.11


def _synth_marimba(freq: float, dur: float, vel: float) -> np.ndarray:
    """Crisp rosewood marimba bar (fundamental + 4th-harmonic overtone + soft mallet transient)."""
    n = max(1, int(SR * (dur + 0.22)))
    t = np.linspace(0.0, n / SR, n, endpoint=False)
    sig = (
        1.00 * np.sin(2 * np.pi * freq * t) * np.exp(-t / 0.17)
        + 0.28 * np.sin(2 * np.pi * freq * 3.98 * t) * np.exp(-t / 0.032)
        + 0.08 * np.sin(2 * np.pi * freq * 9.2 * t) * np.exp(-t / 0.010)
    )
    attack = 1.0 - np.exp(-t / 0.0018)
    return sig * attack * vel * 0.13


def _synth_piano(freq: float, dur: float, vel: float) -> np.ndarray:
    """Bright acoustic piano chord voicing with slight unison detune and hammer attack."""
    n = max(1, int(SR * (dur + 0.35)))
    t = np.linspace(0.0, n / SR, n, endpoint=False)
    sig = (
        0.55 * np.sin(2 * np.pi * freq * t) * np.exp(-t / 0.42)
        + 0.45 * np.sin(2 * np.pi * (freq * 1.0012) * t + 0.15) * np.exp(-t / 0.38)
        + 0.42 * np.sin(2 * np.pi * freq * 2.0 * t) * np.exp(-t / 0.24)
        + 0.22 * np.sin(2 * np.pi * freq * 3.0 * t) * np.exp(-t / 0.14)
        + 0.10 * np.sin(2 * np.pi * freq * 4.0 * t) * np.exp(-t / 0.075)
    )
    attack = 1.0 - np.exp(-t / 0.003)
    return sig * attack * vel * 0.065


def _synth_bass(freq: float, dur: float, vel: float) -> np.ndarray:
    """Warm walking upright acoustic bass."""
    n = max(1, int(SR * (dur + 0.15)))
    t = np.linspace(0.0, n / SR, n, endpoint=False)
    sig = (
        1.00 * np.sin(2 * np.pi * freq * t) * np.exp(-t / 0.34)
        + 0.42 * np.sin(2 * np.pi * freq * 2.0 * t) * np.exp(-t / 0.16)
        + 0.14 * np.sin(2 * np.pi * freq * 3.0 * t) * np.exp(-t / 0.08)
    )
    attack = 1.0 - np.exp(-t / 0.006)
    return sig * attack * vel * 0.22


def _synth_perc(note: int, vel: float, rng: np.random.Generator) -> np.ndarray:
    if note == 36:  # Soft punchy brush kick
        n = int(SR * 0.18)
        t = np.linspace(0.0, 0.18, n, endpoint=False)
        f = 135.0 * np.exp(-t / 0.022) + 52.0
        phase = 2 * np.pi * np.cumsum(f) / SR
        env = (1.0 - np.exp(-t / 0.002)) * np.exp(-t / 0.055)
        return np.sin(phase) * env * vel * 0.24
    if note == 37:  # Crisp side-stick rim click
        n = int(SR * 0.08)
        t = np.linspace(0.0, 0.08, n, endpoint=False)
        click = (np.sin(2 * np.pi * 1650 * t) + 0.6 * np.sin(2 * np.pi * 2420 * t)) * np.exp(-t / 0.009)
        noise = bandpass(rng.standard_normal(n), 1400, 5200, order=2) * np.exp(-t / 0.012)
        return (click * 0.6 + noise * 0.4) * vel * 0.14
    if note == 42:  # Light closed hi-hat
        n = int(SR * 0.055)
        t = np.linspace(0.0, 0.055, n, endpoint=False)
        noise = bandpass(rng.standard_normal(n), 6500, 13000, order=2) * np.exp(-t / 0.014)
        return noise * vel * 0.07
    # Maracas shaker (70)
    n = int(SR * 0.075)
    t = np.linspace(0.0, 0.075, n, endpoint=False)
    noise = bandpass(rng.standard_normal(n), 4800, 11500, order=2) * np.sin(np.pi * t / 0.075) ** 1.5
    return noise * vel * 0.055


def render_midi_acoustic_fallback(midi_path: Path, wav_path: Path, total_dur: float) -> None:
    """Cross-platform studio acoustic-modeled MIDI renderer (no FluidSynth/SF2 binary required)."""
    mid = mido.MidiFile(str(midi_path))
    n_total = int(SR * (total_dur + 0.5))
    buf_l = np.zeros(n_total, dtype=np.float64)
    buf_r = np.zeros(n_total, dtype=np.float64)
    rng = np.random.default_rng(122)

    # Parse note-on/off pairs with exact timing in seconds
    tempo = 500000
    tpb = mid.ticks_per_beat
    abs_sec = 0.0
    active: dict[tuple[int, int], tuple[float, int]] = {}
    notes: list[tuple[int, int, int, float, float]] = []

    for msg in mid.tracks[0]:
        abs_sec += mido.tick2second(msg.time, tpb, tempo)
        if msg.type == "set_tempo":
            tempo = msg.tempo
        elif msg.type == "note_on" and msg.velocity > 0:
            active[(msg.channel, msg.note)] = (abs_sec, msg.velocity)
        elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
            key = (msg.channel, msg.note)
            if key in active:
                t0, vel = active.pop(key)
                notes.append((msg.channel, msg.note, vel, t0, max(0.05, abs_sec - t0)))

    # Stereo panning per instrument for wide studio mix
    pan_map = {0: 0.36, 1: 0.64, 2: 0.44, 3: 0.50, 9: 0.52}
    for ch, note, vel_i, t0, dur in notes:
        if t0 >= total_dur:
            continue
        vel = vel_i / 127.0
        freq = _midi_to_hz(note)
        if ch == 0:
            sig = _synth_pizzicato(freq, dur, vel)
        elif ch == 1:
            sig = _synth_marimba(freq, dur, vel)
        elif ch == 2:
            sig = _synth_piano(freq, dur, vel)
        elif ch == 3:
            sig = _synth_bass(freq, dur, vel)
        elif ch == 9:
            sig = _synth_perc(note, vel, rng)
        else:
            continue

        idx = int(t0 * SR)
        end = min(n_total, idx + len(sig))
        if end <= idx:
            continue
        pan = pan_map.get(ch, 0.5)
        seg = sig[: end - idx]
        buf_l[idx:end] += seg * np.sqrt(1.0 - pan)
        buf_r[idx:end] += seg * np.sqrt(pan)

    # Subtle room reverb + trim + warm mastering EQ
    mono_mix = 0.5 * (buf_l + buf_r)
    reverb = apply_stereo_reverb(mono_mix, mix=0.20)
    stereo = np.column_stack([buf_l * 0.85 + reverb[:, 0] * 0.25, buf_r * 0.85 + reverb[:, 1] * 0.25])
    peak = np.max(np.abs(stereo)) + 1e-6
    stereo = stereo * (0.78 / peak)

    raw_wav = wav_path.with_name("score_raw.wav")
    write_wav_stereo(stereo[: int(SR * total_dur)], raw_wav)

    fade_out_start = max(0.0, total_dur - 1.6)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(raw_wav),
            "-t",
            f"{total_dur:.3f}",
            "-af",
            f"highpass=f=55,lowpass=f=4800,equalizer=f=2100:t=q:w=1.1:g=-4.0,afade=t=in:st=0:d=0.8,afade=t=out:st={fade_out_start:.3f}:d=1.8",
            "-ar",
            str(SR),
            "-ac",
            "2",
            str(wav_path),
        ],
        check=True,
    )


def render_midi_fluidsynth(midi_path: Path, wav_path: Path, total_dur: float) -> None:
    sf2 = next((p for p in SOUNDFONT_CANDIDATES if Path(p).exists()), None)
    if not shutil.which("fluidsynth") or not sf2:
        print("[sfx] FluidSynth/SF2 not found locally; using studio acoustic-modeled synthesizer...")
        render_midi_acoustic_fallback(midi_path, wav_path, total_dur)
        return

    raw_wav = wav_path.with_name("score_raw.wav")
    subprocess.run(
        [
            "fluidsynth",
            "-ni",
            "-g",
            "0.85",
            "-R",
            "1",
            "-C",
            "1",
            "-r",
            str(SR),
            "-F",
            str(raw_wav),
            sf2,
            str(midi_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    # Trim cleanly to exact episode duration with smooth fade-in & fade-out + gentle warmth
    fade_out_start = max(0.0, total_dur - 1.6)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(raw_wav),
            "-t",
            f"{total_dur:.3f}",
            "-af",
            f"highpass=f=55,equalizer=f=2200:t=q:w=1.2:g=-3.0,afade=t=in:st=0:d=0.6,afade=t=out:st={fade_out_start:.3f}:d=1.5",
            "-ar",
            str(SR),
            "-ac",
            "2",
            str(wav_path),
        ],
        check=True,
    )


# ---------- Silky Filtered Cinematic Foley / SFX ----------

def synth_whoosh(duration: float = 0.45) -> np.ndarray:
    n = int(SR * duration)
    t = np.linspace(0.0, duration, n, endpoint=False)
    rng = np.random.default_rng(42)
    filtered = bandpass(rng.standard_normal(n), 220, 1400, order=3)
    env = np.sin(np.pi * t / duration) ** 1.7
    warm_sub = 0.14 * np.sin(2 * np.pi * (110 + 95 * np.sin(np.pi * t / duration)) * t)
    return apply_stereo_reverb((filtered * 0.6 + warm_sub) * env * 0.42, mix=0.30)


def synth_pop(duration: float = 0.18) -> np.ndarray:
    n = int(SR * duration)
    t = np.linspace(0.0, duration, n, endpoint=False)
    freq = 480 + 260 * np.exp(-t / 0.016)
    phase = 2 * np.pi * np.cumsum(freq) / SR
    env = (1.0 - np.exp(-t / 0.003)) * np.exp(-t / 0.038)
    return apply_stereo_reverb(lowpass((np.sin(phase) + 0.2 * np.sin(2 * phase)) * env * 0.40, 2400), mix=0.22)


def synth_error(duration: float = 0.45) -> np.ndarray:
    n = int(SR * duration)
    t = np.linspace(0.0, duration, n, endpoint=False)
    env = (1.0 - np.exp(-t / 0.015)) * np.exp(-t / 0.16)
    sig = (0.65 * np.sin(2 * np.pi * 116 * t) + 0.35 * np.sin(2 * np.pi * 174 * t)) * env * 0.48
    return apply_stereo_reverb(lowpass(sig, 750), mix=0.28)


def synth_crack(duration: float = 0.60) -> np.ndarray:
    n = int(SR * duration)
    t = np.linspace(0.0, duration, n, endpoint=False)
    rng = np.random.default_rng(7)
    snap = bandpass(rng.standard_normal(n), 750, 3400, order=3) * (
        np.exp(-t / 0.015) + 0.55 * np.exp(-np.abs(t - 0.07) / 0.013)
    )
    sub = np.sin(2 * np.pi * (86 * np.exp(-t / 0.16) + 40) * t) * (1 - np.exp(-t / 0.007)) * np.exp(-t / 0.20)
    return apply_stereo_reverb((0.46 * snap + 0.62 * sub) * 0.54, mix=0.30)


def synth_chime(duration: float = 0.75) -> np.ndarray:
    n = int(SR * duration)
    t = np.linspace(0.0, duration, n, endpoint=False)
    sig = np.zeros(n)
    for idx, f in enumerate([587.33, 739.99, 880.00, 1174.66]):  # D5-F#5-A5-D6 bright anime sparkle!
        shift = int(idx * 0.055 * SR)
        if shift < n:
            tl = t[: n - shift]
            env = (1.0 - np.exp(-tl / 0.005)) * np.exp(-tl / 0.22)
            sig[shift:] += (np.sin(2 * np.pi * f * tl) + 0.18 * np.sin(4 * np.pi * f * tl)) * env * 0.22
    return apply_stereo_reverb(lowpass(sig, 4600), mix=0.40)


def synth_airflow(duration: float = 0.95) -> np.ndarray:
    n = int(SR * duration)
    t = np.linspace(0.0, duration, n, endpoint=False)
    rng = np.random.default_rng(19)
    breeze = bandpass(rng.standard_normal(n), 360, 1900, order=3)
    env = np.sin(np.pi * t / duration) ** 1.3
    return apply_stereo_reverb(breeze * env * 0.28, mix=0.35)


def synth_tick(duration: float = 0.10) -> np.ndarray:
    n = int(SR * duration)
    t = np.linspace(0.0, duration, n, endpoint=False)
    env = (1.0 - np.exp(-t / 0.002)) * np.exp(-t / 0.02)
    return apply_stereo_reverb(np.sin(2 * np.pi * 920 * t) * env * 0.30, mix=0.18)


SYNTH_MAP = {
    "whoosh": synth_whoosh,
    "pop": synth_pop,
    "error": synth_error,
    "crack": synth_crack,
    "chime": synth_chime,
    "airflow": synth_airflow,
    "tick": synth_tick,
}


def write_wav_stereo(stereo: np.ndarray, path: Path) -> None:
    clipped = np.clip(stereo, -0.98, 0.98)
    pcm = (clipped * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.ravel().tobytes())


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthesize upbeat 122 BPM FluidSynth score + Foley & master")
    parser.add_argument("--timeline", required=True, help="Path to timeline.json")
    parser.add_argument("--narration", required=True, help="Path to narration.wav")
    parser.add_argument("--out-dir", required=True, help="Output build directory")
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    timeline = json.loads(Path(args.timeline).read_text(encoding="utf-8"))
    total_dur = float(timeline["duration"])
    n_total = int(SR * total_dur)

    midi_path = out_dir / "score.mid"
    score_wav = out_dir / "score.wav"
    print("[sfx] Composing upbeat 122 BPM anime-adventure score with FluidSynth GM instruments...")
    compose_upbeat_anime_midi(total_dur, midi_path)
    render_midi_fluidsynth(midi_path, score_wav, total_dur)

    sfx_buf = np.zeros((n_total, 2), dtype=np.float64)
    for ev in timeline.get("sfx", []):
        fn = SYNTH_MAP.get(ev["type"], synth_pop)
        dur = float(ev.get("duration", 0.45))
        vol = float(ev.get("volume", 0.45))
        sig = fn(dur) * vol
        start_idx = int(float(ev["time"]) * SR)
        end_idx = min(n_total, start_idx + len(sig))
        if start_idx < n_total and end_idx > start_idx:
            sfx_buf[start_idx:end_idx] += sig[: end_idx - start_idx]

    sfx_wav = out_dir / "sfx.wav"
    write_wav_stereo(sfx_buf, sfx_wav)

    master_wav = out_dir / "master_audio.wav"
    # Duck mellow 92 BPM cozy acoustic groove cleanly underneath warm alto narration (-19dB relative)!
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(args.narration),
            "-i",
            str(score_wav),
            "-i",
            str(sfx_wav),
            "-filter_complex",
            f"[0:a]apad=whole_dur={total_dur}[v];[1:a]volume=0.14[m];[2:a]volume=0.38[s];[v][m][s]amix=inputs=3:duration=first:normalize=0,alimiter=limit=0.95:attack=5:release=60[out]",
            "-map",
            "[out]",
            "-ar",
            str(SR),
            "-ac",
            "2",
            str(master_wav),
        ],
        check=True,
    )
    print(f"[sfx] Mastered mellow 92 BPM cozy acoustic score + {len(timeline.get('sfx', []))} SFX -> {master_wav}")


if __name__ == "__main__":
    main()
