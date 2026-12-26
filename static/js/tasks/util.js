import { relTime as sharedRelTime } from '../ui/widgets/relTime.js';
import { fmtTime, fmtDate, fmtDateTime, fmtWeekday, localDay, parseTime } from '../ui/widgets/fmtTime.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';

export { esc };

export const ICON = {
  entities: 'contact',
  tasks: 'square-check-big',
  x: 'x',
  plus: 'plus',
  sun: 'sun',
  sunrise: 'sunrise',
  week: 'calendar',
  calendar: 'calendar-days',
  inbox: 'inbox',
  all: 'layout-grid',
  done: 'circle-check',
  note: 'file-text',
  list: 'list',
  repeat: 'repeat',
  bell: 'bell',
  flag: 'flag',
  check: 'check',
  sync: 'arrow-right-left',
  warn: 'triangle-alert',
  trash: 'trash-2',
  more: 'ellipsis',
  search: 'search',
  tag: 'tag',
  checklist: 'list-todo',
  back: 'chevron-left',
  up: 'chevron-up',
  down: 'chevron-down',
  right: 'chevron-right',
  folder: 'folder',
  folderPlus: 'folder-plus',
  briefcase: 'briefcase-business',
  home: 'house',
  cart: 'shopping-cart',
  heart: 'heart',
  book: 'book',
  star: 'star',
  plane: 'plane',
  dumbbell: 'dumbbell',
  music: 'music',
  code: 'code',
  gift: 'gift',
  money: 'dollar-sign',
  people: 'users',
  archive: 'archive',
  gear: 'settings',
  // Board toggle, wiki view / badge, Won't do, Outis-only list
  board: 'kanban',
  wiki: 'book-open-text',
  page: 'file-text',
  wontDo: 'circle-x',
  localOnly: 'hard-drive',
  pin: 'pin',
  gantt: 'calendar-range',
  viewOpts: 'sliders-horizontal',
  filter: 'funnel',
  plan: 'sparkles',
  blocked: 'hourglass',
  select: 'list-checks',
  estimate: 'clock',
  matrix: 'grid-2x2',
};

export function icon(name, size = 14) {
  return drawIcon(ICON[name] || name, { size });
}


function _pad(n) { return String(n).padStart(2, '0'); }

export { localDay };

export function addDays(dayStr, n) {
  const [y, m, d] = dayStr.split('-').map(Number);
  const dt = new Date(y, m - 1, d + n);
  return localDay(dt);
}

function _dayDate(dayStr) {
  const [y, m, d] = dayStr.split('-').map(Number);
  return new Date(y, m - 1, d);
}

export function dayHeading(dayStr, today = localDay()) {
  if (!dayStr) return 'No date';
  if (dayStr === today) return 'Today';
  if (dayStr === addDays(today, 1)) return 'Tomorrow';
  if (dayStr === addDays(today, -1)) return 'Yesterday';
  return fmtDate(_dayDate(dayStr), { weekday: 'long' });
}

export function timeOf(iso) {
  return iso ? fmtTime(iso) : '';
}

function _dayLabel(day, today) {
  if (day === today) return 'Today';
  if (day === addDays(today, 1)) return 'Tomorrow';
  if (day === addDays(today, -1)) return 'Yesterday';
  const dt = _dayDate(day);
  const diff = Math.round((dt - _dayDate(today)) / 86400000);
  if (diff > 1 && diff < 7) return fmtWeekday(dt);
  return fmtDate(dt);
}

/** Day a task sits on in lists: start day of a span (not before `floor`), else due day. */
export function listDay(item, floor = '') {
  if (!item) return '';
  const d = item.start_day && item.day && item.start_day < item.day ? item.start_day : item.day;
  return d && floor && d < floor && item.day >= floor ? floor : (d || '');
}

/** {label, overdue, today} for a task's due chip, or null. Spans read "start–end". */
export function dueChip(item, today = localDay()) {
  if (!item || !item.day) return null;
  const day = item.day;
  const first = item.start && item.start_day ? item.start_day : day;
  let label = _dayLabel(first, today);
  if (item.all_day) {
    if (first !== day) label += `–${_dayLabel(day, today)}`;
  } else if (item.start && item.due && item.start !== item.due) {
    label += ` ${timeOf(item.start)}–${first !== day ? _dayLabel(day, today) + ' ' : ''}${timeOf(item.due)}`;
  } else if (item.due || item.start) {
    label += ' ' + timeOf(item.due || item.start);
  }
  const open = item.status === 'open';
  return { label, overdue: open && day < today, today: first <= today && today <= day };
}

/** ISO -> local <input type="date"> / <input type="time"> value. */
export function dateInputValue(iso, allDay, dayStr) {
  if (allDay && dayStr) return dayStr;
  if (!iso) return '';
  const dt = new Date(iso);
  return Number.isNaN(dt.getTime()) ? '' : localDay(dt);
}

export function timeInputValue(iso, allDay) {
  if (allDay || !iso) return '';
  const dt = new Date(iso);
  return Number.isNaN(dt.getTime()) ? '' : `${_pad(dt.getHours())}:${_pad(dt.getMinutes())}`;
}

/** Date + optional time inputs -> API phrase. */
export function whenPhrase(date, time) {
  if (!date) return '';
  return time ? `${date} ${time}` : date;
}


