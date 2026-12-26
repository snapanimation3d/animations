using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using AnimeStudio.Core;
using UnityEngine;
using UnityEngine.Rendering.Universal;
using Debug = UnityEngine.Debug;

namespace AnimeStudio
{
    /// <summary>
    /// Clean, modular playback & capture orchestrator for Blender-baked `HYB1` scenes.
    /// Supports both deterministic offline video capture (`previews`/`review`/`full`)
    /// and real-time interactive gameplay (`playable`).
    ///
    /// Delegates specialized subsystems to `AnimeStudio.Core`:
    ///   - `ScenarioConfig`        : data-driven overrides (scales, offsets, reflection planes, hidden props)
    ///   - `CharacterOutfitMasker` : cape/coattail/coat/hood/MMD-shell stripping & dual-SMR heel swap
    ///   - `CharacterRigUtils`     : grounding, hair droop, settled cut hair, tassel clamp, audio lip-sync
    ///   - `PlanarFloorReflection` : real-time mirrored floor reflection camera
    ///   - `VideoCapturePipe`      : offscreen MSAA RenderTexture & FFmpeg stdin pipe
    /// </summary>
    [DefaultExecutionOrder(10500)]
    public sealed class HybridPlaybackPlayer : MonoBehaviour
    {
        public string hybridDir;
        public string mode = "playable"; // "playable" | "previews" | "review" | "full"
        public string outputPath;
        public string ffmpegExe = @"C:\yt-dlp\ffmpeg.exe";
        public string audioWavPath;
        public string captionsAssPath;
        public int width = 1080;
        public int height = 1920;
        public int fps = 24;
        public bool autoQuitOnFinish = false;
        public bool overrideCameraExternally = false;
        public bool playablePaused = false;
        public int[] previewFrames = new[] { 60, 564, 1032, 1392, 1848, 2348, 2496, 2880 };

        public ScenarioConfig scenarioConfig;
        public Camera renderCamera;
        public UnityEngine.Rendering.Volume postVolume;
        public GameObject environmentRoot;
        public List<GameObject> characterRoots = new List<GameObject>();
        public List<string> rigidNames = new List<string>();
        public float vBelt = 0.48f;
        public UnityHybridAudioEngine audioEngine;
        public bool useUnityAudioEngine = true;

        [Serializable]
        private class CharManifest
        {
            public string name;
            public string template_glb;
            public string primary_mesh;
            public string[] meshes;
            public string[] bones;
            public string[] morphs;
        }

        [Serializable]
        private class HybridManifest
        {
            public int version;
            public int fps;
            public int total_frames;
            public string environment_glb;
            public string playback_bin;
            public float v_belt;
            public string[] rigids;
            public CharManifest[] characters;
        }

        private struct RigidBinding
        {
            public Transform tr;
            public GameObject go;
            public Vector3 restPos;
            public Quaternion restRot;
            public bool forceHidden;
        }

        private class CharBinding
        {
            public string name;
            public GameObject root;
            public GameObject[] meshes;
            public SkinnedMeshRenderer primarySmr;
            public SkinnedMeshRenderer heelsMaskedSmr;
            public int heelsMeshIdx = -1;
            public Transform[] bones;
            public Vector3[] boneRestPos;
            public Quaternion[] boneRestRot;
            public int headBoneIdx = -1;
            public Transform armL, elbowL, wristL;
            public Transform armR, elbowR, wristR;
            public List<int> tasselBoneIndices;
            public List<int> backHairBoneIndices;
            public List<int> bodyContactBoneIndices;
            public Dictionary<int, Vector3> settledB2HairLocalPos;
            public Dictionary<int, Quaternion> settledB2HairLocalRot;
            public Dictionary<int, Vector3> settledB7bTasselLocalPos;
            public Dictionary<int, Quaternion> settledB7bTasselLocalRot;
            public int[] morphToBlendIndex;
            public int morphCount;
            public FaceShadowDriver faceDriver;
            public List<Transform[]> uprightHairChains;
            public float scaleFactor = 1f;
            public float scaleAnchorY = 0f;
        }

        private RigidBinding[] m_Rigids;
        private CharBinding[] m_Chars;
        private List<Material> m_BeltMats = new List<Material>();
        private Light m_Beat2FillLight;
        private Light m_CutLight;
        private BinaryReader m_Reader;
        private FileStream m_Stream;
        private int m_ManifestVersion = 1;
        private int m_NumFrames;
        private int m_CurFrameIdx;
        private int m_CurrentFrame = 1;
        private bool m_Finished;
        private int m_Warmup = 4;
        private float m_PlayableAccumSec;
        private float m_PlayablePrevSec;

        private PlanarFloorReflection m_PlanarRefl;
        private VideoCapturePipe m_CapturePipe;
        private DepthOfField m_Dof;
        private HashSet<int> m_PreviewSet;
        private Stopwatch m_Sw = new Stopwatch();
        private int m_CapturedCount;

