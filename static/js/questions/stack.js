import { renderQuestionCard, updateQuestionCard, openAbout } from './card.js';
import { getState, refresh as refreshNeeds, openItem } from '../notify/needsYou.js';
import { questionCard } from '../entities/questions.js';
import { laterButton } from '../notify/decisionRow.js';
import { layer as floatLayer } from '../ui/window/floatStack.js';
import { watch as liveWatch } from '../ui/live.js';
import { icon } from '../ui/widgets/icons.js';
import Storage from '../ui/boot/storage.js';
import { isPhone } from '../ui/boot/viewport.js';

const SOURCE = 'questions';
const KNOWLEDGE = ['entity_questions', 'item_questions'];
const MIN_KEY = 'outis-question-stack-min-v1';
const SETTLED_SHOW_MS = 2500;
const REDRAW_MS = 120;
const TYPING_RETRY_MS = 1000;
const RECHECK_MS = 2000;

let _el = null;
let _current = '';
const _cards = new Map();
const _gone = new Set();
let _timer = null;
let _started = false;
let _sig = '';
let _askedOnly = false;
let _knowledgeOpen = false;

const _min = () => (_askedOnly ? !_knowledgeOpen : Storage.getBool(MIN_KEY, isPhone()));

/** The same card drawn elsewhere on screen (not folded away; the Inbox hides the whole stack by itself). */
function _onScreen(id) {
  const sel = `[data-question-id="${CSS.escape(id)}"]`;
  return [...document.querySelectorAll(`.qcard${sel}, .entity-q${sel}`)]
    .some(n => !(_el && _el.contains(n)) && !n.closest('#needs-you-pop') && n.getClientRects().length > 0);
}

/** Where it was asked, from Needs you's "asker · where" (the card's own line names the asker). */
function _where(it) {
  const asker = it.question?.asker_label || '';
  return [...new Set(String(it.detail || '').split(' · '))].filter(p => p && p !== asker).join(' · ');
}

/** Needs you's question items still to show here. */
export function stackItems() {
  const sources = getState()?.sources || [];
  const of = (key) => sources.find(s => s.key === key)?.items || [];
  const items = of(SOURCE).filter(it => it?.question?.id && it.question.status === 'open');
  for (const key of KNOWLEDGE) {
    for (const it of of(key)) for (const q of it.questions || [it.question]) if (q?.id) items.push({ ...it, question: q, knowledge: key });
  }
  const listed = new Set(items.map(it => it.question.id));
  for (const id of [..._gone]) if (!listed.has(id)) _gone.delete(id);
  return items.filter(it => !_gone.has(it.question.id) && !_onScreen(it.question.id));
}

function _typing() {
  const a = document.activeElement;
  return !!(_el && a && _el.contains(a) && a.matches?.('textarea, input, select'));
}

function _soon(ms = REDRAW_MS) {
  clearTimeout(_timer);
  _timer = setTimeout(render, ms);
}

function _host() {
  if (_el?.isConnected) return _el;
  _el = document.createElement('section');
  _el.className = 'nb-run-popup qstack';
  _el.setAttribute('role', 'region');
  _el.setAttribute('aria-label', 'Questions for you');
  _el.innerHTML = `<div class="nb-run-popup-head qstack-head">
      <button type="button" class="qstack-toggle" aria-expanded="true">
        <span class="qstack-icon" aria-hidden="true">${icon('circle-help', { size: 14 })}</span>
        <strong class="nb-run-popup-title qstack-title">Questions for you</strong>
        <span class="needs-you-badge qstack-count"></span>
      </button>
      <button type="button" class="doc-action-icon-btn qstack-min" title="Minimise" aria-label="Minimise">${icon('chevron-down', { size: 12 })}</button>
    </div>
    <div class="qstack-body">
      <div class="qstack-current"></div>
      <div class="qstack-rest" role="list" aria-label="More questions"></div>
    </div>`;
  _el.querySelector('.qstack-toggle').addEventListener('click', () => setMinimised(!_min()));
  _el.querySelector('.qstack-min').addEventListener('click', () => setMinimised(true));
  return _el;
}

