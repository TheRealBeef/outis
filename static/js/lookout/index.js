import { cowSvg } from '../ui/theme/branding.js';
import { pickChat, startNewChat } from '../chat/picker.js';
import { registerStripChips, renderStrip } from '../chat/contextRefs.js';
import { registerContextMenu, itemsFromButtons } from '../ui/widgets/contextMenu.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { once as tabsOnce } from '../ui/boot/tabs.js';
import { icon } from '../ui/widgets/icons.js';
import { ApiError, apiJson, detailText } from '../ui/boot/http.js';
import { subscribe as liveSubscribe, touches as liveTouches, debounce as liveDebounce } from '../ui/live.js';

registerContextMenu('.lookout-card[data-id]', el => itemsFromButtons(el, '.lookout-actions button'));

const API = '';
const IDLE_DELAY_MS = 4000;
const TICK_ONCE_MS = 3000;
const BUSY_TICK_MS = 1500;
const POLL_MS = 30000;
const PING_MS = 300;
const PING_WHAT = 'lookout_review';

let _host = null;
let _avatar = null;
let _badge = null;
let _sid = '';
let _state = { suggestions: [], queued: [], muted: false, running: false, enabled: true, tell_agent: false };
let _seen = new Set();
let _told = null;
let _idleTimer = null;
let _busyTimer = null;
let _pollTimer = null;
let _asking = false;
let _askDraft = '';
const _askErrors = new Map();
let _loadedSid = '';

function _currentSid() { return window.sessionModule?.getCurrentSessionId?.() || ''; }
function _busy() {
  return !!window.__outisChatBusy && (window.__outisChatBusyUntil || 0) > Date.now();
}
function _incognito() { return !!document.getElementById('incognito-toggle')?.checked; }

function _api(path, opts = {}) {
  return apiJson(API + '/api/lookout/' + encodeURIComponent(_sid) + path, opts);
}


function _build() {
  if (_host) return;
  const slot = document.getElementById('composer-slot-right');
  const bar = document.querySelector('.chat-input-bar');
  if (!slot && (!bar || !bar.parentNode)) return;
  _host = document.createElement('div');
  _host.id = 'lookout-host';
  _host.className = 'lookout-host';
  _host.hidden = true;
  _avatar = document.createElement('button');
  _avatar.type = 'button';
  _avatar.className = 'plan-tab lookout-avatar';
  _avatar.title = 'Lookout';
  _avatar.setAttribute('aria-label', 'Lookout: no suggestions');
  _avatar.setAttribute('aria-haspopup', 'dialog');
  _avatar.innerHTML = '<span class="lookout-cow-box">' + cowSvg({ size: 46, cls: 'lookout-cow' }) + '</span>'
    + icon('dot', { size: null, cls: 'lookout-sent-fx' });
  _badge = document.createElement('span');
  _badge.className = 'lookout-badge';
  _badge.hidden = true;
  _avatar.appendChild(_badge);
  _avatar.addEventListener('click', (e) => { e.stopPropagation(); _togglePane(); });
  _host.append(_avatar);
  if (slot) slot.appendChild(_host);
  else bar.parentNode.insertBefore(_host, bar);
  window.addEventListener('resize', _orient);
  const hist = document.getElementById('chat-history');
  let still = null;
  hist?.addEventListener('scroll', () => {
    if (!_avatar.classList.contains('lookout-scrolling')) _avatar.classList.add('lookout-scrolling');
    clearTimeout(still);
    still = setTimeout(() => _avatar.classList.remove('lookout-scrolling'), 700);
  }, { passive: true });
}

function _orient() {
  if (!_avatar || _host.hidden) return;
  const r = _avatar.getBoundingClientRect();
  const mid = (window.innerWidth || document.documentElement.clientWidth || 0) / 2;
  const facesLeft = r.left + r.width / 2 > mid;
  _avatar.classList.toggle('lookout-face-left', facesLeft);
  _avatar.dataset.facing = facesLeft ? 'left' : 'right';
}

