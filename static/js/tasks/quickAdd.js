import { esc, icon } from './util.js';
import { fmtTime, fmtDate } from '../ui/widgets/fmtTime.js';
import { apiJson, detailText } from '../ui/boot/http.js';

const PARSE_TIMEOUT_MS = 15000;
const _state = new Map();
const _chips = new Map();
const PRIORITY_TOKENS = { high: 'high', medium: 'medium', low: 'low' };
const TOKEN = /(^|\s)([#~!])([^\s#~!]+)(?=\s|$)/g;

const _norm = (v) => String(v || '').toLowerCase().replace(/[\s_-]+/g, '');

/** List for a `~name` token: exact name (spaces typed as - or _), else the one list it starts. */
export function matchList(lists, word) {
  const want = _norm(word);
  if (!want) return null;
  const open = (lists || []).filter(l => !l.closed && l.kind !== 'note');
  return open.find(l => _norm(l.is_inbox ? 'inbox' : l.name) === want)
    || (open.filter(l => _norm(l.name).startsWith(want)).length === 1 ? open.find(l => _norm(l.name).startsWith(want)) : null);
}

/** Tokens in `text` -> {text (without them), tags, list, priority}; unknown `~` / `!` words stay as text. */
export function takeTokens(text, lists, { trailing = true } = {}) {
  const out = { tags: [], list: null, priority: '' };
  let found = false;
  const rest = String(text || '').replace(TOKEN, (all, lead, sigil, word, offset, whole) => {
    const end = offset + all.length;
    if (!trailing && end === whole.length) return all;
    if (sigil === '#') { out.tags.push(word); found = true; return lead; }
    if (sigil === '!' && PRIORITY_TOKENS[word.toLowerCase()]) { out.priority = PRIORITY_TOKENS[word.toLowerCase()]; found = true; return lead; }
    if (sigil === '~') {
      const lst = matchList(lists, word);
      if (lst) { out.list = { id: lst.id, name: lst.is_inbox ? 'Inbox' : lst.name }; found = true; return lead; }
    }
    return all;
  });
  return found ? { ...out, text: rest.replace(/\s{2,}/g, ' ').replace(/^\s+/, '') } : null;
}

/** Parse one line into task fields.
 *  Resolves { title, start, due, all_day, content } or throws. */
export async function parseLine(text) {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || '';
  const ctl = typeof AbortController === 'function' ? new AbortController() : null;
  const timer = ctl ? setTimeout(() => ctl.abort(), PARSE_TIMEOUT_MS) : null;
  let data;
  try {
    data = await apiJson(`${window.location.origin}/api/calendar/quick-parse`, {
      method: 'POST', signal: ctl?.signal, fallback: 'Could not read the date',
      body: { text, tz, tz_offset: -new Date().getTimezoneOffset() },
    });
  } finally { clearTimeout(timer); }
  if (!data.ok) throw new Error(detailText(data, 'Could not read the date'));
  return data.task || {};
}

/** "Fri 23 Oct" / "Fri 23 Oct, 20:00" / "Fri 23 Oct to Sun 25 Oct". */
export function dateLabel(task) {
  const fmt = (v) => {
    const s = String(v || '');
    if (!s) return '';
    const dateOnly = s.length <= 10;
    const d = new Date(dateOnly ? `${s}T00:00:00` : s);
    if (Number.isNaN(d.getTime())) return s;
    const day = fmtDate(d, { weekday: 'short' });
    return dateOnly || task.all_day ? day : `${day}, ${fmtTime(d)}`;
  };
  const start = fmt(task.start), due = fmt(task.due);
  if (start && due && start !== due) {
    const sameDay = String(task.start).slice(0, 10) === String(task.due).slice(0, 10);
    return sameDay && !task.all_day ? `${start} to ${fmtTime(task.due)}` : `${start} to ${due}`;
  }
  return due || start;
}

function _hasDate(task) { return !!(task && (task.start || task.due)); }

/**
 * Wire one quick-add field.
 *   key            state key (field rebuilt by re-renders)
 *   input          the text field
 *   chipHost       date chip host element
 *   explicitDate() optional: truthy skips reading text
 *   save(body)     create: body = { title, start?, due?, all_day?, content? };
 *                  resolves true on success
 *   busy(on)       optional: working state
 *   error(msg)     show a failure
 *   lists()        optional: task lists for `~List` chips (none = `~` stays text)
 */
export function wireQuickAdd({ key, input, chipHost, explicitDate, save, busy, error, lists }) {
  if (!input) return null;
  if (input._qaCtl) return input._qaCtl;
  let working = false;

  const chips = () => _chips.get(key) || { tags: [], list: null, priority: '' };
  const hasChips = () => { const c = chips(); return !!(c.tags.length || c.list || c.priority); };
  const renderChip = () => {
    if (!chipHost) return;
    const st = _state.get(key);
    const c = chips();
    const parts = [];
    if (st && _hasDate(st.task)) {
      parts.push(`<span class="todo-chip qa-date-chip" title="Read from the text: Enter adds the task with this date">${icon('calendar', 11)}<span>${esc(dateLabel(st.task))}</span><button type="button" data-act="qa-clear-date" aria-label="Remove the date">${icon('x', 9)}</button></span>`);
    }
    if (c.list) parts.push(`<span class="todo-chip qa-token-chip" data-kind="list">${icon('list', 11)}<span>${esc(c.list.name)}</span><button type="button" data-act="qa-clear-chip" data-kind="list" aria-label="Remove the list ${esc(c.list.name)}">${icon('x', 9)}</button></span>`);
    if (c.priority) parts.push(`<span class="todo-chip qa-token-chip prio-${esc(c.priority)}" data-kind="priority">${icon('flag', 11)}<span>${esc(c.priority[0].toUpperCase() + c.priority.slice(1))}</span><button type="button" data-act="qa-clear-chip" data-kind="priority" aria-label="Remove the priority">${icon('x', 9)}</button></span>`);
    c.tags.forEach(t => parts.push(`<span class="todo-chip qa-token-chip" data-kind="tag">#${esc(t)}<button type="button" data-act="qa-clear-chip" data-kind="tag" data-value="${esc(t)}" aria-label="Remove the tag ${esc(t)}">${icon('x', 9)}</button></span>`));
    chipHost.hidden = !parts.length;
    chipHost.innerHTML = parts.join('');
  };
  const reset = () => { _state.delete(key); _chips.delete(key); renderChip(); };

  /** Turn typed tokens into chips; true when any did. */
  const absorb = (trailing) => {
    const got = takeTokens(input.value, lists ? lists() : [], { trailing });
    if (!got) return false;
    const c = chips();
    got.tags.forEach(t => { if (!c.tags.some(x => x.toLowerCase() === t.toLowerCase())) c.tags.push(t); });
    if (got.list) c.list = got.list;
    if (got.priority) c.priority = got.priority;
    _chips.set(key, c);
    input.value = got.text;
    renderChip();
    return true;
  };

  chipHost?.addEventListener('click', (e) => {
    const clearChip = e.target.closest('[data-act="qa-clear-chip"]');
    if (clearChip) {
      e.preventDefault();
      const c = chips();
      if (clearChip.dataset.kind === 'list') c.list = null;
      else if (clearChip.dataset.kind === 'priority') c.priority = '';
      else c.tags = c.tags.filter(t => t !== clearChip.dataset.value);
      _chips.set(key, c);
      renderChip();
      input.focus();
      return;
    }
    if (!e.target.closest('[data-act="qa-clear-date"]')) return;
    e.preventDefault();
    const st = _state.get(key);
    if (st) st.task = {};
    renderChip();
    input.focus();
  });

  const submit = async () => {
    if (working) return;
    if (absorb(true)) { input.focus(); return; }
    const text = input.value.trim();
    if (!text) return;
    working = true;
    busy?.(true);
    try {
      let st = _state.get(key);
      if (!st && !(explicitDate && explicitDate())) {
        let task = null, failed = false;
        try { task = await parseLine(text); } catch (_) { task = {}; failed = true; }
        if (_hasDate(task)) {
          _state.set(key, { task, text });
          if (task.title && input.value.trim() === text) input.value = task.title;
          renderChip();
          return;
        }
        st = { task: {}, text, failed };
      }
      const t = (st && st.task) || {};
      const body = { title: input.value.trim() || text };
      if (t.start) body.start = t.start;
      if (t.due) body.due = t.due;
      if (_hasDate(t)) body.all_day = !!t.all_day;
      if (t.content) body.content = t.content;
      const c = chips();
      if (c.tags.length) body.tags = [...c.tags];
      if (c.list) body.list = c.list.id;
      if (c.priority) body.priority = c.priority;
      if (await save(body)) {
        input.value = '';
        reset();
        if (st && st.failed) error?.('Added without a date: dates could not be read from the text');
      }
    } finally {
      working = false;
      busy?.(false);
    }
  };

  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); submit(); }
    else if (e.key === 'Escape' && (input.value || _state.has(key) || hasChips())) { e.stopPropagation(); input.value = ''; reset(); }
    else if (e.key === 'Backspace' && !input.value && hasChips()) {
      e.preventDefault();
      const c = chips();
      if (c.tags.length) c.tags.pop(); else if (c.priority) c.priority = ''; else c.list = null;
      _chips.set(key, c);
      renderChip();
    }
  });
  input.addEventListener('input', () => {
    if (!input.value.trim() && _state.has(key)) { _state.delete(key); renderChip(); }
    if (/\s$/.test(input.value)) absorb(false);
  });
  renderChip();
  input._qaCtl = { submit, reset };
  return input._qaCtl;
}
