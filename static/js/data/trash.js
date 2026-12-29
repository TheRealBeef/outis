import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { registerToastReplay } from '../ui/widgets/toastCenter.js';
import { registerContextMenu } from '../ui/widgets/contextMenu.js';
import { renderEmpty } from '../ui/widgets/libraryChrome.js';
import { renderLoading, renderError } from '../ui/widgets/panelStates.js';
import { showHousekeepingResult } from './housekeepingRuns.js';
import { relTime } from '../ui/widgets/relTime.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { openWindow } from '../ui/window/registry.js';

const _svg = (name, size = 14) => icon(name, { size });
export const TRASH_ICON = _svg(CONCEPT.trash);
const ICONS = {
  pages: _svg('file'),
  folders: _svg('folder'),
  documents: _svg(CONCEPT.documents),
  chats: _svg('message-square'),
  wiki_images: _svg('image'),
  tasks: _svg(CONCEPT.tasks),
  task_lists: _svg('list-checks'),
  research: _svg(CONCEPT.research),
  users: _svg('user'),
  automation_runs: _svg('clock'),
  automations: _svg(CONCEPT.automations),
  memories: _svg(CONCEPT.memory),
  skills: _svg(CONCEPT.skills),
  editor_drafts: _svg(CONCEPT.draft),
  restore: _svg(CONCEPT.restore),
};

const _url = (source, id) => `/api/trash/${encodeURIComponent(source)}/${encodeURIComponent(id)}`;

function _post(url, method = 'POST') {
  return apiJson(url, { method });
}

/** Move one item to Trash. */
export function moveToTrash(source, id) { return _post(_url(source, id)); }
export function restoreFromTrash(source, id) { return _post(`${_url(source, id)}/restore`); }
export function purgeFromTrash(source, id, { withKnowledge = false } = {}) {
  return apiJson(_url(source, id), { method: 'DELETE', query: withKnowledge ? { with_knowledge: 1 } : undefined });
}

/** Question text for a purged chat's knowledge (``{memories, skills}``); '' when it left none. Exported for tests. */
export function chatKnowledgeText(k) {
  const mem = Number(k?.memories) || 0;
  const skills = Array.isArray(k?.skills) ? k.skills : [];
  if (!mem && !skills.length) return '';
  const parts = [];
  if (mem) parts.push(`${mem} ${mem === 1 ? 'memory' : 'memories'} (facts, rules and preferences)`);
  if (skills.length) parts.push(`${skills.length} ${skills.length === 1 ? 'skill' : 'skills'} (${skills.slice(0, 5).join(', ')}${skills.length > 5 ? ', …' : ''})`);
  return `Also remove the knowledge that came from this chat? ${parts.join(' and ')}. Memories are forgotten for good; skills go to the Skills bin.`;
}

/** Purge dialog's second question for a chat: true = remove its knowledge too (default keep). */
async function _askChatKnowledge(id) {
  let k = null;
  try { k = await apiJson(`${_url('chats', id)}/knowledge`); } catch (_) { return false; }
  const text = chatKnowledgeText(k);
  if (!text) return false;
  return (await uiModule.styledConfirm(text, { title: 'Knowledge from this chat', confirmText: 'Remove it too',
    cancelText: 'Keep knowledge', danger: true })) === true;
}

/** Move many of one source; resolves { moved, failed: [{ id, error }] }. */
export async function moveManyToTrash(source, ids) {
  const moved = [], failed = [];
  for (const id of ids || []) {
    try { await moveToTrash(source, id); moved.push(id); }
    catch (e) { failed.push({ id, error: e.message || String(e) }); }
  }
  return { moved, failed };
}

/** Undo toast after delete. `id` may be a list. `source` may be [{ source, ids }] (mixed batch, `id` unused);
 * `extraActions` go before Open Trash, `duration` overrides UNDO_TOAST_MS. */
