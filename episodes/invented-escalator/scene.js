import { loadAAACharacter, loadBVHClip, loadVRMAClip, applyAAAPerformance, applyBlendedAAAPerformance } from '../../renderer/engine/mmd-character.js';
import { drawCalloutPill } from '../../renderer/engine/hud-overlay.js';

function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
function lerp(a, b, t) { return a + (b - a) * clamp(t, 0, 1); }
function smoothstep(a, b, x) {
  const t = clamp((x - a) / Math.max(1e-5, b - a), 0, 1);
  return t * t * (3 - 2 * t);
}

/**
 * Strictly monotonic closed-form piecewise time integrator across pause / slow-mo windows
 * with smooth linear velocity ramps so every coupled mechanism stays 1:1 locked with zero jumps.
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

function makeAnchor(THREE, x, y, z) {
  const o = new THREE.Object3D();
  o.position.set(x, y, z);
  return o;
}

function buildToothedGear(THREE, teeth, pitchR, thickness, boreR, mat) {
  const pitch = (Math.PI * 2 * pitchR) / teeth;
  const addendum = Math.min(pitch * 0.28, pitchR * 0.14);
  const dedendum = Math.min(pitch * 0.30, pitchR * 0.15);
  const outerR = pitchR + addendum;
  const rootR = Math.max(boreR + 0.015, pitchR - dedendum);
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
  if (boreR > 0.004) {
    const hole = new THREE.Path();
    hole.absarc(0, 0, boreR, 0, Math.PI * 2, true);
    shape.holes.push(hole);
  }
  if (rootR > 0.14) {
    for (let k = 0; k < 6; k++) {
      const ca = (k / 6) * Math.PI * 2;
      const hole = new THREE.Path();
      const midR = (boreR + rootR) * 0.56;
      hole.absarc(Math.cos(ca) * midR, Math.sin(ca) * midR, (rootR - boreR) * 0.19, 0, Math.PI * 2, true);
      shape.holes.push(hole);
    }
  }
  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: thickness,
    bevelEnabled: true,
    bevelThickness: 0.002,
    bevelSize: 0.0015,
    bevelSegments: 1,
  });
  geo.translate(0, 0, -thickness / 2);
  const mesh = new THREE.Mesh(geo, mat);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

/**
 * Exact closed-loop C1-continuous escalator Gold Chain Track & Cyan Offset Guide Track.
 */
function buildEscalatorLoopSpec() {
  const THETA = Math.PI / 6;
  const COS_T = Math.cos(THETA);
  const SIN_T = Math.sin(THETA);
  const STEP_PITCH = 0.400;
  const WHEELBASE = 0.400;
  const LINKS_PER_STEP = 3;
  const CHAIN_PITCH = STEP_PITCH / LINKS_PER_STEP;
  const SPROCKET_TEETH = 16;
  const R_SP = (SPROCKET_TEETH * CHAIN_PITCH) / (2 * Math.PI);
  const R_FILLET = 1.60;
  const L_ARC = R_FILLET * THETA;
  const L_SLOPE = 4.00;
  const Y_AXLE_OFF = 0.140;

  const TWO_ARCS_TOP = 2 * L_ARC + L_SLOPE;
  const TWO_SEMIS = 2 * Math.PI * R_SP;
  const N_STEPS = 42;
  const L_TOTAL = N_STEPS * STEP_PITCH;
  const L_FLATS_TOTAL = (L_TOTAL - TWO_SEMIS) * 0.5 - TWO_ARCS_TOP;
  const L_BOT_FLAT = L_FLATS_TOTAL * 0.44;
  const L_TOP_FLAT = L_FLATS_TOTAL * 0.56;

  const X0 = -3.40;
  const Y_BOT = -Y_AXLE_OFF;
  const X_BOT_END = X0 + L_BOT_FLAT;
  const C_BOT_X = X_BOT_END;
  const C_BOT_Y = Y_BOT + R_FILLET;
  const X_SLOPE_START = C_BOT_X + R_FILLET * SIN_T;
  const Y_SLOPE_START = C_BOT_Y - R_FILLET * COS_T;
  const X_SLOPE_END = X_SLOPE_START + L_SLOPE * COS_T;
  const Y_SLOPE_END = Y_SLOPE_START + L_SLOPE * SIN_T;
  const C_TOP_X = X_SLOPE_END + R_FILLET * SIN_T;
  const C_TOP_Y = Y_SLOPE_END - R_FILLET * COS_T;
  const X_TOP_START = C_TOP_X;
  const Y_TOP = C_TOP_Y + R_FILLET;
  const H_FLOOR = Y_TOP + Y_AXLE_OFF;

  const X_TOP_SP = X_TOP_START + L_TOP_FLAT;
  const TOP_SP_CX = X_TOP_SP;
  const TOP_SP_CY = Y_TOP - R_SP;
  const BOT_SP_CX = X0;
  const BOT_SP_CY = Y_BOT - R_SP;
  const DY_RET = -2 * R_SP;

  const s0 = 0;
  const s1 = s0 + L_BOT_FLAT;
  const s2 = s1 + L_ARC;
  const s3 = s2 + L_SLOPE;
  const s4 = s3 + L_ARC;
  const s5 = s4 + L_TOP_FLAT;
  const s6 = s5 + Math.PI * R_SP;
  const s7 = s6 + L_TOP_FLAT;
  const s8 = s7 + L_ARC;
  const s9 = s8 + L_SLOPE;
  const s10 = s9 + L_ARC;
  const s11 = s10 + L_BOT_FLAT;
  const s12 = s11 + Math.PI * R_SP;

  function sampleGold(rawS) {
    const s = ((rawS % L_TOTAL) + L_TOTAL) % L_TOTAL;
    let x, y, tx, ty;
    let phi = 0;
    let zone = 'top_run';

    if (s < s1) {
      const d = s - s0;
      x = X0 + d; y = Y_BOT; tx = 1; ty = 0;
      zone = 'bot_flat';
    } else if (s < s2) {
      const a = (s - s1) / R_FILLET;
      x = C_BOT_X + R_FILLET * Math.sin(a);
      y = C_BOT_Y - R_FILLET * Math.cos(a);
      tx = Math.cos(a); ty = Math.sin(a);
      zone = 'bot_curve';
    } else if (s < s3) {
      const d = s - s2;
      x = X_SLOPE_START + d * COS_T;
      y = Y_SLOPE_START + d * SIN_T;
      tx = COS_T; ty = SIN_T;
      zone = 'slope';
    } else if (s < s4) {
      const a = THETA - (s - s3) / R_FILLET;
      x = C_TOP_X - R_FILLET * Math.sin(a);
      y = C_TOP_Y + R_FILLET * Math.cos(a);
      tx = Math.cos(a); ty = Math.sin(a);
      zone = 'top_curve';
    } else if (s < s5) {
      const d = s - s4;
      x = X_TOP_START + d; y = Y_TOP; tx = 1; ty = 0;
      zone = 'top_flat';
    } else if (s < s6) {
      const u = (s - s5) / (Math.PI * R_SP);
      const ang = Math.PI * 0.5 - u * Math.PI;
      x = TOP_SP_CX + R_SP * Math.cos(ang);
      y = TOP_SP_CY + R_SP * Math.sin(ang);
      tx = Math.sin(ang); ty = -Math.cos(ang);
      phi = -Math.PI * smoothstep(0.06, 0.94, u);
      zone = 'top_sprocket';
    } else if (s < s7) {
      const d = s - s6;
      x = X_TOP_SP - d; y = Y_TOP + DY_RET; tx = -1; ty = 0;
      phi = -Math.PI;
      zone = 'ret_top_flat';
    } else if (s < s8) {
      const a = (s - s7) / R_FILLET;
      x = C_TOP_X - R_FILLET * Math.sin(a);
      y = C_TOP_Y + R_FILLET * Math.cos(a) + DY_RET;
      tx = -Math.cos(a); ty = -Math.sin(a);
      phi = -Math.PI;
      zone = 'ret_top_curve';
    } else if (s < s9) {
      const d = s - s8;
      x = X_SLOPE_END - d * COS_T;
      y = Y_SLOPE_END - d * SIN_T + DY_RET;
      tx = -COS_T; ty = -SIN_T;
      phi = -Math.PI;
      zone = 'ret_slope';
    } else if (s < s10) {
      const a = THETA - (s - s9) / R_FILLET;
      x = C_BOT_X + R_FILLET * Math.sin(a);
      y = C_BOT_Y - R_FILLET * Math.cos(a) + DY_RET;
      tx = -Math.cos(a); ty = -Math.sin(a);
      phi = -Math.PI;
      zone = 'ret_bot_curve';
    } else if (s < s11) {
      const d = s - s10;
      x = X_BOT_END - d; y = Y_BOT + DY_RET; tx = -1; ty = 0;
      phi = -Math.PI;
      zone = 'ret_bot_flat';
    } else {
      const u = (s - s11) / (Math.PI * R_SP);
      const ang = -Math.PI * 0.5 - u * Math.PI;
      x = BOT_SP_CX + R_SP * Math.cos(ang);
      y = BOT_SP_CY + R_SP * Math.sin(ang);
      tx = Math.sin(ang); ty = -Math.cos(ang);
      phi = -Math.PI - Math.PI * smoothstep(0.06, 0.94, u);
      zone = 'bot_sprocket';
    }

    const cx = x + WHEELBASE * Math.cos(phi);
    const cy = y + WHEELBASE * Math.sin(phi);
    return { x, y, tx, ty, cx, cy, phi, zone, s };
  }

  const X_COMB = X_TOP_SP - 0.08;
  return {
    THETA, COS_T, SIN_T, STEP_PITCH, WHEELBASE, LINKS_PER_STEP, CHAIN_PITCH,
    SPROCKET_TEETH, R_SP, R_FILLET, L_ARC, L_SLOPE, Y_AXLE_OFF,
    N_STEPS, L_TOTAL, L_BOT_FLAT, L_TOP_FLAT,
    X0, Y_BOT, X_BOT_END, X_SLOPE_START, Y_SLOPE_START, X_SLOPE_END, Y_SLOPE_END,
    X_TOP_START, Y_TOP, H_FLOOR, X_TOP_SP, TOP_SP_CX, TOP_SP_CY, BOT_SP_CX, BOT_SP_CY,
    X_COMB, s0, s1, s2, s3, s4, s5, s6, s7, s8, s9, s10, s11, s12,
    sampleGold,
  };
}

function buildClosedRailMesh(THREE, pts2D, zPos, halfW, halfH, mat) {
  const n = pts2D.length;
  const positions = [];
  const normals = [];
  const indices = [];
  const profile = [
    [-halfH, -halfW],
    [halfH, -halfW],
    [halfH, halfW],
    [-halfH, halfW],
  ];
  for (let i = 0; i <= n; i++) {
    const pPrev = pts2D[(i - 1 + n) % n];
    const pCur = pts2D[i % n];
    const pNext = pts2D[(i + 1) % n];
    const tx = pNext.x - pPrev.x;
    const ty = pNext.y - pPrev.y;
    const len = Math.hypot(tx, ty) || 1;
    const nx = -ty / len;
    const ny = tx / len;
    for (let k = 0; k < 4; k++) {
      const offN = profile[k][0];
      const offZ = profile[k][1];
      positions.push(pCur.x + nx * offN, pCur.y + ny * offN, zPos + offZ);
      const ln = Math.hypot(nx * offN, ny * offN, offZ) || 1;
      normals.push((nx * offN) / ln, (ny * offN) / ln, offZ / ln);
    }
  }
  for (let i = 0; i < n; i++) {
    const base = i * 4;
    const next = (i + 1) * 4;
    for (let k = 0; k < 4; k++) {
      const k2 = (k + 1) % 4;
      indices.push(base + k, next + k, next + k2);
      indices.push(base + k, next + k2, base + k2);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  const mesh = new THREE.Mesh(geo, mat);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

function buildEscalatorStep(THREE, mats, isHero = false) {
  const g = new THREE.Group();
  const W = 0.396;
  const Z_FULL = 0.90;
  const CLEAT_COUNT = 16;
  const CLEAT_STEP_Z = 0.052;
  const Z_START = -((CLEAT_COUNT - 1) * CLEAT_STEP_Z) * 0.5;

  const treadBaseMat = isHero ? mats.heroStepMetal : mats.stepMetal;
  const cleatMat = isHero ? mats.heroCleat : mats.stepCleat;
  const riserMat = isHero ? mats.heroRiser : mats.stepRiser;
  const yokeMat = isHero ? mats.heroYoke : mats.darkSteel;

  const deck = new THREE.Mesh(new THREE.BoxGeometry(W, 0.022, Z_FULL), treadBaseMat);
  deck.position.set(W * 0.5, -0.025, 0);
  deck.castShadow = true;
  deck.receiveShadow = true;
  g.add(deck);

  // Side safety yellow borders sit strictly OUTSIDE the 15 inner comb grooves (|z| in [0.420, 0.450])
  const ySideGeo = new THREE.BoxGeometry(W - 0.004, 0.014, 0.030);
  const yL = new THREE.Mesh(ySideGeo, mats.safetyYellow);
  yL.position.set(W * 0.5, -0.007, -Z_FULL * 0.5 + 0.015);
  const yR = new THREE.Mesh(ySideGeo, mats.safetyYellow);
  yR.position.set(W * 0.5, -0.007, Z_FULL * 0.5 - 0.015);
  g.add(yL, yR);

  // 16 parallel cleats with GROOVED yellow rear tips (ZERO solid cross-bar -> 100% open grooves so stationary comb teeth NEVER clip!)
  const cleatGeo = new THREE.BoxGeometry(W - 0.032, 0.014, 0.020);
  const yTipGeo = new THREE.BoxGeometry(0.022, 0.0142, 0.020);
  const cleatsGroup = new THREE.Group();
  for (let i = 0; i < CLEAT_COUNT; i++) {
    const zc = Z_START + i * CLEAT_STEP_Z;
    const c = new THREE.Mesh(cleatGeo, cleatMat);
    c.position.set(W * 0.5 - 0.014, -0.007, zc);
    const yt = new THREE.Mesh(yTipGeo, mats.safetyYellow);
    yt.position.set(W - 0.014, -0.0069, zc);
    cleatsGroup.add(c, yt);
  }
  g.add(cleatsGroup);

  const smoothCover = new THREE.Mesh(new THREE.BoxGeometry(W - 0.01, 0.0145, Z_FULL - 0.072), mats.brushedSteel);
  smoothCover.position.set(W * 0.5, -0.0072, 0);
  smoothCover.visible = false;
  g.add(smoothCover);

  const riserShape = new THREE.Shape();
  riserShape.moveTo(0.0, -0.014);
  riserShape.quadraticCurveTo(0.018, -0.11, 0.056, -0.202);
  riserShape.lineTo(0.078, -0.202);
  riserShape.quadraticCurveTo(0.038, -0.11, 0.022, -0.014);
  riserShape.closePath();
  const riserGeo = new THREE.ExtrudeGeometry(riserShape, { depth: Z_FULL - 0.02, bevelEnabled: false });
  riserGeo.translate(0, 0, -(Z_FULL - 0.02) * 0.5);
  const riserMesh = new THREE.Mesh(riserGeo, riserMat);
  riserMesh.castShadow = true;
  g.add(riserMesh);

  const yokeShape = new THREE.Shape();
  yokeShape.moveTo(0.0, -0.030);
  yokeShape.lineTo(0.396, -0.030);
  yokeShape.lineTo(0.415, -0.155);
  yokeShape.lineTo(0.365, -0.155);
  yokeShape.lineTo(0.280, -0.065);
  yokeShape.lineTo(0.095, -0.065);
  yokeShape.lineTo(0.028, -0.155);
  yokeShape.lineTo(-0.020, -0.155);
  yokeShape.closePath();
  const yokeGeo = new THREE.ExtrudeGeometry(yokeShape, { depth: 0.018, bevelEnabled: false });
  yokeGeo.translate(0, 0, -0.009);
  for (const sgn of [-1, 1]) {
    const yk = new THREE.Mesh(yokeGeo, yokeMat);
    yk.position.set(0, 0, sgn * 0.435);
    g.add(yk);
  }

  const goldAxle = new THREE.Mesh(new THREE.CylinderGeometry(0.013, 0.013, 1.07, 12), mats.chrome);
  goldAxle.rotation.x = Math.PI / 2;
  goldAxle.position.set(0.000, -0.140, 0);
  g.add(goldAxle);

  const wheelGeo = new THREE.CylinderGeometry(0.040, 0.040, 0.028, 18);
  wheelGeo.rotateX(Math.PI / 2);
  const hubGeo = new THREE.CylinderGeometry(0.017, 0.017, 0.034, 12);
  hubGeo.rotateX(Math.PI / 2);
  const spokeStripeGeo = new THREE.BoxGeometry(0.068, 0.010, 0.031);

  const goldWheels = [];
  for (const sgn of [-1, 1]) {
    const wg = new THREE.Group();
    wg.position.set(0.000, -0.140, sgn * 0.500);
    wg.add(new THREE.Mesh(wheelGeo, isHero ? mats.goldWheelBright : mats.goldWheel));
    wg.add(new THREE.Mesh(hubGeo, mats.chrome));
    wg.add(new THREE.Mesh(spokeStripeGeo, mats.darkSteel));
    g.add(wg);
    goldWheels.push(wg);
  }

  const cyanAxle = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.86, 12), mats.chrome);
  cyanAxle.rotation.x = Math.PI / 2;
  cyanAxle.position.set(0.400, -0.140, 0);
  g.add(cyanAxle);

  const cyanWheels = [];
  for (const sgn of [-1, 1]) {
    const wg = new THREE.Group();
    wg.position.set(0.400, -0.140, sgn * 0.400);
    wg.add(new THREE.Mesh(wheelGeo, isHero ? mats.cyanWheelBright : mats.cyanWheel));
    wg.add(new THREE.Mesh(hubGeo, mats.chrome));
    wg.add(new THREE.Mesh(spokeStripeGeo, mats.darkSteel));
    g.add(wg);
    cyanWheels.push(wg);
  }

  const footAnchorL = makeAnchor(THREE, 0.21, 0.000, -0.115);
  const footAnchorR = makeAnchor(THREE, 0.21, 0.000, 0.115);
  g.add(footAnchorL, footAnchorR);

  g.userData = { cleatsGroup, smoothCover, goldWheels, cyanWheels, footAnchorL, footAnchorR };
  return g;
}

function buildHollowChainLink(THREE, pitch, mats) {
  const g = new THREE.Group();
  const plateGeo = new THREE.BoxGeometry(pitch * 0.88, 0.030, 0.006);
  const pF = new THREE.Mesh(plateGeo, mats.chainPlate);
  pF.position.set(0, 0, 0.014);
  const pB = new THREE.Mesh(plateGeo, mats.chainPlate);
  pB.position.set(0, 0, -0.014);
  const pin = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.034, 10), mats.chrome);
  pin.rotation.x = Math.PI / 2;
  pin.position.set(-pitch * 0.44, 0, 0);
  g.add(pF, pB, pin);
  return g;
}

function buildHandrailLoopSpec(spec) {
  const H_RAIL = 0.96;
  const R_NEWEL = 0.16;
  const pts = [];
  const X_B0 = spec.X0 - 0.05;
  const X_B1 = spec.X_BOT_END - 0.05;
  const Y_B = H_RAIL;
  const X_T0 = spec.X_TOP_START + 0.05;
  const X_T1 = spec.X_TOP_SP + 0.24;
  const Y_T = spec.H_FLOOR + H_RAIL;

  const addLine = (x1, y1, x2, y2, n = 12) => {
    for (let i = 0; i < n; i++) {
      const u = i / n;
      pts.push({ x: lerp(x1, x2, u), y: lerp(y1, y2, u) });
    }
  };
  const addArc = (cx, cy, r, a0, a1, n = 14) => {
    for (let i = 0; i < n; i++) {
      const a = lerp(a0, a1, i / n);
      pts.push({ x: cx + r * Math.cos(a), y: cy + r * Math.sin(a) });
    }
  };

  addLine(X_B0, Y_B, X_B1, Y_B, 14);
  const rFil = 1.10;
  const cbx = X_B1;
  const cby = Y_B + rFil;
  addArc(cbx, cby, rFil, -Math.PI * 0.5, -Math.PI * 0.5 + spec.THETA, 14);
  const sx0 = cbx + rFil * spec.SIN_T;
  const sy0 = cby - rFil * spec.COS_T;
  const ctx = X_T0;
  const cty = Y_T - rFil;
  const sx1 = ctx - rFil * spec.SIN_T;
  const sy1 = cty + rFil * spec.COS_T;
  addLine(sx0, sy0, sx1, sy1, 24);
  addArc(ctx, cty, rFil, Math.PI * 0.5 + spec.THETA, Math.PI * 0.5, 14);
  addLine(X_T0, Y_T, X_T1, Y_T, 16);

  addArc(X_T1, Y_T - R_NEWEL, R_NEWEL, Math.PI * 0.5, -Math.PI * 0.5, 14);
  const topDropY = spec.H_FLOOR - 0.34;
  addLine(X_T1, Y_T - 2 * R_NEWEL, X_T1 - 0.22, topDropY, 10);

  const dyRet = -H_RAIL - 0.34;
  addLine(X_T1 - 0.22, topDropY, X_T0, Y_T + dyRet, 12);
  addArc(ctx, cty + dyRet, rFil, Math.PI * 0.5, Math.PI * 0.5 + spec.THETA, 12);
  addLine(sx1, sy1 + dyRet, sx0, sy0 + dyRet, 20);
  addArc(cbx, cby + dyRet, rFil, -Math.PI * 0.5 + spec.THETA, -Math.PI * 0.5, 12);
  const botDropY = -0.34;
  addLine(X_B1, Y_B + dyRet, X_B0 + 0.22, botDropY, 12);
  addLine(X_B0 + 0.22, botDropY, X_B0, Y_B - 2 * R_NEWEL, 10);
  addArc(X_B0, Y_B - R_NEWEL, R_NEWEL, -Math.PI * 0.5, -Math.PI * 1.5, 14);

  const cum = [0];
  for (let i = 0; i < pts.length; i++) {
    const a = pts[i], b = pts[(i + 1) % pts.length];
    cum.push(cum[i] + Math.hypot(b.x - a.x, b.y - a.y));
  }
  const totalLen = cum[pts.length];

  function sample(rawS) {
    const s = ((rawS % totalLen) + totalLen) % totalLen;
    let lo = 0, hi = pts.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (cum[mid] <= s) lo = mid; else hi = mid - 1;
    }
    const a = pts[lo], b = pts[(lo + 1) % pts.length];
    const seg = Math.max(1e-6, cum[lo + 1] - cum[lo]);
    const u = (s - cum[lo]) / seg;
    return { x: lerp(a.x, b.x, u), y: lerp(a.y, b.y, u), tx: (b.x - a.x) / seg, ty: (b.y - a.y) / seg };
  }

  return { pts, totalLen, sample, X_B0, X_B1, X_T0, X_T1, Y_B, Y_T, R_NEWEL };
}

