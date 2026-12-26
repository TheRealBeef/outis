/** Calendar items: in-window Back state, ranges, colours, event lookup, per-item menu. */

import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { bindMenuDismiss } from '../ui/window/escMenuStack.js';
import * as todosApi from './api.js';
import { _trashIcon, _isCalBgImage, _calBgImageUrl, _cssUrlEscape, _calReadableTextColor, _ds, _firstDay, _lastDay } from './calendarUtils.js';
import { fmtDate } from '../ui/widgets/fmtTime.js';
import { pushView } from '../ui/window/viewHistory.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { esc as _e } from '../ui/widgets/escape.js';
import Storage from '../ui/boot/storage.js';
import { placeNear } from '../ui/widgets/placement.js';
import { calState } from './calendarState.js';
import { API_BASE, _events, _isTodo, _deleteTask, _clearTaskDate, _saveCache } from './calendarData.js';
import { _render, _eventVisible } from './calendarRender.js';
import { _openSchedulePicker } from './calendarUnsched.js';
import { _showEventForm, _discardFreshTask, _openTaskEditor, _showEventDetails } from './calendarEditor.js';
import { _fmtTime } from './calendarFormat.js';


export function _today() { return _ds(new Date()); }

const _CAL_MODES = ['month', 'week', 'year', 'agenda'];
function _calState(extra = null) {
  return { v: 'calendar', mode: calState._view, date: _ds(calState._currentDate), day: calState._selectedDay || null, ...(extra || {}) };
}
export function _navStep(extra = null) { if (calState._open) pushView('tasks', _calState(extra)); }

/** Show a _calState() view; false when its item is gone. */
export async function showCalendarState(st = {}) {
  const ed = calState._taskEditor;
  calState._taskEditor = null;
  _discardFreshTask(ed);
  calState._selectedWeekSlot = null;
  calState._searchQuery = '';
  if (_CAL_MODES.includes(st.mode) && /^\d{4}-\d{2}-\d{2}$/.test(st.date || '')) {
    calState._view = st.mode;
    calState._currentDate = new Date(st.date + 'T00:00:00');
    calState._selectedDay = st.day || null;
  } else {
    calState._view = 'month';
    calState._currentDate = new Date();
    calState._selectedDay = _today();
  }
  calState._scrollToSelectedDayOnRender = true;
  if (calState._open) _render();
  if (st.task) {
    try { await todosApi.item(st.task); } catch (_) { return false; }
    await _openTaskEditor(st.task);
    return !!calState._taskEditor;
  }
  if (st.ev) {
    const ev = _findEventByUid(st.ev) || await _fetchEventByUid(st.ev).catch(() => null);
    if (!ev) return false;
    _showEventDetails(ev);
  }
  return true;
}

export function _whenText(ev) {
  if (ev.all_day) {
    const last = _lastDay(ev);
    return last > _firstDay(ev) ? `All day · until ${fmtDate(last)}` : 'All day';
  }
  if (!ev.dtend || ev.dtend === ev.dtstart) return _fmtTime(ev.dtstart);
  return _fmtTime(ev.dtstart) + ' – ' + _fmtTime(ev.dtend);
}

export function _monthRange(d) {
  const y = d.getFullYear(), m = d.getMonth();
  const first = new Date(y, m, 1);
  const dow = calState._weekStartSun ? first.getDay() : (first.getDay() + 6) % 7;
  const gs = new Date(y, m, 1 - dow);
  const ge = new Date(gs); ge.setDate(gs.getDate() + 42);
  return [_ds(gs), _ds(ge)];
}

export function _weekRange(d) {
  const dow = calState._weekStartSun ? d.getDay() : (d.getDay() + 6) % 7;
  const s = new Date(d); s.setDate(d.getDate() - dow);
  const e = new Date(s); e.setDate(s.getDate() + 7);
  return [_ds(s), _ds(e)];
}

export function _eventsForDay(dateStr) {
  return _events.filter(e => _eventVisible(e) && _firstDay(e) <= dateStr && _lastDay(e) >= dateStr);
}

