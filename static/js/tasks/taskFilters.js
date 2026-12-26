import * as api from './api.js';
import { esc, icon, PRIORITIES } from './util.js';

export const DUE_CHOICES = [['any', 'Any date'], ['overdue', 'Overdue'], ['today', 'Today'], ['tomorrow', 'Tomorrow'],
  ['week', 'Next 7 days'], ['later', 'Later'], ['none', 'No date']];
export const SOURCE_CHOICES = [['ticktick', 'TickTick lists'], ['outis', 'Outis only'], ['mirrored', 'Mirrored'],
  ['wiki', 'From the wiki'], ['timeline', 'Timeline']];
const STATUS_CHOICES = [['open', 'Open'], ['done', 'Done'], ['wont_do', "Won't do"]];

export function filterNavHtml(filters, activeId) {
  const rows = filters.map(f => `<div class="todos-nav-item todos-nav-filter${f.id === activeId ? ' active' : ''}" data-filter="${esc(f.id)}" role="button" tabindex="0">
      ${icon('filter', 12)}<span class="todos-nav-label">${esc(f.name)}</span>
      <button type="button" class="todo-icon-btn todos-nav-more" data-act="filter-menu" title="More actions" aria-label="More actions">${icon('more', 12)}</button>
    </div>`).join('');
  return `<div class="todos-nav-head"><span>Filters</span>
      <button type="button" class="todo-icon-btn" data-act="new-filter" title="New filter" aria-label="New filter">${icon('plus', 11)}</button>
    </div><div class="todos-nav-group">${rows || '<div class="todos-nav-empty">No filters yet</div>'}</div>`;
}

/** One-line summary of what a filter keeps (title tooltip, empty state). */
export function describeFilter(f, lists = []) {
  const parts = [];
  if (f.lists?.length) parts.push(lists.filter(l => f.lists.includes(l.id)).map(l => l.name).join(', ') || 'some lists');
  if (f.tags?.length) parts.push(f.tags.map(t => `#${t}`).join(' '));
  if (f.priority?.length) parts.push(`${f.priority.join(' / ')} priority`);
  if (f.due && f.due !== 'any') parts.push(DUE_CHOICES.find(([k]) => k === f.due)?.[1] || f.due);
  if (f.sources?.length) parts.push(f.sources.map(s => SOURCE_CHOICES.find(([k]) => k === s)?.[1] || s).join(', '));
  if (f.status && f.status !== 'open') parts.push(STATUS_CHOICES.find(([k]) => k === f.status)?.[1]);
  return parts.join(' · ') || 'Every open task';
}

const _checks = (name, choices, picked) => choices.map(([v, l]) =>
  `<label class="todo-filter-check"><input type="checkbox" name="${name}" value="${esc(v)}"${picked.includes(v) ? ' checked' : ''}><span>${esc(l)}</span></label>`).join('');

/** Editor dialog; resolves the saved filter or null. */
export async function editFilter(ui, { filter = null, lists = [], tags = [] } = {}) {
  const f = filter || { name: '', lists: [], tags: [], priority: [], due: 'any', sources: [], status: 'open' };
  const taskLists = lists.filter(l => l.kind !== 'note' && !l.closed);
  const form = document.createElement('form');
  form.className = 'todo-filter-form';
  form.innerHTML = `
    <label class="todo-label" for="todo-filter-name">Name</label>
    <input class="todo-input" id="todo-filter-name" name="name" maxlength="60" required value="${esc(f.name)}" placeholder="e.g. Work this week" autocomplete="off">
    <fieldset><legend class="todo-label">Lists (none = all)</legend><div class="todo-filter-grid">${_checks('lists', taskLists.map(l => [l.id, l.name]), f.lists)}</div></fieldset>
    <fieldset><legend class="todo-label">Tags (any of)</legend><div class="todo-filter-grid">${_checks('tags', tags.map(t => [t, `#${t}`]), f.tags) || '<span class="todo-hint">No tags yet</span>'}</div></fieldset>
    <fieldset><legend class="todo-label">Priority</legend><div class="todo-filter-grid">${_checks('priority', PRIORITIES, f.priority)}</div></fieldset>
    <label class="todo-label" for="todo-filter-due">Date</label>
    <select class="todo-input" id="todo-filter-due" name="due">${DUE_CHOICES.map(([v, l]) => `<option value="${v}"${f.due === v ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select>
    <fieldset><legend class="todo-label">Source</legend><div class="todo-filter-grid">${_checks('sources', SOURCE_CHOICES, f.sources)}</div></fieldset>
    <label class="todo-label" for="todo-filter-status">Status</label>
    <select class="todo-input" id="todo-filter-status" name="status">${STATUS_CHOICES.map(([v, l]) => `<option value="${v}"${f.status === v ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select>
    <div class="todo-hint todo-filter-error" role="alert" hidden></div>`;
  const read = () => {
    const fd = new FormData(form);
    return { name: String(fd.get('name') || '').trim(), lists: fd.getAll('lists'), tags: fd.getAll('tags'),
      priority: fd.getAll('priority'), due: fd.get('due'), sources: fd.getAll('sources'), status: fd.get('status') };
  };
  let saved = null;
  const dlg = ui.styledDialog({
    title: filter ? 'Edit filter' : 'New filter', className: 'small-dialog todo-filter-dialog', body: form, closeButton: true,
    focus: '#todo-filter-name',
    buttons: [{ label: 'Cancel', value: null }, { label: 'Save', kind: 'primary', onClick: async (d) => {
      const body = read();
      const err = form.querySelector('.todo-filter-error');
      if (!body.name) { err.hidden = false; err.textContent = 'Give the filter a name.'; return; }
      try { saved = await api.saveFilter(body, filter?.id || ''); d.close(saved); } catch (e) {
        err.hidden = false; err.textContent = e?.message || 'Not saved';
      }
    } }],
  });
  form.addEventListener('submit', (e) => { e.preventDefault(); dlg.foot.querySelector('.confirm-btn-primary')?.click(); });
  await dlg.done;
  return saved;
}
