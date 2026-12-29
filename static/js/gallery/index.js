/** Gallery: photo library + AI images. */

import { fmtDate, fmtDateTime, parseTime } from '../ui/widgets/fmtTime.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { loadPanel } from '../ui/window/panels.js?v=20261027b9';
import spinnerModule from '../ui/widgets/spinner.js';
import { emptyState, renderError, makeActivatable, errorText, isImageFailure, askImageRetry } from '../ui/widgets/panelStates.js';
import { buildToolWindow, CLOSE_ICON } from '../ui/window/shell.js';
import { enhanceTabStrip } from '../ui/widgets/libraryChrome.js';
import { dropZone } from '../ui/widgets/dropZone.js';
import { bindMenuDismiss, dismissOrRemove, registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { topPortalZ, isEscapeTarget, isWindowShown, raise as raiseWindow } from '../ui/window/toolWindowZOrder.js';
import { openWindow } from '../ui/window/registry.js';
import { registerContextMenu, itemsFromDropdown } from '../ui/widgets/contextMenu.js';
import { undoToast, moveToTrash, moveManyToTrash } from '../data/trash.js';
import { SELECT_MENU_ICON } from '../ui/widgets/actionMenuOrder.js';
import { createSelectMode } from '../ui/widgets/selectMode.js';
import sessionModule from '../chat/sessions.js';
import fileHandlerModule from '../chat/fileHandler.js?v=20261027b9';
import wikiGallery, { WIKI_PAGE_ICON } from '../vault/wikiGallery.js';
import { showHousekeepingResult, showUndoToast } from '../data/housekeepingRuns.js';
import Storage, { KEYS } from '../ui/boot/storage.js';
import { registerView, pushView, replaceView } from '../ui/window/viewHistory.js';
import { fmtBytes } from '../ui/widgets/fmtBytes.js';
import { debounce } from '../ui/widgets/timing.js';
import { isVideoRender, openInTimeline, renderAgain } from '../video/galleryActions.js';
import { isDraftRow, draftBadgeHtml, renderFinalButtonHtml, renderFinal } from './renderFinal.js';
import { askDelete, askBulkWiki, deleteImage as _deleteWithCopies, tokensOf, WIKI_ALBUM_ID } from './deleteCopies.js';

const API_BASE = window.location.origin;
const ACTIVE_EDITOR_SESSION_KEY = KEYS.GALLERY_ACTIVE_EDITOR;
let _open = false;
let _galleryResizeHandler = null;
let _galleryScrollHandler = null;

let _editorMod = null;
let _editorLoading = false;

if (!window.__galleryEditorSetupCancelHandler) {
  window.__galleryEditorSetupCancelHandler = () => {
    const container = document.getElementById('gallery-editor-container');
    const tab = document.querySelector('#gallery-editor-tab.active');
    if (container && tab && !container.querySelector(':scope > .ge-editor-body')) {
      _renderEditorLanding();
    }
  };
  window.addEventListener('gallery-editor-setup-cancelled', window.__galleryEditorSetupCancelHandler);
}

async function _loadEditor() {
  _editorLoading = true;
  try {
    _editorMod = await loadPanel('editor');
    return _editorMod;
  } finally {
    _editorLoading = false;
  }
}

async function openEditor(...args) {
  let mod = _editorMod;
  if (!mod) {
    try {
      mod = await _loadEditor();
    } catch (e) {
      console.error('[gallery] image editor failed to load', e);
      uiModule?.showError?.('Failed to load the image editor');
      return;
    }
  }
  return mod.openEditor(...args);
}

function closeEditor(...args) {
  return _editorMod ? _editorMod.closeEditor(...args) : undefined;
}

function isEditorOpen() {
  return _editorLoading || (_editorMod ? _editorMod.isEditorOpen() : false);
}

async function _confirmDiscardEdit() {
  if (_editorMod?.hasUnsavedEdits?.()) uiModule.showToast('Edit kept as a draft: reopen the photo to continue');
  return true;
}

function _readActiveEditorSession() {
  const value = Storage.session.getJSON(ACTIVE_EDITOR_SESSION_KEY, null);
  if (!value || typeof value !== 'object' || (!value.draftId && !value.imageUrl && !value.imageId
    && !(Number(value.width) > 0 && Number(value.height) > 0))) return null;
  return value;
}

async function _restoreActiveEditorAfterRefresh() {
  const saved = _readActiveEditorSession();
  if (!saved) return;
  try {
    openStudio({ tab: 'editor', render: false });
    const editorTab = _tabBtn('editor');
    if (!editorTab) return;
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    await openEditor(
      saved.draftId ? null : (saved.imageUrl || null),
      saved.imageId || null,
      saved.width > 0 && saved.height > 0 ? { w: saved.width, h: saved.height } : null,
      saved.draftName || null,
      saved.draftId || null,
      saved.fileTarget || null,
    );
  } catch (error) {
    console.warn('[gallery] active editor restore failed', error);
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => setTimeout(_restoreActiveEditorAfterRefresh, 0), { once: true });
} else {
  setTimeout(_restoreActiveEditorAfterRefresh, 0);
}

window.addEventListener('gallery-refresh', (e) => {
  if (e?.detail?.source === 'chat-upload' && _sort !== 'recent') {
    _sort = 'recent';
    const sortSel = document.getElementById('gallery-sort');
    if (sortSel) sortSel.value = 'recent';
  }
  if (_open) _fetchLibrary(false);
});
window.addEventListener('gallery-albums-changed', () => { if (_open) { _fetchAlbums(); _fetchLibrary(false); } });
let _items = [];
let _total = 0;
let _totalAll = 0;
let _totalTagged = 0;

function _updateTagCount() {
  const el = document.getElementById('gallery-tag-count');
  if (el) el.textContent = _total ? `${_totalTagged}/${_total} tagged` : '';
}
let _search = '';
let _activeTags = [];
let _activeModel = null;
let _activeAlbum = null;
let _includeWiki = Storage.getBool('gallery-include-wiki');
let _wikiHidden = 0;
let _allImages = null;
let _galleryCascaded = false;
let _favoritesOnly = false;
let _sort = 'recent';
let _shuffleSeed = Math.floor(Math.random() * 2 ** 31);
let _offset = 0;
let _limit = 24;
function _computeFetchLimit() {
  const grid = document.getElementById('gallery-grid');
  const COL_W = 168;
  const ROW_H = 200;
  const gridW = (grid && grid.clientWidth) || Math.min(window.innerWidth * 0.9, 1100);
  const cols = Math.max(2, Math.floor(gridW / COL_W));
  const gridH = window.innerHeight * 0.6;
  const rows = Math.ceil(gridH / ROW_H) + 2;
  return Math.min(100, Math.max(24, cols * rows));
}
let _searchDebounce = null;
let _keyHandler = null;
let _win = null;
let _detailEscSync = null;  // detail Escape layer
let _selEscSync = null;  // bulk-select Escape layer
let _albums = [];
let _albumSearch = '';
const _ALBUM_SEL_SPAN = (t) => `<span>${t}</span>`;
const albumSelect = createSelectMode({
  bar: 'gallery-albums-bulk-bar',
  button: 'gallery-albums-select-btn',
  selectAll: 'gallery-albums-bulk-all',
  count: 'gallery-albums-bulk-count',
  cancel: 'gallery-albums-bulk-cancel',
  buttonHtml: { on: _ALBUM_SEL_SPAN('Cancel'), off: _ALBUM_SEL_SPAN('Select') },
  indeterminate: true,
  visibleIds: () => _filteredAlbums().filter(a => !a.builtin).map(a => a.id),
  rerender: () => _renderAlbumsGrid(),
  onSync: (sel) => {
    const del = document.getElementById('gallery-albums-bulk-delete');
    if (del) del.style.opacity = sel.size > 0 ? '1' : '0.5';
    _selEscSync?.();
  },
});
const _albumSelected = albumSelect.selected;
const photoSelect = createSelectMode({
  bar: 'gallery-bulk-bar',
  button: 'gallery-select-btn',
  selectAll: 'gallery-bulk-select-all',
  count: 'gallery-bulk-count',
  cancel: 'gallery-bulk-cancel',
  actions: ['gallery-bulk-delete'],
  indeterminate: true,
  visibleIds: () => [...document.querySelectorAll('#gallery-grid .gallery-card[data-id]')].map(c => c.dataset.id),
  rerender: () => _paintPhotoSelection(),
  onSync: (sel) => {
    const on = sel.isActive();
    document.body.classList.toggle('gallery-selecting', on);
    const actions = document.getElementById('gallery-bulk-actions');
    if (actions) actions.style.color = sel.size > 0 ? 'var(--fg)' : '';
    _selEscSync?.();
  },
  onExit: () => document.querySelectorAll('.gallery-bulk-menu').forEach(m => m.remove()),
});
function _paintPhotoSelection() {
  const on = photoSelect.isActive();
  document.querySelectorAll('#gallery-grid .gallery-card[data-id]').forEach(card => {
    const dot = card.querySelector('.gallery-select-dot');
    if (dot) {
      dot.style.display = on ? '' : 'none';
      dot.classList.toggle('selected', on && photoSelect.has(card.dataset.id));
    }
    card.classList.toggle('gallery-card-selectable', on);
  });
}

const VIEW_KEY = 'gallery';
let _detailId = null;
let _rootAlbum = null;
let _rootTab = 'albums';

function _galleryViewNow() {
  const tab = _photosRoot()?.querySelector('.gallery-tab.active')?.dataset.tab || 'images';
  const detail = document.getElementById('gallery-detail');
  const photo = detail && detail.style.display === 'flex' && _detailId != null ? String(_detailId) : null;
  return { tab, album: _activeAlbum || null, photo };
}

function _pushGalleryView() { if (_open) pushView(VIEW_KEY, _galleryViewNow()); }
function _replaceGalleryView() { if (_open) replaceView(VIEW_KEY, _galleryViewNow()); }

function _hideDetailPane() {
  const detail = document.getElementById('gallery-detail');
  if (detail) detail.style.display = 'none';
  _detailEscSync?.();
}

async function _showPhotoById(id) {
  let img = _items.find(i => String(i.id) === String(id));
  if (!img) {
    try {
      const res = await fetch(`${API_BASE}/api/gallery/${encodeURIComponent(id)}`, { credentials: 'same-origin' });
      if (res.ok) { const data = await res.json(); img = data.image || data; }
    } catch (_) {}
  }
  if (!_open || !img || !img.id) return false;
  _openDetail(img);
  return true;
}

function _restoreGalleryView(view) {
  if (!isGalleryOpen()) {
    if (!document.getElementById('doclib-modal')) return false;
    _pendingPhotosTab = view?.tab === 'images' ? 'images' : 'albums';
    openWindow('gallery');
    return _whenPhotos().then(ok => (ok && isGalleryOpen() ? _restoreGalleryView(view) : false));
  }
  const modal = _photosRoot();
  if (!_open || !modal) return false;
  const v = view || { tab: _rootTab, album: _rootAlbum, photo: null };
  const tabEl = modal.querySelector(`.gallery-tab[data-tab="${CSS.escape(v.tab || 'images')}"]`);
  if (!tabEl) return false;
  const album = v.album || null;
  if (album && _albums.length && !_albums.some(a => a.id === album)) return false;
  const albumChanged = album !== (_activeAlbum || null);
  if (albumChanged) {
    _activeAlbum = album;
    if (album) _favoritesOnly = false;
    _renderAlbums();
  }
  if (modal.querySelector('.gallery-tab.active') !== tabEl) tabEl.click();
  const loaded = albumChanged ? _fetchLibrary(false) : null;
  if (!v.photo) { _hideDetailPane(); return loaded || true; }
  const have = !loaded && _items.find(i => String(i.id) === String(v.photo));
  if (have) { _openDetail(have); return true; }
  return Promise.resolve(loaded).then(() => _showPhotoById(v.photo));
}

registerView(VIEW_KEY, _restoreGalleryView, { isOpen: () => !!document.getElementById('doclib-modal') });

const _heartSvg = (filled = true, size = 12) => icon(CONCEPT.favourite, { size, fill: filled, attrs: 'style="vertical-align:-2px"' });

// ── API helpers ─────────────────────────────────────────────────

async function _fetchLibrary(append, { keep = false } = {}) {
  _limit = _computeFetchLimit();
  const _want = keep ? Math.max(_limit, _items.length) : _limit;
  if (_albums.length || !_activeAlbum) _syncSortOptions();
  if (!append && _items.length === 0) {
    let _knownEmpty = Storage.getBool('gallery-known-empty');
    if (!_knownEmpty) _renderSkeletons(_limit);
  }
  if (!append) {
    _offset = 0;
  }
  const params = new URLSearchParams({ sort: _sort, offset: _offset, limit: _want });
  if (_sort === 'shuffle') params.set('seed', String(_shuffleSeed));
  if (_search) params.set('search', _search);
  if (_activeTags.length) params.set('tag', _activeTags.join(','));
  if (_activeModel) params.set('model', _activeModel);
  if (_activeAlbum) params.set('album', _activeAlbum);
  if (_favoritesOnly) params.set('favorites', 'true');
  if (_includeWiki && !_activeAlbum) params.set('wiki', 'true');
  try {
    const data = await apiJson(`${API_BASE}/api/gallery/library?${params}`, { fallback: 'Could not load the gallery' });
    _wikiHidden = data.wiki_hidden || 0;
    if (append) {
      _items = _items.concat(data.items || []);
    } else {
      _items = data.items || [];
    }
    const _noFilters = !_search && !_activeTags.length && !_activeModel && !_activeAlbum && !_favoritesOnly;
    if (_noFilters) {
      if (_items.length === 0) Storage.set('gallery-known-empty', '1');
      else Storage.remove('gallery-known-empty');
    }
    _total = data.total || 0;
    _totalAll = typeof data.total_all === 'number' ? data.total_all : _total;
    if (typeof data.total_tagged === 'number') _totalTagged = data.total_tagged;
    _updateTagCount();
    _renderGrid();
    _renderTags(data.tags || []);
    _renderModels(data.models || [], data.model_labels || {});
    _renderAlbums();
    _renderStats();
  } catch (e) {
    console.error('Gallery fetch error:', e);
    const grid = document.getElementById('gallery-grid');
    if (!append && grid && !_items.length) {
      renderError(grid, { text: 'Photos could not be loaded.', onRetry: () => _fetchLibrary(false) });
      const lm = document.getElementById('gallery-load-more');
      if (lm) lm.style.display = 'none';
    } else {
      uiModule?.showError?.(errorText(e, 'Photos could not be refreshed.'));
    }
  }
}

async function _fetchAlbums() {
  try {
    const res = await fetch(`${API_BASE}/api/gallery/albums`, { credentials: 'same-origin' });
    const data = await res.json();
    _albums = data.albums || [];
    _allImages = data.all_images || null;
    _renderAlbums();
    _renderStats();
    _syncSortOptions();
    if (document.getElementById('gallery-albums-container')?.style.display !== 'none') _renderAlbumsGrid();
  } catch (e) { console.error('Albums fetch error:', e); }
}

const _albumById = (id) => _albums.find(a => a.id === id) || null;
const _userAlbum = () => { const a = _albumById(_activeAlbum); return a && !a.builtin ? a : null; };
const _SORT_OF_ALBUM = { date: 'recent', name: 'name', manual: 'manual' };
const _ALBUM_OF_SORT = { recent: 'date', name: 'name', manual: 'manual' };
const _manualOrder = () => !!_userAlbum() && _sort === 'manual';

function _syncSortOptions() {
  const sel = document.getElementById('gallery-sort');
  if (!sel) return;
  const inAlbum = !!_userAlbum();
  sel.querySelectorAll('option[data-album-sort]').forEach(o => { o.hidden = !inAlbum; o.disabled = !inAlbum; });
  if (!inAlbum && (_sort === 'name' || _sort === 'manual')) _sort = 'recent';
  sel.value = _sort;
}

/** Show album `id` (null = All images) in the images tab. */
function _openAlbum(id) {
  _activeAlbum = id || null;
  _favoritesOnly = false;
  const a = _userAlbum();
  if (a) _sort = _SORT_OF_ALBUM[a.sort] || 'recent';
  _syncSortOptions();
  const detail = document.getElementById('gallery-detail');
  if (detail) detail.style.display = 'none';
  _renderAlbums();
  _fetchLibrary(false);
  _showPhotosTab('images');
}

async function _saveAlbumOrder(ids) {
  const a = _userAlbum();
  if (!a) return;
  try {
    await apiJson(`${API_BASE}/api/gallery/albums/${encodeURIComponent(a.id)}/order`, { body: { image_ids: ids }, fallback: 'Could not save the order' });
    a.sort = 'manual';
  } catch (e) { uiModule.showError(errorText(e, 'Could not save the order')); }
}

function _moveInOrder(id, step) {
  const ids = _items.map(i => i.id);
  const at = ids.indexOf(id);
  const to = at + step;
  if (at < 0 || to < 0 || to >= ids.length) return;
  ids.splice(to, 0, ids.splice(at, 1)[0]);
  _items = ids.map(x => _items.find(i => i.id === x));
  _renderGrid();
  _saveAlbumOrder(ids);
}

async function _removeFromAlbum(ids) {
  const a = _userAlbum();
  if (!a || !ids.length) return;
  try {
    const out = await apiJson(`${API_BASE}/api/gallery/albums/${encodeURIComponent(a.id)}/remove`, { body: { image_ids: ids }, fallback: 'Could not remove from the album' });
    const n = out.count || 0;
    uiModule.showToast(`Removed ${n} image${n === 1 ? '' : 's'} from ${a.name}`);
    _fetchAlbums();
    _fetchLibrary(false);
  } catch (e) { uiModule.showError(errorText(e, 'Could not remove from the album')); }
}

async function _addToAlbum(ids) {
  const picker = await import('./albumPicker.js');
  return picker.addToAlbum(ids);
}


async function _patchImage(id, patch) {
  try {
    const r = await fetch(`${API_BASE}/api/gallery/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify(patch),
    });
    if (!r.ok) {
      console.warn('Gallery patch returned', r.status);
      return false;
    }
    return true;
  } catch (e) {
    console.error('Gallery patch error:', e);
    return false;
  }
}

function _deleteImage(id, copies = 'all') {
  return _deleteWithCopies(id, { copies, wiki: _activeAlbum === WIKI_ALBUM_ID });
}

// ── Bulk upload with progress ───────────────────────────────────

async function _bulkUpload(filesOrItems, fallbackAlbumId) {
  const bar = document.getElementById('gallery-upload-bar');
  const progress = document.getElementById('gallery-upload-progress');
  const status = document.getElementById('gallery-upload-status');
  if (!bar) return;

  const items = filesOrItems.map(it =>
    it instanceof File ? { file: it, albumId: fallbackAlbumId } : it
  );

  bar.style.display = '';
  let done = 0, dupes = 0, errors = 0;
  const total = items.length;
  const unreadable = [];  // worker-refused images
  let unreadableText = '';
  const failed = [];

  const CONCURRENCY = 4;
  let cursor = 0;
  async function worker() {
    while (true) {
      const idx = cursor++;
      if (idx >= items.length) return;
      const it = items[idx];
      const name = it.file?.name || 'file';
      if (!_isMediaFile(it.file)) {
        failed.push({ name, reason: 'not a photo or video' });
        errors++; done++;
        if (progress) progress.style.width = `${(done / total) * 100}%`;
        continue;
      }
      const fd = new FormData();
      fd.append('file', it.file);
      if (it.albumId) fd.append('album_id', it.albumId);
      try {
        const res = await fetch(`${API_BASE}/api/gallery/upload`, {
          method: 'POST', body: fd, credentials: 'same-origin',
        });
        const data = await res.json().catch(() => ({}));
        if (isImageFailure(res)) { unreadable.push(it); unreadableText = data.detail || ''; errors++; }
        else if (data.duplicate) dupes++;
        else if (!res.ok || !data.ok) {
          errors++;
          failed.push({ name, reason: _uploadReason(res, data) });
        }
      } catch (e) { errors++; failed.push({ name, reason: 'connection lost' }); }
      done++;
      if (progress) progress.style.width = `${(done / total) * 100}%`;
      if (status) status.textContent = `${done}/${total}${dupes ? ` (${dupes} duplicates)` : ''}`;
    }
  }
  await Promise.all(Array.from({ length: Math.min(CONCURRENCY, total) }, worker));

  const msg = _uploadSummary(done - dupes - errors, dupes, failed);
  if (status) status.textContent = msg;
  if (failed.length) uiModule.showError(msg);
  else uiModule.showToast(msg);
  setTimeout(() => { bar.style.display = 'none'; }, 3000);
  if (done - dupes - errors > 0 && _sort !== 'recent') {
    _sort = 'recent';
    const sortSel = document.getElementById('gallery-sort');
    if (sortSel) sortSel.value = 'recent';
  }
  _fetchLibrary(false);
  _fetchAlbums();
  if (unreadable.length) {
    const names = unreadable.slice(0, 3).map(it => it.file?.name || 'photo').join(', ');
    const more = unreadable.length > 3 ? ` and ${unreadable.length - 3} more` : '';
    if (await askImageRetry(`${names}${more} could not be opened. ${unreadableText}`.trim())) {
      await _bulkUpload(unreadable, fallbackAlbumId);
    }
  }
}

// Plain reason for refused upload.
function _uploadReason(res, data) {
  const detail = typeof data?.detail === 'string' ? data.detail : (data?.error || data?.message || '');
  if (/^Unsupported file type/i.test(detail)) return 'not a photo or video';
  if (res.status === 413) return 'too large';
  if (detail) return detail.replace(/\.$/, '');
  return res.ok ? 'not imported' : `server error ${res.status}`;
}

function _uploadSummary(imported, dupes, failed) {
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const parts = [`${imported} imported`];
  if (dupes) parts.push(`${plural(dupes, 'duplicate', 'duplicates')} skipped`);
  let msg = parts.join(', ');
  if (failed.length) {
    const shown = failed.slice(0, 3).map(f => `${f.name}: ${f.reason}`).join('; ');
    const more = failed.length > 3 ? `; and ${failed.length - 3} more` : '';
    msg += `. ${shown}${more}`;
  }
  return msg;
}

function _isMediaFile(f) {
  const t = (f?.type || '').toLowerCase();
  if (t.startsWith('image/') || t.startsWith('video/')) return true;
  const ext = (f?.name || '').toLowerCase().split('.').pop() || '';
  return ['png','jpg','jpeg','webp','gif','mp4','mov','webm','mkv','m4v'].includes(ext);
}

function _thumbUrl(url) {
  return url && url.startsWith('/api/vault/file?') ? `${url}&thumb=1` : url;
}

function _isVideoUrl(url) {
  let s = String(url || '');
  const m = s.match(/[?&]path=([^&#]*)/);
  if (m) { try { s = decodeURIComponent(m[1]); } catch (_) { s = m[1]; } } else s = s.split('?')[0];
  const ext = s.toLowerCase().split('.').pop();
  return ['mp4','mov','webm','mkv','m4v'].includes(ext);
}

async function _walkEntryForImages(entry) {
  if (entry.isFile) {
    return new Promise(res => {
      entry.file(
        f => res(_isMediaFile(f) ? [f] : []),
        () => res([])
      );
    });
  }
  if (!entry.isDirectory) return [];
  const reader = entry.createReader();
  const out = [];
  while (true) {
    const batch = await new Promise(res => reader.readEntries(res, () => res([])));
    if (!batch.length) break;
    const subs = await Promise.all(batch.map(_walkEntryForImages));
    subs.forEach(s => out.push(...s));
  }
  return out;
}

async function _handleGalleryDrop(e) {
  const dtItems = [...(e.dataTransfer?.items || [])];
  const entries = dtItems
    .map(it => (typeof it.webkitGetAsEntry === 'function' ? it.webkitGetAsEntry() : null))
    .filter(Boolean);

  const uploadItems = [];
  let sawFolderEntry = false;

  for (const entry of entries) {
    if (entry.isDirectory) {
      sawFolderEntry = true;
      let album = _albums.find(a => a.name === entry.name);
      if (!album) {
        try {
          const res = await fetch(`${API_BASE}/api/gallery/albums`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            credentials: 'same-origin',
            body: JSON.stringify({ name: entry.name }),
          });
          const data = await res.json();
          if (data && data.id) album = { id: data.id, name: data.name || entry.name };
        } catch (err) { console.error('Failed to create album for', entry.name, err); }
      }
      if (!album) continue;
      const files = await _walkEntryForImages(entry);
      files.forEach(f => uploadItems.push({ file: f, albumId: album.id }));
    } else if (entry.isFile) {
      const f = await new Promise(res => entry.file(res, () => res(null)));
      if (f && _isMediaFile(f)) {
        uploadItems.push({ file: f, albumId: _activeAlbum });
      }
    }
  }

  if (!uploadItems.length) {
    const files = [...(e.dataTransfer?.files || [])].filter(_isMediaFile);
    files.forEach(f => uploadItems.push({ file: f, albumId: _activeAlbum }));
  }

  if (uploadItems.length) {
    await _bulkUpload(uploadItems);
    return;
  }

  const types = [...(e.dataTransfer?.types || [])];
  const looksLikeFolderUri = !sawFolderEntry && (
    types.includes('text/uri-list') ||
    types.includes('text/x-moz-url') ||
    dtItems.some(it => it.kind === 'string')
  );
  if (looksLikeFolderUri) {
    uiModule.showError('Browsers can’t read folders dropped from native file managers (Thunar/Nautilus). Use the "Upload album" tile in the Albums tab instead.');
  } else if (entries.length || dtItems.length) {
    uiModule.showToast('No images found in that drop');
  }
}

// ── Render helpers ──────────────────────────────────────────────

function _renderStats() {
  const el = document.getElementById('gallery-stats');
  if (!el) return;
  const tab = _photosRoot()?.querySelector('.gallery-tab.active')?.dataset.tab;
  if (tab === 'albums') {
    el.textContent = `${_albums.length} album${_albums.length !== 1 ? 's' : ''}`;
    return;
  }
  const all = Math.max(_totalAll, _total);
  const noun = `photo${all !== 1 ? 's' : ''}`;
  el.textContent = all !== _total ? `${_total} of ${all} ${noun}` : `${_total} ${noun}`;
  const near = document.getElementById('gallery-filter-count');
  if (near) near.textContent = `${_total} of ${all} shown`;
}

function _filterPill(label, value, attr) {
  return `<span class="gallery-chip gallery-active-filter-pill" title="${_esc(label)}"><span>${_esc(value)}</span><button class="gallery-chip-clear" ${attr} aria-label="Clear ${_esc(label)} filter">${CLOSE_ICON}</button></span>`;
}

function _renderTags(tags) {
  const container = document.getElementById('gallery-tag-chips');
  if (!container) return;
  container.innerHTML = '';
  container.style.display = 'none';
}

function _syncFiltersBtn() {
  document.getElementById('gallery-filters-btn')?.classList.toggle('active', !!_activeModel || _sort !== 'recent');
}

function _bindFilterSheet(modal, content) {
  const btn = modal.querySelector('#gallery-filters-btn');
  if (!btn || !content) return;
  let sheet = null;
  let close = null;
  const mq = window.matchMedia?.('(max-width: 768px)');
  const _onMq = (ev) => { if (!ev.matches) close?.(); };
  const _close = () => {
    if (!sheet) return;
    const bar = modal.querySelector('.gallery-toolbar');
    ['gallery-model-filter', 'gallery-sort'].forEach((id) => {
      const el = document.getElementById(id);
      if (el && bar) bar.insertBefore(el, btn);
    });
    sheet.remove();
    sheet = null; close = null;
    mq?.removeEventListener?.('change', _onMq);
    btn.setAttribute('aria-expanded', 'false');
    _syncFiltersBtn();
    btn.focus();
  };
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (sheet) { close?.(); return; }
    sheet = document.createElement('div');
    sheet.className = 'gallery-filter-sheet';
    sheet.setAttribute('role', 'dialog');
    sheet.setAttribute('aria-label', 'Source and order');
    sheet.innerHTML = '<div class="gallery-filter-sheet-head"><span>Source and order</span>'
      + '<button type="button" class="close-btn gallery-filter-sheet-close" title="Close" aria-label="Close"></button></div>'
      + '<label class="gallery-filter-sheet-row"><span>Source</span></label>'
      + '<label class="gallery-filter-sheet-row"><span>Order</span></label>';
    const rows = sheet.querySelectorAll('.gallery-filter-sheet-row');
    rows[0].appendChild(document.getElementById('gallery-model-filter'));
    rows[1].appendChild(document.getElementById('gallery-sort'));
    content.appendChild(sheet);
    btn.setAttribute('aria-expanded', 'true');
    mq?.addEventListener?.('change', _onMq);
    close = bindMenuDismiss(sheet, _close, (ev) => !sheet.contains(ev.target) && !btn.contains(ev.target));
    sheet.querySelector('.gallery-filter-sheet-close').addEventListener('click', () => close?.());
    sheet.querySelector('select')?.focus();
  });
  ['gallery-model-filter', 'gallery-sort'].forEach((id) => document.getElementById(id)?.addEventListener('change', _syncFiltersBtn));
  _syncFiltersBtn();
}

let _modelLabels = {};
function _renderModels(models, labels = {}) {
  _modelLabels = labels || {};
  const sel = document.getElementById('gallery-model-filter');
  if (!sel) return;
  let html = '<option value="">All sources</option>';
  models.forEach(m => {
    const selected = _activeModel === m ? ' selected' : '';
    html += `<option value="${_esc(m)}"${selected}>${_esc(labels[m] || m)}</option>`;
  });
  sel.innerHTML = html;
}

function _renderAlbums() {
  const container = document.getElementById('gallery-album-chips');
  const filterC = document.getElementById('gallery-filter-chips');
  if (!container && !filterC) return;
  if (filterC) {
    let fhtml = `<button class="gallery-chip${!_activeAlbum && !_favoritesOnly ? ' active' : ''}" data-album="">All</button>`;
    if (!_activeAlbum) {
      fhtml += `<button class="gallery-chip gallery-chip-fav${_favoritesOnly ? ' active' : ''}" data-fav="true" title="Favourites" aria-label="Favourites">${_heartSvg(true, 11)}</button>`;
      const hidden = !_includeWiki && _wikiHidden ? ` (${_wikiHidden})` : '';
      fhtml += `<button class="gallery-chip gallery-chip-wiki${_includeWiki ? ' active' : ''}" data-wiki="true" aria-pressed="${_includeWiki}" title="${_includeWiki ? 'Showing images used in wiki pages too' : 'Images used in wiki pages are in the Wiki album; show them here too'}">${WIKI_PAGE_ICON}<span>Wiki images${hidden}</span></button>`;
    }
    if (_search) fhtml += _filterPill('Search', `Search: ${_search}`, 'data-clear="search"');
    if (_activeModel) fhtml += _filterPill('Source', _modelLabels[_activeModel] || _activeModel, 'data-clear="model"');
    _activeTags.forEach(t => {
      fhtml += _filterPill('Tag', `#${t}`, `data-clear-tag="${_esc(t)}"`);
    });
    if (_activeAlbum) {
      const a = _albums.find(x => x.id === _activeAlbum);
      if (a) {
        fhtml += _filterPill('Album', a.name, 'data-clear="album"');
      }
    }
    if (_search || _activeTags.length || _activeModel || _activeAlbum || _favoritesOnly) {
      fhtml += `<button class="gallery-chip gallery-clear-all-filters" data-clear="all" title="Clear every gallery filter">Clear all</button>`;
      fhtml += `<span class="gallery-filter-count" id="gallery-filter-count" role="status"></span>`;
    }
    filterC.innerHTML = fhtml;
    _renderStats();
    _syncFiltersBtn();
    filterC.querySelector('.gallery-chip[data-album=""]')?.addEventListener('click', () => {
      _favoritesOnly = false;
      _activeAlbum = null;
      _activeTags = [];
      _fetchLibrary(false);
      _renderAlbums();
    });
    filterC.querySelector('.gallery-chip-wiki')?.addEventListener('click', () => {
      _includeWiki = !_includeWiki;
      if (_includeWiki) Storage.set('gallery-include-wiki', '1'); else Storage.remove('gallery-include-wiki');
      _fetchLibrary(false);
      _renderAlbums();
    });
    filterC.querySelector('.gallery-chip-fav')?.addEventListener('click', () => {
      _favoritesOnly = !_favoritesOnly;
      _activeAlbum = null;
      _fetchLibrary(false);
      _renderAlbums();
    });
    filterC.querySelector('.gallery-chip-clear[data-clear="album"]')?.addEventListener('click', (e) => {
      e.stopPropagation();
      _activeAlbum = null;
      _fetchLibrary(false);
      _renderAlbums();
    });
    filterC.querySelector('.gallery-chip-clear[data-clear="search"]')?.addEventListener('click', (e) => {
      e.stopPropagation();
      _search = '';
      const searchInput = document.getElementById('gallery-search');
      if (searchInput) searchInput.value = '';
      _fetchLibrary(false);
      _renderAlbums();
    });
    filterC.querySelector('.gallery-chip-clear[data-clear="model"]')?.addEventListener('click', (e) => {
      e.stopPropagation();
      _activeModel = null;
      const modelSel = document.getElementById('gallery-model-filter');
      if (modelSel) modelSel.value = '';
      _fetchLibrary(false);
      _renderAlbums();
    });
    filterC.querySelector('.gallery-clear-all-filters')?.addEventListener('click', (e) => {
      e.stopPropagation();
      _search = '';
      _activeTags = [];
      _activeModel = null;
      _activeAlbum = null;
      _favoritesOnly = false;
      const searchInput = document.getElementById('gallery-search');
      const modelSel = document.getElementById('gallery-model-filter');
      if (searchInput) searchInput.value = '';
      if (modelSel) modelSel.value = '';
      _fetchLibrary(false);
      _renderAlbums();
    });
    filterC.querySelectorAll('.gallery-chip-clear[data-clear-tag]').forEach(x => {
      x.addEventListener('click', (e) => {
        e.stopPropagation();
        const tag = x.dataset.clearTag;
        _activeTags = _activeTags.filter(t => t !== tag);
        _fetchLibrary(false);
        _renderAlbums();
      });
    });
  }
  if (container) container.innerHTML = '';
  _replaceGalleryView();
}

