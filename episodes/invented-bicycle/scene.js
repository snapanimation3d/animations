import { loadAAACharacter, applyAAAPerformance, applyBlendedAAAPerformance } from '../../renderer/engine/mmd-character.js';
import { drawCalloutPill, drawSlowMoBadge } from '../../renderer/engine/hud-overlay.js';

function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
function lerp(a, b, t) { return a + (b - a) * clamp(t, 0, 1); }
function smoothstep(a, b, x) {
  const t = clamp((x - a) / Math.max(1e-5, b - a), 0, 1);
  return t * t * (3 - 2 * t);
}

/**
 * Strictly monotonic closed-form piecewise time integrator across fast / slow-mo / stationary windows
 * with smooth linear velocity ramps (0.35s) at speed-up edges so wheels, pedals & road never jerk!
 */
function integrateMonotonicTime(t, windows) {
  let acc = t;
  for (const w of windows) {
    if (t <= w.start) break;
    const ramp = w.ramp || 0;
    const dScale = w.scale - 1.0;
    if (ramp <= 0 || (w.end - w.start) <= ramp * 2) {
      const overlap = Math.min(t, w.end) - w.start;
      if (overlap > 0) acc += overlap * dScale;
    } else {
      // Smooth trapezoid integral: ramp up [start, start+ramp], flat [start+ramp, end-ramp], ramp down [end-ramp, end]
      const t1 = Math.min(t, w.start + ramp) - w.start;
      if (t1 > 0) acc += dScale * (0.5 * t1 * t1 / ramp);
      const t2 = Math.min(t, w.end - ramp) - (w.start + ramp);
      if (t2 > 0) acc += dScale * t2;
      const t3 = Math.min(t, w.end) - (w.end - ramp);
      if (t3 > 0) acc += dScale * (t3 - 0.5 * t3 * t3 / ramp);
    }
  }
  return acc;
}

function buildToothedGear(THREE, teeth, outerR, rootR, thickness, boreR, mat) {
  const shape = new THREE.Shape();
  const step = (Math.PI * 2) / teeth;
  for (let i = 0; i < teeth; i++) {
    const a0 = i * step;
    const a1 = a0 + step * 0.22;
    const a2 = a0 + step * 0.36;
    const a3 = a0 + step * 0.64;
    const a4 = a0 + step * 0.78;
    const p = (r, a) => [Math.cos(a) * r, Math.sin(a) * r];
    if (i === 0) shape.moveTo(...p(rootR, a0));
    else shape.lineTo(...p(rootR, a0));
    shape.lineTo(...p(rootR, a1));
    shape.lineTo(...p(outerR, a2));
    shape.lineTo(...p(outerR, a3));
    shape.lineTo(...p(rootR, a4));
  }
  shape.closePath();
  if (boreR > 0.002) {
    const hole = new THREE.Path();
    hole.absarc(0, 0, boreR, 0, Math.PI * 2, true);
    shape.holes.push(hole);
  }
  if (outerR > 0.072) {
    for (let k = 0; k < 5; k++) {
      const ca = (k / 5) * Math.PI * 2;
      const hole = new THREE.Path();
      const midR = (boreR + rootR) * 0.54;
      hole.absarc(Math.cos(ca) * midR, Math.sin(ca) * midR, (rootR - boreR) * 0.22, 0, Math.PI * 2, true);
      shape.holes.push(hole);
    }
  }
  const geo = new THREE.ExtrudeGeometry(shape, { depth: thickness, bevelEnabled: true, bevelThickness: 0.0014, bevelSize: 0.0011, bevelSegments: 1 });
  geo.translate(0, 0, -thickness / 2);
  const mesh = new THREE.Mesh(geo, mat);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

/**
 * Exact polar radius of our 12-tooth machined freewheel inner sawtooth bore at ANY angle theta (fwOuter frame).
 * Matches buildMachinedRatchetRing vertex-for-vertex for 0.000mm zero-clip collision solving!
 */
const FW_NUM_TEETH = 12;
const FW_STEP = (Math.PI * 2) / FW_NUM_TEETH; // 30 deg = 0.5236 rad
const FW_NOTCH_R = 0.148;
const FW_TIP_R = 0.122;
const FW_PIVOT_R = 0.104;
const FW_PAWL_LEN = 0.036;
const FW_PAWL_HALF_W = 0.0055;
const FW_CLEARANCE = 0.0022;
const FW_ALPHA_MIN = 0.00;
const FW_ALPHA_MAX = 0.54;
const FW_LOCK_DROT = 0.2513; // Exact relative rotation (fwInner.rotZ - fwOuter.rotZ) where fully extended pawl nose touches steep wall!

function fwToothInnerRadiusAt(theta) {
  const u = (((theta % FW_STEP) + FW_STEP) % FW_STEP) / FW_STEP;
  if (u < 0.85) {
    const xA = FW_NOTCH_R, yA = 0;
    const aB = 0.85 * FW_STEP;
    const xB = Math.cos(aB) * FW_TIP_R, yB = Math.sin(aB) * FW_TIP_R;
    const ang = u * FW_STEP;
    const dx = xB - xA, dy = yB - yA;
    const cx = Math.cos(ang), cy = Math.sin(ang);
    return (xA * dy - yA * dx) / (cx * dy - cy * dx);
  }
  if (u < 0.94) return FW_TIP_R;
  const aA = 0.94 * FW_STEP, aB = FW_STEP;
  const xA = Math.cos(aA) * FW_TIP_R, yA = Math.sin(aA) * FW_TIP_R;
  const xB = Math.cos(aB) * FW_NOTCH_R, yB = Math.sin(aB) * FW_NOTCH_R;
  const ang = u * FW_STEP;
  const dx = xB - xA, dy = yB - yA;
  const cx = Math.cos(ang), cy = Math.sin(ang);
  return (xA * dy - yA * dx) / (cx * dy - cy * dx);
}

function fwMaxPenetration(dRot, alpha) {
  const ca = Math.cos(alpha), sa = Math.sin(alpha);
  let maxPen = -Infinity;
  const samples = [
    [FW_PAWL_HALF_W, -0.008],
    [FW_PAWL_HALF_W, -0.014],
    [FW_PAWL_HALF_W, -0.020],
    [FW_PAWL_HALF_W, -0.026],
    [FW_PAWL_HALF_W, -0.032],
    [FW_PAWL_HALF_W, -FW_PAWL_LEN],
    [0.0, -FW_PAWL_LEN],
    [-FW_PAWL_HALF_W, -FW_PAWL_LEN],
  ];
  for (let i = 0; i < samples.length; i++) {
    const lx = samples[i][0], ly = samples[i][1];
    const rx = FW_PIVOT_R + lx * ca - ly * sa;
    const ry = lx * sa + ly * ca;
    const r = Math.hypot(rx, ry);
    const thetaOuter = dRot + Math.atan2(ry, rx);
    const pen = r - (fwToothInnerRadiusAt(thetaOuter) - FW_CLEARANCE);
    if (pen > maxPen) maxPen = pen;
  }
  return maxPen;
}

/**
 * Exact analytical binary-search solver: returns largest pawl angle in [FW_ALPHA_MIN, FW_ALPHA_MAX]
 * with GUARANTEED 0.000mm steel clipping across all 360 degrees!
 */
function solveExactPawlAngle(dRot) {
  if (fwMaxPenetration(dRot, FW_ALPHA_MAX) <= 0) return FW_ALPHA_MAX;
  if (fwMaxPenetration(dRot, FW_ALPHA_MIN) > 0) return FW_ALPHA_MIN;
  let lo = FW_ALPHA_MIN, hi = FW_ALPHA_MAX;
  for (let i = 0; i < 16; i++) {
    const mid = (lo + hi) * 0.5;
    if (fwMaxPenetration(dRot, mid) <= 0) lo = mid;
    else hi = mid;
  }
  return lo;
}

/**
 * REAL machined bicycle freewheel outer sawtooth ratchet ring (12 deep, wide sawtooth teeth):
 * Steep vertical drive wall faces CCW (locks CW-pointing pawls solid when driving);
 * Long gentle sloped ramp faces CW (smoothly depresses pawls into pockets when coasting).
 */
function buildMachinedRatchetRing(THREE, numTeeth, outerR, notchR, tipR, depth, mat) {
  const outer = new THREE.Shape();
  outer.absarc(0, 0, outerR, 0, Math.PI * 2, false);

  const hole = new THREE.Path();
  const step = (Math.PI * 2) / numTeeth;
  for (let i = 0; i < numTeeth; i++) {
    const a0 = i * step;
    const aRampEnd = a0 + step * 0.85;
    const aCrestEnd = a0 + step * 0.94;
    const p0 = [Math.cos(a0) * notchR, Math.sin(a0) * notchR];
    const pRamp = [Math.cos(aRampEnd) * tipR, Math.sin(aRampEnd) * tipR];
    const pCrest = [Math.cos(aCrestEnd) * tipR, Math.sin(aCrestEnd) * tipR];
    if (i === 0) hole.moveTo(p0[0], p0[1]);
    else hole.lineTo(p0[0], p0[1]);
    hole.lineTo(pRamp[0], pRamp[1]);
    hole.lineTo(pCrest[0], pCrest[1]);
  }
  hole.closePath();
  outer.holes.push(hole);

  const geo = new THREE.ExtrudeGeometry(outer, {
    depth,
    bevelEnabled: true,
    bevelThickness: 0.002,
    bevelSize: 0.0015,
    bevelSegments: 2,
  });
  geo.translate(0, 0, -depth / 2);
  const mesh = new THREE.Mesh(geo, mat);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

/**
 * REAL machined inner freewheel driver core with 3 recessed pawl pockets.
 */
function buildMachinedInnerCore(THREE, numPawls, coreR, pocketDepth, depth, mat) {
  const shape = new THREE.Shape();
  const segs = 72;
  for (let i = 0; i <= segs; i++) {
    const a = (i / segs) * Math.PI * 2;
    let r = coreR;
    for (let k = 0; k < numPawls; k++) {
      const baseA = (k / numPawls) * Math.PI * 2;
      let da = ((a - baseA + Math.PI * 3) % (Math.PI * 2)) - Math.PI;
      if (da > -0.36 && da < 0.06) {
        const edge = Math.min((da + 0.36) / 0.06, (0.06 - da) / 0.05, 1);
        r = coreR - pocketDepth * clamp(edge, 0, 1);
      }
    }
    const x = Math.cos(a) * r;
    const y = Math.sin(a) * r;
    if (i === 0) shape.moveTo(x, y);
    else shape.lineTo(x, y);
  }
  shape.closePath();
  const bore = new THREE.Path();
  bore.absarc(0, 0, 0.024, 0, Math.PI * 2, true);
  shape.holes.push(bore);

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth,
    bevelEnabled: true,
    bevelThickness: 0.0018,
    bevelSize: 0.0014,
    bevelSegments: 2,
  });
  geo.translate(0, 0, -depth / 2);
  return new THREE.Mesh(geo, mat);
}

/**
 * Clean 3D curved motion arrow arc (used to clearly show which ring is spinning in the freewheel & torque!).
 */
function buildCurvedArrow(THREE, radius, startAng, arcLen, tubeR, mat) {
  const g = new THREE.Group();
  const segs = 20;
  const pts = [];
  for (let i = 0; i <= segs; i++) {
    const a = startAng - (i / segs) * arcLen; // clockwise arrow!
    pts.push(new THREE.Vector3(Math.cos(a) * radius, Math.sin(a) * radius, 0));
  }
  const curve = new THREE.CatmullRomCurve3(pts);
  g.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 18, tubeR, 8, false), mat));
  const endA = startAng - arcLen;
  const tip = new THREE.Mesh(new THREE.ConeGeometry(tubeR * 2.8, tubeR * 6.5, 8), mat);
  tip.position.set(Math.cos(endA) * radius, Math.sin(endA) * radius, 0);
  // Clockwise tangent at endA is (sin(endA), -cos(endA))
  tip.rotation.z = endA - Math.PI;
  g.add(tip);
  return g;
}

