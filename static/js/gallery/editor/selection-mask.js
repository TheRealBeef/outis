/** Selection-mask geometry and compositing. */

import { dilateMask } from './mask-utils.js';
import { setMaskBounds } from './mask-bounds.js';

function makeCanvas(width, height) {
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(width));
  canvas.height = Math.max(1, Math.round(height));
  return canvas;
}

export function normalizeSelectionRect(start, end, width, height, square = false) {
  let dx = end.x - start.x;
  let dy = end.y - start.y;
  if (square) {
    const size = Math.min(Math.abs(dx), Math.abs(dy));
    dx = Math.sign(dx || 1) * size;
    dy = Math.sign(dy || 1) * size;
  }
  const x1 = Math.max(0, Math.min(width, start.x));
  const y1 = Math.max(0, Math.min(height, start.y));
  const x2 = Math.max(0, Math.min(width, start.x + dx));
  const y2 = Math.max(0, Math.min(height, start.y + dy));
  return {
    x: Math.min(x1, x2),
    y: Math.min(y1, y2),
    w: Math.abs(x2 - x1),
    h: Math.abs(y2 - y1),
  };
}

export function normalizeConstrainedSelectionRect(start, end, width, height, options = {}) {
  const mode = ['ratio', 'size'].includes(options.mode) ? options.mode : 'free';
  if (mode === 'free') return normalizeSelectionRect(start, end, width, height, !!options.square);

  const sx = Math.max(0, Math.min(width, Math.round(Number(start.x) || 0)));
  const sy = Math.max(0, Math.min(height, Math.round(Number(start.y) || 0)));
  if (mode === 'size') {
    const w = Math.max(1, Math.min(width, Math.round(Number(options.fixedWidth) || 1)));
    const h = Math.max(1, Math.min(height, Math.round(Number(options.fixedHeight) || 1)));
    return {
      x: Math.max(0, Math.min(width - w, sx)),
      y: Math.max(0, Math.min(height - h, sy)),
      w,
      h,
    };
  }

  const ratioWidth = Math.max(0.01, Number(options.ratioWidth) || 1);
  const ratioHeight = Math.max(0.01, Number(options.ratioHeight) || 1);
  const ratio = ratioWidth / ratioHeight;
  const dx = (Number(end.x) || 0) - sx;
  const dy = (Number(end.y) || 0) - sy;
  const signX = dx < 0 ? -1 : 1;
  const signY = dy < 0 ? -1 : 1;
  let w;
  let h;
  if (Math.abs(dx) / Math.max(Math.abs(dy), 0.0001) >= ratio) {
    w = Math.abs(dx);
    h = w / ratio;
  } else {
    h = Math.abs(dy);
    w = h * ratio;
  }
  const availableW = signX < 0 ? sx : width - sx;
  const availableH = signY < 0 ? sy : height - sy;
  const scale = Math.min(1, availableW / Math.max(w, 0.0001), availableH / Math.max(h, 0.0001));
  w *= scale;
  h *= scale;
  return {
    x: signX < 0 ? sx - w : sx,
    y: signY < 0 ? sy - h : sy,
    w,
    h,
  };
}

export function createMarqueeMask(width, height, rect, shape = 'rectangle') {
  const canvas = makeCanvas(width, height);
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#fff';
  if (shape === 'ellipse') {
    ctx.beginPath();
    ctx.ellipse(
      rect.x + rect.w / 2,
      rect.y + rect.h / 2,
      rect.w / 2,
      rect.h / 2,
      0,
      0,
      Math.PI * 2,
    );
    ctx.fill();
  } else {
    ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
  }
  setMaskBounds(canvas, { x: rect.x - 1, y: rect.y - 1, w: rect.w + 2, h: rect.h + 2 });
  return canvas;
}

export function mergeSelectionMasks(current, incoming, mode = 'replace') {
  if (!current || mode === 'replace') return incoming;
  const merged = makeCanvas(incoming.width, incoming.height);
  const ctx = merged.getContext('2d');
  ctx.drawImage(current, 0, 0);
  if (mode === 'subtract') ctx.globalCompositeOperation = 'destination-out';
  else if (mode === 'intersect') ctx.globalCompositeOperation = 'destination-in';
  else ctx.globalCompositeOperation = 'source-over';
  ctx.drawImage(incoming, 0, 0);
  ctx.globalCompositeOperation = 'source-over';
  return merged;
}

