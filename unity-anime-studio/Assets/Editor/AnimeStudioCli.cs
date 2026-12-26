using System;
using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using UnityEngine.SceneManagement;

namespace AnimeStudio.Editor
{
    [Serializable]
    public sealed class ShotRecipe
    {
        public string shotName = "poc_fugue_vertical";
        public string pmxAssetPath = "Assets/StudioAssets/character/character.pmx";
        public string vrmaAssetPath = "";
        public float vrmaStartOffset = 0.25f;
        public float vrmaSpeed = 1.0f;
        public string sdfTexturePath = "Assets/StudioAssets/face_sdf.png";
        public string outputFramesDir = "output/frames_poc";
        public string mood = "sakura_sunset";
        public int width = 1080;
        public int height = 1920;
        public int fps = 30;
        public float durationSeconds = 5.0f;
        public int warmupFrames = 60;
        public float startDistance = 2.65f;
        public float endDistance = 1.65f;
        public float startAngleDeg = -22f;
        public float endAngleDeg = 18f;
        public float startHeightOffset = -0.18f;
        public float endHeightOffset = 0.04f;
        public float lookHeightOffset = -0.22f;
        public float startFov = 32f;
        public float endFov = 28f;
        public float dutchRollDeg = 2.2f;
        public float showcaseTurnDeg = 24f;
        public float showcaseSwayMeters = 0.08f;
    }

    public static class AnimeStudioCli
    {
        private const string k_ScenePath = "Assets/Scenes/AnimeStudioPOC.unity";
        private const string k_UrpAssetPath = "Assets/Settings/AnimeStudioURP.asset";
        private const string k_UrpRendererPath = "Assets/Settings/AnimeStudioRenderer.asset";

        [MenuItem("AnimeStudio/Build and Render POC")]
        public static void BuildAndRenderFromMenu()
        {
            BuildAndRenderInternal("recipes/poc_fugue_vertical.json", autoQuit: false);
        }

        /// <summary>
        /// Headless entrypoint:
        ///   Unity.exe -batchmode -projectPath ... -executeMethod AnimeStudio.Editor.AnimeStudioCli.BuildAndRender -recipe recipes/poc_fugue_vertical.json
        /// Do NOT pass -quit so Play Mode runs Bullet physics + captures all frames and exits cleanly via EditorApplication.Exit(0).
        /// </summary>
        public static void DiagnoseRender()
        {
            try
            {
                EnsureURPAsset();
                var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
                var camObj = new GameObject("DiagCam");
                var cam = camObj.AddComponent<Camera>();
                cam.clearFlags = CameraClearFlags.SolidColor;
                cam.backgroundColor = new Color(0.2f, 0.1f, 0.3f, 1f);
                cam.transform.position = new Vector3(0f, 1.3f, 2.5f);
                cam.transform.LookAt(new Vector3(0f, 1.1f, 0f));
                var camData = camObj.AddComponent<UniversalAdditionalCameraData>();
                camData.renderPostProcessing = false;

                var rt = new RenderTexture(540, 960, 24, RenderTextureFormat.ARGB32);
                rt.Create();
                var tex = new Texture2D(540, 960, TextureFormat.RGB24, false, false);
                cam.targetTexture = rt;

                void Probe(string label)
                {
                    var sw = System.Diagnostics.Stopwatch.StartNew();
                    Debug.Log($"[DIAG] BEGIN {label}");
                    cam.Render();
                    var prev = RenderTexture.active;
                    RenderTexture.active = rt;
                    tex.ReadPixels(new Rect(0, 0, 540, 960), 0, 0, false);
                    tex.Apply(false, false);
                    RenderTexture.active = prev;
                    sw.Stop();
                    Debug.Log($"[DIAG] OK {label} ({sw.ElapsedMilliseconds} ms)");
                }

                // 1. Plain URP sphere + key light
                var lightObj = new GameObject("Key");
                var light = lightObj.AddComponent<Light>();
                light.type = LightType.Directional;
                light.shadows = LightShadows.Soft;
                lightObj.transform.rotation = Quaternion.Euler(25, 150, 0);
                var sph = GameObject.CreatePrimitive(PrimitiveType.Sphere);
                sph.transform.position = new Vector3(0f, 1.1f, 0f);
                Probe("1_PlainURP");

                // 2. Post-processing
                camData.renderPostProcessing = true;
                BuildPostProcessing("sakura_sunset", sph.transform, 2.5f);
                Probe("2_WithPostProcess");

                // 3. Character with AnimeFaceSDF + AnimeToonFallback
                GameObject charAsset = AssetDatabase.LoadAssetAtPath<GameObject>("Assets/StudioAssets/fugue/星穹铁道—忘归人.pmx");
                GameObject charObj = UnityEngine.Object.Instantiate(charAsset, Vector3.zero, Quaternion.Euler(0, 180, 0));
                Shader fb = Shader.Find("AnimeStudio/AnimeToonFallback");
                Shader face = Shader.Find("AnimeStudio/AnimeFaceSDF");
                foreach (var r in charObj.GetComponentsInChildren<Renderer>(true))
                {
                    var ms = r.sharedMaterials;
                    for (int i = 0; i < ms.Length; i++)
                    {
                        if (ms[i] == null) continue;
                        var m = new Material(ms[i]);
                        var mainT = ms[i].HasProperty("_MainTex") ? ms[i].GetTexture("_MainTex") : null;
                        m.shader = (ms[i].name == "yan") ? face : fb;
                        if (mainT != null) m.SetTexture("_BaseMap", mainT);
                        ms[i] = m;
                    }
                    r.sharedMaterials = ms;
                }
                Probe("3_Char_AnimeFaceSDF_and_Fallback");

                // 4. Character with lilToon
                AnimeMaterialStyler.StyleCharacter(charObj, "Assets/StudioAssets/face_sdf.png", "Assets/GeneratedMaterials/diag");
                Probe("4_Char_lilToon");

                // 5. Add 2 Point Rim Lights
                var r1 = new GameObject("R1").AddComponent<Light>(); r1.type = LightType.Point; r1.intensity = 9f; r1.range = 8f; r1.transform.position = new Vector3(-1.3f, 1.8f, -1.2f);
                var r2 = new GameObject("R2").AddComponent<Light>(); r2.type = LightType.Point; r2.intensity = 7f; r2.range = 8f; r2.transform.position = new Vector3(1.5f, 1.4f, -1.1f);
                Probe("5_WithPointLights");

                // 6. Add SMAA High
                camData.antialiasing = AntialiasingMode.SubpixelMorphologicalAntiAliasing;
                camData.antialiasingQuality = AntialiasingQuality.High;
                Probe("6_WithSMAA");

                // 7. Add Environment + Particles
                BuildEnvironment("sakura_sunset");
                Probe("7_WithEnvAndParticles");

                File.WriteAllBytes("output/diag_final.png", ImageConversion.EncodeToPNG(tex));
                Debug.Log("[DIAG] ALL 7 STAGES PASSED!");
                EditorApplication.Exit(0);
            }
            catch (Exception ex)
            {
                Debug.LogError($"[DIAG] EXCEPTION: {ex}");
                EditorApplication.Exit(1);
            }
        }