/**
 * Rich, warm architectural honey-marble & slate-terrazzo shopping mall tile texture (ZERO sterile white!)
 */
function makeVibrantMallTileTexture(THREE) {
  const c = document.createElement('canvas');
  c.width = 512; c.height = 512;
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#334155';
  ctx.fillRect(0, 0, 512, 512);
  const step = 128;
  for (let y = 0; y < 512; y += step) {
    for (let x = 0; x < 512; x += step) {
      const alt = ((x / step) + (y / step)) % 2 === 0;
      ctx.fillStyle = alt ? '#c9a271' : '#ab814e';
      ctx.fillRect(x + 4, y + 4, step - 8, step - 8);
      // Decorative dark slate diamond corner inlay
      ctx.fillStyle = '#1e293b';
      ctx.beginPath();
      ctx.moveTo(x, y - 16); ctx.lineTo(x + 16, y); ctx.lineTo(x, y + 16); ctx.lineTo(x - 16, y);
      ctx.closePath();
      ctx.fill();
    }
  }
  ctx.strokeStyle = '#75532c';
  ctx.lineWidth = 4;
  for (let i = 0; i <= 512; i += step) {
    ctx.beginPath(); ctx.moveTo(i, 0); ctx.lineTo(i, 512); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(0, i); ctx.lineTo(512, i); ctx.stroke();
  }
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(16, 12);
  return tex;
}

/**
 * Crisp illuminated mall storefront sign texture (Easter eggs!)
 */
function makeShopSignTexture(THREE, title, subtitle, bgColor, textColor, accentColor) {
  const c = document.createElement('canvas');
  c.width = 512; c.height = 160;
  const ctx = c.getContext('2d');
  ctx.fillStyle = bgColor;
  ctx.fillRect(0, 0, 512, 160);
  ctx.strokeStyle = accentColor;
  ctx.lineWidth = 10;
  ctx.strokeRect(8, 8, 496, 144);
  ctx.fillStyle = textColor;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.font = '900 44px "Montserrat", "DejaVu Sans", sans-serif';
  ctx.fillText(title, 256, 66);
  ctx.fillStyle = accentColor;
  ctx.font = '700 22px "Montserrat", "DejaVu Sans", sans-serif';
  ctx.fillText(subtitle, 256, 118);
  const tex = new THREE.CanvasTexture(c);
  tex.needsUpdate = true;
  return tex;
}

function makeRubberBeltTexture(THREE) {
  const c = document.createElement('canvas');
  c.width = 256; c.height = 256;
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#1b2028';
  ctx.fillRect(0, 0, 256, 256);
  for (let x = 0; x < 256; x += 32) {
    ctx.fillStyle = '#334155';
    ctx.fillRect(x, 0, 10, 256);
    ctx.fillStyle = '#facc15';
    ctx.fillRect(x + 2, 10, 6, 26);
    ctx.fillRect(x + 2, 220, 6, 26);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(10, 1);
  return tex;
}

function makeCautionSignTexture(THREE) {
  const c = document.createElement('canvas');
  c.width = 256; c.height = 384;
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#facc15';
  ctx.fillRect(0, 0, 256, 384);
  ctx.strokeStyle = '#111827';
  ctx.lineWidth = 12;
  ctx.strokeRect(12, 12, 232, 360);
  // Warning triangle
  ctx.beginPath();
  ctx.moveTo(128, 48); ctx.lineTo(200, 168); ctx.lineTo(56, 168);
  ctx.closePath();
  ctx.fillStyle = '#fef08a';
  ctx.fill();
  ctx.lineWidth = 10;
  ctx.stroke();
  ctx.fillStyle = '#111827';
  ctx.font = '900 72px "Montserrat", sans-serif';
  ctx.textAlign = 'center';
  ctx.fillText('!', 128, 152);
  ctx.font = '900 32px "Montserrat", sans-serif';
  ctx.fillText('CAUTION', 128, 224);
  ctx.font = '800 28px "Montserrat", sans-serif';
  ctx.fillText('SLIPPERY', 128, 270);
  ctx.font = '700 22px "Montserrat", sans-serif';
  ctx.fillStyle = '#991b1b';
  ctx.fillText('(OBVIOUSLY)', 128, 316);
  const tex = new THREE.CanvasTexture(c);
  tex.needsUpdate = true;
  return tex;
}

/**
 * Sleek, realistic architectural indoor palm planter (modern stone box + curved woody trunks + sculpted palm fronds — ZERO low-poly blob spheres!)
 */
function buildArchitecturalMallPalm(THREE, scale, mats) {
  const g = new THREE.Group();
  // Chamfered architectural terrazzo stone planter box
  const planter = new THREE.Mesh(new THREE.BoxGeometry(0.76 * scale, 0.56 * scale, 0.76 * scale), mats.mallColumn);
  planter.position.y = 0.28 * scale;
  planter.castShadow = true;
  planter.receiveShadow = true;
  const rim = new THREE.Mesh(new THREE.BoxGeometry(0.84 * scale, 0.06 * scale, 0.84 * scale), mats.brushedSteel);
  rim.position.y = 0.55 * scale;
  const soil = new THREE.Mesh(new THREE.BoxGeometry(0.68 * scale, 0.04 * scale, 0.68 * scale), mats.treeBark);
  soil.position.y = 0.53 * scale;
  g.add(planter, rim, soil);

  // Tapered curved frond blade geometry shared across palm leaves
  const frondShape = new THREE.Shape();
  frondShape.moveTo(0, 0);
  frondShape.quadraticCurveTo(0.11 * scale, 0.45 * scale, 0.05 * scale, 0.92 * scale);
  frondShape.lineTo(0, 1.06 * scale);
  frondShape.lineTo(-0.05 * scale, 0.92 * scale);
  frondShape.quadraticCurveTo(-0.11 * scale, 0.45 * scale, 0, 0);
  const frondGeo = new THREE.ShapeGeometry(frondShape, 6);
  // Gently arch each palm frond downward along its length
  const pos = frondGeo.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const py = pos.getY(i);
    const u = py / (1.06 * scale);
    pos.setZ(i, -u * u * 0.34 * scale);
  }
  frondGeo.computeVertexNormals();

  // 3 graceful multi-height woody stems inside the planter
  const stems = [
    { x: 0.0, z: 0.0, h: 1.55, tiltX: 0.06, tiltZ: -0.05, r: 0.048 },
    { x: -0.14, z: 0.10, h: 1.18, tiltX: 0.14, tiltZ: 0.16, r: 0.036 },
    { x: 0.15, z: -0.09, h: 1.28, tiltX: -0.12, tiltZ: -0.14, r: 0.038 },
  ];
  for (let si = 0; si < stems.length; si++) {
    const st = stems[si];
    const sg = new THREE.Group();
    sg.position.set(st.x * scale, 0.52 * scale, st.z * scale);
    sg.rotation.set(st.tiltX, 0, st.tiltZ);
    const trunk = new THREE.Mesh(
      new THREE.CylinderGeometry(st.r * 0.72 * scale, st.r * scale, st.h * scale, 10),
      mats.treeBark
    );
    trunk.position.y = st.h * 0.5 * scale;
    trunk.castShadow = true;
    sg.add(trunk);

    // 2 tiers of fanned sculpted palm fronds at the crown
    const nFronds = si === 0 ? 9 : 7;
    for (let fi = 0; fi < nFronds; fi++) {
      const a = (fi / nFronds) * Math.PI * 2 + si * 0.7;
      const tier = fi % 2;
      const fg = new THREE.Group();
      fg.position.y = (st.h - 0.04 - tier * 0.08) * scale;
      fg.rotation.y = a;
      const leaf = new THREE.Mesh(frondGeo, tier === 0 ? mats.ficusGreen : mats.ficusBright);
      leaf.rotation.x = 0.58 + tier * 0.36;
      leaf.scale.setScalar(si === 0 ? (1.0 - tier * 0.14) : 0.78);
      leaf.castShadow = true;
      fg.add(leaf);
      sg.add(fg);
    }
    g.add(sg);
  }
  return g;
}

/**
 * Realistic architectural slatted wood & dark steel mall bench with backrest and armrests
 */
function buildSlattedMallBench(THREE, mats) {
  const g = new THREE.Group();
  // 4 horizontal wooden seat slats
  for (let i = 0; i < 4; i++) {
    const slat = new THREE.Mesh(new THREE.BoxGeometry(1.66, 0.032, 0.095), mats.mallWood);
    slat.position.set(0, 0.43, -0.165 + i * 0.11);
    slat.castShadow = true;
    slat.receiveShadow = true;
    g.add(slat);
  }
  // 3 tilted backrest wooden slats
  for (let i = 0; i < 3; i++) {
    const back = new THREE.Mesh(new THREE.BoxGeometry(1.66, 0.085, 0.028), mats.mallWood);
    back.position.set(0, 0.57 + i * 0.11, -0.23 - i * 0.025);
    back.rotation.x = -0.20;
    back.castShadow = true;
    g.add(back);
  }
  // Steel leg frames, backrest struts & armrests bolted to terrazzo floor
  for (const bx of [-0.68, 0.0, 0.68]) {
    const legF = new THREE.Mesh(new THREE.BoxGeometry(0.045, 0.43, 0.045), mats.darkSteel);
    legF.position.set(bx, 0.215, 0.16);
    const legB = new THREE.Mesh(new THREE.BoxGeometry(0.045, 0.43, 0.045), mats.darkSteel);
    legB.position.set(bx, 0.215, -0.18);
    const crossbar = new THREE.Mesh(new THREE.BoxGeometry(0.045, 0.045, 0.40), mats.darkSteel);
    crossbar.position.set(bx, 0.40, -0.01);
    const footPad = new THREE.Mesh(new THREE.BoxGeometry(0.09, 0.016, 0.44), mats.darkSteel);
    footPad.position.set(bx, 0.008, -0.01);
    const backStrut = new THREE.Mesh(new THREE.BoxGeometry(0.04, 0.46, 0.036), mats.darkSteel);
    backStrut.position.set(bx, 0.63, -0.23);
    backStrut.rotation.x = -0.20;
    g.add(legF, legB, crossbar, footPad, backStrut);
    if (bx !== 0) {
      const armTop = new THREE.Mesh(new THREE.BoxGeometry(0.045, 0.032, 0.40), mats.mallWoodDark);
      armTop.position.set(bx, 0.62, -0.01);
      const armPost = new THREE.Mesh(new THREE.BoxGeometry(0.036, 0.20, 0.036), mats.darkSteel);
      armPost.position.set(bx, 0.51, 0.16);
      g.add(armTop, armPost);
    }
  }
  return g;
}

/**
 * Yellow A-frame wet-floor comedy Easter-egg sign ("CAUTION: SLIPPERY (OBVIOUSLY)")
 */
function buildCautionSign(THREE, mats) {
  const g = new THREE.Group();
  const signTex = makeCautionSignTexture(THREE);
  const faceMat = new THREE.MeshStandardMaterial({ map: signTex, roughness: 0.42, metalness: 0.04 });
  const sideMat = mats.safetyYellow;
  const boardGeo = new THREE.BoxGeometry(0.32, 0.62, 0.022);
  const fBoard = new THREE.Mesh(boardGeo, [sideMat, sideMat, sideMat, sideMat, faceMat, sideMat]);
  fBoard.position.set(0, 0.30, 0.11);
  fBoard.rotation.x = -0.26;
  fBoard.castShadow = true;
  const bBoard = new THREE.Mesh(boardGeo, [sideMat, sideMat, sideMat, sideMat, sideMat, faceMat]);
  bBoard.position.set(0, 0.30, -0.11);
  bBoard.rotation.x = 0.26;
  bBoard.castShadow = true;
  const topCap = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.045, 0.065), sideMat);
  topCap.position.set(0, 0.60, 0);
  g.add(fBoard, bBoard, topCap);
  return g;
}

function buildCloud(THREE, scale, mat) {
  const g = new THREE.Group();
  for (const [x, y, z, r] of [[0, 0, 0, 1.0], [-0.9, -0.15, 0.1, 0.72], [0.95, -0.1, -0.1, 0.78], [0.3, 0.42, 0, 0.65]]) {
    const s = new THREE.Mesh(new THREE.SphereGeometry(r * scale, 14, 12), mat);
    s.position.set(x * scale, y * scale, z * scale);
    g.add(s);
  }
  return g;
}

