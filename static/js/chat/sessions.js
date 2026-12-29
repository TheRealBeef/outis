import Storage from '../ui/boot/storage.js';
import { setChatDocsButton } from './docsButton.js';
import { BRAND_NAME } from '../ui/theme/branding.js';
import uiModule, { autoResize, styledPrompt } from '../ui/widgets/ui.js?v=20261027b9';
import { TAG_ICON, editTags, openTagPicker, tagCounts } from './itemTags.js';
import { emptyState, errorState } from '../ui/widgets/panelStates.js';
import chatRenderer from './renderer.js?v=20261027b9';
import { providerLogo } from '../models/providers.js';
import { initModelPicker, updateModelPicker } from '../models/picker.js?v=20261027b9';
import { actionMenuRank, orderActionMenuItems, SELECT_MENU_ICON } from '../ui/widgets/actionMenuOrder.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { refreshRecapCard, clearRecapCard } from './summaries.js';
import { refreshBranchLink } from './branch.js';
import { refreshOutsideContentLine } from '../trust/outsideContent.js';
import { registerContextMenu, itemsFromDropdown } from '../ui/widgets/contextMenu.js';
import { moveToTrash, moveManyToTrash, undoToast } from '../data/trash.js';
import { noticeNewChats, projectOfChat, projectChoices, moveChatToProject, leaveProject, newProjectWithChat, claimPendingChat, projectIcon } from '../projects/index.js';
import { CLOSE_ICON } from '../ui/widgets/closeIcon.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { copyText } from '../ui/widgets/clipboard.js';
import { AUTOMATIONS_FOLDER, plainChats } from './chatNav.js';
import { dayBucket, fmtTime } from '../ui/widgets/fmtTime.js';
import { apiJson } from '../ui/boot/http.js';
import { createSelectMode } from '../ui/widgets/selectMode.js';
import { placeNear, PLACE_MARGIN, clamp } from '../ui/widgets/placement.js';
import { scopedKey } from '../ui/boot/userScope.js';
import { setWindowBadge } from '../ui/window/windowBadges.js';
import * as researchJobs from '../research/jobs.js?v=20261027b9';
import { isChatsWindowOpen } from './chatsWindow.js';
import { seenApi } from '../ui/widgets/newSince.js';
import { subscribe as liveSubscribe, touches as liveTouches, connected as liveConnected } from '../ui/live.js';
import { patchKeyed } from '../ui/widgets/rowPatch.js';
import { keepComposer, openComposer, adoptComposer, dropChat } from './drafts.js';

const API_BASE = window.location.origin;

let sessions = [];
let currentSessionId = null;
let _sessionNavToken = 0;
let _skipAutoSelect = false;
let _blankChosen = false;
let _suppressNextSessionLoading = false;
let _composerOpened = false;
let _rootFreshChatApplied = false;
const HISTORY_DISPLAY_CHAR_LIMIT = 160000;
const HISTORY_DISPLAY_TAIL_CHARS = 20000;
const HISTORY_PAGE_LIMIT_MOBILE = 8;
const HISTORY_PAGE_LIMIT_DESKTOP = 24;

const SIDEBAR_MAX_VISIBLE = 10;
const FOLDER_MAX_VISIBLE = 5;
let _showAllSessions = false;
let _expandedFolders = {};
let _sortMode = Storage.get('outis-session-sort') || 'active';
const SESSION_TAG_FILTER_KEY = 'outis-session-tag-filter';
const SESSION_ROW_TAG_CHIPS = 1;
let _tagFilter = Storage.get(SESSION_TAG_FILTER_KEY) || '';
const DATE_SECTION_COLLAPSE_KEY = 'ody-session-date-section-collapsed';
let _autoCreateInProgress = false;
const _INCOGNITO_SESSIONS_KEY = 'ody-incognito-sessions';
const _LAST_SESSION_KEY = 'lastSessionId';
const _tabLast = {
  get() { return Storage.session.get(_LAST_SESSION_KEY); },
  set(id) { Storage.session.set(_LAST_SESSION_KEY, id); },
  remove() { Storage.session.remove(_LAST_SESSION_KEY); },
};
Storage.remove(_LAST_SESSION_KEY);
const _isMac = /Mac|iPhone|iPad/.test(navigator.platform);
const _mod = _isMac ? '⌘' : 'Ctrl';
let _historyPager = null;
const _serverStreamChecksInFlight = new Set();
const _serverStreamRecheck = new Set();
const _answerRereads = new Set();
const _serverStreamPolls = new Set();
const _serverStreamAbsentUntil = new Map();
const SERVER_STREAM_ABSENT_TTL_MS = 30000;
export const PREPARING_WAIT_MAX_MS = 300000;
const DETACHED_RETRY_MS = 1500;
const DETACHED_PING_READ_MS = 200;
const DETACHED_BACKSTOP_MS = 60000;
const DETACHED_PREPARING_MS = 5000;

function _forceExitIncognitoUi() {
  const chk = document.getElementById('incognito-toggle');
  const wasIncognito = !!(chk && chk.checked);
  if (chk) chk.checked = false;
  if (wasIncognito) window.personaChooser?.syncChip?.();

  const indicator = document.getElementById('incognito-indicator');
  if (indicator) indicator.style.display = 'none';

  const btn = document.getElementById('incognito-btn');
  if (btn) {
    btn.classList.remove('active');
    btn.title = 'Nobody mode: a private chat with no memory or skills, and nothing saved';
    btn.innerHTML = svgIcon('eye', { size: 18 }) + '<span class="incognito-label">Nobody</span>';
  }

  const welcomeName = document.querySelector('.welcome-name');
  if (welcomeName && welcomeName.dataset.originalHtml) {
    welcomeName.innerHTML = welcomeName.dataset.originalHtml;
    delete welcomeName.dataset.originalHtml;
  }

  const welcomeSub = document.getElementById('welcome-sub');
  if (welcomeSub && welcomeSub.dataset.originalText) {
    welcomeSub.textContent = welcomeSub.dataset.originalText;
    delete welcomeSub.dataset.originalText;
    welcomeSub.style.display = '';
  }

  const tip = document.getElementById('welcome-tip');
  if (tip && Object.prototype.hasOwnProperty.call(tip.dataset, 'originalTip')) {
    tip.textContent = tip.dataset.originalTip;
    delete tip.dataset.originalTip;
    tip.classList.remove('nobody-session-note');
    tip.style.opacity = '';
    tip.style.marginTop = '';
  }

  if (wasIncognito) {
    const toggleState = Storage.getJSON(Storage.KEYS.TOGGLES, {}) || {};
    const restoreMode = toggleState.nobody_prev_mode || toggleState.mode || 'agent';
    delete toggleState.nobody_prev_mode;
    ['web_agent', 'bash_agent', 'web_chat', 'bash_chat'].forEach(k => {
      if (toggleState[k] === false) delete toggleState[k];
    });
    Storage.setJSON(Storage.KEYS.TOGGLES, toggleState);
    if (typeof window.__outisSetChatMode === 'function') {
      window.__outisSetChatMode(restoreMode === 'chat' ? 'chat' : 'agent');
    }
  }
}

function _paintSessionLoading(chatHistory, label = 'Loading chat') {
  if (!chatHistory) return;
  if (chatRenderer.hideWelcomeScreen) chatRenderer.hideWelcomeScreen();
  chatHistory.style.transition = '';
  chatHistory.style.opacity = '1';
  chatHistory.classList.add('no-animate');
  chatHistory.innerHTML = '';

  const wrap = document.createElement('div');
  wrap.className = 'session-loading-state session-loading-skeleton';
  wrap.setAttribute('role', 'status');
  wrap.setAttribute('aria-live', 'polite');
  wrap.setAttribute('aria-label', label);

  const viewportHeight = chatHistory.clientHeight || window.innerHeight || 720;
  const bubbleCount = clamp(Math.ceil(viewportHeight / 86), 8, 16);
  for (let i = 0; i < bubbleCount; i += 1) {
    const bubble = document.createElement('div');
    bubble.className = `session-skeleton-bubble ${i % 2 ? 'is-user' : 'is-ai'}`;
    const lines = i % 4 === 1 ? 2 : (i % 4 === 3 ? 3 : 4);
    for (let j = 0; j < lines; j += 1) {
      const line = document.createElement('div');
      line.className = 'session-skeleton-line';
      line.style.width = `${[72, 92, 58, 82][(i + j) % 4]}%`;
      bubble.appendChild(line);
    }
    wrap.appendChild(bubble);
  }
  chatHistory.appendChild(wrap);
}

function _updateSessionLoading(chatHistory, label) {
  const el = chatHistory?.querySelector('.session-loading-state');
  if (el) el.setAttribute('aria-label', label);
}

function _nextPaint() {
  return new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
}

function _displayHistoryContent(content) {
  const text = String(content || '');
  if (text.length <= HISTORY_DISPLAY_CHAR_LIMIT) return text;
  const head = text.slice(0, HISTORY_DISPLAY_CHAR_LIMIT - HISTORY_DISPLAY_TAIL_CHARS);
  const tail = text.slice(-HISTORY_DISPLAY_TAIL_CHARS);
  const omitted = text.length - head.length - tail.length;
  return [
    `> Large message display clipped (${omitted.toLocaleString()} characters omitted). Full content remains stored in chat history/export.`,
    '',
    head,
    '',
    '```text',
    `[... ${omitted.toLocaleString()} characters omitted from on-screen history render ...]`,
    '```',
    '',
    tail,
  ].join('\n');
}

