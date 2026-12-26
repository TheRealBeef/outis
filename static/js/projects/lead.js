// Project Overview and Plan tab, lead part (Hand off, summary, Now, Since you last looked, compact steps, plan
// tree / board with each worker on its step and its plan nested, step panel, outputs, Steer, Waiting on you,
// report). Server: src/projects/routes.py /lead, read model src/agent/lead_board.py, runtime src/agent/lead/.
// Server text set escaped. Host (projects/index.js) gives `.lead-pane` + `.lead-handoff-slot`; the project page
// sits between them.

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { errorHtml, loadingHtml, errorText } from '../ui/widgets/panelStates.js';
import { subPlanEl, announcePlan, plansApi } from '../plans/card.js';
import { stepDiff } from '../plans/change.js';
import { connected as liveConnected, FALLBACK_MS } from './live.js';
import { stateWord, workerLook, ago } from './words.js';
import { fmtDuration } from '../automations/util.js';
import ticker from '../ui/widgets/ticker.js';
import { fmtTime, fmtDate } from '../ui/widgets/fmtTime.js';
import * as R from './restructure.js';
import * as Q from './questions.js';
import { leadTalkHtml } from './answerBubble.js';
import * as W from './reviewWalk.js';
import { mountReviewProject } from './reviewProject.js';
import * as RC from './runControl.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { clamp } from '../ui/widgets/placement.js';
import { openHref } from '../ui/boot/lazyModules.js';
import { trackWork, BACKSTOP_MS } from '../ui/widgets/statusChip.js';
import { subscribe as liveSubscribe, touches as liveTouches } from '../ui/live.js';

const RUN_LABEL = { active: 'Leading', done: 'Done', stopped: 'Stopped' };
export const PHASE_LABEL = { scoping: 'Getting on the same page', rescoping: 'Re-scoping', awaiting_start: 'Waiting for your Start' };
const BRIEF_ROWS = [['in_scope', 'In scope'], ['out_scope', 'Out of scope'], ['constraints', 'Constraints'],
  ['assumptions', 'Assumptions'], ['risks', 'Open risks and questions']];
const PLAN_FOLD_KEY = 'outis-project-plan-fold-v1';
const PLAN_VIEW_KEY = 'outis-project-plan-view-v1';
const SEEN_DWELL_MS = 8000;
const ACTIVITY_MS = 4000;
const PING_MIN_MS = 2000;
const OUTPUT_KIND = { page: 'wiki page', file: 'file', document: 'document' };
const ATTENTION = new Set(['needs_you', 'stuck']);

let _ctx = null;
const GOAL_PREFILL_MAX = 400;
let _host = null;
let _view = null;
let _fetched = 0;
let _timer = null;
let _seq = 0;
let _filters = { pid: '', hideDone: false, attention: false, worker: '' };
let _detail = null;
let _outputsAll = null;
let _sinceKeep = null;
let _seenTimer = null;
let _mode = '';
let _sel = { pid: '', rid: '' };
const _anyActive = () => _view?.run?.status === 'active' || _view?.review_walk?.ahead?.state === 'preparing' || (_view?.runs || []).some(r => r.status === 'active');
let _handoffMore = false;

const PROJECT_LEVEL = new Set(['/seen', '/worker_mode']);

/** Lead routes: the view and project-wide ones at /lead, a run's at /lead/<run id>. */
function _api(method, path = '', body) {
  const base = `/api/projects/${encodeURIComponent(_ctx.pid)}/lead`;
  const rid = _shownRun();
  if (!path && method === 'GET') return apiJson(base + (rid ? `?run=${encodeURIComponent(rid)}` : ''), { method });
  if (!path || PROJECT_LEVEL.has(path)) {
    return apiJson(base + path, { method, body: path && body ? { ...body, ...(rid ? { run: rid } : {}) } : body });
  }
  const [p, q] = path.split('?');
  return apiJson(`${base}/${encodeURIComponent(rid)}${p}${q ? `?${q}` : ''}`, { method, body });
}

function _shownRun() {
  if (_sel.pid === _ctx?.pid && _sel.rid) return _sel.rid;
  return _view?.pid === _ctx?.pid ? (_view?.run?.id || '') : '';
}

/** Show run `rid` of project `pid` next time its Overview draws (a link with &run=). */
export function pickLeadRun(pid, rid) {
  _sel = { pid: String(pid || ''), rid: String(rid || '') };
  if (_host?.isConnected && _ctx?.pid === _sel.pid) _load();
}

function _dur(hours) {
  const m = Math.max(0, Math.round(Number(hours || 0) * 60));
  return m >= 60 ? `${Math.floor(m / 60)}h${String(m % 60).padStart(2, '0')}m` : `${m}m`;
}

const _word = (look) => stateWord(look, _view?.state_words);
const _ago = (iso) => ago(iso, _view?.server_now, _fetched);

function _chip(look) {
  const cls = ATTENTION.has(look) || look === 'failed' ? ' project-badge-warn'
    : look === 'checking' ? ' lead-chip-check' : look === 'done' ? ' lead-chip-done' : '';
  return `<span class="project-badge lead-chip${cls}" data-state="${_esc(look)}">${_esc(_word(look))}</span>`;
}

const _stepLook = (s) => s.look || (s.done ? 'done' : (s.state === 'blocked' ? 'stuck' : s.state || 'todo'));
const _wLook = (w) => w.look || workerLook(w.status);

/** Thin bar (plan card's): `done` of `total`, or a 0..1 `value`. */
function _bar(value, label = '') {
  const pct = clamp(Math.round(Number(value || 0) * 100), 0, 100);
  return `<span class="plan-progress-bar lead-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"${label ? ` aria-label="${_esc(label)}"` : ''}><span class="plan-progress-fill" style="width:${pct}%"></span></span>`;
}

/** Render the lead part of the Overview or Plan tab (`ctx.mode`) into `body`; polls while shown and a run is active. */
function _reviewPost(path, body) {
  return apiJson(`/api/projects/${encodeURIComponent(_ctx.pid)}/review${path}`, { method: 'POST', body });
}

export function renderLead(body, ctx) {
  if (ctx.mode !== 'overview' || (_sinceKeep && _sinceKeep.pid !== ctx.pid)) _sinceKeep = null;
  if (ctx.mode !== _mode || (_ctx && _ctx.pid !== ctx.pid)) { _clearSeen(); }
  if (_detail && (_detail.pid !== ctx.pid || ctx.mode !== 'plan')) _detail = null;
  if (_filters.pid !== ctx.pid) _filters = { pid: ctx.pid, hideDone: false, attention: false, worker: '' };
  if (_outputsAll && _outputsAll.pid !== ctx.pid) _outputsAll = null;
  if (_ctx && _ctx.pid !== ctx.pid) _handoffMore = false;
  _mode = ctx.mode;
  _ctx = ctx;
  R.setup({ esc: _esc, pid: ctx.pid });
  _host = body;
  _stopPoll();
  const pane = body.querySelector('.lead-pane');
  if (pane && _view && _view.pid === ctx.pid) _render();
  else if (pane) pane.innerHTML = loadingHtml('Loading the lead…');
  body.addEventListener('click', _onClick);
  body.addEventListener('toggle', _onToggle, true);
  _listen();
  _load();
}

/** Busy at once on a control that hands work to the lead: disabled, pending chip, then the lead_run record. */
function _busy(btn) {
  if (!btn) return () => {};
  const pid = _ctx?.pid;
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  const stop = trackWork(btn, { kind: 'lead_run', match: r => r.project_id === pid });
  return () => { stop(); if (btn.isConnected) { btn.disabled = false; btn.removeAttribute('aria-busy'); } };
}

function _planFoldOpen() {
  return Storage.getJSON(PLAN_FOLD_KEY, {})?.[_ctx.pid] !== false;
}

function _planView() {
  return Storage.getJSON(PLAN_VIEW_KEY, {})?.[_ctx.pid] === 'board' ? 'board' : 'tree';
}

function _setPlanView(v) {
  try {
    const st = Storage.getJSON(PLAN_VIEW_KEY, {}) || {};
    if (v === 'board') st[_ctx.pid] = 'board'; else delete st[_ctx.pid];
    Storage.setJSON(PLAN_VIEW_KEY, st);
  } catch (_) { /* private window */ }
}

function _onToggle(e) {
  const d = e.target;
  if (d.classList?.contains('lead-plan-fold')) {
    try {
      const st = Storage.getJSON(PLAN_FOLD_KEY, {}) || {};
      if (d.open) delete st[_ctx.pid]; else st[_ctx.pid] = false;
      Storage.setJSON(PLAN_FOLD_KEY, st);
    } catch (_) { /* private window */ }
  } else if (d.classList?.contains('lead-brief-fold')) _briefOpen = d.open;
  else if (d.classList?.contains('lead-done-fold')) _doneOpen = d.open;
}

let _briefOpen = false;
let _doneOpen = false;

/** Reload now (window refresh after outside changes). */
export function refreshLead() { if (_host?.isConnected) _load({ quiet: true }); }

export function stopLead() { _stopPoll(); _clearSeen(); _unlisten(); _host = null; }

let _statusOff = null;
let _pingTimer = null;
let _pingAt = 0;
function _listen() {
  if (_statusOff) return;
  _statusOff = liveSubscribe('status', (p) => {
    if (!_host?.isConnected) { _unlisten(); return; }
    if (!_anyActive() || !_ctx?.pid || !(p.resync || liveTouches(p, _ctx.pid))) return;
    if (_pingTimer) return;
    _pingTimer = setTimeout(() => {
      _pingTimer = null;
      _pingAt = Date.now();
      if (_shown()) _load({ quiet: true });
    }, Math.max(250, PING_MIN_MS - (Date.now() - _pingAt)));
  });
}
function _unlisten() {
  clearTimeout(_pingTimer); _pingTimer = null;
  if (_statusOff) { _statusOff(); _statusOff = null; }
}

function _stopPoll() { if (_timer) { clearTimeout(_timer); _timer = null; } }

function _shown() { return !!_host?.isConnected && !document.hidden && _host.offsetParent !== null; }

function _turnRunning(run) {
  return !!(run?.activity?.running || (run?.workers || []).some(w => w.activity?.running));
}

function _schedule() {
  _stopPoll();
  const run = _view?.run;
  if (!_anyActive()) return;
  const live = liveConnected();
  let wait = live ? BACKSTOP_MS : (_turnRunning(run) ? ACTIVITY_MS : FALLBACK_MS);
  if (run?.activity?.next?.at) {
    const at = Math.min(FALLBACK_MS * 10, Math.max(ACTIVITY_MS, Date.parse(run.activity.next.at) - Date.now() + 3000));
    if (at) wait = Math.min(wait, at);
  }
  _timer = setTimeout(() => { if (_shown()) _load({ quiet: true }); else _schedule(); }, wait);
}

document.addEventListener('visibilitychange', () => {
  if (!document.hidden && _host?.isConnected && _anyActive()) _load({ quiet: true });
});

async function _load({ quiet = false } = {}) {
  const host = _host;
  if (!host || !host.isConnected) { _stopPoll(); return; }
  const seq = ++_seq;
  try {
    const v = await _api('GET');
    if (seq !== _seq || host !== _host) return;
    _setView(v);
    _render();
    if (_detail) _loadDetail({ quiet: true });
  } catch (e) {
    if (seq !== _seq || host !== _host) return;
    if (!quiet && host.querySelector('.lead-pane')) host.querySelector('.lead-pane').innerHTML = errorHtml({ text: "Couldn't load the project lead.", action: { label: 'Retry', data: { act: 'lead-retry' } } });
  }
  _schedule();
}

function _setView(v) {
  _view = { ...v, pid: _ctx.pid };
  _fetched = Date.now();
  if (v?.run?.id) _sel = { pid: _ctx.pid, rid: v.run.id };
}

function _render() {
  _renderView();
  _tickClocks();
}

