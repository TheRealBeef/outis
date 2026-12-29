// Project strip under the chat header (project chats only): the project, and in the chat of a review or Restructure
// run its state and main action, and the walk (progress, Back / Skip / Next, fixes waiting on other pages), so the
// review can be run from its chat. Server: GET /api/projects/{pid}/review/run. Server text set escaped.

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { openProject, projectOfChat, projectIcon } from './index.js';
import { hasRun } from './reviewStart.js';
import { STRUCTURE_KIND } from './restructure.js';
import { pressing } from './questions.js';
import { want as liveWant, onPing, connected as liveConnected, covered as liveCovered, debounce, FALLBACK_MS } from './live.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import Storage from '../ui/boot/storage.js';
import { apiJson } from '../ui/boot/http.js';
import * as RC from './runControl.js';
import * as W from './reviewWalk.js';

const STRIP_ID = 'project-strip';
const FOLD_KEY = 'outis-strip-overview-open-v1';
const CHEVRON = icon('chevron-right', { size: 10 });

let _sid = '';
let _project = null;
let _run = null;  // the run of this chat
let _seq = 0;
let _timer = null;

const _url = (tail) => `/api/projects/${encodeURIComponent(_project.id)}/review${tail}`;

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
  bar.after(el);
  return el;
}

function _clear() {
  _project = null;
  _run = null;
  const el = document.getElementById(STRIP_ID);
  if (el) { el.hidden = true; el.innerHTML = ''; }
  clearTimeout(_timer);
  liveWant('project-strip', false);
}

/** Without the live stream, a run is read again now and then. */
function _rearm() {
  clearTimeout(_timer);
  if (_run?.status === 'active') _timer = setTimeout(() => { if (!document.hidden && !liveConnected()) syncStrip(); else _rearm(); }, FALLBACK_MS);
}

const _pinged = debounce(() => { if (_sid) syncStrip(); }, 300);
onPing((ping) => { if (_project && (!ping.project_id || ping.project_id === _project.id)) _pinged(); });

/** Draw the strip for the open chat; only a review or Restructure project makes a request. */
export async function syncStrip({ sid = _currentSid() } = {}) {
  const project = sid ? projectOfChat(sid) : null;
  const seq = ++_seq;
  if (sid !== _sid || project?.id !== _project?.id) _run = null;
  _sid = sid;
  if (!project) { _clear(); return; }
  _project = project;
  if (hasRun(project.kind)) {
    let view = null;
    try { view = await apiJson(_url('/run')); } catch (_) { /* the project row alone */ }
    if (seq !== _seq) return;
    _got(view);
  } else _got(null);
  liveWant('project-strip', true);
  _rearm();
}

function _got(view) {
  _run = view?.run?.session_id === _sid ? view.run : null;
  _render();
}

function _render() {
  const el = _host();
  if (!el || !_project || (pressing() && el.contains(document.activeElement))) return;
  const parts = [`<button type="button" class="project-strip-link" data-act="project" title="Open the project overview">${projectIcon('project', 12)}<span>${_esc(_project.name)}</span></button>`];
  if (_run) {
    parts.push(`<span class="project-strip-sep">${CHEVRON}</span>`, `<span class="project-strip-role">${_run.project_kind === STRUCTURE_KIND ? 'Restructure' : 'Review'}</span>`,
      RC.badgeHtml(_run.control), RC.actionHtml(_run, { small: true }));
    if (_run.control.can_stop) {
      parts.push(`<details class="run-menu"><summary class="todo-icon-btn" title="More" aria-label="More">${icon('ellipsis', { size: 12 })}</summary><div class="run-menu-list">${RC.stopHtml(_run.control)}</div></details>`);
    }
  }
  const html = `<div class="project-strip-row">${parts.join('')}</div>${_walkHtml()}`;
  if (el._html !== html) {
    const menu = !!el.querySelector('.run-menu[open]');
    el._html = html;
    el.innerHTML = html;
    if (menu) el.querySelector('.run-menu')?.setAttribute('open', '');
    el.querySelector('.project-strip-overview')?.addEventListener('toggle', (e) => Storage.setBool(FOLD_KEY, e.target.open));
  }
  el.hidden = false;
}

function _buttonsHtml(w) {
  const n = _esc(W.nounOf(w));
  const b = (go, label, title, primary = false) => `<button type="button" class="memory-toolbar-btn${primary ? ' project-primary' : ''}" data-act="walk" data-go="${go}" title="${title}">${label}</button>`;
  if (!w.started) return `<div class="rw-buttons">${b('start', 'Start the walk', `Go through each ${n} with the agent`, true)}</div>`;
  if (w.done) return '';
  return `<div class="rw-buttons">${b('back', 'Back', `The previous ${n}`)}${b('skip', 'Skip', `Leave this ${n} unchecked and go on`)}${b('next', 'Next', `This ${n} is right: checked, go on`, true)}</div>`;
}

