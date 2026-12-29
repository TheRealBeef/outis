import Storage from '../../ui/boot/storage.js';
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../sessions.js';
import chatRenderer from '../renderer.js?v=20261027b9';
import { prevChatSibling } from '../tail.js';
import chatStream from '../stream.js?v=20261027b9';
import fileHandlerModule from '../fileHandler.js?v=20261027b9';
import { slashCommands } from '../../ui/boot/lazyModules.js';
import { icon as svgIcon, CONCEPT } from '../../ui/widgets/icons.js';
import { chatState } from '../chatState.js';
import ticker from '../../ui/widgets/ticker.js';
import { handleChatSubmit } from './submit.js';
import { _syncQueuedHints } from '../queue.js';
import { _startStallWatchdog, _stopStallWatchdog } from '../streamControl.js';

export const { initSlashCommands, isCommand } = slashCommands;
export const handleSlashCommand = (...a) => slashCommands.handleSlashCommand(...a);
export function _webToggleOn() {
const chk = document.getElementById('web-toggle');
return !!(chk && chk.checked) && !document.getElementById('web-toggle-btn')?.classList.contains('tool-off');
}

export function _showActionError(err, fallback) {
import('../../ui/widgets/panelStates.js')
  .then(m => uiModule?.showError?.(m.errorText(err, fallback)))
  .catch(() => uiModule?.showError?.(fallback));
}

export const RESEARCH_TIMEOUT_MS = 360000;
export const DEFAULT_TIMEOUT_MS = 120000;
export const RUN_ID_ABORT_GRACE_MS = 2000;

const STALL_THRESHOLD_MS = 60000;

export function _submitToolApprovalWhenIdle(approvalId) {
  if (
    !chatState._pendingToolApproval
    || chatState._pendingToolApproval.approval_id !== approvalId
  ) return;
  if (chatState.isStreaming || chatState._sendInFlight) {
    setTimeout(() => _submitToolApprovalWhenIdle(approvalId), 120);
    return;
  }
  const input = document.getElementById('message');
  if (input) {
    chatState._pendingToolApproval.draft = input.value || '';
  }
  handleChatSubmit({ preventDefault() {} }).catch(err => console.error('approval send failed', err));
}

export async function _resumeElsewhere(sessionId, kind, id) {
  const fd = new FormData();
  fd.append('message', '');
  fd.append('session', sessionId);
  fd.append('mode', 'agent');
  fd.append('resume_kind', kind);
  fd.append('resume_id', id);
  let resumed = false;
  try {
    const res = await fetch(`${chatState.API_BASE}/api/chat_stream`, { method: 'POST', body: fd, credentials: 'same-origin' });
    if (res.ok && res.body) {
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        if (!resumed && decoder.decode(value, { stream: true }).includes('"card_resumed"')) {
          resumed = true;
          sessionModule?.markStreaming?.(sessionId);
        }
      }
    }
  } catch (err) {
    console.warn('card resume elsewhere failed', err);
  }
  if (resumed) sessionModule?.markStreamComplete?.(sessionId);
}

