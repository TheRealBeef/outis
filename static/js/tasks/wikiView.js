import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { emptyState, renderError, errorText } from '../ui/widgets/panelStates.js';
import { bindMenuDismiss, dismissOrRemove } from '../ui/window/escMenuStack.js';
import { placeNear } from '../ui/widgets/placement.js';
import { portalZ } from '../entities/chips.js';
import { dateField } from '../ui/widgets/dateField.js';
import { request, wikiTodos, wikiTodoAct } from './api.js';
import { esc, icon, dueChip } from './util.js';

let _seq = 0;

/** Open the wiki page at `path` (Library). */
export function openWikiPage(path) {
  try { window.libraryModule?.openPage?.(path); } catch (_) { /* Library not ready */ }
}

function _undoRun(runId, refresh) {
  return async () => {
    try {
      await request('', { method: 'POST', body: { run_id: runId }, base: `${window.location.origin}/api/bulk-tidy/undo`, fallback: 'Undo failed' });
      uiModule.showToast('Undone');
    } catch (e) { uiModule.showToast(errorText(e, 'Undo failed')); }
    refresh();
  };
}

async function _act(action, body, okText, refresh) {
  try {
    const out = await wikiTodoAct(action, body);
    uiModule.undoToastFor(out.text || okText, out.undo ? _undoRun(out.undo, refresh) : null);
    return true;
  } catch (e) {
    uiModule.showToast(errorText(e, 'Not changed'), 3000);
    return false;
  }
}

function _rowHtml(r, today) {
  const day = r.due || r.scheduled;
  const chip = day ? dueChip({ day, all_day: true, status: 'open' }, today) : null;
  const meta = [];
  if (chip) {
    meta.push(`<span class="todo-due${chip.overdue ? ' overdue' : ''}${chip.today ? ' today' : ''}" title="${r.due ? 'Due' : 'Scheduled'}">${esc(chip.label)}</span>`);
  }
  if (r.task) {
    meta.push(`<button type="button" class="todo-wiki-badge" data-act="open-task" data-task="${esc(r.task.id)}" title="Scheduled as a task; ticking either side ticks the other">${icon('tasks', 11)}<span>Task</span></button>`);
  }
  return `<div class="todo-row todo-wiki-row" data-handle="${esc(r.handle)}" role="listitem" style="--todo-depth:${Math.min(r.depth || 0, 3)}">
    <button type="button" class="todo-check" role="checkbox" aria-checked="false" data-act="wiki-tick" aria-label="Tick ${esc(r.text)}"></button>
    <div class="todo-row-main">
      <div class="todo-title">${esc(r.text)}</div>
      ${meta.length ? `<div class="todo-meta">${meta.join('')}</div>` : ''}
    </div>
    ${r.form !== 'fm' ? `<button type="button" class="memory-toolbar-btn todo-wiki-schedule" data-act="wiki-schedule" title="Make it a task on a date; the line gets the date">${r.task ? 'Reschedule' : 'Schedule'}</button>` : ''}
  </div>`;
}

function _scheduleMenu(anchor, r, refresh) {
  document.querySelectorAll('.todo-menu').forEach(m => dismissOrRemove(m));
  const menu = document.createElement('form');
  menu.className = 'todo-menu todo-wiki-schedule-menu';
  menu.setAttribute('aria-label', `Schedule ${r.text}`);
  menu.innerHTML = `<div class="todo-menu-sep">Schedule</div>
    <input type="date" class="todo-input" aria-label="Date" value="${esc(r.due || r.scheduled || '')}">
    <button type="submit" class="memory-toolbar-btn">Schedule</button>`;
  menu.style.zIndex = String(portalZ());
  document.body.appendChild(menu);
  const input = menu.querySelector('input');
  dateField(input);
  placeNear(anchor.getBoundingClientRect(), menu, { capHeight: 'viewport' });
  bindMenuDismiss(menu, () => menu.remove(), (e) => !menu.contains(e.target) && e.target !== anchor);
  menu.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!input.value) { input.focus(); return; }
    dismissOrRemove(menu);
    if (await _act('schedule', { handle: r.handle, when: input.value }, 'Scheduled', refresh)) refresh();
  });
  setTimeout(() => menu.querySelector('.date-field-text')?.focus(), 0);
}

/**
 * Render the view into `box`. ctx: {q, openTask(id), refresh()}.
 * Returns the number of lines shown.
 */
export async function renderWikiView(box, ctx) {
  const seq = ++_seq;
  let data;
  try { data = await wikiTodos(); } catch (e) {
    if (seq === _seq) renderError(box, { text: 'Wiki to-dos could not be loaded.', error: e, onRetry: () => ctx.refresh() });
    return 0;
  }
  if (seq !== _seq || !box.isConnected) return 0;
  const q = String(ctx.q || '').toLowerCase();
  const items = (data.items || []).filter(r => r.type !== 'question' && (!q || String(r.text || '').toLowerCase().includes(q)));
  box._wikiRows = new Map(items.map(r => [r.handle, r]));
  if (!items.length) {
    box.replaceChildren(emptyState({ icon: q ? 'search' : 'book-open-text', text: q ? 'Nothing matches.' : 'No open to-dos in the wiki.', className: 'todos-empty' }));
    return 0;
  }
  const byPage = new Map();
  items.forEach(r => { if (!byPage.has(r.path)) byPage.set(r.path, []); byPage.get(r.path).push(r); });
  const first = (rows) => rows.map(r => r.due || r.scheduled).filter(Boolean).sort()[0] || '9999';
  const pages = [...byPage.entries()].sort((a, b) => (first(a[1]) === first(b[1]) ? a[0].localeCompare(b[0]) : first(a[1]).localeCompare(first(b[1]))));
  box.innerHTML = pages.map(([path, rows]) => `
    <div class="todo-group todo-wiki-page" data-path="${esc(path)}">
      <div class="todo-group-head"><a href="#" class="todo-wiki-page-link" data-act="open-page" title="Open ${esc(path)}">${icon('page', 12)}<span>${esc(rows[0].title || path.replace(/\.md$/i, ''))}</span></a><span class="todo-group-count">${rows.length}</span></div>
      ${rows.sort((x, y) => (x.line || 0) - (y.line || 0)).map(r => _rowHtml(r, data.today)).join('')}
    </div>`).join('');
  return items.length;
}

/** Click handling for the view's rows; true when handled. */
export async function wikiViewClick(e, box, ctx) {
  const act = e.target.closest('[data-act]');
  if (!act || !box.contains(act)) return false;
  const kind = act.dataset.act;
  if (kind === 'open-page') {
    e.preventDefault();
    openWikiPage(act.closest('[data-path]')?.dataset.path);
    return true;
  }
  if (kind === 'open-task') { ctx.openTask(act.dataset.task); return true; }
  const row = act.closest('[data-handle]');
  const r = row && box._wikiRows?.get(row.dataset.handle);
  if (!r) return false;
  if (kind === 'wiki-tick') {
    act.disabled = true;
    act.classList.add('checked');
    act.setAttribute('aria-checked', 'true');
    act.innerHTML = icon('check', 10);
    row.classList.add('completing');
    if (!(await _act('tick', { handle: r.handle }, 'Ticked', ctx.refresh))) {
      act.disabled = false; act.classList.remove('checked'); act.setAttribute('aria-checked', 'false'); act.innerHTML = '';
      row.classList.remove('completing');
      return true;
    }
    setTimeout(() => ctx.refresh(), 260);
    return true;
  }
  if (kind === 'wiki-schedule') { _scheduleMenu(act, r, ctx.refresh); return true; }
  return false;
}
