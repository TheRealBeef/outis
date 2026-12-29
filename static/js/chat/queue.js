import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from './sessions.js';
import chatRenderer from './renderer.js?v=20261027b9';
import fileHandlerModule from './fileHandler.js?v=20261027b9';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { esc as _escapeQueueText } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { clamp } from '../ui/widgets/placement.js';
import { REFUSED, chatState } from './chatState.js';
import { _pendingPlanButton, handleSlashCommand, isCommand, sendKeepingDraft } from './turn/support.js';
import { commandRuns } from './drafts.js';
import { _streamGenerations, chatTurnLive, chatRunGoesOn } from './streamRegistry.js';
import { handleChatSubmit } from './turn/submit.js';
import { attached as attachedQuestion, replyWhileRunning } from '../questions/pending.js';

export const _queuedAgentRequests = [];
let _queuedDrainTimer = null;
const _sendingNow = new Set();
const SEND_NOW_WAIT_MS = 20000;
let _commandRunning = false;
let _queuedBubbleHost = null;
let _queueRefreshSeq = 0;
const _queueHeldByStop = new Set();
let _queuedToastText = '';
const _QUEUE_EDIT_ICON = svgIcon('square-pen', { size: 11 });
const _QUEUE_REMOVE_ICON = svgIcon('x', { size: 11 });
const _QUEUE_PILL_ICON = svgIcon('play-filled', { size: 8 });

export function _queuedSessionId() {
  try { return sessionModule?.getCurrentSessionId?.() || ''; } catch (_) { return ''; }
}

function _ensureQueuedBubbleHost() {
  const chatBox = document.getElementById('chat-history');
  if (!chatBox) return null;
  if (_queuedBubbleHost && _queuedBubbleHost.isConnected) return _queuedBubbleHost;
  let host = document.getElementById('chat-queued-bubble-host');
  if (!host) {
    host = document.createElement('div');
    host.id = 'chat-queued-bubble-host';
    host.className = 'chat-queued-bubble-host';
  }
  chatBox.appendChild(host);
  _queuedBubbleHost = host;
  return host;
}

function _dropEmptyQueuedHost() {
  if (_queuedBubbleHost && !_queuedBubbleHost.children.length) {
    _queuedBubbleHost.remove();
    _queuedBubbleHost = null;
  }
}

function _turnAwaitsAnswer() {
  const box = document.getElementById('chat-history');
  if (!box) return false;
  if (box.querySelector('.ask-user-card:not(.ask-user-answered):not(.plan-card):not(.qcard-nonblocking)')) return true;
  return !!_pendingPlanButton(true);
}

function _queuedPillHtml(waits, back = false) {
  if (back) return `<span class="queued-pill queued-pill-waits" title="You stopped the turn: it comes back to the message box, not sent">${_QUEUE_PILL_ICON}Back to your box</span>`;
  return waits
    ? `<span class="queued-pill queued-pill-waits" title="Sent after you answer the card above">${_QUEUE_PILL_ICON}Waits for your answer</span>`
    : `<span class="queued-pill" title="The agent gets it at its next step (a long tool finishes first)">${_QUEUE_PILL_ICON}Queued</span>`;
}

export function _syncQueuedHints() {
  const waits = !chatState.isStreaming && !chatState._sendInFlight && _turnAwaitsAnswer();
  for (const item of _queuedAgentRequests) {
    const pill = item.el && item.el.querySelector('.queued-pill');
    if (!pill || item.back || pill.classList.contains('queued-pill-waits') === waits) continue;
    pill.outerHTML = _queuedPillHtml(waits);
  }
}

function _createQueuedBubble(item) {
  const host = _ensureQueuedBubbleHost();
  if (!host) return null;
  const wrap = document.createElement('div');
  wrap.className = 'msg msg-user msg-user-queued';
  wrap.dataset.queueId = item.id;
  wrap.title = 'Queued: the agent gets it at its next step. Click to stop and send it now';
  wrap.innerHTML = `<div class="role">You ${_queuedPillHtml(false, !!item.back)}`
    + `<span class="queued-actions">`
    + `<button type="button" class="queued-action" data-queue-action="edit" title="Edit" aria-label="Edit queued message">${_QUEUE_EDIT_ICON}</button>`
    + `<button type="button" class="queued-action" data-queue-action="remove" title="Remove" aria-label="Remove queued message">${_QUEUE_REMOVE_ICON}</button>`
    + `</span></div><div class="body">${_escapeQueueText(item.message)}</div>`;
  wrap.addEventListener('click', (ev) => {
    const action = ev.target && ev.target.closest && ev.target.closest('[data-queue-action]');
    if (action) {
      ev.stopPropagation();
      if (action.dataset.queueAction === 'edit') _editQueuedRequest(item.id);
      else _removeQueuedRequest(item.id);
      return;
    }
    if (ev.target && ev.target.closest && ev.target.closest('button, a, textarea, input')) return;
    if (wrap.classList.contains('queued-editing')) return;
    _promoteQueuedRequest(item.id);
  });
  host.appendChild(wrap);
  uiModule.scrollHistory();
  return wrap;
}

