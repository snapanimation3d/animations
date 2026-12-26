using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace AnimeStudio
{
    /// <summary>
    /// Ultra-fast, zero-dependency optical mocap playback & pose blending for UnityMMDTools Humanoid rigs.
    /// Plays real human optical mocap clips (Bandai-Namco, CMU, VRMA, generated physics falls/hops) exported
    /// cleanly into Unity left-handed bone-local quaternions, plus natural relaxed finger curl so hands
    /// never look splayed flat like T-pose mannequins.
    /// </summary>
    public static class Ep2MocapPlayer
    {
        [Serializable]
        private class MocapBank
        {
            public int fps;
            public string[] bones;
            public ClipEntry[] clips;
        }

        [Serializable]
        private class ClipEntry
        {
            public string name;
            public float duration;
            public int frameCount;
            public float[] y;
            public float[] hy;
            public float[] qFlat;
        }

        public struct SampledPose
        {
            public float groundLiftY;
            public float hipDeltaY;
            public Quaternion[] rotations;
        }

        private static MocapBank s_Bank;
        private static Dictionary<string, ClipEntry> s_ClipMap;
        private static HumanBodyBones[] s_HumanBones;
        private static int s_BoneCount;

        private static readonly HumanBodyBones[] s_UpperBodyMask =
        {
            HumanBodyBones.Spine, HumanBodyBones.Chest, HumanBodyBones.Neck, HumanBodyBones.Head,
            HumanBodyBones.LeftShoulder, HumanBodyBones.LeftUpperArm, HumanBodyBones.LeftLowerArm, HumanBodyBones.LeftHand,
            HumanBodyBones.RightShoulder, HumanBodyBones.RightUpperArm, HumanBodyBones.RightLowerArm, HumanBodyBones.RightHand,
        };

        private static readonly HashSet<int> s_UpperIndices = new HashSet<int>();

        public static bool EnsureLoaded(string bankJsonPath = null)
        {
            if (s_Bank != null && s_ClipMap != null) return true;
            if (string.IsNullOrEmpty(bankJsonPath))
                bankJsonPath = Path.Combine(Application.dataPath, "StudioAssets/ep2_hq/ep2_mocap_bank.json");
            if (!File.Exists(bankJsonPath))
            {
                Debug.LogError($"[Ep2MocapPlayer] Missing mocap bank: {bankJsonPath}");
                return false;
            }
            string raw = File.ReadAllText(bankJsonPath);
            s_Bank = JsonUtility.FromJson<MocapBank>(raw);
            if (s_Bank == null || s_Bank.bones == null || s_Bank.clips == null)
            {
                Debug.LogError("[Ep2MocapPlayer] Failed to parse mocap bank JSON.");
                return false;
            }

            s_BoneCount = s_Bank.bones.Length;
            s_HumanBones = new HumanBodyBones[s_BoneCount];
            s_UpperIndices.Clear();
            var upperSet = new HashSet<HumanBodyBones>(s_UpperBodyMask);

            for (int i = 0; i < s_BoneCount; i++)
            {
                if (Enum.TryParse(s_Bank.bones[i], out HumanBodyBones hb))
                {
                    s_HumanBones[i] = hb;
                    if (upperSet.Contains(hb)) s_UpperIndices.Add(i);
                }
                else
                {
                    s_HumanBones[i] = HumanBodyBones.LastBone;
                }
            }

            s_ClipMap = new Dictionary<string, ClipEntry>(StringComparer.OrdinalIgnoreCase);
            foreach (var c in s_Bank.clips)
                s_ClipMap[c.name] = c;

            Debug.Log($"[Ep2MocapPlayer] Loaded {s_ClipMap.Count} real optical mocap clips ({s_BoneCount} Humanoid bones @ {s_Bank.fps}fps).");
            return true;
        }

        public static int BoneCount => s_BoneCount;
        public static HumanBodyBones GetBoneEnum(int idx) => s_HumanBones[idx];

        public static float GetClipDuration(string clipName)
        {
            if (!EnsureLoaded() || !s_ClipMap.TryGetValue(clipName, out var c)) return 1f;
            return c.duration;
        }

        public static SampledPose Sample(string clipName, float timeSeconds, bool loop = true)
        {
            EnsureLoaded();
            var pose = new SampledPose
            {
                groundLiftY = 0f,
                hipDeltaY = 0f,
                rotations = new Quaternion[s_BoneCount],
            };
            for (int i = 0; i < s_BoneCount; i++) pose.rotations[i] = Quaternion.identity;

            if (s_ClipMap == null || !s_ClipMap.TryGetValue(clipName, out var c) || c.frameCount < 1)
                return pose;

            float dur = Mathf.Max(0.001f, c.duration);
            float t = loop ? Mathf.Repeat(Mathf.Max(0f, timeSeconds), dur) : Mathf.Clamp(timeSeconds, 0f, dur);
            SampleRaw(c, t, ref pose);

            // Seamless crossfade wrap over final 0.35s of looping clips -> 0.0deg jump at clip boundary!
            if (loop && dur > 0.8f)
            {
                float fadeWin = Mathf.Min(0.35f, dur * 0.18f);
                if (t > dur - fadeWin)
                {
                    float w = Mathf.SmoothStep(0f, 1f, (t - (dur - fadeWin)) / fadeWin);
                    var startPose = new SampledPose { rotations = new Quaternion[s_BoneCount] };
                    SampleRaw(c, 0f, ref startPose);
                    pose.groundLiftY = Mathf.Lerp(pose.groundLiftY, startPose.groundLiftY, w);
                    pose.hipDeltaY = Mathf.Lerp(pose.hipDeltaY, startPose.hipDeltaY, w);
                    for (int b = 0; b < s_BoneCount; b++)
                        pose.rotations[b] = Quaternion.Slerp(pose.rotations[b], startPose.rotations[b], w);
                }
            }
            return pose;
        }

        private static void SampleRaw(ClipEntry c, float t, ref SampledPose pose)
        {
            float fi = t * s_Bank.fps;
            int i0 = Mathf.Clamp(Mathf.FloorToInt(fi), 0, c.frameCount - 1);
            int i1 = Mathf.Clamp(i0 + 1, 0, c.frameCount - 1);
            float frac = Mathf.Clamp01(fi - i0);

            pose.groundLiftY = Mathf.Lerp(c.y[i0], c.y[i1], frac);
            pose.hipDeltaY = Mathf.Lerp(c.hy[i0], c.hy[i1], frac);

            int stride = s_BoneCount * 4;
            int off0 = i0 * stride;
            int off1 = i1 * stride;
            for (int b = 0; b < s_BoneCount; b++)
            {
                int k0 = off0 + b * 4;
                int k1 = off1 + b * 4;
                var q0 = new Quaternion(c.qFlat[k0], c.qFlat[k0 + 1], c.qFlat[k0 + 2], c.qFlat[k0 + 3]);
                var q1 = new Quaternion(c.qFlat[k1], c.qFlat[k1 + 1], c.qFlat[k1 + 2], c.qFlat[k1 + 3]);
                pose.rotations[b] = Quaternion.Slerp(q0, q1, frac);
            }
        }

        public static SampledPose Blend(SampledPose a, SampledPose b, float w)
        {
            w = Mathf.Clamp01(w);
            var res = new SampledPose
            {
                groundLiftY = Mathf.Lerp(a.groundLiftY, b.groundLiftY, w),
                hipDeltaY = Mathf.Lerp(a.hipDeltaY, b.hipDeltaY, w),
                rotations = new Quaternion[s_BoneCount],
            };
            for (int i = 0; i < s_BoneCount; i++)
                res.rotations[i] = Quaternion.Slerp(a.rotations[i], b.rotations[i], w);
            return res;
        }

        public static SampledPose LayerUpperBody(SampledPose basePose, SampledPose upperPose, float w)
        {
            w = Mathf.Clamp01(w);
            var res = new SampledPose
            {
                groundLiftY = basePose.groundLiftY,
                hipDeltaY = basePose.hipDeltaY,
                rotations = new Quaternion[s_BoneCount],
            };
            for (int i = 0; i < s_BoneCount; i++)
            {
                res.rotations[i] = s_UpperIndices.Contains(i)
                    ? Quaternion.Slerp(basePose.rotations[i], upperPose.rotations[i], w)
                    : basePose.rotations[i];
            }
            return res;
        }

        /// <summary>
        /// Apply a sampled optical mocap pose to a rig's Humanoid bone array (cached once at startup),
        /// plus natural relaxed finger curling so hands look alive and expressive.
        /// </summary>
        public static void ApplyToRig(
            Transform[] mappedBones,
            Quaternion[] restLocalRots,
            Transform[] leftFingers,
            Quaternion[] restLeftFingers,
            Transform[] rightFingers,
            Quaternion[] restRightFingers,
            SampledPose pose,
            float fingerCurlDeg = 22f)
        {
            if (mappedBones == null || pose.rotations == null) return;
            int n = Mathf.Min(mappedBones.Length, pose.rotations.Length);
            for (int i = 0; i < n; i++)
            {
                Transform tr = mappedBones[i];
                if (tr == null) continue;
                tr.localRotation = restLocalRots[i] * pose.rotations[i];
            }

            // Natural relaxed finger curl RELATIVE to each model's own PMX rest finger rotations (ZERO twisted/broken hands on NPCs!)
            if (leftFingers != null)
            {
                Quaternion qL = Quaternion.Euler(0f, 0f, fingerCurlDeg * 0.72f);
                for (int i = 0; i < leftFingers.Length; i++)
                {
                    if (leftFingers[i] == null) continue;
                    Quaternion rest = (restLeftFingers != null && i < restLeftFingers.Length) ? restLeftFingers[i] : Quaternion.identity;
                    leftFingers[i].localRotation = rest * qL;
                }
            }
            if (rightFingers != null)
            {
                Quaternion qR = Quaternion.Euler(0f, 0f, -fingerCurlDeg * 0.72f);
                for (int i = 0; i < rightFingers.Length; i++)
                {
                    if (rightFingers[i] == null) continue;
                    Quaternion rest = (restRightFingers != null && i < restRightFingers.Length) ? restRightFingers[i] : Quaternion.identity;
                    rightFingers[i].localRotation = rest * qR;
                }
            }
        }
    }
}
