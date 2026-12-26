// The one web reader of the server notification feed (src/notify/feed.py, GET /api/notifications/feed). The
// inbox's Notifications section lists it (newest first, unread bold, Mark all read with Undo, opening one marks it
// read); unread alerts (attention "action", src/notify/attention.py) sit in its Needs you section instead. Feed
// rows never toast: toasts confirm only the user's own actions. A hidden tab raises a desktop notification (one
// per browser; never for routine rows); a visible tab whose screen already shows the subject marks the row read.

import { apiJson } from '../ui/boot/http.js';
import { once as tabsOnce, isLeader as tabsIsLeader, leaderId as tabsLeaderId } from '../ui/boot/tabs.js';
import { connected as liveConnected, subscribe as liveSubscribe, debounce as liveDebounce } from '../ui/live.js';
import Storage from '../ui/boot/storage.js';
import { el } from '../ui/widgets/dom.js';
import { icon } from '../ui/widgets/icons.js';
import { fmtWhen } from '../ui/widgets/fmtTime.js';
import { emptyState, errorState } from '../ui/widgets/panelStates.js';
import { createLoadingRow } from '../ui/widgets/spinner.js';

const API = '/api/notifications/feed';
export const FEED_LIST_MAX = 50;
const BACKSTOP_MS = 120000;
const OFFLINE_MS = 30000;
const NOTIFY_ONCE_MS = 60000;
const CURSOR_KEY = 'outis-notify-cursor';
const FRESH_MS = 10 * 60 * 1000;
export const FEED_EVENT = 'outis:inbox-feed';

let _rows = [];
let _loaded = false;
let _failed = false;
let _lastId = null;
let _inflight = null;
let _started = false;
let _last = 0;
let _writes = 0;


/** Title + kind per automation run status. */
export function notificationKind(status) {
  switch (status) {
    case 'success': return { title: 'Automation finished', kind: 'ok' };
    case 'partial': return { title: 'Automation partly done', kind: 'warn' };
    case 'delivery_failed': return { title: 'Automation result not delivered', kind: 'bad' };
    case 'recovered': return { title: 'Automation working again', kind: 'ok' };
    case 'entities_new': return { title: 'New entities', kind: 'entities' };
    case 'needs_approval': return { title: 'Automation needs approval', kind: 'approval' };
    case 'aborted': return { title: 'Automation stopped', kind: 'info' };
    case 'skipped': return { title: 'Automation skipped', kind: 'info' };
    case 'missed': return { title: 'Automation runs missed', kind: 'report' };
    case 'audit': return { title: 'Automations audit', kind: 'report' };
    default: return { title: 'Automation failed', kind: 'bad' };
  }
}

const _isNotify = (r) => String(r?.automation_id || '').startsWith('notify:');

/** One line under the title: the summary's first line. */
export function rowDetail(r) {
  const text = String((typeof r?.summary === 'string' && r.summary) || r?.body || '');
  return (text.split('\n').find(l => l.trim()) || '').trim().slice(0, 200);
}

/** Feed page (oldest first) -> rows the tab lists, newest first. */
export function listRows(items) {
  return (Array.isArray(items) ? items : []).filter(i => i && i.web !== false && Number.isFinite(Number(i.id)))
    .sort((a, b) => b.id - a.id);
}

/** Entries that are new for a cursor: id above it; no cursor = younger than FRESH_MS. */
export function freshRows(rows, cursor, now = Date.now()) {
  return rows.filter(r => !r.read && (cursor == null ? (!r.created_at || Date.parse(r.created_at) >= now - FRESH_MS) : r.id > cursor));
}


export function rows() { return _rows; }
export function loadStatus() { return { loaded: _loaded, failed: _failed }; }
/** Unread read-only notices (the Inbox dot): no routine rows, no action rows (Needs you counts those). */
export function unreadCount() { return _rows.filter(r => !r.read && attentionOf(r) === 'info').length; }

/** Server class of a row (src/notify/attention.py): 'action' | 'info' | 'routine'. */
export function attentionOf(r) {
  const a = r?.attention;
  return a === 'action' || a === 'routine' ? a : 'info';
}

function _announce() {
  try { window.dispatchEvent(new CustomEvent(FEED_EVENT, { detail: { unread: unreadCount() } })); } catch (_) {}
}