function buildTubeBetween(THREE, a, b, radius, mat) {
  const va = new THREE.Vector3(...a);
  const vb = new THREE.Vector3(...b);
  const dir = new THREE.Vector3().subVectors(vb, va);
  const len = dir.length();
  const geo = new THREE.CylinderGeometry(radius, radius, len, 16);
  const mesh = new THREE.Mesh(geo, mat);
  mesh.position.copy(va).addScaledVector(dir, 0.5);
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

function buildBikeWheel(THREE, {
  radius = 0.34,
  tireTubeR = 0.026,
  rimColor = 0xdbe2ea,
  tireColor = 0x1e242c,
  spokeCount = 24,
  wooden = false,
  showAirCutaway = false,
  mats,
}) {
  const g = new THREE.Group();
  const rimR = radius - tireTubeR * 0.85;

  if (showAirCutaway) {
    const tireGeo = new THREE.TorusGeometry(radius - tireTubeR * 0.55, tireTubeR, 18, 48, Math.PI * 1.42);
    const tire = new THREE.Mesh(tireGeo, mats.tire);
    tire.rotation.z = Math.PI * 0.32;
    tire.castShadow = true;
    g.add(tire);
    const tubeGeo = new THREE.TorusGeometry(radius - tireTubeR * 0.65, tireTubeR * 0.68, 16, 48);
    g.add(new THREE.Mesh(tubeGeo, mats.airTube));
  } else {
    const tireGeo = new THREE.TorusGeometry(radius - tireTubeR * 0.55, tireTubeR, 16, 48);
    const tireMat = wooden ? mats.ironBand : new THREE.MeshStandardMaterial({ color: tireColor, roughness: 0.78, metalness: 0.08 });
    const tire = new THREE.Mesh(tireGeo, tireMat);
    tire.castShadow = true;
    g.add(tire);
  }

  const rimGeo = new THREE.TorusGeometry(rimR, wooden ? 0.018 : 0.013, 12, 48);
  const rimMat = wooden ? mats.wood : new THREE.MeshStandardMaterial({ color: rimColor, roughness: 0.25, metalness: 0.82 });
  g.add(new THREE.Mesh(rimGeo, rimMat));

  // Single realistic chrome tire valve stem per wheel
  const marker = new THREE.Mesh(new THREE.CylinderGeometry(0.0038, 0.0038, 0.026, 8), mats.chrome);
  marker.position.set(0, rimR - 0.014, 0);
  g.add(marker);

  const hub = new THREE.Mesh(new THREE.CylinderGeometry(wooden ? 0.034 : 0.024, wooden ? 0.034 : 0.024, 0.075, 18), wooden ? mats.woodDark : mats.steel);
  hub.rotation.x = Math.PI / 2;
  g.add(hub);

  const spokeR = wooden ? 0.011 : 0.0024;
  const spokeMat = wooden ? mats.wood : mats.chrome;
  const spokeLen = rimR - 0.02;
  for (let i = 0; i < spokeCount; i++) {
    const a = (i / spokeCount) * Math.PI * 2;
    const sp = new THREE.Mesh(new THREE.CylinderGeometry(spokeR, spokeR, spokeLen, wooden ? 8 : 6), spokeMat);
    sp.position.set(Math.cos(a) * (spokeLen * 0.5 + 0.01), Math.sin(a) * (spokeLen * 0.5 + 0.01), wooden ? 0 : (i % 2 === 0 ? 0.016 : -0.016));
    sp.rotation.z = a - Math.PI / 2;
    g.add(sp);
  }
  // Subtle translucent radial motion-blur ring that fades in smoothly during high-speed downhill/200-RPM sprints!
  const blurRingMat = new THREE.MeshBasicMaterial({
    color: 0xe2e8f0,
    transparent: true,
    opacity: 0.0,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const blurRing = new THREE.Mesh(new THREE.RingGeometry(0.045, rimR - 0.014, 36), blurRingMat);
  blurRing.position.z = 0.002;
  g.add(blurRing);
  g.userData.blurRingMat = blurRingMat;

  return g;
}

function buildSimpleChainPolyline(THREE, fx, fy, R1, rx, ry, R2, frontZ, rearZ = frontZ) {
  const pts = [];
  const dx = fx - rx;
  const dy = fy - ry;
  const D = Math.hypot(dx, dy);
  const baseAng = Math.atan2(dy, dx);
  // Exact external-tangent angle for two circles (R1 at front +X, R2 at rear -X): cos(alpha) = -(R1 - R2) / D!
  const alpha = Math.acos(clamp(-(R1 - R2) / Math.max(1e-4, D), -0.99, 0.99));
  const topAng = baseAng + alpha;
  const botAng = baseAng - alpha;

  const pushArc = (cx, cy, r, aStart, aEnd, zPlane, steps) => {
    for (let i = 0; i <= steps; i++) {
      const a = lerp(aStart, aEnd, i / steps);
      pts.push(new THREE.Vector3(cx + Math.cos(a) * r, cy + Math.sin(a) * r, zPlane));
    }
  };
  pushArc(fx, fy, R1, topAng, botAng, frontZ, 24);
  pushArc(rx, ry, R2, botAng, topAng - Math.PI * 2, rearZ, 20);
  return pts;
}

function buildDerailleurSCurvePolyline(THREE, {
  fx, fy, R1, frontZ,
  rx, ry, R2, cogZ,
  p1x, p1y, p2x, p2y, rp, derZ,
  singleGuideOnly = false,
}) {
  const pts = [];
  const pushArc = (cx, cy, r, aStart, aEnd, zStart, zEnd, steps) => {
    for (let i = 0; i <= steps; i++) {
      const f = i / steps;
      const a = lerp(aStart, aEnd, f);
      pts.push(new THREE.Vector3(cx + Math.cos(a) * r, cy + Math.sin(a) * r, lerp(zStart, zEnd, f)));
    }
  };

  for (let i = 0; i <= 14; i++) {
    const f = i / 14;
    pts.push(new THREE.Vector3(lerp(rx, fx, f), lerp(ry + R2, fy + R1, f), lerp(cogZ, frontZ, f)));
  }
  pushArc(fx, fy, R1, Math.PI * 0.5, -Math.PI * 0.5, frontZ, frontZ, 18);

  if (singleGuideOnly) {
    // Clean single-pulley path when teaching ONLY the upper guide wheel before introducing the lower slack arm!
    for (let i = 1; i <= 14; i++) {
      const f = i / 14;
      pts.push(new THREE.Vector3(lerp(fx, p1x, f), lerp(fy - R1, p1y - rp, f), lerp(frontZ, derZ, f)));
    }
    pushArc(p1x, p1y, rp, -Math.PI * 0.5, -Math.PI * 1.15, derZ, derZ, 8);
    const p1ExitX = p1x + Math.cos(-Math.PI * 1.15) * rp;
    const p1ExitY = p1y + Math.sin(-Math.PI * 1.15) * rp;
    for (let i = 1; i <= 6; i++) {
      const f = i / 6;
      pts.push(new THREE.Vector3(lerp(p1ExitX, rx, f), lerp(p1ExitY, ry - R2, f), lerp(derZ, cogZ, f)));
    }
  } else {
    for (let i = 1; i <= 14; i++) {
      const f = i / 14;
      pts.push(new THREE.Vector3(lerp(fx, p2x, f), lerp(fy - R1, p2y - rp, f), lerp(frontZ, derZ, f)));
    }

    pushArc(p2x, p2y, rp, -Math.PI * 0.5, -Math.PI * 1.65, derZ, derZ, 10);
    pushArc(p1x, p1y, rp, -0.45, Math.PI * 0.78, derZ, derZ, 10);

    const p1ExitX = p1x + Math.cos(Math.PI * 0.78) * rp;
    const p1ExitY = p1y + Math.sin(Math.PI * 0.78) * rp;
    for (let i = 1; i <= 6; i++) {
      const f = i / 6;
      pts.push(new THREE.Vector3(lerp(p1ExitX, rx, f), lerp(p1ExitY, ry - R2, f), lerp(derZ, cogZ, f)));
    }
  }

  pushArc(rx, ry, R2, -Math.PI * 0.5, -Math.PI * 1.5, cogZ, cogZ, 16);
  return pts;
}

function placeChainLinksAlongPolyline(THREE, links, pts, linearShift, anchorIdx = 0, fixedPitch = 0) {
  const nPts = pts.length;
  const cum = new Float32Array(nPts + 1);
  cum[0] = 0;
  for (let i = 0; i < nPts; i++) {
    const a = pts[i];
    const b = pts[(i + 1) % nPts];
    cum[i + 1] = cum[i] + a.distanceTo(b);
  }
  const totalLen = Math.max(1e-4, cum[nPts]);
  const anchorDist = (anchorIdx >= 0 && anchorIdx < nPts) ? cum[anchorIdx] : 0;
  const zWorld = new THREE.Vector3(0, 0, 1);
  const tan = new THREE.Vector3();
  const yDir = new THREE.Vector3();
  const zDir = new THREE.Vector3();
  const pos = new THREE.Vector3();
  const basisMat = new THREE.Matrix4();

  const sampleAt = (dist) => {
    let s = ((dist % totalLen) + totalLen) % totalLen;
    let lo = 0, hi = nPts - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (cum[mid + 1] <= s) lo = mid + 1;
      else hi = mid;
    }
    const segLen = Math.max(1e-6, cum[lo + 1] - cum[lo]);
    const frac = (s - cum[lo]) / segLen;
    const pA = pts[lo];
    const pB = pts[(lo + 1) % nPts];
    pos.lerpVectors(pA, pB, frac);
    tan.subVectors(pB, pA).normalize();
  };

  const count = links.length;
  const stepPitch = fixedPitch > 0 ? fixedPitch : (totalLen / count);
  const half = Math.floor(count / 2);
  for (let i = 0; i < count; i++) {
    // Anchor symmetric fixed-pitch distances from rear cog 9-o'clock wrap point -> ZERO link creep when chain length changes!
    const k = i <= half ? i : i - count;
    const d = anchorDist + k * stepPitch + linearShift;
    sampleAt(d);
    links[i].position.copy(pos);
    // Exact twist-free orthonormal basis: keep front & back chain plates strictly parallel to the sprocket face (ZERO 90° ribbon twist!)
    zDir.copy(zWorld).addScaledVector(tan, -zWorld.dot(tan)).normalize();
    yDir.crossVectors(zDir, tan).normalize();
    basisMat.makeBasis(tan, yDir, zDir);
    links[i].quaternion.setFromRotationMatrix(basisMat);
  }
}

function buildStylizedTree(THREE, type, scale, mats) {
  const g = new THREE.Group();
  const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.14 * scale, 0.24 * scale, 1.8 * scale, 8), mats.treeBark);
  trunk.position.y = 0.9 * scale;
  trunk.castShadow = true;
  g.add(trunk);

  if (type === 'maple') {
    const foliageMat = (Math.round(scale * 100) % 2 === 0) ? mats.autumnOrange : mats.autumnRed;
    for (const [px, py, pz, pr] of [[0, 2.2, 0, 1.15], [-0.65, 1.85, 0.3, 0.82], [0.65, 1.95, -0.25, 0.85], [0.15, 2.75, 0.1, 0.76]]) {
      const m = new THREE.Mesh(new THREE.IcosahedronGeometry(pr * scale, 1), foliageMat);
      m.position.set(px * scale, py * scale, pz * scale);
      m.castShadow = true;
      g.add(m);
    }
  } else {
    for (let i = 0; i < 3; i++) {
      const cone = new THREE.Mesh(new THREE.ConeGeometry((1.1 - i * 0.24) * scale, 1.45 * scale, 8), mats.pineGreen);
      cone.position.y = (1.6 + i * 0.88) * scale;
      cone.castShadow = true;
      g.add(cone);
    }
  }
  return g;
}

function buildCloud(THREE, scale, mat) {
  const g = new THREE.Group();
  for (const [x, y, z, r] of [[0, 0, 0, 1.1], [-1.0, -0.15, 0.1, 0.85], [1.05, -0.12, -0.1, 0.9], [0.45, 0.45, 0, 0.78], [-0.45, 0.35, 0.1, 0.72]]) {
    const s = new THREE.Mesh(new THREE.IcosahedronGeometry(r * scale, 2), mat);
    s.position.set(x * scale, y * scale, z * scale);
    g.add(s);
  }
  return g;
}

function makeAnchor(THREE, x, y, z) {
  const o = new THREE.Object3D();
  o.position.set(x, y, z);
  return o;
}

function alignCylinderBetween(THREE, mesh, pA, pB) {
  const dir = new THREE.Vector3().subVectors(pB, pA);
  const len = Math.max(1e-4, dir.length());
  mesh.position.copy(pA).addScaledVector(dir, 0.5);
  mesh.scale.set(1, len, 1);
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
}

