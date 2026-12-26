/** Layer rendering and document composite (full, region, async), compare and overlays. */
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { drawCheckerboard as _drawCheckerboard } from './checkerboard.js';
import { renderLayerWithAdjLayers as _renderLayerWithAdjLayers } from './fx/pixel-pass.js';
import { renderEffects as _renderEffects, effectsWithPreview as _effectsWithPreview, renderEffectsAsync as _renderEffectsAsync } from './effects.js';
import { createRenderGeneration as _createRenderGeneration } from './render-cancellation.js';
import { renderWithLayerMasks as _renderWithLayerMasks } from './composite-helpers.js';
import { drawAdjustmentLayer as _drawAdjustmentLayer, drawAdjustmentLayerAsync as _drawAdjustmentLayerAsync } from './adjustment-layer.js';
import { state } from './state.js';
import { watchContext as _watchHistoryContext, writeGeneration as _writeGeneration } from './history-dirty.js';
import { drawGroupedLayers as _drawGroupedLayers, drawGroupedLayersAsync as _drawGroupedLayersAsync } from './layer-groups.js';
import { clampRect as _clampRect } from './mask-bounds.js';
import { _editorGestureActive } from './drafts.js';
import { _snapshotState } from './history-snapshots.js';
import {
  _activeParentLayer,
  _getActiveMaskLayer,
  _layerPanelRenderer,
  activeLayer,
} from './layer-model.js';
import { _syncToolClearIndicators } from './pixel-ops.js';
import { _getWandSource, _refreshSelectionOverlay } from './selection-ops.js';
import { _drawMarqueeOverlay, _drawTransformHandles, _penTool } from './tool-controllers.js';

const _COMPOSITE_REGION_PAD = 1;
const _FEATHER_REACH = 3;
const HISTORY_PRECAPTURE_TIMEOUT_MS = 2000;


const _regionMaskOutputs = new WeakMap();

function _layerRegion(layer, offset) {
  const clip = state.compositeClip;
  if (!clip) return null;
  return _clampRect({ x: clip.x - offset.x, y: clip.y - offset.y, w: clip.w, h: clip.h },
    layer.canvas.width, layer.canvas.height) || { x: 0, y: 0, w: 0, h: 0 };
}

export function _renderLayerOutput(layer, shouldContinue = () => true) {
  const offset = state.layerOffsets.get(layer.id) || { x: 0, y: 0 };
  const region = _layerRegion(layer, offset);
  const rendered = _renderEffects(_renderLayerWithAdjLayers(layer, region), _effectsWithPreview(layer), shouldContinue);
  if (!region) return _renderWithLayerMasks(rendered, layer, offset);
  if (!_regionMaskOutputs.has(layer)) _regionMaskOutputs.set(layer, document.createElement('canvas'));
  return _renderWithLayerMasks(rendered, layer, offset, { into: _regionMaskOutputs.get(layer), clip: region });
}

export const _renderGeneration = _createRenderGeneration();

export function _drawDocumentLayers(ctx, shouldContinue = () => true) {
  const renderLayer = layer => _renderLayerOutput(layer, shouldContinue);
  _drawGroupedLayers(
    ctx,
    state,
    renderLayer,
    (target, layer, base) => _drawAdjustmentLayer(target, state, layer, base, renderLayer),
    (base, group, renderGroupContinue) => _renderEffects(base, _effectsWithPreview(group), renderGroupContinue),
    shouldContinue,
  );
}

async function _renderLayerOutputAsync(layer, shouldContinue = () => true) {
  const rendered = await _renderEffectsAsync(_renderLayerWithAdjLayers(layer), _effectsWithPreview(layer), shouldContinue);
  return _renderWithLayerMasks(rendered, layer, state.layerOffsets.get(layer.id) || { x: 0, y: 0 });
}

