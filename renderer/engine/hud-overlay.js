import { clamp01, easeOutBack } from './kyoko3d-kit.js';

/**
 * Draw lush Studio Ghibli cerulean-to-warm-apricot sky with soft golden sun bloom.
 */
export function drawSkyBackdrop(ctx, w, h, opts = {}) {
  const {
    top = '#2D6FB7',
    mid = '#6EB3E4',
    horizon = '#F8E3C6',
    sunX = w * 0.78,
    sunY = h * 0.22,
  } = opts;
  const grad = ctx.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0.0, top);
  grad.addColorStop(0.56, mid);
  grad.addColorStop(0.88, '#C8E3F6');
  grad.addColorStop(1.0, horizon);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, w, h);

  // Soft golden-hour atmospheric sun halo
  const sunGrad = ctx.createRadialGradient(sunX, sunY, w * 0.02, sunX, sunY, w * 0.62);
  sunGrad.addColorStop(0.0, 'rgba(255, 250, 224, 0.85)');
  sunGrad.addColorStop(0.28, 'rgba(255, 236, 188, 0.32)');
  sunGrad.addColorStop(1.0, 'rgba(255, 236, 188, 0.0)');
  ctx.fillStyle = sunGrad;
  ctx.fillRect(0, 0, w, h);
}

/**
 * Draw a bold black-outlined 2D force/flow arrow (Kyoko3D diagram style).
 */
export function drawForceArrow(ctx, x1, y1, x2, y2, opts = {}) {
  const {
    color = '#2979FF',
    stroke = '#111318',
    shaftWidth = 14,
    headLength = 34,
    headWidth = 34,
    alpha = 1.0,
    dashed = false,
  } = opts;

  if (alpha <= 0.01) return;
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len = Math.hypot(dx, dy);
  if (len < 6) return;

  const angle = Math.atan2(dy, dx);
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.translate(x1, y1);
  ctx.rotate(angle);

  if (dashed) {
    ctx.setLineDash([16, 10]);
    ctx.strokeStyle = stroke;
    ctx.lineWidth = shaftWidth + 6;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(len - headLength * 0.7, 0);
    ctx.stroke();

    ctx.strokeStyle = color;
    ctx.lineWidth = shaftWidth;
    ctx.stroke();
    ctx.setLineDash([]);
  } else {
    const bodyLen = Math.max(0, len - headLength);
    ctx.beginPath();
    ctx.moveTo(0, -shaftWidth / 2);
    ctx.lineTo(bodyLen, -shaftWidth / 2);
    ctx.lineTo(bodyLen, -headWidth / 2);
    ctx.lineTo(len, 0);
    ctx.lineTo(bodyLen, headWidth / 2);
    ctx.lineTo(bodyLen, shaftWidth / 2);
    ctx.lineTo(0, shaftWidth / 2);
    ctx.closePath();

    ctx.fillStyle = color;
    ctx.fill();
    ctx.lineWidth = 4.5;
    ctx.strokeStyle = stroke;
    ctx.lineJoin = 'round';
    ctx.stroke();
  }

  ctx.restore();
}

/**
 * Draw Kyoko3D's dashed red stress lines curving around a window/joint + glowing red hotspots.
 */
