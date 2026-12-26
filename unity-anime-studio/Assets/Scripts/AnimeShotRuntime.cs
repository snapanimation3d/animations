using System;
using System.Diagnostics;
using System.IO;
using UnityEngine;
using UnityEngine.Rendering;
using Debug = UnityEngine.Debug;

namespace AnimeStudio
{
    /// <summary>
    /// Deterministic Play-Mode orchestrator: runs MMD Bullet physics warmup, plays optional gentle
    /// showcase choreography + AnimeExpressionDriver + FaceShadowDriver, drives wallpaper-grade
    /// cinematic camera orbit/dolly/focus, captures exact PNG frames, and cleanly exits Unity.
    /// </summary>
    public sealed class AnimeShotRuntime : MonoBehaviour
    {
        public string framesDirectory;
        public string shotName = "poc_shot";
        public int width = 1080;
        public int height = 1920;
        public int fps = 30;
        public float durationSeconds = 5.0f;
        public int warmupFrames = 60;
        public bool autoQuitOnFinish = true;
        public bool hasAnimationClip = false;

        public Transform characterRoot;
        public Transform headTarget;
        public Camera renderCamera;
        public Light keyLight;
        public AnimeExpressionDriver expressionDriver;
        public FaceShadowDriver faceShadowDriver;
        public VrmaHumanoidRetargeter vrmaRetargeter;

        [Header("Cinematic Camera")]
        public float startDistance = 2.65f;
        public float endDistance = 1.72f;
        public float startAngleDeg = -22f;
        public float endAngleDeg = 18f;
        public float startHeightOffset = -0.18f;
        public float endHeightOffset = 0.04f;
        public float lookHeightOffset = -0.22f;
        public float startFov = 32f;
        public float endFov = 28f;
        public float dutchRollDeg = 2.2f;

        [Header("Hero Showcase Sway (drives live hair/tail/cloth physics!)")]
        public float showcaseTurnDeg = 24f;
        public float showcaseSwayMeters = 0.08f;
        public bool rotateKeyLightSlightly = true;

        private RenderTexture m_RT;
        private Texture2D m_ReadTex;
        private int m_TotalFrames;
        private int m_CurrentFrame = -1;
        private int m_WarmupRemaining;
        private bool m_Finished;
        private Vector3 m_CharBasePos;
        private Quaternion m_CharBaseRot;
        private Quaternion m_KeyLightBaseRot;
        private Stopwatch m_RenderWatch = new Stopwatch();
        private double m_TotalCaptureMs;

        private void Awake()
        {
            Application.runInBackground = true;
            QualitySettings.vSyncCount = 0;
            Time.captureFramerate = fps;
            m_TotalFrames = Mathf.Max(1, Mathf.RoundToInt(durationSeconds * fps));
            m_WarmupRemaining = Mathf.Max(0, warmupFrames);

            if (!string.IsNullOrEmpty(framesDirectory))
            {
                Directory.CreateDirectory(framesDirectory);
            }

            if (characterRoot != null)
            {
                m_CharBasePos = characterRoot.position;
                m_CharBaseRot = characterRoot.rotation;
            }
            if (keyLight != null)
            {
                m_KeyLightBaseRot = keyLight.transform.rotation;
            }

            if (renderCamera == null) renderCamera = Camera.main;

            // Create clean non-MSAA ARGB32 output RenderTexture for deterministic GPU readback.
            // URP renders internally in full HDR FP16 + 4x MSAA + Bloom + ACES + Bokeh DOF and blits
            // the final tonemapped image cleanly here (avoids D3D11 MSAA staging ReadPixels stalls/TDR!).
            var desc = new RenderTextureDescriptor(width, height, RenderTextureFormat.ARGB32, 24)
            {
                msaaSamples = 1,
                useMipMap = false,
                autoGenerateMips = false,
                sRGB = true
            };
            m_RT = new RenderTexture(desc);
            m_RT.Create();
            m_ReadTex = new Texture2D(width, height, TextureFormat.RGB24, false, false);
            // Disable automatic per-frame rendering so Play Mode doesn't double-render into m_RT
            // or stall the hidden -batchmode swapchain; LateUpdate invokes renderCamera.Render() explicitly.
            renderCamera.enabled = false;
            renderCamera.targetTexture = m_RT;

            if (expressionDriver != null)
            {
                expressionDriver.Initialize();
                if (vrmaRetargeter != null && vrmaRetargeter.vrmaPrefab != null)
                {
                    // Let VRMA control torso/head naturally while expressionDriver drives blinks & smiles!
                    expressionDriver.enableBreathing = false;
                    expressionDriver.enableSubtleSway = false;
                }
            }
            if (vrmaRetargeter != null && vrmaRetargeter.vrmaPrefab != null)
            {
                vrmaRetargeter.Initialize();
                hasAnimationClip = vrmaRetargeter.IsReady;
                if (hasAnimationClip) vrmaRetargeter.SampleAt(0f);
            }

            // Tiny 256x256 prewarm render so GPU shaders compile cleanly in <0.5s well under Windows TDR!
            var warmRT = new RenderTexture(256, 256, 24, RenderTextureFormat.ARGB32);
            warmRT.Create();
            renderCamera.targetTexture = warmRT;
            UpdateCamera(0f);
            renderCamera.Render();
            renderCamera.targetTexture = m_RT;
            warmRT.Release();
            Destroy(warmRT);

            Debug.Log($"[AnimeShotRuntime] Starting {shotName}: {width}x{height} @ {fps}fps, {m_TotalFrames} frames, warmup={m_WarmupRemaining}");
        }

