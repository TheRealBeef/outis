/** Pointer tool controllers: draw dispatch, stroke, move, crop, transform, selection and paint tools. */
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { computeTransformSnap as _computeTransformSnapImpl, cursorForHandle as _cursorForHandle } from './snap.js';
import { state } from './state.js';
import { cropDocument as _cropDocument } from './document-geometry.js';
import { rasterizeTextLayer as _rasterizeTextLayer } from './text-layer.js';
import { rasterizeShapeLayer as _rasterizeShapeLayer } from './shape-layer.js';
import { rasterizePlacedLayer as _rasterizePlacedLayer } from './placed-layer.js';
import { createMoveTool } from './tools/move.js';
import { createLayerGeometryController } from './layer-geometry.js';
import {
  groupAncestors as _groupAncestors,
  isLayerEffectivelyLocked as _isLayerEffectivelyLocked,
  isLayerPositionLocked as _isLayerPositionLocked,
  isLayerPixelLocked as _isLayerPixelLocked,
} from './layer-groups.js';
import { createCropTool } from './tools/crop.js';
import { createLassoTool } from './tools/lasso.js';
import { createPenSelectionTool } from './tools/pen-selection.js';
import { createMarqueeTool } from './tools/marquee.js';
import { createWandTool } from './tools/wand.js';
import { createCloneTool } from './tools/clone.js';
import { createEyedropperTool } from './tools/eyedropper.js';
import { createGradientTool } from './tools/gradient.js';
import { createTransformDragTool } from './tools/transform-drag.js';
import { createStrokeTool } from './tools/stroke.js';
import {
  syncOverlay as _syncTransformOverlayImpl,
  drawHandles as _drawTransformHandlesImpl,
  getHandleAt as _getTransformHandleImpl,
  containsFramePoint as _containsTransformFramePoint,
} from './tools/transform-handles.js';
import { createStrokePipeline } from './stroke-pipeline.js';
import { createTransformSession } from './tools/transform-session.js';
import { CLOSE_ICON } from '../../ui/widgets/closeIcon.js';
import { _documentCurrent, composite, compositeRegion } from './compositor.js';
import { _schedulePersist } from './drafts.js';
import { _saveState, undo } from './history-snapshots.js';
import {
  _activeParentLayer,
  _ensureActiveMaskLayer,
  _getActiveMaskLayer,
  _getStrokeTargetMask,
  _hideCanvasLoading,
  _pickLayerAtEvent,
  _renderLayerPanel,
  _showCanvasLoading,
  activeLayer,
  createLayer,
} from './layer-model.js';
import { _syncToolClearIndicators } from './pixel-ops.js';
import {
  _commitSelectionMask,
  _deselectSelection,
  _drawLassoOverlay,
  _runMagicWand,
  _runSamSelection,
  _selectionMaskAsDocument,
  _wandHits,
} from './selection-ops.js';
import {
  _beginShape,
  _cancelShapeDraft,
  _continueShape,
  _endShape,
  _placeText,
  _shapeDraft,
} from './text-shape-controls.js';
import { _fitZoom } from './viewport.js';

const _TRANSFORM_OVERLAY_MARGIN = 60;
export function _drawTransformHandles() { _drawTransformHandlesImpl(_TRANSFORM_OVERLAY_MARGIN); }
function _getTransformHandle(x, y, options) { return _getTransformHandleImpl(x, y, options); }
function _syncTransformOverlay() { _syncTransformOverlayImpl(_TRANSFORM_OVERLAY_MARGIN); }
function _computeTransformSnap(frame, center) {
  const selectedIds = new Set(state.selectedLayerIds || []);
  return _computeTransformSnapImpl(frame, center, {
    zoom: state.zoom,
    canvasW: state.imgWidth,
    canvasH: state.imgHeight,
    otherLayers: state.layers.filter(layer => !selectedIds.has(layer.id)).map(layer => ({
      visible: layer.visible,
      id: layer.id,
      canvas: layer.canvas,
      offset: state.layerOffsets.get(layer.id) || { x: 0, y: 0 },
    })),
    verticalGuides: state.guides?.vertical || [],
    horizontalGuides: state.guides?.horizontal || [],
    snapToGrid: !!state.snapToGrid,
    gridSize: state.gridSize || 16,
  });
}



