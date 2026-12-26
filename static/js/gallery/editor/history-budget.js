/** History snapshot pixels: tiled, tiles shared across snapshots; caps count and bytes. */

export const MAX_HISTORY_ENTRIES = 30;
export const MAX_HISTORY_BYTES = 192 * 1024 * 1024;
export const HISTORY_TILE = 256;

function imageDataBytes(imageData) {
  if (imageData?.tiles) return tiledBytes(imageData, new Set());
  return Number(imageData?.data?.byteLength || imageData?.data?.length || 0);
}

function tiledBytes(pixels, seen) {
  let bytes = 0;
  for (const tile of pixels.tiles) {
    if (typeof tile === 'number' || seen.has(tile)) continue;
    seen.add(tile);
    bytes += tile.byteLength;
  }
  return bytes;
}

function tileRect(pixels, index) {
  const cols = Math.ceil(pixels.width / pixels.tile);
  const x = (index % cols) * pixels.tile, y = Math.floor(index / cols) * pixels.tile;
  return { x, y, w: Math.min(pixels.tile, pixels.width - x), h: Math.min(pixels.tile, pixels.height - y) };
}

function sameTile(a, b) {
  if (a === b) return true;
  if (typeof a === 'number' || typeof b === 'number' || a.length !== b.length) return false;
  const x = new Uint32Array(a.buffer, a.byteOffset, a.length >> 2);
  const y = new Uint32Array(b.buffer, b.byteOffset, b.length >> 2);
  for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return false;
  return true;
}

function buildTile(src, src32, srcWidth, sx, sy, w, h, old) {
  const first = src32[sy * srcWidth + sx];
  let uniform = true;
  for (let r = 0; r < h && uniform; r++) {
    const row = (sy + r) * srcWidth + sx;
    for (let c = 0; c < w; c++) if (src32[row + c] !== first) { uniform = false; break; }
  }
  if (uniform) return old === first ? old : first;
  if (old && typeof old !== 'number') {
    const old32 = new Uint32Array(old.buffer, old.byteOffset, old.length >> 2);
    let same = true;
    for (let r = 0; r < h && same; r++) {
      const row = (sy + r) * srcWidth + sx, orow = r * w;
      for (let c = 0; c < w; c++) if (src32[row + c] !== old32[orow + c]) { same = false; break; }
    }
    if (same) return old;
  }
  const out = new Uint8ClampedArray(w * h * 4);
  for (let r = 0; r < h; r++) {
    const start = ((sy + r) * srcWidth + sx) * 4;
    out.set(src.subarray(start, start + w * 4), r * w * 4);
  }
  return out;
}

/** Equal tiles of `ref` are reused. */
export function tilePixels(imageData, ref = null, tile = HISTORY_TILE) {
  if (!imageData) return null;
  const { width, height } = imageData;
  const pixels = { width, height, tile, tiles: [] };
  const reuse = ref?.tiles && ref.width === width && ref.height === height && ref.tile === tile ? ref.tiles : null;
  const src = imageData.data;
  const src32 = new Uint32Array(src.buffer, src.byteOffset, src.length >> 2);
  const count = Math.ceil(width / tile) * Math.ceil(height / tile);
  for (let i = 0; i < count; i++) {
    const { x, y, w, h } = tileRect(pixels, i);
    pixels.tiles.push(buildTile(src, src32, width, x, y, w, h, reuse?.[i]));
  }
  return pixels;
}

/** One readback of a canvas context into tiles. */
export function capturePixels(ctx, width, height, ref = null) {
  if (!(width > 0 && height > 0)) return null;
  return tilePixels(ctx.getImageData(0, 0, width, height), ref);
}

/** Tile indices touched by rect {x, y, w, h} (canvas px), added to `into`. */
export function tilesInRect(width, height, rect, into = new Set(), tile = HISTORY_TILE) {
  const x0 = Math.max(0, Math.floor(rect.x)), y0 = Math.max(0, Math.floor(rect.y));
  const x1 = Math.min(width, Math.ceil(rect.x + rect.w)), y1 = Math.min(height, Math.ceil(rect.y + rect.h));
  if (x1 <= x0 || y1 <= y0) return into;
  const cols = Math.ceil(width / tile);
  for (let ty = Math.floor(y0 / tile); ty <= Math.floor((y1 - 1) / tile); ty++) {
    for (let tx = Math.floor(x0 / tile); tx <= Math.floor((x1 - 1) / tile); tx++) into.add(ty * cols + tx);
  }
  return into;
}

