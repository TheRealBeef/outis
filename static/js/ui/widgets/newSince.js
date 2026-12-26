// Seen service client ("New" since you looked; server core/seen.py, routes /api/seen*). seenApi: counts / state /
// mark / markAll / undo / onChange. newSinceBar: the one "Since 14:05 · 3 new · Mark all as read" line (Undo toast on
// Mark all; list kits draw the same line). seenMarkHtml: New dot or "Changed". diffBlock: folded "What changed"
// (before -> after; long text through lineDiff.js). Server text: escaped. seenCounts: shared GET /api/seen counts
// (window badges, Home card), refreshed on the lists' pings.

import { apiJson } from '../boot/http.js';
import { subscribe, covers } from '../live.js';
import { debounce } from './timing.js';
import { esc } from './escape.js';
import { fmtWhen } from './fmtTime.js';
import { diffHtml } from './lineDiff.js';
import { errorHtml, errorText } from './panelStates.js';
import { undoToastFor } from './ui.js?v=20261027b9';
import { setWindowBadge } from '../window/windowBadges.js';
import Storage from '../boot/storage.js';

const BASE = '/api/seen';
const BOOKKEEPING = 'bookkeeping';  // server LIVE_BOOKKEEPING_WHAT: link / tag / summary upkeep, never news

/** Ping of bookkeeping writes only (per-page tags aside): New / Changed cannot have moved. */
export function upkeepOnly(ping) {
  const what = Array.isArray(ping?.what) ? ping.what : [];
  return what.includes(BOOKKEEPING) && what.every(w => w === BOOKKEEPING || String(w).includes(':'));
}
const CHANGE_DEBOUNCE_MS = 300;

const _url = (key, tail = '') => `${BASE}/${encodeURIComponent(key)}${tail}`;
let _areas = null;

function _areaOf(key) {
  if (!_areas) {
    _areas = seenApi.counts().then(r => r.areas || {}).catch(() => { _areas = null; return {}; });
  }
  return _areas.then(map => map[key] || key);
}

/** The user's own mark: tab and window counts follow at once, not after the ping. */
function _counted(done) { return done.then((r) => { seenCounts.refreshSoon(); return r; }); }

export const seenApi = {
  /** {counts: {list: n}, areas: {list: live area}}. */
  async counts() {
    const res = await apiJson(BASE, { fallback: 'Could not load new counts' });
    if (res && res.areas) _areas = Promise.resolve(res.areas);
    return { counts: res.counts || {}, areas: res.areas || {} };
  },
  /** {since, count, items: [{id, state: 'new'|'changed', diff?}]}. */
  state(key) {
    return apiJson(_url(key), { fallback: 'Could not load what is new' });
  },
  /** Mark ids seen (opened); {marked}. */
  mark(key, ids) {
    const list = (Array.isArray(ids) ? ids : [ids]).filter(i => i !== null && i !== undefined && i !== '').map(String);
    if (!list.length) return Promise.resolve({ marked: 0 });
    return apiJson(_url(key), { body: { ids: list }, fallback: 'Could not mark as read' });
  },
  /** Mark ids read without opening them; {undo, marked}. */
  markRead(key, ids) {
    return _counted(apiJson(_url(key), { body: { ids: ids.map(String), undo: true }, fallback: 'Could not mark as read' }));
  },
  /** The user opened ids now (marks them as opened; "since you last looked"); {viewed}. */
  viewed(key, ids) {
    const list = (Array.isArray(ids) ? ids : [ids]).filter(i => i !== null && i !== undefined && i !== '').map(String);
    if (!list.length) return Promise.resolve({ viewed: 0 });
    return apiJson(_url(key, '/viewed'), { body: { ids: list }, fallback: 'Could not record the view' });
  },
  /** Mark the whole list read; {undo, marked, since}. */
  markAll(key) {
    return _counted(apiJson(_url(key), { body: { all: true }, fallback: 'Could not mark all as read' }));
  },
  /** Put back what a markAll replaced; {ok}. */
  undo(key, token) {
    return _counted(apiJson(_url(key, '/undo'), { body: { undo: token }, fallback: 'Could not undo' }));
  },
  /**
   * fn(ping) when the list's live area pings (marks or data changed; debounced). `area` skips the lookup.
   * Returns off().
   */
  onChange(key, fn, { area = '' } = {}) {
    let off = null, stopped = false;
    const run = debounce((ping) => { if (!stopped) fn(ping); }, CHANGE_DEBOUNCE_MS);
    const hear = (ping) => { if (!upkeepOnly(ping)) run(ping); };
    Promise.resolve(area || _areaOf(key)).then((a) => { if (!stopped) off = subscribe(a, hear); });
    return () => { stopped = true; if (off) off(); };
  },
};

/** "Since 14:05" (today) or "Since 12 Nov, 14:05"; '' when no time. */
export function sinceText(since, now = new Date()) {
  if (since === null || since === undefined || since === '') return '';
  const text = fmtWhen(since, { now });
  return text ? `Since ${text}` : '';
}

