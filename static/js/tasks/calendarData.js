/** Calendar data: event / task / list fetches, range cache, CalDAV pull, task PATCH / move / delete, localStorage cache. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { errorText } from '../ui/widgets/panelStates.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { bindMenuDismiss } from '../ui/window/escMenuStack.js';
import { CLOSE_ICON } from '../ui/window/shell.js';
import * as todosApi from './api.js';
import { CAL_PALETTE, _addDays, _firstDay, _lastDay } from './calendarUtils.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { esc as _e } from '../ui/widgets/escape.js';
import Storage from '../ui/boot/storage.js';
import { apiJson } from '../ui/boot/http.js';
import { placeNear } from '../ui/widgets/placement.js';
import { calState } from './calendarState.js';
import { _monthRange, _cssColorSafe } from './calendarItems.js';
import { _render } from './calendarRender.js';
import { _showCalUndoToast } from './calendarDrag.js';
import {
  _timeToMin, _tzOffsetForDate, _addMinutesToLocalIso, _eventDurationMinutes,
} from './calendarFormat.js';

const todosRequest = todosApi.request;

export const API_BASE = window.location.origin;
export let _events = [];
export let _hiddenCals = new Set();
export let _lists = [];
export let _hiddenLists = new Set();
export let _quickAddListId = '';
export const _unschedFilter = { list: '', tag: '', q: '' };


function _rangeIsCached(start, end) {
  for (const [s, e] of calState._fetchedRanges) {
    if (s <= start && e >= end) return true;
  }
  return false;
}

function _filterPool(start, end) {
  return Object.values(calState._allEvents).filter(ev => _firstDay(ev) < end && _lastDay(ev) >= start)
    .sort((a, b) => a.dtstart < b.dtstart ? -1 : 1);
}

function _ingestTodo(ev) {
  if (ev.all_day && ev.dtend) ev.dtend = _addDays(ev.dtend, 1);
  return ev;
}

function _fetchTodos(start, end) {
  const q = new URLSearchParams({ start, end, include_done: 'false' });
  return todosRequest(`/calendar?${q}`)
    .then(d => (d.events || []).map(_ingestTodo))
    .catch(() => null);
}

export function _isTodo(ev) {
  return !!(ev && ev.is_todo);
}

export function _taskCheckHtml(ev) {
  if (!_isTodo(ev) || ev.is_recurrence || ev.done || ev.read_only) return '';
  return `<button type="button" class="cal-task-check" data-todo-id="${_e(ev.todo_id)}" title="Complete" aria-label="Complete ${_e(ev.summary)}"></button>`;
}

export async function _completeFromCalendar(todoId, title, btn = null) {
  try { await todosApi.completeItem(todoId, true); } catch (e) {
    uiModule.showToast?.(errorText(e, 'Could not complete the task'), { duration: 4000 });
    if (btn) { btn.disabled = false; btn.classList.remove('is-done'); }
    return;
  }
  _taskChanged();
  _showCalUndoToast(`Completed "${title}"`, async () => {
    try { await todosApi.completeItem(todoId, false); } catch (_) {}
    _taskChanged();
  });
}

export function _isRepeatingTask(ev) {
  return !!(ev && (ev.is_recurrence || ev.repeat));
}

function _fetchSubscribed(start, end) {
  return fetch(`${API_BASE}/api/calendar/events?start=${start}&end=${end}`, { credentials: 'same-origin' })
    .then(r => (r.ok ? r.json() : null))
    .catch(() => null);
}

export async function _fetchEvents(start, end, force) {
  const gen = calState._fetchGen;
  if (!force && _rangeIsCached(start, end)) {
    _events = _filterPool(start, end);
    return;
  }
  const hasCache = Object.keys(calState._allEvents).length > 0;
  if (hasCache) _events = _filterPool(start, end);
  const fetchPromise = Promise.all([
    _fetchSubscribed(start, end),
    _fetchTodos(start, end),
  ])
    .then(([data, todos]) => {
      if (gen !== calState._fetchGen) return;
      if (todos !== null) Object.keys(calState._allEvents).forEach(uid => {
        const old = calState._allEvents[uid];
        if (_isTodo(old) && _firstDay(old) < end && _lastDay(old) >= start) delete calState._allEvents[uid];
      });
      data = { events: [...((data && data.events) || []), ...(todos || [])] };
      if (hasCache && calState._fetchedRanges.length === 0) calState._allEvents = {};
      (data.events || []).forEach(ev => { calState._allEvents[ev.uid] = ev; });
      calState._fetchedRanges.push([start, end]);
      _events = _filterPool(start, end);
      if (typeof _saveCache === 'function') _saveCache();
      if (calState._open && hasCache) _render();
    })
    .catch(e => { console.error('Calendar: failed to fetch events', e); });
  if (hasCache) return;
  await fetchPromise;
}

export function _prefetchAdjacent() {
  const ranges = [];
  if (calState._view === 'month' || calState._view === 'week') {
    for (let offset = -2; offset <= 2; offset++) {
      if (offset === 0) continue;
      const d = new Date(calState._currentDate.getFullYear(), calState._currentDate.getMonth() + offset, 1);
      ranges.push(_monthRange(d));
    }
  } else if (calState._view === 'year') {
    ranges.push([`${calState._currentDate.getFullYear() - 1}-01-01`, `${calState._currentDate.getFullYear()}-01-01`]);
    ranges.push([`${calState._currentDate.getFullYear() + 1}-01-01`, `${calState._currentDate.getFullYear() + 2}-01-01`]);
  }
  const gen = calState._fetchGen;
  for (const [s, e] of ranges) {
    if (_rangeIsCached(s, e)) continue;
    Promise.all([
      _fetchSubscribed(s, e),
      _fetchTodos(s, e),
    ])
      .then(([d, todos]) => {
        if (gen !== calState._fetchGen) return;
        [...((d && d.events) || []), ...(todos || [])].forEach(ev => { calState._allEvents[ev.uid] = ev; });
        calState._fetchedRanges.push([s, e]);
      })
      .catch(() => {});
  }
}

export let _calendarsError = null;
let _caldavSyncedOnce = false;
export async function _fetchCalendars() {
  _calendarsError = null;
  try {
    const data = await apiJson(`${API_BASE}/api/calendar/calendars`, { fallback: 'Could not load calendars' });
    calState._calendars = data.calendars || [];
    if (data.error) _calendarsError = data.error;
    calState._calendars.forEach((c, i) => {
      if (!c.color || c.color.startsWith('<')) c.color = CAL_PALETTE[i % CAL_PALETTE.length];
    });
  } catch (e) { calState._calendars = []; _calendarsError = e; }
  if (!calState._calendars.length) _hiddenCals.delete('todos');
  await _fetchLists();

  if (!_caldavSyncedOnce) {
    _caldavSyncedOnce = true;
    _syncCaldav(false);
  }
}

let _listsInFlight = null;
export function _fetchLists() {
  if (!_listsInFlight) _listsInFlight = _fetchListsNow().finally(() => { _listsInFlight = null; });
  return _listsInFlight;
}
async function _fetchListsNow() {
  try {
    const d = await todosRequest('/lists?include_closed=true');
    _lists = (d.lists || []).filter(l => l.kind !== 'note');
  } catch (_) { return; /* keep the last known lists */ }
  const known = (id) => _lists.some(l => l.id === id);
  if (_quickAddListId && !_lists.some(l => l.id === _quickAddListId && !l.closed)) _quickAddListId = '';
  if (calState._soloList && calState._soloList !== '__none__' && !known(calState._soloList)) calState._soloList = '';
  if (_unschedFilter.list && !known(_unschedFilter.list)) _unschedFilter.list = '';
  _refreshQuickAddList();
  _syncListFilterAttr();
}

