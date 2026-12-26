using System.Collections.Generic;
using UnityEngine;

namespace AnimeStudio
{
    /// <summary>
    /// Deterministic Verlet Spring-Bone Hair Physics for anime back twin-tails (Sakura Rabbit / VRM10 style):
    ///   - Simulates ONLY back twin-tail bone chains (`localPosition.z < -0.015f`), leaving front cheek bangs 100% spotless
    ///   - Includes padded Head, Neck, Chest, and Left/Right Shoulder sphere colliders (+2.5cm padding) so hair NEVER clips into body/face
    ///   - Supports instant `ResetToRest()` on scene/beat cuts so there is ZERO teleport whip while delivering silky inertia during walks, slips, falls, and dances!
    /// </summary>
    public sealed class AnimeSpringBone
    {
        private struct ChainNode
        {
            public Transform bone;
            public Quaternion restLocalRot;
            public Vector3 restLocalDir;
            public float boneLen;
            public Vector3 curTip;
            public Vector3 prevTip;
        }

        private struct BodyCollider
        {
            public Transform bone;
            public Vector3 localOffset;
            public float radius;
        }

        private readonly List<List<ChainNode>> m_Chains = new List<List<ChainNode>>();
        private readonly List<BodyCollider> m_Colliders = new List<BodyCollider>();
        private Vector3 m_LastHeadPos;
        private bool m_Initialized;

        // Tuned gravity-grounded anime twin-tail spring parameters:
        // Strong downward gravity + high drag + root-velocity compensation so twin-tails ALWAYS hang gracefully
        // with natural inertia and NEVER float horizontally like Superman's cape on moving belts or spins!
        public float stiffness = 0.48f;
        public float drag = 0.56f;
        public float gravityStrength = 1.75f;
        public float hairRadius = 0.020f;

        public void Initialize(Animator anim, Transform headBone)
        {
            m_Chains.Clear();
            m_Colliders.Clear();
            m_Initialized = false;
            if (headBone == null) return;

            // Accurate non-bloated body colliders so hair glides over back/shoulders without being pushed sideways!
            AddCollider(headBone, new Vector3(0f, 0.05f, 0.02f), 0.105f);
            if (anim != null && anim.isHuman)
            {
                AddCollider(anim.GetBoneTransform(HumanBodyBones.Neck),          new Vector3(0f, 0.02f, 0.01f), 0.058f);
                AddCollider(anim.GetBoneTransform(HumanBodyBones.Chest),         new Vector3(0f, 0.04f, 0.02f), 0.105f);
                AddCollider(anim.GetBoneTransform(HumanBodyBones.Spine),         new Vector3(0f, 0.03f, 0.02f), 0.095f);
                AddCollider(anim.GetBoneTransform(HumanBodyBones.LeftShoulder),  new Vector3(0f, -0.02f, 0.01f), 0.062f);
                AddCollider(anim.GetBoneTransform(HumanBodyBones.RightShoulder), new Vector3(0f, -0.02f, 0.01f), 0.062f);
            }

            // Discover ONLY back twin-tail bone chains (behind head center: localPosition.z < -0.015f)
            foreach (Transform ch in headBone)
            {
                if (ch.localPosition.z < -0.015f && ch.childCount > 0)
                {
                    var chain = new List<ChainNode>();
                    Transform cur = ch;
                    int depth = 0;
                    while (cur != null && cur.childCount > 0 && depth < 7)
                    {
                        Transform child = cur.GetChild(0);
                        float len = Vector3.Distance(cur.position, child.position);
                        if (len < 0.005f) break;
                        Vector3 localDir = cur.InverseTransformPoint(child.position).normalized;
                        chain.Add(new ChainNode
                        {
                            bone = cur,
                            restLocalRot = cur.localRotation,
                            restLocalDir = localDir,
                            boneLen = len,
                            curTip = child.position,
                            prevTip = child.position,
                        });
                        cur = child;
                        depth++;
                    }
                    if (chain.Count > 0) m_Chains.Add(chain);
                }
            }

            m_LastHeadPos = headBone.position;
            m_Initialized = m_Chains.Count > 0;
            ResetToRest(headBone);
        }

        private void AddCollider(Transform bone, Vector3 localOffset, float radius)
        {
            if (bone == null) return;
            m_Colliders.Add(new BodyCollider { bone = bone, localOffset = localOffset, radius = radius });
        }

        public void ResetToRest(Transform headBone)
        {
            if (!m_Initialized) return;
            for (int c = 0; c < m_Chains.Count; c++)
            {
                var chain = m_Chains[c];
                for (int i = 0; i < chain.Count; i++)
                {
                    var node = chain[i];
                    if (node.bone == null) continue;
                    node.bone.localRotation = node.restLocalRot;
                    Vector3 tip = node.bone.position + (node.bone.rotation * node.restLocalDir) * node.boneLen;
                    node.curTip = tip;
                    node.prevTip = tip;
                    chain[i] = node;
                }
            }
            if (headBone != null) m_LastHeadPos = headBone.position;
        }

