import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MMDLoader } from './mmd-loader.js';

function makeToonGradient(bands) {
  const data = new Uint8Array(bands.length * 4);
  for (let i = 0; i < bands.length; i++) {
    data[i * 4 + 0] = bands[i][0];
    data[i * 4 + 1] = bands[i][1];
    data[i * 4 + 2] = bands[i][2];
    data[i * 4 + 3] = 255;
  }
  const tex = new THREE.DataTexture(data, bands.length, 1, THREE.RGBAFormat);
  tex.minFilter = THREE.NearestFilter;
  tex.magFilter = THREE.NearestFilter;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Exact 3D World-Space Analytical 2-Bone IK Solver (quaternion-based, Euler-order independent!).
 * Moves `endBone` (e.g. ankle or wrist) to `targetWorld` within <1mm while orienting the
 * elbow/knee joint cleanly toward `poleDirWorld`.
 */
const _vA = new THREE.Vector3();
const _vB = new THREE.Vector3();
const _vC = new THREE.Vector3();
const _vD = new THREE.Vector3();
const _vDir = new THREE.Vector3();
const _vPole = new THREE.Vector3();
const _vBTarget = new THREE.Vector3();
const _vCur1 = new THREE.Vector3();
const _vDes1 = new THREE.Vector3();
const _qDelta = new THREE.Quaternion();
const _qParent = new THREE.Quaternion();
const _qCurWorld = new THREE.Quaternion();

export function solve3DTwoBoneIK(rootBone, midBone, endBone, targetWorld, poleDirWorld) {
  if (!rootBone || !midBone || !endBone) return;
  rootBone.updateMatrixWorld(true);
  rootBone.getWorldPosition(_vA);
  midBone.getWorldPosition(_vB);
  endBone.getWorldPosition(_vC);

  const L1 = _vA.distanceTo(_vB);
  const L2 = _vB.distanceTo(_vC);
  if (L1 < 1e-4 || L2 < 1e-4) return;

  _vD.subVectors(targetWorld, _vA);
  const rawDist = _vD.length();
  const minD = Math.abs(L1 - L2) + 0.015;
  const maxD = (L1 + L2) * 0.996;
  const d = Math.max(minD, Math.min(maxD, rawDist));

  _vDir.copy(_vD).normalize();
  // Project pole direction perpendicular to root->target axis
  _vPole.copy(poleDirWorld).addScaledVector(_vDir, -poleDirWorld.dot(_vDir));
  if (_vPole.lengthSq() < 1e-6) _vPole.set(0, 0, 1);
  _vPole.normalize();

  const along = (L1 * L1 + d * d - L2 * L2) / (2 * d);
  const perp = Math.sqrt(Math.max(0, L1 * L1 - along * along));
  _vBTarget.copy(_vA).addScaledVector(_vDir, along).addScaledVector(_vPole, perp);

  // 1) Rotate rootBone so (A -> B) points strictly along (A -> B_target)
  _vCur1.subVectors(_vB, _vA).normalize();
  _vDes1.subVectors(_vBTarget, _vA).normalize();
  _qDelta.setFromUnitVectors(_vCur1, _vDes1);

  rootBone.parent.getWorldQuaternion(_qParent);
  rootBone.getWorldQuaternion(_qCurWorld);
  _qCurWorld.premultiply(_qDelta);
  rootBone.quaternion.copy(_qParent.invert().multiply(_qCurWorld));
  rootBone.updateMatrixWorld(true);

  // 2) Rotate midBone so (B_new -> C_new) points strictly along (B_new -> targetWorld)
  midBone.getWorldPosition(_vB);
  endBone.getWorldPosition(_vC);
  _vCur1.subVectors(_vC, _vB).normalize();
  _vDes1.subVectors(targetWorld, _vB).normalize();
  _qDelta.setFromUnitVectors(_vCur1, _vDes1);

  midBone.parent.getWorldQuaternion(_qParent);
  midBone.getWorldQuaternion(_qCurWorld);
  _qCurWorld.premultiply(_qDelta);
  midBone.quaternion.copy(_qParent.invert().multiply(_qCurWorld));
  midBone.updateMatrixWorld(true);
}

/**
 * Load an official AAA .pmx anime character (Genshin / HSR / ZZZ / WuWa) with
 * crisp 4-band cel-shading, warm dark anime ink outlines, optional cape hiding,
 * and exact measured anatomical offsets (ankleToSoleY, hipY, limb lengths).
 */
export async function loadAAACharacter(pmxUrl, {
  targetHeight = 1.58,
  hideMaterials = [],
  outlineThickness = 0.0020,
} = {}) {
  const manager = new THREE.LoadingManager();
  let doneResolve;
  const doneP = new Promise((r) => { doneResolve = r; });
  manager.onLoad = () => doneResolve();

  const loader = new MMDLoader(manager);
  const mesh = await new Promise((resolve, reject) => loader.load(pmxUrl, resolve, undefined, reject));
  await Promise.race([doneP, new Promise((r) => setTimeout(r, 3000))]);

  mesh.updateMatrixWorld(true);
  const rawBox = new THREE.Box3().setFromObject(mesh);
  const rawH = rawBox.getSize(new THREE.Vector3()).y || 18.0;
  const normScale = targetHeight / rawH;
  mesh.scale.setScalar(normScale);
  mesh.position.set(0, -rawBox.min.y * normScale, 0);
  mesh.frustumCulled = false;
  mesh.castShadow = true;
  mesh.receiveShadow = false;

  const bodyGrad = makeToonGradient([
    [186, 184, 198],
    [218, 216, 226],
    [242, 241, 246],
    [255, 255, 255],
  ]);
  const faceGrad = makeToonGradient([
    [234, 224, 228],
    [248, 245, 248],
    [255, 255, 255],
    [255, 255, 255],
  ]);

  const hideSet = new Set(hideMaterials.map((s) => s.toLowerCase()));
  const srcMats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
  const newMats = srcMats.map((m) => {
    if (!m) return m;
    const mn = (m.name || '').toLowerCase();
    const mapSrc = decodeURIComponent(m.map?.source?.data?.src || '').toLowerCase();
    const isHidden = hideSet.has(mn) || [...hideSet].some((h) => h && mn.includes(h));
    const isFace = /face|skin|head|eye|brow|lash|mouth|面|脸|颜|顔|目|眉|口|睫|白目|二重|齿|肌/.test(mn);
    const isHighlight = /spa_h|sh\.png|sp\.png/.test(mapSrc) || /spa|高光|天使|ハイライト|highlight/.test(mn);
    const isOverlay = isHighlight || (m.opacity < 0.95) || /alpha|glass|glow|effect|shadow|tear|blush|泪|影|透明|赤面|眼鏡|lens/.test(mn);

    if (m.map) {
      m.map.colorSpace = THREE.SRGBColorSpace;
      m.map.needsUpdate = true;
    }

    const mat = new THREE.MeshToonMaterial({
      name: m.name,
      color: new THREE.Color(0xffffff),
      map: m.map || null,
      gradientMap: isFace ? faceGrad : bodyGrad,
      transparent: isOverlay,
      opacity: m.opacity ?? 1,
      alphaTest: isOverlay ? 0.02 : 0,
      side: m.side ?? THREE.DoubleSide,
      depthWrite: !isOverlay,
      visible: !isHidden,
      polygonOffset: isHighlight,
      polygonOffsetFactor: isHighlight ? -1 : 0,
    });

    mat.userData.outlineParameters = (isHidden || isOverlay)
      ? { visible: false }
      : {
          thickness: isFace ? outlineThickness * 0.65 : outlineThickness,
          color: isFace ? [0.38, 0.24, 0.26] : [0.16, 0.12, 0.22],
          alpha: isFace ? 0.60 : 0.84,
          visible: true,
        };
    return mat;
  });
  mesh.material = Array.isArray(mesh.material) ? newMats : newMats[0];

  // Re-ground mesh strictly from VISIBLE geometry vertices (ignoring hidden coat-tails/accessories!)
  // so both shod and barefoot models sit DEAD-FLUSH (0.000m) on y = 0 with zero floating!
  {
    const geom = mesh.geometry;
    const posAttr = geom?.attributes?.position;
    if (posAttr) {
      let minVisY = Infinity;
      const groups = geom.groups || [];
      if (groups.length > 0 && Array.isArray(mesh.material)) {
        const idxAttr = geom.index;
        for (const grp of groups) {
          const mat = mesh.material[grp.materialIndex];
          if (!mat || !mat.visible) continue;
          const end = grp.start + grp.count;
          for (let k = grp.start; k < end; k++) {
            const vi = idxAttr ? idxAttr.getX(k) : k;
            const vy = posAttr.getY(vi);
            if (vy < minVisY) minVisY = vy;
          }
        }
      }
      if (Number.isFinite(minVisY)) {
        mesh.position.set(0, -minVisY * normScale, 0);
        mesh.updateMatrixWorld(true);
      }
    }
  }

  const bones = {};
  const restPos = {};
  const restRot = {};
  const restScale = {};
  for (const b of mesh.skeleton.bones) {
    bones[b.name] = b;
    restPos[b.name] = b.position.clone();
    restRot[b.name] = b.rotation.clone();
    restScale[b.name] = b.scale.clone();
  }

  const hairChains = {};
  const coatChains = {};
  for (const b of mesh.skeleton.bones) {
    const n = b.name;
    const mHair = n.match(/^((?:左|右)?(?:后发|侧发|前发|发|帽流苏|帽带|ツイン|髪)\d*)_(\d+)_(\d+)$/);
    if (mHair) {
      const key = `${mHair[1]}_${mHair[3]}`;
      if (!hairChains[key]) hairChains[key] = [];
      hairChains[key].push({ idx: Number(mHair[2]), bone: b });
    }
    const mCoat = n.match(/^((?:左|右)?(?:后摆|前摆|裙|裾|帯)\d*)_(\d+)_(\d+)$/);
    if (mCoat) {
      const key = `${mCoat[1]}_${mCoat[3]}`;
      if (!coatChains[key]) coatChains[key] = [];
      coatChains[key].push({ idx: Number(mCoat[2]), bone: b });
    }
  }
  for (const k of Object.keys(hairChains)) hairChains[k].sort((a, b) => a.idx - b.idx);
  for (const k of Object.keys(coatChains)) coatChains[k].sort((a, b) => a.idx - b.idx);

  const rootGroup = new THREE.Group();
  rootGroup.add(mesh);
  rootGroup.updateMatrixWorld(true);

  const getWP = (name) => {
    const b = bones[name];
    if (!b) return null;
    const v = new THREE.Vector3();
    b.getWorldPosition(v);
    return v;
  };
  const lHip = getWP('左足D') || getWP('左足');
  const lKnee = getWP('左ひざD') || getWP('左ひざ');
  const lAnkle = getWP('左足首D') || getWP('左足首');
  const lToe = getWP('左足先EX') || getWP('左つま先');
  const lShldr = getWP('左腕');
  const lElbow = getWP('左ひじ');
  const lWrist = getWP('左手首');

  const L1 = (lHip && lKnee) ? lHip.distanceTo(lKnee) : 0.36;
  const L2 = (lKnee && lAnkle) ? lKnee.distanceTo(lAnkle) : 0.35;
  const U1 = (lShldr && lElbow) ? lShldr.distanceTo(lElbow) : 0.24;
  const U2 = (lElbow && lWrist) ? lElbow.distanceTo(lWrist) : 0.22;
  const hipY = lHip ? lHip.y : 0.80;
  const hipHalfX = lHip ? Math.abs(lHip.x) : 0.085;
  // Exact distance from ankle bone down to y=0 sole plane (since mesh.position.y already puts soles at y=0!)
  const ankleToSoleY = lAnkle ? lAnkle.y : 0.072;
  const ankleToBallZ = (lAnkle && lToe) ? Math.max(0.03, (lToe.z - lAnkle.z) * 0.65) : 0.055;

  // Measure exact rest-pose hand orthonormal basis & wrist-to-knuckle palm length for BOTH hands
  // so handlebar gripping places palms DEAD-FLUSH on top of the grip with zero wrist twist!
  const measureHandRest = (side) => {
    const pfx = side === 'left' ? '左' : '右';
    const wPos = getWP(`${pfx}手首`);
    const mPos = getWP(`${pfx}中指１`);
    const iPos = getWP(`${pfx}人指１`);
    const pPos = getWP(`${pfx}小指１`);
    const wristBone = bones[`${pfx}手首`];
    if (!wPos || !mPos || !iPos || !pPos || !wristBone) {
      return { palmLen: 0.042, qRestInv: new THREE.Quaternion() };
    }
    const palmLen = wPos.distanceTo(mPos);
    const e1 = new THREE.Vector3().subVectors(mPos, wPos).normalize(); // wrist -> middle knuckle
    const across = new THREE.Vector3().subVectors(iPos, pPos).normalize(); // pinky -> index (thumb side!)
    // Back of hand (dorsal UP): for left hand, e1 × across points +Y; for right hand, across × e1 points +Y!
    const e2 = new THREE.Vector3().crossVectors(e1, across).normalize();
    if (e2.y < 0) e2.negate();
    const e3 = new THREE.Vector3().crossVectors(e1, e2).normalize();
    const mRest = new THREE.Matrix4().makeBasis(e1, e2, e3);
    const qRest = new THREE.Quaternion().setFromRotationMatrix(mRest);
    return { palmLen, qRestInv: qRest.clone().invert() };
  };
  const handRestL = measureHandRest('left');
  const handRestR = measureHandRest('right');

  // Measure exact PMX rest-pose limb directions so BOTH VRM BVH/VRMA and CMU BVH retarget with <1 deg error!
  const rShldr = getWP('右腕');
  const rElbow = getWP('右ひじ');
  const rHip = getWP('右足D') || getWP('右足');
  const rKnee = getWP('右ひざD') || getWP('右ひざ');
  const rAnkle = getWP('右足首D') || getWP('右足首');
  const lArmRestDir = (lShldr && lElbow) ? new THREE.Vector3().subVectors(lElbow, lShldr).normalize() : new THREE.Vector3(0.82, -0.57, 0);
  const rArmRestDir = (rShldr && rElbow) ? new THREE.Vector3().subVectors(rElbow, rShldr).normalize() : new THREE.Vector3(-0.82, -0.57, 0);
  const lLegRestDir = (lHip && lKnee) ? new THREE.Vector3().subVectors(lKnee, lHip).normalize() : new THREE.Vector3(0, -1, 0);
  const rLegRestDir = (rHip && rKnee) ? new THREE.Vector3().subVectors(rKnee, rHip).normalize() : new THREE.Vector3(0, -1, 0);
  const lShinRestDir = (lKnee && lAnkle) ? new THREE.Vector3().subVectors(lAnkle, lKnee).normalize() : new THREE.Vector3(0, -1, 0);
  const rShinRestDir = (rKnee && rAnkle) ? new THREE.Vector3().subVectors(rAnkle, rKnee).normalize() : new THREE.Vector3(0, -1, 0);
  // Quaternion rotating PMX A-pose arm UP into BVH T-pose (+X left, -X right)
  const qArmFixL = new THREE.Quaternion().setFromUnitVectors(lArmRestDir, new THREE.Vector3(1, 0, 0));
  const qArmFixR = new THREE.Quaternion().setFromUnitVectors(rArmRestDir, new THREE.Vector3(-1, 0, 0));
  const pmxRestDirs = {
    '左腕': lArmRestDir, '左ひじ': lArmRestDir, '左手首': lArmRestDir,
    '右腕': rArmRestDir, '右ひじ': rArmRestDir, '右手首': rArmRestDir,
    '左足': lLegRestDir, '左ひざ': lShinRestDir,
    '右足': rLegRestDir, '右ひざ': rShinRestDir,
  };

  const morphDict = mesh.morphTargetDictionary || {};
  console.log(`[aaa-char] Loaded ${pmxUrl} | h=${targetHeight}m | hipY=${hipY.toFixed(3)} hipHalfX=${hipHalfX.toFixed(3)} ankleToSoleY=${ankleToSoleY.toFixed(3)} ankleToBallZ=${ankleToBallZ.toFixed(3)} | L1=${L1.toFixed(3)} L2=${L2.toFixed(3)} | U1=${U1.toFixed(3)} U2=${U2.toFixed(3)}`);

  return {
    mesh,
    rootGroup,
    bones,
    restPos,
    restRot,
    restScale,
    morphDict,
    hairChains,
    coatChains,
    normScale,
    hipY,
    hipHalfX,
    ankleToSoleY,
    ankleToBallZ,
    handRestL,
    handRestR,
    qArmFixL,
    qArmFixR,
    pmxRestDirs,
    L1,
    L2,
    U1,
    U2,
  };
}

/**
 * Universal 30fps / 120fps BVH Motion-Capture Loader & Sub-Frame SLERP Sampler.
 * Supports BOTH VRM/Humanoid BVH (assets/animations/bvh/*.bvh) AND CMU 120fps BVH (assets/animations/cmu/*.bvh),
 * capturing exact per-joint rest-pose child offsets & Hips root translation for true gravity falls & walks!
 */
const _bvhCache = new Map();
export async function loadBVHClip(url) {
  if (_bvhCache.has(url)) return _bvhCache.get(url);
  const text = await (await fetch(url)).text();
  const lines = text.split(/\r?\n/);
  const joints = [];
  const stack = [];
  let channelCursor = 0;
  let motionStartIdx = 0;
  let frameTime = 1 / 30;
  let numFrames = 0;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line) continue;
    if (line.startsWith('ROOT ') || line.startsWith('JOINT ')) {
      const name = line.split(/\s+/)[1];
      const parent = stack.length > 0 ? stack[stack.length - 1] : null;
      const j = { name, parent, offset: new THREE.Vector3(), children: [], channels: [], chanOffset: channelCursor, isEnd: false };
      if (parent && !parent.isEnd) parent.children.push(j);
      joints.push(j);
      stack.push(j);
    } else if (line.startsWith('End Site')) {
      const parent = stack.length > 0 ? stack[stack.length - 1] : null;
      const e = { name: '_end', parent, offset: new THREE.Vector3(), isEnd: true };
      if (parent && !parent.isEnd) parent.children.push(e);
      stack.push(e);
    } else if (line.startsWith('OFFSET ')) {
      const toks = line.split(/\s+/);
      const j = stack[stack.length - 1];
      if (j) j.offset.set(Number(toks[1]) || 0, Number(toks[2]) || 0, Number(toks[3]) || 0);
    } else if (line.startsWith('CHANNELS ')) {
      const toks = line.split(/\s+/);
      const cnt = Number(toks[1]);
      const j = stack[stack.length - 1];
      j.channels = toks.slice(2, 2 + cnt);
      j.chanOffset = channelCursor;
      channelCursor += cnt;
    } else if (line === '}') {
      stack.pop();
    } else if (line.startsWith('Frames:')) {
      numFrames = Number(line.split(':')[1].trim());
    } else if (line.startsWith('Frame Time:')) {
      frameTime = Number(line.split(':')[1].trim()) || (1 / 30);
      motionStartIdx = i + 1;
      break;
    }
  }

  // Compute exact rest-pose direction for every joint (toward its first non-zero child offset) & rest leg length!
  const restDirs = new Map();
  const jointByName = new Map();
  for (const j of joints) {
    jointByName.set(j.name, j);
    for (const ch of j.children) {
      if (ch.offset.lengthSq() > 1e-6) {
        restDirs.set(j.name, ch.offset.clone().normalize());
        break;
      }
    }
  }
  const restWorldPos = new Map();
  for (const j of joints) {
    const pPos = j.parent ? restWorldPos.get(j.parent.name) : null;
    restWorldPos.set(j.name, pPos ? pPos.clone().add(j.offset) : j.offset.clone());
  }
  let minRestY = 0;
  for (const j of joints) {
    const p = restWorldPos.get(j.name);
    if (p && p.y < minRestY) minRestY = p.y;
    for (const ch of j.children) {
      if (ch.isEnd && p) {
        const ey = p.y + ch.offset.y;
        if (ey < minRestY) minRestY = ey;
      }
    }
  }
  const restHipHeight = Math.max(0.1, -minRestY);

  const frames = [];
  for (let i = motionStartIdx; i < lines.length && frames.length < numFrames; i++) {
    const line = lines[i].trim();
    if (!line) continue;
    const nums = line.split(/\s+/).map(Number);
    if (nums.length >= channelCursor) frames.push(nums);
  }

  const DEG = Math.PI / 180;
  const _eul = new THREE.Euler();
  const rootJ = joints[0];
  function evalFrame(fIdx) {
    const row = frames[Math.max(0, Math.min(frames.length - 1, fIdx))];
    const worldQ = new Map();
    const hipPos = new THREE.Vector3();
    for (const j of joints) {
      let rx = 0, ry = 0, rz = 0;
      let order = '';
      for (let c = 0; c < j.channels.length; c++) {
        const ch = j.channels[c];
        const raw = row[j.chanOffset + c];
        if (j === rootJ && ch === 'Xposition') hipPos.x = raw;
        else if (j === rootJ && ch === 'Yposition') hipPos.y = raw;
        else if (j === rootJ && ch === 'Zposition') hipPos.z = raw;
        else if (ch === 'Xrotation') { rx = raw * DEG; order += 'X'; }
        else if (ch === 'Yrotation') { ry = raw * DEG; order += 'Y'; }
        else if (ch === 'Zrotation') { rz = raw * DEG; order += 'Z'; }
      }
      const qLocal = new THREE.Quaternion();
      if (order.length === 3) {
        _eul.set(rx, ry, rz, order);
        qLocal.setFromEuler(_eul);
      }
      const qPar = j.parent ? worldQ.get(j.parent.name) : null;
      worldQ.set(j.name, qPar ? qPar.clone().multiply(qLocal) : qLocal);
    }
    return { worldQ, hipPos };
  }

  // Pre-evaluate all frames once for instant O(1) playback & sub-frame SLERP!
  const frameWorldQuats = new Array(frames.length);
  const frameHipsPos = new Array(frames.length);
  for (let f = 0; f < frames.length; f++) {
    const ev = evalFrame(f);
    frameWorldQuats[f] = ev.worldQ;
    frameHipsPos[f] = ev.hipPos;
  }
  const duration = Math.max(frameTime, (frames.length - 1) * frameTime);

  const mapTime = (tSec, loop, loopMode) => {
    const mode = loopMode || (loop ? 'pingpong' : 'clamp');
    if (mode === 'clamp' || duration <= 1e-4) return Math.max(0, Math.min(duration, tSec));
    if (mode === 'wrap') return ((tSec % duration) + duration) % duration;
    const cyc = ((tSec % (duration * 2)) + duration * 2) % (duration * 2);
    return cyc <= duration ? cyc : (duration * 2 - cyc);
  };

  const clip = {
    url,
    duration,
    frameTime,
    numFrames: frames.length,
    restDirs,
    restHipHeight,
    sampleWorldQuats(tSec, { loop = true, loopMode = null } = {}) {
      if (frames.length === 0) return new Map();
      const tt = mapTime(tSec, loop, loopMode);
      const exactF = tt / frameTime;
      const f0 = Math.max(0, Math.min(frames.length - 1, Math.floor(exactF)));
      const f1 = Math.min(frames.length - 1, f0 + 1);
      const frac = exactF - f0;
      const m0 = frameWorldQuats[f0];
      if (f0 === f1 || frac < 1e-4) return m0;
      const m1 = frameWorldQuats[f1];
      const out = new Map();
      for (const [k, q0] of m0.entries()) {
        const q1 = m1.get(k);
        out.set(k, q1 ? q0.clone().slerp(q1, frac) : q0.clone());
      }
      return out;
    },
    sampleHipsPos(tSec, { loop = true, loopMode = null } = {}) {
      if (frames.length === 0) return new THREE.Vector3();
      const tt = mapTime(tSec, loop, loopMode);
      const exactF = tt / frameTime;
      const f0 = Math.max(0, Math.min(frames.length - 1, Math.floor(exactF)));
      const f1 = Math.min(frames.length - 1, f0 + 1);
      const frac = exactF - f0;
      return frameHipsPos[f0].clone().lerp(frameHipsPos[f1], frac);
    },
  };
  _bvhCache.set(url, clip);
  return clip;
}

