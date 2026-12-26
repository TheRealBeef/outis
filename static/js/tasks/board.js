import { esc, icon, localDay } from './util.js';

const TOUCH_ARM_MS = 380;
const DRAG_SLOP = 6;
export const DONE_LANE = '__done';

function _sorted(items) {
  return [...items].sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0));
}

export const GROUPS = [
  ['section', 'Section'], ['status', 'Status'], ['priority', 'Priority'], ['due', 'Date'], ['list', 'List'],
  ['tag', 'Tag'], ['source', 'Source'], ['matrix', 'Eisenhower matrix'],
];
const PRIORITY_LANES = [['high', 'High'], ['medium', 'Medium'], ['low', 'Low'], ['none', 'No priority']];
export const DUE_LANES = [['overdue', 'Overdue'], ['today', 'Today'], ['tomorrow', 'Tomorrow'], ['week', 'This week'],
  ['later', 'Later'], ['none', 'No date']];
const SOURCE_LANES = [['ticktick', 'TickTick'], ['outis', 'Outis only'], ['mirrored', 'Mirrored'], ['wiki', 'From the wiki'],
  ['timeline', 'Timeline']];
export const MATRIX_LANES = [['ui', 'Urgent and important'], ['ni', 'Important, not urgent'],
  ['un', 'Urgent, not important'], ['nn', 'Neither']];

/** Due bucket of a task against `today` (YYYY-MM-DD): overdue | today | tomorrow | week | later | none. */
export function dueBucket(item, today = localDay()) {
  const day = item.day;
  if (!day) return 'none';
  if (day < today) return 'overdue';
  const delta = Math.round((Date.parse(`${day}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) / 86400000);
  return delta === 0 ? 'today' : delta === 1 ? 'tomorrow' : delta < 7 ? 'week' : 'later';
}

/** Matrix quadrant: urgent = overdue / today / tomorrow, important = high / medium priority. */
export function quadrant(item, today = localDay()) {
  const urgent = ['overdue', 'today', 'tomorrow'].includes(dueBucket(item, today));
  const important = item.priority === 'high' || item.priority === 'medium';
  return `${urgent ? 'u' : 'n'}${important ? 'i' : 'n'}`;
}

function _fixed(defs, items, keyOf, { keepEmpty = true, drop = () => true, add = () => true } = {}) {
  return defs.map(([key, name]) => ({ key, name, items: items.filter(i => keyOf(i) === key), drop: drop(key), addable: add(key) }))
    .filter(l => keepEmpty || l.items.length);
}

/**
 * Lanes for the board: [{key, name, kind, items, menu, addable, drop}].
 * ctx: {mode, items, columns (sorted), lists, done: {open, items} | null, closed: done + Won't do items (status mode)}
 */
export function boardLanes(ctx) {
  const lanes = [];
  const today = localDay();
  const mode = ctx.mode || 'list';
  const push = (arr, extra = {}) => arr.forEach(l => lanes.push({ kind: mode, menu: false, drop: true, addable: false, ...l, ...extra }));
  if (mode === 'section') {
    const known = new Set(ctx.columns.map(c => c.id));
    const laneOf = (i) => { const col = i.column_id || i.column || ''; return known.has(col) ? col : ''; };
    [{ id: '', name: 'No section' }, ...ctx.columns].forEach(c => {
      const items = ctx.items.filter(i => laneOf(i) === c.id);
      if (!c.id && !items.length && ctx.columns.length) return;
      lanes.push({ key: c.id, name: c.name, kind: 'section', items, menu: !!c.id, addable: true, drop: true });
    });
  } else if (mode === 'status') {
    const closed = ctx.closed || [];
    push([{ key: 'open', name: 'To do', items: ctx.items.filter(i => i.status === 'open'), addable: true },
      { key: 'wont_do', name: "Won't do", items: closed.filter(i => i.status === 'abandoned') },
      { key: 'done', name: 'Done', items: closed.filter(i => i.status === 'done') }]);
  } else if (mode === 'priority') {
    push(_fixed(PRIORITY_LANES, ctx.items, i => i.priority || 'none'), { addable: true });
  } else if (mode === 'due') {
    push(_fixed(DUE_LANES, ctx.items, i => dueBucket(i, today), { drop: k => k !== 'overdue', add: k => k !== 'overdue' }));
  } else if (mode === 'tag') {
    const tagOf = (i) => [...(i.tags || [])].sort()[0] || '';
    const names = [...new Set(ctx.items.map(tagOf).filter(Boolean))].sort();
    push([...names.map(t => ({ key: t, name: `#${t}`, items: ctx.items.filter(i => tagOf(i) === t), addable: true })),
      { key: '', name: 'No tag', items: ctx.items.filter(i => !tagOf(i)), addable: true }].filter(l => l.key || l.items.length || !names.length));
  } else if (mode === 'source') {
    push(_fixed(SOURCE_LANES, ctx.items, i => i.source || 'ticktick', { keepEmpty: false, drop: () => false }));
  } else if (mode === 'matrix') {
    push(_fixed(MATRIX_LANES, ctx.items, i => quadrant(i, today)));
  } else {
    const byList = new Map();
    ctx.items.forEach(i => { if (!byList.has(i.list_id)) byList.set(i.list_id, []); byList.get(i.list_id).push(i); });
    ctx.lists.filter(l => byList.has(l.id)).forEach(l => {
      lanes.push({ key: l.id, name: l.name, kind: 'list', items: byList.get(l.id), menu: false, addable: !l.closed, drop: true });
      byList.delete(l.id);
    });
    byList.forEach((items, id) => lanes.push({ key: id, name: items[0]?.list || 'List', kind: 'list', items, menu: false, addable: false, drop: true }));
  }
  if (ctx.done && (mode === 'section' || mode === 'list')) {
    lanes.push({ key: DONE_LANE, name: 'Done', kind: 'done', items: ctx.done.items, menu: false, addable: false, drop: true, open: ctx.done.open });
  }
  return lanes;
}

