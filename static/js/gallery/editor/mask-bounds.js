/**
 * Per-canvas derived data (selection bounds, boundary pixels) cached until the canvas is written.
 * Bounds = rect {x, y, w, h} covering every pixel with alpha >= 1 (a superset is allowed); null = empty.
 */
import { watchContext, writeGeneration } from './history-dirty.js';

const cache = new WeakMap();

function slot(canvas) {
  const ctx = canvas?.getContext?.('2d');
  if (!ctx) return null;
  watchContext(ctx);
  let entry = cache.get(canvas);
  const generation = writeGeneration(canvas);
  if (!entry || entry.generation !== generation) {
    entry = { generation, values: new Map() };
    cache.set(canvas, entry);
  }
  return entry;
}

/** compute(canvas) once per canvas content. */
export function cachedForCanvas(canvas, key, compute) {
  const entry = slot(canvas);
  if (!entry) return compute(canvas);
  if (!entry.values.has(key)) entry.values.set(key, compute(canvas));
  return entry.values.get(key);
}

/** Cached value for the canvas as it is now; undefined when stale or missing. */
export function peekCachedForCanvas(canvas, key) {
  const entry = cache.get(canvas);
  if (!entry || entry.generation !== writeGeneration(canvas)) return undefined;
  return entry.values.get(key);
}

/** Store a value derived from the canvas as it is now (call after the writes). */
export function setCachedForCanvas(canvas, key, value) {
  const entry = slot(canvas);
  if (entry) entry.values.set(key, value);
}

/** Record known bounds for the canvas as it is now (call after the writes). */
export function setMaskBounds(canvas, rect) {
  const entry = slot(canvas);
  if (entry) entry.values.set('bounds', clampRect(rect, canvas.width, canvas.height));
}

/** Known bounds without a scan; undefined when unknown. */
export function knownMaskBounds(canvas) {
  return peekCachedForCanvas(canvas, 'bounds');
}

export function maskBounds(canvas) {
  return cachedForCanvas(canvas, 'bounds', scanBounds);
}

function scanBounds(canvas) {
  const width = canvas.width, height = canvas.height;
  if (!width || !height) return null;
  let data;
  try { data = canvas.getContext('2d').getImageData(0, 0, width, height).data; }
  catch { return null; }
  let left = width, top = height, right = -1, bottom = -1;
  for (let y = 0; y < height; y += 1) {
    const row = y * width * 4 + 3;
    let first = -1, last = -1;
    for (let x = 0; x < width; x += 1) if (data[row + x * 4]) { first = x; break; }
    if (first < 0) continue;
    for (let x = width - 1; x >= first; x -= 1) if (data[row + x * 4]) { last = x; break; }
    if (first < left) left = first;
    if (last > right) right = last;
    if (top > y) top = y;
    bottom = y;
  }
  return right < 0 ? null : { x: left, y: top, w: right - left + 1, h: bottom - top + 1 };
}

/** Integer rect inside 0..width x 0..height; null when empty. */
export function clampRect(rect, width, height) {
  if (!rect) return null;
  const x0 = Math.max(0, Math.floor(rect.x)), y0 = Math.max(0, Math.floor(rect.y));
  const x1 = Math.min(width, Math.ceil(rect.x + rect.w)), y1 = Math.min(height, Math.ceil(rect.y + rect.h));
  return x1 > x0 && y1 > y0 ? { x: x0, y: y0, w: x1 - x0, h: y1 - y0 } : null;
}

export function unionRect(a, b) {
  if (!a) return b || null;
  if (!b) return a;
  const x = Math.min(a.x, b.x), y = Math.min(a.y, b.y);
  return { x, y, w: Math.max(a.x + a.w, b.x + b.w) - x, h: Math.max(a.y + a.h, b.y + b.h) - y };
}

export function intersectRect(a, b) {
  if (!a || !b) return null;
  const x = Math.max(a.x, b.x), y = Math.max(a.y, b.y);
  const w = Math.min(a.x + a.w, b.x + b.w) - x, h = Math.min(a.y + a.h, b.y + b.h) - y;
  return w > 0 && h > 0 ? { x, y, w, h } : null;
}

export function offsetRect(rect, dx, dy) {
  return rect ? { x: rect.x + dx, y: rect.y + dy, w: rect.w, h: rect.h } : null;
}
