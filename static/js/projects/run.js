// The review or Restructure run of a project (one chat with a goal, a plan and helpers): its card on Work and the
// Review tab. Server: GET /api/projects/{pid}/review/run (src/projects/guided.py). Server text set escaped.

import { errorHtml, loadingHtml } from '../ui/widgets/panelStates.js';
import * as R from './restructure.js';
import * as Q from './questions.js';
import * as W from './reviewWalk.js';
import * as RC from './runControl.js';
import { mountReviewProject } from './reviewProject.js';
import { box } from './pageData.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

const PHASE_LABEL = { scoping: 'Getting on the same page', awaiting_start: 'Waiting for your Start' };
const BRIEF_ROWS = [['in_scope', 'In scope'], ['out_scope', 'Out of scope'], ['constraints', 'Constraints'],
  ['assumptions', 'Assumptions'], ['risks', 'Open risks and questions']];

const S = { host: null, ctx: null, mode: '', view: null, pid: '', seq: 0, briefOpen: false };
const _url = (tail) => `/api/projects/${encodeURIComponent(S.ctx.pid)}/review${tail}`;
const _tree = () => apiJson(_url('/run/tree'));
const _post = (path, body = {}) => apiJson(_url(path), { method: 'POST', body });
const _act = (action, body) => _post(`/run/${action}`, body);

/** Draw into `host`. `ctx`: {pid, kind, writable, icon, toast, err, openChat(sid), openNote(path), openTab(tab),
 * openProject(pid), board(), archive(project)}; `mode`: work | review. */
export function mountRun(host, ctx, mode) {
  if (S.pid !== ctx.pid) Object.assign(S, { view: null, briefOpen: false });
  Object.assign(S, { host, ctx, mode, pid: ctx.pid });
  R.setup(ctx.pid);
  host.innerHTML = mode === 'review' ? '<div class="run-pane"></div>'
    : box('run', ctx.kind === R.STRUCTURE_KIND ? 'Restructure' : 'Review', { body: '<div class="run-pane"></div>' });
  host.addEventListener('click', _onClick);
  host.addEventListener('submit', _onSubmit);
  host.addEventListener('toggle', (e) => { if (e.target.classList?.contains('run-brief-fold')) S.briefOpen = e.target.open; }, true);
  if (S.view) _render(); else _pane().innerHTML = loadingHtml('Loading the review…');
  return refreshRun();
}

const _pane = () => S.host?.querySelector('.run-pane');
const runShown = () => !!S.host?.isConnected;

export async function refreshRun() {
  if (!runShown()) return;
  const seq = ++S.seq, { host } = S;
  try {
    const view = await apiJson(_url('/run'));
    if (seq === S.seq && host === S.host) _got(view);
  } catch (e) {
    if (seq !== S.seq || host !== S.host || S.view) return;
    _pane().innerHTML = errorHtml({ text: "Couldn't load the review.", error: e, action: { label: 'Retry', data: { act: 'retry' } } });
  }
}

function _got(view) {
  S.seq++;  // a read still under way is older than this
  S.view = view;
  if (runShown()) _render();
}

/** The run as the screens show it. A review the user walks alone goes on without one: its walk comes with the
 * project, the run only once there was something to ask. */
function _shown() {
  const { run, review_walk: w } = S.view;
  if (!w || run?.status === 'active') return run && w ? { ...run, review_walk: w } : run;
  return { id: 'walk', project_id: S.pid, status: 'active', phase: 'working', review_slice: { list: w.list }, review_walk: w };
}

function _render() {
  if (S.mode === 'review') { _renderReview(); return; }
  const run = _shown();
  S.host.hidden = !run;
  if (!run) return;
  const kind = run.id === 'walk' ? 'walk' : run.status === 'active' ? `run ${run.id}` : `ended ${run.id}`;
  const pane = _pane();
  const fresh = pane.dataset.run !== kind;
  pane.dataset.run = kind;
  if (kind === 'walk') { _put(pane, `<div class="run-walk">${W.pointerHtml(run, esc, S.ctx.icon)}</div>`); return; }
  if (run.status !== 'active') {
    if (fresh) pane.innerHTML = '<div class="run-ended"></div><section class="project-doc-section run-brief"></section>';
    _put(pane.querySelector('.run-ended'), _endedHtml(run));
    _drawBrief(pane, run);
    return;
  }
  if (fresh) {
    pane.innerHTML = `<div class="run-head"></div>
      <section class="project-doc-section run-waiting"></section>
      <section class="project-doc-section run-walk"></section>
      <section class="project-doc-section run-brief"></section>${_messageHtml('Change course, add a constraint, answer something…')}`;
  }
  _put(pane.querySelector('.run-head'), (R.isStartKind(run) ? R.stepperHtml(run) : '') + _headHtml(run));
  const waiting = pane.querySelector('.run-waiting');
  if (!Q.holdRedraw(waiting)) {
    Q.mountWaiting(waiting, run.waiting, { earlier: true, surface: 'run', onSettled: () => refreshRun(), toast: S.ctx.toast, onOpen: Q.openAbout });
  }
  _put(pane.querySelector('.run-walk'), W.pointerHtml(run, esc, S.ctx.icon));
  _drawBrief(pane, run);
  _drawMessage(pane, run);
  pane.querySelectorAll('.run-waiting, .run-walk').forEach(el => { el.hidden = !el.innerHTML.trim(); });
}