export function uniformPixels(width, height, value) {
  if (!(width > 0 && height > 0)) return null;
  const count = Math.ceil(width / HISTORY_TILE) * Math.ceil(height / HISTORY_TILE);
  return { width, height, tile: HISTORY_TILE, tiles: new Array(count).fill(value) };
}

/** Readback of a canvas known transparent outside `bounds` (null = all transparent): reads only the tiles bounds touch. */
export function captureBoundedPixels(ctx, width, height, bounds) {
  if (!(width > 0 && height > 0)) return null;
  const count = Math.ceil(width / HISTORY_TILE) * Math.ceil(height / HISTORY_TILE);
  const blank = { width, height, tile: HISTORY_TILE, tiles: new Array(count).fill(0) };
  return captureDirtyPixels(ctx, width, height, blank, bounds ? tilesInRect(width, height, bounds) : new Set());
}

/**
 * Readback of only `dirty` tile indices; the rest are `base` tiles (base = exact earlier capture of this canvas).
 * One getImageData per tile row spanning that row's dirty tiles.
 */
export function captureDirtyPixels(ctx, width, height, base, dirty) {
  if (!base?.tiles || base.width !== width || base.height !== height || base.tile !== HISTORY_TILE) {
    return capturePixels(ctx, width, height, base);
  }
  const pixels = { width, height, tile: base.tile, tiles: base.tiles.slice() };
  if (!dirty?.size) return pixels;
  const tile = base.tile, cols = Math.ceil(width / tile);
  const rows = new Map();
  for (const index of dirty) {
    const row = Math.floor(index / cols), col = index % cols;
    const span = rows.get(row);
    if (span) { span[0] = Math.min(span[0], col); span[1] = Math.max(span[1], col); }
    else rows.set(row, [col, col]);
  }
  for (const [row, [first, last]] of rows) {
    const x = first * tile, y = row * tile;
    const w = Math.min(width, (last + 1) * tile) - x, h = Math.min(tile, height - y);
    const src = ctx.getImageData(x, y, w, h).data;
    const src32 = new Uint32Array(src.buffer, src.byteOffset, src.length >> 2);
    for (let col = first; col <= last; col++) {
      const index = row * cols + col;
      if (!dirty.has(index)) continue;
      const tw = Math.min(tile, width - col * tile);
      pixels.tiles[index] = buildTile(src, src32, w, col * tile - x, 0, tw, h, base.tiles[index]);
    }
  }
  return pixels;
}

/**
 * Draw history pixels (tiled or ImageData) into ctx.
 * base: tiled pixels the canvas already shows (skips equal tiles), or 'blank' for a cleared canvas.
 */
export function putPixels(ctx, pixels, base = null) {
  if (!pixels) return;
  if (!pixels.tiles) { ctx.putImageData(pixels, 0, 0); return; }
  const known = base?.tiles && base.width === pixels.width && base.height === pixels.height && base.tile === pixels.tile
    ? base.tiles : null;
  const blank = base === 'blank';
  for (let i = 0; i < pixels.tiles.length; i++) {
    const tile = pixels.tiles[i];
    if (known && known[i] === tile) continue;
    if (tile === 0 && blank) continue;
    const { x, y, w, h } = tileRect(pixels, i);
    let data = tile;
    if (typeof tile === 'number') {
      data = new Uint8ClampedArray(w * h * 4);
      if (tile) new Uint32Array(data.buffer).fill(tile);
    }
    ctx.putImageData(new ImageData(data, w, h), x, y);
  }
}

/** Full ImageData from history pixels. */
export function pixelsToImageData(pixels) {
  if (!pixels?.tiles) return pixels || null;
  const out = new ImageData(pixels.width, pixels.height);
  const out32 = new Uint32Array(out.data.buffer);
  for (let i = 0; i < pixels.tiles.length; i++) {
    const tile = pixels.tiles[i];
    const { x, y, w, h } = tileRect(pixels, i);
    for (let r = 0; r < h; r++) {
      const row = (y + r) * pixels.width + x;
      if (typeof tile === 'number') out32.fill(tile, row, row + w);
      else out.data.set(tile.subarray(r * w * 4, (r + 1) * w * 4), row * 4);
    }
  }
  return out;
}

