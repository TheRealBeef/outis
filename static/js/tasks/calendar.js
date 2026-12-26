/** Calendar of dated tasks (month/week/year/agenda) + read-only subscribed layer. Entry: open / close / mount,
 * cache, boot, live refresh. */

import { renderLoading } from '../ui/widgets/panelStates.js';
import * as todosApi from './api.js';
import { _ds } from './calendarUtils.js';
import { liveWindow } from '../ui/window/liveWindow.js';
import { connected as liveConnected, covers as liveCovers } from '../ui/live.js';
import { calState } from './calendarState.js';
import {
  _completeFromCalendar, _fetchEvents, _fetchCalendars, _fetchLists, _saveCache, _loadCache,
} from './calendarData.js';
import {
  _today, _navStep, showCalendarState, _monthRange, _weekRange, _todayCount, _findEventByUid,
  _fetchEventByUid,
} from './calendarItems.js';
import {
  _markBadgeSeen, _updateBadge, _getModal, _calVisible, _render, closeCalendar,
} from './calendarRender.js';
import { _calUndoStack, _popAndRunCalUndo } from './calendarDrag.js';
import { _loadUnsched } from './calendarUnsched.js';
import { _calSettingsDlg } from './calendarSettings.js';
import { _closeTaskEditor, _discardFreshTask, _openTaskEditor } from './calendarEditor.js';
import { _startToolbarClock, _stopToolbarClock } from './calendarFormat.js';

if (typeof window !== 'undefined') {
  window.addEventListener('outis:cal-week-start', (e) => {
    if (e.source === 'calendar') return;
    calState._weekStartSun = e.detail === 'sun';
    if (calState._open) _render();
  });
}

if (typeof document !== 'undefined' && !window._calTaskCheckBound) {
  window._calTaskCheckBound = true;
  const _checkTarget = (e) => {
    const btn = e.target && e.target.closest ? e.target.closest('#calendar-modal .cal-task-check') : null;
    if (btn) e.stopPropagation();
    return btn;
  };
  ['pointerdown', 'mousedown', 'touchstart', 'dblclick'].forEach(type => document.addEventListener(type, _checkTarget, true));
  document.addEventListener('dragstart', (e) => { if (_checkTarget(e)) e.preventDefault(); }, true);
  document.addEventListener('click', (e) => {
    const btn = _checkTarget(e);
    if (!btn) return;
    e.preventDefault();
    if (btn.disabled) return;
    btn.disabled = true;
    btn.classList.add('is-done');
    const host = btn.closest('[data-uid]');
    const ev = host && _findEventByUid(host.dataset.uid);
    _completeFromCalendar(btn.dataset.todoId, (ev && ev.summary) || 'task', btn);
  }, true);
}
if (typeof window !== 'undefined' && !window._calUndoBound) {
  window._calUndoBound = true;
  document.addEventListener('keydown', (e) => {
    if (!(e.ctrlKey || e.metaKey) || e.key !== 'z' || e.shiftKey) return;
    const t = e.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return;
    if (!_calVisible() || !_calUndoStack.length) return;
    e.preventDefault();
    _popAndRunCalUndo();
  });
}

window.addEventListener('outis:todo-items-written', () => {
  if (calState._unschedOpen && calState._open) _loadUnsched();
});
window.addEventListener('outis:todo-lists-changed', async () => {
  if (!calState._open) return;
  await _fetchLists();
  window.dispatchEvent(new Event('calendar-refresh'));
  if (calState._unschedOpen) _loadUnsched();
});


async function openCalendar(options = {}) {
  const todos = await import('./index.js?v=20261027b9');
  await todos.openTodos({ view: 'calendar', preserveFocus: !!(options && options.preserveFocus) });
}

