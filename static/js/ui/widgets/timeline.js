import { apiJson } from '../boot/http.js';
import { subscribe } from '../live.js';
import * as Storage from '../boot/storage.js';
import { esc } from './escape.js';
import { icon } from './icons.js';
import { emptyHtml, errorHtml, loadingHtml, errorText } from './panelStates.js';
import { MONTHS_SHORT, localDay, fmtDate } from './fmtTime.js';
import { dateField } from './dateField.js';
import { wikiLinkText } from './wikiLinkText.js';

const API = '/api/timeline';
const HIDE_RECORDED_KEY = 'outis-timeline-hide-recorded';
const STATUS_KINDS = new Set(['goal', 'deadline']);
const KIND_LABEL = { goal: 'Goal', deadline: 'Deadline', event: 'Event', change: 'Change' };
const KIND_ICON = { goal: 'target', deadline: 'flag', event: 'circle-dot', change: 'milestone' };
const STATUS_LABEL = { met: 'Met', missed: 'Missed', dropped: 'Dropped' };
const REL_LABEL = { at: 'On or in', by: 'By', from: 'From', until: 'Until' };
const PRECISIONS = [['year', 'Year'], ['quarter', 'Quarter'], ['month', 'Month'], ['day', 'Day']];
const ROLLUP_WINDOW = { tasks: 'Tasks', calendar: 'Calendar' };

const _ico = (name, size = 12) => icon(name, { size });
const _error = (msg) => { try { (window.uiModule?.showError || window.uiModule?.showToast)?.(msg); } catch (_) { /* no toast */ } };
const _path = (subject) => `${API}/${encodeURIComponent(subject.type)}/${encodeURIComponent(subject.id)}`;

export const timelineApi = {
  read: (subject, { signal } = {}) => apiJson(_path(subject), { signal, fallback: "Couldn't load the Timeline." }),
  add: (subject, entry) => apiJson(_path(subject), { method: 'POST', body: entry, fallback: "Couldn't add it." }),
  patch: (id, body) => apiJson(`${API}/entry/${encodeURIComponent(id)}`, { method: 'PATCH', body, fallback: "Couldn't change it." }),
  remove: id => apiJson(`${API}/entry/${encodeURIComponent(id)}`, { method: 'DELETE', fallback: "Couldn't remove it." }),
};

const _pad = n => String(n).padStart(2, '0');

/** {precision, year, quarter, month, day} of a `when`. */
export function splitWhen(when) {
  const s = String(when || '').trim();
  let m = /^(\d{4})-[Qq]([1-4])$/.exec(s);
  if (m) return { precision: 'quarter', year: m[1], quarter: m[2] };
  m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
  if (m) return { precision: 'day', year: m[1], month: String(+m[2]), day: s };
  m = /^(\d{4})-(\d{2})$/.exec(s);
  if (m) return { precision: 'month', year: m[1], month: String(+m[2]) };
  m = /^(\d{4})$/.exec(s);
  if (m) return { precision: 'year', year: m[1] };
  return { precision: 'year', year: '' };
}

