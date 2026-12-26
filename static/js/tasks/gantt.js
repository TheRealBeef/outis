import { esc, icon, localDay, addDays, timeInputValue, whenPhrase } from './util.js';
import { fmtDate, fmtWeekday } from '../ui/widgets/fmtTime.js';

const PAST_DAYS = 3;
const MIN_DAYS = 31;
const MAX_BACK = 60;
const MAX_DAYS = 240;
const TOUCH_ARM_MS = 380;
const SLOP = 4;

function _diff(a, b) {
  return Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86400000);
}

const _day = (day) => fmtDate(new Date(`${day}T00:00:00`), { weekday: 'short' });

/** {first, last} day of a dated task's bar (a due-only task = one day). */
export function barDays(item) {
  if (!item.day) return null;
  const first = item.start_day && item.start_day < item.day ? item.start_day : item.day;
  return { first, last: item.day };
}

/** Track range [from, from + days) covering today and the bars. */
export function trackRange(items, today = localDay()) {
  let from = addDays(today, -PAST_DAYS);
  let to = addDays(today, MIN_DAYS - PAST_DAYS - 1);
  items.forEach(i => {
    const b = barDays(i);
    if (!b) return;
    if (b.first < from) from = b.first;
    if (b.last > to) to = b.last;
  });
  const floor = addDays(today, -MAX_BACK);
  if (from < floor) from = floor;
  const days = Math.min(MAX_DAYS, _diff(from, to) + 1);
  return { from, days };
}

/** PATCH body moving a task's bar by `ds` days at its start and `de` at its end; null = no change. */
export function shiftPatch(item, ds, de) {
  const b = barDays(item);
  if (!b || (!ds && !de)) return null;
  if (item.all_day || !item.due) {
    const first = addDays(b.first, ds), last = addDays(b.last, de);
    if (last < first) return null;
    if (first === last && !(item.start && item.start_day)) return { due: last, all_day: true };
    return { start: first, due: last, all_day: true };
  }
  const shift = (iso, n) => {
    const d = new Date(iso);
    d.setDate(d.getDate() + n);
    return whenPhrase(localDay(d), timeInputValue(d.toISOString(), false));
  };
  if (!item.start) {
    if (ds === de) return { due: shift(item.due, de) };
    return { start: whenPhrase(item.day, timeInputValue(item.due, false)), due: shift(item.due, de) };
  }
  const start = shift(item.start, ds), due = shift(item.due, de);
  if (new Date(due.replace(' ', 'T')) < new Date(start.replace(' ', 'T'))) return null;
  return { start, due };
}

/** PATCH body putting a task's dates back as they were. */
export function restorePatch(item) {
  if (item.all_day) return { start: item.start && item.start_day ? item.start_day : '', due: item.day || '', all_day: true };
  return { start: item.start || '', due: item.due || '', all_day: false };
}

