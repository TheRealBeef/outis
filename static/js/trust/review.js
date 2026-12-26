/** Trust review window for untrusted items. In-place hooks: [data-trust-act="review|mark"] data-trust-store
 * data-trust-id data-trust-fp. */

import { fmtDate } from '../ui/widgets/fmtTime.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { registerToastReplay } from '../ui/widgets/toastCenter.js';
import { renderLoading, renderError, renderEmpty, emptyHtml } from '../ui/widgets/panelStates.js';
import { fitTabRow } from '../ui/widgets/libraryChrome.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { liveWindow } from '../ui/window/liveWindow.js';
import { subscribe as liveSubscribe, watch as liveWatch, connected as liveConnected } from '../ui/live.js';
import { BACKSTOP_MS } from '../ui/widgets/statusChip.js';
import { buildToolWindow, toolWindowFor, smallDialog } from '../ui/window/shell.js';
import { openContextMenu } from '../ui/widgets/contextMenu.js';
import { diffRowsHtml, unifiedRows } from '../ui/widgets/lineDiff.js';
import { relTime } from '../ui/widgets/relTime.js';
import { registerView, pushView, replaceView } from '../ui/window/viewHistory.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import Storage from '../ui/boot/storage.js';
import { apiJson } from '../ui/boot/http.js';
import { clamp } from '../ui/widgets/placement.js';
import { registerOpener } from '../ui/window/registry.js';
import { setWindowBadge } from '../ui/window/windowBadges.js';
import { seenApi, newSinceBar, seenMarkHtml, diffBlockHtml } from '../ui/widgets/newSince.js';

const API = '/api/trust';
const BADGE_PREF = '/api/prefs/trust_badge';
const MODAL_ID = 'trust-modal';
const MARK_RE = /⟦([^⟧]{1,400})⟧/g;
const GROUP_KEY = 'outis-trust-group';

const ICONS = {
  shield: 'shield',
  check: 'shield-check',
  all: 'layout-grid',
  wiki: 'book-open-text',
  document: 'file-text',
  research: 'microscope',
  memory: 'brain',
  entity: 'contact',
  skill: 'graduation-cap',
  chat: 'message-square',
  history: 'file-clock',
  back: 'chevron-left',
  spark: 'sparkles',
  new: 'inbox',
  kebab: 'ellipsis',
  chevron: 'chevron-right',
  keep: 'eye',
  clock: 'clock',
  open: 'external-link',
  rule: 'list-filter',
  rulecheck: 'list-checks',
  trash: 'trash-2',
};
const STORE_ORDER = ['wiki', 'document', 'research', 'memory', 'entity', 'skill', 'chat', 'workspace', 'upload', 'gallery'];
ICONS.workspace = ICONS.document;
ICONS.upload = 'paperclip';
ICONS.gallery = 'images';
const RISK_RANK = { high: 0, medium: 1, none: 3 };
const RULE_KINDS = ['domain', 'sender', 'import'];
const CHIPS = [['hits', 'Scan hits'], ['clean', 'Model: clean, no hits'], ['unchecked', 'Not checked by model'],
  ['stale', 'Stale'], ['recent', 'Last 7 days'], ['old', 'Older than 30 days']];

const S = {
  view: '',
  items: [],
  newItems: [],
  newSince: null,
  newMode: 'all',
  editing: '',
  counts: {},
  hidden: {},
  labels: {},
  marks: [],
  rules: [],
  byRule: [],
  ownUploads: [],
  triage: { mode: 'off', auto: [], flagged: [] },
  search: '',
  chips: new Set(),
  group: _loadGroup(),
  expanded: new Map(),
  selected: new Set(),
  reviewed: new Set(),
  detail: null,
  check: null,
  batch: null,
  batchHidden: '',
  loading: false,
  failed: false,
};
let _win = null;
let _detailEsc = null;  // inner Escape layer
let _returnTo = null;
let _badgeOn = false;
let _openSeq = 0;
let _scanSeq = 0;
let _batchTimer = null;
let _batchUnsub = null;
let _shownKey = null;
let _rootView = '';
let _userNav = false;
const BADGE_BACKSTOP_MS = 300 * 1000;
const BADGE_FEED_DOWN_MS = 60000;
const BADGE_AREAS = ['trust', 'wiki', 'documents', 'memory', 'entities', 'skills', 'research', 'projects'];
const BADGE_PING_MS = 2000;
const BATCH_FIRST_READ_MS = 1000;  // a ping sent before the feed opened is lost
const BATCH_FEED_DOWN_MS = 3000;

function icon(name, size = 14) {
  return drawIcon(ICONS[name] || name, { size });
}
function $(sel) {
  const root = _win && _win.modal;
  return root && root.isConnected ? root.querySelector(sel) : document.querySelector(`#${MODAL_ID} ${sel}`);
}
function _key(it) { return `${it.store}:${it.id}`; }
function _label(store) { return S.labels[store] || store; }
function _loadGroup() {
  const g = Storage.get(GROUP_KEY);
  return ['origin', 'store', 'none'].includes(g) ? g : 'origin';
}
function _saveGroup(g) { S.group = g; Storage.set(GROUP_KEY, g); }

function _api(path, opts = {}) {
  return apiJson(`${API}${path}`, { body: opts.body || undefined });
}

const MAX_PER_CALL = 500;

/** POST `items` to /mark or /queue in chunks; merged {marked, failed}. */
async function _postChunked(path, items, extra = {}) {
  const out = { marked: [], failed: [] };
  for (let i = 0; i < items.length; i += MAX_PER_CALL) {
    let res;
    try { res = await _api(path, { body: { ...extra, items: items.slice(i, i + MAX_PER_CALL) } }); }
    catch (e) { if (!out.marked.length) throw e; out.failed.push({ error: e.message }); break; }
    out.marked.push(...(res.marked || []));
    out.failed.push(...(res.failed || []));
  }
  return out;
}

function _ago(iso) {
  return relTime(iso);
}
function _days(iso) {
  const t = Date.parse(iso || '');
  return Number.isNaN(t) ? null : (Date.now() - t) / 86400000;
}


function _queued(it) { return !!it.queue; }
function _autoKept(it) { return !!(it.queue && it.queue.by === 'auto'); }
function _hits(it) { return !!(it.risk && it.risk.level && it.risk.level !== 'none'); }
function _cleanPass(it) { return !!(it.advice && it.advice.clean && it.risk && it.risk.level === 'none'); }

function _chipOk(it) {
  for (const c of S.chips) {
    if (c === 'hits' && !_hits(it)) return false;
    if (c === 'clean' && !_cleanPass(it)) return false;
    if (c === 'unchecked' && it.advice) return false;
    if (c === 'stale' && !it.stale) return false;
    const d = _days(it.at);
    if (c === 'recent' && !(d !== null && d <= 7)) return false;
    if (c === 'old' && !(d === null || d > 30)) return false;
  }
  return true;
}

function _searchOk(it) {
  const q = S.search.trim().toLowerCase();
  if (!q) return true;
  return [it.title, it.source, it.origin, it.provenance, it.chat_name, it.path, it.risk?.why, _label(it.store)]
    .some(v => String(v || '').toLowerCase().includes(q));
}

function _sortKey(it) {
  const rank = it.risk ? (RISK_RANK[it.risk.level] ?? 2) : 2;
  return [rank, -(it.risk?.score || 0), -(it.reach || 0), -(Date.parse(it.at || '') || 0)];
}
function _cmp(a, b) {
  const x = _sortKey(a); const y = _sortKey(b);
  for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] - y[i];
  return 0;
}

function _openItems() { return S.items.filter(it => !_queued(it)); }

function _visible() {
  if (S.view === 'kept') return S.items.filter(it => _queued(it) && !_autoKept(it)).filter(_searchOk);
  if (S.view === 'flagged') return _openItems().filter(it => it.flag).filter(_searchOk).sort(_cmp);
  return _openItems().filter(it => (S.view === 'all' || it.store === S.view) && _chipOk(it) && _searchOk(it)).sort(_cmp);
}

function _listView() { return S.view === 'all' || STORE_ORDER.includes(S.view) || S.view === 'kept' || S.view === 'flagged'; }


export function isTrustOpen() { return isWindowShown(document.getElementById(MODAL_ID)); }

const BODY = `
      <div class="todos-layout trust-layout">
        <nav class="todos-nav" aria-label="Trust views"></nav>
        <section class="todos-main">
          <div class="todos-toolbar trust-toolbar">
            <h5 class="todos-view-title" id="trust-view-title" tabindex="-1"></h5>
            <span class="todo-hint trust-progress" id="trust-progress" aria-live="polite"></span>
            <input type="search" class="memory-search-input trust-search" id="trust-search" placeholder="Search title, source, why…" aria-label="Search untrusted items" autocomplete="off">
            <button type="button" class="memory-toolbar-btn automation-btn-kebab" id="trust-more-btn" aria-haspopup="menu" title="Group, check all, dismiss stale" aria-label="More Trust actions">${icon('kebab', 13)}</button>
          </div>
          <div class="automations-chips trust-chips" id="trust-chips" role="group" aria-label="Filter items"></div>
          <div class="todos-banner trust-banner" id="trust-batch" hidden></div>
          <div class="todos-banner trust-banner" id="trust-clean" hidden></div>
          <div class="todos-banner trust-bulk" id="trust-bulk">
            <label class="todo-inline-check"><input type="checkbox" id="trust-select-all"><span>Select all shown</span></label>
            <button type="button" class="memory-toolbar-btn" id="trust-mark-selected" disabled>${icon('check', 11)}<span>Mark selected trusted</span></button>
            <button type="button" class="memory-toolbar-btn" id="trust-keep-selected" disabled>${icon('keep', 11)}<span>Keep untrusted</span></button>
            <button type="button" class="memory-toolbar-btn" id="trust-check-selected" disabled>${icon('spark', 11)}<span>Check with model</span></button>
          </div>
          <div class="todos-items" id="trust-items" role="list"></div>
          <p class="todo-hint trust-keys" aria-hidden="true">j / k next / previous · t trusted · u keep untrusted · o open · x select</p>
        </section>
        <aside class="todos-detail trust-detail" id="trust-detail" hidden aria-label="Item"></aside>
      </div>`;

/** Open window. opts: {view, focus: {store, id}}. */
export async function openTrust(opts = {}) {
  if (_returnTo && !opts.focus && !opts.view) opts = { ...opts, focus: _returnTo };
  _returnTo = null;
  if (opts.view) S.view = opts.view;
  else if (!(_win && _win.isOpen())) S.view = '';
  if (opts.focus) S.view = 'all';
  if (_win && _win.isOpen()) {
    _win.modal.classList.remove('hidden');
    await _load();
    if (opts.focus) await _userStep(() => _focusItem(opts.focus));
    else { _userStep(_viewChanged); _focusIn(); }
    return;
  }
  document.getElementById(MODAL_ID)?.remove();
  S.reviewed = new Set();
  const win = buildToolWindow({
    id: MODAL_ID, title: 'Trust', icon: icon('check', 14), closeId: 'trust-close', gear: 'trust',
    contentClass: 'todos-modal-content trust-modal-content', body: BODY,
    onClose: () => closeTrust(),
    onClosed: () => { if (_win === win) _win = null; },
  });
  _win = win;
  _detailEsc = _win.escapeLayer(() => !!S.detail || !$('#trust-detail')?.hidden, () => _userStep(_closeDetail));
  _wire(_win.modal);
  _shownKey = null;
  await _load();
  _rootView = S.view;
  _viewChanged();
  if (opts.focus) await _focusItem(opts.focus); else _focusIn();
}

function _viewState() {
  const view = S.view || _rootView || 'all';
  return _shownKey ? { view, key: _shownKey } : { view };
}