export let _rasterizePromptPending = false;
const _pixelPaintTools = new Set(['brush', 'eraser', 'clone', 'heal', 'smudge', 'dodge', 'burn', 'gradient']);

export async function _offerRasterizeForTool(tool = state.tool) {
  const layer = activeLayer() || _activeParentLayer();
  if (!_pixelPaintTools.has(tool) || _getActiveMaskLayer() || state.quickMaskActive ||
      !['text', 'shape', 'placed'].includes(layer?.kind)) return false;
  return _confirmRasterizeLayer(layer);
}

export async function _confirmRasterizeLayer(layer) {
  if (_rasterizePromptPending || _isLayerPixelLocked(state, layer)) return false;
  _rasterizePromptPending = true;
  try {
    const accepted = await uiModule.styledConfirm(
      `Rasterize "${layer.name || layer.kind}" to edit its pixels? You can undo this change.`,
      { title: 'Rasterize layer', confirmText: 'Rasterize', cancelText: 'Cancel' },
    );
    if (!accepted || !state.editorOpen || !state.layers.includes(layer) ||
        (activeLayer() || _activeParentLayer()) !== layer || _getActiveMaskLayer() ||
        _isLayerPixelLocked(state, layer)) return false;
    _saveState(`Rasterize "${layer.name}"`);
    _rasterizeTextLayer(layer);
    _rasterizeShapeLayer(layer);
    _rasterizePlacedLayer(layer);
    composite();
    _renderLayerPanel();
    _schedulePersist();
  } finally {
    _rasterizePromptPending = false;
  }
  return true;
}

export function _beginDraw(e) {
  if (state.tool === 'move') {
    const picked = _pickLayerAtEvent(e);
    const inSelection = picked && (state.selectedLayerIds || []).includes(picked.id);
    if (picked && picked.id !== state.activeLayerId && !inSelection) {
      state.activeLayerId = picked.id;
      state.selectedLayerIds = [picked.id];
      state.activeGroupId = null;
      _renderLayerPanel();
      _syncToolClearIndicators();
    } else if (inSelection && picked.id !== state.activeLayerId && !_isLayerPositionLocked(state, picked)) {
      state.activeLayerId = picked.id;
      _renderLayerPanel();
      _syncToolClearIndicators();
    }
  }
  const layer = activeLayer() || _activeParentLayer();
  if (_pixelPaintTools.has(state.tool) && !_getActiveMaskLayer() && !state.quickMaskActive &&
      ['text', 'shape', 'placed'].includes(layer?.kind)) {
    void _offerRasterizeForTool();
    return;
  }
  if (_transformDragTool.tryBegin(e)) return;
  if (state.tool === 'wand') return _wandTool.click(e);
  if (state.tool === 'sam') return _runSamSelection(e);
  if (state.tool === 'text') return _placeText(e);
  if (state.tool === 'shape') return _beginShape(e);
  if (state.tool === 'eyedropper') return _eyedropperTool.pick(e);
  if (state.tool === 'gradient') return _gradientTool.begin(e);
  if (state.tool === 'marquee') return _marqueeTool.begin(e);
  if (state.tool === 'pen') return _penTool.begin(e);
  const activeMask = _getActiveMaskLayer();
  const activeGroup = (state.layerGroups || []).find(group => group.id === state.activeGroupId);
  const groupMaskLocked = activeMask?.mode === 'group' && activeGroup
    ? activeGroup.locked || _groupAncestors(state, activeGroup).some(group => group.locked)
    : null;
  if (state.tool !== 'inpaint' && (!layer || (groupMaskLocked ?? _isLayerEffectivelyLocked(state, layer)))) return;
  if (layer && state.activeLayerId !== layer.id) state.activeLayerId = layer.id;
  if (state.tool === 'move') return _beginMove(e);
  if (state.tool === 'crop') return _beginCrop(e);
  if (state.tool === 'lasso') return _beginLasso(e);
  if (state.tool === 'clone' || state.tool === 'heal') return _cloneTool.begin(e);
  _strokeTool.tryBegin(e);
}

