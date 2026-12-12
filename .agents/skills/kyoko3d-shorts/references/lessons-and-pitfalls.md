# 3D Educational Shorts — Issue Log, Root Causes & Reusable Fixes

Permanent engineering knowledge base of **every real issue encountered across Episode 1 and Episode 2 (Blender 4.5 LTS)**, its exact root cause, and the **reusable fix / prevention guardrail** built into `blender_studio/` so future videos NEVER repeat the same mistake.

---

## 1. Voice, Audio Mastering & Whisper Subtitle Alignment

### Permanent Voice Architecture (`kyoko_scottish_mkh416`)
- **Failed paths (do not revisit):** Edge-TTS (synthetic cadence / mispronunciations), Kokoro-82M (grating mic harshness), Orpheus-3B (boxy echo / choppy pacing), Chatterbox (accent flattening + metallic harshness), and Qwen3-TTS `x_vector_only_mode=True` on synthetic refs (monotony over long scripts).
- **Locked pipeline (`assets/tts/voices/kyoko_scottish_mkh416.json` + `blender_studio/build_audio_offline.py`):**
  1. **Real 48 kHz studio human ref:** 3 liveliest OpenSLR-83 `scf_02484` clips joined with 28 ms real-breath crossfades (zero digital `0.0` splices) and natively pitch-lifted `+1.2` semitones.
  2. **Qwen3-TTS Full-ICL (`x_vector_only_mode=False`, `non_streaming_mode=True`, `batch_size=1`, ZERO `silenceremove`):** Never strip silence/breaths from narration; trim script scope instead if near 180s.
  3. **48 kHz Neural Super-Resolution (`LavaEnhance2`, `cutoff=11000`) + MKH 416 Broadcast Condenser EQ:** Carves `-2.5 dB @ 250 Hz`, controls sibilance (`-3.0 dB @ 6.4 kHz`, `-1.8 dB @ 8.6 kHz`, `deesser=i=0.58:m=0.68:f=0.55:s=o`), leaves `2.8–5 kHz` clarity open, adds `+2.0 dB @ 12 kHz` studio air (`-16 LUFS`).
  4. **Offline HF Cache Runners (`blender_studio/build_audio_offline.py`, `qwen3_offline_worker.py`, `whisper_offline_align.py`):** Run 100% offline against local HuggingFace snapshots so network/sandbox boundaries never break TTS or alignment.

### Issue: Whisper `initial_prompt` Skipping Opening Words
- **Root cause:** Passing `script_text[:220]` into `faster-whisper`'s `initial_prompt` tricks Whisper into thinking those opening words were already spoken prior to `t=0`, dropping 10+ seconds of opening captions.
- **Reusable fix:** Always set `condition_on_previous_text=False` with a generic style prompt (`"Clear spoken Scottish English narration with natural punctuation."`), and run `python blender_studio/scene_audit.py --build-dir build/<slug>` to assert `0` suspicious opening/mid gaps.

### Issue: Em-Dashes (`—`) & En-Dashes (`–`) Appearing in On-Screen Subtitles
- **Root cause:** Dashes used for TTS cadence leaked into `captions.srt` and ASS subtitles.
- **Reusable fix:** Strip `[—–]+` in `build_caption_chunks` AND `blender_studio/hud_compositor.py`, and enforce `em_dash_count == 0` / `en_dash_count == 0` via `blender_studio/scene_audit.py`.

### Issue: Windows FFmpeg `essentials_build` Errors & Slow BGM Tempo
- **Fix:** Avoid `resampler=soxr` on Windows FFmpeg (use plain `aresample=48000`). Keep BGM upbeat at **`116 BPM`** cleanly ducked under narration.

---

## 2. Blender 4.5 LTS Eevee Next Visuals, Shaders & Flicker Prevention

