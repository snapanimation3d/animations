#!/usr/bin/env node
/**
 * Reusable Kyoko3D 1080x1920 Multi-Shot & 6-Frame Motion-Strip QA Capturer.
 *
 * Captures:
 *  1) Evenly spaced 1080x1920 QA stills per beat (for geometry, scale, face & HUD inspection).
 *  2) 6-frame sequential motion contact strips (`strip_XX_<beat>.jpg`, 3x2 grid of 360x640 tiles,
 *     spaced 0.16s apart with burned-in timestamps) across EVERY beat (plus a beat-entry strip for
 *     slow-mo beats) so wonky/buggy mechanical animations — backward rolling wheels vs floor scroll,
 *     meshing gears spinning the same direction, non-monotonic slow-mo time-warp jumps, detached
 *     rods/chains/pistons, or broken character pedal/limb IK — are caught BEFORE full GPU renders.
 *
 * Usage:
 *   node .agents/skills/kyoko3d-shorts/scripts/capture_qa_shots.mjs \
 *     --episode-dir episodes/<slug> \
 *     --build-dir build/<slug> \
 *     --out-dir build/<slug>/qa_shots \
 *     [--samples-per-beat 2] [--motion-delta 0.12] [--strip-frames 6] [--strip-dt 0.16] [--no-motion-strips]
 */

import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const STUDIO_ROOT = path.resolve(__dirname, '../../../..');

const pwPath = path.join(STUDIO_ROOT, 'node_modules/playwright-core/index.mjs');
const { chromium } = await import(pathToFileURL(pwPath).href);

function parseArgs(argv) {
  const args = {
    episodeDir: null,
    buildDir: null,
    outDir: null,
    width: 1080,
    height: 1920,
    samplesPerBeat: 2,
    motionDelta: 0.12,
    motionStrips: true,
    stripFrames: 6,
    stripDt: 0.16,
  };
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--episode-dir') args.episodeDir = path.resolve(argv[++i]);
    else if (a === '--build-dir') args.buildDir = path.resolve(argv[++i]);
    else if (a === '--out-dir') args.outDir = path.resolve(argv[++i]);
    else if (a === '--width') args.width = Number(argv[++i]);
    else if (a === '--height') args.height = Number(argv[++i]);
    else if (a === '--samples-per-beat') args.samplesPerBeat = Number(argv[++i]);
    else if (a === '--motion-delta') args.motionDelta = Number(argv[++i]);
    else if (a === '--motion-strips') args.motionStrips = true;
    else if (a === '--no-motion-strips') args.motionStrips = false;
    else if (a === '--strip-frames') args.stripFrames = Math.max(2, Math.min(9, Number(argv[++i])));
    else if (a === '--strip-dt') args.stripDt = Number(argv[++i]);
  }
  if (!args.episodeDir || !args.buildDir) {
    console.error('Usage: node capture_qa_shots.mjs --episode-dir <dir> --build-dir <dir> [--out-dir <dir>]');
    process.exit(1);
  }
  if (!args.outDir) args.outDir = path.join(args.buildDir, 'qa_shots');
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

const opts = parseArgs(process.argv);
fs.mkdirSync(opts.outDir, { recursive: true });

const server = http.createServer((req, res) => {
  const urlPath = decodeURIComponent((req.url || '/').split('?')[0]);
  if (urlPath === '/favicon.ico') {
    res.writeHead(204);
    res.end();
    return;
  }
  let filePath = urlPath.startsWith('/__build/')
    ? path.join(opts.buildDir, urlPath.slice('/__build/'.length))
    : urlPath.startsWith('/__episode/')
      ? path.join(opts.episodeDir, urlPath.slice('/__episode/'.length))
      : path.join(STUDIO_ROOT, urlPath.replace(/^\/+/, ''));
  if (!fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
    res.writeHead(404);
    res.end('Not found');
    return;
  }
  const ext = path.extname(filePath).toLowerCase();
  res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
  fs.createReadStream(filePath).pipe(res);
});

await new Promise((r) => server.listen(0, '127.0.0.1', r));
const { port } = server.address();
const baseUrl = `http://127.0.0.1:${port}`;