function copyMask(mask) {
  if (!mask) return null;
  const canvas = makeCanvas(mask.width, mask.height);
  canvas.getContext('2d').drawImage(mask, 0, 0);
  return canvas;
}

function blurMask(mask, radius) {
  if (!mask || radius <= 0) return copyMask(mask);
  const canvas = makeCanvas(mask.width, mask.height);
  const ctx = canvas.getContext('2d');
  ctx.filter = `blur(${Math.max(0, radius)}px)`;
  ctx.drawImage(mask, 0, 0);
  ctx.filter = 'none';
  return canvas;
}

function thresholdMask(mask, threshold = 128) {
  const canvas = copyMask(mask);
  const ctx = canvas.getContext('2d');
  const image = ctx.getImageData(0, 0, canvas.width, canvas.height);
  for (let i = 0; i < image.data.length; i += 4) {
    const alpha = image.data[i + 3] >= threshold ? 255 : 0;
    image.data[i] = alpha;
    image.data[i + 1] = alpha;
    image.data[i + 2] = alpha;
    image.data[i + 3] = alpha;
  }
  ctx.putImageData(image, 0, 0);
  return canvas;
}

/** Select > Refine preview. */
export function refineSelectionMask(mask, options = {}) {
  if (!mask) return null;
  const expand = Math.max(-100, Math.min(100, Math.round(Number(options.expand) || 0)));
  const smooth = Math.max(0, Math.min(100, Math.round(Number(options.smooth) || 0)));
  const border = Math.max(0, Math.min(200, Math.round(Number(options.border) || 0)));
  const feather = Math.max(0, Math.min(200, Number(options.feather) || 0));
  let result = expand ? dilateMask(mask, expand) : copyMask(mask);
  if (smooth) result = thresholdMask(blurMask(result, smooth), 128);
  if (border) {
    const outer = dilateMask(result, Math.ceil(border / 2));
    const inner = dilateMask(result, -Math.floor(border / 2));
    const ctx = outer.getContext('2d');
    ctx.globalCompositeOperation = 'destination-out';
    ctx.drawImage(inner, 0, 0);
    ctx.globalCompositeOperation = 'source-over';
    result = outer;
  }
  return feather ? blurMask(result, feather) : result;
}

export function selectionMaskToDocument(mask, space, layerOffset, width, height) {
  if (!mask) return null;
  if (space === 'document' && mask.width === width && mask.height === height) return mask;
  const canvas = makeCanvas(width, height);
  canvas.getContext('2d').drawImage(
    mask,
    space === 'document' ? 0 : (layerOffset?.x || 0),
    space === 'document' ? 0 : (layerOffset?.y || 0),
  );
  return canvas;
}

export function selectionMaskForLayer(mask, space, layerOffset, width, height) {
  if (!mask) return null;
  if (space !== 'document' && mask.width === width && mask.height === height) return mask;
  const canvas = makeCanvas(width, height);
  canvas.getContext('2d').drawImage(
    mask,
    space === 'document' ? -(layerOffset?.x || 0) : 0,
    space === 'document' ? -(layerOffset?.y || 0) : 0,
  );
  return canvas;
}

export function selectionMaskContains(mask, x, y, threshold = 1) {
  if (!mask || x < 0 || y < 0 || x >= mask.width || y >= mask.height) return false;
  try {
    return mask.getContext('2d').getImageData(Math.floor(x), Math.floor(y), 1, 1).data[3] >= threshold;
  } catch {
    return false;
  }
}

export function selectionMaskBounds(mask, threshold = 1) {
  if (!mask?.width || !mask?.height) return null;
  let data;
  try { data = mask.getContext('2d').getImageData(0, 0, mask.width, mask.height).data; }
  catch { return null; }
  let left = mask.width;
  let top = mask.height;
  let right = -1;
  let bottom = -1;
  for (let y = 0; y < mask.height; y += 1) {
    for (let x = 0; x < mask.width; x += 1) {
      if (data[(y * mask.width + x) * 4 + 3] < threshold) continue;
      left = Math.min(left, x);
      top = Math.min(top, y);
      right = Math.max(right, x);
      bottom = Math.max(bottom, y);
    }
  }
  return right < left ? null : { x: left, y: top, width: right - left + 1, height: bottom - top + 1 };
}