export const REPEAT_PRESETS = [
  ['', 'None'],
  ['daily', 'Daily'],
  ['weekdays', 'Weekdays'],
  ['weekly', 'Weekly'],
  ['monthly', 'Monthly'],
  ['yearly', 'Yearly'],
  ['custom', 'Custom…'],
];

const _PRESET_RULES = {
  'RRULE:FREQ=DAILY;INTERVAL=1': 'daily',
  'RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,TU,WE,TH,FR': 'weekdays',
  'RRULE:FREQ=WEEKLY;INTERVAL=1': 'weekly',
  'RRULE:FREQ=MONTHLY;INTERVAL=1': 'monthly',
  'RRULE:FREQ=YEARLY;INTERVAL=1': 'yearly',
};

export function repeatPreset(rrule) {
  if (!rrule) return '';
  return _PRESET_RULES[String(rrule).toUpperCase()] || 'custom';
}

const _WD = { MO: 'Mon', TU: 'Tue', WE: 'Wed', TH: 'Thu', FR: 'Fri', SA: 'Sat', SU: 'Sun' };

export function repeatLabel(rrule) {
  if (!rrule) return '';
  const preset = repeatPreset(rrule);
  if (preset && preset !== 'custom') return REPEAT_PRESETS.find(p => p[0] === preset)[1];
  const parts = Object.fromEntries(String(rrule).replace(/^RRULE:/i, '').split(';').map(p => p.split('=')));
  const n = Number(parts.INTERVAL || 1);
  const unit = { DAILY: 'day', WEEKLY: 'week', MONTHLY: 'month', YEARLY: 'year' }[parts.FREQ] || 'time';
  let label = n > 1 ? `Every ${n} ${unit}s` : `Every ${unit}`;
  if (parts.BYDAY) label += ' on ' + parts.BYDAY.split(',').map(d => _WD[d] || d).join(', ');
  return label;
}

export const REMINDER_PRESETS_TIMED = [
  ['At time', 'at time'], ['5 min before', '5m before'], ['15 min before', '15m before'],
  ['30 min before', '30m before'], ['1 hour before', '1h before'], ['1 day before', '1d before'],
];
export const REMINDER_PRESETS_ALLDAY = [
  ['09:00 on the day', '9:00'], ['09:00 the day before', '1d before'], ['09:00 two days before', '2d before'],
];

function _hm(minutes) { return `${_pad(Math.floor(minutes / 60))}:${_pad(minutes % 60)}`; }

/** TickTick trigger -> readable label. */
export function reminderLabel(trigger, allDay = false) {
  const t = String(trigger || '').trim();
  const m = t.match(/^TRIGGER:(-)?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$/i);
  if (!m) return t.replace(/^TRIGGER:/i, '');
  const before = !!m[1];
  const minutes = (Number(m[2] || 0) * 7 + Number(m[3] || 0)) * 1440 + Number(m[4] || 0) * 60 + Number(m[5] || 0);
  if (allDay) {
    if (!before) return `${_hm(minutes % 1440)} on the day`;
    const days = Math.ceil(minutes / 1440);
    const at = days * 1440 - minutes;
    return `${_hm(at)} ${days === 1 ? 'the day before' : `${days} days before`}`;
  }
  if (!minutes) return 'At time';
  if (!before) return `${minutes} min after`;
  if (minutes % 1440 === 0) return `${minutes / 1440} day${minutes === 1440 ? '' : 's'} before`;
  if (minutes % 60 === 0) return `${minutes / 60} hour${minutes === 60 ? '' : 's'} before`;
  return `${minutes} min before`;
}

export const PRIORITIES = [['none', 'None'], ['low', 'Low'], ['medium', 'Medium'], ['high', 'High']];

export function utcDate(iso) {
  return parseTime(iso) || new Date(NaN);
}

export function hexColor(value) {
  const v = String(value || '');
  return /^#[0-9a-fA-F]{3,8}$/.test(v) ? v : '';
}

export function relTime(iso) {
  if (!iso) return 'never';
  const t = utcDate(iso).getTime();
  if (Number.isNaN(t)) return 'never';
  return sharedRelTime(t, Date.now(), { maxDays: 1,
    absolute: fmtDateTime });
}

// List icons; match LIST_ICONS in src/constants.py (server refuses others).
export const LIST_ICONS = ['list', 'briefcase', 'home', 'cart', 'heart', 'book', 'star', 'flag', 'week', 'plane',
  'dumbbell', 'music', 'code', 'gift', 'money', 'people', 'sun', 'tasks'];

export const SMART_LISTS = [
  { id: 'today', label: 'Today', icon: 'sun', view: 'today' },
  { id: 'tomorrow', label: 'Tomorrow', icon: 'sunrise', view: 'tomorrow' },
  { id: 'upcoming', label: 'Next 7 days', icon: 'week', view: 'upcoming' },
  { id: 'inbox', label: 'Inbox', icon: 'inbox', view: 'inbox' },
  { id: 'all', label: 'All', icon: 'all', view: 'all' },
  { id: 'completed', label: 'Completed', icon: 'done', view: 'completed' },
  { id: 'wont_do', label: "Won't do", icon: 'wontDo', view: 'wont_do' },
  { id: 'wiki', label: 'Wiki', icon: 'wiki', view: 'wiki' },
  { id: 'notes', label: 'Task notes', icon: 'note', view: 'notes' },
];
