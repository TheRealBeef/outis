import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { registerContextMenu } from '../ui/widgets/contextMenu.js';
import { renderEmpty, renderLoading, renderError } from '../ui/widgets/panelStates.js';
import { createSelectMode } from '../ui/widgets/selectMode.js';
import { relTime } from '../ui/widgets/relTime.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { undoToast } from './trash.js';

const SEARCH_MS = 250;

const _svg = (name, size = 14) => icon(name, { size });
const KIND_ICONS = {
  chats: _svg(CONCEPT.chats), projects: _svg(CONCEPT.projects), research: _svg(CONCEPT.research),
  entities: _svg(CONCEPT.entities), memories: _svg(CONCEPT.memory),
};
const ONE = { chats: 'Chat', projects: 'Project', research: 'Research', entities: 'Entity', memories: 'Memory' };
const RESTORE_ICON = _svg(CONCEPT.restore);
const TRASH_ICON = _svg(CONCEPT.move_to_trash);
const OPEN_ICON = _svg('external-link', 13);

let _host = null;
let _items = [];
let _kinds = [];
let _total = 0;
let _kind = '';
let _query = '';
let _seq = 0;
let _timer = null;
let _onOpen = null;
let _select = null;
const _picked = new Set();

const _key = (it) => `${it.kind}:${it.id}`;
const _find = (key) => _items.find(i => _key(i) === key);
const _label = (kind) => _kinds.find(k => k.key === kind)?.label || kind;

function _daysLeft(iso) {
  const t = Date.parse(iso || '');
  if (Number.isNaN(t)) return '';
  const days = Math.ceil((t - Date.now()) / 86400000);
  return days <= 0 ? 'deleted soon' : `deleted in ${days} day${days === 1 ? '' : 's'}`;
}

/** Render the Archive list into `panel`; `kind` picks a chip; `onOpen(item)` after an Open. */
export function mountArchive(panel, { kind, onOpen } = {}) {
  if (!panel) return;
  _host = panel;
  _onOpen = onOpen || null;
  if (kind !== undefined) _kind = kind || '';
  if (!panel.querySelector('.archive-view')) {
    panel.innerHTML = `
      <div class="archive-view" style="display:flex;flex-direction:column;flex:1;min-height:0;">
        <div class="lib-tab-head">
          <h2><span class="doclib-section-title-icon" aria-hidden="true">${_svg(CONCEPT.archive)}</span>Archive <span class="memory-count archive-count"></span></h2>
          <span class="lib-tab-head-actions">
            <button type="button" class="memory-toolbar-btn archive-select-btn">Select</button>
          </span>
        </div>
        <p class="memory-desc doclib-desc">Archived items keep everything and stop running. Restore puts one back.</p>
        <div class="memory-toolbar">
          <input type="text" class="memory-search-input archive-search" placeholder="Search archive…" aria-label="Search the Archive" />
          <div class="doclib-lang-chips archive-chips" role="group" aria-label="Filter the Archive"></div>
        </div>
        <div class="memory-bulk-bar hidden archive-bulk" style="margin-bottom:5px;">
          <label class="memory-bulk-check-all"><input type="checkbox" class="archive-select-all"> All</label>
          <span class="archive-selected-count">0 selected</span>
          <button type="button" class="memory-toolbar-btn archive-bulk-restore">${RESTORE_ICON}<span>Restore</span></button>
          <button type="button" class="memory-toolbar-btn danger archive-bulk-trash">${TRASH_ICON}<span>Move to Trash</span></button>
          <button type="button" class="memory-toolbar-btn archive-bulk-cancel" hidden title="Cancel (Esc)" aria-label="Cancel">${_svg('x', 11)}</button>
        </div>
        <div class="memory-list archive-list" style="flex:1;overflow-y:auto;min-height:0;"></div>
      </div>`;
    const q = (sel) => panel.querySelector(sel);
    q('.archive-search').addEventListener('input', (e) => {
      _query = e.target.value;
      clearTimeout(_timer);
      _timer = setTimeout(_load, SEARCH_MS);
    });
    q('.archive-chips').addEventListener('click', (e) => {
      const b = e.target.closest('[data-kind]');
      if (!b || b.dataset.kind === _kind) return;
      _kind = b.dataset.kind;
      _load();
    });
    q('.archive-list').addEventListener('click', _onListClick);
    q('.archive-list').addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' || e.target.closest('button, input')) return;
      const row = e.target.closest('.archive-row');
      const it = row && _find(row.dataset.key);
      if (it) _open(it);
    });
    q('.archive-bulk-restore').addEventListener('click', () => _bulk('restore'));
    q('.archive-bulk-trash').addEventListener('click', () => _bulk('trash'));
    _select = createSelectMode({
      bar: () => q('.archive-bulk'), button: () => q('.archive-select-btn'),
      selectAll: () => q('.archive-select-all'), count: () => q('.archive-selected-count'),
      cancel: () => q('.archive-bulk-cancel'),
      actions: [() => q('.archive-bulk-restore'), () => q('.archive-bulk-trash')],
      visibleIds: () => _items.map(_key), selected: _picked, rerender: _renderList,
      cards: { selector: '.archive-list .archive-row', id: row => row.dataset.key },
    }).wire();
  }
  const search = panel.querySelector('.archive-search');
  if (search && search.value !== _query) search.value = _query;
  _load();
}

