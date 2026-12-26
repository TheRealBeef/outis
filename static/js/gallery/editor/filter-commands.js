/** Filter prompts, live blurs, retained effects and layer styles. */
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { renderLayerWithAdjLayers as _renderLayerWithAdjLayers } from './fx/pixel-pass.js';
import {
  renderEffects as _renderEffects,
  normalizeEffect as _normalizeEffect,
  effectLabel as _effectLabel,
  effectPreset as _effectPreset,
} from './effects.js';
import { gaussianBlur as _gaussianBlur, zoomBlur as _zoomBlur, motionBlur as _motionBlur } from './filters/blur.js';
import { edgeFeather as _edgeFeather } from './filters/edge-feather.js';
import { state } from './state.js';
import { isLayerEffectivelyLocked as _isLayerEffectivelyLocked } from './layer-groups.js';
import { LAYER_STYLES, styleParams } from './layer-styles.js';
import { composite } from './compositor.js';
import { _schedulePersist } from './drafts.js';
import { _saveState } from './history-snapshots.js';
import {
  _activeParentLayer,
  _getActiveMaskLayer,
  _hideCanvasLoading,
  _renderLayerPanel,
  _showCanvasLoading,
  activeLayer,
} from './layer-model.js';
import { _canMutateLayerPixels, _preparePixelTarget, _readPixelTarget } from './pixel-ops.js';
import { _selectionMaskAsDocument } from './selection-ops.js';

export let _activeFilterPrompt = null;

export function _filterSliderPrompt(title, params, onPreview, onCancel) {
  _activeFilterPrompt?.cancel();
  return new Promise((resolve) => {
    if (!state.container) { resolve(null); return; }
    const session = state.editorSessionToken;
    const parent = _activeParentLayer();
    const mask = _getActiveMaskLayer();
    const groupId = state.activeGroupId;
    const previousFocus = document.activeElement;
    const isCurrent = () => state.editorOpen && state.editorSessionToken === session
      && _activeParentLayer() === parent && _getActiveMaskLayer() === mask
      && state.activeGroupId === groupId;
    const overlay = document.createElement('div');
    overlay.className = 'ge-filter-overlay';
    let rows = '';
    for (const p of params) {
      const isColor = p.type === 'color';
      rows += `
        <div class="ge-filter-row ge-eraser-row">
          <label>${p.label}${isColor ? '' : ` <span class="ge-filter-row-value" data-val-for="${p.key}">${p.value}${p.suffix || ''}</span>`}</label>
          ${isColor
            ? `<input type="color" data-key="${p.key}" value="${p.value}" aria-label="${p.label}" />`
            : `<input type="range" data-key="${p.key}" min="${p.min}" max="${p.max}" step="${p.step || 1}" value="${p.value}" />`}
        </div>
      `;
    }
    overlay.innerHTML = `
      <div class="ge-filter-modal" role="dialog" aria-modal="true" aria-label="${title}">
        <div class="ge-filter-modal-head">${title}</div>
        ${rows}
        <div class="ge-filter-modal-actions">
          <button type="button" class="ge-btn ge-btn-sm" data-action="cancel">Cancel</button>
          <button type="button" class="ge-btn ge-btn-sm ge-btn-primary" data-action="apply">Apply</button>
        </div>
      </div>
    `;
    state.container.appendChild(overlay);
    const values = {};
    for (const p of params) values[p.key] = p.value;
    try { onPreview(values); } catch {}
    overlay.querySelectorAll('input[data-key]').forEach(inp => {
      inp.addEventListener('input', (e) => {
        if (!isCurrent()) { cleanup(null); return; }
        const k = e.target.dataset.key;
        const param = params.find(p => p.key === k);
        const v = param?.type === 'color' ? e.target.value : parseFloat(e.target.value);
        values[k] = v;
        const lbl = overlay.querySelector(`[data-val-for="${k}"]`);
        if (lbl) lbl.textContent = v + (param && param.suffix ? param.suffix : '');
        try { onPreview(values); } catch {}
      });
    });
    let settled = false;
    const cleanup = (result) => {
      if (settled) return;
      settled = true;
      const current = isCurrent();
      if (result === null || !current) onCancel?.();
      observer.disconnect();
      try { overlay.remove(); } catch {}
      if (_activeFilterPrompt === prompt) _activeFilterPrompt = null;
      if (current && previousFocus?.isConnected) previousFocus.focus({ preventScroll: true });
      resolve(current ? result : null);
    };
    const onKey = (e) => {
      e.stopImmediatePropagation();
      if (e.key === 'Escape') { e.preventDefault(); cleanup(null); }
      else if (e.key === 'Enter') {
        e.preventDefault();
        cleanup(e.target?.dataset.action === 'cancel' ? null : values);
      } else if (e.key === 'Tab') {
        const fields = [...overlay.querySelectorAll('input, button')];
        const index = fields.indexOf(document.activeElement);
        e.preventDefault();
        fields[(index + (e.shiftKey ? -1 : 1) + fields.length) % fields.length]?.focus();
      }
    };
    const prompt = { handleKey: onKey, cancel: () => cleanup(null) };
    _activeFilterPrompt = prompt;
    const observer = new MutationObserver(() => {
      if (!overlay.isConnected || !isCurrent()) cleanup(null);
    });
    observer.observe(state.container, { childList: true, subtree: true });
    overlay.querySelector('input, button')?.focus({ preventScroll: true });
    overlay.querySelector('[data-action="apply"]').addEventListener('click', () => cleanup(values));
    overlay.querySelector('[data-action="cancel"]').addEventListener('click', () => cleanup(null));
    overlay.addEventListener('click', (e) => { if (e.target === overlay) cleanup(null); });
  });
}