/** Fuzzy date control. get(): "" (nothing typed) | when | null (unreadable). */
export function fuzzyDate({ value = '', label = 'Date', precision = '' } = {}) {
  const el = document.createElement('span');
  el.className = 'tl-fuzzy';
  const parts = splitWhen(value);
  const prec = precision || parts.precision;
  el.innerHTML = `<select class="todo-input tl-prec" aria-label="${esc(label)}: how exact">${PRECISIONS
    .map(([k, l]) => `<option value="${k}"${k === prec ? ' selected' : ''}>${l}</option>`).join('')}</select>
    <input type="number" class="todo-input tl-year" inputmode="numeric" min="1000" max="9999" placeholder="Year" aria-label="${esc(label)}: year" value="${esc(parts.year || '')}">
    <select class="todo-input tl-q" aria-label="${esc(label)}: quarter">${[1, 2, 3, 4]
    .map(q => `<option value="${q}"${String(q) === parts.quarter ? ' selected' : ''}>Q${q}</option>`).join('')}</select>
    <select class="todo-input tl-month" aria-label="${esc(label)}: month">${MONTHS_SHORT
    .map((mo, i) => `<option value="${i + 1}"${String(i + 1) === parts.month ? ' selected' : ''}>${mo}</option>`).join('')}</select>
    <input type="date" class="todo-input tl-day" aria-label="${esc(label)}: day">`;
  const $ = s => el.querySelector(s);
  const precSel = $('.tl-prec');
  const year = $('.tl-year');
  const day = $('.tl-day');
  day.value = parts.day || '';
  dateField(day);
  const dayWrap = day.closest('.date-field') || day;
  const show = () => {
    const p = precSel.value;
    year.hidden = p === 'day';
    $('.tl-q').hidden = p !== 'quarter';
    $('.tl-month').hidden = p !== 'month';
    dayWrap.hidden = p !== 'day';
  };
  precSel.addEventListener('change', () => {
    if (precSel.value === 'day' && !day.value && /^\d{4}$/.test(year.value)) {
      const mo = $('.tl-month').value || '1';
      day.value = `${year.value}-${_pad(mo)}-01`;
    } else if (precSel.value !== 'day' && day.value && !year.value) year.value = day.value.slice(0, 4);
    show();
  });
  show();
  return {
    el,
    get() {
      const p = precSel.value;
      if (p === 'day') return day.value ? (/^\d{4}-\d{2}-\d{2}$/.test(day.value) ? day.value : null) : '';
      const y = String(year.value || '').trim();
      if (!y) return '';
      if (!/^\d{4}$/.test(y)) return null;
      if (p === 'quarter') return `${y}-Q${$('.tl-q').value}`;
      if (p === 'month') return `${y}-${_pad($('.tl-month').value)}`;
      return y;
    },
    focus() { (precSel.value === 'day' ? day : year).focus(); },
  };
}

function _today() { return localDay(new Date()); }

function _overdue(e) {
  return STATUS_KINDS.has(e.kind) && (e.status || 'open') === 'open' && !!e.end_at && e.end_at < _today();
}

function _metaHtml(e, subject) {
  const bits = [];
  if (e.basis === 'history') bits.push('<span>Recorded change, dated when Outis noted it</span>');
  if (e.source_label) bits.push(`<span>from ${esc(e.source_label)}</span>`);
  else if (e.origin === 'derived') bits.push(`<span>${esc(_derivedWord(e))}</span>`);
  if (!e.confirmed) bits.push('<span class="tl-unconfirmed-word">not confirmed</span>');
  if (e.trusted === false) bits.push('<span>from outside content</span>');
  return bits.join(' · ');
}

function _derivedWord(e) {
  return {
    relation: 'from a relation', field: 'from a field', fact: 'from a fact', project: 'from the project', log: 'from the Log',
    lead: 'from the lead', frontmatter: 'from the page properties', open_item: 'an open item on the page',
  }[e.basis] || 'worked out from your data';
}

function _selfLink(link, subject) {
  if (!link) return true;
  if (link.type === subject.type && String(link.id) === String(subject.id)) return true;
  return subject.type === 'page' && link.type === 'page' && !link.line && !link.block;
}