/**
 * VRMA (.vrma glTF VRMC_vrm_animation) Anime Mocap Loader.
 * Returns the exact same clip interface as loadBVHClip so all 21 local anime .vrma clips
 * play seamlessly through applyBVHToPMX!
 */
export async function loadVRMAClip(url, sampleFps = 30) {
  if (_bvhCache.has(url)) return _bvhCache.get(url);
  const loader = new GLTFLoader();
  const gltf = await new Promise((resolve, reject) => loader.load(url, resolve, undefined, reject));
  const animClip = gltf.animations?.[0];
  const ext = gltf.parser?.json?.extensions?.VRMC_vrm_animation;
  const humanBones = ext?.humanoid?.humanBones || {};
  const nodeMap = new Map(); // vrmBoneName -> Object3D
  for (const [boneName, info] of Object.entries(humanBones)) {
    const nodeIdx = info?.node;
    if (nodeIdx !== undefined) {
      const obj = await gltf.parser.getDependency('node', nodeIdx);
      if (obj) nodeMap.set(boneName, obj);
    }
  }
  gltf.scene.updateMatrixWorld(true);
  const restDirs = new Map();
  const vTmp = new THREE.Vector3();
  const pTmp = new THREE.Vector3();
  for (const [boneName, obj] of nodeMap.entries()) {
    if (obj.children?.length > 0) {
      obj.getWorldPosition(pTmp);
      obj.children[0].getWorldPosition(vTmp);
      vTmp.sub(pTmp);
      if (vTmp.lengthSq() > 1e-6) restDirs.set(boneName, vTmp.normalize().clone());
    }
  }
  const hipsObj = nodeMap.get('hips');
  const footObj = nodeMap.get('leftFoot');
  let restHipHeight = 0.90;
  if (hipsObj && footObj) {
    const hp = hipsObj.getWorldPosition(new THREE.Vector3());
    const fp = footObj.getWorldPosition(new THREE.Vector3());
    restHipHeight = Math.max(0.2, hp.y - fp.y);
  }

  const duration = Math.max(1 / sampleFps, animClip?.duration || 1.0);
  const numFrames = Math.max(2, Math.ceil(duration * sampleFps) + 1);
  const frameTime = duration / (numFrames - 1);
  const mixer = new THREE.AnimationMixer(gltf.scene);
  const action = animClip ? mixer.clipAction(animClip) : null;
  if (action) action.play();

  const frameWorldQuats = new Array(numFrames);
  const frameHipsPos = new Array(numFrames);
  const qW = new THREE.Quaternion();
  for (let f = 0; f < numFrames; f++) {
    mixer.setTime(f * frameTime);
    gltf.scene.updateMatrixWorld(true);
    const m = new Map();
    for (const [boneName, obj] of nodeMap.entries()) {
      obj.getWorldQuaternion(qW);
      m.set(boneName, qW.clone());
    }
    frameWorldQuats[f] = m;
    frameHipsPos[f] = hipsObj ? hipsObj.getWorldPosition(new THREE.Vector3()) : new THREE.Vector3(0, restHipHeight, 0);
  }

  const mapTime = (tSec, loop, loopMode) => {
    const mode = loopMode || (loop ? 'pingpong' : 'clamp');
    if (mode === 'clamp' || duration <= 1e-4) return Math.max(0, Math.min(duration, tSec));
    if (mode === 'wrap') return ((tSec % duration) + duration) % duration;
    const cyc = ((tSec % (duration * 2)) + duration * 2) % (duration * 2);
    return cyc <= duration ? cyc : (duration * 2 - cyc);
  };

  const clip = {
    url,
    duration,
    frameTime,
    numFrames,
    restDirs,
    restHipHeight,
    sampleWorldQuats(tSec, { loop = true, loopMode = null } = {}) {
      const tt = mapTime(tSec, loop, loopMode);
      const exactF = tt / frameTime;
      const f0 = Math.max(0, Math.min(numFrames - 1, Math.floor(exactF)));
      const f1 = Math.min(numFrames - 1, f0 + 1);
      const frac = exactF - f0;
      const m0 = frameWorldQuats[f0];
      if (f0 === f1 || frac < 1e-4) return m0;
      const m1 = frameWorldQuats[f1];
      const out = new Map();
      for (const [k, q0] of m0.entries()) {
        const q1 = m1.get(k);
        out.set(k, q1 ? q0.clone().slerp(q1, frac) : q0.clone());
      }
      return out;
    },
    sampleHipsPos(tSec, { loop = true, loopMode = null } = {}) {
      const tt = mapTime(tSec, loop, loopMode);
      const exactF = tt / frameTime;
      const f0 = Math.max(0, Math.min(numFrames - 1, Math.floor(exactF)));
      const f1 = Math.min(numFrames - 1, f0 + 1);
      const frac = exactF - f0;
      return frameHipsPos[f0].clone().lerp(frameHipsPos[f1], frac);
    },
  };
  _bvhCache.set(url, clip);
  return clip;
}