function _stripUserVisionBlocks(text) {
  return String(text || '').replace(
    /\n*\[Image: ([^\]]+)\]\n[\s\S]*?(?=\n*\[Image: |\n*\[Image attached: |\n*=== File: |\n*\[PDF content\]:|$)/g,
    ''
  ).trim();
}

function _historyPageLimit() {
  return window.innerWidth <= 768 ? HISTORY_PAGE_LIMIT_MOBILE : HISTORY_PAGE_LIMIT_DESKTOP;
}

function _historyUrl(id, { limit = null, offset = null } = {}) {
  const url = new URL(`${API_BASE}/api/history/${id}`);
  if (limit != null) url.searchParams.set('limit', String(limit));
  if (offset != null) url.searchParams.set('offset', String(offset));
  return url.toString();
}

function _addHistoryMessageWithFullRenderer(role, content, modelName, meta) {
  const box = document.getElementById('chat-history');
  if (!box) return [];
  const marker = document.createComment('history-message');
  box.appendChild(marker);
  let rendered = null;
  try {
    rendered = chatRenderer.addMessage(role, content, modelName, meta);
  } catch (e) {
    marker.remove();
    throw e;
  }
  const nodes = [];
  let node = marker.nextSibling;
  while (node) {
    const next = node.nextSibling;
    nodes.push(node);
    node = next;
  }
  marker.remove();
  return nodes.length ? nodes : (rendered ? [rendered] : []);
}

function _renderHistoryMessage(msg, modelName) {
  const meta = msg.metadata ? { ...msg.metadata, _fromHistory: true } : null;
  let displayContent;
  if (typeof msg.content === 'string') {
    displayContent = _displayHistoryContent(msg.content);
  } else if (Array.isArray(msg.content)) {
    displayContent = _displayHistoryContent(msg.content.filter(p => p.type === 'text').map(p => p.text).join('\n').trim());
  } else {
    displayContent = '';
  }
  if (msg.role === 'user') {
    displayContent = _stripUserVisionBlocks(displayContent);
    const trimmed = displayContent.trim();
    if (
      trimmed === 'Continue where you left off' ||
      trimmed === 'Continue from where you left off.' ||
      trimmed.startsWith('Your message was cut off.') ||
      trimmed.startsWith('Your previous response was interrupted.') ||
      displayContent.includes('[Instruction: Rewrite') ||
      displayContent.includes('[Instruction: Explain')
    ) {
      return null;
    }
    const docEditMatch = displayContent.match(/^In the document, edit this specific text \((lines? [\d-]+)\):\n```\n([\s\S]*?)\n```\n\nInstruction: ([\s\S]*)$/);
    if (docEditMatch) {
      displayContent = `[Doc edit: ${docEditMatch[1]}] ${docEditMatch[3]}`;
    }
  }
  return _addHistoryMessageWithFullRenderer(msg.role, displayContent, modelName, meta);
}

function _clearHistoryPager() {
  const box = document.getElementById('chat-history');
  if (_historyPager?.handler && box) {
    box.removeEventListener('scroll', _historyPager.handler);
  }
  _historyPager = null;
}

function _installHistoryPager(id, pageInfo, modelName) {
  const box = document.getElementById('chat-history');
  _clearHistoryPager();
  if (!box || !pageInfo || !pageInfo.has_more_before) return;

  _historyPager = {
    sessionId: id,
    offset: Number(pageInfo.offset || 0),
    limit: Number(pageInfo.limit || _historyPageLimit()),
    loading: false,
    done: false,
    modelName,
    handler: null,
  };

  const loadOlder = async (force = false) => {
    if (!_historyPager || _historyPager.loading || _historyPager.done) return;
    if (_historyPager.sessionId !== currentSessionId) return;
    if (!force && box.scrollTop > 90) return;

    const nextOffset = Math.max(0, _historyPager.offset - _historyPager.limit);
    const nextLimit = _historyPager.offset - nextOffset;
    if (nextLimit <= 0) {
      _historyPager.done = true;
      return;
    }

    _historyPager.loading = true;
    const anchor = box.querySelector('.msg, .agent-thread, .gallery-bubble');
    const beforeHeight = box.scrollHeight;
    try {
      const res = await fetch(_historyUrl(_historyPager.sessionId, { limit: nextLimit, offset: nextOffset }));
      const data = await res.json();
      if (!_historyPager || _historyPager.sessionId !== currentSessionId) return;
      const newEls = [];
      for (const msg of data.history || []) {
        if (msg.role !== 'user' && msg.role !== 'assistant' && !(msg.role === 'system' && (msg.metadata?.compacted || msg.metadata?.compaction_event || msg.metadata?.handoff || msg.metadata?.chat_type))) continue;
        const els = _renderHistoryMessage(msg, _historyPager.modelName);
        if (Array.isArray(els)) newEls.push(...els);
      }
      for (const el of newEls) {
        box.insertBefore(el, anchor || box.firstChild);
      }
      _historyPager.offset = Number(data.offset || nextOffset);
      _historyPager.done = !data.has_more_before;
      if (window.hljs) {
        newEls.forEach(el => el.querySelectorAll('pre code:not(.hljs)').forEach(block => window.hljs.highlightElement(block)));
      }
      const heightDelta = box.scrollHeight - beforeHeight;
      box.scrollTop += heightDelta;
    } catch (e) {
      console.warn('Failed to load older chat history:', e);
    } finally {
      if (_historyPager) _historyPager.loading = false;
    }
  };

  _historyPager.handler = () => {
    if (box.scrollTop <= 90) loadOlder();
  };
  _historyPager.loadOlder = loadOlder;
  box.addEventListener('scroll', _historyPager.handler, { passive: true });
}

function hasOlderHistory() {
  return !!(_historyPager && !_historyPager.done && _historyPager.sessionId === currentSessionId);
}

/** Load every older page (copy, print). False when some could not be loaded. */
async function loadWholeHistory() {
  while (hasOlderHistory()) {
    if (_historyPager.loading) { await new Promise(r => setTimeout(r, 100)); continue; }
    const before = _historyPager.offset;
    await _historyPager.loadOlder(true);
    if (hasOlderHistory() && _historyPager.offset === before) return false;
  }
  return true;
}

export async function revealMessage(messageId, { maxPages = 50 } = {}) {
  const box = document.getElementById('chat-history');
  if (!box || !messageId) return false;
  const sel = `[data-db-id="${CSS.escape(String(messageId))}"]`;
  let node = box.querySelector(sel);
  for (let i = 0; !node && i < maxPages && hasOlderHistory(); i++) {
    if (_historyPager.loading) await new Promise(r => setTimeout(r, 100));
    else await _historyPager.loadOlder(true);
    node = box.querySelector(sel);
  }
  if (!node) return false;
  _holdHistoryAutoScroll(box);
  await _nextPaint();
  const inView = () => {
    const b = box.getBoundingClientRect(), r = node.getBoundingClientRect();
    return node.isConnected && r.bottom > b.top && r.top < b.bottom;
  };
  node.scrollIntoView({ block: 'center', behavior: 'instant' });
  node.classList.add('trust-source-target');
  setTimeout(() => node.classList.remove('trust-source-target'), 2400);
  await new Promise(r => setTimeout(r, 300));
  if (!inView()) node.scrollIntoView({ block: 'center', behavior: 'instant' });
  return true;
}

/** Chat pane error: not found, or Retry. */
function _renderChatLoadError(box, id, status) {
  if (!box) return;
  if (chatRenderer.hideWelcomeScreen) { try { chatRenderer.hideWelcomeScreen(); } catch (_) {} }
  box.style.opacity = '1';
  box.classList.remove('no-animate');
  const notFound = status === 404;
  box.replaceChildren(errorState({
    text: notFound ? 'Chat not found. It may have been deleted.' : "Couldn't load this chat.",
    onRetry: notFound ? null : () => selectSession(id),
    className: 'chat-load-error',
  }));
}

/** Images that load late keep a bottom-pinned chat at the bottom. */
function _installImagePin(box) {
  if (!box) return;
  box._outisPinned = true;
  if (box._outisImagePin) return;
  box._outisImagePin = true;
  let last = box.scrollTop;
  box.addEventListener('scroll', () => {
    const gap = box.scrollHeight - box.clientHeight - box.scrollTop;
    if (box.scrollTop < last - 2) box._outisPinned = gap <= 120;
    else if (gap <= 120) box._outisPinned = true;
    last = box.scrollTop;
  }, { passive: true });
  box.addEventListener('load', (e) => {
    if (e.target?.tagName !== 'IMG' || !box._outisPinned) return;
    box.scrollTop = box.scrollHeight;
  }, true);
}

function _holdHistoryAutoScroll(box) {
  uiModule.restoreHistoryScroll({ box, scrollTop: box.scrollTop, stickToBottom: false });
  uiModule.setAutoScroll(false);
  const near = () => box.scrollHeight - box.clientHeight - box.scrollTop <= 120;
  const onScroll = () => {
    if (!near()) return;
    uiModule.setAutoScroll(true);
    box.removeEventListener('scroll', onScroll);
  };
  box.addEventListener('scroll', onScroll, { passive: true });
}

function _getIncognitoIds() {
  const ids = Storage.session.getJSON(_INCOGNITO_SESSIONS_KEY, []);
  return Array.isArray(ids) ? ids : [];
}
function _markIncognito(sid) {
  const ids = _getIncognitoIds();
  if (!ids.includes(sid)) { ids.push(sid); Storage.session.setJSON(_INCOGNITO_SESSIONS_KEY, ids); }
}
function _isIncognitoSession(sid) { return _getIncognitoIds().includes(sid); }
async function _cleanupIncognitoSessions() {
  const ids = _getIncognitoIds();
  const toDelete = ids.filter(sid => sid !== currentSessionId);
  if (toDelete.length) {
    Storage.session.setJSON(_INCOGNITO_SESSIONS_KEY, ids.filter(sid => sid === currentSessionId));
  }
  const left = await deleteChatsForGood(toDelete);
  if (left && !_incognitoLeftWarned) {
    _incognitoLeftWarned = true;
    uiModule.showError(`Couldn't delete ${left === 1 ? 'a Nobody chat' : `${left} Nobody chats`}. Outis tries again next time it loads.`);
  }
}
let _incognitoLeftWarned = false;

const _PENDING_DELETES_KEY = 'outis-pending-chat-deletes';
function _pendingDeletes() {
  const ids = Storage.getJSON(scopedKey(_PENDING_DELETES_KEY), []);
  return Array.isArray(ids) ? ids.filter(id => typeof id === 'string' && id) : [];
}
function _setPendingDeletes(ids) {
  if (ids.length) Storage.setJSON(scopedKey(_PENDING_DELETES_KEY), ids);
  else Storage.remove(scopedKey(_PENDING_DELETES_KEY));
}

/** Delete chats for good, plus earlier ones still pending; returns how many of `ids` are still left
 *  (queued for the next load). Refused deletes (401 / 403) are dropped with a message, not retried. */
export async function deleteChatsForGood(ids = []) {
  const want = [...new Set([..._pendingDeletes(), ...ids])];
  if (!want.length) return 0;
  _setPendingDeletes(want);
  const outcome = await Promise.all(want.map(async (sid) => {
    try {
      const res = await fetch(_sessionDeletionUrl(sid), { method: 'DELETE', credentials: 'same-origin' });
      if (res.ok || res.status === 404) return 'done';
      return (res.status === 401 || res.status === 403) ? 'refused' : 'retry';
    } catch (_) { return 'retry'; }
  }));
  const settled = new Set(want.filter((_, i) => outcome[i] !== 'retry'));
  settled.forEach(sid => dropChat(sid));
  const refused = want.filter((_, i) => outcome[i] === 'refused');
  const left = _pendingDeletes().filter(id => !settled.has(id));
  _setPendingDeletes(left);
  if (left.length) console.warn('[sessions] chats not deleted yet', left);
  if (refused.length) {
    uiModule.showError(`Couldn't delete ${refused.length === 1 ? 'a chat' : `${refused.length} chats`}: not allowed. Not retried.`);
  }
  return [...new Set(ids)].filter(id => !settled.has(id)).length;
}

const _researchingSessions = new Set();
const _researchMarks = new Map();
const _streamingSessions = new Set();
const _unreadSessions = new Set();
const UNREAD_LIST = 'chats';

/** Rows from the server: their `unread` wins; `whole` = full list (ids not in it drop). */
function _absorbUnread(rows, { whole = false } = {}) {
  if (whole) _unreadSessions.clear();
  for (const r of rows || []) {
    if (!r || r.id == null) continue;
    if (r.unread) _unreadSessions.add(String(r.id));
    else _unreadSessions.delete(String(r.id));
  }
}

function _viewing(sid) {
  return !!sid && currentSessionId === sid && document.visibilityState === 'visible';
}

/** Tell the server this chat's answer was seen. A mark sent before the answer is stored is skipped there;
 *  the row read after the run ends says unread again and `_reconcileUnread` marks once more. */
function _postSeen(sid) {
  seenApi.mark(UNREAD_LIST, sid).catch(() => { /* next row read retries */ });
}

/** The chat this tab shows is never unread: mark it when a server read says it is. */
function _reconcileUnread() {
  const sid = currentSessionId;
  if (sid && _unreadSessions.has(sid) && _viewing(sid)) {
    _unreadSessions.delete(sid);
    _postSeen(sid);
  }
  _updateResearchDots();
  _updateRailNotifs();
}

/** Re-read unread chats (seen pings: marked on another device / tab). */
async function _refreshUnread() {
  let st;
  try { st = await seenApi.state(UNREAD_LIST); } catch (_) { return; }
  const ids = new Set((st?.items || []).map(i => String(i.id)));
  const running = new Set(sessions.filter(s => s.running).map(s => String(s.id)));
  _unreadSessions.clear();
  ids.forEach(id => { if (!running.has(id)) _unreadSessions.add(id); });
  _reconcileUnread();
}

let _unreadPingTimer = 0;
try {
  liveSubscribe('chats', (ping) => {
    if (!ping || !(ping.resync || (Array.isArray(ping.what) && ping.what.includes('seen')))) return;
    clearTimeout(_unreadPingTimer);
    _unreadPingTimer = setTimeout(_refreshUnread, 300);
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') _reconcileUnread();
  });
} catch (_) { /* no live feed (tests) */ }

let _sessionListFocused = false;

/** Clear current session from UI (after delete/archive). */
function _deselectCurrentSession(sid) {
  if (currentSessionId !== sid) return;
  keepComposer();
  currentSessionId = null;
  openComposer('');
  _announceBlank(sid);
  uiModule.el('chat-history').innerHTML = '';
  uiModule.el('current-meta').textContent = BRAND_NAME + ' Chat';
  _tabLast.remove();
  history.replaceState(null, '', window.location.pathname);
  if (window.chatModule && window.chatModule.showWelcomeScreen) {
    window.chatModule.showWelcomeScreen();
  }
  const submitBtn = document.querySelector('.send-btn');
  if (submitBtn) {
    submitBtn.dataset.mode = '';
    delete submitBtn.dataset.phase;
    submitBtn.classList.remove('recording');
  }
  if (window._updateSendBtnIcon) window._updateSendBtnIcon();
}

function _removeSessionFromLocalState(sid) {
  if (!sid) return;
  const id = String(sid);
  sessions = sessions.filter(s => String(s.id) !== id);
  _selectedIds.delete(id);
  try {
    const savedOrder = Storage.get('session-order');
    if (savedOrder) {
      const orderIds = JSON.parse(savedOrder);
      if (Array.isArray(orderIds) && orderIds.some(x => String(x) === id)) {
        Storage.setJSON('session-order', orderIds.filter(x => String(x) !== id));
      }
    }
  } catch (e) {
    console.warn('Failed to prune deleted session order:', e);
  }
  document.querySelectorAll('.list-item[data-session-id]').forEach(el => {
    if (String(el.dataset.sessionId) === id) el.remove();
  });
  _deselectCurrentSession(id);
}

function _normalizeSessionsList(fetched) {
  if (!Array.isArray(fetched)) return [];
  const seen = new Set();
  const unique = [];
  for (const session of fetched) {
    if (!session || session.id == null) continue;
    const id = String(session.id);
    if (seen.has(id)) continue;
    seen.add(id);
    unique.push(session);
  }
  return unique;
}

export function initDependencies() {}

const FOLDER_STATE_KEY = 'outis-folder-state';
const FOLDER_ORDER_KEY = 'outis-folder-order';

function loadFolderState() {
  return Storage.getJSON(FOLDER_STATE_KEY, {});
}
function saveFolderState(state) {
  Storage.setJSON(FOLDER_STATE_KEY, state);
}
function loadFolderOrder() {
  return Storage.getJSON(FOLDER_ORDER_KEY, []);
}
function saveFolderOrder(order) {
  Storage.setJSON(FOLDER_ORDER_KEY, order);
}
function _isFolderCollapsed(state, name) {
  return state[name] === false;
}
function _listedChats(rows) {
  return plainChats(rows, { get: projectOfChat });
}

/** Unique folder names of current sessions. */
function getFolderNames() {
  const names = new Set();
  sessions.forEach(s => { if (s.folder) names.add(s.folder); });
  return Array.from(names).sort();
}

function _heldInAutomations(s) {
  return !!s && s.folder === AUTOMATIONS_FOLDER;
}
function _folderMoveRefusal(sessionId, folderName) {
  const s = sessions.find(x => String(x.id) === String(sessionId));
  const from = (s && s.folder) || '';
  const to = folderName || '';
  if (from === to) return '';
  if (_heldInAutomations(s)) return 'Automation chats stay in the Automations folder';
  if (to === AUTOMATIONS_FOLDER) return 'The Automations folder holds automation chats only';
  return '';
}
let _draggedSessionId = '';  // Dragged chat (dragover can't read it)

/** Move session to folder via API. Resolves true when moved. */
async function moveToFolder(sessionId, folderName) {
  const refusal = _folderMoveRefusal(sessionId, folderName);
  if (refusal) { uiModule.showToast(refusal); return false; }
  const fd = new FormData();
  fd.append('folder', folderName || '');
  if (!folderName) fd.append('clear_folder', 'true');  // '' alone never cleared it
  try {
    await apiJson(`${API_BASE}/api/session/${encodeURIComponent(sessionId)}`, { method: 'PATCH', form: fd, fallback: 'Could not move the chat' });
  } catch (e) {
    uiModule.showToast(e.message);
    return false;
  }
  const s = sessions.find(x => x.id === sessionId);
  if (s) s.folder = folderName || null;
  renderSessionList();
  return true;
}

function wireFolderDropTarget(header, folderName) {
  header.addEventListener('dragover', (e) => {
    const types = Array.from(e.dataTransfer?.types || []);
    if (!types.includes('application/x-outis-session')) return;
    // No drop target for refused move.
    if (_draggedSessionId && _folderMoveRefusal(_draggedSessionId, folderName)) {
      e.dataTransfer.dropEffect = 'none';
      return;
    }
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    header.classList.add('drag-over');
  });
  header.addEventListener('dragleave', (e) => {
    if (!header.contains(e.relatedTarget)) header.classList.remove('drag-over');
  });
  header.addEventListener('drop', async (e) => {
    e.preventDefault();
    e.stopPropagation();
    header.classList.remove('drag-over');
    const sessionId = e.dataTransfer.getData('application/x-outis-session');
    if (!sessionId) return;
    const session = sessions.find(s => String(s.id) === String(sessionId));
    if (!session || (session.folder || '') === (folderName || '')) return;
    if (!(await moveToFolder(sessionId, folderName))) return;
    uiModule.showToast(folderName ? `Moved to ${folderName}` : 'Removed from folder');
  });
}

/** "Move to folder" submenu for session dropdown. */
function buildFolderSubmenu(sessionId, currentFolder, dropdown) {
  const folders = getFolderNames();

  const moveItem = document.createElement('div');
  moveItem.className = 'dropdown-item-compact';
  moveItem.style.position = 'relative';
  const _folderIcon = svgIcon('folder', { size: 14 });
  moveItem.innerHTML = '<span class="dropdown-icon">' + _folderIcon + '</span><span>Move to folder</span>';

  const sub = document.createElement('div');
  sub.className = 'dropdown session-folder-submenu';

  const noneOpt = document.createElement('div');
  noneOpt.className = 'dropdown-item-compact';
  if (!currentFolder) noneOpt.style.opacity = '0.5';
  noneOpt.textContent = '(No folder)';
  noneOpt.addEventListener('click', async (e) => {
    e.stopPropagation();
    await moveToFolder(sessionId, '');
    dropdown.style.display = 'none';
    sub.style.display = 'none';
  });
  sub.appendChild(noneOpt);

  folders.filter(f => f !== AUTOMATIONS_FOLDER).forEach(f => {
    const opt = document.createElement('div');
    opt.className = 'dropdown-item-compact';
    if (f === currentFolder) opt.style.opacity = '0.5';
    opt.textContent = f;
    opt.addEventListener('click', async (e) => {
      e.stopPropagation();
      await moveToFolder(sessionId, f);
      setSortMode('group');
      dropdown.style.display = 'none';
      sub.style.display = 'none';
    });
    sub.appendChild(opt);
  });

  const newOpt = document.createElement('div');
  newOpt.className = 'dropdown-item-compact';
  newOpt.style.color = 'var(--accent-primary)';
  newOpt.textContent = '+ New Folder';
  newOpt.addEventListener('click', async (e) => {
    e.stopPropagation();
    const name = await styledPrompt('Name this folder:', {
      title: 'New folder',
      placeholder: 'e.g. Work, Research, Drafts',
      confirmText: 'Create',
    });
    if (!name || !name.trim()) return;
    await moveToFolder(sessionId, name.trim());
    setSortMode('group');
    dropdown.style.display = 'none';
    sub.style.display = 'none';
  });
  sub.appendChild(newOpt);

  _wireSubmenu(moveItem, sub, dropdown);
  moveItem._submenu = sub;

  return moveItem;
}

let _subDismissWired = false;
function _wireSubDismiss() {
  if (_subDismissWired) return;
  _subDismissWired = true;
  document.addEventListener('click', () => {
    document.querySelectorAll('body > .session-folder-submenu').forEach((el) => { el.style.display = 'none'; el.remove(); });
  });
}

function _wireSubmenu(moveItem, sub, dropdown) {
  _wireSubDismiss();
  moveItem.addEventListener('click', (e) => {
    e.stopPropagation();
    if (sub.style.display === 'block') {
      sub.style.display = 'none';
    } else {
      if (!sub.isConnected) document.body.appendChild(sub);
      sub._escapeUnregister?.();
      sub._escapeUnregister = registerEscapeLayer(
        () => { sub.style.display = 'none'; },
        () => sub.isConnected && sub.style.display === 'block',
      );
      sub.style.top = '-9999px';
      sub.style.display = 'block';
      if (window.innerWidth <= 768) {
        const ddRect = dropdown.getBoundingClientRect();
        sub.style.width = Math.min(ddRect.width, window.innerWidth - 2 * PLACE_MARGIN) + 'px';
        placeNear(ddRect, sub);
      } else {
        sub.style.width = '';
        placeNear(moveItem, sub, { side: 'right', gap: 2 });
      }
    }
  });

  sub.addEventListener('click', (e) => e.stopPropagation());
  moveItem._submenu = sub;
}

/** "Move to project" / "Leave project" for chat row. */
function buildProjectSubmenu(sessionId, dropdown) {
  const choices = projectChoices(sessionId);
  const current = choices.find(c => c.current);
  const moveItem = document.createElement('div');
  moveItem.className = 'dropdown-item-compact';
  moveItem.style.position = 'relative';
  moveItem.innerHTML = '<span class="dropdown-icon">' + projectIcon('project', 14) + '</span><span>Move to project</span>';
  const sub = document.createElement('div');
  sub.className = 'dropdown session-folder-submenu';
  const close = () => { dropdown.style.display = 'none'; sub.style.display = 'none'; };
  const opt = (label, onClick, { dim = false, accent = false } = {}) => {
    const o = document.createElement('div');
    o.className = 'dropdown-item-compact';
    if (dim) o.style.opacity = '0.5';
    if (accent) o.style.color = 'var(--accent-primary)';
    o.textContent = label;
    o.addEventListener('click', async (e) => { e.stopPropagation(); close(); await onClick(); });
    sub.appendChild(o);
  };
  if (current) opt('(Leave project)', () => leaveProject(sessionId));
  choices.forEach(c => opt(c.name, () => (c.current ? null : moveChatToProject(sessionId, c.id)), { dim: c.current }));
  opt('+ New project', () => newProjectWithChat(sessionId), { accent: true });
  _wireSubmenu(moveItem, sub, dropdown);
  return moveItem;
}

const _CM_SVG = (name) => svgIcon(name, { size: 14 });
const _SEL_ON = svgIcon('circle-dot', { size: 12 });
const _SEL_OFF = svgIcon('circle', { size: 12 });
const _CM_ICON_EXPAND = _CM_SVG('chevron-down');
const _CM_ICON_COLLAPSE = _CM_SVG('chevron-up');
const _CM_ICON_RENAME = _CM_SVG('square-pen');
const _CM_ICON_UNFOLDER = _CM_SVG('folder-minus');
const _CM_ICON_DELETE = _CM_SVG('trash-2');
registerContextMenu('#session-list .session-item', (row) => itemsFromDropdown(row._sessionDropdown), {
  skip: (row) => !row._sessionDropdown || !!row.querySelector('.session-rename-input'),
});
registerContextMenu('#session-list .session-folder-header', (header) => header._folderMenuItems?.() || [], {
  skip: (header) => typeof header._folderMenuItems !== 'function',
});

export function chatMenuItems(sid) {
  const s = sessions.find(x => String(x.id) === String(sid));
  if (!s) return [];
  const row = createSessionItem(s);
  return itemsFromDropdown(row._sessionDropdown).filter(it => it.label !== 'Select')
    .map(it => (it.label === 'Rename' ? { ...it, action: () => _renamePrompt(s) } : it));
}

/** Rename a chat; true when done. The toast carries the server's note on a private chat. */
export async function renameChat(id, name) {
  const form = new FormData();
  form.append('name', name);
  try {
    const data = await apiJson(`${API_BASE}/api/session/${encodeURIComponent(id)}`, { method: 'PATCH', form });
    const row = sessions.find(x => x.id === id);
    if (row) row.name = name;
    else loadSessions().catch(() => {});
    if (data?.note) uiModule.showToast(data.note, 6000); else uiModule.showToast('Renamed');
    return true;
  } catch (e) { uiModule.showError(`Not renamed: ${e?.message || e}`); return false; }
}

async function _renamePrompt(s) {
  const name = ((await styledPrompt('Rename the chat:', { title: 'Rename chat', defaultValue: s.name || '', confirmText: 'Rename' })) || '').trim();
  if (!name || name === s.name) return;
  if (await renameChat(s.id, name)) { s.name = name; renderSessionList(); }
}

/** Create one session list item. */
async function _saveSessionTags(s, tags) {
  const fd = new FormData();
  fd.append('tags', JSON.stringify(tags));
  const data = await apiJson(`${API_BASE}/api/session/${s.id}`, { method: 'PATCH', form: fd });
  s.tags = Array.isArray(data.tags) ? data.tags : tags;
  return s.tags;
}

export function editSessionTags(s) {
  return editTags(s.tags, { title: 'Chat tags', save: (tags) => _saveSessionTags(s, tags), after: () => renderSessionList() });
}

function _sessionTagChips(tags) {
  const box = document.createElement('span');
  box.className = 'session-tag-chips';
  for (const t of tags.slice(0, SESSION_ROW_TAG_CHIPS)) {
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.tabIndex = -1;
    chip.className = 'vault-tag-chip item-tag-chip session-tag-chip' + (t === _tagFilter ? ' active' : '');
    chip.textContent = '#' + t;
    chip.title = t === _tagFilter ? `Showing chats tagged #${t}` : `Show only chats tagged #${t}`;
    chip.addEventListener('click', (e) => { e.stopPropagation(); setSessionTagFilter(t === _tagFilter ? '' : t); });
    box.appendChild(chip);
  }
  if (tags.length > SESSION_ROW_TAG_CHIPS) {
    const more = document.createElement('span');
    more.className = 'session-tag-more';
    more.textContent = '+' + (tags.length - SESSION_ROW_TAG_CHIPS);
    more.title = tags.slice(SESSION_ROW_TAG_CHIPS).map(t => '#' + t).join(' ');
    box.appendChild(more);
  }
  return box;
}

export function getSessionTagFilter() { return _tagFilter; }

/** Show only chats tagged `tag` ('' = all). */
export function setSessionTagFilter(tag) {
  _tagFilter = String(tag || '');
  if (_tagFilter) Storage.set(SESSION_TAG_FILTER_KEY, _tagFilter);
  else Storage.remove(SESSION_TAG_FILTER_KEY);
  _showAllSessions = false;
  renderSessionList();
}

function _listTagCounts() {
  return tagCounts(_listedChats(sessions.filter(s => !s.archived)));
}

function _syncTagFilterChrome(shown) {
  const btn = document.getElementById('session-tag-filter-btn');
  if (btn) {
    btn.classList.toggle('active', !!_tagFilter);
    btn.setAttribute('aria-pressed', _tagFilter ? 'true' : 'false');
    btn.title = _tagFilter ? `Filter by tag (#${_tagFilter})` : 'Filter by tag';
    btn.hidden = !_tagFilter && !_listTagCounts().length;
  }
  const list = document.getElementById('session-list');
  let bar = document.getElementById('session-tag-filter-bar');
  if (!_tagFilter) { bar?.remove(); return; }
  if (!bar && list) {
    bar = document.createElement('div');
    bar.id = 'session-tag-filter-bar';
    bar.className = 'session-tag-filter-bar';
    list.parentNode.insertBefore(bar, list);
  }
  if (!bar) return;
  bar.replaceChildren();
  const chip = document.createElement('button');
  chip.type = 'button';
  chip.className = 'vault-tag-chip item-tag-chip session-tag-filter-chip';
  chip.setAttribute('aria-label', `Clear the tag filter #${_tagFilter}`);
  chip.title = 'Show all chats';
  chip.innerHTML = `<span>#${uiModule.esc(_tagFilter)}</span>${svgIcon('x', { size: 10 })}`;
  chip.addEventListener('click', (e) => { e.stopPropagation(); setSessionTagFilter(''); });
  const count = document.createElement('span');
  count.className = 'session-tag-filter-count';
  count.textContent = `${shown} chat${shown === 1 ? '' : 's'}`;
  bar.append(chip, count);
}

function _initTagFilterButton() {
  const btn = document.getElementById('session-tag-filter-btn');
  if (!btn || btn._tagInit) return;
  btn._tagInit = true;
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    openTagPicker(btn, { counts: _listTagCounts(), current: _tagFilter, allLabel: 'All chats', onPick: setSessionTagFilter });
  });
}