        public static void BuildAndRender()
        {
            string recipePath = GetArg("-recipe") ?? "recipes/poc_fugue_vertical.json";
            BuildAndRenderInternal(recipePath, autoQuit: true);
        }

        /// <summary>
        /// Ensures URP asset exists with HDR, MSAA 4x, soft shadows, and assigns it globally.
        /// </summary>
        public static UniversalRenderPipelineAsset EnsureURPAsset()
        {
            Directory.CreateDirectory("Assets/Settings");
            var existing = AssetDatabase.LoadAssetAtPath<UniversalRenderPipelineAsset>(k_UrpAssetPath);
            if (existing != null)
            {
                existing.maxAdditionalLightsCount = 8;
                EnsureRendererSSAO();
                GraphicsSettings.defaultRenderPipeline = existing;
                QualitySettings.renderPipeline = existing;
                return existing;
            }

            var rendererData = ScriptableObject.CreateInstance<UniversalRendererData>();
            var ppData = AssetDatabase.LoadAssetAtPath<PostProcessData>("Packages/com.unity.render-pipelines.universal/Runtime/Data/PostProcessData.asset");
            if (ppData != null)
            {
                rendererData.postProcessData = ppData;
            }
            AssetDatabase.CreateAsset(rendererData, k_UrpRendererPath);
            EnsureRendererSSAO();

            var urp = UniversalRenderPipelineAsset.Create(rendererData);
            urp.supportsHDR = true;
            urp.msaaSampleCount = 4;
            urp.renderScale = 1.0f;
            urp.maxAdditionalLightsCount = 8;
            urp.shadowDistance = 20f;
            urp.shadowCascadeCount = 2;
            urp.colorGradingMode = ColorGradingMode.HighDynamicRange;

            // Configure read-only URP 17 lighting/shadow properties via SerializedObject
            var so = new SerializedObject(urp);
            var mainLightProp = so.FindProperty("m_MainLightRenderingMode");
            if (mainLightProp != null) mainLightProp.intValue = (int)LightRenderingMode.PerPixel;
            var addLightProp = so.FindProperty("m_AdditionalLightsRenderingMode");
            if (addLightProp != null) addLightProp.intValue = (int)LightRenderingMode.PerPixel;
            var mainResProp = so.FindProperty("m_MainLightShadowmapResolution");
            if (mainResProp != null) mainResProp.intValue = 4096;
            var addResProp = so.FindProperty("m_AdditionalLightsShadowmapResolution");
            if (addResProp != null) addResProp.intValue = 1024;
            var softProp = so.FindProperty("m_SoftShadowsSupported");
            if (softProp != null) softProp.boolValue = true;
            so.ApplyModifiedPropertiesWithoutUndo();

            AssetDatabase.CreateAsset(urp, k_UrpAssetPath);
            AssetDatabase.SaveAssets();

            GraphicsSettings.defaultRenderPipeline = urp;
            QualitySettings.renderPipeline = urp;
            Debug.Log("[AnimeStudioCli] Created & assigned AnimeStudioURP asset (HDR, MSAA 4x, 4K soft shadows, SSAO).");
            return urp;
        }

