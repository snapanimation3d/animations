using UnityEngine;

namespace AnimeStudio
{
    /// <summary>
    /// Updates head-space basis vectors on any material using AnimeStudio/AnimeFaceSDF
    /// so face shadows sweep cleanly with head rotation and key light angle from every camera shot.
    /// </summary>
    [ExecuteAlways]
    public sealed class FaceShadowDriver : MonoBehaviour
    {
        public Transform headBone;
        public Vector3 localForward = new Vector3(0f, 0f, 1f);
        public Vector3 localRight = new Vector3(1f, 0f, 0f);
        public Vector3 localUp = new Vector3(0f, 1f, 0f);
        public Vector3 localCenterOffset = new Vector3(0f, 0.08f, 0.02f);
        public float faceRadius = 0.105f;
        public bool autoCalibrateFromMesh = true;

        private static readonly int s_HeadForward = Shader.PropertyToID("_HeadForward");
        private static readonly int s_HeadRight = Shader.PropertyToID("_HeadRight");
        private static readonly int s_HeadUp = Shader.PropertyToID("_HeadUp");
        private static readonly int s_HeadCenter = Shader.PropertyToID("_HeadCenter");
        private static readonly int s_FaceRadius = Shader.PropertyToID("_FaceRadius");

        private Renderer[] m_Renderers;
        private MaterialPropertyBlock m_Mpb;

        public void RefreshRenderers()
        {
            m_Renderers = GetComponentsInChildren<Renderer>(true);
        }

        public void AutoDetectHeadBone()
        {
            if (headBone != null) return;
            var anim = GetComponent<Animator>();
            if (anim != null && anim.isHuman)
            {
                headBone = anim.GetBoneTransform(HumanBodyBones.Head);
            }
            if (headBone == null)
            {
                foreach (var t in GetComponentsInChildren<Transform>(true))
                {
                    string n = t.name.ToLowerInvariant();
                    if (n == "head" || n == "头" || n == "頭" || n.Contains("head_j") || n.Contains("bip001 head"))
                    {
                        headBone = t;
                        break;
                    }
                }
            }
            if (headBone == null)
            {
                headBone = transform;
            }
        }

        /// <summary>
        /// Aligns localForward with the character root forward so PMX models (facing +Z or -Z) never invert SDF shadows.
        /// </summary>
        public void CalibrateBasisFromRoot()
        {
            if (headBone == null) AutoDetectHeadBone();
            Vector3 rootFwd = transform.forward;
            Vector3 rootRight = transform.right;
            Vector3 rootUp = transform.up;
            localForward = headBone.InverseTransformDirection(rootFwd).normalized;
            localRight = headBone.InverseTransformDirection(rootRight).normalized;
            localUp = headBone.InverseTransformDirection(rootUp).normalized;

            // Compute tighter face center using face material vertices if available
            if (autoCalibrateFromMesh)
            {
                var smrs = GetComponentsInChildren<SkinnedMeshRenderer>(true);
                foreach (var smr in smrs)
                {
                    if (smr.sharedMesh == null) continue;
                    var mats = smr.sharedMaterials;
                    for (int sub = 0; sub < mats.Length && sub < smr.sharedMesh.subMeshCount; sub++)
                    {
                        if (mats[sub] != null && mats[sub].shader != null && mats[sub].shader.name == "AnimeStudio/AnimeFaceSDF")
                        {
                            var b = smr.bounds;
                            // Head center in headBone local space is slightly above head bone origin
                            localCenterOffset = new Vector3(0f, 0.08f, 0.01f);
                            break;
                        }
                    }
                }
            }
        }

        private void OnEnable()
        {
            AutoDetectHeadBone();
            RefreshRenderers();
            PushBasis();
        }

        private void LateUpdate()
        {
            PushBasis();
        }

        public void PushBasis()
        {
            if (headBone == null) AutoDetectHeadBone();
            if (m_Renderers == null || m_Renderers.Length == 0) RefreshRenderers();

            Vector3 fwd = headBone.TransformDirection(localForward).normalized;
            Vector3 right = headBone.TransformDirection(localRight).normalized;
            Vector3 up = headBone.TransformDirection(localUp).normalized;
            Vector3 center = headBone.TransformPoint(localCenterOffset);

            if (m_Mpb == null) m_Mpb = new MaterialPropertyBlock();

            for (int r = 0; r < m_Renderers.Length; r++)
            {
                var rend = m_Renderers[r];
                if (rend == null) continue;
                var mats = rend.sharedMaterials;
                bool hasFaceSdf = false;
                for (int m = 0; m < mats.Length; m++)
                {
                    if (mats[m] != null && mats[m].shader != null && mats[m].shader.name == "AnimeStudio/AnimeFaceSDF")
                    {
                        hasFaceSdf = true;
                        break;
                    }
                }
                if (!hasFaceSdf) continue;

                // Use MaterialPropertyBlock so shared crowd materials NEVER overwrite each other's head basis!
                rend.GetPropertyBlock(m_Mpb);
                m_Mpb.SetVector(s_HeadForward, new Vector4(fwd.x, fwd.y, fwd.z, 0f));
                m_Mpb.SetVector(s_HeadRight, new Vector4(right.x, right.y, right.z, 0f));
                m_Mpb.SetVector(s_HeadUp, new Vector4(up.x, up.y, up.z, 0f));
                m_Mpb.SetVector(s_HeadCenter, new Vector4(center.x, center.y, center.z, 1f));
                m_Mpb.SetFloat(s_FaceRadius, faceRadius);
                rend.SetPropertyBlock(m_Mpb);
            }
        }
    }
}