function _fresh() {
  return (_state.suggestions || []).filter(s => s.status === 'new' && !s.sent_to_chat);
}

function _render() {
  if (!_host) return;
  const show = !!_sid && _state.enabled !== false;
  _host.hidden = !show;
  if (!show) return;
  const fresh = _fresh();
  const count = _state.muted ? 0 : fresh.length;
  _badge.hidden = count === 0;
  _badge.textContent = count ? String(count) : '';
  _avatar.classList.toggle('lookout-has', count > 0);
  _avatar.classList.toggle('lookout-muted', !!_state.muted);
  _avatar.setAttribute('aria-label', _state.muted ? 'Lookout: muted for this chat'
    : (count ? `Lookout: ${count} suggestion${count > 1 ? 's' : ''}` : 'Lookout: no suggestions'));
  _avatar.title = _state.muted ? 'Lookout (muted for this chat)' : (count ? `Lookout: ${count} new` : 'Lookout');
  const unseen = fresh.filter(s => !_seen.has(s.id));
  if (unseen.length && !_state.muted && !_busy()) {
    unseen.forEach(s => _seen.add(s.id));
    _avatar.classList.remove('lookout-nudge');
    void _avatar.offsetWidth;
    _avatar.classList.add('lookout-nudge');
  }
  _speak(fresh);
  _refreshPane();
  _orient();
  window.turnStatus?.setLookout?.(_sid, { running: !!_state.running, label: _state.running_label || '' });
}

function _speak(fresh) {
  if (_loadedSid !== _sid) return;
  if (_told === null) { _told = new Set(fresh.map(s => s.id)); return; }
  if (_state.muted || _busy()) return;
  const news = fresh.filter(s => !_told.has(s.id));
  if (!news.length) return;
  news.forEach(s => _told.add(s.id));
  if (_paneOnChat() || !window.toastCenter?.cowOn?.()) return;
  window.uiModule?.showToast?.(news.length === 1 ? '1 new suggestion' : `${news.length} new suggestions`,
    { speaker: 'lookout', history: false, yields: true, action: 'Show', onAction: _openPane });
}


function _paneOnChat() {
  const pane = window.lookoutPane;
  return !!(pane && pane.isOpen?.() && pane.target?.().id === 'chat');
}
function _openPane() { window.lookoutPane?.openChat?.(_avatar); }
function _togglePane() {
  if (_paneOnChat()) window.lookoutPane.close();
  else _openPane();
}
function _refreshPane() { if (_paneOnChat()) window.lookoutPane.refresh?.(); }

/** What the pane needs to list this chat's suggestions. */
function _chatView() {
  return {
    sid: _sid, enabled: _state.enabled !== false, muted: !!_state.muted, running: !!_state.running,
    running_label: _state.running_label || '',
    busy: _busy(), asking: _asking, labels: _state.labels || {}, view: _state.view || '',
    error: _state.error || '',
    outcome: _state.outcome || '', model: _state.model || '',
    askError: _askErrors.get(_sid) || null,
    suggestions: (_state.suggestions || []).filter(s => ['new', 'sent', 'dropped', 'used', 'stale', 'withdrawn'].includes(s.status)),
    done: _done.get(_sid) || [],
  };
}


/**
 * Pick a chat and queue a Lookout result there; nothing sent until user writes.
 * source: {kind: 'chat', session_id, id} | {kind: 'pane', id} | {kind: 'pane_view', id}
 */
