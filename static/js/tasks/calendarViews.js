/** Calendar month, agenda and year views; shared day-detail HTML; event highlight / selected-day scroll. */

import { emptyHtml } from '../ui/widgets/panelStates.js';
import { openSettingsPage } from '../settings/toolSettings.js';
import { WEEKDAYS, WEEKDAYS_SUN, MON_SHORT, _moreIcon, _ds, _localDateOf, _firstDay, _lastDay } from './calendarUtils.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { esc as _e } from '../ui/widgets/escape.js';
import { clamp } from '../ui/widgets/placement.js';
import { calState } from './calendarState.js';
import { _events, _isTodo, _taskCheckHtml, _isRepeatingTask, _fetchEvents } from './calendarData.js';
import {
  _today, _navStep, _whenText, _monthRange, _eventsForDay, _adjustDayDrawerForSelection, _calColor,
  _calEventFg, _calItemBgStyle, _eventSourceHtml, _wireQuickDelete,
} from './calendarItems.js';
import {
  _updateBadge, _qaTyping, _renderToken, _isStaleRender, _render, _headerHTML, _filtersRowHTML,
  _eventVisible, _dragAttr, closeCalendar,
} from './calendarRender.js';
import { _wireAll } from './calendarWire.js';
import { _showEventForm } from './calendarEditor.js';
import { _fmtDate, _fmtTime, _locHTML } from './calendarFormat.js';


