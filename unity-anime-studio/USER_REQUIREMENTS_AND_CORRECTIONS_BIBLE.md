# User Requirements, Taste & Corrections Bible (Distilled from All 208 User Messages)

> **READ THIS COMPLETELY BEFORE TOUCHING ANOTHER SHADER, CAMERA, RIG, OR RENDER.**
> Every single item below is a real requirement or explicit correction the user gave across 208 messages in the main Episode 2 thread (`ffebb5f8-aa22-4e2c-8d27-fbb4f046cd55`). The user inspects every frame closely and immediately catches cheap 3D shading, missing outlines, clipping, floating, flat expressions, dead crowds, bad feet, and bad framing.

---

## 0. Audit of Current Unity Previews (`output/ep2_previews/ep2_previews_sheet.jpg` vs `output/ref_ep2/ref_ep2_sheet.jpg`)

Comparing Unity's first preview sheet directly against Blender `v34` (`ref_ep2_sheet.jpg`) reveals **major regressions** that violate the user's explicit requirements — Unity MUST look **better** than `ref_ep2_sheet.jpg`, never worse:

1. **Missing crisp dark 2D ink outlines everywhere (`p1`–`p7`)**: Characters have soft 3D game-engine shading with NO thick dark *Attack on Titan Season 1*–style outlines (`ref_ep2` has crisp dark outlines + flat cel lighting that immediately reads as 2D anime).
2. **Washed-out grey-blue plastic mall environment**: Floors look like dull grey/blue-grey tiles and backgrounds are dark/empty instead of *Love, Death & Robots: The Witness* rich neon-noir contrast (warm glossy amber-red reflective floor tiles, glowing neon signage, vivid painted textures, crisp bokeh, dense layered storefronts).
3. **Empty, dead background crowd (`p2`, `p3`, `p7`)**: Only 1–2 stiff characters standing in the background instead of a genuinely busy 40+ character mall with natural strolling lanes, window shoppers, escalator riders, and lively reactions.
4. **`p2_b1_lobby_21.5s` (Beat 1 Lobby Fall)**: Hu Tao has a happy/derpy open-mouth grin while fallen, arm/hand clipping near her skirt/thigh, and almost empty lobby behind her (no laughing crowd reactions).
5. **`p3_b3_faceplant_41.5s` (Beat 3 Faceplant)**: Hu Tao's head and hair are **clipping straight into the floor**, her body is folded in an awkward crouch instead of flat faceplanted with natural floor-draped hair, her face is completely hidden, and the 2 NPCs in back are standing stiffly instead of Furina laughing + March 7th worried leaning in with lip-sync.
6. **`p4_b5_cutaway_56.0s` (Beat 5 Cutaway)**: Rider boots look awkward/floating near step edge, gold/cyan rails look flat/plastic with no crisp stylized edges or metallic highlight, and structural scaffolding/truss isn't clearly supporting the steps & rails.
7. **`p5_b7a_barefoot_92.75s` (Beat 7A Barefoot)**: **Severe regression of 20 rounds of foot fixes** — blocky/long unnatural feet with zero arch, jagged/pixelated shading lines on shins, NO dark outline, **COMPLETELY MISSING matte red toenails**, and her toe isn't even caught in the floor-edge gap (she's hovering awkwardly mid-air).
8. **`p6_b7a_pain_97.5s` (Beat 7A Seated Pain)**: **Hu Tao is smiling/peaceful instead of visibly in agony**, camera is pulled too far back showing bare feet at the bottom edge (user explicitly said *"the feet should not be the focus of the shot, stay closer to her thighs and face"*), Burnice is half cut off on the left edge, and hands/arms look awkward near her skirt.
9. **`p7_b8_dance_120.0s` (Beat 8 Dance)**: Sleeves blocking her face, closed-eye/derpy face, soft 3D shading with no outlines, camera not a crisp low wallpaper angle, and dead empty background.
10. **Missing karaoke word-enlarging subtitles**: User explicitly requires subtitles that enlarge the currently spoken word (`_captions.ass` style, matching Episode 1 and `ref_ep2_sheet.jpg`).

---