function _rowHtml(e, subject, writable) {
  const status = e.status || (STATUS_KINDS.has(e.kind) ? 'open' : '');
  const overdue = _overdue(e);
  const stored = e.origin === 'stored' || (e.origin === 'memory' && subject.type === 'memory');
  const canEdit = writable && e.editable !== false && stored;
  const word = STATUS_KINDS.has(e.kind) ? `${KIND_LABEL[e.kind]}: ` : '';
  const chip = STATUS_LABEL[status] ? `<span class="tl-chip tl-chip-${esc(status)}">${STATUS_LABEL[status]}</span>`
    : overdue ? '<span class="tl-chip tl-chip-missed">Overdue</span>' : '';
  const acts = [];
  if (canEdit && !e.confirmed && e.origin === 'stored') {
    acts.push(`<button type="button" class="memory-toolbar-btn tl-act" data-act="confirm" title="It's right: keep it as yours">${_ico('check')}<span>Confirm</span></button>`);
  }
  if (canEdit && e.origin === 'stored' && STATUS_KINDS.has(e.kind) && status === 'open') {
    acts.push(`<button type="button" class="memory-toolbar-btn tl-act" data-act="met" title="Mark it met">${_ico('circle-check')}<span>Met</span></button>`);
  }
  if (!_selfLink(e.link, subject)) {
    acts.push(`<button type="button" class="todo-icon-btn tl-act" data-act="open" title="Open where it comes from" aria-label="Open where it comes from">${_ico('external-link')}</button>`);
  }
  if (canEdit) {
    acts.push(`<button type="button" class="todo-icon-btn tl-act" data-act="menu" title="More" aria-label="More actions" aria-haspopup="menu">${_ico('ellipsis')}</button>`);
  }
  const cls = ['tl-row', `tl-kind-${esc(e.kind)}`];
  if (!e.confirmed) cls.push('tl-unconfirmed');
  if (e.origin === 'derived') cls.push('tl-derived');
  if (status && status !== 'open') cls.push('tl-closed');
  return `<li class="${cls.join(' ')}" data-id="${esc(e.id)}" data-basis="${esc(e.basis || '')}">
    <span class="tl-ico" aria-hidden="true">${_ico(KIND_ICON[e.kind] || 'dot')}</span>
    <span class="tl-main">
      <span class="tl-line"><span class="tl-when">${esc(e.label || e.when || '')}</span><span class="tl-text">${esc(word)}${esc(e.text || '')}</span>${chip}</span>
      <span class="todo-hint tl-meta">${_metaHtml(e, subject)}</span>
    </span>
    ${acts.length ? `<span class="tl-acts">${acts.join('')}</span>` : ''}
  </li>`;
}

function _dueText(it) {
  if (!it.due) return 'no date';
  return it.all_day ? fmtDate(it.due.slice(0, 10)) : fmtDate(it.due);
}

function _rollupHtml(r) {
  const bits = [`${r.count} ${r.key === 'calendar' ? (r.count === 1 ? 'event' : 'events') : 'open'}`];
  if (r.overdue) bits.push(`<span class="tl-rollup-overdue">${r.overdue} overdue</span>`);
  if (r.next) bits.push(`next ${esc(wikiLinkText(r.next.title))} ${esc(_dueText(r.next))}`);
  const more = r.count - (r.items || []).length;
  return `<details class="tl-rollup" data-rollup="${esc(r.key)}">
    <summary class="tl-rollup-sum"><span class="tl-rollup-chev" aria-hidden="true">${_ico('chevron-right')}</span><span class="tl-ico" aria-hidden="true">${_ico(r.key === 'calendar' ? 'calendar' : 'list-todo')}</span>
      <span class="tl-rollup-label">${esc(r.label)}</span><span class="todo-hint tl-rollup-facts">${bits.join(' · ')}</span></summary>
    <ul class="tl-rollup-items">${(r.items || []).map(it => `<li><button type="button" class="tl-rollup-item" data-act="rollup-item" data-key="${esc(r.key)}" data-id="${esc(it.id)}">
      <span class="tl-text">${esc(wikiLinkText(it.title) || '(untitled)')}</span>
      <span class="todo-hint">${esc(_dueText(it))}${it.repeat ? ` · ${esc(it.repeat)}` : ''}${it.overdue ? ' · <span class="tl-rollup-overdue">overdue</span>' : ''}</span></button></li>`).join('')}
    </ul>
    <button type="button" class="memory-toolbar-btn tl-rollup-all" data-act="rollup-all" data-key="${esc(r.key)}">${_ico('external-link')}<span>${more > 0 ? `${more} more in ` : 'Open '}${esc(ROLLUP_WINDOW[r.key] || r.label)}</span></button>
  </details>`;
}

