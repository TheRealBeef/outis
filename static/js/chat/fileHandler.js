import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import spinnerModule from '../ui/widgets/spinner.js';
import { trapTab } from '../ui/widgets/focusTrap.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { chipSummary, kindHead, uploadKind } from './chipKinds.js';
import { CLOSE_ICON } from '../ui/widgets/closeIcon.js';
import { icon } from '../ui/widgets/icons.js';
import Storage from '../ui/boot/storage.js';
import { apiJson } from '../ui/boot/http.js';
import { clamp } from '../ui/widgets/placement.js';

let pendingFiles = [];
let uploaded = [];
let _lastUploadedMeta = [];
let API_BASE = '';
let _uploadSpinners = [];
let _uploadAbortCtrl = null;
let _uploading = false;
let _lastUploadCancelled = false;
const _previewUrls = new WeakMap();

const _sendOriginal = new WeakSet();
let _lastOriginalIds = [];
let _visionMaxSide = null;

const SETTINGS_TTL_MS = 30000;
let _settingsReq = null;
let _settingsAt = 0;
function _settings() {
  if (!_settingsReq || Date.now() - _settingsAt > SETTINGS_TTL_MS) {
    _settingsAt = Date.now();
    _settingsReq = apiJson(`${API_BASE}/api/auth/settings`).catch(() => ({}));
  }
  return _settingsReq;
}
document.addEventListener('outis:settings-changed', (e) => {
  const keys = (e && e.detail && e.detail.keys) || [];
  if (!keys.some(k => k === '*' || k === 'chat_uploads_trusted' || k === 'vision_max_image_side')) return;
  _settingsReq = null;
  if (keys.includes('chat_uploads_trusted') || keys.includes('*')) {
    if (document.getElementById('attach-strip') && pendingFiles.length) renderAttachStrip();
  }
});

async function _loadVisionMaxSide() {
  if (_visionMaxSide !== null) return _visionMaxSide;
  const data = await _settings();
  const side = Number(data.vision_max_image_side);
  _visionMaxSide = Number.isFinite(side) ? side : 0;
  return _visionMaxSide;
}

// "from outside sources" attachments stay untrusted. Toggle shown only while "My uploads are trusted" is on.
const _outside = new WeakSet();
const OUTSIDE_ICON = icon('shield-alert', { size: 11 });

function _addOutsideToggle(chip, f) {
  _settings().then((data) => {
    if (data.chat_uploads_trusted === false || chip.querySelector('.thumb-outside')) return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'thumb-outside';
    const sync = () => {
      const on = _outside.has(f);
      btn.classList.toggle('on', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      btn.innerHTML = OUTSIDE_ICON + (on && !chip.classList.contains('thumb-image') ? '<span>Outside</span>' : '');
      btn.title = on
        ? 'From outside sources: untrusted until you mark it in Trust. Click if it is your own file.'
        : 'Your own file: the agent reads it as your data. Click to mark it as from outside sources.';
      btn.setAttribute('aria-label', on ? 'Marked from outside sources' : 'Mark as from outside sources');
    };
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      if (_outside.has(f)) _outside.delete(f); else _outside.add(f);
      sync();
    });
    sync();
    const x = chip.querySelector(':scope > button:not(.thumb-size)');
    chip.insertBefore(btn, chip.classList.contains('thumb-image') ? null : x);
  });
}

export function setVisionMaxSide(side) {
  _visionMaxSide = Number(side) || 0;
  if (document.getElementById('attach-strip')) renderAttachStrip();
}
window.addEventListener('vision-max-side-changed', (e) => setVisionMaxSide(e.detail));

