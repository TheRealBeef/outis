import { emptyHtml, errorHtml, loadingHtml, errorText } from '../ui/widgets/panelStates.js';
import { icon, iconEl } from '../ui/widgets/icons.js';
import { sortPicker } from '../ui/widgets/sortPicker.js';
import { debounce } from '../ui/live.js';
import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';
import { fmtDate, localDay } from '../ui/widgets/fmtTime.js';
import { dateField } from '../ui/widgets/dateField.js';
import Storage from '../ui/boot/storage.js';
import { subscribe, watch } from '../ui/live.js';
import { questionCard } from '../entities/questions.js';
import { itemQuestions, listedQuestion, onQuestionCount, questionCount, refresh } from '../entities/questionsView.js';

export const OPEN_ITEMS_ICON = icon('list-checks', { size: 13 });

const SEARCH_MS = 250;
const LIVE_MS = 800;
const COUNT_MS = 1500;
const KIND_KEY = 'outis-open-items-kind';
const QUESTION = 'question';
const TASK = 'task';
const _KINDS = [[QUESTION, 'Questions', 'What Outis asks about your pages, and questions written on them'],
  [TASK, 'Tasks', 'Tasks written on your pages']];
const _WHEN = [['', 'Any date'], ['overdue', 'Overdue'], ['week', 'Next 7 days'], ['dated', 'Dated']];
const _STATUS = [['open', 'Open'], ['done', 'Done'], ['all', 'All']];

async function _undo(runId) {
  try {
    await apiJson('/api/bulk-tidy/undo', { method: 'POST', body: { run_id: runId }, fallback: 'Undo failed' });
    window.uiModule?.showToast?.('Undone');
  } catch (e) { window.uiModule?.showToast?.('Undo: ' + (e.message || e)); }
  document.dispatchEvent(new CustomEvent('open-items:changed'));
}

function _openPage(path) {
  try { window.libraryModule?.openPage?.(path); } catch (_) { /* Library not ready */ }
}

function _select(options, value, label, onChange) {
  const sel = el('select', { 'aria-label': label });
  for (const [v, text] of options) sel.appendChild(el('option', { value: v }, text));
  sel.value = value;
  sel.addEventListener('change', () => onChange(sel.value));
  const wrap = el('div', 'memory-sort-picker', sel);
  sortPicker(sel, { icon: () => icon('list-filter', { size: 13 }) });
  return wrap;
}

function _addDays(day, n) {
  const d = new Date(day + 'T00:00:00');
  d.setDate(d.getDate() + n);
  return localDay(d);
}

async function _change(action, body) {
  const out = await apiJson(`/api/vault/open-items/${action}`, { method: 'POST', body, fallback: 'Not changed' });
  window.uiModule?.undoToastFor?.(out.text || 'Saved', out.undo ? () => _undo(out.undo) : null);
  return out;
}

async function _act(action, body) {
  try {
    await _change(action, body);
    return true;
  } catch (e) {
    window.uiModule?.showToast?.(errorText(e, 'Not changed'));
    return false;
  }
}

function _context(r) { return [r.heading !== r.title ? r.heading : '', r.parent].filter(Boolean).join(' › '); }

