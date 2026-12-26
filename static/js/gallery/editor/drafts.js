/** Draft autosave: session marker, save status, payload / thumbnail encoding, persist, load and restore. */
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { KEYS, session } from '../../ui/boot/storage.js';
import { normalizeEffect as _normalizeEffect } from './effects.js';
import { normalizeAdjustmentData as _normalizeAdjustmentData } from './adjustment-layer.js';
import { state } from './state.js';
import {
  cloneDocumentValue as _cloneDocumentValue,
  EDITOR_PROJECT_MAX_BYTES as _EDITOR_PROJECT_MAX_BYTES,
  nextLayerIdFromDocument as _nextLayerIdFromDocument,
  normalizeEditorView as _normalizeEditorView,
  prepareEditorDocument as _prepareEditorDocument,
  serializeEditorDocument as _serializeEditorDocument,
} from './document-codec.js';
import { normalizeTextData as _normalizeTextData, renderTextLayer as _renderTextLayer } from './text-layer.js';
import { normalizeShapeData as _normalizeShapeData, renderShapeLayer as _renderShapeLayer } from './shape-layer.js';
import { renderPlacedLayer as _renderPlacedLayer } from './placed-layer.js';
import { normalizeLayerLocks as _normalizeLayerLocks, normalizeLayerGroups as _normalizeLayerGroups } from './layer-groups.js';
import { normalizeLayerClipping as _normalizeLayerClipping } from './layer-clipping.js';
import { throwIfNotOk } from '../../ui/boot/http.js';
import { _getActiveMaskLayer, createLayer, flatten } from './layer-model.js';

// Draft autosave waits out pointer gestures (bounded), so encoding never lands mid-stroke.
const PERSIST_GESTURE_RETRY_MS = 400;
const PERSIST_MAX_DEFER_MS = 15000;
const _CANVAS_TOKEN_RE = /data:image\/png;base64,OUTIS_CANVAS_TOKEN_(\d+)/g;
let _persistDeferredSince = 0;

const PERSIST_DEBOUNCE_MS = 800;
const THUMB_MAX = 160;
const ACTIVE_EDITOR_SESSION_KEY = KEYS.GALLERY_ACTIVE_EDITOR;

export function _writeActiveEditorSession() {
  if (!state.editorOpen) return;
  session.setJSON(ACTIVE_EDITOR_SESSION_KEY, {
    imageUrl: state.imageUrl || null,
    imageId: state.imageId || null,
    draftId: state.draftId || null,
    draftName: state.draftName || 'Untitled',
    fileTarget: state.fileSaveTarget || null,
    width: Number(state.imgWidth) || 0,
    height: Number(state.imgHeight) || 0,
  });
}

const _DRAFT_NOTES = { pending: 'Saving draft…', saving: 'Saving draft…', saved: 'Draft kept', error: 'Draft not kept' };
export function _setDraftStatus(label, stateName = '') {
  state.draftState = stateName || 'saved';
  if (stateName === 'error' && state.persistErrorMessage) state.draftErrorText = state.persistErrorMessage;
  _renderSaveStatus();
}

export function _setPhotoSaveState(next) {
  state.photoSaveState = next;
  _renderSaveStatus();
}

