using System.Collections.Generic;
using UnityEngine;

namespace AnimeStudio
{
    /// <summary>
    /// Precision C2 Dual-Track 3D Escalator + Meshing Figure-8 Roller Chains + 18T/24T/12T Pocketed Sprockets
    /// + 1896 Sloped Rubber Conveyor Belt + 1921 17-Tooth Steel Comb Plate, driven using the REAL CAD-grade
    /// sculpted .glb meshes exported from `escalator_mech.py`!
    ///
    /// Coordinate System (Unity Y-up matching UniGLTF Axes.Z import of Blender Z-up):
    ///   +X = uphill / escalator forward travel
    ///   +Y = world UP
    ///   +Z = back (toward mall storefronts)
    ///   -Z = front (toward camera)
    /// </summary>
    public sealed class Episode2Escalator : MonoBehaviour
    {
        // Exact EscalatorSpec constants matching `escalator_spec.json` & `escalator_static_hq.glb`
        public const float H_FLOOR = 2.75f;
        public const float THETA_RAD = 30f * Mathf.Deg2Rad;
        public const float STEP_PITCH = 0.400f;
        public const int LINKS_PER_STEP = 3;
        public const float CHAIN_PITCH = STEP_PITCH / LINKS_PER_STEP;
        public const float R_SP = (18f * CHAIN_PITCH) / (2f * Mathf.PI); // 0.38197m
        public const float Y_AXLE_OFF = 0.200f;
        public const float WHEEL_SEP = 0.340f;
        public const float STEP_CLEAR_BELOW_FLOOR = 0.018f;
        public const float R_FIL = 1.05f;
        public const float X0 = -3.35f;
        public const float X_BOT_END = -2.10f;
        public const float DROP_Z = 0.090f;
        public const float Y_MAIN_CHAIN = 0.525f;

        [Header("Imported HQ GLB Roots")]
        public GameObject staticEscalatorRoot;
        public GameObject belt1896Root;
        public GameObject rigidStairRoot;
        public GameObject frontBalustrade;
        public GameObject frontMezzCornerRoot;
        public GameObject trussSoffitRoot;
        public GameObject combPlateRoot;
        public GameObject openGapRoot;
        public GameObject pitCoverObj;
        public GameObject topHatchObj;
        public GameObject rigidLipObj;

        [Header("Spinning Sprocket Shafts (from escalator_static_hq.glb)")]
        public Transform mainTopShaft;
        public Transform botShaft;
        public Transform bullGearHub;
        public Transform motorPinionShaft;

        [Header("Reusable CAD Prefabs (from escalator_parts_hq.glb)")]
        public GameObject stepPrefab;
        public GameObject chainInnerPrefab;
        public GameObject chainOuterPrefab;
        public GameObject beltSlatPrefab;

        [Header("Selective Narration-Synced Mechanical Highlight Materials (Default = Realistic Steel!)")]
        public Material mainRailMat;
        public Material trailerRailMat;
        public Material driveWheelMat;
        public Material guideWheelMat;
        public Material chainPlateMat;
        public Material motorMat;
        public Material sprocketMat;

        private static readonly Color kSteelMainRail    = new Color(0.44f, 0.47f, 0.52f, 1f);
        private static readonly Color kSteelTrailerRail = new Color(0.27f, 0.30f, 0.35f, 1f);
        private static readonly Color kSteelDriveWheel  = new Color(0.42f, 0.45f, 0.49f, 1f);
        private static readonly Color kSteelGuideWheel  = new Color(0.30f, 0.33f, 0.38f, 1f);
        private static readonly Color kSteelChain       = new Color(0.20f, 0.21f, 0.24f, 1f);
        private static readonly Color kSteelMotor       = new Color(0.20f, 0.24f, 0.28f, 1f);
        private static readonly Color kSteelSprocket    = new Color(0.40f, 0.43f, 0.47f, 1f);

        private static readonly Color kFlashGold        = new Color(0.96f, 0.72f, 0.16f, 1f);
        private static readonly Color kFlashCyan        = new Color(0.14f, 0.78f, 0.96f, 1f);
        private static readonly Color kFlashAmber       = new Color(0.95f, 0.62f, 0.20f, 1f);

        // Public derived coordinates for Director & Camera grounding
        public float XComb { get; private set; }
        public float XSlopeStart { get; private set; }
        public float XSlopeEnd { get; private set; }
        public float XTopStart { get; private set; }
        public float YBot { get; private set; }
        public float YTop { get; private set; }
        public float TotalLength { get; private set; }
        public int NumSteps { get; private set; }

        private struct TrackPt { public float x, y; public string zone; }
        private readonly List<TrackPt> m_Pts = new List<TrackPt>();
        private readonly List<float> m_Cum = new List<float>();
        private float m_SDive0, m_STopSp0, m_SRet0, m_SBotSp0;
        private float m_STopRoll0, m_STopRoll1, m_SBotRoll0, m_SBotRollLen;

