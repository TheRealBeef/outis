import * as tasksApi from '../tasks/api.js';
import { esc, DAY_LABELS, DATE_EVENTS, OFFSET_ANCHORS, FOLDER_EVENTS, offsetSentence, expectSentence, eventLabel } from './util.js';

export const OPS = [
  ['equals', 'is'], ['not_equals', 'is not'], ['contains', 'contains'], ['starts_with', 'starts with'],
  ['one_of', 'is one of'], ['regex', 'matches regex'],
  ['at_least', 'is at least'], ['at_most', 'is at most'],
];
const OP_LABEL = Object.fromEntries(OPS);
const NUMBER_OPS = ['equals', 'not_equals', 'at_least', 'at_most'];
const _opsFor = (field) => OPS.filter(([v]) => (field?.type === 'number'
  ? NUMBER_OPS.includes(v) : !['at_least', 'at_most'].includes(v)));
export const CALENDAR_EVENTS = ['todo_starts', 'todo_ends', 'entity_date', 'note_follow_up'];

let _suggest = null;
function _suggestions() {
  if (!_suggest) {
    _suggest = Promise.all([
      tasksApi.lists().then(ls => ls.map(l => l.name).filter(Boolean)).catch(() => []),
      tasksApi.tags().then(ts => ts.map(t => t.label || t.name).filter(Boolean)).catch(() => []),
    ]).then(([lists, tags]) => ({ task_lists: lists, task_tags: tags }));
  }
  return _suggest;
}

// ── conditions ──────────────────────────────────────────────────

function _valueHtml(field, op, value) {
  const vals = Array.isArray(value) ? value : (value ? [value] : []);
  if (op === 'one_of') {
    if (field?.choices) {
      return `<div class="automation-builder-days" data-c="value" role="group" aria-label="Values">${field.choices.map(c =>
        `<label class="automation-day"><input type="checkbox" data-c-choice="${esc(c)}"${vals.includes(c) ? ' checked' : ''}><span>${esc(c)}</span></label>`).join('')}</div>`;
    }
    return `<span class="automation-chips" data-c="value" data-c-chips>${vals.map(v => _chip(v)).join('')}<input type="text" class="automation-form-input" data-c-new maxlength="200" spellcheck="false" placeholder="Value" aria-label="Add a value"${_listAttr(field)}><button type="button" class="automation-btn" data-c-add>Add</button></span>`;
  }
  if (field?.choices && (op === 'equals' || op === 'not_equals')) {
    return `<select class="automation-form-input" data-c="value" aria-label="Value">${field.choices.map(c =>
      `<option value="${esc(c)}"${vals[0] === c ? ' selected' : ''}>${esc(c)}</option>`).join('')}</select>`;
  }
  if (field?.type === 'number') {
    return `<input type="number" class="automation-form-input" data-c="value" step="any" value="${esc(vals[0] ?? '')}" placeholder="Number" aria-label="Value">`;
  }
  return `<input type="text" class="automation-form-input" data-c="value" maxlength="200" spellcheck="false" value="${esc(vals[0] || '')}" placeholder="${op === 'regex' ? 'e.g. ^invoice' : 'Value'}" aria-label="Value"${_listAttr(field)}>`;
}

const _chip = (v) => `<span class="automation-chip" data-c-chip="${esc(v)}">${esc(v)}<button type="button" class="role-chip-remove" data-c-unchip aria-label="Remove ${esc(v)}">×</button></span>`;
const _listAttr = (field) => (field?.suggest ? ` list="automation-suggest-${esc(field.suggest)}"` : '');

function _rowHtml(fields, cond) {
  const field = fields.find(f => f.name === cond.field) || fields[0];
  const ops = _opsFor(field);
  const op = ops.some(([v]) => v === cond.op) ? cond.op : 'equals';
  return `<div class="automation-schedule-builder" data-cond>
    <label class="automation-builder-field"><span>Field</span><select class="automation-form-input" data-c="field">${fields.map(f =>
      `<option value="${esc(f.name)}"${f.name === field.name ? ' selected' : ''}>${esc(f.label || f.name)}</option>`).join('')}</select></label>
    <label class="automation-builder-field"><span>Test</span><select class="automation-form-input" data-c="op">${ops.map(([v, l]) =>
      `<option value="${v}"${v === op ? ' selected' : ''}>${l}</option>`).join('')}</select></label>
    <label class="automation-builder-field is-wide"><span>Value</span>${_valueHtml(field, op, cond.value)}</label>
    <button type="button" class="automation-btn" data-c-remove aria-label="Remove this condition">Remove</button>
  </div>`;
}

