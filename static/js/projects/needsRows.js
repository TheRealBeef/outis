// Project page, Needs you: one row per item, answered in place; at most one row is open (full question card, plan steps).
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { esc } from '../ui/widgets/escape.js';
import { callBody } from '../ui/widgets/callBody.js';
import { apiJson } from '../ui/boot/http.js';
import { itemEls, openItem } from '../notify/needsYou.js';
import { later, wake, dismiss, restore, isStale, closeStale, backLabel, DECIDE_LATER_LABEL } from '../notify/decisionRow.js';
import { renderQuestionCard, updateQuestionCard, visibleQuestions } from '../questions/card.js';
import { stepDiff } from '../plans/change.js';
import { icon } from '../ui/widgets/icons.js';
import { holdRedraw } from './questions.js';
import { moreBtn, menuAt } from './logBits.js';
import { toolBtn, answerPlanChange, fail } from './pageData.js';

const SHOWN = 5;
const SENT_MS = 2500;
const QUICK_OPTIONS = 4, QUICK_CHARS = 24;
const N = { list: null, ctx: null, data: null, drawn: '', open: '', focus: '', all: false, cards: new Map(), sent: 0 };

/** `ctx`: {pid, writable, openChat(sid), changed()}. */
export function mountNeedsRows(list, ctx) {
  if (N.ctx?.pid !== ctx.pid) Object.assign(N, { open: '', all: false, cards: new Map() });
  clearTimeout(N.sent);
  Object.assign(N, { list, ctx, data: null, drawn: '', focus: '', sent: 0 });
  list.addEventListener('click', _onClick);
}

const _rows = (d) => d.needs.filter(s => s.key !== 'project_pulls').flatMap(s => s.items.map(it => ({ s, it, key: `${s.key}:${it.id}` })));
export const needsCount = (d) => _rows(d).length;
/** A row still shows what was just sent. */
export const needsHeld = () => !!N.sent;
const _find = (el) => { const key = el.closest('[data-key]')?.dataset.key; return _rows(N.data).find(r => r.key === key); };

/** `now`: redraw although a press or a field is inside the list. */
export function drawNeedsRows(d, now = false) {
  if (d) N.data = d;
  const { list } = N;
  if (!N.data || N.sent || (!now && holdRedraw(list))) return;
  const rows = _rows(N.data);
  if (N.open && !rows.some(r => r.key === N.open)) N.open = '';
  for (const id of [...N.cards.keys()]) if (!rows.some(r => r.it.question?.id === id)) N.cards.delete(id);
  const drawn = JSON.stringify([N.data.needs, N.data.plans.map(p => p.change), N.open, N.all]);
  if (drawn === N.drawn) return;
  N.drawn = drawn;
  const at = list.contains(document.activeElement) ? document.activeElement : null;
  const was = at && { key: at.closest('[data-key]')?.dataset.key, go: at.dataset.go };
  const some = N.all || rows.length <= SHOWN + 1 ? rows : rows.filter((r, i) => i < SHOWN || r.key === N.open);
  list.replaceChildren(...some.flatMap(_els));
  if (rows.length > SHOWN + 1) list.insertAdjacentHTML('beforeend', `<div class="project-line"><button type="button" class="project-box-link" data-go="need-all">${N.all ? 'Show fewer' : `${rows.length - some.length} more`}</button></div>`);
  if (N.focus) { list.querySelector(N.focus)?.focus({ preventScroll: true }); N.focus = ''; }
  else if (was?.go) list.querySelector(`${was.key ? `[data-key="${CSS.escape(was.key)}"] ` : ''}[data-go="${was.go}"]`)?.focus({ preventScroll: true });
}

function _els(r) {
  const { s, it } = r;
  if (it.call?.tool) return [_callEl(r)];
  if (s.key === 'questions' && it.question?.id) return [_questionEl(r)];
  if (s.key === 'plan_changes') return [_changeEl(r)];
  if (s.key === 'paused_work') return [_pausedEl(r)];
  if (it.question || it.questions || it.answer || it.control || it.mcp_held || it.appliable || it.lines?.length) return itemEls({ ...s, items: [it] }, 'project');
  return [_row(r, { words: it.detail, btns: toolBtn('need-open', 'Open') })];
}

function _row(r, { title = r.it.title, words = '', btns = '', body = null }) {
  const el = document.createElement('div');
  el.className = 'project-need';
  el.dataset.key = r.key;
  el.dataset.decisionRow = '';
  el.innerHTML = `<div class="project-line"><div class="project-line-main"><b>${esc(title)}</b>${words ? ` <span class="project-muted">${esc(words)}</span>` : ''}</div>
    <span class="project-line-btns">${btns}${_menu(r).length ? moreBtn('need', 'data-go="need-menu"', 'More') : ''}</span></div>`;
  if (body) el.appendChild(body);
  return el;
}

