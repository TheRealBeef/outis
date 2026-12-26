/** Research job queue: add, start, monitor, cancel. The one research store on the web: fed by `research` /
 * `status` pings (one `/api/research/active` read per burst) with a 60 s backstop while a run is live; clocks
 * from the server `started_at` / `ended_at`; phase words from the server (`phase_label`). Chat dots, the chat
 * research card, the inline chat timer and the Research window read it. */

import { once as tabsOnce } from '../ui/boot/tabs.js';
import { subscribe as liveSubscribe, connected as liveConnected, debounce } from '../ui/live.js';
import Storage from '../ui/boot/storage.js';
import { apiJson } from '../ui/boot/http.js';
import { BACKSTOP_MS } from '../ui/widgets/statusChip.js';

let _jobs = [];
// stopped = partial report saved; opens like done, never labelled finished
const _READABLE = new Set(['done', 'stopped']);
export function hasReport(job) { return !!job && _READABLE.has(job.status); }
export function stoppedLabel(job) {
  const reason = String(job?.stoppedReason || '').trim();
  return reason ? `Stopped early: ${reason}` : 'Stopped early';
}
function _finalStatus(st) {
  return _READABLE.has(st) || st === 'cancelled' ? st : 'error';
}
let _apiBase = '';
let _renderCb = null;
let _idCounter = 0;

const _DISMISSED_KEY = 'outis-research-dismissed';
function _loadDismissed() {
  try {
    return new Set(Storage.getJSON(_DISMISSED_KEY, []));
  } catch { return new Set(); }
}
function _saveDismissed(set) {
  Storage.setJSON(_DISMISSED_KEY, [...set]);
}
function _isDismissed(id) { return _loadDismissed().has(id); }
function _markDismissed(ids) {
  const set = _loadDismissed();
  for (const id of ids) set.add(id);
  _saveDismissed(set);
}

let _activePollInterval = null;
let _lastActivePoll = 0;
let _liveOff = null;
let _started = false;
let _fetchedAt = 0;
const ACTIVE_POLL_MS = 20000;
const PING_DEBOUNCE_MS = 250;
const _subs = new Set();
let _trashListener = null;
let _activePollInFlight = false;
let _librarySyncInFlight = false;
let _lastLibrarySyncAt = 0;
const _LIBRARY_SYNC_MIN_MS = 120000;

export function init(apiBase) {
  _apiBase = apiBase || '';
  _start();
  _reconnectActive({ includeLibrary: true, forceLibrary: true });
  if (!_trashListener) {
    _trashListener = (e) => { if (e?.detail?.source === 'research') _syncLibrary({ force: true }); };
    document.addEventListener('trash:restored', _trashListener);
  }
}

const _pinged = debounce(() => _reconnectActive(), PING_DEBOUNCE_MS);

/** Feed + backstop, once per page (chat modules may read the store before the Research window inits it). */
function _start() {
  if (_started) return;
  _started = true;
  _activePollInterval = setInterval(() => {
    if (document.hidden) return;
    const since = Date.now() - _lastActivePoll;
    if (liveConnected()) {
      if (!_jobs.some(isLive) || since < BACKSTOP_MS) return;
    } else if (since < ACTIVE_POLL_MS) return;
    _reconnectActive();
  }, ACTIVE_POLL_MS);
  if (!_liveOff) {
    const offR = liveSubscribe('research', () => _pinged());
    const offS = liveSubscribe('status', (p) => {
      if (p.resync || (Array.isArray(p.what) && p.what.includes('research'))) _pinged();
    });
    _liveOff = () => { offR(); offS(); };
  }
}

/** Ensure the store runs and read now (a chat that just started research). */
export function refresh() {
  _start();
  return _reconnectActive();
}

/** fn() on every store change; returns unsubscribe. */
export function subscribe(fn) {
  _start();
  _subs.add(fn);
  if (!_fetchedAt) void _reconnectActive();
  return () => _subs.delete(fn);
}

export function job(id) { return _jobs.find(j => j.id === id) || null; }

/** Runs reporting to a chat: the chat's own research (id = chat) and background runs it started. */
export function forChat(sid) {
  if (!sid) return [];
  return _jobs.filter(j => j.id === sid || j.chatId === sid);
}

export function isLive(j) { return !!j && j.status === 'running'; }

