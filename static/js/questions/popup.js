// An open question card of the chat shown opens as a popup (smallDialog: focus trap, Escape / X). The card stays
// in the chat and in Needs you: an answer anywhere settles the popup (the chat's refresh calls sync); closing it
// leaves the card answerable in the chat. One popup at a time, the chat's other open cards follow in order. Only
// the chat on screen (askUser.js passes its cards), only while the tab is visible and no other dialog is open. A
// card closed here does not pop again in this tab.

import { smallDialog } from '../ui/window/shell.js';
import { isStyledDialogOpen } from '../ui/widgets/ui.js?v=20261027b9';
import { renderQuestionCard, updateQuestionCard } from './card.js';
import { icon } from '../ui/widgets/icons.js';
import { session as tabStore } from '../ui/boot/storage.js';

const CLOSED_KEY = 'outis-question-popup-closed-v1';
const CLOSED_MAX = 200;
const RETRY_MS = 1000;
const SETTLED_SHOW_MS = 900;

let _dlg = null;
let _id = '';
let _sid = '';
let _cards = [];
let _opts = null;
let _retry = null;
let _closing = null;

function _closed() {
  const list = tabStore.getJSON(CLOSED_KEY, []);
  return new Set(Array.isArray(list) ? list : []);
}

function _remember(id) {
  const list = [..._closed()].filter(x => x !== id);
  list.push(id);
  tabStore.setJSON(CLOSED_KEY, list.slice(-CLOSED_MAX));
}

/** The chat's own card `id` is on screen and still open there (an answer sent as a message marks it first). */
function _inlineShown(id) {
  const el = document.querySelector(`#chat-history .qcard[data-question-id="${CSS.escape(id)}"]`);
  return !!(el && el.dataset.status === 'open' && el.getClientRects().length > 0);
}

function _waiting() {
  const closed = _closed();
  return _cards.filter(c => c.status === 'open' && c.id !== _id && !closed.has(c.id) && _inlineShown(c.id));
}

function _title() {
  const n = 1 + _waiting().length;
  return n > 1 ? `Questions for you (${n})` : 'Question for you';
}

function _shut(byUser) {
  const id = _id;
  const dlg = _dlg;
  _dlg = null;
  _id = '';
  clearTimeout(_closing);
  _closing = null;
  if (dlg?.isOpen()) dlg.close(byUser ? 'user' : 'settled');
  return id;
}

/** The popup's card settled (here or elsewhere): show it briefly, then the next one. */
function _settledHere() {
  if (!_dlg || _closing) return;
  _closing = setTimeout(() => { _shut(false); _next(); }, SETTLED_SHOW_MS);
}

function _show(card) {
  const own = {
    ..._opts,
    surface: 'popup',
    inChatSend: _opts?.inChatSend ? (text, c, el) => {
      const ok = _opts.inChatSend(text, c, el);
      if (ok !== false) { _opts.markInline?.(c.id, text); _settledHere(); }
      return ok;
    } : null,
    onSettled: (next, el) => {
      try { _opts?.onSettled?.(next, el); } catch (_) { /* chat chip */ }
      if (next && next.status !== 'open') _settledHere();
    },
  };
  const el = renderQuestionCard(card, own);
  _id = card.id;
  const dlg = smallDialog({
    id: 'question-popup',
    className: 'qpopup-dialog',
    title: _title(),
    icon: icon('circle-help', { size: 14 }),
    body: el,
    portal: true,
    focus: () => el.querySelector('[data-choice], textarea, input, select, .ask-form-primary') || el,
    onClose: (result) => {
      if (_dlg !== dlg) return;
      const id = _id;
      _dlg = null;
      _id = '';
      clearTimeout(_closing);
      _closing = null;
      if (result === 'settled') return;
      _remember(id);
      const inline = document.querySelector(`#chat-history .qcard[data-question-id="${CSS.escape(id)}"]`);
      try { inline?.scrollIntoView({ block: 'nearest' }); } catch (_) { /* detached */ }
      setTimeout(_next, 0);
    },
  });
  dlg.box.dataset.questionId = card.id;
  _dlg = dlg;
}

function _next() {
  clearTimeout(_retry);
  if (_dlg) return;
  const card = _waiting()[0];
  if (!card) return;
  if (document.hidden || isStyledDialogOpen()) { _retry = setTimeout(_next, RETRY_MS); return; }
  _show(card);
}

/** The chat shown (`sid`) and its cards from the server (all statuses). opts: the chat card opts plus
 * markInline(id, text) (the chat's own card took the answer). */
export function sync(sid, cards, opts) {
  sid = String(sid || '');
  if (sid !== _sid) { _shut(false); _sid = sid; }
  _cards = (cards || []).filter(c => c && c.id);
  _opts = opts || _opts;
  if (_dlg) {
    const cur = _cards.find(c => c.id === _id);
    const el = _dlg.box.querySelector('.qcard');
    if (!cur) _shut(false);
    else {
      if (el && !el.contains(document.activeElement)) updateQuestionCard(el, cur);
      if (cur.status !== 'open') _settledHere();
      else _dlg.titleEl.lastChild.textContent = _title();
    }
  }
  _next();
}

/** Card `id` was answered in the chat itself: its popup goes. */
export function settled(id) {
  if (id && id === _id) _settledHere();
}

/** Close any popup (chat switched away). */
export function reset() {
  clearTimeout(_retry);
  _shut(false);
  _sid = '';
  _cards = [];
}

export const current = () => _id;

try {
  window.addEventListener('outis:chat-switched', () => reset());
  document.addEventListener('visibilitychange', () => { if (!document.hidden) _next(); });
} catch (_) { /* no window */ }

export default { sync, settled, reset, current };
