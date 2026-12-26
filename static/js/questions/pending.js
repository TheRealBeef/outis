// Which open question card the next chat message answers (no imports: the chat renderer and the turn request read
// it without import cycles). The card's own Submit sets it once; otherwise the composer's Answer chip
// (questions/reply.js) names the newest open card asked in the chat shown, unless the user removed the chip. Never
// text parsing.

const _off = new Set();
let _pending = null;

/** The newest open card asked in the chat shown, unless its chip was removed; else null. */
export function attached() {
  const box = typeof document !== 'undefined' ? document.getElementById('chat-history') : null;
  if (!box) return null;
  const cards = [...box.querySelectorAll('.qcard[data-status="open"]')].filter(c => c.dataset.questionId);
  const el = cards[cards.length - 1];
  return el && !_off.has(el.dataset.questionId) ? { id: el.dataset.questionId, title: el._question?.title || el.querySelector('.ask-user-question')?.textContent || 'the question' } : null;
}

/** The user removed the chip of `id`: the next message is a normal one. */
export function detach(id) { if (id) _off.add(String(id)); }

/** The card's own Submit goes out as the next composer message of `sid`. */
export function setPending(sid, id) { _pending = { sid: String(sid || ''), id: String(id || '') }; }

/** question_id for the message being sent in `sid`: the card's Submit, else the attached chip. */
export function takeForSend(sid) {
  if (_pending && (!_pending.sid || _pending.sid === String(sid || ''))) {
    const id = _pending.id;
    _pending = null;
    return id;
  }
  const a = attached();
  return a ? a.id : '';
}

/** The chat's card set changed: the composer chip follows (questions/reply.js listens). */
export function cardsChanged() {
  try { document.dispatchEvent(new CustomEvent('outis:questions-changed')); } catch (_) { /* no document */ }
}

/** A reply typed while a turn runs, with the chip on: answered through the API (steered in). True = taken. */
export async function replyWhileRunning(text) {
  const a = attached();
  if (!a || !String(text || '').trim()) return false;
  try {
    const res = await fetch(`/api/questions/${encodeURIComponent(a.id)}/answer`, {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, via: 'chat' }),
    });
    if (!res.ok) return false;
    try { document.dispatchEvent(new CustomEvent('outis:question-settled', { detail: { id: a.id } })); } catch (_) { /* no document */ }
    return true;
  } catch (_) {
    return false;
  }
}

export default { attached, detach, setPending, takeForSend, cardsChanged, replyWhileRunning };