function createSessionItem(s) {
  const div = document.createElement('div');
  div.className = 'list-item session-item';
  div.draggable = true;
  div.setAttribute('role', 'option');
  div.setAttribute('tabindex', '-1');
  div.setAttribute('data-session-id', s.id);
  const isOpenClaw = s.is_openclaw || s.id === 'openclaw';

  const handle = document.createElement('span');
  handle.className = 'item-drag-handle';
  handle.textContent = '\u22EE\u22EE';
  handle.title = 'Drag to reorder';
  div.appendChild(handle);

  if (!isOpenClaw) {
    const star = document.createElement('span');
    const _logo = providerLogo(s.model);
    if (_logo) {
      star.className = 'session-star provider-logo';
      star.innerHTML = _logo;
      star.style.opacity = '0.4';
    } else {
      star.className = 'session-star';
    }
    div.appendChild(star);
  }

  const icon = document.createElement('span');
  const _isFork = s.name && (s.name.startsWith('Fork:') || s.name.startsWith('\u2ADD'));
  const _isGroup = s.name && s.name.startsWith('[GRP]');
  icon.className = 'session-icon' + (s.has_documents ? ' has-docs' : '');
  if (_isGroup) {
    icon.innerHTML = svgIcon('users', { size: 12 });
  } else if (_isFork) {
    icon.textContent = '\u2ADD';
    icon.style.fontSize = 'var(--text-base)';
  } else if (s.has_documents) {
    icon.innerHTML = svgIcon('file-text', { size: 12 });
  } else if (s.has_images) {
    icon.innerHTML = svgIcon('images', { size: 12 });
  } else if (s.mode === 'agent') {
    icon.innerHTML = svgIcon('bot', { size: 12 });
  } else if (s.mode === 'research') {
    icon.innerHTML = svgIcon('microscope', { size: 12 });
  } else {
    icon.innerHTML = svgIcon('message-square', { size: 12 });
  }
  if (s.is_important && !isOpenClaw) {
    icon.className = 'session-icon session-fav';
    icon.title = 'Remove from favourites';
    icon.innerHTML = svgIcon('star', { size: 12, fill: true });
    icon.addEventListener('click', async (e) => {
      e.stopPropagation();
      const fd = new FormData();
      fd.append('important', false);
      await fetch(`${API_BASE}/api/session/${s.id}/important`, { method: 'POST', body: fd });
      s.is_important = false;
      uiModule.showToast('Removed from favourites');
      renderSessionList();
    });
  }
  div.appendChild(icon);

  div.addEventListener('dragstart', (e) => {
    if (document.body.classList.contains('rearrange-mode')) {
      e.preventDefault();
      return;
    }
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('application/x-outis-session', s.id);
    _draggedSessionId = String(s.id);
    div.classList.add('dragging-to-folder');
  });
  div.addEventListener('dragend', () => {
    _draggedSessionId = '';
    div.classList.remove('dragging-to-folder');
    document.querySelectorAll('.session-folder-header.drag-over').forEach(h => h.classList.remove('drag-over'));
  });

  const span = document.createElement('span');
  span.className = 'grow';
  let chatTitle = s.name || '';
  if (_isFork) chatTitle = chatTitle.replace(/^Fork:\s*/, '').replace(/^\u2ADD\s*/, '');
  if (_isGroup) chatTitle = chatTitle.replace(/^\[GRP\]\s*/, '');
  let label = chatTitle;
  if (s.model) label += ' · ' + s.model.split('/').pop();
  if (s.archived) label += ' · archived';
  span.textContent = label;
  span.title = (s.model ? s.model.split('/').pop() + ' · ' : '') + chatTitle
    + (Array.isArray(s.tags) && s.tags.length ? ' · ' + s.tags.map(t => '#' + t).join(' ') : '');
  span.classList.add('text-ellipsis');

  if (!isOpenClaw) {
    span.addEventListener('dblclick', (e) => {
      if (currentSessionId !== s.id) return;  // must be selected first
      e.stopPropagation();
      const input = document.createElement('input');
      input.type = 'text';
      input.value = s.name || '';
      input.className = 'session-rename-input';
      span.replaceWith(input);
      input.focus();
      input.select();
      const commit = async () => {
        const newName = input.value.trim();
        if (newName && newName !== s.name) {
          if (await renameChat(s.id, newName)) s.name = newName;
        }
        if (input.isConnected) input.replaceWith(span);
        renderSessionList();
      };
      input.addEventListener('blur', commit);
      input.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter') { ev.preventDefault(); input.blur(); }
        if (ev.key === 'Escape') { input.removeEventListener('blur', commit); input.replaceWith(span); renderSessionList(); }
      });
    });
  }

  let _touchMoved = false;
  let _touchStartX = 0;
  let _touchStartY = 0;
  let _longPressTimer = null;
  let _longPressed = false;
  let _folderDragPointer = null;
  let _folderDragMoved = false;
  let _folderDragTarget = null;

  const _clearFolderDragTarget = () => {
    if (_folderDragTarget) _folderDragTarget.classList.remove('drag-over');
    _folderDragTarget = null;
  };
  const _finishFolderPointerDrag = async (e) => {
    if (!_folderDragPointer || e.pointerId !== _folderDragPointer) return;
    const target = _folderDragTarget;
    const moved = _folderDragMoved;
    _folderDragPointer = null;
    _folderDragMoved = false;
    _clearFolderDragTarget();
    document.removeEventListener('pointermove', _moveFolderPointer);
    document.removeEventListener('pointerup', _finishFolderPointerDrag);
    document.removeEventListener('pointercancel', _finishFolderPointerDrag);
    if (!moved || !target) return;
    const folderName = target.dataset.folderName || '';
    if ((s.folder || '') === folderName) return;
    if (!(await moveToFolder(s.id, folderName))) return;
    uiModule.showToast(folderName ? `Moved to ${folderName}` : 'Removed from folder');
  };
  const _moveFolderPointer = (e) => {
    if (!_folderDragPointer || e.pointerId !== _folderDragPointer) return;
    const dx = e.clientX - _folderDragStartX;
    const dy = e.clientY - _folderDragStartY;
    if (!_folderDragMoved && Math.hypot(dx, dy) < 10) return;
    _folderDragMoved = true;
    e.preventDefault();
    const under = document.elementFromPoint(e.clientX, e.clientY);
    const target = under?.closest('.session-folder-header');
    if (target && document.getElementById('session-list')?.contains(target)
        && !_folderMoveRefusal(s.id, target.dataset.folderName || '')) {
      if (_folderDragTarget !== target) {
        _clearFolderDragTarget();
        _folderDragTarget = target;
      }
      target.classList.add('drag-over');
    } else {
      _clearFolderDragTarget();
    }
  };
  let _folderDragStartX = 0;
  let _folderDragStartY = 0;
  div.addEventListener('pointerdown', (e) => {
    if (e.pointerType === 'touch' || e.target.closest('button, input, select, a, .item-drag-handle')) return;
    if (document.body.classList.contains('rearrange-mode')) return;
    _folderDragPointer = e.pointerId;
    _folderDragMoved = false;
    _folderDragStartX = e.clientX;
    _folderDragStartY = e.clientY;
    document.addEventListener('pointermove', _moveFolderPointer, { passive: false });
    document.addEventListener('pointerup', _finishFolderPointerDrag);
    document.addEventListener('pointercancel', _finishFolderPointerDrag);
  });
  div.addEventListener('touchstart', (e) => {
    _touchMoved = false;
    _longPressed = false;
    const touch = e.touches && e.touches[0];
    if (touch) {
      _touchStartX = touch.clientX;
      _touchStartY = touch.clientY;
    }
  }, { passive: true });
  div.addEventListener('touchmove', (e) => {
    const touch = e.touches && e.touches[0];
    if (touch && (Math.abs(touch.clientX - _touchStartX) > 8 || Math.abs(touch.clientY - _touchStartY) > 8)) {
      _touchMoved = true;
    }
    if (_longPressTimer) { clearTimeout(_longPressTimer); _longPressTimer = null; }
  }, { passive: true });
  div.addEventListener('touchend', () => {
    if (_longPressTimer) { clearTimeout(_longPressTimer); _longPressTimer = null; }
  }, { passive: true });
  div.addEventListener('click', (e) => {
    if (e.target.closest('.item-drag-handle') || e.target.closest('.session-fav') || e.target.closest('.hamburger') || e.target.closest('.session-dropdown') || e.target.closest('.session-rename-input') || e.target.closest('.session-select-cb')) return;
    if (_touchMoved || _longPressed) { _touchMoved = false; _longPressed = false; return; }
    if (sessionSelect.isActive()) {
      const dot = div.querySelector('.session-select-cb');
      if (dot) dot.click();
      return;
    }
    selectSession(s.id);
  });

  const menuBtn = document.createElement('button');
  menuBtn.innerHTML = svgIcon('chevron-down', { size: 18 });
  menuBtn.title = 'Chat actions';
  menuBtn.className = 'hamburger session-menu-btn';

  const dropdown = document.createElement('div');
  dropdown.className = 'dropdown session-dropdown session-dropdown-menu';

  const _icon = (svg) => `<span class="dropdown-icon">${svg}</span>`;
  const _renameIcon = svgIcon('square-pen', { size: 14 });
  const _archiveIcon = svgIcon('archive', { size: 14 });
  const _deleteIcon = svgIcon('trash-2', { size: 14 });
  const _copyIcon = svgIcon('copy', { size: 14 });

  const renameItem = document.createElement('div');
  renameItem.className = 'dropdown-item-compact';
  renameItem.innerHTML = _icon(_renameIcon) + '<span>Rename</span>';

  const archiveItem = document.createElement('div');
  archiveItem.className = 'dropdown-item-compact';
  archiveItem.innerHTML = _icon(_archiveIcon) + '<span>Archive</span>';

  const deleteItem = document.createElement('div');
  deleteItem.className = 'dropdown-item-compact dropdown-item-danger';
  deleteItem.innerHTML = _icon(_deleteIcon) + '<span>Move to Trash</span><span class="dropdown-shortcut">' + _mod + '+Alt+D</span>';



  dropdown.appendChild(renameItem);

  if (!isOpenClaw) {
    const tagsItem = document.createElement('div');
    tagsItem.className = 'dropdown-item-compact session-tags-item';
    tagsItem.innerHTML = _icon(TAG_ICON) + '<span>Tags</span>';
    tagsItem.addEventListener('click', async (e) => {
      e.stopPropagation();
      dropdown.style.display = 'none';
      await editSessionTags(s);
    });
    dropdown.appendChild(tagsItem);
  }

  if (!isOpenClaw) {
    const _favIcon = s.is_important
      ? svgIcon('star', { size: 14, fill: true })
      : svgIcon('star', { size: 14 });
    const starItem = document.createElement('div');
    starItem.className = 'dropdown-item-compact';
    starItem.innerHTML = _icon(_favIcon) + '<span>' + (s.is_important ? 'Remove from favourites' : 'Favourite') + '</span><span class="dropdown-shortcut">' + _mod + '+Alt+F</span>';
    starItem.addEventListener('click', async (e) => {
      e.stopPropagation();
      const newVal = !s.is_important;
      const fd = new FormData();
      fd.append('important', newVal);
      await fetch(`${API_BASE}/api/session/${s.id}/important`, { method: 'POST', body: fd });
      s.is_important = newVal;
      dropdown.style.display = 'none';
      renderSessionList();
    });
    dropdown.appendChild(starItem);
  }

  const copyItem = document.createElement('div');
  copyItem.className = 'dropdown-item-compact';
  copyItem.innerHTML = _icon(_copyIcon) + '<span>Copy chat</span>';
  copyItem.addEventListener('click', async (e) => {
    e.stopPropagation();
    dropdown.style.display = 'none';
    try {
      const res = await fetch(`${API_BASE}/api/history/${s.id}?text_only=true`);
      const data = await res.json();
      const msgs = data.history || [];
      if (!msgs.length) { uiModule.showToast('No messages to copy'); return; }
      const lines = msgs
        .filter(m => m.role === 'user' || m.role === 'assistant')
        .map(m => {
          const label = m.role === 'user' ? 'You' : 'AI';
          const text = typeof m.content === 'string' ? m.content.trim() : JSON.stringify(m.content);
          return `${label}: ${text}`;
        });
      const text = lines.join('\n\n');
      await copyText(text);
      uiModule.showToast('Chat copied to clipboard');
    } catch (e) {
      console.error('Copy chat failed:', e);
      uiModule.showError('Failed to copy chat');
    }
  });


  if (!isOpenClaw) {
    const selectMoreItem = document.createElement('div');
    selectMoreItem.className = 'dropdown-item-compact';
    selectMoreItem.innerHTML = _icon(SELECT_MENU_ICON) + '<span>Select</span>';
    selectMoreItem.addEventListener('click', (e) => {
      e.stopPropagation();
      dropdown.style.display = 'none';
      sessionSelect.enterWith(String(s.id));
    });
    if (window.innerWidth <= 768) {
      dropdown.insertBefore(selectMoreItem, dropdown.firstChild);
    } else {
      dropdown.appendChild(selectMoreItem);
    }
  }

  dropdown.appendChild(copyItem);
  if (!_heldInAutomations(s)) dropdown.appendChild(buildFolderSubmenu(s.id, s.folder, dropdown));
  if (!isOpenClaw && !isPrivateSession(s.id)) {
    dropdown.appendChild(buildProjectSubmenu(s.id, dropdown));
  }

  const _sep = document.createElement('div');
  _sep.style.cssText = 'height:1px;margin:3px 0;background:color-mix(in srgb,var(--border) 40%,transparent)';
  dropdown.appendChild(_sep);

  dropdown.appendChild(archiveItem);
  dropdown.appendChild(deleteItem);

  const _cancelIcon = svgIcon('x', { size: 14 });
  const cancelItem = document.createElement('div');
  cancelItem.className = 'dropdown-item-compact dropdown-cancel-mobile';
  cancelItem.innerHTML = _icon(_cancelIcon) + '<span>Cancel</span>';
  cancelItem.addEventListener('click', (e) => {
    e.stopPropagation();
    dropdown.style.display = 'none';
  });
  dropdown.appendChild(cancelItem);

  _sep.remove();
  const orderedSessionItems = orderActionMenuItems(
    Array.from(dropdown.children).map(node => ({
      node,
      label: node.querySelector(':scope > span:not(.dropdown-icon):not(.dropdown-shortcut)')?.textContent || node.textContent,
    })),
  );
  orderedSessionItems.forEach(item => dropdown.appendChild(item.node));
  const archiveBoundary = orderedSessionItems.find(item => actionMenuRank(item) >= 700);
  if (archiveBoundary) dropdown.insertBefore(_sep, archiveBoundary.node);

  menuBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    document.querySelectorAll('.dropdown').forEach(d => {
      if (d !== dropdown) d.style.display = 'none';
    });
    if (dropdown.style.display === 'block') {
      dropdown.style.display = 'none';
    } else {
      registerDropdownEscape();
      dropdown.style.top = '-9999px';
      dropdown.style.display = 'block';
      placeNear(menuBtn, dropdown, { align: 'end' });
    }
  });

  renameItem.addEventListener('click', () => {
    dropdown.style.display = 'none';
    const sessionEl = document.querySelector(`.list-item[data-session-id="${s.id}"]`);
    if (!sessionEl) { _renamePrompt(s); return; }
    const span = sessionEl.querySelector('.grow');
    if (!span || sessionEl.querySelector('.session-rename-input')) return;
    const input = document.createElement('input');
    input.type = 'text';
    input.value = s.name || '';
    input.className = 'session-rename-input';
    span.replaceWith(input);
    input.focus();
    input.select();
    const commit = async () => {
      const newName = input.value.trim();
      if (newName && newName !== s.name) {
        if (await renameChat(s.id, newName)) s.name = newName;
      }
      renderSessionList();
    };
    input.addEventListener('blur', commit);
    input.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') { ev.preventDefault(); input.blur(); }
      if (ev.key === 'Escape') { input.removeEventListener('blur', commit); renderSessionList(); }
    });
  });

  deleteItem.addEventListener('click', async () => {
    if (s.is_important) {
      uiModule.showToast('Remove it from favourites first');
      dropdown.style.display = 'none';
      return;
    }
    dropdown.style.display = 'none';
    const how = await _askDeleteOne(s.id);
    if (!how) return;
    const wasCurrentSession = currentSessionId === s.id;
    if (wasCurrentSession && window.chatModule && window.chatModule.abortCurrentRequest) {
      window.chatModule.abortCurrentRequest();
    }
    _deselectCurrentSession(s.id);
    _removeSessionFromLocalState(s.id);
    _skipAutoSelect = true;
    await _deleteOne(s.id, how, { open: wasCurrentSession });
    await loadSessions();
  });

  archiveItem.addEventListener('click', async () => {
    dropdown.style.display = 'none';
    try {
      const response = await fetch(`${API_BASE}/api/session/${s.id}/archive`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
      });
      if (response.ok) {
        await loadSessions();
        dropdown.style.display = 'none';
        uiModule.showToast('Session archived');
      } else {
        throw new Error('Failed to archive session');
      }
    } catch (error) {
      console.error('Error archiving session:', error);
      uiModule.showError('Failed to archive session');
    }
  });


  dropdown.addEventListener('click', (e) => {
    e.stopPropagation();
  });

  const registerDropdownEscape = () => {
    dropdown._escapeUnregister?.();
    dropdown._escapeUnregister = registerEscapeLayer(
      () => { dropdown.style.display = 'none'; },
      () => dropdown.isConnected && dropdown.style.display === 'block',
    );
  };

  div.appendChild(span);
  if (!isOpenClaw && Array.isArray(s.tags) && s.tags.length) div.appendChild(_sessionTagChips(s.tags));

  if (!isOpenClaw) {
    const _starEl = div.querySelector('.session-star');
    if (_starEl) _starEl.dataset.sessionId = s.id;
  }

  div.appendChild(menuBtn);
  dropdown.addEventListener('click', (e) => e.stopPropagation());
  document.body.appendChild(dropdown);
  div._sessionDropdown = dropdown;

  div._session = s;
  div._patchSig = _rowSig(s);
  return div;
}

