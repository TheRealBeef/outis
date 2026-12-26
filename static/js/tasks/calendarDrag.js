/** Calendar drag and drop: drop targets, edge resize, undo stack. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { _addDays, _firstDay, _lastDay } from './calendarUtils.js';
import { calState } from './calendarState.js';
import {
  _isTodo, _patchTask, _spanBody, _refuseRepeating, _isoAt, _moveTask, _clearTaskDate,
} from './calendarData.js';
import { _findEventByUid } from './calendarItems.js';
import { WEEK_HOUR_START, WEEK_HOUR_PX, _wkPxToMinRaw, _wkMinToHHMM } from './calendarWeek.js';

export function _showCalUndoToast(label, undoFn) {
  _pushCalUndo({ label, run: undoFn });
  const isMac = /Mac|iPhone|iPad/.test(navigator.platform || '') || /Mac/.test(navigator.userAgent || '');
  uiModule.undoToastFor(label, _popAndRunCalUndo, { actionHint: isMac ? '⌘Z' : 'Ctrl+Z' });
}

export function _dropTargetAt(x, y, fallback = null) {
  const stack = document.elementsFromPoint ? document.elementsFromPoint(x, y) : [document.elementFromPoint(x, y)];
  if (fallback) stack.push(fallback);
  for (const el of stack) {
    if (!el || !el.closest) continue;
    if (el.closest('#cal-unsched')) return { kind: 'unsched', el: el.closest('#cal-unsched') };
    const grid = el.closest('.cal-wk-grid[data-date]');
    if (grid) {
      const r = grid.getBoundingClientRect();
      const minutes = Math.min(24 * 60 - 15, WEEK_HOUR_START * 60 + Math.max(0, Math.floor(_wkPxToMinRaw(y - r.top) / 15) * 15));
      return { kind: 'slot', day: grid.dataset.date, minutes, el: grid };
    }
    const col = el.closest('.cal-wk-col[data-date]');
    if (col) return { kind: 'allday', day: col.dataset.date, el: col.querySelector('.cal-wk-allday') || col };
    const cell = el.closest('.cal-day[data-date], .cal-year-day[data-date]');
    if (cell) return { kind: 'day', day: cell.dataset.date, el: cell };
  }
  return null;
}

export function _clearDropMarks() {
  document.querySelectorAll('.cal-drag-over').forEach(c => c.classList.remove('cal-drag-over'));
  document.querySelectorAll('.cal-wk-drop-slot').forEach(c => c.remove());
}

export function _markDropTarget(target) {
  if (target.kind === 'slot') {
    document.querySelectorAll('.cal-drag-over').forEach(c => c.classList.remove('cal-drag-over'));
    let mark = target.el.querySelector('.cal-wk-drop-slot');
    if (!mark) {
      document.querySelectorAll('.cal-wk-drop-slot').forEach(c => c.remove());
      mark = document.createElement('div');
      mark.className = 'cal-wk-ghost cal-wk-drop-slot';
      target.el.appendChild(mark);
    }
    mark.style.top = `${(target.minutes - WEEK_HOUR_START * 60) * (WEEK_HOUR_PX / 60)}px`;
    mark.style.height = `${WEEK_HOUR_PX}px`;
    mark.textContent = `${_wkMinToHHMM(target.minutes)} – ${_wkMinToHHMM(Math.min(24 * 60, target.minutes + 60))}`;
    return;
  }
  document.querySelectorAll('.cal-wk-drop-slot').forEach(c => c.remove());
  document.querySelectorAll('.cal-drag-over').forEach(c => { if (c !== target.el) c.classList.remove('cal-drag-over'); });
  target.el.classList.add('cal-drag-over');
}

export function _markDropPane(x, y) {
  const pane = document.getElementById('cal-unsched');
  if (!pane) return;
  const over = x !== null && !pane.hidden && _dropTargetAt(x, y)?.kind === 'unsched';
  pane.classList.toggle('cal-unsched-drop', !!over);
}

export async function _dropTask(ev, target, grabDay = null) {
  if (target.kind === 'unsched') { await _clearTaskDate(ev); return; }
  if (target.kind === 'slot') { await _moveTask(ev, target.day, target.minutes); return; }
  if (target.kind === 'allday' && !ev.all_day) {
    if (_refuseRepeating(ev)) return;
    await _patchTask(ev.todo_id, { start: target.day, due: target.day, all_day: true }, { label: 'Moved task', undo: _spanBody(ev) });
    return;
  }
  if ((target.kind === 'day' || target.kind === 'allday') && ev.all_day && grabDay && grabDay >= _firstDay(ev) && grabDay <= _lastDay(ev)) {
    const shift = Math.round((Date.parse(target.day + 'T00:00:00Z') - Date.parse(grabDay + 'T00:00:00Z')) / 86400000);
    await _moveTask(ev, _addDays(_firstDay(ev), shift));
    return;
  }
  await _moveTask(ev, target.day);
}

export async function _scheduleAt(todoId, target, { duration = '1h' } = {}) {
  let body;
  if (target.kind === 'slot') body = { start: _isoAt(target.day, target.minutes), duration, all_day: false };
  else if (target.kind === 'day' || target.kind === 'allday') body = { start: target.day, due: target.day, all_day: true };
  else return false;
  const ok = await _patchTask(todoId, body, { label: 'Task scheduled', undo: { start: '', due: '' } });
  if (ok && target.day) {
    calState._selectedDay = target.day;
  }
  return ok;
}

export function _wireEdgeResize(body) {
  body.querySelectorAll('.cal-item-task .cal-edge').forEach(handle => {
    handle.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      const item = handle.closest('[data-uid]');
      const ev = item && _findEventByUid(item.dataset.uid);
      if (!ev || !_isTodo(ev)) return;
      const atStart = handle.dataset.edge === 'start';
      const first = _firstDay(ev), last = _lastDay(ev);
      let day = atStart ? first : last;
      item.draggable = false;
      const onMove = (mv) => {
        const t = _dropTargetAt(mv.clientX, mv.clientY);
        if (!t || !t.day || t.kind === 'slot') return;
        day = atStart ? (t.day > last ? last : t.day) : (t.day < first ? first : t.day);
        _markDropTarget(t);
      };
      const onUp = async () => {
        document.removeEventListener('pointermove', onMove);
        document.removeEventListener('pointerup', onUp);
        document.removeEventListener('pointercancel', onUp);
        item.draggable = true;
        _clearDropMarks();
        const nFirst = atStart ? day : first, nLast = atStart ? last : day;
        if (nFirst === first && nLast === last) return;
        await _patchTask(ev.todo_id, { start: nFirst, due: nLast, all_day: true }, { label: 'Resized task', undo: _spanBody(ev) });
      };
      document.addEventListener('pointermove', onMove);
      document.addEventListener('pointerup', onUp);
      document.addEventListener('pointercancel', onUp);
    });
    handle.addEventListener('click', (e) => e.stopPropagation());
  });
}

export const _calUndoStack = [];
function _pushCalUndo(entry) {
  _calUndoStack.push(entry);
  if (_calUndoStack.length > 20) _calUndoStack.shift();
}
export function _popAndRunCalUndo() {
  const entry = _calUndoStack.pop();
  if (entry && typeof entry.run === 'function') {
    try { entry.run(); } catch {}
  }
}
