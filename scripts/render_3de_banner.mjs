#!/usr/bin/env node
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const STUDIO_ROOT = path.resolve(__dirname, '..');
const OUT_FILE = process.argv[2] || path.join(STUDIO_ROOT, 'branding/3de_youtube_banner.png');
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

// YouTube Channel Banner: 2560 x 1440 (all-devices safe zone: center 1546 x 423, y: 508..932)
const page = await browser.newPage({ viewport: { width: 2560, height: 1440 }, deviceScaleFactor: 1 });
page.on('console', (m) => { if (m.type() === 'error') console.error('[browser error]', m.text()); });
page.on('pageerror', (e) => console.error('[pageerror]', e));

await page.goto(`http://127.0.0.1:${port}/renderer/index.html`, { waitUntil: 'networkidle' });

await page.evaluate(async () => {
  const THREE = await import('three');
  const { RoomEnvironment } = await import('three/addons/environments/RoomEnvironment.js');
  const { OutlineEffect } = await import('three/addons/effects/OutlineEffect.js');
  const { loadAAACharacter, applyAAAPerformance, solve3DTwoBoneIK } = await import('/renderer/engine/mmd-character.js');

  const W = 2560, H = 1440;
  const bgCanvas = document.getElementById('bg-canvas');
  const glCanvas = document.getElementById('gl-canvas');
  const hudCanvas = document.getElementById('hud-canvas');
  bgCanvas.width = W; bgCanvas.height = H;
  hudCanvas.width = W; hudCanvas.height = H;

  // --- 1. Official DDLC Classroom Background ---
  const bgImg = new Image();
  bgImg.src = '/branding/ddlc_class.webp';
  await new Promise((resolve, reject) => {
    bgImg.onload = resolve;
    bgImg.onerror = reject;
  });

  const bctx = bgCanvas.getContext('2d');
  // Subtle zoom/shift so the green chalkboard & chalk diagrams frame Hu Tao cleanly inside YouTube's safe zone!
  bctx.drawImage(bgImg, 0, 0, W, H);

  // Subtle soft vignette around outer edges to draw the eye naturally to Hu Tao at center
  const vig = bctx.createRadialGradient(W * 0.5, H * 0.50, H * 0.25, W * 0.5, H * 0.50, W * 0.62);
  vig.addColorStop(0.0, 'rgba(0,0,0,0)');
  vig.addColorStop(1.0, 'rgba(28, 18, 10, 0.24)');
  bctx.fillStyle = vig;
  bctx.fillRect(0, 0, W, H);

  // --- 2. Three.js Renderer + OutlineEffect with Warm Afternoon Classroom Lighting ---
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

  // Clean neutral classroom daylight matching the PFP (no heavy yellow cast!)
  scene.add(new THREE.HemisphereLight(0xffffff, 0xe2e8f0, 0.96));
  const windowSun = new THREE.DirectionalLight(0xfffdf7, 1.32);
  windowSun.position.set(-5.5, 4.2, 4.5);
  scene.add(windowSun);
  const fillLight = new THREE.DirectionalLight(0xf8fafc, 0.60);
  fillLight.position.set(4.0, 2.0, 5.0);
  scene.add(fillLight);
  const rimLight = new THREE.DirectionalLight(0xe0f2fe, 0.55);
  rimLight.position.set(-4.0, 3.0, -3.5);
  scene.add(rimLight);

  // --- 3. Load AAA Hu Tao Standing Center-Stage as the Classroom Teacher (hatless!) ---
  const huTao = await loadAAACharacter('/assets/characters/hu_tao/胡桃.pmx', {
    targetHeight: 1.58,
    hideMaterials: ['带1', '帽'],
    outlineThickness: 0.0018,
  });
  // Framed so her head, hat, face, upper body, and pointer stick sit cleanly inside YouTube's safe zone!
  huTao.rootGroup.scale.setScalar(1.34);
  huTao.rootGroup.position.set(-0.04, -1.83, 0.20);
  huTao.rootGroup.rotation.y = 0.08;
  scene.add(huTao.rootGroup);

  applyAAAPerformance(huTao, {
    t: 0.2,
    action: 'hat_tip_finale',
    face: 'playful_grin',
    lookYaw: -0.04,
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
  setB('上半身', 0.02, -0.06, 0.02);
  setB('上半身2', 0.02, -0.04, 0.02);
  setB('首', -0.02, -0.04, 0.04);
  setB('頭', -0.02, -0.04, 0.06);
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

  // Right arm: angled sideways along the board so the sleeve drapes naturally (no straight-on cuff view!)
  const rightHandTarget = headWorld.clone()
    .addScaledVector(selfRight, 0.42)
    .addScaledVector(selfUp, -0.22)
    .addScaledVector(selfFwd, 0.06);
  const rightPole = selfRight.clone().multiplyScalar(0.75).addScaledVector(selfUp, -0.62).addScaledVector(selfFwd, -0.18).normalize();
  solve3DTwoBoneIK(huTao.bones['右腕'], huTao.bones['右ひじ'], huTao.bones['右手首'], rightHandTarget, rightPole);

  // Left arm: confident teacher hand resting casually on her hip!
  const leftHandTarget = headWorld.clone()
    .addScaledVector(selfRight, -0.26)
    .addScaledVector(selfUp, -0.60)
    .addScaledVector(selfFwd, 0.04);
  const leftPole = selfRight.clone().multiplyScalar(-0.92).addScaledVector(selfFwd, -0.35).normalize();
  solve3DTwoBoneIK(huTao.bones['左腕'], huTao.bones['左ひじ'], huTao.bones['左手首'], leftHandTarget, leftPole);

  huTao.mesh.updateMatrixWorld(true);

  // --- 4. Classic Wooden Teacher's Pointer Stick in Hu Tao's Right Hand ---
  const rWrist = huTao.bones['右手首'];
  if (rWrist) {
    const pointerGroup = new THREE.Group();
    const woodMat = new THREE.MeshStandardMaterial({ color: 0xb4763c, roughness: 0.42, metalness: 0.08 });
    const tipMat = new THREE.MeshStandardMaterial({ color: 0xdc2626, roughness: 0.35, metalness: 0.15 });
    const gripMat = new THREE.MeshStandardMaterial({ color: 0x3b2314, roughness: 0.55, metalness: 0.05 });

    // Tapered wooden rod
    const rod = new THREE.Mesh(new THREE.CylinderGeometry(0.0045, 0.0095, 0.68, 16), woodMat);
    rod.position.set(0, 0.26, 0);
    pointerGroup.add(rod);

    // Rubber/red tip at the pointing end
    const tip = new THREE.Mesh(new THREE.SphereGeometry(0.0065, 14, 14), tipMat);
    tip.position.set(0, 0.60, 0);
    pointerGroup.add(tip);

    // Dark handle grip
    const grip = new THREE.Mesh(new THREE.CylinderGeometry(0.011, 0.011, 0.11, 16), gripMat);
    grip.position.set(0, -0.04, 0);
    pointerGroup.add(grip);

    // Position right in her right hand pointing cleanly up-left toward the chalkboard cube & gears!
    const handWorld = rWrist.getWorldPosition(new THREE.Vector3());
    pointerGroup.position.copy(handWorld).add(new THREE.Vector3(-0.02, -0.01, 0.02));
    pointerGroup.rotation.set(0.08, 0.08, 0.56);
    scene.add(pointerGroup);
  }

  const outlineEffect = new OutlineEffect(renderer, {
    defaultThickness: 0.0018,
    defaultColor: [0.18, 0.12, 0.14],
    defaultAlpha: 0.85,
    defaultKeepAlive: true,
  });

  const cam = new THREE.PerspectiveCamera(27, W / H, 0.1, 60);
  cam.position.set(0.0, 0.04, 4.85);
  cam.lookAt(0.0, 0.02, 0.0);
  outlineEffect.render(scene, cam);

  // --- 5. Subtle Warm DDLC Golden Sunbeam & Floating Dust Motes in Foreground ---
  const hctx = hudCanvas.getContext('2d');
  // Soft diagonal afternoon sunbeam washing gently from the upper-left window across Hu Tao
  const beamGrad = hctx.createLinearGradient(0, 0, W * 0.72, H * 0.88);
  beamGrad.addColorStop(0.0, 'rgba(255, 243, 196, 0.22)');
  beamGrad.addColorStop(0.45, 'rgba(255, 236, 179, 0.09)');
  beamGrad.addColorStop(1.0, 'rgba(255, 236, 179, 0.0)');
  hctx.fillStyle = beamGrad;
  hctx.beginPath();
  hctx.moveTo(0, 0);
  hctx.lineTo(W * 0.36, 0);
  hctx.lineTo(W * 0.78, H);
  hctx.lineTo(W * 0.14, H);
  hctx.closePath();
  hctx.fill();

  // Gentle glowing dust motes catching the afternoon sunlight
  const motes = [
    [420, 480, 4.5, 0.55], [580, 620, 3.2, 0.45], [760, 540, 5.0, 0.50],
    [920, 710, 3.5, 0.40], [1080, 580, 4.0, 0.45], [1420, 650, 3.5, 0.35],
    [1640, 560, 4.2, 0.40], [840, 820, 3.0, 0.42], [1160, 860, 3.8, 0.35],
    [660, 760, 4.8, 0.48], [1520, 790, 3.0, 0.30], [1820, 680, 3.5, 0.32],
  ];
  for (const [mx, my, mr, ma] of motes) {
    const mg = hctx.createRadialGradient(mx, my, 0, mx, my, mr * 2.8);
    mg.addColorStop(0.0, `rgba(255, 250, 225, ${ma})`);
    mg.addColorStop(1.0, 'rgba(255, 250, 225, 0)');
    hctx.fillStyle = mg;
    hctx.beginPath();
    hctx.arc(mx, my, mr * 2.8, 0, Math.PI * 2);
    hctx.fill();
  }
});

await page.screenshot({ path: OUT_FILE, type: 'png' });
console.log('[3de-banner] Saved ->', OUT_FILE);
await browser.close();
server.close();
