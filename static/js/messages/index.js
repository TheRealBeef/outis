import { registerOpener } from '../ui/window/registry.js';
import { buildToolWindow, focusIntoWindow } from '../ui/window/shell.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { setWindowBadge, onBadges, badgeText } from '../ui/window/windowBadges.js';
import { INBOX_TABS, needsCount, unseenNotifications, mountNotes, unmountNotes, renderNotes } from '../notify/inboxTabs.js';
import { mountNeeds, unmountNeeds } from '../notify/needsYou.js';
import { FEED_EVENT } from '../notify/feed.js';
import { subscribe as liveSubscribe, debounce } from '../ui/live.js';
import { createListKit } from '../ui/widgets/listKit.js';
import { apiJson } from '../ui/boot/http.js';
import { loadingHtml, errorHtml, friendlyError } from '../ui/widgets/panelStates.js';
import { esc } from '../ui/widgets/escape.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';
import { fmtWhen, fmtDateTime } from '../ui/widgets/fmtTime.js';
import { relTime } from '../ui/widgets/relTime.js';
import { isPhone } from '../ui/boot/viewport.js';
import { outputHtml } from '../automations/runs.js';
import { plainText } from '../automations/util.js';
import { openHref } from '../ui/boot/lazyModules.js';
import { picturesHtml, hydratePictures } from './pictures.js';
import { questionsHtml, hydrateQuestions } from './questions.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';

const ID = 'messages-window';
const KEY = 'messages';
const LAUNCHER = 'top-messages';
const API = '/api/messages';
const PAGE = 30;
const PREVIEW_CHARS = 1500;
const PING_MS = 600;
const PENDING_POLL_MS = 4000;
const FIRST_READ_MS = 2500;

let _win = null;
let _kit = null;
let _tab = '';
let _unread = 0;
let _cur = null;
let _pollTimer = null;
const _drafts = new Map();
const _sending = new Set();

const _ico = (name, size = 13) => icon(name, { size });
const _enc = encodeURIComponent;


function _setUnread(n) {
  _unread = Math.max(0, Number(n) || 0);
  setWindowBadge(KEY, _unread ? { count: _unread, title: `${_unread} unread ${_unread === 1 ? 'message' : 'messages'}` } : null, 'main');
  const btn = document.getElementById('messages-mark-all');
  if (btn) btn.disabled = !_unread;
  _paintLauncher();
}

/** Top bar Messages button: unread count, pressed while its tab shows. */
function _paintLauncher() {
  const btn = document.getElementById(LAUNCHER);
  if (!btn) return;
  let badge = btn.querySelector(':scope > .needs-you-badge');
  if (!_unread) badge?.remove();
  else {
    if (!badge) {
      badge = document.createElement('span');
      badge.className = 'needs-you-badge needs-you-badge-rail';
      badge.setAttribute('aria-hidden', 'true');
      btn.appendChild(badge);
    }
    badge.textContent = badgeText(_unread);
  }
  const label = _unread ? `Messages: ${_unread} unread` : 'Messages';
  btn.dataset.twTitle = label;
  btn.title = label;
  btn.setAttribute('aria-label', label);
  btn.setAttribute('aria-pressed', String(_tab === KEY && _winShown()));
}

/** GET /api/messages/unread -> the badge. */
export async function refreshUnread() {
  try {
    const out = await apiJson(`${API}/unread`, { fallback: 'Could not read messages' });
    _setUnread(out?.unread);
  } catch (_) { /* keep the last count */ }
  return _unread;
}


const _post = (path, body) => apiJson(`${API}/${_enc(path)}`, { method: 'POST', body: body ?? {}, fallback: 'That did not go through' });

function _sourceName(m) {
  return m.source_name || (m.source_kind === 'chat' ? 'A chat' : 'An automation');
}

function _inList(id) { return !!_kit?.items().some(x => String(x.id) === String(id)); }
function _patch(m) { if (_kit && _inList(m.id)) _kit.patch(m); }

async function _markRead(m, read = true) {
  await _post(`${m.id}/read`, { read });
  const next = { ...m, read };
  _patch(next);
  if (_cur?.id === m.id) _cur.msg = { ..._cur.msg, read };
  refreshUnread();
  return next;
}

