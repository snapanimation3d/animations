using UnityEngine;
using UnityEngine.Rendering.Universal;

namespace AnimeStudio
{
    /// <summary>
    /// Cinemachine-grade Cutscene Virtual Camera Rig:
    ///   - 3D multi-octave Perlin fractal handheld noise (replaces synthetic sine-wave wobble!)
    ///   - Spring-damped directional Cinemachine-style impact impulses (slip slam, faceplant hit, toe pinch)
    ///   - Smooth cubic Hermite / quintic easing helpers + dynamic rack-focus Depth of Field
    /// </summary>
    public static class CutsceneCameraRig
    {
        public struct ImpactImpulse
        {
            public float time;
            public float amplitude;
            public float frequency;
            public float decay;
            public Vector3 axisWeight;
        }

        private static readonly ImpactImpulse[] s_Impulses =
        {
            // Beat 1 heels skid + wipeout + landing ass-first on lobby marble (exact Unity timestamps!)
            new ImpactImpulse { time = 16.55f, amplitude = 0.015f, frequency = 40f, decay = 6.5f, axisWeight = new Vector3(0.8f, 0.9f, 0.2f) },
            new ImpactImpulse { time = 20.05f, amplitude = 0.028f, frequency = 48f, decay = 7.5f, axisWeight = new Vector3(0.6f, 1.2f, 0.3f) },
            // Beat 3 faceplant slam onto 2F marble
            new ImpactImpulse { time = 40.22f, amplitude = 0.036f, frequency = 54f, decay = 7.2f, axisWeight = new Vector3(0.5f, 1.3f, 0.4f) },
            // Beat 7A bare big toe jammed under brushed-steel floor lip
            new ImpactImpulse { time = 93.15f, amplitude = 0.026f, frequency = 62f, decay = 8.5f, axisWeight = new Vector3(1.1f, 0.9f, 0.2f) },
        };

        /// <summary>Smooth quintic S-curve easing (zero start/end acceleration jerk — cinema dolly feel!).</summary>
        public static float QuinticEase(float u)
        {
            u = Mathf.Clamp01(u);
            return u * u * u * (u * (u * 6f - 15f) + 10f);
        }

        private static float FractalPerlin(float x, float y)
        {
            float n1 = Mathf.PerlinNoise(x, y) - 0.5f;
            float n2 = (Mathf.PerlinNoise(x * 2.13f + 13.7f, y * 2.13f + 7.1f) - 0.5f) * 0.42f;
            return n1 + n2;
        }

        public static void Apply(
            Camera cam,
            DepthOfField dof,
            float t,
            Vector3 pos,
            Vector3 lookAt,
            float fov,
            float focusDist,
            float aperture,
            float rollDeg = 0f,
            float handheldGain = 1.0f)
        {
            if (cam == null) return;

            // Organic 3-axis Cinemachine-style fractal Perlin handheld breathing
            Vector3 handheld = new Vector3(
                FractalPerlin(t * 0.48f, 1.7f) * 0.011f,
                FractalPerlin(3.1f, t * 0.55f) * 0.009f,
                FractalPerlin(t * 0.32f, 8.9f) * 0.006f) * handheldGain;
            float handheldRoll = FractalPerlin(t * 0.42f, 5.4f) * 0.42f * handheldGain;

            // Directional decaying spring impact impulses
            Vector3 impOffset = Vector3.zero;
            float impRoll = 0f;
            for (int i = 0; i < s_Impulses.Length; i++)
            {
                var imp = s_Impulses[i];
                float dt = t - imp.time;
                if (dt >= 0f && dt < 0.70f)
                {
                    float env = Mathf.Exp(-dt * imp.decay);
                    float w1 = Mathf.Sin(dt * imp.frequency);
                    float w2 = Mathf.Cos(dt * imp.frequency * 1.27f);
                    impOffset += new Vector3(
                        w1 * imp.axisWeight.x * imp.amplitude * env,
                        w2 * imp.axisWeight.y * imp.amplitude * env,
                        w1 * imp.axisWeight.z * imp.amplitude * env);
                    impRoll += w1 * imp.amplitude * 48f * env;
                }
            }

            cam.transform.position = pos + handheld + impOffset;
            cam.transform.LookAt(lookAt + impOffset * 0.40f, Vector3.up);
            float totalRoll = rollDeg + handheldRoll + impRoll;
            if (Mathf.Abs(totalRoll) > 0.005f)
                cam.transform.Rotate(0f, 0f, totalRoll, Space.Self);
            cam.fieldOfView = fov;

            if (dof != null)
            {
                dof.focusDistance.value = Mathf.Max(0.40f, focusDist);
                dof.aperture.value = aperture;
            }
        }
    }
}