export function _setForegroundChatBusy(active) {
  try {
    window.__outisChatBusy = !!active;
    window.__outisChatBusyUntil = active ? Date.now() + 120000 : Date.now() + 1200;
    window.dispatchEvent(new CustomEvent('outis:chat-busy-change', { detail: { active: !!active } }));
  } catch (_) {}
}
let _draftMentionsAfterSend = null;
export function _restoreDraftMentions(input) {
  const held = _draftMentionsAfterSend;
  _draftMentionsAfterSend = null;
  if (!input || !held || !held.length) return;
  const value = input.value || '';
  input._entityMentions = held.filter(m => value.slice(m.start, m.end) === `@${m.name}`);
  input._entityMentionPrev = value;
}
let _filesAfterSend = null;
export function _createChatSendPerf() {
  const started = (performance && performance.now) ? performance.now() : Date.now();
  let last = started;
  let reported = false;
  const stages = [];
  const now = () => (performance && performance.now) ? performance.now() : Date.now();
  return {
    mark(name) {
      const t = now();
      stages.push({ name, delta_ms: Math.round(t - last), at_ms: Math.round(t - started) });
      last = t;
    },
    report(extra) {
      if (reported) return;
      const total = Math.round(now() - started);
      const slowStage = stages.some(s => (s.delta_ms || 0) >= 1500);
      if (total < 1500 && !slowStage) return;
      reported = true;
      const payload = JSON.stringify({
        type: 'chat_send',
        total_ms: total,
        stages,
        extra: extra || '',
        session: sessionModule && sessionModule.getCurrentSessionId ? sessionModule.getCurrentSessionId() : '',
      });
      try {
        if (navigator.sendBeacon) {
          navigator.sendBeacon(`${chatState.API_BASE}/api/client-perf`, new Blob([payload], { type: 'application/json' }));
          return;
        }
      } catch (_) {}
      try {
        fetch(`${chatState.API_BASE}/api/client-perf`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: payload,
          keepalive: true,
          credentials: 'same-origin',
        }).catch(() => {});
      } catch (_) {}
    }
  };
}

