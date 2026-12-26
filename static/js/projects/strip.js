// Project strip under the chat header (project chats only): project › role, links to the project Overview, the
// plan step and the lead chat; in a worker "Lead said"; in the lead chat its open questions (the Overview's
// question cards, questions.js; several fold to "N questions for you", the choice remembered; a sent answer is the
// user's message in the transcript, projects/answerBubble.js) and the last report. The lead chat also mirrors the
// Overview's project card (plan progress, plan changes to approve) and, in a review, the walk (progress, Back /
// Skip / Next, fixes waiting on other pages) from GET /api/projects/{pid}/lead, so the project is run from its
// lead chat. Server: GET /api/projects/by-session/{sid} `role` (src/agent/lead/ chat_role). Server text set
// escaped.

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { openProject, projectOfChat, projectIcon } from './index.js';
import { reportLine } from './lead.js';
import { workerWord } from './words.js';
import { leadTalkHtml } from './answerBubble.js';
import { mountWaiting, holdRedraw } from './questions.js';
import { want as liveWant, onPing, connected as liveConnected, covered as liveCovered, debounce, FALLBACK_MS } from './live.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import Storage from '../ui/boot/storage.js';
import { apiJson } from '../ui/boot/http.js';
import * as RC from './runControl.js';
import * as W from './reviewWalk.js';

const STRIP_ID = 'project-strip';
const CHEVRON = icon('chevron-right', { size: 10 });

let _sid = '';
let _role = null;
let _seq = 0;
let _timer = null;
let _reportOpen = false;
const QFOLD_KEY = 'outis-strip-questions-open-v1';
const OVFOLD_KEY = 'outis-strip-overview-open-v1';
let _lead = null;

function _qOpen() {
  return Storage.getBool(QFOLD_KEY);
}

function _currentSid() {
  try { return window.sessionModule?.getCurrentSessionId?.() || ''; } catch (_) { return ''; }
}

function _host() {
  let el = document.getElementById(STRIP_ID);
  if (el) return el;
  const bar = document.querySelector('#chat-container > .chat-top-bar');
  if (!bar) return null;
  el = document.createElement('div');
  el.id = STRIP_ID;
  el.className = 'project-strip';
  el.setAttribute('role', 'navigation');
  el.setAttribute('aria-label', 'Project');
  el.hidden = true;
  el.addEventListener('click', _onClick);
  el.addEventListener('click', (e) => RC.onClick(e, el, { pid: _role?.project_id, rid: _role?.run?.id, onView: () => syncStrip(),
    openOverview: (tab) => openProject(_role.project_id, tab === 'review' ? 'review' : 'overview') }));
  bar.after(el);
  return el;
}

function _clear() {
  _role = null;
  _lead = null;
  const el = document.getElementById(STRIP_ID);
  if (el) { el.hidden = true; el.innerHTML = ''; }
  _stopPoll();
  liveWant('project-strip', false);
}

function _stopPoll() { if (_timer) { clearTimeout(_timer); _timer = null; } }

function _rearm() {
  _stopPoll();
  _timer = setTimeout(() => { if (!document.hidden && !liveConnected()) syncStrip(); else _rearm(); }, FALLBACK_MS);
}

const _pinged = debounce(() => { if (_sid) syncStrip(); }, 300);
onPing((ping) => { if (_role && ping.project_id === _role.project_id) _pinged(); });

/** Draw the strip for the open chat; a chat in no project makes no request. */
export async function syncStrip({ sid = _currentSid() } = {}) {
  if (!sid || !projectOfChat(sid)) { _sid = sid; _clear(); return; }
  const seq = ++_seq;
  _sid = sid;
  let data = null;
  try {
    const res = await fetch(`/api/projects/by-session/${encodeURIComponent(sid)}`, { credentials: 'same-origin' });
    data = res.ok ? await res.json() : null;
  } catch (_) { data = null; }
  if (seq !== _seq || sid !== _sid) return;
  if (!data?.role) { _clear(); return; }
  _role = data.role;
  _lead = null;
  if (_role.kind === 'lead' && _role.run) {
    try { _lead = await apiJson(`/api/projects/${encodeURIComponent(_role.project_id)}/lead?run=${encodeURIComponent(_role.run.id || '')}`); } catch (_) { _lead = null; }
    if (seq !== _seq || sid !== _sid) return;
  }
  _render();
  _stopPoll();
  liveWant('project-strip', true);
  if (_role.kind !== 'member' && _role.run?.status === 'active') {
    _timer = setTimeout(() => { if (!document.hidden && !liveConnected()) syncStrip(); else if (!document.hidden) _rearm(); }, FALLBACK_MS);
  }
}