let _rowCtx = null;
function _rowSig(s) {
  if (_rowCtx === null) _rowCtx = JSON.stringify([getFolderNames(), window.innerWidth <= 768]);
  let proj = '';
  try { proj = JSON.stringify(projectChoices(s.id)); } catch (_) { /* projects not loaded */ }
  return JSON.stringify(s) + _rowCtx + proj + (_isIncognitoSession(s.id) ? 'i' : '');
}

function _rowKey(el) {
  if (el.dataset?.sessionId && el.classList.contains('list-item')) return 'r:' + el.dataset.sessionId;
  if (el.classList.contains('date-section-header')) return `d:${el.dataset.dateSectionKind}:${el.dataset.dateSectionLabel}`;
  if (el.classList.contains('session-folder')) return 'f:' + (el.dataset.folderName ?? '__unsorted__');
  if (el.classList.contains('session-folder-header')) return 'fh';
  if (el.classList.contains('session-folder-content')) return 'fc';
  return null;
}
const _ROW_CONTAINERS = '.session-folder, .session-folder-content';

/** Patch `list` to the freshly built `nodes`: unchanged rows stay (focus, hover, open menu, scroll). */
export function patchSessionRows(list, nodes) {
  patchKeyed(list, nodes, {
    key: _rowKey,
    container: (el) => el.matches?.(_ROW_CONTAINERS),
    onKeep: (old, nu) => {
      if (!old._session || !nu._session || old._session === nu._session) return;
      const i = sessions.indexOf(nu._session);
      if (i >= 0) sessions[i] = old._session;
    },
  });
}

function _sweepDropdowns() {
  const owned = new Set();
  document.querySelectorAll('.list-item[data-session-id]').forEach(r => { if (r._sessionDropdown) owned.add(r._sessionDropdown); });
  document.querySelectorAll('body > .session-dropdown').forEach(d => { if (!owned.has(d)) d.remove(); });
}

function _sessionBucketDate(s) {
  return s.last_message_at || s.updated_at || s.created_at || '';
}

function _loadDateSectionCollapseState() {
  const raw = Storage.getJSON(DATE_SECTION_COLLAPSE_KEY, {});
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return {};
  return raw;
}

function _saveDateSectionCollapseState(state) {
  Storage.setJSON(DATE_SECTION_COLLAPSE_KEY, state && typeof state === 'object' ? state : {});
}

function _dateSectionKey(kind, label) {
  return `${kind || 'session'}:${label || 'Older'}`;
}

function _isDateSectionCollapsed(kind, label) {
  return _loadDateSectionCollapseState()[_dateSectionKey(kind, label)] === true;
}

function _toggleDateSection(kind, label) {
  const state = _loadDateSectionCollapseState();
  const key = _dateSectionKey(kind, label);
  state[key] = state[key] !== true;
  _saveDateSectionCollapseState(state);
  renderSessionList();
}

function _createDateSectionHeader(label, kind = 'session') {
  const el = document.createElement('div');
  el.className = `date-section-header ${kind}-date-section-header`;
  el.textContent = label;
  const collapsed = _isDateSectionCollapsed(kind, label);
  if (collapsed) el.classList.add('collapsed');
  el.dataset.dateSectionKind = kind;
  el.dataset.dateSectionLabel = label;
  el.tabIndex = 0;
  el.setAttribute('role', 'button');
  el.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
  el.title = collapsed ? `Show ${label}` : `Hide ${label}`;
  el.addEventListener('click', (e) => {
    e.stopPropagation();
    _toggleDateSection(kind, label);
  });
  el.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    e.preventDefault();
    e.stopPropagation();
    _toggleDateSection(kind, label);
  });
  return el;
}

function _appendSessionItemsWithDateHeaders(frag, items) {
  let lastLabel = null;
  let collapsed = false;
  for (const s of items) {
    const label = dayBucket(_sessionBucketDate(s));
    if (label !== lastLabel) {
      frag.appendChild(_createDateSectionHeader(label, 'session'));
      collapsed = _isDateSectionCollapsed('session', label);
      lastLabel = label;
    }
    if (collapsed) continue;
    frag.appendChild(createSessionItem(s));
  }
}

function _appendFavoriteSessionItems(frag, items) {
  if (!items.length) return;
  frag.appendChild(_createDateSectionHeader('Favourites', 'session'));
  if (_isDateSectionCollapsed('session', 'Favourites')) return;
  for (const s of items) {
    frag.appendChild(createSessionItem(s));
  }
}

let _renderRAF = null;
export function renderSessionList() {
  if (_renderRAF) cancelAnimationFrame(_renderRAF);
  _renderRAF = requestAnimationFrame(_renderSessionListImpl);
}

function _renderSessionListImpl() {
  _renderRAF = null;
  const list = uiModule.el('session-list');
  if (!list) return;
  noticeNewChats(sessions);
  _drawSessionList(list);
  window.dispatchEvent(new CustomEvent('outis:chats-drawn'));
}

