---
name: kyoko3d-shorts
description: >-
  Production standard, locked voice/audio pipeline, deadpan comedy writing rules,
  Blender 4.5 LTS Eevee Next anime look-dev, mocap acting, precision 3D mechanics,
  and automated QA gates for 1080x1920 vertical 3D educational YouTube Shorts in 3danim.
  Use whenever creating or revising any Short script, audio, 3D scene, animation,
  thumbnail, or render in 3danim.
---

# 3D Educational Shorts Production Skill (`3danim`)

End-to-end standard and reusable studio toolkit (`blender_studio/`) for any vertical `1080×1920` 3D educational Short in `3danim`. Consult [references/lessons-and-pitfalls.md](./references/lessons-and-pitfalls.md) for deep Issue → Root Cause → Reusable Fix details and `blender_studio/README.md` for module APIs.

---

## 1. Story, Pacing & Deadpan Comedy

- **Runtime & Depth:** Strictly **`< 180.0s`** (target **`2:20–2:50`**, ~`500–560` words). Go deep and crystal-clear on **2–3 core concepts** instead of rushing 5+. Never trim silence/breaths to fit 180s—trim scope instead.
- **Narrative Arc:** **Relatable Problem (physical slapstick) → Why the Naive Fix Fails → Step-by-Step 3D Mechanism (cause → link → effect) → Satisfying Payoff**.
- **Voice & Humor:** Adult-facing dry deadpan comedy blending **Episode 1** (`published/0001_bicycle/episode.json`), **Philomena Cunk** (earnest absurd framing), and **Cr1TiKaL** (blunt, biting observational wit). Write crisp flowing ~3-sentence beats with **one clear idea per sentence**. Casual swearing (*ass, hell, crap, shit, screw it*) is fine when earned—never forced or cringey. Use callbacks and grounded factual punchlines.
- **Bait-and-Switch Timing:** When introducing a hidden hazard after a fix, sell the calm *"problem solved"* setup visually and in narration right up to impact, then deadpan-explain the failure after it hits.
- **Banned Patterns:** AI clichés (*"How would you design X from scratch?"*, *"How you accidentally invented..."*, *"You've just built..."*, *"Zero X, zero Y anywhere inside them"*, *"three clever fixes"*, *"Let's fix both problems at once"*, *"doesn't take a PhD"*, *"humanity"*), flat openers (*"climbing stairs sucks"*), meme slang (*"X is a scam"*, *"yeet"*), try-hard similes, or spoken SFX (*"click click click"*).
- **Factual Honesty:** Fact-check every claim, year, proportion, and mechanism before TTS. Never exaggerate scale, mislabel a simplified model as the modern invention, or hand-wave *"automatically"* / *"somehow"*.
- **TTS Formatting:** Keep paragraphs **`< ~400 chars`** separated by `\n\n`. Use expressive prosodic punctuation (`...`, `:`, `—`, `?`) in `narration` (dashes are auto-stripped from subtitles); keep `beats[].anchor` and `sfx[].anchor` plain ASCII.

---

## 2. Locked Voice, Whisper Sync & Audio QA

- **Permanent Narrator (`kyoko_scottish_mkh416`):** Locked in `assets/tts/voices/kyoko_scottish_mkh416.json`. Always configure in `episodes/<slug>/episode.json`:
  ```json
  "voice": { "engine": "qwen3_clone", "name": "kyoko_scottish_mkh416", "seed": 2028 }
  ```
  Runs 100% offline: Qwen3-TTS Full-ICL (ZERO `silenceremove`) → `LavaEnhance2` 48 kHz → MKH 416 EQ (`-16 LUFS`) → `faster-whisper small.en` CUDA alignment (`±20 ms`, 0 em/en-dashes) → upbeat **`116 BPM`** score ducked under narration + Foley SFX.
- **Generate & Audit (BEFORE Animating):**
  ```powershell
  python blender_studio/build_audio_offline.py --episode episodes/<slug>/episode.json --out-dir build/<slug>
  python blender_studio/scene_audit.py --build-dir build/<slug>
  ```
- **Audio QA Gate:** `scene_audit.py` MUST exit `0` (`< 180.0s`, `0` em/en-dashes, `0` near-zero words `< 35ms`, `0` suspicious Whisper gaps). **Honesty rule:** `read_file` cannot hear audio—never claim to have listened to MP3/WAV files; report objective measurements (duration, LUFS, peaks, silence/alignment audit) and let the user audition by ear.

---

## 3. Real Anime Look-Dev, Precision Mechanics & 9:16 Cinematography