function _render() {
  const el = _host();
  if (!el || !_role) return;
  if (holdRedraw(el)) return;
  const r = _role;
  const parts = [`<button type="button" class="project-strip-link" data-act="strip-project" title="Open the project overview">${projectIcon('project', 12)}<span>${_esc(r.project_name)}</span></button>`];
  const sep = `<span class="project-strip-sep">${CHEVRON}</span>`;
  if (r.kind === 'lead') {
    parts.push(sep, `<span class="project-strip-role">Lead</span>`);
    if (r.run?.control) {
      parts.push(RC.badgeHtml(r.run.control), RC.waitHtml(r.run.wait), RC.actionHtml(r.run.control, { small: true }), RC.secondaryHtml(r.run.control));
      if (r.run.control.can_stop) {
        parts.push(`<details class="run-menu"><summary class="todo-icon-btn" title="More" aria-label="More">${icon('ellipsis', { size: 12 })}</summary><div class="run-menu-list">${RC.stopHtml(r.run.control)}</div></details>`);
      }
    }
  } else if (r.kind === 'worker' && r.worker) {
    const w = r.worker;
    const bits = [w.label || 'Worker'];
    if (w.step) bits.push(`step ${w.step}`);
    bits.push(workerWord(w.status));
    parts.push(sep, `<button type="button" class="project-strip-link" data-act="strip-step" data-step="${_esc(w.step || '')}" title="${_esc(w.step_text ? `Step ${w.step}: ${w.step_text} (Plan tab)` : 'Show the plan')}"><span class="project-worker-dot" data-state="${_esc(w.status)}" aria-hidden="true"></span><span>${_esc(bits.join(' · '))}</span></button>`);
  }
  if (r.lead_chat && r.kind !== 'lead') {
    parts.push(`<button type="button" class="project-strip-link project-strip-lead" data-act="strip-lead" title="Open the lead chat">${projectIcon(r.kind === 'worker' ? 'back' : 'chat', 11)}<span>Lead chat</span></button>`);
  }
  let html = `<div class="project-strip-row">${parts.join('')}</div>`;
  if (r.kind === 'lead' && r.run?.control) html += RC.raiseFormHtml(r.run.control, r.run.limits || {}, r.run.limit_caps || {});
  if (r.kind === 'worker' && (r.talk || []).length) {
    html += leadTalkHtml(r.talk, { waiting: !!r.worker?.waiting_lead });
  } else if (r.kind === 'worker' && r.lead_said) {
    html += `<div class="project-strip-said"><span class="project-muted">Lead said:</span> <span class="project-strip-said-text">${_esc(r.lead_said)}</span></div>`;
  }
  if (r.kind === 'lead') html += _overviewHtml();
  const open = r.kind === 'lead' ? (r.waiting || []).filter(q => q.status === 'open' && q.session_id !== r.lead_chat) : [];
  if (open.length > 1) {
    html += `<details class="project-strip-card project-strip-qfold"${_qOpen() ? ' open' : ''}>
      <summary><span class="project-strip-qcount">${open.length} questions for you</span></summary>
      <div class="project-strip-questions"></div></details>`;
  } else if (open.length) html += `<div class="project-strip-questions"></div>`;
  if (r.kind === 'lead') {
    if (r.report) {
      html += `<details class="project-strip-card project-strip-report"${_reportOpen ? ' open' : ''}>
        <summary><span class="project-muted">Last report</span> ${_esc(reportLine(r.report))}</summary>
        <pre class="lead-report-body">${_esc(r.report.body)}</pre></details>`;
    }
  }
  const keep = el.querySelector('.project-strip-questions');
  if (el.querySelector('.run-raise:not([hidden])')?.contains(document.activeElement)) return;
  el.innerHTML = html;
  el.hidden = false;
  const qbox = el.querySelector('.project-strip-questions');
  if (qbox) {
    if (keep) qbox.replaceWith(keep);
    mountWaiting(keep || qbox, open, { chat: true, sent: false, surface: 'strip', onSettled: () => syncStrip(), toast: (t) => { try { uiModule.showToast(t); } catch (_) { /* no toast host */ } } });
  }
  el.querySelector('.project-strip-report')?.addEventListener('toggle', (e) => { _reportOpen = e.target.open; });
  el.querySelector('.project-strip-qfold')?.addEventListener('toggle', (e) => Storage.setBool(QFOLD_KEY, e.target.open));
  el.querySelector('.project-strip-overview')?.addEventListener('toggle', (e) => Storage.setBool(OVFOLD_KEY, e.target.open));
}


function _pct(v) { return Math.max(0, Math.min(100, Math.round(Number(v || 0) * 100))); }

