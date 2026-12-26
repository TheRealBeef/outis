// Toast position, dwell, history behind bell. - Position: Settings > Notifications > Toasts, per browser; bottom
// toast rises above obstacles. - Dwell: read time by length; pauses on hover, hold, focus. - History: newest
// first, capped TOAST_HISTORY_MAX, per user. Actions valid until TTL or run; replays ({ kind, args }) survive
// reload, else shown disabled with reason. - Phone bottom: compact above composer, chat padded; capped
// PHONE_BOTTOM_MAX_MS. - Bell: the inbox (#top-inbox) folds this history as "Your recent actions" under its
// Notifications section (notify/feed.js); a missed toast adds the Inbox dot, never a number. ui.js calls
// present(el, info, hide) / finish(reason). No import of ui.js.

import { registerEscapeLayer } from '../window/escMenuStack.js';
import { scopedKey, dropUnscoped } from '../boot/userScope.js';
import { fmtWhen } from './fmtTime.js';
import { icon } from './icons.js';
import { apiJson } from '../boot/http.js';
import { el } from './dom.js';
import Storage from '../boot/storage.js';
import { clamp, placeNear } from './placement.js';
import { cowOn, setCowOn, cowStorageChanged, placeCow, hidePeek } from './toastCow.js';

let _inbox = null;
export function registerInboxChrome(chrome) {
  _inbox = chrome && typeof chrome === 'object' ? chrome : null;
}

export const TOAST_POSITIONS = ['bottom-center', 'bottom-right', 'top-right', 'top-center'];
export const TOAST_DEFAULT_POSITION = 'bottom-center';
export const TOAST_HISTORY_MAX = 60;
export const TOAST_ACTION_TTL_MS = 10 * 60 * 1000;
export const SEEN_MS = 1500;
export const TOAST_MAX_PAUSE_MS = 2 * 60 * 1000;
export const TOAST_REPLAY_TTL_MS = 7 * 24 * 60 * 60 * 1000;
export const UNDO_TOAST_MS = 8000;
export const TOAST_QUEUED_MS = 3000;
export const PHONE_BOTTOM_MAX_MS = { plain: 4000, actions: 6000 };
const REPLAY_ARGS_MAX = 2000;
const MIN_INFO_MS = 2500;
const MIN_WARNING_MS = 8000;
const MIN_ERROR_MS = 9000;
const READ_MS_PER_CHAR = 55;
const MAX_READ_MS = 12000;
const COALESCE_MS = 2000;
const PHONE_MAX = 768;
const EDGE = 16;
const EDGE_PHONE = 12;
const GAP = 8;
const DOCK_PANELS = '.autonomy-panel:not([hidden]), .plan-rail-open > .plan-rail-panel';
// Open menus / popovers: toast moves above one it would cover (re-placed every 250 ms while shown).
const OPEN_MENUS = '.app-context-menu, .dropdown.show, .session-dropdown-menu, .session-folder-submenu, .email-card-dropdown, '
  + '.cal-event-dropdown, .memory-sort-menu:not([hidden]), [role="menu"]';

const POS_KEY = 'outis-toast-position';
const BELL_KEY = 'outis-toast-bell';
const HIST_BASE = 'outis-toast-history';
const _histKey = () => scopedKey(HIST_BASE);

const CLOSE_ICON = icon('x', { size: 12 });


/** Toast dwell (ms): caller's duration raised to read time; longer floor for warn/error. */
export function dwellFor(msg, duration, kind = 'info') {
  const len = String(msg || '').length;
  const read = Math.min(MAX_READ_MS, 1200 + len * READ_MS_PER_CHAR);
  const floor = kind === 'error' ? MIN_ERROR_MS : kind === 'warning' ? MIN_WARNING_MS : MIN_INFO_MS;
  return Math.max(Number(duration) || 0, floor, read);
}

/** Ended toast counts as seen (no badge).
 *  `s`: { reason, visibleMs, elapsedMs, hovered, interacted, focused, focusedAtShow }. */
export function wasSeen(s) {
  if (s.hovered || s.interacted) return true;
  if (['close', 'action', 'swipe'].includes(s.reason)) return true;
  if (s.visibleMs >= SEEN_MS) return true;
  if (s.focusedAtShow && s.elapsedMs > 0 && s.elapsedMs < SEEN_MS && s.visibleMs >= s.elapsedMs * 0.9) return true;
  if (s.reason === 'replaced' || s.reason === 'hidden') {
    if (s.elapsedMs > 0) return s.visibleMs >= s.elapsedMs * 0.9;
    return !!s.focused;
  }
  return false;
}

/** Add `entry` newest first; identical repeat updates last row; capped at `max`. */
export function addEntry(items, entry, max = TOAST_HISTORY_MAX) {
  const top = items[0];
  if (top && top.msg === entry.msg && top.kind === entry.kind && entry.at - top.at < COALESCE_MS) {
    const merged = { ...top, ...entry, id: entry.id, count: (top.count || 1) + 1 };
    return [merged, ...items.slice(1)].slice(0, max);
  }
  return [entry, ...items].slice(0, max);
}

export function normalizePosition(v) {
  return TOAST_POSITIONS.includes(v) ? v : TOAST_DEFAULT_POSITION;
}


function _set(key, val) {
  if (val == null) Storage.remove(key);
  else Storage.set(key, val);
}

let _items = [];
let _loaded = false;
let _seq = 0;
const _live = new Map();