function _viewChanged() {
  const user = _userNav;
  _userNav = false;
  if (!(_win && _win.isOpen())) return;
  (user ? pushView : replaceView)('trust', _viewState());
}

/** Run a user navigation: its view change is one Back step. */
function _userStep(fn) {
  _userNav = true;
  try { return fn(); } finally { _userNav = false; }
}

function _restoreView(st) {
  if (!(_win && _win.isOpen())) return false;
  const view = st?.view || _rootView || 'all';
  const key = st?.key || null;
  if (view === (S.view || _rootView || 'all') && key === _shownKey) return false;
  if (key && !S.items.some(i => _key(i) === key) && !S.newItems.some(i => _key(i) === key)) return false;
  if (view !== S.view) { S.view = view; if (!key && _shownKey) _closeDetail(); _render(); }
  if (key) { if (key !== _shownKey) _openItem(key); }
  else if (_shownKey) _closeDetail();
  return true;
}
registerView('trust', _restoreView);

function _focusIn() {
  const modal = document.getElementById(MODAL_ID);
  if (!modal || modal.contains(document.activeElement)) return;
  $('#trust-view-title')?.focus({ preventScroll: true });
}

async function _focusItem(ref) {
  const it = S.items.find(i => String(i.id) === String(ref.id)
    && i.store === ref.store);
  const key = it ? _key(it) : `${ref.store}:${ref.id}`;
  if (it && _queued(it)) S.view = _autoKept(it) ? 'auto' : 'kept';
  if (it) _expandFor(it);
  _render();
  await _openItem(key, { fallback: it ? null : { store: ref.store, id: String(ref.id) } });
}

export function closeTrust() {
  S.detail = null; S.check = null; S.selected.clear();
  _shownKey = null;
  _stopBatchPoll();
  const h = toolWindowFor(MODAL_ID);
  if (h) h.close(); else document.getElementById(MODAL_ID)?.remove();
  refreshBadge();
}


async function _load() {
  S.loading = true; S.failed = false;
  const box = $('#trust-items');
  if (box && !S.items.length) renderLoading(box, 'Looking for untrusted items…');
  try {
    const [data, marks, fresh, ups, tri] = await Promise.all([_api('/items'), _api('/marks'), _api('/new'),
      _api('/uploads').catch(() => ({ items: [] })), _api('/triage').catch(() => null)]);
    S.ownUploads = ups.items || [];
    if (tri) S.triage = { mode: tri.mode || 'off', auto: tri.auto || [], flagged: tri.flagged || [] };
    S.newItems = fresh.items || [];
    S.newMode = fresh.mode || 'all';
    S.newSince = fresh.since ?? null;
    _applyItems(data);
    S.batch = data.batch || null;
    S.marks = marks.marks || [];
  } catch (e) {
    S.failed = true;
    S.error = e.message;
  }
  S.loading = false;
  const keep = new Set(S.items.map(_key));
  for (const k of [...S.selected]) if (!keep.has(k)) S.selected.delete(k);
  if (!S.view) S.view = _openItems().some(it => it.flag) ? 'flagged' : 'all';
  _render();
  _setBadge(_openItems().length);
  _scanMissing();
  _syncBatchPoll();
}

/** GET /items into S; reports rule-trusted items. */
function _applyItems(data) {
  S.items = data.items || [];
  S.counts = data.counts || {};
  S.hidden = data.hidden || {};
  S.labels = data.labels || {};
  S.rules = data.rules || [];
  S.byRule = data.by_rule || [];
  if ((data.applied || []).length) uiModule.showToast(`${data.applied.length} new item${data.applied.length === 1 ? '' : 's'} trusted by your source rules (see Trusted by rule)`, 5000);
}

/** Fill risk chips in chunks. */
async function _scanMissing() {
  const seq = ++_scanSeq;
  const todo = S.items.filter(it => !it.risk);
  for (let i = 0; i < todo.length && seq === _scanSeq && isTrustOpen(); i += 60) {
    const part = todo.slice(i, i + 60);
    let res;
    try { res = await _api('/scan', { body: { items: part.map(it => ({ store: it.store, id: it.id, fp: it.fp })) } }); }
    catch (_) { return; }
    if (seq !== _scanSeq) return;
    for (const it of part) {
      const r = (res.risk || {})[_key(it)];
      if (r && r.fp === it.fp) it.risk = r;
      else if (r === null) it.risk = { level: 'none', hits: 0, score: 0, why: '', unread: true };
    }
    _renderList();
  }
}

function _render() {
  _renderNav();
  _renderToolbar();
  _renderList();
}

function _renderList() {
  _renderChips();
  _renderBanners();
  _renderItems();
  _renderProgress();
}

function _navItem(id, label, ico, count) {
  return `<button type="button" class="todos-nav-item${S.view === id ? ' active' : ''}" data-view="${esc(id)}"${S.view === id ? ' aria-current="true"' : ''}>
      ${icon(ico, 13)}<span class="todos-nav-label">${esc(label)}</span>
      <span class="todos-nav-count">${count ? esc(count) : ''}</span></button>`;
}

function _renderNav() {
  const nav = $('.todos-nav');
  if (!nav) return;
  const stores = STORE_ORDER.map(s => _navItem(s, _label(s), s, S.counts[s] || 0)).join('');
  const active = S.marks.filter(m => !m.undone_at).length;
  const fresh = S.newMode === 'off' ? '' : _navItem('new', 'New', 'new', S.newItems.length);
  const kept = S.items.filter(it => _queued(it) && !_autoKept(it)).length;
  const flagged = _openItems().filter(it => it.flag).length;
  const auto = S.triage.auto.filter(k => !k.undone_at && k.action === 'trusted').length;
  const tri = `${_navItem('flagged', 'Flagged', 'spark', flagged)}${S.triage.mode !== 'off' || S.triage.auto.length ? _navItem('auto', 'Auto-trusted', 'check', auto) : ''}`;
  nav.innerHTML = `<div class="todos-nav-group">${tri}${fresh}${_navItem('all', 'To review', 'all', _openItems().length)}${S.byRule.length ? _navItem('byrule', 'Trusted by rule', 'rulecheck', S.byRule.length) : ''}</div>
    <div class="todos-nav-head"><span>Stores</span></div>
    <div class="todos-nav-group">${stores}</div>
    <div class="todos-nav-group entities-nav-tail">${_navItem('kept', 'Kept untrusted', 'keep', kept)}${_navItem('rules', 'Trust rules', 'rule', S.rules.length)}${_navItem('marks', 'Trusted by you', 'history', active)}${S.ownUploads.length ? _navItem('uploads', 'Own uploads', 'upload', S.ownUploads.length) : ''}</div>`;
}

const TITLES = { all: 'To review', marks: 'Trusted by you', new: 'New since your last review', kept: 'Kept untrusted and snoozed',
  rules: 'Trust rules', byrule: 'New, trusted by rule', uploads: 'Own chat uploads',
  flagged: 'Flagged', auto: 'Trusted automatically' };

function _renderToolbar() {
  const title = $('#trust-view-title');
  if (title) title.textContent = TITLES[S.view] || _label(S.view);
  const list = _listView();
  const search = $('#trust-search');
  if (search) { search.hidden = !list; if (search.value !== S.search) search.value = S.search; }
  const more = $('#trust-more-btn');
  if (more) more.hidden = !list;
  const keys = $('.trust-keys');
  if (keys) keys.hidden = !list;
}

function _renderChips() {
  const bar = $('#trust-chips');
  if (!bar) return;
  if (!_listView() || S.view === 'kept' || S.view === 'flagged') { bar.hidden = true; bar.innerHTML = ''; return; }
  bar.hidden = false;
  const base = _openItems().filter(it => S.view === 'all' || it.store === S.view);
  const n = {
    hits: base.filter(_hits).length, clean: base.filter(_cleanPass).length, unchecked: base.filter(it => !it.advice).length,
    stale: base.filter(it => it.stale).length,
    recent: base.filter(it => { const d = _days(it.at); return d !== null && d <= 7; }).length,
    old: base.filter(it => { const d = _days(it.at); return d === null || d > 30; }).length,
  };
  bar.innerHTML = CHIPS.map(([k, l]) => {
    const on = S.chips.has(k);
    return `<button type="button" class="memory-cat-chip automation-filter-chip${on ? ' active' : ''}${k === 'hits' && n.hits ? ' is-bad' : ''}" data-chip="${k}" aria-pressed="${on}">${esc(l)} <span class="memory-count">${n[k]}</span></button>`;
  }).join('');
}

function _batchText(b) {
  const tokens = b.budget ? ` · at most ~${Math.round(b.budget.max_tokens / 1000)}k tokens` : '';
  if (b.running) return `Checking with model: ${b.done} of ${b.total}${tokens}. Advice only, nothing is marked.`;
  const parts = [`${b.clean} clean`, `${b.flagged} flagged`];
  if (b.failed) parts.push(`${b.failed} not checked`);
  return `Model check ${b.cancelled ? 'cancelled' : 'done'}: ${parts.join(', ')}${b.error ? ` (${b.error})` : ''}.`;
}

function _renderBanners() {
  const batch = $('#trust-batch');
  if (batch) {
    const b = S.batch;
    const show = !!b && (b.running || b.id !== S.batchHidden);
    batch.hidden = !show;
    if (show) {
      batch.innerHTML = `<span class="todo-hint">${esc(_batchText(b))}</span>`
        + (b.running ? '<button type="button" class="memory-toolbar-btn" data-act="batch-cancel">Cancel</button>'
          : `${b.clean ? '<button type="button" class="memory-toolbar-btn" data-act="show-clean">Show clean ones</button>' : ''}<button type="button" class="memory-toolbar-btn" data-act="batch-hide" aria-label="Hide this line">OK</button>`);
    }
  }
  const clean = $('#trust-clean');
  if (clean) {
    const list = S.chips.has('clean') ? _visible() : [];
    clean.hidden = !list.length;
    if (list.length) {
      clean.innerHTML = `<span class="todo-hint">${list.length} item${list.length === 1 ? '' : 's'}: the model found nothing and the scan found nothing.</span>
        <button type="button" class="confirm-btn confirm-btn-primary" data-act="mark-clean">${icon('check', 11)}<span>Mark ${list.length} trusted…</span></button>`;
    }
  }
  const bulk = $('#trust-bulk');
  if (bulk) bulk.hidden = !_listView() || S.view === 'kept' || !_visible().length;
  _syncBulk();
}

function _renderProgress() {
  const p = $('#trust-progress');
  if (!p) return;
  const openKeys = new Set(_openItems().map(_key));
  const open = openKeys.size;
  const done = [...S.reviewed].filter(k => !openKeys.has(k)).length;
  p.textContent = (open || done) && _listView() ? `${done} of ${done + open} reviewed` : '';
}

function _syncBulk() {
  const shown = _visible();
  const chosen = shown.filter(it => S.selected.has(_key(it)));
  const all = $('#trust-select-all');
  if (all) { all.checked = !!shown.length && chosen.length === shown.length; all.indeterminate = !!chosen.length && chosen.length < shown.length; }
  const btn = $('#trust-mark-selected');
  if (btn) {
    btn.disabled = !chosen.length;
    btn.querySelector('span').textContent = chosen.length ? `Mark ${chosen.length} trusted` : 'Mark selected trusted';
  }
  for (const id of ['#trust-keep-selected', '#trust-check-selected']) { const b = $(id); if (b) b.disabled = !chosen.length; }
  $('#trust-bulk')?.classList.toggle('trust-bulk-idle', !chosen.length);
}

function _riskChip(it) {
  const r = it.risk;
  if (!r) return '<span class="todo-tag trust-risk trust-risk-wait" title="Scanning…">scanning</span>';
  if (r.unread) return '';
  if (r.level === 'none') return '<span class="todo-tag trust-risk trust-risk-none" title="The scan found no hidden text, agent-aimed lines or data-carrying links">no scan hits</span>';
  return `<span class="todo-tag trust-risk trust-risk-${esc(r.level)}" title="${esc(r.why)}">${r.level === 'high' ? 'high risk' : 'check'}</span>`;
}