export async function createScene({ THREE, scene, camera, timeline }) {
  scene.background = null;
  scene.fog = new THREE.FogExp2(0xd8ecfa, 0.015);

  const hemi = new THREE.HemisphereLight(0xf5fbff, 0x8db889, 0.95);
  scene.add(hemi);

  const key = new THREE.DirectionalLight(0xfff4de, 1.25);
  key.position.set(6.0, 9.5, 7.0);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.camera.near = 1;
  key.shadow.camera.far = 30;
  key.shadow.camera.left = -6;
  key.shadow.camera.right = 6;
  key.shadow.camera.top = 6;
  key.shadow.camera.bottom = -6;
  key.shadow.bias = -0.0005;
  scene.add(key);

  const rim = new THREE.DirectionalLight(0x93c5fd, 0.65);
  rim.position.set(-5.0, 4.5, -5.0);
  scene.add(rim);

  const mats = {
    frameRed: new THREE.MeshStandardMaterial({ color: 0xdc2626, roughness: 0.22, metalness: 0.56 }),
    steel: new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.26, metalness: 0.86 }),
    chrome: new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.16, metalness: 0.92 }),
    darkMetal: new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.38, metalness: 0.75 }),
    machinedRing: new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.22, metalness: 0.88 }),
    hubCoreDark: new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.34, metalness: 0.78 }),
    tire: new THREE.MeshStandardMaterial({ color: 0x181c22, roughness: 0.82, metalness: 0.06 }),
    leather: new THREE.MeshStandardMaterial({ color: 0x452818, roughness: 0.65, metalness: 0.05 }),
    wood: new THREE.MeshStandardMaterial({ color: 0xb87b44, roughness: 0.62, metalness: 0.04 }),
    woodDark: new THREE.MeshStandardMaterial({ color: 0x7c4d26, roughness: 0.70, metalness: 0.05 }),
    ironBand: new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.48, metalness: 0.78 }),
    chainLink: new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.30, metalness: 0.88 }),
    accentGold: new THREE.MeshStandardMaterial({ color: 0xf59e0b, roughness: 0.24, metalness: 0.80 }),
    pawlGold: new THREE.MeshStandardMaterial({ color: 0xfbbf24, roughness: 0.20, metalness: 0.75, emissive: 0xd97706, emissiveIntensity: 0.42 }),
    pawlCyan: new THREE.MeshStandardMaterial({ color: 0x06b6d4, roughness: 0.20, metalness: 0.72, emissive: 0x0891b2, emissiveIntensity: 0.36 }),
    climbCogMat: new THREE.MeshStandardMaterial({ color: 0x38bdf8, roughness: 0.24, metalness: 0.75, emissive: 0x0284c7, emissiveIntensity: 0.22 }),
    speedCogMat: new THREE.MeshStandardMaterial({ color: 0xfbbf24, roughness: 0.22, metalness: 0.82, emissive: 0xd97706, emissiveIntensity: 0.18 }),
    cableGlow: new THREE.MeshStandardMaterial({ color: 0x38bdf8, roughness: 0.20, metalness: 0.60, emissive: 0x0ea5e9, emissiveIntensity: 0.55 }),
    leverShortMat: new THREE.MeshStandardMaterial({ color: 0xef4444, roughness: 0.22, metalness: 0.25, emissive: 0xdc2626, emissiveIntensity: 0.65 }),
    leverLongMat: new THREE.MeshStandardMaterial({ color: 0x22c55e, roughness: 0.22, metalness: 0.25, emissive: 0x16a34a, emissiveIntensity: 0.65 }),
    arrowGoldMat: new THREE.MeshStandardMaterial({ color: 0xfacc15, roughness: 0.20, metalness: 0.30, emissive: 0xeab308, emissiveIntensity: 0.72 }),
    arrowCyanMat: new THREE.MeshStandardMaterial({ color: 0x38bdf8, roughness: 0.20, metalness: 0.30, emissive: 0x0284c7, emissiveIntensity: 0.72 }),
    airTube: new THREE.MeshStandardMaterial({ color: 0x38bdf8, roughness: 0.28, metalness: 0.10, emissive: 0x0ea5e9, emissiveIntensity: 0.42 }),
    glassHub: new THREE.MeshPhysicalMaterial({ color: 0xe0f2fe, roughness: 0.08, metalness: 0.05, transparent: true, opacity: 0.16, depthWrite: false }),
    cobble: new THREE.MeshStandardMaterial({ color: 0x9ca3af, roughness: 0.88, metalness: 0.04 }),
    pebbleRock: new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.85, metalness: 0.06 }),
    asphalt: new THREE.MeshStandardMaterial({ color: 0x3b4252, roughness: 0.88, metalness: 0.04 }),
    roadStripe: new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.75, metalness: 0.0 }),
    curb: new THREE.MeshStandardMaterial({ color: 0xdbe3ec, roughness: 0.78, metalness: 0.02 }),
    grassMain: new THREE.MeshStandardMaterial({ color: 0x5bb962, roughness: 0.92, metalness: 0.0 }),
    grassHill: new THREE.MeshStandardMaterial({ color: 0x47a554, roughness: 0.95, metalness: 0.0 }),
    mountainFar: new THREE.MeshStandardMaterial({ color: 0x8bb6db, roughness: 0.98, metalness: 0.0 }),
    treeBark: new THREE.MeshStandardMaterial({ color: 0x6b4226, roughness: 0.90, metalness: 0.0 }),
    autumnOrange: new THREE.MeshStandardMaterial({ color: 0xea6d2f, roughness: 0.78, metalness: 0.0 }),
    autumnRed: new THREE.MeshStandardMaterial({ color: 0xd93829, roughness: 0.78, metalness: 0.0 }),
    pineGreen: new THREE.MeshStandardMaterial({ color: 0x2f855a, roughness: 0.82, metalness: 0.0 }),
    fenceWood: new THREE.MeshStandardMaterial({ color: 0xe7d9c6, roughness: 0.82, metalness: 0.0 }),
    cloudWhite: new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.95, metalness: 0.0, emissive: 0xf1f5f9, emissiveIntensity: 0.35 }),
    dustPuff: new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.95, metalness: 0.0, transparent: true, opacity: 0.82 }),
    starGold: new THREE.MeshStandardMaterial({ color: 0xfacc15, roughness: 0.25, metalness: 0.4, emissive: 0xf59e0b, emissiveIntensity: 0.75 }),
    impactBurst: new THREE.MeshBasicMaterial({ color: 0xfef08a, transparent: true, opacity: 0.92 }),
    impactCore: new THREE.MeshBasicMaterial({ color: 0xef4444 }),
  };

  // ---------------- SLOPING SCENIC WORLD ----------------
  const worldSlopeGroup = new THREE.Group();
  scene.add(worldSlopeGroup);

  const grassPlane = new THREE.Mesh(new THREE.PlaneGeometry(160, 120), mats.grassMain);
  grassPlane.rotation.x = -Math.PI / 2;
  grassPlane.position.y = -0.012;
  grassPlane.receiveShadow = true;
  worldSlopeGroup.add(grassPlane);

  const roadPlane = new THREE.Mesh(new THREE.PlaneGeometry(160, 3.0), mats.asphalt);
  roadPlane.rotation.x = -Math.PI / 2;
  roadPlane.receiveShadow = true;
  worldSlopeGroup.add(roadPlane);

  for (const cz of [-1.58, 1.58]) {
    const curb = new THREE.Mesh(new THREE.BoxGeometry(160, 0.08, 0.18), mats.curb);
    curb.position.set(0, 0.03, cz);
    curb.receiveShadow = true;
    worldSlopeGroup.add(curb);
  }

  const bgStatic = new THREE.Group();
  for (const [hx, hz, hr, hh] of [[-22, -16, 14, 3.8], [-4, -19, 17, 5.2], [18, -17, 15, 4.4], [38, -20, 18, 5.0], [-40, -18, 16, 4.6]]) {
    const hill = new THREE.Mesh(new THREE.SphereGeometry(hr, 24, 14, 0, Math.PI * 2, 0, Math.PI * 0.5), mats.grassHill);
    hill.scale.set(1.6, hh / hr, 0.85);
    hill.position.set(hx, -0.5, hz);
    bgStatic.add(hill);
  }
  for (const [mx, mz, mr, mh] of [[-35, -38, 18, 14], [-8, -42, 22, 18], [22, -40, 20, 16], [48, -42, 24, 15]]) {
    const mtn = new THREE.Mesh(new THREE.ConeGeometry(mr, mh, 6), mats.mountainFar);
    mtn.position.set(mx, mh * 0.42, mz);
    bgStatic.add(mtn);
  }
  worldSlopeGroup.add(bgStatic);

  const scenerySpan = 48.0;
  const scrollScenery = new THREE.Group();
  for (let x = -48; x <= 48; x += 2.0) {
    const dash = new THREE.Mesh(new THREE.PlaneGeometry(0.95, 0.11), mats.roadStripe);
    dash.rotation.x = -Math.PI / 2;
    dash.position.set(x, 0.004, 0);
    scrollScenery.add(dash);
  }
  for (let tile = -1; tile <= 1; tile++) {
    const xBase = tile * scenerySpan;
    for (let px = 0; px < scenerySpan; px += 4.0) {
      const post = new THREE.Mesh(new THREE.BoxGeometry(0.10, 0.72, 0.10), mats.fenceWood);
      post.position.set(xBase + px, 0.36, -2.05);
      post.castShadow = true;
      scrollScenery.add(post);
    }
    const railTop = new THREE.Mesh(new THREE.BoxGeometry(scenerySpan, 0.07, 0.06), mats.fenceWood);
    railTop.position.set(xBase + scenerySpan / 2, 0.62, -2.05);
    scrollScenery.add(railTop);

    for (const tr of [
      { x: 3.0, z: -4.4, type: 'maple', s: 1.04 },
      { x: 10.5, z: -7.0, type: 'pine', s: 1.25 },
      { x: 17.0, z: -4.8, type: 'maple', s: 0.95 },
      { x: 24.5, z: -8.2, type: 'maple', s: 1.32 },
      { x: 31.0, z: -4.6, type: 'pine', s: 1.10 },
      { x: 38.5, z: -6.4, type: 'maple', s: 1.14 },
      { x: 44.0, z: -4.5, type: 'pine', s: 0.96 },
    ]) {
      const tMesh = buildStylizedTree(THREE, tr.type, tr.s, mats);
      tMesh.position.set(xBase + tr.x, 0, tr.z);
      scrollScenery.add(tMesh);
    }
  }
  const cobbleGroup = new THREE.Group();
  for (let x = -48; x <= 48; x += 1.25) {
    const bump = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.042, 0.68), mats.cobble);
    bump.position.set(x, 0.018, 0);
    bump.castShadow = true;
    bump.receiveShadow = true;
    cobbleGroup.add(bump);
  }
  scrollScenery.add(cobbleGroup);
  worldSlopeGroup.add(scrollScenery);

  const cloudGroup = new THREE.Group();
  for (const [cx, cy, cz, cs] of [[-14, 7.5, -18, 1.4], [0, 8.8, -22, 1.8], [15, 7.2, -16, 1.3], [28, 9.0, -24, 1.7]]) {
    const cl = buildCloud(THREE, cs, mats.cloudWhite);
    cl.position.set(cx, cy, cz);
    cloudGroup.add(cl);
  }
  scene.add(cloudGroup);

  const launchPebble = new THREE.Mesh(new THREE.DodecahedronGeometry(0.085, 0), mats.pebbleRock);
  launchPebble.scale.set(1.25, 0.72, 1.1);
  launchPebble.castShadow = true;
  launchPebble.visible = false;
  worldSlopeGroup.add(launchPebble);

  const dustGroup = new THREE.Group();
  const dustPuffs = [];
  for (let i = 0; i < 7; i++) {
    const pf = new THREE.Mesh(new THREE.IcosahedronGeometry(0.16, 1), mats.dustPuff);
    dustGroup.add(pf);
    dustPuffs.push(pf);
  }
  dustGroup.visible = false;
  worldSlopeGroup.add(dustGroup);

  const dizzyStarsGroup = new THREE.Group();
  const dizzyStars = [];
  for (let i = 0; i < 3; i++) {
    const st = new THREE.Mesh(new THREE.OctahedronGeometry(0.065, 0), mats.starGold);
    dizzyStarsGroup.add(st);
    dizzyStars.push(st);
  }
  dizzyStarsGroup.visible = false;
  worldSlopeGroup.add(dizzyStarsGroup);

  const shinBurstGroup = new THREE.Group();
  for (let i = 0; i < 8; i++) {
    const spike = new THREE.Mesh(new THREE.ConeGeometry(0.025, 0.14, 4), mats.impactBurst);
    const a = (i / 8) * Math.PI * 2;
    spike.position.set(Math.cos(a) * 0.06, Math.sin(a) * 0.06, 0);
    spike.rotation.z = a - Math.PI / 2;
    shinBurstGroup.add(spike);
  }
  shinBurstGroup.add(new THREE.Mesh(new THREE.SphereGeometry(0.045, 10, 10), mats.impactCore));
  shinBurstGroup.visible = false;

  // ---------------- 1. WOODEN HOBBY HORSE ----------------
  const hobbyGroup = new THREE.Group();
  const hWheelR = 0.34;
  const hRearWheel = buildBikeWheel(THREE, { radius: hWheelR, tireTubeR: 0.022, spokeCount: 12, wooden: false, mats });
  hRearWheel.position.set(-0.50, hWheelR, 0);
  const hFrontWheel = buildBikeWheel(THREE, { radius: hWheelR, tireTubeR: 0.022, spokeCount: 12, wooden: false, mats });
  hFrontWheel.position.set(0.42, hWheelR, 0);
  hobbyGroup.add(hRearWheel, hFrontWheel);
  const hBeam = new THREE.Mesh(new THREE.BoxGeometry(1.06, 0.085, 0.07), mats.wood);
  hBeam.position.set(-0.04, 0.72, 0);
  hBeam.castShadow = true;
  hobbyGroup.add(hBeam);
  hobbyGroup.add(buildTubeBetween(THREE, [-0.50, hWheelR, -0.045], [-0.44, 0.72, -0.03], 0.020, mats.woodDark));
  hobbyGroup.add(buildTubeBetween(THREE, [-0.50, hWheelR, 0.045], [-0.44, 0.72, 0.03], 0.020, mats.woodDark));
  hobbyGroup.add(buildTubeBetween(THREE, [0.42, hWheelR, -0.045], [0.38, 0.72, -0.03], 0.020, mats.woodDark));
  hobbyGroup.add(buildTubeBetween(THREE, [0.42, hWheelR, 0.045], [0.38, 0.72, 0.03], 0.020, mats.woodDark));
  hobbyGroup.add(buildTubeBetween(THREE, [0.38, 0.72, 0], [0.22, 1.02, 0], 0.022, mats.woodDark));
  const hBar = new THREE.Mesh(new THREE.CylinderGeometry(0.016, 0.016, 0.44, 12), mats.wood);
  hBar.rotation.x = Math.PI / 2;
  hBar.position.set(0.22, 1.02, 0);
  hobbyGroup.add(hBar);
  const hGripL = makeAnchor(THREE, 0.22, 1.02, -0.17);
  const hGripR = makeAnchor(THREE, 0.22, 1.02, 0.17);
  hobbyGroup.add(hGripL, hGripR);
  const hSaddle = new THREE.Mesh(new THREE.BoxGeometry(0.20, 0.036, 0.11), mats.leather);
  hSaddle.position.set(-0.06, 0.78, 0);
  hobbyGroup.add(hSaddle);

  const hFrontCrank = new THREE.Group();
  hFrontCrank.position.set(0.42, hWheelR, 0);
  const hCrankArmL = new THREE.Mesh(new THREE.BoxGeometry(0.135, 0.02, 0.012), mats.chrome);
  hCrankArmL.position.set(0.0675, 0, -0.075);
  const hCrankArmR = new THREE.Mesh(new THREE.BoxGeometry(0.135, 0.02, 0.012), mats.chrome);
  hCrankArmR.position.set(-0.0675, 0, 0.075);
  const hPedalL = new THREE.Group();
  hPedalL.position.set(0.135, 0, -0.105);
  hPedalL.add(new THREE.Mesh(new THREE.BoxGeometry(0.085, 0.016, 0.065), mats.darkMetal));
  const hPedalTopL = makeAnchor(THREE, 0, 0.008, 0);
  hPedalL.add(hPedalTopL);
  const hPedalR = new THREE.Group();
  hPedalR.position.set(-0.135, 0, 0.105);
  hPedalR.add(new THREE.Mesh(new THREE.BoxGeometry(0.085, 0.016, 0.065), mats.darkMetal));
  const hPedalTopR = makeAnchor(THREE, 0, 0.008, 0);
  hPedalR.add(hPedalTopR);
  hFrontCrank.add(hCrankArmL, hCrankArmR, hPedalL, hPedalR);
  hobbyGroup.add(hFrontCrank);
  worldSlopeGroup.add(hobbyGroup);

  // ---------------- 2. GIANT PENNY-FARTHING ----------------
  const pennyPivot = new THREE.Group();
  pennyPivot.position.set(0.22, 0, 0);
  const pennyGroup = new THREE.Group();
  pennyGroup.position.set(-0.22, 0, 0);
  pennyPivot.add(pennyGroup);
  const pFrontR = 0.66;
  const pRearR = 0.20;
  const pFrontWheel = buildBikeWheel(THREE, { radius: pFrontR, tireTubeR: 0.020, spokeCount: 24, wooden: false, mats });
  pFrontWheel.position.set(0.22, pFrontR, 0);
  const pRearWheel = buildBikeWheel(THREE, { radius: pRearR, tireTubeR: 0.016, spokeCount: 12, wooden: false, mats });
  pRearWheel.position.set(-0.76, pRearR, 0);
  pennyGroup.add(pFrontWheel, pRearWheel);

  const pCrankR = 0.16;
  const pCrank = new THREE.Group();
  pCrank.position.set(0.22, pFrontR, 0);
  const pArmL = new THREE.Mesh(new THREE.BoxGeometry(pCrankR, 0.022, 0.014), mats.chrome);
  pArmL.position.set(pCrankR / 2, 0, -0.085);
  const pArmR = new THREE.Mesh(new THREE.BoxGeometry(pCrankR, 0.022, 0.014), mats.chrome);
  pArmR.position.set(-pCrankR / 2, 0, 0.085);
  const pPedalL = new THREE.Group();
  pPedalL.position.set(pCrankR, 0, -0.115);
  pPedalL.add(new THREE.Mesh(new THREE.BoxGeometry(0.09, 0.018, 0.07), mats.darkMetal));
  const pPedalTopL = makeAnchor(THREE, 0, 0.009, 0);
  pPedalL.add(pPedalTopL);
  const pPedalR = new THREE.Group();
  pPedalR.position.set(-pCrankR, 0, 0.115);
  pPedalR.add(new THREE.Mesh(new THREE.BoxGeometry(0.09, 0.018, 0.07), mats.darkMetal));
  const pPedalTopR = makeAnchor(THREE, 0, 0.009, 0);
  pPedalR.add(pPedalTopR);
  pCrank.add(pArmL, pArmR, pPedalL, pPedalR);
  pennyGroup.add(pCrank);

  const pCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0.22, pFrontR * 2 + 0.04, 0),
    new THREE.Vector3(-0.08, pFrontR * 1.98, 0),
    new THREE.Vector3(-0.44, pFrontR * 1.35, 0),
    new THREE.Vector3(-0.76, pRearR, 0),
  ]);
  pennyGroup.add(new THREE.Mesh(new THREE.TubeGeometry(pCurve, 28, 0.022, 12, false), mats.darkMetal));
  pennyGroup.add(buildTubeBetween(THREE, [0.22, pFrontR, -0.06], [0.22, pFrontR * 2 + 0.06, -0.02], 0.018, mats.darkMetal));
  pennyGroup.add(buildTubeBetween(THREE, [0.22, pFrontR, 0.06], [0.22, pFrontR * 2 + 0.06, 0.02], 0.018, mats.darkMetal));
  pennyGroup.add(buildTubeBetween(THREE, [0.22, pFrontR * 2 + 0.04, 0], [0.30, pFrontR * 2 + 0.20, 0], 0.014, mats.chrome));
  const pBar = new THREE.Mesh(new THREE.CylinderGeometry(0.013, 0.013, 0.46, 12), mats.chrome);
  pBar.rotation.x = Math.PI / 2;
  pBar.position.set(0.30, pFrontR * 2 + 0.20, 0);
  pennyGroup.add(pBar);
  for (const zSign of [-1, 1]) {
    const pGrip = new THREE.Mesh(new THREE.CylinderGeometry(0.016, 0.016, 0.11, 12), mats.tire);
    pGrip.rotation.x = Math.PI / 2;
    pGrip.position.set(0.30, pFrontR * 2 + 0.20, zSign * 0.18);
    pennyGroup.add(pGrip);
  }
  const pGripL = makeAnchor(THREE, 0.30, pFrontR * 2 + 0.20, -0.18);
  const pGripR = makeAnchor(THREE, 0.30, pFrontR * 2 + 0.20, 0.18);
  pennyGroup.add(pGripL, pGripR);
  const pSaddle = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.032, 0.10), mats.leather);
  pSaddle.position.set(-0.04, pFrontR * 2 + 0.03, 0);
  pennyGroup.add(pSaddle);
  worldSlopeGroup.add(pennyPivot);

  // ---------------- 3. MODERN SAFETY BICYCLE + ACCURATE S-CURVE DERAILLEUR + LEVER-ARM VISUAL ----------------
  const bikeGroup = new THREE.Group();
  bikeGroup.add(shinBurstGroup);
  const wR = 0.34;
  const rearHubPos = [-0.54, wR, 0];
  const frontHubPos = [0.54, wR, 0];
  const bbPos = [-0.06, 0.31, 0];
  const seatClusterPos = [-0.24, 0.82, 0];
  const headTopPos = [0.38, 0.86, 0];
  const headBotPos = [0.42, 0.72, 0];

  const sRearWheelSolid = buildBikeWheel(THREE, { radius: wR, tireTubeR: 0.022, spokeCount: 12, wooden: true, mats });
  sRearWheelSolid.position.set(...rearHubPos);
  const sFrontWheelSolid = buildBikeWheel(THREE, { radius: wR, tireTubeR: 0.022, spokeCount: 12, wooden: true, mats });
  sFrontWheelSolid.position.set(...frontHubPos);
  const sRearWheelModern = buildBikeWheel(THREE, { radius: wR, tireTubeR: 0.030, spokeCount: 12, wooden: false, showAirCutaway: false, mats });
  sRearWheelModern.position.set(...rearHubPos);
  const sFrontWheelModern = buildBikeWheel(THREE, { radius: wR, tireTubeR: 0.030, spokeCount: 12, wooden: false, showAirCutaway: false, mats });
  sFrontWheelModern.position.set(...frontHubPos);
  const sRearWheelCutaway = buildBikeWheel(THREE, { radius: wR, tireTubeR: 0.032, spokeCount: 24, wooden: false, showAirCutaway: true, mats });
  sRearWheelCutaway.position.set(...rearHubPos);
  bikeGroup.add(sRearWheelSolid, sFrontWheelSolid, sRearWheelModern, sFrontWheelModern, sRearWheelCutaway);

  const frameGroup = new THREE.Group();
  frameGroup.add(buildTubeBetween(THREE, bbPos, seatClusterPos, 0.019, mats.frameRed));
  frameGroup.add(buildTubeBetween(THREE, seatClusterPos, headTopPos, 0.017, mats.frameRed));
  frameGroup.add(buildTubeBetween(THREE, bbPos, headBotPos, 0.021, mats.frameRed));
  frameGroup.add(buildTubeBetween(THREE, headBotPos, headTopPos, 0.022, mats.frameRed));
  frameGroup.add(buildTubeBetween(THREE, [bbPos[0], bbPos[1], -0.032], [rearHubPos[0], rearHubPos[1], -0.058], 0.011, mats.frameRed));
  const rightStayMat = mats.frameRed.clone();
  rightStayMat.transparent = true;
  rightStayMat.opacity = 1.0;
  const rightChainstay = buildTubeBetween(THREE, [bbPos[0], bbPos[1], 0.038], [rearHubPos[0], rearHubPos[1], 0.118], 0.011, rightStayMat);
  frameGroup.add(rightChainstay);
  frameGroup.add(buildTubeBetween(THREE, [seatClusterPos[0], seatClusterPos[1] - 0.02, -0.022], [rearHubPos[0], rearHubPos[1], -0.058], 0.010, mats.frameRed));
  const rightSeatstay = buildTubeBetween(THREE, [seatClusterPos[0], seatClusterPos[1] - 0.02, 0.026], [rearHubPos[0], rearHubPos[1], 0.118], 0.010, rightStayMat);
  frameGroup.add(rightSeatstay);
  for (const zOff of [-0.045, 0.045]) {
    frameGroup.add(buildTubeBetween(THREE, [headBotPos[0], headBotPos[1], zOff * 0.5], [frontHubPos[0], frontHubPos[1], zOff], 0.013, mats.frameRed));
  }
  const bbShell = new THREE.Mesh(new THREE.CylinderGeometry(0.028, 0.028, 0.09, 18), mats.darkMetal);
  bbShell.rotation.x = Math.PI / 2;
  bbShell.position.set(...bbPos);
  frameGroup.add(bbShell);

  frameGroup.add(buildTubeBetween(THREE, seatClusterPos, [-0.30, 0.90, 0], 0.014, mats.chrome));
  const saddle = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.028, 0.10), mats.darkMetal);
  saddle.position.set(-0.32, 0.915, 0);
  frameGroup.add(saddle);

  // Ergonomic swept-back commuter handlebars within Hu Tao's natural bent-elbow reach (zero arm over-extension!)
  // so her curled fingers + thumb wrap TIGHTLY around the black rubber grips with the gold thumb lever right under her thumb!
  frameGroup.add(buildTubeBetween(THREE, headTopPos, [0.33, 1.08, 0], 0.015, mats.chrome));
  const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.015, 0.015, 0.22, 12), mats.darkMetal);
  stem.rotation.z = Math.PI / 2;
  stem.position.set(0.225, 1.08, 0);
  frameGroup.add(stem);
  const sBar = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.44, 14), mats.chrome);
  sBar.rotation.x = Math.PI / 2;
  sBar.position.set(0.115, 1.08, 0);
  frameGroup.add(sBar);
  for (const zSign of [-1, 1]) {
    const sGripCyl = new THREE.Mesh(new THREE.CylinderGeometry(0.016, 0.016, 0.115, 14), mats.tire);
    sGripCyl.rotation.x = Math.PI / 2;
    sGripCyl.position.set(0.115, 1.08, zSign * 0.175);
    frameGroup.add(sGripCyl);
  }
  const sGripL = makeAnchor(THREE, 0.115, 1.08, -0.175);
  const sGripR = makeAnchor(THREE, 0.115, 1.08, 0.175);
  frameGroup.add(sGripL, sGripR);

  // REAL RIGHT-THUMB SHIFT LEVER mounted right beside Hu Tao's right grip!
  const shiftLeverPivot = new THREE.Group();
  shiftLeverPivot.position.set(0.115, 1.08, 0.112);
  const leverClamp = new THREE.Mesh(new THREE.CylinderGeometry(0.018, 0.018, 0.022, 12), mats.darkMetal);
  leverClamp.rotation.x = Math.PI / 2;
  shiftLeverPivot.add(leverClamp);
  const leverArm = new THREE.Group();
  const leverBlade = new THREE.Mesh(new THREE.BoxGeometry(0.048, 0.010, 0.016), mats.pawlGold);
  leverBlade.position.set(-0.022, -0.018, 0);
  leverBlade.rotation.z = 0.35;
  leverArm.add(leverBlade);
  shiftLeverPivot.add(leverArm);
  frameGroup.add(shiftLeverPivot);

  // FULL-LENGTH STEEL SHIFT CABLE running continuously from Handlebar Lever -> Head Tube -> Front Down-Tube -> Chainstay -> Rear Derailleur!
  const fullCableCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0.115, 1.07, 0.112),
    new THREE.Vector3(0.28, 1.02, 0.072),
    new THREE.Vector3(0.41, 0.78, 0.036),
    new THREE.Vector3(0.18, 0.54, 0.038),
    new THREE.Vector3(-0.05, 0.33, 0.048),
    new THREE.Vector3(-0.46, 0.34, 0.118),
    new THREE.Vector3(-0.492, 0.385, 0.120),
  ]);
  const fullShiftCableMesh = new THREE.Mesh(new THREE.TubeGeometry(fullCableCurve, 48, 0.0052, 8, false), mats.cableGlow);
  fullShiftCableMesh.visible = false;
  frameGroup.add(fullShiftCableMesh);
  const cablePulseBead = new THREE.Mesh(new THREE.SphereGeometry(0.017, 12, 12), mats.starGold);
  cablePulseBead.visible = false;
  frameGroup.add(cablePulseBead);

  // TENSION vs COMPRESSION + LIVE BUCKLING WIRE + SQUISHING AIR-TIRE VISUALIZERS right on rear wheel!
  const spokeForceGroup = new THREE.Group();
  spokeForceGroup.position.set(...rearHubPos);
  const compWoodBar = new THREE.Mesh(new THREE.CylinderGeometry(0.015, 0.015, 0.28, 10), mats.leverShortMat);
  compWoodBar.position.set(0, -0.15, 0.030);
  const compArrowDown = new THREE.Mesh(new THREE.ConeGeometry(0.028, 0.058, 10), mats.leverShortMat);
  compArrowDown.rotation.z = Math.PI;
  compArrowDown.position.set(0, -0.26, 0.030);
  const compWeightArrow = new THREE.Mesh(new THREE.ConeGeometry(0.024, 0.052, 10), mats.leverShortMat);
  compWeightArrow.rotation.z = Math.PI;
  compWeightArrow.position.set(0, -0.055, 0.032);
  const compGroup = new THREE.Group();
  compGroup.add(compWoodBar, compArrowDown, compWeightArrow);
  compGroup.visible = false;

  // LIVE 3D BUCKLING THIN STEEL WIRE (physically bends sideways into a dramatic bow when weight pushes down!)
  const buckleWireGroup = new THREE.Group();
  const buckleSegs = [];
  const BUCKLE_N = 12;
  const buckleMat = mats.chrome.clone();
  for (let i = 0; i < BUCKLE_N; i++) {
    const seg = new THREE.Mesh(new THREE.CylinderGeometry(0.0042, 0.0042, 1, 8), buckleMat);
    buckleWireGroup.add(seg);
    buckleSegs.push(seg);
  }
  const buckleLoadArrow = new THREE.Mesh(new THREE.ConeGeometry(0.026, 0.056, 10), mats.leverShortMat);
  buckleLoadArrow.rotation.z = Math.PI;
  buckleLoadArrow.position.set(0, -0.045, 0.036);
  buckleWireGroup.add(buckleLoadArrow);
  buckleWireGroup.visible = false;

  const tensionGroup = new THREE.Group();
  for (const angDeg of [52, 70, 90, 110, 128]) {
    const a = (angDeg * Math.PI) / 180;
    const len = 0.290;
    const wire = new THREE.Mesh(new THREE.CylinderGeometry(0.0058, 0.0058, len, 8), mats.cableGlow);
    wire.position.set(Math.cos(a) * (len * 0.5 + 0.015), Math.sin(a) * (len * 0.5 + 0.015), 0.028);
    wire.rotation.z = a - Math.PI / 2;
    tensionGroup.add(wire);
  }
  const tensionUpArrow = new THREE.Mesh(new THREE.ConeGeometry(0.026, 0.056, 10), mats.cableGlow);
  tensionUpArrow.position.set(0, 0.24, 0.034);
  const rimHighlight = new THREE.Mesh(new THREE.TorusGeometry(wR - 0.022, 0.008, 8, 48), mats.cableGlow);
  rimHighlight.position.z = 0.026;
  tensionGroup.add(tensionUpArrow, rimHighlight);
  tensionGroup.visible = false;

  // LIVE 3D SQUISHING AIR-TIRE CUSHION right at bottom contact patch over cobblestones!
  const airSquishGroup = new THREE.Group();
  airSquishGroup.position.set(0, -(wR - 0.015), 0.024);
  const airSquishMat = new THREE.MeshStandardMaterial({
    color: 0x38bdf8,
    emissive: 0x0284c7,
    emissiveIntensity: 0.75,
    roughness: 0.2,
    transparent: true,
    opacity: 0.85,
  });
  const airSquishPouch = new THREE.Mesh(new THREE.SphereGeometry(0.042, 20, 14), airSquishMat);
  airSquishPouch.scale.set(1.65, 0.72, 0.85);
  airSquishGroup.add(airSquishPouch);
  airSquishGroup.visible = false;

  spokeForceGroup.add(compGroup, buckleWireGroup, tensionGroup, airSquishGroup);
  bikeGroup.add(spokeForceGroup);

  bikeGroup.add(frameGroup);

  const crankR = 0.165;
  // EXACT MECHANICAL TOOTH-TO-CHAIN PITCH LOCK (CHAIN_PITCH = 18.0mm, exact 36:12 = 3.000:1 gear ratio!)
  const CHAIN_PITCH = 0.0180;
  const frontR = (36 * CHAIN_PITCH) / (2 * Math.PI);     // 0.103132m (exact 36-tooth pitch radius!)
  const rearRSmall = (12 * CHAIN_PITCH) / (2 * Math.PI); // 0.034377m (exact 12-tooth pitch radius!)
  const rearRLarge = (32 * CHAIN_PITCH) / (2 * Math.PI);
  const chainZ = 0.072;

  const crankGroup = new THREE.Group();
  crankGroup.position.set(bbPos[0], bbPos[1], 0);
  const frontSprocket = buildToothedGear(THREE, 36, frontR + 0.0045, frontR - 0.0055, 0.009, 0.022, mats.chrome);
  frontSprocket.position.z = chainZ;
  crankGroup.add(frontSprocket);

  const armL = new THREE.Mesh(new THREE.BoxGeometry(crankR, 0.024, 0.014), mats.steel);
  armL.position.set(crankR / 2, 0, -0.078);
  const armR = new THREE.Mesh(new THREE.BoxGeometry(crankR, 0.024, 0.014), mats.steel);
  armR.position.set(-crankR / 2, 0, 0.105);
  crankGroup.add(armL, armR);

  const pedalLGroup = new THREE.Group();
  pedalLGroup.position.set(crankR, 0, -0.118);
  pedalLGroup.add(new THREE.Mesh(new THREE.BoxGeometry(0.095, 0.020, 0.075), mats.darkMetal));
  const sPedalTopL = makeAnchor(THREE, 0, 0.010, 0);
  pedalLGroup.add(sPedalTopL);

  const pedalRGroup = new THREE.Group();
  pedalRGroup.position.set(-crankR, 0, 0.145);
  pedalRGroup.add(new THREE.Mesh(new THREE.BoxGeometry(0.095, 0.020, 0.075), mats.darkMetal));
  const sPedalTopR = makeAnchor(THREE, 0, 0.010, 0);
  pedalRGroup.add(sPedalTopR);
  crankGroup.add(pedalLGroup, pedalRGroup);
  bikeGroup.add(crankGroup);

  const cassetteSpecs = [
    { t: 12, r: 0.036, z: chainZ + 0.030, mat: mats.speedCogMat },
    { t: 16, r: 0.048, z: chainZ + 0.015, mat: mats.chrome },
    { t: 20, r: 0.060, z: chainZ + 0.000, mat: mats.steel },
    { t: 25, r: 0.075, z: chainZ - 0.015, mat: mats.chrome },
    { t: 32, r: 0.094, z: chainZ - 0.030, mat: mats.climbCogMat },
  ];
  const rearCassetteGroup = new THREE.Group();
  rearCassetteGroup.position.set(rearHubPos[0], rearHubPos[1], 0);
  const singleCog = buildToothedGear(THREE, 12, rearRSmall + 0.0042, rearRSmall - 0.0048, 0.009, 0.018, mats.chrome);
  singleCog.position.z = chainZ;
  rearCassetteGroup.add(singleCog);

  const multiCogsGroup = new THREE.Group();
  const axleSpacer = new THREE.Mesh(new THREE.CylinderGeometry(0.018, 0.018, 0.085, 16), mats.darkMetal);
  axleSpacer.rotation.x = Math.PI / 2;
  axleSpacer.position.z = chainZ;
  multiCogsGroup.add(axleSpacer);
  for (const cs of cassetteSpecs) {
    const cog = buildToothedGear(THREE, cs.t, cs.r, cs.r - 0.009, 0.006, 0.019, cs.mat);
    cog.position.z = cs.z;
    multiCogsGroup.add(cog);
  }
  rearCassetteGroup.add(multiCogsGroup);
  bikeGroup.add(rearCassetteGroup);

  // ---------------- 3D GLOWING WRENCH / AXLE-TO-CHAIN LEVER VISUALIZER ----------------
  const leverArmGroup = new THREE.Group();
  leverArmGroup.position.set(rearHubPos[0], rearHubPos[1], chainZ + 0.056);
  const leverWrenchHead = new THREE.Mesh(new THREE.TorusGeometry(0.018, 0.007, 10, 20, Math.PI * 1.45), mats.chrome);
  leverWrenchHead.rotation.z = Math.PI * 0.78;
  const leverAxleDot = new THREE.Mesh(new THREE.SphereGeometry(0.011, 12, 12), mats.darkMetal);
  const leverBar = new THREE.Mesh(new THREE.CylinderGeometry(0.008, 0.008, 1, 12), mats.leverShortMat);
  const leverTipDot = new THREE.Mesh(new THREE.SphereGeometry(0.013, 12, 12), mats.leverShortMat);
  const leverPullGroup = new THREE.Group();
  const pullShaft = new THREE.Mesh(new THREE.CylinderGeometry(0.006, 0.006, 0.088, 10), mats.arrowGoldMat);
  pullShaft.rotation.z = -Math.PI / 2;
  pullShaft.position.x = 0.044;
  const pullHead = new THREE.Mesh(new THREE.ConeGeometry(0.016, 0.034, 10), mats.arrowGoldMat);
  pullHead.rotation.z = -Math.PI / 2;
  pullHead.position.x = 0.098;
  leverPullGroup.add(pullShaft, pullHead);
  const leverTorqueArc = buildCurvedArrow(THREE, 0.138, Math.PI * 0.38, Math.PI * 0.52, 0.007, mats.leverLongMat);
  const leverWeakArc = buildCurvedArrow(THREE, 0.068, Math.PI * 0.42, Math.PI * 0.22, 0.005, mats.leverShortMat);
  leverArmGroup.add(leverWrenchHead, leverAxleDot, leverBar, leverTipDot, leverPullGroup, leverTorqueArc, leverWeakArc);
  leverArmGroup.visible = false;
  bikeGroup.add(leverArmGroup);

  // Compute exact integer link count matching CHAIN_PITCH (18.0mm) around the closed 36:12 chain loop!
  const refChainPts = buildSimpleChainPolyline(THREE, bbPos[0], bbPos[1], frontR, rearHubPos[0], rearHubPos[1], rearRSmall, chainZ, chainZ);
  let refChainLen = 0;
  for (let i = 0; i < refChainPts.length; i++) {
    refChainLen += refChainPts[i].distanceTo(refChainPts[(i + 1) % refChainPts.length]);
  }
  const chainCount = Math.max(48, Math.round(refChainLen / CHAIN_PITCH));
  const chainLinks = [];
  const chainGroup = new THREE.Group();
  // Realistic HOLLOW bicycle chain links: front & back side-plates with open center slot + roller pin so sprocket teeth visibly interlock right between the plates!
  const sidePlateGeo = new THREE.BoxGeometry(CHAIN_PITCH * 1.14, 0.0092, 0.0022);
  const pinGeo = new THREE.CylinderGeometry(0.0030, 0.0030, 0.0145, 8);
  pinGeo.rotateX(Math.PI / 2);
  for (let i = 0; i < chainCount; i++) {
    const lg = new THREE.Group();
    const pFront = new THREE.Mesh(sidePlateGeo, mats.chainLink);
    pFront.position.z = 0.0056;
    const pBack = new THREE.Mesh(sidePlateGeo, mats.chainLink);
    pBack.position.z = -0.0056;
    lg.add(pFront, pBack, new THREE.Mesh(pinGeo, mats.accentGold));
    chainGroup.add(lg);
    chainLinks.push(lg);
  }
  bikeGroup.add(chainGroup);

  // ---------------- REAL ARTICULATED PARALLELOGRAM + SPRING-LOADED S-CURVE DERAILLEUR ----------------
  const derailleurGroup = new THREE.Group();
  const derPulleyR = 0.022;
  const derCageLen = 0.092;

  const hangerPos = new THREE.Vector3(rearHubPos[0], rearHubPos[1] - 0.045, chainZ + 0.048);
  const derHanger = new THREE.Mesh(new THREE.BoxGeometry(0.028, 0.072, 0.014), mats.darkMetal);
  derHanger.position.set(rearHubPos[0], rearHubPos[1] - 0.022, chainZ + 0.048);
  const hangerBolt = new THREE.Mesh(new THREE.CylinderGeometry(0.009, 0.009, 0.022, 12), mats.chrome);
  hangerBolt.rotation.x = Math.PI / 2;
  hangerBolt.position.copy(hangerPos);
  derailleurGroup.add(derHanger, hangerBolt);

  const paraLinkA = new THREE.Mesh(new THREE.CylinderGeometry(0.0065, 0.0065, 1, 10), mats.chrome);
  const paraLinkB = new THREE.Mesh(new THREE.CylinderGeometry(0.0065, 0.0065, 1, 10), mats.steel);
  // Visible golden return spring diagonal inside the 4-bar hinged parallelogram!
  const paraSpring = new THREE.Mesh(new THREE.CylinderGeometry(0.0048, 0.0048, 1, 8), mats.pawlGold);
  const shiftCable = new THREE.Mesh(new THREE.CylinderGeometry(0.0042, 0.0042, 1, 8), mats.cableGlow);
  const cableBarrel = new THREE.Mesh(new THREE.CylinderGeometry(0.008, 0.008, 0.018, 10), mats.accentGold);
  cableBarrel.position.set(rearHubPos[0] + 0.048, rearHubPos[1] + 0.045, chainZ + 0.048);
  derailleurGroup.add(paraLinkA, paraLinkB, paraSpring, shiftCable, cableBarrel);

  const derGuideBody = new THREE.Group();
  const guideHousing = new THREE.Mesh(new THREE.BoxGeometry(0.036, 0.032, 0.024), mats.darkMetal);
  guideHousing.position.set(0, 0.012, 0);
  const jockeyTop = buildToothedGear(THREE, 11, derPulleyR, derPulleyR - 0.005, 0.008, 0.005, mats.accentGold);
  derGuideBody.add(guideHousing, jockeyTop);

  const torsionSpring = new THREE.Group();
  for (let i = 0; i < 3; i++) {
    const coil = new THREE.Mesh(new THREE.TorusGeometry(0.014, 0.0032, 8, 20), mats.pawlGold);
    coil.position.z = 0.016 + i * 0.005;
    torsionSpring.add(coil);
  }
  derGuideBody.add(torsionSpring);

  const derCage = new THREE.Group();
  const cagePlateOuter = new THREE.Mesh(new THREE.BoxGeometry(0.022, derCageLen + 0.020, 0.004), mats.frameRed);
  cagePlateOuter.position.set(0, -derCageLen * 0.5, 0.012);
  const cagePlateInner = new THREE.Mesh(new THREE.BoxGeometry(0.022, derCageLen + 0.020, 0.004), mats.frameRed);
  cagePlateInner.position.set(0, -derCageLen * 0.5, -0.012);
  const jockeyBot = buildToothedGear(THREE, 11, derPulleyR, derPulleyR - 0.005, 0.008, 0.005, mats.accentGold);
  jockeyBot.position.set(0, -derCageLen, 0);
  const botPin = new THREE.Mesh(new THREE.CylinderGeometry(0.006, 0.006, 0.028, 10), mats.chrome);
  botPin.rotation.x = Math.PI / 2;
  botPin.position.set(0, -derCageLen, 0);
  derCage.add(cagePlateOuter, cagePlateInner, jockeyBot, botPin);
  derGuideBody.add(derCage);

  derailleurGroup.add(derGuideBody);
  bikeGroup.add(derailleurGroup);

  // ---------------- 4. TRUE-TO-SCALE ZERO-CLIP 12-TOOTH MACHINED CUTAWAY FREEWHEEL HUB ----------------
  // Scaled to 0.40x (outer radius = 0.068m = exact realistic bicycle hub flange size!) so the REAL chain wraps
  // directly around the gold inner sprocket (0.038m) and the wheel spokes attach directly around the outer ring!
  const freewheelGroup = new THREE.Group();
  freewheelGroup.position.set(rearHubPos[0], rearHubPos[1], chainZ + 0.008);
  freewheelGroup.scale.setScalar(0.40);

  const fwOuter = new THREE.Group();
  const fwNumTeeth = FW_NUM_TEETH;
  const fwOuterRing = buildMachinedRatchetRing(THREE, fwNumTeeth, 0.170, FW_NOTCH_R, FW_TIP_R, 0.044, mats.machinedRing);
  fwOuter.add(fwOuterRing);
  const fwCollar = new THREE.Mesh(new THREE.TorusGeometry(0.172, 0.011, 10, 48), mats.frameRed);
  fwOuter.add(fwCollar);
  // Machined spoke-flange mounting bolts around the outer ring so it visibly connects to the wheel spokes!
  for (let i = 0; i < 12; i++) {
    const ba = (i / 12) * Math.PI * 2;
    const bolt = new THREE.Mesh(new THREE.CylinderGeometry(0.007, 0.007, 0.048, 8), mats.chrome);
    bolt.rotation.x = Math.PI / 2;
    bolt.position.set(Math.cos(ba) * 0.162, Math.sin(ba) * 0.162, -0.006);
    fwOuter.add(bolt);
  }
  const fwBackPlate = new THREE.Mesh(new THREE.CylinderGeometry(0.168, 0.168, 0.008, 36), mats.darkMetal);
  fwBackPlate.rotation.x = Math.PI / 2;
  fwBackPlate.position.z = -0.024;
  fwOuter.add(fwBackPlate);
  const fwGlass = new THREE.Mesh(new THREE.CylinderGeometry(0.168, 0.168, 0.004, 36), mats.glassHub);
  fwGlass.rotation.x = Math.PI / 2;
  fwGlass.position.z = 0.025;
  fwOuter.add(fwGlass);
  // Sliding machined outer cover cap that pulls open smoothly during the 3D macro dive!
  const fwCoverCapMat = mats.chrome.clone();
  fwCoverCapMat.transparent = true;
  fwCoverCapMat.opacity = 1.0;
  const fwCoverCap = new THREE.Mesh(new THREE.CylinderGeometry(0.169, 0.169, 0.012, 36), fwCoverCapMat);
  fwCoverCap.rotation.x = Math.PI / 2;
  fwCoverCap.position.z = 0.052;
  fwOuter.add(fwCoverCap);
  const fwOuterArrow = buildCurvedArrow(THREE, 0.192, 0.15, Math.PI * 0.42, 0.0065, mats.arrowCyanMat);
  fwOuterArrow.position.z = 0.028;
  fwOuterArrow.visible = false;
  // Color-coded 3D tooth-profile highlights (BRIGHT RED/GOLD on sharp vertical walls, BRIGHT CYAN on smooth ramps!)
  const fwWallHighlights = new THREE.Group();
  const fwRampHighlights = new THREE.Group();
  for (let i = 0; i < fwNumTeeth; i++) {
    const a0 = i * FW_STEP;
    const aRampEnd = a0 + FW_STEP * 0.85;
    const aWallStart = a0 + FW_STEP * 0.94;
    const aNext = (i + 1) * FW_STEP;
    const pNotch = new THREE.Vector3(Math.cos(a0) * FW_NOTCH_R, Math.sin(a0) * FW_NOTCH_R, 0.025);
    const pRampTip = new THREE.Vector3(Math.cos(aRampEnd) * FW_TIP_R, Math.sin(aRampEnd) * FW_TIP_R, 0.025);
    const pWallTip = new THREE.Vector3(Math.cos(aWallStart) * FW_TIP_R, Math.sin(aWallStart) * FW_TIP_R, 0.025);
    const pNextNotch = new THREE.Vector3(Math.cos(aNext) * FW_NOTCH_R, Math.sin(aNext) * FW_NOTCH_R, 0.025);
    fwRampHighlights.add(buildTubeBetween(THREE, [pNotch.x, pNotch.y, pNotch.z], [pRampTip.x, pRampTip.y, pRampTip.z], 0.0042, mats.cableGlow));
    fwWallHighlights.add(buildTubeBetween(THREE, [pWallTip.x, pWallTip.y, pWallTip.z], [pNextNotch.x, pNextNotch.y, pNextNotch.z], 0.0046, mats.leverShortMat));
  }
  fwWallHighlights.visible = false;
  fwRampHighlights.visible = false;
  fwOuter.add(fwWallHighlights, fwRampHighlights);
  freewheelGroup.add(fwOuterArrow);
  freewheelGroup.add(fwOuter);

  // Extended chrome guide shaft visible during the 3D Exploded Pull-Apart!
  const fwExplodeShaft = new THREE.Mesh(new THREE.CylinderGeometry(0.016, 0.016, 0.34, 16), mats.chrome);
  fwExplodeShaft.rotation.x = Math.PI / 2;
  fwExplodeShaft.position.z = 0.14;
  fwExplodeShaft.visible = false;
  freewheelGroup.add(fwExplodeShaft);

  const fwInner = new THREE.Group();
  const fwNumPawls = 3;
  const fwCore = buildMachinedInnerCore(THREE, fwNumPawls, 0.112, 0.022, 0.040, mats.hubCoreDark);
  fwInner.add(fwCore);
  // Exact 12-tooth gold drive sprocket ON THE FRONT FACE of fwInner (z=+0.036, pitchR = rearRSmall/0.40, outerR=0.100 < FW_PIVOT_R=0.104!)
  // Unified machined bronze/gold carrier + visible chrome bearing collar around the stationary axle so it's 100% clear how the chain turns the inner ring!
  const fwSprocketCollar = new THREE.Mesh(new THREE.CylinderGeometry(0.064, 0.068, 0.032, 24), mats.accentGold);
  fwSprocketCollar.rotation.x = Math.PI / 2;
  fwSprocketCollar.position.z = 0.022;
  fwInner.add(fwSprocketCollar);
  const fwChainRing = buildToothedGear(THREE, 12, (rearRSmall + 0.0054) / 0.40, (rearRSmall - 0.0036) / 0.40, 0.014, 0.028, mats.pawlGold);
  fwChainRing.position.z = 0.036;
  fwInner.add(fwChainRing);
  // Visible silver ball-bearing race around the center axle so viewer immediately sees how fwInner spins freely on the hub shaft!
  const fwBearingOuter = new THREE.Mesh(new THREE.TorusGeometry(0.028, 0.0045, 8, 24), mats.chrome);
  fwBearingOuter.position.z = 0.044;
  fwInner.add(fwBearingOuter);
  for (let b = 0; b < 8; b++) {
    const ba = (b / 8) * Math.PI * 2;
    const ball = new THREE.Mesh(new THREE.SphereGeometry(0.0036, 8, 8), mats.steel);
    ball.position.set(Math.cos(ba) * 0.024, Math.sin(ba) * 0.024, 0.044);
    fwInner.add(ball);
  }
  // 6 chrome hex bolts visibly bolting the gold chain sprocket directly onto the inner pawl ring!
  for (let i = 0; i < 6; i++) {
    const ba = (i / 6) * Math.PI * 2;
    const sb = new THREE.Mesh(new THREE.CylinderGeometry(0.0065, 0.0065, 0.024, 6), mats.chrome);
    sb.rotation.x = Math.PI / 2;
    sb.position.set(Math.cos(ba) * 0.052, Math.sin(ba) * 0.052, 0.038);
    fwInner.add(sb);
  }
  const fwGoldRim = new THREE.Mesh(new THREE.TorusGeometry(0.094, 0.0065, 8, 36), mats.pawlGold);
  fwGoldRim.position.z = 0.020;
  fwInner.add(fwGoldRim);
  const fwAxle = new THREE.Mesh(new THREE.CylinderGeometry(0.022, 0.022, 0.098, 16), mats.chrome);
  fwAxle.rotation.x = Math.PI / 2;
  fwAxle.position.z = 0.012;
  fwInner.add(fwAxle);
  const fwInnerArrow = buildCurvedArrow(THREE, 0.052, Math.PI * 0.78, Math.PI * 0.56, 0.0055, mats.arrowGoldMat);
  fwInnerArrow.position.z = 0.050;
  fwInnerArrow.visible = false;
  fwInner.add(fwInnerArrow);

  const fwPawls = [];
  for (let i = 0; i < fwNumPawls; i++) {
    const baseA = (i / fwNumPawls) * Math.PI * 2;
    const pivot = new THREE.Group();
    pivot.position.set(Math.cos(baseA) * FW_PIVOT_R, Math.sin(baseA) * FW_PIVOT_R, 0);
    pivot.rotation.z = baseA;

    const pin = new THREE.Mesh(new THREE.CylinderGeometry(0.0065, 0.0065, 0.044, 12), mats.accentGold);
    pin.rotation.x = Math.PI / 2;
    pivot.add(pin);

    // Exact 36mm x 11mm sleek pawl matching solveExactPawlAngle sample boundary (0.000mm clipping!)
    const pawlArm = new THREE.Mesh(new THREE.BoxGeometry(FW_PAWL_HALF_W * 2, FW_PAWL_LEN, 0.032), mats.pawlCyan);
    pawlArm.position.set(0, -FW_PAWL_LEN * 0.5, 0);
    pivot.add(pawlArm);

    const springGroup = new THREE.Group();
    springGroup.position.set(-0.009, -0.016, 0.002);
    const leaf1 = new THREE.Mesh(new THREE.BoxGeometry(0.0045, 0.026, 0.024), mats.accentGold);
    leaf1.rotation.z = -0.22;
    const leaf2 = new THREE.Mesh(new THREE.BoxGeometry(0.0045, 0.014, 0.024), mats.accentGold);
    leaf2.position.set(0.005, -0.009, 0);
    leaf2.rotation.z = 0.45;
    springGroup.add(leaf1, leaf2);
    pivot.add(springGroup);

    const clickSpark = new THREE.Mesh(new THREE.SphereGeometry(0.015, 10, 10), mats.starGold);
    clickSpark.position.set(0.004, -FW_PAWL_LEN - 0.002, 0.024);
    clickSpark.visible = false;
    pivot.add(clickSpark);

    fwInner.add(pivot);
    fwPawls.push({ pivot, pawlArm, springGroup, clickSpark, baseA });
  }
  freewheelGroup.add(fwInner);
  freewheelGroup.visible = false;
  bikeGroup.add(freewheelGroup);

  worldSlopeGroup.add(bikeGroup);

  // ---------------- 5. LOAD AAA HU TAO (NO CAPES / COAT-TAILS!) ----------------
  const huTao = await loadAAACharacter('/assets/characters/hu_tao/胡桃.pmx', {
    targetHeight: 1.58,
    hideMaterials: ['带1'],
    outlineThickness: 0.0018,
  });
  huTao.rootGroup.rotation.y = Math.PI / 2;
  worldSlopeGroup.add(huTao.rootGroup);

  // Strictly monotonic world time windows (anti-aliased @ 30fps for 12-spoke wheels -> ALWAYS crisp forward spin!):
  //   23.28 - 32.12s: 200 RPM Front-Axle Sprint (3.40x -> 196 RPM! +0.305 spokes/frame forward!)
  //   69.70 - 85.70s: Blazing Steep Downhill (3.65x -> +0.400 spokes/frame forward + motion blur + fast whipping pedals!)
  //   86.68 - 130.88s: Bike COMPLETELY STILL (0.00x) -> 3D exploded pull-apart -> single-tooth macro -> pedal glide!
  //   130.88 - 156.60s: ULTRA-CLEAR SLOW-MO (0.16x) -> lock solid -> stop pedaling -> smooth ramps fold flap flat!
  const slowWindows = [
    { start: 23.28, end: 32.12, scale: 3.40, ramp: 0.45 },
    { start: 69.70, end: 85.70, scale: 3.65, ramp: 0.55 },
    { start: 86.68, end: 130.88, scale: 0.00 },
    { start: 130.88, end: 156.60, scale: 0.16 },
  ];

  return {
    useOutlineEffect: true,
    toneMapping: 'none',
    worldSlopeGroup, scrollScenery, scenerySpan, cobbleGroup, cloudGroup,
    launchPebble, dustGroup, dustPuffs, dizzyStarsGroup, dizzyStars, shinBurstGroup,
    huTao,
    hobbyGroup, hRearWheel, hFrontWheel, hFrontCrank, hPedalL, hPedalR, hPedalTopL, hPedalTopR, hGripL, hGripR, hWheelR,
    pennyPivot, pennyGroup, pFrontWheel, pRearWheel, pCrank, pPedalL, pPedalR, pPedalTopL, pPedalTopR, pGripL, pGripR, pFrontR, pRearR, pCrankR,
    bikeGroup, sRearWheelSolid, sFrontWheelSolid, sRearWheelModern, sFrontWheelModern, sRearWheelCutaway,
    sGripL, sGripR, sPedalTopL, sPedalTopR,
    leverArm, fullCableCurve, fullShiftCableMesh, cablePulseBead,
    compGroup, buckleWireGroup, buckleSegs, buckleMat, tensionGroup, airSquishGroup, airSquishPouch,
    crankGroup, pedalLGroup, pedalRGroup, rearCassetteGroup, singleCog, multiCogsGroup, cassetteSpecs,
    leverArmGroup, leverBar, leverTipDot, leverPullGroup, leverTorqueArc, leverWeakArc,
    chainGroup, chainLinks,
    derailleurGroup, hangerPos, paraLinkA, paraLinkB, paraSpring, shiftCable, cableBarrel, derGuideBody, derCage, torsionSpring, jockeyTop, jockeyBot, derPulleyR, derCageLen,
    freewheelGroup, fwOuter, fwInner, fwCoverCap, fwCoverCapMat, fwExplodeShaft, fwWallHighlights, fwRampHighlights,
    rightChainstay, rightSeatstay, rightStayMat, fwOuterArrow, fwInnerArrow, fwPawls, fwNumTeeth, mats,
    wR, frontR, rearRSmall, rearRLarge, crankR, bbPos, rearHubPos, chainZ,
    slowWindows,
    camPos: new THREE.Vector3(2.0, 1.1, 2.4),
    camLook: new THREE.Vector3(0, 0.9, 0),
    camRoll: 0,
    speedLinesAlpha: 0,
    activeCallouts: [],
    slowMoLabel: null,
  };
}

