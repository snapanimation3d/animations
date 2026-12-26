# 3danim — Local 3D Educational Shorts Studio

100% free, local, zero-API-key production studio for vertical **`1080×1920 @ 24fps`** 3D educational YouTube Shorts (`3DimensionalEducation`), combining **Blender 4.5 LTS** (scene, physics & mocap baking) with **Unity 6.0 LTS (`6000.0.85f2`) + URP 17** (`HYB1` RTX 4080 anime GPU rendering), locked **`kyoko_scottish_mkh416`** offline narration (`Qwen3-TTS Full-ICL` + `LavaEnhance2 48 kHz` + `MKH 416 EQ` + `faster-whisper` alignment), and HoYoverse-style 2D anime cel shading inside dense *Love, Death & Robots: "The Witness"* neon-noir environments.

> **Read these before starting any new episode:**
> - **Canonical hybrid runbook:** [`.agents/skills/kyoko3d-shorts/references/hybrid-unity-workflow.md`](.agents/skills/kyoko3d-shorts/references/hybrid-unity-workflow.md)
> - **Skill & QA guardrails:** [`.agents/skills/kyoko3d-shorts/SKILL.md`](.agents/skills/kyoko3d-shorts/SKILL.md)
> - **Lessons & pitfalls:** [`.agents/skills/kyoko3d-shorts/references/lessons-and-pitfalls.md`](.agents/skills/kyoko3d-shorts/references/lessons-and-pitfalls.md)
> - **User taste & corrections bible (208 Ep 2 messages):** [`unity-anime-studio/USER_REQUIREMENTS_AND_CORRECTIONS_BIBLE.md`](unity-anime-studio/USER_REQUIREMENTS_AND_CORRECTIONS_BIBLE.md)
> - **Unity studio notes:** [`unity-anime-studio/README.md`](unity-anime-studio/README.md)

---

## Monorepo Layout & Fresh-Setup Prerequisites

This single repository (`snapanimation3d/animations.git`) now holds **both** the Blender pipeline and the Unity 6 studio project:

| Path | Contents |
| --- | --- |
| `episodes/` | Episode JSON scripts, scene builders, texture generators |
| `blender_studio/` | Shared Blender 4.5 LTS config (`CHARACTER_ROSTER`), TTS, mocap retargeting, PolyHaven loader, audit tools |
| `scripts/` | Exporters (`export_ep2_to_unity_hybrid.py`), Ep 1–style music engine (`sfx_generate.py`), asset utilities |
| `assets/` | Approved HoYo MMD characters, reusable `audio/` library, `textures/` (PolyHaven PBR + signage), `props/polyhaven/`, generated `animations/` `.npz` & Mixamo FBX |
| `unity-anime-studio/` | Unity 6.0 LTS URP 17 project source (`Assets/Scripts`, `Assets/Editor`, `Assets/Shaders`, `Assets/Scenes`, `ProjectSettings`, `Packages`, `recipes`, `tools`, `face_sdf.png`, `env/`, `animations/`) — *excludes regenerable `Library/`, `Builds/`, `HybridCache/`, and >100 MB exported Ep 2 GLBs* |
| `branding/` | Channel branding and 3D Hu Tao PFP options (`pfp_options/`) |
| `published/` | Final release metadata (`0001_bicycle/`) |

**Heavy binaries excluded from git (reinstall/re-download to render):**
- **Blender 4.5 LTS** portable binary → `tools/blender/`
- **TTS virtual environment** → `.venv_tts/`
- **HY-Motion 1.0 checkpoints** → run `tools/HY-Motion-1.0/download_weights.py` (or `download_full_1b.py`)
- **Optional mocap packs** → `assets/animations/lafan1/` and `assets/animations/bandai/`
- **Unity 6.0 LTS (`6000.0.85f2`)** → e.g. `C:\Users\MainUser\AppData\Local\UnityEditors\6000.0.85f2\Editor\Unity.exe` (Unity rebuilds `Library/` automatically on open)
- **FFmpeg / FFprobe** → e.g. `C:\yt-dlp\ffmpeg.exe`, `C:\yt-dlp\ffprobe.exe`