        private readonly List<Transform> m_Steps = new List<Transform>();
        private readonly List<GameObject> m_StepCleats = new List<GameObject>();
        private readonly List<GameObject> m_StepSmooths = new List<GameObject>();
        private readonly List<Transform> m_ChainF = new List<Transform>();
        private readonly List<Transform> m_ChainB = new List<Transform>();
        private readonly List<Transform> m_BeltSlats = new List<Transform>();
        private readonly List<Transform> m_MotChainLinks = new List<Transform>();
        private Vector3[] m_MotRestPos;
        private Quaternion[] m_MotRestRot;

        private Transform m_DynamicContainer;
        private Transform m_BeltSlatContainer;
        private Vector3 m_FrontBalRestPos;
        private bool m_Built;

        private static float Smootherstep(float e0, float e1, float x)
        {
            if (Mathf.Approximately(e1, e0)) return x >= e1 ? 1f : 0f;
            float t = Mathf.Clamp01((x - e0) / (e1 - e0));
            return t * t * t * (t * (t * 6f - 15f) + 10f);
        }

        public void EnsureTrackComputed()
        {
            if (m_Pts.Count > 0) return;

            float cosT = Mathf.Cos(THETA_RAD);
            float sinT = Mathf.Sin(THETA_RAD);
            YBot = -Y_AXLE_OFF;
            YTop = (H_FLOOR - STEP_CLEAR_BELOW_FLOOR) - Y_AXLE_OFF;

            XSlopeStart = X_BOT_END + R_FIL * sinT;
            float ySlopeStart = YBot + R_FIL * (1f - cosT);
            float ySpan = (YTop - R_FIL * (1f - cosT)) - ySlopeStart;
            float lSlope = ySpan / sinT;
            XSlopeEnd = XSlopeStart + lSlope * cosT;
            float ySlopeEnd = ySlopeStart + lSlope * sinT;
            XTopStart = XSlopeEnd + R_FIL * sinT;
            XComb = XTopStart + 1.38f;
            float xDropStart = XComb - 0.10f;
            float xTopSp = XComb + 0.90f;
            float ySpTop = YTop - DROP_Z;
            float topSpCx = xTopSp;
            float topSpCy = ySpTop - R_SP;
            float botSpCx = X0;
            float botSpCy = YBot - R_SP;

            void AddLine(float x1, float y1, float x2, float y2, int n, string zone)
            {
                for (int i = 0; i < n; i++)
                {
                    float u = (float)i / n;
                    m_Pts.Add(new TrackPt { x = Mathf.Lerp(x1, x2, u), y = Mathf.Lerp(y1, y2, u), zone = zone });
                }
            }
            void AddArc(float cx, float cy, float r, float a0, float a1, int n, string zone)
            {
                for (int i = 0; i < n; i++)
                {
                    float a = Mathf.Lerp(a0, a1, (float)i / n);
                    m_Pts.Add(new TrackPt { x = cx + r * Mathf.Cos(a), y = cy + r * Mathf.Sin(a), zone = zone });
                }
            }

            AddLine(X0, YBot, X_BOT_END, YBot, 16, "bot_flat");
            AddArc(X_BOT_END, YBot + R_FIL, R_FIL, -Mathf.PI * 0.5f, -Mathf.PI * 0.5f + THETA_RAD, 28, "bot_curve");
            AddLine(XSlopeStart, ySlopeStart, XSlopeEnd, ySlopeEnd, 48, "slope");
            AddArc(XTopStart, YTop - R_FIL, R_FIL, Mathf.PI * 0.5f + THETA_RAD, Mathf.PI * 0.5f, 28, "top_curve");
            AddLine(XTopStart, YTop, xDropStart, YTop, 24, "top_flat");
            for (int i = 0; i < 32; i++)
            {
                float u = i / 32f;
                m_Pts.Add(new TrackPt { x = Mathf.Lerp(xDropStart, xTopSp, u), y = YTop - DROP_Z * Smootherstep(0f, 1f, u), zone = "top_dive" });
            }
            AddArc(topSpCx, topSpCy, R_SP, Mathf.PI * 0.5f, -Mathf.PI * 0.5f, 72, "top_sp");
            float dyRet = -2f * R_SP;
            float yRetSp = ySpTop + dyRet;
            float yRetMain = YTop + dyRet;
            for (int i = 0; i < 32; i++)
            {
                float u = i / 32f;
                m_Pts.Add(new TrackPt { x = Mathf.Lerp(xTopSp, XTopStart, u), y = Mathf.Lerp(yRetSp, yRetMain, Smootherstep(0f, 1f, u)), zone = "ret_top" });
            }
            AddArc(XTopStart, YTop - R_FIL + dyRet, R_FIL, Mathf.PI * 0.5f, Mathf.PI * 0.5f + THETA_RAD, 24, "ret_tc");
            AddLine(XSlopeEnd, ySlopeEnd + dyRet, XSlopeStart, ySlopeStart + dyRet, 44, "ret_slope");
            AddArc(X_BOT_END, YBot + R_FIL + dyRet, R_FIL, -Mathf.PI * 0.5f + THETA_RAD, -Mathf.PI * 0.5f, 24, "ret_bc");
            AddLine(X_BOT_END, YBot + dyRet, X0, YBot + dyRet, 14, "ret_bot");
            AddArc(botSpCx, botSpCy, R_SP, -Mathf.PI * 0.5f, -Mathf.PI * 1.5f, 64, "bot_sp");

            var segLens = new float[m_Pts.Count];
            float arcLen = 0f, nonArcLen = 0f;
            for (int i = 0; i < m_Pts.Count; i++)
            {
                var a = m_Pts[i];
                var b = m_Pts[(i + 1) % m_Pts.Count];
                if (a.zone == "top_sp" || a.zone == "bot_sp")
                {
                    float nSp = a.zone == "top_sp" ? 72f : 64f;
                    float ds = (Mathf.PI * R_SP) / nSp;
                    segLens[i] = ds;
                    arcLen += ds;
                }
                else
                {
                    float ds = Mathf.Sqrt((b.x - a.x) * (b.x - a.x) + (b.y - a.y) * (b.y - a.y));
                    segLens[i] = ds;
                    nonArcLen += ds;
                }
            }

            int nEst = Mathf.Max(36, Mathf.RoundToInt((arcLen + nonArcLen) / STEP_PITCH));
            if ((nEst * LINKS_PER_STEP) % 2 != 0) nEst++;
            NumSteps = nEst;
            TotalLength = NumSteps * STEP_PITCH;
            float nonArcScale = (TotalLength - arcLen) / Mathf.Max(1e-6f, nonArcLen);

            m_Cum.Clear();
            m_Cum.Add(0f);
            for (int i = 0; i < m_Pts.Count; i++)
            {
                float ds = (m_Pts[i].zone == "top_sp" || m_Pts[i].zone == "bot_sp") ? segLens[i] : segLens[i] * nonArcScale;
                m_Cum.Add(m_Cum[m_Cum.Count - 1] + ds);
            }

            m_SDive0 = FirstS("top_dive");
            m_STopSp0 = FirstS("top_sp");
            m_SRet0 = FirstS("ret_top");
            m_SBotSp0 = FirstS("bot_sp");

            m_STopRoll0 = m_SDive0 - 0.10f;
            m_STopRoll1 = m_SRet0 + 0.45f;
            m_SBotRoll0 = m_SBotSp0 - 0.40f;
            m_SBotRollLen = (TotalLength - m_SBotRoll0) + 0.45f;
        }

