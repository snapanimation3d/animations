using System;
using System.IO;
using System.Text;
using UnityEngine;

namespace AnimeStudio.Core
{
    /// <summary>
    /// Reusable audio file I/O & signal-processing utilities (zero episode-specific logic).
    /// Supports PCM16 / PCM24 / PCM32 / Float32 RIFF WAV loading with auto-resampling to 48kHz,
    /// biquad EQ/filters, transient hit extraction, crossfade looping, and smooth voice-activity ducking.
    /// </summary>
    public static class AudioDspUtils
    {
        public const int SampleRate = 48000;

        public static void ReadWavMono48k(string path, out float[] mono)
        {
            ReadWavStereo48k(path, out var l, out var r);
            mono = new float[l.Length];
            for (int i = 0; i < l.Length; i++) mono[i] = 0.5f * (l[i] + r[i]);
        }

        public static void ReadWavStereo48k(string path, out float[] outL, out float[] outR)
        {
            using var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
            using var br = new BinaryReader(fs);
            br.ReadBytes(12); // RIFF + size + WAVE
            int fmtTag = 1, channels = 1, sr = 48000, bits = 16;
            byte[] dataBytes = null;
            while (fs.Position + 8 <= fs.Length)
            {
                string cid = Encoding.ASCII.GetString(br.ReadBytes(4));
                int csz = br.ReadInt32();
                long nextPos = fs.Position + csz + (csz & 1);
                if (cid == "fmt ")
                {
                    fmtTag = br.ReadUInt16();
                    channels = br.ReadUInt16();
                    sr = br.ReadInt32();
                    br.ReadInt32(); // byteRate
                    br.ReadUInt16(); // blockAlign
                    bits = br.ReadUInt16();
                }
                else if (cid == "data")
                {
                    dataBytes = br.ReadBytes(csz);
                }
                fs.Position = Math.Min(fs.Length, nextPos);
            }
            if (dataBytes == null || channels <= 0)
            {
                outL = Array.Empty<float>();
                outR = Array.Empty<float>();
                return;
            }

            int bytesPerSample = Math.Max(1, bits / 8);
            int frameCount = dataBytes.Length / (bytesPerSample * channels);
            float[] rawL = new float[frameCount];
            float[] rawR = new float[frameCount];
            int p = 0;
            for (int i = 0; i < frameCount; i++)
            {
                float ch0 = ReadSample(dataBytes, p, fmtTag, bits);
                float ch1 = (channels >= 2) ? ReadSample(dataBytes, p + bytesPerSample, fmtTag, bits) : ch0;
                rawL[i] = ch0;
                rawR[i] = ch1;
                p += bytesPerSample * channels;
            }

            if (sr == SampleRate)
            {
                outL = rawL;
                outR = rawR;
                return;
            }
            int dstCount = (int)Math.Round(frameCount * (SampleRate / (double)sr));
            outL = new float[dstCount];
            outR = new float[dstCount];
            double ratio = sr / (double)SampleRate;
            for (int i = 0; i < dstCount; i++)
            {
                double srcPos = i * ratio;
                int i0 = Math.Min(frameCount - 1, (int)srcPos);
                int i1 = Math.Min(frameCount - 1, i0 + 1);
                float t = (float)(srcPos - i0);
                outL[i] = rawL[i0] + (rawL[i1] - rawL[i0]) * t;
                outR[i] = rawR[i0] + (rawR[i1] - rawR[i0]) * t;
            }
        }

        private static float ReadSample(byte[] buf, int off, int fmtTag, int bits)
        {
            if (fmtTag == 3 && bits == 32) return BitConverter.ToSingle(buf, off);
            if (bits == 16) return BitConverter.ToInt16(buf, off) / 32768f;
            if (bits == 24)
            {
                int v = buf[off] | (buf[off + 1] << 8) | (buf[off + 2] << 16);
                if ((v & 0x800000) != 0) v |= unchecked((int)0xFF000000);
                return v / 8388608f;
            }
            if (bits == 32) return BitConverter.ToInt32(buf, off) / 2147483648f;
            return (buf[off] - 128) / 128f;
        }

