using System;
using System.Collections.Generic;
using UnityEngine;

namespace AnimeStudio.Core
{
    /// <summary>
    /// Reusable character bone/hair/grounding/lip-sync utilities for both cinematics and gameplay.
    /// Zero dependency on episode-specific frame numbers or file paths.
    /// </summary>
    public static class CharacterRigUtils
    {
        private static readonly string[] DefaultMouthMorphKeys = { "あ", "い", "う", "え", "お", "ワ", "あ２", "お1", "お2" };

        /// <summary>
        /// Grounds a lying/falling character cleanly onto floorY by lowering all bones if the
        /// lowest body contact bone floats above floorY + tolerance.
        /// </summary>
        public static void GroundCharacterToFloor(
            Transform[] bones, List<int> contactBoneIndices, float floorY,
            float tolerance = 0.022f, float maxLiftCheck = 0.40f, float maxDrop = 0.16f, float blend = 1f)
        {
            if (bones == null || contactBoneIndices == null || contactBoneIndices.Count == 0 || blend <= 0.001f) return;
            float minBodyY = 999f;
            for (int i = 0; i < contactBoneIndices.Count; i++)
            {
                var bt = bones[contactBoneIndices[i]];
                if (bt != null && bt.position.y < minBodyY) minBodyY = bt.position.y;
            }
            if (minBodyY > floorY + tolerance && minBodyY < floorY + maxLiftCheck)
            {
                float dyDrop = -Mathf.Clamp(minBodyY - (floorY + tolerance * 0.8f), 0f, maxDrop) * blend;
                // Shift ONLY the root bone (`bones[0]`) so child transforms move once cleanly (zero hierarchy compounding!)
                if (bones[0] != null) bones[0].position += new Vector3(0f, dyDrop, 0f);
            }
        }

        /// <summary>
        /// Locks a character's vertical root height cleanly onto targetY (e.g. flat escalator cleat surface).
        /// </summary>
        public static void LockCharacterRootY(Transform[] bones, float currentRootY, float targetY, float maxDelta = 0.08f, float blend = 1f)
        {
            if (bones == null || blend <= 0.001f) return;
            float dyFix = (targetY - currentRootY) * blend;
            if (Mathf.Abs(dyFix) > 0.0001f && Mathf.Abs(dyFix) < maxDelta)
            {
                // Shift ONLY the root bone (`bones[0]`) so child transforms move once cleanly (zero hierarchy compounding!)
                if (bones[0] != null) bones[0].position += new Vector3(0f, dyFix, 0f);
            }
        }

        /// <summary>
        /// Clamps runaway hat tassel or pendant bones within maxDist of the head anchor.
        /// </summary>
        public static void ClampBonesToAnchor(Transform[] bones, Transform anchor, List<int> boneIndices, float maxDist)
        {
            if (bones == null || anchor == null || boneIndices == null) return;
            Vector3 hp = anchor.position;
            for (int i = 0; i < boneIndices.Count; i++)
            {
                var tb = bones[boneIndices[i]];
                if (tb == null) continue;
                Vector3 off = tb.position - hp;
                if (off.magnitude > maxDist)
                    tb.position = hp + off.normalized * maxDist;
            }
        }

        /// <summary>
        /// Captures head-relative local transforms for a list of hair bones so they can be blended
        /// seamlessly across scene cuts without wide-apart pop-in.
        /// </summary>
        public static void CaptureHeadRelativePose(
            Transform head, Transform[] bones, List<int> indices,
            out Dictionary<int, Vector3> localPos, out Dictionary<int, Quaternion> localRot)
        {
            localPos = new Dictionary<int, Vector3>();
            localRot = new Dictionary<int, Quaternion>();
            if (head == null || bones == null || indices == null) return;
            Quaternion invH = Quaternion.Inverse(head.rotation);
            for (int i = 0; i < indices.Count; i++)
            {
                int bi = indices[i];
                if (bi >= 0 && bi < bones.Length && bones[bi] != null)
                {
                    localPos[bi] = invH * (bones[bi].position - head.position);
                    localRot[bi] = invH * bones[bi].rotation;
                }
            }
        }

        /// <summary>
        /// Blends a list of hair bones toward a previously captured head-relative pose.
        /// </summary>
        public static void BlendHeadRelativePose(
            Transform head, Transform[] bones,
            Dictionary<int, Vector3> localPos, Dictionary<int, Quaternion> localRot, float weight)
        {
            if (head == null || bones == null || localPos == null || weight <= 0.001f) return;
            foreach (var kv in localPos)
            {
                int bi = kv.Key;
                if (bi < 0 || bi >= bones.Length || bones[bi] == null) continue;
                var bt = bones[bi];
                Vector3 targetP = head.position + head.rotation * kv.Value;
                Quaternion targetR = head.rotation * localRot[bi];
                bt.SetPositionAndRotation(Vector3.Lerp(bt.position, targetP, weight), Quaternion.Slerp(bt.rotation, targetR, weight));
            }
        }

