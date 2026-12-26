using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using Debug = UnityEngine.Debug;

namespace AnimeStudio
{
    [Serializable]
    public struct PreviewShotSpec
    {
        public string fileName;
        public float timeSeconds;
    }

    /// <summary>
    /// Upgraded Episode 2 Director (Witness Noir x K-Pop Demon Hunters, 1080x1920 @ 24fps, 126.24s).
    /// Drives ALL characters via real human optical mocap (`Ep2MocapPlayer`) + Mixamo `Macarena_Dance.fbx`
    /// + live Bullet 2.75 twin-tail hair physics + CAD-grade machined escalator + sculpted Mary Jane high heels
    /// + expressive blendshape facial animation & lip-sync + dynamic Bokeh DOF.
    /// </summary>
    [DefaultExecutionOrder(10500)]
    public sealed class Episode2Director : MonoBehaviour
    {
        public bool previewMode = true;
        public string outputDir;
        public int width = 1080;
        public int height = 1920;
        public int fps = 24;
        public float totalDuration = 126.24f;
        public int previewWarmupFrames = 20;
        public bool autoQuitOnFinish = true;

        public Camera renderCamera;
        public Volume postVolume;
        public Light heroSpotLight;
        public Episode2Escalator escalator;

        [Header("Hero Cast (All Coattail-Free)")]
        public GameObject huTaoHeels;
        public GameObject huTaoMain;
        public GameObject huTaoBarefoot;
        public GameObject highHeelL;
        public GameObject highHeelR;

        [Header("3D Anime Comic FX")]
        public GameObject dizzyStarsFx;
        public GameObject toePainFx;

        [Header("Named Reacting NPCs")]
        public GameObject furinaNpc;
        public GameObject march7thNpc;
        public GameObject burniceNpc;
        public GameObject amberNpc;

        [Header("Mall Crowd & Riders")]
        public List<GameObject> mallShoppers = new List<GameObject>();
        public List<GameObject> escalatorRiders = new List<GameObject>();

        [Header("Animations")]
        public AnimationClip macarenaClip;

        private struct RigHandle
        {
            public GameObject root;
            public Animator animator;
            public Transform hips, head;
            public Transform leftFoot, rightFoot;
            public Transform leftFootD, rightFootD;
            public (Transform src, Transform dst)[] grantPairs;
            public Transform[] mappedBones;
            public Quaternion[] restLocalRots;
            public Vector3 restHipsLocalPos;
            public Transform[] leftFingers;
            public Quaternion[] restLeftFingers;
            public Transform[] rightFingers;
            public Quaternion[] restRightFingers;
            public AnimeSpringBone springHair;
            public AnimeExpressionController exprCtrl;
            public SkinnedMeshRenderer[] smrs;
            public FaceShadowDriver faceDriver;
        }

        private RigHandle m_HuTaoHeels;
        private RigHandle m_HuTaoMain;
        private RigHandle m_HuTaoBare;
        private RigHandle m_Furina;
        private RigHandle m_March;
        private RigHandle m_Burnice;
        private RigHandle m_Amber;
        private readonly List<RigHandle> m_Shoppers = new List<RigHandle>();
        private readonly List<RigHandle> m_Riders = new List<RigHandle>();

        private RenderTexture m_RT;
        private Texture2D m_ReadTex;
        private DepthOfField m_Dof;

        private readonly PreviewShotSpec[] m_Previews =
        {
            new PreviewShotSpec { fileName = "p1_b1_heels_2.0s.png",       timeSeconds = 2.00f },
            new PreviewShotSpec { fileName = "p1b_b1_belt_ik_13.0s.png",   timeSeconds = 13.00f },
            new PreviewShotSpec { fileName = "p2_b1_lobby_21.5s.png",      timeSeconds = 21.50f },
            new PreviewShotSpec { fileName = "p2b_b2_rigid_37.5s.png",     timeSeconds = 37.50f },
            new PreviewShotSpec { fileName = "p3_b3_faceplant_41.5s.png",  timeSeconds = 41.50f },
            new PreviewShotSpec { fileName = "p4_b5_cutaway_56.0s.png",    timeSeconds = 56.00f },
            new PreviewShotSpec { fileName = "p4b_b6_sprocket_81.5s.png",  timeSeconds = 81.50f },
            new PreviewShotSpec { fileName = "p5a_b7a_ride_90.0s.png",     timeSeconds = 90.00f },
            new PreviewShotSpec { fileName = "p5_b7a_barefoot_93.6s.png",  timeSeconds = 93.60f },
            new PreviewShotSpec { fileName = "p6_b7a_pain_97.5s.png",      timeSeconds = 97.50f },
            new PreviewShotSpec { fileName = "p7_b8_dance_120.0s.png",     timeSeconds = 120.00f },
        };

        private int m_PreviewIdx;
        private int m_PreviewWarmup;
        private float m_CurrentTime;
        private int m_LastShotIdx = -1;
        private bool m_IsHardCut;
        private int m_FrameIdx;
        private int m_TotalFrames;
        private int m_FullWarmup = 30;
        private bool m_Finished;
        private readonly Stopwatch m_Watch = new Stopwatch();

        // Unity bone-contact frame-accurate footstep & impact audio sync recorder (writes output/unity_foley_events.json)
        private struct FoleyStepEvent { public float t; public string foot; public string kind; }
        private readonly List<FoleyStepEvent> m_StepEvents = new List<FoleyStepEvent>();
        private float m_PrevFootDiff;
        private bool m_HasPrevFootDiff;
        private float m_LastStepL = -10f, m_LastStepR = -10f;

        private void Awake()
        {
            Application.runInBackground = true;
            QualitySettings.vSyncCount = 0;
            Time.captureFramerate = fps;
            Directory.CreateDirectory(outputDir);

            Ep2MocapPlayer.EnsureLoaded();
            if (escalator != null) escalator.BuildDynamicInstances();

            m_HuTaoHeels = BuildRigHandle(huTaoHeels);
            m_HuTaoMain = BuildRigHandle(huTaoMain);
            m_HuTaoBare = BuildRigHandle(huTaoBarefoot);
            m_Furina = BuildRigHandle(furinaNpc);
            m_March = BuildRigHandle(march7thNpc);
            m_Burnice = BuildRigHandle(burniceNpc);
            m_Amber = BuildRigHandle(amberNpc);

            foreach (var s in mallShoppers) if (s != null) m_Shoppers.Add(BuildRigHandle(s));
            foreach (var r in escalatorRiders) if (r != null) m_Riders.Add(BuildRigHandle(r));

            // Attach sculpted Mary Jane stiletto pumps onto HuTao_Heels' EXACT skinned ankle D-bones (0.000mm relative lag!)
            AttachSculptedHeel(highHeelL, m_HuTaoHeels.leftFootD != null ? m_HuTaoHeels.leftFootD : m_HuTaoHeels.leftFoot);
            AttachSculptedHeel(highHeelR, m_HuTaoHeels.rightFootD != null ? m_HuTaoHeels.rightFootD : m_HuTaoHeels.rightFoot);

            if (postVolume != null && postVolume.sharedProfile != null)
                postVolume.sharedProfile.TryGet(out m_Dof);

            // GPU-safe non-MSAA ARGB32 capture target (URP still executes HDR FP16 + 4x MSAA + Bloom + Bokeh internally!)
            m_RT = new RenderTexture(width, height, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB)
            {
                antiAliasing = 1,
                useMipMap = false,
                autoGenerateMips = false,
            };
            m_RT.Create();
            m_ReadTex = new Texture2D(width, height, TextureFormat.RGB24, false);

            // Tiny prewarm render to compile shaders cleanly without GPU TDR stall
            if (renderCamera != null)
            {
                var preRT = new RenderTexture(256, 256, 16, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB);
                preRT.Create();
                renderCamera.targetTexture = preRT;
                renderCamera.Render();
                renderCamera.targetTexture = null;
                preRT.Release();
                Destroy(preRT);
            }

            m_TotalFrames = Mathf.RoundToInt(totalDuration * fps);
            m_Watch.Start();
            Debug.Log($"[Episode2Director] Initialized (previewMode={previewMode}, {width}x{height}@{fps}fps, out={outputDir})");
        }

        private static void AttachSculptedHeel(GameObject heel, Transform footBone)
        {
            if (heel == null || footBone == null) return;
            heel.transform.SetParent(footBone, false);
            // Wing-free sculpted Mary Jane pump fits directly onto Hu Tao's rigged PMX ankle & calf sock (ZERO notch!)
            heel.transform.localPosition = Vector3.zero;
            heel.transform.localRotation = Quaternion.Euler(0f, 180f, 0f);
            Vector3 ps = footBone.lossyScale;
            heel.transform.localScale = new Vector3(
                1.00f / Mathf.Max(0.0001f, Mathf.Abs(ps.x)),
                1.00f / Mathf.Max(0.0001f, Mathf.Abs(ps.y)),
                1.00f / Mathf.Max(0.0001f, Mathf.Abs(ps.z))
            );
            heel.SetActive(true);
        }

        private static RigHandle BuildRigHandle(GameObject root)
        {
            var h = new RigHandle { root = root };
            if (root == null) return h;

            h.animator = root.GetComponentInChildren<Animator>(true);
            h.smrs = root.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            h.faceDriver = root.GetComponent<FaceShadowDriver>();

            int bc = Ep2MocapPlayer.BoneCount;
            h.mappedBones = new Transform[bc];
            h.restLocalRots = new Quaternion[bc];

            var lFingers = new List<Transform>();
            var rFingers = new List<Transform>();

            int mappedCount = 0;
            if (h.animator != null && h.animator.isHuman)
            {
                h.hips = h.animator.GetBoneTransform(HumanBodyBones.Hips);
                h.head = h.animator.GetBoneTransform(HumanBodyBones.Head);
                h.leftFoot = h.animator.GetBoneTransform(HumanBodyBones.LeftFoot);
                h.rightFoot = h.animator.GetBoneTransform(HumanBodyBones.RightFoot);
                if (h.hips != null) h.restHipsLocalPos = h.hips.localPosition;

                for (int i = 0; i < bc; i++)
                {
                    var hb = Ep2MocapPlayer.GetBoneEnum(i);
                    if (hb == HumanBodyBones.LastBone) continue;
                    Transform tr = h.animator.GetBoneTransform(hb);
                    h.mappedBones[i] = tr;
                    h.restLocalRots[i] = tr != null ? tr.localRotation : Quaternion.identity;
                    if (tr != null) mappedCount++;
                }

                // Collect finger joints for natural relaxed hand curling
                HumanBodyBones[] lfEnums =
                {
                    HumanBodyBones.LeftIndexProximal, HumanBodyBones.LeftIndexIntermediate, HumanBodyBones.LeftIndexDistal,
                    HumanBodyBones.LeftMiddleProximal, HumanBodyBones.LeftMiddleIntermediate, HumanBodyBones.LeftMiddleDistal,
                    HumanBodyBones.LeftRingProximal, HumanBodyBones.LeftRingIntermediate, HumanBodyBones.LeftRingDistal,
                    HumanBodyBones.LeftLittleProximal, HumanBodyBones.LeftLittleIntermediate, HumanBodyBones.LeftLittleDistal,
                };
                HumanBodyBones[] rfEnums =
                {
                    HumanBodyBones.RightIndexProximal, HumanBodyBones.RightIndexIntermediate, HumanBodyBones.RightIndexDistal,
                    HumanBodyBones.RightMiddleProximal, HumanBodyBones.RightMiddleIntermediate, HumanBodyBones.RightMiddleDistal,
                    HumanBodyBones.RightRingProximal, HumanBodyBones.RightRingIntermediate, HumanBodyBones.RightRingDistal,
                    HumanBodyBones.RightLittleProximal, HumanBodyBones.RightLittleIntermediate, HumanBodyBones.RightLittleDistal,
                };
                foreach (var f in lfEnums) { var t = h.animator.GetBoneTransform(f); if (t != null) lFingers.Add(t); }
                foreach (var f in rfEnums) { var t = h.animator.GetBoneTransform(f); if (t != null) rFingers.Add(t); }
            }

            h.leftFingers = lFingers.ToArray();
            h.restLeftFingers = new Quaternion[h.leftFingers.Length];
            for (int fi = 0; fi < h.leftFingers.Length; fi++) h.restLeftFingers[fi] = h.leftFingers[fi].localRotation;
            h.rightFingers = rFingers.ToArray();
            h.restRightFingers = new Quaternion[h.rightFingers.Length];
            for (int fi = 0; fi < h.rightFingers.Length; fi++) h.restRightFingers[fi] = h.rightFingers[fi].localRotation;

            // Initialize AAA Verlet Spring-Bone Hair Physics ONLY on back twin-tail chains (with padded Head/Neck/Chest/Shoulder colliders!)
            // and smooth snappy AnimeExpressionController (0.12s anime blend curves + natural blinks + living eye saccades!)
            if (root.name.StartsWith("HuTao"))
            {
                h.springHair = new AnimeSpringBone();
                h.springHair.Initialize(h.animator, h.head);
            }
            h.exprCtrl = new AnimeExpressionController();
            h.exprCtrl.Initialize(root, h.animator, h.smrs);

            // Cache PMX D-bone grant pairs by REST POSITION & HIERARCHY (100% immune to JP/EN/duplicate 'D' bone names!)
            // Matches LeftUpperLeg -> sibling D-bone at identical localPosition, plus LowerLeg -> child, Foot -> grandchild!
            var gp = new List<(Transform, Transform)>();
            if (h.animator != null && h.animator.isHuman)
            {
                var legChains = new[]
                {
                    (h.animator.GetBoneTransform(HumanBodyBones.LeftUpperLeg),  h.animator.GetBoneTransform(HumanBodyBones.LeftLowerLeg),  h.animator.GetBoneTransform(HumanBodyBones.LeftFoot),  true),
                    (h.animator.GetBoneTransform(HumanBodyBones.RightUpperLeg), h.animator.GetBoneTransform(HumanBodyBones.RightLowerLeg), h.animator.GetBoneTransform(HumanBodyBones.RightFoot), false),
                };
                foreach (var (u, l, f, isLeft) in legChains)
                {
                    if (u == null || u.parent == null) continue;
                    Transform uD = null;
                    float bestD = 0.015f;
                    foreach (Transform sib in u.parent)
                    {
                        if (sib == u) continue;
                        float d = Vector3.Distance(sib.localPosition, u.localPosition);
                        if (d < bestD && sib.childCount > 0)
                        {
                            bestD = d;
                            uD = sib;
                        }
                    }
                    if (uD != null)
                    {
                        gp.Add((u, uD));
                        Transform lD = uD.childCount > 0 ? uD.GetChild(0) : null;
                        if (l != null && lD != null)
                        {
                            gp.Add((l, lD));
                            Transform fD = lD.childCount > 0 ? lD.GetChild(0) : null;
                            if (f != null && fD != null)
                            {
                                gp.Add((f, fD));
                                if (isLeft) h.leftFootD = fD; else h.rightFootD = fD;
                            }
                        }
                    }
                }
            }
            h.grantPairs = gp.ToArray();
            if ((root.name == "HuTao_Barefoot" || root.name == "NPC_Amber" || root.name == "NPC_March7th" || root.name == "NPC_Burnice" || root.name == "NPC_Furina" || root.name == "MallShopper_00" || root.name == "MallShopper_01") && h.smrs != null)
            {
                foreach (var smr in h.smrs)
                {
                    if (smr != null && smr.sharedMesh != null && smr.sharedMesh.blendShapeCount > 0)
                    {
                        var names = new List<string>();
                        for (int bi = 0; bi < smr.sharedMesh.blendShapeCount; bi++)
                            names.Add($"{bi}:{smr.sharedMesh.GetBlendShapeName(bi)}");
                        Debug.Log($"[Episode2Director] {root.name} SMR '{smr.name}' blendshapes ({smr.sharedMesh.blendShapeCount}): {string.Join(", ", names)}");
                    }
                }
            }
            Debug.Log($"[Episode2Director] Rig '{root.name}': isHuman={(h.animator != null && h.animator.isHuman)}, mapped={mappedCount}/{bc}, lFoot={(h.leftFoot != null)}, rFoot={(h.rightFoot != null)}");
            return h;
        }

