# 3D Educational Shorts — Issue Log, Root Causes & Reusable Fixes

Permanent engineering knowledge base of **every real issue encountered across Episode 1 and Episode 2 (Blender 4.5 LTS)**, its exact root cause, and the **reusable fix / prevention guardrail** built into `blender_studio/` so future videos NEVER repeat the same mistake.

---

## 1. Voice, Audio Mastering & Whisper Subtitle Alignment

### Permanent Voice Architecture (`kyoko_scottish_mkh416`)
- **Failed paths (do not revisit):** Edge-TTS (synthetic cadence / mispronunciations), Kokoro-82M (grating mic harshness), Orpheus-3B (boxy echo / choppy pacing), Chatterbox (accent flattening + metallic harshness), and Qwen3-TTS `x_vector_only_mode=True` on synthetic refs (monotony over long scripts).
- **Locked pipeline (`assets/tts/voices/kyoko_scottish_mkh416.json` + `blender_studio/build_audio_offline.py`):**
  1. **Real 48 kHz studio human ref:** 3 liveliest OpenSLR-83 `scf_02484` clips joined with 28 ms real-breath crossfades (zero digital `0.0` splices) and natively pitch-lifted `+1.2` semitones.
  2. **Qwen3-TTS Full-ICL (`x_vector_only_mode=False`, `non_streaming_mode=True`, `batch_size=1`, `seed=2028`, `temperature=0.82`, `subtalker_temperature=0.76`, `top_p=0.94`, `top_k=50`, `repetition_penalty=1.02`, ZERO `silenceremove`):** Never strip silence/breaths from narration; trim script scope instead if near 180s.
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

### Issue: Floating Pelvis During Floor Sits / Ramp Slides in High Heels (`+8.5cm..+21.9cm`), "Invisible-Stool" Seated Lifts (`+31cm`) & Hovering Sneakers (`+22.9mm`)
- **Root cause:**
  1. During `sit_on_ground` or ramp slides in stilettos, rigid stiletto heel tips projected downward and acted as a fulcrum, causing the ground solver to jack the entire body & pelvis off the ground (`frame_00835.png`).
  2. On floor-seated poses solved under `ground_mode="fullbody"`, ANY foot hanging lower than the pelvis plane forces the grounder to lift the entire character until that hanging foot touches `Z_floor`, leaving the butt hovering ~30cm in mid-air like sitting on an invisible stool.
  3. Computing shoe sole bounds from the rectangular min/max AABB corners created imaginary contact points outside rounded sneaker toes, lifting walking characters `+22.9mm` off the floor.
- **Reusable fix (`blender_studio/mocap_retarget.py` + `high_heels.py`):**
  - Measure 5 sole contact points from **actual shoe/foot vertices** (`p_toe`, `p_heel`, `p_in`, `p_out`, `p_mid`) instead of empty rectangular bbox corners.
  - On floor-seated poses, stretch the resting leg flat along the floor plane (`左足: (-98, -22, 26), 左ひざ: (8, 0, 0)`) and fold any cradled leg horizontally across the lap so BOTH ankles stay at/above the pelvis plane (`WAIST_Z ≈ 0.17m` solidly flush with the floor, verified with `audit_character_every_frame()`).
  - On seated or sliding poses in heels, flex thighs/knees/ankles naturally so heels clear the slope/floor and the pelvis sits flush (`0` float frames verified across all frames by `audit_character_every_frame()`).
  - High heels (`blender_studio/high_heels.py`) reuse the character's original sock material + clean upper-sock UV, place the flat-shoe `MASK` modifier strictly **before** `AnimeOutline` Solidify (zero ghost outlines), and expose exact world heel/ball/toe contact points.

