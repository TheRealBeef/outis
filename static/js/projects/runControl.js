// The state of a review or Restructure run (server `control`, src/projects/guided.py): badge, one main action (Pause /
// Continue / Start / Answer / Restart) and Stop run behind a confirm. Same on the run's card, the Review tab and the
// strip of its chat. Server text set escaped.

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { badgeHtml as statusBadgeHtml } from '../ui/widgets/statusChip.js';

const ACTION_ICON = { pause: 'pause', resume: 'play', start: 'play', answer: 'message-square', restart: 'refresh-cw' };
const SAID = {
  pause: 'Paused: nothing new starts until Continue', resume: 'The run goes on where it paused',
  start: 'Started: the agent works through the plan', stop: 'Run stopped: Restart starts it again',
  restart: 'Restarted: the agent picks up where the run ended',
};

export const post = (pid, action, body = {}) => apiJson(`/api/projects/${encodeURIComponent(pid)}/review/run/${action}`, { method: 'POST', body });

/** Badge: the state label (+ detail as its title, `detail`: beside it too). */
export function badgeHtml(ctl, { detail = false } = {}) {
  if (!ctl?.state) return '';
  return statusBadgeHtml(ctl, { dot: false, title: ctl.detail || '' })
    + (detail && ctl.detail ? `<span class="project-muted run-detail">${_esc(ctl.detail)}</span>` : '');
}

/** The main action ('' when none, read-only, or a Start that is held). */
export function actionHtml(run, { writable = true, small = false } = {}) {
  const a = run?.control?.action;
  if (!a?.kind || !writable || (a.kind === 'start' && !run.start?.ready)) return '';
  return `<button type="button" class="memory-toolbar-btn project-primary run-action" data-act="run-${_esc(a.kind)}"${a.question ? ` data-question="${_esc(a.question)}"` : ''}${a.tab ? ` data-tab="${_esc(a.tab)}"` : ''}>${icon(ACTION_ICON[a.kind] || 'play', { size: small ? 10 : 11 })}<span>${_esc(a.label)}</span></button>`;
}

export function stopHtml(ctl, { writable = true } = {}) {
  if (!writable || !ctl?.can_stop) return '';
  return `<button type="button" class="memory-toolbar-btn run-stop" data-act="run-stop" title="End the run: its chat and helpers stop; what they did stays">${icon('x', { size: 11 })}<span>Stop run</span></button>`;
}

/** Badge + action + Stop run in one block. */
export function controlHtml(run, { writable = true, stop = true } = {}) {
  const ctl = run?.control;
  if (!ctl?.state) return '';
  return `<div class="run-control" data-state="${_esc(ctl.state)}">${badgeHtml(ctl, { detail: true })}${actionHtml(run, { writable })}${stop ? stopHtml(ctl, { writable }) : ''}</div>`;
}

const CONFIRM = {
  stop: ['Stop this run? Its chat and helpers stop; what they did stays, and Restart goes on where it ended.', { title: 'Stop run', confirmText: 'Stop run', danger: true }],
  restart: ['Restart this run? The same goal and plan go on where they ended.', { title: 'Restart the run', confirmText: 'Restart' }],
};

/** Click handling for these buttons. `opts`: {pid, onView(view), toast(text), openTab(tab, question)}. True when the
 * click was one of them. */
export async function onClick(e, root, { pid, onView, toast, openTab } = {}) {
  const btn = e.target.closest?.('[data-act^="run-"]');
  if (!btn || !root.contains(btn) || !pid) return false;
  e.preventDefault();
  e.stopPropagation();
  const act = btn.dataset.act.slice(4);
  if (act === 'answer') { openTab?.(btn.dataset.tab || 'work', btn.dataset.question || ''); return true; }
  if (CONFIRM[act] && !(await uiModule.styledConfirm(...CONFIRM[act]))) return true;
  btn.disabled = true;
  try {
    const view = await post(pid, act);
    (toast || uiModule.showToast)(SAID[act]);
    onView?.(view);
  } catch (err) {
    uiModule.showError(errorText(err, 'Not done.'));
  } finally { if (btn.isConnected) btn.disabled = false; }
  return true;
}