function _addSizeToggle(chip, img, f) {
  if (!_isCroppableImage(f)) return;
  const place = async () => {
    const side = await _loadVisionMaxSide();
    const longest = Math.max(img.naturalWidth || 0, img.naturalHeight || 0);
    if (!side || longest <= side || chip.querySelector('.thumb-size')) return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'thumb-size';
    const sync = () => {
      const full = _sendOriginal.has(f);
      btn.textContent = full ? 'Full' : String(side);
      btn.classList.toggle('full', full);
      btn.title = full
        ? `Sent to the model at full size (${img.naturalWidth}\u00d7${img.naturalHeight}). Click to send at ${side} px.`
        : `Sent to the model at ${side} px on the longest side (photo is ${img.naturalWidth}\u00d7${img.naturalHeight}). Click to send at full size.`;
      btn.setAttribute('aria-label', btn.title);
    };
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      if (_sendOriginal.has(f)) _sendOriginal.delete(f); else _sendOriginal.add(f);
      sync();
    });
    sync();
    chip.appendChild(btn);
  };
  if (img.complete && img.naturalWidth) place(); else img.addEventListener('load', place, { once: true });
}

const MAX_FILES = 10;
const MAX_VISIBLE = 3;
let _expanded = false;

function _isMobileViewport() {
  return window.matchMedia && window.matchMedia('(max-width: 768px)').matches;
}

function _isCroppableImage(f) {
  const mime = (f?.type || '').toLowerCase();
  const name = (f?.name || '').toLowerCase();
  if (!(mime.startsWith('image/') || /\.(png|jpe?g|webp|bmp)$/i.test(name))) return false;
  return !mime.includes('svg') && !mime.includes('gif') && !/\.svg|\.gif$/i.test(name);
}

function _loadImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = reject;
    img.src = url;
  });
}

function _canvasToBlob(canvas, type, quality) {
  return new Promise((resolve) => canvas.toBlob(resolve, type || 'image/png', quality));
}