export function _continueDraw(e) {
  if (state.tool === 'pen') return _penTool.drag(e);
  const overCanvas = state.mainCanvas && e.target === state.mainCanvas;
  if (state.tool === 'eyedropper' && overCanvas) _eyedropperTool.preview(e);
  if (['eraser', 'inpaint', 'lasso', 'brush', 'clone', 'heal', 'smudge', 'dodge', 'burn'].includes(state.tool) && state.mainCanvas) {
    if (overCanvas) _updateBrushCursor(e);
    else if (state.cursorEl) state.cursorEl.style.display = 'none';
  }
  if (_transformDragTool.tryContinue(e)) return;
  if (_shapeDraft) return _continueShape(e);
  if (state.gradientActive) return _gradientTool.drag(e);
  if (state.marqueeActive || state.selectionMoving) return _marqueeTool.drag(e);
  if (state.lassoActive) return _continueLasso(e);
  if (!state.drawing) {
    if (state.moving) return _continueMove(e);
    if (state.cropping || state.cropMoving) return _continueCrop(e);
    return;
  }
  _strokeTool.tryContinue(e);
}

export function _endDraw(e) {
  if (state.tool === 'pen') return _penTool.end();
  if (_transformDragTool.tryEnd(e)) return;
  if (_shapeDraft) return _endShape(e);
  if (state.gradientActive) return _gradientTool.end(e);
  if (state.marqueeActive || state.selectionMoving) return _marqueeTool.end(e);
  if (state.lassoActive) return _endLasso();
  if (state.moving) return _endMove();
  if (state.cropping || state.cropMoving) return _endCrop(e);
  _strokeTool.tryEnd(e);
}

const _strokePipeline = createStrokePipeline({
  activeLayer: () => activeLayer() || _activeParentLayer(),
  getActiveMaskLayer: () => _getStrokeTargetMask(),
  composite,
  compositeRegion,
  documentCurrent: _documentCurrent,
});
const _beginStroke = _strokePipeline.beginStroke;
const _strokeTo = _strokePipeline.strokeTo;
const _endStroke = _strokePipeline.endStroke;


export function _updateBrushCursor(e) {
  if (!state.mainCanvas) return;
  const rect = state.mainCanvas.getBoundingClientRect();
  const clientX = e.touches ? e.touches[0].clientX : e.clientX;
  const clientY = e.touches ? e.touches[0].clientY : e.clientY;

  if (!Number.isFinite(clientX) || !Number.isFinite(clientY)) return;

  if (!state.cursorEl) {
    state.cursorEl = document.createElement('div');
    state.cursorEl.className = 'ge-brush-cursor';
    document.body.appendChild(state.cursorEl);
  }

  let basePx;
  if (state.tool === 'lasso') {
    const f = parseInt(document.getElementById('ge-lasso-feather')?.value || '0');
    basePx = Math.max(10, f * 2);
  } else {
    basePx = state.brushSize;
  }
  const diameterX = basePx * (rect.width / Math.max(1, state.mainCanvas.width));
  const diameterY = basePx * (rect.height / Math.max(1, state.mainCanvas.height));
  state.cursorEl.style.width = diameterX + 'px';
  state.cursorEl.style.height = diameterY + 'px';
  state.cursorEl.style.left = (clientX - diameterX / 2) + 'px';
  state.cursorEl.style.top = (clientY - diameterY / 2) + 'px';
  state.cursorEl.style.display = 'block';
  state.cursorEl.dataset.clientX = String(clientX);
  state.cursorEl.dataset.clientY = String(clientY);
  if (state.tool === 'inpaint') {
    const flip = e && e.ctrlKey && e.altKey;
    const eraseEffective = flip ? !state.inpaintEraseMode : state.inpaintEraseMode;
    if (eraseEffective) {
      state.cursorEl.style.borderColor = 'rgba(255,255,255,0.9)';
      state.cursorEl.style.background = 'rgba(255,255,255,0.10)';
      state.cursorEl.style.borderStyle = 'dashed';
    } else {
      state.cursorEl.style.borderColor = 'rgba(255,80,80,0.8)';
      state.cursorEl.style.background = 'rgba(255,50,50,0.25)';
      state.cursorEl.style.borderStyle = 'solid';
    }
  } else if (state.tool === 'lasso') {
    state.cursorEl.style.borderColor = 'rgba(255,255,255,0.85)';
    state.cursorEl.style.background = 'rgba(0,0,0,0.15)';
    state.cursorEl.style.borderStyle = 'solid';
  } else {
    state.cursorEl.style.borderColor = state.tool === 'eraser' ? 'rgba(255,255,255,0.6)' : state.color;
    state.cursorEl.style.background = 'transparent';
    state.cursorEl.style.borderStyle = 'solid';
  }
}