async function _archive(m, archived = true) {
  const out = await _post(`${m.id}/archive`, { archived });
  if (_kit) {
    const showing = _kit.state.filter === 'archived';
    if (showing !== archived) _kit.remove(m.id); else _patch(out);
  }
  refreshUnread();
  return out;
}


function _rowHtml(m) {
  const when = fmtWhen(m.created_at);
  const full = fmtDateTime(m.created_at, { year: true });
  const rel = relTime(m.created_at);
  const kindIcon = m.source_kind === 'chat' ? CONCEPT.chats : CONCEPT.automations;
  return `<div class="msg-row${m.read ? '' : ' msg-unread'}">
      <div class="msg-row-top">
        ${m.read ? '' : '<span class="msg-dot" role="img" aria-label="Unread"></span>'}
        <span class="msg-row-kind" aria-hidden="true">${_ico(kindIcon, 12)}</span>
        <span class="msg-row-source">${esc(_sourceName(m))}</span>
        ${(m.questions || []).length && !(m.answers || []).length ? `<span class="msg-row-kind msg-row-asks" role="img" aria-label="Has questions for you" title="Has questions for you">${_ico('circle-help', 12)}</span>` : ''}
        ${(m.attachments || []).length ? `<span class="msg-row-kind" role="img" aria-label="With pictures" title="With pictures">${_ico('image', 12)}</span>` : ''}
        <time class="msg-row-time" datetime="${esc(m.created_at || '')}" title="${esc(rel ? `${full} (${rel})` : full)}">${esc(when)}</time>
      </div>
      <div class="msg-row-preview">${esc(plainText(m.body, PREVIEW_CHARS).split(' · ').join('\n'))}</div>
    </div>`;
}

function _menu(m) {
  return [
    { label: m.read ? 'Mark unread' : 'Mark read', icon: _ico(m.read ? 'mail' : 'mail-open'), run: () => _markRead(m, !m.read).catch(_fail) },
    { label: m.archived ? 'Unarchive' : 'Archive', icon: _ico(m.archived ? 'archive-restore' : CONCEPT.archive), run: () => _doArchive(m) },
    { label: 'Delete…', icon: _ico('trash-2'), danger: true, run: () => _doDelete(m) },
  ];
}

function _fail(e) {
  uiModule.showToast?.(friendlyError(e, 'That did not go through.'), { kind: 'error' });
}

async function _load({ filter, signal, offset = 0, limit = PAGE }) {
  const items = offset > 0 && _kit ? _kit.items() : [];
  const before = offset > 0 && items.length ? items[items.length - 1].id : '';
  const out = await apiJson(API, { query: { archived: filter === 'archived' ? 'true' : 'false', limit, before }, signal,
    fallback: 'Could not load messages' });
  _setUnread(out?.unread);
  const got = Array.isArray(out?.messages) ? out.messages : [];
  return { items: got, total: offset + got.length, next: !!out?.more };
}

async function _fetchOne(id, signal) {
  return apiJson(`${API}/${_enc(id)}`, { signal, fallback: 'Could not load the message' });
}

function _paintCount(kit) {
  const all = document.getElementById('messages-mark-all');
  if (all) all.hidden = kit.state.filter === 'archived';
  const el = kit.head?.querySelector('.lk-count');
  if (!el) return;
  el.textContent = kit.state.filter === 'archived' ? '' : (_unread ? `${_unread} unread` : '');
}


function _headHtml(m) {
  if (!m) return '';
  const full = fmtDateTime(m.created_at, { year: true });
  const rel = relTime(m.created_at);
  return `<div class="msg-head">
      <div class="msg-head-source">${esc(_sourceName(m))}</div>
      <time class="msg-head-time" datetime="${esc(m.created_at || '')}" title="${esc(rel)}">${esc(full)}</time>
    </div>`;
}