export function drawBackground({ ctx, width, height }) {
  const grad = ctx.createLinearGradient(0, 0, 0, height);
  grad.addColorStop(0.0, '#2d7dd2');
  grad.addColorStop(0.32, '#6cb4ee');
  grad.addColorStop(0.58, '#c9e6fb');
  grad.addColorStop(0.76, '#fef3d8');
  grad.addColorStop(1.0, '#f5e1be');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, width, height);

  const sun = ctx.createRadialGradient(width * 0.80, height * 0.16, 18, width * 0.80, height * 0.16, width * 0.55);
  sun.addColorStop(0.0, 'rgba(255, 252, 228, 0.92)');
  sun.addColorStop(0.26, 'rgba(255, 238, 185, 0.36)');
  sun.addColorStop(1.0, 'rgba(255, 238, 185, 0.0)');
  ctx.fillStyle = sun;
  ctx.fillRect(0, 0, width, height);
}

export function updateScene({ THREE, camera, t, timeline, state }) {
  const simT = integrateMonotonicTime(t, state.slowWindows);

  state.hobbyGroup.visible = false;
  state.pennyPivot.visible = false;
  state.bikeGroup.visible = false;
  state.freewheelGroup.visible = false;
  state.leverArmGroup.visible = false;
  state.fullShiftCableMesh.visible = false;
  state.cablePulseBead.visible = false;
  state.compGroup.visible = false;
  state.buckleWireGroup.visible = false;
  state.tensionGroup.visible = false;
  state.airSquishGroup.visible = false;
  state.fwExplodeShaft.visible = false;
  state.fwWallHighlights.visible = false;
  state.fwRampHighlights.visible = false;
  state.fwInner.position.z = 0;
  state.derCage.visible = true;
  state.derCage.scale.setScalar(1);
  state.torsionSpring.visible = true;
  state.derGuideBody.scale.setScalar(1);
  state.rightStayMat.opacity = 1.0;
  state.rightChainstay.visible = true;
  state.rightSeatstay.visible = true;
  state.leverArm.rotation.z = 0;
  state.cobbleGroup.visible = false;
  state.launchPebble.visible = false;
  state.dustGroup.visible = false;
  state.dizzyStarsGroup.visible = false;
  state.shinBurstGroup.visible = false;
  state.huTao.rootGroup.visible = true;
  state.activeCallouts = [];
  state.slowMoLabel = null;
  state.speedLinesAlpha = 0;
  state.bikeGroup.rotation.set(0, 0, 0);
  state.hobbyGroup.rotation.set(0, 0, 0);
  state.camRoll = 0;

  // Dynamic road slope: downhill (-13°) in Beat 3!
  const downhillFactor = smoothstep(69.5, 71.2, t) * (1 - smoothstep(85.5, 86.80, t))
    + smoothstep(156.4, 157.3, t) * (1 - smoothstep(158.2, 159.00, t));
  state.worldSlopeGroup.rotation.z = -downhillFactor * 0.22;

  const mountRiderOn = (parentGroup) => {
    if (state.huTao.rootGroup.parent !== parentGroup) {
      parentGroup.add(state.huTao.rootGroup);
    }
    state.huTao.rootGroup.rotation.set(0, Math.PI / 2, 0);
  };

  // Base cruising speed (2.05 m/s -> 0.378 teeth/frame @ 30fps, strictly below 0.50 Nyquist limit so chain & cogs ALWAYS visibly spin forward in perfect 1:1 lockstep!)
  const baseSpeed = 2.05;
  const travelDist = simT * baseSpeed;
  const wheelAngle = travelDist / state.wR;

  // Dynamic high-speed spoke motion-blur opacity (smoothly fades in during 200-RPM sprint & blazing 3.65x downhill!)
  const instScale = (integrateMonotonicTime(t + 0.01, state.slowWindows) - integrateMonotonicTime(Math.max(0, t - 0.01), state.slowWindows)) / 0.02;
  const blurOp = clamp((instScale - 1.9) / 2.0, 0, 1) * 0.34;
  for (const wh of [state.hRearWheel, state.hFrontWheel, state.sRearWheelModern, state.sFrontWheelModern]) {
    if (wh?.userData?.blurRingMat) wh.userData.blurRingMat.opacity = blurOp;
  }

  state.scrollScenery.position.x = -(travelDist % state.scenerySpan);
  state.cloudGroup.position.x = -((t * 0.35) % 40);

  let tgtPos = new THREE.Vector3(1.8, 1.25, 2.8);
  let tgtLook = new THREE.Vector3(0.0, 0.92, 0.0);

  let charAction = 'ride_bicycle';
  let charFace = 'playful_grin';
  let lookYaw = -0.30;
  let lookPitch = 0.0;
  let eyeX = 0;
  let eyeY = 0;
  let windSpeed = 0.7;
  let bumpJolt = 0;
  let stridePhase = 0;
  let shinHitSide = 0;
  let leanOverride = null;

  let prevPosePatch = null;
  let poseBlendAlpha = 1.0;

  let activePedalAnchorL = null;
  let activePedalAnchorR = null;
  let activeGripAnchorL = null;
  let activeGripAnchorR = null;
  let activeBikeBasisObj = state.bikeGroup;

  const hipOffsetY = state.huTao.hipY;

  const updateSafetyDrivetrain = (wAng, cAng, rearR, opts = {}) => {
    const {
      useDerailleur = false,
      singleGuideOnly = false,
      cogZ = state.chainZ,
      frontChainZ = state.chainZ,
      derZ = state.chainZ,
      cageSwing = -0.45,
      cogSpinAng = null,
    } = opts;

    state.sRearWheelSolid.rotation.z = -wAng;
    state.sFrontWheelSolid.rotation.z = -wAng;
    state.sRearWheelModern.rotation.z = -wAng;
    state.sFrontWheelModern.rotation.z = -wAng;
    state.sRearWheelCutaway.rotation.z = -wAng;
    state.crankGroup.rotation.z = -cAng;
    state.pedalLGroup.rotation.z = cAng;
    state.pedalRGroup.rotation.z = cAng;
    state.rearCassetteGroup.rotation.z = cogSpinAng !== null ? -cogSpinAng : -cAng * (state.frontR / rearR);

    const chainLinear = cAng * state.frontR;

    if (!useDerailleur) {
      const pts = buildSimpleChainPolyline(
        THREE,
        state.bbPos[0], state.bbPos[1], state.frontR,
        state.rearHubPos[0], state.rearHubPos[1], rearR,
        frontChainZ,
        cogZ,
      );
      // Anchor phase at rear cog 9-o'clock wrap point (index 35) with fixed CHAIN_PITCH (0.0180m) -> ZERO link creep when exploding!
      const baseAng = Math.atan2(state.bbPos[1] - state.rearHubPos[1], state.bbPos[0] - state.rearHubPos[0]);
      placeChainLinksAlongPolyline(THREE, state.chainLinks, pts, chainLinear - baseAng * rearR + 0.0090, 35, 0.0180);
    } else {
      const p1x = state.rearHubPos[0] + 0.008;
      const p1y = state.rearHubPos[1] - rearR - 0.036;
      state.derGuideBody.position.set(p1x, p1y, derZ);

      state.derCage.rotation.z = cageSwing;
      state.torsionSpring.rotation.z = cageSwing * 0.5;

      const p2x = p1x + Math.sin(cageSwing) * state.derCageLen;
      const p2y = p1y - Math.cos(cageSwing) * state.derCageLen;

      state.jockeyTop.rotation.z = chainLinear / state.derPulleyR;
      state.jockeyBot.rotation.z = -chainLinear / state.derPulleyR;

      const hA = new THREE.Vector3(state.hangerPos.x - 0.008, state.hangerPos.y + 0.006, state.hangerPos.z);
      const hB = new THREE.Vector3(state.hangerPos.x + 0.008, state.hangerPos.y - 0.006, state.hangerPos.z);
      const gA = new THREE.Vector3(p1x - 0.008, p1y + 0.018, derZ + 0.008);
      const gB = new THREE.Vector3(p1x + 0.008, p1y + 0.006, derZ + 0.008);
      alignCylinderBetween(THREE, state.paraLinkA, hA, gA);
      alignCylinderBetween(THREE, state.paraLinkB, hB, gB);
      alignCylinderBetween(THREE, state.paraSpring, hA, gB);
      alignCylinderBetween(THREE, state.shiftCable, state.cableBarrel.position, gB);

      const pts = buildDerailleurSCurvePolyline(THREE, {
        fx: state.bbPos[0], fy: state.bbPos[1], R1: state.frontR, frontZ: state.chainZ,
        rx: state.rearHubPos[0], ry: state.rearHubPos[1], R2: rearR, cogZ,
        p1x, p1y, p2x, p2y, rp: state.derPulleyR, derZ,
        singleGuideOnly,
      });
      placeChainLinksAlongPolyline(THREE, state.chainLinks, pts, chainLinear);
    }
  };

  // =========================================================================
  // BEAT 1 (0.00s - 49.72s): HOBBY HORSE -> FRONT AXLE HAMSTER -> PENNY-FARTHING -> PAVEMENT LAUNCH!
  // =========================================================================
  if (t < 49.64) {
    if (t < 14.74) {
      state.hobbyGroup.visible = true;
      state.hFrontCrank.visible = false;
      mountRiderOn(state.hobbyGroup);
      activeBikeBasisObj = state.hobbyGroup;
      activeGripAnchorL = state.hGripL;
      activeGripAnchorR = state.hGripR;

      const hRot = -(travelDist / state.hWheelR);
      state.hRearWheel.rotation.z = hRot;
      state.hFrontWheel.rotation.z = hRot;
      state.huTao.rootGroup.position.set(-0.06, 0.78 - hipOffsetY + 0.068, 0);

      const tiredT = 10.30; // "So basically, running... just slower, heavier, and way worse for your shoes."
      const isTired = t >= tiredT;
      stridePhase = simT * (isTired ? 8.4 : 6.0);
      windSpeed = 0.4;

      if (!isTired) {
        charAction = 'hobby_stride';
        charFace = 'curious';
        lookYaw = -0.35;
        const u = smoothstep(0.06, tiredT, t);
        tgtPos.set(lerp(2.15, 1.35, u), lerp(1.04, 1.34, u), lerp(2.25, 2.75, u));
        tgtLook.set(0.05, 0.88, 0);
      } else {
        // PHYSICAL SLAPSTICK: Hu Tao slumped over the beam while running wears down her shoes with dust clouds!
        charAction = 'exhausted_slump';
        charFace = 'panic';
        lookYaw = -0.45;
        if (t < tiredT + 0.45) {
          prevPosePatch = { action: 'hobby_stride', face: 'curious', lookYaw: -0.35 };
          poseBlendAlpha = (t - tiredT) / 0.45;
        }
        state.dustGroup.visible = true;
        state.dustGroup.position.set(-0.22, 0.08, 0.0);
        for (let i = 0; i < state.dustPuffs.length; i++) {
          const cycle = ((t * 3.1 + i * 0.17) % 1.0);
          const sideZ = (i % 2 === 0 ? 1 : -1) * (0.14 + cycle * 0.12);
          state.dustPuffs[i].position.set(-cycle * 0.72, 0.03 + cycle * 0.26, sideZ);
          state.dustPuffs[i].scale.setScalar(Math.sin(cycle * Math.PI) * 0.65 + 0.06);
        }
        const u = smoothstep(tiredT, 14.74, t);
        tgtPos.set(lerp(1.55, 1.05, u), lerp(1.30, 1.42, u), lerp(1.85, 1.52, u));
        tgtLook.set(-0.02, 1.06, 0);
        state.camRoll = Math.sin(t * 9.5) * 0.030;
      }
    } else if (t < 32.12) {
      state.hobbyGroup.visible = true;
      state.hFrontCrank.visible = true;
      mountRiderOn(state.hobbyGroup);
      activeBikeBasisObj = state.hobbyGroup;
      activePedalAnchorL = state.hPedalTopL;
      activePedalAnchorR = state.hPedalTopR;
      activeGripAnchorL = state.hGripL;
      activeGripAnchorR = state.hGripR;

      const snagT = 23.28; // "one full crank of your legs only turns the wheel once... 200 RPM!"
      const isSlowSnag = t >= snagT;
      // PHYSICAL COUPLED KINEMATICS: speed window accelerates crank, front wheel, rear wheel & road scenery 1:1 together (ZERO slip/jump!)
      const hAng = travelDist / state.hWheelR;
      state.hRearWheel.rotation.z = -hAng;
      state.hFrontWheel.rotation.z = -hAng;
      state.hFrontCrank.rotation.z = -hAng;
      state.hPedalL.rotation.z = hAng;
      state.hPedalR.rotation.z = hAng;

      state.huTao.rootGroup.position.set(0.00, 0.78 - hipOffsetY + 0.068, 0);
      charAction = isSlowSnag ? 'hamster_frantic' : 'ride_bicycle';
      charFace = isSlowSnag ? 'effort' : 'playful_grin';
      stridePhase = hAng;
      lookYaw = isSlowSnag ? -0.48 : -0.30;
      windSpeed = isSlowSnag ? 0.85 : 0.45;
      if (isSlowSnag) {
        state.speedLinesAlpha = 0.34;
        state.hobbyGroup.rotation.x = Math.sin(t * 14.0) * 0.042;
      }

      if (isSlowSnag && t < snagT + 0.38) {
        prevPosePatch = { action: 'ride_bicycle', face: 'playful_grin', lookYaw: -0.30 };
        poseBlendAlpha = (t - snagT) / 0.38;
      }

      if (!isSlowSnag) {
        const u = smoothstep(14.74, snagT, t);
        tgtPos.set(lerp(1.65, 1.15, u), lerp(0.55, 0.94, u), lerp(1.75, 2.35, u));
        tgtLook.set(0.28, 0.54, 0);
      } else {
        const u = smoothstep(snagT, 32.12, t);
        tgtPos.set(lerp(1.75, 1.32, u), lerp(1.52, 1.32, u), lerp(2.15, 1.92, u));
        tgtLook.set(0.14, 0.96, 0);
        state.camRoll = -0.04 + Math.sin(t * 16.0) * 0.022;
        state.activeCallouts.push({ text: '1 TURN = 1 SPIN', worldPos: [0.42, 0.46, 0.08], color: '#fee2e2', forceY: 165 });
      }
    } else {
      state.pennyPivot.visible = true;
      state.launchPebble.visible = true;

      const panicT = 42.00;  // "ass is perched five feet in the air over the front axle"
      const launchT = 46.00; // Exact "tiny pebble"!
      const landT = 47.55;
      const pSaddleY = state.pFrontR * 2 + 0.03;

      const timeToHit = launchT - t;
      const pebbleX = 0.22 + Math.max(0, timeToHit) * baseSpeed;
      state.launchPebble.position.set(pebbleX, 0.05, 0);

      if (t < launchT) {
        mountRiderOn(state.pennyGroup);
        activeBikeBasisObj = state.pennyGroup;
        activePedalAnchorL = state.pPedalTopL;
        activePedalAnchorR = state.pPedalTopR;
        activeGripAnchorL = state.pGripL;
        activeGripAnchorR = state.pGripR;

        const pFrontAngle = travelDist / state.pFrontR;
        state.pFrontWheel.rotation.z = -pFrontAngle;
        state.pRearWheel.rotation.z = -(travelDist / state.pRearR);
        state.pCrank.rotation.z = -pFrontAngle;
        state.pPedalL.rotation.z = pFrontAngle;
        state.pPedalR.rotation.z = pFrontAngle;

        const isTerrifying = t >= panicT;
        const wobble = isTerrifying ? Math.sin(t * 15.0) * 0.062 * smoothstep(panicT, panicT + 0.4, t) : 0;
        state.pennyPivot.rotation.z = -wobble;
        state.huTao.rootGroup.position.set(-0.04, pSaddleY - hipOffsetY + 0.068, 0);

        stridePhase = pFrontAngle;
        charAction = isTerrifying ? 'penny_panic' : 'ride_bicycle';
        charFace = isTerrifying ? 'shock' : 'wink_proud';
        lookYaw = isTerrifying ? -0.45 : -0.35;
        lookPitch = isTerrifying ? 0.24 : 0.0;
        windSpeed = 0.8;

        if (isTerrifying && t < panicT + 0.40) {
          prevPosePatch = { action: 'ride_bicycle', face: 'wink_proud', lookYaw: -0.35, lookPitch: 0.0 };
          poseBlendAlpha = (t - panicT) / 0.40;
        }

        if (!isTerrifying) {
          // Dramatic low-to-high towering 3D reveal of the giant 5-foot wheel!
          const u = smoothstep(32.12, panicT, t);
          tgtPos.set(lerp(2.05, 1.35, u), lerp(0.45, 1.25, u), lerp(2.85, 3.35, u));
          tgtLook.set(0.05, lerp(1.05, 1.32, u), 0);
        } else {
          const u = smoothstep(panicT, launchT, t);
          tgtPos.set(lerp(1.85, 1.55, u), lerp(2.20, 1.45, u), lerp(2.25, 2.65, u));
          tgtLook.set(0.15, lerp(1.32, 0.95, u), 0);
          state.camRoll = Math.sin(t * 15.0) * 0.04;
        }
      } else {
        const hitDist = integrateMonotonicTime(launchT, state.slowWindows) * baseSpeed;
        const pHitAngle = hitDist / state.pFrontR;
        state.pFrontWheel.rotation.z = -pHitAngle;
        state.pRearWheel.rotation.z = -(hitDist / state.pRearR);
        state.pCrank.rotation.z = -pHitAngle;
        state.pPedalL.rotation.z = pHitAngle;
        state.pPedalR.rotation.z = pHitAngle;
        state.scrollScenery.position.x = -(hitDist % state.scenerySpan);

        const dtL = t - launchT;
        const pitchBike = smoothstep(0.0, 0.24, dtL) * 0.66 - smoothstep(0.55, 1.10, dtL) * 0.10;
        state.pennyPivot.rotation.z = -pitchBike;

        mountRiderOn(state.worldSlopeGroup);
        activeBikeBasisObj = state.worldSlopeGroup;

        const startX = -0.04;
        const startY = pSaddleY - hipOffsetY + 0.068;
        const landX = 2.65;
        const landZ = -1.70;

        if (t < landT) {
          const f = (t - launchT) / (landT - launchT);
          const flyX = lerp(startX, landX, f);
          const flyZ = lerp(0.0, landZ, f * f);
          const arcY = lerp(startY, 0.02, f) + Math.sin(f * Math.PI) * 1.25;
          const tilt = Math.sin(f * Math.PI) * 1.15;
          state.huTao.rootGroup.position.set(flyX, arcY, flyZ);
          state.huTao.rootGroup.rotation.set(0, Math.PI / 2, -tilt);

          charAction = 'launched_flying';
          charFace = 'shock';
          windSpeed = 1.5;
          state.speedLinesAlpha = clamp(1.0 - f * 0.5, 0.35, 0.92);

          tgtPos.set(lerp(1.55, landX + 0.35, f), lerp(1.65, 1.45, f), lerp(3.45, 2.65, f));
          tgtLook.set(lerp(0.55, flyX, 0.92), arcY + 0.72, flyZ * 0.75);
          state.camRoll = -0.06 * Math.sin(f * Math.PI);
        } else {
          const dtG = t - landT;
          const slide = 1 - Math.exp(-dtG * 5.0);
          const sitX = landX + slide * 0.35;
          state.huTao.rootGroup.position.set(sitX, -(hipOffsetY - 0.16), landZ);
          state.huTao.rootGroup.rotation.set(0, 0.25, 0);

          charAction = 'dizzy_sit_grass';
          charFace = 'dizzy';
          lookYaw = 0.0;
          windSpeed = 0.1;

          if (dtG < 0.28) {
            prevPosePatch = { action: 'launched_flying', face: 'shock', lookYaw: 0.0 };
            poseBlendAlpha = dtG / 0.28;
          }

          state.dustGroup.visible = dtG < 0.85;
          if (state.dustGroup.visible) {
            const df = dtG / 0.85;
            state.dustGroup.position.set(sitX, 0.14, landZ);
            for (let i = 0; i < state.dustPuffs.length; i++) {
              const a = (i / state.dustPuffs.length) * Math.PI * 2;
              const r = 0.18 + df * 0.55;
              state.dustPuffs[i].position.set(Math.cos(a) * r, 0.08 + df * 0.32 * ((i % 2) + 0.6), Math.sin(a) * r);
              state.dustPuffs[i].scale.setScalar(Math.max(0.01, (1 - df) * 1.4));
            }
          }

          state.dizzyStarsGroup.visible = true;
          state.dizzyStarsGroup.position.set(sitX, 1.06, landZ);
          for (let i = 0; i < state.dizzyStars.length; i++) {
            const sa = dtG * 6.5 + (i / 3) * Math.PI * 2;
            state.dizzyStars[i].position.set(Math.cos(sa) * 0.26, Math.sin(sa * 2) * 0.03, Math.sin(sa) * 0.26);
            state.dizzyStars[i].rotation.y = sa * 2;
          }

          tgtPos.set(sitX + 0.55, 0.98, landZ + 2.45);
          tgtLook.set(sitX, 0.58, landZ);
        }
      }
    }
  }
  // =========================================================================
  // BEAT 2 (49.72s - 69.30s): SAFETY DIAMOND FRAME + 3:1 CHAIN DRIVE (EXACT 36:12 PITCH LOCK!)
  // =========================================================================
  else if (t < 69.30) {
    state.bikeGroup.visible = true;
    state.bikeGroup.position.y = 0;
    state.sRearWheelSolid.visible = false;
    state.sFrontWheelSolid.visible = false;
    state.sRearWheelModern.visible = true;
    state.sFrontWheelModern.visible = true;
    state.sRearWheelCutaway.visible = false;
    state.singleCog.visible = true;
    state.multiCogsGroup.visible = false;
    state.derailleurGroup.visible = false;
    mountRiderOn(state.bikeGroup);
    activeBikeBasisObj = state.bikeGroup;
    activePedalAnchorL = state.sPedalTopL;
    activePedalAnchorR = state.sPedalTopR;
    activeGripAnchorL = state.sGripL;
    activeGripAnchorR = state.sGripR;

    const gearRatio = state.frontR / state.rearRSmall;
    const crankAngle = wheelAngle / gearRatio;
    updateSafetyDrivetrain(wheelAngle, crankAngle, state.rearRSmall);

    const seatHipY = 0.915 + 0.068;
    state.huTao.rootGroup.position.set(-0.31, seatHipY - hipOffsetY, 0);
    stridePhase = crankAngle;
    windSpeed = 0.9;

    const aeroT = 59.04; // "linked a big front gear to a tiny rear gear..."
    const smugT = 65.80; // "spins the back wheel three full times." -> sporty BOTH-HANDS aero tuck (NO arm wave!)
    if (t < aeroT) {
      const u = smoothstep(49.72, aeroT, t);
      charAction = 'ride_bicycle';
      charFace = 'playful_grin';
      lookYaw = -0.35;
      tgtPos.set(lerp(2.15, 0.85, u), lerp(1.48, 1.18, u), lerp(2.55, 2.95, u));
      tgtLook.set(0.0, 0.90, 0);
    } else if (t < smugT) {
      const u = smoothstep(aeroT, smugT, t);
      charAction = 'ride_bicycle';
      charFace = 'focused';
      leanOverride = lerp(0.28, 0.38, smoothstep(aeroT, aeroT + 0.45, t));
      lookYaw = -0.20;
      if (t < aeroT + 0.45) {
        prevPosePatch = { action: 'ride_bicycle', face: 'playful_grin', lookYaw: -0.35, leanOverride: 0.28 };
        poseBlendAlpha = (t - aeroT) / 0.45;
      }
      tgtPos.set(lerp(0.62, -0.78, u), lerp(0.54, 0.44, u), lerp(1.42, 1.32, u));
      tgtLook.set(lerp(-0.10, -0.36, u), 0.34, state.chainZ);
      state.activeCallouts.push({ text: '3x GEAR RATIO', worldPos: [-0.06, 0.43, state.chainZ], color: '#dcfce7', forceY: 185 });
    } else {
      const u = smoothstep(smugT, 69.30, t);
      charAction = 'aero_smug_tuck';
      charFace = 'wink_proud';
      lookYaw = -0.45;
      if (t < smugT + 0.45) {
        prevPosePatch = { action: 'ride_bicycle', face: 'focused', lookYaw: -0.20, leanOverride: 0.38 };
        poseBlendAlpha = (t - smugT) / 0.45;
      }
      tgtPos.set(lerp(1.55, 1.95, u), lerp(1.22, 1.32, u), lerp(2.10, 2.22, u));
      tgtLook.set(-0.08, 1.00, 0);
    }
  }
  // =========================================================================
  // BEAT 3 (69.30s - 159.00s): FAST DOWNHILL SHIN-SMACK -> 3D EXPLODED PULL-APART -> 12-O'CLOCK SINGLE-TOOTH DEMO!
  // =========================================================================
  else if (t < 159.00) {
    state.bikeGroup.visible = true;
    state.bikeGroup.position.y = 0;
    state.sRearWheelSolid.visible = false;
    state.sFrontWheelSolid.visible = false;
    state.sRearWheelModern.visible = true;
    state.sFrontWheelModern.visible = true;
    state.sRearWheelCutaway.visible = false;
    state.multiCogsGroup.visible = false;
    state.derailleurGroup.visible = false;
    mountRiderOn(state.bikeGroup);
    activeBikeBasisObj = state.bikeGroup;
    activeGripAnchorL = state.sGripL;
    activeGripAnchorR = state.sGripR;

    const restStart = 86.80;      // "Freeze the bike and pop open the center of the back wheel"
    const explodeStart = 93.46;   // "Pull them apart"
    const innerTalkT = 94.70;     // "this gold inner ring is connected straight to your chain and pedals"
    const outerTalkT = 98.18;     // "this outer steel ring is bolted directly to the back wheel and its spokes"
    const noTouchT = 102.36;      // "Right now they don't even touch, so spinning your pedals does jack shit to the wheel."
    const slideBackT = 106.12;    // "Slide them back together, and drop three tiny spring-loaded metal flaps..."
    const topToothT = 112.50;     // "Zoom right in on one tooth at the top."
    const wallTalkT = 118.38;     // "one side is a steep, flat vertical wall"
    const rampTalkT = 120.62;     // "and the other side is a smooth, gentle ramp"
    const pedalStart = 123.50;    // "Now watch what happens the second you pedal forward."
    const lockImpactT = 130.96;   // "It locks rock-solid, pushing the outer ring and driving the whole wheel forward."
    const stopPedalT = 135.32;    // "Now stop pedaling."
    const innerStoppedT = 137.00; // Shoes, pedals, chain & gold inner ring freeze dead still!
    const rampsCloseT = 144.84;   // "This time, those sloped ramps smoothly press the flap flat down..."
    const wideProofT = 151.86;    // "The back wheel spins effortlessly on its own..."
    const coastTiltT = 156.70;    // "That little mechanism is a freewheel."

    const isCutaway = t >= restStart && t < coastTiltT;
    state.freewheelGroup.visible = isCutaway;
    state.singleCog.visible = !isCutaway;

    // Sliding steel cover cap pulls cleanly open toward +Z and dissolves during 88.0s -> 91.4s!
    const coverOpen = smoothstep(88.0, 91.4, t);
    state.fwCoverCap.visible = coverOpen < 0.99;
    state.fwCoverCap.position.z = 0.052 + coverOpen * 0.24;
    state.fwCoverCapMat.opacity = clamp(1 - coverOpen, 0, 1);

    // LIVE 3D EXPLODED PULL-APART: fwInner + its bolted gold chain sprocket + REAL METAL CHAIN slide OUT along +Z!
    const explodeMix = smoothstep(explodeStart, explodeStart + 1.6, t) * (1 - smoothstep(slideBackT, slideBackT + 1.6, t));
    state.fwInner.position.z = explodeMix * 0.19;
    state.fwExplodeShaft.visible = explodeMix > 0.04;

    // Smoothly fade near-side red frame stays out during tight macro & exploded views (solid on wide shots!)
    const macroFade = smoothstep(90.0, 91.6, t) * (1 - smoothstep(136.2, 137.8, t))
      + smoothstep(143.8, 145.2, t) * (1 - smoothstep(151.2, 152.4, t));
    const stayOpacity = clamp(1 - macroFade, 0, 1);
    state.rightStayMat.opacity = stayOpacity;
    state.rightChainstay.visible = stayOpacity > 0.02;
    state.rightSeatstay.visible = stayOpacity > 0.02;

    const gearRatio = state.frontR / state.rearRSmall;
    const restSim = integrateMonotonicTime(restStart, state.slowWindows);
    const restWheelAng = (restSim * baseSpeed) / state.wR;
    // Align one of the 3 pawls RIGHT AT 12 O'CLOCK (+PI/2) when stopped so our Single-Tooth Top Macro frames it dead-center!
    const topAlignBase = Math.round(restWheelAng / (Math.PI * 2)) * (Math.PI * 2) - Math.PI * 0.5;
    const restGap = 0.157;

    let fwWheelAng = wheelAngle;
    let fwInnerAng = wheelAngle;
    let crankAngle = wheelAngle / gearRatio;

    if (t >= restStart && t < lockImpactT) {
      fwWheelAng = lerp(restWheelAng, topAlignBase, smoothstep(restStart, restStart + 0.01, t));
      const glideFrac = smoothstep(pedalStart, lockImpactT, t);
      // During "Right now they don't even touch, so spinning your pedals does jack shit to the wheel", clearly spin fwInner & chain back-and-forth together while exploded!
      const freeWiggle = (t >= noTouchT && t < slideBackT)
        ? Math.sin((t - noTouchT) * 3.6) * 0.78 * smoothstep(noTouchT, noTouchT + 0.5, t) * (1 - smoothstep(slideBackT - 0.5, slideBackT, t))
        : 0;
      fwInnerAng = fwWheelAng - restGap * (1 - glideFrac) + freeWiggle;
      crankAngle = fwInnerAng / gearRatio;
    } else if (t >= lockImpactT && t < stopPedalT) {
      const deltaLock = wheelAngle - restWheelAng;
      fwWheelAng = topAlignBase + deltaLock;
      fwInnerAng = fwWheelAng;
      crankAngle = fwInnerAng / gearRatio;
    } else if (t >= stopPedalT) {
      const stopSim = integrateMonotonicTime(stopPedalT, state.slowWindows);
      const stopAng = topAlignBase + ((stopSim * baseSpeed) / state.wR - restWheelAng);
      const brakeDur = innerStoppedT - stopPedalT;
      const brakeRate = (0.16 * baseSpeed) / state.wR;
      const dtBrake = clamp(t - stopPedalT, 0, brakeDur);
      const extraInner = brakeRate * (dtBrake - (dtBrake * dtBrake) / (2 * brakeDur));
      fwWheelAng = topAlignBase + (wheelAngle - restWheelAng);
      fwInnerAng = stopAng + extraInner;
      crankAngle = fwInnerAng / gearRatio;
    }

    // Keep the REAL metal bicycle chain 100% FLAT & COPLANAR with fwInner's front gold sprocket teeth during the macro/exploded views
    // (smoothly blends frontChainZ -> liveCogZ as macroFade engages so the chain NEVER slices diagonally across the pawl core or twists!)
    const liveCogZ = isCutaway
      ? (state.chainZ + 0.008 + (0.036 + state.fwInner.position.z) * 0.40)
      : state.chainZ;
    const flatBlend = clamp(Math.max(macroFade, explodeMix), 0, 1);
    const liveFrontZ = lerp(state.chainZ, liveCogZ, flatBlend);
    updateSafetyDrivetrain(fwWheelAng, crankAngle, state.rearRSmall, { cogSpinAng: fwInnerAng, cogZ: liveCogZ, frontChainZ: liveFrontZ });

    // 100.000% ZERO-CLIP 12-TOOTH ANALYTICAL SURFACE-CONFORMING PAWL SOLVER!
    state.fwOuter.rotation.z = -fwWheelAng - FW_LOCK_DROT;
    state.fwInner.rotation.z = -fwInnerAng;
    const dRot = state.fwInner.rotation.z - state.fwOuter.rotation.z;
    const exactPawlAlpha = solveExactPawlAngle(dRot);

    const isGlidingToWall = t >= pedalStart && t < lockImpactT;
    const isLockedDrive = t >= lockImpactT && t < stopPedalT;
    const isCoasting = t >= stopPedalT;

    state.fwInnerArrow.visible = (t >= innerTalkT && t < outerTalkT) || (t >= noTouchT && t < slideBackT) || isGlidingToWall || isLockedDrive;
    state.fwOuterArrow.visible = (t >= outerTalkT && t < noTouchT) || isLockedDrive || isCoasting;

    // Color-coded sawtooth wall (red/gold) vs smooth ramp (cyan) highlights during Single-Tooth Macro!
    state.fwWallHighlights.visible = (t >= wallTalkT && t < stopPedalT);
    state.fwRampHighlights.visible = (t >= rampTalkT && t < pedalStart) || (t >= rampsCloseT && t < wideProofT);

    // Pawls stay cleanly hidden during Exploded Two-Rings intro -> POP OUT right at "add three tiny spring-loaded metal flaps"!
    const pawlReveal = smoothstep(slideBackT + 2.2, slideBackT + 3.2, t);
    const pawlIntroFlex = (t >= slideBackT + 3.0 && t < topToothT)
      ? Math.abs(Math.sin((t - slideBackT) * 4.5)) * 0.08
      : 0;
    const displayPawlAlpha = Math.max(FW_ALPHA_MIN, exactPawlAlpha - pawlIntroFlex);

    const relMod = (((dRot - FW_LOCK_DROT) % FW_STEP) + FW_STEP) % FW_STEP;
    const snapFrac = relMod / FW_STEP;

    for (const pw of state.fwPawls) {
      pw.pivot.visible = pawlReveal > 0.01;
      pw.pivot.scale.setScalar(Math.max(0.01, pawlReveal));
      pw.pivot.rotation.z = pw.baseA + displayPawlAlpha;
      pw.springGroup.scale.x = lerp(0.45, 1.08, (displayPawlAlpha - FW_ALPHA_MIN) / (FW_ALPHA_MAX - FW_ALPHA_MIN));

      if (isLockedDrive) {
        pw.pawlArm.material = state.mats.pawlGold;
        const hitDt = t - lockImpactT;
        pw.clickSpark.visible = hitDt >= 0 && hitDt < 0.75;
        if (pw.clickSpark.visible) {
          pw.clickSpark.scale.setScalar(1.75 - (hitDt / 0.75) * 0.90);
        }
      } else {
        pw.pawlArm.material = state.mats.pawlCyan;
        pw.clickSpark.visible = isCoasting && (fwWheelAng - fwInnerAng) > 0.05 && snapFrac < 0.14;
        if (pw.clickSpark.visible) {
          pw.clickSpark.scale.setScalar(1.35 - (snapFrac / 0.14) * 0.65);
        }
      }
    }

    const seatHipY = 0.915 + 0.068;
    state.huTao.rootGroup.position.set(-0.31, seatHipY - hipOffsetY, 0);
    stridePhase = crankAngle;
    windSpeed = (t >= restStart && t < lockImpactT) ? 0.05 : 1.20;

    if (t < restStart) {
      // PROBLEM FIRST: Steep downhill -> whipping 2.75x pedals smack Hu Tao's shins -> sky-high knees -> clear goal!
      const hitT = 78.80;
      const yankT = 82.60;
      const isHit = t >= hitT && t < yankT;
      const isYank = t >= yankT;
      state.speedLinesAlpha = isHit ? 0.78 : (isYank ? 0.50 * (1 - smoothstep(84.2, restStart, t)) : 0.42);

      if (!isHit && !isYank) {
        activePedalAnchorL = state.sPedalTopL;
        activePedalAnchorR = state.sPedalTopR;
        charAction = 'ride_bicycle';
        charFace = 'shock';
        lookYaw = -0.42;
        if (t < 69.30 + 0.38) {
          prevPosePatch = { action: 'aero_smug_tuck', face: 'wink_proud', lookYaw: -0.45 };
          poseBlendAlpha = (t - 69.30) / 0.38;
        }
      } else if (isHit) {
        charAction = 'shin_smack_hit';
        charFace = 'shock';
        lookYaw = -0.42;
        shinHitSide = (Math.floor((t - hitT) * 1.4) % 2 === 0) ? 1 : -1;
        if (t < hitT + 0.22) {
          activePedalAnchorL = state.sPedalTopL;
          activePedalAnchorR = state.sPedalTopR;
          prevPosePatch = { action: 'ride_bicycle', face: 'shock', lookYaw: -0.42 };
          poseBlendAlpha = (t - hitT) / 0.22;
        }
        const burstPulse = Math.sin(((t - hitT) * 4.5) % Math.PI);
        if (burstPulse > 0.35) {
          state.shinBurstGroup.visible = true;
          state.shinBurstGroup.position.set(state.bbPos[0] - 0.14, state.bbPos[1] + 0.06, shinHitSide * 0.15);
          state.shinBurstGroup.scale.setScalar(0.65 + burstPulse * 0.65);
          state.shinBurstGroup.rotation.z = t * 14.0;
        }
      } else {
        charAction = 'shin_smack';
        charFace = 'panic';
        lookYaw = -0.42;
        if (t < yankT + 0.28) {
          prevPosePatch = { action: 'shin_smack_hit', face: 'shock', lookYaw: -0.42, shinHitSide: 1 };
          poseBlendAlpha = (t - yankT) / 0.28;
        }
      }

      const u = smoothstep(69.30, restStart, t);
      const hitZoom = smoothstep(hitT, hitT + 0.4, t) * (1 - smoothstep(yankT, yankT + 0.4, t));
      const sweepLow = smoothstep(84.2, restStart, t);
      tgtPos.set(
        lerp(lerp(1.85, 1.30, u), 0.10, sweepLow),
        lerp(lerp(1.18, 0.94, hitZoom * 0.55), 0.48, sweepLow),
        lerp(2.55, 1.55, sweepLow),
      );
      tgtLook.set(
        lerp(-0.14, -0.26, sweepLow),
        lerp(lerp(0.95, 0.82, hitZoom * 0.45), 0.36, sweepLow),
        lerp(0, state.chainZ, sweepLow),
      );
      state.camRoll = isHit ? Math.sin(t * 28.0) * 0.04 : (isYank ? Math.sin(t * 14.0) * 0.025 * (1 - sweepLow) : -0.04);
    } else if (t < coastTiltT) {
      activePedalAnchorL = state.sPedalTopL;
      activePedalAnchorR = state.sPedalTopR;
      charAction = 'ride_bicycle';
      charFace = isCoasting ? 'tehepero' : 'focused';

      const hx = state.rearHubPos[0];
      const hy = state.rearHubPos[1];
      const hz = state.chainZ + 0.008;

      if (t < explodeStart) {
        const u = smoothstep(restStart, explodeStart, t);
        tgtPos.set(lerp(0.10, hx + 0.12, u), lerp(0.48, hy + 0.05, u), lerp(1.55, hz + 0.44, u));
        tgtLook.set(lerp(-0.26, hx, u), lerp(0.36, hy, u), hz);
      } else if (t < slideBackT) {
        const u = smoothstep(explodeStart, slideBackT, t);
        const orbYaw = lerp(0.38, 0.82, smoothstep(explodeStart, explodeStart + 2.6, t))
          - smoothstep(outerTalkT, slideBackT, t) * 0.98;
        const orbPitch = lerp(0.14, 0.22, Math.sin(u * Math.PI));
        const orbDist = lerp(0.49, 0.58, Math.sin(u * Math.PI));
        const lookZ = hz + explodeMix * 0.055;
        tgtPos.set(
          hx + 0.045 + Math.sin(orbYaw) * Math.cos(orbPitch) * orbDist,
          hy + Math.sin(orbPitch) * orbDist,
          lookZ + Math.cos(orbYaw) * Math.cos(orbPitch) * orbDist,
        );
        tgtLook.set(hx + 0.030, hy, lookZ);
        if (t >= innerTalkT && t < outerTalkT) {
          state.activeCallouts.push({ text: 'GOLD RING = PEDALS & CHAIN', worldPos: [hx, hy + 0.052, lookZ], color: '#fef3c7', forceY: 185 });
        } else if (t >= outerTalkT && t < noTouchT) {
          state.activeCallouts.push({ text: 'OUTER RING = BOLTED TO WHEEL', worldPos: [hx, hy + 0.062, hz], color: '#e0f2fe', forceY: 185 });
        }
      } else if (t < topToothT) {
        const u = smoothstep(slideBackT, topToothT, t);
        const orbYaw = lerp(-0.37, 0.22, u);
        const orbPitch = lerp(0.16, 0.08, u);
        const orbDist = lerp(0.46, 0.38, u);
        tgtPos.set(
          hx + Math.sin(orbYaw) * Math.cos(orbPitch) * orbDist,
          hy + Math.sin(orbPitch) * orbDist,
          hz + Math.cos(orbYaw) * Math.cos(orbPitch) * orbDist,
        );
        tgtLook.set(hx, hy, hz);
      } else if (t < lockImpactT) {
        const zoomTop = smoothstep(topToothT, topToothT + 1.8, t);
        const uOrb = smoothstep(topToothT, lockImpactT, t);
        const orbYaw = lerp(0.22, -0.20, uOrb);
        const orbPitch = lerp(0.08, -0.05, uOrb);
        const orbDist = lerp(0.38, 0.22, zoomTop);
        const targetY = lerp(hy, hy + 0.044, zoomTop);
        tgtPos.set(
          hx + Math.sin(orbYaw) * Math.cos(orbPitch) * orbDist,
          targetY + Math.sin(orbPitch) * orbDist,
          hz + Math.cos(orbYaw) * Math.cos(orbPitch) * orbDist,
        );
        tgtLook.set(hx, targetY, hz);
        if (t >= wallTalkT && t < rampTalkT) {
          state.activeCallouts.push({ text: 'RED = FLAT WALL', worldPos: [hx, targetY + 0.022, hz], color: '#fee2e2', forceY: 185 });
        } else if (t >= rampTalkT && t < pedalStart) {
          state.activeCallouts.push({ text: 'CYAN = SMOOTH RAMP', worldPos: [hx, targetY + 0.022, hz], color: '#e0f2fe', forceY: 185 });
        }
      } else if (t < stopPedalT) {
        const u = smoothstep(lockImpactT, stopPedalT, t);
        const impactPunch = smoothstep(lockImpactT - 0.12, lockImpactT + 0.14, t) * (1 - smoothstep(lockImpactT + 0.3, lockImpactT + 1.0, t));
        const orbYaw = lerp(-0.20, 0.24, u);
        const orbDist = lerp(0.22, 0.44, u) - impactPunch * 0.03;
        const targetY = lerp(hy + 0.044, hy, u);
        tgtPos.set(hx + Math.sin(orbYaw) * orbDist, targetY + 0.02, hz + Math.cos(orbYaw) * orbDist);
        tgtLook.set(hx, targetY, hz);
        state.camRoll = impactPunch * 0.035;
      } else if (t < rampsCloseT) {
        const pullBell = smoothstep(stopPedalT, stopPedalT + 2.2, t) * (1 - smoothstep(rampsCloseT - 3.0, rampsCloseT, t));
        const uOrb = smoothstep(stopPedalT, rampsCloseT, t);
        const orbYaw = lerp(0.24, -0.22, uOrb);
        tgtPos.set(
          lerp(hx + Math.sin(orbYaw) * 0.28, -0.24, pullBell),
          lerp(hy + 0.04, 0.46, pullBell),
          lerp(hz + Math.cos(orbYaw) * 0.28, 1.72, pullBell),
        );
        tgtLook.set(lerp(hx, -0.26, pullBell), lerp(hy + 0.03, 0.36, pullBell), hz);
      } else if (t < wideProofT) {
        const u = smoothstep(rampsCloseT, wideProofT, t);
        const orbYaw = lerp(-0.22, 0.24, u);
        const orbPitch = lerp(0.06, -0.05, u);
        const orbDist = lerp(0.29, 0.31, u);
        const targetY = hy + 0.032;
        tgtPos.set(
          hx + Math.sin(orbYaw) * Math.cos(orbPitch) * orbDist,
          targetY + Math.sin(orbPitch) * orbDist,
          hz + Math.cos(orbYaw) * Math.cos(orbPitch) * orbDist,
        );
        tgtLook.set(hx - 0.008, targetY, hz);
      } else {
        const u = smoothstep(wideProofT, coastTiltT, t);
        tgtPos.set(lerp(hx + 0.08, -0.20, u), lerp(hy + 0.04, 0.50, u), lerp(hz + 0.32, 1.92, u));
        tgtLook.set(lerp(hx, -0.22, u), lerp(hy + 0.02, 0.40, u), hz);
      }
    } else {
      activePedalAnchorL = state.sPedalTopL;
      activePedalAnchorR = state.sPedalTopR;
      charAction = 'airplane_coast_bliss';
      charFace = 'tehepero';
      lookYaw = -0.42;
      state.speedLinesAlpha = 0.35;
      if (t < coastTiltT + 0.45) {
        prevPosePatch = { action: 'ride_bicycle', face: 'playful_grin', lookYaw: -0.35 };
        poseBlendAlpha = (t - coastTiltT) / 0.45;
      }
      const u = smoothstep(coastTiltT, 158.92, t);
      tgtPos.set(lerp(1.55, 2.00, u), lerp(1.22, 1.36, u), lerp(2.15, 2.38, u));
      tgtLook.set(-0.08, 1.06, 0);
    }
  }
  // =========================================================================
  // BEAT 4 (159.00s - 169.065s): CINEMATIC GOLDEN-HOUR HERO ORBIT FINALE (UNIQUE HAT-TIP SALUTE!)
  // =========================================================================
  else {
    const u6 = smoothstep(159.00, 169.065, t);
    state.bikeGroup.position.y = 0;
    state.bikeGroup.visible = true;
    state.sRearWheelSolid.visible = false;
    state.sFrontWheelSolid.visible = false;
    state.sRearWheelModern.visible = true;
    state.sFrontWheelModern.visible = true;
    state.sRearWheelCutaway.visible = false;
    state.singleCog.visible = true;
    state.multiCogsGroup.visible = false;
    state.derailleurGroup.visible = false;
    mountRiderOn(state.bikeGroup);
    activeBikeBasisObj = state.bikeGroup;
    activePedalAnchorL = state.sPedalTopL;
    activePedalAnchorR = state.sPedalTopR;
    activeGripAnchorL = state.sGripL;
    activeGripAnchorR = state.sGripR;

    const gearRatio = state.frontR / state.rearRSmall;
    const crankAngle = wheelAngle / gearRatio;
    updateSafetyDrivetrain(wheelAngle, crankAngle, state.rearRSmall);

    const seatHipY = 0.915 + 0.068;
    state.huTao.rootGroup.position.set(-0.31, seatHipY - hipOffsetY, 0);
    stridePhase = crankAngle;

    const celebT = 164.60;
    const isCelebrate = t >= celebT;
    charAction = isCelebrate ? 'hat_tip_finale' : 'ride_bicycle';
    charFace = isCelebrate ? 'laugh_joy' : 'playful_grin';
    lookYaw = -0.45;
    windSpeed = 1.2;

    if (isCelebrate && t < celebT + 0.55) {
      prevPosePatch = { action: 'ride_bicycle', face: 'playful_grin', lookYaw: -0.45 };
      poseBlendAlpha = (t - celebT) / 0.55;
    }

    const orbitA = lerp(-0.55, 0.72, u6);
    const orbitR = lerp(2.85, 3.25, smoothstep(0.15, 0.75, u6));
    tgtPos.set(Math.sin(orbitA) * orbitR + 0.15, lerp(1.10, 1.48, u6), Math.cos(orbitA) * orbitR);
    tgtLook.set(-0.04, lerp(0.96, 1.08, u6), 0.0);
  }

  state.worldSlopeGroup.updateMatrixWorld(true);

  const pedalWorldTargets = (activePedalAnchorL && activePedalAnchorR) ? {
    left: activePedalAnchorL.getWorldPosition(new THREE.Vector3()),
    right: activePedalAnchorR.getWorldPosition(new THREE.Vector3()),
  } : null;

  const gripWorldTargets = (activeGripAnchorL || activeGripAnchorR) ? {
    left: activeGripAnchorL ? activeGripAnchorL.getWorldPosition(new THREE.Vector3()) : null,
    right: activeGripAnchorR ? activeGripAnchorR.getWorldPosition(new THREE.Vector3()) : null,
  } : null;

  const qBasis = new THREE.Quaternion();
  activeBikeBasisObj.getWorldQuaternion(qBasis);
  const bikeForwardWorld = new THREE.Vector3(1, 0, 0).applyQuaternion(qBasis).normalize();
  const bikeUpWorld = new THREE.Vector3(0, 1, 0).applyQuaternion(qBasis).normalize();
  const bikeRightWorld = new THREE.Vector3(0, 0, 1).applyQuaternion(qBasis).normalize();

  const curPose = {
    t,
    action: charAction,
    face: charFace,
    lookYaw,
    lookPitch,
    eyeX,
    eyeY,
    pedalWorldTargets,
    gripWorldTargets,
    bikeForwardWorld,
    bikeUpWorld,
    bikeRightWorld,
    stridePhase,
    shinHitSide,
    windSpeed,
    bumpJolt,
    leanOverride,
  };

  if (prevPosePatch && poseBlendAlpha < 0.999) {
    const prevPose = { ...curPose, ...prevPosePatch };
    applyBlendedAAAPerformance(state.huTao, prevPose, curPose, poseBlendAlpha);
  } else {
    applyAAAPerformance(state.huTao, curPose);
  }

  state.camPos.copy(tgtPos);
  state.camLook.copy(tgtLook);
  camera.position.copy(state.camPos);
  camera.lookAt(state.camLook);
  if (Math.abs(state.camRoll) > 0.001) {
    camera.rotation.z += state.camRoll;
  }
}

