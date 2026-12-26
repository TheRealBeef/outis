/** Selection document state: named selections, marching ants, wand / lasso / SAM commits, invert, to-mask. */
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import spinnerModule from '../../ui/widgets/spinner.js';
import { canvasCoords as _canvasCoords } from './canvas-coords.js';
import { lassoOffsetPoints as _lassoOffsetPointsImpl, getLassoPath as _getLassoPathImpl, buildLassoMask as _buildLassoMaskImpl } from './tools/lasso-mask.js';
import { floodFillMask as _floodFillMask } from './tools/flood-fill.js';
import { state } from './state.js';
import {
  watchContext as _watchHistoryContext,
  drawTracked as _drawTracked,
  writeGeneration as _writeGeneration,
  isDirty as _isHistoryDirty,
} from './history-dirty.js';
import {
  createMarqueeMask as _createMarqueeMask,
  mergeSelectionMasks as _mergeSelectionMasks,
  boundaryMask as _boundaryMask,
  paintAnts as _paintAnts,
  refineSelectionMask as _refineSelectionMask,
  selectionBoundaryPixels as _selectionBoundaryPixels,
  boundaryPixelsInRect as _boundaryPixelsInRect,
  selectionMaskToDocument as _selectionMaskToDocument,
} from './selection-mask.js';
import {
  cachedForCanvas as _cachedForCanvas,
  clampRect as _clampRect,
  intersectRect as _intersectRect,
  knownMaskBounds as _knownMaskBounds,
  maskBounds as _maskBounds,
  offsetRect as _offsetRect,
  peekCachedForCanvas as _peekCachedForCanvas,
  setCachedForCanvas as _setCachedForCanvas,
  setMaskBounds as _setMaskBounds,
  unionRect as _unionRect,
} from './mask-bounds.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { apiJson, detailText } from '../../ui/boot/http.js';
import { _renderLayerOutput, composite } from './compositor.js';
import { _schedulePersist } from './drafts.js';
import { _filterSliderPrompt } from './filter-commands.js';
import { _saveState } from './history-snapshots.js';
import {
  _ensureActiveMaskLayer,
  _getActiveMaskLayer,
  _renderLayerPanel,
  activeLayer,
} from './layer-model.js';
import { _syncToolClearIndicators } from './pixel-ops.js';

const _IN_PLACE_SELECTION_MODES = new Set(['replace', 'add', 'subtract', 'intersect']);
const _BOUNDARY_KEY = 'boundary';
const _BOUNDARY_MASK_KEY = 'boundaryMask';
const _OPAQUE_COLOR_CACHE = 64;
const _ANTS_DEFER_AREA = 2_000_000;
let _antsDeferred = false;
export let _samAbortController = null;
let _selectionAnimationFrame = null;
let _selectionAnimationLast = 0;
let _selectionAnimationPhase = 0;

export function _cancelSamQuery(showToast = true) {
  if (!_samAbortController) return false;
  try { _samAbortController.abort(); } catch {}
  if (showToast && uiModule) uiModule.showToast('SAM query cancelled');
  return true;
}

export function _selectionMaskAsDocument({ materializeLasso = false } = {}) {
  if (state.wandMask) {
    const layer = state.layers.find(item => item.id === state.wandLayerId);
    const offset = layer ? (state.layerOffsets.get(layer.id) || { x: 0, y: 0 }) : { x: 0, y: 0 };
    const documentMask = _selectionMaskToDocument(
      state.wandMask,
      state.wandMaskSpace || 'layer',
      offset,
      state.imgWidth,
      state.imgHeight,
    );
    if (materializeLasso && documentMask !== state.wandMask) {
      state.wandMask = documentMask;
      state.wandMaskSpace = 'document';
    }
    return documentMask;
  }
  if (!state.lassoActive && state.lassoPoints.length >= 3) {
    const feather = parseInt(document.getElementById('ge-lasso-feather')?.value || '0', 10);
    const grow = parseInt(document.getElementById('ge-lasso-grow')?.value || '0', 10);
    const documentMask = _buildLassoMask(state.imgWidth, state.imgHeight, 0, 0, feather, grow);
    if (materializeLasso) {
      state.wandMask = documentMask;
      state.wandLayerId = state.activeLayerId;
      state.wandMaskSpace = 'document';
      state.selectionSource = 'lasso';
      state.wandLastSeed = null;
      state.lassoPoints = [];
      state.lassoActive = false;
    }
    return documentMask;
  }
  return null;
}

function _cloneSelectionCanvas(source) {
  if (!source) return null;
  const canvas = document.createElement('canvas');
  canvas.width = source.width;
  canvas.height = source.height;
  canvas.getContext('2d').drawImage(source, 0, 0);
  const bounds = _knownMaskBounds(source);
  if (bounds !== undefined) _setMaskBounds(canvas, bounds);
  return canvas;
}

