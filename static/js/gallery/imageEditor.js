/**
  * Gallery Editor: layered canvas image editor.
 */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import spinnerModule from '../ui/widgets/spinner.js';
import modalManager from '../ui/window/modalManager.js';
import { state } from './editor/state.js';
import { _buildEditor } from './editor/build-editor.js';
import { _promptCanvasSize } from './editor/canvas-size-prompt.js';
import { _renderGeneration, composite } from './editor/compositor.js';
import {
  _clearActiveEditorSession,
  _findDraftForImage,
  _loadDraftById,
  _persistDraft,
  _restoreDraft,
  _schedulePersist,
  _setDraftStatus,
  _setPhotoSaveState,
  _showDocumentRestoreReport,
  _writeActiveEditorSession,
} from './editor/drafts.js';
import { downloadPNG, exportPNG, exportToGallery } from './editor/export-save.js';
import { _activeFilterPrompt } from './editor/filter-commands.js';
import {
  _closeAdjPopup,
  _closeFxMenu,
  _renderLayerPanel,
  createLayer,
} from './editor/layer-model.js';
import { _closeHistoryPanel } from './editor/history-snapshots.js';
import { _cancelSamQuery, _samAbortController, _stopSelectionAnimation } from './editor/selection-ops.js';
import { _cancelShapeDraft, _shapeDraft } from './editor/text-shape-controls.js';
import {
  _cancelCrop,
  _cancelTransform,
  _gradientTool,
  _lassoTool,
  _marqueeTool,
  _penTool,
  _rasterizePromptPending,
  _strokeTool,
} from './editor/tool-controllers.js';
import { _fitZoom } from './editor/viewport.js';
export { downloadPNG, exportPNG, exportToGallery };

function _galleryEditMounted() {
  return !!document.querySelector('#gallery-editor-container > .ge-editor-body');
}

if (!window.__galleryEditEscHardGuardInstalled) {
  window.__galleryEditEscHardGuardInstalled = true;
  window.addEventListener('keydown', (e) => {
    if (_activeFilterPrompt) {
      _activeFilterPrompt.handleKey(e);
      return;
    }
    if (_rasterizePromptPending && (e.key === 'Escape' || e.key === 'Enter')) {
      e.preventDefault();
      e.stopImmediatePropagation();
      const target = e.key === 'Escape' ? 'styled-confirm-cancel'
        : (e.target?.id === 'styled-confirm-cancel' ? 'styled-confirm-cancel' : 'styled-confirm-ok');
      document.getElementById(target)?.click();
      return;
    }
    if (e.target?.closest?.('#styled-confirm-overlay')) return;
    if (state.editorOpen && state.tool === 'pen' && !e.target?.closest?.('input, textarea, select, [contenteditable="true"]') && _penTool.key(e)) return;
    const isSamCancel = !!_samAbortController
      && (e.key === 'Escape' || ((e.ctrlKey || e.metaKey) && String(e.key || '').toLowerCase() === 'c'));
    if (isSamCancel) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      _cancelSamQuery();
      return;
    }
    if (e.key !== 'Escape') return;
    // Quick Edit owns Escape while expanded.
    const quickEdit = e.target?.closest?.('#ge-ai-command');
    if (quickEdit && !quickEdit.classList.contains('ge-ai-command-collapsed')) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      quickEdit.dispatchEvent(new CustomEvent('ge-ai-command-close'));
      return;
    }
    const renameInput = e.target?.closest?.('.ge-layer-name-input');
    if (renameInput) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      renameInput.dataset.cancelRename = 'true';
      renameInput.blur();
      return;
    }
    const sizePrompt = e.target?.closest?.('#ge-canvas-size-overlay');
    if (sizePrompt) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      sizePrompt._cancelCanvasSize?.();
      return;
    }
    // Capture phase: beat Gallery Escape guard.
    if (state.transformActive) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      _cancelTransform();
      return;
    }
    if (state.cropRect || state.cropping || state.cropMoving) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      _cancelCrop('escape');
      return;
    }
    if (state.marqueeActive || state.selectionMoving) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      _marqueeTool.cancel('escape');
      return;
    }
    if (state.lassoActive || state.lassoPoints.length) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      _lassoTool.cancel();
      return;
    }
    if (state.gradientActive) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      _gradientTool.cancel();
      return;
    }
    if (state.drawing) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      _strokeTool.cancel();
      return;
    }
    if (_shapeDraft) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      _cancelShapeDraft();
      return;
    }
    if (window.__galleryEditLive || _galleryEditMounted()) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
    }
  }, true);
}

