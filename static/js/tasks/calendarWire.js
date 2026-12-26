/** Calendar listeners: toolbar, cells, rows, drag sources, search, keyboard (_wireAll). */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { errorText, makeActivatable } from '../ui/widgets/panelStates.js';
import * as todosApi from './api.js';
import { wireQuickAdd } from './quickAdd.js';
import { _ds } from './calendarUtils.js';
import { openContextMenu } from '../ui/widgets/contextMenu.js';
import Storage from '../ui/boot/storage.js';
import { clamp } from '../ui/widgets/placement.js';
import { calState } from './calendarState.js';
import {
  _events, _hiddenCals, _hiddenLists, _quickAddListId, _lists, _isTodo, _fetchEvents, _fetchCalendars,
  _syncListFilterAttr, _wireQuickAddList, _taskChanged, LS_KEY,
} from './calendarData.js';
import {
  _today, _navStep, _monthRange, _weekRange, _adjustDayDrawerForSelection, _findEventByUid,
  _wireQuickDelete,
} from './calendarItems.js';
import {
  _initQuickAddHintCycle, _updateDaySearchResults, _zoomView, _render, _wireDayCellKeyboard,
} from './calendarRender.js';
import {
  _dropTargetAt, _clearDropMarks, _markDropTarget, _dropTask, _scheduleAt, _wireEdgeResize,
} from './calendarDrag.js';
import { _setUnschedOpen } from './calendarUnsched.js';
import { _showCalSettings } from './calendarSettings.js';
import { _showEventForm } from './calendarEditor.js';