/** Timeline HTML. ctx: {items, lists, selectedId, today?}. */
export function ganttHtml(ctx) {
  const today = ctx.today || localDay();
  const dated = ctx.items.filter(i => i.day && i.kind !== 'note');
  const undated = ctx.items.filter(i => !i.day && i.kind !== 'note');
  const { from, days } = trackRange(dated, today);
  const head = Array.from({ length: days }, (_, n) => {
    const day = addDays(from, n);
    const d = new Date(`${day}T00:00:00`);
    const first = n === 0 || day.endsWith('-01');
    return `<div class="todo-gantt-day${day === today ? ' today' : ''}${[0, 6].includes(d.getDay()) ? ' weekend' : ''}${first ? ' month' : ''}" title="${esc(fmtDate(d, { weekday: 'short' }))}">
      <span>${esc(first ? fmtDate(d, { day: false }).slice(0, 3) : fmtWeekday(d).slice(0, 2))}</span><b>${d.getDate()}</b></div>`;
  }).join('');
  const byList = new Map();
  dated.forEach(i => { if (!byList.has(i.list_id)) byList.set(i.list_id, []); byList.get(i.list_id).push(i); });
  const order = [...ctx.lists.filter(l => byList.has(l.id)).map(l => [l.id, l.name]),
    ...[...byList.keys()].filter(id => !ctx.lists.some(l => l.id === id)).map(id => [id, byList.get(id)[0].list || 'List'])];
  const todayCol = _diff(from, today);
  const row = (i) => {
    const b = barDays(i);
    const left = _diff(from, b.first), width = _diff(b.first, b.last) + 1;
    const clipped = left < 0;
    return `<div class="todo-gantt-row${ctx.selectedId === i.id ? ' selected' : ''}${i.status !== 'open' ? ' done' : ''}" data-id="${esc(i.id)}" role="listitem">
      <button type="button" class="todo-gantt-label prio-${esc(i.priority || 'none')}" data-act="gantt-open" title="${esc(i.title)}">${esc(i.title)}</button>
      <div class="todo-gantt-track">
        <button type="button" class="todo-gantt-bar prio-${esc(i.priority || 'none')}${clipped ? ' clipped' : ''}" data-act="gantt-bar"
          style="--from:${Math.max(0, left)};--span:${Math.max(1, width + Math.min(0, left))}"
          aria-label="${esc(i.title)}: ${esc(b.first === b.last ? _day(b.first) : `${_day(b.first)} to ${_day(b.last)}`)}. Left and Right move it a day, Shift resizes the end."
          ><span class="todo-gantt-handle start" data-edge="start" aria-hidden="true"></span><span class="todo-gantt-bar-text">${esc(i.title)}</span><span class="todo-gantt-handle end" data-edge="end" aria-hidden="true"></span></button>
      </div>
    </div>`;
  };
  const groups = order.map(([id, name]) => `<div class="todo-gantt-group" data-list="${esc(id)}">
      <div class="todo-gantt-group-head"><span>${esc(name)}</span><span class="todo-group-count">${byList.get(id).length}</span></div>
      ${byList.get(id).map(row).join('')}</div>`).join('');
  const rest = undated.length ? `<div class="todo-gantt-undated"><div class="todo-group-head">No dates<span class="todo-group-count">${undated.length}</span></div>
      ${undated.map(i => `<div class="todo-gantt-row" data-id="${esc(i.id)}" role="listitem"><button type="button" class="todo-gantt-label" data-act="gantt-open">${esc(i.title)}</button><span class="todo-hint">Set a date to place it</span></div>`).join('')}</div>` : '';
  return `<div class="todo-gantt" style="--days:${days};--today:${todayCol}" data-from="${esc(from)}" role="list" aria-label="Timeline">
      <div class="todo-gantt-scroll">
        <div class="todo-gantt-head"><div class="todo-gantt-corner">${icon('gantt', 12)}<span>Task</span></div><div class="todo-gantt-days">${head}</div></div>
        ${groups || '<div class="todos-nav-empty todo-gantt-empty">No dated tasks here.</div>'}
      </div>
      ${rest}
    </div>`;
}

/**
 * Pointer and key editing on the timeline in `box`. h: {item(id), move(item, patch, undoPatch), open(id)}.
 * Returns {dragging()}.
 */