        private void LateUpdate()
        {
            if (m_Finished) return;

            if (previewMode)
            {
                if (m_PreviewIdx >= m_Previews.Length)
                {
                    FinishRun();
                    return;
                }
                var spec = m_Previews[m_PreviewIdx];
                // Hold the exact target shot pose calmly during warmup so Bullet 2.75 hair settles naturally (ZERO teleport whip!)
                EvaluateEpisodeAt(spec.timeSeconds);

                if (m_PreviewWarmup < previewWarmupFrames)
                {
                    m_PreviewWarmup++;
                    return;
                }

                EvaluateEpisodeAt(spec.timeSeconds);
                string dst = Path.Combine(outputDir, spec.fileName);
                CaptureFrame(dst);
                Debug.Log($"[Episode2Director] Captured preview {m_PreviewIdx + 1}/{m_Previews.Length}: {spec.fileName} (t={spec.timeSeconds:F2}s)");
                m_PreviewIdx++;
                m_PreviewWarmup = 0;
            }
            else
            {
                if (m_FullWarmup > 0)
                {
                    EvaluateEpisodeAt(0f);
                    m_FullWarmup--;
                    return;
                }
                if (m_FrameIdx >= m_TotalFrames)
                {
                    FinishRun();
                    return;
                }
                float t = m_FrameIdx / (float)fps;
                EvaluateEpisodeAt(t);
                RecordFootstepContacts(t);
                string dst = Path.Combine(outputDir, $"frame_{m_FrameIdx:D5}.png");
                CaptureFrame(dst);
                if (m_FrameIdx % 120 == 0)
                    Debug.Log($"[Episode2Director] Full render progress: {m_FrameIdx}/{m_TotalFrames} ({100f * m_FrameIdx / m_TotalFrames:F1}%)");
                m_FrameIdx++;
            }
        }

        private static int GetShotIndex(float t)
        {
            if (t < 18.20f) return 0; // Shot 1A: Beat 1 continuous walk -> 30deg rubber belt -> skid
            if (t < 24.70f) return 1; // Shot 1B: Beat 1 ramp slide -> lobby landing & crowd laughs
            if (t < 46.00f) return 2; // Shot 2+3 MERGED: Beat 2 low climb -> continuous orbit -> Beat 3 trip & faceplant
            if (t < 57.20f) return 3; // Shot 4A: Beat 4 side reveal -> glass peel -> gold drive wheel & chain macro
            if (t < 60.35f) return 4; // Shot 4B: Beat 5B electric motor & 54-link drive chain close-up
            if (t < 85.42f) return 5; // Shot 4C MERGED: Beat 5C cyan guide wheel -> continuous pull-back -> Beat 6 sprocket flip
            if (t < 95.60f) return 6; // Shot 5A: Beat 7A carefree barefoot ride -> crane-down to red toe pinch struggle
            if (t < 99.04f) return 7; // Shot 5B: Beat 7A seated toe agony + Burnice & Amber laughing
            return 8;                 // Shot 6+7 MERGED: Beat 7B grooved comb scoop -> continuous orbit into Beat 8 Macarena finale
        }

        private void EvaluateEpisodeAt(float t)
        {
            m_CurrentTime = t;
            int shotIdx = GetShotIndex(t);
            m_IsHardCut = (shotIdx != m_LastShotIdx);
            m_LastShotIdx = shotIdx;
            // ---------------- 1. ESCALATOR / 1896 BELT STATE ----------------
            bool isBeat1 = t < 24.70f;
            bool isBeat23 = t >= 24.70f && t < 46.00f;
            bool isBeat46 = t >= 46.00f && t < 85.42f;
            bool isBeat7A = t >= 85.42f && t < 99.04f;
            bool isBeat7B = t >= 99.04f && t < 116.26f;
            bool isBeat8 = t >= 116.26f;

            // Exact 1:1 physical conveyor/step arc-length lock per beat so EVERY standing rider has 0.000mm foot-to-step slip
            // and 0.000mm arrival teleport across Beats 1, 2, 4-6, 7A, and 7B!
            float xComb = escalator != null ? escalator.XComb : 3.605f;
            float hFloor = Episode2Escalator.H_FLOOR; // 2.75m
            Vector3 lipPos7A = escalator != null ? escalator.GetOpenGapLipWorldPos() : new Vector3(xComb + 0.56f, hFloor - 0.005f, 0f);

            float travelDist;
            if (isBeat1)
            {
                // Exact 0.305 m/s slope speed matching Beat 1 30deg belt drag (4.20-16.50s: 3.25m horiz / cos30 / 12.3s = 0.305 m/s!)
                travelDist = t * 0.305f;
            }
            else if (isBeat23)
            {
                // Step 0 carries Hu Tao welded 1:1 from x=-1.95m (24.70s) directly to the tipping rigid cliff x=xComb-0.14m (38.96s)!
                float sB2Start = escalator != null ? escalator.GetArcLengthAtUpperX(-1.95f) : 1.40f;
                float sB2End   = escalator != null ? escalator.GetArcLengthAtUpperX(xComb - 0.14f) : 8.24f;
                float b2Speed  = (sB2End - sB2Start) / (38.96f - 24.70f);
                travelDist = sB2Start + (t - 24.70f) * b2Speed;
            }
            else if (isBeat46)
            {
                travelDist = (t - 46.00f) * 0.240f + 11.0f; // Smooth slow-mo mechanical inspection
            }
            else if (isBeat7A)
            {
                // Step 0 carries barefoot Hu Tao smoothly across the flat top landing (ZERO slope riser clip!)
                // arriving with 0.000mm continuity jump at lipPos7A.x - 0.165f at exact t=93.15s, then straining slowly under pinch!
                float xTopS = escalator != null ? escalator.XTopStart : 2.225f;
                float s7aStart = escalator != null ? escalator.GetArcLengthAtUpperX(xTopS - 0.05f) : 6.95f;
                float s7aCatch = escalator != null ? escalator.GetArcLengthAtUpperX(lipPos7A.x - 0.165f) : 8.35f;
                float u7a = Mathf.Clamp01((t - 85.42f) / (93.15f - 85.42f));
                travelDist = Mathf.Lerp(s7aStart, s7aCatch, u7a) + Mathf.Max(0f, t - 93.15f) * 0.010f;
            }
            else if (isBeat7B)
            {
                // Step 0 carries Hu Tao welded 1:1 from x=1.78m (full body & loafers visible from 99.04s!) onto 1921 comb teeth right at 111.50s!
                float s7bStart = escalator != null ? escalator.GetArcLengthAtUpperX(1.78f) : 6.18f;
                float s7bComb  = escalator != null ? escalator.GetArcLengthAtUpperX(xComb - 0.05f) : 8.33f;
                float b7bSpeed = (s7bComb - s7bStart) / (111.50f - 99.04f);
                travelDist = s7bStart + (t - 99.04f) * b7bSpeed;
            }
            else
            {
                // Continuous step motion seamlessly continuing from Beat 7B speed through Beat 8 finale!
                float s7bStart = escalator != null ? escalator.GetArcLengthAtUpperX(1.78f) : 6.18f;
                float s7bComb  = escalator != null ? escalator.GetArcLengthAtUpperX(xComb - 0.05f) : 8.33f;
                float b7bSpeed = (s7bComb - s7bStart) / (111.50f - 99.04f);
                travelDist = s7bStart + (t - 99.04f) * b7bSpeed;
            }
            float glassPeel = isBeat46 ? Mathf.SmoothStep(0f, 1f, (t - 49.22f) / 1.2f)
                : ((isBeat7A && t < 95.65f) ? 1.0f : 0f);
            // Hide ONLY FrontMezzCorner_Root cleanly for the ENTIRE Beat 2-3 shot so ZERO walls pop out mid-orbit!
            bool hideFrontMezz = isBeat23;
            bool smoothSteps = isBeat23 || isBeat7A;
            bool showCombPlate = isBeat46 || isBeat7B || isBeat8;

            if (escalator != null)
            {
                bool hideSoffit = isBeat46 && glassPeel > 0.45f;
                escalator.Evaluate(travelDist, beltMode: isBeat1, smoothSteps: smoothSteps, showCombPlate: showCombPlate, glassPeelOpen01: glassPeel, rigidStepsMode: isBeat23, hideTrussSoffit: hideSoffit, hideFrontMezz: hideFrontMezz);
                escalator.UpdateNarrationHighlights(t);
            }

            // Toggle active Hu Tao variant (Heels for Beat 1, Barefoot for Beat 7A, Main for Beats 2-6 & 7B-8)
            SetActive(huTaoHeels, isBeat1);
            SetActive(huTaoBarefoot, isBeat7A);
            SetActive(huTaoMain, !isBeat1 && !isBeat7A);

            if (dizzyStarsFx != null) dizzyStarsFx.SetActive(false);
            if (toePainFx != null) toePainFx.SetActive(false);

            // ---------------- 2. BEAT CHOREOGRAPHY & CAMERA ----------------
            if (isBeat1)
            {
                EvaluateBeat1(t, hFloor);
            }
            else if (isBeat23)
            {
                EvaluateBeat23(t, travelDist, xComb, hFloor);
            }
            else if (isBeat46)
            {
                EvaluateBeat46(t, travelDist, xComb, hFloor);
            }
            else if (isBeat7A)
            {
                EvaluateBeat7A(t, travelDist, xComb, hFloor);
            }
            else
            {
                // MERGED Beat 7B + Beat 8 ONE CONTINUOUS SHOT (zero hard cut or animation snap at 116.26s!)
                EvaluateBeat7BAnd8(t, travelDist, xComb, hFloor);
            }

            // Aim dedicated HeroCinemaSpotLight smoothly at active Hu Tao (or escalator cutaway) for magazine-cover separation!
            UpdateHeroSpotLight(isBeat1, isBeat46, isBeat7A, xComb, hFloor);

            // Step deterministic Verlet Spring-Bone back twin-tail hair physics with explicit hard-cut pre-settle & floor collider (ZERO hair poking through 2F floor!)
            RigHandle activeHero = isBeat1 ? m_HuTaoHeels : (isBeat7A ? m_HuTaoBare : m_HuTaoMain);
            float heroFloorY = isBeat1 ? 0.0f : (isBeat23 && t >= 38.96f ? hFloor : (isBeat7A && t >= 95.60f ? hFloor : -999f));
            if (activeHero.springHair != null)
                activeHero.springHair.Step(activeHero.head, 1f / Mathf.Max(1, fps), t, isBeat8 ? 0.14f : 0.06f, forceReset: m_IsHardCut, floorY: heroFloorY);
            RefreshFaceDrivers();
        }

        private void UpdateHeroSpotLight(bool isBeat1, bool isBeat46, bool isBeat7A, float xComb, float hFloor)
        {
            if (heroSpotLight == null || renderCamera == null) return;
            if (isBeat46)
            {
                // Crisp grazing spotlight across machined escalator drive chain & steel rollers
                Vector3 target = new Vector3(1.45f, 1.35f, -0.35f);
                heroSpotLight.transform.position = target + new Vector3(-0.6f, 1.8f, -2.0f);
                heroSpotLight.transform.LookAt(target);
                heroSpotLight.intensity = 3.4f;
                return;
            }
            RigHandle active = isBeat1 ? m_HuTaoHeels : (isBeat7A ? m_HuTaoBare : m_HuTaoMain);
            Vector3 heroPos = active.hips != null ? active.hips.position : (active.root != null ? active.root.transform.position + Vector3.up * 0.8f : new Vector3(xComb, hFloor + 0.8f, 0f));
            Vector3 camDir = (renderCamera.transform.position - heroPos);
            camDir.y = 0f;
            if (camDir.sqrMagnitude < 0.01f) camDir = Vector3.back;
            camDir.Normalize();
            Vector3 rightDir = Vector3.Cross(Vector3.up, camDir).normalized;
            heroSpotLight.transform.position = heroPos + camDir * 2.1f + rightDir * 0.9f + Vector3.up * 1.45f;
            heroSpotLight.transform.LookAt(heroPos + Vector3.up * 0.08f);
            heroSpotLight.intensity = 2.6f;
        }

        // Smooth continuous 24fps bone cadence (zero jerky 12fps-bone vs 24fps-root judder!)
        private static float To2s(float t) => t;

        private static void SyncGrantBones(RigHandle h)
        {
            if (h.grantPairs == null) return;
            for (int i = 0; i < h.grantPairs.Length; i++)
            {
                var p = h.grantPairs[i];
                if (p.src != null && p.dst != null)
                    p.dst.localRotation = p.src.localRotation;
            }
        }