function _load() {
  if (_loaded) return;
  _loaded = true;
  try {
    const raw = Storage.get(_histKey());
    const data = raw ? JSON.parse(raw) : null;
    if (data && Array.isArray(data.items)) {
      _items = data.items.filter(e => e && typeof e.msg === 'string' && Number.isFinite(e.at))
        .slice(0, TOAST_HISTORY_MAX)
        .map(e => ({ id: String(e.id || ''), msg: e.msg.slice(0, 2000), kind: ['error', 'warning'].includes(e.kind) ? e.kind : 'info',
          at: e.at, source: String(e.source || '').slice(0, 80), seen: e.seen !== false, count: e.count || 1,
          labels: Array.isArray(e.labels) ? e.labels.slice(0, 4).map(String) : [],
          replays: Array.isArray(e.replays) ? e.replays.slice(0, 4).map(_cleanReplay) : [] }));
    }
  } catch (_) { _items = []; }
}


const _replayRunners = new Map();
const _REPLAY_MODULES = {
  'trash-restore': '../../data/trash.js', 'trash-open': '../../data/trash.js',
  'chat-grant-restore': '../../trust/grants.js',
  'trust-undo': '../../trust/review.js',
  'vault-entry-restore': '../../trust/keyVault.js',
  'todo-reopen': '../../tasks/index.js?v=20261027b9',
  'todo-column-restore': '../../tasks/index.js?v=20261027b9',
  'todo-folder-restore': '../../tasks/index.js?v=20261027b9',
  'system-review-open': '../../automations/index.js?v=20261027b9',
};

const _str = (v, max = 1000) => (typeof v === 'string' && v && v.length <= max ? v : '');
const _BUILTIN_REPLAYS = {
  'open-page': (a) => {
    const path = _str(a?.path);
    const m = globalThis.libraryModule;
    if (!path || !m?.openPage) return path ? false : null;
    m.openPage(path, _str(a?.id, 200) || undefined);
    return true;
  },
  'open-trust': (a) => {
    const detail = {};
    if (_str(a?.store, 40) && _str(a?.id, 400)) { detail.store = a.store; detail.id = a.id; }
    else if (_str(a?.view, 40)) detail.view = a.view;
    globalThis.dispatchEvent?.(new CustomEvent('outis:open-trust', { detail }));
    return true;
  },
  'open-settings': (a) => {
    const m = globalThis.adminModule;
    if (typeof m?.open !== 'function') return false;
    m.open(_str(a?.tab, 60) || undefined);
    return true;
  },
  'vault-undo': async (a) => {
    const job = _str(a?.job, 200);
    if (!job) return null;
    const ui = globalThis.uiModule;
    let u;
    try {
      u = await apiJson('/api/vault/undo', { body: { job }, fallback: 'server error' });
    } catch (e) {
      if (!e.status) { ui?.showError?.('Could not undo: offline'); return false; }
      ui?.showError?.(`Could not undo: ${e.message}`);
      return e.status >= 500 ? false : null;
    }
    ui?.showToast?.(u.conflicts ? 'The page was changed since; left as it is' : 'Undone', { history: false });
    return true;
  },
};
for (const [kind, run] of Object.entries(_BUILTIN_REPLAYS)) _replayRunners.set(kind, run);

/** Register replayable toast action `run(args)`.
 *  Spent once run, unless it resolves false or rejects with non-404 `status`. */
export function registerToastReplay(kind, run) {
  if (typeof kind === 'string' && kind && typeof run === 'function') _replayRunners.set(kind, run);
}

const _knownReplay = (kind) => _replayRunners.has(kind) || Object.prototype.hasOwnProperty.call(_REPLAY_MODULES, kind);

function _cleanReplay(r) {
  if (!r || typeof r !== 'object' || typeof r.kind !== 'string' || !r.kind || r.kind.length > 40) return null;
  let args = null;
  try {
    const json = JSON.stringify(r.args ?? null);
    if (json.length > REPLAY_ARGS_MAX) return null;
    args = JSON.parse(json);
  } catch (_) { return null; }
  const until = Number(r.until);
  return { kind: r.kind, args, until: Number.isFinite(until) ? until : 0, used: !!r.used };
}

/** Replay of a present() action, with valid-until time. */
function _replayFor(a, now, bound) {
  const r = a && a.replay;
  if (!r || typeof r.kind !== 'string' || !_knownReplay(r.kind)) return null;
  const ttl = Number.isFinite(r.ttl) && r.ttl > 0 ? r.ttl : TOAST_REPLAY_TTL_MS;
  return _cleanReplay({ kind: r.kind, args: r.args, until: now + (bound != null ? Math.min(ttl, bound) : ttl) });
}

const _replayValid = (r) => !!(r && !r.used && Date.now() <= r.until && _knownReplay(r.kind));

async function _runReplay(r) {
  let run = _replayRunners.get(r.kind);
  if (!run && _REPLAY_MODULES[r.kind]) {
    await import(_REPLAY_MODULES[r.kind]);
    run = _replayRunners.get(r.kind);
  }
  if (!run) throw new Error('This action is no longer available');
  return run(r.args);
}