function _activateSelectionCanvas(source, selectionSource = 'saved') {
  if (!source) return false;
  state.wandMask = _cloneSelectionCanvas(source);
  state.wandLayerId = state.activeLayerId;
  state.wandMaskSpace = 'document';
  state.selectionSource = selectionSource;
  state.wandLastSeed = null;
  state.wandMaskVisible = true;
  state.lassoPoints = [];
  state.lassoActive = false;
  composite();
  _syncToolClearIndicators();
  return true;
}

export function _deselectSelection({ saveHistory = true, remember = true } = {}) {
  const selection = _selectionMaskAsDocument({ materializeLasso: true });
  if (!selection) return false;
  if (saveHistory) _saveState('Deselect');
  if (remember) state.lastSelection = { canvas: _cloneSelectionCanvas(selection) };
  state.wandMask = null;
  state.wandLayerId = null;
  state.wandMaskSpace = 'layer';
  state.selectionSource = null;
  state.wandLastSeed = null;
  state.lassoPoints = [];
  state.lassoActive = false;
  _invalidateWandCache();
  composite();
  _syncToolClearIndicators();
  return true;
}

export function _reselectSelection() {
  if (!state.lastSelection?.canvas) return false;
  _saveState('Reselect');
  return _activateSelectionCanvas(state.lastSelection.canvas, 'reselect');
}

export function _selectAllSelection() {
  if (!state.imgWidth || !state.imgHeight) return false;
  _saveState('Select all');
  return _activateSelectionCanvas(_createMarqueeMask(
    state.imgWidth,
    state.imgHeight,
    { x: 0, y: 0, w: state.imgWidth, h: state.imgHeight },
    'rectangle',
  ), 'marquee');
}

export function _saveNamedSelection(name) {
  const mask = _selectionMaskAsDocument({ materializeLasso: true });
  if (!mask) return false;
  const cleanName = String(name || '').trim().slice(0, 100) || `Selection ${(state.savedSelections || []).length + 1}`;
  _saveState(`Save selection "${cleanName}"`);
  const existing = (state.savedSelections || []).find(item => item.name.toLowerCase() === cleanName.toLowerCase());
  if (existing) {
    existing.name = cleanName;
    existing.canvas = _cloneSelectionCanvas(mask);
  } else {
    state.savedSelections.push({
      id: `selection-${state.nextSavedSelectionId++}`,
      name: cleanName,
      canvas: _cloneSelectionCanvas(mask),
    });
  }
  _schedulePersist();
  state.renderSavedSelectionsMenu?.();
  return true;
}

export function _loadNamedSelection(id) {
  const saved = (state.savedSelections || []).find(item => item.id === id);
  if (!saved) return false;
  _saveState(`Load selection "${saved.name}"`);
  return _activateSelectionCanvas(saved.canvas, 'saved');
}

export function _deleteNamedSelection(id) {
  const index = (state.savedSelections || []).findIndex(item => item.id === id);
  if (index < 0) return false;
  const saved = state.savedSelections[index];
  _saveState(`Delete selection "${saved.name}"`);
  state.savedSelections.splice(index, 1);
  _schedulePersist();
  state.renderSavedSelectionsMenu?.();
  return true;
}

export async function _refineSelection() {
  const current = _selectionMaskAsDocument({ materializeLasso: true });
  if (!current) return false;
  const original = _cloneSelectionCanvas(current);
  let preview = original;
  const renderPreview = values => {
    preview = _refineSelectionMask(original, values);
    state.wandMask = preview;
    state.wandMaskSpace = 'document';
    state.wandMaskVisible = true;
    composite();
  };
  const values = await _filterSliderPrompt('Refine Selection', [
    { key: 'feather', label: 'Feather', min: 0, max: 100, step: 1, value: 0, suffix: 'px' },
    { key: 'expand', label: 'Expand / Contract', min: -100, max: 100, step: 1, value: 0, suffix: 'px' },
    { key: 'smooth', label: 'Smooth', min: 0, max: 50, step: 1, value: 0, suffix: 'px' },
    { key: 'border', label: 'Border', min: 0, max: 100, step: 1, value: 0, suffix: 'px' },
  ], renderPreview);
  state.wandMask = original;
  state.wandMaskSpace = 'document';
  if (values === null) {
    composite();
    return false;
  }
  _saveState('Refine selection');
  state.wandMask = _refineSelectionMask(original, values);
  state.wandMaskSpace = 'document';
  state.wandLastSeed = null;
  composite();
  _syncToolClearIndicators();
  return true;
}

export function _syncSelectionOverlay() {
  const overlay = state.selectionOverlay;
  if (!overlay || !state.mainCanvas) return;
  if (overlay.width !== state.imgWidth) overlay.width = state.imgWidth;
  if (overlay.height !== state.imgHeight) overlay.height = state.imgHeight;
  overlay.style.width = `${state.imgWidth * state.zoom}px`;
  overlay.style.height = `${state.imgHeight * state.zoom}px`;
  overlay.style.left = `${state.mainCanvas.offsetLeft}px`;
  overlay.style.top = `${state.mainCanvas.offsetTop}px`;
  overlay.style.transform = state.mainCanvas.style.transform || 'none';
}

