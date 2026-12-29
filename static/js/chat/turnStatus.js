import { isChatTail } from './tail.js';
import { apiJson } from '../ui/boot/http.js';
import { fmtTime, fmtDate, parseTime } from '../ui/widgets/fmtTime.js';
import { isLive as recordLive } from '../ui/widgets/statusChip.js';

export const TURN_STATUS_STALE_S = 20;
export const TURN_STATUS_DEAD_S = 35;
export const TURN_STATUS_POLL_MS = 30000;
export const TURN_STATUS_FINISHED_MS = 4000;

const TICK_MS = 1000;
const STYLE_ID = 'turn-status-style';
const LINE_ID = 'turn-status-line';
const STAMP_ID = 'turn-finished-line';
const GOAL_HOLD_MS = 1500;
const SR_ID = 'turn-status-sr';

const _turns = new Map();
const _ended = new Map();
let _midnightTimer = null;
const _lookouts = new Map();
const _records = new Map();
let _timer = null;
let _rowObserver = null;

const _now = () => Date.now();
const _currentSid = () => window.sessionModule?.getCurrentSessionId?.() || '';

/** "12 s", "1 m 05 s", "1 h 02 m". */
export function formatSeconds(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} m ${String(s % 60).padStart(2, '0')} s`;
  return `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, '0')} m`;
}

/** End stamp, local time: "Finished at 14:05", adds date on other days, year on other years. */
export function finishedText(at, now = Date.now()) {
  const d = parseTime(at);
  if (!d) return '';
  const n = new Date(now);
  const hm = fmtTime(d);
  if (d.getFullYear() === n.getFullYear() && d.getMonth() === n.getMonth() && d.getDate() === n.getDate()) {
    return `Finished at ${hm}`;
  }
  const day = fmtDate(d, { year: d.getFullYear() !== n.getFullYear() });
  return `Finished at ${day}, ${hm}`;
}

/** Shared spinner: line, Lookout avatar, pane. */
export function spinnerHtml(extra = '') {
  return `<span class="turn-status-spin${extra ? ' ' + extra : ''}" aria-hidden="true"></span>`;
}

/** "chat_with_model" -> "chat with model". */
export function toolWords(tool) {
  const raw = String(tool || 'tool');
  const words = raw.startsWith('mcp__') ? raw.split('__').slice(2).join(' ') || raw : raw;
  return words.replace(/[_-]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase() || 'tool';
}

function _toolLabel(tool) {
  const name = toolWords(tool.name);
  return tool.pending ? `Checking ${name}` : `Running ${name}`;
}


/** Turn starts (send, or reattach with run age in s). */
export function begin(sid, { elapsed = 0 } = {}) {
  if (!sid) return;
  const now = _now();
  _ended.delete(sid);
  _phases.delete(sid);
  _turns.set(sid, {
    sid, live: true, observed: true, startedAt: now - Math.max(0, Number(elapsed) || 0) * 1000,
    lastOutputAt: now, lastByteAt: now, tool: null, wrote: false, serverWait: null,
    lookoutWait: '', closing: false, research: false, ask: '', stopRequested: false, connected: false, end: '', endAt: 0, polling: false,
    prep: false,
  });
  _ensureTimer();
  render();
}

/** Bytes arrived (heartbeats too): server alive. */
export function activity(sid) {
  const t = _turns.get(sid);
  if (t && t.live) { t.lastByteAt = _now(); t.connected = true; }
}

export function event(sid, json) {
  const t = _turns.get(sid);
  if (!t || !t.live || !json || typeof json !== 'object') return;
  const now = _now();
  t.lastByteAt = now;
  t.connected = true;
  const type = json.type || '';
  if (type === 'turn_status') {
    t.serverWait = json.state ? { state: json.state, label: String(json.label || ''), detail: String(json.detail || ''),
      retryIn: Number(json.retry_in) || 0, action: String(json.action || ''), at: now } : null;
    if (json.elapsed != null && Number.isFinite(Number(json.elapsed))) t.startedAt = now - Number(json.elapsed) * 1000;
    render();
    return;
  }
  t.lastOutputAt = now;
  t.prep = type === 'agent_prep';
  if (type === 'tool_start') {
    if (!json.context_only) {
      t.tool = { name: json.tool || 'tool', pending: !!json._pending, at: now,
        command: String(json.full_command || json.command || '').slice(0, 400) };
    }
    t.lookoutWait = '';
    t.closing = false;
  } else if (type === 'tool_output') {
    t.tool = null;
    t.wrote = false;
  } else if (type === 'agent_step') {
    t.tool = null;
    t.wrote = false;
    if (json.lookout_closing) { t.lookoutWait = "Taking in Lookout's note"; t.closing = true; }
  } else if (type === 'lookout_wait') {
    t.lookoutWait = String(json.label || 'Lookout checking');
  } else if (type === 'lookout_note') {
    if (!t.closing) t.lookoutWait = '';
  } else if (type === 'research_progress') {
    t.research = true;
  } else if (type === 'ask_user') {
    t.ask = json.data && json.data.kind === 'tool_approval' ? 'approval' : 'answer';
  } else if ((typeof json.delta === 'string' && json.delta) || type === 'final_response') {
    t.wrote = true;
    t.lookoutWait = '';
    t.closing = false;
  }
  render();
}

export function stopRequested(sid) {
  const t = _turns.get(sid);
  if (t) t.stopRequested = true;
}

/**
 * Reader ended: 'finished' | 'stopped' | 'error' | 'detached' (poll server)
 * | 'aborted' (Stop if asked, else detached). First end wins.
 */
export function end(sid, kind = 'finished') {
  const t = _turns.get(sid);
  if (!t || !t.live) return;
  if (kind === 'aborted') {
    if (!t.stopRequested && !t.connected) { _turns.delete(sid); _clearRow(sid); render(); return; }
    kind = t.stopRequested ? 'stopped' : 'detached';
  }
  if (kind === 'detached') {
    t.observed = false;
    _poll(t);
    render();
    return;
  }
  _finish(t, kind);
}

function _finish(t, kind, { polled = false } = {}) {
  if (kind === 'finished' && t.ask) kind = 'waiting';
  t.live = false;
  t.end = kind;
  t.endAt = _now();
  t.tool = null;
  t.serverWait = null;
  _phases.delete(t.sid);
  if (!polled && (kind === 'finished' || kind === 'stopped' || kind === 'error')) _ended.set(t.sid, t.endAt);
  else _ended.delete(t.sid);
  if (kind === 'waiting' && t.sid !== _currentSid()) {
    try { window.sessionModule?.markStreamComplete?.(t.sid, { force: true }); } catch (_) {}
  }
  if (t.sid === _currentSid()) { try { window.lookout?.refresh?.(); } catch (_) {} }
  render();
}

/**
 * End found by poll. `last`: done | stopped | error | 'unknown';
 * `waiting`: 'approval' | 'answer'. Unknown end never Finished.
 */
export function endFromServer(last, waiting, stopRequested = false) {
  if (last === 'stopped') return 'stopped';
  if (last === 'error') return 'error';
  if (waiting) return 'waiting';
  if (last === 'done') return 'finished';
  return stopRequested ? 'stopped' : 'ended';
}

async function _poll(t) {
  if (t.polling || !t.live) return;
  t.polling = true;
  try {
    const res = await fetch(`/api/chat/stream_status/${encodeURIComponent(t.sid)}`, { credentials: 'same-origin' });
    let idle = res.status === 404;
    let body = {};
    if (res.ok) {
      try { body = (await res.json()) || {}; idle = body.status === 'idle'; } catch (_) { idle = false; }
      if (body.record && body.record.kind === 'chat_turn') _records.set(t.sid, body.record);
    }
    if (idle && t.live && _turns.get(t.sid) === t) {
      const waiting = body.waiting === 'approval' || body.waiting === 'answer' ? body.waiting : '';
      if (waiting) t.ask = waiting;
      _finish(t, endFromServer(String(body.last || 'unknown'), waiting, t.stopRequested), { polled: true });
      try { window.sessionModule?.clearStreaming?.(t.sid); } catch (_) {}
    } else if (t.live) {
      t.lastByteAt = _now();
    }
  } catch (_) {
  } finally {
    t.polling = false;
    t.polledAt = _now();
  }
}

const _background = new Map();
export function setBackground(sid, text) {
  if (!sid) return;
  const was = _background.get(sid) || '';
  const now = String(text || '');
  if (now) _background.set(sid, now); else _background.delete(sid);
  if (was !== now && sid === _currentSid()) render();
}

/** Lookout review state for a chat. */
export function setLookout(sid, { running = false, label = '' } = {}) {
  if (!sid) return;
  const had = _lookouts.get(sid);
  if (running) _lookouts.set(sid, { label: String(label || 'Looking over the chat') });
  else _lookouts.delete(sid);
  if (!!had !== !!running || (had && running && had.label !== _lookouts.get(sid)?.label)) render();
  else _decorateLookout(sid);
}

/** Line text for a chat. */
export function stateOf(sid) {
  const t = _turns.get(sid);
  const lk = _lookouts.get(sid);
  const d = t ? _describe(t) : _idleState(sid);
  if (!d && !lk) return null;
  if (!d) return { live: false, end: '', label: '', lookout: lk.label, stop: false };
  return { ...d, lookout: lk ? lk.label : '', stop: d.live && _canStop(sid) };
}

const _WAITING_LABEL = { approval: 'Waiting for your approval', answer: 'Waiting for your answer' };
const _LINE_WAITS = new Set(['approval', 'answer', 'card']);
const _RECORD_END = { done: 'finished', failed: 'error', stopped: 'stopped', idle: 'ended' };

/** The chat's latest `chat_turn` record (null = none read). */
export function recordOf(sid) { return _records.get(sid) || null; }

/** A chat_turn record read elsewhere (chat snapshot, stream_status, a test). Ends a detached turn it shows over. */
export function setRecord(sid, rec) {
  if (!sid || !rec || rec.kind !== 'chat_turn' || (rec.id && rec.id !== sid)) return;
  const was = _records.get(sid);
  _records.set(sid, rec);
  const t = _turns.get(sid);
  if (t && t.live && !t.observed && !recordLive(rec.state) && !_staleFor(t, rec)) {
    const kind = _RECORD_END[rec.state] || 'ended';
    _finish(t, kind, { polled: true });
    try { window.sessionModule?.clearStreaming?.(sid); } catch (_) {}
    return;
  }
  // the answer was given elsewhere and that turn has ended
  if (t && !t.live && t.end === 'waiting' && !recordLive(rec.state) && !_staleFor(t, rec)) {
    t.end = _RECORD_END[rec.state] || 'ended';
    t.endAt = Date.parse(rec.ended_at || '') || _now();
  }
  if (recordLive(rec.state)) _ensureTimer();
  if (!was || JSON.stringify(was) !== JSON.stringify(rec)) { if (sid === _currentSid()) render(); else _decorateRows(); }
}

/** An ended record that predates this turn's start (read before it began). */
function _staleFor(t, rec) {
  const end = Date.parse(rec.ended_at || rec.since || '');
  return Number.isFinite(end) && end < t.startedAt - 2000;
}

function _recElapsed(rec, now = _now()) {
  const start = Date.parse(rec.started_at || '');
  if (!Number.isFinite(start)) return null;
  const end = Date.parse(rec.ended_at || '');
  return Math.max(0, ((Number.isFinite(end) ? end : now) - start) / 1000);
}

function _stepsText(steps, withCurrent = true) {
  const n = Number(steps?.n) || 0;
  if (!n) return '';
  const cur = withCurrent && steps.current ? ` · ${toolWords(steps.current)}` : '';
  return `${n} step${n === 1 ? '' : 's'}${cur}`;
}

/** Line for a chat no stream in this tab shows: from its record (another tab's turn, reload, wakeup). */
function _idleState(sid, t = _turns.get(sid)) {
  const rec = _records.get(sid);
  if (!rec || !rec.state) return null;
  const recStart = Date.parse(rec.started_at || '');
  if (t && !t.live && recordLive(rec.state) && (!Number.isFinite(recStart) || recStart <= t.endAt)) return null;
  if (rec.state === 'waiting_you') {
    if (!_LINE_WAITS.has(rec.reason)) return null;
    return { live: false, spin: false, end: 'waiting', label: rec.label || _WAITING_LABEL.answer, detail: '', elapsed: null };
  }
  if (recordLive(rec.state)) {
    return { live: true, spin: true, end: '', label: rec.label || 'Running', detail: _stepsText(rec.steps, false),
      elapsed: _recElapsed(rec), title: rec.detail || rec.phase?.detail || '', record: true,
      runAnyway: rec.action?.kind === 'run_anyway' };
  }
  if (rec.state === 'failed' || rec.state === 'stopped') {
    return { live: false, spin: false, end: rec.state === 'failed' ? 'error' : 'stopped',
      label: rec.detail ? `${rec.label}: ${rec.detail}` : rec.label, title: rec.detail || '', detail: '', elapsed: null };
  }
  return null;
}

function _describe(t) {
  const now = _now();
  const elapsed = (Math.max(t.endAt || now, t.startedAt) - t.startedAt) / 1000;
  if (!t.live) {
    const label = { finished: 'Finished', stopped: 'Stopped', error: 'Failed', ended: 'Ended',
      waiting: _WAITING_LABEL[t.ask === 'approval' ? 'approval' : 'answer'] }[t.end] || 'Finished';
    return { live: false, spin: false, end: t.end, label, detail: '', elapsed };
  }
  let label = 'Thinking';
  let detail = '';
  let title = '';
  const quiet = (now - t.lastOutputAt) / 1000;
  const sw = t.serverWait;
  const swState = sw ? sw.state : '';
  const phase = _phases.get(t.sid);
  const rec = _records.get(t.sid);
  const recLive = !!(rec && recordLive(rec.state) && !_staleFor(t, rec));
  if (recLive && rec.state === 'waiting_you' && _LINE_WAITS.has(rec.reason) && !t.wrote) label = rec.label;
  else if (_SERVER_FIRST.has(swState)) {
    label = sw.label || 'Waiting for the model';
    title = sw.detail;
    if (swState === 'retry' && sw.retryIn) {
      const left = Math.ceil(sw.retryIn - (now - sw.at) / 1000);
      if (left > 0) label += ` in ${left} s`;
    }
  }
  else if (t.tool) { label = _toolLabel(t.tool); detail = `(${formatSeconds((now - t.tool.at) / 1000)})`; }
  else if (t.lookoutWait && !t.wrote) label = t.lookoutWait.replace(/[.…]+$/, '');
  else if (phase && phase.text) label = phase.text;
  else if (t.prep) label = 'Preparing the agent';
  else if (quiet >= TURN_STATUS_STALE_S && swState !== 'writing') label = `Still working, no output for ${formatSeconds(quiet)}`;
  else if (t.research) label = 'Researching';
  else if (swState === 'writing') { label = sw.label || 'Writing'; title = sw.detail; }
  else if (t.wrote) label = 'Writing';
  else if (!t.observed && recLive && rec.label) label = rec.label;
  const steps = recLive ? _stepsText(rec.steps, !t.tool && label !== rec.label) : '';
  if (steps) detail = detail ? `${detail} · ${steps}` : steps;
  if (!t.observed) detail = detail ? detail + ' in the background' : '(in the background)';
  const runAnyway = swState === 'cache_wait' && sw.action === 'run_anyway';
  return { live: true, spin: true, end: '', label, detail, elapsed, title, runAnyway };
}

const _SERVER_FIRST = new Set(['queued', 'server_queue', 'retry', 'task', 'prefill', 'cache_wait', 'waking', 'loading']);

const _phases = new Map();

/** Client phrase for the live line ('' clears). Owner: only it may clear its own phrase. */
export function setPhase(sid, text, owner = null) {
  if (!sid) return;
  const clean = String(text || '').replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim().replace(/[.…]+$/, '');
  const cur = _phases.get(sid);
  if (!clean) {
    if (cur && (!owner || cur.owner === owner)) { _phases.delete(sid); if (sid === _currentSid()) render(); }
    return;
  }
  if (cur && cur.text === clean && cur.owner === owner) return;
  _phases.set(sid, { owner, text: clean });
  if (sid === _currentSid()) render();
}

/**
 * Spinner stand-in: same API (element, createElement, start, stop, updateMessage, destroy); its
 * element is a hidden marker, its text the line's phrase. The line stays the turn's one indicator.
 */
export function relay(sid, label = '') {
  const owner = {};
  const el = document.createElement('span');
  el.className = 'turn-status-relay';
  el.hidden = true;
  el.setAttribute('aria-hidden', 'true');
  const r = {
    element: el,
    createElement: () => el,
    start() {}, stop() {},
    updateMessage(text) { setPhase(sid, text, owner); },
    destroy() { el.remove(); setPhase(sid, '', owner); r.element = null; },
  };
  if (label) setPhase(sid, label, owner);
  return r;
}


function _ensureStyle() {
  if (document.getElementById(STYLE_ID)) return;
  const st = document.createElement('style');
  st.id = STYLE_ID;
  st.textContent = `