export function _adjustDayDrawerForSelection(body, dateStr) {
  const events = _eventsForDay(dateStr);
  if (!body) return false;
  if (!events.length) {
    const wasCalendarFull = body.classList.contains('cal-calendar-full');
    const wasEventsFull = body.classList.contains('cal-events-full');
    const hadExplicitHeight = body.style.getPropertyValue('--cal-detail-h') !== '';
    body.classList.remove('cal-events-full');
    body.classList.add('cal-calendar-full');
    body.style.removeProperty('--cal-detail-h');
    Storage.remove('outis.cal.detailH');
    Storage.set('outis.cal.splitSnap', 'calendar');
    return !wasCalendarFull || wasEventsFull || hadExplicitHeight;
  }
  const detail = body.querySelector('.cal-day-detail');
  const snappedClosed = body.classList.contains('cal-calendar-full');
  const draggedClosed = !!detail && detail.getBoundingClientRect().height <= 48;
  if (!snappedClosed && !draggedClosed) return false;

  const viewportHeight = window.visualViewport?.height || window.innerHeight;
  const eventRows = Math.min(events.length, 3);
  const usefulHeight = Math.max(160, 116 + eventRows * 44);
  const targetHeight = Math.min(280, usefulHeight, Math.max(160, Math.floor(viewportHeight * 0.46)));
  body.classList.remove('cal-calendar-full');
  body.style.setProperty('--cal-detail-h', `${targetHeight}px`);
  Storage.remove('outis.cal.splitSnap');
  Storage.set('outis.cal.detailH', String(targetHeight));
  return true;
}