export async function sendToChat(source) {
  const pick = await pickChat({ title: 'Send to chat',
    hint: 'Lookout queues it as a note; it goes with your next message in that chat.' });
  if (!pick) return null;
  let target = pick.id;
  let name = pick.name;
  if (pick.isNew) {
    target = await startNewChat();
    name = 'the new chat';
    if (!target) { window.uiModule?.showToast?.('Lookout: could not start a chat', { speaker: 'lookout' }); return null; }
  }
  if (window.sessionModule?.isIncognitoSession?.(target)) {
    window.uiModule?.showToast?.('Lookout notes do not go to incognito chats', { speaker: 'lookout' });
    return null;
  }
  try {
    const out = await apiJson(API + '/api/lookout/send', { body: { target_session_id: target, source } });
    if (!out.ok) throw new ApiError(detailText(out, 'Lookout could not send it.'), 200, out);
    window.uiModule?.showToast?.(`Queued for ${out.target?.name || name}: it goes with your next message there`, { speaker: 'lookout' });
    _sentFx();
    if (target === _currentSid()) { _checkSession(); _load(); }
    return out.note ? { ...out.note, target: out.target || { id: target, name } } : null;
  } catch (e) {
    window.uiModule?.showToast?.(errorText(e, 'Lookout could not send it.'), { speaker: 'lookout' });
    return null;
  }
}

const SENDER_LABEL = { you: 'sent by you', lookout: 'from Lookout (automatic)', answer: 'Lookout\u2019s answer, sent by you' };

function _noteChips() {
  if (!_sid) return [];
  return (_state.queued || []).map(n => ({
    kind: 'lookout',
    label: n.text,
    title: `Lookout note, ${SENDER_LABEL[n.sender] || 'queued'}${n.origin ? ' (from ' + n.origin + ')' : ''}`
      + `${n.untrusted ? '; based on outside content' : ''}. Goes with your next message.\n\n${n.text}`,
    onRemove: () => _removeNote(n.id),
  }));
}

async function _removeNote(id) {
  const sid = _sid;
  _state.queued = (_state.queued || []).filter(n => n.id !== id);
  renderStrip();
  try { await _api(`/notes/${encodeURIComponent(id)}/remove`, { method: 'POST' }); } catch (_) { /* gone already */ }
  if (sid === _sid) _load();
}

async function _toggleMute() {
  try {
    const out = await _api('/mute', { method: 'POST', body: { muted: !_state.muted } });
    _state.muted = !!out.muted;
    _render();
  } catch (_) { window.uiModule?.showToast?.('Lookout: could not change mute', { speaker: 'lookout' }); }
}

async function _dismiss(id) {
  const sid = _sid;
  try { await _api(`/suggestions/${encodeURIComponent(id)}/dismiss`, { method: 'POST' }); } catch (_) { window.uiModule?.showToast?.('Lookout: could not dismiss', { speaker: 'lookout' }); return; }
  const was = (_state.suggestions || []).find(s => s.id === id);
  const sentHere = !!was?.sent_to_chat;
  const withdrew = !!was && (sentHere ? !!was.sent_waiting : was.status === 'sent');
  if (withdrew) Object.assign(was, { status: 'withdrawn', gone: 'you withdrew it' });
  else _state.suggestions = (_state.suggestions || []).filter(s => s.id !== id);
  _state.queued = (_state.queued || []).filter(n => n.id !== id);
  _render();
  renderStrip();
  if ((sentHere || withdrew) && sid === _sid) _load();
  try {
    window.uiModule?.undoToastFor?.(withdrew ? 'Withdrawn: the agent was not told' : 'Dismissed', () => _restore(sid, id), { speaker: 'lookout' });
  } catch (_) {}
}

async function _restore(sid, id) {
  try {
    await apiJson(API + '/api/lookout/' + encodeURIComponent(sid) + `/suggestions/${encodeURIComponent(id)}/restore`,
      { method: 'POST' });
  } catch (_) { window.uiModule?.showToast?.('Lookout: could not undo', { speaker: 'lookout' }); return; }
  if (sid === _sid) _load();
}

