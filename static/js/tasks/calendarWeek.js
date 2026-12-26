/** Calendar week view: hour grid, zoom, lanes, crowded hover, selected slot. */

import { WEEKDAYS, WEEKDAYS_SUN, _isCalBgImage, _calBgImageUrl, _cssUrlEscape, _ds, _addDays, _localDateOf, _firstDay, _lastDay } from './calendarUtils.js';
import { esc as _e } from '../ui/widgets/escape.js';
import Storage from '../ui/boot/storage.js';
import { clamp } from '../ui/widgets/placement.js';
import { calState } from './calendarState.js';
import {
  _events, _isTodo, _taskCheckHtml, _isRepeatingTask, _fetchEvents, _patchTask, _spanBody,
  _refuseRepeating, _isoAt, _moveTask, _clearTaskDate,
} from './calendarData.js';
import {
  _today, _navStep, _weekRange, _eventsForDay, _calColor, _calEventFg, _eventSourceHtml,
} from './calendarItems.js';
import {
  _updateBadge, _qaTyping, _renderToken, _isStaleRender, _render, _headerHTML, _filtersRowHTML,
  _eventVisible, _dragAttr,
} from './calendarRender.js';
import { _dayDetailHTML, _cssIdent, _applyPendingEventHighlight } from './calendarViews.js';
import { _wireAll } from './calendarWire.js';
import { _dropTargetAt, _markDropPane } from './calendarDrag.js';
import { _showEventForm, _showNewTaskForm } from './calendarEditor.js';
import { _fmtTime, _timeToMin, _addMinutesToLocalIso, _eventDurationMinutes } from './calendarFormat.js';


export const WEEK_HOUR_START = 0;
const WEEK_HOUR_END   = 24;
const WK_DEFAULT_SCROLL_HOUR = 7;
let _wkScrollY = null;
let _wkScrolledOnce = false;
const WK_PX_MIN = 28;
const WK_PX_MAX = 120;
const WK_PX_DEFAULT = 64;
const WK_PX_PHONE = 28;
export let WEEK_HOUR_PX = (() => {
  const saved = parseInt(Storage.get('cal-wk-hour-px') || '', 10);
  if (saved >= WK_PX_MIN && saved <= WK_PX_MAX) return saved;
  try { if (window.matchMedia('(max-width: 768px)').matches) return WK_PX_PHONE; } catch {}
  return WK_PX_DEFAULT;
})();
function _wkSetZoom(px) {
  const wrap = document.querySelector('.cal-wk-wrap');
  let _hourAtTop = null;
  if (wrap && WEEK_HOUR_PX) _hourAtTop = wrap.scrollTop / WEEK_HOUR_PX;
  WEEK_HOUR_PX = clamp(Math.round(px), WK_PX_MIN, WK_PX_MAX);
  Storage.set('cal-wk-hour-px', String(WEEK_HOUR_PX));
  if (_hourAtTop != null) _wkScrollY = Math.round(_hourAtTop * WEEK_HOUR_PX);
  if (calState._view === 'week') _render();
}
function _wkZoomBy(delta) { _wkSetZoom(WEEK_HOUR_PX + delta); }
function _wkHours() { return WEEK_HOUR_END - WEEK_HOUR_START; }

function _wkPxToMin(y) {
  const totalMin = (y / WEEK_HOUR_PX) * 60;
  return Math.max(0, Math.round(totalMin / 15) * 15);
}
export function _wkPxToMinRaw(y) { return (y / WEEK_HOUR_PX) * 60; }
export function _wkMinToHHMM(mins) {
  const t = WEEK_HOUR_START * 60 + mins;
  const h = Math.floor(t / 60), m = t % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
}
function _wkFormatHourLabel(h) {
  return `${String(h).padStart(2, '0')}:00`;
}
function _wkEventTopHeight(ev, dayStr) {
  const _toMin = (iso, fallbackDate) => {
    if (!iso) return null;
    const mins = _timeToMin(iso);
    if (mins !== null && iso.includes('T')) {
      const evDate = _localDateOf(iso);
      if (evDate < fallbackDate) return 0;
      if (evDate > fallbackDate) return 24 * 60;
      return mins;
    }
    return 0;
  };
  const startMin = _toMin(ev.dtstart, dayStr);
  const endMin   = _toMin(ev.dtend, dayStr) ?? (startMin + 60);
  const gridStart = WEEK_HOUR_START * 60;
  const gridEnd   = WEEK_HOUR_END * 60;
  const sMin = Math.max(gridStart, startMin);
  const eMin = Math.min(gridEnd, Math.max(endMin, sMin + 15));
  const top = (sMin - gridStart) * (WEEK_HOUR_PX / 60);
  const height = Math.max(18, (eMin - sMin) * (WEEK_HOUR_PX / 60));
  return { top, height };
}

function _wkLayoutTimedEvents(events, dayStr) {
  const items = events.map(ev => {
    const { top, height } = _wkEventTopHeight(ev, dayStr);
    return { ev, top, height, start: top, end: top + height, lane: 0, laneCount: 1 };
  }).sort((a, b) => (a.start - b.start) || (a.end - b.end));

  const clusters = [];
  let cluster = null;
  for (const item of items) {
    if (!cluster || item.start >= cluster.end) {
      cluster = { end: item.end, items: [item] };
      clusters.push(cluster);
    } else {
      cluster.items.push(item);
      cluster.end = Math.max(cluster.end, item.end);
    }
  }

  clusters.forEach((group, ci) => {
    const laneEnds = [];
    for (const item of group.items) {
      let lane = laneEnds.findIndex(end => end <= item.start);
      if (lane < 0) lane = laneEnds.length;
      laneEnds[lane] = item.end;
      item.lane = lane;
    }
    const laneCount = Math.max(1, laneEnds.length);
    const top = Math.min(...group.items.map(i => i.start));
    for (const item of group.items) Object.assign(item, { laneCount, cluster: ci, clusterTop: top });
  });

  return items;
}