export function translateSelectionMask(mask, dx, dy, width = mask?.width, height = mask?.height) {
  if (!mask) return null;
  const canvas = makeCanvas(width, height);
  canvas.getContext('2d').drawImage(mask, Math.round(dx), Math.round(dy));
  return canvas;
}

/** Render selection through one affine; source never mutated. */
export function transformSelectionMask(mask, sourceBounds, target, width = mask?.width, height = mask?.height) {
  if (!mask || !sourceBounds || !target) return null;
  const sourceWidth = Math.max(1, Number(sourceBounds.width) || 1);
  const sourceHeight = Math.max(1, Number(sourceBounds.height) || 1);
  const targetWidth = Math.max(1, Number(target.width) || 1);
  const targetHeight = Math.max(1, Number(target.height) || 1);
  const canvas = makeCanvas(width, height);
  const ctx = canvas.getContext('2d');
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.save();
  ctx.translate(Number(target.centerX) || 0, Number(target.centerY) || 0);
  ctx.rotate(((Number(target.rotation) || 0) * Math.PI) / 180);
  ctx.scale(target.flipH ? -1 : 1, target.flipV ? -1 : 1);
  ctx.drawImage(
    mask,
    sourceBounds.x,
    sourceBounds.y,
    sourceWidth,
    sourceHeight,
    -targetWidth / 2,
    -targetHeight / 2,
    targetWidth,
    targetHeight,
  );
  ctx.restore();
  return canvas;
}

/** Indices (y * width + x) of selected pixels with an unselected 4-neighbour; bounds limits the scan (null = empty). */
export function selectionBoundaryPixels(mask, threshold = 128, bounds = undefined) {
  const width = mask?.width, height = mask?.height;
  if (!width || !height) return [];
  const area = bounds === undefined ? { x: 0, y: 0, w: width, h: height } : bounds;
  if (!area?.w || !area?.h) return [];
  let data;
  try { data = mask.getContext('2d').getImageData(area.x, area.y, area.w, area.h).data; }
  catch { return []; }
  const w = area.w, h = area.h;
  const pixels = [];
  for (let y = 0; y < h; y += 1) {
    const row = y * w;
    for (let x = 0; x < w; x += 1) {
      const i = row + x;
      if (data[i * 4 + 3] < threshold) continue;
      if (x === 0 || x === w - 1 || y === 0 || y === h - 1
          || data[(i - 1) * 4 + 3] < threshold || data[(i + 1) * 4 + 3] < threshold
          || data[(i - w) * 4 + 3] < threshold || data[(i + w) * 4 + 3] < threshold) {
        pixels.push((y + area.y) * width + x + area.x);
      }
    }
  }
  return pixels;
}

/** Boundary pixels (as selectionBoundaryPixels) inside rect only; reads a 1 px halo for neighbours. */
export function boundaryPixelsInRect(mask, rect, threshold = 128) {
  const width = mask?.width, height = mask?.height;
  if (!width || !height || !rect) return [];
  const x0 = Math.max(0, rect.x - 1), y0 = Math.max(0, rect.y - 1);
  const x1 = Math.min(width, rect.x + rect.w + 1), y1 = Math.min(height, rect.y + rect.h + 1);
  if (x1 <= x0 || y1 <= y0) return [];
  const w = x1 - x0;
  let data;
  try { data = mask.getContext('2d').getImageData(x0, y0, w, y1 - y0).data; }
  catch { return []; }
  const on = (x, y) => x >= 0 && y >= 0 && x < width && y < height
    && data[((y - y0) * w + x - x0) * 4 + 3] >= threshold;
  const pixels = [];
  const ry1 = Math.min(height, rect.y + rect.h), rx1 = Math.min(width, rect.x + rect.w);
  for (let y = Math.max(0, rect.y); y < ry1; y += 1) {
    for (let x = Math.max(0, rect.x); x < rx1; x += 1) {
      if (!on(x, y)) continue;
      if (!on(x - 1, y) || !on(x + 1, y) || !on(x, y - 1) || !on(x, y + 1)) pixels.push(y * width + x);
    }
  }
  return pixels;
}

