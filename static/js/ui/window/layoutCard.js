import {
  LAYOUT_PRESETS, SIZE_CLASSES,
  builtinPreset, findPreset, normalizeStore, cleanState, savePreset, deletePreset, restorePreset,
  presetLayout, layoutMatches, presetSketch, sizeClassFor,
} from './layoutPresets.js';
import { emptyHtml } from '../widgets/panelStates.js';
import { scopedKey, dropUnscoped } from '../boot/userScope.js';
import { esc as _esc } from '../widgets/escape.js';
import { apiJson } from '../boot/http.js';
import Storage from '../boot/storage.js';

const PREF_KEY = 'layout_presets';
const LS_KEY = scopedKey('outis-layout-presets');
dropUnscoped(['outis-layout-presets']);
const SAVE_DEBOUNCE_MS = 600;
const SIZE_SETTLE_MS = 700;
const APPLY_ANIM_MS = 420;

let _store = normalizeStore(null);
let _saveTimer = null;
let _serverLoaded = false;
let _sizeClass = null;
let _sizeTimer = null;
let _captureTimer = null;
let _applying = 0;

function _isDesktop() { return typeof window !== 'undefined' && window.innerWidth > 768 && !window.__outisSignedOut; }
function _defaults() { return window.odyLook ? window.odyLook.defaults() : {}; }

// ── store ───────────────────────────────────────────────────────

function _loadLocal() {
  try {
    const saved = Storage.getJSON(LS_KEY, null);
    if (saved) _store = normalizeStore(saved);
  } catch (_) {}
}

function _save() {
  Storage.setJSON(LS_KEY, _store);
  if (_saveTimer) clearTimeout(_saveTimer);
  _saveTimer = setTimeout(() => {
    _saveTimer = null;
    apiJson(`/api/prefs/${PREF_KEY}`, { method: 'PUT', body: { value: _store }, fallback: 'Saved layouts were not stored' })
      .catch((e) => { if (e.status) window.uiModule?.showToast?.(e.message, { duration: 5000 }); });
  }, SAVE_DEBOUNCE_MS);
}

async function _loadServer() {
  if (_serverLoaded || window.__outisSignedOut) return;
  _serverLoaded = true;
  try {
    const r = await fetch(`/api/prefs/${PREF_KEY}`, { credentials: 'same-origin' });
    if (r.ok) {
      const data = await r.json();
      if (data && data.value && typeof data.value === 'object') {
        _store = normalizeStore(data.value);
        Storage.setJSON(LS_KEY, _store);
      }
    }
  } catch (_) {}
  render();
  _checkSize(true);
}

// ── capture / apply ─────────────────────────────────────────────

/** Everything a saved layout keeps, as on screen now. */
export function captureState() {
  return cleanState({
    layout: window.odyLook ? window.odyLook.layout() : {},
    arrangement: window.odyDockAreas && window.odyDockAreas.arrangement ? window.odyDockAreas.arrangement() : null,
  });
}

function _applyState(state) {
  const st = cleanState(state);
  const root = document.documentElement;
  _applying += 1;
  root.classList.add('layout-applying');
  try {
    if (window.odyLook && state && state.layout) window.odyLook.setLayout(presetLayout(st, _defaults()));
    if (st.arrangement && window.odyDockAreas && window.odyDockAreas.applyArrangement && _isDesktop()) {
      window.odyDockAreas.applyArrangement(st.arrangement);
    }
  } finally {
    setTimeout(() => {
      _applying -= 1;
      if (!_applying) root.classList.remove('layout-applying');
    }, APPLY_ANIM_MS);
  }
}

/** Apply built-in or saved preset (id, name, or preset); toast Undo restores. Returns preset or null. */
export function applyPreset(ref, { undo = true, quiet = false } = {}) {
  const preset = typeof ref === 'object' && ref ? ref : findPreset(_store, ref);
  if (!preset) return null;
  const before = captureState();
  const prevActive = _store.active;
  _applyState(preset);
  _store = { ..._store, active: preset.id };
  _save();
  render();
  _rememberForSize();
  if (!quiet) {
    const name = preset.label || preset.name;
    window.uiModule?.undoToastFor?.(`Layout: ${name}`, undo ? () => {
      _applyState(before);
      _store = { ..._store, active: prevActive };
      _save();
      render();
      _rememberForSize();
    } : null);
  }
  return preset;
}

