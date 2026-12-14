# Blender 4.5 LTS Long-Term Studio Pipeline (`blender_studio/`)

100% local, free, GPU-accelerated (RTX 4080 + Eevee Next) production workflow for Episode 2/3+ high-budget anime 3D Educational YouTube Shorts.

## Reusable Studio Modules (`blender_studio/`)
- **`anime_shader.py`**: HoYoverse-style 2-tone cel shading (`upgrade_material_to_anime_cel`, `make_anime_cel_material`, `make_anime_pbr_material`, world-space `make_anime_marble_floor_material`, `setup_anime_compositor` with AgX + Fog Glow bloom + warm/cool grade). Automatically detects & hides MMD additive `.spa`/`+` black-helmet hair shells and hidden `alpha=0` weapons (`is_hidden_or_additive_mmd_material`), honors semi-transparent `mmd_material.alpha`, and classifies Japanese `髪`, Traditional `髮`, and Simplified `发` hair slots uniformly.
- **`scene_setup.py`**: Eevee Next SSRT anti-flicker clamping (`clamp_surface_indirect=2.5`, `clamp_volume_indirect=2.5`, `trace_max_roughness=0.32`), Makoto Shinkai painted-cloud sunlit world (`setup_sunlit_world`), `create_studio_camera`, `iter_action_fcurves` (Blender 4.5 slotted-action `channelbags` helper ensuring `cam.data.lens` gets `CONSTANT` cuts!), `keyframe_camera_shots`, and `set_hierarchy_visibility_keyframe`.
- **`character_rig.py`**: Official `.pmx` loader for the 31-character approved HoYo roster defined in `config.py` (`CHARACTER_ROSTER`, plus `hu_tao_barefoot`; permanently excluding `Barbara`, `Seele`, `Nicole`, `Zhao`, `Ukinami Yuzuha`) with automatic hidden/additive material masking, height-normalized `outfit_parts` toggles defaulting to `{"coattails": False, "cape": False}` (all `MASK` modifiers strictly before Solidify outlines), `equip_high_heels()` / `set_footwear()`, calibrated expressive anime `EXPRESSION_PRESETS` + `add_auto_blinks()`, and O(1) rigid-body unlinking.
- **`high_heels.py`**: Sculpted, rigged, toggleable anime stiletto pumps dynamically sampling median upper-sock UV across any HoYo model with zero seam gap and exact heel/ball/toe grounding contacts.
- **`mocap_retarget.py`**: Universal multi-format retargeter (`.bvh` CMU, **6,233 Bandai Namco Japanese actor BVHs**, **132 Ubisoft LAFAN1 BVHs** via End-Site-aware Maya/MotionBuilder X-axis rest-skeleton canonicalizer, VRM, `.vrma`, **Mixamo `.fbx`** with `src_arm.matrix_world` transform handling, `.glb`, SMPL `.npz`) + 12-Principles fluid composition (`bake_composed_character`), **Terrain-Adaptive Per-Foot 2-Bone Leg IK v3** (`terrain_adapt_feet=True`: zero-lag support-weighted pelvis tracking, incline stride/swing-arc moderation preventing high-knee marching, ankle-assisted stiletto swing lift, rest-conjugated uphill spine lean, velocity-gated `surface_vel_fn` moving-carrier locking, unconditional post-IK zero-penetration guard), analytic 2-bone Leg & Arm IK, Daniel Holden Quaternion Inertialization, anatomical ROM clamping, 3D scene BVH raycaster, crisp SO(3) springs, 5-point vertex sole contacts, and 16+ segment surface-colliding hair physics.
- **`mocap_library.py`**: Curated Tier-1 real optical mocap catalog (`MOCAP_CATALOG`, `load_catalog_clip()`), automatic native stride speed measurement (`measure_clip_walk_speed()`), and carrier-aware C1 true-root-motion boarding trajectories (`build_true_root_boarding_trajectory(..., carrier_start_x, incline_stride_scale)`) preserving real actor stride cadence with zero flat-floor pre-skating.
- **`video_mocap_bridge.py`**: Local AI Video-to-Mocap converter (**GVHMR** `hmr4d_results.pt` & **WHAM** `wham_output.pkl` -> studio SMPL `.npz`) + fast zero-Blender pre-flight motion quality inspector (`--inspect` with HIERARCHY leg-length BVH scale calibration & `--start-sec`/`--end-sec` slicing: flags >32° stair-marching slopes, root teleports, and vertical pops before opening Blender).
- **`generate_motion.py`**: Local 12 GB VRAM text-to-3D-motion CLI running flagship 1.0B `Tencent-Hunyuan/HY-Motion-1.0` via 3-stage sequential offloading (bespoke stunts only — NEVER for gentle ramp walks or iconic named dances).
- **`mech_primitives.py`**: Precision engineering toolkit—`smootherstep()` (C2 quintic), `integrate_monotonic_time()` (O(1) LUT coupled-kinematics driver), `check_wagon_wheel_aliasing()`, `TwoSprocketChainLoop` (exact even-link tangent solver), `create_precision_sprocket_mesh()` (semicircular roller-seat pockets), `create_figure8_chain_link_meshes()` (alternating figure-8 links + rollers + pins), and `create_swept_ribbon_mesh()`.
- **`scene_audit.py` & `audit_fluid_episode.py`**: Automated pre-render real-mesh + naturalness + NPC-behavior QA gate—`audit_timeline_and_captions()`, `audit_coplanar_overlaps()`, `audit_character_material_shaders()`, **`audit_full_scene_single_pass()`** (real evaluated character meshes vs real scene BVHTrees: L/R foot clip/float `<=2.2cm`, seated/lying pelvis float `<=4.2cm`, suspended midair foot hover, body/hair clips, volumetric obstacles **+ thin-wall/glass pass-through raycasts**, character-pair collisions, gait foot-slide & marching knee-lift `<=48°`, sky-staring head pitch `<=24°`, pose/root snaps, frozen statues, XY+3D calm-window NPC staring, non-hero solo-finale dancing), and `render_transition_strip()` + close-up diagnostic cameras at true 30fps.
- **`render_episode.py` & `hud_compositor.py`**: Lossless per-frame PNG sequence cache (`build/<slug>/frames_final/`), `--beats`, `--list-beats`, `--start-sec/--end-sec`, crash-resume (`--skip-existing`), `--assemble-only` (~25s remux), and clean em-dash-free Shorts ASS captions.
- **`build_audio_offline.py` / `qwen3_offline_worker.py` / `whisper_offline_align.py`**: 100% offline runner for the locked `kyoko_scottish_mkh416` voice (`Qwen3-TTS Full-ICL` + 45ms trailing fricative pad + `LavaEnhance2 48 kHz` + `MKH 416 EQ`) + `faster-whisper` alignment (`min_word_dur >= 0.08s`) + `116 BPM` SFX/music mix.

