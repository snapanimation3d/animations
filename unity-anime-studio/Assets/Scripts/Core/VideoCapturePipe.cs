using System;
using System.Diagnostics;
using System.IO;
using UnityEngine;
using Debug = UnityEngine.Debug;

namespace AnimeStudio.Core
{
    /// <summary>
    /// Reusable offline GPU frame capture & live FFmpeg stdin encoder.
    /// Completely decoupled from characters, audio synthesis, and episode logic.
    /// </summary>
    public sealed class VideoCapturePipe : IDisposable
    {
        private readonly Camera m_Camera;
        private readonly int m_Width;
        private readonly int m_Height;
        private readonly RenderTexture m_RT;
        private readonly Texture2D m_ReadTex;
        private Process m_FfmpegProc;
        private Stream m_FfmpegStdin;
        private bool m_Disposed;

        public VideoCapturePipe(Camera camera, int width, int height, bool isReviewMode)
        {
            m_Camera = camera;
            m_Width = width;
            m_Height = height;
            m_RT = new RenderTexture(width, height, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB)
            {
                antiAliasing = isReviewMode ? 2 : 4
            };
            m_RT.Create();
            m_ReadTex = new Texture2D(width, height, TextureFormat.RGB24, false, false);
        }

        public void StartFfmpeg(string ffmpegExe, string outputPath, int fps, bool isReviewMode, string audioWavPath, string captionsAssPath)
        {
            string outDir = Path.GetDirectoryName(outputPath);
            if (!string.IsNullOrEmpty(outDir)) Directory.CreateDirectory(outDir);

            string vf = "vflip";
            if (!string.IsNullOrEmpty(captionsAssPath) && File.Exists(captionsAssPath))
            {
                string esc = captionsAssPath.Replace("\\", "/").Replace(":", "\\:");
                vf = $"vflip,ass='{esc}'";
            }

            string preset = isReviewMode ? "veryfast" : "medium";
            string crf = isReviewMode ? "20" : "17";
            string audioArgs = (!string.IsNullOrEmpty(audioWavPath) && File.Exists(audioWavPath))
                ? $"-i \"{audioWavPath}\" -map 0:v:0 -map 1:a:0 -c:a aac -b:a 192k -shortest"
                : "-an";

            string args = $"-y -v warning -f rawvideo -pix_fmt rgb24 -s {m_Width}x{m_Height} -r {fps} -i pipe:0 {audioArgs} -vf \"{vf}\" -c:v libx264 -preset {preset} -crf {crf} -pix_fmt yuv420p -movflags +faststart \"{outputPath}\"";
            var psi = new ProcessStartInfo
            {
                FileName = ffmpegExe,
                Arguments = args,
                UseShellExecute = false,
                RedirectStandardInput = true,
                RedirectStandardError = true,
                CreateNoWindow = true,
            };
            m_FfmpegProc = Process.Start(psi);
            m_FfmpegProc.ErrorDataReceived += (_, e) => { if (!string.IsNullOrEmpty(e.Data)) Debug.LogWarning($"[ffmpeg] {e.Data}"); };
            m_FfmpegProc.BeginErrorReadLine();
            m_FfmpegStdin = m_FfmpegProc.StandardInput.BaseStream;
            Debug.Log($"[VideoCapturePipe] Started live FFmpeg GPU pipe -> {outputPath}");
        }

        public void CapturePng(string pngPath)
        {
            RenderIntoReadTex(applyPixels: true);
            File.WriteAllBytes(pngPath, m_ReadTex.EncodeToPNG());
        }

        public void CaptureAndPipeFrame()
        {
            RenderIntoReadTex(applyPixels: false);
            byte[] raw = m_ReadTex.GetRawTextureData();
            m_FfmpegStdin.Write(raw, 0, raw.Length);
        }

        private void RenderIntoReadTex(bool applyPixels)
        {
            m_Camera.targetTexture = m_RT;
            m_Camera.Render();
            var prev = RenderTexture.active;
            RenderTexture.active = m_RT;
            m_ReadTex.ReadPixels(new Rect(0, 0, m_Width, m_Height), 0, 0, false);
            if (applyPixels) m_ReadTex.Apply(false, false);
            RenderTexture.active = prev;
            m_Camera.targetTexture = null;
        }

        public void StopFfmpeg()
        {
            if (m_FfmpegStdin != null)
            {
                try { m_FfmpegStdin.Flush(); m_FfmpegStdin.Close(); } catch { }
                m_FfmpegStdin = null;
            }
            if (m_FfmpegProc != null)
            {
                m_FfmpegProc.WaitForExit();
                Debug.Log($"[VideoCapturePipe] FFmpeg exit code = {m_FfmpegProc.ExitCode}");
                m_FfmpegProc.Dispose();
                m_FfmpegProc = null;
            }
        }

        public void Dispose()
        {
            if (m_Disposed) return;
            m_Disposed = true;
            StopFfmpeg();
            if (m_RT != null) { m_RT.Release(); UnityEngine.Object.Destroy(m_RT); }
            if (m_ReadTex != null) UnityEngine.Object.Destroy(m_ReadTex);
        }
    }
}