.turn-status { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2) var(--space-3);
  margin: var(--space-2) 0 var(--space-3); padding: 0 var(--space-2); min-width: 0; max-width: 100%;
  box-sizing: border-box; font-size: var(--text-xs); color: color-mix(in srgb, var(--fg) max(70%, var(--fg-min)), transparent); }
.turn-status[hidden] { display: none; }
.chat-history > .chat-tail { user-select: none; }
.chat-history > .turn-status-main-line { margin: 0 0 var(--space-3); }
.turn-finished { font-size: var(--text-xs); color: color-mix(in srgb, var(--fg) max(55%, var(--fg-min)), transparent);
  padding: 0 var(--space-2); margin: 0 0 var(--space-3); min-width: 0; overflow-wrap: anywhere; }
.chat-history > .turn-status-main-line + .turn-finished { margin-top: calc(-1 * var(--space-2)); }
.turn-finished[hidden] { display: none; }
.turn-status .turn-status-detail[hidden], .turn-status .turn-status-elapsed[hidden] { display: none; }
.turn-status .turn-status-main, .turn-status .turn-status-lookout { display: inline-flex; align-items: center;
  gap: var(--space-2); min-width: 0; }
.turn-status .turn-status-label { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.turn-status .turn-status-detail, .turn-status .turn-status-elapsed { white-space: nowrap; opacity: .8; }
.turn-status .turn-status-elapsed::before { content: '·'; margin-right: var(--space-2); }
.turn-status[data-state="waiting"] .turn-status-label { color: var(--fg); font-weight: 600; }
.turn-status[data-state="error"] .turn-status-label { color: var(--color-error); }
/* reply bubble with nothing but the relay marker waits unseen; the line below says what happens */
.chat-history > .msg-ai:has(> .body > .turn-status-relay):not(:has(> .body > :not(.turn-status-relay):not(.stream-content:empty))) { display: none; }
.turn-status .turn-status-stop { height: 20px; }
.turn-status[data-has-info] .turn-status-main { cursor: pointer; }
.turn-status .turn-status-info { flex-basis: 100%; min-width: 0; overflow-wrap: anywhere; opacity: .8; }
.turn-status .turn-status-info[hidden] { display: none; }
.turn-status-spin { display: inline-block; flex: none; width: 10px; height: 10px; box-sizing: border-box;
  border: var(--border-width, 1px) solid var(--border); border-top-color: var(--red); border-radius: 50%;
  animation: turn-status-spin .9s linear infinite; }
@keyframes turn-status-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .turn-status-spin { animation-duration: 3s; } }
.chat-messenger .turn-status-cm { margin: 0; padding: var(--space-2) var(--space-3); border-top: var(--border-width, 1px) solid var(--border); }
.chat-messenger .turn-finished-cm { margin: 0; padding: var(--space-2) var(--space-3);
  border-top: var(--border-width, 1px) solid var(--border); }
