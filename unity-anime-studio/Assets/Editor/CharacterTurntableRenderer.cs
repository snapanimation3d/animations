#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.IO;
using AnimeStudio.Core;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace AnimeStudio.Editor
{
    /// <summary>
    /// Batchmode 360-degree character turntable renderer.
    /// Applies the exact Episode 2 AnimeMaterialStyler + CharacterOutfitMasker rules
    /// so every character (both Ep2 cast and non-Ep2 models) can be inspected cleanly from all angles.
    /// </summary>
    public static class CharacterTurntableRenderer
    {
        private const string Ep2CharsRoot = "Assets/StudioAssets/ep2_hybrid/chars";
        private const string ExtraCharsRoot = "Assets/StudioAssets/turntables/extra_chars";
        private const string SdfTexPath = "Assets/StudioAssets/ep2_hybrid/face_sdf.png";
        private const string DefaultFfmpeg = @"C:\yt-dlp\ffmpeg.exe";
        private const string DefaultOutDir = @"C:\Users\MainUser\.gemini\antigravity\scratch\unity-anime-studio\output\character_turntables";

        [MenuItem("Anime Studio/Render All Character 360 Turntables")]
        public static void RenderAllTurntables()
        {
            string outDir = GetArg("-turntableOut", DefaultOutDir);
            int width = int.TryParse(GetArg("-turntableW", "540"), out var w) ? w : 540;
            int height = int.TryParse(GetArg("-turntableH", "720"), out var h) ? h : 720;
            int frames = int.TryParse(GetArg("-turntableFrames", "72"), out var f) ? f : 72;
            int fps = int.TryParse(GetArg("-turntableFps", "24"), out var r) ? r : 24;
            Directory.CreateDirectory(outDir);

            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);

            var glbPaths = new List<string>();
            CollectGlbs(Ep2CharsRoot, glbPaths);
            CollectGlbs(ExtraCharsRoot, glbPaths);
            glbPaths.Sort(StringComparer.OrdinalIgnoreCase);

            if (glbPaths.Count == 0)
            {
                Debug.LogWarning("[Turntable] No character GLBs found.");
                return;
            }

            // Build clean neutral studio scene
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            RenderSettings.ambientMode = AmbientMode.Flat;
            RenderSettings.ambientLight = new Color(0.55f, 0.56f, 0.62f, 1f);

            var camGo = new GameObject("TurntableCamera");
            var cam = camGo.AddComponent<Camera>();
            cam.clearFlags = CameraClearFlags.SolidColor;
            cam.backgroundColor = new Color(0.11f, 0.12f, 0.16f, 1f);
            cam.fieldOfView = 34f;
            cam.nearClipPlane = 0.05f;
            cam.farClipPlane = 50f;
            cam.allowMSAA = true;
            var uac = camGo.AddComponent<UniversalAdditionalCameraData>();
            uac.renderPostProcessing = false;
            uac.antialiasing = AntialiasingMode.None;

            // Soft 3-point anime studio lighting
            CreateDirLight("KeyLight", Quaternion.Euler(28f, -155f, 0f), new Color(1.0f, 0.96f, 0.92f), 1.35f);
            CreateDirLight("FillLight", Quaternion.Euler(18f, 35f, 0f), new Color(0.80f, 0.86f, 1.0f), 0.45f);
            CreateDirLight("RimLight", Quaternion.Euler(20f, 180f, 0f), new Color(0.95f, 0.92f, 1.0f), 0.55f);

            // Subtle dark turntable disc under the character
            var floor = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
            floor.name = "TurntableDisc";
            floor.transform.position = new Vector3(0f, -0.015f, 0f);
            floor.transform.localScale = new Vector3(1.5f, 0.015f, 1.5f);
            var fMat = new Material(Shader.Find("Universal Render Pipeline/Lit") ?? Shader.Find("Standard"));
            fMat.color = new Color(0.18f, 0.19f, 0.24f, 1f);
            fMat.SetFloat("_Smoothness", 0.25f);
            floor.GetComponent<Renderer>().sharedMaterial = fMat;

            using var pipe = new VideoCapturePipe(cam, width, height, isReviewMode: true);
            string matTempRoot = "Assets/StudioAssets/turntables/_materials";
            if (!Directory.Exists(matTempRoot)) Directory.CreateDirectory(matTempRoot);

            var done = new List<string>();
            for (int i = 0; i < glbPaths.Count; i++)
            {
                string assetPath = glbPaths[i].Replace("\\", "/");
                string stem = Path.GetFileNameWithoutExtension(assetPath);
                string outMp4 = Path.Combine(outDir, $"{stem}_360.mp4");
                string outThumb = Path.Combine(outDir, $"{stem}_4view.png");

                try
                {
                    var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(assetPath);
                    if (prefab == null)
                    {
                        Debug.LogWarning($"[Turntable] Could not load prefab at {assetPath}");
                        continue;
                    }

                    var cgo = UnityEngine.Object.Instantiate(prefab);
                    cgo.name = stem;
                    cgo.transform.SetPositionAndRotation(Vector3.zero, Quaternion.identity);

                    // Apply exact Ep2 toon styling & outfit/coat/hood/cape/coattail masking
                    string matSub = $"{matTempRoot}/{stem}";
                    if (!Directory.Exists(matSub)) Directory.CreateDirectory(matSub);
                    if (File.Exists(SdfTexPath))
                        AnimeMaterialStyler.StyleCharacter(cgo, SdfTexPath, matSub);

                    SkinnedMeshRenderer bestSmr = null;
                    int bestV = -1;
                    foreach (var s in cgo.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                    {
                        s.updateWhenOffscreen = true;
                        int vc = s.sharedMesh != null ? s.sharedMesh.vertexCount : 0;
                        if (vc > bestV) { bestV = vc; bestSmr = s; }
                    }
                    if (bestSmr != null && bestSmr.sharedMesh != null)
                    {
                        Mesh cleaned = CharacterOutfitMasker.BuildStudioOutfitMaskedMesh(bestSmr, cgo.transform);
                        if (cleaned != null) bestSmr.sharedMesh = cleaned;
                    }

                    // Frame character bounds cleanly so feet sit on y=0 and whole body fills ~82% of frame height
                    Bounds b = ComputeBounds(cgo);
                    if (b.size.y > 0.05f)
                    {
                        cgo.transform.position -= new Vector3(b.center.x, b.min.y, b.center.z);
                        b = ComputeBounds(cgo);
                    }
                    float charH = Mathf.Max(0.8f, b.size.y);
                    float charW = Mathf.Max(0.45f, Mathf.Max(b.size.x, b.size.z));
                    Vector3 target = new Vector3(0f, b.min.y + charH * 0.50f, 0f);
                    float vfovRad = cam.fieldOfView * Mathf.Deg2Rad;
                    float distH = (charH * 0.58f) / Mathf.Tan(vfovRad * 0.5f);
                    float hfovRad = 2f * Mathf.Atan(Mathf.Tan(vfovRad * 0.5f) * (width / (float)height));
                    float distW = (charW * 0.68f) / Mathf.Tan(hfovRad * 0.5f);
                    float dist = Mathf.Max(distH, distW) + 0.15f;

                    pipe.StartFfmpeg(DefaultFfmpeg, outMp4, fps, isReviewMode: true, null, null);
                    for (int fIdx = 0; fIdx < frames; fIdx++)
                    {
                        float deg = (fIdx / (float)frames) * 360f;
                        // Start facing camera front (characters in UniGLTF face -Z -> start at 180 deg)
                        float rad = (180f + deg) * Mathf.Deg2Rad;
                        Vector3 pos = target + new Vector3(Mathf.Sin(rad) * dist, charH * 0.05f, Mathf.Cos(rad) * dist);
                        cam.transform.SetPositionAndRotation(pos, Quaternion.LookRotation((target - pos).normalized, Vector3.up));
                        pipe.CaptureAndPipeFrame();
                    }
                    pipe.StopFfmpeg();

                    // Also save a crisp front-3/4 thumbnail for quick contact sheet review
                    float thumbRad = 215f * Mathf.Deg2Rad;
                    Vector3 tPos = target + new Vector3(Mathf.Sin(thumbRad) * dist, charH * 0.05f, Mathf.Cos(thumbRad) * dist);
                    cam.transform.SetPositionAndRotation(tPos, Quaternion.LookRotation((target - tPos).normalized, Vector3.up));
                    pipe.CapturePng(outThumb);

                    UnityEngine.Object.DestroyImmediate(cgo);
                    done.Add(stem);
                    Debug.Log($"[Turntable] ({i + 1}/{glbPaths.Count}) Rendered {stem}_360.mp4");
                }
                catch (Exception ex)
                {
                    Debug.LogError($"[Turntable] Failed on {stem}: {ex.Message}");
                }
            }

            File.WriteAllLines(Path.Combine(outDir, "rendered_characters.txt"), done);
            Debug.Log($"[Turntable] COMPLETE: {done.Count}/{glbPaths.Count} character 360 MP4s written to {outDir}");
            if (Application.isBatchMode) EditorApplication.Exit(0);
        }

        private static void CollectGlbs(string folder, List<string> dst)
        {
            if (!Directory.Exists(folder)) return;
            foreach (var f in Directory.GetFiles(folder, "*.glb", SearchOption.TopDirectoryOnly))
                dst.Add(f);
        }

        private static void CreateDirLight(string name, Quaternion rot, Color col, float intensity)
        {
            var go = new GameObject(name);
            go.transform.rotation = rot;
            var l = go.AddComponent<Light>();
            l.type = LightType.Directional;
            l.color = col;
            l.intensity = intensity;
            l.shadows = LightShadows.None;
        }

        private static Bounds ComputeBounds(GameObject root)
        {
            var rends = root.GetComponentsInChildren<Renderer>(true);
            bool any = false;
            Bounds b = default;
            foreach (var r in rends)
            {
                if (!r.enabled || !r.gameObject.activeInHierarchy) continue;
                if (!any) { b = r.bounds; any = true; }
                else b.Encapsulate(r.bounds);
            }
            return any ? b : new Bounds(Vector3.up * 0.8f, new Vector3(0.5f, 1.6f, 0.5f));
        }

        private static string GetArg(string key, string fallback)
        {
            var args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length - 1; i++)
                if (string.Equals(args[i], key, StringComparison.OrdinalIgnoreCase))
                    return args[i + 1];
            return fallback;
        }
    }
}
#endif