/** Marching-ants pixels; writes only their bounding box (caller clears the rest). */
export function paintSelectionBoundary(ctx, pixels, width, height, phase = 0) {
  if (!ctx || !pixels?.length || !width || !height) return;
  let left = width, right = -1;
  for (const index of pixels) {
    const x = index % width;
    if (x < left) left = x;
    if (x > right) right = x;
  }
  const top = Math.floor(pixels[0] / width);
  const bottom = Math.floor(pixels[pixels.length - 1] / width);
  const w = right - left + 1;
  const image = ctx.createImageData(w, bottom - top + 1);
  for (const index of pixels) {
    const x = index % width;
    const y = Math.floor(index / width);
    const light = ((x + y + phase) % 8) < 4;
    const offset = ((y - top) * w + x - left) * 4;
    image.data[offset] = light ? 255 : 0;
    image.data[offset + 1] = light ? 255 : 0;
    image.data[offset + 2] = light ? 255 : 0;
    image.data[offset + 3] = 255;
  }
  ctx.putImageData(image, left, top);
}

const ANTS_PERIOD = 8;
const ANTS_TILE = 256;
const antsPatterns = new WeakMap();

/** Boundary pixels as an opaque bbox-sized canvas {canvas, x, y, tiles}; built once per boundary, painted every tick. */
export function boundaryMask(pixels, width) {
  if (!pixels?.length || !width) return null;
  let left = width, right = -1;
  for (const index of pixels) {
    const x = index % width;
    if (x < left) left = x;
    if (x > right) right = x;
  }
  const top = Math.floor(pixels[0] / width);
  const bottom = Math.floor(pixels[pixels.length - 1] / width);
  const w = right - left + 1, h = bottom - top + 1;
  const canvas = makeCanvas(w, h);
  const ctx = canvas.getContext('2d');
  const image = ctx.createImageData(w, h);
  const out = new Uint32Array(image.data.buffer);
  const cols = Math.ceil(w / ANTS_TILE);
  const used = new Set();
  for (const index of pixels) {
    const x = index % width - left, y = Math.floor(index / width) - top;
    out[y * w + x] = 0xffffffff;
    used.add(Math.floor(y / ANTS_TILE) * cols + Math.floor(x / ANTS_TILE));
  }
  ctx.putImageData(image, 0, 0);
  const tiles = [...used].map(index => {
    const tx = (index % cols) * ANTS_TILE, ty = Math.floor(index / cols) * ANTS_TILE;
    return { x: tx, y: ty, w: Math.min(ANTS_TILE, w - tx), h: Math.min(ANTS_TILE, h - ty) };
  });
  return { canvas, x: left, y: top, tiles };
}

function antsPattern(ctx) {
  let pattern = antsPatterns.get(ctx);
  if (pattern) return pattern;
  const tile = makeCanvas(ANTS_PERIOD, ANTS_PERIOD);
  const tctx = tile.getContext('2d');
  for (let y = 0; y < ANTS_PERIOD; y += 1) {
    for (let x = 0; x < ANTS_PERIOD; x += 1) {
      tctx.fillStyle = ((x + y) % ANTS_PERIOD) < ANTS_PERIOD / 2 ? '#fff' : '#000';
      tctx.fillRect(x, y, 1, 1);
    }
  }
  pattern = ctx.createPattern(tile, 'repeat');
  antsPatterns.set(ctx, pattern);
  return pattern;
}

/** Same pixels as paintSelectionBoundary(ctx, pixels, ..., phase) on a cleared overlay, without per-tick pixel loops. */
export function paintAnts(ctx, mask, phase = 0) {
  if (!ctx || !mask) return;
  const { canvas, x, y } = mask;
  const pattern = antsPattern(ctx);
  pattern.setTransform(new DOMMatrix([1, 0, 0, 1, -phase, 0]));
  for (const tile of mask.tiles || [{ x: 0, y: 0, w: canvas.width, h: canvas.height }]) {
    const dx = x + tile.x, dy = y + tile.y;
    ctx.save();
    ctx.beginPath();
    ctx.rect(dx, dy, tile.w, tile.h);
    ctx.clip();
    ctx.imageSmoothingEnabled = false;
    ctx.globalCompositeOperation = 'source-over';
    ctx.drawImage(canvas, tile.x, tile.y, tile.w, tile.h, dx, dy, tile.w, tile.h);
    ctx.globalCompositeOperation = 'source-in';
    ctx.fillStyle = pattern;
    ctx.fillRect(dx, dy, tile.w, tile.h);
    ctx.restore();
  }
}
