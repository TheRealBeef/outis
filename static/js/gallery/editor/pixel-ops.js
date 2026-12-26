/** Pixel targets: mutate checks, copy / cut / delete selection, inpaint auto-match, clear indicators. */
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { state } from './state.js';
import { clamp } from '../../ui/widgets/placement.js';
import {
  groupAncestors as _groupAncestors,
  isLayerEffectivelyLocked as _isLayerEffectivelyLocked,
  isLayerPixelLocked as _isLayerPixelLocked,
  isLayerTransparencyLocked as _isLayerTransparencyLocked,
} from './layer-groups.js';
import { selectionMaskForLayer as _selectionMaskForLayer } from './selection-mask.js';
import { composite } from './compositor.js';
import { _saveState } from './history-snapshots.js';
import {
  _ensureActiveMaskLayer,
  _getActiveMaskLayer,
  _renderLayerPanel,
  _revealLayerPanel,
  activeLayer,
  createLayer,
} from './layer-model.js';
import { _buildLassoMask, _deselectSelection, _selectionMaskAsDocument } from './selection-ops.js';
import { _confirmRasterizeLayer } from './tool-controllers.js';

export function _autoMatchLastInpaintLayer() {
  const layer = state.layers.find(l => l.id === state.lastInpaintLayerId);
  const src = layer?.inpaintSource;
  if (!layer || !src?.base || !src?.mask) {
    if (uiModule) uiModule.showToast('Run inpaint first');
    return;
  }
  const w = state.imgWidth;
  const h = state.imgHeight;
  let baseData, resultData, maskData;
  try {
    baseData = src.base.getContext('2d').getImageData(0, 0, w, h).data;
    resultData = layer.canvas.getContext('2d').getImageData(0, 0, w, h).data;
    maskData = src.mask.getContext('2d').getImageData(0, 0, w, h).data;
  } catch (err) {
    if (uiModule) uiModule.showToast('Auto match failed: cannot read pixels');
    return;
  }

  const inside = { r: 0, g: 0, b: 0, y: 0, n: 0 };
  const outside = { r: 0, g: 0, b: 0, y: 0, n: 0 };
  const step = Math.max(1, Math.round(Math.max(w, h) / 900));
  const radius = Math.max(2, Math.round(Math.min(w, h) * 0.006));
  const sample = (bucket, data, idx) => {
    const r = data[idx], g = data[idx + 1], b = data[idx + 2];
    bucket.r += r; bucket.g += g; bucket.b += b;
    bucket.y += 0.2126 * r + 0.7152 * g + 0.0722 * b;
    bucket.n++;
  };
  const isMasked = (x, y) => {
    if (x < 0 || y < 0 || x >= w || y >= h) return false;
    return maskData[(y * w + x) * 4 + 3] > 24;
  };
  for (let y = radius; y < h - radius; y += step) {
    for (let x = radius; x < w - radius; x += step) {
      const idx = (y * w + x) * 4;
      const m = maskData[idx + 3] > 24;
      let touchesOther = false;
      for (let dy = -radius; dy <= radius && !touchesOther; dy += radius) {
        for (let dx = -radius; dx <= radius; dx += radius) {
          if (!dx && !dy) continue;
          if (isMasked(x + dx, y + dy) !== m) {
            touchesOther = true;
            break;
          }
        }
      }
      if (!touchesOther) continue;
      if (m && resultData[idx + 3] > 24) sample(inside, resultData, idx);
      else if (!m && baseData[idx + 3] > 24) sample(outside, baseData, idx);
    }
  }
  if (inside.n < 20 || outside.n < 20) {
    if (uiModule) uiModule.showToast('Auto match needs a larger mask edge');
    return;
  }
  for (const b of [inside, outside]) {
    b.r /= b.n; b.g /= b.n; b.b /= b.n; b.y /= b.n;
  }
  const dr = clamp((outside.r - inside.r) * 0.55, -55, 55);
  const dg = clamp((outside.g - inside.g) * 0.55, -55, 55);
  const db = clamp((outside.b - inside.b) * 0.55, -55, 55);
  const dy = clamp((outside.y - inside.y) * 0.35, -35, 35);
  if (!layer.adjLayers) layer.adjLayers = [];
  layer.adjLayers = layer.adjLayers.filter(a => a.id !== 'auto-match-color' && a.id !== 'auto-match-light');
  layer.adjLayers.push({
    id: 'auto-match-light',
    type: 'brightness-contrast',
    params: {
      brightness: clamp(1 + (dy / 255), 0.75, 1.25),
      contrast: 1,
    },
    opacity: 0.7,
    visible: true,
  });
  layer.adjLayers.push({
    id: 'auto-match-color',
    type: 'color-balance',
    params: {
      shadows: { r: dr * 0.45, g: dg * 0.45, b: db * 0.45 },
      midtones: { r: dr, g: dg, b: db },
      highlights: { r: dr * 0.35, g: dg * 0.35, b: db * 0.35 },
    },
    opacity: 0.75,
    visible: true,
  });
  _saveState('Auto match inpaint color');
  composite();
  _renderLayerPanel();
  if (uiModule) uiModule.showToast('Auto matched colour');
}