/** Board HTML. ctx: boardLanes ctx + {rowHtml(item, depth, today), ordered(items), addSection: bool}. */
export function boardHtml(ctx) {
  const today = localDay();
  const html = boardLanes(ctx).map(lane => {
    if (lane.kind === 'done') {
      const head = `<button type="button" class="todo-group-head todo-lane-done-toggle" data-act="lane-done-toggle" aria-expanded="${lane.open ? 'true' : 'false'}" title="${lane.open ? 'Hide' : 'Show'} recently completed tasks">
          ${icon(lane.open ? 'down' : 'right', 11)}<span class="todo-lane-name">Done</span><span class="todo-group-count">${lane.items.length}</span></button>`;
      return `<div class="todo-lane todo-lane-done${lane.open ? '' : ' collapsed'}" data-lane="${DONE_LANE}" data-lane-kind="done">
        ${head}
        ${lane.open ? `<div class="todo-lane-items">${lane.items.map(i => ctx.rowHtml(i, 0, today)).join('')
          || '<div class="todos-nav-empty">Nothing completed lately.</div>'}</div>` : ''}
      </div>`;
    }
    const more = lane.menu ? `<button type="button" class="todo-icon-btn todo-lane-more" data-act="lane-menu" title="More actions" aria-label="More actions">${icon('more', 12)}</button>` : '';
    const add = lane.addable ? `<button type="button" class="todo-lane-task-add" data-act="lane-add-task">${icon('plus', 12)}<span>Add task</span></button>` : '';
    return `<div class="todo-lane" data-lane="${esc(lane.key)}" data-lane-kind="${lane.kind}" data-drop="${lane.drop === false ? 'false' : 'true'}">
      <div class="todo-group-head"><span class="todo-lane-name">${esc(lane.name)}</span><span class="todo-group-count">${lane.items.length}</span>${more}</div>
      <div class="todo-lane-items">${ctx.ordered(_sorted(lane.items)).map(([i, d]) => ctx.rowHtml(i, d, today)).join('')}</div>
      ${add}
    </div>`;
  }).join('');
  const addSection = ctx.addSection && ctx.mode === 'section' ? `<button type="button" class="todo-lane-add" data-act="add-section">${icon('plus', 12)}<span>Add section</span></button>` : '';
  return `<div class="todo-board${ctx.mode === 'matrix' ? ' todo-board-matrix' : ''}" data-group="${esc(ctx.mode || 'list')}">${html}${addSection}</div>`;
}

