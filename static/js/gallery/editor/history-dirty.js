/**
 * Pixel writes to history canvases since the last snapshot, per canvas: ALL or a Set of tile indices.
 * Watched contexts flag any write as ALL; only drawTracked() writes report a smaller rect.
 */
import { tilesInRect } from './history-budget.js';

export const ALL = 'all';
const WATCHED = Symbol('historyWatched');
const WRITE_METHODS = [
  'clearRect', 'fillRect', 'strokeRect', 'fill', 'stroke', 'fillText', 'strokeText',
  'drawImage', 'putImageData', 'reset', 'drawFocusIfNeeded',
];
const UNBOUNDED_OPS = new Set(['copy', 'source-in', 'source-out', 'destination-in', 'destination-atop']);

let dirty = new WeakMap();
let scope = null;
let quiet = 0;
const generations = new WeakMap();

function noteWrite(canvas) {
  generations.set(canvas, (generations.get(canvas) || 0) + 1);
  if (quiet || scope === canvas) return;
  dirty.set(canvas, ALL);
}

/** Write count of a watched canvas; null when unwatched (unknown). */
export function writeGeneration(canvas) {
  const ctx = canvas?.getContext?.('2d');
  if (!ctx?.[WATCHED]) return null;
  return generations.get(canvas) || 0;
}

/** Flag every later write on ctx (and canvas resizes, which clear it). Idempotent. */
export function watchContext(ctx) {
  const canvas = ctx?.canvas;
  if (!canvas || ctx[WATCHED]) return;
  ctx[WATCHED] = true;
  for (const name of WRITE_METHODS) {
    const native = ctx[name];
    if (typeof native !== 'function') continue;
    ctx[name] = function (...args) {
      noteWrite(canvas);
      return native.apply(this, args);
    };
  }
  const Canvas = globalThis.HTMLCanvasElement;
  if (!Canvas || !(canvas instanceof Canvas)) return;
  for (const prop of ['width', 'height']) {
    const native = Object.getOwnPropertyDescriptor(Canvas.prototype, prop);
    if (!native?.set) continue;
    Object.defineProperty(canvas, prop, {
      configurable: true,
      enumerable: false,
      get() { return native.get.call(this); },
      set(value) { noteWrite(canvas); native.set.call(this, value); },
    });
  }
}

export function markDirty(canvas, rect = null) {
  if (!canvas) return;
  const current = dirty.get(canvas);
  if (current === ALL) return;
  if (!rect) { dirty.set(canvas, ALL); return; }
  const tiles = tilesInRect(canvas.width, canvas.height, rect, current || new Set());
  if (!current) dirty.set(canvas, tiles);
}

/** True when a draw with this ctx state and operation can change pixels outside its own rect. */
export function spills(ctx, operation) {
  if (UNBOUNDED_OPS.has(operation)) return true;
  if (ctx.shadowBlur || ctx.shadowOffsetX || ctx.shadowOffsetY) return true;
  if (ctx.filter && ctx.filter !== 'none') return true;
  const matrix = typeof ctx.getTransform === 'function' ? ctx.getTransform() : null;
  return !!matrix && !matrix.isIdentity;
}

/** Run fn, whose writes to ctx.canvas stay inside rect (canvas px; caller pads for AA/blur). */
export function drawTracked(ctx, rect, fn, operation = 'source-over') {
  const canvas = ctx?.canvas;
  if (!canvas) return fn();
  markDirty(canvas, rect && !spills(ctx, operation) ? rect : null);
  const previous = scope;
  scope = canvas;
  try { return fn(); } finally { scope = previous; }
}

/** Run fn without flagging writes (exact history restore). */
export function quietly(fn) {
  quiet += 1;
  try { return fn(); } finally { quiet -= 1; }
}

/** True when canvas has writes since the last takeDirty(). */
export function isDirty(canvas) {
  return dirty.has(canvas);
}

/** Dirty map since the last call; starts a fresh one. */
export function takeDirty() {
  const out = dirty;
  dirty = new WeakMap();
  return out;
}