async function _applyLiveBlur({ title, params, label, renderer }) {
  const layer = await _preparePixelTarget('applying a pixel filter');
  if (!layer) return;
  const w = layer.canvas.width, h = layer.canvas.height;
  const snap = document.createElement('canvas');
  snap.width = w; snap.height = h;
  snap.getContext('2d').drawImage(layer.canvas, 0, 0);
  const session = state.editorSessionToken;
  const isCurrent = () => state.editorOpen && state.editorSessionToken === session
    && _readPixelTarget()?.canvas === layer.canvas;
  const draw = (values) => {
    if (!isCurrent()) return;
    layer.ctx.clearRect(0, 0, w, h);
    try { renderer(snap, values, layer.ctx); } catch (_) { layer.ctx.drawImage(snap, 0, 0); }
    composite();
  };
  const restore = () => {
    layer.ctx.clearRect(0, 0, w, h);
    layer.ctx.drawImage(snap, 0, 0);
  };
  const result = await _filterSliderPrompt(title, params, draw, restore);
  restore();
  if (result === null || !isCurrent()) {
    if (state.editorSessionToken === session) composite();
    return;
  }
  _saveState(label);
  layer.ctx.clearRect(0, 0, w, h);
  renderer(snap, result, layer.ctx);
  composite();
  _renderLayerPanel();
  if (uiModule) uiModule.showToast(label + ' applied');
}

export function _applyGaussianBlur() {
  _applyLiveBlur({
    title: 'Gaussian Blur',
    label: 'Gaussian Blur',
    params: [{ key: 'radius', label: 'Radius', min: 0, max: 100, step: 1, value: 6, suffix: 'px' }],
    renderer: _gaussianBlur,
  });
}

