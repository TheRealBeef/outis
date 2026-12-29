// app-wide change feed (server src/app/live_events.py, GET /api/live/events). One EventSource per browser: the
// leader tab (ui/boot/tabs.js) holds it while any visible tab has a subscriber and relays pings over
// BroadcastChannel; other tabs deliver the relayed pings. Pings are {area, ids, what} only (ids null = whole
// area); subscribers refetch. Frames carry the feed cursor; a reconnect (back from a hidden spell, a drop, a new
// leader) sends ?since=<cursor> and the server replays only the areas that changed meanwhile (one resync ping
// {area, ids: null, resync: true} when it cannot). A hidden follower holds relayed pings, merged, and delivers
// them on return. So returning to the tab is one quiet round: only what changed refetches.

import tabs from './boot/tabs.js';
import { debounce } from './widgets/timing.js';

const URL_ = '/api/live/events';
const BACKOFF_MAX_MS = 30000;
const RESYNC_AREA = '*';
const TOPIC = 'live';

const _subs = new Map();
let _es = null;
let _connected = false;
let _everOpen = false;
let _missed = false;
let _cursor = '';
const _held = new Map();
let _retry = 0;
let _retryTimer = null;

export function connected() { return _connected; }

/** Pings missed while hidden or offline still arrive (catch-up from the cursor): no own refetch on return. */
export function covers() { return !!_cursor; }

function _noteCursor(c) { if (typeof c === 'string' && c) _cursor = c; }

function _hold(ping) { _merge(_held, ping); }

function _release() {
  if (!_held.size) return;
  const held = [..._held];
  _held.clear();
  if (held.some(([a]) => a === RESYNC_AREA)) { _resyncAll(); return; }
  for (const [area, slot] of held) _deliver({ area, ids: slot.ids ? [...slot.ids] : null, what: [...slot.what] });
}

/** This tab holds the browser's one feed connection (leader). */
export function holding() { return !!_es; }

function _count() { let n = 0; for (const s of _subs.values()) n += s.size; return n; }

function _setConnected(on) {
  if (_connected === on) return;
  _connected = on;
  try { window.dispatchEvent(new CustomEvent('outis:live', { detail: { connected: on } })); } catch (_) { /* old browsers */ }
}

function _call(fn, ping) {
  try { fn(ping); } catch (err) { console.warn('[live]', ping.area, err); }
}

const TURN_HOLD_MS = 2500;
const TURN_NOW_AREAS = new Set(['needs_you']);
const _turnHeld = new Map();
let _turnTimer = null;

function _turnBusy() { return typeof window !== 'undefined' && !!window.__outisChatBusy; }

function _merge(map, ping) {
  const slot = map.get(ping.area) || { ids: new Set(), what: new Set() };
  if (!Array.isArray(ping.ids) || !slot.ids) slot.ids = null;
  else ping.ids.forEach(i => slot.ids.add(i));
  (ping.what || []).forEach(w => slot.what.add(w));
  map.set(ping.area, slot);
}

function _flushTurn() {
  clearTimeout(_turnTimer); _turnTimer = null;
  if (!_turnHeld.size) return;
  const held = [..._turnHeld];
  _turnHeld.clear();
  for (const [area, slot] of held) _deliverNow({ area, ids: slot.ids ? [...slot.ids] : null, what: [...slot.what] });
}

function _deliverNow(ping) {
  for (const fn of [...(_subs.get(ping.area) || [])]) _call(fn, ping);
}

function _deliver(ping) {
  if (ping.area === RESYNC_AREA) { _turnHeld.clear(); clearTimeout(_turnTimer); _turnTimer = null; _resyncAll(); return; }
  if (_turnBusy() && !TURN_NOW_AREAS.has(ping.area)) {
    _merge(_turnHeld, ping);
    if (!_turnTimer) _turnTimer = setTimeout(_flushTurn, TURN_HOLD_MS);
    return;
  }
  _deliverNow(ping);
}