## 1. Visual Style, Frame Rate Cadence & Rendering Non-Negotiables

### 1A. Exact Frame-Rate Cadence (Sony Imageworks / *KPop Demon Hunters* / *Spider-Verse* Style)
- **Master export video frame rate: `24 fps`** (NOT 30 fps, NOT 60 fps!).
- **On-1s (`24 fps`) for Camera, Escalators & Character Root Motion**:
  - Camera movement, escalator belt/steps, background lighting/particles, and each character's **world root position & yaw** stay smooth at **`24 fps` ON 1s** so characters NEVER shudder or rubber-band against a moving camera or moving escalator.
- **Stepped On-2s (`12 fps`) for Character Body & Limb Poses** (see exact Blender implementation in `C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\blender_studio\mocap_retarget.py` lines 4265–4298):
  - All normal character animation (especially the **Beat 1 opening walk**, escalator rides, idle/acting, seated pain, and Macarena dance) MUST hold/step bone rotations cleanly **ON 2s (`12 fps` inside the `24 fps` timeline)** so it has genuine hand-drawn 2D anime punch — NOT smooth, floaty 30/60fps CGI!
  - *(Note: the user specifically rejected Beat 1's opening walk when it looked "too high fps" — stepped 12fps on 2s is mandatory for the 2D anime feel!)*
- **Dynamic Drop to On-1s (`24 fps`) ONLY on Explosive High-Speed Action**:
  - Only fast falls, rapid trips, or explosive spins (`root speed > 2.2 m/s`, `vertical speed > 0.85 m/s`, `yaw > 125°/s`, `pitch > 100°/s`) switch to `24 fps` ON 1s so rapid impacts stay crisp and readable.
  - Hard camera cuts always snap cleanly on 1 frame with zero motion-blur/blend smear across cuts.

### 1B. Exact 3-Part Visual Style Fusion
1. **Characters — True 2D Anime + *Attack on Titan Season 1* Bold Dark Ink Outlines**:
   - Characters MUST look 100% like flat-lit, hand-drawn 2D anime — **ZERO soft 3D Lambert/Phong gradients on skin or clothing!**
   - Flat crisp 2-tone cel shading (bright clean anime lit tone + subtle warm peach shadow on skin — NEVER grey/muddy/zombie shadows), clean **SDF face shadow map** so noses/cheeks NEVER cast ugly 3D shadows, and crisp neon-colored Fresnel rim highlights.
   - **Bold dark ink outlines (*Attack on Titan Season 1* style)**: `~3.6 mm` world-space crisp dark ink outline on body, limbs, hair, socks, and clothing; tapered thinner (`~0.42×`) on delicate fingers, bare toes/feet, and face silhouette; **disabled (`0.0`) on face interior / eyes / mouth** so smiles and close-ups stay razor-clean.
   - **Isolate characters from destructive post-FX** (equivalent to our Blender `CharMask` Shader AOV): bloom, chromatic aberration, film grain, and DoF bokeh MUST NEVER blur, double, or grey-out characters' faces!
2. **World & Lighting — *Love, Death & Robots* S01E03 *"The Witness"* (Alberto Mielgo)**:
   - Reference clip: `https://www.youtube.com/watch?v=kwCyMdGsEU0` (also inspect our Blender implementation in `blender_studio/witness_textures.py`, `blender_studio/scene_setup.py`, and `blender_studio/hud_compositor.py`).
   - **Deep moody dark-noir contrast against vivid neon light** (dark night sky/ceiling & rich shadows contrasted with glowing magenta, cyan, gold, and warm amber neon signs + glossy warm amber-red reflective mall marble tiles — NEVER washed-out bright lighting, NEVER flat grey-blue plastic!).
   - Painterly, high-detail stylized textures on every surface, subtle organic handheld camera breathing drift (`~8 mm` float, zero jitter), tasteful cinematic bokeh on distant city/mall lights (keeping Hu Tao razor-sharp, `f/3.2–4.0` equivalent DoF), and subtle neon bloom.
3. **Framing & Energy — *KPop Demon Hunters* / Wallpaper-Grade Cinematography**:
   - Every single frame must look like someone's wallpaper: bold low angles, dramatic leading lines, close-ups on legs/heels/thighs, vivid neon contrast, and crisp 12fps-on-2s anime motion punch.

- **Keep looks modular**: Keep stylized looks selectable/cleanly separated, never overwriting prior versions.
- **Zero visual bugs**:
  - **Faces**: Clean SDF face shadow maps ONLY — ZERO grey/zombie nose or cheek shadows, ZERO chin-lifted "double chin" angles, ZERO pouting/bored/derpy expressions, ZERO blurry/doubled face post-process artifacts.
  - **Hands**: Clean, crisp, ZERO dark spots/smudges, ZERO unnatural bends or self-clipping.
  - **Bare feet (Beat 7A)**: Slender, delicate, anatomically natural shape; visible **foot arch**; **heel extending back naturally**; **no broken/unnaturally bent ankles**; clean unbroken **dark ink outline** with ZERO stray lines cutting across the feet; **matte (NOT glossy)** natural-sized realistic **red toenails** with **ZERO toe-through-nail clipping**. (You can export the already user-approved sculpted bare feet mesh directly from `C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\build\invented-escalator-blender-fluid\fluid_30fps.blend` rather than using raw unedited game-rip feet!)
  - **Props & Textures**: Zero flickering textures, zero upside-down caution signs, zero weird white circles or cyan reflection boxes on the floor, zero camera-blocking black walls/panels.
  - **Lighting**: All light on the escalator top, showcased step, and electric motor must feel like it comes from **natural scenery light sources** — never pitch black, never blown-out/blurry artificial spotlights.

---

## 2. Cinematography & Framing ("Every Single Frame Must Look Like Someone's Wallpaper")

- **Wallpaper rule**: Every single shot must be screenshot-worthy, stylized, dynamic, and intentionally composed. No generic wide/flat "explainer" camera angles.
- **Close, low-angle legs/feet/thighs framing**: The user explicitly and repeatedly asked for MORE angles zoomed close on Hu Tao's legs, feet, thighs, and ramp/escalator lines, staying zoomed in longer.
- **Beat-by-Beat Camera & Action Rules (MUST match `master_audio.wav` exact cues!)**:
  1. **Beat 1 (0.00–24.70s) — 1896 Sloped Rubber Belt Fail**:
     - Start zoomed close on her legs/high heels walking up onto the sloped belt (`0.42s, 0.96s, 1.54s, 2.08s, 2.67s, 3.17s`), using a **lower/stepped 2D anime frame-rate feel** on the opening walk (not overly floaty high-fps; natural posture — NOT marching, NOT leaning back on flat ground, ZERO foot clipping into ramp).
     - Stay zoomed in on her legs & ramp longer (no big black blockage at 0:03, don't aim too high at 0:06, complete rich mall background behind her).
     - Do NOT wave hands awkwardly before the slip. Follow **very closely** right behind/beside her as her feet fly out (`18.10s`), slam onto the belt (`18.60s`), slide down (real physics — NEVER floating above belt/floor, hair must drape naturally and NOT prop her up like a solid block!), and slam onto the marble lobby floor (`20.42s`).
     - **Lobby Payoff (`20.42s–24.70s`)**: Very close, low camera right by her thighs/body showing fallen Hu Tao (clear non-derpy expression, ZERO arm clipping) with reacting/laughing lobby shoppers clearly visible behind her (and shoppers must NOT turn around *before* she falls!).
  2. **Beats 2–3 (24.70–46.00s) — Rigid Metal Stairs & 2F Faceplant**:
     - Hard cut (`24.70s`) to a **low angle lined up directly behind her body/legs** climbing the rigid stairs (NOT awkward off-center, NO unnatural zoom-in at 33s).
     - **Gold top rail above the wheel MUST be visible**; front glass wall must be cleanly see-through the whole shot (never blocking Hu Tao, never abruptly popping out).
     - One continuous shot into the trip — the trip happens FIRST (`38.96s` step-off, `39.38s` trip), keeping the jagged step gap in frame so you clearly see WHY she tripped, then natural real-speed faceplant (NOT slow-motion!) onto 2F tile (`40.00s` hands/knees -> `40.16s` torso/face slam).
     - **2F Floor Payoff (`40.16s–46.00s`)**: Low-right close-up on the ground looking slightly up, keeping Hu Tao close in foreground (natural floor-draped hair with real physics and **ZERO sudden hair jump**) with **solid opaque** reacting NPCs clearly visible — **Furina laughing** and **March 7th leaning in worried with visible lip-sync** matching `"うわあ、思いっきり転んだね…大丈夫かな？"`.
  3. **Beats 4–6C (46.00–85.42s) — Side-Panel Cutaway & Real Escalator Mechanism**:
     - Hard cut (`46.00s`) to busy mall side reveal -> glass side panel peels away (`49.22s`). Nothing under the escalator may suddenly vanish when the panel peels off, and **background characters must NOT disappear**!
     - **Do NOT pause the escalator** during the explanation; slow-mo must keep escalator riders **millimeter-grounded on the steps with ZERO floating**.
     - Show **realistic structural truss/scaffolding** holding the stairs and rails up, **gold drive-chain wheels AND cyan offset guide wheels BOTH visibly TURNING** (not static!), clearly showing how both wheel sets attach to the steps on separate offset rails and keep steps locked upside down on the return track (no useless broken exploded view where rails separate from wheels).
     - **Top motor & wrap-around**: Clear, naturally lit, non-blurry angle showing the entire top wrap-around where stairs fold flat and wrap around the drive sprocket pulled by the electric motor (not too zoomed in, not too far away, not too quick/jarring).
  4. **Beat 7A (85.42–99.04s) — Barefoot Bait-and-Switch Toe Pinch & Hop**:
     - Hard cut (`85.42s`). One continuous flow — NO sudden jump into scene at 1:25, NO sudden jerk before `"right up until"`.
     - Feet firmly planted on steps while riding (no repetitive look-around idle loop!). Narration `"right up until"` comes **AFTER** her bare right big toe visibly catches under the floor-edge lip at **`92.75s`** (synced dead-on to knuckle crunch + Vine Boom).
     - Hold zoomed on her caught foot long enough (~0.8s) so you clearly see the toe wedged under the lip (body must NOT go stiff/weird, NO ugly pain starburst) -> cut/pan to shocked face -> yanks free (`94.67s`) -> **KEEP CONSISTENT CAMERA CLOSENESS** (NO awkward zoom-out for hopping then zoom-in for fall!) following her smoothly through **4 natural one-leg hops EXCLUSIVELY on her HEALTHY LEFT FOOT** (`94.92s, 95.29s, 95.71s, 96.04s` — injured right leg must NOT kick cartoonishly high and she must NOT bounce on the injured foot!) -> smooth, non-buggy, non-floaty drop to sit on the floor (`96.65s`).
     - **Seated Pain Shot (`96.65s–99.04s`)**: Low, close camera with **Hu Tao as the clear focus — close to her thighs & face** (feet NOT the focus of the shot!), **genuine sustained pain expression & body motion** (NEVER snapping from screaming to a blank/smiling face!), **ZERO arm-through-leg clipping**, with **Burnice & Amber laughing clearly framed on the LEFT side of the frame**.
  5. **Beats 7B–8 (99.04–126.24s) — 1921 Steel Comb Plate & 2F Dance Finale**:
     - Hard cut (`99.04s`) to **static straight-on camera from the top of the escalator**, aligned with Hu Tao, zoomed in on her legs/feet approaching the comb plate -> feet glide smoothly onto comb teeth and **stop sliding once fully on the solid plate** (`113.92s, 114.42s, 114.92s` exit steps).
     - **One continuous transition** (ZERO jarring cut where ground disappears or background characters pop in!) into **ONLY Hu Tao dancing the Macarena** at the top of the escalator (`116.26s–126.24s`, steps at `117.08, 117.54, 118.17, 123.46, 123.79, 124.38, 125.38, 125.67s`).
     - **Do NOT zoom out wide to show the side of the escalator** — stay close to her body/legs at the top with creative, low, wallpaper-grade camera angles! Other mall characters continue going about their day naturally (NOT all clapping, NOT standing frozen staring). Clean, cute, non-derpy face (ZERO double-chin tilt, ZERO sleeves blocking face).

---

## 3. Busy, Realistic Mall Crowd Rules

- **Volume**: Needs **many, many background characters** (40+ across 1F & 2F) so the mall genuinely feels busy and alive.
- **Appearance**: All NPCs must be **solid & opaque** (never ghosty/transparent), cleanly styled in the exact same 2D anime outline look, avoiding capes/coat-tails that clip horribly.
- **Behavior & Physics**:
  - Natural walking speeds (NEVER slow-motion walking!).
  - Distinct natural mall behaviors (window shopping, chatting in pairs, strolling in non-overlapping one-way lanes, riding escalators when appropriate).
  - **ZERO standing still idly staring at Hu Tao** or staring into the sky or stopping in front of benches for no reason.
  - **ZERO teleporting, ZERO popping in/out of thin air mid-shot, ZERO mid-screen wrapping** (only wrap off-camera behind solid walls; visibility changes ONLY on hard camera cuts!).
  - **ZERO colliding/clipping through each other** and **ZERO repetitive back-and-forth pacing**.
  - **ZERO reacting before an event happens** — reactions trigger ONLY after Hu Tao actually falls/gets hurt, with believable lip-sync/laughter matching the audio!

---

## 4. Audio, Script & Subtitle Rules

- **Audio**: Reuse our already-approved, frame-verified `C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\build\invented-escalator-blender-fluid\master_audio.wav` directly!
  - **No music** — pure immersive mall environment foley + narration + reactions.
  - **No pumping whoosh SFX**, no cheesy transition whooshes, no fake gasps, no cave echo, natural acoustic shifts on every hard camera cut.
  - **100% Japanese female background chatter** (no English chatter, no male background voices) with **varied ages (early-20s AND mid-20s/early-30s)** + natural adult & 20s women laughing + the single trimmed distant off-screen `"OH SHIT!"` (no `"a rat"`) on Beat 3 + knuckle crunch + Vine Boom on Beat 7A.
  - Every single visual footstep, trip, belt hit, lobby slam, 2F faceplant, toe catch, bare hop, sit-drop, and NPC speech/laugh MUST hit the exact timestamps in `foley_cues_f1.json`, `foley_cues_f1516.json`, and `master_audio.wav` (±20 ms).
- **Subtitles**: Burn in karaoke word-enlarging captions (`_captions.ass` from `build/invented-escalator-blender-fluid/_captions.ass`) that enlarge the currently spoken word cleanly.
- **Script / Humor (for future episodes too)**: Deadpan, biting, vulgar-without-being-cringey comedy (Cr1TiKaL / Philomena Cunk style) — ZERO AI-sounding phrasing (`"Only problem:"`, `"Zero hinges, zero folding panels"`, `"Luckily, the fix doesn't take a PhD"`), concise punchy pacing, show the comedic failure FIRST before explaining the flaw.

---

## 5. Workflow & Quality-Control Rules (Non-Negotiable)

1. **100% FREE & COMPLETELY AUTOMATED**: No paid Unity plugins/assets, fully driven by scripts/CLI so episodes are reproducible end-to-end.
2. **Don't throw away solved assets**: Reuse our already-solved Blender scene geometry/props/textures/sculpted bare feet (`fluid_30fps.blend`), exact camera framing (`ref_ep2_sheet.jpg` / `blender_scene_fluid.py`), and `master_audio.wav` — Unity's job is to **elevate** them with true 2D anime shaders (crisp dark outlines + SDF face shadows), Sakura Rabbit–level real-time hair/cloth physics, clean human mocap, and 20–30× faster rendering!
3. **Self-audit ruthlessly BEFORE showing previews**: Always open every rendered preview image yourself and check side-by-side against `ref_ep2_sheet.jpg` for outlines, face shadows, expressions, bare feet/toenails, clipping, floating, crowd density, lighting, and wallpaper framing. Never claim "clip-free" or "fixed" without visually verifying!
4. **Show fast previews as soon as they finish and get approval before full renders**: Optimize render speed for YouTube-ready quality without wasting hours on broken animations. Never overwrite prior exported video files.