const _CAL_HEX_RE = /^#[0-9a-fA-F]{3,8}$/;
export function _cssColorSafe(value) {
  const v = String(value || '');
  return /^[#\w\s(),.%-]+$/.test(v) ? v : 'var(--accent)';
}

const _CAL_DEFAULT_COLOR = 'var(--accent)';
export function _calColor(ev) {
  if (_isCalBgImage(ev.color)) {
    const c = calState._calendars.find(c => c.href === ev.calendar_href);
    return c?.color || _CAL_DEFAULT_COLOR;
  }
  if (ev.color && !ev.color.startsWith('<') && (!_isTodo(ev) || _CAL_HEX_RE.test(ev.color))) return _cssColorSafe(ev.color);
  const c = calState._calendars.find(c => c.href === ev.calendar_href);
  return c?.color || _CAL_DEFAULT_COLOR;
}

export function _calEventFg(ev) {
  return _calReadableTextColor(_calColor(ev));
}

// Extra row style for custom BG image; '' otherwise.
export function _calItemBgStyle(ev) {
  if (!_isCalBgImage(ev.color)) return '';
  const url = _calBgImageUrl(ev.color);
  return `background-image: linear-gradient(color-mix(in srgb, var(--bg) 70%, transparent), color-mix(in srgb, var(--bg) 70%, transparent)), url('${_cssUrlEscape(url)}'); background-size: cover; background-position: center;`;
}

export function _todayCount() {
  return _eventsForDay(_today()).length;
}

export function _findEventByUid(uid) {
  return calState._allEvents[uid] || _events.find(e => e && e.uid === uid) || null;
}

export function _eventSourceHtml(ev) {
  if (!ev) return '';
  if (ev.source_email_uid && ev.source_email_folder) {
    const href = `#email=${encodeURIComponent(ev.source_email_folder)}:${encodeURIComponent(ev.source_email_uid)}`;
    return `<a class="cal-event-source cal-event-source-email" href="${_e(href)}" title="Open source email" aria-label="Open source email">${svgIcon('mail', { size: 12 })}</a>`;
  }
  if (_isTodo(ev) || !calState._calendars.length) return '';
  const cal = calState._calendars.find(c => c.href === ev.calendar_href);
  const name = ev.calendar || cal?.name || '';
  if (!name) return '';
  return `<span class="cal-event-source" title="${_e(name)}" aria-label="${_e(name)}">${_e(name.trim().charAt(0).toUpperCase())}</span>`;
}

export async function _fetchEventByUid(uid, { force = false } = {}) {
  const id = String(uid || '').trim();
  if (!id) return null;
  const existing = _findEventByUid(id);
  if (existing && !force) return existing;
  if (id.startsWith('todo:')) {
    try {
      const item = await todosApi.item(id.slice(5).split('::')[0]);
      const day = item.start_day || item.day;
      return day ? { uid: `todo:${item.id}`, todo_id: item.id, is_todo: true, dtstart: day, all_day: true } : null;
    } catch (_) { return null; }
  }
  try {
    const res = await fetch(`${API_BASE}/api/calendar/events/${encodeURIComponent(id)}`, { credentials: 'same-origin' });
    if (!res.ok) return null;
    const data = await res.json();
    const ev = data && data.event;
    if (ev && ev.uid) {
      calState._allEvents[ev.uid] = ev;
      if (typeof _saveCache === 'function') _saveCache();
      return ev;
    }
  } catch (_) {}
  return null;
}

async function _confirmAndDeleteEvent(ev) {
  if (!ev || !_isTodo(ev)) return;
  await _deleteTask(ev);
}

export const _calIcon = svgIcon('calendar-days', { size: 12 });
export const _unschedIcon = svgIcon('list', { size: 12 });

export function _wireQuickDelete(body) {
  body.querySelectorAll('.cal-event-more').forEach(btn => {
    btn.addEventListener('click', (e) => {
      const uid = btn.dataset.uid;
      if (!uid) return;
      e.stopPropagation();
      const ev = _findEventByUid(uid);
      if (!ev) return;
      _showEventMoreMenu(ev, btn);
    });
  });
}

function _showEventMoreMenu(ev, anchor) {
  document.querySelectorAll('.cal-event-dropdown').forEach(d => { if (typeof d._dismiss === 'function') d._dismiss(); else d.remove(); });
  const dropdown = document.createElement('div');
  dropdown.className = 'cal-event-dropdown';
  dropdown.setAttribute('role', 'menu');
  let closeMenu = () => dropdown.remove();
  const rect = anchor.getBoundingClientRect();
  dropdown.style.cssText = `position:fixed;z-index:${topPortalZ()};min-width:180px;background:var(--panel,var(--bg));border:1px solid var(--border);border-radius:8px;box-shadow:0 8px 24px rgba(0,0,0,0.3);padding:4px;font-size:var(--text-sm);top:${rect.bottom + 4}px;left:0px;visibility:hidden;`;

  const _item = (icon, label, onClick, danger) => {
    const it = document.createElement('button');
    it.type = 'button';
    it.setAttribute('role', 'menuitem');
    it.className = 'dropdown-item-compact' + (danger ? ' dropdown-item-danger' : '');
    it.innerHTML = `<span class="dropdown-icon">${icon}</span><span>${label}</span>`;
    it.addEventListener('click', (e) => { e.stopPropagation(); onClick(); });
    return it;
  };

  const _editIcon = svgIcon('square-pen', { size: 12 });

  if (!_isTodo(ev)) {
    dropdown.appendChild(_item(_editIcon, 'Details', () => { closeMenu(); _showEventForm(ev); }));
  } else {
    dropdown.appendChild(_item(_editIcon, 'Edit', () => {
      closeMenu();
      _showEventForm(ev);
    }));
    dropdown.appendChild(_item(_calIcon, 'Schedule…', () => { closeMenu(); _openSchedulePicker(ev, anchor); }));
    dropdown.appendChild(_item(_unschedIcon, 'Clear date', () => { closeMenu(); _clearTaskDate(ev); }));
    dropdown.appendChild(_item(_trashIcon, 'Move to Trash', async () => {
      closeMenu();
      await _confirmAndDeleteEvent(ev);
    }, true));
  }

  document.body.appendChild(dropdown);
  dropdown._anchorRect = rect;
  placeNear(rect, dropdown, { align: 'end' });
  dropdown.style.visibility = '';
  closeMenu = bindMenuDismiss(dropdown, () => dropdown.remove(), (ev2) => !dropdown.contains(ev2.target) && ev2.target !== anchor);
  dropdown.querySelector('button')?.focus();
}