function _drawSessionList(list) {

  const savedOrder = Storage.get('session-order');
  let orderedSessions = sessions.filter(s => !s.archived);

  if (savedOrder) {
    try {
      const orderIds = JSON.parse(savedOrder);
      const sessionMap = new Map(orderedSessions.map(s => [s.id, s]));
      const ordered = [];
      orderIds.forEach(id => {
        if (sessionMap.has(id)) {
          ordered.push(sessionMap.get(id));
          sessionMap.delete(id);
        }
      });
      sessionMap.forEach(s => ordered.push(s));
      orderedSessions = ordered;
    } catch (e) {
      console.warn('Failed to restore session order:', e);
    }
  }

  _rowCtx = null;
  const _all = orderedSessions.length;
  orderedSessions = _listedChats(orderedSessions);
  const _elsewhere = _all > orderedSessions.length;

  const _frag = document.createDocumentFragment();

  const _folderMembersAll = {};
  for (const s of orderedSessions) (_folderMembersAll[s.folder || ''] ||= []).push(s);
  if (_tagFilter) {
    orderedSessions = orderedSessions.filter(s => Array.isArray(s.tags) && s.tags.includes(_tagFilter));
    _syncTagFilterChrome(orderedSessions.length);
    if (!orderedSessions.length) {
      patchSessionRows(list, [emptyState({ icon: 'search', compact: true, text: `No chats tagged #${_tagFilter}.`,
        action: { label: 'Show all', onClick: () => setSessionTagFilter('') } })]);
      _sweepDropdowns();
      _updateResearchDots();
      _paintSessionDots();
      return;
    }
  } else {
    _syncTagFilterChrome(0);
  }

  if (_sortMode && _sortMode !== 'group') {
    orderedSessions.sort((a, b) => {
      if (_sortMode === 'newest') return (b.created_at || '').localeCompare(a.created_at || '');
      if (_sortMode === 'active') {
        const av = a.last_message_at || a.updated_at || a.created_at || '';
        const bv = b.last_message_at || b.updated_at || b.created_at || '';
        return bv.localeCompare(av);
      }
      return 0;
    });
    const allFlat = [
      ...orderedSessions.filter(s => s.is_important),
      ...orderedSessions.filter(s => !s.is_important),
    ];

    const limit = _showAllSessions ? allFlat.length : SIDEBAR_MAX_VISIBLE;
    const visible = allFlat.slice(0, limit);

    const visibleFavorites = visible.filter(s => s.is_important);
    const visibleRegular = visible.filter(s => !s.is_important);
    _appendFavoriteSessionItems(_frag, visibleFavorites);
    _appendSessionItemsWithDateHeaders(_frag, visibleRegular);

    if (allFlat.length > SIDEBAR_MAX_VISIBLE) {
      const remaining = allFlat.length - SIDEBAR_MAX_VISIBLE;
      const toggleBtn = document.createElement('button');
      toggleBtn.className = 'session-show-more-btn';
      toggleBtn.textContent = _showAllSessions ? 'Show less' : 'Show all';
      toggleBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        _showAllSessions = !_showAllSessions;
        renderSessionList();
      });
      _frag.appendChild(toggleBtn);
    }
    _fillEmpty(_frag, _elsewhere);
    patchSessionRows(list, [..._frag.childNodes]);
    _postRenderSessionList(list);
    return;
  }

  const folderState = loadFolderState();
  const folders = {};
  const unfiled = [];

  orderedSessions.forEach(s => {
    if (s.folder) {
      if (!folders[s.folder]) folders[s.folder] = [];
      folders[s.folder].push(s);
    } else {
      unfiled.push(s);
    }
  });

  const starPartition = (arr) => {
    const starred = arr.filter(s => s.is_important);
    const rest = arr.filter(s => !s.is_important);
    arr.length = 0;
    arr.push(...starred, ...rest);
  };
  starPartition(unfiled);
  Object.values(folders).forEach(arr => starPartition(arr));

  const savedFolderOrder = loadFolderOrder();
  const allFolderNames = Object.keys(folders);
  const orderedFolderNames = [];
  savedFolderOrder.forEach(name => {
    if (allFolderNames.includes(name)) orderedFolderNames.push(name);
  });
  allFolderNames.forEach(name => {
    if (!orderedFolderNames.includes(name)) orderedFolderNames.push(name);
  });

  function _renderSessionFolder(folderName, folderSessions, target) {
    const memberSessions = _folderMembersAll[folderName] || folderSessions;
    const folderDiv = document.createElement('div');
    folderDiv.className = 'session-folder';
    folderDiv.dataset.folderName = folderName;

    const header = document.createElement('div');
    header.className = 'session-folder-header';
    header.dataset.folderName = folderName;
    header._patchSig = JSON.stringify(memberSessions.map(m => m.id));
    const collapsed = _isFolderCollapsed(loadFolderState(), folderName);

    const dragHandle = document.createElement('span');
    dragHandle.className = 'folder-drag-handle';
    dragHandle.textContent = '\u2630';
    dragHandle.title = 'Drag to reorder folder';
    header.appendChild(dragHandle);

    const toggle = document.createElement('span');
    toggle.className = 'folder-toggle';
    toggle.textContent = collapsed ? '\u25B6' : '\u25BC';
    header.appendChild(toggle);

    const nameSpan = document.createElement('span');
    nameSpan.className = 'folder-name';
    nameSpan.textContent = folderName;
    header.appendChild(nameSpan);

    const countSpan = document.createElement('span');
    countSpan.className = 'folder-count';
    countSpan.textContent = `(${folderSessions.length})`;
    header.appendChild(countSpan);

    const deleteBtn = document.createElement('button');
    deleteBtn.className = 'folder-delete-btn';
    deleteBtn.innerHTML = CLOSE_ICON;
    deleteBtn.title = 'Move the chats in this folder to the Trash';
    deleteBtn.addEventListener('click', async (e) => {
      e.stopPropagation();
      await trashSessions(memberSessions.map(s => s.id));
    });
    header.appendChild(deleteBtn);
    wireFolderDropTarget(header, folderName);

    let _folderTouchMoved = false;
    header.addEventListener('touchstart', () => { _folderTouchMoved = false; }, { passive: true });
    header.addEventListener('touchmove', () => { _folderTouchMoved = true; }, { passive: true });
    header.addEventListener('click', (e) => {
      e.stopPropagation();
      if (e.target.closest('.folder-drag-handle') || e.target.closest('.folder-delete-btn')) return;
      if (_folderTouchMoved) { _folderTouchMoved = false; return; }
      const state = loadFolderState();
      const isCollapsed = _isFolderCollapsed(state, folderName);
      state[folderName] = isCollapsed ? true : false;
      saveFolderState(state);
      renderSessionList();
    });

    header.addEventListener('dblclick', async (e) => {
      e.stopPropagation();
      if (e.target.closest('.folder-delete-btn')) return;
      const newName = await styledPrompt('Rename folder:', {
        title: 'Rename folder',
        defaultValue: folderName,
        confirmText: 'Rename',
      });
      if (!newName || !newName.trim() || newName.trim() === folderName) return;
      const promises = memberSessions.map(s => moveToFolder(s.id, newName.trim()));
      Promise.all(promises).then(() => loadSessions());
    });

    header.tabIndex = 0;
    header.setAttribute('role', 'button');
    header.setAttribute('aria-expanded', String(!collapsed));
    header.title = `${collapsed ? 'Show' : 'Hide'} chats in ${folderName}`;
    header.addEventListener('keydown', (e) => {
      if (e.target !== header) return;
      const want = e.key === 'ArrowLeft' ? true : e.key === 'ArrowRight' ? false : (e.key === 'Enter' || e.key === ' ') ? !collapsed : null;
      if (want === null) return;
      e.preventDefault();
      if (want === collapsed) return;
      header.click();
      requestAnimationFrame(() => {
        document.querySelector(`#session-list .session-folder-header[data-folder-name="${CSS.escape(folderName)}"]`)?.focus({ preventScroll: true });
      });
    });
    header._folderMenuItems = () => [
      { label: collapsed ? 'Expand' : 'Collapse', icon: collapsed ? _CM_ICON_EXPAND : _CM_ICON_COLLAPSE, action: () => header.click() },
      { label: 'Rename folder', icon: _CM_ICON_RENAME, action: () => header.dispatchEvent(new MouseEvent('dblclick', { bubbles: true })) },
      { label: 'Remove folder (keep chats)', icon: _CM_ICON_UNFOLDER, action: async () => {
        await Promise.all(memberSessions.map(s => moveToFolder(s.id, '')));
        await loadSessions();
        uiModule.showToast(`Removed folder ${folderName}`);
      } },
      { separator: true },
      { label: 'Move folder and chats to Trash', icon: _CM_ICON_DELETE, danger: true, action: () => deleteBtn.click() },
    ];

    folderDiv.appendChild(header);

    if (!collapsed) {
      const content = document.createElement('div');
      content.className = 'session-folder-content';
      const folderExpanded = _expandedFolders[folderName];
      const folderLimit = folderExpanded ? folderSessions.length : FOLDER_MAX_VISIBLE;
      const visibleFolder = folderSessions.slice(0, folderLimit);

      _appendSessionItemsWithDateHeaders(content, visibleFolder);

      if (folderSessions.length > FOLDER_MAX_VISIBLE) {
        const rem = folderSessions.length - FOLDER_MAX_VISIBLE;
        const moreBtn = document.createElement('button');
        moreBtn.className = 'session-show-more-btn';
        moreBtn.textContent = folderExpanded ? 'Show less' : 'Show all';
        moreBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          _expandedFolders[folderName] = !folderExpanded;
          renderSessionList();
        });
        content.appendChild(moreBtn);
      }

      folderDiv.appendChild(content);
    }

    target.appendChild(folderDiv);
  }
  orderedFolderNames.forEach(name => _renderSessionFolder(name, folders[name], _frag));

  const hasFolders = orderedFolderNames.length > 0;
  const limit = _showAllSessions ? unfiled.length : SIDEBAR_MAX_VISIBLE;
  const visibleUnfiled = unfiled.slice(0, limit);

  let unfiledTarget = _frag;
  if (hasFolders && unfiled.length > 0) {
    const unsortedDiv = document.createElement('div');
    unsortedDiv.className = 'session-folder unsorted-folder';
    const unsortedHeader = document.createElement('div');
    unsortedHeader.className = 'session-folder-header';
    unsortedHeader._patchSig = JSON.stringify((_folderMembersAll[''] || unfiled).map(m => m.id));
    const unsortedCollapsed = loadFolderState()['__unsorted__'] === false;

    const dragHandle = document.createElement('span');
    dragHandle.className = 'folder-drag-handle';
    dragHandle.textContent = '\u2630';
    dragHandle.title = 'Drag to reorder folder';
    unsortedHeader.appendChild(dragHandle);

    const toggle = document.createElement('span');
    toggle.className = 'folder-toggle';
    toggle.textContent = unsortedCollapsed ? '\u25B6' : '\u25BC';
    unsortedHeader.appendChild(toggle);
    const nameSpan = document.createElement('span');
    nameSpan.className = 'folder-name';
    nameSpan.textContent = 'Unsorted';
    unsortedHeader.appendChild(nameSpan);
    const countSpan = document.createElement('span');
    countSpan.className = 'folder-count';
    countSpan.textContent = `(${unfiled.length})`;
    unsortedHeader.appendChild(countSpan);

    const deleteBtn = document.createElement('button');
    deleteBtn.className = 'folder-delete-btn';
    deleteBtn.innerHTML = CLOSE_ICON;
    deleteBtn.title = 'Move all unsorted chats to the Trash';
    deleteBtn.addEventListener('click', async (e) => {
      e.stopPropagation();
      await trashSessions((_folderMembersAll[''] || unfiled).map(s => s.id));
    });
    unsortedHeader.appendChild(deleteBtn);
    wireFolderDropTarget(unsortedHeader, '');

    unsortedHeader.addEventListener('click', (e) => {
      e.stopPropagation();
      const state = loadFolderState();
      state['__unsorted__'] = state['__unsorted__'] === false ? true : false;
      saveFolderState(state);
      renderSessionList();
    });
    unsortedDiv.appendChild(unsortedHeader);
    if (!unsortedCollapsed) {
      const content = document.createElement('div');
      content.className = 'session-folder-content';
      unfiledTarget = content;
      unsortedDiv.appendChild(content);
    }
    _frag.appendChild(unsortedDiv);
    if (unsortedCollapsed) {
      unfiledTarget = null;
    }
  }

  if (unfiledTarget) {
    _appendSessionItemsWithDateHeaders(unfiledTarget, visibleUnfiled);
  }

  if (unfiledTarget && unfiled.length > SIDEBAR_MAX_VISIBLE) {
    const remaining = unfiled.length - SIDEBAR_MAX_VISIBLE;
    const toggleBtn = document.createElement('button');
    toggleBtn.className = 'session-show-more-btn';
    toggleBtn.textContent = _showAllSessions ? 'Show less' : 'Show all';
    toggleBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      _showAllSessions = !_showAllSessions;
      renderSessionList();
    });
    unfiledTarget.appendChild(toggleBtn);
  }

  _fillEmpty(_frag, _elsewhere);
  patchSessionRows(list, [..._frag.childNodes]);

  _postRenderSessionList(list);
}

function _fillEmpty(frag, elsewhere) {
  if (frag.children.length) return;
  frag.appendChild(emptyState({ icon: 'chats', compact: true,
    text: elsewhere ? 'No chats outside projects and automations.' : 'No chats yet.' }));
}

/** Shared post-render: highlight, keyboard nav, swipe hint, drag sort */
function _postRenderSessionList(list) {
  _sweepDropdowns();
  _updateResearchDots();
  _paintSessionDots();
  document.querySelectorAll('.list-item.active-session').forEach(el => {
    if (el.dataset.sessionId !== currentSessionId) el.classList.remove('active-session');
  });
  if (currentSessionId) {
    const activeEl = document.querySelector(`.list-item[data-session-id="${currentSessionId}"]`);
    if (activeEl) {
      activeEl.classList.add('active-session');
      if (_sessionListFocused) activeEl.focus();
    }
  }
  _syncSessionTabStop(list);

  _initKeyboardNav(list);
  _initSwipeToDelete(list);
  initDragSort();
  _showSwipeHint(list);
}

function _syncSessionTabStop(list, focused = null) {
  const rows = [...list.querySelectorAll('.list-item[data-session-id]')];
  if (!rows.length) return;
  const stop = (focused && rows.includes(focused) && focused)
    || rows.find(r => r.classList.contains('active-session')) || rows[0];
  for (const r of rows) r.setAttribute('tabindex', r === stop ? '0' : '-1');
}

function _initKeyboardNav(list) {
  if (!list._kbInit) {
    list._kbInit = true;
    list.addEventListener('keydown', _onSessionListKeydown);
    list.addEventListener('focusin', (e) => {
      _sessionListFocused = true;
      const row = e.target.closest?.('.list-item[data-session-id]');
      if (row) _syncSessionTabStop(list, row);
    });
    list.addEventListener('focusout', (e) => {
      if (!list.contains(e.relatedTarget)) _sessionListFocused = false;
    });
  }
}

function _initSwipeToDelete(list) {
}

function _showSwipeHint(list) {
  if ('ontouchstart' in window && !Storage.get('ody-swipe-hint-shown')) {
    const firstItem = list.querySelector('.session-item');
    if (firstItem) {
      Storage.set('ody-swipe-hint-shown', '1');
      const hint = document.createElement('div');
      hint.className = 'swipe-hint';
      hint.innerHTML = '<span class="swipe-hint-arrow">\u2190</span> swipe to delete';
      firstItem.style.position = 'relative';
      firstItem.appendChild(hint);
      setTimeout(() => { hint.style.opacity = '0'; }, 3000);
      setTimeout(() => { hint.remove(); }, 3500);
    }
  }
}

const _paintSelDot = (dot, on) => {
  dot.innerHTML = on ? _SEL_ON : _SEL_OFF;
  dot.style.opacity = on ? '1' : '0.4';
  dot.style.color = on ? 'var(--accent)' : '';
};
const sessionSelect = createSelectMode({
  bar: 'session-bulk-bar',
  selectAll: 'session-select-all',
  cancel: 'session-bulk-cancel',
  actions: ['session-bulk-archive', 'session-bulk-delete'],
  visibleIds: () => [...document.querySelectorAll('.list-item[data-session-id]')].map(item => item.dataset.sessionId),
  rerender: () => _paintSessionDots(),
  onSync: (sel) => {
    const none = sel.size === 0;
    for (const id of ['session-bulk-archive', 'session-bulk-delete']) {
      const b = document.getElementById(id);
      if (b) b.style.opacity = none ? '0.2' : '';
    }
    const allDot = document.getElementById('session-select-all-dot');
    if (allDot) _paintSelDot(allDot, !!document.getElementById('session-select-all')?.checked);
  },
});
const _selectedIds = sessionSelect.selected;

function _addSessionDot(item) {
  if (item.querySelector('.session-select-cb')) return;
  const dot = document.createElement('span');
  dot.className = 'session-select-cb';
  dot.style.cssText = 'cursor:pointer;font-size:var(--text-lg);flex-shrink:0;opacity:0.4;transition:opacity 0.1s;user-select:none;';
  _paintSelDot(dot, _selectedIds.has(item.dataset.sessionId));
  dot.addEventListener('click', (e) => {
    e.stopPropagation();
    _paintSelDot(dot, sessionSelect.toggleId(item.dataset.sessionId));
  });
  item.insertBefore(dot, item.firstChild);
}

function _paintSessionDots() {
  if (!sessionSelect.isActive()) {
    document.querySelectorAll('.session-select-cb').forEach(cb => cb.remove());
    return;
  }
  document.querySelectorAll('.list-item[data-session-id]').forEach(item => {
    const dot = item.querySelector('.session-select-cb');
    if (dot) _paintSelDot(dot, _selectedIds.has(item.dataset.sessionId));
    else _addSessionDot(item);
  });
}

function _initBulkSelect() {
  sessionSelect.wire();
  const selectFromDropdown = document.getElementById('session-select-from-dropdown');
  if (selectFromDropdown) {
    selectFromDropdown.addEventListener('click', () => {
      const dd = document.getElementById('session-sort-dropdown');
      if (dd) dd.style.display = 'none';
      sessionSelect.enter();
    });
  }

  const archiveBtn = document.getElementById('session-bulk-archive');
  if (archiveBtn) {
    archiveBtn.addEventListener('click', async () => {
      if (_selectedIds.size === 0) return;
      const count = _selectedIds.size;
      if (!await uiModule.styledConfirm(`Archive ${count} session(s)?`, { confirmText: 'Archive' })) return;
      for (const sid of _selectedIds) {
        try {
          await fetch(`${API_BASE}/api/session/${sid}/archive`, { method: 'POST', headers: { 'Content-Type': 'application/json' } });
        } catch (_) {}
      }
      sessionSelect.exit();
      await loadSessions();
      uiModule.showToast(`${count} session(s) archived`);
    });
  }

  const deleteBtn = document.getElementById('session-bulk-delete');
  if (deleteBtn) {
    deleteBtn.addEventListener('click', async () => {
      if (_selectedIds.size === 0) return;
      const ids = [..._selectedIds];
      await _animateSessionRowsRemoving(ids.filter(id => !sessions.find(x => String(x.id) === String(id))?.is_important),
        '#session-list .list-item[data-session-id]');
      sessionSelect.exit();
      await trashSessions(ids);
    });
  }
}