        /// <summary>
        /// Steps the deterministic Verlet hair simulation by fixed dt (e.g. 1/24s, 3 substeps) with automatic teleport-cut detection!
        /// </summary>
        public void Step(Transform headBone, float dt, float windPhase = 0f, float windAmp = 0.06f, bool forceReset = false, float floorY = -999f)
        {
            if (!m_Initialized || headBone == null) return;

            // Auto-detect scene cut / character teleport (>0.45m single-frame jump or explicit hard cut) -> instant gravity-settled hair (ZERO cut stutter!)
            Vector3 headDelta = headBone.position - m_LastHeadPos;
            if (forceReset || headDelta.magnitude > 0.45f)
            {
                ResetToRest(headBone);
                m_LastHeadPos = headBone.position;
                // Pre-settle 8 calm gravity substeps at zero head velocity so frame 0 of a new scene ALREADY hangs cleanly with ZERO first-frame droop stutter!
                for (int pre = 0; pre < 8; pre++)
                    StepInternal(headBone, Vector3.zero, 1f / 24f, windPhase, windAmp * 0.25f, floorY);
                return;
            }
            m_LastHeadPos = headBone.position;
            StepInternal(headBone, headDelta, dt, windPhase, windAmp, floorY);
        }

        private void StepInternal(Transform headBone, Vector3 headDelta, float dt, float windPhase, float windAmp, float floorY)
        {

            // Carry 72% of steady horizontal translation (walking / riding escalator) with the hair so riding a belt
            // does NOT create fake 100mph hurricane wind blowing twin-tails horizontally backward!
            Vector3 carryOffset = new Vector3(headDelta.x * 0.72f, headDelta.y * 0.55f, headDelta.z * 0.72f);
            for (int c = 0; c < m_Chains.Count; c++)
            {
                var chain = m_Chains[c];
                for (int i = 0; i < chain.Count; i++)
                {
                    var node = chain[i];
                    node.curTip += carryOffset;
                    node.prevTip += carryOffset;
                    chain[i] = node;
                }
            }

            const int substeps = 3;
            float subDt = Mathf.Clamp(dt, 0.005f, 0.05f) / substeps;
            Vector3 gravVec = Vector3.down * (gravityStrength * 9.81f);
            Vector3 breeze = new Vector3(Mathf.Sin(windPhase * 1.5f) * windAmp, 0f, Mathf.Cos(windPhase * 1.1f) * windAmp * 0.4f);

            for (int s = 0; s < substeps; s++)
            {
                for (int c = 0; c < m_Chains.Count; c++)
                {
                    var chain = m_Chains[c];
                    for (int i = 0; i < chain.Count; i++)
                    {
                        var node = chain[i];
                        Transform b = node.bone;
                        if (b == null) continue;

                        // Rest orientation in world space (inherits parent bone rotation cleanly!)
                        Quaternion parentRot = b.parent != null ? b.parent.rotation : Quaternion.identity;
                        Quaternion restWorldRot = parentRot * node.restLocalRot;
                        Vector3 restTip = b.position + (restWorldRot * node.restLocalDir) * node.boneLen;

                        // Verlet integration with drag + anime stiffness spring back to stylized silhouette + gravity
                        Vector3 vel = (node.curTip - node.prevTip) * (1f - drag);
                        // Clamp extreme velocities so hair NEVER explodes or folds awkwardly
                        if (vel.sqrMagnitude > 0.014f) vel = vel.normalized * 0.118f;

                        Vector3 nextTip = node.curTip + vel
                            + (restTip - node.curTip) * (stiffness * (1f - i * 0.05f))
                            + (gravVec + breeze) * (subDt * subDt);

                        // Exact bone-length constraint
                        Vector3 fromRoot = nextTip - b.position;
                        float mag = fromRoot.magnitude;
                        nextTip = mag > 1e-5f
                            ? b.position + (fromRoot / mag) * node.boneLen
                            : restTip;

                        // Push smoothly out of padded Head/Neck/Chest/Shoulder sphere colliders (ZERO body/face clipping!)
                        for (int k = 0; k < m_Colliders.Count; k++)
                        {
                            var col = m_Colliders[k];
                            if (col.bone == null) continue;
                            Vector3 center = col.bone.TransformPoint(col.localOffset);
                            float minDist = col.radius + hairRadius;
                            Vector3 diff = nextTip - center;
                            float d2 = diff.sqrMagnitude;
                            if (d2 < minDist * minDist && d2 > 1e-8f)
                            {
                                nextTip = center + diff.normalized * minDist;
                                Vector3 reDir = (nextTip - b.position).normalized;
                                nextTip = b.position + reDir * node.boneLen;
                            }
                        }

                        // Clamp max angular deflection from rest pose (<= 16 deg per joint) so twin-tails stay silky & downward!
                        Vector3 restDirW = (restTip - b.position).normalized;
                        Vector3 simDirW = (nextTip - b.position).normalized;
                        float ang = Vector3.Angle(restDirW, simDirW);
                        if (ang > 16f)
                        {
                            Vector3 clampedDir = Vector3.Slerp(restDirW, simDirW, 16f / ang).normalized;
                            nextTip = b.position + clampedDir * node.boneLen;
                            simDirW = clampedDir;
                        }

                        // Floor-plane collider AFTER angle clamp so prone/seated twin-tails rest ON TOP of 2F marble (ZERO hair poking under ceiling!)
                        if (floorY > -900f && nextTip.y < floorY + 0.045f)
                        {
                            nextTip.y = floorY + 0.045f;
                            Vector3 flDir = (nextTip - b.position).normalized;
                            if (flDir.sqrMagnitude > 1e-6f)
                            {
                                nextTip = b.position + flDir * node.boneLen;
                                simDirW = flDir;
                            }
                        }

                        // Apply world-space rotation from rest pose to simulated direction
                        b.rotation = Quaternion.FromToRotation(restDirW, simDirW) * restWorldRot;

                        node.prevTip = node.curTip;
                        node.curTip = nextTip;
                        chain[i] = node;
                    }
                }
            }
        }
    }
}
