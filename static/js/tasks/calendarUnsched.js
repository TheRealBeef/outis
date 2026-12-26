/** Calendar Unscheduled pane: undated tasks, filters, Schedule picker. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { emptyHtml, errorHtml, loadingHtml } from '../ui/widgets/panelStates.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { bindMenuDismiss } from '../ui/window/escMenuStack.js';
import { CLOSE_ICON } from '../ui/window/shell.js';
import * as todosApi from './api.js';
import { _trashIcon, _moreIcon, _addDays, _firstDay, _lastDay } from './calendarUtils.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { esc as _e } from '../ui/widgets/escape.js';
import Storage from '../ui/boot/storage.js';
import { upgradeDateFields } from '../ui/widgets/dateField.js';
import { placeNear } from '../ui/widgets/placement.js';
import { calState } from './calendarState.js';
import {
  _lists, _unschedFilter, _isTodo, _patchTask, _spanBody, _refuseRepeating, _isoAt, _deleteTask,
  _clearTaskDate,
} from './calendarData.js';
import { _today, _navStep, _cssColorSafe, _findEventByUid, _calIcon, _unschedIcon } from './calendarItems.js';
import { _clearDropMarks, _scheduleAt } from './calendarDrag.js';
import { _openTaskEditor } from './calendarEditor.js';
import { _hhmm, _eventDurationMinutes } from './calendarFormat.js';

export let _unschedTags = [];
let _unschedSeq = 0;
let _unschedLoading = false;

export function _setUnschedOpen(open) {
  calState._unschedOpen = !!open;
  Storage.setBool('cal-unsched-open', calState._unschedOpen);
  const btn = document.getElementById('cal-unsched-toggle');
  if (btn) { btn.classList.toggle('active', calState._unschedOpen); btn.setAttribute('aria-pressed', calState._unschedOpen ? 'true' : 'false'); }
  _renderUnsched();
  if (calState._unschedOpen) {
    _loadUnsched();
    requestAnimationFrame(() => document.getElementById('cal-unsched-q')?.focus({ preventScroll: true }));
  } else {
    document.getElementById('cal-unsched-toggle')?.focus({ preventScroll: true });
  }
}

export async function _loadUnsched() {
  const seq = ++_unschedSeq;
  _unschedLoading = true;
  const params = { view: 'unscheduled', list_id: _unschedFilter.list, tag: _unschedFilter.tag, q: _unschedFilter.q };
  try {
    const [items, tags] = await Promise.all([
      todosApi.items(params),
      todosApi.tags().catch(() => _unschedTags),
    ]);
    if (seq !== _unschedSeq) return;
    _unschedLoading = false;
    calState._unschedItems = items;
    _unschedTags = tags || [];
    calState._unschedLoaded = true;
  } catch (e) {
    if (seq !== _unschedSeq) return;
    calState._unschedItems = [];
    calState._unschedLoaded = 'error';
  }
  _unschedLoading = false;
  _renderUnschedList();
}

export function _renderUnsched() {
  const pane = document.getElementById('cal-unsched');
  const content = calState._modal?.querySelector('.cal-modal-content');
  if (!pane) return;
  content?.classList.toggle('cal-unsched-open', calState._unschedOpen);
  pane.hidden = !calState._unschedOpen;
  if (!calState._unschedOpen) return;
  if (!pane.dataset.built) {
    pane.dataset.built = '1';
    pane.innerHTML = `
      <div class="cal-unsched-head">
        <span class="cal-unsched-title">${_unschedIcon}<span>Unscheduled</span></span>
        <span class="cal-unsched-count" id="cal-unsched-count"></span>
        <button type="button" class="cal-nav cal-unsched-close" id="cal-unsched-close" title="Close" aria-label="Close Unscheduled">${CLOSE_ICON}</button>
      </div>
      <div class="cal-unsched-filters">
        <input type="search" class="cal-input" id="cal-unsched-q" placeholder="Search" aria-label="Search unscheduled tasks">
        <select class="cal-input" id="cal-unsched-list" aria-label="List"></select>
        <select class="cal-input" id="cal-unsched-tag" aria-label="Tag"></select>
      </div>
      <div class="cal-unsched-hint" id="cal-unsched-hint"></div>
      <div class="cal-unsched-list" id="cal-unsched-list-box" role="list" aria-label="Unscheduled tasks"></div>`;
    _wireUnschedPane(pane);
  }
  if (!calState._unschedLoaded && !_unschedLoading) _loadUnsched();
  _renderUnschedList();
}

function _renderUnschedList() {
  const pane = document.getElementById('cal-unsched');
  if (!pane || pane.hidden || !pane.dataset.built) return;
  const listSel = pane.querySelector('#cal-unsched-list');
  const tagSel = pane.querySelector('#cal-unsched-tag');
  if (listSel) {
    listSel.innerHTML = `<option value="">All lists</option>` + _lists.filter(l => !l.closed)
      .map(l => `<option value="${_e(l.id)}"${l.id === _unschedFilter.list ? ' selected' : ''}>${_e(l.is_inbox ? 'Inbox' : l.name)}</option>`).join('');
  }
  if (tagSel) {
    tagSel.innerHTML = `<option value="">All tags</option>` + _unschedTags
      .map(t => `<option value="${_e(t.name)}"${t.name === _unschedFilter.tag ? ' selected' : ''}>#${_e(t.label || t.name)}</option>`).join('');
  }
  const hint = pane.querySelector('#cal-unsched-hint');
  if (hint) {
    const touch = window.matchMedia?.('(pointer: coarse)').matches;
    hint.textContent = touch
      ? 'Tap a task to pick its day and time.'
      : 'Drag a task onto a day (all day) or a time in Week (1 h). Drag a dated task here to clear its date.';
  }
  const box = pane.querySelector('#cal-unsched-list-box');
  const count = pane.querySelector('#cal-unsched-count');
  if (count) count.textContent = calState._unschedLoaded === true && calState._unschedItems.length ? String(calState._unschedItems.length) : '';
  if (!box) return;
  if (!calState._unschedLoaded) { box.innerHTML = loadingHtml(); return; }
  if (calState._unschedLoaded === 'error') {
    box.innerHTML = errorHtml({ text: 'Unscheduled tasks could not be loaded.', compact: true, className: 'cal-empty', action: { label: 'Retry', data: { act: 'unsched-retry' } } });
    return;
  }
  if (!calState._unschedItems.length) {
    const filtered = _unschedFilter.q || _unschedFilter.list || _unschedFilter.tag;
    box.innerHTML = emptyHtml({ text: filtered ? 'Nothing matches.' : 'Every open task has a date.', compact: true, className: 'cal-empty' });
    return;
  }
  box.innerHTML = calState._unschedItems.map(it => {
    const lst = _lists.find(l => l.id === it.list_id);
    const dot = lst && lst.color ? _cssColorSafe(lst.color) : 'var(--border)';
    const meta = [lst ? (lst.is_inbox ? 'Inbox' : lst.name) : '', ...(it.tags || []).map(t => '#' + t)].filter(Boolean).join(' · ');
    return `<div class="cal-unsched-item" role="listitem" tabindex="0" draggable="true" data-todo="${_e(it.id)}" title="${_e(it.title)}">
      <span class="cal-event-row-dot" style="background:${_e(dot)}"></span>
      <span class="cal-unsched-main"><span class="cal-unsched-name">${_e(it.title)}</span>${meta ? `<span class="cal-unsched-meta">${_e(meta)}</span>` : ''}</span>
      <button type="button" class="cal-event-more" data-act="unsched-menu" title="More actions" aria-label="More actions">${_moreIcon}</button>
    </div>`;
  }).join('');
}

function _wireUnschedPane(pane) {
  let qTimer = null;
  pane.addEventListener('input', (e) => {
    if (e.target.id !== 'cal-unsched-q') return;
    clearTimeout(qTimer);
    qTimer = setTimeout(() => { _unschedFilter.q = e.target.value.trim(); _loadUnsched(); }, 250);
  });
  pane.addEventListener('change', (e) => {
    if (e.target.id === 'cal-unsched-list') { _unschedFilter.list = e.target.value; _loadUnsched(); }
    else if (e.target.id === 'cal-unsched-tag') { _unschedFilter.tag = e.target.value; _loadUnsched(); }
  });
  pane.addEventListener('click', (e) => {
    if (e.target.closest('#cal-unsched-close')) { _setUnschedOpen(false); return; }
    if (e.target.closest('[data-act="unsched-retry"]')) { _loadUnsched(); return; }
    const row = e.target.closest('.cal-unsched-item');
    if (!row) return;
    const item = calState._unschedItems.find(i => i.id === row.dataset.todo);
    if (!item) return;
    const more = e.target.closest('[data-act="unsched-menu"]');
    if (more) { e.stopPropagation(); _unschedMenu(item, more); return; }
    _openSchedulePicker({ todo_id: item.id, summary: item.title }, row);
  });
  pane.addEventListener('keydown', (e) => {
    const row = e.target.closest('.cal-unsched-item');
    if (!row || e.target !== row) return;
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      _openSchedulePicker({ todo_id: row.dataset.todo, summary: row.title }, row);
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const rows = [...pane.querySelectorAll('.cal-unsched-item')];
      rows[rows.indexOf(row) + (e.key === 'ArrowDown' ? 1 : -1)]?.focus();
    }
  });
  pane.addEventListener('dragstart', (e) => {
    const row = e.target.closest?.('.cal-unsched-item');
    if (!row) return;
    calState._dragTodoId = row.dataset.todo;
    calState._dragUid = null;
    try { e.dataTransfer.setData('text/x-todo-id', calState._dragTodoId); } catch (_) {}
    e.dataTransfer.effectAllowed = 'move';
    row.classList.add('cal-dragging');
  });
  pane.addEventListener('dragend', (e) => {
    e.target.closest?.('.cal-unsched-item')?.classList.remove('cal-dragging');
    calState._dragTodoId = null;
    _clearDropMarks();
    pane.classList.remove('cal-unsched-drop');
  });
  // Dated task dropped here loses date.
  pane.addEventListener('dragover', (e) => {
    if (!calState._dragUid) return;
    e.preventDefault();
    pane.classList.add('cal-unsched-drop');
  });
  pane.addEventListener('dragleave', (e) => {
    if (!pane.contains(e.relatedTarget)) pane.classList.remove('cal-unsched-drop');
  });
  pane.addEventListener('drop', async (e) => {
    if (!calState._dragUid) return;
    e.preventDefault();
    pane.classList.remove('cal-unsched-drop');
    const ev = _findEventByUid(calState._dragUid);
    calState._dragUid = null;
    if (ev && _isTodo(ev)) await _clearTaskDate(ev);
  });
}

function _unschedMenu(item, anchor) {
  document.querySelectorAll('.cal-event-dropdown').forEach(d => { if (typeof d._dismiss === 'function') d._dismiss(); else d.remove(); });
  const dropdown = document.createElement('div');
  dropdown.className = 'cal-event-dropdown';
  dropdown.setAttribute('role', 'menu');
  const rect = anchor.getBoundingClientRect();
  dropdown.style.cssText = `position:fixed;z-index:${topPortalZ()};min-width:170px;background:var(--panel,var(--bg));border:1px solid var(--border);border-radius:8px;box-shadow:0 8px 24px rgba(0,0,0,0.3);padding:4px;font-size:var(--text-sm);top:${rect.bottom + 4}px;left:0px;visibility:hidden;`;
  let closeMenu = () => dropdown.remove();
  const add = (icon, label, fn, danger) => {
    const it = document.createElement('button');
    it.type = 'button';
    it.setAttribute('role', 'menuitem');
    it.className = 'dropdown-item-compact' + (danger ? ' dropdown-item-danger' : '');
    it.innerHTML = `<span class="dropdown-icon">${icon}</span><span>${label}</span>`;
    it.addEventListener('click', (e) => { e.stopPropagation(); closeMenu(); fn(); });
    dropdown.appendChild(it);
  };
  const editIcon = svgIcon('square-pen', { size: 12 });
  add(_calIcon, 'Schedule…', () => _openSchedulePicker({ todo_id: item.id, summary: item.title }, anchor));
  add(editIcon, 'Edit', () => { _navStep({ task: item.id }); _openTaskEditor(item.id); });
  add(_trashIcon, 'Move to Trash', () => _deleteTask({ todo_id: item.id, summary: item.title }), true);
  document.body.appendChild(dropdown);
  placeNear(rect, dropdown, { align: 'end' });
  dropdown.style.visibility = '';
  closeMenu = bindMenuDismiss(dropdown, () => dropdown.remove(), (ev2) => !dropdown.contains(ev2.target) && ev2.target !== anchor);
  dropdown.querySelector('button')?.focus();
}

const _SCHED_LENGTHS = [['15m', '15 min'], ['30m', '30 min'], ['45m', '45 min'], ['1h', '1 hour'], ['1h30m', '1.5 hours'], ['2h', '2 hours'], ['3h', '3 hours']];

export function _openSchedulePicker(target, anchor) {
  const ev = target && target.dtstart ? target : null;
  const day = ev ? _firstDay(ev) : (calState._selectedDay || _today());
  const time = ev && !ev.all_day ? _hhmm(ev.dtstart) : '';
  const _lenMin = (v) => { const m = String(v).match(/^(?:(\d+)h)?(?:(\d+)m)?$/); return m ? (Number(m[1] || 0) * 60 + Number(m[2] || 0)) : 0; };
  let lengths = _SCHED_LENGTHS, selectedLen = '1h';
  if (ev && !ev.all_day && ev.dtend && ev.dtend !== ev.dtstart) {
    const keep = _eventDurationMinutes(ev);
    const match = _SCHED_LENGTHS.find(([v]) => _lenMin(v) === keep);
    if (match) selectedLen = match[0];
    else { selectedLen = `${keep}m`; lengths = [[selectedLen, `Keep length (${keep} min)`], ..._SCHED_LENGTHS]; }
  }
  // styledDialog (Escape, backdrop, Tab trap, focus return).
  const dlg = uiModule.styledDialog({
    id: 'cal-sched-pop', title: 'Schedule', className: 'cal-sched-box', portal: true,
    body: `
        <p class="cal-sched-name">${_e(target.summary || 'Task')}</p>
        <div class="cal-sched-grid">
          <label for="cal-sched-day">Day</label>
          <input type="date" class="cal-input" id="cal-sched-day" value="${_e(day)}">
          <label for="cal-sched-time">Time</label>
          <input type="time" class="cal-input" id="cal-sched-time" value="${_e(time)}" aria-describedby="cal-sched-time-hint">
          <label for="cal-sched-len">Length</label>
          <select class="cal-input" id="cal-sched-len">${lengths.map(([v, l]) => `<option value="${v}"${v === selectedLen ? ' selected' : ''}>${l}</option>`).join('')}</select>
        </div>
        <div class="cal-sched-hint" id="cal-sched-time-hint">No time = all day.</div>`,
    foot: `
        <button type="button" class="confirm-btn confirm-btn-secondary" data-choice="cancel">Cancel</button>
        <button type="button" class="confirm-btn" data-choice="ok">Schedule</button>`,
    focus: '#cal-sched-day',
    onClose: () => { if (anchor?.isConnected) anchor.focus?.({ preventScroll: true }); },
  });
  const { overlay } = dlg;
  upgradeDateFields(overlay.querySelector('.cal-sched-grid'));
  overlay.querySelector('#cal-sched-day')?.focus();
  dlg.foot.style.cssText = 'gap:8px;flex-wrap:wrap;';
  const timeEl = overlay.querySelector('#cal-sched-time');
  const lenEl = overlay.querySelector('#cal-sched-len');
  const syncLen = () => { lenEl.disabled = !timeEl.value; };
  timeEl.addEventListener('input', syncLen);
  syncLen();
  const close = () => dlg.close(null);
  const submit = async () => {
    const d = overlay.querySelector('#cal-sched-day').value;
    if (!d) { overlay.querySelector('#cal-sched-day').focus(); return; }
    const t = timeEl.value;
    const minutes = t ? (Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5))) : null;
    close();
    const where = minutes === null ? { kind: 'day', day: d } : { kind: 'slot', day: d, minutes };
    if (ev) {
      if (_refuseRepeating(ev)) return;
      const spanDays = ev.all_day ? Math.round((Date.parse(_lastDay(ev) + 'T00:00:00Z') - Date.parse(_firstDay(ev) + 'T00:00:00Z')) / 86400000) : 0;
      const body = minutes === null
        ? { start: d, due: _addDays(d, spanDays), all_day: true }
        : { start: _isoAt(d, minutes), duration: lenEl.value, all_day: false };
      await _patchTask(ev.todo_id, body, { label: 'Task scheduled', undo: _spanBody(ev) });
    } else {
      await _scheduleAt(target.todo_id, where, { duration: lenEl.value });
    }
    calState._selectedDay = d;
    calState._currentDate = new Date(d + 'T00:00:00');
  };
  overlay.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && e.target.tagName !== 'BUTTON' && e.target.tagName !== 'SELECT') { e.preventDefault(); submit(); }
  });
  overlay.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-choice]');
    if (!btn) return;
    if (btn.dataset.choice === 'ok') submit(); else close();
  });
}