function _renderAlbumsTab() {
  const container = document.getElementById('gallery-albums-container');
  if (!container) return;
  _ensureAlbumsToolbar(container);
  _renderAlbumsGrid();
}

function _filteredAlbums() {
  const q = _albumSearch.trim().toLowerCase();
  if (!q) return _albums;
  return _albums.filter(a => (a.name || '').toLowerCase().includes(q));
}

function _ensureAlbumsToolbar(container) {
  if (container.querySelector('#gallery-albums-toolbar')) return;
  container.innerHTML = `
    <div class="gallery-toolbar" id="gallery-albums-toolbar">
      <div class="gallery-search-wrap">
        <input type="text" class="gallery-search" id="gallery-albums-search" placeholder="Search albums..." />
      </div>
      <button class="gallery-select-btn gallery-toolbar-action" id="gallery-albums-select-btn" title="Select for bulk actions"><span>Select</span></button>
    </div>
    <div class="memory-bulk-bar gallery-selection-bar hidden" id="gallery-albums-bulk-bar">
      <label class="memory-bulk-check-all"><input type="checkbox" id="gallery-albums-bulk-all"> All</label>
      <span id="gallery-albums-bulk-count">0 selected</span>
      <button class="memory-toolbar-btn" id="gallery-albums-bulk-delete" title="Delete selected albums forever" style="margin-left:auto;color:var(--color-error);">${icon('trash-2', { size: 11, attrs: 'style="vertical-align:-1px;margin-right:3px;"' })}Delete forever</button>
      <button class="memory-toolbar-btn" id="gallery-albums-bulk-cancel" title="Cancel (Esc)" style="margin-left:4px;padding:3px 6px;">${icon('x', { size: 11 })}</button>
    </div>
    <div id="gallery-albums-grid-wrap"></div>
  `;

  const searchInput = container.querySelector('#gallery-albums-search');
  const albumSearch = debounce(() => {
    _albumSearch = searchInput.value;
    _renderAlbumsGrid();
  }, 150);
  searchInput.addEventListener('input', () => albumSearch());

  albumSelect.wire();
  container.querySelector('#gallery-albums-bulk-delete').addEventListener('click', (e) => {
    e.stopPropagation();
    if (!_albumSelected.size) { uiModule.showToast('Select albums first'); return; }
    _bulkDeleteAlbums([..._albumSelected]);
  });
}

function _albumActionTiles() {
  return `
    <div class="gallery-card gallery-card-upload gallery-album-action-tile" id="gallery-albums-new">
      <div class="gallery-card-upload-inner">
        ${icon('folder-plus', { size: 32 })}
        <div class="gallery-card-upload-label">New album</div>
      </div>
    </div>
    <div class="gallery-card gallery-card-upload gallery-album-action-tile" id="gallery-albums-upload">
      <div class="gallery-card-upload-inner">
        ${icon('upload', { size: 32 })}
        <div class="gallery-card-upload-label">Upload</div>
      </div>
    </div>
    <div class="gallery-card gallery-card-upload gallery-album-action-tile" id="gallery-albums-tidy" title="Move every image's file into its album's folder in the wiki (images wiki pages use stay put)">
      <div class="gallery-card-upload-inner">
        ${icon('folder-input', { size: 32 })}
        <div class="gallery-card-upload-label">Sort into folders</div>
      </div>
    </div>`;
}

const _imagesLabel = (n) => `${n} image${n === 1 ? '' : 's'}`;
function _albumCardHtml(a) {
  const cover = (a.cover_url && a.count > 0)
    ? `<img src="${_esc(_thumbUrl(a.cover_url))}" alt="" loading="lazy" decoding="async" />`
    : `<div class="gallery-album-placeholder">${icon('layout-grid', { size: 42 })}</div>`;
  const kind = a.all ? 'all' : a.builtin ? 'builtin' : 'user';
  const isSel = kind === 'user' && _albumSelected.has(a.id);
  const dot = albumSelect.isActive() && kind === 'user'
    ? `<span class="gallery-select-dot${isSel ? ' selected' : ''}" style="display:flex;"></span>` : '';
  const cls = 'gallery-album-card' + (albumSelect.isActive() ? ' gallery-card-selectable' : '') + (isSel ? ' selected' : '');
  const badge = kind === 'builtin'
    ? '<span class="gallery-card-badge gallery-album-kind" title="Built-in: follows the files, no manual membership">Built-in</span>'
    : kind === 'all' ? '<span class="gallery-card-badge gallery-album-kind" title="Images not used in a wiki page">One-offs</span>' : '';
  const menu = kind !== 'user' ? '' : `
    <button class="gallery-album-menu-btn" data-album="${_esc(a.id)}" title="Options" aria-label="Album options"${albumSelect.isActive() ? ' style="display:none"' : ''}>
      ${icon('ellipsis', { size: 14 })}
    </button>
    <div class="gallery-album-menu-pop dropdown" data-album="${_esc(a.id)}" hidden>
      <div class="dropdown-item-compact" data-action="upload">
        <span class="dropdown-icon">${icon('upload', { size: 14 })}</span>
        <span>Upload here</span>
      </div>
      <div class="dropdown-item-compact" data-action="rename">
        <span class="dropdown-icon">${icon('square-pen', { size: 14 })}</span>
        <span>Rename</span>
      </div>
      <div class="dropdown-divider"></div>
      <div class="dropdown-item-compact dropdown-item-danger" data-action="delete">
        <span class="dropdown-icon">${icon('trash-2', { size: 14 })}</span>
        <span>Delete</span>
      </div>
    </div>`;
  return `
      <div class="${cls}" data-album="${_esc(a.id)}" data-kind="${kind}">
        ${dot}${menu}
        <div class="gallery-album-cover">${cover}${badge ? `<span class="gallery-album-badges">${badge}</span>` : ''}</div>
        <div class="gallery-album-info">
          <div class="gallery-album-name">${_esc(a.name)}</div>
          <div class="gallery-album-count">${_imagesLabel(a.count)}</div>
        </div>
      </div>`;
}

function _renderAlbumsGrid() {
  const container = document.getElementById('gallery-albums-container');
  if (!container) return;
  const wrap = container.querySelector('#gallery-albums-grid-wrap');
  if (!wrap) return;

  const albums = _filteredAlbums();
  const q = _albumSearch.trim();
  if (q && !albums.length) {
    wrap.replaceChildren(emptyState({ icon: 'search', text: `No albums match "${_albumSearch}".` }));
    return;
  }

  let html = '<div class="gallery-albums-grid">';
  const selecting = albumSelect.isActive();
  if (!selecting && !q && _allImages) html += _albumCardHtml({ id: '', name: 'All images', count: _allImages.count, cover_url: _allImages.cover_url, all: true });
  albums.filter(a => a.builtin && !selecting).forEach(a => { html += _albumCardHtml(a); });
  albums.filter(a => !a.builtin).forEach(a => { html += _albumCardHtml(a); });
  if (!selecting) html += _albumActionTiles();
  html += '</div>';
  wrap.innerHTML = html;
  albumSelect.sync();
  _wireAlbumsEvents(wrap);
}

