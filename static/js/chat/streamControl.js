import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from './sessions.js';
import { typewriterInto } from '../ui/widgets/typewriterInto.js';
import { chatState } from './chatState.js';
import { STALE_LOCAL_STREAM_MS, _activeStreams, _backgroundStreams, _getForegroundStreamState, _sendStates, _stopExactRun, _stopPromises, _syncForegroundStreamGlobals, _terminalSavedStreams } from './streamRegistry.js';
import { _AUTO_NUDGE_CAP, createMsgFooter, updateSubmitButton } from './turn/support.js';
import { _watchDetachedRun, resumeStream } from './resume.js';
import { _drainQueuedAgentRequests } from './queue.js';

/** Abort current chat request. */
export function abortCurrentRequest(stopServer = false) {
  const _sid = (sessionModule && sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId())
    || chatState._streamSessionId
    || (window.sessionModule && window.sessionModule.getCurrentSessionId && window.sessionModule.getCurrentSessionId());
  // Controller from current send state, never stream registry (may hold superseded send). Pre-POST: null, Stop
  // queues.
  const _sendStateNow = _sid ? _sendStates.get(_sid) : null;
  const active = _getForegroundStreamState();
  const abortCtrl = _sendStateNow
    ? _sendStateNow.abortCtrl
    : (active ? active.abortCtrl : chatState.currentAbort);
  let abortNow = true;
  if (stopServer) {
    try {
      if (_sid) {
        // No headers yet: keep POST until run id; _rememberStreamRunId sends exact Stop. Never headerless cancel.
        abortNow = _stopExactRun(_sid, abortCtrl);
      }
    } catch (_) {}
  }
  if (abortCtrl && abortNow) {
    abortCtrl.abort();
  }
}

export function _tryAutoRecover(holder, accumulated, sessionId) {
  if (chatState._autoNudges >= _AUTO_NUDGE_CAP) return false;
  chatState._autoNudges++;
  if (holder && accumulated) {
    holder.dataset.raw = accumulated;
  }
  // Reconnect to detached run; new user turn would cancel it and duplicate effects.
  setTimeout(async () => {
    // never attach recovery reader to wrong chat
    if (sessionId && sessionModule.getCurrentSessionId() !== sessionId) return;
    const resumed = await resumeStream(sessionId, holder || null);
    if (!resumed && holder && holder.isConnected) {
      const body = holder.querySelector('.body');
      holder.dataset.connectionLost = '1';
      if (body) typewriterInto(body, 'Connection lost. This chat updates when Outis is back.');
    }
  }, 200);
  return true;
}

function _removeStallBanner() {
  const b = document.getElementById('stall-banner');
  if (b) b.remove();
  chatState._stallBannerShown = false;
}
export async function _probeStaleLocalStream() {
  const active = _getForegroundStreamState();
  if (!active || chatState._staleStreamProbeInFlight) return;
  if (Date.now() - (active.lastActivity || chatState._lastReaderActivity) < STALE_LOCAL_STREAM_MS) return;
  const sid = sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId();
  if (!sid) return;
  if (_backgroundStreams.has(sid) || (sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId() !== sid)) return;
  chatState._staleStreamProbeInFlight = true;
  try {
    const res = await fetch(`${chatState.API_BASE}/api/chat/stream_status/${encodeURIComponent(sid)}`, {
      credentials: 'same-origin',
      cache: 'no-store',
    });
    if (!_getForegroundStreamState() || _backgroundStreams.has(sid)) return;
    let serverIdle = res.status === 404;
    if (res.ok) {
      try { serverIdle = (await res.json()).status === 'idle'; } catch (_) { serverIdle = false; }
    }
    if (!serverIdle) return;
    if (!_getForegroundStreamState() || _backgroundStreams.has(sid)) return;

    console.warn('[stream-watchdog] Local stream was stale and server has no active stream. Unlocking composer.');
    if (active.abortCtrl && !active.abortCtrl.signal.aborted) {
      active.abortCtrl._reason = 'stale-local';
      active.abortCtrl.abort();
    }
    _activeStreams.delete(sid);
    _syncForegroundStreamGlobals();
    chatState._sendInFlight = false;
    if (chatState._webLockRelease) {
      chatState._webLockRelease();
      chatState._webLockRelease = null;
    }
    const submitBtn = document.querySelector('.send-btn');
    if (submitBtn) updateSubmitButton('idle', submitBtn);
    const messageInput = uiModule.el('message');
    if (messageInput) messageInput.disabled = false;
    _drainQueuedAgentRequests();
  } catch (err) {
    console.warn('[stream-watchdog] Stream status probe failed:', err);
  } finally {
    chatState._staleStreamProbeInFlight = false;
  }
}

export function _startStallWatchdog() {
  if (chatState._stallWatchdog) { clearInterval(chatState._stallWatchdog); chatState._stallWatchdog = null; }
  _removeStallBanner();
  chatState._stallWatchdog = setInterval(_probeStaleLocalStream, 5000);
}
export function _stopStallWatchdog() {
  if (chatState._stallWatchdog) { clearInterval(chatState._stallWatchdog); chatState._stallWatchdog = null; }
  _removeStallBanner();
}

