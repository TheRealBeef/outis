/** Layer creation, masks, adjustment layers, canvas loading and transforms, layer panel glue, flatten. */
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import dragSortModule from '../../ui/widgets/dragSort.js';
import { canvasCoords as _canvasCoords } from './canvas-coords.js';
import { renderLayerPixelAdjustments as _renderLayerPixelAdjustmentsImpl } from './fx/pixel-pass.js';
import { adjustmentsKey as _adjustmentsKey, defaultAdjParams as _defaultAdjParams, adjLayerLabel as _adjLayerLabel } from './layer-helpers.js';
import { layerUnionAlpha as _layerUnionAlphaImpl, seamMask as _seamMaskImpl, layerBodyMask as _layerBodyMaskImpl } from './harmonize-masks.js';
import { buildMergedMaskCanvas as _buildMergedMaskCanvasImpl } from './composite-helpers.js';
import { drawAdjustmentLayer as _drawAdjustmentLayer } from './adjustment-layer.js';
import { state } from './state.js';
import { rasterizePlacedLayer as _rasterizePlacedLayer, replacePlacedSource as _replacePlacedSource } from './placed-layer.js';
import { drawGroupedLayers as _drawGroupedLayers, groupAncestors as _groupAncestors } from './layer-groups.js';
import { openLayerStyleMenu } from './layer-style-menu.js';
import { createLayerPanelRenderer } from './layer-panel.js';
import { createCanvasTransforms } from './canvas-transforms.js';
import { createAdjPopupSystem } from './fx/adj-popup.js';
import { _drawDocumentLayers, _renderLayerOutput, composite } from './compositor.js';
import { _schedulePersist } from './drafts.js';
import {
  _addEffectMask,
  _addRetainedEffect,
  _editRetainedEffect,
  _rasterizeEffects,
} from './filter-commands.js';
import { _saveState } from './history-snapshots.js';
import { _lassoToMask } from './pixel-ops.js';
import {
  _loadLayerAlphaAsSelection,
  _loadMaskAsSelection,
  _selectionMaskAsDocument,
  _wandToMask,
} from './selection-ops.js';
import { _syncShapeControls, _syncTextControls } from './text-shape-controls.js';
import { _layerGeometry } from './tool-controllers.js';
import { _fitZoom } from './viewport.js';


export function createLayer(name, width, height) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const layer = {
    id: 'layer-' + (state.nextLayerId++),
    name,
    canvas,
    ctx: canvas.getContext('2d'),
    visible: true,
    opacity: 1,
    locked: false,
    locks: { pixels: false, transparency: false, position: false },
    clipped: false,
    blendMode: 'source-over',
    kind: 'raster',
    text: null,
    shape: null,
    adjustment: null,
    effects: [],
    placed: null,
    masks: [],
    activeMaskId: null,
    adjustments: {
      brightness: 1,
      contrast: 1,
      saturation: 1,
      hue: 0,
      levels: { inBlack: 0, inWhite: 255, gamma: 1.0, outBlack: 0, outWhite: 255 },
      colorBalance: {
        shadows:    { r: 0, g: 0, b: 0 },
        midtones:   { r: 0, g: 0, b: 0 },
        highlights: { r: 0, g: 0, b: 0 },
      },
    },
  };
  state.layerOffsets.set(layer.id, { x: 0, y: 0 });
  return layer;
}

export function _activeParentLayer() {
  return state.layers.find(l => l.id === state.activeLayerId) || state.layers[state.layers.length - 1] || null;
}

export function _getActiveMaskLayer() {
  const activeGroup = (state.layerGroups || []).find(group => group.id === state.activeGroupId);
  if (activeGroup?.activeMaskId) {
    const groupMask = (activeGroup.masks || []).find(mask => mask.id === activeGroup.activeMaskId);
    if (groupMask) return groupMask;
  }
  const parent = _activeParentLayer();
  if (!parent || !parent.masks || !parent.masks.length) return null;
  if (!parent.activeMaskId) return null;
  return parent.masks.find(m => m.id === parent.activeMaskId) || null;
}

