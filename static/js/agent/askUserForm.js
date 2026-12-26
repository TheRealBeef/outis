import { icon } from '../ui/widgets/icons.js';
import { el } from '../ui/widgets/dom.js';
import { dateField } from '../ui/widgets/dateField.js';
import { fmtDateTime, fmtDateLong } from '../ui/widgets/fmtTime.js';

export const ANSWER_FENCE = 'ask-answers';
const FENCE_RE = new RegExp('\\n*```' + ANSWER_FENCE + '[ \\t]*\\n([\\s\\S]*?)\\n```[ \\t]*', 'g');

function _lf(text) {
  return String(text == null ? '' : text).replace(/\r\n/g, '\n');
}

function _oneLine(value) {
  return String(value == null ? '' : value).replace(/\s+/g, ' ').trim();
}

export function isEmptyAnswer(value) {
  return value == null || value === '' || (Array.isArray(value) && value.length === 0);
}

/** Answer as text ("(skipped)" when none); `display`: dates in the shared style (else ISO, for the model). */
export function answerText(question, value, { display = false } = {}) {
  const q = question || {};
  if (isEmptyAnswer(value)) return '(skipped)';
  if (Array.isArray(value) && value.length && typeof value[0] === 'object') {
    return value.map((a) => `${_oneLine(a.label)}: ${checklistStateText(a, { display })}`
      + (a.note ? ` (note: ${_oneLine(a.note)})` : '')).join('; ');
  }
  if (Array.isArray(value)) {
    return q.kind === 'rank'
      ? value.map((v, i) => `${i + 1}. ${_oneLine(v)}`).join(', ')
      : value.map(_oneLine).join(', ');
  }
  if (q.kind === 'number') return q.unit ? `${value} ${q.unit}` : String(value);
  if (q.kind === 'datetime') return display ? (fmtDateTime(value, { wall: true, year: true }) || String(value)) : String(value).replace('T', ' ');
  if (q.kind === 'date' && display) return fmtDateLong(value) || String(value);
  return _oneLine(value);
}

/** One checklist entry's answer in words ("done", "not done", "snooze to 2 Dec 2026"). */
export function checklistStateText(a, { display = false } = {}) {
  if (!a) return 'no answer';
  if (a.state === 'snooze') return `snooze to ${display ? (fmtDateLong(a.date) || a.date) : a.date}`;
  return a.state === 'done' ? 'done' : a.state === 'not_done' ? 'not done' : 'no answer';
}

