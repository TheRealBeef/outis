/** Calendar item editor: task editor (tasks/detail.js), drafts, subscribed event details, new task. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { errorText, loadingHtml } from '../ui/widgets/panelStates.js';
import { CLOSE_ICON } from '../ui/window/shell.js';
import * as todosApi from './api.js';
import { renderDetail, renderComments, wireDetail } from './detail.js';
import { _localDateOf, _firstDay, _lastDay } from './calendarUtils.js';
import { esc as _e } from '../ui/widgets/escape.js';
import { calState } from './calendarState.js';
import { _lists, _quickAddListId, _isTodo, _soloListId, _taskChanged } from './calendarData.js';
import { _today, _navStep, _calColor, _fetchEventByUid } from './calendarItems.js';
import { _render } from './calendarRender.js';
import { _unschedTags } from './calendarUnsched.js';
import { _fmtDate, _fmtTime, _tzOffsetForDate, _locHTML } from './calendarFormat.js';


export function _showEventForm(existing, defaultDate, defaultEndDate) {
  if (existing && _isTodo(existing)) { _navStep({ task: existing.todo_id }); _openTaskEditor(existing.todo_id); return; }
  if (existing) { if (existing.uid) _navStep({ ev: existing.uid }); _showEventDetails(existing); return; }
  _showNewTaskForm(defaultDate, defaultEndDate);
}

let _ticktickConfigured = null;

function _editorError(e) {
  uiModule.showToast?.(errorText(e, 'That did not go through.'), { duration: 4000 });
}

export function _closeTaskEditor() {
  const ed = calState._taskEditor;
  calState._taskEditor = null;
  _discardFreshTask(ed);
  _render();
  _navStep();
}

export function _discardFreshTask(ed) {
  if (!ed || !ed.fresh || ed.touched || !ed.freshId) return;
  todosApi.discardDrafts([ed.freshId]).catch((err) => {
    console.warn('[calendar] empty draft not removed', err);
    uiModule.showError("Couldn't remove the empty new task; delete it by hand.");
  }).finally(() => _taskChanged());
}

async function _reviveDraft(ed, err, item) {
  if (!ed.fresh || !ed.freshId || ed.id !== ed.freshId || !item || err?.status !== 404) return false;
  const body = { title: item.title || NEW_TASK_TITLE, all_day: !!item.all_day };
  const start = item.all_day ? item.start_day : item.start;
  const due = item.all_day ? item.day : item.due;
  if (start) body.start = start;
  if (due) body.due = due;
  if (item.list_id) body.list = item.list_id;
  let created;
  try { created = await todosApi.createItem(body); } catch (_) { return false; }
  if (!created?.id || calState._taskEditor !== ed) return false;
  ed.id = created.id;
  if (ed.item) ed.item = { ...ed.item, id: created.id };
  ed.freshId = null;
  return true;
}

export async function _openTaskEditor(todoId, { fresh = false } = {}) {
  const body = document.getElementById('cal-body');
  if (!body || !todoId) return;
  calState._selectedWeekSlot = null;
  body.innerHTML = `<div class="cal-form cal-task-editor"><div class="todos-detail cal-todo-detail" id="cal-todo-detail" role="region" aria-label="Task details">${loadingHtml()}</div></div>`;
  const pane = body.querySelector('#cal-todo-detail');
  _discardFreshTask(calState._taskEditor);
  const ed = { id: todoId, item: null, pane, fresh, touched: false, freshId: fresh ? todoId : null };
  calState._taskEditor = ed;
  const editing = () => {
    const a = document.activeElement;
    return !!(a && pane.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) && a.type !== 'checkbox');
  };
  wireDetail(pane, {
    item: () => (calState._taskEditor === ed ? ed.item : null),
    save: async (patch, { quiet = false } = {}) => {
      const textOnly = Object.keys(patch).every(k => k === 'title' || k === 'content');
      const snapshot = ed.item;
      if (textOnly && ed.item) ed.item = { ...ed.item, ...patch };
      const first = !ed.touched;
      ed.touched = true;
      let failed = false;
      try { await todosApi.updateItem(ed.id, patch); } catch (e) {
        if (!(first && await _reviveDraft(ed, e, snapshot) && await todosApi.updateItem(ed.id, patch).then(() => true, () => false))) {
          _editorError(e); failed = true;
        }
      }
      if (failed || !((quiet || textOnly) && editing())) await _editorShow(ed, ed.id);
      if (!failed) _taskChanged();
      return !failed;
    },
    select: (id) => _editorShow(ed, id),
    close: () => _closeTaskEditor(),
    changed: () => { ed.touched = true; _taskChanged(); },
    addSubtask: async (item, text) => {
      const first = !ed.touched;
      ed.touched = true;
      const add = (parent) => todosApi.createItem({ title: text, parent, list: item.list_id });
      try { return await add(item.id); } catch (e) {
        if (!first || !ed.fresh || item.id !== ed.freshId) throw e;
        const gone = await todosApi.item(item.id).then(() => null, (err) => err);
        if (!gone || !(await _reviveDraft(ed, gone, ed.item || item))) throw e;
        return add(ed.id);
      }
    },
    setDone: async (id, done) => {
      const first = !ed.touched;
      ed.touched = true;
      try { await todosApi.completeItem(id, done); return true; } catch (e) {
        if (first && id === ed.id && await _reviveDraft(ed, e, ed.item)
            && await todosApi.completeItem(ed.id, done).then(() => true, () => false)) return true;
        _editorError(e); return false;
      }
    },
    remove: async (item) => {
      ed.touched = true;
      let out;
      try { out = await todosApi.deleteItem(item.id); } catch (e) { _editorError(e); return; }
      _taskChanged();
      _closeTaskEditor();
      todosApi.undoDelete(out, `Moved "${item.title}" to the Trash`, () => _taskChanged());
    },
    error: _editorError,
    confirm: (text, opts) => uiModule.styledConfirm(text, opts),
    notice: (text) => uiModule.showToast?.(text, { duration: 4000 }),
  });
  await _editorShow(ed, todoId, { focus: true });
  if (fresh && calState._taskEditor === ed) {
    const title = pane.querySelector('.todo-detail-title');
    if (title && !window.matchMedia?.('(pointer: coarse)').matches) { title.focus({ preventScroll: true }); title.select(); }
  }
}

async function _editorShow(ed, id, { focus = false } = {}) {
  if (calState._taskEditor !== ed) return;
  let item;
  try { item = await todosApi.item(id); } catch (e) {
    _editorError(e);
    if (!ed.item) _closeTaskEditor();
    return;
  }
  const [subtasks, tags] = await Promise.all([
    item.kind === 'note' ? [] : todosApi.subtasks(id).catch(() => []),
    _unschedTags.length ? _unschedTags : todosApi.tags().catch(() => []),
  ]);
  if (calState._taskEditor !== ed) return;
  ed.id = id;
  ed.item = item;
  renderDetail(ed.pane, item, { lists: _lists, tags: (tags || []).map(t => t.name), subtasks, connected: !!_ticktickConfigured });
  const back = ed.pane.querySelector('.todo-detail-back');
  if (back) {
    back.title = 'Back to the calendar (Esc)';
    back.setAttribute('aria-label', 'Back to the calendar');
    back.dataset.calCancel = '';  // clicked by ui.js Escape arbiter
  }
  const entHost = ed.pane.querySelector('[data-section="entities"]');
  if (entHost) {
    import('../entities/chips.js').then(m => m.mountEntityChips(entHost, { targetType: 'task', targetId: id }))
      .catch(() => entHost.remove());
  }
  if (_ticktickConfigured === null) {
    _ticktickConfigured = await todosApi.syncStatus().then(st => !!(st && st.configured), () => false);
  }
  if (_ticktickConfigured) {
    todosApi.comments(id).then(c => { if (calState._taskEditor === ed && ed.id === id) renderComments(ed.pane, c); }, () => {});
  }
  if (focus && !ed.pane.contains(document.activeElement)) {
    if (window.matchMedia?.('(pointer: coarse)').matches) { ed.pane.setAttribute('tabindex', '-1'); ed.pane.focus({ preventScroll: true }); }
    else ed.pane.querySelector('.todo-detail-title')?.focus({ preventScroll: true });
  }
}

export function _showEventDetails(ev, { fresh = false } = {}) {
  const body = document.getElementById('cal-body');
  if (!body || !ev) return;
  calState._selectedWeekSlot = null;
  const cal = calState._calendars.find(c => c.href === ev.calendar_href);
  const first = _firstDay(ev), last = _lastDay(ev);
  let when;
  if (ev.all_day) when = first === last ? `${_fmtDate(first)} · All day` : `${_fmtDate(first)} – ${_fmtDate(last)} · All day`;
  else {
    const endDay = _localDateOf(ev.dtend || ev.dtstart);
    when = `${_fmtDate(first)} · ${_fmtTime(ev.dtstart)} – ${endDay !== first ? _fmtDate(endDay) + ' ' : ''}${_fmtTime(ev.dtend || ev.dtstart)}`;
  }
  const calName = cal ? cal.name : (ev.calendar || '');
  body.innerHTML = `<div class="cal-form cal-event-readonly" role="region" aria-labelledby="cal-ro-title">
    <div class="cal-ro-head">
      <span class="cal-event-dot" style="background:${_calColor(ev)}"></span>
      <h5 class="cal-ro-title" id="cal-ro-title">${_e(ev.summary || '(untitled)')}</h5>
      <button type="button" class="cal-nav cal-ro-close" id="cal-ro-close" data-cal-cancel title="Close (Esc)" aria-label="Close">${CLOSE_ICON}</button>
    </div>
    <div class="cal-ro-row">${_e(when)}</div>
    ${ev.rrule || ev.is_recurrence ? '<div class="cal-ro-row">Repeats</div>' : ''}
    ${ev.location ? `<div class="cal-ro-row">${_locHTML(ev.location, ev.description)}</div>` : ''}
    ${ev.description ? `<div class="cal-ro-desc">${_e(ev.description)}</div>` : ''}
    <div class="cal-ro-note">${calName ? `From the subscribed calendar “${_e(calName)}”.` : 'From a subscribed calendar.'} Read-only here: change it where it comes from.</div>
  </div>`;
  const close = body.querySelector('#cal-ro-close');
  close?.addEventListener('click', () => { _render(); _navStep(); });
  close?.focus({ preventScroll: true });
  if (!fresh && ev.uid) {
    _fetchEventByUid(ev.uid, { force: true }).then(again => {
      if (again && again !== ev && body.querySelector('.cal-event-readonly')) _showEventDetails(again, { fresh: true });
    }).catch(() => {});
  }
}

const NEW_TASK_TITLE = 'New task';
export async function _showNewTaskForm(defaultDate, defaultEndDate, times = null) {
  const ds = defaultDate || _today();
  const de = defaultEndDate && defaultEndDate > ds ? defaultEndDate : ds;
  const body = { title: NEW_TASK_TITLE, draft: true };
  if (times && times.start && times.end) {
    const tz = (t) => _tzOffsetForDate(new Date(`${ds}T${t}:00`));
    body.start = `${ds}T${times.start}:00${tz(times.start)}`;
    body.due = `${ds}T${times.end}:00${tz(times.end)}`;
    body.all_day = false;
  } else {
    if (de !== ds) body.start = ds;
    body.due = de;
    body.all_day = true;
  }
  const list = _quickAddListId || _soloListId();
  if (list) body.list = list;
  let created;
  try { created = await todosApi.createItem(body); } catch (e) { _editorError(e); return; }
  if (!created || !created.id) return;
  calState._selectedDay = ds;
  _taskChanged();
  await _openTaskEditor(created.id, { fresh: true });
}