/** Mount the condition editor in `box` for an event's `fields`; `filter` = stored {match, conditions}. */
export function mountConditions(box, fields, filter) {
  if (!box) return;
  const list = Array.isArray(fields) ? fields : [];
  box.hidden = !list.length;
  box.dataset.fields = JSON.stringify(list);
  if (!list.length) { box.innerHTML = ''; return; }
  const known = new Set(list.map(f => f.name));
  const conds = (filter?.conditions || []).filter(c => known.has(c.field));
  box.innerHTML = `
    <div class="automation-form-label">Only when</div>
    <div class="automation-form-toggle" data-c-match-wrap${conds.length > 1 ? '' : ' hidden'}>
      <select class="automation-form-input" data-c-match aria-label="Combine conditions">
        <option value="all"${filter?.match !== 'any' ? ' selected' : ''}>all conditions hold</option>
        <option value="any"${filter?.match === 'any' ? ' selected' : ''}>any condition holds</option>
      </select></div>
    <div data-c-rows>${conds.map(c => _rowHtml(list, c)).join('')}</div>
    <button type="button" class="automation-btn" data-c-new-row>Add condition</button>
    <div class="automation-form-help"><span data-c-none${conds.length ? ' hidden' : ''}>No conditions: every event counts. </span>Not case sensitive. Other events neither count toward a run nor reach it.</div>
    <datalist id="automation-suggest-task_lists"></datalist><datalist id="automation-suggest-task_tags"></datalist>`;
  if (list.some(f => f.suggest)) {
    _suggestions().then(s => {
      for (const [k, vals] of Object.entries(s)) {
        const dl = box.querySelector(`#automation-suggest-${k}`);
        if (dl) dl.innerHTML = vals.map(v => `<option value="${esc(v)}"></option>`).join('');
      }
    });
  }
  if (box.dataset.wired) return;
  box.dataset.wired = '1';
  const fieldsOf = () => JSON.parse(box.dataset.fields || '[]');
  const syncMatch = () => {
    const n = box.querySelectorAll('[data-cond]').length;
    const wrap = box.querySelector('[data-c-match-wrap]');
    if (wrap) wrap.hidden = n < 2;
    const none = box.querySelector('[data-c-none]');
    if (none) none.hidden = n > 0;
  };
  const addChip = (row) => {
    const input = row.querySelector('[data-c-new]');
    const v = input?.value.trim();
    if (!v) return;
    const chips = row.querySelector('[data-c-chips]');
    if (![...chips.querySelectorAll('[data-c-chip]')].some(c => c.dataset.cChip === v)) input.insertAdjacentHTML('beforebegin', _chip(v));
    input.value = '';
  };
  box.addEventListener('click', (e) => {
    const row = e.target.closest('[data-cond]');
    if (e.target.closest('[data-c-new-row]')) {
      const f = fieldsOf();
      box.querySelector('[data-c-rows]').insertAdjacentHTML('beforeend', _rowHtml(f, { field: f[0].name, op: 'contains' }));
      syncMatch();
      box.querySelector('[data-cond]:last-child [data-c="value"]')?.focus?.();
    } else if (e.target.closest('[data-c-remove]') && row) {
      row.remove();
      syncMatch();
    } else if (e.target.closest('[data-c-add]') && row) {
      addChip(row);
    } else if (e.target.closest('[data-c-unchip]')) {
      e.target.closest('[data-c-chip]')?.remove();
    }
  });
  box.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && e.target.matches('[data-c-new]')) { e.preventDefault(); addChip(e.target.closest('[data-cond]')); }
  });
  box.addEventListener('change', (e) => {
    const row = e.target.closest('[data-cond]');
    if (!row || !e.target.matches('[data-c="field"], [data-c="op"]')) return;
    const cond = _readRow(row, false);
    const fresh = document.createElement('div');
    fresh.innerHTML = _rowHtml(fieldsOf(), { field: cond.field, op: cond.op, value: cond.value });
    row.replaceWith(fresh.firstElementChild);
  });
}