function _toolsHtml(m) {
  const b = (act, ic, label, extra = '') => `<button type="button" class="memory-toolbar-btn" data-msg-act="${act}" aria-label="${esc(label)}" title="${esc(label)}"${extra}>${_ico(ic, 12)}<span>${esc(label)}</span></button>`;
  const open = m.source_kind === 'chat'
    ? (m.source_id ? b('open', 'external-link', 'Open chat') : '')
    : (m.source_id ? b('open', 'external-link', m.run_id ? 'Open automation run' : 'Open automation') : '');
  return `<div class="msg-tools" role="toolbar" aria-label="Message actions">
      ${m.archived ? b('unarchive', 'archive-restore', 'Unarchive') : b('archive', CONCEPT.archive, 'Archive')}
      ${b('unread', 'mail', 'Mark unread')}
      ${open}
      ${b('delete', 'trash-2', 'Delete', ' data-danger')}
    </div>`;
}

function _entryHtml(e) {
  if (e.role === 'user') {
    return `<div class="msg-entry msg-entry-user" data-role="user">
        <div class="msg-bubble">${esc(e.text || '')}</div>
        <time class="msg-entry-time" datetime="${esc(e.at || '')}">${esc(fmtWhen(e.at))}</time>
      </div>`;
  }
  let body;
  if (e.status === 'pending') body = `<div class="msg-pending">${loadingHtml('Answering…')}</div>`;
  else if (e.status === 'failed') body = errorHtml({ text: e.text || 'The answer failed.', compact: true });
  else body = `<div class="msg-body md-prose msg-answer">${outputHtml(e.text || '')}</div>${picturesHtml((e.messages || []).flatMap(x => x.attach || []))}`;
  return `<div class="msg-entry msg-entry-agent" data-role="agent" data-status="${esc(e.status || 'done')}">
      ${body}
      ${e.status === 'pending' ? '' : `<time class="msg-entry-time" datetime="${esc(e.at || '')}">${esc(fmtWhen(e.at))}</time>`}
    </div>`;
}

const _pendingIn = m => (m?.thread || []).some(e => e.status === 'pending');

function _drawThread(m) {
  const el = _cur?.el;
  if (!el || !m?.can_reply) return;
  const thread = Array.isArray(m.thread) ? m.thread : [];
  const box = el.querySelector('.msg-thread');
  if (box) {
    box.hidden = !thread.length;
    box.innerHTML = thread.map(_entryHtml).join('');
    hydratePictures(box);
  }
  const head = el.querySelector('.msg-thread-head');
  if (head) {
    head.hidden = !thread.length;
    head.querySelector('.msg-thread-count').textContent = String(thread.length);
  }
  const pending = _pendingIn(m);
  const busy = pending || _sending.has(m.id);
  const ta = el.querySelector('.msg-reply-input');
  const send = el.querySelector('.msg-reply-send');
  if (send) send.disabled = busy;
  if (ta) ta.setAttribute('aria-describedby', busy ? 'msg-reply-busy' : '');
  const note = el.querySelector('.msg-reply-busy');
  if (note) note.hidden = !busy || pending;
  _schedulePoll(m);
}

function _schedulePoll(m) {
  clearTimeout(_pollTimer);
  _pollTimer = null;
  if (!_pendingIn(m)) return;
  _pollTimer = setTimeout(() => { if (_cur?.id === m.id) _refreshThread(); }, PENDING_POLL_MS);
}

/** Re-read the open message (its thread); only the thread redraws, the reply box keeps its text. */
async function _refreshThread() {
  const cur = _cur;
  if (!cur?.msg?.can_reply) return;
  try {
    const m = await _fetchOne(cur.id);
    if (_cur !== cur) return;
    cur.msg = m;
    _drawThread(m);
  } catch (_) {
    if (_cur === cur) _schedulePoll(cur.msg);
  }
}

async function _sendReply(m) {
  const el = _cur?.el;
  const ta = el?.querySelector('.msg-reply-input');
  const text = String(ta?.value || '').trim();
  if (!text || !m.run_id || _sending.has(m.id) || _pendingIn(_cur?.msg)) return;
  _sending.add(m.id);
  _drawThread(_cur.msg);
  try {
    const out = await apiJson(`/api/automations/runs/${_enc(m.run_id)}/reply`, { method: 'POST', body: { text },
      fallback: 'Could not send the reply' });
    _drafts.delete(m.id);
    if (ta && _cur?.id === m.id) ta.value = '';
    if (_cur?.id === m.id) _cur.msg = { ..._cur.msg, thread: Array.isArray(out?.thread) ? out.thread : (_cur.msg.thread || []) };
  } catch (e) {
    _fail(e);
  } finally {
    _sending.delete(m.id);
    if (_cur?.id === m.id) _drawThread(_cur.msg);
  }
}