function _renderView() {
  const pane = _host?.querySelector('.lead-pane');
  if (!pane) return;
  const run = _view?.run;
  const active = run?.status === 'active';
  _ctx.onPlan?.(_planSummary());
  if (_ctx.mode === 'plan') { _renderPlanTab(pane); return; }
  if (_ctx.mode === 'review') { _renderReviewTab(pane); return; }
  const slot = _host.querySelector('.lead-handoff-slot');
  _ctx.onRun?.(active);
  if (!active && _view?.review_walk) {
    pane.dataset.runId = 'walk';
    _put(slot, '');
    _put(pane, `<div class="lead-walk project-doc-section">${W.pointerHtml(_walkRun(), _esc, _ctx.icon)}</div>`);
    return;
  }
  if (!active) {
    const key = run ? `ended:${run.id}` : 'none';
    if (pane.dataset.runId !== key || !pane.querySelector('.lead-ended-pane')) {
      pane.dataset.runId = key;
      pane.innerHTML = '<div class="lead-ended-pane"><section class="project-doc-section lead-runs"></section>' + (run ? '<div class="lead-ended-head"></div>'
        + '<section class="project-doc-section lead-summary"></section><section class="project-doc-section lead-report"></section>'
        + '<section class="project-doc-section lead-since"></section>' : '')
        + '<section class="project-doc-section lead-plan"></section>'
        + (run ? '<section class="project-doc-section lead-outputs-line"></section>' : '') + '</div>';
    }
    _put(pane.querySelector('.lead-runs'), _runsHtml());
    if (run) {
      const head = pane.querySelector('.lead-ended-head');
      if (!head.contains(document.activeElement)) _put(head, _endedHtml(run));
      _put(pane.querySelector('.lead-summary'), _summaryHtml());
      _put(pane.querySelector('.lead-report'), _reportHtml(run, true));
      _put(pane.querySelector('.lead-outputs-line'), _outputsLineHtml());
    }
    const planBox = pane.querySelector('.lead-plan');
    if (!planBox.contains(document.activeElement) && _put(planBox, _mainPlanHtml())) _attachPending(planBox);
    _fillSince(pane.querySelector('.lead-since'));
    _hideEmpty(pane);
    _fillHandoff(slot, true);
    _armSeen();
    return;
  }
  _fillHandoff(slot, _handoffMore);
  if (!pane.querySelector('.lead-active') || pane.dataset.runId !== run.id) {
    pane.dataset.runId = run.id;
    pane.innerHTML = `
      <div class="lead-active">
        <section class="project-doc-section lead-runs"></section>
        <div class="lead-head"></div>
        <section class="project-doc-section lead-summary"></section>
        <section class="project-doc-section lead-now"></section>
        <section class="project-doc-section lead-since"></section>
        <section class="project-doc-section lead-waiting"></section>
        <section class="project-doc-section lead-walk"></section>
        <section class="project-doc-section lead-brief"></section>
        <section class="project-doc-section lead-plan"></section>
        <section class="project-doc-section lead-outputs-line"></section>
        <form class="lead-steer" data-act="lead-steer-form">
          <label class="project-field-label" for="lead-steer-input">Message the lead</label>
          <span class="project-muted lead-steer-hint">Posts in the lead chat as your words; it reads it at its next step.</span>
          <div class="lead-steer-row">
            <textarea id="lead-steer-input" class="styled-prompt-input project-textarea" rows="2" placeholder="Change course, add a constraint, answer something…"></textarea>
            <button type="submit" class="memory-toolbar-btn project-primary" data-act="lead-steer">Send</button>
          </div>
        </form>
        <section class="project-doc-section lead-report"></section>
      </div>`;
    pane.querySelector('.lead-steer').addEventListener('submit', (e) => { e.preventDefault(); _steer(); });
  }
  _put(pane.querySelector('.lead-runs'), _runsHtml());
  const head = pane.querySelector('.lead-head');
  if (!head.querySelector('.run-raise:not([hidden])')) {
    _put(head, (R.isStartKind(run) ? R.stepperHtml(run) : '') + _headHtml(run) + _cacheHintHtml());
  }
  _put(pane.querySelector('.lead-summary'), _summaryHtml());
  _setText(pane.querySelector('.lead-active .lead-steer-hint'), run.control?.state === 'paused' && run.control.reason !== 'restart'
    ? 'The run is paused: your message waits in the lead chat until Resume.'
    : 'Posts in the lead chat as your words; it reads it at its next step.');
  _put(pane.querySelector('.lead-now'), _nowHtml());
  _fillSince(pane.querySelector('.lead-since'));
  const waiting = pane.querySelector('.lead-waiting');
  if (!Q.holdRedraw(waiting)) {
    Q.mountWaiting(waiting, run.waiting, { earlier: R.isStartKind(run) || run.phase !== 'working', surface: 'overview',
      onSettled: () => _load({ quiet: true }), toast: (t) => _ctx.toast(t), onOpen: _openPath });
  }
  _put(pane.querySelector('.lead-walk'), W.pointerHtml(run, _esc, _ctx.icon));
  const hasPlan = !!(_view?.plan?.steps || []).length;
  const brief = pane.querySelector('.lead-brief');
  if (!brief.contains(document.activeElement)) {
    if (_put(brief, _briefHtml(run, { folded: hasPlan && !run.needs_start }))) R.mountPanel(brief, run, _api);
  }
  _fillActivity(pane, run);
  R.syncStart(pane);
  const planBox = pane.querySelector('.lead-plan');
  if (!planBox.contains(document.activeElement)) { _put(planBox, _mainPlanHtml()); _attachPending(planBox); }
  _put(pane.querySelector('.lead-outputs-line'), _outputsLineHtml());
  const report = pane.querySelector('.lead-report');
  _put(report, _reportHtml(run, !!report.querySelector('details[open]')));
  _hideEmpty(pane);
  _armSeen();
}

// A section is rewritten only when its HTML changed, never while text in it is selected; open folds stay open.
let _heldBySelection = false;

function _selecting(el) {
  const sel = document.getSelection?.();
  return !!sel && !sel.isCollapsed && sel.rangeCount > 0 && el.contains(sel.getRangeAt(0).commonAncestorContainer);
}

function _put(el, html) {
  if (!el || el._html === html) return false;
  if (_selecting(el)) { _heldBySelection = true; return false; }
  const open = new Set([...el.querySelectorAll('details[open] > summary')].map(x => x.textContent.trim()));
  el._html = html;
  el.innerHTML = html;
  if (open.size) el.querySelectorAll('details > summary').forEach(x => { if (open.has(x.textContent.trim())) x.parentElement.open = true; });
  return true;
}

document.addEventListener('selectionchange', () => {
  if (!_heldBySelection || !document.getSelection()?.isCollapsed) return;
  _heldBySelection = false;
  if (_host?.isConnected && _view) _render();
});

function _fillActivity(pane, run) {
  const html = activityHtml(run);
  pane.querySelectorAll('.lead-activity-slot').forEach(el => _put(el, html));
}

function _hideEmpty(pane) {
  pane.querySelectorAll('.lead-summary, .lead-now, .lead-since, .lead-waiting, .lead-walk, .lead-brief, .lead-report, .lead-outputs-line')
    .forEach(el => { el.hidden = !el.innerHTML.trim(); });
}

// ── summary, Now, since you last looked ─────────────────────────

function _summaryHtml() {
  const s = _view?.summary;
  const run = _view?.run;
  const walk = W.walking(run)
    ? `<div class="lead-summary-row lead-summary-walk">${W.progressHtml(run.review_walk, _esc)}<button type="button" class="project-strip-link" data-act="lead-review-tab">Review tab</button></div>` : '';
  if (!s || !s.total) return walk;
  return walk + `<div class="lead-summary-row">${_bar(s.value, `${s.percent}% of the plan`)}<span class="lead-summary-pct">${_esc(s.percent)}%</span></div>
    <div class="lead-summary-line">${_esc(s.line)}</div>`;
}


/** The run as the Review tab shows it. A review the user walks alone goes on without one: its walk comes with the
 * project, the run only once there was something to ask. */
function _walkRun() {
  const { run, review_walk: w } = _view || {};
  if (!w || run?.status === 'active') return run && w ? { ...run, review_walk: w } : run;
  return { id: 'walk', project_id: _ctx.pid, status: 'active', phase: 'working', review_slice: { list: w.list }, review_walk: w };
}

function _renderReviewTab(pane) {
  const run = _walkRun();
  if (!run) { pane.innerHTML = `<p class="project-muted">No review run yet: hand off on the Overview.</p>`; return; }
  if (!pane.querySelector('.lead-review') || pane.dataset.runId !== run.id) {
    pane.dataset.runId = run.id;
    pane.innerHTML = `
      <div class="lead-review">
        <div class="lead-review-head"></div>
        <section class="project-doc-section lead-walk"></section>
        <section class="project-doc-section lead-review-ripples"></section>
        <form class="lead-steer lead-review-steer">
          <label class="project-field-label" for="lead-steer-input">Message the lead</label>
          <span class="project-muted lead-steer-hint"></span>
          <div class="lead-steer-row">
            <textarea id="lead-steer-input" class="styled-prompt-input project-textarea" rows="2" placeholder="Something about this page or the walk…"></textarea>
            <button type="submit" class="memory-toolbar-btn project-primary" data-act="lead-steer">Send</button>
          </div>
        </form>
      </div>`;
    pane.querySelector('.lead-steer').addEventListener('submit', (e) => { e.preventDefault(); _steer(); });
  }
  const head = pane.querySelector('.lead-review-head');
  const alone = !!run.review_walk?.alone;
  if (alone && run.control?.state !== 'paused') _put(head, '');
  else if (!head.querySelector('.run-raise:not([hidden])')) {
    _put(head, `<div class="lead-review-state">${RC.controlHtml(run.control, { writable: _ctx.writable, limits: run.limits, caps: _view?.limit_caps || {}, stop: false })}</div>`
      + (run.review_walk?.started ? '' : `<span class="project-muted">${_esc(run.goal)}</span>`));
  }
  const steerBox = pane.querySelector('#lead-steer-input');
  if (steerBox) steerBox.placeholder = `Something about this ${W.nounOf(run.review_walk)} or the walk…`;
  const walkBox = pane.querySelector('.lead-walk');
  if (alone) _drawAlone(walkBox, run);
  else if (!walkBox.contains(document.activeElement)) _put(walkBox, W.walkHtml(run, _esc));
  W.fillWalkPage(walkBox);
  W.fillQuestions(walkBox, run);
  _put(pane.querySelector('.lead-review-ripples'), W.ripplesHtml(run, _esc));
  _setText(pane.querySelector('.lead-steer-hint'), run.control?.state === 'paused' && run.control.reason !== 'restart'
    ? 'The run is paused: your message waits in the lead chat until Resume.'
    : 'Posts in the lead chat as your words; it reads it at its next step.');
  pane.querySelector('.lead-review-steer').hidden = !run.session_id || run.status !== 'active' || !_ctx.writable;
  pane.querySelectorAll('.lead-walk, .lead-review-ripples').forEach(el => { el.hidden = !el.innerHTML.trim(); });
}

/** Redrawn for each new item, whatever has the focus; the same item waits while one of its fields has it. A walk
 * button keeps the focus, so Enter goes on. */
function _drawAlone(box, run) {
  const at = document.activeElement;
  const here = box.contains(at);
  const path = run.review_walk.current?.path || '';
  if (here && box.dataset.at === path && at.closest('.rw-grid')) return;
  const go = here ? at.dataset.go : '';
  if (_put(box, W.walkHtml(run, _esc)) && go) box.querySelector(`[data-act="lead-walk"][data-go="${go}"]`)?.focus({ preventScroll: true });
  if (box.dataset.at && box.dataset.at !== path) box.closest('.project-main')?.scrollTo?.({ top: 0 });
  box.dataset.at = path;
  const slot = box.querySelector('.rw-project');
  if (slot) mountReviewProject(slot, { writable: _ctx.writable, open: _ctx.openProject, archive: async (p) => {
    if (await _ctx.archive(p)) { _setView(await _reviewPost('/walk', { go: 'next', at: path })); _render(); }
  } });
}

function _setText(el, text) { if (el && el.textContent !== text) el.textContent = text; }