export function _syncToolClearIndicators() {
  const lassoHasSel = (state.lassoPoints.length >= 3 && !state.lassoActive)
    || (!!state.wandMask && state.selectionSource === 'lasso');
  const wandHasSel = !!state.wandMask;
  const hasMaskTarget = !!_getActiveMaskLayer();
  const hasSel = lassoHasSel || wandHasSel;
  state.renderSavedSelectionsMenu?.();
  document.querySelectorAll('.ge-layer-mask-btn').forEach(b => {
    b.classList.toggle('from-selection', hasSel);
  });
  const fillItem = document.getElementById('ge-image-action-fill');
  if (fillItem) {
    fillItem.disabled = !(hasSel || hasMaskTarget);
    fillItem.title = fillItem.disabled
      ? 'Make a selection or pick a mask first'
      : 'Fill the active selection / mask with the current color';
  }
  const edgeWrap = document.getElementById('ge-edge-wrap');
  if (edgeWrap) edgeWrap.hidden = !hasSel;
  const lFeather = document.getElementById('ge-lasso-refine-feather');
  const lGrow = document.getElementById('ge-lasso-refine-grow');
  if (lFeather) lFeather.style.display = lassoHasSel ? '' : 'none';
  if (lGrow) lGrow.style.display = lassoHasSel ? '' : 'none';
  const wFeather = document.getElementById('ge-wand-refine-feather');
  const wGrow = document.getElementById('ge-wand-refine-grow');
  if (wFeather) wFeather.style.display = wandHasSel ? '' : 'none';
  if (wGrow) wGrow.style.display = wandHasSel ? '' : 'none';
  if (!state.container) return;
  const marqueeBtn = state.container.querySelector('.ge-tool-btn[data-tool="marquee"]');
  const lassoBtn = state.container.querySelector('.ge-tool-btn[data-tool="lasso"]');
  const wandBtn  = state.container.querySelector('.ge-tool-btn[data-tool="wand"]');
  const samBtn   = state.container.querySelector('.ge-tool-btn[data-tool="sam"]');
  const inpaintBtn = state.container.querySelector('.ge-tool-btn[data-tool="inpaint"]');
  if (marqueeBtn) marqueeBtn.classList.toggle('has-selection', !!state.wandMask && state.selectionSource === 'marquee');
  if (lassoBtn) lassoBtn.classList.toggle('has-selection', lassoHasSel);
  if (wandBtn)  wandBtn.classList.toggle('has-selection', !!state.wandMask && state.selectionSource === 'wand');
  if (samBtn)   samBtn.classList.toggle('has-selection', !!state.wandMask && state.selectionSource === 'sam');
  if (inpaintBtn) inpaintBtn.classList.remove('has-selection');
}

