import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { emptyHtml, errorText } from '../ui/widgets/panelStates.js';
import * as api from './api.js';
import { relTime, utcDate } from './util.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';

const LINES_SHOWN = 6;

export async function undoRun(id) {
  const out = await api.undoTaskRun(id);
  window.dispatchEvent(new CustomEvent('outis:todos-changed'));
  return out;
}

/** Toast text for an undo result. */
export function undoText(out) {
  const skipped = (out && out.skipped) || [];
  const n = (out && out.undone) || 0;
  let text = `Undid ${n} task change${n === 1 ? '' : 's'}`;
  if (skipped.length) {
    text += `; kept ${skipped.length} changed since: ${skipped.slice(0, 3).map(t => `"${t}"`).join(', ')}`
      + (skipped.length > 3 ? '…' : '');
  }
  return text + '.';
}

function _summary(r) {
  const names = { created: 'added', updated: 'changed', deleted: 'deleted' };
  return Object.entries(r.counts || {}).map(([k, n]) => `${n} ${names[k] || k}`).join(', ');
}

function _status(r) {
  if (r.undone_at) {
    const kept = (r.skipped || []).length;
    return `Undone ${relTime(r.undone_at)}` + (kept ? `; ${kept} kept (changed since)` : '');
  }
  const bits = [];
  if (r.stopped) bits.push(`stopped part-way (${r.stopped} planned)`);
  if (r.outside_content) bits.push('from outside content');
  return bits.join(' · ');
}

function _row(r) {
  const row = document.createElement('div');
  row.className = 'todo-run';
  row.dataset.run = r.id;
  const head = document.createElement('div');
  head.className = 'todo-run-head';
  const title = document.createElement('span');
  title.className = 'todo-run-title';
  title.textContent = `${r.label || 'Background job'} · ${_summary(r)}`;
  const when = document.createElement('span');
  when.className = 'todo-run-meta';
  when.textContent = relTime(r.created_at);
  when.title = r.created_at ? fmtDateTime(utcDate(r.created_at)) : '';
  head.append(title, when);
  row.appendChild(head);
  const list = document.createElement('ul');
  list.className = 'todo-run-lines';
  for (const line of (r.lines || []).slice(0, LINES_SHOWN)) {
    const li = document.createElement('li');
    li.textContent = line;
    list.appendChild(li);
  }
  if ((r.lines || []).length > LINES_SHOWN) {
    const li = document.createElement('li');
    li.textContent = `and ${r.lines.length - LINES_SHOWN} more`;
    list.appendChild(li);
  }
  row.appendChild(list);
  const foot = document.createElement('div');
  foot.className = 'todo-run-head';
  const status = document.createElement('span');
  status.className = 'todo-run-meta';
  status.textContent = _status(r);
  foot.appendChild(status);
  if (!r.undone_at) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'memory-toolbar-btn todo-run-undo';
    btn.textContent = 'Undo';
    btn.title = 'Undo every task change of this run (items changed since are kept)';
    btn.addEventListener('click', async () => {
      btn.disabled = true;
      try {
        const out = await undoRun(r.id);
        uiModule.showToast(undoText(out));
        row.replaceWith(_row(out));
      } catch (e) {
        btn.disabled = false;
        uiModule.showError(errorText(e, 'Could not undo the task changes'));
      }
    });
    foot.appendChild(btn);
  }
  row.appendChild(foot);
  return row;
}

export async function openRecentChanges() {
  const body = document.createElement('div');
  body.className = 'todo-runs';
  const dlg = uiModule.styledDialog({
    id: 'task-runs', title: 'Recent task changes', body,
    buttons: [{ id: 'task-runs-close', label: 'Close', value: null, kind: 'primary' }],
    dismissValue: null, focus: '#task-runs-close',
  });
  const lead = document.createElement('p');
  lead.className = 'todo-run-meta';
  lead.textContent = 'Task changes made by background jobs (email, Lookout, research, automations). Undo reverts a whole run.';
  body.appendChild(lead);
  try {
    const runs = await api.taskRuns();
    if (!runs.length) body.insertAdjacentHTML('beforeend', emptyHtml({ text: 'No background task changes yet.' }));
    for (const r of runs) body.appendChild(_row(r));
  } catch (e) {
    uiModule.showError(errorText(e, 'Could not load the recent task changes'));
    dlg.close(null);
  }
  return dlg.done;
}