        public static void WriteWavStereo16(string path, float[] l, float[] r)
        {
            int n = l.Length;
            int dataBytes = n * 4;
            using var fs = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 20);
            using var bw = new BinaryWriter(fs);
            bw.Write(Encoding.ASCII.GetBytes("RIFF"));
            bw.Write(36 + dataBytes);
            bw.Write(Encoding.ASCII.GetBytes("WAVE"));
            bw.Write(Encoding.ASCII.GetBytes("fmt "));
            bw.Write(16);
            bw.Write((ushort)1);
            bw.Write((ushort)2);
            bw.Write(SampleRate);
            bw.Write(SampleRate * 4);
            bw.Write((ushort)4);
            bw.Write((ushort)16);
            bw.Write(Encoding.ASCII.GetBytes("data"));
            bw.Write(dataBytes);
            byte[] block = new byte[4096 * 4];
            int pos = 0;
            while (pos < n)
            {
                int chunk = Math.Min(4096, n - pos);
                int bp = 0;
                for (int i = 0; i < chunk; i++)
                {
                    short sl = (short)Math.Round(Mathf.Clamp(l[pos + i], -0.999f, 0.999f) * 32767f);
                    short sr = (short)Math.Round(Mathf.Clamp(r[pos + i], -0.999f, 0.999f) * 32767f);
                    block[bp++] = (byte)(sl & 0xFF); block[bp++] = (byte)((sl >> 8) & 0xFF);
                    block[bp++] = (byte)(sr & 0xFF); block[bp++] = (byte)((sr >> 8) & 0xFF);
                }
                bw.Write(block, 0, bp);
                pos += chunk;
            }
        }

        public static float[] PrepareVoice(float[] raw, float s0, float s1, float hpHz, float lpHz)
        {
            var seg = SliceMonoRms(raw, s0, s1, 0.10f, 0.015f, 0.025f);
            if (seg == null) return null;
            BiquadHighpassInPlace(seg, hpHz);
            BiquadLowpassInPlace(seg, lpHz);
            return seg;
        }

        public static float[] SliceMonoRms(float[] src, float s0, float s1, float targetRms, float fiSec, float foSec)
        {
            int a = Math.Max(0, (int)(s0 * SampleRate));
            int b = Math.Min(src.Length, (int)(s1 * SampleRate));
            if (b - a < 100) return null;
            while (a < b - 100 && Mathf.Abs(src[a]) < 0.006f) a++;
            while (b > a + 100 && Mathf.Abs(src[b - 1]) < 0.006f) b--;
            a = Math.Max(0, a - (int)(SampleRate * 0.015f));
            b = Math.Min(src.Length, b + (int)(SampleRate * 0.030f));

            int len = b - a;
            var seg = new float[len];
            double sq = 0.0;
            for (int i = 0; i < len; i++) { seg[i] = src[a + i]; sq += seg[i] * seg[i]; }
            float rms = (float)Math.Sqrt(sq / len + 1e-12);
            float g = targetRms / rms;
            ApplyFade(seg, fiSec, foSec, g);
            return seg;
        }

        public static float[] SliceMonoPeak(float[] src, float s0, float s1, float targetPk, float fiSec, float foSec)
        {
            int a = Math.Max(0, (int)(s0 * SampleRate));
            int b = Math.Min(src.Length, (int)(s1 * SampleRate));
            if (b - a < 64) return null;
            int len = b - a;
            var seg = new float[len];
            float pk = 1e-6f;
            for (int i = 0; i < len; i++) { seg[i] = src[a + i]; float av = Mathf.Abs(seg[i]); if (av > pk) pk = av; }
            ApplyFade(seg, fiSec, foSec, targetPk / pk);
            return seg;
        }