export function _getStrokeTargetMask() {
  const mask = _getActiveMaskLayer();
  return state.tool === 'inpaint' && mask?.mode !== 'selection' ? null : mask;
}

export function _ensureActiveMaskLayer() {
  const parent = _activeParentLayer();
  if (!parent) return null;
  if (!parent.masks) parent.masks = [];
  let mask = _getActiveMaskLayer();
  if (mask?.mode === 'layer') mask = null;
  if (!mask) {
    mask = parent.masks.find(m => m.mode !== 'layer') || null;
    if (mask) parent.activeMaskId = mask.id;
  }
  if (mask) return mask;
  const c = document.createElement('canvas');
  c.width = state.imgWidth;
  c.height = state.imgHeight;
  mask = {
    id: 'mask-' + (state.nextLayerId++),
    name: 'Mask ' + (parent.masks.length + 1),
    canvas: c,
    ctx: c.getContext('2d'),
    visible: true,
    mode: 'selection',
  };
  parent.masks.push(mask);
  parent.activeMaskId = mask.id;
  return mask;
}

function _hasAnyMasks() {
  for (const l of state.layers) {
    if (l.masks && l.masks.length) return true;
  }
  return false;
}

export function _buildMergedMaskCanvas() {
  return _buildMergedMaskCanvasImpl(state.layers, state.imgWidth, state.imgHeight);
}

function _renderLayerPixelAdjustments(layer) {
  return _renderLayerPixelAdjustmentsImpl(layer, _adjustmentsKey(layer.adjustments));
}
const _adjPopupSystem = createAdjPopupSystem({
  composite,
  saveState: _saveState,
  renderLayerPanel: () => _renderLayerPanel(),
  getAdjustmentSource: layer => _adjustmentSourceCanvas(layer),
});
const _closeFxPopup                     = _adjPopupSystem.closeFxPopup;
const _ensureAdjustments                = _adjPopupSystem.ensureAdjustments;
const _ensureFxDock                     = _adjPopupSystem.ensureFxDock;
export const _closeFxMenu                      = _adjPopupSystem.closeFxMenu;
const _openFxPopup                      = _adjPopupSystem.openFxPopup;
const _openAdjPopup                     = _adjPopupSystem.openAdjPopup;
const _editAdjLayer                     = _adjPopupSystem.editAdjLayer;
export const _closeAdjPopup                    = _adjPopupSystem.closeAdjPopup;
const _minimiseAdjPopup                 = _adjPopupSystem.minimiseAdjPopup;
const _syncFxPanelToActiveLayerIfPresent = _adjPopupSystem.syncFxPanelToActiveLayerIfPresent;

export function _pickLayerAtEvent(e) {
  const point = _canvasCoords(e, state.mainCanvas);
  if (!point) return null;
  for (let index = state.layers.length - 1; index >= 0; index -= 1) {
    const layer = state.layers[index];
    if (!layer?.visible || layer.kind === 'adjustment' || !layer.canvas) continue;
    const parentGroup = (state.layerGroups || []).find(group => (group.layerIds || []).includes(layer.id));
    if (parentGroup && _groupAncestors(state, parentGroup, { includeSelf: true }).some(group => group.visible === false)) continue;
    const offset = state.layerOffsets.get(layer.id) || { x: 0, y: 0 };
    const x = Math.floor(point.x - offset.x);
    const y = Math.floor(point.y - offset.y);
    if (x < 0 || y < 0 || x >= layer.canvas.width || y >= layer.canvas.height) continue;
    const rendered = _renderLayerOutput(layer);
    if (!rendered || x >= rendered.width || y >= rendered.height) continue;
    const alpha = rendered.getContext('2d', { willReadFrequently: true })
      .getImageData(x, y, 1, 1).data[3];
    if (alpha > 8) return layer;
  }
  return null;
}

export function activeLayer() {
  return state.layers.find(l => l.id === state.activeLayerId) || null;
}

