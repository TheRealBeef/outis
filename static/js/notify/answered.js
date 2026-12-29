import { apiJson } from '../ui/boot/http.js';
import { el } from '../ui/widgets/dom.js';
import { emptyState, errorState } from '../ui/widgets/panelStates.js';
import { createLoadingRow } from '../ui/widgets/spinner.js';
import { relTime } from '../ui/widgets/relTime.js';
import { ANSWER_CHARS } from '../entities/questions.js';

const API = `${window.location.origin}/api/items/answers`;
const QUESTIONS = `${window.location.origin}/api/questions?status=answered`;
const POLL_MS = 3000;
export const STATUS_WORDS = {
  queued: 'Queued', working: 'Working', applied: 'Applied', needs_you: 'Needs you', failed: 'Failed', undone: 'Undone',
  closed: 'Closed',
};

let _cache = null;

export const list = () => apiJson(API, { fallback: 'Could not load your answers' }).then(d => { _cache = d; return d; });
export const cached = () => _cache;
const _post = (id, action, body) => apiJson(`${API}/${encodeURIComponent(id)}/${action}`,
  { method: 'POST', body: body || {}, fallback: 'Could not save' });

function _changed() {
  for (const ev of ['outis:entities-changed', 'outis:needs-you-refresh', 'outis:answers-changed']) {
    try { window.dispatchEvent(new CustomEvent(ev)); } catch (_) {}
  }
}

async function _open(href) {
  if (!href) return;
  try { (await import('../ui/boot/lazyModules.js')).openHref(href); } catch (_) {}
}

function _reply(placeholder, label, onSend, initial = '') {
  const form = el('form', 'entity-q-form answered-reply');
  const input = el('textarea', 'styled-prompt-input entity-q-input');
  input.rows = 2;
  input.maxLength = ANSWER_CHARS;
  input.placeholder = placeholder;
  input.value = initial;
  input.setAttribute('aria-label', placeholder);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
  });
  const b = el('button', 'memory-toolbar-btn project-primary', label);
  b.type = 'submit';
  form.append(input, b);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    e.stopPropagation();
    const text = input.value.trim();
    if (!text) { input.focus(); return; }
    b.disabled = true;
    try { await onSend(text); } catch (err) { window.uiModule?.showToast?.(err.message || 'Could not send', { kind: 'error' }); b.disabled = false; }
  });
  return form;
}

function _changeLi(c) {
  const li = el('li', `answered-change${c.state === 'error' ? ' answered-change-error' : ''}`);
  li.appendChild(el('span', 'answered-change-label', String(c.label || c.op || '')));
  if (c.detail) li.appendChild(el('span', 'answered-change-detail', String(c.detail)));
  if (c.error) li.appendChild(el('span', 'answered-change-why', `Not done: ${c.error}`));
  for (const it of [c, c.also].filter(x => x && x.href)) {
    const o = el('button', 'entity-q-source answered-open', it === c ? 'Open' : `Open ${it.title || ''}`.trim());
    o.type = 'button';
    o.title = `Open ${it.item?.title || it.title || 'it'}`;
    o.addEventListener('click', (e) => { e.stopPropagation(); _open(it.href); });
    li.appendChild(o);
  }
  return li;
}

/** One answer row `a` (src/items/answer_queue.py public). opts.onChange(): after an action; opts.dismiss false:
 * no Dismiss of its own (Needs you adds its shared one at the foot). */