function _adviceChip(it) {
  if (!it.advice) return '';
  return it.advice.clean
    ? '<span class="todo-tag trust-advice" title="Model check: nothing found (advice only)">model: clean</span>'
    : `<span class="todo-tag trust-advice trust-kind" title="${esc(it.advice.summary)}">model: ${esc(it.advice.n)} finding${it.advice.n === 1 ? '' : 's'}</span>`;
}

function _prov(it) {
  let p = String(it.provenance || '');
  const names = { ...(it.chat_names || {}) };
  if (it.chat && it.chat_name) names[it.chat] = it.chat_name;
  for (const [id, name] of Object.entries(names)) p = p.split(`chat ${id}`).join(`chat "${name}"`);
  return p;
}

let _ridSeq = 0;
const _rid = () => `trust-r${(++_ridSeq).toString(36)}`;
const _short = (t) => { const s = String(t || '').replace(/\s+/g, ' ').trim(); return s.length > 80 ? `${s.slice(0, 79)}…` : s; };
const _for = (label, title) => ` aria-label="${esc(label)}: ${esc(_short(title))}"`;

function _rowHtml(it) {
  const k = _key(it);
  const rid = _rid();
  const sel = S.detail && _key(S.detail.item) === k;
  const why = it.flag ? (it.flag.reasons || []).join('; ') : it.risk && it.risk.why ? it.risk.why : _prov(it);
  const flag = it.flag ? `<span class="todo-tag trust-risk trust-risk-high" title="${esc((it.flag.reasons || []).join('; '))}">flagged</span>` : '';
  const queued = it.queue ? `<span class="todo-meta-text">${it.queue.by === 'auto' ? 'kept automatically' : it.queue.action === 'snoozed' ? `snoozed until ${esc(fmtDate(it.queue.until))}` : it.queue.action === 'dismissed' ? 'dismissed (stale)' : 'kept untrusted'}</span>` : '';
  return `<div class="todo-row trust-row${sel ? ' selected' : ''}" data-key="${esc(k)}" role="listitem">
    ${S.view === 'flagged' && it.flag ? _flagActions(it) : ''}
    <input type="checkbox" class="trust-pick" data-pick="${esc(k)}" aria-label="Select ${esc(it.title)}"${S.selected.has(k) ? ' checked' : ''}>
    <button type="button" class="trust-row-open" data-open="${esc(k)}" aria-labelledby="${rid}-t" aria-describedby="${rid}-m${why ? ` ${rid}-s` : ''}"${sel ? ' aria-current="true"' : ''}>
      <span class="entity-row-icon" aria-hidden="true">${icon(it.store, 14)}</span>
      <span class="todo-row-main">
        <span class="todo-title" id="${rid}-t">${esc(it.title)}</span>
        <span class="todo-meta" id="${rid}-m">${flag}${_riskChip(it)}<span class="todo-tag">${esc(_label(it.store))}</span><span class="todo-tag trust-source-tag">${esc(it.origin || it.source)}</span>${_adviceChip(it)}${it.stale ? '<span class="todo-meta-text">stale</span>' : ''}${it.at ? `<span class="todo-meta-text">${esc(_ago(it.at))}</span>` : ''}${queued}</span>
        ${why ? `<span class="entity-row-summary" id="${rid}-s">${esc(why)}</span>` : ''}
      </span>
    </button>
    ${it.queue ? `<button type="button" class="memory-toolbar-btn" data-act="unqueue" data-mark="${esc(it.queue.mark_id)}"${_for('Back to queue', it.title)}>Back to queue</button>` : ''}
  </div>`;
}

// Flagged row: Keep untrusted / Delete / Trust. store -> [DELETE url of an id, Trash source]
const _byId = (path) => (id) => `/api/${path}/${encodeURIComponent(id)}`;
const DELETE_API = { wiki: [(id) => `/api/vault/page?id=${encodeURIComponent(id)}`, 'pages'], document: [_byId('document'), 'documents'],
  memory: [_byId('memory'), 'memories'] };
function _deletable(it) { return !!DELETE_API[it.store] || (it.store === 'research' && !String(it.id).startsWith('rp-')); }

function _flagActions(it) {
  const k = esc(_key(it));
  return `<span class="trust-new-actions trust-flag-actions">
      <button type="button" class="memory-toolbar-btn" data-act="row-keep" data-key="${k}"${_for('Keep untrusted', it.title)}>${icon('keep', 11)}<span>Keep untrusted</span></button>
      ${_deletable(it) ? `<button type="button" class="memory-toolbar-btn" data-act="row-delete" data-key="${k}"${_for('Delete', it.title)}>${icon('trash', 11)}<span>Delete</span></button>` : ''}
      <button type="button" class="memory-toolbar-btn" data-act="row-trust" data-key="${k}"${_for('Trust', it.title)}>${icon('check', 11)}<span>Trust</span></button>
    </span>`;
}

async function _deleteItem(it) {
  const [url, source] = DELETE_API[it.store] || DELETE_API.document;
  try {
    const out = await apiJson(url(it.id), { method: 'DELETE', fallback: 'Delete failed' });
    S.reviewed.add(_key(it));
    if (S.detail && _key(S.detail.item) === _key(it)) _closeDetail();
    await _load();
    _changed();
    const trash = await import('../data/trash.js');
    trash.undoToast('Moved to Trash', out.undo?.source || source, out.undo?.id || it.id, { onRestored: () => { _load(); _changed(); } });
  } catch (e) { uiModule.showToast(e.message, 4000); }
}

function _originWords(kind, value) {
  return { domain: `from ${value}`, sender: `mail from ${value}`, import: value === 'import' ? 'from imports' : value === 'upload' ? 'from uploaded documents' : `imported (${value})`, file: `uploads (${value})`,
    chat: `chats that read ${value}`, source: `labelled "${value}"` }[kind] || value;
}

function _groups(list) {
  const by = new Map();
  for (const it of list) {
    const key = S.group === 'store' ? `store:${it.store}` : `${it.origin_kind}:${it.origin}`;
    if (!by.has(key)) {
      by.set(key, { key, items: [], kind: S.group === 'store' ? 'store' : it.origin_kind, value: S.group === 'store' ? it.store : it.origin, rule: it.rule });
    }
    by.get(key).items.push(it);
  }
  const groups = [...by.values()];
  groups.sort((a, b) => _cmp(a.items[0], b.items[0]) || b.items.length - a.items.length);
  return groups;
}

const GROUP_FOLD = 5;
function _groupOpen(g) {
  if (S.expanded.has(g.key)) return S.expanded.get(g.key);
  return g.items.length < GROUP_FOLD || !!S.search.trim() || S.chips.size > 0;
}

function _groupHtml(g, idx) {
  const open = _groupOpen(g);
  const hits = g.items.filter(_hits).length;
  const name = g.kind === 'store' ? _label(g.value) : _originWords(g.kind, g.value);
  const n = g.items.length;
  const ruleBtn = RULE_KINDS.includes(g.kind) && !g.rule
    ? `<button type="button" class="memory-toolbar-btn" data-act="group-rule" data-group="${esc(g.key)}" title="Trust items from this source that the scan finds nothing in, now and later"${_for('Trust this source', name)}>${icon('rule', 11)}<span>Trust this source</span></button>` : '';
  const id = `trust-g-${idx}`;
  return `<div class="trust-group" data-group="${esc(g.key)}" role="listitem" aria-labelledby="${id}-label">
    <div class="trust-group-head">
      <button type="button" class="trust-group-toggle" data-act="group-toggle" data-group="${esc(g.key)}" aria-expanded="${open}" aria-controls="${id}">
        <span class="trust-chevron${open ? ' open' : ''}">${icon('chevron', 12)}</span>
        <span class="trust-group-label" id="${id}-label">${n} item${n === 1 ? '' : 's'} ${esc(name)}</span>
        <span class="todo-meta-text">${hits ? `${hits} with scan hits` : '0 scan hits'}${g.rule ? ' · rule on' : ''}</span>
      </button>
      <span class="trust-group-actions">
        <button type="button" class="memory-toolbar-btn" data-act="group-mark" data-group="${esc(g.key)}"${_for('Mark group trusted', name)}>${icon('check', 11)}<span>Mark group trusted</span></button>
        <button type="button" class="memory-toolbar-btn" data-act="group-check" data-group="${esc(g.key)}"${_for('Check group', name)}>${icon('spark', 11)}<span>Check group</span></button>
        ${ruleBtn}
      </span>
    </div>
    <div class="trust-group-rows" id="${id}" role="list"${open ? '' : ' hidden'}>${open ? g.items.map(_rowHtml).join('') : ''}</div>
  </div>`;
}

function _ownUploadRowHtml(u) {
  const kb = !u.size ? '' : u.size < 1024 ? `${u.size} B` : `${Math.round(u.size / 1024)} KB`;
  return `<div class="todo-row trust-row" role="listitem">
    <span class="entity-row-icon" aria-hidden="true">${icon('upload', 14)}</span>
    <div class="todo-row-main">
      <div class="todo-title">${esc(u.title || u.id)}</div>
      <div class="todo-meta"><span class="todo-tag">${u.marked ? 'Marked trusted' : 'Own upload'}</span>${kb ? `<span class="todo-meta-text">${esc(kb)}</span>` : ''}<span class="todo-meta-text">${esc(_ago(u.at))}</span></div>
    </div>
    <button type="button" class="memory-toolbar-btn" data-act="upload-untrust" data-id="${esc(u.id)}" data-fp="${esc(u.fp)}"${_for('Mark untrusted', u.title || u.id)}>Mark untrusted</button>
  </div>`;
}

async function _untrustUpload(id, fp) {
  let res;
  try { res = await _api('/untrust', { body: { store: 'upload', id, fp } }); } catch (e) { uiModule.showToast(e.message, 4000); return; }
  const ids = (res.marked || []).map(m => m.mark_id);
  if (isTrustOpen()) await _load();
  _changed();
  uiModule.undoToastFor('Marked untrusted: the agent reads it as outside content', () => _undo(ids), { replay: _undoReplay(ids) });
}

function _markRowHtml(m) {
  if (m.action === 'untrusted') {  // Own upload marked untrusted
    return `<div class="todo-row trust-row" role="listitem">
    <span class="entity-row-icon" aria-hidden="true">${icon(m.store, 14)}</span>
    <div class="todo-row-main">
      <div class="todo-title">${esc(m.title || m.id)}</div>
      <div class="todo-meta"><span class="todo-tag">${esc(_label(m.store))}</span><span class="todo-meta-text">Marked untrusted ${esc(_ago(m.at))}</span>${m.undone_at ? '<span class="todo-meta-text">undone</span>' : ''}</div>
    </div>
    ${m.undone_at ? '' : `<button type="button" class="memory-toolbar-btn" data-act="unmark" data-mark="${esc(m.mark_id)}"${_for('Undo', m.title || m.id)}>Undo</button>`}
  </div>`;
  }
  const verb = m.action === 'cleared' ? 'Outside-content mark cleared' : m.action === 'checked' ? 'Marked reviewed' : 'Marked trusted';
  return `<div class="todo-row trust-row" role="listitem">
    <span class="entity-row-icon" aria-hidden="true">${icon(m.store, 14)}</span>
    <div class="todo-row-main">
      <div class="todo-title">${esc(m.title || m.id)}</div>
      <div class="todo-meta"><span class="todo-tag">${esc(_label(m.store))}</span><span class="todo-meta-text">${esc(verb)} ${esc(_ago(m.at))}</span>${m.undone_at ? '<span class="todo-meta-text">undone</span>' : ''}</div>
    </div>
    ${m.undone_at ? '' : `<button type="button" class="memory-toolbar-btn" data-act="unmark" data-mark="${esc(m.mark_id)}"${_for(m.action === 'cleared' ? 'Put mark back' : 'Mark untrusted', m.title || m.id)}>${m.action === 'cleared' ? 'Put mark back' : 'Mark untrusted'}</button>`}
  </div>`;
}