export function undoToast(message, source, id, { onRestored, extraActions = [], duration } = {}) {
  const groups = Array.isArray(source) ? source.filter(g => g?.ids?.length)
    : [{ source, ids: Array.isArray(id) ? id : [id] }];
  if (!groups.length) return;
  const plain = groups.map(g => ({ source: String(g.source), ids: g.ids.map(String) }));
  uiModule.undoToastFor(message || 'Moved to Trash', () => _restoreGroups(plain, onRestored), {
    duration,
    replay: { kind: 'trash-restore', args: { groups: plain } },
    extraActions: [...extraActions, { label: 'Open Trash', onAction: () => openTrash(plain[0].source),
      replay: { kind: 'trash-open', args: { source: plain[0].source } } }],
  });
  _changed();
}

async function _restoreGroups(groups, onRestored = null, { replay = false } = {}) {
  let replaced = null;
  const back = [];
  let gone = 0;
  try {
    for (const g of groups) {
      for (const one of g.ids) {
        try {
          replaced = (await restoreFromTrash(g.source, one))?.replaced || replaced;
          back.push([g.source, one]);
        } catch (e) {
          if (!(replay && e.status === 404)) throw e;
          gone += 1;
        }
      }
    }
  } catch (e) {
    if (back.length) { _announceRestored(back); _changed(); }
    uiModule.showError(`Could not restore: ${e.message || e}`);
    return e.status === 404 ? null : false;
  }
  if (!back.length && gone) {
    uiModule.showError('Could not restore: no longer in the Trash');
    return null;
  }
  _restoredToast('Restored', replaced);
  try { onRestored?.(); } catch (_) { /* caller's refresh */ }
  _announceRestored(back);
  _changed();
  return true;
}

function _announceRestored(items) {
  for (const [source, id] of items) {
    try { document.dispatchEvent(new CustomEvent('trash:restored', { detail: { source, id } })); } catch (_) { /* listener */ }
  }
}

registerToastReplay('trash-restore', (args) => {
  const groups = (Array.isArray(args?.groups) ? args.groups : [])
    .filter(g => g && typeof g.source === 'string' && Array.isArray(g.ids))
    .map(g => ({ source: g.source, ids: g.ids.map(String) }));
  return groups.length ? _restoreGroups(groups, null, { replay: true }) : null;
});
registerToastReplay('trash-open', (args) => openTrash(typeof args?.source === 'string' ? args.source : ''));

/** Say when restore replaced a live copy; Undo restores that copy. */
function _restoredToast(message, replaced) {
  if (!replaced?.id) { uiModule.showToast(message); return; }
  undoToast(`${message}; the default copy that replaced it is in the Trash`, replaced.source, replaced.id);
}

/** Archive & Trash window on its Trash tab, `source` first. */
export function openTrash(source = '') {
  setTrashFilter(source);
  openWindow('archive', { view: 'trash', source });
}


let _host = null;
let _items = [];
let _sources = [];
let _keepDays = 30;
let _filter = '';
let _query = '';
let _loading = false;

function _changed() {
  if (_host && _host.isConnected) _load();
}

function _when(iso) {
  return relTime(iso);
}

function _left(iso) {
  if (!_keepDays || !iso) return '';
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return '';
  const days = Math.max(0, Math.ceil(_keepDays - (Date.now() - t) / 86400000));
  return days <= 0 ? 'deleted for good soon' : `${days} day${days === 1 ? '' : 's'} left`;
}

/** Render Trash into `panel`. */
export function mountTrash(panel) {
  if (!panel) return;
  _host = panel;
  if (!panel.querySelector('.trash-view')) {
    panel.innerHTML = `
      <div class="trash-view" style="display:flex;flex-direction:column;flex:1;min-height:0;">
        <div class="lib-tab-head">
          <h2><span class="doclib-section-title-icon" aria-hidden="true">${TRASH_ICON}</span>Trash <span class="memory-count trash-count"></span></h2>
          <span class="lib-tab-head-actions">
            <button type="button" class="memory-toolbar-btn danger trash-empty" title="Delete everything in the Trash for good">Empty trash</button>
          </span>
        </div>
        <p class="memory-desc doclib-desc trash-desc"></p>
        <div class="memory-toolbar">
          <input type="text" class="memory-search-input trash-search" placeholder="Search trash…" aria-label="Search the Trash" />
          <div class="doclib-lang-chips trash-chips" role="group" aria-label="Filter the Trash"></div>
        </div>
        <div class="memory-list trash-list" style="flex:1;overflow-y:auto;min-height:0;"></div>
      </div>`;
    panel.querySelector('.trash-search').addEventListener('input', (e) => { _query = e.target.value; _render(); });
    panel.querySelector('.trash-chips').addEventListener('click', (e) => {
      const b = e.target.closest('[data-source]');
      if (!b) return;
      _filter = b.dataset.source;
      _render();
    });
    panel.querySelector('.trash-empty').addEventListener('click', _emptyAll);
    panel.querySelector('.trash-list').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-trash-act]');
      const row = e.target.closest('.trash-row');
      if (!btn || !row) return;
      const it = _items.find(i => i.source === row.dataset.source && i.id === row.dataset.id);
      if (it) _act(btn.dataset.trashAct, it);
    });
  }
  _load();
}