/** "3 new" / "nothing new" (`word`: "unread" -> "3 unread" / "nothing unread"). */
export function countText(count, word = 'new') {
  const n = Number(count) || 0;
  return n ? `${n} ${word}` : `nothing ${word}`;
}

/**
 * The since line. opts: count, since (epoch s), onMarkAll(result) after Mark all as read, onUndone() after its
 * Undo, toast (Undo toast text), label (button text), word (count word). Returns the element;
 * el.update({count, since}) redraws it in place.
 */
export function newSinceBar(key, { count = 0, since = null, onMarkAll = null, onUndone = null,
  toast = 'Marked all as read', label = 'Mark all as read', word = 'new' } = {}) {
  const bar = document.createElement('div');
  bar.className = 'new-since-bar';
  bar.style.padding = 'var(--space-1) 0';
  bar.dataset.seenList = key;
  bar.setAttribute('role', 'status');
  const line = document.createElement('div');
  line.className = 'lk-new-line new-since-line';
  const text = document.createElement('span');
  text.className = 'lk-new-text new-since-text';
  const sep = document.createElement('i');
  sep.setAttribute('aria-hidden', 'true');
  sep.className = 'new-since-sep';
  sep.textContent = ' · ';
  sep.style.fontStyle = 'normal';
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'lk-link new-since-all';
  btn.textContent = label;
  const err = document.createElement('div');
  err.className = 'new-since-error';
  err.hidden = true;
  line.append(text, sep, btn);
  bar.append(line, err);
  let state = { count, since };
  const draw = () => {
    text.textContent = [sinceText(state.since), countText(state.count, word)].filter(Boolean).join(' · ');
    btn.hidden = !(Number(state.count) > 0);
    sep.hidden = btn.hidden;
  };
  bar.update = (next = {}) => { state = { ...state, ...next }; draw(); };
  btn.addEventListener('click', async () => {
    if (btn.disabled) return;
    btn.disabled = true;
    err.hidden = true;
    try {
      const res = await seenApi.markAll(key);
      bar.update({ count: 0, since: res.since ?? state.since });
      undoToastFor(toast, async () => {
        await seenApi.undo(key, res.undo);
        if (typeof onUndone === 'function') onUndone();
      });
      if (typeof onMarkAll === 'function') onMarkAll(res);
    } catch (e) {
      err.innerHTML = errorHtml({ text: errorText(e, 'Could not mark all as read.'), compact: true });
      err.hidden = false;
    } finally {
      btn.disabled = false;
    }
  });
  draw();
  return bar;
}

/** New dot / "Changed" chip for a seen state ('new' | 'changed' | row with seen_state); '' for none. */
export function seenMarkHtml(state) {
  const s = state && typeof state === 'object' ? state.seen_state ?? state.state : state;
  if (s === 'new') {
    return '<span class="seen-mark seen-mark-new" title="New" role="img" aria-label="New">'
      + '<span class="project-worker-dot" data-state="running"></span></span>';
  }
  if (s === 'changed') return '<span class="seen-mark seen-mark-changed">Changed</span>';
  return '';
}

function _label(field) {
  const t = String(field || '').replace(/[_-]+/g, ' ').trim();
  return t ? t[0].toUpperCase() + t.slice(1) : '';
}

function _rowHtml(row, labels) {
  const field = esc(labels[row.field] || _label(row.field));
  const before = String(row.before ?? ''), after = String(row.after ?? '');
  if (before.includes('\n') || after.includes('\n') || Array.isArray(row.lines)) {
    return `<div class="seen-diff-row"><div class="seen-diff-field">${field}</div>`
      + `${diffHtml(before, after, { header: false, label: `${labels[row.field] || _label(row.field)} changes` })}</div>`;
  }
  const was = before ? `<del>${esc(before)}</del>` : '<span class="todo-hint">(empty)</span>';
  const now = after ? `<ins>${esc(after)}</ins>` : '<span class="todo-hint">(removed)</span>';
  return `<div class="seen-diff-row"><span class="seen-diff-field">${field}</span> ${was} → ${now}</div>`;
}

export const DIFF_OPEN_KEY = 'outis-what-changed-open-v1';

/** Remembered "What changed" state (false = folded). */
export function diffOpen() {
  return Storage.getBool(DIFF_OPEN_KEY, false);
}

let _diffWatch = false;
/** Keep the user's open / fold choice of every shared "What changed" (data-diff-own: caller keeps its own). */
export function watchDiffToggles() {
  if (_diffWatch || typeof document === 'undefined') return;
  _diffWatch = true;
  document.addEventListener('toggle', (e) => {
    const d = e.target;
    if (d?.matches?.('details.seen-diff') && !d.hasAttribute('data-diff-own')) Storage.setBool(DIFF_OPEN_KEY, d.open);
  }, true);
}