export function _wireAll(body) {
  // ── Day-detail splitter ─────────────────────────────────────────
  try {
    const calBody = document.getElementById('cal-body');
    const splitter = body.querySelector('.cal-splitter');
    if (calBody && splitter) {
      const eventsFullClass = 'cal-events-full';
      const calendarFullClass = 'cal-calendar-full';
      const savedSnap = Storage.get('outis.cal.splitSnap');
      if (!calBody.classList.contains(eventsFullClass) && !calBody.classList.contains(calendarFullClass)) {
        if (savedSnap === 'events') calBody.classList.add(eventsFullClass);
        else if (savedSnap === 'calendar') calBody.classList.add(calendarFullClass);
      }
      const alreadySet = calBody.style.getPropertyValue('--cal-detail-h');
      if (!alreadySet) {
        const saved = parseInt(Storage.get('outis.cal.detailH') || '0', 10);
        if (saved && saved > 80) calBody.style.setProperty('--cal-detail-h', saved + 'px');
      }
      let startY = 0, startH = 240, dragging = false, moved = false;
      const clearSplitSnap = () => {
        calBody.classList.remove(eventsFullClass, calendarFullClass);
        Storage.remove('outis.cal.splitSnap');
      };
      const onMove = (ev) => {
        if (!dragging) return;
        const y = ev.touches ? ev.touches[0].clientY : ev.clientY;
        const deltaY = startY - y;
        if (!moved && Math.abs(deltaY) < 3) return;
        if (!moved) {
          moved = true;
          calBody.style.setProperty('--cal-detail-h', Math.max(40, startH) + 'px');
          clearSplitSnap();
        }
        const vh = (window.visualViewport?.height) || window.innerHeight;
        const newH = clamp(startH + deltaY, 40, vh - 24);
        calBody.style.setProperty('--cal-detail-h', newH + 'px');
      };
      const onUp = () => {
        if (!dragging) return;
        dragging = false;
        splitter.classList.remove('cal-splitter-dragging');
        document.removeEventListener('pointermove', onMove);
        document.removeEventListener('pointerup', onUp);
        document.removeEventListener('touchmove', onMove);
        document.removeEventListener('touchend', onUp);
        if (moved) {
          const cur = calBody.style.getPropertyValue('--cal-detail-h');
          const px = parseInt(cur, 10);
          if (px) { Storage.set('outis.cal.detailH', String(px)); }
        }
      };
      const onDown = (ev) => {
        ev.preventDefault();
        dragging = true;
        moved = false;
        splitter.classList.add('cal-splitter-dragging');
        startY = ev.touches ? ev.touches[0].clientY : ev.clientY;
        const detail = body.querySelector('.cal-day-detail');
        startH = detail ? detail.getBoundingClientRect().height : 240;
        document.addEventListener('pointermove', onMove);
        document.addEventListener('pointerup', onUp, { once: false });
        document.addEventListener('touchmove', onMove, { passive: false });
        document.addEventListener('touchend', onUp);
      };
      splitter.addEventListener('pointerdown', onDown);
      splitter.addEventListener('touchstart', onDown, { passive: false });

      let _lastTap = 0;
      let _lastTouchSnap = 0;
      const snapSplit = () => {
        let target = '';
        if (calBody.classList.contains(eventsFullClass)) target = 'calendar';
        else if (calBody.classList.contains(calendarFullClass)) target = 'events';
        else {
          const calendarPane = body.querySelector('.cal-grid, .cal-wk-wrap');
          const detailPane = body.querySelector('.cal-day-detail');
          const calendarH = calendarPane?.getBoundingClientRect().height || 0;
          const detailH = detailPane?.getBoundingClientRect().height || 0;
          target = detailH >= calendarH ? 'events' : 'calendar';
        }
        calBody.classList.toggle(eventsFullClass, target === 'events');
        calBody.classList.toggle(calendarFullClass, target === 'calendar');
        calBody.style.removeProperty('--cal-detail-h');
        Storage.remove('outis.cal.detailH');
        Storage.set('outis.cal.splitSnap', target);
      };
      splitter.addEventListener('dblclick', () => {
        if (Date.now() - _lastTouchSnap < 500) return;
        snapSplit();
      });
      splitter.addEventListener('touchend', () => {
        const now = Date.now();
        if (now - _lastTap < 320) {
          _lastTouchSnap = now;
          snapSplit();
          _lastTap = 0;
        } else {
          _lastTap = now;
        }
      });
    }
  } catch {}

  // ── Quick-add input ─────────────────────────────────────────────
  const _qaInput = document.getElementById('cal-quickadd');
  const _qaStatus = document.getElementById('cal-quickadd-status');
  _initQuickAddHintCycle();
  const _qaRow = document.getElementById('cal-quickadd-row');
  if (_qaRow) _wireQuickAddList(_qaRow);
  if (_qaInput && !_qaInput._wired) {
    _qaInput._wired = true;
    let _qaSpin = null, _qaSpinTimer = null;
    wireQuickAdd({
      key: 'calendar',
      input: _qaInput,
      lists: () => _lists,
      chipHost: document.getElementById('cal-quickadd-chip'),
      busy: (on) => {
        calState._qaSubmitting = on;
        clearTimeout(_qaSpinTimer);
        if (_qaSpin) { try { _qaSpin.destroy(); } catch {} _qaSpin.element?.remove(); _qaSpin = null; }
        if (_qaStatus) _qaStatus.textContent = '';
        if (!on || !_qaStatus) return;
        _qaSpinTimer = setTimeout(async () => {
          try {
            const sp = (await import('../ui/widgets/spinner.js')).default;
            if (!calState._qaSubmitting) return;
            _qaSpin = sp.createWhirlpool(14);
            _qaSpin.element.style.cssText = 'display:inline-block;vertical-align:middle;position:relative;top:1px;left:-2px;margin-left:4px;';
            _qaStatus.appendChild(_qaSpin.element);
          } catch { _qaStatus.textContent = 'reading…'; }
        }, 250);
      },
      error: (msg) => uiModule.showToast?.(msg, { duration: 4000 }),
      save: async (body) => {
        if (_quickAddListId && !body.list) body.list = _quickAddListId;  // a ~List chip wins
        let created;
        try { created = await todosApi.createItem(body); } catch (err) {
          uiModule.showError('Quick add: ' + errorText(err, 'could not add the task'));
          return false;
        }
        const day = String(body.start || body.due || '').slice(0, 10);
        if (day) {
          calState._selectedDay = day;
          calState._currentDate = new Date(day + 'T00:00:00');
          if (created && created.id) calState._highlightEventUid = `todo:${created.id}`;
          uiModule.showToast?.(`Added "${body.title}"`);
        } else {
          uiModule.showToast?.(`Added "${body.title}" to Unscheduled`);
        }
        _taskChanged();
        return true;
      },
    });
    _qaInput.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !_qaInput.value) _qaInput.blur();
    });
    _qaInput.addEventListener('blur', () => {
      if (calState._renderPending) { calState._renderPending = false; _render(); }
    });
  }
  if (_qaInput && calState._qaPendingRestore) {
    _qaInput.value = calState._qaPendingRestore.value;
    _qaInput.focus();
    try {
      _qaInput.setSelectionRange(calState._qaPendingRestore.selStart, calState._qaPendingRestore.selEnd);
    } catch {}
    calState._qaPendingRestore = null;
  }
  if (!body._qaShortcutWired) {
    body._qaShortcutWired = true;
    document.addEventListener('keydown', (e) => {
      if (!calState._open) return;
      if (e.key !== 'q' && e.key !== 'Q') return;
      const tag = (document.activeElement?.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
      const inp = document.getElementById('cal-quickadd');
      if (inp) { e.preventDefault(); inp.focus(); inp.select(); }
    });
  }

  if (body && !body._pinchZoomWired) {
    body._pinchZoomWired = true;
    let pinchStart = 0, pinchActive = false, pinchFired = false;
    const dist = (ts) => Math.hypot(ts[0].clientX - ts[1].clientX, ts[0].clientY - ts[1].clientY);
    body.addEventListener('touchstart', (e) => {
      if (e.touches.length === 2) {
        pinchStart = dist(e.touches);
        pinchActive = true;
        pinchFired = false;
      }
    }, { passive: true });
    body.addEventListener('touchmove', (e) => {
      if (!pinchActive || pinchFired || e.touches.length !== 2) return;
      const ratio = dist(e.touches) / pinchStart;
      if (ratio > 1.35)      { _zoomView(+1); pinchFired = true; }
      else if (ratio < 0.7)  { _zoomView(-1); pinchFired = true; }
    }, { passive: true });
    body.addEventListener('touchend', (e) => {
      if (e.touches.length < 2) pinchActive = false;
    }, { passive: true });
  }

  if (body && !body._swipeWired) {
    body._swipeWired = true;
    let _sx = 0, _sy = 0, _t0 = 0, _tracking = false;
    body.addEventListener('touchstart', (e) => {
      if (!e.touches || e.touches.length !== 1) return;
      _sx = e.touches[0].clientX;
      _sy = e.touches[0].clientY;
      _t0 = Date.now();
      _tracking = true;
    }, { passive: true });
    body.addEventListener('touchend', (e) => {
      if (!_tracking) return;
      _tracking = false;
      const t = e.changedTouches && e.changedTouches[0];
      if (!t) return;
      const dx = t.clientX - _sx;
      const dy = t.clientY - _sy;
      const dt = Date.now() - _t0;
      if (Math.abs(dx) < 50) return;
      if (Math.abs(dx) < Math.abs(dy) * 1.3) return;
      if (dt > 600) return;
      if (dx < 0) document.getElementById('cal-next')?.click();
      else document.getElementById('cal-prev')?.click();
    }, { passive: true });
  }

  document.getElementById('cal-prev')?.addEventListener('click', () => {
    calState._selectedWeekSlot = null;
    calState._slideDir = -1;
    if (calState._view === 'year') calState._currentDate = new Date(calState._currentDate.getFullYear() - 1, 0, 1);
    else if (calState._view === 'week') calState._currentDate.setDate(calState._currentDate.getDate() - 7);
    else if (calState._view === 'agenda') calState._currentDate.setDate(calState._currentDate.getDate() - 30);
    else calState._currentDate = new Date(calState._currentDate.getFullYear(), calState._currentDate.getMonth() - 1, 1);
    calState._selectedDay = (calState._view === 'month' || calState._view === 'week') ? _ds(calState._currentDate) : null;
    _render();
    _navStep();
  });
  document.getElementById('cal-next')?.addEventListener('click', () => {
    // Collapse hovered week card now; stale :hover otherwise.
    body.querySelectorAll('.cal-wk-block-crowded').forEach(block => {
      block.classList.remove('cal-wk-block-crowded');
    });
    calState._selectedWeekSlot = null;
    calState._slideDir = 1;
    if (calState._view === 'year') calState._currentDate = new Date(calState._currentDate.getFullYear() + 1, 0, 1);
    else if (calState._view === 'week') calState._currentDate.setDate(calState._currentDate.getDate() + 7);
    else if (calState._view === 'agenda') calState._currentDate.setDate(calState._currentDate.getDate() + 30);
    else calState._currentDate = new Date(calState._currentDate.getFullYear(), calState._currentDate.getMonth() + 1, 1);
    calState._selectedDay = (calState._view === 'month' || calState._view === 'week') ? _ds(calState._currentDate) : null;
    _render();
    _navStep();
  });
  document.getElementById('cal-today')?.addEventListener('click', () => {
    calState._selectedWeekSlot = null;
    calState._currentDate = new Date();
    calState._selectedDay = _today();
    calState._scrollToSelectedDayOnRender = true;
    _render();
    _navStep();
  });
  document.getElementById('cal-settings')?.addEventListener('click', () => _showCalSettings());
  document.getElementById('cal-unsched-toggle')?.addEventListener('click', () => _setUnschedOpen(!calState._unschedOpen));
  document.getElementById('cal-notice-retry')?.addEventListener('click', async () => {
    await _fetchCalendars();
    calState._allEvents = {}; calState._fetchedRanges = [];
    _render();
  });
  document.getElementById('cal-sync')?.addEventListener('click', async () => {
    const btn = document.getElementById('cal-sync');
    btn?.classList.add('cal-syncing');
    window._calSyncing = true;
    calState._allEvents = {};
    calState._fetchedRanges = [];
    Storage.remove(LS_KEY);

    const _range = (calState._view === 'year')
      ? [`${calState._currentDate.getFullYear()}-01-01`, `${calState._currentDate.getFullYear() + 1}-01-01`]
      : (calState._view === 'week') ? _weekRange(calState._currentDate) : _monthRange(calState._currentDate);
    const minSpin = new Promise(r => setTimeout(r, 700));
    try {
      await Promise.all([
        _fetchCalendars().then(() => _fetchEvents(_range[0], _range[1], /*force*/ true)).catch(() => {}),
        minSpin,
      ]);
    } finally {
      window._calSyncing = false;
      window._calSyncDone = true;
      _render();
      setTimeout(() => {
        window._calSyncDone = false;
        if (calState._open) _render();
      }, 900);
      if (uiModule?.showToast) uiModule.showToast('Calendar refreshed');
    }
  });
  const _addClick = (e, openFn) => {
    if (window.innerWidth <= 768) {
      const plus = e.currentTarget.querySelector('.cal-add-plus');
      if (plus) {
        plus.classList.add('cal-add-spinning');
        setTimeout(() => plus.classList.remove('cal-add-spinning'), 360);
      }
      setTimeout(openFn, 220);
    } else {
      openFn();
    }
  };
  const _tryQuickAddFromButton = () => {
    const qa = document.getElementById('cal-quickadd');
    if (qa && qa.value.trim()) {
      qa.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
      return true;
    }
    return false;
  };
  document.getElementById('cal-add')?.addEventListener('click', (e) => _addClick(e, () => { if (!_tryQuickAddFromButton()) _showEventForm(null, calState._selectedDay || _today()); }));
  document.getElementById('cal-add-day')?.addEventListener('click', () => { if (!_tryQuickAddFromButton()) _showEventForm(null, calState._selectedDay); });

  document.getElementById('cal-more')?.addEventListener('click', (e) => {
    const btn = e.currentTarget;
    const r = btn.getBoundingClientRect();
    const fire = (id) => () => document.getElementById(id)?.click();
    const ic = (id) => document.getElementById(id)?.querySelector('svg')?.outerHTML || '';
    const items = [
      { label: 'Calendar settings', icon: ic('cal-settings'), action: fire('cal-settings') },
      { label: 'Refresh', icon: ic('cal-sync'), action: fire('cal-sync') },
    ];
    const lists = document.getElementById('cal-filter-toggle');
    if (lists) items.push({ label: lists.title || 'Lists', icon: ic('cal-filter-toggle'), action: fire('cal-filter-toggle') });
    items.push({ label: 'Unscheduled', icon: ic('cal-unsched-toggle'), checked: calState._unschedOpen, action: fire('cal-unsched-toggle') });
    openContextMenu(items, { x: r.left, y: r.bottom + 4, returnFocus: btn, keyboard: e.detail === 0 });
  });

  if (window.innerWidth <= 768) {
    const addBtn = document.getElementById('cal-add');
    const qaRow = document.getElementById('cal-quickadd-row');
    if (addBtn && qaRow) {
      let wrap = qaRow.parentElement;
      if (!wrap?.classList.contains('cal-quickadd-wrap')) {
        wrap = document.createElement('div');
        wrap.className = 'cal-quickadd-wrap';
        qaRow.parentElement?.insertBefore(wrap, qaRow);
        wrap.appendChild(qaRow);
      }
      if (addBtn.parentElement !== wrap) wrap.appendChild(addBtn);
    }
  }

  const searchInput = document.getElementById('cal-search');
  if (searchInput) {
    if (document.activeElement?.id === 'cal-search') {
      searchInput.focus();
      const len = searchInput.value.length;
      try { searchInput.setSelectionRange(len, len); } catch {}
    }
    searchInput.addEventListener('input', (e) => {
      calState._searchQuery = e.target.value.trim();
      _updateDaySearchResults();
    });
    searchInput.addEventListener('focus', () => {
      if (window.innerWidth > 768) return;
      const calBody = document.getElementById('cal-body');
      if (!calBody) return;
      const vh = (window.visualViewport?.height) || window.innerHeight;
      const target = vh - 24;
      const cur = parseInt(calBody.style.getPropertyValue('--cal-detail-h'), 10) || 0;
      if (cur >= target - 24) return;
      calBody.style.setProperty('--cal-detail-h', target + 'px');
    });
  }

  body.querySelectorAll('.cal-view-btn').forEach(b => b.addEventListener('click', () => {
    const calBody = document.getElementById('cal-body');
    const detail = calBody?.querySelector('.cal-day-detail');
    const bodyHeight = calBody?.getBoundingClientRect().height || 0;
    const detailHeight = detail?.getBoundingClientRect().height || 0;
    const drawerWasPinnedOpen = calBody?.classList.contains('cal-events-full') ||
      Storage.get('outis.cal.splitSnap') === 'events' ||
      (bodyHeight > 0 && detailHeight >= bodyHeight - 40);
    if (drawerWasPinnedOpen && calBody) {
      calBody.classList.remove('cal-events-full', 'cal-calendar-full');
      calBody.style.removeProperty('--cal-detail-h');
      Storage.remove('outis.cal.detailH');
      Storage.remove('outis.cal.splitSnap');
    }
    calState._view = b.dataset.view;
    calState._searchQuery = '';
    calState._selectedDay = (calState._view === 'month' || calState._view === 'week') ? _ds(calState._currentDate) : null;
    calState._selectedWeekSlot = null;
    if (calState._view === 'agenda') calState._currentDate = new Date();
    _render();
    _navStep();
  }));
  body.querySelector('#cal-filter-toggle')?.addEventListener('click', () => {
    calState._filtersCollapsed = !calState._filtersCollapsed;
    Storage.setBool('cal-filters-collapsed', calState._filtersCollapsed);
    _render();
  });
  body.querySelectorAll('.cal-filter-item').forEach(it => {
    makeActivatable(it);
    it.setAttribute('aria-pressed', it.classList.contains('cal-filter-off') ? 'false' : 'true');
  });
  body.querySelectorAll('.cal-filter-item').forEach(it => it.addEventListener('click', (e) => {
    const href = it.dataset.href;
    const listKey = it.dataset.list;
    if (listKey) {
      if (e.shiftKey || e.ctrlKey || e.metaKey) {
        calState._soloList = '';
        _hiddenLists.has(listKey) ? _hiddenLists.delete(listKey) : _hiddenLists.add(listKey);
      } else {
        _hiddenLists.clear();
        calState._soloList = calState._soloList === listKey ? '' : listKey;
      }
      _syncListFilterAttr();
    } else if (href) {
      _hiddenCals.has(href) ? _hiddenCals.delete(href) : _hiddenCals.add(href);
    }
    _render();
  }));
  body.querySelectorAll('.cal-day[data-date]').forEach(cell => cell.addEventListener('click', (e) => {
    if (e.target.closest('.cal-event-item,.cal-multiday')) return;
    const d = cell.dataset.date;
    const row = e.target.closest('.cal-event-row[data-uid]');
    if (row) {
      const ev = _events.find(x => x.uid === row.dataset.uid);
      if (ev) {
        calState._selectedDay = d;
        _showEventForm(ev);
        return;
      }
    }
    const drawerAdjusted = _adjustDayDrawerForSelection(body, d);
    if (calState._selectedDay === d && !drawerAdjusted) {
      if (!e.target.closest('.cal-event-more')) _showEventForm(null, d);
      return;
    }
    calState._selectedDay = d;
    calState._scrollToSelectedDayOnRender = true;
    _render();
    _navStep();
  }));
  _wireDayCellKeyboard(body);
  body.querySelectorAll('.cal-event-item, .cal-agenda-event, .cal-wk-block, .cal-wk-allday-event').forEach(it => makeActivatable(it, { label: it.getAttribute('title') || '' }));
  body.querySelectorAll('.cal-event-item').forEach(it => it.addEventListener('click', (e) => {
    if (e.target.closest('.cal-event-more, .cal-event-source, a[href]')) return;
    const ev = _events.find(e => e.uid === it.dataset.uid);
    if (ev) _showEventForm(ev);
  }));
  _wireQuickDelete(body);

  body.querySelectorAll('[draggable="true"][data-uid]').forEach(el => {
    el.addEventListener('dragstart', (e) => {
      if (e.target.closest?.('.cal-edge')) { e.preventDefault(); return; }
      calState._dragUid = el.dataset.uid;
      calState._dragTodoId = null;
      calState._dragGrabDay = (_dropTargetAt(e.clientX, e.clientY)?.day) || el.closest('[data-date]')?.dataset.date || null;
      try { e.dataTransfer.setData('text/x-cal-uid', calState._dragUid); } catch (_) {}
      e.dataTransfer.effectAllowed = 'move';
      el.classList.add('cal-dragging');
    });
    el.addEventListener('dragend', () => {
      el.classList.remove('cal-dragging');
      calState._dragUid = null;
      calState._dragGrabDay = null;
      _clearDropMarks();
    });
  });
  if (!body._dndWired) {
    body._dndWired = true;
    body.addEventListener('dragover', (e) => {
      if (!calState._dragUid && !calState._dragTodoId) return;
      const target = _dropTargetAt(e.clientX, e.clientY, e.target);
      if (!target || target.kind === 'unsched') return;
      e.preventDefault();
      _markDropTarget(target);
    });
    body.addEventListener('dragleave', (e) => {
      if (!body.contains(e.relatedTarget)) _clearDropMarks();
    });
    body.addEventListener('drop', async (e) => {
      if (!calState._dragUid && !calState._dragTodoId) return;
      e.preventDefault();
      e.stopPropagation();
      _clearDropMarks();
      const target = _dropTargetAt(e.clientX, e.clientY, e.target);
      const uid = calState._dragUid, todoId = calState._dragTodoId, grabDay = calState._dragGrabDay;
      calState._dragUid = null; calState._dragTodoId = null; calState._dragGrabDay = null;
      if (!target) return;
      if (todoId) { await _scheduleAt(todoId, target); return; }
      const ev = _findEventByUid(uid);
      if (ev && _isTodo(ev)) await _dropTask(ev, target, grabDay);
    });
  }
  _wireEdgeResize(body);
}