function pixelSlots(snapshot) {
  const slots = [];
  const add = (object, path, key = 'imageData') => { if (object?.[key]) slots.push([object, key, path]); };
  add(snapshot?.wand, 'wand'); add(snapshot?.lastSelection, 'last');
  for (const item of snapshot?.savedSelections || []) add(item, `sel:${item.id}`);
  for (const group of snapshot?.layerGroups || []) {
    for (const mask of group.masks || []) add(mask, `group:${group.id}:mask:${mask.id}`);
    (group.effects || []).forEach((effect, i) => add(effect.mask, `group:${group.id}:fx:${i}`));
  }
  for (const layer of snapshot?.layers || []) {
    add(layer, `layer:${layer.id}`); add(layer.placed, `layer:${layer.id}:placed`, 'sourceImageData');
    for (const mask of layer.masks || []) add(mask, `layer:${layer.id}:mask:${mask.id}`);
    (layer.effects || []).forEach((effect, i) => add(effect.mask, `layer:${layer.id}:fx:${i}`));
  }
  return slots;
}

/** path -> pixels of one snapshot; capture refs and restore bases. */
export function snapshotPixelMap(snapshot) {
  const map = new Map();
  for (const [object, key, path] of pixelSlots(snapshot)) map.set(path, object[key]);
  return map;
}

export function shareSnapshotPixels(snapshot, previous) {
  if (!previous) return snapshot;
  const byPath = snapshotPixelMap(previous);
  const candidates = [...byPath.values()].filter(image => !image.tiles);
  for (const [object, key, path] of pixelSlots(snapshot)) {
    const image = object[key];
    if (image.tiles) {
      const ref = byPath.get(path);
      if (!ref?.tiles || ref.width !== image.width || ref.height !== image.height || ref.tile !== image.tile) continue;
      image.tiles = image.tiles.map((tile, i) => (sameTile(tile, ref.tiles[i]) ? ref.tiles[i] : tile));
      continue;
    }
    const match = candidates.find(other => {
      if (image === other) return true;
      if (image.width !== other.width || image.height !== other.height || image.data.length !== other.data.length) return false;
      for (let i = 0; i < image.data.length; i++) if (image.data[i] !== other.data[i]) return false;
      return true;
    });
    if (match) object[key] = match;
  }
  return snapshot;
}

export function historyByteSize(stack) {
  const buffers = new Set();
  let bytes = 0;
  for (const snapshot of stack) {
    const slots = pixelSlots(snapshot);
    if (!slots.length) { bytes += snapshotByteSize(snapshot); continue; }
    for (const [object, key] of slots) {
      const image = object[key];
      if (image.tiles) { bytes += tiledBytes(image, buffers); continue; }
      const buffer = image.data.buffer || image.data;
      if (!buffers.has(buffer)) { buffers.add(buffer); bytes += buffer.byteLength || imageDataBytes(image); }
    }
  }
  return bytes;
}

export function snapshotByteSize(snapshot) {
  if (!snapshot) return 0;
  if (Number.isFinite(snapshot._bytes)) return snapshot._bytes;
  let bytes = imageDataBytes(snapshot.wand?.imageData);
  bytes += imageDataBytes(snapshot.lastSelection?.imageData);
  for (const selection of snapshot.savedSelections || []) bytes += imageDataBytes(selection.imageData);
  for (const group of snapshot.layerGroups || []) {
    for (const mask of group.masks || []) bytes += imageDataBytes(mask.imageData);
  }
  for (const layer of snapshot.layers || []) {
    bytes += imageDataBytes(layer.imageData);
    bytes += imageDataBytes(layer.placed?.sourceImageData);
    for (const mask of layer.masks || []) bytes += imageDataBytes(mask.imageData);
  }
  return bytes;
}

export function trimHistoryStack(
  stack,
  maxEntries = MAX_HISTORY_ENTRIES,
  maxBytes = MAX_HISTORY_BYTES,
) {
  while (stack.length > maxEntries) stack.shift();
  let bytes = historyByteSize(stack);
  while (stack.length > 1 && bytes > maxBytes) {
    stack.shift();
    bytes = historyByteSize(stack);
  }
  return bytes;
}
