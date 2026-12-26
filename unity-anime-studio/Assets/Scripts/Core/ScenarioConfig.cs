using System;
using System.Collections.Generic;
using UnityEngine;

namespace AnimeStudio.Core
{
    /// <summary>
    /// Reusable, data-driven configuration asset for any Blender-baked -> Unity scene/episode.
    /// Keeps episode-specific overrides (scales, offsets, reflection planes, forced-hidden props,
    /// camera cut boundaries, conveyor belt speeds) out of core playback & audio code so new
    /// episodes and playable levels can be created cleanly without touching engine scripts.
    /// </summary>
    [CreateAssetMenu(fileName = "ScenarioConfig", menuName = "AnimeStudio/Scenario Config")]
    public sealed class ScenarioConfig : ScriptableObject
    {
        [Serializable]
        public struct CharScaleOverride
        {
            public string characterName;
            public float scaleFactor;
            public float anchorY;
        }

        [Serializable]
        public struct CharOffsetOverride
        {
            public string characterName;
            public int startFrame;
            public int endFrame;
            public Vector3 worldOffset;
            public int easeOutFrames;
        }

        [Serializable]
        public struct PlanarFloorZone
        {
            public int startFrame;
            public int endFrame;
            public float planeY;
        }

        [Header("Stream & Motion Defaults")]
        public float beltUvScrollSpeed = 1.7000f;
        public float[] hardCutSeconds = { 24.708f, 45.958f, 87.958f, 98.958f };

        [Header("Character Overrides")]
        public List<CharScaleOverride> scaleOverrides = new List<CharScaleOverride>();
        public List<CharOffsetOverride> offsetOverrides = new List<CharOffsetOverride>();

        [Header("Environment Overrides")]
        public List<string> forceHiddenRigids = new List<string>();
        public List<PlanarFloorZone> planarFloorZones = new List<PlanarFloorZone>();
        public float defaultFloorY = 0.0f;

        public bool TryGetScale(string charName, out float scale, out float anchorY)
        {
            for (int i = 0; i < scaleOverrides.Count; i++)
            {
                if (string.Equals(scaleOverrides[i].characterName, charName, StringComparison.OrdinalIgnoreCase))
                {
                    scale = scaleOverrides[i].scaleFactor;
                    anchorY = scaleOverrides[i].anchorY;
                    return true;
                }
            }
            scale = 1f;
            anchorY = 0f;
            return false;
        }

        public Vector3 GetOffset(string charName, int frame)
        {
            for (int i = 0; i < offsetOverrides.Count; i++)
            {
                var ov = offsetOverrides[i];
                if (!string.Equals(ov.characterName, charName, StringComparison.OrdinalIgnoreCase)) continue;
                if (frame < ov.startFrame || frame > ov.endFrame) continue;
                float w = 1f;
                if (ov.easeOutFrames > 0 && frame > ov.endFrame - ov.easeOutFrames)
                    w = Mathf.SmoothStep(1f, 0f, (frame - (ov.endFrame - ov.easeOutFrames)) / (float)ov.easeOutFrames);
                return ov.worldOffset * w;
            }
            return Vector3.zero;
        }

        public float GetFloorYForFrame(int frame)
        {
            for (int i = 0; i < planarFloorZones.Count; i++)
            {
                var z = planarFloorZones[i];
                if (frame >= z.startFrame && frame <= z.endFrame)
                    return z.planeY;
            }
            return defaultFloorY;
        }

        public bool IsForceHiddenRigid(string rigidName)
        {
            for (int i = 0; i < forceHiddenRigids.Count; i++)
                if (string.Equals(forceHiddenRigids[i], rigidName, StringComparison.OrdinalIgnoreCase))
                    return true;
            return false;
        }

        /// <summary>
        /// Safe Unity component accessor that avoids the classic C# `??` fake-null bug on destroyed/missing Unity Objects.
        /// </summary>
        public static T EnsureComponent<T>(GameObject go) where T : Component
        {
            if (go == null) return null;
            T comp = go.GetComponent<T>();
            if (comp == null) comp = go.AddComponent<T>();
            return comp;
        }
    }
}
