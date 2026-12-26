/** Export, Save to Gallery, download, project save / load, file-target save. */
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import spinnerModule from '../../ui/widgets/spinner.js';
import { attachColorPicker } from '../../ui/theme/colorPicker.js?v=20261027b9';
import { state } from './state.js';
import { EDITOR_PROJECT_MAX_BYTES as _EDITOR_PROJECT_MAX_BYTES, normalizeEditorView as _normalizeEditorView, serializeEditorDocument as _serializeEditorDocument } from './document-codec.js';
import { encodeExportCanvas as _encodeExportCanvas, openExportDialog as _openExportDialog } from './export-dialog.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { throwIfNotOk } from '../../ui/boot/http.js';
import { fmtBytes } from '../../ui/widgets/fmtBytes.js';
import { API_BASE } from './build-editor.js';
import { composite } from './compositor.js';
import {
  _clearDraftServer,
  _renderSaveStatus,
  _restoreDraft,
  _setPhotoSaveState,
  _showDocumentRestoreReport,
} from './drafts.js';
import { _restoreState, _snapshotState } from './history-snapshots.js';
import { _renderLayerPanel, flatten } from './layer-model.js';
import { _fitZoom } from './viewport.js';

export function exportPNG() {
  return flatten().toDataURL('image/png');
}

export function _flashSaveButtonOk() {
  const btn = document.getElementById('ge-save-menu-btn');
  if (!btn) return;
  const origHTML = btn.innerHTML;
  const origBg = btn.style.background;
  btn.style.background = '#3aa75a';
  btn.style.color = '#fff';
  btn.innerHTML = svgIcon('check', { size: 14, attrs: 'style="vertical-align:-3px;margin-right:4px;"' }) + 'Saved';
  setTimeout(() => {
    btn.style.background = origBg;
    btn.style.color = '';
    btn.innerHTML = origHTML;
    _renderSaveStatus();  // Edit during flash wins
  }, 1800);
}

export function _saveButtonBusy(label) {
  const btn = document.getElementById('ge-save-menu-btn');
  if (!btn) return () => {};
  const origHTML = btn.innerHTML;
  const origWidth = btn.offsetWidth;
  btn.disabled = true;
  btn.style.minWidth = origWidth + 'px';
  btn.innerHTML = '';
  let sp = null;
  try {
    sp = spinnerModule.create('', 'clean', 'whirlpool');
    btn.appendChild(sp.createElement());
    const txt = document.createElement('span');
    txt.className = 'ge-btn-busy-label';
    txt.textContent = label || 'Saving…';
    btn.appendChild(txt);
    sp.start();
  } catch { btn.textContent = label || 'Saving…'; }
  return () => {
    try { sp && sp.stop && sp.stop(); } catch {}
    btn.disabled = false;
    btn.innerHTML = origHTML;
    btn.style.minWidth = '';
    _renderSaveStatus();
  };
}

function _defaultExportName() {
  return String(state.draftName || 'edited-image')
    .replace(/×/g, 'x')
    .replace(/\.[^.]+$/, '')
    .replace(/[^a-z0-9 _-]+/gi, '')
    .replace(/\s+/g, '-')
    .trim() || 'edited-image';
}

export async function exportToGallery() {
  let blob = null;
  let savedOk = false;
  const t0 = performance.now();
  const flat = flatten();
  const settings = await _openExportDialog({
    sourceCanvas: flat,
    defaultName: _defaultExportName(),
    title: 'Save Copy',
    submitLabel: 'Save Copy',
    attachColorPicker,
    returnFocus: document.getElementById('ge-save-menu-btn'),
  });
  if (!settings) return;
  const endBusy = _saveButtonBusy('Saving copy…');
  try {
    const encoded = await _encodeExportCanvas(flat, settings);
    blob = encoded.blob;
    const formData = new FormData();
    formData.append('file', blob, `${settings.filename}.${encoded.extension}`);
    formData.append('origin', 'edited');

    const saveRes = await fetch(`${API_BASE}/api/gallery/upload`, {
      method: 'POST',
      credentials: 'same-origin',
      body: formData,
    });
    await throwIfNotOk(saveRes, 'Server error');
    const totalMs = Math.round(performance.now() - t0);
    window.dispatchEvent(new CustomEvent('gallery-refresh'));
    if (uiModule) uiModule.showToast(`Saved copy to gallery (${fmtBytes(blob.size)} · ${(totalMs / 1000).toFixed(1)}s)`, 4000);
    savedOk = true;
    if (state.draftId) {
      _clearDraftServer(state.draftId);
      state.draftId = null;
    }
  } catch (e) {
    console.error('[save-as-copy] error:', e);
    const sizeMB = blob ? ` (${fmtBytes(blob.size)})` : '';
    let msg = e?.message || 'unknown';
    if (e?.name === 'TypeError' || /fetch|network|load failed/i.test(msg)) {
      msg = `network dropped${sizeMB} — check connection`;
    } else {
      msg += sizeMB;
    }
    if (uiModule) uiModule.showToast('Save failed: ' + msg, 6000);
  } finally {
    endBusy();
    _setPhotoSaveState(savedOk ? 'saved' : 'error');
    if (savedOk) _flashSaveButtonOk();
  }
}