/** History row actions: live ones while valid, else stored replays (disabled with why). */
function _rowActions(e) {
  const live = _actionsFor(e);
  if (live.length) return live.map(a => ({ label: a.label, fn: a.fn, live: true }));
  const l = _live.get(e.id);
  return (e.labels || []).map((label, i) => {
    const r = (e.replays || [])[i] || null;
    if (_replayValid(r)) return { label, replay: r };
    return { label, replay: null, why: disabledReason(r, { used: !!l?.used, thisLoad: !!l }) };
  });
}

/** Why a history action is disabled. `r`: stored replay or null. */
export function disabledReason(r, { used = false, thisLoad = false } = {}) {
  if (used || r?.used) return 'Already done';
  if (r && Date.now() > r.until) return 'Expired';
  if (r) return 'No longer available';
  return thisLoad ? 'Expired' : 'Not kept after a reload';
}

function _save() {
  _set(_histKey(), JSON.stringify({ v: 1, items: _items }));
}

export function history() {
  _load();
  return _items.map(e => ({ ...e, live: _actionsFor(e).length > 0,
    replayable: (e.replays || []).filter(_replayValid).length }));
}
export function unseenCount() { _load(); return _items.filter(e => !e.seen).length; }

function _actionsFor(e) {
  const l = _live.get(e.id);
  if (!l || l.used || Date.now() > l.until) return [];
  return l.actions;
}

function _markAllSeen() {
  let changed = false;
  for (const e of _items) if (!e.seen) { e.seen = true; changed = true; }
  if (changed) { _save(); _renderBell(); }
}

/** Clear history (Undo restores). Returns cleared rows. */
export function clearHistory() {
  _load();
  const before = _items;
  _items = [];
  _save();
  _renderBell();
  return before;
}

function _restoreHistory(rows) {
  const ids = new Set(_items.map(e => e.id));
  _items = [..._items, ...rows.filter(e => !ids.has(e.id))].sort((a, b) => b.at - a.at).slice(0, TOAST_HISTORY_MAX);
  _save();
  _renderBell();
}


let _memPos;
let _memBell;
export function getPosition() { return normalizePosition(_memPos !== undefined ? _memPos : Storage.get(POS_KEY)); }
export function setPosition(v) {
  const p = normalizePosition(v);
  _memPos = p;
  _set(POS_KEY, p === TOAST_DEFAULT_POSITION ? null : p);
  _applyPosition();
  return p;
}
export function bellOn() { return _memBell !== undefined ? _memBell : Storage.get(BELL_KEY) !== 'off'; }
export function setBellOn(on) {
  _memBell = !!on;
  _set(BELL_KEY, on ? null : 'off');
  _renderBell();
}

function _toastEl() { return typeof document !== 'undefined' ? document.getElementById('toast') : null; }

function _phone() { return (globalThis.innerWidth || 1024) <= PHONE_MAX; }

function _keyboardInset() {
  const vv = globalThis.visualViewport;
  if (!vv || Math.abs((vv.scale || 1) - 1) > 0.01) return 0;
  return Math.max(0, Math.round(globalThis.innerHeight - (vv.offsetTop + vv.height)));
}

function _applyPosition() {
  const el = _toastEl();
  if (!el) return;
  const pos = getPosition();
  const cow = cowOn();
  for (const p of TOAST_POSITIONS) el.classList.toggle(`toast-pos-${p}`, !cow && p === pos);
  place(el);
}

/** Toast at the bottom of the screen: from the cow, or a bottom position. */
function _low() { return cowOn() || getPosition().startsWith('bottom'); }

/** Lay out toast for chosen position. */
export function place(el = _toastEl()) {
  if (!el || typeof document === 'undefined') return;
  const pos = getPosition();
  const vw = globalThis.innerWidth || document.documentElement.clientWidth || 0;
  const vh = globalThis.innerHeight || 0;
  const phone = _phone();
  const edge = phone ? EDGE_PHONE : EDGE;
  el.style.left = ''; el.style.right = ''; el.style.maxWidth = '';
  el.style.removeProperty('--toast-x');
  el.style.removeProperty('--toast-bottom');
  const avoid = [];
  for (const m of document.querySelectorAll(`${DOCK_PANELS}, ${OPEN_MENUS}`)) {
    if (m.closest('.hidden, [hidden]')) continue;
    const r = m.getBoundingClientRect();
    if (r.width && r.height) avoid.push(r);
  }
  if (placeCow(el, { hi: vw, kbd: _keyboardInset(), avoid })) return;
  const center = pos.endsWith('center');
  if (!pos.startsWith('bottom')) return;
  const w = el.offsetWidth || Math.min(420, vw - 2 * edge);
  const left = center ? (vw - w) / 2 : vw - edge - w;
  const span = { left, right: left + w };
  let bottom = edge + _keyboardInset();
  const list = [];
  try { list.push(...(globalThis.floatStack?.obstacles?.() || [])); } catch (_) { /* layout helper missing */ }
  const stack = document.getElementById('float-stack');
  if (stack && stack.children.length) {
    const r = stack.getBoundingClientRect();
    if (r.width && r.height) list.push({ rect: r });
  }
  for (const p of document.querySelectorAll(DOCK_PANELS)) {
    const r = p.getBoundingClientRect();
    if (r.width && r.height) list.push({ rect: r });
  }
  // Menus: only one the toast would overlap
  const h = el.offsetHeight || 40;
  for (const m of document.querySelectorAll(OPEN_MENUS)) {
    if (m.closest('.hidden, [hidden]')) continue;
    const r = m.getBoundingClientRect();
    if (r.width && r.height && r.bottom > vh - bottom - h - GAP && r.top < vh - bottom) list.push({ rect: r });
  }
  for (const o of list) {
    const r = o.rect;
    if (!(r.left < span.right && span.left < r.right)) continue;
    const need = Math.round(vh - r.top + GAP);
    if (vh - need - edge < 80) continue;
    bottom = Math.max(bottom, need);
  }
  el.style.setProperty('--toast-bottom', `${bottom}px`);
  if (_cur && _cur.el === el) _reserveChat(el, bottom);
}