export async function createScene({ THREE, scene, camera, timeline }) {
  scene.background = null; // Lets hud-overlay's vibrant sunlit cerulean sky shine right through the mall skylight!
  scene.fog = new THREE.FogExp2(0xbadcf5, 0.0085);

  const hemi = new THREE.HemisphereLight(0xf0f8ff, 0x9b7048, 0.88);
  scene.add(hemi);

  const key = new THREE.DirectionalLight(0xfff1d6, 1.28);
  key.position.set(6.0, 12.0, 8.5);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.camera.near = 1;
  key.shadow.camera.far = 36;
  key.shadow.camera.left = -9;
  key.shadow.camera.right = 9;
  key.shadow.camera.top = 9;
  key.shadow.camera.bottom = -4;
  key.shadow.bias = -0.0005;
  scene.add(key);

  const rim = new THREE.DirectionalLight(0x60a5fa, 0.72);
  rim.position.set(-6.0, 6.0, -5.0);
  scene.add(rim);

  const mats = {
    mallFloor: new THREE.MeshStandardMaterial({ map: makeVibrantMallTileTexture(THREE), roughness: 0.26, metalness: 0.12 }),
    mallWallWarm: new THREE.MeshStandardMaterial({ color: 0xe6d4bc, roughness: 0.65, metalness: 0.04 }),
    mallAccentSlate: new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.44, metalness: 0.25 }),
    mallColumn: new THREE.MeshStandardMaterial({ color: 0xd9c2a3, roughness: 0.42, metalness: 0.10 }),
    mallWood: new THREE.MeshStandardMaterial({ color: 0xa66b38, roughness: 0.50, metalness: 0.06 }),
    mallWoodDark: new THREE.MeshStandardMaterial({ color: 0x6b3f1e, roughness: 0.58, metalness: 0.06 }),
    brassTrim: new THREE.MeshStandardMaterial({ color: 0xd4a345, roughness: 0.24, metalness: 0.85 }),
    skylightFrame: new THREE.MeshStandardMaterial({ color: 0xf1f5f9, roughness: 0.30, metalness: 0.65 }),
    terracotta: new THREE.MeshStandardMaterial({ color: 0xc25938, roughness: 0.68, metalness: 0.05 }),
    treeBark: new THREE.MeshStandardMaterial({ color: 0x5c3a21, roughness: 0.88, metalness: 0.02 }),
    ficusGreen: new THREE.MeshStandardMaterial({ color: 0x2f855a, roughness: 0.72, metalness: 0.02, side: THREE.DoubleSide }),
    ficusBright: new THREE.MeshStandardMaterial({ color: 0x48bb78, roughness: 0.70, metalness: 0.02, side: THREE.DoubleSide }),
    waterBlue: new THREE.MeshStandardMaterial({ color: 0x22d3ee, roughness: 0.12, metalness: 0.20, emissive: 0x0891b2, emissiveIntensity: 0.32, transparent: true, opacity: 0.88 }),
    shopGlowWarm: new THREE.MeshStandardMaterial({ color: 0xfff0c2, roughness: 0.2, metalness: 0.0, emissive: 0xf59e0b, emissiveIntensity: 0.55 }),
    shopGlowCool: new THREE.MeshStandardMaterial({ color: 0xdbeafe, roughness: 0.2, metalness: 0.0, emissive: 0x3b82f6, emissiveIntensity: 0.45 }),
    awningCrimson: new THREE.MeshStandardMaterial({ color: 0xdc2626, roughness: 0.65, metalness: 0.02 }),
    awningTeal: new THREE.MeshStandardMaterial({ color: 0x0d9488, roughness: 0.65, metalness: 0.02 }),
    awningRoyal: new THREE.MeshStandardMaterial({ color: 0x2563eb, roughness: 0.65, metalness: 0.02 }),
    awningCoral: new THREE.MeshStandardMaterial({ color: 0xf97316, roughness: 0.65, metalness: 0.02 }),
    awningEmerald: new THREE.MeshStandardMaterial({ color: 0x16a34a, roughness: 0.65, metalness: 0.02 }),
    lampGlow: new THREE.MeshStandardMaterial({ color: 0xfef3c7, roughness: 0.15, emissive: 0xfbbf24, emissiveIntensity: 0.85 }),
    cloudWhite: new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.95, emissive: 0xf1f5f9, emissiveIntensity: 0.35 }),
    booWhite: new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.55, emissive: 0xe2e8f0, emissiveIntensity: 0.20 }),
    steel: new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.28, metalness: 0.85 }),
    brushedSteel: new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.22, metalness: 0.88 }),
    chrome: new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.14, metalness: 0.94 }),
    darkSteel: new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.42, metalness: 0.76 }),
    trussSteel: new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.46, metalness: 0.72 }),
    stepMetal: new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.32, metalness: 0.78 }),
    stepCleat: new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.24, metalness: 0.86 }),
    stepRiser: new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.36, metalness: 0.76 }),
    heroStepMetal: new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.22, metalness: 0.55, emissive: 0x38bdf8, emissiveIntensity: 0.14 }),
    heroCleat: new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.18, metalness: 0.70, emissive: 0x38bdf8, emissiveIntensity: 0.10 }),
    heroRiser: new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.24, metalness: 0.60 }),
    heroYoke: new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.30, metalness: 0.75 }),
    safetyYellow: new THREE.MeshStandardMaterial({ color: 0xfacc15, roughness: 0.32, metalness: 0.15 }),
    goldRail: new THREE.MeshStandardMaterial({ color: 0xf59e0b, roughness: 0.22, metalness: 0.78, emissive: 0xd97706, emissiveIntensity: 0.36 }),
    goldWheel: new THREE.MeshStandardMaterial({ color: 0xfbbf24, roughness: 0.20, metalness: 0.82, emissive: 0xd97706, emissiveIntensity: 0.28 }),
    goldWheelBright: new THREE.MeshStandardMaterial({ color: 0xfde047, roughness: 0.16, metalness: 0.82, emissive: 0xf59e0b, emissiveIntensity: 0.58 }),
    cyanRail: new THREE.MeshStandardMaterial({ color: 0x06b6d4, roughness: 0.22, metalness: 0.76, emissive: 0x0891b2, emissiveIntensity: 0.38 }),
    cyanWheel: new THREE.MeshStandardMaterial({ color: 0x22d3ee, roughness: 0.20, metalness: 0.80, emissive: 0x06b6d4, emissiveIntensity: 0.30 }),
    cyanWheelBright: new THREE.MeshStandardMaterial({ color: 0x67e8f9, roughness: 0.16, metalness: 0.80, emissive: 0x06b6d4, emissiveIntensity: 0.60 }),
    chainPlate: new THREE.MeshStandardMaterial({ color: 0xd97706, roughness: 0.28, metalness: 0.84 }),
    driveChainPlate: new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.30, metalness: 0.86 }),
    motorTeal: new THREE.MeshStandardMaterial({ color: 0x0d9488, roughness: 0.34, metalness: 0.62 }),
    copper: new THREE.MeshStandardMaterial({ color: 0xd97706, roughness: 0.26, metalness: 0.90 }),
    rubberBelt: new THREE.MeshStandardMaterial({ map: makeRubberBeltTexture(THREE), roughness: 0.78, metalness: 0.08 }),
    handrailBlack: new THREE.MeshStandardMaterial({ color: 0x16191f, roughness: 0.58, metalness: 0.16 }),
    handrailStripe: new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.24, metalness: 0.82 }),
    glassBack: new THREE.MeshStandardMaterial({ color: 0x93c5fd, roughness: 0.08, metalness: 0.12, transparent: true, opacity: 0.30, side: THREE.DoubleSide }),
    glassFront: new THREE.MeshStandardMaterial({ color: 0x93c5fd, roughness: 0.08, metalness: 0.12, transparent: true, opacity: 0.26, side: THREE.DoubleSide }),
    skirtFront: new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.28, metalness: 0.82, transparent: true, opacity: 1.0 }),
    dangerRed: new THREE.MeshStandardMaterial({ color: 0xef4444, roughness: 0.24, metalness: 0.25, emissive: 0xdc2626, emissiveIntensity: 0.72 }),
    coinGold: new THREE.MeshStandardMaterial({ color: 0xfbbf24, roughness: 0.16, metalness: 0.94, emissive: 0xb45309, emissiveIntensity: 0.26 }),
    laceRed: new THREE.MeshStandardMaterial({ color: 0xef4444, roughness: 0.55, metalness: 0.05 }),
    combSteel: new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.18, metalness: 0.92 }),
    pitConcrete: new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.82, metalness: 0.10 }),
    dustPuff: new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.95, transparent: true, opacity: 0.85 }),
    starGold: new THREE.MeshStandardMaterial({ color: 0xfacc15, roughness: 0.22, metalness: 0.45, emissive: 0xf59e0b, emissiveIntensity: 0.80 }),
    impactBurst: new THREE.MeshBasicMaterial({ color: 0xfef08a, transparent: true, opacity: 0.94 }),
    impactCore: new THREE.MeshBasicMaterial({ color: 0xef4444 }),
    animeSkin: new THREE.MeshToonMaterial({ color: 0xfbf2ee, emissive: 0xfae8e0, emissiveIntensity: 0.14 }),
    animeNail: new THREE.MeshToonMaterial({ color: 0xfbcfe8 }),
  };

  const spec = buildEscalatorLoopSpec();
  const hrSpec = buildHandrailLoopSpec(spec);

  // ---------------- 1. VIBRANT SUNLIT SKYLIGHT SHOPPING MALL ATRIUM ----------------
  const mallGroup = new THREE.Group();

  // Ground Floor with recessed escalator pit
  const pitX0 = spec.X0 - 0.52;
  const pitX1 = spec.X_SLOPE_START + 0.45;
  const pitLen = pitX1 - pitX0;
  const gfLeftW = pitX0 - (-13.0);
  const gfLeft = new THREE.Mesh(new THREE.BoxGeometry(gfLeftW, 0.20, 18), mats.mallFloor);
  gfLeft.position.set(-13.0 + gfLeftW * 0.5, -0.10, 0);
  gfLeft.receiveShadow = true;
  const gfRightW = 15.0 - pitX1;
  const gfRight = new THREE.Mesh(new THREE.BoxGeometry(gfRightW, 0.20, 18), mats.mallFloor);
  gfRight.position.set(pitX1 + gfRightW * 0.5, -0.10, 0);
  gfRight.receiveShadow = true;
  const gfBack = new THREE.Mesh(new THREE.BoxGeometry(pitLen, 0.20, 8.34), mats.mallFloor);
  gfBack.position.set((pitX0 + pitX1) * 0.5, -0.10, -4.83);
  gfBack.receiveShadow = true;
  const gfFront = new THREE.Mesh(new THREE.BoxGeometry(pitLen, 0.20, 8.34), mats.mallFloor);
  gfFront.position.set((pitX0 + pitX1) * 0.5, -0.10, 4.83);
  gfFront.receiveShadow = true;
  const pitFloor = new THREE.Mesh(new THREE.BoxGeometry(pitLen + 0.4, 0.12, 1.50), mats.pitConcrete);
  pitFloor.position.set((pitX0 + pitX1) * 0.5, -1.16, 0);
  const pitCoverFloor = new THREE.Mesh(new THREE.BoxGeometry(pitLen + 0.04, 0.20, 1.36), mats.mallFloor);
  pitCoverFloor.position.set((pitX0 + pitX1) * 0.5, -0.10, 0);
  pitCoverFloor.receiveShadow = true;
  mallGroup.add(gfLeft, gfRight, gfBack, gfFront, pitFloor, pitCoverFloor);

  // Upper Second-Floor Mezzanine with toggleable front-corner cutaway so ZERO fascia ever clips the top 16T sprocket!
  const bayX0 = spec.X_COMB + 0.08;
  const bayX1 = spec.X_TOP_SP + 1.35;
  const bayLen = bayX1 - bayX0;
  const uDeckFarW = 12.0 - bayLen;
  const uDeckFar = new THREE.Mesh(new THREE.BoxGeometry(uDeckFarW, 0.22, 14), mats.mallFloor);
  uDeckFar.position.set(bayX1 + uDeckFarW * 0.5, spec.H_FLOOR - 0.11, 0);
  uDeckFar.receiveShadow = true;
  const uDeckBack = new THREE.Mesh(new THREE.BoxGeometry(bayLen, 0.22, 6.34), mats.mallFloor);
  uDeckBack.position.set((bayX0 + bayX1) * 0.5, spec.H_FLOOR - 0.11, -3.83);
  uDeckBack.receiveShadow = true;

  // Front mezzanine corner slab & fascia grouped cleanly so cutaway shots hide it completely (ZERO sprocket clipping!)
  const frontMezzCornerGroup = new THREE.Group();
  const uDeckFront = new THREE.Mesh(new THREE.BoxGeometry(bayLen, 0.22, 6.30), mats.mallFloor);
  uDeckFront.position.set((bayX0 + bayX1) * 0.5, spec.H_FLOOR - 0.11, 3.87);
  uDeckFront.receiveShadow = true;
  const fSideFront = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.32, 6.30), mats.mallWood);
  fSideFront.position.set(spec.X_COMB + 0.06, spec.H_FLOOR - 0.16, 3.87);
  const gRailFront = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.96, 6.18), mats.glassBack);
  gRailFront.position.set(spec.X_COMB + 0.06, spec.H_FLOOR + 0.48, 3.85);
  const tRailFront = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.045, 6.18), mats.brassTrim);
  tRailFront.position.set(spec.X_COMB + 0.06, spec.H_FLOOR + 0.97, 3.85);
  frontMezzCornerGroup.add(uDeckFront, fSideFront, gRailFront, tRailFront);
  mallGroup.add(frontMezzCornerGroup);

  const fSideBack = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.32, 6.34), mats.mallWood);
  fSideBack.position.set(spec.X_COMB + 0.06, spec.H_FLOOR - 0.16, -3.83);
  const gRailBack = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.96, 6.20), mats.glassBack);
  gRailBack.position.set(spec.X_COMB + 0.06, spec.H_FLOOR + 0.48, -3.82);
  const tRailBack = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.045, 6.20), mats.brassTrim);
  tRailBack.position.set(spec.X_COMB + 0.06, spec.H_FLOOR + 0.97, -3.82);
  mallGroup.add(fSideBack, gRailBack, tRailBack);

  const topAccessHatch = new THREE.Mesh(new THREE.BoxGeometry(bayLen, 0.05, 1.34), mats.brushedSteel);
  topAccessHatch.position.set((bayX0 + bayX1) * 0.5, spec.H_FLOOR - 0.025, 0);
  topAccessHatch.receiveShadow = true;
  mallGroup.add(uDeckFar, uDeckBack, topAccessHatch);

  // ---------------- VIBRANT 2-STORY STOREFRONT GALLERY & HOYO EASTER EGGS (z = -5.4) ----------------
  // Lower wall & upper gallery balcony (leaves upper sky above y = 5.4m OPEN to the sunlit blue sky!)
  const lowerBackWall = new THREE.Mesh(new THREE.BoxGeometry(26, 5.4, 0.35), mats.mallWallWarm);
  lowerBackWall.position.set(0.8, 2.7, -5.6);
  mallGroup.add(lowerBackWall);

  // Upper mezzanine walkway gallery along the back wall (z = -3.8 to -5.5)
  const backGallery = new THREE.Mesh(new THREE.BoxGeometry(24, 0.26, 2.0), mats.mallWood);
  backGallery.position.set(0.8, spec.H_FLOOR - 0.13, -4.5);
  const backGalleryBrass = new THREE.Mesh(new THREE.BoxGeometry(24, 0.08, 0.08), mats.brassTrim);
  backGalleryBrass.position.set(0.8, spec.H_FLOOR + 0.01, -3.52);
  const backGalleryGlass = new THREE.Mesh(new THREE.BoxGeometry(24, 0.96, 0.03), mats.glassBack);
  backGalleryGlass.position.set(0.8, spec.H_FLOOR + 0.48, -3.52);
  const backGalleryRail = new THREE.Mesh(new THREE.BoxGeometry(24, 0.05, 0.07), mats.brassTrim);
  backGalleryRail.position.set(0.8, spec.H_FLOOR + 0.98, -3.52);
  mallGroup.add(backGallery, backGalleryBrass, backGalleryGlass, backGalleryRail);

  // Build 6 Realistic Recessed 3D Boutique Storefronts (grounded mall with only 2 subtle, dry Easter eggs — NEVER try-hard!)
  const shops = [
    // Ground floor (y = 0)
    { x: -4.2, y: 0.0, title: 'NORTHSIDE BOOKS', sub: 'PAPERBACKS & COFFEE', bg: '#0f172a', fg: '#e2e8f0', acc: '#38bdf8', awn: mats.awningRoyal, win: mats.shopGlowCool },
    { x:  0.6, y: 0.0, title: 'STAIRMASTER OUTLET', sub: 'CLEARANCE SALE', bg: '#450a0a', fg: '#fef08a', acc: '#ef4444', awn: mats.awningCrimson, win: mats.shopGlowWarm },
    { x:  5.4, y: 0.0, title: 'BAKERY & ROAST', sub: 'PASTRIES · ESPRESSO', bg: '#7c2d12', fg: '#fffbeb', acc: '#facc15', awn: mats.awningCoral, win: mats.shopGlowWarm },
    // Second floor (y = H_FLOOR)
    { x: -4.2, y: spec.H_FLOOR, title: 'METRO OPTICS', sub: 'EYEWEAR & LENSES', bg: '#064e3b', fg: '#ecfdf5', acc: '#34d399', awn: mats.awningEmerald, win: mats.shopGlowWarm },
    { x:  0.6, y: spec.H_FLOOR, title: 'STUDIO APPAREL', sub: 'AUTUMN COLLECTION', bg: '#1e3a8a', fg: '#eff6ff', acc: '#60a5fa', awn: mats.awningRoyal, win: mats.shopGlowCool },
    { x:  5.4, y: spec.H_FLOOR, title: 'CENTRAL CHIROPRACTIC', sub: 'WALK-INS WELCOME', bg: '#134e4a', fg: '#f0fdfa', acc: '#fbbf24', awn: mats.awningTeal, win: mats.shopGlowWarm },
  ];
  for (const sh of shops) {
    const sg = new THREE.Group();
    sg.position.set(sh.x, sh.y, -5.38);
    // Architectural surround pillars + fascia header + low stone kickplate (creates real 3D recessed window depth!)
    const leftPil = new THREE.Mesh(new THREE.BoxGeometry(0.24, 2.40, 0.34), mats.mallAccentSlate);
    leftPil.position.set(-1.82, 1.20, 0.06);
    const rightPil = new THREE.Mesh(new THREE.BoxGeometry(0.24, 2.40, 0.34), mats.mallAccentSlate);
    rightPil.position.set(1.82, 1.20, 0.06);
    const header = new THREE.Mesh(new THREE.BoxGeometry(3.88, 0.72, 0.34), mats.mallAccentSlate);
    header.position.set(0, 2.04, 0.06);
    const kick = new THREE.Mesh(new THREE.BoxGeometry(3.44, 0.28, 0.28), mats.mallAccentSlate);
    kick.position.set(0, 0.14, 0.04);
    // Recessed glowing interior backdrop + display counter & pedestals inside!
    const backGlow = new THREE.Mesh(new THREE.PlaneGeometry(3.44, 1.48), sh.win);
    backGlow.position.set(0, 0.96, -0.06);
    const displayCounter = new THREE.Mesh(new THREE.BoxGeometry(2.60, 0.34, 0.20), mats.mallWood);
    displayCounter.position.set(0, 0.45, 0.02);
    for (const px of [-0.85, 0.0, 0.85]) {
      const box = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.26, 0.14), sh.awn);
      box.position.set(px, 0.75, 0.02);
      sg.add(box);
    }
    // Crisp aluminum glass window mullions + subtle reflective storefront glass
    for (const mx of [-0.60, 0.60]) {
      const mull = new THREE.Mesh(new THREE.BoxGeometry(0.04, 1.44, 0.05), mats.brushedSteel);
      mull.position.set(mx, 0.98, 0.18);
      sg.add(mull);
    }
    const glassPane = new THREE.Mesh(new THREE.PlaneGeometry(3.40, 1.42), mats.glassBack);
    glassPane.position.set(0, 0.98, 0.18);
    // Illuminated funny storefront sign board
    const signTex = makeShopSignTexture(THREE, sh.title, sh.sub, sh.bg, sh.fg, sh.acc);
    const signMat = new THREE.MeshStandardMaterial({
      map: signTex,
      roughness: 0.3,
      emissive: 0xffffff,
      emissiveMap: signTex,
      emissiveIntensity: 0.28,
    });
    const sign = new THREE.Mesh(new THREE.BoxGeometry(3.32, 0.56, 0.10), signMat);
    sign.position.set(0, 2.04, 0.24);
    // Sloped canvas awning with dark steel support brackets
    const awn = new THREE.Mesh(new THREE.BoxGeometry(3.68, 0.09, 0.72), sh.awn);
    awn.position.set(0, 1.66, 0.46);
    awn.rotation.x = 0.28;
    for (const ax of [-1.55, 1.55]) {
      const rod = new THREE.Mesh(new THREE.CylinderGeometry(0.016, 0.016, 0.65, 8), mats.darkSteel);
      rod.position.set(ax, 1.84, 0.46);
      rod.rotation.x = -0.68;
      sg.add(rod);
    }
    sg.add(leftPil, rightPil, header, kick, backGlow, displayCounter, glassPane, sign, awn);
    mallGroup.add(sg);
  }

  // Arched White-Steel Glass Skylight Roof Ribs overhead (open to vibrant cerulean blue sky!)
  const archGroup = new THREE.Group();
  for (let ax = -6.5; ax <= 9.5; ax += 3.2) {
    const rib = new THREE.Mesh(new THREE.TorusGeometry(5.6, 0.11, 10, 28, Math.PI), mats.skylightFrame);
    rib.position.set(ax, 5.2, -1.2);
    rib.rotation.y = Math.PI * 0.5;
    archGroup.add(rib);
  }
  // Hanging colorful vertical mall banners & warm glowing pendant lamps!
  const bannerMats = [mats.awningCrimson, mats.awningTeal, mats.awningCoral, mats.awningRoyal];
  const banners = [];
  for (let i = 0; i < 4; i++) {
    const bx = -4.2 + i * 3.4;
    const bn = new THREE.Mesh(new THREE.BoxGeometry(0.68, 1.65, 0.03), bannerMats[i]);
    bn.position.set(bx, 5.55, -2.5);
    mallGroup.add(bn);
    banners.push(bn);

    // Warm glowing glass globe pendant lamp hanging below mezzanine soffit
    const cord = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.65, 6), mats.darkSteel);
    cord.position.set(bx, 4.95, -3.2);
    const globe = new THREE.Mesh(new THREE.SphereGeometry(0.15, 14, 12), mats.lampGlow);
    globe.position.set(bx, 4.58, -3.2);
    mallGroup.add(cord, globe);
  }
  mallGroup.add(archGroup);

  // Drifting fluffy 3D clouds visible up through the open sunlit skylight!
  const cloudGroup = new THREE.Group();
  for (const [cx, cy, cz, cs] of [[-7, 9.8, -12, 1.4], [1.5, 10.6, -15, 1.7], [10, 9.5, -13, 1.3]]) {
    const cl = buildCloud(THREE, cs, mats.cloudWhite);
    cl.position.set(cx, cy, cz);
    cloudGroup.add(cl);
  }
  scene.add(cloudGroup);

  // Architectural support columns STRICTLY on the back (-Z) side
  for (const cx of [-6.4, -1.8, 3.0, 7.8]) {
    const col = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.24, 5.6, 18), mats.mallColumn);
    col.position.set(cx, 2.8, -3.35);
    col.castShadow = true;
    const collar = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.28, 0.14, 18), mats.brassTrim);
    collar.position.set(cx, 0.08, -3.35);
    mallGroup.add(col, collar);
  }

  // Sparkling Turquoise Atrium Water Fountain (Ground Floor Left, x = -5.5, z = -2.0)
  const fountainGroup = new THREE.Group();
  fountainGroup.position.set(-5.6, 0, -2.0);
  const basinOuter = new THREE.Mesh(new THREE.CylinderGeometry(1.15, 1.25, 0.42, 24), mats.mallColumn);
  basinOuter.position.y = 0.21;
  const waterDisk = new THREE.Mesh(new THREE.CylinderGeometry(1.02, 1.02, 0.06, 24), mats.waterBlue);
  waterDisk.position.y = 0.36;
  const fPillar = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.26, 1.15, 16), mats.mallColumn);
  fPillar.position.y = 0.58;
  const topBowl = new THREE.Mesh(new THREE.CylinderGeometry(0.46, 0.24, 0.18, 18), mats.mallColumn);
  topBowl.position.y = 1.12;
  const jetStream = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.12, 0.55, 12), mats.waterBlue);
  jetStream.position.y = 1.38;
  fountainGroup.add(basinOuter, waterDisk, fPillar, topBowl, jetStream);
  mallGroup.add(fountainGroup);

  // Realistic Slatted Architectural Mall Bench (clean grounded mall — no loud try-hard floor signs!)
  const benchGroup = buildSlattedMallBench(THREE, mats);
  benchGroup.position.set(-3.4, 0, -2.35);
  mallGroup.add(benchGroup);

  // Sleek Architectural Indoor Palm Planters around the mall (ZERO low-poly blob spheres!)
  for (const [tx, ty, tz, ts] of [
    [-6.6, 0, -3.5, 1.08], [-1.9, 0, -3.1, 0.92], [2.2, 0, -3.1, 0.96], [6.8, 0, -2.9, 1.04],
    [spec.X_COMB + 2.6, spec.H_FLOOR, -2.5, 0.90], [-2.6, spec.H_FLOOR, -4.1, 0.86],
  ]) {
    const tr = buildArchitecturalMallPalm(THREE, ts, mats);
    tr.position.set(tx, ty, tz);
    mallGroup.add(tr);
  }
  scene.add(mallGroup);

  // ---------------- 2. BEAT 1 PROP: GROUNDED 1896 STEEP 30-DEG RUBBER CONVEYOR BELT ----------------
  const beltGroup = new THREE.Group();
  const beltStartX = spec.X_BOT_END - 0.35;
  const beltEndX = spec.X_COMB + 0.02;
  const beltDx = beltEndX - beltStartX;
  const beltDy = spec.H_FLOOR;
  const beltLen = Math.hypot(beltDx, beltDy);
  const beltAng = Math.atan2(beltDy, beltDx);
  const beltMidX = (beltStartX + beltEndX) * 0.5;
  const beltMidY = beltDy * 0.5;
  // Exact world top surface height of the rubber belt at any x!
  const beltTopY = (x) => (x > beltStartX ? (x - beltStartX) * Math.tan(beltAng) + 0.010 : 0.0);

  const beltFrame = new THREE.Mesh(new THREE.BoxGeometry(beltLen, 0.22, 1.06), mats.trussSteel);
  beltFrame.position.set(beltMidX, beltMidY - 0.12, 0);
  beltFrame.rotation.z = beltAng;
  beltFrame.castShadow = true;
  beltGroup.add(beltFrame);

  const beltSurface = new THREE.Mesh(new THREE.BoxGeometry(beltLen, 0.036, 0.94), mats.rubberBelt);
  beltSurface.position.set(beltMidX, beltMidY - 0.008, 0);
  beltSurface.rotation.z = beltAng;
  beltSurface.receiveShadow = true;
  beltGroup.add(beltSurface);

  // Grounded structural steel support stanchions + bolted floor footplates holding the elevated ramp solidly!
  for (const frac of [0.28, 0.58, 0.88]) {
    const sx = lerp(beltStartX, beltEndX, frac);
    const sy = Math.max(0.24, (sx - beltStartX) * Math.tan(beltAng) - 0.14);
    for (const sgn of [-1, 1]) {
      const post = new THREE.Mesh(new THREE.BoxGeometry(0.10, sy, 0.09), mats.darkSteel);
      post.position.set(sx, sy * 0.5, sgn * 0.48);
      post.castShadow = true;
      const foot = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.03, 0.18), mats.trussSteel);
      foot.position.set(sx, 0.015, sgn * 0.48);
      beltGroup.add(post, foot);
    }
    const cross = new THREE.Mesh(new THREE.BoxGeometry(0.07, 0.07, 1.00), mats.darkSteel);
    cross.position.set(sx, sy * 0.52, 0);
    beltGroup.add(cross);
  }
  // Flush bottom entry steel threshold & top exit apron plate (smooth continuous ramp entry — ZERO protruding cylinders!)
  const botApron = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.022, 1.04), mats.brushedSteel);
  botApron.position.set(beltStartX - 0.16, 0.011, 0);
  const topApron = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.028, 1.04), mats.brushedSteel);
  topApron.position.set(beltEndX + 0.14, spec.H_FLOOR - 0.014, 0);
  beltGroup.add(botApron, topApron);

  // End drive/tension rollers sit strictly UNDERNEATH the belt surface (recessed cleanly — ZERO foot clipping!)
  const beltRollers = [];
  for (const [rx, ry] of [[beltStartX + 0.06, -0.075], [beltEndX - 0.04, spec.H_FLOOR - 0.13]]) {
    const rg = new THREE.Group();
    rg.position.set(rx, ry, 0);
    const drum = new THREE.Mesh(new THREE.CylinderGeometry(0.082, 0.082, 0.96, 20), mats.chrome);
    drum.rotation.x = Math.PI / 2;
    const stripe = new THREE.Mesh(new THREE.BoxGeometry(0.15, 0.018, 0.98), mats.dangerRed);
    rg.add(drum, stripe);
    beltGroup.add(rg);
    beltRollers.push(rg);
    for (const sgn of [-1, 1]) {
      const brg = new THREE.Mesh(new THREE.BoxGeometry(0.13, 0.13, 0.055), mats.darkSteel);
      brg.position.set(rx, ry, sgn * 0.54);
      beltGroup.add(brg);
    }
  }
  for (const sgn of [-1, 1]) {
    const rail = new THREE.Mesh(new THREE.BoxGeometry(beltLen, 0.10, 0.048), mats.brushedSteel);
    rail.position.set(beltMidX, beltMidY + 0.045, sgn * 0.53);
    rail.rotation.z = beltAng;
    beltGroup.add(rail);
  }
  scene.add(beltGroup);

  // ---------------- 3. MAIN DUAL-TRACK 3D ESCALATOR ASSEMBLY ----------------
  const escalatorGroup = new THREE.Group();

  const N_RAIL_SAMPLES = 440;
  const goldPts = [];
  const cyanPts = [];
  for (let i = 0; i < N_RAIL_SAMPLES; i++) {
    const sample = spec.sampleGold((i / N_RAIL_SAMPLES) * spec.L_TOTAL);
    goldPts.push({ x: sample.x, y: sample.y });
    cyanPts.push({ x: sample.cx, y: sample.cy });
  }
  for (const sgn of [-1, 1]) {
    escalatorGroup.add(buildClosedRailMesh(THREE, goldPts, sgn * 0.500, 0.018, 0.020, mats.goldRail));
    escalatorGroup.add(buildClosedRailMesh(THREE, cyanPts, sgn * 0.400, 0.016, 0.018, mats.cyanRail));
  }

  const trussGroup = new THREE.Group();
  for (const sgn of [-1, 1]) {
    const slopeBeam = new THREE.Mesh(new THREE.BoxGeometry(spec.L_SLOPE + 0.65, 0.075, 0.05), mats.trussSteel);
    slopeBeam.position.set((spec.X_SLOPE_START + spec.X_SLOPE_END) * 0.5, (spec.Y_SLOPE_START + spec.Y_SLOPE_END) * 0.5 - 0.78, sgn * 0.54);
    slopeBeam.rotation.z = spec.THETA;
    trussGroup.add(slopeBeam);
  }
  for (let k = 0; k < 6; k++) {
    const u = k / 5;
    const tx = lerp(spec.X_SLOPE_START - 0.15, spec.X_SLOPE_END + 0.25, u);
    const ty = lerp(spec.Y_SLOPE_START - 0.78, spec.Y_SLOPE_END - 0.78, u);
    const tie = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.05, 1.08), mats.trussSteel);
    tie.position.set(tx, ty, 0);
    trussGroup.add(tie);
  }
  // Brushed-steel flush bottom entry landing deck plate (realistic mall escalator entrance!)
  const botDeckPlate = new THREE.Mesh(new THREE.BoxGeometry(0.55, 0.028, 1.16), mats.brushedSteel);
  botDeckPlate.position.set(spec.X0 - 0.36, -0.014, 0);
  botDeckPlate.receiveShadow = true;
  trussGroup.add(botDeckPlate);
  escalatorGroup.add(trussGroup);

  // TOP MACHINE ROOM: Electric Motor + 12T:24T Drive Chain + 16T Step Drive Sprockets
  const mainShaftGroup = new THREE.Group();
  mainShaftGroup.position.set(spec.TOP_SP_CX, spec.TOP_SP_CY, 0);
  const mainAxle = new THREE.Mesh(new THREE.CylinderGeometry(0.044, 0.044, 1.32, 18), mats.chrome);
  mainAxle.rotation.x = Math.PI / 2;
  mainShaftGroup.add(mainAxle);
  for (const sgn of [-1, 1]) {
    const sp = buildToothedGear(THREE, spec.SPROCKET_TEETH, spec.R_SP, 0.026, 0.050, mats.goldRail);
    sp.position.set(0, 0, sgn * 0.500);
    mainShaftGroup.add(sp);
  }
  const BULL_TEETH = 24;
  const MOT_CHAIN_PITCH = 0.068;
  const BULL_R = (BULL_TEETH * MOT_CHAIN_PITCH) / (2 * Math.PI);
  const bullGear = buildToothedGear(THREE, BULL_TEETH, BULL_R, 0.032, 0.048, mats.chrome);
  bullGear.position.set(0, 0, 0.22);
  mainShaftGroup.add(bullGear);
  escalatorGroup.add(mainShaftGroup);

  for (const sgn of [-1, 1]) {
    const pb = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.18, 0.055), mats.darkSteel);
    pb.position.set(spec.TOP_SP_CX, spec.TOP_SP_CY, sgn * 0.625);
    escalatorGroup.add(pb);
    for (let b = 0; b < 8; b++) {
      const ba = (b / 8) * Math.PI * 2;
      const ball = new THREE.Mesh(new THREE.SphereGeometry(0.011, 8, 8), mats.chrome);
      ball.position.set(spec.TOP_SP_CX + Math.cos(ba) * 0.056, spec.TOP_SP_CY + Math.sin(ba) * 0.056, sgn * 0.598);
      escalatorGroup.add(ball);
    }
  }

  const MOT_X = spec.TOP_SP_CX + 0.78;
  const MOT_Y = spec.TOP_SP_CY - 0.14;
  const MOT_TEETH = 12;
  const MOT_R = (MOT_TEETH * MOT_CHAIN_PITCH) / (2 * Math.PI);
  const motorHousing = new THREE.Group();
  motorHousing.position.set(MOT_X, MOT_Y, -0.08);
  const stator = new THREE.Mesh(new THREE.CylinderGeometry(0.20, 0.20, 0.44, 24), mats.motorTeal);
  stator.rotation.x = Math.PI / 2;
  stator.castShadow = true;
  motorHousing.add(stator);
  for (let f = 0; f < 10; f++) {
    const a = (f / 10) * Math.PI * 2;
    const fin = new THREE.Mesh(new THREE.BoxGeometry(0.025, 0.045, 0.40), mats.darkSteel);
    fin.position.set(Math.cos(a) * 0.205, Math.sin(a) * 0.205, 0);
    fin.rotation.z = a;
    motorHousing.add(fin);
  }
  const copperRing = new THREE.Mesh(new THREE.CylinderGeometry(0.165, 0.165, 0.06, 20), mats.copper);
  copperRing.rotation.x = Math.PI / 2;
  copperRing.position.set(0, 0, 0.21);
  // Structural steel motor mounting feet & bolted machine-room bedplate (ZERO floating motor!)
  const motorFoot = new THREE.Mesh(new THREE.BoxGeometry(0.36, 0.08, 0.42), mats.darkSteel);
  motorFoot.position.set(0, -0.22, 0);
  const bedPlate = new THREE.Mesh(new THREE.BoxGeometry(1.42, 0.06, 1.06), mats.trussSteel);
  bedPlate.position.set(-0.34, -0.29, 0.08);
  for (const bx of [-0.95, 0.28]) {
    for (const bz of [-0.42, 0.52]) {
      const bolt = new THREE.Mesh(new THREE.CylinderGeometry(0.022, 0.022, 0.09, 8), mats.chrome);
      bolt.position.set(bx, -0.26, bz);
      motorHousing.add(bolt);
    }
  }
  motorHousing.add(copperRing, motorFoot, bedPlate);
  escalatorGroup.add(motorHousing);

  const motorShaftGroup = new THREE.Group();
  motorShaftGroup.position.set(MOT_X, MOT_Y, 0.22);
  const motorAxle = new THREE.Mesh(new THREE.CylinderGeometry(0.032, 0.032, 0.26, 14), mats.chrome);
  motorAxle.rotation.x = Math.PI / 2;
  motorShaftGroup.add(motorAxle);
  motorShaftGroup.add(buildToothedGear(THREE, MOT_TEETH, MOT_R, 0.028, 0.034, mats.copper));
  escalatorGroup.add(motorShaftGroup);

  const dMotX = MOT_X - spec.TOP_SP_CX;
  const dMotY = MOT_Y - spec.TOP_SP_CY;
  const dMot = Math.hypot(dMotX, dMotY);
  const angMot = Math.atan2(dMotY, dMotX);
  const alphaTan = Math.acos((BULL_R - MOT_R) / dMot);
  const motChainPts = [];
  for (let i = 0; i <= 18; i++) {
    const a = lerp(angMot + alphaTan, angMot + Math.PI * 2 - alphaTan, i / 18);
    motChainPts.push({ x: spec.TOP_SP_CX + Math.cos(a) * BULL_R, y: spec.TOP_SP_CY + Math.sin(a) * BULL_R });
  }
  for (let i = 0; i <= 12; i++) {
    const a = lerp(angMot - alphaTan, angMot + alphaTan, i / 12);
    motChainPts.push({ x: MOT_X + Math.cos(a) * MOT_R, y: MOT_Y + Math.sin(a) * MOT_R });
  }
  const motCum = [0];
  for (let i = 0; i < motChainPts.length; i++) {
    const a = motChainPts[i], b = motChainPts[(i + 1) % motChainPts.length];
    motCum.push(motCum[i] + Math.hypot(b.x - a.x, b.y - a.y));
  }
  const motChainLen = motCum[motChainPts.length];
  const N_MOT_LINKS = Math.round(motChainLen / MOT_CHAIN_PITCH);
  const motChainLinks = [];
  for (let i = 0; i < N_MOT_LINKS; i++) {
    const lk = buildHollowChainLink(THREE, MOT_CHAIN_PITCH * 0.96, { chainPlate: mats.driveChainPlate, chrome: mats.chrome });
    lk.position.z = 0.22;
    escalatorGroup.add(lk);
    motChainLinks.push(lk);
  }

  const botShaftGroup = new THREE.Group();
  botShaftGroup.position.set(spec.BOT_SP_CX, spec.BOT_SP_CY, 0);
  const botAxle = new THREE.Mesh(new THREE.CylinderGeometry(0.036, 0.036, 1.18, 16), mats.chrome);
  botAxle.rotation.x = Math.PI / 2;
  botShaftGroup.add(botAxle);
  for (const sgn of [-1, 1]) {
    const sp = buildToothedGear(THREE, spec.SPROCKET_TEETH, spec.R_SP, 0.024, 0.042, mats.goldRail);
    sp.position.set(0, 0, sgn * 0.500);
    botShaftGroup.add(sp);
  }
  escalatorGroup.add(botShaftGroup);

  // 42 Steps + 126 Twin Hollow Chain Links
  const HERO_STEP_IDX = 14;
  const stepMeshes = [];
  for (let i = 0; i < spec.N_STEPS; i++) {
    const st = buildEscalatorStep(THREE, mats, i === HERO_STEP_IDX);
    escalatorGroup.add(st);
    stepMeshes.push(st);
  }
  const N_STEP_LINKS = spec.N_STEPS * spec.LINKS_PER_STEP;
  const stepChainLinksL = [];
  const stepChainLinksR = [];
  for (let i = 0; i < N_STEP_LINKS; i++) {
    const lL = buildHollowChainLink(THREE, spec.CHAIN_PITCH, mats);
    const lR = buildHollowChainLink(THREE, spec.CHAIN_PITCH, mats);
    lL.position.z = -0.500;
    lR.position.z = 0.500;
    escalatorGroup.add(lL, lR);
    stepChainLinksL.push(lL);
    stepChainLinksR.push(lR);
  }

  // Interlocking Steel Comb Plate — 15 precision teeth strictly INSIDE the 15 open 32mm grooves (6mm side gap, 4mm deck clearance -> ZERO clipping or Z-fighting!)
  const combPlateGroup = new THREE.Group();
  // Yellow comb-plate leading edge sits 2mm cleanly ABOVE the moving cleats (y: +0.002 .. +0.0145)
  const combStripe = new THREE.Mesh(new THREE.BoxGeometry(0.042, 0.0125, 0.92), mats.safetyYellow);
  combStripe.position.set(spec.X_COMB + 0.031, spec.H_FLOOR + 0.00825, 0);
  combPlateGroup.add(combStripe);
  // Stationary steel comb deck abuts cleanly behind combStripe (x starts at +0.054 -> 2mm gap, ZERO coplanar overlap!)
  const combBase = new THREE.Mesh(new THREE.BoxGeometry(0.30, 0.0125, 0.92), mats.combSteel);
  combBase.position.set(spec.X_COMB + 0.204, spec.H_FLOOR + 0.00825, 0);
  combBase.receiveShadow = true;
  combPlateGroup.add(combBase);
  const CLEAT_COUNT = 16;
  const CLEAT_STEP_Z = 0.052;
  const Z_START = -((CLEAT_COUNT - 1) * CLEAT_STEP_Z) * 0.5;
  const toothShape = new THREE.Shape();
  toothShape.moveTo(0.0, 0.0135);      // flush with combStripe top at X_COMB + 0.010
  toothShape.lineTo(-0.115, -0.0045);  // smooth angled ramp down into open groove
  toothShape.lineTo(-0.115, -0.0092);  // strictly 4mm ABOVE solid step deck (-0.013) -> ZERO deck clip!
  toothShape.lineTo(0.0, 0.0020);      // strictly 2mm ABOVE cleat top (0.000) -> ZERO cleat clip!
  toothShape.closePath();
  // 20mm tooth width inside 32mm open groove = 6mm clean air gap on BOTH sides of every tooth!
  const toothGeo = new THREE.ExtrudeGeometry(toothShape, { depth: 0.020, bevelEnabled: false });
  toothGeo.translate(0, 0, -0.010);
  for (let i = 0; i < CLEAT_COUNT - 1; i++) {
    const zg = Z_START + (i + 0.5) * CLEAT_STEP_Z;
    const tooth = new THREE.Mesh(toothGeo, mats.combSteel);
    tooth.position.set(spec.X_COMB + 0.010, spec.H_FLOOR, zg);
    combPlateGroup.add(tooth);
  }
  escalatorGroup.add(combPlateGroup);

  // Dramatic unmistakable overhanging upper-floor lip with 2.6cm dark open horizontal slot — ZERO overlapping/coplanar faces (ZERO Z-fighting flicker!)
  const flatGapGroup = new THREE.Group();
  // Front overhanging dark steel lip (x: +0.010 .. +0.060, y: +0.024 .. +0.056, z: -0.52 .. +0.52)
  const flatEdgeLip = new THREE.Mesh(new THREE.BoxGeometry(0.050, 0.032, 1.04), mats.darkSteel);
  flatEdgeLip.position.set(spec.X_COMB + 0.035, spec.H_FLOOR + 0.040, 0);
  // Brushed-steel landing plate abutting cleanly behind flatEdgeLip (starts strictly at x = +0.062 -> ZERO overlap!)
  const flatOverhang = new THREE.Mesh(new THREE.BoxGeometry(1.40, 0.032, 1.04), mats.brushedSteel);
  flatOverhang.position.set(spec.X_COMB + 0.762, spec.H_FLOOR + 0.040, 0);
  flatOverhang.castShadow = true;
  flatOverhang.receiveShadow = true;
  // Crisp yellow caution edge strip sitting 1mm cleanly ON TOP of flatEdgeLip (bottom at +0.057 -> ZERO overlap!)
  const flatEdgeStripe = new THREE.Mesh(new THREE.BoxGeometry(0.046, 0.010, 1.02), mats.safetyYellow);
  flatEdgeStripe.position.set(spec.X_COMB + 0.035, spec.H_FLOOR + 0.062, 0);
  // Deep dark shadow cavity recessed cleanly BELOW the moving step plates (top at H_FLOOR - 0.026 -> ZERO step Z-fighting!)
  const darkSlot = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.12, 0.90), mats.pitConcrete);
  darkSlot.position.set(spec.X_COMB + 0.14, spec.H_FLOOR - 0.086, 0);
  const gapGlow = new THREE.Mesh(new THREE.BoxGeometry(0.09, 0.012, 0.88), mats.dangerRed);
  gapGlow.position.set(spec.X_COMB + 0.09, spec.H_FLOOR - 0.024, 0);
  const hazardGear = buildToothedGear(THREE, 12, 0.072, 0.78, 0.016, mats.darkSteel);
  hazardGear.position.set(spec.X_COMB + 0.12, spec.H_FLOOR - 0.115, 0);
  flatGapGroup.add(flatOverhang, flatEdgeLip, flatEdgeStripe, darkSlot, gapGlow, hazardGear);
  flatGapGroup.visible = false;
  escalatorGroup.add(flatGapGroup);

  const coinMesh = new THREE.Mesh(new THREE.CylinderGeometry(0.038, 0.038, 0.008, 24), mats.coinGold);
  coinMesh.visible = false;
  escalatorGroup.add(coinMesh);

  // Dynamic multi-segment dangling red shoelace physically anchored to Hu Tao's right shoe vamp (realistic fabric thickness + gravity drape!)
  const shoelaceGroup = new THREE.Group();
  const N_LACE_SEGS = 10;
  const laceSegs = [];
  const laceSegGeo = new THREE.CylinderGeometry(0.0036, 0.0036, 1.0, 8);
  for (let i = 0; i < N_LACE_SEGS; i++) {
    const seg = new THREE.Mesh(laceSegGeo, mats.laceRed);
    shoelaceGroup.add(seg);
    laceSegs.push(seg);
  }
  const laceAglet = new THREE.Mesh(new THREE.CylinderGeometry(0.0046, 0.0046, 0.026, 8), mats.chrome);
  shoelaceGroup.add(laceAglet);
  shoelaceGroup.visible = false;
  escalatorGroup.add(shoelaceGroup);

  function updateAttachedShoelace(startPos, midPos, endPos) {
    const curve = new THREE.QuadraticBezierCurve3(startPos, midPos, endPos);
    const pts = curve.getPoints(N_LACE_SEGS);
    const up = new THREE.Vector3(0, 1, 0);
    for (let i = 0; i < N_LACE_SEGS; i++) {
      const a = pts[i], b = pts[i + 1];
      const dir = new THREE.Vector3().subVectors(b, a);
      const len = Math.max(0.002, dir.length());
      const seg = laceSegs[i];
      seg.position.copy(a).add(b).multiplyScalar(0.5);
      seg.scale.set(1, len + 0.004, 1);
      seg.quaternion.setFromUnitVectors(up, dir.normalize());
    }
    const lastDir = new THREE.Vector3().subVectors(pts[N_LACE_SEGS], pts[N_LACE_SEGS - 1]).normalize();
    laceAglet.position.copy(pts[N_LACE_SEGS]);
    laceAglet.quaternion.setFromUnitVectors(up, lastDir);
  }

  // Glass Balustrades & Sleek Black Handrails
  const balustradeGroup = new THREE.Group();
  const glassShape = new THREE.Shape();
  glassShape.moveTo(hrSpec.X_B0, 0.02);
  glassShape.lineTo(spec.X_BOT_END, 0.02);
  glassShape.lineTo(spec.X_TOP_START, spec.H_FLOOR + 0.02);
  glassShape.lineTo(hrSpec.X_T1, spec.H_FLOOR + 0.02);
  glassShape.lineTo(hrSpec.X_T1, hrSpec.Y_T - 0.04);
  glassShape.lineTo(hrSpec.X_T0, hrSpec.Y_T - 0.04);
  glassShape.lineTo(hrSpec.X_B1, hrSpec.Y_B - 0.04);
  glassShape.lineTo(hrSpec.X_B0, hrSpec.Y_B - 0.04);
  glassShape.closePath();
  const glassGeo = new THREE.ShapeGeometry(glassShape);

  const glassBackMesh = new THREE.Mesh(glassGeo, mats.glassBack);
  glassBackMesh.position.z = -0.585;
  const glassFrontMesh = new THREE.Mesh(glassGeo, mats.glassFront);
  glassFrontMesh.position.z = 0.585;
  balustradeGroup.add(glassBackMesh, glassFrontMesh);

  const skirtShape = new THREE.Shape();
  skirtShape.moveTo(spec.X0 - 0.15, -0.02);
  skirtShape.lineTo(spec.X_BOT_END - 0.05, -0.02);
  skirtShape.lineTo(spec.X_BOT_END + 0.55, -0.58);
  skirtShape.lineTo(spec.X_TOP_START + 0.25, spec.H_FLOOR - 0.90);
  skirtShape.lineTo(spec.X_TOP_SP + 0.55, spec.H_FLOOR - 0.90);
  skirtShape.lineTo(spec.X_TOP_SP + 0.55, spec.H_FLOOR + 0.04);
  skirtShape.lineTo(spec.X_TOP_START, spec.H_FLOOR + 0.04);
  skirtShape.lineTo(spec.X_BOT_END, 0.04);
  skirtShape.lineTo(spec.X0 - 0.15, 0.04);
  skirtShape.closePath();
  const skirtGeo = new THREE.ExtrudeGeometry(skirtShape, { depth: 0.04, bevelEnabled: false });
  const skirtFrontMesh = new THREE.Mesh(skirtGeo, mats.skirtFront);
  skirtFrontMesh.position.z = 0.565;
  const skirtBackMesh = new THREE.Mesh(skirtGeo, mats.trussSteel);
  skirtBackMesh.position.z = -0.605;
  balustradeGroup.add(skirtFrontMesh, skirtBackMesh);

  const hrFrontGroup = new THREE.Group();
  balustradeGroup.add(buildClosedRailMesh(THREE, hrSpec.pts, -0.585, 0.044, 0.026, mats.handrailBlack));
  hrFrontGroup.add(buildClosedRailMesh(THREE, hrSpec.pts, 0.585, 0.044, 0.026, mats.handrailBlack));

  const N_HR_MARKS = 38;
  const hrMarksL = [];
  const hrMarksR = [];
  const hrMarkGeo = new THREE.BoxGeometry(0.042, 0.055, 0.092);
  for (let i = 0; i < N_HR_MARKS; i++) {
    const mL = new THREE.Mesh(hrMarkGeo, mats.handrailStripe);
    const mR = new THREE.Mesh(hrMarkGeo, mats.handrailStripe);
    balustradeGroup.add(mL);
    hrFrontGroup.add(mR);
    hrMarksL.push(mL);
    hrMarksR.push(mR);
  }
  balustradeGroup.add(hrFrontGroup);
  escalatorGroup.add(balustradeGroup);
  scene.add(escalatorGroup);

  // ---------------- 4. 3D CARTOON SLAPSTICK FX (DUST PUFFS, DIZZY STARS, IMPACT BURST!) ----------------
  const dustGroup = new THREE.Group();
  const dustPuffs = [];
  for (let i = 0; i < 7; i++) {
    const pf = new THREE.Mesh(new THREE.IcosahedronGeometry(0.18, 1), mats.dustPuff);
    dustGroup.add(pf);
    dustPuffs.push(pf);
  }
  dustGroup.visible = false;
  scene.add(dustGroup);

  const dizzyStarsGroup = new THREE.Group();
  const dizzyStars = [];
  for (let i = 0; i < 3; i++) {
    const st = new THREE.Mesh(new THREE.OctahedronGeometry(0.072, 0), mats.starGold);
    dizzyStarsGroup.add(st);
    dizzyStars.push(st);
  }
  dizzyStarsGroup.visible = false;
  scene.add(dizzyStarsGroup);

  const impactBurstGroup = new THREE.Group();
  for (let i = 0; i < 8; i++) {
    const spike = new THREE.Mesh(new THREE.ConeGeometry(0.030, 0.17, 4), mats.impactBurst);
    const a = (i / 8) * Math.PI * 2;
    spike.position.set(Math.cos(a) * 0.07, Math.sin(a) * 0.07, 0);
    spike.rotation.z = a - Math.PI / 2;
    impactBurstGroup.add(spike);
  }
  impactBurstGroup.add(new THREE.Mesh(new THREE.SphereGeometry(0.055, 10, 10), mats.impactCore));
  impactBurstGroup.visible = false;
  scene.add(impactBurstGroup);

  // ---------------- 5. LOAD HU TAO (SHOD + SEAMLESS BAREFOOT) + NATURAL MALL SHOPPERS + CMU 120FPS & VRMA MOCAP ----------------
  const [
    huTao, huTaoBarefoot, furina, belle, yoimiya,
    bvhCuriosity2, bvhSurprise2, bvhFear2, bvhAmusement, bvhRelief, bvhApproval, bvhActionGreeting,
    cmuWalkCasual, cmuWalkJaunty, cmuBalanceOneLeg, cmuBananaSlip, cmuStumbleWalk,
    cmuTripFallFwd, cmuHopOneFoot, cmuSitOnGround, cmuGetUpFloor,
    vrmaLook, vrmaThink, vrmaClap, vrmaSurp, vrmaGreeting, vrmaRelax, vrmaGoodbye,
  ] = await Promise.all([
    loadAAACharacter('/assets/characters/hu_tao/胡桃.pmx', { targetHeight: 1.56, hideMaterials: ['带1'], outlineThickness: 0.0020 }),
    loadAAACharacter('/assets/characters/hu_tao/胡桃_barefoot.pmx', { targetHeight: 1.56, hideMaterials: ['带1'], outlineThickness: 0.0020 }),
    loadAAACharacter('/assets/characters/furina/【芙宁娜】.pmx', { targetHeight: 1.56, outlineThickness: 0.0018 }),
    loadAAACharacter('/assets/characters/belle/铃.pmx', { targetHeight: 1.58, outlineThickness: 0.0018 }),
    loadAAACharacter('/assets/characters/yoimiya/宵宫.pmx', { targetHeight: 1.58, outlineThickness: 0.0018 }),
    loadBVHClip('/assets/animations/bvh/curiosity2.bvh'),
    loadBVHClip('/assets/animations/bvh/surprise2.bvh'),
    loadBVHClip('/assets/animations/bvh/fear2.bvh'),
    loadBVHClip('/assets/animations/bvh/amusement.bvh'),
    loadBVHClip('/assets/animations/bvh/relief.bvh'),
    loadBVHClip('/assets/animations/bvh/approval.bvh'),
    loadBVHClip('/assets/animations/bvh/action_greeting.bvh'),
    loadBVHClip('/assets/animations/cmu/walk_casual.bvh'),
    loadBVHClip('/assets/animations/cmu/walk_jaunty.bvh'),
    loadBVHClip('/assets/animations/cmu/balance_one_leg.bvh'),
    loadBVHClip('/assets/animations/cmu/banana_peel_slip.bvh'),
    loadBVHClip('/assets/animations/cmu/stumble_walk.bvh'),
    loadBVHClip('/assets/animations/cmu/trip_fall_forward.bvh'),
    loadBVHClip('/assets/animations/cmu/hop_one_foot.bvh'),
    loadBVHClip('/assets/animations/cmu/sit_on_ground.bvh'),
    loadBVHClip('/assets/animations/cmu/get_up_from_floor.bvh'),
    loadVRMAClip('/assets/animations/vrma/LookAround.vrma'),
    loadVRMAClip('/assets/animations/vrma/Thinking.vrma'),
    loadVRMAClip('/assets/animations/vrma/Clapping.vrma'),
    loadVRMAClip('/assets/animations/vrma/Surprised.vrma'),
    loadVRMAClip('/assets/animations/vrma/greeting.vrma'),
    loadVRMAClip('/assets/animations/vrma/Relax.vrma'),
    loadVRMAClip('/assets/animations/vrma/Goodbye.vrma'),
  ]);
  const mocap = {
    curiosity2: bvhCuriosity2, surprise2: bvhSurprise2, fear2: bvhFear2,
    amusement: bvhAmusement, relief: bvhRelief, approval: bvhApproval, actionGreeting: bvhActionGreeting,
    walkCasual: cmuWalkCasual, walkJaunty: cmuWalkJaunty, balanceOneLeg: cmuBalanceOneLeg,
    bananaSlip: cmuBananaSlip, stumbleWalk: cmuStumbleWalk, tripFallFwd: cmuTripFallFwd,
    hopOneFoot: cmuHopOneFoot, sitOnGround: cmuSitOnGround, getUpFloor: cmuGetUpFloor,
    vrmaLook, vrmaThink, vrmaClap, vrmaSurp, vrmaGreeting, vrmaRelax, vrmaGoodbye,
  };
  huTaoBarefoot.rootGroup.visible = false;
  scene.add(huTao.rootGroup);
  scene.add(huTaoBarefoot.rootGroup);
  scene.add(furina.rootGroup);
  scene.add(belle.rootGroup);
  scene.add(yoimiya.rootGroup);

  function setHuTaoBarefoot(isBare) {
    huTao.rootGroup.visible = !isBare;
    huTaoBarefoot.rootGroup.visible = isBare;
  }

  const footTargetL = new THREE.Vector3();
  const footTargetR = new THREE.Vector3();

  // ---------------- 6. EXACT WHISPER TIMELINE & MONOTONIC WINDOWS ----------------
  // Exact Whisper beat timestamps (duration = 164.24s with winning dumbass_s1 opening):
  //   belt_fail        :   0.00 ..  21.36
  //   rigid_chain      :  21.36 ..  28.10
  //   landing_trip     :  28.10 ..  46.44
  //   dual_track_intro :  46.44 ..  62.54
  //   two_wheels       :  62.54 ..  81.68
  //   rail_converge    :  81.68 .. 116.16
  //   comb_hazard      : 116.16 .. 151.40
  //   finale           : 151.40 .. 164.24
  const V_CRUISE = 0.72;
  const exactWindows = [
    { start: 60.00, end: 81.68, scale: 0.00, ramp: 0.45 },
    { start: 81.68, end: 94.20, scale: 0.34, ramp: 0.45 },
    { start: 94.20, end: 115.90, scale: 0.26, ramp: 0.45 },
    { start: 116.16, end: 122.40, scale: 0.055, ramp: 0.40 },
    { start: 122.40, end: 125.55, scale: 0.035, ramp: 0.35 },
    // Escalator stairs KEEP MOVING underneath Hu Tao while her bare toe is stuck (realistic urgency!)
    { start: 125.55, end: 131.44, scale: 0.34, ramp: 0.30 },
    { start: 131.44, end: 151.00, scale: 0.32, ramp: 0.45 },
  ];

  function updateEscalatorMechanics(travelDist, { rigidStairBug = false, smoothTread = false } = {}) {
    const spAngle = -travelDist / spec.R_SP;
    mainShaftGroup.rotation.z = spAngle;
    botShaftGroup.rotation.z = spAngle;
    motorShaftGroup.rotation.z = spAngle * (BULL_TEETH / MOT_TEETH);
    hazardGear.rotation.z = spAngle * 2.2;

    const bullLinear = travelDist * (BULL_R / spec.R_SP);
    for (let i = 0; i < N_MOT_LINKS; i++) {
      const sLink = ((i * (motChainLen / N_MOT_LINKS) + bullLinear) % motChainLen + motChainLen) % motChainLen;
      let lo = 0, hi = motChainPts.length - 1;
      while (lo < hi) {
        const mid = (lo + hi + 1) >> 1;
        if (motCum[mid] <= sLink) lo = mid; else hi = mid - 1;
      }
      const a = motChainPts[lo], b = motChainPts[(lo + 1) % motChainPts.length];
      const seg = Math.max(1e-6, motCum[lo + 1] - motCum[lo]);
      const u = (sLink - motCum[lo]) / seg;
      motChainLinks[i].position.set(lerp(a.x, b.x, u), lerp(a.y, b.y, u), 0.22);
      motChainLinks[i].rotation.z = Math.atan2(b.y - a.y, b.x - a.x);
    }

    let heroSample = null;
    for (let i = 0; i < spec.N_STEPS; i++) {
      const sStep = i * spec.STEP_PITCH + travelDist;
      const smp = spec.sampleGold(sStep);
      const st = stepMeshes[i];

      // In Beat 2-3 ('rigidStairBug'): clean non-overlapping sawtooth ridges sticking 8cm above the flat landing (ZERO inter-step clipping!)
      let extraPitch = 0;
      let extraY = 0;
      if (rigidStairBug && (smp.zone === 'top_flat' || smp.zone === 'top_curve')) {
        const dTop = smoothstep(spec.X_TOP_START - 0.45, spec.X_TOP_START + 0.15, smp.x);
        const fadeOut = 1.0 - smoothstep(spec.X_COMB - 0.12, spec.X_COMB + 0.18, smp.x);
        const w = dTop * fadeOut;
        extraPitch = -0.22 * w;
        extraY = 0.075 * w;
      }

      const angle = smp.phi + extraPitch;
      const ca = Math.cos(angle), sa = Math.sin(angle);
      st.position.set(smp.x - spec.Y_AXLE_OFF * sa, smp.y + spec.Y_AXLE_OFF * ca + extraY, 0);
      st.rotation.z = angle;

      const wheelRot = -travelDist / 0.040;
      for (const gw of st.userData.goldWheels) gw.rotation.z = wheelRot;
      for (const cw of st.userData.cyanWheels) cw.rotation.z = wheelRot;

      st.userData.cleatsGroup.visible = !smoothTread;
      st.userData.smoothCover.visible = smoothTread;

      if (i === HERO_STEP_IDX) heroSample = smp;
    }

    for (let i = 0; i < N_STEP_LINKS; i++) {
      const sL = i * spec.CHAIN_PITCH + travelDist;
      const smp = spec.sampleGold(sL);
      const ang = Math.atan2(smp.ty, smp.tx);
      stepChainLinksL[i].position.set(smp.x, smp.y, -0.500);
      stepChainLinksL[i].rotation.z = ang;
      stepChainLinksR[i].position.set(smp.x, smp.y, 0.500);
      stepChainLinksR[i].rotation.z = ang;
    }

    for (let i = 0; i < N_HR_MARKS; i++) {
      const sM = (i / N_HR_MARKS) * hrSpec.totalLen + travelDist;
      const p = hrSpec.sample(sM);
      const a = Math.atan2(p.ty, p.tx);
      hrMarksL[i].position.set(p.x, p.y, -0.585);
      hrMarksL[i].rotation.z = a;
      hrMarksR[i].position.set(p.x, p.y, 0.585);
      hrMarksR[i].rotation.z = a;
    }
    return heroSample;
  }

  return {
    THREE, scene, camera, timeline,
    spec, hrSpec, mats,
    pitCoverFloor, topAccessHatch, frontMezzCornerGroup, hrFrontGroup,
    banners, cloudGroup, waterDisk, jetStream,
    dustGroup, dustPuffs, dizzyStarsGroup, dizzyStars, impactBurstGroup,
    beltGroup, beltRollers, beltStartX, beltEndX, beltAng, beltTopY,
    escalatorGroup, stepMeshes, HERO_STEP_IDX,
    glassFrontMesh, skirtFrontMesh,
    combPlateGroup, flatGapGroup, coinMesh, shoelaceGroup, updateAttachedShoelace,
    huTao, huTaoBarefoot, furina, belle, yoimiya, mocap, setHuTaoBarefoot,
    footTargetL, footTargetR,
    V_CRUISE, exactWindows,
    updateEscalatorMechanics,
    camPos: new THREE.Vector3(),
    camLook: new THREE.Vector3(),
    camRoll: 0,
    speedLinesAlpha: 0,
    activeCallouts: [],
  };
}

