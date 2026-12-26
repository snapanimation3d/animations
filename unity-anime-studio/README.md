# Unity Anime Studio (`unity-anime-studio`)

100% free, completely automated, Sakura Rabbit-inspired anime 3D video pipeline built on **Unity 6.0 LTS (`6000.0.85f2`) + URP** on Windows + RTX 4080.

## Free Open-Source Stack
| Layer | Tool / Package | License |
| --- | --- | --- |
| Engine | Unity 6.0 LTS (`6000.0.85f2`) Personal | Free (1-time Unity Hub sign-in) |
| Render Pipeline | Universal Render Pipeline (URP) + HDR Bloom + ACES + Bokeh DOF + MSAA 4x | Free (Unity) |
| Anime Shader | `lilxyzw/lilToon` `2.4.1` | MIT |
| Face Shadow SDF | Custom `Assets/Shaders/AnimeFaceSDF.shader` (UV-independent 3D head-space SDF + optional SciPy-baked 2D SDF map) | Free (this repo) |
| PMX + Physics | `CandidumGames/UnityMMDTools` `0.5.1` (SDEF skinning, blendshapes, Humanoid Avatar, native Bullet 2.75 rigid-body/joint physics) | MIT |
| VRM / VRMA | `vrm-c/UniVRM` `v0.131.5` (VRM 1.0, `.vrma` motion loader, Job-system SpringBone) | MIT |
| Camera / Sequencing | Cinemachine 3, Timeline, Unity Recorder 5 | Free (Unity) |
| Encoding | `C:\yt-dlp\ffmpeg.exe` (`libx264` CRF 16 `yuv420p`) | Free (GPL/LGPL) |

## Hybrid Blender → Unity 6 GPU Render Pipeline (`HYB1` — Primary Workflow for Ep 2 / Ep 3+)
Full step-by-step runbook (audio rules, `Start-Process -Wait`, Ep 2 `v22–v25` lessons, QA checklist, and publishing preferences):
`C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\.agents\skills\kyoko3d-shorts\references\hybrid-unity-workflow.md`

### Key Assets & Scripts
- **Environment & character GLBs:** `Assets/StudioAssets/<ep>_hybrid/` (`<ep>_environment.glb`, `chars/*.glb`)
- **Binary playback cache (`HYB1`, 24 fps):** `HybridCache/<ep>_hybrid/` (`<ep>_manifest.json`, `<ep>_playback.bin`)
- **CLI Entry Points:** `AnimeStudio.Editor.HybridSceneBuilder.RenderFull` and `RenderPreviews` (`Assets/Editor/HybridSceneBuilder.cs`)
- **Flags:** `-rebuildScene` (required whenever `.glb`/scene/materials change), `-hybridOut <mp4_or_dir>`, `-hybridAss <.ass>`, `-hybridAudio <.wav>`, `-previewFrames <f1,f2,...>`
- **Audio Default:** `UnityHybridAudioEngine.includeBackgroundMusic = false` (outputs clean unmodified 3D audio; layer approved Episode 1–style tuned score gently via `ffmpeg -c:v copy` with zero custom Python foley post-processing).

### Running Unity Batchmode on Windows (PowerShell 5.1)
Direct `Unity.exe -batchmode` detaches early — always use `Start-Process -Wait -PassThru` and **never** edit `.cs` files while Unity is running:

```powershell
$unity = 'C:\Users\MainUser\AppData\Local\UnityEditors\6000.0.85f2\Editor\Unity.exe'
$proj  = 'C:\Users\MainUser\.gemini\antigravity\scratch\unity-anime-studio'
$argsList = @(
  '-batchmode', '-projectPath', $proj,
  '-executeMethod', 'AnimeStudio.Editor.HybridSceneBuilder.RenderFull',
  '-rebuildScene',
  '-hybridOut', '<out.mp4>',
  '-hybridAss', '<captions.ass>',
  '-logFile', '<unity.log>'
)
$p = Start-Process -FilePath $unity -ArgumentList $argsList -Wait -PassThru -NoNewWindow
exit $p.ExitCode
```

## Legacy Single-Character POC CLI
```powershell
python run_studio.py --stage-char fugue --recipe recipes/poc_fugue_vertical.json
python tools/make_contact_sheet.py --frames output/frames_poc_fugue --out output/poc_fugue_sheet.jpg
```
