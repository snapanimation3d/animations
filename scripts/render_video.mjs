#!/usr/bin/env node
/**
 * Deterministic Headless Chrome + Three.js -> FFmpeg video renderer.
 * Steps window.__renderFrame(t) frame-by-frame and pipes PNG frames directly
 * into FFmpeg along with master_audio.wav to produce a crisp 9:16 Shorts MP4.
 */

import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const STUDIO_ROOT = path.resolve(__dirname, '..');

function parseArgs(argv) {
  const args = {
    episodeDir: null,
    buildDir: null,
    outFile: null,
    width: 1080,
    height: 1920,
    fps: 30,
    stillsOnly: false,
    crf: 18,
  };
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--episode-dir') args.episodeDir = path.resolve(argv[++i]);
    else if (a === '--build-dir') args.buildDir = path.resolve(argv[++i]);
    else if (a === '--out') args.outFile = path.resolve(argv[++i]);
    else if (a === '--width') args.width = Number(argv[++i]);
    else if (a === '--height') args.height = Number(argv[++i]);
    else if (a === '--fps') args.fps = Number(argv[++i]);
    else if (a === '--crf') args.crf = Number(argv[++i]);
    else if (a === '--stills-only') args.stillsOnly = true;
  }
  if (!args.episodeDir || !args.buildDir) {
    console.error('Usage: node render_video.mjs --episode-dir <dir> --build-dir <dir> [--out <mp4>] [--width 1080] [--height 1920] [--fps 30] [--stills-only]');
    process.exit(1);
  }
  if (!args.outFile) args.outFile = path.join(args.buildDir, 'final_short.mp4');
  return args;
}

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
};

function startStaticServer(roots) {
  return new Promise((resolve) => {
    const server = http.createServer((req, res) => {
      const urlPath = decodeURIComponent((req.url || '/').split('?')[0]);
      let filePath = null;
      if (urlPath.startsWith('/__build/')) {
        filePath = path.join(roots.buildDir, urlPath.slice('/__build/'.length));
      } else if (urlPath.startsWith('/__episode/')) {
        filePath = path.join(roots.episodeDir, urlPath.slice('/__episode/'.length));
      } else {
        filePath = path.join(STUDIO_ROOT, urlPath.replace(/^\/+/, ''));
      }

      if (!fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
        res.writeHead(404);
        res.end('Not found');
        return;
      }
      const ext = path.extname(filePath).toLowerCase();
      res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
      fs.createReadStream(filePath).pipe(res);
    });
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      resolve({ server, baseUrl: `http://127.0.0.1:${port}` });
    });
  });
}

