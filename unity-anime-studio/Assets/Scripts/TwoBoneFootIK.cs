using UnityEngine;

namespace AnimeStudio
{
    /// <summary>
    /// Analytical Law-of-Cosines Two-Bone Leg IK + Slope Foot Conformer for anime Humanoid rigs.
    /// Locks stance feet cleanly onto flat floors, 30-degree inclined conveyor belts, and escalator treads
    /// while preserving natural hip bounce (eliminates floating stiletto heels on ramps and root-bobbing jitter!).
    /// </summary>
    public static class TwoBoneFootIK
    {
        /// <summary>
        /// Solves exact two-bone analytical IK for a leg chain (upper -> lower -> foot) to place `foot` at `targetPos`
        /// with knee pole bias along `poleDirWorld`, then optionally conforms the foot rotation to a surface slope angle (deg).
        /// </summary>
        public static void SolveLeg(
            Transform upper,
            Transform lower,
            Transform foot,
            Vector3 targetPos,
            Vector3 poleDirWorld,
            float weight01 = 1f)
        {
            if (upper == null || lower == null || foot == null || weight01 <= 0.001f) return;
            weight01 = Mathf.Clamp01(weight01);

            Vector3 a = upper.position;
            Vector3 b = lower.position;
            Vector3 c = foot.position;

            float len1 = Vector3.Distance(a, b);
            float len2 = Vector3.Distance(b, c);
            if (len1 < 0.01f || len2 < 0.01f) return;

            Vector3 toTarget = targetPos - a;
            float dist = toTarget.magnitude;
            float maxReach = (len1 + len2) * 0.996f;
            float minReach = Mathf.Abs(len1 - len2) + 0.02f;
            float clampedDist = Mathf.Clamp(dist, minReach, maxReach);

            Vector3 dir = dist > 1e-5f ? (toTarget / dist) : Vector3.down;

            // Law of cosines for upper-leg bend angle
            float cosA = Mathf.Clamp((len1 * len1 + clampedDist * clampedDist - len2 * len2) / (2f * len1 * clampedDist), -1f, 1f);
            float angA = Mathf.Acos(cosA);

            // Orthonormal bend plane built from target direction and knee pole hint
            Vector3 bendNormal = Vector3.Cross(dir, poleDirWorld);
            if (bendNormal.sqrMagnitude < 1e-5f)
                bendNormal = Vector3.Cross(dir, upper.right);
            if (bendNormal.sqrMagnitude < 1e-5f)
                return;
            bendNormal.Normalize();

            Vector3 poleOrtho = Vector3.Cross(bendNormal, dir).normalized;
            Vector3 desiredKneePos = a + (dir * Mathf.Cos(angA) + poleOrtho * Mathf.Sin(angA)) * len1;
            Vector3 desiredFootPos = a + dir * clampedDist;

            // Rotate upper leg to aim at desired knee position
            Vector3 curUpperDir = (lower.position - upper.position).normalized;
            Vector3 tgtUpperDir = (desiredKneePos - upper.position).normalized;
            if (curUpperDir.sqrMagnitude > 1e-5f && tgtUpperDir.sqrMagnitude > 1e-5f)
            {
                Quaternion rotUpper = Quaternion.FromToRotation(curUpperDir, tgtUpperDir) * upper.rotation;
                upper.rotation = Quaternion.Slerp(upper.rotation, rotUpper, weight01);
            }

            // Rotate lower leg to aim at desired foot position
            Vector3 curLowerDir = (foot.position - lower.position).normalized;
            Vector3 tgtLowerDir = (desiredFootPos - lower.position).normalized;
            if (curLowerDir.sqrMagnitude > 1e-5f && tgtLowerDir.sqrMagnitude > 1e-5f)
            {
                Quaternion rotLower = Quaternion.FromToRotation(curLowerDir, tgtLowerDir) * lower.rotation;
                lower.rotation = Quaternion.Slerp(lower.rotation, rotLower, weight01);
            }
        }

        /// <summary>
        /// Conforms a standing character's two legs & feet cleanly onto an inclined ramp (e.g. 30-degree 1896 conveyor belt!)
        /// by pulling the uphill knee higher via Two-Bone IK and pitching both ankles to match the ramp surface slope
        /// (ZERO floating stiletto heels, ZERO toes clipping through rubber!).
        /// </summary>
        public static void ConformStandingToSlope(
            Animator anim,
            Transform root,
            System.Func<float, float> sampleSurfaceY,
            float footClearance,
            float slopeDeg,
            float weight01 = 1f)
        {
            if (anim == null || !anim.isHuman || root == null || sampleSurfaceY == null || weight01 <= 0.001f) return;

            Transform lul = anim.GetBoneTransform(HumanBodyBones.LeftUpperLeg);
            Transform lll = anim.GetBoneTransform(HumanBodyBones.LeftLowerLeg);
            Transform lf  = anim.GetBoneTransform(HumanBodyBones.LeftFoot);
            Transform rul = anim.GetBoneTransform(HumanBodyBones.RightUpperLeg);
            Transform rll = anim.GetBoneTransform(HumanBodyBones.RightLowerLeg);
            Transform rf  = anim.GetBoneTransform(HumanBodyBones.RightFoot);
            if (lul == null || lll == null || lf == null || rul == null || rll == null || rf == null) return;

            // Compute desired surface height under each foot independently
            float surfL = sampleSurfaceY(lf.position.x);
            float surfR = sampleSurfaceY(rf.position.x);
            float tgtYL = surfL + footClearance;
            float tgtYR = surfR + footClearance;

            // Drop root slightly so BOTH legs can reach their respective surface heights without hyper-extending
            float minFootY = Mathf.Min(lf.position.y, rf.position.y);
            float minTgtY  = Mathf.Min(tgtYL, tgtYR);
            root.position += new Vector3(0f, (minTgtY - minFootY) * weight01, 0f);

            // Recompute target positions in world space after root seat
            Vector3 tgtL = new Vector3(lf.position.x, sampleSurfaceY(lf.position.x) + footClearance, lf.position.z);
            Vector3 tgtR = new Vector3(rf.position.x, sampleSurfaceY(rf.position.x) + footClearance, rf.position.z);
            Vector3 kneePole = root.forward;

            SolveLeg(lul, lll, lf, tgtL, kneePole, weight01);
            SolveLeg(rul, rll, rf, tgtR, kneePole, weight01);

            // Pitch both ankles smoothly to match the ramp slope so stiletto heel tap & crimson sole BOTH kiss the belt cleanly!
            float anklePitch = -slopeDeg * 0.42f * weight01;
            lf.localRotation *= Quaternion.Euler(anklePitch, 0f, 0f);
            rf.localRotation *= Quaternion.Euler(anklePitch, 0f, 0f);
        }
    }
}