function _readRow(row, strict = true) {
  const field = row.querySelector('[data-c="field"]').value;
  const op = row.querySelector('[data-c="op"]').value;
  let value;
  if (op === 'one_of') {
    const picked = [...row.querySelectorAll('[data-c-choice]')].filter(c => c.checked).map(c => c.dataset.cChoice);
    const chips = [...row.querySelectorAll('[data-c-chip]')].map(c => c.dataset.cChip);
    const pending = row.querySelector('[data-c-new]')?.value.trim();
    value = [...picked, ...chips, ...(pending ? [pending] : [])];
    if (strict && !value.length) throw Object.assign(new Error('Add at least one value to the "is one of" condition.'), { field: row.querySelector('[data-c-new], [data-c-choice]') });
  } else {
    const el = row.querySelector('[data-c="value"]');
    value = (el?.value || '').trim();
    if (strict && !value) throw Object.assign(new Error('Fill in the value of each condition, or remove it.'), { field: el });
    if (el?.type === 'number' && value !== '') value = Number(value);
  }
  return { field, op, value };
}

/** {match, conditions} or null; throws (err.field = element) on an empty value. */
export function readConditions(box) {
  if (!box || box.hidden) return null;
  const rows = [...box.querySelectorAll('[data-cond]')];
  if (!rows.length) return null;
  return { match: box.querySelector('[data-c-match]')?.value === 'any' ? 'any' : 'all', conditions: rows.map(r => _readRow(r)) };
}

/** "sender contains "x" and tags is "y"" for the detail page ('' for none). */
export function describeConditions(filter, fields) {
  const conds = filter?.conditions || [];
  if (!conds.length) return '';
  const label = (n) => (fields || []).find(f => f.name === n)?.label || n;
  const val = (v) => (Array.isArray(v) ? v.map(x => `“${x}”`).join(', ') : typeof v === 'number' ? String(v) : `“${v}”`);
  return conds.map(c => `${label(c.field).toLowerCase()} ${OP_LABEL[c.op] || c.op} ${val(c.value)}`)
    .join(filter.match === 'any' ? ' or ' : ' and ');
}

// ── time window ─────────────────────────────────────────────────

/** Mount the "only between" window editor; `win` = stored {from, to, days}. */
export function mountWindow(box, win) {
  if (!box) return;
  const on = !!(win && win.from);
  const days = win?.days?.length ? win.days : [0, 1, 2, 3, 4, 5, 6];
  box.innerHTML = `
    <label class="automation-day"><input type="checkbox" data-w="on"${on ? ' checked' : ''}><span>Only start between set hours</span></label>
    <div class="automation-schedule-builder" data-w-body${on ? '' : ' hidden'}>
      <label class="automation-builder-field"><span>From (24h)</span><input type="text" class="automation-form-input automation-builder-time" data-w="from" value="${esc(win?.from || '09:00')}" inputmode="numeric" maxlength="5" placeholder="HH:MM" spellcheck="false"></label>
      <label class="automation-builder-field"><span>To (24h)</span><input type="text" class="automation-form-input automation-builder-time" data-w="to" value="${esc(win?.to || '17:00')}" inputmode="numeric" maxlength="5" placeholder="HH:MM" spellcheck="false"></label>
      <div class="automation-builder-days" role="group" aria-label="Days">${DAY_LABELS.map((d, i) =>
        `<label class="automation-day"><input type="checkbox" data-w-day="${i}"${days.includes(i) ? ' checked' : ''}><span>${d}</span></label>`).join('')}</div>
      <div class="automation-form-help">In the automation time zone; "To" before "From" runs overnight. Outside the window triggers wait and run together when it opens.</div>
    </div>`;
  box.querySelector('[data-w="on"]').addEventListener('change', (e) => {
    box.querySelector('[data-w-body]').hidden = !e.target.checked;
  });
}