function _animateSessionRowsRemoving(ids, selector) {
  const idSet = new Set((ids || []).map(id => String(id)));
  if (!idSet.size) return Promise.resolve();
  const rows = Array.from(document.querySelectorAll(selector || '.list-item[data-session-id]'))
    .filter(row => idSet.has(String(row.dataset.sessionId || row.dataset.sid)));
  if (!rows.length) return Promise.resolve();
  for (const row of rows) {
    row.style.maxHeight = `${Math.max(row.getBoundingClientRect().height, row.scrollHeight)}px`;
    row.classList.add('memory-tidy-removing');
  }
  return new Promise(resolve => setTimeout(resolve, 520));
}

const LOAD_JOIN_MS = 250;
let _loadInflight = null;
let _loadStartedAt = 0;
export function loadSessions() {
  if (_loadInflight && Date.now() - _loadStartedAt < LOAD_JOIN_MS) return _loadInflight;
  _loadStartedAt = Date.now();
  const p = _loadSessionsNow();
  _loadInflight = p;
  const done = () => { if (_loadInflight === p) _loadInflight = null; };
  p.then(done, done);
  return p;
}

async function _loadSessionsNow() {
  try {
    await _cleanupIncognitoSessions();

    const prefetched = Storage.session.getJSON('ody-prefetch-sessions', null);
    let fetched;
    if (prefetched) {
      Storage.session.remove('ody-prefetch-sessions');
      fetched = prefetched;
    } else {
      let url = `${API_BASE}/api/sessions`;
      if (currentSessionId && (isPrivateSession(currentSessionId) || document.getElementById('incognito-toggle')?.checked)) {
        url += `?active_incognito_id=${encodeURIComponent(currentSessionId)}`;
      }
      fetched = await apiJson(url, { fallback: 'Session request failed' });
    }
    if (!Array.isArray(fetched)) {
      throw new Error('Session request returned an invalid response');
    }
    sessions = _normalizeSessionsList(fetched);
    _absorbUnread(sessions, { whole: true });
    renderSessionList();
    _reconcileUnread();

    const activeSessions = sessions.filter(s => !s.archived);
    const _isTransient = (s) => !!s && s.folder === 'Automations';
    const _realSessions = activeSessions.filter(s => !_isTransient(s));
    let hashId = window.location.hash.replace('#', '');
    if (/^(document|note|image|email|event|automation|skill|research)-/.test(hashId) || /^open=(notes&note=|library(&|$)|lookout(&|$))/.test(hashId)) {
      hashId = '';
    }
    const _isFirstLoad = Storage.session.available() ? !Storage.session.get('ody-session-active') : !_rootFreshChatApplied;
    const _freshRootLoad = !_rootFreshChatApplied && !hashId && !currentSessionId && !_pendingChat;
    if (_freshRootLoad) {
      _rootFreshChatApplied = true;
      _tabLast.remove();
    }
    let savedId = _freshRootLoad ? null : _tabLast.get();
    if (savedId) {
      const _saved = activeSessions.find(s => s.id === savedId);
      if (_saved && _isTransient(_saved)) {
        _tabLast.remove();
        savedId = null;
      }
    }
    const hasPendingChat = !!_pendingChat;
    let targetId = null;
    if (hasPendingChat) {
      targetId = null;
    } else if (hashId && activeSessions.some(s => s.id === hashId)) {
      targetId = hashId;
    } else if (currentSessionId && activeSessions.some(s => s.id === currentSessionId)) {
      targetId = currentSessionId;
    } else if (currentSessionId) {
      targetId = currentSessionId;
    } else if (!_freshRootLoad && savedId && activeSessions.some(s => s.id === savedId)) {
      targetId = savedId;
    } else if (!_freshRootLoad && !_skipAutoSelect && !_blankChosen && _realSessions.length > 0) {
      targetId = _realSessions[0].id;
    } else if (!_freshRootLoad && !_skipAutoSelect && !_blankChosen && activeSessions.length > 0) {
      targetId = activeSessions[0].id;
    }
    _skipAutoSelect = false;

    // Fresh login, no session to return to: prefer default-model session. Never when targetId resolved, or restart
    // would shadow last chat.
    if (_isFirstLoad) Storage.session.set('ody-session-active', '1');

    const suppressSessionLoading = _suppressNextSessionLoading;
    _suppressNextSessionLoading = false;

    if (targetId && targetId !== currentSessionId) {
      const showLoading = !suppressSessionLoading && !(_isFirstLoad && !hashId);
      await selectSession(targetId, { showLoading });
    } else if (targetId && targetId === currentSessionId) {
      const s = sessions.find(x => x.id === targetId);
      const metaEl = document.getElementById('current-meta');
      if (metaEl && s) metaEl.textContent = s.name;
    }

    if (!targetId && _blankChosen) return true;
    if (targetId || hasPendingChat) _composerOpened = true;
    if (!targetId && !hasPendingChat) {
      const msgInput = document.getElementById('message');
      if (msgInput) {
        msgInput.disabled = false;
        if (!_composerOpened) { _composerOpened = true; openComposer(''); autoResize(msgInput); window._updateSendBtnIcon?.(); }
        if (window.innerWidth > 768) msgInput.focus();
      }
      if (window.chatModule && window.chatModule.showWelcomeScreen) {
        window.chatModule.showWelcomeScreen();
      }
      updateModelPicker();
      if (activeSessions.length === 0 && !_autoCreateInProgress) {
        _autoCreateInProgress = true;
        try {
          const dc = await _getPreferredDefaultChat();
          if (dc && dc.endpoint_url && dc.model) {
              await createDirectChat(dc.endpoint_url, dc.model, dc.endpoint_id, { source: 'default' });
          }
        } catch (_) { /* no default model: user can /setup */ }
        _autoCreateInProgress = false;
      }
    }
    return true;
  } catch (error) {
    console.error('Error in loadSessions:', error);
    const away = !error?.status && sessions.length > 0;  // list stays; the connection line says it
    if (error?.status !== 401 && !away) {
      const offline = typeof navigator !== 'undefined' && navigator.onLine === false;
      uiModule.showError(offline ? "Couldn't load chats: you are offline." : "Couldn't load chats. Try again in a moment.");
    }
    return false;
  }
}

/** `keepText`: the text in the message box goes along (it is being sent there). */
export async function selectSession(id, { showLoading = true, immediateLoading = false, keepText = false } = {}) {
  let navToken = 0;
  try {
    navToken = ++_sessionNavToken;
    window.__outisSessionRenderPendingId = id;
    const prevSessionId = currentSessionId;
    if (_pendingChat) {
      _pendingChat = null;
      _pendingMaterializePromise = null;
    }
    _clearHistoryPager();
    if (id !== 'openclaw' && sessions.length && !sessions.some(s => s.id === id)) {
      const probe = await fetch(_historyUrl(id, { limit: 1 })).catch(() => null);
      if (navToken !== _sessionNavToken) return;
      if (probe && probe.status === 404) {
        _renderChatLoadError(uiModule.el('chat-history'), id, 404);
        return;
      }
    }
    if (prevSessionId !== id && window.documentModule?.clearSelection) {
      try { window.documentModule.clearSelection(); } catch {}
    }
    keepComposer();
    currentSessionId = id;
    _blankChosen = false;
    try { window.__outisLastSelectedSessionId = id; } catch (_) {}
    const _meta = sessions.find(s => s.id === id);
    const _isTransientChat = !!_meta && _meta.folder === 'Automations';
    try { window.appHistory?.chatSwitched?.(prevSessionId, id, _isTransientChat ? '' : '#' + id); } catch (_) {}
    _announceSwitch(prevSessionId, id);
    if (!_isTransientChat) {
      _tabLast.set(id);
      if (window.location.hash !== '#' + id) {
        history.replaceState(null, '', '#' + id);
      }
    }
    _forceExitIncognitoUi();
    if (isPrivateSession(id)) window.__outisShowNobody?.();
    try { window.personaChooser?.onSessionSwitch?.(id); } catch (e) {}
    const meta = sessions.find(s => s.id === id);

    try {
      if (window.chatModule) {
        if (window.chatModule.detachCurrentStream) {
          window.chatModule.detachCurrentStream(prevSessionId);
        } else if (window.chatModule.abortCurrentRequest) {
          window.chatModule.abortCurrentRequest();
        }
      }
    } catch (e) {
      console.warn('detachCurrentStream error:', e);
      if (window.chatModule && window.chatModule.abortCurrentRequest) {
        window.chatModule.abortCurrentRequest();
      }
    }
    if (window._updateSendBtnIcon) window._updateSendBtnIcon();
    const sendBtn = document.querySelector('.send-btn');
    if (sendBtn && sendBtn.dataset.mode === 'streaming') {
      sendBtn.dataset.mode = '';
      sendBtn.innerHTML = svgIcon('arrow-up');
      sendBtn.title = 'Send message';
    }
    const msgInput = document.getElementById('message');
    if (msgInput) {
      openComposer(id, { keep: keepText });
      msgInput.disabled = true;
      msgInput.style.height = '';
      msgInput.style.overflow = '';
      autoResize(msgInput);
    }
    const sendBtn2 = document.querySelector('.send-btn');
    if (sendBtn2) {
      sendBtn2.style.color = '';
      if (window._updateSendBtnIcon) window._updateSendBtnIcon();
    }


    document.querySelectorAll('.list-item.active-session').forEach(el => el.classList.remove('active-session'));
    const activeEl = document.querySelector(`.list-item[data-session-id="${id}"]`);
    if (activeEl) activeEl.classList.add('active-session');

    const currentMetaEl = uiModule.el('current-meta');
    if (currentMetaEl) {
      currentMetaEl.textContent = meta ? meta.name : BRAND_NAME + ' Chat';
    }
    updateModelPicker();
    if (window.refreshChatContextHeader) window.refreshChatContextHeader('select-session');

    if (chatRenderer.updateSessionCostUI) chatRenderer.updateSessionCostUI();

    const chatHistory = uiModule.el('chat-history');
    const isOC = meta && (meta.is_openclaw || id === 'openclaw');
    let msgHistory = [], modelName = null, pageInfo = null;
    let paintedLoading = false;
    let loadingTimer = null;
    let loadingPaintReady = Promise.resolve();
    if (!isOC) {
      if (showLoading && chatHistory && prevSessionId !== id) {
        const loadingDelayMs = immediateLoading ? 0 : (window.innerWidth <= 768 ? 900 : 500);
        loadingTimer = setTimeout(() => {
          if (navToken !== _sessionNavToken || currentSessionId !== id) return;
          _paintSessionLoading(chatHistory, 'Loading chat');
          paintedLoading = true;
          loadingPaintReady = _nextPaint();
        }, loadingDelayMs);
      }
      const res = await fetch(_historyUrl(id, { limit: _historyPageLimit() }));
      if (!res.ok) {
        if (loadingTimer) { clearTimeout(loadingTimer); loadingTimer = null; }
        const err = new Error(`HTTP ${res.status}`);
        err.status = res.status;
        throw err;
      }
      const data = await res.json();
      if (loadingTimer) {
        clearTimeout(loadingTimer);
        loadingTimer = null;
      }
      if (paintedLoading) {
        await loadingPaintReady;
      }
      if (navToken !== _sessionNavToken || currentSessionId !== id) return;
      if (data.incognito) window.__outisShowNobody?.();
      msgHistory = data.history || [];
      modelName = data.model || null;
      pageInfo = {
        offset: data.offset,
        limit: data.limit,
        total: data.total,
        has_more_before: !!data.has_more_before,
      };
      if (modelName) {
        const sMeta = sessions.find(s => s.id === id);
        if (sMeta && sMeta.model !== modelName) {
          sMeta.model = modelName;
          updateModelPicker();
        }
      }
    }

    const isSameSession = (prevSessionId === id);
    const hasExistingBubbles = chatHistory && chatHistory.querySelectorAll('.msg').length > 0;
    const wouldWipe = !isOC && !msgHistory.length && isSameSession && hasExistingBubbles;
    if (wouldWipe) {
      if (chatHistory) chatHistory.classList.remove('no-animate');
      return;
    }

    if (paintedLoading && chatHistory) {
      _updateSessionLoading(chatHistory, msgHistory.length ? 'Rendering chat' : 'Opening chat');
      await _nextPaint();
      if (navToken !== _sessionNavToken || currentSessionId !== id) return;
      chatHistory.innerHTML = '';
    }

    if (chatHistory && !paintedLoading) {
      chatHistory.style.transition = 'opacity 0.12s ease-out';
      chatHistory.style.opacity = '0';
      await new Promise(r => setTimeout(r, 120));
      if (navToken !== _sessionNavToken || currentSessionId !== id) return;
      chatHistory.innerHTML = '';
    }
    // A reader re-attached to this chat before the wipe (same chat re-rendered, or one attached while the switch
    // loaded, e.g. autonomy.js) lost its nodes; drop it so _checkServerStream attaches anew below.
    let _runGoesOn = false;
    try { _runGoesOn = !!window.chatModule?.dropResume?.(id) || !!window.chatModule?.runsDetached?.(id); } catch (_) {}
    if (!isOC && msgHistory[msgHistory.length - 1]?.role === 'user') _runGoesOn = true;

    if (chatHistory) chatHistory.classList.add('no-animate');

    if (isOC) {
      if (window.chatModule && window.chatModule.showWelcomeScreen) window.chatModule.showWelcomeScreen();
      window.chatModule.addMessage('assistant',
        `<p>\uD83E\uDD9E <strong>OpenClaw Agent Connected</strong></p>
         <p>Messages will be routed through your OpenClaw agent. The agent has access to tools, memory, and skills configured in your OpenClaw workspace.</p>`,
        'OpenClaw');
    } else if (msgHistory.length) {
      for (const msg of msgHistory) {
        try {
          _renderHistoryMessage(msg, modelName);
        } catch (e) {
          console.warn('Failed to render history message:', e, msg);
        }
      }
    } else {
      if (window.chatModule && window.chatModule.showWelcomeScreen) window.chatModule.showWelcomeScreen();
      const isDocScopedEmptySession = !!(meta && (meta.has_documents || /^Email:|^New Email$/i.test(meta.name || '')));
      if (!isDocScopedEmptySession) {
        document.querySelectorAll('.list-item.active-session').forEach(el => el.classList.remove('active-session'));
      }
    }
    uiModule.scrollHistoryInstant();
    _installImagePin(chatHistory);
    if (!isOC && msgHistory.length) {
      _installHistoryPager(id, pageInfo, modelName);
    }
    if (!isOC && msgHistory.length) refreshRecapCard(id);
    else clearRecapCard();
    if (!isOC) refreshBranchLink(id);
    if (!isOC) refreshOutsideContentLine(id);

    if (chatHistory) {
      chatHistory.style.transition = 'opacity 0.15s ease-in';
      chatHistory.style.opacity = '1';
      chatHistory.classList.remove('no-animate');
    }
    if (window.hljs) {
      document.querySelectorAll('pre code:not(.hljs)').forEach(block => {
        window.hljs.highlightElement(block);
      });
    }
    if (window.chatModule && window.chatModule.checkPendingResearch) {
      window.chatModule.checkPendingResearch(id);
    }
    if (window.groupModule && window.groupModule.restoreState && window.groupModule.restoreState(id)) {
      if (window._syncGroupIndicator) window._syncGroupIndicator(true);
      const _mpw = document.getElementById('model-picker-wrap');
      if (_mpw) _mpw.style.display = 'none';
    } else if (window.groupModule && window.groupModule.isActive()) {
      window.groupModule.stopGroup();
      if (window._syncGroupIndicator) window._syncGroupIndicator(false);
    }

    clearStreamComplete(id);

    try {
      if (window.chatModule && window.chatModule.checkBackgroundStream) {
        window.chatModule.checkBackgroundStream(id);
      }
    } catch (e) {
      console.warn('checkBackgroundStream error:', e);
    }
    if (_runGoesOn) window.chatModule?.reattachStart?.(id);
    _checkServerStream(id).finally(() => _reattachOver(id));
    if (window.documentModule) {
      const docBtn = document.getElementById('overflow-doc-btn');
      const meta = sessions.find(s => s.id === id);
      const shouldOpen = Storage.getBool('outis-doc-open-' + id);
      const hasDocs = !!(meta && meta.has_documents);
      if (docBtn) {
        docBtn.classList.remove('active');
        docBtn.classList.toggle('has-docs', hasDocs);
      }
      setChatDocsButton({ count: hasDocs ? null : 0, active: false });
      if (hasDocs) {
        setTimeout(() => window.documentModule.loadSessionDocs(id, { restoreMode: true }), 300);
      } else if (!shouldOpen) {
        window.documentModule.closePanel(undefined, { keepState: true });
      }
    }

  } catch (error) {
    console.error('Error in selectSession:', error);
    const chatHistory = uiModule.el('chat-history');
    if (currentSessionId === id) _renderChatLoadError(chatHistory, id, error?.status);
    if (error?.status !== 404) uiModule.showError("Couldn't load this chat.");
  } finally {
    if (navToken === _sessionNavToken && currentSessionId === id) {
      const msgInput = document.getElementById('message');
      if (msgInput) msgInput.disabled = false;
      window.__outisSessionRenderPendingId = '';
      window.__outisSessionReadyId = id;
    }
    if (window.memoryModule && window.memoryModule.loadMemories) {
      setTimeout(() => {
        const busy = !!window.__outisChatBusy
          || Date.now() < (window.__outisChatBusyUntil || 0)
          || !!document.querySelector('.send-btn[data-mode="streaming"], .send-btn.send-pending');
        if (!busy) window.memoryModule.loadMemories().catch(() => {});
      }, 2500);
    }
    if (!_sessionListFocused && window.innerWidth > 768) {
      const msgInput = document.getElementById('message');
      if (msgInput) msgInput.focus();
    }
  }
}