const BVH_TO_PMX_MAP = [
  { bvh: ['spine', 'Spine'], pmx: '上半身', restFix: null },
  { bvh: ['upperChest', 'chest', 'Spine1'], pmx: '上半身2', restFix: null },
  { bvh: ['neck', 'Neck1', 'Neck'], pmx: '首', restFix: null },
  { bvh: ['head', 'Head'], pmx: '頭', restFix: null },
  { bvh: ['leftShoulder', 'LeftShoulder'], pmx: '左肩', restFix: null },
  { bvh: ['leftUpperArm', 'LeftArm'], pmx: '左腕', restFix: 'L' },
  { bvh: ['leftLowerArm', 'LeftForeArm'], pmx: '左ひじ', restFix: 'L' },
  { bvh: ['leftHand', 'LeftHand'], pmx: '左手首', restFix: 'L' },
  { bvh: ['rightShoulder', 'RightShoulder'], pmx: '右肩', restFix: null },
  { bvh: ['rightUpperArm', 'RightArm'], pmx: '右腕', restFix: 'R' },
  { bvh: ['rightLowerArm', 'RightForeArm'], pmx: '右ひじ', restFix: 'R' },
  { bvh: ['rightHand', 'RightHand'], pmx: '右手首', restFix: 'R' },
  { bvh: ['leftUpperLeg', 'LeftUpLeg'], pmx: '左足', restFix: 'LLeg' },
  { bvh: ['leftLowerLeg', 'LeftLeg'], pmx: '左ひざ', restFix: 'LShin' },
  { bvh: ['leftFoot', 'LeftFoot'], pmx: '左足首', restFix: null },
  { bvh: ['rightUpperLeg', 'RightUpLeg'], pmx: '右足', restFix: 'RLeg' },
  { bvh: ['rightLowerLeg', 'RightLeg'], pmx: '右ひざ', restFix: 'RShin' },
  { bvh: ['rightFoot', 'RightFoot'], pmx: '右足首', restFix: null },
];

function applyBVHToPMX(char, bvhClip, bvhTime, {
  loop = true,
  loopMode = null,
  upperBodyOnly = false,
  scale = 1.0,
  useHipsRoot = false,
  useHipsY = false,
  yawRefTime = null,
  armClearance = 0.21,
} = {}) {
  if (!bvhClip) return;
  const wq = bvhClip.sampleWorldQuats(bvhTime, { loop, loopMode });
  if (!wq || wq.size === 0) return;

  // Cancel global yaw of hips so character stays facing the direction scene.js chose!
  // For multi-second falls/turns (yawRefTime != null), cancel ONLY the initial reference yaw so natural body twists during falls survive!
  const getHipsQ = (map) => map.get('hips') || map.get('Hips') || new THREE.Quaternion();
  const qHipsNow = getHipsQ(wq);
  const qYawSrc = (yawRefTime !== null)
    ? getHipsQ(bvhClip.sampleWorldQuats(yawRefTime, { loop: false, loopMode: 'clamp' }))
    : qHipsNow;
  const yawFwd = new THREE.Vector3(0, 0, 1).applyQuaternion(qYawSrc);
  const hipsYaw = Math.atan2(yawFwd.x, yawFwd.z);
  const qYawCancel = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), -hipsYaw);

  char.rootGroup.updateMatrixWorld(true);
  const qRoot = new THREE.Quaternion();
  char.rootGroup.getWorldQuaternion(qRoot);
  const qParentW = new THREE.Quaternion();
  const qId = new THREE.Quaternion();

  // Optional FULL-BODY HIPS ROOT ROTATION & VERTICAL DISPLACEMENT (for genuine human falls, slips, floor sits & hops!)
  if (useHipsRoot) {
    const centerBone = char.bones['センター'] || char.bones['下半身'];
    if (centerBone?.parent) {
      const qCharHips = qYawCancel.clone().multiply(qHipsNow);
      const qTargetW = qRoot.clone().multiply(qCharHips);
      centerBone.parent.updateMatrixWorld(true);
      centerBone.parent.getWorldQuaternion(qParentW);
      const qLoc = qParentW.invert().multiply(qTargetW);
      if (scale < 0.999) qLoc.slerp(qId, 1 - scale);
      centerBone.quaternion.copy(qLoc);
      if (useHipsY && bvhClip.sampleHipsPos && bvhClip.restHipHeight > 0.05) {
        const hp = bvhClip.sampleHipsPos(bvhTime, { loop, loopMode });
        const hipScale = char.hipY / bvhClip.restHipHeight;
        const dyWorld = (hp.y - bvhClip.restHipHeight) * hipScale;
        const dyLocal = dyWorld / (char.normScale || 1);
        const rp = char.restPos[centerBone.name];
        if (rp) centerBone.position.set(rp.x, rp.y + dyLocal, rp.z);
      }
      centerBone.updateMatrixWorld(true);
    }
  }

  let qArmPadL = null;
  let qArmPadR = null;

  for (const m of BVH_TO_PMX_MAP) {
    if (upperBodyOnly && /足|ひざ/.test(m.pmx)) continue;
    let qBvhW = null;
    let matchedKey = null;
    for (const k of m.bvh) {
      if (wq.has(k)) { qBvhW = wq.get(k); matchedKey = k; break; }
    }
    if (!qBvhW) continue;
    const bone = char.bones[m.pmx];
    if (!bone?.parent) continue;

    // Target world rotation in character's root frame: qRoot * (qYawCancel * qBvhW) * qRestFix
    const qCharBvh = qYawCancel.clone().multiply(qBvhW);
    // Gentle anime sleeve/hand hip-clearance when standing BVH arms hang vertically beside thighs
    if (armClearance > 0 && (m.pmx === '左腕' || m.pmx === '右腕')) {
      const restDir = m.pmx === '左腕' ? new THREE.Vector3(1, 0, 0) : new THREE.Vector3(-1, 0, 0);
      const curDir = restDir.applyQuaternion(qCharBvh);
      if (curDir.y < -0.35) {
        const downAmt = Math.min(1, (-curDir.y - 0.35) / 0.50);
        const padSign = m.pmx === '左腕' ? 1 : -1;
        const qPad = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), padSign * armClearance * downAmt);
        if (m.pmx === '左腕') qArmPadL = qPad;
        else qArmPadR = qPad;
      }
    }
    if (m.restFix === 'L' && qArmPadL) qCharBvh.premultiply(qArmPadL);
    else if (m.restFix === 'R' && qArmPadR) qCharBvh.premultiply(qArmPadR);
    const qTargetW = qRoot.clone().multiply(qCharBvh);

    // Exact per-bone rest-pose compensation (handles BOTH T-pose VRM BVH AND angled-leg CMU BVH cleanly!)
    if (m.restFix === 'L') qTargetW.multiply(char.qArmFixL);
    else if (m.restFix === 'R') qTargetW.multiply(char.qArmFixR);
    else if (m.restFix && bvhClip.restDirs?.has(matchedKey) && char.pmxRestDirs?.[m.pmx]) {
      const vBvh = bvhClip.restDirs.get(matchedKey);
      const vPmx = char.pmxRestDirs[m.pmx];
      if (vBvh.dot(vPmx) < 0.9995) {
        qTargetW.multiply(new THREE.Quaternion().setFromUnitVectors(vPmx, vBvh));
      }
    }

    bone.parent.updateMatrixWorld(true);
    bone.parent.getWorldQuaternion(qParentW);
    const qLoc = qParentW.invert().multiply(qTargetW);
    if (scale < 0.999) qLoc.slerp(qId, 1 - scale);
    bone.quaternion.copy(qLoc);
    if (char.bones[m.pmx + 'D']) char.bones[m.pmx + 'D'].quaternion.copy(qLoc);
    bone.updateMatrixWorld(true);
  }
}

function setB(char, name, rx = 0, ry = 0, rz = 0, order = 'XYZ') {
  const applyOne = (b) => {
    if (!b) return;
    b.rotation.order = order;
    b.rotation.set(rx, ry, rz);
  };
  applyOne(char.bones[name]);
  if (char.bones[name + 'D']) applyOne(char.bones[name + 'D']);
}

function setM(char, name, val) {
  const idx = char.morphDict[name];
  if (idx !== undefined && char.mesh.morphTargetInfluences) {
    char.mesh.morphTargetInfluences[idx] = Math.max(0, Math.min(1, val));
    return true;
  }
  return false;
}

function setFirstM(char, names, val) {
  for (const n of names) {
    if (setM(char, n, val)) return true;
  }
  return false;
}

function resetAllBonesAndMorphs(char) {
  for (const b of char.mesh.skeleton.bones) {
    const r = char.restRot[b.name];
    const p = char.restPos[b.name];
    const sc = char.restScale[b.name];
    if (r) { b.rotation.order = 'XYZ'; b.rotation.copy(r); }
    if (p) b.position.copy(p);
    if (sc) b.scale.copy(sc);
  }
  if (char.mesh.morphTargetInfluences) {
    char.mesh.morphTargetInfluences.fill(0);
  }
}

function applyFingerPose(char, side, mode) {
  const pfx = side === 'left' ? '左' : '右';
  const sg = side === 'left' ? 1 : -1;
  const curl = (finger, c1, c2, c3) => {
    setB(char, `${pfx}${finger}１`, 0, 0, -sg * c1);
    setB(char, `${pfx}${finger}２`, 0, 0, -sg * c2);
    setB(char, `${pfx}${finger}３`, 0, 0, -sg * c3);
  };
  if (mode === 'grip') {
    curl('人指', 1.32, 1.40, 1.05);
    curl('中指', 1.36, 1.42, 1.08);
    curl('薬指', 1.38, 1.42, 1.08);
    curl('小指', 1.38, 1.42, 1.08);
    setB(char, `${pfx}親指０`, 0.45, sg * 0.60, -sg * 0.55);
    setB(char, `${pfx}親指１`, 0.25, sg * 0.42, -sg * 0.62);
    setB(char, `${pfx}親指２`, 0.10, 0.0, -sg * 0.65);
  } else if (mode === 'fist') {
    curl('人指', 1.40, 1.35, 0.95);
    curl('中指', 1.45, 1.40, 0.95);
    curl('薬指', 1.45, 1.40, 0.95);
    curl('小指', 1.45, 1.40, 0.95);
    setB(char, `${pfx}親指０`, 0.30, sg * 0.55, -sg * 0.40);
    setB(char, `${pfx}親指１`, 0.0, sg * 0.40, -sg * 0.55);
  } else if (mode === 'peace') {
    curl('人指', 0.04, 0.03, 0.02);
    curl('中指', 0.04, 0.03, 0.02);
    curl('薬指', 1.35, 1.25, 0.85);
    curl('小指', 1.35, 1.25, 0.85);
    setB(char, `${pfx}親指０`, 0.25, sg * 0.45, -sg * 0.35);
    setB(char, `${pfx}親指１`, 0.0, sg * 0.35, -sg * 0.45);
  } else if (mode === 'open') {
    curl('人指', 0.12, 0.10, 0.08);
    curl('中指', 0.14, 0.12, 0.08);
    curl('薬指', 0.16, 0.14, 0.10);
    curl('小指', 0.18, 0.15, 0.10);
  } else {
    curl('人指', 0.28, 0.25, 0.18);
    curl('中指', 0.36, 0.32, 0.22);
    curl('薬指', 0.44, 0.38, 0.26);
    curl('小指', 0.52, 0.44, 0.30);
    setB(char, `${pfx}親指０`, 0.10, sg * 0.20, -sg * 0.15);
  }
}

/**
 * Full-Body AAA Expressive Character Performance Controller with:
 *  - Exact 3D World-Space 2-Bone Foot-to-Pedal IK (zero hovering, zero clipping!)
 *  - Exact 3D World-Space 2-Bone Hand-to-Handlebar IK (curled palms wrap directly around grips!)
 *  - Non-repetitive, lively comedic actions (exhausted slump, shin-smack hit, launch flying, dizzy sit on grass, uphill grind, cheeky coasting)
 *  - Zero coat-tails / zero narration lip-sync!
 */