const chromeCandidates = [
  process.env.CHROME_PATH,
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
  process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, 'Google', 'Chrome', 'Application', 'chrome.exe'),
].filter(Boolean);
const chromePath = chromeCandidates.find((p) => fs.existsSync(p));

const browser = await chromium.launch({
  ...(chromePath ? { executablePath: chromePath } : {}),
  headless: true,
  args: ['--no-sandbox', '--disable-setuid-sandbox', '--enable-webgl', '--ignore-gpu-blocklist', '--hide-scrollbars'],
});

const errors = [];

/**
 * Capture N sequential frames starting at tStart (spaced by dt) and composite them into a
 * single 3x2 labeled JPEG contact sheet using an offscreen 2D canvas inside Playwright.
 */
async function captureMotionStrip(page, compositorPage, { times, title, outPath }) {
  const framesB64 = [];
  for (const t of times) {
    await page.evaluate((timeSec) => window.__renderFrame(timeSec), t);
    const buf = await page.screenshot({ type: 'jpeg', quality: 88 });
    framesB64.push({ t, b64: buf.toString('base64') });
  }

  const dataUrl = await compositorPage.evaluate(async ({ frames, sheetTitle }) => {
    const cols = 3;
    const rows = Math.ceil(frames.length / cols);
    const tileW = 360;
    const tileH = 640;
    const headerH = 54;
    const gap = 8;
    const canvas = document.createElement('canvas');
    canvas.width = cols * tileW + (cols + 1) * gap;
    canvas.height = headerH + rows * tileH + (rows + 1) * gap;
    const ctx = canvas.getContext('2d');

    ctx.fillStyle = '#0F172A';
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    // Sheet header
    ctx.fillStyle = '#F8FAFC';
    ctx.font = 'bold 26px system-ui, -apple-system, Segoe UI, sans-serif';
    ctx.textBaseline = 'middle';
    ctx.fillText(sheetTitle, 18, headerH / 2 + 2);

    for (let i = 0; i < frames.length; i++) {
      const f = frames[i];
      const img = new Image();
      await new Promise((resolve, reject) => {
        img.onload = resolve;
        img.onerror = reject;
        img.src = 'data:image/jpeg;base64,' + f.b64;
      });
      const col = i % cols;
      const row = Math.floor(i / cols);
      const x = gap + col * (tileW + gap);
      const y = headerH + gap + row * (tileH + gap);
      ctx.drawImage(img, x, y, tileW, tileH);

      // Subtle frame border
      ctx.strokeStyle = '#38BDF8';
      ctx.lineWidth = 2;
      ctx.strokeRect(x, y, tileW, tileH);

      // Corner timestamp badge
      const label = `#${i + 1}  ${f.t.toFixed(2)}s`;
      ctx.fillStyle = 'rgba(15, 23, 42, 0.85)';
      ctx.fillRect(x + 8, y + 8, 162, 34);
      ctx.fillStyle = '#38BDF8';
      ctx.font = 'bold 20px Consolas, monospace';
      ctx.textBaseline = 'middle';
      ctx.fillText(label, x + 16, y + 25);
    }

    return canvas.toDataURL('image/jpeg', 0.90);
  }, { frames: framesB64, sheetTitle: title });

  const raw = Buffer.from(dataUrl.replace(/^data:image\/jpeg;base64,/, ''), 'base64');
  fs.writeFileSync(outPath, raw);
}

