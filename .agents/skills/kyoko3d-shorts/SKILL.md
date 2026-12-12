---
name: kyoko3d-shorts
description: >-
  Topic-agnostic production standard, locked voice/audio pipeline, deadpan human
  comedy scriptwriting rules (Episode 1 + Cr1TiKaL + Philomena Cunk), high-budget
  real-anime Blender 4.5 LTS + Eevee Next + mmd_tools + 120fps CMU/VRM mocap
  pipeline, precision 3D mechanics, and mandatory exhaustive evaluated-mesh +
  coplanar + video QA gates for 1080x1920 vertical 3D educational YouTube Shorts.
  Use whenever creating or revising any 3D educational Short, narration track,
  3D scene/mechanism, character animation, thumbnail, or final render in 3danim.
---

# 3D Educational Shorts Production Skill

Use this end-to-end workflow, reusable studio toolkit (`blender_studio/`), and attention-to-detail standard for **any** 3D educational Short in `3danim`—whether covering mechanical inventions, physics, engineering, everyday technology, science, or history—so every episode hits the approved quality bar without repeating past mistakes.

---

## 1. Story Structure, Clarity & Deadpan Human Comedy

1. **Runtime Cap & Concept Depth (Strictly Under 3 Minutes):**
   - Target **`2:20–2:50` (`140–170s`, strictly `< 180.0s`)** (~`500–560` words).
   - Go deep and crystal-clear on **2–3 core concepts** rather than cramming 5+ ideas with rushed explanations. Never rush an explanation—if a concept needs breathing room to be unmistakable for a first-time viewer, trim the scope instead of speeding up.
   - Follow the proven narrative arc for every concept:
     **Relatable Problem (shown physically via funny slapstick) → Why the Naive Fix Fails → Step-by-Step 3D Mechanism (cause → link → effect) → Satisfying Payoff**.
2. **Human Voice, Deadpan Biting Comedy & Zero AI Writing:**
   - Write for **adults**, blending **Philomena Cunk's earnest deadpan framing**, **Cr1TiKaL's blunt, biting, crude observational wit**, and **Episode 1's natural human pacing** (`published/0001_bicycle/episode.json`).
   - Casual adult humor and vulgarity/swearing (*ass, hell, crap, shit, screw it*) are welcome whenever a joke genuinely earns it—never forced, never try-hard, never cringey.
   - Use sharp callbacks (e.g., referencing an earlier wipeout when it happens a second time) and grounded historical/factual punchlines rather than abstract fluff.
   - **Never cut silence or chop audio unnaturally:** If a script runs near the `180s` Shorts limit, cover fewer concepts with natural pauses instead of trimming breaths or silence.
   - **Strictly banned patterns:**
     - Formulaic AI hooks/closers/cadences: *"How would you design X from scratch?"*, *"How you accidentally invented..."*, *"You've just built..."*, *"Zero X, zero Y anywhere inside them"*, *"three clever fixes that..."*, *"Let's fix both problems at once"*, *"Luckily, the fix doesn't take a PhD"*, or references to *"humanity"*.
     - Flat/obvious openers (*"climbing stairs sucks"*), trendy internet/Twitter meme clichés (*"X is a scam"*, *"yeet"*), or try-hard goofy similes.
     - Spoken sound-effect dialogue (*"click click click"*)—let Foley SFX handle sounds.
3. **Factual & Naming Honesty:**
   - Fact-check every claim, year, proportion, and physical explanation before generating audio.
   - Never exaggerate scale or mislabel a simplified model as the complete modern version of an invention if later defining features weren't taught.
   - Never hand-wave *"automatically"* or *"somehow"*—explain and visually demonstrate every physical link from input to output.
4. **Script Formatting for Clean TTS & Sync:**
   - Keep each narration paragraph **under ~400 characters** separated by `\n\n` so TTS produces one cohesive, naturally paced paragraph per chunk.
   - Keep `beats[].anchor` and `sfx[].anchor` strictly plain ASCII words (no em-dashes).