export function _hashSessionCandidate() {
  try {
    const hashId = String(window.location.hash || '').replace(/^#/, '').trim();
    if (!hashId) return '';
    if (/^(document|note|image|email|event|automation|skill|research)-/.test(hashId) || /^open=(notes&note=|library(&|$)|lookout(&|$))/.test(hashId)) return '';
    return hashId;
  } catch (_) {
    return '';
  }
}

export async function _adoptOpenedSessionBeforeAutoCreate() {
  if (!sessionModule || !sessionModule.getCurrentSessionId || sessionModule.getCurrentSessionId()) return true;
  // Explicit New Chat: don't adopt stale session.
  if (sessionModule.hasPendingChat && sessionModule.hasPendingChat()) return false;
  const activeRowId = document.querySelector('.list-item.active-session[data-session-id], .session-item.active[data-session-id]')?.dataset?.sessionId || '';
  const hashId = _hashSessionCandidate();
  const lastSelectedId = String(window.__outisLastSelectedSessionId || '').trim();
  const targetId = activeRowId || hashId || lastSelectedId;
  if (!targetId) return false;
  try {
    if (sessionModule.selectSession) {
      await sessionModule.selectSession(targetId, { showLoading: false, keepText: true });
    } else if (sessionModule.setCurrentSessionId) {
      sessionModule.setCurrentSessionId(targetId);
    }
    return !!(sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId());
  } catch (_) {
    return false;
  }
}

export const _AUTO_NUDGE_CAP = 3;

export var _shortModel = chatRenderer.shortModel;
export var _modelRouteLabel = chatRenderer.modelRouteLabel;
var _sameModelName = chatRenderer.sameModelName;
export var _applyModelColor = chatRenderer.applyModelColor;
export function _setRoleModelLabel(roleEl, requestedModel, actualModel, opts) {
  if (!roleEl) return;
  opts = opts || {};
  const tsSpan = roleEl.querySelector('.role-timestamp');
  const req = requestedModel || actualModel || '';
  const actual = actualModel || requestedModel || '';
  let label = _modelRouteLabel(
    req,
    actual,
    opts.requestedEndpointLabel,
    opts.actualEndpointLabel,
    opts.requestedEndpointId,
    opts.actualEndpointId,
  );
  if (opts.suffix) label += ' (' + opts.suffix + ')';
  if (opts.characterName) label = opts.characterName;
  roleEl.textContent = label + ' ';
  _applyModelColor(roleEl, actual || req);
  const endpointChanged = Boolean(
    opts.requestedEndpointId
    && opts.actualEndpointId
    && opts.requestedEndpointId !== opts.actualEndpointId
  );
  if (req && actual && (!_sameModelName(req, actual) || endpointChanged)) {
    roleEl.title = req + ' -> ' + actual
      + (endpointChanged ? ' (' + opts.requestedEndpointLabel + ' -> ' + opts.actualEndpointLabel + ')' : '')
      + (opts.reason ? ': ' + opts.reason : '');
  } else if (!opts.reason) {
    roleEl.removeAttribute('title');
  }
  if (tsSpan) roleEl.appendChild(tsSpan);
}

export function _bestKnownStreamModel(routeSnapshot) {
  try {
    const current = sessionModule.getCurrentModel ? sessionModule.getCurrentModel() : '';
    if (current) return current;
  } catch (_) {}
  try {
    const pending = sessionModule.getPendingChat && sessionModule.getPendingChat();
    if (pending && pending.modelId) return pending.modelId;
  } catch (_) {}
  try {
    const lastPicked = window.__outisLastPickedRoute || null;
    if (lastPicked && lastPicked.model && Date.now() - (lastPicked.picked_at || 0) < 10 * 60 * 1000) {
      return lastPicked.model;
    }
  } catch (_) {}
  if (routeSnapshot && routeSnapshot.model) return routeSnapshot.model;
  const dc = window.__outisDefaultChat || Storage.getJSON('outis-default-chat-cache', null);
  if (dc && dc.model) return dc.model;
  return '';
}
export const _researchingStreamIds = new Set();
export function _clearResearchTimer() {
  if (chatState._researchTimerInterval) { clearInterval(chatState._researchTimerInterval); chatState._researchTimerInterval = null; }
  if (chatState._researchTimerEl) { chatState._researchTimerEl.remove(); chatState._researchTimerEl = null; }
  if (chatState._researchSynapse) {
    try { chatState._researchSynapse.complete(); } catch {}
    const s = chatState._researchSynapse;
    chatState._researchSynapse = null;
    setTimeout(() => { try { s.destroy(); } catch {} }, 800);
  }
  chatState._researchStartTime = 0;
  chatState._researchAvgDuration = null;
}

/** Append Generate Visual Report button. */
export function _appendViewReportLink(msgEl, sessionId) {
  const body = msgEl.querySelector('.body');
  if (body) chatRenderer.appendReportButton(body, sessionId);
}

function _stripDocumentFenceForChat(text, { final = false } = {}) {
  let s = String(text || '').replace(/<?\|end\|>?/g, '');
  const markerMatch = /```(?:create_document|documen(?:t)?)\s*\n/i.exec(s);
  if (!markerMatch) return s;
  const before = s.slice(0, markerMatch.index).trimEnd();
  const fenceStart = markerMatch.index;
  const openingEnd = s.indexOf('\n', fenceStart);
  const closeIdx = openingEnd >= 0 ? s.indexOf('\n```', openingEnd + 1) : -1;
  const after = closeIdx >= 0 ? s.slice(closeIdx + 4).trimStart() : '';
  const visible = [before, after].filter(Boolean).join('\n\n').trim();
  return final && !visible ? 'Done.' : visible;
}

function _stripIncompleteRawToolJsonForChat(text) {
  const s = String(text || '');
  const starts = ['[{"function"', '[\n{"function"', '{"function"'];
  let idx = -1;
  for (const marker of starts) idx = Math.max(idx, s.lastIndexOf(marker));
  if (idx < 0) return s;
  const tail = s.slice(idx);
  // Hide mid-stream JSON tail so it never flashes as prose.
  if (!/"type"\s*:\s*"function"/.test(tail) || !/\}\s*\]?\s*(?:<\/?\|(?:assistant|assistan|user|system|tool)\|>?)?\s*$/i.test(tail)) {
    return s.slice(0, idx);
  }
  return s;
}

export function _streamDisplayText(text, opts = {}) {
  return stripToolBlocks(_stripIncompleteRawToolJsonForChat(_stripDocumentFenceForChat(text, opts)));
}

