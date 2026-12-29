/** Calendar render: badge, view root, close, quick-add hints, render dispatch, header + filters. */

import { errorText, makeActivatable } from '../ui/widgets/panelStates.js';
import { fmtDate } from '../ui/widgets/fmtTime.js';
import { updateCalendarBadge, markCalendarBadgeSeen } from './calendarBadge.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { esc as _e } from '../ui/widgets/escape.js';
import { calState } from './calendarState.js';
import {
  _events, _hiddenCals, _lists, _hiddenLists, _isTodo, _prefetchAdjacent, _calendarsError,
  _listKey, _syncListFilterAttr, _quickAddListHtml,
} from './calendarData.js';
import { _today, _cssColorSafe, _todayCount, _unschedIcon, _wireQuickDelete } from './calendarItems.js';
import { _renderMonth, _renderAgenda, _renderYear, _dayDetailHTML } from './calendarViews.js';
import { _renderWeek } from './calendarWeek.js';
import { _renderUnsched } from './calendarUnsched.js';
import { _showEventForm } from './calendarEditor.js';
import { _nowClock, _updateToolbarClock } from './calendarFormat.js';


export const _markBadgeSeen = markCalendarBadgeSeen;
export function _updateBadge() {
  const n = _todayCount();
  if (calState._seenOnFetch && calState._bootFetched) {
    calState._seenOnFetch = false;
    if (calState._open && n > 0) _markBadgeSeen();
  }
  updateCalendarBadge(n);
}


export function _getModal(host) {
  if (calState._modal && host && calState._modal.parentElement !== host) host.appendChild(calState._modal);
  if (calState._modal) return calState._modal;
  calState._modal = document.createElement('div');
  calState._modal.id = 'calendar-modal';
  calState._modal.className = 'cal-embed';
  calState._modal.innerHTML = `
    <div class="cal-modal-content">
      <div class="cal-shell">
        <div class="modal-body" id="cal-body"></div>
        <aside class="cal-unsched" id="cal-unsched" aria-label="Unscheduled tasks" hidden></aside>
      </div>
    </div>`;
  (host || document.body).appendChild(calState._modal);
  return calState._modal;
}

export function _calVisible() {
  return !!(calState._open && calState._modal && calState._modal.isConnected && calState._modal.getClientRects().length);
}


const _QA_HINT_EXAMPLES = [
  'return home to Ithaca 13:00 tmrw',
  'dinner with Penelope Fri 20:00',
  'coffee with Athena Sat 09:00',
  'call Telemachus tomorrow morning',
  'dentist appointment 15:00 next Tuesday',
  'finish the wooden horse by Friday EOD',
  'gym 07:00 every weekday',
  'flight to Athens Sunday 06:30',
  'crew muster 10:00 daily',
  'council on Ithaca Monday 14:00',
];
const _QA_HINT_SHORT = ['gym 07:00 weekdays', 'lunch Fri 13:00', 'dentist Tue 15:00', 'call Ithaca 09:00'];
export function _initQuickAddHintCycle() {
  const span = document.getElementById('qa-hint-example');
  if (!span) return;
  let pool = _QA_HINT_EXAMPLES;
  try { if (window.matchMedia('(max-width: 600px)').matches) pool = _QA_HINT_SHORT; } catch (_) { /* keep full list */ }
  const idx = Math.floor(Math.random() * pool.length);
  span.textContent = pool[idx];
}
function _saveQuickAddState() {
  const el = document.getElementById('cal-quickadd');
  if (!el || document.activeElement !== el) { calState._qaPendingRestore = null; return; }
  calState._qaPendingRestore = {
    value: el.value,
    selStart: el.selectionStart,
    selEnd: el.selectionEnd,
  };
}
export function _qaTyping() {
  const el = document.getElementById('cal-quickadd');
  if (!el || document.activeElement !== el) return false;
  if (!window.matchMedia?.('(pointer: coarse)').matches && !calState._qaSubmitting) { _saveQuickAddState(); return false; }
  return true;
}