        private void Update()
        {
            if (m_Finished) return;
            float dt = 1f / Mathf.Max(1, fps);
            if (hasAnimationClip && vrmaRetargeter != null)
            {
                // Sample VRMA in Update() so MMDPhysicsManager (Bullet 2.75) reacts naturally to the pose!
                float animTime = (m_WarmupRemaining > 0) ? 0f : Mathf.Max(0f, (m_CurrentFrame + 1) * dt);
                vrmaRetargeter.SampleAt(animTime);
            }
        }

        private void LateUpdate()
        {
            if (m_Finished) return;

            float dt = 1f / Mathf.Max(1, fps);

            if (m_WarmupRemaining > 0)
            {
                float wuT = (warmupFrames - m_WarmupRemaining) * dt;
                if (expressionDriver != null) expressionDriver.Step(dt, wuT);
                if (faceShadowDriver != null) faceShadowDriver.PushBasis();
                UpdateCamera(0f);
                m_WarmupRemaining--;
                if (m_WarmupRemaining == 0)
                {
                    m_RenderWatch.Start();
                    Debug.Log("[AnimeShotRuntime] Physics warmup complete — beginning capture!");
                }
                return;
            }

            m_CurrentFrame++;
            if (m_CurrentFrame >= m_TotalFrames)
            {
                Finish();
                return;
            }

            float u = (m_TotalFrames > 1) ? (float)m_CurrentFrame / (m_TotalFrames - 1) : 0f;
            float t = m_CurrentFrame * dt;

            // Graceful showcase body drift & turn only if no VRMA mocap clip is active
            if (characterRoot != null && !hasAnimationClip)
            {
                float turn = Mathf.Sin(u * Mathf.PI * 2f) * showcaseTurnDeg;
                float swayX = Mathf.Sin(u * Mathf.PI * 2f) * showcaseSwayMeters;
                float bobY = Mathf.Sin(u * Mathf.PI * 4f) * 0.012f;
                characterRoot.position = m_CharBasePos + new Vector3(swayX, bobY, 0f);
                characterRoot.rotation = m_CharBaseRot * Quaternion.Euler(0f, turn, 0f);
            }

            // Smooth 3/4 sunset key-light sweep so SDF face shadow sweeps cleanly across cheek!
            if (rotateKeyLightSlightly && keyLight != null)
            {
                float lightSweep = Mathf.Lerp(-22f, 34f, SmoothEase(u));
                keyLight.transform.rotation = m_KeyLightBaseRot * Quaternion.Euler(0f, lightSweep, 0f);
            }

            if (expressionDriver != null) expressionDriver.Step(dt, t);
            if (faceShadowDriver != null) faceShadowDriver.PushBasis();

            UpdateCamera(u);

            // Render & save frame from already-bound non-MSAA ARGB32 targetTexture
            var capSw = Stopwatch.StartNew();
            renderCamera.targetTexture = m_RT;
            renderCamera.Render();

            var prevActive = RenderTexture.active;
            RenderTexture.active = m_RT;
            m_ReadTex.ReadPixels(new Rect(0, 0, width, height), 0, 0, false);
            m_ReadTex.Apply(false, false);
            RenderTexture.active = prevActive;

            byte[] png = ImageConversion.EncodeToPNG(m_ReadTex);
            string outPath = Path.Combine(framesDirectory, $"frame_{m_CurrentFrame:D05}.png");
            File.WriteAllBytes(outPath, png);
            capSw.Stop();
            m_TotalCaptureMs += capSw.Elapsed.TotalMilliseconds;

            if (m_CurrentFrame % 15 == 0 || m_CurrentFrame == m_TotalFrames - 1)
            {
                Debug.Log($"[AnimeShotRuntime] Frame {m_CurrentFrame + 1}/{m_TotalFrames} ({capSw.Elapsed.TotalMilliseconds:F1} ms)");
            }
        }