// ── saved layouts ───────────────────────────────────────────────

function _saveCurrent() {
  const input = document.getElementById('layout-save-name');
  const err = document.getElementById('layout-save-error');
  const res = savePreset(_store, input ? input.value : '', captureState());
  if (err) { err.textContent = res.error || ''; err.style.display = res.error ? 'block' : 'none'; }
  if (res.error) return;
  const prev = _store;
  _store = res.store;
  _save();
  render();
  if (input) input.value = '';
  if (res.replaced) {
    window.uiModule?.undoToastFor?.(`Layout "${res.preset.name}" replaced`, () => {
      _store = prev;
      _save();
      render();
    });
  } else {
    window.uiModule?.showToast?.(`Layout "${res.preset.name}" saved`);
  }
}

function _deleteSaved(id) {
  const res = deletePreset(_store, id);
  if (!res.removed) return;
  const wasActive = _store.active === id;
  _store = res.store;
  _save();
  render();
  window.uiModule?.undoToastFor?.(`Layout "${res.removed.name}" deleted`, () => {
    const back = restorePreset(_store, res.removed, res.index);
    if (back.error) { window.uiModule?.showToast?.(back.error, { duration: 6000 }); return; }
    _store = back.store;
    if (wasActive) _store = { ..._store, active: res.removed.id };
    _save();
    render();
  });
}

// ── per screen size ─────────────────────────────────────────────

function _sizeLabel(id) { return (SIZE_CLASSES.find(c => c.id === id) || {}).label || id; }

/** Keep this size's layout current (per-size on). */
function _rememberForSize() {
  if (!_store.perSize || !_isDesktop()) return;
  if (_captureTimer) clearTimeout(_captureTimer);
  _captureTimer = setTimeout(() => {
    _captureTimer = null;
    if (!_store.perSize || !_isDesktop()) return;
    const cls = sizeClassFor(window.innerWidth);
    if (cls !== _sizeClass) return;
    _store = { ..._store, lastSize: cls, bySize: { ..._store.bySize, [cls]: { state: captureState(), active: _store.active } } };
    _save();
    _renderSizeStatus();
  }, 1000);
}

/** Window crossed size class: save old class's layout, bring new one's. */
function _checkSize(initial = false) {
  if (!_isDesktop()) return;
  const cls = sizeClassFor(window.innerWidth);
  if (!_store.perSize) { _sizeClass = cls; _renderSizeStatus(); return; }
  const prev = initial ? _store.lastSize : _sizeClass;
  _sizeClass = cls;
  const bySize = { ..._store.bySize };
  if (prev === cls) {
    if (!bySize[cls]) _rememberForSize();
    _renderSizeStatus();
    return;
  }
  if (prev && !initial) bySize[prev] = { state: captureState(), active: _store.active };
  const mine = bySize[cls];
  if (mine && mine.state) {
    _applyState(mine.state);
    _store = { ..._store, bySize, lastSize: cls, active: mine.active || null };
    if (!initial) window.uiModule?.showToast?.(`Layout for ${_sizeLabel(cls)} screens`);
  } else {
    bySize[cls] = { state: captureState(), active: _store.active };
    _store = { ..._store, bySize, lastSize: cls };
  }
  _save();
  render();
}

function _setPerSize(on) {
  const prev = _store;
  if (on) {
    const cls = sizeClassFor(window.innerWidth);
    _sizeClass = cls;
    _store = { ..._store, perSize: true, lastSize: cls, bySize: { [cls]: { state: captureState(), active: _store.active } } };
  } else {
    _store = { ..._store, perSize: false, lastSize: null, bySize: {} };
  }
  _save();
  render();
  if (!on && Object.keys(prev.bySize || {}).length > 1) {
    window.uiModule?.undoToastFor?.('One layout for every screen size', () => {
      _store = prev;
      _save();
      render();
    });
  }
}