/** A run action that points somewhere: Answer (its question, here or in the Review tab), Hand off again. */
async function _openFor(tab, qid) {
  if (tab === 'review' && _ctx.mode !== 'review') { await _ctx.openTab?.('review'); return; }
  if (tab !== 'review' && _ctx.mode !== 'overview') await _ctx.openTab?.('overview');
  const target = (qid && _host?.querySelector(`[data-question-id="${CSS.escape(qid)}"]`))
    || _host?.querySelector(qid ? '.lead-waiting' : '.lead-handoff-slot');
  target?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  target?.querySelector?.('textarea, input')?.focus({ preventScroll: true });
}

function _clock(seconds) {
  const from = Math.round((_fetched - (Number(seconds) || 0) * 1000) / 1000) * 1000;
  return `<span class="lead-tick" data-since="${from}">${_esc(fmtDuration(Math.max(0, Date.now() - from)))}</span>`;
}

function _tickClocks() { if (_host?.isConnected) ticker.scan(_host, '.lead-tick[data-since]'); }

function _nowWorkerHtml(w, full) {
  const sub = w.sub_total ? ` · ${w.sub_done} of ${w.sub_total} done` : '';
  const a = full?.activity;
  const head = `<span class="project-worker-dot" data-state="${_esc(w.look)}" aria-hidden="true"></span>`
    + `<span class="lead-now-name">${_esc(w.name || w.label)}</span>`;
  const chat = w.session_id ? `<button type="button" class="project-strip-link lead-now-chat" data-act="lead-open" data-sid="${_esc(w.session_id)}" title="Open ${_esc(full?.chat || 'its chat')}">${_ctx.icon('chat', 11)}<span>${_esc(w.label || 'Chat')}</span></button>` : '';
  if (a?.running) {
    const doing = a.what ? `${a.done ? 'Just did' : 'Now'}: ${_esc(a.what)}` : 'Thinking';
    return `<div class="lead-now-worker">${head}<span class="project-muted lead-now-line">working · ${_clock(a.seconds)}${_esc(sub)}</span>${chat}</div>`
      + `<div class="project-muted lead-now-doing">${doing}</div>`;
  }
  const when = w.moved_at ? ` · updated ${_ago(w.moved_at)}` : '';
  return `<div class="lead-now-worker">${head}<span class="project-muted lead-now-line">${_esc(_word(w.look))}${w.line ? ` · ${_esc(w.line)}` : ''}${_esc(sub)}${_esc(when)}</span>${chat}</div>`;
}

function _queuedHtml(run) {
  const ws = run?.workers || [];
  const queued = ws.filter(w => w.status === 'queued');
  if (!queued.length) return '';
  const running = ws.filter(w => w.status === 'running').length;
  const at = _view?.slots?.parallel || 0;
  const why = at && running >= at ? `every slot is busy (${at} at once); they start as running work ends`
    : run.activity?.running ? 'they start once the lead’s turn ends'
    : 'starting soon';
  const names = queued.map(w => _esc(w.name || w.label)).join(', ');
  return `<p class="project-muted lead-now-queued">${queued.length} waiting to start (${names}): ${why}.</p>`;
}

function _nowHtml() {
  const rows = _view?.now || [];
  const run = _view?.run;
  const lead = run?.phase === 'working' ? activityHtml(run) : '';
  const queued = run?.paused_at ? (run.workers || []).some(w => w.status === 'queued')
    ? `<p class="project-muted lead-now-queued">Paused: ${(run.workers || []).filter(w => w.status === 'queued').map(w => _esc(w.name || w.label)).join(', ')} start after Resume.</p>` : ''
    : _queuedHtml(run);
  if (!rows.length && !lead && !queued) return '';
  const full = new Map((run?.workers || []).map(w => [w.id, w]));
  const items = rows.map(r => {
    const where = r.step ? `Step ${r.step} · ${r.text}` : `Other work${r.text ? ` · ${r.text}` : ''}`;
    const ws = (r.workers || []).map(w => _nowWorkerHtml(w, full.get(w.id))).join('');
    return `<li class="lead-now-row" data-step="${_esc(r.step || '')}">
      <button type="button" class="project-row-main lead-step-go" data-act="lead-detail" data-step="${_esc(r.step || '')}" data-wid="${_esc(r.step ? '' : (r.workers?.[0]?.id || ''))}"><span class="lead-step-text">${_esc(where)}</span></button>${ws}</li>`;
  }).join('');
  return `<h6>Now</h6>${lead}${items ? `<ul class="lead-list lead-now-list">${items}</ul>` : ''}${queued}`;
}

function _sinceItems() {
  const s = _view?.since || {};
  const items = [...(s.items || [])];
  if (_sinceKeep && _sinceKeep.pid === _ctx.pid) {
    const key = (i) => `${i.kind}|${i.at}|${i.text}`;
    const have = new Set(items.map(key));
    for (const i of _sinceKeep.items) if (!have.has(key(i))) items.push(i);
    items.sort((a, b) => Date.parse(b.at || 0) - Date.parse(a.at || 0));
  }
  const outputs = Math.max(s.outputs || 0, _sinceKeep?.pid === _ctx.pid ? _sinceKeep.outputs : 0);
  return { items, outputs, more: s.more || 0 };
}

function _fillSince(box) {
  if (!box) return;
  const { items, outputs, more } = _sinceItems();
  if (!items.length && !outputs) { box.innerHTML = ''; box.hidden = true; return; }
  const row = (i) => {
    const what = i.kind === 'step' ? (i.step != null ? `Step ${i.step} done: ${i.text}` : `Done: ${i.text}`)
      : i.kind === 'report' ? `Report: ${i.text}`
      : `${i.name || i.label} ${_word(i.look)}${i.text ? `: ${i.text}` : ''}`;
    const go = i.kind === 'step' ? `data-act="lead-plan-step" data-step="${_esc(i.step)}"`
      : i.kind === 'worker' && i.session_id ? `data-act="lead-open" data-sid="${_esc(i.session_id)}"`
      : 'data-act="lead-report-open"';
    return `<li class="lead-since-item"><button type="button" class="project-row-main lead-step-go" ${go}><span class="lead-step-text">${_esc(what)}</span></button><span class="project-muted lead-since-at">${_esc(_ago(i.at))}</span></li>`;
  };
  const out = outputs ? `<li class="lead-since-item"><button type="button" class="project-row-main lead-step-go" data-act="lead-outputs"><span class="lead-step-text">${_esc(`${outputs} new output${outputs === 1 ? '' : 's'}`)}</span></button></li>` : '';
  box.hidden = false;
  box.innerHTML = `<div class="lead-tree-head"><h6>Since you last looked</h6>
      <span class="project-doc-actions"><button type="button" class="project-strip-link" data-act="lead-seen" title="Clear this list">${_ctx.icon('x', 11)}<span>Mark as read</span></button></span></div>
    <ul class="lead-list lead-since-list">${items.map(row).join('')}${out}</ul>${more ? `<span class="project-muted">${_esc(`and ${more} more`)}</span>` : ''}`;
}

function _clearSeen() { if (_seenTimer) { clearTimeout(_seenTimer); _seenTimer = null; } }

function _armSeen() {
  if (_seenTimer || _ctx?.mode !== 'overview') return;
  const s = _view?.since;
  if (!s || (!(s.items || []).length && !s.outputs)) return;
  const pid = _ctx.pid;
  const at = _view.server_now;
  const shown = { items: [...(s.items || [])], outputs: s.outputs || 0 };
  _seenTimer = setTimeout(async () => {
    _seenTimer = null;
    if (_ctx?.pid !== pid || _ctx.mode !== 'overview' || !_shown()) return;
    const kept = _sinceKeep?.pid === pid ? _sinceKeep.items : [];
    _sinceKeep = { pid, items: [...shown.items, ...kept], outputs: shown.outputs + (_sinceKeep?.pid === pid ? _sinceKeep.outputs : 0) };
    try { _setView(await _api('POST', '/seen', { at })); _render(); } catch (_) { /* next visit tries again */ }
  }, SEEN_DWELL_MS);
}

async function _markSeen() {
  _clearSeen();
  _sinceKeep = null;
  _setView(await _api('POST', '/seen', { at: _view?.server_now }));
  _render();
}

// ── Overview: compact main plan ─────────────────────────────────

const _done = (p) => (p.steps || []).filter(s => s.done).length;

function _workerName(id, label = '') {
  const w = (_view?.run?.workers || []).find(x => x.id === id);
  return w?.name || label;
}

function _mainPlanHtml() {
  const run = _view?.run;
  const plan = _view?.plan;
  const tab = `<button type="button" class="project-strip-link lead-plan-tab" data-act="lead-plan-tab" title="The whole plan with each chat's own plan">${_ctx.icon('open', 11)}<span>Plan tab</span></button>`;
  let head, steps, sid, note, pending;
  if (run && (plan?.steps || []).length) {
    const end = run.status !== 'active' ? ` · ${RUN_LABEL[run.status] || run.status}` : '';
    head = `Plan · ${plan.title} · ${_done(plan)}/${plan.steps.length} done${end}`;
    steps = plan.steps.map((s, i) => ({ n: s.n || i + 1, text: s.text, look: _stepLook(s), workers: s.workers || [],
      pointers: s.pointers || [], sub_done: s.sub_done || 0, sub_total: s.sub_total || 0, moved_at: s.moved_at }));
    sid = run.session_id; note = plan.note?.path || '';
    pending = _pendingOf(plan, sid);
  } else if ((_view?.plans || []).length) {
    const cp = _view.plans[0];
    head = `Plan · ${cp.chat} · ${cp.plan.title || 'Plan'} · ${cp.plan.done}/${cp.plan.total} done`;
    steps = (cp.plan.steps || []).map((x, i) => ({ n: i + 1, text: x.text, look: x.done ? 'done' : x.state === 'current' ? 'running' : 'todo',
      workers: [], pointers: [], chat: true }));
    sid = cp.session_id; note = cp.plan.note || '';
    pending = _subPending(cp.plan);
  } else {
    const ws = (run?.workers || []).filter(_workerShown);
    const list = ws.length ? `<h6>Workers</h6><p class="project-muted">${ws.some(w => w.read_only) ? 'Reading for the lead before the plan (read-only: they change nothing).' : 'Started before the plan.'}</p>`
      + `<ul class="lead-list lead-other">${ws.map(w => _workerHtml(w, { other: true })).join('')}</ul>` : '';
    return list + `<h6>Plan</h6><p class="project-muted">${run ? 'The lead has not proposed a plan yet.' : 'No plans in this project yet. Hand off to a lead below, or ask for a plan in any of its chats.'}</p>`;
  }
  const open = steps.filter(x => x.look !== 'done');
  const done = steps.filter(x => x.look === 'done');
  const held = run?.status === 'active' && plan?.status === 'proposed' ? _heldPlanHtml(plan) : '';
  if (held) head += ' · waiting for your OK';
  const row = (x) => {
    const sub = x.sub_total ? `<span class="lead-step-sub">${_bar(x.sub_done / x.sub_total, `${x.sub_done} of ${x.sub_total} sub-steps`)}<span class="project-muted">${_esc(`${x.sub_done} of ${x.sub_total}`)}</span></span>` : '';
    const names = x.workers.map(w => `<button type="button" class="project-strip-link lead-worker-link" data-act="lead-open" data-sid="${_esc(w.session_id)}" title="Open ${_esc(w.name || w.label)}'s chat (${_esc(_word(_wLook(w)))})"><span class="project-worker-dot" data-state="${_esc(_wLook(w))}" aria-hidden="true"></span><span>${_esc(w.name || w.label)}</span></button>`).join('');
    const also = x.pointers.length ? `<span class="project-muted lead-pointer-count" title="${_esc(x.pointers.map(p => `${p.label}, shown under step ${p.under}`).join('; '))}">${_esc(`also worked on by ${x.pointers.map(p => _workerName(p.id, p.label)).join(', ')}`)}</span>` : '';
    const moved = x.moved_at && x.look !== 'done' ? `<span class="project-muted lead-moved">${_esc(`moved ${_ago(x.moved_at)}`)}</span>` : '';
    const go = x.chat ? 'data-act="lead-plan-step"' : 'data-act="lead-plan-step" data-panel="1"';
    return `
    <li class="lead-step lead-main-step" data-state="${_esc(x.look)}" data-step="${x.n}">
      <span class="lead-step-no">${x.n}</span>
      <span class="project-row-main">
        <button type="button" class="lead-step-go" ${go} data-step="${x.n}" title="Show step ${x.n} in the Plan tab"><span class="lead-step-text">${_esc(x.text)} ${_chip(x.look)}</span></button>
        ${sub || names || also || moved ? `<span class="lead-step-meta">${sub}${names}${also}${moved}</span>` : ''}
      </span>
    </li>`;
  };
  const doneFold = done.length ? `<details class="lead-done-fold"${_doneOpen ? ' open' : ''}><summary><span class="project-muted">${_esc(`${done.length} done`)}</span></summary><ol class="lead-list lead-steps lead-main-steps">${done.map(row).join('')}</ol></details>` : '';
  return `<details class="lead-plan-fold"${_planFoldOpen() ? ' open' : ''}><summary class="lead-tree-head"><h6>${_esc(head)}</h6><span class="project-doc-actions lead-plan-links">${tab}${_planLinks(note, sid, '', true)}</span></summary>
    ${held}${_pendingSlot(pending)}
    <ol class="lead-list lead-steps lead-main-steps">${open.map(row).join('')}</ol>${doneFold}</details>`;
}