export async function _addRetainedGaussianBlur(presetName = null) {
  const layer = state.activeGroupId
    ? (state.layerGroups || []).find(group => group.id === state.activeGroupId)
    : activeLayer();
  if (!layer || layer.kind === 'adjustment') {
    uiModule?.showToast?.('Select an image layer or group first');
    return;
  }
  const preset = _effectPreset(presetName);
  const initial = [{ key: 'radius', label: 'Radius', min: 0, max: 100, step: 1, value: preset?.type === 'gaussian-blur' ? preset.params.radius : 6, suffix: 'px' }];
  const result = await _filterSliderPrompt(
    'Retained Gaussian Blur',
    initial,
    values => {
      layer._effectPreview = { type: 'gaussian-blur', params: values, opacity: 1, visible: true };
      composite();
    },
  );
  layer._effectPreview = null;
  composite();
  if (!result) return;
  _saveState('Add retained Gaussian Blur');
  if (!Array.isArray(layer.effects)) layer.effects = [];
  layer.effects.push(_normalizeEffect({ type: 'gaussian-blur', params: result }));
  _schedulePersist();
  _renderLayerPanel();
  composite();
  uiModule?.showToast?.('Retained Gaussian Blur added');
}

export async function _addRetainedEffect(type, presetName = null) {
  if (type === 'gaussian-blur') return _addRetainedGaussianBlur(presetName);
  const layer = state.activeGroupId
    ? (state.layerGroups || []).find(group => group.id === state.activeGroupId)
    : activeLayer();
  if (!layer || layer.kind === 'adjustment') {
    uiModule?.showToast?.('Select an image layer or group first');
    return;
  }
  if (LAYER_STYLES[type]) return _configureLayerStyle(layer, type);
  const initial = type === 'color-overlay'
    ? [
      { key: 'color', label: 'Colour', type: 'color', value: '#ffffff' },
      { key: 'opacity', label: 'Opacity', min: 0, max: 100, step: 1, value: 20, suffix: '%' },
    ]
    : type === 'sharpen'
      ? [{ key: 'amount', label: 'Amount', min: 0, max: 100, step: 1, value: 50, suffix: '%' }]
    : type === 'stroke'
      ? [
        { key: 'color', label: 'Colour', type: 'color', value: '#ffffff' },
        { key: 'opacity', label: 'Opacity', min: 0, max: 100, step: 1, value: 100, suffix: '%' },
        { key: 'width', label: 'Width', min: 0, max: 100, step: 1, value: 3, suffix: 'px' },
      ]
    : [
      { key: 'color', label: 'Colour', type: 'color', value: '#000000' },
      { key: 'opacity', label: 'Opacity', min: 0, max: 100, step: 1, value: 45, suffix: '%' },
      { key: 'blur', label: 'Blur', min: 0, max: 100, step: 1, value: 12, suffix: 'px' },
      { key: 'x', label: 'Horizontal', min: -100, max: 100, step: 1, value: 4, suffix: 'px' },
      { key: 'y', label: 'Vertical', min: -100, max: 100, step: 1, value: 6, suffix: 'px' },
    ];
  const preset = _effectPreset(presetName);
  if (preset?.type === type) {
    for (const control of initial) {
      const value = preset.params[control.key];
      if (value == null) continue;
      control.value = control.type === 'color' ? value : Number(value) * (control.suffix === '%' ? 100 : 1);
    }
  }
  const result = await _filterSliderPrompt(
    type === 'color-overlay' ? 'Retained Color Overlay' : type === 'sharpen' ? 'Retained Sharpen' : type === 'stroke' ? 'Retained Stroke' : 'Retained Drop Shadow',
    initial,
    values => {
      layer._effectPreview = {
        type,
        opacity: 1,
        visible: true,
        params: type === 'sharpen'
          ? { amount: values.amount / 100 }
          : type === 'color-overlay'
          ? { color: values.color, opacity: values.opacity / 100, blendMode: 'source-atop' }
          : type === 'stroke'
            ? { color: values.color, opacity: values.opacity / 100, width: values.width }
            : { color: values.color, opacity: values.opacity / 100, blur: values.blur, x: values.x, y: values.y },
      };
      composite();
    },
  );
  layer._effectPreview = null;
  composite();
  if (!result) return;
  _saveState(`Add retained ${type === 'color-overlay' ? 'Colour Overlay' : 'Drop Shadow'}`);
  if (!Array.isArray(layer.effects)) layer.effects = [];
  layer.effects.push(_normalizeEffect({
    type,
    params: type === 'sharpen'
      ? { amount: result.amount / 100 }
      : type === 'color-overlay'
      ? { color: result.color, opacity: result.opacity / 100, blendMode: 'source-atop' }
      : type === 'stroke'
        ? { color: result.color, opacity: result.opacity / 100, width: result.width }
        : { color: result.color, opacity: result.opacity / 100, blur: result.blur, x: result.x, y: result.y },
  }));
  _schedulePersist();
  _renderLayerPanel();
  composite();
  uiModule?.showToast?.(`${type === 'color-overlay' ? 'Colour Overlay' : 'Drop Shadow'} added`);
}