let _reserve = null;
function _lastShown(hist) {
  for (let n = hist.lastElementChild; n; n = n.previousElementSibling) {
    if (n.getBoundingClientRect().height > 0) return n;
  }
  return null;
}
function _reserveChat(el, bottom) {
  const hist = document.getElementById('chat-history');
  if (!_cur || !_phone() || cowOn() || !getPosition().startsWith('bottom') || !hist || !el.classList.contains('show')) {
    _releaseChat();
    return;
  }
  const hr = hist.getBoundingClientRect();
  const er = el.getBoundingClientRect();
  if (!hr.height || !(er.left < hr.right && hr.left < er.right)) { _releaseChat(); return; }
  const top = (globalThis.innerHeight || 0) - bottom - el.offsetHeight;
  const need = Math.max(0, Math.round(hr.bottom - top + GAP));
  if (_reserve && _reserve.hist !== hist) _releaseChat();
  if (!need) { _releaseChat(); return; }
  if (_reserve && Math.abs(_reserve.px - need) < 2) return;
  if (!_reserve) _reserve = { hist, px: 0, shift: 0 };
  _reserve.px = need;
  // a spacer (29-toasts.css), not padding: padding would hold the log's height when the viewport shrinks
  hist.style.setProperty('--toast-reserve', `${need}px`);
  hist.classList.add('toast-reserved');
  const last = _lastShown(hist);
  const covered = last ? Math.min(last.getBoundingClientRect().bottom, hr.bottom) - top + GAP : 0;
  if (covered > 0) {
    const was = hist.scrollTop;
    hist.scrollTop = was + Math.round(covered);
    _reserve.shift += hist.scrollTop - was;
  }
}
function _releaseChat() {
  if (!_reserve) return;
  const { hist, shift } = _reserve;
  _reserve = null;
  // Read scroll before the spacer goes (clamp would shift chat).
  const st = hist.scrollTop;
  hist.style.removeProperty('--toast-reserve');
  hist.classList.remove('toast-reserved');
  if (shift > 0) hist.scrollTop = Math.max(0, st - shift);
}


let _cur = null;
let _tick = null;
let _wired = false;

function _focusedVisible() {
  try { return document.visibilityState === 'visible' && document.hasFocus(); } catch (_) { return false; }
}

function _wire(el) {
  if (_wired || !el) return;
  _wired = true;
  const hoverable = () => !_phone() && globalThis.matchMedia?.('(hover: hover)')?.matches !== false;
  document.addEventListener('pointermove', (e) => {
    if (!_cur || e.pointerType !== 'mouse' || !hoverable()) return;
    const r = el.getBoundingClientRect();
    const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
    _setHold('hover', inside);
  }, { passive: true });
  el.addEventListener('touchstart', () => _setHold('touch', true), { passive: true });
  el.addEventListener('touchend', () => _setHold('touch', false));
  el.addEventListener('touchcancel', () => _setHold('touch', false));
  el.addEventListener('focusin', () => { _setHold('focus', true); _escOn(el); });
  el.addEventListener('focusout', (e) => { if (!el.contains(e.relatedTarget)) { _setHold('focus', false); _escOff(); } });
  globalThis.addEventListener?.('resize', () => { if (_cur) place(el); });
}

// Escape with focus in the toast dismisses it (top of the Escape stack while focused).
let _escUnreg = null;
function _escOn(el) {
  if (_escUnreg) return;
  _escUnreg = registerEscapeLayer(() => {
    _escUnreg = null;
    if (!_cur) return;
    const hide = _cur.hide;
    finish('close');
    try { hide?.(); } catch (_) { /* ui.js hides */ }
  }, () => {
    const on = !!_cur && el.contains(document.activeElement);
    if (!on) _escUnreg = null;
    return on;
  });
}
function _escOff() { const u = _escUnreg; _escUnreg = null; u?.(); }

function _setHold(kind, on) {
  if (!_cur) return;
  const holds = _cur.holds || (_cur.holds = new Set());
  if (on === holds.has(kind)) return;
  if (on) { holds.add(kind); _cur.hovered = true; } else holds.delete(kind);
  if (holds.size) _pause(); else _resume();
}

function _pause() {
  if (!_cur || _cur.paused) return;
  _cur.paused = true;
  _cur.pauseStart = Date.now();
  clearTimeout(_cur.timer);
  _cur.remaining = Math.max(0, _cur.remaining - (Date.now() - _cur.started));
  _cur.timer = setTimeout(() => { if (_cur) { _cur.holds?.clear(); _cur.paused = false; _expire(); } },
    clamp(_cur.deadline - Date.now(), 0, TOAST_MAX_PAUSE_MS - _cur.pausedMs));
}