> **Path note:** A few older Episode 2 runner scripts (`run_hybrid_ep2.py`, etc.) still reference the former sibling path `scratch\unity-anime-studio`. Either update those paths to `unity-anime-studio/` inside this repo or open a sibling copy when reproducing Ep 2.

---

## Active Episodes

- **Episode 1 (`invented-bicycle`)**:
  - Source: `episodes/invented-bicycle/` | Release archive: `published/0001_bicycle/`
  - Final local MP4 *(gitignored)*: `output/how-you-accidentally-invented-the-modern-bicycle_male_1080x1920.mp4`
- **Episode 2 (`invented-escalator-blender`) — Uploaded Gold Standard (`v25`)**:
  - Source: `episodes/invented-escalator-blender/` (legacy Three.js: `episodes/invented-escalator/`)
  - Final local MP4 *(gitignored)*: `output/how-escalators-fold-solid-stairs-flat_hybrid_v25_24fps_1080x1920.mp4`
  - Key metadata: `build/invented-escalator-blender-fluid/` (`foley_cues*.json`, `_hymotion_*.json`, `_captions_v17.ass`)
- *(Note: An earlier Episode 3 draft `stage-fly-system` was rejected and deleted — niche/uninteresting topic, sparse walls, boxy skyline, framing bugs. Do not resurrect it.)*

---

## Canonical Production Pipeline (`HYB1`: Blender 4.5 → Unity 6 URP 17)

### 0. Topic & Script Gate *(MANDATORY Before Any Baking!)*
- **Pick an original, everyday/relatable, visually exciting topic** with verified **low or zero** animated YouTube Shorts saturation (check via web search first).
- **Get explicit user approval on BOTH topic AND full script/jokes** before generating TTS or building 3D scenes.
- **Script rules:** `< 180.0s` (`~500–560` words, paragraphs `< ~400` chars). Deadpan Ep 1 + Philomena Cunk + Cr1TiKaL comedy — show the naive fix failing hilariously FIRST, then reveal the real mechanism. Zero AI clichés (`"Only problem:"`, `"Zero hinges, zero folding panels"`, `"doesn't take a PhD"`). Fact-check every engineering claim.

### 1. Offline Audio (`kyoko_scottish_mkh416`, `seed: 2028`)
```powershell
# Run with SYSTEM python (it spawns .venv_tts internally)
python blender_studio/build_audio_offline.py --episode episodes/<slug>/episode.json --out-dir build/<slug>
python blender_studio/scene_audit.py --build-dir build/<slug>
```
- Check raw TTS chunk WAVs for pre-speech inhale/"whoosh" bursts and verify Whisper confidence on key words.
- If DNS is blocked when regenerating one chunk, set `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`.
- Splice *only* the replaced chunk's span inside `narration.wav` so downstream animation timing stays at `0.000s` drift.

### 2. Bake `HYB1` Cache in Blender 4.5 LTS
```powershell
python -m py_compile scripts/<exporter>.py episodes/<slug>/*.py
tools\blender\blender.exe -b --python scripts/export_ep2_to_unity_hybrid.py   # adapt for new episodes
```
- Outputs `<ep>_environment.glb`, `chars/*.glb` (strip non-skinned MMD Bullet rigidbody collider meshes during export!), `<ep>_manifest.json`, and `<ep>_playback.bin` (`HYB1` float32 stream).
- **Frame rate:** Pure smooth **`24 fps`** (`_stepped_twos = False`, post-render `even/odd` median frame-diff ratio **`≈ 1.000x`**). *(Note: `v25` superseded earlier 12fps on-2s stepping experiments — use smooth 24 fps for clean fluid motion.)*
- **UniGLTF ReverseZ mapping:** Blender `(X, Y, Z)` → Unity `(X, Z, Y)` translation, `(-qx, -qz, -qy, qw)` quaternion.