export function _listKey(ev) {
  const id = ev && ev.list_id;
  return id && _lists.some(l => l.id === id) ? id : '__none__';
}

export function _soloListId() {
  return calState._soloList && calState._soloList !== '__none__' ? calState._soloList : '';
}

export function _syncListFilterAttr() {
  const modal = document.getElementById('calendar-modal');
  if (!modal) return;
  const solo = _lists.find(l => l.id === _soloListId());
  if (solo) modal.dataset.listFilter = solo.name; else delete modal.dataset.listFilter;
}

export function _quickAddListHtml() {
  const lst = _lists.find(l => l.id === _quickAddListId);
  const glyph = svgIcon('funnel', { size: 12 });
  if (!lst) {
    return _lists.length ? `<button type="button" class="cal-quickadd-list" id="cal-quickadd-list" title="Put the new task in a list" aria-label="Pick a list for Quick add">${glyph}</button>` : '';
  }
  return `<span class="cal-quickadd-list cal-quickadd-list-set" id="cal-quickadd-list-chip">
    <button type="button" class="cal-quickadd-list-name" id="cal-quickadd-list" title="Change the list" aria-label="List ${_e(lst.name)}: change">${glyph}<span>${_e(lst.is_inbox ? 'Inbox' : lst.name)}</span></button>
    <button type="button" class="cal-quickadd-list-x" id="cal-quickadd-list-clear" title="No list" aria-label="Remove the list">${CLOSE_ICON}</button>
  </span>`;
}