let _pendingChat = null;
let _pendingMaterializePromise = null;

async function _getPreferredDefaultChat() {
  let dc = null;
  try {
    dc = window.__outisDefaultChat || null;
  } catch (_) {}
  if (!dc || !dc.endpoint_url || !dc.model) {
    dc = Storage.getJSON('outis-default-chat-cache', null);
  }
  if (dc && dc.endpoint_url && dc.model) return dc;
  try {
    const dcRes = await fetch(`${API_BASE}/api/default-chat`);
    dc = await dcRes.json();
    if (dc && dc.endpoint_url && dc.model) {
      window.__outisDefaultChat = dc;
      Storage.setJSON('outis-default-chat-cache', dc);
      return dc;
    }
  } catch (_) {}
  return null;
}

export function createDirectChat(url, modelId, endpointId, opts = {}) {
  const incomingSource = opts.source || 'manual';
  const keepDocument = !!opts.keepDocument;
  if (
    _pendingChat &&
    _pendingChat.modelId &&
    _pendingChat.source === 'manual' &&
    incomingSource !== 'manual'
  ) {
    updateModelPicker();
    return;
  }
  _sessionNavToken++;
  if (window.chatModule && window.chatModule.detachCurrentStream) {
    window.chatModule.detachCurrentStream(currentSessionId);
  }
  if (window.groupModule && window.groupModule.isActive && window.groupModule.isActive()) {
    try { window.groupModule.stopGroup(); } catch {}
    if (window._syncGroupIndicator) window._syncGroupIndicator(false);
  }

  _pendingChat = { url, modelId, endpointId, source: incomingSource };
  _pendingMaterializePromise = null;
  _skipAutoSelect = true;
  _suppressNextSessionLoading = true;
  const _blankFrom = currentSessionId;
  keepComposer();
  currentSessionId = null;
  _announceBlank(_blankFrom);
  try { window.__outisLastSelectedSessionId = ''; } catch (_) {}
  _tabLast.remove();
  history.replaceState(null, '', window.location.pathname);
  document.querySelectorAll('.list-item.active-session, .session-item.active').forEach(el => {
    el.classList.remove('active-session', 'active');
  });

  if (!keepDocument && window.documentModule && window.documentModule.isPanelOpen()) {
    window.documentModule.closePanel(undefined, { keepState: true });
  }
  const docBtn = document.getElementById('overflow-doc-btn');
  if (docBtn) {
    if (!keepDocument) docBtn.classList.remove('active', 'has-docs');
    docBtn.style.display = '';
  }
  if (!keepDocument) setChatDocsButton({ count: 0, active: false });

  const box = document.getElementById('chat-history');
  if (box) box.innerHTML = '';
  if (window.chatModule && window.chatModule.showWelcomeScreen) {
    window.chatModule.showWelcomeScreen();
  }

  updateModelPicker();
  if (window.refreshChatContextHeader) window.refreshChatContextHeader('new-chat');

  const metaEl = document.getElementById('current-meta');
  if (metaEl) {
    metaEl.textContent = 'New chat';
  }

  const msgInput = document.getElementById('message');
  if (msgInput) {
    msgInput.disabled = false;
    openComposer('');
    autoResize(msgInput);
    window._updateSendBtnIcon?.();
    msgInput.focus();
  }
}

/** Create session in DB. Called on first send. */
export async function materializePendingSession() {
  if (_pendingMaterializePromise) return _pendingMaterializePromise;
  const pending = _pendingChat;
  if (!pending) return false;

  const materializePromise = (async () => {

    const incognitoChk = document.getElementById('incognito-toggle');
    const isIncognito = incognitoChk && incognitoChk.checked;
    const base = (pending.modelId || 'model').split('/').pop();
    const name = isIncognito ? 'Nobody' : `${base} ${fmtTime(new Date(), { seconds: true })}`;

    const fd = new FormData();
    fd.append('name', name);
    fd.append('endpoint_url', pending.url || '');
    fd.append('model', pending.modelId || '');
    if (isIncognito) fd.append('incognito', 'true');
    if (pending.url && pending.modelId) {
      fd.append('skip_validation', 'true');
    }
    if (pending.endpointId) {
      fd.append('endpoint_id', pending.endpointId);
    }
    const mcp = window.mcpNewChatChoices?.();
    if (mcp && Object.keys(mcp).length) fd.append('mcp', JSON.stringify(mcp));

    let res;
    try {
      res = await fetch(`${API_BASE}/api/session`, { method: 'POST', body: fd });
    } catch (e) {
      console.warn('chat not created', e);
      uiModule.showError("Not sent: Outis can't be reached. Your message is still in the box.");
      return false;
    }

    let payload;
    try {
      payload = await res.json();
    } catch {
      payload = {};
    }

    if (!res.ok) {
      const why = typeof payload.detail === 'string' ? payload.detail.replace(/\.$/, '') : 'Outis could not start the chat';
      uiModule.showError(`Not sent: ${why}. Your message is still in the box.`);
      return false;
    }

    // User opened another chat meanwhile: stale response must not steal currentSessionId.
    if (_pendingChat !== pending) {
      if (payload.id) {
        deleteChatsForGood([payload.id]).then((left) => {
          if (left) uiModule.showError("Couldn't remove an unused empty chat. Outis tries again next time it loads.");
        });
      }
      return false;
    }

    if (isIncognito && payload.id) {
      _markIncognito(payload.id);
    }

    if (window.documentModule?.clearSelection) {
      try { window.documentModule.clearSelection(); } catch {}
    }
    _pendingChat = null;
    currentSessionId = payload.id;
    adoptComposer(payload.id);
    if (!isIncognito) await window.chatType?.adopt?.(payload.id);
    _blankChosen = false;
    if (!isIncognito) {
      _tabLast.set(payload.id);
      history.replaceState(null, '', '#' + payload.id);
      await claimPendingChat(payload.id);
    } else {
      // Incognito never joins project; drop pending one.
      await claimPendingChat(null);
    }
    try { window.appHistory?.chatCreated?.(payload.id); } catch (_) {}
    _announceSwitch(null, payload.id);

    _suppressNextSessionLoading = true;
    if (window.refreshChatContextHeader) window.refreshChatContextHeader('materialize-session');
    loadSessions().catch(() => {});
    return true;
  })();
  _pendingMaterializePromise = materializePromise;

  try {
    return await materializePromise;
  } finally {
    if (_pendingMaterializePromise === materializePromise) {
      _pendingMaterializePromise = null;
    }
  }
}

export function preMaterializePendingSession() {
  if (!_pendingChat || _pendingMaterializePromise) return;
  const incognitoChk = document.getElementById('incognito-toggle');
  if (incognitoChk && incognitoChk.checked) return;
  setTimeout(() => {
    const chk = document.getElementById('incognito-toggle');
    if (chk && chk.checked) return;
    if (_pendingChat && !_pendingMaterializePromise) {
      materializePendingSession().catch(() => {});
    }
  }, 250);
}

export function hasPendingChat() { return !!_pendingChat; }
export function getPendingChat() { return _pendingChat; }
export function getCurrentSessionId() {
  return currentSessionId;
}

/** re-read only these chats' rows (live ping ids); a row the server leaves out is gone. */
export async function refreshSessionRows(ids) {
  const want = [...new Set((ids || []).map(String).filter(Boolean))];
  if (!want.length) return loadSessions();
  const rows = await apiJson(`${API_BASE}/api/sessions?ids=${encodeURIComponent(want.join(','))}`, { fallback: 'Session request failed' });
  if (!Array.isArray(rows)) throw new Error('Session request returned an invalid response');
  const got = new Map(rows.filter(r => r && r.id != null).map(r => [String(r.id), r]));
  const wanted = new Set(want);
  const next = [];
  for (const s of sessions) {
    const id = String(s.id);
    if (!wanted.has(id)) { next.push(s); continue; }
    if (got.has(id)) { next.push(got.get(id)); got.delete(id); }
  }
  next.push(...got.values());
  const ts = (s) => Date.parse(s.updated_at || s.last_message_at || s.created_at || 0) || 0;
  next.sort((a, b) => (Number(!!b.is_important) - Number(!!a.is_important)) || (ts(b) - ts(a)));
  sessions = _normalizeSessionsList(next);
  _absorbUnread(rows);
  renderSessionList();
  _reconcileUnread();
}

export function getSessions() {
  return sessions;
}

export function noteUserWrote(id) {
  const s = id && sessions.find((x) => x.id === id);
  if (!s || s.user_wrote) return;
  s.user_wrote = true;
  try { window.dispatchEvent(new CustomEvent('outis:chat-user-wrote', { detail: { id } })); } catch (_) { /* old browsers */ }
}

export function getOpenSessionIds() {
  return [...new Set([..._streamingSessions, ..._researchingSessions])];
}

/** A Nobody chat of this tab the server doesn't list; a listed one (renamed, has files) shows like any other. */
export function isIncognitoSession(id) {
  return !!id && _isIncognitoSession(id) && !sessions.some(s => s.id === id);
}

/** Its messages are not kept: a Nobody chat of this tab, or a listed one the server marks. */
export function isPrivateSession(id) {
  return !!id && (_isIncognitoSession(id) || !!sessions.find(s => s.id === id)?.incognito);
}

export function getCurrentModel() {
  const sess = sessions.find(x => x.id === currentSessionId);
  if (sess && sess.model) return sess.model;
  if (_pendingChat && _pendingChat.modelId) return _pendingChat.modelId;
  return null;
}

/** Endpoint URL of current (or pending) session's model; local vs billable check. */
export function getCurrentEndpointUrl() {
  const sess = sessions.find(x => x.id === currentSessionId);
  if (sess && sess.endpoint_url) return sess.endpoint_url;
  if (_pendingChat && _pendingChat.url) return _pendingChat.url;
  return null;
}

/** The open chat changed in another tab / device (chat/mirror.js): re-read it, attach to a running turn. Composer
 * text, caret and a scrolled-up position stay. */
export async function reloadOpenChat(id) {
  if (!id || id !== currentSessionId) return false;
  // Server away: what is on screen stays
  const there = await fetch(_historyUrl(id, { limit: 1 })).then(r => r.ok || r.status === 404, () => false);
  if (!there || id !== currentSessionId) return false;
  const box = document.getElementById('chat-history');
  const input = document.getElementById('message');
  const draft = input ? input.value : '';
  const focused = !!input && document.activeElement === input;
  const held = document.activeElement;
  const caret = input ? [input.selectionStart, input.selectionEnd] : null;
  const atBottom = !box || box.scrollHeight - box.scrollTop - box.clientHeight < 80;
  const top = box ? box.scrollTop : 0;
  await selectSession(id, { showLoading: false });
  if (currentSessionId !== id) return false;
  if (input) {
    if (input.value !== draft) { input.value = draft; autoResize(input); }
    if (focused && !input.disabled) {
      try { input.focus({ preventScroll: true }); input.setSelectionRange(caret[0], caret[1]); } catch (_) {}
    }
  }
  if (!focused && held && held !== document.activeElement && document.body.contains(held)) {
    try { held.focus({ preventScroll: true }); } catch (_) {}
  } else if (!focused && held === document.body && input && document.activeElement === input) {
    try { input.blur(); } catch (_) {}
  }
  if (box && !atBottom) box.scrollTop = top;
  return true;
}

/** Open chat archived / trashed / deleted elsewhere: leave it with a note. */
export function closeGoneChat(id) {
  if (!id || id !== currentSessionId) return false;
  _deselectCurrentSession(id);
  try { uiModule.showToast('This chat was archived or deleted in another tab or device.', { duration: 6000, source: 'Chat' }); } catch (_) {}
  return true;
}

function _announceSwitch(from, to) {
  try { window.dispatchEvent(new CustomEvent('outis:chat-switched', { detail: { from, to } })); } catch (_) {}
}

function _announceBlank(from) {
  window.chatType?.open?.('');
  if (!from) return;
  try { window.appHistory?.chatSwitched?.(from, ''); } catch (_) {}
  try { window.dispatchEvent(new CustomEvent('outis:chat-blank', { detail: { from } })); } catch (_) {}
}

export function setCurrentSessionId(id) {
  _sessionNavToken++;
  const prev = currentSessionId;
  keepComposer();
  currentSessionId = id;
  openComposer(id || '');
  _blankChosen = !id;
  try { window.__outisLastSelectedSessionId = id || ''; } catch (_) {}
  if (!id) {
    _suppressNextSessionLoading = true;
    _tabLast.remove();
    history.replaceState(null, '', window.location.pathname);
    document.querySelectorAll('.list-item.active-session, .session-item.active').forEach(el => {
      el.classList.remove('active-session', 'active');
    });
  }
  if (id && id !== prev) _announceSwitch(prev, id);
  else if (!id) _announceBlank(prev);
}

export async function trashSessions(ids) {
  const want = [...new Set((ids || []).map(String).filter(Boolean))];
  const favs = new Set(sessions.filter(s => s.is_important).map(s => String(s.id)));
  const targets = want.filter(id => !favs.has(id));
  const kept = want.length - targets.length;
  if (targets.includes(String(currentSessionId)) && window.chatModule?.abortCurrentRequest) {
    window.chatModule.abortCurrentRequest();
  }
  const { moved, failed } = await moveManyToTrash('chats', targets);
  if (moved.includes(String(currentSessionId))) _skipAutoSelect = true;
  const undoDrafts = moved.map(sid => dropChat(sid));
  for (const sid of moved) _removeSessionFromLocalState(sid);
  const favNote = kept ? `, kept ${kept} favourite${kept === 1 ? '' : 's'}` : '';
  if (moved.length) {
    let msg = (moved.length === 1 ? 'Chat' : `${moved.length} chats`) + ' moved to Trash' + favNote;
    if (failed.length) msg += `, ${failed.length} failed`;
    undoToast(msg, 'chats', moved, { onRestored: () => undoDrafts.forEach(back => back()) });
  } else if (kept) {
    uiModule.showToast('Remove it from favourites first');
  } else if (failed.length) {
    uiModule.showError('Delete failed: ' + failed[0].error);
  }
  await loadSessions();
  return { moved, kept, failed };
}

function _sessionDeletionUrl(id) {
  return `${API_BASE}/api/session/${encodeURIComponent(id)}`;
}

async function _askDeleteOne(_sid, _message) {
  return 'trash';
}

async function _deleteOne(sid, _how, { open = false } = {}) {
  try {
    await moveToTrash('chats', sid);
  } catch (e) {
    uiModule.showError(e.message || 'Failed to delete session');
    return false;
  }
  const undoDrafts = dropChat(sid);
  undoToast('Chat moved to Trash', 'chats', sid, { onRestored: async () => {
    undoDrafts();
    // it was the open chat, and nothing else was opened since
    if (!open || currentSessionId) return;
    await loadSessions();
    if (!currentSessionId) await selectSession(sid);
  } });
  return true;
}