function _autoRowHtml(k) {
  const verb = k.action === 'kept' ? 'Checked, outside mark kept' : 'Trusted';
  return `<div class="todo-row trust-row" role="listitem">
    <span class="entity-row-icon" aria-hidden="true">${icon(k.store, 14)}</span>
    <div class="todo-row-main">
      <div class="todo-title">${esc(k.title || k.id)}</div>
      <div class="todo-meta"><span class="todo-tag">${esc(_label(k.store))}</span><span class="todo-meta-text">${verb} ${esc(_ago(k.at))}</span>${k.model ? `<span class="todo-meta-text">${esc(k.model)}</span>` : ''}${k.undone_at ? '<span class="todo-meta-text">undone</span>' : ''}</div>
      ${k.reason ? `<div class="entity-row-summary">${esc(k.reason)}</div>` : ''}
    </div>
    ${k.undone_at ? '' : `<span class="trust-new-actions"><button type="button" class="memory-toolbar-btn" data-act="byrule-open" data-store="${esc(k.store)}" data-id="${esc(k.id)}"${_for('Open', k.title || k.id)}>${icon('open', 11)}<span>Open</span></button>
      <button type="button" class="memory-toolbar-btn" data-act="auto-undo" data-mark="${esc(k.mark_id)}"${_for('Undo', k.title || k.id)}>Undo</button></span>`}
  </div>`;
}

async function _autoUndo(markId) {
  try {
    await _api('/triage/undo', { body: { mark_ids: [markId] } });
    uiModule.showToast('Untrusted again, in Flagged');
  } catch (e) { uiModule.showToast(e.message || 'Could not undo'); }
  await _load();
  _changed();
}

async function _triageRun() {
  uiModule.showToast('Checking…');
  try {
    const r = await _api('/triage/run', { body: {} });
    uiModule.showToast(`Checked: ${r.trusted || 0} trusted, ${r.flagged || 0} flagged${r.left ? `, ${r.left} left for later` : ''}`);
  } catch (e) { uiModule.showToast(e.message || 'Could not check'); }
  await _load();
  _changed();
}

function _ruleRowHtml(r) {
  const n = S.byRule.filter(b => b.rule === r.label).length;
  return `<div class="todo-row trust-row" role="listitem">
    <span class="entity-row-icon" aria-hidden="true">${icon('rule', 14)}</span>
    <div class="todo-row-main">
      <div class="todo-title">${esc(r.label)}</div>
      <div class="todo-meta"><span class="todo-tag">${esc(r.kind)}</span><span class="todo-meta-text">added ${esc(_ago(r.at))}</span>${n ? `<span class="todo-meta-text">${n} to spot-check</span>` : ''}</div>
      <div class="entity-row-summary">New items from this source that the scan finds nothing in are marked trusted when Trust lists them. Items with scan hits and chats stay in the queue.</div>
    </div>
    <button type="button" class="memory-toolbar-btn" data-act="rule-remove" data-mark="${esc(r.rule_id)}" data-kind="${esc(r.kind)}" data-value="${esc(r.value)}"${_for('Remove rule', r.label)}>Remove rule</button>
  </div>`;
}

function _byRuleRowHtml(b) {
  return `<div class="todo-row trust-row" role="listitem">
    <span class="entity-row-icon" aria-hidden="true">${icon(b.store, 14)}</span>
    <div class="todo-row-main">
      <div class="todo-title">${esc(b.title || b.id)}</div>
      <div class="todo-meta"><span class="todo-tag">${esc(_label(b.store))}</span><span class="todo-tag trust-source-tag">${esc(b.rule)}</span><span class="todo-meta-text">${esc(_ago(b.at))}</span></div>
    </div>
    <span class="trust-new-actions">
      <button type="button" class="memory-toolbar-btn" data-act="byrule-open" data-store="${esc(b.store)}" data-id="${esc(b.id)}"${_for('Open', b.title || b.id)}>${icon('open', 11)}<span>Open</span></button>
      <button type="button" class="memory-toolbar-btn" data-act="byrule-ok" data-seen="${esc(b.seen_id)}"${_for('Looks fine', b.title || b.id)}>Looks fine</button>
      <button type="button" class="memory-toolbar-btn" data-act="byrule-untrust" data-seen="${esc(b.seen_id)}" data-mark="${esc(b.mark_id)}"${_for('Mark untrusted', b.title || b.id)}>Mark untrusted</button>
    </span>
  </div>`;
}

function _renderItems() {
  const box = $('#trust-items');
  if (!box) return;
  const top = box.scrollTop;
  const focusKey = document.activeElement?.closest?.('#trust-items .trust-row[data-key]')?.dataset.key || '';
  if (S.failed) {
    renderError(box, { text: S.error || 'The list could not be loaded.', onRetry: () => _load() });
    return;
  }
  if (S.view === 'new') { _renderNew(box); return; }
  if (S.view === 'uploads') {
    if (!S.ownUploads.length) { renderEmpty(box, { icon: 'search', text: 'No chat uploads read as your own data.', className: 'todos-empty' }); return; }
    box.innerHTML = `<div class="todos-banner trust-bulk" role="listitem"><span class="todo-hint">Files you attached in chat that the agent reads as your own data. "Mark untrusted" makes one outside content.</span></div>`
      + S.ownUploads.map(_ownUploadRowHtml).join('');
    return;
  }
  if (S.view === 'auto') {
    const hint = `<div class="todos-banner trust-bulk" role="listitem"><span class="todo-hint">${S.triage.mode === 'off'
      ? 'Trust triage is off (Settings › Security › Trust).'
      : S.triage.mode === 'scan' ? 'Scan only: triage flags, never trusts. Clean items wait in To review.'
        : 'The scan and the reviewer model found nothing aimed at the agent in these, so triage trusted them: the agent reads them as your own data. Undo makes one untrusted again and puts it in Flagged; triage never trusts that text again. Chats are only scanned and keep their outside mark.'}</span>${S.triage.mode !== 'off' ? '<button type="button" class="memory-toolbar-btn" data-act="triage-run">Check now</button>' : ''}</div>`;
    // Only items triage trusted (chats it kept untrusted are not listed)
    const trusted = S.triage.auto.filter(k => k.action === 'trusted');
    box.innerHTML = hint + (trusted.length ? trusted.map(_autoRowHtml).join('')
      : emptyHtml({ icon: 'search', text: 'Nothing trusted automatically yet.', className: 'todos-empty', role: 'listitem' }));
    return;
  }
  if (S.view === 'marks') {
    if (!S.marks.length) { renderEmpty(box, { icon: 'search', text: 'Nothing marked trusted yet.', className: 'todos-empty' }); return; }
    box.innerHTML = S.marks.map(_markRowHtml).join('');
    return;
  }
  if (S.view === 'rules') {
    if (!S.rules.length) {
      renderEmpty(box, { icon: 'search', className: 'todos-empty',
        text: 'No trust rules. In To review, a group from one domain, mail sender or import has "Trust this source".' });
      return;
    }
    box.innerHTML = S.rules.map(_ruleRowHtml).join('');
    return;
  }
  if (S.view === 'byrule') {
    if (!S.byRule.length) { renderEmpty(box, { icon: 'search', className: 'todos-empty', text: 'Nothing new trusted by a rule.' }); return; }
    box.innerHTML = `<div class="todos-banner trust-bulk" role="listitem"><span class="todo-hint">Your source rules trusted these. Spot-check a few; "Mark untrusted" takes one back.</span>
      <button type="button" class="memory-toolbar-btn" data-act="byrule-all-ok">All look fine</button></div>` + S.byRule.map(_byRuleRowHtml).join('');
    return;
  }
  const shown = _visible();
  if (!shown.length) {
    const any = S.view === 'kept' ? S.items.some(_queued) : _openItems().length;
    renderEmpty(box, { icon: 'search', className: 'todos-empty',
      text: S.view === 'kept' ? (any ? 'Nothing matches the search.' : 'Nothing kept untrusted or snoozed.')
        : S.view === 'flagged' ? (S.triage.mode === 'off' ? 'Triage is off (Settings › Security › Trust): items wait in To review.' : `Nothing flagged.${_openItems().length ? ` ${_openItems().length} untrusted in To review.` : ''}`)
        : any ? 'Nothing matches these filters.' : 'Nothing to review: every item is yours or trusted.' });
    return;
  }
  const grouped = S.view !== 'kept' && S.group !== 'none' && !(S.group === 'store' && S.view !== 'all');
  if (!grouped) {
    box.innerHTML = shown.map(_rowHtml).join('');
  } else {
    box.innerHTML = _groups(shown).map((g, i) => (g.items.length === 1 ? _rowHtml(g.items[0]) : _groupHtml(g, i))).join('');
  }
  const more = S.view === 'kept' ? 0 : Object.entries(S.hidden || {})
    .reduce((n, [store, k]) => n + (S.view === 'all' || S.view === store ? (k | 0) : 0), 0);
  if (more) box.insertAdjacentHTML('beforeend', `<div class="todo-hint trust-more" role="listitem">${more} more not listed (the oldest). They show once you act on these.</div>`);
  box.scrollTop = top;
  if (focusKey) _focusRow(focusKey, box);
}

function _focusRow(key, root = document) {
  root.querySelector(`#trust-items .trust-row[data-key="${CSS.escape(key)}"] > .trust-row-open`)?.focus({ preventScroll: true });
}

function _expandFor(it) {
  S.expanded.set(S.group === 'store' ? `store:${it.store}` : `${it.origin_kind}:${it.origin}`, true);
}

function _groupItems(key) {
  const shown = _visible();
  return shown.filter(it => (S.group === 'store' ? `store:${it.store}` : `${it.origin_kind}:${it.origin}`) === key);
}


function _previewHtml(text) {
  let out = '';
  let last = 0;
  const s = String(text || '');
  for (const m of s.matchAll(MARK_RE)) {
    out += esc(s.slice(last, m.index));
    out += `<mark class="trust-hidden" title="Hidden in the stored text">${esc(m[1])}</mark>`;
    last = m.index + m[0].length;
  }
  return out + esc(s.slice(last));
}

function _findingsHtml(findings, { model = false } = {}) {
  if (!findings || !findings.length) {
    return `<p class="todo-hint">${model ? 'The model reported nothing.' : 'No hidden text, agent-aimed lines, hidden elements, data-carrying links or role tokens found.'}</p>`;
  }
  return `<ul class="entity-list trust-findings">${findings.map(f => model
    ? `<li><span class="todo-tag trust-kind">${esc(f.kind)}</span> <q>${esc(f.quote)}</q> <span class="todo-hint">${esc(f.why)}</span></li>`
    : `<li><span class="todo-tag trust-kind">${esc(f.kind)}</span> ${esc(f.label)} (${esc(f.count)})${(f.samples || []).length
      ? `<div class="trust-samples">${f.samples.map(x => `<code>${esc(x)}</code>`).join(' ')}</div>` : ''}</li>`).join('')}</ul>`;
}

function _diffHtml(diff) {
  if (!diff) return '';
  const view = diffRowsHtml(unifiedRows((diff.lines || []).join('\n')),
    { header: false, className: 'trust-diff', label: diff.label || 'Changes since the last trusted version', truncated: !!diff.truncated });
  return `<div class="todo-field"><span class="todo-label">${esc(diff.label || 'Changes since the last trusted version')}${diff.since ? ` · ${esc(_ago(diff.since))}` : ''} (+${esc(diff.added)} / -${esc(diff.removed)})</span>
    ${view}${diff.truncated ? '<p class="todo-hint">Only the first part of the changes is shown.</p>' : ''}</div>`;
}