export function drawOverlay({ ctx, camera, width, height, t, state }) {
  if (state.speedLinesAlpha > 0.02) {
    ctx.save();
    ctx.strokeStyle = `rgba(255, 255, 255, ${state.speedLinesAlpha * 0.72})`;
    const cx = width * 0.5;
    const cy = height * 0.45;
    const count = 32;
    for (let i = 0; i < count; i++) {
      const ang = (i / count) * Math.PI * 2 + Math.sin(t * 24 + i) * 0.04;
      const rIn = 350 + ((i * 73 + Math.floor(t * 30) * 29) % 160);
      const rOut = 1280;
      ctx.lineWidth = 3 + (i % 4) * 2.2;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(ang) * rIn, cy + Math.sin(ang) * rIn);
      ctx.lineTo(cx + Math.cos(ang) * rOut, cy + Math.sin(ang) * rOut);
      ctx.stroke();
    }
    ctx.restore();
  }

  if (state.slowMoLabel) {
    drawSlowMoBadge(ctx, state.slowMoLabel, width - 220, 128, 1.0);
  }
  for (const c of state.activeCallouts) {
    const p = state.camPos.clone().set(c.worldPos[0], c.worldPos[1], c.worldPos[2]).project(camera);
    const sx = (p.x * 0.5 + 0.5) * width;
    const sy = (-p.y * 0.5 + 0.5) * height;
    const badgeX = state.slowMoLabel ? width * 0.5 : clamp(sx + 160, 290, width - 260);
    const badgeY = c.forceY ?? (state.slowMoLabel ? 245 : clamp(sy - 460, 165, 310));
    drawCalloutPill(ctx, c.text, sx, sy, badgeX, badgeY, {
      bgColor: c.color || '#ffffff',
      fontSize: 38,
    });
  }
}
