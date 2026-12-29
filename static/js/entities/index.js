/** Entities window on the list kit (ui/widgets/listKit.js): nav (views, kinds) | list | detail. Listens for
 * `outis:open-entity` ({detail:{id}}) and `outis:entities-changed`. */

import { tidyControl } from '../data/windowTidy.js';
import { orderActionMenuItems } from '../ui/widgets/actionMenuOrder.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { buildToolWindow, closeToolWindow, settleClosingWindow, isClosingWindow } from '../ui/window/shell.js';
import { bindMenuDismiss, dismissOrRemove, registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { isMinimized as modalIsMinimized, restore as modalRestore } from '../ui/window/modalManager.js';
import * as api from './api.js';
import { esc, attachEntityPicker, portalZ, relink } from './chips.js';
import { renderLoading, renderError } from '../ui/widgets/panelStates.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { mountEntityMap } from './graph.js';
import { mountTimelineAll } from './timelineAll.js';
import { list as listQuestions } from './questions.js';
import { listedQuestion } from './questionsView.js';
import { liveWindow } from '../ui/window/liveWindow.js';
import { fmtDate } from '../ui/widgets/fmtTime.js';
import { upgradeDateFields } from '../ui/widgets/dateField.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import * as src from './sources.js';
import { isPhone } from '../ui/boot/viewport.js';
import { placeNear } from '../ui/widgets/placement.js';
import { createListKit, writeView } from '../ui/widgets/listKit.js';
import { seenAdapter } from '../ui/widgets/listKitNew.js';
import { diffBlockHtml } from '../ui/widgets/newSince.js';
import { timelineTab } from '../ui/widgets/timeline.js';
import { undoToast } from '../data/trash.js';
import { openWindow } from '../ui/window/registry.js';

const ICONS = {
  entities: 'contact',
  all: 'layout-grid',
  inbox: 'inbox',
  archive: 'archive',
  x: 'x',
  plus: 'plus',
  search: 'search',
  back: 'chevron-left',
  more: 'ellipsis',
  check: 'check',
  merge: 'merge',
  trash: 'trash-2',
  move: 'folder-input',
  download: 'download',
  graph: 'waypoints',
  question: 'circle-help',
  open: 'external-link',
  wiki: 'book-open-text',
};

export function icon(name, size = 14) {
  return drawIcon(ICONS[name] || name, { size });
}

const OPENABLE_LINKS = new Set(['task', 'note', 'event', 'document', 'chat', 'memory', 'project']);
const LINK_LABELS = { note: 'Note', task: 'Task', event: 'Event', email: 'Email', document: 'Document', memory: 'Memory', chat: 'Chat', file: 'File', project: 'Project' };
const LIST_FIELDS = ['aliases', 'context_words', 'emails', 'phones'];
const kindIco = (kind, size) => icon(api.kindIcon(kind), size);
const NO_ADD_VIEWS = new Set(['new', 'archived', 'questions', 'map', 'timeline']);

const S = {
  counts: null,
  relTypes: ['related_to'],
  questions: [],
  suggestions: [],
  unconfirmed: [],
  qEntity: null,
  relLabels: {},
  selectedId: null,
  selected: null,
};

let _kit = null;
let _win = null;
let _observer = null;
let _reloadTimer = null;
let _map = null;
let _mapFocus = null;
let _head = null;
let _detailsHost = null;
let _full = { id: null, p: null };
let _quickEsc = null;
let _qSeq = 0;
let _mounting = null;

function $(sel) { return document.querySelector(`#entities-modal ${sel}`); }
function _err(e) {
  const raw = String(e && e.message ? e.message : e).trim();
  const msg = raw === 'entity not found' ? 'This entity no longer exists.'
    : raw.charAt(0).toUpperCase() + raw.slice(1) + (/[.!?]$/.test(raw) ? '' : '.');
  uiModule.showToast(msg, 3000);
}
function _changed() { window.dispatchEvent(new CustomEvent('outis:entities-changed')); }
const _nav = () => _kit?.state.nav || 'all';
const _items = () => (_kit ? _kit.items() : []);

// ── open / close ────────────────────────────────────────────────

export function isEntitiesOpen() {
  return isWindowShown(document.getElementById('entities-modal')) && !isClosingWindow('entities-modal');
}

export async function openEntities(opts = {}) {
  const view = typeof opts.view === 'string' && opts.view ? opts.view : null;
  if (view === 'questions') S.qEntity = typeof opts.entity === 'string' && opts.entity ? opts.entity : null;
  settleClosingWindow('entities-modal');
  if (document.getElementById('entities-modal')) {
    if (modalIsMinimized('entities-modal')) modalRestore('entities-modal');
    document.getElementById('entities-modal')?.classList.remove('hidden');
    if (view && _kit && view !== _nav()) _kit.setNav(view);
    else if (view === 'questions' && _kit) _kit.reload();
    if (opts.id) await openEntity(opts.id);
    return;
  }
  if (view) writeView('entities', { nav: view });
  _win = buildToolWindow({
    id: 'entities-modal', titleId: 'entities-modal-title', closeId: 'entities-close',
    title: 'Entities', icon: icon('entities', 14), gear: 'memory#set-entities-card',
    contentClass: 'todos-modal-content entities-modal-content',
    onClose: () => closeEntities(),
    body: '<div class="entities-kit-host"></div>',
  });
  const modal = _win.modal;
  modal.addEventListener('click', (e) => { if (e.target === modal) closeEntities(); });
  _observer = new MutationObserver(() => { if (!document.getElementById('entities-modal')) _teardown(); });
  _observer.observe(document.body, { childList: true });
  _mounting = _mount(modal.querySelector('.entities-kit-host'));
  const ok = await _mounting;
  _mounting = null;
  if (!ok) return;
  if (opts.id) await openEntity(opts.id, { step: false });
  // No input focus on phone (keyboard); never take focus moved elsewhere during load.
  if (!opts.id && !isPhone()) setTimeout(() => {
    const a = document.activeElement;
    if (!a || a === document.body || modal.contains(a)) $('#entities-search')?.focus({ preventScroll: true });
  }, 50);
}

function _teardown() {
  if (_observer) { _observer.disconnect(); _observer = null; }
  clearTimeout(_reloadTimer); _reloadTimer = null;
  _quickEsc?.drop?.(); _quickEsc = null;
  _map?.destroy(); _map = null;
  _kit?.destroy(); _kit = null;
  _win = null; _head = null; _detailsHost = null; _full = { id: null, p: null };
  S.selectedId = null; S.selected = null; S.qEntity = null;
  document.querySelectorAll('.entity-picker-menu, .entities-menu').forEach(m => dismissOrRemove(m));
}

export function closeEntities() {
  const modal = document.getElementById('entities-modal');
  _teardown();
  if (!modal) return;
  if (!closeToolWindow(modal)) modal.remove();
}

/** Open window at one entity. opts.step false: not a Back step (window opening). */
export async function openEntity(id, { step = true } = {}) {
  if (!id) return;
  settleClosingWindow('entities-modal');
  if (!_kit && _mounting) await _mounting;
  if (!document.getElementById('entities-modal') || !_kit) { if (!document.getElementById('entities-modal')) await openEntities({ id }); return; }
  let entity;
  try { entity = await api.get(id); } catch (e) { _err(e); return; }
  if (!_kit) return;
  if (!_items().some(i => i.id === id)) {
    const want = entity.status === 'archived' ? 'archived' : 'all';
    if (_kit.state.q) _kit.search('');
    if (want !== _nav()) _kit.setNav(want);
    await _kit.reload();
  }
  await _kit?.open(id, { step });
}

// ── data ────────────────────────────────────────────────────────

const relationTypes = () => S.relTypes;

async function _loadCounts() {
  try { S.counts = await api.counts(); } catch (_) { S.counts = null; }
  if (S.relTypes.length < 2) {
    try { const r = await api.relationTypesOnce(); S.relTypes = r.types; S.relLabels = r.labels; } catch (_) { /* keep related_to */ }
  }
  _kit?.setNav(_navList());
}

function _query(view, q) {
  if (view === 'new') return { new: true, q };
  if (view === 'archived') return { status: 'archived', q };
  if (view === 'all') return { q };
  return { kind: view, q };
}

/** Full entity of the open detail (one fetch shared by head and Details tab). */
function _fullEntity(id, { fresh = false } = {}) {
  if (fresh || _full.id !== id || !_full.p) {
    const p = api.get(id);
    _full = { id, p };
    p.catch(() => { if (_full.p === p) _full = { id: null, p: null }; });
  }
  return _full.p;
}

/** Map view, optionally around one entity. */
export async function openEntityMap(id = '', depth = 1) {
  _mapFocus = id ? { id, depth } : null;
  await openEntities({ view: 'map' });
  if (_mapFocus && _map) { _map.focus(_mapFocus.id, _mapFocus.depth); _mapFocus = null; }
}

function _reloadSoon(delay = 250) {
  clearTimeout(_reloadTimer);
  _reloadTimer = setTimeout(() => { _kit?.reload({ keepScroll: true }); _loadCounts(); }, delay);
}

// ── kit ─────────────────────────────────────────────────────────

function _relLabel(type, direction) {
  const l = S.relLabels[type];
  return (l && (direction === 'in' ? l.in : l.out)) || String(type || '').replace(/_/g, ' ');
}

function _navList() {
  const c = S.counts || { by_kind: {}, all: 0, new: 0, archived: 0 };
  const byKind = c.by_kind || {};
  const asked = (c.questions || 0) + (c.merge_suggestions || 0);
  const kinds = [...api.KINDS, ...api.LEGACY_KINDS.filter(k => byKind[k.id])];
  return [
    { key: 'all', label: 'All', title: 'All entities', icon: ICONS.all, count: c.all || '' },
    { key: 'new', label: 'New', title: 'New since you looked', icon: ICONS.inbox, count: c.new || '', className: c.new ? 'entities-nav-new' : '' },
    { key: 'questions', label: 'Questions', title: 'Questions — not sure who this is', icon: ICONS.question,
      count: asked || '', className: asked ? 'entities-nav-new' : '' },
    { key: 'map', label: 'Map', icon: ICONS.graph },
    { key: 'timeline', label: 'Timeline', icon: 'calendar-range' },
    ...kinds.map(k => ({ key: k.id, label: k.label, icon: k.icon, count: byKind[k.id] || '', group: 'Kinds' })),
    { key: 'archived', label: 'Archived', icon: ICONS.archive, count: c.archived || '', tail: true,
      title: 'Archived entities (Archive & Trash)', run: () => openWindow('archive', { kind: 'entities' }) },
  ];
}

function _emptyFor(state) {
  if (state.nav === 'new') return { icon: 'people', text: 'Nothing new since you looked. Entities the assistant finds or changes show up here.' };
  if (state.nav === 'archived') return { icon: 'people', text: 'Nothing archived.' };
  if (state.nav === 'all') return { icon: 'people', text: 'No entities yet.', action: { label: 'New entity', run: () => _showQuick(true) } };
  const k = api.kindSpec(state.nav);
  return { icon: 'people', text: k ? `No ${k.label.toLowerCase()} yet.` : 'No entities yet.' };
}

async function _mount(host) {
  try { await api.loadKinds(); } catch (e) {
    renderError(host, { text: "Couldn't load entities.", error: e, onRetry: () => { host.replaceChildren(); _mount(host); } });
    return false;
  }
  if (!document.getElementById('entities-modal')) return false;
  _kit = createListKit(host, {
    key: 'entities',
    noun: ['entity', 'entities'],
    title: 'Entities',
    icon: 'people',
    layout: 'split',
    rows: 'list',
    id: e => e.id,
    load: ({ q, nav }) => { _syncQuick(nav); return api.list(_query(nav, q)); },
    search: { placeholder: 'Search', label: 'Search entities', server: true },
    nav: _navList(),
    navValue: 'all',
    navLabel: 'Entity views and kinds',
    views: {
      map: { render: (el, kit) => _renderMapView(el, kit), leave: () => { _map?.destroy(); _map = null; } },
      timeline: { render: (el, kit) => _renderTimelineView(el, kit), leave: (el) => { el._entlCtl?.destroy(); } },
      questions: { render: (el, kit) => _renderQuestionsView(el, kit), leave: () => { S.qEntity = null; } },
    },
    actions: [
      { key: 'new', label: 'New entity', icon: 'plus', id: 'entities-new-btn', primary: true, run: () => _showQuick(true) },
      { key: 'export-json', label: 'Export all (JSON)', icon: 'download', run: () => _download(api.exportUrl('json')) },
      { key: 'export-vcf', label: 'Export people (vCard)', icon: 'download', run: () => _download(api.exportUrl('vcf')) },
      { key: 'import', label: 'Import JSON or vCard…', icon: 'plus', run: () => _pickImport() },
      { key: 'carddav', label: 'Phone contacts (CardDAV)…', icon: 'external-link', title: 'Read-only address book for phone contacts', run: () => _phoneContacts() },
    ],
    review: { title: 'Review: walk through these with the agent, one by one (it asks, you confirm, correct or add; Timelines too)',
      run: () => import('../projects/reviewStart.js').then(m => m.openListReview('entities', _reviewPreset())).catch(() => {}) },
    tidy: () => tidyControl('entities', { id: 'entities-tidy-btn', onDone: () => _kit?.reload({ keepScroll: true }) }),
    select: {
      actions: [{ key: 'review', label: 'Review picked', icon: 'circle-check', id: 'entities-bulk-review',
        title: 'Walk through the picked ones with the agent',
        run: async (ids) => {
          const m = await import('../projects/reviewStart.js');
          const out = await m.reviewPicked('entities', ids, document.getElementById('entities-bulk-review'));
          return out ? undefined : false;
        } }],
    },
    row: (e, ctx) => (ctx.kit.state.nav === 'new' ? _cardHtml(e) : _rowHtml(e)),
    onRowClick: (e, ev) => _rowAction(e, ev),
    onDraw: kit => _decorateRows(kit),
    menu: e => [
      { label: 'Open', action: () => _kit?.open(e.id) },
      ..._entityMenuItems(e, _rowEl(e.id)),
    ].filter(Boolean),
    empty: state => _emptyFor(state),
    errorText: "Couldn't load entities.",
    newness: seenAdapter('entities'),
    fetchItem: id => api.get(id),
    onDetail: item => _onDetail(item),
    detail: {
      head: item => _headFor(item),
      defaultTab: 'details',
      tabs: [
        { key: 'details', label: 'Details', load: item => _fullEntity(item.id), errorText: "Couldn't load the entity.",
          render: (el, item, e) => { _detailsHost = el; S.selected = e; _fillHead(e); _renderDetailBody(el, e); } },
        timelineTab({ subject: item => ({ type: 'entity', id: item.id }),
          onLink: (link, _entry, item) => {
            if (link?.type !== 'history') return false;
            _kit?.open(item.id, { tab: 'history' });
            return true;
          } }),
        { key: 'history', label: 'History', load: item => src.history(item.id), errorText: "Couldn't load the history.",
          render: (el, item, events) => { el.innerHTML = src.historyHtml(events); } },
      ],
    },
    history: true,
    windowKey: 'entities',
    escapeLayer: _win?.escapeLayer,
    ids: { search: 'entities-search', select: 'entities-select-btn', selectBar: 'entities-bulk-bar',
      selectAll: 'entities-select-all', selectCount: 'entities-selected-count', cancel: 'entities-bulk-cancel',
      list: 'entities-items', detail: 'entities-detail' },
    classes: { root: 'entities-lk' },
  });
  _kit.slot.innerHTML = `<form class="todos-quickadd" id="entities-quickadd" autocomplete="off" hidden>
      <span class="todos-quickadd-plus" aria-hidden="true">${icon('plus', 13)}</span>
      <input id="entities-quickadd-name" class="todos-quickadd-input" placeholder="Add a person" aria-label="New entity name">
      <select id="entities-quickadd-kind" class="todo-input entities-quickadd-kind" aria-label="Kind of the new entity"></select>
    </form>`;
  _quickEsc = _win?.escapeLayer(() => !!$('#entities-quickadd') && !$('#entities-quickadd').hidden, () => _showQuick(false));
  _syncQuick(_nav());
  _wire(_kit);
  _loadCounts();
  return true;
}

function _reviewPreset() {
  const v = _nav();
  return v && api.KINDS.some(k => k.id === v) ? { kind: 'type', value: v } : {};
}

// ── quick add ("New entity") ────────────────────────────────────

function _syncQuick(view) {
  const qKind = $('#entities-quickadd-kind');
  if (qKind) {
    const want = api.KINDS.some(k => k.id === view) ? view : (qKind.value || 'person');
    const html = api.KINDS.map(k => `<option value="${esc(k.id)}"${k.id === want ? ' selected' : ''}>${esc(k.one)}</option>`).join('');
    if (qKind._html !== html) { qKind.innerHTML = html; qKind._html = html; }
    else if (qKind.value !== want) qKind.value = want;
  }
  _quickPlaceholder();
}

function _showQuick(on) {
  const form = $('#entities-quickadd');
  if (!form) return;
  form.hidden = !on;
  _quickEsc?.();
  if (on) $('#entities-quickadd-name')?.focus({ preventScroll: true });
  else if (form.contains(document.activeElement)) document.getElementById('entities-new-btn')?.focus({ preventScroll: true });
}

function _quickPlaceholder() {
  const qInput = $('#entities-quickadd-name');
  if (!qInput) return;
  const kind = api.kindSpec($('#entities-quickadd-kind')?.value || 'person');
  const noun = (kind ? kind.one : 'Person').toLowerCase();
  qInput.placeholder = `Add ${/^[aeiou]/.test(noun) ? 'an' : 'a'} ${noun}`;
}

// ── rows ────────────────────────────────────────────────────────

function _fieldSummary(e) {
  const spec = api.kindSpec(e.kind);
  if (!spec) return '';
  const vals = spec.fields.filter(f => !f.core).map(f => (e.fields || {})[f.key])
    .map(v => (Array.isArray(v) ? v.join(', ') : v)).filter(Boolean);
  return vals.slice(0, 2).join(' · ');
}

function _rowHtml(e) {
  const meta = [`<span class="todo-meta-text">${esc(api.kindLabel(e.kind))}</span>`];
  if (e.org || e.title) meta.push(`<span class="todo-meta-text">${esc([e.title, e.org].filter(Boolean).join(', '))}</span>`);
  const extra = _fieldSummary(e);
  if (extra) meta.push(`<span class="todo-meta-text">${esc(extra)}</span>`);
  if ((e.aliases || []).length) meta.push(`<span class="todo-meta-text">aka ${esc(e.aliases.slice(0, 3).join(', '))}</span>`);
  const summary = String(e.summary || '').trim();
  return `<div class="entity-row" data-id="${esc(e.id)}" data-kind="${esc(e.kind)}">
    <span class="entity-row-icon" aria-hidden="true">${kindIco(e.kind, 14)}</span>
    <div class="todo-row-main">
      <div class="todo-title">${esc(e.name)}</div>
      <div class="todo-meta">${meta.join('')}</div>
      ${summary ? `<div class="entity-row-summary">${esc(summary.slice(0, 160))}</div>` : ''}
    </div>
  </div>`;
}

/** Entity origin in words. */
function _bareSource(source) {
  const s = String(source || '').trim().replace(/^clean:/, '');
  return s === 'agent:outside' ? 'agent' : s;
}

export function sourceLabel(origin) {
  const o = _bareSource(origin);
  if (o === 'agent') return 'from the assistant';
  if (o === 'extracted:chat') return 'found in a chat';
  if (o === 'extracted:memory') return 'found in your memories';
  if (o.startsWith('extracted')) return 'found by the assistant';
  if (o === 'contacts') return 'from contacts';
  if (o === 'user') return '';
  return o ? `from ${o}` : '';
}

function _dupHtml(e) {
  const dups = e.possible_duplicates || [];
  if (!dups.length) return '';
  return `<div class="entity-card-dups">${dups.slice(0, 3).map(d => `
      <div class="entity-card-dup">
        <span>Maybe the same as <strong>${esc(d.name)}</strong>${d.summary ? ` — ${esc(d.summary.slice(0, 80))}` : ''}</span>
        <button type="button" class="memory-toolbar-btn" data-act="merge-dup" data-keep="${esc(d.id)}" data-keep-name="${esc(d.name)}"
          title="Fold this one into ${esc(d.name)}">${icon('merge', 11)}<span>Merge</span></button>
      </div>`).join('')}</div>`;
}

function _cardHtml(e) {
  const facts = (e.facts || []).slice(0, 3).map(f => `<li>${esc(f.text || '')}</li>`).join('');
  const source = sourceLabel(e.origin);
  return `<div class="todo-note-card entity-card" data-id="${esc(e.id)}" data-kind="${esc(e.kind)}">
    <div class="todo-note-title">${kindIco(e.kind, 12)} ${esc(e.name)}</div>
    <div class="todo-meta"><span class="todo-meta-text">${esc(api.kindLabel(e.kind))}</span>${source ? `<span class="todo-meta-text">${esc(source)}</span>` : ''}</div>
    ${e.summary ? `<div class="todo-note-preview">${esc(String(e.summary).slice(0, 200))}</div>` : ''}
    ${facts ? `<ul class="entity-card-facts">${facts}</ul>` : ''}
    ${_dupHtml(e)}
    ${diffBlockHtml(e.seen_diff)}
    <div class="entity-card-actions">
      <button type="button" class="memory-toolbar-btn" data-act="edit">Edit</button>
      <button type="button" class="memory-toolbar-btn" data-act="merge-into" title="It is someone or something already here">${icon('merge', 11)}<span>Merge</span></button>
      <button type="button" class="memory-toolbar-btn danger" data-act="trash" title="Move to Trash" aria-label="Move to Trash">${icon('trash', 11)}</button>
    </div>
  </div>`;
}

const _rowEl = id => _kit?.list.querySelector(`[data-lk-row][data-id="${CSS.escape(String(id))}"]`) || null;

/** Card buttons (New view); true = handled, the row does not open. */
function _rowAction(entity, ev) {
  if (ev.target.closest('.seen-diff')) return true;
  const btn = ev.target.closest('[data-act]');
  const act = btn?.dataset.act;
  if (!act) return false;
  const id = entity.id;
  if (act === 'edit') _kit?.open(id);
  else if (act === 'trash') _moveToTrash(id, entity.name);
  else if (act === 'merge-into') _mergeInto(btn, entity);
  else if (act === 'merge-dup') _mergeDup(entity, btn.dataset.keep, btn.dataset.keepName || '');
  else return false;
  return true;
}

// Untrusted entities get Review / Mark trusted (rows redrawn by the kit lose the line).
let _decorateTimer = null;
function _decorateRows(kit) {
  clearTimeout(_decorateTimer);
  _decorateTimer = setTimeout(() => {
    import('../trust/review.js').then(m => m.decorateUntrusted(kit.list, 'entity', '.entity-row, .entity-card', { host: '.todo-meta' })).catch(() => {});
  }, 50);
}

// ── Map and Questions views ─────────────────────────────────────

function _renderMapView(el, kit) {
  let box = el.querySelector('#entities-map');
  const want = _mapFocus; _mapFocus = null;
  if (box && _map) {
    if (want) _map.focus(want.id, want.depth); else _map.refresh();
    return;
  }
  el.innerHTML = '<div class="entities-map" id="entities-map"></div>';
  box = el.firstElementChild;
  _map?.destroy();
  _map = mountEntityMap(box, {
    focus: want?.id, depth: want?.depth,
    onOpenEntity: id => kit.open(id),
    onOpenPage: n => _openVaultPath(n.path, n.id),
  });
  if (S.selectedId) _map.select?.(S.selectedId);
}

function _renderTimelineView(el, kit) {
  if (el._entlCtl && el.querySelector('.entities-tl')) { el._entlCtl.refresh(); return; }
  mountTimelineAll(el, { onOpen: id => kit.open(id, { tab: 'timeline' }), query: () => kit.state.q });
}

// Questions the extractor asked instead of guessing; answered here, never in a chat.
async function _renderQuestionsView(el, kit) {
  const seq = ++_qSeq;
  if (!el.querySelector('.entities-questions')) renderLoading(el);
  let rows, sugs, unc;
  try {
    [rows, sugs, unc] = await Promise.all([listQuestions(),
      src.mergeSuggestions().catch(() => []), src.unconfirmedList().catch(() => [])]);
  } catch (e) {
    if (seq === _qSeq && kit.state.nav === 'questions') {
      renderError(el, { text: "Couldn't load the questions.", error: e, onRetry: () => _renderQuestionsView(el, kit) });
    }
    return;
  }
  if (seq !== _qSeq || kit.state.nav !== 'questions' || !el.isConnected) return;
  S.questions = rows; S.suggestions = sugs; S.unconfirmed = unc;
  _drawQuestions(el, kit.state.q);
}

function _drawQuestions(el, query) {
  const q = String(query || '').toLowerCase();
  const only = S.qEntity;
  const rows = S.questions.filter(x => (!only || x.target === only) && (!q || `${x.name} ${x.question}`.toLowerCase().includes(q)));
  const sugs = S.suggestions.filter(x => (!only || x.a?.id === only || x.b?.id === only) && (!q || `${x.a.name} ${x.b.name}`.toLowerCase().includes(q)));
  const unc = S.unconfirmed.filter(x => (!only || x.id === only) && (!q || x.name.toLowerCase().includes(q)));
  const box = document.createElement('div');
  box.className = 'entities-questions';
  box.setAttribute('role', 'list');
  const chip = only ? _qEntityChip(only, rows, unc) : null;
  if (!rows.length && !sugs.length && !unc.length) {
    el.replaceChildren(...(chip ? [chip] : []), box);
    import('../ui/widgets/panelStates.js').then(m => m.renderEmpty(box, { icon: q ? 'search' : 'people',
      text: q ? 'Nothing matches.' : 'No questions. When the assistant is not sure who someone is, it asks here.' }));
    return;
  }
  const tmp = document.createElement('div');
  tmp.innerHTML = sugs.map(src.suggestionHtml).join('');
  const tail = document.createElement('div');
  tail.innerHTML = src.unconfirmedHtml(unc);
  box.replaceChildren(...tmp.children, ...rows.map(x => listedQuestion(x, 'entity_questions')), ...tail.children);
  el.replaceChildren(...(chip ? [chip] : []), box);
}

/** "Only <name> x" above the Questions list; x shows every question again. */
function _qEntityChip(id, rows, unc) {
  const name = rows[0]?.name || unc[0]?.name || _items().find(i => i.id === id)?.name || 'this entity';
  const wrap = document.createElement('div');
  wrap.className = 'todo-chips entities-q-filter';
  wrap.innerHTML = `<span class="todo-chip">Only ${esc(name)}<button type="button" data-act="q-entity-clear"
    aria-label="Show every question" title="Show every question">${icon('x', 10)}</button></span>`;
  wrap.querySelector('button').addEventListener('click', () => {
    S.qEntity = null;
    const view = _kit?.viewEl;
    if (view && _nav() === 'questions') _drawQuestions(view, _kit.state.q);
  });
  return wrap;
}

// ── detail ──────────────────────────────────────────────────────

/** Head: kind icon, name, its source chip, Map, More (one element, refilled in place). */
function _headFor(item) {
  if (!_head) {
    _head = document.createElement('div');
    _head.className = 'entity-detail-head';
    _head.innerHTML = `<span class="entity-row-icon" aria-hidden="true"></span>
      <input class="todo-detail-title" data-field="name" aria-label="Name">
      <span class="entity-head-src"></span>
      <button type="button" class="todo-icon-btn" data-act="map" title="Map around this entity" aria-label="Map around this entity">${icon('graph', 13)}</button>
      <button type="button" class="todo-icon-btn" data-act="menu" title="More actions" aria-label="More actions">${icon('more', 13)}</button>`;
  }
  _fillHead(S.selected && S.selected.id === item.id ? S.selected : item);
  return _head;
}

function _fillHead(e) {
  if (!_head || !e) return;
  const same = _head.dataset.id === e.id;
  _head.dataset.id = e.id;
  _head.querySelector('.entity-row-icon').innerHTML = kindIco(e.kind, 15);
  const name = _head.querySelector('.todo-detail-title');
  if (!same || document.activeElement !== name) name.value = e.name || '';
  name.classList.toggle('entity-unconfirmed', !!_uncCls('name', e));
  _head.querySelector('.entity-head-src').innerHTML = e.provenance ? _scalarSrc('name', e) : '';
}

function _onDetail(item) {
  if (!item) {
    S.selectedId = null; S.selected = null; _detailsHost = null;
    _full = { id: null, p: null };
    _map?.select(null);
    return;
  }
  const id = item.id;
  const opening = S.selectedId !== id;
  S.selectedId = id;
  if (S.selected?.id !== id) S.selected = null;
  _map?.select(id);
  _fullEntity(id).then((e) => { if (S.selectedId === id) { S.selected = e; _fillHead(e); } }).catch(() => {});
  const pane = _kit?.detailEl;
  if (opening && pane && !pane.contains(document.activeElement)) {
    if (window.matchMedia?.('(pointer: coarse)').matches) { pane.setAttribute('tabindex', '-1'); pane.focus({ preventScroll: true }); }
    else pane.querySelector('.todo-detail-title')?.focus({ preventScroll: true });
  }
}

/** Refetch the open entity; head and Details redraw in place, History and Timeline reload. */
async function _refresh(id) {
  if (!id || S.selectedId !== id) return;
  let e;
  try { e = await _fullEntity(id, { fresh: true }); } catch (err) { _err(err); return; }
  if (S.selectedId !== id) return;
  S.selected = e;
  _fillHead(e);
  if (_detailsHost?.isConnected) _renderDetailBody(_detailsHost, e);
  _kit?.refreshTab('history');
  _kit?.refreshTab('timeline');
}

function _chipText(field, v) {
  const p = src.provOf(S.selected, field, v);
  if (!p) return `<span>${esc(v)}</span>`;
  return `<button type="button" class="entity-chip-src${p.confirmed ? '' : ' entity-unconfirmed-text'}" data-act="src"
    data-key="field:${esc(field.replace(/^x:/, ''))}" data-value="${esc(v)}" title="${esc(src.provTitle(p))}">${esc(v)}</button>`;
}

function _chipsHtml(field, values, placeholder) {
  return `<div class="todo-chips" data-list="${field}">
      ${(values || []).map((v, i) => `<span class="todo-chip${(src.provOf(S.selected, field, v) || { confirmed: true }).confirmed ? '' : ' entity-unconfirmed'}">${_chipText(field, v)}<button type="button" data-act="chip-remove" data-field="${field}" data-index="${i}" aria-label="Remove ${esc(v)}">${icon('x', 10)}</button></span>`).join('')}
      <input class="todo-input todo-chip-add" data-act="chip-add" data-field="${field}" placeholder="${esc(placeholder)}" aria-label="${esc(placeholder)}">
    </div>`;
}

function _field(label, inner, hint = '', source = '') {
  return `<div class="todo-field"><span class="todo-label">${esc(label)}${source}</span>${inner}${hint ? `<span class="todo-hint">${esc(hint)}</span>` : ''}</div>`;
}

function _scalarSrc(field, e = S.selected) {
  const p = src.provOf(e, field);
  return p ? src.srcChipHtml(p, `field:${field.replace(/^x:/, '')}`) : '';
}
const _uncCls = (field, e = S.selected) => { const p = src.provOf(e, field); return p && !p.confirmed ? ' entity-unconfirmed' : ''; };

function _text(field, value, label, { multiline = false, placeholder = '' } = {}) {
  return multiline
    ? `<textarea class="todo-input todo-content${_uncCls(field)}" rows="3" data-field="${field}" aria-label="${esc(label)}" placeholder="${esc(placeholder)}">${esc(value || '')}</textarea>`
    : `<input class="todo-input" data-field="${field}" value="${esc(value || '')}" aria-label="${esc(label)}" placeholder="${esc(placeholder)}">`;
}
function _relationsHtml(e) {
  const rows = (e.relations || []).map(r => {
    const p = src.relProv(e, r.id);
    return `<li class="entity-rel${r.current === false ? ' entity-rel-ended' : ''}${p && !p.confirmed ? ' entity-unconfirmed' : ''}" data-rel="${esc(r.id)}">
      <span class="entity-rel-type">${esc(_relLabel(r.type, r.direction))}</span>
      <button type="button" class="todo-subtask-title" data-act="open-entity" data-id="${esc(r.other_id)}" title="${esc(r.other_name)}">${esc(r.other_name)}</button>
      ${src.relWhenHtml(r)}
      ${src.srcChipHtml(p, `rel:${r.id}`)}
      <button type="button" class="todo-icon-btn" data-act="rel-dates" data-id="${esc(r.id)}" title="Since / until" aria-label="Dates of this relation with ${esc(r.other_name)}">${icon('calendar-range', 11)}</button>
      <button type="button" class="todo-icon-btn" data-act="unrelate" data-id="${esc(r.id)}" title="Remove relation" aria-label="Remove relation with ${esc(r.other_name)}">${icon('x', 11)}</button>
    </li>`;
  }).join('');
  return `<ul class="entity-list">${rows || '<li class="todo-hint">No relations yet.</li>'}</ul>
    <div class="todo-field-row entity-relate">
      <select class="todo-input entity-rel-type-input" aria-label="Relation type">${relationTypes().map(t => `<option value="${esc(t)}">${esc(_relLabel(t, 'out'))}</option>`).join('')}</select>
      <input class="todo-input entity-rel-target" placeholder="Related entity" aria-label="Related entity">
      <input class="todo-input entity-rel-date" data-date="since" placeholder="Since (2019)" aria-label="Since (YYYY, YYYY-MM or YYYY-MM-DD)" inputmode="numeric">
      <input class="todo-input entity-rel-date" data-date="until" placeholder="Until" aria-label="Until (YYYY, YYYY-MM or YYYY-MM-DD)" inputmode="numeric">
    </div>`;
}

function _linksHtml(e) {
  const rows = (e.links || []).map(l => {
    const openable = OPENABLE_LINKS.has(l.target_type);
    return `<li class="entity-link">
      <span class="entity-rel-type">${esc(LINK_LABELS[l.target_type] || l.target_type)}</span>
      ${openable
        ? `<button type="button" class="todo-subtask-title" data-act="open-link" data-type="${esc(l.target_type)}" data-target="${esc(l.target_id)}">${esc(l.title || l.target_id)}</button>`
        : `<span class="entity-link-title">${esc(l.title || l.target_id)}</span>`}
      <button type="button" class="todo-icon-btn" data-act="unlink" data-id="${esc(l.id)}" title="Remove link" aria-label="Remove link">${icon('x', 11)}</button>
    </li>`;
  }).join('');
  return `<ul class="entity-list">${rows || '<li class="todo-hint">Not linked to anything yet. Link it from a task, note or project.</li>'}</ul>`;
}

const FACT_SOURCE_LABELS = {
  agent: ['assistant', 'Added by the assistant'],
  extracted: ['assistant', 'Found by the assistant'],
  contacts: ['contacts', 'From your contacts'],
  import: ['import', 'Imported from a file'],
  system: ['system', 'Added by the system'],
  memory: ['memory', 'From your memories'],
};

function _factSource(source) {
  const src = _bareSource(source);
  if (!src || src === 'user') return null;
  const m = src.match(/^([a-z_]+):(.+)$/);
  if (m) {
    const [, type, id] = m;
    const what = (LINK_LABELS[type] || type).toLowerCase();
    const short = id.length > 8 ? id.slice(0, 8) : id;
    return { label: what, title: `From ${what} #${short}`,
      type: OPENABLE_LINKS.has(type) ? type : '', id };
  }
  const known = FACT_SOURCE_LABELS[src];
  return known ? { label: known[0], title: known[1], type: '', id: '' }
    : { label: src.slice(0, 12), title: `Source: ${src}`, type: '', id: '' };
}

function _factSourceHtml(source) {
  const s = _factSource(source);
  if (!s) return '';
  if (s.type) {
    return `<button type="button" class="entity-fact-source" data-act="open-link" data-type="${esc(s.type)}" data-target="${esc(s.id)}" title="${esc(s.title)} (open)" aria-label="${esc(s.title)}, open">${icon('open', 10)}<span>${esc(s.label)}</span></button>`;
  }
  return `<span class="entity-fact-source" title="${esc(s.title)}" aria-label="${esc(s.title)}">${esc(s.label)}</span>`;
}

function _fieldValue(e, field) {
  return field.startsWith('x:') ? ((e.fields || {})[field.slice(2)] ?? '') : e[field];
}

function _fieldInput(f, field, value) {
  const label = f.label;
  const unc = _uncCls(field);
  if (f.multi) {
    const one = f.type === 'email' ? 'an email' : f.type === 'phone' ? 'a phone' : 'one';
    return _chipsHtml(field, Array.isArray(value) ? value : (value ? [value] : []), `Add ${one}`);
  }
  if (f.type === 'date') {
    const v = String(value || '');
    if (!v || /^\d{4}-\d{2}-\d{2}$/.test(v)) {
      return `<input class="todo-input${unc}" type="date" data-field="${esc(field)}" value="${esc(v)}" aria-label="${esc(label)}">`;
    }
  }
  const type = f.type === 'url' ? 'url' : f.type === 'email' ? 'email' : f.type === 'phone' ? 'tel' : 'text';
  return `<input class="todo-input${unc}" type="${type}" data-field="${esc(field)}" value="${esc(value || '')}" aria-label="${esc(label)}" placeholder="${esc(label)}">`;
}

function _kindFieldsHtml(e) {
  const spec = api.kindSpec(e.kind);
  if (!spec) return '';
  return spec.fields.map(f => {
    const field = f.core ? f.key : `x:${f.key}`;
    return _field(f.label, _fieldInput(f, field, _fieldValue(e, field)), '', f.multi ? '' : _scalarSrc(field));
  }).join('');
}

function _patchFor(field, value) {
  return field.startsWith('x:') ? { fields: { [field.slice(2)]: value } } : { [field]: value };
}


/** Details tab: banners, trust chip, merge suggestions, Tell / Ask, fields. */
function _renderDetailBody(host, e) {
  const archived = e.status === 'archived';
  const legacy = api.LEGACY_KINDS.find(k => k.id === e.kind);
  const kinds = [...(legacy ? [legacy] : []), ...api.KINDS]
    .map(k => `<option value="${esc(k.id)}"${k.id === e.kind ? ' selected' : ''}>${esc(k.one)}</option>`).join('');
  const facts = (e.facts || []).map((f, i) => `<li class="entity-fact">
      <span class="entity-fact-text">${esc(f.text || '')}</span>
      ${/^\d{4}-\d{2}-\d{2}/.test(f.at || '') ? `<span class="todo-hint">as of ${esc(fmtDate(f.at.slice(0, 10)))}</span>` : ''}
      ${_factSourceHtml(f.source)}
      ${f.date ? `<span class="todo-hint entity-fact-date">${esc(f.date_kind || 'date')} ${esc(fmtDate(f.date))}${f.repeat === 'yearly' ? ', yearly' : ''}</span>` : ''}
      <button type="button" class="todo-icon-btn" data-act="fact-date" data-index="${i}" title="Date (automations can run before or after it)" aria-label="Set the fact's date">${icon('calendar', 11)}</button>
      <button type="button" class="todo-icon-btn" data-act="fact-edit" data-index="${i}" title="Edit fact" aria-label="Edit fact">${icon('pencil', 11)}</button>
      <button type="button" class="todo-icon-btn" data-act="fact-remove" data-index="${i}" title="Remove fact" aria-label="Remove fact">${icon('x', 11)}</button>
    </li>`).join('');
  host.innerHTML = `
    ${archived ? `<div class="todos-banner">${icon('archive', 12)}<span>Archived: the assistant no longer uses it.</span>
      <button type="button" class="memory-toolbar-btn" data-act="restore">Restore</button></div>` : ''}
    ${legacy ? `<div class="todos-banner entity-legacy-banner">${icon('info', 12)}<span>Old kind. Pick a current kind, merge it, or move it to the wiki.</span>
      <button type="button" class="memory-toolbar-btn" data-act="to-wiki">Move to wiki</button></div>` : ''}
    <div class="entity-trust-chip"></div>
    ${(e.merge_suggestions || []).map(src.suggestionHtml).join('')}
    <div class="todo-detail-body entity-detail-body">
      <div class="item-talk-host"></div>
      ${_field('Kind', `<select class="todo-input${_uncCls('kind')}" data-field="kind" aria-label="Kind">${kinds}</select>`, '', _scalarSrc('kind'))}
      ${_field('Also known as', _chipsHtml('aliases', e.aliases, 'Add a name'))}
      ${_field('Summary', _text('summary', e.summary, 'Summary', { multiline: true, placeholder: 'Who or what this is, in a sentence' }), '', _scalarSrc('summary'))}
      ${_field('Context words', _chipsHtml('context_words', e.context_words, 'Add a word'),
        'Words that tell this one apart, e.g. car, garage')}
      ${_kindFieldsHtml(e)}
      ${_field('Facts', `<ul class="entity-list">${facts || '<li class="todo-hint">No facts yet.</li>'}</ul>
        <input class="todo-input" data-act="fact-add" placeholder="Add a fact and press Enter" aria-label="Add a fact">`)}
      ${archived ? '' : _field('Meters', '<div class="entity-meters-host"></div>', 'Numbers that change over time, e.g. mileage or filter hours, with a service rule')}
      ${_field('Notes', _text('notes', e.notes, 'Notes', { multiline: true }))}
      ${_field('Relations', _relationsHtml(e))}
      ${(e.shared || []).length ? _field('Shared details', src.sharedHtml(e), 'Worked out from matching phone, email, address or domain; not saved as relations') : ''}
      ${_field('Linked items', _linksHtml(e))}
    </div>`;
  upgradeDateFields(host);
  const metersHost = host.querySelector('.entity-meters-host');
  if (metersHost) import('./meters.js').then(m => m.mountMeters(metersHost, e.id)).catch(() => {});
  // Untrusted card gets Review / Mark trusted.
  import('../trust/review.js').then(m => m.decorateItemChip(host.querySelector('.entity-trust-chip'), ['entity'], e.id)).catch(() => {});
  import('../ui/widgets/itemTalk.js').then(m => m.mountItemTalk(host.querySelector('.item-talk-host'), {
    type: 'entity', id: e.id, noun: 'entity',
    onChanged: () => { _refresh(e.id); _changed(); },
  })).catch(() => {});
  const target = host.querySelector('.entity-rel-target');
  if (target) {
    attachEntityPicker(target, {
      exclude: () => new Set([e.id]),
      onPick: async (other) => {
        const type = host.querySelector('.entity-rel-type-input')?.value || 'related_to';
        const dates = {};
        for (const inp of host.querySelectorAll('.entity-rel-date')) {
          const v = inp.value.trim();
          if (!src.validDate(v)) { uiModule.showToast('Dates are YYYY, YYYY-MM or YYYY-MM-DD', { kind: 'error' }); return; }
          if (v) dates[inp.dataset.date] = v;
        }
        try { await api.relate(e.id, other.id, type, dates); } catch (err) { _err(err); return; }
        await _refresh(e.id);
      },
    });
  }
}

async function _sourceAction(btn) {
  const e = S.selected;
  if (!e) return;
  const key = btn.dataset.key || '';
  const value = btn.dataset.value ?? null;
  const p = key.startsWith('rel:') ? src.relProv(e, key.slice(4))
    : src.provOf(e, key.replace(/^field:/, ''), value);
  if (!p) return;
  const id = e.id;
  src.sourceMenu(btn, p, {
    onOpen: (ref) => src.openSource(ref).catch(_err),
    onConfirm: async () => {
      try { await src.confirmValue(id, key, value); } catch (err) { if (!_staleValue(err, id)) _err(err); return; }
      uiModule.showToast('Confirmed');
      await _refresh(id);
      _changed();
    },
    onReject: async () => {
      try { await src.rejectValue(id, key, value); } catch (err) { if (!_staleValue(err, id)) _err(err); return; }
      uiModule.showToast('Removed');
      await _refresh(id);
      _changed();
    },
  });
}

/** Confirm / reject on a value or relation that vanished meanwhile (404 / 409): "Already changed" + redraw. */
function _staleValue(err, id) {
  if (err?.status !== 404 && err?.status !== 409) return false;
  uiModule.showToast('Already changed');
  _refresh(id);
  _changed();
  return true;
}

async function _relationDates(relId) {
  const e = S.selected;
  const r = (e?.relations || []).find(x => x.id === relId);
  if (!r) return;
  const dlg = uiModule.styledDialog({
    title: `${_relLabel(r.type, r.direction)} ${r.other_name}`,
    body: `<p class="todo-hint">Year, month or day: 2019, 2019-03 or 2019-03-14. Leave Until empty while it still holds.</p>
      <div class="todo-field-row entity-pair">
        ${_field('Since', `<input class="todo-input" data-date="since" value="${esc(r.since || '')}" placeholder="2019" aria-label="Since">`)}
        ${_field('Until', `<input class="todo-input" data-date="until" value="${esc(r.until || '')}" placeholder="still holds" aria-label="Until">`)}
      </div><div class="entity-dates-error todo-hint" role="alert" hidden></div>`,
    buttons: [{ label: 'Cancel', value: null }, {
      label: 'Save', kind: 'primary', onClick: async (d) => {
        const body = {};
        for (const inp of d.body.querySelectorAll('[data-date]')) body[inp.dataset.date] = inp.value.trim();
        const bad = d.body.querySelector('.entity-dates-error');
        if (!src.validDate(body.since) || !src.validDate(body.until)) {
          bad.textContent = 'Dates are YYYY, YYYY-MM or YYYY-MM-DD.';
          bad.hidden = false;
          return;
        }
        try { await src.relationDates(relId, body); } catch (err) { bad.textContent = err.message || 'Could not save'; bad.hidden = false; return; }
        d.close('saved');
      },
    }],
    focus: '[data-date="since"]',
  });
  if (await dlg.done === 'saved') { await _refresh(e.id); _changed(); }
}

function _nameWarning(res) {
  if (!res || typeof res !== 'object' || !res.warning) return res;
  const { warning, ...rest } = res;
  uiModule.showToast(`Name already used: ${warning}`, { duration: 9000 });
  return rest;
}

async function _save(patch, { redraw = false, chips = null } = {}) {
  const id = S.selectedId;
  if (!id) return;
  let saved;
  try { saved = await api.update(id, patch); } catch (e) { _err(e); await _refresh(id); return; }
  saved = _nameWarning(saved);
  if (S.selectedId === id && S.selected) {
    S.selected = { ...S.selected, ...saved };
    if (redraw) { _fillHead(S.selected); if (_detailsHost?.isConnected) _renderDetailBody(_detailsHost, S.selected); }
    else if (chips) _redrawChips(chips);
  }
  _reloadSoon();
  _changed();
}

// Chip list only; full redraw would drop in-progress typing.
function _redrawChips(field) {
  const box = $(`#entities-detail .todo-chips[data-list="${field}"]`);
  if (!box || !S.selected) return;
  const input = box.querySelector('[data-act="chip-add"]');
  const placeholder = input ? input.getAttribute('placeholder') : '';
  const typed = input ? input.value : '';
  const hadFocus = input && document.activeElement === input;
  const tmp = document.createElement('div');
  tmp.innerHTML = _chipsHtml(field, _fieldValue(S.selected, field), placeholder);
  const fresh = tmp.firstElementChild;
  box.replaceWith(fresh);
  const next = fresh.querySelector('[data-act="chip-add"]');
  if (next) {
    next.value = typed;
    if (hadFocus) next.focus();
  }
}

/** Open entity leaves the list (trash / forget / merge / archive): detail closes without a Back step. */
function _dropOpen(id) {
  if (_kit && _kit.state.openId === id) _kit.remove(id);
}


function _download(url) {
  const a = document.createElement('a');
  a.href = url;
  a.download = '';
  document.body.appendChild(a);
  a.click();
  a.remove();
}

const PHONE_DELETE_UNDO_MS = 6000;
async function _phoneContacts() {
  const url = api.carddavUrl();
  const body = document.createElement('div');
  body.className = 'entity-phone';
  const dlg = uiModule.styledDialog({
    id: 'entity-phone-dialog', title: 'Phone contacts (CardDAV)', body, closeButton: true,
    buttons: [{ label: 'New phone password', kind: 'primary', onClick: () => _newPhonePassword(render) }],
  });
  let fresh = null;
  let revokedOpen = false;
  const pendingDelete = new Map();
  async function render(made) {
    if (made !== undefined) fresh = made;
    let tokens = [];
    let failed = '';
    try { tokens = await api.phonePasswords(); } catch (e) { failed = e.message || String(e); }
    if (!dlg.isOpen()) return;
    const row = t => `<li class="entity-rel">
        <span class="entity-link-title" title="${esc(t.token_prefix)}…">${esc(t.name)} · ${esc(t.token_prefix)}…</span>
        <span class="entity-rel-type">${t.is_active ? (t.last_used_at ? `used ${esc(fmtDate(t.last_used_at) || t.last_used_at.slice(0, 10))}` : 'never used') : 'revoked'}</span>
        <button type="button" class="memory-toolbar-btn" data-tok="${esc(t.id)}" data-state="${t.is_active ? 'revoke' : 'restore'}">${t.is_active ? 'Revoke' : 'Restore'}</button>
        ${t.is_active ? '' : `<button type="button" class="memory-toolbar-btn" data-tok="${esc(t.id)}" data-state="delete">Delete</button>`}
      </li>`;
    const revoked = tokens.filter(t => !t.is_active && !pendingDelete.has(t.id));
    const rows = tokens.filter(t => t.is_active).map(row).join('')
      + (revoked.length ? `<li class="entity-phone-revoked"><details${revokedOpen ? ' open' : ''}><summary>Revoked (${revoked.length})</summary>
        <ul class="entity-list">${revoked.map(row).join('')}</ul></details></li>` : '');
    body.innerHTML = `<p>Read-only address book of your people. On the phone add a CardDAV account: this address, any user name, a phone password as password.</p>
      <p class="entity-link"><code class="entity-phone-code">${esc(url)}</code>
        <button type="button" class="memory-toolbar-btn" data-copy="url">Copy</button></p>
      ${fresh ? `<p>New password, shown once:</p><p class="entity-link"><code class="entity-phone-code">${esc(fresh.token)}</code>
        <button type="button" class="memory-toolbar-btn" data-copy="token">Copy</button></p>` : ''}
      ${failed ? `<p class="todo-hint">${esc(failed)}</p>`
        : `<ul class="entity-list">${rows || '<li class="todo-hint">No phone passwords yet.</li>'}</ul>`}`;
  }
  body.addEventListener('click', async (ev) => {
    const copy = ev.target.closest('[data-copy]');
    if (copy) {
      const text = copy.dataset.copy === 'token' ? fresh?.token : url;
      Promise.resolve(uiModule.copyToClipboard(text || '')).catch(() => {}).then(() => uiModule.showToast('Copied', 1500));
      return;
    }
    const btn = ev.target.closest('[data-tok]');
    if (!btn) return;
    const { tok, state } = btn.dataset;
    revokedOpen = state === 'revoke' || !!body.querySelector('.entity-phone-revoked details[open]');
    if (state === 'delete') {
      pendingDelete.set(tok, setTimeout(() => {
        pendingDelete.delete(tok);
        api.phonePasswordState(tok, 'delete').catch(_err).finally(() => render());
      }, PHONE_DELETE_UNDO_MS));
      uiModule.undoToastFor('Phone password deleted', () => {
          if (!pendingDelete.has(tok)) return;
          clearTimeout(pendingDelete.get(tok)); pendingDelete.delete(tok); render();
        }, { duration: PHONE_DELETE_UNDO_MS, actionTtl: PHONE_DELETE_UNDO_MS });
      render();
      return;
    }
    try { await api.phonePasswordState(tok, state); } catch (e) { _err(e); return; }
    if (state === 'revoke') {
      uiModule.undoToastFor('Phone password revoked', () => api.phonePasswordState(tok, 'restore').then(() => render()).catch(_err));
    }
    render();
  });
  render();
}

async function _newPhonePassword(render) {
  const name = await uiModule.styledPrompt('Name it after the phone (shown in the list).',
    { title: 'New phone password', defaultValue: 'Phone', confirmText: 'Make' });
  if (name == null) return;
  let made;
  try { made = await api.newPhonePassword(name); } catch (e) { _err(e); return; }
  render(made);
}

function _pickImport() {
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = '.json,.vcf,application/json,text/vcard';
  input.addEventListener('change', async () => {
    const file = input.files && input.files[0];
    if (!file) return;
    let res;
    try { res = await api.importFile(file); } catch (e) { _err(e); return; }
    uiModule.showToast(`Imported: ${res.created} new, ${res.merged} merged${res.skipped ? `, ${res.skipped} skipped` : ''}`, { duration: 5000 });
    _reloadSoon(0);
    _changed();
  }, { once: true });
  input.click();
}

async function _forget(e) {
  let p;
  try { p = await api.forgetPreview(e.id); } catch (err) { _err(err); return; }
  const parts = [`${p.facts} ${p.facts === 1 ? 'fact' : 'facts'}`, `${p.relations} ${p.relations === 1 ? 'relation' : 'relations'}`,
    `${p.links} ${p.links === 1 ? 'link' : 'links'}`];
  const ok = await uiModule.styledConfirm(
    `Forget "${p.name}"? The entity and its ${parts.join(', ')} are deleted for good, and the assistant stops recognising it.`,
    { title: 'Forget entity', confirmText: 'Forget', danger: true });
  if (!ok) return;
  let alsoMemories = false;
  if ((p.memories || []).length) {
    const list = p.memories.slice(0, 5).map(m => `• ${m.text}`).join('\n');
    alsoMemories = await uiModule.styledConfirm(
      `Also delete the ${p.memories.length} ${p.memories.length === 1 ? 'memory' : 'memories'} about "${p.name}"?\n\n${list}${p.memories.length > 5 ? '\n…' : ''}`,
      { title: 'Delete memories too?', confirmText: 'Delete memories too', cancelText: 'Keep memories', danger: true });
  }
  let res;
  try { res = await api.forget(e.id, alsoMemories); } catch (err) { _err(err); return; }
  uiModule.showToast(`Forgot ${res.forgotten}${res.memories_deleted ? ` and ${res.memories_deleted} ${res.memories_deleted === 1 ? 'memory' : 'memories'}` : ''}`);
  _dropOpen(e.id);
  _reloadSoon(0);
  _changed();
}

// ── actions ─────────────────────────────────────────────────────

async function _mergeDup(drop, keepId, keepName) {
  const ok = await uiModule.styledConfirm(
    `Merge "${drop.name}" into "${keepName}"? "${drop.name}" becomes an alias of "${keepName}"; facts, relations and links move over.`,
    { title: 'Merge entities', confirmText: 'Merge' });
  if (!ok) return;
  let merged;
  try { merged = await api.merge(keepId, drop.id); } catch (e) { _err(e); return; }
  uiModule.showToast('Merged');
  _dropOpen(drop.id);
  _reloadSoon(0);
  _changed();
  return merged;
}

async function _moveToTrash(id, name) {
  let out;
  try { out = await api.remove(id); } catch (e) { _err(e); return; }
  _dropOpen(id);
  _reloadSoon(0);
  _changed();
  undoToast(`Moved "${name}" to Trash`, out?.undo?.source || 'pages', out?.undo?.id || id,
    { onRestored: () => { _reloadSoon(0); _changed(); } });
}

async function _toWiki(e) {
  const ok = await uiModule.styledConfirm(
    `Move "${e.name}" to the wiki? It stops being an entity: its page moves to Knowledge/ with its details and relations written on it.`,
    { title: 'Move to wiki', confirmText: 'Move to wiki' });
  if (!ok) return;
  let res;
  try { res = await api.toWiki(e.id); } catch (err) { _err(err); return; }
  _dropOpen(e.id);
  _reloadSoon(0);
  _changed();
  uiModule.showToast(`Moved to ${res.path}`, { duration: 6000, action: 'Open', onAction: () => _openVaultPath(res.path, res.id) });
}

async function _archive(id) {
  try { await api.archive(id); } catch (e) { _err(e); return; }
  uiModule.showToast('Archived');
  _dropOpen(id);
  _reloadSoon(0);
  _changed();
}

async function _restore(id) {
  try { await api.restore(id); } catch (e) { _err(e); return; }
  uiModule.showToast('Restored');
  await _refresh(id);
  _reloadSoon(0);
  _changed();
}

/** Pick merge target; `drop`'s name becomes alias. */
function _mergeInto(anchor, drop) {
  document.querySelectorAll('.entities-menu').forEach(m => dismissOrRemove(m));
  const menu = document.createElement('div');
  menu.className = 'todo-menu entities-menu entities-merge-menu';
  menu.style.zIndex = portalZ();
  menu.innerHTML = `<div class="entities-merge-head">Merge <b>${esc(drop.name)}</b> into…</div>
    <input class="todo-input entities-merge-input" placeholder="Search entities" aria-label="Entity to merge into">`;
  document.body.appendChild(menu);
  placeNear(anchor, menu, { align: 'end' });
  const close = bindMenuDismiss(menu, () => menu.remove(),
    (e) => !menu.contains(e.target) && e.target !== anchor && !e.target.closest('.entity-picker-menu'));
  const input = menu.querySelector('input');
  attachEntityPicker(input, {
    allowCreate: false,
    exclude: () => new Set([drop.id]),
    onPick: async (keep) => {
      close();
      const ok = await uiModule.styledConfirm(
        `Merge "${drop.name}" into "${keep.name}"? "${drop.name}" becomes an alias of "${keep.name}"; facts, relations and links move over.`,
        { title: 'Merge entities', confirmText: 'Merge' });
      if (!ok) return;
      let merged;
      try { merged = await api.merge(keep.id, drop.id); } catch (e) { _err(e); return; }
      uiModule.showToast('Merged');
      _reloadSoon(0);
      _changed();
      await _kit?.reload();
      await _kit?.open(merged.id);
    },
  });
  setTimeout(() => input.focus(), 0);
}

function _entityMenuItems(e, anchor) {
  return [
    e.page_path ? { key: 'page', label: 'Open as page', action: () => _openPage(e) } : null,
    { key: 'merge', label: 'Merge into…', action: () => _mergeInto(anchor, e) },
    { key: 'to-wiki', label: 'Move to wiki…', action: () => _toWiki(e) },
    e.kind === 'person' ? { key: 'vcard', label: 'Export vCard', action: () => _download(api.exportUrl('vcf', e.id)) } : null,
    e.status === 'archived'
      ? { key: 'restore', label: 'Restore', action: () => _restore(e.id) }
      : { key: 'archive', label: 'Archive', action: () => _archive(e.id) },
    { key: 'delete', label: 'Move to Trash', danger: true, action: () => _moveToTrash(e.id, e.name) },
    { key: 'forget', label: 'Forget…', danger: true, action: () => _forget(e) },
  ].filter(Boolean);
}

function _detailMenu(anchor) {
  const e = S.selected;
  if (!e) return;
  document.querySelectorAll('.entities-menu').forEach(m => dismissOrRemove(m));
  const menu = document.createElement('div');
  menu.className = 'todo-menu entities-menu';
  menu.style.zIndex = portalZ();
  menu.setAttribute('role', 'menu');
  const items = orderActionMenuItems(_entityMenuItems(e, anchor));
  menu.innerHTML = items.map(i =>
    `<button type="button" role="menuitem" data-m="${i.key}"${i.danger ? ' class="danger"' : ''}>${esc(i.label)}</button>`).join('');
  document.body.appendChild(menu);
  placeNear(anchor, menu, { align: 'end' });
  const close = bindMenuDismiss(menu, () => menu.remove(), (ev) => !menu.contains(ev.target) && ev.target !== anchor);
  menu.addEventListener('click', (ev) => {
    const act = ev.target.closest('[data-m]')?.dataset.m;
    if (!act) return;
    close();
    items.find(i => i.key === act)?.action();
  });
}

async function _openVaultPath(path, id) {
  if (!path) { uiModule.showToast('This page is not in your wiki.'); return; }
  try {
    const mod = await import('../ui/boot/lazyModules.js').then(L => L.loaded('library'));
    await (mod.openPage || mod.default?.openPage)?.(path, id);
  } catch (err) { _err(err); }
}

async function _openPage(e) {
  try {
    const full = e.page_openable === undefined ? await api.get(e.id) : e;
    if (!full.page_openable) {
      uiModule.showToast('This entity is shared; its page is in the shared wiki folder.');
      return;
    }
    const mod = await import('../ui/boot/lazyModules.js').then(L => L.loaded('library'));
    await (mod.openPage || mod.default?.openPage)?.(full.page_path, full.id);
  } catch (err) { _err(err); }
}

async function _openLink(type, targetId) {
  if (type === 'project') {
    try { await (window.projectsModule || await import('../projects/index.js')).openProject(targetId); } catch (e) { _err(e); }
    return;
  }
  if (type === 'task') {
    window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: { id: targetId } }));
  } else if (type === 'note') {
    try {
      const mod = await import('../ui/boot/lazyModules.js').then(L => L.loaded('library'));
      mod.openPage(null, targetId);
    } catch (e) { _err(e); }
  } else if (type === 'event') {
    try {
      const mod = await import('../ui/boot/lazyModules.js').then(L => L.loaded('calendar'));
      await mod.openCalendarTo(targetId);
    } catch (e) { _err(e); }
  } else if (type === 'document') {
    window.location.hash = `document-${targetId}`;
  } else if (type === 'chat') {
    try {
      const mod = await import('../chat/sessions.js');
      await mod.selectSession(targetId);
    } catch (e) { _err(e); }
  } else if (type === 'memory') {
    try {
      const mod = await import('../memory/index.js');
      await mod.openMemory(targetId);
    } catch (e) { _err(e); }
  }
}