const _CLOCK = /^([01]?\d|2[0-3]):([0-5]\d)$/;
/** {from, to, days} or null; throws (err.field) on a bad time. */
export function readWindow(box) {
  if (!box || !box.querySelector('[data-w="on"]')?.checked) return null;
  const get = (k) => box.querySelector(`[data-w="${k}"]`);
  const out = {};
  for (const k of ['from', 'to']) {
    const m = _CLOCK.exec(get(k).value.trim());
    if (!m) throw Object.assign(new Error('Window times are HH:MM (24h).'), { field: get(k) });
    out[k] = `${m[1].padStart(2, '0')}:${m[2]}`;
  }
  if (out.from === out.to) throw Object.assign(new Error('The window needs different start and end times.'), { field: get('to') });
  out.days = [...box.querySelectorAll('[data-w-day]')].filter(c => c.checked).map(c => +c.dataset.wDay);
  if (!out.days.length) throw Object.assign(new Error('Pick at least one day for the window.'), { field: box.querySelector('[data-w-day]') });
  return out;
}

export function describeWindow(win) {
  if (!win?.from) return '';
  const days = win.days?.length ? win.days : [0, 1, 2, 3, 4, 5, 6];
  const when = days.length === 7 ? 'every day' : days.join() === '0,1,2,3,4' ? 'weekdays' : days.map(d => DAY_LABELS[d]).join(', ');
  return `only between ${win.from} and ${win.to}, ${when}`;
}

// ── calendar / dated offset ─────────────────────────────────────

const OFFSET_MAX = { todo_starts: 10080, todo_ends: 10080 };
const DATE_OFFSET_MAX = 400 * 1440;
const UNITS = [['m', 'minutes', 1], ['h', 'hours', 60], ['d', 'days', 1440]];
const _max = (event) => OFFSET_MAX[event] || DATE_OFFSET_MAX;
const HELP = {
  todo_starts: 'Calendar events and dated tasks from Tasks (synced with TickTick). Moving or deleting one moves or cancels its run.',
  entity_date: 'Facts with a date on an entity (Entities window: the calendar button on a fact), and birthdays. Yearly dates recur; a changed date moves the run, a removed one cancels it. A date counts from 09:00.',
  note_follow_up: 'Notes and wiki pages with a follow-up date (page details, or the assistant sets it). A date alone counts from 09:00; after the run, clear or move the date.',
};
HELP.todo_ends = HELP.todo_starts;

/** Signed minutes of a stored or starter offset: a number, or text with a unit ("-30d", "2h"). */
export function parseOffset(value) {
  const m = /^\s*([-+]?\d+)\s*([mhd]?)\s*$/i.exec(String(value ?? ''));
  if (!m) return 0;
  return Number(m[1]) * ({ m: 1, h: 60, d: 1440 }[(m[2] || 'm').toLowerCase()]);
}

/** Mount amount + unit + before / after for calendar / dated events; hidden for other events. */
export function mountOffset(box, event, offset) {
  if (!box) return;
  const cal = CALENDAR_EVENTS.includes(event);
  box.hidden = !cal;
  if (!cal) { box.innerHTML = ''; return; }
  const n = parseOffset(offset);
  const a = Math.abs(n);
  const date = DATE_EVENTS.includes(event);
  const unit = a && a % 1440 === 0 && date ? 'd' : (a && a % 60 === 0 && date ? 'h' : (date && !a ? 'd' : 'm'));
  const per = UNITS.find(u => u[0] === unit)[2];
  const anchor = OFFSET_ANCHORS[event].replace(/^an? /, '').replace(/ (starts|ends|falls due|comes)$/, '');
  const edge = event === 'todo_starts' ? 'it starts' : event === 'todo_ends' ? 'it ends' : 'the date';
  box.innerHTML = `<div class="automation-schedule-builder">
    <label class="automation-builder-field"><span>Amount</span><input type="number" class="automation-form-input" data-o="minutes" min="0" value="${a / per}" aria-label="How long"></label>
    ${date || unit !== 'm' ? `<label class="automation-builder-field"><span>Unit</span><select class="automation-form-input" data-o="unit" aria-label="Unit">${UNITS.map(([v, l]) =>
      `<option value="${v}"${v === unit ? ' selected' : ''}>${l}</option>`).join('')}</select></label>` : ''}
    <label class="automation-builder-field"><span>When</span><select class="automation-form-input" data-o="dir" aria-label="Before or after">
      <option value="before"${n < 0 ? ' selected' : ''}>before ${edge}</option>
      <option value="after"${n >= 0 ? ' selected' : ''}>after ${edge}</option></select></label>
    <div class="automation-form-help">${esc(HELP[event] || anchor)}</div>
  </div>`;
  box.dataset.event = event;
}