function _resume() {
  if (!_cur || !_cur.paused) return;
  _cur.paused = false;
  _cur.pausedMs += Date.now() - _cur.pauseStart;
  clearTimeout(_cur.timer);
  _cur.started = Date.now();
  _cur.remaining = Math.max(0, Math.min(Math.max(_cur.remaining, 1500), _cur.deadline - Date.now()));
  _cur.timer = setTimeout(_expire, _cur.remaining);
}

/** Something waits behind the visible toast: it stays at most `ms` more from now (a hover still holds it). */
export function hurry(ms = TOAST_QUEUED_MS) {
  if (!_cur) return;
  if (_cur.paused) { _cur.remaining = Math.min(_cur.remaining, ms); return; }
  const left = Math.max(0, _cur.remaining - (Date.now() - _cur.started));
  if (left <= ms) return;
  clearTimeout(_cur.timer);
  _cur.started = Date.now();
  _cur.remaining = ms;
  _cur.timer = setTimeout(_expire, ms);
}

function _expire() {
  if (!_cur) return;
  const hide = _cur.hide;
  finish('timeout');
  try { hide?.(); } catch (_) { /* ui.js hides */ }
}

function _sampleVisible() {
  if (!_cur) return;
  const now = Date.now();
  if (_focusedVisible()) _cur.visibleMs += now - _cur.lastTick;
  _cur.lastTick = now;
  if (_low()) place(_cur.el);
}

/**
 * Toast shown. info: { msg, kind ('info' | 'warning' | 'error'),
 * duration, source, actions: [{ label, fn }], actionTtl, history (false: not stored) }.
 * `hide` removes it (ui.js). Returns dwell (ms).
 */
export function present(el, info = {}, hide = null) {
  _load();
  if (_cur) finish('replaced');
  _wire(el);
  _applyPosition();
  const kind = ['error', 'warning'].includes(info.kind) ? info.kind : 'info';
  const msg = String(info.msg || '');
  const dwell = dwellFor(msg, info.duration, kind);
  const now = Date.now();
  const actions = (info.actions || []).filter(a => a && a.label && typeof a.fn === 'function');
  const bound = actions.length && Number.isFinite(info.actionTtl) && info.actionTtl > 0 ? info.actionTtl : null;
  // Action toast never outlives caller's bound
  let shown = bound != null ? Math.min(dwell, bound) : dwell;
  if (info.queued) shown = Math.min(shown, TOAST_QUEUED_MS);
  if (el && kind === 'info' && _phone() && _low()) {
    shown = Math.min(shown, actions.length ? PHONE_BOTTOM_MAX_MS.actions : PHONE_BOTTOM_MAX_MS.plain);
  }
  let entry = info.entryId ? (_items.find(e => e.id === info.entryId) || null) : null;
  if (entry) {
    entry.seen = true;
    if (actions.length && !_live.get(entry.id)?.used) _live.set(entry.id, { actions, until: now + (bound != null ? bound : Math.max(TOAST_ACTION_TTL_MS, dwell)) });
    _save();
  } else if (info.history !== false && msg) {
    let source = String(info.source || '');
    if (!source) { try { source = globalThis.appFocus?.current?.()?.label || ''; } catch (_) { source = ''; } }
    entry = { id: `t${now.toString(36)}${(++_seq).toString(36)}`, msg: msg.slice(0, 2000), kind, at: now,
      source: source.slice(0, 80), seen: true, count: 1, labels: actions.map(a => String(a.label)),
      replays: actions.map(a => _replayFor(a, now, bound)) };
    _items = addEntry(_items, entry);
    entry = _items[0];
    if (actions.length) {
      _live.set(entry.id, { actions, until: now + (bound != null ? bound : Math.max(TOAST_ACTION_TTL_MS, dwell)) });
    }
    _save();
  }
  _cur = { entry, el, hide, remaining: shown, started: now, timer: null, paused: false, pauseStart: 0,
    pausedMs: 0, visibleMs: 0, lastTick: now, hovered: false, interacted: false, shownAt: now,
    focusedAtShow: _focusedVisible(),
    deadline: bound != null ? now + bound : Infinity };
  _cur.timer = setTimeout(_expire, shown);
  clearInterval(_tick);
  _tick = setInterval(_sampleVisible, 250);
  if (el) {
    el.classList.toggle('toast-compact', _phone() && _low());
    place(el);
  }
  _renderBell();
  return shown;
}

/** Toast waiting in ui.js's queue: in history now (like a shown one); returns its entry id.
 *  present({entryId}) reuses the row when it shows; dropped(id) settles it if it never does. */
export function record(info = {}) {
  if (info.history === false || !info.msg) return null;
  _load();
  const kind = ['error', 'warning'].includes(info.kind) ? info.kind : 'info';
  const msg = String(info.msg);
  const now = Date.now();
  const actions = (info.actions || []).filter(a => a && a.label && typeof a.fn === 'function');
  const bound = actions.length && Number.isFinite(info.actionTtl) && info.actionTtl > 0 ? info.actionTtl : null;
  let source = String(info.source || '');
  if (!source) { try { source = globalThis.appFocus?.current?.()?.label || ''; } catch (_) { source = ''; } }
  const entry = { id: `t${now.toString(36)}${(++_seq).toString(36)}`, msg: msg.slice(0, 2000), kind, at: now,
    source: source.slice(0, 80), seen: true, count: 1, labels: actions.map(a => String(a.label)),
    replays: actions.map(a => _replayFor(a, now, bound)) };
  _items = addEntry(_items, entry);
  const id = _items[0].id;
  if (actions.length) {
    _live.set(id, { actions, until: now + (bound != null ? bound : Math.max(TOAST_ACTION_TTL_MS, dwellFor(msg, info.duration, kind))) });
  }
  _save();
  _renderBell();
  return id;
}