export function wireGantt(box, h) {
  let st = null;
  const dayWidth = () => {
    const d = box.querySelector('.todo-gantt-day');
    return d ? d.getBoundingClientRect().width || 28 : 28;
  };
  const show = (ds, de) => {
    const left = Number(st.bar.style.getPropertyValue('--from')) || 0;
    const span = Number(st.bar.style.getPropertyValue('--span')) || 1;
    st.bar.style.setProperty('--dx', String(ds));
    st.bar.style.setProperty('--dw', String(Math.max(1 - span, de - ds)));
    st.bar.dataset.left = String(left);
  };
  const stop = () => {
    if (!st) return;
    clearTimeout(st.timer);
    st.bar.classList.remove('dragging');
    st.bar.style.removeProperty('--dx');
    st.bar.style.removeProperty('--dw');
    document.removeEventListener('pointermove', onMove);
    document.removeEventListener('pointerup', onUp);
    document.removeEventListener('pointercancel', onCancel);
    st = null;
  };
  const onMove = (e) => {
    if (!st || e.pointerId !== st.pid) return;
    const dx = e.clientX - st.x;
    if (!st.active) {
      if (Math.abs(dx) < SLOP && Math.abs(e.clientY - st.y) < SLOP) return;
      if (!st.armed) { stop(); return; }
      st.active = true;
      st.bar.classList.add('dragging');
    }
    e.preventDefault();
    const n = Math.round(dx / st.dayW);
    st.ds = st.edge === 'end' ? 0 : n;
    st.de = st.edge === 'start' ? 0 : n;
    show(st.ds, st.de);
  };
  const finish = (e, cancelled) => {
    if (!st || e.pointerId !== st.pid) return;
    const { id, active, ds = 0, de = 0 } = st;
    stop();
    if (!active) return;
    const stopClick = (ev) => { ev.stopPropagation(); ev.preventDefault(); };
    box.addEventListener('click', stopClick, { capture: true, once: true });
    setTimeout(() => box.removeEventListener('click', stopClick, { capture: true }), 0);
    if (cancelled) return;
    const item = h.item(id);
    const patch = item && shiftPatch(item, ds, de);
    if (patch) h.move(item, patch, restorePatch(item));
  };
  const onUp = (e) => finish(e, false);
  const onCancel = (e) => finish(e, true);

  box.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || st) return;
    const bar = e.target.closest('.todo-gantt-bar');
    if (!bar || !box.contains(bar)) return;
    const id = bar.closest('[data-id]')?.dataset.id;
    if (!id) return;
    e.preventDefault();
    st = { bar, id, edge: e.target.closest('[data-edge]')?.dataset.edge || 'move', x: e.clientX, y: e.clientY, pid: e.pointerId,
      touch: e.pointerType === 'touch', armed: e.pointerType !== 'touch', active: false, dayW: dayWidth() };
    if (st.touch) st.timer = setTimeout(() => { if (st) st.armed = true; }, TOUCH_ARM_MS);
    document.addEventListener('pointermove', onMove);
    document.addEventListener('pointerup', onUp);
    document.addEventListener('pointercancel', onCancel);
  });
  box.addEventListener('touchmove', (e) => { if (st && st.armed) e.preventDefault(); }, { passive: false });
  box.addEventListener('keydown', (e) => {
    const bar = e.target.closest('.todo-gantt-bar');
    if (!bar || !['ArrowLeft', 'ArrowRight', 'Enter'].includes(e.key)) return;
    const id = bar.closest('[data-id]')?.dataset.id;
    const item = id && h.item(id);
    if (!item) return;
    e.preventDefault();
    if (e.key === 'Enter') { h.open(id); return; }
    const n = e.key === 'ArrowLeft' ? -1 : 1;
    const patch = e.shiftKey ? shiftPatch(item, 0, n) : shiftPatch(item, n, n);
    if (patch) h.move(item, patch, restorePatch(item), { focus: id });
  });
  return { dragging: () => !!(st && st.active) };
}

/** Scroll the track so today sits near the left edge (first render). */
export function scrollToToday(box) {
  const g = box.querySelector('.todo-gantt');
  const scroller = box.querySelector('.todo-gantt-scroll');
  const day = box.querySelector('.todo-gantt-day.today');
  const corner = box.querySelector('.todo-gantt-corner');
  if (!g || !scroller || !day) return;
  scroller.scrollLeft = Math.max(0, day.offsetLeft - (corner?.offsetWidth || 0) - day.offsetWidth * PAST_DAYS);
}
