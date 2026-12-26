import * as api from './api.js';
import { esc, icon } from './util.js';
import { openContextMenu } from '../ui/widgets/contextMenu.js';
import { emptyHtml, errorHtml, friendlyError } from '../ui/widgets/panelStates.js';

function _summary(t) {
  if (t.kind === 'list') {
    const cols = t.columns?.length ? `, ${t.columns.length} section${t.columns.length === 1 ? '' : 's'}` : '';
    return `${t.tasks} task${t.tasks === 1 ? '' : 's'}${cols}`;
  }
  const bits = [];
  if (t.subtasks) bits.push(`${t.subtasks} subtask${t.subtasks === 1 ? '' : 's'}`);
  if (t.checklist) bits.push(`${t.checklist}-item checklist`);
  return bits.join(', ');
}

/**
 * h: {ui, error(e), listId() (task goes there; '' = the template's own list), openTask(id), openList(id), changed()}
 */
export async function useTaskTemplate(t, h) {
  let out;
  try { out = await api.useTemplate(t.id, h.listId?.() ? { list_id: h.listId() } : {}); } catch (e) { h.error(e); return null; }
  h.changed?.();
  h.ui.undoToastFor(`Added "${t.title || t.name}" from a template`, async () => {
    try { await api.undoTaskRun(out.run_id); } catch (e) { h.error(e); }
    h.changed?.();
  });
  if (out?.id) h.openTask?.(out.id);
  return out;
}

export async function useListTemplate(t, h) {
  const name = await h.ui.styledPrompt('Name of the new list', { title: 'New list from template', defaultValue: t.name, confirmText: 'Create' });
  if (!name || !name.trim()) return null;
  let out;
  try { out = await api.useTemplate(t.id, { name: name.trim() }); } catch (e) { h.error(e); return null; }
  h.changed?.();
  if (out?.list_id) {
    h.ui.undoToastFor(`Created the list "${name.trim()}"`, async () => {
      try { await api.deleteList(out.list_id); } catch (e) { h.error(e); }
      h.changed?.();
    });
    h.openList?.(out.list_id);
  }
  return out;
}

/** Menu of templates at `anchor`. kinds: which to offer ('task' | 'list' | both). */
export async function openTemplateMenu(anchor, h, { kinds = ['task', 'list'] } = {}) {
  let all = [];
  try { all = await api.templates(); } catch (e) { h.error(e); return; }
  const tasks = kinds.includes('task') ? all.filter(t => t.kind === 'task') : [];
  const lists = kinds.includes('list') ? all.filter(t => t.kind === 'list') : [];
  const items = [];
  if (kinds.includes('task')) {
    items.push({ hint: true, label: 'New task from template' });
    if (!tasks.length) items.push({ hint: true, label: 'None yet: a task\'s More menu saves one.' });
    tasks.forEach(t => items.push({ label: t.name, icon: icon('layout-template', 14), shortcut: _summary(t), action: () => useTaskTemplate(t, h) }));
  }
  if (kinds.includes('list')) {
    items.push({ separator: true }, { hint: true, label: 'New list from template' });
    if (!lists.length) items.push({ hint: true, label: 'None yet: a list\'s menu saves one.' });
    lists.forEach(t => items.push({ label: t.name, icon: icon('list', 14), shortcut: _summary(t), action: () => useListTemplate(t, h) }));
  }
  if (all.length) items.push({ separator: true }, { label: 'Manage templates…', icon: icon('gear', 14), action: () => manageTemplates(h) });
  const r = anchor.getBoundingClientRect();
  openContextMenu(items, { x: r.left, y: r.bottom + 2, returnFocus: anchor });
}

/** Save list `list` ({id, name}) as a list template. */
export async function saveListTemplate(list, h) {
  const name = await h.ui.styledPrompt('Template name', { title: 'Save list as template', defaultValue: list.name, confirmText: 'Save' });
  if (!name || !name.trim()) return null;
  try {
    const tpl = await api.saveTemplate({ kind: 'list', list_id: list.id, name: name.trim() });
    h.ui.showToast(`Saved the template "${tpl.name}" (${_summary(tpl)})`);
    return tpl;
  } catch (e) { h.error(e); return null; }
}

/** Manage templates: rename, delete (Undo). */
export async function manageTemplates(h) {
  const { wikiDialog } = await import('../vault/wikiGallery.js');
  const dlg = wikiDialog({ title: 'Task templates', className: 'wiki-page-picker todo-templates-dialog' });
  dlg.body.innerHTML = '<ul class="wiki-page-list todo-template-list" aria-label="Templates"></ul>';
  dlg.foot.innerHTML = '<span class="wiki-dialog-hint">Outis only: templates are not in TickTick.</span>';
  const list = dlg.body.querySelector('.todo-template-list');
  let rows = [];
  const draw = async () => {
    try { rows = await api.templates(); } catch (err) {
      list.innerHTML = `<li class="lib-empty-row">${errorHtml({ text: friendlyError(err, "Couldn't load the templates."), compact: true })}</li>`;
      return;
    }
    list.innerHTML = rows.length ? rows.map(t => `<li class="todo-template-row" data-tpl="${esc(t.id)}">
        <span class="wiki-page-item">${icon(t.kind === 'list' ? 'list' : 'layout-template', 13)}<span class="wiki-page-item-title">${esc(t.name)}</span>
        <span class="wiki-page-item-path">${t.kind === 'list' ? 'List' : 'Task'}${_summary(t) ? ` · ${esc(_summary(t))}` : ''}</span></span>
        <button type="button" class="todo-icon-btn" data-act="rename" title="Rename" aria-label="Rename ${esc(t.name)}">${icon('pencil', 12)}</button>
        <button type="button" class="todo-icon-btn" data-act="delete" title="Delete" aria-label="Delete ${esc(t.name)}">${icon('trash', 12)}</button>
      </li>`).join('') : emptyHtml({ text: 'No templates yet.', compact: true, li: true });
  };
  list.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-act]');
    const t = rows.find(x => x.id === btn?.closest('[data-tpl]')?.dataset.tpl);
    if (!btn || !t) return;
    if (btn.dataset.act === 'rename') {
      const name = await h.ui.styledPrompt('Template name', { title: 'Rename template', defaultValue: t.name, confirmText: 'Save' });
      if (name && name.trim() && name.trim() !== t.name) {
        try { await api.renameTemplate(t.id, name.trim()); } catch (err) { h.error(err); }
      }
    } else {
      let gone;
      try { gone = (await api.deleteTemplate(t.id))?.template; } catch (err) { h.error(err); return; }
      h.ui.undoToastFor(`Deleted the template "${t.name}"`, async () => {
        try { await api.restoreTemplate(gone); } catch (err) { h.error(err); }
        if (list.isConnected) draw();
      });
    }
    draw();
  });
  draw();
  return dlg.done;
}