const _where = (it) => (it.question && !it.question.asker_label && it.question.scope !== 'project' && it.detail ? `asked in "${it.detail}"` : it.detail || '');

/** The one question of a card that a click can answer: few, short options and nothing to read first. */
function _quick(card) {
  const qs = visibleQuestions(card);
  const q = qs[0];
  if (qs.length !== 1 || q.excerpt || q.about) return null;
  const options = q.kind === 'yes_no' ? [{ label: 'Yes' }, { label: 'No' }] : q.kind === 'single' ? q.options || [] : [];
  return options.length && options.length <= QUICK_OPTIONS && options.every(o => o.label.length <= QUICK_CHARS) ? { q, options } : null;
}

function _questionEl(r) {
  const card = r.it.question, open = N.open === r.key, quick = _quick(card);
  const n = visibleQuestions(card).length;
  const title = quick ? quick.q.question : card.title;
  const btns = open ? toolBtn('need-open-row', 'Close') : quick
    ? quick.options.map((o, i) => `<button type="button" class="memory-toolbar-btn" data-go="need-pick" data-n="${i}"${o.description ? ` title="${esc(o.description)}"` : ''}><span>${esc(o.label)}</span></button>`).join('') + (quick.q.kind === 'single' ? toolBtn('need-open-row', 'Other…', 'data-other="1"') : '')
    : toolBtn('need-open-row', 'Answer');
  return _row(r, { title, words: [_where(r.it), n > 1 ? `${n} questions` : ''].filter(Boolean).join(' · '), btns, body: open ? _card(r, title) : null });
}

function _card(r, title) {
  const card = r.it.question;
  const opts = { surface: 'needs', toast: (t) => uiModule.showToast(t), onSettled: () => _settled(), onGone: () => { N.open = ''; N.ctx.changed(); } };
  const have = N.cards.get(card.id);
  const el = have ? updateQuestionCard(have, card, opts) : renderQuestionCard(card, opts);
  N.cards.set(card.id, el);
  el.classList.toggle('is-named', String(card.title).trim() === String(title).trim());
  return el;
}

function _changeEl(r) {
  const plan = N.data.plans.find(p => p.change?.id === r.it.id);
  if (!plan) return _row(r, { words: r.it.detail, btns: toolBtn('need-open', 'Open') });
  const open = N.open === r.key;
  const count = (ops, word) => { const n = plan.change.diff.filter(x => ops.includes(x.op)).length; return n ? `${n} ${word}` : ''; };
  const what = [count(['added'], 'added'), count(['removed'], 'removed'), count(['reworded'], 'reworded'), count(['moved'], 'moved')].filter(Boolean).join(', ');
  return _row(r, { words: [`chat "${plan.chat}"`, what && `steps: ${what}`].filter(Boolean).join(' · '), body: open ? stepDiff(plan.change.diff) : null,
    btns: toolBtn('need-open-row', open ? 'Hide' : 'Show') + (N.ctx.writable ? toolBtn('need-change', 'Reject', 'data-how="reject"') + toolBtn('need-change', 'Approve', 'data-how="approve"', true) : '') });
}

/** A held tool call, shown whole. */
function _callEl(r) {
  const { it } = r;
  return _row(r, { words: it.detail, body: it.call.content ? callBody(it.call) : null,
    btns: `${it.link ? toolBtn('need-open', 'Open') : ''}${toolBtn('need-decide', 'Deny', 'data-how="deny"')}${toolBtn('need-decide', 'Allow this time', 'data-how="approve_task"', true)}` });
}

/** A chat or helper that a review paused. */
function _pausedEl(r) {
  const { it } = r, sid = it.scope?.session_id || '';
  return _row(r, { words: it.detail, btns: toolBtn('need-open', 'Open')
    + (N.ctx.writable ? toolBtn('continue', 'Continue', it.id === sid ? `data-sid="${esc(sid)}"` : `data-helper="${esc(it.id)}"`, true) : '') });
}

// ── actions ───────────────────────────────────────────────────

function _menu({ s, it }) {
  const small = (name) => icon(name, { size: 13 });
  const card = s.key === 'questions' ? it.question : null;
  const sid = it.scope?.session_id;
  const items = [];
  if (card && _quick(card)) items.push({ label: 'Answer with details…', icon: small('square-pen'), act: 'details' });
  if ((card || s.key === 'plan_changes') && sid) items.push({ label: 'Open its chat', icon: small('message-square'), act: 'chat' });
  if (it.snooze !== false && it.id != null) items.push({ label: DECIDE_LATER_LABEL, icon: small('alarm-clock'), act: 'later' });
  if (card || it.dismissable) items.push({ label: card ? 'Skip' : 'Dismiss', icon: small('x'), act: 'dismiss' });
  return items;
}