        /// <summary>
        /// Relaxes stiff horizontal/diagonal twin-tail hair chains naturally downward by gravity
        /// when sitting or standing upright, keeping tips safely above floorY.
        /// </summary>
        public static void RelaxHorizontalTwinTails(List<Transform[]> chains, float defaultFloorY)
        {
            if (chains == null) return;
            for (int ci = 0; ci < chains.Count; ci++)
            {
                var ch = chains[ci];
                if (ch.Length < 3) continue;
                Vector3 rootPos = ch[0].position;
                float localFloor = (rootPos.y < 2.2f) ? 0.0f : defaultFloorY;
                if (rootPos.y < localFloor + 0.52f) continue;

                Vector3 seg0 = ch[Math.Min(3, ch.Length - 1)].position - rootPos;
                if (seg0.sqrMagnitude < 1e-6f) continue;
                Vector3 dir0 = seg0.normalized;
                bool isShortChain = ch.Length <= 7;
                if (dir0.y <= (isShortChain ? -0.78f : -0.35f)) continue;

                Vector3 horiz = new Vector3(dir0.x, 0f, dir0.z);
                if (horiz.sqrMagnitude > 1e-5f) horiz.Normalize();
                else horiz = Vector3.back;

                Vector3 prevPos = rootPos;
                for (int i = 0; i < ch.Length - 1; i++)
                {
                    float segLen = Vector3.Distance(ch[i].position, ch[i + 1].position);
                    if (segLen < 1e-4f) segLen = 0.055f;
                    float u = i / (float)(ch.Length - 1);
                    Vector3 curDir = (ch[i + 1].position - ch[i].position).normalized;
                    Vector3 gravDir = (Vector3.down * (0.88f + 0.12f * u) + horiz * (0.28f * (1f - u * 0.7f))).normalized;
                    float hAbove = prevPos.y - localFloor;
                    if (hAbove < 0.14f)
                    {
                        float flW = Mathf.Clamp01((0.14f - hAbove) / 0.10f);
                        gravDir = Vector3.Slerp(gravDir, (horiz + Vector3.down * 0.06f).normalized, flW);
                    }
                    Quaternion deltaRot = Quaternion.FromToRotation(curDir, gravDir);
                    ch[i].SetPositionAndRotation(prevPos, deltaRot * ch[i].rotation);
                    Vector3 nextPos = prevPos + gravDir * segLen;
                    if (nextPos.y < localFloor + 0.035f) nextPos.y = localFloor + 0.035f;
                    prevPos = nextPos;
                }
                ch[ch.Length - 1].position = prevPos;
            }
        }

        /// <summary>
        /// Clears un-synced baked mouth morphs and drives `あ`/`お` strictly from real audio RMS openness [0..1].
        /// Keeps characters cleanly silent when no audio is playing.
        /// </summary>
        public static void ApplyAudioLipSync(SkinnedMeshRenderer primarySmr, SkinnedMeshRenderer secondarySmr, float mouthOpen01)
        {
            if (primarySmr == null || primarySmr.sharedMesh == null) return;
            var sm = primarySmr.sharedMesh;
            for (int i = 0; i < DefaultMouthMorphKeys.Length; i++)
            {
                int bi = sm.GetBlendShapeIndex(DefaultMouthMorphKeys[i]);
                if (bi >= 0)
                {
                    primarySmr.SetBlendShapeWeight(bi, 0f);
                    if (secondarySmr != null) secondarySmr.SetBlendShapeWeight(bi, 0f);
                }
            }
            if (mouthOpen01 > 0.02f)
            {
                int iA = sm.GetBlendShapeIndex("あ");
                int iO = sm.GetBlendShapeIndex("お");
                if (iA >= 0)
                {
                    float wA = Mathf.Clamp(mouthOpen01 * 86f, 0f, 95f);
                    primarySmr.SetBlendShapeWeight(iA, wA);
                    if (secondarySmr != null) secondarySmr.SetBlendShapeWeight(iA, wA);
                }
                if (iO >= 0)
                {
                    float wO = Mathf.Clamp(mouthOpen01 * 26f, 0f, 35f);
                    primarySmr.SetBlendShapeWeight(iO, wO);
                    if (secondarySmr != null) secondarySmr.SetBlendShapeWeight(iO, wO);
                }
            }
        }
    }
}