async function _sendHere(id) {
  if (!_sid) return;
  try {
    const out = await apiJson(API + '/api/lookout/send', { body: { target_session_id: _sid, source: { kind: 'chat', session_id: _sid, id } } });
    if (!out.ok) throw new ApiError(detailText(out, 'Lookout could not send it.'), 200, out);
    const s = (_state.suggestions || []).find(x => x.id === id);
    if (s) s.sent_to_chat = true;
    window.uiModule?.showToast?.('Lookout will pass it on with your next message', { speaker: 'lookout' });
    _sentFx();
  } catch (e) {
    window.uiModule?.showToast?.(errorText(e, 'Lookout could not send it.'), { speaker: 'lookout' });
  }
  _load();
}

const _done = new Map();
const DONE_UNDO = { task: (id) => '/api/todos/items/' + encodeURIComponent(id), memory: (id) => '/api/memory/' + encodeURIComponent(id) };

function _mergeSaved(sid, saved) {
  const cur = _done.get(sid) || [];
  const have = new Set(cur.map(d => d.key));
  const runs = new Map();
  for (const s of saved || []) {
    if (s && s.task_run && !have.has('run:' + s.task_run)) runs.set(s.task_run, (runs.get(s.task_run) || 0) + 1);
  }
  const grouped = [...runs].map(([run, n]) => ({ key: 'run:' + run, sid, auto: true, kind: 'task_run', id: run,
    open: null, noUndo: false, text: `${n} tasks created by Lookout` }));
  const add = grouped.concat((saved || []).filter(s => s && s.id && !s.task_run && !have.has(s.id)).map(s => ({
    key: s.id, sid, auto: true, kind: s.kind === 'lesson' ? 'lesson' : (s.kind === 'task' ? 'task' : 'memory'),
    id: String(s.memory_id || s.task_id || ''),
    open: s.open || (s.memory_id ? { kind: 'memory', id: String(s.memory_id) } : null),
    noUndo: !s.can_undo, text: s.message || 'Saved',
  })));
  if (add.length) _done.set(sid, [...add, ...cur].slice(0, 5));
}

async function _undoDone(sid, key) {
  const entry = (_done.get(sid) || []).find(d => d.key === key);
  if (!entry || entry.noUndo) return;
  let message = entry.kind === 'memory' ? 'Memory removed' : 'Task removed';
  if (entry.kind === 'task_run') {
    try {
      const m = await import('../tasks/taskRuns.js');
      message = m.undoText(await m.undoRun(entry.id));
    } catch (e) { window.uiModule?.showToast?.(errorText(e, 'Lookout could not undo it.'), { speaker: 'lookout' }); return; }
    _done.set(sid, (_done.get(sid) || []).filter(d => d.key !== key));
    window.uiModule?.showToast?.(message, { speaker: 'lookout' });
    _render();
    return;
  }
  try {
    const serverUndo = entry.kind === 'lesson' && entry.open?.kind !== 'memory';
    if (entry.kind === 'lesson' && !serverUndo) message = 'Memory removed';
    let out = {};
    try {
      out = serverUndo
        ? await apiJson(API + '/api/lookout/' + encodeURIComponent(sid) + '/suggestions/' + encodeURIComponent(key) + '/undo', { method: 'POST' })
        : await apiJson(API + DONE_UNDO[entry.kind === 'lesson' ? 'memory' : entry.kind](entry.id), { method: 'DELETE' });
    } catch (e) {
      if (serverUndo || e.status !== 404) throw e;
    }
    if (serverUndo) message = out.message || 'Undone';
    else if (entry.kind === 'lesson' || entry.auto) {
      apiJson(API + '/api/lookout/' + encodeURIComponent(sid) + '/suggestions/' + encodeURIComponent(key) + '/undo',
        { method: 'POST' }).catch((err) => {
        console.warn('[lookout] undo mark not saved', err);
        window.uiModule?.showError?.('Undone, but Lookout may still show it as done.');
      });
    }
  } catch (e) { window.uiModule?.showToast?.(errorText(e, 'Lookout could not undo it.'), { speaker: 'lookout' }); return; }
  if (entry.kind === 'task') window.dispatchEvent(new CustomEvent('outis:todos-changed'));
  _done.set(sid, (_done.get(sid) || []).filter(d => d.key !== key));
  window.uiModule?.showToast?.(message, { speaker: 'lookout' });
  _render();
}

