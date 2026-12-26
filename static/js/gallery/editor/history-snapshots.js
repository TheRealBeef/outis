/** Undo history: snapshot, save, restore, undo / redo. */
import { normalizeEffect as _normalizeEffect } from './effects.js';
import { normalizeAdjustmentData as _normalizeAdjustmentData } from './adjustment-layer.js';
import { state } from './state.js';
import { cloneDocumentValue as _cloneDocumentValue } from './document-codec.js';
import {
  snapshotByteSize as _snapshotByteSize,
  trimHistoryStack as _trimHistoryStack,
  capturePixels as _capturePixels,
  captureDirtyPixels as _captureDirtyPixels,
  captureBoundedPixels as _captureBoundedPixels,
  uniformPixels as _uniformPixels,
  putPixels as _putPixels,
  snapshotPixelMap as _snapshotPixelMap,
} from './history-budget.js';
import {
  ALL as _DIRTY_ALL,
  watchContext as _watchHistoryContext,
  quietly as _quietly,
  takeDirty as _takeHistoryDirty,
} from './history-dirty.js';
import { normalizeTextData as _normalizeTextData } from './text-layer.js';
import { normalizeShapeData as _normalizeShapeData } from './shape-layer.js';
import { createPlacedData as _createPlacedData, renderPlacedLayer as _renderPlacedLayer } from './placed-layer.js';
import { normalizeLayerLocks as _normalizeLayerLocks, normalizeLayerGroups as _normalizeLayerGroups } from './layer-groups.js';
import { normalizeLayerClipping as _normalizeLayerClipping } from './layer-clipping.js';
import { knownMaskBounds as _knownMaskBounds, peekCachedForCanvas as _peekCachedForCanvas } from './mask-bounds.js';
import { createHistoryPanel } from './history-panel.js';
import { composite } from './compositor.js';
import { _schedulePersist } from './drafts.js';
import { _getActiveMaskLayer, _renderLayerPanel } from './layer-model.js';
import { _syncToolClearIndicators } from './pixel-ops.js';
import { _fitZoom } from './viewport.js';


export const _UNIFORM_KEY = 'uniform';
const _EMPTY_DIRTY = new Set();