function _drawBrief(pane, run) {
  const el = pane.querySelector('.run-brief');
  if (!el.contains(document.activeElement)) {
    const typed = el.querySelector('textarea')?.value;
    if (_put(el, _briefHtml(run))) {
      R.mountPanel(el, run, _tree);
      const again = el.querySelector('textarea');
      if (typed && again) again.value = typed;
    }
  }
  el.hidden = !el.innerHTML.trim();
  R.syncStart(pane);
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
  if (runShown() && S.view) _render();
});

// ── head, brief, message ────────────────────────────────────────

const _openChat = (run) => `<button type="button" class="memory-toolbar-btn" data-act="open-chat" data-sid="${esc(run.session_id)}" title="Open the chat of this run">${S.ctx.icon('chat', 12)}<span>Open chat</span></button>`;

function _headHtml(run) {
  const { writable } = S.ctx;
  return `<div class="run-goal">
      <span class="memory-item-title">${esc(run.goal)}</span>
      ${run.done_when ? `<span class="project-muted">Done when: ${esc(run.done_when)}</span>` : ''}
      <span class="project-muted">${PHASE_LABEL[run.phase] || 'Working'}</span>
    </div>
    <div class="project-doc-actions run-head-actions">
      ${RC.controlHtml(run, { writable, stop: false })}${_openChat(run)}${RC.stopHtml(run.control, { writable })}
    </div>`;
}

function _endedHtml(run) {
  const { writable, icon } = S.ctx;
  return `<div class="project-banner">${icon('history', 13)}<span>Run: ${RC.badgeHtml(run.control)} ${esc(run.goal)}</span>
      ${RC.actionHtml(run, { writable })}${_openChat(run)}</div>
    ${writable ? '<p class="project-muted run-ended-next">Restart goes on where this run ended.</p>' : ''}`;
}

function _briefHtml(run) {
  const b = run.brief, active = run.status === 'active';
  if (!b) {
    if (!active || run.phase !== 'scoping') return '';
    return `<h6>Getting on the same page</h6><p class="project-muted">${run.project_kind === R.STRUCTURE_KIND
      ? 'The agent reads the wiki’s structure and the pages it can’t place, then asks what is unclear before it proposes anything.'
      : 'The agent reads what is to be reviewed, then writes a plan of what it understood, or asks what is unclear. Nothing changes before your Start.'}</p>`;
  }
  const meta = b.revision > 1 ? `revision ${b.revision}` : '';
  const rows = [];
  if (b.proposal || b.slice) {
    rows.push(`<p class="project-muted">${b.adjusted ? 'Adjusted while the work goes on: a better way was found for part of it.'
      : 'A draft of the general shape: it is refined as the pages are read; new removals or compactions come back to you first.'}</p>`);
  }
  const row = (label, html) => rows.push(`<div class="run-brief-row"><span class="project-field-label">${label}</span>${html}</div>`);
  row('Goal', `<span>${esc(b.goal)}</span>`);
  if (b.done_when) row('Done when', `<span>${esc(b.done_when)}</span>`);
  for (const [k, label] of BRIEF_ROWS) {
    if (Array.isArray(b[k]) && b[k].length) row(label, `<ul class="project-plain-list run-brief-items">${b[k].map(i => `<li>${esc(i)}</li>`).join('')}</ul>`);
  }
  if (b.slice) rows.push(_sliceHtml(b.slice));
  if (R.hasProposal(run)) {
    rows.push(R.panelHtml());
    if (b.proposal?.why) row('Why', `<span>${esc(b.proposal.why)}</span>`);
  }
  const body = `<div class="run-brief-body">${rows.join('')}</div>`;
  const waits = active && run.needs_start, ready = waits && run.start.ready;
  if (!waits) {
    return `<details class="run-brief-fold"${S.briefOpen ? ' open' : ''}><summary><span class="project-field-label">Plan</span> <span class="project-muted">${esc([meta, b.goal].filter(Boolean).join(' · '))}</span></summary>${body}</details>`;
  }
  const head = b.proposal ? 'Plan: the new structure (draft)' : b.slice ? 'Plan of the review (draft)' : 'Plan';
  return `<h6>${head}${meta ? ` · ${meta}` : ''}</h6>${ready ? _startHtml(run.start.kept) : _heldHtml(run.start)}${body}${ready && S.ctx.writable ? _changeHtml() : ''}`;
}