function _usesHtml(uses) {
  if (!uses) return '';
  if (uses.kind === 'backlinks') {
    return `<div class="todo-field"><span class="todo-label">What uses it</span>${uses.items.length
      ? `<ul class="entity-list">${uses.items.map(u => `<li><button type="button" class="trust-link" data-act="open-page" data-path="${esc(u.path)}" data-id="${esc(u.id)}">${esc(u.title)}</button></li>`).join('')}</ul>`
      : '<p class="todo-hint">No page links to it.</p>'}</div>`;
  }
  return `<div class="todo-field"><span class="todo-label">What uses it</span><p class="todo-hint">${esc(uses.note || '')}</p></div>`;
}

function _queueBtns(it) {
  if (it.trusted) return '';
  if (it.queue) return `<button type="button" class="memory-toolbar-btn" data-act="unqueue" data-mark="${esc(it.queue.mark_id)}">Back to queue</button>`;
  return `<button type="button" class="memory-toolbar-btn" data-act="keep" title="Leave it untrusted and out of the queue (u)">${icon('keep', 11)}<span>Reviewed, keep untrusted</span></button>
    <button type="button" class="memory-toolbar-btn" data-act="snooze" title="Out of the queue for 7 days; still untrusted">${icon('clock', 11)}<span>Snooze 7 days</span></button>`;
}

function _renderDetail() {
  const pane = $('#trust-detail');
  const d = S.detail;
  if (!pane || !d) return;
  const it = d.item;
  const isChat = it.store === 'chat';
  const active = (it.marks || []).find(m => !m.undone_at);
  const markBtn = it.trusted
    ? (active ? `<button type="button" class="memory-toolbar-btn" data-act="unmark" data-mark="${esc(active.mark_id)}">${isChat ? 'Put mark back' : 'Mark untrusted'}</button>` : '')
    : it.unmarkable ? ''
    : `<button type="button" class="confirm-btn confirm-btn-primary" data-act="mark" title="t">${icon('check', 11)}<span>${isChat ? 'Clear outside-content mark' : 'Mark trusted'}</span></button>`;
  const check = S.check;
  const risk = d.risk || it.risk;
  const ruleBtn = RULE_KINDS.includes(it.origin_kind) && !it.rule && !it.trusted
    ? ` <button type="button" class="trust-link" data-act="item-rule">Trust this source</button>` : it.rule ? ' (a rule trusts this source)' : '';
  const advice = !check && it.advice
    ? `<div class="todo-field"><span class="todo-label">Model check (advice only${it.advice.model ? `, ${esc(it.advice.model)}` : ''}, ${esc(_ago(it.advice.at))})</span><p>${esc(it.advice.summary || (it.advice.clean ? 'Nothing found.' : ''))}</p></div>` : '';
  pane.innerHTML = `
    <div class="todo-detail-head">
      <button type="button" class="todo-icon-btn todo-detail-back" data-act="close" title="Close (Esc)" aria-label="Close item">${icon('back', 14)}</button>
      <span class="entity-row-icon" aria-hidden="true">${icon(it.store, 15)}</span>
      <span class="todo-detail-title" tabindex="-1">${esc(it.title)}</span>
    </div>
    <div class="todo-detail-body">
      ${risk && !risk.unread ? `<div class="todo-meta trust-detail-risk">${_riskChip({ risk })}${risk.why ? `<span class="todo-meta-text">${esc(risk.why)}</span>` : ''}</div>` : ''}
      <div class="todo-field"><span class="todo-label">Where it came from</span>
        <div>${esc(_label(it.store))}${it.path ? ` · <code>${esc(it.path)}</code>` : ''}${it.at ? ` · ${esc(_ago(it.at))}` : ''}</div>
        ${it.provenance ? `<div class="todo-hint">${esc(_prov(it))}</div>` : ''}
        ${it.origin ? `<div class="todo-hint">Origin: ${esc(_originWords(it.origin_kind, it.origin))}${ruleBtn}</div>` : ''}
        ${it.chat && (!isChat || it.msg) ? `<div><button type="button" class="trust-link" data-act="open-chat" data-chat="${esc(it.chat)}"${it.msg ? ` data-msg="${esc(it.msg)}"` : ''}>${icon('chat', 11)} ${isChat ? 'Open the turn that first read it' : it.msg ? 'Open the turn it came from' : 'Open the chat it came from'}</button></div>` : ''}
        ${it.trusted ? `<div class="todo-hint">${icon('check', 11)} Trusted now${active ? ` (by you, ${esc(_ago(active.at))})` : ''}.</div>` : ''}</div>
      <div class="todo-field-row trust-actions">
        <button type="button" class="memory-toolbar-btn" data-act="check"${check === 'busy' ? ' disabled' : ''}>${icon('spark', 11)}<span>${check === 'busy' ? 'Checking…' : 'Check with model'}</span></button>
        ${markBtn}
        ${_queueBtns(it)}
        <button type="button" class="memory-toolbar-btn" data-act="open-store" title="Open in ${esc(_label(it.store))} (o)">${icon('open', 11)}<span>Open</span></button>
      </div>
      ${it.unmarkable && !it.trusted ? `<p class="todo-hint">${esc(it.unmarkable)} Check it in the Skills editor instead.</p>` : ''}
      ${isChat && !it.trusted ? '<p class="todo-hint">Clearing the mark lets later turns in this chat start without the outside-content hold and treats what the chat read so far as your own. A turn whose context still carries an earlier outside result (its tool trail) asks first for that turn. Reading outside content again marks the chat again. You can undo this.</p>' : ''}
      ${check && check !== 'busy' ? `<div class="todo-field"><span class="todo-label">Model check (advice only${check.model ? `, ${esc(check.model)}` : ''})</span>
        ${check.error ? `<p class="todo-hint">${esc(check.error)}</p>` : `${check.summary ? `<p>${esc(check.summary)}</p>` : ''}${_findingsHtml(check.findings, { model: true })}`}</div>` : advice}
      <div class="todo-field"><span class="todo-label">Scan</span>${_findingsHtml(d.scan.findings)}</div>
      ${_usesHtml(d.uses)}
      ${_diffHtml(d.diff)}
      <div class="todo-field"><span class="todo-label">Text${d.scan.truncated ? ' (first part)' : ''}</span>
        ${String(d.scan.preview || '').trim() ? `<pre class="trust-preview">${_previewHtml(d.scan.preview)}</pre>` : '<p class="todo-hint">No text yet.</p>'}</div>
    </div>`;
}

async function _openItem(key, { fallback = null, focus = true } = {}) {
  const it = S.items.find(i => _key(i) === key) || S.newItems.find(i => _key(i) === key) || fallback;
  if (!it) return;
  const seq = ++_openSeq;
  _shownKey = key;
  _viewChanged();
  S.check = null;
  S.detail = null;
  const pane = $('#trust-detail');
  if (pane) { pane.hidden = false; renderLoading(pane, 'Loading…'); }
  $('.trust-layout')?.classList.add('has-detail');
  _detailEsc?.();
  let detail;
  try {
    detail = await _api(`/item?store=${encodeURIComponent(it.store)}&id=${encodeURIComponent(it.id)}`);
  } catch (e) {
    if (seq !== _openSeq) return;
    S.detail = null;
    if (pane) renderError(pane, { text: e.message });
    return;
  }
  if (seq !== _openSeq) return;
  S.detail = detail;
  const listed = S.items.find(i => _key(i) === _key(detail.item));
  if (listed && detail.risk && listed.fp === detail.item.fp) listed.risk = detail.risk;
  _renderDetail();
  _renderItems();
  if (focus) pane?.querySelector('.todo-detail-title')?.focus({ preventScroll: true });
  else _focusRow(key);
}

function _closeDetail() {
  _openSeq++;
  S.detail = null; S.check = null;
  _shownKey = null;
  _viewChanged();
  const pane = $('#trust-detail');
  if (pane) { pane.hidden = true; pane.innerHTML = ''; }
  $('.trust-layout')?.classList.remove('has-detail');
  _detailEsc?.();
  _renderItems();
}

async function _check() {
  if (!S.detail) return;
  const it = S.detail.item;
  const seq = _openSeq;
  S.check = 'busy';
  _renderDetail();
  let result;
  try {
    result = await _api('/check', { body: { store: it.store, id: it.id } });
  } catch (e) {
    result = { error: e.message, findings: [] };
  }
  if (seq !== _openSeq || !S.detail || _key(S.detail.item) !== _key(it)) return;
  S.check = result;
  const listed = S.items.find(i => _key(i) === _key(it));
  if (listed && !result.error) listed.advice = { clean: !(result.findings || []).length && !result.unreadable, summary: result.summary || '', n: (result.findings || []).length, model: result.model || '', at: new Date().toISOString() };
  _renderDetail();
  _renderList();
}


async function _openInStore(it) {
  if (!it) return;
  try {
    if (it.store === 'wiki') (await import('../ui/boot/lazyModules.js').then(L => L.loaded('library'))).openPage(it.path, it.id);
    else if (it.store === 'research' && String(it.id).startsWith('rp-')) (await import('../research/panel.js?v=20261027b9')).openProject(it.id);
    else if (it.store === 'document' || it.store === 'research') {
      const L = await import('../ui/boot/lazyModules.js');
      await L.loaded('document');
      await (await L.importRetry(new URL('../documents/library.js?v=20261027b9', import.meta.url).href)).openDocumentInLibrary(it.id);
    }
    else if (it.store === 'memory') await (await import('../memory/index.js')).openMemory(it.id);
    else if (it.store === 'entity') await (await import('../entities/index.js?v=20261027b9')).openEntity(it.id);
    else if (it.store === 'skill') await (await import('../skills/editor.js?v=20261027b9')).openSkillEditor({ name: it.id });
    else if (it.store === 'chat') await (await import('../chat/sessions.js')).selectSession(it.id);
    else if (it.store === 'workspace') await (await import('../workspace/files.js')).openWorkspace();
    else if (it.store === 'upload') window.open(`/api/upload/${encodeURIComponent(it.id)}`, '_blank', 'noopener');
    else if (it.store === 'gallery') await (await import('../ui/boot/lazyModules.js').then(L => L.loaded('gallery'))).openGalleryImage(it.id);
  } catch (e) {
    uiModule.showToast(`Could not open it: ${e.message || e}`, 4000);
  }
}

async function _openTurn(chat, msg) {
  if (!chat) return;
  try {
    const m = await import('../chat/sessions.js');
    const it = S.detail?.item;
    await m.selectSession(chat);
    _returnTo = it ? { store: it.store, id: it.id } : null;
    if (_win && _win.isOpen()) closeTrust();
    if (msg && !(await m.revealMessage(msg))) uiModule.showToast('That turn is no longer in the chat; opened the chat.', 4000);
  } catch (e) {
    uiModule.showToast(`Could not open it: ${e.message || e}`, 4000);
  }
}


const CHAT_NOTE = 'Clearing a chat\'s outside-content mark treats what it read so far as your own: later turns start without the hold, and "Allow for this chat" works again. A turn whose context still carries an earlier outside result asks first for that turn. Reading outside content again marks it again.';

function _confirmBody(text, items, { risky = true } = {}) {
  const body = document.createElement('div');
  const p = document.createElement('p');
  p.textContent = text;
  body.appendChild(p);
  const ul = document.createElement('ul');
  ul.className = 'entity-list trust-confirm-list';
  for (const it of items.slice(0, 50)) {
    const li = document.createElement('li');
    const why = risky && it.risk && it.risk.level && it.risk.level !== 'none' ? ` (scan: ${it.risk.why})` : '';
    li.textContent = `${_label(it.store)}: ${it.title}${why}`;
    ul.appendChild(li);
  }
  if (items.length > 50) { const li = document.createElement('li'); li.textContent = `…and ${items.length - 50} more`; ul.appendChild(li); }
  body.appendChild(ul);
  return body;
}