function _quickAddListMenu(anchor) {
  document.querySelectorAll('.cal-list-menu').forEach(m => m.remove());
  const menu = document.createElement('div');
  menu.className = 'cal-list-menu';
  menu.setAttribute('role', 'menu');
  menu.innerHTML = _lists.filter(l => !l.closed).map(l =>
    `<button type="button" role="menuitemradio" aria-checked="${l.id === _quickAddListId ? 'true' : 'false'}" data-list="${_e(l.id)}"><span class="cal-filter-dot" style="background:${_e(l.color ? _cssColorSafe(l.color) : 'var(--border)')}"></span>${_e(l.is_inbox ? 'Inbox' : l.name)}</button>`).join('')
    + `<button type="button" role="menuitemradio" aria-checked="${_quickAddListId ? 'false' : 'true'}" data-list="">No list</button>`;
  document.body.appendChild(menu);
  menu.style.zIndex = String(topPortalZ());
  placeNear(anchor, menu, { align: 'end' });
  bindMenuDismiss(menu, () => menu.remove(), (e) => !menu.contains(e.target) && e.target !== anchor);
  menu.querySelector('button')?.focus();
  menu.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-list]');
    if (!btn) return;
    _quickAddListId = btn.dataset.list || '';
    menu.remove();
    _refreshQuickAddList();
    document.getElementById('cal-quickadd')?.focus();
  });
}

function _refreshQuickAddList() {
  const row = document.getElementById('cal-quickadd-row');
  if (!row) return;
  row.querySelector('#cal-quickadd-list-chip')?.remove();
  row.querySelector('.cal-quickadd-list')?.remove();
  row.insertAdjacentHTML('beforeend', _quickAddListHtml());
  _wireQuickAddList(row);
}

export function _wireQuickAddList(row) {
  const pick = row.querySelector('#cal-quickadd-list');
  if (pick) pick.addEventListener('click', (e) => { e.preventDefault(); _quickAddListMenu(pick); });
  row.querySelector('#cal-quickadd-list-clear')?.addEventListener('click', (e) => {
    e.preventDefault();
    _quickAddListId = '';
    _refreshQuickAddList();
  });
  const chip = row.querySelector('#cal-quickadd-list-chip, .cal-quickadd-list');
  const hint = row.querySelector('#cal-quickadd-hint');
  if (hint) hint.style.right = chip ? `${chip.offsetWidth + 18}px` : '';
}

export async function _syncCaldav(interactive) {
  try {
    const res = await fetch(`${API_BASE}/api/calendar/sync`, {
      method: 'POST', credentials: 'same-origin',
    });
    const data = await res.json().catch(() => ({}));
    if (interactive) return data;
    const changed = (data.calendars || 0) > 0 && ((data.events || 0) > 0 || (data.deleted || 0) > 0);
    if (changed) {
      calState._allEvents = {}; calState._fetchedRanges = [];
      Storage.remove(LS_KEY);
      await _fetchCalendars();
      _render();
    }
  } catch (e) {
    if (interactive) return { errors: [e.message || 'Sync failed'] };
  }
}


export function _taskChanged() {
  window.dispatchEvent(new CustomEvent('outis:todos-changed'));
}

function _taskUrl(todoId) { return `/items/${encodeURIComponent(todoId)}`; }

