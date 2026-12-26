using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using UnityEngine.SceneManagement;

namespace AnimeStudio.Editor
{
    /// <summary>
    /// Builds the upgraded Witness Noir x K-Pop Demon Hunters Episode 2 Unity 6 URP Linear HDR scene:
    ///   - Real high-poly 2-story Hong Kong / Kowloon neon mall atrium (`mall_witness_noir.glb`)
    ///   - Real CAD-grade machined escalator + 1896 sloped rubber belt + 1921 comb plate (`escalator_static_hq.glb` + `escalator_parts_hq.glb`)
    ///   - Coattail-free Hu Tao (heels + sculpted Mary Jane pumps, standard loafers, and anatomical barefoot)
    ///   - Coattail-free named reacting NPCs (Furina, March 7th, Burnice, Amber) + mall shoppers & riders
    ///   - Linear HDR Neon Bloom, wet marble Reflection Probe, Bokeh DOF, subtle Chromatic Aberration,
    ///     and praised AnimeFaceSDF + AnimeToonPro shading with subtle neon Fresnel rim highlights!
    /// </summary>
    public static class Episode2Builder
    {
        private const string Ep2ScenePath = "Assets/Scenes/Episode2_Escalator.unity";
        private const string Ep2HQRoot = "Assets/StudioAssets/ep2_hq";
        private const string Ep2CharsRoot = "Assets/StudioAssets/ep2/characters";
        private const string Ep2MatDir = "Assets/GeneratedMaterials/Ep2HQ";

        private static string GetArg(string name, string fallback)
        {
            var args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length - 1; i++)
                if (string.Equals(args[i], name, StringComparison.OrdinalIgnoreCase))
                    return args[i + 1];
            return fallback;
        }

        [MenuItem("AnimeStudio/Build Episode 2 (Witness Noir HQ)")]
        public static void BuildEpisode2Menu() => BuildScene(previewMode: true, outputDir: Path.GetFullPath("output/ep2_previews"), autoQuit: false);

        public static void RenderPreviews() => RunPreviewsFromCli();
        public static void RenderFull() => RunFullFromCli();
        public static void RenderFullEpisode() => RunFullFromCli();

        public static void RunPreviewsFromCli()
        {
            string outDir = GetArg("-ep2Out", Path.GetFullPath("output/ep2_previews"));
            BuildAndPlay(previewMode: true, outputDir: outDir);
        }

        public static void RunFullFromCli()
        {
            string outDir = GetArg("-ep2Out", Path.GetFullPath("output/ep2_frames"));
            BuildAndPlay(previewMode: false, outputDir: outDir);
        }

        private static void BuildAndPlay(bool previewMode, string outputDir)
        {
            try
            {
                BuildScene(previewMode, outputDir, autoQuit: true);
                EditorApplication.isPlaying = true;
            }
            catch (Exception ex)
            {
                Debug.LogError($"[Episode2Builder] FATAL: {ex}");
                EditorApplication.Exit(1);
            }
        }

        public static void BuildScene(bool previewMode, string outputDir, bool autoQuit)
        {
            AnimeStudioCli.EnsureURPAsset();
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);

