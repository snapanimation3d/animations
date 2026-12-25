# Hybrid Blender-Bake → Unity 6 URP 17 GPU Render Workflow (`HYB1`)

Canonical end-to-end production guide for future episodes (`ep2`, `ep3`, `ep4+`) using **Blender 4.5 LTS** for scene/physics/mocap baking and **Unity 6.0 LTS (`6000.0.85f2`) + URP 17** for fast RTX 4080 anime GPU rendering.

---

## 1. Key Paths & Tools

| Component | Path |
| --- | --- |
| Blender repo (`3danim`) | `C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim` |
| Unity repo (`unity-anime-studio`) | `C:\Users\MainUser\.gemini\antigravity\scratch\unity-anime-studio` |
| Unity Editor CLI | `C:\Users\MainUser\AppData\Local\UnityEditors\6000.0.85f2\Editor\Unity.exe` |
| FFmpeg / FFprobe | `C:\yt-dlp\ffmpeg.exe`, `C:\yt-dlp\ffprobe.exe` |
| Ep 2 exporter | `3danim/scripts/export_ep2_to_unity_hybrid.py` |
| Ep 3 exporter | `3danim/scripts/export_ep3_to_unity_hybrid.py` |
| Ep 1–style music engine | `3danim/scripts/sfx_generate.py` (`compose_upbeat_anime_midi`, `render_midi_acoustic_fallback`) |
| Unity scene builder | `unity-anime-studio/Assets/Editor/HybridSceneBuilder.cs` |
| Unity playback & camera | `unity-anime-studio/Assets/Scripts/HybridPlaybackPlayer.cs` |
| Unity 3D audio orchestrator | `unity-anime-studio/Assets/Scripts/UnityHybridAudioEngine.cs` |
| Environment & char GLBs | `unity-anime-studio/Assets/StudioAssets/<ep>_hybrid/` (`<ep>_environment.glb`, `chars/*.glb`) |
| Binary playback cache | `unity-anime-studio/HybridCache/<ep>_hybrid/` (`<ep>_manifest.json`, `<ep>_playback.bin`) |

> **Scope rule:** Never inspect, list, read, or search directories unrelated to `3danim`, `unity-anime-studio`, or the current conversation's artifact/scratch folder.

---

## 2. Pipeline Overview

```text
Episode Script + Audio (offline Qwen3-TTS + LavaEnhance2 + Whisper)
    │
    ▼
Blender 4.5 LTS Bake (`scripts/export_ep*_to_unity_hybrid.py`)
    ├── <ep>_environment.glb   (static + rigid meshes)
    ├── chars/*.glb            (deduplicated Generic-rig characters, no Solidify outlines)
    ├── <ep>_manifest.json     (rigid table, character bones/morphs/meshes, fps, duration)
    └── <ep>_playback.bin      (`HYB1` 24fps float32 stream: camera, rigids, bones, morphs)
    │
    ▼
Unity 6 URP 17 GPU Render (`HybridSceneBuilder.RenderFull`, ~8–10 min for 1080×1920)
    └── Clean unmodified music-free Unity 3D audio (`includeBackgroundMusic = false`)
    │
    ▼
FFmpeg Finalize (optional narration hold trim + Ep1-style tuned score via `-c:v copy`)
    │
    ▼
QA Contact Sheets + Motion/Audio Audits → Clean Up Temp Files → Local `git commit` (no push)
```

### Coordinate Mapping (`HYB1`)
UniGLTF (ReverseZ) swaps Blender `(X, Y, Z)` → Unity `(X, Z, Y)`:
- Translation: `(tx, tz, ty)`
- Rigid delta quaternion: `(-qx, -qz, -qy, qw)`
- `ep2_playback.bin` layout per frame: `uint32 frame`, `11 × float32 cam`, `uint8[nRigids] vis`, `uint16 nVisRig`, `nVisRig × (uint16 idx + 7 × float32)`, then per character: `uint8 vis`, `[uint32 meshMask, uint16 nBones, nBones × 7 × float32, uint16 nMorphs, nMorphs × (uint16 idx + float32 weight)]`.

---

## 3. Step-by-Step Commands

### Step 1: Offline Audio (Narration + Alignment)
```powershell
python blender_studio/build_audio_offline.py --episode episodes/<slug>/episode.json --out-dir build/<slug>
python blender_studio/scene_audit.py --build-dir build/<slug>
```
- **Offline HF fallback:** If DNS is unavailable in a sandbox when regenerating a single TTS chunk with `qwen3_clone_worker.py`, set `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` to load from the local cached snapshot.
- **Surgical chunk splice:** When replacing one bad TTS chunk (e.g., pronunciation error or pre-speech inhale/"whoosh" burst), splice *only* that chunk's span inside `narration.wav` so later chunks maintain `0.000s` drift against baked animations.
- **Check TTS WAVs for whooshes:** Persistent whooshes/inhales often originate inside the raw TTS chunk itself, not Unity DSP.

