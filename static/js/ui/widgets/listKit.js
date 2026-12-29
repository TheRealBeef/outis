import { createSelectMode } from './selectMode.js';
import { sortPicker } from './sortPicker.js';
import { fitToolbar, fitTabRow, EMPTY_ICONS } from './libraryChrome.js';
import { renderLoading, renderError, emptyState } from './panelStates.js';
import { patchRows, forgetRows } from './rowPatch.js';
import { registerContextMenu, openContextMenu } from './contextMenu.js';
import { orderActionMenuItems } from './actionMenuOrder.js';
import { registerEscapeLayer } from '../window/escMenuStack.js';
import { registerView, pushView, replaceView } from '../window/viewHistory.js';
import Storage from '../boot/storage.js';
import { scopedKey } from '../boot/userScope.js';
import { icon } from './icons.js';
import { esc } from './escape.js';
import { fmtWhen } from './fmtTime.js';
import { debounce } from './timing.js';
import { createDetail, tabRegistry } from './listKitDetail.js';
import { isAdapter, filterNew, newCount } from './listKitNew.js';

export const LIST_KIT_SEARCH_DEBOUNCE_MS = 150;
export const LIST_KIT_SERVER_SEARCH_DEBOUNCE_MS = 250;
export const LIST_KIT_PAGE_SIZE = 50;
export const LIST_KIT_FIRST_CHUNK = 40;
export const LIST_KIT_CHUNK = 80;
export const LIST_KIT_MATCH_MAX = 200;

export const VIEW_STORE_BASE = 'outis-list-view';
const VIEW_FIELDS = ['filter', 'sort', 'nav', 'tab'];
const NEW_CHIP = '__new';

// ── pure parts (node-tested) ────────────────────────────────────

/** Remembered views `{<key>: {filter, sort, nav, tab, collapsed}}`; junk dropped. */
export function parseViewStore(raw) {
  const out = {};
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return out;
  for (const [key, v] of Object.entries(raw)) {
    if (!key || !v || typeof v !== 'object' || Array.isArray(v)) continue;
    const view = {};
    for (const f of VIEW_FIELDS) if (typeof v[f] === 'string' && v[f]) view[f] = v[f];
    if (Array.isArray(v.collapsed)) view.collapsed = v.collapsed.filter(x => typeof x === 'string' && x);
    if (Object.keys(view).length) out[key] = view;
  }
  return out;
}

const _storeKey = () => scopedKey(VIEW_STORE_BASE);

/** Remembered view of list `key` ({} when none / storage off). */
export function readView(key, store = Storage) {
  try { return parseViewStore(store.getJSON(_storeKey(), {}))[key] || {}; } catch (_) { return {}; }
}

/** Merge `patch` into list `key`'s view; null / '' drops a field. Returns the stored view. */
export function writeView(key, patch, store = Storage) {
  try {
    const all = parseViewStore(store.getJSON(_storeKey(), {}));
    const view = { ...(all[key] || {}) };
    for (const [f, v] of Object.entries(patch || {})) {
      if (!VIEW_FIELDS.includes(f) && f !== 'collapsed') continue;  // search text never stored
      if (v == null || v === '' || (Array.isArray(v) && !v.length)) delete view[f];
      else view[f] = v;
    }
    if (Object.keys(view).length) all[key] = view; else delete all[key];
    store.setJSON(_storeKey(), all);
    return parseViewStore(all)[key] || {};
  } catch (_) { return {}; }
}

/** Stale-reply guard: begin() aborts the previous load; isCurrent(seq) false = drop the reply. */
export function createLoadGate() {
  let seq = 0;
  let ctl = null;
  return {
    begin() {
      ctl?.abort();
      ctl = typeof AbortController !== 'undefined' ? new AbortController() : null;
      seq += 1;
      return { seq, signal: ctl?.signal };
    },
    isCurrent: n => n === seq,
    abort() { ctl?.abort(); ctl = null; seq += 1; },
  };
}

/** Client search: every word of `q` in `text(item)` (case-insensitive). */
export function matchItems(items, q, text) {
  const words = String(q || '').toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return (items || []).slice();
  return (items || []).filter((it) => {
    let t = '';
    try { t = String(text(it) || '').toLowerCase(); } catch (_) { t = ''; }
    return words.every(w => t.includes(w));
  });
}

function _defaultText(item) {
  if (item == null) return '';
  if (typeof item !== 'object') return String(item);
  return Object.values(item).filter(v => typeof v === 'string' || typeof v === 'number').join(' ');
}

/** Rows interleaved with group heads: [{head: {key, label, count, total, data}} | {item}]; `total` / `data`:
 *  the group's own `count` (whole group, not just the drawn rows) and payload for `groupExtra`. */
export function groupRuns(items, group) {
  if (typeof group !== 'function') return (items || []).map(item => ({ item }));
  const out = [];
  let cur = null;
  for (const item of items || []) {
    let g = null;
    try { g = group(item); } catch (_) { g = null; }
    const key = g ? String(g.key ?? g.label ?? '') : '';
    if (!cur || cur.key !== key) {
      cur = { key, label: g?.label ?? key, count: 0, total: g?.count ?? null, data: g?.data ?? null };
      if (g) out.push({ head: cur });
    }
    cur.count += 1;
    out.push({ item, group: key });
  }
  return out;
}

/** "N new since 14:05" (other days "since 12 Nov, 14:05"; no time when `since` is missing). */
export function newLineText(count, since, fmt = fmtWhen) {
  const t = since ? fmt(since) : '';
  return `${count} new${t ? ` since ${t}` : ''}`;
}

const _kits = new Map();
const _pendingFilter = new Map();
export const NEW_FILTER = 'new';
function _onListFilter(e) {
  const list = e?.detail?.list;
  const filter = e?.detail?.filter;
  if (!list || !filter) return;
  const kit = _kits.get(list);
  if (kit) kit.applyFilter(filter); else _pendingFilter.set(list, filter);
}
if (typeof window !== 'undefined' && !window.__lkListFilter) {
  window.__lkListFilter = true;
  window.addEventListener('outis:list-filter', _onListFilter);
}

// ── kit ─────────────────────────────────────────────────────────

const ICON = (name, size = 12) => icon(name, { size });
// Children of `el` made like `next`'s, equal nodes kept (a pressed node stays: Chromium drops the click
// otherwise).
const _sameAttrs = (a, b) => a.attributes.length === b.attributes.length
  && [...a.attributes].every(x => b.getAttribute(x.name) === x.value);
function _patchKids(el, next) {
  const want = [...next.childNodes];
  want.forEach((n, i) => {
    const have = el.childNodes[i];
    if (!have) el.appendChild(n);
    else if (have.nodeName !== n.nodeName) have.replaceWith(n);
    else if (n.nodeType !== 1) { if (have.textContent !== n.textContent) have.textContent = n.textContent; }
    else if (have.outerHTML === n.outerHTML) { /* keep */ }
    else if (_sameAttrs(have, n)) _patchKids(have, n);
    else have.replaceWith(n);
  });
  while (el.childNodes.length > want.length) el.lastChild.remove();
}
const _nounOf = (spec, n) => {
  const [one, many] = Array.isArray(spec.noun) ? spec.noun : [spec.noun || 'item', `${spec.noun || 'item'}s`];
  return n === 1 ? one : many;
};
const _isInteractive = el => !!el?.closest?.('a[href],button,input,select,textarea,label,[contenteditable="true"],[data-lk-skip]');

/**
 * Bar chip strip takes its own row (class lk-chips-row) when the space beside the bar's other
 * controls can't hold three chips and its "More filters": chips give way, verbs and More stay.
 */