export function drawStressLines(ctx, curves, hotspots, opts = {}) {
  const {
    color = '#E53935',
    dashOffset = 0,
    lineWidth = 7,
    alpha = 1.0,
    pulse = 1.0,
  } = opts;
  if (alpha <= 0.01) return;

  ctx.save();
  ctx.globalAlpha = alpha;

  // Dashed stress curves with dark outline underneath for pop
  for (const pts of curves) {
    if (pts.length < 2) continue;
    ctx.beginPath();
    ctx.moveTo(pts[0].x, pts[0].y);
    for (let i = 1; i < pts.length; i++) {
      ctx.lineTo(pts[i].x, pts[i].y);
    }
    ctx.setLineDash([22, 14]);
    ctx.lineDashOffset = -dashOffset;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    ctx.strokeStyle = '#111318';
    ctx.lineWidth = lineWidth + 4.5;
    ctx.stroke();

    ctx.strokeStyle = color;
    ctx.lineWidth = lineWidth;
    ctx.stroke();
  }
  ctx.setLineDash([]);

  // Glowing red stress concentration hotspots
  for (const h of hotspots) {
    const r = (h.r || 44) * (0.9 + 0.16 * Math.sin(pulse * 8));
    const grad = ctx.createRadialGradient(h.x, h.y, 4, h.x, h.y, r);
    grad.addColorStop(0, 'rgba(255, 40, 40, 0.95)');
    grad.addColorStop(0.45, 'rgba(229, 57, 53, 0.55)');
    grad.addColorStop(1, 'rgba(229, 57, 53, 0.0)');
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(h.x, h.y, r, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = '#FF5252';
    ctx.beginPath();
    ctx.arc(h.x, h.y, 10, 0, Math.PI * 2);
    ctx.fill();
  }

  ctx.restore();
}

/**
 * Draw bold Kyoko3D Red "X" or Green Checkmark badge with thick black & white outlines.
 */
export function drawStatusBadge(ctx, type, x, y, size = 110, progress = 1.0) {
  if (progress <= 0.01) return;
  const scale = easeOutBack(clamp01(progress), 1.9);
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(scale, scale);

  if (type === 'x') {
    const r = size * 0.44;
    ctx.lineCap = 'round';
    // Black outer stroke
    ctx.strokeStyle = '#111318';
    ctx.lineWidth = size * 0.30;
    ctx.beginPath();
    ctx.moveTo(-r, -r);
    ctx.lineTo(r, r);
    ctx.moveTo(r, -r);
    ctx.lineTo(-r, r);
    ctx.stroke();

    // Crisp white inner rim
    ctx.strokeStyle = '#FFFFFF';
    ctx.lineWidth = size * 0.22;
    ctx.stroke();

    // Bold red X fill
    ctx.strokeStyle = '#E53935';
    ctx.lineWidth = size * 0.14;
    ctx.stroke();
  } else if (type === 'check') {
    // Circle badge
    ctx.beginPath();
    ctx.arc(0, 0, size * 0.5, 0, Math.PI * 2);
    ctx.fillStyle = '#43A047';
    ctx.fill();
    ctx.lineWidth = 7;
    ctx.strokeStyle = '#111318';
    ctx.stroke();

    // White checkmark
    ctx.beginPath();
    ctx.moveTo(-size * 0.23, size * 0.02);
    ctx.lineTo(-size * 0.06, size * 0.2);
    ctx.lineTo(size * 0.25, -size * 0.18);
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.strokeStyle = '#111318';
    ctx.lineWidth = size * 0.17;
    ctx.stroke();

    ctx.strokeStyle = '#FFFFFF';
    ctx.lineWidth = size * 0.11;
    ctx.stroke();
  }

  ctx.restore();
}

/**
 * Draw Kyoko3D's signature yellow ">>" fast-forward icon in top-left.
 */
export function drawFastForwardBadge(ctx, x, y, alpha = 1.0) {
  if (alpha <= 0.01) return;
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.translate(x, y);
  for (let i = 0; i < 2; i++) {
    const ox = i * 38;
    ctx.beginPath();
    ctx.moveTo(ox, 0);
    ctx.lineTo(ox + 36, 22);
    ctx.lineTo(ox, 44);
    ctx.closePath();
    ctx.fillStyle = '#FBC02D';
    ctx.fill();
    ctx.lineWidth = 5;
    ctx.strokeStyle = '#111318';
    ctx.lineJoin = 'round';
    ctx.stroke();
  }
  ctx.restore();
}

/**
 * Draw uppercase technical callout pill with pointer line to a 3D feature.
 * Enforces phone-readable minimum font sizing and horizontal canvas clamping.
 */
export function drawCalloutPill(ctx, text, targetX, targetY, pillX, pillY, opts = {}) {
  const {
    progress = 1.0,
    bgColor = '#FFFFFF',
    textColor = '#111318',
    accentDot = '#E53935',
    fontSize: rawFontSize = 40,
  } = opts;
  if (progress <= 0.01) return;

  const fontSize = Math.max(38, rawFontSize);
  const scale = easeOutBack(clamp01(progress), 1.5);
  ctx.save();
  ctx.globalAlpha = clamp01(progress * 1.4);

  // Measure first so we can clamp pillX safely inside canvas margins
  ctx.font = `900 ${fontSize}px "Montserrat", "DejaVu Sans", sans-serif`;
  const tw = ctx.measureText(text).width;
  const padX = 28;
  const padY = 16;
  const bw = tw + padX * 2;
  const bh = fontSize + padY * 2;
  const r = bh / 2;

  const canvasW = (ctx.canvas && ctx.canvas.width) ? ctx.canvas.width : 1080;
  const clampedPillX = Math.max(bw / 2 + 24, Math.min(canvasW - bw / 2 - 24, pillX));

  // Leader line
  ctx.beginPath();
  ctx.moveTo(clampedPillX, pillY);
  ctx.lineTo(targetX, targetY);
  ctx.strokeStyle = '#111318';
  ctx.lineWidth = 8;
  ctx.stroke();
  ctx.strokeStyle = '#FFFFFF';
  ctx.lineWidth = 3.5;
  ctx.stroke();

  // Target dot
  ctx.beginPath();
  ctx.arc(targetX, targetY, 12, 0, Math.PI * 2);
  ctx.fillStyle = accentDot;
  ctx.fill();
  ctx.lineWidth = 4.5;
  ctx.strokeStyle = '#111318';
  ctx.stroke();

  // Pill box
  ctx.translate(clampedPillX, pillY);
  ctx.scale(scale, scale);

  ctx.beginPath();
  ctx.roundRect(-bw / 2, -bh / 2, bw, bh, r);
  ctx.fillStyle = bgColor;
  ctx.fill();
  ctx.lineWidth = 6;
  ctx.strokeStyle = '#111318';
  ctx.stroke();

  ctx.fillStyle = textColor;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, 0, 2);

  ctx.restore();
}