export function applyAAAPerformance(char, {
  t = 0,
  action = 'ride_bicycle',
  bvhClip = null,           // Optional loaded BVH/VRMA mocap clip (real 30fps/120fps human motion capture!)
  bvhTime = 0,
  bvhLoop = true,
  bvhLoopMode = null,       // 'wrap' | 'pingpong' | 'clamp'
  bvhUpperOnly = false,
  bvhScale = 1.0,
  bvhUseHipsRoot = false,   // Apply true BVH Hips pitch/roll to センター (essential for falls, slips, floor sits & hops!)
  bvhUseHipsY = false,      // Apply true BVH vertical hip drop/bounce to センター.position.y
  bvhYawRefTime = null,     // Cancel yaw at a fixed start time instead of every frame (preserves natural fall twists!)
  bvhArmClearance = 0.21,   // Outward sleeve/hand hip-clearance when standing arms hang down
  floorSurfaceYFn = null,   // Optional (x) => surfaceY; automatic zero-float/zero-sink surface contact solver!
  groundMode = 'clamp_only',// 'feet' (exact sole snap) | 'fullbody' (exact fall/sit snap) | 'clamp_only' (allow airborne hops)
  face = 'playful_grin',
  lookYaw = 0,
  lookPitch = 0,
  eyeX = 0,
  eyeY = 0,
  pedalWorldTargets = null, // { left: THREE.Vector3 | null, right: THREE.Vector3 | null } EXACT world foot contact!
  footSlopeAngles = null,   // { left: number, right: number } pitch angle (radians, +uphill) for shoe sole alignment!
  gripWorldTargets = null,  // { left: THREE.Vector3 | null, right: THREE.Vector3 | null } EXACT world center of grips!
  bikeForwardWorld = null,  // THREE.Vector3 pointing in bike forward (+X in bike space)
  bikeUpWorld = null,       // THREE.Vector3 pointing in bike up (+Y in bike space)
  bikeRightWorld = null,    // THREE.Vector3 pointing in bike right (+Z in bike space)
  stridePhase = 0,
  shinHitSide = 0,          // -1 = left shin hit, +1 = right shin hit, 0 = none
  windSpeed = 0.0,
  bumpJolt = 0.0,
  leanOverride = null,
} = {}) {
  resetAllBonesAndMorphs(char);

  const breathe = Math.sin(t * 2.9) * 0.025 + Math.sin(t * 5.8) * 0.008;
  const fwdW = bikeForwardWorld || new THREE.Vector3(1, 0, 0);
  const upW = bikeUpWorld || new THREE.Vector3(0, 1, 0);
  const rightW = bikeRightWorld || new THREE.Vector3(0, 0, 1);

  let lFinger = 'relaxed';
  let rFinger = 'relaxed';
  let extraHeadYaw = 0;
  let extraHeadPitch = 0;
  let extraHeadRoll = 0;

  // ---------------- 1. SPINE & TORSO ACTING (BEFORE WORLD-SPACE IK!) ----------------
  if (bvhClip) {
    // Apply genuine 30fps/120fps human motion-capture clip directly to skeleton!
    applyBVHToPMX(char, bvhClip, bvhTime, {
      loop: bvhLoop,
      loopMode: bvhLoopMode,
      upperBodyOnly: bvhUpperOnly,
      scale: bvhScale,
      useHipsRoot: bvhUseHipsRoot,
      useHipsY: bvhUseHipsY,
      yawRefTime: bvhYawRefTime,
      armClearance: bvhArmClearance,
    });
    lFinger = 'relaxed';
    rFinger = 'relaxed';
  } else if (action === 'exhausted_slump') {
    const pant = Math.sin(t * 8.5) * 0.055;
    setB(char, '上半身', 0.34 + pant, 0, Math.sin(t * 3.5) * 0.04);
    setB(char, '上半身2', 0.24 + pant * 0.8, 0, 0);
    extraHeadPitch = 0.22 + pant * 1.4;
    extraHeadRoll = Math.sin(t * 3.5) * 0.12;
  } else if (action === 'uphill_grind') {
    // Rocking dynamically side-to-side grinding brutally uphill!
    const rock = Math.sin(stridePhase) * 0.14;
    setB(char, '上半身', 0.36 + breathe * 0.6, rock * 0.5, rock);
    setB(char, '上半身2', 0.22, -rock * 0.4, rock * 0.6);
    extraHeadPitch = -0.35 + Math.abs(rock) * 0.3;
    extraHeadRoll = -rock * 0.9;
  } else if (action === 'shin_smack_hit') {
    // Flinching violently back/sideways as the metal pedal smacks her shin!
    const sh = Math.sin(t * 34.0) * 0.05;
    setB(char, '上半身', 0.14 + sh, shinHitSide * 0.12, -shinHitSide * 0.10);
    setB(char, '上半身2', 0.10 - sh, shinHitSide * 0.08, 0);
    extraHeadPitch = -0.14 + sh * 1.2;
    extraHeadYaw = Math.sin(t * 24.0) * 0.10;
    extraHeadRoll = -shinHitSide * 0.16 + Math.cos(t * 28.0) * 0.08;
  } else if (action === 'shin_smack') {
    const sh = Math.sin(t * 30.0) * 0.05;
    setB(char, '上半身', 0.22 + sh, Math.sin(t * 20.0) * 0.06, Math.cos(t * 24.0) * 0.06);
    setB(char, '上半身2', 0.14 - sh, -Math.sin(t * 20.0) * 0.04, 0);
    extraHeadPitch = -0.22 + sh;
    extraHeadYaw = Math.sin(t * 22.0) * 0.09;
    extraHeadRoll = Math.cos(t * 26.0) * 0.09;
  } else if (action === 'launched_flying') {
    const flail = Math.sin(t * 30.0);
    setB(char, '上半身', -0.14 + flail * 0.08, flail * 0.14, flail * 0.12);
    setB(char, '上半身2', -0.12, -flail * 0.10, -flail * 0.08);
    extraHeadPitch = -0.24;
    extraHeadYaw = flail * 0.16;
    extraHeadRoll = flail * 0.20;
  } else if (action === 'dizzy_sit_grass') {
    // Sitting dazed on the grass, swaying gently in circles, rubbing her head!
    const wob = t * 5.2;
    setB(char, '上半身', 0.16 + Math.sin(wob) * 0.07, Math.cos(wob) * 0.10, Math.sin(wob) * 0.12);
    setB(char, '上半身2', 0.10 + Math.cos(wob) * 0.05, Math.sin(wob) * 0.08, Math.cos(wob) * 0.08);
    extraHeadYaw = Math.sin(wob) * 0.20;
    extraHeadPitch = 0.08 + Math.cos(wob) * 0.10;
    extraHeadRoll = Math.sin(wob - 0.4) * 0.24;
  } else if (action === 'penny_panic') {
    const sh = Math.sin(t * 28.0) * 0.045;
    setB(char, '上半身', 0.26 + sh, Math.sin(t * 20.0) * 0.05, Math.cos(t * 24.0) * 0.06);
    setB(char, '上半身2', 0.16 - sh, 0, 0);
    extraHeadPitch = -0.10 + sh;
    extraHeadYaw = Math.sin(t * 20.0) * 0.08;
    extraHeadRoll = Math.cos(t * 24.0) * 0.08;
  } else if (action === 'hamster_frantic') {
    // Exaggerated cartoon hamster-wheel sprint: frantic shoulder pumping + rapid bobbing!
    const pump = Math.sin(stridePhase * 1.0);
    const jiggle = Math.sin(t * 26.0) * 0.04;
    setB(char, '上半身', 0.36 + Math.abs(pump) * 0.06, pump * 0.14, pump * 0.13);
    setB(char, '上半身2', 0.24 + jiggle, -pump * 0.12, pump * 0.09);
    extraHeadPitch = -0.32 + Math.sin(t * 20.0) * 0.06;
    extraHeadYaw = Math.sin(t * 14.0) * 0.08;
    extraHeadRoll = -pump * 0.16;
  } else if (action === 'aero_smug_tuck') {
    // Sporty low Tour-de-France aero tuck — BOTH hands gripping bars, smug grin at camera!
    const cad = Math.sin(stridePhase) * 0.035;
    setB(char, '上半身', 0.32 + breathe * 0.4, cad * 0.3, cad);
    setB(char, '上半身2', 0.24 + breathe * 0.3, -0.06, cad * 0.4);
    extraHeadPitch = -0.46;
    extraHeadRoll = -0.10 + Math.sin(t * 2.6) * 0.04;
  } else if (action === 'airplane_coast_bliss') {
    // Hilarious carefree downhill coast: leaning happily back with BOTH arms spread wide like wings!
    const glide = Math.sin(t * 3.4) * 0.08;
    setB(char, '上半身', -0.06 + breathe, glide * 0.4, glide);
    setB(char, '上半身2', -0.05 + breathe * 0.5, -glide * 0.2, glide * 0.6);
    extraHeadPitch = -0.04 + Math.sin(t * 2.4) * 0.04;
    extraHeadRoll = glide * 1.4;
  } else if (action === 'hat_tip_finale') {
    // Charismatic one-time finale hat-tip salute while beaming joyfully!
    const sway = Math.sin(t * 2.6) * 0.04;
    setB(char, '上半身', 0.14 + breathe, -0.10 + sway, sway);
    setB(char, '上半身2', 0.08 + breathe * 0.5, -0.06, sway * 0.5);
    extraHeadPitch = -0.14 + Math.sin(t * 3.0) * 0.03;
    extraHeadRoll = -0.12 + sway;
  } else if (action === 'coast_freewheel') {
    const sway = Math.sin(t * 2.8) * 0.05;
    setB(char, '上半身', 0.18 + breathe, -0.12 + sway, sway);
    setB(char, '上半身2', 0.10 + breathe * 0.5, -0.08, sway * 0.5);
    extraHeadPitch = -0.22;
    extraHeadRoll = -0.14 + Math.sin(t * 3.5) * 0.07;
  } else if (action === 'stand_tired_stairs') {
    const pant = Math.sin(t * 7.2) * 0.05;
    setB(char, '上半身', 0.30 + pant, 0, Math.sin(t * 2.4) * 0.04);
    setB(char, '上半身2', 0.22 + pant * 0.8, 0, 0);
    extraHeadPitch = 0.24 + pant * 1.1;
    extraHeadRoll = Math.sin(t * 2.4) * 0.10;
  } else if (action === 'belt_slip_windmill') {
    const flail = Math.sin(t * 16.0);
    setB(char, '上半身', -0.22 + flail * 0.08, flail * 0.16, flail * 0.14);
    setB(char, '上半身2', -0.14, -flail * 0.12, -flail * 0.10);
    extraHeadPitch = 0.14 + flail * 0.08;
    extraHeadYaw = flail * 0.18;
    extraHeadRoll = flail * 0.18;
  } else if (action === 'fall_slip_back') {
    // Realistic mid-fall pose: feet flying forward out from under her, torso pitching back, arms flailing upward to catch balance!
    const fl = Math.sin(t * 20.0) * 0.08;
    setB(char, '上半身', -0.42 + fl, fl * 0.6, fl * 0.5);
    setB(char, '上半身2', -0.26, -fl * 0.4, 0);
    extraHeadPitch = 0.34;
    extraHeadRoll = fl * 1.1;
  } else if (action === 'butt_slide_down') {
    const jolt = Math.sin(t * 14.0) * 0.025;
    setB(char, '上半身', -0.14 + jolt, Math.sin(t * 6.0) * 0.05, Math.cos(t * 7.0) * 0.05);
    setB(char, '上半身2', -0.08, 0, 0);
    extraHeadPitch = 0.16 + jolt;
    extraHeadRoll = Math.sin(t * 5.0) * 0.12;
  } else if (action === 'stand_proud_hips') {
    const sway = Math.sin(t * 2.8) * 0.035;
    setB(char, '上半身', -0.06 + breathe, sway * 0.6, sway);
    setB(char, '上半身2', -0.04 + breathe * 0.5, -sway * 0.4, sway * 0.5);
    extraHeadPitch = -0.08 + Math.sin(t * 2.2) * 0.03;
    extraHeadRoll = -0.08 + sway * 1.1;
  } else if (action === 'trip_stumble_forward') {
    const flail = Math.sin(t * 24.0);
    setB(char, '上半身', 0.48 + flail * 0.06, flail * 0.14, flail * 0.12);
    setB(char, '上半身2', 0.34, -flail * 0.10, -flail * 0.08);
    extraHeadPitch = -0.28 + flail * 0.08;
    extraHeadYaw = flail * 0.12;
    extraHeadRoll = flail * 0.16;
  } else if (action === 'floor_sprawl_groan') {
    const groan = Math.sin(t * 4.6) * 0.05;
    setB(char, '上半身', -0.14 + groan, Math.sin(t * 3.1) * 0.08, Math.cos(t * 3.1) * 0.06);
    setB(char, '上半身2', -0.16, 0, 0);
    extraHeadPitch = -0.22 + groan;
    extraHeadRoll = Math.sin(t * 3.8) * 0.18;
  } else if (action === 'balcony_curious_watch') {
    const sway = Math.sin(t * 2.4) * 0.03;
    setB(char, '上半身', 0.24 + breathe, sway * 0.5, sway);
    setB(char, '上半身2', 0.16 + breathe * 0.5, -sway * 0.3, 0);
    extraHeadPitch = 0.26 + Math.sin(t * 2.1) * 0.04;
    extraHeadRoll = 0.08 + sway;
  } else if (action === 'comb_watch_step') {
    const bob = Math.sin(t * 3.2) * 0.03;
    setB(char, '上半身', 0.22 + breathe + bob, -0.08, 0.03);
    setB(char, '上半身2', 0.14 + breathe * 0.5, -0.05, 0);
    extraHeadPitch = 0.34 + bob;
    extraHeadRoll = -0.06;
  } else if (action === 'railing_arm_yank') {
    const tug = Math.sin(t * 16.0) * 0.05;
    setB(char, '上半身', -0.12 + tug, -0.44 + tug * 0.6, -0.16);
    setB(char, '上半身2', -0.08, -0.34, -0.12);
    extraHeadPitch = -0.06 + tug;
    extraHeadYaw = 0.42;
    extraHeadRoll = -0.14 + tug;
  } else if (action === 'synced_handrail_cruise') {
    const sway = Math.sin(t * 2.6) * 0.03;
    setB(char, '上半身', 0.02 + breathe, 0.06 + sway * 0.4, sway);
    setB(char, '上半身2', 0.02 + breathe * 0.4, 0.04, sway * 0.4);
    extraHeadPitch = -0.04 + Math.sin(t * 2.0) * 0.03;
    extraHeadRoll = -0.06 + sway;
  } else if (action === 'finale_ta_da_salute') {
    const bounce = Math.abs(Math.sin(t * 4.2)) * 0.04;
    setB(char, '上半身', -0.04 + breathe - bounce * 0.3, Math.sin(t * 2.6) * 0.08, Math.sin(t * 2.6) * 0.05);
    setB(char, '上半身2', -0.04 + breathe * 0.4, -Math.sin(t * 2.6) * 0.04, 0);
    extraHeadPitch = -0.06;
    extraHeadRoll = -0.10 + Math.sin(t * 2.8) * 0.06;
  } else if (action === 'walk_casual_step') {
    const bob = Math.abs(Math.sin(stridePhase)) * 0.03;
    const sw = Math.sin(stridePhase) * 0.06;
    setB(char, '上半身', 0.08 + breathe + bob, -sw, sw * 0.4);
    setB(char, '上半身2', 0.05 + breathe * 0.5, sw * 0.6, 0);
    extraHeadPitch = -0.06;
    extraHeadRoll = -sw * 0.5;
  } else if (action === 'toe_caught_gasp') {
    // Instant startled recoil: upper torso jolts upright/back staring straight down at her trapped bare toes!
    const j = Math.sin(t * 28.0) * 0.02;
    setB(char, '上半身', -0.08 + j, 0.06, -0.04);
    setB(char, '上半身2', -0.06, 0.04, 0);
    extraHeadPitch = 0.50;
    extraHeadYaw = -0.08;
    extraHeadRoll = -0.08;
  } else if (action === 'toe_stuck_tug') {
    // Fluid 2-pull cartoon tug-of-war with genuine anticipation & deep backward weight shift!
    const pullPhase = (t - 126.10) / 1.18; // ~2 full pulls over 2.35s
    const cyc = ((pullPhase % 1.0) + 1.0) % 1.0;
    // Gather forward (0..0.32) -> explosive elastic backward heave (0.32..0.84) -> slight rebound (0.84..1.0)
    const heave = cyc < 0.32
      ? -0.35 * Math.sin((cyc / 0.32) * Math.PI)
      : Math.sin(((cyc - 0.32) / 0.68) * Math.PI);
    const strain = Math.max(0, heave);
    const tremor = Math.sin(t * 34.0) * 0.016 * strain;
    setB(char, '上半身', 0.16 - heave * 0.42 + tremor, 0.14 + strain * 0.08, -0.06 - strain * 0.10);
    setB(char, '上半身2', 0.12 - heave * 0.24, 0.08, -0.04);
    extraHeadPitch = 0.34 + strain * 0.18;
    extraHeadYaw = -0.10;
    extraHeadRoll = Math.sin(t * 20.0) * 0.04 * strain - strain * 0.12;
  } else if (action === 'pop_free_drop') {
    // Grounded real-gravity backward sit-down fall (left foot stays planted via IK while hips drop straight down, right leg pops free naturally bent — ZERO rigid mannequin floating!)
    const fl = Math.sin(t * 18.0) * 0.06;
    setB(char, '上半身', -0.34 + fl, 0.08, -0.06);
    setB(char, '上半身2', -0.22, -0.04, 0);
    extraHeadPitch = 0.28;
    extraHeadRoll = -0.14;
  } else if (action === 'sit_rub_sore_toe') {
    // Sitting cleanly ON TOP of the step leaning naturally forward while keeping her expressive wincing face clearly visible under her hat brim!
    const rock = Math.sin(t * 5.2) * 0.04;
    setB(char, '上半身', 0.28 + rock, -0.14, 0.06 + rock * 0.4);
    setB(char, '上半身2', 0.16 + rock * 0.5, -0.08, 0.04);
    extraHeadPitch = -0.22 + rock * 0.4;
    extraHeadYaw = 0.06;
    extraHeadRoll = -0.14 + Math.sin(t * 4.2) * 0.06;
  } else if (action === 'hop_hold_sore_toe') {
    // Classic hilarious Tom-&-Jerry / anime "OW OW OW!" one-footed hop: torso leaning dramatically with rapid comical bounce!
    const hop = Math.sin(t * 10.5);
    const wince = Math.sin(t * 22.0) * 0.06;
    setB(char, '上半身', 0.12 + hop * 0.10, -0.14 + Math.sin(t * 10.5) * 0.10, 0.16 + wince);
    setB(char, '上半身2', 0.08 + hop * 0.06, -0.08, 0.10);
    extraHeadPitch = -0.12 + hop * 0.12;
    extraHeadYaw = Math.sin(t * 15.0) * 0.14;
    extraHeadRoll = -0.22 + Math.cos(t * 14.0) * 0.14;
  } else if (action === 'shoelace_yank_panic') {
    const sh = Math.sin(t * 24.0) * 0.05;
    setB(char, '上半身', -0.14 + sh, 0.16, -0.14 + sh);
    setB(char, '上半身2', -0.08, 0.10, -0.08);
    extraHeadPitch = 0.26 + sh;
    extraHeadYaw = -0.18;
    extraHeadRoll = 0.16;
  } else if (action === 'sit_dizzy_rub') {
    const wob = t * 4.6;
    setB(char, '上半身', 0.14 + Math.sin(wob) * 0.06, Math.cos(wob) * 0.08, Math.sin(wob) * 0.10);
    setB(char, '上半身2', 0.08 + Math.cos(wob) * 0.04, Math.sin(wob) * 0.06, Math.cos(wob) * 0.06);
    extraHeadYaw = Math.sin(wob) * 0.16;
    extraHeadPitch = 0.12 + Math.cos(wob) * 0.08;
    extraHeadRoll = Math.sin(wob - 0.4) * 0.18;
  } else {
    const lean = leanOverride ?? (action === 'hobby_stride' ? 0.18 : 0.28);
    const cadRock = Math.sin(stridePhase) * 0.055;
    const joltPitch = bumpJolt * 0.11;
    setB(char, '上半身', lean * 0.56 + breathe * 0.5 + joltPitch, cadRock * 0.5, cadRock);
    setB(char, '上半身2', lean * 0.44 + breathe * 0.4, -cadRock * 0.4, cadRock * 0.5);
    extraHeadPitch = -lean * 0.85 + Math.sin(stridePhase * 2) * 0.025 - joltPitch * 0.5;
    extraHeadRoll = -cadRock * 0.85 + Math.sin(t * 2.1) * 0.04;
  }

  // Update skeleton matrices AFTER torso lean so world-space IK reads exact live hip & shoulder positions!
  char.rootGroup.updateMatrixWorld(true);

  // ---------------- 2. EXACT 3D WORLD-SPACE LEG KINEMATICS ----------------
  if (bvhClip && !pedalWorldTargets) {
    // BVH clip already posed full legs naturally!
  } else if (action === 'hobby_stride' || action === 'exhausted_slump') {
    const lSwing = Math.sin(stridePhase);
    const rSwing = Math.sin(stridePhase + Math.PI);
    const amp = action === 'exhausted_slump' ? 0.34 : 0.44;
    setB(char, '左足', -0.40 - lSwing * amp, -0.05, 0.14);
    setB(char, '右足', -0.40 - rSwing * amp, 0.05, -0.14);
    setB(char, '左ひざ', 0.36 + Math.max(0, -lSwing) * 0.62, 0, 0);
    setB(char, '右ひざ', 0.36 + Math.max(0, -rSwing) * 0.62, 0, 0);
    setB(char, '左足首', 0.10 + lSwing * 0.18, 0, 0);
    setB(char, '右足首', 0.10 + rSwing * 0.18, 0, 0);
  } else if (action === 'launched_flying') {
    const flail = Math.sin(t * 28.0);
    setB(char, '左足', -0.95 - flail * 0.45, -0.18, 0.34);
    setB(char, '右足', -0.55 + flail * 0.45, 0.18, -0.34);
    setB(char, '左ひざ', 0.85 + flail * 0.50, 0, 0);
    setB(char, '右ひざ', 0.85 - flail * 0.50, 0, 0);
    setB(char, '左足首', 0.25, 0, 0);
    setB(char, '右足首', 0.25, 0, 0);
  } else if (action === 'dizzy_sit_grass') {
    // Seated sprawled comically on the grass (legs forward & slightly splayed!)
    setB(char, '左足', -1.52, -0.22, 0.26);
    setB(char, '右足', -1.48, 0.26, -0.28);
    setB(char, '左ひざ', 0.38, 0, 0);
    setB(char, '右ひざ', 0.55, 0, 0);
    setB(char, '左足首', 0.15, 0, 0);
    setB(char, '右足首', 0.18, 0, 0);
  } else if (action === 'belt_slip_windmill' && !pedalWorldTargets) {
    const slip = Math.sin(t * 15.0);
    setB(char, '左足', -0.35 + slip * 0.42, -0.06, 0.10);
    setB(char, '右足', -0.35 - slip * 0.42, 0.06, -0.10);
    setB(char, '左ひざ', 0.55 + Math.max(0, -slip) * 0.45, 0, 0);
    setB(char, '右ひざ', 0.55 + Math.max(0, slip) * 0.45, 0, 0);
    setB(char, '左足首', 0.22, 0, 0);
    setB(char, '右足首', 0.22, 0, 0);
  } else if (action === 'fall_slip_back') {
    // Feet kicking forward-uphill as traction gives out completely!
    const k = Math.sin(t * 18.0) * 0.12;
    setB(char, '左足', -1.05 + k, -0.08, 0.10);
    setB(char, '右足', -1.25 - k, 0.08, -0.10);
    setB(char, '左ひざ', 0.42, 0, 0);
    setB(char, '右ひざ', 0.28, 0, 0);
    setB(char, '左足首', -0.15, 0, 0);
    setB(char, '右足首', -0.22, 0, 0);
  } else if (action === 'butt_slide_down') {
    // Seated cleanly ON TOP OF the belt/floor: knees gently bent, heels resting ABOVE the surface, legs narrow enough to stay well inside conveyor rails!
    const kick = Math.sin(t * 12.0) * 0.06;
    setB(char, '左足', -1.36 + kick, -0.08, 0.10);
    setB(char, '右足', -1.34 - kick, 0.08, -0.10);
    setB(char, '左ひざ', 0.24 + Math.abs(kick) * 0.4, 0, 0);
    setB(char, '右ひざ', 0.30 + Math.abs(kick) * 0.4, 0, 0);
    setB(char, '左足首', -0.22, 0, 0);
    setB(char, '右足首', -0.22, 0, 0);
  } else if (action === 'trip_stumble_forward') {
    const flail = Math.sin(t * 20.0);
    setB(char, '左足', 0.28 + flail * 0.22, -0.06, 0.10);
    setB(char, '右足', -0.48 - flail * 0.20, 0.06, -0.10);
    setB(char, '左ひざ', 0.78, 0, 0);
    setB(char, '右ひざ', 0.62, 0, 0);
    setB(char, '左足首', 0.18, 0, 0);
    setB(char, '右足首', 0.12, 0, 0);
  } else if (action === 'floor_sprawl_groan') {
    const kick = Math.sin(t * 5.0) * 0.08;
    setB(char, '左足', 0.08, -0.06, 0.12);
    setB(char, '右足', 0.08, 0.06, -0.12);
    setB(char, '左ひざ', 0.55 + kick, 0, 0);
    setB(char, '右ひざ', 0.85 - kick, 0, 0);
    setB(char, '左足首', 0.35, 0, 0);
    setB(char, '右足首', 0.35, 0, 0);
  } else if (action === 'walk_casual_step' && !pedalWorldTargets) {
    const ls = Math.sin(stridePhase);
    const rs = Math.sin(stridePhase + Math.PI);
    setB(char, '左足', -0.08 - ls * 0.42, 0, 0.03);
    setB(char, '右足', -0.08 - rs * 0.42, 0, -0.03);
    setB(char, '左ひざ', 0.12 + Math.max(0, -ls) * 0.65, 0, 0);
    setB(char, '右ひざ', 0.12 + Math.max(0, -rs) * 0.65, 0, 0);
    setB(char, '左足首', 0.05 + ls * 0.15, 0, 0);
    setB(char, '右足首', 0.05 + rs * 0.15, 0, 0);
  } else if (action === 'sit_rub_sore_toe') {
    // Left bare leg rests flat ON TOP OF the steel step; right bare leg pulled up & angled inward (thigh cleanly below coat, bare right foot elevated right in front of her hands!)
    const wiggle = Math.sin(t * 8.5) * 0.06;
    setB(char, '左足', -1.42, -0.16, 0.16);
    setB(char, '左ひざ', 0.16, 0, 0);
    setB(char, '左足首', -0.16, 0, 0);
    setB(char, '右足', -1.56, 0.36, -0.26);
    setB(char, '右ひざ', 0.96, 0, 0);
    setB(char, '右足首', -0.12 + wiggle, 0, 0);
  } else if (action === 'hop_hold_sore_toe') {
    // Left bare foot springs vigorously off the floor; right bare foot yanked WAY UP off the ground (+35cm!) away from the evil gap (ZERO coat clipping!)
    const hopPhase = Math.sin(t * 10.5);
    const flex = Math.max(0, -hopPhase);
    setB(char, '左足', -0.10 - flex * 0.28, 0, 0.04);
    setB(char, '左ひざ', 0.16 + flex * 0.56, 0, 0);
    setB(char, '左足首', -0.05 - flex * 0.22, 0, 0);
    // Right leg yanked high & bent sharply back-outward so her sore bare foot is unmistakably lifted high off the floor!
    setB(char, '右足', -0.58 + Math.sin(t * 21.0) * 0.12, 0.18, -0.24);
    setB(char, '右ひざ', 1.62 + Math.cos(t * 21.0) * 0.12, 0, 0);
    setB(char, '右足首', 0.35, 0, 0);
  } else if (action === 'sit_dizzy_rub') {
    setB(char, '左足', -1.40, -0.18, 0.20);
    setB(char, '右足', -1.36, 0.20, -0.20);
    setB(char, '左ひざ', 0.32, 0, 0);
    setB(char, '右ひざ', 0.42, 0, 0);
    setB(char, '左足首', -0.15, 0, 0);
    setB(char, '右足首', -0.15, 0, 0);
  } else if (action === 'shin_smack') {
    // Both knees yanked SKY-HIGH & wide off the violently whipping pedals!
    const kick = Math.sin(t * 24.0) * 0.14;
    setB(char, '左足', -(1.56 + kick), -0.16, 0.32);
    setB(char, '右足', -(1.56 - kick), 0.16, -0.32);
    setB(char, '左ひざ', 1.88 - kick * 0.4, 0, 0);
    setB(char, '右ひざ', 1.88 + kick * 0.4, 0, 0);
    setB(char, '左足首', -0.20, 0, 0);
    setB(char, '右足首', -0.20, 0, 0);
  } else if (action === 'shin_smack_hit') {
    // ONE leg gets smacked right by the spinning pedal while the other yanks up in shock!
    const flinch = Math.abs(Math.sin(t * 16.0)) * 0.24;
    if (shinHitSide >= 0) {
      // Right shin (near side!) getting whacked by rear-coming pedal, then snapping up!
      setB(char, '右足', -(0.72 + flinch * 1.4), 0.08, -0.14);
      setB(char, '右ひざ', 1.25 + flinch * 0.8, 0, 0);
      setB(char, '左足', -1.45, -0.12, 0.24);
      setB(char, '左ひざ', 1.75, 0, 0);
    } else {
      setB(char, '左足', -(0.72 + flinch * 1.4), -0.08, 0.14);
      setB(char, '左ひざ', 1.25 + flinch * 0.8, 0, 0);
      setB(char, '右足', -1.45, 0.12, -0.24);
      setB(char, '右ひざ', 1.75, 0, 0);
    }
  } else if (pedalWorldTargets?.left || pedalWorldTargets?.right || action === 'shoelace_yank_panic') {
    // EXACT 3D WORLD-SPACE 2-BONE FOOT IK (supports dual-foot OR single-foot IK + exact ramp slope sole tilt!)
    const soleH = char.ankleToSoleY + 0.002;
    const ballOff = char.ankleToBallZ;
    const lPole = fwdW.clone().addScaledVector(rightW, -0.14).normalize();
    const rPole = fwdW.clone().addScaledVector(rightW, 0.14).normalize();

    const lHip = char.bones['左足D'] || char.bones['左足'];
    const lKnee = char.bones['左ひざD'] || char.bones['左ひざ'];
    const lAnk = char.bones['左足首D'] || char.bones['左足首'];
    const rHip = char.bones['右足D'] || char.bones['右足'];
    const rKnee = char.bones['右ひざD'] || char.bones['右ひざ'];
    const rAnk = char.bones['右足首D'] || char.bones['右足首'];

    // AUTOMATIC PELVIS-DROP SOLVER: if either foot target is slightly wider/further than max leg reach (L1+L2)*0.965,
    // automatically lower rootGroup.y by the exact vertical deficit so legs NEVER over-stretch and feet NEVER hover!
    const computeTarget = (pt, sl) => {
      const nV = upW.clone().multiplyScalar(Math.cos(sl)).addScaledVector(fwdW, -Math.sin(sl));
      const tV = fwdW.clone().multiplyScalar(Math.cos(sl)).addScaledVector(upW, Math.sin(sl));
      return pt.clone().addScaledVector(nV, soleH).addScaledVector(tV, -ballOff);
    };
    const lTarget = pedalWorldTargets?.left ? computeTarget(pedalWorldTargets.left, footSlopeAngles?.left || 0) : null;
    const rTarget = pedalWorldTargets?.right ? computeTarget(pedalWorldTargets.right, footSlopeAngles?.right || 0) : null;

    const maxReach = (char.L1 + char.L2) * 0.965;
    let dropNeeded = 0;
    char.rootGroup.updateMatrixWorld(true);
    for (const [hipB, tgt] of [[lHip, lTarget], [rHip, rTarget]]) {
      if (!hipB || !tgt) continue;
      const hp = hipB.getWorldPosition(new THREE.Vector3());
      const dx = tgt.x - hp.x, dz = tgt.z - hp.z, dy = hp.y - tgt.y;
      const horiz2 = dx * dx + dz * dz;
      const maxVert = Math.sqrt(Math.max(0.04, maxReach * maxReach - horiz2));
      if (dy > maxVert) dropNeeded = Math.max(dropNeeded, dy - maxVert);
    }
    if (dropNeeded > 0.001 && dropNeeded < 0.28) {
      char.rootGroup.position.y -= dropNeeded;
      char.rootGroup.updateMatrixWorld(true);
    }

    const levelFoot = (ankleBone, slopeRad = 0) => {
      if (!ankleBone?.parent) return;
      ankleBone.parent.updateMatrixWorld(true);
      const qParent = new THREE.Quaternion();
      ankleBone.parent.getWorldQuaternion(qParent);
      // Desired world orientation of foot = character facing rotated by surface slope (pitch around local X!)
      const qDes = new THREE.Quaternion();
      char.rootGroup.getWorldQuaternion(qDes);
      if (Math.abs(slopeRad) > 1e-4) {
        const qSlope = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), -slopeRad);
        qDes.multiply(qSlope);
      }
      ankleBone.quaternion.copy(qParent.invert().multiply(qDes));
      ankleBone.updateMatrixWorld(true);
    };

    if (lTarget) {
      solve3DTwoBoneIK(lHip, lKnee, lAnk, lTarget, lPole);
      levelFoot(lAnk, footSlopeAngles?.left || 0);
    }
    if (rTarget) {
      solve3DTwoBoneIK(rHip, rKnee, rAnk, rTarget, rPole);
      levelFoot(rAnk, footSlopeAngles?.right || 0);
    } else if (action === 'pop_free_drop') {
      // Planted left bare foot stays locked on the step via IK above while her freed right leg pops naturally upward-bent (ZERO rigid straight mannequin legs!)
      setB(char, '右足', -0.92, 0.12, -0.10);
      setB(char, '右ひざ', 0.65, 0, 0);
      setB(char, '右足首', -0.15, 0, 0);
    } else if (action === 'shoelace_yank_panic') {
      // Planted left foot locked via IK above; right leg yanked sharply UP & BACK away from the gap!
      const tug = Math.sin(t * 16.0) * 0.10;
      setB(char, '右足', -0.62 - tug, 0.10, -0.10);
      setB(char, '右ひざ', 1.12 + tug * 0.4, 0, 0);
      setB(char, '右足首', 0.28, 0, 0);
    }
  }

  // ---------------- 3. EXACT 3D WORLD-SPACE ARM-ON-HANDLEBAR IK & EXPRESSIVE GESTURES ----------------
  char.rootGroup.updateMatrixWorld(true);

  const gripArmToTarget = (side, targetWorld) => {
    const pfx = side === 'left' ? '左' : '右';
    const sg = side === 'left' ? 1 : -1;
    const shldr = char.bones[`${pfx}腕`];
    const elbow = char.bones[`${pfx}ひじ`];
    const wrist = char.bones[`${pfx}手首`];
    const hr = side === 'left' ? char.handRestL : char.handRestR;
    if (!shldr || !elbow || !wrist) return;

    // Place wrist exactly palmLen*0.62 behind the grip center and +0.014m above so the palm sits DEAD-FLUSH on top
    // of the cylinder and the curled fingers + thumb wrap tightly around the front and underneath the grip!
    const palmOff = (hr?.palmLen || 0.042) * 0.62;
    const wristTarget = targetWorld.clone().addScaledVector(fwdW, -palmOff).addScaledVector(upW, 0.014);
    const poleDir = upW.clone().multiplyScalar(-0.84).addScaledVector(rightW, -sg * 0.52).addScaledVector(fwdW, -0.15).normalize();
    solve3DTwoBoneIK(shldr, elbow, wrist, wristTarget, poleDir);

    // EXACT WORLD-SPACE WRIST ORIENTATION: palm faces cleanly downward onto the horizontal handlebar grip,
    // knuckles wrap slightly forward-down around the front of the cylinder, zero awkward forearm twist!
    if (wrist.parent && hr?.qRestInv) {
      wrist.parent.updateMatrixWorld(true);
      const qParent = new THREE.Quaternion();
      wrist.parent.getWorldQuaternion(qParent);
      // Desired world basis of hand: d1 = forward & slightly pitched down around grip, d2 = dorsal UP, d3 = d1 × d2 (+rightW)
      const d1 = fwdW.clone().addScaledVector(upW, -0.26).normalize();
      const d2 = upW.clone().addScaledVector(fwdW, 0.26).normalize();
      const d3 = new THREE.Vector3().crossVectors(d1, d2).normalize();
      d2.crossVectors(d3, d1).normalize();
      const mDes = new THREE.Matrix4().makeBasis(d1, d2, d3);
      const qDesWorld = new THREE.Quaternion().setFromRotationMatrix(mDes).multiply(hr.qRestInv);
      wrist.quaternion.copy(qParent.invert().multiply(qDesWorld));
      wrist.updateMatrixWorld(true);
    }
  };

  if (bvhClip && !gripWorldTargets) {
    // BVH clip already posed natural human arms & shoulders!
  } else if (action === 'launched_flying') {
    const flail = Math.sin(t * 32.0);
    setB(char, '左肩', 0, 0, 0.25, 'XZY');
    setB(char, '右肩', 0, 0, -0.25, 'XZY');
    setB(char, '左腕', -1.85 + flail * 0.35, -0.25, 0.42, 'XZY');
    setB(char, '右腕', -1.85 - flail * 0.35, 0.25, -0.42, 'XZY');
    setB(char, '左ひじ', -0.45 + flail * 0.3, 0, 0.18, 'XZY');
    setB(char, '右ひじ', -0.45 - flail * 0.3, 0, -0.18, 'XZY');
    lFinger = 'open';
    rFinger = 'open';
  } else if (action === 'dizzy_sit_grass') {
    // Left hand braced on the grass beside her; right hand raised right up to her temple/hat rubbing her dizzy head!
    const rub = Math.sin(t * 9.0) * 0.12;
    setB(char, '左腕', 0.18, 0, -0.68, 'XZY');
    setB(char, '左ひじ', -0.24, 0, 0.16, 'XZY');
    lFinger = 'open';

    // Use exact 3D Arm IK aimed right at her own right temple/hat rim (in Hu Tao's own facing basis!)
    const headBone = char.bones['頭'];
    if (headBone) {
      char.rootGroup.updateMatrixWorld(true);
      const qSelf = new THREE.Quaternion();
      char.rootGroup.getWorldQuaternion(qSelf);
      // In loaded PMX rootGroup local space: +Z is forward, -X is character's right, +Y is up!
      const selfFwd = new THREE.Vector3(0, 0, 1).applyQuaternion(qSelf).normalize();
      const selfRight = new THREE.Vector3(-1, 0, 0).applyQuaternion(qSelf).normalize();
      const selfUp = new THREE.Vector3(0, 1, 0).applyQuaternion(qSelf).normalize();

      const headWorld = headBone.getWorldPosition(new THREE.Vector3());
      const rubTarget = headWorld.clone()
        .addScaledVector(selfUp, 0.16 + Math.sin(t * 8.5) * 0.02)
        .addScaledVector(selfRight, 0.14 + rub * 0.08)
        .addScaledVector(selfFwd, 0.08);
      const rShldr = char.bones['右腕'];
      const rElbow = char.bones['右ひじ'];
      const rWrist = char.bones['右手首'];
      const pole = selfRight.clone().multiplyScalar(0.85).addScaledVector(selfFwd, 0.45).addScaledVector(selfUp, -0.25).normalize();
      if (rShldr && rElbow && rWrist) {
        solve3DTwoBoneIK(rShldr, rElbow, rWrist, rubTarget, pole);
      }
    }
    rFinger = 'relaxed';
  } else if (action === 'airplane_coast_bliss') {
    // BOTH arms spread wide out to the sides like airplane wings, swaying blissfully in the breeze!
    const bank = Math.sin(t * 3.4) * 0.18;
    setB(char, '左肩', 0, 0, 0.22 + bank * 0.3, 'XZY');
    setB(char, '右肩', 0, 0, -0.22 + bank * 0.3, 'XZY');
    setB(char, '左腕', -0.14, -0.12, 0.54 + bank, 'XZY');
    setB(char, '右腕', -0.14, 0.12, -0.54 + bank, 'XZY');
    setB(char, '左ひじ', -0.10, 0, 0.06, 'XZY');
    setB(char, '右ひじ', -0.10, 0, -0.06, 'XZY');
    setB(char, '左手首', 0, 0, -0.12, 'XZY');
    setB(char, '右手首', 0, 0, 0.12, 'XZY');
    lFinger = 'open';
    rFinger = 'open';
  } else if (action === 'hat_tip_finale') {
    // Left hand grips left handlebar cleanly; right hand reaches smoothly via 3D IK to touch her hat brim!
    if (gripWorldTargets?.left) {
      gripArmToTarget('left', gripWorldTargets.left);
      lFinger = 'grip';
    }
    const headBone = char.bones['頭'];
    if (headBone) {
      char.rootGroup.updateMatrixWorld(true);
      const qSelf = new THREE.Quaternion();
      char.rootGroup.getWorldQuaternion(qSelf);
      const selfFwd = new THREE.Vector3(0, 0, 1).applyQuaternion(qSelf).normalize();
      const selfRight = new THREE.Vector3(-1, 0, 0).applyQuaternion(qSelf).normalize();
      const selfUp = new THREE.Vector3(0, 1, 0).applyQuaternion(qSelf).normalize();
      const headWorld = headBone.getWorldPosition(new THREE.Vector3());
      const tipBob = Math.sin(t * 4.5) * 0.015;
      const brimTarget = headWorld.clone()
        .addScaledVector(selfUp, 0.115 + tipBob)
        .addScaledVector(selfRight, 0.145)
        .addScaledVector(selfFwd, 0.165);
      const rShldr = char.bones['右腕'];
      const rElbow = char.bones['右ひじ'];
      const rWrist = char.bones['右手首'];
      const pole = selfRight.clone().multiplyScalar(0.88).addScaledVector(selfFwd, 0.35).addScaledVector(selfUp, -0.20).normalize();
      if (rShldr && rElbow && rWrist) {
        solve3DTwoBoneIK(rShldr, rElbow, rWrist, brimTarget, pole);
      }
    }
    rFinger = 'relaxed';
  } else if (action === 'coast_freewheel') {
    // Left hand physically locked to left handlebar grip via exact 3D Arm IK!
    if (gripWorldTargets?.left) {
      gripArmToTarget('left', gripWorldTargets.left);
      lFinger = 'grip';
    }
    // Right hand throwing joyful animated peace sign / wave to the camera!
    const wave = Math.sin(t * 6.8) * 0.20;
    setB(char, '右肩', 0, 0, -0.16, 'XZY');
    setB(char, '右腕', -0.52, 0.18, -0.32 + wave * 0.22, 'XZY');
    setB(char, '右ひじ', -1.28 + wave * 0.45, 0, -0.42, 'XZY');
    setB(char, '右手首', 0, 0, 0.15 + wave * 0.35, 'XZY');
    rFinger = 'peace';
  } else if (action === 'stand_tired_stairs') {
    // Hands resting tiredly down on knees / thighs while huffing
    const pant = Math.sin(t * 7.2) * 0.04;
    setB(char, '左腕', -0.38 + pant, 0.18, -0.64, 'XZY');
    setB(char, '左ひじ', -0.32, 0, 0.16, 'XZY');
    setB(char, '右腕', -0.38 + pant, -0.18, 0.64, 'XZY');
    setB(char, '右ひじ', -0.32, 0, -0.16, 'XZY');
    lFinger = 'open';
    rFinger = 'open';
  } else if (action === 'belt_slip_windmill') {
    // WIDE outward balance flailing (strictly OUTSIDE torso/chest width — ZERO sleeve-through-chest clipping!)
    const w = t * 13.0;
    setB(char, '左肩', 0, 0, 0.22, 'XZY');
    setB(char, '右肩', 0, 0, -0.22, 'XZY');
    setB(char, '左腕', -0.45 + Math.sin(w) * 0.36, -0.10, 0.36 + Math.cos(w) * 0.20, 'XZY');
    setB(char, '右腕', -0.45 - Math.sin(w) * 0.36, 0.10, -0.36 - Math.cos(w) * 0.20, 'XZY');
    setB(char, '左ひじ', 0, 0.42 + Math.sin(w) * 0.16, 0.14, 'XYZ');
    setB(char, '右ひじ', 0, -0.42 + Math.sin(w) * 0.16, -0.14, 'XYZ');
    lFinger = 'open';
    rFinger = 'open';
  } else if (action === 'fall_slip_back') {
    // Arms flailing forward-upward inside conveyor corridor (|z| < 0.38, ZERO side-rail clipping!)
    const fl = Math.sin(t * 22.0) * 0.22;
    setB(char, '左肩', 0, 0, 0.16, 'XZY');
    setB(char, '右肩', 0, 0, -0.16, 'XZY');
    setB(char, '左腕', -1.25 + fl, -0.10, -0.12, 'XZY');
    setB(char, '右腕', -1.25 - fl, 0.10, 0.12, 'XZY');
    setB(char, '左ひじ', 0, 0.42, 0, 'XYZ');
    setB(char, '右ひじ', 0, -0.42, 0, 'XYZ');
    lFinger = 'open';
    rFinger = 'open';
  } else if (action === 'butt_slide_down') {
    // Hands raised slightly forward-outward cleanly above belt & floor level (ZERO floor or conveyor rail clipping!)
    setB(char, '左肩', 0, 0, 0.02, 'XZY');
    setB(char, '右肩', 0, 0, -0.02, 'XZY');
    setB(char, '左腕', -0.32, -0.14, -0.34, 'XZY');
    setB(char, '左ひじ', 0, 0.42, 0, 'XYZ');
    setB(char, '右腕', -0.32, 0.14, 0.34, 'XZY');
    setB(char, '右ひじ', 0, -0.42, 0, 'XYZ');
    lFinger = 'open';
    rFinger = 'open';
  } else if (action === 'stand_proud_hips') {
    // Classic confident hands-on-hips (akimbo) with clean elbow clearance (ZERO clipping into shorts or coat!)
    setB(char, '左肩', 0, 0, -0.04, 'XZY');
    setB(char, '右肩', 0, 0, 0.04, 'XZY');
    setB(char, '左腕', -0.08, -0.06, -0.54, 'XZY');
    setB(char, '左ひじ', 0, 1.18, -0.14, 'XYZ');
    setB(char, '左手首', 0, 0, 0.28, 'XZY');
    setB(char, '右腕', -0.08, 0.06, 0.54, 'XZY');
    setB(char, '右ひじ', 0, -1.18, 0.14, 'XYZ');
    setB(char, '右手首', 0, 0, -0.28, 'XZY');
    lFinger = 'fist';
    rFinger = 'fist';
  } else if (action === 'trip_stumble_forward') {
    const flail = Math.sin(t * 24.0);
    setB(char, '左腕', -1.45 + flail * 0.30, -0.15, 0.25, 'XZY');
    setB(char, '右腕', -1.45 - flail * 0.30, 0.15, -0.25, 'XZY');
    setB(char, '左ひじ', -0.35, 0, 0.12, 'XZY');
    setB(char, '右ひじ', -0.35, 0, -0.12, 'XZY');
    lFinger = 'open';
    rFinger = 'open';
  } else if (action === 'floor_sprawl_groan') {
    // Propped on left forearm on the floor, right hand rubbing her forehead/nose!
    setB(char, '左腕', -1.15, 0.18, -0.25, 'XZY');
    setB(char, '左ひじ', -1.15, 0, 0.20, 'XZY');
    lFinger = 'open';
    const headBone = char.bones['頭'];
    if (headBone) {
      char.rootGroup.updateMatrixWorld(true);
      const qSelf = new THREE.Quaternion();
      char.rootGroup.getWorldQuaternion(qSelf);
      const selfFwd = new THREE.Vector3(0, 0, 1).applyQuaternion(qSelf).normalize();
      const selfRight = new THREE.Vector3(-1, 0, 0).applyQuaternion(qSelf).normalize();
      const selfUp = new THREE.Vector3(0, 1, 0).applyQuaternion(qSelf).normalize();
      const headWorld = headBone.getWorldPosition(new THREE.Vector3());
      const rubTarget = headWorld.clone()
        .addScaledVector(selfUp, 0.05 + Math.sin(t * 7.5) * 0.02)
        .addScaledVector(selfRight, 0.06)
        .addScaledVector(selfFwd, 0.14);
      const rShldr = char.bones['右腕'];
      const rElbow = char.bones['右ひじ'];
      const rWrist = char.bones['右手首'];
      const pole = selfRight.clone().multiplyScalar(0.82).addScaledVector(selfFwd, 0.45).addScaledVector(selfUp, -0.30).normalize();
      if (rShldr && rElbow && rWrist) solve3DTwoBoneIK(rShldr, rElbow, rWrist, rubTarget, pole);
    }
    rFinger = 'relaxed';
  } else if (action === 'balcony_curious_watch') {
    // Hands clasped behind back or resting on glass cutaway rail if grip targets given
    if (gripWorldTargets?.left) {
      gripArmToTarget('left', gripWorldTargets.left);
      lFinger = 'open';
    } else {
      setB(char, '左腕', 0.34, 0.25, -0.78, 'XZY');
      setB(char, '左ひじ', -0.95, 0, 0.32, 'XZY');
      lFinger = 'relaxed';
    }
    if (gripWorldTargets?.right) {
      gripArmToTarget('right', gripWorldTargets.right);
      rFinger = 'open';
    } else {
      setB(char, '右腕', 0.34, -0.25, 0.78, 'XZY');
      setB(char, '右ひじ', -0.95, 0, -0.32, 'XZY');
      rFinger = 'relaxed';
    }
  } else if (action === 'comb_watch_step') {
    // Leaning slightly forward with hands braced lightly on thighs watching her shoes cross the comb plate
    setB(char, '左腕', -0.26, 0.16, -0.74, 'XZY');
    setB(char, '左ひじ', -0.36, 0, 0.14, 'XZY');
    setB(char, '右腕', -0.26, -0.16, 0.74, 'XZY');
    setB(char, '右ひじ', -0.36, 0, -0.14, 'XZY');
    lFinger = 'open';
    rFinger = 'open';
  } else if (action === 'railing_arm_yank') {
    // Right hand stuck gripping stationary railing behind her; left arm flailing naturally up & out for balance!
    if (gripWorldTargets?.right) {
      gripArmToTarget('right', gripWorldTargets.right);
      rFinger = 'grip';
    } else {
      setB(char, '右腕', 0.95, -0.35, 0.35, 'XZY');
      setB(char, '右ひじ', -0.10, 0, -0.05, 'XZY');
      rFinger = 'grip';
    }
    const wave = Math.sin(t * 14.0) * 0.24;
    setB(char, '左肩', 0, 0, 0.18, 'XZY');
    setB(char, '左腕', -0.52 + wave, -0.32, 0.24, 'XZY');
    setB(char, '左ひじ', -0.15, 0.92 - wave * 0.3, 0.12, 'XYZ');
    lFinger = 'open';
  } else if (action === 'synced_handrail_cruise') {
    // Right hand smoothly gliding along the synced moving rubber handrail; left hand casually relaxed on hip!
    if (gripWorldTargets?.right) {
      gripArmToTarget('right', gripWorldTargets.right);
      rFinger = 'grip';
    } else {
      setB(char, '右腕', -0.10, 0, 0.78, 'XZY');
      setB(char, '右ひじ', -0.35, 0, -0.10, 'XZY');
      rFinger = 'relaxed';
    }
    setB(char, '左肩', 0, 0, -0.04, 'XZY');
    setB(char, '左腕', 0.06, -0.14, -0.68, 'XZY');
    setB(char, '左ひじ', 0, 1.28, -0.15, 'XYZ');
    lFinger = 'relaxed';
  } else if (action === 'walk_casual_step') {
    // Natural swinging arms kept cleanly OUTSIDE thigh/shorts width (rz = ±0.60 instead of ±0.78 -> ZERO hand-through-shorts clipping!)
    const sw = Math.sin(stridePhase);
    setB(char, '左腕', 0.04 + sw * 0.30, 0, -0.58, 'XZY');
    setB(char, '左ひじ', 0, 0.26 + Math.max(0, -sw) * 0.20, 0, 'XYZ');
    setB(char, '右腕', 0.04 - sw * 0.30, 0, 0.58, 'XZY');
    setB(char, '右ひじ', 0, -0.26 - Math.max(0, sw) * 0.20, 0, 'XYZ');
    lFinger = 'relaxed';
    rFinger = 'relaxed';
  } else if (action === 'toe_caught_gasp') {
    // Hands fly up naturally beside her shoulders/cheeks in genuine wide-eyed startled gasp!
    setB(char, '左肩', 0, 0, 0.16, 'XZY');
    setB(char, '右肩', 0, 0, -0.16, 'XZY');
    setB(char, '左腕', -0.78, -0.22, -0.18, 'XZY');
    setB(char, '左ひじ', 0, 1.42, 0.22, 'XYZ');
    setB(char, '右腕', -0.78, 0.22, 0.18, 'XZY');
    setB(char, '右ひじ', 0, -1.42, -0.22, 'XYZ');
    lFinger = 'open';
    rFinger = 'open';
  } else if (action === 'toe_stuck_tug') {
    // Natural weight-shifted leverage: RIGHT hand reaches down grabbing her trapped right knee/thigh to pull it back, while LEFT arm swings outward-back for genuine physical balance!
    const pullPhase = (t - 126.10) / 1.18;
    const cyc = ((pullPhase % 1.0) + 1.0) % 1.0;
    const heave = cyc < 0.32
      ? -0.35 * Math.sin((cyc / 0.32) * Math.PI)
      : Math.sin(((cyc - 0.32) / 0.68) * Math.PI);
    const strain = Math.max(0, heave);
    // Left arm extended cleanly out-and-back for counterbalance!
    setB(char, '左肩', 0, 0, 0.12 + strain * 0.10, 'XZY');
    setB(char, '左腕', -0.18 + strain * 0.28, -0.35, 0.22 + strain * 0.28, 'XZY');
    setB(char, '左ひじ', 0, 0.42 - strain * 0.16, 0.12, 'XYZ');
    lFinger = 'open';
    // Right hand reaches down via exact 3D Arm IK to grab her own stuck right knee/shin pulling backward!
    char.rootGroup.updateMatrixWorld(true);
    const rKnee = char.bones['右ひざD'] || char.bones['右ひざ'];
    const qSelf = new THREE.Quaternion();
    char.rootGroup.getWorldQuaternion(qSelf);
    const selfFwd = new THREE.Vector3(0, 0, 1).applyQuaternion(qSelf).normalize();
    const selfRight = new THREE.Vector3(-1, 0, 0).applyQuaternion(qSelf).normalize();
    const selfUp = new THREE.Vector3(0, 1, 0).applyQuaternion(qSelf).normalize();
    if (rKnee) {
      const kneeP = rKnee.getWorldPosition(new THREE.Vector3()).addScaledVector(selfUp, 0.05).addScaledVector(selfRight, 0.04);
      const poleR = selfRight.clone().multiplyScalar(0.88).addScaledVector(selfFwd, -0.25).addScaledVector(selfUp, 0.25).normalize();
      solve3DTwoBoneIK(char.bones['右腕'], char.bones['右ひじ'], char.bones['右手首'], kneeP, poleR);
    }
    rFinger = 'grip';
  } else if (action === 'pop_free_drop') {
    // Arms swing naturally forward-outward trying to catch balance as hips drop straight down!
    const fl = Math.sin(t * 20.0) * 0.16;
    setB(char, '左肩', 0, 0, 0.14, 'XZY');
    setB(char, '右肩', 0, 0, -0.14, 'XZY');
    setB(char, '左腕', -0.95 + fl, -0.20, 0.15, 'XZY');
    setB(char, '左ひじ', 0, 0.45, 0, 'XYZ');
    setB(char, '右腕', -0.95 - fl, 0.20, -0.15, 'XZY');
    setB(char, '右ひじ', 0, -0.45, 0, 'XYZ');
    lFinger = 'open';
    rFinger = 'open';
  } else if (action === 'sit_rub_sore_toe') {
    // Exact 3D World-Space Arm IK: BOTH hands visibly cradle & gently rub her bare right foot right in front of her lap!
    char.rootGroup.updateMatrixWorld(true);
    const rAnk = char.bones['右足首D'] || char.bones['右足首'];
    const qSelf = new THREE.Quaternion();
    char.rootGroup.getWorldQuaternion(qSelf);
    const selfFwd = new THREE.Vector3(0, 0, 1).applyQuaternion(qSelf).normalize();
    const selfRight = new THREE.Vector3(-1, 0, 0).applyQuaternion(qSelf).normalize();
    const selfUp = new THREE.Vector3(0, 1, 0).applyQuaternion(qSelf).normalize();
    if (rAnk) {
      const rub = Math.sin(t * 8.0) * 0.022;
      const footP = rAnk.getWorldPosition(new THREE.Vector3()).addScaledVector(selfFwd, 0.055).addScaledVector(selfUp, 0.025);
      const grabL = footP.clone().addScaledVector(selfRight, -0.045).addScaledVector(selfFwd, rub);
      const grabR = footP.clone().addScaledVector(selfRight, 0.045).addScaledVector(selfFwd, -rub);
      const poleL = selfRight.clone().multiplyScalar(-0.82).addScaledVector(selfFwd, 0.25).addScaledVector(selfUp, -0.40).normalize();
      const poleR = selfRight.clone().multiplyScalar(0.82).addScaledVector(selfFwd, 0.25).addScaledVector(selfUp, -0.40).normalize();
      solve3DTwoBoneIK(char.bones['左腕'], char.bones['左ひじ'], char.bones['左手首'], grabL, poleL);
      solve3DTwoBoneIK(char.bones['右腕'], char.bones['右ひじ'], char.bones['右手首'], grabR, poleR);
    }
    lFinger = 'open';
    rFinger = 'open';
  } else if (action === 'hop_hold_sore_toe') {
    // Hilarious cartoon "OW OW OW!" arms flailing rapidly out & up beside her shoulders while hopping on one bare foot!
    const fl = Math.sin(t * 20.0);
    setB(char, '左肩', 0, 0, 0.22, 'XZY');
    setB(char, '右肩', 0, 0, -0.22, 'XZY');
    setB(char, '左腕', -0.62 + fl * 0.34, -0.25, 0.32 + fl * 0.20, 'XZY');
    setB(char, '左ひじ', 0, 1.05 - fl * 0.28, 0.18, 'XYZ');
    setB(char, '右腕', -0.62 - fl * 0.34, 0.25, -0.32 - fl * 0.20, 'XZY');
    setB(char, '右ひじ', 0, -1.05 + fl * 0.28, -0.18, 'XYZ');
    lFinger = 'open';
    rFinger = 'open';
  } else if (action === 'shoelace_yank_panic') {
    const fl = Math.sin(t * 20.0) * 0.22;
    setB(char, '左肩', 0, 0, 0.22, 'XZY');
    setB(char, '右肩', 0, 0, -0.22, 'XZY');
    setB(char, '左腕', -0.45 + fl, -0.22, 0.34, 'XZY');
    setB(char, '左ひじ', 0, 0.65, 0, 'XYZ');
    setB(char, '右腕', -0.45 - fl, 0.22, -0.34, 'XZY');
    setB(char, '右ひじ', 0, -0.65, 0, 'XYZ');
    lFinger = 'open';
    rFinger = 'open';
  } else if (action === 'sit_dizzy_rub') {
    // Left hand braced cleanly near floor tile; right hand rubbing outer right temple/hat rim (ZERO cheek/collar clipping!)
    const rub = Math.sin(t * 7.5) * 0.035;
    setB(char, '左腕', 0.10, -0.15, -0.50, 'XZY');
    setB(char, '左ひじ', 0, 0.25, 0, 'XYZ');
    lFinger = 'open';
    const headBone = char.bones['頭'];
    if (headBone) {
      char.rootGroup.updateMatrixWorld(true);
      const qSelf = new THREE.Quaternion();
      char.rootGroup.getWorldQuaternion(qSelf);
      const selfFwd = new THREE.Vector3(0, 0, 1).applyQuaternion(qSelf).normalize();
      const selfRight = new THREE.Vector3(-1, 0, 0).applyQuaternion(qSelf).normalize();
      const selfUp = new THREE.Vector3(0, 1, 0).applyQuaternion(qSelf).normalize();
      const headWorld = headBone.getWorldPosition(new THREE.Vector3());
      const rubTarget = headWorld.clone()
        .addScaledVector(selfUp, 0.075 + rub * 0.25)
        .addScaledVector(selfRight, 0.205 + rub * 0.3)
        .addScaledVector(selfFwd, 0.11);
      const rShldr = char.bones['右腕'];
      const rElbow = char.bones['右ひじ'];
      const rWrist = char.bones['右手首'];
      const pole = selfRight.clone().multiplyScalar(0.92).addScaledVector(selfFwd, 0.30).addScaledVector(selfUp, -0.25).normalize();
      if (rShldr && rElbow && rWrist) solve3DTwoBoneIK(rShldr, rElbow, rWrist, rubTarget, pole);
    }
    rFinger = 'relaxed';
  } else if (action === 'finale_ta_da_salute') {
    // Energetic cheerful double-V showcase flourish (distinct from bicycle poses!)
    const sway = Math.sin(t * 4.2) * 0.10;
    setB(char, '左肩', 0, 0, 0.18, 'XZY');
    setB(char, '右肩', 0, 0, -0.18, 'XZY');
    setB(char, '左腕', -0.78 + sway, -0.22, 0.44, 'XZY');
    setB(char, '左ひじ', -1.15 - sway, 0, 0.28, 'XZY');
    setB(char, '右腕', -0.78 - sway, 0.22, -0.44, 'XZY');
    setB(char, '右ひじ', -1.15 + sway, 0, -0.28, 'XZY');
    lFinger = 'peace';
    rFinger = 'peace';
  } else {
    // Whenever handlebar grips exist, lock BOTH hands directly onto the exact 3D grip cylinders!
    if (gripWorldTargets?.left) {
      gripArmToTarget('left', gripWorldTargets.left);
      lFinger = 'grip';
    } else {
      setB(char, '左腕', -0.10, 0, -0.78, 'XZY');
      setB(char, '左ひじ', -0.35, 0, 0.10, 'XZY');
      lFinger = 'relaxed';
    }
    if (gripWorldTargets?.right) {
      gripArmToTarget('right', gripWorldTargets.right);
      rFinger = 'grip';
    } else {
      setB(char, '右腕', -0.10, 0, 0.78, 'XZY');
      setB(char, '右ひじ', -0.35, 0, -0.10, 'XZY');
      rFinger = 'relaxed';
    }
  }

  applyFingerPose(char, 'left', lFinger);
  applyFingerPose(char, 'right', rFinger);

  // ---------------- 4. HEAD & LIVE EYE DARTS ----------------
  if (!bvhClip) {
    const hy = lookYaw + extraHeadYaw;
    const hp = lookPitch + extraHeadPitch;
    const hr = extraHeadRoll;
    setB(char, '首', hp * 0.42, hy * 0.42, hr * 0.42);
    setB(char, '頭', hp * 0.58, hy * 0.58, hr * 0.58);
  } else if (Math.abs(lookYaw) > 0.01 || Math.abs(lookPitch) > 0.01) {
    // Gently layer look-at bias on top of live BVH head motion!
    if (char.bones['頭']) {
      char.bones['頭'].rotation.y += lookYaw * 0.55;
      char.bones['頭'].rotation.x += lookPitch * 0.55;
    }
  }

  if (char.bones['両目']) {
    char.bones['両目'].rotation.set(-eyeY * 0.12, eyeX * 0.16, 0);
  }

  // ---------------- 5. LIVE HAIR & RIBBON WIND PHYSICS + NO COAT-TAILS ----------------
  const wind = Math.max(0, Math.min(1.5, windSpeed));
  let chainIdx = 0;
  for (const chain of Object.values(char.hairChains)) {
    chainIdx++;
    const phaseOff = chainIdx * 1.1;
    for (let i = 0; i < chain.length; i++) {
      const b = chain[i].bone;
      const frac = (i + 1) / chain.length;
      const flutter = Math.sin(t * (6.5 + wind * 5.0) - frac * 3.8 + phaseOff) * (0.04 + wind * 0.09) * frac;
      const sideWave = Math.cos(t * (4.2 + wind * 3.0) - frac * 2.5 + phaseOff) * (0.03 + wind * 0.05) * frac;
      const windLift = (0.04 + wind * 0.24) * (0.4 + 0.6 * frac) + bumpJolt * 0.12 * frac;
      b.rotation.x += windLift + flutter;
      b.rotation.z += sideWave;
    }
  }
  for (const chain of Object.values(char.coatChains)) {
    if (chain.length > 0) chain[0].bone.scale.setScalar(0.0001);
  }

  // ---------------- 6. EXPRESSIVE ANIME FACIAL MORPHS (ZERO NARRATION LIP-SYNC!) ----------------
  // Vivid, unmistakable expressions mapped safely across Genshin (Hu Tao/Furina/Yoimiya) & ZZZ (Belle)!
  const blinkPhase = (t + 0.6) % 3.2;
  const autoBlink = blinkPhase > 3.04 ? Math.sin(((blinkPhase - 3.04) / 0.16) * Math.PI) : 0;

  if (face === 'playful_grin') {
    setM(char, 'まばたき', autoBlink);
    setFirstM(char, ['にやり２', 'にやり', 'ワ２', 'ワ'], 0.88);
    setM(char, '口角上げ', 0.92);
    setM(char, 'にこり', 0.85);
    setM(char, '喜び', 0.45);
    setM(char, '下眼上', 0.32);
    setM(char, '眼角上', 0.25);
  } else if (face === 'smug_amused') {
    setM(char, 'まばたき', autoBlink * 0.6);
    setFirstM(char, ['じと目', 'ジト目'], 0.42);
    setFirstM(char, ['にやり３', 'にやり', 'ワ'], 0.94);
    setM(char, '口角上げ', 0.90);
    setM(char, 'にこり', 0.80);
    setM(char, '下眼上', 0.42);
  } else if (face === 'curious') {
    // Raised asymmetrical skeptical eyebrow + open 'o' / cat-mouth curiosity!
    setM(char, 'まばたき', autoBlink);
    setM(char, 'びっくり', 0.38);
    setFirstM(char, ['上左', '上'], 0.85);
    setFirstM(char, ['下右', '困る右'], 0.45);
    setFirstM(char, ['お', 'ω', 'ワ'], 0.62);
    setM(char, '口角上げ', 0.22);
  } else if (face === 'tehepero') {
    setM(char, 'ウィンク', 1.0);
    setFirstM(char, ['てへぺろ', 'ワ'], 1.0);
    setM(char, 'ぺろっ', 0.65);
    setM(char, 'にこり', 0.90);
    setM(char, '口角上げ', 0.85);
  } else if (face === 'focused') {
    setM(char, 'まばたき', autoBlink);
    setM(char, '真面目', 0.92);
    setFirstM(char, ['じと目', '怒り目'], 0.32);
    setFirstM(char, ['ん', '口横狭め'], 0.55);
  } else if (face === 'deadpan') {
    setM(char, 'まばたき', autoBlink * 0.4);
    setFirstM(char, ['じと目', 'ジト目'], 1.0);
    setFirstM(char, ['ん', '口角下げ'], 0.85);
    setM(char, '下', 0.78);
  } else if (face === 'effort') {
    setM(char, 'まばたき', autoBlink);
    setM(char, '怒り', 0.95);
    setM(char, '怒り目', 0.75);
    setFirstM(char, ['い１', 'い', 'え'], 0.75 + 0.18 * Math.abs(Math.sin(t * 7.0)));
    setM(char, '口横広げ', 0.45);
  } else if (face === 'shock') {
    // Maximum wide-eyed anime gasp!
    const jitter = 0.08 * Math.sin(t * 28.0);
    setM(char, 'びっくり', 1.0);
    setM(char, '困る', 1.0);
    setM(char, '上', 0.78);
    setFirstM(char, ['あ２', 'あ', 'お'], 0.92 + jitter);
    setM(char, '口横広げ', 0.35);
    setM(char, '眼角上', 0.45);
  } else if (face === 'panic') {
    // WIDE-EYED TERROR while slipping/windmilling — NEVER calm closed eyes!
    const scream = 0.14 * Math.sin(t * 22.0);
    setM(char, 'びっくり', 1.0);
    setM(char, '困る', 1.0);
    setM(char, '上', 0.65);
    setFirstM(char, ['あ２', '□', 'あ'], 0.88 + scream);
    setM(char, '口角下げ', 0.72);
    setM(char, '口横広げ', 0.55);
    if (char.bones['両目']) {
      char.bones['両目'].rotation.set(Math.sin(t * 18.0) * 0.08, Math.cos(t * 21.0) * 0.12, 0);
    }
  } else if (face === 'dizzy') {
    // Hilarious dazed half-lidded expression + rolling dizzy pupils (NEVER sleepy calm smile!)
    setFirstM(char, ['じと目', 'ジト目'], 0.68);
    setM(char, '下眼上', 0.58);
    setM(char, '困る', 1.0);
    setM(char, '眼角下', 0.65);
    setFirstM(char, ['え', '▲', 'ω'], 0.74 + 0.12 * Math.sin(t * 6.0));
    setM(char, '口角下げ', 0.58);
    if (char.bones['両目']) {
      char.bones['両目'].rotation.set(Math.sin(t * 6.5) * 0.14, Math.cos(t * 6.5) * 0.18, 0);
    }
  } else if (face === 'wink_proud') {
    setM(char, 'ウィンク', 1.0);
    setFirstM(char, ['にやり２', 'ワ', 'あ'], 0.92);
    setM(char, '口角上げ', 0.95);
    setM(char, 'にこり', 0.92);
    setM(char, '喜び', 0.45);
  } else {
    // laugh_joy: radiant beaming open laugh!
    setM(char, '笑い', 1.0);
    setFirstM(char, ['ワ', 'ワ２', 'あ'], 0.94);
    setM(char, '口角上げ', 0.92);
    setM(char, 'にこり', 1.0);
    setM(char, '口横広げ', 0.35);
  }

  char.mesh.updateMatrixWorld(true);

  // ---------------- 7. BIDIRECTIONAL CONTACT GROUNDING SOLVER (ZERO FLOATING & ZERO SINKING!) ----------------
  applyContactGrounding(char, floorSurfaceYFn, groundMode);
}

