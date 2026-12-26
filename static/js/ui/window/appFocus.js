/** Tracks focused pane (last interacted). window.appFocus.current() -> { id, label } 'outis:pane-focus' event,
 * detail { id, label, previous, via: 'interact' | 'window' } */

import { labelFor } from './modalManager.js';
import { TOOL_WINDOW_LAUNCHERS } from './toolWindowButtons.js';
import { TOOL_WINDOW_SELECTOR, isWindowShown } from './toolWindowZOrder.js';
import { windowByKey, layoutKeyFor } from './registry.js';

const CHAT = { id: 'chat', label: 'Chat' };

const LABELS = {
  'calendar-modal': 'Calendar',
  'todos-modal': 'Tasks',
  'email-lib-modal': 'Email',
  'doclib-modal': 'Library',
  'automations-modal': 'Automations',
  'research-overlay': 'Research',
  'entities-modal': 'Entities',
  'project-panel': 'Projects',
  'memory-modal': 'Memory',
  'settings-modal': 'Settings',
  'doc-panel': 'Document',
};

let _current = { ...CHAT };

function _label(id, el) {
  if (id === 'memory-modal' && el?.dataset?.memoryMode === 'skills') return 'Skills';
  if (id === 'doclib-modal') {
    const tab = el?.querySelector?.('.lib-tab.active[data-doclib-tab]')?.dataset?.doclibTab;
    if (tab === 'wiki') return 'Wiki';
  }
  if (id.startsWith('email-reader-')) return 'Email';
  // Registry label, else 'Dialog'; never a raw id
  return LABELS[id] || labelFor(id) || windowByKey(layoutKeyFor(id))?.label || 'Dialog';
}

/** Pane owning a DOM node, or null. */
export function paneFor(node) {
  if (!node || node.nodeType !== 1) node = node?.parentElement || null;
  if (!node || !node.closest) return null;
  const win = node.closest(`${TOOL_WINDOW_SELECTOR}, [id^="email-reader-"]`);
  if (win && win.id === 'todos-modal' && win.querySelector('.todos-layout.is-calendar')) {
    return { id: 'calendar-modal', label: _label('calendar-modal') };
  }
  if (win && win.id) return { id: win.id, label: _label(win.id, win) };
  if (node.closest('#doc-editor-pane, .doc-editor-pane')) return { id: 'doc-panel', label: _label('doc-panel') };
  if (node.closest('#chat-container, #chat-messenger')) return { ...CHAT };
  return null;
}

function _paneEl(id) {
  if (id === 'doc-panel') return document.querySelector('#doc-editor-pane, .doc-editor-pane');
  if (id === 'calendar-modal') {
    const cal = document.getElementById(id);
    return cal && cal.getClientRects().length ? cal.closest('#todos-modal') : null;
  }
  return document.getElementById(id);
}

export function current() {
  if (_current.id !== CHAT.id && !_shown(_paneEl(_current.id))) {
    _current = { ...(_topOpenWindow() || CHAT) };
  } else if (_current.id === CHAT.id && _chatTabHidden() && !_messengerFocused()) {
    const top = _topOpenWindow();
    if (top) _current = { ...top };
  }
  return { ..._current };
}

function _chatTabHidden() {
  return !!document.body && document.body.classList.contains('chat-tab-hidden');
}

function _messengerFocused() {
  const m = document.getElementById('chat-messenger');
  return !!(m && document.activeElement && m.contains(document.activeElement));
}

export function setFocus(pane, via = 'window') {
  if (!pane || !pane.id) return false;
  if (pane.id === _current.id && pane.label === _current.label) return false;
  const previous = _current;
  _current = { id: pane.id, label: pane.label || _label(pane.id) };
  try {
    window.dispatchEvent(new CustomEvent('outis:pane-focus', { detail: { ..._current, previous: { ...previous }, via } }));
  } catch (_) {}
  return true;
}

let _pressSeq = 0;

function _onInteract(e) {
  if (e.type === 'pointerdown') _pressSeq++;
  const pane = paneFor(e.target);
  if (!pane) return;
  setFocus(pane, e.type === 'pointerdown' ? 'interact' : _via(pane.id));
  if (e.type === 'pointerdown' && pane.id !== CHAT.id) _focusInside(e.target);
}

function _focusInside(target) {
  const win = target.closest?.(TOOL_WINDOW_SELECTOR);
  if (!win || target.closest('button, a[href], input, textarea, select, [tabindex], [contenteditable]')) return;
  const seq = _pressSeq;
  requestAnimationFrame(() => {
    if (seq !== _pressSeq || win.contains(document.activeElement)) return;
    import('./shell.js').then(m => { if (seq === _pressSeq) m.focusIntoWindow(win); }).catch(() => {});
  });
}

function _restoring(id) {
  const set = window.__odyWindowRestores;
  if (!(set instanceof Set) || !set.size) return false;
  return (TOOL_WINDOW_LAUNCHERS || []).some(w => set.has(w.key) && (w.el === id || _windowId(w) === id));
}
function _via(id) {
  if (id && _restoring(id)) return 'window';
  return navigator.userActivation?.isActive === false ? 'window' : 'interact';
}

const _shown = (el) => isWindowShown(el);

function _topOpenWindow() {
  let best = null;
  let bestZ = -Infinity;
  document.querySelectorAll(TOOL_WINDOW_SELECTOR).forEach(el => {
    if (!_shown(el) || el.classList.contains('layout-tab-hidden')) return;
    const z = parseInt(getComputedStyle(el).zIndex, 10) || 0;
    if (z >= bestZ) { bestZ = z; best = el; }
  });
  return best ? paneFor(best) : null;
}

function _windowId(w) { return w.chip || w.el; }

function _onWindowState(e) {
  const d = e.detail || {};
  const w = (TOOL_WINDOW_LAUNCHERS || []).find(x => x.key === d.id);
  if (!w) return;
  const id = _windowId(w);
  if (d.state === 'open') {
    const el = document.getElementById(w.el);
    const pane = id === 'todos-modal' ? paneFor(el) : null;
    setFocus(pane || { id, label: _label(id, el) }, _via(id));
  } else if (_current.id === id || (id === 'todos-modal' && _current.id === 'calendar-modal')) {
    setFocus(_topOpenWindow() || { ...CHAT }, _via());
  }
}

function _watchSettings() {
  const el = document.getElementById('settings-modal');
  if (!el) return;
  let was = _shown(el);
  new MutationObserver(() => {
    const now = _shown(el);
    if (now === was) return;
    was = now;
    if (now) setFocus({ id: 'settings-modal', label: _label('settings-modal', el) }, _via());
    else if (_current.id === 'settings-modal') setFocus(_topOpenWindow() || { ...CHAT }, _via());
  }).observe(el, { attributes: true, attributeFilter: ['class', 'style'] });
}

function _start() {
  _watchSettings();
  document.addEventListener('pointerdown', _onInteract, true);
  document.addEventListener('focusin', _onInteract, true);
  window.addEventListener('outis:tool-window-state', _onWindowState, true);
}

const appFocus = { current, paneFor, setFocus };
if (typeof window !== 'undefined') {
  window.appFocus = appFocus;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _start);
  else _start();
}

export default appFocus;