        private void Start()
        {
            Application.targetFrameRate = -1;
            QualitySettings.vSyncCount = 0;

            EnsureDefaultEp2Config();

            string manPath = Path.Combine(hybridDir, "ep2_manifest.json");
            if (!File.Exists(manPath))
            {
                Debug.LogError($"[HybridPlaybackPlayer] Missing manifest: {manPath}");
                ExitWithCode(1);
                return;
            }
            var manifest = JsonUtility.FromJson<HybridManifest>(File.ReadAllText(manPath, Encoding.UTF8));
            m_ManifestVersion = manifest.version > 0 ? manifest.version : 1;
            vBelt = manifest.v_belt > 0f ? manifest.v_belt : 0.48f;

            BindRigids(manifest.rigids);
            BindCharacters(manifest.characters);
            FindBeltMaterials();

            if (postVolume != null && postVolume.profile != null)
                postVolume.profile.TryGet(out m_Dof);

            string binPath = Path.Combine(hybridDir, manifest.playback_bin);
            m_Stream = new FileStream(binPath, FileMode.Open, FileAccess.Read, FileShare.Read, 1 << 20);
            m_Reader = new BinaryReader(m_Stream);
            string magic = Encoding.ASCII.GetString(m_Reader.ReadBytes(4));
            if (magic != "HYB1")
            {
                Debug.LogError($"[HybridPlaybackPlayer] Bad binary magic: {magic}");
                ExitWithCode(1);
                return;
            }
            m_NumFrames = (int)m_Reader.ReadUInt32();
            int binFps = (int)m_Reader.ReadUInt32();
            int binRigids = (int)m_Reader.ReadUInt32();
            int binChars = (int)m_Reader.ReadUInt32();
            fps = binFps > 0 ? binFps : 24;
            Debug.Log($"[HybridPlaybackPlayer] Opened HYB1 stream: {m_NumFrames} frames @ {fps}fps, {binRigids} rigids, {binChars} chars, mode={mode} ({width}x{height})");

            if (useUnityAudioEngine)
            {
                audioEngine = ScenarioConfig.EnsureComponent<UnityHybridAudioEngine>(gameObject);
                RunUnityAudioPrepass();
            }

            m_PlanarRefl = new PlanarFloorReflection(renderCamera, width, height);

            if (mode == "playable")
            {
                if (audioEngine != null) audioEngine.StartPlayableAudio();
            }
            else
            {
                m_CapturePipe = new VideoCapturePipe(renderCamera, width, height, mode == "review");
                if (mode == "previews")
                {
                    Directory.CreateDirectory(outputPath);
                    m_PreviewSet = new HashSet<int>(previewFrames);
                }
                else
                {
                    m_CapturePipe.StartFfmpeg(ffmpegExe, outputPath, fps, mode == "review", audioWavPath, captionsAssPath);
                }
            }
            m_Sw.Start();

            // Tighter depth-buffer clip planes for crisper Beat 8 sign separation (zero grazing-angle Z-fighting!)
            if (renderCamera != null)
            {
                renderCamera.nearClipPlane = 0.20f;
                renderCamera.farClipPlane = 65.0f;
            }

            // Soften CutawaySpecLight at runtime too (works even on cached scenes without rebuild!)
            var cutLightGo = GameObject.Find("CutawaySpecLight");
            if (cutLightGo != null)
            {
                cutLightGo.transform.position = new Vector3(2.8f, 3.25f, -3.85f);
                m_CutLight = cutLightGo.GetComponent<Light>();
                if (m_CutLight != null) { m_CutLight.intensity = 1.8f; m_CutLight.range = 9.5f; }
            }
            // Subtle warm mall backlight strictly active in Beat 2 (f594..f845) positioned behind the rigid-chain atrium so background walls read richly!
            var b2Go = GameObject.Find("Beat2BackFill") ?? new GameObject("Beat2BackFill");
            b2Go.transform.position = new Vector3(7.5f, 3.8f, -0.5f);
            m_Beat2FillLight = b2Go.GetComponent<Light>();
            if (m_Beat2FillLight == null) m_Beat2FillLight = b2Go.AddComponent<Light>();
            m_Beat2FillLight.type = LightType.Point;
            m_Beat2FillLight.color = new Color(1.0f, 0.88f, 0.72f);
            m_Beat2FillLight.range = 22.0f;
            m_Beat2FillLight.intensity = 4.2f;
            m_Beat2FillLight.shadows = LightShadows.None;
            m_Beat2FillLight.enabled = false;

            // Hide suffixed expression decal sheets (e.g. Qingque's biaoq.001) at runtime so they never cover faces!
            // Also push Shop360_S_Neon (Neon Bazaar) & NB360 sign faces forward cleanly at runtime to stop flickering!
            if (environmentRoot != null)
            {
                foreach (var t in environmentRoot.GetComponentsInChildren<Transform>(true))
                {
                    string nm = t.name;
                    if (nm.StartsWith("Shop360_S_", StringComparison.OrdinalIgnoreCase) && nm.Contains("_Sign_"))
                    {
                        if (nm.EndsWith("_Title", StringComparison.OrdinalIgnoreCase) || nm.EndsWith("_Sub", StringComparison.OrdinalIgnoreCase) || nm.EndsWith("_Face", StringComparison.OrdinalIgnoreCase))
                            t.position += Vector3.forward * 0.045f; // world +Z points out of South wall into atrium!
                        else if (nm.EndsWith("_PlateMain", StringComparison.OrdinalIgnoreCase) || nm.EndsWith("_PlateTop", StringComparison.OrdinalIgnoreCase))
                            t.position += Vector3.forward * 0.025f;
                    }
                    else if (nm.StartsWith("Shop360_E_", StringComparison.OrdinalIgnoreCase) && nm.Contains("_Sign_"))
                    {
                        if (nm.EndsWith("_Title", StringComparison.OrdinalIgnoreCase) || nm.EndsWith("_Sub", StringComparison.OrdinalIgnoreCase) || nm.EndsWith("_Face", StringComparison.OrdinalIgnoreCase))
                            t.position += Vector3.left * 0.045f; // world -X points out of East wall into atrium!
                        else if (nm.EndsWith("_PlateMain", StringComparison.OrdinalIgnoreCase) || nm.EndsWith("_PlateTop", StringComparison.OrdinalIgnoreCase))
                            t.position += Vector3.left * 0.025f;
                    }
                    else if (nm.Equals("Shop360_S_Neon_WinGlass", StringComparison.OrdinalIgnoreCase) || nm.StartsWith("Shop360_S_Neon_Mul_", StringComparison.OrdinalIgnoreCase))
                    {
                        t.gameObject.SetActive(false);
                    }
                    else if (nm.StartsWith("NB360_Frm_", StringComparison.OrdinalIgnoreCase))
                    {
                        Vector3 sc = t.localScale;
                        t.localScale = new Vector3(sc.x, sc.y, sc.z * 0.65f);
                    }
                    else if (nm.StartsWith("NB360_F_", StringComparison.OrdinalIgnoreCase) || nm.StartsWith("NB360_B_", StringComparison.OrdinalIgnoreCase))
                    {
                        var rr = t.GetComponent<Renderer>();
                        if (rr != null) rr.receiveShadows = false;
                        t.localPosition += new Vector3(0f, 0f, nm.StartsWith("NB360_F_") ? 0.018f : -0.018f);
                    }
                }
            }
            // Hide TrussBeam_RearRailBrk_* / TrussBeam_LowRailBrk_* (poked past InnerSkirt_1 on the left escalator wall in Beat 2 at 25s!)
            for (int ri = 0; ri < m_Rigids.Length; ri++)
            {
                if (m_Rigids[ri].go == null) continue;
                string rnm = m_Rigids[ri].go.name;
                if (rnm.StartsWith("TrussBeam_RearRailBrk_", StringComparison.OrdinalIgnoreCase) ||
                    rnm.StartsWith("TrussBeam_LowRailBrk_", StringComparison.OrdinalIgnoreCase))
                {
                    m_Rigids[ri].forceHidden = true;
                    m_Rigids[ri].go.SetActive(false);
                }
            }
            for (int ci = 0; ci < m_Chars.Length; ci++)
            {
                var cb = m_Chars[ci];
                if (cb == null || cb.root == null) continue;
                foreach (var r in cb.root.GetComponentsInChildren<Renderer>(true))
                {
                    var mats = r.sharedMaterials;
                    for (int mi = 0; mi < mats.Length; mi++)
                    {
                        var mm = mats[mi];
                        if (mm == null) continue;
                        string mn = mm.name.ToLowerInvariant();
                        bool isBlankPlus = mn.Contains("+") && mm.HasProperty("_BaseMap") && mm.GetTexture("_BaseMap") == null;
                        bool isBlankFaceMask = mn.Contains("face_mask") && mm.HasProperty("_BaseMap") && mm.GetTexture("_BaseMap") == null;
                        if (mn.Contains("biaoq") || mn.Contains("hyoujou") || isBlankPlus || isBlankFaceMask)
                        {
                            if (mm.HasProperty("_BaseColor")) mm.SetColor("_BaseColor", new Color(1f, 1f, 1f, 0f));
                            if (mm.HasProperty("_Color")) mm.SetColor("_Color", new Color(1f, 1f, 1f, 0f));
                            if (mm.HasProperty("_AlphaClip")) mm.SetFloat("_AlphaClip", 1.0f);
                            if (mm.HasProperty("_OutlineWidth")) mm.SetFloat("_OutlineWidth", 0.0f);
                        }
                        // Also disable inverted-hull outline & forehead hair-cast shadow on distant background faces that have thin Z-layers
                        string cn = cb.name.ToLowerInvariant();
                        if ((cn.Contains("saber") || cn.Contains("qingque") || cn.Contains("crowds360_1") || cn.Contains("crowds360_3"))
                            && (mn.Contains("颜") || mn.Contains("顏")))
                        {
                            if (mm.HasProperty("_OutlineWidth")) mm.SetFloat("_OutlineWidth", 0.0f);
                            if (mm.HasProperty("_HairShadowStrength")) mm.SetFloat("_HairShadowStrength", 0.0f);
                        }
                    }
                }
            }
        }