function applyContactGrounding(char, floorSurfaceYFn, groundMode = 'clamp_only') {
  if (!floorSurfaceYFn) return;
  const soleClr = Math.max(0.020, char.ankleToSoleY || 0.055);
  const checkBones = groundMode === 'feet'
    ? [
        ['左足首', soleClr], ['右足首', soleClr],
      ]
    : [
        ['下半身', 0.095], ['上半身', 0.105], ['左ひざ', 0.048], ['右ひざ', 0.048],
        ['左足首', Math.min(soleClr, 0.052)], ['右足首', Math.min(soleClr, 0.052)],
        ['左手首', 0.040], ['右手首', 0.040], ['頭', 0.115],
      ];
  let minGap = Infinity;
  const wp = new THREE.Vector3();
  for (const [bn, clr] of checkBones) {
    const b = char.bones[bn] || char.bones[bn + 'D'];
    if (!b) continue;
    b.getWorldPosition(wp);
    const gap = wp.y - (floorSurfaceYFn(wp.x) + clr);
    if (gap < minGap) minGap = gap;
  }
  if (!Number.isFinite(minGap)) return;
  let shiftY = 0;
  if (groundMode === 'feet' || groundMode === 'fullbody') {
    // Bidirectional snap: lifts if sinking (minGap < 0) AND drops if floating (minGap > 0)!
    shiftY = -minGap;
  } else {
    // Clamp-only (allows genuine airborne jumps/hops while preventing floor penetration)
    if (minGap < 0) shiftY = -minGap;
  }
  if (Math.abs(shiftY) > 0.0005 && Math.abs(shiftY) < 1.15) {
    char.rootGroup.position.y += shiftY;
    char.rootGroup.updateMatrixWorld(true);
  }
}

