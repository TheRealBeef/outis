/** Inpaint mask-canvas helpers. Pure. */

/**
 * Dilate (+px) or erode (-px) binary alpha mask via blur + threshold.
 *
 * @param {HTMLCanvasElement} src   Source mask.
 * @param {number}            px    >0 dilate, <0 erode, 0 copy.
 * @returns {HTMLCanvasElement}     Fresh canvas, same size.
 */
export function dilateMask(src, px) {
  const w = src.width, h = src.height;
  const tmp = document.createElement('canvas');
  tmp.width = w; tmp.height = h;
  const ctx = tmp.getContext('2d');
  if (px === 0) {
    ctx.drawImage(src, 0, 0);
    return tmp;
  }
  const dilate = px > 0;
  const radius = Math.abs(px);
  ctx.filter = `blur(${radius}px)`;
  ctx.drawImage(src, 0, 0);
  ctx.filter = 'none';
  const img = ctx.getImageData(0, 0, w, h);
  const threshold = dilate ? 8 : 247;
  for (let i = 0; i < img.data.length; i += 4) {
    const a = img.data[i + 3];
    const keep = dilate ? a > threshold : a >= threshold;
    if (keep) {
      img.data[i] = img.data[i + 1] = img.data[i + 2] = 255;
      img.data[i + 3] = 255;
    } else {
      img.data[i + 3] = 0;
    }
  }
  ctx.putImageData(img, 0, 0);
  return tmp;
}

/** Invert a mask's reveal amount while preserving partial opacity. */
export function invertMaskInPlace(canvas) {
  if (!canvas?.width || !canvas?.height) return false;
  const ctx = canvas.getContext('2d');
  if (!ctx) return false;
  const image = ctx.getImageData(0, 0, canvas.width, canvas.height);
  for (let index = 0; index < image.data.length; index += 4) {
    const alpha = 255 - image.data[index + 3];
    image.data[index] = 255;
    image.data[index + 1] = 255;
    image.data[index + 2] = 255;
    image.data[index + 3] = alpha;
  }
  ctx.putImageData(image, 0, 0);
  return true;
}

export function normalizeMaskDensity(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? Math.max(0, Math.min(1, parsed)) : 1;
}

export function normalizeMaskFeather(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? Math.max(0, Math.min(200, parsed)) : 0;
}


/**
 * Rebuild inpaint layer alpha from cached `inpaintSource`; mutates `layer.canvas`.
 *
 * @param {{canvas: HTMLCanvasElement, ctx: CanvasRenderingContext2D,
 *          inpaintSource?: {ai: CanvasImageSource, mask: HTMLCanvasElement}}} layer
 * @param {number} featherPx     Mask blur radius.
 * @param {number} [edgeShiftPx] Dilate (+) / erode (-) before blur.
 */
export function applyInpaintFeather(layer, featherPx, edgeShiftPx = 0) {
  if (!layer || !layer.inpaintSource) return;
  const { ai, mask } = layer.inpaintSource;
  const w = layer.canvas.width;
  const h = layer.canvas.height;
  let shaped = mask;
  if (edgeShiftPx !== 0) shaped = dilateMask(mask, edgeShiftPx);
  const softMask = document.createElement('canvas');
  softMask.width = w; softMask.height = h;
  const smCtx = softMask.getContext('2d');
  if (featherPx > 0) {
    smCtx.filter = `blur(${featherPx}px)`;
    smCtx.drawImage(shaped, 0, 0, w, h);
    smCtx.filter = 'none';
  } else {
    smCtx.drawImage(shaped, 0, 0, w, h);
  }
  const ctx = layer.ctx;
  ctx.save();
  ctx.globalCompositeOperation = 'source-over';
  ctx.clearRect(0, 0, w, h);
  ctx.drawImage(ai, 0, 0);
  ctx.globalCompositeOperation = 'destination-in';
  ctx.drawImage(softMask, 0, 0);
  ctx.restore();
}