// ── rendering ───────────────────────────────────────────────────

function _presetCard(p, kind) {
  const active = _store.active === p.id;
  const changed = active && window.odyLook && !layoutMatches(p, window.odyLook.layout(), _defaults());
  const name = p.label || p.name;
  const hint = p.hint || 'Saved layout';
  return `<div class="layout-preset-item" role="listitem"><button type="button" class="theme-swatch layout-preset${active ? ' active' : ''}"
    data-layout-id="${_esc(p.id)}" data-kind="${kind}" aria-pressed="${active}" title="${_esc(hint)}">
    ${presetSketch(p, _defaults())}
    <span class="layout-preset-name">${_esc(name)}${changed ? '<span class="layout-preset-changed" title="Changed since applied"> *</span>' : ''}</span>
  </button></div>`;
}

function _renderGrid() {
  const grid = document.getElementById('layout-preset-grid');
  if (!grid) return;
  let phone = false;
  try { phone = window.matchMedia('(max-width: 768px)').matches; } catch (_) {}
  const docks = p => Object.values(p.arrangement?.areas || {}).some(a => (a.groups || []).length);
  grid.innerHTML = LAYOUT_PRESETS.filter(p => !phone || !docks(p)).map(p => _presetCard(p, 'builtin')).join('');
}

function _renderSaved() {
  const list = document.getElementById('layout-saved-list');
  if (!list) return;
  if (!_store.saved.length) {
    list.innerHTML = emptyHtml({ icon: 'window', text: 'No saved layouts yet. Arrange things, name the layout, Save current layout.', compact: true });
    return;
  }
  list.innerHTML = _store.saved.map(p => {
    const active = _store.active === p.id;
    return `<div class="layout-saved-row${active ? ' active' : ''}" role="listitem" data-layout-id="${_esc(p.id)}">
      ${presetSketch(p, _defaults())}
      <span class="layout-saved-name">${_esc(p.name)}</span>
      <button type="button" class="theme-io-btn layout-saved-apply" data-layout-id="${_esc(p.id)}"${active ? ' aria-pressed="true"' : ''}>${active ? 'Applied' : 'Apply'}</button>
      <button type="button" class="theme-io-btn layout-saved-delete" data-layout-id="${_esc(p.id)}" aria-label="Delete layout ${_esc(p.name)}" title="Delete (Undo in the toast)">Delete</button>
    </div>`;
  }).join('');
}

// innerHTML rebuild loses focus; refind by kind + data keys.
const _FOCUS_KINDS = ['layout-preset', 'layout-saved-apply', 'layout-saved-delete'];

function _focusKey() {
  const el = document.activeElement;
  if (!el || !el.classList) return null;
  const kind = _FOCUS_KINDS.find(c => el.classList.contains(c));
  const host = kind && el.closest('#layout-preset-grid, #layout-saved-list');
  if (!host) return null;
  const d = el.dataset;
  return { host: host.id, kind, key: d.layoutId || '',
    index: [...host.querySelectorAll('.' + kind)].indexOf(el) };
}

function _refocus(k) {
  if (!k) return;
  const cur = document.activeElement;
  if (cur && cur !== document.body && cur.isConnected) return;
  const host = document.getElementById(k.host);
  if (!host) return;
  const all = [...host.querySelectorAll('.' + k.kind)].filter(e => !e.disabled);
  const same = all.find(e => (e.dataset.layoutId || '') === k.key);
  const el = same || all[Math.min(Math.max(k.index, 0), all.length - 1)]
    || host.querySelector('button:not([disabled]), input')
    || (k.host === 'layout-saved-list' ? document.getElementById('layout-save-name') : null);
  if (el) el.focus({ preventScroll: true });
}

function _keepingFocus(fn) {
  const k = _focusKey();
  try { fn(); } finally { _refocus(k); }
}

