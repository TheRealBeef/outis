// The one question card (src/questions/). The same element for the asking chat, the project Overview, a review
// or Restructure run, Needs you and the review walk's page: asker line, title,
// per question an about chip and folded excerpt, the ask form (agent/askUserForm.js), Dismiss / Skip all; answered
// / dismissed / closed cards show what happened. Answering anywhere posts /api/questions/{id}/answer (the asking
// chat may send it as its own message instead: opts.inChatSend). Server text set escaped.

import { buildAskForm, showAnsweredForm, parseAskAnswers, formatAskAnswers } from '../agent/askUserForm.js';
import { esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { trackWork } from '../ui/widgets/statusChip.js';
import { isStale, closeStale } from '../notify/decisionRow.js';

const API = '/api/questions';
const ABOUT_ICON = { folder: 'folder', page: 'file', term: 'tag', area: 'map' };
const ABOUT_WORD = { page: 'Page', folder: 'Folder', term: 'Term', area: 'Area' };
const SKIP_TITLE = 'The agent goes on its stated assumptions and writes them into the plan';

const _html = (v) => esc(String(v == null ? '' : v));

/** Questions still asked on the card (a walk check settled elsewhere leaves it). */
export const visibleQuestions = (card) => (card?.questions || []).filter(q => q && q.id && q.question && !q.closed);

/** Default open of an about chip: the wiki page (a folder: the wiki). */
export function openAbout(path, kind) {
  if (!path) return;
  if (kind === 'folder') { window.libraryModule?.openWiki?.(); return; }
  window.libraryModule?.openPage?.(path);
}

function _aboutEl(q, opts) {
  const a = q.about;
  if (!a || !(a.label || a.path)) return null;
  const row = document.createElement('div');
  row.className = 'lq-about';
  const word = document.createElement('span');
  word.className = 'project-field-label';
  word.textContent = ABOUT_WORD[a.kind] || 'About';
  const link = document.createElement(a.path && (a.kind === 'page' || a.kind === 'folder') ? 'button' : 'span');
  link.className = link.tagName === 'BUTTON' ? 'lq-about-link' : 'lq-about-term';
  link.innerHTML = `${icon(ABOUT_ICON[a.kind] || 'tag', { size: 13 })}<span>${_html(a.label || a.path)}</span>`;
  if (link.tagName === 'BUTTON') {
    link.type = 'button';
    link.title = `Open ${a.path} in the wiki`;
    link.addEventListener('click', (e) => { e.stopPropagation(); (opts.onOpen || openAbout)(a.path, a.kind); });
  }
  row.append(word, link);
  return row;
}

function _excerptEl(q, opts) {
  if (!q.excerpt) return null;
  const box = document.createElement('details');
  box.className = 'lq-excerpt';
  const first = String(q.excerpt).split('\n').find(l => l.trim()) || '';
  box.innerHTML = `<summary><span class="lq-excerpt-preview">“${_html(first)}”</span></summary><blockquote class="lq-quote">${_html(q.excerpt)}</blockquote>`;
  if (q.about?.kind === 'page' && q.about.path) {
    const open = document.createElement('button');
    open.type = 'button';
    open.className = 'project-strip-link';
    open.textContent = 'Open the page';
    open.addEventListener('click', (e) => { e.stopPropagation(); (opts.onOpen || openAbout)(q.about.path, 'page'); });
    box.appendChild(open);
  }
  return box;
}

function _askerLine(card) {
  const bits = [];
  if (card.asker_label) bits.push(card.asker_label);
  if (card.status === 'open') bits.push(card.blocking ? 'waits for your answer' : 'carries on meanwhile; your answer wakes it');
  if (!bits.length) return null;
  const line = document.createElement('div');
  line.className = 'qcard-asker';
  line.textContent = bits.join(' · ');
  return line;
}

function _row(label, value) {
  const row = document.createElement('div');
  row.className = 'ask-user-answer';
  const l = document.createElement('span');
  l.className = 'ask-user-answer-label';
  l.textContent = label;
  const v = document.createElement('span');
  v.className = 'ask-user-answer-value';
  v.textContent = value;
  row.append(l, v);
  return row;
}

function _settledBody(el, card) {
  const a = card.answer || {};
  if (card.status === 'answered') {
    if (a.text && showAnsweredForm(el, a.text, _html)) return;
    const shown = Array.isArray(a.shown) ? a.shown.filter(r => r && (r.question || r.answer)) : [];
    if (shown.length > 1 || (shown.length === 1 && !a.text)) {
      shown.forEach((r, i) => el.appendChild(_row(`Q${i + 1} ${r.question}`, r.answer || '(skipped)')));
    } else {
      el.appendChild(_row('Answered', a.text || shown[0]?.answer || 'Sent'));
    }
    if (card.asker === 'agent' && card.run_id && !card.read_at) {
      const note = document.createElement('div');
      note.className = 'qcard-status';
      note.textContent = 'Sent: the agent reads it next';
      el.appendChild(note);
    }
  } else if (card.status === 'dismissed') {
    el.appendChild(_row('Skipped', a.skip ? 'Left to the asker’s assumptions' : 'Not answered'));
  } else if (card.status === 'closed') {
    el.appendChild(_row('Closed', card.closed_reason ? `Not answered: ${card.closed_reason}` : 'Not answered'));
  }
}

function _error(el, msg, opts) {
  let box = el.querySelector(':scope > .qcard-error');
  if (!box) {
    box = document.createElement('div');
    box.className = 'ask-form-error qcard-error';
    box.setAttribute('role', 'alert');
    el.appendChild(box);
  }
  box.hidden = !msg;
  box.textContent = msg || '';
  if (msg && opts?.surface && opts.surface !== 'chat') box.scrollIntoView({ block: 'nearest' });
}

/** Answers a form message carries: {question id: {value, note}}. */
function _answersOf(text) {
  const out = {};
  for (const r of parseAskAnswers(text) || []) out[r.id] = { value: r.value, note: r.note || '' };
  return out;
}

async function _post(card, path, body, el, opts, okMsg) {
  const buttons = [...el.querySelectorAll('button')];
  buttons.forEach(b => { b.disabled = true; });
  try {
    const next = await apiJson(`${API}/${encodeURIComponent(card.id)}/${path}`, { body: { ...body, via: opts.surface || '' }, fallback: 'Not sent' });
    _error(el, '');
    if (el.contains(document.activeElement)) document.activeElement.blur();
    opts.toast?.(okMsg);
    const fresh = updateQuestionCard(el, next, opts);
    if (path === 'answer') _trackAnswer(fresh, next);
    opts.onSettled?.(next, fresh);
    try { document.dispatchEvent(new CustomEvent('outis:question-settled', { detail: next })); } catch (_) { /* no document */ }
  } catch (e) {
    if (isStale(e)) { await _stale(card, el, opts, e.message); return; }
    _error(el, e?.message || 'Not sent', opts);
    buttons.forEach(b => { if (b.isConnected) b.disabled = false; });
  }
}

async function _stale(card, el, opts, msg) {
  if (opts.surface === 'needs') {
    closeStale(el, msg, { onClosed: () => opts.onGone?.(card) });
    return;
  }
  let fresh = null;
  try { fresh = await apiJson(`${API}/${encodeURIComponent(card.id)}`); } catch (_) { /* gone */ }
  if (!fresh) { closeStale(el, msg); return; }
  updateQuestionCard(el, fresh, opts);
  const line = document.createElement('div');
  line.className = 'decision-stale-line';
  line.setAttribute('role', 'status');
  line.textContent = msg || 'Already changed';
  el.appendChild(line);
  opts.onSettled?.(fresh, el);
  try { window.dispatchEvent(new CustomEvent('outis:needs-you-refresh')); } catch (_) { /* no window */ }
}

function _openBody(el, card, opts) {
  const qs = visibleQuestions(card);
  const payload = { question: card.title, questions: qs, layout: card.layout };
  const send = (text) => {
    if (opts.legacySend) { opts.legacySend(text, el); return; }
    if (opts.inChatSend && opts.inChatSend(text, card, el) !== false) {
      _markLocal(el, text);
      return;
    }
    _post(card, 'answer', { answers: _answersOf(text) }, el, opts, 'Answer sent');
  };
  buildAskForm(el, payload, { send, html: _html });
  if (qs.length === 1 && String(qs[0].question).trim() === String(card.title || '').trim()) {
    const label = el.querySelector('.ask-form-q-label');
    if (label) label.classList.add('qcard-same-label');
  }
  qs.forEach((q) => {
    const block = [...el.querySelectorAll('.ask-form-q')].find(b => b.dataset.qid === q.id);
    if (!block) return;
    const label = block.querySelector('.ask-form-q-label');
    const about = _aboutEl(q, opts);
    const excerpt = _excerptEl(q, opts);
    if (about) block.insertBefore(about, label);
    if (excerpt) (label?.nextSibling ? block.insertBefore(excerpt, label.nextSibling) : block.appendChild(excerpt));
  });
  if (qs.length === 1 && qs[0].kind === 'single') {
    el.querySelectorAll('[data-choice]').forEach(b => b.addEventListener('click', () => {
      setTimeout(() => { if (!el.classList.contains('ask-user-answered')) el.querySelector('.ask-form-primary')?.click(); }, 0);
    }));
  }
  if (!card.id || opts.legacySend) return;
  const nav = el.querySelector('.ask-form-nav');
  const dismiss = document.createElement('button');
  dismiss.type = 'button';
  dismiss.className = 'confirm-btn qcard-dismiss';
  const skip = !!(card.scoping && card.asker === 'agent');
  dismiss.textContent = 'Skip';
  dismiss.title = skip ? SKIP_TITLE : 'Close the question unanswered; the asker decides itself';
  dismiss.addEventListener('click', () => _post(card, 'dismiss', skip ? { skip: true } : {}, el, opts,
    skip ? 'Skipped: the agent goes on its assumptions' : 'Skipped'));
  nav?.prepend(dismiss);
}

function _trackAnswer(el, card) {
  if (!el?.isConnected || !card?.session_id || card.status !== 'answered') return;
  const slot = document.createElement('div');
  slot.className = 'qcard-work';
  el.appendChild(slot);
  trackWork(el, { sessionId: card.session_id, slot, match: (r) => !(r.state === 'waiting_you' && r.reason === 'answer') });
}

function _markLocal(el, text) {
  el.classList.add('ask-user-answered');
  el.dataset.status = 'answered';
  el.querySelector('.qcard-asker')?.remove();
  el.querySelectorAll('button, input, select, textarea').forEach(x => { x.disabled = true; });
  if (!showAnsweredForm(el, text, _html)) {
    el.querySelector('.ask-form-body')?.remove();
    el.appendChild(_row('Answered', text));
  }
}

/** Fill `el` (an empty card element) for `card`. */
function _fill(el, card, opts) {
  el.className = 'ask-user-card qcard';
  if (opts.surface && opts.surface !== 'chat') el.classList.add('qcard-mirror');
  if (card.blocking === false) el.classList.add('qcard-nonblocking');
  el.setAttribute('role', 'group');
  el.tabIndex = -1;
  el.dataset.askUserKind = 'question';
  el.dataset.questionId = card.id || '';
  el.dataset.status = card.status || 'open';
  el.dataset.blocking = card.blocking === false ? 'false' : 'true';
  el.dataset.qkey = _key(card);
  const asker = _askerLine(card);
  if (asker) el.appendChild(asker);
  const text = String(card.title || card.question || '');
  const round = visibleQuestions(card);
  if ((card.status || 'open') === 'open' && round.length > 1 && round[0].question?.trim() === text.trim()) {
    el.setAttribute('aria-label', text);  // the round prints its first question itself
  } else {
    const title = document.createElement('div');
    title.className = 'ask-user-question';
    title.id = `qcard-t-${card.id || Math.floor(Math.random() * 1e9)}`;
    title.innerHTML = _html(text);
    el.setAttribute('aria-labelledby', title.id);
    el.appendChild(title);
  }
  if ((card.status || 'open') === 'open') {
    _openBody(el, card, opts);
  } else {
    el.classList.add('ask-user-answered');
    _settledBody(el, card);
  }
  el._question = card;
  return el;
}

const _key = (c) => `${c.id}:${c.status}:${visibleQuestions(c).map(q => q.id).join(',')}:${c.read_at || ''}`;

/** A new card element. opts: surface (chat | overview | strip | needs | review), onSettled(card), toast(text),
 * onGone(card) (needs: a stale card left),
 * onOpen(path, kind), inChatSend(text, card) (false = post instead), legacySend(text) (a card with no id). */
export function renderQuestionCard(card, opts = {}) {
  const el = document.createElement('div');
  el._qopts = opts;
  return _fill(el, card || {}, opts);
}

/** Redraw `el` for `card` when it changed (status, questions); an unchanged open card keeps what is typed. */
export function updateQuestionCard(el, card, opts) {
  if (!el || !card) return el;
  const o = opts || el._qopts || {};
  if (el.dataset.qkey === _key(card)) { el._question = card; return el; }
  const keepAttached = el.classList.contains('ask-user-card-attached');
  el.replaceChildren();
  el._qopts = o;
  _fill(el, card, o);
  if (keepAttached) el.classList.add('ask-user-card-attached');
  return el;
}

/** Cards in `root` by id: new ones added (in order), changed ones redrawn, gone ones removed. Returns count.
 * opts.keep: a Map the caller holds (surface-wide, the caller prunes it), so a rebuilt `root` reuses the same
 * elements (typed text stays). */
export function mountQuestionCards(root, cards, opts = {}) {
  if (!root) return 0;
  const list = (cards || []).filter(c => c && c.id);
  const have = new Map([...root.querySelectorAll(':scope > .qcard')].map(n => [n.dataset.questionId, n]));
  if (opts.keep) {
    for (const c of list) if (!have.has(c.id) && opts.keep.has(c.id)) have.set(c.id, opts.keep.get(c.id));
  }
  const want = new Set(list.map(c => c.id));
  for (const [id, n] of have) if (!want.has(id)) n.remove();
  let prev = null;
  for (const c of list) {
    let n = have.get(c.id);
    if (n) updateQuestionCard(n, c, opts);
    else n = renderQuestionCard(c, opts);
    opts.keep?.set(c.id, n);
    const at = prev ? prev.nextSibling : root.firstChild;
    if (n !== at) root.insertBefore(n, at);
    prev = n;
  }
  return list.length;
}

/** Leave `root` alone: an answer is being typed in one of its cards. */
export function holdQuestions(root) {
  const a = document.activeElement;
  return !!(root && a && root.contains(a) && a.closest('.qcard') && a.matches?.('textarea, input, select'));
}

/** Answer text of a card's own form (lines + fence), for the chat's composer path. */
export function answerTextFor(card, answers) {
  return formatAskAnswers(visibleQuestions(card), answers || {});
}

export async function fetchQuestions(query) {
  const data = await apiJson(API, { query, fallback: 'Questions not loaded' });
  return Array.isArray(data?.questions) ? data.questions : [];
}

export default { renderQuestionCard, updateQuestionCard, mountQuestionCards, holdQuestions, fetchQuestions, openAbout, visibleQuestions };