/** Recorded (queued) toast whose action already ran, e.g. from the bell: its buttons render disabled. */
export function spent(id) {
  if (!id) return false;
  _load();
  if (_live.get(id)?.used) return true;
  const row = _items.find(e => e.id === id);
  return !!(row && Array.isArray(row.replays) && row.replays.length && row.replays.every(r => r?.used));
}

/** Queued toast never shown (queue full / expired): seen only when the page was in view, as a replaced one. */
export function dropped(id) {
  if (!id) return;
  _load();
  const row = _items.find(e => e.id === id);
  if (row && !_focusedVisible()) { row.seen = false; _save(); }
  _renderBell();
}

/** Toast going away: 'close' | 'action' | 'swipe' |
 *  'hidden' (code) | 'timeout' | 'replaced'. Visuals stay with ui.js. */
export function finish(reason = 'hidden') {
  if (!_cur) return;
  const c = _cur;
  _cur = null;
  _releaseChat();
  hidePeek();
  _escOff();
  clearTimeout(c.timer);
  clearInterval(_tick);
  _tick = null;
  const now = Date.now();
  if (_focusedVisible()) c.visibleMs += now - c.lastTick;
  if (reason === 'action' && c.entry) { const l = _live.get(c.entry.id); if (l) l.used = true; _markUsed(c.entry.id); }
  if (c.entry) {
    const seen = wasSeen({ reason, visibleMs: c.visibleMs, elapsedMs: now - c.shownAt, hovered: c.hovered,
      interacted: c.interacted, focused: _focusedVisible(), focusedAtShow: c.focusedAtShow });
    const row = _items.find(e => e.id === c.entry.id);
    if (row && !seen) { row.seen = false; _save(); }
  }
  _renderBell();
}

/** Entry action ran: its stored replays spent too. */
function _markUsed(id, only = null) {
  const row = _items.find(e => e.id === id);
  if (!row || !Array.isArray(row.replays)) return;
  let changed = false;
  row.replays.forEach((r) => { if (r && !r.used && (only == null || r === only)) { r.used = true; changed = true; } });
  if (changed) _save();
}

/** Replay failed transiently: offered again. */
function _unmarkUsed(id, r) {
  const row = _items.find(e => e.id === id);
  if (!row || !Array.isArray(row.replays) || !row.replays.includes(r) || !r.used) return;
  r.used = false;
  _save();
  if (_pop) _renderPop();
  _renderBell();
}

/** Toast action ran (before finish('action')). */
export function interacted() { if (_cur) _cur.interacted = true; }


let _pop = null;
let _popUnreg = null;
let _newIds = new Set();

function _renderBell() {
  if (typeof document === 'undefined') return;
  const on = bellOn();
  const n = unseenCount();
  try { globalThis.dispatchEvent?.(new CustomEvent('outis:toast-unseen', { detail: { unseen: on ? n : 0, on } })); } catch (_) {}
  if (_popSig() !== _shownSig) _rerender();
}

function _rerender() {
  if (_pop) { _renderPop(); return; }
  if (_inbox?.shown?.()) { _shownSig = _popSig(); _inbox.rerender?.(); }
}

/** Inbox opened: rows not seen yet are this opening's "missed" ones; all turn seen. */
export function inboxOpened() {
  _load();
  _newIds = new Set(_items.filter(e => !e.seen).map(e => e.id));
  _shownSig = _popSig();
  _markAllSeen();
}

/** Inbox closed: the missed marks go. */
export function inboxClosed() { _newIds = new Set(); }

let _shownSig = null;
function _popSig() {
  return _items.map(e => `${e.id}:${e.count}:${_actionsFor(e).length}:${(e.replays || []).filter(_replayValid).length}:${_newIds.has(e.id) ? 1 : 0}`).join('|');
}

export function closeBell() {
  if (!_pop) return;
  _pop.remove();
  _pop = null;
  if (_popUnreg) { _popUnreg(); _popUnreg = null; }
  document.removeEventListener('mousedown', _outside, true);
  document.removeEventListener('touchstart', _outside, true);
  document.getElementById('top-inbox')?.setAttribute('aria-expanded', 'false');
  _newIds = new Set();
}

function _outside(e) {
  if (!_pop || _pop.contains(e.target)) return;
  if (e.target.closest?.('#top-inbox, #toast')) return;
  closeBell();
}

export function toggleBell(anchor) {
  if (_pop) { closeBell(); return; }
  openBell(anchor);
}

let _anchor = null;
export function openBell(anchor = document.getElementById('top-inbox')) {
  if (_inbox?.open) { _inbox.open(anchor); return; }
  closeBell();
  _anchor = anchor;
  _load();
  _newIds = new Set(_items.filter(e => !e.seen).map(e => e.id));
  _pop = el('div', 'needs-you-pop toast-bell-pop');
  _pop.id = 'toast-bell-pop';
  _pop.setAttribute('role', 'dialog');
  _pop.setAttribute('aria-label', 'Notifications');
  _pop.tabIndex = -1;
  document.body.appendChild(_pop);
  _markAllSeen();
  if (!_pop.childNodes.length) _renderPop();
  _placePop(anchor);
  anchor?.setAttribute('aria-expanded', 'true');
  _popUnreg = registerEscapeLayer(() => { _popUnreg = null; closeBell(); }, () => !!_pop);
  document.addEventListener('mousedown', _outside, true);
  document.addEventListener('touchstart', _outside, true);
  _pop.focus({ preventScroll: true });
}