function _hasMaskPixels() {
  if (!state.maskCanvas || !state.maskCtx) return false;
  try {
    const d = state.maskCtx.getImageData(0, 0, state.maskCanvas.width, state.maskCanvas.height).data;
    for (let i = 3; i < d.length; i += 4) if (d[i] > 0) return true;
  } catch (_) {}
  return false;
}

export async function _canMutateLayerPixels(layer, action = 'editing pixels') {
  if (!layer) return false;
  if (layer.kind === 'adjustment') {
    uiModule?.showToast(`Select a pixel layer or mask before ${action}`);
    return false;
  }
  if (!['placed', 'text', 'shape'].includes(layer.kind)) return true;
  return _confirmRasterizeLayer(layer);
}

export function _readPixelTarget() {
  const parent = activeLayer();
  const mask = _getActiveMaskLayer();
  const surface = mask || parent;
  if (!surface?.canvas) return null;
  const parentOffset = state.layerOffsets.get(parent?.id) || { x: 0, y: 0 };
  const offset = mask
    ? (mask.mode === 'layer' && mask.space !== 'document'
      ? { x: parentOffset.x + (mask.offset?.x || 0), y: parentOffset.y + (mask.offset?.y || 0) }
      : { x: 0, y: 0 })
    : parentOffset;
  return { parent, mask, canvas: surface.canvas, ctx: surface.ctx || surface.canvas.getContext('2d'), offset };
}

export async function _preparePixelTarget(action, { erase = false } = {}) {
  const parent = activeLayer();
  const mask = _getActiveMaskLayer();
  const group = (state.layerGroups || []).find(item => item.id === state.activeGroupId);
  const ownerLocked = group && mask?.mode === 'group'
    ? group.locked || _groupAncestors(state, group).some(item => item.locked)
    : _isLayerEffectivelyLocked(state, parent);
  if (!parent && !mask) { uiModule?.showToast('Select a layer or mask first'); return null; }
  if (ownerLocked || mask?.locked || (!mask && _isLayerPixelLocked(state, parent))) {
    uiModule?.showToast('Unlock the selected layer or mask first'); return null;
  }
  if (!mask && erase && _isLayerTransparencyLocked(state, parent)) {
    uiModule?.showToast('Unlock transparent pixels before erasing'); return null;
  }
  if (!mask && !await _canMutateLayerPixels(parent, action)) return null;
  if (activeLayer() !== parent || _getActiveMaskLayer() !== mask) return null;
  return _readPixelTarget();
}

function _captureSelectedPixels(target) {
  const selection = _selectionMaskAsDocument({ materializeLasso: true });
  const canvas = document.createElement('canvas');
  canvas.width = target.canvas.width;
  canvas.height = target.canvas.height;
  const ctx = canvas.getContext('2d');
  ctx.drawImage(target.canvas, 0, 0);
  if (selection) {
    ctx.globalCompositeOperation = 'destination-in';
    ctx.drawImage(_selectionMaskForLayer(selection, 'document', target.offset, canvas.width, canvas.height), 0, 0);
  }
  return canvas;
}

export async function _copyPixelsToClipboard({ cut = false } = {}) {
  const target = cut ? await _preparePixelTarget('cutting pixels', { erase: true }) : _readPixelTarget();
  if (!target) return;
  const canvas = _captureSelectedPixels(target);
  state.internalClipboard = canvas;
  state.internalClipboardOffset = { ...target.offset };
  if (cut) {
    if (state.wandMask) await _wandDeleteSelection({ message: 'Selection cut' });
    else {
      _saveState('Cut pixels');
      target.ctx.clearRect(0, 0, target.canvas.width, target.canvas.height);
      composite();
      _renderLayerPanel();
    }
  }
  canvas.toBlob(blob => {
    if (blob && navigator.clipboard?.write && typeof ClipboardItem !== 'undefined') {
      navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })])
        .then(() => uiModule?.showToast(cut ? 'Cut to clipboard' : 'Copied to clipboard'))
        .catch(() => uiModule?.showToast(cut ? 'Cut (editor only)' : 'Copied (editor only)'));
    } else uiModule?.showToast(cut ? 'Cut (editor only)' : 'Copied (editor only)');
  }, 'image/png');
}