async function _drawDocumentLayersAsync(ctx, shouldContinue = () => true) {
  const renderLayer = layer => _renderLayerOutputAsync(layer, shouldContinue);
  await _drawGroupedLayersAsync(
    ctx,
    state,
    renderLayer,
    (target, layer, base) => _drawAdjustmentLayerAsync(
      target,
      state,
      layer,
      base,
      item => _renderLayerOutputAsync(item, shouldContinue),
      shouldContinue,
    ),
    (base, group, renderGroupContinue) => _renderEffectsAsync(base, _effectsWithPreview(group), renderGroupContinue),
    shouldContinue,
  );
}

function _hasRetainedEffects() {
  return state.layers.some(layer => (layer.effects && layer.effects.length) || layer._effectPreview)
    || (state.layerGroups || []).some(group => (group.effects && group.effects.length) || group._effectPreview);
}

let _layerPreviewTimer;
function _finishComposite(render, documentCanvas, clip = null) {
  if (!render.isCurrent()) return;
  clearTimeout(_layerPreviewTimer);
  _layerPreviewTimer = setTimeout(() => {
    if (render.isCurrent() && !state.drawing) _layerPanelRenderer.refreshPreviews();
  }, 100);
  state.documentRenderReady = true;
  if (!state.compareBaselineCanvas && !state.compareActive && documentCanvas.width && documentCanvas.height) {
    state.compareBaselineCanvas = document.createElement('canvas');
    state.compareBaselineCanvas.width = documentCanvas.width;
    state.compareBaselineCanvas.height = documentCanvas.height;
    state.compareBaselineCanvas.getContext('2d').drawImage(documentCanvas, 0, 0);
  }
  const displayCanvas = state.compareActive && state.compareBaselineCanvas
    ? state.compareBaselineCanvas
    : documentCanvas;
  state.mainCtx.drawImage(displayCanvas, 0, 0);
  if (state.compareActive && state.compareBaselineCanvas) return;
  const inspectedMask = state.maskInspectMode ? _getActiveMaskLayer() : null;
  if (inspectedMask?.canvas) {
    const ctx = state.mainCtx;
    const parent = _activeParentLayer();
    const layerOffset = parent ? (state.layerOffsets.get(parent.id) || { x: 0, y: 0 }) : { x: 0, y: 0 };
    const maskOffset = inspectedMask.mode === 'layer' && inspectedMask.space !== 'document'
      ? {
          x: (Number(layerOffset.x) || 0) + (Number(inspectedMask.offset?.x) || 0),
          y: (Number(layerOffset.y) || 0) + (Number(inspectedMask.offset?.y) || 0),
        }
      : { x: 0, y: 0 };
    ctx.save();
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;
    ctx.fillStyle = '#111';
    ctx.fillRect(0, 0, state.mainCanvas.width, state.mainCanvas.height);
    ctx.drawImage(inspectedMask.canvas, maskOffset.x, maskOffset.y);
    ctx.restore();
  }
  if (state.maskVisible && !inspectedMask) {
    let _haveAny = false;
    if (!state.compositeMaskUnion) state.compositeMaskUnion = document.createElement('canvas');
    const union = state.compositeMaskUnion;
    if (union.width !== state.mainCanvas.width) union.width = state.mainCanvas.width;
    if (union.height !== state.mainCanvas.height) union.height = state.mainCanvas.height;
    const uctx = union.getContext('2d');
    uctx.save();
    if (clip) {
      uctx.beginPath();
      uctx.rect(clip.x, clip.y, clip.w, clip.h);
      uctx.clip();
    }
    uctx.clearRect(0, 0, union.width, union.height);
    uctx.globalCompositeOperation = 'lighter';
    for (const ly of state.layers) {
      if (!ly.masks || !ly.masks.length) continue;
      for (const mk of ly.masks) {
        if (mk.mode === 'layer') continue;
        if (!mk.visible) continue;
        if (!mk.canvas || !mk.canvas.width || !mk.canvas.height) continue;
        uctx.drawImage(mk.canvas, 0, 0);
        _haveAny = true;
      }
    }
    uctx.globalCompositeOperation = 'source-over';
    if (_haveAny) {
      uctx.globalCompositeOperation = 'source-in';
      uctx.fillStyle = state.maskTintColor || 'rgba(255, 50, 50, 1)';
      uctx.fillRect(0, 0, union.width, union.height);
      uctx.globalCompositeOperation = 'source-over';
      state.mainCtx.globalAlpha = state.maskTintOpacity;
      state.mainCtx.drawImage(union, 0, 0);
      state.mainCtx.globalAlpha = 1;
    }
    uctx.restore();
  }
  if (state.transformActive) _drawTransformHandles();
  else if (state.transformOverlay) state.transformOverlay.style.display = 'none';
  if (state.marqueeActive && state.marqueeRect) _drawMarqueeOverlay();
  _penTool.draw();
  if (state.cropRect && !state.cropping) _drawCropOverlay();
  if (state.activeSnapGuides && state.activeSnapGuides.length) _drawSnapGuides();
  state.precisionGuides?.drawDocumentOverlay();
  _refreshSelectionOverlay();
  // Selection state can't change mid-stroke; the stroke's closing full composite syncs.
  if (!clip) _syncToolClearIndicators();
}