- **High-Budget Anime Look (`anime_shader.py`, `scene_setup.py`):** Genshin / Makoto Shinkai / Ufotable quality—never flat-shaded boxes, muddy gray Lambert, or plain white/gray/beige backgrounds. Use `upgrade_material_to_anime_cel()` (auto-masks MMD `.spa`/`+` hair shells and `alpha <= 0.02` hidden weapons strictly before Solidify outlines), world-space `make_anime_marble_floor_material()`, `setup_sunlit_world()`, `setup_anime_compositor()` (`AgX` + bloom), Eevee Next SSRT anti-flicker clamping, `BLENDED` glass (no raytrace refraction), and **`0` coplanar overlaps (`< 2.5mm`)**.
- **World & Easter Eggs:** Build vibrant sunlit environments with depth layers and subtle, classy, believable storefronts/sight gags—never dot-separated joke lists or brainrot memes. Verify 0 foliage/planter/inlay collisions.
- **Precision Coupled Mechanics (`mech_primitives.py`):**
  - Drive every coupled system (gears, belts, chains, shafts, wheels, steps) from **one shared `integrate_monotonic_time(t, windows)`** so linked parts never slip or desync.
  - Show real physical links and supports (bearings, axles, cables, springs, hinges, columns grounded to `Z = 0`), keep sprocket arcs **100% unscaled** (`< 1.0mm` roller-to-valley error), offset rails inward so wheels roll **on top of** rails, size wheels larger than chain plates, and check 30fps wagon-wheel aliasing.
- **9:16 Framing, Non-Pausing Tours & Continuity:**
  - **Never freeze/pause machinery (`scale=0.00`)** or jump-cut into disorienting hyper-zoom macros; keep parts gently moving (`0.16x–0.56x`) through continuous pulled-back tours (`~4.2–5.2 m`, `28–30 mm`).
  - **Avoid flat perpendicular side views** in 9:16 mechanical explainers—use dynamic diagonal/3/4 perspective and orbiting angles that fill the vertical frame, verifying cutaway cameras stay strictly inside open architectural voids (zero slab clipping).
  - **Never hide or pop background characters out of existence mid-shot** (e.g., when peeling cutaway panels), and place foreground dancers in open unobstructed zones in wide finale pullbacks (never occluded behind/under machinery trusses).
  - Use `keyframe_camera_shots()` and `set_hierarchy_visibility_keyframe()` (via `iter_action_fcurves()` for Blender 4.5 channelbags so `cam.data.lens` gets `CONSTANT` hard cuts).
- **Minimalist HUD:** NO slow-mo/playback status badges, NO obvious object labels (brief color-key labels only during intricate internal cutaways), and **0 em/en-dashes** in subtitles.

---

## 4. Cast, Outfits & Fluid Real-Time Character Acting

- **Hero & Approved Roster (`config.py`):**
  - **Hu Tao** (`hu_tao` / `hu_tao_barefoot`) is a silent comedic actor—**zero narration lip-sync**.
  - Choose background extras from the **31 approved HoYo characters** in `blender_studio/config.py` (`CHARACTER_ROSTER`). **Permanently excluded:** `Barbara`, `Seele`, `Nicole`, `Zhao`, `Ukinami Yuzuha`.