/** Elapsed = (ended || now) - started, both server times; null until the server start is known. */
export function elapsedMs(j, now = Date.now()) {
  if (!j || !j.startedAt) return null;
  return Math.max(0, (j.endedAt || now) - j.startedAt);
}

/** Server phase words + counted facts ("Reading sources · round 2 · 14 sources"). */
export function phaseText(j) {
  if (!j) return '';
  return [j.phaseLabel, j.facts].filter(Boolean).join(' · ');
}

/** `data-since` / `data-until` attributes of a clock (shared ticker, ui/widgets/ticker.js). */
export function clockAttrs(j) {
  if (!j || !j.startedAt) return '';
  return `data-since="${Math.round(j.startedAt)}"${j.endedAt ? ` data-until="${Math.round(j.endedAt)}"` : ''}`;
}

/** Last time the server answered (ms; 0 = not yet). */
export function fetchedAt() { return _fetchedAt; }

/** Seed / refresh one run from a status payload (`/api/research/status/{id}`), e.g. a chat after reload. */
export function track(id, d) {
  if (!id || !d) return null;
  _start();
  let j = job(id);
  if (!j) {
    if (d.status !== 'running') return null;
    j = _blankJob(id, d.query || '');
    _jobs.push(j);
  }
  _apply(j, d);
  if (d.status && d.status !== 'running' && j.status === 'running') _finishFromServer(j, d);
  else _notify();
  return j;
}

export function adoptSession(sessionId) {
  if (!sessionId || _jobs.some(j => j.id === sessionId)) return;
  _reconnectActive();
}

export function refreshLibrary(options = {}) {
  return _syncLibrary(options);
}

function _blankJob(id, query) {
  return {
    id, query, status: 'running', progress: {},
    startedAt: null, endedAt: null, elapsed: 0, phaseLabel: '', facts: '', chatId: null,
    result: null, sources: null, findings: null,
    source_state: '', source_coverage: {}, navigation_trace: [], action_trace: [],
    errorMsg: null, avgDuration: null, modelName: null,
    category: '', mode: 'research', projectId: null, settings: {},
  };
}

const _sec = (v) => (Number(v) > 0 ? Math.floor(Number(v)) * 1000 : null);

/** Server fields onto a job (status payloads of /active, /status, /start). */
function _apply(j, d) {
  if (d.query) j.query = d.query;
  if (d.progress && typeof d.progress === 'object') j.progress = d.progress;
  if (_sec(d.started_at)) j.startedAt = _sec(d.started_at);
  if (_sec(d.ended_at)) j.endedAt = _sec(d.ended_at);
  if (typeof d.phase_label === 'string' && d.phase_label) j.phaseLabel = d.phase_label;
  if (typeof d.facts === 'string') j.facts = d.facts;
  if (d.chat_id) j.chatId = d.chat_id;
  if (d.project_id) j.projectId = d.project_id;
  if (d.source_state) j.source_state = d.source_state;
  if (d.source_coverage) j.source_coverage = d.source_coverage;
  if (Array.isArray(d.navigation_trace)) j.navigation_trace = d.navigation_trace;
  if (Array.isArray(d.action_trace)) j.action_trace = d.action_trace;
  if (d.category) j.category = d.category;
  if (d.mode) j.mode = d.mode;
  if (d.avg_duration) j.avgDuration = d.avg_duration;
  if (d.stopped_reason) j.stoppedReason = d.stopped_reason;
  if (d.error) j.errorMsg = d.error;
  j.elapsed = elapsedMs(j) ?? j.elapsed ?? 0;
}

function _finishFromServer(j, d) {
  _finishJob(j, d.status === 'idle' ? 'done' : _finalStatus(d.status));
  if (hasReport(j)) _fetchResult(j);
}

/** A run this tab saw live is neither live nor recently ended on the server: ask once how it ended. */
async function _settleGone(j) {
  try {
    const res = await fetch(`${_apiBase}/api/research/status/${encodeURIComponent(j.id)}`, { credentials: 'same-origin' });
    if (j.status !== 'running') return;
    if (!res.ok) { _finishJob(j, 'error'); return; }
    const d = await res.json();
    if (d.status === 'running') return;
    _apply(j, d);
    _finishFromServer(j, d);
  } catch { /* next ping / backstop */ }
}