export function answeredRow(a, opts = {}) {
  const row = el('div', 'entity-q answered-row');
  row.dataset.answerId = a.id;
  row.dataset.status = a.status;
  const head = el('div', 'answered-head');
  const chip = el('span', `answered-status answered-${a.status}`, STATUS_WORDS[a.status] || a.status);
  head.appendChild(chip);
  if (a.title) head.appendChild(el('span', 'entity-q-meta', a.title));
  const when = relTime(a.updated_at || a.created_at);
  if (when) head.appendChild(el('span', 'entity-q-meta', when));
  row.appendChild(head);
  row.appendChild(el('div', 'entity-q-text', a.question || 'Question'));
  const said = el('div', 'answered-said');
  said.appendChild(el('span', 'entity-q-meta', 'You said'));
  said.appendChild(el('div', 'answered-text', a.answer || ''));
  for (const t of a.adjust || []) said.appendChild(el('div', 'answered-text answered-adjust', t));
  row.appendChild(said);
  const done = async (fn, word) => {
    row.querySelectorAll('button, textarea').forEach(b => { b.disabled = true; });
    try {
      await fn();
      if (word) window.uiModule?.showToast?.(word);
      _changed();
      opts.onChange?.();
      return true;
    } catch (e) {
      window.uiModule?.showToast?.(e.message || 'Could not save', { kind: 'error' });
      row.querySelectorAll('button, textarea').forEach(b => { b.disabled = false; });
      return false;
    }
  };
  if (a.status === 'queued' || a.status === 'working') {
    const line = el('div', 'entity-q-meta answered-working',
      a.status === 'working' ? 'Outis is taking it in…' : (a.attempts ? `Trying again soon (${a.error || 'the model did not answer'})` : 'Waiting its turn…'));
    line.setAttribute('role', 'status');
    row.appendChild(line);
  }
  if (a.note) row.appendChild(el('div', 'entity-q-meta answered-note', a.note));
  if (a.status === 'closed' && a.closed) row.appendChild(el('div', 'entity-q-meta answered-closed-why', a.closed));
  if ((a.changes || []).length) {
    const ul = el('ul', 'answered-changes');
    ul.setAttribute('aria-label', 'What it changed');
    for (const c of a.changes) ul.appendChild(_changeLi(c));
    row.appendChild(ul);
  }
  if (a.clarify?.text && a.status === 'needs_you') {
    const box = el('div', 'answered-clarify');
    box.appendChild(el('div', 'entity-q-text', a.clarify.text));
    if ((a.clarify.options || []).length) {
      const acts = el('div', 'entity-q-options');
      for (const o of a.clarify.options) {
        const b = el('button', 'memory-toolbar-btn entity-q-option', String(o));
        b.type = 'button';
        b.addEventListener('click', (e) => { e.stopPropagation(); done(() => _post(a.id, 'adjust', { text: String(o) }), 'Sent'); });
        acts.appendChild(b);
      }
      box.appendChild(acts);
    }
    box.appendChild(_reply('Your answer', 'Answer', (text) => done(() => _post(a.id, 'adjust', { text }), 'Sent')));
    row.appendChild(box);
  }
  if (a.status === 'failed') {
    row.appendChild(el('div', 'entity-q-error', a.error || 'Could not take it in.'));
  }
  const tail = el('div', 'entity-q-tail');
  if (a.status === 'failed') {
    const rt = el('button', 'memory-toolbar-btn project-primary', 'Retry');
    rt.type = 'button';
    rt.addEventListener('click', (e) => { e.stopPropagation(); done(() => _post(a.id, 'retry'), 'Sent'); });
    tail.appendChild(rt);
    const ed = el('button', 'memory-toolbar-btn', 'Edit answer');
    ed.type = 'button';
    ed.addEventListener('click', (e) => {
      e.stopPropagation();
      ed.disabled = true;
      row.insertBefore(_reply('Your answer', 'Send', (text) => done(() => _post(a.id, 'retry', { text }), 'Sent'), a.answer || ''), tail);
    });
    tail.appendChild(ed);
  }
  if (a.can_undo && !['queued', 'working'].includes(a.status)) {
    const un = el('button', 'memory-toolbar-btn', 'Undo');
    un.type = 'button';
    un.title = 'Undo everything this answer changed';
    un.addEventListener('click', (e) => { e.stopPropagation(); done(() => _post(a.id, 'undo'), 'Undone'); });
    tail.appendChild(un);
  }
  if (a.can_dismiss && opts.dismiss !== false) {
    const dm = el('button', 'memory-toolbar-btn answered-dismiss', 'Dismiss');
    dm.type = 'button';
    dm.title = 'Off Needs you; nothing is undone';
    dm.addEventListener('click', (e) => {
      e.stopPropagation();
      done(() => _post(a.id, 'dismiss'), null).then((ok) => {
        if (ok) window.uiModule?.undoToastFor?.('Dismissed', () => { _post(a.id, 'reopen').then(_changed).catch(() => {}); },
          { duration: 6000, source: 'needs-you' });
      });
    });
    tail.appendChild(dm);
  }
  if (a.can_reopen) {
    const ro = el('button', 'memory-toolbar-btn answered-reopen', 'Reopen');
    ro.type = 'button';
    ro.title = 'Back on Needs you';
    ro.addEventListener('click', (e) => { e.stopPropagation(); done(() => _post(a.id, 'reopen'), 'Reopened'); });
    tail.appendChild(ro);
  }
  if (['applied', 'needs_you', 'undone', 'closed'].includes(a.status) && !(a.clarify?.text && a.status === 'needs_you')) {
    const ad = el('button', 'memory-toolbar-btn', 'Adjust');
    ad.type = 'button';
    ad.title = 'Correct or add to what Outis made of it';
    ad.addEventListener('click', (e) => {
      e.stopPropagation();
      ad.disabled = true;
      const form = _reply('What should change?', 'Send', (text) => done(() => _post(a.id, 'adjust', { text }), 'Sent'));
      row.insertBefore(form, tail);
      form.querySelector('textarea')?.focus();
    });
    tail.appendChild(ad);
  }
  if (tail.childNodes.length) row.appendChild(tail);
  return row;
}