function _chipsRowFit(bar, chipsEl, fit) {
  const seen = new WeakMap();
  const width = (el) => {
    const w = el && el.getClientRects().length ? el.getBoundingClientRect().width : 0;
    if (w) seen.set(el, w);
    return w || seen.get(el) || 0;
  };
  const px = v => parseFloat(v) || 0;
  const decide = () => {
    if (!bar.isConnected || !bar.clientWidth) return;
    const chips = [...chipsEl.querySelectorAll(':scope > .lk-chip')];
    const on = bar.classList.contains('lk-chips-row');
    if (chipsEl.hidden || !chips.length || getComputedStyle(chipsEl).display === 'none') { if (on) bar.classList.remove('lk-chips-row'); return; }
    const cs = getComputedStyle(bar);
    const gap = px(cs.columnGap);
    const chipGap = px(getComputedStyle(chipsEl).columnGap);
    const widths = chips.map(width);
    const first = widths[0] || 0;
    const fallback = first || px(cs.getPropertyValue('--control-h')) * 2;
    const active = chips.findIndex((c, i) => i > 0 && c.classList.contains('active'));
    const pick = [...new Set([0, active > 0 ? active : 1, active > 1 ? 1 : 2])].filter(i => i < chips.length);
    const shownW = pick.reduce((a, i) => a + (widths[i] || fallback), 0);
    const more = width(chipsEl._tabFit?.more) || fallback;
    const all = widths.every(Boolean) ? widths.reduce((a, b) => a + b, 0) + chipGap * (chips.length - 1) : Infinity;
    const need = Math.min(all, shownW + more + chipGap * pick.length);
    let used = 0;
    let n = 0;
    for (const el of bar.children) {
      if (el === chipsEl || !el.getClientRects().length) continue;
      let w = el.getBoundingClientRect().width;
      if (el.classList.contains('lk-search')) w = Math.min(w, px(getComputedStyle(el).flexBasis) || w);
      used += w;
      n += 1;
    }
    const room = bar.clientWidth - px(cs.paddingLeft) - px(cs.paddingRight) - used - gap * n;
    const want = room < need;
    if (want === on) return;
    bar.classList.toggle('lk-chips-row', want);
    fit?.layout();
    chipsEl._tabFit?.layout(true);
  };
  let queued = false;
  const schedule = () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; decide(); });
  };
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(schedule).observe(bar);
  return { schedule, decide };
}

/**
 * createListKit(host, spec) -> kit.
 */