function _walkButtons(w, run) {
  const n = _esc(W.nounOf(w));
  const b = (go, label, title, primary = false) => `<button type="button" class="memory-toolbar-btn${primary ? ' project-primary' : ''}" data-act="lead-walk" data-go="${go}" title="${title}">${label}</button>`;
  if (!w.started) return run.phase === 'working' ? `<div class="rw-buttons">${b('start', 'Start the walk', `Go through each ${n} with the lead`, true)}</div>` : '';
  if (w.done) return '';
  return `<div class="rw-buttons">${b('back', 'Back', `The previous ${n}`)}${b('skip', 'Skip', `Leave this ${n} unchecked and go on`)}${b('next', 'Next', `This ${n} is right: checked, go on`, true)}</div>`;
}

/** '' unless the lead chat's run has something the Overview shows: progress, changes, the walk. */
function _overviewHtml() {
  const run = _lead?.run;
  if (!run || run.id !== _role?.run?.id) return '';
  const s = _lead.summary || {};
  const walk = run.review_slice && run.status === 'active' ? (run.review_walk || { started: false, noun: W.nounOf(run.review_walk) }) : null;
  const rows = [];
  let head = '';
  if (s.total) {
    rows.push(`<div class="lead-summary-row"><span class="plan-progress-bar lead-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${_pct(s.value)}" aria-label="${_esc(`${s.percent}% of the plan`)}"><span class="plan-progress-fill" style="width:${_pct(s.value)}%"></span></span><span class="lead-summary-pct">${_esc(s.percent)}%</span></div>`);
    if (s.line) rows.push(`<div class="lead-summary-line">${_esc(s.line)}</div>`);
    head = `${s.percent}% of the plan`;
  }
  if (s.changes) {
    rows.push(`<div class="project-strip-ov-line"><span>${_esc(`${s.changes} plan change${s.changes === 1 ? '' : 's'} to approve`)}</span><button type="button" class="project-strip-link" data-act="strip-project">Overview</button></div>`);
  }
  if (walk) {
    if (W.hasWalk(run)) rows.push(W.progressHtml(walk, _esc));
    const cur = walk.current && !walk.done ? walk.current : null;
    if (cur) {
      const label = cur.label || cur.item?.label || String(cur.path || '').replace(/^.*\//, '').replace(/\.md$/i, '');
      const path = cur.item ? cur.item.page : cur.path;
      rows.push(`<div class="project-strip-ov-line"><span class="project-muted">Now</span>${path ? `<button type="button" class="project-strip-link" data-act="strip-note" data-path="${_esc(path)}" title="Open in the wiki"><span>${_esc(label)}</span></button>` : `<span>${_esc(label)}</span>`}</div>`);
    }
    rows.push(_walkButtons(walk, run));
    const fixes = (walk.ripples || []).length;
    if (fixes) rows.push(`<div class="project-strip-ov-line"><span>${_esc(`${fixes} fix${fixes === 1 ? '' : 'es'} to check on other ${W.pluralOf(walk)}`)}</span><button type="button" class="project-strip-link" data-act="strip-review">Review tab</button></div>`);
    head = walk.started ? W.progressText(walk) : `Walk through the ${W.pluralOf(walk)}`;
  }
  if (!rows.length) return '';
  const open = Storage.get(OVFOLD_KEY) !== '0';
  const links = `<div class="project-strip-ov-line">`
    + `<button type="button" class="project-strip-link" data-act="strip-project">${projectIcon('project', 11)}<span>Overview</span></button>`
    + (walk ? `<button type="button" class="project-strip-link" data-act="strip-review">${icon('external-link', { size: 11 })}<span>Review tab</span></button>` : '') + `</div>`;
  return `<details class="project-strip-card project-strip-overview"${open ? ' open' : ''}>
    <summary><span class="project-muted">${walk ? 'Review' : 'Project'}</span> <span class="project-strip-ov-head">${_esc(head)}</span></summary>
    <div class="project-strip-ov-body">${rows.join('')}${links}</div></details>`;
}


let _choice = null;

function _closeChoice(value) {
  if (!_choice) return;
  const { el, resolve } = _choice;
  _choice = null;
  el.remove();
  resolve(value);
}

async function _post(path, body) {
  return apiJson(`/api/projects/${encodeURIComponent(_role.project_id)}/lead/${encodeURIComponent(_role.run?.id || '')}${path}`, { method: 'POST', body: body || {} });
}

/** The composer keeps what was typed until a choice went through (Cancel or an error: back in the box). */
function _keepText(text) {
  const box = document.getElementById('message');
  if (!box || box.value.trim() || !text) return;
  box.value = text;
  box.dispatchEvent(new Event('input', { bubbles: true }));
}

/** Resolves 'send' (go on with the normal send) or 'stop' (handled here / cancelled). */
export function sendGuard(sid, text) {
  const ctl = _role?.kind === 'lead' && sid === _sid ? _role.run?.control : null;
  const offer = RC.offerFor(ctl);
  if (!offer) return Promise.resolve('send');
  _closeChoice('stop');
  const box = document.getElementById('message');
  const form = box?.closest('.chat-input-top') || box?.parentElement;
  if (!form) return Promise.resolve('send');
  const el = document.createElement('div');
  el.className = 'run-send-choice';
  el.setAttribute('role', 'group');
  el.setAttribute('aria-label', 'Send to the project lead');
  el.innerHTML = `<span class="project-muted">${_esc(offer.text)}</span>
    ${offer.options.map(([key, label], i) => `<button type="button" class="memory-toolbar-btn${i ? '' : ' project-primary'}" data-choice="${key}">${_esc(label)}</button>`).join('')}
    <button type="button" class="todo-icon-btn" data-choice="cancel" title="Keep editing" aria-label="Keep editing">${icon('x', { size: 11 })}</button>
    <span class="project-edit-error" role="alert" hidden></span>`;
  form.before(el);
  const say = (t) => { try { uiModule.showToast(t); } catch (_) { /* no toast host */ } };
  const err = (e2, fallback) => { const b = el.querySelector('.project-edit-error'); b.hidden = false; b.textContent = e2?.message || fallback; };
  el.addEventListener('click', async (e) => {
    const b = e.target.closest('[data-choice]');
    if (!b) return;
    const c = b.dataset.choice;
    if (c === 'cancel') { _keepText(text); _closeChoice('stop'); return; }
    b.disabled = true;
    try {
      if (c === 'resume' || c === 'reset') {
        await _post('/resume', c === 'reset' ? { reset: true } : {});
        say(c === 'reset' ? 'Counts reset and resumed: sending' : 'Resumed: sending');
        _closeChoice('send'); syncStrip(); return;
      }
      if (c === 'plain' && offer.kind === 'ended') { _closeChoice('send'); return; }
      if (c === 'plain') {
        await _post('/steer', { message: text });
        say('Sent: it waits in the chat until Resume');
      } else if (c === 'restart') {
        await _post('/restart', { message: text });
        say('Restarted: the lead picks up your message');
      } else if (c === 'hand_off') {
        await apiJson(`/api/projects/${encodeURIComponent(_role.project_id)}/lead`, { method: 'POST', body: { goal: text, session_id: sid } });
        say('Handed off again: the lead reads the project first');
      }
      const box = document.getElementById('message');
      if (box) { box.value = ''; box.dispatchEvent(new Event('input', { bubbles: true })); }
      _closeChoice('stop');
      try { await window.sessionModule?.selectSession?.(sid); } catch (_) { /* reload later */ }
      syncStrip();
    } catch (e2) { b.disabled = false; _keepText(text); err(e2, 'Not sent.'); }
  });
  el.querySelector(`[data-choice="${offer.options[0][0]}"]`)?.focus({ preventScroll: true });
  return new Promise((resolve) => { _choice = { el, resolve }; });
}

function _onClick(e) {
  const btn = e.target.closest('[data-act]');
  if (!btn || !_role) return;
  const act = btn.dataset.act;
  if (act === 'lead-walk') { _walk(btn); return; }
  if (act === 'strip-review') { openProject(_role.project_id, 'review'); return; }
  if (act === 'strip-note') { window.libraryModule?.openPage?.(btn.dataset.path); return; }
  if (act === 'strip-project') openProject(_role.project_id, 'overview');
  else if (act === 'strip-step') openProject(_role.project_id, 'plan', { step: Number(btn.dataset.step) || 0 });
  else if (act === 'strip-lead' && _role.lead_chat) window.sessionModule?.selectSession?.(_role.lead_chat);
}

async function _walk(btn) {
  const pid = _role?.project_id;
  if (!pid) return;
  const el = document.getElementById(STRIP_ID);
  try {
    await W.onWalkAct('lead-walk', btn, { root: el,
      post: (path, body) => apiJson(`/api/projects/${encodeURIComponent(pid)}/review${path}`, { method: 'POST', body }) });
  } catch (err) {
    try { uiModule.showToast(err?.message || 'Not sent', { kind: 'error' }); } catch (_) { /* no toast host */ }
  }
  syncStrip();
}

window.addEventListener('outis:chat-switched', (e) => { _reportOpen = false; _closeChoice('stop'); syncStrip({ sid: e?.detail?.to || _currentSid() }); });
window.addEventListener('outis:chat-busy-change', (e) => { if (!e?.detail?.active && _sid && !liveConnected()) setTimeout(() => syncStrip(), 1500); });
document.addEventListener('visibilitychange', () => { if (!document.hidden && _sid && !liveCovered()) syncStrip(); });

window.projectStrip = { syncStrip, sendGuard };
export default { syncStrip, sendGuard };