/**
 * Draw crisp technical metric badge (e.g. "35,000 FT" / "0.2x SLOW-MO") in top corner.
 * Enforces large phone-readable font sizing and avoids tiny sublabels.
 */
export function drawMetricBadge(ctx, valueText, subLabel, x, y, opts = {}) {
  const {
    progress = 1.0,
    bgColor = '#FACC15',
    textColor = '#111318',
    subBg = '#111318',
    subColor = '#FFFFFF',
    fontSize: rawFontSize = 44,
  } = opts;
  if (progress <= 0.01) return;

  const fontSize = Math.max(42, rawFontSize);
  const scale = easeOutBack(clamp01(progress), 1.5);
  ctx.save();
  ctx.globalAlpha = clamp01(progress * 1.4);

  ctx.font = `900 ${fontSize}px "Montserrat", "DejaVu Sans", sans-serif`;
  const vw = ctx.measureText(valueText).width;
  const bw = Math.max(210, vw + 52);
  const bh = fontSize + 28;

  const canvasW = (ctx.canvas && ctx.canvas.width) ? ctx.canvas.width : 1080;
  const clampedX = Math.max(bw / 2 + 24, Math.min(canvasW - bw / 2 - 24, x));

  ctx.translate(clampedX, y);
  ctx.scale(scale, scale);

  // Main value plate
  ctx.beginPath();
  ctx.roundRect(-bw / 2, -bh / 2, bw, bh, 18);
  ctx.fillStyle = bgColor;
  ctx.fill();
  ctx.lineWidth = 6;
  ctx.strokeStyle = '#111318';
  ctx.stroke();

  ctx.fillStyle = textColor;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(valueText, 0, 2);

  if (subLabel) {
    const subFs = Math.max(28, Math.round(fontSize * 0.64));
    ctx.font = `800 ${subFs}px "Montserrat", "DejaVu Sans", sans-serif`;
    const sw = ctx.measureText(subLabel).width + 32;
    const sh = subFs + 18;
    ctx.beginPath();
    ctx.roundRect(-sw / 2, bh / 2 - 4, sw, sh, 12);
    ctx.fillStyle = subBg;
    ctx.fill();
    ctx.lineWidth = 4;
    ctx.strokeStyle = '#111318';
    ctx.stroke();
    ctx.fillStyle = subColor;
    ctx.fillText(subLabel, 0, bh / 2 - 4 + sh / 2 + 1);
  }

  ctx.restore();
}