function _heldPlanHtml(plan) {
  const r = String(plan.review?.reason || '').trim().replace(/[.\s]+$/, '');
  const why = r ? ` ${/^auto-review/i.test(r) ? _esc(r[0].toUpperCase() + r.slice(1)) : `Auto-review: ${_esc(r)}`}.` : '';
  return `<div class="project-banner lead-plan-held" role="status">${_ctx.icon('clock', 13)}<span>The plan waits for your OK; no worker starts until you approve it.${why}</span>
    <button type="button" class="memory-toolbar-btn project-primary" data-act="lead-plan-approve" data-id="${_esc(plan.id)}">Approve</button></div>`;
}

async function _approvePlan(btn) {
  const plan = _view?.plan;
  if (!plan?.id || btn.disabled) return;
  btn.disabled = true;
  btn.textContent = 'Approving…';
  try {
    const res = await plansApi.approve(plan.id, _view.run.session_id);
    announcePlan(res.plan);
    _setView(await _api('POST', '/steer', { message: `Carry out the approved plan "${plan.title}".` }));
    _render();
    _schedule();
    _ctx.toast('Approved: the lead starts the workers');
  } catch (e) {
    btn.disabled = false;
    btn.textContent = 'Approve';
    throw e;
  }
}

function _planLinks(note, sid, cls = 'lead-plan-links', bare = false) {
  if (!note && !sid) return '';
  return (bare ? '' : `<span class="project-doc-actions ${cls}">`)
    + (note ? `<button type="button" class="project-strip-link" data-act="lead-open-note" data-path="${_esc(note)}" title="Edit the plan as text">${_ctx.icon('text', 11)}<span>Edit</span></button>` : '')
    + (sid ? `<button type="button" class="project-strip-link" data-act="lead-open" data-sid="${_esc(sid)}" title="Open the chat">${_ctx.icon('chat', 11)}<span>Open chat</span></button>` : '')
    + (bare ? '' : '</span>');
}


const _pendings = new Map();

function _pendingOf(plan, sid) {
  const c = plan?.pending_change;
  return c?.status === 'pending' && c.id ? { plan: plan.id, change: c.id, diff: c.diff || [], sid } : null;
}

function _subPending(sub) {
  return sub?.pending ? { plan: sub.id, change: sub.pending, diff: sub.pending_diff || [], sid: sub.session_id } : null;
}

function _pendingSlot(p) {
  if (!p || !p.plan) return '';
  const key = `${p.plan}:${p.change}`;
  _pendings.set(key, p);
  return `<div class="lead-pending" data-key="${_esc(key)}">
      <div class="lead-pending-head">${_ctx.icon('clock', 11)}<span>A plan change waits for you</span></div>
      <div class="lead-pending-diff"></div>
      <div class="project-actions lead-pending-actions">
        <button type="button" class="memory-toolbar-btn" data-act="lead-change-reject" data-key="${_esc(key)}">Reject</button>
        <button type="button" class="memory-toolbar-btn project-primary" data-act="lead-change-approve" data-key="${_esc(key)}">Approve</button>
      </div>
      <div class="project-edit-error" role="alert" hidden></div>
    </div>`;
}

function _attachPending(box) {
  box?.querySelectorAll('.lead-pending[data-key]').forEach(el => {
    const p = _pendings.get(el.dataset.key);
    const slot = el.querySelector('.lead-pending-diff');
    if (p && slot && !slot.firstChild) slot.appendChild(stepDiff(p.diff));
  });
}

async function _answerChange(btn, decision) {
  const p = _pendings.get(btn.dataset.key);
  const box = btn.closest('.lead-pending');
  if (!p || !box) return;
  box.querySelectorAll('button').forEach(b => { b.disabled = true; });
  try {
    const data = await apiJson(`/api/plans/${encodeURIComponent(p.plan)}/change`, { body: { change_id: p.change, decision } });
    if (data.plan) announcePlan(data.plan);
    window.dispatchEvent(new Event('outis:needs-you-refresh'));
    _ctx.toast(decision === 'approve' ? 'Plan change approved' : 'Plan change rejected');
    _load({ quiet: true });
  } catch (e) {
    box.querySelectorAll('button').forEach(b => { b.disabled = false; });
    const err = box.querySelector('.project-edit-error');
    if (err) { err.hidden = false; err.textContent = errorText(e, 'Not answered.'); }
  }
}

/** {title, done, total, where} of the main plan (project page line); null without one. */
function _planSummary() {
  const run = _view?.run, plan = _view?.plan;
  if (run && (plan?.steps || []).length) return { title: plan.title, done: _done(plan), total: plan.steps.length, where: 'lead' };
  const cp = (_view?.plans || [])[0];
  return cp ? { title: cp.plan.title || 'Plan', done: cp.plan.done, total: cp.plan.total, where: cp.chat } : null;
}

let _focusStep = 0;
let _flash = { n: 0, until: 0 };
const FLASH_MS = 2400;
/** Strip link: scroll to plan step `n` once it is drawn; `panel`: open its step panel too. */
export function focusLeadStep(n, { panel = false } = {}) {
  _focusStep = Number(n) || 0;
  if (panel && _focusStep && _ctx) _openDetail({ step: _focusStep });
  if (_host?.querySelector(`.lead-step[data-step="${_focusStep}"]`)) {
    const k = _focusStep; _focusStep = 0; _flash = { n: k, until: Date.now() + FLASH_MS }; _ctx?.focusStep?.(k);
  }
}

function _headHtml(run) {
  const icon = _ctx.icon;
  const s = _view.slots;
  const bits = [
    `${PHASE_LABEL[run.phase] || 'Working'} · ${_dur(run.used.hours)} worked of ${run.limits.hours}h`,
    `${run.used.turns}/${run.limits.turns} turns`,
    `${run.used.chats}/${run.limits.chats} chats`,
  ];
  if (run.used.walk_turns) bits.push(`${run.used.walk_turns} walk turn${run.used.walk_turns === 1 ? '' : 's'} not counted`);
  if (s) bits.push(`${s.parallel} at once`);
  const others = (_view?.runs || []).filter(r => r.status === 'active' && r.id !== run.id).length;
  const share = others ? ` Host slots are shared with this project's ${others} other run${others === 1 ? '' : 's'}.` : '';
  const slotsTip = s?.total ? ` title="${_esc(`Workers at once: ${s.parallel} (host has ${s.total} slots, ${s.reserve} kept free).${share} Hours count working time only: not paused, not waiting on you.`)}"` : '';
  return `
    <div class="lead-goal">
      <span class="memory-item-title">${_esc(run.goal)}</span>
      ${run.done_when ? `<span class="project-muted">Done when: ${_esc(run.done_when)}</span>` : ''}
      <span class="project-muted lead-meta"${slotsTip}>${_esc(bits.join(' · '))}</span>
      ${RC.waitHtml(run.wait)}
    </div>
    <div class="project-doc-actions lead-head-actions">
      ${RC.controlHtml(run.control, { writable: _ctx.writable, limits: run.limits, caps: _view?.limit_caps || {}, stop: false, run: run.id, detail: !run.wait })}
      <button type="button" class="memory-toolbar-btn" data-act="lead-open" data-sid="${_esc(run.session_id)}" title="Open lead chat" aria-label="Open lead chat">${icon('chat', 12)}<span>Open lead chat</span></button>
      <button type="button" class="memory-toolbar-btn" data-act="lead-report-now" title="Send the report now (done, changed, blocked, next); it also comes each morning" aria-label="Report now">${icon('recap', 11)}<span>Report now</span></button>
      ${RC.stopHtml(run.control, { writable: _ctx.writable })}
    </div>`;
}

/** The run's state word: the server's control label (one state everywhere). */
export function runLabel(run) {
  return run?.control?.label || RUN_LABEL[run?.status] || run?.status || '';
}

function _briefHtml(run, { folded = false } = {}) {
  const b = run.brief;
  const resc = run.status === 'active' && run.phase === 'rescoping'
    ? `<div class="project-banner lead-rescoping">${_ctx.icon('clock', 13)}<span>Re-scoping${b?.rescoping ? `: ${_esc(b.rescoping)}` : ''}. New workers wait for a revised brief; running ones go on.</span></div><div class="lead-activity-slot"></div>` : '';
  if (!b) {
    if (run.status !== 'active' || run.phase !== 'scoping') return '';
    const what = R.isStartKind(run)
      ? 'The lead reads the wiki’s structure and the pages it can’t place, then asks what is unclear before it proposes anything.'
      : 'The lead reads the project, then writes a brief of what it understood, or asks what is unclear. Workers start once the brief is written; the plan then shows here.';
    return `<h6>Getting on the same page</h6><div class="lead-activity-slot"></div><p class="project-muted">${what}</p>`;
  }
  const rev = Number(b.revision) || 1;
  const meta = rev > 1 ? `revision ${rev}` : '';
  const rows = [`<div class="lead-brief-row"><span class="project-field-label">Goal</span><span>${_esc(b.goal)}</span></div>`];
  if (b.done_when) rows.push(`<div class="lead-brief-row"><span class="project-field-label">Done when</span><span>${_esc(b.done_when)}</span></div>`);
  for (const [k, label] of BRIEF_ROWS) {
    const items = Array.isArray(b[k]) ? b[k] : [];
    if (items.length) rows.push(`<div class="lead-brief-row"><span class="project-field-label">${label}</span><ul class="lead-list lead-brief-items">${items.map(i => `<li>${_esc(i)}</li>`).join('')}</ul></div>`);
  }
  if (b.slice) rows.push(sliceBriefHtml(b.slice, _esc));
  if (R.hasProposal(run)) {
    rows.push(R.panelHtml());
    const why = b.proposal?.why;
    if (why) rows.push(`<div class="lead-brief-row"><span class="project-field-label">Why</span><span>${_esc(why)}</span></div>`);
  }
  if (b.proposal || b.slice) {
    rows.unshift(`<p class="project-muted lead-draft-note">${b.adjusted
      ? 'Adjusted while the work goes on: the workers found a better way for part of it.'
      : 'A draft of the general shape: workers refine it as they read the pages; new removals or compactions come back to you first.'}</p>`);
  }
  const body = `<div class="lead-brief-body">${rows.join('')}</div>`;
  const start = run.status === 'active' && run.needs_start;
  const head = b.proposal ? 'Proposed structure (draft)' : (b.slice ? 'Review brief (draft)' : 'Brief');
  const what = b.slice ? 'brief' : 'proposal';
  const ready = start && run.start?.ready !== false;
  if (!folded) return `${resc}<h6>${head}${meta ? ` · ${meta}` : ''}</h6>${start ? (ready ? _startHtml(what, run.start?.kept) : _heldHtml(what, run.start)) : ''}${body}${ready ? _changeHtml() : ''}`;
  return `${resc}<details class="lead-brief-fold"${_briefOpen ? ' open' : ''}><summary><span class="project-field-label">Brief</span> <span class="project-muted">${_esc([meta, b.goal].filter(Boolean).join(' · '))}</span></summary>${body}</details>`;
}