export function _stopSelectionAnimation() {
  if (_selectionAnimationFrame) cancelAnimationFrame(_selectionAnimationFrame);
  _selectionAnimationFrame = null;
  _selectionAnimationLast = 0;
}

function _paintSelectionOverlay() {
  const overlay = state.selectionOverlay;
  const ctx = state.selectionOverlayCtx;
  if (!overlay || !ctx) return;
  _syncSelectionOverlay();
  ctx.clearRect(0, 0, overlay.width, overlay.height);
  const mask = _selectionMaskAsDocument();
  if (!mask || !state.wandMaskVisible) {
    overlay.style.display = 'none';
    return;
  }
  overlay.style.display = '';
  if (state.quickMaskActive) {
    ctx.save();
    ctx.fillStyle = 'rgba(224, 58, 72, 0.48)';
    ctx.fillRect(0, 0, overlay.width, overlay.height);
    ctx.globalCompositeOperation = 'destination-out';
    ctx.drawImage(mask, 0, 0, overlay.width, overlay.height);
    ctx.restore();
    return;
  }
  const cache = state.selectionBoundaryCache;
  if (!cache || cache.mask !== mask || cache.width !== mask.width || cache.height !== mask.height) return;
  const ants = _peekCachedForCanvas(mask, _BOUNDARY_KEY) === cache.pixels
    ? _cachedForCanvas(mask, _BOUNDARY_MASK_KEY, () => _boundaryMask(cache.pixels, overlay.width))
    : _boundaryMask(cache.pixels, overlay.width);
  _paintAnts(ctx, ants, _selectionAnimationPhase);
}

function _ensureSelectionAnimation() {
  if (_selectionAnimationFrame || state.quickMaskActive || !state.wandMaskVisible || !_selectionMaskAsDocument()) return;
  const tick = timestamp => {
    _selectionAnimationFrame = null;
    if (!state.editorOpen || state.quickMaskActive || !state.wandMaskVisible || !_selectionMaskAsDocument()) {
      _stopSelectionAnimation();
      return;
    }
    if (!_selectionAnimationLast || timestamp - _selectionAnimationLast >= 110) {
      _selectionAnimationLast = timestamp;
      _selectionAnimationPhase = (_selectionAnimationPhase + 1) % 8;
      _paintSelectionOverlay();
    }
    _selectionAnimationFrame = requestAnimationFrame(tick);
  };
  _selectionAnimationFrame = requestAnimationFrame(tick);
}

export function _refreshSelectionOverlay() {
  const mask = _selectionMaskAsDocument();
  if (!mask || !state.wandMaskVisible) {
    state.selectionBoundaryCache = null;
    _stopSelectionAnimation();
    if (state.selectionOverlayCtx && state.selectionOverlay) {
      state.selectionOverlayCtx.clearRect(0, 0, state.selectionOverlay.width, state.selectionOverlay.height);
      state.selectionOverlay.style.display = 'none';
    }
    return;
  }
  if (!state.quickMaskActive && _peekCachedForCanvas(mask, _BOUNDARY_KEY) === undefined) {
    const bounds = _maskBounds(mask);
    if (bounds && bounds.w * bounds.h > _ANTS_DEFER_AREA) {
      state.selectionBoundaryCache = null;
      state.selectionOverlayCtx?.clearRect(0, 0, state.selectionOverlay.width, state.selectionOverlay.height);
      if (!_antsDeferred) {
        _antsDeferred = true;
        requestAnimationFrame(() => setTimeout(() => {
          _antsDeferred = false;
          _refreshSelectionOverlay();
        }, 0));
      }
      return;
    }
  }
  const pixels = state.quickMaskActive ? null
    : _cachedForCanvas(mask, _BOUNDARY_KEY, canvas => _selectionBoundaryPixels(canvas, 128, _maskBounds(canvas)));
  const unchanged = !state.quickMaskActive && state.selectionBoundaryCache?.mask === mask
    && state.selectionBoundaryCache.pixels === pixels && state.selectionOverlay?.style.display !== 'none';
  state.selectionBoundaryCache = {
    mask,
    width: mask.width,
    height: mask.height,
    pixels,
  };
  if (unchanged) _syncSelectionOverlay();
  else _paintSelectionOverlay();
  if (state.quickMaskActive) _stopSelectionAnimation();
  else _ensureSelectionAnimation();
}

function _lassoOffsetPoints(grow) {
  return _lassoOffsetPointsImpl(state.lassoPoints, grow);
}