function _mountEditorLoading(label, dims) {
  if (!state.container) return;
  const area = state.container.querySelector('.ge-canvas-area');
  _unmountEditorLoading();
  const el = document.createElement('div');
  el.className = 'ge-loading-overlay ge-loading-overlay-full';
  let placeholder = null;
  if (dims && dims.w > 0 && dims.h > 0 && area) {
    placeholder = document.createElement('div');
    placeholder.className = 'ge-canvas-placeholder';
    const areaRect = area.getBoundingClientRect();
    const maxW = Math.max(0, areaRect.width - 32);
    const maxH = Math.max(0, areaRect.height - 32);
    const ratio = dims.w / dims.h;
    let w = maxW;
    let h = w / ratio;
    if (h > maxH) { h = maxH; w = h * ratio; }
    placeholder.style.width = w + 'px';
    placeholder.style.height = h + 'px';
    el.appendChild(placeholder);
  }
  const inner = document.createElement('div');
  inner.className = 'ge-loading-inner';
  inner.innerHTML = `<span class="ge-loading-text">${label || 'Loading…'}</span>`;
  el.appendChild(inner);
  const _mountTarget = state.container.querySelector('.ge-editor-body') || state.container;
  _mountTarget.appendChild(el);
  try {
    const sp = spinnerModule.create('', 'clean', 'whirlpool');
    inner.insertBefore(sp.createElement(), inner.firstChild);
    sp.start();
    el._spinner = sp;
  } catch {}
  el._placeholder = placeholder;
  state.editorLoadingEl = el;
}
function _unmountEditorLoading() {
  if (!state.editorLoadingEl) return;
  try { state.editorLoadingEl._spinner?.destroy(); } catch {}
  try { state.editorLoadingEl._placeholder?.remove(); } catch {}
  try { state.editorLoadingEl.remove(); } catch {}
  state.editorLoadingEl = null;
}
function _cleanFileTarget(target) {
  if (!target || typeof target !== 'object') return null;
  const url = String(target.url || '');
  if (!url.startsWith('/api/projects/')) return null;
  return {
    url,
    label: String(target.label || ''),
    ext: String(target.ext || '').toLowerCase(),
    projectId: String(target.projectId || ''),
    path: String(target.path || ''),
  };
}
export function openEditorForFile(imageUrl, displayName, target) {
  return openEditor(imageUrl, null, null, displayName, null, target);
}