async function _openMobileCropper(file) {
  const url = _getPreviewUrl(file);
  let imgProbe = await _loadImage(url);
  return new Promise((resolve) => {
    const overlay = document.createElement('div');
    overlay.className = 'attach-crop-overlay';
    overlay.innerHTML = `
      <div class="attach-crop-panel" role="dialog" aria-modal="true" aria-label="Crop image">
        <div class="attach-crop-stage">
          <img class="attach-crop-img" alt="">
          <div class="attach-crop-box"><span class="attach-crop-handle"></span></div>
        </div>
        <div class="attach-crop-actions">
          <button type="button" class="attach-crop-btn" data-action="cancel">Cancel</button>
          <button type="button" class="attach-crop-btn" data-action="original">Original</button>
          <button type="button" class="attach-crop-btn" data-action="rotate" title="Rotate image clockwise">Rotate</button>
          <button type="button" class="attach-crop-btn attach-crop-primary" data-action="crop">Use crop</button>
        </div>
      </div>`;
    document.body.appendChild(overlay);
    const img = overlay.querySelector('.attach-crop-img');
    const box = overlay.querySelector('.attach-crop-box');
    let workingFile = file;
    let workingUrl = url;
    let rotatedUrl = null;
    img.src = workingUrl;
    img.alt = file.name || 'image';

    let crop = { x: 0.08, y: 0.08, w: 0.84, h: 0.84 };
    let drag = null;

    function applyCrop() {
      const r = img.getBoundingClientRect();
      const pr = overlay.querySelector('.attach-crop-stage').getBoundingClientRect();
      box.style.left = (r.left - pr.left + crop.x * r.width) + 'px';
      box.style.top = (r.top - pr.top + crop.y * r.height) + 'px';
      box.style.width = (crop.w * r.width) + 'px';
      box.style.height = (crop.h * r.height) + 'px';
    }
    function clampCrop() {
      crop.w = clamp(crop.w, 0.12, 1);
      crop.h = clamp(crop.h, 0.12, 1);
      crop.x = clamp(crop.x, 0, 1 - crop.w);
      crop.y = clamp(crop.y, 0, 1 - crop.h);
    }
    // Escape cancels, Tab trapped, focus restored.
    const prevFocus = document.activeElement;
    const untrap = trapTab(overlay, overlay.querySelector('.attach-crop-panel'));
    const unesc = registerEscapeLayer(() => finish(null), () => overlay.isConnected);
    setTimeout(() => overlay.querySelector('[data-action="crop"]')?.focus(), 0);
    function finish(value) {
      untrap(); unesc();
      overlay.remove();
      try { if (prevFocus?.isConnected) prevFocus.focus(); } catch (_) { /* gone */ }
      window.removeEventListener('resize', applyCrop);
      if (rotatedUrl) URL.revokeObjectURL(rotatedUrl);
      resolve(value);
    }
    requestAnimationFrame(applyCrop);
    img.addEventListener('load', applyCrop);
    window.addEventListener('resize', applyCrop);

    box.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      box.setPointerCapture(e.pointerId);
      drag = {
        mode: e.target.classList.contains('attach-crop-handle') ? 'resize' : 'move',
        sx: e.clientX,
        sy: e.clientY,
        start: { ...crop },
      };
    });
    box.addEventListener('pointermove', (e) => {
      if (!drag) return;
      const r = img.getBoundingClientRect();
      const dx = (e.clientX - drag.sx) / Math.max(1, r.width);
      const dy = (e.clientY - drag.sy) / Math.max(1, r.height);
      if (drag.mode === 'resize') {
        crop.w = drag.start.w + dx;
        crop.h = drag.start.h + dy;
      } else {
        crop.x = drag.start.x + dx;
        crop.y = drag.start.y + dy;
      }
      clampCrop();
      applyCrop();
    });
    box.addEventListener('pointerup', () => { drag = null; });
    box.addEventListener('pointercancel', () => { drag = null; });

    overlay.querySelector('[data-action="cancel"]').addEventListener('click', () => finish(null));
    overlay.querySelector('[data-action="original"]').addEventListener('click', () => finish(file));
    overlay.querySelector('[data-action="rotate"]').addEventListener('click', async () => {
      const canvas = document.createElement('canvas');
      canvas.width = imgProbe.naturalHeight;
      canvas.height = imgProbe.naturalWidth;
      const ctx = canvas.getContext('2d');
      ctx.translate(canvas.width, 0);
      ctx.rotate(Math.PI / 2);
      ctx.drawImage(imgProbe, 0, 0);
      const type = workingFile.type && workingFile.type !== 'image/bmp' ? workingFile.type : 'image/png';
      const blob = await _canvasToBlob(canvas, type, 0.92);
      if (!blob) return;
      const ext = type.includes('jpeg') ? 'jpg' : (type.split('/')[1] || 'png');
      const base = (file.name || 'image').replace(/\.[^.]+$/, '');
      workingFile = new File([blob], `${base}-rotated.${ext}`, { type, lastModified: Date.now() });
      const nextUrl = URL.createObjectURL(workingFile);
      if (rotatedUrl) URL.revokeObjectURL(rotatedUrl);
      rotatedUrl = nextUrl;
      workingUrl = nextUrl;
      imgProbe = await _loadImage(workingUrl);
      crop = { x: 0.08, y: 0.08, w: 0.84, h: 0.84 };
      img.src = workingUrl;
      requestAnimationFrame(applyCrop);
    });
    overlay.querySelector('[data-action="crop"]').addEventListener('click', async () => {
      clampCrop();
      const canvas = document.createElement('canvas');
      const sx = Math.round(crop.x * imgProbe.naturalWidth);
      const sy = Math.round(crop.y * imgProbe.naturalHeight);
      const sw = Math.max(1, Math.round(crop.w * imgProbe.naturalWidth));
      const sh = Math.max(1, Math.round(crop.h * imgProbe.naturalHeight));
      canvas.width = sw;
      canvas.height = sh;
      const ctx = canvas.getContext('2d');
      ctx.drawImage(imgProbe, sx, sy, sw, sh, 0, 0, sw, sh);
      const type = workingFile.type && workingFile.type !== 'image/bmp' ? workingFile.type : 'image/png';
      const blob = await _canvasToBlob(canvas, type, 0.92);
      if (!blob) { finish(file); return; }
      const ext = type.includes('jpeg') ? 'jpg' : (type.split('/')[1] || 'png');
      const base = (file.name || 'image').replace(/\.[^.]+$/, '');
      finish(new File([blob], `${base}-cropped.${ext}`, { type, lastModified: Date.now() }));
    });
  });
}