function _addChip(input) {
  const field = input.dataset.field;
  const value = input.value.trim();
  if (!value || !S.selected) return;
  const values = [...(_fieldValue(S.selected, field) || [])];
  if (!values.some(v => v.toLowerCase() === value.toLowerCase())) values.push(value);
  input.value = '';
  _save(_patchFor(field, values), { chips: field });
}

function _wire(kit) {
  const quick = kit.slot.querySelector('#entities-quickadd');
  quick.querySelector('#entities-quickadd-kind').addEventListener('change', _quickPlaceholder);
  quick.addEventListener('submit', async (e) => {
    e.preventDefault();
    const input = quick.querySelector('#entities-quickadd-name');
    const name = input.value.trim();
    if (!name) return;
    const picked = quick.querySelector('#entities-quickadd-kind')?.value;
    const kind = api.KINDS.some(k => k.id === picked) ? picked : 'person';
    let created;
    try { created = _nameWarning(await api.create({ name, kind })); } catch (err) { _err(err); return; }
    input.value = '';
    _showQuick(false);
    await Promise.all([kit.reload({ keepScroll: true }), _loadCounts()]);
    _changed();
    await kit.open(created.id);
  });

  kit.viewEl.addEventListener('click', async (e) => {
    const openUnc = e.target.closest('[data-act="open-unconfirmed"]');
    if (openUnc) { kit.open(openUnc.dataset.id); return; }
    const sug = e.target.closest('.entity-suggestion [data-act]');
    if (!sug) return;
    if (sug.dataset.act === 'sug-merge') await _mergeDup({ id: sug.dataset.drop, name: sug.dataset.dropName }, sug.dataset.keep, sug.dataset.keepName);
    else {
      try { await src.notSame(sug.dataset.a, sug.dataset.b); } catch (err) { _err(err); return; }
      uiModule.showToast('Noted: not the same');
    }
    _reloadSoon(0);
  });

  const pane = kit.detailEl;
  pane.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-act]');
    if (!btn || btn.tagName === 'INPUT') return;
    const act = btn.dataset.act;
    const ent = S.selected;
    if (!ent) return;
    if (act === 'map') openEntityMap(ent.id, 1);
    else if (act === 'menu') _detailMenu(btn);
    else if (act === 'restore') _restore(ent.id);
    else if (act === 'to-wiki') _toWiki(ent);
    else if (act === 'src') _sourceAction(btn);
    else if (act === 'rel-dates') _relationDates(btn.dataset.id);
    else if (act === 'open-source') src.openSource(btn.dataset.ref).catch(_err);
    else if (act === 'sug-merge') {
      const merged = await _mergeDup({ id: btn.dataset.drop, name: btn.dataset.dropName }, btn.dataset.keep, btn.dataset.keepName);
      if (merged) { await kit.reload(); await kit.open(merged.id); }
    } else if (act === 'sug-not-same') {
      try { await src.notSame(btn.dataset.a, btn.dataset.b); } catch (err) { _err(err); return; }
      uiModule.showToast('Noted: not the same');
      await _refresh(ent.id);
      _loadCounts();
    }
    else if (act === 'chip-remove') {
      const values = [...(_fieldValue(ent, btn.dataset.field) || [])];
      values.splice(Number(btn.dataset.index), 1);
      _save(_patchFor(btn.dataset.field, values), { chips: btn.dataset.field });
    } else if (act === 'fact-remove') {
      const idx = Number(btn.dataset.index);
      const fact = (ent.facts || [])[idx];
      const text = fact && typeof fact === 'object' ? (fact.text || '') : String(fact ?? '');
      let out = null;
      try { out = await api.removeFact(ent.id, idx, text); } catch (err) { _err(err); }
      await _refresh(ent.id);
      if (out) _factUndo('Fact removed', ent.id, out.undo_run);
    } else if (act === 'fact-date') {
      const li = btn.closest('.entity-fact');
      if (!li || li.querySelector('.entity-fact-date-form')) return;
      const f = (ent.facts || [])[Number(btn.dataset.index)] || {};
      const form = document.createElement('div');
      form.className = 'entity-fact-date-form';
      form.dataset.index = btn.dataset.index;
      form.dataset.was = f.text || '';
      form.innerHTML = `<input type="date" class="todo-input" data-fd="date" value="${esc(f.date || '')}" aria-label="Date">
        <select class="todo-input" data-fd="kind" aria-label="Kind of date">${FACT_DATE_KINDS.map(k => `<option value="${k}"${k === (f.date_kind || 'expires') ? ' selected' : ''}>${k}</option>`).join('')}</select>
        <label class="todo-hint"><input type="checkbox" data-fd="yearly"${f.repeat === 'yearly' ? ' checked' : ''}> yearly</label>
        <button type="button" class="memory-toolbar-btn" data-act="fact-date-save">Save</button>
        ${f.date ? '<button type="button" class="memory-toolbar-btn" data-act="fact-date-clear">Clear</button>' : ''}`;
      li.appendChild(form);
      form.querySelector('[data-fd="date"]').focus();
      const id = ent.id;
      registerEscapeLayer(() => _refresh(id), () => form.isConnected);
    } else if (act === 'fact-date-save' || act === 'fact-date-clear') {
      const form = btn.closest('.entity-fact-date-form');
      if (!form) return;
      const clear = act === 'fact-date-clear';
      const date = clear ? '' : form.querySelector('[data-fd="date"]').value;
      if (!clear && !date) { form.querySelector('[data-fd="date"]').focus(); return; }
      const body = clear ? { date: '' } : { date, date_kind: form.querySelector('[data-fd="kind"]').value,
        repeat: form.querySelector('[data-fd="yearly"]').checked ? 'yearly' : '' };
      let out = null;
      try { out = await api.dateFact(ent.id, Number(form.dataset.index), form.dataset.was, body); } catch (err) { _err(err); }
      await _refresh(ent.id);
      if (out) _factUndo(clear ? 'Date cleared' : 'Date saved', ent.id, out.undo_run);
    } else if (act === 'fact-edit') {
      // Inline edit; Enter saves (with Undo), Escape cancels.
      const li = btn.closest('.entity-fact');
      const span = li?.querySelector('.entity-fact-text');
      if (!span || li.querySelector('[data-act="fact-edit-input"]')) return;
      const input = document.createElement('input');
      input.className = 'todo-input entity-fact-text';
      input.dataset.act = 'fact-edit-input';
      input.dataset.index = btn.dataset.index;
      input.dataset.was = span.textContent;
      input.value = span.textContent;
      input.setAttribute('aria-label', 'Edit fact');
      span.replaceWith(input);
      input.focus();
      const id = ent.id;
      registerEscapeLayer(() => _refresh(id), () => input.isConnected);  // Escape cancels the edit only
    } else if (act === 'unrelate') {
      let out = null;
      try { out = await api.unrelate(btn.dataset.id); } catch (err) { _err(err); }
      await _refresh(ent.id);
      if (out) _readdUndo('Relation removed', ent.id, out.undo && (() => api.relate(out.undo.from_id, out.undo.to_id, out.undo.type,
        { note: out.undo.note, since: out.undo.since, until: out.undo.until })));
    } else if (act === 'unlink') {
      let out = null;
      try { out = await api.unlink(btn.dataset.id); } catch (err) { _err(err); }
      await _refresh(ent.id);
      _changed();
      if (out) _readdUndo('Link removed', ent.id, out.undo && (() => relink(out.undo)));
    } else if (act === 'open-entity') {
      kit.open(btn.dataset.id);
    } else if (act === 'open-link') {
      _openLink(btn.dataset.type, btn.dataset.target);
    }
  });
  pane.addEventListener('keydown', async (e) => {
    const t = e.target;
    if (e.key !== 'Enter' || t.tagName !== 'INPUT') return;
    if (t.dataset.act === 'chip-add') { e.preventDefault(); _addChip(t); }
    else if (t.dataset.act === 'fact-edit-input') {
      e.preventDefault();
      const next = t.value.trim();
      if (!S.selected) return;
      const id = S.selected.id;
      if (!next || next === t.dataset.was) { await _refresh(id); return; }
      let out = null;
      try { out = await api.editFact(id, Number(t.dataset.index), t.dataset.was, next); } catch (err) { _err(err); }
      await _refresh(id);
      if (out) _factUndo('Fact changed', id, out.undo_run);
    } else if (t.dataset.act === 'fact-add') {
      e.preventDefault();
      const text = t.value.trim();
      if (!text || !S.selected) return;
      const id = S.selected.id;
      try { await api.addFact(id, text); } catch (err) { _err(err); return; }
      await _refresh(id);
      $('#entities-detail [data-act="fact-add"]')?.focus();
    } else if (t.dataset.field) { e.preventDefault(); t.blur(); }
  });
  pane.addEventListener('change', (e) => {
    const t = e.target;
    const field = t.dataset.field;
    if (!field || !S.selected || LIST_FIELDS.includes(field) || t.dataset.act === 'chip-add') return;
    const value = t.value;
    if (field === 'name' && !value.trim()) { t.value = S.selected.name; return; }
    if ((_fieldValue(S.selected, field) || '') === value) return;
    _save(_patchFor(field, value), { redraw: field === 'kind' });
  });
}

