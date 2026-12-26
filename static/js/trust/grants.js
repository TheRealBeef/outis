import { registerStripChips } from '../chat/contextRefs.js';
import { registerToastReplay } from '../ui/widgets/toastCenter.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';

const API = '/api/session/';
let _sid = '';
let _tools = [];

function _openSid() { return window.sessionModule?.getCurrentSessionId?.() || ''; }

function _post(sid, path, body) {
  return apiJson(`${API}${encodeURIComponent(sid)}/tool-grants/${path}`, { body });
}

export function getGrantedTools() { return _tools.map(t => ({ ...t })); }

/** Re-read grants of chat ``sid`` (default: open one). */
export async function refreshGrants(sid = _openSid()) {
  if (sid !== _sid) { _sid = sid; _tools = []; _render(); }
  if (!sid) return;
  try {
    const res = await fetch(`${API}${encodeURIComponent(sid)}/tool-grants`, { credentials: 'same-origin' });
    if (!res.ok || _sid !== sid) return;
    const data = await res.json();
    _tools = Array.isArray(data?.tools) ? data.tools.filter(t => t && t.name) : [];
  } catch (_) { return; /* offline: keep indicator */ }
  if (_sid === sid) _render();
}

async function _remove(tool) {
  const sid = _sid;
  if (!sid) return;
  let out;
  try { out = await _post(sid, 'remove', { name: tool.name }); }
  catch (_) { window.uiModule?.showToast?.(`Could not remove ${tool.label}`); return; }
  _tools = _tools.filter(t => t.name !== tool.name);
  _render();
  window.uiModule?.undoToastFor?.(`${tool.label} no longer offered in this chat`, () => _restore(sid, out.undo_token), { replay: { kind: 'chat-grant-restore', args: { sid, token: out.undo_token } } });
}

async function _restore(sid, token) {
  try { await _post(sid, 'restore', { undo_token: token }); }
  catch (e) {
    const gone = e?.status === 404 || e?.status === 409;
    window.uiModule?.showToast?.(gone ? 'Nothing to undo: already put back or gone' : 'Could not undo');
    return gone;
  }
  if (sid === _openSid()) refreshGrants(sid);
  return true;
}

registerToastReplay('chat-grant-restore', (args) => (
  typeof args?.sid === 'string' && typeof args?.token === 'string' ? _restore(args.sid, args.token) : null));

const NAMES_SHOWN = 2;
const PIN_ID = 'chat-tools-pin';
const X_SVG = drawIcon('x', { size: 14 });
const WRENCH_SVG = drawIcon('wrench', { size: 12, cls: 'chat-tools-pin-icon' });
const PIN_HINT = 'Tools kept for this chat: offered with every message';

function _title(t) {
  return t.active === false
    ? `${t.label} (${t.name}): granted in this chat; switched off now, not offered`
    : `${t.label} (${t.name}): granted in this chat, offered with every message`;
}

let _pin = null;
let _menuEl = null;

function _pinEl() {
  if (_pin) return _pin;
  _pin = document.createElement('button');
  _pin.type = 'button';
  _pin.id = PIN_ID;
  _pin.className = 'chat-tools-pin';
  _pin.setAttribute('aria-haspopup', 'menu');
  _pin.setAttribute('aria-expanded', 'false');
  _pin.addEventListener('click', (e) => {
    e.stopPropagation();
    if (_menuEl?.isConnected) { _menuEl._dismiss?.(); return; }
    _openMenu({ keyboard: e.detail === 0 });
  });
  return _pin;
}

function _drawPin() {
  const el = _pinEl();
  const n = _tools.length;
  const head = _tools.slice(0, NAMES_SHOWN).map(t => t.label);
  const rest = n - head.length;
  const names = document.createElement('span');
  names.className = 'chat-tools-pin-names';
  names.textContent = head.join(', ');
  const count = document.createElement('span');
  count.className = 'chat-tools-pin-count';
  count.textContent = String(n);
  el.innerHTML = WRENCH_SVG;
  el.append(names, count);
  if (rest > 0) {
    const more = document.createElement('span');
    more.className = 'chat-tools-pin-more';
    more.textContent = `+${rest}`;
    el.appendChild(more);
  }
  const all = _tools.map(t => t.label + (t.active === false ? ' (switched off)' : '')).join(', ');
  el.dataset.count = String(n);
  el.setAttribute('aria-label', `${n} tool${n === 1 ? '' : 's'} kept for this chat: ${all}. Show the list`);
  el.title = `${PIN_HINT}\n${all}`;
}

/** Newest answer's footer (none before first answer). */
function _lastFooter() {
  const history = document.getElementById('chat-history');
  if (!history) return null;
  const footers = history.querySelectorAll('.msg-footer');
  for (let i = footers.length - 1; i >= 0; i--) {
    if (!footers[i].closest('.msg-user')) return footers[i];
  }
  return null;
}

const LIVE_CLS = 'chat-tools-pin-live';

function _streaming() {
  return document.getElementById('chat-history')?.getAttribute('aria-busy') === 'true' || window.__outisChatBusy === true;
}

function _liveHost() {
  const history = document.getElementById('chat-history');
  const answers = history ? history.querySelectorAll('.msg-ai') : [];
  const last = answers.length ? answers[answers.length - 1] : null;
  if (!last || !_streaming()) return null;
  let host = last.querySelector(`:scope > .${LIVE_CLS}`);
  if (!host) {
    host = document.createElement('div');
    host.className = LIVE_CLS;
    last.appendChild(host);
  }
  return host;
}