        private void UpdateCamera(float u)
        {
            if (renderCamera == null) return;
            float e = SmoothEase(u);

            Vector3 anchor = (headTarget != null) ? headTarget.position : (characterRoot != null ? characterRoot.position + Vector3.up * 1.38f : Vector3.up * 1.38f);
            Vector3 lookPos = anchor + new Vector3(0f, Mathf.Lerp(lookHeightOffset, lookHeightOffset * 0.35f, e), 0f);

            float dist = Mathf.Lerp(startDistance, endDistance, e);
            float yaw = Mathf.Lerp(startAngleDeg, endAngleDeg, e) * Mathf.Deg2Rad;
            float camY = anchor.y + Mathf.Lerp(startHeightOffset, endHeightOffset, e);

            // Character faces local +Z or -Z; we place camera on the front hemisphere determined at setup
            Vector3 camFront = (characterRoot != null) ? (m_CharBaseRot * Vector3.forward) : Vector3.forward;
            Vector3 camRight = Vector3.Cross(Vector3.up, camFront).normalized;
            if (camRight.sqrMagnitude < 0.01f) camRight = Vector3.right;

            Vector3 dir = (camFront * Mathf.Cos(yaw) + camRight * Mathf.Sin(yaw)).normalized;
            Vector3 camPos = new Vector3(anchor.x, camY, anchor.z) + dir * dist;

            renderCamera.transform.position = camPos;
            renderCamera.transform.LookAt(lookPos, Vector3.up);
            float roll = Mathf.Sin(u * Mathf.PI) * dutchRollDeg;
            renderCamera.transform.Rotate(0f, 0f, roll, Space.Self);
            renderCamera.fieldOfView = Mathf.Lerp(startFov, endFov, e);
        }

        private static float SmoothEase(float x)
        {
            x = Mathf.Clamp01(x);
            return x * x * (3f - 2f * x);
        }

        private void Finish()
        {
            m_Finished = true;
            m_RenderWatch.Stop();
            double avgMs = m_TotalCaptureMs / Mathf.Max(1, m_TotalFrames);
            double wallSec = m_RenderWatch.Elapsed.TotalSeconds;
            Debug.Log($"[AnimeShotRuntime] DONE {shotName}: {m_TotalFrames} frames in {wallSec:F2}s wall ({avgMs:F1} ms/frame capture+PNG)");

            string statsPath = Path.Combine(framesDirectory, "render_stats.json");
            var ic = System.Globalization.CultureInfo.InvariantCulture;
            string statsJson = "{"
                + $"\"shot\":\"{shotName}\","
                + $"\"width\":{width},"
                + $"\"height\":{height},"
                + $"\"fps\":{fps},"
                + $"\"frames\":{m_TotalFrames},"
                + "\"wall_seconds\":" + wallSec.ToString("F3", ic) + ","
                + "\"avg_capture_ms\":" + avgMs.ToString("F2", ic)
                + "}";
            File.WriteAllText(statsPath, statsJson);

            if (m_RT != null) { m_RT.Release(); Destroy(m_RT); }
            if (m_ReadTex != null) { Destroy(m_ReadTex); }

            if (autoQuitOnFinish)
            {
#if UNITY_EDITOR
                UnityEditor.EditorApplication.Exit(0);
#else
                Application.Quit(0);
#endif
            }
        }
    }
}
