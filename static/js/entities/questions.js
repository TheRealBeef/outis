// Entity question card (src/entities/questions.py): the extractor was unsure and asks. Answering never starts a
// chat. Used by Needs you, the dashboard card and Entities > Questions. Answer queue (src/items/answer_queue.py):
// an answer shows "Sent" at once and the card leaves; what it did is on Needs you > Answered (notify/answered.js).
// Homework's proposal (PAYLOAD): Yes / No / Edit. Server text: textContent only.

import { kindSpec, loadKinds } from './api.js';
import { apiJson } from '../ui/boot/http.js';
import { el } from '../ui/widgets/dom.js';
import { registerQuestionCard, itemInfo } from '../ui/widgets/itemTalk.js';
import { later as laterDecision, isStale, closeStale } from '../notify/decisionRow.js';
import { trackWork } from '../ui/widgets/statusChip.js';

const API = `${window.location.origin}/api/entities/questions`;
const ANSWERS = `${window.location.origin}/api/items/answers`;
export const ANSWER_CHARS = 4000;
const SENT_MS = 900;

function _base(q) {
  const api = String(q?.api || '');
  return /^\/api\/[a-z/]+$/.test(api) ? `${window.location.origin}${api}` : API;
}

function _post(path, body, base = API) {
  return apiJson(`${base}/${path}`, { method: 'POST', body: body || {}, fallback: 'Could not save' });
}

export const list = () => apiJson(API, { fallback: 'Could not load the questions' }).then(d => d.questions || []);
export const answer = (id, body, base) => _post(`${encodeURIComponent(id)}/answer`, body, base);
export const skip = (id, base) => _post(`${encodeURIComponent(id)}/skip`, undefined, base);
const unskip = (id, base) => _post(`${encodeURIComponent(id)}/unskip`, undefined, base);
export const later = (id, base) => laterDecision(base === API ? 'entity_questions' : 'item_questions',
  `${base === API ? 'eq-' : 'iq-'}${id}`);

const _WORDS = { same: 'Same', different: 'Different', skip: 'Skip' };

function _ui() { return window.uiModule; }

function _changed() {
  try { window.dispatchEvent(new CustomEvent('outis:entities-changed')); } catch (_) {}
  try { window.dispatchEvent(new CustomEvent('outis:needs-you-refresh')); } catch (_) {}
}

function _show(v) {
  if (Array.isArray(v)) return v.map(x => (x && typeof x === 'object') ? (x.replace ?? '') : String(x)).join(', ');
  if (v === true) return 'yes';
  return v == null ? '' : String(v);
}

export function doneText(out) {
  const status = out?.question?.status;
  if (status === 'skipped' || status === 'dismissed') return 'Skipped';
  const changes = out?.exchange?.changes || [];
  if (changes.length) return `Updated: ${changes.map(c => [c.label || c.field, _show(c.new)].filter(Boolean).join(': ')).join('; ')}`.slice(0, 200);
  const ents = out?.entities || [];
  return ents.length ? `Saved ${ents.map(e => e.name).join(', ')}` : 'Answered';
}

function _answersChanged() {
  try { window.dispatchEvent(new CustomEvent('outis:answers-changed')); } catch (_) {}
}

function _done(out) {
  const a = out?.answer;
  if (!a?.id || out.status !== 'applied') return;
  _ui()?.undoToastFor?.(a.changes?.[0]?.label ? `Saved: ${a.changes.map(c => c.label).join('; ')}`.slice(0, 200) : 'Saved',
    a.can_undo ? async () => {
      try {
        await apiJson(`${ANSWERS}/${encodeURIComponent(a.id)}/undo`, { method: 'POST', body: {}, fallback: 'Could not undo' });
        _ui()?.showToast?.('Undone');
        _changed();
        _answersChanged();
      } catch (e) { _ui()?.showToast?.(e.message || 'Could not undo', { kind: 'error' }); }
    } : null);
}

function _skipped(q, base) {
  _ui()?.undoToastFor?.('Question skipped', async () => {
    try { await unskip(q.id, base); _changed(); } catch (e) { _ui()?.showToast?.(e.message || 'Could not undo', { kind: 'error' }); }
  });
}

/** Card for one pending question `q` (public form: id, question, name, options, quote, source, link, count).
 * opts.compact: smaller (dashboard); opts.onOpen(link): source link; opts.onDone(out): after any action.  other
 * askers (Tell / Ask, ui/widgets/itemTalk.js) pass opts.answer(body) / opts.skip() and opts.later === false;
 * their answers skip the entity toast and change events; opts.skipLabel / opts.skipTitle name their Skip.
 * Every answer, skip or Decide later sends a bubbling `question:sent` from the card first. */