function _resyncAll() {
  for (const [area, set] of _subs) for (const fn of [...set]) _call(fn, { area, ids: null, what: [], resync: true });
}

function _hidden() { return typeof document !== 'undefined' && document.hidden; }

let _lost = false;
/** The feed was up and its connection failed (true), or it is back (false): ui/connectionLine.js. */
function _setLost(on) {
  if (on && (!_everOpen || _hidden())) return;
  if (on === _lost) return;
  _lost = on;
  window.dispatchEvent(new CustomEvent('outis:live-lost', { detail: { lost: on } }));
}

function _relay(msg) { if (tabs.isLeader()) tabs.send(TOPIC, msg); }

/** Feed (re)connected: resync when pings were missed and no cursor lets the server replay them. */
function _opened() {
  _setConnected(true);
  _setLost(false);
  if (_everOpen && _missed && !_cursor) _resyncAll();
  _everOpen = true;
  _missed = false;
}

function _open() {
  if (_es || typeof EventSource === 'undefined' || !tabs.anyWants()) return;
  if (_hidden() || !tabs.isLeader()) return;
  clearTimeout(_retryTimer); _retryTimer = null;
  let es;
  const url = _cursor ? `${URL_}?since=${encodeURIComponent(_cursor)}` : URL_;
  try { es = new EventSource(url, { withCredentials: true }); } catch (_) { _later(); return; }
  _es = es;
  es.addEventListener('open', () => {
    _retry = 0;
    _opened();
    _relay({ k: 'conn', on: true });
  });
  es.addEventListener('live', (e) => {
    let data = null;
    try { data = JSON.parse(e.data); } catch (_) { return; }
    if (!data || typeof data.area !== 'string') return;
    const ping = { area: data.area, ids: Array.isArray(data.ids) ? data.ids : null, what: Array.isArray(data.what) ? data.what : [] };
    _noteCursor(data.cursor);
    _deliver(ping);
    _relay({ k: 'ping', ping, cursor: _cursor });
  });
  es.addEventListener('cursor', (e) => {
    let data = null;
    try { data = JSON.parse(e.data); } catch (_) { return; }
    _noteCursor(data?.cursor);
    _relay({ k: 'cursor', cursor: _cursor });
  });
  es.addEventListener('error', () => {
    _missed = true;
    // reopen ourselves: the browser's own retry would replay from the first URL's cursor
    _close(); _later();
    _setLost(true);
    _relay({ k: 'conn', on: false, lost: true });
  });
}

function _close() {
  if (_es) {
    try { _es.close(); } catch (_) { /* gone */ }
    _relay({ k: 'conn', on: false });
  }
  _es = null;
  _setConnected(false);
}

function _later() {
  if (!tabs.anyWants() || _retryTimer || !tabs.isLeader()) return;
  const ms = Math.min(BACKOFF_MAX_MS, 1000 * 2 ** Math.min(_retry++, 5));
  _retryTimer = setTimeout(() => { _retryTimer = null; _open(); }, ms);
}

function _sync() {
  tabs.setWants(_count() > 0);
  if (tabs.isLeader() && tabs.anyWants()) { _open(); return; }
  clearTimeout(_retryTimer); _retryTimer = null;
  if (_es) { _missed = true; _close(); }
  if (!tabs.isLeader() && _count() && tabs.settled() && !_connected) tabs.send(TOPIC, { k: 'ask' });
}

tabs.listen(TOPIC, (msg, from) => {
  if (!msg || typeof msg !== 'object') return;
  if (msg.k === 'ask') { if (tabs.isLeader() && _es) tabs.send(TOPIC, { k: 'conn', on: _connected, cursor: _cursor }); return; }
  if (tabs.isLeader() || from !== tabs.leaderId()) return;
  _noteCursor(msg.cursor);
  if (msg.k === 'cursor') return;
  if (msg.k === 'conn') {
    if (!msg.on) { _missed = true; _setConnected(false); if (msg.lost) _setLost(true); return; }
    if (_hidden()) { _setConnected(true); return; }
    _opened();
    return;
  }
  if (msg.k === 'ping' && msg.ping && typeof msg.ping.area === 'string') {
    const ping = { area: msg.ping.area, ids: Array.isArray(msg.ping.ids) ? msg.ping.ids : null,
      what: Array.isArray(msg.ping.what) ? msg.ping.what : [] };
    if (_hidden()) { _hold(ping); return; }
    _deliver(ping);
  }
});

