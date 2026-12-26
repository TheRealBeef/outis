/** Pure blur renderers `(snap, params, dst)` for live-preview popups. */

/**
 * Gaussian blur, clamp-to-edge via edge-padded buffer.
 * @param {HTMLCanvasElement} snap
 * @param {{ radius: number }} v
 * @param {CanvasRenderingContext2D} dst
 */
export function gaussianBlur(snap, v, dst) {
  if (!v.radius || v.radius <= 0) { dst.drawImage(snap, 0, 0); return; }
  const r = v.radius;
  const w = snap.width, h = snap.height;
  const m = Math.ceil(r * 2 + 4);
  const pad = document.createElement('canvas');
  pad.width = w + m * 2;
  pad.height = h + m * 2;
  const pctx = pad.getContext('2d');
  pctx.drawImage(snap, m, m);
  pctx.drawImage(snap, 0, 0, w, 1, m, 0, w, m);
  pctx.drawImage(snap, 0, h - 1, w, 1, m, m + h, w, m);
  pctx.drawImage(snap, 0, 0, 1, h, 0, m, m, h);
  pctx.drawImage(snap, w - 1, 0, 1, h, m + w, m, m, h);
  pctx.drawImage(snap, 0, 0, 1, 1, 0, 0, m, m);
  pctx.drawImage(snap, w - 1, 0, 1, 1, m + w, 0, m, m);
  pctx.drawImage(snap, 0, h - 1, 1, 1, 0, m + h, m, m);
  pctx.drawImage(snap, w - 1, h - 1, 1, 1, m + w, m + h, m, m);
  const out = document.createElement('canvas');
  out.width = pad.width;
  out.height = pad.height;
  const octx = out.getContext('2d');
  octx.filter = `blur(${r}px)`;
  octx.drawImage(pad, 0, 0);
  octx.filter = 'none';
  dst.drawImage(out, m, m, w, h, 0, 0, w, h);
}


/**
 * Zoom blur: 16 scaled low-alpha copies from centre.
 * @param {HTMLCanvasElement} snap
 * @param {{ strength: number }} v
 * @param {CanvasRenderingContext2D} dst
 */
export function zoomBlur(snap, v, dst) {
  const w = snap.width, h = snap.height;
  const steps = 16;
  dst.drawImage(snap, 0, 0);
  dst.globalAlpha = 0.18;
  for (let s = 1; s <= steps; s++) {
    const t = s / steps;
    const scale = 1 + (v.strength / 200) * t;
    const sw = w * scale, sh = h * scale;
    dst.drawImage(snap, (w - sw) / 2, (h - sh) / 2, sw, sh);
  }
  dst.globalAlpha = 1;
}


/**
 * Motion blur: additive ('lighter') stamps at 1/steps alpha in accumulator.
 * @param {HTMLCanvasElement} snap
 * @param {{ length: number, angle: number }} v
 * @param {CanvasRenderingContext2D} dst
 */
export function motionBlur(snap, v, dst) {
  const w = snap.width, h = snap.height;
  const rad = (v.angle * Math.PI) / 180;
  const dx = Math.cos(rad);
  const dy = Math.sin(rad);
  const steps = Math.max(4, Math.min(80, Math.round(v.length)));
  const acc = document.createElement('canvas');
  acc.width = w; acc.height = h;
  const actx = acc.getContext('2d');
  actx.globalCompositeOperation = 'lighter';
  actx.globalAlpha = 1 / steps;
  for (let i = 0; i < steps; i++) {
    const t = (i / Math.max(1, steps - 1)) - 0.5;
    actx.drawImage(snap, dx * v.length * t, dy * v.length * t);
  }
  actx.globalCompositeOperation = 'source-over';
  actx.globalAlpha = 1;
  dst.drawImage(acc, 0, 0);
}
