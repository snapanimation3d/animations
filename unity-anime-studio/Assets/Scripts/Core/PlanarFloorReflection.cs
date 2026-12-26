using System;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace AnimeStudio.Core
{
    /// <summary>
    /// Self-contained real-time Planar Floor Reflection module.
    /// Works seamlessly in both:
    ///   - Cinematics: locked to ScenarioConfig floor-plane cut ranges (zero mid-shot lighting snaps)
    ///   - Gameplay: smoothly tracks the active player/explorer camera elevation
    /// </summary>
    public sealed class PlanarFloorReflection : IDisposable
    {
        private const int PlanarFloorLayer = 8;

        private readonly Camera m_SourceCam;
        private readonly Camera m_ReflCam;
        private readonly RenderTexture m_ReflRT;
        private readonly int m_Width;
        private readonly int m_Height;
        private bool m_Disposed;

        public PlanarFloorReflection(Camera sourceCam, int width, int height)
        {
            m_SourceCam = sourceCam;
            m_Width = width;
            m_Height = height;

            var rgo = new GameObject("PlanarFloorReflectionCam");
            m_ReflCam = rgo.AddComponent<Camera>();
            m_ReflCam.enabled = false;
            if (sourceCam != null) m_ReflCam.CopyFrom(sourceCam);
            m_ReflCam.cullingMask = ~(1 << PlanarFloorLayer);
            m_ReflCam.allowHDR = true;
            m_ReflCam.allowMSAA = true;

            var rData = rgo.AddComponent<UniversalAdditionalCameraData>();
            rData.renderPostProcessing = false;
            rData.renderShadows = false;
            rData.antialiasing = AntialiasingMode.None;

            int rw = Mathf.Max(360, (int)(width * 0.6f));
            int rh = Mathf.Max(640, (int)(height * 0.6f));
            m_ReflRT = new RenderTexture(rw, rh, 16, RenderTextureFormat.DefaultHDR, RenderTextureReadWrite.Linear)
            {
                antiAliasing = 2,
                useMipMap = true,
                autoGenerateMips = true,
                anisoLevel = 8,
                filterMode = FilterMode.Trilinear,
                wrapMode = TextureWrapMode.Clamp,
            };
            m_ReflRT.Create();
            m_ReflCam.targetTexture = m_ReflRT;

            RenderPipelineManager.beginCameraRendering += OnBeginCameraRendering;
            RenderPipelineManager.endCameraRendering += OnEndCameraRendering;
        }

        private void OnBeginCameraRendering(ScriptableRenderContext ctx, Camera cam)
        {
            if (cam == m_ReflCam) GL.invertCulling = true;
        }

        private void OnEndCameraRendering(ScriptableRenderContext ctx, Camera cam)
        {
            if (cam == m_ReflCam) GL.invertCulling = false;
        }

        public void Render(float planeY)
        {
            if (m_Disposed || m_ReflCam == null || m_ReflRT == null || m_SourceCam == null)
            {
                Shader.SetGlobalFloat("_PlanarReflectionEnabled", 0f);
                return;
            }
            float camY = m_SourceCam.transform.position.y;
            if (camY < planeY + 0.03f)
            {
                Shader.SetGlobalFloat("_PlanarReflectionEnabled", 0f);
                return;
            }

            Matrix4x4 reflMat = Matrix4x4.identity;
            reflMat.m11 = -1f;
            reflMat.m13 = 2f * planeY;

            float aspect = m_Width / (float)Mathf.Max(1, m_Height);
            m_ReflCam.fieldOfView = m_SourceCam.fieldOfView;
            m_ReflCam.aspect = aspect;
            m_ReflCam.nearClipPlane = m_SourceCam.nearClipPlane;
            m_ReflCam.farClipPlane = m_SourceCam.farClipPlane;
            m_ReflCam.backgroundColor = m_SourceCam.backgroundColor;

            Vector3 p = m_SourceCam.transform.position;
            m_ReflCam.transform.position = new Vector3(p.x, 2f * planeY - p.y, p.z);
            m_ReflCam.worldToCameraMatrix = m_SourceCam.worldToCameraMatrix * reflMat;

            Vector3 cPos = m_ReflCam.worldToCameraMatrix.MultiplyPoint(new Vector3(0f, planeY + 0.01f, 0f));
            Vector3 cNorm = m_ReflCam.worldToCameraMatrix.MultiplyVector(Vector3.up).normalized;
            Vector3 testAbove = m_ReflCam.worldToCameraMatrix.MultiplyPoint(new Vector3(p.x, planeY + 2.0f, p.z));
            if (Vector3.Dot(testAbove - cPos, cNorm) < 0f) cNorm = -cNorm;

            Vector4 clipPlane = new Vector4(cNorm.x, cNorm.y, cNorm.z, -Vector3.Dot(cPos, cNorm));
            Matrix4x4 proj = Matrix4x4.Perspective(m_SourceCam.fieldOfView, aspect, m_SourceCam.nearClipPlane, m_SourceCam.farClipPlane);
            m_ReflCam.projectionMatrix = CalculateObliqueProjection(proj, clipPlane);

            Shader.SetGlobalFloat("_PlanarReflectionEnabled", 0f);
            m_ReflCam.Render();
            Shader.SetGlobalTexture("_PlanarReflectionTex", m_ReflRT);
            Shader.SetGlobalFloat("_PlanarFloorY", planeY);
            Shader.SetGlobalFloat("_PlanarReflectionEnabled", 1f);
        }

        private static Matrix4x4 CalculateObliqueProjection(Matrix4x4 projection, Vector4 clipPlane)
        {
            Vector4 q = projection.inverse * new Vector4(Mathf.Sign(clipPlane.x), Mathf.Sign(clipPlane.y), 1.0f, 1.0f);
            Vector4 c = clipPlane * (2.0f / Vector4.Dot(clipPlane, q));
            projection[2] = c.x - projection[3];
            projection[6] = c.y - projection[7];
            projection[10] = c.z - projection[11];
            projection[14] = c.w - projection[15];
            return projection;
        }

        public void Dispose()
        {
            if (m_Disposed) return;
            m_Disposed = true;
            RenderPipelineManager.beginCameraRendering -= OnBeginCameraRendering;
            RenderPipelineManager.endCameraRendering -= OnEndCameraRendering;
            if (m_ReflRT != null) { m_ReflRT.Release(); UnityEngine.Object.Destroy(m_ReflRT); }
            if (m_ReflCam != null) UnityEngine.Object.Destroy(m_ReflCam.gameObject);
        }
    }
}