export function _renderSaveStatus() {
  const photo = state.photoSaveState || 'clean';
  const draft = state.draftState || 'saved';
  const note = document.getElementById('ge-draft-status');
  if (note) {
    const show = draft === 'error' || (photo === 'dirty' || photo === 'error');
    note.hidden = !show;
    note.textContent = _DRAFT_NOTES[draft] || _DRAFT_NOTES.saved;
    note.dataset.state = draft;
    note.title = draft === 'error'
      ? (state.draftErrorText || 'Draft autosave failed')
      : 'Edits are kept as a draft until you save to the Gallery';
  }
  const btn = document.getElementById('ge-save-menu-btn');
  if (!btn) return;
  btn.dataset.state = photo;
  const iconState = photo === 'saved' ? 'saved' : (photo === 'error' ? 'error' : 'dirty');
  btn.querySelectorAll('.ge-save-state-icon').forEach(icon => {
    icon.hidden = !icon.classList.contains(`ge-save-state-${iconState}`);
  });
  const label = photo === 'saved' ? 'Saved' : (photo === 'error' ? 'Save failed' : 'Save');
  const labelEl = btn.querySelector('#ge-save-label');
  if (labelEl) labelEl.textContent = label;
  btn.title = {
    clean: 'Save options',
    dirty: 'Edits not saved to the Gallery yet: Save over original or Save as copy',
    saved: 'Saved to the Gallery',
    error: 'The last save failed: open to try again',
  }[photo] || 'Save options';
  btn.setAttribute('aria-label', label);
}

export function _clearActiveEditorSession() {
  session.remove(ACTIVE_EDITOR_SESSION_KEY);
}

export function _schedulePersist({ anchor = false } = {}) {
  if (!state.editorOpen || !state.layers.length) return;
  if (!anchor && state.photoSaveState !== 'dirty') _setPhotoSaveState('dirty');
  if (state.persistTimer) clearTimeout(state.persistTimer);
  _setDraftStatus('Saving soon…', 'pending');
  const delay = state.draftId ? PERSIST_DEBOUNCE_MS : 0;
  _persistDeferredSince = 0;
  state.persistTimer = setTimeout(() => { state.persistTimer = null; _persistWhenIdle(); }, delay);
}

export function _editorGestureActive() {
  return !!(state.drawing || state.gradientActive || state.moving || state.marqueeActive || state.selectionMoving
    || state.lassoActive || state.cropping || state.cropMoving);
}

function _persistWhenIdle() {
  if (!state.editorOpen) return;
  const now = Date.now();
  if (!_persistDeferredSince) _persistDeferredSince = now;
  if (_editorGestureActive() && now - _persistDeferredSince < PERSIST_MAX_DEFER_MS) {
    state.persistTimer = setTimeout(() => { state.persistTimer = null; _persistWhenIdle(); }, PERSIST_GESTURE_RETRY_MS);
    return;
  }
  _persistDeferredSince = 0;
  _persistDraft();
}

/** Run a pending autosave now (tab hidden / page leaving). */
function _flushPendingPersist() {
  if (!state.persistTimer) return;
  clearTimeout(state.persistTimer);
  state.persistTimer = null;
  _persistDeferredSince = 0;
  _persistDraft();
}

if (typeof document !== 'undefined') {
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') _flushPendingPersist();
  });
  window.addEventListener?.('pagehide', _flushPendingPersist);
}

function _buildDraftPayload() {
  return _serializeEditorDocument(state);
}

function _serializationSnapshot(source, canvasProxy) {
  const groups = (source.layerGroups || []).map(group => ({
    ...group,
    masks: (group.masks || []).map(mask => ({ ...mask, canvas: canvasProxy(mask.canvas) })),
    effects: (group.effects || []).map(effect => ({
      ...effect,
      mask: effect.mask ? { ...effect.mask, canvas: canvasProxy(effect.mask.canvas) } : effect.mask,
    })),
  }));
  const layers = (source.layers || []).map(layer => ({
    ...layer,
    canvas: canvasProxy(layer.canvas),
    masks: (layer.masks || []).map(mask => ({ ...mask, canvas: canvasProxy(mask.canvas) })),
    effects: (layer.effects || []).map(effect => ({
      ...effect,
      mask: effect.mask ? { ...effect.mask, canvas: canvasProxy(effect.mask.canvas) } : effect.mask,
    })),
    placed: layer.placed ? { ...layer.placed, sourceCanvas: canvasProxy(layer.placed.sourceCanvas) } : layer.placed,
  }));
  return {
    ...source,
    savedSelections: (source.savedSelections || []).map(selection => ({
      ...selection,
      canvas: canvasProxy(selection.canvas),
    })),
    layerGroups: groups,
    layers,
  };
}

