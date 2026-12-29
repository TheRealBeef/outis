// "Connection lost, trying again": one line under the top bar, from the live feed's own state (live.js). Only a feed
// that failed counts: not a page load, a hidden tab or a feed nobody listens to.

import { icon } from './widgets/icons.js';

const SHOW_AFTER_MS = 5000;
const CLASS = 'connection-lost';

let _timer = null;
let _line = null;
let _room = null;  // its own row in the chat, under the title

function _place() {
  if (!_line) return;
  const r = _room?.getBoundingClientRect();
  const bar = document.getElementById('top-bar')?.getBoundingClientRect();
  const fits = !!r?.width && r.top >= 0;
  _line.style.top = `${Math.round(fits ? r.top + 2 : (bar?.bottom || 0) + 8)}px`;
  _line.style.left = fits ? `${Math.round(r.left + r.width / 2)}px` : '';
}

function _makeRoom() {
  if (_room?.isConnected) return;
  const chat = document.getElementById('chat-container');
  if (!chat) return;
  _room = document.createElement('div');
  _room.className = 'connection-room';
  chat.querySelector(':scope > .chat-top-bar')?.after(_room);
  new ResizeObserver(_place).observe(chat);
}

function _show() {
  _timer = null;
  if (document.hidden) return;
  if (!_line) {
    _line = document.createElement('div');
    _line.className = 'connection-line';
    _line.setAttribute('role', 'status');
    document.body.appendChild(_line);
  }
  _line.innerHTML = `${icon('wifi-off', { size: 12 })}<span>Connection lost, trying again</span>`;
  _makeRoom();
  document.documentElement.classList.add(CLASS);
  _place();
}

function _clear() {
  clearTimeout(_timer);
  _timer = null;
  _line?.replaceChildren();
  document.documentElement.classList.remove(CLASS);
}

window.addEventListener('outis:live-lost', (e) => {
  if (!e.detail.lost) { _clear(); return; }
  if (!_timer && !document.documentElement.classList.contains(CLASS)) _timer = setTimeout(_show, SHOW_AFTER_MS);
});
document.addEventListener('visibilitychange', () => { if (document.hidden) _clear(); });