async function _confirm(items, { review = false } = {}) {
  const body = _confirmBody(items.length === 1
    ? 'You checked this text and found nothing harmful. Reading it will count as reading your own data. Any later change by someone other than you drops the mark.'
    : `These ${items.length} items will count as your own data. Any later change by someone other than you drops a mark.`, items);
  if (items.some(it => it.store === 'chat')) {
    const note = document.createElement('p');
    note.className = 'todo-hint';
    note.textContent = CHAT_NOTE;
    body.appendChild(note);
  }
  const buttons = [{ id: 'trust-confirm-cancel', label: 'Cancel', value: false }];
  if (review) buttons.push({ id: 'trust-confirm-review', label: 'Review first', value: 'review' });
  buttons.push({ id: 'trust-confirm-ok', label: items.length === 1 ? 'Mark trusted' : `Mark ${items.length} trusted`, value: true, kind: 'primary' });
  const dlg = smallDialog({
    id: 'trust-confirm', title: items.length === 1 ? 'Mark trusted?' : `Mark ${items.length} items trusted?`, body,
    icon: icon('check', 14), buttons, dismissValue: false, focus: '#trust-confirm-ok',
  });
  return dlg.done;
}

async function _mark(items, { review = false, onUndone = null } = {}) {
  if (!items.length) return false;
  const ok = await _confirm(items, { review });
  if (ok === 'review') { await reviewInTrust(items[0].store, items[0].id); return false; }
  if (!ok) return false;
  let res;
  try {
    res = await _postChunked('/mark', items.map(it => ({ store: it.store, id: it.id, fp: it.fp })));
  } catch (e) { uiModule.showToast(e.message, 4000); return false; }
  const ids = (res.marked || []).map(m => m.mark_id);
  const failed = res.failed || [];
  for (const it of items) { S.selected.delete(_key(it)); if (ids.length) S.reviewed.add(_key(it)); }
  const opened = S.detail && items.some(it => _key(it) === _key(S.detail.item));
  if (isTrustOpen()) {
    await _load();
    if (opened) await _reopenDetail();
  }
  _changed();
  if (ids.length) {
    const msg = ids.length === 1 ? (items[0].store === 'chat' && items.length === 1 ? 'Outside-content mark cleared' : 'Marked trusted')
      : `${ids.length} items marked trusted`;
    uiModule.undoToastFor(failed.length ? `${msg}; ${failed.length} not marked (${failed[0].error})` : msg, async () => {
        if (await _undo(ids) && typeof onUndone === 'function') { try { await onUndone(); } catch (_) { /* view gone */ } }
      }, { replay: _undoReplay(ids) });
  } else if (failed.length) {
    uiModule.showToast(failed[0].error, 5000);
  }
  return !!ids.length;
}

async function _reopenDetail() {
  const it = S.detail && S.detail.item;
  if (!it) return;
  const seq = _openSeq;
  try {
    const detail = await _api(`/item?store=${encodeURIComponent(it.store)}&id=${encodeURIComponent(it.id)}`);
    if (seq !== _openSeq) return;
    S.detail = detail;
    _renderDetail();
  } catch (_) { if (seq === _openSeq) _closeDetail(); }
}

async function _undo(markIds, { quiet = false } = {}) {
  const failed = [];
  try {
    for (let i = 0; i < markIds.length; i += MAX_PER_CALL) {
      const res = await _api('/undo', { body: { mark_ids: markIds.slice(i, i + MAX_PER_CALL) } });
      failed.push(...(res.failed || []));
    }
  } catch (e) { uiModule.showToast(e.message, 5000); return false; }
  if (isTrustOpen()) {
    await _load();
    await _reopenDetail();
  }
  _changed();
  if (!quiet) uiModule.showToast(failed.length ? `Undone, except ${failed.length}: ${failed[0].error}` : 'Undone', 3000);
  return true;
}

function _undoReplay(ids) {
  const list = (ids || []).filter(Boolean).map(String);
  return list.length ? { kind: 'trust-undo', args: { ids: list } } : undefined;
}
registerToastReplay('trust-undo', async (args) => {
  const ids = Array.isArray(args?.ids) ? args.ids.filter(x => typeof x === 'string' && x) : [];
  if (!ids.length) return null;
  return (await _undo(ids)) ? true : false;
});

function _changed() {
  _keys = null;
  window.dispatchEvent(new CustomEvent('outis:trust-changed'));
  window.dispatchEvent(new CustomEvent('outis:needs-you-refresh'));
}

// ── queue: keep untrusted / snooze / dismiss stale ──

const QUEUE_WORDS = { kept: 'Kept untrusted', snoozed: 'Snoozed for 7 days', dismissed: 'Dismissed' };

async function _queue(items, action) {
  if (!items.length) return;
  let res;
  try { res = await _postChunked('/queue', items.map(it => ({ store: it.store, id: it.id, fp: it.fp })), { action }); }
  catch (e) { uiModule.showToast(e.message, 4000); return; }
  const ids = (res.marked || []).map(m => m.mark_id);
  for (const it of items) { S.selected.delete(_key(it)); S.reviewed.add(_key(it)); }
  const next = _nextKey(items.map(_key));
  if (S.detail && items.some(it => _key(it) === _key(S.detail.item))) _closeDetail();
  await _load();
  _changed();
  if (next && action !== 'dismissed') _openItem(next, { focus: false });
  const n = items.length;
  uiModule.undoToastFor(`${QUEUE_WORDS[action]}${n === 1 ? '' : `: ${n} items`}. Still untrusted.`, () => { for (const it of items) S.reviewed.delete(_key(it)); _undo(ids); }, { replay: _undoReplay(ids) });
}

async function _dismissStale() {
  const stale = _openItems().filter(it => it.stale);
  if (!stale.length) return;
  const body = _confirmBody(`These ${stale.length} items look unused: chats with an old outside-content mark, or pages nothing links to that are older than 30 days. Dismissing takes them out of the queue; they stay untrusted and nothing is deleted.`, stale, { risky: false });
  const ok = await smallDialog({
    id: 'trust-stale', title: `Dismiss ${stale.length} stale item${stale.length === 1 ? '' : 's'}?`, body,
    buttons: [{ id: 'trust-stale-cancel', label: 'Cancel', value: false }, { id: 'trust-stale-ok', label: 'Dismiss', value: true, kind: 'primary' }],
    dismissValue: false, focus: '#trust-stale-ok',
  }).done;
  if (ok) await _queue(stale, 'dismissed');
}


async function _addRule(kind, value, items = []) {
  const body = _confirmBody(`Items ${_originWords(kind, value)} that the scan finds nothing in are marked trusted now and whenever Trust lists new ones. Each shows under "Trusted by rule" so you can spot-check it. Items with scan hits and chats stay in the queue. Remove the rule in Trust > Trust rules.`,
    items.filter(it => !_hits(it)), { risky: false });
  const ok = await smallDialog({
    id: 'trust-rule', title: 'Trust this source?', body, icon: icon('rule', 14),
    buttons: [{ id: 'trust-rule-cancel', label: 'Cancel', value: false }, { id: 'trust-rule-ok', label: 'Trust this source', value: true, kind: 'primary' }],
    dismissValue: false, focus: '#trust-rule-ok',
  }).done;
  if (!ok) return;
  let res;
  try { res = await _api('/rules', { body: { kind, value } }); } catch (e) { uiModule.showToast(e.message, 5000); return; }
  for (const m of res.marked || []) S.reviewed.add(`${m.store}:${m.id}`);
  await _load();
  _changed();
  const n = (res.marked || []).length;
  const undoIds = [res.rule.rule_id, ...(res.marked || []).flatMap(m => [m.mark_id, m.seen_id])];
  uiModule.undoToastFor(`Rule added: ${n} marked trusted${res.skipped ? `, ${res.skipped} with scan hits left to review` : ''}`, () => _undo(undoIds), { replay: _undoReplay(undoIds) });
}

async function _removeRule(btn) {
  const { mark: id, kind, value } = btn.dataset;
  if (!(await _undo([id], { quiet: true }))) return;
  uiModule.undoToastFor('Rule removed (items it trusted stay trusted)', async () => {
      try { await _api('/rules', { body: { kind, value } }); } catch (e) { uiModule.showToast(e.message, 4000); return; }
      await _load(); uiModule.showToast('Rule back', 2500);
    });
}


async function _startBatch(items) {
  if (!items.length) return;
  if (S.batch && S.batch.running) { uiModule.showToast('A model check is already running.', 3000); return; }
  let info = null;
  try { info = await _api(`/batch?n=${items.length}`); } catch (_) { info = null; }
  const budget = info && info.budget;
  const max = (info && info.max) || items.length;
  const n = Math.min(items.length, max);
  const p = document.createElement('div');
  p.innerHTML = `<p>${esc(`Send ${n} item${n === 1 ? '' : 's'} to the reviewer model (Settings > Roles, Approval reviewer) one at a time, in the background after chat turns.`)}</p>
    <p class="todo-hint">${esc(`Budget: up to ${n} calls, at most about ${budget ? Math.round(budget.max_tokens / 1000) : '?'}k tokens.${items.length > n ? ` Only the first ${n} are checked in one run.` : ''} Advice only: nothing is marked trusted. Cancel any time.`)}</p>`;
  const ok = await smallDialog({
    id: 'trust-batch-confirm', title: `Check ${n} item${n === 1 ? '' : 's'} with the model?`, body: p, icon: icon('spark', 14),
    buttons: [{ id: 'trust-batch-cancel', label: 'Cancel', value: false }, { id: 'trust-batch-ok', label: 'Start', value: true, kind: 'primary' }],
    dismissValue: false, focus: '#trust-batch-ok',
  }).done;
  if (!ok) return;
  try { S.batch = (await _api('/batch', { body: { items: items.slice(0, n).map(it => ({ store: it.store, id: it.id })) } })).batch; }
  catch (e) { uiModule.showToast(e.message, 5000); return; }
  _renderList();
  _syncBatchPoll();
}

function _stopBatchPoll() {
  if (_batchTimer) { clearTimeout(_batchTimer); _batchTimer = null; }
  if (_batchUnsub) { _batchUnsub(); _batchUnsub = null; }
}

function _syncBatchPoll() {
  if (!S.batch || !S.batch.running || !isTrustOpen()) { _stopBatchPoll(); return; }
  const first = !_batchUnsub;
  if (first) {
    _batchUnsub = liveSubscribe('status', (ping) => {
      if (ping.resync || (ping.what || []).includes('trust_check')) _readBatch();
    });
  }
  if (_batchTimer) clearTimeout(_batchTimer);
  _batchTimer = setTimeout(_readBatch, first ? BATCH_FIRST_READ_MS : liveConnected() ? BACKSTOP_MS : BATCH_FEED_DOWN_MS);
}

async function _readBatch() {
  if (_batchTimer) { clearTimeout(_batchTimer); _batchTimer = null; }
  if (!S.batch || !isTrustOpen()) { _stopBatchPoll(); return; }
  let b = null;
  try { b = (await _api('/batch')).batch; } catch (_) { b = S.batch; }
  const was = S.batch;
  S.batch = b;
  if (b && was && was.running && !b.running) { _stopBatchPoll(); await _load(); return; }
  if (b && was && b.done !== was.done) {
    try {
      const data = await _api('/items');
      const risk = new Map(S.items.filter(it => it.risk).map(it => [_key(it), it]));
      _applyItems(data);
      for (const it of S.items) { const old = risk.get(_key(it)); if (!it.risk && old && old.fp === it.fp) it.risk = old.risk; }
      for (const k of [...S.selected]) if (!S.items.some(it => _key(it) === k)) S.selected.delete(k);
      _setBadge(_openItems().length);
    } catch (_) { /* keep the list */ }
    _render();
    _syncBatchPoll();
    return;
  }
  _renderList();
  _syncBatchPoll();
}