function _renderMessage(el, item, m) {
  _cur = { id: String(m.id), msg: m, el };
  el.classList.add('msg-detail');
  el.innerHTML = `${_toolsHtml(m)}
    <article class="msg-body md-prose" aria-label="Message">${outputHtml(m.body)}</article>
    ${picturesHtml(m.attachments)}
    ${questionsHtml({ id: m.id, questions: m.questions, answers: m.answers })}
    ${m.can_reply ? `
      <section class="msg-replies" aria-label="Replies">
        <div class="automation-section-label msg-thread-head" hidden>Replies <span class="msg-thread-count"></span></div>
        <div class="msg-thread" hidden></div>
        <form class="msg-reply">
          <textarea class="automation-form-input msg-reply-input" rows="3" aria-label="Reply to this message" placeholder="Reply: ask for more detail…"></textarea>
          <div class="msg-reply-foot">
            <span class="msg-reply-busy automation-dim" id="msg-reply-busy" hidden>Waiting for the answer…</span>
            <button type="submit" class="btn btn-primary btn-sm msg-reply-send" title="Send (Ctrl+Enter)">${_ico('send', 12)}<span>Send</span></button>
          </div>
        </form>
      </section>` : ''}`;
  hydratePictures(el);
  hydrateQuestions(el);
  const ta = el.querySelector('.msg-reply-input');
  if (ta) {
    ta.value = _drafts.get(m.id) || '';
    ta.addEventListener('input', () => _drafts.set(m.id, ta.value));
    ta.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); _sendReply(_cur?.msg || m); }
    });
    el.querySelector('.msg-reply').addEventListener('submit', (e) => { e.preventDefault(); _sendReply(_cur?.msg || m); });
  }
  el.querySelector('.msg-tools').addEventListener('click', (e) => {
    const b = e.target.closest('[data-msg-act]');
    if (!b) return;
    const now = _cur?.id === String(m.id) ? _cur.msg : m;
    const act = b.dataset.msgAct;
    if (act === 'archive' || act === 'unarchive') _doArchive(now);
    else if (act === 'unread') _markRead(now, false).then(() => _kit?.close()).catch(_fail);
    else if (act === 'delete') _doDelete(now);
    else if (act === 'open') _openSource(now);
  });
  _drawThread(m);
}

function _doArchive(m) {
  const archived = !m.archived;
  _archive(m, archived).then(() => {
    if (_kit?.state.openId === String(m.id)) _kit.close();
    uiModule.undoToastFor?.(archived ? 'Message archived' : 'Message moved out of the archive', () => {
      _archive({ ...m, archived }, !archived).then(() => _kit?.reload({ keepScroll: true })).catch(_fail);
    });
  }).catch(_fail);
}

async function _doDelete(m) {
  const ok = await uiModule.styledConfirm('Delete this message for good? It cannot be brought back.',
    { title: 'Delete message', confirmText: 'Delete', danger: true, focus: 'cancel' });
  if (ok !== true) return;
  try {
    await apiJson(`${API}/${_enc(m.id)}`, { method: 'DELETE', fallback: 'Could not delete the message' });
    _kit?.remove(m.id);
    refreshUnread();
  } catch (e) { _fail(e); }
}

function _openSource(m) {
  let href = '';
  if (m.source_kind === 'chat' && m.source_id) href = `#open=chat:${m.source_id}`;
  else if (m.source_id) href = `#automation-${_enc(m.source_id)}${m.run_id ? `&run=${_enc(m.run_id)}` : ''}`;
  if (!href) return;
  openHref(href);
  if (isPhone()) closeMessages();
}

function _onDetail(item) {
  if (!item) {
    _cur = null;
    clearTimeout(_pollTimer);
    _pollTimer = null;
    return;
  }
  if (!item.read) _markRead(item, true).catch(() => {});
}


function _winShown() { return !!(_win?.isOpen() && isWindowShown(document.getElementById(ID))); }

export function isMessagesOpen() { return _winShown(); }