export async function _renderMonth() {
  const body = document.getElementById('cal-body');
  if (!body) return;
  const _tk = _renderToken;
  const [rs, re] = _monthRange(calState._currentDate);
  await _fetchEvents(rs, re);
  if (_isStaleRender(_tk)) return;
  const today = _today();
  const y = calState._currentDate.getFullYear(), m = calState._currentDate.getMonth();

  const slideClass = calState._slideDir > 0 ? ' cal-slide-in-right' : calState._slideDir < 0 ? ' cal-slide-in-left' : '';
  calState._slideDir = 0;
  let h = _headerHTML() + _filtersRowHTML() + `<div class="cal-grid${slideClass}">`;
  h += '<div class="cal-week-headers">';
  for (const wd of (calState._weekStartSun ? WEEKDAYS_SUN : WEEKDAYS)) h += `<div class="cal-weekday">${wd}</div>`;
  h += '</div>';

  const first = new Date(y, m, 1);
  const dow = calState._weekStartSun ? first.getDay() : (first.getDay() + 6) % 7;
  const gs = new Date(y, m, 1 - dow);

  const multiDay = _events.filter(e => _eventVisible(e) && _lastDay(e) > _firstDay(e));
  const multiUids = new Set(multiDay.map(e => e.uid));

  const weeks = Math.ceil((dow + new Date(y, m + 1, 0).getDate()) / 7);
  for (let row = 0; row < weeks; row++) {
    const rowStartCd0 = new Date(gs); rowStartCd0.setDate(gs.getDate() + row * 7);
    const rowEndCd0 = new Date(gs); rowEndCd0.setDate(gs.getDate() + row * 7 + 6);
    const rowStart0 = _ds(rowStartCd0);
    const rowEnd0 = _ds(rowEndCd0);
    const barsInRow = multiDay.filter(md => !(_lastDay(md) < rowStart0 || _firstDay(md) > rowEnd0)).length;
    h += `<div class="cal-week-row" style="--bars:${barsInRow}">`;
    for (let col = 0; col < 7; col++) {
      const i = row * 7 + col;
      const cd = new Date(gs); cd.setDate(gs.getDate() + i);
      const d = _ds(cd);
      const isOther = cd.getMonth() !== m;
      const singles = _eventsForDay(d).filter(e => !multiUids.has(e.uid));
      const isWeekend = cd.getDay() === 0 || cd.getDay() === 6;
      const cls = 'cal-day' + (isOther ? ' cal-other' : '') + (isWeekend ? ' cal-weekend' : '') + (!singles.length ? ' cal-empty-day' : '') + (d === today ? ' cal-today' : '') + (d === calState._selectedDay ? ' cal-selected' : '');
      h += `<div class="${cls}" data-date="${d}"><span class="cal-day-num">${cd.getDate()}</span>`;
      if (singles.length) {
        const maxInline = window.innerWidth <= 600 ? 6 : window.innerWidth <= 768 ? 2 : 3;
        const showInline = singles.slice(0, maxInline);
        for (const ev of showInline) {
          const t = ev.all_day ? '' : _fmtTime(ev.dtstart);
          const _impMark = _isTodo(ev) && ev.priority === 'high' ? '<span class="cal-prio-mark" title="High priority">!</span>' : '';
          const task = _isTodo(ev);
          h += `<div class="cal-event-row${task ? ' cal-item-task' : ' cal-item-readonly'}"${_dragAttr(ev)} data-uid="${_e(ev.uid)}" title="${_e(ev.summary)}${task ? '' : ' · read-only'}">
            ${_taskCheckHtml(ev)}<span class="cal-event-row-dot" style="background:${_calColor(ev)}"></span>
            ${t ? `<span class="cal-event-row-time">${t}</span>` : ''}
            <span class="cal-event-row-name">${_impMark}${_e(ev.summary)}${_eventSourceHtml(ev)}</span>
            ${task && ev.all_day && !_isRepeatingTask(ev) ? '<span class="cal-edge cal-edge-end" data-edge="end" title="Drag to change the last day" aria-hidden="true"></span>' : ''}
          </div>`;
        }
        if (singles.length > maxInline) h += `<div class="cal-event-more">+${singles.length - maxInline} more</div>`;
      }
      h += '</div>';
    }
    let barSlot = 0;
    for (const md of multiDay) {
      const mdStart = _firstDay(md);
      const mdEnd = _lastDay(md);
      const rowStartCd = new Date(gs); rowStartCd.setDate(gs.getDate() + row * 7);
      const rowEndCd = new Date(gs); rowEndCd.setDate(gs.getDate() + row * 7 + 6);
      const rowStart = _ds(rowStartCd);
      const rowEnd = _ds(rowEndCd);
      if (mdEnd < rowStart || mdStart > rowEnd) continue;
      const startCol = mdStart < rowStart ? 0 : ((new Date(mdStart + 'T00:00:00') - rowStartCd) / 86400000);
      const endCol   = mdEnd > rowEnd     ? 6 : ((new Date(mdEnd   + 'T00:00:00') - rowStartCd) / 86400000);
      const startColInt = Math.round(startCol);
      const endColInt = Math.round(endCol);
      const span = endColInt - startColInt + 1;
      let startFrac = 0;
      let endFrac = 1;
      if (!md.all_day) {
        try {
          const sIso = md.dtstart || '';
          const eIso = md.dtend || '';
          const sDate = sIso ? new Date(sIso) : null;
          const eDate = eIso ? new Date(eIso) : null;
          if (sDate && !isNaN(sDate) && mdStart >= rowStart) {
            const midnight = new Date(sDate); midnight.setHours(0, 0, 0, 0);
            startFrac = clamp((sDate - midnight) / 86400000, 0, 1);
          }
          if (eDate && !isNaN(eDate) && mdEnd <= rowEnd) {
            const midnight = new Date(eDate); midnight.setHours(0, 0, 0, 0);
            endFrac = clamp((eDate - midnight) / 86400000, 0, 1);
            if (endFrac === 0) endFrac = 1;
          }
        } catch (_) { startFrac = 0; endFrac = 1; }
      }
      const edges = _isTodo(md) && md.all_day && !_isRepeatingTask(md)
        ? `${mdStart >= rowStart ? '<span class="cal-edge cal-edge-start" data-edge="start" title="Drag to change the first day" aria-hidden="true"></span>' : ''}${mdEnd <= rowEnd ? '<span class="cal-edge cal-edge-end" data-edge="end" title="Drag to change the last day" aria-hidden="true"></span>' : ''}`
        : '';
      h += `<div class="cal-multiday${_isTodo(md) ? ' cal-item-task' : ' cal-item-readonly'}" style="--col:${startColInt};--span:${span};--slot:${barSlot};--start-frac:${startFrac.toFixed(4)};--end-frac:${endFrac.toFixed(4)};background:${_calColor(md)};--cal-event-fg:${_calEventFg(md)}"${_dragAttr(md)} data-uid="${_e(md.uid)}" title="${_e(md.summary)}">${_e(md.summary)}${_eventSourceHtml(md)}${edges}</div>`;
      barSlot++;
    }
    h += '</div>';
  }
  h += '</div>';
  if (calState._selectedDay) h += _dayDetailHTML(calState._selectedDay);
  const _prevGrid = body.querySelector('.cal-grid');
  const _prevScroll = _prevGrid ? _prevGrid.scrollTop : 0;
  if (_qaTyping()) { calState._renderPending = true; return; }
  body.innerHTML = h;
  const _newGrid = body.querySelector('.cal-grid');
  if (_newGrid && _prevScroll) _newGrid.scrollTop = _prevScroll;
  if (calState._scrollToTodayOnOpen) {
    calState._scrollToTodayOnOpen = false;
    const todayCell = body.querySelector('.cal-day.cal-today');
    if (todayCell && _newGrid) {
      requestAnimationFrame(() => _scrollWeekIntoView(_newGrid, todayCell.closest('.cal-week-row')));
    }
  }
  if (calState._scrollToSelectedDayOnRender) {
    calState._scrollToSelectedDayOnRender = false;
    _scrollSelectedDayIntoView(body);
  }
  _wireAll(body);
  _updateBadge();
  _applyPendingEventHighlight(body);
}