async function _cancelBatch() {
  try { S.batch = (await _api('/batch/cancel', { body: {} })).batch; } catch (e) { uiModule.showToast(e.message, 4000); }
  _renderList();
}


/** `keyboard`: opened by Enter / Space, focus moves in. */
function _openMore(btn, keyboard = false) {
  const shown = _visible();
  const stale = _openItems().filter(it => it.stale).length;
  const r = btn.getBoundingClientRect();
  const menu = openContextMenu([
    { label: 'Group by origin', checked: S.group === 'origin', action: () => { _saveGroup('origin'); _renderItems(); } },
    { label: 'Group by store', checked: S.group === 'store', action: () => { _saveGroup('store'); _renderItems(); } },
    { label: 'No groups', checked: S.group === 'none', action: () => { _saveGroup('none'); _renderItems(); } },
    { separator: true },
    { label: `Check all shown with model (${shown.length})`, disabled: !shown.length || !!(S.batch && S.batch.running), action: () => _startBatch(shown) },
    { label: `Dismiss ${stale} stale item${stale === 1 ? '' : 's'}…`, disabled: !stale, action: () => _dismissStale() },
    { separator: true },
    { label: 'Trust settings', action: () => document.querySelector(`#${MODAL_ID} .tool-settings-gear`)?.click() },
  ], { x: r.right - 220, y: r.bottom + 4, returnFocus: btn, keyboard });
  if (menu && menu.offsetWidth && window.innerWidth > 640) menu.style.left = `${Math.max(8, r.right - menu.offsetWidth)}px`;
}


function _rowKeys() {
  return [...document.querySelectorAll(`#${MODAL_ID} #trust-items .trust-row[data-key]`)].map(r => r.dataset.key);
}

function _currentKey() {
  const row = document.activeElement?.closest?.('#trust-items .trust-row[data-key]');
  return row ? row.dataset.key : (S.detail ? _key(S.detail.item) : '');
}

function _nextKey(skip = []) {
  const keys = _rowKeys();
  const cur = skip[skip.length - 1] || _currentKey();
  const i = keys.indexOf(cur);
  return keys.slice(i + 1).find(k => !skip.includes(k)) || keys.slice(0, Math.max(0, i)).reverse().find(k => !skip.includes(k)) || '';
}

function _move(delta) {
  const keys = _rowKeys();
  if (!keys.length) return;
  const i = keys.indexOf(_currentKey());
  const next = keys[i < 0 ? 0 : clamp(i + delta, 0, keys.length - 1)];
  _openItem(next, { focus: false });
}

function _currentItem() {
  const k = _currentKey();
  return S.items.find(i => _key(i) === k) || (S.detail && _key(S.detail.item) === k ? S.detail.item : null);
}

function _onKey(e) {
  if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
  const t = e.target;
  if (t && (t.matches?.('input:not([type=checkbox]), textarea, select') || t.isContentEditable)) return;
  if (!_listView()) return;
  const k = e.key;
  if (k === 'j' || k === 'k') { e.preventDefault(); _move(k === 'j' ? 1 : -1); return; }
  const it = _currentItem();
  if (!it) return;
  if (k === 't' && !it.trusted && !it.unmarkable) { e.preventDefault(); _mark([{ ...it, fp: S.detail && _key(S.detail.item) === _key(it) ? S.detail.item.fp : it.fp }]); }
  else if (k === 'u' && !it.queue && !it.trusted) { e.preventDefault(); _queue([it], 'kept'); }
  else if (k === 'o') { e.preventDefault(); _openInStore(it); }
  else if (k === 'x') {
    e.preventDefault();
    const key = _key(it);
    if (S.selected.has(key)) S.selected.delete(key); else S.selected.add(key);
    const pick = $(`.trust-pick[data-pick="${CSS.escape(key)}"]`);
    if (pick) pick.checked = S.selected.has(key);
    _syncBulk();
  }
}


function _newRowHtml(it) {
  const k = _key(it);
  const editing = S.editing === it.id;
  const outside = !it.trusted;
  const name = it.text || it.title || it.id;
  const text = editing
    ? `<textarea class="todo-input trust-new-edit" data-edit="${esc(it.id)}" aria-label="Memory text">${esc(it.text)}</textarea>`
    : `<div class="todo-title">${esc(it.text || it.title)}</div>`;
  const acts = editing
    ? `<button type="button" class="memory-toolbar-btn trust-save-btn" data-act="new-save" data-id="${esc(it.id)}">Save</button>
       <button type="button" class="memory-toolbar-btn" data-act="new-cancel">Cancel</button>`
    : `${outside ? `<button type="button" class="memory-toolbar-btn" data-act="new-trust" data-key="${esc(k)}"${_for('Mark trusted', name)}>${icon('check', 11)}<span>Mark trusted</span></button>` : ''}
       <button type="button" class="memory-toolbar-btn" data-act="new-edit" data-id="${esc(it.id)}"${_for('Edit', name)}>Edit</button>
       <button type="button" class="memory-toolbar-btn" data-act="new-trash" data-id="${esc(it.id)}"${_for('Move to Trash', name)}>Move to Trash</button>
       <button type="button" class="memory-toolbar-btn" data-act="new-seen" data-id="${esc(it.id)}"${_for('Mark as read', name)}>Mark as read</button>`;
  return `<div class="todo-row trust-row trust-new-row" data-new="${esc(it.id)}" role="listitem">
    <span class="entity-row-icon" aria-hidden="true">${icon('memory', 14)}</span>
    <div class="todo-row-main">
      ${text}
      <div class="todo-meta">${seenMarkHtml(it)}<span class="todo-tag">${esc(it.kind || 'memory')}</span><span class="todo-tag trust-source-tag">${esc(it.source)}</span>${outside ? '<span class="todo-tag trust-kind">outside content</span>' : ''}${it.at ? `<span class="todo-meta-text">${esc(_ago(it.at))}</span>` : ''}</div>
      ${it.provenance ? `<div class="entity-row-summary">${esc(_prov(it))}</div>` : ''}
      ${editing ? '' : diffBlockHtml(it.seen_diff, { labels: { text: 'Text' } })}
      <div class="trust-new-actions">${acts}</div>
    </div>
  </div>`;
}

function _renderNew(box) {
  if (S.newMode === 'off') {
    renderEmpty(box, { icon: 'search', className: 'todos-empty', text: 'Checking new memories is off (Settings > Memory & Skills).' });
    return;
  }
  const n = S.newItems.length;
  const after = () => { _load(); _changed(); };
  const bar = newSinceBar('trust_new', { count: n, since: S.newSince, onMarkAll: after, onUndone: after,
    toast: 'Marked all new memories as read' });
  if (!n) {
    renderEmpty(box, { icon: 'search', className: 'todos-empty', text: 'No new or changed memories since you last looked.' });
    box.prepend(bar);
    return;
  }
  box.innerHTML = `<div class="todo-hint trust-new-hint" role="listitem">${S.newMode === 'outside' ? 'From outside content. ' : ''}Mark trusted, edit, move to Trash, or mark as read.</div>`
    + S.newItems.map(_newRowHtml).join('');
  box.prepend(bar);
}

/** One memory seen: leaves New until its text changes. */
async function _newSeen(id) {
  try { await seenApi.mark('trust_new', id); } catch (e) { uiModule.showToast(e.message, 4000); return; }
  await _load();
  _changed();
}

async function _newSave(id) {
  const ta = $(`textarea[data-edit="${CSS.escape(id)}"]`);
  const text = (ta?.value || '').trim();
  if (!text) { uiModule.showToast('A memory needs some text.', 3000); return; }
  const it = S.newItems.find(i => i.id === id);
  const form = new FormData();
  form.append('text', text);
  if (it?.kind) form.append('kind', it.kind);
  try {
    await apiJson(`/api/memory/${encodeURIComponent(id)}`, { method: 'PUT', form, fallback: 'Save failed' });
  } catch (e) { uiModule.showToast(e.message, 4000); return; }
  S.editing = '';
  await _load();
  _changed();
  uiModule.showToast('Saved as your memory', 3000);
}

async function _newTrash(id) {
  try {
    await apiJson(`/api/memory/${encodeURIComponent(id)}`, { method: 'DELETE', fallback: 'Delete failed' });
  } catch (e) { uiModule.showToast(e.message, 4000); return; }
  await _load();
  _changed();
  const trash = await import('../data/trash.js');
  trash.undoToast('Memory moved to Trash', 'memories', id, { onRestored: () => { _load(); _changed(); } });
}


/** Open Trust on one item. */
export async function reviewInTrust(store, id) {
  await openTrust({ focus: { store: String(store), id: String(id) } });
}

/**
 * Mark one item trusted from its own view, with Undo. Returns true when marked.
 * `fp` required: fingerprint of text the view showed, so unseen rewrites never get trusted.
 */
export async function markTrustedInPlace({ store, id, fp = '', title = '', onUndone = null } = {}) {
  if (!store || !id) return false;
  const ref = { store: String(store), id: String(id) };
  const review = { duration: 7000, action: 'Review', onAction: () => reviewInTrust(ref.store, ref.id),
    replay: { kind: 'open-trust', args: ref } };
  if (!fp) { uiModule.showToast('Open it in Trust to mark it: this view does not know which text it showed.', review); return false; }
  let item;
  try {
    const d = await _api(`/item?store=${encodeURIComponent(ref.store)}&id=${encodeURIComponent(ref.id)}`);
    if (d.item.trusted) { uiModule.showToast('Already trusted.', 3000); return false; }
    if (d.item.unmarkable) { uiModule.showToast(d.item.unmarkable, 5000); return false; }
    if (d.item.fp !== fp) {
      _changed();
      uiModule.showToast('It changed since this view showed it. Review the new text first.', review);
      return false;
    }
    item = { ...d.item, fp, risk: d.risk, title: d.item.title || title || ref.id };
  } catch (e) { uiModule.showToast(e.message, 4000); return false; }
  return _mark([item], { review: true, onUndone });
}

let _keys = null;
const KEYS_TTL_MS = 30000;

async function _untrustedKeys() {
  if (_keys && Date.now() - _keys.at < KEYS_TTL_MS) return _keys.set;
  const pending = _keys?.pending;
  if (pending) return pending;
  const p = _api('/keys').then(d => new Map((d.keys || []).map(k => [k, (d.fps || {})[k] || '']))).catch(() => new Map());
  _keys = { ...(_keys || { at: 0, set: new Map() }), pending: p };
  const set = await p;
  _keys = { at: Date.now(), set };
  return set;
}

/**
 * Add "outside content · Review · Mark trusted" line to untrusted rows.
 * opts: idKey (dataset key, default 'id'), host (selector in row).
 */
export async function decorateUntrusted(root, store, rowSelector, opts = {}) {
  if (!root) return;
  const { idKey = 'id', host: hostSelector = '' } = opts;
  const keys = await _untrustedKeys();
  for (const row of root.querySelectorAll(rowSelector)) {
    const id = row.dataset[idKey];
    const host = (hostSelector && row.querySelector(hostSelector)) || row;
    host.querySelector(':scope > .trust-inplace')?.remove();
    if (!id || !keys.has(`${store}:${id}`)) continue;
    host.appendChild(_inplaceLine(store, id, keys.get(`${store}:${id}`)));
  }
}