export function _showDocumentWritingStatus(contentEl) {
  const msg = contentEl && contentEl.closest ? contentEl.closest('.msg') : null;
  const chatBox = document.getElementById('chat-history');
  if (!msg || !chatBox) {
    if (contentEl) contentEl.textContent = 'Writing...';
    return;
  }
  let thread = msg._docWritingThread;
  if (!thread || !thread.isConnected) {
    thread = document.createElement('div');
    thread.className = 'agent-thread streaming has-bottom';
    thread.dataset.docWriting = '1';
    const prev = prevChatSibling(msg);
    if (prev && (prev.classList.contains('msg') || prev.classList.contains('agent-thread'))) {
      thread.classList.add('has-top');
    }
    const node = document.createElement('div');
    node.className = 'agent-thread-node running';
    node.innerHTML = '<div class="agent-thread-dot"></div><div class="agent-thread-header"><span class="agent-thread-icon">' + svgIcon('play', { size: 12 }) + '</span><span class="agent-thread-tool">Writing</span><span class="agent-thread-wave">▁▂▃</span></div><div class="agent-thread-content"></div>';
    thread.appendChild(node);
    chatBox.insertBefore(thread, msg);
    msg._docWritingThread = thread;

    const waveEl = node.querySelector('.agent-thread-wave');
    if (waveEl) {
      const waveFrames = ['▁▂▃', '▂▃▄', '▃▄▅', '▄▅▆', '▅▆▇', '▆▅▄', '▅▄▃', '▄▃▂'];
      let waveIdx = 0;
      node._waveInterval = setInterval(() => {
        waveIdx = (waveIdx + 1) % waveFrames.length;
        waveEl.textContent = waveFrames[waveIdx];
      }, 100);
    }
    startToolClock(node);
  }
  msg.style.display = 'none';
}

/** Tool row clock on the shared ticker (ui/widgets/ticker.js). `since`: the server's start (ms / ISO) when the
 * event carries one, else now. */
export function startToolClock(node, since = null) {
  const hdr = node?.querySelector?.('.agent-thread-header');
  if (!hdr) return;
  let el = hdr.querySelector('.agent-thread-elapsed');
  if (!el) {
    el = document.createElement('span');
    el.className = 'agent-thread-elapsed';
    const icon = hdr.querySelector('.agent-thread-icon');
    if (icon && icon.nextSibling) hdr.insertBefore(el, icon.nextSibling);
    else hdr.appendChild(el);
  }
  const at = ticker.toMs(since);
  el.dataset.since = String(Number.isFinite(at) ? at : Date.now());
  delete el.dataset.until;
  ticker.add(el);
  node._elapsedTicker = el;
}

/** Freeze a tool row clock where it is (tool ended, stopped or the stream died). */
export function stopToolClock(node) {
  const el = node?._elapsedTicker;
  if (node) node._elapsedTicker = null;
  if (!el || !el.dataset || el.dataset.since == null) return;
  ticker.remove(el);
  el.dataset.until = String(Date.now());
  ticker.add(el);
}

export function _finishDocumentWritingStatus(msg, ok = true) {
  const thread = msg && msg._docWritingThread;
  if (!thread || !thread.isConnected) return;
  thread.classList.remove('streaming');
  const node = thread.querySelector('.agent-thread-node');
  if (!node) return;
  if (node._waveInterval) { clearInterval(node._waveInterval); node._waveInterval = null; }
  stopToolClock(node);
  node.classList.remove('running');
  if (!ok) node.classList.add('error');
  const icon = node.querySelector('.agent-thread-icon');
  if (icon) icon.innerHTML = svgIcon(ok ? CONCEPT.done : CONCEPT.failed, { size: 12 });
  const wave = node.querySelector('.agent-thread-wave');
  if (wave) wave.remove();
  if (!node.querySelector('.agent-thread-status')) {
    const status = document.createElement('span');
    status.className = 'agent-thread-status';
    status.textContent = ok ? 'done' : 'failed';
    const header = node.querySelector('.agent-thread-header');
    if (header) header.appendChild(status);
  }
}