/** Offset minutes (negative = before) or null when hidden; throws (err.field) on a bad number. */
export function readOffset(box) {
  if (!box || box.hidden || !box.querySelector('[data-o="minutes"]')) return null;
  const el = box.querySelector('[data-o="minutes"]');
  const per = { m: 1, h: 60, d: 1440 }[box.querySelector('[data-o="unit"]')?.value || 'm'];
  const max = _max(box.dataset.event);
  const n = Number(el.value) * per;
  if (!Number.isInteger(n) || n < 0 || n > max) {
    throw Object.assign(new Error(max >= 1440 * 2 ? `The offset is at most ${Math.floor(max / 1440)} days.` : `Minutes must be a whole number from 0 to ${max} (a week).`), { field: el });
  }
  return box.querySelector('[data-o="dir"]').value === 'before' ? -n : n;
}

export function describeOffset(event, offset) {
  if (!CALENDAR_EVENTS.includes(event)) return '';
  return offsetSentence(event, offset);
}

// ── expected-but-missing (event_missing) ────────────────────────

const EVERY = [['day', 'each day'], ['week', 'each week'], ['month', 'each month'], ['hours', 'within N hours of the last one']];

/** Mount watched event + schedule; `events` = /meta/events rows; onWatch(fields) when the watched event changes. */
export function mountExpect(box, events, expect, onWatch) {
  if (!box) return;
  const watchable = (events || []).filter(e => !e.offset && !e.expect);
  const ex = { watch: watchable[0]?.name || '', every: 'month', at: '09:00', day: 1, ...(expect || {}) };
  box.hidden = false;
  box.innerHTML = `<div class="automation-schedule-builder">
    <label class="automation-builder-field is-wide"><span>Expected event</span><select class="automation-form-input" data-x="watch" aria-label="Expected event">${watchable.map(e =>
      `<option value="${esc(e.name)}"${e.name === ex.watch ? ' selected' : ''}>${esc(eventLabel(e.name))}</option>`).join('')}</select></label>
    <label class="automation-builder-field"><span>By</span><select class="automation-form-input" data-x="every" aria-label="How often">${EVERY.map(([v, l]) =>
      `<option value="${v}"${v === ex.every ? ' selected' : ''}>${l}</option>`).join('')}</select></label>
    <label class="automation-builder-field" data-x-wrap="day"><span data-x-daylabel>Day</span><input type="number" class="automation-form-input" data-x="day" min="0" max="31" value="${esc(ex.day ?? 1)}" aria-label="Day"></label>
    <label class="automation-builder-field" data-x-wrap="at"><span>Time (24h)</span><input type="text" class="automation-form-input automation-builder-time" data-x="at" value="${esc(ex.at || '09:00')}" inputmode="numeric" maxlength="5" placeholder="HH:MM" spellcheck="false"></label>
    <label class="automation-builder-field" data-x-wrap="hours"><span>Hours</span><input type="number" class="automation-form-input" data-x="hours" min="1" max="2160" value="${esc(ex.hours || 24)}" aria-label="Hours"></label>
    <div class="automation-form-help">Runs once for each period the expected event (matching the conditions below) did not arrive. Week days: 0 = Monday. Day 31 = the month's last day. A period that began before you saved this is not checked.</div>
  </div>`;
  const sync = () => {
    const every = box.querySelector('[data-x="every"]').value;
    box.querySelector('[data-x-wrap="day"]').hidden = !['week', 'month'].includes(every);
    box.querySelector('[data-x-daylabel]').textContent = every === 'week' ? 'Weekday (0 = Mon)' : 'Day of month';
    box.querySelector('[data-x-wrap="at"]').hidden = every === 'hours';
    box.querySelector('[data-x-wrap="hours"]').hidden = every !== 'hours';
  };
  sync();
  box.querySelector('[data-x="every"]').addEventListener('change', sync);
  const watch = box.querySelector('[data-x="watch"]');
  const fieldsOf = () => watchable.find(e => e.name === watch.value)?.fields || [];
  watch.addEventListener('change', () => onWatch?.(fieldsOf(), false));
  onWatch?.(fieldsOf(), true);
}