async function _configureLayerStyle(layer, type, existing = null) {
  if (_isLayerEffectivelyLocked(state, layer)) { uiModule?.showToast('Unlock the layer first'); return; }
  const session = state.editorSessionToken;
  const initial = styleParams(type, existing?.params);
  const controls = LAYER_STYLES[type].controls.map(control => ({ ...control, value: initial[control.key] }));
  const result = await _filterSliderPrompt(LAYER_STYLES[type].label, controls, values => {
    layer._effectPreview = { ...existing, type, visible: true, opacity: existing?.opacity ?? 1, params: styleParams(type, values) };
    composite();
  });
  layer._effectPreview = null;
  composite();
  if (!result || session !== state.editorSessionToken || !state.editorOpen ||
      !(state.layers.includes(layer) || state.layerGroups?.includes(layer))) return;
  _saveState(`${existing ? 'Edit' : 'Add'} ${LAYER_STYLES[type].label}`);
  if (existing) existing.params = styleParams(type, result);
  else {
    layer.effects ||= [];
    layer.effects.push(_normalizeEffect({ type, params: styleParams(type, result) }));
  }
  _schedulePersist(); _renderLayerPanel(); composite();
}

async function _editRetainedGradient(layer, effect) {
  const params = effect.params || {};
  const stops = Array.isArray(params.stops) && params.stops.length >= 2
    ? params.stops
    : [{ position: 0, color: '#e06c75', alpha: 1 }, { position: 100, color: '#ffffff', alpha: 1 }];
  const start = stops[0];
  const end = stops[stops.length - 1];
  const initial = [
    { key: 'start', label: 'Start', type: 'color', value: start.color },
    { key: 'end', label: 'End', type: 'color', value: end.color },
    { key: 'opacity', label: 'Opacity', min: 0, max: 100, step: 1, value: Math.round((Number(params.opacity) || 0) * 100), suffix: '%' },
    { key: 'x1', label: 'Start X', min: -2000000, max: 2000000, step: 1, value: Number(params.x1) || 0, suffix: 'px' },
    { key: 'y1', label: 'Start Y', min: -2000000, max: 2000000, step: 1, value: Number(params.y1) || 0, suffix: 'px' },
    { key: 'x2', label: 'End X', min: -2000000, max: 2000000, step: 1, value: Number(params.x2) || 0, suffix: 'px' },
    { key: 'y2', label: 'End Y', min: -2000000, max: 2000000, step: 1, value: Number(params.y2) || 0, suffix: 'px' },
  ];
  stops.slice(1, -1).forEach((stop, index) => {
    initial.push(
      { key: `stopColor${index}`, label: `Stop ${index + 2}`, type: 'color', value: stop.color },
      { key: `stopPosition${index}`, label: `Stop ${index + 2} position`, min: 1, max: 99, step: 1, value: Number(stop.position) || 50, suffix: '%' },
    );
  });
  const buildParams = values => ({
    x1: values.x1, y1: values.y1, x2: values.x2, y2: values.y2,
    opacity: values.opacity / 100,
    stops: stops.map((stop, index) => ({
      ...stop,
      color: index === 0 ? values.start
        : index === stops.length - 1 ? values.end
          : values[`stopColor${index - 1}`] || stop.color,
      position: index === 0 ? 0
        : index === stops.length - 1 ? 100
          : Number(values[`stopPosition${index - 1}`]) || stop.position,
    })),
  });
  const result = await _filterSliderPrompt('Edit Gradient', initial, values => {
    layer._effectPreview = { ...effect, params: buildParams(values) };
    composite();
  });
  layer._effectPreview = null;
  composite();
  if (!result) return;
  _saveState('Edit Gradient');
  effect.params = buildParams(result);
  composite();
  _schedulePersist();
  _renderLayerPanel();
  uiModule?.showToast?.('Gradient updated');
}