async function _reconnectActive(options = {}) {
  if (_activePollInFlight) {
    _againAfter = true;
    if (options.includeLibrary) void _syncLibrary({ force: !!options.forceLibrary });
    return;
  }
  _activePollInFlight = true;
  _lastActivePoll = Date.now();
  try {
    const res = await fetch(`${_apiBase}/api/research/active`, { credentials: 'same-origin' });
    if (res.ok) {
      const data = await res.json();
      const live = new Set();
      for (const task of (data.active || [])) {
        live.add(task.session_id);
        let j = job(task.session_id);
        if (!j) { j = _blankJob(task.session_id, task.query); _jobs.push(j); }
        else if (j.status !== 'running') continue;
        _apply(j, task);
      }
      _mergeServerQueue(Array.isArray(data.queued) ? data.queued : []);
      const ended = new Map((data.ended || []).map(t => [t.session_id, t]));
      for (const [id, t] of ended) {
        const j = job(id);
        if (j && !isLive(j) && _sec(t.ended_at)) { j.endedAt = _sec(t.ended_at); j.elapsed = elapsedMs(j) ?? j.elapsed; }
      }
      for (const j of _jobs.filter(isLive)) {
        if (live.has(j.id) || String(j.id).startsWith('pending-')) continue;
        const t = ended.get(j.id);
        if (t) { _apply(j, t); _finishFromServer(j, t); } else void _settleGone(j);
      }
      _fetchedAt = Date.now();
    }

    if (options.includeLibrary) await _syncLibrary({ force: !!options.forceLibrary });
    _notify();
  } catch {
  } finally {
    _activePollInFlight = false;
    if (_againAfter) { _againAfter = false; void _reconnectActive(); }
  }
}
let _againAfter = false;

async function _syncLibrary(options = {}) {
  const now = Date.now();
  if (_librarySyncInFlight) return;
  if (!options.force && now - _lastLibrarySyncAt < _LIBRARY_SYNC_MIN_MS) return;
  _librarySyncInFlight = true;
  try {
    const libRes = await fetch(`${_apiBase}/api/research/library?sort=recent&limit=20`, { credentials: 'same-origin' });
    if (libRes.ok) {
      const libData = await libRes.json();
      const dismissed = _loadDismissed();
      for (const item of (libData.research || [])) {
        if (!_READABLE.has(item.status)) continue;
        if (dismissed.has(item.id)) continue;
        const elapsed = item.duration ? _parseDuration(item.duration) : 0;
        const existing = _jobs.find(j => j.id === item.id);
        if (existing) {
          let changed = false;
          const updates = {
            query: item.query || existing.query,
            status: item.status,
            stoppedReason: item.stopped_reason || '',
            elapsed: elapsed || existing.elapsed || 0,
            sourceCount: item.source_count || existing.sourceCount || 0,
            thumbnail: item.thumbnail || existing.thumbnail || '',
            category: item.category || existing.category || '',
            mode: item.mode || existing.mode || 'research',
            _fromLibrary: true,
          };
          for (const [key, value] of Object.entries(updates)) {
            if (existing[key] !== value) {
              existing[key] = value;
              changed = true;
            }
          }
          if (changed) _notify();
          continue;
        }
        const startedAt = _sec(item.started_at);
        _jobs.push({
          id: item.id, query: item.query, status: item.status,
          stoppedReason: item.stopped_reason || '',
          progress: {}, startedAt, endedAt: _sec(item.completed_at) || (startedAt && elapsed ? startedAt + elapsed : null),
          elapsed, result: null, sources: null, findings: null,
          sourceCount: item.source_count || 0,
          thumbnail: item.thumbnail || '',
          category: item.category || '',
          mode: item.mode || 'research',
          errorMsg: null, avgDuration: null, modelName: null,
          settings: { max_rounds: item.rounds || 8 },
          _fromLibrary: true,
        });
      }
    }
    _lastLibrarySyncAt = Date.now();
    _notify();
  } catch {}
  finally {
    _librarySyncInFlight = false;
  }
}