function _getPreviewUrl(f) {
  if (!f) return '';
  let url = _previewUrls.get(f);
  if (!url) {
    url = URL.createObjectURL(f);
    _previewUrls.set(f, url);
  }
  return url;
}

function _revokePreviewUrl(f) {
  const url = _previewUrls.get(f);
  if (url) {
    try { URL.revokeObjectURL(url); } catch (_) {}
    _previewUrls.delete(f);
  }
}

export function init(apiBase) {
  API_BASE = apiBase;
}

export function openPicker() {
  document.getElementById('file-input').click();
}

/** Render attachment strip: 1-3 chips, 4+ collapsed "N files" badge. */
export function renderAttachStrip() {
  const strip = document.getElementById('attach-strip');

  while (strip.firstChild) strip.removeChild(strip.firstChild);
  if (pendingFiles.length === 0) {
    _expanded = false;
    if (window._updateSendBtnIcon) window._updateSendBtnIcon();
    return;
  }

  const total = pendingFiles.length;
  const collapsed = total > MAX_VISIBLE && !_expanded;

  if (collapsed) {
    const badge = document.createElement('div');
    badge.className = 'thumb thumb-collapsed';
    badge.dataset.kind = 'upload';
    badge.dataset.scope = 'once';
    badge.setAttribute('role', 'group');
    badge.appendChild(kindHead('upload'));
    const label = document.createElement('span');
    label.textContent = total + ' file' + (total > 1 ? 's' : '');
    label.className = 'thumb-collapsed-label';
    badge.appendChild(label);
    badge.setAttribute('aria-label', chipSummary('upload', label.textContent) + ' (click to list them)');
    badge.title = badge.getAttribute('aria-label') + '\n\n' + pendingFiles.map(f => f.name || 'pasted-image').join('\n');
    badge.style.cursor = 'pointer';
    badge.addEventListener('click', (e) => {
      if (e.target.closest('.thumb-collapsed-x')) return;
      _expanded = true;
      renderAttachStrip();
    });
    const x = document.createElement('button');
    x.className = 'thumb-collapsed-x';
    x.innerHTML = CLOSE_ICON;
    x.title = 'Remove all';
    x.type = 'button';
    x.setAttribute('aria-label', 'Remove all uploads');
    x.addEventListener('click', (e) => { e.stopPropagation(); clearPending(); });
    badge.appendChild(x);
    strip.appendChild(badge);
  } else {
    for (let idx = 0; idx < total; idx++) {
      strip.appendChild(_createChip(pendingFiles[idx], idx));
    }
  }
  if (window._updateSendBtnIcon) window._updateSendBtnIcon();
}