/** Render "Cancelled by user" record in `holder`; stopped run saves row. */
export function _renderCancelledBubble(holder) {
  if (!holder) return;
  if (holder.dataset.cancelledRendered === '1') return;
  holder.dataset.cancelledRendered = '1';
  holder.dataset.raw = '';
  holder.style.display = '';
  const body = holder.querySelector('.body');
  if (body) {
    body.innerHTML = '';
    const indicator = document.createElement('div');
    indicator.className = 'stopped-indicator';
    const label = document.createElement('span');
    label.style.fontStyle = 'italic';
    label.style.opacity = '0.7';
    label.textContent = 'You stopped this reply';
    indicator.appendChild(label);
    body.appendChild(indicator);
  }
  if (typeof createMsgFooter === 'function' && !holder.querySelector('.msg-footer')) {
    holder.appendChild(createMsgFooter(holder));
  }
}

export async function _reconcileStoppedTurn(sessionId, marker) {
  if (!sessionId) return false;
  let pending = _stopPromises.get(sessionId) || null;
  for (let i = 0; !pending && i < 40; i += 1) {
    await new Promise(resolve => setTimeout(resolve, 100));
    pending = _stopPromises.get(sessionId) || null;
  }
  if (!pending) return false;
  const result = await pending;
  if (_stopPromises.get(sessionId) === pending) _stopPromises.delete(sessionId);
  if (!result) return false;
  const box = uiModule.el('chat-history');
  const isCurrent = () => (
    sessionModule.getCurrentSessionId() === sessionId
    && !chatState.isStreaming && !chatState._sendInFlight
    && box && marker && marker.parentNode === box
  );
  if (!isCurrent()) return false;
  let data = null;
  try {
    const res = await fetch(`${chatState.API_BASE}/api/history/${encodeURIComponent(sessionId)}?limit=4`, {
      credentials: 'same-origin', cache: 'no-store',
    });
    if (!res.ok) return false;
    data = await res.json();
  } catch (_) { return false; }
  if (!isCurrent()) return false;
  const rows = Array.isArray(data?.history) ? data.history : [];
  const saved = rows[rows.length - 1];
  if (!saved || saved.role !== 'assistant') return false;
  const savedId = String(saved.metadata?._db_id || '');
  if (savedId && Array.from(box.querySelectorAll('[data-db-id]')).some(el => (
    el.dataset.dbId === savedId && (marker.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_PRECEDING)
  ))) return false;
  const scrollSnapshot = uiModule.captureHistoryScroll?.();
  let node = marker.nextSibling;
  while (node) {
    const next = node.nextSibling;
    if (!(node.id === 'chat-queued-bubble-host')) node.remove();
    node = next;
  }
  marker.remove();
  try {
    sessionModule.renderHistoryMessage(saved, data.model || null);
  } catch (err) {
    console.warn('Could not render the stopped turn:', err);
    return false;
  }
  const host = document.getElementById('chat-queued-bubble-host');
  if (host && host.parentNode === box) box.appendChild(host);
  uiModule.restoreHistoryScroll?.(scrollSnapshot);
  return true;
}

/** Detach stream to background on session switch. */
export function detachCurrentStream(sessionId) {
  const active = sessionId ? _activeStreams.get(sessionId) : _getForegroundStreamState();
  if (!active || !active.abortCtrl) {
    abortCurrentRequest();
    _syncForegroundStreamGlobals();
    if (!chatState.isStreaming) {
      const btn = document.querySelector('.send-btn');
      if (btn && btn.dataset.mode === 'streaming') updateSubmitButton('idle', btn);
      else _stopStallWatchdog();
    }
    return;
  }
  if (active.cancelViewWork) active.cancelViewWork();

  const terminalSaved = _terminalSavedStreams.has(sessionId);
  const _detached = {
    status: terminalSaved ? 'completed' : 'running',
    accumulated: chatState.currentAccumulated,
    sourcesHtml: '',
    findingsData: null,
    abortCtrl: active.abortCtrl,
    query: active.query || (active.holder ? (active.holder._researchQuery || '') : ''),
    metrics: null,
  };
  _backgroundStreams.set(sessionId, _detached);
  if (!terminalSaved) _watchDetachedRun(sessionId, _detached);
  if (!terminalSaved && sessionModule && sessionModule.markStreaming) {
    sessionModule.markStreaming(sessionId);
  } else if (terminalSaved && sessionModule && sessionModule.clearStreaming) {
    sessionModule.clearStreaming(sessionId);
  }
  active.abortCtrl._reason = 'detach';
  _activeStreams.delete(sessionId);
  if (!active.abortCtrl.signal.aborted) active.abortCtrl.abort();

  if (chatState.currentAbort === active.abortCtrl) chatState.currentAbort = null;
  if (chatState.currentHolder === active.holder) chatState.currentHolder = null;
  if (chatState._streamSessionId === sessionId) chatState._streamSessionId = null;
  chatState.currentAccumulated = '';
  _syncForegroundStreamGlobals();
  const submitBtn = document.querySelector('.send-btn');
  if (submitBtn) updateSubmitButton('idle', submitBtn);
}