/** One task row: tick box, text, date / task chips, context, Schedule. */
function _row(r, today, redraw) {
  const li = el('li', 'rev-row oi-row');
  li.dataset.handle = r.handle;
  if (r.depth) li.style.paddingLeft = `calc(${Math.min(r.depth, 4)} * var(--space-4))`;
  const cb = document.createElement('input');
  cb.type = 'checkbox';
  cb.className = 'oi-tick';
  cb.checked = r.status === 'done' || r.status === 'cancelled';
  cb.setAttribute('aria-label', `${cb.checked ? 'Untick' : 'Tick'} ${r.text}`);
  cb.addEventListener('change', async () => {
    cb.disabled = true;
    const ok = await _act(cb.checked ? 'tick' : 'untick', { handle: r.handle });
    if (!ok) cb.checked = !cb.checked;
    redraw();
  });
  li.appendChild(cb);
  li.appendChild(el('span', 'oi-text', r.text));
  const day = r.due || r.scheduled;
  if (day) {
    const late = r.status === 'open' && day < today;
    li.appendChild(el('span', { class: 'oi-chip' + (late ? ' oi-late' : ''), title: r.due ? 'Due' : 'Scheduled' },
      (late ? 'overdue ' : '') + fmtDate(day)));
  }
  if (r.task) li.appendChild(el('span', { class: 'oi-chip', title: 'Scheduled as a Tasks item; ticking either side ticks the other' },
    `task ${r.task.status}`));
  const ctx = _context(r);
  if (ctx) li.appendChild(el('span', 'rev-meta', ctx));
  const acts = el('span', 'rev-actions');
  if (r.status === 'open' && r.form !== 'fm') {
    acts.appendChild(btn(r.task ? 'Reschedule' : 'Schedule', 'memory-toolbar-btn oi-schedule', () => _scheduleForm(li, r, redraw),
      { title: 'Make it a Tasks item on a date (synced to TickTick); the line gets the date' }));
    if (r.task) acts.appendChild(btn('Unschedule', 'memory-toolbar-btn oi-unschedule', async () => {
      await _act('unschedule', { handle: r.handle });
      redraw();
    }, { title: 'Move its task to the Trash and take the date off the line' }));
  }
  if (acts.childNodes.length) li.appendChild(acts);
  return li;
}

function _inlineForm(li, cls, fields, submitLabel, onSubmit) {
  li.querySelector('.oi-form')?.remove();
  const form = el('form', `oi-form ${cls}`);
  for (const f of fields) form.appendChild(f);
  const ok = btn(submitLabel, 'memory-toolbar-btn oi-ok');
  ok.type = 'submit';
  const cancel = btn('Cancel', 'memory-toolbar-btn oi-cancel', () => form.remove());
  form.append(ok, cancel);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    ok.disabled = true;
    if (await onSubmit()) form.remove();
    else ok.disabled = false;
  });
  li.appendChild(form);
  fields[0]?.focus?.();
}

function _scheduleForm(li, r, redraw) {
  const date = el('input', { type: 'date', class: 'oi-input oi-date', 'aria-label': 'Date' });
  date.value = r.due || r.scheduled || '';
  const time = el('input', { type: 'time', class: 'oi-input oi-time', 'aria-label': 'Time (optional)' });
  dateField(date);
  dateField(time);
  _inlineForm(li, 'oi-schedule-form', [date.parentElement, time.parentElement], 'Schedule', async () => {
    if (!date.value) return false;
    const ok = await _act('schedule', { handle: r.handle, when: time.value ? `${date.value} ${time.value}` : date.value });
    if (ok) redraw();
    return ok;
  });
  date.focus();
}

const _stem = path => String(path || '').split('/').pop().replace(/\.md$/i, '');

/** The questions shown: Outis' own about pages, then lines written on pages ({key, sig, path, title, later, card()}). */
function _questionRows(state, lines, asked, changed) {
  const rows = asked.map((x) => {
    const later = !!x.later_until && x.later_until * 1000 > Date.now();
    return { key: `ask:${x.id}`, sig: `${x.question}\n${x.quote}\n${(x.options || []).join('|')}`, path: x.item.id, title: x.name || _stem(x.item.id), later, asked: true,
      card: () => listedQuestion(later ? x : { ...x, name: '', source: '', info: null }, 'item_questions', { onDone: () => refresh() }) };
  });
  const twins = new Map();
  for (const r of lines) {
    const base = `${r.path}\n${r.text}`;
    const n = twins.get(base) || 0;
    twins.set(base, n + 1);
    const key = `line:${n}:${base}`;
    const later = state.putOff.has(key);
    state.handles.set(key, r.handle);
    rows.push({ key, sig: _context(r), path: r.path, title: r.title || _stem(r.path), later,
      card: () => questionCard({ id: r.handle, question: r.text, name: _context(r), source: later ? `Wiki page: ${r.title || _stem(r.path)}` : '', link: r.path }, {
        later: false,
        skipLabel: later ? 'Back to the list' : 'Skip for now',
        skipTitle: later ? 'Put it back with its page' : 'Moves it to the end of this list; nothing changes on the page',
        onOpen: _openPage,
        answer: ({ text }) => _change('answer', { handle: state.handles.get(key), answer: text }),
        skip: async () => { if (later) state.putOff.delete(key); else state.putOff.add(key); return {}; },
        onDone: changed,
      }) });
  }
  return rows;
}

