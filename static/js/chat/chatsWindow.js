import { registerOpener } from '../ui/window/registry.js';
import { makeWindowDraggable } from '../ui/window/drag.js';
import { focusReturner } from '../ui/window/shell.js';
import { raise as raiseWindow, isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { isPhone } from '../ui/boot/viewport.js';

const ID = 'chats-window';
const CLOSE_MS = 250;

let _returnFocus = null;
let _wired = false;

function _modal() { return document.getElementById(ID); }
function _content(modal) { return modal?.querySelector(':scope > .modal-content') || null; }

/** True while the Chats window is on screen (not minimised). */
export function isChatsWindowOpen() { return isWindowShown(_modal()); }

function _wire(modal) {
  if (_wired) return;
  _wired = true;
  const content = _content(modal);
  const header = content?.querySelector(':scope > .modal-header');
  if (content && header) makeWindowDraggable(modal, { content, header, skipSelector: 'button, input, select, label' });
  modal.querySelector('#chats-window-close')?.addEventListener('click', () => closeChatsWindow());
  modal.addEventListener('click', (e) => {
    if (!isPhone()) return;
    const row = e.target.closest?.('.list-item[data-session-id]');
    if (!row || !modal.contains(row)) return;
    if (e.target.closest('button, input, .session-dropdown, .session-select-cb, .item-drag-handle, .session-rename-input')) return;
    if (!document.getElementById('session-bulk-bar')?.classList.contains('hidden')) return;
    setTimeout(() => closeChatsWindow(), 0);
  });
}

/** Open (or raise) the Chats window; scrolls the current chat into view. */
export function openChatsWindow() {
  const modal = _modal();
  if (!modal) return false;
  _wire(modal);
  const content = _content(modal);
  if (modal.classList.contains('hidden') || !_returnFocus) _returnFocus = focusReturner();
  content?.classList.remove('modal-closing');
  modal.classList.remove('hidden', 'modal-minimized');
  modal.style.display = '';
  raiseWindow(modal);
  requestAnimationFrame(() => {
    modal.querySelector('.list-item.active-session')?.scrollIntoView?.({ block: 'nearest' });
  });
  return true;
}

/** Close with the shared closing animation; the lists stay in the DOM. */
export function closeChatsWindow() {
  const modal = _modal();
  if (!modal || modal.classList.contains('hidden')) return;
  const content = _content(modal);
  const back = _returnFocus;
  _returnFocus = null;
  const done = () => {
    if (content && !content.classList.contains('modal-closing')) return;
    content?.classList.remove('modal-closing');
    modal.classList.add('hidden');
    back?.(modal);
  };
  if (!content || modal.classList.contains('modal-minimized')) {
    modal.classList.add('hidden');
    back?.(modal);
    return;
  }
  content.classList.add('modal-closing');
  content.addEventListener('animationend', done, { once: true });
  setTimeout(done, CLOSE_MS);
}

registerOpener('chats', ({ toggle } = {}) => {
  if (toggle && isChatsWindowOpen()) { closeChatsWindow(); return; }
  openChatsWindow();
});

export default { openChatsWindow, closeChatsWindow, isChatsWindowOpen };
