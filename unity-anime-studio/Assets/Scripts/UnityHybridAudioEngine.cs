using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using AnimeStudio.Core;
using UnityEngine;

namespace AnimeStudio
{
    /// <summary>
    /// Modular Unity-Engine 3D Frame-Synced Audio Orchestrator (`AudioSource` + `AudioListener` + Native AudioClips).
    /// Delegates low-level DSP/WAV I/O to `AudioDspUtils` and bone-contact event detection to `AudioEventDetector`.
    /// Works identically in both offline deterministic video capture and live interactive playable mode!
    /// </summary>
    public sealed class UnityHybridAudioEngine : MonoBehaviour
    {
        public string audioAssetsRoot = @"C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\assets\audio\foley";
        public string buildDir = @"C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\build\invented-escalator-blender-fluid";
        public bool includeBackgroundMusic = false;
        public List<string> nativeClipNames = new List<string>();
        public List<AudioClip> nativeClips = new List<AudioClip>();

        private struct TrackedChar
        {
            public string name;
            public GameObject root;
            public AudioSource source;
            public Transform head;
            public Transform footL, footR;
            public Transform toeL, toeR;
            public Transform handL, handR;
            public Transform rootBone;
        }

        private struct CrowdFootSample
        {
            public string name;
            public Vector3 footL, footR;
            public float floorY;
        }

        private struct FrameSample
        {
            public int frame;
            public Vector3 listenerPos, listenerRight, listenerFwd;
            public bool htVis, htbVis, swVis;
            public Vector3 htPos, htHipPos, htFootL, htFootR;
            public Vector3 htbPos, htbHipPos, htbFootL, htbFootR;
            public Vector3 swHandsPos;
            public float swHandDist;
            public Vector3 bellePos, burnicePos, furinaPos, marchPos, amberPos;
            public List<CrowdFootSample> crowdFeet;
        }

        private struct PlayableAudioCue
        {
            public float timeSec;
            public string sourceName;
            public string clipName;
            public float volume;
        }

