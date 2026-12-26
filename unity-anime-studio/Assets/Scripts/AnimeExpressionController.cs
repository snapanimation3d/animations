using System.Collections.Generic;
using UnityEngine;

namespace AnimeStudio
{
    /// <summary>
    /// Snappy anime facial expression animator + living eye saccade & natural blink controller.
    /// Replaces instant 1-frame binary blendshape popping with smooth 0.12s eased anime expression transitions
    /// while driving subtle living eye micro-glances (LeftEye/RightEye) so characters never look like dead-eyed statues.
    /// </summary>
    public sealed class AnimeExpressionController
    {
        private readonly Dictionary<SkinnedMeshRenderer, float[]> m_CurWeights = new Dictionary<SkinnedMeshRenderer, float[]>();
        private Transform m_LeftEye, m_RightEye;
        private Quaternion m_RestLeftEye, m_RestRightEye;
        private float m_LastT = -999f;
        private float m_Seed;

        public void Initialize(GameObject root, Animator anim, SkinnedMeshRenderer[] smrs)
        {
            m_CurWeights.Clear();
            m_Seed = root != null ? (root.GetInstanceID() & 0xFF) * 0.137f : 0f;
            if (smrs != null)
            {
                foreach (var smr in smrs)
                {
                    if (smr != null && smr.sharedMesh != null && smr.sharedMesh.blendShapeCount > 0)
                        m_CurWeights[smr] = new float[smr.sharedMesh.blendShapeCount];
                }
            }
            if (anim != null && anim.isHuman)
            {
                m_LeftEye  = anim.GetBoneTransform(HumanBodyBones.LeftEye);
                m_RightEye = anim.GetBoneTransform(HumanBodyBones.RightEye);
                if (m_LeftEye  != null) m_RestLeftEye  = m_LeftEye.localRotation;
                if (m_RightEye != null) m_RestRightEye = m_RightEye.localRotation;
            }
        }