export function _drawLassoOverlay() {
  if (state.lassoPoints.length < 3) return;
  const featherEl = document.getElementById('ge-lasso-feather');
  const growEl = document.getElementById('ge-lasso-grow');
  const feather = featherEl ? parseInt(featherEl.value || '0', 10) : 0;
  const grow = growEl ? parseInt(growEl.value || '0', 10) : 0;
  const ringPts = grow ? _lassoOffsetPoints(grow) : state.lassoPoints;
  const tracePath = (pts) => {
    state.mainCtx.beginPath();
    state.mainCtx.moveTo(pts[0].x, pts[0].y);
    for (let i = 1; i < pts.length; i++) state.mainCtx.lineTo(pts[i].x, pts[i].y);
    state.mainCtx.closePath();
  };
  if (feather > 0) {
    const rings = 4;
    for (let r = 1; r <= rings; r++) {
      const offset = (feather * r) / rings;
      tracePath(_lassoOffsetPoints(grow + offset));
      state.mainCtx.strokeStyle = `rgba(255, 80, 80, ${0.4 * (1 - r / rings)})`;
      state.mainCtx.lineWidth = 1 / state.zoom;
      state.mainCtx.setLineDash([]);
      state.mainCtx.stroke();
    }
  }
  tracePath(ringPts);
  state.mainCtx.strokeStyle = '#fff';
  state.mainCtx.lineWidth = 1 / state.zoom;
  state.mainCtx.setLineDash([4 / state.zoom, 4 / state.zoom]);
  state.mainCtx.stroke();
  state.mainCtx.setLineDash([]);
  state.mainCtx.fillStyle = 'rgba(255, 80, 80, 0.1)';
  state.mainCtx.fill();
}

function _getLassoPath(ctx) {
  _getLassoPathImpl(ctx, state.lassoPoints);
}

/** Feathered selection mask from current lasso polygon. */
export function _buildLassoMask(w, h, offX, offY, feather, grow) {
  return _buildLassoMaskImpl(state.lassoPoints, w, h, offX, offY, feather, grow);
}


function _invalidateWandCache() { state.wandSrcCache = null; }

export function _commitSelectionMask(mask, layer, mode = 'replace', source = 'wand', sourceOffset = null) {
  if (!mask || !layer) return;
  const previousLayer = state.layers.find(candidate => candidate.id === state.wandLayerId);
  const previousOffset = previousLayer
    ? (state.layerOffsets.get(previousLayer.id) || { x: 0, y: 0 })
    : { x: 0, y: 0 };
  const current = _selectionMaskToDocument(
    state.wandMask,
    state.wandMaskSpace || 'layer',
    previousOffset,
    state.imgWidth,
    state.imgHeight,
  );
  const incomingOffset = sourceOffset || state.layerOffsets.get(layer.id) || { x: 0, y: 0 };
  if (current && current === state.wandMask && _mergeSelectionInPlace(current, mask, incomingOffset, mode)) {
    state.wandLayerId = layer.id;
    state.wandMaskSpace = 'document';
    state.selectionSource = source;
    return;
  }
  const incoming = _selectionMaskToDocument(
    mask,
    'layer',
    incomingOffset,
    state.imgWidth,
    state.imgHeight,
  );
  state.wandMask = _mergeSelectionMasks(current, incoming, mode);
  const known = _knownMaskBounds(mask);
  if (known !== undefined && (state.wandMask === incoming || mode === 'add')) {
    const ox = Number(incomingOffset?.x) || 0, oy = Number(incomingOffset?.y) || 0;
    const pad = Number.isInteger(ox) && Number.isInteger(oy) ? 0 : 1;
    let bounds = _clampRect(known && { x: known.x + ox - pad, y: known.y + oy - pad, w: known.w + 2 * pad, h: known.h + 2 * pad },
      state.imgWidth, state.imgHeight);
    const previous = state.wandMask === incoming ? null : _knownMaskBounds(current);
    if (previous !== undefined) {
      if (previous) bounds = _unionRect(previous, bounds);
      _setMaskBounds(state.wandMask, bounds);
    }
  }
  state.wandLayerId = layer.id;
  state.wandMaskSpace = 'document';
  state.selectionSource = source;
}

const _opaqueColors = new Map();
export function _isOpaqueColor(color) {
  if (!_opaqueColors.has(color)) {
    if (_opaqueColors.size >= _OPAQUE_COLOR_CACHE) _opaqueColors.clear();
    const probe = document.createElement('canvas');
    probe.width = probe.height = 1;
    const ctx = probe.getContext('2d');
    ctx.fillStyle = color;
    ctx.fillRect(0, 0, 1, 1);
    _opaqueColors.set(color, ctx.getImageData(0, 0, 1, 1).data[3] === 255);
  }
  return _opaqueColors.get(color);
}

