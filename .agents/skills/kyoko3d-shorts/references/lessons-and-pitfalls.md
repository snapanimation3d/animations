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

### Issue: Zero-Duration Whisper Words (`30.68..30.68s`) & Clipped Trailing Fricatives (`/f/`)
- **Root cause:** (a) When Whisper assigns identical start timestamps to two consecutive words, naive overlap clamping sets `prev.end = cur.start`, collapsing the earlier word to `0.000s`; (b) applying a 15–18ms fade-out directly to the end of a TTS chunk attenuates final voiceless consonants (`"off"`, `"fast"`).
- **Reusable fix (`blender_studio/whisper_offline_align.py`, `qwen3_offline_worker.py`, `scene_audit.py`):** Enforce minimum word duration `>= 0.08s` after alignment, append a `45ms` trailing silence safety pad BEFORE edge fade-out, and fail `scene_audit.py` if any word has `< 35ms` duration.

### Issue: Windows FFmpeg `essentials_build` Errors & Slow BGM Tempo
- **Fix:** Avoid `resampler=soxr` on Windows FFmpeg (use plain `aresample=48000`). Keep BGM upbeat at **`116 BPM`** cleanly ducked under narration.

---

## 2. Blender 4.5 LTS Eevee Next Visuals, Shaders & Flicker Prevention

### Issue: Cheap Flat-Shaded / Muddy Gray Look vs. High-Budget Real Anime
- **Root cause:** Default Principled BSDF materials + gray ambient lighting make `.pmx` characters look like plastic toys and scenes look sterile.
- **Reusable fix (`blender_studio/anime_shader.py`, `scene_setup.py`):**
  - `upgrade_material_to_anime_cel()` builds a true 2-tone HoYoverse cel-shader (`Diffuse -> ShaderToRGB -> ColorRamp`) with warm coral-peach skin shadows, crisp Fresnel rim light, glowing eyes, and plum-brown `Solidify` outlines.
  - `setup_sunlit_world()` + `setup_anime_compositor()` deliver a painted Makoto Shinkai sky dome, golden key sun, cool sky rim, `AgX`, Fog Glow bloom, and warm/cool color grade.

### Issue: MMD `.spa`/`+` Additive Hair Shells Turning Hair Into Pitch-Black Helmets & Hidden `alpha=0` Weapons Rendering Opaque
- **Root cause:** Official Genshin/ZZZ `.pmx` models (Furina, Belle, Yoimiya, Burnice, Nicole, Anby, Ellen) include duplicate outer hair highlight shells (`髮+`, `髮sph+`, `sh.png`, `spa_h.png`, `sph+.png`) meant for MMD additive sphere overlays, hidden toggleable weapons (`武器` with `mmd_material.alpha = 0.00`), semi-transparent eye shadows (`目影`, `alpha = 0.20..0.30`), and Traditional Chinese `髮` (`U+9AEE`) / Simplified `发` (`U+53D1`) slot names. Converting additive black-background shells to opaque cel shaders turned hair solid pitch-black and revealed Burnice's hidden flamethrowers!
- **Reusable fix (`blender_studio/anime_shader.py`, `character_rig.py`, `scene_audit.py`):**
  - `is_hidden_or_additive_mmd_material()` detects `mmd_alpha <= 0.02`, additive `+`/`spa_`/`sph+`/`sh.` highlight shells, and missing-texture shadow overlays, masks them via `_mask_material_slot_indices()` strictly **before** `AnimeOutline` Solidify (zero black helmets, zero floating weapon outlines!), honors semi-transparent `mmd_material.alpha`, and classifies `髪`/`髮`/`发` uniformly.
  - Run `audit_character_material_shaders()` and visually inspect front+back lineups whenever staging any new `.pmx` model!

### Issue: Adjacent Floor Slabs Showing Mismatched Marble Tile Grout Lines
- **Root cause:** `make_anime_marble_floor_material()` drove `TexBrick` / `TexNoise` from object-local `TexCoord["Object"]`, causing seam discontinuities between separate floor slabs (`GF_Left`, `GF_Front`, `GF_Right`).
- **Reusable fix (`blender_studio/anime_shader.py`):** Drive procedural floor veins & tile grout from world-space `ShaderNodeNewGeometry["Position"]`.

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

### Issue: Ghost Outlines, Unscaled Coattail Cutoffs & Unmasked Capes/Coat Tails Across Mixed HoYo Cast
- **Root cause:** (a) Placing a `MASK` modifier *after* `Solidify` leaves floating ink outlines; (b) hardcoding unscaled `max_local_z = 0.875` breaks on taller/shorter rigs; (c) Furina's swallowtails (`裙摆`, `裙1/2/3`), Yoimiya's side coat flap (`衣摆`), and Silver Wolf's waist flap (`腰布`) used material names missing from initial coattail rules.
- **Reusable fix (`blender_studio/character_rig.py`):** Default `CharacterRig.load()` to `outfit_parts={"coattails": False, "cape": False}` (standing user standard!), compute height cutoffs via normalized `max_height_frac`, cover cross-game coattail/cape bone+material patterns, and insert all `MASK` modifiers strictly **before** `AnimeOutline` Solidify.