/** Mount Calendar view into Tasks window host. */
function mountCalendarView(host, options = {}) {
  const preserveFocus = !!(options && options.preserveFocus);
  _getModal(host);
  if (calState._open) {
    _startToolbarClock();
    _render();
    return;
  }
  calState._open = true;
  if (_todayCount() > 0) { _markBadgeSeen(); _updateBadge(); }
  else if (!calState._bootFetched) calState._seenOnFetch = true;
  if (!preserveFocus) {
    calState._currentDate = new Date();
    calState._selectedDay = _today();
    calState._view = 'month';
    calState._scrollToTodayOnOpen = true;
  }
  calState._scrollToSelectedDayOnRender = true;
  calState._escHandler = (e) => {
    if (!_calVisible()) return;
    if (e.defaultPrevented) return;
    const _t = e.target;
    const _host = document.getElementById('todos-modal');
    const _ours = _t === document.body || _t === document.documentElement
      || (_host && _host.contains(_t)) || _t?.closest?.('#cal-settings-panel, #cal-sched-pop');
    if (!_ours) return;
    if (e.key !== 'Escape') {
      const t = e.target;
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT'
          || t.isContentEditable || t.closest?.('#cal-sched-pop'))) return;
    }
    if (e.key === 'Escape') {
      if (_calSettingsDlg?.isOpen()) return;
      if (document.getElementById('cal-sched-pop')) return;
      if (calState._taskEditor) {
        e.preventDefault();
        e.stopImmediatePropagation();
        _closeTaskEditor();
        return;
      }
      if (document.querySelector('.cal-form')) {
        e.preventDefault();
        e.stopImmediatePropagation();
        _render();
        _navStep();
        return;
      }
      const t = e.target;
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) {
        t.blur();  // Escape in field leaves field, not window
        return;
      }
      closeCalendar();
    }
    else if (e.key === 'ArrowLeft' && calState._view !== 'agenda' && !document.querySelector('.cal-form')) document.getElementById('cal-prev')?.click();
    else if (e.key === 'ArrowRight' && calState._view !== 'agenda' && !document.querySelector('.cal-form')) document.getElementById('cal-next')?.click();
    else if (e.key === 't' || e.key === 'T') document.getElementById('cal-today')?.click();
  };
  document.addEventListener('keydown', calState._escHandler);
  _startToolbarClock();
  const body = document.getElementById('cal-body');
  if (body) {
    renderLoading(body);
  }
  calState._unschedLoaded = false;
  calState._fetchedRanges = [];
  _fetchCalendars().then(() => _render());
}

async function openCalendarTo(target) {
  await openCalendar({ preserveFocus: true });
  if (!target) return;
  try {
    await _fetchCalendars();
    const targetStr = String(target || '').trim();
    if (targetStr.startsWith('search:')) {
      calState._searchQuery = targetStr.slice('search:'.length).trim();
      const now = new Date();
      await _fetchEvents(`${now.getFullYear()}-01-01`, `${now.getFullYear() + 2}-01-01`);
      calState._currentDate = now;
      calState._selectedDay = _ds(now);
      calState._view = 'month';
      calState._scrollToSelectedDayOnRender = true;
      _render();
      return;
    }
    let dt = null;
    const isoMatch = /^\d{4}-\d{2}-\d{2}/.test(targetStr);
    if (isoMatch) {
      dt = new Date(targetStr);
    } else {
      if (targetStr.startsWith('todo:')) {
        const todoId = targetStr.slice(5).split('::')[0];
        let item = null;
        try { item = await todosApi.item(todoId); } catch (_) { item = null; }
        if (item && (!(item.start_day || item.day) || item.status !== 'open')) {
          await _openTaskEditor(item.id);
          return;
        }
      }
      const ev = await _fetchEventByUid(targetStr);
      if (ev && ev.dtstart) dt = new Date(ev.dtstart.length === 10 ? `${ev.dtstart}T00:00:00` : ev.dtstart);
      if (ev) calState._highlightEventUid = ev.uid;
    }
    if (dt && !isNaN(dt.getTime())) {
      calState._currentDate = new Date(dt);
      calState._selectedDay = _ds(dt);
      calState._view = 'month';
      calState._scrollToSelectedDayOnRender = true;
      const range = _monthRange(calState._currentDate);
      await _fetchEvents(range[0], range[1], true);
      _render();
    }
  } catch (e) { /* best-effort focus */ }
}

/** Unmount Calendar view. */
function unmountCalendarView() {
  if (!calState._open) return;
  calState._open = false;
  calState._seenOnFetch = false;
  _discardFreshTask(calState._taskEditor);
  calState._taskEditor = null;
  if (calState._escHandler) { document.removeEventListener('keydown', calState._escHandler); calState._escHandler = null; }
  _stopToolbarClock();
  _calUndoStack.length = 0;
}