export async function _wandDeleteSelection({ saveHistory = true, message = 'Selection deleted' } = {}) {
  if (!state.wandMask) return;
  const selection = _selectionMaskAsDocument({ materializeLasso: true });
  const layer = await _preparePixelTarget('erasing pixels', { erase: true });
  if (!layer || !selection) return;
  if (saveHistory) _saveState();
  const layerMask = _selectionMaskForLayer(
    selection,
    'document',
    layer.offset,
    layer.canvas.width,
    layer.canvas.height,
  );
  layer.ctx.save();
  layer.ctx.globalCompositeOperation = 'destination-out';
  layer.ctx.drawImage(layerMask, 0, 0);
  layer.ctx.restore();
  _deselectSelection({ saveHistory: false, remember: false });
  _renderLayerPanel();
  uiModule?.showToast(message);
}

export function _wandCopyToNewLayer({ saveHistory = true, activate = true, announce = true } = {}) {
  if (!_selectionMaskAsDocument({ materializeLasso: true })) return;
  const src = _readPixelTarget();
  if (!src) return;
  if (saveHistory) _saveState();
  const tmp = _captureSelectedPixels(src);
  const newLayer = createLayer('Selection', src.canvas.width, src.canvas.height);
  newLayer.ctx.drawImage(tmp, 0, 0);
  state.layerOffsets.set(newLayer.id, { ...src.offset });
  const idx = state.layers.findIndex(l => l.id === src.parent?.id);
  state.layers.splice(idx + 1, 0, newLayer);
  if (activate) {
    state.activeLayerId = newLayer.id;
    state.selectedLayerIds = [newLayer.id];
    state.activeGroupId = null;
  }
  composite();
  _renderLayerPanel();
  _revealLayerPanel();
  if (announce && uiModule) uiModule.showToast('Copied to new layer');
  return newLayer;
}

export async function _lassoDeleteSelection() {
  if (!_selectionMaskAsDocument({ materializeLasso: true })) return;
  return _wandDeleteSelection();
}

export function _lassoCopyToLayer() {
  return _wandCopyToNewLayer();
}

export function _lassoToMask() {
  if (state.lassoPoints.length < 3) return;
  const mask = _ensureActiveMaskLayer();
  if (!mask) return;
  state.maskCanvas = mask.canvas;
  state.maskCtx = mask.ctx;

  const feather = parseInt(document.getElementById('ge-lasso-feather')?.value || '0');
  const grow = parseInt(document.getElementById('ge-lasso-grow')?.value || '0');
  const lassoFill = _buildLassoMask(state.maskCanvas.width, state.maskCanvas.height, 0, 0, feather, grow);
  const maskData = lassoFill.getContext('2d').getImageData(0, 0, state.maskCanvas.width, state.maskCanvas.height);
  const curData = state.maskCtx.getImageData(0, 0, state.maskCanvas.width, state.maskCanvas.height);
  for (let i = 0; i < maskData.data.length; i += 4) {
    const val = maskData.data[i];
    if (val > curData.data[i]) {
      curData.data[i] = val;
      curData.data[i + 1] = val;
      curData.data[i + 2] = val;
      curData.data[i + 3] = val;
    }
  }
  state.maskCtx.putImageData(curData, 0, 0);

  state.lassoPoints = [];
  composite();
  _renderLayerPanel();
  uiModule.showToast('Selection added to mask');
}
