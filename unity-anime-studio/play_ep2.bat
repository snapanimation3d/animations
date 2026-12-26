@echo off
title AnimeStudio - Episode 2 Interactive Playable Mode
echo Launching Unity 6 with Episode2_Hybrid.unity in Playable Mode...
echo.
echo Controls inside Game View:
echo   TAB    - Cycle Cutscene / 1st-Person Free-Roam / 3rd-Person Character Mode
echo   WASD   - Move around the 1F ^& 2F mall (hold Shift to sprint)
echo   Q / E  - Move down / up in Free-Roam mode
echo   SPACE  - Pause / Resume cutscene playback
echo.
start "" "C:\Users\MainUser\AppData\Local\UnityEditors\6000.0.85f2\Editor\Unity.exe" -projectPath "C:\Users\MainUser\.gemini\antigravity\scratch\unity-anime-studio" -openfile "C:\Users\MainUser\.gemini\antigravity\scratch\unity-anime-studio\Assets\Scenes\Episode2_Hybrid.unity"