/** Re-read the list (live pings, Trash restores) when mounted. */
export function refreshArchive() {
  if (_host && _host.isConnected) _load();
}

async function _load() {
  if (!_host) return;
  const list = _host.querySelector('.archive-list');
  const seq = ++_seq;
  if (list && !_items.length) renderLoading(list);
  const params = new URLSearchParams();
  if (_kind) params.set('kind', _kind);
  if (_query.trim()) params.set('q', _query.trim());
  try {
    const data = await apiJson(`/api/archive${params.toString() ? `?${params}` : ''}`, { fallback: "Couldn't load the Archive" });
    if (seq !== _seq) return;
    _items = Array.isArray(data.items) ? data.items : [];
    _kinds = Array.isArray(data.kinds) ? data.kinds : [];
    _total = Number(data.total || _items.length);
    _select?.prune(_items.map(_key));
    _render();
  } catch (e) {
    if (seq !== _seq) return;
    if (e?.status === 404 && _kind) { _kind = ''; _load(); return; }
    renderError(list, { text: "Couldn't load the Archive.", error: e, onRetry: _load });
  }
}

function _render() {
  if (!_host) return;
  const all = _kinds.reduce((n, k) => n + (Number(k.count) || 0), 0);
  const count = _host.querySelector('.archive-count');
  if (count) count.textContent = `${all} item${all === 1 ? '' : 's'}`;
  const chips = _host.querySelector('.archive-chips');
  if (chips) {
    const chip = (key, label, n) => `<button type="button" class="skills-summary-chip trash-chip${_kind === key ? ' active' : ''}" data-kind="${esc(key)}" aria-pressed="${_kind === key}"><span>${esc(label)}</span><strong>${n}</strong></button>`;
    chips.innerHTML = chip('', 'All', all) + _kinds.filter(k => k.count || _kind === k.key).map(k => chip(k.key, k.label, k.count)).join('');
  }
  _renderList();
}

function _rowHtml(it) {
  const key = _key(it);
  const picking = _select?.isActive();
  const meta = [
    _kind ? '' : (ONE[it.kind] || _label(it.kind)), it.detail,
    it.archived_at ? `archived ${relTime(it.archived_at)}` : '',
    it.expires_at ? _daysLeft(it.expires_at) : '',
  ].filter(Boolean).map(esc).join(' · ');
  return `
    <div class="memory-item trash-row archive-row" data-key="${esc(key)}" data-kind="${esc(it.kind)}" data-id="${esc(it.id)}" tabindex="0">
      <div style="display:flex;align-items:center;gap:8px;width:100%;">
        ${picking ? `<input type="checkbox" class="memory-select-cb" aria-label="Select ${esc(it.title)}"${_picked.has(key) ? ' checked' : ''}>` : ''}
        <span class="trash-row-icon" aria-hidden="true" style="opacity:max(0.6, var(--dim-min));display:inline-flex;">${KIND_ICONS[it.kind] || KIND_ICONS.notes}</span>
        <div style="flex:1;min-width:0;cursor:pointer;" data-arc-act="open" title="Open">
          <div class="memory-item-title" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(it.title)}</div>
          <div class="memory-item-meta" style="font-size:calc(10px * var(--font-scale));opacity:max(0.5, var(--dim-min));margin-top:2px;">${meta}</div>
        </div>
        <span style="display:inline-flex;align-items:center;gap:6px;flex-shrink:0;">
        <button type="button" class="memory-toolbar-btn archive-open" data-arc-act="open" title="Open" aria-label="Open ${esc(it.title)}" style="display:inline-flex;align-items:center;">${OPEN_ICON}</button>
        <button type="button" class="memory-toolbar-btn archive-restore" data-arc-act="restore" title="Make it active again" style="display:inline-flex;align-items:center;gap:4px;">${RESTORE_ICON}<span>Restore</span></button>
        <button type="button" class="memory-toolbar-btn danger archive-trash" data-arc-act="trash" title="Move to Trash" aria-label="Move ${esc(it.title)} to Trash" style="display:inline-flex;align-items:center;">${TRASH_ICON}</button>
        </span>
      </div>
    </div>`;
}

function _renderList() {
  const list = _host?.querySelector('.archive-list');
  if (!list) return;
  if (!_items.length) {
    if (_query.trim() || _kind) {
      renderEmpty(list, { icon: 'search', text: 'Nothing archived matches.', className: 'archive-none', action: { label: 'Clear search', onClick: () => {
        _query = '';
        _kind = '';
        const input = _host.querySelector('.archive-search');
        if (input) input.value = '';
        _load();
      } } });
    } else {
      renderEmpty(list, { icon: 'archive', text: 'Nothing archived.', className: 'archive-none' });
    }
    return;
  }
  const more = _total > _items.length
    ? `<div class="memory-item-meta archive-more" style="opacity:max(0.6, var(--dim-min));padding:6px 2px;">Showing the newest ${_items.length} of ${_total}; search to find older ones.</div>` : '';
  list.innerHTML = _items.map(_rowHtml).join('') + more;
}