function _forgetQueuedItem(id) {
  const idx = _queuedAgentRequests.findIndex(item => item.id === id);
  if (idx < 0) return null;
  const [item] = _queuedAgentRequests.splice(idx, 1);
  if (item && item.el && item.el.parentNode) item.el.remove();
  _dropEmptyQueuedHost();
  return item;
}

function _queueConflict(err, sid) {
  if (err && err.status === 409) {
    try { uiModule.showToast('Already sent to the agent'); } catch (_) {}
    _refreshQueue(sid);
    return true;
  }
  return false;
}

async function _removeQueuedRequest(id) {
  const item = _queuedAgentRequests.find(entry => entry.id === id);
  if (!item) return;
  const sid = item.sessionId;
  try {
    await apiJson(`${chatState.API_BASE}/api/chat/queue/${encodeURIComponent(sid)}/${encodeURIComponent(id)}`, { method: 'DELETE' });
  } catch (err) {
    if (!_queueConflict(err, sid)) uiModule.showError?.('Could not remove the queued message: ' + (err?.message || err));
    return;
  }
  _forgetQueuedItem(id);
  uiModule.undoToastFor('Queued message removed', () => { _undoQueuedRemove(sid, item.message, { back: !!item.back }); });
}

function _undoQueuedRemove(sid, message, { back = false } = {}) {
  const here = sid === _queuedSessionId();
  if (here && !chatTurnLive(sid)) { _returnTextsToComposer([message]); return; }
  _addQueuedItem(sid, message, { back }).catch(err => {
    if (sid === _queuedSessionId()) _returnTextsToComposer([message]);
    try { uiModule.showError && uiModule.showError('Could not queue the message again: ' + (err?.message || err)); } catch (_) {}
  });
}

function _editQueuedRequest(id) {
  const item = _queuedAgentRequests.find(entry => entry.id === id);
  const wrap = item && item.el;
  const body = wrap && wrap.querySelector('.body');
  if (!body || wrap.classList.contains('queued-editing')) return;
  wrap.classList.add('queued-editing');
  const field = document.createElement('textarea');
  field.className = 'queued-edit';
  field.value = item.message;
  field.rows = clamp(item.message.split('\n').length, 2, 8);
  field.setAttribute('aria-label', 'Edit queued message');
  body.replaceChildren(field);
  field.focus();
  field.setSelectionRange(field.value.length, field.value.length);
  let finished = false;
  // Enter/Escape refocus chip's Edit button.
  const finish = async (save, byKey = false) => {
    if (finished) return;
    finished = true;
    wrap.classList.remove('queued-editing');
    const text = field.value.trim();
    const refocus = () => {
      if (!byKey) return;
      const btn = wrap.isConnected && wrap.querySelector('[data-queue-action="edit"]');
      if (btn) btn.focus();
    };
    if (!save || !text || text === item.message) {
      body.textContent = item.message;
      refocus();
      return;
    }
    body.textContent = text;
    refocus();
    try {
      const data = await apiJson(`${chatState.API_BASE}/api/chat/queue/${encodeURIComponent(item.sessionId)}/${encodeURIComponent(id)}`, {
        method: 'PATCH', body: { text },
      });
      item.message = String(data?.item?.text || text);
      body.textContent = item.message;
    } catch (err) {
      body.textContent = item.message;
      if (!_queueConflict(err, item.sessionId)) uiModule.showError?.('Could not edit the queued message: ' + (err?.message || err));
    }
  };
  field.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); finish(true, true); }
    else if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); finish(false, true); }
  });
  field.addEventListener('blur', () => finish(true));
  field.addEventListener('click', ev => ev.stopPropagation());
}