/** Scroll month grid so `row` is fully shown, top landing on a week boundary. */
function _scrollWeekIntoView(grid, row) {
  if (!grid || !row || !grid.isConnected) return;
  const g = grid.getBoundingClientRect();
  const top = g.top + (grid.querySelector('.cal-week-headers')?.offsetHeight || 0);
  const r = row.getBoundingClientRect();
  if (r.top >= top - 1 && r.bottom <= g.bottom + 1) return;
  let delta = r.top - top;
  if (r.top > top) {
    const need = r.bottom - g.bottom;
    const first = [...grid.querySelectorAll('.cal-week-row')]
      .map(w => w.getBoundingClientRect().top - top).find(d => d >= need);
    if (first !== undefined) delta = first;
  }
  grid.scrollTop += delta;
}


export async function _renderAgenda() {
  const body = document.getElementById('cal-body');
  if (!body) return;
  const _tk = _renderToken;
  const s = _ds(calState._currentDate);
  const eDate = new Date(calState._currentDate); eDate.setMonth(eDate.getMonth() + 3);
  const e = _ds(eDate);
  await _fetchEvents(s, e);
  if (_isStaleRender(_tk)) return;

  const visible = _events.filter(ev => !!_eventVisible(ev))
    .sort((a, b) => a.dtstart < b.dtstart ? -1 : 1);

  let h = _headerHTML() + _filtersRowHTML() + '<div class="cal-agenda">';
  const byDate = new Map();
  for (const ev of visible) {
    const d = _localDateOf(ev.dtstart);
    if (!byDate.has(d)) byDate.set(d, []);
    byDate.get(d).push(ev);
  }
  const today = _today();
  if (today >= s && today <= e && !byDate.has(today)) byDate.set(today, []);
  const dates = [...byDate.keys()].sort();

  if (!dates.length) {
    h += emptyHtml({ icon: 'calendar', text: 'Nothing coming up', className: 'cal-empty',
      action: [{ label: 'New task', data: { calCreateEvent: '1' } },
        { label: 'Subscribe a calendar', data: { calOpenSettings: 'integrations' } }] });
  } else {
    for (const date of dates) {
      const evs = byDate.get(date);
      const todayBadge = (date === today) ? ' <span class="cal-agenda-today-badge">Today</span>' : '';
      h += `<div class="cal-agenda-day${date === today ? ' is-today' : ''}"><div class="cal-agenda-date">${_fmtDate(date)}${todayBadge}</div>`;
      if (!evs.length) {
        h += emptyHtml({ text: 'Nothing planned', compact: true });
      }
      for (const ev of evs) {
        const t = _whenText(ev);
        const _impMark = _isTodo(ev) && ev.priority === 'high' ? '<span class="cal-prio-mark" title="High priority">!</span>' : '';
        const _typeTag = (ev.tags || []).map(t => `<span class="cal-event-tag">#${_e(t)}</span>`).join('');
        h += `<div class="cal-agenda-event" data-uid="${_e(ev.uid)}">
          <div class="cal-event-dot" style="background:${_calColor(ev)}"></div>
          <div class="cal-event-info">
            <div class="cal-event-name">${_taskCheckHtml(ev)}${_impMark}${_e(ev.summary)}${_eventSourceHtml(ev)} ${_typeTag}</div>
            <div class="cal-event-time">${t}${ev.location ? ' · ' + _locHTML(ev.location, ev.description) : ''}</div>
          </div>
          <button type="button" class="cal-event-more" data-uid="${_e(ev.uid)}" title="More actions" aria-label="More actions">${_moreIcon}</button>
        </div>`;
      }
      h += '</div>';
    }
  }
  h += '</div>';
  if (_qaTyping()) { calState._renderPending = true; return; }
  body.innerHTML = h;
  _wireAll(body);
  _wireQuickDelete(body);
  body.querySelectorAll('.cal-agenda-event').forEach(el => el.addEventListener('click', (e) => {
    if (e.target.closest('.cal-event-more, .cal-event-source, a[href]')) return;
    const ev = _events.find(e => e.uid === el.dataset.uid);
    if (ev) _showEventForm(ev);
  }));
  body.querySelector('[data-cal-create-event]')?.addEventListener('click', (e) => {
    e.preventDefault();
    _showEventForm(null);
  });
  body.querySelector('[data-cal-open-settings]')?.addEventListener('click', (e) => {
    e.preventDefault();
    closeCalendar();
    openSettingsPage(e.currentTarget.dataset.calOpenSettings || 'integrations');
  });
  _updateBadge();
  _applyPendingEventHighlight(body);
}