function _parseDuration(s) {
  if (!s) return 0;
  const t = String(s).trim();
  const clock = /^(?:(\d+):)?(\d+):(\d{2})$/.exec(t);
  if (clock) return ((+(clock[1] || 0) * 60 + +clock[2]) * 60 + +clock[3]) * 1000;
  let sec = 0;
  for (const [, n, u] of t.matchAll(/(\d+(?:\.\d+)?)\s*(h|m|s)\b/gi)) sec += +n * ({ h: 3600, m: 60, s: 1 }[u.toLowerCase()]);
  if (!sec) { const m = t.match(/(\d+)/); sec = m ? +m[1] : 0; }
  return Math.round(sec * 1000);
}
export function setRenderCallback(cb) { _renderCb = cb; }
export function getJobs() { return _jobs; }

export function addToQueue(query, settings) {
  const job = _makeJob(query, settings);
  _jobs.push(job);
  _notify();
  return job;
}

export async function startJob(query, settings) {
  const job = addToQueue(query, settings);
  await _launchJob(job);
  return job;
}

export async function startQueued(jobId) {
  const job = _jobs.find(j => j.id === jobId);
  if (!job || job.status !== 'queued') return;
  if (!(await _takeFromServer(job))) return;
  await _launchJob(job);
}

export async function startAllQueued() {
  const queued = _jobs.filter(j => j.status === 'queued');
  await Promise.all(queued.map(async (j) => { if (await _takeFromServer(j)) await _launchJob(j); }));
}

function _mergeServerQueue(items) {
  const ids = new Set(items.map(it => it.id));
  _jobs = _jobs.filter(j => !j.serverQueue || j.status !== 'queued' || ids.has(j.id));
  for (const it of items) {
    if (_jobs.some(j => j.id === it.id)) continue;
    const j = _makeJob(it.query, it.settings || {});
    j.id = it.id;
    j.serverQueue = { id: it.queue_id, index: it.index };
    _jobs.push(j);
  }
}

/** A server-queued row taken out of its queue (started here, edited or removed). False: already started there. */
async function _takeFromServer(job) {
  if (!job?.serverQueue) return true;
  const { id, index } = job.serverQueue;
  let out = null;
  try { out = await apiJson(`${_apiBase}/api/research/queue/${encodeURIComponent(id)}/drop`, { body: { index } }); } catch { /* gone */ }
  job.serverQueue = null;
  job.id = `pending-${++_idCounter}`;
  if (!out?.dropped) { _jobs = _jobs.filter(j => j !== job); _notify(); void refresh(); return false; }
  return true;
}

/** Run queued jobs one at a time on the server: it keeps going with this tab closed (Running shows it). */
export async function startAllQueuedSequential() {
  const queued = _jobs.filter(j => j.status === 'queued' && !j.serverQueue);
  if (!queued.length) return null;
  const spec = _projectSpec ? _projectSpec() : null;
  const items = queued.map(j => ({ query: j.query, settings: { ...(j.settings || {}), ...(spec ? { project: true, spec } : {}) } }));
  let out;
  try {
    out = await apiJson(`${_apiBase}/api/research/queue`, { body: { items }, fallback: 'The queue could not start' });
  } catch (e) {
    for (const j of queued) { j.status = 'error'; j.errorMsg = e.message; }
    _notify();
    return null;
  }
  _jobs = _jobs.filter(j => !queued.includes(j));
  _notify();
  void refresh();
  return out;
}

export async function retryJob(jobId) {
  const job = _jobs.find(j => j.id === jobId);
  if (!job) return;
  job.status = 'queued';
  job.progress = {};
  job.errorMsg = null;
  job.result = null;
  job.sources = null;
  job.findings = null;
  job.elapsed = 0;
  job.startedAt = null;
  job.endedAt = null;
  job.phaseLabel = '';
  job.facts = '';
  job.avgDuration = null;
  _notify();
  await _launchJob(job);
}

export async function cancelJob(id) {
  const job = _jobs.find(j => j.id === id);
  if (!job) return;
  if (job.status === 'queued') { await _takeFromServer(job); job.status = 'cancelled'; _notify(); return; }
  try { await fetch(`${_apiBase}/api/research/cancel/${id}`, { method: 'POST', credentials: 'same-origin' }); } catch {}
  _finishJob(job, 'cancelled');
}

export function removeJob(id, { dismiss = true } = {}) {
  const idx = _jobs.findIndex(j => j.id === id);
  if (idx >= 0) {
    const job = _jobs[idx];
    if (hasReport(job) && dismiss) _markDismissed([id]);
    if (job.serverQueue && job.status === 'queued') void _takeFromServer({ ...job });
    _jobs.splice(idx, 1);
  }
  _notify();
}