function _placePop(anchor) {
  if (anchor?.getClientRects?.().length) placeNear(anchor, _pop, { align: 'end', gap: 6, flip: false });
}

function _when(at) {
  return fmtWhen(at);
}

let _renderSeq = 0;
async function _renderPop() {
  if (!_pop) return;
  const pop = _pop;
  const seq = ++_renderSeq;
  _shownSig = _popSig();
  const refocus = keepFocus(pop);
  const scroll = pop.querySelector('.needs-you-pop-body')?.scrollTop || 0;
  const wasOpen = pop.querySelector('.toast-bell-fold')?.open;
  pop.textContent = '';
  const head = el('div', 'needs-you-pop-head');
  head.appendChild(el('span', 'needs-you-pop-title', 'Notifications'));
  const tools = el('span', 'toast-bell-tools');
  const close = el('button', 'needs-you-pop-close');
  close.type = 'button';
  close.setAttribute('aria-label', 'Close');
  close.innerHTML = CLOSE_ICON;
  close.addEventListener('click', closeBell);
  tools.appendChild(close);
  head.appendChild(tools);
  pop.appendChild(head);
  const outer = el('div', 'needs-you-pop-body');
  pop.appendChild(outer);
  const fold = actionsFold({ feedRows: 0, open: wasOpen });
  if (fold) outer.appendChild(fold);
  else _emptyInto(outer, pop, seq, refocus);
  outer.scrollTop = scroll;
  refocus();
}

/** Focus keeper across a redraw of `pop`: same row + label, else the head control, else the popup. */
export function keepFocus(pop) {
  const had = pop.contains(document.activeElement) ? document.activeElement : null;
  const focusRow = had?.closest?.('.toast-bell-row')?.dataset.id || null;
  const focusLabel = had && had !== pop ? had.textContent : null;
  const focusClass = had?.classList?.contains('toast-bell-clear') ? '.toast-bell-clear'
    : had?.classList?.contains('needs-you-pop-close') ? '.needs-you-pop-close' : null;
  return () => {
    if (!had || !pop.isConnected) return;
    let t = null;
    if (focusRow) {
      const row = [...pop.querySelectorAll('.toast-bell-row')].find(r => r.dataset.id === focusRow);
      t = row && [...row.querySelectorAll('button')].find(b => b.textContent === focusLabel);
    } else if (focusClass) t = pop.querySelector(focusClass);
    if (t || document.activeElement === document.body) (t || pop).focus({ preventScroll: true });
  };
}

/** "Your recent actions": this history folded; null when the bell is off or nothing is kept. `open`: the state to
 * keep across a redraw (undefined = actionsOpenFor). */
export function actionsFold({ feedRows = 0, open } = {}) {
  _load();
  _shownSig = _popSig();
  if (!bellOn() || !_items.length) return null;
  const fold = el('details', 'fold toast-bell-fold');
  fold.open = open ?? actionsOpenFor({ missed: _newIds.size, feedRows, stored: _foldStored() });
  fold.addEventListener('toggle', () => _foldStore(fold.open));
  const sum = el('summary', 'toast-bell-fold-head');
  sum.appendChild(el('span', null, `Your recent actions (${_items.length})`));
  if (_newIds.size) sum.appendChild(el('span', 'toast-bell-missed', `${_newIds.size} missed`));
  fold.appendChild(sum);
  const tail = el('div', 'toast-bell-fold-tools');
  const clear = el('button', 'toast-action-btn toast-bell-clear', 'Clear all');
  clear.type = 'button';
  clear.addEventListener('click', () => {
    const rows = clearHistory();
    const ui = globalThis.uiModule;
    ui?.undoToastFor?.(`Cleared ${rows.length} toast${rows.length === 1 ? '' : 's'}`, () => _restoreHistory(rows), { history: false });
  });
  tail.appendChild(clear);
  fold.appendChild(tail);
  const body = el('div', 'toast-bell-list');
  body.setAttribute('role', 'list');
  body.setAttribute('aria-label', 'Your recent actions');
  fold.appendChild(body);
  for (const e of _items) {
    const row = el('div', `toast-bell-row toast-bell-${e.kind}${_newIds.has(e.id) ? ' toast-bell-new' : ''}`);
    row.setAttribute('role', 'listitem');
    row.dataset.id = e.id;
    row.appendChild(el('div', 'toast-bell-msg', e.count > 1 ? `${e.msg} (${e.count}x)` : e.msg));
    const meta = el('div', 'toast-bell-meta');
    meta.appendChild(el('span', null, _when(e.at)));
    if (e.source) meta.appendChild(el('span', null, e.source));
    if (_newIds.has(e.id)) meta.appendChild(el('span', 'toast-bell-missed', 'missed'));
    row.appendChild(meta);
    const acts = _rowActions(e);
    if (acts.length) {
      const bar = el('div', 'toast-actions toast-bell-actions');
      for (const a of acts) {
        const b = el('button', 'toast-action-btn', a.label);
        b.type = 'button';
        if (!a.live && !a.replay) {
          const why = a.why || 'No longer available';
          b.disabled = true;
          b.title = why;
          b.setAttribute('aria-label', `${a.label}: ${why.toLowerCase()}`);
          b.dataset.why = why;
          if (!meta.querySelector('.toast-bell-why')) meta.appendChild(el('span', 'toast-bell-why', why));
          bar.appendChild(b);
          continue;
        }
        b.addEventListener('click', (ev) => {
          ev.stopPropagation();
          if (a.live) {
            const l = _live.get(e.id);
            if (!l || l.used || Date.now() > l.until) { _rerender(); return; }
            l.used = true;
            _markUsed(e.id);
            if (_cur && _cur.entry && _cur.entry.id === e.id) { const h = _cur.hide; finish('action'); h?.(); }
            try { a.fn(); } catch (err) { console.warn('toast action failed', err); }
            _rerender();
            return;
          }
          if (!_replayValid(a.replay)) { _rerender(); return; }
          const r = a.replay;
          _markUsed(e.id, r);
          Promise.resolve().then(() => _runReplay(r)).then((res) => {
            if (res === false) _unmarkUsed(e.id, r);
          }, (err) => {
            if (err?.status !== 404) _unmarkUsed(e.id, r);
            try { globalThis.uiModule?.showError?.(`${a.label} failed: ${err?.message || err}`); } catch (_) {}
          });
          _rerender();
        });
        bar.appendChild(b);
      }
      row.appendChild(bar);
    }
    body.appendChild(row);
  }
  return fold;
}