/** Body HTML of a read reply. `hideRecorded` drops History-derived rows. */
export function timelineHtml(data, { hideRecorded = false } = {}) {
  const subject = data?.subject || {};
  const writable = subject.writable !== false;
  const all = Array.isArray(data?.entries) ? data.entries : [];
  const entries = hideRecorded ? all.filter(e => e.basis !== 'history') : all;
  const rollups = Array.isArray(data?.rollups) ? data.rollups.filter(r => r && r.count) : [];
  const goals = entries.filter(e => STATUS_KINDS.has(e.kind) && (e.status || 'open') === 'open');
  const rest = entries.filter(e => !goals.includes(e));
  const out = [];
  if (goals.length) {
    out.push(`<section class="tl-group" data-group="goals"><h4 class="tl-head">Goals and deadlines</h4>
      <ol class="tl-list">${goals.map(e => _rowHtml(e, subject, writable)).join('')}</ol></section>`);
  }
  if (rollups.length) {
    out.push(`<section class="tl-group" data-group="scheduled"><h4 class="tl-head">Scheduled</h4>${rollups.map(_rollupHtml).join('')}</section>`);
  }
  const years = new Map();
  for (const e of [...rest].sort((a, b) => String(b.start || '').localeCompare(String(a.start || '')))) {
    const y = String(e.start || '').slice(0, 4) || 'Undated';
    if (!years.has(y)) years.set(y, []);
    years.get(y).push(e);
  }
  for (const [y, list] of years) {
    out.push(`<section class="tl-group" data-group="y${esc(y)}"><h4 class="tl-head">${esc(y)}</h4>
      <ol class="tl-list">${list.map(e => _rowHtml(e, subject, writable)).join('')}</ol></section>`);
  }
  if (!out.length) {
    const text = all.length ? 'Only recorded changes here, and they are hidden.'
      : writable ? 'Nothing on the Timeline yet. Add a goal, a deadline or something that happened.'
        : 'Nothing on the Timeline.';
    return emptyHtml({ text, icon: 'calendar', compact: true });
  }
  return out.join('');
}

function _openLink(link) {
  if (!link) return;
  switch (link.type) {
    case 'entity':
      window.dispatchEvent(new CustomEvent('outis:open-entity', { detail: { id: link.id } }));
      break;
    case 'history':
      window.dispatchEvent(new CustomEvent('outis:open-entity', { detail: { id: link.entity || link.id } }));
      break;
    case 'memory':
      window.dispatchEvent(new CustomEvent('outis:open-memory', { detail: { id: link.id } }));
      break;
    case 'project':
      window.dispatchEvent(new CustomEvent('outis:open-project', { detail: { id: link.id } }));
      break;
    case 'lead':
      window.dispatchEvent(new CustomEvent('outis:open-project', { detail: { id: link.project, tab: 'lead' } }));
      break;
    case 'page':
      if (link.path) window.libraryModule?.openPage?.(link.path);
      break;
    default:
      break;
  }
}

async function _openRollup(key, id) {
  if (key === 'tasks' || !id) {
    window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: id ? { id } : { view: key === 'calendar' ? 'calendar' : undefined } }));
    return;
  }
  const { calendarModule } = await import('../boot/lazyModules.js');
  calendarModule?.openCalendarTo?.(id);
}