function _maxMaskFeather() {
  let feather = 0;
  const scan = masks => {
    for (const mask of masks || []) {
      if (mask.visible === false) continue;
      const value = Number(mask.feather);
      if (Number.isFinite(value) && value > feather) feather = Math.min(200, value);
    }
  };
  for (const layer of state.layers) scan(layer.masks);
  for (const group of state.layerGroups || []) scan(group.masks);
  return feather;
}

/**
 * Redraw only a document rect (stroke frames). Everything outside it must be unchanged since the last
 * finished composite; falls back to a full composite when the document canvas isn't current or the
 * render is async (retained effects).
 */
export function compositeRegion(rect) {
  const documentCanvas = state.documentCompositeCanvas;
  const pad = _COMPOSITE_REGION_PAD + Math.ceil(_maxMaskFeather() * _FEATHER_REACH);
  const clip = rect && _clampRect({ x: rect.x - pad, y: rect.y - pad, w: rect.w + 2 * pad, h: rect.h + 2 * pad },
    state.imgWidth, state.imgHeight);
  if (!state.mainCtx || !clip || !documentCanvas || !state.documentRenderReady || state.compareActive
      || state.asyncCompositeInFlight || _hasRetainedEffects()
      || documentCanvas.width !== state.imgWidth || documentCanvas.height !== state.imgHeight
      || state.mainCanvas.width !== state.imgWidth || state.mainCanvas.height !== state.imgHeight) {
    composite();
    return;
  }
  const render = _renderGeneration.begin();
  const main = state.mainCtx;
  const documentCtx = documentCanvas.getContext('2d');
  const clipTo = ctx => {
    ctx.save();
    ctx.beginPath();
    ctx.rect(clip.x, clip.y, clip.w, clip.h);
    ctx.clip();
  };
  clipTo(main);
  try {
    main.clearRect(clip.x, clip.y, clip.w, clip.h);
    _drawCheckerboard(main, state.mainCanvas.width, state.mainCanvas.height);
    clipTo(documentCtx);
    state.compositeClip = clip;
    try { _drawDocumentLayers(documentCtx, render.isCurrent); }
    finally {
      state.compositeClip = null;
      documentCtx.restore();
    }
    _finishComposite(render, documentCanvas, clip);
  } finally {
    main.restore();
  }
  _documentSignature = render.isCurrent() ? _renderSignature() : null;
  _scheduleHistoryPrecapture();
}

let _documentSignature = null;
const _canvasIds = new WeakMap();
let _nextCanvasId = 1;

function _canvasKey(canvas) {
  if (!canvas) return '-';
  if (!_canvasIds.has(canvas)) _canvasIds.set(canvas, _nextCanvasId++);
  const ctx = canvas.getContext?.('2d');
  if (ctx) _watchHistoryContext(ctx);
  const generation = _writeGeneration(canvas);
  if (generation === null) throw new Error('unwatched canvas');
  return `${_canvasIds.get(canvas)}.${generation}.${canvas.width}x${canvas.height}`;
}