function _mergeSelectionInPlace(target, mask, offset, mode) {
  if (!_IN_PLACE_SELECTION_MODES.has(mode)) return false;
  const width = state.imgWidth, height = state.imgHeight;
  if (target.width !== width || target.height !== height) return false;
  const ox = Number(offset?.x) || 0, oy = Number(offset?.y) || 0;
  const known = _knownMaskBounds(mask);
  let incoming = _offsetRect(known === undefined ? _maskBounds(mask) : known, ox, oy);
  if (incoming && (!Number.isInteger(ox) || !Number.isInteger(oy))) {
    incoming = { x: incoming.x - 1, y: incoming.y - 1, w: incoming.w + 2, h: incoming.h + 2 };
  }
  incoming = _clampRect(incoming, width, height);
  const previous = _maskBounds(target);
  let rect, next, operation = 'source-over';
  if (mode === 'replace') { rect = incoming; next = incoming; }
  else if (mode === 'add') { rect = incoming; next = _unionRect(previous, incoming); }
  else if (mode === 'subtract') { rect = _intersectRect(previous, incoming); next = previous; operation = 'destination-out'; }
  else { rect = previous; next = _intersectRect(previous, incoming); operation = 'destination-in'; }
  const ctx = target.getContext('2d');
  const oldBoundary = _peekCachedForCanvas(target, _BOUNDARY_KEY);
  const changed = [];
  if (mode === 'replace' && previous) {
    for (const area of _occupiedSelectionRects(target, previous)) {
      _drawTracked(ctx, area, () => ctx.clearRect(area.x, area.y, area.w, area.h));
      changed.push(area);
    }
  }
  if (rect) {
    _drawTracked(ctx, rect, () => {
      ctx.save();
      ctx.beginPath();
      ctx.rect(rect.x, rect.y, rect.w, rect.h);
      ctx.clip();
      if (mode === 'replace') ctx.clearRect(rect.x, rect.y, rect.w, rect.h);
      ctx.globalCompositeOperation = operation;
      ctx.drawImage(mask, ox, oy);
      ctx.restore();
    });
    changed.push(rect);
  }
  _setMaskBounds(target, next);
  if (oldBoundary !== undefined) _updateBoundary(target, oldBoundary, changed);
  return true;
}

function _occupiedSelectionRects(target, area) {
  const base = state.historyBase?.canvases.get('wand') === target && !_isHistoryDirty(target)
    ? state.historyBase.pixels.get('wand') : null;
  if (!base?.tiles || base.width !== target.width || base.height !== target.height) return [area];
  const tile = base.tile, cols = Math.ceil(base.width / tile);
  const rects = [];
  for (let ty = Math.floor(area.y / tile); ty * tile < area.y + area.h; ty += 1) {
    for (let tx = Math.floor(area.x / tile); tx * tile < area.x + area.w; tx += 1) {
      if (base.tiles[ty * cols + tx] === 0) continue;
      const hit = _intersectRect(area, { x: tx * tile, y: ty * tile, w: tile, h: tile });
      if (hit) rects.push(hit);
    }
  }
  return rects;
}

function _updateBoundary(target, oldBoundary, changed) {
  const width = target.width;
  const grown = changed.map(r => _clampRect({ x: r.x - 1, y: r.y - 1, w: r.w + 2, h: r.h + 2 }, width, target.height))
    .filter(Boolean);
  const inside = index => {
    const x = index % width, y = (index - x) / width;
    return grown.some(r => x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h);
  };
  const pixels = new Set(oldBoundary.filter(index => !inside(index)));
  for (const area of grown) for (const index of _boundaryPixelsInRect(target, area)) pixels.add(index);
  _setCachedForCanvas(target, _BOUNDARY_KEY, [...pixels].sort((a, b) => a - b));
}

export function _getWandSource(layer) {
  _watchHistoryContext(layer.ctx);
  const generation = _writeGeneration(layer.canvas);
  if (state.wandSrcCache && state.wandSrcCache.layerId === layer.id
      && state.wandSrcCache.canvas === layer.canvas
      && state.wandSrcCache.generation === generation) {
    return state.wandSrcCache;
  }
  const w = layer.canvas.width, h = layer.canvas.height;
  state.wandSrcCache = {
    layerId: layer.id, canvas: layer.canvas, generation, w, h,
    data: layer.ctx.getImageData(0, 0, w, h).data,
  };
  return state.wandSrcCache;
}

export function _wandHits(cx, cy) {
  if (!state.wandMask || !state.wandLayerId) return false;
  const layer = state.layers.find(l => l.id === state.wandLayerId);
  if (!layer) return false;
  const off = state.layerOffsets.get(layer.id) || { x: 0, y: 0 };
  const documentSpace = state.wandMaskSpace === 'document';
  const lx = Math.floor(documentSpace ? cx : cx - off.x);
  const ly = Math.floor(documentSpace ? cy : cy - off.y);
  if (lx < 0 || ly < 0 || lx >= state.wandMask.width || ly >= state.wandMask.height) return false;
  try {
    const px = state.wandMask.getContext('2d').getImageData(lx, ly, 1, 1).data;
    return px[3] > 128;
  } catch { return false; }
}

