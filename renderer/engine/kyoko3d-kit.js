import * as THREE from '../../node_modules/three/build/three.module.js';

export const KYOKO_COLORS = {
  // Warm deep indigo-umber ink (Ghibli painterly linework, never harsh pure black)
  ink: 0x2a2438,
  skyTop: '#3578BC',
  skyMid: '#7BBCE8',
  skyHorizon: '#F9E4C8',
  cloudTop: 0xfff8ec,
  cloudShadow: 0x8ea7cf,
  aluminum: 0xf2efe9,
  aluminumRib: 0xc5cedb,
  liveryBlue: 0x2d5fa8,
  liveryGold: 0xe8a838,
  cabinWall: 0xf7efe0,
  cabinSeat: 0x3b638f,
  cabinCushion: 0x4b77a8,
  cabinTrim: 0x2a4566,
  glass: 0x8fd6f2,
  dangerRed: 0xe53935,
  safeGreen: 0x3da35d,
  accentYellow: 0xf5b82e,
  accentOrange: 0xf27d32,
  accentBlue: 0x2e86de,
};

/**
 * Custom 3D Studio Ghibli Painterly Cel + Warm Golden Rim + Cool Indigo Shadow Shader.
 * Shadows shift toward cool lavender-blue (classic Ghibli color theory), highlights
 * catch warm golden sunlight, and silhouettes pick up a dreamy atmospheric Fresnel rim.
 */
export function createGhibliMaterial(colorHex, opts = {}) {
  const {
    opacity = 1.0,
    transparent = opacity < 1.0,
    side = THREE.FrontSide,
    rimStrength = 0.34,
    rimColor = 0xfff1d0,
    shadowTint = 0x5c6894,
    painterly = 0.04,
    depthWrite = !transparent,
  } = opts;

  return new THREE.ShaderMaterial({
    transparent,
    depthWrite,
    side,
    uniforms: {
      uColor: { value: new THREE.Color(colorHex) },
      uLightDir: { value: new THREE.Vector3(0.58, 0.72, 0.38).normalize() },
      uSunColor: { value: new THREE.Color(0xfff5de) },
      uShadowTint: { value: new THREE.Color(shadowTint) },
      uRimColor: { value: new THREE.Color(rimColor) },
      uRimStrength: { value: rimStrength },
      uPainterly: { value: painterly },
      uOpacity: { value: opacity },
    },
    vertexShader: `
      varying vec3 vNormalW;
      varying vec3 vWorldPos;
      void main() {
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        vNormalW = normalize(mat3(modelMatrix) * normal);
        gl_Position = projectionMatrix * viewMatrix * wp;
      }
    `,
    fragmentShader: `
      uniform vec3 uColor;
      uniform vec3 uLightDir;
      uniform vec3 uSunColor;
      uniform vec3 uShadowTint;
      uniform vec3 uRimColor;
      uniform float uRimStrength;
      uniform float uPainterly;
      uniform float uOpacity;

      varying vec3 vNormalW;
      varying vec3 vWorldPos;

      float hash(vec3 p) {
        p = fract(p * 0.3183099 + 0.1);
        p *= 17.0;
        return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
      }

      void main() {
        vec3 N = normalize(vNormalW);
        vec3 V = normalize(cameraPosition - vWorldPos);
        vec3 L = normalize(uLightDir);

        // Smooth painterly gouache variation (zero pixelation)
        float brush = (sin(vWorldPos.x * 4.5 + vWorldPos.y * 3.2) * cos(vWorldPos.z * 4.1 - vWorldPos.y * 2.7)) * uPainterly;
        float ndl = dot(N, L) + brush;

        // Smooth 3-band Ghibli cel ramp (soft transition, never harsh binary)
        float litBand = smoothstep(0.05, 0.24, ndl);
        float hiBand = smoothstep(0.58, 0.78, ndl);

        // Cool lavender-indigo shadow vs warm sunlit base
        vec3 shadowCol = mix(uColor * 0.62, uColor * uShadowTint * 1.12, 0.52);
        vec3 midCol = uColor * mix(vec3(1.0), uSunColor, 0.14);
        vec3 hiCol = mix(midCol, uSunColor, 0.20);

        vec3 col = mix(shadowCol, midCol, litBand);
        col = mix(col, hiCol, hiBand);

        // Subtle sky-bounce light on upward faces
        float upBounce = clamp(N.y * 0.5 + 0.5, 0.0, 1.0);
        col += vec3(0.04, 0.06, 0.09) * upBounce * (1.0 - litBand);

        // Golden-hour Fresnel rim light (signature 3D Ghibli silhouette glow)
        float fresnel = pow(1.0 - max(dot(N, V), 0.0), 2.8);
        float rimMask = smoothstep(-0.2, 0.6, ndl);
        col += uRimColor * fresnel * uRimStrength * (0.35 + 0.65 * rimMask);

        gl_FragColor = vec4(col, uOpacity);
      }
    `,
  });
}