export async function _patchTask(todoId, body, { label = '', undo = null } = {}) {
  try {
    await todosRequest(_taskUrl(todoId), { method: 'PATCH', body });
  } catch (e) {
    uiModule.showToast?.(errorText(e, 'Could not change the task'), { duration: 4000 });
    if (calState._open) _render();
    return false;
  }
  _taskChanged();
  if (label && undo) {
    _showCalUndoToast(label, async () => {
      try { await todosRequest(_taskUrl(todoId), { method: 'PATCH', body: undo }); } catch (_) {}
      _taskChanged();
    });
  }
  return true;
}

export function _spanBody(ev) {
  if (ev.all_day) return { start: _firstDay(ev), due: _lastDay(ev), all_day: true };
  if (!ev.dtend || ev.dtend === ev.dtstart) return { start: '', due: ev.dtstart, all_day: false };
  return { start: ev.dtstart, due: ev.dtend, all_day: false };
}

export function _refuseRepeating(ev) {
  if (!_isRepeatingTask(ev)) return false;
  uiModule.showToast?.('Repeating task: open it to change its schedule', { duration: 4000 });
  return true;
}

export function _isoAt(day, minutes) {
  const hh = String(Math.floor(minutes / 60)).padStart(2, '0');
  const mm = String(minutes % 60).padStart(2, '0');
  return `${day}T${hh}:${mm}:00${_tzOffsetForDate(new Date(`${day}T${hh}:${mm}:00`))}`;
}

export async function _moveTask(ev, day, minutes = null) {
  if (_refuseRepeating(ev)) { if (calState._open) _render(); return false; }
  let body;
  if (ev.all_day && minutes === null) {
    const len = Math.round((Date.parse(_lastDay(ev) + 'T00:00:00Z') - Date.parse(_firstDay(ev) + 'T00:00:00Z')) / 86400000);
    if (day === _firstDay(ev)) return false;
    body = { start: day, due: _addDays(day, len), all_day: true };
  } else {
    const startMin = minutes !== null ? minutes : (_timeToMin(ev.dtstart) ?? 0);
    const newStart = _isoAt(day, startMin);
    if (!ev.all_day && Date.parse(newStart) === Date.parse(ev.dtstart)) return false;
    if (ev.all_day || !ev.dtend || ev.dtend === ev.dtstart) {
      body = ev.all_day ? { start: newStart, duration: '1h', all_day: false } : { start: '', due: newStart, all_day: false };
    } else {
      body = { start: newStart, due: _addMinutesToLocalIso(newStart, _eventDurationMinutes(ev)), all_day: false };
    }
  }
  return _patchTask(ev.todo_id, body, { label: 'Moved task', undo: _spanBody(ev) });
}

export async function _deleteTask(ev) {
  const name = ev.summary ? `"${ev.summary}"` : 'the task';
  const what = _isRepeatingTask(ev) ? `the repeating task ${name} (every occurrence)` : name;
  let out;
  try {
    out = await todosApi.deleteItem(ev.todo_id);
  } catch (e) {
    uiModule.showToast?.(errorText(e, 'Could not delete the task'), { duration: 4000 });
    return;
  }
  Object.keys(calState._allEvents).forEach(k => { if (calState._allEvents[k] && calState._allEvents[k].todo_id === ev.todo_id) delete calState._allEvents[k]; });
  _events = (_events || []).filter(e => !(e && e.todo_id === ev.todo_id));
  _taskChanged();
  if (calState._open) _render();
  todosApi.undoDelete(out, `Moved ${what} to the Trash`, () => _taskChanged());
}

export async function _clearTaskDate(ev) {
  if (_refuseRepeating(ev)) return;
  await _patchTask(ev.todo_id, { start: '', due: '' }, { label: 'Moved to Unscheduled', undo: _spanBody(ev) });
}

export const LS_KEY = 'outis-calendar-cache';
const LS_TTL = 10 * 60 * 1000;

export function _saveCache() {
  const data = {
    ts: Date.now(),
    calendars: calState._calendars,
    events: Object.values(calState._allEvents),
    ranges: calState._fetchedRanges,
  };
  Storage.setJSON(LS_KEY, data);
}

export function _loadCache() {
  try {
    const raw = Storage.get(LS_KEY);
    if (!raw) return false;
    const data = JSON.parse(raw);
    if (!data.ts || Date.now() - data.ts > LS_TTL) return false;
    if (data.calendars) calState._calendars = data.calendars;
    if (data.events) data.events.forEach(ev => { calState._allEvents[ev.uid] = ev; });
    return true;
  } catch (e) { return false; }
}
