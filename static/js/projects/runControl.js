// The one project run state (server `control`, src/agent/lead/control.py): badge, ONE primary action (Pause /
// Resume / Reset & resume / Start / Answer / Hand off again), Restart beside an ended run's action, and Stop run
// behind a confirm. Same on the Overview head, lead-chat strip, Goal dock tab and Needs you. Server text set
// escaped.

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { badgeHtml as statusBadgeHtml } from '../ui/widgets/statusChip.js';

const ACTION_ICON = { pause: 'pause', resume: 'play', reset: 'refresh-cw', start: 'play', answer: 'message-square', hand_off: 'archive-restore', restart: 'refresh-cw' };
const LIMIT_NAMES = [['hours', 'Max hours'], ['turns', 'Max turns'], ['chats', 'Max chats']];

const _api = (pid, rid, path, body) => apiJson(`/api/projects/${encodeURIComponent(pid)}/lead/${encodeURIComponent(rid)}${path}`,
  body === undefined ? { method: 'POST', body: {} } : { method: 'POST', body });

/** Badge: the state label (+ detail as its title). */
export function badgeHtml(ctl, { detail = false } = {}) {
  if (!ctl?.state) return '';
  return statusBadgeHtml(ctl, { dot: false, title: ctl.detail || '' })
    + (detail && ctl.detail ? `<span class="project-muted run-detail">${_esc(ctl.detail)}</span>` : '');
}

/** The lead's own wait: "Waiting for you: <note>" ('' when it isn't waiting). */
export function waitHtml(wait) {
  if (!wait) return '';
  return `<span class="project-muted run-wait">${_esc(wait.note ? `Waiting for you: ${wait.note}` : 'Waiting for you')}</span>`;
}

/** The one primary action ('' when none or read-only). */
export function actionHtml(ctl, { writable = true, small = false } = {}) {
  const a = ctl?.action;
  if (!a?.kind || (!writable && a.kind !== 'answer')) return '';
  return `<button type="button" class="memory-toolbar-btn project-primary run-action" data-act="run-${_esc(a.kind)}"${a.question ? ` data-question="${_esc(a.question)}"` : ''}${a.tab ? ` data-tab="${_esc(a.tab)}"` : ''}${ctl.reason === 'lead' ? ' data-wait="1"' : ''}>${icon(ACTION_ICON[a.kind] || 'play', { size: small ? 10 : 11 })}<span>${_esc(a.label)}</span></button>`;
}

/** Secondary actions beside the primary one (an ended run's Restart). */
export function secondaryHtml(ctl, { writable = true } = {}) {
  if (!writable) return '';
  const go = ctl?.reason === 'lead' && ctl.action?.kind === 'answer'
    ? `<button type="button" class="memory-toolbar-btn run-secondary" data-act="run-resume" data-wait="1" title="End the wait without an answer: the lead goes on">${icon('play', { size: 11 })}<span>Resume</span></button>` : '';
  return go + (ctl?.secondary || []).filter(a => a?.kind).map(a => `<button type="button" class="memory-toolbar-btn run-secondary" data-act="run-${_esc(a.kind)}" title="${a.kind === 'restart' ? 'Reopen this run: same goal, brief and plan; counts start afresh; workers its end stopped queue again' : ''}">${icon(ACTION_ICON[a.kind] || 'play', { size: 11 })}<span>${_esc(a.label)}</span></button>`).join('');
}

/** Prefill of Reset & resume's optional limits: the reached limit as it is (counts reset), others as they are. */
export function raisedLimits(ctl, limits = {}, caps = {}) {
  const out = { ...limits };
  const l = ctl?.limit;
  if (l?.which && !out[l.which]) out[l.which] = caps[l.which] ? Math.min(caps[l.which], l.limit) : l.limit;
  return out;
}

/** Inline form of Reset & resume (hidden until the action is pressed): counts reset, limits optionally raised. */
export function raiseFormHtml(ctl, limits = {}, caps = {}) {
  if (ctl?.action?.kind !== 'reset') return '';
  const v = raisedLimits(ctl, limits, caps);
  const field = ([n, label]) => `<label class="project-field-label">${label} <input type="number" min="1" class="styled-prompt-input" name="${n}" value="${_esc(v[n] ?? '')}"${caps[n] ? ` max="${_esc(caps[n])}"` : ''}${ctl.limit?.which === n ? ' data-reached="1"' : ''}></label>`;
  const l = ctl.limit || {};
  return `<form class="project-main-edit run-raise" hidden>
    <p class="project-muted">Reached: ${_esc(l.which || '')} ${_esc(l.used ?? '')} of ${_esc(l.limit ?? '')}. Reset &amp; resume counts hours worked, turns and chats afresh from now and the run goes on where it paused; raise a limit too if it was too low.</p>
    <div class="lead-limits" role="group" aria-label="Limits">${LIMIT_NAMES.map(field).join('')}</div>
    <div class="project-edit-error" role="alert" hidden></div>
    <div class="project-actions"><button type="submit" class="memory-toolbar-btn project-primary" data-act="run-reset-send">Reset &amp; resume</button>
      <button type="button" class="memory-toolbar-btn" data-act="run-raise-cancel">Cancel</button></div></form>`;
}

/** Stop run (in a menu / secondary spot; confirm first). */
export function stopHtml(ctl, { writable = true } = {}) {
  if (!writable || !ctl?.can_stop) return '';
  return `<button type="button" class="memory-toolbar-btn run-stop" data-act="run-stop" title="End the run: the lead and its workers stop; what they did stays">${icon('x', { size: 11 })}<span>Stop run</span></button>`;
}