async function _openDone(sid, key) {
  const entry = (_done.get(sid) || []).find(d => d.key === key);
  if (!entry) return;
  try {
    if (entry.kind === 'lesson') {
      if (entry.open?.kind === 'skill_revision') (await import('../agent/reviewUpdates.js?v=20261027b9')).openReviewUpdates('skills');
      else if (entry.open?.kind === 'memory' || !entry.open) window.memoryModule?.openMemory?.(entry.id);
      else window.lookoutPane?.openResult?.({ open: entry.open });
      return;
    }
    if (entry.kind === 'task_run') { (await import('../tasks/taskRuns.js')).openRecentChanges(); return; }
    if (entry.kind === 'task') (await import('../tasks/index.js?v=20261027b9')).openTodo(entry.id);
    else window.memoryModule?.openMemory?.(entry.id);
  } catch (_) { window.uiModule?.showToast?.('Could not open it', { speaker: 'lookout' }); }
}

async function _accept(id) {
  const s = (_state.suggestions || []).find(x => x.id === id);
  if (!s) return;
  let made = null;
  const card = document.querySelector(`#lookout-pane .lookout-card[data-id="${CSS.escape(id)}"]`);
  try {
    if (s.kind === 'persona') {
      await window.personaChooser?.select?.('persona:' + (s.payload || {}).persona);
    } else if (s.kind === 'file_chat') {
      if (!window.notebookJobs?.fileChat) throw new Error('wiki unavailable');
      await window.notebookJobs.fileChat({});
    } else if (s.kind === 'task') {
      const title = card?.querySelector('.lookout-task-title')?.value?.trim() || (s.payload || {}).title || s.text;
      const body = { title };
      const list = card?.querySelector('.lookout-task-list')?.value || (s.payload || {}).list;
      if (list) body.list = list;
      if ((s.payload || {}).due) body.due = s.payload.due;
      if ((s.payload || {}).notes) body.content = s.payload.notes;
      const row = await apiJson(API + '/api/todos/items', { body, fallback: 'Could not create the task' });
      if (row.id) made = { kind: 'task', id: String(row.id), text: `Task created: "${title}"` };
      window.dispatchEvent(new CustomEvent('outis:todos-changed'));
    }
    const out = await _api(`/suggestions/${encodeURIComponent(id)}/accept`, { method: 'POST' });
    s.status = out.status || 'accepted';
    if (s.kind === 'lesson') {
      const open = out.open || (out.memory_id ? { kind: 'memory', id: String(out.memory_id) } : null);
      made = { kind: 'lesson', id: String(out.memory_id || ''), open, noUndo: !out.can_undo, text: out.message || 'Saved' };
      if (open?.kind === 'skill_revision') {
        try { (await import('../agent/reviewUpdates.js?v=20261027b9')).openReviewUpdates('skills'); } catch (_) {}
      }
    }
    if (s.kind === 'memory' && out.memory_id && (out.memory_action || 'added') === 'added') {
      made = { kind: 'memory', id: String(out.memory_id), text: 'Saved to memory: ' + s.text };
    }
    if (made) {
      const sid = _sid;
      const entry = { ...made, key: id, sid };
      _done.set(sid, [entry, ...(_done.get(sid) || []).filter(d => d.key !== id)].slice(0, 5));
      const msg = s.kind === 'memory' ? (out.message || 'Saved to memory') : (s.kind === 'lesson' ? made.text : 'Task created');
      try {
        if (made.noUndo) window.uiModule?.showToast?.(msg, { speaker: 'lookout' });
        else window.uiModule?.undoToastFor?.(msg, () => _undoDone(sid, id), { speaker: 'lookout' });
      } catch (_) {}
    } else if (s.kind === 'memory') window.uiModule?.showToast?.(out.message || 'Saved to memory', { speaker: 'lookout' });
    else if (out.status === 'sent') { window.uiModule?.showToast?.('Lookout will pass it on with your next message', { speaker: 'lookout' }); _sentFx(); }
    else if (s.kind === 'task') window.uiModule?.showToast?.('Task created', { speaker: 'lookout' });
  } catch (e) {
    window.uiModule?.showToast?.(errorText(e, 'Lookout: that did not work'), { speaker: 'lookout' });
    return;
  }
  if (s.status !== 'sent') _state.suggestions = _state.suggestions.filter(x => x.id !== id);
  _render();
  if (s.status === 'sent') _load();
}