            Directory.CreateDirectory(Ep2MatDir);
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);

            // ---------------- 1. RICH CINEMATIC HONG KONG NIGHT MALL LIGHTING (DEEP CONTRAST, ZERO WASH-OUT, ZERO PURPLE HAZE!) ----------------
            RenderSettings.ambientMode = AmbientMode.Trilight;
            // Deep sapphire-midnight sky + crisp low interior bounce so highlights & characters POP with high contrast!
            RenderSettings.ambientSkyColor = new Color(0.032f, 0.048f, 0.095f);
            RenderSettings.ambientEquatorColor = new Color(0.056f, 0.054f, 0.064f);
            RenderSettings.ambientGroundColor = new Color(0.030f, 0.024f, 0.024f);
            RenderSettings.fog = true;
            RenderSettings.fogMode = FogMode.ExponentialSquared;
            RenderSettings.fogColor = new Color(0.010f, 0.020f, 0.062f);
            RenderSettings.fogDensity = 0.0028f;

            // TRUE 3-POINT FEATURE-FILM LIGHTING (Balanced warm key + crisp cool-ice back rim — silky highlights, zero white clipping!):
            var keyGo = new GameObject("WitnessKeyLight");
            var keyLight = keyGo.AddComponent<Light>();
            keyLight.type = LightType.Directional;
            keyLight.color = new Color(1.0f, 0.94f, 0.87f);
            keyLight.intensity = 1.12f;
            keyLight.shadows = LightShadows.Soft;
            keyLight.shadowStrength = 0.72f;
            keyLight.shadowBias = 0.025f;
            keyLight.shadowNormalBias = 0.25f;
            keyGo.transform.rotation = Quaternion.Euler(34f, -32f, 0f);

            var rimGo = new GameObject("NeonRimDirectional");
            var rimLight = rimGo.AddComponent<Light>();
            rimLight.type = LightType.Directional;
            rimLight.color = new Color(0.50f, 0.86f, 1.0f);
            rimLight.intensity = 0.56f;
            rimLight.shadows = LightShadows.None;
            rimGo.transform.rotation = Quaternion.Euler(22f, 148f, 0f);

            // Balanced Luxury Hong Kong Mall Practical Pools (controlled highlight ceiling — zero blown-out storefronts or white glare blobs!):
            CreateNeonPointLight("NeonLight_LobbyWarm",    new Vector3(-3.8f, 3.2f, -1.0f), new Color(1.0f, 0.80f, 0.56f), 4.2f, 11f);
            CreateNeonPointLight("NeonLight_LobbyMagenta", new Vector3(-5.8f, 3.4f,  2.6f), new Color(1.0f, 0.20f, 0.46f), 2.8f,  8f);
            CreateNeonPointLight("NeonLight_AtriumAmber",  new Vector3( 0.4f, 3.0f, -1.8f), new Color(1.0f, 0.78f, 0.54f), 4.0f, 11f);
            CreateNeonPointLight("NeonLight_CutawayCyan",  new Vector3( 1.6f, 2.5f, -2.4f), new Color(0.24f, 0.84f, 1.0f), 4.8f, 10f);
            CreateNeonPointLight("NeonLight_2F_HeroWarm",  new Vector3( 4.8f, 4.3f, -1.4f), new Color(1.0f, 0.82f, 0.58f), 4.2f, 11f);
            CreateNeonPointLight("NeonLight_2F_Magenta",   new Vector3( 4.8f, 4.8f,  3.0f), new Color(1.0f, 0.22f, 0.48f), 2.6f,  8f);
            CreateNeonPointLight("NeonLight_2F_CyanRight", new Vector3( 7.6f, 4.8f,  2.2f), new Color(0.22f, 0.84f, 1.0f), 4.0f, 10f);

            // ---------------- 2. IMPORT REAL HIGH-POLY WITNESS NOIR MALL & CAD ESCALATOR ----------------
            GameObject mallRoot = InstantiateGlb($"{Ep2HQRoot}/mall_witness_noir.glb", "MallAtrium_HQ");
            VerifyGlbAxisOrientation(mallRoot, "HKSkylineBackdrop", expectPositiveZ: true);
            HideNoirUnwantedObjects(mallRoot);
            UpgradeWitnessNoirEnvironmentMaterials(mallRoot, "MallMat");

            GameObject escStaticRoot = InstantiateGlb($"{Ep2HQRoot}/escalator_static_hq.glb", "EscalatorStatic_HQ");
            VerifyGlbAxisOrientation(escStaticRoot, "BalustradeBack", expectPositiveZ: true);
            UpgradeWitnessNoirEnvironmentMaterials(escStaticRoot, "EscMat");

            GameObject escPartsRoot = InstantiateGlb($"{Ep2HQRoot}/escalator_parts_hq.glb", "EscalatorParts_Templates");
            UpgradeWitnessNoirEnvironmentMaterials(escPartsRoot, "PartMat");
            escPartsRoot.SetActive(false);

            // Wire Episode2Escalator controller to exact imported CAD nodes
            var escGo = new GameObject("Episode2EscalatorController");
            var esc = escGo.AddComponent<Episode2Escalator>();
            esc.staticEscalatorRoot = FindNode(escStaticRoot, "Escalator_Root") ?? escStaticRoot;
            esc.belt1896Root = FindNode(escStaticRoot, "Belt1896_Root");
            // Hide ALL 15 static `Rigid*` overlay nodes in `escalator_static_hq.glb` & `mall_witness_noir.glb`
            // (previously `RigidStair_Root` didn't exist so `RigidPitBackWall`, `RigidTopSprocket`, and `RigidRailOuter_1`
            // leaked into Beat 5/6 sprockets AND poked straight up through the escalator step behind Hu Tao's bare feet in Beat 7A!)
            HideNodesStartingWith(escStaticRoot, "Rigid");
            HideNodesStartingWith(mallRoot, "Rigid");
            esc.rigidStairRoot = null;
            esc.frontBalustrade = FindNode(escStaticRoot, "BalustradeFront");
            esc.frontMezzCornerRoot = FindNode(mallRoot, "FrontMezzCorner_Root");
            esc.trussSoffitRoot = FindNode(escStaticRoot, "TrussSoffit_Root");
            esc.combPlateRoot = FindNode(escStaticRoot, "CombPlate_Root");
            esc.openGapRoot = FindNode(escStaticRoot, "OpenGapHazard_Root");
            esc.pitCoverObj = FindNode(mallRoot, "EscalatorPitCover");
            esc.topHatchObj = FindNode(mallRoot, "TopHatch_Root");
            esc.rigidLipObj = FindNode(mallRoot, "RigidLandingLip");

            esc.mainTopShaft = FindNodeTransform(escStaticRoot, "MainTopShaft");
            esc.botShaft = FindNodeTransform(escStaticRoot, "BotDriveShaft");
            esc.bullGearHub = FindNodeTransform(escStaticRoot, "BullGearHub");
            esc.motorPinionShaft = FindNodeTransform(escStaticRoot, "MotorPinionShaft");

            esc.stepPrefab = FindNode(escPartsRoot, "Prefab_Step");
            esc.chainInnerPrefab = FindNode(escPartsRoot, "Prefab_ChainInner");
            esc.chainOuterPrefab = FindNode(escPartsRoot, "Prefab_ChainOuter");
            esc.beltSlatPrefab = FindNode(escPartsRoot, "Prefab_BeltSlat");

            // Wire realistic industrial steel materials for selective narration-synced highlights (default = realistic steel!)
            WireEscalatorHighlightMaterials(esc, escStaticRoot, escPartsRoot);

            // 3D Dizzy Stars FX & Crimson Toe-Pain Starburst FX
            GameObject dizzyPrefab = FindNode(escPartsRoot, "Prefab_DizzyStar");
            GameObject dizzyFxRoot = BuildDizzyStarsFX(dizzyPrefab);
            GameObject toePainFxRoot = BuildToePainStarburstFX();

            // Real-time URP Reflection Probe for glossy wet-sheen neon reflections on dark marble floors!
            var probeGo = new GameObject("WitnessReflectionProbe");
            probeGo.transform.position = new Vector3(0.5f, 2.2f, 0.8f);
            var probe = probeGo.AddComponent<ReflectionProbe>();
            probe.mode = ReflectionProbeMode.Realtime;
            probe.refreshMode = ReflectionProbeRefreshMode.OnAwake;
            probe.timeSlicingMode = ReflectionProbeTimeSlicingMode.NoTimeSlicing;
            probe.size = new Vector3(28f, 10f, 16f);
            probe.resolution = 256;
            probe.intensity = 1.15f;
            probe.hdr = true;

            // ---------------- 3. LOAD COATTAIL-FREE HEROES & NPCs + SCULPTED HIGH HEELS ----------------
            string sdfTexPath = "Assets/StudioAssets/face_sdf.png";

            // Hu Tao Beat 1 (100% BAKED single-mesh seamless knee-socks + Mary Jane stiletto pumps inside hu_tao_heels_seamless.pmx — ZERO shoe detachment possible!)
            GameObject huTaoHeels = SpawnStyledPmx(
                $"{Ep2CharsRoot}/hu_tao/hu_tao_heels_seamless.pmx",
                "HuTao_Heels",
                1.56f,
                sdfTexPath,
                "Assets/GeneratedMaterials/Ep2HQ/HuTaoHeels");
            GameObject heelL = null;
            GameObject heelR = null;

            // Hu Tao Main (Beats 2-6 & 7B-8, Coattail stripped!)
            GameObject huTaoMain = SpawnStyledPmx(
                $"{Ep2CharsRoot}/hu_tao/hu_tao_nocoattail.pmx",
                "HuTao_Main",
                1.56f,
                sdfTexPath,
                "Assets/GeneratedMaterials/Ep2HQ/HuTaoMain");

            // Hu Tao Barefoot (Beat 7A, Coattail stripped + anatomical bare feet!)
            GameObject huTaoBare = SpawnStyledPmx(
                $"{Ep2CharsRoot}/hu_tao/hu_tao_barefoot_nocoattail.pmx",
                "HuTao_Barefoot",
                1.56f,
                sdfTexPath,
                "Assets/GeneratedMaterials/Ep2HQ/HuTaoBarefoot");

            // Disable wild Bullet 2.75 rigid-body physics on all 3 Hu Tao rigs so front cheek locks NEVER whip horizontally
            // across her mouth/nose (Episode2Director drives silky deterministic procedural sway on her back twin-tails instead!)
            if (huTaoHeels != null) DisableMmdLivePhysics(huTaoHeels);
            if (huTaoMain != null) DisableMmdLivePhysics(huTaoMain);
            if (huTaoBare != null) DisableMmdLivePhysics(huTaoBare);

            // Named Reacting NPCs (all coattail-free! Disable live Bullet hair/skirt physics on reacting NPCs so side curls & skirts NEVER clip/explode during acting!)
            GameObject furina = SpawnStyledPmx($"{Ep2CharsRoot}/furina/furina_nocoattail.pmx", "NPC_Furina", 1.56f, sdfTexPath, "Assets/GeneratedMaterials/Ep2HQ/Furina");
            if (furina != null) DisableMmdLivePhysics(furina);
            GameObject march7 = SpawnStyledPmx($"{Ep2CharsRoot}/march_7th/三月七 1.0.pmx", "NPC_March7th", 1.58f, sdfTexPath, "Assets/GeneratedMaterials/Ep2HQ/March7th");
            if (march7 != null) DisableMmdLivePhysics(march7);
            GameObject burnice = SpawnStyledPmx($"{Ep2CharsRoot}/burnice/柏妮思.pmx", "NPC_Burnice", 1.58f, sdfTexPath, "Assets/GeneratedMaterials/Ep2HQ/Burnice");
            if (burnice != null) DisableMmdLivePhysics(burnice);
            GameObject amber = SpawnStyledPmx($"{Ep2CharsRoot}/amber/安柏.pmx", "NPC_Amber", 1.58f, sdfTexPath, "Assets/GeneratedMaterials/Ep2HQ/Amber");
            if (amber != null) DisableMmdLivePhysics(amber);

            // Busy, Alive 18-Character Mall Shopper Crowd across 1F Lobby, 2F Balcony & 2F East Landing
            // + 4 Grounded Escalator Riders (all 21/21 verified Humanoid rigs, coattail-free, shared styled materials — ZERO hot-pink!)
            string[] crowdPmxs =
            {
                FindCharacterPmx($"{Ep2CharsRoot}/belle"),
                $"{Ep2CharsRoot}/yoimiya/yoimiya_nocoattail.pmx",
                $"{Ep2CharsRoot}/furina/furina_nocoattail.pmx",
                $"{Ep2CharsRoot}/march_7th/三月七 1.0.pmx",
                $"{Ep2CharsRoot}/burnice/柏妮思.pmx",
                $"{Ep2CharsRoot}/amber/安柏.pmx",
            };
            float[] crowdHeights = { 1.58f, 1.57f, 1.56f, 1.58f, 1.58f, 1.58f };

            // Style each unique crowd character ONCE and share its saved .mat assets across duplicates!
            // (Prevents AssetDatabase.DeleteAsset from wiping materials referenced by earlier crowd instances!)
            var slotSharedMats = new Dictionary<int, Material[][]>();

            var shoppersList = new List<GameObject>();
            for (int ci = 0; ci < 24; ci++)
            {
                int slot = ci % crowdPmxs.Length;
                string pmx = crowdPmxs[slot];
                if (string.IsNullOrEmpty(pmx) || !File.Exists(pmx)) continue;
                GameObject sh = SpawnOrReuseCrowdPmx(pmx, $"MallShopper_{ci:D2}", crowdHeights[slot], sdfTexPath, slot, slotSharedMats);
                if (sh != null)
                {
                    DisableMmdLivePhysics(sh);
                    shoppersList.Add(sh);
                }
            }

            var ridersList = new List<GameObject>();
            for (int ri = 0; ri < 4; ri++)
            {
                int slot = (ri + 1) % crowdPmxs.Length;
                string pmx = crowdPmxs[slot];
                if (string.IsNullOrEmpty(pmx) || !File.Exists(pmx)) continue;
                GameObject rd = SpawnOrReuseCrowdPmx(pmx, $"EscRider_{ri:D2}", crowdHeights[slot], sdfTexPath, slot, slotSharedMats);
                if (rd != null)
                {
                    DisableMmdLivePhysics(rd);
                    ridersList.Add(rd);
                }
            }

            // ---------------- 4. CAMERA & LINEAR HDR WITNESS NOIR POST-PROCESSING ----------------
            var camGo = new GameObject("MainCamera");
            camGo.tag = "MainCamera";
            var cam = camGo.AddComponent<Camera>();
            cam.clearFlags = CameraClearFlags.SolidColor;
            cam.backgroundColor = new Color(0.010f, 0.020f, 0.062f);
            cam.nearClipPlane = 0.06f;
            cam.farClipPlane = 120f;
            cam.fieldOfView = 36f;
            cam.allowHDR = true;
            cam.allowMSAA = true;
            cam.enabled = false; // Manual deterministic rendering via Episode2Director

            var camData = camGo.AddComponent<UniversalAdditionalCameraData>();
            camData.renderPostProcessing = true;
            camData.antialiasing = AntialiasingMode.SubpixelMorphologicalAntiAliasing;
            camData.antialiasingQuality = AntialiasingQuality.High;

            Volume postVol = CreateWitnessNoirPostVolume();

            // Load Mixamo Macarena Dance clip for Beat 8 Finale
            AnimationClip macarenaClip = LoadMacarenaClip();

            // Dedicated Hero Follow Spot Light (magazine-cover separation & warm key tracking active Hu Tao per beat!)
            var heroSpotGo = new GameObject("HeroCinemaSpotLight");
            var heroSpot = heroSpotGo.AddComponent<Light>();
            heroSpot.type = LightType.Spot;
            heroSpot.color = new Color(1.0f, 0.94f, 0.88f);
            heroSpot.intensity = 2.8f;
            heroSpot.range = 6.5f;
            heroSpot.spotAngle = 48f;
            heroSpot.innerSpotAngle = 24f;
            heroSpot.shadows = LightShadows.None;

            // ---------------- 5. WIRE EPISODE 2 DIRECTOR ----------------
            var dirGo = new GameObject("Episode2Director");
            var dir = dirGo.AddComponent<Episode2Director>();
            dir.previewMode = previewMode;
            dir.outputDir = outputDir;
            dir.width = 1080;
            dir.height = 1920;
            dir.fps = 24;
            dir.totalDuration = 126.24f;
            dir.previewWarmupFrames = 32;
            dir.autoQuitOnFinish = autoQuit;
            dir.renderCamera = cam;
            dir.postVolume = postVol;
            dir.heroSpotLight = heroSpot;
            dir.escalator = esc;
            dir.huTaoHeels = huTaoHeels;
            dir.huTaoMain = huTaoMain;
            dir.huTaoBarefoot = huTaoBare;
            dir.highHeelL = heelL;
            dir.highHeelR = heelR;
            dir.dizzyStarsFx = dizzyFxRoot;
            dir.toePainFx = toePainFxRoot;
            dir.furinaNpc = furina;
            dir.march7thNpc = march7;
            dir.burniceNpc = burnice;
            dir.amberNpc = amber;
            dir.mallShoppers = shoppersList;
            dir.escalatorRiders = ridersList;
            dir.macarenaClip = macarenaClip;

            AssetDatabase.SaveAssets();
            Directory.CreateDirectory(Path.GetDirectoryName(Ep2ScenePath));
            EditorSceneManager.SaveScene(scene, Ep2ScenePath);
            Debug.Log($"[Episode2Builder] Built upgraded Witness Noir HQ Episode 2 scene cleanly -> {Ep2ScenePath}");
        }

        private static GameObject InstantiateGlb(string assetPath, string instanceName)
        {
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(assetPath);
            if (prefab == null)
            {
                Debug.LogError($"[Episode2Builder] Missing GLB prefab at {assetPath}!");
                return new GameObject(instanceName);
            }
            var inst = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
            inst.name = instanceName;
            inst.transform.position = Vector3.zero;
            inst.transform.rotation = Quaternion.identity;
            inst.transform.localScale = Vector3.one;
            return inst;
        }

        private static void VerifyGlbAxisOrientation(GameObject root, string probeChildName, bool expectPositiveZ)
        {
            Transform tr = FindNodeTransform(root, probeChildName);
            if (tr == null) return;
            Debug.Log($"[Episode2Builder] GLB Axis Check '{probeChildName}' pos={tr.position}");
            if ((expectPositiveZ && tr.position.z < -0.05f) || (!expectPositiveZ && tr.position.z > 0.05f))
            {
                root.transform.rotation = Quaternion.Euler(0f, 180f, 0f);
                Debug.Log($"[Episode2Builder] Applied 180Y correction to '{root.name}' -> new pos={tr.position}");
            }
        }

        private static void HideNoirUnwantedObjects(GameObject mallRoot)
        {
            if (mallRoot == null) return;
            int hidden = 0;
            foreach (var t in mallRoot.GetComponentsInChildren<Transform>(true))
            {
                string n = t.name;
                // Disable daytime skylight sunbeam shafts, irrelevant yellow 'Wet Floor' caution signs,
                // AND bare-floor potless 1F twig plants (`MallPlantCC0_1/2`) visible under the Beat 6 sprocket!
                if (n.IndexOf("SunbeamShaft", StringComparison.OrdinalIgnoreCase) >= 0 ||
                    n.IndexOf("Sunbeam", StringComparison.OrdinalIgnoreCase) >= 0 ||
                    n.IndexOf("CautionSign", StringComparison.OrdinalIgnoreCase) >= 0 ||
                    string.Equals(n, "MallPlantCC0_1", StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(n, "MallPlantCC0_2", StringComparison.OrdinalIgnoreCase))
                {
                    t.gameObject.SetActive(false);
                    hidden++;
                }
            }
            Debug.Log($"[Episode2Builder] Hidden {hidden} SunbeamShaft / obstructing 2F sign meshes.");
        }

        private static void HideNodesStartingWith(GameObject root, string prefix)
        {
            if (root == null) return;
            int count = 0;
            foreach (var t in root.GetComponentsInChildren<Transform>(true))
            {
                if (t.name.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                {
                    t.gameObject.SetActive(false);
                    count++;
                }
            }
            Debug.Log($"[Episode2Builder] Hidden {count} '{prefix}*' overlay meshes under '{root.name}'.");
        }

        private static GameObject FindNode(GameObject root, string nameExactOrContains)
        {
            var t = FindNodeTransform(root, nameExactOrContains);
            return t != null ? t.gameObject : null;
        }

        private static Transform FindNodeTransform(GameObject root, string nameExactOrContains)
        {
            if (root == null) return null;
            foreach (var t in root.GetComponentsInChildren<Transform>(true))
                if (string.Equals(t.name, nameExactOrContains, StringComparison.OrdinalIgnoreCase))
                    return t;
            foreach (var t in root.GetComponentsInChildren<Transform>(true))
                if (t.name.IndexOf(nameExactOrContains, StringComparison.OrdinalIgnoreCase) >= 0)
                    return t;
            return null;
        }

        private static string FindCharacterPmx(string folder)
        {
            if (!Directory.Exists(folder)) return null;
            var pmxs = Directory.GetFiles(folder, "*.pmx").OrderByDescending(f => new FileInfo(f).Length).ToArray();
            return pmxs.Length > 0 ? pmxs[0].Replace("\\", "/") : null;
        }

        private static GameObject SpawnOrReuseCrowdPmx(
            string pmxPath, string name, float targetHeight, string sdfTexPath,
            int slot, Dictionary<int, Material[][]> slotCache)
        {
            if (!slotCache.TryGetValue(slot, out var cachedMats))
            {
                var first = SpawnStyledPmx(pmxPath, name, targetHeight, sdfTexPath, $"Assets/GeneratedMaterials/Ep2HQ/Crowd_{slot}");
                if (first != null)
                {
                    var rends = first.GetComponentsInChildren<Renderer>(true);
                    var arr = new Material[rends.Length][];
                    for (int i = 0; i < rends.Length; i++)
                        arr[i] = rends[i].sharedMaterials;
                    slotCache[slot] = arr;
                }
                return first;
            }

            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(pmxPath);
            if (prefab == null) return null;
            var go = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
            go.name = name;
            go.transform.position = Vector3.zero;
            go.transform.rotation = Quaternion.identity;

            var smrs = go.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            Bounds b = new Bounds(Vector3.zero, Vector3.zero);
            bool hasB = false;
            foreach (var s in smrs)
            {
                s.updateWhenOffscreen = true;
                if (!hasB) { b = s.bounds; hasB = true; }
                else b.Encapsulate(s.bounds);
            }
            if (hasB && b.size.y > 0.2f)
                go.transform.localScale = Vector3.one * (targetHeight / b.size.y);

            var dstRends = go.GetComponentsInChildren<Renderer>(true);
            for (int i = 0; i < dstRends.Length && i < cachedMats.Length; i++)
                dstRends[i].sharedMaterials = cachedMats[i];

            var fsd = go.AddComponent<FaceShadowDriver>();
            var anim = go.GetComponentInChildren<Animator>();
            if (anim != null && anim.isHuman)
                fsd.headBone = anim.GetBoneTransform(HumanBodyBones.Head);
            fsd.CalibrateBasisFromRoot();

            DisableMmdFootIKKeepBulletPhysics(go);
            return go;
        }

        private static GameObject SpawnStyledPmx(string pmxPath, string name, float targetHeight, string sdfTexPath, string matDir)
        {
            if (string.IsNullOrEmpty(pmxPath) || !File.Exists(pmxPath))
            {
                Debug.LogWarning($"[Episode2Builder] Missing PMX: {pmxPath}");
                return null;
            }
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(pmxPath);
            if (prefab == null)
            {
                Debug.LogError($"[Episode2Builder] Could not load PMX prefab: {pmxPath}");
                return null;
            }
            var go = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
            go.name = name;
            go.transform.position = Vector3.zero;
            go.transform.rotation = Quaternion.identity;

            // Normalize exact character height cleanly
            var smrs = go.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            Bounds b = new Bounds(Vector3.zero, Vector3.zero);
            bool hasB = false;
            foreach (var s in smrs)
            {
                s.updateWhenOffscreen = true;
                if (!hasB) { b = s.bounds; hasB = true; }
                else b.Encapsulate(s.bounds);
            }
            if (hasB && b.size.y > 0.2f)
            {
                float sc = targetHeight / b.size.y;
                go.transform.localScale = Vector3.one * sc;
            }

            // Style with our praised crisp 2D AnimeFaceSDF + AnimeToonPro shader + subtle KPDH neon rim!
            AnimeMaterialStyler.StyleCharacter(go, sdfTexPath, matDir);
            ApplyWitnessNeonRimTint(go);

            // Attach FaceShadowDriver for spotless 3D head-space SDF face shadow
            var fsd = go.AddComponent<FaceShadowDriver>();
            var anim = go.GetComponentInChildren<Animator>();
            if (anim != null && anim.isHuman)
            {
                fsd.headBone = anim.GetBoneTransform(HumanBodyBones.Head);
            }
            fsd.CalibrateBasisFromRoot();

            // Disable MMD Foot-IK snap-back while preserving live Bullet 2.75 hair physics!
            DisableMmdFootIKKeepBulletPhysics(go);

            return go;
        }

        private static void ApplyWitnessNeonRimTint(GameObject characterRoot)
        {
            // Keep approved crisp anime look on skin/face/eyes; give clothes & hair a refined cool neon rim
            foreach (var rend in characterRoot.GetComponentsInChildren<Renderer>(true))
            {
                foreach (var m in rend.sharedMaterials)
                {
                    if (m == null || m.shader == null) continue;
                    if (m.shader.name == "AnimeStudio/AnimeToonPro")
                    {
                        string low = m.name.ToLowerInvariant();
                        bool isSkinOrEye = low.Contains("skin") || low.Contains("hada") || low.Contains("bare") || low.Contains("eye") || low.Contains("face") || low.Contains("men");
                        if (!isSkinOrEye && m.HasProperty("_RimColor"))
                        {
                            m.SetColor("_RimColor", new Color(0.62f, 0.86f, 1.0f, 1f));
                            if (m.HasProperty("_RimStrength")) m.SetFloat("_RimStrength", 0.34f);
                            EditorUtility.SetDirty(m);
                        }
                    }
                }
            }
        }

        private static void StyleHeelMeshesAnime(GameObject heelRoot, string matDir)
        {
            if (heelRoot == null) return;
            Directory.CreateDirectory(matDir);
            Shader toonShader = Shader.Find("AnimeStudio/AnimeToonPro");
            if (toonShader == null) return;

            int idx = 0;
            int meshIdx = 0;
            foreach (var rend in heelRoot.GetComponentsInChildren<Renderer>(true))
            {
                var mf = rend.GetComponent<MeshFilter>();
                Mesh trimmedMesh = null;
                if (mf != null && mf.sharedMesh != null)
                {
                    trimmedMesh = UnityEngine.Object.Instantiate(mf.sharedMesh);
                    trimmedMesh.name = mf.sharedMesh.name + "_NoDupSock";
                }

                var mats = rend.sharedMaterials;
                bool strippedAny = false;
                for (int i = 0; i < mats.Length; i++)
                {
                    Material src = mats[i];
                    if (src == null) continue;
                    string low = src.name.ToLowerInvariant();
                    bool isLacquer = low.Contains("lacquer");
                    bool isCrimson = low.Contains("crimson") || low.Contains("sole");
                    bool isGold = low.Contains("gold") || low.Contains("buckle");
                    bool isHeelTap = low.Contains("tap");
                    bool isDupSock = !isLacquer && !isCrimson && !isGold && !isHeelTap;

                    if (isDupSock && trimmedMesh != null && i < trimmedMesh.subMeshCount)
                    {
                        // Duplicate sock primitive is now permanently fused & smoothly skin-stitched into hu_tao_heels_seamless.pmx!
                        trimmedMesh.SetTriangles(Array.Empty<int>(), i);
                        strippedAny = true;
                    }

                    Material m = new Material(toonShader);
                    Texture tex = src.HasProperty("_BaseMap") ? src.GetTexture("_BaseMap") : (src.HasProperty("_MainTex") ? src.GetTexture("_MainTex") : null);
                    Color baseCol = src.HasProperty("_BaseColor") ? src.GetColor("_BaseColor") : (src.HasProperty("_Color") ? src.GetColor("_Color") : Color.white);

                    if (tex != null) m.SetTexture("_BaseMap", tex);
                    m.SetColor("_BaseColor", baseCol);

                    if (isLacquer)
                    {
                        m.SetColor("_BaseColor", new Color(0.12f, 0.048f, 0.062f, 1f));
                        m.SetColor("_ShadowColor", new Color(0.045f, 0.022f, 0.032f, 1f));
                        m.SetFloat("_ShadowBlur", 0.065f);
                        m.SetFloat("_SpecIntensity", 0.58f);
                        m.SetFloat("_SpecPower", 72f);
                        m.SetFloat("_RimIntensity", 0.38f);
                        m.SetColor("_RimColor", new Color(1.0f, 0.86f, 0.90f, 1f));
                        m.SetColor("_OutlineColor", new Color(0.05f, 0.025f, 0.03f, 1f));
                        m.SetFloat("_OutlineWidth", 0.12f);
                    }
                    else if (isCrimson)
                    {
                        m.SetColor("_BaseColor", new Color(0.76f, 0.06f, 0.10f, 1f));
                        m.SetColor("_ShadowColor", new Color(0.36f, 0.025f, 0.04f, 1f));
                        m.SetFloat("_ShadowBlur", 0.065f);
                        m.SetFloat("_SpecIntensity", 0.24f);
                        m.SetFloat("_RimIntensity", 0.22f);
                        m.SetColor("_OutlineColor", new Color(0.08f, 0.025f, 0.03f, 1f));
                        m.SetFloat("_OutlineWidth", 0.11f);
                    }
                    else if (isGold)
                    {
                        m.SetColor("_BaseColor", new Color(0.98f, 0.78f, 0.26f, 1f));
                        m.SetColor("_ShadowColor", new Color(0.56f, 0.36f, 0.12f, 1f));
                        m.SetFloat("_ShadowBlur", 0.05f);
                        m.SetFloat("_SpecIntensity", 0.62f);
                        m.SetColor("_OutlineColor", new Color(0.08f, 0.04f, 0.02f, 1f));
                        m.SetFloat("_OutlineWidth", 0.09f);
                    }
                    else if (isHeelTap)
                    {
                        // Realistic dark rubber stiletto heel tap (not white!)
                        m.SetColor("_BaseColor", new Color(0.09f, 0.08f, 0.09f, 1f));
                        m.SetColor("_ShadowColor", new Color(0.04f, 0.035f, 0.04f, 1f));
                        m.SetFloat("_ShadowBlur", 0.06f);
                        m.SetFloat("_SpecIntensity", 0.12f);
                        m.SetFloat("_OutlineWidth", 0.08f);
                    }
                    else
                    {
                        m.SetColor("_BaseColor", new Color(0.98f, 0.96f, 0.96f, 1f));
                        m.SetColor("_ShadowColor", new Color(0.72f, 0.70f, 0.72f, 1f));
                        m.SetFloat("_ShadowBlur", 0.065f);
                        m.SetFloat("_SpecIntensity", 0.0f);
                        m.SetFloat("_OutlineWidth", 0.0f);
                    }

                    string matPath = $"{matDir}/HeelMat_{idx++:D2}.mat";
                    AssetDatabase.CreateAsset(m, matPath);
                    mats[i] = AssetDatabase.LoadAssetAtPath<Material>(matPath);
                }

                if (strippedAny && mf != null && trimmedMesh != null)
                {
                    string meshPath = $"{matDir}/HeelMesh_{meshIdx++:D2}.asset";
                    AssetDatabase.CreateAsset(trimmedMesh, meshPath);
                    mf.sharedMesh = AssetDatabase.LoadAssetAtPath<Mesh>(meshPath);
                }
                else if (trimmedMesh != null)
                {
                    UnityEngine.Object.DestroyImmediate(trimmedMesh);
                }
                rend.sharedMaterials = mats;
            }
        }

        private static Texture2D LoadNormalMap(string assetPath)
        {
            if (!File.Exists(assetPath)) return null;
            var imp = AssetImporter.GetAtPath(assetPath) as TextureImporter;
            if (imp != null && imp.textureType != TextureImporterType.NormalMap)
            {
                imp.textureType = TextureImporterType.NormalMap;
                imp.SaveAndReimport();
            }
            return AssetDatabase.LoadAssetAtPath<Texture2D>(assetPath);
        }

        private static void UpgradeWitnessNoirEnvironmentMaterials(GameObject root, string prefix)
        {
            if (root == null) return;
            Shader urpLit = Shader.Find("Universal Render Pipeline/Lit");
            if (urpLit == null) return;

            // Load real 2K PBR tile/metal/wood textures for rich tactile surface detail!
            Texture2D marbleDiff = AssetDatabase.LoadAssetAtPath<Texture2D>("Assets/StudioAssets/ep2/textures/marble_tiles/diffuse.jpg");
            Texture2D marbleNor  = LoadNormalMap("Assets/StudioAssets/ep2/textures/marble_tiles/nor_gl.jpg");
            Texture2D metalDiff  = AssetDatabase.LoadAssetAtPath<Texture2D>("Assets/StudioAssets/ep2/textures/metal_plate_02/diffuse.jpg");
            Texture2D metalNor   = LoadNormalMap("Assets/StudioAssets/ep2/textures/metal_plate_02/nor_gl.jpg");
            Texture2D woodDiff   = AssetDatabase.LoadAssetAtPath<Texture2D>("Assets/StudioAssets/ep2/textures/american_walnut_veneer/diffuse.jpg");
            Texture2D woodNor    = LoadNormalMap("Assets/StudioAssets/ep2/textures/american_walnut_veneer/nor_gl.jpg");

            var matCache = new Dictionary<Material, Material>();
            int idx = 0;

            foreach (var rend in root.GetComponentsInChildren<Renderer>(true))
            {
                var mats = rend.sharedMaterials;
                bool changed = false;

                for (int i = 0; i < mats.Length; i++)
                {
                    Material src = mats[i];
                    if (src == null) continue;
                    if (matCache.TryGetValue(src, out Material cached))
                    {
                        mats[i] = cached;
                        changed = true;
                        continue;
                    }

                    string nm = src.name;
                    string low = nm.ToLowerInvariant();
                    Material m = new Material(urpLit);
                    m.name = $"{prefix}_{idx:D3}_{nm}";

                    Texture baseTex = src.HasProperty("_BaseMap") ? src.GetTexture("_BaseMap") : (src.HasProperty("_MainTex") ? src.GetTexture("_MainTex") : null);
                    Texture emTex = src.HasProperty("_EmissionMap") ? src.GetTexture("_EmissionMap") : null;
                    Color baseCol = src.HasProperty("_BaseColor") ? src.GetColor("_BaseColor") : (src.HasProperty("_Color") ? src.GetColor("_Color") : Color.white);
                    Color emCol = src.HasProperty("_EmissionColor") ? src.GetColor("_EmissionColor") : Color.black;
                    float metallic = src.HasProperty("_Metallic") ? src.GetFloat("_Metallic") : 0f;
                    float smooth = src.HasProperty("_Smoothness") ? src.GetFloat("_Smoothness") : 0.45f;

                    if (baseTex != null) m.SetTexture("_BaseMap", baseTex);
                    m.SetColor("_BaseColor", baseCol);
                    m.SetFloat("_Metallic", metallic);
                    m.SetFloat("_Smoothness", smooth);

                    bool isGlass = low.Contains("glass") || low.Contains("skylightglass") || baseCol.a < 0.85f;
                    bool isBokeh = low.Contains("bokeh");
                    bool isNeonBlade = low.Contains("neonblade") || low.Contains("kioskscreen") || low.Contains("vendingmat");
                    bool isSkyline = low.Contains("skyline");
                    bool isFloor = low.Contains("marblefloor") || low.Contains("witnessmarble") || low.Contains("terrazzo");
                    bool isEmissiveSign = low.Contains("_fg") || low.Contains("ledcove") || low.Contains("lampglow") || low.Contains("shopglow") || low.Contains("glow_");
                    bool isPitDark = low.Contains("pitdark") || low.Contains("pitconcrete");
                    bool isSafetyYellow = low.Contains("safetyyellow") || low.Contains("caution");
                    bool isStepMetal = low.Contains("stepmetal");
                    bool isStepCleat = low.Contains("stepcleat");
                    bool isHandrail = low.Contains("handrail");
                    bool isRubberBelt = low.Contains("rubberbelt") || low.Contains("belt");
                    bool isMotorTeal = low.Contains("motorteal");
                    bool isCopper = low.Contains("copper");
                    bool isChainPlate = low.Contains("chainplate") || low.Contains("drivechain");
                    bool isChainRoller = low.Contains("chainroller") || low.Contains("chrome");
                    bool isDarkSteel = low.Contains("darksteel") || low.Contains("trussgirder") || low.Contains("trusssteel");
                    bool isBrushedSteel = low.Contains("brushedsteel") || low.Contains("trusspanel");
                    bool isCyanRail = low.Contains("cyan");
                    bool isGoldMech = low.Contains("gold") || low.Contains("brass") || low.Contains("sprocket");
                    bool isDarkArch = low.Contains("column") || low.Contains("wall") || low.Contains("slate") || low.Contains("ceiling") || low.Contains("vault") || low.Contains("skylightsteel");

                    if (isGlass)
                    {
                        m.SetFloat("_Surface", 1f);
                        m.SetFloat("_Blend", 0f);
                        m.SetInt("_SrcBlend", (int)BlendMode.SrcAlpha);
                        m.SetInt("_DstBlend", (int)BlendMode.OneMinusSrcAlpha);
                        m.SetInt("_ZWrite", 0);
                        m.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
                        m.renderQueue = 3000;
                        // Clean low-glare architectural balustrade glass (eliminates blown-out white specular blobs in p5!)
                        m.SetColor("_BaseColor", new Color(0.32f, 0.58f, 0.72f, 0.14f));
                        m.SetFloat("_Smoothness", 0.68f);
                        m.SetFloat("_Metallic", 0.03f);
                    }
                    else if (isPitDark)
                    {
                        // Deep pitch-dark non-reflective recessed mechanical pit (ZERO mirror ceiling reflections in Beat 7A!)
                        m.SetColor("_BaseColor", new Color(0.016f, 0.018f, 0.024f, 1f));
                        m.SetFloat("_Metallic", 0.0f);
                        m.SetFloat("_Smoothness", 0.08f);
                    }
                    else if (isSafetyYellow)
                    {
                        // Crisp authentic powder-coated escalator safety yellow trim
                        m.SetColor("_BaseColor", new Color(0.92f, 0.68f, 0.06f, 1f));
                        m.SetFloat("_Metallic", 0.05f);
                        m.SetFloat("_Smoothness", 0.46f);
                    }
                    else if (isStepMetal)
                    {
                        // Heavy die-cast machined dark titanium-aluminum escalator step risers & bodies (shows crisp mechanical detail under ACES!)
                        if (metalDiff != null) m.SetTexture("_BaseMap", metalDiff);
                        if (metalNor != null) { m.SetTexture("_BumpMap", metalNor); m.SetFloat("_BumpScale", 0.50f); m.EnableKeyword("_NORMALMAP"); }
                        m.SetColor("_BaseColor", new Color(0.35f, 0.38f, 0.43f, 1f));
                        m.SetFloat("_Metallic", 0.76f);
                        m.SetFloat("_Smoothness", 0.54f);
                    }
                    else if (isStepCleat)
                    {
                        // Machined brushed gunmetal ribbed step tread teeth
                        if (metalNor != null) { m.SetTexture("_BumpMap", metalNor); m.SetFloat("_BumpScale", 0.35f); m.EnableKeyword("_NORMALMAP"); }
                        m.SetColor("_BaseColor", new Color(0.40f, 0.43f, 0.48f, 1f));
                        m.SetFloat("_Metallic", 0.84f);
                        m.SetFloat("_Smoothness", 0.58f);
                    }
                    else if (isHandrail)
                    {
                        // Matte-satin black vulcanized rubber handrail
                        m.SetColor("_BaseColor", new Color(0.055f, 0.058f, 0.068f, 1f));
                        m.SetFloat("_Metallic", 0.02f);
                        m.SetFloat("_Smoothness", 0.40f);
                    }
                    else if (isRubberBelt)
                    {
                        // Ribbed charcoal-slate 1896 conveyor belt rubber (readable tactile tread detail, not flat crushed black!)
                        if (metalNor != null) { m.SetTexture("_BumpMap", metalNor); m.SetFloat("_BumpScale", 0.90f); m.EnableKeyword("_NORMALMAP"); }
                        m.SetTextureScale("_BumpMap", new Vector2(8f, 8f));
                        m.SetColor("_BaseColor", new Color(0.16f, 0.17f, 0.19f, 1f));
                        m.SetFloat("_Metallic", 0.04f);
                        m.SetFloat("_Smoothness", 0.34f);
                    }
                    else if (isMotorTeal)
                    {
                        // Realistic industrial cast-iron dark slate electric motor housing (flashes ONLY when motor is mentioned!)
                        if (metalNor != null) { m.SetTexture("_BumpMap", metalNor); m.SetFloat("_BumpScale", 0.55f); m.EnableKeyword("_NORMALMAP"); }
                        m.SetColor("_BaseColor", new Color(0.20f, 0.24f, 0.28f, 1f));
                        m.SetFloat("_Metallic", 0.45f);
                        m.SetFloat("_Smoothness", 0.44f);
                    }
                    else if (isCopper)
                    {
                        // Burnished copper windings
                        m.SetColor("_BaseColor", new Color(0.82f, 0.40f, 0.20f, 1f));
                        m.SetFloat("_Metallic", 0.92f);
                        m.SetFloat("_Smoothness", 0.68f);
                    }
                    else if (isChainPlate)
                    {
                        // Oiled hardened-steel figure-8 roller chain plates
                        if (metalNor != null) { m.SetTexture("_BumpMap", metalNor); m.SetFloat("_BumpScale", 0.35f); m.EnableKeyword("_NORMALMAP"); }
                        m.SetColor("_BaseColor", new Color(0.24f, 0.22f, 0.20f, 1f));
                        m.SetFloat("_Metallic", 0.85f);
                        m.SetFloat("_Smoothness", 0.56f);
                    }
                    else if (isChainRoller)
                    {
                        // Precision machined steel rollers, drive shafts & 1921 comb teeth
                        m.SetColor("_BaseColor", new Color(0.68f, 0.71f, 0.76f, 1f));
                        m.SetFloat("_Metallic", 0.92f);
                        m.SetFloat("_Smoothness", 0.72f);
                    }
                    else if (isDarkSteel)
                    {
                        // Heavy structural dark gunmetal steel Warren truss & framing
                        if (metalDiff != null) m.SetTexture("_BaseMap", metalDiff);
                        if (metalNor != null) { m.SetTexture("_BumpMap", metalNor); m.SetFloat("_BumpScale", 0.55f); m.EnableKeyword("_NORMALMAP"); }
                        m.SetColor("_BaseColor", new Color(0.14f, 0.16f, 0.20f, 1f));
                        m.SetFloat("_Metallic", 0.72f);
                        m.SetFloat("_Smoothness", 0.42f);
                    }
                    else if (isBrushedSteel)
                    {
                        // Architectural satin brushed stainless steel skirt & cladding
                        if (metalDiff != null) m.SetTexture("_BaseMap", metalDiff);
                        if (metalNor != null) { m.SetTexture("_BumpMap", metalNor); m.SetFloat("_BumpScale", 0.42f); m.EnableKeyword("_NORMALMAP"); }
                        m.SetColor("_BaseColor", new Color(0.54f, 0.57f, 0.62f, 1f));
                        m.SetFloat("_Metallic", 0.84f);
                        m.SetFloat("_Smoothness", 0.54f);
                    }
                    else if (isBokeh)
                    {
                        Color glow = baseCol.maxColorComponent > 0.05f ? baseCol : (emCol.maxColorComponent > 0.05f ? emCol : new Color(1f, 0.16f, 0.60f));
                        m.SetColor("_BaseColor", glow);
                        m.EnableKeyword("_EMISSION");
                        m.SetColor("_EmissionColor", glow * 6.5f);
                        m.SetFloat("_Smoothness", 0.9f);
                    }
                    else if (isNeonBlade)
                    {
                        m.EnableKeyword("_EMISSION");
                        if (emTex != null) m.SetTexture("_EmissionMap", emTex);
                        else if (baseTex != null) m.SetTexture("_EmissionMap", baseTex);
                        m.SetColor("_EmissionColor", Color.white * 2.85f);
                        m.SetFloat("_Smoothness", 0.85f);
                    }
                    else if (isSkyline)
                    {
                        m.EnableKeyword("_EMISSION");
                        if (emTex != null) m.SetTexture("_EmissionMap", emTex);
                        else if (baseTex != null) m.SetTexture("_EmissionMap", baseTex);
                        m.SetColor("_EmissionColor", new Color(0.86f, 0.92f, 1.04f) * 2.15f);
                        m.SetFloat("_Smoothness", 0.1f);
                    }
                    else if (isFloor)
                    {
                        // Deep glossy luxury Hong Kong espresso-amber polished granite tiles (rich mirror sheen, ZERO dusty wash-out!)
                        if (marbleDiff != null) m.SetTexture("_BaseMap", marbleDiff);
                        if (marbleNor != null) { m.SetTexture("_BumpMap", marbleNor); m.SetFloat("_BumpScale", 0.28f); m.EnableKeyword("_NORMALMAP"); }
                        m.SetTextureScale("_BaseMap", new Vector2(0.38f, 0.38f));
                        m.SetTextureScale("_BumpMap", new Vector2(0.38f, 0.38f));
                        m.SetColor("_BaseColor", new Color(0.28f, 0.17f, 0.15f, 1f));
                        m.SetFloat("_Metallic", 0.18f);
                        m.SetFloat("_Smoothness", 0.88f);
                    }
                    else if (isEmissiveSign)
                    {
                        Color glow = emCol.maxColorComponent > 0.05f ? emCol : baseCol;
                        m.EnableKeyword("_EMISSION");
                        if (emTex != null) m.SetTexture("_EmissionMap", emTex);
                        m.SetColor("_EmissionColor", glow * 1.75f);
                        m.SetFloat("_Smoothness", 0.65f);
                    }
                    else if (isCyanRail)
                    {
                        // Realistic cold-rolled dark structural steel for lower guide rails & trailer wheels (crisp metallic reflections!)
                        if (metalNor != null) { m.SetTexture("_BumpMap", metalNor); m.SetFloat("_BumpScale", 0.32f); m.EnableKeyword("_NORMALMAP"); }
                        m.SetColor("_BaseColor", new Color(0.28f, 0.32f, 0.38f, 1f));
                        m.SetFloat("_Metallic", 0.90f);
                        m.SetFloat("_Smoothness", 0.66f);
                    }
                    else if (isGoldMech)
                    {
                        // Realistic machined brushed stainless/forged steel for main rails, drive wheels & sprockets (flashes gold ONLY when narration calls it out!)
                        if (metalNor != null) { m.SetTexture("_BumpMap", metalNor); m.SetFloat("_BumpScale", 0.35f); m.EnableKeyword("_NORMALMAP"); }
                        m.SetColor("_BaseColor", new Color(0.45f, 0.48f, 0.53f, 1f));
                        m.SetFloat("_Metallic", 0.91f);
                        m.SetFloat("_Smoothness", 0.70f);
                    }
                    else if (low.Contains("wood") && baseTex == null && woodDiff != null)
                    {
                        m.SetTexture("_BaseMap", woodDiff);
                        if (woodNor != null) { m.SetTexture("_BumpMap", woodNor); m.SetFloat("_BumpScale", 0.6f); m.EnableKeyword("_NORMALMAP"); }
                        m.SetColor("_BaseColor", new Color(0.56f, 0.46f, 0.41f, 1f));
                        m.SetFloat("_Smoothness", 0.44f);
                    }
                    else if (isDarkArch && baseTex == null && emCol.maxColorComponent < 0.02f)
                    {
                        // Deeper midnight-slate architectural contrast so foreground Hu Tao & neon signs POP off the background!
                        Color noirTint = new Color(baseCol.r * 0.23f, baseCol.g * 0.25f, baseCol.b * 0.31f, 1f);
                        m.SetColor("_BaseColor", noirTint);
                        m.SetFloat("_Smoothness", Mathf.Max(smooth, 0.64f));
                    }
                    else if (emCol.maxColorComponent > 0.02f || emTex != null)
                    {
                        m.EnableKeyword("_EMISSION");
                        if (emTex != null) m.SetTexture("_EmissionMap", emTex);
                        m.SetColor("_EmissionColor", (emCol.maxColorComponent > 0.02f ? emCol : Color.white) * 1.25f);
                    }
                    else if (prefix == "MallMat" && !isSafetyYellow)
                    {
                        // Slightly recess non-emissive midground storefront walls (~20% deeper) for movie-poster foreground depth separation!
                        m.SetColor("_BaseColor", new Color(baseCol.r * 0.80f, baseCol.g * 0.80f, baseCol.b * 0.82f, baseCol.a));
                    }

                    string safeNm = string.Join("_", nm.Split(Path.GetInvalidFileNameChars()));
                    string matPath = $"{Ep2MatDir}/{prefix}_{idx++:D3}_{safeNm}.mat";
                    if (AssetDatabase.LoadAssetAtPath<Material>(matPath) != null) AssetDatabase.DeleteAsset(matPath);
                    AssetDatabase.CreateAsset(m, matPath);
                    Material saved = AssetDatabase.LoadAssetAtPath<Material>(matPath);
                    matCache[src] = saved;
                    mats[i] = saved;
                    changed = true;
                }

                if (changed) rend.sharedMaterials = mats;
            }
            Debug.Log($"[Episode2Builder] Upgraded {idx} Witness Noir HQ materials for '{root.name}'");
        }

        private static Material FindMatContaining(GameObject root, string token)
        {
            if (root == null) return null;
            foreach (var r in root.GetComponentsInChildren<Renderer>(true))
                foreach (var m in r.sharedMaterials)
                    if (m != null && m.name.IndexOf(token, StringComparison.OrdinalIgnoreCase) >= 0)
                        return m;
            return null;
        }

        private static void WireEscalatorHighlightMaterials(Episode2Escalator esc, GameObject escStaticRoot, GameObject escPartsRoot)
        {
            if (esc == null) return;
            esc.mainRailMat    = FindMatContaining(escStaticRoot, "GoldRail");
            esc.trailerRailMat = FindMatContaining(escStaticRoot, "CyanRail");
            esc.driveWheelMat  = FindMatContaining(escPartsRoot,  "GoldWheelBright");
            esc.guideWheelMat  = FindMatContaining(escPartsRoot,  "CyanWheelBright");
            esc.chainPlateMat  = FindMatContaining(escPartsRoot,  "ChainPlate") ?? FindMatContaining(escStaticRoot, "DriveChain");
            esc.motorMat       = FindMatContaining(escStaticRoot, "MotorTeal");

            // Create a dedicated realistic machined steel material for sprockets & bull/pinion gears so they flash independently of rails!
            Shader urpLit = Shader.Find("Universal Render Pipeline/Lit");
            if (urpLit != null)
            {
                Texture2D metalNor = LoadNormalMap("Assets/StudioAssets/ep2/textures/metal_plate_02/nor_gl.jpg");
                var spMat = new Material(urpLit);
                spMat.name = "EscMat_SprocketGearSteel";
                if (metalNor != null) { spMat.SetTexture("_BumpMap", metalNor); spMat.SetFloat("_BumpScale", 0.36f); spMat.EnableKeyword("_NORMALMAP"); }
                spMat.SetColor("_BaseColor", new Color(0.40f, 0.43f, 0.47f, 1f));
                spMat.SetFloat("_Metallic", 0.90f);
                spMat.SetFloat("_Smoothness", 0.66f);
                string spPath = $"{Ep2MatDir}/EscMat_SprocketGearSteel.mat";
                if (AssetDatabase.LoadAssetAtPath<Material>(spPath) != null) AssetDatabase.DeleteAsset(spPath);
                AssetDatabase.CreateAsset(spMat, spPath);
                Material savedSp = AssetDatabase.LoadAssetAtPath<Material>(spPath);
                esc.sprocketMat = savedSp;

                if (escStaticRoot != null)
                {
                    foreach (var t in escStaticRoot.GetComponentsInChildren<Transform>(true))
                    {
                        string n = t.name;
                        if (n.IndexOf("Sprocket", StringComparison.OrdinalIgnoreCase) >= 0 ||
                            n.IndexOf("BullGear24T", StringComparison.OrdinalIgnoreCase) >= 0 ||
                            n.IndexOf("MotorPinion12T", StringComparison.OrdinalIgnoreCase) >= 0)
                        {
                            var r = t.GetComponent<Renderer>();
                            if (r != null) r.sharedMaterial = savedSp;
                        }
                    }
                }
            }

            // Build a crisp, realistic brushed-steel overhanging floor-edge lip + dark open pinch slot right at XComb (~4.53m)
            // where the smooth moving steps disappear under the 2F floor (replacing the misplaced slab at x=5.09m)!
            if (esc.openGapRoot != null && urpLit != null)
            {
                esc.EnsureTrackComputed();
                float xEdge = esc.XComb; // ~4.53m (exact escalator-to-2F-marble seam!)
                float hFloor = Episode2Escalator.H_FLOOR;

                // Hide misplaced old slabs inside OpenGapHazard_Root so they never cut across the 2F marble tiles
                foreach (Transform ch in esc.openGapRoot.transform)
                    ch.gameObject.SetActive(false);

                Texture2D metalDiff = AssetDatabase.LoadAssetAtPath<Texture2D>("Assets/StudioAssets/ep2/textures/metal_plate_02/diffuse.jpg");
                Texture2D metalNor  = LoadNormalMap("Assets/StudioAssets/ep2/textures/metal_plate_02/nor_gl.jpg");
                var lipMat = new Material(urpLit);
                lipMat.name = "EscMat_FloorEdgeSteelLip";
                if (metalDiff != null) { lipMat.SetTexture("_BaseMap", metalDiff); lipMat.SetTextureScale("_BaseMap", new Vector2(2.5f, 2.5f)); }
                if (metalNor != null) { lipMat.SetTexture("_BumpMap", metalNor); lipMat.SetTextureScale("_BumpMap", new Vector2(2.5f, 2.5f)); lipMat.SetFloat("_BumpScale", 0.55f); lipMat.EnableKeyword("_NORMALMAP"); }
                // Authentic dark brushed escalator gunmetal steel landing plate (crisp metallic specular sheen!)
                lipMat.SetColor("_BaseColor", new Color(0.25f, 0.27f, 0.32f, 1f));
                lipMat.SetFloat("_Metallic", 0.90f);
                lipMat.SetFloat("_Smoothness", 0.60f);
                string lipPath = $"{Ep2MatDir}/EscMat_FloorEdgeSteelLip.mat";
                if (AssetDatabase.LoadAssetAtPath<Material>(lipPath) != null) AssetDatabase.DeleteAsset(lipPath);
                AssetDatabase.CreateAsset(lipMat, lipPath);
                Material savedLip = AssetDatabase.LoadAssetAtPath<Material>(lipPath);

                var slotMat = new Material(urpLit);
                slotMat.name = "EscMat_PinchGapDark";
                slotMat.SetColor("_BaseColor", new Color(0.012f, 0.014f, 0.018f, 1f));
                slotMat.SetFloat("_Metallic", 0.0f);
                slotMat.SetFloat("_Smoothness", 0.05f);
                string slotPath = $"{Ep2MatDir}/EscMat_PinchGapDark.mat";
                if (AssetDatabase.LoadAssetAtPath<Material>(slotPath) != null) AssetDatabase.DeleteAsset(slotPath);
                AssetDatabase.CreateAsset(slotMat, slotPath);
                Material savedSlot = AssetDatabase.LoadAssetAtPath<Material>(slotPath);

                // Flush brushed-steel escalator landing floor plate seated SOLIDLY into the 2F floor slab (NEVER hovering like a floating table!):
                // Top surface sits flush with 2F floor (hFloor + 0.002m = 2.752m), recessed steel plate extends down to 2.742m above the smooth moving step (2.732m),
                // with a solid steel side-frame skirt down to the 2F subfloor so there is ZERO floating gap underneath!
                var lipPlate = GameObject.CreatePrimitive(PrimitiveType.Cube);
                lipPlate.name = "PinchSteelLandingLip";
                lipPlate.transform.SetParent(esc.openGapRoot.transform, false);
                lipPlate.transform.position = new Vector3(xEdge + 0.22f, hFloor - 0.003f, 0f);
                lipPlate.transform.localScale = new Vector3(0.48f, 0.010f, 1.02f);
                var col1 = lipPlate.GetComponent<Collider>(); if (col1 != null) UnityEngine.Object.DestroyImmediate(col1);
                lipPlate.GetComponent<Renderer>().sharedMaterial = savedLip;

                // Subtle beveled steel front edge strip right at the pinch lip (x = xEdge - 0.015m)
                var lipBevel = GameObject.CreatePrimitive(PrimitiveType.Cube);
                lipBevel.name = "PinchSteelLipBevel";
                lipBevel.transform.SetParent(esc.openGapRoot.transform, false);
                lipBevel.transform.position = new Vector3(xEdge - 0.015f, hFloor - 0.002f, 0f);
                lipBevel.transform.localScale = new Vector3(0.014f, 0.012f, 1.02f);
                var col2 = lipBevel.GetComponent<Collider>(); if (col2 != null) UnityEngine.Object.DestroyImmediate(col2);
                lipBevel.GetComponent<Renderer>().sharedMaterial = savedLip;

                // Recessed pitch-dark mechanical pit gap directly below the landing plate edge
                var darkSlot = GameObject.CreatePrimitive(PrimitiveType.Cube);
                darkSlot.name = "PinchDarkSlotBack";
                darkSlot.transform.SetParent(esc.openGapRoot.transform, false);
                darkSlot.transform.position = new Vector3(xEdge + 0.16f, hFloor - 0.024f, 0f);
                darkSlot.transform.localScale = new Vector3(0.32f, 0.036f, 1.00f);
                var col3 = darkSlot.GetComponent<Collider>(); if (col3 != null) UnityEngine.Object.DestroyImmediate(col3);
                darkSlot.GetComponent<Renderer>().sharedMaterial = savedSlot;
            }

            Debug.Log($"[Episode2Builder] Wired realistic steel highlight mats: mainRail={(esc.mainRailMat!=null)}, trailerRail={(esc.trailerRailMat!=null)}, driveWhl={(esc.driveWheelMat!=null)}, guideWhl={(esc.guideWheelMat!=null)}, chain={(esc.chainPlateMat!=null)}, motor={(esc.motorMat!=null)}, sprocket={(esc.sprocketMat!=null)}");
        }

        private static GameObject BuildDizzyStarsFX(GameObject starPrefab)
        {
            var root = new GameObject("DizzyStars_FX");
            // Pure Unlit HDR Cartoon Gold so neon lights NEVER tint the dizzy stars green/red!
            Shader unlit = Shader.Find("Universal Render Pipeline/Unlit") ?? Shader.Find("Universal Render Pipeline/Lit");
            var starMat = new Material(unlit);
            Color goldHdr = new Color(1.0f, 0.86f, 0.14f, 1f) * 1.65f;
            if (starMat.HasProperty("_BaseColor")) starMat.SetColor("_BaseColor", goldHdr);
            if (starMat.HasProperty("_Color")) starMat.SetColor("_Color", goldHdr);
            AssetDatabase.CreateAsset(starMat, $"{Ep2MatDir}/FX_DizzyStarGold.mat");
            var savedMat = AssetDatabase.LoadAssetAtPath<Material>($"{Ep2MatDir}/FX_DizzyStarGold.mat");

            for (int i = 0; i < 3; i++)
            {
                GameObject st;
                if (starPrefab != null)
                {
                    st = UnityEngine.Object.Instantiate(starPrefab, root.transform);
                    st.SetActive(true);
                }
                else
                {
                    st = GameObject.CreatePrimitive(PrimitiveType.Sphere);
                    st.transform.SetParent(root.transform, false);
                    st.transform.localScale = Vector3.one * 0.085f;
                }
                st.name = $"DizzyStar_{i}";
                st.transform.localScale = Vector3.one * 0.56f;
                foreach (var r in st.GetComponentsInChildren<Renderer>(true)) r.sharedMaterial = savedMat;
            }
            root.SetActive(false);
            return root;
        }

        private static GameObject BuildToePainStarburstFX()
        {
            // Very subtle crimson danger accent right inside the dark steel pinch gap (ZERO red floor glare!)
            var root = new GameObject("ToePainFX_Root");
            var lGo = new GameObject("ToePainFlashLight");
            lGo.transform.SetParent(root.transform, false);
            var pl = lGo.AddComponent<Light>();
            pl.type = LightType.Point;
            pl.color = new Color(1.0f, 0.16f, 0.24f);
            pl.intensity = 0.28f;
            pl.range = 0.45f;
            pl.shadows = LightShadows.None;
            root.SetActive(false);
            return root;
        }

        private static Volume CreateWitnessNoirPostVolume()
        {
            var go = new GameObject("WitnessNoir_PostVolume");
            var vol = go.AddComponent<Volume>();
            vol.isGlobal = true;
            vol.priority = 10f;

            string profPath = $"{Ep2MatDir}/WitnessNoir_PostProfile.asset";
            if (File.Exists(profPath)) AssetDatabase.DeleteAsset(profPath);

            var profile = ScriptableObject.CreateInstance<VolumeProfile>();
            AssetDatabase.CreateAsset(profile, profPath);

            // 1. ACES Filmic Tonemapping (silky highlight rolloff, crisp blacks, jewel-like anime color — ZERO blown-out whites!)
            var tm = profile.Add<Tonemapping>(true);
            tm.mode.Override(TonemappingMode.ACES);
            AssetDatabase.AddObjectToAsset(tm, profile);

            // 2. Refined Linear HDR Bloom (ONLY true neon accents bloom — NEVER white signs, skin, or socks!)
            var bloom = profile.Add<Bloom>(true);
            bloom.threshold.Override(1.28f);
            bloom.intensity.Override(0.34f);
            bloom.scatter.Override(0.65f);
            bloom.tint.Override(Color.white);
            AssetDatabase.AddObjectToAsset(bloom, profile);

            // 3. Cinema Bokeh Depth of Field (blurs distant Hong Kong neon bulbs into dreamy bokeh!)
            var dof = profile.Add<DepthOfField>(true);
            dof.mode.Override(DepthOfFieldMode.Bokeh);
            dof.focusDistance.Override(2.6f);
            dof.focalLength.Override(55f);
            dof.aperture.Override(2.6f);
            dof.bladeCount.Override(7);
            AssetDatabase.AddObjectToAsset(dof, profile);

            // 4. Balanced Theatrical Anime Film Grade (controlled silky whites + rich preserved dark fabrics + clean cinema contrast!)
            var ca = profile.Add<ColorAdjustments>(true);
            ca.postExposure.Override(0.04f);
            ca.contrast.Override(11f);
            ca.saturation.Override(16f);
            AssetDatabase.AddObjectToAsset(ca, profile);

            var lgg = profile.Add<LiftGammaGain>(true);
            lgg.lift.Override(new Vector4(0.988f, 0.992f, 1.010f, -0.004f));
            lgg.gamma.Override(new Vector4(1.00f, 0.995f, 0.99f, 0.00f));
            lgg.gain.Override(new Vector4(0.96f, 0.96f, 0.97f, -0.02f));
            AssetDatabase.AddObjectToAsset(lgg, profile);

            // 5. Subtle 'The Witness' Chromatic Aberration, Anime-Tuned Shutter Motion Blur & Framing Vignette
            var mb = profile.Add<MotionBlur>(true);
            mb.mode.Override(MotionBlurMode.CameraOnly);
            mb.quality.Override(MotionBlurQuality.High);
            mb.intensity.Override(0.16f);
            mb.clamp.Override(0.03f);
            AssetDatabase.AddObjectToAsset(mb, profile);

            var chroma = profile.Add<ChromaticAberration>(true);
            chroma.intensity.Override(0.055f);
            AssetDatabase.AddObjectToAsset(chroma, profile);

            var vig = profile.Add<Vignette>(true);
            vig.intensity.Override(0.22f);
            vig.smoothness.Override(0.48f);
            AssetDatabase.AddObjectToAsset(vig, profile);

            vol.sharedProfile = AssetDatabase.LoadAssetAtPath<VolumeProfile>(profPath);
            return vol;
        }

        private static void CreateNeonPointLight(string name, Vector3 pos, Color col, float intensity, float range)
        {
            var go = new GameObject(name);
            go.transform.position = pos;
            var l = go.AddComponent<Light>();
            l.type = LightType.Point;
            l.color = col;
            l.intensity = intensity;
            l.range = range;
            l.shadows = LightShadows.None;
        }

        private static AnimationClip LoadMacarenaClip()
        {
            string fbxPath = "Assets/StudioAssets/ep2/animations/Macarena_Dance.fbx";
            if (!File.Exists(fbxPath)) return null;
            var imp = AssetImporter.GetAtPath(fbxPath) as ModelImporter;
            if (imp != null && imp.animationType != ModelImporterAnimationType.Human)
            {
                imp.animationType = ModelImporterAnimationType.Human;
                imp.SaveAndReimport();
            }
            foreach (var obj in AssetDatabase.LoadAllAssetsAtPath(fbxPath))
                if (obj is AnimationClip clip && !clip.name.StartsWith("__preview__"))
                    return clip;
            return null;
        }

        private static void DisableMmdLivePhysics(GameObject go)
        {
            foreach (var comp in go.GetComponentsInChildren<MonoBehaviour>(true))
            {
                if (comp == null) continue;
                var t = comp.GetType();
                if (t.Name == "MMDTransformManager")
                {
                    var fPhys = t.GetField("livePhysics");
                    if (fPhys != null) fPhys.SetValue(comp, false);
                    EditorUtility.SetDirty(comp);
                }
            }
        }

        private static void DisableMmdFootIKKeepBulletPhysics(GameObject go)
        {
            foreach (var comp in go.GetComponentsInChildren<MonoBehaviour>(true))
            {
                if (comp == null) continue;
                var t = comp.GetType();
                if (t.Name == "MMDTransformManager")
                {
                    var fIk = t.GetField("solveIK");
                    if (fIk != null) fIk.SetValue(comp, false);
                    var fPhys = t.GetField("livePhysics");
                    if (fPhys != null) fPhys.SetValue(comp, true);
                    EditorUtility.SetDirty(comp);
                }
            }
        }
    }
}