.chat-messenger .turn-status-cm + .turn-finished-cm { padding-top: 0; border-top: 0; }
.lookout-working-row { display: flex; align-items: center; gap: var(--space-2); font-size: var(--text-xs);
  color: color-mix(in srgb, var(--fg) max(70%, var(--fg-min)), transparent); padding: var(--space-2) 0; }`;
  document.head.appendChild(st);
}

function _skeleton(d, lk, withStop, inLog, speak) {
  let html = '';
  // Only label is live; clocks would re-announce. #turn-status-sr speaks for the log copy.
  const live = !inLog && speak ? ' role="status" aria-live="polite"' : '';
  const quiet = inLog ? ' aria-hidden="true"' : '';
  if (d) {
    html += `<span class="turn-status-main"${quiet}>${d.spin ? spinnerHtml() : ''}`
      + `<span class="turn-status-label"${live}></span>`
      + '<span class="turn-status-detail" aria-hidden="true"></span>'
      + '<span class="turn-status-elapsed" aria-hidden="true"></span></span>';
    if (d.runAnyway) {
      html += '<button type="button" class="memory-toolbar-btn turn-status-stop turn-status-run-anyway" title="Send now; the other chat then reads its whole prompt again">Run anyway</button>';
    }
    if (withStop) {
      html += '<button type="button" class="memory-toolbar-btn turn-status-stop" title="Stop this turn" aria-label="Stop this turn">Stop</button>';
    }
  }
  if (d) html += `<span class="turn-status-info"${quiet} hidden></span>`;
  if (lk) {
    html += `<span class="turn-status-lookout"${quiet}>${spinnerHtml()}`
      + `<span class="turn-status-label turn-status-lk-label"${live}></span></span>`;
  }
  return html;
}

function _setText(el, text) {
  if (el && el.textContent !== text) el.textContent = text;
}

function _paint(el, d, lk, withStop, inLog = false, speak = false) {
  const state = d ? (d.live ? 'live' : d.end) : 'lookout';
  const stop = !!(d && d.live && withStop);
  const shape = `${state}|${d ? (d.spin ? 's' : '-') : 'x'}|${stop ? 'stop' : ''}|${lk ? 'lk' : ''}|${speak ? 'say' : ''}|${d && d.runAnyway ? 'ra' : ''}`;
  if (el._shape !== shape) {
    el._shape = shape;
    const hadFocus = !!(document.activeElement && el.contains(document.activeElement));
    el.innerHTML = _skeleton(d, lk, stop, inLog, speak);
    const btn = el.querySelector('.turn-status-stop:not(.turn-status-run-anyway)');
    btn?.addEventListener('click', _onStop);
    el.querySelector('.turn-status-run-anyway')?.addEventListener('click', (e) => runAnyway(_currentSid(), e.currentTarget));
    el.querySelector('.turn-status-main')?.addEventListener('click', () => { el._more = !el._more; render(); });
    if (hadFocus) {
      try { (btn || (inLog ? document.getElementById('message') : null))?.focus({ preventScroll: true }); } catch (_) {}
    }
  }
  if (d) {
    const lbl = el.querySelector('.turn-status-main > .turn-status-label');
    _setText(lbl, d.label);
    if (lbl) { if (d.title) lbl.title = d.title; else lbl.removeAttribute('title'); }
    const det = el.querySelector('.turn-status-detail');
    const bg = d.live ? _background.get(_currentSid()) : '';
    const detail = [d.detail, bg].filter(Boolean).join(' · ');
    _setText(det, detail);
    if (det) det.hidden = !detail;
    const info = el.querySelector('.turn-status-info');
    _setText(info, d.title || '');
    if (info) info.hidden = !(el._more && d.title);
    if (d.title) el.dataset.hasInfo = ''; else delete el.dataset.hasInfo;
    const clock = el.querySelector('.turn-status-elapsed');
    _setText(clock, d.elapsed == null ? '' : formatSeconds(d.elapsed));
    if (clock) clock.hidden = d.elapsed == null;
  }
  if (lk) _setText(el.querySelector('.turn-status-lk-label'), `Lookout: ${lk.label}`);
  el.dataset.state = state;
  el.hidden = !d && !lk;
}

/** Send a request held for another chat's model cache now. */
export async function runAnyway(sid, btn = null) {
  if (!sid) return false;
  if (btn) btn.disabled = true;
  try {
    await apiJson(`/api/chat/run_anyway/${encodeURIComponent(sid)}`, { method: 'POST' });
    return true;
  } catch (_) {
    if (btn && btn.isConnected) btn.disabled = false;
    return false;
  }
}

/** Can this tab Stop the shown chat's run? */
function _canStop(sid) {
  const cm = window.chatModule;
  if (!cm || !sid) return false;
  return (sid === _currentSid() && cm.isStreaming?.() === true) || cm.knowsRunOf?.(sid) === true;
}

function _onStop(e) {
  return stop(_currentSid(), e && e.currentTarget);
}

/** Stop for a chat: own stream via composer, else exact-run Stop, else none. */
export async function stop(sid, btn = null) {
  const cm = window.chatModule;
  if (!sid) return;
  if (sid === _currentSid() && cm?.isStreaming?.() === true) {
    window.__outisQueueStreamingSubmit = 0;
    const form = document.getElementById('chat-form');
    if (form) {
      if (form.requestSubmit) form.requestSubmit();
      else form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    }
    return;
  }
  const pending = cm?.stopRunOf?.(sid);
  if (!pending) return;
  if (btn) btn.disabled = true;
  let res = null;
  try { res = await pending; } catch (_) { res = null; }
  const t = _turns.get(sid);
  if (res && res.stopped) {
    stopRequested(sid);
    if (t && t.live) {
      const detached = !t.observed;
      _finish(t, 'stopped');
      if (detached) { try { window.sessionModule?.clearStreaming?.(sid); } catch (_) {} }
    }
  } else {
    if (btn && btn.isConnected) btn.disabled = false;
    if (t && t.live) _poll(t);
  }
}

function _visible(t) {
  return !!t && (t.live || t.end !== 'finished');
}

function _rowVisible(t) {
  if (!t) return false;
  if (t.end === 'finished') return _now() - t.endAt < TURN_STATUS_FINISHED_MS;
  return true;
}

/** Last answer's stored time (epoch ms), else 0. */
function _storedEnd(hist, lastMsg) {
  const own = lastMsg && lastMsg.dataset.at ? Date.parse(lastMsg.dataset.at) : NaN;
  if (Number.isFinite(own)) return own;
  const stamps = hist.querySelectorAll('.role-timestamp');
  const last = stamps[stamps.length - 1];
  if (!last || !last.dataset.at || last.closest('.msg-user')) return 0;
  const users = hist.querySelectorAll(':scope > .msg-user');
  const lastUser = users[users.length - 1];
  if (lastUser && (lastUser.compareDocumentPosition(last) & Node.DOCUMENT_POSITION_PRECEDING)) return 0;
  const at = Date.parse(last.dataset.at);
  return Number.isFinite(at) ? at : 0;
}

/** Shown chat's latest turn end (epoch ms); 0 = no stamp (running, waiting,
 * user / slash last). Stored answer time beats this tab's end time. */
function _stampAt(sid, t, d, hist) {
  if (!hist || (t && t.live) || (d && (d.live || d.end === 'waiting'))) return 0;
  const msgs = hist.querySelectorAll(':scope > .msg');
  const lastMsg = msgs[msgs.length - 1];
  if (!lastMsg || lastMsg.dataset.source === 'slash') return 0;
  if (lastMsg.classList.contains('msg-user')) {
    const end = lastMsg.dataset.turnEndAt ? Date.parse(lastMsg.dataset.turnEndAt) : NaN;
    return Number.isFinite(end) ? end : 0;
  }
  return _storedEnd(hist, lastMsg) || _ended.get(sid) || 0;
}

/** Shown answer deleted: drop its time. */
export function forget(sid) {
  if (!sid) return;
  _ended.delete(sid);
  render();
}

function _armMidnight() {
  if (_midnightTimer) return;
  const n = new Date();
  const next = new Date(n.getFullYear(), n.getMonth(), n.getDate() + 1, 0, 0, 1);
  _midnightTimer = setTimeout(() => { _midnightTimer = null; render(); }, Math.max(1000, next - n));
}

/** Keep tail (job host, line, stamp) last, in order. */
function _keepTail(hist) {
  if (!hist) return;
  const host = hist.querySelector(':scope > .nb-job-host');
  const tail = [host, document.getElementById(LINE_ID), document.getElementById(STAMP_ID)]
    .filter(el => el && el.parentElement === hist);
  if (!tail.length) return;
  let ok = true;
  let el = hist.lastElementChild;
  for (let i = tail.length - 1; i >= 0; i--, el = el && el.previousElementSibling) {
    if (el !== tail[i]) { ok = false; break; }
  }
  if (ok) return;
  const atBottom = hist.scrollHeight - hist.scrollTop - hist.clientHeight < 8;
  const inTail = new Set(tail);
  const strays = [];
  for (let n = tail[0].nextSibling; n; n = n.nextSibling) if (!inTail.has(n)) strays.push(n);
  strays.forEach(n => _moveBefore(hist, n, tail[0]));
  let k = hist.lastElementChild;
  let ordered = true;
  for (let i = tail.length - 1; i >= 0; i--, k = k && k.previousElementSibling) {
    if (k !== tail[i]) { ordered = false; break; }
  }
  if (!ordered) {
    const line = document.getElementById(LINE_ID);
    const focused = line && line.contains(document.activeElement) ? document.activeElement : null;
    tail.forEach(n => _moveBefore(hist, n, null));
    if (focused && document.activeElement !== focused && focused.isConnected) {
      try { focused.focus({ preventScroll: true }); } catch (_) {}
    }
  }
  if (atBottom) hist.scrollTop = hist.scrollHeight;
}

function _moveBefore(parent, node, ref) {
  if (typeof parent.moveBefore === 'function') {
    try { parent.moveBefore(node, ref); return; } catch (_) { /* not movable: insert */ }
  }
  parent.insertBefore(node, ref);
}

function _tailEl(hist, id, cls) {
  let el = document.getElementById(id);
  if (!el) {
    el = document.createElement('div');
    el.id = id;
    el.className = cls;
    // Focusable Stop: never aria-hidden.
    if (id === LINE_ID) el.setAttribute('aria-live', 'off');
    else el.setAttribute('aria-hidden', 'true');
  }
  if (el.parentElement !== hist) {
    const atBottom = hist.scrollHeight - hist.scrollTop - hist.clientHeight < 8;
    hist.appendChild(el);
    if (atBottom) hist.scrollTop = hist.scrollHeight;
  }
  return el;
}

/** Is #turn-status-sr audible? */
function _srHeard(hist) {
  const sr = document.getElementById(SR_ID);
  if (!hist || !sr || !sr.isConnected) return false;
  return sr.getClientRects().length > 0 && !sr.closest('[inert], [aria-hidden="true"]');
}

function _announce(hist, text) {
  let sr = document.getElementById(SR_ID);
  if (!hist) { if (sr) sr.remove(); return; }
  if (!sr) {
    sr = document.createElement('div');
    sr.id = SR_ID;
    sr.className = 'a11y-visually-hidden';
    sr.setAttribute('role', 'status');
    sr.setAttribute('aria-live', 'polite');
  }
  if (sr.previousElementSibling !== hist) hist.after(sr);
  _setText(sr, text);
}

/** Repaint current chat's line, stamp, list dots. */
export function render() {
  _ensureStyle();
  const sid = _currentSid();
  const t = _turns.get(sid);
  const lk = _lookouts.get(sid);
  const d = _visible(t) ? _describe(t) : (t && t.live ? null : _idleState(sid));
  const hist = document.getElementById('chat-history');
  const at = _stampAt(sid, t, d, hist);
  const on = at ? _background.get(sid) || '' : '';
  // A goal's first turn just ended: its snapshot is not here yet
  const hold = at && !on && t && _now() - t.endAt < GOAL_HOLD_MS && (window.chatType?.running?.() || window.chatType?.get?.() === 'goal');
  if (hold) setTimeout(render, GOAL_HOLD_MS);
  const stampText = !at || hold ? '' : on ? `${finishedText(at).replace('Finished at', 'Last answer at')} · ${on}` : finishedText(at);
  let line = document.getElementById(LINE_ID);
  if (!d && !lk) {
    if (line && line.contains(document.activeElement)) {
      try { document.getElementById('message')?.focus({ preventScroll: true }); } catch (_) {}
    }
    if (line) line.remove();
  } else if (hist) {
    line = _tailEl(hist, LINE_ID, 'turn-status turn-status-main-line chat-tail');
    _paint(line, d, lk, _canStop(sid), true);
  }
  let stamp = document.getElementById(STAMP_ID);
  if (!stampText) {
    if (stamp) stamp.remove();
  } else if (hist) {
    stamp = _tailEl(hist, STAMP_ID, 'turn-finished chat-tail');
    _setText(stamp, stampText);
    stamp.dataset.at = String(at);
    _armMidnight();
  }
  _keepTail(hist);
  _announce(hist, [d ? d.label : '', lk ? `Lookout: ${lk.label}` : '', stampText].filter(Boolean).join('. '));
  const panel = document.querySelector('#chat-messenger .cm-panel');
  let cm = panel && panel.querySelector('.turn-status-cm');
  if (panel && (d || lk)) {
    if (!cm) {
      cm = document.createElement('div');
      cm.className = 'turn-status turn-status-cm';
      panel.insertBefore(cm, panel.querySelector('.cm-compose'));
    }
    _paint(cm, d, lk, _canStop(sid), false, !_srHeard(hist));
  } else if (cm) cm.remove();
  let cmStamp = panel && panel.querySelector('.turn-finished-cm');
  if (panel && stampText) {
    if (!cmStamp) {
      cmStamp = document.createElement('div');
      cmStamp.className = 'turn-finished turn-finished-cm';
      cmStamp.setAttribute('aria-hidden', 'true');
    }
    if (cmStamp.nextElementSibling !== panel.querySelector('.cm-compose')) {
      panel.insertBefore(cmStamp, panel.querySelector('.cm-compose'));
    }
    _setText(cmStamp, stampText);
  } else if (cmStamp) cmStamp.remove();
  _watchRows();
  _watchHistory(hist);
  _watchMessenger();
  _decorateRows();
  _decorateLookout(sid);
}

let _histObserver = null;
let _histObserved = null;
function _watchHistory(hist) {
  if (!hist || _histObserved === hist || typeof MutationObserver === 'undefined') return;
  if (_histObserver) _histObserver.disconnect();
  _histObserved = hist;
  let queued = false;
  const inTail = (n) => !!(n && n.nodeType === 1 ? n.closest?.('.chat-tail') : n?.parentElement?.closest?.('.chat-tail'));
  _histObserver = new MutationObserver((records) => {
    const news = records.some(r => !inTail(r.target)
      && !(r.target === hist && r.type === 'childList'
        && [...r.addedNodes, ...r.removedNodes].every(n => n.nodeType !== 1 || isChatTail(n))));
    if (!news) return;
    _keepTail(hist);
    const lostTail = records.some(r => [...r.removedNodes].some(n => n.id === LINE_ID || n.id === STAMP_ID))
      && ![LINE_ID, STAMP_ID].some(id => document.getElementById(id)?.parentElement === hist);
    if (lostTail) { render(); return; }
    const live = _turns.get(_currentSid())?.live;
    if (queued || (live && document.getElementById(LINE_ID)?.parentElement === hist)) return;
    queued = true;
    setTimeout(() => { queued = false; render(); }, 0);
  });
  _histObserver.observe(hist, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
}

let _messengerObserver = null;
let _messengerSeen = null;
function _watchMessenger() {
  if (_messengerObserver || typeof MutationObserver === 'undefined' || !document.body) return;
  _messengerSeen = document.getElementById('chat-messenger');
  _messengerObserver = new MutationObserver(() => {
    const el = document.getElementById('chat-messenger');
    if (!el || el === _messengerSeen) return;
    _messengerSeen = el;
    render();
  });
  _messengerObserver.observe(document.body, { childList: true });
}

function _watchRows() {
  if (_rowObserver || typeof MutationObserver === 'undefined') return;
  const list = document.getElementById('session-list');
  if (!list) return;
  let queued = false;
  _rowObserver = new MutationObserver(() => {
    if (queued || !_turns.size) return;
    queued = true;
    setTimeout(() => { queued = false; _decorateRows(); }, 0);
  });
  _rowObserver.observe(list, { childList: true, subtree: true });
}

function _clearRow(sid) {
  const star = document.querySelector(`.session-star[data-session-id="${CSS.escape(sid)}"]`);
  if (star && star.dataset.turnStatus) { star.removeAttribute('title'); delete star.dataset.turnStatus; }
}

function _decorateRows() {
  _turns.forEach((t, sid) => {
    const star = document.querySelector(`.session-star[data-session-id="${CSS.escape(sid)}"]`);
    if (!star) return;
    const d = _rowVisible(t) || t.end === 'waiting' ? _describe(t) : null;
    const tip = d ? `${d.label}${d.live ? ' · ' + formatSeconds(d.elapsed) : ''}` : '';
    if (tip) {
      if (star.dataset.turnStatus !== tip || star.title !== tip) { star.dataset.turnStatus = tip; star.title = tip; }
    } else if (star.dataset.turnStatus) { star.removeAttribute('title'); delete star.dataset.turnStatus; }
  });
}

const _COW_STOP_MS = 5000;
function _cowRoll(el) {
  const r = (a, b) => a + Math.random() * (b - a);
  const set = (k, v) => el.style?.setProperty?.(k, v);
  set('--cow-left', `${-r(9, 22).toFixed(1)}deg`);
  set('--cow-right', `${r(6, 17).toFixed(1)}deg`);
  const turn = Math.random();
  set('--cow-turn', turn < 0.2 ? '0deg' : turn < 0.55 ? '-360deg' : '360deg');
}
function _cowWorking(el, on) {
  if (!el) return;
  if (!el._cowIter && el.addEventListener) {
    el._cowIter = (e) => {
      if (e.animationName !== 'cow-look' && e.animationName !== 'cow-pulse') return;
      if (el._cowStop) { _cowOff(el); return; }
      _cowRoll(el);
    };
    el.addEventListener('animationiteration', el._cowIter);
  }
  if (on) {
    clearTimeout(el._cowStop);
    el._cowStop = 0;
    if (!el._cowOn) { _cowRoll(el); el._cowOn = true; el.classList.toggle('lookout-working', true); }
  } else if (el._cowOn && !el._cowStop) {
    if (!el.addEventListener) { _cowOff(el); return; }
    el._cowStop = setTimeout(() => _cowOff(el), _COW_STOP_MS);
  }
}
function _cowOff(el) {
  clearTimeout(el._cowStop);
  el._cowStop = 0;
  el._cowOn = false;
  el.classList.toggle('lookout-working', false);
}

function _decorateLookout(sid) {
  const avatar = document.querySelector('#lookout-host .lookout-avatar');
  const lk = sid === _currentSid() ? _lookouts.get(sid) : null;
  _cowWorking(document.getElementById('top-lookout'), !!lk);
  if (!avatar) return;
  _cowWorking(avatar, !!lk);
  if (lk) {
    const mine = `Lookout: ${lk.label}`;
    if (avatar.title !== mine) {
      if (avatar.title !== avatar._turnStatusTitle) avatar.dataset.turnStatusTitle = avatar.title || '';
      avatar.title = mine;
      avatar._turnStatusTitle = mine;
    }
  } else {
    if (avatar.dataset.turnStatusTitle !== undefined) {
      if (avatar.title === avatar._turnStatusTitle) avatar.title = avatar.dataset.turnStatusTitle;
      delete avatar.dataset.turnStatusTitle;
      avatar._turnStatusTitle = '';
    }
  }
}

function _tick() {
  const now = _now();
  let busy = false;
  _turns.forEach((t, sid) => {
    if (t.live) {
      busy = true;
      const silent = (now - t.lastByteAt) / 1000;
      const sincePoll = now - (t.polledAt || 0);
      if ((!t.observed && sincePoll >= TURN_STATUS_POLL_MS)
          || (t.observed && silent >= TURN_STATUS_DEAD_S && sincePoll >= TURN_STATUS_POLL_MS)) _poll(t);
    } else if (t.end === 'finished' && now - t.endAt < TURN_STATUS_FINISHED_MS + TICK_MS) {
      busy = true;
    } else if (t.end === 'finished') {
      _turns.delete(sid);
      _clearRow(sid);
    }
  });
  const rec = _records.get(_currentSid());
  if (rec && recordLive(rec.state) && !rec.ended_at) busy = true;
  render();
  if (!busy) { clearInterval(_timer); _timer = null; }
}

function _ensureTimer() {
  if (!_timer) _timer = setInterval(_tick, TICK_MS);
}

window.addEventListener('outis:chat-switched', (e) => {
  const from = e && e.detail && e.detail.from;
  const t = from ? _turns.get(from) : null;
  if (t && !t.live && t.end === 'waiting' && from !== _currentSid()) {
    try { window.sessionModule?.markStreamComplete?.(from, { force: true }); } catch (_) {}
  }
  render();
});
try { if (document.head) _ensureStyle(); } catch (_) {}

window.addEventListener('outis:autonomy', (e) => {
  const snap = e && e.detail;
  const sid = snap && snap.session_id;
  if (!sid) return;
  if (snap.turn) setRecord(sid, snap.turn);
  if (Array.isArray(snap.statuses)) {
    const lk = snap.statuses.find(r => r && r.kind === 'lookout_review' && r.id === sid);
    setLookout(sid, { running: !!lk && recordLive(lk.state), label: lk ? (lk.label || '') : '' });
  }
});

import('../ui/live.js').then((live) => {
  live.subscribe('status', (ping) => {
    _turns.forEach((t, sid) => {
      if (!t.live || t.observed || sid === _currentSid()) return;
      if (ping.resync || live.touches(ping, sid)) _poll(t);
    });
  });
}).catch(() => { /* no feed (tests, old browsers) */ });

const turnStatus = {
  begin, activity, event, stopRequested, stop, end, forget, setLookout, setRecord, recordOf, stateOf, render, spinnerHtml,
  formatSeconds, endFromServer, toolWords, setBackground, setPhase, relay,
};
try { window.turnStatus = turnStatus; } catch (_) {}
export default turnStatus;