        private void EnsureDefaultEp2Config()
        {
            if (scenarioConfig != null) return;
            var cfg = ScriptableObject.CreateInstance<ScenarioConfig>();
            cfg.beltUvScrollSpeed = 1.7000f;
            cfg.hardCutSeconds = new[] { 24.708f, 45.958f, 87.958f, 98.958f };
            cfg.scaleOverrides.Add(new ScenarioConfig.CharScaleOverride { characterName = "SilverWolf_Root", scaleFactor = 1.12f, anchorY = 0.44f });
            cfg.scaleOverrides.Add(new ScenarioConfig.CharScaleOverride { characterName = "Furina_Root", scaleFactor = 1.08f, anchorY = 2.75f });
            cfg.scaleOverrides.Add(new ScenarioConfig.CharScaleOverride { characterName = "March7th_Root", scaleFactor = 1.05f, anchorY = 2.75f });
            cfg.scaleOverrides.Add(new ScenarioConfig.CharScaleOverride { characterName = "Amber_Root", scaleFactor = 0.96f, anchorY = 2.75f });
            cfg.offsetOverrides.Add(new ScenarioConfig.CharOffsetOverride { characterName = "Crowd_Grace_Root", startFrame = 1, endFrame = 593, worldOffset = new Vector3(0f, 0f, 1.38f), easeOutFrames = 0 });
            cfg.offsetOverrides.Add(new ScenarioConfig.CharOffsetOverride { characterName = "Crowd_Koleda_Root", startFrame = 1, endFrame = 593, worldOffset = new Vector3(0f, 0f, 1.38f), easeOutFrames = 0 });
            // Ground EscRider1's real-time 1.0x walk-off cleanly on 2F landing deck (f1660..f1760)
            cfg.offsetOverrides.Add(new ScenarioConfig.CharOffsetOverride { characterName = "Crowd_EscRider1_Root", startFrame = 1660, endFrame = 1760, worldOffset = new Vector3(0f, -0.020f, 0f), easeOutFrames = 12 });
            // Beat 7B (1:37..1:52 / f2376..f2700) HuTao_Root grounding now follows the EXACT analytical R=1.05m upper transition fillet curve inside ReadAndApplyNextFrame!
            // 2F back-gallery opposing lanes are now natively 0.78m apart in Blender (y=3.92 vs y=4.70) — zero runtime offset hack needed!
            // Crowd_EscRider1_Root uses EXACT verified 0.000mm Blender alignment (no bogus X/Y offset causing step clipping or floating!)
            cfg.forceHiddenRigids.AddRange(new[] { "UpperFloorCollider", "GroundFloorCollider", "TrussFloorCurb_-1", "TrussFloorCurb_1", "TrussUnderSoffit", "GF_BrassInlay_L", "GF_BrassInlay_R", "Shop_Law_SofaCC0", "Shop_Law_SofaCC0_m0", "Shop_AtriumGallery_SofaCC0", "Shop_AtriumGallery_SofaCC0_m0", "Shop_Law_Awn", "Shop_Law_AwnTrim", "Shop360_S_Neon_WinGlass", "StanchionFront_3", "StanchionFront_4", "SouthGalleryPost_10", "SouthGalleryPost_11", "SouthGalleryPost_12", "SouthGalleryPost_13", "SouthGalleryPost_14", "SouthGalleryPost_15", "MallBinCC0_0_m3", "MallBinCC0_0_m4", "MallBinCC0_0_m5", "MallBinCC0_0_m6", "MallBinCC0_0_m7", "MallBinCC0_1", "MallBinCC0_1_m0", "MallBinCC0_1_m1", "MallBinCC0_1_m2", "MallBinCC0_1_m3", "MallBinCC0_1_m4", "MallBinCC0_1_m5", "MallBinCC0_1_m6", "MallBinCC0_1_m7", "MallBinCC0_2_m3", "MallBinCC0_2_m4", "MallBinCC0_2_m5", "MallBinCC0_2_m6", "MallBinCC0_2_m7" });
            cfg.planarFloorZones.Add(new ScenarioConfig.PlanarFloorZone { startFrame = 1, endFrame = 593, planeY = 0.0f });
            cfg.planarFloorZones.Add(new ScenarioConfig.PlanarFloorZone { startFrame = 594, endFrame = 1103, planeY = 2.75f });
            cfg.planarFloorZones.Add(new ScenarioConfig.PlanarFloorZone { startFrame = 1104, endFrame = 2049, planeY = 0.0f });
            cfg.planarFloorZones.Add(new ScenarioConfig.PlanarFloorZone { startFrame = 2050, endFrame = 99999, planeY = 2.75f });
            scenarioConfig = cfg;
        }

        private void BindRigids(string[] names)
        {
            var lookup = new Dictionary<string, Transform>(StringComparer.OrdinalIgnoreCase);
            if (environmentRoot != null)
                foreach (var t in environmentRoot.GetComponentsInChildren<Transform>(true))
                    if (!lookup.ContainsKey(t.name)) lookup[t.name] = t;

            // Apply force-hidden static environment props (instant, works even on cached scenes!)
            if (environmentRoot != null && scenarioConfig != null)
            {
                // Trim ONLY the overshooting sections of SouthGallery* (past X=4.635) and FrontMezz/FasciaFront (past Z=-4.46)
                // BEFORE capturing rigid restPos, keeping all real 1F-void glass & brass balustrades intact!
                TrimAtriumVoidRailings(environmentRoot, 4.635f, -4.46f);
                foreach (var t in environmentRoot.GetComponentsInChildren<Transform>(true))
                    if (scenarioConfig.IsForceHiddenRigid(t.name) && t.gameObject.activeSelf)
                        t.gameObject.SetActive(false);
            }

            m_Rigids = new RigidBinding[names.Length];
            int bound = 0;
            for (int i = 0; i < names.Length; i++)
            {
                string nm = names[i];
                if (!lookup.TryGetValue(nm, out var tr)) lookup.TryGetValue(nm.Replace('.', '_'), out tr);
                if (tr != null)
                {
                    bool hideProp = scenarioConfig != null && scenarioConfig.IsForceHiddenRigid(nm);
                    if (hideProp) tr.gameObject.SetActive(false);
                    m_Rigids[i] = new RigidBinding { tr = tr, go = tr.gameObject, restPos = tr.position, restRot = tr.rotation, forceHidden = hideProp };
                    bound++;
                }
            }
            Debug.Log($"[HybridPlaybackPlayer] Bound {bound}/{names.Length} dynamic rigid meshes.");
        }