export async function _editRetainedEffect(layer, effect) {
  if (!layer || !effect) return;
  const type = effect.type;
  if (LAYER_STYLES[type]) return _configureLayerStyle(layer, type, effect);
  if (type === 'linear-gradient' || type === 'radial-gradient') return _editRetainedGradient(layer, effect);
  const p = effect.params || {};
  const initial = type === 'gaussian-blur'
    ? [{ key: 'radius', label: 'Radius', min: 0, max: 100, step: 1, value: Number(p.radius) || 0, suffix: 'px' }]
    : type === 'sharpen'
      ? [{ key: 'amount', label: 'Amount', min: 0, max: 100, step: 1, value: Math.round((Number(p.amount) || 0) * 100), suffix: '%' }]
    : type === 'color-overlay'
      ? [
        { key: 'color', label: 'Colour', type: 'color', value: p.color || '#ffffff' },
        { key: 'opacity', label: 'Opacity', min: 0, max: 100, step: 1, value: Math.round((Number(p.opacity) || 0) * 100), suffix: '%' },
      ]
      : type === 'stroke'
        ? [
          { key: 'color', label: 'Colour', type: 'color', value: p.color || '#ffffff' },
          { key: 'opacity', label: 'Opacity', min: 0, max: 100, step: 1, value: Math.round((Number(p.opacity) || 0) * 100), suffix: '%' },
          { key: 'width', label: 'Width', min: 0, max: 100, step: 1, value: Number(p.width) || 0, suffix: 'px' },
        ]
      : [
        { key: 'color', label: 'Colour', type: 'color', value: p.color || '#000000' },
        { key: 'opacity', label: 'Opacity', min: 0, max: 100, step: 1, value: Math.round((Number(p.opacity) || 0) * 100), suffix: '%' },
        { key: 'blur', label: 'Blur', min: 0, max: 100, step: 1, value: Number(p.blur) || 0, suffix: 'px' },
        { key: 'x', label: 'Horizontal', min: -100, max: 100, step: 1, value: Number(p.x) || 0, suffix: 'px' },
        { key: 'y', label: 'Vertical', min: -100, max: 100, step: 1, value: Number(p.y) || 0, suffix: 'px' },
      ];
  const preview = values => {
    const params = type === 'gaussian-blur'
      ? { radius: values.radius }
      : type === 'sharpen'
        ? { amount: values.amount / 100 }
      : type === 'color-overlay'
        ? { color: values.color, opacity: values.opacity / 100, blendMode: p.blendMode || 'source-atop' }
        : type === 'stroke'
          ? { color: values.color, opacity: values.opacity / 100, width: values.width }
        : { color: values.color, opacity: values.opacity / 100, blur: values.blur, x: values.x, y: values.y };
    layer._effectPreview = { ...effect, params };
    composite();
  };
  const result = await _filterSliderPrompt(`Edit ${_effectLabel(type)}`, initial, preview);
  layer._effectPreview = null;
  composite();
  if (!result) return;
  _saveState(`Edit ${_effectLabel(type)}`);
  effect.params = type === 'gaussian-blur'
    ? { radius: result.radius }
    : type === 'sharpen'
      ? { amount: result.amount / 100 }
    : type === 'color-overlay'
      ? { color: result.color, opacity: result.opacity / 100, blendMode: p.blendMode || 'source-atop' }
      : type === 'stroke'
        ? { color: result.color, opacity: result.opacity / 100, width: result.width }
      : { color: result.color, opacity: result.opacity / 100, blur: result.blur, x: result.x, y: result.y };
  composite();
  _schedulePersist();
  _renderLayerPanel();
  uiModule?.showToast?.(`${_effectLabel(type)} updated`);
}