/** Open lane "Add task" field in `box`: {lane, value, focused} or null (a re-render puts it back). */
export function laneAddState(box) {
  const input = box.querySelector('.todo-lane-task-form input');
  if (!input) return null;
  return { lane: input.closest('[data-lane]')?.dataset.lane ?? '', value: input.value, focused: document.activeElement === input };
}

/** Inline "Add task" field in a lane; onSave(title) -> Promise<bool>. Stays open for the next one. */
export function openLaneAdd(button, onSave, { focus = true } = {}) {
  const lane = button.closest('.todo-lane');
  const form = document.createElement('form');
  form.className = 'todo-lane-task-form';
  form.innerHTML = `<input class="todo-input" placeholder="Task title" aria-label="New task in ${esc(lane?.querySelector('.todo-lane-name')?.textContent || 'this lane')}" autocomplete="off">`;
  button.replaceWith(form);
  const input = form.querySelector('input');
  const close = () => { if (form.isConnected) form.replaceWith(button); };
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const title = input.value.trim();
    if (!title) { close(); return; }
    input.value = '';
    const ok = await onSave(title);
    if (!ok && !input.value) input.value = title;
    if (form.isConnected) input.focus();
  });
  input.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } });
  input.addEventListener('blur', () => setTimeout(() => {
    if (form.isConnected && !input.value.trim() && !form.contains(document.activeElement) && document.hasFocus()) close();
  }, 150));
  if (focus) input.focus();
  return form;
}

function _depth(row) {
  return parseInt(row.style.getPropertyValue('--todo-depth') || '0', 10) || 0;
}

/**
 * Pointer drag on the board in `box`. onDrop({id, from, to, toKind, ids}) gets the target lane's top-level
 * task ids in their new order (the dragged one placed); a drop where nothing moved is skipped.
 */