export function questionCard(q, opts = {}) {
  const own = typeof opts.answer === 'function';
  const base = _base(q);
  const doAnswer = own ? opts.answer : (body) => answer(q.id, body, base);
  const doSkip = own ? (opts.skip || (async () => ({}))) : () => skip(q.id, base);
  const done = own ? () => {} : _done;
  const card = el('div', `entity-q${opts.compact ? ' entity-q-compact' : ''}`);
  card.dataset.questionId = q.id;
  card.appendChild(el('div', 'entity-q-text', q.question || 'Who is this?'));
  const ctx = el('div', 'entity-q-context');
  if (q.asked) ctx.appendChild(el('span', 'entity-q-meta', `About: ${q.asked}`));
  if (q.quote) ctx.appendChild(el('span', 'entity-q-quote', `“${q.quote}”`));
  const named = q.name && String(q.source || '').endsWith(q.name);
  const meta = [named ? '' : q.name, q.count > 1 ? `${q.count} sources` : ''].filter(Boolean).join(' · ');
  if (meta) ctx.appendChild(el('span', 'entity-q-meta', meta));
  if (q.source) {
    if (q.link && opts.onOpen) {
      const a = el('button', 'entity-q-source', q.source);
      a.type = 'button';
      a.title = 'Open where it came from';
      a.addEventListener('click', (e) => { e.stopPropagation(); opts.onOpen(q.link); });
      ctx.appendChild(a);
    } else ctx.appendChild(el('span', 'entity-q-meta', q.source));
  }
  card.appendChild(ctx);
  const info = itemInfo(q.info, { onOpenChat: opts.onOpenChat || null });
  if (info) card.appendChild(info);
  const err = el('div', 'entity-q-error');
  err.setAttribute('role', 'alert');
  err.hidden = true;
  const busy = (on) => card.querySelectorAll('button, input, textarea').forEach(b => { b.disabled = on; });
  const workSlot = el('div', 'entity-q-work');
  const run = async (fn, { leave = false, work = false, sent = false } = {}) => {
    card.dispatchEvent(new CustomEvent('question:sent', { bubbles: true }));
    if (sent && !own) return send(fn);
    err.hidden = true;
    busy(true);
    card.classList.add('entity-q-busy');
    const stopWork = work && q.work_key ? trackWork(card, { key: q.work_key, slot: workSlot }) : null;
    try {
      const out = await fn();
      if (!leave && !own && out?.question?.status === 'pending' && out.question.followup) {
        const next = questionCard(out.question, opts);
        card.replaceWith(next);
        next.querySelector('.entity-q-input')?.focus();
        return null;
      }
      card.classList.add('entity-q-answered');
      if (!own) _changed();
      opts.onDone?.(out);
      return out;
    } catch (e) {
      if (isStale(e)) { closeStale(card, e.message, { onClosed: () => { if (!own) _changed(); } }); return null; }
      err.textContent = e.message || 'Could not save';
      err.hidden = false;
      busy(false);
    } finally { card.classList.remove('entity-q-busy'); stopWork?.(); }
    return null;
  };
  // Answer queue: "Sent" at once (optimistic), the card leaves; a refusal brings it back with why
  const sentLine = el('div', 'entity-q-sent-line', 'Sent');
  sentLine.setAttribute('role', 'status');
  sentLine.hidden = true;
  const send = async (fn) => {
    err.hidden = true;
    sentLine.hidden = false;
    card.classList.add('entity-q-sent');
    busy(true);
    try {
      const out = await fn();
      setTimeout(() => {
        card.classList.add('entity-q-answered');
        _changed();
        _answersChanged();
        opts.onDone?.(out);
      }, SENT_MS);
      return out;
    } catch (e) {
      sentLine.hidden = true;
      card.classList.remove('entity-q-sent');
      if (isStale(e)) { closeStale(card, e.message, { onClosed: () => _changed() }); return null; }
      err.textContent = e.message || 'Could not send';
      err.hidden = false;
      busy(false);
      return null;
    }
  };
  const prop = !own && q.proposal && typeof q.proposal === 'object' ? q.proposal : null;
  let input = null;
  if (prop) {
    const box = el('div', 'entity-q-proposal');
    if (prop.answer) box.appendChild(el('div', 'entity-q-proposal-answer', String(prop.answer)));
    const ev = (Array.isArray(prop.evidence) ? prop.evidence : []).filter(x => x && (x.label || x.quote));
    if (ev.length) {
      const list = el('ul', 'entity-q-evidence');
      for (const x of ev) {
        const li = el('li');
        if (x.link && opts.onOpen) {
          const a = el('button', 'entity-q-source', String(x.label || 'Source'));
          a.type = 'button';
          a.title = 'Open it';
          a.addEventListener('click', (e) => { e.stopPropagation(); opts.onOpen(x.link); });
          li.appendChild(a);
        } else if (x.label) li.appendChild(el('span', null, String(x.label)));
        if (x.quote) li.appendChild(el('span', 'entity-q-quote', `“${x.quote}”`));
        list.appendChild(li);
      }
      box.appendChild(list);
    }
    card.appendChild(box);
    const row = el('div', 'entity-q-options');
    const yes = el('button', 'memory-toolbar-btn project-primary entity-q-option', 'Yes');
    yes.type = 'button';
    yes.addEventListener('click', (e) => { e.stopPropagation(); run(() => doAnswer({ option: prop.choice || 'Yes' }), { sent: true }).then(out => out && done(out)); });
    const no = el('button', 'memory-toolbar-btn entity-q-option', 'No');
    no.type = 'button';
    no.addEventListener('click', (e) => { e.stopPropagation(); run(() => doAnswer({ option: 'No' }), { sent: true }).then(out => out && done(out)); });
    const edit = el('button', 'memory-toolbar-btn entity-q-option', 'Edit');
    edit.type = 'button';
    edit.title = 'Say it in your own words';
    edit.addEventListener('click', (e) => { e.stopPropagation(); input?.focus(); });
    row.append(yes, no, edit);
    card.appendChild(row);
  }
  const options = prop ? [] : (q.options || []).filter(o => String(o).toLowerCase() !== 'skip');
  if (options.length) {
    const row = el('div', 'entity-q-options');
    const word = (o) => _WORDS[String(o).toLowerCase()] || kindSpec(String(o).toLowerCase())?.one || o;
    for (const o of options) {
      const b = el('button', 'memory-toolbar-btn entity-q-option', word(o));
      b.type = 'button';
      if (!kindSpec(String(o).toLowerCase())) loadKinds().then(() => { b.textContent = String(word(o)); }).catch(() => {});
      b.addEventListener('click', (e) => { e.stopPropagation(); run(() => doAnswer({ option: o }), { work: true, sent: true }).then(out => out && done(out)); });
      row.appendChild(b);
    }
    card.appendChild(row);
  }
  const form = el('form', 'entity-q-form');
  // A longer answer with line breaks (Enter sends, Shift+Enter = new line)
  input = el('textarea', 'styled-prompt-input entity-q-input');
  input.rows = 1;
  input.maxLength = ANSWER_CHARS;
  input.placeholder = prop ? 'Or say it in your words' : options.length ? 'Or say it in your words' : 'Your answer';
  input.setAttribute('aria-label', `Answer: ${q.question || ''}`);
  const grow = () => { input.style.height = 'auto'; input.style.height = `${input.scrollHeight}px`; };
  input.addEventListener('input', grow);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
  });
  const sendBtn = el('button', 'memory-toolbar-btn project-primary', 'Answer');
  sendBtn.type = 'submit';
  form.append(input, sendBtn);
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    e.stopPropagation();
    const text = input.value.trim();
    if (!text) { input.focus(); return; }
    run(() => doAnswer({ text }), { work: true, sent: true }).then(out => out && done(out));
  });
  card.appendChild(form);
  const tail = el('div', 'entity-q-tail');
  const sk = el('button', 'memory-toolbar-btn', opts.skipLabel || 'Skip');
  sk.type = 'button';
  sk.title = opts.skipTitle || (own || q.api ? 'Leave it as it is' : "Don't make an entity");
  sk.addEventListener('click', (e) => { e.stopPropagation(); run(() => doSkip()).then((out) => { if (out?.question?.can_undo) _skipped(q, base); }); });
  const lt = el('button', 'memory-toolbar-btn', 'Decide later');
  lt.type = 'button';
  const home = q.api ? { memory: 'Memory > Questions', wiki: 'Library > Open items' }[q.item?.type] : 'Entities > Questions';
  lt.title = `Off Needs you for a few days${home ? `; stays in ${home}` : ''}`;
  // Decide later leaves like Skip; never redrawn as an asked-back card.
  lt.addEventListener('click', (e) => { e.stopPropagation(); run(() => later(q.id, base), { leave: true }); });
  tail.append(sk);
  // "Not sure" on yes/no item questions: never asked again, the item stays unconfirmed entity questions: "Not
  // sure" is an answer option the server maps itself (PAYLOAD)
  const doUnsure = own ? opts.unsure : (q.unsure && q.api ? () => _post(`${encodeURIComponent(q.id)}/unsure`, undefined, base)
    : q.unsure ? () => answer(q.id, { option: 'Not sure' }, base) : null);
  if (q.unsure && typeof doUnsure === 'function') {
    const ns = el('button', 'memory-toolbar-btn entity-q-unsure', 'Not sure');
    ns.type = 'button';
    ns.title = "Stop asking about this; it stays unconfirmed";
    ns.addEventListener('click', (e) => { e.stopPropagation(); run(() => doUnsure(), { leave: true }); });
    tail.append(ns);
  }
  if (opts.later !== false) tail.append(lt);
  card.appendChild(tail);
  card.appendChild(workSlot);
  card.appendChild(sentLine);
  card.appendChild(err);
  return card;
}

/** homework's one card per subject (Needs-you item with `questions`, PAYLOAD `group`): a head line ("Ann Becker:
 * 3 things to check") and each question's card under it, answered one by one. */
export function questionGroup(item, opts = {}) {
  const box = el('div', 'entity-q-group');
  box.dataset.groupId = String(item?.id || '');
  box.appendChild(el('div', 'entity-q-group-head', String(item?.title || '')));
  if (item?.detail) box.appendChild(el('div', 'entity-q-meta', String(item.detail)));
  for (const q of item?.questions || []) box.appendChild(questionCard(q, { ...opts, compact: true }));
  return box;
}

registerQuestionCard(questionCard);

export default { questionCard, questionGroup, list, answer, skip, later, doneText };