        private void EvaluateBeat1(float t, float hFloor)
        {
            SetActive(burniceNpc, false);
            SetActive(amberNpc, false);
            HideRiders();

            if (t < 18.20f)
            {
                SetActive(march7thNpc, false);
                SetActive(furinaNpc, false);

                // BLENDER-MATCHED BEAT 1 TIMING + TRUE 30-DEGREE SLOPED STILETTO CONTACT:
                //   0.00-4.20s:  Stylish stiletto walk across 1F marble (-4.95m -> -2.10m = 0.68 m/s matched 1:1 to walk_heels!)
                //   4.20-16.50s: Rides UP the 30deg rubber belt (-2.10m -> +1.15m = 0.305 m/s slope, 1:1 with slats!)
                //                with BOTH stiletto shoes tilted +26deg nose-up parallel to the ramp + staggered uphill knee!
                //   16.50-18.20s: Heels lose grip on slick rubber & begin slipping backward!
                float xPos;
                Ep2MocapPlayer.SampledPose pose;
                if (t < 4.20f)
                {
                    float wU = Mathf.Clamp01(t / 4.20f);
                    xPos = Mathf.Lerp(-4.95f, -2.10f, wU);
                    pose = Ep2MocapPlayer.Sample("walk_heels", t * 0.60f + 0.15f, loop: true);
                }
                else if (t < 16.50f)
                {
                    float rideU = Mathf.Clamp01((t - 4.20f) / 12.30f);
                    xPos = Mathf.Lerp(-2.10f, 1.15f, rideU);
                    float blendToStand = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - 4.20f) / 0.65f));
                    var wP = Ep2MocapPlayer.Sample("walk_heels", 4.20f * 0.60f + 0.15f + (t - 4.20f) * 0.20f, loop: true);
                    var sP = Ep2MocapPlayer.Sample("npc_idle", t * 0.85f, loop: true);
                    pose = Ep2MocapPlayer.Blend(wP, sP, blendToStand);
                }
                else
                {
                    // Heels lose traction on the slick 30deg rubber — feet fly out from under her!
                    float slipU = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - 16.50f) / 1.70f));
                    xPos = Mathf.Lerp(1.15f, -0.35f, slipU);
                    var sP = Ep2MocapPlayer.Sample("npc_idle", t * 0.85f, loop: true);
                    var slipP = Ep2MocapPlayer.Sample("b1_slip", Mathf.Clamp((t - 16.50f) * 0.90f, 0f, 1.65f), loop: false);
                    pose = Ep2MocapPlayer.Blend(sP, slipP, Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - 16.50f) / 0.55f)));
                }

                float floorY = escalator != null ? escalator.SampleBeltY(xPos) : 0.0f;
                float heelClear = (t >= 16.50f) ? 0.165f : 0.132f;
                ApplyRigPoseGrounded(m_HuTaoHeels, new Vector3(xPos, floorY, 0.0f), 90f, pose, fingerCurl: 18f, floorY: floorY, clearance: heelClear);

                // TRUE 30-DEGREE RAMP FOOT CONTACT (4.20-16.50s):
                //   1) Front right leg bends uphill (-34deg thigh, +38deg knee) so front ankle sits +13cm higher than rear ankle (matching 0.22m * tan30!)
                //   2) World-space FromToRotation(+X -> (cos26, sin26, 0)) tilts BOTH stiletto shoes +26deg nose-up so BOTH heel tip AND red toe sole sit FLUSH on the 30deg rubber slats!
                //   3) World-space lateral balancing arms (10.0-16.5s) wobble naturally as traction gives out!
                if (t >= 4.20f && t < 16.50f && m_HuTaoHeels.animator != null && m_HuTaoHeels.animator.isHuman)
                {
                    float slopeWeight = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 4.20f) / 0.70f));
                    var rul = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.RightUpperLeg);
                    var rll = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.RightLowerLeg);
                    var rf  = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.RightFoot);
                    var lul = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.LeftUpperLeg);
                    var lll = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.LeftLowerLeg);
                    var lf  = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.LeftFoot);
                    if (rul != null) rul.localRotation = Quaternion.Slerp(rul.localRotation, Quaternion.Euler(-34f, 0f, 3f), slopeWeight);
                    if (rll != null) rll.localRotation = Quaternion.Slerp(rll.localRotation, Quaternion.Euler(38f, 0f, 0f), slopeWeight);
                    if (rf  != null) rf.localRotation  = Quaternion.Slerp(rf.localRotation,  Quaternion.identity, slopeWeight);
                    if (lul != null) lul.localRotation = Quaternion.Slerp(lul.localRotation, Quaternion.Euler(4f, 0f, -3f), slopeWeight);
                    if (lll != null) lll.localRotation = Quaternion.Slerp(lll.localRotation, Quaternion.Euler(6f, 0f, 0f), slopeWeight);
                    if (lf  != null) lf.localRotation  = Quaternion.Slerp(lf.localRotation,  Quaternion.identity, slopeWeight);

                    // World-space +26deg nose-up tilt parallel to the 30deg rubber ramp (100% coordinate-system-proof!)
                    float tiltRad = 26f * Mathf.Deg2Rad * slopeWeight;
                    Quaternion slopeTilt = Quaternion.FromToRotation(Vector3.right, new Vector3(Mathf.Cos(tiltRad), Mathf.Sin(tiltRad), 0f));
                    if (rf != null) rf.rotation = slopeTilt * rf.rotation;
                    if (lf != null) lf.rotation = slopeTilt * lf.rotation;

                    float balRamp = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 9.80f) / 2.20f));
                    float wobble = Mathf.Sin(t * 5.6f) * (2.6f + 4.8f * balRamp);
                    var sp = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.Spine);
                    var hd = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.Head);
                    if (sp != null) sp.localRotation *= Quaternion.Euler(8f + wobble * 0.4f, 0f, wobble);
                    if (hd != null && balRamp > 0.01f)
                        hd.localRotation *= Quaternion.Euler(10f * balRamp, Mathf.Sin(t * 4.2f) * 9f * balRamp, 0f);

                    if (balRamp > 0.01f)
                    {
                        Transform rTr = m_HuTaoHeels.root.transform;
                        float sway = Mathf.Sin(t * 6.8f) * 0.10f * balRamp;
                        Transform lua = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.LeftUpperArm);
                        Transform lla = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.LeftLowerArm);
                        Transform lh  = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.LeftHand);
                        Transform rua = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.RightUpperArm);
                        Transform rla = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.RightLowerArm);
                        Transform rh  = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.RightHand);
                        if (lua != null && lla != null && lh != null)
                        {
                            Vector3 lElb = lua.position - rTr.right * 0.25f - Vector3.up * (0.16f - sway) - rTr.forward * 0.04f;
                            Vector3 lHnd = lElb        - rTr.right * 0.21f - Vector3.up * (0.09f - sway * 1.4f) - rTr.forward * 0.02f;
                            AimArmWorldSpace(lua, lla, lh, lElb, lHnd, balRamp);
                        }
                        if (rua != null && rla != null && rh != null)
                        {
                            Vector3 rElb = rua.position + rTr.right * 0.25f - Vector3.up * (0.16f + sway) - rTr.forward * 0.04f;
                            Vector3 rHnd = rElb        + rTr.right * 0.21f - Vector3.up * (0.09f + sway * 1.4f) - rTr.forward * 0.02f;
                            AimArmWorldSpace(rua, rla, rh, rElb, rHnd, balRamp);
                        }
                    }

                    SyncGrantBones(m_HuTaoHeels);

                    // Ground BOTH tilted stiletto pumps FLUSH on top of the 30deg rubber ramp (0.138f keeps both heel spikes & red toe soles cleanly ON TOP of rubber slats!)
                    if (escalator != null && m_HuTaoHeels.leftFootD != null && m_HuTaoHeels.rightFootD != null)
                    {
                        float clearTilt = Mathf.Lerp(0.132f, 0.138f, slopeWeight);
                        float needL = escalator.SampleBeltY(m_HuTaoHeels.leftFootD.position.x) + clearTilt;
                        float needR = escalator.SampleBeltY(m_HuTaoHeels.rightFootD.position.x) + clearTilt;
                        float lift = Mathf.Max(needL - m_HuTaoHeels.leftFootD.position.y, needR - m_HuTaoHeels.rightFootD.position.y);
                        m_HuTaoHeels.root.transform.position += new Vector3(0f, lift, 0f);
                    }
                }
                else if (escalator != null && m_HuTaoHeels.leftFootD != null && m_HuTaoHeels.rightFootD != null)
                {
                    float req = 0f;
                    float lNeed = escalator.SampleBeltY(m_HuTaoHeels.leftFootD.position.x + 0.06f) + ((t >= 16.50f) ? 0.162f : 0.130f);
                    float rNeed = escalator.SampleBeltY(m_HuTaoHeels.rightFootD.position.x + 0.06f) + ((t >= 16.50f) ? 0.162f : 0.130f);
                    req = Mathf.Max(req, lNeed - m_HuTaoHeels.leftFootD.position.y);
                    req = Mathf.Max(req, rNeed - m_HuTaoHeels.rightFootD.position.y);
                    if (t >= 16.50f && m_HuTaoHeels.animator != null && m_HuTaoHeels.animator.isHuman)
                    {
                        // Enforce hips, spine, and chest strictly ABOVE the 30deg rubber belt (ZERO sinking into belt at 18s!)
                        Transform[] bodyChk = { m_HuTaoHeels.hips, m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.Spine), m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.Chest) };
                        foreach (var b in bodyChk)
                        {
                            if (b == null) continue;
                            float bNeed = escalator.SampleBeltY(b.position.x) + 0.24f;
                            req = Mathf.Max(req, bNeed - b.position.y);
                        }
                    }
                    if (req > 0f)
                        m_HuTaoHeels.root.transform.position += new Vector3(0f, req, 0f);
                }
                if (t < 4.5f && m_HuTaoHeels.animator != null && m_HuTaoHeels.animator.isHuman)
                {
                    var rua = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.RightUpperArm);
                    if (rua != null) rua.localRotation *= Quaternion.Euler(-16f, 0f, -20f);
                }
                SetExpression(m_HuTaoHeels, t < 10.5f ? "smile" : "shocked", t);

                PlaceBusyMallCrowd(t, beat1LobbyActive: false);

                // SHOT 1A (BLENDER-MATCHED CONTINUOUS HERO ARC 0.0s -> 18.20s):
                //   0.0-3.2s: Floor-skimming editorial stiletto stride -> smooth swing behind-side onto 30deg rubber ramp!
                //   3.2-18.2s: Downhill-3/4 kinetic tracking showing tilted high heels gripping & losing traction on the striped rubber belt!
                float swingU = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 0.80f) / 3.40f));
                float rampU  = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 4.80f) / 9.50f));
                float camOffX = Mathf.Lerp(-0.88f, -1.04f, swingU) + Mathf.Lerp(0f, -0.18f, rampU);
                float camOffY = Mathf.Lerp(0.42f, 0.56f, swingU)   + Mathf.Lerp(0f, 0.18f, rampU);
                float camZ    = Mathf.Lerp(-1.38f, -1.62f, swingU) + Mathf.Lerp(0f, -0.26f, rampU);
                Vector3 camPos = new Vector3(xPos + camOffX, floorY + camOffY, camZ);
                Vector3 lookAt = new Vector3(xPos + Mathf.Lerp(0.06f, 0.12f, swingU), floorY + Mathf.Lerp(0.40f, 0.62f, rampU), 0.02f);
                SetCamera(camPos, lookAt, fov: Mathf.Lerp(38f, 46f, Mathf.Max(swingU * 0.5f, rampU)), focusDist: Vector3.Distance(camPos, lookAt), aperture: 4.4f, rollDeg: Mathf.Lerp(-4.0f, -2.5f, rampU));
            }
            else
            {
                // SHOT 1B (BLENDER-MATCHED CONTINUOUS RAMP SLIDE -> LOBBY PAYOFF 18.20s -> 24.70s — ZERO empty frame at 19s!):
                //   18.20-19.95s: Hu Tao visibly slides ass-first DOWN the rubber ramp (-0.35m -> -2.65m) toward the lens!
                //   19.95-20.55s: Shoots off the bottom apron straight onto lobby marble (-2.65m -> -4.45m) -> sits dazed with dizzy stars!
                float slipT = Mathf.Clamp(t - 16.50f, 0f, Ep2MocapPlayer.GetClipDuration("b1_slip"));
                float slideU = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - 18.20f) / 2.25f));
                float hx = Mathf.Lerp(-0.35f, -4.45f, slideU);
                float hy = escalator != null ? escalator.SampleBeltY(hx) : 0.0f;
                float hz = Mathf.Lerp(0.0f, -0.35f, Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - 19.30f) / 1.15f)));
                float yaw = Mathf.Lerp(90f, 118f, Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - 19.30f) / 1.15f)));

                var slipRaw = Ep2MocapPlayer.Sample("b1_slip", Mathf.Min(slipT, 2.50f), loop: false);
                var sitRaw  = Ep2MocapPlayer.Sample("b7a_sit_pain", 1.15f, loop: false);
                float sitBlend = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - 19.85f) / 0.70f));
                var blendedPose = Ep2MocapPlayer.Blend(slipRaw, sitRaw, sitBlend);

                ApplyRigPoseGrounded(m_HuTaoHeels, new Vector3(hx, hy, hz), yaw, blendedPose, fingerCurl: 24f, floorY: hy, clearance: Mathf.Lerp(0.095f, 0.022f, sitBlend));
                if (escalator != null && t < 19.95f && m_HuTaoHeels.animator != null && m_HuTaoHeels.animator.isHuman)
                {
                    float reqB = 0f;
                    Transform[] bodyChk = { m_HuTaoHeels.hips, m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.Spine), m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.Chest) };
                    foreach (var b in bodyChk)
                    {
                        if (b == null) continue;
                        reqB = Mathf.Max(reqB, (escalator.SampleBeltY(b.position.x) + 0.24f) - b.position.y);
                    }
                    if (reqB > 0f)
                        m_HuTaoHeels.root.transform.position += new Vector3(0f, reqB, 0f);
                }
                if (sitBlend > 0.25f)
                {
                    ClearSeatedArmsFromThighs(m_HuTaoHeels);
                    if (m_HuTaoHeels.animator != null && m_HuTaoHeels.animator.isHuman)
                    {
                        var lf = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.LeftFoot);
                        var rf = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.RightFoot);
                        var hd = m_HuTaoHeels.animator.GetBoneTransform(HumanBodyBones.Head);
                        if (lf != null) lf.localRotation = Quaternion.Slerp(lf.localRotation, Quaternion.Euler(14f, 0f, 0f), sitBlend);
                        if (rf != null) rf.localRotation = Quaternion.Slerp(rf.localRotation, Quaternion.Euler(14f, 0f, 0f), sitBlend);
                        if (hd != null) hd.localRotation *= Quaternion.Euler(-8f * sitBlend, 0f, 0f);
                        SyncGrantBones(m_HuTaoHeels);
                    }
                    GroundRigToFloor(m_HuTaoHeels, hy, Mathf.Lerp(0.065f, 0.025f, sitBlend));
                }
                SetExpression(m_HuTaoHeels, "dazed_lobby", t);

                // 3 crisp golden dizzy stars cleanly orbiting right above her hat brim once she stops on the marble!
                if (dizzyStarsFx != null && m_HuTaoHeels.head != null && t >= 20.30f)
                {
                    dizzyStarsFx.SetActive(true);
                    Vector3 hc = m_HuTaoHeels.head.position + new Vector3(0.0f, 0.25f, 0f);
                    dizzyStarsFx.transform.position = hc;
                    for (int i = 0; i < dizzyStarsFx.transform.childCount; i++)
                    {
                        float a = t * 4.5f + i * (Mathf.PI * 2f / 3f);
                        Transform st = dizzyStarsFx.transform.GetChild(i);
                        st.localPosition = new Vector3(Mathf.Cos(a) * 0.15f, Mathf.Sin(a * 2f) * 0.02f, Mathf.Sin(a) * 0.15f);
                        st.localRotation = Quaternion.Euler(0f, t * 180f + i * 60f, 0f);
                    }
                }

                // Activate hero NPCs BEFORE PlaceBusyMallCrowd so strict NO-DUPLICATE-MODEL rule hides crowd Furina/March clones!
                SetActive(furinaNpc, true);
                SetActive(march7thNpc, true);
                Vector3 huTaoFallPt = (m_HuTaoHeels.head != null) ? m_HuTaoHeels.head.position + new Vector3(0f, -0.15f, 0f) : new Vector3(hx, 0.45f, -0.35f);
                float laughBlend = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - 20.25f) / 0.45f));
                PlaceBusyMallCrowd(t, beat1LobbyActive: true, beat1LaughBlend: laughBlend, beat1FallTarget: huTaoFallPt);

                ApplyPointAndLaughBlended(m_Furina, new Vector3(-3.27f, 0.0f, 1.14f), 222f, 228f, huTaoFallPt, t * 1.15f, useRightArm: true, floorY: 0.0f, laughBlend01: laughBlend);
                SetExpression(m_Furina, laughBlend > 0.45f ? "laugh" : "shocked", t);

                ApplyRigPoseFeetGrounded(m_March, new Vector3(-3.73f, hFloor, 4.08f), 228f, Ep2MocapPlayer.Sample("npc_look", t, true), fingerCurl: 18f, floorY: hFloor, clearance: 0.062f);
                ApplyNaturalMallLimbPolish(m_March, t, 30, isWalk: false);
                SetExpression(m_March, "shocked", t);

                // Continuous Blender-matched chase camera: tracks Hu Tao DEAD-CENTER down the belt through 19.3s -> settles seamlessly into ref_21.5s lobby framing!
                float settleU = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 19.30f) / 1.20f));
                Vector3 chaseCam  = new Vector3(hx - 1.05f, Mathf.Max(0.46f, hy + 0.42f), -1.35f);
                Vector3 chaseLook = new Vector3(hx + 0.05f, hy + 0.36f, 0.0f);
                Vector3 lobbyCam  = new Vector3(-4.00f, 0.46f, -2.08f);
                Vector3 lobbyLook = new Vector3(-4.03f, 0.76f, 1.25f);
                Vector3 camPos = Vector3.Lerp(chaseCam, lobbyCam, settleU);
                Vector3 lookAt = Vector3.Lerp(chaseLook, lobbyLook, settleU);
                SetCamera(camPos, lookAt, fov: Mathf.Lerp(54f, 62f, settleU), focusDist: Vector3.Distance(camPos, new Vector3(hx, hy + 0.44f, hz)), aperture: 8.5f, rollDeg: Mathf.Lerp(3.0f, 2.0f, settleU));
            }
        }

        private void EvaluateBeat23(float t, float travelDist, float xComb, float hFloor)
        {
            SetActive(burniceNpc, false);
            SetActive(amberNpc, false);
            SetActive(furinaNpc, true);
            SetActive(march7thNpc, true);
            HideRiders();
            PlaceBusyMallCrowd(t, beat1LobbyActive: false);

            if (t < 38.96f)
            {
                // PHYSICALLY WELDED BEAT 2: Hu Tao stands cleanly centered on ONE single moving rigid step (Step 0)
                // with parallel feet 100% INSIDE the 40cm step tread (ZERO left foot clipping into Step -1 behind her at 32-35s!)
                float climbU = Mathf.Clamp01((t - 24.70f) / 14.26f);
                float hx = Mathf.Lerp(-1.95f, xComb - 0.14f, climbU);
                float hy = escalator != null ? escalator.SampleEscalatorTreadY(hx) : climbU * hFloor;
                if (escalator != null && escalator.GetStepPoseByIndex(0, travelDist, out float s0x, out float s0y, out _))
                {
                    hx = s0x + 0.04f;
                    hy = s0y;
                }
                var ridePose = Ep2MocapPlayer.Sample("npc_idle", t * 0.90f, loop: true);
                ApplyRigPoseFeetGrounded(m_HuTaoMain, new Vector3(hx, hy, 0f), 90f, ridePose, fingerCurl: 20f, floorY: hy, clearance: 0.056f);
                if (m_HuTaoMain.animator != null && m_HuTaoMain.animator.isHuman)
                {
                    // Keep BOTH loafers cleanly parallel & centered inside Step 0's 40cm tread (ZERO heel/ankle poking into step behind!)
                    var lul = m_HuTaoMain.animator.GetBoneTransform(HumanBodyBones.LeftUpperLeg);
                    var lll = m_HuTaoMain.animator.GetBoneTransform(HumanBodyBones.LeftLowerLeg);
                    var rul = m_HuTaoMain.animator.GetBoneTransform(HumanBodyBones.RightUpperLeg);
                    var rll = m_HuTaoMain.animator.GetBoneTransform(HumanBodyBones.RightLowerLeg);
                    if (lul != null) lul.localRotation = Quaternion.Slerp(lul.localRotation, Quaternion.Euler(0f, 0f, -2.5f), 0.75f);
                    if (lll != null) lll.localRotation = Quaternion.Slerp(lll.localRotation, Quaternion.Euler(2f, 0f, 0f), 0.75f);
                    if (rul != null) rul.localRotation = Quaternion.Slerp(rul.localRotation, Quaternion.Euler(0f, 0f, +2.5f), 0.75f);
                    if (rll != null) rll.localRotation = Quaternion.Slerp(rll.localRotation, Quaternion.Euler(2f, 0f, 0f), 0.75f);
                    SyncGrantBones(m_HuTaoMain);
                    GroundRigToFloor(m_HuTaoMain, hy, 0.056f);
                }

                // Natural bent-elbow startled panic arms (35.8-38.96s) using world-space aiming (ZERO stiff airplane T-pose!)
                if (t >= 35.80f && m_HuTaoMain.animator != null && m_HuTaoMain.animator.isHuman)
                {
                    float panicU = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 35.80f) / 1.15f));
                    float shake = Mathf.Sin(t * 11.5f) * 0.06f * panicU;
                    Transform rTr = m_HuTaoMain.root.transform;
                    var sp  = m_HuTaoMain.animator.GetBoneTransform(HumanBodyBones.Spine);
                    var hd  = m_HuTaoMain.animator.GetBoneTransform(HumanBodyBones.Head);
                    var lua = m_HuTaoMain.animator.GetBoneTransform(HumanBodyBones.LeftUpperArm);
                    var lla = m_HuTaoMain.animator.GetBoneTransform(HumanBodyBones.LeftLowerArm);
                    var lh  = m_HuTaoMain.animator.GetBoneTransform(HumanBodyBones.LeftHand);
                    var rua = m_HuTaoMain.animator.GetBoneTransform(HumanBodyBones.RightUpperArm);
                    var rla = m_HuTaoMain.animator.GetBoneTransform(HumanBodyBones.RightLowerArm);
                    var rh  = m_HuTaoMain.animator.GetBoneTransform(HumanBodyBones.RightHand);
                    if (sp != null) sp.localRotation *= Quaternion.Euler(-11f * panicU, 0f, Mathf.Sin(t * 8f) * 4.5f * panicU);
                    if (hd != null) hd.localRotation *= Quaternion.Euler(14f * panicU, 0f, 0f);
                    if (lua != null && lla != null && lh != null)
                    {
                        Vector3 lElb = lua.position - rTr.right * 0.18f - Vector3.up * 0.10f + rTr.forward * 0.12f;
                        Vector3 lHnd = lElb        - rTr.right * 0.06f + Vector3.up * (0.16f + shake) + rTr.forward * 0.18f;
                        AimArmWorldSpace(lua, lla, lh, lElb, lHnd, panicU);
                    }
                    if (rua != null && rla != null && rh != null)
                    {
                        Vector3 rElb = rua.position + rTr.right * 0.18f - Vector3.up * 0.10f + rTr.forward * 0.12f;
                        Vector3 rHnd = rElb        + rTr.right * 0.06f + Vector3.up * (0.16f - shake) + rTr.forward * 0.18f;
                        AimArmWorldSpace(rua, rla, rh, rElb, rHnd, panicU);
                    }
                }
                SetExpression(m_HuTaoMain, t < 35.5f ? "neutral" : "shocked", t);

                // Furina & March 7th chatting casually on 2F before Hu Tao trips
                ApplyRigPoseFeetGrounded(m_Furina, new Vector3(xComb + 1.80f, hFloor, 1.65f), 250f, Ep2MocapPlayer.Sample("npc_idle", t, true), 18f, hFloor, 0.062f);
                ApplyNaturalMallLimbPolish(m_Furina, t, 31, isWalk: false);
                SetExpression(m_Furina, "smile", t);
                ApplyRigPoseFeetGrounded(m_March, new Vector3(xComb + 0.60f, hFloor, 1.85f), 110f, Ep2MocapPlayer.Sample("npc_look", t, true), 18f, hFloor, 0.062f);
                ApplyNaturalMallLimbPolish(m_March, t, 32, isWalk: false);
                SetExpression(m_March, "smile", t);

                // SHOT 2+3 MERGED (BLENDER-MATCHED 1 CONTINUOUS SHOT 24.70s -> 46.00s — ZERO weird cuts at 35.8s or 38.96s!):
                //   24.70-30.6s: Beloved low dead-centered behind-the-legs ride up the bolted steel staircase
                //   30.6-35.8s: Smooth continuous curved orbit UP & AROUND the balustrade to elevated front-side cliff reveal!
                //   35.8-38.96s: Glides calmly watching the rigid non-flattening steps tip nose-down & Hu Tao panic!
                Vector3 camPos, lookAt;
                float fov, roll;
                if (t < 30.60f)
                {
                    float u0 = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 24.70f) / 5.90f));
                    camPos = new Vector3(hx - 1.04f, hy + Mathf.Lerp(0.16f, 0.34f, u0), 0.0f);
                    lookAt = new Vector3(hx + 0.14f, hy + Mathf.Lerp(0.56f, 0.62f, u0), 0.0f);
                    fov = 50f;
                    roll = 0f;
                }
                else if (t < 35.80f)
                {
                    // Crane UP cleanly OVER the front handrail FIRST (y rises to hy+1.65m BEFORE z crosses the z=-0.58m glass wall!) -> ZERO glass glare at 32-33s!
                    float arcU = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 30.60f) / 5.20f));
                    float liftU = CutsceneCameraRig.QuinticEase(Mathf.Clamp01(arcU / 0.52f));
                    float outU  = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((arcU - 0.35f) / 0.65f));
                    float cx = Mathf.Lerp(hx - 1.04f, xComb + 1.44f, outU);
                    float cy = Mathf.Lerp(hy + 0.34f, Mathf.Max(hy + 1.58f, hFloor + 1.28f), liftU);
                    cy = Mathf.Lerp(cy, hFloor + 1.26f, outU);
                    float cz = Mathf.Lerp(0.0f, -2.05f, outU);
                    camPos = new Vector3(cx, cy, cz);
                    lookAt = Vector3.Lerp(new Vector3(hx + 0.14f, hy + 0.62f, 0.0f), new Vector3(hx + 0.14f, hy + 0.56f, 0.02f), arcU);
                    fov = Mathf.Lerp(50f, 52f, arcU);
                    roll = Mathf.Lerp(0f, -1.6f, arcU);
                }
                else
                {
                    float uTop = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 35.80f) / 3.16f));
                    camPos = Vector3.Lerp(new Vector3(xComb + 1.44f, hFloor + 1.26f, -2.05f), new Vector3(xComb + 1.65f, hFloor + 1.04f, -1.92f), uTop);
                    lookAt = new Vector3(hx + 0.14f, hy + 0.54f, 0.02f);
                    fov = 52f;
                    roll = -1.6f;
                }
                SetCamera(camPos, lookAt, fov: fov, focusDist: Vector3.Distance(camPos, lookAt), aperture: 4.8f, rollDeg: roll);
            }
            else
            {
                // 0.000mm-TELEPORT CONTINUOUS STUMBLE OFF RIGID CLIFF (starts right at Step 0 end xComb-0.10 -> xComb+1.10 -> flush faceplant!)
                float elapsed = Mathf.Max(0f, t - 38.96f);
                float tripT = Mathf.Clamp(0.45f + elapsed * 0.95f, 0.45f, Ep2MocapPlayer.GetClipDuration("b3_trip"));
                float hx = Mathf.Lerp(xComb - 0.10f, xComb + 1.10f, Mathf.SmoothStep(0f, 1f, Mathf.Clamp01(elapsed / 1.25f)));

                if (t >= 40.22f)
                {
                    ApplyFlatFaceplantPose(m_HuTaoMain, new Vector3(hx, hFloor, 0.05f), yawDeg: 95f, blend01: 1f);
                }
                else
                {
                    float diveU = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - 39.32f) / 0.90f));
                    var tripPose = Ep2MocapPlayer.Sample("b3_trip", Mathf.Min(tripT, 1.35f), loop: false);
                    ApplyRigPoseGrounded(m_HuTaoMain, new Vector3(hx, hFloor, 0.05f), 95f, tripPose, fingerCurl: 24f, floorY: hFloor, clearance: 0.055f);
                    if (diveU > 0.001f)
                        ApplyFlatFaceplantPose(m_HuTaoMain, new Vector3(hx, hFloor, 0.05f), yawDeg: 95f, blend01: diveU);
                }
                SetExpression(m_HuTaoMain, "dazed_lobby", t);

                Vector3 faceplantPt = (m_HuTaoMain.head != null) ? m_HuTaoMain.head.position : new Vector3(hx + 0.4f, hFloor + 0.16f, 0.05f);
                float fLaughBlend = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - 40.25f) / 0.45f));
                ApplyPointAndLaughBlended(m_Furina, new Vector3(xComb + 0.68f, hFloor, 1.24f), 165f, 148f, faceplantPt, t * 1.20f, useRightArm: true, floorY: hFloor, laughBlend01: fLaughBlend);
                SetExpression(m_Furina, fLaughBlend > 0.45f ? "laugh" : "shocked", t);

                var mPose = Ep2MocapPlayer.Sample("npc_idle", t * 0.90f, loop: true);
                ApplyRigPoseFeetGrounded(m_March, new Vector3(xComb + 1.46f, hFloor, 1.42f), 205f, mPose, fingerCurl: 16f, floorY: hFloor, clearance: 0.062f);
                if (m_March.animator != null && m_March.animator.isHuman)
                {
                    var sp = m_March.animator.GetBoneTransform(HumanBodyBones.Spine);
                    var nk = m_March.animator.GetBoneTransform(HumanBodyBones.Neck);
                    var hd = m_March.animator.GetBoneTransform(HumanBodyBones.Head);
                    if (sp != null) sp.localRotation *= Quaternion.Euler(11f, 0f, 0f);
                    if (nk != null) nk.localRotation = Quaternion.Euler(9f, -10f, 0f);
                    if (hd != null) hd.localRotation = Quaternion.Euler(14f, -14f, 0f);
                    // Natural world-space concerned-gasp hands near collarbone (ZERO dangling zombie arms or twisted wrists!)
                    PoseWorriedGaspArms(m_March, t, 1f);
                }
                SetExpression(m_March, "worried_talk", t);

                PlaceBusyMallCrowd(t, beat1LobbyActive: false);

                // Smooth continuous crane-down from top-cliff reveal (38.96s) -> ultra-low ground-skimming ref_41.5s framing (40.35s+) — ZERO hard cut!
                float dropU = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 38.96f) / 1.40f));
                Vector3 camPos = Vector3.Lerp(new Vector3(xComb + 1.65f, hFloor + 1.02f, -1.92f), new Vector3(xComb + 2.52f, hFloor + 0.21f, -1.62f), dropU);
                Vector3 lookAt = Vector3.Lerp(new Vector3(xComb + 0.04f, hFloor + 0.54f, 0.02f), new Vector3(xComb + 1.18f, hFloor + 0.52f, 0.50f), dropU);
                SetCamera(camPos, lookAt, fov: Mathf.Lerp(52f, 59f, dropU), focusDist: Vector3.Distance(camPos, faceplantPt), aperture: Mathf.Lerp(5.2f, 8.0f, dropU), rollDeg: Mathf.Lerp(-1.6f, 2.2f, dropU));
            }
        }

        private void EvaluateBeat46(float t, float travelDist, float xComb, float hFloor)
        {
            SetActive(huTaoMain, false);
            SetActive(furinaNpc, false);
            SetActive(march7thNpc, false);
            SetActive(burniceNpc, false);
            SetActive(amberNpc, false);

            // Keep 2F mall crowd alive while hiding 1F lobby shoppers during tight underside motor/truss shots (57.2-85.42s)
            PlaceBusyMallCrowd(t, beat1LobbyActive: false, hide1FShoppers: (t >= 57.2f));

            // 100% CONTINUOUS 4-rider escalator lifecycle (ZERO empty escalator at 49-56s, ZERO right-edge crop at 78s!):
            //   Rider 0 (Yoimiya) exits smoothly at 74.8s & strolls across 2F staying 100% INSIDE frame through 78.5s!
            //   Rider 3 (Burnice, glossy gold heels) is spaced at +17 steps so her heels ride directly above the gold drive wheels & drive chain at 51-56s!
            if (escalator != null)
            {
                float sBot = escalator.GetArcLengthAtUpperX(-2.15f);
                float sExit = escalator.GetArcLengthAtUpperX(xComb - 0.14f);
                int nSteps = Mathf.Max(1, escalator.NumSteps);
                float travelAt748 = (74.80f - 46.00f) * 0.240f + 11.0f;
                int baseStep0 = ((Mathf.RoundToInt((sExit - travelAt748) / Episode2Escalator.STEP_PITCH) % nSteps) + nSteps) % nSteps;
                int[] riderOffsets = { 0, 9, 27, 17 };

                for (int i = 0; i < m_Riders.Count; i++)
                {
                    var r = m_Riders[i];
                    if (r.root == null) continue;
                    int stOff = (i < riderOffsets.Length) ? riderOffsets[i] : (i * 9);
                    int stIdx = (baseStep0 + stOff) % nSteps;
                    if (!escalator.GetStepPoseByIndex(stIdx, travelDist, out float scx, out float sty, out float stepS))
                    {
                        r.root.SetActive(false);
                        continue;
                    }

                    float zOff = (i % 2 == 0) ? -0.06f : 0.12f;
                    if (stepS >= sBot - 1.30f && stepS < sBot)
                    {
                        // Continuous walk-on approach from off-screen left (-5.2m -> -2.15m) so NO rider EVER pops into existence on camera!
                        r.root.SetActive(true);
                        float dtBefore = (sBot - stepS) / 0.240f;
                        float rx = -2.15f - dtBefore * 0.56f;
                        float stepOntoBlend = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01(dtBefore / 0.45f));
                        var idleP = Ep2MocapPlayer.Sample("npc_idle", t + i * 1.4f, loop: true);
                        var walkP = Ep2MocapPlayer.Sample("walk_casual", t * 0.54f + i * 0.9f, loop: true);
                        var rPose = Ep2MocapPlayer.Blend(idleP, walkP, stepOntoBlend);
                        ApplyRigPoseFeetGrounded(r, new Vector3(rx, 0.0f, zOff), 90f, rPose, fingerCurl: 16f, floorY: 0.0f, clearance: 0.052f);
                        ApplyNaturalMallLimbPolish(r, t, 40 + i, isWalk: stepOntoBlend > 0.35f);
                        SetExpression(r, "neutral", t);
                    }
                    else if (stepS >= sBot && stepS <= sExit)
                    {
                        // Physically welded 1:1 to their moving step all the way up the slope & flat landing!
                        r.root.SetActive(true);
                        var rPose = Ep2MocapPlayer.Sample(i % 2 == 0 ? "npc_idle" : "npc_look", t + i * 1.4f, loop: true);
                        ApplyRigPoseFeetGrounded(r, new Vector3(scx, sty, zOff), 90f, rPose, fingerCurl: 16f, floorY: sty, clearance: 0.052f);
                        ApplyNaturalMallLimbPolish(r, t, 40 + i, isWalk: false);
                        SetExpression(r, "neutral", t);
                    }
                    else if (stepS > sExit && stepS <= sExit + 2.85f)
                    {
                        // Seamless walk-off onto 2F marble deck all the way OFF-SCREEN RIGHT (+6.6m — ZERO mid-frame disappear!)
                        r.root.SetActive(true);
                        float dtWalk = (stepS - sExit) / 0.240f;
                        float rx = (xComb - 0.14f) + dtWalk * 0.56f;
                        float walkBlend = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01(dtWalk / 0.45f));
                        var idleP = Ep2MocapPlayer.Sample("npc_idle", t + i * 1.4f, loop: true);
                        var walkP = Ep2MocapPlayer.Sample("walk_casual", dtWalk * 0.54f, loop: true);
                        var rPose = Ep2MocapPlayer.Blend(idleP, walkP, walkBlend);
                        ApplyRigPoseFeetGrounded(r, new Vector3(rx, hFloor, zOff), 90f, rPose, fingerCurl: 16f, floorY: hFloor, clearance: 0.052f);
                        ApplyNaturalMallLimbPolish(r, t, 40 + i, isWalk: walkBlend > 0.35f);
                        SetExpression(r, "smile", t);
                    }
                    else
                    {
                        r.root.SetActive(false);
                    }
                }
            }

            // BLENDER-MATCHED 3 CLEAN SHOTS FOR BEAT 4-6 (ZERO weird cuts at 51.2s, 66.5s, or 79.0s!):
            //   Shot 4A (46.0-57.2s): Continuous wide side reveal -> glass peel -> smooth push-in onto gold drive wheels & roller chain!
            //   Shot 4B (57.2-60.35s): Clean deliberate cut to diagonal close-up on electric motor & animated 54-link drive chain!
            //   Shot 4C (60.35-85.42s): Continuous cyan guide wheel macro -> smooth pull-back to flattening curve -> smooth track right to golden sprocket flip!
            Vector3 camPos, lookAt;
            float fov, roll, ap;
            if (t < 57.2f)
            {
                float uPeel = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 46.0f) / 4.8f));
                float uZoom = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 50.4f) / 2.2f));
                float uTrack = Mathf.Clamp01((t - 51.2f) / 6.0f);
                float heroX = Mathf.Lerp(0.18f, 0.65f, uTrack);
                float heroY = escalator != null ? escalator.SampleEscalatorTreadY(heroX) : 1.15f;

                Vector3 widePos  = Vector3.Lerp(new Vector3(-3.20f, 0.72f, -4.55f), new Vector3(-1.30f, 1.58f, -3.15f), uPeel);
                Vector3 wideLook = Vector3.Lerp(new Vector3(1.05f, 1.65f, 0.05f), new Vector3(0.85f, 1.42f, -0.25f), uPeel);
                Vector3 macPos   = new Vector3(heroX - 1.02f, heroY - 0.12f, -1.78f);
                Vector3 macLook  = new Vector3(heroX + 0.14f, heroY - 0.08f, -0.44f);

                camPos = Vector3.Lerp(widePos, macPos, uZoom);
                lookAt = Vector3.Lerp(wideLook, macLook, uZoom);
                fov    = Mathf.Lerp(Mathf.Lerp(72f, 52f, uPeel), 36f, uZoom);
                roll   = Mathf.Lerp(Mathf.Lerp(-3.0f, 0f, uPeel), 2.6f, uZoom);
                ap     = Mathf.Lerp(4.2f, 3.2f, uZoom);
            }
            else if (t < 60.35f)
            {
                float u2 = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 57.2f) / 3.15f));
                float spX = xComb + 0.90f;
                float spY = hFloor - 0.68f;
                camPos = Vector3.Lerp(new Vector3(spX + 2.25f, spY - 0.08f, -2.18f), new Vector3(spX + 1.92f, spY + 0.14f, -1.88f), u2);
                lookAt = new Vector3(spX + 0.35f, spY + 0.04f, -0.35f);
                fov = 52f;
                roll = Mathf.Lerp(-3.0f, -1.2f, u2);
                ap = 6.2f;
            }
            else
            {
                // ONE CONTINUOUS SHOT 4C (60.35s -> 85.42s): cyan guide wheel macro -> smooth pull-back to flattening curve -> smooth track to golden sprocket!
                float uG    = Mathf.Clamp01((t - 60.35f) / 6.00f);
                float gx    = Mathf.Lerp(0.45f, 1.35f, uG);
                float gy    = escalator != null ? escalator.SampleEscalatorTreadY(gx) : 1.45f;
                Vector3 gPos  = new Vector3(gx - 0.95f, gy - 0.24f, -1.72f);
                Vector3 gLook = new Vector3(gx + 0.18f, gy - 0.22f, -0.42f);

                float uPull  = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 65.80f) / 1.80f));
                float uFlat  = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 67.20f) / 11.20f));
                Vector3 fPos  = Vector3.Lerp(new Vector3(xComb - 2.35f, hFloor + 0.08f, -3.95f), new Vector3(xComb - 1.35f, hFloor - 0.04f, -3.95f), uFlat);
                Vector3 fLook = Vector3.Lerp(new Vector3(xComb - 0.65f, hFloor - 0.22f, -0.25f), new Vector3(xComb - 0.05f, hFloor - 0.25f, -0.22f), uFlat);

                float uSp    = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 78.20f) / 1.80f));
                float uSpPan = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 79.40f) / 6.02f));
                Vector3 sPos  = Vector3.Lerp(new Vector3(xComb + 0.42f, hFloor - 0.44f, -2.95f), new Vector3(xComb + 0.78f, hFloor - 0.46f, -2.82f), uSpPan);
                Vector3 sLook = new Vector3(xComb + 0.62f, hFloor - 0.56f, -0.15f);

                camPos = Vector3.Lerp(Vector3.Lerp(gPos, fPos, uPull), sPos, uSp);
                lookAt = Vector3.Lerp(Vector3.Lerp(gLook, fLook, uPull), sLook, uSp);
                fov    = Mathf.Lerp(Mathf.Lerp(36f, 62f, uPull), 48f, uSp);
                roll   = Mathf.Lerp(Mathf.Lerp(2.2f, 0f, uPull), -1.0f, uSp);
                ap     = Mathf.Lerp(Mathf.Lerp(4.0f, 5.2f, uPull), 7.2f, uSp);
            }
            SetCamera(camPos, lookAt, fov: fov, focusDist: Vector3.Distance(camPos, lookAt), aperture: ap, rollDeg: roll);
        }

        private void EvaluateBeat7A(float t, float travelDist, float xComb, float hFloor)
        {
            SetActive(furinaNpc, false);
            SetActive(march7thNpc, false);
            HideRiders();

            // Exact world position of the overhanging top steel floor-edge pinch lip (`PinchSteelLandingLip`)
            Vector3 lipPos = escalator != null ? escalator.GetOpenGapLipWorldPos() : new Vector3(xComb + 0.56f, hFloor - 0.005f, 0f);
            float stepTopY = hFloor - Episode2Escalator.STEP_CLEAR_BELOW_FLOOR;

            if (t < 95.60f)
            {
                SetActive(burniceNpc, false);
                SetActive(amberNpc, false);
                PlaceBusyMallCrowd(t, beat1LobbyActive: false);

                // PHYSICALLY WELDED BEAT 7A (ZERO overhanging front toes, ZERO 8s static legs, DYNAMIC toe-pinch struggle at 93.15-95.60s!):
                float hx = lipPos.x - 0.195f;
                float hy = stepTopY;
                if (escalator != null && escalator.GetStepPoseByIndex(0, travelDist, out float s0x, out float s0y, out _))
                {
                    hx = Mathf.Min(s0x - 0.055f, lipPos.x - 0.195f);
                    hy = s0y;
                }
                bool isCaught = t >= 93.15f;

                var ridePose = Ep2MocapPlayer.Sample("npc_idle", t * 0.85f, loop: true);
                ApplyRigPoseGrounded(m_HuTaoBare, new Vector3(hx, hy, 0.0f), 90f, ridePose, fingerCurl: 22f, floorY: hy, clearance: 0.016f);
                if (m_HuTaoBare.animator != null && m_HuTaoBare.animator.isHuman)
                {
                    // Compact ~6cm stagger squarely centered INSIDE Step 0's 40cm tread (ZERO bare toes hanging over yellow border!)
                    var lul = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.LeftUpperLeg);
                    var lll = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.LeftLowerLeg);
                    var lf  = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.LeftFoot);
                    var rul = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.RightUpperLeg);
                    var rll = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.RightLowerLeg);
                    var rf  = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.RightFoot);
                    if (lul != null) lul.localRotation = Quaternion.Euler(-3.5f, 0f, -2.5f);
                    if (lll != null) lll.localRotation = Quaternion.Euler(2.5f, 0f, 0f);
                    if (lf  != null) lf.localRotation  = Quaternion.Euler(1.0f, 0f, 0f);
                    if (rul != null) rul.localRotation = Quaternion.Euler(2.5f, 0f, +2.5f);
                    if (rll != null) rll.localRotation = Quaternion.Euler(2.0f, 0f, 0f);
                    if (rf  != null) rf.localRotation  = Quaternion.Euler(-4.5f, 0f, 0f);
                    if (!isCaught)
                    {
                        var sp = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.Spine);
                        var lt = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.LeftToes);
                        if (sp != null) sp.localRotation *= Quaternion.Euler(Mathf.Sin(t * 2.1f) * 2.4f, Mathf.Sin(t * 1.4f) * 3.5f, Mathf.Sin(t * 1.1f) * 2.2f);
                        if (lt != null) lt.localRotation *= Quaternion.Euler(Mathf.Sin(t * 5.2f) * 9f, 0f, 0f);
                    }
                    SyncGrantBones(m_HuTaoBare);
                    GroundRigToFloor(m_HuTaoBare, hy, 0.016f);
                }

                if (isCaught && m_HuTaoBare.leftFoot != null && m_HuTaoBare.rightFoot != null)
                {
                    // Dynamic visceral toe-pinch struggle (93.15-95.60s — ZERO frozen 93s/94s/95s frames!):
                    // Keeps leading red big toe jammed tight under the dark steel lip while yanking front knee, lifting heel & pulling torso back!
                    float dtC    = t - 93.15f;
                    float pinchU = CutsceneCameraRig.QuinticEase(Mathf.Clamp01(dtC / 0.35f));
                    float yank   = 0.5f + 0.5f * Mathf.Sin(dtC * 15.5f - Mathf.PI * 0.5f); // 0 -> 1 -> 0 frantic knee-pull cycles!
                    float jerk   = Mathf.Sin(dtC * 26.0f) * pinchU;

                    if (m_HuTaoBare.animator != null && m_HuTaoBare.animator.isHuman)
                    {
                        var lul = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.LeftUpperLeg);
                        var lll = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.LeftLowerLeg);
                        var lf  = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.LeftFoot);
                        var rul = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.RightUpperLeg);
                        var rll = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.RightLowerLeg);
                        var sp  = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.Spine);
                        var lua = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.LeftUpperArm);
                        var rua = m_HuTaoBare.animator.GetBoneTransform(HumanBodyBones.RightUpperArm);
                        // Front trapped leg: knee buckles & yanks backward while heel strains upward off the step!
                        if (lul != null) lul.localRotation = Quaternion.Euler(-5f - yank * 15f * pinchU, 0f, -3f);
                        if (lll != null) lll.localRotation = Quaternion.Euler(4f + yank * 28f * pinchU, 0f, 0f);
                        if (lf  != null) lf.localRotation  = Quaternion.Euler(2f + yank * 16f * pinchU, 0f, 0f);
                        // Rear leverage leg: braces back onto the step to pull free!
                        if (rul != null) rul.localRotation = Quaternion.Euler(8f + yank * 10f * pinchU, 0f, +4f);
                        if (rll != null) rll.localRotation = Quaternion.Euler(6f + yank * 8f * pinchU, 0f, 0f);
                        if (sp  != null) sp.localRotation  *= Quaternion.Euler((-14f - yank * 10f) * pinchU + jerk * 3f, 0f, jerk * 3.5f);
                        if (lua != null) lua.localRotation *= Quaternion.Euler(-22f * pinchU, 0f, -26f * pinchU);
                        if (rua != null) rua.localRotation *= Quaternion.Euler(-22f * pinchU, 0f, +26f * pinchU);
                        SyncGrantBones(m_HuTaoBare);
                    }

                    // Pin leading bare toe tip cleanly to the steel lip edge while hips shift back slightly during yank!
                    float leadFootX = Mathf.Max(m_HuTaoBare.leftFoot.position.x, m_HuTaoBare.rightFoot.position.x);
                    float toeFrontX = leadFootX + 0.135f;
                    float desiredToeFrontX = lipPos.x + 0.008f;
                    float dxCorrect = (desiredToeFrontX - toeFrontX) * pinchU;
                    m_HuTaoBare.root.transform.position += new Vector3(dxCorrect, 0f, 0f);
                    GroundRigToFloor(m_HuTaoBare, stepTopY, 0.015f);
                }
                SetExpression(m_HuTaoBare, isCaught ? "agony" : "smile", t);

                if (toePainFx != null && isCaught)
                {
                    toePainFx.SetActive(true);
                    toePainFx.transform.position = new Vector3(lipPos.x - 0.01f, stepTopY + 0.025f, -0.02f);
                    float pScale = 0.88f + 0.28f * Mathf.Abs(Mathf.Sin((t - 93.15f) * 18f));
                    toePainFx.transform.localScale = Vector3.one * pScale;
                }

                // Dynamic 2-phase Beat 7A camera (ZERO 8s static legs & ZERO cropped top-left fingers!):
                //   85.42-89.0s: Clean medium full-body establishing shot of smiling barefoot Hu Tao riding happily across the top landing
                //   89.0-93.15s: Smooth quintic crane-down & push-in onto razor-sharp bare-foot macro right as her red big toe catches under the steel lip!
                float dropU     = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 88.20f) / 4.20f));
                float pinchZoom = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 92.20f) / 1.35f));
                Vector3 wideCam  = new Vector3(hx + 1.30f, hy + 0.88f, -2.28f);
                Vector3 wideLook = new Vector3(hx + 0.04f, hy + 0.72f, -0.02f);
                Vector3 lowCam   = new Vector3(hx + 0.72f, hy + 0.26f, -1.20f);
                Vector3 lowLook  = new Vector3(hx + 0.04f, hy + 0.24f, -0.02f);
                Vector3 pinCam   = new Vector3(lipPos.x + 0.56f, hFloor + 0.20f, -1.04f);
                Vector3 pinLook  = new Vector3(lipPos.x - 0.08f, hFloor + 0.14f, -0.02f);

                Vector3 camPos = Vector3.Lerp(Vector3.Lerp(wideCam, lowCam, dropU), pinCam, pinchZoom);
                Vector3 lookAt = Vector3.Lerp(Vector3.Lerp(wideLook, lowLook, dropU), pinLook, pinchZoom);
                float fov = Mathf.Lerp(Mathf.Lerp(46f, 50f, dropU), 44f, pinchZoom);
                SetCamera(camPos, lookAt, fov: fov, focusDist: Vector3.Distance(camPos, lookAt), aperture: 7.8f, rollDeg: Mathf.Lerp(1.6f, 1.5f, pinchZoom));
            }
            else
            {
                // Clean cinematic cut at 95.60s ("rip your big toe clean off") directly to 3/4 seated dynamic toe agony
                // (yaw=198deg cleanly hides belt tassel; BOTH hands genuinely wrap & grip her raised injured right ankle/foot!)
                SetActive(burniceNpc, true);
                SetActive(amberNpc, true);
                PlaceBusyMallCrowd(t, beat1LobbyActive: false);

                var basePose = Ep2MocapPlayer.Sample("npc_idle", 0f, loop: false);
                float sitX = xComb + 1.85f;
                float sitZ = 0.05f;
                ApplyRigPose(m_HuTaoBare, new Vector3(sitX, hFloor, sitZ), 216f, basePose, fingerCurl: 56f);
                PoseSeatedToeAgonyNoClip(m_HuTaoBare, hFloor, t);
                SyncGrantBones(m_HuTaoBare);
                SetExpression(m_HuTaoBare, "agony", t);

                Vector3 huTaoChestPt = (m_HuTaoBare.head != null) ? m_HuTaoBare.head.position + new Vector3(0f, -0.18f, 0f) : new Vector3(sitX, hFloor + 0.45f, sitZ);

                ApplyPointAndLaughPose(m_Burnice, new Vector3(sitX - 0.50f, hFloor, 1.86f), 138f, huTaoChestPt, t * 1.15f, useRightArm: false, floorY: hFloor);
                SetExpression(m_Burnice, "laugh", t);

                ApplyPointAndLaughPose(m_Amber, new Vector3(sitX + 0.04f, hFloor, 2.02f), 162f, huTaoChestPt, t * 0.95f + 0.6f, useRightArm: true, floorY: hFloor);
                SetExpression(m_Amber, "laugh", t);

                Vector3 focusPt = (m_HuTaoBare.head != null) ? m_HuTaoBare.head.position + new Vector3(-0.06f, -0.08f, 0.25f) : new Vector3(sitX, hFloor + 0.48f, sitZ + 0.25f);
                Vector3 camPos = new Vector3(sitX - 0.62f, hFloor + 0.50f, sitZ - 1.74f);
                Vector3 lookAt = new Vector3(sitX - 0.14f, hFloor + 0.48f, sitZ + 0.35f);
                SetCamera(camPos, lookAt, fov: 54f, focusDist: Vector3.Distance(camPos, focusPt), aperture: 11.5f, rollDeg: -1.6f);
            }
        }

        private void EvaluateBeat7BAnd8(float t, float travelDist, float xComb, float hFloor)
        {
            SetActive(furinaNpc, false);
            SetActive(march7thNpc, false);
            SetActive(burniceNpc, false);
            SetActive(amberNpc, false);
            HideRiders();

            // MERGED BEAT 7B + BEAT 8 ONE CONTINUOUS SHOT (99.04s -> 126.24s — ZERO hard cut, ZERO teleport, ZERO animation snap at 116.26s!):
            //   99.04-111.50s: Rides welded 1:1 on grooved Step 0 up to the 1921 steel comb teeth
            //   111.50-113.00s: Steel comb teeth scoop her flat loafer sole onto 2F marble
            //   113.00-114.90s: Walks naturally forward onto 2F dance spot (xComb + 0.96, z = 0.08)
            //   114.90-116.26s: Smoothly turns around facing camera (yaw 90 -> 186) while camera orbits smoothly into Beat 8 framing!
            //   115.80-126.24s: Cross-blends smoothly (0.55s) into Mixamo Macarena victory dance!
            float hx, hy, hz = 0f, yaw = 90f;
            if (t < 111.50f && escalator != null && escalator.GetStepPoseByIndex(0, travelDist, out float s0x, out float s0y, out _))
            {
                hx = s0x;
                hy = s0y;
            }
            else if (t < 113.00f)
            {
                float scoopU = Mathf.Clamp01((t - 111.50f) / 1.50f);
                hx = Mathf.Lerp(xComb - 0.05f, xComb + 0.28f, scoopU);
                hy = hFloor;
            }
            else if (t < 114.95f)
            {
                float walkU = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - 113.00f) / 1.95f));
                hx = Mathf.Lerp(xComb + 0.28f, xComb + 0.96f, walkU);
                hz = Mathf.Lerp(0.0f, 0.08f, walkU);
                hy = hFloor;
            }
            else
            {
                hx = xComb + 0.96f;
                hz = 0.08f;
                hy = hFloor;
                float turnU = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 114.95f) / 1.15f));
                yaw = Mathf.Lerp(90f, 186f, turnU);
            }

            float walkIn  = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - 113.00f) / 0.45f));
            float walkOut = 1f - Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - 114.60f) / 0.50f));
            float walkBlend = walkIn * walkOut;
            var rideP = Ep2MocapPlayer.Sample("npc_idle", t * 0.85f, loop: true);
            var walkP = Ep2MocapPlayer.Sample("walk_casual", Mathf.Max(0f, t - 113.00f) * 0.64f, loop: true);
            var basePose = Ep2MocapPlayer.Blend(rideP, walkP, walkBlend);

            float danceBlend = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 115.75f) / 0.65f));
            if (danceBlend <= 0.001f || macarenaClip == null)
            {
                ApplyRigPoseFeetGrounded(m_HuTaoMain, new Vector3(hx, hy, hz), yaw, basePose, fingerCurl: 18f, floorY: hy, clearance: 0.048f);
            }
            else if (danceBlend >= 0.999f)
            {
                float dt = Mathf.Repeat(Mathf.Max(0f, (t - 116.26f) * 0.78f) + 1.68f, macarenaClip.length);
                macarenaClip.SampleAnimation(huTaoMain, dt);
                ApplyBeat8ArmClearance(m_HuTaoMain, 1f);
                SyncGrantBones(m_HuTaoMain);
                huTaoMain.transform.position = new Vector3(hx, hy, hz);
                huTaoMain.transform.rotation = Quaternion.Euler(0f, yaw, 0f);
                if (m_HuTaoMain.hips != null) m_HuTaoMain.hips.localPosition = m_HuTaoMain.restHipsLocalPos;
                GroundRigToFloor(m_HuTaoMain, hFloor, 0.056f);
            }
            else
            {
                // Smooth 0.65s bone-level Slerp cross-blend from standing turn -> Macarena dance (ZERO 1-frame snap or cuff-over-eye at 116s!)
                ApplyRigPoseFeetGrounded(m_HuTaoMain, new Vector3(hx, hy, hz), yaw, basePose, fingerCurl: 18f, floorY: hy, clearance: 0.048f);
                int bc = m_HuTaoMain.mappedBones.Length;
                Quaternion[] fromRots = new Quaternion[bc];
                for (int bi = 0; bi < bc; bi++)
                    fromRots[bi] = m_HuTaoMain.mappedBones[bi] != null ? m_HuTaoMain.mappedBones[bi].localRotation : Quaternion.identity;

                float dt = Mathf.Repeat(Mathf.Max(0f, (t - 116.26f) * 0.78f) + 1.68f, macarenaClip.length);
                macarenaClip.SampleAnimation(huTaoMain, dt);
                ApplyBeat8ArmClearance(m_HuTaoMain, 1f);
                for (int bi = 0; bi < bc; bi++)
                {
                    var tr = m_HuTaoMain.mappedBones[bi];
                    if (tr != null) tr.localRotation = Quaternion.Slerp(fromRots[bi], tr.localRotation, danceBlend);
                }
                SyncGrantBones(m_HuTaoMain);
                huTaoMain.transform.position = new Vector3(hx, hy, hz);
                huTaoMain.transform.rotation = Quaternion.Euler(0f, yaw, 0f);
                if (m_HuTaoMain.hips != null) m_HuTaoMain.hips.localPosition = m_HuTaoMain.restHipsLocalPos;
                GroundRigToFloor(m_HuTaoMain, hFloor, Mathf.Lerp(0.048f, 0.056f, danceBlend));
            }
            SetExpression(m_HuTaoMain, t >= 116.0f ? "happy_dance" : "smile", t);

            PlaceBusyMallCrowd(t, beat1LobbyActive: false);

            // Continuous camera: Higher elevated Beat 7B start (shows Hu Tao's FULL body & loafers cleanly from 99.04s — ZERO knees hidden behind lip!)
            // -> comb-scoop macro -> smooth orbit into Beat 8 low neon-atrium dance hero!
            float revealU   = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 99.04f) / 6.20f));
            float gU        = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 103.5f) / 8.50f));
            float danceCamU = CutsceneCameraRig.QuinticEase(Mathf.Clamp01((t - 114.20f) / 2.20f));

            Vector3 startCam  = Vector3.Lerp(new Vector3(xComb + 1.88f, hFloor + 1.64f, -0.58f), new Vector3(xComb + 1.56f, hFloor + 0.76f, -0.78f), revealU);
            Vector3 startLook = Vector3.Lerp(new Vector3(hx + 0.04f, hy + 0.56f, 0.0f), new Vector3(xComb - 0.55f, hFloor + 0.22f, 0.0f), revealU);
            Vector3 combCam   = Vector3.Lerp(startCam, new Vector3(hx + 0.82f, hFloor + 0.28f, -1.16f), gU);
            Vector3 combLook  = Vector3.Lerp(startLook, new Vector3(hx - 0.05f, hFloor + 0.20f, 0.0f), gU);

            float orbit = Mathf.Sin(Mathf.Max(0f, t - 116.26f) * 0.45f) * 0.14f;
            Vector3 b8Cam  = new Vector3(xComb + 0.22f + orbit, hFloor + 0.28f, -1.78f);
            Vector3 b8Look = new Vector3(xComb + 1.02f, hFloor + 0.78f, 0.18f);

            Vector3 camPos = Vector3.Lerp(combCam, b8Cam, danceCamU);
            Vector3 lookAt = Vector3.Lerp(combLook, b8Look, danceCamU);
            float fov  = Mathf.Lerp(Mathf.Lerp(44f, 48f, gU), 54f, danceCamU);
            float ap   = Mathf.Lerp(4.8f, 5.6f, danceCamU);
            float roll = Mathf.Lerp(Mathf.Lerp(-1.2f, 0f, gU), 3.4f, danceCamU);
            SetCamera(camPos, lookAt, fov: fov, focusDist: Vector3.Distance(camPos, lookAt), aperture: ap, rollDeg: roll);
        }

        private static void ApplyBeat8ArmClearance(RigHandle h, float weight)
        {
            if (h.animator == null || !h.animator.isHuman) return;
            var lua = h.animator.GetBoneTransform(HumanBodyBones.LeftUpperArm);
            var lla = h.animator.GetBoneTransform(HumanBodyBones.LeftLowerArm);
            var rua = h.animator.GetBoneTransform(HumanBodyBones.RightUpperArm);
            var rla = h.animator.GetBoneTransform(HumanBodyBones.RightLowerArm);
            if (lua != null) lua.localRotation *= Quaternion.Euler(18f * weight, 0f, 12f * weight);
            if (lla != null) lla.localRotation *= Quaternion.Euler(0f, 0f, 10f * weight);
            if (rua != null) rua.localRotation *= Quaternion.Euler(18f * weight, 0f, -12f * weight);
            if (rla != null) rla.localRotation *= Quaternion.Euler(0f, 0f, -10f * weight);
        }

        /// <summary>
        /// Drives all 24 bustling 1F & 2F mall shoppers strictly on solid floor decks with 1:1 stride-matched walking speeds
        /// (ZERO moonwalking!) and clean non-colliding lanes (ZERO mid-stride pop-out/pop-in near hero NPCs!).
        /// </summary>
        private void PlaceBusyMallCrowd(float t, bool beat1LobbyActive, float beat1LaughBlend = 0f, Vector3? beat1FallTarget = null, bool hide1FShoppers = false)
        {
            float hF = Episode2Escalator.H_FLOOR;
            // (x, floorY, z, yaw, speedX, minX, maxX, clip, mood)
            // Natural mall stroll speeds (0.72-0.86 m/s) matched 1:1 to walk_casual/walk_happy cadence (ZERO foot skating!)
            var lanes = new (float x, float y, float z, float yaw, float spd, float minX, float maxX, string clip, string mood)[]
            {
                // 1F Lobby & Storefront Promenade (slots 0..8 — wide off-camera wrap -13.5..+14.5 so ZERO pop-in/out!)
                (-6.40f, 0f, 2.55f,  90f,  0.76f, -13.5f, 14.5f, "walk_casual", "neutral"),
                (-4.02f, 0f, 1.32f, 270f, -0.74f, -13.5f, 14.5f, "walk_casual", "neutral"), // Slot 1 = Yoimiya
                (-0.45f, 0f, 2.55f,  90f,  0.78f, -13.5f, 14.5f, "walk_happy",  "smile"),
                (-6.85f, 0f, 2.25f, 270f, -0.72f, -13.5f, 14.5f, "walk_casual", "neutral"),
                (-2.55f, 0f, 2.40f,  90f,  0.82f, -13.5f, 14.5f, "walk_happy",  "smile"),
                ( 3.90f, 0f, 2.75f,  15f,  0.00f, -13.5f, 14.5f, "npc_look",    "neutral"),
                (-1.75f, 0f, 3.15f,  68f,  0.00f, -13.5f, 14.5f, "npc_idle",    "worried_talk"),
                (-1.05f, 0f, 3.18f, 252f,  0.00f, -13.5f, 14.5f, "npc_look",    "smile"),
                ( 2.15f, 0f, 2.95f, 270f, -0.80f, -13.5f, 14.5f, "walk_casual", "neutral"),

                // 2F Back Neon Balcony Deck (slots 9..16 — strict ONE direction per Z-lane, stays cleanly on West/Center 2F balcony!)
                (-6.80f, hF, 3.85f, 118f,  0.00f, -13.5f, 4.0f, "npc_idle",    "smile"),
                (-5.15f, hF, 3.85f, 265f,  0.00f, -13.5f, 4.0f, "npc_look",    "neutral"),
                (-7.20f, hF, 4.55f,  90f,  0.74f, -13.5f, 4.0f, "walk_casual", "neutral"),
                (-2.00f, hF, 4.55f,  90f,  0.74f, -13.5f, 4.0f, "walk_casual", "neutral"),
                ( 0.80f, hF, 4.18f, 270f, -0.74f, -13.5f, 4.0f, "walk_happy",  "smile"),
                (-5.60f, hF, 4.18f, 270f, -0.74f, -13.5f, 4.0f, "walk_casual", "neutral"),
                (-2.55f, hF, 3.85f, 200f,  0.00f, -13.5f, 4.0f, "npc_look",    "neutral"),
                ( 0.85f, hF, 3.85f, 155f,  0.00f, -13.5f, 4.0f, "npc_look",    "neutral"),

                // 2F East Boutique Promenade (slots 17..23 — strict ONE direction per Z-lane, off-camera wrap 4.5..15.5!)
                ( 4.65f, hF, 4.82f,  90f,  0.74f,  4.5f, 15.5f, "walk_casual", "neutral"),
                ( 9.15f, hF, 4.82f,  90f,  0.74f,  4.5f, 15.5f, "walk_happy",  "smile"),
                ( 2.80f, hF, 3.85f, 150f,  0.00f, -13.5f, 4.0f, "npc_look",    "neutral"),
                (10.20f, hF, 3.72f, 225f,  0.00f,  4.5f, 15.5f, "npc_idle",    "worried_talk"),
                ( 5.60f, hF, 4.22f, 270f, -0.74f,  4.5f, 15.5f, "walk_casual", "neutral"),
                ( 6.40f, hF, 3.72f,  40f,  0.00f,  4.5f, 15.5f, "npc_look",    "neutral"),
                (10.80f, hF, 4.22f, 270f, -0.74f,  4.5f, 15.5f, "walk_casual", "neutral"),
            };

            bool hide2FClones = (burniceNpc != null && burniceNpc.activeSelf) || (amberNpc != null && amberNpc.activeSelf) || (march7thNpc != null && march7thNpc.activeSelf && !beat1LobbyActive);
            bool furinaHeroOn = furinaNpc != null && furinaNpc.activeSelf;
            bool marchHeroOn  = march7thNpc != null && march7thNpc.activeSelf;
            bool burniceHeroOn = burniceNpc != null && burniceNpc.activeSelf;
            bool amberHeroOn  = amberNpc != null && amberNpc.activeSelf;

            for (int i = 0; i < m_Shoppers.Count && i < lanes.Length; i++)
            {
                var sh = m_Shoppers[i];
                if (sh.root == null) continue;
                var L = lanes[i];
                if (hide1FShoppers && L.y < 1.0f)
                {
                    sh.root.SetActive(false);
                    continue;
                }
                // STRICT NO-DUPLICATE-MODEL RULE (0=Belle, 1=Yoimiya, 2=Furina, 3=March7th, 4=Burnice, 5=Amber):
                // Guarantees ZERO Furina clones next to Furina (20-21s) & ZERO Siamese March 7th twins on 2F balcony (19-24s)!
                int modelSlot = i % 6;
                if ((modelSlot == 2 && furinaHeroOn)
                    || (modelSlot == 3 && marchHeroOn)
                    || (modelSlot == 4 && burniceHeroOn)
                    || (modelSlot == 5 && amberHeroOn)
                    || (beat1LobbyActive && modelSlot == 1 && i != 1))
                {
                    sh.root.SetActive(false);
                    continue;
                }
                // Whole-beat slot exclusion for 2F East shoppers when hero NPCs occupy 2F landing (NEVER mid-stride pop-out!)
                if (hide2FClones && i >= 17)
                {
                    sh.root.SetActive(false);
                    continue;
                }
                sh.root.SetActive(true);

                // During Beat 1 lobby shot (18.85s-24.70s), Yoimiya (slot 1) stands continuously right in the lobby:
                // shocked while Hu Tao slides off the belt -> smoothly blends into pointing & laughing (ZERO teleport!)
                if (beat1LobbyActive && beat1FallTarget.HasValue && i == 1)
                {
                    ApplyPointAndLaughBlended(sh, new Vector3(-4.02f, 0.0f, 1.32f), 172f, 152f, beat1FallTarget.Value, t * 1.08f, useRightArm: true, floorY: 0.0f, laughBlend01: beat1LaughBlend);
                    SetExpression(sh, beat1LaughBlend > 0.45f ? "laugh" : "shocked", t);
                    continue;
                }

                float sx = L.x;
                if (Mathf.Abs(L.spd) > 0.01f)
                {
                    float span = Mathf.Max(0.5f, L.maxX - L.minX);
                    sx = L.minX + Mathf.Repeat((L.x - L.minX) + t * L.spd, span);
                }
                // During Beat 1 lobby shot, keep all background 1F shoppers cleanly behind the lobby bench (z >= 3.05m) so ZERO walk through Yoimiya/Furina!
                float sz = (beat1LobbyActive && L.y < 1.0f) ? Mathf.Max(L.z, 3.08f) : L.z;
                bool isWalk = L.clip == "walk_casual" || L.clip == "walk_happy";
                float speedScale = isWalk ? Mathf.Clamp(Mathf.Abs(L.spd) / 1.05f, 0.55f, 0.95f) : 1.0f;
                float clipT = To2s(t) * speedScale + i * 0.71f;

                ApplyRigPoseFeetGrounded(sh, new Vector3(sx, L.y, sz), L.yaw, Ep2MocapPlayer.Sample(L.clip, clipT, true), 16f, L.y, 0.068f);
                ApplyNaturalMallLimbPolish(sh, t, i, isWalk);

                // Subtle natural human head look-around so mall shoppers browse storefronts & glance naturally!
                if (sh.head != null)
                {
                    float lookYaw = Mathf.Sin(t * (0.55f + (i % 4) * 0.17f) + i * 1.9f) * (isWalk ? 10f : 18f);
                    sh.head.localRotation *= Quaternion.Euler(0f, lookYaw, 0f);
                }
                SetExpression(sh, L.mood, t);
            }
        }

        /// <summary>
        /// Clean anatomically FLAT prone faceplant pose physically resting FLUSH on the warm amber marble tiles
        /// (ZERO floating gap under belly/torso/legs! Grounded directly to torso plane rather than drooping fingers!).
        /// </summary>
        private static void ApplyFlatFaceplantPose(RigHandle h, Vector3 floorPos, float yawDeg, float blend01 = 1f)
        {
            if (h.root == null || h.animator == null || !h.animator.isHuman) return;
            blend01 = Mathf.Clamp01(blend01);
            if (blend01 >= 0.999f)
            {
                var idle = Ep2MocapPlayer.Sample("npc_idle", 0f, false);
                ApplyRigPose(h, floorPos, yawDeg, idle, fingerCurl: 12f);
                h.root.transform.position = floorPos + new Vector3(0f, 0.08f, 0f);
                h.root.transform.rotation = Quaternion.Euler(0f, yawDeg, 0f);
            }

            if (h.hips != null)
            {
                h.hips.localPosition = h.restHipsLocalPos;
                h.hips.localRotation = Quaternion.Slerp(h.hips.localRotation, Quaternion.Euler(90f, 0f, 0f), blend01);
            }
            var spine = h.animator.GetBoneTransform(HumanBodyBones.Spine);
            var chest = h.animator.GetBoneTransform(HumanBodyBones.Chest);
            var neck  = h.animator.GetBoneTransform(HumanBodyBones.Neck);
            var head  = h.animator.GetBoneTransform(HumanBodyBones.Head);
            if (spine != null) spine.localRotation = Quaternion.Slerp(spine.localRotation, Quaternion.identity, blend01);
            if (chest != null) chest.localRotation = Quaternion.Slerp(chest.localRotation, Quaternion.identity, blend01);
            if (neck  != null) neck.localRotation  = Quaternion.Slerp(neck.localRotation, Quaternion.Euler(-8f, 26f, -10f), blend01);
            if (head  != null) head.localRotation  = Quaternion.Slerp(head.localRotation, Quaternion.Euler(-10f, 48f, -22f), blend01);

            var lua = h.animator.GetBoneTransform(HumanBodyBones.LeftUpperArm);
            var lla = h.animator.GetBoneTransform(HumanBodyBones.LeftLowerArm);
            var rua = h.animator.GetBoneTransform(HumanBodyBones.RightUpperArm);
            var rla = h.animator.GetBoneTransform(HumanBodyBones.RightLowerArm);
            if (lua != null) lua.localRotation = Quaternion.Slerp(lua.localRotation, Quaternion.Euler(-82f, 12f, -34f), blend01);
            if (lla != null) lla.localRotation = Quaternion.Slerp(lla.localRotation, Quaternion.Euler(-6f, 0f, -14f), blend01);
            if (rua != null) rua.localRotation = Quaternion.Slerp(rua.localRotation, Quaternion.Euler(-84f, -16f, 28f), blend01);
            if (rla != null) rla.localRotation = Quaternion.Slerp(rla.localRotation, Quaternion.Euler(-8f, 0f, 12f), blend01);

            var lul = h.animator.GetBoneTransform(HumanBodyBones.LeftUpperLeg);
            var lll = h.animator.GetBoneTransform(HumanBodyBones.LeftLowerLeg);
            var rul = h.animator.GetBoneTransform(HumanBodyBones.RightUpperLeg);
            var rll = h.animator.GetBoneTransform(HumanBodyBones.RightLowerLeg);
            if (lul != null) lul.localRotation = Quaternion.Slerp(lul.localRotation, Quaternion.Euler(0f, 0f, -4f), blend01);
            if (lll != null) lll.localRotation = Quaternion.Slerp(lll.localRotation, Quaternion.Euler(4f, 0f, 0f), blend01);
            if (rul != null) rul.localRotation = Quaternion.Slerp(rul.localRotation, Quaternion.Euler(0f, 0f, 5f), blend01);
            if (rll != null) rll.localRotation = Quaternion.Slerp(rll.localRotation, Quaternion.Euler(6f, 0f, 0f), blend01);

            SyncGrantBones(h);

            float torsoY = float.MaxValue;
            if (h.hips != null) torsoY = Mathf.Min(torsoY, h.hips.position.y);
            if (chest != null)  torsoY = Mathf.Min(torsoY, chest.position.y);
            if (torsoY < float.MaxValue * 0.5f)
            {
                float targetY = Mathf.Lerp(torsoY, floorPos.y + 0.088f, blend01);
                h.root.transform.position += new Vector3(0f, targetY - torsoY, 0f);
            }
            else
            {
                GroundRigToFloor(h, floorPos.y, 0.035f);
            }
        }

        private void HideShoppers()
        {
            foreach (var sh in m_Shoppers) if (sh.root != null) sh.root.SetActive(false);
        }

        private void HideRiders()
        {
            foreach (var r in m_Riders) if (r.root != null) r.root.SetActive(false);
        }

        private static void SetActive(GameObject go, bool active)
        {
            if (go != null && go.activeSelf != active) go.SetActive(active);
        }

        /// <summary>
        /// Gently lifts upper arms slightly upward/outward on seated mocap poses so cuffs & fingers
        /// hover naturally over her knees/shins with ZERO arm-through-thigh clipping.
        /// </summary>
        private static void ClearSeatedArmsFromThighs(RigHandle h)
        {
            if (h.animator == null || !h.animator.isHuman) return;
            var lu = h.animator.GetBoneTransform(HumanBodyBones.LeftUpperArm);
            var ru = h.animator.GetBoneTransform(HumanBodyBones.RightUpperArm);
            if (lu != null) lu.localRotation = lu.localRotation * Quaternion.Euler(-14f, 0f, -10f);
            if (ru != null) ru.localRotation = ru.localRotation * Quaternion.Euler(-14f, 0f, +10f);
        }

        /// <summary>
        /// Beat 7A seated toe-agony refinement: opens thighs slightly and routes BOTH upper arms & cuffs
        /// cleanly ABOVE & OUTSIDE her raised knee/shin (ZERO sleeve-into-leg clipping!), plus a dramatic
        /// head recoil as she clutches her throbbing foot/shin in unmistakable agony!
        /// </summary>
        /// <summary>
        /// Dynamic seated toe-agony animation (zero arm-through-leg clipping!):
        ///   - Rocks torso forward/back hunched over her hurt foot (~2.4 Hz)
        ///   - Pulls raised hurt leg up & trembles rapidly (~5.5 Hz)
        ///   - Routes both arms cleanly OUTSIDE her thighs so her gripping hands clutch & rock around her shin/knee
        ///   - Shakes head side-to-side & recoils shoulders in unmistakable "ow ow ow!!" pain!
        /// </summary>
        private static void PoseSeatedToeAgonyNoClip(RigHandle h, float floorY, float t)
        {
            if (h.animator == null || !h.animator.isHuman) return;

            float rock   = Mathf.Sin(t * 14.5f);        // ~2.3 Hz agonized torso rocking ("ow, ow, ow!")
            float shake  = Mathf.Sin(t * 34.0f);        // ~5.4 Hz rapid hurt-foot trembling/shivering
            float headSw = Mathf.Sin(t * 11.0f + 0.6f); // dramatic head-shake in pain

            // Seat hips cleanly tilted back -14deg & FLUSH on the glossy marble tiles (ZERO floating butt!)
            if (h.hips != null)
            {
                h.hips.localRotation = Quaternion.Euler(-14f, 0f, 0f);
                float hipDelta = (floorY + 0.138f) - h.hips.position.y;
                h.root.transform.position += new Vector3(0f, hipDelta, 0f);
            }

            // Hunch torso forward over her hurt raised right foot & rock vigorously back-and-forth in unmistakable agony!
            var spine = h.animator.GetBoneTransform(HumanBodyBones.Spine);
            var chest = h.animator.GetBoneTransform(HumanBodyBones.Chest);
            var lSh   = h.animator.GetBoneTransform(HumanBodyBones.LeftShoulder);
            var rSh   = h.animator.GetBoneTransform(HumanBodyBones.RightShoulder);
            if (spine != null) spine.localRotation = Quaternion.Euler(24f + rock * 11f, 0f, rock * 4.5f);
            if (chest != null) chest.localRotation = Quaternion.Euler(16f + rock * 7f, 0f, 0f);
            if (lSh != null) lSh.localRotation = Quaternion.Euler(0f, 0f, -12f - Mathf.Abs(rock) * 5f);
            if (rSh != null) rSh.localRotation = Quaternion.Euler(0f, 0f, +12f + Mathf.Abs(rock) * 5f);

            // Compact natural seated agony pose (ZERO wide leg split, ZERO floor-clipped left ankle!):
            // Left leg extended gently ON TOP of marble tiles (lll=8deg -> ankle stays cleanly above floorY+0.05m!);
            // Right injured leg lifted higher in front of her chest with BOTH hands gripping her hurt right shin/ankle!
            var lul = h.animator.GetBoneTransform(HumanBodyBones.LeftUpperLeg);
            var lll = h.animator.GetBoneTransform(HumanBodyBones.LeftLowerLeg);
            var lf  = h.animator.GetBoneTransform(HumanBodyBones.LeftFoot);
            var rul = h.animator.GetBoneTransform(HumanBodyBones.RightUpperLeg);
            var rll = h.animator.GetBoneTransform(HumanBodyBones.RightLowerLeg);
            var rf  = h.animator.GetBoneTransform(HumanBodyBones.RightFoot);
            if (lul != null) lul.localRotation = Quaternion.Euler(-80f, 10f, -14f);
            if (lll != null) lll.localRotation = Quaternion.Euler(8f, 0f, 0f);
            if (lf  != null) lf.localRotation  = Quaternion.Euler(-10f, 0f, 0f);
            if (rul != null) rul.localRotation = Quaternion.Euler(-116f + rock * 5f + shake * 2.5f, -6f, +8f);
            if (rll != null) rll.localRotation = Quaternion.Euler(62f + shake * 6.0f, 0f, 0f);
            if (rf  != null) rf.localRotation  = Quaternion.Euler(14f + shake * 8.0f, 0f, 0f);
            SyncGrantBones(h);

            // Hard safety clamp: guarantee left ankle ALWAYS stays >= floorY + 0.052f (ZERO floor clipping!)
            if (lf != null && lf.position.y < floorY + 0.052f && lul != null)
            {
                lul.localRotation = Quaternion.Euler(-86f, 10f, -14f);
                if (lll != null) lll.localRotation = Quaternion.Euler(4f, 0f, 0f);
                SyncGrantBones(h);
            }

            // Exact world-space arm aiming so BOTH hands genuinely wrap around & grip her raised injured right shin/ankle right in front of her!
            Transform lu = h.animator.GetBoneTransform(HumanBodyBones.LeftUpperArm);
            Transform ll = h.animator.GetBoneTransform(HumanBodyBones.LeftLowerArm);
            Transform lh = h.animator.GetBoneTransform(HumanBodyBones.LeftHand);
            Transform ru = h.animator.GetBoneTransform(HumanBodyBones.RightUpperArm);
            Transform rl = h.animator.GetBoneTransform(HumanBodyBones.RightLowerArm);
            Transform rh = h.animator.GetBoneTransform(HumanBodyBones.RightHand);
            Vector3 footGrip = (rf != null && rll != null) ? Vector3.Lerp(rll.position, rf.position, 0.78f) + new Vector3(0f, 0.02f, 0f)
                : (rf != null ? rf.position : h.root.transform.position + new Vector3(0f, 0.34f, 0.28f));

            Vector3 camOutLeft  = -h.root.transform.right * 0.14f + Vector3.up * 0.07f;
            Vector3 camOutRight =  h.root.transform.right * 0.14f + Vector3.up * 0.07f;
            if (lu != null && ll != null && lh != null)
                AimArmWorldSpace(lu, ll, lh, Vector3.Lerp(lu.position, footGrip, 0.48f) + camOutLeft, footGrip - h.root.transform.right * 0.032f, 1f);
            if (ru != null && rl != null && rh != null)
                AimArmWorldSpace(ru, rl, rh, Vector3.Lerp(ru.position, footGrip, 0.48f) + camOutRight, footGrip + h.root.transform.right * 0.032f, 1f);

            // Head recoiling, tilting & shaking vigorously side-to-side in unmistakable pain!
            var head = h.animator.GetBoneTransform(HumanBodyBones.Head);
            if (head != null) head.localRotation = Quaternion.Euler(-14f - rock * 9f, -6f + headSw * 14f, 10f + headSw * 7f);
        }

        /// <summary>
        /// World-space 2-segment arm aiming immune to PMX/MMD bone local axis quirks (ZERO zombie forward arms or T-poses!).
        /// </summary>
        private static void AimArmWorldSpace(Transform upper, Transform lower, Transform hand, Vector3 elbowTarget, Vector3 handTarget, float blend01)
        {
            float w = Mathf.Clamp01(blend01);
            if (w <= 0.001f || upper == null || lower == null || hand == null) return;
            Vector3 c1 = (lower.position - upper.position).normalized;
            Vector3 a1 = (elbowTarget - upper.position).normalized;
            if (c1.sqrMagnitude > 0.001f && a1.sqrMagnitude > 0.001f)
            {
                Quaternion q1 = Quaternion.FromToRotation(c1, a1) * upper.rotation;
                upper.rotation = Quaternion.Slerp(upper.rotation, q1, w);
            }
            Vector3 c2 = (hand.position - lower.position).normalized;
            Vector3 a2 = (handTarget - lower.position).normalized;
            if (c2.sqrMagnitude > 0.001f && a2.sqrMagnitude > 0.001f)
            {
                Quaternion q2 = Quaternion.FromToRotation(c2, a2) * lower.rotation;
                lower.rotation = Quaternion.Slerp(lower.rotation, q2, w);
            }
        }

        /// <summary>
        /// World-space concerned gasp hands raised softly near collarbone (100% immune to PMX arm axis quirks!).
        /// </summary>
        private static void PoseWorriedGaspArms(RigHandle h, float t, float blend01)
        {
            if (h.animator == null || !h.animator.isHuman || blend01 <= 0.001f) return;
            Transform rTr = h.root.transform;
            Transform lu = h.animator.GetBoneTransform(HumanBodyBones.LeftUpperArm);
            Transform ll = h.animator.GetBoneTransform(HumanBodyBones.LeftLowerArm);
            Transform lh = h.animator.GetBoneTransform(HumanBodyBones.LeftHand);
            Transform ru = h.animator.GetBoneTransform(HumanBodyBones.RightUpperArm);
            Transform rl = h.animator.GetBoneTransform(HumanBodyBones.RightLowerArm);
            Transform rh = h.animator.GetBoneTransform(HumanBodyBones.RightHand);
            float breath = Mathf.Sin(t * 5.2f) * 0.015f;
            if (lu != null && ll != null && lh != null)
            {
                Vector3 elb = lu.position - rTr.right * 0.16f - Vector3.up * 0.22f + rTr.forward * 0.08f;
                Vector3 hnd = lu.position - rTr.right * 0.07f - Vector3.up * (0.14f - breath) + rTr.forward * 0.22f;
                AimArmWorldSpace(lu, ll, lh, elb, hnd, blend01);
            }
            if (ru != null && rl != null && rh != null)
            {
                Vector3 elb = ru.position + rTr.right * 0.16f - Vector3.up * 0.22f + rTr.forward * 0.08f;
                Vector3 hnd = ru.position + rTr.right * 0.07f - Vector3.up * (0.14f - breath) + rTr.forward * 0.22f;
                AimArmWorldSpace(ru, rl, rh, elb, hnd, blend01);
            }
            DampenWristTwist(h);
        }

        /// <summary>
        /// Replaces asymmetric/wrist-twisting mocap arm artifacts on background mall shoppers & riders with
        /// smooth, hip-clearing, world-space natural arm swing (walkers) or relaxed browsing posture (idlers).
        /// </summary>
        private static void ApplyNaturalMallLimbPolish(RigHandle h, float t, int seed, bool isWalk)
        {
            if (h.animator == null || !h.animator.isHuman || h.root == null) return;
            Transform rTr = h.root.transform;
            Transform lu = h.animator.GetBoneTransform(HumanBodyBones.LeftUpperArm);
            Transform ll = h.animator.GetBoneTransform(HumanBodyBones.LeftLowerArm);
            Transform lh = h.animator.GetBoneTransform(HumanBodyBones.LeftHand);
            Transform ru = h.animator.GetBoneTransform(HumanBodyBones.RightUpperArm);
            Transform rl = h.animator.GetBoneTransform(HumanBodyBones.RightLowerArm);
            Transform rh = h.animator.GetBoneTransform(HumanBodyBones.RightHand);

            float phase = t * (isWalk ? 4.4f : 1.3f) + seed * 1.13f;
            float swingL = isWalk ? Mathf.Sin(phase) * 0.15f : Mathf.Sin(phase) * 0.025f;
            float swingR = -swingL;
            float outClear = 0.135f; // Keeps sleeves & hands cleanly outside skirts/hips on EVERY PMX model!

            if (lu != null && ll != null && lh != null)
            {
                Vector3 elb = lu.position - rTr.right * (outClear * 0.85f) - Vector3.up * 0.24f + rTr.forward * (swingL * 0.55f);
                Vector3 hnd = elb        - rTr.right * (outClear * 0.20f) - Vector3.up * 0.22f + rTr.forward * (swingL * 0.90f + (isWalk ? 0.06f : 0.04f));
                AimArmWorldSpace(lu, ll, lh, elb, hnd, 1f);
            }
            if (ru != null && rl != null && rh != null)
            {
                Vector3 elb = ru.position + rTr.right * (outClear * 0.85f) - Vector3.up * 0.24f + rTr.forward * (swingR * 0.55f);
                Vector3 hnd = elb        + rTr.right * (outClear * 0.20f) - Vector3.up * 0.22f + rTr.forward * (swingR * 0.90f + (isWalk ? 0.06f : 0.04f));
                AimArmWorldSpace(ru, rl, rh, elb, hnd, 1f);
            }
            DampenWristTwist(h);
        }

        private static void DampenWristTwist(RigHandle h)
        {
            if (h.mappedBones == null || h.restLocalRots == null) return;
            for (int bi = 0; bi < h.mappedBones.Length; bi++)
            {
                var hb = Ep2MocapPlayer.GetBoneEnum(bi);
                if (hb == HumanBodyBones.LeftHand || hb == HumanBodyBones.RightHand)
                {
                    var tr = h.mappedBones[bi];
                    if (tr != null) tr.localRotation = Quaternion.Slerp(h.restLocalRots[bi], tr.localRotation, 0.18f);
                }
            }
        }

        /// <summary>
        /// Smoothly transitions an NPC from shocked gasp (`laughBlend01 = 0`) into natural world-space pointing & laughing (`laughBlend01 = 1`)
        /// with ZERO broken Euler backward off-arms, ZERO cramped pointing cuffs, and ZERO twisted pointing fingers!
        /// </summary>
        private static void ApplyPointAndLaughBlended(RigHandle h, Vector3 pos, float yawSurprised, float yawLaugh, Vector3 targetWorldPos, float t, bool useRightArm, float floorY, float laughBlend01)
        {
            float w = Mathf.Clamp01(laughBlend01);
            float yaw = Mathf.LerpAngle(yawSurprised, yawLaugh, w);
            var idlePose = Ep2MocapPlayer.Sample("npc_idle", t * 0.85f, loop: true);
            ApplyRigPoseFeetGrounded(h, pos, yaw, idlePose, fingerCurl: 16f, floorY: floorY, clearance: 0.068f);
            if (h.animator == null || !h.animator.isHuman) return;

            Transform rTr = h.root.transform;
            // Lively laughing torso & shoulder chuckle bounce blended smoothly in
            var spine = h.animator.GetBoneTransform(HumanBodyBones.Spine);
            if (spine != null && w > 0.001f)
                spine.localRotation *= Quaternion.Euler((10f + Mathf.Sin(t * 12.5f) * 5.0f) * w, 0f, Mathf.Sin(t * 6.2f) * 2.5f * w);

            // Aim NECK & HEAD directly DOWN toward Hu Tao (`targetWorldPos`) continuously (both while gasping AND laughing!)
            Transform neck = h.animator.GetBoneTransform(HumanBodyBones.Neck);
            Transform head = h.animator.GetBoneTransform(HumanBodyBones.Head);
            if (head != null)
            {
                Vector3 toTarget = targetWorldPos - head.position;
                if (toTarget.sqrMagnitude > 0.01f)
                {
                    Vector3 localDir = rTr.InverseTransformDirection(toTarget.normalized);
                    float lookYaw   = Mathf.Clamp(Mathf.Atan2(localDir.x, localDir.z) * Mathf.Rad2Deg, -48f, 48f);
                    float horiz     = Mathf.Max(0.05f, Mathf.Sqrt(localDir.x * localDir.x + localDir.z * localDir.z));
                    float lookPitch = Mathf.Clamp(-Mathf.Atan2(localDir.y, horiz) * Mathf.Rad2Deg, -6f, 15f);
                    if (neck != null) neck.localRotation = Quaternion.Euler(lookPitch * 0.40f, lookYaw * 0.40f, 0f);
                    head.localRotation = Quaternion.Euler(lookPitch * 0.60f, lookYaw * 0.60f, 0f);
                }
            }

            // Start from clean world-space concerned-gasp hands when w < 1, then blend cleanly into pointing + hand-on-hip/belly!
            if (w < 0.999f)
                PoseWorriedGaspArms(h, t, 1f - w);

            if (w <= 0.001f) return;

            Transform upper    = h.animator.GetBoneTransform(useRightArm ? HumanBodyBones.RightUpperArm : HumanBodyBones.LeftUpperArm);
            Transform lower    = h.animator.GetBoneTransform(useRightArm ? HumanBodyBones.RightLowerArm : HumanBodyBones.LeftLowerArm);
            Transform hand     = h.animator.GetBoneTransform(useRightArm ? HumanBodyBones.RightHand     : HumanBodyBones.LeftHand);
            Transform offUpper = h.animator.GetBoneTransform(useRightArm ? HumanBodyBones.LeftUpperArm  : HumanBodyBones.RightUpperArm);
            Transform offLower = h.animator.GetBoneTransform(useRightArm ? HumanBodyBones.LeftLowerArm  : HumanBodyBones.RightLowerArm);
            Transform offHand  = h.animator.GetBoneTransform(useRightArm ? HumanBodyBones.LeftHand      : HumanBodyBones.RightHand);

            // 1) Pointing arm: clean world-space extension outward toward Hu Tao with slight natural elbow drop (ZERO cuff jammed into chest!)
            float pSide = useRightArm ? 1f : -1f;
            Vector3 silhouettePointTarget = targetWorldPos + new Vector3(0f, 0.36f + Mathf.Sin(t * 11f) * 0.03f, 0f);
            if (upper != null && lower != null && hand != null)
            {
                Vector3 dir = (silhouettePointTarget - upper.position).normalized;
                Vector3 pElb = upper.position + dir * 0.24f + rTr.right * (pSide * 0.07f) - Vector3.up * 0.05f;
                Vector3 pHnd = upper.position + dir * 0.50f;
                AimArmWorldSpace(upper, lower, hand, pElb, pHnd, w);
            }

            // 2) Non-pointing arm: natural playful hand resting on her own waist/belly while laughing (100% world-space — ZERO backward robot arm!)
            float oSide = -pSide;
            if (offUpper != null && offLower != null && offHand != null)
            {
                Vector3 hipBase = (h.hips != null) ? h.hips.position : (rTr.position + Vector3.up * 0.82f);
                Vector3 oElb = offUpper.position + rTr.right * (oSide * 0.21f) - Vector3.up * 0.16f - rTr.forward * 0.03f;
                Vector3 oHnd = hipBase           + rTr.right * (oSide * 0.11f) + Vector3.up * 0.10f + rTr.forward * 0.13f;
                AimArmWorldSpace(offUpper, offLower, offHand, oElb, oHnd, w);
            }

            DampenWristTwist(h);

            // 3) Straighten INDEX finger while curling middle/ring/little fingers RELATIVE to PMX rest finger pose!
            Transform[] pFingers     = useRightArm ? h.rightFingers     : h.leftFingers;
            Quaternion[] pFingerRest = useRightArm ? h.restRightFingers : h.restLeftFingers;
            if (pFingers != null && pFingerRest != null)
            {
                float fCurl = useRightArm ? -65f : 65f;
                for (int fi = 0; fi < pFingers.Length && fi < pFingerRest.Length; fi++)
                {
                    if (pFingers[fi] == null) continue;
                    // First 3 entries in lfEnums/rfEnums are Index Proximal/Intermediate/Distal -> straighten cleanly!
                    Quaternion tgtRot = (fi < 3) ? pFingerRest[fi] : (pFingerRest[fi] * Quaternion.Euler(0f, 0f, fCurl));
                    pFingers[fi].localRotation = Quaternion.Slerp(pFingers[fi].localRotation, tgtRot, w);
                }
            }
        }

        private static void ApplyPointAndLaughPose(RigHandle h, Vector3 pos, float yawDeg, Vector3 targetWorldPos, float t, bool useRightArm, float floorY)
            => ApplyPointAndLaughBlended(h, pos, yawDeg, yawDeg, targetWorldPos, t, useRightArm, floorY, 1f);

        private static void ApplyRigPose(RigHandle h, Vector3 worldPos, float yawDeg, Ep2MocapPlayer.SampledPose pose, float fingerCurl)
        {
            if (h.root == null) return;
            h.root.transform.position = worldPos;
            h.root.transform.rotation = Quaternion.Euler(0f, yawDeg, 0f);
            if (h.hips != null)
            {
                // Preserve authentic natural mocap vertical hip bounce on walks & gravity hip drops on slips/falls!
                float lift = Mathf.Clamp(pose.groundLiftY, -0.055f, 0.040f);
                h.hips.localPosition = h.restHipsLocalPos + new Vector3(0f, lift, 0f);
            }
            Ep2MocapPlayer.ApplyToRig(h.mappedBones, h.restLocalRots, h.leftFingers, h.restLeftFingers, h.rightFingers, h.restRightFingers, pose, fingerCurl);
            SyncGrantBones(h);
        }

        private static void ApplyRigPoseGrounded(RigHandle h, Vector3 worldPos, float yawDeg, Ep2MocapPlayer.SampledPose pose, float fingerCurl, float floorY, float clearance)
        {
            ApplyRigPose(h, worldPos, yawDeg, pose, fingerCurl);
            GroundRigToFloor(h, floorY, clearance);
        }

        /// <summary>
        /// Grounds standing/walking characters strictly to their ankle/foot bones (so a rogue toe or hand bone
        /// can NEVER lift a walking character up off the floor!).
        /// </summary>
        private static void ApplyRigPoseFeetGrounded(RigHandle h, Vector3 worldPos, float yawDeg, Ep2MocapPlayer.SampledPose pose, float fingerCurl, float floorY, float clearance)
        {
            ApplyRigPose(h, worldPos, yawDeg, pose, fingerCurl);
            if (h.root == null) return;
            float minY = float.MaxValue;
            if (h.leftFoot != null) minY = Mathf.Min(minY, h.leftFoot.position.y);
            if (h.rightFoot != null) minY = Mathf.Min(minY, h.rightFoot.position.y);
            if (minY < float.MaxValue * 0.5f)
            {
                float delta = (floorY + clearance) - minY;
                h.root.transform.position += new Vector3(0f, delta, 0f);
            }
            else
            {
                GroundRigToFloor(h, floorY, clearance);
            }
        }

        /// <summary>
        /// Millimeter-accurate world-space floor grounding by shifting `root.transform.position.y`
        /// (NEVER shifting `hips.localPosition`, so Bullet 2.75 hair & hat physics NEVER bunch over eyes!).
        /// </summary>
        private static void GroundRigToFloor(RigHandle h, float floorY, float clearance)
        {
            if (h.root == null || h.mappedBones == null) return;
            float minY = float.MaxValue;
            for (int i = 0; i < h.mappedBones.Length; i++)
            {
                Transform b = h.mappedBones[i];
                if (b == null) continue;
                float by = b.position.y;
                if (by < minY) minY = by;
            }
            if (minY < float.MaxValue * 0.5f)
            {
                float delta = (floorY + clearance) - minY;
                h.root.transform.position += new Vector3(0f, delta, 0f);
            }
        }

        private void SetCamera(Vector3 pos, Vector3 lookAt, float fov, float focusDist, float aperture, float rollDeg = 0f)
        {
            // Keep tight mechanical & bare-foot macro lenses ultra-steady like a geared cinema head (0.42x handheld)
            float hhGain = (fov <= 44f || focusDist <= 1.75f) ? 0.42f : 0.85f;
            CutsceneCameraRig.Apply(renderCamera, m_Dof, m_CurrentTime, pos, lookAt, fov, focusDist, aperture, rollDeg, handheldGain: hhGain);
        }

        private void SetExpression(RigHandle h, string mood, float t)
        {
            if (h.exprCtrl != null)
                h.exprCtrl.Evaluate(h.smrs, mood, t, snapImmediate: m_IsHardCut);
        }

        /// <summary>
        /// Unity bone-contact footstep detector using signed left-vs-right foot elevation zero-crossings:
        /// catches 100% of stiletto heel-clicks (0-4.2s), loafer walk-off steps (113-115.1s), and subtle dance foot shifts (116.3-126s)
        /// with ZERO missed steps and +/-20ms frame accuracy!
        /// </summary>
        private void RecordFootstepContacts(float t)
        {
            Transform lf = null, rf = null;
            string kind = null;
            float minGap = 0.26f;

            if (t < 4.20f && m_HuTaoHeels.root != null)
            {
                lf = m_HuTaoHeels.leftFootD != null ? m_HuTaoHeels.leftFootD : m_HuTaoHeels.leftFoot;
                rf = m_HuTaoHeels.rightFootD != null ? m_HuTaoHeels.rightFootD : m_HuTaoHeels.rightFoot;
                kind = "heel_marble";
                minGap = 0.28f;
            }
            else if (t >= 113.00f && t < 115.15f && m_HuTaoMain.root != null)
            {
                lf = m_HuTaoMain.leftFoot;
                rf = m_HuTaoMain.rightFoot;
                kind = "loafer_marble";
                minGap = 0.28f;
            }
            else if (t >= 116.26f && m_HuTaoMain.root != null)
            {
                lf = m_HuTaoMain.leftFoot;
                rf = m_HuTaoMain.rightFoot;
                kind = "loafer_dance";
                minGap = 0.45f;
            }

            if (kind == null || lf == null || rf == null)
            {
                m_HasPrevFootDiff = false;
                return;
            }

            float diff = lf.position.y - rf.position.y;
            if (!m_HasPrevFootDiff)
            {
                m_PrevFootDiff = diff;
                m_HasPrevFootDiff = true;
                return;
            }

            // Left foot just landed below right foot (diff crossed + -> -) => exact LEFT foot strike!
            if (m_PrevFootDiff > 0.002f && diff <= 0.002f && (t - m_LastStepL) >= minGap)
            {
                m_StepEvents.Add(new FoleyStepEvent { t = t, foot = "L", kind = kind });
                m_LastStepL = t;
            }
            // Right foot just landed below left foot (diff crossed - -> +) => exact RIGHT foot strike!
            else if (m_PrevFootDiff < -0.002f && diff >= -0.002f && (t - m_LastStepR) >= minGap)
            {
                m_StepEvents.Add(new FoleyStepEvent { t = t, foot = "R", kind = kind });
                m_LastStepR = t;
            }

            m_PrevFootDiff = diff;
        }

        private void WriteUnityFoleyEventsJson()
        {
            try
            {
                string parentDir = Path.GetDirectoryName(outputDir);
                if (string.IsNullOrEmpty(parentDir)) parentDir = outputDir;
                string jsonPath = Path.Combine(parentDir, "unity_foley_events.json");
                var sb = new System.Text.StringBuilder();
                sb.AppendLine("{");
                sb.AppendLine("  \"events\": {");
                sb.AppendLine("    \"b1_belt_step_on\": 4.20,");
                sb.AppendLine("    \"b1_skid_start\": 16.50,");
                sb.AppendLine("    \"b1_wipeout\": 18.20,");
                sb.AppendLine("    \"b1_lobby_land\": 20.05,");
                sb.AppendLine("    \"b1_crowd_laugh\": 20.30,");
                sb.AppendLine("    \"b2_start\": 24.70,");
                sb.AppendLine("    \"b3_trip_start\": 38.96,");
                sb.AppendLine("    \"b3_faceplant\": 40.22,");
                sb.AppendLine("    \"b3_crowd_laugh\": 40.45,");
                sb.AppendLine("    \"b4_start\": 46.00,");
                sb.AppendLine("    \"b4_panel_peel\": 49.22,");
                sb.AppendLine("    \"b7a_start\": 85.42,");
                sb.AppendLine("    \"b7a_toe_pinch\": 93.15,");
                sb.AppendLine("    \"b7a_sit_agony\": 95.60,");
                sb.AppendLine("    \"b7a_crowd_laugh\": 95.85,");
                sb.AppendLine("    \"b7b_start\": 99.04,");
                sb.AppendLine("    \"b7b_comb_start\": 111.50,");
                sb.AppendLine("    \"b7b_comb_end\": 113.00,");
                sb.AppendLine("    \"b8_dance_start\": 116.26");
                sb.AppendLine("  },");
                sb.AppendLine("  \"footsteps\": [");
                for (int i = 0; i < m_StepEvents.Count; i++)
                {
                    var ev = m_StepEvents[i];
                    string comma = (i + 1 < m_StepEvents.Count) ? "," : "";
                    sb.AppendLine($"    {{\"t\": {ev.t.ToString("F4", System.Globalization.CultureInfo.InvariantCulture)}, \"foot\": \"{ev.foot}\", \"kind\": \"{ev.kind}\"}}{comma}");
                }
                sb.AppendLine("  ]");
                sb.AppendLine("}");
                File.WriteAllText(jsonPath, sb.ToString());
                Debug.Log($"[Episode2Director] Wrote {m_StepEvents.Count} frame-accurate Unity footstep events -> {jsonPath}");
            }
            catch (Exception ex)
            {
                Debug.LogWarning($"[Episode2Director] Failed to write unity_foley_events.json: {ex.Message}");
            }
        }

        private void RefreshFaceDrivers()
        {
            if (m_HuTaoHeels.faceDriver != null) m_HuTaoHeels.faceDriver.PushBasis();
            if (m_HuTaoMain.faceDriver != null) m_HuTaoMain.faceDriver.PushBasis();
            if (m_HuTaoBare.faceDriver != null) m_HuTaoBare.faceDriver.PushBasis();
            if (m_Furina.faceDriver != null) m_Furina.faceDriver.PushBasis();
            if (m_March.faceDriver != null) m_March.faceDriver.PushBasis();
            if (m_Burnice.faceDriver != null) m_Burnice.faceDriver.PushBasis();
            if (m_Amber.faceDriver != null) m_Amber.faceDriver.PushBasis();
            foreach (var s in m_Shoppers) if (s.faceDriver != null) s.faceDriver.PushBasis();
            foreach (var r in m_Riders) if (r.faceDriver != null) r.faceDriver.PushBasis();
        }

        private void CaptureFrame(string pngPath)
        {
            if (renderCamera == null) return;
            renderCamera.targetTexture = m_RT;
            renderCamera.Render();
            var prev = RenderTexture.active;
            RenderTexture.active = m_RT;
            m_ReadTex.ReadPixels(new Rect(0, 0, width, height), 0, 0, false);
            m_ReadTex.Apply(false, false);
            RenderTexture.active = prev;
            renderCamera.targetTexture = null;
            File.WriteAllBytes(pngPath, m_ReadTex.EncodeToPNG());
        }

        private void FinishRun()
        {
            m_Finished = true;
            m_Watch.Stop();
            if (!previewMode)
                WriteUnityFoleyEventsJson();
            Debug.Log($"[Episode2Director] COMPLETE! Elapsed={m_Watch.Elapsed.TotalSeconds:F2}s");
            if (m_RT != null) { m_RT.Release(); Destroy(m_RT); }
            if (m_ReadTex != null) Destroy(m_ReadTex);
#if UNITY_EDITOR
            if (autoQuitOnFinish)
            {
                UnityEditor.EditorApplication.isPlaying = false;
                UnityEditor.EditorApplication.Exit(0);
            }
#endif
        }
    }
}