### Step 2: Bake `HYB1` Cache from Blender
```powershell
# Example (Episode 2 / Episode 3 — adapt script for new episodes)
tools\blender\blender.exe -b --python scripts/export_ep2_to_unity_hybrid.py
```
- Takes ~18 minutes for a full 3,000-frame episode.
- **Syntax-check first:** Always run `python -m py_compile` on every edited `.py` file before launching a bake.
- **Disable 12fps on-2s stepping:** Keep `_stepped_twos = False` in `mocap_retarget.py` so motion stays pure smooth 24 fps (`even/odd ≈ 1.000x`).
- **Fast GLB patch shortcut:** If you only adjust static/rigid mesh vertices *without* changing vertex count or animations (e.g., trimming a protruding curb flush below a floor slab), update the Python generator source **and** patch the exact vertices + accessor `min`/`max` inside `<ep>_environment.glb`, then pass `-rebuildScene` to Unity. Verify both match identically!

### Step 3: Render Full `1080×1920` in Unity Batchmode
> **CRITICAL (Windows PowerShell 5.1):** Direct `Unity.exe -batchmode ...` detaches immediately and returns exit 0 before Unity runs. **ALWAYS** launch via `Start-Process -Wait -PassThru` with `BypassSandbox: true`!
> **CRITICAL:** **Never** edit `.cs` files while Unity batchmode is running.

```powershell
$unity = 'C:\Users\MainUser\AppData\Local\UnityEditors\6000.0.85f2\Editor\Unity.exe'
$proj  = 'C:\Users\MainUser\.gemini\antigravity\scratch\unity-anime-studio'
$out   = 'C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\output\<slug>_hybrid_v1_raw_24fps_1080x1920.mp4'
$ass   = 'C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\build\<slug>\_captions.ass'
$log   = '<artifact-scratch-dir>\unity_render.log'

$argsList = @(
  '-batchmode',
  '-projectPath', $proj,
  '-executeMethod', 'AnimeStudio.Editor.HybridSceneBuilder.RenderFull',
  '-rebuildScene',          # REQUIRED when .glb or scene/materials changed; omit for fast-path reuse!
  '-hybridOut', $out,
  '-hybridAss', $ass,
  '-logFile', $log
)
$p = Start-Process -FilePath $unity -ArgumentList $argsList -Wait -PassThru -NoNewWindow
Write-Output ('UNITY_EXIT=' + $p.ExitCode)
exit $p.ExitCode
```
- **Supported CLI flags in `HybridSceneBuilder.cs`:** `-rebuildScene`, `-hybridOut <path>`, `-hybridW <int>`, `-hybridH <int>`, `-hybridAss <path>`, `-hybridAudio <path>`, `-previewFrames <f1,f2,...>`.
- **Caption-free thumbnails & stills (~2 min, no `-rebuildScene` needed once scene is built):**
  ```powershell
  $argsList = @(
    '-batchmode', '-projectPath', $proj,
    '-executeMethod', 'AnimeStudio.Editor.HybridSceneBuilder.RenderPreviews',
    '-previewFrames', '682,740',
    '-hybridOut', '<out-dir>',
    '-logFile', $log
  )
  ```