        /// <summary>
        /// Ensures Unity 6 URP's built-in ScreenSpaceAmbientOcclusion feature is active on AnimeStudioRenderer
        /// so shoes, fallen poses, escalator steps, rollers, and mall props have crisp dark contact occlusion!
        /// </summary>
        private static void EnsureRendererSSAO()
        {
            var rendererData = AssetDatabase.LoadAssetAtPath<UniversalRendererData>(k_UrpRendererPath);
            if (rendererData == null) return;

            Type ssaoType = Type.GetType("UnityEngine.Rendering.Universal.ScreenSpaceAmbientOcclusion, Unity.RenderPipelines.Universal.Runtime");
            if (ssaoType == null)
            {
                Debug.LogWarning("[AnimeStudioCli] Could not resolve URP ScreenSpaceAmbientOcclusion type.");
                return;
            }

            ScriptableRendererFeature ssaoFeat = null;
            foreach (var f in rendererData.rendererFeatures)
            {
                if (f != null && f.GetType() == ssaoType)
                {
                    ssaoFeat = f;
                    break;
                }
            }

            if (ssaoFeat == null)
            {
                ssaoFeat = (ScriptableRendererFeature)ScriptableObject.CreateInstance(ssaoType);
                ssaoFeat.name = "AnimeStudio_SSAO";
                AssetDatabase.AddObjectToAsset(ssaoFeat, rendererData);
                var rso = new SerializedObject(rendererData);
                var featList = rso.FindProperty("m_RendererFeatures");
                var mapList = rso.FindProperty("m_RendererFeatureMap");
                if (featList != null && mapList != null)
                {
                    int idx = featList.arraySize;
                    featList.InsertArrayElementAtIndex(idx);
                    featList.GetArrayElementAtIndex(idx).objectReferenceValue = ssaoFeat;
                    mapList.InsertArrayElementAtIndex(idx);
                    if (AssetDatabase.TryGetGUIDAndLocalFileIdentifier(ssaoFeat, out _, out long localId))
                        mapList.GetArrayElementAtIndex(idx).longValue = localId;
                    rso.ApplyModifiedPropertiesWithoutUndo();
                }
            }

            ssaoFeat.SetActive(true);
            var fso = new SerializedObject(ssaoFeat);
            var settings = fso.FindProperty("m_Settings");
            if (settings != null)
            {
                var pInt = settings.FindPropertyRelative("Intensity");
                if (pInt != null) pInt.floatValue = 0.88f;
                var pRad = settings.FindPropertyRelative("Radius");
                if (pRad != null) pRad.floatValue = 0.28f;
                var pDir = settings.FindPropertyRelative("DirectLightingStrength");
                if (pDir != null) pDir.floatValue = 0.42f;
                var pDown = settings.FindPropertyRelative("Downsample");
                if (pDown != null) pDown.boolValue = false;
                var pAfter = settings.FindPropertyRelative("AfterOpaque");
                if (pAfter != null) pAfter.boolValue = false;
            }
            fso.ApplyModifiedPropertiesWithoutUndo();
            EditorUtility.SetDirty(ssaoFeat);
            EditorUtility.SetDirty(rendererData);
            AssetDatabase.SaveAssets();
            Debug.Log("[AnimeStudioCli] Verified URP ScreenSpaceAmbientOcclusion (Intensity=0.88, Radius=0.28, Direct=0.42).");
        }