function _maskKey(mask) {
  return [mask.id, _canvasKey(mask.canvas), mask.visible !== false, mask.mode, mask.space,
    mask.offset?.x, mask.offset?.y, mask.density, mask.feather].join(',');
}

/** Everything the document and main canvas are drawn from (pixels by write generation); null if not knowable. */
function _renderSignature() {
  try {
    const layers = state.layers.map(layer => {
      const offset = state.layerOffsets.get(layer.id) || { x: 0, y: 0 };
      return [layer.id, _canvasKey(layer.canvas), layer.visible, layer.opacity, layer.blendMode, layer.kind,
        !!layer.clipped, offset.x, offset.y, JSON.stringify(layer.adjLayers || []), JSON.stringify(layer._stagedAdj || null),
        !!layer._adjCompare, !!layer._adjPreview, layer._editingAdjId || '', JSON.stringify(layer.adjustment || null),
        (layer.effects || []).length, !!layer._effectPreview, (layer.masks || []).map(_maskKey).join(';')].join('|');
    });
    const groups = (state.layerGroups || []).map(group => [group.id, (group.layerIds || []).join(','), group.parentId || '',
      group.visible !== false, group.opacity, group.blendMode, (group.effects || []).length, !!group._effectPreview,
      (group.masks || []).map(_maskKey).join(';')].join('|'));
    return [state.imgWidth, state.imgHeight, !!state.compareActive, !!state.maskInspectMode, !!state.maskVisible,
      state.maskTintOpacity, state.maskTintColor, state.tool === 'pen', state.activeLayerId, JSON.stringify(state.cropRect || null),
      !!state.cropping, !!state.marqueeActive, JSON.stringify(state.marqueeRect || null), !!state.transformActive,
      (state.activeSnapGuides || []).length, state.mainCanvas?.width, state.mainCanvas?.height,
      layers.join('#'), groups.join('#')].join('~');
  } catch {
    return null;
  }
}

let _precaptureHandle = null;
export function _scheduleHistoryPrecapture() {
  if (_precaptureHandle !== null || state.drawing || typeof requestIdleCallback !== 'function') return;
  _precaptureHandle = requestIdleCallback(() => {
    _precaptureHandle = null;
    if (!state.editorOpen || !state.layers.length || _editorGestureActive()) return;
    if (state.groupPreviewsStale) {
      state.groupPreviewsStale = false;
      composite();
    }
    try { _snapshotState(state.undoStack.at(-1)); } catch (e) { console.error('[gallery] history precapture:', e); }
    if (state.tool === 'wand' && !_getActiveMaskLayer()) {
      const layer = activeLayer();
      if (layer?.canvas?.width) {
        try { _getWandSource(layer); } catch (e) { console.error('[gallery] wand source warm-up:', e); }
      }
    }
  }, { timeout: HISTORY_PRECAPTURE_TIMEOUT_MS });
}

/** True when nothing drawn has changed since the last finished sync composite. */
export function _documentCurrent() {
  return !!_documentSignature && !!state.documentRenderReady && !state.asyncCompositeInFlight
    && _renderSignature() === _documentSignature;
}