// Values: data-URL string, or a Blob of data-URL text (worker path, never decoded on the main thread); null on
// failure.
async function _encodeSerializedCanvases(canvases) {
  const fallback = () => canvases.map(canvas => {
    try { return canvas?.toDataURL?.('image/png') || null; } catch { return null; }
  });
  if (!canvases.length || typeof Worker === 'undefined' || typeof OffscreenCanvas === 'undefined'
      || typeof createImageBitmap !== 'function') return fallback();
  const bitmaps = [];
  try {
    for (const canvas of canvases) bitmaps.push(canvas ? await createImageBitmap(canvas) : null);
  } catch {
    for (const bitmap of bitmaps) bitmap?.close?.();
    return fallback();
  }
  return new Promise(resolve => {
    const worker = new Worker(new URL('./serialization-worker.js', import.meta.url), { type: 'module' });
    let settled = false;
    const finish = value => {
      if (settled) return;
      settled = true;
      worker.terminate();
      resolve(value);
    };
    worker.onmessage = event => {
      const { blobs, error } = event.data || {};
      if (error || !Array.isArray(blobs)) { finish(fallback()); return; }
      finish(blobs);
    };
    worker.onerror = () => finish(fallback());
    worker.postMessage({ bitmaps, dataUrls: true }, bitmaps.filter(Boolean));
  });
}

async function _buildDraftPayloadAsync() {
  const canvases = [];
  const tokens = new Map();
  const canvasProxy = canvas => {
    if (!canvas || typeof canvas.toDataURL !== 'function') return canvas;
    let index = canvases.indexOf(canvas);
    if (index < 0) {
      index = canvases.length;
      canvases.push(canvas);
    }
    const token = `data:image/png;base64,OUTIS_CANVAS_TOKEN_${index}`;
    tokens.set(canvas, token);
    return { width: canvas.width, height: canvas.height, toDataURL: () => token };
  };
  const snapshot = _serializationSnapshot(state, canvasProxy);
  const payload = _serializeEditorDocument(snapshot);
  const encoded = await _encodeSerializedCanvases(canvases);
  return { payload, encoded };
}

/** JSON body as a Blob: small JSON text around the (possibly Blob) canvas encodings. */
function _draftBodyBlob(body, encoded) {
  const json = JSON.stringify(body);
  const parts = [];
  let last = 0;
  for (const match of json.matchAll(_CANVAS_TOKEN_RE)) {
    const value = encoded[Number(match[1])];
    if (!value) continue;
    parts.push(json.slice(last, match.index), value);
    last = match.index + match[0].length;
  }
  parts.push(json.slice(last));
  return new Blob(parts, { type: 'application/json' });
}

function _buildThumbnail() {
  return _buildThumbnailFromSource(
    state.documentRenderReady && state.documentCompositeCanvas
      ? state.documentCompositeCanvas
      : flatten(),
  );
}