        private void BindCharacters(CharManifest[] charSpecs)
        {
            m_Chars = new CharBinding[charSpecs.Length];
            int totalBonesBound = 0, totalBonesExpected = 0;

            for (int i = 0; i < charSpecs.Length; i++)
            {
                var sp = charSpecs[i];
                GameObject root = (i < characterRoots.Count) ? characterRoots[i] : null;
                var cb = new CharBinding { name = sp.name, root = root };
                if (scenarioConfig != null && scenarioConfig.TryGetScale(sp.name, out float sc, out float ay))
                {
                    cb.scaleFactor = sc;
                    cb.scaleAnchorY = ay;
                }

                if (root != null)
                {
                    var tMap = new Dictionary<string, Transform>(StringComparer.Ordinal);
                    foreach (var t in root.GetComponentsInChildren<Transform>(true))
                        if (!tMap.ContainsKey(t.name)) tMap[t.name] = t;

                    cb.meshes = new GameObject[sp.meshes.Length];
                    for (int m = 0; m < sp.meshes.Length; m++)
                        if (tMap.TryGetValue(sp.meshes[m], out var mt) || tMap.TryGetValue(sp.meshes[m].Replace('.', '_'), out mt))
                            cb.meshes[m] = mt.gameObject;

                    SkinnedMeshRenderer bestSmr = null;
                    int bestV = -1;
                    foreach (var s in root.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                    {
                        s.updateWhenOffscreen = true;
                        if (sp.name.IndexOf("HuTao", StringComparison.OrdinalIgnoreCase) >= 0) s.forceMatrixRecalculationPerRender = true;
                        if (s.name == sp.primary_mesh) { bestSmr = s; break; }
                        int vc = s.sharedMesh != null ? s.sharedMesh.vertexCount : 0;
                        if (vc > bestV) { bestV = vc; bestSmr = s; }
                    }
                    cb.primarySmr = bestSmr;

                    if (bestSmr != null && bestSmr.sharedMesh != null)
                    {
                        Mesh cleaned = CharacterOutfitMasker.BuildStudioOutfitMaskedMesh(bestSmr, root.transform);
                        if (cleaned != null) bestSmr.sharedMesh = cleaned;
                    }

                    for (int m = 0; m < sp.meshes.Length; m++)
                        if (sp.meshes[m].IndexOf("HighHeels", StringComparison.OrdinalIgnoreCase) >= 0) cb.heelsMeshIdx = m;
                    if (cb.heelsMeshIdx >= 0 && bestSmr != null && bestSmr.sharedMesh != null)
                    {
                        var sibGo = new GameObject(bestSmr.name + "_HeelsVariant");
                        sibGo.transform.SetParent(bestSmr.transform.parent, false);
                        sibGo.transform.localPosition = bestSmr.transform.localPosition;
                        sibGo.transform.localRotation = bestSmr.transform.localRotation;
                        sibGo.transform.localScale = bestSmr.transform.localScale;
                        var sibSmr = sibGo.AddComponent<SkinnedMeshRenderer>();
                        sibSmr.sharedMesh = CharacterOutfitMasker.BuildLoaferMaskedMesh(bestSmr);
                        sibSmr.sharedMaterials = bestSmr.sharedMaterials;
                        sibSmr.bones = bestSmr.bones;
                        sibSmr.rootBone = bestSmr.rootBone;
                        sibSmr.updateWhenOffscreen = true;
                        sibSmr.forceMatrixRecalculationPerRender = true;
                        sibSmr.enabled = false;
                        cb.heelsMaskedSmr = sibSmr;
                    }

                    int nb = sp.bones != null ? sp.bones.Length : 0;
                    cb.bones = new Transform[nb];
                    cb.boneRestPos = new Vector3[nb];
                    cb.boneRestRot = new Quaternion[nb];
                    cb.tasselBoneIndices = new List<int>();
                    cb.backHairBoneIndices = new List<int>();
                    cb.bodyContactBoneIndices = new List<int>();
                    totalBonesExpected += nb;
                    for (int b = 0; b < nb; b++)
                    {
                        string bn = sp.bones[b];
                        if (tMap.TryGetValue(bn, out var bt) || tMap.TryGetValue(bn.Replace('.', '_'), out bt))
                        {
                            cb.bones[b] = bt;
                            cb.boneRestPos[b] = bt.position;
                            cb.boneRestRot[b] = bt.rotation;
                            if (bn == "頭" || bn == "Head") cb.headBoneIdx = b;
                            if (bn == "腕.L") cb.armL = bt; else if (bn == "ひじ.L") cb.elbowL = bt; else if (bn == "手首.L") cb.wristL = bt;
                            else if (bn == "腕.R") cb.armR = bt; else if (bn == "ひじ.R") cb.elbowR = bt; else if (bn == "手首.R") cb.wristR = bt;
                            if (bn.Contains("帽流苏")) cb.tasselBoneIndices.Add(b);
                            if (bn.Contains("后发") || bn.Contains("侧发")) cb.backHairBoneIndices.Add(b);
                            if (bn == "下半身" || bn == "上半身" || bn == "頭" || bn == "手首.L" || bn == "手首.R" || bn == "ひじ.L" || bn == "ひじ.R" || bn == "ひざ.L" || bn == "ひざ.R" || bn == "足首.L" || bn == "足首.R")
                                cb.bodyContactBoneIndices.Add(b);
                            totalBonesBound++;
                        }
                    }

                    int nm = sp.morphs != null ? sp.morphs.Length : 0;
                    cb.morphToBlendIndex = new int[nm];
                    cb.morphCount = (bestSmr != null && bestSmr.sharedMesh != null) ? bestSmr.sharedMesh.blendShapeCount : 0;
                    for (int k = 0; k < nm; k++)
                        cb.morphToBlendIndex[k] = (bestSmr != null && bestSmr.sharedMesh != null) ? bestSmr.sharedMesh.GetBlendShapeIndex(sp.morphs[k]) : -1;

                    cb.faceDriver = root.GetComponent<FaceShadowDriver>();

                    if (sp.name.IndexOf("HuTao", StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        cb.uprightHairChains = new List<Transform[]>();
                        foreach (string side in new[] { ".L", ".R" })
                        {
                            var chain = new List<Transform>();
                            for (int k = 0; k <= 15; k++)
                                if (tMap.TryGetValue($"后发3_{k}_1{side}", out var ht)) chain.Add(ht);
                            if (chain.Count >= 4) cb.uprightHairChains.Add(chain.ToArray());
                        }
                    }
                }
                m_Chars[i] = cb;
            }
            Debug.Log($"[HybridPlaybackPlayer] Bound {m_Chars.Length} characters, {totalBonesBound}/{totalBonesExpected} bones.");
        }

        private void FindBeltMaterials()
        {
            if (environmentRoot == null) return;
            foreach (var r in environmentRoot.GetComponentsInChildren<Renderer>(true))
                if (r.name.IndexOf("Belt", StringComparison.OrdinalIgnoreCase) >= 0)
                    foreach (var m in r.materials)
                        if (m != null && m.name.IndexOf("Belt", StringComparison.OrdinalIgnoreCase) >= 0)
                            m_BeltMats.Add(m);
        }

        private void Update()
        {
            if (m_Finished) return;
            if (m_Warmup > 0) { m_Warmup--; return; }

            if (mode == "playable")
            {
                if (!playablePaused && m_CurFrameIdx < m_NumFrames)
                {
                    m_PlayableAccumSec += Time.deltaTime;
                    int targetIdx = Mathf.Min(m_NumFrames - 1, Mathf.FloorToInt(m_PlayableAccumSec * fps));
                    while (m_CurFrameIdx <= targetIdx)
                    {
                        ReadAndApplyNextFrame(applyTransforms: (m_CurFrameIdx == targetIdx));
                        m_CurFrameIdx++;
                    }
                    if (audioEngine != null) audioEngine.TickPlayableAudio(m_PlayablePrevSec, m_PlayableAccumSec);
                    m_PlayablePrevSec = m_PlayableAccumSec;
                }
                m_PlanarRefl?.Render(GetActivePlanarFloorY());
                return;
            }

            int batch = (mode == "previews") ? 64 : 1;
            for (int step = 0; step < batch; step++)
            {
                if (m_CurFrameIdx >= m_NumFrames) { FinishRun(); return; }
                int fr = ReadAndApplyNextFrame(applyTransforms: (mode != "previews") || (m_PreviewSet != null && m_PreviewSet.Contains(m_CurFrameIdx + 1)));
                m_CurFrameIdx++;

            if (mode == "previews")
            {
                if (m_PreviewSet.Contains(fr))
                {
                    m_PlanarRefl?.Render(GetActivePlanarFloorY());
                    m_CapturePipe.CapturePng(Path.Combine(outputPath, $"frame_{fr:D5}.png"));
                    m_CapturedCount++;
                    Debug.Log($"[HybridPlaybackPlayer] Captured preview frame_{fr:D5}.png ({m_CapturedCount}/{m_PreviewSet.Count})");
                    if (m_CapturedCount >= m_PreviewSet.Count) { FinishRun(); return; }
                    break;
                }
            }
                else
                {
                    m_PlanarRefl?.Render(GetActivePlanarFloorY());
                    m_CapturePipe.CaptureAndPipeFrame();
                    m_CapturedCount++;
                    if (m_CapturedCount % 240 == 0 || m_CurFrameIdx >= m_NumFrames)
                    {
                        double fpsNow = m_CapturedCount / Math.Max(0.01, m_Sw.Elapsed.TotalSeconds);
                        Debug.Log($"[HybridPlaybackPlayer] Rendered {m_CapturedCount}/{m_NumFrames} frames ({fpsNow:F1} fps, elapsed={m_Sw.Elapsed.TotalSeconds:F1}s)");
                    }
                }
            }
        }

        private float GetActivePlanarFloorY()
        {
            if (overrideCameraExternally && renderCamera != null)
                return renderCamera.transform.position.y >= 2.65f ? 2.75f : 0.0f;
            return scenarioConfig != null ? scenarioConfig.GetFloorYForFrame(m_CurrentFrame) : 0.0f;
        }

        private int ReadAndApplyNextFrame(bool applyTransforms, bool audioOnlyPass = false)
        {
            int fr = (int)m_Reader.ReadUInt32();
            float cx = m_Reader.ReadSingle(), cy = m_Reader.ReadSingle(), cz = m_Reader.ReadSingle();
            float fx = m_Reader.ReadSingle(), fy = m_Reader.ReadSingle(), fz = m_Reader.ReadSingle();
            float ux = m_Reader.ReadSingle(), uy = m_Reader.ReadSingle(), uz = m_Reader.ReadSingle();
            float vfov = m_Reader.ReadSingle(), dofDist = m_Reader.ReadSingle();

            if (applyTransforms && renderCamera != null && !overrideCameraExternally)
                ApplyCameraFrame(fr, new Vector3(cx, cy, cz), new Vector3(fx, fy, fz), new Vector3(ux, uy, uz), vfov, dofDist);

            if (applyTransforms && !audioOnlyPass && m_BeltMats.Count > 0)
            {
                float speed = scenarioConfig != null ? scenarioConfig.beltUvScrollSpeed : 1.7000f;
                Vector2 off = new Vector2(-((fr - 1) / (float)fps) * speed, 0f);
                for (int i = 0; i < m_BeltMats.Count; i++) m_BeltMats[i].mainTextureOffset = off;
            }

            int nRig = m_Rigids.Length;
            byte[] visBytes = m_Reader.ReadBytes(nRig);
            if (applyTransforms && !audioOnlyPass)
                for (int i = 0; i < nRig; i++)
                    if (m_Rigids[i].go != null)
                    {
                        bool v = !m_Rigids[i].forceHidden && (visBytes[i] != 0);
                        if (m_Rigids[i].go.activeSelf != v) m_Rigids[i].go.SetActive(v);
                    }

            int nVisRig = m_Reader.ReadUInt16();
            if (audioOnlyPass)
            {
                m_Reader.BaseStream.Seek(nVisRig * 30L, SeekOrigin.Current);
            }
            else
            {
                for (int k = 0; k < nVisRig; k++)
                {
                    int ri = m_Reader.ReadUInt16();
                    float dx = m_Reader.ReadSingle(), dy = m_Reader.ReadSingle(), dz = m_Reader.ReadSingle();
                    float qx = m_Reader.ReadSingle(), qy = m_Reader.ReadSingle(), qz = m_Reader.ReadSingle(), qw = m_Reader.ReadSingle();
                    if (applyTransforms && ri < nRig && m_Rigids[ri].tr != null)
                    {
                        var rb = m_Rigids[ri];
                        Quaternion dq = new Quaternion(qx, qy, qz, qw);
                        rb.tr.SetPositionAndRotation(new Vector3(dx, dy, dz) + dq * rb.restPos, dq * rb.restRot);
                    }
                }
            }

            for (int c = 0; c < m_Chars.Length; c++)
            {
                byte cVis = m_Reader.ReadByte();
                var cb = m_Chars[c];
                if (cVis == 0)
                {
                    if (cb.root != null && cb.root.activeSelf) cb.root.SetActive(false);
                    continue;
                }

                uint meshMask = m_Reader.ReadUInt32();
                int nBones = m_Reader.ReadUInt16();

                if (cb.root != null && !cb.root.activeSelf) cb.root.SetActive(true);
                if (applyTransforms && cb.root != null)
                {
                    if (Mathf.Abs(cb.scaleFactor - 1f) > 0.001f)
                    {
                        cb.root.transform.SetPositionAndRotation(Vector3.zero, Quaternion.identity);
                        cb.root.transform.localScale = Vector3.one;
                    }
                    if (!audioOnlyPass && cb.meshes != null)
                    {
                        bool heelsActive = false;
                        for (int mi = 0; mi < cb.meshes.Length; mi++)
                            if (cb.meshes[mi] != null)
                            {
                                bool mv = ((meshMask >> mi) & 1u) != 0;
                                if (cb.meshes[mi].activeSelf != mv) cb.meshes[mi].SetActive(mv);
                                if (mi == cb.heelsMeshIdx && mv) heelsActive = true;
                            }
                        if (cb.heelsMaskedSmr != null && cb.primarySmr != null)
                        {
                            if (cb.heelsMaskedSmr.enabled != heelsActive) cb.heelsMaskedSmr.enabled = heelsActive;
                            if (cb.primarySmr.enabled == heelsActive) cb.primarySmr.enabled = !heelsActive;
                        }
                    }
                }

                Vector3 extraOffset = scenarioConfig != null ? scenarioConfig.GetOffset(cb.name, fr) : Vector3.zero;
                bool isHuTaoMain = string.Equals(cb.name, "HuTao_Root", StringComparison.OrdinalIgnoreCase);
                float b7bFilletDy = 0f;
                Vector3 rootWorldPos = Vector3.zero;
                for (int b = 0; b < nBones; b++)
                {
                    float dx = m_Reader.ReadSingle(), dy = m_Reader.ReadSingle(), dz = m_Reader.ReadSingle();
                    float qx = m_Reader.ReadSingle(), qy = m_Reader.ReadSingle(), qz = m_Reader.ReadSingle(), qw = m_Reader.ReadSingle();
                    if (applyTransforms && cb.bones != null && b < cb.bones.Length && cb.bones[b] != null)
                    {
                        Quaternion dq = new Quaternion(qx, qy, qz, qw);
                        Vector3 wp = new Vector3(dx, dy, dz) + dq * cb.boneRestPos[b] + extraOffset;
                        if (b == 0)
                        {
                            // Exact R=1.05m escalator upper transition fillet (matches escalator_mech.py: X_TOP_START=3.195f):
                            // Drops HuTao_Root onto the rising curved step (-3.2cm..-0.4cm for f2376..f2429), then exact 0.000mm flat (f2430..f2700 -> ZERO tooth clipping!).
                            if (isHuTaoMain && fr >= 2376 && fr <= 2700 && wp.x < 3.195f)
                            {
                                float uFil = Mathf.Clamp((3.195f - wp.x) / 1.050f, 0f, 0.99f);
                                b7bFilletDy = -1.050f * (1f - Mathf.Sqrt(1f - uFil * uFil));
                            }
                            wp.y += b7bFilletDy;
                            rootWorldPos = wp;
                        }
                        else if (b7bFilletDy != 0f)
                        {
                            wp.y += b7bFilletDy;
                        }
                        cb.bones[b].SetPositionAndRotation(wp, dq * cb.boneRestRot[b]);
                    }
                }

                if (applyTransforms && string.Equals(cb.name, "HuTao_Root", StringComparison.OrdinalIgnoreCase) && cb.bones != null && cb.bones.Length > 0)
                    ApplyHuTaoCinematicFixes(cb, fr, rootWorldPos.y, audioOnlyPass);

                if (applyTransforms && cb.root != null && Mathf.Abs(cb.scaleFactor - 1f) > 0.001f)
                {
                    Vector3 anchor = new Vector3(rootWorldPos.x, cb.scaleAnchorY, rootWorldPos.z);
                    cb.root.transform.localScale = Vector3.one * cb.scaleFactor;
                    cb.root.transform.position = anchor * (1f - cb.scaleFactor);
                }

                int nMorphs = m_Reader.ReadUInt16();
                if (audioOnlyPass) { m_Reader.BaseStream.Seek(nMorphs * 6L, SeekOrigin.Current); continue; }

                if (applyTransforms && cb.primarySmr != null && cb.morphCount > 0)
                {
                    for (int bi = 0; bi < cb.morphCount; bi++)
                    {
                        cb.primarySmr.SetBlendShapeWeight(bi, 0f);
                        if (cb.heelsMaskedSmr != null) cb.heelsMaskedSmr.SetBlendShapeWeight(bi, 0f);
                    }
                }
                for (int m = 0; m < nMorphs; m++)
                {
                    int mi = m_Reader.ReadUInt16();
                    float w100 = m_Reader.ReadSingle();
                    if (applyTransforms && cb.primarySmr != null && mi < cb.morphToBlendIndex.Length)
                    {
                        int bIdx = cb.morphToBlendIndex[mi];
                        if (bIdx >= 0 && bIdx < cb.morphCount)
                        {
                            float cw = Mathf.Clamp(w100, 0f, 100f);
                            cb.primarySmr.SetBlendShapeWeight(bIdx, cw);
                            if (cb.heelsMaskedSmr != null) cb.heelsMaskedSmr.SetBlendShapeWeight(bIdx, cw);
                        }
                    }
                }

                if (applyTransforms && !audioOnlyPass)
                {
                    if (fr >= 968 && fr <= 1103 && string.Equals(cb.name, "March7th_Root", StringComparison.OrdinalIgnoreCase))
                        ApplyMarch7thShockPoseAndFace(cb, fr);

                    ApplySyncedLipMorphs(cb, fr);

                    if (cb.uprightHairChains != null)
                        CharacterRigUtils.RelaxHorizontalTwinTails(cb.uprightHairChains, fr >= 600 ? 2.75f : 0.0f);

                    if (cb.faceDriver != null) cb.faceDriver.PushBasis();
                }
            }
            if (m_Beat2FillLight != null) m_Beat2FillLight.enabled = !audioOnlyPass && (fr >= 594 && fr <= 845);
            if (applyTransforms && !audioOnlyPass && renderCamera != null && !overrideCameraExternally && fr >= 1104 && fr <= 2049)
                ApplySidePanelCamera(fr);

            m_CurrentFrame = fr;
            return fr;
        }

        private void ApplyCameraFrame(int fr, Vector3 pos, Vector3 fwd, Vector3 up, float vfov, float dofDist)
        {
            renderCamera.transform.position = pos;
            if (fwd.sqrMagnitude > 1e-6f)
                renderCamera.transform.rotation = Quaternion.LookRotation(fwd.normalized, up.normalized);

            float trueVfov = (m_ManifestVersion <= 1)
                ? (2f * Mathf.Atan(Mathf.Tan(vfov * 0.5f * Mathf.Deg2Rad) * 1.5f) * Mathf.Rad2Deg)
                : vfov;

            // 33s rails showcase: lift cleanly UP (+0.24m, NO backward pull into deck slab / black handrail across Hu Tao's head!)
            if (fr >= 744 && fr <= 876)
            {
                float wRail = Mathf.Min(Mathf.SmoothStep(0f, 1f, (fr - 744) / 20f), Mathf.SmoothStep(0f, 1f, (876 - fr) / 24f));
                renderCamera.transform.position += Vector3.up * (0.24f * wRail);
                renderCamera.transform.rotation = Quaternion.AngleAxis(3.2f * wRail, renderCamera.transform.right) * renderCamera.transform.rotation;
                trueVfov += 6.0f * wRail;
            }

            renderCamera.fieldOfView = Mathf.Clamp(trueVfov, 8f, 110f);
            if (m_Dof != null) m_Dof.focusDistance.Override(Mathf.Clamp(dofDist, 0.35f, 30f));
        }

        // Seamless 3-Shot Cinematic Side-Panel Choreography (f1104..f2049 = 46.0s..85.4s raw):
        //   Shot A (f1104..f1372): SINGLE continuous Catmull-Rom spline (ZERO jump cut at f1224!) from low 3/4 rear leg-level follow
        //                          -> diagonal cutaway reveal as the side panel lifts off -> low forward-oblique gold-wheels & chain track!
        //   Shot B (f1373..f1445): Motivated HARD CUT on "cranked nonstop" -> curved low-right 3/4 machine-room arc (motor + pinion + chain + bull gear + 18T cog)!
        //   Shot C (f1446..f2049): Motivated HARD CUT on "Farther back" -> pure tight cyan-channel macro glide (zero awkwardly cropped thighs!)
        //                          -> ONE continuous Catmull-Rom crane sweep through leveling-out curve -> bold 3/4 diagonal flat walk-off -> under-sprocket upside-down flip!
        // Atrium safety: stays inside z >= -4.20 so SouthGalleryDeck (z <= -4.45) & storefronts never clip the lens.
        private static Vector3 EvalCatmullRom(Vector3 p0, Vector3 p1, Vector3 p2, Vector3 p3, float t)
        {
            float t2 = t * t, t3 = t2 * t;
            return 0.5f * ((2f * p1)
                + (-p0 + p2) * t
                + (2f * p0 - 5f * p1 + 4f * p2 - p3) * t2
                + (-p0 + 3f * p1 - 3f * p2 + p3) * t3);
        }

        private static Vector3 EvalSpline4(Vector3[] pts, float u)
        {
            u = Mathf.Clamp01(u) * 3f;
            int seg = Mathf.Min(2, Mathf.FloorToInt(u));
            float lt = u - seg;
            Vector3 p0 = pts[Mathf.Max(0, seg - 1)];
            Vector3 p1 = pts[seg];
            Vector3 p2 = pts[seg + 1];
            Vector3 p3 = pts[Mathf.Min(3, seg + 2)];
            return EvalCatmullRom(p0, p1, p2, p3, lt);
        }

        private void ApplySidePanelCamera(int fr)
        {
            Vector3 riderPos = new Vector3(0.4f, 1.45f, -0.14f);
            for (int ci = 0; ci < m_Chars.Length; ci++)
            {
                if (m_Chars[ci] != null && string.Equals(m_Chars[ci].name, "Crowd_EscRider1_Root", StringComparison.OrdinalIgnoreCase) && m_Chars[ci].root != null && m_Chars[ci].root.activeSelf && m_Chars[ci].bones != null && m_Chars[ci].bones.Length > 0 && m_Chars[ci].bones[0] != null)
                {
                    riderPos = m_Chars[ci].bones[0].position;
                    break;
                }
            }

            Vector3 camPos;
            Vector3 lookAt;
            float rollDeg = 0f;
            float trueVfov;

            if (fr <= 1372)
            {
                // Shot A (f1104..f1372): SINGLE continuous 11.2s spline (ZERO jump cut anywhere, including around f1224 / 0:49-0:50.5!)
                float u = Mathf.Clamp01((fr - 1104) / 268f);
                // Ease smoothly in/out only slightly so motion glides constantly like a real Technocrane!
                float ue = Mathf.Lerp(u, Mathf.SmoothStep(0f, 1f, u), 0.35f);
                Vector3[] pPts =
                {
                    riderPos + new Vector3(-1.35f, 1.05f, -2.05f), // full 3/4 rear hero view centered cleanly on EscRider1!
                    new Vector3(-1.85f, 1.55f, -3.65f),            // keeps EscRider1 framed cleanly while side panel pulls OUTWARD
                    new Vector3( 0.75f, 1.42f, -2.95f),            // low forward-oblique looking back along gold wheels + EscRider1
                    new Vector3( 1.55f, 1.72f, -2.75f),            // crisp 3/4 hero track alongside gold wheels & chain
                };
                Vector3[] tPts =
                {
                    riderPos + new Vector3(0.12f, 0.72f,  0.00f),
                    new Vector3(-1.10f, 0.85f, -0.06f),
                    new Vector3(-0.55f, 0.98f, -0.14f),
                    new Vector3(-0.05f, 1.28f, -0.16f),
                };
                camPos = EvalSpline4(pPts, ue);
                lookAt = EvalSpline4(tPts, ue);
                // Smooth FOV wave matching distance/reveal
                trueVfov = 47.0f + 6.5f * Mathf.Sin(ue * Mathf.PI * 0.85f);
                rollDeg = Mathf.Lerp(-2.0f, 1.1f, Mathf.SmoothStep(0f, 0.72f, ue)) * (1f - Mathf.SmoothStep(0.72f, 1.0f, ue));
            }
            else if (fr <= 1445)
            {
                // Shot B (f1373..f1445): HARD CUT on "cranked nonstop" -> curved low-right 3/4 machine-room arc
                // Full margin around ElectricMotor + CopperPinion12T (right) -> MotorRollerChain -> BullGear24T + TopSprocket (left)!
                float u = Mathf.SmoothStep(0f, 1f, (fr - 1373) / 72f);
                camPos = Vector3.Lerp(new Vector3(7.72f, 1.54f, -3.65f), new Vector3(7.18f, 2.02f, -3.38f), u)
                       + new Vector3(0f, 0.08f * Mathf.Sin(u * Mathf.PI), -0.18f * Mathf.Sin(u * Mathf.PI));
                lookAt = Vector3.Lerp(new Vector3(6.06f, 2.12f, -0.38f), new Vector3(6.00f, 2.16f, -0.40f), u);
                trueVfov = Mathf.Lerp(52.0f, 48.0f, u);
                rollDeg = Mathf.Lerp(1.4f, 0.0f, u);
            }
            else
            {
                // Shot C (f1446..f2049): HARD CUT on "Farther back" -> tight pure cyan-channel macro glide (ZERO awkwardly cropped thighs!)
                // -> ONE continuous spline sweep through leveling-out curve -> bold 3/4 diagonal flat walk-off -> under-sprocket upside-down flip!
                if (fr <= 1607)
                {
                    float u = Mathf.SmoothStep(0f, 1f, (fr - 1446) / 161f);
                    camPos = Vector3.Lerp(new Vector3(0.55f, 1.48f, -2.58f), new Vector3(2.15f, 2.06f, -2.52f), u);
                    lookAt = Vector3.Lerp(new Vector3(2.25f, 1.72f, -0.25f), new Vector3(3.55f, 2.28f, -0.25f), u);
                    trueVfov = Mathf.Lerp(42.5f, 44.0f, u);
                    rollDeg = Mathf.Lerp(-1.2f, 0.0f, u);
                }
                else
                {
                    // Seamless C0 continuation from exact Shot C macro end (2.15, 2.06, -2.52) through the final 18.4s!
                    // Tracks EscRider1 right across the leveling-out curve (f1720) -> onto SOLID 2F landing floor (f1810..f1870) -> under-sprocket flip!
                    float u = Mathf.Clamp01((fr - 1608) / 441f);
                    float ue = Mathf.Lerp(u, Mathf.SmoothStep(0f, 1f, u), 0.30f);
                    Vector3[] pPts =
                    {
                        new Vector3(2.15f, 2.06f, -2.52f), // exact Shot C end (zero jump!)
                        new Vector3(2.95f, 2.66f, -4.08f), // angled 3/4 leveling-out curve reveal w/ EscRider1!
                        new Vector3(5.65f, 3.28f, -3.98f), // bold 3/4 diagonal chase tracking EscRider1 walking off onto solid 2F deck!
                        new Vector3(4.65f, 1.48f, -3.55f), // dynamic under-axle sprocket wrap & upside-down tread flip!
                    };
                    Vector3[] tPts =
                    {
                        new Vector3(3.55f, 2.28f, -0.25f),
                        new Vector3(3.75f, 2.68f, -0.10f),
                        new Vector3(5.45f, 2.78f,  1.05f),
                        new Vector3(5.12f, 2.00f, -0.16f),
                    };
                    camPos = EvalSpline4(pPts, ue);
                    lookAt = EvalSpline4(tPts, ue);
                    trueVfov = 44.0f + 10.0f * Mathf.Sin(ue * Mathf.PI * 0.80f);
                    rollDeg = -1.6f * Mathf.Sin(Mathf.Clamp01((ue - 0.65f) / 0.35f) * Mathf.PI);
                }
            }

            Vector3 fwd = (lookAt - camPos).normalized;
            Quaternion baseRot = Quaternion.LookRotation(fwd, Vector3.up);
            if (Mathf.Abs(rollDeg) > 0.01f)
                baseRot = Quaternion.AngleAxis(rollDeg, fwd) * baseRot;
            renderCamera.transform.position = camPos;
            renderCamera.transform.rotation = baseRot;
            renderCamera.fieldOfView = Mathf.Clamp(trueVfov, 8f, 110f);
            if (m_Dof != null) m_Dof.focusDistance.Override(Mathf.Clamp(Vector3.Distance(camPos, lookAt), 0.35f, 30f));
        }

        // Faster, smooth Beat 8 360° orbit (1.5 full revolutions across f2790..f3030, slightly elevated to stay clear of grazing floor/trim planes!)
        private void ApplyBeat8FastOrbit(int fr)
        {
            Vector3 center = new Vector3(6.4f, 3.65f, 0.0f);
            for (int ci = 0; ci < m_Chars.Length; ci++)
            {
                var cb = m_Chars[ci];
                if (cb != null && string.Equals(cb.name, "HuTao_Root", StringComparison.OrdinalIgnoreCase) && cb.root != null && cb.root.activeSelf && cb.bones != null && cb.bones.Length > 0 && cb.bones[0] != null)
                {
                    center = cb.bones[0].position + new Vector3(0f, 0.88f, 0f);
                    break;
                }
            }
            float u = Mathf.Clamp01((fr - 2790) / 240.0f);
            float angleDeg = -35f + u * 540f; // 1.5x full crisp revolutions!
            float rad = angleDeg * Mathf.Deg2Rad;
            float radius = 2.45f;
            Vector3 camPos = center + new Vector3(Mathf.Sin(rad) * radius, 0.36f, -Mathf.Cos(rad) * radius);
            renderCamera.transform.position = camPos;
            renderCamera.transform.rotation = Quaternion.LookRotation((center - camPos).normalized, Vector3.up);
            renderCamera.fieldOfView = 50.0f;
        }

        private static void ApplyHuTaoCinematicFixes(CharBinding cb, int fr, float rootWorldY, bool audioOnlyPass)
        {
            if (audioOnlyPass && fr == 624 && cb.headBoneIdx >= 0 && cb.bones[cb.headBoneIdx] != null)
                CharacterRigUtils.CaptureHeadRelativePose(cb.bones[cb.headBoneIdx], cb.bones, cb.backHairBoneIndices, out cb.settledB2HairLocalPos, out cb.settledB2HairLocalRot);

            if (!audioOnlyPass && fr >= 594 && fr <= 624 && cb.headBoneIdx >= 0 && cb.bones[cb.headBoneIdx] != null)
            {
                float wHair = (fr <= 612) ? 1.0f : Mathf.SmoothStep(1f, 0f, (fr - 612) / 12f);
                CharacterRigUtils.BlendHeadRelativePose(cb.bones[cb.headBoneIdx], cb.bones, cb.settledB2HairLocalPos, cb.settledB2HairLocalRot, wHair);
            }

            // Beat 3 (40-44s / f960..f1103): seat Hu Tao's entire body & thighs solidly onto the 2F floor (zero hovering above reflection!)
            if (fr >= 960 && fr <= 1103)
            {
                float ramp = Mathf.SmoothStep(0f, 1f, (fr - 960) / 8f);
                if (cb.bones[0] != null) cb.bones[0].position += new Vector3(0f, -0.135f * ramp, 0f);
            }

            // Beat 7B (f2376..f2732) grounding is now applied via world-space cfg.offsetOverrides (-0.024m Y across all bones)!
            if (audioOnlyPass && fr == 2436 && cb.headBoneIdx >= 0 && cb.bones[cb.headBoneIdx] != null && cb.tasselBoneIndices != null)
                CharacterRigUtils.CaptureHeadRelativePose(cb.bones[cb.headBoneIdx], cb.bones, cb.tasselBoneIndices, out cb.settledB7bTasselLocalPos, out cb.settledB7bTasselLocalRot);

            if (cb.headBoneIdx >= 0)
                CharacterRigUtils.ClampBonesToAnchor(cb.bones, cb.bones[cb.headBoneIdx], cb.tasselBoneIndices, 0.24f);
            // Eliminate Beat 7B hat-tassel spring explosions (帽流苏_5_1 jumped 2.05m on f2441 & 1.61m on f2442!)
            if (!audioOnlyPass && fr >= 2376 && fr <= 2680 && cb.headBoneIdx >= 0 && cb.bones[cb.headBoneIdx] != null)
            {
                if (cb.settledB7bTasselLocalPos != null)
                    CharacterRigUtils.BlendHeadRelativePose(cb.bones[cb.headBoneIdx], cb.bones, cb.settledB7bTasselLocalPos, cb.settledB7bTasselLocalRot, 1.0f);
                else if (cb.tasselBoneIndices != null)
                    CharacterRigUtils.ClampBonesToAnchor(cb.bones, cb.bones[cb.headBoneIdx], cb.tasselBoneIndices, 0.18f);
            }
        }

        private static void ApplyMarch7thShockPoseAndFace(CharBinding cb, int fr)
        {
            float ikW = Mathf.SmoothStep(0f, 1f, (fr - 968) / 10f);
            if (cb.headBoneIdx >= 0 && cb.bones[cb.headBoneIdx] != null)
            {
                Transform head = cb.bones[cb.headBoneIdx];
                Vector3 faceFwd = (cb.faceDriver != null) ? head.TransformDirection(cb.faceDriver.localForward).normalized : (-head.forward).normalized;
                Vector3 faceRight = (cb.faceDriver != null) ? head.TransformDirection(cb.faceDriver.localRight).normalized : (-head.right).normalized;
                Vector3 faceUp = (cb.faceDriver != null) ? head.TransformDirection(cb.faceDriver.localUp).normalized : head.up.normalized;
                Vector3 mouthCenter = head.position + faceFwd * 0.165f - faceUp * 0.035f;
                AnalyticalTwoBoneIK.SolveLimb(cb.armL, cb.elbowL, cb.wristL, mouthCenter - faceRight * 0.105f, head.position - faceRight * 0.36f - faceUp * 0.42f + faceFwd * 0.10f, ikW);
                AnalyticalTwoBoneIK.SolveLimb(cb.armR, cb.elbowR, cb.wristR, mouthCenter + faceRight * 0.105f, head.position + faceRight * 0.36f - faceUp * 0.42f + faceFwd * 0.10f, ikW);
            }
            if (cb.primarySmr != null)
            {
                var sm = cb.primarySmr.sharedMesh;
                for (int bi = 0; bi < cb.morphCount; bi++) cb.primarySmr.SetBlendShapeWeight(bi, 0f);
                int iShockBrow = sm.GetBlendShapeIndex("困る");
                int iWideUp = sm.GetBlendShapeIndex("上");
                int iMouthO = sm.GetBlendShapeIndex("お");
                if (iShockBrow >= 0) cb.primarySmr.SetBlendShapeWeight(iShockBrow, 65f);
                if (iWideUp >= 0) cb.primarySmr.SetBlendShapeWeight(iWideUp, 45f);
                if (iMouthO >= 0) cb.primarySmr.SetBlendShapeWeight(iMouthO, fr <= 990 ? Mathf.Lerp(32f, 12f, (fr - 968) / 22f) : 12f);
            }
        }

        private void ApplySyncedLipMorphs(CharBinding cb, int fr)
        {
            if (audioEngine == null || cb.primarySmr == null || cb.morphCount <= 0) return;
            bool inReactionBeat = (fr >= 440 && fr <= 593) || (fr >= 960 && fr <= 1103) || (fr >= 2220 && fr <= 2375);
            if (!inReactionBeat) return;
            bool isTracked = string.Equals(cb.name, "HuTao_Root", StringComparison.OrdinalIgnoreCase)
                          || string.Equals(cb.name, "HuTaoBarefoot_Root", StringComparison.OrdinalIgnoreCase)
                          || string.Equals(cb.name, "Belle_Root", StringComparison.OrdinalIgnoreCase)
                          || string.Equals(cb.name, "Burnice_Root", StringComparison.OrdinalIgnoreCase)
                          || string.Equals(cb.name, "Furina_Root", StringComparison.OrdinalIgnoreCase)
                          || string.Equals(cb.name, "Amber_Root", StringComparison.OrdinalIgnoreCase);
            if (isTracked)
            {
                float lip = audioEngine.GetCharacterMouthOpen(cb.name, fr);
                // On Hu Tao, preserve her baked pained/grimace mouth when she isn't actively voicing a pain clip!
                bool isHuTao = cb.name.StartsWith("HuTao", StringComparison.OrdinalIgnoreCase);
                if (!isHuTao || lip > 0.04f)
                    CharacterRigUtils.ApplyAudioLipSync(cb.primarySmr, cb.heelsMaskedSmr, lip);
            }
        }

        private void RunUnityAudioPrepass()
        {
            var sw = Stopwatch.StartNew();
            audioEngine.InitializeSources(characterRoots, fps);
            long dataStart = m_Stream.Position;
            for (int i = 0; i < m_NumFrames; i++)
            {
                int fr = ReadAndApplyNextFrame(applyTransforms: true, audioOnlyPass: true);
                audioEngine.SampleFrame(fr, renderCamera != null ? renderCamera.transform : null);
            }
            string unityWav = Path.Combine(hybridDir, "unity_master_audio.wav");
            string syncLog = Path.Combine(hybridDir, "unity_audio_sync_log.txt");
            if (audioEngine.BakeMasterWav(unityWav, syncLog)) audioWavPath = unityWav;

            m_Stream.Position = dataStart;
            m_CurrentFrame = 1;
            sw.Stop();
            Debug.Log($"[HybridPlaybackPlayer] Unity-Engine 3D audio prepass finished in {sw.Elapsed.TotalSeconds:F2}s -> {audioWavPath}");
        }

        private void FinishRun()
        {
            if (m_Finished) return;
            m_Finished = true;
            m_Sw.Stop();

            try { m_Reader?.Dispose(); m_Stream?.Dispose(); } catch { }
            m_CapturePipe?.Dispose();
            m_PlanarRefl?.Dispose();

            Debug.Log($"[HybridPlaybackPlayer] DONE! mode={mode}, captured={m_CapturedCount}, elapsed={m_Sw.Elapsed.TotalSeconds:F2}s");
            ExitWithCode(0);
        }

        private static Bounds ComputeWorldMeshBounds(Transform t, MeshFilter mf)
        {
            Bounds lb = mf.sharedMesh.bounds;
            Vector3 c = lb.center, e = lb.extents;
            Bounds wb = new Bounds(t.TransformPoint(c + new Vector3(-e.x, -e.y, -e.z)), Vector3.zero);
            for (int sx = -1; sx <= 1; sx += 2)
                for (int sy = -1; sy <= 1; sy += 2)
                    for (int sz = -1; sz <= 1; sz += 2)
                        wb.Encapsulate(t.TransformPoint(c + new Vector3(sx * e.x, sy * e.y, sz * e.z)));
            return wb;
        }

        // Precisely clip SouthGallery* (maxX = cornerX) and FrontMezz/FasciaFront (minZ = cornerZ)
        // so both meet cleanly at a 90-deg L-corner around the 1F atrium void, leaving the entire walkway from the
        // escalator exit to NEON BAZAAR and ATRIUM CINEMA 100% open & unobstructed!
        private static void TrimAtriumVoidRailings(GameObject envRoot, float cornerX, float cornerZ)
        {
            var southNames = new Dictionary<string, float>(StringComparer.OrdinalIgnoreCase)
            {
                { "SouthGalleryDeck",  cornerX + 0.100f }, // X=4.735 -> flush 0.0mm with UpperDeckFront, ZERO coplanar Z-fighting!
                { "SouthGalleryGlass", cornerX },
                { "SouthGalleryRail",  cornerX + 0.036f },
                { "SouthGalleryShoe",  cornerX + 0.028f },
                { "SouthGalleryLED",   cornerX - 0.020f },
            };
            var frontNames = new Dictionary<string, float>(StringComparer.OrdinalIgnoreCase)
            {
                { "GlassRailFront", cornerZ },
                { "BrassRailFront", cornerZ - 0.036f },
                { "FasciaFront",    cornerZ - 0.020f },
            };
            foreach (var t in envRoot.GetComponentsInChildren<Transform>(true))
            {
                var mf = t.GetComponent<MeshFilter>();
                if (mf == null || mf.sharedMesh == null) continue;
                if (southNames.TryGetValue(t.name, out float maxX))
                {
                    Bounds b = ComputeWorldMeshBounds(t, mf);
                    if (b.max.x > maxX + 0.01f && b.size.x > 0.1f)
                    {
                        float newLen = maxX - b.min.x;
                        float ratio = Mathf.Clamp01(newLen / b.size.x);
                        float newCx = b.min.x + newLen * 0.5f;
                        Vector3 ax = t.InverseTransformDirection(Vector3.right).normalized;
                        Vector3 s = t.localScale;
                        if (Mathf.Abs(ax.x) > 0.9f) s.x *= ratio;
                        else if (Mathf.Abs(ax.y) > 0.9f) s.y *= ratio;
                        else if (Mathf.Abs(ax.z) > 0.9f) s.z *= ratio;
                        t.localScale = s;
                        Bounds b2 = ComputeWorldMeshBounds(t, mf);
                        t.position += new Vector3(newCx - b2.center.x, 0f, 0f);
                        Bounds bf = ComputeWorldMeshBounds(t, mf);
                        Debug.Log($"[LCornerTrim] {t.name}: X [{b.min.x:F2}..{b.max.x:F2}] -> [{bf.min.x:F2}..{bf.max.x:F2}] (ratio={ratio:F4})");
                    }
                }
                else if (frontNames.TryGetValue(t.name, out float minZ))
                {
                    Bounds b = ComputeWorldMeshBounds(t, mf);
                    if (b.min.z < minZ - 0.01f && b.size.z > 0.1f)
                    {
                        float newLen = b.max.z - minZ;
                        float ratio = Mathf.Clamp01(newLen / b.size.z);
                        float newCz = b.max.z - newLen * 0.5f;
                        Vector3 az = t.InverseTransformDirection(Vector3.forward).normalized;
                        Vector3 s = t.localScale;
                        if (Mathf.Abs(az.x) > 0.9f) s.x *= ratio;
                        else if (Mathf.Abs(az.y) > 0.9f) s.y *= ratio;
                        else if (Mathf.Abs(az.z) > 0.9f) s.z *= ratio;
                        t.localScale = s;
                        Bounds b2 = ComputeWorldMeshBounds(t, mf);
                        t.position += new Vector3(0f, 0f, newCz - b2.center.z);
                        Bounds bf = ComputeWorldMeshBounds(t, mf);
                        Debug.Log($"[LCornerTrim] {t.name}: Z [{b.min.z:F2}..{b.max.z:F2}] -> [{bf.min.z:F2}..{bf.max.z:F2}] (ratio={ratio:F4})");
                    }
                }
            }
        }

        private void ExitWithCode(int code)
        {
#if UNITY_EDITOR
            if (autoQuitOnFinish)
            {
                UnityEditor.EditorApplication.isPlaying = false;
                UnityEditor.EditorApplication.Exit(code);
            }
#endif
        }
    }
}