export function updateScene({ t, camera, state }) {
  const {
    THREE, spec, mats,
    pitCoverFloor, topAccessHatch, frontMezzCornerGroup, hrFrontGroup,
    banners, cloudGroup, waterDisk, jetStream,
    dustGroup, dustPuffs, dizzyStarsGroup, dizzyStars, impactBurstGroup,
    beltGroup, beltRollers, beltStartX, beltAng, beltTopY,
    escalatorGroup, stepMeshes, HERO_STEP_IDX,
    glassFrontMesh, skirtFrontMesh,
    combPlateGroup, flatGapGroup, coinMesh, shoelaceGroup, updateAttachedShoelace,
    huTao, huTaoBarefoot, furina, belle, yoimiya, mocap, setHuTaoBarefoot,
    footTargetL, footTargetR,
    V_CRUISE, exactWindows, updateEscalatorMechanics,
  } = state;

  state.activeCallouts = [];
  state.camRoll = 0;
  state.speedLinesAlpha = 0;

  // Helper: apply character performance with automatic local facing basis + exact World-Space Foot/Hand IK!
  const applyGroundedChar = (char, opts) => {
    char.rootGroup.updateMatrixWorld(true);
    const qC = new THREE.Quaternion();
    char.rootGroup.getWorldQuaternion(qC);
    const cFwd = new THREE.Vector3(0, 0, 1).applyQuaternion(qC).normalize();
    const cUp = new THREE.Vector3(0, 1, 0).applyQuaternion(qC).normalize();
    const cRight = new THREE.Vector3(-1, 0, 0).applyQuaternion(qC).normalize();
    const base = {
      t,
      bikeForwardWorld: cFwd,
      bikeUpWorld: cUp,
      bikeRightWorld: cRight,
      ...opts,
    };
    if (opts.prevPosePatch && opts.poseBlendAlpha < 0.999) {
      applyBlendedAAAPerformance(char, { ...base, ...opts.prevPosePatch }, base, opts.poseBlendAlpha);
    } else {
      applyAAAPerformance(char, base);
    }
  };

  // Helper: mathematically yaw-exact non-crossing stance feet!
  // In PMX local space (+Z = forward, +X = LEFT, -X = RIGHT), local (+1,0,0) rotated around +Y by yaw is (cos(yaw), 0, -sin(yaw)).
  const getStanceFeet = (cx, y, cz, yaw, halfWidth = 0.105) => {
    const leftX = Math.cos(yaw);
    const leftZ = -Math.sin(yaw);
    return {
      left: new THREE.Vector3(cx + leftX * halfWidth, y, cz + leftZ * halfWidth),
      right: new THREE.Vector3(cx - leftX * halfWidth, y, cz - leftZ * halfWidth),
    };
  };

  // Helper: exact World-Space 2-foot Walking IK on flat floor OR 30-deg inclined ramp (mathematically ZERO crossed legs!)
  const computeWalkFootTargets = (cx, cz, yaw, phase, surfaceYFn, slopeFn, strideLen = 0.21, liftH = 0.080) => {
    const fwdX = Math.sin(yaw);
    const fwdZ = Math.cos(yaw);
    const leftX = Math.cos(yaw);
    const leftZ = -Math.sin(yaw);
    const makeFoot = (ph, leftSgn) => {
      const s = Math.sin(ph);
      const lift = Math.max(0, Math.cos(ph)) * liftH;
      const fx = cx + fwdX * (s * strideLen) + leftX * (leftSgn * 0.105);
      const fz = cz + fwdZ * (s * strideLen) + leftZ * (leftSgn * 0.105);
      const fy = surfaceYFn(fx) + lift;
      const sl = lift > 0.015 ? slopeFn(fx) * 0.88 : slopeFn(fx);
      return { pos: new THREE.Vector3(fx, fy, fz), slope: sl };
    };
    const l = makeFoot(phase, +1);
    const r = makeFoot(phase + Math.PI, -1);
    const baseY = Math.min(surfaceYFn(l.pos.x), surfaceYFn(r.pos.x));
    return { l, r, baseY };
  };

  // Helper: evaluate a continuous, smooth-blended pose timeline (ZERO 1-frame animation snaps!)
  const applySmoothStateMachine = (char, states, commonOpts) => {
    let idx = 0;
    for (let i = 0; i < states.length; i++) {
      if (t >= states[i].start) idx = i;
    }
    const cur = states[idx];
    const prev = idx > 0 ? states[idx - 1] : null;
    const blendDur = cur.blend ?? 0.50;
    const dt = t - cur.start;
    const opts = { ...commonOpts, ...cur };
    if (prev && dt < blendDur) {
      opts.prevPosePatch = prev;
      opts.poseBlendAlpha = clamp(dt / blendDur, 0, 1);
    }
    applyGroundedChar(char, opts);
  };

  // Ambient mall life (swaying banners, drifting skylight clouds, bubbling fountain!)
  for (let i = 0; i < banners.length; i++) {
    banners[i].rotation.x = Math.sin(t * 1.4 + i * 1.1) * 0.045;
  }
  cloudGroup.position.x = Math.sin(t * 0.04) * 1.8;
  waterDisk.position.y = 0.36 + Math.sin(t * 5.0) * 0.008;
  jetStream.scale.y = 0.92 + Math.sin(t * 9.0) * 0.12;

  // ---------------- NATURAL, REAL-MOCAP MALL PEDESTRIANS (100% REAL CMU WALKS + UNIQUE ANIME REACTIONS + ZERO FLOATING!) ----------------
  // 1) Belle (Ground Floor Shopfront Concourse at z = -3.85, strictly behind bench!): real CMU jaunty walk -> anime gasp -> clapping chuckle -> casual walk away!
  {
    const flat0 = () => 0.0;
    const walkInU = smoothstep(0.0, 10.6, t);
    const walkOutU = smoothstep(20.6, 32.0, t);
    const bx = lerp(-6.6, -3.75, walkInU) + lerp(0.0, 5.8, walkOutU);
    const bz = -3.85;
    const turnIn = smoothstep(9.8, 11.4, t);
    const turnOut = smoothstep(20.0, 21.6, t);
    const byaw = lerp(Math.PI * 0.44, 0.30, turnIn) + lerp(0.0, Math.PI * 0.44 - 0.30, turnOut);
    belle.rootGroup.visible = t < 31.5;
    belle.rootGroup.position.set(bx, 0.0, bz);
    belle.rootGroup.rotation.set(0, byaw, 0);
    if (belle.rootGroup.visible) {
      applySmoothStateMachine(belle, [
        { start: 0.0,  blend: 0.50, bvhClip: mocap.walkJaunty, bvhTime: 1.5 + t * 0.85, bvhLoopMode: 'wrap', bvhUseHipsRoot: true, face: 'playful_grin', lookYaw: -0.18 },
        { start: 10.6, blend: 0.55, bvhClip: mocap.vrmaLook,   bvhTime: t - 10.6, bvhLoopMode: 'pingpong', bvhUseHipsRoot: true, face: 'curious', lookYaw: -0.14 },
        { start: 13.0, blend: 0.45, bvhClip: mocap.vrmaSurp,   bvhTime: t - 13.0, bvhLoopMode: 'pingpong', bvhUseHipsRoot: true, face: 'shock', lookYaw: -0.06 },
        { start: 17.6, blend: 0.55, bvhClip: mocap.vrmaClap,   bvhTime: t - 17.6, bvhLoopMode: 'pingpong', bvhUseHipsRoot: true, face: 'laugh_joy', lookYaw: -0.04 },
        { start: 20.6, blend: 0.55, bvhClip: mocap.walkCasual, bvhTime: t * 0.90, bvhLoopMode: 'wrap', bvhUseHipsRoot: true, face: 'playful_grin', lookYaw: 0.0 },
      ], { floorSurfaceYFn: flat0, groundMode: 'feet' });
    }
  }

  // 2) Furina (2nd Floor Mall Walkway): real CMU walk -> Thinking -> surprise2 -> amusement -> walks off -> Finale Clapping & excitement2!
  {
    const flatTop = () => spec.H_FLOOR;
    const showFirstHalf = t >= 22.0 && t < 55.5;
    const showFinale = t >= 151.0;
    furina.rootGroup.visible = showFirstHalf || showFinale;
    if (showFirstHalf) {
      const inU = smoothstep(22.0, 34.0, t);
      const outU = smoothstep(46.8, 55.5, t);
      const fx = lerp(spec.X_COMB + 3.8, spec.X_COMB + 0.72, inU) + lerp(0.0, 3.6, outU);
      const fz = lerp(-2.45, -1.55, inU) + lerp(0.0, -1.2, outU);
      const fyaw = lerp(-Math.PI * 0.45, 0.22, smoothstep(32.5, 34.4, t)) + lerp(0.0, Math.PI * 0.45 - 0.22, smoothstep(46.2, 47.6, t));
      furina.rootGroup.position.set(fx, spec.H_FLOOR, fz);
      furina.rootGroup.rotation.set(0, fyaw, 0);
      applySmoothStateMachine(furina, [
        { start: 22.0, blend: 0.50, bvhClip: mocap.walkJaunty, bvhTime: 4.0 + (t - 22.0) * 0.85, bvhLoopMode: 'wrap', bvhUseHipsRoot: true, face: 'playful_grin' },
        { start: 34.0, blend: 0.55, bvhClip: mocap.vrmaThink,  bvhTime: t - 34.0, bvhLoopMode: 'pingpong', bvhUseHipsRoot: true, face: 'curious', lookYaw: 0.14, lookPitch: 0.14 },
        { start: 38.4, blend: 0.45, bvhClip: mocap.surprise2,  bvhTime: t - 38.4, bvhLoopMode: 'pingpong', bvhUseHipsRoot: true, face: 'shock', lookYaw: 0.10, lookPitch: 0.22 },
        { start: 41.2, blend: 0.55, bvhClip: mocap.amusement,  bvhTime: t - 41.2, bvhLoopMode: 'pingpong', bvhUseHipsRoot: true, face: 'laugh_joy', lookYaw: 0.08, lookPitch: 0.14 },
        { start: 46.8, blend: 0.55, bvhClip: mocap.walkCasual, bvhTime: (t - 46.8) * 0.90, bvhLoopMode: 'wrap', bvhUseHipsRoot: true, face: 'smug_amused' },
      ], { floorSurfaceYFn: flatTop, groundMode: 'feet' });
    } else if (showFinale) {
      const walkDone = 156.2;
      const rU = smoothstep(151.0, walkDone, t);
      const fx = lerp(spec.X_COMB + 2.8, spec.X_COMB + 0.62, rU);
      const fz = lerp(-2.25, -1.25, rU);
      const fyaw = lerp(-Math.PI * 0.42, 0.16, smoothstep(154.6, walkDone, t));
      furina.rootGroup.position.set(fx, spec.H_FLOOR, fz);
      furina.rootGroup.rotation.set(0, fyaw, 0);
      applySmoothStateMachine(furina, [
        { start: 151.0,    blend: 0.50, bvhClip: mocap.walkJaunty,   bvhTime: 8.0 + (t - 151.0) * 0.90, bvhLoopMode: 'wrap', bvhUseHipsRoot: true, face: 'playful_grin' },
        { start: walkDone, blend: 0.55, bvhClip: mocap.actionGreeting, bvhTime: t - walkDone, bvhLoopMode: 'pingpong', bvhUseHipsRoot: true, face: 'laugh_joy' },
        { start: 159.8,    blend: 0.60, bvhClip: mocap.approval,     bvhTime: t - 159.8, bvhLoopMode: 'pingpong', bvhUseHipsRoot: true, face: 'wink_proud' },
      ], { floorSurfaceYFn: flatTop, groundMode: 'feet' });
    }
  }

  // 3) Yoimiya (Ground Floor Far Promenade): real CMU jaunty walk across background during wide establishing sweep (ZERO looping/teleporting!)
  {
    const flat0 = () => 0.0;
    yoimiya.rootGroup.visible = t >= 46.0 && t < 61.5;
    if (yoimiya.rootGroup.visible) {
      const u = smoothstep(46.0, 61.5, t);
      const yx = lerp(7.8, 1.2, u);
      const yz = -3.85;
      const yyaw = -Math.PI * 0.48;
      yoimiya.rootGroup.position.set(yx, 0.0, yz);
      yoimiya.rootGroup.rotation.set(0, yyaw, 0);
      applyGroundedChar(yoimiya, {
        bvhClip: mocap.walkJaunty, bvhTime: 12.0 + (t - 46.0) * 0.85, bvhLoopMode: 'wrap', bvhUseHipsRoot: true,
        floorSurfaceYFn: flat0, groundMode: 'feet',
        face: 'curious', lookYaw: 0.35, lookPitch: -0.15,
      });
    }
  }

  // Hero Step starts squarely on the lower 30-deg slope during the Beat 5 freeze (t=61.8s) ->
  // climbs 30-deg slope (81.7..94.2s) -> hits top landing convergence right at t=95..105s -> flips around 16T sprocket at t=110s!
  const tEff = integrateMonotonicTime(t, exactWindows);
  const tEff62 = integrateMonotonicTime(61.8, exactWindows);
  const sHero62 = spec.s2 + 0.55;
  const phaseOffset = sHero62 - (HERO_STEP_IDX * spec.STEP_PITCH + tEff62 * V_CRUISE);
  const travelDist = tEff * V_CRUISE + phaseOffset;

  // Defaults
  beltGroup.visible = false;
  escalatorGroup.visible = false;
  pitCoverFloor.visible = false;
  topAccessHatch.visible = true;
  frontMezzCornerGroup.visible = true;
  hrFrontGroup.visible = true;
  combPlateGroup.visible = true;
  flatGapGroup.visible = false;
  coinMesh.visible = false;
  shoelaceGroup.visible = false;
  glassFrontMesh.visible = true;
  glassFrontMesh.position.z = 0.585;
  mats.glassFront.opacity = 0.26;
  skirtFrontMesh.visible = true;
  skirtFrontMesh.position.z = 0.565;
  mats.skirtFront.opacity = 1.0;
  dustGroup.visible = false;
  dizzyStarsGroup.visible = false;
  impactBurstGroup.visible = false;
  setHuTaoBarefoot(false);

  let activeHero = huTao;
  let charAction = 'stand_proud_hips';
  let charBvh = null;
  let charBvhTime = 0;
  let charBvhLoopMode = 'pingpong';
  let charBvhUseHipsRoot = false;
  let charBvhUseHipsY = false;
  let charBvhYawRefTime = null;
  let charFloorClampFn = null;
  let charGroundMode = 'clamp_only';
  let charFace = 'playful_grin';
  let lookYaw = 0;
  let lookPitch = 0;
  let useFootIK = false;
  let useLeftFootOnlyIK = false;
  let footSlopes = null;
  let stridePhase = 0;
  let windSpeed = 0.12;
  let prevPosePatch = null;
  let poseBlendAlpha = 1.0;
  let attachLaceMode = null; // 'comb' | null

  const tgtPos = new THREE.Vector3(0, 2.2, 6.2);
  const tgtLook = new THREE.Vector3(0, 1.3, 0);

  huTao.rootGroup.rotation.set(0, Math.PI * 0.5, 0);
  huTaoBarefoot.rootGroup.rotation.set(0, Math.PI * 0.5, 0);

  const showDustBurst = (cx, cy, cz, progress) => {
    if (progress <= 0 || progress >= 1) return;
    dustGroup.visible = true;
    dustGroup.position.set(cx, cy + 0.14, cz);
    mats.dustPuff.opacity = (1 - progress) * 0.85;
    for (let i = 0; i < dustPuffs.length; i++) {
      const a = (i / dustPuffs.length) * Math.PI * 2;
      const rad = 0.18 + progress * 0.95;
      dustPuffs[i].position.set(Math.cos(a) * rad, Math.sin(progress * Math.PI) * 0.35 + (i % 2) * 0.08, Math.sin(a) * rad * 0.65);
      dustPuffs[i].scale.setScalar(0.6 + progress * 1.4);
    }
  };

  const showDizzyStars = (cx, cy, cz) => {
    dizzyStarsGroup.visible = true;
    dizzyStarsGroup.position.set(cx, cy, cz);
    for (let i = 0; i < dizzyStars.length; i++) {
      const a = t * 5.2 + (i / dizzyStars.length) * Math.PI * 2;
      dizzyStars[i].position.set(Math.cos(a) * 0.28, Math.sin(a * 2) * 0.04, Math.sin(a) * 0.28);
      dizzyStars[i].rotation.y = t * 6.0 + i;
    }
  };

  // ============================================================================
  // BEAT 1 (0.00 .. 21.36s): 1896 RUBBER BELT — REAL WALK -> BELT CARRIES HER UP -> SLIP -> CONTINUOUS GRAVITY FALL -> SPLAT!
  // ============================================================================
  if (t < 21.36) {
    pitCoverFloor.visible = true;
    beltGroup.visible = true;
    // Continuous belt velocity matching Hu Tao's uphill ride speed (NEVER standing still on a moving belt!)
    const beltScroll = t * 0.42 + Math.max(0, t - 6.2) * 0.20;
    mats.rubberBelt.map.offset.x = -beltScroll * 0.55;
    for (const r of beltRollers) r.rotation.z = -beltScroll / 0.082;
    const rampSlopeAt = (x) => (x > beltStartX ? beltAng : 0.0);

    // Continuous C¹ horizontal trajectory along the conveyor belt:
    //  0.0..6.4s  : Walks onto the moving belt (beltStartX - 1.55 -> beltStartX + 0.52)
    //  6.4..10.4s : Rides UPWARD with the moving belt! (beltStartX + 0.52 -> beltStartX + 1.56)
    // 10.4..12.6s : Loses footing & slips slightly backward while scrambling! (beltStartX + 1.56 -> beltStartX + 1.38)
    // 12.6..15.6s : Full windmilling slip backward! (beltStartX + 1.38 -> beltStartX + 0.96)
    // 15.6..19.3s : Real gravity drop onto belt -> continuous butt-slide off ramp onto flat terrazzo tile (beltStartX + 0.96 -> beltStartX - 1.25)
    let bx;
    if (t < 6.4) {
      bx = lerp(beltStartX - 1.55, beltStartX + 0.52, smoothstep(1.2, 6.4, t));
    } else if (t < 10.6) {
      bx = lerp(beltStartX + 0.52, beltStartX + 1.56, smoothstep(6.4, 10.6, t));
    } else if (t < 14.8) {
      bx = lerp(beltStartX + 1.56, beltStartX + 1.05, smoothstep(10.6, 14.8, t));
    } else {
      bx = lerp(beltStartX + 1.05, beltStartX - 1.35, smoothstep(14.8, 19.0, t));
    }

    if (t < 6.4) {
      // REAL 120fps CMU casual human walk onto the moving rubber belt (ZERO stiff procedural walk, ZERO floating!)
      huTao.rootGroup.position.set(bx, beltTopY(bx), 0);
      charBvh = mocap.walkCasual;
      charBvhTime = t * 1.05;
      charBvhLoopMode = 'wrap';
      charBvhUseHipsRoot = true;
      charFloorClampFn = beltTopY;
      charGroundMode = 'feet';
      charFace = 'playful_grin';
      lookYaw = -0.18;
    } else if (t < 10.6) {
      // Riding UPWARD with the moving rubber belt using ANIME VRMA LookAround + exact ramp-slope Foot IK!
      const lx = bx - 0.07, rx = bx + 0.07;
      const by = Math.min(beltTopY(lx), beltTopY(rx));
      huTao.rootGroup.position.set(bx, by, 0);
      footTargetL.set(lx, beltTopY(lx), -0.105);
      footTargetR.set(rx, beltTopY(rx), 0.105);
      footSlopes = { left: rampSlopeAt(lx), right: rampSlopeAt(rx) };
      useFootIK = true;
      charBvh = mocap.vrmaLook;
      charBvhTime = t - 6.4;
      charBvhLoopMode = 'pingpong';
      charBvhUseHipsRoot = false;
      charFace = t < 8.8 ? 'playful_grin' : 'curious';
      lookYaw = -0.16;
      if (t < 7.0) {
        prevPosePatch = { bvhClip: mocap.walkCasual, bvhTime: t * 1.05, bvhLoopMode: 'wrap', bvhUseHipsRoot: true, pedalWorldTargets: null, floorSurfaceYFn: beltTopY, groundMode: 'feet', face: 'playful_grin' };
        poseBlendAlpha = (t - 6.4) / 0.60;
      }
    } else if (t < 14.8) {
      // REAL 120fps CMU one-leg balance flail as her shoes lose grip on the steep slick rubber ramp (ZERO robotic windmill!)
      huTao.rootGroup.position.set(bx, beltTopY(bx), 0);
      charBvh = mocap.balanceOneLeg;
      charBvhTime = 0.5 + (t - 10.6) * 1.15;
      charBvhLoopMode = 'pingpong';
      charBvhUseHipsRoot = true;
      charFloorClampFn = beltTopY;
      charGroundMode = 'feet';
      charFace = t < 12.6 ? 'shock' : 'panic';
      windSpeed = t < 12.6 ? 0.50 : 0.90;
      const uSlip = smoothstep(12.2, 14.8, t);
      state.camRoll = Math.sin(t * 11.0) * 0.042 * uSlip;
      state.speedLinesAlpha = smoothstep(0.15, 0.85, uSlip) * 0.62;
      if (t < 11.15) {
        prevPosePatch = { bvhClip: mocap.vrmaLook, bvhTime: t - 6.4, bvhLoopMode: 'pingpong', bvhUseHipsRoot: false, face: 'curious' };
        poseBlendAlpha = (t - 10.6) / 0.55;
      }
    } else if (t < 18.85) {
      // REAL 120fps CMU BANANA-PEEL BACKWARD WIPEOUT sliding DEAD-FLUSH (0.000m) down the rubber belt onto the floor!
      const rampBlend = smoothstep(beltStartX - 0.35, beltStartX + 0.35, bx);
      const curTilt = beltAng * 0.52 * rampBlend;
      huTao.rootGroup.position.set(bx, beltTopY(bx), 0);
      huTao.rootGroup.rotation.set(0, Math.PI * 0.5, curTilt);
      charBvh = mocap.bananaSlip;
      charBvhTime = 2.45 + (t - 14.8) * 0.68;
      charBvhLoopMode = 'clamp';
      charBvhUseHipsRoot = true;
      charBvhUseHipsY = true;
      charBvhYawRefTime = 2.0;
      charFloorClampFn = beltTopY;
      charGroundMode = 'fullbody';
      charFace = t < 17.6 ? 'panic' : 'shock';
      windSpeed = lerp(0.95, 0.25, smoothstep(15.5, 18.85, t));
      state.speedLinesAlpha = (1.0 - smoothstep(15.8, 18.7, t)) * 0.65;
      if (t < 15.30) {
        prevPosePatch = { bvhClip: mocap.balanceOneLeg, bvhTime: 0.5 + (t - 10.6) * 1.15, bvhLoopMode: 'pingpong', bvhUseHipsRoot: true, bvhUseHipsY: false, floorSurfaceYFn: beltTopY, groundMode: 'feet', face: 'panic' };
        poseBlendAlpha = (t - 14.8) / 0.50;
      }
      if (t >= 18.10) {
        showDustBurst(beltStartX - 1.30, 0.0, 0.0, (t - 18.10) / 1.40);
      }
    } else {
      // REAL 120fps CMU SIT-ON-GROUND DEAD-FLUSH on the terrazzo floor (ZERO floating invisible chair, NO repeated dizzy stars!)
      const curYaw = lerp(Math.PI * 0.5, Math.PI * 0.26, smoothstep(18.85, 19.8, t));
      huTao.rootGroup.position.set(bx, 0.0, 0);
      huTao.rootGroup.rotation.set(0, curYaw, 0);
      charBvh = mocap.sitOnGround;
      charBvhTime = 1.2 + (t - 18.85);
      charBvhLoopMode = 'pingpong';
      charBvhUseHipsRoot = true;
      charBvhUseHipsY = true;
      charFloorClampFn = () => 0.0;
      charGroundMode = 'fullbody';
      charFace = 'dizzy';
      lookYaw = -0.18;
      windSpeed = 0.10;
      if (t < 19.50) {
        prevPosePatch = { bvhClip: mocap.bananaSlip, bvhTime: 5.05, bvhLoopMode: 'clamp', bvhUseHipsRoot: true, bvhUseHipsY: true, bvhYawRefTime: 2.0, floorSurfaceYFn: () => 0.0, groundMode: 'fullbody', face: 'shock' };
        poseBlendAlpha = (t - 18.85) / 0.65;
      }
      if (t < 19.50) {
        showDustBurst(beltStartX - 1.30, 0.0, 0.0, (t - 18.10) / 1.40);
      }
    }

    // CREATIVE BEAT 1 CINEMATOGRAPHY: dramatic low worm's-eye angle looking UP the absurdly steep ramp -> dynamic 3/4 side tracking -> Dutch-tilt banana-peel slide follow!
    const byCam = beltTopY(bx);
    const introU = smoothstep(0.6, 5.8, t);
    const fallU = smoothstep(14.6, 19.0, t);
    const camX = lerp(beltStartX - 2.45, bx + lerp(1.05, 0.35, fallU), introU);
    const camY = lerp(0.42, byCam + lerp(1.32, 1.08, fallU), introU);
    const camZ = lerp(2.85, lerp(3.55, 3.65, fallU), introU);
    tgtPos.set(camX, camY, camZ);
    tgtLook.set(lerp(beltStartX + 1.45, bx - lerp(0.0, 0.22, fallU), introU), lerp(1.65, byCam + lerp(0.84, 0.48, fallU), introU), -0.10 * (1 - fallU));
  }

  // ============================================================================
  // BEATS 2-3 (21.36 .. 46.44s): RIGID CHAIN STEPS -> CONTINUOUS STUMBLE & GRAVITY FALL + DIZZY STARS!
  // ============================================================================
  else if (t < 46.44) {
    escalatorGroup.visible = true;
    mats.glassFront.opacity = 0.24;
    mats.skirtFront.opacity = 1.0;

    const rideT = t - 21.36;
    const riderS = spec.s1 + 0.95 + Math.min(rideT, 17.04) * 0.305;
    const beatTravel = riderS - HERO_STEP_IDX * spec.STEP_PITCH;
    updateEscalatorMechanics(beatTravel, { rigidStairBug: true });

    const heroStep = stepMeshes[HERO_STEP_IDX];
    heroStep.updateMatrixWorld(true);

    if (t < 38.40) {
      const pL = heroStep.userData.footAnchorL.getWorldPosition(new THREE.Vector3());
      const pR = heroStep.userData.footAnchorR.getWorldPosition(new THREE.Vector3());
      const midX = (pL.x + pR.x) * 0.5;
      const midY = (pL.y + pR.y) * 0.5;
      huTao.rootGroup.position.set(midX, midY, 0);
      footTargetL.copy(pL);
      footTargetR.copy(pR);
      useFootIK = true;
      // Lively, non-repetitive mocap progression riding up the corridor: vrmaGreeting -> vrmaLook -> curiosity2 -> vrmaSurp!
      if (t < 26.8) {
        charBvh = mocap.vrmaGreeting;
        charBvhTime = t - 21.36;
        charFace = 'playful_grin';
      } else if (t < 31.4) {
        charBvh = mocap.vrmaLook;
        charBvhTime = t - 26.8;
        charFace = 'smug_amused';
        if (t < 27.4) { prevPosePatch = { bvhClip: mocap.vrmaGreeting, bvhTime: t - 21.36, face: 'playful_grin' }; poseBlendAlpha = (t - 26.8) / 0.60; }
      } else if (t < 35.8) {
        charBvh = mocap.curiosity2;
        charBvhTime = t - 31.4;
        charFace = 'curious';
        if (t < 32.0) { prevPosePatch = { bvhClip: mocap.vrmaLook, bvhTime: t - 26.8, face: 'smug_amused' }; poseBlendAlpha = (t - 31.4) / 0.60; }
      } else {
        charBvh = mocap.vrmaSurp;
        charBvhTime = t - 35.8;
        charFace = 'shock';
        if (t < 36.35) { prevPosePatch = { bvhClip: mocap.curiosity2, bvhTime: t - 31.4, face: 'curious' }; poseBlendAlpha = (t - 35.8) / 0.55; }
      }
      lookYaw = -0.18;
      lookPitch = t > 31.4 ? 0.16 : 0.0;

      // True inside-corridor 3/4 dolly shot looking cleanly down BETWEEN the handrails (|z| <= 0.34 < 0.53 -> mathematically ZERO handrail occlusion!)
      // Transitions continuously into the Beat 3 landing camera at t = 38.40s (past X_COMB, zero jarring cut!)
      const u = smoothstep(21.36, 38.40, t);
      const endCamX = spec.X_COMB + 2.45;
      const endCamY = spec.H_FLOOR + 1.72;
      const endCamZ = 1.65;
      const rideX = midX + lerp(1.98, 2.18, u);
      const rideY = midY + lerp(2.02, 1.90, u);
      const rideZ = lerp(0.24, 0.34, u);
      const blendToEnd = smoothstep(36.2, 38.40, t);
      tgtPos.set(lerp(rideX, endCamX, blendToEnd), lerp(rideY, endCamY, blendToEnd), lerp(rideZ, endCamZ, blendToEnd));
      tgtLook.set(midX + lerp(0.04, 0.25, u), midY + lerp(0.94, 0.78, blendToEnd), -0.02);
    } else {
      // COMPLETELY DIFFERENT FROM BEAT 1: REAL 120fps CMU FORWARD STUMBLE -> FORWARD FACEPLANT SPRAWL -> GROGGY KNEEL-UP RECOVERY!
      const stU = smoothstep(38.40, 42.10, t);
      const lx = lerp(spec.X_COMB - 0.10, spec.X_COMB + 1.25, stU);
      const lYaw = lerp(Math.PI * 0.5, Math.PI * 0.38, smoothstep(39.8, 43.2, t));
      huTao.rootGroup.position.set(lx, spec.H_FLOOR, 0.06);
      huTao.rootGroup.rotation.set(0, lYaw, 0);
      charFloorClampFn = () => spec.H_FLOOR;
      windSpeed = lerp(0.90, 0.12, smoothstep(40.2, 42.6, t));
      state.camRoll = -0.040 * Math.sin(clamp((t - 38.40) / 2.80, 0, 1) * Math.PI);

      if (t < 40.25) {
        // Real human stumbling forward off the jagged top step (feet 0.000m on floor, ZERO mid-air floating run!)
        charBvh = mocap.stumbleWalk;
        charBvhTime = 0.85 + (t - 38.40) * 1.35;
        charBvhLoopMode = 'clamp';
        charBvhUseHipsRoot = true;
        charGroundMode = 'feet';
        charFace = 'shock';
        if (t < 38.90) {
          prevPosePatch = { bvhClip: mocap.vrmaSurp, bvhTime: t - 35.8, bvhLoopMode: 'pingpong', bvhUseHipsRoot: false, floorSurfaceYFn: () => spec.H_FLOOR, groundMode: 'feet', face: 'shock' };
          poseBlendAlpha = (t - 38.40) / 0.50;
        }
      } else if (t < 43.35) {
        // Real 120fps CMU forward faceplant onto the 2nd-floor marble tile (DEAD-FLUSH 0.000m contact, ZERO floating!)
        charBvh = mocap.tripFallFwd;
        charBvhTime = 2.65 + (t - 40.25) * 0.95;
        charBvhLoopMode = 'clamp';
        charBvhUseHipsRoot = true;
        charBvhUseHipsY = true;
        charBvhYawRefTime = 2.0;
        charGroundMode = 'fullbody';
        charFace = t < 41.6 ? 'panic' : 'dizzy';
        if (t < 40.75) {
          prevPosePatch = { bvhClip: mocap.stumbleWalk, bvhTime: 3.35, bvhLoopMode: 'clamp', bvhUseHipsRoot: true, bvhUseHipsY: false, floorSurfaceYFn: () => spec.H_FLOOR, groundMode: 'feet', face: 'shock' };
          poseBlendAlpha = (t - 40.25) / 0.50;
        }
      } else {
        // Real 120fps CMU groggy hands-and-knees get-up recovery on the marble tile (dizzy stars ONLY ONCE in the entire episode!)
        charBvh = mocap.getUpFloor;
        charBvhTime = 5.4 + (t - 43.35) * 0.95;
        charBvhLoopMode = 'clamp';
        charBvhUseHipsRoot = true;
        charBvhUseHipsY = true;
        charBvhYawRefTime = 0.5;
        charGroundMode = 'fullbody';
        charFace = 'dizzy';
        lookYaw = -0.15;
        if (t < 44.00) {
          prevPosePatch = { bvhClip: mocap.tripFallFwd, bvhTime: 5.55, bvhLoopMode: 'clamp', bvhUseHipsRoot: true, bvhUseHipsY: true, bvhYawRefTime: 2.0, floorSurfaceYFn: () => spec.H_FLOOR, groundMode: 'fullbody', face: 'dizzy' };
          poseBlendAlpha = (t - 43.35) / 0.65;
        }
      }

      if (t < 39.35) {
        impactBurstGroup.visible = true;
        impactBurstGroup.position.set(spec.X_COMB - 0.10, spec.H_FLOOR + 0.14, 0.25);
        impactBurstGroup.scale.setScalar(1.0 + Math.sin((t - 38.40) * 18) * 0.28);
      }
      if (t >= 41.45 && t < 42.90) {
        showDustBurst(spec.X_COMB + 1.20, spec.H_FLOOR, 0.06, (t - 41.45) / 1.45);
      }
      if (t >= 43.35) {
        showDizzyStars(lx, spec.H_FLOOR + 0.88, 0.06);
      }

      const camU = smoothstep(38.40, 46.44, t);
      tgtPos.set(lerp(spec.X_COMB + 2.45, spec.X_COMB + 1.25, camU), spec.H_FLOOR + lerp(1.72, 1.22, camU), lerp(1.75, 3.25, camU));
      tgtLook.set(lx + lerp(0.02, 0.08, camU), spec.H_FLOOR + lerp(0.78, 0.44, camU), -0.10 * camU);
    }
  }

  // ============================================================================
  // BEATS 4-6 (46.44 .. 116.16s): 3D GLASS CUTAWAY PEEL -> GOLD & CYAN RAILS -> SPROCKET FLIP!
  // ============================================================================
  else if (t < 116.16) {
    escalatorGroup.visible = true;
    const heroSmp = updateEscalatorMechanics(travelDist, { rigidStairBug: false });

    const cutOpen = smoothstep(57.80, 60.20, t);
    glassFrontMesh.position.z = 0.585 + cutOpen * 2.2;
    mats.glassFront.opacity = lerp(0.26, 0.0, cutOpen);
    glassFrontMesh.visible = cutOpen < 0.96;
    skirtFrontMesh.position.z = 0.565 + cutOpen * 2.2;
    mats.skirtFront.opacity = lerp(1.0, 0.0, cutOpen);
    skirtFrontMesh.visible = cutOpen < 0.96;
    hrFrontGroup.visible = cutOpen < 0.40;
    topAccessHatch.visible = cutOpen < 0.40;
    frontMezzCornerGroup.visible = cutOpen < 0.35;

    const hYaw = Math.PI * 0.72;
    huTao.rootGroup.position.set(spec.X0 - 1.15, 0.0, 1.55);
    huTao.rootGroup.rotation.set(0, hYaw, 0);
    const hFeet = getStanceFeet(spec.X0 - 1.15, 0.0, 1.55, hYaw);
    footTargetL.copy(hFeet.left);
    footTargetR.copy(hFeet.right);
    useFootIK = true;
    charAction = 'balcony_curious_watch';
    charFace = 'curious';
    lookYaw = -0.15;

    // CREATIVE, VARIED 3D CINEMATOGRAPHY ACROSS BEATS 4-6 (high bird's-eye crane -> glass peel dive -> under-truss motor shot -> angled 3D dual-axle orbit -> high convergence reveal -> subterranean sprocket pit!)
    if (t < 57.80) {
      // Sweeping high bird's-eye crane gliding diagonally across the full escalator length (flat bottom -> climbing stairs -> flat top!)
      const u = smoothstep(46.44, 57.80, t);
      tgtPos.set(lerp(-4.2, 3.6, u), lerp(4.85, 3.15, u), lerp(5.8, 6.6, u));
      tgtLook.set(lerp(-0.9, 1.5, u), lerp(0.95, 1.85, u), -0.20);
    } else if (t < 62.54) {
      // Dramatic dive straight through the peeling front glass into the exposed internal steel truss!
      const u = smoothstep(57.80, 62.54, t);
      tgtPos.set(lerp(3.6, heroSmp.x + 0.55, u), lerp(3.15, heroSmp.y + 0.36, u), lerp(6.6, 2.00, u));
      tgtLook.set(lerp(1.5, heroSmp.x + 0.18, u), lerp(1.85, heroSmp.y + 0.02, u), 0.40);
    } else if (t < 69.60) {
      // Tight macro orbiting around the outer gold chain wheel in 3D perspective
      const u = smoothstep(62.54, 69.60, t);
      const ang = lerp(-0.35, 0.42, u);
      tgtPos.set(heroSmp.x + 0.16 + Math.sin(ang) * 1.72, heroSmp.y + lerp(0.18, 0.52, u), 0.42 + Math.cos(ang) * 1.58);
      tgtLook.set(heroSmp.x + 0.14, heroSmp.y - 0.02, 0.44);
      state.activeCallouts.push(
        { text: 'GOLD = CHAIN WHEEL', worldPos: [heroSmp.x, heroSmp.y, 0.50], color: '#FDE047', forceY: 220 },
      );
    } else if (t < 75.20) {
      // Dramatic LOW-ANGLE UNDER-TRUSS DIVE looking UP at the electric motor, drive chain & giant 16T sprocket!
      const u = smoothstep(69.60, 70.65, t);
      const orb = smoothstep(70.65, 75.20, t);
      tgtPos.set(
        lerp(heroSmp.x + 0.85, spec.TOP_SP_CX + lerp(0.95, 0.25, orb), u),
        lerp(heroSmp.y + 0.52, spec.TOP_SP_CY + lerp(-0.55, -0.22, orb), u),
        lerp(1.85, lerp(2.55, 2.85, orb), u)
      );
      tgtLook.set(lerp(heroSmp.x + 0.14, spec.TOP_SP_CX + 0.42, u), lerp(heroSmp.y - 0.02, spec.TOP_SP_CY - 0.08, u), 0.18);
      if (u > 0.65) {
        state.activeCallouts.push(
          { text: 'ELECTRIC MOTOR & SPROCKET', worldPos: [spec.TOP_SP_CX + 0.68, spec.TOP_SP_CY - 0.14, 0.20], color: '#E2E8F0', forceY: 220 },
        );
      }
    } else if (t < 81.68) {
      // Bold 3/4 ISOMETRIC X-RAY ANGLE exposing BOTH outer gold wheel and inner cyan guide axle in rich 3D depth!
      const u = smoothstep(75.20, 76.25, t);
      const orb = smoothstep(76.25, 81.68, t);
      tgtPos.set(
        lerp(spec.TOP_SP_CX + 0.25, heroSmp.x + lerp(1.32, 0.78, orb), u),
        lerp(spec.TOP_SP_CY - 0.22, heroSmp.y + lerp(0.72, 0.26, orb), u),
        lerp(2.85, lerp(1.42, 1.72, orb), u)
      );
      tgtLook.set(lerp(spec.TOP_SP_CX + 0.42, heroSmp.x + 0.34, u), lerp(spec.TOP_SP_CY - 0.08, heroSmp.y - 0.04, u), 0.34);
      if (u > 0.65) {
        state.activeCallouts.push(
          { text: 'CYAN = SEPARATE GUIDE RAIL', worldPos: [heroSmp.cx, heroSmp.cy, 0.40], color: '#67E8F9', forceY: 220 },
        );
      }
    } else if (t < 94.20) {
      // Dynamic parallel climbing dolly tracking the hero step up the 30-degree incline
      const u = smoothstep(81.68, 94.20, t);
      const sweep = Math.sin(u * Math.PI) * 0.65;
      tgtPos.set(heroSmp.x + 0.15 + sweep, heroSmp.y + lerp(0.18, 0.56, u), lerp(2.35, 2.70, u));
      tgtLook.set(heroSmp.x + 0.18, heroSmp.y + 0.02, 0.38);
      state.activeCallouts.push(
        { text: 'GOLD CHAIN RAIL', worldPos: [heroSmp.x, heroSmp.y, 0.50], color: '#FDE047', forceY: 205 },
        { text: 'CYAN RAIL (LOWER)', worldPos: [heroSmp.cx, heroSmp.cy, 0.40], color: '#67E8F9', forceY: 310 },
      );
    } else if (t < 107.20) {
      // High 3/4 front-above mechanical angle watching solid stairs converge and flatten seamlessly into a level floor!
      const u = smoothstep(94.20, 107.20, t);
      const focusX = lerp(spec.X_TOP_START - 0.12, spec.X_TOP_START + 0.55, u);
      const arc = lerp(-0.28, 0.42, u);
      tgtPos.set(focusX + Math.sin(arc) * 2.35, spec.Y_TOP + lerp(0.55, 0.85, u), 0.30 + Math.cos(arc) * 2.15);
      tgtLook.set(focusX, spec.Y_TOP + 0.04, 0.35);
      if (t > 100.2) {
        state.activeCallouts.push(
          { text: 'BOTH RAILS LEVEL = FLAT FLOOR', worldPos: [spec.X_TOP_START + 0.45, spec.Y_TOP, 0.45], color: '#86EFAC', forceY: 215 },
        );
      }
    } else {
      // Dramatic SUBTERRANEAN SPROCKET PIT ORBIT plunging under the landing right beside the giant spinning 16T sprocket as steps flip upside-down!
      const u = smoothstep(107.20, 116.16, t);
      const orb = lerp(-0.35, 0.52, u);
      tgtPos.set(spec.TOP_SP_CX + 0.10 + Math.sin(orb) * 2.15, spec.TOP_SP_CY + lerp(0.28, -0.42, u), 0.28 + Math.cos(orb) * 2.05);
      tgtLook.set(spec.TOP_SP_CX + 0.06, spec.TOP_SP_CY - 0.12, 0.25);
    }
  }

  // ============================================================================
  // BEAT 7 (116.16 .. 151.40s): BAREFOOT HU TAO 1:1 STEP RIDE -> SLAPSTICK SORE-TOE HOP -> INTERLOCKING COMB PLATE!
  // ============================================================================
  else if (t < 151.40) {
    escalatorGroup.visible = true;
    mats.glassFront.opacity = 0.22;
    mats.skirtFront.opacity = 1.0;
    topAccessHatch.visible = true;
    frontMezzCornerGroup.visible = true;

    const isHazardDemo = t < 131.44;
    updateEscalatorMechanics(travelDist, { rigidStairBug: false, smoothTread: isHazardDemo });

    // Keep front handrail, front glass & front mezzanine railing completely clear during Beat 7 macros (ZERO glass wall splitting the frame!)
    hrFrontGroup.visible = false;
    glassFrontMesh.visible = false;
    frontMezzCornerGroup.visible = false;
    combPlateGroup.visible = !isHazardDemo;
    flatGapGroup.visible = isHazardDemo;

    if (isHazardDemo) {
      // Seamless barefoot Hu Tao (胡桃_barefoot.pmx) — starts ALREADY 100% on the dead-flat top landing (ZERO floating at t=116s!):
      //  116.16..122.40s : Coin glides under overhanging floor lip; barefoot Hu Tao rides 1:1 dead-flush on the flat step
      //  122.40..125.55s : DRAMATIC MACRO ZOOM-IN + SUSPENSEFUL SLOW-MO as bare right toes creep millimeter-by-millimeter UNDER the yellow-striped floor lip!
      //  125.55..126.10s : Instant startled gasp recoil (`toe_caught_gasp`) as toes wedge under the lip!
      //  126.10..128.45s : Fluid 2-pull weight-shifted tug-of-war (`toe_stuck_tug`): right hand grabs stuck knee, left arm counterbalances, back knee bends deep!
      //  128.45..129.25s : GROUNDED BACKWARD SIT-DOWN FALL (`pop_free_drop`): left bare foot stays IK-planted on the floor while hips drop straight down with real gravity & butt-impact bounce!
      //  129.25..131.44s : Sits cleanly ON TOP OF the step cradling & gently rubbing her sore bare right toes (`sit_rub_sore_toe`)!
      setHuTaoBarefoot(true);
      activeHero = huTaoBarefoot;
      topAccessHatch.visible = false;

      const slowStart = 122.40;
      const catchT = 125.55;
      const tugStart = 126.10;
      const popT = 128.45;
      const landT = 129.20;
      const catchTravel = integrateMonotonicTime(catchT, exactWindows) * V_CRUISE + phaseOffset;
      const rideX = (spec.X_COMB - 0.17) + (travelDist - catchTravel);

      // Dropped gold coin rides 1:1 on the flat step ahead of her bare feet and slips cleanly UNDER the overhanging floor lip!
      const coinX = rideX + 0.28;
      const coinUnder = smoothstep(spec.X_COMB - 0.02, spec.X_COMB + 0.12, coinX);
      coinMesh.visible = coinX < spec.X_COMB + 0.14;
      coinMesh.position.set(coinX, spec.H_FLOOR + 0.005 - coinUnder * 0.03, 0.24);
      coinMesh.rotation.z = -coinUnder * 0.5;

      if (t < catchT) {
        // Barefoot Hu Tao DEAD-FLUSH (0.000m!) on the flat moving step with VRMA Thinking (no Foot IK sole-height lift!)
        huTaoBarefoot.rootGroup.position.set(rideX + 0.04, spec.H_FLOOR, 0.02);
        charBvh = mocap.vrmaThink;
        charBvhTime = t - 116.16;
        charBvhUseHipsRoot = false;
        charFloorClampFn = () => spec.H_FLOOR - 0.008;
        charGroundMode = 'feet';
        charFace = t < catchT - 0.45 ? 'curious' : 'shock';
        lookYaw = -0.15;
        lookPitch = 0.25;
      } else if (t < tugStart) {
        // Real human mocap surprise2 recoil right as her bare right toes wedge under the overhanging floor lip!
        const recU = smoothstep(catchT, tugStart, t);
        huTaoBarefoot.rootGroup.position.set(lerp(spec.X_COMB - 0.17, spec.X_COMB - 0.22, recU), spec.H_FLOOR + 0.018, 0.02);
        footTargetL.set(lerp(spec.X_COMB - 0.23, spec.X_COMB - 0.42, recU), spec.H_FLOOR + 0.018, -0.09);
        footTargetR.set(spec.X_COMB - 0.02, spec.H_FLOOR + 0.018, 0.11);
        useFootIK = true;
        charBvh = mocap.surprise2;
        charBvhTime = (t - catchT) * 1.4;
        charFloorClampFn = () => spec.H_FLOOR;
        charGroundMode = 'feet';
        charFace = 'shock';
        lookPitch = 0.35;
        prevPosePatch = { bvhClip: mocap.vrmaThink, bvhTime: t - 116.16, face: 'shock' };
        poseBlendAlpha = clamp((t - catchT) / 0.28, 0, 1);
        impactBurstGroup.visible = true;
        impactBurstGroup.position.set(spec.X_COMB + 0.02, spec.H_FLOOR + 0.04, 0.13);
        impactBurstGroup.scale.setScalar(0.80 + Math.sin((t - catchT) * 26) * 0.22);
      } else if (t < popT) {
        // Real human mocap fear2 panic/pulling while stairs KEEP MOVING underneath her!
        // Planted left bare foot visibly slides slightly forward on the moving step and re-braces back while right bare toes stay wedged under the stationary lip!
        const braceU = smoothstep(tugStart, tugStart + 0.35, t);
        const pullWave = Math.max(0, Math.sin((t - tugStart) * 5.2));
        const stepSlipCycle = ((t - tugStart) * 1.45) % 1.0;
        const leftSlipX = stepSlipCycle < 0.72 ? lerp(-0.54, -0.40, stepSlipCycle / 0.72) : lerp(-0.40, -0.54, (stepSlipCycle - 0.72) / 0.28);
        const leftLiftY = stepSlipCycle >= 0.72 ? Math.sin(((stepSlipCycle - 0.72) / 0.28) * Math.PI) * 0.045 : 0.0;
        const hx = lerp(spec.X_COMB - 0.22, spec.X_COMB - 0.30, braceU) - pullWave * 0.07;
        huTaoBarefoot.rootGroup.position.set(hx, spec.H_FLOOR + 0.018, 0.02);
        footTargetL.set(spec.X_COMB + lerp(-0.42, leftSlipX, braceU), spec.H_FLOOR + 0.018 + leftLiftY, -0.09);
        footTargetR.set(spec.X_COMB - 0.02, spec.H_FLOOR + 0.018, 0.11);
        useFootIK = true;
        charBvh = mocap.fear2;
        charBvhTime = (t - tugStart) * 1.15;
        charFloorClampFn = () => spec.H_FLOOR;
        charGroundMode = 'feet';
        charFace = pullWave > 0.45 ? 'effort' : 'panic';
        lookPitch = 0.32;
        windSpeed = 0.40 + pullWave * 0.35;
        if (t < tugStart + 0.38) {
          prevPosePatch = { bvhClip: mocap.surprise2, bvhTime: (t - catchT) * 1.4, face: 'shock' };
          poseBlendAlpha = (t - tugStart) / 0.38;
        }
        if (t < tugStart + 0.35) {
          impactBurstGroup.visible = true;
          impactBurstGroup.position.set(spec.X_COMB + 0.02, spec.H_FLOOR + 0.04, 0.13);
          impactBurstGroup.scale.setScalar((1 - (t - tugStart) / 0.35) * 0.75);
        }
      } else {
        // HILARIOUS SLAPSTICK PAYOFF (100% DIFFERENT FROM BEATS 1 & 3!):
        // Bare right toes POP FREE -> REAL 120fps CMU ONE-FOOT HOP (hop_one_foot.bvh @ 8.0..11.5s) hopping on her left bare foot cradling her sore right foot!
        const hopT = t - popT;
        const hx = lerp(spec.X_COMB - 0.36, spec.X_COMB - 0.58, smoothstep(popT, popT + 1.2, t));
        const hYaw = lerp(Math.PI * 0.5, Math.PI * 0.28, smoothstep(popT, popT + 0.8, t));
        huTaoBarefoot.rootGroup.position.set(hx, spec.H_FLOOR, 0.04);
        huTaoBarefoot.rootGroup.rotation.set(0, hYaw, 0);
        charBvh = mocap.hopOneFoot;
        charBvhTime = 8.0 + hopT * 1.15;
        charBvhLoopMode = 'wrap';
        charBvhUseHipsRoot = true;
        charBvhUseHipsY = true;
        charFloorClampFn = () => spec.H_FLOOR;
        charGroundMode = 'clamp_only';
        charFace = hopT < 1.2 ? 'effort' : 'panic';
        lookYaw = -0.10;
        lookPitch = 0.18;
        windSpeed = 0.45;
        if (hopT < 0.42) {
          prevPosePatch = { bvhClip: mocap.fear2, bvhTime: (t - tugStart) * 1.15, bvhUseHipsRoot: false, bvhUseHipsY: false, floorSurfaceYFn: () => spec.H_FLOOR, groundMode: 'feet', face: 'panic' };
          poseBlendAlpha = hopT / 0.42;
        }
      }

      // CINEMATIC CAMERA:
      //  116.16..122.40s : Low establishing 3/4 macro tracking coin & dead-flush bare feet on flat step
      //  122.40..125.55s : DRAMATIC SLOW-MO MACRO ZOOM-IN straight onto creeping bare toes + yellow floor lip (Dutch tension tilt!)
      //  125.55..128.45s : Dynamic spring pullback revealing full-body gasp & deep-knee tug-of-war (wedged toes STILL visible!)
      //  128.45..131.44s : Smooth tracking onto hilarious one-footed bare-toe hopping reaction!
      if (t < slowStart) {
        const m = smoothstep(116.16, slowStart, t);
        tgtPos.set(lerp(spec.X_COMB + 0.38, spec.X_COMB + 0.20, m), spec.H_FLOOR + lerp(0.34, 0.24, m), lerp(1.32, 1.08, m));
        tgtLook.set(lerp(rideX + 0.14, spec.X_COMB - 0.04, m), spec.H_FLOOR + 0.04, 0.08);
      } else if (t < catchT) {
        const zU = smoothstep(slowStart, catchT, t);
        tgtPos.set(lerp(spec.X_COMB + 0.20, spec.X_COMB + 0.06, zU), spec.H_FLOOR + lerp(0.24, 0.14, zU), lerp(1.08, 0.64, zU));
        tgtLook.set(lerp(spec.X_COMB - 0.04, spec.X_COMB - 0.01, zU), spec.H_FLOOR + 0.035, 0.10);
        state.camRoll = 0.045 * zU;
      } else if (t < popT) {
        const pullU = smoothstep(catchT, catchT + 0.60, t);
        const holdU = smoothstep(catchT + 0.60, popT, t);
        tgtPos.set(
          lerp(spec.X_COMB + 0.06, spec.X_COMB + lerp(0.32, 0.44, holdU), pullU),
          spec.H_FLOOR + lerp(0.14, lerp(0.96, 1.02, holdU), pullU),
          lerp(0.64, lerp(2.40, 2.52, holdU), pullU)
        );
        tgtLook.set(lerp(spec.X_COMB - 0.01, spec.X_COMB - 0.26, pullU), spec.H_FLOOR + lerp(0.035, 0.68, pullU), 0.06);
        state.camRoll = 0.045 * (1 - pullU);
      } else {
        const sU = smoothstep(popT, 130.60, t);
        tgtPos.set(lerp(spec.X_COMB + 0.44, spec.X_COMB + 0.36, sU), spec.H_FLOOR + lerp(1.02, 1.05, sU), lerp(2.52, 2.75, sU));
        tgtLook.set(lerp(spec.X_COMB - 0.26, spec.X_COMB - 0.52, sU), spec.H_FLOOR + lerp(0.68, 0.72, sU), 0.04);
      }
    } else {
      // REALISTIC COIN PHYSICS: rides 1:1 on the moving step cleats -> comb teeth gently scoop it UP onto the stationary comb plate -> friction IMMEDIATELY STOPS IT right on the stationary plate (NEVER slides across stationary floor!)
      const coinStartTravel = integrateMonotonicTime(138.2, exactWindows) * V_CRUISE + phaseOffset;
      const rawCoinX = (spec.X_COMB - 0.52) + (travelDist - coinStartTravel);
      const combEdgeX = spec.X_COMB - 0.04;
      const coinRestX = spec.X_COMB + 0.10;
      let cx;
      if (rawCoinX < combEdgeX) {
        cx = Math.max(spec.X_COMB - 0.52, rawCoinX);
      } else {
        // Gentle scoop onto stationary yellow comb stripe, then rapid friction deceleration to a dead stop at coinRestX!
        const over = rawCoinX - combEdgeX;
        const span = coinRestX - combEdgeX;
        const decelU = 1.0 - Math.exp(-over / (span * 0.55));
        cx = combEdgeX + span * decelU;
      }
      const scoopLift = smoothstep(spec.X_COMB - 0.09, spec.X_COMB + 0.03, cx) * 0.015;
      coinMesh.visible = true;
      coinMesh.position.set(cx, spec.H_FLOOR + 0.004 + scoopLift, 0.28);
      coinMesh.rotation.z = smoothstep(spec.X_COMB - 0.09, spec.X_COMB - 0.01, cx) * (1 - smoothstep(spec.X_COMB + 0.01, spec.X_COMB + 0.06, cx)) * 0.14;

      const combCrossT = 146.20;
      const crossTravel = integrateMonotonicTime(combCrossT, exactWindows) * V_CRUISE + phaseOffset;
      const stepRideX = (spec.X_COMB + 0.08) + (travelDist - crossTravel);
      const combDeckY = (x) => spec.H_FLOOR + smoothstep(spec.X_COMB - 0.06, spec.X_COMB + 0.04, x) * 0.0145;

      shoelaceGroup.visible = true;
      attachLaceMode = 'comb';

      if (t < combCrossT) {
        // Riding 1:1 with the moving grooved step straight across the comb plate using VRMA LookAround (steps cleanly ON TOP of comb plate!)
        const sy = combDeckY(stepRideX);
        huTao.rootGroup.position.set(stepRideX, sy, 0.0);
        footTargetL.set(stepRideX - 0.04, combDeckY(stepRideX - 0.04), -0.105);
        footTargetR.set(stepRideX + 0.06, combDeckY(stepRideX + 0.06), 0.105);
        useFootIK = true;
        charBvh = mocap.vrmaLook;
        charBvhTime = (t - 131.44) * 0.8;
        charFloorClampFn = combDeckY;
        charGroundMode = 'feet';
        charFace = 'curious';
        lookYaw = -0.12;
        lookPitch = 0.26;
      } else if (t < 149.10) {
        // REAL 120fps CMU casual human walk stepping naturally off the comb plate onto the solid marble floor!
        const wU = smoothstep(combCrossT, 149.10, t);
        const wx = lerp(spec.X_COMB + 0.08, spec.X_COMB + 0.88, wU);
        huTao.rootGroup.position.set(wx, combDeckY(wx), 0.0);
        charBvh = mocap.walkCasual;
        charBvhTime = (t - combCrossT) * 1.0;
        charBvhLoopMode = 'wrap';
        charBvhUseHipsRoot = true;
        charFloorClampFn = combDeckY;
        charGroundMode = 'feet';
        charFace = 'playful_grin';
        lookYaw = -0.12;
        if (t < combCrossT + 0.45) {
          prevPosePatch = { bvhClip: mocap.vrmaLook, bvhTime: (t - 131.44) * 0.8, bvhUseHipsRoot: false, face: 'curious' };
          poseBlendAlpha = (t - combCrossT) / 0.45;
        }
      } else {
        // Stands upright relieved & smug on the solid marble landing using REAL HUMAN MOCAP (relief.bvh) + exact 0.000m grounding!
        const sx = spec.X_COMB + 0.88;
        const syaw = lerp(Math.PI * 0.5, Math.PI * 0.30, smoothstep(149.10, 150.60, t));
        huTao.rootGroup.position.set(sx, spec.H_FLOOR, 0.0);
        huTao.rootGroup.rotation.set(0, syaw, 0);
        charBvh = mocap.relief;
        charBvhTime = t - 149.10;
        charBvhUseHipsRoot = true;
        charFloorClampFn = () => spec.H_FLOOR;
        charGroundMode = 'feet';
        charFace = 'wink_proud';
        lookYaw = -0.10;
        if (t < 149.65) {
          prevPosePatch = { bvhClip: mocap.walkCasual, bvhTime: (t - combCrossT) * 1.0, bvhLoopMode: 'wrap', bvhUseHipsRoot: true, face: 'playful_grin' };
          poseBlendAlpha = (t - 149.10) / 0.55;
        }
      }

      // CREATIVE BEAT 7B CAMERAS: steep 50-deg overhead engineering macro over the zero-clipping comb teeth -> shoe/coin level sweep -> front-3/4 smug wink portrait!
      if (t < 138.0) {
        const m = smoothstep(131.44, 138.0, t);
        tgtPos.set(spec.X_COMB + lerp(-0.22, 0.14, m), spec.H_FLOOR + lerp(0.86, 0.62, m), lerp(0.72, 0.82, m));
        tgtLook.set(spec.X_COMB - 0.03, spec.H_FLOOR + 0.00, 0.02);
      } else if (t < 145.6) {
        const m = smoothstep(138.0, 145.6, t);
        tgtPos.set(spec.X_COMB + lerp(0.14, 0.62, m), spec.H_FLOOR + lerp(0.62, 0.28, m), lerp(0.82, 1.04, m));
        tgtLook.set(spec.X_COMB + lerp(-0.03, 0.04, m), spec.H_FLOOR + 0.01, 0.08);
      } else {
        const p = smoothstep(145.6, 151.40, t);
        const hxCur = huTao.rootGroup.position.x;
        tgtPos.set(spec.X_COMB + lerp(0.62, 1.85, p), spec.H_FLOOR + lerp(0.28, 1.28, p), lerp(1.04, 2.22, p));
        tgtLook.set(lerp(spec.X_COMB + 0.04, hxCur + 0.02, p), spec.H_FLOOR + lerp(0.01, 0.78, p), 0.0);
      }
    }
  }

  // ============================================================================
  // BEAT 8 (151.40 .. 164.24s): VIBRANT SUNLIT MALL ATRIUM CUTAWAY HERO FINALE!
  // ============================================================================
  else {
    escalatorGroup.visible = true;
    const finS = spec.s3 - 0.75 + (t - 151.40) * 0.52;
    const finTravel = finS - HERO_STEP_IDX * spec.STEP_PITCH;
    updateEscalatorMechanics(finTravel, { rigidStairBug: false });

    mats.glassFront.opacity = 0.14;
    mats.skirtFront.opacity = 0.0;
    skirtFrontMesh.visible = false;
    topAccessHatch.visible = true;
    // Keep front mezzanine railing tucked away during the sweeping cutaway finale so ZERO wood/glass bar ever swings across the lens!
    frontMezzCornerGroup.visible = false;

    const u = smoothstep(151.40, 164.24, t);
    const arriveT = 155.80;
    const fx = spec.X_COMB + 1.15;

    if (t < arriveT) {
      // Hu Tao steps smoothly off the working escalator onto the sunlit 2nd-floor landing
      const rU = smoothstep(151.40, arriveT, t);
      const sx = lerp(spec.X_COMB + 0.32, fx, rU);
      const syaw = lerp(Math.PI * 0.42, Math.PI * 0.10, smoothstep(0.60, 1.0, rU));
      huTao.rootGroup.position.set(sx, spec.H_FLOOR, -0.12);
      huTao.rootGroup.rotation.set(0, syaw, 0);
      charBvh = mocap.walkCasual;
      charBvhTime = (t - 151.40) * 0.95;
      charBvhLoopMode = 'wrap';
      charBvhUseHipsRoot = true;
      charFloorClampFn = () => spec.H_FLOOR;
      charGroundMode = 'feet';
      charFace = 'playful_grin';
      lookYaw = -0.14;
    } else if (t < 159.80) {
      // CRYSTAL-CLEAR ENDING ACTING #1: Blissful wide-arms "ahhh, zero cardio!" stretch (Relax.vrma)
      const syaw = Math.PI * 0.10;
      huTao.rootGroup.position.set(fx, spec.H_FLOOR, -0.12);
      huTao.rootGroup.rotation.set(0, syaw, 0);
      charBvh = mocap.vrmaRelax;
      charBvhTime = (t - arriveT) * 0.75;
      charBvhLoopMode = 'pingpong';
      charBvhUseHipsRoot = true;
      charFloorClampFn = () => spec.H_FLOOR;
      charGroundMode = 'feet';
      charFace = 'laugh_joy';
      lookYaw = 0.0;
      if (t < arriveT + 0.55) {
        prevPosePatch = { bvhClip: mocap.walkCasual, bvhTime: (t - 151.40) * 0.95, bvhLoopMode: 'wrap', bvhUseHipsRoot: true, face: 'playful_grin', lookYaw: -0.14 };
        poseBlendAlpha = (t - arriveT) / 0.55;
      }
    } else {
      // CRYSTAL-CLEAR ENDING ACTING #2: Unmistakable deadpan open-palms "ta-da / what can you do?!" shrug HELD cleanly through the final punchline! (Goodbye.vrma)
      const syaw = Math.PI * 0.10;
      huTao.rootGroup.position.set(fx, spec.H_FLOOR, -0.12);
      huTao.rootGroup.rotation.set(0, syaw, 0);
      charBvh = mocap.vrmaGoodbye;
      charBvhTime = Math.min(1.25, 0.25 + (t - 159.80) * 0.42);
      charBvhLoopMode = 'clamp';
      charBvhUseHipsRoot = true;
      charFloorClampFn = () => spec.H_FLOOR;
      charGroundMode = 'feet';
      charFace = t < 161.8 ? 'smug_amused' : 'wink_proud';
      lookYaw = 0.0;
      if (t < 160.40) {
        prevPosePatch = { bvhClip: mocap.vrmaRelax, bvhTime: (t - arriveT) * 0.75, bvhLoopMode: 'pingpong', bvhUseHipsRoot: true, face: 'laugh_joy' };
        poseBlendAlpha = (t - 159.80) / 0.60;
      }
    }

    const orbitA = lerp(-0.22, 0.16, u);
    const orbitR = lerp(6.8, 4.15, smoothstep(0.28, 0.85, u));
    const lookX = lerp(0.95, fx - 0.10, smoothstep(0.28, 0.82, u));
    const lookY = lerp(1.55, spec.H_FLOOR + 0.72, smoothstep(0.28, 0.82, u));
    tgtPos.set(lookX + Math.sin(orbitA) * orbitR, lerp(2.25, spec.H_FLOOR + 1.25, u), Math.cos(orbitA) * orbitR);
    tgtLook.set(lookX, lookY, -0.35);
  }

  // ---------------- APPLY ACTIVE HU TAO (SHOD OR BAREFOOT) WORLD-SPACE IK & SMOOTH ACTING ----------------
  const pedalTargets = useFootIK
    ? { left: footTargetL.clone(), right: footTargetR.clone() }
    : (useLeftFootOnlyIK ? { left: footTargetL.clone(), right: null } : null);

  applyGroundedChar(activeHero, {
    action: charAction,
    bvhClip: charBvh,
    bvhTime: charBvhTime,
    bvhLoopMode: charBvhLoopMode,
    bvhUseHipsRoot: charBvhUseHipsRoot,
    bvhUseHipsY: charBvhUseHipsY,
    bvhYawRefTime: charBvhYawRefTime,
    floorSurfaceYFn: charFloorClampFn,
    groundMode: charGroundMode,
    face: charFace,
    lookYaw,
    lookPitch,
    pedalWorldTargets: pedalTargets,
    footSlopeAngles: footSlopes,
    gripWorldTargets: null,
    stridePhase,
    windSpeed,
    prevPosePatch,
    poseBlendAlpha,
  });

  // Update live physically-attached dangling red shoelace anchored in shod Hu Tao's ACTUAL right foot forward frame!
  if (attachLaceMode === 'comb') {
    huTao.rootGroup.updateMatrixWorld(true);
    const rAnk = huTao.bones['右足首D'] || huTao.bones['右足首'];
    const rFootFwd = new THREE.Vector3(1, 0, 0);
    if (rAnk) {
      const qFoot = new THREE.Quaternion();
      huTao.rootGroup.getWorldQuaternion(qFoot);
      rFootFwd.set(0, 0, 1).applyQuaternion(qFoot).setY(0).normalize();
    }
    const rSide = new THREE.Vector3(-rFootFwd.z, 0, rFootFwd.x);
    const ankPos = rAnk
      ? rAnk.getWorldPosition(new THREE.Vector3())
      : new THREE.Vector3(spec.X_COMB - 0.16, spec.H_FLOOR + 0.065, 0.11);
    const shoeStart = ankPos.clone().addScaledVector(rFootFwd, 0.070).add(new THREE.Vector3(0, -0.028, 0));
    const tip = shoeStart.clone().addScaledVector(rFootFwd, 0.21).addScaledVector(rSide, -0.015);
    const sweepLift = smoothstep(spec.X_COMB - 0.10, spec.X_COMB + 0.03, tip.x) * 0.010;
    tip.y = spec.H_FLOOR + 0.005 + sweepLift;
    const mid = shoeStart.clone().lerp(tip, 0.52).addScaledVector(rSide, 0.022);
    mid.y = spec.H_FLOOR + 0.004 + sweepLift;
    updateAttachedShoelace(shoeStart, mid, tip);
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
  // Dynamic anime speed lines during high-speed rubber-belt slip-and-slide!
  if (state.speedLinesAlpha > 0.02) {
    ctx.save();
    ctx.strokeStyle = `rgba(255, 255, 255, ${state.speedLinesAlpha * 0.72})`;
    const cx = width * 0.5;
    const cy = height * 0.45;
    const count = 30;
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

  // Minimalist HUD: ZERO slow-mo speed badges, ZERO obvious labels — ONLY cutaway color keys!
  for (const c of state.activeCallouts) {
    const p = state.camPos.clone().set(c.worldPos[0], c.worldPos[1], c.worldPos[2]).project(camera);
    const sx = (p.x * 0.5 + 0.5) * width;
    const sy = (-p.y * 0.5 + 0.5) * height;
    const badgeX = clamp(sx + 120, 290, width - 290);
    const badgeY = c.forceY ?? clamp(sy - 360, 180, 340);
    drawCalloutPill(ctx, c.text, sx, sy, badgeX, badgeY, {
      bgColor: c.color || '#ffffff',
      fontSize: 36,
    });
  }
}