function _startHtml(kept) {
  const note = kept ? ` It kept the plan as it was after your ${kept.kind === 'answers' ? 'answers' : 'change'}.` : '';
  return `<div class="project-banner run-start">${S.ctx.icon('clock', 13)}<span>Waiting for you: read the plan, then press Start, or say what to change below.${note}</span>
      ${S.ctx.writable ? `<button type="button" class="memory-toolbar-btn project-primary" data-act="run-start" title="${R.START_TITLE}">Start</button>` : ''}</div>`;
}

function _heldHtml(st) {
  if (st.block === 'questions') {
    return `<div class="project-banner">${S.ctx.icon('clock', 13)}<span>The agent asked more questions (above). Answer or skip them; Start comes back once it has what it needs.</span></div>`;
  }
  const p = st.pending || {};
  const sent = p.kind === 'answers' ? 'your answers' : 'your change';
  return `<div class="project-banner" role="status">${S.ctx.icon('clock', 13)}<span>The agent is revising the plan after ${sent}${p.text ? `: “${esc(p.text)}”` : ''}. Start comes back with the new revision.</span></div>`;
}

/** Wiki review brief: topic, goal, must / must not (and where it goes), now vs should, gaps. */
function _sliceHtml(s) {
  const row = (label, html) => (html ? `<div class="run-brief-row"><span class="project-field-label">${label}</span>${html}</div>` : '');
  const list = (items) => (items?.length ? `<ul class="project-plain-list run-brief-items">${items.map(i => `<li>${i}</li>`).join('')}</ul>` : '');
  const text = (v) => (v ? `<span>${esc(v)}</span>` : '');
  const should = String(s.should || '');
  return row('Topic', text(s.topic)) + row('Slice goal', text(s.goal)) + row('Must contain', list((s.must || []).map(esc)))
    + row('Must not', list((s.must_not || []).map(m => `${esc(m.what)}${m.where ? ` → ${esc(m.where)}` : ''}`)))
    + row('Now', text(s.now)) + row('Should be', should.includes('\n') ? list(should.split('\n').filter(Boolean).map(esc)) : text(should))
    + row('Gaps', list((s.gaps || []).map(esc)));
}

function _changeHtml() {
  return `<form class="run-form" data-form="change">
      <label class="project-field-label" for="run-change-input">Change</label>
      <div class="run-form-row">
        <textarea id="run-change-input" class="styled-prompt-input project-textarea" rows="2" placeholder="What to do differently (the agent revises the plan)…"></textarea>
        <button type="submit" class="memory-toolbar-btn">Send</button>
      </div>
    </form>`;
}

function _messageHtml(placeholder) {
  return `<form class="run-form" data-form="message">
      <label class="project-field-label" for="run-message-input">Message the agent</label>
      <span class="project-muted run-form-hint"></span>
      <div class="run-form-row">
        <textarea id="run-message-input" class="styled-prompt-input project-textarea" rows="2" placeholder="${esc(placeholder)}"></textarea>
        <button type="submit" class="memory-toolbar-btn project-primary">Send</button>
      </div>
    </form>`;
}

function _drawMessage(pane, run) {
  const form = pane.querySelector('[data-form="message"]');
  form.hidden = !run.session_id || run.status !== 'active' || !S.ctx.writable;
  const hint = run.control?.state === 'paused' ? 'The run is paused: your message starts it again.'
    : 'Posts in the chat as your words; the agent reads it at its next step.';
  const el = form.querySelector('.run-form-hint');
  if (el.textContent !== hint) el.textContent = hint;
}

// ── Review tab ──────────────────────────────────────────────────

function _renderReview() {
  const run = _shown();
  const pane = _pane();
  if (!run) { pane.innerHTML = '<p class="project-muted">No review run yet. Start one with Review… in the Library.</p>'; pane.dataset.run = ''; return; }
  if (pane.dataset.run !== run.id) {
    pane.dataset.run = run.id;
    pane.innerHTML = `<div class="run-review">
        <div class="run-review-head"></div>
        <section class="project-doc-section run-walk"></section>
        <section class="project-doc-section run-ripples"></section>
        ${_messageHtml(`Something about this ${W.nounOf(run.review_walk)} or the walk…`)}
      </div>`;
  }
  const alone = !!run.review_walk?.alone;
  _put(pane.querySelector('.run-review-head'), alone && run.control?.state !== 'paused' ? ''
    : `${RC.controlHtml(run, { writable: S.ctx.writable, stop: false })}${run.review_walk?.started ? '' : `<span class="project-muted">${esc(run.goal)}</span>`}`);
  const walk = pane.querySelector('.run-walk');
  if (alone) _drawAlone(walk, run);
  else if (!walk.contains(document.activeElement)) _put(walk, W.walkHtml(run, esc));
  W.fillWalkPage(walk);
  W.fillQuestions(walk, run);
  _put(pane.querySelector('.run-ripples'), W.ripplesHtml(run, esc));
  _drawMessage(pane, run);
  pane.querySelectorAll('.run-review-head, .run-walk, .run-ripples').forEach(el => { el.hidden = !el.innerHTML.trim(); });
}