export var _buildSourcesBox = chatRenderer.buildSourcesBox;

export var _notifyResearchComplete = chatStream.notifyResearchComplete;

var _buildImageBubble = chatRenderer.buildImageBubble;
var getModelCost = chatRenderer.getModelCost;
var getImageCost = chatRenderer.getImageCost;

export function _appendGeneratedImageBubble(data, sessionId = null) {
  const imageUrl = data?.image_url || data?.url || '';
  if (!imageUrl) return false;
  const targetSessionId = sessionId || data?.session_id || data?.sessionId || '';
  if (
    targetSessionId
    && sessionModule?.getCurrentSessionId
    && sessionModule.getCurrentSessionId() !== targetSessionId
  ) {
    return false;
  }
  const chatBox = document.getElementById('chat-history');
  if (!chatBox) return false;
  const imageKey = String(data.image_id || imageUrl);
  const exists = Array.from(chatBox.querySelectorAll('.generated-image-wrap')).some(el => (
    el.dataset.imageKey === imageKey ||
    el.dataset.imageUrl === imageUrl ||
    el.querySelector('img.generated-image')?.getAttribute('src') === imageUrl
  ));
  if (exists) return false;
  const bubble = _buildImageBubble(
    imageUrl,
    data.image_prompt,
    data.image_model,
    data.image_size,
    data.image_quality,
    data.image_id,
    !!data.visual_draft
  );
  bubble.dataset.imageKey = imageKey;
  bubble.dataset.imageUrl = imageUrl;
  chatBox.appendChild(bubble);
  uiModule.scrollHistory();
  window.dispatchEvent(new CustomEvent('gallery-refresh'));
  return true;
}

var stripToolBlocks = chatRenderer.stripToolBlocks;

export var addMessage = chatRenderer.addMessage;
export var createMsgFooter = chatRenderer.createMsgFooter;
export var displayMetrics = chatRenderer.displayMetrics;
var hideWelcomeScreen = chatRenderer.hideWelcomeScreen;
var showWelcomeScreen = chatRenderer.showWelcomeScreen;

export function updateSubmitButton(state, submitBtn) {
  if (!submitBtn) return;

  if (state === 'streaming') {
    submitBtn.classList.remove('anim-spin', 'anim-spin-swap', 'anim-land', 'mic-mode', 'newchat-mode', 'newchat-expanded', 'recording');
    var icons = window._outisBtnIcons;
    if (icons) submitBtn.innerHTML = icons.send;
    void submitBtn.offsetWidth;
    submitBtn.classList.add('anim-launch');
    const _stopSvg = svgIcon('square', { size: 14, fill: true });
    setTimeout(() => {
      if (submitBtn.dataset.mode !== 'streaming') return;
      const msgInput = uiModule.el('message');
      const hasQueuedText = !!(msgInput && msgInput.value && msgInput.value.trim());
      submitBtn.innerHTML = hasQueuedText && icons ? icons.send : _stopSvg;
      submitBtn.dataset.phase = hasQueuedText ? 'queue' : 'processing';
      submitBtn.title = hasQueuedText ? 'Queue message' : 'Stop generation';
      submitBtn.classList.remove('anim-launch');
      void submitBtn.offsetWidth;
      submitBtn.classList.add('anim-land');
      submitBtn.addEventListener('animationend', () => submitBtn.classList.remove('anim-land'), { once: true });
    }, 300);
    submitBtn.title = 'Stop generation';
    submitBtn.dataset.mode = 'streaming';
    submitBtn.dataset.phase = 'processing';
    chatState.isStreaming = true;
    try { _syncQueuedHints(); } catch (_) {}
    _setForegroundChatBusy(true);
    _startStallWatchdog();
  } else if (state === 'idle') {
    submitBtn.dataset.mode = '';
    delete submitBtn.dataset.phase;
    submitBtn.classList.remove('recording');
    chatState.isStreaming = false;
    _setForegroundChatBusy(false);
    _stopStallWatchdog();
    // global updater handles mic/newchat/send
    if (window._updateSendBtnIcon) {
      setTimeout(window._updateSendBtnIcon, 50);
    } else {
      var icons = window._outisBtnIcons;
      submitBtn.innerHTML = icons ? icons.send : svgIcon('arrow-up');
      submitBtn.title = 'Send message';
      submitBtn.classList.remove('mic-mode', 'newchat-mode');
    }
  }
}