export function _runMagicWand(cx, cy, mode = 'replace', opts = {}) {
  if (!opts.retune && !opts.deferred) {
    const cleanup = _showWandLoading();
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        try {
          _runMagicWand(cx, cy, mode, { ...opts, deferred: true });
        } finally {
          cleanup();
        }
      });
    });
    return;
  }
  const layer = activeLayer();
  if (!layer) return;
  const activeMask = _getActiveMaskLayer();
  const sourceCanvas = activeMask ? activeMask.canvas : layer.canvas;
  const sourceCtx = activeMask ? activeMask.ctx : layer.ctx;
  if (!opts.retune) _saveState();
  state.wandLastSeed = { x: cx, y: cy, mode };
  const layerOffset = state.layerOffsets.get(layer.id) || { x: 0, y: 0 };
  const off = !activeMask || activeMask.mode === 'layer'
    ? {
        x: layerOffset.x + (activeMask?.offset?.x || 0),
        y: layerOffset.y + (activeMask?.offset?.y || 0),
      }
    : { x: 0, y: 0 };
  const lx = Math.floor(cx - off.x);
  const ly = Math.floor(cy - off.y);
  const w = sourceCanvas.width, h = sourceCanvas.height;
  if (lx < 0 || ly < 0 || lx >= w || ly >= h) return;
  const src = activeMask
    ? sourceCtx.getImageData(0, 0, w, h).data
    : _getWandSource(layer).data;
  const mask = _floodFillMask(src, w, h, lx, ly, state.wandTolerance);
  if (!mask) return;
  _commitSelectionMask(mask, layer, mode, 'wand', off);
  composite();
  _syncToolClearIndicators();
}

export async function _runSamSelection(e) {
  const layer = activeLayer();
  if (!layer) {
    if (uiModule) uiModule.showToast('Select a layer');
    return;
  }
  const coords = _canvasCoords(e, state.mainCanvas);
  const off = state.layerOffsets.get(layer.id) || { x: 0, y: 0 };
  const lx = Math.floor(coords.x - off.x);
  const ly = Math.floor(coords.y - off.y);
  if (lx < 0 || ly < 0 || lx >= layer.canvas.width || ly >= layer.canvas.height) return;

  let mode = state.wandMode || 'replace';
  if (e.shiftKey) mode = 'add';
  else if (e.altKey) mode = 'subtract';

  _cancelSamQuery(false);
  const controller = new AbortController();
  _samAbortController = controller;
  const cleanup = _showWandLoading();
  try {
    await _requestAndApplySamMask(layer, {
      points: [{ x: lx, y: ly, label: 1 }],
    }, mode, { x: coords.x, y: coords.y }, { signal: controller.signal });
  } catch (err) {
    if (err?.name !== 'AbortError' && uiModule) {
      uiModule.showToast(err.message || String(err), 7000);
    }
  } finally {
    cleanup();
    if (_samAbortController === controller) _samAbortController = null;
  }
}

export async function _runSamTextSelection() {
  const layer = activeLayer();
  if (!layer) {
    if (uiModule) uiModule.showToast('Select a layer');
    return;
  }
  const input = document.getElementById('ge-sam-query');
  const text = (input?.value || '').trim();
  if (!text) {
    if (uiModule) uiModule.showToast('Type an object to find');
    input?.focus();
    return;
  }
  const btn = document.getElementById('ge-sam-find');
  const old = btn?.innerHTML;
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="ge-btn-ai-mark" aria-hidden="true">' + svgIcon('sparkles', { size: 8 }) + '</span>Finding…';
  }
  _cancelSamQuery(false);
  const controller = new AbortController();
  _samAbortController = controller;
  const cleanup = _showWandLoading();
  try {
    await _requestAndApplySamMask(layer, { text }, state.wandMode || 'replace', null, { signal: controller.signal });
  } catch (err) {
    if (err?.name !== 'AbortError' && uiModule) {
      uiModule.showToast(err.message || String(err), 7000);
    }
  } finally {
    cleanup();
    if (_samAbortController === controller) _samAbortController = null;
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = old || '<span class="ge-btn-ai-mark" aria-hidden="true">' + svgIcon('sparkles', { size: 8 }) + '</span>Find';
    }
  }
}

async function _requestAndApplySamMask(layer, payload, mode, seedPoint, opts = {}) {
  const data = await apiJson('/api/image/mask', {
    method: 'POST',
    signal: opts.signal,
    body: { image: layer.canvas.toDataURL('image/png').split(',')[1], ...payload },
    fallback: 'Mask failed',
  });
  if (!data.mask) throw new Error(detailText(data, 'Mask failed'));
  if (!data.bbox) {
    throw new Error(data.grounding ? `Found ${data.grounding.label || 'object'}, but SAM returned an empty mask` : 'SAM returned an empty mask');
  }

  const img = new Image();
  await new Promise((resolve, reject) => {
    img.onload = resolve;
    img.onerror = () => reject(new Error('Failed to decode mask'));
    img.src = 'data:image/png;base64,' + data.mask;
  });
  const mask = document.createElement('canvas');
  mask.width = layer.canvas.width;
  mask.height = layer.canvas.height;
  const mctx = mask.getContext('2d');
  mctx.drawImage(img, 0, 0, mask.width, mask.height);
  const maskData = mctx.getImageData(0, 0, mask.width, mask.height);
  const md = maskData.data;
  for (let i = 0; i < md.length; i += 4) {
    const alpha = md[i];
    md[i] = 255;
    md[i + 1] = 255;
    md[i + 2] = 255;
    md[i + 3] = alpha;
  }
  mctx.putImageData(maskData, 0, 0);

  _saveState();
  _commitSelectionMask(mask, layer, mode, 'sam');
  state.wandLastSeed = seedPoint
    ? { x: seedPoint.x, y: seedPoint.y, mode, source: 'sam' }
    : { x: 0, y: 0, mode, source: 'sam-text' };
  state.wandMaskVisible = true;
  composite();
  _syncToolClearIndicators();
  if (data.grounding && uiModule) {
    const pct = Math.round((data.grounding.score || 0) * 100);
    uiModule.showToast(`Selected ${data.grounding.label || 'object'}${pct ? ` (${pct}%)` : ''}`, 2500);
  }
}