function _mirrorQueuedItem(sid, raw) {
  const message = String(raw?.text || '').trim();
  if (!message || !raw?.id) return null;
  const existing = _queuedAgentRequests.find(entry => entry.id === raw.id);
  if (existing) return existing;
  const item = { id: String(raw.id), message, createdAt: Number(raw.created_at || 0) * 1000 || Date.now(), sessionId: sid, el: null, back: !!raw.back };
  if (sid === _queuedSessionId()) {
    document.querySelectorAll('#chat-history .msg-user-steer').forEach(el => {
      if (el.dataset.steerId === item.id) el.remove();
    });
    item.el = _createQueuedBubble(item);
  }
  _queuedAgentRequests.push(item);
  return item;
}

async function _addQueuedItem(sid, message, { back = false } = {}) {
  const payload = back ? { text: message, back: true } : { text: message };
  const data = await apiJson(`${chatState.API_BASE}/api/chat/queue/${encodeURIComponent(sid)}`, { method: 'POST', body: payload });
  sessionModule?.noteUserWrote?.(sid);
  const item = _mirrorQueuedItem(sid, data.item);
  _syncQueuedHints();
  return item;
}

export async function _refreshQueue(sid = _queuedSessionId()) {
  if (!sid) return;
  const seq = ++_queueRefreshSeq;
  let items;
  try {
    items = (await apiJson(`${chatState.API_BASE}/api/chat/queue/${encodeURIComponent(sid)}`)).items || [];
  } catch (_) { return; }
  if (seq !== _queueRefreshSeq) return;
  for (let i = _queuedAgentRequests.length - 1; i >= 0; i -= 1) {
    const entry = _queuedAgentRequests[i];
    if (entry.sessionId !== sid) continue;
    if (entry.el && entry.el.parentNode) entry.el.remove();
    _queuedAgentRequests.splice(i, 1);
  }
  _dropEmptyQueuedHost();
  if (sid !== _queuedSessionId()) return;
  items.filter(raw => raw && raw.status === 'queued').forEach(raw => _mirrorQueuedItem(sid, raw));
  _syncQueuedHints();
}

// Claim (atomic take) all waiting items of chat.
async function _claimQueued(sid = _queuedSessionId()) {
  if (!sid) return null;
  let items = [];
  try {
    items = (await apiJson(`${chatState.API_BASE}/api/chat/queue/${encodeURIComponent(sid)}/claim`, { method: 'POST' })).items || [];
  } catch (err) {
    console.warn('queue claim failed', err);
    return null;
  }
  for (let i = _queuedAgentRequests.length - 1; i >= 0; i -= 1) {
    const entry = _queuedAgentRequests[i];
    if (entry.sessionId !== sid) continue;
    if (entry.el && entry.el.parentNode) entry.el.remove();
    _queuedAgentRequests.splice(i, 1);
  }
  _dropEmptyQueuedHost();
  return items.map(raw => String(raw?.text || '').trim()).filter(Boolean);
}

export function _renderSteerTaken(json, anchor = null) {
  const items = Array.isArray(json?.items) ? json.items : [];
  const ids = new Set((Array.isArray(json?.ids) ? json.ids : items.map(i => i.id)).map(String));
  ids.forEach(id => _forgetQueuedItem(id));
  const box = document.getElementById('chat-history');
  if (!box) return;
  for (const raw of items) {
    if (!raw || !String(raw.text || '').trim()) continue;
    const id = String(raw.id || '');
    if (id && Array.from(box.querySelectorAll('.msg-user-steer')).some(el => el.dataset.steerId === id)) continue;
    const node = chatRenderer.buildSteerBubble(raw);
    if (anchor && anchor.parentNode === box) box.insertBefore(node, anchor);
    else box.appendChild(node);
  }
  uiModule.scrollHistory();
}

export async function _returnQueuedToComposer(sid = _queuedSessionId()) {
  if (!sid || sid !== _queuedSessionId()) return false;
  // stopped stream must not drain them
  _queueHeldByStop.add(sid);
  let texts;
  try { texts = await _claimQueued(sid); } finally { _queueHeldByStop.delete(sid); }
  if (!texts || !texts.length) return false;
  if (_queuedToastText) { uiModule.hideToast?.(_queuedToastText); _queuedToastText = ''; }
  if (sid !== _queuedSessionId()) {
    await _requeueTexts(sid, texts, { back: true });
    return false;
  }
  const input = uiModule.el('message');
  if (!input) return false;
  const joined = texts.join('\n');
  const typed = String(input.value || '').trim();
  input.value = typed ? `${joined}\n${typed}` : joined;
  input.disabled = false;
  input.dispatchEvent(new Event('input', { bubbles: true }));
  if (uiModule.autoResize) uiModule.autoResize(input);
  try { window._updateSendBtnIcon && window._updateSendBtnIcon(); } catch (_) {}
  return true;
}