const WK_MIN_LANE_PX = 52;

function _fitWeekLanes(body) {
  body.querySelectorAll('.cal-wk-grid').forEach(grid => {
    const maxLanes = Math.max(2, Math.floor(grid.clientWidth / WK_MIN_LANE_PX));
    const badge = grid.clientWidth < WK_MIN_LANE_PX * 2;
    grid.classList.toggle('cal-wk-more-badges', badge);
    const hidden = new Map();
    grid.querySelectorAll('.cal-wk-block[data-lanes]').forEach(block => {
      const lane = Number(block.dataset.lane) || 0;
      const lanes = Number(block.dataset.lanes) || 1;
      const fits = lanes <= maxLanes;
      const shown = fits ? lanes : maxLanes - 1;
      const off = !fits && lane >= shown;
      block.hidden = off;
      block.classList.toggle('cal-wk-lane-squeezed', !fits);
      if (off) hidden.set(block.dataset.cluster, (hidden.get(block.dataset.cluster) || 0) + 1);
      block.style.setProperty('--lane-count', String(shown));
      const frac = (Math.min(lane, shown - 1) + 1) / shown;
      block.style.setProperty('--lane-right', fits ? `${frac * 100}%` : `calc((100% - var(--wk-more-w)) * ${frac})`);
    });
    grid.querySelectorAll('.cal-wk-more').forEach(btn => {
      const n = hidden.get(btn.dataset.cluster) || 0;
      btn.hidden = !n;
      if (!n) return;
      btn.textContent = `+${n}`;
      btn.title = `${n} more at this time`;
    });
  });
}

function _layoutCrowdedWeekHover(body) {
  const wrap = body.querySelector('.cal-wk-wrap');
  const columns = body.querySelector('.cal-wk-cols');
  if (!wrap || !columns) return;

  const apply = () => {
    if (!wrap.isConnected) return;
    _fitWeekLanes(body);
    const columnsRect = columns.getBoundingClientRect();
    const leftBound = Math.max(columnsRect.left, 0);
    const rightBound = Math.min(columnsRect.right, window.innerWidth);
    const desiredWidth = clamp(window.innerWidth * 0.24, 170, 240);
    const blocks = [...body.querySelectorAll('.cal-wk-block:not([hidden])')];
    const gridRects = new Map();
    const rects = blocks.map(block => {
      const grid = block.closest('.cal-wk-grid');
      if (!grid) return null;
      if (!gridRects.has(grid)) gridRects.set(grid, grid.getBoundingClientRect());
      return gridRects.get(grid);
    });
    const probeHost = document.createElement('div');
    const probes = [];

    blocks.forEach((block, i) => {
      const gridRect = rects[i];
      if (!gridRect) return;
      const lane = Number(block.style.getPropertyValue('--lane')) || 0;
      const laneCount = Math.max(1, Number(block.style.getPropertyValue('--lane-count')) || 1);
      const baseLeft = gridRect.left + (lane / laneCount) * gridRect.width + 2;
      const baseRight = gridRect.left + ((lane + 1) / laneCount) * gridRect.width - 2;
      const baseWidth = Math.max(0, baseRight - baseLeft);
      const leftSpace = Math.max(baseWidth, baseRight - leftBound);
      const rightSpace = Math.max(baseWidth, rightBound - baseLeft);
      const expandLeft = leftSpace >= desiredWidth || leftSpace >= rightSpace;
      const available = expandLeft ? leftSpace : rightSpace;
      const hoverWidth = clamp(desiredWidth, baseWidth, available);

      const probe = block.cloneNode(true);
      probe.classList.remove('cal-wk-expand-left', 'cal-wk-expand-right');
      const eventHeight = Math.max(18, Number.parseFloat(block.style.getPropertyValue('--event-height')) || 18);
      // Long event past viewport: don't expand vertically.
      const hoverWidthOnly = eventHeight >= WEEK_HOUR_PX * 8;
      block.classList.toggle('cal-wk-hover-width-only', hoverWidthOnly);
      block.classList.toggle('cal-wk-expand-left', expandLeft);
      block.classList.toggle('cal-wk-expand-right', !expandLeft);
      block.style.setProperty('--hover-width', `${hoverWidth}px`);
      if (hoverWidthOnly) {
        block.style.setProperty('--hover-height', `${eventHeight}px`);
        block.style.setProperty('--hover-fit-height', `${eventHeight}px`);
        block.style.setProperty('--hover-shift-y', '-1px');
        return;
      }
      Object.assign(probe.style, {
        position: 'fixed',
        visibility: 'hidden',
        pointerEvents: 'none',
        left: '-10000px',
        right: 'auto',
        top: '0',
        width: `${hoverWidth}px`,
        height: 'auto',
        minHeight: `${eventHeight}px`,
        transition: 'none',
        transform: 'none',
      });
      const probeLabel = probe.querySelector('.cal-wk-block-label');
      const probeName = probe.querySelector('.cal-wk-block-name');
      if (probeLabel) Object.assign(probeLabel.style, { position: 'relative', top: 'auto' });
      if (probeName) Object.assign(probeName.style, {
        display: 'block',
        whiteSpace: 'normal',
        overflow: 'visible',
        textOverflow: 'clip',
        overflowWrap: 'anywhere',
      });
      probeHost.appendChild(probe);
      probes.push([block, probe, eventHeight]);
    });
    if (!probes.length) return;
    document.body.appendChild(probeHost);
    const heights = probes.map(([, probe, eventHeight]) => Math.max(eventHeight, Math.ceil(probe.getBoundingClientRect().height)));
    probeHost.remove();
    probes.forEach(([block], i) => {
      block.style.setProperty('--hover-height', `${heights[i]}px`);
      if (block.classList.contains('cal-wk-mobile-expanded') || block.matches(':hover')) {
        _fitWeekBlockVertically(block, body);
      }
    });
  };

  if (typeof ResizeObserver === 'undefined') { requestAnimationFrame(apply); return; }
  let lastWidth = -1;
  const observer = new ResizeObserver((entries) => {
    if (!wrap.isConnected) {
      observer.disconnect();
      return;
    }
    const w = Math.round(entries[entries.length - 1].contentRect.width);
    if (w === lastWidth) return;
    lastWidth = w;
    apply();
  });
  observer.observe(wrap);
}