let _albumPopDismissWired = false;
function _wireAlbumsEvents(scope) {
  const container = document.getElementById('gallery-albums-container');
  if (!container) return;

  container.querySelectorAll('.gallery-album-card[data-album]').forEach(card => {
    makeActivatable(card, { label: card.querySelector('.gallery-album-name')?.textContent?.trim() || 'Open album' });
    card.addEventListener('click', (e) => {
      if (e.target.closest('.gallery-album-menu-btn')) return;
      if (e.target.closest('.gallery-album-menu-pop')) return;
      if (albumSelect.isActive()) {
        if (card.dataset.kind !== 'user') return;
        const id = card.dataset.album;
        albumSelect.toggleId(id);
        const dot = card.querySelector('.gallery-select-dot');
        if (dot) dot.classList.toggle('selected', _albumSelected.has(id));
        card.classList.toggle('selected', _albumSelected.has(id));
        return;
      }
      _openAlbum(card.dataset.album || null);
    });
  });

  container.querySelectorAll('.gallery-album-menu-btn').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const id = btn.dataset.album;
      const pop = container.querySelector(`.gallery-album-menu-pop[data-album="${CSS.escape(id)}"]`);
      const wasOpen = pop && !pop.hidden;
      container.querySelectorAll('.gallery-album-menu-pop').forEach(p => { p.hidden = true; });
      if (pop && !wasOpen) pop.hidden = false;
    });
  });
  if (!_albumPopDismissWired) {
    _albumPopDismissWired = true;
    document.addEventListener('click', (e) => {
      if (e.target.closest('.gallery-album-menu-btn')) return;
      if (e.target.closest('.gallery-album-menu-pop')) return;
      document.querySelectorAll('#gallery-albums-container .gallery-album-menu-pop').forEach(p => { p.hidden = true; });
    });
  }

  container.querySelectorAll('.gallery-album-menu-pop').forEach(pop => {
    const id = pop.dataset.album;
    pop.querySelector('[data-action="upload"]')?.addEventListener('click', (e) => {
      e.stopPropagation();
      pop.hidden = true;
      const picker = document.createElement('input');
      picker.type = 'file';
      picker.accept = 'image/*,video/*';
      picker.multiple = true;
      picker.style.display = 'none';
      picker.addEventListener('change', async () => {
        const files = [...(picker.files || [])];
        if (files.length) await _bulkUpload(files, id);
        picker.remove();
      });
      document.body.appendChild(picker);
      picker.click();
    });
    pop.querySelector('[data-action="rename"]')?.addEventListener('click', async (e) => {
      e.stopPropagation();
      pop.hidden = true;
      const album = _albums.find(a => a.id === id);
      const newName = await uiModule.styledPrompt('', { title: 'Rename album', defaultValue: album?.name || '', confirmText: 'Rename' });
      if (!newName || !newName.trim() || newName.trim() === album?.name) return;
      const r = await fetch(`${API_BASE}/api/gallery/albums/${id}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin', body: JSON.stringify({ name: newName.trim() }),
      });
      if (r.ok) {
        await _fetchAlbums();
        _renderAlbumsTab();
        if (uiModule) uiModule.showToast('Album renamed');
      } else if (uiModule) {
        uiModule.showError('Rename failed');
      }
    });
    pop.querySelector('[data-action="delete"]')?.addEventListener('click', async (e) => {
      e.stopPropagation();
      pop.hidden = true;
      const album = _albums.find(a => a.id === id);
      const ok = await uiModule.styledConfirm(
        `Delete album "${album?.name || ''}"? Photos inside stay in your library; their files move out of its folder.`,
        { confirmText: 'Delete forever', danger: true },
      );
      if (!ok) return;
      const r = await fetch(`${API_BASE}/api/gallery/albums/${id}`, {
        method: 'DELETE', credentials: 'same-origin',
      });
      if (r.ok) {
        if (_activeAlbum === id) _activeAlbum = null;
        await _fetchAlbums();
        _renderAlbumsTab();
        _renderAlbums();
        if (uiModule) uiModule.showToast('Album deleted');
      } else if (uiModule) {
        uiModule.showError('Delete failed');
      }
    });
  });

  makeActivatable(document.getElementById('gallery-albums-new'));
  makeActivatable(document.getElementById('gallery-albums-upload'), { label: 'Upload a folder as an album' });
  makeActivatable(document.getElementById('gallery-albums-tidy'), { label: 'Sort image files into album folders' });
  document.getElementById('gallery-albums-tidy')?.addEventListener('click', async () => {
    try {
      const out = await apiJson(`${API_BASE}/api/gallery/albums/tidy`, { method: 'POST', fallback: 'Could not sort the files' });
      const parts = [out.moved ? `${out.moved} file${out.moved > 1 ? 's' : ''} moved into album folders` : 'Every file is already in its album folder'];
      if (out.kept) parts.push(`${out.kept} used on wiki pages stay put`);
      if (out.conflicts?.length) parts.push(`${out.conflicts.length} not moved: ${out.conflicts.slice(0, 3).join('; ')}`);
      uiModule.showToast(parts.join('. '));
      if (out.moved) _fetchLibrary(false);
    } catch (e) { uiModule.showError(errorText(e, 'Could not sort the files')); }
  });
  document.getElementById('gallery-albums-new')?.addEventListener('click', async () => {
    const name = await uiModule.styledPrompt('Name your new album.', { title: 'New album', placeholder: 'e.g. Vacation 2026', confirmText: 'Create' });
    if (!name?.trim()) return;
    await fetch(`${API_BASE}/api/gallery/albums`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin', body: JSON.stringify({ name: name.trim() }),
    });
    await _fetchAlbums();
    _renderAlbumsTab();
  });

  document.getElementById('gallery-albums-upload')?.addEventListener('click', () => {
    const picker = document.createElement('input');
    picker.type = 'file';
    picker.multiple = true;
    picker.webkitdirectory = true;
    picker.style.display = 'none';
    picker.addEventListener('change', async () => {
      const all = [...(picker.files || [])];
      const images = all.filter(_isMediaFile);
      picker.remove();
      if (!images.length) {
        if (uiModule) uiModule.showToast('No images or videos in that folder');
        return;
      }
      const rel = images[0].webkitRelativePath || '';
      let folderName = rel.split('/')[0] || '';
      if (!folderName) {
        folderName = (await uiModule.styledPrompt('Album name for these photos.', { title: 'New album', confirmText: 'Create' })) || '';
        if (!folderName.trim()) return;
      }
      let album = _albums.find(a => a.name === folderName);
      if (!album) {
        const r = await fetch(`${API_BASE}/api/gallery/albums`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          credentials: 'same-origin', body: JSON.stringify({ name: folderName }),
        });
        const data = await r.json().catch(() => ({}));
        if (data?.id) {
          album = { id: data.id, name: folderName, count: 0 };
          _albums.push(album);
        }
      }
      if (!album) {
        if (uiModule) uiModule.showError('Could not create album');
        return;
      }
      await _bulkUpload(images, album.id);
      await _fetchAlbums();
      _renderAlbumsTab();
    });
    document.body.appendChild(picker);
    picker.click();
  });
}

async function _bulkDeleteAlbums(ids) {
  if (!ids.length) return;
  const ok = await uiModule.styledConfirm(
    `Delete ${ids.length} album${ids.length > 1 ? 's' : ''}? Photos inside stay in your library; their files move out of its folder.`,
    { confirmText: 'Delete forever', danger: true },
  );
  if (!ok) return;
  let failed = 0;
  for (const id of ids) {
    const r = await fetch(`${API_BASE}/api/gallery/albums/${id}`, {
      method: 'DELETE', credentials: 'same-origin',
    });
    if (!r.ok) failed++;
    else if (_activeAlbum === id) _activeAlbum = null;
  }
  if (failed) uiModule.showError(`Failed to delete ${failed} of ${ids.length} albums`);
  else if (uiModule) uiModule.showToast(`Deleted ${ids.length} album${ids.length > 1 ? 's' : ''}`);
  albumSelect.exit();
  await _fetchAlbums();
  _renderAlbumsTab();
  _renderAlbums();
}

let _draftsSpinner = null;
function _draftsShowLoading(section) {
  if (!section) return;
  let ov = section.querySelector('.gallery-editor-drafts-loading');
  if (!ov) {
    ov = document.createElement('div');
    ov.className = 'gallery-editor-drafts-loading';
    try {
      _draftsSpinner = spinnerModule.createWhirlpool(28);
      _draftsSpinner.element.style.cssText = 'width:28px;height:28px;margin:0;';
      ov.appendChild(_draftsSpinner.element);
    } catch (_) {
      ov.textContent = 'Loading…';
    }
    section.appendChild(ov);
  }
  const _grid = section.querySelector('.gallery-editor-drafts-grid');
  const _hdr = section.querySelector('.gallery-editor-drafts-header');
  const _top = _grid ? _grid.offsetTop : (_hdr ? _hdr.offsetHeight : 30);
  ov.style.top = _top + 'px';
  ov.style.display = '';
}
function _draftsHideLoading(section) {
  if (!section) return;
  const ov = section.querySelector('.gallery-editor-drafts-loading');
  if (ov) ov.style.display = 'none';
}

let _draftsCache = [];
let _draftsSearch = '';
const _draftsVisible = () => {
  const q = _draftsSearch.trim().toLowerCase();
  return _draftsCache.filter(d => !q || String(d.name || '').toLowerCase().includes(q));
};
const draftSelect = createSelectMode({
  bar: 'gallery-editor-drafts-bulk',
  button: 'gallery-editor-drafts-select',
  selectAll: 'gallery-editor-drafts-select-all',
  count: 'gallery-editor-drafts-bulk-count',
  cancel: 'gallery-editor-drafts-bulk-cancel',
  actions: ['gallery-editor-drafts-bulk-delete'],
  indeterminate: true,
  visibleIds: () => _draftsVisible().map(d => d.id),
  rerender: () => _draftsPaint(),
  onSync: () => _studioSelEsc?.(),
});
const _draftsSelected = draftSelect.selected;
let _draftsCascaded = false;
let _draftsView = Storage.get('gallery-drafts-view') === 'list' ? 'list' : 'grid';

async function _renderEditorDrafts() {
  const section = document.getElementById('gallery-editor-drafts');
  const grid = document.getElementById('gallery-editor-drafts-grid');
  if (!section || !grid) return;
  section.hidden = false;
  _draftsShowLoading(section);
  try {
    const res = await fetch(`${API_BASE}/api/editor-drafts`, { credentials: 'same-origin' });
    if (res.ok) {
      const out = await res.json();
      _draftsCache = Array.isArray(out.drafts) ? out.drafts : [];
    }
  } catch (_) {
    _draftsCache = [];
  }
  _draftsHideLoading(section);
  if (!_draftsCache.length) {
    section.hidden = true;
    grid.innerHTML = '';
    draftSelect.exit({ render: false });
    return;
  }
  section.hidden = false;
  const present = new Set(_draftsCache.map(d => d.id));
  draftSelect.prune(present);
  _draftsPaint();
  if (!_draftsCascaded) {
    _draftsCascaded = true;
    grid.classList.add('gallery-drafts-just-opened');
    setTimeout(() => grid.classList.remove('gallery-drafts-just-opened'), 900);
  }
  _draftsWireOnce();
}

function _draftsPaint() {
  const grid = document.getElementById('gallery-editor-drafts-grid');
  if (!grid) return;
  grid.classList.toggle('list-view', _draftsView === 'list');
  document.querySelectorAll('#gallery-editor-drafts-view [data-view]').forEach(btn => {
    const active = btn.dataset.view === _draftsView;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-pressed', String(active));
  });
  const q = _draftsSearch.trim().toLowerCase();
  const filtered = _draftsCache.filter(d => {
    if (!q) return true;
    const name = String(d.name || '').toLowerCase();
    return name.includes(q);
  });
  grid.innerHTML = filtered.map(d => {
    const updated = d.updated_at ? _humanRelativeDate(parseTime(d.updated_at)) : '';
    const dims = (d.width && d.height) ? `${d.width}×${d.height}` : '';
    const thumb = d.thumbnail
      ? `<img class="gallery-editor-draft-thumb" src="${_esc(d.thumbnail)}" alt="" />`
      : '<div class="gallery-editor-draft-thumb gallery-editor-draft-thumb-empty"></div>';
    const checked = _draftsSelected.has(d.id);
    const checkbox = draftSelect.isActive()
      ? `<span class="gallery-select-dot${checked ? ' selected' : ''}" data-draft-id="${_esc(d.id)}"></span>`
      : '';
    return `
      <div class="gallery-editor-draft-card${checked ? ' selected' : ''}${draftSelect.isActive() ? ' select-mode' : ''}" data-draft-id="${_esc(d.id)}" tabindex="0" title="Resume ${_esc(d.name || 'project')}">
        ${checkbox}
        ${thumb}
        <div class="gallery-editor-draft-info">
          <div class="gallery-editor-draft-name">${_esc(d.name || 'Untitled')}</div>
          <div class="gallery-editor-draft-meta">${_esc([dims, updated].filter(Boolean).join(' · '))}</div>
        </div>
        <button class="gallery-editor-draft-delete" data-draft-id="${_esc(d.id)}" title="Delete project" aria-label="Delete project"><span class="gallery-editor-draft-delete-x">${CLOSE_ICON}</span>${icon('trash-2', { size: 14, cls: 'gallery-editor-draft-delete-trash' })}</button>
      </div>`;
  }).join('');
  grid.querySelectorAll('.gallery-editor-draft-card').forEach(card => {
    card.addEventListener('click', (e) => {
      if (e.target.closest('.gallery-editor-draft-delete')) return;
      const id = card.dataset.draftId;
      if (!id) return;
      if (draftSelect.isActive()) {
        draftSelect.toggleId(id);
        _draftsPaint();
        return;
      }
      const draft = _draftsCache.find(d => d.id === id);
      const presetSize = (draft && draft.width && draft.height)
        ? { w: draft.width, h: draft.height }
        : null;
      openEditor(null, null, presetSize, draft?.name || null, id);
    });
  });
  grid.querySelectorAll('.gallery-editor-draft-delete').forEach(btn => {
    btn.addEventListener('click', async (e) => {
      e.stopPropagation();
      const id = btn.dataset.draftId;
      if (!id) return;
      const card = btn.closest('.gallery-editor-draft-card');
      if (card) card.classList.add('gallery-draft-removing');
      try {
        await moveToTrash('editor_drafts', id);
      } catch (err) {
        card?.classList.remove('gallery-draft-removing');
        uiModule.showError(`Could not delete the project: ${err.message || err}`);
        return;
      }
      await new Promise(r => setTimeout(r, 240));
      _draftsSelected.delete(id);
      _renderEditorDrafts();
      undoToast('Project moved to Trash', 'editor_drafts', id, { onRestored: () => _renderEditorDrafts() });
    });
  });
  draftSelect.sync();
}

let _draftsWired = false;
function _draftsWireOnce() {
  if (_draftsWired) return;
  _draftsWired = true;
  document.getElementById('gallery-editor-drafts-search')?.addEventListener('input', (e) => {
    _draftsSearch = e.target.value || '';
    _draftsPaint();
  });
  document.querySelectorAll('#gallery-editor-drafts-view [data-view]').forEach(btn => {
    btn.addEventListener('click', () => {
      _draftsView = btn.dataset.view === 'list' ? 'list' : 'grid';
      Storage.set('gallery-drafts-view', _draftsView);
      _draftsPaint();
    });
  });
  draftSelect.wire();
  document.getElementById('gallery-editor-drafts-bulk-delete')?.addEventListener('click', async () => {
    if (!_draftsSelected.size) return;
    const ids = [..._draftsSelected];
    const grid = document.getElementById('gallery-editor-drafts-grid');
    if (grid) ids.forEach(id => grid.querySelector(`.gallery-editor-draft-card[data-draft-id="${(window.CSS && CSS.escape) ? CSS.escape(id) : id}"]`)?.classList.add('gallery-draft-removing'));
    await new Promise(r => setTimeout(r, 240));
    const { moved, failed } = await moveManyToTrash('editor_drafts', ids);
    draftSelect.exit({ render: false });
    _renderEditorDrafts();
    if (failed.length) uiModule.showError(`${failed.length} project${failed.length === 1 ? '' : 's'} could not be deleted: ${failed[0].error}`);
    if (moved.length) {
      undoToast(moved.length === 1 ? 'Project moved to Trash' : `${moved.length} projects moved to Trash`,
        'editor_drafts', moved, { onRestored: () => _renderEditorDrafts() });
    }
  });
}

function _humanRelativeDate(when) {
  return relTime(when);
}

function _renderEditorLanding() {
  const container = document.getElementById('gallery-editor-container');
  if (!container) return;
  container.style.display = 'flex';
  const presets = [
    { w: 1024, h: 1024, label: 'Square HD — 1024 × 1024' },
    { w: 1920, h: 1080, label: 'Widescreen — 1920 × 1080' },
    { w: 1080, h: 1920, label: 'Portrait — 1080 × 1920' },
    { w: 1080, h: 1080, label: 'Instagram — 1080 × 1080' },
    { w: 1500, h: 1050, label: 'Postcard — 1500 × 1050' },
    { w: 2480, h: 3508, label: 'A4 (300dpi) — 2480 × 3508' },
    { w: 2550, h: 3300, label: 'Letter (300dpi) — 2550 × 3300' },
    { w: 3840, h: 2160, label: '4K — 3840 × 2160' },
  ];
  const templateButtonsHtml = presets
    .map((p, i) => {
      const ratio = p.w / p.h;
      const maxW = 30;
      const maxH = 18;
      const shapeW = ratio >= maxW / maxH ? maxW : Math.max(9, Math.round(maxH * ratio));
      const shapeH = ratio >= maxW / maxH ? Math.max(9, Math.round(maxW / ratio)) : maxH;
      const x = Math.round((40 - shapeW) / 2);
      const y = Math.round((28 - shapeH) / 2);
      const [name, dimensions = `${p.w} × ${p.h}`] = p.label.split(' — ');
      return `<button type="button" class="gallery-editor-template-option" data-template-index="${i}" title="${_esc(p.label)}">
        <svg width="40" height="28" viewBox="0 0 40 28" fill="none" aria-hidden="true"><rect x="${x}" y="${y}" width="${shapeW}" height="${shapeH}" rx="1" stroke="currentColor" stroke-width="1.5"/></svg>
        <span>${_esc(name)}</span><small>${_esc(dimensions)}</small>
      </button>`;
    })
    .join('');
  container.innerHTML = `
    <div class="gallery-editor-landing">
      <div class="gallery-editor-heading">
        ${icon('pen-tool', { size: 24 })}
        <h3>Image Editor</h3>
      </div>
      <p>Start a blank canvas, or open a photo from your gallery to edit it.</p>
      <div class="gallery-editor-landing-actions">
        <button class="gallery-select-btn" id="gallery-editor-new">New canvas...</button>
        <button class="gallery-select-btn" id="gallery-editor-pick">${icon('images', { size: 12, attrs: 'style="vertical-align:-1px;margin-right:4px;"' })}Browse gallery</button>
      </div>
      <section class="gallery-editor-template-picker" aria-labelledby="gallery-editor-template-title">
        <h4 id="gallery-editor-template-title">Pick template</h4>
        <div class="gallery-editor-template-options">${templateButtonsHtml}</div>
      </section>
      <div class="gallery-editor-drafts" id="gallery-editor-drafts" hidden>
        <div class="gallery-editor-drafts-header">
          <h4 class="gallery-editor-drafts-title">Saved projects</h4>
          <input type="search" class="gallery-editor-drafts-search" id="gallery-editor-drafts-search" placeholder="Search projects…" autocomplete="off" />
          <div class="gallery-drafts-view-toggle" id="gallery-editor-drafts-view" role="group" aria-label="Project view">
            <button type="button" data-view="grid" class="active" title="Grid view" aria-label="Grid view" aria-pressed="true">${icon('layout-grid', { size: 13 })}</button>
            <button type="button" data-view="list" title="List view" aria-label="List view" aria-pressed="false">${icon('funnel', { size: 13 })}</button>
          </div>
          <button class="gallery-select-btn gallery-toolbar-action" id="gallery-editor-drafts-select" title="Toggle multi-select"><span>Select</span></button>
        </div>
        <div class="memory-bulk-bar gallery-selection-bar hidden" id="gallery-editor-drafts-bulk">
          <label class="memory-bulk-check-all"><input type="checkbox" id="gallery-editor-drafts-select-all"> All</label>
          <span id="gallery-editor-drafts-bulk-count">0 selected</span>
          <button class="memory-toolbar-btn" id="gallery-editor-drafts-bulk-delete" style="color:var(--red);">${icon('trash-2', { size: 11, attrs: 'style="vertical-align:-1px;margin-right:3px;"' })}Delete</button>
          <button class="memory-toolbar-btn" id="gallery-editor-drafts-bulk-cancel" title="Cancel (Esc)" style="margin-left:4px;padding:3px 6px;">${icon('x', { size: 11 })}</button>
        </div>
        <div class="gallery-editor-drafts-grid" id="gallery-editor-drafts-grid"></div>
      </div>
    </div>`;
  _draftsWired = false;
  _draftsCascaded = false;
  _renderEditorDrafts();
  document.querySelectorAll('.gallery-editor-template-option').forEach(btn => {
    btn.addEventListener('click', () => {
      const idx = parseInt(btn.dataset.templateIndex, 10);
      if (Number.isNaN(idx)) return;
      const p = presets[idx];
      if (p) openEditor(null, null, { w: p.w, h: p.h }, `${p.w}×${p.h}`);
    });
  });
  document.getElementById('gallery-editor-new')?.addEventListener('click', async () => {
    await openEditor(null, null, null, 'New canvas');
    if (!document.querySelector('#gallery-editor-container > .ge-editor-body')) {
      _renderEditorLanding();
    }
  });
  document.getElementById('gallery-editor-pick')?.addEventListener('click', () => {
    openGallery({ tab: 'images' });
  });
}

function _wireUploadTile() {
  const tile = document.getElementById('gallery-upload-tile');
  if (!tile) return;
  makeActivatable(tile, { label: 'Upload photos or videos' });
  tile.addEventListener('click', () => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = 'image/*,video/*';
    input.multiple = true;
    input.addEventListener('change', async () => {
      if (!input.files.length) return;
      const files = [];
      for (const file of [...input.files]) {
        const nextFile = await fileHandlerModule.cropForMobileUpload(file);
        if (nextFile) files.push(nextFile);
      }
      if (files.length) _bulkUpload(files, _activeAlbum);
    });
    input.click();
  });
}

function _renderSkeletons(n) {
  const grid = document.getElementById('gallery-grid');
  if (!grid) return;
  const count = Math.max(8, Math.min(n || 12, 20));
  let html = '';
  for (let i = 0; i < count; i++) html += '<div class="gallery-card gallery-card-skeleton" aria-hidden="true"></div>';
  grid.innerHTML = html;
  const lm = document.getElementById('gallery-load-more');
  if (lm) lm.style.display = 'none';
}

function _renderGrid() {
  const grid = document.getElementById('gallery-grid');
  const loadMore = document.getElementById('gallery-load-more');
  if (!grid) return;

  const uploadTile = `
    <div class="gallery-card gallery-card-upload" id="gallery-upload-tile" title="Upload photos or videos">
      <div class="gallery-card-upload-inner">
        ${icon('upload', { size: 32 })}
        <div class="gallery-card-upload-label">Upload</div>
      </div>
    </div>`;

  if (_items.length === 0) {
    grid.innerHTML = uploadTile;
    const filtered = _search || _activeTags.length || _activeModel || _favoritesOnly;
    grid.appendChild(emptyState({
      icon: filtered ? 'search' : 'image',
      text: filtered ? 'No photos match these filters.'
        : (_albumById(_activeAlbum)?.builtin ? 'No images in this album.'
          : _activeAlbum ? 'No photos in this album yet. Upload or drop photos here.'
          : (_wikiHidden ? 'Every image here is used in a wiki page: see the Wiki album, or show wiki images.' : 'No photos yet. Upload or drop photos here.')),
      className: 'gallery-empty',
      ...(filtered ? { action: { label: 'Clear all filters', onClick: () => document.querySelector('#gallery-filter-chips .gallery-clear-all-filters')?.click() } } : {}),
    }));
    _wireUploadTile();
    if (loadMore) loadMore.style.display = 'none';
    return;
  }

  let html = uploadTile;
  _items.forEach(img => {
    const date = img.taken_at
      ? fmtDate(img.taken_at, { wall: true })
      : (img.created_at ? fmtDate(img.created_at) : '');
    const fallbackName = (img.filename || '')
      .replace(/^\d{4,}[_-]/, '')
      .replace(/\.[^.]+$/, '')
      .replace(/[_-]+/g, ' ')
      .trim();
    const labelText = (img.caption || '').trim() || (img.prompt || '').trim() || fallbackName || 'Photo';
    const promptPreview = labelText.length > 60 ? labelText.substring(0, 58) + '...' : labelText;
    const favCls = img.favorite ? ' gallery-fav-active' : '';
    const sourceLabel = img.source_label || (img.model === 'imported' ? 'Imported' : (img.model || (img.source === 'wiki' ? 'Wiki' : 'Image')));
    const badges = [
      img.favorite ? `<span class="gallery-card-badge gallery-card-badge-fav">${_heartSvg(true, 10)}</span>` : '',
      img.album_id ? '<span class="gallery-card-badge">Album</span>' : '',
      img.ai_tags ? '<span class="gallery-card-badge">AI tags</span>' : '',
      _isVideoUrl(img.url) ? '<span class="gallery-card-badge">Video</span>' : '',
      img.animated ? '<span class="gallery-card-badge">Animated</span>' : '',
      isDraftRow(img) ? draftBadgeHtml() : '',
    ].filter(Boolean).join('');
    const drag = _manualOrder() ? ' draggable="true"' : '';
    html += `
      <div class="gallery-card${img.animated ? ' gallery-card-animated' : ''}" data-id="${_esc(img.id)}"${drag}>
        <span class="gallery-select-dot" style="display:none;"></span>
        <button class="gallery-fav-btn${favCls}" data-id="${_esc(img.id)}" title="Favourite" aria-label="Favourite">${_heartSvg(true, 13)}</button>
        <button class="gallery-dl-btn" data-id="${_esc(img.id)}" data-url="${_esc(img.url)}" data-filename="${_esc(img.filename || '')}" title="Download">
          ${icon('download', { size: 14 })}
        </button>
        ${_isVideoUrl(img.url)
          ? `<video src="${_esc(img.url)}" preload="metadata" muted playsinline></video>
             <span class="gallery-card-play" aria-hidden="true">
               ${icon('play-filled', { size: 14 })}
             </span>`
          : `<img src="${_esc(_thumbUrl(img.url))}" alt="${_esc(img.prompt)}" loading="lazy" decoding="async" />`}
        ${img.animated ? `<button type="button" class="gallery-card-play gallery-anim-toggle" data-id="${_esc(img.id)}" aria-pressed="false" title="Play animation" aria-label="Play animation">${icon('play-filled', { size: 14 })}</button>` : ''}
        <div class="gallery-card-overlay" aria-hidden="true">
          ${badges ? `<span class="gallery-card-badges">${badges}</span>` : ''}
        </div>
        ${isDraftRow(img) ? renderFinalButtonHtml(img.id, 'gallery-card-final') : ''}
        <div class="gallery-card-info">
          <div class="gallery-card-prompt">${_esc(promptPreview)}</div>
          <div class="gallery-card-meta">
            ${sourceLabel ? `<span class="gallery-card-model">${_esc(sourceLabel)}</span>` : ''}
            <span class="gallery-card-date">${date}</span>
          </div>
        </div>
      </div>`;
  });
  grid.innerHTML = html;
  _wireUploadTile();
  if (photoSelect.isActive()) { _paintPhotoSelection(); photoSelect.sync(); }
  grid.querySelectorAll('.gallery-card-final[data-render-final]').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const id = btn.dataset.renderFinal;
      renderFinal(id, btn, (out) => {
        const it = _items.find(x => x.id === id);
        if (it) {
          it.tags = String(it.tags || '').split(',').filter(t => t.trim() && t.trim() !== 'draft').join(',');
          if (out.image_url) it.url = out.image_url;
        }
        _renderGrid();
      });
    });
  });

  if (!_galleryCascaded) {
    _galleryCascaded = true;
    grid.classList.add('gallery-just-opened');
    setTimeout(() => grid.classList.remove('gallery-just-opened'), 900);
  }

  if (loadMore) {
    loadMore.style.display = _items.length < _total ? 'block' : 'none';
  }

  grid.querySelectorAll('.gallery-card[data-id]').forEach(card => {
    makeActivatable(card, { label: card.querySelector('.gallery-card-prompt')?.textContent?.trim() || 'Open photo' });
    card.addEventListener('click', (e) => {
      if (e.target.closest('.gallery-fav-btn')) return;
      if (e.target.closest('.gallery-dl-btn')) return;
      if (e.target.closest('.gallery-anim-toggle')) return;
      if (photoSelect.isActive()) return;
      const img = _items.find(i => i.id === card.dataset.id);
      if (img) _openDetail(img);
    });
  });

  _wireAnimatedTiles(grid);
  if (_manualOrder()) _wireTileDrag(grid);

  grid.querySelectorAll('.gallery-dl-btn').forEach(btn => {
    btn.addEventListener('click', async (e) => {
      e.stopPropagation();
      const url = btn.dataset.url;
      const filename = btn.dataset.filename || `image-${btn.dataset.id}.png`;
      try {
        const res = await fetch(url, { credentials: 'same-origin' });
        const blob = await res.blob();
        const objUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = objUrl;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
      } catch (_) {
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
      }
    });
  });

  grid.querySelectorAll('.gallery-fav-btn').forEach(btn => {
    btn.addEventListener('click', async (e) => {
      e.stopPropagation();
      const id = btn.dataset.id;
      const res = await fetch(`${API_BASE}/api/gallery/${id}/favorite`, {
        method: 'POST', credentials: 'same-origin',
      });
      const data = await res.json();
      if (data.ok) {
        btn.classList.toggle('gallery-fav-active', data.favorite);
        const item = _items.find(i => i.id === id);
        if (item) item.favorite = data.favorite;
      }
    });
  });
}

const _playingIds = new Set();
function _setTilePlaying(card, on, byButton = false) {
  const img = _items.find(i => i.id === card.dataset.id);
  const el = card.querySelector('img');
  if (!img || !el) return;
  if (byButton || !on) { if (on) _playingIds.add(img.id); else _playingIds.delete(img.id); }
  const want = on ? img.url : _thumbUrl(img.url);
  if (el.getAttribute('src') !== want) el.setAttribute('src', want);
  card.classList.toggle('gallery-card-playing', !!on);
  const btn = card.querySelector('.gallery-anim-toggle');
  if (btn) {
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    btn.title = on ? 'Stop animation' : 'Play animation';
    btn.setAttribute('aria-label', btn.title);
    btn.innerHTML = icon(on ? 'pause' : 'play-filled', { size: 14 });
  }
}
function _wireAnimatedTiles(grid) {
  grid.querySelectorAll('.gallery-card-animated[data-id]').forEach(card => {
    if (_playingIds.has(card.dataset.id)) _setTilePlaying(card, true, true);
    card.addEventListener('pointerenter', (e) => { if (e.pointerType === 'mouse') _setTilePlaying(card, true); });
    card.addEventListener('pointerleave', (e) => { if (e.pointerType === 'mouse') _setTilePlaying(card, false); });
    card.querySelector('.gallery-anim-toggle')?.addEventListener('click', (e) => {
      if (photoSelect.isActive()) return;
      e.stopPropagation();
      _setTilePlaying(card, !card.classList.contains('gallery-card-playing'), true);
    });
  });
}

// Hand order of a user album: drag a tile onto another. Tile drags never reach the images container's file drop
// zone (grid swallows them).
let _dragId = null;
function _wireTileDrag(grid) {
  if (!grid._tileDragWired) {
    grid._tileDragWired = true;
    ['dragenter', 'dragover', 'drop'].forEach(type => grid.addEventListener(type, (e) => {
      if (!_dragId) return;
      e.preventDefault();
      e.stopPropagation();
    }));
  }
  grid.querySelectorAll('.gallery-card[data-id][draggable="true"]').forEach(card => {
    card.addEventListener('dragstart', (e) => {
      _dragId = card.dataset.id;
      card.classList.add('gallery-card-dragging');
      try { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('application/x-outis-gallery-tile', _dragId); } catch (_) {}
    });
    card.addEventListener('dragend', () => {
      _dragId = null;
      card.classList.remove('gallery-card-dragging');
      grid.querySelectorAll('.gallery-card-drop').forEach(c => c.classList.remove('gallery-card-drop'));
    });
    card.addEventListener('dragover', () => { if (_dragId && _dragId !== card.dataset.id) card.classList.add('gallery-card-drop'); });
    card.addEventListener('dragleave', () => card.classList.remove('gallery-card-drop'));
    card.addEventListener('drop', () => {
      const moved = _dragId;
      if (!moved || moved === card.dataset.id) return;
      card.classList.remove('gallery-card-drop');
      const ids = _items.map(i => i.id).filter(id => id !== moved);
      ids.splice(ids.indexOf(card.dataset.id), 0, moved);
      setTimeout(() => {
        _dragId = null;
        _items = ids.map(x => _items.find(i => i.id === x));
        _renderGrid();
        _saveAlbumOrder(ids);
      }, 0);
    });
  });
}

function _isVisual(img) {
  return img && img.source === 'wiki' && String(img.model || '').startsWith('make_visual:');
}

function _createOpts() {
  return {
    onOpenImage: (id) => openGalleryImage(id),
    onSaved: () => { _fetchLibrary(false); },
  };
}

function _refreshCreateMine() {
  const box = document.querySelector('#gallery-create-container [data-mine-root]');
  if (box) import('./create.js').then(m => m.renderCreate(document.getElementById('gallery-create-container'), _createOpts()));
}

async function _renderCreateTab() {
  const container = document.getElementById('gallery-create-container');
  if (!container) return;
  const mod = await import('./create.js');
  await mod.renderCreate(container, _createOpts());
}

/** Switch to the Create tab and run `fn(container, module)` there. */
async function _openCreateTab(fn) {
  if (!_studioOpen || !_studioModal()) openStudio({ tab: 'create', render: false });
  else raiseStudio();
  const container = document.getElementById('gallery-create-container');
  if (!container) return;
  _showStudioTab('create', { render: false });
  const mod = await import('./create.js');
  await fn(container, mod);
}

async function _insertIntoWiki(img, after) {
  const out = await wikiGallery.insertIntoWiki(img, {});
  if (!out) return;
  const row = _items.find(i => i.id === img.id);
  if (row) row.vault_path = out.path;
  _renderGrid();
  after?.(out);
}

async function _confirmDeletePhoto(img) {
  const choice = await askDelete(img, { wiki: _activeAlbum === WIKI_ALBUM_ID });
  if (!choice) return false;
  const ok = await _deleteImage(img.id, choice.copies);
  if (!ok) {
    uiModule.showError('Could not move the photo to Trash');
    return false;
  }
  const goneIds = new Set((ok.moved || []).map(m => m.id).filter(Boolean));
  if (goneIds.size > 1) _items = _items.filter(i => !goneIds.has(i.id));
  _items = _items.filter(i => i.id !== img.id);
  _total = Math.max(0, _total - 1);
  _renderGrid();
  _renderStats();
  const files = (ok.moved || []).length;
  const msg = files > 1 ? `${files} copies moved to Trash` : 'Moved to Trash';
  const tokens = tokensOf(ok);
  if (tokens.length) undoToast(msg, 'wiki_images', tokens, { onRestored: () => _fetchLibrary(false) });
  else if (uiModule) uiModule.showToast(msg);
  return true;
}

const _GM_ICON = (name, fill = false) => icon(name, { size: 14, fill });
function _tileMenuItems(card) {
  const img = _items.find(i => i.id === card.dataset.id);
  if (!img) return [];
  const viaDetail = (id) => () => { _openDetail(img); document.getElementById(id)?.click(); };
  return [
    { label: 'Open', icon: _GM_ICON('eye'), action: () => _openDetail(img) },
    { label: img.session_id ? 'Open chat' : 'Discuss in chat', icon: _GM_ICON('message-square'), action: viaDetail('gallery-chat-photo-btn') },
    { label: img.favorite ? 'Unfavourite' : 'Favourite', icon: _GM_ICON(CONCEPT.favourite, !!img.favorite), action: () => card.querySelector('.gallery-fav-btn')?.click() },
    { label: 'Download', icon: _GM_ICON(CONCEPT.download), action: () => card.querySelector('.gallery-dl-btn')?.click() },
    _isVisual(img) ? { label: 'Edit', icon: _GM_ICON('chart-column'), action: viaDetail('gallery-edit-direct-btn') } : null,
    _isVisual(img) ? { label: 'Edit with agent', icon: _GM_ICON(CONCEPT.ai), action: async () => {
      const be = await import('../ui/boot/lazyModules.js').then(L => L.importRetry(new URL('../vault/blockEdit.js', import.meta.url).href));
      const info = await be.visualInfo(img.id, { title: img.name || 'Gallery image' });
      if (info) be.openAgentEdit(info);
      else window.uiModule?.showToast?.('This image has no visual spec to edit');
    } } : null,
    _isVisual(img) ? { label: 'Edit pixels', icon: _GM_ICON('pen-tool'), action: viaDetail('gallery-edit-btn') } : null,
    _isVisual(img) ? { label: 'Save as template', icon: _GM_ICON('layout-template'), action: () => import('./visualLibrary.js').then(m => m.saveAsTemplate(img)).then(() => _refreshCreateMine()) } : null,
    _isVisual(img) && /\.svg(?:$|[?&#])/i.test(String(img.vault_path || img.url || '')) ? { label: 'Export Lottie', icon: _GM_ICON(CONCEPT.download), action: () => {
      const a = document.createElement('a');
      a.href = `/api/visuals/${encodeURIComponent(img.id)}/export?fmt=lottie`;
      a.download = '';
      document.body.appendChild(a); a.click(); a.remove();
    } } : null,
    isVideoRender(img) ? { label: 'Open in timeline', icon: _GM_ICON('clapperboard'), action: () => openInTimeline(img) } : null,
    !_isVideoUrl(img.url) ? { label: 'Auto-rig…', icon: _GM_ICON('bone'), action: () => import('./autoRig.js').then(m => m.openAutoRig(img, card)) } : null,
    isVideoRender(img) ? { label: 'Render again', icon: _GM_ICON('refresh-cw'), action: () => renderAgain(img) } : null,
    { label: 'Insert into wiki page...', icon: WIKI_PAGE_ICON, action: () => _insertIntoWiki(img) },
    { label: 'Move to album…', icon: _GM_ICON('folder-plus'), action: () => _addToAlbum([img.id]) },
    _userAlbum() && img.album_id === _activeAlbum ? { label: 'Remove from album', icon: _GM_ICON('folder-minus'), action: () => _removeFromAlbum([img.id]) } : null,
    _manualOrder() ? { label: 'Move earlier', icon: _GM_ICON('arrow-left'), action: () => _moveInOrder(img.id, -1) } : null,
    _manualOrder() ? { label: 'Move later', icon: _GM_ICON('arrow-right'), action: () => _moveInOrder(img.id, 1) } : null,
    img.album_id ? { label: 'Set as album cover', icon: _GM_ICON('image'), action: viaDetail('gallery-set-cover-btn') } : null,
    { label: 'Select', icon: SELECT_MENU_ICON, action: () => photoSelect.enterWith(card.dataset.id) },
    { label: 'Move to Trash', danger: true, icon: _GM_ICON(CONCEPT.trash), action: () => _confirmDeletePhoto(img) },
  ].filter(Boolean);
}
function _albumMenuItems(card) {
  return [
    { label: 'Open', icon: _GM_ICON('eye'), action: () => card.click() },
    ...itemsFromDropdown(card.querySelector('.gallery-album-menu-pop')),
  ];
}
registerContextMenu('#gallery-albums-container .gallery-album-card[data-album]', _albumMenuItems, {
  skip: () => albumSelect.isActive(),
});
registerContextMenu('#gallery-grid .gallery-card[data-id]', _tileMenuItems, {
  order: true,
  longPress: false,
  skip: () => document.body.classList.contains('gallery-selecting'),
});

// ── Detail overlay ──────────────────────────────────────────────

function _openDetail(img, { step = 'push' } = {}) {
  const detail = document.getElementById('gallery-detail');
  if (!detail) return;

  const _dateObj = img.taken_at ? parseTime(img.taken_at, { wall: true }) : parseTime(img.created_at);
  const _relAgo = (d) => {
    if (!d || isNaN(d.getTime())) return '';
    const secs = (Date.now() - d.getTime()) / 1000;
    if (secs < 0) return '';
    if (secs < 60) return 'just now';
    if (secs < 3600) { const m = Math.floor(secs / 60); return `${m} minute${m !== 1 ? 's' : ''} ago`; }
    if (secs < 86400) { const h = Math.floor(secs / 3600); return `${h} hour${h !== 1 ? 's' : ''} ago`; }
    if (secs < 86400 * 7) { const d2 = Math.floor(secs / 86400); return `${d2} day${d2 !== 1 ? 's' : ''} ago`; }
    if (secs < 86400 * 30) { const w = Math.floor(secs / (86400 * 7)); return `${w} week${w !== 1 ? 's' : ''} ago`; }
    if (secs < 86400 * 365) { const mo = Math.floor(secs / (86400 * 30)); return `${mo} month${mo !== 1 ? 's' : ''} ago`; }
    const y = Math.floor(secs / (86400 * 365));
    return `${y} year${y !== 1 ? 's' : ''} ago`;
  };
  const date = _dateObj
    ? `${fmtDateTime(_dateObj)}<span class="gallery-date-rel"> (${_relAgo(_dateObj)})</span>`
    : 'Unknown';
  const userTags = img.user_tags || img.tags || '';
  const aiTags = img.ai_tags || '';
  const dims = img.width && img.height ? `${img.width} x ${img.height}` : (img.size || 'Unknown');
  const fileSize = img.file_size ? _humanSize(img.file_size) : '';
  const fallbackName = (img.filename || '').replace(/^\d{4,}[_-]/, '').replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ').trim();
  const displayTitle = (img.prompt || img.caption || fallbackName || 'Photo').trim();
  const sourceLabel = img.source_label || (img.model === 'imported' ? 'Imported' : (img.model || (img.source === 'wiki' ? 'Wiki' : 'Unknown')));
  const sessionLabel = img.session_name || (img.session_id ? 'Source chat' : '');
  let editedHtml = '';
  if (img.updated_at && img.created_at) {
    const u = parseTime(img.updated_at);
    const c = parseTime(img.created_at);
    if (u && c && (u.getTime() - c.getTime() > 10000)) {
      editedHtml = `<div class="gallery-detail-section"><label>Edited</label><div>${fmtDateTime(u)}<span class="gallery-date-rel"> (${_relAgo(u)})</span></div></div>`;
    }
  }

  detail.innerHTML = `
    <div class="gallery-detail-header">
      <button class="gallery-detail-back" id="gallery-detail-back">&larr; Back</button>
      <div class="gallery-detail-title" title="${_esc(displayTitle)}">${_esc(displayTitle)}</div>
      <div style="flex:1"></div>
      <button class="gallery-detail-back" id="gallery-edit-direct-btn" title="${_isVisual(img) ? 'Edit the visual\'s fields' : 'Edit (E)'}" aria-label="${_isVisual(img) ? 'Edit visual' : 'Edit photo'}" style="display:inline-flex;align-items:center;gap:4px;">
        ${icon('pen-tool', { size: 12 })}
        Edit
      </button>
      <button class="gallery-detail-back" id="gallery-detail-view-btn" title="Open in the viewer: play, step frames, zoom, fullscreen, point out to the agent" aria-label="Open in the viewer" style="display:inline-flex;align-items:center;gap:4px;">
        ${icon('maximize', { size: 12 })}
        View
      </button>
      <button class="gallery-detail-back" id="gallery-download-btn" title="Download" aria-label="Download photo" style="display:inline-flex;align-items:center;gap:4px;">
        ${icon('download', { size: 12 })}
        Download
      </button>
      <button class="gallery-detail-back gallery-detail-fav-header${img.favorite ? ' active' : ''}" id="gallery-detail-fav-header" title="${img.favorite ? 'Unfavourite' : 'Favourite'}" aria-label="Favourite" aria-pressed="${img.favorite ? 'true' : 'false'}" style="display:inline-flex;align-items:center;justify-content:center;padding:4px 8px;">
        ${icon(CONCEPT.favourite, { size: 14, fill: !!img.favorite })}
      </button>
      <div class="gallery-detail-menu-wrap">
        <button class="gallery-detail-action gallery-detail-menu-btn" id="gallery-detail-menu-btn" title="More actions" aria-label="More actions">
          ${icon('ellipsis', { size: 14 })}
        </button>
        <div class="gallery-detail-menu dropdown" id="gallery-detail-menu" hidden>
          <button class="dropdown-item-compact" id="gallery-chat-photo-btn">
            <span class="dropdown-icon">${icon('message-square', { size: 14 })}</span>
            ${img.session_id ? 'Open chat' : 'Discuss in chat'}
          </button>
          <button class="dropdown-item-compact" id="gallery-fav-detail">
            <span class="dropdown-icon">${icon(CONCEPT.favourite, { size: 14, fill: !!img.favorite })}</span>
            <span class="gallery-fav-detail-label">${img.favorite ? 'Favourited' : 'Favourite'}</span>
          </button>
          <button class="dropdown-item-compact" id="gallery-ai-tag-btn" data-mode="${aiTags ? 'clear' : 'tag'}">
            <span class="dropdown-icon">${icon('tag', { size: 14 })}</span>
            ${aiTags ? 'Clear AI tags' : 'AI tag'}
          </button>
          ${img.album_id ? `<button class="dropdown-item-compact" id="gallery-set-cover-btn">
            <span class="dropdown-icon">${icon('images', { size: 14 })}</span>
            Set as album cover
          </button>` : ''}
          ${_isVisual(img) ? `<button class="dropdown-item-compact" id="gallery-edit-btn" title="Open the rendered image in the pixel editor">
            <span class="dropdown-icon">${icon('pen-tool', { size: 14 })}</span>
            Edit pixels
          </button>` : ''}
          ${_isVisual(img) ? `<button class="dropdown-item-compact" id="gallery-save-template-btn" title="Reuse this visual with new text and pictures (Create > My templates)">
            <span class="dropdown-icon">${icon('layout-template', { size: 14 })}</span>
            Save as template
          </button>` : ''}
          ${isVideoRender(img) ? `<button class="dropdown-item-compact" id="gallery-video-timeline-btn" title="Put its edit list back on the video timeline">
            <span class="dropdown-icon">${icon('clapperboard', { size: 14 })}</span>
            Open in timeline
          </button>
          <button class="dropdown-item-compact" id="gallery-video-rerender-btn" title="Render the kept edit list again into a new video">
            <span class="dropdown-icon">${icon('refresh-cw', { size: 14 })}</span>
            Render again
          </button>` : ''}
          ${!_isVideoUrl(img.url) ? `<button class="dropdown-item-compact" id="gallery-autorig-btn" title="Cut this character into parts with joints: a rig the agent can animate">
            <span class="dropdown-icon">${icon('bone', { size: 14 })}</span>
            Auto-rig…
          </button>` : ''}
          <button class="dropdown-item-compact" id="gallery-wiki-insert-btn">
            <span class="dropdown-icon">${WIKI_PAGE_ICON}</span>
            Insert into wiki page...
          </button>
          <div class="dropdown-divider"></div>
          <button class="dropdown-item-compact dropdown-item-danger" id="gallery-delete-btn">
            <span class="dropdown-icon">${icon('trash-2', { size: 14 })}</span>
            Move to Trash
          </button>
        </div>
      </div>
    </div>
    <div class="gallery-detail-body">
      <div class="gallery-detail-image" id="gallery-detail-image-wrap" style="position:relative">
        <button class="gallery-detail-rotate gallery-detail-rotate-ccw" id="gallery-rotate-ccw-btn" title="Rotate 90° counter-clockwise" aria-label="Rotate left">
          ${icon('rotate-ccw', { size: 18 })}
        </button>
        <button class="gallery-detail-rotate gallery-detail-rotate-cw" id="gallery-rotate-btn" title="Rotate 90° clockwise" aria-label="Rotate right">
          ${icon('refresh-cw', { size: 18 })}
        </button>
        <button class="gallery-detail-nav gallery-detail-nav-prev" id="gallery-detail-prev" title="Previous (←)" aria-label="Previous">
          ${icon('chevron-left', { size: 24 })}
        </button>
        <div class="gallery-detail-img-frame">
          ${_isVideoUrl(img.url)
            ? `<video id="gallery-detail-img" src="${_esc(img.url)}" controls preload="metadata" playsinline></video>`
            : `<img id="gallery-detail-img" src="${_esc(img.url)}" alt="${_esc(img.prompt)}" />`}
          <div id="gallery-detail-face-overlay" style="position:absolute;top:0;left:0;width:100%;height:100%;pointer-events:none"></div>
        </div>
        <button class="gallery-detail-nav gallery-detail-nav-next" id="gallery-detail-next" title="Next (→)" aria-label="Next">
          ${icon('chevron-right', { size: 24 })}
        </button>
      </div>
      <div class="gallery-detail-sidebar">
        <div class="gallery-detail-inspector-head">
          <div class="gallery-detail-inspector-title">${_esc(displayTitle)}</div>
        </div>
        <div class="gallery-detail-section">
          <label>Name</label>
          <div class="gallery-name-wrap">
            <input type="text" class="gallery-detail-name-input" id="gallery-detail-name-input"
              value="${_esc(img.prompt || '')}" placeholder="Untitled photo (press Enter to save)" />
            ${icon('corner-down-left', { size: 13, cls: 'gallery-name-enter' })}
          </div>
        </div>
        ${img.caption ? `<div class="gallery-detail-section"><label>Caption</label><div class="gallery-detail-prompt">${_esc(img.caption)}</div></div>` : ''}
        ${img.prompt && img.model && img.model !== 'imported' && !String(img.model).startsWith('make_visual:') ? `<div class="gallery-detail-section gallery-detail-prompt-section"><label>Prompt</label><div class="gallery-detail-prompt">${_esc(img.prompt)}</div><div class="gallery-detail-mini-actions"><button class="gallery-detail-mini-btn" id="gallery-detail-copy-prompt">${icon('copy', { size: 11 })}Copy</button><button class="gallery-detail-mini-btn" id="gallery-detail-reuse-prompt">${icon('images', { size: 11 })}Reuse in chat</button></div></div>` : ''}
        <div class="gallery-detail-meta-grid">
          <div class="gallery-detail-meta-card"><span>Date</span><strong>${date}</strong></div>
          <div class="gallery-detail-meta-card"><span>Size</span><strong>${dims}${fileSize ? ` · ${fileSize}` : ''}</strong></div>
          <div class="gallery-detail-meta-card"><span>Source</span><strong>${_esc(sourceLabel)}</strong></div>
          ${sessionLabel ? `<div class="gallery-detail-meta-card"><span>Chat</span><strong>${img.session_id ? `<button class="gallery-detail-inline-link" id="gallery-detail-source-link">${_esc(sessionLabel)}</button>` : _esc(sessionLabel)}</strong></div>` : ''}
        </div>
        ${editedHtml}
        ${img.camera ? `<div class="gallery-detail-section"><label>Camera</label><div>${_esc(img.camera)}</div></div>` : ''}
        ${img.gps ? `<div class="gallery-detail-section"><label>Location</label><div>${img.gps.lat}, ${img.gps.lng}</div></div>` : ''}
        ${aiTags ? `<div class="gallery-detail-section"><label>AI tags</label><div class="gallery-ai-tags">${aiTags.split(',').map(t => t.trim()).filter(Boolean).map(t => `<button class="gallery-ai-chip gallery-aitag-chip" data-tag-filter="${_esc(t)}" title="AI-generated tag — click to filter to photos tagged “${_esc(t)}”"><span class="gallery-aitag-mark" aria-hidden="true">${icon('sparkles', { size: 8 })}</span>${_esc(t)}</button>`).join('')}</div></div>` : ''}
        <div class="gallery-detail-section">
          <label>Tags</label>
          <div class="gallery-ai-tags" id="gallery-user-tag-chips">${userTags.split(',').map(t => t.trim()).filter(Boolean).map(t => `<button class="gallery-ai-chip gallery-user-chip" data-tag-filter="${_esc(t)}" title="Filter to photos tagged “${_esc(t)}”">${_esc(t)}<span class="gallery-tag-x" title="Remove tag" aria-label="Remove tag">${CLOSE_ICON}</span></button>`).join('')}</div>
          <div class="gallery-tag-input-wrap">
            <input type="text" class="gallery-tag-input" id="gallery-tag-input"
              value="" placeholder="Add a tag" title="Type a tag and press Enter to add it" />
            <span class="gallery-tag-enter-hint" aria-hidden="true">↵</span>
          </div>
        </div>
        <div class="gallery-detail-section">
          <label>Album</label>
          <select id="gallery-detail-album" class="gallery-tag-input" style="padding:4px 6px;">
            <option value="">None</option>
            ${_albums.filter(a => !a.builtin).map(a => `<option value="${_esc(a.id)}" ${img.album_id === a.id ? 'selected' : ''}>${_esc(a.name)}</option>`).join('')}
          </select>
        </div>
        <div class="gallery-detail-section gallery-detail-wiki" id="gallery-detail-wiki-section" hidden></div>
        <div class="gallery-detail-section" id="gallery-detail-people-section" style="display:none">
          <label>People in this photo</label>
          <div id="gallery-detail-people-list" class="gallery-detail-people"></div>
        </div>
      </div>
    </div>
  `;
  detail.style.display = 'flex';
  _detailEscSync?.();
  _detailId = img.id;
  if (step === 'push') _pushGalleryView();
  else _replaceGalleryView();

  document.getElementById('gallery-detail-back').addEventListener('click', () => {
    detail.style.display = 'none';
    _detailEscSync?.();
    _pushGalleryView();
  });

  const _openSourceChat = async () => {
    if (!img.session_id) return false;
    closeGallery();
    try {
      await sessionModule.selectSession(img.session_id);
      return true;
    } catch (e) {
      console.error('Open source chat failed:', e);
      uiModule.showError && uiModule.showError('Could not open source chat');
      return false;
    }
  };

  document.getElementById('gallery-chat-photo-btn')?.addEventListener('click', async () => {
    if (img.session_id) {
      await _openSourceChat();
      return;
    }

    try {
      const dcRes = await fetch('/api/default-chat', { credentials: 'same-origin' });
      const dc = await dcRes.json();
      if (!dc?.endpoint_url || !dc?.model) {
        uiModule.showError && uiModule.showError('Pick a chat model first');
        return;
      }
      sessionModule.createDirectChat(dc.endpoint_url, dc.model, dc.endpoint_id);
      closeGallery();
      const res = await fetch(img.url, { credentials: 'same-origin' });
      if (!res.ok) throw new Error('image fetch ' + res.status);
      const blob = await res.blob();
      const name = img.filename || 'gallery-photo.jpg';
      const file = new File([blob], name, { type: blob.type || 'image/jpeg' });
      fileHandlerModule.addFiles([file]);
      const input = document.getElementById('message');
      if (input) {
        input.value = 'Let’s discuss this photo.';
        input.dispatchEvent(new Event('input'));
        input.focus();
      }
    } catch (e) {
      console.error('Discuss photo failed:', e);
      uiModule.showError && uiModule.showError('Could not start photo chat');
    }
  });

  document.getElementById('gallery-detail-source-link')?.addEventListener('click', _openSourceChat);
  document.getElementById('gallery-detail-copy-prompt')?.addEventListener('click', async (event) => {
    const text = img.prompt || '';
    if (!text) return;
    const button = event.currentTarget;
    try {
      await uiModule.copyToClipboard(text);
      const original = button.innerHTML;
      button.textContent = 'Copied';
      button.disabled = true;
      setTimeout(() => {
        button.innerHTML = original;
        button.disabled = false;
      }, 1200);
    } catch (_) {
      uiModule.showError && uiModule.showError('Could not copy prompt');
    }
  });
  document.getElementById('gallery-detail-reuse-prompt')?.addEventListener('click', async () => {
    const input = document.getElementById('message');
    if (!input || !img.prompt) return;
    try {
      const res = await fetch(img.url, { credentials: 'same-origin' });
      if (!res.ok) throw new Error(`image fetch ${res.status}`);
      const blob = await res.blob();
      const file = new File([blob], img.filename || 'gallery-image.png', {
        type: blob.type || 'image/png',
      });
      fileHandlerModule.addFiles([file]);
      closeGallery();
      input.value = img.prompt;
      input.dispatchEvent(new Event('input'));
      input.focus();
    } catch (error) {
      console.error('Reuse gallery image failed:', error);
      uiModule.showError && uiModule.showError('Could not attach gallery image');
    }
  });

  const _removeUserTag = async (tag, chip) => {
    const existing = (img.user_tags || img.tags || '').split(',').map(t => t.trim()).filter(Boolean);
    const remaining = existing.filter(e => e.toLowerCase() !== String(tag).toLowerCase());
    const cleaned = remaining.join(', ');
    const ok = await _patchImage(img.id, { tags: cleaned });
    if (!ok) { if (uiModule) uiModule.showError('Failed to remove tag'); return; }
    img.tags = cleaned;
    img.user_tags = cleaned;
    chip.remove();
  };
  detail.querySelectorAll('[data-tag-filter]').forEach(chip => {
    chip.addEventListener('click', (e) => {
      e.stopPropagation();
      if (e.target.closest('.gallery-tag-x')) { _removeUserTag(chip.dataset.tagFilter, chip); return; }
      const tag = chip.dataset.tagFilter;
      if (!tag) return;
      if (!_activeTags.includes(tag)) _activeTags.push(tag);
      _activeAlbum = null;
      _favoritesOnly = false;
      detail.style.display = 'none';
      _showPhotosTab('images');
      _fetchLibrary(false);
      _renderAlbums();
    });
  });

  const menuBtn = document.getElementById('gallery-detail-menu-btn');
  const menu = document.getElementById('gallery-detail-menu');
  if (menuBtn && menu) {
    const _setMenu = (show) => { menu.hidden = !show; menu.style.display = show ? 'block' : 'none'; };
    _setMenu(false);
    menuBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      _setMenu(menu.hidden);
    });
    menu.addEventListener('click', () => { _setMenu(false); });
    document.addEventListener('click', (e) => {
      if (!menu.hidden && !menu.contains(e.target) && e.target !== menuBtn) _setMenu(false);
    });
  }

  const _toggleDetailFavorite = async () => {
    const res = await fetch(`${API_BASE}/api/gallery/${img.id}/favorite`, {
      method: 'POST', credentials: 'same-origin',
    });
    const data = await res.json();
    if (!data.ok) return;
    img.favorite = data.favorite;
    const menuItem = document.getElementById('gallery-fav-detail');
    if (menuItem) menuItem.innerHTML = `<span class="dropdown-icon">${_heartSvg(!!data.favorite, 14)}</span><span class="gallery-fav-detail-label">${data.favorite ? 'Favourited' : 'Favourite'}</span>`;
    const headerBtn = document.getElementById('gallery-detail-fav-header');
    if (headerBtn) {
      headerBtn.setAttribute('aria-pressed', data.favorite ? 'true' : 'false');
      headerBtn.setAttribute('title', data.favorite ? 'Unfavourite' : 'Favourite');
      const svg = headerBtn.querySelector('svg');
      if (svg) svg.setAttribute('fill', data.favorite ? 'currentColor' : 'none');
    }
  };
  document.getElementById('gallery-fav-detail').addEventListener('click', _toggleDetailFavorite);
  document.getElementById('gallery-detail-fav-header')?.addEventListener('click', _toggleDetailFavorite);

  document.getElementById('gallery-ai-tag-btn').addEventListener('click', async (e) => {
    const clearMode = e.currentTarget.dataset.mode === 'clear';
    const stage = document.getElementById('gallery-detail-image-wrap') || document.getElementById('gallery-detail-img')?.parentElement;
    let overlay = null, spinner = null;
    if (stage) {
      overlay = document.createElement('div');
      overlay.style.cssText = 'position:absolute;inset:0;display:flex;flex-direction:column;gap:8px;align-items:center;justify-content:center;background:color-mix(in srgb, var(--bg) 55%, transparent);z-index:5;';
      try {
        spinner = spinnerModule.createWhirlpool(36);
        spinner.element.style.cssText = 'width:36px;height:36px;margin:0;';
        overlay.appendChild(spinner.element);
        const label = document.createElement('div');
        label.textContent = clearMode ? 'Clearing…' : 'AI tagging…';
        label.style.cssText = 'font-size:var(--text-xs);opacity:0.7;';
        overlay.appendChild(label);
      } catch (_) { overlay.textContent = clearMode ? 'Clearing…' : 'AI tagging…'; }
      if (getComputedStyle(stage).position === 'static') stage.style.position = 'relative';
      stage.appendChild(overlay);
    }
    const cleanup = () => { try { spinner?.destroy?.(); } catch {} overlay?.remove(); };
    try {
      const url = clearMode
        ? `${API_BASE}/api/gallery/clear-ai-tags?image_id=${encodeURIComponent(img.id)}`
        : `${API_BASE}/api/gallery/${img.id}/ai-tag`;
      const res = await fetch(url, { method: 'POST', credentials: 'same-origin' });
      const data = await res.json();
      cleanup();
      if (data.ok) {
        img.ai_tags = clearMode ? '' : data.ai_tags;
        if (clearMode) {
          showUndoToast('AI tags cleared', data.run ? [data.run] : [], {
            onUndone: async () => {
              await _fetchLibrary(false);
              const back = _items.find(i => i.id === img.id);
              if (back && _detailId === img.id) _openDetail(back, { step: 'replace' });
            },
          });
        } else uiModule.showToast('AI tags added');
        _openDetail(img, { step: 'replace' });
      } else {
        uiModule.showError(data.error || (clearMode ? 'Clear failed' : 'AI tagging failed'));
      }
    } catch (e2) {
      cleanup();
      uiModule.showError(clearMode ? 'Clear failed' : 'AI tagging failed');
    }
  });

  const _openViewer = () => import('../ui/boot/lazyModules.js')
    .then(L => L.importRetry(new URL('./mediaViewer.js', import.meta.url).href))
    .then(m => m.openMediaViewer({ url: img.url, name: displayTitle, mime: img.mime || '',
      source: `gallery:${img.id}`, origin: 'gallery' }))
    .catch(err => uiModule.showError?.('Could not open the viewer: ' + (err?.message || err)));
  document.getElementById('gallery-detail-view-btn')?.addEventListener('click', _openViewer);
  document.getElementById('gallery-detail-img')?.addEventListener('dblclick', _openViewer);
  document.getElementById('gallery-download-btn').addEventListener('click', async () => {
    try {
      const res = await fetch(img.url, { credentials: 'same-origin' });
      const blob = await res.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = objUrl;
      a.download = img.filename || `image-${img.id}.png`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
    } catch (e) {
      const a = document.createElement('a');
      a.href = img.url;
      a.download = img.filename || `image-${img.id}.png`;
      document.body.appendChild(a);
      a.click();
      a.remove();
    }
  });

  const _imgEl = document.getElementById('gallery-detail-img');
  const _frame = detail.querySelector('.gallery-detail-img-frame');
  if (_imgEl && _frame && _imgEl.tagName === 'IMG' && !_imgEl.complete) {
    const ld = document.createElement('div');
    ld.style.cssText = 'position:absolute;inset:0;display:flex;align-items:center;justify-content:center;background:color-mix(in srgb, var(--bg) 40%, transparent);z-index:4;pointer-events:none;border-radius:6px;';
    let _sp = null;
    try { _sp = spinnerModule.createWhirlpool(34); _sp.element.style.cssText = 'width:34px;height:34px;margin:0;'; ld.appendChild(_sp.element); } catch (_) {}
    _frame.appendChild(ld);
    const _done = () => { try { _sp?.destroy?.(); } catch {} ld.remove(); };
    _imgEl.addEventListener('load', _done, { once: true });
    _imgEl.addEventListener('error', _done, { once: true });
  }

  const curIdx = _items.findIndex(i => i.id === img.id);
  const prevBtn = document.getElementById('gallery-detail-prev');
  const nextBtn = document.getElementById('gallery-detail-next');
  if (curIdx <= 0) prevBtn.classList.add('gallery-detail-nav-disabled');
  if (curIdx < 0 || curIdx >= _items.length - 1) nextBtn.classList.add('gallery-detail-nav-disabled');

  prevBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (curIdx > 0) _openDetail(_items[curIdx - 1], { step: 'replace' });
  });
  nextBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (curIdx >= 0 && curIdx < _items.length - 1) _openDetail(_items[curIdx + 1], { step: 'replace' });
  });

  const wrap = document.getElementById('gallery-detail-image-wrap');
  if (wrap) {
    let sx = 0, sy = 0, st = 0, tracking = false;
    wrap.addEventListener('touchstart', (e) => {
      if (e.touches.length !== 1) { tracking = false; return; }
      if (e.target.closest('video, button')) { tracking = false; return; }
      const t = e.touches[0];
      sx = t.clientX; sy = t.clientY; st = Date.now();
      tracking = true;
    }, { passive: true });
    wrap.addEventListener('touchend', (e) => {
      if (!tracking) return;
      tracking = false;
      const t = e.changedTouches[0];
      const dx = t.clientX - sx;
      const dy = t.clientY - sy;
      const dt = Date.now() - st;
      if (dt > 800) return;
      if (Math.abs(dx) < 40) return;
      if (Math.abs(dx) < Math.abs(dy) * 1.2) return;
      if (dx < 0 && curIdx < _items.length - 1) _openDetail(_items[curIdx + 1], { step: 'replace' });
      else if (dx > 0 && curIdx > 0) _openDetail(_items[curIdx - 1], { step: 'replace' });
    }, { passive: true });
  }

  const _openInEditor = () => {
    try {
      const baseFilename = (img.filename || '').replace(/\.[^.]+$/, '');
      const label = img.prompt?.trim() || baseFilename || 'Photo';
      openInEditor(img.url, img.id, label);
    } catch (e) {
      console.error('[edit] failed:', e);
      if (uiModule) uiModule.showError(errorText(e, 'The editor could not be opened.'));
    }
  };
  const _openVisualForm = () => {
    document.getElementById('gallery-detail-menu')?.setAttribute('hidden', '');
    _openCreateTab((container, mod) => mod.openVisualEditor(container, img.id, _createOpts()));
  };
  document.getElementById('gallery-edit-btn')?.addEventListener('click', () => {
    document.getElementById('gallery-detail-menu')?.setAttribute('hidden', '');
    _openInEditor();
  });
  document.getElementById('gallery-edit-direct-btn')?.addEventListener('click', _isVisual(img) ? _openVisualForm : _openInEditor);
  document.getElementById('gallery-autorig-btn')?.addEventListener('click', () => {
    document.getElementById('gallery-detail-menu')?.setAttribute('hidden', '');
    import('./autoRig.js').then(m => m.openAutoRig(img, document.getElementById('gallery-detail-img')));
  });
  document.getElementById('gallery-save-template-btn')?.addEventListener('click', () => {
    document.getElementById('gallery-detail-menu')?.setAttribute('hidden', '');
    import('./visualLibrary.js').then(m => m.saveAsTemplate(img)).then(() => _refreshCreateMine());
  });

  const _rotate = async (angle) => {
    const stage = document.querySelector('.gallery-detail-img-stage') || document.getElementById('gallery-detail-img')?.parentElement;
    let overlay = null;
    let spinner = null;
    if (stage) {
      overlay = document.createElement('div');
      overlay.className = 'gallery-detail-rotate-loading';
      overlay.style.cssText = 'position:absolute;inset:0;display:flex;align-items:center;justify-content:center;background:color-mix(in srgb, var(--bg) 55%, transparent);z-index:5;pointer-events:none;';
      try {
        spinner = spinnerModule.createWhirlpool(36);
        spinner.element.style.cssText = 'width:36px;height:36px;margin:0;';
        overlay.appendChild(spinner.element);
      } catch (_) { overlay.textContent = 'Rotating…'; }
      if (getComputedStyle(stage).position === 'static') stage.style.position = 'relative';
      stage.appendChild(overlay);
    }
    const cleanup = () => {
      try { spinner?.destroy?.(); } catch {}
      overlay?.remove();
    };
    try {
      const r = await fetch(`${API_BASE}/api/gallery/${img.id}/rotate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ angle }),
      });
      if (!r.ok) {
        cleanup();
        if (isImageFailure(r)) {
          let text = '';
          try { text = (await r.json()).detail || ''; } catch (_) {}
          if (await askImageRetry(`Rotate failed. ${text}`.trim())) await _rotate(angle);
          return;
        }
        uiModule.showError('Rotate failed');
        return;
      }
      const imgEl = document.getElementById('gallery-detail-img');
      if (imgEl) {
        const newSrc = img.url + (img.url.includes('?') ? '&' : '?') + 't=' + Date.now();
        await new Promise((resolve) => {
          imgEl.onload = imgEl.onerror = () => { imgEl.onload = null; imgEl.onerror = null; resolve(); };
          imgEl.src = newSrc;
        });
      }
      cleanup();
      uiModule.showToast('Rotated');
      _fetchLibrary(false);
    } catch (e) {
      cleanup();
      uiModule.showError('Rotate failed');
    }
  };
  document.getElementById('gallery-rotate-btn')?.addEventListener('click', () => _rotate(90));
  document.getElementById('gallery-rotate-ccw-btn')?.addEventListener('click', () => _rotate(-90));

  document.getElementById('gallery-set-cover-btn')?.addEventListener('click', async () => {
    if (!img.album_id) return;
    try {
      const r = await fetch(`${API_BASE}/api/gallery/albums/${img.album_id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ cover_id: img.id }),
      });
      if (r.ok) {
        uiModule.showToast('Album cover updated');
        await _fetchAlbums();
      } else {
        uiModule.showError('Failed to set cover');
      }
    } catch (e) {
      uiModule.showError('Failed to set cover');
    }
  });

  const _wikiSection = document.getElementById('gallery-detail-wiki-section');
  wikiGallery.renderUsage(_wikiSection, img, {});
  document.getElementById('gallery-wiki-insert-btn')?.addEventListener('click', () => {
    document.getElementById('gallery-detail-menu')?.setAttribute('hidden', '');
    _insertIntoWiki(img, () => wikiGallery.renderUsage(_wikiSection, img, {}));
  });
  for (const [id, fn] of [['gallery-video-timeline-btn', openInTimeline], ['gallery-video-rerender-btn', renderAgain]]) {
    document.getElementById(id)?.addEventListener('click', () => {
      document.getElementById('gallery-detail-menu')?.setAttribute('hidden', '');
      fn(img);
    });
  }

  document.getElementById('gallery-delete-btn').addEventListener('click', async () => {
    if (!await _confirmDeletePhoto(img)) return;
    detail.style.display = 'none';
  });

  const _nameInput = document.getElementById('gallery-detail-name-input');
  if (_nameInput) {
    const _saveName = async () => {
      const newName = _nameInput.value.trim();
      if (newName === (img.prompt || '')) return;
      try {
        await apiJson(`${API_BASE}/api/gallery/${img.id}/rename`, { method: 'POST', body: { name: newName }, fallback: 'Failed to rename' });
        img.prompt = newName;
        if (uiModule) uiModule.showToast('Renamed');
        window.dispatchEvent(new CustomEvent('gallery-refresh'));
      } catch (e) {
        if (uiModule) uiModule.showError(e.message || 'Failed to rename');
      }
    };
    _nameInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); _saveName(); _nameInput.blur(); }
    });
    _nameInput.addEventListener('blur', _saveName);
  }
  const _tagInput = document.getElementById('gallery-tag-input');
  if (_tagInput) {
    const _wireTagChip = (chip) => {
      chip.addEventListener('click', (e) => {
        e.stopPropagation();
        if (e.target.closest('.gallery-tag-x')) { _removeUserTag(chip.dataset.tagFilter, chip); return; }
        const tag = chip.dataset.tagFilter;
        if (!tag) return;
        if (!_activeTags.includes(tag)) _activeTags.push(tag);
        _activeAlbum = null;
        _favoritesOnly = false;
        detail.style.display = 'none';
        _showPhotosTab('images');
        _fetchLibrary(false);
        _renderAlbums();
      });
    };
    const _addTags = async () => {
      const newTags = _tagInput.value.split(',').map(t => t.trim().replace(/^#+/, '').trim()).filter(Boolean);
      _tagInput.value = '';
      if (!newTags.length) return;
      const existing = (img.user_tags || img.tags || '').split(',').map(t => t.trim()).filter(Boolean);
      const merged = existing.slice();
      const added = [];
      for (const t of newTags) {
        if (!merged.some(e => e.toLowerCase() === t.toLowerCase())) { merged.push(t); added.push(t); }
      }
      if (!added.length) return;
      const cleaned = merged.join(', ');
      const ok = await _patchImage(img.id, { tags: cleaned });
      if (!ok) { if (uiModule) uiModule.showError('Failed to save tags'); return; }
      img.tags = cleaned;
      img.user_tags = cleaned;
      const chips = document.getElementById('gallery-user-tag-chips');
      if (chips) {
        added.forEach(t => {
          const b = document.createElement('button');
          b.className = 'gallery-ai-chip gallery-user-chip';
          b.dataset.tagFilter = t;
          b.title = `Filter to photos tagged “${t}”`;
          b.textContent = t;
          const x = document.createElement('span');
          x.className = 'gallery-tag-x';
          x.title = 'Remove tag';
          x.setAttribute('aria-label', 'Remove tag');
          x.innerHTML = CLOSE_ICON;
          b.appendChild(x);
          chips.appendChild(b);
          _wireTagChip(b);
        });
      }
    };
    _tagInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); _addTags(); }
    });
    _tagInput.addEventListener('blur', () => { if (_tagInput.value.trim()) _addTags(); });
  }

  document.getElementById('gallery-detail-album').addEventListener('change', async (e) => {
    const albumId = e.target.value;
    const ok = await _patchImage(img.id, { album_id: albumId || '' });
    if (!ok) { uiModule.showError('Failed to update album'); return; }
    img.album_id = albumId || null;
    uiModule.showToast(albumId ? 'Added to album' : 'Removed from album');
    _fetchAlbums();
  });
}


// ── Open / Close ────────────────────────────────────────────────

const GALLERY_ICON = icon('images', { size: 14 });

async function _onGalleryCloseClick() {
  if (isEditorOpen()) {
    if (!(await _confirmDiscardEdit())) return;
    window.__galleryAllowCloseEditor = true;
  }
  closeStudio();
}

import * as Modals from '../ui/window/modalManager.js';
import { relTime } from '../ui/widgets/relTime.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { trackWork, BACKSTOP_MS as STATUS_BACKSTOP_MS } from '../ui/widgets/statusChip.js';
import { subscribe as liveSubscribe, touches as liveTouches } from '../ui/live.js';
import { placeNear } from '../ui/widgets/placement.js';
import { lazyOpen } from '../ui/boot/lazyOpen.js';

const STUDIO_TABS = ['create', 'editor', 'library', 'tagging'];
const PHOTO_TABS = ['albums', 'images'];
let _studioOpen = false;
let _studioSelEsc = null;  // drafts select Escape layer (Studio)
let _pendingPhotosTab = null;
let _photosOff = null;
const STUDIO_ICON = icon(CONCEPT.gallery, { size: 14 });

function raiseStudio() { const m = document.getElementById('gallery-modal'); if (m) raiseWindow(m); }
function _photosRoot() { return document.getElementById('gallery-photos'); }
function _studioModal() { return document.getElementById('gallery-modal'); }

/** Photos tab button (albums / images) or Studio tab button, wherever it is mounted. */
function _tabBtn(name) {
  const root = PHOTO_TABS.includes(name) ? _photosRoot() : _studioModal();
  return root?.querySelector(`.gallery-tab[data-tab="${CSS.escape(name)}"]`) || null;
}

/** Escape layer for a pane inside another window (Library): `when` active, front window holds `scope`. */
function _paneEscapeLayer(scope, when, dismiss) {
  let unreg = null;
  const active = () => { try { return !!when() && scope.isConnected; } catch (_) { return false; } };
  const sync = () => {
    const on = active();
    if (on && !unreg) {
      unreg = registerEscapeLayer(() => { unreg = null; dismiss(); }, () => {
        const ok = active() && isEscapeTarget(scope.closest('.modal') || scope);
        if (!ok) { unreg = null; setTimeout(sync, 0); }
        return ok;
      });
    } else if (!on && unreg) {
      unreg();
      unreg = null;
    }
  };
  sync.drop = () => { if (unreg) { unreg(); unreg = null; } };
  return sync;
}

/** Photos pane: show Albums or All images. */
function _showPhotosTab(target, { push = true } = {}) {
  const root = _photosRoot();
  if (!root) return;
  const want = target === 'images' ? 'images' : 'albums';
  root.querySelectorAll('.gallery-tab').forEach(t => t.classList.toggle('active', t.dataset.tab === want));
  const _detail = document.getElementById('gallery-detail');
  if (_detail && want !== 'images') _detail.style.display = 'none';
  const imagesContainer = document.getElementById('gallery-images-container');
  const albumsContainer = document.getElementById('gallery-albums-container');
  if (imagesContainer) imagesContainer.style.display = want === 'images' ? '' : 'none';
  if (albumsContainer) albumsContainer.style.display = want === 'albums' ? '' : 'none';
  if (want === 'albums') _renderAlbumsTab();
  _renderStats();
  if (push) _pushGalleryView();
}

async function _fetchTagCount() {
  try {
    const data = await apiJson(`${API_BASE}/api/gallery/library?limit=1&offset=0&sort=recent`, { fallback: '' });
    _total = data.total || 0;
    if (typeof data.total_tagged === 'number') _totalTagged = data.total_tagged;
    _updateTagCount();
  } catch (_) { /* count stays blank */ }
}

function _refreshPhotos() { return _open ? _fetchLibrary(false) : _fetchTagCount(); }

let _liveOff = null;
const _liveRefresh = debounce(() => {
  if (_open && _photosRoot()?.isConnected) {
    _fetchLibrary(false, { keep: true });
    _fetchAlbums();
  } else if (_studioOpen) _fetchTagCount();
}, 300);
function _liveSync() {
  const want = _open || _studioOpen;
  if (want && !_liveOff) _liveOff = liveSubscribe('gallery', () => _liveRefresh());
  else if (!want && _liveOff) { _liveOff(); _liveOff = null; }
}

/** Photos + albums: Library > Gallery (`tab` 'albums' | 'images'); a Studio tab name opens Studio. */
export function openGallery({ tab = 'albums' } = {}) {
  if (STUDIO_TABS.includes(tab)) { openStudio({ tab }); return; }
  const want = tab === 'images' ? 'images' : 'albums';
  if (_open && _photosRoot()?.isConnected) _showPhotosTab(want);
  else _pendingPhotosTab = want;
  openWindow('gallery');
}

/** Open one user album (project Media and specs section). */
export function openGalleryAlbum(id) {
  if (_open && _photosRoot()?.isConnected) { openWindow('gallery'); _openAlbum(id); return; }
  _activeAlbum = id || null;
  openGallery({ tab: 'images' });
}

/** Library > Gallery tab mounts the photos pane in `host` (again = keep it, switch to a pending tab). */
export function mountPhotos(host, { tab } = {}) {
  if (!host) return unmountPhotos;
  const want = tab || _pendingPhotosTab;
  _pendingPhotosTab = null;
  if (_open && _photosRoot() && host.contains(_photosRoot())) {
    if (want) _showPhotosTab(want);
    return unmountPhotos;
  }
  if (_open) unmountPhotos();
  _open = true;
  _galleryCascaded = false;
  _rootAlbum = _activeAlbum || null;
  const startTab = want === 'images' ? 'images' : 'albums';
  _rootTab = startTab;
  let _freshChatUpload = false;
  const ts = Number(Storage.get('gallery-fresh-chat-upload') || '0');
  _freshChatUpload = ts > 0 && Date.now() - ts < 5 * 60 * 1000;
  if (_freshChatUpload) Storage.remove('gallery-fresh-chat-upload');
  if (_freshChatUpload) _sort = 'recent';
  if (_sort === 'shuffle') {
    _shuffleSeed = Math.floor(Math.random() * 2 ** 31);
    _items = [];
  }
  _photosOff?.abort();
  _photosOff = new AbortController();
  host.innerHTML = _photosHtml(startTab);
  const root = _photosRoot();
  _wirePhotos(root, startTab);
  _liveSync();
  return unmountPhotos;
}

/** Library closed (or the pane rebuilt): drop listeners and state of the pane. */
export function unmountPhotos() {
  if (!_open) return;
  _open = false;
  _liveSync();
  clearTimeout(_searchDebounce);
  _photosOff?.abort();
  _photosOff = null;
  if (_galleryScrollHandler) {
    document.removeEventListener('scroll', _galleryScrollHandler, true);
    _galleryScrollHandler = null;
  }
  if (_galleryResizeHandler) {
    window.removeEventListener('resize', _galleryResizeHandler);
    _galleryResizeHandler = null;
  }
  if (_keyHandler) {
    document.removeEventListener('keydown', _keyHandler, true);
    _keyHandler = null;
  }
  _detailEscSync?.drop?.();
  _detailEscSync = null;
  _selEscSync?.drop?.();
  _selEscSync = null;
  photoSelect.exit({ render: false });
  albumSelect.exit?.({ render: false });
  document.querySelectorAll('.gallery-filter-sheet').forEach(el => el.remove());
  _photosRoot()?.remove();
}

function _photosHtml(startTab) {
  return `
    <div class="gallery-photos" id="gallery-photos">
      <div class="gallery-photos-head">
        <div class="lib-tabs gallery-tabs gallery-photos-tabs">
          <button class="lib-tab gallery-tab${startTab === 'albums' ? ' active' : ''}" data-tab="albums">
            <span class="gallery-tab-icon">${icon('layout-grid', { size: 14 })}</span>
            <span class="gallery-tab-label">Albums</span>
          </button>
          <button class="lib-tab gallery-tab${startTab === 'images' ? ' active' : ''}" data-tab="images">
            <span class="gallery-tab-icon">${icon('images', { size: 14 })}</span>
            <span class="gallery-tab-label">All images</span>
          </button>
        </div>
        <span id="gallery-stats" class="memory-count gallery-photos-stats"></span>
        <button type="button" class="gallery-select-btn gallery-toolbar-action gallery-open-studio" id="gallery-open-studio" title="Create, edit and animate in Studio">${STUDIO_ICON}<span>Studio</span></button>
      </div>
      <div id="gallery-upload-bar" style="display:none;padding:4px 8px 0;">
        <div style="background:var(--border);border-radius:4px;overflow:hidden;height:6px;">
          <div id="gallery-upload-progress" style="height:100%;background:var(--accent);width:0%;transition:width 0.2s;"></div>
        </div>
        <div id="gallery-upload-status" style="font-size:calc(10px * var(--font-scale));opacity:max(0.5, var(--dim-min));margin-top:2px;"></div>
      </div>
      <div class="gallery-images-container" id="gallery-images-container" style="margin-top:2px${startTab === 'images' ? '' : ';display:none'}">
      <div class="gallery-album-chips" id="gallery-album-chips"></div>
      <div class="gallery-album-chips gallery-people-chips" id="gallery-people-chips" style="display:none"></div>
      <div class="gallery-toolbar">
        <div class="gallery-search-wrap">
          <input type="text" class="gallery-search" id="gallery-search" placeholder="Search photos, tags..." />
          <span class="gallery-search-enter-hint" aria-hidden="true">${icon('corner-down-left', { size: 13, cls: 'gallery-enter-key' })}to tag</span>
        </div>
        <span class="gallery-toolbar-break" aria-hidden="true"></span>
        <select class="gallery-model-filter" id="gallery-model-filter">
          <option value="">All sources</option>
        </select>
        <select class="gallery-sort" id="gallery-sort">
          <option value="shuffle"${_sort === 'shuffle' ? ' selected' : ''}>↭ Random order</option>
          <option value="recent"${_sort === 'recent' ? ' selected' : ''}>↓ Newest first</option>
          <option value="oldest"${_sort === 'oldest' ? ' selected' : ''}>↑ Oldest first</option>
          <option value="name" data-album-sort hidden disabled>A–Z By name</option>
          <option value="manual" data-album-sort hidden disabled>⇅ Hand order (drag)</option>
        </select>
        <button class="gallery-select-btn gallery-toolbar-action gallery-filters-btn" id="gallery-filters-btn" type="button" title="Source and order" aria-haspopup="dialog" aria-expanded="false">${icon('list-filter', { size: 12 })}<span>Filters</span></button>
        <button class="gallery-select-btn gallery-toolbar-action" id="gallery-select-btn" title="Select for bulk actions"><span>Select</span></button>
      </div>
      <div class="gallery-album-chips" id="gallery-filter-chips" style="margin-top:0;"></div>
      <div class="memory-bulk-bar gallery-selection-bar hidden" id="gallery-bulk-bar">
        <label class="memory-bulk-check-all"><input type="checkbox" id="gallery-bulk-select-all"> All</label>
        <span id="gallery-bulk-count">0 selected</span>
        <button class="memory-toolbar-btn" id="gallery-bulk-actions">${icon('funnel', { size: 11, attrs: 'style="vertical-align:-1px;margin-right:3px;"' })}Actions ${icon('chevron-down', { size: 9, attrs: 'style="opacity:0.55"' })}</button>
        <button class="memory-toolbar-btn" id="gallery-bulk-delete" style="color:var(--red);" disabled>${icon('trash-2', { size: 11, attrs: 'style="vertical-align:-1px;margin-right:3px;"' })}Move to Trash</button>
        <button class="memory-toolbar-btn" id="gallery-bulk-cancel" title="Cancel (Esc)" style="margin-left:4px;padding:3px 6px;">${icon('x', { size: 11 })}</button>
      </div>
      <div class="gallery-tag-chips" id="gallery-tag-chips"></div>
      <div class="gallery-grid" id="gallery-grid"></div>
      <button class="gallery-load-more" id="gallery-load-more" style="display:none">Load more</button>
      <div class="gallery-detail" id="gallery-detail" style="display:none"></div>
      </div>
      <div class="gallery-albums-container" id="gallery-albums-container"${startTab === 'albums' ? '' : ' style="display:none;"'}></div>
    </div>`;
}

function _wirePhotos(root, startTab) {
  const tabStrip = root.querySelector('.gallery-photos-tabs');
  const strip = enhanceTabStrip(tabStrip, { label: 'Gallery' });
  if (strip && typeof MutationObserver !== 'undefined') {
    new MutationObserver(() => strip.sync()).observe(tabStrip, { subtree: true, attributes: true, attributeFilter: ['class'] });
  }
  tabStrip.querySelectorAll('.gallery-tab').forEach(tab => {
    tab.addEventListener('click', () => _showPhotosTab(tab.dataset.tab));
  });
  root.querySelector('#gallery-open-studio')?.addEventListener('click', () => openStudio({ tab: 'create' }));
  _detailEscSync = _paneEscapeLayer(root, () => {
    const d = document.getElementById('gallery-detail');
    return d?.style.display === 'flex';
  }, () => {
    const back = document.getElementById('gallery-detail-back');
    if (back) back.click();
    else { const d = document.getElementById('gallery-detail'); if (d) d.style.display = 'none'; }
  });

  const searchInput = document.getElementById('gallery-search');
  searchInput.addEventListener('input', () => {
    clearTimeout(_searchDebounce);
    _searchDebounce = setTimeout(() => {
      _search = searchInput.value.trim();
      _fetchLibrary(false);
    }, 300);
  });
  searchInput.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter') return;
    e.preventDefault();
    const raw = searchInput.value.trim().replace(/^#/, '');
    if (!raw) return;
    if (!_activeTags.includes(raw)) _activeTags.push(raw);
    _favoritesOnly = false;
    _activeAlbum = null;
    if (_sort !== 'recent') {
      _sort = 'recent';
      const sortSel = document.getElementById('gallery-sort');
      if (sortSel) sortSel.value = 'recent';
    }
    searchInput.value = '';
    _search = '';
    clearTimeout(_searchDebounce);
    _fetchLibrary(false);
    _renderAlbums();
  });

  document.getElementById('gallery-sort').addEventListener('change', (e) => {
    _sort = e.target.value;
    const ua = _userAlbum();
    if (ua && _ALBUM_OF_SORT[_sort] && _ALBUM_OF_SORT[_sort] !== ua.sort) {
      ua.sort = _ALBUM_OF_SORT[_sort];
      apiJson(`${API_BASE}/api/gallery/albums/${encodeURIComponent(ua.id)}`, { method: 'PUT', body: { sort: ua.sort }, fallback: 'Could not save the order' })
        .catch(err => uiModule.showError(errorText(err, 'Could not save the order')));
    }
    if (_sort === 'shuffle') _shuffleSeed = Math.floor(Math.random() * 2 ** 31);
    _fetchLibrary(false);
  });

  document.getElementById('gallery-model-filter').addEventListener('change', (e) => {
    _activeModel = e.target.value || null;
    _fetchLibrary(false);
  });
  _bindFilterSheet(root, root);

  document.getElementById('gallery-load-more').addEventListener('click', () => {
    _offset = _items.length;
    _fetchLibrary(true);
  });

  let _loadingMore = false;
  let _scrollTick = false;
  const _maybeAutoLoad = () => {
    _scrollTick = false;
    if (!_open || _loadingMore || _items.length >= _total) return;
    const btn = document.getElementById('gallery-load-more');
    if (!btn || btn.style.display === 'none' || !btn.offsetParent) return;
    const r = btn.getBoundingClientRect();
    if (r.top <= window.innerHeight + 600) {
      _loadingMore = true;
      _offset = _items.length;
      Promise.resolve(_fetchLibrary(true)).finally(() => { _loadingMore = false; });
    }
  };
  if (_galleryScrollHandler) document.removeEventListener('scroll', _galleryScrollHandler, true);
  _galleryScrollHandler = () => {
    if (_scrollTick) return;
    _scrollTick = true;
    requestAnimationFrame(_maybeAutoLoad);
  };
  document.addEventListener('scroll', _galleryScrollHandler, true);

  let _resizeTopUpTimer = null;
  const _onGalleryResize = () => {
    clearTimeout(_resizeTopUpTimer);
    _resizeTopUpTimer = setTimeout(() => {
      if (!_open) return;
      if (_items.length >= _total) return;
      if (_computeFetchLimit() <= _items.length) return;
      _offset = _items.length;
      _fetchLibrary(true);
    }, 300);
  };
  if (_galleryResizeHandler) window.removeEventListener('resize', _galleryResizeHandler);
  window.addEventListener('resize', _onGalleryResize);
  _galleryResizeHandler = _onGalleryResize;


  const _selectedIds = () => photoSelect.ids();
  const _exitSelectMode = () => photoSelect.exit();

  // One Escape layer for the photo + album select modes (drafts: Studio's own).
  _selEscSync = _paneEscapeLayer(root, () => photoSelect.isActive() || albumSelect.isActive(), () => {
    if (photoSelect.isActive()) photoSelect.exit();
    else if (albumSelect.isActive()) albumSelect.exit();
    _selEscSync?.();
  });

  photoSelect.wire();

  document.getElementById('gallery-grid').addEventListener('click', (e) => {
    if (!photoSelect.isActive()) return;
    const card = e.target.closest('.gallery-card[data-id]');
    if (!card) return;
    e.stopPropagation();
    const on = photoSelect.toggleId(card.dataset.id);
    card.querySelector('.gallery-select-dot')?.classList.toggle('selected', on);
  });

  if ('ontouchstart' in window) {
    const gridEl = document.getElementById('gallery-grid');
    let lpTimer = null;
    let lpCard = null;
    let lpStartX = 0, lpStartY = 0;
    let lpFired = false;
    const LONG_PRESS_MS = 380;
    const MOVE_CANCEL_PX = 10;
    const cancel = () => { clearTimeout(lpTimer); lpTimer = null; lpCard = null; };
    gridEl.addEventListener('touchstart', (e) => {
      const card = e.target.closest('.gallery-card');
      if (!card) return;
      const t = e.touches[0];
      lpCard = card;
      lpStartX = t.clientX; lpStartY = t.clientY;
      lpFired = false;
      lpTimer = setTimeout(() => {
        if (!lpCard) return;
        lpFired = true;
        try { if (navigator.vibrate) navigator.vibrate(15); } catch {}
        if (lpCard.dataset.id) photoSelect.enterWith(lpCard.dataset.id);
      }, LONG_PRESS_MS);
    }, { passive: true });
    gridEl.addEventListener('touchmove', (e) => {
      if (!lpCard) return;
      const t = e.touches[0];
      if (Math.abs(t.clientX - lpStartX) > MOVE_CANCEL_PX
        || Math.abs(t.clientY - lpStartY) > MOVE_CANCEL_PX) cancel();
    }, { passive: true });
    gridEl.addEventListener('touchend', (e) => {
      if (lpFired) {
        e.preventDefault();
      }
      cancel();
    });
    gridEl.addEventListener('touchcancel', cancel);
  }

  const grid = document.getElementById('gallery-grid');
  const imagesContainer = document.getElementById('gallery-images-container');
  dropZone(imagesContainer, {
    filesOnly: false, stop: true, overEl: grid, overClass: 'gallery-dragover',
    onFiles: (_files, { event }) => {
      _handleGalleryDrop(event).catch(err => console.error('Gallery drop error:', err));
    },
  });

  dropZone(document.getElementById('gallery-albums-container'), {
    filesOnly: false, stop: true, overClass: 'gallery-dragover',
    onFiles: (_files, { event }) => {
      _handleGalleryDrop(event)
        .then(() => _renderAlbumsTab())
        .catch(err => console.error('Gallery drop error:', err));
    },
  });


  const _bulkActionsBtn = document.getElementById('gallery-bulk-actions');
  function _showGalleryBulkMenu(anchor) {
    document.querySelectorAll('.gallery-bulk-menu').forEach(dismissOrRemove);
    const dropdown = document.createElement('div');
    dropdown.className = 'dropdown gallery-bulk-menu';
    dropdown.style.cssText = `position:fixed;display:block;z-index:${topPortalZ()};right:auto;min-width:180px;background:var(--panel,var(--bg));border:1px solid var(--border);border-radius:10px;box-shadow:0 8px 24px rgba(0,0,0,0.3);padding:6px;font-size:var(--text-xs);`;
    const _favIco = icon('star', { size: 14, fill: true });
    const _tagIco = icon('tag', { size: 14 });
    const _dlIco = icon('download', { size: 14 });
    const _delIco = icon('trash-2', { size: 14 });
    const _cancelIco = icon('x', { size: 14 });
    const items = [
      { label: 'Favourite', icon: _favIco, action: () => _bulkFavorite(_selectedIds()) },
      { label: 'Add tag…', icon: _tagIco, action: () => _bulkTag(_selectedIds()) },
      { label: 'Move to album…', icon: icon('folder-plus', { size: 14 }), action: async () => { if (await _addToAlbum(_selectedIds())) _exitSelectMode(); } },
      ...(_userAlbum() ? [{ label: 'Remove from album', icon: icon('folder-minus', { size: 14 }), action: async () => { await _removeFromAlbum(_selectedIds()); _exitSelectMode(); } }] : []),
      { label: 'Download', icon: _dlIco, action: () => _bulkDownload(_selectedIds()) },
      { separator: true },
      { label: 'Move to Trash', icon: _delIco, danger: true, action: () => _bulkDelete(_selectedIds()) },
      { label: 'Cancel', icon: _cancelIco, action: () => _exitSelectMode() },
    ];
    for (const a of items) {
      if (a.separator) {
        const sep = document.createElement('div');
        sep.className = 'dropdown-divider';
        sep.style.cssText = 'height:1px;background:var(--border);margin:4px 4px;';
        dropdown.appendChild(sep);
        continue;
      }
      const it = document.createElement('div');
      it.className = 'dropdown-item-compact' + (a.danger ? ' dropdown-item-danger' : '');
      it.innerHTML = `<span class="dropdown-icon">${a.icon}</span><span>${a.label}</span>`;
      it.addEventListener('click', (e) => { e.stopPropagation(); close(); a.action(); });
      dropdown.appendChild(it);
    }
    document.body.appendChild(dropdown);
    placeNear(anchor, dropdown, { gap: 6 });
    const close = bindMenuDismiss(dropdown, () => { dropdown.remove(); }, (ev) => !dropdown.contains(ev.target) && ev.target !== anchor);
  }

  _bulkActionsBtn?.addEventListener('click', (e) => {
    e.stopPropagation();
    const existing = document.querySelector('.gallery-bulk-menu');
    if (existing) { dismissOrRemove(existing); return; }
    if (!_selectedIds().length) { uiModule.showToast('Select photos first'); return; }
    _showGalleryBulkMenu(e.currentTarget);
  });
  document.getElementById('gallery-bulk-delete')?.addEventListener('click', () => {
    _bulkDelete(_selectedIds());
  });

  async function _bulkDelete(ids) {
    if (!ids.length) return;
    if (_activeAlbum === WIKI_ALBUM_ID && !await askBulkWiki(ids)) return;
    const deleted = [], failed = [], tokens = [];
    let kept = 0;
    for (const id of ids) {
      const ok = await _deleteImage(id);
      if (ok) { deleted.push(id); tokens.push(...tokensOf(ok)); kept += (ok.kept || []).length; }
      else failed.push(id);
    }
    if (kept) uiModule.showToast(`${kept} identical cop${kept > 1 ? 'ies' : 'y'} kept: wiki pages use ${kept > 1 ? 'them' : 'it'} (delete from the Wiki album)`);
    if (failed.length) uiModule.showError(`Failed to delete ${failed.length} of ${ids.length} photos`);
    _items = _items.filter(i => !deleted.includes(i.id));
    _total = Math.max(0, _total - deleted.length);
    _exitSelectMode();
    if (deleted.length) {
      const msg = `${deleted.length} photo${deleted.length > 1 ? 's' : ''} moved to Trash`;
      if (tokens.length) undoToast(msg, 'wiki_images', tokens, { onRestored: () => _fetchLibrary(false) });
      else uiModule?.showToast(msg);
    }
    if (_items.length === 0 && (_activeTags.length || _activeAlbum || _favoritesOnly)) {
      _activeTags = [];
      _activeAlbum = null;
      _favoritesOnly = false;
      _fetchLibrary(false);
      _renderAlbums();
      return;
    }
    _renderGrid(); _renderStats();
  }

  async function _bulkDownload(ids) {
    if (!ids.length) return;
    if (ids.length > 5) {
      try {
        if (uiModule) uiModule.showToast(`Zipping ${ids.length} photos…`);
        const res = await apiJson(`${API_BASE}/api/gallery/download-zip`, { method: 'POST', body: { ids }, fallback: 'Failed to create zip', raw: true });
        const blob = await res.blob();
        const objUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = objUrl;
        a.download = 'gallery-photos.zip';
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(objUrl), 2000);
        _exitSelectMode();
        if (uiModule) uiModule.showToast(`Downloaded ${ids.length} photos (zip)`);
      } catch (e) {
        if (uiModule) uiModule.showError(e.message || 'Failed to create zip');
      }
      return;
    }
    let n = 0;
    for (const id of ids) {
      const it = _items.find(i => i.id === id);
      if (!it) continue;
      try {
        const res = await fetch(it.url, { credentials: 'same-origin' });
        const blob = await res.blob();
        const objUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = objUrl;
        a.download = it.filename || `image-${it.id}.png`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
        n++;
        await new Promise(r => setTimeout(r, 250));
      } catch (_) { /* skip failures */ }
    }
    _exitSelectMode();
    if (uiModule) uiModule.showToast(`Downloading ${n} photo${n === 1 ? '' : 's'}`);
  }

  async function _bulkFavorite(ids) {
    let n = 0;
    for (const id of ids) {
      if (await _patchImage(id, { favorite: true })) {
        n++;
        const it = _items.find(i => i.id === id); if (it) it.favorite = true;
      }
    }
    _renderGrid(); _exitSelectMode();
    if (uiModule) uiModule.showToast(`Favourited ${n} photo${n > 1 ? 's' : ''}`);
  }

  async function _bulkTag(ids) {
    const tag = (await uiModule.styledPrompt('', { title: 'Add tag to selected', placeholder: 'tag', confirmText: 'Add', maxLength: 60 }) || '').trim().replace(/^#+/, '').trim();
    if (!tag) return;
    let n = 0;
    for (const id of ids) {
      const it = _items.find(i => i.id === id);
      const existing = (it?.user_tags || it?.tags || '').split(',').map(t => t.trim()).filter(Boolean);
      if (existing.includes(tag)) { continue; }
      const merged = [...existing, tag].join(', ');
      if (await _patchImage(id, { tags: merged })) {
        n++;
        if (it) { it.tags = merged; it.user_tags = merged; }
      }
    }
    _exitSelectMode();
    if (uiModule) uiModule.showToast(`Tagged ${n} photo${n === 1 ? '' : 's'} “${tag}”`);
  }


  // Escape via ui.js arbiter, no listener.
  _keyHandler = (e) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    const detail = document.getElementById('gallery-detail');
    if (!detail || detail.style.display === 'none') return;
    const tag = (e.target?.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select' || e.target?.isContentEditable) return;
    const btn = document.getElementById(e.key === 'ArrowLeft' ? 'gallery-detail-prev' : 'gallery-detail-next');
    if (btn && !btn.classList.contains('gallery-detail-nav-disabled')) {
      e.preventDefault();
      btn.click();
    }
  };
  document.addEventListener('keydown', _keyHandler, true);




  if (_items.length || _albums.length) {
    if (_search) searchInput.value = _search;
    const sortSel = document.getElementById('gallery-sort');
    if (sortSel) sortSel.value = _sort;
    _renderAlbums();
    _renderGrid();
    _renderStats();
  }
  _showPhotosTab(startTab, { push: false });
  _fetchAlbums();
  _fetchLibrary(false);
  if (startTab === 'images' && window.innerWidth > 768) searchInput.focus();
}

/** Studio window: Create, Edit, Animation library, AI tagging (`tab`). */
export function openStudio({ tab = 'create', render = true } = {}) {
  const startTab = STUDIO_TABS.includes(tab) ? tab : 'create';
  if (Modals.isRegistered('gallery-modal') && Modals.isMinimized('gallery-modal')) {
    Modals.restore('gallery-modal');
    _showStudioTab(startTab, { render });
    return;
  }
  if (_studioOpen) {
    if (_studioModal()) { _showStudioTab(startTab, { render }); raiseStudio(); return; }
    _studioOpen = false;
  }
  _studioOpen = true;
  _liveSync();
  document.getElementById('gallery-modal')?.remove();
  _win = buildToolWindow({
    id: 'gallery-modal',
    title: 'Studio',
    icon: STUDIO_ICON,
    closeId: 'gallery-close',
    contentClass: 'gallery-modal-content studio-modal-content',
    gear: 'roles#set-role-image', gearLabel: 'Studio',
    onClose: () => { _onGalleryCloseClick(); },
    body: `
      <div class="lib-tabs gallery-tabs studio-tabs">
        <button class="lib-tab gallery-tab${startTab === 'create' ? ' active' : ''}" data-tab="create" id="gallery-create-tab">
          <span class="gallery-tab-icon">${icon('plus', { size: 14 })}</span>
          <span class="gallery-tab-label">Create</span>
        </button>
        <button class="lib-tab gallery-tab${startTab === 'editor' ? ' active' : ''}" data-tab="editor" id="gallery-editor-tab">
          <span class="gallery-tab-icon">${icon('pen-tool', { size: 14 })}</span>
          <span class="gallery-tab-label">Edit</span>
          <span class="gallery-tab-close" id="gallery-editor-tab-close" title="Close edit" aria-label="Close edit">${CLOSE_ICON}</span>
        </button>
        <button class="lib-tab gallery-tab${startTab === 'library' ? ' active' : ''}" data-tab="library" id="gallery-library-tab">
          <span class="gallery-tab-icon">${icon('layers', { size: 14 })}</span>
          <span class="gallery-tab-label">Animation library</span>
        </button>
        <button class="lib-tab gallery-tab${startTab === 'tagging' ? ' active' : ''}" data-tab="tagging">
          <span class="gallery-tab-icon">${icon('tag', { size: 14 })}</span>
          <span class="gallery-tab-label">AI tagging</span>
        </button>
      </div>
      <div class="modal-body">
        <div class="gallery-editor-container" id="gallery-editor-container" style="display:none;"></div>
        <div class="gallery-create-container" id="gallery-create-container" style="display:none;"></div>
        <div class="studio-library-container" id="studio-library-container" style="display:none;"></div>
        <div class="gallery-settings-container" id="gallery-settings-container" style="display:none;">
          <div class="admin-card">
            <h2>AI tagging <span id="gallery-tag-count" class="memory-count" style="font-size:0.6em;opacity:max(0.6, var(--dim-min));font-weight:normal;"></span></h2>
            <p class="memory-desc doclib-desc">Auto-tag photos by content with your <a href="#" id="gallery-vision-link" class="ge-vision-link">vision model</a>. Your own tags are kept. The photos themselves are in Library &gt; Gallery.</p>
            <div id="gallery-tag-status" class="memory-desc" role="status" aria-live="polite"></div>
            <div class="memory-toolbar" style="display:flex;flex-direction:row;gap:6px;align-items:center;justify-content:space-between;flex-wrap:wrap;margin-top:32px;">
              <button class="memory-toolbar-btn" id="gallery-clear-ai-tags-btn" title="Remove all AI-generated tags from every photo">Clear AI tags</button>
              <button class="memory-toolbar-btn" id="gallery-tag-all-btn" title="AI-tag all untagged photos (in the album open in Library > Gallery, if any)">
                ${icon('tag', { size: 12, attrs: 'style="vertical-align:-2px;margin-right:5px;"' })}
                Start AI tagging
              </button>
            </div>
          </div>
        </div>
      </div>
    `,
  });
  const modal = _win.modal;
  const tabStrip = modal.querySelector('.studio-tabs');
  const strip = enhanceTabStrip(tabStrip, { label: 'Studio' });
  if (strip && typeof MutationObserver !== 'undefined') {
    new MutationObserver(() => strip.sync()).observe(tabStrip, { subtree: true, attributes: true, attributeFilter: ['class'] });
  }
  Modals.register('gallery-modal', {
    key: 'studio',
    closeFn: () => _doCloseGallery(),
    restoreFn: () => {},
  });

  const editorTab = modal.querySelector('.gallery-tab[data-tab="editor"]');
  const editorTabClose = modal.querySelector('#gallery-editor-tab-close');
  if (editorTabClose) {
    editorTabClose.addEventListener('click', async (e) => {
      e.stopPropagation();
      if (isEditorOpen() && !(await _confirmDiscardEdit())) return;
      window.__galleryAllowCloseEditor = true;
      closeEditor();
      window.__galleryAllowCloseEditor = false;
      const activeTab = modal.querySelector('.gallery-tab.active');
      if (activeTab?.dataset.tab === 'editor') _showStudioTab('create');
    });
  }
  if (editorTab) {
    editorTab.addEventListener('dblclick', (e) => {
      e.stopPropagation();
      const labelEl = editorTab.querySelector('.gallery-tab-label') || editorTab;
      const current = labelEl.textContent.replace(/^Edit:\s*/, '');
      const oldText = labelEl.textContent;
      const input = document.createElement('input');
      input.type = 'text';
      input.value = current === 'Edit' ? '' : current;
      input.placeholder = 'Edit name';
      input.className = 'gallery-tab-rename-input';
      labelEl.textContent = '';
      labelEl.appendChild(input);
      input.focus();
      input.select();
      const finish = (commit) => {
        if (commit && input.value.trim()) {
          labelEl.textContent = `Edit: ${input.value.trim().slice(0, 24)}`;
        } else {
          labelEl.textContent = oldText;
        }
      };
      input.addEventListener('blur', () => finish(true));
      input.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter') { ev.preventDefault(); input.blur(); }
        if (ev.key === 'Escape') { ev.preventDefault(); finish(false); }
      });
    });
  }


  modal.querySelectorAll('.gallery-tab').forEach(tab => {
    tab.addEventListener('click', () => _showStudioTab(tab.dataset.tab, { render: !tab.dataset.skipRender }));
  });


  const visionLink = document.getElementById('gallery-vision-link');
  if (visionLink) {
    visionLink.addEventListener('click', (e) => {
      e.preventDefault();
      lazyOpen(() => import('../settings/index.js?v=20261027b9'), m => {
        m.open('roles');
        const sm = document.getElementById('settings-modal');
        const gm = document.getElementById('gallery-modal');
        if (sm) {
          const gz = gm ? (parseInt(getComputedStyle(gm).zIndex) || 0) : 0;
          sm.style.setProperty('z-index', String(Math.max(gz + 1, 10050)), 'important');
        }
      }, 'Settings');
    });
  }


  const tagAllBtn = document.getElementById('gallery-tag-all-btn');
  const _tagAllOrigHTML = tagAllBtn ? tagAllBtn.innerHTML : '';
  let _tagFollow = null;
  const _tagStatusEl = () => document.getElementById('gallery-tag-status');
  const _tagSummary = (st) => `Tagged ${st.done - st.failed} of ${st.total}${st.failed ? ` (${st.failed} failed)` : ''}`
    + (st.state === 'stopped' ? ', cancelled' : '');
  function _tagReset() {
    if (!tagAllBtn) return;
    tagAllBtn.disabled = false;
    tagAllBtn.classList.remove('active', 'gallery-tag-cancelling');
    tagAllBtn.innerHTML = _tagAllOrigHTML;
  }
  function _followTagRun(run) {
    _tagFollow?.stop();
    const slot = _tagStatusEl();
    const f = { job: run.job, stopChip: trackWork(tagAllBtn, { key: run.key, kind: 'gallery_tag', ...(slot ? { slot } : {}) }) };
    tagAllBtn.classList.add('active', 'gallery-tag-cancelling');
    tagAllBtn.textContent = 'Cancel';
    const read = async () => {
      if (_tagFollow !== f) return;
      if (!tagAllBtn.isConnected) { f.stop(); return; }
      let st = null;
      try { st = await apiJson(`${API_BASE}/api/gallery/tag-all`); } catch (_) { return; }
      if (_tagFollow !== f || !st || st.job !== f.job || st.state === 'running') return;
      f.stop();
      _tagReset();
      const msg = _tagSummary(st);
      const el = _tagStatusEl();
      if (el) el.textContent = msg;
      uiModule?.showToast(msg);
      if (_open) await _fetchLibrary(false);
      else _fetchTagCount();
    };
    f.stop = () => {
      if (_tagFollow === f) _tagFollow = null;
      clearInterval(f.backstop);
      try { f.unsub?.(); } catch (_) { /* gone */ }
      f.stopChip();
    };
    f.backstop = setInterval(read, STATUS_BACKSTOP_MS);
    f.unsub = liveSubscribe('status', (ping) => { if (ping.resync || liveTouches(ping, f.job)) read(); });
    _tagFollow = f;
  }
  if (tagAllBtn) {
    apiJson(`${API_BASE}/api/gallery/tag-all`).then((st) => {
      if (st?.job && st.state === 'running' && !_tagFollow && tagAllBtn.isConnected) _followTagRun(st);
    }).catch(() => {});
    tagAllBtn.addEventListener('click', async () => {
      if (_tagFollow) {
        tagAllBtn.textContent = 'Cancelling…';
        tagAllBtn.disabled = true;
        try { await apiJson(`${API_BASE}/api/gallery/tag-all`, { method: 'DELETE' }); }
        catch (e) { tagAllBtn.disabled = false; tagAllBtn.textContent = 'Cancel'; uiModule.showError(`Could not cancel: ${e.message || e}`); }
        return;
      }
      if (tagAllBtn.disabled) return;
      const scope = _activeAlbum
        ? (_albums.find(a => a.id === _activeAlbum)?.name || 'this album')
        : 'entire gallery';
      const params = new URLSearchParams();
      if (_activeAlbum) params.set('album_id', _activeAlbum);
      let listRes;
      try {
        listRes = await apiJson(`${API_BASE}/api/gallery/tag-all?${params.toString()}&preview=1`, { method: 'POST' });
      } catch (e) { uiModule.showError('Failed to fetch tag queue'); return; }
      if (!listRes?.total) {
        uiModule.showToast(`No untagged photos in ${scope}`);
        return;
      }
      const total = listRes.total;
      const untagged = listRes.untagged || total;
      if (!await uiModule.styledConfirm(
        `Tag ${total} of ${untagged} untagged photo${total > 1 ? 's' : ''} in ${scope}? It runs on the server; you can close the Gallery.`,
        { confirmText: 'Tag All' }
      )) return;
      tagAllBtn.disabled = true;
      let run;
      try {
        run = await apiJson(`${API_BASE}/api/gallery/tag-all?${params.toString()}`, { method: 'POST' });
      } catch (e) {
        tagAllBtn.disabled = false;
        uiModule.showError(`Could not start tagging: ${e.message || e}`);
        return;
      }
      tagAllBtn.disabled = false;
      if (!run?.job) { uiModule.showToast(`No untagged photos in ${scope}`); return; }
      const el = _tagStatusEl();
      if (el) el.textContent = '';
      _followTagRun(run);
    });
  }


  const moreBtn = document.getElementById('gallery-toolbar-more-btn');
  const moreMenu = document.getElementById('gallery-toolbar-more-menu');
  if (moreBtn && moreMenu) {
    const _setMore = (show) => { moreMenu.hidden = !show; moreMenu.style.display = show ? 'block' : 'none'; };
    _setMore(false);
    moreBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      _setMore(moreMenu.hidden);
    });
    document.addEventListener('click', (e) => {
      if (!moreMenu.hidden && !moreMenu.contains(e.target) && e.target !== moreBtn) _setMore(false);
    });
  }

  const clearAiTagsBtn = document.getElementById('gallery-clear-ai-tags-btn');
  if (clearAiTagsBtn) {
    clearAiTagsBtn.addEventListener('click', async () => {
      if (clearAiTagsBtn.disabled) return;
      if (moreMenu) { moreMenu.hidden = true; moreMenu.style.display = 'none'; }
      clearAiTagsBtn.disabled = true;
      try {
        const r = await fetch(`${API_BASE}/api/gallery/clear-ai-tags`, {
          method: 'POST', credentials: 'same-origin',
        });
        const d = await r.json();
        if (!d.ok) throw new Error(d.error || 'Clear failed');
        if (d.run) showHousekeepingResult(d.run, { onUndone: () => _refreshPhotos() });
        else uiModule.showToast(`Cleared AI tags on ${d.cleared} photo${d.cleared === 1 ? '' : 's'}`);
        await _refreshPhotos();
      } catch (e) {
        uiModule.showError(errorText(e, 'AI tags could not be cleared.'));
      } finally {
        clearAiTagsBtn.disabled = false;
      }
    });
  }



  // drafts select (Edit tab): own Escape layer
  _studioSelEsc = _win.escapeLayer(() => draftSelect.isActive(), () => { draftSelect.exit(); _studioSelEsc?.(); });

  modal.addEventListener('click', (e) => {
    if (uiModule.isTouchInsideModal()) return;
    if (e.target === modal) closeStudio();
  });

  _showStudioTab(startTab, { render });
}

function _showStudioTab(target, { render = true } = {}) {
  const modal = _studioModal();
  if (!modal) return;
  const tab = modal.querySelector(`.gallery-tab[data-tab="${CSS.escape(target)}"]`);
  modal.querySelectorAll('.gallery-tab').forEach(t => t.classList.toggle('active', t === tab));
  if (tab) delete tab.dataset.skipRender;
  const show = (id, on, how = '') => { const el = document.getElementById(id); if (el) el.style.display = on ? how : 'none'; };
  show('gallery-editor-container', target === 'editor', 'flex');
  show('gallery-settings-container', target === 'tagging');
  show('gallery-create-container', target === 'create');
  show('studio-library-container', target === 'library');
  if (target === 'create' && render) _renderCreateTab();
  else if (target === 'editor' && render && !isEditorOpen()) _renderEditorLanding();
  else if (target === 'library') _renderLibraryTab();
  else if (target === 'tagging') _refreshPhotos();
}

async function _renderLibraryTab() {
  const host = document.getElementById('studio-library-container');
  if (!host) return;
  const mod = await import('./animLibrary.js');
  const libCtx = (container) => ({ root: container, back: () => _showStudioTab('library'), theme: () => 'dark',
    onSaved: () => _refreshCreateMine() });
  mod.mountAnimLibrary(host, {
    openLook: (name) => _openCreateTab((container) => import('./visualLibrary.js').then(v => v.openLookEditor(libCtx(container), name))),
    openTemplate: (name) => _openCreateTab((container) => import('./visualLibrary.js').then(v => v.openSavedForm(libCtx(container), name))),
    openCreate: (template, fields) => _openCreateTab((container, m) => m.openTemplateForm(container, template, fields, _createOpts())),
    onSaved: () => { if (_open) _fetchLibrary(false); },
  });
}

/** Studio Edit tab with a picture in the image editor (chat cards, project files, photo detail). */
export async function openInEditor(url, imageId = null, label = 'Photo') {
  openStudio({ tab: 'editor', render: false });
  raiseStudio();
  _showStudioTab('editor', { render: false });
  const editorContainer = document.getElementById('gallery-editor-container');
  if (editorContainer) editorContainer.style.display = 'flex';
  return openEditor(url, imageId, null, label);
}

/** Studio Create with a saved visual open in its form (chat visual cards "Open in Studio"). */
export async function openInStudio(imageId) {
  await _openCreateTab((container, mod) => mod.openVisualEditor(container, imageId, _createOpts()));
}

async function _whenPhotos() {
  for (let i = 0; i < 180; i++) {
    if (_open && _photosRoot()?.isConnected) return true;
    await new Promise(r => requestAnimationFrame(r));
  }
  return false;
}

/** Library > Gallery on All images with photo `imageId` open (detail). */
export async function openGalleryImage(imageId) {
  if (!imageId) {
    openGallery();
    return;
  }
  openGallery({ tab: 'images' });
  if (!(await _whenPhotos())) return;
  _showPhotosTab('images', { push: false });
  _search = '';
  _activeTags = [];
  _activeModel = null;
  _activeAlbum = null;
  _rootAlbum = null;
  _favoritesOnly = false;
  _sort = 'recent';
  const searchInput = document.getElementById('gallery-search');
  if (searchInput) searchInput.value = '';
  const sortSel = document.getElementById('gallery-sort');
  if (sortSel) sortSel.value = 'recent';
  const detail = document.getElementById('gallery-detail');
  if (detail) detail.style.display = 'none';

  try {
    await _fetchLibrary(false);
    let img = _items.find(i => String(i.id) === String(imageId));
    if (!img) {
      const res = await fetch(`${API_BASE}/api/gallery/${encodeURIComponent(imageId)}`, { credentials: 'same-origin' });
      if (res.ok) {
        const data = await res.json();
        img = data.image || data;
      }
    }
    if (!img || !img.id) {
      uiModule.showToast?.('Photo not found in gallery', 3000);
      return;
    }
    _openDetail(img, { step: 'replace' });
    const card = document.querySelector(`.gallery-card[data-id="${CSS.escape(String(imageId))}"]`);
    if (card) {
      card.scrollIntoView({ block: 'center', behavior: 'smooth' });
      card.classList.add('gallery-card-focus');
      setTimeout(() => card.classList.remove('gallery-card-focus'), 1600);
    }
  } catch (err) {
    console.error('[gallery] open image failed', err);
    uiModule.showToast?.('Could not open photo in gallery', 3000);
  }
}

function _doCloseGallery() {
  const editorMounted = !!document.querySelector('#gallery-editor-container > .ge-editor-body');
  if ((window.__galleryEditLive || isEditorOpen() || editorMounted) && !window.__galleryAllowCloseEditor) {
    if (uiModule) uiModule.showToast('Close the edit tab first');
    return;
  }
  _studioOpen = false;
  _liveSync();
  closeEditor();
  window.__galleryAllowCloseEditor = false;
  if (_win) {
    _win.close();
    _win = null;
  } else {
    document.getElementById('gallery-modal')?.remove();
  }
  _studioSelEsc = null;
  draftSelect.exit({ render: false });
}

export function closeStudio() {
  if (!_studioOpen && !Modals.isMinimized('gallery-modal')) return;
  if (Modals.isRegistered('gallery-modal')) {
    Modals.close('gallery-modal');
  } else {
    _doCloseGallery();
  }
}

export function isStudioOpen() {
  if (Modals.isMinimized('gallery-modal')) return false;
  return _studioOpen;
}

/** Leave the photos (a photo went to a chat / the composer): close the Library window holding them. */
export function closeGallery() {
  if (!_open) return;
  window.documentModule?.closeLibrary?.();
}

/** Photos pane shown (Library open on its Gallery tab). */
export function isGalleryOpen() {
  const root = _photosRoot();
  return !!(_open && root && isWindowShown(root.closest('.modal') || root) && root.offsetParent !== null);
}

// ── Utilities ───────────────────────────────────────────────────


function _humanSize(bytes) { return bytes ? fmtBytes(bytes) : ''; }

const galleryModule = {
  openGallery,
  openGalleryImage,
  openGalleryAlbum,
  closeGallery,
  isGalleryOpen,
  mountPhotos,
  unmountPhotos,
  openStudio,
  closeStudio,
  isStudioOpen,
  openInEditor,
  openInStudio,
};

export default galleryModule;