export async function deleteCurrentSessionFromTopMenu() {
  const sid = currentSessionId;
  if (!sid) {
    uiModule.showToast('No chat to delete');
    return false;
  }
  const session = sessions.find(s => String(s.id) === String(sid));
  if (session?.is_important) {
    uiModule.showToast('Remove it from favourites first');
    return false;
  }
  const how = await _askDeleteOne(sid);
  if (!how) {
    return false;
  }
  if (window.chatModule && window.chatModule.abortCurrentRequest) {
    window.chatModule.abortCurrentRequest();
  }
  _deselectCurrentSession(sid);
  _removeSessionFromLocalState(sid);
  _skipAutoSelect = true;
  if (!await _deleteOne(sid, how, { open: true })) uiModule.showError('Failed to delete session');
  await loadSessions();
  return true;
}

async function _onSessionListKeydown(e) {
  const item = e.target.closest('.list-item[data-session-id]');
  if (!item) return;
  if (e.target !== item) return;

  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    const allItems = Array.from(document.querySelectorAll('#session-list .list-item[data-session-id]'));
    const idx = allItems.indexOf(item);
    if (idx < 0) return;
    const next = e.key === 'ArrowDown' ? allItems[idx + 1] : allItems[idx - 1];
    if (next) {
      next.focus();
      const sid = next.dataset.sessionId;
      if (sid) selectSession(sid);
    }
    return;
  }

  if (e.key === 'Delete' || e.key === 'Backspace') {
    if (item.querySelector('.session-rename-input')) return;
    e.preventDefault();
    const sid = item.dataset.sessionId;
    const s = sessions.find(x => x.id === sid);
    if (!s) return;
    if (s.is_important) {
      uiModule.showToast('Remove it from favourites first');
      return;
    }
    const how = await _askDeleteOne(s.id);
    if (!how) return;
    _sessionListFocused = true;
    (async () => {
      await _deleteOne(s.id, how, { open: currentSessionId === s.id });
      _deselectCurrentSession(s.id);
      await loadSessions();
    })();
    return;
  }

  if (e.key === 'Enter') {
    e.preventDefault();
    const sid = item.dataset.sessionId;
    if (sid) selectSession(sid);
    return;
  }
}

export function initDragSort() {
  if (!window.dragSortModule) return;
  const list = uiModule.el('session-list');
  if (!list) return;

  window.dragSortModule.enable('session-list', '.list-item', {
    instanceKey: 'session-items',
    handleSelector: '.item-drag-handle',
    excludeSelector: '.session-folder-content .list-item',
    storageKey: 'session-order',
  });

  window.dragSortModule.enable('session-list', '.session-folder', {
    instanceKey: 'session-folders',
    handleSelector: '.folder-drag-handle',
    onReorder: (items) => {
      const order = items.map(f => f.dataset.folderName).filter(Boolean);
      saveFolderOrder(order);
    },
  });

  list.querySelectorAll('.session-folder-content').forEach((content, i) => {
    const id = 'session-folder-content-' + i;
    content.id = id;
    window.dragSortModule.enable(id, '.list-item', {
      handleSelector: '.item-drag-handle',
    });
  });
}

window.addEventListener('hashchange', () => {
  const hashId = window.location.hash.replace('#', '');
  if (/^(document|note|image|email|event|automation|skill|research)-/.test(hashId) || /^open=(notes&note=|library(&|$)|lookout(&|$))/.test(hashId)) return;
  if (hashId && hashId !== currentSessionId) {
    const target = sessions.find(s => s.id === hashId && !s.archived);
    if (target) selectSession(hashId);
  }
});

let _trashReloadQueued = false;
document.addEventListener('trash:restored', (e) => {
  if (e?.detail?.source !== 'chats' || _trashReloadQueued) return;
  _trashReloadQueued = true;
  queueMicrotask(() => { _trashReloadQueued = false; loadSessions(); });
});

function _updateResearchDots() {
  document.querySelectorAll('.session-star[data-session-id]').forEach(function(star) {
    var sid = star.dataset.sessionId;
    var isRunning = _researchingSessions.has(sid) || _streamingSessions.has(sid);
    var isCompleted = _unreadSessions.has(sid) && !isRunning;
    var listItem = star.closest('.list-item');
    star.classList.toggle('processing', isRunning);
    star.classList.toggle('notify', isCompleted);
    if (listItem) listItem.classList.toggle('stream-complete', isCompleted);

    if (listItem) {
      let state = listItem.querySelector('.session-run-state');
      if (state) {
        if (state._whirlpool) state._whirlpool.destroy();
        state.remove();
      }
    }

    if (isRunning || isCompleted) {
      star.style.opacity = '1';
    } else {
      star.style.opacity = star.classList.contains('provider-logo') ? '0.4' : '';
    }
  });
}

/** Recompute researching chats from the store; dots + window dot when that changes. */
function _syncResearching() {
  const live = new Set();
  for (const j of researchJobs.getJobs()) {
    if (researchJobs.isLive(j) && j.chatId) live.add(j.chatId);
  }
  const answered = researchJobs.fetchedAt();
  for (const [sid, at] of _researchMarks) {
    if (live.has(sid) || answered <= at) live.add(sid);
    else _researchMarks.delete(sid);
  }
  const same = live.size === _researchingSessions.size && [...live].every(id => _researchingSessions.has(id));
  if (same) return;
  _researchingSessions.clear();
  live.forEach(id => _researchingSessions.add(id));
  _updateResearchDots();
  _updateRailNotifs();
}

function _dropResearch(sessionId) {
  const had = _researchingSessions.has(sessionId);
  _researchMarks.delete(sessionId);
  _researchingSessions.delete(sessionId);
  return had;
}

researchJobs.subscribe(_syncResearching);

export function markResearching(sessionId) {
  if (!sessionId) return;
  _researchMarks.set(sessionId, Date.now());
  _researchingSessions.add(sessionId);
  _updateResearchDots();
  _updateRailNotifs();
  void researchJobs.refresh();
}

export function clearResearching(sessionId) {
  _dropResearch(sessionId);
  _updateResearchDots();
  _updateRailNotifs();
}

export function markStreaming(sessionId) {
  _serverStreamAbsentUntil.delete(sessionId);
  _streamingSessions.add(sessionId);
  _updateResearchDots();
  _updateRailNotifs();
}

export function clearStreaming(sessionId) {
  _streamingSessions.delete(sessionId);
  _updateResearchDots();
  _updateRailNotifs();
}

function _clearRunningState(sessionId) {
  if (!sessionId) return;
  var changed = false;
  if (_dropResearch(sessionId)) changed = true;
  if (_streamingSessions.delete(sessionId)) changed = true;
  if (changed) {
    _updateResearchDots();
    _updateRailNotifs();
  }
}

export function markStreamComplete(sessionId, { force = false } = {}) {
  _dropResearch(sessionId);
  _streamingSessions.delete(sessionId);
  if (!force && _viewing(sessionId)) {
    _unreadSessions.delete(sessionId);
    _postSeen(sessionId);
    _updateResearchDots();
    _updateRailNotifs();
    return;
  }
  _unreadSessions.add(sessionId);
  _updateResearchDots();
  _updateRailNotifs();
  const sessSection = document.getElementById('sessions-section');
  if (sessSection && sessSection.classList.contains('collapsed')) {
    const dot = document.getElementById('chats-notif-dot');
    if (dot) dot.style.display = 'inline-block';
  }
  setTimeout(function() {
    if (_unreadSessions.has(sessionId)) {
      _updateResearchDots();
    }
  }, 300);
}

function _updateRailNotifs() {
  setWindowBadge('research', _researchingSessions.size > 0 ? { dot: 'run' } : null, 'chats');
  const hasCompleted = _unreadSessions.size > 0;
  const listShown = isChatsWindowOpen();
  setWindowBadge('chats', hasCompleted && !listShown ? { dot: 'new' } : null, 'completed');
}

function _reattachOver(sid) {
  if (!_serverStreamChecksInFlight.has(sid) && !_serverStreamPolls.has(sid)) window.chatModule?.reattachDone?.(sid);
}

/**
 * Poll server stream for this session (survives refresh); spinner, reload when done.
 */
async function _checkServerStream(sessionId) {
  if (!sessionId || _serverStreamPolls.has(sessionId)) return;
  if (_serverStreamChecksInFlight.has(sessionId)) { _serverStreamRecheck.add(sessionId); return; }
  if ((_serverStreamAbsentUntil.get(sessionId) || 0) > Date.now()) return;
  _serverStreamChecksInFlight.add(sessionId);
  try {
    if (_researchingSessions.has(sessionId)) return;

    if (window.chatModule && window.chatModule.hasActiveStream && window.chatModule.hasActiveStream(sessionId)) return;

    const res = await fetch(`${API_BASE}/api/chat/stream_status/${sessionId}`);
    if (!res.ok) {
      if (res.status === 404) {
        _serverStreamAbsentUntil.set(sessionId, Date.now() + SERVER_STREAM_ABSENT_TTL_MS);
      }
      _clearRunningState(sessionId);
      return;
    }
    const info = await res.json();
    if (info.status !== 'streaming') {
      _serverStreamAbsentUntil.set(sessionId, Date.now() + SERVER_STREAM_ABSENT_TTL_MS);
      _clearRunningState(sessionId);
      const lastShown = [...document.querySelectorAll('#chat-history > .msg')].pop();
      const reread = `${sessionId}:${lastShown?.dataset.dbId || ''}`;
      if (info.last && info.last !== 'unknown' && lastShown?.matches('.msg-user') && getCurrentSessionId() === sessionId
          && !_answerRereads.has(reread)) {
        _answerRereads.add(reread);
        selectSession(sessionId);
      }
      return;
    }
    _serverStreamAbsentUntil.delete(sessionId);

    if (info.mode === 'research' || info.is_research) return;

    if (window.chatModule && window.chatModule.resumeStream) {
      const attached = await window.chatModule.resumeStream(sessionId);
      if (attached) return;
    }

    if (!document.getElementById('chat-history')) return;

    const ts = window.turnStatus;
    const _lineOn = (preparing) => {
      if (!ts || getCurrentSessionId() !== sessionId) return;
      if (!ts.stateOf?.(sessionId)?.live) {
        ts.begin?.(sessionId, { elapsed: Number(info.elapsed) || 0 });
        ts.end?.(sessionId, 'detached');
      }
      ts.setPhase?.(sessionId, preparing ? 'Preparing the turn' : '');
    };
    _lineOn(!!info.preparing);
    const _lineOff = () => ts?.setPhase?.(sessionId, '');
    _serverStreamPolls.add(sessionId);

    let _resumeRetried = false;
    let _preparing = !!info.preparing;
    const _resumeUntil = Date.now() + PREPARING_WAIT_MAX_MS;
    let _polling = false;
    let _timer = 0;
    let _offs = [];
    const _stop = () => {
      clearTimeout(_timer); _timer = 0;
      _offs.forEach(off => { try { off(); } catch (_) { /* gone */ } }); _offs = [];
      _serverStreamPolls.delete(sessionId);
      _reattachOver(sessionId);
    };
    const _next = (ms) => { clearTimeout(_timer); _timer = setTimeout(_check, ms); };
    const _check = async () => {
      if (_polling) { _next(DETACHED_PING_READ_MS); return; }
      if (getCurrentSessionId() !== sessionId) {
        _stop();
        _lineOff();
        return;
      }
      _polling = true;
      try {
        if ((!_resumeRetried || (_preparing && Date.now() < _resumeUntil))
            && window.chatModule && window.chatModule.resumeStream) {
          _resumeRetried = true;
          const attached = await window.chatModule.resumeStream(sessionId);
          if (attached) {
            _stop();
            _lineOff();
            return;
          }
        }
        const st = await apiJson(`${API_BASE}/api/chat/stream_status/${sessionId}`).catch(() => null);
        const _wasPreparing = _preparing;
        _preparing = !!(st && st.preparing);
        if (_wasPreparing && !_preparing) _resumeRetried = false;
        if (st && st.status === 'streaming') _lineOn(_preparing);
        if (!st || st.status !== 'streaming') {
          _stop();
          _lineOff();
          selectSession(sessionId);
          return;
        }
        const wait = !_resumeRetried || !liveConnected() ? DETACHED_RETRY_MS
          : (_preparing && Date.now() < _resumeUntil) ? DETACHED_PREPARING_MS : DETACHED_BACKSTOP_MS;
        _next(wait);
      } catch (_) {
        _stop();
        _lineOff();
        selectSession(sessionId);
      } finally {
        _polling = false;
      }
    };
    const _onPing = (ping) => { if (ping.resync || liveTouches(ping, sessionId)) _next(DETACHED_PING_READ_MS); };
    _offs = [liveSubscribe('chats', _onPing), liveSubscribe('status', _onPing)];
    _next(DETACHED_RETRY_MS);
  } catch (_) {
  } finally {
    _serverStreamChecksInFlight.delete(sessionId);
    if (_serverStreamRecheck.delete(sessionId) && getCurrentSessionId() === sessionId) await _checkServerStream(sessionId);
  }
}

export function clearStreamComplete(sessionId) {
  if (_unreadSessions.delete(sessionId)) _postSeen(sessionId);
  var item = document.querySelector(`.list-item[data-session-id="${sessionId}"]`);
  if (item) item.classList.remove('stream-complete');
  var star = document.querySelector(`.session-star[data-session-id="${sessionId}"]`);
  if (star) { star.classList.remove('notify', 'processing'); star.style.opacity = ''; }
  _updateResearchDots();
  _updateRailNotifs();
}

function _initAllDropdowns() {
  initModelPicker({
    getCurrentSessionId: () => currentSessionId,
    getSessions: () => sessions,
    getPendingChat: () => _pendingChat,
    setPendingChat: (v) => { _pendingChat = v; },
    createDirectChat,
  });
  _initDropdownDismiss();
  _initBulkSelect();
  _initTagFilterButton();
}
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', _initAllDropdowns);
} else {
  _initAllDropdowns();
}

// Shared dropdown close on click-away / Escape
function _initDropdownDismiss() {
  document.addEventListener('click', (e) => {
    if (e.target.closest('.session-dropdown-menu, .session-folder-submenu')) return;
    document.querySelectorAll('.session-dropdown-menu, .session-folder-submenu').forEach(d => d.style.display = 'none');
  });
  const _win = document.getElementById('chats-window');
  if (_win) {
    new MutationObserver(() => {
      if (_win.classList.contains('hidden')) {
        document.querySelectorAll('.session-dropdown-menu, .session-folder-submenu').forEach(d => d.style.display = 'none');
      }
    }).observe(_win, { attributes: true, attributeFilter: ['class'] });
  }
}

export function openLibrary(defaultTab) {
  window.documentModule?.openLibrary?.(defaultTab ? { tab: defaultTab } : undefined);
}

/** Update has_documents flag, re-render the row icon */
export function getSortMode() { return _sortMode; }
export function setSortMode(mode) {
  _sortMode = mode || null;
  if (mode) Storage.set('outis-session-sort', mode);
  else Storage.remove('outis-session-sort');
  renderSessionList();
}

export function setSessionHasDocs(sessionId, hasDocs) {
  const s = sessions.find(s => s.id === sessionId);
  if (s && s.has_documents !== hasDocs) {
    s.has_documents = hasDocs;
    renderSessionList();
  }
}

const sessionModule = {
  refreshSessionRows,
  chatMenuItems,
  initDependencies,
  renderSessionList,
  loadSessions,
  selectSession,
  createDirectChat,
  materializePendingSession,
  preMaterializePendingSession,
  hasPendingChat,
  getPendingChat,
  getCurrentSessionId,
  hasOlderHistory,
  revealMessage,
  getSessions,
  loadWholeHistory,
  getOpenSessionIds,
  noteUserWrote,
  isIncognitoSession,
  isPrivateSession,
  renameChat,
  getCurrentModel,
  getCurrentEndpointUrl,
  setCurrentSessionId,
  initDragSort,
  updateModelPicker,
  markResearching,
  clearResearching,
  markStreaming,
  clearStreaming,
  markStreamComplete,
  clearStreamComplete,
  openLibrary,
  setSessionHasDocs,
  getSortMode,
  setSortMode,
  deleteCurrentSessionFromTopMenu,
  trashSessions,
  renderHistoryMessage: _renderHistoryMessage,
  reloadOpenChat,
  closeGoneChat,
};

export { updateModelPicker };

export default sessionModule;
