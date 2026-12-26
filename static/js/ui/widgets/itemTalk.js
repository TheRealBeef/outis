import { icon } from './icons.js';
import { apiJson, throwIfNotOk } from '../boot/http.js';
import { el } from './dom.js';
import Storage from '../boot/storage.js';
import { relTime } from './relTime.js';
import { fmtDateTime } from './fmtTime.js';

const OPEN_KEY = 'outis-item-talk-open:';

let _questionCard = null;
/** Hook: `fn(question, opts)` -> card element. */
export function registerQuestionCard(fn) {
  _questionCard = typeof fn === 'function' ? fn : null;
}
const TICK_MS = 1000;
const _state = new Map();

function _url(type, id, tail = '') {
  return `${window.location.origin}/api/items/${encodeURIComponent(type)}/${encodeURIComponent(id)}/talk${tail}`;
}

function _isOpen(type) {
  return Storage.getBool(OPEN_KEY + type);
}

function _setOpen(type, on) {
  Storage.setBool(OPEN_KEY + type, on);
}

const _TRUST_WORD = { true: 'trusted', false: 'untrusted (outside content)' };

/** One item: label + title, text, facts, then kind · writer · when · trust. */
export function infoSide(i, { onOpenChat = null } = {}) {
  const box = el('div', 'item-info-side');
  box.dataset.type = i.type || '';
  const head = el('div', 'item-info-head');
  head.append(el('span', 'item-info-label', i.label || ''));
  if (i.title) head.append(el('span', 'item-info-title', i.title));
  box.append(head);
  if (i.text) box.append(el('div', 'item-info-text', i.text));
  if (i.facts?.length) {
    const ul = el('ul', 'item-info-facts');
    for (const f of i.facts) ul.append(el('li', '', f));
    box.append(ul);
  }
  const meta = el('div', 'item-info-meta');
  const bits = [i.kind, i.checked ? `checked: ${i.checked}` : '', i.source ? `by ${i.source}` : ''].filter(Boolean);
  for (const b of bits) meta.append(el('span', '', b));
  if (i.at) {
    const t = el('span', 'item-info-time', relTime(i.at));
    t.title = fmtDateTime(i.at * 1000);
    meta.append(t);
  }
  if (typeof i.trusted === 'boolean') meta.append(el('span', `item-info-trust${i.trusted ? '' : ' item-info-untrusted'}`, _TRUST_WORD[i.trusted]));
  if (i.session_id && typeof onOpenChat === 'function') {
    const a = el('button', 'entity-q-source item-info-chat', 'source chat');
    a.type = 'button';
    a.title = 'Open the chat it came from';
    a.addEventListener('click', (e) => { e.stopPropagation(); onOpenChat(i.session_id); });
    meta.append(a);
  }
  if (meta.childElementCount) box.append(meta);
  return box;
}

/** Foldable "Details" block of a card's `info` list (closed unless `open`); null when empty. */
export function itemInfo(info, { open = false, onOpenChat = null } = {}) {
  const list = (Array.isArray(info) ? info : []).filter(i => i && (i.text || i.title || i.facts?.length));
  if (!list.length) return null;
  const d = el('details', 'item-info');
  d.open = !!open;
  const sum = el('summary', 'item-info-summary', `Details: ${list.map(i => i.label || i.title).filter(Boolean).join(', ')}`);
  d.append(sum);
  for (const i of list) d.append(infoSide(i, { onOpenChat }));
  return d;
}

/** Short display of a value: lists joined, long text clipped. */
export function shownValue(v) {
  if (v == null || v === '' || (Array.isArray(v) && !v.length)) return '(empty)';
  if (typeof v === 'boolean') return v ? 'yes' : 'no';
  const s = Array.isArray(v) ? v.join(', ') : String(v);
  return s.length > 60 ? `${s.slice(0, 59)}…` : s;
}

/** "Phone → +48 600; City → Kraków" (facts / body edits name what was added). */
export function changesText(changes) {
  return (changes || []).map((c) => {
    const label = c.label || c.field;
    if (c.field === 'facts') return `${label} + ${shownValue(c.new)}`;
    if (c.field === 'body_edit') return `${label}: ${shownValue(c.new)}`;
    return `${label} → ${shownValue(c.new)}`;
  }).join('; ');
}