### Step 4: Final Trim & Approved Music Mux (No Custom Foley!)
- **Strict audio preference:** Keep `UnityHybridAudioEngine.includeBackgroundMusic = false` so Unity outputs **exact clean unmodified 3D audio**. Do **NOT** add custom Python foley post-processing (no synthetic ticks/hums/heels/crowd murmur, EQ, or `loudnorm` — the user strongly rejected those).
- **Approved BGM style:** Generate using `3danim/scripts/sfx_generate.py` (`compose_upbeat_anime_midi` → strip percussion **note 70 shaker** via `mido` to eliminate hiss/whoosh → `render_midi_acoustic_fallback`).
  - Normalize score RMS to `~0.074` (`-22.6 dBFS` matching Episode 1's `score.wav`).
  - Apply gentle smoothed (`0.6 s`) dynamic envelope: `0.22` base, dip to `0.08` on dramatic pause beats, tuck to `0.16` during technical cutaway explanations, lift to `0.30` during finale dance, `2.0 s` linear fade-out at end.
  - Mix onto clean trimmed Unity audio, soft-`tanh` limit only if `peak > 0.95`, and mux with **`-c:v copy`** (`aac -b:a 192k -ar 48000 -ac 2 -movflags +faststart`).
- **Trimming narration pauses:** Never use fade-to-black dips — use hard video cut (`trim` + `concat`) and a tiny `acrossfade=d=0.025:c1=tri:c2=tri`.

---

## 4. Hard-Won Lessons & Pitfalls (From Ep 2 `v22–v25`)

1. **Trim ALL layered enclosure meshes at landings, not just handrails:**
   - Trimming `HandrailC1_±1`, `GlassProfile_±1`, and `GlassBaseTrim_±1` at `X_COMB + 0.01` wasn't enough — `SkirtProfile_±1` and `TrussClad_±1` also extended past `X_COMB` above `H_FLOOR = 2.750`, creating a `12.2 cm` curb barrier jutting onto the 2nd floor. Always drop enclosure tops cleanly `2 cm` **below** the floor slab (`H_FLOOR - 0.020`) past `X_COMB`.
2. **Raise overhead wayfinding / blade signs above all railings:**
   - Keep bottom edges of overhead signs cleanly above every balcony handrail (`NeonBlade` raised to `Z = 4.62` in Ep 2, clearing `3.70 m` handrails).
3. **Disable shadow casting on 3D marquee text & glass:**
   - In `HybridSceneBuilder.cs`, set `ShadowCastingMode.Off` on `NB360_`, `WinGlass`, and `_Sign_` meshes — otherwise key lights project mirrored sign letters (e.g., `"MID"` from `"MIDNIGHT TEA"`) straight onto solid side panels.
4. **Use arc-length lookup tables for escalator/carrier walk-offs:**
   - Never write `x = x0 + dt * v_cur` with time-varying `v_cur` (causes acceleration doubling / `2.40 m/s` rollerblade skating!). Pre-integrate a constant-speed (`~1.04 m/s`) arc-length lookup table walking straight off the comb plate first, then gently curving (`≤ 32°`), with speed-matched walk phase.
5. **Tuck internal brackets inside inner skirts:**
   - Keep rear truss brackets behind `InnerSkirt_1` (`Y = ±0.480`) and force-hide legacy stray brackets in `HybridPlaybackPlayer.cs` so zero dark rectangles poke through walls.
6. **Always visually inspect rendered frames before shipping:**
   - Check the **post-cut** timestamps (account for any trimmed seconds like `0.75 s = 18 frames` when mapping Unity frame numbers to final MP4 timestamps!).
   - Run zoomed before/after contact sheets on every fixed area **plus** spot-checks of previously fixed beats (`25s`, `45.4s`, `48s` panel, peel, `1:40` B7B).
   - Measure `1:40`-style motion cadence (`even/odd` median frame-diff ratio ≈ `1.000x` confirms zero 12fps stutter).
7. **Honesty & Hygiene:**
   - **Never claim to have listened to audio** — report objective measurements (RMS, peak, spectrum/Whisper scores) and let the user verify by ear.
   - **Never `git push` without explicit permission**; never rebuild standalone `.exe` players unless requested; never overwrite Episode 1 or approved baseline renders without confirmation.
   - **Cleanup after upload:** Delete conversation scratch dumps, stale `.blend` backups, rejected BGM/WAV drafts, unused thumbnail drafts, and superseded MP4s. Keep final master MP4, chosen thumbnail(s), clean `narration.wav`, approved score WAV, `_captions.ass`, branding assets, and Episode 1 master.

---

## 5. Publishing & Packaging Preferences

- **Channel:** `3DimensionalEducation` (branding in `3danim/branding/`).
- **YouTube Category:** `Science & Technology` (best seed audience for 3D mechanical cutaways/explainers; runner-up `Education`; avoid `Film & Animation` / `Entertainment` for explainer Shorts).
- **Audience & Toggle:** Mark **Not made for kids** (especially when narration has casual profanity). Leave **"Publish to subscriptions feed and notify subscribers"** ON unless doing an archive dump or unrelated niche pivot.
- **Titles & Descriptions:** Short, natural, human-sounding, zero AI-recap clichés or generic YouTube templates. Pair concrete historical/mechanical details with **3–4 targeted hashtags** mixing fandom + topic (e.g., `#hutao #genshinimpact #escalator #engineering`), plus lean core tags + common typos in Studio.
- **Thumbnails & PFPs:** Render caption-free native frames from Unity via `RenderPreviews`. When referencing grids/contact sheets, double-check 0-based vs 1-based tile labels. For PFPs, prefer the user's **real 3D Hu Tao model (`胡桃.pmx`)** with expressive coy posing, fine low-contrast espresso linework, warm-vs-moody painterly contrast, and **zero AI-art gloss** (see `3danim/branding/pfp_options/pfp_v4_moody_*.png`).