### Issue: Mid-Shot 1-Frame Pose Snaps, Ground-Mode Z Pops (`16.9cm`), Flared-Sleeve Clipping & Front-Shoe Riser Clipping
- **Root cause:** (a) Switching sub-phases in `eval_fn(t)` while resetting clip phase (`t - T_STOP`), changing speed multipliers, or dropping additive arm/torso offsets caused `29–68°` 1-frame snaps mid-shot; (b) instantaneously switching `ground_mode` from `"feet"` to `"fullbody"` caused a 16.9cm Z pop on fall onset; (c) flared anime kimono/coat sleeves exceeded the fixed `5.8cm` wrist contact radius during sprawls; (d) centering a split-leg stance on a narrow rigid escalator step pushed the front shoe `12cm` inside the next riser.
- **Reusable fix (`blender_studio/mocap_retarget.py`, `scene_audit.py`):**
  - Automatically measure rest-pose flared-sleeve wrist contact radii directly from `rig.mesh`.
  - Use `"ground_mode": "feet_to_fullbody"` + `fullbody_blend` + `max_z_step` when transitioning from standing into falls so Z elevation stays 100% smooth without penetration.
  - Keep clip phases, root X/yaw, and additive offsets strictly continuous across every sub-phase boundary (with `0.18–0.35s` crossfades), and run `audit_character_pose_snaps()` across ALL characters and ALL frames before 1080p render!

### Issue: Background Characters Feeling Robotic, Static, or Copy-Pasted
- **Root cause:** Reusing one straight-line `walk_casual` cycle across every background extra with identical shock/laugh reactions looks artificial compared to hero animation.
- **Reusable fix (`blender_studio/mocap_retarget.py` + episode scene design):** Give EVERY background character a distinct personality, purposeful real-world interaction (sitting on benches via probed `sit_idle2.bvh`, window-shopping storefronts, watching from glass balconies, conversing face-to-face, waving hello), matched locomotion speed (`walk_casual` `1.38 m/s` vs `walk_jaunty` `0.64 m/s`), varied VRM reaction clips (`disgust`/`fear2` sympathetic cringe, `disappointment` dry deadpan head-shake, `excitement2` chaotic glee, `amusement` mocking laugh + exact 3D `aim_character_look_and_point()`), and the exact same collision/snap/grounding audits as the hero!

### Issue: Weird Character/Camera Transitions & Blender 4.5 `lens` Zoom Drift Across Scene Cuts
- **Root cause:** (a) Default `BEZIER` interpolation across cuts causes whip-pans; (b) in Blender 4.5+ slotted Actions, `action.fcurves` skips non-OBJECT channelbags like `CAMERA` (`cam.data.lens`), silently leaving focal-length cuts on `BEZIER`!
- **Reusable fix (`blender_studio/scene_setup.py`, `character_rig.py`, `mocap_retarget.py`):** Always iterate F-curves via `iter_action_fcurves(action)` (`layers -> strips -> channelbags -> fcurves`), keyframe shots via `keyframe_camera_shots()`, toggle visibility via `set_hierarchy_visibility_keyframe()`, and pass `scene_cut_secs` into `bake_composed_character()`.

---

## 4. Precision 3D Mechanisms, Coupled Kinematics & Render Velocity

### Issue: Belt/Character Speed Disconnect, Sprocket Arc Phase Drift (`7.17mm`), Chain Occluding Wheels/Rails & Floating Machinery
- **Root causes:**
  1. Animating belt texture UV scroll at a different rate than character travel (`v_tex != v_char`) causes visible foot skating.
  2. Uniformly rescaling a multi-segment chain loop stretches circular sprocket arcs (`top_sp`, `bot_sp`), introducing multi-millimeter roller-to-valley drift (`7.17mm` on 18T sprockets!).
  3. Placing an oversized outboard chain (`r_end > r_wheel`) in front of smaller wheels from a level `-Y` camera completely hides the wheels AND parallel inner tracks (`0%` visible!), while sweeping guide rails along wheel axle centerlines skewers hubs.
  4. Leaving elevated machinery bedplates floating in mid-air or placing decorative palm planters next to columns creates glaring physical collisions.
- **Reusable fixes (`blender_studio/mech_primitives.py`, `scene_audit.py`):**
  - Drive every coupled part from ONE shared `integrate_monotonic_time(t, windows)` and exact radius/pitch math (`R = N * P / (2*pi)`).
  - Keep circular sprocket arc lengths **100% unscaled (`1.0x`, exact `R_SP * dtheta`)** and absorb loop-closure normalization ONLY on straight runs (`0.000mm` meshing!).
  - Offset wheel rails inward by `r_wheel + rail_half_h` so wheels roll cleanly ON TOP OF rails, size wheels unmistakably larger than chain link plates, shoot dual-track cutaway macros from elevated 3/4 angles, ground every machine bedplate with solid structural columns to `Z = 0`, and audit palm fronds/planters/inlays against columns & benches (`0` collisions!).
  - Use `smootherstep()` (C2 quintic), `create_precision_sprocket_mesh()`, `create_figure8_chain_link_meshes()`, `TwoSprocketChainLoop`, and `check_wagon_wheel_aliasing()`.
  - Enclose industrial undersides/pits solidly in wide side shots and audit every close-up for accidental duplicate hardware or clutter props.