export async function downloadPNG() {
  const source = flatten();
  const settings = await _openExportDialog({
    sourceCanvas: source,
    defaultName: _defaultExportName(),
    attachColorPicker,
    returnFocus: document.getElementById('ge-save-menu-btn'),
  });
  if (!settings) return;
  try {
    const { blob, extension } = await _encodeExportCanvas(source, settings);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${settings.filename}.${extension}`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    if (uiModule) uiModule.showToast(`Exported ${fmtBytes(blob.size)}`);
  } catch (error) {
    console.error('[image-export] error:', error);
    if (uiModule) uiModule.showToast('Export failed: ' + (error?.message || 'unknown error'), 5000);
  }
}

export function _saveProject() {
  if (!state.layers.length) {
    if (uiModule) uiModule.showToast('Nothing to save');
    return;
  }
  const project = _serializeEditorDocument(state, {
    type: 'outis-gallery-editor-project',
  });
  const json = JSON.stringify(project);
  if (json.length > _EDITOR_PROJECT_MAX_BYTES) {
    if (uiModule) uiModule.showToast('Project exceeds the 256 MB export safety limit. Flatten or remove layers first.', 8000);
    return;
  }
  const blob = new Blob([json], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'project.geproj.json';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  if (uiModule) uiModule.showToast('Project saved', 3000);
}

export function _loadProjectPrompt() {
  const inp = document.createElement('input');
  inp.type = 'file';
  inp.accept = 'application/json,.json';
  inp.addEventListener('change', async () => {
    const file = inp.files && inp.files[0];
    if (!file) return;
    let previousSnapshot = null;
    let previousView = null;
    try {
      if (file.size > _EDITOR_PROJECT_MAX_BYTES) {
        throw new Error('Project file exceeds the 256 MB safety limit.');
      }
      const text = await file.text();
      const proj = JSON.parse(text);
      if (proj.type !== 'outis-gallery-editor-project') {
        if (uiModule) uiModule.showToast('Not a project file', 5000);
        return;
      }
      previousSnapshot = _snapshotState();
      previousView = _normalizeEditorView(state);
      const report = await _restoreDraft(proj);
      previousSnapshot._label = 'Before load project';
      previousSnapshot._ts = Date.now();
      state.undoStack = [previousSnapshot];
      state.redoStack = [];
      composite();
      _renderLayerPanel();
      _fitZoom();
      if (uiModule) uiModule.showToast('Project loaded', 3000);
      _showDocumentRestoreReport(report);
    } catch (e) {
      if (previousSnapshot) {
        Object.assign(state, previousView);
        _restoreState(previousSnapshot);
      }
      if (uiModule) uiModule.showToast('Load failed: ' + (e.message || e), 6000);
    }
  });
  inp.click();
}

export async function _saveToFileTarget() {
  const target = state.fileSaveTarget;
  const endBusy = _saveButtonBusy('Saving…');
  let ok = false;
  try {
    const ext = String(target.ext || state.originalExt || 'png').toLowerCase();
    const mime = (ext === 'jpg' || ext === 'jpeg') ? 'image/jpeg' : ext === 'webp' ? 'image/webp' : 'image/png';
    const flat = flatten();
    const blob = await new Promise((resolve, reject) => {
      flat.toBlob(b => (b ? resolve(b) : reject(new Error('Canvas encode failed'))), mime, mime === 'image/png' ? undefined : 0.92);
    });
    const res = await fetch(target.url, {
      method: 'PUT', credentials: 'same-origin', body: blob,
      headers: { 'Content-Type': blob.type || mime },
    });
    await throwIfNotOk(res, 'Server error');
    ok = true;
    try {
      window.dispatchEvent(new CustomEvent('outis:project-file-saved', {
        detail: { projectId: target.projectId, path: target.path },
      }));
    } catch (_) { /* old browsers */ }
    if (uiModule) uiModule.showToast(target.label || 'Saved', 4000);
  } catch (e) {
    console.error('[save to file] error:', e);
    if (uiModule) uiModule.showToast('Failed to save: ' + (e?.message || 'unknown'), 6000);
  } finally {
    endBusy();
    if (ok) { _setPhotoSaveState('saved'); _flashSaveButtonOk(); } else _setPhotoSaveState('error');
  }
}
