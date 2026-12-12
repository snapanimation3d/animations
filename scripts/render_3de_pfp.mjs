#!/usr/bin/env node
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const STUDIO_ROOT = path.resolve(__dirname, '..');
const OUT_FILE = process.argv[2] || path.join(STUDIO_ROOT, 'branding/3de_youtube_pfp.png');
fs.mkdirSync(path.dirname(OUT_FILE), { recursive: true });

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.bmp': 'image/bmp',
  '.tga': 'application/octet-stream',
  '.pmx': 'application/octet-stream',
  '.vrm': 'application/octet-stream',
};

const server = http.createServer((req, res) => {
  const urlPath = decodeURIComponent((req.url || '/').split('?')[0]);
  const full = path.join(STUDIO_ROOT, urlPath === '/' ? 'renderer/index.html' : urlPath.replace(/^\/+/, ''));
  if (!fs.existsSync(full) || fs.statSync(full).isDirectory()) {
    res.writeHead(404);
    res.end('Not found');
    return;
  }
  const ext = path.extname(full).toLowerCase();
  res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
  fs.createReadStream(full).pipe(res);
});

await new Promise((r) => server.listen(0, '127.0.0.1', r));
const port = server.address().port;

const chromeCandidates = [
  process.env.CHROME_PATH,
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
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

const page = await browser.newPage({ viewport: { width: 1024, height: 1024 }, deviceScaleFactor: 1 });
page.on('console', (m) => { if (m.type() === 'error' || m.text().startsWith('[mats]')) console.log('[browser]', m.text()); });
page.on('pageerror', (e) => console.error('[pageerror]', e));

await page.goto(`http://127.0.0.1:${port}/renderer/index.html`, { waitUntil: 'networkidle' });

await page.evaluate(async () => {
  const THREE = await import('three');
  const { RoomEnvironment } = await import('three/addons/environments/RoomEnvironment.js');
  const { OutlineEffect } = await import('three/addons/effects/OutlineEffect.js');
  const { loadAAACharacter, applyAAAPerformance, solve3DTwoBoneIK } = await import('/renderer/engine/mmd-character.js');

  const W = 1024, H = 1024;
  const bgCanvas = document.getElementById('bg-canvas');
  const glCanvas = document.getElementById('gl-canvas');
  const hudCanvas = document.getElementById('hud-canvas');
  bgCanvas.width = W; bgCanvas.height = H;
  hudCanvas.width = W; hudCanvas.height = H;

  // --- 1. Clean Neutral Daylight DDLC Classroom Bokeh Backdrop ---
  const bgImg = new Image();
  bgImg.src = '/branding/ddlc_class.webp';
  await new Promise((resolve, reject) => {
    bgImg.onload = resolve;
    bgImg.onerror = reject;
  });

  const bctx = bgCanvas.getContext('2d');
  // Bright sunlit window + clean classroom wall + green chalkboard in crisp neutral daylight (no yellow cast!)
  bctx.save();
  bctx.filter = 'blur(3px) brightness(1.12) contrast(1.02) saturate(0.95)';
  const cropSize = bgImg.height * 0.86;
  const cropX = bgImg.width * 0.10;
  const cropY = bgImg.height * 0.10;
  bctx.drawImage(bgImg, cropX, cropY, cropSize, cropSize, -16, -16, W + 32, H + 32);
  bctx.restore();

  // Soft clean neutral-white daylight halo behind Hu Tao so her dark hat, red flowers & silhouette pop at 32px!
  const cleanHalo = bctx.createRadialGradient(512, 470, 80, 512, 500, 480);
  cleanHalo.addColorStop(0.0, 'rgba(255, 255, 255, 0.42)');
  cleanHalo.addColorStop(0.55, 'rgba(241, 245, 249, 0.16)');
  cleanHalo.addColorStop(1.0, 'rgba(15, 23, 42, 0.14)');
  bctx.fillStyle = cleanHalo;
  bctx.fillRect(0, 0, W, H);

  // --- 2. Three.js Renderer + OutlineEffect with Crisp Neutral Daylight Lighting ---
  const renderer = new THREE.WebGLRenderer({ canvas: glCanvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(1);
  renderer.setSize(W, H, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NoToneMapping;

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.65;
  pmrem.dispose();

  // Clean neutral-white studio daylight (zero yellow tint so Hu Tao's skin, red eyes & flowers look true-to-character!)
  scene.add(new THREE.HemisphereLight(0xffffff, 0xdbeafe, 0.96));
  const keyLight = new THREE.DirectionalLight(0xffffff, 1.25);
  keyLight.position.set(-2.5, 3.2, 4.5);
  scene.add(keyLight);
  const fillLight = new THREE.DirectionalLight(0xf8fafc, 0.62);
  fillLight.position.set(3.2, 1.8, 4.0);
  scene.add(fillLight);
  const rimLight = new THREE.DirectionalLight(0xe0f2fe, 0.55);
  rimLight.position.set(-3.0, 2.8, -3.0);
  scene.add(rimLight);

  // --- 3. Load AAA Hu Tao Portrait (Hatless, Clean Silhouette for Small Avatars!) ---
  const huTao = await loadAAACharacter('/assets/characters/hu_tao/胡桃.pmx', {
    targetHeight: 1.58,
    hideMaterials: ['带1', '帽', '花'],
    outlineThickness: 0.0020,
  });
  console.log('[mats]', huTao.mesh.material.map((m) => `${m.name}(vis=${m.visible})`).join(', '));
  huTao.rootGroup.position.set(0, 0, 0);
  huTao.rootGroup.rotation.y = 0.04;
  scene.add(huTao.rootGroup);

  applyAAAPerformance(huTao, {
    t: 0.2,
    action: 'coast_freewheel',
    face: 'playful_grin',
    lookYaw: -0.03,
    lookPitch: 0.02,
    leanOverride: 0.0,
  });

  const setB = (name, rx, ry, rz, order = 'XYZ') => {
    const b = huTao.bones[name];
    if (!b) return;
    b.rotation.order = order;
    b.rotation.set(rx, ry, rz);
  };
  setB('下半身', 0, 0, 0);
  setB('上半身', 0.01, -0.04, 0.01);
  setB('上半身2', 0.01, -0.03, 0.01);
  setB('首', -0.02, -0.02, 0.03);
  setB('頭', -0.02, -0.02, 0.05);
  setB('左足', 0, 0, 0.03);
  setB('右足', 0, 0, -0.03);
  setB('左ひざ', 0, 0, 0);
  setB('右ひざ', 0, 0, 0);
  setB('左肩', 0, 0, 0);
  setB('右肩', 0, 0, 0);

  huTao.rootGroup.updateMatrixWorld(true);
  const qSelf = new THREE.Quaternion();
  huTao.rootGroup.getWorldQuaternion(qSelf);
  const selfFwd = new THREE.Vector3(0, 0, 1).applyQuaternion(qSelf).normalize();
  const selfRight = new THREE.Vector3(-1, 0, 0).applyQuaternion(qSelf).normalize();
  const selfUp = new THREE.Vector3(0, 1, 0).applyQuaternion(qSelf).normalize();
  const headWorld = huTao.bones['頭'].getWorldPosition(new THREE.Vector3());

  // Both arms relaxed naturally down so nothing clutters her face/hat silhouette at tiny 32px PFP size!
  const leftTarget = headWorld.clone()
    .addScaledVector(selfRight, -0.22)
    .addScaledVector(selfUp, -0.54)
    .addScaledVector(selfFwd, 0.03);
  const leftPole = selfRight.clone().multiplyScalar(-0.85).addScaledVector(selfFwd, -0.45).normalize();
  solve3DTwoBoneIK(huTao.bones['左腕'], huTao.bones['左ひじ'], huTao.bones['左手首'], leftTarget, leftPole);

  const rightTarget = headWorld.clone()
    .addScaledVector(selfRight, 0.22)
    .addScaledVector(selfUp, -0.54)
    .addScaledVector(selfFwd, 0.03);
  const rightPole = selfRight.clone().multiplyScalar(0.85).addScaledVector(selfFwd, -0.45).normalize();
  solve3DTwoBoneIK(huTao.bones['右腕'], huTao.bones['右ひじ'], huTao.bones['右手首'], rightTarget, rightPole);

  huTao.mesh.updateMatrixWorld(true);

  const outlineEffect = new OutlineEffect(renderer, {
    defaultThickness: 0.0020,
    defaultColor: [0.14, 0.10, 0.16],
    defaultAlpha: 0.88,
    defaultKeepAlive: true,
  });

  // Tight circular-crop close-up (no hat headroom needed!): Hu Tao's face & crimson eyes fill the PFP!
  const cam = new THREE.PerspectiveCamera(24, 1, 0.1, 50);
  cam.position.set(0.0, 1.38, 0.96);
  cam.lookAt(0.0, 1.37, 0.0);
  outlineEffect.render(scene, cam);
});

await page.screenshot({ path: OUT_FILE, type: 'png' });
console.log('[3de-pfp] Saved ->', OUT_FILE);
await browser.close();
server.close();