function _readCursor() {
  const n = parseInt(Storage.get(CURSOR_KEY) || '', 10);
  return Number.isFinite(n) && n >= 0 ? n : null;
}
function _writeCursor(n) { if (Number.isFinite(n)) Storage.set(CURSOR_KEY, String(n)); }

export async function refresh() {
  if (_inflight) return _inflight;
  _inflight = (async () => {
    _last = Date.now();
    const writes = _writes;
    try {
      const page = await apiJson(API, { query: { limit: FEED_LIST_MAX }, fallback: 'Could not load notifications' });
      if (writes !== _writes) { setTimeout(() => refresh(), 0); return _rows; }
      const next = listRows(page.items);
      const prevLast = _lastId;
      _rows = next;
      _loaded = true;
      _failed = false;
      const top = next.length ? next[0].id : Number(page.last_id) || 0;
      _lastId = top;
      _arrived(prevLast !== null ? next.filter(r => r.id > prevLast) : freshRows(next, _readCursor()));
      _desktop(next, Number(page.last_id));
    } catch (_) {
      _failed = true;
    }
    _announce();
    return _rows;
  })();
  try { return await _inflight; } finally { _inflight = null; }
}

function _arrived(fresh) {
  if (!fresh.length) return;
  const onScreen = fresh.filter(r => !r.read && subjectOnScreen(r)).map(r => r.id);
  if (onScreen.length) markRead(onScreen).catch(() => {});
  let needs = false;
  for (const r of fresh) {
    if (attentionOf(r) === 'action') needs = true;
    if (_isNotify(r)) continue;
    const { kind } = notificationKind(r.status);
    if (kind === 'entities') window.dispatchEvent(new CustomEvent('outis:entities-changed'));
  }
  if (needs) window.dispatchEvent(new CustomEvent('outis:needs-you-refresh'));
}

function _desktop(list, lastId) {
  if (tabsLeaderId() && !tabsIsLeader()) return;
  const cursor = _readCursor();
  const fresh = freshRows(list, cursor);
  const now = _readCursor();
  if (Number.isFinite(lastId) && (now == null || lastId > now || lastId < (cursor ?? 0))) _writeCursor(lastId);
  if (typeof document === 'undefined' || !document.hidden) return;
  for (const r of fresh.slice().reverse()) {
    if (attentionOf(r) === 'routine') continue;  // routine success: listed, never pings
    const name = r.title || 'Outis';
    const body = rowDetail(r);
    const title = _isNotify(r) || notificationKind(r.status).kind === 'ok' ? name : `${notificationKind(r.status).title}: ${name}`;
    _notify(title, body, `feed-${r.source || 'outis'}-${r.automation_id || r.id}`, () => openEntry(r), `feed-${r.id}`);
  }
}

function _notify(title, body, tag, onClick, onceKey) {
  try {
    if (typeof Notification === 'undefined' || Notification.permission !== 'granted') return;
    tabsOnce('notify:' + (onceKey || tag), NOTIFY_ONCE_MS).then((first) => {
      if (!first) return;
      try {
        const n = new Notification(title, { body: body || '', tag, icon: '/favicon.ico' });
        n.onclick = () => { try { window.focus(); } catch (_) {} onClick(); n.close(); };
      } catch (_) { /* blocked */ }
    });
  } catch (_) { /* no Notification API */ }
}

function _linkArg(link, key) {
  const m = String(link || '').match(new RegExp(`[#&?]${key}=([^&]+)`));
  return m ? decodeURIComponent(m[1]) : '';
}

/** A wiki page was opened: the notices about it are read. */
function _pageOpened(e) {
  const path = e.detail?.path;
  const ids = path ? _rows.filter(r => !r.read && !_isAlert(r) && _linkArg(r.url, 'page') === path).map(r => r.id) : [];
  if (ids.length) markRead(ids).catch(() => {});
}