const RUN_REASON = {
  off: 'Lookout is off in Settings', incognito: 'Lookout does not look at incognito chats',
  auto_off: 'Automatic reviews are off in Settings',
  empty: 'Nothing to review yet', running: 'Lookout is already reviewing this chat',
  busy: 'Wait for the answer to finish',
};

async function _runNow({ quiet = false } = {}) {
  if (!_sid) { if (!quiet) window.uiModule?.showToast?.('Start a chat first', { speaker: 'lookout' }); return; }  // Never silent
  try {
    const out = await _api('/run', { method: 'POST', body: { incognito: _incognito() } });
    if (out.started) {
      _state.running = true;
      _poll();
    } else if (out.reason === 'running') {
      _state.running = true;
      _poll();
    } else if (!quiet) {
      window.uiModule?.showToast?.(RUN_REASON[out.reason] || 'Lookout could not start', { speaker: 'lookout' });
    }
  } catch (_) { if (!quiet) window.uiModule?.showToast?.('Lookout: could not start a review', { speaker: 'lookout' }); }
  _render();
  if (!_paneOnChat()) _openPane();
}

async function _ask(question) {
  const q = String(question || '').trim();
  if (!_sid && q) { window.uiModule?.showToast?.('Start a chat first', { speaker: 'lookout' }); return; }  // Never silent
  if (!_sid || !q || _asking) return;
  if (_incognito()) { window.uiModule?.showToast?.(RUN_REASON.incognito, { speaker: 'lookout' }); return; }
  _asking = true;
  _askDraft = q;
  const sid = _sid;
  _askErrors.delete(sid);
  if (!_paneOnChat()) _openPane(); else _refreshPane();
  try {
    const out = await _api('/ask', { method: 'POST', body: { question: q, incognito: _incognito() } });
    if (out.ok && out.suggestion) {
      _state.suggestions = [...(_state.suggestions || []), out.suggestion];
      _seen.add(out.suggestion.id);
      _askDraft = '';
    } else {
      _askErrors.set(sid, { question: q, error: out.error || 'Lookout could not answer' });
      window.uiModule?.showToast?.(out.error || 'Lookout could not answer', { speaker: 'lookout' });
    }
  } catch (e) {
    // Lost request (proxy timeout) says so in the pane too
    _askErrors.set(sid, { question: q, error: e });
    window.uiModule?.showToast?.('Lookout: could not ask', { speaker: 'lookout' });
  } finally {
    _asking = false;
  }
  _render();
}


async function _load() {
  if (!_sid) { _state = { suggestions: [], queued: [], enabled: true }; _render(); renderStrip(); return; }
  const sid = _sid;
  try {
    const st = await _api('');
    if (sid !== _sid) return;
    const had = new Set((_state.queued || []).map(n => n.id));
    if (_loadedSid === sid && (st.queued || []).some(n => n.sender === 'lookout' && !had.has(n.id))) _sentFx();
    _loadedSid = sid;
    _state = st;
    _mergeSaved(sid, st.saved);
    renderStrip();
    window.turnStatus?.setLookout?.(sid, { running: !!st.running, label: st.running_label || '' });
  } catch (_) { return; }
  if (_busy()) {
    if (_host && _host.hidden && _sid && _state.enabled !== false) _host.hidden = false;
    if (document.visibilityState !== 'hidden') _refreshPane();
    return;
  }
  _render();
}