        private static void BuildAndRenderInternal(string recipePath, bool autoQuit)
        {
            try
            {
                string fullRecipePath = Path.GetFullPath(recipePath);
                if (!File.Exists(fullRecipePath))
                {
                    throw new FileNotFoundException($"Recipe JSON not found: {fullRecipePath}");
                }
                ShotRecipe recipe = JsonUtility.FromJson<ShotRecipe>(File.ReadAllText(fullRecipePath));
                Debug.Log($"[AnimeStudioCli] Loaded recipe '{recipe.shotName}' ({recipe.width}x{recipe.height} @ {recipe.fps}fps, {recipe.durationSeconds}s)");

                EnsureURPAsset();
                AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);

                // Ensure PMX importer generates a Humanoid Avatar if available
                var importer = AssetImporter.GetAtPath(recipe.pmxAssetPath);
                if (importer != null)
                {
                    var so = new SerializedObject(importer);
                    var avatarProp = so.FindProperty("m_CreateAvatar");
                    if (avatarProp != null) avatarProp.boolValue = true;
                    so.ApplyModifiedPropertiesWithoutUndo();
                    importer.SaveAndReimport();
                }

                // Create fresh clean scene
                Scene scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
                Directory.CreateDirectory("Assets/Scenes");

                // Build Sakura-Rabbit-inspired atmospheric backdrop (stylized gradient dome + soft bokeh floor + petals)
                BuildEnvironment(recipe.mood);

                // Load & instantiate PMX character prefab
                GameObject charAsset = AssetDatabase.LoadAssetAtPath<GameObject>(recipe.pmxAssetPath);
                if (charAsset == null)
                {
                    throw new InvalidOperationException($"Failed to load PMX GameObject at '{recipe.pmxAssetPath}'. Is UnityMMDTools compiled?");
                }

                GameObject charObj = UnityEngine.Object.Instantiate(charAsset, Vector3.zero, Quaternion.identity);
                charObj.name = "HeroCharacter";

                // Upgrade materials to crisp lilToon + UV-independent SDF Face Shadow (persisted to disk for Play Mode)
                AnimeMaterialStyler.StyleCharacter(charObj, recipe.sdfTexturePath, $"Assets/GeneratedMaterials/{recipe.shotName}");

                // Attach SDF face shadow basis driver & natural anime expressions
                var faceDriver = charObj.AddComponent<FaceShadowDriver>();
                faceDriver.AutoDetectHeadBone();
                faceDriver.CalibrateBasisFromRoot();
                faceDriver.RefreshRenderers();
                faceDriver.PushBasis();

                var exprDriver = charObj.AddComponent<AnimeExpressionDriver>();
                Transform headBone = faceDriver.headBone;

                VrmaHumanoidRetargeter vrmaRetargeter = null;
                if (!string.IsNullOrEmpty(recipe.vrmaAssetPath))
                {
                    var vrmaAsset = AssetDatabase.LoadAssetAtPath<GameObject>(recipe.vrmaAssetPath);
                    if (vrmaAsset != null)
                    {
                        vrmaRetargeter = charObj.AddComponent<VrmaHumanoidRetargeter>();
                        vrmaRetargeter.vrmaPrefab = vrmaAsset;
                        vrmaRetargeter.startTimeOffset = recipe.vrmaStartOffset;
                        vrmaRetargeter.speed = recipe.vrmaSpeed;
                        Debug.Log($"[AnimeStudioCli] Attached VRMA mocap '{recipe.vrmaAssetPath}'");
                    }
                    else
                    {
                        Debug.LogWarning($"[AnimeStudioCli] VRMA asset not found at '{recipe.vrmaAssetPath}'");
                    }
                }

                // UnityMMDTools imports PMX characters facing +Z by default (verified visually!).
                // Double-check eye bone Z relative to headBone so any -Z model flips automatically.
                Vector3 faceFront = Vector3.forward;
                foreach (var t in charObj.GetComponentsInChildren<Transform>(true))
                {
                    string n = t.name.ToLowerInvariant();
                    if (n == "lefteye" || n == "righteye" || n.Contains("eye_l") || n.Contains("左目") || n.Contains("hidarime"))
                    {
                        Vector3 d = t.position - headBone.position;
                        Debug.Log($"[AnimeStudioCli] Eye bone '{t.name}' offset from head = ({d.x:F4}, {d.y:F4}, {d.z:F4})");
                        if (Mathf.Abs(d.z) > 0.005f)
                        {
                            faceFront = (d.z < 0f) ? Vector3.back : Vector3.forward;
                            break;
                        }
                    }
                }
                if (Vector3.Dot(faceFront, Vector3.forward) < 0f)
                {
                    charObj.transform.rotation = Quaternion.Euler(0f, 180f, 0f);
                    faceDriver.CalibrateBasisFromRoot();
                    faceDriver.PushBasis();
                }
                Debug.Log($"[AnimeStudioCli] Character facing aligned: rootRotY={charObj.transform.eulerAngles.y:F1}");

                // Build cinematic 3-point Sakura-Rabbit anime lighting (key + lavender cool fill + warm peach rim)
                Light keyLight = BuildLighting(recipe.mood);

                // Build Global Post-Processing Volume (Bloom, ACES Tonemapping, Vignette, gentle Color Grading, soft Bokeh DOF)
                BuildPostProcessing(recipe.mood, headBone, recipe.startDistance);

                // Build Camera
                var camObj = new GameObject("RenderCamera");
                var cam = camObj.AddComponent<Camera>();
                cam.clearFlags = CameraClearFlags.SolidColor;
                cam.backgroundColor = new Color(0.11f, 0.08f, 0.16f, 1f);
                cam.nearClipPlane = 0.05f;
                cam.farClipPlane = 120f;
                cam.allowHDR = true;
                cam.allowMSAA = true;
                cam.fieldOfView = recipe.startFov;
                var camData = camObj.AddComponent<UniversalAdditionalCameraData>();
                camData.renderPostProcessing = true;
                camData.antialiasing = AntialiasingMode.SubpixelMorphologicalAntiAliasing;
                camData.antialiasingQuality = AntialiasingQuality.High;

                // Attach deterministic Play-Mode recorder driver
                var rtObj = new GameObject("AnimeShotRuntime");
                var runtime = rtObj.AddComponent<AnimeShotRuntime>();
                runtime.shotName = recipe.shotName;
                runtime.framesDirectory = Path.GetFullPath(recipe.outputFramesDir);
                runtime.width = recipe.width;
                runtime.height = recipe.height;
                runtime.fps = recipe.fps;
                runtime.durationSeconds = recipe.durationSeconds;
                runtime.warmupFrames = recipe.warmupFrames;
                runtime.autoQuitOnFinish = autoQuit;
                runtime.characterRoot = charObj.transform;
                runtime.headTarget = headBone;
                runtime.renderCamera = cam;
                runtime.keyLight = keyLight;
                runtime.expressionDriver = exprDriver;
                runtime.faceShadowDriver = faceDriver;
                runtime.vrmaRetargeter = vrmaRetargeter;
                runtime.startDistance = recipe.startDistance;
                runtime.endDistance = recipe.endDistance;
                runtime.startAngleDeg = recipe.startAngleDeg;
                runtime.endAngleDeg = recipe.endAngleDeg;
                runtime.startHeightOffset = recipe.startHeightOffset;
                runtime.endHeightOffset = recipe.endHeightOffset;
                runtime.lookHeightOffset = recipe.lookHeightOffset;
                runtime.startFov = recipe.startFov;
                runtime.endFov = recipe.endFov;
                runtime.dutchRollDeg = recipe.dutchRollDeg;
                runtime.showcaseTurnDeg = recipe.showcaseTurnDeg;
                runtime.showcaseSwayMeters = recipe.showcaseSwayMeters;

                EditorSceneManager.SaveScene(scene, k_ScenePath);
                AssetDatabase.SaveAssets();
                Debug.Log($"[AnimeStudioCli] Saved scene to {k_ScenePath}; entering Play Mode for Bullet physics + capture!");

                // Launch Play Mode — AnimeShotRuntime runs physics warmup, captures all PNGs, and calls EditorApplication.Exit(0)
                EditorApplication.isPlaying = true;
            }
            catch (Exception ex)
            {
                Debug.LogError($"[AnimeStudioCli] FATAL: {ex}");
                if (autoQuit) EditorApplication.Exit(1);
            }
        }