        public void Evaluate(SkinnedMeshRenderer[] smrs, string mood, float t, float eyeLookYawDeg = 0f, float eyeLookPitchDeg = 0f, bool snapImmediate = false)
        {
            if (smrs == null) return;
            float dt = (snapImmediate || m_LastT < -100f || Mathf.Abs(t - m_LastT) > 0.35f) ? 1.0f : Mathf.Clamp(t - m_LastT, 0.005f, 0.12f);
            m_LastT = t;
            // Snappy 0.12s anime blend rate (instant settle on scene cut when dt == 1.0f!)
            float alpha = dt >= 0.99f ? 1f : (1f - Mathf.Exp(-dt / 0.065f));

            // Natural staggered human blink cycle (~3.8s + occasional quick double-blink)
            float cyc = Mathf.Repeat(t + m_Seed, 3.9f);
            float blink = 0f;
            if (cyc > 3.74f)
            {
                float u = (cyc - 3.74f) / 0.16f;
                blink = Mathf.Sin(u * Mathf.PI) * 100f;
            }
            float talk = (Mathf.Sin(t * 15f + m_Seed) * 0.5f + 0.5f) * 62f;

            foreach (var smr in smrs)
            {
                if (smr == null || smr.sharedMesh == null) continue;
                int cnt = smr.sharedMesh.blendShapeCount;
                if (cnt == 0) continue;
                if (!m_CurWeights.TryGetValue(smr, out var cur) || cur.Length != cnt)
                {
                    cur = new float[cnt];
                    m_CurWeights[smr] = cur;
                }

                // Compute target weights for this frame
                float[] tgt = new float[cnt];

                if (mood == "laugh")
                {
                    int eyeIdx = -1, relaxedIdx = -1, wink2LIdx = -1, wink2RIdx = -1, wink1LIdx = -1, wink1RIdx = -1;
                    int mouthSmileIdx = -1, mouthAaIdx = -1, browIdx = -1;
                    for (int i = 0; i < cnt; i++)
                    {
                        string n = smr.sharedMesh.GetBlendShapeName(i);
                        string low = n.ToLowerInvariant();
                        if (wink2LIdx < 0 && (n == "ウィンク２" || n == "ウィンク2" || low == "wink_" || low == "wink2" || low == "wink_2")) wink2LIdx = i;
                        if (wink2RIdx < 0 && (n == "ｳｨﾝｸ２右" || n == "ウィンク２右" || n == "ウィンク2右" || low == "wink_right" || low == "wink2_right" || low == "wink2_r" || low == "wink2right" || low == "winkright_")) wink2RIdx = i;
                        if (wink1LIdx < 0 && (n == "ウィンク" || low == "wink")) wink1LIdx = i;
                        if (wink1RIdx < 0 && (n == "ウィンク右" || low == "winkright")) wink1RIdx = i;

                        bool isOneSide = n.Contains("左") || n.Contains("右") || low.EndsWith("_l") || low.EndsWith("_r") || low.Contains("left") || low.Contains("right");
                        if (isOneSide) continue;

                        if (eyeIdx < 0 && (n == "笑い" || low == "warai" || low == "smile" || low == "happy" || low == "laugh"
                            || (low.Contains("warai") && !low.Contains("brow"))
                            || (low.Contains("happy") && !low.Contains("brow") && !low.Contains("mouth") && !low.Contains("happy1") && !low.Contains("happy2"))))
                            eyeIdx = i;
                        else if (relaxedIdx < 0 && (n == "なごみ" || low == "relaxed" || low == "nagomi"))
                            relaxedIdx = i;
                        else if (mouthSmileIdx < 0 && (n == "ワ" || low == "wa" || low == "grinning" || n == "にやり" || low == "0002_face_morph4" || low == "fac_mth_laugh1" || low == "fac_mth_aatalk"))
                            mouthSmileIdx = i;
                        else if (mouthAaIdx < 0 && (n == "あ" || low == "aa" || low == "0002_face_morph1" || low == "fac_mth_aa1"))
                            mouthAaIdx = i;
                        else if (browIdx < 0 && (n == "にこり" || low == "nikori" || low == "happy2"))
                            browIdx = i;
                    }
                    float laughPulse = 0.86f + 0.14f * Mathf.Sin(t * 14f + m_Seed);
                    // Prefer dedicated `笑い`/`happy`, then paired `wink_` + `wink2_right` (clean on Amber! NEVER use Amber's inverted `relaxed`!), then plain winks!
                    if (eyeIdx >= 0) tgt[eyeIdx] = 96f;
                    else if (wink2LIdx >= 0 && wink2RIdx >= 0) { tgt[wink2LIdx] = 96f; tgt[wink2RIdx] = 96f; }
                    else if (wink1LIdx >= 0 && wink1RIdx >= 0) { tgt[wink1LIdx] = 96f; tgt[wink1RIdx] = 96f; }
                    else if (relaxedIdx >= 0) tgt[relaxedIdx] = 80f;

                    if (mouthSmileIdx >= 0) tgt[mouthSmileIdx] = 74f * laughPulse;
                    if (mouthAaIdx >= 0) tgt[mouthAaIdx] = (mouthSmileIdx >= 0 ? 58f : 86f) * laughPulse;
                    if (browIdx >= 0) tgt[browIdx] = 68f;
                }
                else
                {
                    for (int i = 0; i < cnt; i++)
                    {
                        string n = smr.sharedMesh.GetBlendShapeName(i);
                        string low = n.ToLowerInvariant();
                        if (mood == "smile" || mood == "happy_dance")
                        {
                            // Playful occasional cute wink on Beat 8 Macarena finale!
                            bool doWink = (mood == "happy_dance") && (Mathf.Repeat(t - 116.26f, 4.8f) > 3.6f && Mathf.Repeat(t - 116.26f, 4.8f) < 4.15f);
                            if (low == "wa" || low == "grinning" || low == "yorokobi" || low == "happy1" || low == "happy2" || n == "にこり" || n == "にっこり" || n == "ワ" || low == "fac_mth_laugh1" || low == "0002_face_morph4" || low == "0002_belle_face_morph18")
                                tgt[i] = mood == "happy_dance" ? 80f : 56f;
                            else if (doWink && (low == "wink" || low == "wink_" || n == "ウィンク"))
                                tgt[i] = 92f;
                            else if (!doWink && (low == "blink" || n == "まばたき" || low == "fac_eye_close"))
                                tgt[i] = blink;
                        }
                        else if (mood == "dazed_lobby")
                        {
                            if (low == "jitoeye" || low == "mekakudown" || n.Contains("じと目"))
                                tgt[i] = 78f;
                            else if (low == "oh" || low == "n" || n.Contains("ん"))
                                tgt[i] = 32f;
                        }
                        else if (mood == "shocked" || mood == "dizzy")
                        {
                            if (low == "surprised" || low.Contains("bikkuri") || n.Contains("びっくり") || low == "fac_eye_l_open" || low == "0001_face_eye_morph7")
                                tgt[i] = 92f;
                            else if (low == "oh" || n == "お" || low == "fac_mth_oo")
                                tgt[i] = 84f;
                            else if (low == "aa" || n == "あ" || low == "0002_face_morph1" || low == "fac_mth_aa1")
                                tgt[i] = 42f;
                        }
                        else if (mood == "agony" || mood == "pain")
                        {
                            float wincePulse = 0.84f + 0.16f * Mathf.Sin(t * 20f);
                            if (low == "surprised" || low.Contains("bikkuri") || n.Contains("びっくり")) tgt[i] = 24f * wincePulse;
                            else if (low == "downmeup" || n.Contains("下眼上")) tgt[i] = 92f * wincePulse;
                            else if (low == "mekakudown" || n.Contains("眼角下")) tgt[i] = 58f;
                            else if (low == "aa" || n == "あ") tgt[i] = 84f * wincePulse;
                            else if (low == "ee" || n == "え") tgt[i] = 78f * wincePulse;
                            else if (low == "koukakudownge" || n.Contains("口角下げ")) tgt[i] = 100f;
                            else if (low == "kuchiyokohiroge" || n.Contains("口横広げ")) tgt[i] = 88f * wincePulse;
                            else if (low == "sad" || low.Contains("komaru") || low.Contains("troubl") || n.Contains("困る")) tgt[i] = 100f;
                            else if (low == "angry" || low.Contains("anger") || low.Contains("ikari") || n.Contains("怒り")) tgt[i] = 54f;
                            else if (low == "down" || low == "lower" || low == "shita" || n == "下") tgt[i] = 62f;
                        }
                        else if (mood == "worried_talk")
                        {
                            // Clear worried gasp & concerned brows across Genshin / HSR March 7th / ZZZ rigs (ZERO blank stare!)
                            if (low == "sad" || low.Contains("komaru") || low.Contains("troubl") || n == "困る" || n == "困る1") tgt[i] = 95f;
                            else if (low == "surprised" || low.Contains("bikkuri") || n.Contains("びっくり")) tgt[i] = 62f;
                            else if (low == "oh" || n == "お" || low == "fac_mth_oo") tgt[i] = Mathf.Max(68f, talk + 22f);
                            else if (low == "aa" || n == "あ" || low == "fac_mth_aa1" || low == "0002_face_morph1") tgt[i] = 28f;
                            else if (low == "blink" || n == "まばたき" || low == "fac_eye_close") tgt[i] = blink;
                        }
                        else
                        {
                            // Soft warm natural mall expression (never dead-eyed mannequin!)
                            if (low == "blink" || n == "まばたき" || low == "fac_eye_close") tgt[i] = blink;
                            else if (low == "happy2" || n == "にこり") tgt[i] = 22f;
                        }
                    }
                }

                // Smoothly blend toward target weights & push to SkinnedMeshRenderer
                for (int i = 0; i < cnt; i++)
                {
                    cur[i] = Mathf.Lerp(cur[i], tgt[i], alpha);
                    smr.SetBlendShapeWeight(i, cur[i]);
                }
            }

            // Subtle living eye-bone saccades (clamped <= 7 deg so irises NEVER clip eyelids!)
            float sacYaw   = Mathf.Clamp(eyeLookYawDeg   + (Mathf.PerlinNoise(t * 0.45f + m_Seed, 1.3f) - 0.5f) * 4.5f, -7f, 7f);
            float sacPitch = Mathf.Clamp(eyeLookPitchDeg + (Mathf.PerlinNoise(2.7f, t * 0.38f + m_Seed) - 0.5f) * 3.0f, -5f, 5f);
            Quaternion qEye = Quaternion.Euler(sacPitch, sacYaw, 0f);
            if (m_LeftEye  != null) m_LeftEye.localRotation  = m_RestLeftEye  * qEye;
            if (m_RightEye != null) m_RightEye.localRotation = m_RestRightEye * qEye;
        }
    }
}