/** Minimise to the pill (true) or open the stack (false); remembered per browser. */
export function setMinimised(on) {
  if (_askedOnly) _knowledgeOpen = !on; else Storage.setBool(MIN_KEY, !!on);
  render();
}

function _settled(id, card, box) {
  if (!card || card.status === 'open') return;
  _gone.add(id);
  setTimeout(() => {
    box?.remove();
    _cards.delete(id);
    if (_current === id) _current = '';
    render();
  }, SETTLED_SHOW_MS);
  try { window.dispatchEvent(new CustomEvent('outis:needs-you-refresh')); } catch (_) { /* no window */ }
}

function _leave(id) {
  _gone.add(id);
  _cards.get(id)?.remove();
  _cards.delete(id);
  if (_current === id) _current = '';
  render();
}

/** A knowledge question's box: the same card as in Needs you and the window it is about. */
function _knowledgeBox(it) {
  const q = it.question;
  const sig = `${q.question}|${q.updated_at || ''}`;
  let box = _cards.get(q.id);
  if (box?.dataset.sig === sig) return box;
  box = document.createElement('div');
  box.className = 'qstack-item';
  box.dataset.questionId = q.id;
  box.dataset.sig = sig;
  box.appendChild(questionCard(q, { onOpen: (link) => { openItem(link, it.knowledge); _soon(400); }, onDone: () => _leave(q.id) }));
  _cards.set(q.id, box);
  return box;
}

/** The open card's box: where line, the card, foot (Open it, Decide later). */
function _box(it) {
  if (it.knowledge) return _knowledgeBox(it);
  const c = it.question;
  let box = _cards.get(c.id);
  if (box) {
    updateQuestionCard(box.querySelector('.qcard'), c);
    const w = box.querySelector('.qstack-where');
    w.textContent = _where(it);
    w.hidden = !w.textContent;
    return box;
  }
  box = document.createElement('div');
  box.className = 'qstack-item';
  box.dataset.questionId = c.id;
  const where = document.createElement('div');
  where.className = 'needs-you-item-detail qstack-where';
  where.textContent = _where(it);
  where.hidden = !where.textContent;
  box.appendChild(where);
  const card = renderQuestionCard(c, {
    surface: 'stack',
    toast: (t) => { try { window.uiModule?.showToast?.(t); } catch (_) { /* no toast host */ } },
    onOpen: (path, kind) => openAbout(path, kind),
    onSettled: (next) => _settled(c.id, next, box),
    onGone: () => _leave(c.id),
  });
  box.appendChild(card);
  const foot = document.createElement('div');
  foot.className = 'needs-you-card-foot qstack-foot';
  if (it.link) {
    const open = document.createElement('button');
    open.type = 'button';
    open.className = 'project-strip-link qstack-open';
    open.textContent = it.link.kind === 'project' ? 'Open the project' : it.link.kind === 'vault_page' ? 'Open the page' : 'Open the chat';
    open.addEventListener('click', () => { openItem(it.link, SOURCE); _soon(400); });
    foot.appendChild(open);
  }
  if (it.snooze !== false) {
    foot.appendChild(laterButton({ source: SOURCE, id: it.id, title: it.title || c.title || '', rowSel: '.qstack-item',
      onLeave: () => _leave(c.id) }));
  }
  box.appendChild(foot);
  _cards.set(c.id, box);
  return box;
}