export function _addAdjustmentLayer(type, anchorEl) {
  const undoLength = state.undoStack.length;
  _saveState(`Add ${_adjLayerLabel(type)} adjustment layer`);
  const layer = createLayer(_adjLayerLabel(type), state.imgWidth, state.imgHeight);
  layer.kind = 'adjustment';
  layer.adjustment = { type, params: _defaultAdjParams(type) };
  layer.locks = { pixels: true, transparency: true, position: true };
  layer._newAdjustmentLayer = true;
  layer._newAdjustmentUndoLength = undoLength;
  const activeIndex = state.layers.findIndex(item => item.id === state.activeLayerId);
  const insertIndex = activeIndex >= 0 ? activeIndex + 1 : state.layers.length;
  state.layers.splice(insertIndex, 0, layer);
  const activeGroup = (state.layerGroups || []).find(group => (group.layerIds || []).includes(state.activeLayerId));
  if (activeGroup) activeGroup.layerIds.push(layer.id);
  state.activeLayerId = layer.id;
  state.selectedLayerIds = [layer.id];
  _renderLayerPanel();
  composite();
  const row = document.querySelector(`.ge-layer-item[data-layer-id="${CSS.escape(layer.id)}"]`);
  _openAdjPopup(layer, type, row || anchorEl, layer.adjustment);
}

function _adjustmentSourceCanvas(layer) {
  const canvas = document.createElement('canvas');
  canvas.width = state.imgWidth;
  canvas.height = state.imgHeight;
  const index = state.layers.findIndex(item => item.id === layer?.id);
  if (index <= 0) return canvas;
  const layers = state.layers.slice(0, index);
  const validIds = new Set(layers.map(item => item.id));
  const view = {
    ...state,
    layers,
    layerGroups: (state.layerGroups || []).map(group => ({
      ...group,
      layerIds: (group.layerIds || []).filter(id => validIds.has(id)),
      masks: [...(group.masks || [])],
    })),
    clippingCompositeCanvas: null,
    groupCompositeCanvases: new Map(),
  };
  const renderLayer = item => _renderLayerOutput(item);
  _drawGroupedLayers(
    canvas.getContext('2d'),
    view,
    renderLayer,
    (target, item, base) => _drawAdjustmentLayer(target, view, item, base, renderLayer),
  );
  return canvas;
}

function _fillEnclosedMaskRegions() {
  if (!state.maskCanvas || !state.maskCtx) return;
  const w = state.maskCanvas.width, h = state.maskCanvas.height;
  if (w * h > 4096 * 4096) return;
  const img = state.maskCtx.getImageData(0, 0, w, h);
  const d = img.data;
  const visited = new Uint8Array(w * h);
  const stack = [];
  for (let i = 0, j = 0; i < d.length; i += 4, j++) {
    if (d[i + 3] > 0) visited[j] = 2;
  }
  const seed = (x, y) => {
    const k = y * w + x;
    if (visited[k] === 0) { visited[k] = 1; stack.push(k); }
  };
  for (let x = 0; x < w; x++) { seed(x, 0); seed(x, h - 1); }
  for (let y = 0; y < h; y++) { seed(0, y); seed(w - 1, y); }
  while (stack.length) {
    const k = stack.pop();
    const x = k % w, y = (k - x) / w;
    if (x > 0)     { const n = k - 1; if (visited[n] === 0) { visited[n] = 1; stack.push(n); } }
    if (x < w - 1) { const n = k + 1; if (visited[n] === 0) { visited[n] = 1; stack.push(n); } }
    if (y > 0)     { const n = k - w; if (visited[n] === 0) { visited[n] = 1; stack.push(n); } }
    if (y < h - 1) { const n = k + w; if (visited[n] === 0) { visited[n] = 1; stack.push(n); } }
  }
  let filled = false;
  for (let j = 0, i = 0; j < visited.length; j++, i += 4) {
    if (visited[j] === 0) {
      d[i] = 255; d[i + 1] = 255; d[i + 2] = 255; d[i + 3] = 255;
      filled = true;
    }
  }
  if (filled) state.maskCtx.putImageData(img, 0, 0);
}

