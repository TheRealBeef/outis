const SIZE = 10;
const _patterns = new WeakMap();

function _pattern(ctx) {
  if (_patterns.has(ctx)) return _patterns.get(ctx);
  let pattern = null;
  try {
    const tile = typeof OffscreenCanvas !== 'undefined'
      ? new OffscreenCanvas(SIZE * 2, SIZE * 2)
      : Object.assign(document.createElement('canvas'), { width: SIZE * 2, height: SIZE * 2 });
    const t = tile.getContext('2d');
    t.fillStyle = '#ccc';
    t.fillRect(0, 0, SIZE * 2, SIZE * 2);
    t.fillStyle = '#fff';
    t.fillRect(0, 0, SIZE, SIZE);
    t.fillRect(SIZE, SIZE, SIZE, SIZE);
    pattern = ctx.createPattern(tile, 'repeat');
  } catch (_) {
    pattern = null;
  }
  _patterns.set(ctx, pattern);
  return pattern;
}

/**
 * Paint transparency checkerboard.
 * @param {CanvasRenderingContext2D} ctx
 * @param {number} w  Width, canvas px.
 * @param {number} h  Height, canvas px.
 */
export function drawCheckerboard(ctx, w, h) {
  const pattern = _pattern(ctx);
  if (pattern) {
    ctx.fillStyle = pattern;
    ctx.fillRect(0, 0, w, h);
    return;
  }
  ctx.fillStyle = '#ccc';
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = '#fff';
  for (let y = 0; y < h; y += SIZE) {
    for (let x = 0; x < w; x += SIZE) {
      if ((Math.floor(x / SIZE) + Math.floor(y / SIZE)) % 2 === 0) {
        ctx.fillRect(x, y, SIZE, SIZE);
      }
    }
  }
}