---

## 2. Locked Permanent Voice, Whisper Sync & 116 BPM Score

1. **Permanent Default Narrator (`kyoko_scottish_mkh416`):**
   - Permanently locked in `assets/tts/voices/kyoko_scottish_mkh416.json` (`kyoko_scottish_mkh416_ref.wav` + `_ref.txt`: 3 liveliest OpenSLR-83 Scottish female `scf_02484` 48 kHz studio clips, `+1.2` semitone native pitch lift, real-breath crossfades).
   - Always configure in `episodes/<slug>/episode.json`:
     ```json
     "voice": {
       "engine": "qwen3_clone",
       "name": "kyoko_scottish_mkh416",
       "seed": 2028
     }
     ```
   - Runs `.venv_tts` → Qwen3-TTS Full-ICL (`x_vector_only_mode=False`, `non_streaming_mode=True`, `batch_size=1`, **ZERO `silenceremove`**), upscales to **48 kHz** via **`LavaEnhance2`** (`cutoff=11000 Hz`), applies the **Sennheiser MKH 416 Broadcast Condenser EQ**, aligns words via **`faster-whisper small.en`** on CUDA (`±20 ms` precision), and strips all em-dashes (`—`) / en-dashes (`–`) from subtitles.
2. **Generate Audio, Alignment & Upbeat `116 BPM` Soundtrack (100% Offline-Safe):**
   ```powershell
   python blender_studio/build_audio_offline.py --episode episodes/<slug>/episode.json --out-dir build/<slug>
   python blender_studio/scene_audit.py --build-dir build/<slug>
   ```
3. **Mandatory Audio QA Gate (BEFORE Animating / Rendering):**
   - `blender_studio/scene_audit.py --build-dir build/<slug>` MUST exit `0`: duration strictly **`< 180.0s`**, **`0` em-dashes/en-dashes** in `timeline.json` & `captions.srt`, and **`0` suspicious Whisper timing gaps**.
   - Export compact MP3 previews of `narration.wav` and `master_audio.wav` and **listen via `read_file` end-to-end** to confirm natural cadence, zero mispronunciations, zero speaker drift, zero sibilant harshness, and clean `116 BPM` music ducking.

---

## 3. High-Budget Real Anime Look-Dev, Precision Mechanics & Cinematography

Every frame must look like a real high-budget anime film (Genshin Impact / Makoto Shinkai / Ufotable quality), never cheap flat-shaded boxes or muddy gray Lambert lighting. Consult [references/lessons-and-pitfalls.md](./references/lessons-and-pitfalls.md) for the complete Issue → Root Cause → Reusable Fix catalog.

1. **Anime Cel-Shading & Eevee Next Anti-Flicker Pipeline (`blender_studio/anime_shader.py` & `scene_setup.py`):**
   - Use `upgrade_material_to_anime_cel()` on all imported `.pmx` characters (2-tone `Diffuse -> ShaderToRGB -> ColorRamp`, warm coral-peach skin shadows, bright sparkling eyes, Fresnel sunlit rim light, plum-brown outlines; ignores missing `.spa` sphere maps so characters never turn magenta).
   - Use `make_anime_cel_material()`, `make_anime_pbr_material()`, `make_anime_marble_floor_material()`, `setup_sunlit_world()` (painted cloud sky dome + golden sun key + warm fill + cool sky rim), and `setup_anime_compositor()` (`AgX` + Fog Glow bloom + warm/cool grade).
   - Always enable Eevee Next SSRT anti-flicker clamping (`clamp_surface_indirect=2.5`, `clamp_volume_indirect=2.5`, `trace_max_roughness=0.32`), use `surface_render_method="BLENDED"` (no `use_raytrace_refraction`) on glass, and keep **0 coplanar overlaps (`< 2.5mm`)** across architectural meshes.