/** Undo toast for a removed relation / link: `readd` posts the server's undo payload back. */
function _readdUndo(msg, id, readd) {
  uiModule.undoToastFor(msg, readd ? async () => {
    try { await readd(); } catch (err) { _err(err); return; }
    await _refresh(id);
    _changed();
  } : null);
}

const FACT_DATE_KINDS = ['expires', 'renews', 'deadline', 'ends', 'birthday', 'anniversary', 'other'];

/** Undo toast for a fact remove / edit (server vault-job run). */
function _factUndo(msg, id, runId) {
  uiModule.undoToastFor(msg, runId ? async () => {
    try { await api.undoRun(runId); } catch (err) { _err(err); return; }
    await _refresh(id);
  } : null);
}

window.addEventListener('outis:entities-changed', () => {
  if (isEntitiesOpen()) _reloadSoon(400);
});

liveWindow('entities', ['entities', 'entity_questions', 'timeline'], ({ ids }) => {
  if (!_kit) return;
  _kit.reload({ keepScroll: true }); _loadCounts();
  const id = S.selectedId;
  if (id && (!ids || ids.includes(id))) _refresh(id);
}, { root: 'entities-modal' });

window.addEventListener('outis:open-entity-map', (e) => {
  const d = e.detail || {};
  openEntityMap(d.id || '', Number(d.depth) || 1);
});

window.addEventListener('outis:open-entity', (e) => {
  const id = e.detail && e.detail.id;
  if (id) openEntity(id);
  else openEntities();
});

export default { openEntities, closeEntities, isEntitiesOpen, openEntity, openEntityMap };