export function _updateDaySearchResults() {
  const dayDetail = document.querySelector('.cal-day-detail');
  if (!dayDetail) { _render(); return; }
  if (calState._searchQuery && !calState._selectedDay) calState._selectedDay = _today();
  const ds = calState._selectedDay || _today();
  const tmp = document.createElement('div');
  tmp.innerHTML = _dayDetailHTML(ds);
  const fresh = tmp.querySelector('.cal-day-detail');
  if (!fresh) return;
  const keep = dayDetail.querySelector('.cal-search-wrap');
  [...dayDetail.children].forEach(c => { if (c !== keep) c.remove(); });
  [...fresh.children].forEach(c => {
    if (!c.classList.contains('cal-search-wrap')) dayDetail.appendChild(c);
  });
  dayDetail.querySelectorAll('.cal-event-item').forEach(it => {
    makeActivatable(it);
    it.addEventListener('click', (e) => {
      if (e.target.closest('.cal-event-more, .cal-event-source, a[href]')) return;
      const ev = _events.find(x => x.uid === it.dataset.uid);
      if (ev) _showEventForm(ev);
    });
  });
  dayDetail.querySelector('#cal-add-day')?.addEventListener('click', () => _showEventForm(null, calState._selectedDay));
  _wireQuickDelete(dayDetail);
}

export function _zoomView(direction) {
  const chain = ['year', 'month', 'week'];
  const idx = chain.indexOf(calState._view);
  if (idx < 0) return;
  const next = idx + direction;
  if (next < 0 || next >= chain.length) return;
  calState._view = chain[next];
  _render();
}

export let _renderToken = 0;
export function _isStaleRender(t) { return t !== _renderToken; }

export function _render() {
  if (_qaTyping()) { calState._renderPending = true; return; }
  if (calState._taskEditor) { _renderUnsched(); return; }
  _renderToken++;
  _renderUnsched();
  _syncListFilterAttr();
  if (calState._searchQuery && (calState._view === 'month' || calState._view === 'week') && !calState._selectedDay) {
    calState._selectedDay = _today();
  }
  if (calState._view === 'agenda') _renderAgenda();
  else if (calState._view === 'year') _renderYear();
  else if (calState._view === 'week') _renderWeek();
  else _renderMonth();
  setTimeout(() => _prefetchAdjacent(), 200);
  _updateToolbarClock();
}

let _calKbFocusDay = null;
export function _wireDayCellKeyboard(body) {
  const cells = [...body.querySelectorAll('.cal-day')].filter(c => c.dataset.date);
  if (!cells.length) return;
  const current = cells.find(c => c.dataset.date === calState._selectedDay)
    || cells.find(c => c.classList.contains('cal-today'))
    || cells.find(c => !c.classList.contains('cal-other')) || cells[0];
  cells.forEach((cell, i) => {
    cell.tabIndex = cell === current ? 0 : -1;
    const n = cell.querySelectorAll('.cal-event-row').length;
    const label = fmtDate(cell.dataset.date, { weekday: 'long', month: 'long', year: true });
    cell.setAttribute('aria-label', `${label || cell.dataset.date}${n ? `, ${n} event${n === 1 ? '' : 's'}` : ''}`);
    cell.addEventListener('keydown', (e) => {
      if (e.target !== cell || e.altKey || e.ctrlKey || e.metaKey) return;
      const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key];
      if (step) {
        e.preventDefault(); e.stopPropagation();
        const next = cells[i + step];
        if (next) { cell.tabIndex = -1; next.tabIndex = 0; next.focus(); }
        return;
      }
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault(); e.stopPropagation();
        _calKbFocusDay = cell.dataset.date;
        cell.click();
      }
    });
  });
  if (_calKbFocusDay) {
    const again = cells.find(c => c.dataset.date === _calKbFocusDay);
    _calKbFocusDay = null;
    if (again) { cells.forEach(c => { c.tabIndex = c === again ? 0 : -1; }); again.focus({ preventScroll: true }); }
  }
}


function _isoWeekNumber(d) {
  const tgt = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  tgt.setDate(tgt.getDate() + 3 - ((tgt.getDay() + 6) % 7));
  const yearStart = new Date(tgt.getFullYear(), 0, 1);
  return Math.ceil(((tgt - yearStart) / 86400000 + 1) / 7);
}