function _showWandLoading() {
  const area = state.container?.querySelector('.ge-canvas-area');
  if (!area) return () => {};
  const overlay = document.createElement('div');
  overlay.className = 'ge-wand-loading';
  let spinner = null;
  try {
    spinner = spinnerModule.createWhirlpool(30);
    spinner.element.style.cssText = 'width:30px;height:30px;margin:0;';
    overlay.appendChild(spinner.element);
  } catch (_) {
    overlay.textContent = 'Selecting...';
  }
  area.appendChild(overlay);
  return () => {
    try { spinner?.destroy?.(); } catch {}
    overlay.remove();
  };
}

function _drawWandOverlay() {
  if (!state.wandMask || !state.mainCtx) return;
  const layer = state.layers.find(l => l.id === state.wandLayerId);
  if (!layer) return;
  const off = state.wandMaskSpace === 'document'
    ? { x: 0, y: 0 }
    : (state.layerOffsets.get(layer.id) || { x: 0, y: 0 });
  const tint = document.createElement('canvas');
  tint.width = state.wandMask.width;
  tint.height = state.wandMask.height;
  const tc = tint.getContext('2d');
  tc.drawImage(state.wandMask, 0, 0);
  tc.globalCompositeOperation = 'source-in';
  tc.fillStyle = 'rgba(255, 60, 60, 1)';
  tc.fillRect(0, 0, tint.width, tint.height);
  state.mainCtx.save();
  state.mainCtx.globalAlpha = 0.4;
  state.mainCtx.drawImage(tint, off.x, off.y);
  state.mainCtx.globalAlpha = 1;
  state.mainCtx.restore();
}

export function _wandClear() { _deselectSelection(); }

export function _loadLayerAlphaAsSelection(layer) {
  if (!layer || !layer.canvas) return;
  const rendered = _renderLayerOutput(layer) || layer.canvas;
  const w = rendered.width, h = rendered.height;
  const src = rendered.getContext('2d').getImageData(0, 0, w, h).data;
  const mask = document.createElement('canvas');
  mask.width = w; mask.height = h;
  const mctx = mask.getContext('2d');
  const mdata = mctx.createImageData(w, h);
  for (let i = 0; i < w * h; i++) {
    if (src[i * 4 + 3] > 0) {
      mdata.data[i * 4]     = 255;
      mdata.data[i * 4 + 1] = 255;
      mdata.data[i * 4 + 2] = 255;
      mdata.data[i * 4 + 3] = 255;
    }
  }
  mctx.putImageData(mdata, 0, 0);
  _saveState();
  _commitSelectionMask(mask, layer, 'replace', 'wand');
  _activateSelectionCanvas(state.wandMask, 'wand');
  if (uiModule) uiModule.showToast('Layer pixels selected');
}

export function _loadMaskAsSelection(layer, mask) {
  if (!layer || !mask?.canvas) return;
  const layerOffset = state.layerOffsets.get(layer.id) || { x: 0, y: 0 };
  const maskOffset = mask.offset || { x: 0, y: 0 };
  const offset = mask.mode === 'layer'
    ? {
        x: layerOffset.x + (Number(maskOffset.x) || 0),
        y: layerOffset.y + (Number(maskOffset.y) || 0),
      }
    : (mask.space === 'document' ? { x: 0, y: 0 } : layerOffset);
  const documentMask = _selectionMaskToDocument(
    mask.canvas,
    mask.space === 'document' ? 'document' : 'layer',
    offset,
    state.imgWidth,
    state.imgHeight,
  );
  _saveState(`Load mask "${mask.name || 'Mask'}" as selection`);
  _activateSelectionCanvas(documentMask, 'mask');
  uiModule?.showToast('Mask loaded as selection');
}

