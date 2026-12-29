import { subscribe, touches, typingIn } from '../ui/live.js';

const AREA = 'chats';
const DEBOUNCE_MS = 250;
const GRACE_MS = 2500;
const RUN_START = 'run_start';
const RUN_END = 'run_end';
const WAIT_MS = 1000;
const RECHECK_ROWS = 6;

let _quietUntil = 0;
let _timer = null;
let _recheck = null;
let _running = false;
let _again = false;
const _want = { list: false, open: false, start: false };
let _listIds = new Set();
let _sig = { sid: '', count: null, at: null, listed: false };

const _sm = () => window.sessionModule || null;
const _cm = () => window.chatModule || null;

/** This tab's own send streams the chat. */
function _owns(sid) {
  const cm = _cm();
  return !cm || !!cm.ownsStream?.(sid);
}

/** A re-attached reader already shows the chat's turn. */
function _attached(sid) {
  return !!_cm()?.hasActiveStream?.(sid);
}

function _meta(sid) {
  const list = _sm()?.getSessions?.() || [];
  return list.find(s => s && s.id === sid) || null;
}

function _signature(sid) {
  const m = _meta(sid);
  return { sid, count: m ? Number(m.message_count) || 0 : null, at: m ? m.last_message_at || null : null, listed: !!m };
}

/** A menu is open (a list redraw would pull rows from under it). Windows (role dialog) do not count. */
function _menuOpen() {
  return [...document.querySelectorAll('[role="menu"], .app-context-menu, .session-dropdown-menu, .session-folder-submenu')]
    .some(m => m.offsetParent !== null);
}

function _schedule() {
  clearTimeout(_timer);
  _timer = setTimeout(_apply, DEBOUNCE_MS);
}

async function _apply() {
  if (_running) { _again = true; return; }
  const sm = _sm();
  if (!sm) return;
  const list = document.getElementById('chats-window');
  if (_menuOpen() || (list && typingIn(list))) { clearTimeout(_timer); _timer = setTimeout(_apply, WAIT_MS); return; }
  _running = true;
  const want = { ..._want };
  const ids = _listIds;
  _want.list = _want.open = _want.start = false;
  _listIds = new Set();
  try {
    const sid = sm.getCurrentSessionId?.() || '';
    const before = _sig.sid === sid ? _sig : _signature(sid);
    if (want.list || want.open) {
      try {
        if (ids && ids.size && sm.refreshSessionRows) await sm.refreshSessionRows([...ids]);
        else await sm.loadSessions?.();
      } catch (_) { /* next ping */ }
    }
    if (!sid || sm.getCurrentSessionId?.() !== sid) return;
    const now = _signature(sid);
    _sig = now;
    if (!want.open && !want.start) return;
    if (before.listed && !now.listed && !sm.hasPendingChat?.()) { sm.closeGoneChat?.(sid); return; }
    const changed = before.count !== now.count || before.at !== now.at;
    if (_owns(sid)) { if (changed) _deferCheck(sid); return; }
    if (!want.start) {
      if (!changed) return;
      if (_attached(sid) || Date.now() < _quietUntil) { _deferCheck(sid); return; }
      const dropped = before.count != null && now.count != null && now.count < before.count;
      if (!dropped && !(await _missingOnScreen(sid))) return;
      if (sm.getCurrentSessionId?.() !== sid || _owns(sid)) return;
    }
    const done = await sm.reloadOpenChat?.(sid);
    _sig = done === false && sm.getCurrentSessionId?.() === sid ? before : _signature(sid);
  } finally {
    _running = false;
    if (_again) { _again = false; _schedule(); }
  }
}

/** After own / attached turn, reload only when a saved server row is not on screen. */
function _deferCheck(sid) {
  clearTimeout(_recheck);
  const wait = Math.max(GRACE_MS, _quietUntil - Date.now()) + DEBOUNCE_MS;
  _recheck = setTimeout(() => { _checkMissing(sid); }, wait);
}

const _norm = (t) => String(t || '').replace(/\s+/g, ' ').trim();
const _ATTACHED = /\n*(?:=== File: |\[PDF content|\[Image attached: |\[Image: |\[Attached (?:document|non-text) file\])[\s\S]*$/;

/** A newest saved row of `sid` is not on screen: answers by id; user rows by id, else by text
 *  (a live-sent bubble carries no id), so a message saved by another client shows too. */
async function _missingOnScreen(sid) {
  let rows = [];
  try {
    const res = await fetch(`/api/history/${encodeURIComponent(sid)}?limit=${RECHECK_ROWS}&text_only=true`,
      { credentials: 'same-origin' });
    if (!res.ok) return false;
    rows = (await res.json())?.history || [];
  } catch (_) { return false; }
  const box = document.getElementById('chat-history');
  const shown = new Set([...(box?.querySelectorAll('[data-db-id]') || [])].map(el => el.dataset.dbId));
  if (rows.some(r => r?.role === 'assistant' && r.metadata?._db_id && !shown.has(r.metadata._db_id))) return true;
  const live = [...(box?.querySelectorAll('.msg-user:not(.msg-user-steer):not(.msg-user-queued):not([data-db-id])') || [])]
    .map(el => _norm(el.dataset.raw || el.querySelector('.body')?.textContent));
  return rows.some((r) => {
    if (r?.role !== 'user' || !r.metadata?._db_id || shown.has(r.metadata._db_id)) return false;
    const text = _norm(String(r.content || '').replace(_ATTACHED, ''));
    if (!text) return false;
    const at = live.findIndex(t => t && (t === text || text.includes(t) || t.includes(text)));
    if (at < 0) return true;
    live.splice(at, 1);
    return false;
  });
}

async function _checkMissing(sid) {
  const sm = _sm();
  if (!sm || sm.getCurrentSessionId?.() !== sid) return;
  if (_owns(sid) || _attached(sid) || Date.now() < _quietUntil) { _deferCheck(sid); return; }
  try {
    const missing = await _missingOnScreen(sid);
    if (missing && sm.getCurrentSessionId?.() === sid && !_owns(sid)) {
      await sm.reloadOpenChat?.(sid);
      _sig = _signature(sid);
    }
  } catch (_) { /* next ping */ }
}

function _onPing(ping) {
  _want.list = true;
  if (ping.resync || !Array.isArray(ping.ids)) _listIds = null;
  else if (_listIds) ping.ids.forEach(i => _listIds.add(String(i)));
  const sid = _sm()?.getCurrentSessionId?.() || '';
  if (sid && (ping.resync || touches(ping, sid))) {
    _want.open = true;
    const what = ping.what || [];
    if (what.includes(RUN_END)) _want.start = false;
    else if (what.includes(RUN_START) && !_owns(sid)) _want.start = true;
  }
  _schedule();
}

// busy -> idle only: idle re-syncs (chat switch, reload) fire too and must not hold back a removal
let _busy = false;
window.addEventListener('outis:chat-busy-change', (e) => {
  const active = !!e?.detail?.active;
  if (_busy && !active) _quietUntil = Date.now() + GRACE_MS;
  _busy = active;
});
window.addEventListener('outis:chat-switched', (e) => {
  const to = e?.detail?.to || '';
  setTimeout(() => { if ((_sm()?.getCurrentSessionId?.() || '') === to) _sig = _signature(to); }, 0);
});

subscribe(AREA, _onPing);

export default { AREA };