const _sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const _SENDING_NOW_TOAST = 'Sending queued request now';

// A queue error replaces the queue's own toasts (they would hold it back and cover the chip).
function _queueError(msg) {
  try {
    if (_queuedToastText) { uiModule.hideToast?.(_queuedToastText); _queuedToastText = ''; }
    uiModule.hideToast?.(_SENDING_NOW_TOAST);
    uiModule.showError && uiModule.showError(msg);
  } catch (_) {}
}

/** Run a slash command once. true = done, 'refused' = not now (it said why), false = plain text for the agent. */
async function _runCommand(text) {
  if (!isCommand(text)) return false;
  commandRuns(true);
  try { return await handleSlashCommand(text); }
  catch (err) { console.warn('slash command failed', err); return REFUSED; }
  finally { commandRuns(false); }
}

// Claimed texts start a turn in their own chat, or go back to its queue with an error; never dropped.
// A slash command leaves the queue either way: a refused one is in the box again.
async function _sendClaimed(sid, claimed, { what = 'The queued message' } = {}) {
  const texts = [];
  for (const text of claimed) {
    const done = sid === _queuedSessionId() && await _runCommand(text);
    if (done === REFUSED) _returnTextsToComposer([text]);
    else if (!done) texts.push(text);
  }
  if (!texts.length) return true;
  const message = texts.join('\n\n');
  let sent = false;
  if (sid === _queuedSessionId() && !chatTurnLive(sid) && uiModule.el('message')) {
    const gen0 = _streamGenerations.get(sid) || 0;
    let settled = null;
    sendKeepingDraft(message).then(ok => { settled = !!ok; }, () => { settled = false; });
    while (settled === null && (_streamGenerations.get(sid) || 0) === gen0) await _sleep(40);
    sent = (_streamGenerations.get(sid) || 0) !== gen0 || settled === true;
  }
  if (sent) return true;
  await _requeueTexts(sid, texts);
  if (sid === _queuedSessionId()) await _refreshQueue(sid);
  _queueError(`${what} was not sent; it is back in the queue.`);
  return false;
}

async function _promoteQueuedRequest(id) {
  const item = _queuedAgentRequests.find(entry => entry.id === id);
  if (!item || _sendingNow.has(item.sessionId)) return;
  const sid = item.sessionId;
  _sendingNow.add(sid);
  try {
    const texts = await _claimQueued(sid);
    if (!texts) {
      await _refreshQueue(sid);
      _queueError('Could not send the queued message now; it stays queued.');
      return;
    }
    if (!texts.length) { await _refreshQueue(sid); return; }
    if (chatTurnLive(sid)) {
      try { uiModule.showToast && uiModule.showToast(_SENDING_NOW_TOAST); } catch (_) {}
      if (chatState.isStreaming && sid === _queuedSessionId()) {
        window.__outisQueueStreamingSubmit = 0;
        await handleChatSubmit({ preventDefault() {} }).catch(err => console.warn('stop for send now failed', err));
      }
      const until = Date.now() + SEND_NOW_WAIT_MS;
      while (chatTurnLive(sid) && sid === _queuedSessionId() && Date.now() < until) await _sleep(150);
    }
    await _sendClaimed(sid, texts);
  } finally {
    _sendingNow.delete(sid);
  }
}

function _queueAgentRequest(message) {
  const msg = String(message || '').trim();
  const sid = _queuedSessionId();
  if (!msg || !sid) return false;
  _addQueuedItem(sid, msg).then(() => {
    const count = _queuedAgentRequests.filter(item => item.sessionId === sid).length;
    _queuedToastText = count === 1 ? 'Queued: the agent gets it at its next step' : `${count} messages queued`;
    try { uiModule.showToast && uiModule.showToast(_queuedToastText); } catch (_) {}
  }).catch(err => {
    const input = uiModule.el('message');
    if (input && sid === _queuedSessionId()) {
      const typed = String(input.value || '').trim();
      input.value = typed ? `${msg}\n${typed}` : msg;
      input.dispatchEvent(new Event('input', { bubbles: true }));
    }
    try { uiModule.showError && uiModule.showError('Could not queue the message: ' + (err?.message || err)); } catch (_) {}
  });
  return true;
}