/** Backstop read while a review runs; its start / end arrive as `status` pings (lookout_review). */
function _poll(ms = POLL_MS) {
  clearTimeout(_pollTimer);
  _pollTimer = setTimeout(async () => {
    await _load();
    if (_state.running) _poll();
  }, ms);
}

const _pinged = liveDebounce(() => { _checkSession(); _load().then(() => { if (_state.running) _poll(); }); }, PING_MS);
function _onStatus(ping) {
  if (!_sid) return;
  if (ping.resync || (liveTouches(ping, _sid) && (!(ping.what || []).length || (ping.what || []).includes(PING_WHAT)))) _pinged();
}

async function _tick() {
  if (!_sid || _state.enabled === false || _state.muted) return;
  if (!(await tabsOnce('lookout-tick:' + _sid, TICK_ONCE_MS))) { _poll(); return; }
  try {
    const out = await _api('/tick', { method: 'POST', body: { incognito: _incognito() } });
    if (out.started || out.reason === 'running') { _state.running = true; _poll(); _refreshPane(); }
  } catch (_) {}
}

function _onBusyChange(e) {
  _checkSession();
  clearTimeout(_idleTimer);
  clearTimeout(_busyTimer);
  if (e?.detail?.active) {
    if ((_state.queued || []).length) { _state.queued = []; renderStrip(); }
    _busyTimer = setTimeout(() => { if (_busy()) { _tick(); _load(); _poll(); } }, BUSY_TICK_MS);
    return;
  }
  _idleTimer = setTimeout(() => {
    if (!_busy()) { _load(); _tick(); }
  }, IDLE_DELAY_MS);
}

function _checkSession() {
  const sid = _currentSid();
  if (sid === _sid) return;
  _sid = sid;
  _seen = new Set();
  _told = null;
  _state = { ..._state, queued: [] };
  renderStrip();
  _load();
}

function _followTurn() {
  if (!_sid) return;
  _state.running = true;
  _load();
  _poll();
}

function _nudge() {
  if (!_avatar || _state.muted) return;
  _sentFx();
}

let _sentTimer = 0;
function _sentFx() {
  if (!_avatar) return;
  _avatar.classList.remove('lookout-sent', 'lookout-nudge');
  void _avatar.offsetWidth;
  _avatar.classList.add('lookout-sent');
  clearTimeout(_sentTimer);
  _sentTimer = setTimeout(() => _avatar?.classList.remove('lookout-sent'), 900);
}

export function initLookout() {
  if (window.lookout) return;
  _build();
  window.lookout = {
    refresh: _load, tick: _tick, orient: _orient, runNow: _runNow, ask: _ask, sendToChat,
    chatView: _chatView, accept: _accept, dismiss: _dismiss, toggleMute: _toggleMute, sendHere: _sendHere,
    askDraft: () => _askDraft, setAskDraft: (v) => { _askDraft = String(v || ''); },
    nudge: _nudge, followTurn: _followTurn, sentFx: _sentFx,
    undoDone: (key) => _undoDone(_sid, key), openDone: (key) => _openDone(_sid, key),
  };
  registerStripChips(_noteChips);
  window.addEventListener('outis:chat-busy-change', _onBusyChange);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') _refreshPane();
  });
  window.addEventListener('outis:chat-switched', () => setTimeout(_checkSession, 0));
  window.addEventListener('outis:autonomy', () => _checkSession());
  try { liveSubscribe('status', _onStatus); } catch (_) { /* no feed */ }
  _checkSession();
}

export default { initLookout, sendToChat };