function _startHtml(what = 'proposal', kept = null) {
  const note = kept ? ` It kept the ${what} as it was after your ${kept.kind === 'answers' ? 'answers' : 'change'}.` : '';
  return `<div class="project-banner lead-start">${_ctx.icon('clock', 13)}<span>The lead waits for you: read the ${what}, then Start, or say what to change below.${note}</span>
      <button type="button" class="memory-toolbar-btn project-primary" data-act="lead-start" title="The lead plans the work section by section and runs it in worker chats; each change is undoable in Activity">Start</button></div>`;
}

function _heldHtml(what, st) {
  if (st?.block === 'questions') {
    return `<div class="project-banner lead-start lead-start-held">${_ctx.icon('clock', 13)}<span>The lead asked more questions (above). Answer them or Skip all; Start comes back once it has what it needs.</span></div>`;
  }
  const p = st?.pending || {};
  const sent = p.kind === 'answers' ? 'your answers' : 'your change';
  return `<div class="project-banner lead-start lead-start-held" role="status">${_ctx.icon('clock', 13)}<span>The lead is revising the ${what} after ${sent}${p.text ? `: “${_esc(p.text)}”` : ''}. Start comes back with the new revision.</span></div><div class="lead-activity-slot"></div>`;
}

/** Live line of the lead's turn before work starts: what it does now, for how long; else why nothing moves. */
function _approvalsHtml(run) {
  const ap = run?.approvals || [];
  if (!ap.length || run.status !== 'active') return '';
  const rows = ap.map(p => `<li><span>${_esc(p.who)}: allow <code>${_esc(p.tool)}</code>?</span> `
    + `<button type="button" class="project-strip-link" data-act="lead-open" data-sid="${_esc(p.session_id)}" title="Open ${_esc(p.chat || 'the chat')} to approve or deny">Open to approve</button></li>`).join('');
  return `<div class="lead-activity lead-activity-wait" role="alert"><span class="lead-activity-text">`
    + `<span class="lead-activity-head">Waiting for your approval</span>`
    + `<span class="project-muted">Nothing moves on until you answer.</span><ul class="lead-list">${rows}</ul></span></div>`;
}

export function activityHtml(run) {
  const wait = _approvalsHtml(run);
  const rest = _activityHtml(run);
  if (wait && rest.includes('lead-activity-idle')) return wait;
  return wait + rest;
}

function _activityHtml(run) {
  const a = run?.activity;
  if (!a || run.status !== 'active') return '';
  if (a.running) {
    const steps = a.calls ? ` · ${a.calls} step${a.calls === 1 ? '' : 's'}` : '';
    const now = a.what ? `${a.done ? 'Just did' : 'Now'}: ${_esc(a.what)}` : 'Thinking';
    return `<div class="lead-activity" role="status" aria-live="polite"><span class="project-worker-dot" data-state="running" aria-hidden="true"></span>`
      + `<span class="lead-activity-text"><span class="lead-activity-head">The lead is working · ${_clock(a.seconds)}${steps}</span>`
      + `<span class="project-muted">${now}</span></span></div>`;
  }
  if (a.error) {
    const at = a.next?.at ? new Date(a.next.at) : null;
    const when = at && !isNaN(at) ? `It tries again at ${fmtTime(at)}` : 'It tries again on its next turn';
    return `<div class="lead-activity lead-activity-idle" role="alert"><span class="lead-activity-text"><span class="lead-activity-head">The lead’s last turn failed</span>`
      + `<span class="project-muted">${_esc(String(a.error).replace(/[.\s]+$/, ''))}. ${when}; a message to the lead below starts it now.</span></span></div>`;
  }
  if (run.phase === 'working' || (run.phase === 'awaiting_start' && run.start?.block !== 'revising')) return '';
  const open = (run.waiting || []).some(q => q.status === 'open');
  if (open) return '';
  const research = (run.workers || []).filter(w => ['running', 'queued'].includes(w.status));
  if (research.length) {
    const names = research.map(w => `${_esc(w.name || w.label)}${w.last_line ? `: ${_esc(w.last_line)}` : ''}`).join('; ');
    return `<div class="lead-activity lead-activity-idle" role="status"><span class="lead-activity-text"><span class="lead-activity-head">Waiting for ${research.length} research worker${research.length === 1 ? '' : 's'}</span><span class="project-muted">${names}</span></span></div>`;
  }
  if (run.control?.state === 'paused') return '';
  return `<div class="lead-activity lead-activity-idle" role="status"><span class="lead-activity-text"><span class="lead-activity-head">The lead isn’t working right now</span><span class="project-muted">Its next turn starts on its own; Open lead chat shows what it has done so far.</span></span></div>`;
}

/** Wiki review brief: topic, goal, must / must not (and where it goes), now vs should, gaps. */
export function sliceBriefHtml(s, esc) {
  const row = (label, html) => (html ? `<div class="lead-brief-row"><span class="project-field-label">${label}</span>${html}</div>` : '');
  const list = (items) => (items && items.length ? `<ul class="lead-list lead-brief-items">${items.join('')}</ul>` : '');
  const text = (v) => (v ? `<span>${esc(v)}</span>` : '');
  return `<div class="lead-slice">`
    + row('Topic', text(s.topic))
    + row('Slice goal', text(s.goal))
    + row('Must contain', list((s.must || []).map(i => `<li>${esc(i)}</li>`)))
    + row('Must not', list((s.must_not || []).map(m => `<li>${esc(m.what)}${m.where ? ` → ${esc(m.where)}` : ''}</li>`)))
    + row('Now', text(s.now))
    + row('Should be', String(s.should || '').includes('\n')
      ? list(String(s.should).split('\n').filter(Boolean).map(i => `<li>${esc(i)}</li>`)) : text(s.should))
    + row('Gaps', list((s.gaps || []).map(i => `<li>${esc(i)}</li>`)))
    + '</div>';
}

function _changeHtml() {
  return `<form class="lead-steer lead-change" data-act="lead-change-form">
      <label class="project-field-label" for="lead-change-input">Change</label>
      <div class="lead-steer-row">
        <textarea id="lead-change-input" class="styled-prompt-input project-textarea" rows="2" placeholder="What to do differently (the lead revises the proposal)…"></textarea>
        <button type="submit" class="memory-toolbar-btn" data-act="lead-change">Send</button>
      </div>
    </form>`;
}

// Several workers on one local model evict each other's cache; one-click choice, never automatic.
function _cacheHintHtml() {
  const s = _view?.slots;
  if (!s?.suggest_one_at_a_time || _view?.run?.status !== 'active') return '';
  return `<div class="project-banner lead-cache-hint" role="status">${_ctx.icon('info', 13)}<span>${s.parallel} workers can run at once on this local model, but each pushes the others' cache out, so every step reads its whole chat again. One at a time keeps the cache.</span>
    <button type="button" class="memory-toolbar-btn project-primary" data-act="lead-worker-mode" data-mode="serial">Run workers one at a time to keep the model cache</button>
    <button type="button" class="memory-toolbar-btn" data-act="lead-worker-mode" data-mode="parallel">In parallel</button></div>`;
}


function _attachSubplans(box) {
  if (!box) return;
  const all = [...(_view.plan?.steps || []).flatMap(st => st.workers || []), ...(_view.plan?.other || [])];
  for (const w of all) {
    if (w.subplan) box.querySelector(`.lead-worker[data-wid="${CSS.escape(w.id)}"] .lead-worker-main`)?.appendChild(subPlanEl(w.subplan, { expanded: true, prefix: w.slot || w.label }));
  }
}

const PLAN_STATUS = { proposed: 'proposed', approved: 'approved', verifying: 'being checked', done: 'done' };
const CHAT_PLAN_OPEN_MAX = 6;

function _renderPlanTab(pane) {
  const run = _view?.run;
  const plan = _view?.plan;
  const lead = run && (plan?.steps || []).length;
  const ended = run && run.status !== 'active' ? run : null;
  const others = _view?.plans || [];
  const proposal = run?.status === 'active' && R.hasProposal(run);
  if (!lead && !others.length && !proposal) {
    const text = run?.status === 'active' ? 'The lead has not proposed a plan yet; it shows here once it has.'
      : 'No plans in this project yet. Hand off to a lead on the Overview, or ask for a plan in any of its chats (Plan).';
    pane.innerHTML = `<section class="project-doc-section lead-plan"><h6>Plan</h6><p class="project-muted">${text}</p></section>`;
    return;
  }
  if (!pane.querySelector(':scope > .lead-plan-wrap')) {
    pane.innerHTML = '<div class="lead-plan-wrap"><div class="lead-plan-main"></div><aside class="lead-detail" hidden aria-label="Step details"></aside></div>';
  }
  const main = pane.querySelector('.lead-plan-main');
  const board = _planView() === 'board';
  const brief = run?.brief ? `<section class="project-doc-section lead-brief">${_briefHtml(run, { folded: !(proposal && (run.needs_start || !lead)) })}</section>` : '';
  main.innerHTML = brief
    + (lead ? `<div class="lead-plan-bar">${_viewSwitchHtml(board)}${_filtersHtml(plan)}</div>` : '')
    + (lead ? `<section class="project-doc-section lead-plan lead-tree${board ? ' lead-board-wrap' : ''}">${board ? _boardHtml(plan, { run, ended }) : _planHtml(plan, { run, ended })}</section>` : '')
    + (lead && !board ? `<section class="project-doc-section lead-workers"></section>` : '')
    + (lead ? `<section class="project-doc-section lead-outputs">${_outputsHtml()}</section>` : '')
    + `<section class="project-doc-section lead-chatplans"></section>`;
  if (lead && !board) _attachSubplans(main.querySelector('.lead-plan'));
  if (proposal) { R.mountPanel(main, run, _api); R.syncStart(main); }
  _attachPending(main);
  const ow = main.querySelector('.lead-workers');
  if (ow) { ow.innerHTML = _otherHtml(plan, ended); ow.hidden = !ow.innerHTML; _attachSubplans(ow); _attachPending(ow); }
  _drawChatPlans(main.querySelector('.lead-chatplans'), { lead: !!lead });
  _drawDetail();
  if (_focusStep) { const n = _focusStep; _focusStep = 0; _flash = { n, until: Date.now() + FLASH_MS }; _ctx.focusStep?.(n); }
  else if (_flash.until > Date.now()) {
    const li = main.querySelector(`.lead-step[data-step="${_flash.n}"], .lead-card[data-step="${_flash.n}"]`);
    if (li) { li.classList.add('lead-step-focus'); setTimeout(() => li.classList.remove('lead-step-focus'), _flash.until - Date.now()); }
  }
}

function _viewSwitchHtml(board) {
  const b = (key, label, on) => `<button type="button" class="memory-toolbar-btn${on ? ' active' : ''}" data-act="lead-view" data-view="${key}" aria-pressed="${on}">${label}</button>`;
  return `<span class="lead-view-switch" role="group" aria-label="Plan view">${b('tree', 'Tree', !board)}${b('board', 'Board', board)}</span>`;
}

function _allWorkers(plan) {
  const seen = new Map();
  for (const w of [...(plan?.steps || []).flatMap(s => s.workers || []), ...(plan?.other || [])]) if (!seen.has(w.id)) seen.set(w.id, w);
  return [...seen.values()];
}

function _filtersHtml(plan) {
  const f = _filters;
  const chip = (act, label, on, extra = '') => `<button type="button" class="memory-cat-chip lead-filter-chip${on ? ' active' : ''}" data-act="${act}" aria-pressed="${on}"${extra}>${_esc(label)}</button>`;
  const ws = _allWorkers(plan).map(w => chip('lead-filter-worker', w.name || w.label, f.worker === w.id, ` data-wid="${_esc(w.id)}" title="${_esc(`Only ${w.label} ${w.name}`)}"`)).join('');
  return `<span class="lead-filters" role="group" aria-label="Filters">${chip('lead-filter-done', 'Hide done', f.hideDone)}${chip('lead-filter-attention', 'Needs you or stuck', f.attention)}${ws}</span>`;
}

/** Filters over steps (and Other-work workers): hide done, only needs you / stuck, one worker. */
function _stepShown(s) {
  const f = _filters;
  const look = _stepLook(s);
  if (f.hideDone && look === 'done') return false;
  if (f.attention && !ATTENTION.has(look)) return false;
  if (f.worker && !(s.workers || []).some(w => w.id === f.worker) && !(s.pointers || []).some(p => p.id === f.worker)) return false;
  return true;
}