/** `nodes` as the children of `parent`: only what moved is touched, so a field keeps its focus. */
function _place(parent, nodes) {
  const want = new Set(nodes);
  for (const c of [...parent.children]) if (!want.has(c)) c.remove();
  nodes.forEach((n, i) => { if (parent.children[i] !== n) parent.insertBefore(n, parent.children[i] || null); });
}

function _section(state, key, title, path) {
  let sec = state.sections.get(key);
  if (!sec) {
    const count = el('span', 'memory-count');
    const box = el('div', 'oi-cards');
    sec = el('section', 'rev-section oi-page', el('h3', 'rev-section-head', path ? _pageLink(path, title) : title, count), box);
    sec._box = box;
    sec._count = count;
    state.sections.set(key, sec);
  }
  return sec;
}

function _drawQuestions(state, wrap, rows, { total, filtered }) {
  if (!rows.length) {
    state.cards.clear();
    wrap.innerHTML = emptyHtml({ text: filtered ? 'Nothing matches.' : 'No questions. What Outis asks about your pages, and questions written on them (- [?]), show here.', compact: true });
    return;
  }
  const live = new Set();
  const cardOf = (r) => {
    const key = `${r.later ? 'later:' : ''}${r.key}`;
    live.add(key);
    const had = state.cards.get(key);
    if (had && !had.classList.contains('entity-q-answered') && (had._sig === r.sig || had.querySelector('.entity-q-input')?.value)) return had;
    const card = r.card();
    card._sig = r.sig;
    state.cards.set(key, card);
    return card;
  };
  for (const r of rows.slice().sort((a, b) => (b.asked ? 1 : 0) - (a.asked ? 1 : 0) || a.path.localeCompare(b.path))) {
    if (!state.order.has(r.path)) state.order.set(r.path, state.order.size);
  }
  const pages = new Map();
  for (const r of rows.filter(x => !x.later)) {
    if (!pages.has(r.path)) pages.set(r.path, []);
    pages.get(r.path).push(r);
  }
  const groups = [...pages.entries()].sort((a, b) => state.order.get(a[0]) - state.order.get(b[0]))
    .map(([path, list]) => [_section(state, path, list[0].title, path), list]);
  const later = rows.filter(x => x.later);
  if (later.length) groups.push([_section(state, '', 'For later', ''), later]);
  for (const [sec, list] of groups) {
    sec._count.textContent = String(list.length);
    _place(sec._box, list.map(cardOf));
  }
  for (const key of [...state.cards.keys()]) if (!live.has(key)) state.cards.delete(key);
  const nodes = groups.map(g => g[0]);
  if (rows.length < total && !filtered) nodes.push(_note(state, `Showing ${rows.length} of ${total} questions; the next ones come up as you answer.`));
  _place(wrap, nodes);
}

function _note(state, text) {
  state.note = state.note || el('p', 'rev-meta oi-count');
  state.note.textContent = text;
  return state.note;
}

/** The field of the question after `card` (else the one before it) takes the focus. */
function _focusNext(view, card) {
  const cards = [...view.querySelectorAll('.entity-q')];
  const at = cards.indexOf(card);
  const free = c => c !== card && !c.matches('.entity-q-busy, .entity-q-sent, .entity-q-answered');
  const next = cards.slice(at + 1).find(free) || cards.slice(0, Math.max(0, at)).reverse().find(free);
  const input = next?.querySelector('.entity-q-input');
  if (!input) return;
  input.focus({ preventScroll: true });
  next.scrollIntoView({ block: 'nearest' });
}

function _pageLink(path, title) {
  const a = el('a', { class: 'rev-link', href: '#', title: path }, title || path);
  a.addEventListener('click', (e) => { e.preventDefault(); _openPage(path); });
  return a;
}