/** Show only one source. */
export function setTrashFilter(source) { _filter = source || ''; }

async function _load() {
  if (_loading || !_host) return;
  _loading = true;
  const list = _host.querySelector('.trash-list');
  if (list && !_items.length) renderLoading(list);
  try {
    const data = await apiJson('/api/trash', { fallback: "Couldn't load the Trash" });
    _items = data.items || [];
    _sources = data.sources || [];
    _keepDays = Number(data.keep_days || 0);
    _render();
  } catch (e) {
    renderError(list, { text: "Couldn't load the Trash.", error: e, onRetry: _load });
  } finally {
    _loading = false;
  }
}

function _visible() {
  const q = _query.trim().toLowerCase();
  return _items.filter(i => (!_filter || i.source === _filter)
    && (!q || `${i.title} ${i.detail}`.toLowerCase().includes(q)));
}

function _render() {
  if (!_host) return;
  const desc = _host.querySelector('.trash-desc');
  if (desc) desc.textContent = _keepDays
    ? `Deleted items wait here ${_keepDays} days, then are deleted for good. Restore puts one back where it was.`
    : 'Deleted items wait here until you empty the Trash. Restore puts one back where it was.';
  const count = _host.querySelector('.trash-count');
  if (count) count.textContent = `${_items.length} item${_items.length === 1 ? '' : 's'}`;
  const chips = _host.querySelector('.trash-chips');
  if (chips) {
    const n = (key) => _items.filter(i => i.source === key).length;
    const chip = (key, label, count) => `<button type="button" class="skills-summary-chip trash-chip${_filter === key ? ' active' : ''}" data-source="${_esc(key)}" aria-pressed="${_filter === key}"><span>${_esc(label)}</span><strong>${count}</strong></button>`;
    chips.innerHTML = chip('', 'All', _items.length)
      + _sources.filter(s => n(s.key) || _filter === s.key).map(s => chip(s.key, s.label, n(s.key))).join('');
  }
  const emptyBtn = _host.querySelector('.trash-empty');
  if (emptyBtn) {
    emptyBtn.disabled = !_items.length;
    emptyBtn.textContent = _filter ? 'Empty these' : 'Empty trash';
  }
  const list = _host.querySelector('.trash-list');
  if (!list) return;
  const rows = _visible();
  if (!rows.length) {
    if (_items.length) {
      renderEmpty(list, { icon: 'search', text: 'Nothing in the Trash matches.', className: 'trash-none', action: { label: 'Clear search', onClick: () => {
        _query = '';
        _filter = '';
        const input = _host.querySelector('.trash-search');
        if (input) input.value = '';
        _render();
      } } });
    } else {
      renderEmpty(list, { icon: 'trash', text: 'The Trash is empty.', className: 'trash-none' });
    }
    return;
  }
  list.innerHTML = rows.map(i => `
    <div class="memory-item trash-row" data-source="${_esc(i.source)}" data-id="${_esc(i.id)}" tabindex="0">
      <div style="display:flex;align-items:center;gap:8px;width:100%;flex-wrap:wrap;">
        <span class="trash-row-icon" aria-hidden="true" style="opacity:max(0.6, var(--dim-min));display:inline-flex;">${ICONS[i.source] || ICONS.documents}</span>
        <div style="flex:1;min-width:140px;">
          <div class="memory-item-title" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${_esc(i.title)}</div>
          <div class="memory-item-meta" style="font-size:calc(10px * var(--font-scale));opacity:max(0.5, var(--dim-min));margin-top:2px;">${[i.detail, _when(i.deleted_at), _left(i.deleted_at)].filter(Boolean).map(_esc).join(' · ')}</div>
        </div>
        <button type="button" class="memory-toolbar-btn trash-restore" data-trash-act="restore" title="Put it back where it was" style="display:inline-flex;align-items:center;gap:4px;">${ICONS.restore}<span>Restore</span></button>
        <button type="button" class="memory-toolbar-btn danger trash-purge" data-trash-act="purge" title="Delete forever">Delete forever</button>
      </div>
    </div>`).join('');
}