### Issue: Cheap Flat-Shaded / Muddy Gray Look vs. High-Budget Real Anime
- **Root cause:** Default Principled BSDF materials + gray ambient lighting make `.pmx` characters look like plastic toys and scenes look sterile.
- **Reusable fix (`blender_studio/anime_shader.py`, `scene_setup.py`):**
  - `upgrade_material_to_anime_cel()` builds a true 2-tone HoYoverse cel-shader (`Diffuse -> ShaderToRGB -> ColorRamp`) with warm coral-peach skin shadows, crisp Fresnel rim light, glowing eyes, and plum-brown `Solidify` outlines.
  - `setup_sunlit_world()` + `setup_anime_compositor()` deliver a painted Makoto Shinkai sky dome, golden key sun, cool sky rim, `AgX`, Fog Glow bloom, and warm/cool color grade.

### Issue: Missing `.spa` Sphere Maps Turning Imported Characters Hot Magenta
- **Root cause:** Some MMD `.pmx` models (e.g., `belle/铃.pmx`) reference missing `.spa` sphere textures; Blender renders missing textures hot magenta.
- **Reusable fix (`blender_studio/anime_shader.py`):** `upgrade_material_to_anime_cel()` extracts only verified Base Color textures and ignores `.spa` overlays cleanly.

### Issue: Background Flicker, Z-Fighting (`t = 5s`) & Dithered Glass Shimmer
- **Root cause:** (a) Coplanar faces (`< 2.5mm` apart) on architectural walls, pilasters, storefront headers, crossbars, and sunbeams fought in the depth buffer; (b) Eevee Next raytraced refraction + unclamped indirect bounces caused temporal specular shimmer.
- **Reusable fix:**
  - `blender_studio/scene_setup.py`: Clamps Eevee Next indirect lighting (`clamp_surface_indirect=2.5`, `clamp_volume_indirect=2.5`, `trace_max_roughness=0.32`).
  - Glass panels use `surface_render_method = "BLENDED"` with `use_raytrace_refraction = False` and minimal specular coat.
  - `blender_studio/scene_audit.py`: Run `audit_coplanar_overlaps(axes=("Y",))` (or `("X","Y","Z")`) on every architectural environment until **`0` coplanar overlaps (`< 2.5mm`)** remain!

### Issue: `bpy.ops.rigidbody.object_remove()` Hanging for 5+ Minutes
- **Root cause:** Calling Blender's `bpy.ops.rigidbody.object_remove()` inside a Python loop triggers O(N²) depsgraph rebuilds when stripping MMD physics from background extras.
- **Reusable fix (`blender_studio/character_rig.py`):** Unlink rigid bodies directly from `scene.rigidbody_world.collection.objects` in O(1) time.

---

## 3. Character Rigging, Real Mocap, Contact Grounding & Hair Physics

### Issue: Twisted Torsos & Backwards Arms When Retargeting BVH to HoYo `.pmx` Rigs
- **Root cause:** HoYo `.pmx` models order spine bones non-alphabetically (`腰 -> 上半身 -> 上半身3 -> 上半身2 -> 首 -> 頭`), and 4-bone MMD arm chains contain twist bones (`腕捩`/`手捩`) that break naive 2-bone IK.
- **Reusable fix (`blender_studio/mocap_retarget.py`):** `_resolve_spine_chain()` resolves the true spine chain by topological bone depth, aligns T-pose arms -> A-pose and splayed CMU rest legs -> vertical legs in pure X-Z planes, enforces shortest-path quaternion continuity (zero 360° limb flips), and uses full-body FK composition (`bake_composed_character`) with Blender 4.5 Action Slots natively bound.

