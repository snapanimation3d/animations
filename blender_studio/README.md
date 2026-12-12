# Blender 4.5 LTS Long-Term Studio Pipeline (`blender_studio/`)

100% local, free, GPU-accelerated (RTX 4080 + Eevee Next) production workflow for Episode 2/3+ high-budget anime 3D Educational YouTube Shorts.

## Reusable Studio Modules (`blender_studio/`)
- **`anime_shader.py`**: HoYoverse-style 2-tone cel shading (`upgrade_material_to_anime_cel`, `make_anime_cel_material`, `make_anime_pbr_material`, `make_anime_marble_floor_material`, `setup_anime_compositor` with AgX + Fog Glow bloom + warm/cool grade). Ignores missing `.spa` sphere maps cleanly.
- **`scene_setup.py`**: Eevee Next SSRT anti-flicker clamping (`clamp_surface_indirect=2.5`, `clamp_volume_indirect=2.5`, `trace_max_roughness=0.32`), Makoto Shinkai painted-cloud sunlit world (`setup_sunlit_world`), `create_studio_camera`, `keyframe_camera_shots` (automatic 1-frame `CONSTANT` hard cuts + smooth `BEZIER` in-shot motion), and `set_hierarchy_visibility_keyframe`.
- **`character_rig.py`**: Official `.pmx` loader with non-destructive `outfit_parts` toggles (`MASK` strictly before Solidify outlines), `equip_high_heels()` / `set_footwear()`, calibrated expressive anime `EXPRESSION_PRESETS` + `add_auto_blinks()`, and O(1) rigid-body unlinking.
- **`high_heels.py`**: Sculpted, rigged, toggleable anime stiletto pumps reusing the character's exact sock material & UV with zero seam gap and exact heel/ball/toe grounding contacts.
- **`mocap_retarget.py`**: Full-body 120fps CMU + 30fps VRM mocap composition (`bake_composed_character`), HoYo topological spine depth resolution (`腰 -> 上半身 -> 上半身3 -> 上半身2 -> 首 -> 頭`), shortest-path quaternion continuity, actual-vertex 5-point sole contacts, calibrated full-body/hand contact radii, 16+ segment world-space surface-colliding hair/ribbon physics, `aim_character_look_and_point()` exact 3D gaze/pointing solver, and `frame_ranges` range-scoped baking.
- **`mech_primitives.py`**: Precision engineering toolkit—`smootherstep()` (C2 quintic), `integrate_monotonic_time()` (O(1) LUT coupled-kinematics driver), `check_wagon_wheel_aliasing()`, `TwoSprocketChainLoop` (exact even-link tangent solver), `create_precision_sprocket_mesh()` (semicircular roller-seat pockets), `create_figure8_chain_link_meshes()` (alternating figure-8 links + rollers + pins), and `create_swept_ribbon_mesh()`.
- **`scene_audit.py`**: Automated pre-render QA gate—`audit_timeline_and_captions()` (`< 180s`, `0` em/en-dashes, `0` suspicious Whisper gaps), `audit_coplanar_overlaps()` (`0` Z-fighting overlaps `< 2.5mm`), and `audit_character_every_frame()` (exhaustive per-frame evaluated-mesh hair/body/shoe clipping & pelvis float detector).
- **`render_episode.py` & `hud_compositor.py`**: Lossless per-frame PNG sequence cache (`build/<slug>/frames_final/`), `--beats`, `--list-beats`, `--start-sec/--end-sec`, crash-resume (`--skip-existing`), `--assemble-only` (~25s remux), and clean em-dash-free Shorts ASS captions.
- **`build_audio_offline.py` / `qwen3_offline_worker.py` / `whisper_offline_align.py`**: 100% offline runner for the locked `kyoko_scottish_mkh416` voice (`Qwen3-TTS Full-ICL` + `LavaEnhance2 48 kHz` + `MKH 416 EQ`) + `faster-whisper` alignment + `116 BPM` SFX/music mix.

---

## Standard Episode 3+ Production Workflow

### 1. Script, Locked Narration & Automated Audio QA Gate
```powershell
python blender_studio/build_audio_offline.py --episode episodes/<slug>/episode.json --out-dir build/<slug>
python blender_studio/scene_audit.py --build-dir build/<slug>
```
*(Always verify `scene_audit.py` exits `0` AND listen end-to-end to `master_audio.wav` before animating.)*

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