export function _headerHTML() {
  const weekSuffix = calState._view === 'week'
    ? ` <span class="cal-week-no">W${_isoWeekNumber(calState._currentDate)}</span>`
    : '';
  return `<div class="cal-toolbar">
    <div class="cal-toolbar-nav">
      ${calState._view === 'agenda' ? '' : '<button class="cal-nav cal-toolbar-arrow" id="cal-prev" title="Previous" aria-label="Previous"><span class="cal-toolbar-arrow-glyph" aria-hidden="true">&lsaquo;</span></button>'}
      <button class="cal-nav cal-today-btn" id="cal-today" title="Go to today (T)" aria-label="Go to today"><span class="cal-today-full">Go to today</span><span class="cal-today-short" aria-hidden="true">Today</span></button>
      <span class="cal-title">${calState._view === 'agenda' ? 'Upcoming' : fmtDate(calState._currentDate, { day: false, month: 'long', year: true })}${weekSuffix}<span class="cal-toolbar-clock" id="cal-toolbar-clock">${_e(_nowClock())}</span></span>
      ${calState._view === 'agenda' ? '' : '<button class="cal-nav cal-toolbar-arrow" id="cal-next" title="Next" aria-label="Next"><span class="cal-toolbar-arrow-glyph" aria-hidden="true">&rsaquo;</span></button>'}
    </div>
    <div class="cal-toolbar-right">
      <div class="cal-view-toggle">
        ${['week', 'month', 'year', 'agenda'].map(v =>
          `<button class="cal-view-btn${calState._view === v ? ' active' : ''}" data-view="${v}">${v[0].toUpperCase() + v.slice(1)}</button>`
        ).join('')}
      </div>
      <button class="cal-nav cal-more-btn" id="cal-more" type="button" title="More calendar actions" aria-label="More calendar actions" aria-haspopup="menu">${svgIcon('ellipsis', { size: 13 })}</button>
      <button class="cal-nav" id="cal-settings" title="Calendar settings">${svgIcon('settings', { size: 13 })}</button>
      <button class="cal-nav${window._calSyncing ? ' cal-syncing' : ''}${window._calSyncDone ? ' cal-sync-done' : ''}" id="cal-sync" title="Refresh from database">${window._calSyncDone ? svgIcon('check', { size: 13 }) : svgIcon('arrow-right-left', { size: 13 })}</button>
      ${_filtersToggleHTML()}
      <button class="cal-nav cal-unsched-toggle${calState._unschedOpen ? ' active' : ''}" id="cal-unsched-toggle" type="button" aria-pressed="${calState._unschedOpen ? 'true' : 'false'}" aria-controls="cal-unsched" title="Undated tasks: drag one onto a day or a time">${_unschedIcon}<span>Unscheduled</span></button>
      <button class="cal-add-btn cal-add-btn-text" id="cal-add" title="New task"><span class="cal-add-plus">+</span><span class="cal-add-label">New</span></button>
    </div>
  </div>
  <div class="cal-quickadd-row" id="cal-quickadd-row">
    <input
      type="text"
      id="cal-quickadd"
      class="cal-quickadd-input"
      placeholder=" "
      autocomplete="off"
    />
    <span class="cal-quickadd-hint" id="cal-quickadd-hint" aria-hidden="true"><span class="qa-hint-accent">+ Quick add</span><span class="qa-hint-separator">-</span><span class="qa-hint-example" id="qa-hint-example">return home to Ithaca 13:00 tmrw</span>${svgIcon('corner-down-left', { size: 12, cls: 'qa-hint-enter' })}</span>
    <span class="cal-quickadd-chip" id="cal-quickadd-chip" hidden></span>
    <span class="cal-quickadd-status" id="cal-quickadd-status"></span>
    ${_quickAddListHtml()}
  </div>`;
}