function _form(entry, { kinds = ['goal', 'deadline', 'event', 'change'] } = {}) {
  const e = entry || {};
  const kind = e.kind || 'goal';
  const rel = e.rel || (STATUS_KINDS.has(kind) ? 'by' : 'at');
  const form = document.createElement('form');
  form.className = 'tl-form';
  form.noValidate = true;
  form.innerHTML = `<div class="tl-form-row">
      <select class="todo-input tl-f-kind" aria-label="Kind">${kinds.map(k => `<option value="${k}"${k === kind ? ' selected' : ''}>${KIND_LABEL[k]}</option>`).join('')}</select>
      <input type="text" class="todo-input tl-f-text" maxlength="200" placeholder="What" aria-label="What" value="${esc(e.text || '')}">
    </div>
    <div class="tl-form-row tl-f-date">
      <select class="todo-input tl-f-rel" aria-label="When it applies">${Object.entries(REL_LABEL).map(([k, l]) => `<option value="${k}"${k === rel ? ' selected' : ''}>${l}</option>`).join('')}</select>
      <span class="tl-f-span"><span class="todo-hint">to</span></span>
      <label class="tl-f-approx"><input type="checkbox" class="tl-f-approx-box"${e.approx ? ' checked' : ''}><span>About</span></label>
    </div>
    <div class="tl-form-row">
      <button type="submit" class="confirm-btn confirm-btn-primary tl-f-save">${entry ? 'Save' : 'Add'}</button>
      <button type="button" class="confirm-btn confirm-btn-secondary tl-f-cancel">Cancel</button>
      <span class="todo-hint tl-f-error" role="alert"></span>
    </div>`;
  const when = fuzzyDate({ value: e.when || String(new Date().getFullYear()), label: 'When' });
  form.querySelector('.tl-f-rel').after(when.el);
  const end = fuzzyDate({ value: e.end || '', label: 'Ends', precision: e.end ? '' : splitWhen(e.when).precision });
  const span = form.querySelector('.tl-f-span');
  span.appendChild(end.el);
  const kindSel = form.querySelector('.tl-f-kind');
  const relSel = form.querySelector('.tl-f-rel');
  const spanShown = () => relSel.value === 'at' || relSel.value === 'from';
  const showSpan = () => { span.hidden = !spanShown(); };
  let relTouched = !!entry;
  relSel.addEventListener('change', () => { relTouched = true; showSpan(); });
  kindSel.addEventListener('change', () => {
    if (!relTouched) relSel.value = STATUS_KINDS.has(kindSel.value) ? 'by' : 'at';
    showSpan();
  });
  showSpan();
  form._value = () => {
    const w = when.get();
    const text = form.querySelector('.tl-f-text').value.trim();
    if (!text) return { error: 'Say what it is.', focus: '.tl-f-text' };
    if (!w) return { error: w === null ? 'That date is not readable.' : 'Give a year at least.', focus: when };
    const to = spanShown() ? end.get() : '';
    if (to === null) return { error: 'That end date is not readable.', focus: end };
    const body = { kind: kindSel.value, text, when: w, rel: relSel.value, approx: form.querySelector('.tl-f-approx-box').checked };
    if (to) body.end = to;
    else if (entry?.end) body.end = null;
    return { body };
  };
  return form;
}

/**
 * Draw the Timeline of `subject` ({type, id}) into `host`. opts: data (first reply), signal,
 * onLink(link) -> true when handled, onChanged() after each write, areas (live areas, default ['timeline']).
 */
