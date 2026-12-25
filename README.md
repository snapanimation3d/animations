# 3danim — Local 3D Educational Shorts Studio

100% free, local, zero-API-key production pipeline for vertical `1080x1920 @ 30fps` 3D educational YouTube Shorts featuring **Blender 4.5 LTS + Eevee Next** (Episode 2/3+ studio pipeline), real 120fps CMU + 30fps VRM mocap, HoYoverse-style 2-tone anime cel shading, and the locked **`kyoko_scottish_mkh416`** voice (`Qwen3-TTS Full-ICL` + `LavaEnhance2 48 kHz` + `MKH 416 EQ` + `faster-whisper` alignment + `116 BPM` soundtrack).

## Active Episodes
- **Episode 1 (`invented-bicycle`)**:
  - Source: `episodes/invented-bicycle/`
  - Archived final release: `published/0001_bicycle/`
  - Output: `output/how-you-accidentally-invented-the-modern-bicycle_male_1080x1920.mp4`
- **Episode 2 (`invented-escalator` & `invented-escalator-blender`)**:
  - Blender 4.5 LTS source: `episodes/invented-escalator-blender/`
  - Legacy Three.js source: `episodes/invented-escalator/`
  - Outputs: `output/how-escalators-fold-solid-stairs-flat_hybrid_v25_24fps_1080x1920.mp4` (final uploaded hybrid Unity master), `output/how-escalators-fold-solid-stairs-flat_fluid_v34_witness_24fps_1080x1920.mp4` (Blender witness render)

## Hybrid Blender → Unity 6 GPU Render Pipeline (`HYB1` — Primary for Ep 2 v25 & Ep 3+)
For the fast RTX 4080 Unity 6 URP 17 GPU rendering pipeline (`scripts/export_ep2_to_unity_hybrid.py` / `scripts/export_ep3_to_unity_hybrid.py` → `unity-anime-studio`), exact Windows `Start-Process -Wait` Unity batchmode flags, clean audio + approved Ep1-style tuned score rules, Ep 2 `v22–v25` pitfalls, QA gates, and YouTube packaging preferences, see:
- **`.agents/skills/kyoko3d-shorts/references/hybrid-unity-workflow.md`**
- **`C:\Users\MainUser\.gemini\antigravity\scratch\unity-anime-studio\README.md`**

## Blender 4.5 LTS Production Workflow (Bake / Standalone Eevee)
See `blender_studio/README.md` and `.agents/skills/kyoko3d-shorts/SKILL.md` for full workflow details and QA guardrails:

```powershell
# 1. Build locked offline TTS narration, Whisper alignment & 116 BPM soundtrack
python blender_studio/build_audio_offline.py --episode episodes/<slug>/episode.json --out-dir build/<slug>
python blender_studio/scene_audit.py --build-dir build/<slug>

# 2. Fast motion QA + .blend checkpoint + coplanar overlap scan
tools\blender\blender.exe -b --python blender_studio/render_episode.py -- --episode episodes/<slug> --mode qa --no-physics-bake --save-blend
tools\blender\blender.exe -b build/<slug>/<slug>.blend --python blender_studio/scene_audit.py -- --coplanar-axes Y

# 3. Incremental 1080x1920 @ 30fps render (per-frame PNG cache, --beats single-beat updates, --assemble-only remux)
tools\blender\blender.exe -b --python blender_studio/render_episode.py -- --episode episodes/<slug> --mode final --no-physics-bake --save-blend
tools\blender\blender.exe -b --python blender_studio/render_episode.py -- --episode episodes/<slug> --mode thumb --no-physics-bake
```