try {
  const page = await browser.newPage({
    viewport: { width: opts.width, height: opts.height },
    deviceScaleFactor: 1,
  });
  page.on('console', (m) => {
    if (m.type() === 'error') {
      console.error('[console]', m.text());
      errors.push(m.text());
    }
  });
  page.on('pageerror', (e) => {
    console.error('[pageerror]', e);
    errors.push(String(e));
  });

  await page.goto(`${baseUrl}/renderer/index.html`, { waitUntil: 'networkidle' });
  const info = await page.evaluate((cfg) => window.__initEpisode(cfg), {
    sceneUrl: `${baseUrl}/__episode/scene.js`,
    timelineUrl: `${baseUrl}/__build/timeline.json`,
    width: opts.width,
    height: opts.height,
  });

  const compositorPage = opts.motionStrips ? await browser.newPage({ viewport: { width: 1200, height: 1400 } }) : null;
  if (compositorPage) await compositorPage.setContent('<html><body style="margin:0;background:#000"></body></html>');

  let idx = 1;
  let stripIdx = 1;
  for (const beat of info.beats) {
    const dur = Math.max(0.1, beat.end - beat.start);
    const n = Math.max(1, opts.samplesPerBeat);
    for (let s = 0; s < n; s++) {
      const frac = (s + 0.5) / n;
      const t = Math.min(info.duration - 0.15, beat.start + dur * frac);
      const tag = `${String(idx++).padStart(2, '0')}_${beat.id}_s${s + 1}`;
      await page.evaluate((timeSec) => window.__renderFrame(timeSec), t);
      await page.screenshot({ path: path.join(opts.outDir, `${tag}.jpg`), type: 'jpeg', quality: 90 });
      console.log(`Captured ${tag}.jpg @ ${t.toFixed(2)}s`);

      if (opts.motionDelta > 0 && s === 0) {
        const t2 = Math.min(info.duration - 0.05, t + opts.motionDelta);
        const tag2 = `${tag}_plus${Math.round(opts.motionDelta * 1000)}ms`;
        await page.evaluate((timeSec) => window.__renderFrame(timeSec), t2);
        await page.screenshot({ path: path.join(opts.outDir, `${tag2}.jpg`), type: 'jpeg', quality: 90 });
        console.log(`Captured ${tag2}.jpg @ ${t2.toFixed(2)}s`);
      }
    }

    if (opts.motionStrips && compositorPage) {
      const span = (opts.stripFrames - 1) * opts.stripDt;
      const maxStart = Math.max(beat.start, Math.min(beat.end - span - 0.05, info.duration - span - 0.05));
      const midStart = Math.min(maxStart, Math.max(beat.start + 0.1, beat.start + dur * 0.45 - span * 0.5));
      const times = [];
      for (let k = 0; k < opts.stripFrames; k++) {
        times.push(Math.min(info.duration - 0.04, midStart + k * opts.stripDt));
      }
      const sTag = `strip_${String(stripIdx++).padStart(2, '0')}_${beat.id}`;
      await captureMotionStrip(page, compositorPage, {
        times,
        title: `MOTION QA: ${beat.id}  (${times[0].toFixed(2)}s -> ${times[times.length - 1].toFixed(2)}s, dt=${opts.stripDt.toFixed(2)}s)`,
        outPath: path.join(opts.outDir, `${sTag}.jpg`),
      });
      console.log(`Captured ${sTag}.jpg (${times[0].toFixed(2)}s -> ${times[times.length - 1].toFixed(2)}s)`);

      // Extra beat-entry continuity strip for slow-mo beats (catches non-monotonic time-warp jumps!)
      if (/slow/i.test(beat.id) || /slow/i.test(beat.label || '')) {
        const entryStart = Math.max(0.05, beat.start - opts.stripDt * 1.5);
        const entryTimes = [];
        for (let k = 0; k < opts.stripFrames; k++) {
          entryTimes.push(Math.min(info.duration - 0.04, entryStart + k * opts.stripDt));
        }
        const eTag = `strip_${String(stripIdx++).padStart(2, '0')}_${beat.id}_entry`;
        await captureMotionStrip(page, compositorPage, {
          times: entryTimes,
          title: `SLOW-MO ENTRY QA: ${beat.id} (beat@${beat.start.toFixed(2)}s, ${entryTimes[0].toFixed(2)}s -> ${entryTimes[entryTimes.length - 1].toFixed(2)}s)`,
          outPath: path.join(opts.outDir, `${eTag}.jpg`),
        });
        console.log(`Captured ${eTag}.jpg (${entryTimes[0].toFixed(2)}s -> ${entryTimes[entryTimes.length - 1].toFixed(2)}s)`);
      }
    }
  }

  if (errors.length > 0) {
    console.error(`[QA FAILED] ${errors.length} console/page error(s) encountered.`);
    process.exitCode = 1;
  }
} finally {
  await browser.close();
  server.close();
}