export function mountTimeline(host, subject, { data = null, signal = null, onLink = null, onChanged = null, areas = ['timeline'] } = {}) {
  host._tlCtl?.destroy();
  host.classList.add('tl');
  let cur = data;
  let hide = !!Storage.getBool(HIDE_RECORDED_KEY, false);
  let formEl = null;
  let pending = false;
  let loading = null;
  let destroyed = false;
  const open = (host._tlOpen ||= new Set());

  host.innerHTML = `<div class="tl-bar">
      <span class="todo-hint tl-count" aria-live="polite"></span>
      <button type="button" class="memory-toolbar-btn lk-chip tl-recorded" aria-pressed="true" title="Changes Outis recorded on this entity, dated when it noted them, not when they happened" hidden></button>
      <button type="button" class="memory-toolbar-btn tl-add" hidden>${_ico('plus')}<span>Add</span></button>
    </div>
    <div class="tl-form-slot"></div>
    <div class="tl-body"></div>`;
  const $ = s => host.querySelector(s);
  const body = $('.tl-body');

  function draw() {
    if (!cur) { body.innerHTML = loadingHtml('Loading the Timeline…'); return; }
    for (const d of body.querySelectorAll('.tl-rollup')) { if (d.open) open.add(d.dataset.rollup); else open.delete(d.dataset.rollup); }
    const entries = cur.entries || [];
    const recorded = entries.filter(e => e.basis === 'history').length;
    const writable = cur.subject?.writable !== false && subject.type !== 'memory';
    const shown = hide ? entries.length - recorded : entries.length;
    $('.tl-count').textContent = shown ? `${shown} ${shown === 1 ? 'entry' : 'entries'}` : '';
    const chip = $('.tl-recorded');
    chip.hidden = !recorded;
    chip.setAttribute('aria-pressed', String(!hide));
    chip.classList.toggle('active', !hide);
    chip.innerHTML = `<span>Recorded changes</span><span class="memory-count">${recorded}</span>`;
    $('.tl-add').hidden = !writable || !!formEl;
    body.innerHTML = timelineHtml(cur, { hideRecorded: hide });
    for (const d of body.querySelectorAll('.tl-rollup')) if (open.has(d.dataset.rollup)) d.open = true;
  }

  async function refresh() {
    if (destroyed) return;
    if (formEl) { pending = true; return; }
    const ctl = new AbortController();
    loading?.abort();
    loading = ctl;
    try {
      cur = await timelineApi.read(subject, { signal: ctl.signal });
      if (!destroyed && loading === ctl) draw();
    } catch (err) {
      if (ctl.signal.aborted || destroyed) return;
      body.innerHTML = errorHtml({ text: errorText(err, "Couldn't load the Timeline."), action: { label: 'Retry', className: 'tl-retry' } });
    } finally {
      if (loading === ctl) loading = null;
    }
  }

  function closeForm() {
    formEl?.remove();
    formEl = null;
    $('.tl-add').hidden = cur?.subject?.writable === false;
    host.querySelectorAll('.tl-row.tl-editing').forEach(r => r.classList.remove('tl-editing'));
    if (pending) { pending = false; refresh(); }
  }

  function openForm(entry = null, row = null) {
    closeForm();
    formEl = _form(entry);
    if (row) { row.classList.add('tl-editing'); row.after(formEl); } else $('.tl-form-slot').appendChild(formEl);
    $('.tl-add').hidden = true;
    const err = formEl.querySelector('.tl-f-error');
    formEl.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); closeForm(); $('.tl-add')?.focus(); }
    });
    formEl.querySelector('.tl-f-cancel').addEventListener('click', () => closeForm());
    formEl.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const v = formEl._value();
      if (v.error) {
        err.textContent = v.error;
        if (typeof v.focus === 'string') formEl.querySelector(v.focus)?.focus(); else v.focus?.focus();
        return;
      }
      const save = formEl.querySelector('.tl-f-save');
      save.disabled = true;
      err.textContent = '';
      try {
        if (entry) await timelineApi.patch(entry.id, v.body);
        else {
          const out = await timelineApi.add(subject, v.body);
          if (out && out.added === false) window.uiModule?.showToast?.('Already on the Timeline.');
        }
        onChanged?.();
        formEl.remove();
        formEl = null;
        pending = false;
        await refresh();
        $('.tl-add')?.focus({ preventScroll: true });
      } catch (e) {
        err.textContent = errorText(e, entry ? "Couldn't save it." : "Couldn't add it.");
        save.disabled = false;
      }
    });
    formEl.querySelector('.tl-f-text').focus();
  }

  const entryOf = id => (cur?.entries || []).find(e => String(e.id) === String(id));

  async function act(fn, okMsg) {
    try {
      await fn();
      onChanged?.();
      if (okMsg) window.uiModule?.showToast?.(okMsg);
      await refresh();
    } catch (e) { _error(errorText(e, "That didn't go through.")); }
  }

  async function removeEntry(e) {
    await act(() => timelineApi.remove(e.id));
    const back = { kind: e.kind, when: e.when, end: e.end || undefined, approx: e.approx, rel: e.rel, text: e.text,
      status: STATUS_KINDS.has(e.kind) ? e.status : undefined,
      restore: true, source: e.source || 'you', confirmed: !!e.confirmed, trusted: e.trusted !== false };
    if (e.origin === 'stored') {
      window.uiModule?.undoToastFor?.('Removed from the Timeline.', () => act(() => timelineApi.add(subject, back), 'Back on the Timeline.'));
    } else window.uiModule?.showToast?.('Removed from the Timeline.');
  }

  async function menu(e, anchor) {
    const items = [{ label: 'Edit', icon: _ico('pencil', 14), action: () => openForm(e, anchor.closest('.tl-row')) }];
    if (STATUS_KINDS.has(e.kind)) {
      const st = e.status || 'open';
      for (const [s, label, ic] of [['met', 'Mark met', 'circle-check'], ['missed', 'Mark missed', 'x'], ['dropped', 'Drop it', 'circle'], ['open', 'Reopen', 'target']]) {
        if (s !== st) items.push({ label, icon: _ico(ic, 14), action: () => act(() => timelineApi.patch(e.id, { status: s })) });
      }
    }
    items.push({ label: 'Remove', icon: _ico('trash-2', 14), danger: true, action: () => removeEntry(e) });
    const r = anchor.getBoundingClientRect();
    const { openContextMenu } = await import('./contextMenu.js');
    openContextMenu(items, { x: r.left, y: r.bottom + 4, returnFocus: anchor });
  }

  host.addEventListener('click', onClick);
  async function onClick(ev) {
    const t = ev.target;
    if (t.closest('.tl-add')) { openForm(); return; }
    if (t.closest('.tl-retry')) { body.innerHTML = loadingHtml('Loading the Timeline…'); refresh(); return; }
    if (t.closest('.tl-recorded')) {
      hide = !hide;
      Storage.setBool(HIDE_RECORDED_KEY, hide);
      draw();
      return;
    }
    const b = t.closest('[data-act]');
    if (!b || !host.contains(b)) return;
    if (b.dataset.act === 'rollup-item') { _openRollup(b.dataset.key, b.dataset.id); return; }
    if (b.dataset.act === 'rollup-all') { _openRollup(b.dataset.key, ''); return; }
    const e = entryOf(b.closest('.tl-row')?.dataset.id);
    if (!e) return;
    if (b.dataset.act === 'confirm') act(() => timelineApi.patch(e.id, { confirm: true }), 'Confirmed.');
    else if (b.dataset.act === 'met') act(() => timelineApi.patch(e.id, { status: 'met' }), 'Marked met.');
    else if (b.dataset.act === 'menu') menu(e, b);
    else if (b.dataset.act === 'open') { if (!(onLink && onLink(e.link, e))) _openLink(e.link); }
  }

  const offs = (areas || []).map(a => subscribe(a, () => {
    if (!host.isConnected) { ctl.destroy(); return; }
    refresh();
  }));

  const ctl = {
    refresh,
    get data() { return cur; },
    destroy() {
      if (destroyed) return;
      destroyed = true;
      loading?.abort();
      offs.forEach(f => f());
      host.removeEventListener('click', onClick);
      if (host._tlCtl === ctl) host._tlCtl = null;
    },
  };
  host._tlCtl = ctl;
  signal?.addEventListener('abort', () => ctl.destroy(), { once: true });
  if (cur) draw(); else { draw(); refresh(); }
  return ctl;
}