export function _addEffectMask(layer, effect) {
  if (!layer || !effect) return;
  const selection = _selectionMaskAsDocument({ materializeLasso: true });
  if (!selection) {
    uiModule?.showToast?.('Create a selection before adding an effect mask');
    return;
  }
  const layerOffset = state.layerOffsets.get(layer.id) || { x: 0, y: 0 };
  const canvas = document.createElement('canvas');
  canvas.width = layer.canvas.width;
  canvas.height = layer.canvas.height;
  const ctx = canvas.getContext('2d');
  ctx.drawImage(selection, -layerOffset.x, -layerOffset.y, state.imgWidth, state.imgHeight);
  _saveState(`Add mask to ${_effectLabel(effect.type)}`);
  effect.mask = {
    id: `effect-mask-${state.nextLayerId++}`,
    name: 'Effect Mask',
    visible: true,
    canvas,
    ctx,
    canvasW: canvas.width,
    canvasH: canvas.height,
  };
  _schedulePersist();
  composite();
  _renderLayerPanel();
  uiModule?.showToast?.(`${_effectLabel(effect.type)} mask added from selection`);
}

export async function _rasterizeEffects(layer) {
  if (!layer || layer.kind === 'adjustment' || !Array.isArray(layer.effects) || !layer.effects.length) return;
  const base = _renderLayerWithAdjLayers(layer);
  _showCanvasLoading('Rasterizing effects…');
  let baked;
  try {
    baked = _renderEffects(base, layer.effects);
  } catch (error) {
    _hideCanvasLoading();
    uiModule?.showToast?.(`Could not rasterize effects: ${error.message || error}`);
    return;
  }
  _hideCanvasLoading();
  _saveState(`Rasterize effects on "${layer.name}"`);
  layer.ctx.clearRect(0, 0, layer.canvas.width, layer.canvas.height);
  layer.ctx.drawImage(baked, 0, 0, layer.canvas.width, layer.canvas.height);
  layer.kind = 'raster';
  layer.text = null;
  layer.shape = null;
  layer.placed = null;
  layer.effects = [];
  layer._effectPreview = null;
  layer._adjFinalKey = null;
  composite();
  _schedulePersist();
  _renderLayerPanel();
  uiModule?.showToast?.('Effects rasterized');
}

export function _applyZoomBlur() {
  _applyLiveBlur({
    title: 'Zoom Blur',
    label: 'Zoom Blur',
    params: [{ key: 'strength', label: 'Strength', min: 1, max: 50, step: 1, value: 15 }],
    renderer: _zoomBlur,
  });
}

function _applyMotionBlur() {
  _applyLiveBlur({
    title: 'Motion Blur',
    label: 'Motion Blur',
    params: [
      { key: 'length', label: 'Length', min: 1, max: 200, step: 1, value: 20, suffix: 'px' },
      { key: 'angle', label: 'Angle', min: -180, max: 180, step: 1, value: 0, suffix: '°' },
    ],
    renderer: _motionBlur,
  });
}

export async function _applyEdgeFeather(layer, width, hardDelete) {
  if (!await _canMutateLayerPixels(layer, 'feathering pixels')) return false;
  _saveState(hardDelete ? 'Delete edges' : 'Feather edges');
  const w = layer.canvas.width;
  const h = layer.canvas.height;
  const imgData = layer.ctx.getImageData(0, 0, w, h);
  _edgeFeather(imgData, width, hardDelete);
  layer.ctx.putImageData(imgData, 0, 0);
  return true;
}