/** SSE `data:` lines of a fetch body -> onEvent(obj). */
export async function readEvents(res, onEvent) {
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let cut;
    while ((cut = buf.indexOf('\n\n')) >= 0) {
      const chunk = buf.slice(0, cut);
      buf = buf.slice(cut + 2);
      for (const line of chunk.split('\n')) {
        if (!line.startsWith('data: ')) continue;
        try { onEvent(JSON.parse(line.slice(6))); } catch (_) {}
      }
    }
  }
}

function _st(type, id) {
  const k = `${type}:${id}`;
  if (!_state.has(k)) _state.set(k, { busy: false, label: '', since: 0, last: null, questions: [], loaded: false, error: '', views: new Set() });
  return _state.get(k);
}

function _paint(st) { st.views.forEach(v => v()); }

async function _load(type, id, st) {
  try {
    const out = await apiJson(_url(type, id), { fallback: 'Could not load' });
    st.loaded = true;
    st.readOnly = out.read_only || '';
    st.questions = out.questions || [];
    st.last = (out.thread || []).slice(-1)[0] || null;
    st.count = (out.thread || []).length;
    st.iv = out.interview || null;
  } catch (e) {
    st.loaded = true;
    st.error = e.message || 'Could not load';
  }
  _paint(st);
}

async function _send(type, id, st, body, onChanged) {
  if (st.busy) return;
  if (st.ivMode) body = { ...body, interview: true };
  st.busy = true;
  st.error = '';
  st.label = 'Sending';
  st.since = Date.now();
  _paint(st);
  try {
    const res = await fetch(_url(type, id), {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' }, body: JSON.stringify(body),
    });
    await throwIfNotOk(res, 'Could not save');
    let final = null;
    await readEvents(res, (ev) => {
      if (ev.type === 'status') { st.label = ev.label || st.label; _paint(st); }
      else if (ev.type === 'done' || ev.type === 'error') final = ev;
    });
    if (!final) throw new Error('The answer was cut off; try again.');
    if (final.type === 'error') throw new Error(final.message || 'Could not update the item.');
    st.last = final.exchange || st.last;
    st.questions = final.questions || [];
    st.count = (final.thread || []).length;
    st.iv = final.interview || null;
    if (final.exchange?.changes?.length) onChanged?.(final.exchange);
  } catch (e) {
    st.error = e.message || 'Could not update the item.';
  } finally {
    st.busy = false;
    st.label = '';
    st.rounds = (st.rounds || 0) + 1;
    _paint(st);
  }
}

/** Skip one question (or mark it "Not sure": `how.unsure`): closed on the server, no model call; the rest stay. */
async function _skip(type, id, st, qid, how = {}) {
  const mark = how.unsure ? { unsure: true } : { skip: true };
  const out = await apiJson(_url(type, id), { body: { answers: [{ id: qid, ...mark }] }, fallback: 'Could not save' });
  st.questions = out.questions || [];
  _paint(st);
  return out;
}

async function _undo(type, id, st, onChanged) {
  const ex = st.last;
  if (!ex?.can_undo) return;
  try {
    const out = await apiJson(_url(type, id, '/undo'), { body: { exchange: ex.id }, fallback: 'Could not undo' });
    st.last = out.exchange || { ...ex, can_undo: false, undone: true };
    st.note = out.conflicts ? `Undone, except ${out.conflicts} changed since` : '';
    onChanged?.(st.last);
  } catch (e) { st.error = e.message || 'Could not undo'; }
  _paint(st);
}

async function _clear(type, id, st) {
  try {
    await apiJson(_url(type, id), { method: 'DELETE', fallback: 'Could not clear' });
    Object.assign(st, { last: null, questions: [], count: 0, error: '', note: '', iv: null });
  } catch (e) { st.error = e.message || 'Could not clear'; }
  _paint(st);
}

