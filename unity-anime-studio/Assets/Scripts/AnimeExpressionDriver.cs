using System;
using System.Collections.Generic;
using UnityEngine;

namespace AnimeStudio
{
    /// <summary>
    /// Drives natural anime blinks, soft smile expressions, subtle breathing, and lively head micro-motion
    /// directly on PMX/VRM SkinnedMeshRenderer blendshapes so characters never look frozen or robotic.
    /// </summary>
    public sealed class AnimeExpressionDriver : MonoBehaviour
    {
        public float baseSmileWeight = 42f;
        public float blinkIntervalMin = 2.6f;
        public float blinkIntervalMax = 4.8f;
        public float blinkDuration = 0.14f;
        public bool enableBreathing = true;
        public bool enableSubtleSway = true;

        private struct ShapeBinding
        {
            public SkinnedMeshRenderer smr;
            public int index;
        }

        private readonly List<ShapeBinding> m_BlinkShapes = new List<ShapeBinding>();
        private readonly List<ShapeBinding> m_SmileShapes = new List<ShapeBinding>();
        private readonly List<ShapeBinding> m_MouthOpenShapes = new List<ShapeBinding>();
        private readonly List<ShapeBinding> m_BrowUpShapes = new List<ShapeBinding>();

        private Transform m_ChestBone;
        private Transform m_NeckBone;
        private Transform m_HeadBone;
        private Quaternion m_ChestRest;
        private Quaternion m_NeckRest;
        private Quaternion m_HeadRest;

        private float m_SimTime;
        private float m_NextBlinkTime = 1.6f;
        private float m_BlinkStart = -10f;
        private System.Random m_Rng = new System.Random(2028);

        public void Initialize()
        {
            m_BlinkShapes.Clear();
            m_SmileShapes.Clear();
            m_MouthOpenShapes.Clear();
            m_BrowUpShapes.Clear();

            string[] blinkExact = { "まばたき", "眨眼", "blink", "mabataki", "eye_close" };
            string[] mouthSmileKeys = { "口角上げ", "にやり", "にっこり", "微笑", "koukaku", "niyari", "nikkori", "smile" };
            string[] openKeys = { "あ", "a", "mouth_a", "ワ", "wa" };
            string[] browKeys = { "にこり", "困る", "上", "brow_up" };

            foreach (var smr in GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                var mesh = smr.sharedMesh;
                if (mesh == null) continue;
                int count = mesh.blendShapeCount;
                for (int i = 0; i < count; i++)
                {
                    string raw = mesh.GetBlendShapeName(i);
                    string low = raw.ToLowerInvariant();
                    var b = new ShapeBinding { smr = smr, index = i };

                    if (MatchesExact(raw, low, blinkExact))
                    {
                        m_BlinkShapes.Add(b);
                    }
                    else if (!low.Contains("left") && !low.Contains("right") && !raw.Contains("左") && !raw.Contains("右")
                             && !low.Contains("wink") && !raw.Contains("ウィンク") && !low.Contains("2"))
                    {
                        if (ContainsAny(raw, low, new[] { "まばたき", "眨眼", "blink", "mabataki" }))
                            m_BlinkShapes.Add(b);
                    }

                    // Strictly prefer mouth-corner smile shapes so sparkling anime eyes stay wide open!
                    if (ContainsAny(raw, low, mouthSmileKeys)
                        && !raw.Contains("左") && !raw.Contains("右") && !raw.Contains("目")
                        && !low.Contains("eye") && !low.Contains("2") && !low.Contains("3") && !raw.Contains("２") && !raw.Contains("３"))
                    {
                        m_SmileShapes.Add(b);
                    }

                    if (MatchesExact(raw, low, openKeys))
                        m_MouthOpenShapes.Add(b);

                    if (MatchesExact(raw, low, browKeys))
                        m_BrowUpShapes.Add(b);
                }
            }

            // Cache torso/head bones for gentle idle breathing & living micro-sway
            var anim = GetComponent<Animator>();
            if (anim != null && anim.isHuman)
            {
                m_ChestBone = anim.GetBoneTransform(HumanBodyBones.Chest) ?? anim.GetBoneTransform(HumanBodyBones.Spine);
                m_NeckBone = anim.GetBoneTransform(HumanBodyBones.Neck);
                m_HeadBone = anim.GetBoneTransform(HumanBodyBones.Head);
            }
            if (m_ChestBone != null) m_ChestRest = m_ChestBone.localRotation;
            if (m_NeckBone != null) m_NeckRest = m_NeckBone.localRotation;
            if (m_HeadBone != null) m_HeadRest = m_HeadBone.localRotation;

            Debug.Log($"[AnimeExpressionDriver] Bound blink={m_BlinkShapes.Count}, smile={m_SmileShapes.Count}, mouthOpen={m_MouthOpenShapes.Count}, brow={m_BrowUpShapes.Count}");
        }