        private static void ApplyFade(float[] seg, float fiSec, float foSec, float gain)
        {
            int len = seg.Length;
            int fi = Math.Min((int)(SampleRate * fiSec), len / 4);
            int fo = Math.Min((int)(SampleRate * foSec), len / 2);
            for (int i = 0; i < len; i++)
            {
                float w = 1f;
                if (fi > 0 && i < fi) w *= i / (float)fi;
                if (fo > 0 && i >= len - fo) w *= (len - 1 - i) / (float)fo;
                seg[i] *= gain * w;
            }
        }

        public static System.Collections.Generic.List<float[]> LoadTransientHits(
            string wavPath, float t0, float t1, float hpHz, float lpHz,
            float thrFrac, float minGapSec, int maxHits, float preSec, float postSec)
        {
            var hits = new System.Collections.Generic.List<float[]>();
            if (!File.Exists(wavPath)) return hits;
            ReadWavMono48k(wavPath, out var raw);
            BiquadHighpassInPlace(raw, hpHz);
            BiquadLowpassInPlace(raw, lpHz);
            int s0 = Math.Max(0, (int)(t0 * SampleRate));
            int s1 = Math.Min(raw.Length, (int)(t1 * SampleRate));
            if (s1 - s0 < 1000) return hits;

            int win = (int)(SampleRate * 0.012f);
            float[] env = new float[s1 - s0];
            double acc = 0.0;
            float maxEnv = 1e-6f;
            for (int i = 0; i < env.Length; i++)
            {
                acc += Mathf.Abs(raw[s0 + i]);
                if (i >= win) acc -= Mathf.Abs(raw[s0 + i - win]);
                env[i] = (float)(acc / win);
                if (env[i] > maxEnv) maxEnv = env[i];
            }

            int idx = (int)(SampleRate * 0.05f);
            int postN = (int)(SampleRate * postSec);
            int preN = (int)(SampleRate * preSec);
            while (idx < env.Length - postN && hits.Count < maxHits)
            {
                if (env[idx] > maxEnv * thrFrac)
                {
                    int pkI = idx;
                    int look = Math.Min(env.Length - 1, idx + (int)(SampleRate * 0.08f));
                    for (int k = idx; k <= look; k++) if (env[k] > env[pkI]) pkI = k;
                    var clip = SliceMonoPeak(raw, (s0 + pkI - preN) / (float)SampleRate, (s0 + pkI + postN) / (float)SampleRate, 0.78f, 0.003f, 0.025f);
                    if (clip != null) hits.Add(clip);
                    idx = pkI + (int)(SampleRate * minGapSec);
                }
                else idx += (int)(SampleRate * 0.008f);
            }
            return hits;
        }

        public static int FindFirstAbove(float[] x, float thr)
        {
            for (int i = 0; i < x.Length; i++)
                if (Mathf.Abs(x[i]) > thr) return i;
            return 0;
        }

        public static void LoopCrossfadeStereo(float[] srcL, float[] srcR, float[] dstL, float[] dstR, float fadeSec)
        {
            int trim = (int)(SampleRate * 0.4f);
            int coreLen = (srcL.Length > 3 * trim) ? (srcL.Length - 2 * trim) : srcL.Length;
            int offset = (srcL.Length > 3 * trim) ? trim : 0;
            int fade = Math.Min((int)(SampleRate * fadeSec), coreLen / 4);
            int step = coreLen - fade;
            int pos = 0;
            bool first = true;
            while (pos < dstL.Length)
            {
                int n = Math.Min(coreLen, dstL.Length - pos);
                for (int i = 0; i < n; i++)
                {
                    float w = 1f;
                    if (!first && i < fade) w *= Mathf.Sin(0.5f * Mathf.PI * i / fade);
                    if (pos + coreLen < dstL.Length && i >= coreLen - fade) w *= Mathf.Cos(0.5f * Mathf.PI * (i - (coreLen - fade)) / fade);
                    dstL[pos + i] += srcL[offset + i] * w;
                    dstR[pos + i] += srcR[offset + i] * w;
                }
                pos += step;
                first = false;
            }
        }

