import json
import math
import os
import subprocess
import numpy as np
import wave
from scipy import signal

SR = 48000
REPO = r"C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim"
BUILD_DIR = os.path.join(REPO, "build", "invented-escalator-blender-fluid")
FOLEY_DIR = os.path.join(REPO, "assets", "audio", "foley", "hq_jp")
SFX1_DIR = os.path.join(REPO, "assets", "audio", "foley", "hq_jp_sfx")
SFX2_DIR = os.path.join(REPO, "assets", "audio", "foley", "hq_jp_sfx2")
LAUGH_DIR = os.path.join(REPO, "assets", "audio", "foley", "hq_jp_laughs")
DLG_DIR = os.path.join(REPO, "assets", "audio", "foley", "hq_qwen3_adult")
SCRATCH = r"C:\Users\MainUser\.gemini\antigravity\brain\ffebb5f8-aa22-4e2c-8d27-fbb4f046cd55\scratch"
FFMPEG = r"C:\yt-dlp\ffmpeg.exe"


def load_audio_stereo(path: str) -> np.ndarray:
    cmd = [FFMPEG, "-v", "error", "-i", path, "-ar", str(SR), "-ac", "2", "-f", "f32le", "pipe:1"]
    raw = subprocess.check_output(cmd)
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()


def load_audio_mono(path: str) -> np.ndarray:
    st = load_audio_stereo(path)
    return 0.5 * (st[:, 0] + st[:, 1])


def save_wav_stereo(path: str, audio: np.ndarray):
    clipped = np.clip(audio, -0.999, 0.999)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def butter_filter(x: np.ndarray, btype: str, cutoff, order=2) -> np.ndarray:
    nyq = 0.5 * SR
    wn = [c / nyq for c in cutoff] if isinstance(cutoff, (list, tuple)) else cutoff / nyq
    sos = signal.butter(order, wn, btype=btype, output="sos")
    if x.ndim == 1:
        return signal.sosfilt(sos, x).astype(np.float32)
    out = np.empty_like(x)
    out[:, 0] = signal.sosfilt(sos, x[:, 0])
    out[:, 1] = signal.sosfilt(sos, x[:, 1])
    return out


def peaking_eq_cut(x: np.ndarray, f0: float, q: float, gain_db: float) -> np.ndarray:
    """Biquad peaking EQ (negative gain_db carves space for narrator voice cleanly)."""
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / SR
    alpha = math.sin(w0) / (2.0 * q)
    b0 = 1.0 + alpha * A
    b1 = -2.0 * math.cos(w0)
    b2 = 1.0 - alpha * A
    a0 = 1.0 + alpha / A
    a1 = -2.0 * math.cos(w0)
    a2 = 1.0 - alpha / A
    b = np.array([b0 / a0, b1 / a0, b2 / a0], dtype=np.float64)
    a = np.array([1.0, a1 / a0, a2 / a0], dtype=np.float64)
    if x.ndim == 1:
        return signal.lfilter(b, a, x).astype(np.float32)
    out = np.empty_like(x)
    out[:, 0] = signal.lfilter(b, a, x[:, 0])
    out[:, 1] = signal.lfilter(b, a, x[:, 1])
    return out


def make_tight_room_ir(rt60: float = 0.24, seed: int = 77) -> np.ndarray:
    """Tight, natural, NON-echoey indoor retail space impulse response (grounded & crisp, zero cave echo!)."""
    rng = np.random.default_rng(seed)
    n = int(SR * 0.36)
    t = np.arange(n, dtype=np.float32) / SR
    ir = np.zeros((n, 2), dtype=np.float32)

    # Just a few subtle, fast early reflections (5-22ms) to ground voices in an indoor room without echo
    early_taps = [
        (0.005, 0.22, 0.08),
        (0.010, 0.09, 0.20),
        (0.016, 0.14, 0.11),
        (0.023, 0.08, 0.12),
    ]
    for dt, gl, gr in early_taps:
        idx = int(dt * SR)
        if idx < n:
            ir[idx, 0] += gl
            ir[idx, 1] += gr

    decay = np.exp(-6.9078 * t / rt60)
    onset = np.clip((t - 0.012) / 0.018, 0.0, 1.0)
    tail_l = butter_filter(rng.standard_normal(n).astype(np.float32) * decay * onset, "bandpass", (220.0, 3800.0), order=2)
    tail_r = butter_filter(rng.standard_normal(n).astype(np.float32) * decay * onset, "bandpass", (220.0, 3800.0), order=2)
    ir[:, 0] += tail_l * 0.045
    ir[:, 1] += tail_r * 0.045

    energy = math.sqrt(float(np.sum(ir[:, 0] ** 2)) + 1e-12)
    ir *= (0.70 / energy)
    return ir


def trim_silence(mono: np.ndarray, thr: float = 0.008) -> np.ndarray:
    nz = np.where(np.abs(mono) > thr)[0]
    if len(nz) == 0:
        return mono
    s0 = max(0, nz[0] - int(SR * 0.02))
    s1 = min(len(mono), nz[-1] + int(SR * 0.04))
    return mono[s0:s1]