/** The walk of a review at work; ''. */
function _walkHtml() {
  if (!_run?.review_slice || _run.status !== 'active' || _run.phase !== 'working') return '';
  const w = _run.review_walk || { started: false };
  const rows = [];
  if (W.hasWalk(_run)) rows.push(W.progressHtml(w, _esc));
  const cur = w.current && !w.done ? w.current : null;
  if (cur) {
    const label = cur.label || cur.item?.label || String(cur.path || '').replace(/^.*\//, '').replace(/\.md$/i, '');
    const path = cur.item ? cur.item.page : cur.path;
    rows.push(`<div class="project-strip-ov-line"><span class="project-muted">Now</span>${path ? `<button type="button" class="project-strip-link" data-act="note" data-path="${_esc(path)}" title="Open in the wiki"><span>${_esc(label)}</span></button>` : `<span>${_esc(label)}</span>`}</div>`);
  }
  rows.push(_buttonsHtml(w));
  const fixes = (w.ripples || []).length;
  if (fixes) rows.push(`<div class="project-strip-ov-line"><span>${_esc(`${fixes} fix${fixes === 1 ? '' : 'es'} to check on other ${W.pluralOf(w)}`)}</span></div>`);
  const open = Storage.get(FOLD_KEY) !== '0';
  return `<details class="project-strip-card project-strip-overview"${open ? ' open' : ''}>
    <summary><span class="project-muted">Review</span> <span class="project-strip-ov-head">${_esc(w.started ? W.progressText(w) : `Walk through the ${W.pluralOf(w)}`)}</span></summary>
    <div class="project-strip-ov-body">${rows.join('')}<div class="project-strip-ov-line">
      <button type="button" class="project-strip-link" data-act="review">${icon('external-link', { size: 11 })}<span>Review tab</span></button></div></div></details>`;
}

let _choice = null;

function _closeChoice(value) {
  if (!_choice) return;
  const { el, resolve } = _choice;
  _choice = null;
  el.remove();
  resolve(value);
}

function _setText(text) {
  const box = document.getElementById('message');
  if (!box) return;
  box.value = text;
  box.dispatchEvent(new Event('input', { bubbles: true }));
}

/** Typing in the chat of an ended run: restart it with the message, or send as usual. Resolves 'send' (go on with the
 * normal send) or 'stop' (handled here / cancelled). */
export function sendGuard(sid, text) {
  const pid = _project?.id;
  if (_run?.control?.state !== 'ended' || sid !== _sid) return Promise.resolve('send');
  _closeChoice('stop');
  const box = document.getElementById('message');
  const form = box?.closest('.chat-input-top') || box?.parentElement;
  if (!form) return Promise.resolve('send');
  const el = document.createElement('div');
  el.className = 'run-send-choice';
  el.setAttribute('role', 'group');
  el.setAttribute('aria-label', 'Send to an ended run');
  el.innerHTML = `<span class="project-muted">This run has ended. Your message:</span>
    <button type="button" class="memory-toolbar-btn project-primary" data-choice="restart">Restart the run and send</button>
    <button type="button" class="memory-toolbar-btn" data-choice="plain">Send as a plain message</button>
    <button type="button" class="todo-icon-btn" data-choice="cancel" title="Keep editing" aria-label="Keep editing">${icon('x', { size: 11 })}</button>
    <span class="project-edit-error" role="alert" hidden></span>`;
  form.before(el);
  // the composer keeps what was typed until a choice went through
  const keep = () => { if (box && !box.value.trim() && text) _setText(text); };
  el.addEventListener('click', async (e) => {
    const b = e.target.closest('[data-choice]');
    if (!b) return;
    const c = b.dataset.choice;
    if (c === 'cancel') { keep(); _closeChoice('stop'); return; }
    if (c === 'plain') { _closeChoice('send'); return; }
    b.disabled = true;
    try {
      await RC.post(pid, 'restart', { message: text });
      uiModule.showToast('Restarted: the agent picks up your message');
      _setText('');
      _closeChoice('stop');
      try { await window.sessionModule?.selectSession?.(sid); } catch (_) { /* reload later */ }
      syncStrip();
    } catch (err) {
      b.disabled = false;
      keep();
      const out = el.querySelector('.project-edit-error');
      out.hidden = false;
      out.textContent = err?.message || 'Not sent.';
    }
  });
  el.querySelector('[data-choice="restart"]').focus({ preventScroll: true });
  return new Promise((resolve) => { _choice = { el, resolve }; });
}

async function _onClick(e) {
  const pid = _project?.id;
  if (!pid || await RC.onClick(e, e.currentTarget, { pid, onView: _got, openTab: (tab) => openProject(pid, tab) })) return;
  const btn = e.target.closest('[data-act]');
  if (!btn) return;
  const act = btn.dataset.act;
  if (act === 'project') openProject(pid, 'overview');
  else if (act === 'review') openProject(pid, 'review');
  else if (act === 'note') window.libraryModule?.openPage?.(btn.dataset.path);
  else if (act === 'walk') {
    try {
      _got(await W.onWalkAct('walk', btn, { root: document.getElementById(STRIP_ID),
        post: (path, body) => apiJson(_url(path), { method: 'POST', body }) }));
    } catch (err) { uiModule.showError(err?.message || 'Not sent'); }
  }
}

window.addEventListener('outis:chat-switched', (e) => { _closeChoice('stop'); syncStrip({ sid: e?.detail?.to || _currentSid() }); });
window.addEventListener('outis:chat-busy-change', (e) => { if (!e?.detail?.active && _sid && !liveConnected()) setTimeout(() => syncStrip(), 1500); });
document.addEventListener('visibilitychange', () => { if (!document.hidden && _sid && !liveCovered()) syncStrip(); });

window.projectStrip = { syncStrip, sendGuard };
export default { syncStrip, sendGuard };