/** Redrawn for each new item, whatever has the focus; the same item waits while one of its fields has it. A walk
 * button keeps the focus, so Enter goes on. */
function _drawAlone(el, run) {
  const at = document.activeElement;
  const here = el.contains(at);
  const path = run.review_walk.current?.path || '';
  if (here && el.dataset.at === path && at.closest('.rw-grid')) return;
  const go = here ? at.dataset.go : '';
  if (_put(el, W.walkHtml(run, esc)) && go) el.querySelector(`[data-act="walk"][data-go="${go}"]`)?.focus({ preventScroll: true });
  if (el.dataset.at && el.dataset.at !== path) el.closest('.project-main')?.scrollTo?.({ top: 0 });
  el.dataset.at = path;
  const slot = el.querySelector('.rw-project');
  if (slot) mountReviewProject(slot, { writable: S.ctx.writable, open: S.ctx.openProject, archive: async (p) => {
    if (await S.ctx.archive(p)) _got(await _post('/walk', { go: 'next', at: path }));
  } });
}

// ── actions ─────────────────────────────────────────────────────

/** Answer: its question, here or in the Review tab. */
async function _openAnswer(tab, qid) {
  if ((tab === 'review') !== (S.mode === 'review')) { await S.ctx.openTab(tab); return; }
  const at = (qid && S.host.querySelector(`[data-question-id="${CSS.escape(qid)}"]`)) || S.host.querySelector('.run-waiting, .rw-questions');
  at?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  at?.querySelector('textarea, input')?.focus({ preventScroll: true });
}

async function _onClick(e) {
  const { ctx } = S;
  if (await RC.onClick(e, S.host, { pid: ctx.pid, toast: ctx.toast, onView: _got, openTab: _openAnswer })) return;
  const btn = e.target.closest('[data-act]');
  if (!btn) return;
  const act = btn.dataset.act;
  e.stopPropagation();
  try {
    if (act === 'retry') refreshRun();
    else if (act === 'open-chat') ctx.openChat(btn.dataset.sid);
    else if (act === 'open-note') ctx.openNote(btn.dataset.path);
    else if (act === 'review-tab') await ctx.openTab('review');
    else if (act === 'walk-pause') ctx.board();
    else if (act === 'walk' || act.startsWith('ripple-')) {
      const view = await W.onWalkAct(act, btn, { root: S.host, post: _post });
      _got(view);
      if (act === 'walk' && view.review_walk && document.activeElement === document.body) {
        S.host.querySelector(`.rw-buttons [data-go="${btn.dataset.go}"]`)?.focus({ preventScroll: true });
      }
      if (act === 'ripple-apply') ctx.toast(view.ripple_undo ? 'Applied: undo it from Activity' : 'Applied');
      else if (act === 'ripple-dismiss') ctx.toast('Dismissed');
    } else await R.onAct(act, btn, { root: S.host, run: S.view.run, tree: _tree, openPath: Q.openAbout, send: () => _change('') });
  } catch (err) { ctx.err(err, 'Not done'); }
}

async function _change(message) {
  const exclude = R.exclusionList();
  const view = await _act('change', exclude.length ? { message, exclude } : { message });
  R.clearExclusions();
  _got(view);
  S.ctx.toast('Sent: the agent revises the plan');
}

async function _onSubmit(e) {
  const form = e.target.closest('.run-form');
  if (!form) return;
  e.preventDefault();
  const btn = form.querySelector('[type="submit"]'), field = form.querySelector('textarea');
  const text = field.value.trim();
  const change = form.dataset.form === 'change';
  if (btn.disabled || !text && !(change && R.hasExclusions())) { field.focus(); return; }
  btn.disabled = true;
  field.value = '';
  field.blur();
  try {
    if (change) await _change(text);
    else {
      const busy = S.view.run?.control?.state === 'running';
      _got(await _act('tell', { message: text }));
      S.ctx.toast(busy ? 'Sent: the agent reads it at its next step' : 'Sent: the agent answers now');
    }
  } catch (err) {
    if (!field.value) field.value = text;
    S.ctx.err(err, 'Not sent');
  } finally { btn.disabled = false; }
}