function _mountKit(host) {
  _kit = createListKit(host, {
    key: 'messages',
    noun: ['message', 'messages'],
    title: 'Messages',
    icon: 'messages',
    layout: 'stack',
    rows: 'list',
    classes: { root: 'messages-lk' },
    ids: { list: 'messages-list', detail: 'messages-detail' },
    listLabel: 'Messages',
    detailLabel: 'Message',
    search: false,
    pageSize: PAGE,
    load: _load,
    fetchItem: id => _fetchOne(id),
    chips: [
      { key: 'inbox', label: 'Current', icon: 'messages', title: 'Messages not archived' },
      { key: 'archived', label: 'Archived', icon: CONCEPT.archive, title: 'Archived messages' },
    ],
    chipsLabel: 'Message views',
    filter: 'inbox',
    actions: [
      { key: 'read-all', label: 'Mark all read', icon: 'mail-open', id: 'messages-mark-all', primary: true,
        title: 'Mark every message read', run: () => _markAllRead() },
    ],
    row: m => _rowHtml(m),
    rowClass: m => (m.read ? '' : 'msg-row-unread'),
    menu: m => _menu(m),
    empty: st => (st.filter === 'archived'
      ? { icon: 'archive', text: 'Nothing archived.' }
      : { icon: 'messages', text: 'No messages yet. Automations and chats that send you something show up here.' }),
    errorText: "Couldn't load messages.",
    loadingText: 'Loading messages…',
    detail: {
      head: m => _headHtml(m),
      defaultTab: 'message',
      tabs: [{ key: 'message', label: 'Message', load: (item, { signal }) => _fetchOne(item.id, signal),
        render: (el, item, data) => _renderMessage(el, item, data), errorText: "Couldn't load the message." }],
    },
    escapeLayer: (when, dismiss) => _win.escapeLayer(when, dismiss),
    liveAreas: ['messages'],
    windowKey: KEY,
    history: KEY,
    onDraw: k => _paintCount(k),
    onLoad: k => _paintCount(k),
    onDetail: item => _onDetail(item),
  });
  _setUnread(_unread);
}

async function _markAllRead() {
  try {
    await apiJson(`${API}/read-all`, { method: 'POST', body: {}, fallback: 'Could not mark them read' });
    await _kit?.reload({ keepScroll: true });
    refreshUnread();
  } catch (e) { _fail(e); }
}

const TABS = {
  needs: { label: 'Needs you', icon: 'circle-help', count: () => needsCount() },
  messages: { label: 'Messages', icon: CONCEPT.messages, count: () => _unread },
  notes: { label: 'Notifications', icon: 'bell', count: () => unseenNotifications() },
};

const _pane = tab => _win?.modal.querySelector(`#inbox-pane-${tab}`);

/** Where the bell's count comes from; Messages has its own button. */
function _firstTab() { return INBOX_TABS.find(k => k !== KEY && TABS[k].count()) || 'needs'; }

function _paintTabs() {
  for (const b of _win?.modal.querySelectorAll('[data-inbox-tab]') || []) {
    const key = b.dataset.inboxTab;
    const n = TABS[key].count();
    b.classList.toggle('active', key === _tab);
    b.setAttribute('aria-selected', String(key === _tab));
    b.tabIndex = key === _tab ? 0 : -1;
    b.querySelector('.inbox-tab-count').textContent = n ? badgeText(n) : '';
  }
}

function _showTab(tab, { focus = false } = {}) {
  if (!_win || !TABS[tab]) return;
  if (tab !== _tab) {
    if (_tab === 'needs') unmountNeeds();
    if (_tab === 'notes') unmountNotes();
    _tab = tab;
    for (const k of INBOX_TABS) _pane(k).hidden = k !== tab;
    if (tab === 'needs') mountNeeds(_pane(tab));
    else if (tab === 'notes') mountNotes(_pane(tab));
    else if (!_kit) _mountKit(_pane(tab));
  }
  _paintTabs();
  _paintLauncher();
  if (focus) _win.modal.querySelector(`[data-inbox-tab="${tab}"]`)?.focus();
}

function _tabsHtml() {
  return `<div class="lib-tabs inbox-window-tabs" role="tablist" aria-label="Inbox">${INBOX_TABS.map(k =>
    `<button type="button" class="lib-tab" role="tab" id="inbox-tab-${k}" data-inbox-tab="${k}" aria-controls="inbox-pane-${k}">${_ico(TABS[k].icon, 12)}<span>${TABS[k].label}</span><span class="inbox-tab-count"></span></button>`).join('')}</div>`;
}