function _dropLiveHosts(keep = null) {
  document.querySelectorAll(`#chat-history .${LIVE_CLS}`).forEach(h => { if (h !== keep) h.remove(); });
}

/** Place indicator after newest answer's context %, else at footer end. */
function _placePin() {
  const show = _tools.length && _sid === _openSid();
  const footer = show ? _lastFooter() : null;
  if (!footer) {
    const host = show ? _liveHost() : null;
    _dropLiveHosts(host);
    if (!host) { if (_pin?.isConnected) _pin.remove(); return; }
    const el = _pinEl();
    if (el.parentNode !== host) host.appendChild(el);
    return;
  }
  _dropLiveHosts();
  const el = _pinEl();
  const ring = footer.querySelector(':scope > .ctx-ring');
  if (ring) {
    if (ring.nextSibling !== el) ring.insertAdjacentElement('afterend', el);
  } else if (el.parentNode !== footer || footer.lastElementChild !== el) {
    footer.appendChild(el);
  }
}

let _placeQueued = false;
function _placeSoon() {
  if (_placeQueued) return;
  _placeQueued = true;
  requestAnimationFrame(() => { _placeQueued = false; _placePin(); });
}

function _render() {
  if (_tools.length) _drawPin();
  _placePin();
}

function _watchHistory() {
  const history = document.getElementById('chat-history');
  if (!history || history._toolsPinObserved || typeof MutationObserver !== 'function') return;
  history._toolsPinObserved = true;
  new MutationObserver(() => {
    if (!_tools.length && !_pin?.isConnected) return;
    _placeSoon();
  }).observe(history, { childList: true, subtree: true });
}

async function _openMenu({ keyboard = false } = {}) {
  const el = _pin;
  if (!el || !el.isConnected || !_tools.length) return;
  const r = el.getBoundingClientRect();
  const { openContextMenu } = await import('../ui/widgets/contextMenu.js');
  const items = [{ hint: true, label: PIN_HINT }];
  for (const t of _tools) {
    items.push({
      label: `Remove ${t.label}${t.active === false ? ' (switched off)' : ''}`,
      icon: X_SVG, title: _title(t),
      action: async () => { await _remove(t); _reopen(keyboard); },
    });
  }
  if (_tools.length > 1) {
    items.push({ separator: true });
    items.push({ label: 'Remove all', icon: X_SVG, danger: true, action: _removeAll });
  }
  el.setAttribute('aria-expanded', 'true');
  const menu = openContextMenu(items, { x: r.left, y: r.bottom + 4, returnFocus: el, keyboard, ignore: el });
  _menuEl = menu;
  if (!menu) { el.setAttribute('aria-expanded', 'false'); return; }
  new MutationObserver((_m, obs) => {
    if (menu.isConnected) return;
    obs.disconnect();
    _pin?.setAttribute('aria-expanded', 'false');
  }).observe(document.body, { childList: true });
}

/** Reopen list after removal, for several in a row. */
function _reopen(keyboard) {
  if (!_tools.length) return;
  requestAnimationFrame(() => { if (_pin?.isConnected) { _pin.focus({ preventScroll: true }); _openMenu({ keyboard }); } });
}

async function _removeAll() {
  const sid = _sid;
  if (!sid) return;
  const tokens = [];
  for (const t of [..._tools]) {
    try {
      const out = await _post(sid, 'remove', { name: t.name });
      if (out?.undo_token) tokens.push(out.undo_token);
    } catch (_) { break; }
  }
  if (_sid === sid) await refreshGrants(sid);
  if (!tokens.length) { window.uiModule?.showToast?.('Could not remove the tools'); return; }
  window.uiModule?.undoToastFor?.(`${tokens.length} tool${tokens.length === 1 ? '' : 's'} no longer offered in this chat`, () => _restoreAll(sid, tokens), { replay: { kind: 'chat-grant-restore-all', args: { sid, tokens } } });
}

async function _restoreAll(sid, tokens) {
  let ok = false;
  for (const token of [...tokens].reverse()) {
    try { await _post(sid, 'restore', { undo_token: token }); ok = true; } catch (_) { /* spent: skip */ }
  }
  if (!ok) window.uiModule?.showToast?.('Nothing to undo: already put back or gone');
  if (sid === _openSid()) refreshGrants(sid);
  return true;
}

registerToastReplay('chat-grant-restore-all', (args) => (
  typeof args?.sid === 'string' && Array.isArray(args?.tokens) ? _restoreAll(args.sid, args.tokens.map(String)) : null));

registerStripChips(() => [], (sid) => { refreshGrants(sid); });
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _watchHistory, { once: true });
else _watchHistory();

window.addEventListener('outis:chat-busy-change', (e) => {
  if (e?.detail && e.detail.active === false) refreshGrants();
  else _placeSoon();
});
window.addEventListener('outis:agent-tool-output', (e) => {
  if (e?.detail?.tool === 'request_tools') refreshGrants();
});
window.addEventListener('outis:chat-history-changed', (e) => {
  const sid = e?.detail?.sid;
  if (!sid || sid === _openSid()) refreshGrants();
});

const chatGrants = { refreshGrants, getGrantedTools };
export default chatGrants;