2. **Exact Coupled Kinematics & Precision Mechanical Primitives (`blender_studio/mech_primitives.py`):**
   - Drive every coupled moving system (gears, belts, chains, shafts, wheels, pistons, conveyors, steps) from **one shared `integrate_monotonic_time(t, windows)`** LUT integrator so linked parts accelerate, slow-mo, pause, and resume **1:1 together** with zero slip or velocity discontinuities.
   - Use `smootherstep()` (C2 quintic) for cam/rail rollovers, `create_precision_sprocket_mesh()` (semicircular roller-seat pockets), `create_figure8_chain_link_meshes()` (alternating figure-8 plates + cylindrical rollers + pins with lateral tooth clearance), `TwoSprocketChainLoop` (exact even-link center distance), and `check_wagon_wheel_aliasing()` (keep periodic rates `< 0.50` pitches/frame or cleanly inside `0.28–0.42` forward at 30 fps).
   - Show every physical connection, bearing/shaft/enclosure, and cause-and-effect link; never leave floating machinery, self-clipping return rails/steps, clutter props, or accidental duplicate hardware.
3. **Vibrant Sunlit Worlds, Subtle Grounded Storefronts & Living Background Cast:**
   - **NEVER use plain white, blank gray, or sterile beige backgrounds**—build beveled, textured sunlit interiors/exteriors with skylight shafts, foliage, depth layers, and grounded signage.
   - **Subtle, Classy, Video-Related Sight Gags:** Storefronts and environmental jokes must look like real believable businesses with varied typography/palettes and dry thematic puns—NEVER repetitive dot-separated joke lists, brainrot memes, or try-hard gags.
   - **Living, Reactive Background Characters:** Extras must move naturally (real mocap walk/idle) and genuinely react to slapstick via expressive faces + exact 3D targeting (`aim_character_look_and_point()` in `mocap_retarget.py`).
4. **Crisp 1-Frame Hard Cuts & Minimalist HUD:**
   - Always keyframe multi-shot cameras with `keyframe_camera_shots()` (`scene_setup.py`) and visibility toggles with `set_hierarchy_visibility_keyframe()` so cameras NEVER drift/whip-pan and props/characters NEVER morph across scene cuts.
   - Keep on-screen UI ultra-clean: **NO slow-mo or playback status badges**, **NO obvious object labels**, and **0 em-dashes (`—`) or en-dashes (`–`)** in subtitles.

---

## 4. Real Mocap Character Acting, Outfit/Footwear Toggles & Collision Precision

- **Official `.pmx` Rigging & Non-Destructive Toggles (`blender_studio/character_rig.py`, `high_heels.py`):**
  - Load characters via `CharacterRig.load(..., outfit_parts={"coattails": False}, add_outline=True)`. All `MASK` modifiers MUST sit strictly **before** the `AnimeOutline` Solidify modifier so hidden coattails/capes/shoes preserve 100% of facial shape keys and cast zero ghost ink lines.
  - Use `rig.equip_high_heels()` / `rig.set_footwear()` (`high_heels.py`) when a gag calls for heels—never graft crude primitives onto official `.pmx` characters.
- **Silent Comedic Actor & Verified Expressive Faces:**
  - Hu Tao and the narrator are separate entities—**zero narration lip-sync**.
  - Use calibrated `EXPRESSION_PRESETS` (`mock_laugh`, `agony_wince`, `gasp_shock`, `dizzy`, `playful_grin`, `curious`, etc.) with `add_auto_blinks()`; never use calm closed-eye morphs for panic/agony.
