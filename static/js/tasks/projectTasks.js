import * as api from './api.js';
import { esc, icon, dueChip, localDay, addDays } from './util.js';
import { emptyHtml, errorHtml } from '../ui/widgets/panelStates.js';
import { subscribe as liveSubscribe } from '../ui/live.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import Storage from '../ui/boot/storage.js';
import { boardHtml, wireBoardDrag, openLaneAdd } from './board.js';

const STORE = 'project-tasks-board';
export const PROJECT_GROUPS = [['status', 'By status'], ['section', 'By section'], ['list', 'By list'],
  ['priority', 'By priority'], ['due', 'By date']];

function _row(item, today, { board = false } = {}) {
  const done = item.status !== 'open';
  const due = dueChip(item, today);
  const waiting = (item.blockers || []).filter(b => b.open);
  const meta = `${due ? `<span class="todo-due${due.overdue ? ' overdue' : ''}">${esc(due.label)}</span>` : ''}${item.list ? `<span class="todo-meta-text">${esc(item.list)}</span>` : ''}${waiting.length ? `<span class="todo-meta-text">${icon('blocked', 11)}Waiting for ${esc(waiting[0].title)}</span>` : ''}`;
  const main = board
    ? `<div class="todo-row-main"><div class="todo-title">${esc(item.title)}</div>${meta ? `<div class="todo-meta">${meta}</div>` : ''}</div>`
    : `<button type="button" class="todo-row-main project-task-open" data-act="open">
      <span class="todo-title">${esc(item.title)}</span>
      <span class="todo-meta">${meta}</span>
    </button>`;
  return `<div class="todo-row prio-${esc(item.priority || 'none')}${done ? ' done' : ''}${waiting.length ? ' blocked' : ''}" data-id="${esc(item.id)}" role="listitem"${board ? ' tabindex="0"' : ''}>
    <button type="button" class="todo-check${done ? ' checked' : ''}" role="checkbox" aria-checked="${done ? 'true' : 'false'}" data-act="toggle" aria-label="${done ? 'Reopen' : 'Complete'} ${esc(item.title)}">${done ? icon('check', 10) : ''}</button>
    ${main}
  </div>`;
}

function _prefs(id) {
  const all = Storage.getJSON(STORE, {}) || {};
  return { board: false, group: 'status', ...(all[id] || {}) };
}
function _savePrefs(id, patch) {
  const all = Storage.getJSON(STORE, {}) || {};
  all[id] = { ..._prefs(id), ...patch };
  Storage.setJSON(STORE, all);
}

/** The one list all open tasks share, or null. */
export function sharedList(items) {
  const ids = [...new Set(items.filter(i => i.status === 'open').map(i => i.list_id))];
  return ids.length === 1 ? ids[0] : null;
}

function _bucketDay(key) {
  const today = localDay();
  return { today, tomorrow: addDays(today, 1), week: addDays(today, 2), later: addDays(today, 7) }[key] || '';
}

/** PATCH for a drop into lane `to` of `kind` (null = only the order), and its Undo patch. */
export function projectDropPatch(item, from, to, kind) {
  if (from === to) return null;
  if (kind === 'section') return { patch: { column: to }, undo: { column: item.column_id || '' } };
  if (kind === 'list') return { patch: { list: to }, undo: { list: item.list_id } };
  if (kind === 'priority') return { patch: { priority: to }, undo: { priority: item.priority || 'none' } };
  if (kind === 'due') {
    const undo = item.all_day || !item.due
      ? { start: item.start && item.start_day ? item.start_day : '', due: item.day || '', all_day: true }
      : { start: item.start || '', due: item.due || '' };
    return { patch: to === 'none' ? { start: '', due: '' } : { due: _bucketDay(to), all_day: true }, undo };
  }
  return null;
}