function isCalendarOpen() {
  return _calVisible();
}

async function openCalendarView(view, target) {
  const normalizedView = String(view || '').trim().toLowerCase();
  if (['day', 'week', 'month', 'year', 'agenda'].includes(normalizedView)) {
    calState._view = normalizedView === 'day' ? 'week' : normalizedView;
  }
  const targetStr = String(target || '').trim();
  if (targetStr) {
    let dt = null;
    if (/^\d{4}-\d{2}(?:-\d{2})?/.test(targetStr)) {
      dt = new Date(targetStr.length === 7 ? `${targetStr}-01T00:00:00` : targetStr);
    } else {
      const parsed = Date.parse(targetStr);
      if (!Number.isNaN(parsed)) dt = new Date(parsed);
    }
    if (dt && !Number.isNaN(dt.getTime())) {
      calState._currentDate = dt;
      calState._selectedDay = _ds(dt);
      calState._scrollToSelectedDayOnRender = true;
    }
  }
  await openCalendar({ preserveFocus: true });
  try {
    await _fetchCalendars();
    const range = calState._view === 'year'
      ? [`${calState._currentDate.getFullYear()}-01-01`, `${calState._currentDate.getFullYear() + 1}-01-01`]
      : calState._view === 'week'
        ? _weekRange(calState._currentDate)
        : _monthRange(calState._currentDate);
    await _fetchEvents(range[0], range[1], true);
    _render();
  } catch (e) {}
}

(async () => {
  _loadCache();
  _updateBadge();
  try {
    await _fetchCalendars();
    _saveCache();
    const [s, e] = _monthRange(new Date());
    await _fetchEvents(s, e);
    _saveCache();
  } catch (e) {}
  calState._bootFetched = true;
  _updateBadge();
})();

let _todosRefreshTimer = null;
function _scheduleTodosRefresh() {
  clearTimeout(_todosRefreshTimer);
  _todosRefreshTimer = setTimeout(() => window.dispatchEvent(new Event('calendar-refresh')), 80);
}
window.addEventListener('outis:todos-changed', async () => {
  const lists = calState._open ? _fetchLists() : null;
  _scheduleTodosRefresh();
  if (lists) await lists;
  if (calState._unschedOpen && calState._open) _loadUnsched();
});
window.addEventListener('outis:todo-items-written', _scheduleTodosRefresh);

function _refetchShownRange() {
  calState._fetchedRanges = [];
  const range = (calState._view === 'year')
    ? [`${calState._currentDate.getFullYear()}-01-01`, `${calState._currentDate.getFullYear() + 1}-01-01`]
    : (calState._view === 'week') ? _weekRange(calState._currentDate) : _monthRange(calState._currentDate);
  _fetchEvents(range[0], range[1], /*force*/ true)
    .then(() => { if (calState._open) _render(); _updateBadge(); })
    .catch(() => {});
}

window.addEventListener('calendar-refresh', () => {
  calState._fetchGen++;
  calState._allEvents = {};
  _refetchShownRange();
});

liveWindow('tasks', ['calendar', 'tasks'], () => {
  if (!calState._open) return;
  window.dispatchEvent(new Event('calendar-refresh'));
  if (calState._unschedOpen) _loadUnsched();
}, { root: () => calState._modal, dirty: () => !!calState._modal?.querySelector('.cal-form') });

let _lastVisRefetchAt = 0;
const _VIS_REFETCH_MIN_MS = 10 * 1000;
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState !== 'visible' || liveCovers()) return;
  const now = Date.now();
  if (now - _lastVisRefetchAt < _VIS_REFETCH_MIN_MS) return;
  _lastVisRefetchAt = now;
  _refetchShownRange();
});

window.addEventListener('focus', () => {
  if (liveConnected()) return;
  const now = Date.now();
  if (now - _lastVisRefetchAt < _VIS_REFETCH_MIN_MS) return;
  _lastVisRefetchAt = now;
  _refetchShownRange();
});


const calendarModule = { openCalendar, openCalendarTo, openCalendarView, closeCalendar, isCalendarOpen, mountCalendarView, unmountCalendarView, showCalendarState };
export { openCalendar, openCalendarTo, openCalendarView, closeCalendar, isCalendarOpen, mountCalendarView, unmountCalendarView, showCalendarState };
export default calendarModule;