function _workerShown(w) {
  const f = _filters;
  const look = _wLook(w);
  if (f.hideDone && (look === 'done' || look === 'stopped')) return false;
  if (f.attention && !ATTENTION.has(look)) return false;
  if (f.worker && w.id !== f.worker) return false;
  return true;
}

const LIVE = new Set(['queued', 'running', 'blocked', 'checking']);

function _workerHtml(w, { ended = null, other = false } = {}) {
  const who = w.name || w.label;
  const look = _wLook(w);
  const stop = !ended && LIVE.has(w.status) && w.status !== 'checking'
    ? `<button type="button" class="memory-toolbar-btn" data-act="lead-worker-stop" data-wid="${_esc(w.id)}" title="Stop ${_esc(who)}">${_ctx.icon('x', 11)}<span>Stop</span></button>` : '';
  const open = `<button type="button" class="memory-toolbar-btn lead-worker-link" data-act="lead-open" data-sid="${_esc(w.session_id)}" title="Open ${_esc(`${w.label} ${w.name}`.trim())}'s chat"><span>${_esc(w.label)}</span>${_ctx.icon('open', 11)}</button>`;
  const plan = w.subplan?.note ? `<button type="button" class="memory-toolbar-btn" data-act="lead-open-note" data-path="${_esc(w.subplan.note)}" title="Open ${_esc(who)}'s plan">${_ctx.icon('text', 11)}<span>Plan</span></button>` : '';
  const covers = w.covers ? `<span class="project-badge lead-covers" title="Covers steps ${_esc(w.covers)}">covers ${_esc(w.covers)}</span>` : '';
  const mode = w.mode_label ? `<span class="project-badge lead-worker-mode" title="Started from a ${_esc(w.mode_label)} turn: it has the same tools as that turn">${_esc(w.mode_label)}</span>` : '';
  const why = other ? (w.removed ? 'step removed' : (w.reason || '')) : '';
  const a = !ended && (_view?.run?.workers || []).find(x => x.id === w.id)?.activity;
  const live = a?.running ? `<span class="project-muted lead-step-worker">working · ${_clock(a.seconds)} · ${a.what ? `${a.done ? 'Just did' : 'Now'}: ${_esc(a.what)}` : 'Thinking'}</span>` : '';
  const moved = w.moved_at && LIVE.has(w.status) && !live ? `moved ${_ago(w.moved_at)}` : '';
  const line = [why, !w.subplan && w.last_line ? w.last_line : '', moved].filter(Boolean).join(' · ');
  return `
    <li class="lead-worker" data-wid="${_esc(w.id)}" data-state="${_esc(look)}">
      ${w.slot ? `<span class="lead-step-no lead-worker-slot">${_esc(w.slot)}</span>` : ''}
      <span class="project-row-main lead-worker-main">
        <span class="lead-step-text"><span class="project-worker-dot" data-state="${_esc(look)}" aria-hidden="true"></span>${_esc(who)} ${_chip(look)} ${covers} ${mode}</span>
        ${line ? `<span class="project-muted lead-step-worker">${_esc(line)}</span>` : ''}${live}
        ${w.subplan ? _pendingSlot(_subPending(w.subplan)) : ''}
      </span>
      <span class="project-doc-actions lead-step-actions">${other ? `<button type="button" class="memory-toolbar-btn" data-act="lead-detail" data-wid="${_esc(w.id)}" title="Details">${_ctx.icon('more', 11)}<span>Details</span></button>` : ''}${open}${plan}${stop}</span>
    </li>`;
}

function _planHtml(plan, { run = null, ended = null } = {}) {
  if (!plan || !(plan.steps || []).length) {
    return '<h6>Lead plan</h6><p class="project-muted">The lead has not proposed a plan yet.</p>';
  }
  const done = plan.steps.filter(s => s.done).length;
  const rows = plan.steps.filter(_stepShown).map((s, i) => {
    const n = s.n || i + 1;
    const look = _stepLook(s);
    const result = String(s.result || '').split('\n').find(Boolean) || '';
    const muted = [s.check ? `Done-check: ${s.check}` : '', result].filter(Boolean).join(' · ');
    const pointers = (s.pointers || []).map(p => `<span class="project-muted lead-pointer">${_esc(`also worked on by ${_workerName(p.id, p.label)}, shown under step ${p.under}`)}</span>`).join('');
    const ws = (s.workers || []).filter(w => !_filters.worker || w.id === _filters.worker || (s.pointers || []).some(p => p.id === _filters.worker)).map(w => _workerHtml(w, { ended })).join('');
    const sub = s.sub_total ? `<span class="lead-step-sub">${_bar(s.sub_done / s.sub_total, `${s.sub_done} of ${s.sub_total} sub-steps`)}<span class="project-muted">${_esc(`${s.sub_done} of ${s.sub_total}`)}</span></span>` : '';
    return `
      <li class="lead-step" data-state="${_esc(look)}" data-step="${n}" data-step-id="${_esc(s.id || '')}">
        <span class="lead-step-no">${n}</span>
        <span class="project-row-main">
          <button type="button" class="project-row-main lead-step-go" data-act="lead-detail" data-step="${n}" title="Details of step ${n}"><span class="lead-step-text">${_esc(s.text)} ${_chip(look)}</span></button>
          ${sub}
          ${muted ? `<span class="project-muted lead-step-result">${_esc(muted)}</span>` : ''}
          ${pointers}
          ${ws ? `<ul class="lead-list lead-step-workers">${ws}</ul>` : ''}
        </span>
      </li>`;
  }).join('');
  const head = ended ? `Lead plan · ${_esc(RUN_LABEL[ended.status] || ended.status)}` : 'Lead plan';
  const sid = run?.session_id || plan.session_id || '';
  return `<div class="lead-tree-head"><h6>${head} · ${_esc(plan.title)} · ${done}/${plan.steps.length} done${!ended && plan.status === 'proposed' ? ' · waiting for approval' : ''}</h6>${_planLinks(plan.note?.path || '', sid)}</div>
    ${_pendingSlot(_pendingOf(plan, sid))}
    <ol class="lead-list lead-steps">${rows || '<li class="project-muted lead-filter-empty">No steps match the filters.</li>'}</ol>`;
}

function _boardHtml(plan, { run = null, ended = null } = {}) {
  const steps = new Map((plan.steps || []).map((s, i) => [s.n || i + 1, s]));
  const other = new Map((plan.other || []).map(w => [w.id, w]));
  const sid = run?.session_id || plan.session_id || '';
  const cols = (_view.board || []).map(col => {
    const cards = col.cards.map(c => {
      if (c.step != null) {
        const s = steps.get(c.step);
        if (!s || !_stepShown(s)) return '';
        const look = _stepLook(s);
        const ws = [...(s.workers || []).map(w => ({ w, also: false })),
          ...(s.pointers || []).map(p => ({ w: { id: p.id, label: p.label, name: _workerName(p.id, p.label) }, also: true }))];
        const names = ws.map(({ w, also }) => `<span class="lead-card-worker"><span class="project-worker-dot" data-state="${_esc(also ? 'todo' : _wLook(w))}" aria-hidden="true"></span>${_esc((also ? 'also ' : '') + (w.name || w.label))}</span>`).join('');
        const sub = s.sub_total ? `<span class="lead-step-sub">${_bar(s.sub_done / s.sub_total)}<span class="project-muted">${_esc(`${s.sub_done} of ${s.sub_total}`)}</span></span>` : '';
        return `<li class="lead-card" data-step="${_esc(c.step)}" data-state="${_esc(look)}"><button type="button" class="lead-card-go" data-act="lead-detail" data-step="${_esc(c.step)}">
          <span class="lead-card-head"><span class="lead-step-no">${_esc(c.step)}</span><span class="lead-step-text">${_esc(s.text)}</span></span>
          <span class="lead-card-meta">${_chip(look)}${s.moved_at && look !== 'done' ? `<span class="project-muted">${_esc(_ago(s.moved_at))}</span>` : ''}</span>${sub}
          ${names ? `<span class="lead-card-workers">${names}</span>` : ''}</button></li>`;
      }
      const w = other.get(c.worker);
      if (!w || !_workerShown(w)) return '';
      const look = _wLook(w);
      return `<li class="lead-card lead-card-other" data-wid="${_esc(w.id)}" data-state="${_esc(look)}"><button type="button" class="lead-card-go" data-act="lead-detail" data-wid="${_esc(w.id)}">
        <span class="lead-card-head"><span class="project-field-label">Other work</span><span class="lead-step-text">${_esc(w.name || w.label)}</span></span>
        <span class="lead-card-meta">${_chip(look)}${w.reason || w.removed ? `<span class="project-muted">${_esc(w.removed ? 'step removed' : w.reason)}</span>` : ''}</span></button></li>`;
    }).filter(Boolean);
    return `<div class="lead-col" data-col="${_esc(col.key)}"><div class="lead-col-head"><span class="project-field-label">${_esc(col.title)}</span><span class="project-muted">${cards.length}</span></div><ul class="lead-list lead-col-cards">${cards.join('') || '<li class="project-muted lead-col-empty">Nothing here</li>'}</ul></div>`;
  }).join('');
  const done = (plan.steps || []).filter(s => s.done).length;
  const head = ended ? `Lead plan · ${_esc(RUN_LABEL[ended.status] || ended.status)}` : 'Lead plan';
  return `<div class="lead-tree-head"><h6>${head} · ${_esc(plan.title)} · ${done}/${plan.steps.length} done</h6>${_planLinks(plan.note?.path || '', sid)}</div>
    ${_pendingSlot(_pendingOf(plan, sid))}
    <div class="lead-board">${cols}</div>`;
}

function _otherHtml(plan, ended) {
  const ws = (plan?.other || []).filter(_workerShown);
  if (!ws.length) return '';
  return '<h6>Other work</h6><ul class="lead-list lead-other">' + ws.map(w => _workerHtml(w, { ended, other: true })).join('') + '</ul>';
}

// ── outputs ─────────────────────────────────────────────────────

function _outputRow(o) {
  const label = `${o.label}${o.path && o.kind !== 'page' && o.path !== o.label ? ` (${o.path})` : ''}`;
  const meta = [OUTPUT_KIND[o.kind] || o.kind, o.change, o.name || o.worker, _ago(o.at)].filter(Boolean).join(' · ');
  const link = o.href ? `<button type="button" class="project-row-main lead-step-go" data-act="lead-output" data-href="${_esc(o.href)}" title="Open"><span class="lead-step-text">${_esc(label)}</span></button>`
    : `<span class="lead-step-text">${_esc(label)}</span>`;
  return `<li class="lead-output" data-kind="${_esc(o.kind)}">${link}<span class="project-muted lead-output-meta">${_esc(meta)}</span></li>`;
}

function _outputsHtml() {
  const all = _outputsAll?.pid === _ctx.pid ? _outputsAll : null;
  const o = all || _view?.outputs || { items: [], total: 0 };
  const only = _filters.worker ? _allWorkers(_view.plan).find(w => w.id === _filters.worker) : null;
  const items = (o.items || []).filter(x => !only || x.worker === only.label);
  const more = !all && (o.total || 0) > (o.items || []).length
    ? `<button type="button" class="memory-toolbar-btn" data-act="lead-outputs-more">${_esc(`Show more (${o.total - o.items.length})`)}</button>` : '';
  return `<h6>Outputs${o.total ? ` · ${o.total}` : ''}</h6>`
    + (items.length ? `<ul class="lead-list lead-output-list">${items.map(_outputRow).join('')}</ul>${more}`
      : '<p class="project-muted">Nothing produced yet: files written, wiki pages changed and documents the workers make show here, newest first.</p>');
}

function _outputsLineHtml() {
  const o = _view?.outputs;
  if (!o || !o.total) return '';
  const newest = o.items?.[0];
  return `<div class="lead-outputs-row"><span class="project-field-label">Outputs</span><span class="project-muted">${_esc(`${o.total} so far${newest ? ` · newest ${newest.label}, ${_ago(newest.at)}` : ''}`)}</span>
    <button type="button" class="project-strip-link" data-act="lead-outputs">${_ctx.icon('open', 11)}<span>Show</span></button></div>`;
}