### Issue: Hair, Pigtails, Hat Ribbons & Sleeves Clipping Through Ramps/Floors (`-68.8cm`!)
- **Root cause:** (a) Secondary hair bone discovery stopped at 6 bones, missing 16-bone twin pigtails (`后发3_0_1.L/R`) and hat/chest ribbons (`帽带`, `帽流苏`, `带`); (b) secondary spring physics had no 3D world-space surface collision check against `surface_z_fn`; (c) fixed clearance margins ignored the real volumetric thickness of thick anime pigtails around their bone centerline (`~7–10cm` vertex envelope); (d) hand/body contact specs checked wrist centers rather than fingertips/palms/sleeves.
- **Reusable fix (`blender_studio/mocap_retarget.py` + `scene_audit.py`):**
  - Discover full-length (16+ segment) hair, bangs, hat ribbon, tassel, and belt chains dynamically per rig and compute each bone's **dynamic volumetric bounding radius directly from rest-pose vertex weights** (universal across any thick hair, ribbon, cape, or hat mesh!).
  - After grounding the root, run a **2-pass segment-by-segment 3D world-space surface deflection solver** against `surface_z_fn(x, y)` using each bone's measured mesh radius so hair/ribbons drape naturally over flat floors AND steep 30° slopes without piercing them.
  - Use calibrated full-body + wrist-sleeve + fingertip contact spheres, and verify with `audit_character_every_frame()` across ALL frames (not random stills!).

### Issue: Floating Pelvis During Floor Sits / Ramp Slides in High Heels (`+8.5cm..+21.9cm`) & Hovering Sneakers (`+22.9mm`)
- **Root cause:**
  1. During `sit_on_ground` or ramp slides in stilettos, rigid stiletto heel tips projected downward and acted as a fulcrum, causing the ground solver to jack the entire body & pelvis off the ground (`frame_00835.png`).
  2. Computing shoe sole bounds from the rectangular min/max AABB corners created imaginary contact points outside rounded sneaker toes, lifting walking characters `+22.9mm` off the floor.
- **Reusable fix (`blender_studio/mocap_retarget.py` + `high_heels.py`):**
  - Measure 5 sole contact points from **actual shoe/foot vertices** (`p_toe`, `p_heel`, `p_in`, `p_out`, `p_mid`) instead of empty rectangular bbox corners.
  - On seated or sliding poses in heels, flex thighs/knees/ankles naturally so heels clear the slope/floor and the pelvis sits flush (`0` float frames verified across all frames by `audit_character_every_frame()`).
  - High heels (`blender_studio/high_heels.py`) reuse the character's original sock material + clean upper-sock UV, place the flat-shoe `MASK` modifier strictly **before** `AnimeOutline` Solidify (zero ghost outlines), and expose exact world heel/ball/toe contact points.

### Issue: Ghost Outlines When Hiding Coattails / Capes / Props
- **Root cause:** Placing a `MASK` modifier *after* the `Solidify` outline modifier hides the mesh faces while leaving floating black ink outlines behind.
- **Reusable fix (`blender_studio/character_rig.py`, `high_heels.py`):** Always insert/move every `MASK` modifier strictly **before** `AnimeOutline` Solidify.

### Issue: Background Characters Looking / Pointing Slightly Off-Target
- **Root cause:** Hand-guessing Euler head/arm angles misses moving slapstick targets in 3D space.
- **Reusable fix (`blender_studio/mocap_retarget.py`):** Use `aim_character_look_and_point()` (analytic 3D head/neck gaze + shoulder/elbow pointing solver verified to `< 4°` gaze/arm error) paired with extended-index `"point_right"` / `"point_left"` hand poses and upgraded `EXPRESSION_PRESETS` (`mock_laugh`, `agony_wince`, `gasp_shock`, `dizzy`).

### Issue: Weird Character/Camera Transitions Across Scene Cuts
- **Root cause:** Default `BEZIER` interpolation across editorial cut boundaries causes cameras to whip-pan and characters/props to slide across the set for 1–2 frames.
- **Reusable fix (`blender_studio/scene_setup.py`, `mocap_retarget.py`):**
  - Always keyframe shots via `keyframe_camera_shots()` (automatically forces `CONSTANT` on the final frame of each shot and smooth `BEZIER` inside each shot).
  - Always toggle visibility via `set_hierarchy_visibility_keyframe()` (`CONSTANT`) and pass `scene_cut_secs` into `bake_composed_character()`.