/** Mount in `host` for project {id, name}. */
export function mountProjectTasks(host, project) {
  let items = [];
  let columns = [];
  let shared = null;
  let lists = [];
  const st = _prefs(project.id);
  const mode = () => (st.group === 'section' && !(shared && columns.length) ? 'status' : st.group);
  const render = () => {
    if (!host.isConnected) return;
    const today = localDay();
    const open = items.filter(i => i.status === 'open'), done = items.filter(i => i.status !== 'open');
    const groups = PROJECT_GROUPS.filter(([k]) => k !== 'section' || (shared && columns.length));
    const bar = `<div class="project-tasks-bar">
        <button type="button" class="todo-icon-btn todos-board-toggle${st.board ? ' active' : ''}" data-act="board-toggle" aria-pressed="${st.board ? 'true' : 'false'}" title="${st.board ? 'Board view (on): click for the list' : 'Board view'}" aria-label="Board view">${icon('board', 14)}</button>
        ${st.board ? `<select class="todo-input todos-group-select" data-act="group" aria-label="Group the board by">${groups.map(([k, l]) => `<option value="${k}"${k === mode() ? ' selected' : ''}>${l}</option>`).join('')}</select>` : ''}
      </div>`;
    const add = `<form class="todos-quickadd project-tasks-add" autocomplete="off">
        <span class="todos-quickadd-plus" aria-hidden="true">${icon('plus', 13)}</span>
        <input class="todos-quickadd-input" placeholder="Add a task to this project" aria-label="New task in this project">
      </form>`;
    if (st.board) {
      if (!items.length) {
        host.innerHTML = bar + add + emptyHtml({ text: 'No tasks linked yet. Link one from its Project field in Tasks, or add one here.' });
        return;
      }
      const scroll = host.querySelector('.todo-board')?.scrollLeft || 0;
      host.innerHTML = bar + add + `<div class="project-tasks-board" role="list">${boardHtml({
        mode: mode(), items: open, columns, lists, closed: done, done: null,
        rowHtml: (i, _d, t) => _row(i, t, { board: true }), ordered: (xs) => xs.map(x => [x, 0]), addSection: false,
      })}</div>`;
      const board = host.querySelector('.todo-board');
      if (board && scroll) board.scrollLeft = scroll;
      return;
    }
    host.innerHTML = bar + add + `<div class="todos-items project-tasks-list" role="list">${open.map(i => _row(i, today)).join('')
        || emptyHtml({ text: 'No tasks linked yet. Link one from its Project field in Tasks, or add one here.' })}</div>
      ${done.length ? `<details class="project-tasks-done"><summary>Done (${done.length})</summary><div role="list">${done.map(i => _row(i, today)).join('')}</div></details>` : ''}`;
  };
  let drag = null;
  let later = false;
  const draw = () => { if (drag?.dragging()) { later = true; return; } later = false; render(); };
  const load = async () => {
    try {
      [items, lists] = await Promise.all([api.items({ view: 'all', project: project.id }), st.board ? api.lists() : Promise.resolve(lists)]);
      shared = sharedList(items);
      columns = st.board && shared ? (await api.columns(shared).catch(() => [])).sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0)) : [];
    } catch (error) {
      if (host.isConnected) host.innerHTML = errorHtml({ text: "Couldn't load the tasks.", error });
      return;
    }
    draw();
  };
  const addTask = async (title, lane = null) => {
    const body = { title, project: project.id };
    const m = mode();
    if (lane) {
      const key = lane.dataset.lane;
      if (m === 'section') { body.list = shared; if (key) body.column = key; }
      else if (m === 'list') body.list = key;
      else if (m === 'priority' && key !== 'none') body.priority = key;
      else if (m === 'due' && key !== 'none') body.due = _bucketDay(key);
    }
    if (!body.list && shared) body.list = shared;
    try { await api.createItem(body); } catch (err) { uiModule.showToast(err?.message || 'Not added'); return false; }
    await load();
    return true;
  };
  host.addEventListener('submit', async (e) => {
    if (!e.target.closest('.project-tasks-add')) return;
    e.preventDefault();
    const input = host.querySelector('.project-tasks-add input');
    const title = input?.value.trim();
    if (!title) return;
    input.value = '';
    if (!(await addTask(title)) && input.isConnected) input.value = title;
    host.querySelector('.project-tasks-add input')?.focus();
  });
  host.addEventListener('change', (e) => {
    if (!e.target.closest('[data-act="group"]')) return;
    st.group = e.target.value;
    _savePrefs(project.id, { group: st.group });
    render();
  });
  host.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-act]');
    if (btn?.dataset.act === 'board-toggle') {
      st.board = !st.board;
      _savePrefs(project.id, { board: st.board });
      await load();
      return;
    }
    if (btn?.dataset.act === 'lane-add-task') {
      const lane = btn.closest('[data-lane]');
      openLaneAdd(btn, (title) => addTask(title, lane));
      return;
    }
    const row = e.target.closest('[data-id]');
    const id = row?.dataset.id;
    if (!id) return;
    const item = items.find(i => i.id === id);
    if (btn?.dataset.act === 'toggle' && item) {
      try { await api.completeItem(id, item.status === 'open'); } catch (err) { uiModule.showToast(err?.message || 'Not changed'); }
      load();
    } else if (btn?.dataset.act === 'open' || (st.board && !btn)) {
      window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: { id } }));
    }
  });
  host.addEventListener('keydown', (e) => {
    const row = e.target.closest('.todo-board .todo-row[data-id]');
    if (row && e.target === row && e.key === 'Enter') {
      e.preventDefault();
      window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: { id: row.dataset.id } }));
    }
  });
  drag = wireBoardDrag(host, async ({ id, from, to, toKind, ids }) => {
    const item = items.find(i => i.id === id);
    if (!item) return;
    try {
      if (toKind === 'status') {
        if (to === 'done') await api.completeItem(id, true);
        else if (to === 'wont_do') await api.wontDo(id, true);
        uiModule.undoToastFor(`Moved "${item.title}"`, async () => {
          try { await (to === 'done' ? api.completeItem(id, false) : api.wontDo(id, false)); } catch (err) { uiModule.showToast(err?.message || 'Not changed'); }
          load();
        });
      } else {
        const change = projectDropPatch(item, from, to, toKind);
        if (change) {
          await api.updateItem(id, change.patch);
          uiModule.undoToastFor(`Moved "${item.title}"`, async () => {
            try { await api.updateItem(id, change.undo); } catch (err) { uiModule.showToast(err?.message || 'Not changed'); }
            load();
          });
        }
        if (ids.length > 1) await api.orderItems(ids);
      }
    } catch (err) { uiModule.showToast(err?.message || 'Not moved'); }
    load();
  }, () => { if (later) render(); });
  const off = liveSubscribe('tasks', () => { if (host.isConnected) load(); else off?.(); });
  load();
}