        private static Light BuildLighting(string mood)
        {
            RenderSettings.ambientMode = AmbientMode.Trilight;
            RenderSettings.ambientSkyColor = new Color(0.24f, 0.18f, 0.34f);
            RenderSettings.ambientEquatorColor = new Color(0.18f, 0.12f, 0.24f);
            RenderSettings.ambientGroundColor = new Color(0.06f, 0.04f, 0.10f);
            RenderSettings.fog = true;
            RenderSettings.fogMode = FogMode.ExponentialSquared;
            RenderSettings.fogDensity = 0.045f;
            RenderSettings.fogColor = new Color(0.07f, 0.04f, 0.12f);

            // Key light: dramatic 3/4 warm sakura-lantern/moonlit key so SDF cheek shadow & bangs cast shadow POP cleanly!
            var keyObj = new GameObject("KeyLight");
            var key = keyObj.AddComponent<Light>();
            key.type = LightType.Directional;
            key.color = new Color(1.0f, 0.88f, 0.78f);
            key.intensity = 1.65f;
            key.shadows = LightShadows.Soft;
            key.shadowStrength = 0.78f;
            key.shadowBias = 0.02f;
            key.shadowNormalBias = 0.08f;
            keyObj.transform.rotation = Quaternion.Euler(26f, 118f, 0f);

            // Rim light 1: rich warm lantern-gold/sakura backlight behind right shoulder (grazing silhouette only!)
            var rim1Obj = new GameObject("SakuraRimLight");
            var rim1 = rim1Obj.AddComponent<Light>();
            rim1.type = LightType.Point;
            rim1.color = new Color(1.0f, 0.52f, 0.68f);
            rim1.intensity = 14.0f;
            rim1.range = 9.0f;
            rim1Obj.transform.position = new Vector3(-1.45f, 1.85f, -1.35f);

            // Rim light 2: crisp cool indigo-moonlight counter rim on left side (grazing silhouette only!)
            var rim2Obj = new GameObject("CoolRimLight");
            var rim2 = rim2Obj.AddComponent<Light>();
            rim2.type = LightType.Point;
            rim2.color = new Color(0.36f, 0.66f, 1.0f);
            rim2.intensity = 11.5f;
            rim2.range = 9.0f;
            rim2Obj.transform.position = new Vector3(1.55f, 1.65f, -1.25f);

            return key;
        }