/** Folded "What changed" as markup ('' when no diff rows). opts: labels ({field: label}),
 * open (true / false: the caller keeps its own state; null: the remembered choice). */
export function diffBlockHtml(diff, { labels = {}, open = null } = {}) {
  const rows = Array.isArray(diff) ? diff.filter(r => r && r.field) : [];
  if (!rows.length) return '';
  const own = open !== null && open !== undefined;
  if (!own) watchDiffToggles();
  const isOpen = own ? !!open : diffOpen();
  return `<details class="fold seen-diff"${own ? ' data-diff-own' : ''}${isOpen ? ' open' : ''}><summary>What changed</summary>`
    + `<div class="seen-diff-body">${rows.map(r => _rowHtml(r, labels)).join('')}</div></details>`;
}

/** Folded "What changed" element (null when no diff rows). */
export function diffBlock(diff, opts = {}) {
  const html = diffBlockHtml(diff, opts);
  if (!html) return null;
  const t = document.createElement('template');
  t.innerHTML = html;
  return t.content.firstElementChild;
}


export const KNOWLEDGE_LISTS = Object.freeze([
  { list: 'wiki', window: 'library', noun: ['wiki page', 'wiki pages'] },
  { list: 'documents', window: 'library', noun: ['document', 'documents'] },
  { list: 'memory', window: 'memory', noun: ['memory', 'memories'] },
  { list: 'entities', window: 'entities', noun: ['entity', 'entities'] },
  { list: 'skills', window: 'skills', noun: ['skill', 'skills'] },
]);
const BADGE_SOURCE = 'new';
const COUNTS_EVENT = 'outis:seen-counts';
const COUNTS_DEBOUNCE_MS = 1500;

/** "3 wiki pages" / "1 memory". */
export function nounCount(l, n) { return `${n} ${l.noun[n === 1 ? 0 : 1]}`; }

let _last = { counts: {}, areas: {} };
let _inflight = null;
let _watched = false;

function _drawBadges(counts) {
  const per = new Map();
  for (const l of KNOWLEDGE_LISTS) {
    const w = per.get(l.window) || { n: 0, parts: [] };
    const n = Number(counts[l.list]) || 0;
    if (n) { w.n += n; w.parts.push(nounCount(l, n)); }
    per.set(l.window, w);
  }
  for (const [win, w] of per) {
    setWindowBadge(win, w.n ? { count: w.n, title: `New since you last looked: ${w.parts.join(', ')}` } : null, BADGE_SOURCE);
  }
}

function _watch(areas) {
  if (_watched || typeof window === 'undefined') return;
  _watched = true;
  const soon = debounce(() => { if (!document.hidden) seenCounts.refresh(); }, COUNTS_DEBOUNCE_MS);
  for (const area of new Set(KNOWLEDGE_LISTS.map(l => areas[l.list] || l.list))) {
    subscribe(area, (ping) => { if (!upkeepOnly(ping)) soon(); });
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden && !covers()) soon(); });
  window.addEventListener('outis:chat-busy-change', (e) => { if (!e.detail?.active) soon(); });
}

export const seenCounts = {
  /** Last {counts, areas}. */
  get: () => _last,
  /** GET /api/seen once at a time; window badges redrawn, `outis:seen-counts` {counts} sent. */
  refresh() {
    if (_inflight) return _inflight;
    _inflight = seenApi.counts().then((res) => {
      _last = res;
      _drawBadges(res.counts);
      _watch(res.areas);
      try { window.dispatchEvent(new CustomEvent(COUNTS_EVENT, { detail: { counts: res.counts } })); } catch (_) { /* no window */ }
      return res;
    }).catch(() => _last).finally(() => { _inflight = null; });
    return _inflight;
  },
  refreshSoon: debounce(() => { seenCounts.refresh(); }, CHANGE_DEBOUNCE_MS),
  /** fn({counts}) after each refresh; returns off(). */
  onChange(fn) {
    const h = e => fn(e.detail || {});
    window.addEventListener(COUNTS_EVENT, h);
    return () => window.removeEventListener(COUNTS_EVENT, h);
  },
};

function _lookedAt(list, id) {
  if (!id || !(Number(_last.counts?.[list]) > 0)) return;
  seenApi.mark(list, [id]).catch(() => { /* next load shows the truth */ });
}

if (typeof document !== 'undefined' && typeof window !== 'undefined') {
  window.addEventListener('outis:document-shown', e => _lookedAt('documents', e.detail?.id));
  window.addEventListener('outis:vault-page-open', (e) => {
    if (e.detail?.path) _counted(seenApi.viewed('wiki', [e.detail.path])).catch(() => {});
  });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => seenCounts.refresh(), { once: true });
  else seenCounts.refresh();
}

export default { seenApi, seenCounts, newSinceBar, seenMarkHtml, diffBlock, diffBlockHtml, diffOpen, watchDiffToggles, sinceText, countText, nounCount,
  KNOWLEDGE_LISTS };