        public static void ApplyHardCutFades(float[] l, float[] r, float[] cuts, float fadeSec)
        {
            int fn = (int)(SampleRate * fadeSec);
            foreach (float hc in cuts)
            {
                int ic = (int)Math.Round(hc * SampleRate);
                if (ic <= fn || ic >= l.Length - fn) continue;
                for (int k = 0; k < fn; k++)
                {
                    float wOut = 1f - k / (float)fn;
                    float wIn = k / (float)fn;
                    l[ic - fn + k] *= wOut; r[ic - fn + k] *= wOut;
                    l[ic + k] *= wIn; r[ic + k] *= wIn;
                }
            }
        }

        public static float[] ComputeSpeechDuckEnvelope(float[] narL, float[] narR)
        {
            int n = narL.Length;
            float[] env = new float[n];
            int win = (int)(SampleRate * 0.08f);
            double acc = 0.0;
            for (int i = 0; i < n; i++)
            {
                float v = 0.5f * (Mathf.Abs(narL[i]) + Mathf.Abs(narR[i]));
                acc += v * v;
                if (i >= win)
                {
                    float vp = 0.5f * (Mathf.Abs(narL[i - win]) + Mathf.Abs(narR[i - win]));
                    acc -= vp * vp;
                }
                float rms = (float)Math.Sqrt(Math.Max(0.0, acc / win));
                env[i] = Mathf.Clamp01((rms - 0.008f) / 0.028f);
            }
            int sm = (int)(SampleRate * 0.24f);
            float[] smooth = new float[n];
            double sAcc = 0.0;
            for (int i = 0; i < n; i++)
            {
                sAcc += env[i];
                if (i >= sm) sAcc -= env[i - sm];
                int outI = Math.Max(0, i - sm / 2);
                smooth[outI] = Mathf.Clamp01((float)(sAcc / Math.Min(i + 1, sm)) * 1.15f);
            }
            return smooth;
        }

        public static void NormalizeRmsInPlace(float[] l, float[] r, float targetRms)
        {
            double sq = 0.0;
            for (int i = 0; i < l.Length; i++) sq += 0.5 * (l[i] * l[i] + r[i] * r[i]);
            float rms = (float)Math.Sqrt(sq / Math.Max(1, l.Length) + 1e-12);
            float g = targetRms / rms;
            for (int i = 0; i < l.Length; i++) { l[i] *= g; r[i] *= g; }
        }

        public static void BiquadHighpassInPlace(float[] x, float fc)
        {
            double w0 = 2.0 * Math.PI * fc / SampleRate;
            double cosW = Math.Cos(w0), sinW = Math.Sin(w0), alpha = sinW / (2.0 * 0.70710678);
            double a0 = 1.0 + alpha;
            ApplyBiquad(x, (1.0 + cosW) * 0.5 / a0, -(1.0 + cosW) / a0, (1.0 + cosW) * 0.5 / a0, -2.0 * cosW / a0, (1.0 - alpha) / a0);
        }

        public static void BiquadLowpassInPlace(float[] x, float fc)
        {
            double w0 = 2.0 * Math.PI * fc / SampleRate;
            double cosW = Math.Cos(w0), sinW = Math.Sin(w0), alpha = sinW / (2.0 * 0.70710678);
            double a0 = 1.0 + alpha;
            ApplyBiquad(x, (1.0 - cosW) * 0.5 / a0, (1.0 - cosW) / a0, (1.0 - cosW) * 0.5 / a0, -2.0 * cosW / a0, (1.0 - alpha) / a0);
        }

        private static void ApplyBiquad(float[] x, double b0, double b1, double b2, double a1, double a2)
        {
            double x1 = 0, x2 = 0, y1 = 0, y2 = 0;
            for (int i = 0; i < x.Length; i++)
            {
                double x0 = x[i];
                double y0 = b0 * x0 + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2;
                x2 = x1; x1 = x0; y2 = y1; y1 = y0;
                x[i] = (float)y0;
            }
        }
    }
}
