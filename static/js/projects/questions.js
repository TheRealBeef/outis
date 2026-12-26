import { esc as _esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';
import { mountQuestionCards, holdQuestions, openAbout as _openAbout } from '../questions/card.js';

const SVG = (name, size = 13) => icon(name, { size });
export const ABOUT_ICON = {
  folder: SVG('folder'),
  page: SVG('file'),
  term: SVG('tag'),
  area: SVG('map'),
};
export const openAbout = _openAbout;

export const openOf = (qs) => (qs || []).filter(q => q?.status === 'open');
/** Answered, not yet read by the lead's turn. */
export const sentOf = (qs) => (qs || []).filter(q => q?.status === 'answered' && !q.read_at && q.asker === 'lead');

let _pointer = null;
const _kept = new Map();

/** fn() once the press that is down ends in its click (a tap's click comes a task after pointerup). */
export function afterPress(fn) {
  let fired = false;
  const go = () => {
    if (fired) return;
    fired = true;
    document.removeEventListener('click', go, true);
    setTimeout(fn, 0);
  };
  document.addEventListener('click', go, true);
  setTimeout(go, CLICK_WAIT_MS);
}

const CLICK_WAIT_MS = 400;
try {
  document.addEventListener('pointerdown', (e) => { _pointer = e.target; }, true);
  const up = (e) => { const t = _pointer; afterPress(() => { if (_pointer === t) _pointer = null; }); if (e.type === 'pointercancel') _pointer = null; };
  document.addEventListener('pointerup', up, true);
  document.addEventListener('pointercancel', up, true);
} catch (_) { /* no document */ }

export const pressing = () => !!_pointer;

/** Leave `root` alone: an answer is being typed in a card or a press in it hasn't clicked yet (only = inside
 * question cards). */
export function holdRedraw(root, { only = false } = {}) {
  if (!root) return false;
  if (holdQuestions(root)) return true;
  const inside = (el) => !!(el && root.contains(el) && (!only || el.closest('.qcard')));
  return inside(_pointer);
}

function _section(root, cls, head) {
  let box = root.querySelector(`:scope > .${cls}`);
  if (!box) {
    box = document.createElement('div');
    box.className = cls;
    if (head) box.insertAdjacentHTML('beforeend', head);
    const list = document.createElement('div');
    list.className = 'qcard-list';
    box.appendChild(list);
    root.appendChild(box);
  }
  return box;
}

/**
 * A run's cards (its `waiting`) into `root`: open ones under "Waiting on you" (`label`: Needs you's project
 * line; `chat`: the lead chat strip), sent answers, earlier settled ones folded (`earlier`). Returns open count.
 * opts: onSettled(card), toast(text), onOpen(path, kind), surface.
 */
export function mountWaiting(root, cards, { label = '', chat = false, sent = true, earlier = false, surface = 'overview', ...opts } = {}) {
  if (!root) return 0;
  const all = (cards || []).filter(c => c && c.id);
  const open = openOf(all);
  const done = sent ? sentOf(all) : [];
  const past = earlier ? all.filter(c => c.status !== 'open' && !done.includes(c)) : [];
  if (!_kept.has(surface)) _kept.set(surface, new Map());
  const keep = _kept.get(surface);
  for (const id of [...keep.keys()]) if (!all.some(c => c.id === id)) keep.delete(id);
  const cardOpts = { surface, keep, ...opts };
  if (!open.length && !done.length && !past.length) { root.replaceChildren(); return 0; }
  root.querySelector(':scope > .lq-label')?.remove();
  if (label) root.insertAdjacentHTML('afterbegin', `<div class="project-field-label lq-label">${_esc(label)}</div>`);
  const asks = _section(root, 'lq-asks', label ? '' : `<h6>Waiting on you</h6><p class="project-muted lq-hint">${chat
    ? 'Answer here or in the card where it was asked; the asker carries on meanwhile.'
    : 'The lead carries on meanwhile; your answer wakes it.'}</p>`);
  asks.hidden = !open.length;
  mountQuestionCards(asks.querySelector('.qcard-list'), open, cardOpts);
  const sentBox = _section(root, 'lq-sent-list', '<h6 class="project-muted">Sent to the lead</h6>');
  sentBox.hidden = !done.length;
  mountQuestionCards(sentBox.querySelector('.qcard-list'), done, cardOpts);
  let fold = root.querySelector(':scope > .lq-rounds-past');
  if (past.length) {
    if (!fold) {
      fold = document.createElement('details');
      fold.className = 'lead-brief-fold lq-rounds-past';
      fold.innerHTML = '<summary><span class="project-field-label">Earlier questions</span> <span class="project-muted lq-past-count"></span></summary><div class="qcard-list"></div>';
      root.appendChild(fold);
    }
    fold.querySelector('.lq-past-count').textContent = `${past.length} settled`;
    mountQuestionCards(fold.querySelector('.qcard-list'), past, cardOpts);
  } else fold?.remove();
  return open.length;
}

export default { mountWaiting, holdRedraw, openAbout, afterPress, pressing, openOf, sentOf, ABOUT_ICON };