export function openEditor(imageUrl, imageId, presetSize, displayName, draftId, fileTarget) {
  _activeFilterPrompt?.cancel();
  state.fileSaveTarget = _cleanFileTarget(fileTarget);
  _setEditTabLabel(displayName || (presetSize ? 'New canvas' : 'Untitled'));
  state.imageId = imageId || null;
  try {
    const m = (imageUrl || '').match(/\.([a-z0-9]{2,5})(?:\?|$)/i);
    state.originalExt = m ? m[1].toLowerCase() : 'png';
  } catch { state.originalExt = 'png'; }
  state.draftId = draftId || null;
  state.imageUrl = imageUrl || null;
  state.draftName = displayName || (presetSize ? `New ${presetSize.w}×${presetSize.h}` : 'Untitled');
  state.editorSessionToken += 1;
  state.editorOpen = true;
  const session = state.editorSessionToken;
  const stale = () => !state.editorOpen || state.editorSessionToken !== session;
  _writeActiveEditorSession();
  state.layers = [];
  state.selectedLayerIds = [];
  state.selectionAnchorId = null;
  state.layerGroups = [];
  state.activeGroupId = null;
  state.undoStack = [];
  state.redoStack = [];
  state.layerOffsets.clear();
  state.nextLayerId = 1;
  state.tool = 'move';
  state.gradientActive = false;
  state.gradientStops = [];
  state.compareBaselineCanvas = null;
  state.compareActive = false;
  state.transformActive = false;
  state.transformTarget = null;
  state.transformLayer = null;
  state.transformSelectionCanvas = null;
  state.transformLayers = [];
  state.transformItems = [];
  state.transformSelectionBounds = null;
  state.transformBounds = null;
  state.transformCenter = null;
  state.panX = 0;
  state.panY = 0;
  state.spacePanActive = false;
  state.navigationPanning = false;
  state.guides = { vertical: [], horizontal: [] };
  state.cropRect = null;
  state.lassoPoints = [];
  state.lassoActive = false;
  state.marqueeActive = false;
  state.marqueeStart = null;
  state.marqueeRect = null;
  state.wandMask = null;
  state.wandLayerId = null;
  state.wandMaskSpace = 'layer';
  state.selectionSource = null;
  state.wandLastSeed = null;
  state.quickMaskActive = false;
  state.savedSelections = [];
  state.lastSelection = null;
  state.selectionMoving = false;
  state.selectionMoveStart = null;
  state.selectionMoveOrigin = null;
  state.selectionBoundaryCache = null;
  _stopSelectionAnimation();
  window.__galleryEditLive = true;
  if (state.persistTimer) { clearTimeout(state.persistTimer); state.persistTimer = null; }
  state.persistDirty = false;
  state.persistErrorMessage = null;
  state.persistInFlight = null;
  state.photoSaveState = 'clean';
  state.draftState = 'saved';
  state.draftErrorText = '';

  state.container = document.getElementById('gallery-editor-container');
  if (!state.container) {
    console.error('[openEditor] #gallery-editor-container not found in DOM — editor cannot open');
    if (uiModule) uiModule.showError('Editor container missing');
    return;
  }
  state.container.style.display = 'flex';

  try {
    _buildEditor(state.container);
  } catch (e) {
    console.error('[openEditor] _buildEditor threw:', e);
    if (uiModule) uiModule.showError('Editor failed to build: ' + (e?.message || 'unknown'));
    return;
  }
  _watchEditorWidth(state.container);

  function _initCanvas(w, h) {
    state.imgWidth = w;
    state.imgHeight = h;
    state.mainCanvas.width = w;
    state.mainCanvas.height = h;
    state.maskCanvas = document.createElement('canvas');
    state.maskCanvas.width = w;
    state.maskCanvas.height = h;
    state.maskCtx = state.maskCanvas.getContext('2d');
  }

  if (!imageUrl && draftId) {
    _mountEditorLoading('Loading draft…', presetSize || null);
    return _loadDraftById(draftId)
      .then(d => {
        if (stale()) return;
        if (!d) {
          _unmountEditorLoading();
          if (uiModule) uiModule.showToast('Draft not found');
          _closeFailedLoad();
          return;
        }
        state.draftId = d.id;
        state.draftName = d.name || 'Untitled';
        if (!state.fileSaveTarget) state.fileSaveTarget = _cleanFileTarget(d.payload?.fileTarget);
        _writeActiveEditorSession();
        _setEditTabLabel(state.draftName);
        state.imageId = d.source_image_id || null;
        return _restoreDraft(d).then(report => {
          if (stale()) return;
          composite();
          _renderLayerPanel();
          _fitZoom();
          _setDraftStatus('Saved', 'saved');
          _setPhotoSaveState('dirty');
          const sizeLabel = document.getElementById('ge-canvas-size');
          if (sizeLabel) sizeLabel.textContent = `${state.imgWidth}×${state.imgHeight}`;
          _unmountEditorLoading();
          if (uiModule) uiModule.showToast('Resumed draft');
          _showDocumentRestoreReport(report);
        });
      })
      .catch(err => {
        if (stale()) return;
        _unmountEditorLoading();
        console.warn('[ge] draft load failed', err);
        if (uiModule) uiModule.showToast(`Failed to load draft: ${err?.message || 'invalid project data'}`, 7000);
        _closeFailedLoad();
      });
  }

  if (!imageUrl) {
    const _finishBlank = (w, h) => {
      _initCanvas(w, h);
      const bgLayer = createLayer('Background', w, h);
      bgLayer.ctx.fillStyle = '#ffffff';
      bgLayer.ctx.fillRect(0, 0, w, h);
      const editLayer = createLayer('Edit', w, h);
      state.layers.push(bgLayer);
      state.layers.push(editLayer);
      state.activeLayerId = editLayer.id;
      _writeActiveEditorSession();
      composite();
      _renderLayerPanel();
      _fitZoom();
      _schedulePersist({ anchor: true });
    };
    if (presetSize && presetSize.w > 0 && presetSize.h > 0) {
      _finishBlank(presetSize.w, presetSize.h);
      return;
    }
    return _promptCanvasSize().then(size => {
      if (!size) {
        _closeFailedLoad();
        return;
      }
      _finishBlank(size.w, size.h);
    });
  }

  _mountEditorLoading('Looking up draft…');
  _findDraftForImage(imageId).then(_draft => {
    if (stale()) return;
    if (!_draft) return null;
    state.draftId = _draft.id;
    state.draftName = _draft.name || displayName || 'Untitled';
    _writeActiveEditorSession();
    const innerLabel = state.editorLoadingEl?.querySelector('.ge-loading-text');
    if (innerLabel) innerLabel.textContent = 'Resuming draft…';
    return _restoreDraft(_draft).then(report => {
      if (stale()) return null;
      if (state.layers.length === 0) {
        console.warn('[openEditor] draft restored but produced 0 layers — falling back to source image');
        return null;
      }
      composite();
      _renderLayerPanel();
      _fitZoom();
      _setDraftStatus('Saved', 'saved');
      _setPhotoSaveState('dirty');
      const sizeLabel = document.getElementById('ge-canvas-size');
      if (sizeLabel) sizeLabel.textContent = `${state.imgWidth}×${state.imgHeight}`;
      _unmountEditorLoading();
      if (uiModule) uiModule.showToast('Resumed previous edit');
      _showDocumentRestoreReport(report);
      return 'restored';
    });
  }).then(restored => {
    if (stale()) return;
    if (restored) return;
    _loadSourceImage();
  }).catch(err => {
    if (stale()) return;
    _unmountEditorLoading();
    console.warn('[openEditor] draft lookup failed', err);
    _loadSourceImage();
  });
  function _loadSourceImage() {

  if (!state.editorLoadingEl) _mountEditorLoading('Loading…');
  else {
    const inner = state.editorLoadingEl.querySelector('.ge-loading-text');
    if (inner) inner.textContent = 'Loading…';
  }
  const _removeLoading = () => _unmountEditorLoading();

  const img = new Image();
  img.crossOrigin = 'anonymous';
  img.onload = () => {
    if (stale()) return;
    _initCanvas(img.naturalWidth, img.naturalHeight);
    const photoLayer = createLayer('Photo', state.imgWidth, state.imgHeight);
    photoLayer.ctx.drawImage(img, 0, 0);
    photoLayer.isBase = true;
    state.layers.push(photoLayer);
    state.activeLayerId = photoLayer.id;
    composite();
    _renderLayerPanel();
    _fitZoom();
    _removeLoading();
    _schedulePersist({ anchor: true });
  };
  img.onerror = (e) => {
    if (stale()) return;
    console.error('[_loadSourceImage] onerror — failed to load', imageUrl, e);
    _removeLoading();
    if (uiModule) uiModule.showToast('Failed to load image');
    _closeFailedLoad();
  };
  img.src = imageUrl;
  }
}