/** The entry's subject is on screen now (its project, chat or wiki page). */
export function subjectOnScreen(n) {
  if (typeof document === 'undefined' || document.hidden) return false;
  const link = String(n?.open || n?.url || '');
  const ref = String(n?.ref || n?.item_id || '');
  const arg = key => _linkArg(link, key);
  const pid = arg('id');
  if (pid && (ref.startsWith('lead-q:') || link.includes('open=projects'))) {
    const panel = document.getElementById('project-panel');
    if (panel && panel.offsetParent !== null && panel.dataset.projectId === pid) return true;
  }
  const chat = n?.chat || n?.chat_id || '';
  if (chat && window.sessionModule?.getCurrentSessionId?.() === chat && document.getElementById('chat-history')?.offsetParent !== null) return true;
  const page = arg('page');
  return !!(page && window.vaultEditor?.currentEditor?.()?.page?.path === page);
}


function _isAlert(r) { return !r.read && r.alert === true; }

/** Mark ids read (optimistic). */
export async function markRead(ids) {
  const set = new Set((ids || []).map(Number));
  if (!set.size) return;
  _writes += 1;
  _rows = _rows.map(r => (set.has(r.id) ? { ...r, read: true } : r));
  _announce();
  await apiJson(`${API}/read`, { body: { ids: [...set] }, fallback: 'Could not mark read' });
}

/** Mark every listed row read (up to the newest shown; later ones stay unread). Returns the ids marked. */
export async function markAllRead() {
  const top = _rows.length ? _rows[0].id : 0;
  if (!top) return [];
  _writes += 1;
  _rows = _rows.map(r => (_isAlert(r) ? r : { ...r, read: true }));
  _announce();
  const out = await apiJson(`${API}/read`, { body: { before: top }, fallback: 'Could not mark read' });
  return Array.isArray(out?.ids) ? out.ids.map(Number).filter(Number.isFinite) : [];
}

/** Undo of a read mark: `ids` unread again (optimistic). */
export async function markUnread(ids) {
  const set = new Set((ids || []).map(Number).filter(Number.isFinite));
  if (!set.size) return;
  _writes += 1;
  _rows = _rows.map(r => (set.has(r.id) ? { ...r, read: false } : r));
  _announce();
  await apiJson(`${API}/unread`, { body: { ids: [...set] }, fallback: 'Could not mark unread' });
}

/** Follow an entry's link (run, chat, research, report page, Trust). */
export async function openEntry(r) {
  const link = typeof r?.url === 'string' ? r.url : '';
  const m = await import('../automations/index.js?v=20261027b9');
  if (r?.automation_id === 'notify:trust_review' && !link) {
    window.dispatchEvent(new CustomEvent('outis:open-trust', { detail: { view: 'flagged' } }));
  } else if (r?.automation_id === 'notify:system_review') {
    m.openSystemReview(link);
  } else if (link && m.openNotificationLink(link)) {
  } else if (r?.automation_id && !_isNotify(r)) {
    m.openAutomations(r.automation_id);
  }
}


function _when(iso) {
  return fmtWhen(iso);
}

/** Notifications section into `body`: feed rows but unread alerts (Needs you lists those); `close()` closes the
 * inbox before a row opens elsewhere. */