export function _snapshotState(ref = null) {
  const refs = _snapshotPixelMap(ref);
  const base = state.historyBase;
  const dirty = _takeHistoryDirty();
  state.historyBase = null;
  const canvases = new Map();
  const cap = (path, ctx, w, h) => {
    _watchHistoryContext(ctx);
    canvases.set(path, ctx.canvas);
    const known = base?.canvases.get(path) === ctx.canvas ? base.pixels.get(path) : null;
    const uniform = _peekCachedForCanvas(ctx.canvas, _UNIFORM_KEY);
    if (uniform !== undefined) return _uniformPixels(w, h, uniform);
    const marks = known ? dirty.get(ctx.canvas) : _DIRTY_ALL;
    if (marks === _DIRTY_ALL) {
      const bounds = _knownMaskBounds(ctx.canvas);
      if (bounds !== undefined) return _captureBoundedPixels(ctx, w, h, bounds);
      return _capturePixels(ctx, w, h, refs.get(path));
    }
    return _captureDirtyPixels(ctx, w, h, known, marks || _EMPTY_DIRTY);
  };
  let wand = null;
  if (state.wandMask) {
    try {
      const wctx = state.wandMask.getContext('2d');
      wand = {
        layerId: state.wandLayerId,
        space: state.wandMaskSpace || 'layer',
        source: state.selectionSource || null,
        w: state.wandMask.width,
        h: state.wandMask.height,
        imageData: cap('wand', wctx, state.wandMask.width, state.wandMask.height),
        seed: state.wandLastSeed ? { ...state.wandLastSeed } : null,
      };
    } catch {}
  }
  const snapshot = {
    imgWidth: state.imgWidth,
    imgHeight: state.imgHeight,
    activeLayerId: state.activeLayerId,
    selectedLayerIds: [...(state.selectedLayerIds || [])],
    selectionAnchorId: state.selectionAnchorId || null,
    layerGroups: (state.layerGroups || []).map(group => ({
      id: group.id,
      name: group.name,
      layerIds: [...(group.layerIds || [])],
      parentId: group.parentId || null,
      visible: group.visible !== false,
      opacity: group.opacity,
      blendMode: group.blendMode,
      locked: !!group.locked,
      collapsed: !!group.collapsed,
      activeMaskId: group.activeMaskId || null,
      effects: (group.effects || []).map(effect => _cloneDocumentValue(_normalizeEffect(effect), null)),
      masks: (group.masks || []).map(mask => {
        let imageData = null;
        try { imageData = cap(`group:${group.id}:mask:${mask.id}`, mask.ctx, mask.canvas.width, mask.canvas.height); } catch {}
        return {
          id: mask.id,
          name: mask.name,
          visible: mask.visible !== false,
          mode: 'group',
          space: 'document',
          canvasW: mask.canvas.width,
          canvasH: mask.canvas.height,
          imageData,
        };
      }),
    })),
    activeGroupId: state.activeGroupId || null,
    nextLayerId: state.nextLayerId,
    wand,
    savedSelections: (state.savedSelections || []).map(selection => {
      let imageData = null;
      try { imageData = cap(`sel:${selection.id}`, selection.canvas.getContext('2d'), selection.canvas.width, selection.canvas.height); } catch {}
      return { id: selection.id, name: selection.name, w: selection.canvas.width, h: selection.canvas.height, imageData };
    }),
    lastSelection: (() => {
      const canvas = state.lastSelection?.canvas;
      if (!canvas) return null;
      let imageData = null;
      try { imageData = cap('last', canvas.getContext('2d'), canvas.width, canvas.height); } catch {}
      return { w: canvas.width, h: canvas.height, imageData };
    })(),
    nextSavedSelectionId: state.nextSavedSelectionId,
    lassoPoints: (state.lassoPoints || []).map(point => ({ ...point })),
    lassoActive: !!state.lassoActive,
    guides: {
      vertical: [...(state.guides?.vertical || [])],
      horizontal: [...(state.guides?.horizontal || [])],
    },
    layers: state.layers.map(l => {
      let imageData = null;
      try {
        if (l.canvas.width > 0 && l.canvas.height > 0) {
          imageData = cap(`layer:${l.id}`, l.ctx, l.canvas.width, l.canvas.height);
        }
      } catch (_) { /* imageData=null, restore skips */ }
      let placed = null;
      if (l.kind === 'placed' && l.placed?.sourceCanvas) {
        let sourceImageData = null;
        try {
          sourceImageData = cap(
            `layer:${l.id}:placed`, l.placed.sourceCanvas.getContext('2d'),
            l.placed.sourceCanvas.width, l.placed.sourceCanvas.height,
          );
        } catch {}
        placed = {
          sourceW: l.placed.sourceCanvas.width,
          sourceH: l.placed.sourceCanvas.height,
          sourceImageData,
          sourceName: l.placed.sourceName || 'Placed image',
          matrix: Array.isArray(l.placed.matrix) ? [...l.placed.matrix] : [1, 0, 0, 1, 0, 0],
        };
      }
      return {
        id: l.id, name: l.name, visible: l.visible, opacity: l.opacity, locked: l.locked,
        locks: _normalizeLayerLocks(l.locks),
        clipped: !!l.clipped,
        blendMode: l.blendMode || 'source-over',
        kind: l.kind || 'raster',
        text: _cloneDocumentValue(l.text, null),
        shape: _cloneDocumentValue(l.shape, null),
        adjustment: _cloneDocumentValue(l.adjustment, null),
        effects: (l.effects || []).map((effect, fxIndex) => {
          const normalized = _normalizeEffect(effect);
          const mask = effect?.mask;
          if (!mask?.canvas) return normalized;
          let imageData = null;
          try { imageData = cap(`layer:${l.id}:fx:${fxIndex}`, mask.ctx, mask.canvas.width, mask.canvas.height); } catch {}
          return {
            ...normalized,
            mask: {
              id: mask.id,
              name: mask.name || 'Effect Mask',
              visible: mask.visible !== false,
              canvasW: mask.canvas.width,
              canvasH: mask.canvas.height,
              imageData,
            },
          };
        }),
        placed,
        canvasW: l.canvas.width,
        canvasH: l.canvas.height,
        imageData,
        offset: { ...(state.layerOffsets.get(l.id) || { x: 0, y: 0 }) },
        adjustments: (() => {
          try { return JSON.parse(JSON.stringify(l.adjustments || {})); }
          catch (e) { console.error('[gallery] adjustments not serializable, dropping from snapshot:', e); return {}; }
        })(),
        adjLayers: (() => {
          try { return l.adjLayers ? JSON.parse(JSON.stringify(l.adjLayers)) : []; }
          catch (e) { console.error('[gallery] adjLayers not serializable, dropping from snapshot:', e); return []; }
        })(),
        masks: (l.masks || []).map(m => {
          let mImageData = null;
          try {
            if (m.canvas.width > 0 && m.canvas.height > 0) {
              mImageData = cap(`layer:${l.id}:mask:${m.id}`, m.ctx, m.canvas.width, m.canvas.height);
            }
          } catch (_) {}
          return {
            id: m.id,
            name: m.name,
            visible: m.visible !== false,
            mode: m.mode || 'selection',
            space: m.space || (m.mode === 'layer' ? 'layer' : 'document'),
            linked: m.mode === 'layer' ? m.linked !== false : true,
            offset: { x: Number(m.offset?.x) || 0, y: Number(m.offset?.y) || 0 },
            canvasW: m.canvas.width,
            canvasH: m.canvas.height,
            imageData: mImageData,
          };
        }),
        activeMaskId: l.activeMaskId || null,
        isBase: !!l.isBase,
      };
    }),
  };
  snapshot._bytes = _snapshotByteSize(snapshot);
  state.historyBase = { pixels: _snapshotPixelMap(snapshot), canvases };
  return snapshot;
}