// Alias for compatibility with existing episodes
export const createToonMaterial = createGhibliMaterial;

/**
 * Add subtle Ghibli painterly ink outlines (warm deep indigo-umber).
 */
export function addInkOutlines(mesh, opts = {}) {
  const {
    thresholdAngle = 28,
    inkColor = KYOKO_COLORS.ink,
    hull = false,
    hullScale = 1.028,
    edgeOpacity = 0.72,
  } = opts;

  if (thresholdAngle !== null) {
    const edges = new THREE.EdgesGeometry(mesh.geometry, thresholdAngle);
    const lineMat = new THREE.LineBasicMaterial({
      color: inkColor,
      transparent: edgeOpacity < 1.0,
      opacity: edgeOpacity,
    });
    const lines = new THREE.LineSegments(edges, lineMat);
    lines.name = '__inkEdges';
    mesh.add(lines);
  }

  if (hull) {
    const hullMat = new THREE.MeshBasicMaterial({
      color: inkColor,
      side: THREE.BackSide,
      transparent: true,
      opacity: 0.85,
    });
    const hullMesh = new THREE.Mesh(mesh.geometry, hullMat);
    hullMesh.scale.setScalar(hullScale);
    hullMesh.name = '__inkHull';
    mesh.add(hullMesh);
  }

  return mesh;
}

export function makeOutlinedMesh(geometry, color, matOpts = {}, outlineOpts = {}) {
  const mat = createGhibliMaterial(color, matOpts);
  const mesh = new THREE.Mesh(geometry, mat);
  addInkOutlines(mesh, outlineOpts);
  return mesh;
}

/**
 * Warm golden-hour Ghibli studio lighting + subtle atmospheric depth fog.
 */
export function setupKyokoLighting(scene) {
  const hemi = new THREE.HemisphereLight(0xfff5e4, 0x7b8fb8, 1.1);
  hemi.position.set(0, 24, 0);
  scene.add(hemi);

  const sun = new THREE.DirectionalLight(0xfff0d4, 1.25);
  sun.position.set(12, 16, 10);
  scene.add(sun);

  const rim = new THREE.DirectionalLight(0x9ec8f5, 0.45);
  rim.position.set(-10, 4, -12);
  scene.add(rim);

  return { hemi, sun, rim };
}

/**
 * Volumetric 3D Studio Ghibli Cumulus Cloud Tower:
 * Sculpted multi-puff cumulus with warm cream sunlit crowns & soft periwinkle undersides.
 */
export function createGhibliCumulusCloud(scale = 1.0, seed = 1) {
  const group = new THREE.Group();
  const puffs = [
    [0.0, 0.25, 0.0, 1.35],
    [-1.15, -0.08, 0.15, 1.05],
    [1.18, -0.05, -0.1, 1.08],
    [-0.55, 0.78, -0.08, 0.92],
    [0.58, 0.68, 0.12, 0.88],
    [0.08, 1.18, 0.0, 0.72],
    [-1.95, -0.32, 0.05, 0.74],
    [1.92, -0.28, -0.05, 0.76],
    [0.0, -0.35, 0.45, 0.95],
  ];

  const mat = createGhibliMaterial(0xfffaf0, {
    rimStrength: 0.45,
    rimColor: 0xfff6dc,
    shadowTint: 0x7d97c4,
    painterly: 0.03,
  });

  puffs.forEach(([x, y, z, r], i) => {
    const jitter = Math.sin(seed * 7.3 + i * 2.1) * 0.12;
    const geo = new THREE.SphereGeometry(r * (1 + jitter * 0.3), 18, 14);
    const m = new THREE.Mesh(geo, mat);
    m.position.set(x + jitter, y, z);
    m.scale.set(1.18, 0.84, 0.88);
    group.add(m);
  });

  group.scale.setScalar(scale);
  return group;
}