/** {watch, every, at?, day?, hours?} or null when hidden; throws (err.field) on a bad value. */
export function readExpect(box) {
  if (!box || box.hidden || !box.querySelector('[data-x="watch"]')) return null;
  const get = (k) => box.querySelector(`[data-x="${k}"]`);
  const out = { watch: get('watch').value, every: get('every').value };
  if (!out.watch) throw Object.assign(new Error('Pick the expected event.'), { field: get('watch') });
  const whole = (k, lo, hi, msg) => {
    const n = Number(get(k).value);
    if (!Number.isInteger(n) || n < lo || n > hi) throw Object.assign(new Error(msg), { field: get(k) });
    return n;
  };
  if (out.every === 'hours') {
    out.hours = whole('hours', 1, 2160, 'Hours must be a whole number from 1 to 2160.');
    return out;
  }
  const m = _CLOCK.exec(get('at').value.trim());
  if (!m) throw Object.assign(new Error('The time is HH:MM (24h).'), { field: get('at') });
  out.at = `${m[1].padStart(2, '0')}:${m[2]}`;
  if (out.every === 'week') out.day = whole('day', 0, 6, 'Weekday is 0 (Monday) to 6 (Sunday).');
  if (out.every === 'month') out.day = whole('day', 1, 31, 'Day of month is 1 to 31.');
  return out;
}

export function describeExpect(expect) {
  return expectSentence(expect);
}

// ── watched folders (file_added / file_changed; server src/automations/folder_watch.py) ───

const SETTLE_DEFAULT = 30;
const SETTLE_MAX = 3600;
const FOLDERS_MAX = 5;

/** Mount the watched-folder editor for file events; hidden for other events. `cfg` = stored trigger_folder. */
export function mountFolder(box, event, cfg) {
  if (!box) return;
  const on = FOLDER_EVENTS.includes(event);
  box.hidden = !on;
  if (!on) { box.innerHTML = ''; return; }
  const folders = (cfg?.folders || []).join('\n');
  const settle = cfg?.settle_seconds ?? SETTLE_DEFAULT;
  box.innerHTML = `<div class="automation-schedule-builder">
    <label class="automation-builder-field is-wide"><span>Watched folders (one per line)</span><textarea class="automation-form-input" data-f="folders" rows="2" spellcheck="false" placeholder="Shared/Inbox" aria-label="Watched folders">${esc(folders)}</textarea></label>
    <label class="automation-builder-field"><span>Settle (seconds)</span><input type="number" class="automation-form-input" data-f="settle" min="0" max="${SETTLE_MAX}" value="${esc(settle)}" aria-label="Settle seconds"></label>
    <label class="automation-day"><input type="checkbox" data-f="recursive"${cfg?.recursive ? ' checked' : ''}><span>Include subfolders</span></label>
    <div class="automation-form-help">Workspace folders (e.g. Shared/Inbox) or a configured mount. A file counts once it has stopped changing for the settle time; each version fires once, also across restarts. Files already there when the watch starts are left alone (Run now handles them).</div>
  </div>`;
}

/** {folders, settle_seconds, recursive} or null when hidden; throws (err.field) on bad input. */
export function readFolder(box) {
  if (!box || box.hidden || !box.querySelector('[data-f="folders"]')) return null;
  const area = box.querySelector('[data-f="folders"]');
  const folders = area.value.split('\n').map(s => s.trim()).filter(Boolean);
  if (!folders.length) throw Object.assign(new Error('Name at least one folder to watch.'), { field: area });
  if (folders.length > FOLDERS_MAX) throw Object.assign(new Error(`Watch at most ${FOLDERS_MAX} folders.`), { field: area });
  const el = box.querySelector('[data-f="settle"]');
  const settle = Number(el.value || 0);
  if (!Number.isInteger(settle) || settle < 0 || settle > SETTLE_MAX) {
    throw Object.assign(new Error(`Settle time must be a whole number of seconds from 0 to ${SETTLE_MAX}.`), { field: el });
  }
  return { folders, settle_seconds: settle, recursive: !!box.querySelector('[data-f="recursive"]')?.checked };
}

/** "Shared/Inbox, Shared/Scans (and subfolders)" for the detail page ('' for none). */
export function describeFolder(cfg) {
  const folders = cfg?.folders || [];
  if (!folders.length) return '';
  return folders.join(', ') + (cfg.recursive ? ' (and subfolders)' : '') + `, after ${cfg.settle_seconds ?? SETTLE_DEFAULT} s without change`;
}