export function queueStreamingComposerRequest() {
  // Only while this chat's own turn runs here (own send or reattached reader), never on another chat's flag
  if (!chatRunGoesOn(_queuedSessionId())) return false;
  const queuedInput = uiModule.el('message');
  const queuedText = (queuedInput && queuedInput.value || '').trim();
  if (!queuedText) return false;
  if (fileHandlerModule.getPendingCount && fileHandlerModule.getPendingCount()) {
    try { uiModule.showError && uiModule.showError('Finish the current response before queueing messages with attachments.'); } catch (_) {}
    return true;
  }
  if (attachedQuestion()) {
    const answerSid = _queuedSessionId();
    replyWhileRunning(queuedText).then((ok) => {
      if (!ok) { try { uiModule.showError && uiModule.showError('The answer was not sent.'); } catch (_) {} return; }
      _refreshQueue(answerSid);
      queuedInput.value = '';
      queuedInput.dispatchEvent(new Event('input', { bubbles: true }));
      if (uiModule.autoResize) uiModule.autoResize(queuedInput);
    });
    return true;
  }
  const cleared = () => {
    queuedInput.value = '';
    queuedInput.dispatchEvent(new Event('input', { bubbles: true }));
    if (uiModule.autoResize) uiModule.autoResize(queuedInput);
    try { window._updateSendBtnIcon && window._updateSendBtnIcon(); } catch (_) {}
  };
  if (isCommand(queuedText)) {  // never for the agent: run it now
    if (_commandRunning) return true;
    _commandRunning = true;
    _runCommand(queuedText).then((done) => {
      const same = queuedInput.value.trim() === queuedText;
      if (done === REFUSED) return;
      if (done || _queueAgentRequest(queuedText)) { if (same) cleared(); }
    }).finally(() => { _commandRunning = false; });
    return true;
  }
  if (_queueAgentRequest(queuedText)) cleared();
  return true;
}

export function _drainQueuedAgentRequests() {
  const sid = _queuedSessionId();
  if (!sid || chatTurnLive(sid) || _sendingNow.has(sid) || _queueHeldByStop.has(sid)) return;
  if (_queuedDrainTimer) return;
  _queuedDrainTimer = setTimeout(async () => {
    _queuedDrainTimer = null;
    const current = _queuedSessionId();
    if (current !== sid || chatTurnLive(sid) || _sendingNow.has(sid) || _queueHeldByStop.has(sid)) return;
    await _refreshQueue(sid);
    if (!_queuedAgentRequests.some(item => item.sessionId === sid)) return;
    if (_queuedAgentRequests.some(item => item.sessionId === sid && item.back)) {
      if (_queuedSessionId() === sid) await _returnQueuedToComposer(sid);
      return;
    }
    if (_turnAwaitsAnswer()) { _syncQueuedHints(); return; }
    if (chatTurnLive(sid) || _sendingNow.has(sid) || _queuedSessionId() !== sid || _queueHeldByStop.has(sid)) return;
    const texts = await _claimQueued(sid);
    if (!texts || !texts.length) return;
    if (_queuedSessionId() !== sid) {
      await _requeueTexts(sid, texts);
      return;
    }
    await _sendClaimed(sid, texts, { what: 'The next queued message' });
  }, 180);
}

function _returnTextsToComposer(texts) {
  const input = uiModule.el('message');
  if (!input || !texts.length) return;
  const typed = String(input.value || '').trim();
  input.value = typed ? `${texts.join('\n')}\n${typed}` : texts.join('\n');
  input.dispatchEvent(new Event('input', { bubbles: true }));
  if (uiModule.autoResize) uiModule.autoResize(input);
  try { window._updateSendBtnIcon && window._updateSendBtnIcon(); } catch (_) {}
}

async function _requeueTexts(sid, texts, { back: asBack = false } = {}) {
  const lost = [];
  for (const text of texts) {
    try { await apiJson(`${chatState.API_BASE}/api/chat/queue/${encodeURIComponent(sid)}`, { method: 'POST', body: asBack ? { text, back: true } : { text } }); }
    catch (_) { lost.push(text); }
  }
  const back = texts.length - lost.length;
  if (!lost.length) return back;
  if (sid === _queuedSessionId()) { _returnTextsToComposer(lost); return back; }
  try {
    uiModule.showError && uiModule.showError(`Could not put ${lost.length} queued message${lost.length === 1 ? '' : 's'} back: ${lost.join(' / ').slice(0, 200)}`);
  } catch (_) {}
  return back;
}