export const createCartoonCloud = createGhibliCumulusCloud;

/**
 * 3D Glowing Volumetric Arrow for true 3D spatial force visualization.
 */
export function create3DArrow(color = KYOKO_COLORS.accentOrange, length = 1.0, radius = 0.065) {
  const group = new THREE.Group();
  const shaftLen = length * 0.62;
  const headLen = length * 0.38;

  const shaftGeo = new THREE.CylinderGeometry(radius, radius, shaftLen, 14);
  const shaft = makeOutlinedMesh(shaftGeo, color, { rimStrength: 0.5 }, { thresholdAngle: null, hull: true, hullScale: 1.08 });
  shaft.position.y = shaftLen / 2;
  group.add(shaft);

  const headGeo = new THREE.ConeGeometry(radius * 2.35, headLen, 14);
  const head = makeOutlinedMesh(headGeo, color, { rimStrength: 0.5 }, { thresholdAngle: null, hull: true, hullScale: 1.08 });
  head.position.y = shaftLen + headLen / 2;
  group.add(head);

  return group;
}

export function projectToScreen(worldPos, camera, width, height) {
  const v = worldPos.clone().project(camera);
  return {
    x: (v.x * 0.5 + 0.5) * width,
    y: (-v.y * 0.5 + 0.5) * height,
    visible: v.z >= -1 && v.z <= 1,
  };
}

// ---------- Math & Easing Helpers ----------

export const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
export const clamp01 = (v) => clamp(v, 0, 1);
export const lerp = (a, b, t) => a + (b - a) * t;
export const invLerp = (a, b, v) => clamp01((v - a) / Math.max(b - a, 1e-6));

export function easeInOutCubic(t) {
  t = clamp01(t);
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

export function easeOutCubic(t) {
  t = clamp01(t);
  return 1 - Math.pow(1 - t, 3);
}

export function easeOutBack(t, c1 = 1.70158) {
  t = clamp01(t);
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
}

export function getBeatState(timeline, beatId, t) {
  const b = timeline.beats.find((x) => x.id === beatId);
  if (!b) return { active: false, progress: 0, elapsed: 0, duration: 1, started: false, ended: false };
  const duration = Math.max(b.end - b.start, 0.001);
  const elapsed = t - b.start;
  const progress = clamp01(elapsed / duration);
  return {
    active: t >= b.start && t < b.end,
    started: t >= b.start,
    ended: t >= b.end,
    progress,
    elapsed,
    duration,
    start: b.start,
    end: b.end,
  };
}

export function applyCameraKeyframes(camera, keyframes, t) {
  if (!keyframes.length) return;
  if (t <= keyframes[0].t) {
    camera.position.set(...keyframes[0].pos);
    camera.lookAt(...keyframes[0].look);
    return;
  }
  const last = keyframes[keyframes.length - 1];
  if (t >= last.t) {
    camera.position.set(...last.pos);
    camera.lookAt(...last.look);
    return;
  }

  for (let i = 0; i < keyframes.length - 1; i++) {
    const a = keyframes[i];
    const b = keyframes[i + 1];
    if (t >= a.t && t <= b.t) {
      const k = easeInOutCubic((t - a.t) / Math.max(b.t - a.t, 1e-4));
      camera.position.set(
        lerp(a.pos[0], b.pos[0], k),
        lerp(a.pos[1], b.pos[1], k),
        lerp(a.pos[2], b.pos[2], k)
      );
      camera.lookAt(
        lerp(a.look[0], b.look[0], k),
        lerp(a.look[1], b.look[1], k),
        lerp(a.look[2], b.look[2], k)
      );
      return;
    }
  }
}