export function _saveState(label) {
  // Each step isolated: snapshot failure loses one undo step, not the action.
  try {
    const snap = _snapshotState(state.undoStack.at(-1));
    snap._label = label || 'Edit';
    snap._ts = Date.now();
    state.undoStack.push(snap);
    _trimHistoryStack(state.undoStack);
    state.redoStack = [];
  } catch (e) {
    console.error('[gallery] saveState snapshot failed (continuing without this undo step):', e);
  }
  try { _schedulePersist(); } catch (e) { console.error('[gallery] schedulePersist:', e); }
  try { _refreshHistoryPanelIfOpen(); } catch (e) { console.error('[gallery] refreshHistoryPanel:', e); }
}

export function _restoreState(snap, current = null) {
  const bases = _snapshotPixelMap(current);
  const restored = new Map();
  const put = (path, ctx, pixels, base) => {
    _watchHistoryContext(ctx);
    _quietly(() => _putPixels(ctx, pixels, base));
    restored.set(path, ctx.canvas);
  };
  const dimsChanged = snap.imgWidth && snap.imgHeight &&
    (snap.imgWidth !== state.imgWidth || snap.imgHeight !== state.imgHeight);
  if (snap.imgWidth && snap.imgHeight) {
    state.imgWidth = snap.imgWidth;
    state.imgHeight = snap.imgHeight;
    if (state.mainCanvas) {
      state.mainCanvas.width = snap.imgWidth;
      state.mainCanvas.height = snap.imgHeight;
    }
    if (state.maskCanvas) {
      state.maskCanvas.width = snap.imgWidth;
      state.maskCanvas.height = snap.imgHeight;
    }
  }
  const layerStates = snap.layers || snap;
  const _existingById = new Map(state.layers.map(l => [l.id, l]));
  const _rebuilt = [];
  for (const s of layerStates) {
    let layer = _existingById.get(s.id);
    const _existed = !!layer;
    if (!layer) {
      const c = document.createElement('canvas');
      c.width = s.canvasW || state.imgWidth;
      c.height = s.canvasH || state.imgHeight;
      layer = { id: s.id, name: s.name, canvas: c, ctx: c.getContext('2d'),
                visible: true, opacity: 1, locked: false,
                locks: { pixels: false, transparency: false, position: false } };
    } else {
      _existingById.delete(s.id);
    }
    layer.name = s.name;
    layer.visible = s.visible;
    layer.opacity = s.opacity;
    layer.locked = s.locked;
    layer.locks = _normalizeLayerLocks(s.locks);
    layer.clipped = !!s.clipped;
    layer.blendMode = s.blendMode || 'source-over';
    layer.kind = s.kind || 'raster';
    layer.text = layer.kind === 'text' ? _normalizeTextData(s.text) : null;
    layer.shape = layer.kind === 'shape' ? _normalizeShapeData(s.shape) : null;
    layer.adjustment = layer.kind === 'adjustment' ? _normalizeAdjustmentData(s.adjustment) : null;
    layer.placed = null;
    layer.adjustments = s.adjustments
      ? JSON.parse(JSON.stringify(s.adjustments))
      : layer.adjustments;
    let base = _existed ? bases.get(`layer:${s.id}`) || null : 'blank';
    if (s.canvasW && s.canvasH && (!_existed || !s.imageData
      || layer.canvas.width !== s.canvasW || layer.canvas.height !== s.canvasH)) {
      layer.canvas.width = s.canvasW;
      layer.canvas.height = s.canvasH;
      base = 'blank';
    }
    try { if (s.imageData) put(`layer:${s.id}`, layer.ctx, s.imageData, base); } catch (_) {}
    state.layerOffsets.set(layer.id, { ...s.offset });
    if (layer.kind === 'placed' && s.placed?.sourceImageData) {
      const sourceCanvas = document.createElement('canvas');
      sourceCanvas.width = s.placed.sourceW;
      sourceCanvas.height = s.placed.sourceH;
      put(`layer:${s.id}:placed`, sourceCanvas.getContext('2d'), s.placed.sourceImageData, 'blank');
      layer.placed = _createPlacedData(sourceCanvas, s.placed.matrix, s.placed.sourceName);
      const rendered = _renderPlacedLayer(layer);
      if (rendered) state.layerOffsets.set(layer.id, rendered.offset);
    } else if (layer.kind === 'placed') {
      layer.kind = 'raster';
    }
    layer.adjLayers = s.adjLayers ? JSON.parse(JSON.stringify(s.adjLayers)) : [];
    if (s.isBase !== undefined) layer.isBase = s.isBase;
    layer.masks = (s.masks || []).map(ms => {
      const mc = document.createElement('canvas');
      mc.width = ms.canvasW || state.imgWidth;
      mc.height = ms.canvasH || state.imgHeight;
      const mctx = mc.getContext('2d');
      try { if (ms.imageData) put(`layer:${s.id}:mask:${ms.id}`, mctx, ms.imageData, 'blank'); } catch {}
      return {
        id: ms.id, name: ms.name, canvas: mc, ctx: mctx,
        visible: ms.visible !== false,
        mode: ms.mode || 'selection',
        space: ms.space || (ms.mode === 'layer' ? 'layer' : 'document'),
        linked: ms.mode === 'layer' ? ms.linked !== false : true,
        offset: { x: Number(ms.offset?.x) || 0, y: Number(ms.offset?.y) || 0 },
      };
    });
    layer.activeMaskId = s.activeMaskId || (layer.masks[0]?.id ?? null);
    if (Array.isArray(s.effects)) {
      layer.effects = s.effects.map((effect, fxIndex) => {
        const normalized = _normalizeEffect(effect);
        const saved = effect?.mask;
        if (!saved?.imageData) return normalized;
        const canvas = document.createElement('canvas');
        canvas.width = saved.canvasW || layer.canvas.width;
        canvas.height = saved.canvasH || layer.canvas.height;
        const ctx = canvas.getContext('2d');
        try { put(`layer:${s.id}:fx:${fxIndex}`, ctx, saved.imageData, 'blank'); } catch {}
        normalized.mask = {
          id: saved.id,
          name: saved.name || 'Effect Mask',
          visible: saved.visible !== false,
          canvas,
          ctx,
          canvasW: canvas.width,
          canvasH: canvas.height,
        };
        return normalized;
      });
    }
    layer._adjFinal = null;
    layer._adjFinalKey = null;
    layer._stagedAdj = null;
    layer._editingAdjId = null;
    _rebuilt.push(layer);
  }
  for (const lost of _existingById.values()) state.layerOffsets.delete(lost.id);
  state.layers = _rebuilt;
  state.nextLayerId = Number.isFinite(snap.nextLayerId) ? snap.nextLayerId : state.nextLayerId;
  state.activeLayerId = snap.activeLayerId || state.activeLayerId;
  state.selectedLayerIds = (snap.selectedLayerIds || [state.activeLayerId]).filter(id =>
    state.layers.some(layer => layer.id === id)
  );
  state.selectionAnchorId = snap.selectionAnchorId || state.activeLayerId;
  state.layerGroups = (snap.layerGroups || []).map(group => ({
    ...group,
    effects: Array.isArray(group.effects) ? group.effects.map(effect => _normalizeEffect(effect)) : [],
    masks: (group.masks || []).map(mask => {
      const canvas = document.createElement('canvas');
      canvas.width = mask.canvasW || state.imgWidth;
      canvas.height = mask.canvasH || state.imgHeight;
      const ctx = canvas.getContext('2d');
      try { if (mask.imageData) put(`group:${group.id}:mask:${mask.id}`, ctx, mask.imageData, 'blank'); } catch {}
      return { ...mask, imageData: undefined, mode: 'group', space: 'document', canvas, ctx };
    }),
  }));
  state.activeGroupId = snap.activeGroupId || null;
  _normalizeLayerGroups(state);
  _normalizeLayerClipping(state);
  state.lassoPoints = (snap.lassoPoints || []).map(point => ({ ...point }));
  state.lassoActive = !!snap.lassoActive;
  state.guides = {
    vertical: [...(snap.guides?.vertical || [])],
    horizontal: [...(snap.guides?.horizontal || [])],
  };
  if (!state.layers.find(l => l.id === state.activeLayerId) && state.layers.length) {
    state.activeLayerId = state.layers[state.layers.length - 1].id;
  }
  {
    const m = _getActiveMaskLayer();
    if (m) { state.maskCanvas = m.canvas; state.maskCtx = m.ctx; }
    else { state.maskCanvas = null; state.maskCtx = null; }
  }
  if (snap.wand && snap.wand.imageData) {
    const reuse = state.wandMask?.width === snap.wand.w && state.wandMask?.height === snap.wand.h;
    const mc = reuse ? state.wandMask : document.createElement('canvas');
    if (!reuse) {
      mc.width = snap.wand.w;
      mc.height = snap.wand.h;
    }
    put('wand', mc.getContext('2d'), snap.wand.imageData, reuse ? (bases.get('wand') || null) : 'blank');
    state.wandMask = mc;
    state.wandLayerId = snap.wand.layerId;
    state.wandMaskSpace = snap.wand.space || 'layer';
    state.selectionSource = snap.wand.source || null;
    state.wandLastSeed = snap.wand.seed ? { ...snap.wand.seed } : null;
  } else {
    state.wandMask = null;
    state.wandLayerId = null;
    state.wandMaskSpace = 'layer';
    state.selectionSource = null;
    state.wandLastSeed = null;
  }
  state.savedSelections = (snap.savedSelections || []).map(saved => {
    const canvas = document.createElement('canvas');
    canvas.width = saved.w || state.imgWidth;
    canvas.height = saved.h || state.imgHeight;
    try { if (saved.imageData) put(`sel:${saved.id}`, canvas.getContext('2d'), saved.imageData, 'blank'); } catch {}
    return { id: saved.id, name: saved.name, canvas };
  });
  if (snap.lastSelection?.imageData) {
    const canvas = document.createElement('canvas');
    canvas.width = snap.lastSelection.w || state.imgWidth;
    canvas.height = snap.lastSelection.h || state.imgHeight;
    put('last', canvas.getContext('2d'), snap.lastSelection.imageData, 'blank');
    state.lastSelection = { canvas };
  } else state.lastSelection = null;
  state.nextSavedSelectionId = Number.isFinite(snap.nextSavedSelectionId) ? snap.nextSavedSelectionId : 1;
  state.historyBase = { pixels: _snapshotPixelMap(snap), canvases: restored };
  state.renderSavedSelectionsMenu?.();
  composite();
  state.precisionGuides?.redrawRulers();
  _renderLayerPanel();
  _syncToolClearIndicators();
  if (dimsChanged) _fitZoom();
  const sizeLabel = document.getElementById('ge-canvas-size');
  if (sizeLabel) sizeLabel.textContent = `${state.imgWidth}×${state.imgHeight}`;
}

export function undo() {
  if (state.undoStack.length === 0) return;
  const target = state.undoStack.pop();
  const cur = _snapshotState(target);
  cur._label = target._label || 'Edit';
  cur._ts = Date.now();
  state.redoStack.push(cur);
  _trimHistoryStack(state.redoStack);
  _restoreState(target, cur);
  _schedulePersist();
  _refreshHistoryPanelIfOpen();
}

export function redo() {
  if (state.redoStack.length === 0) return;
  const target = state.redoStack.pop();
  const cur = _snapshotState(target);
  cur._label = target._label || 'Edit';
  cur._ts = Date.now();
  state.undoStack.push(cur);
  _trimHistoryStack(state.undoStack);
  _restoreState(target, cur);
  _schedulePersist();
  _refreshHistoryPanelIfOpen();
}

const _historyPanel = createHistoryPanel({ undo, redo });
const _jumpToHistory             = _historyPanel.jumpToHistory;
export const _toggleHistoryPanel        = _historyPanel.toggleHistoryPanel;
export const _closeHistoryPanel         = _historyPanel.closeHistoryPanel;
const _refreshHistoryPanelIfOpen = _historyPanel.refreshHistoryPanelIfOpen;