/** Undo history delete; restore jobs in `order`. */
export function restoreJobs(list, order = []) {
  for (const job of list || []) {
    if (!job || _jobs.some(j => j.id === job.id)) continue;
    _jobs.push(job);
  }
  const rank = new Map(order.map((id, i) => [id, i]));
  const at = (j, i) => (rank.has(j.id) ? rank.get(j.id) : order.length + i);
  _jobs = _jobs.map((j, i) => [at(j, i), j]).sort((a, b) => a[0] - b[0]).map(p => p[1]);
  _notify();
}

export function clearAll() {
  const doneIds = _jobs.filter(hasReport).map(j => j.id);
  if (doneIds.length) _markDismissed(doneIds);
  _jobs = _jobs.filter(isLive);
  _notify();
}

export function formatElapsed(ms) {
  if (!ms) return '0:00';
  const s = Math.floor(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

let _projectSpec = null;
export function setProjectSpecProvider(fn) { _projectSpec = typeof fn === 'function' ? fn : null; }

function _makeJob(query, settings) {
  return {
    id: `pending-${++_idCounter}`,
    query, settings, status: 'queued',
    progress: {}, elapsed: 0,
    result: null, sources: null, findings: null,
    category: settings?.category || '',
    mode: 'research',
    errorMsg: null, avgDuration: null,
    modelName: null, endpointName: null,
    startedAt: null, endedAt: null, phaseLabel: '', facts: '', chatId: null,
  };
}

async function _launchJob(job) {
  const body = { query: job.query, ...job.settings };
  if (_projectSpec) {
    const spec = _projectSpec();
    if (spec) { body.project = true; body.spec = spec; }
  }
  let data;
  try {
    data = await apiJson(`${_apiBase}/api/research/start`, { body, fallback: 'Research could not start' });
  } catch (e) {
    job.errorMsg = e.message;
    job.status = 'error';
    _notify();
    return;
  }
  job.id = data.session_id;
  if (data.project_id) job.projectId = data.project_id;
  if (data.category) job.category = data.category;
  if (data.mode) job.mode = data.mode;
  job.status = 'running';
  if (_sec(data.started_at)) job.startedAt = _sec(data.started_at);  // server clock, never this tab's
  job.elapsed = 0;
  _notify();
  void refresh();
}

function _finishJob(job, status) {
  job.status = status;
  if (!job.endedAt && job.startedAt) job.endedAt = Date.now();
  job.elapsed = elapsedMs(job) ?? 0;
  if (hasReport(job)) {
    if ('Notification' in window && Notification.permission === 'granted') {
      const title = status === 'stopped' ? 'Research stopped early' : 'Research Complete';
      const body = status === 'stopped' ? `${job.query.slice(0, 80)}\n${stoppedLabel(job)}` : job.query.slice(0, 80);
      tabsOnce('notify:research-job-' + job.id, 60000).then((first) => { if (first) { try { new Notification(title, { body, tag: 'research-job-' + job.id }); } catch {} } });
    }
    if (_onCompleteCb) _onCompleteCb(job);
  }
  _notify();
}

let _onCompleteCb = null;
export function onComplete(cb) { _onCompleteCb = cb; }

async function _fetchResult(job) {
  try {
    const res = await fetch(`${_apiBase}/api/research/result-peek/${job.id}`, {
      method: 'POST', credentials: 'same-origin',
    });
    if (!res.ok) return;
    const d = await res.json();
    job.result = d.result;
    job.sources = d.sources;
    job.findings = d.raw_findings;
    job.analyzed_urls = d.analyzed_urls;
    job.source_state = d.source_state;
    job.source_coverage = d.source_coverage || {};
    job.navigation_trace = Array.isArray(d.navigation_trace) ? d.navigation_trace : [];
    job.action_trace = Array.isArray(d.action_trace) ? d.action_trace : [];
    if (d.category) job.category = d.category;
    if (d.mode) job.mode = d.mode;
    _notify();
  } catch {}
}

function _notify() {
  if (_renderCb) { try { _renderCb(); } catch (err) { console.warn('[research]', err); } }
  for (const fn of [..._subs]) { try { fn(); } catch (err) { console.warn('[research]', err); } }
}