### Issue: Foot Sliding on Stationary Characters, Moving Ramps/Steps & Tug-of-War Yanks
- **Root cause:** Pure FK mocap playback (even on standing idles or upper-body acting) carries small hip/knee sway that drifts ankle world positions by 2–8cm across stationary floors, 30° ramps, or lean-back tugs.
- **Reusable fix (`blender_studio/mocap_retarget.py`):**
  - Built an analytic 2-bone Leg IK foot-pinning solver (`compute_pinned_ankle_quat()`, `snap_ankle_target_z()`, `solve_leg_ik()`) executed inside `bake_composed_character()` after follow-through springs.
  - Supports `pin_feet` (`"both" | "left" | "right"`), `pin_weight`, `pin_left_weight`, `pin_right_weight`, `pin_space` (`"carrier" | "world"`), `pin_align_slope`, `pin_left_world` / `pin_right_world`, `pin_left_is_toe` / `pin_right_is_toe`, and `pin_left_roll_deg` / `pin_right_roll_deg`.
  - Always latch carrier-relative anchors using raw smooth carrier coordinates `(rx_raw, ry_raw, rz_raw)` **before** `dz_corr` (so mocap knee bob never jitters the anchor), refine ankle target Z from actual footwear sole vertices, apply a small automatic pelvis drop when `reach_deficit > 0`, and re-evaluate `wmats` post-IK so hair physics and `out_tracks` stay 100% locked (`0.000mm` drift verified on 30° high-heel ramp rides and 14cm lean-back barefoot toe tugs).

### Issue: Ghost Outlines, Unscaled Coattail Cutoffs, Unmasked Capes & Excluded Cast
- **Root cause:** (a) Placing a `MASK` modifier *after* `Solidify` leaves floating ink outlines; (b) hardcoding unscaled `max_local_z = 0.875` breaks on taller/shorter rigs; (c) Furina's swallowtails (`裙摆`, `裙1/2/3`), Yoimiya's side coat flap (`衣摆`), and Silver Wolf's waist flap (`腰布`) used material names missing from initial coattail rules.
- **Reusable fix (`blender_studio/character_rig.py`, `config.py`):** Default `CharacterRig.load()` to `outfit_parts={"coattails": False, "cape": False}`, compute height cutoffs via normalized `max_height_frac`, cover cross-game coattail/cape bone+material patterns, and insert all `MASK` modifiers strictly **before** `AnimeOutline` Solidify. Pull background extras exclusively from the 31 approved characters in `blender_studio/config.py` (`CHARACTER_ROSTER`); never cast permanently excluded characters (`Barbara`, `Seele`, `Nicole`, `Zhao`, `Ukinami Yuzuha`).

### Issue: Mid-Shot 1-Frame Pose Snaps, Ground-Mode Z Pops (`16.9cm`), Flared-Sleeve Clipping & Front-Shoe Riser Clipping
- **Root cause:** (a) Switching sub-phases in `eval_fn(t)` while resetting clip phase (`t - T_STOP`), changing speed multipliers, or dropping additive arm/torso offsets caused `29–68°` 1-frame snaps mid-shot; (b) instantaneously switching `ground_mode` from `"feet"` to `"fullbody"` caused a 16.9cm Z pop on fall onset; (c) flared anime kimono/coat sleeves exceeded the fixed `5.8cm` wrist contact radius during sprawls; (d) centering a split-leg stance on a narrow rigid escalator step pushed the front shoe `12cm` inside the next riser.
- **Reusable fix (`blender_studio/mocap_retarget.py`, `scene_audit.py`):**
  - Automatically measure rest-pose flared-sleeve wrist contact radii directly from `rig.mesh`.
  - Use `"ground_mode": "feet_to_fullbody"` + `fullbody_blend` + `max_z_step` when transitioning from standing into falls so Z elevation stays 100% smooth without penetration.
  - Keep clip phases, root X/yaw, and additive offsets strictly continuous across every sub-phase boundary (with `0.18–0.35s` crossfades), and run `audit_character_pose_snaps()` across ALL characters and ALL frames before 1080p render!