/**
 * List-kit TabDef "Timeline". `subject(item)` -> {type, id}; `when(item)` hides it;
 * `onLink(link, entry, item)` -> true when the window handles that link itself.
 */
export function timelineTab({ subject, when = null, onLink = null, key = 'timeline', label = 'Timeline' } = {}) {
  return {
    key,
    label,
    ...(when ? { when } : {}),
    errorText: "Couldn't load the Timeline.",
    load: (item, { signal }) => timelineApi.read(subject(item), { signal }),
    render: (el, item, data, ctx) => mountTimeline(el, subject(item), {
      data, signal: ctx.signal, onLink: onLink ? (link, entry) => onLink(link, entry, item) : null,
    }),
  };
}

/** "True from / until" fields of one memory; saves on change. Returns {destroy}. */
export function mountMemoryDates(host, memoryId, { signal = null } = {}) {
  const subject = { type: 'memory', id: String(memoryId) };
  host.classList.add('tl-memdates');
  host.innerHTML = loadingHtml('Loading dates…');
  let alive = true;
  signal?.addEventListener('abort', () => { alive = false; }, { once: true });
  const draw = (entry) => {
    let from = '';
    let until = '';
    if (entry) {
      if (entry.rel === 'by' || entry.rel === 'until') until = entry.when;
      else { from = entry.when; until = entry.end || ''; }
    }
    host.innerHTML = `<span class="memory-detail-label">True from</span><span class="tl-md-from"></span>
      <span class="memory-detail-label">True until</span><span class="tl-md-until"></span>
      <span></span><span class="tl-md-foot"><label class="tl-f-approx"><input type="checkbox" class="tl-md-approx"${entry?.approx ? ' checked' : ''}><span>About (dates are rough)</span></label>
      <span class="todo-hint tl-md-status" aria-live="polite"></span></span>`;
    const f = fuzzyDate({ value: from, label: 'True from' });
    const u = fuzzyDate({ value: until, label: 'True until' });
    host.querySelector('.tl-md-from').appendChild(f.el);
    host.querySelector('.tl-md-until').appendChild(u.el);
    const status = host.querySelector('.tl-md-status');
    let last = JSON.stringify([from, until, !!entry?.approx]);
    const save = async () => {
      const a = f.get();
      const b = u.get();
      const approx = host.querySelector('.tl-md-approx').checked;
      if (a === null || b === null) { status.textContent = 'That date is not readable.'; return; }
      const now = JSON.stringify([a, b, approx]);
      if (now === last) return;
      status.textContent = 'Saving…';
      try {
        if (!a && !b) await timelineApi.remove(`mem:${subject.id}`);
        else if (a) await timelineApi.add(subject, { kind: 'change', text: 'dates', when: a, end: b || undefined, rel: 'from', approx });
        else await timelineApi.add(subject, { kind: 'change', text: 'dates', when: b, rel: 'until', approx });
        last = now;
        status.textContent = 'Saved';
      } catch (e) {
        status.textContent = errorText(e, 'Not saved.');
      }
    };
    host.addEventListener('change', (ev) => { if (ev.target.closest('.tl-fuzzy, .tl-md-approx')) save(); });
  };
  timelineApi.read(subject, { signal }).then((d) => {
    if (!alive) return;
    draw((d.entries || []).find(e => e.id === `mem:${subject.id}`) || null);
  }).catch((e) => {
    if (!alive || e?.name === 'AbortError') return;
    host.innerHTML = errorHtml({ text: errorText(e, "Couldn't load the dates."), compact: true });
  });
  return { destroy() { alive = false; } };
}

export default { timelineApi, timelineHtml, mountTimeline, timelineTab, mountMemoryDates, fuzzyDate, splitWhen };