function _buildThumbnailFromSource(source) {
  try {
    const scale = Math.min(1, THUMB_MAX / Math.max(source.width, source.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(source.width * scale));
    canvas.height = Math.max(1, Math.round(source.height * scale));
    canvas.getContext('2d').drawImage(source, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL('image/jpeg', 0.6);
  } catch {
    return null;
  }
}

async function _buildThumbnailAsync() {
  let source;
  try {
    source = state.documentRenderReady && state.documentCompositeCanvas
      ? state.documentCompositeCanvas
      : flatten();
  } catch {
    return null;
  }
  if (!source || typeof Worker === 'undefined' || typeof OffscreenCanvas === 'undefined'
      || typeof createImageBitmap !== 'function') {
    return _buildThumbnailFromSource(source);
  }
  let bitmap;
  try {
    bitmap = await createImageBitmap(source);
  } catch {
    return _buildThumbnailFromSource(source);
  }
  return new Promise(resolve => {
    const worker = new Worker(new URL('./thumbnail-worker.js', import.meta.url), { type: 'module' });
    let settled = false;
    const finish = value => {
      if (settled) return;
      settled = true;
      worker.terminate();
      resolve(value);
    };
    worker.onmessage = event => {
      const { blob, error } = event.data || {};
      if (error || !blob) {
        finish(_buildThumbnailFromSource(source));
        return;
      }
      const reader = new FileReader();
      reader.onload = () => finish(typeof reader.result === 'string' ? reader.result : null);
      reader.onerror = () => finish(_buildThumbnailFromSource(source));
      reader.readAsDataURL(blob);
    };
    worker.onerror = () => finish(_buildThumbnailFromSource(source));
    worker.postMessage({ bitmap, maxDim: THUMB_MAX, quality: 0.6 }, [bitmap]);
  });
}

export async function _persistDraft() {
  if (!state.editorOpen || !state.layers.length) return;
  if (state.persistInFlight) { state.persistDirty = true; _setDraftStatus('Saving…', 'saving'); return; }
  const sessionToken = state.editorSessionToken;
  const draftIdAtStart = state.draftId || null;
  const draftNameAtStart = state.draftName || 'Untitled';
  const sourceImageIdAtStart = state.imageId || null;
  const widthAtStart = state.imgWidth;
  const heightAtStart = state.imgHeight;
  const fileTargetAtStart = state.fileSaveTarget;
  const isCurrentSession = () => state.editorOpen && state.editorSessionToken === sessionToken;
  _setDraftStatus('Saving…', 'saving');
  const doSave = async () => {
    const payloadPromise = _buildDraftPayloadAsync();
    const thumbnailPromise = _buildThumbnailAsync();
    const [draft, thumbnail] = await Promise.all([payloadPromise, thumbnailPromise]);
    const payload = draft.payload;
    if (fileTargetAtStart && payload && typeof payload === 'object') payload.fileTarget = fileTargetAtStart;
    const body = {
      name: draftNameAtStart,
      source_image_id: sourceImageIdAtStart,
      width: widthAtStart,
      height: heightAtStart,
      payload,
      thumbnail,
    };
    const serializedBody = _draftBodyBlob(body, draft.encoded);
    if (serializedBody.size > _EDITOR_PROJECT_MAX_BYTES) {
      const message = 'Draft autosave paused: this layered document exceeds the 256 MB safety limit. Export or flatten a copy before closing.';
      if (isCurrentSession()) {
        if (state.persistErrorMessage !== message && uiModule) uiModule.showToast(message, 9000);
        state.persistErrorMessage = message;
        _setDraftStatus('Save paused', 'error');
      }
      return;
    }
    const doRequest = async () => {
      if (draftIdAtStart) {
        const res = await fetch(`/api/editor-drafts/${encodeURIComponent(draftIdAtStart)}`, {
          method: 'PUT', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: serializedBody,
        });
        if (res.status === 404) {
          return fetch('/api/editor-drafts', {
            method: 'POST', credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: serializedBody,
          }).then(async created => {
            await throwIfNotOk(created, 'Server error');
            return created.json();
          });
        }
        await throwIfNotOk(res, 'Server error');
        return res.json();
      }
      const res = await fetch('/api/editor-drafts', {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: serializedBody,
      });
      await throwIfNotOk(res, 'Server error');
      return res.json();
    };
    return doRequest();
  };
  const savePromise = doSave();
  state.persistInFlight = savePromise
    .catch((e) => {
      console.warn('[ge] draft save failed', e);
      if (!isCurrentSession()) return;
      const message = e?.status === 413
        ? 'Draft autosave paused: the document exceeds the configured storage limit.'
        : `Draft autosave failed: ${e?.message || 'server error'}`;
      if (state.persistErrorMessage !== message && uiModule) uiModule.showToast(message, 7000);
      state.persistErrorMessage = message;
      _setDraftStatus('Save failed', 'error');
    })
    .then((out) => {
      if (isCurrentSession()) state.persistInFlight = null;
      if (!isCurrentSession()) return;
      if (out && out.id) {
        state.draftId = out.id;
        _writeActiveEditorSession();
      }
      state.persistErrorMessage = null;
      if (!state.persistErrorMessage) _setDraftStatus('Saved', 'saved');
      if (state.persistDirty) {
        state.persistDirty = false;
        _schedulePersist({ anchor: true });
      }
    });
  return state.persistInFlight;
}

export async function _loadDraftById(draftId) {
  if (!draftId) return null;
  try {
    const res = await fetch(`/api/editor-drafts/${encodeURIComponent(draftId)}`, {
      credentials: 'same-origin',
    });
    if (!res.ok) return null;
    const out = await res.json();
    if (!out || !out.payload || !Array.isArray(out.payload.layers)) return null;
    return out;
  } catch (_) {
    return null;
  }
}

export async function _findDraftForImage(imageId) {
  if (!imageId) return null;
  try {
    const res = await fetch('/api/editor-drafts', { credentials: 'same-origin' });
    if (!res.ok) return null;
    const out = await res.json();
    const match = (out.drafts || []).find(d => d.source_image_id === imageId);
    if (!match) return null;
    return _loadDraftById(match.id);
  } catch (_) {
    return null;
  }
}

export async function _clearDraftServer(draftId) {
  if (!draftId) return;
  try {
    await fetch(`/api/editor-drafts/${encodeURIComponent(draftId)}`, {
      method: 'DELETE', credentials: 'same-origin',
    });
  } catch (_) { /* best-effort */ }
}

export async function _restoreDraft(draft) {
  const rawData = draft.payload && typeof draft.payload === 'object' ? draft.payload : draft;
  const prepared = _prepareEditorDocument(rawData);
  const data = prepared.document;
  const restoreWarnings = [...prepared.warnings];
  const records = Array.isArray(data.layers) ? data.layers : [];
  _initCanvasFromDims(data.imgWidth, data.imgHeight);
  state.layers = [];
  state.layerOffsets.clear();
  Object.assign(state, _normalizeEditorView(data.view, {
    rulersVisible: state.rulersVisible,
    gridVisible: state.gridVisible,
    gridSize: state.gridSize,
    snapEnabled: state.snapEnabled,
    snapToGrid: state.snapToGrid,
    guides: { vertical: [], horizontal: [] },
  }));

  const decodeInto = (dataUrl, canvas, ctx, failure) => new Promise(resolve => {
    if (!dataUrl) { resolve(null); return; }
    const img = new Image();
    img.onload = () => {
      try {
        if (!state.editorOpen) { resolve(null); return; }
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(img, 0, 0);
        resolve(null);
      } catch {
        resolve(failure);
      }
    };
    img.onerror = () => resolve(failure);
    img.src = dataUrl;
  });

  const decodes = [];
  const missingPlacedPreviewIds = new Set();
  for (const s of records) {
    const layer = createLayer(s.name || 'Layer', s.canvasW || state.imgWidth, s.canvasH || state.imgHeight);
    const generatedId = layer.id;
    layer.id = s.id || generatedId;
    if (generatedId !== layer.id) state.layerOffsets.delete(generatedId);
    layer.visible = s.visible !== false;
    layer.opacity = typeof s.opacity === 'number' ? s.opacity : 1;
    layer.locked = !!s.locked;
    layer.locks = _normalizeLayerLocks(s.locks);
    layer.clipped = !!s.clipped;
    layer.isBase = !!s.isBase;
    layer.blendMode = s.blendMode || 'source-over';
    layer.kind = s.kind || 'raster';
    layer.text = layer.kind === 'text' ? _normalizeTextData(s.text) : null;
    layer.shape = layer.kind === 'shape' ? _normalizeShapeData(s.shape) : null;
    layer.adjustment = layer.kind === 'adjustment' ? _normalizeAdjustmentData(s.adjustment) : null;
    layer.effects = Array.isArray(s.effects) ? s.effects.map(effect => {
      const normalized = _normalizeEffect(effect);
      const savedMask = effect?.mask;
      if (!savedMask?.imageData) return normalized;
      const canvas = document.createElement('canvas');
      canvas.width = savedMask.canvasW || layer.canvas.width;
      canvas.height = savedMask.canvasH || layer.canvas.height;
      const ctx = canvas.getContext('2d');
      try { ctx.putImageData(savedMask.imageData, 0, 0); } catch {}
      normalized.mask = {
        id: savedMask.id || `effect-mask-${state.nextLayerId++}`,
        name: savedMask.name || 'Effect Mask',
        visible: savedMask.visible !== false,
        canvas,
        ctx,
        canvasW: canvas.width,
        canvasH: canvas.height,
      };
      return normalized;
    }) : [];
    for (const effect of layer.effects) {
      const savedMask = effect.mask;
      if (!savedMask?.dataUrl || savedMask.canvas) continue;
      const canvas = document.createElement('canvas');
      canvas.width = savedMask.canvasW || layer.canvas.width;
      canvas.height = savedMask.canvasH || layer.canvas.height;
      const ctx = canvas.getContext('2d');
      effect.mask = {
        id: savedMask.id || `effect-mask-${state.nextLayerId++}`,
        name: savedMask.name || 'Effect Mask',
        visible: savedMask.visible !== false,
        canvas,
        ctx,
        canvasW: canvas.width,
        canvasH: canvas.height,
      };
      decodes.push(decodeInto(savedMask.dataUrl, canvas, ctx, {
        type: 'effect-mask', layerId: layer.id, id: effect.mask.id,
        message: `${layer.name} / ${effect.name || 'Effect'} mask was skipped because its image could not be decoded.`,
      }));
    }
    layer.placed = null;
    if (layer.kind === 'placed' && s.placed) {
      const sourceCanvas = document.createElement('canvas');
      sourceCanvas.width = s.placed.sourceWidth;
      sourceCanvas.height = s.placed.sourceHeight;
      layer.placed = {
        sourceCanvas,
        sourceWidth: s.placed.sourceWidth,
        sourceHeight: s.placed.sourceHeight,
        sourceName: s.placed.sourceName || 'Placed image',
        matrix: [...s.placed.matrix],
      };
      decodes.push(decodeInto(
        s.placed.sourceDataUrl,
        sourceCanvas,
        sourceCanvas.getContext('2d'),
        {
          type: 'placed-source', id: layer.id,
          message: `${layer.name} had a corrupt placed source and was recovered from its preview.`,
        },
      ));
    }
    layer.adjustments = _cloneDocumentValue(s.adjustments, layer.adjustments);
    layer.adjLayers = _cloneDocumentValue(s.adjLayers, []);
    layer.masks = [];
    for (const ms of Array.isArray(s.masks) ? s.masks : []) {
      const canvas = document.createElement('canvas');
      canvas.width = ms.canvasW || state.imgWidth;
      canvas.height = ms.canvasH || state.imgHeight;
      const ctx = canvas.getContext('2d');
      const mask = {
        id: ms.id || `mask-${state.nextLayerId++}`,
        name: ms.name || 'Mask',
        visible: ms.visible !== false,
        mode: ms.mode || 'selection',
        space: ms.space || (ms.mode === 'layer' ? 'layer' : 'document'),
        linked: ms.mode === 'layer' ? ms.linked !== false : true,
        offset: { x: Number(ms.offset?.x) || 0, y: Number(ms.offset?.y) || 0 },
        canvas,
        ctx,
      };
      layer.masks.push(mask);
      decodes.push(decodeInto(ms.dataUrl, canvas, ctx, {
        type: 'mask', layerId: layer.id, id: mask.id,
        message: `${layer.name} / ${mask.name} was skipped because its image could not be decoded.`,
      }));
    }
    layer.activeMaskId = s.activeMaskId && layer.masks.some(m => m.id === s.activeMaskId)
      ? s.activeMaskId
      : null;
    state.layers.push(layer);
    state.layerOffsets.set(layer.id, { ...(s.offset || { x: 0, y: 0 }) });
    if (layer.kind === 'placed' && !s.dataUrl) missingPlacedPreviewIds.add(layer.id);
    decodes.push(decodeInto(s.dataUrl, layer.canvas, layer.ctx, {
      type: ['text', 'shape'].includes(layer.kind) ? `${layer.kind}-preview` : (layer.kind === 'placed' ? 'placed-preview' : 'layer'), id: layer.id,
      message: ['text', 'shape'].includes(layer.kind)
        ? `${layer.name} preview was rebuilt from its editable ${layer.kind} data.`
        : `${layer.name} was skipped because its image could not be decoded.`,
    }));
  }

  const restoredGroups = (data.groups || []).map(source => {
    const group = {
      ...source,
      effects: Array.isArray(source.effects) ? source.effects.map(effect => _normalizeEffect(effect)) : [],
      masks: [],
    };
    for (const savedMask of source.masks || []) {
      const canvas = document.createElement('canvas');
      canvas.width = savedMask.canvasW || state.imgWidth;
      canvas.height = savedMask.canvasH || state.imgHeight;
      const ctx = canvas.getContext('2d');
      const mask = {
        id: savedMask.id || `mask-${state.nextLayerId++}`,
        name: savedMask.name || 'Group Mask',
        visible: savedMask.visible !== false,
        mode: 'group',
        space: 'document',
        canvas,
        ctx,
      };
      group.masks.push(mask);
      decodes.push(decodeInto(savedMask.dataUrl, canvas, ctx, {
        type: 'group-mask', groupId: group.id, id: mask.id,
        message: `${group.name} / ${mask.name} was skipped because its image could not be decoded.`,
      }));
    }
    group.activeMaskId = group.masks.some(mask => mask.id === source.activeMaskId) ? source.activeMaskId : null;
    return group;
  });

  state.savedSelections = (data.savedSelections || []).map(source => {
    const canvas = document.createElement('canvas');
    canvas.width = source.canvasW || state.imgWidth;
    canvas.height = source.canvasH || state.imgHeight;
    const selection = { id: source.id, name: source.name || 'Selection', canvas };
    decodes.push(decodeInto(source.dataUrl, canvas, canvas.getContext('2d'), {
      type: 'saved-selection', id: source.id,
      message: `${selection.name} was skipped because its saved selection could not be decoded.`,
    }));
    return selection;
  });
  state.lastSelection = null;
  state.nextSavedSelectionId = Math.max(1, ...state.savedSelections.map(selection => {
    const match = String(selection.id || '').match(/(\d+)$/);
    return match ? Number(match[1]) + 1 : 1;
  }));

  const decodeFailures = (await Promise.all(decodes)).filter(Boolean);
  const failedLayerIds = new Set(decodeFailures.filter(item => item.type === 'layer').map(item => item.id));
  const failedPlacedSourceIds = new Set(decodeFailures.filter(item => item.type === 'placed-source').map(item => item.id));
  const failedPlacedPreviewIds = new Set(decodeFailures.filter(item => item.type === 'placed-preview').map(item => item.id));
  for (const layer of state.layers) {
    if (layer.kind !== 'placed') continue;
    if (failedPlacedSourceIds.has(layer.id)) {
      layer.kind = 'raster';
      layer.placed = null;
      if (failedPlacedPreviewIds.has(layer.id) || missingPlacedPreviewIds.has(layer.id)) failedLayerIds.add(layer.id);
      continue;
    }
    if (!missingPlacedPreviewIds.has(layer.id)) continue;
    const rendered = _renderPlacedLayer(layer);
    if (rendered) state.layerOffsets.set(layer.id, rendered.offset);
  }
  const failedMaskIds = new Set(decodeFailures.filter(item => item.type === 'mask').map(item => item.id));
  if (failedLayerIds.size) {
    state.layers = state.layers.filter(layer => {
      if (!failedLayerIds.has(layer.id)) return true;
      state.layerOffsets.delete(layer.id);
      return false;
    });
  }
  for (const layer of state.layers) {
    if (failedMaskIds.size) layer.masks = (layer.masks || []).filter(mask => !failedMaskIds.has(mask.id));
    if (!layer.masks.some(mask => mask.id === layer.activeMaskId)) layer.activeMaskId = null;
  }
  const failedGroupMaskIds = new Set(decodeFailures.filter(item => item.type === 'group-mask').map(item => item.id));
  for (const group of restoredGroups) {
    if (failedGroupMaskIds.size) group.masks = group.masks.filter(mask => !failedGroupMaskIds.has(mask.id));
    if (!group.masks.some(mask => mask.id === group.activeMaskId)) group.activeMaskId = null;
  }
  const failedSelectionIds = new Set(decodeFailures.filter(item => item.type === 'saved-selection').map(item => item.id));
  if (failedSelectionIds.size) {
    state.savedSelections = state.savedSelections.filter(selection => !failedSelectionIds.has(selection.id));
  }
  restoreWarnings.push(...decodeFailures.map(item => item.message));
  if (!state.layers.length) throw new Error('No recoverable layers could be decoded from this project.');

  state.nextLayerId = _nextLayerIdFromDocument(data);
  state.activeLayerId = data.activeLayerId && state.layers.some(l => l.id === data.activeLayerId)
    ? data.activeLayerId
    : state.layers[state.layers.length - 1].id;
  state.layerGroups = restoredGroups;
  state.activeGroupId = null;
  state.selectedLayerIds = [state.activeLayerId];
  state.selectionAnchorId = state.activeLayerId;
  _normalizeLayerGroups(state);
  _normalizeLayerClipping(state);
  const activeMask = _getActiveMaskLayer();
  state.maskCanvas = activeMask?.canvas || null;
  state.maskCtx = activeMask?.ctx || null;
  for (const layer of state.layers) {
    if (layer.kind === 'text' && layer.text) _renderTextLayer(layer);
    if (layer.kind === 'shape' && layer.shape) _renderShapeLayer(layer);
  }
  state.precisionGuides?.syncVisibility();
  state.renderSavedSelectionsMenu?.();
  return { warnings: restoreWarnings, migratedFrom: prepared.migratedFrom };
}

export function _showDocumentRestoreReport(report) {
  const warnings = Array.isArray(report?.warnings) ? report.warnings.filter(Boolean) : [];
  if (!warnings.length || !uiModule) return;
  const preview = warnings.slice(0, 2).join(' ');
  const remaining = warnings.length > 2 ? ` (+${warnings.length - 2} more)` : '';
  uiModule.showToast(`Opened with ${warnings.length} recovery warning${warnings.length === 1 ? '' : 's'}: ${preview}${remaining}`, 9000);
}

function _initCanvasFromDims(w, h) {
  state.imgWidth = w;
  state.imgHeight = h;
  if (state.mainCanvas) {
    state.mainCanvas.width = w;
    state.mainCanvas.height = h;
  }
  state.maskCanvas = document.createElement('canvas');
  state.maskCanvas.width = w;
  state.maskCanvas.height = h;
  state.maskCtx = state.maskCanvas.getContext('2d');
}