function _filtersData() {
  let calFilters = '';
  if (calState._calendars.length) {
    calFilters = calState._calendars.map(c => {
      const off = _hiddenCals.has(c.href);
      return `<label class="cal-filter-item${off ? ' cal-filter-off' : ''}" data-href="${_e(c.href)}" title="Subscribed calendar (read-only)">
        <span class="cal-filter-dot" style="background:${_e(_cssColorSafe(c.color))}"></span>${_e(c.name)}</label>`;
    }).join('');
    const off = _hiddenCals.has('todos');
    calFilters += `<label class="cal-filter-item cal-filter-todos${off ? ' cal-filter-off' : ''}" data-href="todos">
      <span class="cal-filter-dot cal-filter-todo-dot"></span>Tasks</label>`;
  }
  let listFilters = '';
  const presentLists = new Set(_events.filter(_isTodo).map(_listKey));
  if (calState._soloList && (calState._soloList === '__none__' || _lists.some(l => l.id === calState._soloList))) presentLists.add(calState._soloList);
  const listOff = (key) => (calState._soloList ? key !== calState._soloList : _hiddenLists.has(key));
  if ([...presentLists].some(k => k !== '__none__')) {
    listFilters = _lists.filter(l => presentLists.has(l.id)).map(l => {
      const off = listOff(l.id);
      return `<label class="cal-filter-item cal-filter-list${off ? ' cal-filter-off' : ''}" data-list="${_e(l.id)}">
        <span class="cal-filter-dot" style="background:${_e(l.color ? _cssColorSafe(l.color) : 'var(--border)')}"></span>${_e(l.is_inbox ? 'Inbox' : l.name)}</label>`;
    }).join('');
    if (presentLists.has('__none__')) {
      const off = listOff('__none__');
      listFilters += `<label class="cal-filter-item cal-filter-list${off ? ' cal-filter-off' : ''}" data-list="__none__">
        <span class="cal-filter-dot"></span>No list</label>`;
    }
  }
  return { calFilters, listFilters };
}

function _calNoticeHTML() {
  if (!_calendarsError) return '';
  return `<div class="cal-notice" role="status">${_e(errorText(typeof _calendarsError === 'string' ? new Error(_calendarsError) : _calendarsError, 'Subscribed calendars could not be loaded.'))}
    <button type="button" class="cal-btn" id="cal-notice-retry">Retry</button></div>`;
}

function _filtersToggleHTML() {
  const { calFilters, listFilters } = _filtersData();
  const n = _filterChipCount(calFilters, listFilters);
  if (n < 2) return '';
  const glyph = svgIcon(calState._filtersCollapsed ? 'chevron-right' : 'chevron-down', { size: 10 });
  const label = calFilters ? 'Filters' : 'Lists';
  return `<button class="cal-filter-toggle" id="cal-filter-toggle" aria-expanded="${calState._filtersCollapsed ? 'false' : 'true'}" title="${calState._filtersCollapsed ? `Show ${label.toLowerCase()}` : `Hide ${label.toLowerCase()}`}"><span class="cal-filter-toggle-glyph" aria-hidden="true">${glyph}</span><span>${label} (${n})</span></button>`;
}

function _filterChipCount(calFilters, listFilters) {
  return ((calFilters + listFilters).match(/class="cal-filter-item/g) || []).length;
}

export function _filtersRowHTML() {
  const notice = _calNoticeHTML();
  if (calState._filtersCollapsed) return notice;
  const { calFilters, listFilters } = _filtersData();
  if (_filterChipCount(calFilters, listFilters) < 2) return notice;
  const sepHtml = '<span class="tab-ovf-sep" aria-hidden="true" style="opacity:max(0.3, var(--dim-min));margin:0 4px">·</span>';
  const parts = [calFilters, listFilters].filter(Boolean);
  return `<div class="cal-filters">${parts.join(sepHtml)}</div>${notice}`;
}

export function _eventVisible(e) {
  if (_hiddenCals.has(e.calendar_href)) return false;
  if (_isTodo(e) && (calState._soloList ? _listKey(e) !== calState._soloList : (_hiddenLists.size && _hiddenLists.has(_listKey(e))))) return false;
  return true;
}

export function _dragAttr(ev) {
  return _isTodo(ev) ? ' draggable="true"' : '';
}

export async function closeCalendar() {
  if (!calState._open) return;
  const todos = await import('./index.js?v=20261027b9');
  todos.closeTodos();
}