/** An answered question of a chat or project (src/questions/store.py card). */
function _questionRow(card) {
  const a = card.answer || {};
  const row = el('div', 'entity-q answered-row');
  row.dataset.questionId = card.id;
  const head = el('div', 'answered-head');
  head.appendChild(el('span', 'answered-status answered-applied', 'Answered'));
  if (card.asker_label) head.appendChild(el('span', 'entity-q-meta', card.asker_label));
  const when = relTime(card.answered_at || card.created_at);
  if (when) head.appendChild(el('span', 'entity-q-meta', when));
  row.appendChild(head);
  const shown = (Array.isArray(a.shown) ? a.shown : []).filter(r => r && (r.question || r.answer));
  const pairs = shown.length ? shown.map(r => [r.question || card.title, r.answer || 'Skipped']) : [[card.title, a.text || 'Sent']];
  for (const [question, answer] of pairs) {
    row.appendChild(el('div', 'entity-q-text', question || 'Question'));
    const said = el('div', 'answered-said');
    said.append(el('span', 'entity-q-meta', 'You said'), el('div', 'answered-text', answer));
    row.appendChild(said);
  }
  if (card.session_id) {
    const tail = el('div', 'entity-q-tail');
    const o = el('button', 'memory-toolbar-btn', 'Open its chat');
    o.type = 'button';
    o.addEventListener('click', (e) => {
      e.stopPropagation();
      Promise.all([import('./inboxTabs.js'), import('./needsYou.js')]).then(([tabs, m]) => { tabs.leaveInbox(); m.openItem({ kind: 'chat', session_id: card.session_id }, 'questions'); });
    });
    tail.appendChild(o);
    row.appendChild(tail);
  }
  return row;
}

const _questions = () => apiJson(QUESTIONS, { fallback: 'Could not load your answers' }).then(d => d.questions || []);
const _at = (t) => (typeof t === 'number' ? t * 1000 : Date.parse(t || '') || 0);

/** The Answered list (Needs you chip): what you answered about your knowledge and in chats and projects, newest
 * first. Refetches on their pings and while answers are worked on. */
export function answeredView(opts = {}) {
  const box = el('div', 'answered-list');
  box.appendChild(createLoadingRow('Loading your answers…'));
  let timer = null;
  const stops = [];
  const stopLive = () => stops.forEach(stop => stop?.());
  const draw = (data) => {
    if (!box.isConnected && timer !== null) { clearTimeout(timer); stopLive(); return; }
    const typing = box.contains(document.activeElement) && document.activeElement.matches('textarea');
    if (typing) { timer = setTimeout(load, POLL_MS); return; }
    box.textContent = '';
    const rows = [...(data?.answers || []).map(a => ({ at: _at(a.updated_at || a.created_at), make: () => answeredRow(a, { onChange: load }) })),
      ...(data?.questions || []).map(c => ({ at: _at(c.answered_at || c.created_at), make: () => _questionRow(c) }))]
      .sort((x, y) => y.at - x.at);
    if (!rows.length) {
      box.appendChild(emptyState({ text: 'No answers yet. What you answer shows here.', compact: true, className: 'needs-you-empty' }));
    }
    for (const r of rows) box.appendChild(r.make());
    clearTimeout(timer);
    if (data?.working) timer = setTimeout(load, POLL_MS);
    opts.onCount?.(data);
  };
  const load = () => Promise.all([list(), _questions()]).then(([d, questions]) => draw({ ...d, questions })).catch((e) => {
    box.textContent = '';
    box.appendChild(errorState({ text: e?.message || "Couldn't load your answers.", onRetry: load }));
  });
  import('../ui/live.js').then(m => { for (const area of ['knowledge_answers', 'needs_you']) stops.push(m.watch(area, load, { root: () => (box.isConnected ? box : null) })); }).catch(() => {});
  const onChanged = () => { if (box.isConnected) load(); else window.removeEventListener('outis:answers-changed', onChanged); };
  window.addEventListener('outis:answers-changed', onChanged);
  load();
  return box;
}

export default { list, cached, answeredRow, answeredView, STATUS_WORDS };