        private float FirstS(string zone)
        {
            for (int i = 0; i < m_Pts.Count; i++)
                if (m_Pts[i].zone == zone) return m_Cum[i];
            return 0f;
        }

        public struct TrackSample { public float x, y, tx, ty, phi; public string zone; }

        public TrackSample SampleTrack(float rawS)
        {
            EnsureTrackComputed();
            float s = Mathf.Repeat(rawS, TotalLength);
            int lo = 0, hi = m_Pts.Count - 1;
            while (lo < hi)
            {
                int mid = (lo + hi + 1) >> 1;
                if (m_Cum[mid] <= s) lo = mid;
                else hi = mid - 1;
            }
            var a = m_Pts[lo];
            var b = m_Pts[(lo + 1) % m_Pts.Count];
            float seg = Mathf.Max(1e-6f, m_Cum[lo + 1] - m_Cum[lo]);
            float u = (s - m_Cum[lo]) / seg;
            float x = Mathf.Lerp(a.x, b.x, u);
            float y = Mathf.Lerp(a.y, b.y, u);
            float dx = b.x - a.x, dy = b.y - a.y;
            float dl = Mathf.Max(1e-6f, Mathf.Sqrt(dx * dx + dy * dy));

            float phi;
            if (s >= m_STopRoll0 && s <= m_STopRoll1)
                phi = -Mathf.PI * Smootherstep(m_STopRoll0, m_STopRoll1, s);
            else if (s > m_STopRoll1 && s < m_SBotRoll0)
                phi = -Mathf.PI;
            else if (s >= m_SBotRoll0 || s <= 0.45f)
            {
                float dsb = (s >= m_SBotRoll0) ? (s - m_SBotRoll0) : (s + TotalLength - m_SBotRoll0);
                phi = -Mathf.PI - Mathf.PI * Smootherstep(0f, m_SBotRollLen, dsb);
            }
            else phi = 0f;

            return new TrackSample { x = x, y = y, tx = dx / dl, ty = dy / dl, phi = phi, zone = a.zone };
        }

