import { icon } from '../../ui/widgets/icons.js';
import Storage from '../../ui/boot/storage.js';
const PREF_KEY = 'outis-wizard-preview-side';
const WIDE = '(min-width: 1280px)';
const X_SVG = icon('x', { size: 11 });

let _dock = null;

function _sid() { return window.sessionModule?.getCurrentSessionId?.() || ''; }

export function sidePreferred() {
  return Storage.getBool(PREF_KEY);
}

function _setPreferred(on) {
  if (on) Storage.set(PREF_KEY, '1'); else Storage.remove(PREF_KEY);
}

// Chat itself must be wide enough.
const MIN_CHAT_W = 960;

/** Screen and chat wide enough for panel? */
export function sideAvailable() {
  try { if (!window.matchMedia(WIDE).matches) return false; } catch (_) { return false; }
  const host = document.getElementById('chat-container');
  const w = host ? host.getBoundingClientRect().width : 0;
  return !w || w >= MIN_CHAT_W;
}

function _dockEl() {
  if (_dock && _dock.isConnected) return _dock;
  const host = document.getElementById('chat-container');
  if (!host) return null;
  _dock = document.createElement('aside');
  _dock.id = 'wizard-preview-dock';
  _dock.className = 'wizard-preview-dock';
  _dock.setAttribute('aria-label', 'Wizard preview');
  _dock.hidden = true;
  const head = document.createElement('div');
  head.className = 'wizard-preview-dock-head';
  const title = document.createElement('span');
  title.className = 'wizard-preview-dock-title';
  title.textContent = 'Preview';
  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'wizard-chat-end';
  close.title = 'Back to the chat';
  close.setAttribute('aria-label', 'Show the preview in the chat');
  close.innerHTML = X_SVG;
  close.addEventListener('click', () => {
    const card = _dock.querySelector('.draft-card');
    if (card) moveToChat(card); else closeDock();
  });
  head.append(title, close);
  const body = document.createElement('div');
  body.className = 'wizard-preview-dock-body';
  _dock.append(head, body);
  host.appendChild(_dock);
  return _dock;
}

export function isDocked(card) { return !!(card && card.closest && card.closest('#wizard-preview-dock')); }

/** Put `card` in side panel for chat `sid`. */
export function placeInDock(card, sid = _sid()) {
  const dock = _dockEl();
  if (!dock || !card) return false;
  dock.querySelector('.wizard-preview-dock-body').replaceChildren(card);
  dock.dataset.sid = sid || '';
  dock.hidden = false;
  document.body.classList.add('wizard-preview-docked');
  return true;
}

export function closeDock() {
  if (!_dock) return;
  _dock.hidden = true;
  delete _dock.dataset.sid;
  _dock.querySelector('.wizard-preview-dock-body')?.replaceChildren();
  document.body.classList.remove('wizard-preview-docked');
}

/** Card's "Side panel" button. */
export function moveToSide(card) {
  _setPreferred(true);
  placeInDock(card);
}

/** "In chat" / panel x: back to chat end. */
export function moveToChat(card, { remember = true } = {}) {
  if (remember) _setPreferred(false);
  const box = document.getElementById('chat-history');
  if (box && card) box.appendChild(card);
  closeDock();
}

/** Preview card goes to side panel now? */
export function wantsDock() { return sidePreferred() && sideAvailable(); }

/** Chat `sid` open; `active` = in wizard. Other chats' cards leave; ended wizard's returns. */
export function syncDock(sid, active) {
  if (!_dock || _dock.hidden) return;
  if ((_dock.dataset.sid || '') !== (sid || '')) { closeDock(); return; }
  if (!active) {
    const card = _dock.querySelector('.draft-card');
    if (card) moveToChat(card, { remember: false }); else closeDock();
  }
}

function _backToChatIfNarrow() {
  if (!_dock || _dock.hidden || sideAvailable()) return;
  const card = _dock.querySelector('.draft-card');
  if (card) moveToChat(card, { remember: false }); else closeDock();
}

try {
  window.matchMedia(WIDE).addEventListener('change', _backToChatIfNarrow);
} catch (_) {}
try {
  const host = typeof document !== 'undefined' ? document.getElementById('chat-container') : null;
  if (host && typeof ResizeObserver !== 'undefined') new ResizeObserver(_backToChatIfNarrow).observe(host);
} catch (_) {}

export default { sidePreferred, sideAvailable, isDocked, placeInDock, closeDock, moveToSide, moveToChat, wantsDock, syncDock };
