/**
 * 4-connected flood fill (scanline spans on typed arrays).
 *
 * @param {Uint8ClampedArray|Uint8Array} src   RGBA bytes (length = w*h*4).
 * @param {number} w                           Pixel width.
 * @param {number} h                           Pixel height.
 * @param {number} seedX                       Floored seed X.
 * @param {number} seedY                       Floored seed Y.
 * @param {number} tolerance                   0..100.
 * @returns {HTMLCanvasElement|null}           `w × h` white mask (bounds recorded), null if seed out of bounds.
 */
import { setMaskBounds } from '../mask-bounds.js';

const FILLED = 0xffffffff;
const STACK_START = 4096;
const LITTLE_ENDIAN = new Uint8Array(new Uint32Array([1]).buffer)[0] === 1;

function rgba32(src, count) {
  if (LITTLE_ENDIAN && src.byteOffset % 4 === 0) return new Uint32Array(src.buffer, src.byteOffset, count);
  const out = new Uint32Array(count);
  for (let i = 0, o = 0; i < count; i += 1, o += 4) {
    out[i] = (src[o] | (src[o + 1] << 8) | (src[o + 2] << 16) | (src[o + 3] << 24)) >>> 0;
  }
  return out;
}

export function floodFillMask(src, w, h, seedX, seedY, tolerance) {
  if (seedX < 0 || seedY < 0 || seedX >= w || seedY >= h) return null;

  const px = rgba32(src, w * h);
  const seedValue = px[seedY * w + seedX];
  const sr = seedValue & 0xff, sg = (seedValue >>> 8) & 0xff;
  const sb = (seedValue >>> 16) & 0xff, sa = seedValue >>> 24;

  const tol = Math.pow(tolerance * 4.42, 2);

  const mask = document.createElement('canvas');
  mask.width = w;
  mask.height = h;
  const mCtx = mask.getContext('2d');
  const mData = mCtx.createImageData(w, h);
  const out = new Uint32Array(mData.data.buffer);
  const open = i => {
    if (out[i]) return false;
    const v = px[i];
    if (v === seedValue) return true;
    const dr = (v & 0xff) - sr, dg = ((v >>> 8) & 0xff) - sg;
    const db = ((v >>> 16) & 0xff) - sb, da = (v >>> 24) - sa;
    return dr * dr + dg * dg + db * db + da * da <= tol;
  };

  let left = seedX, right = seedX, top = seedY, bottom = seedY;
  let stack = new Int32Array(STACK_START);
  let size = 0;
  const push = (start, end) => {
    if (size + 2 > stack.length) {
      const grown = new Int32Array(stack.length * 2);
      grown.set(stack);
      stack = grown;
    }
    stack[size++] = start;
    stack[size++] = end;
  };
  const scanRow = (row, x0, x1) => {
    let start = -1;
    for (let i = row + x0, end = row + x1; i <= end; i += 1) {
      if (open(i)) {
        if (start < 0) start = i;
      } else if (start >= 0) {
        push(start, i - 1);
        start = -1;
      }
    }
    if (start >= 0) push(start, row + x1);
  };
  push(seedY * w + seedX, seedY * w + seedX);
  while (size) {
    const runEnd = stack[--size];
    const runStart = stack[--size];
    if (out[runStart]) continue;
    const y = (runStart / w) | 0;
    const row = y * w;
    let x0 = runStart - row, x1 = runEnd - row;
    while (x0 > 0 && open(row + x0 - 1)) x0 -= 1;
    while (x1 < w - 1 && open(row + x1 + 1)) x1 += 1;
    out.fill(FILLED, row + x0, row + x1 + 1);
    if (x0 < left) left = x0;
    if (x1 > right) right = x1;
    if (y < top) top = y;
    if (y > bottom) bottom = y;
    if (y > 0) scanRow(row - w, x0, x1);
    if (y < h - 1) scanRow(row + w, x0, x1);
  }

  const rect = { x: left, y: top, w: right - left + 1, h: bottom - top + 1 };
  mCtx.putImageData(mData, 0, 0, rect.x, rect.y, rect.w, rect.h);
  setMaskBounds(mask, rect);
  return mask;
}