// ── step panel ──────────────────────────────────────────────────

function _openDetail({ step = 0, worker = '' } = {}) {
  _detail = { pid: _ctx.pid, step: Number(step) || 0, worker: step ? '' : String(worker || ''), data: null, error: '' };
  _drawDetail();
  _loadDetail();
}

async function _loadDetail({ quiet = false } = {}) {
  const d = _detail;
  if (!d) return;
  const q = d.step ? `?step=${encodeURIComponent(d.step)}` : `?worker=${encodeURIComponent(d.worker)}`;
  try {
    const data = await _api('GET', `/detail${q}`);
    if (_detail !== d) return;
    d.data = data; d.error = '';
  } catch (e) {
    if (_detail !== d) return;
    if (!quiet || !d.data) d.error = errorText(e, "Couldn't load the step.");
  }
  _drawDetail();
}

function _drawDetail() {
  const box = _host?.querySelector('.lead-detail');
  const wrap = box?.closest('.lead-plan-wrap');
  if (!box) return;
  const d = _detail;
  wrap?.classList.toggle('has-detail', !!d);
  if (!d) { box.hidden = true; box.innerHTML = ''; return; }
  if (box.contains(document.activeElement) || [...box.querySelectorAll('.lead-detail-steer textarea')].some(t => t.value.trim())) return;
  box.hidden = false;
  if (d.error) { box.innerHTML = _detailHead('Step') + errorHtml({ text: d.error, action: { label: 'Retry', data: { act: 'lead-detail-retry' } } }); return; }
  if (!d.data) { box.innerHTML = _detailHead(d.step ? `Step ${d.step}` : 'Worker') + loadingHtml('Loading…'); return; }
  const { head, workers, outputs } = d.data;
  const title = head.kind === 'step' ? `Step ${head.n}` : 'Other work';
  const bits = [];
  bits.push(`<div class="lead-detail-title"><span class="lead-step-text">${_esc(head.text || (workers[0]?.name || ''))}</span> ${_chip(head.look)}</div>`);
  if (head.sub_total) bits.push(`<span class="lead-step-sub">${_bar(head.sub_done / head.sub_total)}<span class="project-muted">${_esc(`${head.sub_done} of ${head.sub_total} sub-steps`)}</span></span>`);
  if (head.check) bits.push(`<div class="lead-brief-row"><span class="project-field-label">Done-check</span><span>${_esc(head.check)}</span></div>`);
  if (head.result) bits.push(`<div class="lead-brief-row"><span class="project-field-label">Result</span><pre class="lead-report-body">${_esc(head.result)}</pre></div>`);
  for (const w of workers) bits.push(_detailWorkerHtml(w));
  const outs = outputs?.items || [];
  bits.push(`<div class="lead-brief-row"><span class="project-field-label">Outputs${outputs?.total ? ` · ${outputs.total}` : ''}</span>${outs.length ? `<ul class="lead-list lead-output-list">${outs.map(_outputRow).join('')}</ul>` : '<span class="project-muted">Nothing produced yet.</span>'}</div>`);
  box.innerHTML = _detailHead(title) + `<div class="lead-detail-body">${bits.join('')}</div>`;
}

function _detailHead(title) {
  return `<div class="lead-detail-head"><h6>${_esc(title)}</h6><button type="button" class="memory-toolbar-btn" data-act="lead-detail-close" title="Close" aria-label="Close the step details">${_ctx.icon('x', 12)}</button></div>`;
}

function _detailWorkerHtml(w) {
  const used = [`${w.turns} turn${w.turns === 1 ? '' : 's'}`, w.hours ? _dur(w.hours) : ''].filter(Boolean).join(' · ');
  const lines = (w.lines || []).map(l => `<li>${_esc(l)}</li>`).join('');
  return `<div class="lead-detail-worker" data-wid="${_esc(w.id)}">
      <div class="lead-detail-wtitle"><span class="project-worker-dot" data-state="${_esc(w.look)}" aria-hidden="true"></span><span class="memory-item-title">${_esc(w.name || w.label)}</span> <span class="project-muted">${_esc(w.label)}</span> ${_chip(w.look)}</div>
      <span class="project-muted">${_esc([used, w.moved_at ? `moved ${_ago(w.moved_at)}` : ''].filter(Boolean).join(' · '))}</span>
      ${lines ? `<ul class="lead-list lead-detail-lines">${lines}</ul>` : ''}
      ${leadTalkHtml(w.talk)}
      ${w.result ? `<details class="lead-report-fold"><summary><span class="project-field-label">Result</span></summary><pre class="lead-report-body">${_esc(w.result)}</pre></details>` : ''}
      <div class="project-doc-actions lead-detail-actions">
        <button type="button" class="memory-toolbar-btn" data-act="lead-open" data-sid="${_esc(w.session_id)}">${_ctx.icon('chat', 11)}<span>Open chat</span></button>
        ${w.can_steer ? `<button type="button" class="memory-toolbar-btn" data-act="lead-detail-steer-open" data-wid="${_esc(w.id)}">${_ctx.icon('edit', 11)}<span>Steer this worker</span></button>` : ''}
        ${w.can_stop ? `<button type="button" class="memory-toolbar-btn" data-act="lead-worker-stop" data-wid="${_esc(w.id)}">${_ctx.icon('x', 11)}<span>Stop</span></button>` : ''}
      </div>
      ${w.can_steer ? `<form class="lead-steer lead-detail-steer" data-wid="${_esc(w.id)}" hidden>
        <div class="lead-steer-row"><textarea class="styled-prompt-input project-textarea" rows="2" aria-label="Message to ${_esc(w.name || w.label)}" placeholder="Your words reach it at its next step"></textarea>
        <button type="submit" class="memory-toolbar-btn project-primary" data-act="lead-detail-steer" data-wid="${_esc(w.id)}">Send</button></div></form>` : ''}
    </div>`;
}

async function _steerWorker(btn) {
  const form = btn.closest('.lead-detail-steer');
  const ta = form?.querySelector('textarea');
  const text = ta?.value.trim();
  if (!text) { ta?.focus(); return; }
  btn.disabled = true;
  try {
    const v = await _api('POST', '/steer', { message: text, worker: btn.dataset.wid });
    ta.value = '';
    document.activeElement?.blur?.();
    _setView(v);
    _render();
    _ctx.toast(v.delivered === 'next_step' ? 'Sent: the worker reads it at its next step' : 'Sent: the worker answers now');
    _loadDetail({ quiet: true });
  } catch (e) { _ctx.err(e, 'Not sent'); } finally { btn.disabled = false; }
}

function _drawChatPlans(box, { lead }) {
  if (!box) return;
  const rows = _view?.plans || [];
  if (!rows.length) {
    box.innerHTML = lead ? '' : '<h6>Plans</h6><p class="project-muted">No plans in this project yet. A lead\'s plan and each chat\'s plan show here.</p>';
    box.hidden = !box.innerHTML;
    return;
  }
  box.hidden = false;
  box.innerHTML = `<h6>${lead ? 'Other chat plans' : 'Plans'}</h6><ul class="lead-list lead-chatplan-list">` + rows.map(r => {
    const st = r.plan.status === 'done' ? 'done' : r.plan.status === 'verifying' ? 'checking' : r.plan.status === 'proposed' ? 'todo' : 'running';
    return `<li class="lead-chatplan" data-sid="${_esc(r.session_id)}">
      <div class="lead-chatplan-head">
        <span class="lead-chatplan-name">${_esc(r.chat)}</span>
        <span class="project-badge lead-chip${st === 'done' ? ' lead-chip-done' : st === 'checking' ? ' lead-chip-check' : ''}">${_esc(PLAN_STATUS[r.plan.status] || r.plan.status)}</span>
        ${_planLinks(r.plan.note, r.session_id)}
      </div>
      ${_pendingSlot(_subPending(r.plan))}
    </li>`;
  }).join('') + '</ul>';
  _attachPending(box);
  rows.forEach((r) => {
    box.querySelector(`.lead-chatplan[data-sid="${CSS.escape(r.session_id)}"]`)?.appendChild(subPlanEl(r.plan, { open: (r.plan.steps || []).length <= CHAT_PLAN_OPEN_MAX }));
  });
}

/** "08:00 · 1/4 steps done" (today) / "Nov 5 · …": the report's time and short summary; older reports have only a title. */
export function reportLine(r) {
  if (!r) return '';
  const bits = [];
  const at = r.at ? new Date(r.at) : null;
  if (at && !isNaN(at)) {
    bits.push(at.toDateString() === new Date().toDateString()
      ? fmtTime(at)
      : fmtDate(at));
  }
  bits.push(r.summary || r.title || '');
  return bits.filter(Boolean).join(' · ');
}

function _reportHtml(run, open = false) {
  const r = run.last_report;
  if (!r) return '';
  return `<details class="lead-report-fold"${open ? ' open' : ''}><summary><span class="project-field-label">Last report</span> <span class="project-muted">${_esc(reportLine(r))}</span></summary>
    <pre class="lead-report-body">${_esc(r.body)}</pre></details>`;
}

function _endedHtml(run) {
  return `<div class="project-banner lead-ended" data-run="${_esc(run.id)}">${_ctx.icon('history', 13)}<span>Run: ${RC.badgeHtml(run.control)} ${_esc(run.goal)}</span>
    ${RC.secondaryHtml(run.control, { writable: _ctx.writable })}
    <button type="button" class="memory-toolbar-btn" data-act="lead-open" data-sid="${_esc(run.session_id)}">${_ctx.icon('chat', 12)}<span>Open lead chat</span></button></div>
    ${_ctx.writable ? `<p class="project-muted lead-ended-next">Hand off again below for new work${(run.control?.secondary || []).length ? ', or Restart this run where it ended' : ''}.</p>` : ''}`;
}

export const LIMITS_NOTE = 'Chats running at once follow your model host\'s slots automatically; Max chats is the total the run may start.';

/** Folded Limits (hours / turns / chats), prefilled from Settings; `d` / `cap` from the server. */
export function limitsFoldHtml(d = {}, cap = {}) {
  const lim = (n) => `name="${n}" value="${_esc(d[n] ?? '')}"${cap[n] ? ` max="${_esc(cap[n])}"` : ''}`;
  const sum = [d.hours && `${d.hours} h`, d.turns && `${d.turns} turns`, d.chats && `${d.chats} chats`].filter(Boolean).join(' · ');
  return `<details class="lead-report-fold lead-limits-fold"><summary><span class="project-field-label">Limits</span> <span class="project-muted">${_esc(sum)}</span></summary>
      <p class="project-muted">${_esc(LIMITS_NOTE)}</p>
      <div class="lead-limits" role="group" aria-label="Limits">
        <label class="project-field-label">Max hours <input type="number" min="1" class="styled-prompt-input" ${lim('hours')}></label>
        <label class="project-field-label">Max turns <input type="number" min="1" class="styled-prompt-input" ${lim('turns')}></label>
        <label class="project-field-label">Max chats <input type="number" min="1" class="styled-prompt-input" ${lim('chats')}></label>
      </div></details>`;
}

/** {hours, turns, chats} typed in a Limits fold (blank = Settings default). */
export function limitsFrom(root) {
  const out = {};
  for (const n of ['hours', 'turns', 'chats']) {
    const v = Number(root.querySelector(`.lead-limits [name="${n}"]`)?.value);
    if (v > 0) out[n] = v;
  }
  return out;
}

function _handoffHtml() {
  if (!_ctx.writable) return '';
  return `
    <section class="project-doc-section lead-handoff-section"><h6>${(_view?.runs || []).some(r => r.status === 'active') ? 'Hand off another run' : 'Hand off to a lead'}</h6>
    <form class="project-main-edit lead-handoff">
      <p class="project-muted">A lead chat reads the project, asks what is unclear (or writes its brief straight away), plans the work, runs each step in a worker chat of this project and reports back. Its brief, plan and questions then show at the top of this Overview.</p>
      <label class="project-field-label" for="lead-goal-input">Goal</label>
      <textarea id="lead-goal-input" class="styled-prompt-input project-textarea" rows="3" placeholder="What the project should reach"></textarea>
      <label class="project-field-label" for="lead-done-input">Done when</label>
      <textarea id="lead-done-input" class="styled-prompt-input project-textarea" rows="2" placeholder="Optional: how you will know it is done (empty: the lead works it out in its brief)"></textarea>
      ${limitsFoldHtml(_view?.limits || {}, _view?.limit_caps || {})}
      <div class="project-edit-error" role="alert" hidden></div>
      <div class="project-actions"><button type="submit" class="memory-toolbar-btn project-primary" data-act="lead-handoff">Hand off</button>${_handoffMore ? '<button type="button" class="memory-toolbar-btn" data-act="lead-handoff-cancel">Cancel</button>' : ''}</div>
    </form></section>`;
}