export function _showCanvasLoading(message) {
  if (!state.container) return;
  let overlay = state.container.querySelector('.ge-canvas-loading');
  if (!overlay) {
    overlay = document.createElement('div');
    overlay.className = 'ge-canvas-loading ge-frosted';
    overlay.innerHTML = `
      <div class="ge-canvas-loading-spinner"></div>
      <div class="ge-canvas-loading-msg"></div>
    `;
    state.container.appendChild(overlay);
  }
  overlay.querySelector('.ge-canvas-loading-msg').textContent = message || 'Working…';
  overlay.style.display = '';
}
export function _hideCanvasLoading() {
  const overlay = state.container && state.container.querySelector('.ge-canvas-loading');
  if (overlay) overlay.style.display = 'none';
}

const _canvasTransforms = createCanvasTransforms({
  saveState: _saveState,
  composite,
  fitZoom: () => _fitZoom(),
  showCanvasLoading: (label) => _showCanvasLoading(label),
  hideCanvasLoading: () => _hideCanvasLoading(),
  renderLayerPanel: () => _renderLayerPanel(),
});
export function _rotateAllLayers(deg) { return _canvasTransforms.rotateAll(deg); }
export function _flipAllLayers(axis)  { return _canvasTransforms.flipAll(axis); }

function _showLayerThumb(rowEl, layer) {
  if (!layer || !layer.canvas) return;
  if (!state.layerThumbEl) {
    state.layerThumbEl = document.createElement('div');
    state.layerThumbEl.className = 'ge-layer-thumb';
    document.body.appendChild(state.layerThumbEl);
  }
  const SIZE = 120;
  const preview = _renderLayerOutput(layer) || layer.canvas;
  const lw = preview.width, lh = preview.height;
  const scale = Math.min(SIZE / lw, SIZE / lh);
  const tw = Math.max(1, Math.round(lw * scale));
  const th = Math.max(1, Math.round(lh * scale));
  const c = document.createElement('canvas');
  c.width = tw; c.height = th;
  c.setAttribute('role', 'img');
  c.setAttribute('aria-label', `${layer.name || 'Layer'} preview`);
  const ctx = c.getContext('2d');
  const tile = 8;
  for (let y = 0; y < th; y += tile) for (let x = 0; x < tw; x += tile) {
    ctx.fillStyle = ((x / tile + y / tile) & 1) ? '#444' : '#333';
    ctx.fillRect(x, y, tile, tile);
  }
  ctx.drawImage(preview, 0, 0, tw, th);
  state.layerThumbEl.innerHTML = '';
  state.layerThumbEl.appendChild(c);
  const r = rowEl.getBoundingClientRect();
  state.layerThumbEl.style.top = Math.max(8, r.top - 4) + 'px';
  state.layerThumbEl.style.right = (window.innerWidth - r.left + 8) + 'px';
  state.layerThumbEl.style.left = '';
  state.layerThumbEl.style.display = 'block';
}
function _hideLayerThumb() {
  if (state.layerThumbEl) state.layerThumbEl.style.display = 'none';
}


function _replacePlacedLayerFromFile(layer) {
  if (layer?.kind !== 'placed') return;
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = 'image/*';
  input.addEventListener('change', () => {
    const file = input.files?.[0];
    if (!file) return;
    const url = URL.createObjectURL(file);
    const image = new Image();
    image.onload = () => {
      try {
        const source = document.createElement('canvas');
        source.width = image.naturalWidth || image.width;
        source.height = image.naturalHeight || image.height;
        source.getContext('2d').drawImage(image, 0, 0);
        _saveState(`Replace source for "${layer.name}"`);
        const rendered = _replacePlacedSource(layer, source, file.name || 'Placed image');
        if (!rendered) throw new Error('The selected layer is no longer a placed image.');
        state.layerOffsets.set(layer.id, rendered.offset);
        composite();
        _renderLayerPanel();
        _schedulePersist();
        uiModule?.showToast('Placed image replaced');
      } catch (error) {
        uiModule?.showToast(error?.message || 'Could not replace placed image');
      } finally {
        URL.revokeObjectURL(url);
      }
    };
    image.onerror = () => {
      URL.revokeObjectURL(url);
      uiModule?.showToast('Could not read replacement image');
    };
    image.src = url;
  }, { once: true });
  input.click();
}