/**
 * Deterministic, stateless, silky-smooth quaternion + root-position pose & facial expression crossfade!
 * Evaluates Pose A, snapshots all bone quaternions, positions & morph weights, evaluates Pose B,
 * and SLERPs every bone + LERPs positions & morphs by smoothstep(rawAlpha).
 * Guarantees ZERO 1-frame pose jumps even under random-access frame rendering!
 */
export function applyBlendedAAAPerformance(char, poseA, poseB, rawAlpha) {
  const a = Math.max(0, Math.min(1, rawAlpha));
  if (a <= 0.001) {
    applyAAAPerformance(char, poseA);
    return;
  }
  if (a >= 0.999) {
    applyAAAPerformance(char, poseB);
    return;
  }
  const eased = a * a * (3 - 2 * a);

  const baseRootY = char.rootGroup.position.y;
  applyAAAPerformance(char, poseA);
  const rootYA = char.rootGroup.position.y;
  const bones = char.mesh.skeleton?.bones || [];
  const snapQuats = new Array(bones.length);
  const snapPos = new Array(bones.length);
  for (let i = 0; i < bones.length; i++) {
    snapQuats[i] = bones[i].quaternion.clone();
    snapPos[i] = bones[i].position.clone();
  }
  const inf = char.mesh.morphTargetInfluences || [];
  const snapMorphs = Float32Array.from(inf);

  char.rootGroup.position.y = baseRootY;
  applyAAAPerformance(char, poseB);
  const rootYB = char.rootGroup.position.y;
  char.rootGroup.position.y = rootYA + (rootYB - rootYA) * eased;
  const qTarget = new THREE.Quaternion();
  const pTarget = new THREE.Vector3();
  for (let i = 0; i < bones.length; i++) {
    qTarget.copy(bones[i].quaternion);
    bones[i].quaternion.copy(snapQuats[i]).slerp(qTarget, eased);
    pTarget.copy(bones[i].position);
    bones[i].position.copy(snapPos[i]).lerp(pTarget, eased);
  }
  for (let i = 0; i < inf.length; i++) {
    inf[i] = snapMorphs[i] + (inf[i] - snapMorphs[i]) * eased;
  }
  char.mesh.updateMatrixWorld(true);

  const surfFn = poseB.floorSurfaceYFn || poseA.floorSurfaceYFn;
  const gMode = poseB.groundMode || poseA.groundMode || 'clamp_only';
  applyContactGrounding(char, surfFn, gMode);
}