---

## Standard Episode 3+ Production Workflow

### 1. Script, Locked Narration & Automated Audio QA Gate
```powershell
python blender_studio/build_audio_offline.py --episode episodes/<slug>/episode.json --out-dir build/<slug>
python blender_studio/scene_audit.py --build-dir build/<slug>
```
*(Always verify `scene_audit.py` exits `0` and check objective audio metrics—duration, LUFS, peaks, silence/alignment—before animating; let the user audition audio by ear.)*

### 2. Author `episodes/<slug>/blender_scene.py`
Copy `blender_studio/templates/episode_scene_template.py` to `episodes/<slug>/blender_scene.py`. Define `SCENE_CUT_SECS`, `BEAT_IDS`, and `get_beats(timeline, fps)` for incremental `--beats` rendering, and use `keyframe_camera_shots()` for 1-frame `CONSTANT` hard cuts.

### 3. Mandatory Exhaustive Pre-Render Audit + Motion Video QA
Never rely on a handful of random stills! Before launching a full 1080p render:
```powershell
# A. Save .blend & render fast motion QA:
tools\blender\blender.exe -b --python blender_studio/render_episode.py -- --episode episodes/<slug> --mode qa --no-physics-bake --save-blend

# B. Automated coplanar Z-fighting / flicker scan across all visible meshes (must report 0 overlaps):
tools\blender\blender.exe -b build/<slug>/<slug>.blend --python blender_studio/scene_audit.py -- --coplanar-axes Y
```
Run `audit_character_every_frame()` across all active character frames for every beat, and inspect rendered 30fps QA motion clips (`build/<slug>/qa/`) directly via `read_file` before committing to 1080p.

### 4. Incremental `1080x1920 @ 30fps` Render, Single-Beat Updates & Instant Re-Assembly
```powershell
# Inspect beat ranges & PNG cache coverage (zero Blender launch required):
python blender_studio/render_episode.py --episode episodes/<slug> --mode final --list-beats

# Full 1080p render into build/<slug>/frames_final/ (auto-resumes if interrupted; skips cached frames):
tools\blender\blender.exe -b --python blender_studio/render_episode.py -- --episode episodes/<slug> --mode final --no-physics-bake --save-blend

# Re-render ONLY edited beats (skips invisible characters & untouched scenes, auto-reassembles full MP4):
tools\blender\blender.exe -b --python blender_studio/render_episode.py -- --episode episodes/<slug> --mode final --beats B1,B3,B7B --no-physics-bake

# Re-mux full 1080p MP4 from cached PNGs + updated audio/captions in ~25s (zero re-rendering!):
python blender_studio/render_episode.py --episode episodes/<slug> --mode final --assemble-only

# Render clean 32-sample thumbnails:
tools\blender\blender.exe -b --python blender_studio/render_episode.py -- --episode episodes/<slug> --mode thumb --no-physics-bake
```
Final MP4 lands at `output/<slug>_1080x1920.mp4` with crisp Shorts captions (0 em-dashes) and 48 kHz stereo audio.