function _onListClick(e) {
  const row = e.target.closest('.archive-row');
  const it = row && _find(row.dataset.key);
  if (!it) return;
  if (_select?.isActive()) {
    if (e.target.closest('[data-arc-act="restore"], [data-arc-act="trash"]')) { /* row buttons still act */ }
    else {
      const on = _select.toggleId(_key(it));
      const cb = row.querySelector('.memory-select-cb');
      if (cb) cb.checked = on;
      return;
    }
  }
  const act = e.target.closest('[data-arc-act]')?.dataset.arcAct;
  if (act) _act(act, it);
}

const _post = (it, what) => apiJson(`/api/archive/${encodeURIComponent(it.kind)}/${encodeURIComponent(it.id)}/${what}`, { method: 'POST' });

function _drop(keys) {
  const gone = new Set(keys);
  _items = _items.filter(i => !gone.has(_key(i)));
  for (const k of _kinds) k.count = Math.max(0, k.count - [...gone].filter(g => g.startsWith(`${k.key}:`)).length);
  _total = Math.max(_items.length, _total - gone.size);
  for (const k of gone) _picked.delete(k);
  _render();
}

function _afterChange(kinds) {
  if (kinds.has('chats') || kinds.has('projects')) {
    try { window.sessionModule?.loadSessions?.(); } catch (_) { /* chat list */ }
  }
}

async function _act(act, it) {
  if (act === 'open') { _open(it); return; }
  if (act === 'restore') {
    try {
      await _post(it, 'restore');
      _drop([_key(it)]);
      _afterChange(new Set([it.kind]));
      uiModule.undoToastFor(`Restored "${it.title}"`, async () => {
        try { await _post(it, 'archive'); } catch (e) { uiModule.showError(`Could not archive again: ${e.message || e}`); }
        _afterChange(new Set([it.kind]));
        refreshArchive();
      });
    } catch (e) {
      uiModule.showError(`Restore failed: ${e.message || e}`);
    }
    return;
  }
  if (act === 'trash') {
    try {
      const out = await _post(it, 'trash');
      _drop([_key(it)]);
      _afterChange(new Set([it.kind]));
      if (out?.undo) undoToast(`Moved "${it.title}" to Trash`, out.undo.source, out.undo.id, { onRestored: refreshArchive });
    } catch (e) {
      uiModule.showError(`Move to Trash failed: ${e.message || e}`);
    }
  }
}

async function _bulk(what) {
  const picked = _items.filter(i => _picked.has(_key(i)));
  if (!picked.length) return;
  const done = [], undo = new Map();
  let failed = 0;
  for (const it of picked) {
    try {
      const out = await _post(it, what);
      done.push(it);
      if (out?.undo) undo.set(out.undo.source, [...(undo.get(out.undo.source) || []), out.undo.id]);
    } catch (_) { failed += 1; }
  }
  _select?.exit({ render: false });
  _drop(done.map(_key));
  _afterChange(new Set(done.map(i => i.kind)));
  const n = done.length;
  const noun = `${n} item${n === 1 ? '' : 's'}`;
  if (what === 'trash' && undo.size) {
    undoToast(`Moved ${noun} to Trash`, [...undo].map(([source, ids]) => ({ source, ids })), null, { onRestored: refreshArchive });
  } else if (what === 'restore' && n) {
    uiModule.undoToastFor(`Restored ${noun}`, async () => {
      for (const it of done) { try { await _post(it, 'archive'); } catch (_) { /* gone */ } }
      _afterChange(new Set(done.map(i => i.kind)));
      refreshArchive();
    });
  }
  if (failed) uiModule.showError(`${failed} item${failed === 1 ? '' : 's'} could not be changed.`);
}

async function _hashOpen(hash) {
  const m = await import('../ui/boot/lazyModules.js');
  m.openHref(hash);
}

function _open(it) {
  try {
    if (it.href) _hashOpen(it.href);
  } catch (e) {
    console.warn('[archive] open', e);
  }
  try { _onOpen?.(it); } catch (_) { /* caller */ }
}

registerContextMenu('.archive-list .archive-row', (row) => {
  const it = _find(row.dataset.key);
  if (!it) return [];
  return [
    { label: 'Open', icon: OPEN_ICON, action: () => _act('open', it) },
    { label: 'Restore', icon: RESTORE_ICON, action: () => _act('restore', it) },
    { label: 'Select', icon: _svg('square-check-big'), action: () => _select?.enterWith(_key(it)) },
    { label: 'Move to Trash', icon: TRASH_ICON, danger: true, action: () => _act('trash', it) },
  ];
});

const archiveModule = { mountArchive, refreshArchive };
export default archiveModule;