export function composite() {
  if (!state.mainCtx) return;
  _documentSignature = null;
  const asyncComposite = _hasRetainedEffects()
    && typeof Worker !== 'undefined'
    && typeof OffscreenCanvas !== 'undefined';
  if (asyncComposite && state.asyncCompositeInFlight) {
    _renderGeneration.invalidate();
    state.asyncCompositeQueued = true;
    state.documentRenderReady = false;
    return;
  }
  const render = _renderGeneration.begin();
  state.documentRenderReady = false;
  state.mainCtx.clearRect(0, 0, state.mainCanvas.width, state.mainCanvas.height);
  _drawCheckerboard(state.mainCtx, state.mainCanvas.width, state.mainCanvas.height);
  if (!state.documentCompositeCanvas) state.documentCompositeCanvas = document.createElement('canvas');
  const documentCanvas = state.documentCompositeCanvas;
  if (documentCanvas.width !== state.imgWidth || documentCanvas.height !== state.imgHeight) {
    documentCanvas.width = state.imgWidth;
    documentCanvas.height = state.imgHeight;
  }
  if (asyncComposite && documentCanvas.width && documentCanvas.height) {
    state.mainCtx.drawImage(documentCanvas, 0, 0);
  }
  if (asyncComposite) {
    const renderPromise = _drawDocumentLayersAsync(documentCanvas.getContext('2d'), render.isCurrent)
      .then(() => _finishComposite(render, documentCanvas))
      .catch(() => {
        if (!render.isCurrent()) return;
        _drawDocumentLayers(documentCanvas.getContext('2d'), render.isCurrent);
        _finishComposite(render, documentCanvas);
      });
    const job = {};
    job.promise = renderPromise.then(() => {
      if (state.asyncCompositeInFlight !== job) return;
      state.asyncCompositeInFlight = null;
      if (state.asyncCompositeQueued) {
        state.asyncCompositeQueued = false;
        composite();
      }
    }, () => {
      if (state.asyncCompositeInFlight !== job) return;
      state.asyncCompositeInFlight = null;
      if (state.asyncCompositeQueued) {
        state.asyncCompositeQueued = false;
        composite();
      }
    });
    state.asyncCompositeInFlight = job;
    return;
  }
  _drawDocumentLayers(documentCanvas.getContext('2d'), render.isCurrent);
  _finishComposite(render, documentCanvas);
  _documentSignature = render.isCurrent() ? _renderSignature() : null;
  _scheduleHistoryPrecapture();
}

export function _toggleCompare() {
  if (!state.compareBaselineCanvas) {
    uiModule?.showToast?.('Compare is available after the document finishes loading');
    return;
  }
  state.compareActive = !state.compareActive;
  const button = document.getElementById('ge-compare-btn');
  if (button) {
    button.setAttribute('aria-pressed', state.compareActive ? 'true' : 'false');
    button.classList.toggle('active', state.compareActive);
    button.title = state.compareActive ? 'Show the current document' : 'Show the document before editing';
  }
  composite();
}

function _drawSnapGuides() {
  const ctx = state.mainCtx;
  ctx.save();
  ctx.strokeStyle = 'rgba(224, 108, 117, 0.85)';
  ctx.lineWidth = 1 / state.zoom;
  ctx.setLineDash([4 / state.zoom, 3 / state.zoom]);
  for (const g of state.activeSnapGuides) {
    ctx.beginPath();
    if (g.vertical) {
      ctx.moveTo(g.x, 0);
      ctx.lineTo(g.x, state.imgHeight);
    } else {
      ctx.moveTo(0, g.y);
      ctx.lineTo(state.imgWidth, g.y);
    }
    ctx.stroke();
  }
  ctx.restore();
}

function _drawCropOverlay() {
  if (!state.cropRect || !state.mainCtx || !state.mainCanvas) return;
  const { x, y, w, h } = state.cropRect;
  state.mainCtx.fillStyle = 'rgba(0,0,0,0.4)';
  state.mainCtx.fillRect(0, 0, state.mainCanvas.width, state.mainCanvas.height);
  state.mainCtx.clearRect(x, y, w, h);
  state.mainCtx.save();
  state.mainCtx.beginPath();
  state.mainCtx.rect(x, y, w, h);
  state.mainCtx.clip();
  _drawCheckerboard(state.mainCtx, state.mainCanvas.width, state.mainCanvas.height);
  if (state.documentCompositeCanvas) state.mainCtx.drawImage(state.documentCompositeCanvas, 0, 0);
  state.mainCtx.globalAlpha = 1;
  state.mainCtx.restore();
  state.mainCtx.strokeStyle = '#fff';
  state.mainCtx.lineWidth = 1;
  state.mainCtx.setLineDash([4, 4]);
  state.mainCtx.strokeRect(x, y, w, h);
  state.mainCtx.setLineDash([]);
}