function _fitWeekBlockVertically(block, body) {
  const wrap = body.querySelector('.cal-wk-wrap');
  const column = block.closest('.cal-wk-col');
  const header = column?.querySelector('.cal-wk-col-head');
  const allDay = column?.querySelector('.cal-wk-allday');
  if (!wrap || !column || !header) return;

  const blockRect = block.getBoundingClientRect();
  const wrapRect = wrap.getBoundingClientRect();
  const headerRect = header.getBoundingClientRect();
  const allDayRect = allDay?.getBoundingClientRect();
  const viewportTop = window.visualViewport?.offsetTop || 0;
  const viewportBottom = viewportTop + (window.visualViewport?.height || window.innerHeight);
  const stickyBottom = Math.max(headerRect.bottom, allDayRect?.bottom || headerRect.bottom);
  const topBound = Math.max(wrapRect.top, stickyBottom, viewportTop) + 3;
  const bottomBound = Math.min(wrapRect.bottom, viewportBottom) - 4;
  const desiredHeight = Math.max(
    blockRect.height,
    Number.parseFloat(block.style.getPropertyValue('--hover-height')) || blockRect.height,
  );
  const availableHeight = Math.max(18, bottomBound - topBound);
  const eventHeight = Number.parseFloat(block.style.getPropertyValue('--event-height')) || blockRect.height;
  // Event taller than the view: widen only, never shrink or move.
  const widthOnly = eventHeight >= WEEK_HOUR_PX * 8 || eventHeight >= availableHeight;
  block.classList.toggle('cal-wk-hover-width-only', widthOnly);
  if (widthOnly) {
    block.style.setProperty('--hover-label-top', `${Math.round(stickyBottom - wrapRect.top + 3)}px`);
    block.style.setProperty('--hover-fit-height', `${eventHeight}px`);
    block.style.setProperty('--hover-shift-y', '-1px');
    return;
  }
  const fittedHeight = clamp(desiredHeight, eventHeight, availableHeight);
  const mobile = window.matchMedia('(max-width: 768px)').matches;
  const naturalTop = blockRect.top + (mobile ? 0 : -2);
  const fittedTop = Math.min(Math.max(naturalTop, topBound), bottomBound - fittedHeight);

  block.style.setProperty('--hover-fit-height', `${Math.max(18, fittedHeight)}px`);
  block.style.setProperty('--hover-shift-y', `${Math.round(fittedTop - blockRect.top)}px`);
}

function _updateWeekNowBelowHint(wrap) {
  const nowLine = wrap.querySelector('.cal-wk-now');
  let hint = wrap.querySelector(':scope > .cal-wk-now-below-hint');
  if (!nowLine) {
    hint?.remove();
    return;
  }
  const wrapRect = wrap.getBoundingClientRect();
  const nowRect = nowLine.getBoundingClientRect();
  const below = nowRect.top > wrapRect.bottom - 2;
  if (!below) {
    hint?.remove();
    return;
  }
  const todayColumn = nowLine.closest('.cal-wk-col');
  if (!todayColumn) return;
  if (!hint) {
    hint = document.createElement('div');
    hint.className = 'cal-wk-now-below-hint';
    hint.setAttribute('aria-hidden', 'true');
    wrap.appendChild(hint);
  }
  const columnRect = todayColumn.getBoundingClientRect();
  hint.style.left = `${columnRect.left - wrapRect.left + wrap.scrollLeft}px`;
  hint.style.top = `${wrap.scrollTop + wrap.clientHeight - 2}px`;
  hint.style.width = `${columnRect.width}px`;
}