function _rasterizePlacedLayerCommand(layer) {
  if (layer?.kind !== 'placed') return;
  _saveState(`Rasterize "${layer.name}"`);
  if (!_rasterizePlacedLayer(layer)) return;
  composite();
  _renderLayerPanel();
  _schedulePersist();
  uiModule?.showToast('Placed layer rasterized');
}

export const _layerPanelRenderer = createLayerPanelRenderer({
  openLayerStyles: (layer, anchor) => openLayerStyleMenu(anchor, type => {
    state.activeGroupId = null;
    state.activeLayerId = layer.id;
    void _addRetainedEffect(type);
  }),
  composite,
  saveState: _saveState,
  showLayerThumb: (row, layer) => _showLayerThumb(row, layer),
  hideLayerThumb: () => _hideLayerThumb(),
  loadLayerAlphaAsSelection: (layer) => _loadLayerAlphaAsSelection(layer),
  loadMaskAsSelection: (layer, mask) => _loadMaskAsSelection(layer, mask),
  getDocumentSelection: () => _selectionMaskAsDocument({ materializeLasso: true }),
  openFxPopup: (layer, anchor) => _openFxPopup(layer, anchor),
  editAdjLayer: (layer, adj, anchor) => _editAdjLayer(layer, adj, anchor),
  editRetainedEffect: (layer, effect, anchor) => _editRetainedEffect(layer, effect, anchor),
  addEffectMask: (layer, effect) => _addEffectMask(layer, effect),
  rasterizeEffects: (layer) => _rasterizeEffects(layer),
  createLayer,
  renderLayer: (layer) => _renderLayerOutput(layer),
  replacePlacedLayer: (layer) => _replacePlacedLayerFromFile(layer),
  rasterizePlacedLayer: (layer) => _rasterizePlacedLayerCommand(layer),
  lassoToMask: () => _lassoToMask(),
  wandToMask: () => _wandToMask(),
  getActiveMaskLayer: () => _getActiveMaskLayer(),
  onSelectLayer: () => { _syncTextControls(); _syncShapeControls(); _layerGeometry.sync(); },
  syncFxPanelToActiveLayerIfPresent: () => _syncFxPanelToActiveLayerIfPresent(),
  dragSortModule,
  uiModule,
});
export function _renderLayerPanel() {
  const result = _layerPanelRenderer.render();
  _layerPanelRenderer.refreshPreviews();
  _syncTextControls();
  _syncShapeControls();
  _layerGeometry.sync();
  return result;
}

export function _revealLayerPanel() {
  requestAnimationFrame(() => {
    const panel = state.container?.querySelector?.('.ge-right-panel') ||
      document.querySelector('.ge-right-panel');
    if (!panel) return;
    panel.classList.remove('minimized');
    panel.classList.add('expanded');
  });
}


export function flatten() {
  const out = document.createElement('canvas');
  out.width = state.imgWidth;
  out.height = state.imgHeight;
  const ctx = out.getContext('2d');
  _drawDocumentLayers(ctx);
  return out;
}

function _harmonizeLayerList() {
  return state.layers.map(l => ({
    visible: l.visible,
    id: l.id,
    canvas: l.canvas,
    offset: state.layerOffsets.get(l.id) || { x: 0, y: 0 },
  }));
}
function _buildLayerUnionAlpha() { return _layerUnionAlphaImpl(state.imgWidth, state.imgHeight, _harmonizeLayerList()); }
export function _buildSeamMask(featherPx = 12) { return _seamMaskImpl(state.imgWidth, state.imgHeight, _harmonizeLayerList(), featherPx); }
export function _buildLayerBodyMask(featherPx = 12) { return _layerBodyMaskImpl(state.imgWidth, state.imgHeight, _harmonizeLayerList(), featherPx); }