async function _emptyInto(outer, pop, seq, refocus) {
  try {
    const { emptyState } = await import('./panelStates.js');
    if (_pop !== pop || seq !== _renderSeq) return;
    outer.appendChild(emptyState({ text: 'No notifications yet.', compact: true, className: 'needs-you-empty' }));
  } catch (_) {
    outer.appendChild(el('div', 'needs-you-empty', 'No notifications yet.'));
  }
  refocus();
}

const FOLD_KEY = 'outis-inbox-actions-open';
function _foldStored() {
  try { const v = Storage.get(FOLD_KEY); return v === '1' ? true : v === '0' ? false : null; } catch (_) { return null; }
}
function _foldStore(open) { try { _set(FOLD_KEY, open ? '1' : '0'); } catch (_) {} }

/** "Your recent actions" opens by itself with missed toasts, else as last left, else when no notifications. */
export function actionsOpenFor({ missed = 0, feedRows = 0, stored = null } = {}) {
  if (missed) return true;
  if (stored !== null && stored !== undefined) return !!stored;
  return !feedRows;
}


function _wireSettings() {
  const sel = document.getElementById('set-toast-position');
  if (sel && !sel._toastWired) {
    sel._toastWired = true;
    sel.value = getPosition();
    sel.addEventListener('change', () => {
      sel.value = setPosition(sel.value);
      globalThis.uiModule?.showToast?.('Toasts show here now', { duration: 3000, history: false });
    });
  }
  const bell = document.getElementById('set-toast-bell');
  if (bell && !bell._toastWired) {
    bell._toastWired = true;
    bell.checked = bellOn();
    bell.addEventListener('change', () => setBellOn(bell.checked));
  }
  const cow = document.getElementById('set-toast-cow');
  if (cow && !cow._toastWired) {
    cow._toastWired = true;
    cow.checked = cowOn();
    cow.addEventListener('change', () => {
      setCowOn(cow.checked);
      _applyPosition();
      globalThis.uiModule?.showToast?.(cow.checked ? 'Toasts come from the cow now' : 'Toasts show here now', { duration: 3000, history: false });
    });
  }
  const reset = document.querySelector('[data-toast-reset]');
  if (reset && !reset._toastWired) {
    reset._toastWired = true;
    reset.addEventListener('click', () => {
      setPosition(TOAST_DEFAULT_POSITION);
      setBellOn(true);
      setCowOn(true);
      _applyPosition();
      if (sel) sel.value = TOAST_DEFAULT_POSITION;
      if (bell) bell.checked = true;
      if (cow) cow.checked = true;
    });
  }
}

function _start() {
  dropUnscoped([HIST_BASE]);
  _load();
  _applyPosition();
  _renderBell();
  _wireSettings();
  globalThis.addEventListener?.('storage', (e) => {
    if (e.key === null || e.key === _histKey()) { _loaded = false; _items = []; _load(); _renderBell(); }
    else if (e.key === POS_KEY) { _memPos = undefined; _applyPosition(); }
    else if (e.key === BELL_KEY) { _memBell = undefined; _renderBell(); }
    if (cowStorageChanged(e.key)) _applyPosition();
  });
  globalThis.addEventListener?.('resize', () => { if (_pop) closeBell(); });
}

if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
  globalThis.toastCenter = { openBell, closeBell, history, unseenCount, getPosition, setPosition, clearHistory, bellOn,
    cowOn, setCowOn: (on) => { setCowOn(on); _applyPosition(); } };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _start);
  else _start();
}

export default { present, record, spent, dropped, hurry, finish, interacted, place, dwellFor, wasSeen, addEntry, getPosition, setPosition,
  bellOn, setBellOn, cowOn, history, unseenCount, clearHistory, openBell, closeBell, toggleBell, registerToastReplay,
  disabledReason, actionsOpenFor, actionsFold, inboxOpened, inboxClosed, keepFocus };
