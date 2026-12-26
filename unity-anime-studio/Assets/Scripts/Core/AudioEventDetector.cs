using System;
using System.Collections.Generic;
using System.Text;
using UnityEngine;

namespace AnimeStudio.Core
{
    /// <summary>
    /// Reusable bone-trajectory contact & gesture detector for automatic, 0-frame-synced foley.
    /// Shared across episodes and playable scenes without hard-coded timestamps.
    /// </summary>
    public static class AudioEventDetector
    {
        public struct DetectedEvent
        {
            public int frame;
            public float timeSec;
            public Vector3 worldPos;
            public float gain;
        }

        public struct FootWindow
        {
            public int startFrame;
            public int endFrame;
            public float floorY;
            public float baseGain;
            public float minLift;
            public int minGapFrames;
            public bool checkFloorProximity;

            public FootWindow(int s, int e, float fy, float g, float lift, int gap, bool checkFloor = false)
            {
                startFrame = s;
                endFrame = e;
                floorY = fy;
                baseGain = g;
                minLift = lift;
                minGapFrames = gap;
                checkFloorProximity = checkFloor;
            }
        }

        public static List<DetectedEvent> DetectFootsteps(
            int sampleCount, int fps, FootWindow[] windows,
            Func<int, bool> isVisible, Func<int, int, Vector3> getFootPos,
            Func<int, Vector3, float, float> gainModifier, string label, StringBuilder log)
        {
            var events = new List<DetectedEvent>();
            if (sampleCount < 5 || windows == null) return events;

            foreach (var w in windows)
            {
                int f0 = Math.Max(2, w.startFrame);
                int f1 = Math.Min(sampleCount - 2, w.endFrame);

                for (int side = 0; side < 2; side++)
                {
                    float[] ys = new float[sampleCount];
                    for (int i = f0 - 1; i <= f1 + 1; i++)
                        ys[i] = isVisible(i) ? getFootPos(i, side).y : 99f;

                    int lastSideFr = -100;
                    for (int i = f0; i <= f1; i++)
                    {
                        if (ys[i] > 50f) continue;
                        if (w.checkFloorProximity && ys[i] > w.floorY + 0.14f) continue;
                        if (ys[i] <= ys[i - 1] && ys[i] < ys[i + 1] + 0.0015f)
                        {
                            float maxPrev = ys[i];
                            for (int k = Math.Max(f0 - 1, i - 10); k < i; k++)
                                if (ys[k] < 50f && ys[k] > maxPrev) maxPrev = ys[k];

                            if (maxPrev - ys[i] >= w.minLift && (i - lastSideFr) >= w.minGapFrames)
                            {
                                Vector3 fp = getFootPos(i, side);
                                float g = gainModifier != null ? gainModifier(i, fp, w.baseGain) : w.baseGain;
                                events.Add(new DetectedEvent
                                {
                                    frame = i + 1,
                                    timeSec = i / (float)fps,
                                    worldPos = fp,
                                    gain = g
                                });
                                lastSideFr = i;
                            }
                        }
                    }
                }
            }

            events.Sort((a, b) => a.frame.CompareTo(b.frame));
            var dedup = new List<DetectedEvent>();
            int lastGlobalFr = -100;
            foreach (var e in events)
            {
                if (e.frame - lastGlobalFr >= 3)
                {
                    dedup.Add(e);
                    lastGlobalFr = e.frame;
                }
            }

            if (log != null)
            {
                log.AppendLine($"Auto-detected {label} footsteps from Unity bones ({dedup.Count}):");
                foreach (var e in dedup)
                    log.AppendLine($"  f{e.frame} ({e.timeSec:F3}s) pos=({e.worldPos.x:F2},{e.worldPos.y:F2},{e.worldPos.z:F2}) g={e.gain:F2}");
            }
            return dedup;
        }

        public static List<DetectedEvent> DetectHandClaps(
            int startFrame, int endFrame, int sampleCount, int fps,
            Func<int, bool> isVisible, Func<int, float> getHandDist, Func<int, Vector3> getHandsPos,
            float maxContactDist = 0.255f, float minSeparation = 0.014f, StringBuilder log = null)
        {
            var claps = new List<DetectedEvent>();
            int lastFr = -100;
            int f0 = Math.Max(2, startFrame);
            int f1 = Math.Min(sampleCount - 2, endFrame);
            for (int i = f0; i <= f1; i++)
            {
                if (!isVisible(i)) continue;
                float d = getHandDist(i);
                if (d < maxContactDist && d <= getHandDist(i - 1) && d <= getHandDist(i + 1) && (i - lastFr) >= 4)
                {
                    float maxBetween = d;
                    for (int k = Math.Max(f0, i - 5); k < i; k++)
                    {
                        float dk = getHandDist(k);
                        if (dk > maxBetween) maxBetween = dk;
                    }
                    if (maxBetween - d >= minSeparation || claps.Count == 0)
                    {
                        claps.Add(new DetectedEvent
                        {
                            frame = i + 1,
                            timeSec = i / (float)fps,
                            worldPos = getHandsPos(i),
                            gain = 0.25f
                        });
                        lastFr = i;
                    }
                }
            }
            if (log != null)
            {
                log.AppendLine($"Auto-detected hand claps from Unity wrist bones ({claps.Count}):");
                foreach (var c in claps)
                    log.AppendLine($"  f{c.frame} ({c.timeSec:F3}s) handDist={getHandDist(c.frame - 1):F3}m");
            }
            return claps;
        }

        public static int FindImpactDecelFrame(
            int fStart, int fEnd, int sampleCount, int fallbackFrame,
            Func<int, bool> isVisible, Func<int, float> getHipY)
        {
            float bestDecel = -1f;
            int bestF = fallbackFrame;
            int i0 = Math.Max(1, fStart - 1);
            int i1 = Math.Min(sampleCount - 2, fEnd - 1);
            for (int i = i0; i <= i1; i++)
            {
                if (!isVisible(i)) continue;
                float vIn = getHipY(i) - getHipY(i - 1);
                float vOut = getHipY(i + 1) - getHipY(i);
                float decel = vOut - vIn;
                if (vIn < -0.005f && decel > bestDecel)
                {
                    bestDecel = decel;
                    bestF = i + 1;
                }
            }
            return bestF;
        }
    }
}