export async function _renderYear() {
  const body = document.getElementById('cal-body');
  if (!body) return;
  const _tk = _renderToken;
  const y = calState._currentDate.getFullYear();
  await _fetchEvents(`${y}-01-01`, `${y + 1}-01-01`);
  if (_isStaleRender(_tk)) return;
  const today = _today();

  let h = _headerHTML() + _filtersRowHTML() + '<div class="cal-year">';
  for (let m = 0; m < 12; m++) {
    h += `<div class="cal-year-month" data-month="${m}"><div class="cal-year-month-title">${MON_SHORT[m]}</div>`;
    h += '<div class="cal-year-grid">';
    for (const wd of (calState._weekStartSun ? ['S','M','T','W','T','F','S'] : ['M','T','W','T','F','S','S'])) h += `<div class="cal-year-wd">${wd}</div>`;
    const first = new Date(y, m, 1);
    const dow = calState._weekStartSun ? first.getDay() : (first.getDay() + 6) % 7;
    const daysInMonth = new Date(y, m + 1, 0).getDate();
    for (let p = 0; p < dow; p++) h += '<div class="cal-year-cell"></div>';
    for (let d = 1; d <= daysInMonth; d++) {
      const ds = `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
      const evs = _eventsForDay(ds);
      const isToday = ds === today;
      let cls = 'cal-year-cell cal-year-day';
      if (isToday) cls += ' cal-year-today';
      if (evs.length) cls += ' cal-year-has';
      h += `<div class="${cls}" data-date="${ds}" title="${evs.length ? evs.length + ' event' + (evs.length > 1 ? 's' : '') : ''}">${d}</div>`;
    }
    h += '</div></div>';
  }
  h += '</div>';
  if (_qaTyping()) { calState._renderPending = true; return; }
  body.innerHTML = h;
  _wireAll(body);
  body.querySelectorAll('.cal-year-month').forEach(el => {
    el.addEventListener('click', (e) => {
      if (e.target.closest('.cal-year-day')) return;
      const m = parseInt(el.dataset.month);
      calState._currentDate = new Date(calState._currentDate.getFullYear(), m, 1);
      calState._view = 'month';
      _render();
      _navStep();
    });
  });
  body.querySelectorAll('.cal-year-day').forEach(el => {
    el.addEventListener('click', () => {
      const d = el.dataset.date;
      _adjustDayDrawerForSelection(body, d);
      calState._currentDate = new Date(d + 'T00:00:00');
      calState._selectedDay = d;
      calState._view = 'month';
      calState._scrollToSelectedDayOnRender = true;
      _render();
      _navStep();
    });
  });
  _updateBadge();
  _applyPendingEventHighlight(body);
}


export function _dayDetailHTML(dateStr) {
  const isToday = dateStr === _today();
  // Day-panel search shows global results.
  const searchInput = `<div class="cal-search-wrap">
    ${svgIcon('search', { size: 13, cls: 'cal-search-icon' })}
    <input type="search" class="cal-search-input cal-day-search" id="cal-search" placeholder="Search tasks and events…" aria-label="Search the calendar" value="${_e(calState._searchQuery)}" />
  </div>`;
  let h = `<div class="cal-splitter" role="separator" aria-orientation="horizontal" tabindex="0" title="Drag to resize; double-click to expand one part"><div class="cal-splitter-grip"></div></div>
    <div class="cal-day-detail">
    ${searchInput}
    <div class="cal-detail-header">
      <span>${_fmtDate(dateStr)}${isToday ? ' <span style="color:var(--accent);font-weight:600;">(Today)</span>' : ''}</span>
      <button class="cal-add-btn cal-add-btn-text cal-add-btn-sm" id="cal-add-day" title="New task"><span class="cal-add-plus">+</span><span class="cal-add-label">New</span></button>
    </div>`;
  if (calState._searchQuery) {
    const q = calState._searchQuery.toLowerCase();
    const results = Object.values(calState._allEvents || {})
      .filter(_eventVisible)
      .filter(e =>
        (e.summary || '').toLowerCase().includes(q) ||
        (e.description || '').toLowerCase().includes(q) ||
        (e.location || '').toLowerCase().includes(q)
      )
      .sort((a, b) => (a.dtstart || '').localeCompare(b.dtstart || ''));
    h += `<div class="cal-day-search-meta">${results.length} result${results.length !== 1 ? 's' : ''}</div>`;
    if (!results.length) {
      h += emptyHtml({ text: 'Nothing matches', compact: true, className: 'cal-empty' });
    } else {
      results.forEach(ev => {
        const date = ev.all_day ? ev.dtstart : _localDateOf(ev.dtstart);
        const t = _whenText(ev);
        const bgStyle = _calItemBgStyle(ev);
        h += `<div class="cal-event-item${bgStyle ? ' cal-event-item-bg' : ''}" data-uid="${_e(ev.uid)}"${bgStyle ? ` style="${bgStyle}"` : ''}>
          <div class="cal-event-dot" style="background:${_calColor(ev)}"></div>
          <div class="cal-event-info">
            <div class="cal-event-name">${_taskCheckHtml(ev)}${_e(ev.summary)}${_eventSourceHtml(ev)}</div>
            <div class="cal-event-time">${_fmtDate(date)} · ${t}</div>
          ${ev.location ? `<div class="cal-event-loc">${_locHTML(ev.location, ev.description)}</div>` : ''}
          </div>
          <button type="button" class="cal-event-more" data-uid="${_e(ev.uid)}" title="More actions" aria-label="More actions">${_moreIcon}</button>
        </div>`;
      });
    }
    return h + '</div>';
  }
  const evs = _eventsForDay(dateStr);
  if (!evs.length) h += emptyHtml({ text: 'Nothing on this day', compact: true, className: 'cal-empty' });
  else evs.forEach(ev => {
    const t = _whenText(ev);
    const _bgStyle = _calItemBgStyle(ev);
    h += `<div class="cal-event-item${_bgStyle ? ' cal-event-item-bg' : ''}" data-uid="${_e(ev.uid)}"${_bgStyle ? ` style="${_bgStyle}"` : ''}><div class="cal-event-dot" style="background:${_calColor(ev)}"></div><div class="cal-event-info"><div class="cal-event-name">${_taskCheckHtml(ev)}${_e(ev.summary)}${_eventSourceHtml(ev)}</div><div class="cal-event-time">${t}</div>${ev.location ? `<div class="cal-event-loc">${_locHTML(ev.location, ev.description)}</div>` : ''}</div><button type="button" class="cal-event-more" data-uid="${_e(ev.uid)}" title="More actions" aria-label="More actions">${_moreIcon}</button></div>`;
  });
  return h + '</div>';
}

export function _cssIdent(value) {
  const raw = String(value || '');
  if (window.CSS && typeof window.CSS.escape === 'function') return window.CSS.escape(raw);
  return raw.replace(/["\\\]\[]/g, '\\$&');
}

export function _applyPendingEventHighlight(body) {
  if (!calState._highlightEventUid || !body) return;
  const uid = String(calState._highlightEventUid);
  const matches = Array.from(body.querySelectorAll(`[data-uid="${_cssIdent(uid)}"]`)).filter(el =>
    el.classList.contains('cal-event-item') ||
    el.classList.contains('cal-event-row') ||
    el.classList.contains('cal-agenda-event') ||
    el.classList.contains('cal-multiday') ||
    el.classList.contains('cal-wk-allday-event') ||
    el.classList.contains('cal-wk-block')
  );
  if (!matches.length) return;
  matches.forEach(el => {
    el.classList.remove('cal-event-link-target');
    void el.offsetWidth;
    el.classList.add('cal-event-link-target');
  });
  const preferred = matches.find(el =>
    el.classList.contains('cal-event-item') ||
    el.classList.contains('cal-agenda-event') ||
    el.classList.contains('cal-wk-block')
  ) || matches[0];
  requestAnimationFrame(() => {
    try { preferred.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' }); } catch {}
  });
  const highlightedUid = uid;
  window.setTimeout(() => {
    if (calState._highlightEventUid === highlightedUid) calState._highlightEventUid = null;
    matches.forEach(el => el.classList.remove('cal-event-link-target'));
  }, 2200);
}

function _scrollSelectedDayIntoView(body, behavior = 'smooth') {
  if (!calState._selectedDay || !body) return;
  const selectedDate = String(calState._selectedDay);
  const grid = body.querySelector('.cal-grid');
  const dayCell = body.querySelector(`.cal-day[data-date="${_cssIdent(selectedDate)}"]`);
  const target = dayCell || body.querySelector('.cal-day-detail');
  if (!target) return;
  requestAnimationFrame(() => {
    try {
      target.scrollIntoView({ behavior, block: 'nearest', inline: 'nearest' });
    } catch {
      if (grid && dayCell) {
        grid.scrollTop = Math.max(0, dayCell.offsetTop - grid.clientHeight / 2);
      }
    }
  });
}