function _wireTabs(bar) {
  bar.addEventListener('click', (e) => {
    const b = e.target.closest('[data-inbox-tab]');
    if (b) _showTab(b.dataset.inboxTab);
  });
  bar.addEventListener('keydown', (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const n = INBOX_TABS.length;
    _showTab(INBOX_TABS[(INBOX_TABS.indexOf(_tab) + step + n) % n], { focus: true });
  });
}

/** Open (or raise) the Inbox; `id` = a message to show, `tab` one of INBOX_TABS. */
export function openMessages({ id, tab } = {}) {
  const want = id ? 'messages' : tab;
  const modal = document.getElementById(ID);
  if (_win?.isOpen() && modal) {
    modal.classList.remove('hidden', 'modal-minimized');
    if (want) _showTab(want);
    if (id) _kit?.open(String(id), { focus: true });
    else focusIntoWindow(modal);
    return;
  }
  _tab = '';
  _win = buildToolWindow({
    id: ID, titleId: 'messages-window-title', closeId: 'messages-window-close',
    title: 'Inbox', icon: _ico('bell', 14),
    contentClass: 'automations-modal-content messages-window-content',
    onClose: () => closeMessages(),
    body: `${_tabsHtml()}<div class="modal-body messages-body" id="messages-body">${INBOX_TABS.map(k =>
      `<div class="inbox-pane" role="tabpanel" id="inbox-pane-${k}" aria-labelledby="inbox-tab-${k}" tabindex="-1" hidden></div>`).join('')}</div>`,
  });
  _wireTabs(_win.modal.querySelector('.inbox-window-tabs'));
  _showTab(want || _firstTab());
  if (id) _kit.open(String(id), { focus: true });
  else requestAnimationFrame(() => focusIntoWindow(_win?.modal));
}

export function closeMessages() {
  _cur = null;
  clearTimeout(_pollTimer);
  _pollTimer = null;
  unmountNeeds();
  unmountNotes();
  _tab = '';
  const kit = _kit;
  _kit = null;
  kit?.destroy();
  const win = _win;
  _win = null;
  if (win) win.close();
  _paintLauncher();
}


const _soon = debounce(() => {
  if (document.hidden) return;
  refreshUnread();
  if (_cur?.msg?.can_reply) _refreshThread();
}, PING_MS);
const _threadSoon = debounce(() => { if (!document.hidden && _cur?.msg?.can_reply) _refreshThread(); }, PING_MS);

function _start() {
  window.addEventListener('outis:message-answered', (e) => {
    const msg = e.detail?.message;
    if (msg?.id) {
      if (_cur?.id === String(msg.id)) _cur.msg = { ..._cur.msg, ...msg, thread: _cur.msg.thread };
      _patch(msg);
    }
    if (_cur?.msg?.can_reply) _refreshThread();
  });
  document.getElementById(LAUNCHER)?.addEventListener('click', () => {
    if (_tab === KEY && _winShown()) closeMessages(); else openMessages({ tab: KEY });
  });
  onBadges((key) => { if (key === KEY) _paintTabs(); });
  window.addEventListener(FEED_EVENT, () => { renderNotes(); _paintTabs(); });
  liveSubscribe('messages', () => _soon());
  liveSubscribe('automations', () => _threadSoon());
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshUnread(); });
  setTimeout(refreshUnread, FIRST_READ_MS);
}

/** Bell pressed while the Messages tab shows: the bell's own tab. False: a normal toggle. */
export function bellFromMessages() {
  if (_tab !== KEY || !_winShown()) return false;
  _showTab(_firstTab());
  return true;
}

registerOpener(KEY, ({ toggle, id, tab } = {}) => {
  if (toggle && _winShown() && !id && !tab) { closeMessages(); return; }
  openMessages({ id, tab });
});

const messagesModule = { openMessages, closeMessages, isMessagesOpen, refreshUnread, bellFromMessages };
if (typeof window !== 'undefined') {
  window.messagesModule = messagesModule;
  _start();
}
export default messagesModule;