tabs.onLeader(() => {
  // new leader: pings between the old feed and the new one are lost
  _missed = true;
  if (!tabs.isLeader()) _setConnected(false);
  _retry = 0;
  _sync();
});
tabs.onPeers(() => _sync());

/** fn(ping) for each `area` ping (and resyncs); returns unsubscribe. The stream is open while anyone listens. */
export function subscribe(area, fn) {
  if (!_subs.has(area)) _subs.set(area, new Set());
  _subs.get(area).add(fn);
  _sync();
  return () => {
    const set = _subs.get(area);
    if (set) { set.delete(fn); if (!set.size) _subs.delete(area); }
    _sync();
  };
}

/** Ping concerns one of `keys` (ids null = maybe). */
export function touches(ping, ...keys) {
  if (!ping || !Array.isArray(ping.ids)) return true;
  return keys.some(k => k != null && k !== '' && ping.ids.includes(String(k)));
}

export { debounce };

/** A field in `root` (or the page) is being typed in. */
export function typingIn(root) {
  const a = typeof document !== 'undefined' ? document.activeElement : null;
  if (!a || !a.matches?.('input, textarea, select, [contenteditable=""], [contenteditable="true"]')) return false;
  return !root || root.contains(a);
}

let _pressed = false;
if (typeof window !== 'undefined') {
  window.addEventListener('pointerdown', () => { _pressed = true; }, true);
  window.addEventListener('pointerup', () => { _pressed = false; }, true);
  window.addEventListener('pointercancel', () => { _pressed = false; }, true);
}

/** A menu or dialog outside `root` is open (a redraw of `root` would pull rows from under it). */
export function overlayOpen(root) {
  if (typeof document === 'undefined') return false;
  return [...document.querySelectorAll('[role="menu"], [role="dialog"]:not([aria-modal="false"]), [role="alertdialog"], .app-context-menu')]
    .some(d => d.offsetParent !== null && !(root && d.contains(root)) && !(root && root.contains(d)));
}

/**
 * Refetch `run()` on pings of `areas` (debounced), only while `isOpen()`. Waits (retried every second)
 * while the user types in `root`, a pointer is pressed, a menu / dialog is open or `busy()`. Returns stop().
 */
export function watch(areas, run, { isOpen = () => true, root = null, ms = 300, filter = null, busy = null } = {}) {
  let retry = null;
  const go = debounce(() => {
    clearTimeout(retry); retry = null;
    if (!isOpen()) return;
    const el = typeof root === 'function' ? root() : root;
    if ((el && typingIn(el)) || _pressed || overlayOpen(el) || (busy && busy())) { retry = setTimeout(go, 1000); return; }
    run();
  }, ms);
  const onPing = (ping) => { if (!filter || ping.resync || filter(ping)) go(ping); };
  const offs = (Array.isArray(areas) ? areas : [areas]).map(a => subscribe(a, onPing));
  return () => { clearTimeout(retry); retry = null; offs.forEach(off => off()); };
}

if (typeof window !== 'undefined' && window.addEventListener) {
  window.addEventListener('outis:chat-busy-change', (e) => { if (!e?.detail?.active) _flushTurn(); });
}

if (typeof document !== 'undefined') {
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) { _missed = true; if (_es) _close(); _setLost(false); return; }
    _retry = 0;
    setTimeout(() => {
      _sync();
      _release();
      if (!tabs.isLeader() && _connected && _missed && _count()) _opened();
    }, 0);
  });
}

export default { subscribe, touches, debounce, typingIn, overlayOpen, watch, connected, covers, holding };