function _inplaceLine(store, id, fp, kind = 'outside content') {
  const line = document.createElement('span');
  line.className = 'trust-inplace';
  const data = `data-trust-store="${esc(store)}" data-trust-id="${esc(id)}" data-trust-fp="${esc(fp || '')}"`;
  line.innerHTML = `<span class="trust-kind" title="Outside content, not trusted yet">${kind}</span>
    <button type="button" class="trust-link" data-trust-act="review" ${data}>Review</button>
    <button type="button" class="trust-link" data-trust-act="mark" ${data}>Mark trusted</button>`;
  line.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-trust-act]');
    if (!b) return;
    e.stopPropagation();
    e.preventDefault();
    runInPlace(b);
  });
  line.addEventListener('dblclick', e => e.stopPropagation());
  return line;
}

const _chips = new Map();

/** Header chip for one item while untrusted; `stores` = stores id may sit under. */
export async function decorateItemChip(host, stores, id) {
  if (!host) return;
  _chips.set(host, { stores, id });
  const keys = await _untrustedKeys();
  if (_chips.get(host)?.id !== id) return;
  host.querySelector(':scope > .trust-inplace')?.remove();
  const store = id && stores.find(s => keys.has(`${s}:${id}`));
  if (store) host.appendChild(_inplaceLine(store, id, keys.get(`${store}:${id}`), 'outside'));
}

function _redrawChips() {
  for (const [host, { stores, id }] of _chips) {
    if (!host.isConnected) _chips.delete(host);
    else decorateItemChip(host, stores, id);
  }
}


function _setBadge(count) {
  setWindowBadge('trust', _badgeOn && count ? { count, title: `${count} to review` } : null, 'trust');
}

let _badgeTimer = null;
let _badgePoll = null;
let _badgeStop = null;
let _badgeAt = 0;

function _queueBadge() {
  if (!_badgeOn) return;
  clearTimeout(_badgeTimer);
  _badgeTimer = setTimeout(() => { _badgeTimer = null; refreshBadge(); }, 400);
}

function _syncBadgePoll() {
  if (_badgeOn && !_badgePoll) {
    _badgeStop = liveWatch(BADGE_AREAS, () => refreshBadge(), { ms: BADGE_PING_MS });
    _badgePoll = setInterval(() => {
      if (document.visibilityState === 'hidden') return;
      if (Date.now() - _badgeAt >= (liveConnected() ? BADGE_BACKSTOP_MS : BADGE_FEED_DOWN_MS)) refreshBadge();
    }, BADGE_FEED_DOWN_MS);
  } else if (!_badgeOn && _badgePoll) {
    clearInterval(_badgePoll); _badgePoll = null;
    if (_badgeStop) { _badgeStop(); _badgeStop = null; }
  }
}

export async function refreshBadge() {
  _syncBadgePoll();
  if (!_badgeOn) { _setBadge(0); return; }
  _badgeAt = Date.now();
  try {
    const res = await fetch(`${API}/count`, { credentials: 'same-origin' });
    if (!res.ok) return;
    const data = await res.json();
    _setBadge(Number(data.count) || 0);
  } catch (_) { /* offline: keep the last count */ }
}

async function _readPref(url, dflt) {
  try {
    const res = await fetch(url, { credentials: 'same-origin' });
    if (!res.ok) return dflt;
    const data = await res.json();
    return data && typeof data.value === 'boolean' ? data.value : dflt;
  } catch (_) { return dflt; }
}

async function _writePref(url, value) {
  await apiJson(url, { method: 'PUT', body: { value }, fallback: 'Not saved' });
}

async function _loadBadgePref() {
  if (window.__outisSignedOut) return;
  _badgeOn = await _readPref(BADGE_PREF, false);
  refreshBadge();
}

/** Settings > Security > Trust: "Count on the stripe". */
export async function getBadgePref() { return _readPref(BADGE_PREF, false); }
export async function setBadgePref(on) {
  _badgeOn = !!on;
  await _writePref(BADGE_PREF, _badgeOn);
  _syncBadgePoll();
  refreshBadge();
}


function _act(t, modal) {
  const act = t.dataset.act;
  const it = S.detail && S.detail.item;
  switch (act) {
    case 'unmark': _undo([t.dataset.mark]); return true;
    case 'upload-untrust': _untrustUpload(t.dataset.id, t.dataset.fp || ''); return true;
    case 'unqueue': _undo([t.dataset.mark]); return true;
    case 'auto-undo': _autoUndo(t.dataset.mark); return true;
    case 'triage-run': _triageRun(); return true;
    case 'row-keep': case 'row-trust': case 'row-delete': {
      const row = S.items.find(i => _key(i) === t.dataset.key);
      if (!row) return true;
      if (act === 'row-keep') _queue([row], 'kept');
      else if (act === 'row-trust') _mark([row]);
      else _deleteItem(row);
      return true;
    }
    case 'close': _userStep(_closeDetail); return true;
    case 'check': _check(); return true;
    case 'mark':
      if (it) { const listed = S.items.find(i => _key(i) === _key(it)) || it; _mark([{ ...listed, fp: it.fp, risk: S.detail.risk }]); }
      return true;
    case 'keep': if (it) _queue([{ ...it }], 'kept'); return true;
    case 'snooze': if (it) _queue([{ ...it }], 'snoozed'); return true;
    case 'open-store': if (it) _openInStore(it); return true;
    case 'open-chat': _openTurn(t.dataset.chat, t.dataset.msg || ''); return true;
    case 'open-page': import('../ui/boot/lazyModules.js').then(L => L.lazyOpen(() => L.loaded('library'), m => m.openPage(t.dataset.path, t.dataset.id), 'the page')); return true;
    case 'item-rule': if (it) _addRule(it.origin_kind, it.origin, S.items.filter(i => i.origin_kind === it.origin_kind && i.origin === it.origin && !_queued(i))); return true;
    case 'group-toggle': {
      const key = t.dataset.group;
      const g = _groups(_visible()).find(x => x.key === key);
      S.expanded.set(key, !(g ? _groupOpen(g) : S.expanded.get(key)));
      _renderItems();
      modal.querySelector(`.trust-group-toggle[data-group="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
      return true;
    }
    case 'group-mark': _mark(_groupItems(t.dataset.group)); return true;
    case 'group-check': _startBatch(_groupItems(t.dataset.group)); return true;
    case 'group-rule': {
      const items = _groupItems(t.dataset.group);
      if (items.length) _addRule(items[0].origin_kind, items[0].origin, items);
      return true;
    }
    case 'batch-cancel': _cancelBatch(); return true;
    case 'batch-hide': S.batchHidden = S.batch ? S.batch.id : ''; _renderList(); return true;
    case 'show-clean': S.batchHidden = S.batch ? S.batch.id : ''; S.chips.add('clean'); S.view = 'all'; _render(); _userStep(_viewChanged); return true;
    case 'mark-clean': _mark(_visible()); return true;
    case 'rule-remove': _removeRule(t); return true;
    case 'byrule-ok': _undo([t.dataset.seen], { quiet: true }); return true;
    case 'byrule-all-ok': _undo(S.byRule.map(b => b.seen_id), { quiet: true }); return true;
    case 'byrule-untrust': _undo([t.dataset.mark, t.dataset.seen]); return true;
    case 'byrule-open': _openInStore({ store: t.dataset.store, id: t.dataset.id, path: '' }); return true;
    case 'new-seen': _newSeen(t.dataset.id); return true;
    case 'new-trash': _newTrash(t.dataset.id); return true;
    case 'new-edit':
      S.editing = t.dataset.id; _renderItems();
      $(`textarea[data-edit="${CSS.escape(t.dataset.id)}"]`)?.focus();
      return true;
    case 'new-cancel': S.editing = ''; _renderItems(); return true;
    case 'new-save': _newSave(t.dataset.id); return true;
    case 'new-trust': {
      const n = S.newItems.find(i => _key(i) === t.dataset.key);
      if (n) _mark([n]);
      return true;
    }
    default: return false;
  }
}

function _wire(modal) {
  fitTabRow(modal.querySelector('.todos-nav'), { items: '.todos-nav-item', moreClass: 'todos-nav-item', label: 'More views' });
  fitTabRow(modal.querySelector('#trust-chips'), { items: '.memory-cat-chip', moreClass: 'memory-cat-chip', label: 'More filters' });
  modal.addEventListener('click', async (e) => {
    const t = e.target.closest('button, .trust-row[data-key], input');
    if (!t || !modal.contains(t)) return;
    if (t.matches('.todos-nav-item')) {
      S.view = t.dataset.view;
      _userStep(_closeDetail);
      _render();
      modal.querySelector(`.todos-nav-item[data-view="${CSS.escape(S.view)}"]`)?.focus({ preventScroll: true });
      return;
    }
    if (t.id === 'trust-more-btn') { _openMore(t, e.detail === 0); return; }
    if (t.dataset.chip) {
      const c = t.dataset.chip;
      if (S.chips.has(c)) S.chips.delete(c);
      else { S.chips.add(c); if (c === 'recent') S.chips.delete('old'); if (c === 'old') S.chips.delete('recent'); }
      _renderList();
      modal.querySelector(`[data-chip="${c}"]`)?.focus({ preventScroll: true });
      return;
    }
    const chosen = () => _visible().filter(it => S.selected.has(_key(it)));
    if (t.id === 'trust-mark-selected') { _mark(chosen()); return; }
    if (t.id === 'trust-keep-selected') { _queue(chosen(), 'kept'); return; }
    if (t.id === 'trust-check-selected') { _startBatch(chosen()); return; }
    if (t.dataset.act && _act(t, modal)) return;
    if (t.matches('.trust-pick') || t.id === 'trust-select-all' || t.matches('input')) return;
    const row = t.closest('.trust-row[data-key]');
    if (row) _userStep(() => _openItem(row.dataset.key));
  });
  modal.addEventListener('change', (e) => {
    const t = e.target;
    if (t.matches('.trust-pick')) {
      if (t.checked) S.selected.add(t.dataset.pick); else S.selected.delete(t.dataset.pick);
      _syncBulk();
    } else if (t.id === 'trust-select-all') {
      for (const it of _visible()) { if (t.checked) S.selected.add(_key(it)); else S.selected.delete(_key(it)); }
      _renderItems();
      _syncBulk();
    }
  });
  modal.addEventListener('input', (e) => {
    if (e.target.id === 'trust-search') { S.search = e.target.value; _renderList(); }
  });
  modal.addEventListener('keydown', _onKey);
}

registerOpener('trust', ({ toggle } = {}) => { if (toggle && isTrustOpen()) closeTrust(); else openTrust(); });

export function runInPlace(b) {
  const { trustAct: act, trustStore: store, trustId: id, trustFp: fp = '', trustTitle: title = '' } = b?.dataset || {};
  if (!store || !id) return false;
  if (act === 'review') reviewInTrust(store, id);
  else if (act === 'mark') markTrustedInPlace({ store, id, fp, title });
  else return false;
  return true;
}

function _onInPlace(e) {
  const b = e.target.closest?.('[data-trust-act]');
  if (!b || b.closest(`#${MODAL_ID}`)) return;
  if (b.dataset.trustStore && b.dataset.trustId) { e.preventDefault(); runInPlace(b); }
}

if (typeof document !== 'undefined') {
  const start = () => { _loadBadgePref(); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
  document.addEventListener('click', _onInPlace);
  window.addEventListener('outis:open-trust', (e) => {
    const d = e?.detail || {};
    if (d.store && d.id) reviewInTrust(d.store, d.id);
    else openTrust(d.view ? { view: d.view } : {});
  });
  for (const ev of ['outis:needs-you-refresh', 'outis:trust-changed', 'outis:skills-changed',
    'outis:entities-changed', 'outis:project-file-saved', 'focus']) window.addEventListener(ev, _queueBadge);
  window.addEventListener('outis:trust-changed', _redrawChips);
  liveWindow('trust', 'trust', () => { if (_win && _win.isOpen()) _load(); }, { root: MODAL_ID });
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') _queueBadge(); });
}

export default { openTrust, closeTrust, isTrustOpen, refreshBadge, reviewInTrust, markTrustedInPlace, runInPlace, decorateUntrusted, decorateItemChip };