        private static T PersistAsset<T>(T obj, string path) where T : UnityEngine.Object
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            if (AssetDatabase.LoadAssetAtPath<T>(path) != null)
                AssetDatabase.DeleteAsset(path);
            AssetDatabase.CreateAsset(obj, path);
            return obj;
        }

        private static void BuildEnvironment(string mood)
        {
            const string envDir = "Assets/GeneratedMaterials/Env";
            Shader urpLit = Shader.Find("Universal Render Pipeline/Lit") ?? Shader.Find("Standard");
            Shader urpUnlit = Shader.Find("Universal Render Pipeline/Unlit") ?? Shader.Find("Unlit/Color");
            Shader softParticle = Shader.Find("AnimeStudio/SoftParticle") ?? urpUnlit;
            Shader softAdd = Shader.Find("AnimeStudio/SoftAdditive") ?? softParticle;

            // 1. REAL 2K Polyhaven Wet Dark Granite Shrine Courtyard Floor
            var floor = GameObject.CreatePrimitive(PrimitiveType.Cube);
            floor.name = "ShrineGraniteFloor";
            floor.transform.position = new Vector3(0f, -0.05f, -1.5f);
            floor.transform.localScale = new Vector3(16f, 0.10f, 16f);
            var fMat = new Material(urpLit);
            var gDiff = AssetDatabase.LoadAssetAtPath<Texture2D>("Assets/StudioAssets/env/granite_tile_02/diffuse.jpg");
            var gNorm = AssetDatabase.LoadAssetAtPath<Texture2D>("Assets/StudioAssets/env/granite_tile_02/nor_gl.jpg");
            if (gDiff != null)
            {
                fMat.SetTexture("_BaseMap", gDiff);
                fMat.SetTextureScale("_BaseMap", new Vector2(5f, 5f));
            }
            if (gNorm != null)
            {
                fMat.SetTexture("_BumpMap", gNorm);
                fMat.SetTextureScale("_BumpMap", new Vector2(5f, 5f));
                fMat.SetFloat("_BumpScale", 0.35f);
                fMat.EnableKeyword("_NORMALMAP");
            }
            fMat.SetColor("_BaseColor", new Color(0.24f, 0.21f, 0.30f, 1f)); // wet moonlit obsidian granite
            if (fMat.HasProperty("_Smoothness")) fMat.SetFloat("_Smoothness", 0.86f);
            if (fMat.HasProperty("_Metallic")) fMat.SetFloat("_Metallic", 0.22f);
            PersistAsset(fMat, $"{envDir}/StageFloor.mat");
            floor.GetComponent<Renderer>().sharedMaterial = fMat;

            // Shared architectural PBR materials
            var vermilionMat = new Material(urpLit);
            vermilionMat.SetColor("_BaseColor", new Color(0.58f, 0.08f, 0.08f, 1f)); // deep Japanese shrine vermilion
            vermilionMat.SetFloat("_Smoothness", 0.42f);
            PersistAsset(vermilionMat, $"{envDir}/ToriiVermilion.mat");

            var darkWoodMat = new Material(urpLit);
            darkWoodMat.SetColor("_BaseColor", new Color(0.07f, 0.05f, 0.08f, 1f));
            darkWoodMat.SetFloat("_Smoothness", 0.35f);
            PersistAsset(darkWoodMat, $"{envDir}/ShrineDarkWood.mat");

            var stoneMat = new Material(urpLit);
            stoneMat.SetColor("_BaseColor", new Color(0.20f, 0.19f, 0.24f, 1f));
            stoneMat.SetFloat("_Smoothness", 0.25f);
            PersistAsset(stoneMat, $"{envDir}/ShrineStone.mat");

            var lanternGlowMat = new Material(urpUnlit);
            lanternGlowMat.color = new Color(3.4f, 1.55f, 0.48f, 1f); // warm golden HDR core into Bloom!
            PersistAsset(lanternGlowMat, $"{envDir}/LanternGlow.mat");

            var blossomMat = new Material(urpLit);
            blossomMat.SetColor("_BaseColor", new Color(0.86f, 0.38f, 0.56f, 1f));
            blossomMat.SetFloat("_Smoothness", 0.2f);
            PersistAsset(blossomMat, $"{envDir}/SakuraBlossomCluster.mat");

            // 2. Iconic 3D Vermilion Torii Gate behind character (z = -3.6m) for dramatic depth & parallax
            var torii = new GameObject("ToriiGate");
            torii.transform.position = new Vector3(0f, 0f, -3.6f);
            void AddPart(Transform parent, string n, PrimitiveType pt, Vector3 lp, Vector3 ls, Vector3 rot, Material mat)
            {
                var g = GameObject.CreatePrimitive(pt);
                g.name = n;
                UnityEngine.Object.DestroyImmediate(g.GetComponent<Collider>());
                g.transform.SetParent(parent, false);
                g.transform.localPosition = lp;
                g.transform.localScale = ls;
                g.transform.localEulerAngles = rot;
                g.GetComponent<Renderer>().sharedMaterial = mat;
            }
            // Left & right pillars + stone bases
            AddPart(torii.transform, "PillarL", PrimitiveType.Cylinder, new Vector3(-1.35f, 1.75f, 0f), new Vector3(0.24f, 1.75f, 0.24f), new Vector3(0, 0, -2f), vermilionMat);
            AddPart(torii.transform, "PillarR", PrimitiveType.Cylinder, new Vector3(1.35f, 1.75f, 0f), new Vector3(0.24f, 1.75f, 0.24f), new Vector3(0, 0, 2f), vermilionMat);
            AddPart(torii.transform, "BaseL", PrimitiveType.Cylinder, new Vector3(-1.41f, 0.25f, 0f), new Vector3(0.32f, 0.25f, 0.32f), Vector3.zero, darkWoodMat);
            AddPart(torii.transform, "BaseR", PrimitiveType.Cylinder, new Vector3(1.41f, 0.25f, 0f), new Vector3(0.32f, 0.25f, 0.32f), Vector3.zero, darkWoodMat);
            // Crossbeams (nuki + kasagi + dark cap)
            AddPart(torii.transform, "Nuki", PrimitiveType.Cube, new Vector3(0f, 2.72f, 0f), new Vector3(3.4f, 0.18f, 0.16f), Vector3.zero, vermilionMat);
            AddPart(torii.transform, "Kasagi", PrimitiveType.Cube, new Vector3(0f, 3.38f, 0f), new Vector3(4.1f, 0.24f, 0.30f), Vector3.zero, vermilionMat);
            AddPart(torii.transform, "KasagiCap", PrimitiveType.Cube, new Vector3(0f, 3.55f, 0f), new Vector3(4.25f, 0.12f, 0.36f), Vector3.zero, darkWoodMat);
            AddPart(torii.transform, "Plaque", PrimitiveType.Cube, new Vector3(0f, 3.04f, 0.04f), new Vector3(0.38f, 0.52f, 0.08f), Vector3.zero, darkWoodMat);

            // 3. Soft Glowing Paper Orbs / Floating Shrine Spirit Lights (clean HDR glow, zero blocky cubes!)
            //    (Removed blocky primitive cube lanterns & sphere trees so the Torii gate + 2K wet granite +
            //     volumetric godrays + fireflies + sakura petals look sleek, uncluttered, and wallpaper-grade.)

            // 5. Subtle Angled Volumetric Moonlight/Twilight Godray Shafts behind her
            var rayTex = AssetDatabase.LoadAssetAtPath<Texture2D>("Assets/StudioAssets/env/godray_beam.png");
            var rayMat = new Material(softAdd);
            if (rayTex != null) rayMat.SetTexture("_BaseMap", rayTex);
            rayMat.SetColor("_BaseColor", new Color(0.65f, 0.36f, 0.58f, 0.22f));
            PersistAsset(rayMat, $"{envDir}/Godray.mat");
            for (int r = 0; r < 2; r++)
            {
                var ray = GameObject.CreatePrimitive(PrimitiveType.Quad);
                ray.name = $"Godray_{r}";
                UnityEngine.Object.DestroyImmediate(ray.GetComponent<Collider>());
                ray.transform.position = new Vector3(-0.6f + r * 1.15f, 2.3f, -2.9f - r * 0.4f);
                ray.transform.rotation = Quaternion.Euler(0f, 180f, -18f + r * 8f);
                ray.transform.localScale = new Vector3(1.7f, 5.2f, 1f);
                ray.GetComponent<Renderer>().sharedMaterial = rayMat;
            }

            // 6. Deep Midnight Starlit Moonlit Sky Backdrop (z = -6.8m)
            var wall = GameObject.CreatePrimitive(PrimitiveType.Quad);
            wall.name = "BackdropSakuraSky";
            UnityEngine.Object.DestroyImmediate(wall.GetComponent<Collider>());
            wall.transform.position = new Vector3(0f, 2.4f, -6.8f);
            wall.transform.rotation = Quaternion.Euler(0f, 180f, 0f);
            wall.transform.localScale = new Vector3(13.5f, 16.5f, 1f);
            var skyTex = AssetDatabase.LoadAssetAtPath<Texture2D>("Assets/StudioAssets/env/backdrop_sakura_sunset.png");
            var wMat = new Material(urpUnlit);
            if (skyTex != null)
            {
                if (wMat.HasProperty("_BaseMap")) wMat.SetTexture("_BaseMap", skyTex);
                if (wMat.HasProperty("_MainTex")) wMat.SetTexture("_MainTex", skyTex);
            }
            wMat.color = Color.white;
            PersistAsset(wMat, $"{envDir}/BackdropWall.mat");
            wall.GetComponent<Renderer>().sharedMaterial = wMat;

            // 7. Luminous Golden Firefly Embers (tiny crisp HDR sparks catching Bloom!)
            var sparkTex = AssetDatabase.LoadAssetAtPath<Texture2D>("Assets/StudioAssets/env/bokeh_circle.png");
            var bObj = new GameObject("GoldenFireflies");
            var bps = bObj.AddComponent<ParticleSystem>();
            var bm = bps.main;
            bm.loop = true;
            bm.duration = 10f;
            bm.startLifetime = new ParticleSystem.MinMaxCurve(4f, 7f);
            bm.startSpeed = new ParticleSystem.MinMaxCurve(0.06f, 0.18f);
            bm.startSize = new ParticleSystem.MinMaxCurve(0.022f, 0.065f);
            bm.startColor = new ParticleSystem.MinMaxGradient(
                new Color(1.0f, 0.78f, 0.42f, 0.85f),
                new Color(1.0f, 0.55f, 0.75f, 0.75f));
            bm.maxParticles = 60;
            bm.simulationSpace = ParticleSystemSimulationSpace.World;
            bm.prewarm = true;
            var bem = bps.emission;
            bem.rateOverTime = 11f;
            var bshape = bps.shape;
            bshape.shapeType = ParticleSystemShapeType.Box;
            bshape.position = new Vector3(0f, 1.35f, -1.6f);
            bshape.scale = new Vector3(3.8f, 2.6f, 2.4f);
            var bvel = bps.velocityOverLifetime;
            bvel.enabled = true;
            bvel.x = new ParticleSystem.MinMaxCurve(-0.10f, 0.10f);
            bvel.y = new ParticleSystem.MinMaxCurve(0.08f, 0.22f);
            bvel.z = new ParticleSystem.MinMaxCurve(-0.05f, 0.05f);
            var bpr = bObj.GetComponent<ParticleSystemRenderer>();
            var bMat = new Material(softAdd);
            if (sparkTex != null) bMat.SetTexture("_BaseMap", sparkTex);
            bMat.SetColor("_BaseColor", new Color(2.4f, 1.55f, 0.85f, 0.90f)); // crisp HDR firefly bloom!
            PersistAsset(bMat, $"{envDir}/BokehParticle.mat");
            bpr.sharedMaterial = bMat;

            // 8. Delicate Drifting Deep-Pink Sakura Petals
            var petalTex = AssetDatabase.LoadAssetAtPath<Texture2D>("Assets/StudioAssets/env/sakura_petal.png");
            var pObj = new GameObject("SakuraPetals");
            var pps = pObj.AddComponent<ParticleSystem>();
            var pm = pps.main;
            pm.loop = true;
            pm.duration = 10f;
            pm.startLifetime = new ParticleSystem.MinMaxCurve(5f, 8f);
            pm.startSpeed = new ParticleSystem.MinMaxCurve(0.08f, 0.20f);
            pm.startSize = new ParticleSystem.MinMaxCurve(0.026f, 0.058f);
            pm.startRotation = new ParticleSystem.MinMaxCurve(0f, Mathf.PI * 2f);
            pm.startColor = new ParticleSystem.MinMaxGradient(
                new Color(1.0f, 0.65f, 0.80f, 0.95f),
                new Color(1.0f, 0.82f, 0.90f, 0.90f));
            pm.maxParticles = 60;
            pm.simulationSpace = ParticleSystemSimulationSpace.World;
            pm.prewarm = true;
            var pem = pps.emission;
            pem.rateOverTime = 11f;
            var pshape = pps.shape;
            pshape.shapeType = ParticleSystemShapeType.Box;
            pshape.position = new Vector3(0.45f, 2.5f, -0.8f);
            pshape.scale = new Vector3(3.2f, 1.2f, 2.0f);
            var pvel = pps.velocityOverLifetime;
            pvel.enabled = true;
            pvel.x = new ParticleSystem.MinMaxCurve(-0.34f, -0.12f);
            pvel.y = new ParticleSystem.MinMaxCurve(-0.36f, -0.16f);
            pvel.z = new ParticleSystem.MinMaxCurve(-0.05f, 0.05f);
            var prot = pps.rotationOverLifetime;
            prot.enabled = true;
            prot.z = new ParticleSystem.MinMaxCurve(-2.5f, 2.5f);
            var ppr = pObj.GetComponent<ParticleSystemRenderer>();
            var pMat = new Material(softParticle);
            if (petalTex != null) pMat.SetTexture("_BaseMap", petalTex);
            pMat.SetColor("_BaseColor", new Color(1.1f, 0.92f, 1.0f, 0.95f));
            PersistAsset(pMat, $"{envDir}/SakuraPetal.mat");
            ppr.sharedMaterial = pMat;
        }

        private static void BuildPostProcessing(string mood, Transform headBone, float focusDist)
        {
            var volObj = new GameObject("GlobalPostVolume");
            var vol = volObj.AddComponent<Volume>();
            vol.isGlobal = true;
            vol.priority = 10f;

            var profile = ScriptableObject.CreateInstance<VolumeProfile>();
            PersistAsset(profile, "Assets/GeneratedMaterials/Env/GlobalPostProfile.asset");

            // Selective HDR Bloom: threshold 1.18 ensures skin & white kimono STAY RAZOR-SHARP
            // while golden lantern cores, fireflies, gold filigree, and rim highlights glow dreamily!
            var bloom = profile.Add<Bloom>(true);
            AssetDatabase.AddObjectToAsset(bloom, profile);
            bloom.threshold.Override(1.18f);
            bloom.intensity.Override(0.52f);
            bloom.scatter.Override(0.68f);

            // Neutral tonemapping preserves jewel-toned anime saturation & skin warmth without ACES desaturation!
            var tonemap = profile.Add<Tonemapping>(true);
            AssetDatabase.AddObjectToAsset(tonemap, profile);
            tonemap.mode.Override(TonemappingMode.Neutral);

            var colorAdj = profile.Add<ColorAdjustments>(true);
            AssetDatabase.AddObjectToAsset(colorAdj, profile);
            colorAdj.postExposure.Override(0.02f);
            colorAdj.contrast.Override(16f);
            colorAdj.saturation.Override(16f);

            var vignette = profile.Add<Vignette>(true);
            AssetDatabase.AddObjectToAsset(vignette, profile);
            vignette.color.Override(new Color(0.05f, 0.02f, 0.09f));
            vignette.intensity.Override(0.30f);
            vignette.smoothness.Override(0.48f);

            var dof = profile.Add<DepthOfField>(true);
            AssetDatabase.AddObjectToAsset(dof, profile);
            dof.mode.Override(DepthOfFieldMode.Bokeh);
            dof.focusDistance.Override(Mathf.Max(1.0f, focusDist * 0.92f));
            dof.aperture.Override(3.8f);
            dof.focalLength.Override(55f);

            EditorUtility.SetDirty(profile);
            AssetDatabase.SaveAssets();
            vol.sharedProfile = profile;
        }

        private static string GetArg(string name)
        {
            string[] args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length - 1; i++)
            {
                if (args[i] == name) return args[i + 1];
            }
            return null;
        }
    }
}