/** `answers` maps question id to {value, note}. */
export function formatAskAnswers(questions, answers) {
  const list = Array.isArray(questions) ? questions : [];
  const got = answers || {};
  const lines = [];
  const rows = [];
  list.forEach((q, i) => {
    const a = got[q.id] || {};
    const value = isEmptyAnswer(a.value) ? null : a.value;
    const note = _oneLine(a.note);
    lines.push(`Q${i + 1} ${_oneLine(q.question)}: ${answerText(q, value)}${note ? ` (note: ${note})` : ''}`);
    const row = { id: q.id, question: q.question, kind: q.kind, value };
    if (note) row.note = note;
    rows.push(row);
  });
  // Escape backticks: note can't close fence.
  const json = JSON.stringify({ answers: rows }).replace(/`/g, '\\u0060');
  return `${lines.join('\n')}\n\n\`\`\`${ANSWER_FENCE}\n${json}\n\`\`\``;
}

/** Answers of a sent form message, or null. */
export function parseAskAnswers(text) {
  FENCE_RE.lastIndex = 0;
  const match = FENCE_RE.exec(_lf(text));
  FENCE_RE.lastIndex = 0;
  if (!match) return null;
  try {
    const data = JSON.parse(match[1]);
    if (!data || !Array.isArray(data.answers)) return null;
    return data.answers.filter((a) => a && typeof a === 'object');
  } catch (_) {
    return null;
  }
}

// Agents can write user messages, so JSON hidden only when it exactly mirrors the visible `Qn ...` lines.
// Otherwise shown: nothing unseen reaches model.
const _ROW_KEYS = new Set(['id', 'question', 'kind', 'value', 'note']);

function _plainAnswerValue(v) {
  if (v == null || typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean') return true;
  return Array.isArray(v) && v.every((x) => typeof x === 'string' || typeof x === 'number');
}

function _answersMirrorLines(shown, body) {
  let data;
  try { data = JSON.parse(body); } catch (_) { return false; }
  if (!data || typeof data !== 'object' || Array.isArray(data)) return false;
  if (Object.keys(data).length !== 1 || !Array.isArray(data.answers)) return false;
  const rows = data.answers;
  const lines = shown.split('\n');
  if (!rows.length || rows.length !== lines.length) return false;
  return rows.every((row, i) => {
    if (!row || typeof row !== 'object' || Array.isArray(row)) return false;
    if (Object.keys(row).some((k) => !_ROW_KEYS.has(k))) return false;
    if (typeof row.id !== 'string' || !/^[A-Za-z0-9_.-]{1,64}$/.test(row.id)) return false;
    if (row.kind != null && (typeof row.kind !== 'string' || !/^[a-z_]{1,24}$/.test(row.kind))) return false;
    if (typeof row.question !== 'string' || !_plainAnswerValue(row.value)) return false;
    if (row.note != null && typeof row.note !== 'string') return false;
    const prefix = `Q${i + 1} ${_oneLine(row.question)}: `;
    const line = lines[i];
    if (!line.startsWith(prefix)) return false;
    const rest = line.slice(prefix.length);
    const noteText = row.note != null ? _oneLine(row.note) : '';
    const suffix = noteText ? ` (note: ${noteText})` : '';
    if (!rest.endsWith(suffix)) return false;
    const shownAnswer = rest.slice(0, rest.length - suffix.length);
    const want = answerText({ kind: row.kind }, row.value);
    if (shownAnswer === want) return true;
    return row.kind === 'number' && !isEmptyAnswer(row.value)
      && /^ [^\n()]{1,24}$/.test(shownAnswer.slice(want.length)) && shownAnswer.startsWith(want);
  });
}

/** Sent form message minus JSON block. */
export function stripAskAnswersJson(raw) {
  if (typeof raw !== 'string' || raw.indexOf('```' + ANSWER_FENCE) === -1) return raw;
  const text = _lf(raw);
  FENCE_RE.lastIndex = 0;
  const matches = [...text.matchAll(FENCE_RE)];
  FENCE_RE.lastIndex = 0;
  if (matches.length !== 1) return raw;
  const m = matches[0];
  if (text.slice(m.index + m[0].length).trim()) return raw;
  const shown = text.slice(0, m.index).trim();
  return _answersMirrorLines(shown, m[1]) ? shown : raw;
}

export const SCHEDULE_DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
export const SCHEDULE_PRESETS = [
  ['daily', 'Every day'], ['weekdays', 'Weekdays'], ['weekly', 'Weekly'], ['monthly', 'Monthly'],
  ['hours', 'Every few hours'], ['once', 'Once'], ['custom', 'Custom'],
];
const _CLOCK = /^([01]\d|2[0-3]):[0-5]\d$/;

/** Builder state ({preset, time, days, day, hours, date, text}) from phrase. */
export function parseSchedulePhrase(text) {
  const t = String(text || '').trim().toLowerCase().replace(/\s+/g, ' ');
  const base = { preset: 'daily', time: '07:00', days: ['mon'], day: 1, hours: 6, date: '', text: '' };
  let m;
  if (!t) return base;
  if ((m = t.match(/^(?:daily|every day) (\d\d:\d\d)$/))) return { ...base, preset: 'daily', time: m[1] };
  if ((m = t.match(/^every weekdays? (\d\d:\d\d)$/))) return { ...base, preset: 'weekdays', time: m[1] };
  if ((m = t.match(/^(?:every|weekly) ([a-z]{3}(?:,[a-z]{3})*) (\d\d:\d\d)$/))) {
    const days = m[1].split(',').filter((d) => SCHEDULE_DAYS.includes(d));
    if (days.length) return { ...base, preset: 'weekly', days, time: m[2] };
  }
  if ((m = t.match(/^monthly (\d{1,2}) (\d\d:\d\d)$/))) return { ...base, preset: 'monthly', day: Number(m[1]), time: m[2] };
  if ((m = t.match(/^every (\d{1,2})h$/))) return { ...base, preset: 'hours', hours: Number(m[1]) };
  if ((m = t.match(/^(?:once )?(\d{4}-\d\d-\d\d)[ t](\d\d:\d\d)$/))) return { ...base, preset: 'once', date: m[1], time: m[2] };
  return { ...base, preset: 'custom', text: String(text || '').trim() };
}

/** Phrase for builder state ('' while incomplete). */
export function schedulePhrase(st) {
  const s = st || {};
  const time = _CLOCK.test(String(s.time || '')) ? s.time : '';
  switch (s.preset) {
    case 'daily': return time ? `daily ${time}` : '';
    case 'weekdays': return time ? `every weekday ${time}` : '';
    case 'weekly': {
      const days = SCHEDULE_DAYS.filter((d) => (s.days || []).includes(d));
      return time && days.length ? `every ${days.join(',')} ${time}` : '';
    }
    case 'monthly': {
      const day = Math.trunc(Number(s.day));
      return time && day >= 1 && day <= 31 ? `monthly ${day} ${time}` : '';
    }
    case 'hours': {
      const h = Math.trunc(Number(s.hours));
      return h >= 1 && h <= 23 ? `every ${h}h` : '';
    }
    case 'once': return time && /^\d{4}-\d\d-\d\d$/.test(String(s.date || '')) ? `${s.date} ${time}` : '';
    default: return String(s.text || '').trim();
  }
}

function _initialValue(q) {
  if (q.default != null) {
    if (q.kind === 'multi' || (q.kind === 'cards' && q.multi)) {
      return Array.isArray(q.default) ? q.default.slice() : [q.default];
    }
    if (q.kind === 'rank') return Array.isArray(q.default) ? q.default.slice() : null;
    return q.default;
  }
  if (q.kind === 'rank') return (q.options || []).map((o) => o.label);
  if (q.kind === 'checklist') return {};
  if (q.kind === 'multi' || (q.kind === 'cards' && q.multi)) return [];
  return null;
}

const SVG_UP = icon('chevron-up', { size: 12 });
const SVG_DOWN = icon('chevron-down', { size: 12 });

/** Build form in `card`. `send(text)` submits; `html(value)` escapes. */
export function buildAskForm(card, payload, { send, html, review: withReview = true, submitLabel = 'Submit', onChange } = {}) {
  const questions = (payload.questions || []).filter((q) => q && q.id && q.question);
  const steps = payload.layout === 'steps' && questions.length > 1;
  const reviewNeeded = withReview !== false && questions.length > 1;
  const toHtml = typeof html === 'function' ? html : (v) => String(v);
  const state = {};
  questions.forEach((q) => { state[q.id] = { value: _initialValue(q), note: '', other: '' }; });
  let index = 0;
  let reviewing = false;
  const uid = `ask-form-${Date.now()}-${Math.floor(Math.random() * 1e6)}`;

  card.dataset.askUserForm = 'questions';
  card.dataset.askLayout = steps ? 'steps' : 'stack';
  const body = el('div', 'ask-form-body');
  const progress = el('div', 'ask-form-progress');
  progress.setAttribute('aria-live', 'polite');
  const qWrap = el('div', 'ask-form-questions');
  const review = el('div', 'ask-form-review');
  review.hidden = true;
  const nav = el('div', 'ask-form-nav');
  const back = el('button', 'confirm-btn ask-form-back', 'Back');
  back.type = 'button';
  const primary = el('button', 'confirm-btn confirm-btn-primary ask-form-primary');
  primary.type = 'button';
  nav.append(back, primary);
  if (steps) body.appendChild(progress);
  body.append(qWrap, review, nav);
  card.appendChild(body);

  const blocks = new Map();
  const valueOf = (q) => {
    const st = state[q.id];
    if (q.kind === 'checklist') {
      return (q.entries || []).filter((e) => st.value?.[e.id]?.state).map((e) => {
        const a = st.value[e.id];
        const row = { id: e.id, label: e.label, state: a.state };
        if (e.ref) row.ref = e.ref;
        if (a.state === 'snooze') row.date = a.date || '';
        if (_oneLine(a.note)) row.note = _oneLine(a.note);
        return row;
      });
    }
    const other = _oneLine(st.other);
    if (q.kind === 'single' && other) return other;
    if (q.kind === 'multi' && other) return [...(st.value || []), other];
    return st.value;
  };

  function setChoice(q, label) {
    const st = state[q.id];
    const multi = q.kind === 'multi' || (q.kind === 'cards' && q.multi);
    if (multi) {
      const list = Array.isArray(st.value) ? st.value.slice() : [];
      const at = list.indexOf(label);
      if (at >= 0) list.splice(at, 1); else list.push(label);
      st.value = list;
    } else {
      st.value = label;
      st.other = '';
      const otherInput = blocks.get(q.id)?.querySelector('.ask-form-other-input');
      if (otherInput) otherInput.value = '';
    }
    syncChoices(q);
    clearError(q);
  }

  function syncChoices(q) {
    const block = blocks.get(q.id);
    if (!block) return;
    const v = state[q.id].value;
    block.querySelectorAll('[data-choice]').forEach((btn) => {
      const on = Array.isArray(v) ? v.includes(btn.dataset.choice) : v === btn.dataset.choice;
      btn.classList.toggle('is-selected', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  function choiceButton(q, opt, n, className) {
    const btn = el('button', className);
    btn.type = 'button';
    btn.dataset.choice = opt.label;
    btn.setAttribute('aria-pressed', 'false');
    const label = el('span', 'ask-user-option-label');
    label.innerHTML = toHtml(opt.label);
    if (n <= 9) {
      const key = el('span', 'ask-form-key', String(n));
      key.setAttribute('aria-hidden', 'true');
      btn.appendChild(key);
    }
    btn.appendChild(label);
    if (opt.description) {
      const d = el('span', 'ask-user-option-desc');
      d.innerHTML = toHtml(opt.description);
      btn.appendChild(d);
    }
    if (opt.preview && className.includes('ask-form-card')) {
      const pre = el('pre', 'ask-form-preview', opt.preview);
      btn.appendChild(pre);
    }
    btn.addEventListener('click', () => setChoice(q, opt.label));
    return btn;
  }

  function renderRank(q, list) {
    list.innerHTML = '';
    const order = state[q.id].value || [];
    order.forEach((label, i) => {
      const row = el('div', 'ask-form-rank-row');
      row.append(el('span', 'ask-form-rank-num', `${i + 1}.`));
      const text = el('span', 'ask-form-rank-label');
      text.innerHTML = toHtml(label);
      row.appendChild(text);
      [[-1, SVG_UP, 'Move up'], [1, SVG_DOWN, 'Move down']].forEach(([delta, svg, name]) => {
        const b = el('button', 'ask-form-rank-move');
        b.type = 'button';
        b.innerHTML = svg;
        b.setAttribute('aria-label', `${name}: ${label}`);
        b.title = name;
        const to = i + delta;
        b.disabled = to < 0 || to >= order.length;
        b.addEventListener('click', () => {
          const next = order.slice();
          [next[i], next[to]] = [next[to], next[i]];
          state[q.id].value = next;
          renderRank(q, list);
          list.querySelectorAll('.ask-form-rank-row')[to]
            ?.querySelectorAll('.ask-form-rank-move')[delta < 0 ? 0 : 1]?.focus();
        });
        row.appendChild(b);
      });
      list.appendChild(row);
    });
  }

  function scheduleBuilder(q) {
    const st = state[q.id];
    const sched = parseSchedulePhrase(q.default || '');
    const box = el('div', 'ask-form-schedule');
    const presets = el('div', 'ask-form-schedule-presets');
    presets.setAttribute('role', 'radiogroup');
    presets.setAttribute('aria-label', `${q.question}: how often`);
    const rows = {};
    const row = (key, label) => {
      const r = el('label', 'ask-form-schedule-row');
      r.appendChild(el('span', 'ask-form-schedule-label', label));
      rows[key] = r;
      return r;
    };
    const time = el('input', 'styled-prompt-input ask-form-field ask-form-schedule-time automation-builder-time');
    time.type = 'text';
    time.inputMode = 'numeric';
    time.maxLength = 5;
    time.placeholder = 'HH:MM';
    time.spellcheck = false;
    time.value = sched.time;
    time.setAttribute('aria-label', 'Time (24-hour)');
    const days = el('div', 'ask-form-schedule-days automation-builder-days');
    days.setAttribute('role', 'group');
    days.setAttribute('aria-label', 'Days');
    SCHEDULE_DAYS.forEach((d) => {
      const chip = el('label', 'automation-day');
      const box = el('input');
      box.type = 'checkbox';
      box.dataset.day = d;
      box.addEventListener('change', () => {
        sched.days = box.checked ? [...new Set([...sched.days, d])] : sched.days.filter((x) => x !== d);
        sync();
      });
      chip.append(box, el('span', '', d.charAt(0).toUpperCase() + d.slice(1)));
      days.appendChild(chip);
    });
    const dom = el('input', 'styled-prompt-input ask-form-field');
    dom.type = 'number'; dom.min = '1'; dom.max = '31'; dom.value = String(sched.day);
    dom.setAttribute('aria-label', 'Day of the month');
    const hours = el('input', 'styled-prompt-input ask-form-field');
    hours.type = 'number'; hours.min = '1'; hours.max = '23'; hours.value = String(sched.hours);
    hours.setAttribute('aria-label', 'Every how many hours');
    const date = el('input', 'styled-prompt-input ask-form-field');
    date.type = 'date'; date.value = sched.date;
    date.setAttribute('aria-label', 'Date');
    const custom = el('input', 'styled-prompt-input ask-form-field');
    custom.type = 'text'; custom.value = sched.text;
    custom.placeholder = 'e.g. every 30m, cron: 0 7 * * 1-5';
    custom.setAttribute('aria-label', 'Schedule phrase');
    const phrase = el('div', 'ask-form-schedule-phrase');
    phrase.setAttribute('aria-live', 'polite');
    SCHEDULE_PRESETS.forEach(([key, label]) => {
      const b = el('button', 'ask-user-option ask-form-choice ask-form-schedule-preset');
      b.type = 'button';
      b.dataset.preset = key;
      b.setAttribute('role', 'radio');
      b.appendChild(el('span', 'ask-user-option-label', label));
      b.addEventListener('click', () => { sched.preset = key; sync(); });
      presets.appendChild(b);
    });
    row('days', 'Days').appendChild(days);
    row('day', 'Day of month').appendChild(dom);
    row('hours', 'Every (hours)').appendChild(hours);
    row('date', 'Date').appendChild(date);
    dateField(date);
    row('time', 'At').appendChild(time);
    row('custom', 'Phrase').appendChild(custom);
    box.append(presets, ...Object.values(rows), phrase);
    function sync() {
      const p = sched.preset;
      presets.querySelectorAll('[data-preset]').forEach((b) => {
        const on = b.dataset.preset === p;
        b.classList.toggle('is-selected', on);
        b.setAttribute('aria-checked', on ? 'true' : 'false');
      });
      days.querySelectorAll('input[data-day]').forEach((b) => { b.checked = sched.days.includes(b.dataset.day); });
      rows.days.hidden = p !== 'weekly';
      rows.day.hidden = p !== 'monthly';
      rows.hours.hidden = p !== 'hours';
      rows.date.hidden = p !== 'once';
      rows.time.hidden = p === 'hours' || p === 'custom';
      rows.custom.hidden = p !== 'custom';
      st.value = schedulePhrase(sched) || null;
      phrase.textContent = st.value ? `Runs: ${st.value}` : 'Pick the details.';
      clearError(q);
    }
    time.addEventListener('input', () => {
      const m = /^(\d{1,2}):(\d{2})$/.exec(time.value.trim());
      const ok = !!m && +m[1] < 24 && +m[2] < 60;
      time.setAttribute('aria-invalid', ok || !time.value.trim() ? 'false' : 'true');
      sched.time = ok ? `${m[1].padStart(2, '0')}:${m[2]}` : '';
      sync();
    });
    time.addEventListener('change', () => { if (sched.time) time.value = sched.time; });
    dom.addEventListener('input', () => { sched.day = dom.value; sync(); });
    hours.addEventListener('input', () => { sched.hours = hours.value; sync(); });
    date.addEventListener('input', () => { sched.date = date.value; sync(); });
    custom.addEventListener('input', () => { sched.text = custom.value; sync(); });
    setTimeout(sync, 0);
    st.value = schedulePhrase(sched) || null;
    box._sync = sync;
    return box;
  }

  function checklistBuilder(q) {
    const st = state[q.id];
    const list = el('div', 'ask-form-checklist');
    list.setAttribute('role', 'list');
    (q.entries || []).forEach((e) => {
      const row = el('div', 'ask-form-check-row');
      row.setAttribute('role', 'listitem');
      row.dataset.entry = e.id;
      const box = el('label', 'ask-form-check-box');
      const cb = el('input');
      cb.type = 'checkbox';
      const text = el('span', 'ask-form-check-label');
      text.innerHTML = toHtml(e.label);
      box.append(cb, text);
      const chips = el('div', 'ask-form-check-states');
      const chip = (stateName, label) => {
        const b = el('button', 'ask-user-option ask-form-check-chip', label);
        b.type = 'button';
        b.dataset.checkState = stateName;
        b.setAttribute('aria-pressed', 'false');
        b.setAttribute('aria-label', `${label}: ${e.label}`);
        return b;
      };
      const notDone = chip('not_done', 'Not done');
      const snooze = chip('snooze', 'Snooze');
      chips.append(notDone, snooze);
      const date = el('input', 'styled-prompt-input ask-form-field ask-form-check-date');
      date.type = 'date';
      date.setAttribute('aria-label', `Snooze “${e.label}” to`);
      const dateRow = el('div', 'ask-form-field-row ask-form-check-date-row');
      dateRow.appendChild(date);
      const note = el('input', 'styled-prompt-input ask-form-field ask-form-check-note');
      note.type = 'text';
      note.placeholder = 'Note (optional)';
      note.setAttribute('aria-label', `Note for “${e.label}”`);
      const sync = () => {
        const a = st.value[e.id] || {};
        cb.checked = a.state === 'done';
        notDone.classList.toggle('is-selected', a.state === 'not_done');
        notDone.setAttribute('aria-pressed', a.state === 'not_done' ? 'true' : 'false');
        snooze.classList.toggle('is-selected', a.state === 'snooze');
        snooze.setAttribute('aria-pressed', a.state === 'snooze' ? 'true' : 'false');
        dateRow.hidden = a.state !== 'snooze';
        row.dataset.state = a.state || '';
      };
      const setState = (name) => {
        const a = st.value[e.id] || {};
        st.value[e.id] = { ...a, state: a.state === name ? '' : name };
        sync();
        clearError(q);
        if (name === 'snooze' && st.value[e.id].state === 'snooze') { try { date.focus(); } catch (_) {} }
      };
      cb.addEventListener('change', () => { st.value[e.id] = { ...(st.value[e.id] || {}), state: cb.checked ? 'done' : '' }; sync(); clearError(q); });
      notDone.addEventListener('click', () => setState('not_done'));
      snooze.addEventListener('click', () => setState('snooze'));
      date.addEventListener('input', () => { st.value[e.id] = { ...(st.value[e.id] || {}), date: date.value }; clearError(q); });
      note.addEventListener('input', () => { st.value[e.id] = { ...(st.value[e.id] || {}), note: note.value }; });
      row.append(box, chips, dateRow, note);
      list.appendChild(row);
      sync();
      dateField(date);
    });
    return list;
  }

  function inputFor(q) {
    const st = state[q.id];
    const wrap = el('div', 'ask-form-input');
    const opts = q.options || [];
    if (q.kind === 'single' || q.kind === 'multi') {
      const list = el('div', 'ask-user-options');
      opts.forEach((opt, i) => list.appendChild(choiceButton(q, opt, i + 1, 'ask-user-option ask-form-choice')));
      wrap.appendChild(list);
      const other = el('input', 'styled-prompt-input ask-user-other-input ask-form-other-input');
      other.type = 'text';
      other.placeholder = q.kind === 'multi' ? 'Other (added to selection)...' : 'Other... (type your own answer)';
      other.setAttribute('aria-label', `Other answer for: ${q.question}`);
      other.addEventListener('input', () => {
        st.other = other.value;
        if (q.kind === 'single' && other.value.trim()) { st.value = null; syncChoices(q); }
        clearError(q);
      });
      wrap.appendChild(other);
    } else if (q.kind === 'cards') {
      const grid = el('div', 'ask-form-cards');
      opts.forEach((opt, i) => grid.appendChild(choiceButton(q, opt, i + 1, 'ask-form-card')));
      wrap.appendChild(grid);
    } else if (q.kind === 'yes_no') {
      const row = el('div', 'ask-form-yesno');
      ['Yes', 'No'].forEach((label, i) => row.appendChild(
        choiceButton(q, { label }, i + 1, 'ask-user-option ask-form-choice')));
      wrap.appendChild(row);
    } else if (q.kind === 'dropdown') {
      const sel = el('select', 'styled-prompt-input ask-form-select');
      sel.setAttribute('aria-label', q.question);
      const none = el('option', '', q.placeholder || 'Choose...');
      none.value = '';
      sel.appendChild(none);
      opts.forEach((opt) => {
        const o = el('option', '', opt.description ? `${opt.label} - ${opt.description}` : opt.label);
        o.value = opt.label;
        sel.appendChild(o);
      });
      sel.value = st.value || '';
      sel.addEventListener('change', () => { st.value = sel.value || null; clearError(q); });
      wrap.appendChild(sel);
    } else if (q.kind === 'rank') {
      const list = el('div', 'ask-form-rank');
      list.setAttribute('role', 'list');
      renderRank(q, list);
      wrap.appendChild(list);
    } else if (q.kind === 'schedule') {
      wrap.appendChild(scheduleBuilder(q));
    } else if (q.kind === 'checklist') {
      wrap.appendChild(checklistBuilder(q));
    } else if (q.kind === 'text' && q.secret) {
      // Token or key, never shown in clear.
      const input = el('input', 'styled-prompt-input ask-form-field');
      input.type = 'password';
      input.autocomplete = 'off';
      input.setAttribute('aria-label', q.question);
      input.addEventListener('input', () => { st.value = input.value || null; clearError(q); });
      wrap.appendChild(input);
    } else if (q.kind === 'text' && q.line) {
      const input = el('input', 'styled-prompt-input ask-form-field ask-form-text');
      input.type = 'text';
      input.placeholder = q.placeholder || 'Type your answer';
      input.setAttribute('aria-label', q.question);
      input.value = st.value || '';
      input.addEventListener('input', () => { st.value = input.value.trim() ? input.value : null; clearError(q); });
      wrap.appendChild(input);
    } else if (q.kind === 'text') {
      const area = el('textarea', 'styled-prompt-input ask-form-text');
      area.rows = 3;
      area.placeholder = q.placeholder || 'Type your answer';
      area.setAttribute('aria-label', q.question);
      area.value = st.value || '';
      area.addEventListener('input', () => { st.value = area.value.trim() ? area.value : null; clearError(q); });
      wrap.appendChild(area);
    } else {
      const input = el('input', 'styled-prompt-input ask-form-field');
      input.type = { number: 'number', date: 'date', time: 'time', datetime: 'datetime-local' }[q.kind] || 'text';
      input.setAttribute('aria-label', q.question);
      if (q.kind === 'number') {
        if (q.min != null) input.min = String(q.min);
        if (q.max != null) input.max = String(q.max);
        input.step = q.step != null ? String(q.step) : 'any';
        if (q.placeholder) input.placeholder = q.placeholder;
      }
      if (st.value != null) input.value = String(st.value);
      input.addEventListener('input', () => {
        if (q.kind === 'number') {
          const n = input.value === '' ? null : Number(input.value);
          st.value = n == null || Number.isNaN(n) ? null : n;
        } else {
          st.value = input.value || null;
        }
        clearError(q);
      });
      const row = el('div', 'ask-form-field-row');
      row.appendChild(input);
      if (input.type !== 'text' && input.type !== 'number') dateField(input);
      if (q.unit) row.appendChild(el('span', 'ask-form-unit', q.unit));
      wrap.appendChild(row);
    }
    return wrap;
  }

  function errorFor(q) {
    const v = valueOf(q);
    if (q.kind === 'checklist') {
      const bad = (v || []).find((a) => a.state === 'snooze' && !a.date);
      return bad ? `Pick a date to snooze “${bad.label}” to.` : '';
    }
    if (q.required !== false && isEmptyAnswer(v)) return 'Answer this one to go on.';
    if (q.kind === 'number' && !isEmptyAnswer(v)) {
      if (q.min != null && v < q.min) return `At least ${q.min}.`;
      if (q.max != null && v > q.max) return `At most ${q.max}.`;
    }
    return '';
  }

  function showError(q, msg) {
    const node = blocks.get(q.id)?.querySelector('.ask-form-error');
    if (node) { node.textContent = msg; node.hidden = !msg; }
  }

  function clearError(q) { showError(q, ''); }

  questions.forEach((q, i) => {
    const block = el('div', 'ask-form-q');
    block.dataset.qid = q.id;
    block.dataset.kind = q.kind;
    block.setAttribute('role', 'group');
    const label = el('div', 'ask-form-q-label');
    label.id = `${uid}-${q.id}-label`;
    label.innerHTML = (questions.length > 1 ? `<span class="ask-form-q-num">Q${i + 1}</span> ` : '')
      + toHtml(q.question)
      + (q.required === false ? ' <span class="ask-form-optional">(optional)</span>' : '');
    block.setAttribute('aria-labelledby', label.id);
    block.appendChild(label);
    block.appendChild(inputFor(q));
    if (q.allow_note !== false) {
      const toggle = el('button', 'ask-form-note-toggle', 'Add details');
      toggle.type = 'button';
      toggle.setAttribute('aria-expanded', 'false');
      const note = el('textarea', 'styled-prompt-input ask-form-note');
      note.rows = 2;
      note.placeholder = 'Details for this answer';
      note.setAttribute('aria-label', `Details for: ${q.question}`);
      note.hidden = true;
      toggle.addEventListener('click', () => {
        note.hidden = !note.hidden;
        toggle.setAttribute('aria-expanded', note.hidden ? 'false' : 'true');
        toggle.textContent = note.hidden ? 'Add details' : 'Hide details';
        if (!note.hidden) note.focus();
      });
      note.addEventListener('input', () => { state[q.id].note = note.value; });
      block.append(toggle, note);
    }
    const err = el('div', 'ask-form-error');
    err.hidden = true;
    err.setAttribute('role', 'alert');
    block.appendChild(err);
    qWrap.appendChild(block);
    blocks.set(q.id, block);
    syncChoices(q);
  });

  function focusQuestion(q) {
    const block = blocks.get(q.id);
    const target = block?.querySelector('.is-selected, input, select, textarea, button');
    try { (target || block)?.focus({ preventScroll: true }); } catch (_) {}
    if (block) bringIntoView(block);
  }

  function bringIntoView(node) {
    if (!card.classList.contains('qcard-mirror')) return;
    let box = card.parentElement;
    while (box && !(box.scrollHeight > box.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(box).overflowY))) box = box.parentElement;
    if (!box || box === document.scrollingElement) return;
    box.scrollTop += node.getBoundingClientRect().top - box.getBoundingClientRect().top;
  }

  function foldLong(row, nodes) {
    if (!nodes.some((n) => n.scrollHeight > n.clientHeight + 1)) return;
    const more = el('button', 'ask-form-note-toggle ask-form-review-more', 'Show all');
    more.type = 'button';
    more.setAttribute('aria-expanded', 'false');
    more.addEventListener('click', () => {
      const open = row.classList.toggle('is-full');
      more.textContent = open ? 'Show less' : 'Show all';
      more.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    row.appendChild(more);
  }

  function renderReview() {
    review.innerHTML = '';
    review.appendChild(el('div', 'ask-form-review-head', 'Check your answers'));
    questions.forEach((q, i) => {
      const row = el('div', 'ask-form-review-row');
      const qText = el('div', 'ask-form-review-q');
      qText.innerHTML = `<span class="ask-form-q-num">Q${i + 1}</span> ${toHtml(q.question)}`;
      const aText = el('div', 'ask-form-review-a');
      aText.innerHTML = toHtml(q.secret && !isEmptyAnswer(valueOf(q)) ? '(hidden)' : answerText(q, valueOf(q), { display: true }));
      const note = _oneLine(state[q.id].note);
      if (note) aText.appendChild(el('span', 'ask-form-review-note', `Note: ${note}`));
      const edit = el('button', 'ask-form-edit', 'Edit');
      edit.type = 'button';
      edit.setAttribute('aria-label', `Edit answer ${i + 1}`);
      edit.addEventListener('click', () => { reviewing = false; index = i; update(); focusQuestion(q); });
      row.append(qText, aText, edit);
      review.appendChild(row);
      foldLong(row, [qText, aText]);
    });
    bringIntoView(review);
  }

  function update() {
    review.hidden = !reviewing;
    qWrap.hidden = reviewing;
    blocks.forEach((block, id) => {
      block.hidden = steps && questions[index]?.id !== id;
    });
    if (reviewing) renderReview();
    if (steps) {
      progress.textContent = reviewing ? `Review (${questions.length}/${questions.length})` : `${index + 1}/${questions.length}`;
    }
    back.hidden = !(reviewing || (steps && index > 0));
    const last = !steps || index >= questions.length - 1;
    primary.textContent = reviewing || (!reviewNeeded && last) ? submitLabel : (last ? 'Review' : 'Next');
  }

  function validate(list) {
    let firstBad = null;
    list.forEach((q) => {
      const msg = errorFor(q);
      showError(q, msg);
      if (msg && !firstBad) firstBad = q;
    });
    if (firstBad) {
      if (steps) { index = questions.indexOf(firstBad); reviewing = false; update(); }
      focusQuestion(firstBad);
    }
    return !firstBad;
  }

  function submit() {
    const answers = {};
    questions.forEach((q) => { answers[q.id] = { value: valueOf(q), note: state[q.id].note }; });
    const rows = questions.map((q) => ({ id: q.id, value: valueOf(q), note: _oneLine(state[q.id].note) }));
    send(formatAskAnswers(questions, answers), rows);
  }

  function advance() {
    if (card.classList.contains('ask-user-answered')) return;
    if (reviewing) { submit(); return; }
    if (steps) {
      if (!validate([questions[index]])) return;
      if (index < questions.length - 1) { index += 1; update(); focusQuestion(questions[index]); return; }
    }
    if (!validate(questions)) return;
    if (reviewNeeded) { reviewing = true; update(); try { primary.focus({ preventScroll: true }); } catch (_) {} return; }
    submit();
  }

  function goBack() {
    if (reviewing) {
      reviewing = false;
      if (steps) index = questions.length - 1;
    } else if (steps && index > 0) {
      index -= 1;
    }
    update();
    if (questions[index]) focusQuestion(questions[index]);
  }

  primary.addEventListener('click', advance);
  back.addEventListener('click', goBack);

  card.addEventListener('keydown', (event) => {
    if (event.isComposing || card.classList.contains('ask-user-answered')) return;
    if (event.key === 'Escape') {
      // Wizard Escape goes to shared escape-layer stack (ui.js).
      if (card.closest('.wizard-dialog')) return;
      // Esc ignored: stray press must not drop answers.
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    if (/^[1-9]$/.test(event.key) && !event.repeat && !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey) {
      if (event.target?.closest?.('input, textarea, select, [contenteditable="true"]')) return;
      if (card.dataset.askUserKind === 'tool_approval') return;
      if (card._askFormKey(Number(event.key))) {
        event.preventDefault();
        event.stopPropagation();
      }
      return;
    }
    if (event.key !== 'Enter' || event.shiftKey || event.ctrlKey || event.altKey || event.metaKey) return;
    const t = event.target;
    if (t?.closest?.('textarea, select, button')) return;
    event.preventDefault();
    advance();
  });

  card._askFormKey = (n) => {
    if (reviewing || card.classList.contains('ask-user-answered')) return false;
    let q = steps ? questions[index] : null;
    if (!q) {
      const focused = document.activeElement?.closest?.('.ask-form-q');
      q = focused ? questions.find((x) => x.id === focused.dataset.qid) : null;
    }
    if (!q || !blocks.get(q.id)?.querySelector('[data-choice]')) {
      q = questions.find((x) => blocks.get(x.id)?.querySelector('[data-choice]') && isEmptyAnswer(valueOf(x)));
    }
    const btn = q && blocks.get(q.id)?.querySelectorAll('[data-choice]')[n - 1];
    if (!btn) return false;
    btn.click();
    return true;
  };

  card._askFormValues = () => {
    const out = {};
    questions.forEach((q) => { out[q.id] = valueOf(q); });
    return out;
  };
  card._askFormNotes = () => {
    const out = {};
    questions.forEach((q) => { if (_oneLine(state[q.id].note)) out[q.id] = _oneLine(state[q.id].note); });
    return out;
  };
  if (typeof onChange === 'function') {
    const fire = () => setTimeout(() => onChange(card._askFormValues()), 0);
    body.addEventListener('input', fire);
    body.addEventListener('click', fire);
  }

  update();
  return body;
}

/** Replace form with given answers (submit or replay). */
export function showAnsweredForm(card, text, html) {
  const answers = parseAskAnswers(text);
  if (!answers) return false;
  const toHtml = typeof html === 'function' ? html : (v) => String(v);
  card.querySelector('.ask-form-body')?.remove();
  const list = el('div', 'ask-form-answers');
  answers.forEach((a, i) => {
    const row = el('div', 'ask-user-answer ask-form-answer');
    row.dataset.qid = String(a.id || '');
    const label = el('span', 'ask-user-answer-label');
    label.innerHTML = `Q${i + 1} ${toHtml(a.question || '')}`;
    const value = el('span', 'ask-user-answer-value');
    value.innerHTML = toHtml(answerText(a, a.value, { display: true }));
    if (a.note) value.appendChild(el('span', 'ask-form-review-note', `Note: ${_oneLine(a.note)}`));
    row.append(label, value);
    list.appendChild(row);
  });
  card.appendChild(list);
  return true;
}
