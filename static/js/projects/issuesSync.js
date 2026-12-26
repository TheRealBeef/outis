import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { relTime } from '../ui/widgets/relTime.js';

const API = '/api/projects';

function _url(pid, rest = '') { return `${API}/${encodeURIComponent(pid)}/code/issues${rest}`; }

function _counts(c) {
  if (!c) return '';
  const parts = [];
  if (c.tasks_made) parts.push(`${c.tasks_made} new task${c.tasks_made === 1 ? '' : 's'}`);
  if (c.issues_made) parts.push(`${c.issues_made} new issue${c.issues_made === 1 ? '' : 's'}`);
  const changed = (c.tasks_changed || 0) + (c.issues_changed || 0);
  if (changed) parts.push(`${changed} changed`);
  if (c.conflicts) parts.push(`${c.conflicts} changed on both sides`);
  return parts.join(', ');
}

function _draw(el, ctx, st) {
  if (!st.enabled) { el.innerHTML = ''; return; }
  const when = st.last_sync ? `Last sync ${esc(relTime(st.last_sync))}` : 'Not synced yet';
  const last = _counts(st.last_counts);
  const err = st.last_error
    ? `<span class="project-muted project-status-warn" title="${esc(st.last_error)}">${esc(st.last_error)}${st.failures > 1 ? ` (${st.failures} in a row)` : ''}</span>` : '';
  el.innerHTML = `
    <div class="project-repo-setup">
      <span class="project-muted">${when} · ${st.linked} linked${last ? ` · ${esc(last)}` : ''}</span>
      ${err}
      ${ctx.writable ? `<button type="button" class="memory-toolbar-btn" data-act="issues-sync"${st.running ? ' disabled' : ''}>${icon('refresh-cw', { size: 12 })}<span>Sync now</span></button>` : ''}
    </div>`;
  el.querySelector('[data-act="issues-sync"]')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const out = await apiJson(_url(ctx.pid, '/sync'), { method: 'POST' });
      if (out?.result && out.result.ok === false && out.result.error) uiModule.showToast(out.result.error);
      if (el.isConnected) _draw(el, ctx, out);
    } catch (err) { uiModule.showError(errorText(err)); btn.disabled = false; }
  });
}

/** Mount the sync line into `el` (the Code section's issues slot). `ctx`: {pid, writable}. */
export function mountIssuesSync(el, ctx) {
  if (!el || !ctx?.pid) return;
  apiJson(_url(ctx.pid)).then(st => { if (el.isConnected) _draw(el, ctx, st); })
    .catch(e => { if (el.isConnected) el.innerHTML = `<p class="project-muted">${esc(errorText(e))}</p>`; });
}