async function _act(act, it) {
  if (act === 'restore') {
    try {
      const res = await restoreFromTrash(it.source, it.id);
      _restoredToast(`Restored "${it.title}"`, res?.replaced);
      _items = _items.filter(x => !(x.source === it.source && x.id === it.id));
      _render();
      _announceRestored([[it.source, it.id]]);
    } catch (e) {
      uiModule.showError(`Restore failed: ${e.message || e}`);
    }
    return;
  }
  if (act === 'purge') {
    const linked = it.source === 'documents' ? await import('../documents/referenceDialog.js').then(m => m.linkedFromNote(it.id)).catch(() => '') : '';
    const ok = it.source === 'projects'
      ? await import('../projects/spot.js').then(m => m.askPurgeProject(it.id, it.title))
      : await uiModule.styledConfirm(`Delete "${it.title}" forever?${linked} This can't be undone.`, { confirmText: 'Delete forever', danger: true });
    if (!ok) return;
    const withKnowledge = it.source === 'chats' ? await _askChatKnowledge(it.id) : false;
    try {
      await purgeFromTrash(it.source, it.id, { withKnowledge });
      _items = _items.filter(x => !(x.source === it.source && x.id === it.id));
      _render();
      _load();
    } catch (e) {
      uiModule.showError(`Delete failed: ${e.message || e}`);
    }
  }
}

async function _emptyAll() {
  const label = _filter ? (_sources.find(s => s.key === _filter)?.label || _filter) : '';
  const n = _filter ? _items.filter(i => i.source === _filter).length : _items.length;
  if (!n) return;
  const ok = await uiModule.styledConfirm(
    `Delete ${n} item${n === 1 ? '' : 's'}${label ? ` (${label})` : ''} in the Trash for good? This can't be undone.`,
    { confirmText: 'Empty trash', danger: true });
  if (!ok) return;
  try {
    const out = await _post(`/api/trash/empty${_filter ? `?source=${encodeURIComponent(_filter)}` : ''}`);
    if (out.run) showHousekeepingResult(out.run);
    const kept = out.kept || [];
    if (kept.length) _keptToast(out.message || `Deleted ${out.purged || 0} for good. ${kept.length} kept.`, kept);
    else if (!out.run) uiModule.showToast(out.message || `Deleted ${out.purged || 0} for good`);
  } catch (e) {
    uiModule.showError(`Emptying the Trash failed: ${e.message || e}`);
  }
  _load();
}

function _keptToast(message, kept) {
  uiModule.showToast(message, {
    kind: 'warning', duration: 12000, action: kept[0]?.action_label || 'Try again',
    onAction: async () => {
      let failed = 0;
      for (const k of kept) {
        try {
          await purgeFromTrash(k.source, k.id);
        } catch (_) { failed += 1; }
      }
      if (failed) uiModule.showError(`${failed} item${failed === 1 ? '' : 's'} still could not be deleted.`);
      _load();
    },
  });
}

registerContextMenu('.trash-list .trash-row', (row) => {
  const it = _items.find(i => i.source === row.dataset.source && i.id === row.dataset.id);
  if (!it) return [];
  return [
    { label: 'Restore', icon: ICONS.restore, action: () => _act('restore', it) },
    { label: 'Delete forever', icon: TRASH_ICON, danger: true, action: () => _act('purge', it) },
  ];
});

const trashModule = { mountTrash, setTrashFilter, openTrash, undoToast, moveToTrash, moveManyToTrash, restoreFromTrash, purgeFromTrash };
export default trashModule;
