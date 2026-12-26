using UnityEngine;
using UniVRM10;

namespace AnimeStudio
{
    /// <summary>
    /// Deterministically retargets any UniVRM .vrma motion clip onto any Humanoid PMX character
    /// using Unity's HumanPoseHandler so arms, hands, torso, and head move with fluid human mocap
    /// while UnityMMDTools Bullet 2.75 physics drives hair, sleeves, kimono, and fox tails live.
    /// </summary>
    [DefaultExecutionOrder(-50)]
    public sealed class VrmaHumanoidRetargeter : MonoBehaviour
    {
        public GameObject vrmaPrefab;
        public float startTimeOffset = 0.4f;
        public float speed = 1.0f;
        public bool lockRootXZ = true;

        private GameObject m_VrmaInstance;
        private Animation m_VrmaAnim;
        private AnimationState m_AnimState;
        private HumanPoseHandler m_SrcHandler;
        private HumanPoseHandler m_DstHandler;
        private HumanPose m_Pose;
        private Vector3 m_BaseRootPos;
        private bool m_Ready;

        public bool IsReady => m_Ready;

        public void Initialize()
        {
            if (m_Ready || vrmaPrefab == null) return;

            var dstAnim = GetComponent<Animator>();
            if (dstAnim == null || dstAnim.avatar == null || !dstAnim.avatar.isHuman)
            {
                Debug.LogWarning("[VrmaHumanoidRetargeter] Target character has no Humanoid Avatar; skipping VRMA.");
                return;
            }
            dstAnim.enabled = false; // We write HumanPose directly every step

            m_VrmaInstance = Instantiate(vrmaPrefab, Vector3.zero, Quaternion.identity);
            m_VrmaInstance.name = "VrmaSourceRig";

            var vrmaComp = m_VrmaInstance.GetComponent<Vrm10AnimationInstance>();
            if (vrmaComp != null && vrmaComp.BoxMan != null)
            {
                vrmaComp.ShowBoxMan(false);
            }
            foreach (var r in m_VrmaInstance.GetComponentsInChildren<Renderer>(true))
            {
                r.enabled = false;
            }

            var srcAnimator = m_VrmaInstance.GetComponent<Animator>();
            m_VrmaAnim = m_VrmaInstance.GetComponent<Animation>();
            if (srcAnimator == null || srcAnimator.avatar == null || m_VrmaAnim == null || m_VrmaAnim.clip == null)
            {
                Debug.LogWarning("[VrmaHumanoidRetargeter] VRMA asset missing Animator/Avatar/AnimationClip.");
                return;
            }
            srcAnimator.enabled = false;

            m_VrmaAnim.playAutomatically = false;
            m_VrmaAnim.wrapMode = WrapMode.Loop;
            m_VrmaAnim.Play(m_VrmaAnim.clip.name);
            m_AnimState = m_VrmaAnim[m_VrmaAnim.clip.name];
            m_AnimState.enabled = true;
            m_AnimState.weight = 1f;
            m_AnimState.speed = 0f; // Manual deterministic sampling

            m_SrcHandler = new HumanPoseHandler(srcAnimator.avatar, m_VrmaInstance.transform);
            m_DstHandler = new HumanPoseHandler(dstAnim.avatar, transform);
            m_BaseRootPos = transform.position;
            m_Ready = true;

            Debug.Log($"[VrmaHumanoidRetargeter] Bound '{vrmaPrefab.name}' (clip='{m_VrmaAnim.clip.name}', len={m_VrmaAnim.clip.length:F2}s) -> '{name}'");
        }

        public void SampleAt(float timeSeconds)
        {
            if (!m_Ready) return;
            float len = Mathf.Max(0.01f, m_AnimState.length);
            float t = (startTimeOffset + timeSeconds * speed) % len;
            if (t < 0f) t += len;

            m_AnimState.time = t;
            m_VrmaAnim.Sample();

            m_SrcHandler.GetHumanPose(ref m_Pose);
            if (lockRootXZ)
            {
                // Keep character centered nicely on stage while preserving subtle vertical weight shift
                m_Pose.bodyPosition.x = 0f;
                m_Pose.bodyPosition.z = 0f;
            }
            m_DstHandler.SetHumanPose(ref m_Pose);
            transform.position = m_BaseRootPos;
        }

        private void OnDestroy()
        {
            m_SrcHandler?.Dispose();
            m_DstHandler?.Dispose();
            if (m_VrmaInstance != null) Destroy(m_VrmaInstance);
        }
    }
}