function _row(it) {
  const c = it.question;
  const row = document.createElement('button');
  row.type = 'button';
  row.className = 'qstack-row';
  row.setAttribute('role', 'listitem');
  row.dataset.questionId = c.id;
  const n = (c.questions || []).filter(q => q && !q.closed).length;
  row.innerHTML = '<span class="qstack-row-title"></span><span class="needs-you-item-detail qstack-row-detail"></span>';
  row.querySelector('.qstack-row-title').textContent = it.knowledge ? c.question : c.title || it.title || 'Question';
  row.querySelector('.qstack-row-detail').textContent = it.knowledge ? [c.name, c.source].filter(Boolean).join(' · ') : [it.question.asker_label, _where(it), n > 1 ? `${n} questions` : ''].filter(Boolean).join(' · ');
  row.title = 'Show this question';
  row.addEventListener('click', () => { _current = c.id; render(); _el?.querySelector('.qstack-current .qcard')?.focus({ preventScroll: true }); });
  return row;
}

/** Draw the stack from Needs you's state (held while an answer is being typed here). */
export function render() {
  if (_typing()) { _soon(TYPING_RETRY_MS); return; }
  const items = stackItems();
  _askedOnly = items.length > 0 && items.every(it => it.knowledge);
  const fading = [..._cards.entries()].filter(([id, box]) => _gone.has(id) && box.querySelector('.qcard[data-status]:not([data-status="open"])'));
  if (!items.length && !fading.length) {
    _el?.remove();
    for (const id of [..._cards.keys()]) if (!_gone.has(id)) _cards.delete(id);
    return;
  }
  const host = _host();
  if (!host.isConnected) floatLayer().prepend(host);
  const ids = new Set(items.map(it => it.question.id));
  if (!_current || (!ids.has(_current) && !fading.some(([id]) => id === _current))) _current = items[0]?.question.id || fading[0]?.[0] || '';
  const min = _min();
  host.dataset.state = min ? 'min' : 'open';
  host.classList.toggle('qstack-is-min', min);
  const toggle = host.querySelector('.qstack-toggle');
  toggle.setAttribute('aria-expanded', String(!min));
  toggle.title = min ? 'Show the questions' : 'Minimise';
  const count = host.querySelector('.qstack-count');
  count.textContent = String(items.length || '');
  count.hidden = !items.length;
  host.setAttribute('aria-label', items.length === 1 ? 'Question for you' : `${items.length} questions for you`);
  host.querySelector('.qstack-body').hidden = min;
  const slot = host.querySelector('.qstack-current');
  const cur = items.find(it => it.question.id === _current);
  const box = cur ? _box(cur) : _cards.get(_current);
  if (box && slot.firstElementChild !== box) slot.replaceChildren(box);
  else if (!box) slot.replaceChildren();
  const rest = host.querySelector('.qstack-rest');
  const others = items.filter(it => it.question.id !== _current);
  const sig = others.map(it => `${it.question.id}:${it.question.title || it.question.question}:${it.detail}`).join('|');
  if (sig !== _sig || rest.childElementCount !== others.length) {
    _sig = sig;
    rest.replaceChildren(...others.map(_row));
  }
  rest.hidden = !rest.childElementCount;
  for (const [id, b] of [..._cards]) if (!ids.has(id) && !_gone.has(id)) { b.remove(); _cards.delete(id); }
  try { window.floatStack?.update?.(); } catch (_) { /* layout helper missing */ }
}

export function start() {
  if (_started || typeof window === 'undefined') return;
  _started = true;
  window.addEventListener('outis:needs-you-state', () => _soon());
  window.addEventListener('outis:chat-switched', () => _soon(500));
  document.addEventListener('outis:questions-changed', () => _soon());
  document.addEventListener('outis:question-settled', () => { refreshNeeds(); _soon(); });
  liveWatch(['questions', 'entity_questions', 'item_questions'], () => refreshNeeds(), { root: () => _el, ms: 400 });
  setInterval(() => {
    const waits = (getState()?.sources || []).some(s => (s.key === SOURCE || KNOWLEDGE.includes(s.key)) && s.count);
    if (!document.hidden && (waits || _el?.isConnected)) render();
  }, RECHECK_MS);
  render();
}

window.questionStack = { render, setMinimised, stackItems };

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
else start();

export default { render, start, setMinimised, stackItems };
