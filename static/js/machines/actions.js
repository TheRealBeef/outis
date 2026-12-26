// Run actions stored in a PC's guard file (scripts/machines/outis-cc-guard `run` / `stop-run`). MACHINES2
// interface: actionButton({machine, action, mode, running}) -> HTMLElement "Run <action>" (asks first); capture
// actions show exit code + last output in a dialog, tmux actions show the attach line and a Stop button while
// running. Admin only (the routes refuse agents and tokens).

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';
import { errorText } from '../ui/widgets/panelStates.js';

function _url(machine, action, verb) {
  return `/api/machines/${encodeURIComponent(machine)}/actions/${encodeURIComponent(action)}/${verb}`;
}

function _showOutput(machine, r) {
  const pre = el('pre', { class: 'project-file-preview machine-action-output', 'data-action-output': r.action },
    (r.output_cut ? '[earlier output cut]\n' : '') + (r.output || '(no output)'));
  const head = el('p', { class: 'admin-toggle-sub' },
    `${r.action} on ${machine}: ${r.timed_out ? 'stopped after its time limit' : `exit ${r.exit_code}`} · ${r.seconds} s`);
  uiModule.styledDialog({ title: `Ran ${r.action}`, body: [head, pre], closeButton: true,
    buttons: [{ label: 'Close', value: null, kind: 'primary' }] });
}

export function actionButton({ machine, action, mode = 'capture', running = false } = {}) {
  const node = el('span', { class: 'cc-session machine-action', 'data-action-machine': machine, 'data-action': action });
  const dot = mode === 'tmux' ? el('span', { class: 'project-worker-dot', 'aria-hidden': 'true' }) : null;
  const run = btn(`Run ${action}`, 'admin-btn-sm', null, { title: `Run the commands stored as ${action} on ${machine}${mode === 'tmux' ? ' (in tmux)' : ''}` });
  const stop = mode === 'tmux' ? btn('Stop', 'admin-btn-sm', null, { title: `Stop tmux session outis-run-${action} on ${machine}` }) : null;
  const label = mode === 'tmux' ? el('span', { class: 'cc-session-label' }, action) : null;
  node.append(...[dot, label, run, stop].filter(Boolean));

  function show(on) {
    if (!dot) return;
    dot.dataset.state = on ? 'running' : 'stopped';
    run.hidden = on;
    stop.hidden = !on;
    label.hidden = !on;
    node.title = on ? `Running on ${machine}: tmux attach -t outis-run-${action}` : '';
  }
  show(!!running);

  run.addEventListener('click', async () => {
    const ok = await uiModule.styledConfirm(`Run ${action} on ${machine}? It runs the commands stored for it in that machine's guard file.`,
      { title: 'Run action', confirmText: 'Run' });
    if (!ok) return;
    run.disabled = true;
    const old = run.textContent;
    if (mode !== 'tmux') run.textContent = 'Running…';
    try {
      const r = await apiJson(_url(machine, action, 'run'), { method: 'POST', body: {}, fallback: 'Not run' });
      if (r.mode === 'tmux') {
        show(true);
        uiModule.showToast(r.already ? `${action} is already running on ${machine}` : `Started on ${machine}: ${r.attach}`);
      } else _showOutput(machine, r);
    } catch (e) {
      uiModule.showToast(errorText(e, 'Not run'), { kind: 'error' });
    } finally {
      run.disabled = false;
      run.textContent = old;
    }
  });
  stop?.addEventListener('click', async () => {
    const ok = await uiModule.styledConfirm(`Stop ${action} on ${machine}?`, { title: 'Stop action', confirmText: 'Stop', danger: true });
    if (!ok) return;
    stop.disabled = true;
    try {
      await apiJson(_url(machine, action, 'stop'), { method: 'POST', body: {}, fallback: 'Not stopped' });
      show(false);
    } catch (e) {
      uiModule.showToast(errorText(e, 'Not stopped'), { kind: 'error' });
    } finally {
      stop.disabled = false;
    }
  });
  return node;
}