function _paintSelectedWeekSlot(body) {
  body.querySelectorAll('.cal-wk-slot-selected').forEach(el => el.remove());
  body.querySelectorAll('.cal-wk-slot-day-selected').forEach(el => el.classList.remove('cal-wk-slot-day-selected'));
  if (!calState._selectedWeekSlot) return;
  const grid = body.querySelector(`.cal-wk-grid[data-date="${_cssIdent(calState._selectedWeekSlot.date)}"]`);
  if (!grid) return;
  const toMinutes = value => {
    const [hours, minutes] = String(value || '').split(':').map(Number);
    return Number.isFinite(hours) && Number.isFinite(minutes) ? hours * 60 + minutes : WEEK_HOUR_START * 60;
  };
  const start = toMinutes(calState._selectedWeekSlot.start);
  const end = Math.max(start + 15, toMinutes(calState._selectedWeekSlot.end));
  const marker = document.createElement('div');
  marker.className = 'cal-wk-ghost cal-wk-slot-selected';
  marker.style.top = `${(start - WEEK_HOUR_START * 60) * (WEEK_HOUR_PX / 60)}px`;
  marker.style.height = `${Math.max(12, (end - start) * (WEEK_HOUR_PX / 60))}px`;
  const label = document.createElement('span');
  label.className = 'cal-wk-slot-selected-label';
  label.textContent = `${calState._selectedWeekSlot.start} – ${calState._selectedWeekSlot.end}`;
  const resize = document.createElement('span');
  resize.className = 'cal-wk-slot-resize';
  resize.setAttribute('role', 'separator');
  resize.setAttribute('aria-orientation', 'horizontal');
  resize.setAttribute('aria-label', 'Drag to set end time');
  marker.append(label, resize);

  marker.addEventListener('mousedown', e => e.stopPropagation());
  marker.addEventListener('click', e => {
    e.preventDefault();
    e.stopPropagation();
    if (Date.now() < Number(marker.dataset.suppressClickUntil || 0)) return;
    _showEventFormForRange(
      calState._selectedWeekSlot.date,
      calState._selectedWeekSlot.start,
      calState._selectedWeekSlot.end,
    );
  });

  resize.addEventListener('pointerdown', e => {
    e.preventDefault();
    e.stopPropagation();
    const gridRect = grid.getBoundingClientRect();
    const startOffset = start - WEEK_HOUR_START * 60;
    let moved = false;
    const updateEnd = clientY => {
      const y = clamp(clientY - gridRect.top, 0, grid.clientHeight);
      const endOffset = Math.min(
        _wkHours() * 60,
        Math.max(startOffset + 15, Math.round(_wkPxToMin(y) / 15) * 15),
      );
      const nextEnd = _wkMinToHHMM(endOffset);
      moved = moved || nextEnd !== calState._selectedWeekSlot.end;
      calState._selectedWeekSlot.end = nextEnd;
      marker.style.height = `${Math.max(12, (endOffset - startOffset) * (WEEK_HOUR_PX / 60))}px`;
      label.textContent = `${calState._selectedWeekSlot.start} – ${nextEnd}`;
    };
    const onMove = moveEvent => {
      moveEvent.preventDefault();
      updateEnd(moveEvent.clientY);
    };
    const onUp = upEvent => {
      document.removeEventListener('pointermove', onMove);
      document.removeEventListener('pointerup', onUp);
      document.removeEventListener('pointercancel', onUp);
      if (moved) marker.dataset.suppressClickUntil = String(Date.now() + 450);
      try { resize.releasePointerCapture(upEvent.pointerId); } catch {}
    };
    try { resize.setPointerCapture(e.pointerId); } catch {}
    document.addEventListener('pointermove', onMove, { passive: false });
    document.addEventListener('pointerup', onUp);
    document.addEventListener('pointercancel', onUp);
  });
  grid.appendChild(marker);
  grid.closest('.cal-wk-col')?.classList.add('cal-wk-slot-day-selected');
}

function _clearSelectedWeekSlot(body) {
  calState._selectedWeekSlot = null;
  _paintSelectedWeekSlot(body);
}