export const API_KEY_RE = /^(sk-[a-zA-Z0-9_\-]{20,}|gsk_[a-zA-Z0-9]{20,}|AIza[a-zA-Z0-9_\-]{30,}|xai-[a-zA-Z0-9]{20,})$/;


/** Handle chat form submission. */
export function _expandComposerMentions(field) {
  if (!field || !chatState._entityMentionMod?.expandMentions) return;
  const expanded = chatState._entityMentionMod.expandMentions(field);
  if (expanded !== field.value) field.value = expanded;
  field._entityMentions = [];
}

const _APPROVE_WORDS = new Set(['yes', 'y', 'ok', 'okay', 'approve', 'allow', 'confirm']);
const _DENY_WORDS = new Set(['no', 'n', 'deny', 'reject', 'cancel']);
export function _pendingPlanButton(approve) {
  const box = document.getElementById('chat-history');
  const cards = box ? box.querySelectorAll('.plan-card[data-status="proposed"]') : [];
  const card = cards[cards.length - 1];
  if (!card) return null;
  // only if no later user message queued chips don't count
  const users = box.querySelectorAll('.msg.msg-user:not(.msg-user-queued)');
  const lastUser = users[users.length - 1];
  if (lastUser && (card.compareDocumentPosition(lastUser) & Node.DOCUMENT_POSITION_FOLLOWING)) return null;
  return card.querySelector(`[data-plan-action="${approve ? 'approve' : 'drop'}"]`);
}

/** Enter in empty composer approves newest proposed plan. */
export function approvePendingPlan() {
  const btn = _pendingPlanButton(true);
  if (!btn) return false;
  btn.click();
  return true;
}

export function _answerApprovalByWord(input) {
  const word = String(input?.value || '').trim().toLowerCase().replace(/[.!]+$/, '');
  if (!word) return approvePendingPlan();
  const approve = _APPROVE_WORDS.has(word);
  if (!approve && !_DENY_WORDS.has(word)) return false;
  const cards = document.querySelectorAll('#chat-history .ask-user-card[data-ask-user-kind="tool_approval"]:not(.ask-user-answered)');
  const card = cards[cards.length - 1];
  const button = (card && card.querySelector(`.ask-user-option[data-decision="${approve ? 'approve_task' : 'deny'}"]`))
    || _pendingPlanButton(approve);
  if (!button) return false;
  input.value = '';
  if (uiModule.autoResize) uiModule.autoResize(input);
  button.click();
  return true;
}

/** Display override for next user bubble. */
export function setDisplayOverride(text) {
  chatState._displayOverride = text;
}

/** Hide next user bubble (continue after stop). */
export function setHideUserBubble() {
  chatState._hideUserBubble = true;
}

/** AI element to merge next response into (continue after stop). */
export function setPendingContinue(el) {
  chatState._pendingContinue = el;
}

/** Send `message` once chat idle, keeping composer draft. `mergeInto`: answer bubble the reply continues (no user
 * bubble). */
export function _restoreHeldFiles() {
  const held = _filesAfterSend;
  _filesAfterSend = null;
  if (!held || !held.length) return;
  const added = fileHandlerModule.getPendingCount?.() ? fileHandlerModule.getPendingRaw() : [];
  if (added.length) fileHandlerModule.clearPending();
  fileHandlerModule.addFiles([...held, ...added], { skipCrop: true });
}