function _bar(state, redraw) {
  const pick = (key) => (v) => { state[key] = v; redraw(); };
  const q = el('input', { type: 'search', class: 'oi-search', placeholder: 'Search', 'aria-label': 'Search open items', autocomplete: 'off' });
  q.value = state.q;
  q.addEventListener('input', debounce(() => { state.q = q.value; q.parentElement.classList.toggle('has-q', !!state.q.trim()); redraw(); }, SEARCH_MS));
  const kinds = el('div', { class: 'lk-chips oi-kinds', role: 'group', 'aria-label': 'Open items' }, _KINDS.map(([key, label, title]) => {
    const b = btn('', 'memory-toolbar-btn lk-chip', () => {
      if (state.kind === key) return;
      state.kind = key;
      Storage.set(KIND_KEY, key);
      redraw();
    }, { title, attrs: { 'data-kind': key } });
    b.append(label, ' ', el('span', 'memory-count'));
    return b;
  }));
  const status = _select(_STATUS, state.status, 'Status', pick('status'));
  const when = _select(_WHEN, state.when, 'Date', pick('when'));
  status.dataset.kind = TASK;
  when.dataset.kind = TASK;
  return el('div', 'lk-bar oi-bar', [kinds, el('label', { class: 'todos-search lk-search' }, [iconEl('search', { size: 12 }), q]), status, when]);
}

function _syncBar(view, state) {
  for (const b of view.querySelectorAll('.oi-kinds > .lk-chip')) {
    const on = b.dataset.kind === state.kind;
    b.classList.toggle('active', on);
    b.setAttribute('aria-pressed', String(on));
    b.querySelector('.memory-count').textContent = state.counts ? String(state.counts[b.dataset.kind]) : '';
  }
  for (const p of view.querySelectorAll('.oi-bar > [data-kind]')) p.hidden = p.dataset.kind !== state.kind;
}

/**
 * Open items view into `host`: Questions (one after another: an answer moves on to the next) and Tasks, each with
 * its count. `project` narrows it to a project's pages; `compact` leaves the title out.
 */
export async function renderOpenItems(host, { project = '', compact = false } = {}) {
  if (!host) return;
  const state = host._oi || (host._oi = { kind: Storage.get(KIND_KEY) === TASK ? TASK : '', status: 'open', when: '', q: '', seq: 0, counts: null,
    putOff: new Set(), handles: new Map(), cards: new Map(), sections: new Map(), order: new Map(), note: null });
  const redraw = () => renderOpenItems(host, { project, compact });
  let view = host.querySelector(':scope > .oi-view');
  if (!view) {
    view = el('div', 'rev-view oi-view');
    if (!compact) view.append(el('div', 'lk-head', [el('h3', 'lk-title', 'Open items')]));
    view.append(_bar(state, redraw), el('div', 'oi-list', el('div', { html: loadingHtml('Reading open items…') })));
    view.addEventListener('question:sent', (e) => {
      const typed = document.activeElement?.matches?.('.entity-q-input');
      if (typed || !window.matchMedia('(pointer: coarse)').matches) setTimeout(() => _focusNext(view, e.target), 0);
    });
    host.replaceChildren(view);
    const onChanged = () => { if (view.isConnected) redraw(); else stop(); };
    const unwatch = watch(['wiki', 'item_questions'], redraw, { root: view, ms: LIVE_MS,
      isOpen: () => { if (!view.isConnected) stop(); return view.offsetParent !== null; }, busy: () => !!view.querySelector('.oi-form') });
    const offAsked = onQuestionCount(() => { if (!view.isConnected) stop(); else if (state.kind !== TASK && state.counts) redraw(); });
    const stop = () => { document.removeEventListener('open-items:changed', onChanged); unwatch(); offAsked(); };
    document.addEventListener('open-items:changed', onChanged);
  }
  const wrap = view.querySelector('.oi-list');
  _syncBar(view, state);
  const kind = state.kind || QUESTION;
  const q = state.q.trim();
  const params = new URLSearchParams({ type: kind, status: kind === TASK ? state.status : 'open' });
  if (project) params.set('project', project);
  if (q) params.set('text', q);
  const seq = ++state.seq;
  let data, asked;
  try {
    [data, asked] = await Promise.all([apiJson('/api/vault/open-items?' + params.toString()), itemQuestions('wiki')]);
  } catch (e) {
    if (seq === state.seq) wrap.innerHTML = errorHtml({ text: errorText(e, 'Open items could not be loaded.') });
    return;
  }
  if (seq !== state.seq) return;
  if (project) { const own = new Set(data.pages || []); asked = asked.filter(x => own.has(x.item.id)); }
  state.counts = { [QUESTION]: data.open.question + asked.length, [TASK]: data.open.task };
  if (!project) _setLines(data.open.question);
  if (!state.kind) {
    state.kind = state.counts[QUESTION] || !state.counts[TASK] ? QUESTION : TASK;
    if (state.kind !== kind) { redraw(); return; }
  }
  _syncBar(view, state);
  if (state.kind === TASK) { _drawTasks(state, wrap, data, redraw); return; }
  const want = q.toLowerCase();
  const hits = want ? asked.filter(x => `${x.name} ${x.question} ${x.quote}`.toLowerCase().includes(want)) : asked;
  const changed = () => { document.dispatchEvent(new CustomEvent('open-items:changed')); };
  _drawQuestions(state, wrap, _questionRows(state, data.items || [], hits, changed), { total: state.counts[QUESTION], filtered: !!want });
}