function _renderSizeStatus() {
  const cb = document.getElementById('layout-per-size');
  const st = document.getElementById('layout-per-size-status');
  if (cb) cb.checked = !!_store.perSize;
  if (!st) return;
  if (!_store.perSize) {
    st.textContent = 'Each screen size (Laptop under 1600 px, Desktop under 2400 px, Wide) keeps its own';
    return;
  }
  const cls = sizeClassFor(window.innerWidth);
  const kept = SIZE_CLASSES.filter(c => _store.bySize[c.id]).map(c => c.label);
  st.textContent = `This screen: ${_sizeLabel(cls)} (${window.innerWidth} px). Kept for: ${kept.join(', ') || 'none yet'}`;
}

export function render() {
  if (typeof document === 'undefined') return;
  _keepingFocus(() => {
    _renderGrid();
    _renderSaved();
    _renderSizeStatus();
  });
}

// ── wiring ──────────────────────────────────────────────────────

function _wire() {
  const root = document.querySelector('[data-settings-panel="appearance"]') || document;
  if (root.dataset && root.dataset.layoutWired === '1') return;
  if (root.dataset) root.dataset.layoutWired = '1';
  root.addEventListener('click', (e) => {
    const card = e.target.closest('.layout-preset');
    if (card) { applyPreset(card.dataset.layoutId); return; }
    const apply = e.target.closest('.layout-saved-apply');
    if (apply) { applyPreset(apply.dataset.layoutId); return; }
    const del = e.target.closest('.layout-saved-delete');
    if (del) { _deleteSaved(del.dataset.layoutId); return; }
    if (e.target.closest('#layout-save-go')) _saveCurrent();
  });
  root.addEventListener('change', (e) => {
    const t = e.target;
    if (t.id === 'layout-per-size') _setPerSize(!!t.checked);
  });
  const name = document.getElementById('layout-save-name');
  if (name) name.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); _saveCurrent(); } });
}

/** Chat list scrollbar gutter as --chat-sb on <html>. */
function _measureScrollbar() {
  const h = document.getElementById('chat-history');
  if (!h || !h.offsetWidth) return;
  const cs = getComputedStyle(h);
  const w = h.offsetWidth - h.clientWidth - (parseFloat(cs.borderLeftWidth) || 0) - (parseFloat(cs.borderRightWidth) || 0);
  const px = Math.max(0, Math.round(w)) + 'px';
  if (document.documentElement.style.getPropertyValue('--chat-sb') !== px) {
    document.documentElement.style.setProperty('--chat-sb', px);
  }
}

function _init() {
  if (window.__outisSignedOut) return;
  _measureScrollbar();
  _loadLocal();
  _wire();
  render();
  _sizeClass = _isDesktop() ? sizeClassFor(window.innerWidth) : null;
  _loadServer();
  const later = () => { render(); _rememberForSize(); };
  window.addEventListener('outis:layout-changed', later);
  window.addEventListener('outis:dock-layout', () => { _rememberForSize(); _measureScrollbar(); });
  window.addEventListener('outis-ui-vis-changed', () => _rememberForSize());
  window.addEventListener('resize', () => {
    _measureScrollbar();
    if (_sizeTimer) clearTimeout(_sizeTimer);
    _sizeTimer = setTimeout(() => { _sizeTimer = null; _checkSize(); }, SIZE_SETTLE_MS);
  });
  document.addEventListener('outis:settings-panel-activated', (e) => {
    if (e && e.detail && e.detail.tab === 'appearance') render();
  });
}

if (typeof window !== 'undefined') {
  window.odyLayouts = {
    list: () => [...LAYOUT_PRESETS.map(p => ({ id: p.id, name: p.label, builtin: true })),
      ..._store.saved.map(p => ({ id: p.id, name: p.name, builtin: false }))],
    find: (ref) => findPreset(_store, ref),
    apply: (ref, opts) => applyPreset(ref, opts),
    capture: captureState,
    builtin: builtinPreset,
  };
  if (typeof document !== 'undefined' && document.addEventListener) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _init);
    else _init();
  }
}