export const _layerGeometry = createLayerGeometryController({ activeLayer, saveState: _saveState, composite });
const _moveTool = createMoveTool({
  activeLayer,
  saveState: _saveState,
  composite,
  onPositionChange: (layer, before, next) => {
    _layerGeometry.trackExternalMove(layer, before, next);
    if (state.transformActive) _drawTransformHandles();
  },
});
const _beginMove    = _moveTool.begin;
const _continueMove = _moveTool.drag;
const _endMove      = _moveTool.end;


export const _cropTool = createCropTool({
  composite,
  showCropApply: () => _showCropApply(),
  snapFrame: (frame, center) => _computeTransformSnap(frame, center),
});
const _beginCrop    = _cropTool.begin;
const _continueCrop = _cropTool.drag;
const _endCrop      = _cropTool.end;
export function _cancelCrop(reason = 'cancel') {
  if (!state.cropRect && !state.cropping && !state.cropMoving) return false;
  _cropTool.cancel(reason);
  const panel = state.container?.querySelector('.ge-crop-apply');
  if (panel) panel.remove();
  _syncCropSection();
  return true;
}

export function _syncCropSection() {
  const sec = state.container?.querySelector('#ge-crop-section');
  if (!sec) return;
  const has = !!state.cropRect && !state.cropping;
  sec.querySelector('#ge-crop-apply').disabled = !has;
  sec.querySelector('#ge-crop-cancel').disabled = !state.cropRect;
  const key = state.cropRatio ? (state.cropRatioKey || 'free') : 'free';
  sec.querySelectorAll('[data-crop-ratio]').forEach((b) => {
    const on = b.dataset.cropRatio === key;
    b.classList.toggle('active', on);
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
}

function _cropRatioValue(key) {
  if (key === 'free') return null;
  if (key === 'original') return state.mainCanvas ? state.mainCanvas.width / state.mainCanvas.height : null;
  return Number(key) || null;
}

export function _pickCropRatio(key) {
  const ratio = _cropRatioValue(key);
  state.cropRatio = ratio;
  state.cropRatioKey = key;
  const cw = state.mainCanvas?.width, ch = state.mainCanvas?.height;
  if (ratio && cw && ch) {
    const base = state.cropRect || { x: 0, y: 0, w: cw, h: ch };
    let w = base.w, h = w / ratio;
    if (h > base.h) { h = base.h; w = h * ratio; }
    const cx = base.x + base.w / 2, cy = base.y + base.h / 2;
    const x = Math.max(0, Math.min(cw - w, cx - w / 2));
    const y = Math.max(0, Math.min(ch - h, cy - h / 2));
    state.cropRect = { x: Math.round(x), y: Math.round(y), w: Math.round(w), h: Math.round(h) };
    composite();
    _showCropApply();
  }
  _syncCropSection();
}

export function _clearCrop() {
  _cropTool.cancel('cancel');
  state.cropRect = null;
  state.container?.querySelector('.ge-crop-apply')?.remove();
  composite();
  _syncCropSection();
}

function _showCropApply() {
  _syncCropSection();
  let pop = state.container.querySelector('.ge-crop-apply');
  if (pop) pop.remove();
  pop = document.createElement('div');
  pop.className = 'ge-crop-apply';
  pop.innerHTML = `
    <input type="number" class="ge-crop-w" min="1" max="20000" value="${Math.round(state.cropRect.w)}" title="Width">
    <span class="ge-crop-x">${CLOSE_ICON}</span>
    <input type="number" class="ge-crop-h" min="1" max="20000" value="${Math.round(state.cropRect.h)}" title="Height">
    <button class="ge-crop-apply-btn">Apply</button>
  `;
  const area = state.container.querySelector('.ge-canvas-area');
  if (!area || !state.cropRect || !state.mainCanvas) return;
  area.appendChild(pop);

  pop.querySelector('.ge-crop-apply-btn').addEventListener('click', () => _applyCrop());
  const wInput = pop.querySelector('.ge-crop-w');
  const hInput = pop.querySelector('.ge-crop-h');
  const onSize = () => {
    if (!state.cropRect) return;
    const w = Math.max(1, parseInt(wInput.value, 10) || state.cropRect.w);
    const h = Math.max(1, parseInt(hInput.value, 10) || state.cropRect.h);
    state.cropRect = { ...state.cropRect, w, h };
    composite();
  };
  wInput.addEventListener('input', onSize);
  hInput.addEventListener('input', onSize);
  [wInput, hInput].forEach(inp => {
    inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') _applyCrop(); });
  });

  const canvasRect = state.mainCanvas.getBoundingClientRect();
  const areaRect = area.getBoundingClientRect();
  const scaleX = canvasRect.width / state.mainCanvas.width;
  const scaleY = canvasRect.height / state.mainCanvas.height;
  const localX = (canvasRect.left - areaRect.left) + (state.cropRect.x + state.cropRect.w) * scaleX;
  const localY = (canvasRect.top - areaRect.top) + (state.cropRect.y + state.cropRect.h) * scaleY;
  pop.style.position = 'absolute';
  pop.style.left = (localX + 6) + 'px';
  pop.style.top = (localY + 6) + 'px';
  requestAnimationFrame(() => {
    const bRect = pop.getBoundingClientRect();
    const canvasLeft = canvasRect.left - areaRect.left;
    const canvasTop = canvasRect.top - areaRect.top;
    const canvasRight = canvasLeft + canvasRect.width;
    const canvasBottom = canvasTop + canvasRect.height;
    let nx = parseFloat(pop.style.left) || 0;
    let ny = parseFloat(pop.style.top) || 0;
    if (nx + bRect.width > canvasRight - 4) nx = canvasRight - bRect.width - 4;
    if (ny + bRect.height > canvasBottom - 4) ny = canvasBottom - bRect.height - 4;
    nx = Math.max(canvasLeft + 4, nx);
    ny = Math.max(canvasTop + 4, ny);
    const cmd = state.container.querySelector('#ge-ai-command')?.getBoundingClientRect();
    if (cmd && cmd.width) {
      const top = areaRect.top + ny, left = areaRect.left + nx;
      if (left < cmd.right && left + bRect.width > cmd.left && top < cmd.bottom && top + bRect.height > cmd.top) {
        ny = Math.max(4, cmd.top - areaRect.top - bRect.height - 6);
      }
    }
    pop.style.left = nx + 'px';
    pop.style.top = ny + 'px';
  });
}

export function _applyCrop() {
  if (!state.cropRect) return;
  _saveState('Crop');
  _cropDocument(state, state.cropRect);
  const btn = state.container.querySelector('.ge-crop-apply');
  if (btn) btn.remove();
  state.cropRect = null;
  composite();
  _renderLayerPanel();
  _schedulePersist();
  _fitZoom();
  _syncCropSection();
}


const _transformSession = createTransformSession({
  activeLayer,
  saveState: _saveState,
  composite,
  fitZoom: () => _fitZoom(),
  drawTransformHandles: () => _drawTransformHandles(),
  showCanvasLoading: (label) => _showCanvasLoading(label),
  hideCanvasLoading: () => _hideCanvasLoading(),
  undo,
  uiModule,
  syncGeometryControls: () => _layerGeometry.sync(),
  getDocumentSelection: () => _selectionMaskAsDocument({ materializeLasso: true }),
  syncSelectionUi: () => _syncToolClearIndicators(),
  schedulePersist: () => _schedulePersist(),
});
export const _startTransform      = _transformSession.startTransform;
export const _startSelectionTransform = _transformSession.startSelectionTransform;
const _openTransformPopup  = _transformSession.openTransformPopup;
const _closeTransformPopup = _transformSession.closeTransformPopup;
const _reapplyTransform    = _transformSession.reapplyTransform;
export const _nudgeTransform      = _transformSession.nudgeTransform;
export const _confirmTransform    = _transformSession.confirmTransform;
export const _cancelTransform     = _transformSession.cancelTransform;
window.__galleryEditorHandleEscape = () => {
  const sizePrompt = document.getElementById('ge-canvas-size-overlay');
  if (sizePrompt && getComputedStyle(sizePrompt).display !== 'none') {
    sizePrompt._cancelCanvasSize?.();
    return true;
  }
  if (state.transformActive) {
    _cancelTransform();
    return true;
  }
  if (state.cropRect || state.cropping || state.cropMoving) {
    _cancelCrop('escape');
    return true;
  }
  if (state.marqueeActive || state.selectionMoving) {
    _marqueeTool.cancel('escape');
    return true;
  }
  if (state.lassoActive || state.lassoPoints.length) {
    _cancelLasso();
    return true;
  }
  if (state.gradientActive) {
    _gradientTool.cancel();
    return true;
  }
  if (_shapeDraft) {
    _cancelShapeDraft();
    return true;
  }
  return false;
};


export const _lassoTool = createLassoTool({
  activeLayer,
  saveState: _saveState,
  commitSelectionMask: (mask, layer, mode, source, offset) => _commitSelectionMask(mask, layer, mode, source, offset),
  composite,
  drawLassoOverlay: () => _drawLassoOverlay(),
  syncToolClearIndicators: () => _syncToolClearIndicators(),
});
const _beginLasso    = _lassoTool.begin;
const _continueLasso = _lassoTool.drag;
const _endLasso      = _lassoTool.end;
export const _cancelLasso   = _lassoTool.cancel;
export const _penTool = createPenSelectionTool({
  activeLayer, saveState: _saveState, composite,
  commitSelectionMask: _commitSelectionMask,
  syncSelectionUi: _syncToolClearIndicators,
});

export function _drawMarqueeOverlay() {
  const rect = state.marqueeRect;
  if (!rect || !state.mainCtx) return;
  const ctx = state.mainCtx;
  ctx.save();
  ctx.beginPath();
  if (state.marqueeShape === 'ellipse') {
    ctx.ellipse(rect.x + rect.w / 2, rect.y + rect.h / 2, rect.w / 2, rect.h / 2, 0, 0, Math.PI * 2);
  } else {
    ctx.rect(rect.x, rect.y, rect.w, rect.h);
  }
  ctx.fillStyle = 'rgba(255, 80, 80, 0.12)';
  ctx.fill();
  ctx.strokeStyle = '#fff';
  ctx.lineWidth = 1 / state.zoom;
  ctx.setLineDash([4 / state.zoom, 4 / state.zoom]);
  ctx.stroke();
  ctx.restore();
}

export const _marqueeTool = createMarqueeTool({
  activeLayer,
  saveState: _saveState,
  composite,
  drawOverlay: _drawMarqueeOverlay,
  syncSelectionUi: () => _syncToolClearIndicators(),
  ensureDocumentSelection: () => _selectionMaskAsDocument({ materializeLasso: true }),
  snapFrame: (frame, center) => _computeTransformSnap(frame, center),
});

const _wandTool = createWandTool({
  activeLayer,
  saveState: _saveState,
  composite,
  wandHits: (x, y) => _wandHits(x, y),
  runMagicWand: (x, y, mode) => _runMagicWand(x, y, mode),
  deselectSelection: () => _deselectSelection(),
});

export function _syncCloneSourceUi() {
  const label = document.getElementById('ge-clone-source-label');
  const clear = document.getElementById('ge-clone-source-clear');
  const hasSource = state.cloneSourceX !== null && state.cloneSourceY !== null;
  if (label) label.textContent = hasSource
    ? (state.cloneSampleMode === 'composite' ? 'All visible layers sampled' : 'Active layer sampled')
    : 'No source selected';
  if (clear) clear.hidden = !hasSource;
}

const _cloneTool = createCloneTool({
  activeLayer,
  saveState: _saveState,
  beginStroke: (sample, tool) => _beginStroke(sample, tool),
  showToast: (msg) => { if (uiModule) uiModule.showToast(msg); },
  onSourceChanged: _syncCloneSourceUi,
  getSampleCanvas: ({ layer, mode }) => mode === 'composite'
    ? state.documentCompositeCanvas
    : layer?.canvas,
});

export const _eyedropperTool = createEyedropperTool({
  activeLayer,
  composite,
  syncColor: (color) => {
    state.container?.querySelectorAll('.ge-color-picker').forEach(input => {
      input.value = color;
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
  },
  syncPreview: (color, sample) => {
    const value = state.container?.querySelector('#ge-eyedropper-live-value');
    const rgbValue = state.container?.querySelector('#ge-eyedropper-live-rgb');
    const hslValue = state.container?.querySelector('#ge-eyedropper-live-hsl');
    const swatch = state.container?.querySelector('#ge-eyedropper-live-swatch');
    const loupe = state.container?.querySelector('#ge-eyedropper-loupe');
    if (value) value.textContent = color || 'No visible pixel';
    const rgb = sample?.rgb;
    if (rgbValue) rgbValue.textContent = rgb ? `RGB ${rgb.join(' ')}` : 'RGB --';
    if (hslValue) {
      if (!rgb) hslValue.textContent = 'HSL --';
      else {
        const [r, g, b] = rgb.map(channel => channel / 255);
        const max = Math.max(r, g, b);
        const min = Math.min(r, g, b);
        const delta = max - min;
        const lightness = (max + min) / 2;
        let hue = 0;
        let saturation = 0;
        if (delta) {
          saturation = delta / (1 - Math.abs(2 * lightness - 1));
          if (max === r) hue = ((g - b) / delta) % 6;
          else if (max === g) hue = (b - r) / delta + 2;
          else hue = (r - g) / delta + 4;
          hue = Math.round(hue * 60);
          if (hue < 0) hue += 360;
        }
        hslValue.textContent = `HSL ${hue} ${Math.round(saturation * 100)}% ${Math.round(lightness * 100)}%`;
      }
    }
    if (swatch) {
      swatch.style.background = color || 'transparent';
      swatch.classList.toggle('empty', !color);
    }
    if (loupe) {
      const ctx = loupe.getContext('2d');
      ctx.clearRect(0, 0, loupe.width, loupe.height);
      if (sample?.canvas && Number.isFinite(sample.x) && Number.isFinite(sample.y)) {
        const radius = 5;
        const size = radius * 2 + 1;
        ctx.imageSmoothingEnabled = false;
        ctx.drawImage(sample.canvas, Math.floor(sample.x) - radius, Math.floor(sample.y) - radius, size, size, 0, 0, loupe.width, loupe.height);
        ctx.strokeStyle = 'rgba(224, 108, 117, 0.92)';
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(loupe.width / 2, 0);
        ctx.lineTo(loupe.width / 2, loupe.height);
        ctx.moveTo(0, loupe.height / 2);
        ctx.lineTo(loupe.width, loupe.height / 2);
        ctx.stroke();
      }
    }
  },
  showToast: (msg) => uiModule?.showToast(msg),
});

export const _gradientTool = createGradientTool({
  activeLayer,
  saveState: _saveState,
  composite,
  schedulePersist: _schedulePersist,
  renderLayerPanel: () => _renderLayerPanel(),
  getSettings: () => ({
    start: document.getElementById('ge-gradient-start')?.value || state.gradientStart,
    mid: document.getElementById('ge-gradient-mid')?.value || state.gradientMid,
    midPosition: document.getElementById('ge-gradient-mid-position')?.value ?? state.gradientMidPosition,
    midEnabled: document.getElementById('ge-gradient-mid-enabled')?.checked ?? state.gradientMidEnabled,
    extraStops: [...(document.querySelectorAll('#ge-gradient-extra-stops [data-gradient-extra-stop]') || [])].map(row => ({
      color: row.querySelector('[data-gradient-stop-color]')?.value,
      position: row.querySelector('[data-gradient-stop-position]')?.value,
    })),
    end: document.getElementById('ge-gradient-end')?.value || state.gradientEnd,
    endAlpha: document.getElementById('ge-gradient-end-alpha')?.value ?? state.gradientEndAlpha,
    opacity: document.getElementById('ge-gradient-opacity')?.value ?? state.gradientOpacity,
    type: document.getElementById('ge-gradient-type')?.value || state.gradientType,
  }),
});

export const _transformDragTool = createTransformDragTool({
  composite,
  drawTransformHandles: () => _drawTransformHandles(),
  reapplyTransform: () => _reapplyTransform(),
  getTransformHandle: (x, y, options) => _getTransformHandle(x, y, options),
  cursorForHandle: _cursorForHandle,
  pointInTransformFrame: (x, y) => _containsTransformFramePoint(x, y),
  snapTransformFrame: (frame, center) => _computeTransformSnap(frame, center),
});

export const _strokeTool = createStrokeTool({
  saveState: _saveState,
  undo,
  beginStroke: (sample, tool) => _beginStroke(sample, tool),
  strokeTo: (sample) => _strokeTo(sample),
  endStroke: (sample) => _endStroke(sample),
  composite,
  getActiveMaskLayer: () => _getStrokeTargetMask(),
  activeParentLayer: () => _activeParentLayer(),
  ensureActiveMaskLayer: () => _ensureActiveMaskLayer(),
  createLayer,
  renderLayerPanel: () => _renderLayerPanel(),
  syncToolClearIndicators: () => _syncToolClearIndicators(),
  showToast: (message) => uiModule?.showToast(message),
});