/** Badge + action + raise form + Stop run in one block. */
export function controlHtml(ctl, { writable = true, limits = {}, caps = {}, stop = true, detail = true, run = '' } = {}) {
  if (!ctl?.state) return '';
  return `<div class="run-control" data-state="${_esc(ctl.state)}"${run ? ` data-run="${_esc(run)}"` : ''}>${badgeHtml(ctl, { detail })}${actionHtml(ctl, { writable })}${secondaryHtml(ctl, { writable })}${stop ? stopHtml(ctl, { writable }) : ''}</div>`
    + (writable ? raiseFormHtml(ctl, limits, caps) : '');
}

function _limitsOf(form) {
  const out = {};
  for (const [n] of LIMIT_NAMES) {
    const v = Number(form.querySelector(`[name="${n}"]`)?.value);
    if (v > 0) out[n] = v;
  }
  return out;
}

export async function confirmStop() {
  return uiModule.styledConfirm('Stop this run? Its lead and workers stop; what they did stays and the project goes on. Hand off starts a new run.',
    { title: 'Stop run', confirmText: 'Stop run', danger: true });
}

/**
 * Click handling for a block drawn by controlHtml. `opts`: {pid, rid (the run), onView(view), toast(text),
 * openOverview(tab, question)}. A block's `data-run` wins over `rid`. Returns true when the click was a run-control one.
 */
export async function onClick(e, root, { pid, rid, onView, toast, openOverview } = {}) {
  const btn = e.target.closest?.('[data-act^="run-"]');
  if (!btn || !root.contains(btn) || !pid) return false;
  const run = btn.closest('[data-run]')?.dataset.run || rid;
  e.preventDefault();
  e.stopPropagation();
  const act = btn.dataset.act;
  const say = (t) => { try { (toast || uiModule.showToast)(t); } catch (_) { /* no toast host */ } };
  const form = root.querySelector('.run-raise');
  if (act === 'run-reset') {
    if (form) { form.hidden = !form.hidden; if (!form.hidden) form.querySelector('[data-reached]')?.focus(); }
    return true;
  }
  if (act === 'run-restart' && !(await uiModule.styledConfirm('Restart this run? The same goal, brief and plan go on; hours, turns and chats count afresh; workers its end stopped are queued again.',
    { title: 'Restart the run', confirmText: 'Restart' }))) return true;
  if (act === 'run-raise-cancel') { if (form) form.hidden = true; onView?.(null); return true; }
  if (act === 'run-answer' || act === 'run-hand_off') { openOverview?.(btn.dataset.tab || 'overview', btn.dataset.question || ''); return true; }
  if (act === 'run-stop' && !(await confirmStop())) return true;
  if (!run) return true;
  btn.disabled = true;
  try {
    let v;
    if (act === 'run-pause') { v = await _api(pid, run, '/pause'); say('Paused: nothing new starts until Resume'); }
    else if (act === 'run-resume') { v = await _api(pid, run, '/resume'); say(btn.dataset.wait ? 'Resumed: the lead goes on' : 'Resumed: the run goes on where it paused'); }
    else if (act === 'run-start') { v = await _api(pid, run, '/start'); say('Started: the lead plans the work'); }
    else if (act === 'run-stop') { v = await _api(pid, run, '/stop'); say('Run stopped: Hand off or Restart starts it again'); }
    else if (act === 'run-restart') { v = await _api(pid, run, '/restart'); say('Restarted: the lead picks up where the run ended'); }
    else if (act === 'run-reset-send') {
      const box = form?.querySelector('.project-edit-error');
      try { v = await _api(pid, run, '/resume', { reset: true, limits: _limitsOf(form) }); }
      catch (err) { if (box) { box.hidden = false; box.textContent = errorText(err, 'Not resumed.'); } return true; }
      if (form) form.hidden = true;
      say('Counts reset: the run goes on where it paused');
    }
    if (v) onView?.(v);
  } catch (err) {
    try { uiModule.showError(errorText(err, 'Not done.')); } catch (_) { /* no toast host */ }
  } finally { if (btn.isConnected) btn.disabled = false; }
  return true;
}

document.addEventListener('submit', (e) => {
  const f = e.target.closest?.('.run-raise');
  if (!f) return;
  e.preventDefault();
  f.querySelector('[data-act="run-reset-send"]')?.click();
});

/**
 * Typing in a lead chat whose run is paused / ended: what to offer before sending (null = send as usual).
 * options: [[key, label], ...], the first one primary. Keys: resume | reset | plain | restart | hand_off.
 */
export function offerFor(ctl) {
  if (ctl?.state === 'paused') {
    return { kind: 'paused', text: `The project run is paused (${ctl.label}). Your message:`,
      options: [ctl.action?.kind === 'reset' ? ['reset', 'Reset & resume, then send'] : ['resume', 'Resume the run and send'],
        ['plain', 'Send as a plain message (it waits until Resume)']] };
  }
  if (ctl?.state === 'ended') {
    const restart = (ctl.secondary || []).some(a => a?.kind === 'restart') ? [['restart', 'Restart the run and send']] : [];
    return { kind: 'ended', text: `This project run has ended (${ctl.label}). Your message:`,
      options: [...restart, ['hand_off', 'Hand off again (your message is the new goal)'], ['plain', 'Send as a plain message']] };
  }
  return null;
}

export default { waitHtml, badgeHtml, actionHtml, secondaryHtml, raiseFormHtml, stopHtml, controlHtml, onClick, offerFor, raisedLimits, confirmStop };