export function renderFeed(body, { close } = {}) {
  const list = _rows.filter(r => !_isAlert(r));
  const box = el('section', 'inbox-section inbox-feed');
  box.dataset.section = 'notes';
  box.setAttribute('aria-label', 'Notifications');
  const head = el('div', 'needs-you-group-head inbox-section-head');
  head.appendChild(el('span', null, 'Notifications'));
  const unread = list.filter(r => !r.read && attentionOf(r) !== 'routine').length;
  if (unread) {
    head.appendChild(el('span', 'needs-you-group-count', `${unread} unread`));
    head.appendChild(markAllButton());
  }
  box.appendChild(head);
  const rowsBox = el('div', 'inbox-feed-list');
  rowsBox.setAttribute('role', 'list');
  if (!_loaded && _failed) {
    rowsBox.appendChild(errorState({ text: "Couldn't load notifications.", onRetry: () => { _failed = false; refresh(); } }));
  } else if (!_loaded) {
    rowsBox.appendChild(createLoadingRow('Loading…'));
    refresh();
  } else if (!list.length) {
    rowsBox.appendChild(emptyState({ text: 'No notifications.', compact: true, className: 'needs-you-empty' }));
  }
  for (const r of list) {
    const routine = attentionOf(r) === 'routine';
    const row = el('div', `needs-you-item-row inbox-note${routine ? ' inbox-note-routine' : ''}`);
    row.setAttribute('role', 'listitem');
    row.dataset.id = String(r.id);
    row.dataset.attention = attentionOf(r);
    const btn = el('button', `needs-you-item${r.read || routine ? '' : ' needs-you-unread'}`);
    btn.type = 'button';
    const title = el('span', 'needs-you-item-title');
    if (!r.read && !routine) {
      const dot = el('span', 'inbox-note-dot project-worker-dot');
      dot.dataset.state = 'running';
      dot.setAttribute('role', 'img');
      dot.setAttribute('aria-label', 'Unread');
      title.appendChild(dot);
    }
    title.appendChild(document.createTextNode(r.title || 'Notification'));
    btn.appendChild(title);
    const detail = rowDetail(r);
    if (detail) btn.appendChild(el('span', 'needs-you-item-detail', detail));
    const meta = [_when(r.created_at)];
    if (!_isNotify(r)) meta.push(notificationKind(r.status).title);
    btn.appendChild(el('span', 'needs-you-item-detail inbox-note-meta', meta.filter(Boolean).join(' · ')));
    btn.addEventListener('click', () => {
      if (!r.read) markRead([r.id]).catch(() => {});
      close?.();
      openEntry(r).catch((e) => console.warn('notifications: could not open', e));
    });
    row.appendChild(btn);
    if (!r.read && !routine) {
      const seen = el('button', { type: 'button', class: 'needs-you-dismiss', title: 'Mark as read', 'aria-label': `Mark as read: ${r.title || 'notification'}`,
        html: icon('check', { size: 14 }) });
      seen.addEventListener('click', (e) => { e.stopPropagation(); markRead([r.id]).catch(() => refresh()); });
      row.appendChild(seen);
    }
    const runId = r.automation_type === 'llm' ? (String(r.url || '').match(/&run=([^&]+)/) || [])[1] : '';
    if (runId) {
      const reply = el('button', 'memory-toolbar-btn inbox-note-reply', 'Reply');
      reply.type = 'button';
      reply.title = 'Reply to this automation';
      reply.addEventListener('click', async () => {
        if (!r.read) markRead([r.id]).catch(() => {});
        close?.();
        await openEntry(r).catch(() => {});
        const m = await import('../automations/runMessages.js');
        let tries = 0;
        const go = () => { if (!m.focusReply(decodeURIComponent(runId)) && ++tries < 20) setTimeout(go, 150); };
        go();
      });
      row.appendChild(reply);
    }
    rowsBox.appendChild(row);
  }
  box.appendChild(rowsBox);
  body.appendChild(box);
  return box;
}

/** "Mark all read" button. */
export function markAllButton() {
  const b = el('button', 'memory-toolbar-btn inbox-feed-read-all', 'Mark all read');
  b.type = 'button';
  b.addEventListener('click', (e) => {
    e.stopPropagation();
    const ui = window.uiModule;
    markAllRead().then((ids) => {
      if (!ids.length) return;
      ui?.undoToastFor?.(`${ids.length} marked read`, () => {
        markUnread(ids).catch((err) => { ui?.showError?.(err?.message || 'Could not mark unread'); refresh(); });
      }, { source: 'Notifications' });
    }).catch((err) => { try { ui?.showError?.(err?.message || 'Could not mark read'); } catch (_) {} refresh(); });
  });
  return b;
}


const _soon = liveDebounce(() => refresh(), 300);

export function startFeed() {
  if (_started) return;
  _started = true;
  setTimeout(() => refresh(), 1500);
  liveSubscribe('notifications', () => _soon());
  window.addEventListener('outis:vault-page-open', _pageOpened);
  setInterval(() => {
    if (document.hidden && tabsLeaderId() && !tabsIsLeader()) return;
    if (!liveConnected() || Date.now() - _last >= BACKSTOP_MS) refresh();
  }, OFFLINE_MS);
}

export default { startFeed, refresh, rows, unreadCount, markRead, markAllRead, markUnread, openEntry, renderFeed, markAllButton,
  notificationKind, subjectOnScreen, loadStatus, attentionOf, FEED_EVENT };