export async function _renderWeek() {
  const body = document.getElementById('cal-body');
  if (!body) return;
  const _tk = _renderToken;
  const _prevWrap = body.querySelector('.cal-wk-wrap');
  if (_prevWrap && _prevWrap.clientHeight > 0) _wkScrollY = _prevWrap.scrollTop;
  const [rs, re] = _weekRange(calState._currentDate);
  await _fetchEvents(rs, re);
  if (_isStaleRender(_tk)) return;
  const today = _today();
  const ws = new Date(rs + 'T00:00:00');

  const days = [];
  for (let i = 0; i < 7; i++) {
    const d = new Date(ws); d.setDate(ws.getDate() + i);
    days.push({ d, ds: _ds(d), idx: i });
  }
  const weekHasAllDayEvents = calState._unschedOpen || days.some(({ ds }) =>
    _eventsForDay(ds).some(e => _eventVisible(e) && e.all_day)
  );

  const spanRows = [];
  const spans = [];
  const seenAllDay = new Set();
  for (const { ds } of days) {
    for (const ev of _eventsForDay(ds).filter(e => _eventVisible(e) && e.all_day)) {
      if (seenAllDay.has(ev.uid)) continue;
      seenAllDay.add(ev.uid);
      const a = days.findIndex(x => x.ds >= _firstDay(ev));
      const lastDs = _lastDay(ev);
      let b = days.length - 1;
      while (b > 0 && days[b].ds > lastDs) b--;
      const startIdx = Math.max(0, a);
      let row = spanRows.findIndex(end => end < startIdx);
      if (row < 0) row = spanRows.length;
      spanRows[row] = b;
      spans.push({ ev, startIdx, endIdx: b, row, endsHere: days[b].ds === lastDs });
    }
  }
  const allDayRows = Math.max(1, spanRows.length);

  let railHtml = `<div class="cal-wk-rail">
    <div class="cal-wk-rail-spacer">
      <button class="cal-wk-zoom" id="cal-wk-zoom-out" title="Zoom out (–)" aria-label="Zoom out">−</button>
      <button class="cal-wk-zoom" id="cal-wk-zoom-in" title="Zoom in (+)" aria-label="Zoom in">+</button>
    </div>${weekHasAllDayEvents ? `
    <div class="cal-wk-rail-allday-spacer" aria-hidden="true"></div>` : ''}`;
  for (let h = WEEK_HOUR_START; h < WEEK_HOUR_END; h++) {
    railHtml += `<div class="cal-wk-rail-cell" style="height:${WEEK_HOUR_PX}px;"><span>${_wkFormatHourLabel(h)}</span></div>`;
  }
  railHtml += '</div>';

  let colsHtml = '<div class="cal-wk-cols">';
  for (const { d, ds, idx } of days) {
    const isToday = ds === today;
    const timedEvents  = _eventsForDay(ds).filter(e => _eventVisible(e) && !e.all_day);

    const isSun = d.getDay() === 0;
    colsHtml += `<div class="cal-wk-col${isToday ? ' cal-wk-today' : ''}${isSun && !calState._weekStartSun ? ' cal-wk-sun' : ''}" data-date="${ds}">`;
    colsHtml += `<div class="cal-wk-col-head"><span class="cal-wk-dn">${(calState._weekStartSun ? WEEKDAYS_SUN : WEEKDAYS)[idx]}</span><span class="cal-wk-dt">${d.getDate()}</span></div>`;
    if (weekHasAllDayEvents) {
      colsHtml += `<div class="cal-wk-allday" style="z-index:${46 - idx}">`;
      for (const { ev, endIdx, row, endsHere } of spans.filter(x => x.startIdx === idx)) {
        const edge = _isTodo(ev) && !_isRepeatingTask(ev) && endsHere
          ? '<span class="cal-edge cal-edge-end" data-edge="end" title="Drag to change the last day" aria-hidden="true"></span>' : '';
        const span = endIdx - idx + 1;
        colsHtml += `<div class="cal-wk-allday-event cal-wk-allday-span${_isTodo(ev) ? ' cal-item-task' : ' cal-item-readonly'}"${_dragAttr(ev)} data-uid="${_e(ev.uid)}" style="--span:${span};--row:${row};background:${_calColor(ev)};--cal-event-fg:${_calEventFg(ev)};" title="${_e(ev.summary)}">${_taskCheckHtml(ev)}${_e(ev.summary)}${_eventSourceHtml(ev)}${edge}</div>`;
      }
      colsHtml += `</div>`;
    }
    colsHtml += `<div class="cal-wk-grid" data-date="${ds}" style="--wk-hour-px:${WEEK_HOUR_PX}px;height:${_wkHours() * WEEK_HOUR_PX}px;">`;
    for (let h = WEEK_HOUR_START; h < WEEK_HOUR_END; h++) {
      colsHtml += `<div class="cal-wk-cell" data-hour="${h}" style="height:${WEEK_HOUR_PX}px;"></div>`;
    }
    if (isToday) {
      const now = new Date();
      const minSinceStart = (now.getHours() - WEEK_HOUR_START) * 60 + now.getMinutes();
      if (minSinceStart >= 0 && minSinceStart <= _wkHours() * 60) {
        const top = minSinceStart * (WEEK_HOUR_PX / 60);
        colsHtml += `<div class="cal-wk-now" style="top:${top}px;"></div>`;
      }
    }
    const laidOut = _wkLayoutTimedEvents(timedEvents, ds);
    const crowdedTops = new Map();
    for (const item of laidOut) {
      const { ev, top, height, lane, laneCount } = item;
      if (laneCount > 1) crowdedTops.set(item.cluster, item.clusterTop);
      const t = _fmtTime(ev.dtstart) + '–' + _fmtTime(ev.dtend);
      const crowdedClass = laneCount > 1 ? ' cal-wk-block-crowded' : '';
      const laneRight = ((lane + 1) / laneCount) * 100;
      let bgDecl;
      if (_isCalBgImage(ev.color)) {
        const _url = _calBgImageUrl(ev.color);
        bgDecl = `background-image: linear-gradient(color-mix(in srgb, var(--bg) 55%, transparent), color-mix(in srgb, var(--bg) 55%, transparent)), url('${_cssUrlEscape(_url)}'); background-size: cover; background-position: center;`;
      } else {
        bgDecl = `background:color-mix(in srgb, ${_calColor(ev)} 18%, var(--bg));`;
      }
      const task = _isTodo(ev);
      colsHtml += `<div class="cal-wk-block${crowdedClass}${task ? ' cal-item-task' : ' cal-item-readonly'}" data-uid="${_e(ev.uid)}" data-cluster="${item.cluster}" data-lane="${lane}" data-lanes="${laneCount}" style="--lane:${lane};--lane-count:${laneCount};--lane-right:${laneRight}%;--event-height:${height}px;top:${top}px;height:${height}px;border-left-color:${_calColor(ev)};${bgDecl}">`;
      colsHtml += `<div class="cal-wk-block-label">`;
      colsHtml += `<div class="cal-wk-block-name">${_taskCheckHtml(ev)}${_e(ev.summary)}${_eventSourceHtml(ev)}</div>`;
      colsHtml += `<div class="cal-wk-block-time">${t}</div>`;
      colsHtml += `</div>`;
      if (task && !_isRepeatingTask(ev)) {
        if (_firstDay(ev) === ds) colsHtml += `<div class="cal-wk-block-resize cal-wk-block-resize-top" data-edge="start" title="Drag to change the start"></div>`;
        if (_lastDay(ev) === ds) colsHtml += `<div class="cal-wk-block-resize" data-edge="end" title="Drag to change the end"></div>`;
      }
      colsHtml += `</div>`;
    }
    for (const [ci, top] of crowdedTops) {
      colsHtml += `<button type="button" class="cal-wk-more" data-cluster="${ci}" data-day="${ds}" style="top:${top}px" hidden></button>`;
    }
    colsHtml += `</div></div>`;
  }
  colsHtml += '</div>';

  let h = _headerHTML() + _filtersRowHTML();
  h += `<div class="cal-wk-wrap${weekHasAllDayEvents ? ' cal-wk-has-allday' : ''}" style="--wk-allday-rows:${allDayRows}">${railHtml}${colsHtml}</div>`;
  if (calState._selectedDay) h += _dayDetailHTML(calState._selectedDay);
  if (_qaTyping()) { calState._renderPending = true; return; }
  body.innerHTML = h;
  _wireAll(body);
  _layoutCrowdedWeekHover(body);
  body.querySelectorAll('.cal-wk-more').forEach(btn => btn.addEventListener('click', (e) => {
    e.stopPropagation();
    calState._selectedDay = btn.dataset.day;
    _render();
    _navStep();
  }));
  _paintSelectedWeekSlot(body);

  body.querySelectorAll('.cal-wk-block, .cal-wk-allday-event').forEach(el => {
    if (el.classList.contains('cal-wk-block')) {
      el.addEventListener('mouseenter', () => _fitWeekBlockVertically(el, body));
    }
    el.addEventListener('click', (e) => {
      if (e.target.classList.contains('cal-wk-block-resize')) return;
      if (el.dataset.justResized) { delete el.dataset.justResized; return; }
      if (el.classList.contains('cal-wk-block') && window.matchMedia('(max-width: 768px)').matches) {
        _clearSelectedWeekSlot(body);
        const name = el.querySelector('.cal-wk-block-name');
        const titleIsClipped = !!name && (
          name.scrollWidth > name.clientWidth + 1 ||
          name.scrollHeight > name.clientHeight + 1 ||
          el.scrollHeight > el.clientHeight + 1
        );
        if (titleIsClipped && !el.classList.contains('cal-wk-mobile-expanded')) {
          e.preventDefault();
          e.stopPropagation();
          body.querySelectorAll('.cal-wk-mobile-expanded').forEach(block => {
            block.classList.remove('cal-wk-mobile-expanded');
          });
          _fitWeekBlockVertically(el, body);
          el.classList.add('cal-wk-mobile-expanded');
          return;
        }
      }
      e.stopPropagation();
      const ev = _events.find(x => x.uid === el.dataset.uid);
      if (ev) _showEventForm(ev);
    });
  });
  body.querySelector('.cal-wk-wrap')?.addEventListener('click', (e) => {
    if (e.target.closest('.cal-wk-block, .cal-wk-more')) return;
    body.querySelectorAll('.cal-wk-mobile-expanded').forEach(block => {
      block.classList.remove('cal-wk-mobile-expanded');
    });
  });

  body.querySelectorAll('.cal-wk-block.cal-item-task').forEach(block => {
    block.addEventListener('mousedown', (e) => {
      if (e.button !== 0) return;
      if (e.target.classList.contains('cal-wk-block-resize')) return;  // resize wins
      e.preventDefault();
      const uid = block.dataset.uid;
      const ev = _events.find(x => x.uid === uid);
      if (!ev) return;
      let cols = Array.from(body.querySelectorAll('.cal-wk-grid'));
      if (!cols.length) return;
      const startMin0 = _timeToMin(ev.dtstart) ?? 0;
      const durationMin = _eventDurationMinutes(ev);

      const blockRect = block.getBoundingClientRect();
      const grabOffsetPx = e.clientY - blockRect.top;
      const downX = e.clientX, downY = e.clientY;
      const grabGrid = block.parentElement;
      const grabDs = grabGrid?.dataset.date || _localDateOf(ev.dtstart);
      const _pointerMin = (grid, y) => {
        const gr = grid.getBoundingClientRect();
        return Math.round(_wkPxToMinRaw(clamp(y - gr.top, 0, grid.clientHeight)) / 15) * 15;
      };
      const pressMin = grabGrid ? _pointerMin(grabGrid, e.clientY) : 0;
      let lastPointerMin = pressMin;

      const ghost = block.cloneNode(true);
      ghost.classList.add('cal-wk-block-ghost');
      ghost.style.pointerEvents = 'none';
      ghost.style.opacity = '0.85';
      ghost.querySelectorAll('.cal-wk-block-resize').forEach(h => h.remove());

      let nextDs = null;
      let nextStartMin = startMin0;
      let activeGrid = null;
      let moved = false;
      const _attachGhost = (grid) => {
        if (activeGrid === grid) return;
        activeGrid = grid;
        grid.appendChild(ghost);
      };
      const onMove = (mv) => {
        if (!moved && Math.hypot(mv.clientX - downX, mv.clientY - downY) < 4) return;
        if (!moved) block.style.opacity = '0.25';
        moved = true;
        _markDropPane(mv.clientX, mv.clientY);
        if (!cols[0].isConnected) { cols = Array.from(body.querySelectorAll('.cal-wk-grid')); activeGrid = null; }
        let cur = cols.find(c => {
          const r = c.getBoundingClientRect();
          return mv.clientX >= r.left && mv.clientX <= r.right;
        });
        if (!cur) {
          let best = null, bestDist = Infinity;
          for (const c of cols) {
            const r = c.getBoundingClientRect();
            const d = Math.abs(mv.clientX - (r.left + r.right) / 2);
            if (d < bestDist) { bestDist = d; best = c; }
          }
          cur = best;
        }
        if (!cur) return;
        _attachGhost(cur);
        const r = cur.getBoundingClientRect();
        const yIn = clamp(mv.clientY - r.top, 0, cur.clientHeight);
        const snapMin = Math.max(0, Math.round(_wkPxToMin(yIn - grabOffsetPx) / 15) * 15);
        nextStartMin = Math.min(WEEK_HOUR_END * 60 - 15, WEEK_HOUR_START * 60 + snapMin);
        nextDs = cur.dataset.date;
        lastPointerMin = _pointerMin(cur, mv.clientY);
        ghost.style.top = (nextStartMin - WEEK_HOUR_START * 60) * (WEEK_HOUR_PX / 60) + 'px';
        ghost.style.height = durationMin * (WEEK_HOUR_PX / 60) + 'px';
        const timeEl = ghost.querySelector('.cal-wk-block-time');
        if (timeEl) timeEl.textContent = `${_wkMinToHHMM(nextStartMin)}–${_wkMinToHHMM(nextStartMin + durationMin)}`;
      };
      const onUp = async (up) => {
        document.removeEventListener('mousemove', onMove);
        document.removeEventListener('mouseup', onUp);
        ghost.remove();
        block.style.opacity = '';
        _markDropPane(null);
        if (!moved) return;
        block.dataset.justResized = '1';
        const target = _dropTargetAt(up.clientX, up.clientY);
        if (target && target.kind === 'unsched') { await _clearTaskDate(ev); return; }
        if (target && target.kind === 'allday') {
          if (_refuseRepeating(ev)) { _render(); return; }
          await _patchTask(ev.todo_id, { start: target.day, due: target.day, all_day: true }, { label: 'Moved task', undo: _spanBody(ev) });
          return;
        }
        if (!nextDs) return;
        const dayDelta = Math.round((Date.parse(nextDs + 'T00:00:00Z') - Date.parse(grabDs + 'T00:00:00Z')) / 86400000);
        const minuteDelta = lastPointerMin - pressMin;
        if (!dayDelta && !minuteDelta) return;
        const moved0 = new Date(ev.dtstart);
        moved0.setDate(moved0.getDate() + dayDelta);
        moved0.setMinutes(moved0.getMinutes() + minuteDelta);
        await _moveTask(ev, _ds(moved0), moved0.getHours() * 60 + moved0.getMinutes());
      };
      document.addEventListener('mousemove', onMove);
      document.addEventListener('mouseup', onUp);
    });
  });

  body.querySelectorAll('.cal-wk-block .cal-wk-block-resize').forEach(handle => {
    handle.addEventListener('mousedown', (e) => {
      if (e.button !== 0) return;
      e.stopPropagation();
      e.preventDefault();
      const block = handle.closest('.cal-wk-block');
      const grid = block.parentElement;
      const ds = grid.dataset.date;
      const uid = block.dataset.uid;
      const ev = _events.find(x => x.uid === uid);
      if (!ev || !grid || !ds) return;
      const atStart = handle.dataset.edge === 'start';
      const firstHere = _firstDay(ev) === ds, lastHere = _lastDay(ev) === ds;
      const startMin = firstHere ? (_timeToMin(ev.dtstart) ?? 0) : 0;
      let endMin0 = 24 * 60;
      if (lastHere) {
        endMin0 = firstHere
          ? startMin + Math.max(15, Math.round((Date.parse(ev.dtend || ev.dtstart) - Date.parse(ev.dtstart)) / 60000))
          : ((ev.dtend && _localDateOf(ev.dtend) === ds) ? (_timeToMin(ev.dtend) ?? 24 * 60) : 24 * 60);
      }
      const downY = e.clientY;
      let newStart = startMin, newEnd = endMin0;
      let resized = false;
      const paint = () => {
        block.style.top = (newStart - WEEK_HOUR_START * 60) * (WEEK_HOUR_PX / 60) + 'px';
        block.style.height = Math.max(18, (newEnd - newStart) * (WEEK_HOUR_PX / 60)) + 'px';
        const timeEl = block.querySelector('.cal-wk-block-time');
        if (timeEl) timeEl.textContent = `${_wkMinToHHMM(newStart)}–${_wkMinToHHMM(newEnd)}`;
      };
      const onMove = (mv) => {
        resized = true;
        const delta = Math.round(((mv.clientY - downY) / (WEEK_HOUR_PX / 60)) / 15) * 15;
        if (atStart) newStart = Math.min(endMin0 - 15, Math.max(0, startMin + delta));
        else newEnd = clamp(endMin0 + delta, startMin + 15, 24 * 60);
        paint();
      };
      const onUp = async () => {
        document.removeEventListener('mousemove', onMove);
        document.removeEventListener('mouseup', onUp);
        if (resized) block.dataset.justResized = '1';
        if (newStart === startMin && newEnd === endMin0) return;
        const startIso = _isoAt(ds, newStart);
        const endIso = newEnd >= 24 * 60 ? _isoAt(_addDays(ds, 1), 0) : _isoAt(ds, newEnd);
        const body2 = atStart
          ? { start: startIso, due: ev.dtend && ev.dtend !== ev.dtstart ? ev.dtend : _addMinutesToLocalIso(ev.dtstart, 0), all_day: false }
          : { start: ev.dtstart, due: endIso, all_day: false };
        await _patchTask(ev.todo_id, body2, { label: 'Resized task', undo: _spanBody(ev) });
      };
      document.addEventListener('mousemove', onMove);
      document.addEventListener('mouseup', onUp);
    });
  });

  body.querySelectorAll('.cal-wk-grid').forEach(grid => {
    grid.addEventListener('mousedown', (e) => {
      if (e.target.closest('.cal-wk-block, .cal-wk-more')) return;
      if (e.button !== 0) return;
      e.preventDefault();
      const rect = grid.getBoundingClientRect();
      const ds = grid.dataset.date;
      const startX = e.clientX;
      const startY = e.clientY - rect.top;
      let dragged = false;
      const ghost = document.createElement('div');
      ghost.className = 'cal-wk-ghost';
      grid.appendChild(ghost);
      const onMove = (mv) => {
        if (mv !== e && Math.hypot(mv.clientX - startX, (mv.clientY - rect.top) - startY) > 5) dragged = true;
        const y2 = clamp(mv.clientY - rect.top, 0, grid.clientHeight);
        const y1 = Math.min(startY, y2);
        const yEnd = Math.max(startY, y2);
        const startMin = _wkPxToMin(y1);
        const endMin = Math.max(_wkPxToMin(yEnd), startMin + 15);
        ghost.style.top = (startMin / 60) * WEEK_HOUR_PX + 'px';
        ghost.style.height = ((endMin - startMin) / 60) * WEEK_HOUR_PX + 'px';
        ghost.dataset.start = _wkMinToHHMM(startMin);
        ghost.dataset.end = _wkMinToHHMM(endMin);
        ghost.textContent = `${ghost.dataset.start} – ${ghost.dataset.end}`;
      };
      const onUp = () => {
        document.removeEventListener('mousemove', onMove);
        document.removeEventListener('mouseup', onUp);
        const startHHMM = ghost.dataset.start;
        const endHHMM = ghost.dataset.end;
        ghost.remove();
        if (!startHHMM || !endHHMM) return;
        if (window.matchMedia('(max-width: 768px)').matches && !dragged) {
          body.querySelectorAll('.cal-wk-mobile-expanded').forEach(block => {
            block.classList.remove('cal-wk-mobile-expanded');
          });
          const sameSlot = calState._selectedWeekSlot?.date === ds &&
            calState._selectedWeekSlot?.start === startHHMM &&
            calState._selectedWeekSlot?.end === endHHMM;
          if (!sameSlot) {
            calState._selectedDay = ds;
            calState._selectedWeekSlot = { date: ds, start: startHHMM, end: endHHMM };
            _paintSelectedWeekSlot(body);
            return;
          }
          _clearSelectedWeekSlot(body);
        }
        _showEventFormForRange(ds, startHHMM, endHHMM);
      };
      onMove(e);
      document.addEventListener('mousemove', onMove);
      document.addEventListener('mouseup', onUp);
    });
  });

  const _wrap = body.querySelector('.cal-wk-wrap');
  if (_wrap) {
    let fitFrame = 0;
    _wrap.addEventListener('scroll', () => {
      if (_wrap.clientHeight > 0) _wkScrollY = _wrap.scrollTop;
      cancelAnimationFrame(fitFrame);
      fitFrame = requestAnimationFrame(() => {
        body.querySelectorAll('.cal-wk-mobile-expanded, .cal-wk-block-crowded:hover').forEach(block => {
          _fitWeekBlockVertically(block, body);
        });
        _updateWeekNowBelowHint(_wrap);
      });
    }, { passive: true });
    if (_wkScrollY != null) {
      _wrap.scrollTop = _wkScrollY;
    } else if (!_wkScrolledOnce) {
      _wrap.scrollTop = WK_DEFAULT_SCROLL_HOUR * WEEK_HOUR_PX;
      _wkScrolledOnce = true;
    }
    requestAnimationFrame(() => _updateWeekNowBelowHint(_wrap));

    let pullStartX = 0;
    let pullStartY = 0;
    let pullStartedAtTop = false;
    let pullStartedAtBottom = false;
    let pullReleaseTimer = 0;
    const releaseEdgePull = () => {
      clearTimeout(pullReleaseTimer);
      _wrap.classList.add('cal-wk-edge-release');
      _wrap.style.setProperty('--wk-edge-pull', '0px');
      pullReleaseTimer = window.setTimeout(() => {
        _wrap.classList.remove('cal-wk-pull-top', 'cal-wk-pull-bottom', 'cal-wk-edge-release');
        _wrap.style.removeProperty('--wk-edge-pull');
      }, 150);
    };
    _wrap.addEventListener('touchstart', e => {
      const touch = e.touches[0];
      if (!touch) return;
      pullStartX = touch.clientX;
      pullStartY = touch.clientY;
      const maxScroll = Math.max(0, _wrap.scrollHeight - _wrap.clientHeight);
      pullStartedAtTop = _wrap.scrollTop <= 1;
      pullStartedAtBottom = _wrap.scrollTop >= maxScroll - 1;
      clearTimeout(pullReleaseTimer);
      _wrap.classList.remove('cal-wk-edge-release');
    }, { passive: true });
    _wrap.addEventListener('touchmove', e => {
      const touch = e.touches[0];
      if (!touch) return;
      const dx = touch.clientX - pullStartX;
      const dy = touch.clientY - pullStartY;
      if (Math.abs(dy) <= Math.abs(dx)) return;
      const maxScroll = Math.max(0, _wrap.scrollHeight - _wrap.clientHeight);
      const pullingTop = pullStartedAtTop && _wrap.scrollTop <= 1 && dy > 6;
      const pullingBottom = pullStartedAtBottom && _wrap.scrollTop >= maxScroll - 1 && dy < -6;
      if (!pullingTop && !pullingBottom) {
        _wrap.classList.remove('cal-wk-pull-top', 'cal-wk-pull-bottom');
        _wrap.style.setProperty('--wk-edge-pull', '0px');
        return;
      }
      const pull = Math.min(7, Math.abs(dy) * 0.1) * (pullingTop ? 1 : -1);
      _wrap.classList.toggle('cal-wk-pull-top', pullingTop);
      _wrap.classList.toggle('cal-wk-pull-bottom', pullingBottom);
      _wrap.style.setProperty('--wk-edge-pull', `${pull.toFixed(1)}px`);
    }, { passive: true });
    _wrap.addEventListener('touchend', releaseEdgePull, { passive: true });
    _wrap.addEventListener('touchcancel', releaseEdgePull, { passive: true });
  }

  document.getElementById('cal-wk-zoom-in')?.addEventListener('click', (e) => { e.stopPropagation(); _wkZoomBy(+12); });
  document.getElementById('cal-wk-zoom-out')?.addEventListener('click', (e) => { e.stopPropagation(); _wkZoomBy(-12); });

  if (!body._wkZoomKeysWired) {
    body._wkZoomKeysWired = true;
    document.addEventListener('keydown', (e) => {
      if (calState._view !== 'week') return;
      const tag = (document.activeElement?.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
      if (e.key === '+' || e.key === '=' ) { e.preventDefault(); _wkZoomBy(+12); }
      else if (e.key === '-' || e.key === '_') { e.preventDefault(); _wkZoomBy(-12); }
      else if (e.key === '0') { e.preventDefault(); _wkSetZoom(WK_PX_DEFAULT); }
    });
  }
  body.querySelector('.cal-wk-wrap')?.addEventListener('wheel', (e) => {
    if (!(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    _wkZoomBy(e.deltaY < 0 ? +8 : -8);
  }, { passive: false });

  _updateBadge();
  _applyPendingEventHighlight(body);
}

function _showEventFormForRange(ds, startHHMM, endHHMM) {
  _showNewTaskForm(ds, ds, { start: startHHMM, end: endHHMM });
}