        private static bool MatchesExact(string raw, string low, string[] candidates)
        {
            foreach (var c in candidates)
            {
                if (raw.Equals(c, StringComparison.OrdinalIgnoreCase) || low == c.ToLowerInvariant())
                    return true;
            }
            return false;
        }

        private static bool ContainsAny(string raw, string low, string[] candidates)
        {
            foreach (var c in candidates)
            {
                if (raw.Contains(c) || low.Contains(c.ToLowerInvariant()))
                    return true;
            }
            return false;
        }

        public void Step(float dt, float t)
        {
            m_SimTime = t;

            // Natural blink cycle
            if (m_SimTime >= m_NextBlinkTime)
            {
                m_BlinkStart = m_SimTime;
                float span = blinkIntervalMax - blinkIntervalMin;
                m_NextBlinkTime = m_SimTime + blinkIntervalMin + (float)m_Rng.NextDouble() * span;
            }

            float blinkW = 0f;
            float elapsed = m_SimTime - m_BlinkStart;
            if (elapsed >= 0f && elapsed < blinkDuration)
            {
                float u = elapsed / blinkDuration;
                // Crisp fast close, slightly gentler open
                blinkW = (u < 0.4f) ? Mathf.SmoothStep(0f, 100f, u / 0.4f) : Mathf.SmoothStep(100f, 0f, (u - 0.4f) / 0.6f);
            }

            SetWeight(m_BlinkShapes, blinkW);

            // Living gentle smile breathing
            float smilePulse = baseSmileWeight + Mathf.Sin(m_SimTime * 0.9f) * 8f;
            // Limit to first 1-2 mouth smile targets so eyes don't over-squint
            for (int i = 0; i < Mathf.Min(2, m_SmileShapes.Count); i++)
            {
                var s = m_SmileShapes[i];
                if (s.smr != null) s.smr.SetBlendShapeWeight(s.index, Mathf.Clamp(smilePulse, 0f, 70f));
            }

            // Tiny natural parted smile beat mid-shot
            float partW = Mathf.Clamp01(Mathf.Sin(m_SimTime * 0.7f - 0.6f)) * 14f;
            if (m_MouthOpenShapes.Count > 0)
            {
                var m = m_MouthOpenShapes[0];
                if (m.smr != null) m.smr.SetBlendShapeWeight(m.index, partW);
            }

            // Subtle breathing and graceful sway only when no overriding Animator is playing hard
            if (enableBreathing && m_ChestBone != null)
            {
                float breath = Mathf.Sin(m_SimTime * 1.55f);
                m_ChestBone.localRotation = m_ChestRest * Quaternion.Euler(breath * 1.15f, Mathf.Sin(m_SimTime * 0.55f) * 1.4f, 0f);
            }
            if (enableSubtleSway && m_HeadBone != null)
            {
                float yaw = Mathf.Sin(m_SimTime * 0.62f) * 4.5f;
                float pitch = Mathf.Sin(m_SimTime * 0.95f + 0.5f) * 2.0f - 1.5f;
                float roll = Mathf.Sin(m_SimTime * 0.48f) * 2.6f;
                m_HeadBone.localRotation = m_HeadRest * Quaternion.Euler(pitch, yaw, roll);
            }
        }

        private static void SetWeight(List<ShapeBinding> list, float w)
        {
            for (int i = 0; i < list.Count; i++)
            {
                var b = list[i];
                if (b.smr != null) b.smr.SetBlendShapeWeight(b.index, w);
            }
        }
    }
}