### Issue: Background Characters Feeling Robotic, Static, Sliding, or Popping Out Mid-Shot
- **Root cause:** Reusing one straight-line `walk_casual` cycle across every background extra with identical shock/laugh reactions looks artificial; unpinned stationary feet drift slightly during upper-body idles; toggling background extras invisible during cutaway reveals pops them out of existence; and having everyone clap in unison feels generic.
- **Reusable fix (`blender_studio/mocap_retarget.py` + episode scene design):** Give EVERY background character a distinct personality, purposeful real-world interaction (sitting on benches via probed `sit_idle2.bvh`—never use `sit_idle2` on flat floors—window-shopping storefronts, watching from glass balconies, conversing face-to-face, waving hello), real CMU 120fps locomotion (`assets/animations/cmu/`: `walk_casual`, `walk_jaunty`, `balance_one_leg`, `banana_peel_slip`, `rug_pull_fall`, `stumble_walk`, `trip_fall_forward`, `hop_one_foot`, `sit_on_ground`, `get_up_from_floor`) paced at natural human stride speed (`1.2–1.4 m/s`, matching `walk_phase` to each clip's native speed: `walk_casual` `1.38 m/s`, `walk_jaunty` `0.64 m/s`), varied VRM reaction clips (`disgust`/`fear2` sympathetic cringe, `disappointment` dry deadpan head-shake, `excitement2` chaotic glee, `amusement` mocking laugh + exact 3D `aim_character_look_and_point()`), analytic foot-pinning IK (`pin_feet="both"|"left"|"right"`, `pin_space`, `pin_align_slope`) for zero stationary foot sliding, authentic celebratory dancing (not everyone clapping) for upbeat finales, and zero mid-shot character pop-outs during cutaways. Run the exact same collision/snap/grounding audits as the hero!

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

### Issue: Slow-Mo Character Motion, Airplane-Arm `Relax.vrma` / Overhead `Sleepy.vrma` Idles, Stiff Plank Falls, CMU Dive Crouch Wind-Ups, Cutaway Slab Clipping & Repetitive Reaction Loops
- **Root causes:**
  1. Time-scaling mocap clips to `0.72x–0.88x`, pacing background walks at `0.45–0.56 m/s`, stretching falls to `1.65s`, and setting low follow-through spring frequencies (`12–20 rad/s`) made character motion feel syrupy and underwater.
  2. `Relax.vrma` is actually an arms-wide-out stretch (`L_arm_Y = +0.39`), `hello.vrma` is a 15s overhead windmill, and `Sleepy.vrma` stretches the left arm wide overhead—using them near railings/walls causes weird gestures and clipping.
  3. Swapping `banana_peel_slip.bvh` for raw `rug_pull_fall.bvh` fixed 180° leg splits at the cost of a stiff, unfunny wooden-plank fall; meanwhile CMU `trip_fall_forward.bvh` begins with a stunt-actor crouch wind-up (`raw 2.55..2.85s`) and `+0.62m` upward trampoline jump (`raw 3.23s`).
  4. Applying bone-local FK/IK-solved grip angles through character-space `apply_additive_arm_rotations()` rotated arms in the wrong frame (shooting hands overhead instead of onto the target limb), and floating 3D pain-starburst props + 6s repeated hop loops looked cheap and repetitive.
  5. Pausing mechanisms (`scale=0.00`), framing flat perpendicular side views in 9:16, placing cutaway cameras past open bay bounds (`cam_x > bay_x1` clipping into floor slabs), or hiding finale dancers behind machinery trusses broke readability.
- **Reusable fixes (`blender_studio/mocap_retarget.py`, `qwen3_offline_worker.py`, Fluid Edition patterns):**
  - Keep `fluid_pass=True, living_motion=True` spring frequencies crisp (`_bone_fluid_omega`: `24–48 rad/s`, `waist` `38 rad/s`), play acting/idle clips at `1.00x–1.12x`, lock walks to real human stride speeds (`1.05–1.38 m/s`), and run falls at true `1.0x+` gravity speed (`~0.9–1.05s`).
  - Use `LookAround.vrma` (`L_arm_Y = [-0.95..-0.90]`), `Thinking.vrma`, `Surprised.vrma`, `Blush.vrma` & `greeting.vrma` instead of `Relax.vrma` / `hello.vrma` / near-railing `Sleepy.vrma`.
  - Keep slapstick falls lively and expressive: preserve `banana_peel_slip.bvh`'s energetic arm flailing & torso twist while clamping ONLY extreme upside-down hip roll (`hip.x >= -72°`) and thigh flexion (`[-66°, +18°]`) (`_clamp_slip_extremes`), paired with windmill anticipation, snappy impact bounce, and flailing slide. For CMU forward trips (`trip_fall_forward.bvh`), trim the stunt crouch (`clip_start_sec=2.85`), cap `hip_delta.z <= 0.02`, tuck reaching elbows slightly, and ground with `ground_mode="fullbody"`.
  - Set IK-solved limb grips directly in bone-local quaternions (after deleting conflicting BVH upper-body/limb keys), verify real deformed foot mesh vertices against exact obstacle lip coordinates (`0 mm` slab clipping, flat feet centered inside one step tread), skip tacky floating 3D pain rings, and choreograph evolving multi-act physical comedy (e.g., shock freeze -> 2-yank tug-of-war -> 2 distinct off-balance hops -> floor-flush seated toe-nursing + betrayed glare).
  - Keep mechanical explainers continuously moving (`0.16x–0.56x`, ZERO `scale=0.00` pauses) in ONE pulled-back dynamic diagonal/3/4 or orbiting crane tour (`4.2–5.2 m` back, `28–30 mm` lens—avoid flat perpendicular side views in 9:16), keep cutaway cameras strictly inside open cutaway void bounds (`cam_x < bay_x1`, `cam_z` above deck), stage wide finale dancers on unobstructed open foreground floors in front of large machinery, match injured-limb continuity accurately (never hop on the trapped foot), and cap Qwen3-TTS `max_new_tokens` dynamically per chunk (`qwen3_offline_worker.py`) so EOS misses never stall generation.

### Issue: Hand-Typed Euler Poses, Awkward Standing-to-Sit Crossfades (`-79°` Straddle Splits), Multi-Action T2M Distortion & Floating SMPL Hops
- **Root causes:**
  1. Hand-typing static full-body Euler poses (`_apply_act3_clutch_pose`, `_apply_act4_seated_nurse_pose`) and linearly crossfading standing-hop → floor-sit produced mid-air frog kicks, `-79°` wide-straddle splits, and wooden mannequin stillness.
  2. Cramming 4 distinct physical stunts into one 6s `HY-Motion-1.0-Lite` prompt caused hallucinated ballet starfish hops, superhero lunges, and half-kneel squats, while some generated hop seeds hovered `6–14cm` above ground (`L_Foot` median `+8.9cm`) or misinterpreted narrow prompts like `"clutching shin"`.
  3. Seated hair chains with excessive `0.185m` clearance floated stiffly above floors, while full head-whip roll during seated head turns threw pigtails horizontally.
- **Reusable fixes (`blender_studio/generate_motion.py`, `mocap_retarget.py`, `scene_audit.py`):**
  - **Ban hand-typed full-body Euler poses.** Use the universal importer in `mocap_retarget.py` supporting `.bvh` (CMU, 3,077 Bandai Namco anime clips, 77 LAFAN1 AAA clips, VRM), `.vrma`, `.fbx`, `.glb`, and SMPL `.npz` (`is_smpl` bone-mapping separation for `L_Shoulder` vs Mixamo `LeftShoulder`).
  - **Local 12 GB VRAM Flagship 1.0B Motion Generator (`blender_studio/generate_motion.py`):** 3-stage sequential VRAM offloading (4-bit NF4 Qwen3-8B ~5.8 GB → unload → CLIP ~0.8 GB → unload → 1.0B `HY-Motion-1.0` DiT ~3.8 GB → SMPL `.npz`). Keep prompts to **one simple physical action**, generate 2–3 seeds, verify `WoodenMesh` ground-truth `L_Foot`/`R_Foot` heights, and audition 12-tile Blender contact strips before wiring into a scene.
  - **Core engine safeguards:** Enable automatic contact-phase foot locking (`auto_foot_lock=True`), analytic 2-bone Arm IK (`pin_left_hand_bone`/`pin_right_hand_bone` via `upper_to_lower_rel` supporting MMD `腕捩` twist bones), Daniel Holden Quaternion Inertialization (`clip_id`, `inertialize_half_life`), anatomical joint ROM clamping (`enforce_rom=True`), 3D `BVHTree` surface raycasting (`make_bvh_surface_fn`), tapered hair-tip clearance (`0.085m` mid-chain, `0.135m` final 3 tuft bones) with seated head-whip damping (`1.0 - 0.72 * drape_w`), and **frame-synced anime hard cuts / smash-cuts** across drastic posture shifts.
  - **Biomechanical & High-FPS QA Gate:** Run `audit_character_biomechanics()` (straddle/ROM/foot-slide/frozen-mannequin/3D obstacle BVH) and inspect `render_transition_strip()` + 30fps video before every 1080p render.

### Issue: False "Clip-Free" Audits, Ramp Clipping (`-11.9cm`), Mixamo 90° Sideways Retarget, Broken X-Up BVH Libraries (6,365 Bandai/LAFAN1 Clips), Staircase Pelvis Stutter, Robotic Procedural Dances & Calm-Window NPC Staring
- **Root causes:**
  1. **Analytic vs. Real-Mesh Blind Spot:** Earlier audits tested character vertices against the same analytic `surface_z_fn` used by the grounder — passing even when the formula disagreed with real 3D meshes (`BeltSurface` vs `BeltBotApron` lip, rigid `StepBody_02` riser, `FountainBasin`, `MallBench`, `MallPalm_4_Box`) or when `drop_z` inside Leg IK unconditionally dropped pelvis Z during partial blends (`w_pin < 1.0`) or `auto_foot_lock` push-off without a post-IK zero-penetration clamp (`-11.9cm` ramp clip, `-6..-12cm` NPC floor clips).
  2. **Mixamo `.fbx` 90° Transform Bug:** Mixamo FBXs carry `+90° X` and `0.01` scale on `src_arm.matrix_world`; omitting `m_arm_w`/`q_arm_w` retargeted Mixamo clips 90° face-down.
  3. **Maya/MotionBuilder X-Up BVH Rest-Skeleton Bug:** All **6,233 Bandai Namco** and **132 Ubisoft LAFAN1** optical mocap BVHs store rest `OFFSET` bones horizontally along `±X` (`spine rest_dir.z ≈ 0`), causing naive `q_pose @ q_rest_inv` retargeting to pitch characters 90° face-down.
  4. **T2M Stair-Marching & Procedural Dance Stiffness:** Hand-authored procedural IK dances (Macarena) look robotic; `HY-Motion-1.0` confuses "walk up a 21° ramp" with **57° stair-climbing** (high-knee marching). Meanwhile, adapting flat walks to ramps with a foot-height-switching `z_g_tgt` created **+4..6.6 cm single-frame vertical staircase pelvis jumps** and overriding natural hip cadence (`0.65–1.25 m/s`) with constant `v * t` forced legs to stutter against `terrain_foot_latch`.
  5. **Background Cast Unnaturalness & 15fps QA Trap:** NPCs arrived early, stood still staring at the hero for 10+ seconds before any gag happened (and throughout calm Beat 2), and all 9 danced in a solo finale; `configure_eevee_studio(..., mode="qa")` silently reset `scene.render.fps = 15`, making 30fps QA clips play at 0.5x slow-motion.
- **Reusable fixes (`mocap_retarget.py`, `mocap_library.py`, `video_mocap_bridge.py`, `scene_audit.py`, `audit_fluid_episode.py`):**
  - **Universal Real-Optical-Mocap Support:** Multiply `src_arm.matrix_world` (`m_arm_w`, `q_arm_w`) into FBX/GLB retargeting (unlocks 2,500+ Mixamo clips including genuine `Macarena_Dance.fbx`) AND canonicalize Maya/MotionBuilder X-axis BVH rest skeletons automatically when `|spine_rest_dir.z| < 0.70` (unlocks all 6,233 Bandai Namco Japanese actor BVHs + 132 LAFAN1 BVHs!).
  - **Curated Library + True Root-Motion Boarding (`blender_studio/mocap_library.py`):** Use `load_catalog_clip()` (auto-measures native walk speed via `measure_clip_walk_speed()`) and `build_true_root_boarding_trajectory()` (integrates real per-frame mocap hip velocity with smooth C1 deceleration onto moving carriers).
  - **Terrain-Adaptive Leg IK v2 + Post-IK Clamp (`mocap_retarget.py`):** Track **continuous ramp pelvis height `surf_fn(rx, ry)`** with soft-knee cushion (eliminating staircase `drz` pops!), preserve real heel-strike/toe-off ankle roll tilted gently over the slope (`q_tilt @ q_fk_w`, eliminating flat-footed marching!), add natural uphill spine lean + eye-level head counter-pitch, guard `drop_z` against partial/releasing pins, and run an **unconditional post-IK `clamp_only` zero-penetration guard**.
  - **Video-to-Mocap Bridge & Pre-Flight Inspector (`blender_studio/video_mocap_bridge.py`):** Convert local RTX 4080 **GVHMR** (`hmr4d_results.pt`) or **WHAM** (`wham_output.pkl`) real-video captures directly into studio SMPL `.npz`, and run `--inspect` to catch >32° stair-climbing slopes or root spikes in 0.05s before opening Blender.
  - **Single-Pass Real-Mesh + Naturalness + Behavior Audit (`scene_audit.py`, `audit_fluid_episode.py`):** Always audit **real evaluated character meshes vs. real evaluated scene BVHTrees** across all 11 characters, gating on L/R foot clip/float, volumetric obstacles, pair collisions, gait foot-slide & marching knee-lift, frozen statues, calm-window NPC staring (`0`), and non-hero solo-finale dance (`0`). Always set `scene.render.fps = 30` AFTER `configure_eevee_studio(..., mode="qa")`, and inspect close-up side diagnostic cameras + high-fps strips via `read_file`.

### Issue: Subtle MMD FK-vs-Blender Sole Divergences (`-0.8..-4.0cm`), Chunky Sneaker Toe-Cap Push-Off Clips & Wide-Hat Seated Clips (`-7..-11cm`)
- **Root causes:**
  1. **MMD Waist-Cancel (`腰キャンセル.L/R`) Fighting FK Mocap:** Classic Tda/ZZZ/HoYo `.pmx` rigs (`Anby`, `Burnice`, `Amber`, `March 7th`, `Silver Wolf`) attach an active `mmd_additional_rotation` constraint (`-1.0 * rot(腰)`) onto `腰キャンセル.L/R` above `足.L/R`. When leg IK is disabled for FK mocap, `腰キャンセル` silently counter-rotates the legs whenever `腰` tilts, diverging Blender's evaluated ankles by `1.5–4.0cm` from `_FastFKSolver`!
  2. **Offset MMD D-Chain Knees (`ひざD` vs `ひざ`):** Some models (e.g., `Ellen`) offset the skinning knee `ひざD` by `~2cm` from the IK knee `ひざ`, causing `足首D` to drop `~1.2cm` below `足首` during walking knee bend.
  3. **Elevated Curved Toe-Caps & Wide Hats:** Sampling only `z < 2.4cm` sole vertices missed chunky sneaker front noses (`z = 2.5..6.8cm`) during push-off, and using a fixed `11.5cm` sphere on `頭` missed wide hats/ornaments (`Hu Tao`'s `帽_饰`) during reclined falls/slides.
- **Reusable fixes (`character_rig.py`, `mocap_retarget.py`):**
  - `CharacterRig.set_leg_ik_enabled(False)` automatically mutes `mmd_additional_rotation` on `腰キャンセル.L/R` alongside native leg `IK`/`LIMIT_ROTATION` (`0.00cm` FK-vs-Blender error on all 10 rigs!).
  - `_FastFKSolver` auto-detects offset D-chain legs (`|ひざD - ひざ| > 2mm`) and mirrors `足/ひざ/足首 -> 足D/ひざD/足首D` in exact rest-conjugated FK.
  - `_FastFKSolver` samples real 3D elevated toe-cap extremes (`z in [2.4, 7.2)cm`, zero hover when flat, zero dip on push-off) AND real 3D `頭`-weighted head+hat+crown-hair convex hull extremes into `body_contacts` (`0.0mm` hat/head clipping during slides/sprawls!).

### Issue: Sky-Staring NPCs (`+89.9°` Head Pitch), Thin Glass/Rail Pass-Throughs (58cm Shark Tail / 20cm Belt Rail), High-Knee Ramp Marching (`61°`), Hat-Brim Seesaw Floor Floats & Discontinuous Step Knee Snaps
- **Root causes:**
  1. **Non-Zero BVH `End Site` Rest-Basis Bug (`walk_normal_2`):** Most Bandai BVHs use `End Site OFFSET 0 0 0` (so Blender gives terminal bones a synthetic `+Z` rest axis), whereas `dataset-1_walk_normal_002.bvh` stores real non-zero `±X` `End Site` offsets on `Head`/`Hand_L`/`Hand_R`. Hardcoding `c_table["head"]` for zero-length bones pitched Ellen & Anby's heads **+87.5°..+89.9° straight into the sky**!
  2. **Thin-Wall / Glass Pass-Through Blind Spot (`2cm` glass vs `1.5cm` tolerance):** `obstacle_pen_tol_m = 0.015` exceeds half of a `2.0cm` glass panel (`BackGalleryGlass`), making volumetric penetration mathematically impossible to trigger even when Ellen's `1.28m` shark tail sliced `58cm` through glass or Hu Tao twisted `20cm` through `BeltRail_-1` during a slide!
  3. **Stiff Ramp Marching (`61°`), Stiletto Floor Scraping & Discontinuous Step Snaps:** In Terrain-Adaptive Leg IK v2, a `100ms` pelvis-Z lag + `-1.5cm` squat drop + unattenuated flat-walk `lift_s` stacked on top of a `+16cm` ramp rise forced `61°` thigh lifts, protruding 7.6cm stiletto heel tips triggered `lift_s=0` early during swing (`2.57 m/s` floor scrape), `"surface_vel_fn": None` caused backward belt skating, and passing a discontinuous stair-step `rigid_top_surface_fn` caused `+18cm` 1-frame target jumps (`59°/frame` knee snaps!).
  4. **Unrealistic Lying / Floor-Rest Floats:** Clamping `b1_1b_slip_butt_s77.npz` at `t=2.37s` balanced Hu Tao on her wide funeral hat brim (`waist_z = 29cm`, feet hovering `+39cm` in midair), while `-X` head pitch in Beat 3 sprawl drove her hat brim downward (lifting pelvis `+5.1cm` off marble) and bent knees suspended calves `+42.6cm` for 6s.
  5. **BVH Unit-Scale Bug in `video_mocap_bridge.py`:** Guessing centimeters from `med_y > 15` broke on Bandai (Z-up) and CMU (`0.0564 m/unit`), reporting `0.24 m/s` for a `1.43 m/s` walk!
- **Reusable fixes (`mocap_retarget.py`, `mocap_library.py`, `video_mocap_bridge.py`, `scene_audit.py`):**
  - **End-Site-Aware X-Axis BVH Canonicalizer (`mocap_retarget.py`):** Detect whether each terminal bone (`Head`, `Hand_L`, `Hand_R`) actually has a horizontal `±X` `End Site` (`abs(v_loc.x) > 0.7 * len`) vs Blender's `+Z` fallback before selecting its canonical rest basis (`walk_normal_2` head pitch: `+89.9°` -> `+4.2°` median!).
  - **Terrain-Adaptive Leg IK v3 + Carrier-Aware Boarding (`mocap_retarget.py`, `mocap_library.py`):** Engage `carrier_vx` & `incline_stride_scale` ONLY once the character reaches `carrier_start_x` (5-iter fixed-point solver), blend ankle elevation with sole clearance, use zero-lag support-weighted pelvis tracking + incline stride/swing attenuation (`max_walk_thigh_deg`: `61°` -> `<=48°`), rest-conjugate uphill spine lean, enforce velocity-gated `surface_vel_fn` stance locking, and always wrap stepped surfaces in a C1-smooth envelope!
  - **5 New Hard Gates in `audit_full_scene_single_pass()` (`scene_audit.py`):** (a) Core-to-extremes BVH raycast + thin-panel tolerance `min(tol, max(0.005, 0.35*min_dim))` catching 2cm glass/rail pass-throughs; (b) `max_sky_pitch_deg = 24.0` (`>=1.0s`); (c) `max_walk_thigh_deg = 48.0` marching gate; (d) `floor_rest_windows` pelvis-gap (`<=4.2cm`) + suspended midair foot hover (`>22cm` for `>=1.6s`); (e) tighter standing float (`<=2.2cm`) + XY/3D calm-stare gate respecting downward lap-gaze (`head_fwd.z <= -0.22`).
  - **HIERARCHY Leg-Length BVH Scale Calibration (`video_mocap_bridge.py`):** Parse exact `CHANNELS` columns & calibrate unit scale directly from HIERARCHY leg-bone `OFFSET` lengths (`0.85 / src_leg_len`), auto-skip frame-0 T-pose snaps, and support `--start-sec`/`--end-sec` slicing.

---

## 5. Comedy Craft, Environmental Easter Eggs & QA Discipline

- **Comedy Voice:** Deadpan, biting, vulgar only when earned—modeled on **Episode 1 (`invented-bicycle`) + Cr1TiKaL + Philomena Cunk**. Avoid AI phrasing (*"Zero X, zero Y anywhere inside them"*, *"humanity"*, *"doesn't take a PhD"*), forced profanity, and flat openers.
- **Background Storefronts & Sight Gags:** Make environmental Easter eggs look like genuine, varied, tasteful real-world places with subtle dry thematic humor (e.g., `HINDSIGHT` Optical, `LEG DAY FITNESS` with a crooked taped `PERMANENTLY CLOSED` vinyl banner, `ROCK BOTTOM` Cafe, `SOFT LANDING`, `MEZZANINE CLINIC`, `PEARSON & COLE` Personal Injury Law)—NEVER repetitive dot-separated joke signs or brainrot memes.
- **Exhaustive Analysis Over Random Stills:** Inspecting 3–4 random frames WILL miss floating sits, hair clipping through ramps, and leg-into-leg hops. Always run `blender_studio/scene_audit.py` (audio/subtitle gate + static coplanar overlap scan + exhaustive every-frame evaluated-mesh character audit) AND watch continuous 30fps QA motion clips before launching final 1080p renders.