### Issue: Re-Rendering the Whole 1080p Video After Fixing One Beat
- **Root cause:** Rendering directly to a monolithic MP4 forced 45–60 minute full re-renders whenever a single 5-second beat changed.
- **Reusable fix (`blender_studio/render_episode.py`):** True per-frame lossless PNG cache (`build/<slug>/frames_final/frame_XXXXX.png`) + `--beats B1,B3` range-scoped character baking (`render_ranges`) + auto-resume (`--skip-existing`) + `--assemble-only` (~25s MP4 remux without launching Blender!). Always keep `frames_final/` and `qa/` in `.gitignore`!

### Issue: Slow-Mo Character Motion, Airplane-Arm `Relax.vrma` Idles, Tacky 3D Pain FX & Repetitive Reaction Loops
- **Root causes:**
  1. Time-scaling mocap clips to `0.72x–0.88x`, pacing background walks at `0.45–0.56 m/s`, stretching falls to `1.65s`, and setting low follow-through spring frequencies (`12–20 rad/s`) made character motion feel syrupy and underwater.
  2. `Relax.vrma` is actually an arms-wide-out stretch (`L_arm_Y = +0.39`) and `hello.vrma` is a 15s overhead windmill—using them as standing idles caused characters to suddenly spread airplane arms.
  3. Applying bone-local FK/IK-solved grip angles through character-space `apply_additive_arm_rotations()` rotated arms in the wrong frame (shooting hands overhead instead of onto the target limb), and floating 3D pain-starburst props + 6s repeated hop loops looked cheap and repetitive.
  4. Pausing mechanisms (`scale=0.00`) and jump-cutting into tight macro views during mechanical explainers broke spatial orientation.
- **Reusable fixes (`blender_studio/mocap_retarget.py`, `qwen3_offline_worker.py`, Fluid Edition patterns):**
  - Keep `fluid_pass=True, living_motion=True` spring frequencies crisp (`_bone_fluid_omega`: `24–48 rad/s`, `waist` `38 rad/s`), play acting/idle clips at `1.00x–1.12x`, lock walks to real human stride speeds (`1.05–1.38 m/s`), and run falls at true `1.0x+` gravity speed (`~0.9–1.05s`).
  - Use `LookAround.vrma` (`L_arm_Y = [-0.95..-0.90]`) & `greeting.vrma` instead of `Relax.vrma` / `hello.vrma` for natural standing idles and polite waves.
  - Set IK-solved limb grips directly in bone-local quaternions (after deleting conflicting BVH upper-body/limb keys), verify real deformed foot mesh vertices against exact obstacle lip coordinates (`0 mm` slab clipping, flat feet centered inside one step tread), skip tacky floating 3D pain rings, and choreograph evolving multi-act physical comedy (e.g., shock freeze -> 2-yank tug-of-war -> 3 off-balance hops -> butt-plop seated toe-nursing).
  - Keep mechanical explainers continuously moving (`0.16x–0.56x`, ZERO `scale=0.00` pauses) in ONE pulled-back crane tour (`4.2–5.2 m` back, `28–30 mm` lens), and cap Qwen3-TTS `max_new_tokens` dynamically per chunk (`qwen3_offline_worker.py`) so EOS misses never stall generation.

---

## 5. Comedy Craft, Environmental Easter Eggs & QA Discipline

- **Comedy Voice:** Deadpan, biting, vulgar only when earned—modeled on **Episode 1 (`invented-bicycle`) + Cr1TiKaL + Philomena Cunk**. Avoid AI phrasing (*"Zero X, zero Y anywhere inside them"*, *"humanity"*, *"doesn't take a PhD"*), forced profanity, and flat openers.
- **Background Storefronts & Sight Gags:** Make environmental Easter eggs look like genuine, varied, tasteful real-world places with subtle dry thematic humor (e.g., `HINDSIGHT` Optical, `LEG DAY FITNESS` with a crooked taped `PERMANENTLY CLOSED` vinyl banner, `ROCK BOTTOM` Cafe, `SOFT LANDING`, `MEZZANINE CLINIC`, `PEARSON & COLE` Personal Injury Law)—NEVER repetitive dot-separated joke signs or brainrot memes.
- **Exhaustive Analysis Over Random Stills:** Inspecting 3–4 random frames WILL miss floating sits, hair clipping through ramps, and leg-into-leg hops. Always run `blender_studio/scene_audit.py` (audio/subtitle gate + static coplanar overlap scan + exhaustive every-frame evaluated-mesh character audit) AND watch continuous 30fps QA motion clips before launching final 1080p renders.
