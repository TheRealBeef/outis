// The pop-up shell of the one editor (storyboard/editor.js): a floating box beside the chat card it edits (inside
// the workspace: clear of the top bar and the dock stripes; never over the card; the wider free side), a live copy
// of the card's picture pinned at its top when there is no room beside it, a bottom sheet on a phone with the card
// scrolled into view. Draggable by its head on a desk; Escape = the editor's Cancel. Classes .vadj-* (first built
// for Adjust; its tests and CSS keep them).

import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { makeWindowDraggable } from '../ui/window/drag.js';
import { workspaceRect } from '../ui/window/freeArea.js';
import { clamp } from '../ui/widgets/placement.js';

export const PHONE_MAX = 768;
const POP_W = [340, 440];
const POP_GAP = 12;
const POP_MIN_H = 480;

let _current = null;
let _seq = 0;
const FOCUSABLE = 'button:not([disabled]):not([hidden]), [href], input:not([type="hidden"]), select, textarea, [tabindex]:not([tabindex="-1"])';

/** Open the one pop-up (an open one is cancelled first). opts: {anchor (card element), picture (the card's img, or
 *  null), title, label, onCancel}. Returns {pop, head, body, foot, saveBox, setTitle, mirror(src), close()}. */
export function openPopup({ anchor, picture = null, title = '', label = 'Edit', onCancel } = {}) {
  if (_current) _current.cancel();
  const opener = document.activeElement && document.activeElement !== document.body ? document.activeElement : null;
  const titleId = `vadj-title-${++_seq}`;
  const pop = document.createElement('div');
  pop.className = 'vadj-pop';
  pop.setAttribute('role', 'dialog');
  pop.setAttribute('aria-labelledby', titleId);
  pop.dataset.label = label;
  pop.innerHTML = `
    <div class="vadj-head"><strong class="vadj-title" id="${titleId}"></strong><span class="vadj-head-extra"></span>
      <button type="button" class="doc-action-icon-btn vadj-close" title="Cancel and close" aria-label="Cancel and close">${icon('x', { size: 14 })}</button></div>
    <div class="vadj-body"></div>
    <div class="vadj-save" hidden></div>
    <div class="vadj-foot"></div>`;
  pop.querySelector('.vadj-title').textContent = title || label;
  document.body.appendChild(pop);
  const h = {
    pop, head: pop.querySelector('.vadj-head'), extra: pop.querySelector('.vadj-head-extra'),
    body: pop.querySelector('.vadj-body'), foot: pop.querySelector('.vadj-foot'), saveBox: pop.querySelector('.vadj-save'),
    setTitle: (t) => { pop.querySelector('.vadj-title').textContent = t; },
    mirror: (src) => { const m = pop.querySelector('.vadj-mirror img'); if (m && src) m.src = src; },
    cancel: () => onCancel?.(),
    /** Focus the selected tab, else the first control of the body. */
    focusFirst: () => {
      if (!pop.isConnected || (document.activeElement && pop.contains(document.activeElement))) return;
      const tab = pop.querySelector('.vadj-tabs:not([hidden]) [role="tab"][aria-selected="true"]');
      const el = tab || [...h.body.querySelectorAll(FOCUSABLE)].find(n => n.getClientRects().length) || pop.querySelector('.vadj-close');
      try { el?.focus({ preventScroll: true }); } catch (_) { /* gone */ }
    },
    close: ({ restoreFocus = true } = {}) => {
      h.unEsc?.();
      const inside = !document.activeElement || document.activeElement === document.body || pop.contains(document.activeElement);
      pop.remove();
      if (_current === h) _current = null;
      if (restoreFocus && inside && opener?.isConnected) { try { opener.focus({ preventScroll: true }); } catch (_) { /* gone */ } }
    },
  };
  _place(pop, anchor, picture);
  if (window.innerWidth > PHONE_MAX) {
    makeWindowDraggable(pop, { content: pop, header: h.head, enableResize: false });
  }
  h.unEsc = registerEscapeLayer(() => h.cancel(), () => pop.isConnected);
  pop.querySelector('.vadj-close').addEventListener('click', () => h.cancel());
  _current = h;
  return h;
}

/** Beside the card, never over it: the wider free side of the card inside the workspace; no room -> top right of
 *  the workspace with a live copy of the card's picture at the top. Phone: the bottom sheet (CSS). */
function _place(pop, anchor, picture) {
  if (window.innerWidth <= PHONE_MAX) {
    requestAnimationFrame(() => anchor?.scrollIntoView?.({ block: 'start' }));
    return;
  }
  const ws = workspaceRect();
  const wsR = ws.left + ws.width;
  const wsB = ws.top + ws.height;
  const r = (picture || anchor || document.body).getBoundingClientRect();
  const right = wsR - r.right - 2 * POP_GAP;
  const left = r.left - ws.left - 2 * POP_GAP;
  const room = Math.max(right, left);
  const top = clamp(r.top, ws.top + POP_GAP, wsB - POP_MIN_H);
  pop.style.right = 'auto';
  if (room >= POP_W[0]) {
    const w = Math.min(POP_W[1], room);
    pop.style.width = `${w}px`;
    pop.style.left = `${right >= left ? r.right + POP_GAP : r.left - POP_GAP - w}px`;
    pop.style.top = `${top}px`;
    pop.style.maxHeight = `${wsB - top - POP_GAP}px`;
    pop.dataset.side = right >= left ? 'right' : 'left';
    return;
  }
  const w = Math.min(POP_W[1], ws.width - 2 * POP_GAP);
  pop.style.width = `${w}px`;
  pop.style.left = `${wsR - POP_GAP - w}px`;
  pop.style.top = `${ws.top + POP_GAP}px`;
  pop.style.maxHeight = `${ws.height - 2 * POP_GAP}px`;
  pop.dataset.side = 'mirror';
  if (picture) {
    const m = document.createElement('div');
    m.className = 'vadj-mirror';
    m.innerHTML = `<img alt="Live preview of the card" src="${esc(picture.getAttribute('src') || '')}">`;
    pop.querySelector('.vadj-head').after(m);
  }
}

export function currentPopup() { return _current; }

export default { openPopup, currentPopup, PHONE_MAX };