/** Mount the Tell / Ask row in `host`; returns {destroy}. */
export function mountItemTalk(host, { type, id, onChanged, noun = 'item', fullChat = null, interview = null } = {}) {
  if (!host || !type || !id) return { destroy() {}, start() {} };
  const st = _st(type, id);
  st.ivMode = !!interview;
  host.replaceChildren();
  const box = el('section', 'item-talk');
  box.dataset.type = type;
  const head = el('button', 'item-talk-head');
  head.type = 'button';
  head.innerHTML = `${icon('message-square-text', { size: 13 })}<span class="item-talk-title">${interview ? 'Tune with questions' : 'Tell or ask'}</span>`
    + `<span class="item-talk-hint"></span>${icon('chevron-down', { size: 12, cls: 'item-talk-chev' })}`;
  const body = el('div', 'item-talk-body');
  const form = el('form', 'item-talk-form');
  const input = el('textarea', 'styled-prompt-input item-talk-input');
  input.rows = 1;
  input.maxLength = 2000;
  input.placeholder = 'Tell it something, or ask for a change';
  input.setAttribute('aria-label', `Tell or ask about this ${noun}`);
  const send = el('button', 'memory-toolbar-btn project-primary item-talk-send');
  send.type = 'submit';
  send.innerHTML = `${icon('send', { size: 12 })}<span>Send</span>`;
  form.append(input, send);
  let full = null;
  if (typeof fullChat === 'function') {
    full = el('button', 'memory-toolbar-btn item-talk-full');
    full.type = 'button';
    full.innerHTML = `${icon('message-square', { size: 12 })}<span>Open a full chat</span>`;
    full.title = `A whole chat about this ${noun}: questions first, then a rewrite you see as a diff`;
    full.setAttribute('aria-label', 'Open a full chat');
    full.addEventListener('click', async () => {
      full.disabled = true;
      try { await fullChat(); } catch (e) { st.error = e.message || 'Could not open the chat'; _paint(st); }
      full.disabled = false;
    });
    form.append(full);
  }
  const summary = el('div', 'item-talk-summary');
  summary.hidden = true;
  const status = el('div', 'item-talk-status');
  status.setAttribute('role', 'status');
  status.setAttribute('aria-live', 'polite');
  const result = el('div', 'item-talk-result');
  const questions = el('div', 'item-talk-questions');
  const err = el('div', 'entity-q-error item-talk-error');
  err.setAttribute('role', 'alert');
  const tail = el('div', 'item-talk-tail');
  const clear = el('button', 'memory-toolbar-btn item-talk-clear');
  clear.type = 'button';
  clear.innerHTML = `${icon('eraser', { size: 12 })}<span>Clear</span>`;
  clear.title = 'Forget this short exchange (changes stay)';
  tail.append(clear);
  body.append(form, status, result, questions, summary, err, tail);
  box.append(head, body);
  host.append(box);

  let open = interview ? true : _isOpen(type);
  let timer = null;
  let shownQ = '';
  const fit = () => {
    input.style.height = 'auto';
    input.style.height = `${Math.min(input.scrollHeight + input.offsetHeight - input.clientHeight, 160)}px`;
  };

  const render = () => {
    if (!box.isConnected) { st.views.delete(render); if (timer) clearInterval(timer); timer = null; return; }
    box.classList.toggle('open', open);
    head.setAttribute('aria-expanded', open ? 'true' : 'false');
    body.hidden = !open;
    const hint = head.querySelector('.item-talk-hint');
    hint.textContent = st.busy ? (st.label || 'Working') : (st.questions.length ? `${st.questions.length} question${st.questions.length > 1 ? 's' : ''}` : '');
    box.classList.toggle('busy', st.busy);
    box.classList.toggle('asks', !!st.questions.length);
    if (!open) return;
    input.disabled = send.disabled = st.busy || !!st.readOnly;
    if (st.readOnly) input.placeholder = st.readOnly;
    status.hidden = !st.busy;
    if (st.busy) {
      const secs = Math.max(0, Math.round((Date.now() - st.since) / 1000));
      status.innerHTML = '<span class="item-talk-spin" aria-hidden="true"></span><span class="item-talk-label"></span><span class="item-talk-elapsed"></span>';
      status.querySelector('.item-talk-label').textContent = st.label || 'Working';
      status.querySelector('.item-talk-elapsed').textContent = secs >= 1 ? `${secs} s` : '';
    }
    result.replaceChildren();
    const ex = st.last;
    if (ex && !st.busy) {
      if (ex.changes?.length) {
        const line = el('div', 'item-talk-updated');
        line.append(el('span', 'item-talk-what', ex.undone ? 'Undone: ' : 'Updated: '), el('span', 'item-talk-changes', changesText(ex.changes)));
        if (ex.can_undo) {
          const u = el('button', 'memory-toolbar-btn item-talk-undo');
          u.type = 'button';
          u.innerHTML = `${icon('undo-2', { size: 12 })}<span>Undo</span>`;
          u.addEventListener('click', (e) => { e.stopPropagation(); _undo(type, id, st, onChanged); });
          line.append(u);
        }
        result.append(line);
      }
      const notes = [ex.error, ex.note, st.note,
        ex.refused?.length ? `Not changed: ${ex.refused.map(r => `${r.field} (${r.why})`).join(', ')}` : ''].filter(Boolean);
      for (const n of notes) result.append(el('div', 'item-talk-note', n));
      if (ex.reads?.length) {
        const read = el('div', 'item-talk-note item-talk-reads', `Checked: ${ex.reads.map(r => r.label || r.tool).join('; ')}`.slice(0, 300));
        result.append(read);
      }
    }
    const qKey = JSON.stringify([st.rounds || 0, st.questions.map(q => q.id + q.text)]);
    if (qKey !== shownQ) {
      shownQ = qKey;
      questions.replaceChildren();
      for (const q of _questionCard ? st.questions : []) {
        const card = _questionCard({ ...q, question: q.text }, {
          compact: true, later: false,
          answer: (b) => _send(type, id, st, { answers: [{ id: q.id, text: b.text || b.option }] }, onChanged),
          skip: () => _skip(type, id, st, q.id),
          unsure: () => _skip(type, id, st, q.id, { unsure: true }),
        });
        questions.append(card);
      }
    }
    questions.classList.toggle('item-talk-qbusy', st.busy);
    const done = !!(interview && st.iv?.done && !st.busy);
    summary.hidden = !done;
    if (done) {
      summary.replaceChildren(el('div', 'item-talk-what', 'Done. It is now:'));
      for (const line of String(st.iv.summary || '').split('\n').filter(Boolean)) summary.append(el('div', 'item-talk-note', line));
      const row = el('div', 'item-talk-summary-actions');
      if (typeof interview.tryIt === 'function') {
        const tryBtn = el('button', 'memory-toolbar-btn project-primary item-talk-try');
        tryBtn.type = 'button';
        tryBtn.innerHTML = `${icon('message-square', { size: 12 })}<span>Try it</span>`;
        tryBtn.addEventListener('click', () => interview.tryIt());
        row.append(tryBtn);
      }
      const more = el('button', 'memory-toolbar-btn item-talk-more');
      more.type = 'button';
      more.innerHTML = `${icon('message-square-text', { size: 12 })}<span>Ask me more</span>`;
      more.addEventListener('click', () => start());
      row.append(more);
      summary.append(row);
    }
    err.hidden = !st.error;
    err.textContent = st.error || '';
    clear.hidden = !(st.count > 0) || st.busy;
    tail.hidden = clear.hidden;
    if (st.busy && !timer) timer = setInterval(render, TICK_MS);
    if (!st.busy && timer) { clearInterval(timer); timer = null; }
  };

  const start = () => _send(type, id, st, { interview: true }, onChanged);
  if (interview) input.placeholder = 'Answer in your own words, or tell it anything else';

  head.addEventListener('click', () => {
    open = !open;
    _setOpen(type, open);
    render();
    if (open) { if (!st.loaded) _load(type, id, st); fit(); input.focus({ preventScroll: true }); }
  });
  input.value = st.draft || '';
  input.addEventListener('input', () => { st.draft = input.value; fit(); });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
    e.stopPropagation();
  });
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text || st.busy) return;
    input.value = '';
    st.draft = '';
    fit();
    _send(type, id, st, { text }, onChanged);
  });
  clear.addEventListener('click', () => _clear(type, id, st));

  st.views.add(render);
  if (open && !st.loaded) _load(type, id, st);
  render();
  requestAnimationFrame(fit);
  return {
    destroy() { st.views.delete(render); if (timer) clearInterval(timer); },
    start,
  };
}

export default { mountItemTalk, changesText, shownValue, readEvents, itemInfo, infoSide };