function _createChip(f, idx) {
  const chip = document.createElement('div');
  chip.className = 'thumb';
  const isImage = f.type?.startsWith('image/') || /\.(png|jpg|jpeg|gif|webp|svg|bmp)$/i.test(f.name || '');
  const kind = isImage ? 'image' : uploadKind(f.type, f.name);
  const fname = f.name || 'pasted-image';
  chip.dataset.kind = kind;
  chip.dataset.scope = 'once';
  chip.setAttribute('role', 'group');
  chip.setAttribute('aria-label', chipSummary(kind, fname));
  chip.title = chip.getAttribute('aria-label');
  if (isImage) {
    chip.classList.add('thumb-image');
    const img = document.createElement('img');
    img.className = 'thumb-img';
    img.src = _getPreviewUrl(f);
    img.alt = f.name || 'image';
    img.title = _isMobileViewport() && _isCroppableImage(f) ? 'Crop or rotate image' : '';
    img.addEventListener('click', async (e) => {
      if (!_isMobileViewport() || !_isCroppableImage(f) || _uploading) return;
      e.stopPropagation();
      try {
        const nextFile = await _openMobileCropper(f);
        if (!nextFile || nextFile === f || pendingFiles[idx] !== f) return;
        if (_outside.has(f)) _outside.add(nextFile);
        _revokePreviewUrl(f);
        pendingFiles[idx] = nextFile;
        renderAttachStrip();
      } catch (_) {
        uiModule.showError('Could not edit image', { source: 'Attachments' });
      }
    });
    chip.appendChild(img);
    _addSizeToggle(chip, img, f);
  } else {
    chip.appendChild(kindHead(kind));
    const span = document.createElement('span');
    span.className = 'thumb-name';
    span.textContent = fname;
    chip.appendChild(span);
  }
  const x = document.createElement('button');
  x.type = 'button';
  x.innerHTML = CLOSE_ICON;
  x.title = 'Remove';
  x.setAttribute('aria-label', `Remove ${isImage ? 'Image' : 'Upload'} ${fname}`);
  x.addEventListener('click', (e) => { e.stopPropagation(); removePending(idx); });
  chip.appendChild(x);
  _addOutsideToggle(chip, f);
  return chip;
}

export function removePending(idx) {
  if (_uploading) cancelUpload();
  _revokePreviewUrl(pendingFiles[idx]);
  pendingFiles.splice(idx, 1);
  renderAttachStrip();
}

/** Upload pending files. */
export async function uploadPending(opts = {}) {
  if (pendingFiles.length === 0) return [];
  _lastUploadCancelled = false;

  const strip = document.getElementById('attach-strip');
  if (strip) {
    strip.classList.add('attach-uploading');
    strip.querySelectorAll('.thumb').forEach(chip => {
      try {
        const sp = spinnerModule.create('', 'clean', 'whirlpool');
        const ov = document.createElement('span');
        ov.className = 'thumb-upload-spinner';
        ov.appendChild(sp.createElement());
        chip.appendChild(ov);
        sp.start();
        _uploadSpinners.push(sp);
      } catch (_) { /* spinner is best-effort */ }
    });
  }

  const fd = new FormData();
  pendingFiles.forEach(f => fd.append('files', f, f.name || 'paste.png'));
  if (pendingFiles.some(f => _outside.has(f))) pendingFiles.forEach(f => fd.append('outside', _outside.has(f) ? '1' : '0'));
  const originalFlags = pendingFiles.map(f => _sendOriginal.has(f));
  _lastOriginalIds = [];
  if (opts.sessionId) fd.append('session_id', opts.sessionId);
  _uploadAbortCtrl = new AbortController();
  _uploading = true;
  const timeoutId = setTimeout(() => {
    if (_uploadAbortCtrl && !_uploadAbortCtrl.signal.aborted) {
      try { _uploadAbortCtrl.abort(); } catch (_) {}
    }
  }, 120000);

  try {
    const res = await fetch(`${API_BASE}/api/upload`, {
      method: 'POST',
      body: fd,
      signal: _uploadAbortCtrl.signal,
    });
    if (!res.ok) {
      let detail = '';
      try { const e = await res.json(); detail = e.detail || e.error || ''; } catch (_) {}
      uiModule.showError('Upload failed' + (detail ? ': ' + detail : ` (HTTP ${res.status})`), { source: 'Attachments' });
      return [];
    }
    const data = await res.json();
    uploaded = (data.files || []);
    const sentFiles = pendingFiles.slice();
    const earlier = uploaded.filter((x, i) => x && x.outside && sentFiles[i] && !_outside.has(sentFiles[i]));
    if (earlier.length) {
      uiModule.showToast(`${earlier.length === 1 ? `"${earlier[0].name || 'This file'}" was` : `${earlier.length} files were`} marked from outside sources earlier: untrusted until you mark ${earlier.length === 1 ? 'it' : 'them'} in Trust.`, { kind: 'warning', source: 'Attachments' });
    }
    if (uploaded.some(x => x && x.gallery_id)) {
      Storage.set('gallery-fresh-chat-upload', String(Date.now()));
      window.dispatchEvent(new CustomEvent('gallery-refresh', { detail: { source: 'chat-upload' } }));
    }
    pendingFiles = [];
    _lastUploadedMeta = uploaded;
    if (uploaded.length === originalFlags.length) {
      _lastOriginalIds = uploaded.filter((x, i) => originalFlags[i] && x && x.id).map(x => x.id);
    }
    return uploaded.map(x => x.id);
  } catch (e) {
    if (e && e.name === 'AbortError') {
      _lastUploadCancelled = true;
      uiModule.showToast('Upload cancelled', { duration: 2500, source: 'Attachments' });
      return [];
    }
    uiModule.showError('Upload failed: ' + (e?.message || 'network error'), { source: 'Attachments' });
    return [];
  } finally {
    clearTimeout(timeoutId);
    _uploading = false;
    _uploadAbortCtrl = null;
    _uploadSpinners.forEach(sp => { try { sp.stop && sp.stop(); } catch (_) {} });
    _uploadSpinners = [];
    if (strip) strip.classList.remove('attach-uploading');
    renderAttachStrip();
  }
}