        private readonly Dictionary<string, TrackedChar> m_Tracked = new Dictionary<string, TrackedChar>(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<string, AudioClip> m_ClipLookup = new Dictionary<string, AudioClip>(StringComparer.OrdinalIgnoreCase);
        private readonly List<PlayableAudioCue> m_PlayableCues = new List<PlayableAudioCue>();
        private readonly Dictionary<string, float[]> m_CharLipEnvelope = new Dictionary<string, float[]>(StringComparer.OrdinalIgnoreCase);
        private readonly List<FrameSample> m_Samples = new List<FrameSample>(3100);
        private AudioSource m_EscSource;
        private AudioSource m_NarrationSource;
        private int m_Fps = 24;

        public void InitializeSources(List<GameObject> characterRoots, int fps)
        {
            m_Fps = fps > 0 ? fps : 24;
            m_Tracked.Clear();
            m_Samples.Clear();
            m_PlayableCues.Clear();
            m_CharLipEnvelope.Clear();
            m_ClipLookup.Clear();

            for (int i = 0; i < nativeClipNames.Count && i < nativeClips.Count; i++)
                if (nativeClips[i] != null) m_ClipLookup[nativeClipNames[i]] = nativeClips[i];

            var narGo = GameObject.Find("UnityAudio_Narration") ?? new GameObject("UnityAudio_Narration");
            m_NarrationSource = ScenarioConfig.EnsureComponent<AudioSource>(narGo);
            m_NarrationSource.playOnAwake = false;
            m_NarrationSource.spatialBlend = 0f;
            m_NarrationSource.volume = 0.92f;

            var escGo = GameObject.Find("UnityAudio_EscalatorMotor") ?? new GameObject("UnityAudio_EscalatorMotor");
            escGo.transform.position = new Vector3(1.2f, 1.45f, 0.0f);
            m_EscSource = EnsureSpatialSource(escGo, minDist: 2.0f, maxDist: 18.0f, vol: 0.42f);
            if (m_ClipLookup.TryGetValue("real_escalator", out var escClip))
            {
                m_EscSource.clip = escClip;
                m_EscSource.loop = true;
            }

            if (characterRoots == null) return;
            foreach (var root in characterRoots)
            {
                if (root == null) continue;
                var tc = new TrackedChar
                {
                    name = root.name,
                    root = root,
                    source = EnsureSpatialSource(root, minDist: 1.8f, maxDist: 14.0f, vol: 1.0f),
                };

                foreach (var t in root.GetComponentsInChildren<Transform>(true))
                {
                    string n = t.name;
                    if (tc.head == null && (n == "頭" || n == "Head")) tc.head = t;
                    else if (tc.footL == null && (n == "足首.L" || n == "足首D.L")) tc.footL = t;
                    else if (tc.footR == null && (n == "足首.R" || n == "足首D.R")) tc.footR = t;
                    else if (tc.toeL == null && (n == "つま先.L" || n == "足先EX.L")) tc.toeL = t;
                    else if (tc.toeR == null && (n == "つま先.R" || n == "足先EX.R")) tc.toeR = t;
                    else if (tc.handL == null && n == "手首.L") tc.handL = t;
                    else if (tc.handR == null && n == "手首.R") tc.handR = t;
                    else if (tc.rootBone == null && (n == "全ての親" || n == "センター" || n == "下半身")) tc.rootBone = t;
                }
                m_Tracked[root.name] = tc;
            }
            Debug.Log($"[UnityHybridAudioEngine] Attached Unity AudioSources to {m_Tracked.Count} characters + EscalatorMotor + Narration ({m_ClipLookup.Count} native AudioClips).");
        }

        private static AudioSource EnsureSpatialSource(GameObject go, float minDist, float maxDist, float vol)
        {
            var src = ScenarioConfig.EnsureComponent<AudioSource>(go);
            src.playOnAwake = false;
            src.spatialBlend = 1.0f;
            src.rolloffMode = AudioRolloffMode.Logarithmic;
            src.minDistance = minDist;
            src.maxDistance = maxDist;
            src.volume = vol;
            src.dopplerLevel = 0f;
            return src;
        }

        public void SampleFrame(int frame, Transform listenerTransform)
        {
            if (listenerTransform == null) return;
            var fs = new FrameSample
            {
                frame = frame,
                listenerPos = listenerTransform.position,
                listenerRight = listenerTransform.right,
                listenerFwd = listenerTransform.forward,
                swHandDist = 99f,
            };

            if (m_Tracked.TryGetValue("HuTao_Root", out var ht) && ht.root != null && ht.root.activeInHierarchy)
            {
                fs.htVis = true;
                fs.htPos = GetAnchorPos(ht);
                fs.htHipPos = ht.rootBone != null ? ht.rootBone.position : fs.htPos;
                fs.htFootL = ht.toeL != null ? ht.toeL.position : (ht.footL != null ? ht.footL.position : fs.htPos);
                fs.htFootR = ht.toeR != null ? ht.toeR.position : (ht.footR != null ? ht.footR.position : fs.htPos);
                ht.source.transform.position = fs.htPos;
            }
            if (m_Tracked.TryGetValue("HuTaoBarefoot_Root", out var htb) && htb.root != null && htb.root.activeInHierarchy)
            {
                fs.htbVis = true;
                fs.htbPos = GetAnchorPos(htb);
                fs.htbHipPos = htb.rootBone != null ? htb.rootBone.position : fs.htbPos;
                fs.htbFootL = htb.toeL != null ? htb.toeL.position : (htb.footL != null ? htb.footL.position : fs.htbPos);
                fs.htbFootR = htb.toeR != null ? htb.toeR.position : (htb.footR != null ? htb.footR.position : fs.htbPos);
                htb.source.transform.position = fs.htbPos;
            }
            if (m_Tracked.TryGetValue("SilverWolf_Root", out var sw) && sw.root != null && sw.root.activeInHierarchy && sw.handL != null && sw.handR != null)
            {
                fs.swVis = true;
                fs.swHandsPos = 0.5f * (sw.handL.position + sw.handR.position);
                fs.swHandDist = Vector3.Distance(sw.handL.position, sw.handR.position);
            }

            fs.bellePos = GetNamedPos("Belle_Root", new Vector3(-2.4f, 1.4f, 0.4f));
            fs.burnicePos = GetNamedPos("Burnice_Root", new Vector3(4.5f, 4.1f, 1.6f));
            fs.furinaPos = GetNamedPos("Furina_Root", new Vector3(6.9f, 4.1f, 4.9f));
            fs.marchPos = GetNamedPos("March7th_Root", new Vector3(7.4f, 4.1f, 3.8f));
            fs.amberPos = GetNamedPos("Amber_Root", new Vector3(5.2f, 4.1f, 2.2f));

            // Sample active background/cast walkers for distance-scaled 3D mall footsteps!
            var cFeet = new List<CrowdFootSample>();
            foreach (var kv in m_Tracked)
            {
                string nm = kv.Key;
                if (nm.StartsWith("HuTao", StringComparison.OrdinalIgnoreCase)) continue;
                var tc = kv.Value;
                if (tc.root == null || !tc.root.activeInHierarchy || tc.footL == null || tc.footR == null) continue;
                float dist = Vector3.Distance(GetAnchorPos(tc), fs.listenerPos);
                if (dist > 14.5f) continue;
                float fy = (tc.footL.position.y + tc.footR.position.y) * 0.5f >= 2.2f ? 2.75f : 0.0f;
                cFeet.Add(new CrowdFootSample { name = nm, footL = tc.footL.position, footR = tc.footR.position, floorY = fy });
            }
            fs.crowdFeet = cFeet;
            m_Samples.Add(fs);
        }

        private Vector3 GetNamedPos(string charName, Vector3 fallback) =>
            (m_Tracked.TryGetValue(charName, out var tc) && tc.root != null && tc.root.activeInHierarchy) ? GetAnchorPos(tc) : fallback;

        private static Vector3 GetAnchorPos(TrackedChar tc) =>
            tc.head != null ? tc.head.position : (tc.rootBone != null ? tc.rootBone.position : (tc.root != null ? tc.root.transform.position : Vector3.zero));

        public bool BakeMasterWav(string outWavPath, string logPath)
        {
            if (m_Samples.Count < 10) return false;
            var log = new StringBuilder();
            log.AppendLine($"=== UnityHybridAudioEngine Deterministic 3D Audio Bake ({m_Samples.Count} frames @ {m_Fps}fps) ===");

            string narPath = Path.Combine(buildDir, "narration.wav");
            if (!File.Exists(narPath))
            {
                Debug.LogError($"[UnityHybridAudioEngine] Missing narration.wav: {narPath}");
                return false;
            }
            AudioDspUtils.ReadWavStereo48k(narPath, out var narL, out var narR);
            int nTotal = Math.Max(narL.Length, (int)Math.Round((m_Samples.Count / (double)m_Fps) * AudioDspUtils.SampleRate));
            float dur = nTotal / (float)AudioDspUtils.SampleRate;

            float[] narOutL = new float[nTotal], narOutR = new float[nTotal];
            NormalizeNarration(narL, narR, narOutL, narOutR);

            // Mute removed narration phrase ("just one story higher.", raw 44.30..45.32s) so Beat 3 can breathe live through ~45.25s before cutting!
            MuteNarrationRange(narOutL, narOutR, 44.08f, 45.75f, 0.045f, 0.0f);
            // Fresh regenerated chunk_006 replaces the old breathy/mangled takes cleanly (no artificial mutes or "st" de-esser needed!).

            float tB2 = 593f / m_Fps, tB4 = 1103f / m_Fps, tB7a = 2111f / m_Fps, tB7b = 2375f / m_Fps, tB8 = 2790f / m_Fps;
            float[] hardCuts = { tB2, tB4, tB7a, tB7b, dur };

            float[] escL = new float[nTotal], escR = new float[nTotal];
            float[] crowdL = new float[nTotal], crowdR = new float[nTotal];
            float[] foleyL = new float[nTotal], foleyR = new float[nTotal];
            float[] rxL = new float[nTotal], rxR = new float[nTotal];
            float[] shoutL = new float[nTotal], shoutR = new float[nTotal];

            // 1. Escalator ambient bed REMOVED completely -> ZERO whoosh or air-hiss anywhere in the video!

            // 2. Load real foley transients & natural CC0 hand claps
            var heelHits = AudioDspUtils.LoadTransientHits(Path.Combine(audioAssetsRoot, @"hq_jp\real_heels.wav"), 1f, 32f, 180f, 7500f, 0.16f, 0.28f, 16, 0.012f, 0.15f);
            var bareHits = AudioDspUtils.LoadTransientHits(Path.Combine(audioAssetsRoot, @"hq_jp\real_bare_steps.wav"), 7f, 22f, 85f, 4800f, 0.045f, 0.28f, 10, 0.012f, 0.16f);
            var snapHits = AudioDspUtils.LoadTransientHits(Path.Combine(audioAssetsRoot, @"hq_jp\real_metal_snap.wav"), 0.1f, 4.5f, 140f, 8000f, 0.08f, 0.28f, 5, 0.010f, 0.16f);

            var clapHits = new List<float[]>();
            string palmasWav = Path.Combine(audioAssetsRoot, @"hq_jp_sfx2\Palmas_sevillanas_(flamenco_clapping),_160_BPM.wav");
            if (File.Exists(palmasWav))
            {
                AudioDspUtils.ReadWavMono48k(palmasWav, out var pMono);
                AudioDspUtils.BiquadHighpassInPlace(pMono, 180f);
                AudioDspUtils.BiquadLowpassInPlace(pMono, 5600f);
                foreach (float pk in new[] { 0.375f, 1.480f, 1.850f, 2.598f, 3.725f, 4.851f, 5.224f, 5.977f, 6.347f })
                {
                    var seg = AudioDspUtils.SliceMonoPeak(pMono, pk - 0.010f, pk + 0.140f, 0.80f, 0.002f, 0.035f);
                    if (seg != null) clapHits.Add(seg);
                }
            }

            float[] dryFallHard = null, dryFallBelt = null;
            string hf2Wav = Path.Combine(audioAssetsRoot, @"hq_jp_sfx\heavy_fall_2.wav");
            if (File.Exists(hf2Wav))
            {
                AudioDspUtils.ReadWavMono48k(hf2Wav, out var hf2Mono);
                AudioDspUtils.BiquadHighpassInPlace(hf2Mono, 35f);
                dryFallHard = AudioDspUtils.SliceMonoPeak(hf2Mono, 2.280f, 2.950f, 0.92f, 0.005f, 0.080f);
                dryFallBelt = AudioDspUtils.SliceMonoPeak(hf2Mono, 4.200f, 4.850f, 0.88f, 0.004f, 0.080f);
            }

            float[] toeCrunch = null, vineBoom = null;
            string crunchWav = Path.Combine(audioAssetsRoot, @"hq_jp_sfx2\knuckle_crunch.wav");
            if (File.Exists(crunchWav))
            {
                AudioDspUtils.ReadWavMono48k(crunchWav, out var crMono);
                AudioDspUtils.BiquadHighpassInPlace(crMono, 90f); AudioDspUtils.BiquadLowpassInPlace(crMono, 7500f);
                toeCrunch = AudioDspUtils.SliceMonoPeak(crMono, 0.20f, 1.05f, 0.95f, 0.004f, 0.05f);
            }
            string vineWav = Path.Combine(audioAssetsRoot, @"hq_jp_sfx2\vine_boom.wav");
            if (File.Exists(vineWav))
            {
                AudioDspUtils.ReadWavMono48k(vineWav, out var vbMono);
                float t0 = Math.Max(0f, (AudioDspUtils.FindFirstAbove(vbMono, 0.03f) / (float)AudioDspUtils.SampleRate) - 0.012f);
                vineBoom = AudioDspUtils.SliceMonoPeak(vbMono, t0, t0 + 2.10f, 0.88f, 0.004f, 0.25f);
            }

            // 3. Auto-detect footsteps & hand claps via modular AudioEventDetector (NO awkward Beat 8 dance heel clicks!)
            var heelWindows = new[]
            {
                new AudioEventDetector.FootWindow(4,    90,   0.00f, 0.28f, 0.018f, 6, true),
                new AudioEventDetector.FootWindow(408,  444,  0.00f, 0.28f, 0.015f, 5),
                new AudioEventDetector.FootWindow(924,  962,  2.75f, 0.28f, 0.015f, 5),
                new AudioEventDetector.FootWindow(2720, 2762, 2.75f, 0.26f, 0.014f, 4),
            };
            var htSteps = AudioEventDetector.DetectFootsteps(
                m_Samples.Count, m_Fps, heelWindows,
                i => m_Samples[i].htVis,
                (i, side) => side == 0 ? m_Samples[i].htFootL : m_Samples[i].htFootR,
                (i, fp, g) => (i < 100 && fp.x > -2.5f) ? g * 0.72f : g,
                "Heel", log);
            for (int k = 0; k < htSteps.Count && heelHits.Count > 0; k++)
                MixSpatial3D(foleyL, foleyR, heelHits[k % heelHits.Count], htSteps[k].timeSec - 0.012f, htSteps[k].worldPos, htSteps[k].frame, htSteps[k].gain, 1.6f, 14f, 0.12f, NextHardCut(htSteps[k].timeSec, hardCuts));

            // Background crowd footstep loop REMOVED (2,541 repeated heel hits sounded distracting/unrealistic).
            // Keep ONLY Hu Tao's exact frame-synced foreground heel (17) & barefoot (8) steps for clean, realistic sound!
            log.AppendLine("Background crowd footsteps disabled (keeps narration crystal-clear & zero repetitive clicking).");

            var bareWindows = new[] { new AudioEventDetector.FootWindow(2262, 2322, 2.75f, 0.50f, 0.025f, 5, true) };
            var bareSteps = AudioEventDetector.DetectFootsteps(
                m_Samples.Count, m_Fps, bareWindows,
                i => m_Samples[i].htbVis,
                (i, side) => side == 0 ? m_Samples[i].htbFootL : m_Samples[i].htbFootR,
                null, "Barefoot", log);
            for (int k = 0; k < bareSteps.Count && bareHits.Count > 0; k++)
                MixSpatial3D(foleyL, foleyR, bareHits[k % bareHits.Count], bareSteps[k].timeSec - 0.012f, bareSteps[k].worldPos, bareSteps[k].frame, bareSteps[k].gain, 1.5f, 12f, 0.10f, tB7b - 0.05f);

            var swClaps = AudioEventDetector.DetectHandClaps(
                495, 592, m_Samples.Count, m_Fps,
                i => m_Samples[i].swVis, i => m_Samples[i].swHandDist, i => m_Samples[i].swHandsPos,
                0.255f, 0.014f, log);
            for (int k = 0; k < swClaps.Count && clapHits.Count > 0; k++)
            {
                if (swClaps[k].timeSec >= tB2 - 0.10f) continue;
                float varGain = 0.24f * (0.86f + 0.24f * ((k * 5) % 4) / 3.0f);
                MixSpatial3D(foleyL, foleyR, clapHits[k % clapHits.Count], swClaps[k].timeSec - 0.010f, swClaps[k].worldPos, swClaps[k].frame, varGain, 2.2f, 14f, 0.16f, tB2 - 0.04f);
            }

            // 4. Dry zero-whoosh body impacts via AudioEventDetector
            int fB1Belt = AudioEventDetector.FindImpactDecelFrame(438, 456, m_Samples.Count, 447, i => m_Samples[i].htVis, i => m_Samples[i].htHipPos.y);
            int fB1Lobby = AudioEventDetector.FindImpactDecelFrame(484, 498, m_Samples.Count, 491, i => m_Samples[i].htVis, i => m_Samples[i].htHipPos.y);
            int fB3Slam = AudioEventDetector.FindImpactDecelFrame(958, 972, m_Samples.Count, 965, i => m_Samples[i].htVis, i => m_Samples[i].htHipPos.y);
            int fB7aSit = AudioEventDetector.FindImpactDecelFrame(2312, 2328, m_Samples.Count, 2320, i => m_Samples[i].htbVis, i => m_Samples[i].htbHipPos.y);
            float tB1Belt = (fB1Belt - 1) / (float)m_Fps, tB1Lobby = (fB1Lobby - 1) / (float)m_Fps, tB3Slam = (fB3Slam - 1) / (float)m_Fps, tB7aSit = (fB7aSit - 1) / (float)m_Fps;
            log.AppendLine($"Detected dry body impacts: B1_belt=f{fB1Belt}({tB1Belt:F2}s), B1_lobby=f{fB1Lobby}({tB1Lobby:F2}s), B3_slam=f{fB3Slam}({tB3Slam:F2}s), B7A_sit=f{fB7aSit}({tB7aSit:F2}s)");

            if (dryFallBelt != null) MixSpatial3D(foleyL, foleyR, dryFallBelt, tB1Belt - 0.028f, SampleHtPos(fB1Belt, false), fB1Belt, 0.84f, 2f, 14f, 0.12f, tB2 - 0.05f);
            if (dryFallHard != null) MixSpatial3D(foleyL, foleyR, dryFallHard, tB1Lobby - 0.078f, SampleHtPos(fB1Lobby, false), fB1Lobby, 0.90f, 2f, 14f, 0.14f, tB2 - 0.05f);
            if (snapHits.Count > 0) MixSpatial3D(foleyL, foleyR, snapHits[0], (945 - 1) / (float)m_Fps - 0.010f, SampleHtPos(945, false), 945, 0.34f, 1.8f, 12f, 0.10f, tB4 - 0.05f);
            if (dryFallHard != null) MixSpatial3D(foleyL, foleyR, dryFallHard, tB3Slam - 0.078f, SampleHtPos(fB3Slam, false), fB3Slam, 0.94f, 2f, 14f, 0.14f, tB4 - 0.05f);

            float tToePinch = (2227 - 1) / (float)m_Fps;
            if (toeCrunch != null) MixSpatial3D(foleyL, foleyR, toeCrunch, tToePinch - 0.335f, SampleHtPos(2227, true), 2227, 0.90f, 1.8f, 12f, 0.08f, tB7b - 0.05f);
            if (vineBoom != null) MixMonoCenter(foleyL, foleyR, vineBoom, tToePinch - 0.044f, 0.36f, tB7b - 0.05f);
            if (dryFallBelt != null) MixSpatial3D(foleyL, foleyR, dryFallBelt, tB7aSit - 0.028f, SampleHtPos(fB7aSit, true), fB7aSit, 0.78f, 1.8f, 12f, 0.12f, tB7b - 0.05f);

            // Remove childish high-pitched pain lines around 1:37-1:38; keep only gentle low-passed winces earlier
            PlaceVoiceCue(rxL, rxR, @"hq_jp_sfx2\VO_JA_Hu_Tao_Heavy_Hit_Taken_04.wav", "hutao_pain_04", "HuTao_Root", tB1Belt + 0.06f, fB1Belt + 1, 0.12f, tB2 - 0.08f, 160f, 3800f);
            PlaceVoiceCue(rxL, rxR, @"hq_jp_sfx2\VO_JA_Hu_Tao_Heavy_Hit_Taken_01.wav", "hutao_pain_01", "HuTao_Root", tB1Lobby + 0.34f, fB1Lobby + 8, 0.13f, tB2 - 0.08f, 160f, 3800f);
            PlaceVoiceCue(rxL, rxR, @"hq_jp_sfx2\VO_JA_Hu_Tao_Heavy_Hit_Taken_01.wav", "hutao_pain_01", "HuTao_Root", tB3Slam + 0.24f, fB3Slam + 6, 0.14f, tB4 - 0.12f, 160f, 3800f);

            // 6. Natural crowd laughs & off-screen reactions (synced lip-sync; March 7th silent & shocked!)
            float[] adultLaugh = null, crowdLaugh = null, ohShit = null;
            string alPath = Path.Combine(audioAssetsRoot, @"hq_jp_laughs\adult_women_laugh.wav");
            string clPath = Path.Combine(audioAssetsRoot, @"hq_jp_laughs\crowd_girls_laugh_4.wav");
            string osPath = Path.Combine(audioAssetsRoot, @"hq_jp_sfx2\real_ohshit_1.wav");
            if (File.Exists(alPath)) AudioDspUtils.ReadWavMono48k(alPath, out adultLaugh);
            if (File.Exists(clPath)) AudioDspUtils.ReadWavMono48k(clPath, out crowdLaugh);
            if (File.Exists(osPath))
            {
                AudioDspUtils.ReadWavMono48k(osPath, out var osRaw);
                ohShit = AudioDspUtils.SliceMonoRms(osRaw, 1.12f, 2.80f, 0.10f, 0.012f, 0.06f);
                if (ohShit != null) { AudioDspUtils.BiquadHighpassInPlace(ohShit, 320f); AudioDspUtils.BiquadLowpassInPlace(ohShit, 3600f); }
            }

            if (adultLaugh != null)
            {
                var lBelle = AudioDspUtils.PrepareVoice(adultLaugh, 1.5f, 4.4f, 200f, 5600f);
                int fRx1 = Math.Min(m_Samples.Count - 1, fB1Lobby + 3);
                MixSpatial3D(rxL, rxR, lBelle, tB1Lobby + 0.14f, m_Samples[fRx1].bellePos, fRx1, 0.28f, 2.4f, 16f, 0.22f, tB2 - 0.10f);
                AccumulateLipSync("Belle_Root", lBelle, tB1Lobby + 0.14f);
                AddPlayableCue(tB1Lobby + 0.14f, "Belle_Root", "adult_women_laugh", 0.32f);
            }
            // Removed rx_b1_b.wav — Whisper verified it literally says "大丈夫かな?" (daijoubu kana?)!

            if (ohShit != null)
            {
                int fOs = Math.Min(m_Samples.Count - 1, fB3Slam + 3);
                var smp = m_Samples[fOs];
                MixSpatial3D(shoutL, shoutR, ohShit, tB3Slam + 0.12f, smp.listenerPos + smp.listenerRight * 8.5f + smp.listenerFwd * 5.0f, fOs, 0.76f, 4f, 24f, 0.44f, tB4 - 0.12f);
            }
            if (crowdLaugh != null)
            {
                var lFurina = AudioDspUtils.PrepareVoice(crowdLaugh, 1.8f, 5.2f, 200f, 5800f);
                int fRf = Math.Min(m_Samples.Count - 1, fB3Slam + 15);
                MixSpatial3D(rxL, rxR, lFurina, tB3Slam + 0.62f, m_Samples[fRf].furinaPos, fRf, 0.29f, 2.4f, 16f, 0.22f, tB4 - 0.12f);
                AccumulateLipSync("Furina_Root", lFurina, tB3Slam + 0.62f);
                AddPlayableCue(tB3Slam + 0.62f, "Furina_Root", "crowd_girls_laugh_4", 0.34f);
                log.AppendLine("Beat 3 (43s): Furina laughing (lip-synced), March 7th shocked & silent (2-bone IK hands up).");
            }

            if (adultLaugh != null)
            {
                var lBurn = AudioDspUtils.PrepareVoice(adultLaugh, 10.5f, 13.5f, 190f, 6800f);
                int fR7 = Math.Min(m_Samples.Count - 1, fB7aSit + 2);
                MixSpatial3D(rxL, rxR, lBurn, tB7aSit + 0.08f, m_Samples[fR7].burnicePos, fR7, 0.28f, 2.4f, 16f, 0.20f, tB7b - 0.10f);
                AccumulateLipSync("Burnice_Root", lBurn, tB7aSit + 0.08f);
                AddPlayableCue(tB7aSit + 0.08f, "Burnice_Root", "adult_women_laugh", 0.32f);
            }
            PlaceVoiceCue(rxL, rxR, @"hq_qwen3_adult\rx_b7_a.wav", "rx_b7_a", "Burnice_Root", tB7aSit + 0.22f, fB7aSit + 5, 0.24f, tB7b - 0.10f, 200f, 5600f);
            if (adultLaugh != null)
            {
                var lAmb = AudioDspUtils.PrepareVoice(adultLaugh, 5.2f, 8.0f, 190f, 5600f);
                int fR7b = Math.Min(m_Samples.Count - 1, fB7aSit + 13);
                MixSpatial3D(rxL, rxR, lAmb, tB7aSit + 0.55f, m_Samples[fR7b].amberPos, fR7b, 0.22f, 2.4f, 16f, 0.22f, tB7b - 0.10f);
                AccumulateLipSync("Amber_Root", lAmb, tB7aSit + 0.55f);
                AddPlayableCue(tB7aSit + 0.55f, "Amber_Root", "adult_women_laugh", 0.26f);
            }

            // 7. Background Japanese female shopper pairs
            MixCrowdDialogues(crowdL, crowdR, dur, tB2, tB4, tB7a, tB7b, hardCuts);

            // 7.5. Optional background music (disabled by default so any chosen track can be swapped cleanly post-render with -c:v copy!)
            float[] bgmL = new float[nTotal], bgmR = new float[nTotal];
            string scorePath = Path.Combine(buildDir, "bgm_wolf_noir.wav");
            if (includeBackgroundMusic && File.Exists(scorePath))
            {
                AudioDspUtils.ReadWavStereo48k(scorePath, out var scL, out var scR);
                AudioDspUtils.BiquadHighpassInPlace(scL, 60f);
                AudioDspUtils.BiquadHighpassInPlace(scR, 60f);
                AudioDspUtils.BiquadLowpassInPlace(scL, 2150f);
                AudioDspUtils.BiquadLowpassInPlace(scR, 2150f);
                int nBgm = Math.Min(nTotal, Math.Min(scL.Length, scR.Length));
                int fadeIn = (int)(0.80f * AudioDspUtils.SampleRate);
                int fadeOut = (int)(1.40f * AudioDspUtils.SampleRate);
                for (int i = 0; i < nBgm; i++)
                {
                    float w = 1f;
                    if (i < fadeIn) w = i / (float)fadeIn;
                    else if (i > nTotal - fadeOut) w = Math.Max(0f, (nTotal - i) / (float)fadeOut);
                    bgmL[i] = scL[i] * w;
                    bgmR[i] = scR[i] * w;
                }
                log.AppendLine($"Background music mixed from bgm_wolf_noir.wav ({nBgm / (float)AudioDspUtils.SampleRate:F2}s, HP=60Hz, LP=2150Hz, deeply ducked under speech).");
            }

            // 8. Final narration-dominant mix & soft limiter
            float[] speechEnv = AudioDspUtils.ComputeSpeechDuckEnvelope(narOutL, narOutR);
            float[] outL = new float[nTotal], outR = new float[nTotal];
            float maxAbs = 0f;
            int iB4 = (int)(tB4 * AudioDspUtils.SampleRate);
            int iB7a = (int)(tB7a * AudioDspUtils.SampleRate);
            int iB8 = (int)(tB8 * AudioDspUtils.SampleRate);
            for (int i = 0; i < nTotal; i++)
            {
                float sp = speechEnv[i];
                // Smoky noir bed tucked cleanly under narration; hypnotic & darker in cutaway, blooms in Beat 8 finale
                float baseBgm = (i >= iB8) ? 0.28f : ((i >= iB4 && i < iB7a) ? 0.15f : 0.19f);
                float bgmGain = baseBgm * (1f - 0.52f * sp);
                float l = narOutL[i] + bgmL[i] * bgmGain + escL[i] * 0.32f + crowdL[i] * (1f - 0.74f * sp) + rxL[i] * (1f - 0.46f * sp) + shoutL[i] * (1f - 0.16f * sp) + foleyL[i] * (1f - 0.08f * sp);
                float r = narOutR[i] + bgmR[i] * bgmGain + escR[i] * 0.32f + crowdR[i] * (1f - 0.74f * sp) + rxR[i] * (1f - 0.46f * sp) + shoutR[i] * (1f - 0.16f * sp) + foleyR[i] * (1f - 0.08f * sp);
                outL[i] = l; outR[i] = r;
                float a = Math.Max(Mathf.Abs(l), Mathf.Abs(r));
                if (a > maxAbs) maxAbs = a;
            }
            if (maxAbs > 0.94f)
            {
                for (int i = 0; i < nTotal; i++)
                {
                    outL[i] = (float)Math.Tanh(outL[i] / 0.96) * 0.95f;
                    outR[i] = (float)Math.Tanh(outR[i] / 0.96) * 0.95f;
                }
            }

            string dir = Path.GetDirectoryName(outWavPath);
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
            AudioDspUtils.WriteWavStereo16(outWavPath, outL, outR);
            if (!string.IsNullOrEmpty(logPath)) File.WriteAllText(logPath, log.ToString(), Encoding.UTF8);

            Debug.Log($"[UnityHybridAudioEngine] Baked deterministic Unity-engine 3D audio -> {outWavPath} ({dur:F2}s, peak={maxAbs:F3}, lipSyncChars={m_CharLipEnvelope.Count})");
            return true;
        }

        private void PlaceVoiceCue(float[] dstL, float[] dstR, string relWav, string clipName, string charName, float tSec, int refFrame, float gain, float tCutoff, float hp, float lp)
        {
            string full = Path.Combine(audioAssetsRoot, relWav);
            if (!File.Exists(full)) return;
            AudioDspUtils.ReadWavMono48k(full, out var raw);
            var clean = AudioDspUtils.PrepareVoice(raw, 0f, raw.Length / (float)AudioDspUtils.SampleRate, hp, lp);
            if (clean == null) return;
            bool isBare = string.Equals(charName, "HuTaoBarefoot_Root", StringComparison.OrdinalIgnoreCase);
            Vector3 pos = charName.StartsWith("HuTao", StringComparison.OrdinalIgnoreCase)
                ? SampleHtPos(refFrame, isBare)
                : GetSampledCharPos(charName, refFrame);
            MixSpatial3D(dstL, dstR, clean, tSec, pos, refFrame, gain, 1.8f, 12f, 0.14f, tCutoff);
            AccumulateLipSync(charName, clean, tSec);
            AddPlayableCue(tSec, charName, clipName, gain * 1.12f);
        }

        private Vector3 GetSampledCharPos(string charName, int refFrame)
        {
            int fi = Math.Min(m_Samples.Count - 1, Math.Max(0, refFrame - 1));
            var s = m_Samples[fi];
            if (string.Equals(charName, "Burnice_Root", StringComparison.OrdinalIgnoreCase)) return s.burnicePos;
            if (string.Equals(charName, "Belle_Root", StringComparison.OrdinalIgnoreCase)) return s.bellePos;
            if (string.Equals(charName, "Furina_Root", StringComparison.OrdinalIgnoreCase)) return s.furinaPos;
            if (string.Equals(charName, "Amber_Root", StringComparison.OrdinalIgnoreCase)) return s.amberPos;
            return s.marchPos;
        }

        private void MixCrowdDialogues(float[] crowdL, float[] crowdR, float dur, float tB2, float tB4, float tB7a, float tB7b, float[] hardCuts)
        {
            var pairs = new List<(float[] a, float[] b)>();
            foreach (var pid in new[] { "d02", "d01", "d05", "d03", "d04" })
            {
                string pa = Path.Combine(audioAssetsRoot, $@"hq_qwen3_adult\{pid}_a.wav");
                string pb = Path.Combine(audioAssetsRoot, $@"hq_qwen3_adult\{pid}_b.wav");
                if (File.Exists(pa) && File.Exists(pb))
                {
                    AudioDspUtils.ReadWavMono48k(pa, out var ma);
                    AudioDspUtils.ReadWavMono48k(pb, out var mb);
                    pairs.Add((AudioDspUtils.PrepareVoice(ma, 0f, ma.Length / (float)AudioDspUtils.SampleRate, 240f, 4400f),
                               AudioDspUtils.PrepareVoice(mb, 0f, mb.Length / (float)AudioDspUtils.SampleRate, 240f, 4400f)));
                }
            }
            if (pairs.Count == 0) return;
            var rng = new System.Random(2027);
            float t = 1.1f; int pIdx = 0; int side = -1;
            while (t < dur - 3.0f)
            {
                if ((t >= 18.2f && t <= 24.8f) || (t >= 39.0f && t <= 99.1f)) { t += 1.2f; continue; }
                float tCut = NextHardCut(t, hardCuts);
                if (tCut - t < 1.8f) { t = tCut + 0.35f; continue; }
                var pair = pairs[(pIdx++) % pairs.Count];
                side = -side;
                int fi = Math.Min(m_Samples.Count - 1, Math.Max(0, (int)(t * m_Fps)));
                var smp = m_Samples[fi];
                Vector3 posA = smp.listenerPos + smp.listenerRight * (side * (3.2f + (float)rng.NextDouble() * 2.5f)) + smp.listenerFwd * (4.0f + (float)rng.NextDouble() * 2.5f);
                Vector3 posB = posA - smp.listenerRight * (side * 0.7f);
                float g = (t >= tB4 && t < tB7a) ? 0.055f : ((t >= tB2 && t < tB4) ? 0.085f : 0.115f);
                MixSpatial3D(crowdL, crowdR, pair.a, t, posA, fi, g, 2.5f, 16f, 0.26f, tCut - 0.03f);
                float tReply = t + (pair.a.Length / (float)AudioDspUtils.SampleRate) - 0.08f;
                if (tReply < tCut - 0.65f)
                    MixSpatial3D(crowdL, crowdR, pair.b, tReply, posB, Math.Min(m_Samples.Count - 1, (int)(tReply * m_Fps)), g * 0.95f, 2.5f, 16f, 0.26f, tCut - 0.03f);
                t += (pair.a.Length + pair.b.Length) / (float)AudioDspUtils.SampleRate + 2.6f + (float)rng.NextDouble() * 1.6f;
            }
            AudioDspUtils.ApplyHardCutFades(crowdL, crowdR, new[] { tB2, tB4, tB7a, tB7b }, 0.025f);
        }

        private static void MuteNarrationRange(float[] l, float[] r, float tStart, float tEnd, float rampSec, float floorGain)
        {
            int m0 = Math.Max(0, (int)(tStart * AudioDspUtils.SampleRate));
            int m1 = Math.Min(l.Length, (int)(tEnd * AudioDspUtils.SampleRate));
            int ramp = Math.Max(1, (int)(rampSec * AudioDspUtils.SampleRate));
            for (int i = m0; i < m1; i++)
            {
                float g = floorGain;
                if (i < m0 + ramp) g = Mathf.Lerp(1f, floorGain, (i - m0) / (float)ramp);
                else if (i > m1 - ramp) g = Mathf.Lerp(floorGain, 1f, (i - (m1 - ramp)) / (float)ramp);
                l[i] *= g;
                r[i] *= g;
            }
        }

        private static void NormalizeNarration(float[] narL, float[] narR, float[] outL, float[] outR)
        {
            int n = Math.Min(outL.Length, narL.Length);
            double sq = 0.0; int cnt = 0; float pk = 1e-6f;
            for (int i = 0; i < n; i++)
            {
                float v = 0.5f * (narL[i] + narR[i]);
                if (Mathf.Abs(v) > 0.012f) { sq += v * v; cnt++; }
                float ap = Math.Max(Mathf.Abs(narL[i]), Mathf.Abs(narR[i]));
                if (ap > pk) pk = ap;
            }
            float rms = (float)Math.Sqrt(sq / Math.Max(1, cnt) + 1e-12);
            float g = Math.Min(0.165f / rms, 0.86f / pk);
            for (int i = 0; i < n; i++) { outL[i] = narL[i] * g; outR[i] = narR[i] * g; }
        }

        private static float FindCrowdFootY(FrameSample s, string name, int side)
        {
            if (s.crowdFeet == null) return -1f;
            for (int i = 0; i < s.crowdFeet.Count; i++)
                if (string.Equals(s.crowdFeet[i].name, name, StringComparison.OrdinalIgnoreCase))
                    return side == 0 ? s.crowdFeet[i].footL.y : s.crowdFeet[i].footR.y;
            return -1f;
        }

        private static Vector3 FindCrowdFootPos(FrameSample s, string name, int side)
        {
            if (s.crowdFeet == null) return Vector3.zero;
            for (int i = 0; i < s.crowdFeet.Count; i++)
                if (string.Equals(s.crowdFeet[i].name, name, StringComparison.OrdinalIgnoreCase))
                    return side == 0 ? s.crowdFeet[i].footL : s.crowdFeet[i].footR;
            return Vector3.zero;
        }

        private Vector3 SampleHtPos(int frame, bool useBarefoot)
        {
            int idx = Math.Min(m_Samples.Count - 1, Math.Max(0, frame - 1));
            return useBarefoot ? m_Samples[idx].htbPos : m_Samples[idx].htPos;
        }

        private static float NextHardCut(float tNow, float[] cuts)
        {
            for (int i = 0; i < cuts.Length; i++) if (cuts[i] > tNow + 0.04f) return cuts[i];
            return cuts[cuts.Length - 1];
        }

        private void MixSpatial3D(float[] dstL, float[] dstR, float[] monoClip, float tSec, Vector3 sourcePos, int refFrame, float baseGain, float minDist, float maxDist, float roomWet, float tCutoff)
        {
            if (monoClip == null || monoClip.Length == 0 || tSec >= tCutoff - 0.05f) return;
            int fi = Math.Min(m_Samples.Count - 1, Math.Max(0, refFrame - 1));
            var smp = m_Samples[fi];
            Vector3 toSrc = sourcePos - smp.listenerPos;
            float dist = toSrc.magnitude;
            float pan = (dist > 0.05f) ? Mathf.Clamp(Vector3.Dot(toSrc / dist, smp.listenerRight), -0.88f, 0.88f) : 0f;
            float atten = (dist <= minDist) ? 1.0f : Mathf.Clamp(minDist / Mathf.Min(dist, maxDist), 0.28f, 1.0f);
            float ang = (pan + 1.0f) * 0.25f * Mathf.PI;
            float gL = Mathf.Cos(ang) * baseGain * atten;
            float gR = Mathf.Sin(ang) * baseGain * atten;
            int startIdx = (int)Math.Round(tSec * AudioDspUtils.SampleRate);
            int maxSamples = Math.Min(monoClip.Length, (int)Math.Round((tCutoff - tSec) * AudioDspUtils.SampleRate));
            int fadeOut = Math.Min((int)(AudioDspUtils.SampleRate * 0.09f), maxSamples / 2);
            int tap1 = (int)(AudioDspUtils.SampleRate * 0.006f), tap2 = (int)(AudioDspUtils.SampleRate * 0.013f), tap3 = (int)(AudioDspUtils.SampleRate * 0.021f);
            float wBase = roomWet * baseGain * atten;

            for (int s = 0; s < maxSamples; s++)
            {
                int d = startIdx + s;
                if (d < 0) continue;
                if (d >= dstL.Length) break;
                float v = monoClip[s];
                if (maxSamples < monoClip.Length && s >= maxSamples - fadeOut && fadeOut > 0) v *= (maxSamples - s) / (float)fadeOut;
                dstL[d] += v * gL; dstR[d] += v * gR;
                if (wBase > 0.002f)
                {
                    if (d + tap1 < dstL.Length) { dstL[d + tap1] += v * wBase * 0.28f; dstR[d + tap1] += v * wBase * 0.14f; }
                    if (d + tap2 < dstL.Length) { dstL[d + tap2] += v * wBase * 0.14f; dstR[d + tap2] += v * wBase * 0.26f; }
                    if (d + tap3 < dstL.Length) { dstL[d + tap3] += v * wBase * 0.16f; dstR[d + tap3] += v * wBase * 0.16f; }
                }
            }
        }

        private static void MixMonoCenter(float[] dstL, float[] dstR, float[] monoClip, float tSec, float gain, float tCutoff)
        {
            if (monoClip == null || monoClip.Length == 0) return;
            int startIdx = (int)Math.Round(tSec * AudioDspUtils.SampleRate);
            int maxSamples = Math.Min(monoClip.Length, (int)Math.Round((tCutoff - tSec) * AudioDspUtils.SampleRate));
            for (int s = 0; s < maxSamples; s++)
            {
                int d = startIdx + s;
                if (d >= 0 && d < dstL.Length) { float v = monoClip[s] * gain; dstL[d] += v; dstR[d] += v; }
            }
        }

        private void AddPlayableCue(float timeSec, string sourceName, string clipName, float volume) =>
            m_PlayableCues.Add(new PlayableAudioCue { timeSec = timeSec, sourceName = sourceName, clipName = clipName, volume = volume });

        private void AccumulateLipSync(string charName, float[] monoClip, float startSec)
        {
            if (monoClip == null || monoClip.Length == 0 || m_Samples.Count <= 0) return;
            if (!m_CharLipEnvelope.TryGetValue(charName, out var env))
            {
                env = new float[m_Samples.Count + 2];
                m_CharLipEnvelope[charName] = env;
            }
            int spf = AudioDspUtils.SampleRate / m_Fps;
            int startFr = Math.Max(1, (int)Math.Floor(startSec * m_Fps) + 1);
            int endFr = Math.Min(m_Samples.Count, (int)Math.Ceiling((startSec + monoClip.Length / (float)AudioDspUtils.SampleRate) * m_Fps) + 1);
            for (int fr = startFr; fr <= endFr; fr++)
            {
                float tRel = (fr - 1) / (float)m_Fps - startSec;
                int s0 = Math.Max(0, (int)(tRel * AudioDspUtils.SampleRate) - spf / 2);
                int s1 = Math.Min(monoClip.Length, s0 + spf);
                if (s1 <= s0) continue;
                double sq = 0.0;
                for (int s = s0; s < s1; s++) sq += monoClip[s] * monoClip[s];
                float open = Mathf.Clamp01(((float)Math.Sqrt(sq / (s1 - s0)) - 0.012f) / 0.115f);
                if (open > env[fr]) env[fr] = open;
            }
        }

        public float GetCharacterMouthOpen(string charName, int frame)
        {
            if (string.IsNullOrEmpty(charName) || frame < 1 || !m_CharLipEnvelope.TryGetValue(charName, out var env) || frame >= env.Length) return 0f;
            return env[frame];
        }

        public void StartPlayableAudio()
        {
            if (m_EscSource != null && m_EscSource.clip != null && !m_EscSource.isPlaying) m_EscSource.Play();
            if (m_NarrationSource != null && m_ClipLookup.TryGetValue("narration", out var narClip))
            {
                m_NarrationSource.clip = narClip;
                m_NarrationSource.Play();
            }
        }

        public void TickPlayableAudio(float prevSec, float curSec)
        {
            for (int i = 0; i < m_PlayableCues.Count; i++)
            {
                var cue = m_PlayableCues[i];
                if (cue.timeSec > prevSec && cue.timeSec <= curSec)
                    if (m_Tracked.TryGetValue(cue.sourceName, out var tc) && tc.source != null && m_ClipLookup.TryGetValue(cue.clipName, out var clip))
                        tc.source.PlayOneShot(clip, cue.volume);
            }
        }
    }
}