- **Real 120fps CMU + 30fps VRM Mocap Composition (`blender_studio/mocap_retarget.py`):**
  - Use real mocap (`assets/animations/cmu/*.bvh` + `assets/animations/bvh/*.bvh`) composed via `bake_composed_character(..., scene_cut_secs=..., frame_ranges=...)`—never stiff hand-coded walks or falls!
  - Relies on topological HoYo spine depth sorting (`腰 -> 上半身 -> 上半身3 -> 上半身2 -> 首 -> 頭`), shortest-path quaternion continuity, actual-vertex sole contacts (never empty rectangular bounding-box corners!), calibrated full-body/hand contact radii, and full-length (16+ segment) secondary hair/ribbon/hat spring physics with 2-pass world-space surface deflection so hair, hands, and shoes stay clean even during steep falls and floor sits.
  - **High-Heel Seated/Slide Rule:** On floor sits or ramp slides in stilettos, adjust thigh/knee/ankle flex so stiletto tips never act as a rigid fulcrum jacking the pelvis into midair.
  - **Zero Repeated Hero Poses & Smooth Blends:** Blend smoothly between poses (`0.35–0.55s`), never snap mid-shot, and never reuse the same celebratory arm-raise/reaction pose twice in one episode.

---

## 5. Mandatory Exhaustive Automated QA Gate, Incremental Rendering & Archiving

**NEVER rely on inspecting a few random frames.** Run quantitative full-timeline audits + continuous 30fps motion video review BEFORE committing GPU time to 1080p production renders:

1. **Automated Pre-Render Audits (`blender_studio/scene_audit.py`):**
   - **Audio/Subtitle Gate:** `python blender_studio/scene_audit.py --build-dir build/<slug>` (`< 180.0s`, `0` em/en-dashes, `0` suspicious Whisper gaps).
   - **Static Coplanar / Z-Fighting Gate:** `tools\blender\blender.exe -b build/<slug>/<slug>.blend --python blender_studio/scene_audit.py -- --coplanar-axes Y` (`0` coplanar overlaps `< 2.5mm`).
   - **Exhaustive Frame-by-Frame Evaluated-Mesh Contact Audit:** Call `audit_character_every_frame()` across ALL active frames for every hero & background character (checking real evaluated depsgraph vertices for hair/hat/ribbon clipping, body/hand sink, foot penetration, and standing/seated pelvis float!).
   - **Continuous 30fps Motion Clip Review:** Render targeted QA motion clips (`build/<slug>/qa/`) covering every physical gag, fall, mechanical close-up, and cut boundary, and watch them directly via `read_file` alongside full-frame stills.
2. **Incremental Per-Beat `1080×1920 @ 30fps` GPU Render (`blender_studio/render_episode.py`):**
   ```powershell
   # Check named beat ranges & PNG cache coverage:
   python blender_studio/render_episode.py --episode episodes/<slug> --mode final --list-beats

   # Full incremental 1080p render (writes lossless PNG cache, auto-resumes if interrupted):
   tools\blender\blender.exe -b --python blender_studio/render_episode.py -- --episode episodes/<slug> --mode final --no-physics-bake --save-blend

   # Fix & re-render ONLY touched beats (skips invisible characters & untouched frames, auto-reassembles MP4):
   tools\blender\blender.exe -b --python blender_studio/render_episode.py -- --episode episodes/<slug> --mode final --beats B1,B3,B7B --no-physics-bake

   # Render clean 32-sample subtitle-free thumbnails:
   tools\blender\blender.exe -b --python blender_studio/render_episode.py -- --episode episodes/<slug> --mode thumb --no-physics-bake
   ```
   Verify final MP4 with `ffprobe` (`1080×1920`, `30/1` fps, `48000 Hz` stereo AAC, `< 180.0s`), watch final 1080p MP4 slices + inspect all thumbnails via `read_file`.
3. **Git Hygiene & Numbered Episode Archiving:**
   - Ensure large build caches (`build/**/frames_final/`, `build/**/frames_preview/`, `build/**/qa/`, `output/*.mp4`, `build/**/*.blend`) remain gitignored so commits stay lean and pushable.
   - Archive perfected, user-approved episodes into `published/0001_<topic>/`, `published/0002_<topic>/`, etc. Only push upstream when requested by the user.

---

## References
- Full Issue → Root Cause → Reusable Fix catalog (Audio, Blender Eevee Next, Rigging/Mocap, Mechanics & Comedy): [references/lessons-and-pitfalls.md](./references/lessons-and-pitfalls.md)
- Studio toolkit documentation: `blender_studio/README.md`