async function main() {
  const opts = parseArgs(process.argv);
  const { server, baseUrl } = await startStaticServer({
    episodeDir: opts.episodeDir,
    buildDir: opts.buildDir,
  });

  const chromeCandidates = [
    process.env.CHROME_PATH,
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, 'Google', 'Chrome', 'Application', 'chrome.exe'),
  ].filter(Boolean);
  const chromePath = chromeCandidates.find((p) => fs.existsSync(p));
  const useSoftware = process.argv.includes('--swiftshader') || (process.platform === 'linux' && !process.env.DISPLAY && !fs.existsSync('/dev/dri/renderD128'));

  const launchArgs = [
    '--no-sandbox',
    '--disable-setuid-sandbox',
    '--disable-dev-shm-usage',
    '--enable-webgl',
    '--ignore-gpu-blocklist',
    '--hide-scrollbars',
  ];
  if (useSoftware) {
    launchArgs.push('--use-gl=angle', '--use-angle=swiftshader');
  }

  console.log(`[render] Launching Chrome (${useSoftware ? 'SwiftShader CPU' : 'Hardware GPU WebGL'})...`);
  const browser = await chromium.launch({
    ...(chromePath ? { executablePath: chromePath } : {}),
    headless: true,
    args: launchArgs,
  });

  try {
    const page = await browser.newPage({
      viewport: { width: opts.width, height: opts.height },
      deviceScaleFactor: 1,
    });

    page.on('console', (msg) => {
      if (msg.type() === 'error') console.error('[browser error]', msg.text());
    });
    page.on('pageerror', (err) => console.error('[pageerror]', err));

    await page.goto(`${baseUrl}/renderer/index.html`, { waitUntil: 'networkidle' });

    const info = await page.evaluate(async (cfg) => window.__initEpisode(cfg), {
      sceneUrl: `${baseUrl}/__episode/scene.js`,
      timelineUrl: `${baseUrl}/__build/timeline.json`,
      width: opts.width,
      height: opts.height,
    });

    const stillsDir = path.join(opts.buildDir, 'stills');
    fs.mkdirSync(stillsDir, { recursive: true });

    if (opts.stillsOnly) {
      console.log(`[render] Capturing ${info.beats.length} beat QA stills at ${opts.width}x${opts.height}...`);
      for (const beat of info.beats) {
        const sampleT = Math.min(info.duration - 0.1, beat.start + Math.min(1.4, (beat.end - beat.start) * 0.45));
        await page.evaluate((t) => window.__renderFrame(t), sampleT);
        const outPng = path.join(stillsDir, `${beat.id}.png`);
        await page.screenshot({ path: outPng, type: 'png' });
        console.log(`  -> ${beat.id} @ ${sampleT.toFixed(2)}s -> ${outPng}`);
      }
      return;
    }

    const totalFrames = Math.ceil(info.duration * opts.fps);
    const audioPath = path.join(opts.buildDir, 'master_audio.wav');
    const hasAudio = fs.existsSync(audioPath);

    console.log(`[render] Rendering ${totalFrames} frames (${info.duration.toFixed(2)}s @ ${opts.fps}fps, ${opts.width}x${opts.height}) -> ${opts.outFile}`);

    const ffArgs = [
      '-y',
      '-v', 'error',
      '-f', 'image2pipe',
      '-vcodec', 'mjpeg',
      '-r', String(opts.fps),
      '-i', '-',
    ];
    if (hasAudio) {
      ffArgs.push('-i', audioPath);
    }
    ffArgs.push(
      '-c:v', 'libx264',
      '-preset', 'fast',
      '-crf', String(opts.crf),
      '-pix_fmt', 'yuv420p',
      '-movflags', '+faststart',
    );
    if (hasAudio) {
      ffArgs.push('-c:a', 'aac', '-b:a', '192k', '-shortest');
    }
    ffArgs.push(opts.outFile);

    const ff = spawn('ffmpeg', ffArgs, { stdio: ['pipe', 'inherit', 'inherit'] });
    let ffError = null;
    ff.on('error', (e) => { ffError = e; });

    const beatSampleTimes = new Map();
    for (const beat of info.beats) {
      const targetFrame = Math.floor(Math.min(info.duration - 0.1, beat.start + (beat.end - beat.start) * 0.45) * opts.fps);
      beatSampleTimes.set(targetFrame, beat.id);
    }

    const t0 = Date.now();
    for (let f = 0; f < totalFrames; f++) {
      if (ffError) throw ffError;
      const t = f / opts.fps;
      await page.evaluate((timeSec) => window.__renderFrame(timeSec), t);
      const buf = await page.screenshot({ type: 'jpeg', quality: 94 });

      if (beatSampleTimes.has(f)) {
        fs.writeFileSync(path.join(stillsDir, `${beatSampleTimes.get(f)}.jpg`), buf);
      }

      if (!ff.stdin.write(buf)) {
        await new Promise((r) => ff.stdin.once('drain', r));
      }

      if (f % (opts.fps * 5) === 0 || f === totalFrames - 1) {
        const pct = (((f + 1) / totalFrames) * 100).toFixed(1);
        const elapsed = ((Date.now() - t0) / 1000).toFixed(1);
        const fpsEff = ((f + 1) / Math.max(0.1, (Date.now() - t0) / 1000)).toFixed(1);
        console.log(`[render] ${f + 1}/${totalFrames} (${pct}%) | ${elapsed}s elapsed | ${fpsEff} fps`);
      }
    }

    ff.stdin.end();
    const code = await new Promise((resolve) => ff.on('close', resolve));
    if (code !== 0) throw new Error(`ffmpeg exited with code ${code}`);
    console.log(`[render] Complete -> ${opts.outFile}`);
  } finally {
    await browser.close();
    server.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
