export const CHAT_TAIL_CLASS = 'chat-tail';

/** Is element a tail line (not message)? */
export function isChatTail(el) {
  return !!(el && el.classList && el.classList.contains(CHAT_TAIL_CLASS));
}

/** Last non-tail child, or null. */
export function lastChatChild(box) {
  let el = box ? box.lastElementChild : null;
  while (el && isChatTail(el)) el = el.previousElementSibling;
  return el;
}

/** Previous non-tail sibling of `el`. */
export function prevChatSibling(el) {
  let prev = el ? el.previousElementSibling : null;
  while (prev && isChatTail(prev)) prev = prev.previousElementSibling;
  return prev;
}

/** Last direct child matching `selector`; `:last-of-type` counts tail divs. */
export function lastChatMatch(box, selector) {
  const all = box ? box.querySelectorAll(`:scope > ${selector}`) : [];
  return all.length ? all[all.length - 1] : null;
}

/** First tail line at box end, or null. */
export function firstChatTail(box) {
  const last = lastChatChild(box);
  const next = last ? last.nextElementSibling : (box ? box.firstElementChild : null);
  return isChatTail(next) ? next : null;
}

/** Append `el` after last message, before tail. */
export function appendBeforeTail(box, el) {
  if (!box || !el) return el;
  const tail = firstChatTail(box);
  if (tail) box.insertBefore(el, tail);
  else box.appendChild(el);
  return el;
}