### 3. Render `1080×1920 @ 24fps` in Unity 6 Batchmode (~3–10 min on RTX 4080)
- **Windows PowerShell 5.1 rule:** Direct `Unity.exe -batchmode` detaches immediately and lies with exit 0. Always wait synchronously (e.g., via `Start-Process -Wait -PassThru` or a clean Python `subprocess.run` wrapper like `run_hybrid_ep2.py`).
- **Never** edit `.cs` files while Unity batchmode is running.
- Pass `-rebuildScene` whenever `.glb`, scene, or materials changed; omit for fast-path reuse.
- Supported flags in `HybridSceneBuilder.cs`: `-rebuildScene`, `-hybridOut`, `-hybridW`, `-hybridH`, `-hybridAss`, `-hybridAudio`, `-previewFrames <f1,f2,...>`.
- Always run **`HybridSceneBuilder.RenderPreviews`** first (also used for caption-free thumbnails!) and visually inspect every frame before full render.

### 4. Audio Finalization & Music Mux *(Strict User Preference!)*
- Keep **`UnityHybridAudioEngine.includeBackgroundMusic = false`** so Unity outputs clean, unmodified 3D audio.
- **DO NOT** add custom Python synthetic foley (ticks, hums, heels, crowd murmur), EQ, or `loudnorm` — the user strongly rejected those.
- **Approved BGM:** Use `scripts/sfx_generate.py` (`compose_upbeat_anime_midi(total_dur, midi_path)` → strip percussion **note 70 shaker** via `mido` to kill hiss/whoosh → `render_midi_acoustic_fallback`):
  - Normalize score RMS to **`~0.074`** (`-22.6 dBFS`, matching Ep 1 `score.wav`).
  - Apply gentle `0.6s`-smoothed dynamic envelope: `0.22` base, `0.08` dip on dramatic pauses, `0.16` cutaway explanations, `0.30` finale, `2.0s` fade-out.
  - Mix onto clean audio, soft-`tanh` limit only if `peak > 0.95`, mux with **`-c:v copy`** (`aac -b:a 192k -ar 48000 -ac 2 -movflags +faststart`).
- Never use fade-to-black dips when trimming narration pauses — use hard video cut (`trim` + `concat`) + `acrossfade=d=0.025:c1=tri:c2=tri`.

---

## Episode 2 Quality Standard — Standing Checklist for Every Future Episode

Every requirement below came directly from user feedback on Episode 2 (`v1–v25`). Treat these as **mandatory**, not optional polish:

### Cinematography & Editing
- **Wallpaper-grade low-angle framing:** Every frame should look screenshot-worthy — dynamic low tracking, angled side-follow, behind-the-heels climbs, floor-level reveals, close-ups on legs/shoes/action. No flat generic "explainer" wide shots or frozen static holds.
- **Word-locked cutaways:** Smooth 3/4 dolly → peel panel straight outward (never sinking into floor) → keep hero in view when referring to them → clearly frame the exact moving parts named in narration → pan smoothly into exit/landing view.
- **Clean camera paths:** Zero wall/store clips, zero jump cuts before dances, balanced 360 orbit speed, let strong jokes breathe slightly before cutting.
- **Subtitles:** Burn in word-enlarging karaoke captions (`_captions.ass`).

### Visual Style, World & Machinery Realism
- **Characters:** Flat-lit 2D anime cel shading + crisp bold *AoT S1* ink outlines (`~3.6 mm` body/hair, tapered on fingers/toes, `0` on face interior), clean `AnimeFaceSDF` shadow map (no zombie/grey nose shadows, no double-chin angles, no blurry post-FX over faces).
- **World:** Dense, handcrafted, richly textured *The Witness* neon-noir environments at Ep 2 mall quality — **never** sparse empty walls or blocky procedural skylines. Solid walkable floors everywhere, no duplicated twin props, no floating bars, no furniture clipping walls, no Z-fighting/flickering.
- **Shadows & layers:** Set `ShadowCastingMode.Off` on floating neon/sign/glass meshes (prevents mirrored text shadows on panels). Trim **every** layered enclosure mesh (`skirt`, `truss`, `glass`, `rail`) cleanly `2 cm` below landings. Keep overhead signs above all railings. Use realistic industrial metal colors by default — highlight only the part actively discussed.

