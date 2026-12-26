import { request as todosRequest } from './api.js';
import { _ds, _addDays, _firstDay, _lastDay } from './calendarUtils.js';
import { connected as liveConnected } from '../ui/live.js';
import Storage from '../ui/boot/storage.js';
import { setWindowBadge } from '../ui/window/windowBadges.js';

const BADGE_SEEN_KEY = 'outis-calendar-badge-seen';
let _calendarOwns = false;

const _today = () => _ds(new Date());

function _seenToday() {
  return Storage.get(BADGE_SEEN_KEY) === _today();
}

/** Badge seen today: hide until tomorrow. */
export function markCalendarBadgeSeen() {
  Storage.set(BADGE_SEEN_KEY, _today());
  setWindowBadge('tasks', null, 'today');
}

function _render(count) {
  const on = count > 0 && !_seenToday();
  setWindowBadge('tasks', on ? { count, title: `${count} item${count > 1 ? 's' : ''} today` } : null, 'today');
}

/** Show `count` today on the Tasks window icon. */
export function updateCalendarBadge(count) {
  _calendarOwns = true;
  _render(count);
}

/** Today's items: dated tasks + subscribed events. */
export async function countToday() {
  const start = _today();
  const end = _addDays(start, 1);
  const q = new URLSearchParams({ start, end });
  const [events, tasks] = await Promise.all([
    fetch(`${window.location.origin}/api/calendar/events?${q}`, { credentials: 'same-origin' })
      .then(r => (r.ok ? r.json() : null)).then(d => (d && d.events) || []).catch(() => []),
    todosRequest(`/calendar?${new URLSearchParams({ start, end, include_done: 'false' })}`)
      .then(d => d.events || []).catch(() => []),
  ]);
  const items = [...events, ...tasks.map(t => (t.all_day && t.dtend ? { ...t, dtend: _addDays(t.dtend, 1) } : t))];
  return items.filter(ev => ev && _firstDay(ev) <= start && _lastDay(ev) >= start).length;
}

async function _refresh() {
  if (_calendarOwns) return;
  let count = 0;
  try { count = await countToday(); } catch (_) { return; }
  if (!_calendarOwns) _render(count);
}

let _timer = null;
function _scheduleRefresh() {
  if (_calendarOwns) return;
  clearTimeout(_timer);
  _timer = setTimeout(_refresh, 80);
}

const _BACK_MIN_MS = 10 * 1000;
let _lastBackAt = 0;
function _onBack() {
  if (_calendarOwns || document.visibilityState === 'hidden') return;
  const now = Date.now();
  if (now - _lastBackAt < _BACK_MIN_MS) return;
  _lastBackAt = now;
  _scheduleRefresh();
}

if (typeof window !== 'undefined') {
  window.addEventListener('outis:todos-changed', _scheduleRefresh);
  window.addEventListener('outis:todo-items-written', _scheduleRefresh);
  window.addEventListener('calendar-refresh', _scheduleRefresh);
  document.addEventListener('visibilitychange', _onBack);
  window.addEventListener('focus', () => { if (!liveConnected()) _onBack(); });
  _lastBackAt = Date.now();
  _refresh();
}

export default { updateCalendarBadge, markCalendarBadgeSeen, countToday };