- **No Capes or Coat Tails (Hero AND Extras):** Always load with `outfit_parts={"coattails": False, "cape": False}` (default in `CharacterRig.load()`), keeping all `MASK` modifiers strictly **before** `AnimeOutline` Solidify. Visually verify front & back turnarounds of any newly staged character. Use `equip_high_heels()` / `set_footwear()` or outfit toggles when a gag calls for them.
- **Same Detail Standard & Realism for Background Cast:** Background characters must live natural independent lives that make real-world sense for the setting (strolling with varied Bandai optical mocap walks along real storefront promenades, pausing directly in front of shop windows—never pillars or blank wall seams—chatting coherently face-to-face without stacking behind each other in camera view, sitting naturally on benches looking down at handhelds, never performing nonsensical gestures like clapping at a closed store, and **NEVER staring into the sky**). They **MUST NEVER stand stationary staring at the hero before a crazy event actually happens** (especially during calm rides or finales). In **solo dance finales** (e.g., Hu Tao solo Macarena), ONLY the hero dances while all background NPCs go about their day naturally, and keep wide establishing finale framing so the hero's dance is a funny detail in the bustling world rather than a zoomed-in centered showcase.
- **Tiered Real-Human Motion Architecture (`mocap_library.py`, `mocap_retarget.py`, `video_mocap_bridge.py`, `generate_motion.py`):**
  - **Tier 1 (Default & Preferred — Real Optical Mocap):** Source ALL locomotion, dances, idles, and everyday acting from genuine studio optical mocap first via `load_catalog_clip()` in `blender_studio/mocap_library.py` (which auto-measures exact native walk speed via `measure_clip_walk_speed()`): **6,233 Bandai Namco Japanese actor `.bvh`** (`walk_feminine`, `walk_happy`, `walk_normal`, `walk_active`, `walk_proud`, etc.), **132 Ubisoft LAFAN1 `.bvh`** (both Maya/MotionBuilder X-axis rest skeletons now canonically retargeted in `mocap_retarget.py`), **Mixamo `.fbx`** (real iconic dances like `Macarena_Dance.fbx` with `src_arm.matrix_world` retargeting fix), native `.vrma`, VRM, and 120fps CMU `.bvh`.
  - **Tier 1B (Custom Real-Human Performances — Video-to-Mocap AI):** For custom real-human performances not in libraries, run local **GVHMR** or **WHAM** on reference video (RTX 4080, 100% free) and convert via `blender_studio/video_mocap_bridge.py` (`--from-gvhmr` / `--from-wham`) into studio SMPL `.npz`, plus `--inspect` pre-flight check before entering Blender.
  - **Tier 2 (Bespoke Stunts Only — Audited 1.0B `HY-Motion-1.0`):** Use `blender_studio/generate_motion.py` ONLY for bespoke comedic stunts unavailable in real optical mocap (one clear action per prompt, 2–3 seeds, pre-flight checked with `video_mocap_bridge.py --inspect`). **NEVER** use T2M for gentle ramp walks (confuses with 45°–57° stair-marching!) or named dances like Macarena (use real Mixamo optical mocap!).
  - **Tier 3 (Permanently Banned):** NEVER hand-type procedural IK dances or static full-body Euler poses.
  - **True Root-Motion Boarding & Continuous Terrain-Adaptive IK v3 (`terrain_adapt_feet=True` + `build_true_root_boarding_trajectory()`):** For walking onto slopes/ramps/moving belts, preserve the optical mocap actor's real per-frame hip cadence (`carrier_start_x`, `incline_stride_scale`, C1 velocity decay to `carrier_vx` with zero flat-floor pre-skating), pass real `surface_vel_fn` for velocity-gated stance locking (zero backward belt skating!), use zero-lag support-weighted pelvis tracking + incline stride/swing-arc moderation (keeping thigh lift `<= 48°` with zero 61° marching!), blend ankle elevation with sole clearance (so stiletto tips never scrape flat marble), preserve real heel-strike/toe-off ankle roll with rest-conjugated uphill spine lean, use smooth C1 terrain envelopes (never 18cm discontinuous step edges!), and enforce unconditional post-IK zero-penetration clamping (`0.0mm` clip).
  - **Zero slow-mo on characters:** Lock walks to measured native human stride speed (`load_catalog_clip` / `measure_clip_walk_speed`, ~`0.9–1.4 m/s`), play acting/idles at **`1.00x–1.12x`**, run falls at **`1.0x+` gravity**, use **Daniel Holden Inertialization (`clip_id`, `inertialize_half_life`)** across standing transitions, and use **frame-synced anime hard cuts** across drastic posture changes.
  - **Zero foot sliding & exact limb contacts:** Use `pin_feet` (`"both"|"left"|"right"`, `pin_space`, `pin_align_slope`, `pin_left_world`/`pin_right_world`, `pin_right_is_toe`) for stationary/carrier stances, analytic 2-bone Arm IK (`pin_left_hand_bone`/`pin_right_hand_bone`), and anatomical ROM clamping (`enforce_rom=True`). Avoid `auto_foot_lock=True` on smooth continuous Bandai/LAFAN1 true-root-motion strides where it can hitch.
  - **Safe standing `.vrma` idles:** Use `LookAround`, `Thinking`, `Surprised`, `Blush`, `Clapping`, `greeting`, `peace_sign`—NEVER `Relax.vrma` (airplane arms) or `hello.vrma` (15s overhead windmill), and avoid `Sleepy.vrma` near railings/walls.
- **Authentic Slapstick, Faces & Finales:**
  - **NO tacky floating 3D cartoon starburst/ring FX** for pain/impact, and **NO repetitive reaction loops** (e.g., 6s of identical hopping). Sell comedy through expressive `EXPRESSION_PRESETS` + `add_auto_blinks()` and evolving multi-act physical beats (shock freeze → tug-of-war yanks → 2–3 off-balance hops → butt-plop nursing toe).
  - **Expressive slapstick falls (never stiff planks):** Keep falls lively and entertaining (windmill arm anticipation, asymmetric kick-out without 180° splits, torso twist, impact bounce, frantic flailing during slides)—never swap in a rigid plank-like fall (e.g., raw `rug_pull_fall.bvh`) just to avoid clipping/splits; clamp only extreme hip-roll/thigh-pitch joints while preserving energetic motion, and trim stunt-actor crouch/jump wind-ups from dive clips (`trip_fall_forward.bvh`, `clip_start_sec=2.85`, cap `hip_delta.z <= 0.02`).
  - **Floor-flush seated poses under `fullbody` grounding:** Keep resting legs flat along the floor plane and folded legs horizontal across the lap—never let a foot hang below hip plane (which jacks the pelvis up onto an "invisible stool").
  - Match **injured-limb continuity** accurately (never hop on the trapped foot).
  - Keep feet planted flat inside a single step tread before hazards (never hovering, tiptoeing, straddling steps, or clipping slabs), apply IK-solved hand grips in bone-local space, match clip phases/roots across sub-phases (`0` non-cut snaps `> 24°`), never repeat the same hero celebratory pose twice, and use **authentic celebratory dancing** (not everyone clapping) for upbeat finales.