---

## 4. Precision 3D Mechanisms, Coupled Kinematics & Render Velocity

### Issue: Belt/Character Speed Disconnect, Chain-Sprocket Clipping & Top Turnaround Clipping
- **Root causes:**
  1. Animating belt texture UV scroll at a different rate than character travel (`v_tex != v_char`) causes visible foot skating.
  2. Crude box-link chains or naive sprocket teeth clip visibly in macro cutaways; non-even chain link counts break alternating inner/outer plate closure; C1 cubic transitions cause angular velocity kinks around sprockets.
  3. Unenclosed truss side views expose return steps clipping into the lobby floor.
- **Reusable fixes (`blender_studio/mech_primitives.py`):**
  - Drive every coupled part (belt UV offset, rollers, sprockets, chains, steps, gears) from ONE shared `integrate_monotonic_time(t, windows)` and exact radius/pitch math (`R = N * P / (2*pi)`).
  - Use `smootherstep()` (C2 quintic) for cam-guided rollovers so 1st & 2nd derivatives vanish smoothly.
  - Use `create_precision_sprocket_mesh()` (true semicircular roller-seat pockets `r_seat = roller_r + 0.0022`) + `create_figure8_chain_link_meshes()` (alternating figure-8 plates straddling `±Y` with 2.8mm tooth clearance + cylindrical rollers + pins) + `TwoSprocketChainLoop` (exact even-link bisection solver).
  - Check periodic rotation/translation speeds with `check_wagon_wheel_aliasing()` (stay `< 0.50` pitches/frame or inside `0.28–0.42` forward at 30fps).
  - Enclose industrial undersides/pits solidly in wide side shots and audit every close-up for accidental duplicate hardware (e.g., two air valves on one wheel) or clutter props (coins/shoelaces).

### Issue: Re-Rendering the Whole 1080p Video After Fixing One Beat
- **Root cause:** Rendering directly to a monolithic MP4 forced 45–60 minute full re-renders whenever a single 5-second beat changed.
- **Reusable fix (`blender_studio/render_episode.py`):** True per-frame lossless PNG cache (`build/<slug>/frames_final/frame_XXXXX.png`) + `--beats B1,B3` range-scoped character baking (`render_ranges`) + auto-resume (`--skip-existing`) + `--assemble-only` (~25s MP4 remux without launching Blender!). Always keep `frames_final/` and `qa/` in `.gitignore`!

---

## 5. Comedy Craft, Environmental Easter Eggs & QA Discipline

- **Comedy Voice:** Deadpan, biting, vulgar only when earned—modeled on **Episode 1 (`invented-bicycle`) + Cr1TiKaL + Philomena Cunk**. Avoid AI phrasing (*"Zero X, zero Y anywhere inside them"*, *"humanity"*, *"doesn't take a PhD"*), forced profanity, and flat openers.
- **Background Storefronts & Sight Gags:** Make environmental Easter eggs look like genuine, varied, tasteful real-world places with subtle dry thematic humor (e.g., `HINDSIGHT` Optical, `LEG DAY FITNESS` with a crooked taped `PERMANENTLY CLOSED` vinyl banner, `ROCK BOTTOM` Cafe, `SOFT LANDING`, `MEZZANINE CLINIC`, `PEARSON & COLE` Personal Injury Law)—NEVER repetitive dot-separated joke signs or brainrot memes.
- **Exhaustive Analysis Over Random Stills:** Inspecting 3–4 random frames WILL miss floating sits, hair clipping through ramps, and leg-into-leg hops. Always run `blender_studio/scene_audit.py` (audio/subtitle gate + static coplanar overlap scan + exhaustive every-frame evaluated-mesh character audit) AND watch continuous 30fps QA motion clips before launching final 1080p renders.
