import sessionModule from './sessions.js';
import { apiJson } from '../ui/boot/http.js';
import { chatState } from './chatState.js';
import { _setForegroundChatBusy } from './turn/support.js';

export const _backgroundStreams = new Map();
export const _bgCompactionMarkers = new Map();
export const _activeStreams = new Map();
export const _resumingStreams = new Set();
export const _resumeDrops = new Map();
export const _reattaching = new Set();
export const _terminalSavedStreams = new Set();
export const _streamRunIds = new Map();
export const _streamGenerations = new Map();
export const _sendStates = new Map();
export const _pendingRunStops = new Map();
export const STALE_LOCAL_STREAM_MS = 15000;

/** True if SSE reader still connected. */
export function hasActiveStream(sessionId) {
  return _activeStreams.has(sessionId) || chatState._streamSessionId === sessionId ||
         _resumingStreams.has(sessionId);
}

// The chat's run goes on here, also in the gap between two readers (chat reopened or re-rendered): a message then
// queues; sent as a new turn it would cut the run off. Reader locks use hasActiveStream.
export function chatRunGoesOn(sessionId) {
  return hasActiveStream(sessionId) || _reattaching.has(sessionId);
}

/** on: the run's new reader is on its way; off: it is attached, or the run is over. */
export function setReattaching(sessionId, on) {
  if (on) _reattaching.add(sessionId); else if (!_reattaching.delete(sessionId)) return;
  _syncForegroundStreamGlobals();
}

export function _getForegroundStreamState() {
  try {
    const sid = sessionModule && sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId();
    return sid ? (_activeStreams.get(sid) || null) : null;
  } catch (_) {
    return null;
  }
}

// Does this chat's turn run here (own send, attached reader)? Per chat, never the global flags.
export function chatTurnLive(sessionId) {
  return !!sessionId && (chatRunGoesOn(sessionId) || (!!chatState._sendInFlight && _currentSid() === sessionId));
}

function _currentSid() {
  try { return (sessionModule && sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId()) || ''; } catch (_) { return ''; }
}

export function _syncForegroundStreamGlobals() {
  const active = _getForegroundStreamState();
  const reattached = !active && (_resumingStreams.has(_currentSid()) || _reattaching.has(_currentSid()));
  chatState.isStreaming = !!active || reattached;
  chatState.currentAbort = active ? active.abortCtrl : null;
  chatState.currentHolder = active ? active.holder : null;
  try {
    const working = !!active || _activeStreams.size > 0 || _backgroundStreams.size > 0 || !!chatState._sendInFlight;
    document.body.classList.toggle('chat-agent-working', working);
    const scrollBtn = document.getElementById('scroll-bottom-btn');
    if (scrollBtn) scrollBtn.classList.toggle('agent-working', working);
    window.dispatchEvent(new CustomEvent('outis-agent-working-change', { detail: { working } }));
  } catch (_) {}
  _setForegroundChatBusy(!!active || reattached || !!chatState._sendInFlight);
  return active;
}

export function _touchStreamActivity(sessionId) {
  const now = Date.now();
  chatState._lastReaderActivity = now;
  const active = sessionId ? _activeStreams.get(sessionId) : null;
  if (active) active.lastActivity = now;
  return now;
}

/** Stable cost identity for one logical metrics segment within a run. */
export function _metricsCostRecordId(runId, event) {
  if (!runId) return '';
  return `${runId}:${event && event.teacher ? 'teacher' : 'primary'}`;
}

export const _stopPromises = new Map();

/** POST the exact Stop for one observed run identity. */
export function _postExactStop(sessionId, runId) {
  const done = apiJson(`/api/chat/stop/${encodeURIComponent(sessionId)}`, {
    method: 'POST', headers: { 'X-Outis-Run-Id': runId },
  }).catch(() => null);
  _stopPromises.set(sessionId, done);
  return done;
}

/** Stop only the exact detached run whose identity this browser observed. */
export function _stopExactRun(sessionId, abortCtrl = null) {
  if (!sessionId) return false;
  const runId = _streamRunIds.get(sessionId);
  if (!runId) {
    const generation = _streamGenerations.get(sessionId) || 0;
    const pendingKey = sessionId + ':' + generation;
    if (abortCtrl || !_pendingRunStops.has(pendingKey)) {
      _pendingRunStops.set(pendingKey, abortCtrl);
    }
    return false;
  }
  _postExactStop(sessionId, runId);
  return true;
}

export function _rememberStreamRunId(sessionId, runId, generation) {
  if (!sessionId || !runId) return;
  // Superseded send: don't record run id, still flush its queued Stop.
  if (_streamGenerations.get(sessionId) === generation) {
    _streamRunIds.set(sessionId, runId);
  }
  const pendingKey = sessionId + ':' + generation;
  if (!_pendingRunStops.has(pendingKey)) return;
  const pendingAbort = _pendingRunStops.get(pendingKey);
  _pendingRunStops.delete(pendingKey);
  _postExactStop(sessionId, runId);
  if (pendingAbort && !pendingAbort.signal.aborted) {
    pendingAbort._reason = 'user-stop';
    pendingAbort.abort();
  }
}