function _drawTasks(state, wrap, data, redraw) {
  const today = data.today;
  const keep = { overdue: (d) => d && d < today, week: (d) => d && d <= _addDays(today, 7), dated: (d) => !!d }[state.when];
  const items = keep ? data.items.filter((r) => keep(r.due || r.scheduled)) : data.items;
  state.cards.clear();
  wrap.replaceChildren();
  if (!items.length) {
    const plain = state.status === 'open' && !state.q.trim() && !state.when;
    wrap.innerHTML = emptyHtml({ text: plain ? 'No open tasks. Tasks (- [ ]) written in wiki pages show here.' : 'Nothing matches.', compact: true });
    return;
  }
  const byPage = new Map();
  for (const r of items) {
    if (!byPage.has(r.path)) byPage.set(r.path, []);
    byPage.get(r.path).push(r);
  }
  const first = rows => rows.map((r) => r.due || r.scheduled).filter(Boolean).sort()[0] || '9999';
  const pages = [...byPage.entries()].sort((a, b) => first(a[1]).localeCompare(first(b[1])) || a[0].localeCompare(b[0]));
  if (data.items.length < data.total) wrap.appendChild(el('p', 'rev-meta oi-count', `Showing ${items.length} of ${data.total} tasks`));
  for (const [path, rows] of pages) {
    const ul = el('ul', 'rev-list');
    rows.sort((x, y) => (x.line || 0) - (y.line || 0)).forEach((r) => ul.appendChild(_row(r, today, redraw)));
    wrap.appendChild(el('section', 'rev-section oi-page',
      el('h3', 'rev-section-head', _pageLink(path, rows[0].title), el('span', 'memory-count', String(rows.length))), ul));
  }
}

let _lines = null;
const _countFns = new Set();

function _tell() { for (const fn of _countFns) fn(openQuestionCount()); }

function _setLines(n) {
  if (n === _lines) return;
  _lines = n;
  _tell();
}

const _loadLines = debounce(async () => {
  if (!_countFns.size) return;
  try { _setLines((await apiJson('/api/vault/open-items?type=question&limit=1')).open.question); } catch (_) { /* the count stays */ }
}, COUNT_MS);

/** Questions waiting in Library > Open items: Outis' own about pages + lines written on pages. */
export function openQuestionCount() { return (_lines || 0) + (questionCount('wiki') || 0); }

/** fn(count) now-ish and whenever it moves; returns off(). */
export function onOpenQuestions(fn) {
  _countFns.add(fn);
  const offAsked = onQuestionCount(_tell);
  const offLive = subscribe('wiki', _loadLines);
  _loadLines();
  return () => { _countFns.delete(fn); offAsked(); offLive(); };
}

export default { renderOpenItems, OPEN_ITEMS_ICON };