        /// <summary>
        /// Returns the exact world position of the front overhanging edge (`PinchSteelLandingLip`)
        /// in `OpenGapHazard_Root`, so Beat 7A visibly wedges Hu Tao's bare toes directly underneath the steel lip!
        /// </summary>
        public Vector3 GetOpenGapLipWorldPos()
        {
            EnsureTrackComputed();
            if (openGapRoot != null)
            {
                Transform lip = FindDeepChild(openGapRoot.transform, "PinchSteelLandingLip") ?? FindDeepChild(openGapRoot.transform, "GapWarnLip");
                if (lip != null)
                {
                    var r = lip.GetComponentInChildren<Renderer>(true);
                    if (r != null)
                        return new Vector3(r.bounds.min.x, r.bounds.min.y, r.bounds.center.z);
                    return lip.position;
                }
            }
            return new Vector3(XComb - 0.06f, H_FLOOR + 0.008f, 0f);
        }

        private static float WindowWeight(float t, float t0, float t1, float fade = 0.28f)
        {
            if (t < t0 - fade || t > t1 + fade) return 0f;
            float wIn = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - (t0 - fade)) / Mathf.Max(0.01f, fade)));
            float wOut = 1f - Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((t - t1) / Mathf.Max(0.01f, fade)));
            return wIn * wOut;
        }

        private static void ApplySelectiveMetalFlash(Material mat, Color restSteel, Color flashColor, float weight, float t, float emMult = 0.32f)
        {
            if (mat == null) return;
            float w = Mathf.Clamp01(weight);
            if (w <= 0.001f)
            {
                if (mat.HasProperty("_BaseColor")) mat.SetColor("_BaseColor", restSteel);
                if (mat.HasProperty("_EmissionColor")) mat.SetColor("_EmissionColor", Color.black);
                mat.DisableKeyword("_EMISSION");
                return;
            }
            float pulse = 0.75f + 0.25f * Mathf.Sin(t * 14f);
            float eff = w * pulse;
            // Preserve authentic metallic sheen & dark steel depth (NEVER wash out into flat matte yellow plastic!)
            if (mat.HasProperty("_BaseColor"))
                mat.SetColor("_BaseColor", Color.Lerp(restSteel, flashColor, eff * 0.62f));
            mat.EnableKeyword("_EMISSION");
            if (mat.HasProperty("_EmissionColor"))
                mat.SetColor("_EmissionColor", flashColor * (eff * emMult));
        }

        /// <summary>
        /// Keeps ALL escalator rails, wheels, chain, sprockets, and motor in 100% realistic industrial steel by default,
        /// and selectively flashes ONLY the exact mechanical component being described in `_captions.ass`!
        /// </summary>
        public void UpdateNarrationHighlights(float t)
        {
            float wBothWheels  = WindowWeight(t, 51.25f, 53.65f, 0.25f) * 0.65f;
            float wDriveWheel  = Mathf.Max(wBothWheels, WindowWeight(t, 53.85f, 55.45f, 0.22f));
            float wChain       = Mathf.Max(WindowWeight(t, 55.45f, 57.20f, 0.22f) * 0.78f, WindowWeight(t, 116.30f, 117.40f, 0.20f) * 0.65f);
            float wMotor       = WindowWeight(t, 57.30f, 60.25f, 0.25f);
            float wGuideWheel  = Mathf.Max(wBothWheels, WindowWeight(t, 60.35f, 63.75f, 0.25f));
            float wTrailerRail = Mathf.Max(WindowWeight(t, 63.85f, 71.10f, 0.25f), WindowWeight(t, 71.10f, 72.80f, 0.30f) * 0.45f);
            float wMainRail    = Mathf.Max(WindowWeight(t, 71.20f, 75.50f, 0.25f), WindowWeight(t, 117.50f, 119.40f, 0.22f) * 0.65f);
            float wSprocket    = Mathf.Max(WindowWeight(t, 79.45f, 83.75f, 0.25f), wMotor * 0.55f);

            ApplySelectiveMetalFlash(mainRailMat,    kSteelMainRail,    kFlashGold,  wMainRail,    t, 0.36f);
            ApplySelectiveMetalFlash(trailerRailMat, kSteelTrailerRail, kFlashCyan,  wTrailerRail, t, 0.38f);
            ApplySelectiveMetalFlash(driveWheelMat,  kSteelDriveWheel,  kFlashGold,  wDriveWheel,  t, 0.40f);
            ApplySelectiveMetalFlash(guideWheelMat,  kSteelGuideWheel,  kFlashCyan,  wGuideWheel,  t, 0.40f);
            ApplySelectiveMetalFlash(chainPlateMat,  kSteelChain,       kFlashGold,  wChain,       t, 0.24f);
            ApplySelectiveMetalFlash(motorMat,       kSteelMotor,       kFlashAmber, wMotor,       t, 0.34f);
            ApplySelectiveMetalFlash(sprocketMat,    kSteelSprocket,    kFlashGold,  wSprocket,    t, 0.38f);
        }

        /// <summary>Exact top tread surface height for grounding characters riding the escalator.</summary>
        public float SampleEscalatorTreadY(float x)
        {
            EnsureTrackComputed();
            if (x <= X_BOT_END) return 0f;
            if (x >= XTopStart) return H_FLOOR - STEP_CLEAR_BELOW_FLOOR;
            float u = Mathf.Clamp01((x - X_BOT_END) / Mathf.Max(0.01f, XTopStart - X_BOT_END));
            return Mathf.Lerp(0f, H_FLOOR - STEP_CLEAR_BELOW_FLOOR, u);
        }

        /// <summary>
        /// Snaps a rider onto the EXACT center X and EXACT top-tread Y (`Renderer.bounds.max.y`)
        /// of the nearest upright moving step on the upper escalator run (0.000mm floating, 0.000mm overhang!).
        /// </summary>
        public bool GetNearestUpperStepTread(float desiredX, out float stepCenterX, out float stepTopY)
        {
            stepCenterX = desiredX;
            stepTopY = SampleEscalatorTreadY(desiredX);
            if (!m_Built || m_Steps.Count == 0) return false;

            Transform best = null;
            float bestDist = float.MaxValue;
            Bounds bestBounds = default;

            for (int i = 0; i < m_Steps.Count; i++)
            {
                Transform st = m_Steps[i];
                if (st == null || !st.gameObject.activeInHierarchy) continue;
                // Keep only upright upper-run steps (rotZ near 0deg, not inverted return run near 180deg!)
                float rz = Mathf.Abs(Mathf.DeltaAngle(0f, st.localEulerAngles.z));
                if (rz > 20f) continue;

                var rends = st.GetComponentsInChildren<Renderer>(false);
                if (rends == null || rends.Length == 0) continue;
                Bounds b = rends[0].bounds;
                for (int r = 1; r < rends.Length; r++)
                    if (rends[r].enabled) b.Encapsulate(rends[r].bounds);

                // Must be on the upper visible flight (above return-run depth)
                if (b.max.y < 0.05f) continue;
                float d = Mathf.Abs(b.center.x - desiredX);
                if (d < bestDist)
                {
                    bestDist = d;
                    best = st;
                    bestBounds = b;
                }
            }

            if (best != null)
            {
                stepCenterX = bestBounds.center.x;
                stepTopY = bestBounds.max.y;
                return true;
            }
            return false;
        }

        /// <summary>
        /// Locks an escalator rider to ONE persistent moving step index so riders glide smoothly UP
        /// without ever snapping backwards between adjacent steps!
        /// </summary>
        public bool GetStepTreadByIndex(int stepIndex, out float stepCenterX, out float stepTopY)
        {
            stepCenterX = 0f;
            stepTopY = 0f;
            if (!m_Built || m_Steps.Count == 0) return false;
            int idx = ((stepIndex % m_Steps.Count) + m_Steps.Count) % m_Steps.Count;
            Transform st = m_Steps[idx];
            if (st == null || !st.gameObject.activeInHierarchy) return false;
            // Visible only while upright on the upper ascending flight (not inverted on the underside return run!)
            float rz = Mathf.Abs(Mathf.DeltaAngle(0f, st.localEulerAngles.z));
            if (rz > 16f) return false;
            var rends = st.GetComponentsInChildren<Renderer>(false);
            if (rends == null || rends.Length == 0) return false;
            Bounds b = rends[0].bounds;
            for (int r = 1; r < rends.Length; r++)
                if (rends[r].enabled) b.Encapsulate(rends[r].bounds);
            if (b.max.y < 0.12f || b.center.x < -1.85f || b.center.x > XComb - 0.10f) return false;
            stepCenterX = b.center.x;
            stepTopY = b.max.y;
            return true;
        }

        /// <summary>
        /// Returns the exact arc-length `s` on the ascending upper escalator track where x crosses `targetX`.
        /// Guarantees 0.000mm foot-to-step slip and 0.000mm arrival-time teleport across Beats 2, 7A, and 7B!
        /// </summary>
        public float GetArcLengthAtUpperX(float targetX)
        {
            EnsureTrackComputed();
            for (int i = 0; i < m_Pts.Count - 1; i++)
            {
                if (m_Cum[i] > m_STopSp0) break;
                float x0 = m_Pts[i].x, x1 = m_Pts[i + 1].x;
                if (x0 <= targetX && x1 >= targetX && x1 > x0 + 1e-5f)
                {
                    float u = (targetX - x0) / (x1 - x0);
                    return Mathf.Lerp(m_Cum[i], m_Cum[i + 1], u);
                }
            }
            return targetX <= X0 ? 0f : m_SDive0;
        }

        /// <summary>
        /// Returns the exact world tread center X and top Y of a specific step index (including during rigidStepsMode),
        /// plus its current arc-length `s` along the loop (`0 .. TotalLength`).
        /// </summary>
        public bool GetStepPoseByIndex(int stepIndex, float travelDist, out float stepCenterX, out float stepTopY, out float stepS)
        {
            stepCenterX = 0f;
            stepTopY = 0f;
            stepS = 0f;
            if (!m_Built || m_Steps.Count == 0) return false;
            int idx = ((stepIndex % m_Steps.Count) + m_Steps.Count) % m_Steps.Count;
            stepS = Mathf.Repeat(idx * STEP_PITCH + travelDist, TotalLength);
            Transform st = m_Steps[idx];
            if (st == null || !st.gameObject.activeInHierarchy) return false;
            var rends = st.GetComponentsInChildren<Renderer>(false);
            if (rends == null || rends.Length == 0) return false;
            Bounds b = rends[0].bounds;
            for (int r = 1; r < rends.Length; r++)
                if (rends[r].enabled) b.Encapsulate(rends[r].bounds);
            stepCenterX = b.center.x;
            stepTopY = b.max.y;
            return true;
        }

        /// <summary>Exact 1896 sloped rubber belt surface height matching `escalator_mech.py` line 993-1007.</summary>
        public float SampleBeltY(float x)
        {
            EnsureTrackComputed();
            float xStart = X_BOT_END - 0.35f; // -2.45m
            float xEnd = XComb + 0.02f;       // +3.625m
            if (x > xStart)
            {
                float u = Mathf.Clamp01((x - xStart) / Mathf.Max(0.01f, xEnd - xStart));
                return u * H_FLOOR + 0.012f;
            }
            if (x > xStart - 0.38f)
            {
                float u = Mathf.SmoothStep(0f, 1f, (x - (xStart - 0.38f)) / 0.14f);
                return 0.022f * u;
            }
            return 0f;
        }

        public void BuildDynamicInstances()
        {
            if (m_Built) return;
            EnsureTrackComputed();

            if (frontBalustrade != null) m_FrontBalRestPos = frontBalustrade.transform.localPosition;

            if (staticEscalatorRoot != null && stepPrefab != null)
            {
                var dynGo = new GameObject("DynamicEscalatorParts");
                dynGo.transform.SetParent(staticEscalatorRoot.transform, false);
                m_DynamicContainer = dynGo.transform;

                for (int i = 0; i < NumSteps; i++)
                {
                    var st = Instantiate(stepPrefab, m_DynamicContainer);
                    st.name = $"HQ_Step_{i:D2}";
                    st.SetActive(true);
                    m_Steps.Add(st.transform);

                    Transform cleats = FindDeepChild(st.transform, "StepCleats");
                    Transform smooth = FindDeepChild(st.transform, "StepSmooth");
                    m_StepCleats.Add(cleats != null ? cleats.gameObject : null);
                    m_StepSmooths.Add(smooth != null ? smooth.gameObject : null);
                }

                if (chainInnerPrefab != null && chainOuterPrefab != null)
                {
                    int nChain = NumSteps * LINKS_PER_STEP;
                    for (int i = 0; i < nChain; i++)
                    {
                        var pref = (i % 2 == 1) ? chainOuterPrefab : chainInnerPrefab;
                        var lf = Instantiate(pref, m_DynamicContainer);
                        lf.name = $"HQ_ChainF_{i:D3}";
                        lf.SetActive(true);
                        m_ChainF.Add(lf.transform);

                        var lb = Instantiate(pref, m_DynamicContainer);
                        lb.name = $"HQ_ChainB_{i:D3}";
                        lb.SetActive(true);
                        m_ChainB.Add(lb.transform);
                    }
                }
            }

            if (belt1896Root != null)
            {
                var bGo = new GameObject("DynamicBeltSlats");
                bGo.transform.SetParent(belt1896Root.transform, false);
                m_BeltSlatContainer = bGo.transform;
                Material slatMat = null;
                if (beltSlatPrefab == null)
                {
                    var sh = Shader.Find("Universal Render Pipeline/Lit");
                    if (sh != null)
                    {
                        slatMat = new Material(sh);
                        slatMat.SetColor("_BaseColor", new Color(0.045f, 0.048f, 0.058f, 1f));
                        slatMat.SetFloat("_Metallic", 0.08f);
                        slatMat.SetFloat("_Smoothness", 0.42f);
                    }
                }
                for (int i = 0; i < 42; i++)
                {
                    GameObject sl;
                    if (beltSlatPrefab != null)
                    {
                        sl = Instantiate(beltSlatPrefab, m_BeltSlatContainer);
                        sl.SetActive(true);
                    }
                    else
                    {
                        sl = GameObject.CreatePrimitive(PrimitiveType.Cube);
                        sl.transform.SetParent(m_BeltSlatContainer, false);
                        // Flush, low-profile ribbed rubber tread strips sitting cleanly ON the 1896 sloped conveyor belt
                        sl.transform.localScale = new Vector3(0.036f, 0.005f, 0.96f);
                        var col = sl.GetComponent<Collider>();
                        if (col != null) Destroy(col);
                        if (slatMat != null) sl.GetComponent<Renderer>().sharedMaterial = slatMat;
                    }
                    sl.name = $"HQ_BeltSlat_{i:D2}";
                    m_BeltSlats.Add(sl.transform);
                }
            }

            // Cache all 54 ordered top electric motor drive-chain links (`MotChainLink_000..053`) so the motor chain
            // physically circulates around the pinion & bull gear in exact phase lock during Beat 5 (57-60s)!
            m_MotChainLinks.Clear();
            if (staticEscalatorRoot != null)
            {
                var foundLinks = new List<Transform>();
                foreach (var tr in staticEscalatorRoot.GetComponentsInChildren<Transform>(true))
                    if (tr.name.StartsWith("MotChainLink_"))
                        foundLinks.Add(tr);
                foundLinks.Sort((a, b) => string.CompareOrdinal(a.name, b.name));
                m_MotChainLinks.AddRange(foundLinks);
                m_MotRestPos = new Vector3[m_MotChainLinks.Count];
                m_MotRestRot = new Quaternion[m_MotChainLinks.Count];
                for (int i = 0; i < m_MotChainLinks.Count; i++)
                {
                    m_MotRestPos[i] = m_MotChainLinks[i].localPosition;
                    m_MotRestRot[i] = m_MotChainLinks[i].localRotation;
                }
            }

            m_Built = true;
        }

        private static Transform FindDeepChild(Transform parent, string partialName)
        {
            foreach (Transform ch in parent)
            {
                if (ch.name.Contains(partialName)) return ch;
                var found = FindDeepChild(ch, partialName);
                if (found != null) return found;
            }
            return null;
        }

        public void Evaluate(float travelDist, bool beltMode, bool smoothSteps, bool showCombPlate, float glassPeelOpen01, bool rigidStepsMode = false, bool hideTrussSoffit = false, bool hideFrontMezz = false)
        {
            if (!m_Built) BuildDynamicInstances();

            if (belt1896Root != null) belt1896Root.SetActive(beltMode);
            if (staticEscalatorRoot != null) staticEscalatorRoot.SetActive(!beltMode);
            if (rigidStairRoot != null) rigidStairRoot.SetActive(false);

            if (pitCoverObj != null) pitCoverObj.SetActive(beltMode);
            if (combPlateRoot != null) combPlateRoot.SetActive(!beltMode && showCombPlate);
            if (openGapRoot != null) openGapRoot.SetActive(!beltMode && !showCombPlate);
            if (rigidLipObj != null) rigidLipObj.SetActive(false);

            // Clean front balustrade & front 2F mezzanine corner drop-away for unobstructed cutaway/top-landing/barefoot camera views
            // (eliminates blue glass wall/stanchions slicing through Hu Tao at 36s & 90s, Yoimiya at 77s, and top-left slab at 79-84s!)
            if (frontBalustrade != null)
            {
                float p = Mathf.Clamp01(glassPeelOpen01);
                frontBalustrade.SetActive(p < 0.35f);
                frontBalustrade.transform.localPosition = m_FrontBalRestPos + new Vector3(0f, -p * 4.5f, 0f);
            }
            if (frontMezzCornerRoot != null)
            {
                // Allow hiding ONLY 2F FrontMezzCorner_Root (e.g. Beat 2 rigid cliff) without prematurely ripping off Beat 4's escalator side panel!
                frontMezzCornerRoot.SetActive(!hideFrontMezz && glassPeelOpen01 < 0.72f);
            }
            if (trussSoffitRoot != null)
            {
                trussSoffitRoot.SetActive(!beltMode && !hideTrussSoffit);
            }

            if (beltMode)
            {
                // Animate flush dark rubber conveyor belt slats along EXACT `BeltSurface` slope (`-2.45m -> XComb+0.02m`)
                // at exact 1:1 physical `travelDist` slope speed so Hu Tao's heels ride with 0.000mm belt-to-shoe slip!
                float x0 = X_BOT_END - 0.35f;
                float x1 = XComb + 0.02f;
                float y0 = 0.012f, y1 = H_FLOOR + 0.012f;
                float beltSlopeLen = Mathf.Sqrt((x1 - x0) * (x1 - x0) + (y1 - y0) * (y1 - y0));
                float angDeg = Mathf.Atan2(y1 - y0, x1 - x0) * Mathf.Rad2Deg;
                int nSlats = m_BeltSlats.Count;
                for (int i = 0; i < nSlats; i++)
                {
                    float u = Mathf.Repeat((i / (float)Mathf.Max(1, nSlats)) + (travelDist / Mathf.Max(0.1f, beltSlopeLen)), 1f);
                    float sx = Mathf.Lerp(x0, x1, u);
                    float sy = Mathf.Lerp(y0, y1, u);
                    m_BeltSlats[i].localPosition = new Vector3(sx, sy + 0.002f, 0f);
                    m_BeltSlats[i].localRotation = Quaternion.Euler(0f, 0f, angDeg);
                }
                return;
            }

            // Spin 18T Gold sprockets, 24T Bull Gear & 12T Motor Pinion in exact phase lock!
            float spAngTopRad = (travelDist - m_STopSp0) / R_SP;
            float spAngBotRad = (travelDist - m_SBotSp0) / R_SP;
            if (mainTopShaft != null) mainTopShaft.localRotation = Quaternion.Euler(0f, 0f, -spAngTopRad * Mathf.Rad2Deg);
            if (botShaft != null) botShaft.localRotation = Quaternion.Euler(0f, 0f, -spAngBotRad * Mathf.Rad2Deg);
            if (bullGearHub != null) bullGearHub.localRotation = Quaternion.Euler(0f, 0f, -spAngTopRad * Mathf.Rad2Deg);
            if (motorPinionShaft != null) motorPinionShaft.localRotation = Quaternion.Euler(0f, 0f, -spAngTopRad * 2.0f * Mathf.Rad2Deg);

            // Circulate the 54 top electric motor drive-chain links smoothly in exact phase lock with the spinning bull gear!
            int nMot = m_MotChainLinks.Count;
            if (nMot > 2)
            {
                float motShift = (travelDist / 0.068f);
                for (int i = 0; i < nMot; i++)
                {
                    float fIdx = Mathf.Repeat(i + motShift, nMot);
                    int i0 = Mathf.FloorToInt(fIdx) % nMot;
                    int i1 = (i0 + 1) % nMot;
                    float frac = fIdx - Mathf.Floor(fIdx);
                    m_MotChainLinks[i].localPosition = Vector3.Lerp(m_MotRestPos[i0], m_MotRestPos[i1], frac);
                    m_MotChainLinks[i].localRotation = Quaternion.Slerp(m_MotRestRot[i0], m_MotRestRot[i1], frac);
                }
            }

            // Place all 44 CAD-grade steps along C2 closed loop
            for (int i = 0; i < m_Steps.Count; i++)
            {
                float s = i * STEP_PITCH + travelDist;
                var smp = SampleTrack(s);
                float sx = smp.x, sy = smp.y, rotZ = smp.phi * Mathf.Rad2Deg;
                // In Beat 2-3 (rigidStepsMode), bolted rigid stairs CANNOT flatten at the top ("so at the top they can't flatten out,
                // they just dump you over a moving cliff"): keep consecutive steps visibly stair-stepped right up to the landing lip
                // and pitch sharply nose-down over the moving cliff edge!
                if (rigidStepsMode && sy > 0.8f && sx > XSlopeEnd - 0.55f && Mathf.Abs(Mathf.DeltaAngle(0f, rotZ)) < 48f)
                {
                    float uRigid = Mathf.Clamp01((sx - (XSlopeEnd - 0.55f)) / Mathf.Max(0.25f, (XComb - 0.05f) - (XSlopeEnd - 0.55f)));
                    // Keep visible stair-stepped rise across the top landing instead of flattening into a sidewalk
                    float stepRiseBump = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01(uRigid * 1.15f)) * 0.24f;
                    // Tip sharply downward as each rigid step hits the moving cliff lip
                    float tipU = Mathf.SmoothStep(0f, 1f, Mathf.Clamp01((sx - (XComb - 0.58f)) / 0.72f));
                    sy += stepRiseBump * (1f - tipU * 0.85f);
                    rotZ -= tipU * 52f;
                }
                m_Steps[i].localPosition = new Vector3(sx, sy, 0f);
                m_Steps[i].localRotation = Quaternion.Euler(0f, 0f, rotZ);

                if (m_StepCleats[i] != null) m_StepCleats[i].SetActive(!smoothSteps);
                if (m_StepSmooths[i] != null) m_StepSmooths[i].SetActive(smoothSteps);
            }

            // Place all 132 articulated figure-8 roller chain links on z = ±0.525m
            int nChain = m_ChainF.Count;
            for (int i = 0; i < nChain; i++)
            {
                float s0 = i * CHAIN_PITCH + travelDist;
                float s1 = s0 + CHAIN_PITCH;
                var a = SampleTrack(s0);
                var b = SampleTrack(s1);
                float ang = Mathf.Atan2(b.y - a.y, b.x - a.x) * Mathf.Rad2Deg;
                Quaternion rot = Quaternion.Euler(0f, 0f, ang);

                m_ChainF[i].localPosition = new Vector3(a.x, a.y, -Y_MAIN_CHAIN);
                m_ChainF[i].localRotation = rot;
                m_ChainB[i].localPosition = new Vector3(a.x, a.y, +Y_MAIN_CHAIN);
                m_ChainB[i].localRotation = rot;
            }
        }
    }
}