export function wireBoardDrag(box, onDrop, onEnd = () => {}) {
  let st = null;
  let listen = () => {};

  const clear = () => {
    if (!st) return;
    clearTimeout(st.timer);
    st.ghost?.remove();
    st.marker?.remove();
    st.row.classList.remove('dragging');
    box.querySelectorAll('.todo-lane.drop').forEach(l => l.classList.remove('drop'));
    box.querySelector('.todo-board')?.classList.remove('is-dragging');
    st = null;
    listen(false);
  };

  const begin = () => {
    const r = st.row.getBoundingClientRect();
    const ghost = st.row.cloneNode(true);
    ghost.classList.add('todo-drag-ghost');
    ghost.removeAttribute('data-id');
    ghost.setAttribute('aria-hidden', 'true');
    ghost.style.width = `${r.width}px`;
    ghost.style.left = `${r.left}px`;
    ghost.style.top = `${r.top}px`;
    document.body.appendChild(ghost);
    st.dx = st.x - r.left; st.dy = st.y - r.top;
    st.ghost = ghost;
    st.marker = document.createElement('div');
    st.marker.className = 'todo-drop-marker';
    st.row.classList.add('dragging');
    box.querySelector('.todo-board')?.classList.add('is-dragging');
    st.active = true;
  };

  const target = (x, y) => {
    const hit = document.elementFromPoint(x, y);
    const lane = hit?.closest?.('.todo-lane');
    if (!lane || !box.contains(lane)) return null;
    if (lane.dataset.drop === 'false' && lane !== st.row.closest('.todo-lane')) return null;
    if (lane.dataset.laneKind === 'done') return { lane, before: null };
    const rows = [...lane.querySelectorAll('.todo-lane-items > .todo-row[data-id]')].filter(r => r !== st.row && !_depth(r));
    const before = rows.find(r => { const b = r.getBoundingClientRect(); return y < b.top + b.height / 2; }) || null;
    return { lane, before };
  };

  const move = (x, y) => {
    st.ghost.style.left = `${x - st.dx}px`;
    st.ghost.style.top = `${y - st.dy}px`;
    const t = target(x, y);
    box.querySelectorAll('.todo-lane.drop').forEach(l => { if (!t || l !== t.lane) l.classList.remove('drop'); });
    if (!t) { st.marker.remove(); st.to = null; return; }
    t.lane.classList.add('drop');
    st.to = t;
    const list = t.lane.querySelector('.todo-lane-items');
    if (!list || t.lane.dataset.laneKind === 'done') { st.marker.remove(); return; }
    if (t.before) list.insertBefore(st.marker, t.before); else list.appendChild(st.marker);
    const board = box.querySelector('.todo-board');
    if (board) {
      const b = board.getBoundingClientRect();
      if (x > b.right - 24) board.scrollLeft += 12; else if (x < b.left + 24) board.scrollLeft -= 12;
    }
  };

  const drop = () => {
    const t = st.to;
    const id = st.id;
    const fromLane = st.row.closest('.todo-lane');
    if (!t) return null;
    const to = t.lane.dataset.lane;
    const from = fromLane?.dataset.lane ?? '';
    const rows = [...t.lane.querySelectorAll('.todo-lane-items > .todo-row[data-id], .todo-lane-items > .todo-drop-marker')]
      .filter(r => r === st.marker || (r !== st.row && !_depth(r)));
    let ids = rows.map(r => (r === st.marker ? id : r.dataset.id));
    if (!ids.includes(id)) ids.push(id);
    if (t.lane.dataset.laneKind === 'done') ids = [];
    const before = [...(fromLane?.querySelectorAll('.todo-lane-items > .todo-row[data-id]') || [])].filter(r => !_depth(r)).map(r => r.dataset.id);
    if (from === to && before.join() === ids.join()) return null;
    if (st.marker.isConnected) st.marker.replaceWith(st.row);
    return { id, from, to, toKind: t.lane.dataset.laneKind, ids };
  };

  const onMove = (e) => {
    if (!st || e.pointerId !== st.pid) return;
    const far = Math.abs(e.clientX - st.x) > DRAG_SLOP || Math.abs(e.clientY - st.y) > DRAG_SLOP;
    if (!st.active) {
      if (!far) return;
      // touch moved before the hold: a scroll; a menu opened by the hold wins too
      if (!st.armed || document.querySelector('.app-context-menu')) { clear(); return; }
      begin();
    }
    e.preventDefault();
    move(e.clientX, e.clientY);
  };
  const end = (e, cancelled) => {
    if (!st || e.pointerId !== st.pid) return;
    const was = st.active;
    const out = was && !cancelled ? drop() : null;
    clear();
    if (was) {
      const stop = (ev) => { ev.stopPropagation(); ev.preventDefault(); };
      box.addEventListener('click', stop, { capture: true, once: true });
      setTimeout(() => box.removeEventListener('click', stop, { capture: true }), 0);
    }
    if (out) onDrop(out);
    if (was) onEnd();
  };
  const onUp = (e) => end(e, false);
  const onCancel = (e) => end(e, true);
  listen = (on) => {
    const fn = on ? 'addEventListener' : 'removeEventListener';
    document[fn]('pointermove', onMove);
    document[fn]('pointerup', onUp);
    document[fn]('pointercancel', onCancel);
  };

  box.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || st) return;
    const row = e.target.closest('.todo-board .todo-row[data-id]');
    if (!row || row.closest('[data-lane-kind="done"], [data-lane-kind="status"]:not([data-lane="open"])')
      || e.target.closest('button, a, input, select, textarea')) return;
    st = { row, id: row.dataset.id, x: e.clientX, y: e.clientY, pid: e.pointerId, touch: e.pointerType === 'touch', armed: e.pointerType !== 'touch', active: false };
    if (st.touch) st.timer = setTimeout(() => { if (st) st.armed = true; }, TOUCH_ARM_MS);
    listen(true);
  });
  box.addEventListener('touchmove', (e) => { if (st && st.armed) e.preventDefault(); }, { passive: false });
  return { dragging: () => !!(st && st.active) };
}