### Cast, Outfits & Motion Realism
- **Approved roster only:** Use only the 31 approved HoYo characters in `blender_studio/config.py` (`CHARACTER_ROSTER`). **Permanently excluded:** `Barbara`, `Seele`, `Nicole`, `Zhao`, `Ukinami Yuzuha`.
- **Mandatory outfit/mesh cleanups:** Zero capes/coattails/coats/hoods (inspect front **and** back after removal!). Hide **Astra Yao's white sunglasses (`墨镜`)**, **Hu Tao's 2 front shorts strings (`带_0_1..5_1.L/R`)** (keep button & hat ribbons), and suffixed MMD expression decals (`biaoq*` / `hyoujou*`). Strip non-skinned MMD rigidbody colliders in Blender export (or disable non-skinned `MeshRenderer`s in Unity).
- **Feet & hair:** Slender natural bare feet with arch and solid matte red toenails (no white borders); seamless high-heel socks; settled hair/tassels (lock tassels to `head` if physics jitters).
- **Crowd & acting:** Busy **40+ solid opaque** background crowd walking naturally (`≥ 78 cm` lane separation), **zero** staring idly at hero, **zero** teleporting/pop-ins/wall-walking/pre-reacting before a fall. Hero & NPCs stay millimeter-grounded (use constant-speed arc-length lookup tables for carrier walk-offs, never `x0 + dt * v_cur`). Pain/agony must read genuinely sustained (never snap back to smiling/blank); pointing NPCs aim both arm and neck/head gaze at hero.

### Audio & Honesty
- **Narration-dominant, ZERO whooshes anywhere** (mute ambient beds/crowd whispers during cutaways).
- **No childish or unfitting voices:** No `"itai!"`, childish yelps, or English chatter inside Japanese crowds. Subtle meme/impact SFX (vine boom `~0.36`).
- **Audio honesty rule:** Never claim to have listened to WAV/MP3 files — report objective stats only (`duration`, `RMS`, `peak`, Whisper confidence) and let the user verify by ear.

### Verification Gate (Before Calling Any Video Done)
1. Inspect **`RenderPreviews`** stills for every beat (framing, faces, outfits, feet, signs, clipping, lighting).
2. After full MP4 render, inspect **post-cut contact sheets + zoomed close-ups** of every fixed area **plus** spot-checks of earlier beats (never trust stills alone; account for any trimmed seconds when mapping timestamps!).
3. Measure `even/odd` frame-diff cadence (`≈ 1.000x` confirms smooth 24 fps with no stutter).
4. **Never `git push` without explicit user permission.** Never overwrite Episode 1 or approved baseline renders. Clean up temp/scratch/rejected files after upload.

---

## Publishing Defaults (`3DimensionalEducation`)
- **Category:** `Science & Technology` (avoid `Film & Animation` / `Entertainment` for explainers)
- **Audience:** **Not made for kids** (note ad-suitability if profanity appears in the opening seconds); keep "Publish to subscriptions feed" ON
- **Titles & Descriptions:** Short, natural, genuinely funny or high-curiosity — zero AI clichés; concrete facts in a human voice
- **Tags & Hashtags:** 3–4 tight fandom + topic hashtags (e.g., `#hutao #genshinimpact #escalator #engineering`), lean core terms
- **Thumbnails & PFPs:** Caption-free Unity `RenderPreviews` frames (behind-character angles work well); for PFPs use real 3D `胡桃.pmx` renders (zero AI-art gloss; see `branding/pfp_options/pfp_v4_moody_*.png`)