function _busy(row, on = true) { row.querySelectorAll('.project-line-btns button').forEach(b => { b.disabled = on; }); }

/** Run `fn` for the row; an item that went meanwhile says so and leaves. */
async function _act(row, fn, text) {
  _busy(row);
  try { return await fn(); } catch (e) {
    if (isStale(e)) closeStale(row, e.message);
    else { _busy(row, false); fail(e, text); }
    return null;
  }
}

/** The row keeps its last words a moment; nothing is redrawn under them. */
function _settled(row, words) {
  if (row) row.querySelector('.project-line-btns').innerHTML = `<span class="project-muted" role="status">${esc(words)}</span>`;
  clearTimeout(N.sent);
  const { list } = N;
  N.sent = setTimeout(() => { if (N.list !== list) return; N.sent = 0; N.open = ''; N.drawn = ''; N.ctx.changed(); }, SENT_MS);
}

async function _pick(row, r, n) {
  const { q, options } = _quick(r.it.question);
  const value = options[n].label;
  const next = await _act(row, () => apiJson(`/api/questions/${encodeURIComponent(r.it.id)}/answer`, { body: { answers: { [q.id]: { value, note: '' } }, via: 'needs' }, fallback: 'Not sent' }), 'Not sent');
  if (!next) return;
  _settled(row, `Sent: ${value}`);
  document.dispatchEvent(new CustomEvent('outis:question-settled', { detail: next }));
}

async function _dismiss(row, { s, it }) {
  if (s.key === 'questions') {
    const skip = !!(it.question.scoping && it.question.asker === 'agent');
    const next = await _act(row, () => apiJson(`/api/questions/${encodeURIComponent(it.id)}/dismiss`, { body: skip ? { skip: true, via: 'needs' } : { via: 'needs' }, fallback: 'Not skipped' }), 'Not skipped');
    if (!next) return;
    _settled(row, 'Skipped');
    document.dispatchEvent(new CustomEvent('outis:question-settled', { detail: next }));
    return;
  }
  const out = await _act(row, () => dismiss(s.key, it.id), 'Not dismissed');
  if (!out) return;
  N.ctx.changed();
  if (it.restorable && out.restorable !== false) uiModule.undoToastFor('Dismissed', () => restore(s.key, it.id).then(N.ctx.changed).catch(e => fail(e, 'Not undone')));
  else uiModule.showToast('Dismissed');
}

async function _later(row, { s, it }) {
  const out = await _act(row, () => later(s.key, it.id), 'Not put off');
  if (!out) return;
  N.ctx.changed();
  uiModule.undoToastFor(`Back ${backLabel(out.until)}`, () => wake(s.key, it.id).then(N.ctx.changed).catch(e => fail(e, 'Not undone')));
}

function _toggle(key, focus = '') {
  N.open = N.open === key ? '' : key;
  N.focus = N.open ? focus : '';
  drawNeedsRows(null, true);
}

async function _onClick(e) {
  const b = e.target.closest('[data-go]');
  const go = b?.dataset.go || '';
  if (!go.startsWith('need-')) return;
  if (go === 'need-all') { N.all = !N.all; drawNeedsRows(null, true); return; }
  const r = _find(b), row = b.closest('.project-need');
  if (!r) return;
  const { how, n, other } = b.dataset;
  const at = `[data-key="${CSS.escape(r.key)}"]`;
  if (go === 'need-open') openItem(r.it.link, r.s.key);
  else if (go === 'need-open-row') _toggle(r.key, other ? `${at} .ask-form-other-input` : `${at} [data-go="need-open-row"]`);
  else if (go === 'need-pick') _pick(row, r, Number(n));
  else if (go === 'need-change') {
    const plan = N.data.plans.find(p => p.change?.id === r.it.id);
    const out = await _act(row, () => answerPlanChange(plan, how), 'Not answered');
    if (out) _settled(row, how === 'approve' ? 'Approved' : 'Rejected');
  } else if (go === 'need-decide') {
    const { helper } = r.it.call;
    const out = await _act(row, () => apiJson(helper ? `/api/autonomy/helpers/${encodeURIComponent(helper)}/approval` : `/api/approvals/${encodeURIComponent(r.it.id)}/decide`, { method: 'POST', body: { decision: how }, fallback: 'Not answered' }), 'Not answered');
    if (out) _settled(row, how === 'deny' ? 'Denied' : 'Allowed this time');
  } else if (go === 'need-menu') {
    const run = { details: () => _toggle(r.key), chat: () => N.ctx.openChat(r.it.scope.session_id), later: () => _later(row, r), dismiss: () => _dismiss(row, r) };
    menuAt(b, _menu(r).map(({ act, ...m }) => ({ ...m, action: run[act] })));
  }
}