/** Add files to pending list (max MAX_FILES). */
export async function addFiles(files, opts = {}) {
  for (const f of files) {
    if (pendingFiles.length >= MAX_FILES) {
      uiModule.showToast(`Max ${MAX_FILES} files allowed`, { kind: 'warning', source: 'Attachments' });
      break;
    }
    let nextFile = f;
    if (!opts.skipCrop && _isMobileViewport() && _isCroppableImage(f)) {
      try {
        nextFile = await _openMobileCropper(f);
      } catch (_) {
        nextFile = f;
      }
      if (!nextFile) continue;
    }
    if (opts.outside) _outside.add(nextFile);
    pendingFiles.push(nextFile);
  }
  renderAttachStrip();
}

export async function cropForMobileUpload(file) {
  if (!_isMobileViewport() || !_isCroppableImage(file)) return file;
  try {
    return await _openMobileCropper(file);
  } catch (_) {
    return file;
  }
}


export function getPendingCount() {
  return pendingFiles.length;
}

/** Raw pending File objects (read before upload clears). */
export function getPendingRaw() {
  return [...pendingFiles];
}

/** Pending file meta (name, size, type). */
export function getPendingInfo() {
  return pendingFiles.map(f => {
    const isImage = f.type?.startsWith('image/') || /\.(png|jpg|jpeg|gif|webp|svg|bmp)$/i.test(f.name || '');
    return {
      name: f.name || 'pasted-image',
      size: f.size || 0,
      mime: f.type || '',
      previewUrl: isImage ? _getPreviewUrl(f) : '',
    };
  });
}

export function clearPending() {
  if (_uploading) cancelUpload();
  pendingFiles.forEach(_revokePreviewUrl);
  pendingFiles = [];
  renderAttachStrip();
}

/** Full meta of last uploadPending(). */
/** Last upload's full-size photo ids. */
export function getLastOriginalIds() {
  return _lastOriginalIds.slice();
}

export function getLastUploadedMeta() {
  return _lastUploadedMeta;
}

export function isUploading() {
  return _uploading;
}

export function wasLastUploadCancelled() {
  return _lastUploadCancelled;
}

export function cancelUpload() {
  _lastUploadCancelled = true;
  if (_uploadAbortCtrl && !_uploadAbortCtrl.signal.aborted) {
    try { _uploadAbortCtrl.abort(); } catch (_) {}
  }
}

var escapeHtml = uiModule.esc;

const fileHandlerModule = {
  init,
  openPicker,
  renderAttachStrip,
  removePending,
  uploadPending,
  addFiles,
  cropForMobileUpload,
  getPendingCount,
  getPendingInfo,
  getPendingRaw,
  clearPending,
  getLastUploadedMeta,
  getLastOriginalIds,
  setVisionMaxSide,
  isUploading,
  wasLastUploadCancelled,
  cancelUpload,
};

export default fileHandlerModule;