export function createListKit(host, spec = {}) {
  if (!host) throw new Error('createListKit needs a host');
  if (!spec.key) throw new Error('createListKit needs spec.key');
  const key = spec.key;
  const ids = spec.ids || {};
  const cls = spec.classes || {};
  const idOf = item => String(spec.id ? spec.id(item) : item?.id);
  const rowsMode = spec.rows || 'list';
  const layout = spec.layout || 'split';
  const searchOpt = spec.search === false ? null : (spec.search || {});
  const serverSearch = !!searchOpt?.server;
  const textOf = searchOpt?.text || _defaultText;
  const chunk = spec.pageSize ? null : (spec.chunk === false ? null : {
    first: spec.chunk?.first || LIST_KIT_FIRST_CHUNK, step: spec.chunk?.step || LIST_KIT_CHUNK,
    className: spec.chunk?.className || '' });
  const histKey = spec.history ? (typeof spec.history === 'string' ? spec.history : key) : null;
  const remembered = readView(key);

  let navList = Array.isArray(spec.nav) ? spec.nav.slice() : [];
  let chipList = Array.isArray(spec.chips) ? spec.chips.slice() : [];
  const sortOpts = spec.sort?.options || [];
  const pickValid = (want, list, field = 'key') => (want && list.some(x => x[field] === want) ? want : null);

  const state = {
    nav: pickValid(remembered.nav, navList) || spec.navValue || navList.find(n => !n.tail)?.key || null,
    filter: pickValid(remembered.filter, chipList) || spec.filter || chipList[0]?.key || null,
    sort: pickValid(remembered.sort, sortOpts, 'value') || spec.sort?.value || sortOpts[0]?.value || null,
    q: '',
    openId: null,
    tab: remembered.tab || spec.detail?.defaultTab || null,
    onlyNew: false,
  };
  const collapsed = new Set(remembered.collapsed || []);
  let items = [];
  let total = 0;
  let hasMore = false;
  let loaded = false;
  let loading = false;
  let failed = null;
  let shown = chunk ? chunk.first : Infinity;
  let marks = {};
  let newMeta = { since: null, count: 0 };
  let destroyed = false;
  const gate = createLoadGate();
  const offs = [];

  const root = document.createElement('div');
  root.className = `lk ${cls.root || ''}`.trim();
  root.dataset.listKey = key;
  root.dataset.layout = layout;
  root.dataset.rows = rowsMode;
  const idAttr = k => (ids[k] ? ` id="${esc(ids[k])}"` : '');
  root.innerHTML = `<div class="lk-grid">
    <nav class="lk-nav" aria-label="${esc(spec.navLabel || 'Views')}" hidden></nav>
    <section class="lk-main">
      <div class="lk-head">
        <h3 class="lk-title"${idAttr('title')}></h3>
        <span class="lk-count memory-count"${idAttr('count')}></span>
        <span class="lk-new-line" hidden><span class="lk-new-text"></span><span aria-hidden="true"> · </span><button type="button" class="lk-link lk-mark-seen">Mark all read</button></span>
        <span class="lk-head-tail"></span>
      </div>
      <div class="lk-bar ${cls.bar || ''}"${idAttr('bar')}></div>
      <div class="lk-filters" role="group" aria-label="${esc(spec.filtersLabel || 'Filters')}"></div>
      <div class="lk-select-bar memory-bulk-bar hidden ${cls.selectBar || ''}"${idAttr('selectBar')}>
        <label class="memory-bulk-check-all"><input type="checkbox" class="lk-select-all"${idAttr('selectAll')}> All</label>
        <span class="lk-select-count"${idAttr('selectCount')}>0 selected</span>
        <button type="button" class="lk-link lk-select-matching" hidden>Select all matching</button>
        <span class="lk-select-actions"></span>
        <button type="button" class="memory-toolbar-btn lk-select-cancel" id="${esc(ids.cancel || `${key}-lk-bulk-cancel`)}" title="Cancel (Esc)" aria-label="Cancel selection">${ICON('x', 11)}</button>
      </div>
      <div class="lk-banner" hidden></div>
      <div class="lk-slot"></div>
      <div class="lk-list ${cls.list || ''}" role="list" aria-label="${esc(spec.listLabel || _nounOf(spec, 2))}"${idAttr('list')}></div>
      <div class="lk-view" hidden></div>
    </section>
    <aside class="lk-detail"${idAttr('detail')} hidden aria-label="${esc(spec.detailLabel || 'Details')}"></aside></div>`;
  host.appendChild(root);
  const q = s => root.querySelector(s);
  const navEl = q('.lk-nav');
  const mainEl = q('.lk-main');
  const titleEl = q('.lk-title');
  const countEl = q('.lk-count');
  const newLine = q('.lk-new-line');
  const headTail = q('.lk-head-tail');
  const bar = q('.lk-bar');
  const filtersEl = q('.lk-filters');
  const selBar = q('.lk-select-bar');
  const banner = q('.lk-banner');
  const slot = q('.lk-slot');
  const list = q('.lk-list');
  const viewEl = q('.lk-view');
  const detailEl = q('.lk-detail');

  let title = spec.title || '';
  const primary = (spec.actions || []).find(a => a.primary && _actionOn(a));
  function _actionOn(a) { try { return typeof a.when !== 'function' || !!a.when(); } catch (_) { return false; } }
  if (primary) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'btn btn-primary btn-sm lk-primary';
    if (primary.id) b.id = primary.id;
    b.dataset.action = primary.key;
    b.innerHTML = `${ICON(primary.icon || 'plus', 13)}<span>${esc(primary.label)}</span>`;
    if (primary.title) b.title = primary.title;
    b.addEventListener('click', e => primary.run?.(e, kit));
    const ways = Array.isArray(primary.menu) ? primary.menu.filter(_actionOn) : [];
    if (ways.length) {
      const box = document.createElement('span');
      box.className = 'lk-primary-split';
      box.setAttribute('role', 'group');
      box.setAttribute('aria-label', primary.label);
      const more = document.createElement('button');
      more.type = 'button';
      more.className = 'btn btn-primary btn-sm lk-primary-more';
      more.setAttribute('aria-haspopup', 'menu');
      more.setAttribute('aria-label', `More ways: ${primary.label}`);
      more.title = 'More ways';
      more.innerHTML = ICON('chevron-down', 12);
      more.addEventListener('click', (e) => {
        e.stopPropagation();
        const r = more.getBoundingClientRect();
        openContextMenu(ways.map(w => ({ label: w.label, icon: w.icon ? ICON(w.icon, 14) : undefined, title: w.title,
          action: () => w.run?.(e, kit) })), { x: r.left, y: r.bottom, keyboard: e.detail === 0, returnFocus: more, ignore: more });
      });
      box.append(b, more);
      headTail.appendChild(box);
    } else headTail.appendChild(b);
  }

  let searchInput = null;
  if (searchOpt) {
    const label = document.createElement('label');
    label.className = 'todos-search lk-search';
    label.dataset.libKeep = '';
    label.innerHTML = `${ICON('search', 12)}<input type="search" autocomplete="off" data-no-draft${idAttr('search')}
      placeholder="${esc(searchOpt.placeholder || 'Search')}" aria-label="${esc(searchOpt.label || `Search ${_nounOf(spec, 2)}`)}">`;
    bar.appendChild(label);
    searchInput = label.querySelector('input');
  }
  const chipsEl = document.createElement('div');
  chipsEl.className = 'lk-chips';
  chipsEl.dataset.libKeep = '';
  chipsEl.setAttribute('role', 'group');
  chipsEl.setAttribute('aria-label', spec.chipsLabel || 'Filters');
  bar.appendChild(chipsEl);
  let pickSelect = null;
  if (spec.pick) {
    const wrap = document.createElement('div');
    wrap.className = 'memory-sort-picker lk-pick';
    wrap.dataset.libKeep = '';
    pickSelect = document.createElement('select');
    pickSelect.setAttribute('aria-label', spec.pick.title || spec.pick.label);
    wrap.appendChild(pickSelect);
    bar.appendChild(wrap);
    sortPicker(pickSelect, { icon: () => ICON(spec.pick.icon || 'list-filter', 13), search: spec.pick.search || '', foot: spec.pick.foot || null });
    pickSelect.addEventListener('change', () => setFilter(pickSelect.value || chipList[0]?.key));
  }
  function drawPick() {
    if (!pickSelect) return;
    const picks = chipList.filter(c => c.pick);
    const html = `<option value="">${esc(spec.pick.label)}</option>`
      + picks.map(c => `<option value="${esc(c.key)}"${c.count != null && c.count !== '' ? ` data-count="${esc(c.count)}"` : ''}>${esc(c.label)}</option>`).join('');
    if (pickSelect._html !== html) { pickSelect._html = html; pickSelect.innerHTML = html; }
    pickSelect.value = picks.some(c => c.key === state.filter) ? state.filter : '';
    pickSelect._sortPicker?.rebuild();
    const box = pickSelect.closest('.lk-pick');
    box.hidden = !picks.length;
    box.classList.toggle('active', !!pickSelect.value);
  }
  let sortSelect = null;
  if (sortOpts.length) {
    const wrap = document.createElement('div');
    wrap.className = 'memory-sort-picker lk-sort';
    wrap.dataset.libKeep = '';
    sortSelect = document.createElement('select');
    sortSelect.className = 'lk-sort-select';
    if (ids.sort) sortSelect.id = ids.sort;
    sortSelect.setAttribute('aria-label', spec.sort.label || 'Sort');
    sortSelect.innerHTML = sortOpts.map(o => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join('');
    if (state.sort) sortSelect.value = state.sort;
    wrap.appendChild(sortSelect);
    bar.appendChild(wrap);
    sortPicker(sortSelect, { icon: v => { const o = sortOpts.find(x => x.value === v); return o?.icon ? ICON(o.icon, 13) : ''; } });
    sortSelect.addEventListener('change', () => {
      state.sort = sortSelect.value;
      writeView(key, { sort: state.sort });
      reload();
    });
  }
  let selectBtn = null;
  if (spec.select) {
    selectBtn = document.createElement('button');
    selectBtn.type = 'button';
    selectBtn.className = 'memory-toolbar-btn lk-select-btn';
    if (ids.select) selectBtn.id = ids.select;
    selectBtn.title = `Select several ${_nounOf(spec, 2)}`;
    selectBtn.textContent = 'Select';
    bar.appendChild(selectBtn);
  }
  // ── Review… and Tidy: same place in every list window (after Select), never folded into More ──
  if (spec.review) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'memory-toolbar-btn lk-verb lk-review';
    b.dataset.action = 'review';
    b.dataset.libKeep = '';
    if (spec.review.id) b.id = spec.review.id;
    b.title = spec.review.title || 'Review: walk through these with the agent, one by one';
    b.innerHTML = `${ICON('circle-check', 12)}<span class="lk-maint-label">Review…</span>`;
    b.addEventListener('click', e => spec.review.run?.(e, kit));
    bar.appendChild(b);
  }
  if (typeof spec.tidy === 'function') {
    const el = spec.tidy();
    if (el) { el.dataset.libKeep = ''; el.classList.add('lk-tidy'); bar.appendChild(el); }
  }
  const verbs = (spec.actions || []).filter(a => !a.primary);
  let kept = 0;
  for (const a of verbs) {
    if (!_actionOn(a)) continue;
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'memory-toolbar-btn lk-verb';
    if (a.id) b.id = a.id;
    b.dataset.action = a.key;
    b.innerHTML = `${a.icon ? ICON(a.icon, 12) : ''}<span>${esc(a.label)}</span>`;
    if (a.title) b.title = a.title;
    if (a.keep && kept < 3) kept += 1; else b.dataset.libMenu = '';
    b.addEventListener('click', e => a.run?.(e, kit));
    bar.appendChild(b);
  }
  const fit = fitToolbar(bar, { label: spec.moreLabel || 'More actions' });
  const chipsRow = _chipsRowFit(bar, chipsEl, fit);

  let matchingAll = 0;
  const matchBtn = q('.lk-select-matching');
  let select = null;
  const bulkBtns = [];
  if (spec.select) {
    const actsEl = q('.lk-select-actions');
    for (const a of spec.select.actions || []) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = `memory-toolbar-btn lk-bulk-act${a.danger ? ' danger' : ''}`;
      if (a.id) b.id = a.id;
      b.dataset.bulk = a.key;
      b.innerHTML = `${a.icon ? ICON(a.icon, 11) : ''}<span>${esc(a.label)}</span>`;
      if (a.title) b.title = a.title;
      b.disabled = true;
      b.addEventListener('click', () => _runBulk(a));
      actsEl.appendChild(b);
      bulkBtns.push(b);
    }
    const longPress = spec.select.longPress !== false;
    select = createSelectMode({
      bar: selBar, button: selectBtn, selectAll: q('.lk-select-all'), count: q('.lk-select-count'),
      cancel: q('.lk-select-cancel'), actions: bulkBtns,
      visibleIds: () => visibleItems().map(idOf),
      rerender: () => draw(),
      countText: n => (n && matchingAll && n >= matchingAll ? `All ${n} matching selected`
        : (spec.select.countText ? spec.select.countText(n) : `${n} selected`)),
      onSync: () => { root.dataset.selecting = select?.isActive() ? '1' : ''; _syncMatching(); },
      cards: longPress ? { selector: `.lk[data-list-key="${CSS.escape(key)}"] .lk-list [data-lk-row]`, id: el => el.dataset.id } : null,
    }).wire();
  }

  function _matchingTotal() { return spec.pageSize ? Math.max(total, items.length) : visibleItems().length; }
  function _syncMatching() {
    if (!matchBtn || !select) return;
    const n = Math.min(_matchingTotal(), LIST_KIT_MATCH_MAX);
    if (select.size < matchingAll) matchingAll = 0;
    matchBtn.hidden = !select.isActive() || !n || select.size >= n;
    matchBtn.textContent = _matchingTotal() > LIST_KIT_MATCH_MAX ? `Select the first ${LIST_KIT_MATCH_MAX} matching`
      : `Select all ${n} matching`;
  }
  async function selectAllMatching() {
    if (!select) return 0;
    let ids;
    if (spec.pageSize && total > items.length) {
      const out = await spec.load({ q: serverSearch ? state.q : '', filter: state.filter, sort: state.sort, nav: state.nav,
        offset: 0, limit: LIST_KIT_MATCH_MAX });
      const got = Array.isArray(out) ? out : (out?.items || []);
      ids = got.map(idOf);
    } else ids = visibleItems().map(idOf);
    ids = ids.slice(0, LIST_KIT_MATCH_MAX);
    if (!select.isActive()) select.enter({ render: false });
    ids.forEach(id => select.selected.add(id));
    matchingAll = ids.length;
    select.sync();
    draw();
    return ids.length;
  }
  matchBtn?.addEventListener('click', () => { selectAllMatching().catch(e => console.warn('[listKit] select all matching', e)); });

  async function _runBulk(a) {
    const picked = select.ids();
    if (!picked.length) return;
    bulkBtns.forEach(b => { b.disabled = true; });
    let out;
    try {
      out = await a.run(picked, kit);
    } catch (e) {
      console.warn('[listKit] bulk', a.key, e);
      _ui().then(ui => ui.showToast?.(spec.select.errorText || "That did not go through.", { duration: 4000 })).catch(() => {});
      select.sync();
      return;
    }
    if (out === false) { select.sync(); return; }
    select.exit();
    if (out && typeof out.undo === 'function') _undoToast(out.message || `${a.label}: ${picked.length} ${_nounOf(spec, picked.length)}`, out.undo);
    reload({ keepScroll: true });
  }

  async function _ui() { return (await import('./ui.js?v=20261027b9')).default; }
  function _undoToast(text, undo) {
    _ui().then(ui => ui.undoToastFor?.(text, async () => { await undo(); reload({ keepScroll: true }); loadMarks(); })).catch(() => {});
  }

  function drawNav() {
    navEl.hidden = !navList.length;
    root.classList.toggle('lk-has-nav', navList.length > 0);
    if (!navList.length) { navEl.replaceChildren(); delete navEl.dataset.lkShape; return; }
    const groups = [];
    const tail = [];
    for (const n of navList) {
      if (n.tail) { tail.push(n); continue; }
      const g = n.group || '';
      let grp = groups.find(x => x.name === g);
      if (!grp) { grp = { name: g, items: [] }; groups.push(grp); }
      grp.items.push(n);
    }
    const btn = n => `<button type="button" class="todos-nav-item lk-nav-item${n.key === state.nav ? ' active' : ''}${n.className ? ` ${esc(n.className)}` : ''}" data-view="${esc(n.key)}"`
      + ` aria-current="${n.key === state.nav ? 'true' : 'false'}">${n.icon ? ICON(n.icon, 13) : ''}<span class="todos-nav-label">${esc(n.label)}</span>`
      + `${n.count != null && n.count !== '' ? `<span class="todos-nav-count">${esc(n.count)}</span>` : ''}</button>`;
    const html = `<div class="lk-nav-views">${groups.filter(g => !g.name).map(g => `<div class="lk-nav-group">${g.items.map(btn).join('')}</div>`).join('')}`
      + `${tail.length ? `<div class="lk-nav-tail">${tail.map(btn).join('')}</div>` : ''}</div>`
      + groups.filter(g => g.name).map(g => `<div class="lk-nav-group lk-nav-filter" role="group" aria-label="${esc(g.name)}" data-group="${esc(g.name)}">`
        + `<div class="todos-nav-head lk-nav-head">${esc(g.name)}</div>${g.items.map(btn).join('')}</div>`).join('');
    const shape = JSON.stringify(navList.map(n => [n.key, n.group || '', !!n.tail]));
    const old = navEl.querySelectorAll('.lk-nav-item');
    if (navEl.dataset.lkShape === shape && old.length === navList.length) {
      const tpl = document.createElement('template');
      tpl.innerHTML = html;
      tpl.content.querySelectorAll('.lk-nav-item').forEach((nb, i) => {
        const ob = old[i];
        if (ob.className !== nb.className) ob.className = nb.className;
        ob.setAttribute('aria-current', nb.getAttribute('aria-current'));
        if (ob.innerHTML !== nb.innerHTML) _patchKids(ob, nb);
      });
      return;
    }
    navEl.innerHTML = html;
    navEl.dataset.lkShape = shape;
  }
  navEl.addEventListener('click', (e) => {
    const b = e.target.closest('.lk-nav-item');
    if (!b) return;
    const n = navList.find(x => x.key === b.dataset.view);
    if (n?.run) { n.run(e, kit); return; }
    setNav(b.dataset.view);
  });

  function setNav(next, { step = true, load = true } = {}) {
    if (!next || next === state.nav) return;
    state.nav = next;
    writeView(key, { nav: next });
    if (select?.isActive()) select.exit({ render: false });
    if (state.openId) _closeDetail({ step: false });
    drawNav();
    _drawTitle();
    if (step) _pushView();
    if (load) reload();
  }

  function drawChips() {
    const nNew = newCount(marks);
    const parts = [];
    if (adapter && nNew) {
      parts.push(`<button type="button" class="memory-toolbar-btn lk-chip lk-chip-new${state.onlyNew ? ' active' : ''}" data-chip="${NEW_CHIP}" aria-pressed="${state.onlyNew}">`
        + `New <span class="memory-count">${nNew}</span></button>`);
    }
    const chipHtml = (c) => {
      const on = c.key === state.filter;
      return `<button type="button" class="memory-toolbar-btn lk-chip${on ? ' active' : ''}" data-chip="${esc(c.key)}" aria-pressed="${on}"${c.title ? ` title="${esc(c.title)}"` : ''}>`
        + `${c.icon ? ICON(c.icon, 11) : ''}${esc(c.label)}${c.count != null && c.count !== '' ? ` <span class="memory-count">${esc(c.count)}</span>` : ''}</button>`;
    };
    const groups = new Map();
    for (const c of chipList) {
      if (c.pick) continue;
      if (!c.group) { parts.push(chipHtml(c)); continue; }
      if (!groups.has(c.group)) groups.set(c.group, []);
      groups.get(c.group).push(c);
    }
    _setChips(chipsEl, parts.join(''));
    chipsEl.hidden = !parts.length;
    if (parts.length && !chipsEl._tabFit) fitTabRow(chipsEl, { items: '.lk-chip', moreClass: 'memory-toolbar-btn', label: 'More filters', chips: true });
    chipsRow.schedule();
    _drawFilterGroups(groups, chipHtml);
    drawPick();
  }
  function _setChips(el, html) {
    if (el._chipsHtml === html) return;
    el._chipsHtml = html;
    el.innerHTML = html;
  }
  function _drawFilterGroups(groups, chipHtml) {
    const rows = [...filtersEl.querySelectorAll(':scope > .lk-filter-group')];
    for (const row of rows) if (!groups.has(row.dataset.group)) row.remove();
    const firstExtra = () => [...filtersEl.children].find(el => !el.classList.contains('lk-filter-group')) || null;
    for (const [name, chips] of groups) {
      let row = rows.find(r => r.dataset.group === name && r.isConnected);
      if (!row) {
        row = document.createElement('div');
        row.className = 'lk-filter-group';
        row.dataset.group = name;
        row.innerHTML = `<span class="todos-nav-head lk-filters-head">${esc(name)}</span><div class="lk-chips lk-filter-chips" role="group" aria-label="${esc(name)}"></div>`;
        filtersEl.insertBefore(row, firstExtra());
      }
      const box = row.querySelector('.lk-filter-chips');
      _setChips(box, chips.map(chipHtml).join(''));
      if (!box._tabFit) fitTabRow(box, { items: '.lk-chip', moreClass: 'memory-toolbar-btn', label: `More ${name.toLowerCase()}`, chips: true });
    }
  }
  const onChipClick = (e) => {
    const b = e.target.closest('.lk-chip');
    if (!b || !b.dataset.chip) return;
    if (b.dataset.chip === NEW_CHIP) { state.onlyNew = !state.onlyNew; shown = chunk ? chunk.first : Infinity; drawChips(); draw(); return; }
    const c = chipList.find(x => x.key === b.dataset.chip); if (c?.run) { c.run(e, kit); return; }
    setFilter(b.dataset.chip);
  };
  chipsEl.addEventListener('click', onChipClick);
  filtersEl.addEventListener('click', onChipClick);

  function setFilter(next, { step = true } = {}) {
    if (next === state.filter) return;
    state.filter = next;
    writeView(key, { filter: next });
    drawChips();
    if (step) _pushView();
    reload();
  }

  const runSearch = () => {
    shown = chunk ? chunk.first : Infinity;
    list.scrollTop = 0;
    if (serverSearch || _view()) reload(); else draw();
    searchInput?.closest('.lk-search')?.classList.toggle('has-q', !!state.q);
  };
  const searchSoon = debounce(runSearch, serverSearch ? LIST_KIT_SERVER_SEARCH_DEBOUNCE_MS : LIST_KIT_SEARCH_DEBOUNCE_MS);
  searchInput?.addEventListener('input', () => { state.q = searchInput.value.trim(); searchSoon(); });
  searchInput?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); searchSoon.cancel?.(); state.q = searchInput.value.trim(); runSearch(); }
    if (e.key === 'ArrowDown') { const r = _rows()[0]; if (r) { e.preventDefault(); r.focus(); } }
  });

  function reload(opts) {
    const view = _view();
    if (view) { _drawView(view); return Promise.resolve(); }
    _leaveView();
    return _load(opts);
  }

  async function _load({ keepScroll = false } = {}) {
    if (destroyed) return;
    const top = list.scrollTop;
    const { seq, signal } = gate.begin();
    loading = true;
    if (!loaded || failed) { forgetRows(list); renderLoading(list, spec.loadingText || 'Loading…'); list.setAttribute('aria-busy', 'true'); }
    _syncSelectBtn();
    try {
      const args = { q: serverSearch ? state.q : '', filter: state.filter, sort: state.sort, nav: state.nav, signal };
      if (spec.pageSize) Object.assign(args, { offset: 0, limit: spec.pageSize });
      const out = await spec.load(args);
      if (!gate.isCurrent(seq) || destroyed) return;
      items = Array.isArray(out) ? out : (out?.items || []);
      total = Array.isArray(out) ? items.length : Number(out?.total ?? items.length);
      hasMore = !!spec.pageSize && (out?.next != null ? !!out.next : items.length < total);
      failed = null;
      loaded = true;
    } catch (error) {
      if (!gate.isCurrent(seq) || destroyed || error?.name === 'AbortError') return;
      failed = error;
      loaded = false;
    } finally {
      if (gate.isCurrent(seq)) { loading = false; list.removeAttribute('aria-busy'); }
    }
    if (!keepScroll) shown = chunk ? chunk.first : Infinity;
    select?.prune(items.map(idOf));
    draw();
    if (keepScroll) list.scrollTop = top;
    if (state.openId) {
      const it = items.find(i => idOf(i) === state.openId);
      if (it && detail?.isOpen()) detail.update(it);
    }
    spec.onLoad?.(kit);
  }

  async function loadMore() {
    if (!hasMore || loading || !spec.pageSize) return;
    const { seq, signal } = gate.begin();
    loading = true;
    try {
      const out = await spec.load({ q: serverSearch ? state.q : '', filter: state.filter, sort: state.sort, nav: state.nav,
        signal, offset: items.length, limit: spec.pageSize });
      if (!gate.isCurrent(seq) || destroyed) return;
      const more = Array.isArray(out) ? out : (out?.items || []);
      const have = new Set(items.map(idOf));
      items = items.concat(more.filter(i => !have.has(idOf(i))));
      total = Number(out?.total ?? total);
      hasMore = out?.next != null ? !!out.next : (more.length > 0 && items.length < total);
    } catch (error) {
      if (error?.name !== 'AbortError') console.warn('[listKit] more', error);
      hasMore = false;
    } finally {
      if (gate.isCurrent(seq)) loading = false;
    }
    draw();
  }

  function visibleItems() {
    let out = serverSearch ? items : matchItems(items, state.q, textOf);
    if (state.onlyNew) out = filterNew(out, marks, idOf);
    return out;
  }

  function _syncSelectBtn() {
    if (!selectBtn) return;
    const none = !!_view() || !loaded || !visibleItems().length;
    selectBtn.disabled = none && !select?.isActive();
  }

  function _drawTitle() {
    const n = navList.find(x => x.key === state.nav);
    titleEl.textContent = (spec.titleFromNav !== false && (n?.title || n?.label)) || title || '';
  }

  function _drawCount() {
    const vis = loaded ? visibleItems().length : null;
    if (vis == null) { countEl.textContent = ''; return; }
    const tot = total || items.length;
    countEl.textContent = (state.q || state.onlyNew) && vis !== tot ? `${vis} of ${tot}` : String(tot);
  }

  function _empty(host, which) {
    const e = _emptyEl(which);
    if (host.childElementCount === 1 && host.firstElementChild.outerHTML === e.outerHTML) return;
    host.replaceChildren(e);
  }
  function _emptyEl(which) {
    let e = spec.empty || {};
    if (typeof e === 'function') { try { e = e(kit.state) || {}; } catch (_) { e = {}; } }
    const plural = _nounOf(spec, 2);
    let opts;
    if (which === 'match') {
      opts = { icon: 'search', text: e.matchText || `No ${plural} match your search.`,
        action: { label: 'Clear search', onClick: () => kit.search('') } };
    } else if (which === 'new') {
      opts = { icon: e.icon || spec.icon || 'documents', text: e.newText || 'Nothing new since you last looked.',
        action: { label: 'Show all', onClick: () => { state.onlyNew = false; drawChips(); draw(); } } };
    } else {
      opts = { icon: e.icon || spec.icon || 'documents', text: e.text || `No ${plural} yet.`,
        action: e.action ? { label: e.action.label, onClick: ev => e.action.run?.(ev, kit) } : null };
    }
    if (!EMPTY_ICONS[opts.icon]) opts.icon = 'documents';
    const el = emptyState(opts);
    el.classList.add('lk-empty');
    el.dataset.empty = which;
    return el;
  }

  function _rowCtx(item) {
    const id = idOf(item);
    const st = marks[id] || null;
    return {
      kit, id,
      selecting: !!select?.isActive(),
      selected: !!select?.has(id),
      open: state.openId === id,
      newState: st,
      newSlot: () => newSlotHtml(st),
    };
  }

  function _rowHtml(item) {
    const ctx = _rowCtx(item);
    let inner;
    try { inner = spec.row ? spec.row(item, ctx) : esc(textOf(item)); } catch (e) { console.error('[listKit] row', e); inner = ''; }
    const el = inner instanceof Element ? inner : null;
    const html = el ? el.outerHTML : String(inner ?? '');
    const kind = rowsMode === 'cards' ? 'lk-card' : 'lk-row';
    const check = ctx.selecting
      ? `<input type="checkbox" class="lk-check" tabindex="-1" aria-label="Pick" data-lk-skip${ctx.selected ? ' checked' : ''}>` : '';
    const slotHtml = html.includes('lk-new-slot') ? '' : ctx.newSlot();
    const menu = spec.menu && spec.menuButton !== false
      ? `<button type="button" class="todo-icon-btn lk-row-menu" aria-label="More actions" title="More actions" data-lk-skip>${ICON('ellipsis', 13)}</button>` : '';
    const extra = typeof spec.rowClass === 'function' ? (spec.rowClass(item, ctx) || '') : '';
    return `<div class="${kind}${ctx.selected ? ' is-selected' : ''}${ctx.open ? ' active' : ''}${ctx.newState ? ' lk-is-new' : ''} ${esc(extra)}" role="listitem"`
      + ` tabindex="0" data-lk-row data-id="${esc(ctx.id)}"${ctx.open ? ' aria-current="true"' : ''}${ctx.selecting ? ` aria-selected="${ctx.selected}"` : ''}>`
      + `${check}<div class="lk-row-body">${html}</div>${slotHtml}${menu}</div>`;
  }

  function draw() {
    if (destroyed) return;
    _drawCount();
    _drawNewLine();
    if (_view()) { countEl.textContent = ''; return; }
    _syncSelectBtn();
    if (failed) {
      if (list._lkFailed === failed) return;
      list._lkFailed = failed;
      forgetRows(list);
      renderError(list, { text: spec.errorText || `Couldn't load ${_nounOf(spec, 2)}.`, error: failed, onRetry: () => reload() });
      return;
    }
    list._lkFailed = null;
    if (!loaded) return;
    const vis = visibleItems();
    if (typeof spec.render === 'function') {
      forgetRows(list);
      const which = vis.length ? null : (state.q ? 'match' : state.onlyNew ? 'new' : 'none');
      try {
        spec.render(list, vis, { kit, marks, empty: which, emptyEl: () => _emptyEl(which || 'none'),
          selecting: !!select?.isActive(), selected: id => !!select?.has(String(id)), openId: state.openId });
      } catch (e) { console.error('[listKit] render', e); }
      _syncSelectBtn();
      return;
    }
    if (!vis.length) {
      forgetRows(list);
      _empty(list, state.q ? 'match' : state.onlyNew ? 'new' : 'none');
      _syncSelectBtn();
      return;
    }
    if (rowsMode === 'tree') {
      forgetRows(list);
      spec.tree?.(list, vis, { kit, marks, selecting: !!select?.isActive(), selected: id => !!select?.has(String(id)),
        newSlot: id => newSlotHtml(marks[String(id)] || null), openId: state.openId });
      return;
    }
    const cut = vis.slice(0, shown);
    const rows = [];
    for (const r of groupRuns(cut, spec.group)) {
      if (r.head) {
        const folded = collapsed.has(r.head.key);
        rows.push(`<div class="lk-group-head" role="presentation" data-group="${esc(r.head.key)}">`
          + (spec.groupCollapse
            ? `<button type="button" class="lk-group-toggle" aria-expanded="${!folded}" data-lk-skip>${ICON(folded ? 'chevron-right' : 'chevron-down', 11)}<span>${esc(r.head.label)}</span></button>`
            : `<span>${esc(r.head.label)}</span>`)
          + `<span class="lk-group-count">${r.head.total ?? r.head.count}</span>`
          + (typeof spec.groupExtra === 'function' ? (spec.groupExtra(r.head) || '') : '') + '</div>');
        continue;
      }
      if (spec.groupCollapse && collapsed.has(r.group)) continue;
      rows.push(_rowHtml(r.item));
    }
    if (vis.length > cut.length) rows.push(`<div class="lk-chunk-spacer ${esc(chunk?.className || '')}" aria-hidden="true" data-lk-more></div>`);
    else if (hasMore) rows.push(`<div class="lk-more" role="presentation" data-lk-more><span class="lib-loading-spin" aria-hidden="true"></span></div>`);
    patchRows(list, rows);
    _watchMore();
    try { spec.onDraw?.(kit); } catch (e) { console.error('[listKit] onDraw', e); }
  }

  let moreObs = null;
  function _watchMore() {
    moreObs?.disconnect();
    const s = list.querySelector('[data-lk-more]');
    if (!s || typeof IntersectionObserver === 'undefined') return;
    moreObs = new IntersectionObserver((entries) => {
      if (!entries.some(e => e.isIntersecting)) return;
      moreObs.disconnect();
      if (s.classList.contains('lk-chunk-spacer')) { shown += chunk.step; draw(); } else loadMore();
    }, { root: list, rootMargin: '200px' });
    moreObs.observe(s);
  }

  function _viewKey() { return [state.nav, state.filter].find(k => k && spec.views?.[k]) || ''; }
  function _view() { return spec.views?.[_viewKey()] || null; }
  function _drawView(view) {
    gate.abort();
    if (select?.isActive()) select.exit({ render: false });
    list.hidden = true;
    viewEl.hidden = false;
    root.dataset.view = _viewKey();
    countEl.textContent = '';
    _syncSelectBtn();
    try { view.render(viewEl, kit); } catch (e) { console.error('[listKit] view', e); }
  }
  function _leaveView() {
    if (viewEl.hidden) return;
    try { spec.views?.[root.dataset.view]?.leave?.(viewEl, kit); } catch (_) { /* ignore */ }
    viewEl.hidden = true;
    viewEl.replaceChildren();
    list.hidden = false;
    delete root.dataset.view;
  }

  const adapter = isAdapter(spec.newness) ? spec.newness : null;
  function newSlotHtml(st) {
    if (!st) return '';
    const text = st === 'updated' ? 'Changed' : 'New';
    const title = st === 'updated' ? 'Changed since you last looked' : 'Added since you last looked';
    return `<span class="lk-new-slot"><span class="lib-new-chip" title="${title}">${text}</span></span>`;
  }
  function _drawNewLine() {
    const n = adapter ? newCount(marks) : 0;
    newLine.hidden = !n;
    if (n) newLine.querySelector('.lk-new-text').textContent = newLineText(newMeta.count && newMeta.count > n ? newMeta.count : n, newMeta.since);
  }
  let marksSeq = 0;
  async function loadMarks() {
    if (!adapter || destroyed) return;
    const my = ++marksSeq;
    try {
      const out = await adapter.load();
      if (my !== marksSeq || destroyed) return;
      marks = out?.marks || {};
      newMeta = { since: out?.since || null, count: Number(out?.count) || 0 };
    } catch (e) {
      if (my !== marksSeq) return;
      console.warn('[listKit] new marks', e);
    }
    drawChips();
    draw();
  }
  async function markAllSeen() {
    if (!adapter) return;
    const before = { marks, newMeta };
    marks = {};
    newMeta = { since: newMeta.since, count: 0 };
    state.onlyNew = false;
    drawChips(); draw();
    let out;
    try { out = await adapter.seenAll(); } catch (e) {
      marks = before.marks; newMeta = before.newMeta;
      drawChips(); draw();
      _ui().then(ui => ui.showToast?.("Couldn't mark them as read.", { duration: 4000 })).catch(() => {});
      return;
    }
    const n = newCount(before.marks);
    if (out?.undo) _undoToast(`Marked ${n} ${_nounOf(spec, n)} as read`, out.undo);
    loadMarks();
  }
  /** Mark `ids` read without opening them (row, folder), with Undo. */
  async function markRead(ids) {
    const left = (ids || []).map(String).filter(id => marks[id]);
    if (!adapter?.read || !left.length) return;
    const before = { marks, newMeta };
    marks = Object.fromEntries(Object.entries(marks).filter(([id]) => !left.includes(id)));
    newMeta = { since: newMeta.since, count: Math.max(0, newMeta.count - left.length) };
    if (!newCount(marks)) state.onlyNew = false;
    drawChips(); draw();
    let out;
    try { out = await adapter.read(left); } catch (e) {
      marks = before.marks; newMeta = before.newMeta;
      drawChips(); draw();
      _ui().then(ui => ui.showToast?.("Couldn't mark them as read.", { duration: 4000 })).catch(() => {});
      return;
    }
    if (out?.undo) _undoToast(`Marked ${left.length} ${_nounOf(spec, left.length)} as read`, out.undo);
    loadMarks();
  }
  q('.lk-mark-seen').addEventListener('click', e => { e.stopPropagation(); markAllSeen(); });
  function _seen(id) {
    if (adapter && !marks[id] && typeof adapter.viewed === 'function') {
      Promise.resolve(adapter.viewed([id])).catch(e => console.warn('[listKit] viewed', e));
    }
    if (!adapter || !marks[id]) return null;
    const d = adapter.diff ? adapter.diff(id) : null;
    const after = () => {
      if (!marks[id]) return;
      delete marks[id];
      newMeta = { since: newMeta.since, count: Math.max(0, newMeta.count - 1) };
      if (!newCount(marks)) state.onlyNew = false;
      drawChips(); draw();
      Promise.resolve(adapter.seen([id])).catch(e => console.warn('[listKit] seen', e));
    };
    if (d && typeof d.then === 'function') { d.then(after, after); return d; }
    after();
    return null;
  }

  let _pendingDiff = null;
  let _showing = false;
  const detailOpts = {
    kit: null, idOf, back: layout === 'stack',
    onClose: () => _closeDetail(),
    onTab: (t) => { state.tab = t; writeView(key, { tab: t }); if (histKey && !_showing) replaceView(histKey, _viewState()); },
    changed: () => _pendingDiff,
  };
  const detail = spec.detail ? createDetail(detailEl, spec.detail, detailOpts) : null;
  let escOff = null;
  function _armEsc() {
    if (root._lkEscSync) { root._lkEscSync(); return; }
    if (escOff || !detail) return;
    const active = () => !!state.openId && root.isConnected && root.getClientRects().length > 0;
    if (typeof spec.escapeLayer === 'function') {
      const sync = spec.escapeLayer(() => !!state.openId, () => _closeDetail());
      escOff = () => sync.drop?.();
      sync();
      root._lkEscSync = sync;
      return;
    }
    const off = registerEscapeLayer(() => { escOff = null; _closeDetail(); }, active);
    escOff = off;
  }
  function _disarmEsc() {
    if (root._lkEscSync) { root._lkEscSync(); return; }
    escOff?.();
    escOff = null;
  }

  async function open(id, { tab = null, step = true, focus = false } = {}) {
    id = String(id);
    let item = items.find(i => idOf(i) === id);
    if (!item && spec.fetchItem) {
      try { item = await spec.fetchItem(id); } catch (_) { item = null; }
    }
    if (!item) return false;
    _pendingDiff = _seen(id);
    if (!detail) {
      try { spec.onOpen?.(item, _rowCtx(item)); } catch (e) { console.error('[listKit] open', e); }
      return true;
    }
    state.openId = id;
    root.dataset.detail = 'open';
    _showing = true;
    try { detail.show(item, { tab: tab || state.tab }); } finally { _showing = false; }
    _pendingDiff = null;
    draw();
    _armEsc();
    if (step) _pushView(); else if (histKey) replaceView(histKey, _viewState());
    if (focus) detailEl.querySelector('.lk-tab.active, .lk-detail-close')?.focus({ preventScroll: true });
    spec.onDetail?.(item, kit);
    return true;
  }

  function _closeDetail({ step = true } = {}) {
    if (!state.openId) return;
    const was = state.openId;
    state.openId = null;
    delete root.dataset.detail;
    detail?.close();
    _disarmEsc();
    draw();
    if (step) _pushView();
    const row = _rowById(was);
    if (row) { try { row.focus({ preventScroll: false }); } catch (_) { /* gone */ } }
    spec.onDetail?.(null, kit);
  }

  const _rows = () => [...list.querySelectorAll(rowsMode === 'tree' ? '.lk-tree-row' : '[data-lk-row]')];
  const _rowById = id => list.querySelector(`[data-lk-row][data-id="${CSS.escape(String(id))}"]`)
    || list.querySelector(`.lk-tree-row[data-id="${CSS.escape(String(id))}"]`);
  const _itemOf = el => items.find(i => idOf(i) === el?.dataset?.id) || null;
  let _pickAnchor = null;
  function _pickClick(id, range) {
    const ids = _rows().filter(r => _itemOf(r)).map(r => r.dataset.id);
    const from = range && _pickAnchor != null ? ids.indexOf(_pickAnchor) : -1;
    const to = ids.indexOf(id);
    if (!select.isActive()) select.enter({ render: false });
    if (from >= 0 && to >= 0) {
      for (const one of ids.slice(Math.min(from, to), Math.max(from, to) + 1)) select.toggleId(one, true);
    } else {
      select.toggleId(id);
      _pickAnchor = id;
    }
    draw();
    _rowById(id)?.focus();
  }

  list.addEventListener('click', (e) => {
    const head = e.target.closest('.lk-group-toggle');
    if (head) {
      const g = head.closest('.lk-group-head')?.dataset.group;
      if (g == null) return;
      if (collapsed.has(g)) collapsed.delete(g); else collapsed.add(g);
      writeView(key, { collapsed: [...collapsed] });
      draw();
      return;
    }
    const row = e.target.closest('[data-lk-row], .lk-tree-row');
    if (!row || !list.contains(row)) return;
    const item = _itemOf(row);
    if (!item) return;
    if (e.target.closest('.lk-row-menu')) { e.stopPropagation(); openMenu(item, e.target.closest('.lk-row-menu')); return; }
    if (select && (e.ctrlKey || e.metaKey || e.shiftKey) && !e.target.closest('a[href], button, input, textarea, select')) {
      e.preventDefault();
      _pickClick(row.dataset.id, e.shiftKey);
      return;
    }
    if (select?.isActive()) {
      if (e.target.closest('a[href]')) return;
      e.preventDefault();
      select.toggleId(row.dataset.id);
      _pickAnchor = row.dataset.id;
      draw();
      return;
    }
    if (spec.onRowClick && spec.onRowClick(item, e, kit) === true) return;
    if (e.defaultPrevented || (_isInteractive(e.target) && e.target !== row)) return;
    open(row.dataset.id);
  });
  list.addEventListener('keydown', (e) => {
    const row = e.target.closest?.('[data-lk-row], .lk-tree-row');
    if (!row || e.target !== row) return;
    const rows = _rows();
    const i = rows.indexOf(row);
    let j = null;
    if (e.key === 'ArrowDown') j = Math.min(rows.length - 1, i + 1);
    else if (e.key === 'ArrowUp') j = Math.max(0, i - 1);
    else if (e.key === 'Home') j = 0;
    else if (e.key === 'End') j = rows.length - 1;
    if (j != null) { e.preventDefault(); rows[j]?.focus(); rows[j]?.scrollIntoView({ block: 'nearest' }); return; }
    if (e.key === ' ' && select?.isActive()) { e.preventDefault(); select.toggleId(row.dataset.id); draw(); _rowById(row.dataset.id)?.focus(); return; }
    if (e.key === 'Enter') {
      e.preventDefault();
      if (select?.isActive()) { select.toggleId(row.dataset.id); draw(); _rowById(row.dataset.id)?.focus(); return; }
      open(row.dataset.id);
    }
    if ((e.key === 'ContextMenu' || (e.shiftKey && e.key === 'F10')) && spec.menu) {
      e.preventDefault();
      const it = _itemOf(row);
      if (it) openMenu(it, row);
    }
  });

  function menu(item) {
    let out = [];
    try { out = spec.menu ? (spec.menu(item, _rowCtx(item)) || []) : []; } catch (e) { console.error('[listKit] menu', e); }
    return orderActionMenuItems(out.map(m => ({ ...m, action: m.action || (m.run ? () => m.run(item, kit) : undefined) })));
  }
  function openMenu(item, anchor) {
    const items_ = menu(item);
    if (!items_.length) return;
    const r = (anchor || _rowById(idOf(item)) || root).getBoundingClientRect();
    openContextMenu(items_, { x: r.right, y: r.bottom, keyboard: true, returnFocus: anchor || undefined });
  }
  if (spec.menu) {
    offs.push(registerContextMenu(`.lk[data-list-key="${CSS.escape(key)}"] .lk-list [data-lk-row]`, (el) => {
      const it = _itemOf(el);
      return it ? menu(it) : [];
    }, { longPress: !(spec.select && spec.select.longPress !== false) }));
  }

  function _viewState() { return { nav: state.nav, filter: state.filter, open: state.openId, tab: state.openId ? state.tab : null }; }
  function _pushView() { if (histKey) pushView(histKey, _viewState()); }
  if (histKey) {
    registerView(histKey, async (st) => {
      if (destroyed || !root.isConnected) return false;
      const s = st || { nav: spec.navValue || navList.find(n => !n.tail)?.key || null, filter: chipList[0]?.key || null, open: null };
      let need = false;
      if (s.nav && s.nav !== state.nav) { setNav(s.nav, { step: false, load: false }); need = true; }
      if (s.filter !== undefined && s.filter !== state.filter && chipList.some(c => c.key === s.filter)) {
        state.filter = s.filter; drawChips(); need = true;
      }
      if (need) await kit.reload();
      if (s.open) await open(s.open, { tab: s.tab, step: false });
      else _closeDetail({ step: false });
      return true;
    }, { isOpen: () => root.isConnected && root.getClientRects().length > 0 });
  }

  let live = null;
  if (Array.isArray(spec.liveAreas) && spec.liveAreas.length) {
    import('../window/liveWindow.js').then(({ liveWindow }) => {
      if (destroyed) return;
      live = liveWindow(spec.windowKey || key, spec.liveAreas, () => reload({ keepScroll: true }), {
        root, isOpen: spec.windowKey ? null : () => root.isConnected,
      });
    }).catch(e => console.warn('[listKit] live', e));
  }
  if (adapter) offs.push(adapter.subscribe?.(() => loadMarks()) || (() => {}));

  const kit = {
    key,
    root, list, slot, bar, filters: filtersEl, head: q('.lk-head'), nav: navEl, detailEl, viewEl, banner,
    get state() { return { filter: state.filter, sort: state.sort, nav: state.nav, q: state.q, openId: state.openId, tab: state.tab, selecting: !!select?.isActive(), onlyNew: state.onlyNew }; },
    get select() { return select; },
    items: () => items.slice(),
    visibleItems: () => visibleItems().slice(),
    marks: () => ({ ...marks }),
    reload: opts => reload(opts),
    selectAllMatching: () => selectAllMatching(),
    /** Replace (or add at top) one item by id; detail redraws when it shows it. */
    patch(item) {
      const id = idOf(item);
      const i = items.findIndex(x => idOf(x) === id);
      if (i >= 0) items[i] = item; else { items.unshift(item); total += 1; }
      draw();
      if (state.openId === id) detail?.update(item);
    },
    /** Port-held data: replace every item now (sync draw, no load). `{error}` shows the error state. */
    setItems(next, { total: t, error = null } = {}) {
      if (destroyed) return;
      if (error) { failed = error; loaded = false; forgetRows(list); draw(); return; }
      items = Array.isArray(next) ? next.slice() : [];
      total = t != null ? Number(t) : items.length;
      hasMore = false;
      failed = null;
      loaded = true;
      select?.prune(items.map(idOf));
      draw();
    },
    remove(id) {
      id = String(id);
      const n = items.length;
      items = items.filter(x => idOf(x) !== id);
      if (items.length < n) total = Math.max(0, total - 1);
      select?.prune(items.map(idOf));
      if (state.openId === id) _closeDetail({ step: false });
      draw();
    },
    setFilter: k => setFilter(k),
    setNav: (next) => {
      if (Array.isArray(next)) {
        navList = next.slice();
        if (!navList.some(n => n.key === state.nav)) state.nav = navList.find(n => !n.tail)?.key || null;
        drawNav(); _drawTitle();
      } else setNav(next);
    },
    setChips(next) {
      chipList = Array.isArray(next) ? next.slice() : [];
      if (state.filter && !chipList.some(c => c.key === state.filter)) { state.filter = chipList[0]?.key || null; drawChips(); reload(); return; }
      drawChips();
    },
    setTitle(text) { title = text || ''; _drawTitle(); },
    /** Outside request: 'new' turns the New chip on; a chip key picks that chip. */
    applyFilter(f) {
      if (f === NEW_FILTER) {
        if (!adapter) return;
        if (state.openId) _closeDetail({ step: false });
        state.onlyNew = true; shown = chunk ? chunk.first : Infinity;
        drawChips(); draw();
      } else if (chipList.some(c => c.key === f)) setFilter(f);
    },
    /** One-line note above the list; null hides. `content`: text or Element. */
    setBanner(content, { tone = '' } = {}) {
      banner.hidden = content == null || content === '';
      banner.dataset.tone = tone;
      if (content instanceof Element) banner.replaceChildren(content);
      else banner.textContent = content || '';
    },
    search(text) {
      state.q = String(text || '').trim();
      if (searchInput) searchInput.value = state.q;
      searchSoon.cancel?.();
      runSearch();
    },
    open: (id, opts) => open(id, opts),
    close: () => _closeDetail(),
    /** Scroll row `id` into view and flash it. */
    reveal(id) {
      const vis = visibleItems();
      const at = vis.findIndex(i => idOf(i) === String(id));
      if (at >= shown) { shown = at + 1; draw(); }
      const row = _rowById(id);
      if (!row) return false;
      row.scrollIntoView({ block: 'center' });
      row.classList.remove('lk-flash');
      void row.offsetWidth;
      row.classList.add('lk-flash');
      setTimeout(() => row.classList.remove('lk-flash'), 1600);
      return true;
    },
    selected: () => (select ? select.ids() : []),
    menu: item => menu(item),
    openMenu: (item, anchor) => openMenu(item, anchor),
    addTab: (def, pos) => { detail?.addTab(def, pos); },
    removeTab: k => detail?.removeTab(k),
    refreshTab: k => detail?.refreshTab(k),
    get detail() { return detail; },
    newMarks: () => loadMarks(),
    markAllSeen: () => markAllSeen(),
    markRead: ids => markRead(ids),
    newSlot: id => newSlotHtml(marks[String(id)] || null),
    layoutBar: () => fit?.layout(),
    destroy() {
      if (destroyed) return;
      destroyed = true;
      if (_kits.get(key) === kit) _kits.delete(key);
      gate.abort();
      moreObs?.disconnect();
      live?.stop();
      _disarmEsc();
      offs.forEach(f => { try { f(); } catch (_) { /* ignore */ } });
      select?.exit({ render: false });
      detail?.destroy();
      root.remove();
    },
  };
  detailOpts.kit = kit;

  _kits.set(key, kit);
  drawNav();
  _drawTitle();
  drawChips();
  reload();
  if (histKey) replaceView(histKey, _viewState());
  if (_pendingFilter.has(key)) { const f = _pendingFilter.get(key); _pendingFilter.delete(key); kit.applyFilter(f); }
  loadMarks();
  return kit;
}

const listKit = {
  createListKit, parseViewStore, readView, writeView, createLoadGate, matchItems, groupRuns, newLineText,
  tabRegistry, VIEW_STORE_BASE,
  LIST_KIT_SEARCH_DEBOUNCE_MS, LIST_KIT_SERVER_SEARCH_DEBOUNCE_MS, LIST_KIT_PAGE_SIZE, LIST_KIT_FIRST_CHUNK, LIST_KIT_CHUNK, LIST_KIT_MATCH_MAX,
};
export default listKit;