export function _invertSelection() {
  if (state.wandMask && state.wandLayerId) {
    _saveState();
    const w = state.wandMask.width, h = state.wandMask.height;
    const ctx = state.wandMask.getContext('2d');
    const data = ctx.getImageData(0, 0, w, h);
    const d = data.data;
    for (let i = 0; i < d.length; i += 4) {
      const a = d[i + 3] > 128 ? 0 : 255;
      d[i] = 255; d[i + 1] = 255; d[i + 2] = 255; d[i + 3] = a;
    }
    ctx.putImageData(data, 0, 0);
    composite();
    if (uiModule) uiModule.showToast('Selection inverted');
    return true;
  }
  if (state.lassoPoints.length >= 3 && !state.lassoActive) {
    _saveState();
    const w = state.imgWidth, h = state.imgHeight;
    const c = document.createElement('canvas');
    c.width = w; c.height = h;
    const cctx = c.getContext('2d');
    cctx.fillStyle = '#fff';
    cctx.fillRect(0, 0, w, h);
    cctx.globalCompositeOperation = 'destination-out';
    cctx.beginPath();
    cctx.moveTo(state.lassoPoints[0].x, state.lassoPoints[0].y);
    for (let i = 1; i < state.lassoPoints.length; i++) cctx.lineTo(state.lassoPoints[i].x, state.lassoPoints[i].y);
    cctx.closePath();
    cctx.fill();
    state.wandMask = c;
    state.wandLayerId = state.activeLayerId;
    state.wandMaskSpace = 'document';
    state.selectionSource = 'lasso';
    state.wandLastSeed = null;
    state.lassoPoints = [];
    state.lassoActive = false;
    composite();
    if (uiModule) uiModule.showToast('Selection inverted (converted to wand)');
    return true;
  }
  return false;
}

export function _wandToMask() {
  if (!state.wandMask || !state.wandLayerId) return;
  const selectionLayer = state.layers.find(l => l.id === state.wandLayerId);
  const layer = activeLayer() || selectionLayer;
  if (!layer) return;
  const selectionOffset = selectionLayer
    ? (state.layerOffsets.get(selectionLayer.id) || { x: 0, y: 0 })
    : { x: 0, y: 0 };
  state.activeLayerId = layer.id;
  const mask = _ensureActiveMaskLayer();
  if (!mask) return;
  state.maskCanvas = mask.canvas;
  state.maskCtx = mask.ctx;
  const wFeather = parseInt(document.getElementById('ge-wand-feather')?.value || '0', 10);
  const wGrow = parseInt(document.getElementById('ge-wand-grow')?.value || '0', 10);
  let refinedWand = _selectionMaskToDocument(
    state.wandMask,
    state.wandMaskSpace || 'layer',
    selectionOffset,
    state.imgWidth,
    state.imgHeight,
  );
  if (wGrow !== 0) {
    const c = document.createElement('canvas');
    c.width = state.wandMask.width; c.height = state.wandMask.height;
    const bctx = c.getContext('2d');
    bctx.filter = `blur(${Math.abs(wGrow)}px)`;
    bctx.drawImage(state.wandMask, 0, 0);
    bctx.filter = 'none';
    const blurred = bctx.getImageData(0, 0, c.width, c.height).data;
    const out = bctx.createImageData(c.width, c.height);
    const od = out.data;
    const thr = wGrow > 0 ? 32 : 200;
    for (let i = 0; i < od.length; i += 4) {
      const a = blurred[i + 3] >= thr ? 255 : 0;
      od[i] = a; od[i + 1] = a; od[i + 2] = a; od[i + 3] = a;
    }
    bctx.putImageData(out, 0, 0);
    refinedWand = c;
  }
  if (wFeather > 0) {
    const c = document.createElement('canvas');
    c.width = refinedWand.width; c.height = refinedWand.height;
    const fctx = c.getContext('2d');
    fctx.filter = `blur(${wFeather}px)`;
    fctx.drawImage(refinedWand, 0, 0);
    fctx.filter = 'none';
    refinedWand = c;
  }
  const tmp = document.createElement('canvas');
  tmp.width = state.maskCanvas.width;
  tmp.height = state.maskCanvas.height;
  const tctx = tmp.getContext('2d');
  tctx.drawImage(refinedWand, 0, 0);
  const incoming = tctx.getImageData(0, 0, tmp.width, tmp.height);
  const cur = state.maskCtx.getImageData(0, 0, state.maskCanvas.width, state.maskCanvas.height);
  for (let i = 0; i < incoming.data.length; i += 4) {
    if (incoming.data[i + 3] > cur.data[i + 3]) {
      cur.data[i]     = 255;
      cur.data[i + 1] = 255;
      cur.data[i + 2] = 255;
      cur.data[i + 3] = incoming.data[i + 3];
    }
  }
  state.maskCtx.putImageData(cur, 0, 0);
  state.wandMask = null;
  state.wandLayerId = null;
  state.wandMaskSpace = 'layer';
  state.selectionSource = null;
  state.wandLastSeed = null;
  mask.visible = true;
  layer.activeMaskId = mask.id;
  state.maskVisible = true;
  composite();
  _renderLayerPanel();
  if (uiModule) uiModule.showToast('Selection added to mask');
}