/**
 * Draw bold, unmistakable SLOW-MO indicator pill (e.g. "0.2x SLOW-MO") in top-right safe zone.
 */
export function drawSlowMoBadge(ctx, speedText = '0.2x SLOW-MO', x = 840, y = 118, progress = 1.0) {
  if (progress <= 0.01) return;
  drawMetricBadge(ctx, speedText, null, x, y, {
    progress,
    bgColor: '#EF4444',
    textColor: '#FFFFFF',
    fontSize: 42,
  });
}

/**
 * Render Kyoko3D's exact word-synced captions:
 * - Centered lower-third safe zone (y = 74% of 1920px = ~1420px)
 * - Bold geometric sans-serif white text with thick crisp black outline
 * - 1-3 word chunks with subtle active-word pop scale
 */
export function drawKyokoCaptions(ctx, timeline, t, w, h) {
  const chunk = timeline.captions.find((c) => t >= c.start && t <= c.end);
  if (!chunk) return;

  const baseFontSize = Math.round(w * 0.068); // ~73px on 1080w
  const y = Math.round(h * 0.78);

  ctx.save();
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';
  ctx.miterLimit = 2;

  // Measure each word to center the whole line cleanly while popping active word
  const words = chunk.words || [{ text: chunk.text, start: chunk.start, end: chunk.end }];
  const metrics = words.map((wd) => {
    const active = t >= wd.start && t <= wd.end;
    const popT = active ? clamp01((t - wd.start) / 0.09) : 0;
    const scale = active ? 1.0 + 0.10 * Math.sin(popT * Math.PI * 0.5) : 1.0;
    ctx.font = `800 ${Math.round(baseFontSize * scale)}px "Montserrat", "DejaVu Sans", sans-serif`;
    const width = ctx.measureText(wd.text).width;
    return { text: wd.text, active, scale, width };
  });

  const spaceW = baseFontSize * 0.28;
  const totalW = metrics.reduce((acc, m) => acc + m.width, 0) + spaceW * (metrics.length - 1);
  let cursorX = (w - totalW) / 2;

  for (const m of metrics) {
    const fs = Math.round(baseFontSize * m.scale);
    ctx.font = `800 ${fs}px "Montserrat", "DejaVu Sans", sans-serif`;
    ctx.textAlign = 'left';

    // Subtle drop shadow for depth
    ctx.shadowColor = 'rgba(0, 0, 0, 0.35)';
    ctx.shadowBlur = 10;
    ctx.shadowOffsetY = 5;

    // Thick crisp black outline (Kyoko3D signature)
    ctx.strokeStyle = '#0D0F14';
    ctx.lineWidth = Math.round(fs * 0.22);
    ctx.strokeText(m.text, cursorX, y);

    // Clear shadow for clean bright white fill
    ctx.shadowColor = 'transparent';
    ctx.fillStyle = '#FFFFFF';
    ctx.fillText(m.text, cursorX, y);

    cursorX += m.width + spaceW;
  }

  ctx.restore();
}