/** Hand off form in the slot (`show`); typing kept across redraws. */
function _fillHandoff(slot, show) {
  if (!slot) return;
  if (!show) { slot.innerHTML = ''; slot.dataset.pid = ''; return; }
  if (slot.querySelector('.lead-handoff') && slot.dataset.pid === _ctx.pid) return;
  slot.dataset.pid = _ctx.pid;
  slot.innerHTML = _handoffHtml();
  const g = String(_ctx.goals || '').trim();
  const ta = slot.querySelector('#lead-goal-input');
  if (ta && g && g.length <= GOAL_PREFILL_MAX && !_handoffMore) ta.value = g;
}

function _runsHtml() {
  const runs = _view?.runs || [];
  const active = runs.some(r => r.status === 'active');
  if (runs.length < 2 && !(active && _ctx.writable)) return '';
  const shown = _view?.run?.id;
  const row = (r) => {
    const steps = r.steps_total ? `${r.steps_done}/${r.steps_total} steps` : '';
    const when = r.status === 'active' ? (r.workers_live ? `${r.workers_live} working` : '')
      : (r.ended_at ? `ended ${fmtDate(new Date(r.ended_at))}` : '');
    const meta = [steps, when, r.status !== 'active' ? r.result : (r.wait ? `Waiting for you${r.wait.note ? `: ${r.wait.note}` : ''}` : '')]
      .filter(Boolean).join(' · ');
    const cur = r.id === shown;
    return `<li class="lead-output lead-run"${cur ? ' aria-current="true"' : ''}>
      <button type="button" class="project-row-main lead-step-go" data-act="lead-run-pick" data-run="${_esc(r.id)}" title="${cur ? 'Shown below' : 'Open this run'}">${RC.badgeHtml(r.control)}<span class="lead-step-text">${_esc(r.goal)}</span></button>
      ${meta ? `<span class="project-muted lead-output-meta">${_esc(meta)}</span>` : ''}</li>`;
  };
  const more = active && _view?.run?.status === 'active' && _ctx.writable && !_handoffMore
    ? `<button type="button" class="memory-toolbar-btn" data-act="lead-handoff-more">${_ctx.icon('plus', 11)}<span>Hand off another run</span></button>` : '';
  return `<h6>Runs · ${runs.length}</h6>${runs.length > 1 ? `<ul class="lead-list lead-run-list">${runs.map(row).join('')}</ul>` : ''}${more}`;
}

async function _handoff(form) {
  const goal = form.querySelector('#lead-goal-input')?.value.trim() || '';
  const errBox = form.querySelector('.project-edit-error');
  if (!goal) { errBox.hidden = false; errBox.textContent = 'Write the goal first.'; return; }
  const btn = form.querySelector('[data-act="lead-handoff"]');
  if (btn?.disabled) return;
  const done = _busy(btn);
  try {
    _setView(await _api('POST', '', { goal, done_when: form.querySelector('#lead-done-input')?.value.trim() || '',
      ...limitsFrom(form) }));
    _handoffMore = false;
    _host.querySelector('.lead-handoff-slot').innerHTML = '';
    _render();
    _ctx.toast('Handed off: the lead reads the project first');
    _schedule();
  } catch (e) {
    errBox.hidden = false; errBox.textContent = errorText(e, 'The hand-off did not go through.');
  } finally { done(); }
}

async function _steer() {
  const ta = _host?.querySelector('#lead-steer-input');
  const text = ta?.value.trim();
  if (!text) return;
  try {
    const v = await _api('POST', '/steer', { message: text });
    ta.value = '';
    _setView(v);
    _render();
    _ctx.toast(v.run?.control?.state === 'paused' ? 'Sent: it waits in the lead chat until Resume'
      : v.delivered === 'next_step' ? 'Sent: the lead reads it at its next step' : 'Sent: the lead answers now');
  } catch (e) { _ctx.err(e, 'Not sent'); }
}

function _openPath(path, kind) {
  Q.openAbout(path, kind);
}

function _openHref(href) {
  if (href && !openHref(href)) location.hash = href;
}

async function _onClick(e) {
  if (await RC.onClick(e, _host, { pid: _ctx.pid, rid: _view?.run?.id, toast: _ctx.toast,
    onView: (v) => { if (v) _setView(v); _render(); _schedule(); },
    openOverview: (tab, qid) => _openFor(tab, qid) })) return;
  const form = e.target.closest('.lead-handoff');
  const btn = e.target.closest('[data-act]');
  if (!btn) return;
  const act = btn.dataset.act;
  if (act === 'lead-handoff' && form) { e.preventDefault(); _handoff(form); return; }
  if (!act.startsWith('lead-')) return;
  e.stopPropagation();
  if (btn.closest('summary')) e.preventDefault();
  try {
    if (act === 'lead-walk-pause') { _ctx.board(); return; }
    if (act === 'lead-walk' || act.startsWith('lead-ripple-')) {
      const v = await W.onWalkAct(act, btn, { root: _host, post: _reviewPost });
      if (v) { _setView(v); _render(); }
      if (v?.review_walk && act === 'lead-walk' && document.activeElement === document.body) {
        _host.querySelector(`.rw-buttons [data-go="${btn.dataset.go}"]`)?.focus({ preventScroll: true });
      }
      if (act === 'lead-ripple-apply') _ctx.toast(v?.ripple_undo ? 'Applied: undo it from Activity' : 'Applied');
      else if (act === 'lead-ripple-dismiss') _ctx.toast('Dismissed');
      return;
    }
    if (act.startsWith('lead-rs-') || act.startsWith('lead-q-')) {
      await R.onAct(act, btn, { root: _host, run: _view?.run, api: _api, openPath: _openPath,
        post: async (body) => { _setView(await _api('POST', '/change', body)); _render(); _ctx.toast('Sent: the lead revises the proposal'); } });
      return;
    }
    if (act === 'lead-retry') _load();
    else if (act === 'lead-run-pick') { _sel = { pid: _ctx.pid, rid: btn.dataset.run }; _detail = null; _outputsAll = null; _sinceKeep = null; _load(); }
    else if (act === 'lead-handoff-more') { _handoffMore = true; _render(); _host.querySelector('#lead-goal-input')?.focus(); }
    else if (act === 'lead-handoff-cancel') { _handoffMore = false; _render(); }
    else if (act === 'lead-open') _ctx.openChat(btn.dataset.sid);
    else if (act === 'lead-open-note') _ctx.openNote?.(btn.dataset.path);
    else if (act === 'lead-plan-tab') _ctx.openPlanTab?.(0);
    else if (act === 'lead-plan-step') _ctx.openPlanTab?.(Number(btn.dataset.step) || 0, { panel: !!btn.dataset.panel });
    else if (act === 'lead-outputs') {
      await _ctx.openPlanTab?.(0);
      _host?.querySelector('.lead-outputs')?.scrollIntoView({ block: 'start', behavior: 'smooth' });
    } else if (act === 'lead-output') _openHref(btn.dataset.href);
    else if (act === 'lead-outputs-more') {
      const o = await _api('GET', '/outputs');
      _outputsAll = { pid: _ctx.pid, ...o };
      const box = _host.querySelector('.lead-outputs');
      if (box) box.innerHTML = _outputsHtml();
    } else if (act === 'lead-report-open') {
      const d = _host.querySelector('.lead-report details');
      if (d) { d.open = true; d.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
    } else if (act === 'lead-seen') await _markSeen();
    else if (act === 'lead-view') { _setPlanView(btn.dataset.view); _render(); }
    else if (act === 'lead-filter-done') { _filters.hideDone = !_filters.hideDone; _render(); }
    else if (act === 'lead-filter-attention') { _filters.attention = !_filters.attention; _render(); }
    else if (act === 'lead-filter-worker') { _filters.worker = _filters.worker === btn.dataset.wid ? '' : btn.dataset.wid; _render(); }
    else if (act === 'lead-detail') {
      if (_ctx.mode !== 'plan') { await _ctx.openPlanTab?.(Number(btn.dataset.step) || 0); }
      _openDetail({ step: btn.dataset.step, worker: btn.dataset.wid });
    } else if (act === 'lead-detail-close') { _detail = null; _drawDetail(); }
    else if (act === 'lead-detail-retry') _loadDetail();
    else if (act === 'lead-detail-steer-open') {
      const f = _host.querySelector(`.lead-detail-steer[data-wid="${CSS.escape(btn.dataset.wid)}"]`);
      if (f) { f.hidden = !f.hidden; if (!f.hidden) f.querySelector('textarea')?.focus(); }
    } else if (act === 'lead-detail-steer') { e.preventDefault(); await _steerWorker(btn); }
    else if (act === 'lead-plan-approve') await _approvePlan(btn);
    else if (act === 'lead-change-approve') await _answerChange(btn, 'approve');
    else if (act === 'lead-change-reject') await _answerChange(btn, 'reject');
    else if (act === 'lead-start') {
      if (btn.disabled) return;
      const done = _busy(btn);
      try { _setView(await _api('POST', '/start')); } finally { done(); }
      _render(); _ctx.toast('Started: the lead plans the moves'); _schedule();
    } else if (act === 'lead-change') {
      e.preventDefault();
      if (btn.disabled) return;
      const ta = _host.querySelector('#lead-change-input');
      const text = ta?.value.trim();
      const exclude = R.exclusionList();
      if (!text && !exclude.length) { ta?.focus(); return; }
      const done = _busy(btn);
      try { _setView(await _api('POST', '/change', exclude.length ? { message: text, exclude } : { message: text })); } finally { done(); }
      R.clearExclusions();
      if (ta) ta.value = '';
      document.activeElement?.blur?.();
      _render(); _ctx.toast('Sent: the lead revises the proposal');
    }
    else if (act === 'lead-worker-mode') {
      const mode = btn.dataset.mode === 'serial' ? 'serial' : 'parallel';
      btn.disabled = true;
      try {
        _setView(await _api('POST', '/worker_mode', { mode })); _render();
        _ctx.toast(mode === 'serial' ? 'Workers now run one at a time' : 'Workers run in parallel');
      } finally { btn.disabled = false; }
    }
    else if (act === 'lead-review-tab') await _ctx.openTab?.('review');
    else if (act === 'lead-worker-stop') {
      const wid = btn.dataset.wid;
      if (!wid || btn.disabled) return;
      const w = (_view?.run?.workers || []).find(x => x.id === wid);
      btn.disabled = true;
      try {
        _setView(await _api('POST', `/workers/${encodeURIComponent(wid)}/stop`)); _render(); if (_detail) _loadDetail({ quiet: true });
        _ctx.toast(`Stopped ${w ? `${w.label} ${w.name}` : 'the worker'}: what it did stays; the lead decides what its step needs next`);
      } finally { btn.disabled = false; }
    } else if (act === 'lead-report-now') {
      if (btn.disabled) return;
      const done = _busy(btn);
      try { _setView(await _api('POST', '/report')); } finally { done(); }
      _render(); _ctx.toast('Report sent');
    }
  } catch (err) { _ctx.err(err, 'Not done'); }
}

document.addEventListener('submit', (e) => {
  const form = e.target.closest?.('.lead-handoff');
  if (form && _host?.contains(form)) { e.preventDefault(); _handoff(form); return; }
  const steer = e.target.closest?.('.lead-detail-steer');
  if (steer && _host?.contains(steer)) { e.preventDefault(); const b = steer.querySelector('[data-act="lead-detail-steer"]'); if (b) _steerWorker(b); }
});

export default { renderLead, stopLead, refreshLead, focusLeadStep, reportLine, runLabel };