// No model and no host: send would only error.
export function chatNeedsModel() {
  const sid = sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId();
  const sess = sid && sessionModule.getSessions
    ? (sessionModule.getSessions() || []).find(s => s.id === sid) : null;
  return !!(sess && !sess.model && !sess.endpoint_url);
}

/** No model to answer with: keep the text and point to set-up. */
export function askForModel() {
  const box = document.getElementById('message');
  const draft = box?.value || '';
  showWelcomeScreen();
  if (box && box.value !== draft) {
    box.value = draft;
    box.dispatchEvent(new Event('input', { bubbles: true }));
  }
  uiModule.showToast('Add a model first. Your message is still in the box.', {
    kind: 'warning', duration: 10000, action: 'Set up',
    onAction: () => import('../../settings/index.js?v=20261027b9').then(m => (m.default || m).open('setup')),
  });
}

export function openModelPickerForSend() {
  const wrap = document.getElementById('model-picker-wrap');
  if (wrap) wrap.classList.remove('model-picker-autohide', 'picker-auto-hidden');
  const menu = document.getElementById('model-picker-menu');
  if (menu && !menu.classList.contains('hidden')) return;
  document.getElementById('model-picker-btn')?.click();
}

/** What was typed in the box after `sent` was taken from it. */
export function typedSince(sent, now) {
  if (now === sent) return '';
  let a = 0;
  while (a < sent.length && now[a] === sent[a]) a++;
  let b = 0;
  while (b < sent.length - a && now[now.length - 1 - b] === sent[sent.length - 1 - b]) b++;
  return a + b >= sent.length ? now.slice(a, now.length - b) : now;
}

export function sendKeepingDraft(message, { mergeInto = null } = {}) {
  let settle = () => {};
  const done = new Promise(resolve => { settle = resolve; });
  const sid = sessionModule?.getCurrentSessionId?.() || '';
  let tries = 0;
  const run = () => {
    if ((sessionModule?.getCurrentSessionId?.() || '') !== sid) { settle(false); return; }
    if (chatState.isStreaming || chatState._sendInFlight || fileHandlerModule.isUploading?.()) {
      if (++tries > 300) { uiModule?.showToast?.('Still busy; try Continue again in a moment'); settle(false); return; }
      setTimeout(run, 200);
      return;
    }
    const input = uiModule.el('message');
    if (!input) { settle(false); return; }
    chatState._draftAfterSend = input.value || '';
    _draftMentionsAfterSend = Array.isArray(input._entityMentions) ? input._entityMentions.map(m => ({ ...m })) : null;
    input._entityMentions = [];
    const heldFiles = fileHandlerModule.getPendingCount?.() ? fileHandlerModule.getPendingRaw() : [];
    if (heldFiles.length) fileHandlerModule.clearPending();
    _filesAfterSend = heldFiles.length ? heldFiles : null;
    chatState._refsAfterSend = chatState._contextRefsMod ? chatState._contextRefsMod.takeRefs() : null;
    if (mergeInto) {
      chatState._hideUserBubble = true;
      chatState._pendingContinue = mergeInto;
    }
    input.value = message;
    handleChatSubmit({ preventDefault() {} })
      .catch(err => console.error('send failed', err))
      .finally(() => {
        const sent = chatState._draftAfterSend === null;
        if (!sent && (input.value === message || !input.value)) {
          input.value = chatState._draftAfterSend;
          input.dispatchEvent(new Event('input'));
        }
        chatState._draftAfterSend = null;
        settle(sent);
        _restoreDraftMentions(input);
        if (chatState._refsAfterSend && chatState._contextRefsMod) chatState._contextRefsMod.restoreRefs(chatState._refsAfterSend);
        chatState._refsAfterSend = null;
        _restoreHeldFiles();
      });
  };
  run();
  return done;
}