def place_voice_grounded(mono: np.ndarray, ir: np.ndarray, pan: float, distance: str = "mid") -> np.ndarray:
    """Grounded, natural, NON-echoey stereo voice placement (mostly dry + tiny indoor room air)."""
    mono = trim_silence(mono)
    rms = math.sqrt(float(np.mean(mono ** 2)) + 1e-12)
    mono = mono * (0.10 / rms)

    if distance == "near_rx":
        dry = butter_filter(mono, "bandpass", (180.0, 7600.0), order=2)
        dry_gain, wet_gain = 0.88, 0.16
    elif distance == "mid":
        dry = butter_filter(mono, "bandpass", (210.0, 5600.0), order=2)
        dry_gain, wet_gain = 0.78, 0.22
    elif distance == "far_offscreen":
        # Genuinely far away out-of-frame across the mall concourse, yet clearly audible & intelligible!
        dry = butter_filter(mono, "bandpass", (320.0, 3600.0), order=2)
        dry_gain, wet_gain = 0.54, 0.46
    else:
        # Far background shopper: gentle natural distance roll-off, STILL crisp & non-echoey
        dry = butter_filter(mono, "bandpass", (240.0, 4000.0), order=2)
        dry_gain, wet_gain = 0.68, 0.28

    ang = (pan + 1.0) * 0.25 * math.pi
    gl, gr = math.cos(ang), math.sin(ang)

    wet_l = signal.fftconvolve(dry, ir[:, 0], mode="full")[: len(dry) + int(SR * 0.30)]
    wet_r = signal.fftconvolve(dry, ir[:, 1], mode="full")[: len(dry) + int(SR * 0.30)]

    out = np.zeros((len(wet_l), 2), dtype=np.float32)
    out[: len(dry), 0] += dry * gl * dry_gain
    out[: len(dry), 1] += dry * gr * dry_gain
    out[:, 0] += (wet_l * (0.72 + 0.28 * gl)) * wet_gain
    out[:, 1] += (wet_r * (0.72 + 0.28 * gr)) * wet_gain

    f = min(int(SR * 0.015), len(out) // 4)
    if f > 0:
        out[:f] *= np.linspace(0.0, 1.0, f, dtype=np.float32)[:, None]
        out[-f:] *= np.linspace(1.0, 0.0, f, dtype=np.float32)[:, None]
    return out


def mix_in(dst: np.ndarray, src: np.ndarray, t_sec: float, gain: float = 1.0, t_cutoff: float = None):
    if t_cutoff is not None:
        if t_sec >= t_cutoff - 0.12:
            return
        max_len = int(round((t_cutoff - t_sec) * SR))
        if max_len < len(src):
            src = src[:max_len].copy()
            fo = min(int(SR * 0.14), len(src) // 2)
            if fo > 0:
                src[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
    idx = int(round(t_sec * SR))
    if idx >= len(dst) or idx + len(src) <= 0:
        return
    s0 = max(0, -idx)
    d0 = max(0, idx)
    n = min(len(src) - s0, len(dst) - d0)
    if n > 0:
        dst[d0 : d0 + n] += src[s0 : s0 + n] * gain


def slice_norm(wav: np.ndarray, t0: float, t1: float, peak_target: float = 0.85, fi_s: float = 0.01, fo_s: float = 0.06) -> np.ndarray:
    seg = wav[int(t0 * SR) : int(t1 * SR)].copy()
    pk = float(np.max(np.abs(seg))) + 1e-9
    seg *= (peak_target / pk)
    fi = min(int(SR * fi_s), len(seg) // 4)
    fo = min(int(SR * fo_s), len(seg) // 2)
    if fi > 0:
        seg[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    if fo > 0:
        seg[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
    return seg


def extract_clean_hits(wav_stereo: np.ndarray, t0: float, t1: float, pre_s=0.015, post_s=0.17, thr=0.16, min_gap=0.30, max_hits=16):
    s0 = int(t0 * SR)
    s1 = min(len(wav_stereo), int(t1 * SR))
    seg = wav_stereo[s0:s1]
    mono = 0.5 * (seg[:, 0] + seg[:, 1])
    pk = float(np.max(np.abs(mono))) + 1e-9
    win = int(SR * 0.012)
    env = np.convolve(np.abs(mono), np.ones(win, dtype=np.float32) / win, mode="same")
    hits = []
    i = int(SR * 0.05)
    while i < len(env) - int(SR * post_s) and len(hits) < max_hits:
        if env[i] > pk * thr:
            j = i + int(np.argmax(env[i : i + int(SR * 0.08)]))
            a = max(0, s0 + j - int(SR * pre_s))
            b = min(len(wav_stereo), s0 + j + int(SR * post_s))
            clip = wav_stereo[a:b].copy()
            cpk = float(np.max(np.abs(clip))) + 1e-9
            clip *= (0.72 / cpk)
            fi = min(int(SR * 0.004), len(clip) // 4)
            fo = min(int(SR * 0.025), len(clip) // 2)
            clip[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
            clip[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
            hits.append(clip)
            i = j + int(SR * min_gap)
        else:
            i += int(SR * 0.008)
    return hits


def loop_crossfade(src: np.ndarray, target_len: int, fade_s: float = 2.0) -> np.ndarray:
    trim = int(SR * 0.4)
    core = src[trim:-trim] if len(src) > 3 * trim else src
    fade = min(int(SR * fade_s), len(core) // 4)
    step = len(core) - fade
    out = np.zeros((target_len, 2), dtype=np.float32)
    pos = 0
    first = True
    while pos < target_len:
        chunk = core.copy()
        if not first:
            chunk[:fade] *= np.sin(np.linspace(0.0, 0.5 * math.pi, fade, dtype=np.float32))[:, None]
        if pos + len(chunk) < target_len:
            chunk[-fade:] *= np.cos(np.linspace(0.0, 0.5 * math.pi, fade, dtype=np.float32))[:, None]
        n = min(len(chunk), target_len - pos)
        out[pos : pos + n] += chunk[:n]
        pos += step
        first = False
    return out


def smooth_curve(n: int, knots: list) -> np.ndarray:
    curve = np.full(n, knots[0][1], dtype=np.float32)
    for (t0, v0), (t1, v1) in zip(knots[:-1], knots[1:]):
        i0 = max(0, min(n, int(t0 * SR)))
        i1 = max(0, min(n, int(t1 * SR)))
        if i1 > i0:
            u = np.linspace(0.0, 1.0, i1 - i0, dtype=np.float32)
            curve[i0:i1] = v0 + (v1 - v0) * (0.5 - 0.5 * np.cos(math.pi * u))
    if knots:
        curve[max(0, min(n, int(knots[-1][0] * SR))):] = knots[-1][1]
    return curve


def find_phrase(tl: dict, phrase: str, fallback: float, search_from: float = 0.0) -> float:
    toks = [t.strip(".,!?;:\"'").lower() for t in phrase.split() if t.strip()]
    words = tl.get("words", [])
    for i in range(len(words) - len(toks) + 1):
        if words[i]["start"] < search_from:
            continue
        if all(words[i + k]["text"].strip(".,!?;:\"'").lower() == tok for k, tok in enumerate(toks)):
            return float(words[i]["start"])
    return fallback


def main():
    tl = json.load(open(os.path.join(BUILD_DIR, "timeline.json"), encoding="utf-8"))
    dur = float(tl["duration"])
    n_total = int(round(dur * SR))

    # ---------------- NARRATION (CRYSTAL CLEAR, DOMINANT) ----------------
    nar_raw = load_audio_stereo(os.path.join(BUILD_DIR, "narration.wav"))
    nar = np.zeros((n_total, 2), dtype=np.float32)
    nar[: min(n_total, len(nar_raw))] = nar_raw[: min(n_total, len(nar_raw))]
    nar_active = np.abs(nar[:, 0]) > 0.012
    nar_rms = math.sqrt(float(np.mean(nar[nar_active] ** 2)) + 1e-12)
    nar_gain = min(0.165 / nar_rms, 0.86 / (float(np.max(np.abs(nar))) + 1e-9))
    nar *= nar_gain

    # Load & merge exact 3D baked timestamps from BOTH v34 workers (`foley_cues_f1.json` + `foley_cues_f1516.json`) -> 0ms A/V sync!
    fc = {}
    for cname in ("foley_cues.json", "foley_cues_f1.json", "foley_cues_f1516.json"):
        cp = os.path.join(BUILD_DIR, cname)
        if os.path.exists(cp):
            d = json.load(open(cp, encoding="utf-8"))
            for k, v in d.items():
                if k == "events" and isinstance(v, dict):
                    fc.setdefault("events", {}).update(v)
                elif v:
                    fc[k] = v
    ev = fc.get("events", {})

    bmap = {b["id"]: float(b["start"]) for b in tl["beats"]}
    t_b2 = float(ev.get("t_b2", bmap["rigid_chain"]))
    t_b3 = bmap["landing_trip"]
    t_b4 = float(ev.get("t_b4", bmap["dual_track_intro"]))
    t_b7a = float(ev.get("t_b7a", bmap["comb_hazard"]))
    t_b8 = float(ev.get("t_b8", bmap["finale"]))
    t_b7b = float(ev.get("t_b7b", find_phrase(tl, "by 1921", 99.04, search_from=t_b7a + 4.0)))

    t_b1_wipe = float(ev.get("b1_wipeout_t", find_phrase(tl, "feet fly out", 18.2, search_from=12.0) - 0.10))
    t_b1_belt_hit = float(ev.get("b1_belt_hit_t", t_b1_wipe + 0.60))
    t_b1_lobby_hit = float(ev.get("b1_apron_exit_t", t_b1_belt_hit + 2.40))

    t_b3_dump = find_phrase(tl, "dump you", 39.5, search_from=t_b3)
    t_b3_trip = float(ev.get("t_b3_trip_start", max(t_b3 + 2.5, min(t_b4 - 5.20, t_b3_dump - 0.12))))
    t_b3_step_off = float(ev.get("t_b3_step_off", t_b3_trip - 0.42))
    t_b3_impact = float(ev.get("t_b3_impact", t_b3_trip + 0.98))

    t_right_up = find_phrase(tl, "right up until", 93.47, search_from=t_b7a + 2.5)
    t_toe_pinch = float(ev.get("t_toe_pinch", max(t_b7a + 4.0, min(t_b7b - 5.30, t_right_up - 0.82))))
    t_toe_pop = float(ev.get("t_toe_pop", t_toe_pinch + 2.02))
    t_hop_start = t_toe_pop + 0.28
    t_b7a_sit = float(ev.get("t_b7a_sit", t_hop_start + 1.70))
    t_slide_under = find_phrase(tl, "slide under your sole", 111.8, search_from=t_b7b + 4.0)

    print(f"Cues (synced={bool(ev)}): B1_hit={t_b1_belt_hit:.2f}/{t_b1_lobby_hit:.2f} | B3_trip={t_b3_trip:.2f} hit={t_b3_impact:.2f} | B7A_pinch={t_toe_pinch:.2f} pop={t_toe_pop:.2f} sit={t_b7a_sit:.2f} B7B={t_b7b:.2f}")

    # Tight, non-echoey indoor room IR (RT60 = 0.24s!)
    room_ir = make_tight_room_ir(rt60=0.24, seed=77)

    # ---------------- 1. SHOT-MATCHED REAL ESCALATOR BED (INSTANT NATURAL PERSPECTIVE CHANGE ON EVERY HARD CUT!) ----------------
    # Each scene gets its true acoustic perspective (wide lobby vs close rigid stairs vs open mechanical cutaway vs 2F top landing)
    # with clean 30ms cut transitions RIGHT on hard cuts (t_b2, t_b4, t_b7a, t_b7b) and ZERO word-by-word pumping!
    esc_raw = load_audio_stereo(os.path.join(FOLEY_DIR, "real_escalator.wav"))
    esc_base = butter_filter(esc_raw, "highpass", 68.0, order=2)
    esc_rms = math.sqrt(float(np.mean(esc_base ** 2)) + 1e-12)
    esc_base *= (0.011 / esc_rms)
    esc_full = loop_crossfade(esc_base, n_total, fade_s=2.2)

    # Pre-filtered acoustic perspective layers for true camera-distance realism
    esc_warm_far = butter_filter(esc_full, "lowpass", 2300.0, order=2)   # Wide 1F lobby / rubber belt / Beat 8 dance
    esc_mid_2f   = butter_filter(esc_full, "lowpass", 4400.0, order=2)   # Tight 2F escalator ride / top landing
    esc_close_mc = butter_filter(esc_full, "lowpass", 6800.0, order=2)   # Open side-panel internal mechanical cutaway!

    t_peel0 = float(ev.get("t_peel0", 49.22))
    esc_bed = np.zeros((n_total, 2), dtype=np.float32)

    def _fill_esc_seg(src_arr: np.ndarray, t0: float, t1: float, gain0: float, gain1: float = None, xfade_s: float = 0.030):
        if gain1 is None:
            gain1 = gain0
        i0 = max(0, min(n_total, int(round(t0 * SR))))
        i1 = max(0, min(n_total, int(round(t1 * SR))))
        if i1 <= i0:
            return
        seg = src_arr[i0:i1].copy()
        env = np.linspace(gain0, gain1, i1 - i0, dtype=np.float32)
        xf = min(int(round(xfade_s * SR)), (i1 - i0) // 4)
        if xf > 0:
            if i0 > 0:
                env[:xf] *= np.linspace(0.0, 1.0, xf, dtype=np.float32)
            if i1 < n_total:
                env[-xf:] *= np.linspace(1.0, 0.0, xf, dtype=np.float32)
        esc_bed[i0:i1] += seg * env[:, None]

    # Beat 1 (0 -> t_b2): 1F rubber belt & lobby (warm distant belt hum)
    _fill_esc_seg(esc_warm_far, 0.0,    t_b2,    0.42, 0.50, xfade_s=0.030)
    # Beats 2-3 (t_b2 -> t_b4): HARD CUT to tight behind-legs rigid steel stairs (crisp closer stair hum -> softer when fallen on 2F)
    _fill_esc_seg(esc_mid_2f,   t_b2,   t_b3_impact, 0.92, 0.96, xfade_s=0.030)
    _fill_esc_seg(esc_mid_2f,   t_b3_impact, t_b4,   0.92, 0.56, xfade_s=0.18)
    # Beat 4 (t_b4 -> t_peel0): HARD CUT to wide 21mm side reveal (pulled-back spacious 1F atrium)
    _fill_esc_seg(esc_warm_far, t_b4,   t_peel0, 0.48, 0.58, xfade_s=0.030)
    # Beats 5A-6C (t_peel0 -> t_b7a): Glass side panel peels open -> UP-CLOSE mechanical motor/chain/rails perspective!
    _fill_esc_seg(esc_close_mc, t_peel0, t_b7a,  1.22, 1.15, xfade_s=0.35)
    # Beat 7A (t_b7a -> t_b7b): HARD CUT to 2F top-of-escalator barefoot shot (mid 2F landing perspective)
    _fill_esc_seg(esc_mid_2f,   t_b7a,  t_b7b,   0.78, 0.58, xfade_s=0.030)
    # Beat 7B (t_b7b -> t_b8): HARD CUT to static straight-on comb-plate close-up -> eases smoothly as she steps onto 2F tile
    _fill_esc_seg(esc_mid_2f,   t_b7b,  t_b8 - 1.0, 0.90, 0.72, xfade_s=0.030)
    # Beat 8 (t_b8-1 -> end): Lively 2F atrium dance finale (soft distant mall escalator hum)
    _fill_esc_seg(esc_warm_far, t_b8 - 1.0, dur, 0.42, 0.34, xfade_s=0.40)

    # ---------------- 2. NATURAL 2-PERSON BACK-AND-FORTH FEMALE DIALOGUES ----------------
    # Tight, grounded, non-echoey friend pairs (Speaker A -> snappy reply from Speaker B!)
    # Very quiet under narration so zero distraction, clearly natural in background!
    crowd_bed = np.zeros((n_total, 2), dtype=np.float32)
    rng = np.random.default_rng(2027)

    # 100% Japanese female friends (natural mix of early-20s + mid/late-20s + early-30s; zero English background chatter)
    pair_ids = ["d02", "d01", "d05", "d03", "d04"]
    pair_cache = {}
    for pid in pair_ids:
        a = load_audio_mono(os.path.join(DLG_DIR, f"{pid}_a.wav"))
        b = load_audio_mono(os.path.join(DLG_DIR, f"{pid}_b.wav"))
        pair_cache[pid] = (a, b)

    # Strict hard-cut scene boundaries so NO background voice or room tail EVER bleeds across a camera cut!
    hard_cut_times = [t_b2, t_b4, t_b7a, t_b7b, dur]

    def _next_hard_cut(t_now: float) -> float:
        for hc in hard_cut_times:
            if hc > t_now + 0.05:
                return hc
        return dur

    t = 1.0
    p_idx = 0
    side = -1
    while t < dur - 3.0:
        # Step completely aside during major fall/laugh reaction payoffs
        if (18.2 <= t <= 24.8) or (39.0 <= t <= 45.9) or (92.0 <= t <= 99.1):
            t += 1.2
            continue
        t_cut = _next_hard_cut(t)
        # Never start a brand-new conversation < 1.8s before a hard camera cut
        if t_cut - t < 1.8:
            t = t_cut + 0.35
            continue
        pid = pair_ids[p_idx % len(pair_ids)]
        p_idx += 1
        ma, mb = pair_cache[pid]
        side = -side
        pan_a = float(side * rng.uniform(0.42, 0.80))
        pan_b = float(np.clip(pan_a - side * 0.16, -0.88, 0.88))  # Friend right next to Speaker A!

        dist = "far" if (t_b4 <= t < t_b7a) else "mid"
        sp_a = place_voice_grounded(ma, room_ir, pan=pan_a, distance=dist)
        sp_b = place_voice_grounded(mb, room_ir, pan=pan_b, distance=dist)

        # Shot-matched crowd presence: quieter in close mechanical cutaway (Beats 4-6C), fuller in busy 1F lobby & 2F atrium!
        g = 0.042 if (t_b4 <= t < t_b7a) else (0.078 if (t_b2 <= t < t_b4) else 0.105)
        mix_in(crowd_bed, sp_a, t, gain=g, t_cutoff=t_cut - 0.02)
        t_reply = t + (len(trim_silence(ma)) / SR) - 0.08
        if t_reply < t_cut - 0.65:
            mix_in(crowd_bed, sp_b, t_reply, gain=g * 0.96, t_cutoff=t_cut - 0.02)

        total_pair_dur = (len(trim_silence(ma)) + len(trim_silence(mb))) / SR
        t += total_pair_dur + float(rng.uniform(2.4, 4.2))

    # Clean 25ms cross-cut mute envelope right at every hard cut on crowd_bed so ZERO reverb tail leaks across camera cuts!
    for hc in (t_b2, t_b4, t_b7a, t_b7b):
        ic = int(round(hc * SR))
        fade_n = int(round(0.025 * SR))
        if fade_n < ic < n_total - fade_n:
            crowd_bed[ic - fade_n : ic] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)[:, None]
            crowd_bed[ic : ic + fade_n] *= np.linspace(0.0, 1.0, fade_n, dtype=np.float32)[:, None]

    # Carve subtle -4.5 dB vocal-presence pocket (1.2-3.0 kHz) on casual chatter so narrator NEVER fights it!
    crowd_bed = peaking_eq_cut(crowd_bed, f0=1950.0, q=1.1, gain_db=-4.5)

    # ---------------- 3. REAL PUNCHY FALLS, SLIDES, TOE CRUNCH & STEPS ----------------
    foley_bus = np.zeros((n_total, 2), dtype=np.float32)

    heels_raw = load_audio_stereo(os.path.join(FOLEY_DIR, "real_heels.wav"))
    heel_hits = extract_clean_hits(butter_filter(heels_raw, "highpass", 160.0), 1.0, 32.0, thr=0.16, max_hits=16)

    bare_raw = load_audio_stereo(os.path.join(FOLEY_DIR, "real_bare_steps.wav"))
    bare_hits = extract_clean_hits(butter_filter(bare_raw, "bandpass", (85.0, 5200.0)), 7.0, 22.0, thr=0.045, max_hits=10)

    # REAL HEAVY FALL SLAMS — tightly sliced RIGHT on the dry physical body thud transient (ZERO leading air whoosh!)
    fall2_raw = load_audio_stereo(os.path.join(SFX1_DIR, "heavy_fall_2.wav"))
    fall_hard_slam = slice_norm(butter_filter(fall2_raw, "highpass", 35.0), 2.06, 3.05, peak_target=0.92, fi_s=0.006, fo_s=0.10)
    fall_drop_thud = slice_norm(butter_filter(fall2_raw, "highpass", 38.0), 4.04, 4.95, peak_target=0.88, fi_s=0.006, fo_s=0.10)

    # REAL VISCERAL TOE CRUNCH + ICONIC VINE BOOM (auditioned by ear!)
    crunch_raw = load_audio_stereo(os.path.join(SFX2_DIR, "knuckle_crunch.wav"))
    toe_crunch = slice_norm(butter_filter(crunch_raw, "bandpass", (90.0, 7500.0)), 0.20, 1.05, peak_target=0.95, fi_s=0.004, fo_s=0.05)

    vine_raw = load_audio_stereo(os.path.join(SFX2_DIR, "vine_boom.wav"))
    # Trim cleanly from the attack onset (~0.02s -> 2.10s)
    vine_mono = 0.5 * (vine_raw[:, 0] + vine_raw[:, 1])
    vnz = np.where(np.abs(vine_mono) > 0.03)[0]
    v0 = max(0, (vnz[0] if len(vnz) > 0 else 0) - int(SR * 0.012))
    v1 = min(len(vine_raw), v0 + int(SR * 2.15))
    vine_boom = vine_raw[v0:v1].copy()
    vpk = float(np.max(np.abs(vine_boom))) + 1e-9
    vine_boom *= (0.90 / vpk)
    fo_v = min(int(SR * 0.25), len(vine_boom) // 2)
    vine_boom[-fo_v:] *= np.linspace(1.0, 0.0, fo_v, dtype=np.float32)[:, None]

    snap_raw = load_audio_stereo(os.path.join(FOLEY_DIR, "real_metal_snap.wav"))
    snap_hits = extract_clean_hits(butter_filter(snap_raw, "highpass", 120.0), 0.1, 4.5, thr=0.08, max_hits=6)

    # REAL DRY SINGLE HAND CLAPS (measured dry peaks from real_single_clap.wav -> peak strictly at +12ms!)
    # Rolled off at 4.8kHz so Silver Wolf's seated bench claps sit naturally ~2.5m behind Hu Tao without fighting narration
    clap_raw = load_audio_stereo(os.path.join(SFX2_DIR, "real_single_clap.wav"))
    clap_bp = butter_filter(clap_raw, "bandpass", (320.0, 4800.0))
    dry_clap_peaks = [0.067, 16.068, 20.069, 32.089, 36.074]
    clap_hits = []
    for cp in dry_clap_peaks:
        c0 = max(0, int(round((cp - 0.012) * SR)))
        c1 = min(len(clap_bp), int(round((cp + 0.160) * SR)))
        seg = clap_bp[c0:c1].copy()
        pk = float(np.max(np.abs(seg))) + 1e-9
        seg *= (0.85 / pk)
        fi_c = min(int(SR * 0.002), len(seg) // 4)
        fo_c = min(int(SR * 0.040), len(seg) // 2)
        if fi_c > 1:
            seg[:fi_c] *= np.linspace(0.0, 1.0, fi_c, dtype=np.float32)[:, None]
        if fo_c > 1:
            seg[-fo_c:] *= np.linspace(1.0, 0.0, fo_c, dtype=np.float32)[:, None]
        clap_hits.append(seg)

    def add_foley_tight(clip: np.ndarray, t_sec: float, gain: float, pan: float = 0.0, wet: float = 0.12):
        ang = (pan + 1.0) * 0.25 * math.pi
        st = np.zeros_like(clip)
        st[:, 0] = clip[:, 0] * math.cos(ang) * 1.30
        st[:, 1] = clip[:, 1] * math.sin(ang) * 1.30
        if wet > 0.01:
            mono = 0.5 * (clip[:, 0] + clip[:, 1])
            wl = signal.fftconvolve(mono, room_ir[:, 0], mode="full")[: len(mono) + int(SR * 0.22)]
            wr = signal.fftconvolve(mono, room_ir[:, 1], mode="full")[: len(mono) + int(SR * 0.22)]
            out = np.zeros((len(wl), 2), dtype=np.float32)
            out[: len(st)] += st
            out[:, 0] += wl * wet
            out[:, 1] += wr * wet
            mix_in(foley_bus, out, t_sec, gain=gain)
        else:
            mix_in(foley_bus, st, t_sec, gain=gain)

    # 3A. Hu Tao's high-heel footsteps — PIXEL-VERIFIED against odd rendered frames (stepped 12fps on-2s)!
    # f11(0.417), f25(1.000), f35(1.417), f47(1.917) on tile/metal -> f55(2.250), f67(2.750), f75(3.083) onto rubber ramp
    b1_steps_verified = [
        (0.417, 0.28, -0.10),
        (1.000, 0.28, -0.06),
        (1.430, 0.28, -0.04),
        (1.917, 0.29,  0.00),
        (2.250, 0.22,  0.02),
        (2.750, 0.20,  0.04),
        (3.083, 0.14,  0.02),
    ]
    print(f"Using {len(b1_steps_verified)} pixel-verified Beat 1 walk steps")
    for k, (ts, g_st, p_st) in enumerate(b1_steps_verified):
        add_foley_tight(heel_hits[k % len(heel_hits)], float(ts) - 0.010, gain=g_st, pan=p_st, wet=0.08)

    # Beat 1 skid & wipeout — PIXEL-VERIFIED odd frames:
    # f415(17.250s) brace heel, f435(18.083s) left slip, f439(18.250s) right slip ->
    # f447(18.583s) belt thud (peak +189ms) -> f491(20.417s) marble lobby slam (peak +301ms)!
    t_b1_belt_visual = 18.583
    t_b1_lobby_visual = 20.417
    add_foley_tight(heel_hits[5], 17.250 - 0.010, gain=0.25, pan=+0.04, wet=0.08)
    add_foley_tight(heel_hits[7], 18.083 - 0.010, gain=0.30, pan=-0.04, wet=0.08)
    add_foley_tight(heel_hits[3], 18.250 - 0.010, gain=0.28, pan=+0.02, wet=0.08)
    add_foley_tight(fall_drop_thud, t_b1_belt_visual - 0.189, gain=0.86, pan=0.0, wet=0.12)
    add_foley_tight(fall_hard_slam, t_b1_lobby_visual - 0.301, gain=0.92, pan=-0.08, wet=0.14)

    # Beat 1 Lobby Silver Wolf sarcastic hand clapping — PIXEL-VERIFIED every single palm strike in b1_sw_full_clap.jpg!
    # f499, 505, 511, 517, 525, 531, 537, 543, 549, 557, 563, 569, 577, 583, 589 (cut at t_b2 = 24.70s!)
    sw_claps_verified = [20.750, 21.000, 21.250, 21.500, 21.833, 22.083, 22.333, 22.583, 22.833, 23.167, 23.417, 23.667, 24.000, 24.250, 24.500]
    print(f"Using {len(sw_claps_verified)} pixel-verified Silver Wolf hand claps in Beat 1 lobby")
    for ck, ts_c in enumerate(sw_claps_verified):
        if ts_c < t_b2 - 0.12:
            g_clap = 0.165 * (0.88 + 0.18 * ((ck * 3) % 4) / 3.0)
            add_foley_tight(clap_hits[ck % len(clap_hits)], ts_c - 0.012, gain=g_clap, pan=-0.04, wet=0.14)

    # Beat 3 rigid-step trip -> stumble -> HEAVY DRY 2F FLOOR FACEPLANT SLAM — PIXEL-VERIFIED odd frames!
    # f939(39.083s) comb step -> f945(39.333s) heel snag + metal snap -> f955(39.750s) stumble foot -> f965(40.167s) slam!
    t_b3_slam_visual = 40.167
    add_foley_tight(heel_hits[2], 39.083 - 0.010, gain=0.28, pan=+0.02, wet=0.08)
    add_foley_tight(heel_hits[4], 39.333 - 0.010, gain=0.30, pan=+0.06, wet=0.08)
    if snap_hits:
        add_foley_tight(snap_hits[0], 39.333 - 0.010, gain=0.36, pan=+0.06, wet=0.08)
    add_foley_tight(heel_hits[6], 39.750 - 0.010, gain=0.28, pan=+0.04, wet=0.08)
    add_foley_tight(fall_hard_slam, t_b3_slam_visual - 0.301, gain=0.96, pan=+0.04, wet=0.14)

    # Beat 7A BAREFOOT TOE CAUGHT -> VISCERAL KNUCKLE CRUNCH + VINE BOOM -> ALL 4 PIXEL-VERIFIED BARE HOPS -> SIT-DROP!
    # f2227(92.750s) toe snap -> f2279(94.917), f2289(95.333), f2299(95.750), f2307(96.083) hops -> f2311(96.250) brush -> f2320(96.625) sit!
    t_toe_visual = 92.750
    add_foley_tight(toe_crunch, t_toe_visual - 0.335, gain=0.92, pan=0.0, wet=0.08)
    mix_in(foley_bus, vine_boom, t_toe_visual - 0.044, gain=0.72)

    if bare_hits:
        b7a_hops = [(94.917, 0.48), (95.333, 0.48), (95.750, 0.48), (96.083, 0.48), (96.250, 0.24)]
        print(f"Using {len(b7a_hops)} pixel-verified Beat 7A bare hops")
        for k, (ts, g_bh) in enumerate(b7a_hops):
            add_foley_tight(bare_hits[k % len(bare_hits)], float(ts) - 0.010, gain=g_bh, pan=-0.05 + 0.04 * min(k, 4), wet=0.08)
    add_foley_tight(fall_drop_thud, 96.625 - 0.189, gain=0.80, pan=0.0, wet=0.12)

    # Beat 7B comb-plate exit walk — PIXEL-VERIFIED odd frames (f2737, 2741, 2745, 2751, 2755; STILL after 114.75s!)
    b7b_steps_verified = [(114.000, 0.26, -0.03), (114.167, 0.26, +0.03), (114.333, 0.26, -0.03), (114.583, 0.25, +0.03), (114.750, 0.22, -0.02)]
    print(f"Using {len(b7b_steps_verified)} pixel-verified Beat 7B exit steps")
    for k, (ts, g_7b, p_7b) in enumerate(b7b_steps_verified):
        if float(ts) < t_b8 - 0.1:
            add_foley_tight(heel_hits[(k + 7) % len(heel_hits)], float(ts) - 0.010, gain=g_7b, pan=p_7b, wet=0.08)

    # Beat 8 Macarena dance — PIXEL-VERIFIED odd frames ONLY where heels actually lift & plant (ZERO phantom clicks while planted!)
    # f2799(116.583) left step-in, f2833(118.000) right heel settle, f3003(125.083) & f3007(125.250) squat-twist heel plants
    b8_steps_verified = [(116.583, 0.22, -0.04), (118.000, 0.20, +0.04), (125.083, 0.20, -0.04), (125.250, 0.20, +0.04)]
    print(f"Using {len(b8_steps_verified)} pixel-verified Beat 8 dance steps")
    for dk, (ts, g_8, p_8) in enumerate(b8_steps_verified):
        add_foley_tight(heel_hits[(dk + 3) % len(heel_hits)], float(ts) - 0.010, gain=g_8, pan=p_8, wet=0.10)

    # ZERO random/fake unsynced background heel clicks! Every single footstep in foley_bus matches an exact rendered visual foot touchdown!

    # ---------------- 4. REAL FEMALE LAUGHING & NATURAL DIALOGUE REACTIONS ----------------
    rx_bus = np.zeros((n_total, 2), dtype=np.float32)

    # Load REAL natural adult & early-20s women laughing (auditioned by ear, 100% genuine varied female voices!)
    adult_laugh_raw = load_audio_mono(os.path.join(LAUGH_DIR, "adult_women_laugh.wav"))
    laugh_crowd_raw = load_audio_mono(os.path.join(LAUGH_DIR, "crowd_girls_laugh_4.wav"))

    def make_laugh_clip(mono_src: np.ndarray, s0: float, s1: float, pan: float, dist: str = "mid") -> np.ndarray:
        seg = mono_src[int(s0 * SR) : int(s1 * SR)].copy()
        return place_voice_grounded(seg, room_ir, pan=pan, distance=dist)

    # Load clean trimmed "OH SHIT!" (1.12s -> 2.80s, ZERO "a rat"!) for distant off-screen mall reaction
    ohshit_raw = load_audio_mono(os.path.join(SFX2_DIR, "real_ohshit_1.wav"))
    ohshit_only = ohshit_raw[int(1.12 * SR) : int(2.80 * SR)].copy()
    fo_os = int(SR * 0.06)
    ohshit_only[-fo_os:] *= np.linspace(1.0, 0.0, fo_os, dtype=np.float32)
    # Build a slightly longer distant-concourse IR ONLY for far-off-screen shouts across the mall
    far_ir = make_tight_room_ir(rt60=0.48, seed=99)

    # --- Beat 1 Lobby Wipeout (20.42s slam -> 24.70s cut): EXACT ON-SCREEN MATCH! ---
    # Belle (screen-right, pan=+0.52) is visibly doing mock_laugh; Burnice (2F balcony, pan=-0.18) is doing laugh_joy.
    mix_in(rx_bus, make_laugh_clip(adult_laugh_raw, 1.5, 4.4, pan=+0.52, dist="mid"),
           t_b1_lobby_visual + 0.14, gain=0.27, t_cutoff=t_b2 - 0.12)
    mix_in(rx_bus, place_voice_grounded(load_audio_mono(os.path.join(DLG_DIR, "rx_b1_b.wav")), room_ir, pan=-0.18, distance="mid"),
           t_b1_lobby_visual + 0.72, gain=0.23, t_cutoff=t_b2 - 0.12)

    # --- Beat 3 2F Faceplant (40.16s slam -> 46.00s cut): EXACT ON-SCREEN MATCH! ---
    # 1) Far away out-of-frame across the mall (pan=+0.74): "OH SHIT!" (cleanly trimmed, ZERO "a rat"!)
    # 2) Furina (screen center-left, pan=-0.22) enters mock_laugh -> bursts out laughing!
    # 3) March 7th (screen right, pan=+0.36) leans in worried looking straight at Hu Tao with lip-sync -> "うわあ、思いっきり転んだね…大丈夫かな？"
    shout_bus = np.zeros((n_total, 2), dtype=np.float32)
    mix_in(shout_bus, place_voice_grounded(ohshit_only, far_ir, pan=+0.74, distance="far_offscreen"),
           t_b3_slam_visual + 0.12, gain=0.66, t_cutoff=t_b4 - 0.15)
    mix_in(rx_bus, make_laugh_clip(laugh_crowd_raw, 1.8, 5.2, pan=-0.22, dist="mid"),
           t_b3_slam_visual + 0.66, gain=0.27, t_cutoff=t_b4 - 0.15)
    mix_in(rx_bus, place_voice_grounded(load_audio_mono(os.path.join(DLG_DIR, "rx_b3_b.wav")), room_ir, pan=+0.36, distance="mid"),
           t_b3_slam_visual + 1.00, gain=0.24, t_cutoff=t_b4 - 0.15)

    # --- Beat 7A Barefoot Toe-Pain Sit (96.65s -> 99.00s cut): EXACT ON-SCREEN MATCH! ---
    # BOTH Burnice (far left, pan=-0.52) and Amber (center-left, pan=-0.22) stand on the LEFT side looking down at Hu Tao!
    mix_in(rx_bus, make_laugh_clip(adult_laugh_raw, 10.5, 13.5, pan=-0.52, dist="near_rx"),
           t_b7a_sit + 0.08, gain=0.30, t_cutoff=t_b7b - 0.12)
    mix_in(rx_bus, place_voice_grounded(load_audio_mono(os.path.join(DLG_DIR, "rx_b7_a.wav")), room_ir, pan=-0.46, distance="mid"),
           t_b7a_sit + 0.22, gain=0.26, t_cutoff=t_b7b - 0.12)
    mix_in(rx_bus, make_laugh_clip(laugh_crowd_raw, 3.0, 5.8, pan=-0.22, dist="mid"),
           t_b7a_sit + 0.55, gain=0.22, t_cutoff=t_b7b - 0.12)

    # ---------------- 5. SILKY VOICE-ACTIVITY DUCKING (ZERO DISTRACTION UNDER NARRATION!) ----------------
    nar_mono = 0.5 * (np.abs(nar[:, 0]) + np.abs(nar[:, 1]))
    win_rms = int(SR * 0.08)
    nar_env = np.sqrt(np.maximum(0.0, signal.fftconvolve(nar_mono ** 2, np.ones(win_rms, dtype=np.float32) / win_rms, mode="same")) + 1e-12)
    speech = np.clip((nar_env - 0.008) / 0.028, 0.0, 1.0)
    k_sm = int(SR * 0.28)
    hann = np.hanning(k_sm).astype(np.float32)
    hann /= np.sum(hann)
    speech_sm = np.clip(signal.fftconvolve(speech, hann, mode="same") * 1.18, 0.0, 1.0)

    # ZERO word-by-word ducking on `esc_bed`! Continuous escalator room tone stays rock-steady (eliminates ALL pumping "whoosh"!)
    duck_crowd = 1.0 - 0.74 * speech_sm
    duck_rx = 1.0 - 0.48 * speech_sm
    duck_shout = 1.0 - 0.18 * speech_sm
    duck_foley = 1.0 - 0.10 * speech_sm

    bg_mix = (
        esc_bed * 0.62
        + crowd_bed * duck_crowd[:, None]
        + rx_bus * duck_rx[:, None]
        + shout_bus * duck_shout[:, None]
        + foley_bus * duck_foley[:, None]
    )

    def dbfs(arr):
        return 20.0 * math.log10(math.sqrt(float(np.mean(arr ** 2)) + 1e-12))

    bg_rms_speech = math.sqrt(float(np.mean(bg_mix[nar_active] ** 2)) + 1e-12)
    bg_rms_pause = math.sqrt(float(np.mean(bg_mix[~nar_active] ** 2)) + 1e-12)
    print(f"Narration active RMS: {20*math.log10(nar_rms*nar_gain):.1f} dBFS")
    print(f"Per-bus RMS: esc={dbfs(esc_bed*0.62):.1f}dB | crowd={dbfs(crowd_bed*duck_crowd[:,None]):.1f}dB | rx_laughs={dbfs(rx_bus*duck_rx[:,None]):.1f}dB | foley={dbfs(foley_bus*duck_foley[:,None]):.1f}dB")
    print(f"Background vs narration: under_speech={20*math.log10(bg_rms_speech):.1f}dBFS ({20*math.log10((nar_rms*nar_gain)/bg_rms_speech):.1f}dB below narration!) | pauses={20*math.log10(bg_rms_pause):.1f}dBFS")

    master = nar + bg_mix
    if float(np.max(np.abs(master))) > 0.94:
        master = np.tanh(master / 0.96) * 0.95
    print(f"Master final peak: {20*math.log10(float(np.max(np.abs(master)))+1e-12):.2f} dBFS")

    out_wav = os.path.join(BUILD_DIR, "master_audio.wav")
    save_wav_stereo(out_wav, master)

    for name, s0, s1 in [
        ("v34_b1.mp3", 0.0, 24.7),
        ("v34_b3.mp3", 36.5, 45.8),
        ("v34_b4_no_whoosh.mp3", 45.5, 65.0),
        ("v34_b7a.mp3", 89.5, 102.5),
        ("v34_b8.mp3", 112.5, dur),
    ]:
        mp3_out = os.path.join(SCRATCH, name)
        subprocess.check_call([
            FFMPEG, "-y", "-v", "error", "-ss", f"{s0:.3f}", "-to", f"{s1:.3f}",
            "-i", out_wav, "-c:a", "libmp3lame", "-b:a", "192k", mp3_out
        ])
        print("SAVED:", mp3_out)


if __name__ == "__main__":
    main()