function _closeFailedLoad() {
  state.layers = [];  // half-restored layers must not be saved over the draft
  closeEditor({ force: true });
  window.dispatchEvent(new CustomEvent('gallery-editor-setup-cancelled'));
}

function _setEditTabLabel(name) {
  const tab = document.getElementById('gallery-editor-tab');
  if (!tab) return;
  const labelEl = tab.querySelector('.gallery-tab-label') || tab;
  if (!name) {
    labelEl.textContent = 'Edit';
    tab.classList.remove('has-edit');
    tab.removeAttribute('title');
    return;
  }
  const trimmed = name.length > 24 ? name.slice(0, 22) + '…' : name;
  labelEl.textContent = `Edit: ${trimmed}`;
  tab.title = `Edit: ${name}`;
  tab.classList.add('has-edit');
}

export function closeEditor(options = {}) {
  _penTool.cancel();
  const force = options === true || options.force === true;
  const editorMounted = _galleryEditMounted();
  if ((state.editorOpen || editorMounted) && !force && !window.__galleryAllowCloseEditor) {
    try { uiModule.showToast('Close the edit tab first'); } catch {}
    return false;
  }
  _activeFilterPrompt?.cancel();
  if (state.textEditor?.isOpen()) state.textEditor.close(true);
  if (state.persistTimer) { clearTimeout(state.persistTimer); state.persistTimer = null; }
  if (state.layers.length) {
    try { _persistDraft(); } catch {}
  }
  state.editorSessionToken += 1;
  _setEditTabLabel(null);
  _clearActiveEditorSession();
  _unmountEditorLoading();
  state.editorOpen = false;
  state.renderSavedSelectionsMenu = null;
  _stopSelectionAnimation();
  if (state.selectionNudgeTimer) clearTimeout(state.selectionNudgeTimer);
  state.selectionNudgeTimer = null;
  state.selectionNudgeHistorySaved = false;
  state.precisionGuides = null;
  state.editorDocAbort?.abort();
  state.editorDocAbort = null;
  while (state.editorDocClickHandlers.length) {
    const h = state.editorDocClickHandlers.pop();
    try { document.removeEventListener('click', h); } catch {}
  }
  if (state.cursorEl) { state.cursorEl.remove(); state.cursorEl = null; }
  try { _closeFxMenu(); } catch {}
  try { _closeAdjPopup(); } catch {}
  try { _closeHistoryPanel(); } catch {}
  try {
    const dock = document.getElementById('ge-fx-dock');
    if (dock) dock.remove();
  } catch {}
  try {
    document.querySelectorAll('.ge-inpaint-popup, .ge-fx-popup, .ge-adj-popup').forEach(el => {
      el._escUnreg?.();
      if (el._modalId) {
        try { modalManager.unregister(el._modalId); } catch {}
      }
      el.remove();
    });
  } catch {}
  try {
    document.querySelectorAll('body > #ge-save-menu').forEach(el => el.remove());
  } catch {}
  try {
    const dock = document.getElementById('minimized-dock');
    if (dock) {
      dock.querySelectorAll('[data-modal-id^="ge-fx-popup-"], [data-modal-id="ge-history-panel-min"]').forEach(c => {
        const mid = c.dataset.modalId;
        try { modalManager.unregister(mid); } catch {}
        c.remove();
      });
    }
  } catch {}
  if (state.container) {
    state.container.style.display = 'none';
    state.container.innerHTML = '';
  }
  state.layers = [];
  state.selectedLayerIds = [];
  state.selectionAnchorId = null;
  state.layerGroups = [];
  state.activeGroupId = null;
  state.undoStack = [];
  state.redoStack = [];
  state.historyBase = null;
  state.layerOffsets.clear();
  state.mainCanvas = null;
  state.mainCtx = null;
  state.selectionOverlay = null;
  state.selectionOverlayCtx = null;
  state.guidesOverlay = null;
  state.quickMaskActive = false;
  state.documentCompositeCanvas = null;
  state.documentRenderReady = false;
  _renderGeneration.invalidate();
  state.asyncCompositeQueued = false;
  state.asyncCompositeInFlight = null;
  state.groupCompositeCanvas = null;
  state.groupCompositeCanvases = new Map();
  state.clippingCompositeCanvas = null;
  state.transformActive = false;
  state.transformTarget = null;
  state.transformLayer = null;
  state.transformSelectionCanvas = null;
  state.transformLayers = [];
  state.transformItems = [];
  state.transformSelectionBounds = null;
  state.transformBounds = null;
  state.transformCenter = null;
  state.maskCanvas = null;
  state.maskCtx = null;
  state.imageId = null;
  state.imageUrl = null;
  state.gradientActive = false;
  state.gradientStops = [];
  state.compareBaselineCanvas = null;
  state.compareActive = false;
  state.narrowObserver?.disconnect();
  state.narrowObserver = null;
  state.container?.classList.remove('ge-too-narrow');
  state.container = null;
  window.__galleryEditLive = false;
  return true;
}

const GE_MIN_CANVAS_PX = 160;
function _watchEditorWidth(container) {
  state.narrowObserver?.disconnect();
  if (!container || typeof ResizeObserver !== 'function') return;
  const check = () => {
    const area = container.querySelector('.ge-canvas-area');
    const narrow = !!area && area.clientWidth > 0 && area.clientWidth < GE_MIN_CANVAS_PX;
    if (container.classList.contains('ge-too-narrow') === narrow) return;
    container.classList.toggle('ge-too-narrow', narrow);
    if (!narrow && state.zoomViewMode === 'fit') { try { _fitZoom(); } catch (_) {} }
  };
  state.narrowObserver = new ResizeObserver(check);
  state.narrowObserver.observe(container);
  check();
}

export function isEditorOpen() {
  return state.editorOpen;
}

/** Open edit with changes not saved to the Gallery. */
export function hasUnsavedEdits() {
  return !!state.editorOpen && (state.photoSaveState === 'dirty' || state.photoSaveState === 'error');
}

const galleryEditorModule = {
  openEditor,
  openEditorForFile,
  closeEditor,
  isEditorOpen,
  hasUnsavedEdits,
  exportPNG,
  exportToGallery,
  downloadPNG,
};

export default galleryEditorModule;
