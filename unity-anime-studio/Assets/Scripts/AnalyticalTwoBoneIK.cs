using UnityEngine;

namespace AnimeStudio
{
    /// <summary>
    /// Clean, zero-glitch analytical Law-of-Cosines 2-Bone IK solver for Unity characters
    /// (arms for expressive hand gestures like March 7th's shocked hands-to-mouth pose,
    /// and legs for rock-solid foot-to-floor/step grounding in both playable & cinematic modes).
    /// </summary>
    public static class AnalyticalTwoBoneIK
    {
        /// <summary>
        /// Solves a 2-bone chain (upper -> mid -> tip) toward targetPos with a poleHint direction,
        /// preserving exact bone segment lengths and preventing hyperextension snaps.
        /// </summary>
        public static void SolveLimb(
            Transform upper, Transform mid, Transform tip,
            Vector3 targetPos, Vector3 poleHintWorld, float weight)
        {
            if (upper == null || mid == null || tip == null || weight <= 0.001f) return;
            weight = Mathf.Clamp01(weight);

            Vector3 aPos = upper.position;
            Vector3 bPos = mid.position;
            Vector3 cPos = tip.position;

            float lenAB = Vector3.Distance(aPos, bPos);
            float lenBC = Vector3.Distance(bPos, cPos);
            if (lenAB < 1e-4f || lenBC < 1e-4f) return;

            Vector3 curAB = (bPos - aPos).normalized;
            Vector3 curBC = (cPos - bPos).normalized;

            Vector3 toTarget = targetPos - aPos;
            float dist = toTarget.magnitude;
            if (dist < 1e-4f) return;

            // Clamp safely below full extension (0.992) so elbows/knees never lock/pop!
            float maxReach = (lenAB + lenBC) * 0.992f;
            float minReach = Mathf.Abs(lenAB - lenBC) + 0.015f;
            float clampedDist = Mathf.Clamp(dist, minReach, maxReach);
            Vector3 targetDir = toTarget / dist;

            // Law of Cosines for shoulder/hip angle alpha
            float cosAlpha = Mathf.Clamp(
                (lenAB * lenAB + clampedDist * clampedDist - lenBC * lenBC) / (2f * lenAB * clampedDist),
                -0.999f, 0.999f);
            float sinAlpha = Mathf.Sqrt(Mathf.Max(0f, 1f - cosAlpha * cosAlpha));

            // Orthogonal bend plane from pole hint
            Vector3 bendDir = poleHintWorld - aPos;
            bendDir -= Vector3.Dot(bendDir, targetDir) * targetDir;
            if (bendDir.sqrMagnitude < 1e-6f)
                bendDir = Vector3.Cross(targetDir, Vector3.up);
            if (bendDir.sqrMagnitude < 1e-6f)
                bendDir = Vector3.Cross(targetDir, Vector3.right);
            bendDir.Normalize();

            Vector3 desiredAB = (targetDir * cosAlpha + bendDir * sinAlpha).normalized;
            Vector3 desiredBPos = aPos + desiredAB * lenAB;
            Vector3 desiredTargetPos = aPos + targetDir * clampedDist;
            Vector3 desiredBC = (desiredTargetPos - desiredBPos).normalized;

            // Smoothly blend upper & mid rotations from current animated pose -> IK solution
            Quaternion dqUpper = Quaternion.FromToRotation(curAB, desiredAB);
            Quaternion solvedUpperRot = dqUpper * upper.rotation;
            upper.rotation = Quaternion.Slerp(upper.rotation, solvedUpperRot, weight);

            Vector3 newBPos = aPos + Vector3.Slerp(curAB, desiredAB, weight).normalized * lenAB;
            mid.position = newBPos;

            Vector3 curMidToTip = (tip.position - newBPos).normalized;
            if (curMidToTip.sqrMagnitude > 1e-6f)
            {
                Quaternion dqMid = Quaternion.FromToRotation(curMidToTip, desiredBC);
                Quaternion solvedMidRot = dqMid * mid.rotation;
                mid.rotation = Quaternion.Slerp(mid.rotation, solvedMidRot, weight);
            }
            tip.position = newBPos + Vector3.Slerp(curBC, desiredBC, weight).normalized * lenBC;
        }
    }
}