---

## 5. Automated QA Gate, Incremental Rendering & Archiving

Never rely on inspecting a few random stills. Run full-timeline quantitative audits + 30fps QA motion video review BEFORE 1080p production renders:

1. **Automated Pre-Render Real-Mesh + Naturalness Audits (`blender_studio/scene_audit.py`, `audit_fluid_episode.py`, `video_mocap_bridge.py`):**
   - `video_mocap_bridge.py --inspect <clip>`: pre-flight check every new `.npz`/`.bvh` (flags >32° stair-marching slopes, root teleports, vertical pops before opening Blender).
   - `audit_timeline_and_captions` (`< 180s`, 0 dashes, 0 `< 35ms` words, 0 Whisper gaps)
   - `audit_coplanar_overlaps` (0 overlaps `< 2.5mm`) + `audit_character_material_shaders` (0 `.spa`/`+` black-helmet shells)
   - **`audit_full_scene_single_pass()` (Mandatory — NEVER rely on analytic `surface_z_fn` alone!):** Evaluates **real deformed character meshes (L/R foot, body, hair, extra high heels)** against **real evaluated scene mesh BVHTrees** (`LobbyFloor`, `BeltSurface`, `BeltBotApron`, moving `Step*`, `UpperDeck`, solid obstacles) across ALL characters (hero + all NPCs), enforcing: 0 L/R foot clips (`<-6mm`), 0 standing floats (`>2.2cm`), 0 seated/floor-lying pelvis floats (`>4.2cm` in `floor_rest_windows`), 0 suspended midair rest foot hovers (`>22cm` for `>=1.6s`), 0 body/hair clips, 0 volumetric obstacle hits **plus thin-wall/glass pass-through raycasts (`>3cm` overshoot)**, 0 character-pair collisions (`<44cm`), 0 pose/root teleports, 0 frozen-statue spans (`>=2.2s`), **0 marching knee-lift hits (`>48°`)**, **0 sky-staring NPC head-pitch hits (`>24°` for `>=1.0s`)**, 0 calm-window XY+3D NPC staring violations (respecting downward lap-gaze on handhelds), and 0 non-hero finale dancers. Verify hero/key acting beats at `--step 1` before 1080p!
   - Inspect close-up diagnostic cameras (e.g. side ramp close-up), high-fps transition strips (`render_transition_strip()`), AND true-30fps QA MP4 clips (explicitly set `scene.render.fps = 30` AFTER `configure_eevee_studio(..., mode="qa")`!) directly via `read_file` BEFORE any 1080p render.
2. **Incremental `1080×1920 @ 30fps` GPU Render (`blender_studio/render_episode.py`):**
   ```powershell
   python blender_studio/render_episode.py --episode episodes/<slug> --mode final --list-beats
   tools\blender\blender.exe -b --python blender_studio/render_episode.py -- --episode episodes/<slug> --mode final --no-physics-bake --save-blend
   tools\blender\blender.exe -b --python blender_studio/render_episode.py -- --episode episodes/<slug> --mode final --beats B1,B3,B7B --no-physics-bake
   python blender_studio/render_episode.py --episode episodes/<slug> --mode final --assemble-only
   tools\blender\blender.exe -b --python blender_studio/render_episode.py -- --episode episodes/<slug> --mode thumb --no-physics-bake
   ```
   Verify final MP4 with `ffprobe` (`1080×1920`, `30/1` fps, `48000 Hz` stereo AAC, `< 180.0s`) and inspect final MP4 slices + thumbnails via `read_file`.
3. **Git Hygiene & Archiving:** Keep build caches (`frames_final/`, `frames_preview/`, `qa/`, `output/*.mp4`, `*.blend`) gitignored. Commit clean local checkpoints (never push unless requested). Archive user-approved releases to `published/0001_<topic>/`, `published/0002_<topic>/`, etc.

---

## References
- **Hybrid Blender → Unity 6 URP 17 GPU Render Runbook (Ep 2 v25 / Ep 3+ primary pipeline):** [references/hybrid-unity-workflow.md](./references/hybrid-unity-workflow.md)
- Engineering Issue Log & Reusable Fixes: [references/lessons-and-pitfalls.md](./references/lessons-and-pitfalls.md)
- Studio Toolkit API & Workflows: `blender_studio/README.md`
