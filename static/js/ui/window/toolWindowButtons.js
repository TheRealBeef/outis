/** Launchers mirror tool window state; second click closes. .tool-window-open window on screen
 * .tool-window-minimized held in background (hidden, state kept) aria-pressed true while open or minimized Emits
 * `outis:tool-window-state` ({ id, state }) on window. Click: closed → open; minimized → restore; partly covered
 * → front; fully visible → close. Phone: only covered → front. "+" buttons untouched. Key-based: any
 * `[data-window-key="<key>"]` control is painted and clicks through activate(key); plus the window's registry
 * `opener` control. */

import * as Modals from './modalManager.js';
import { raise as raiseWindow, TOOL_WINDOW_SELECTOR, isWindowShown } from './toolWindowZOrder.js';
import { elementWindows, launcherIds, openWindow } from './registry.js';

const WINDOWS = elementWindows().map(w => ({
  key: w.key, label: w.label, el: w.el, mode: w.mode, chip: w.chip, frame: w.frame,
  buttons: launcherIds(w), close: w.close ?? null,
}));

const _byButton = new Map();
for (const w of WINDOWS) for (const id of w.buttons) _byButton.set(id, w);
const _watchedIds = new Set(WINDOWS.flatMap(w => [w.el, w.frame].filter(Boolean)));
const _state = new Map();

const HINT = {
  open: 'Open: click to close (or bring it forward when covered)',
  minimized: 'In the background: click to show',
};

function _isDesktop() { return window.innerWidth > 768; }

const _shown = (el) => isWindowShown(el);

function _modeMatches(w, el) {
  if (!w.mode) return true;
  const mode = el?.dataset?.memoryMode || 'memory';
  return mode === w.mode;
}

function _computeState(w) {
  const el = document.getElementById(w.el);
  const chip = w.chip || w.el;
  let minimized = false;
  try { minimized = Modals.isMinimized(chip); } catch (_) {}
  if (!minimized && el && (el.classList.contains('modal-minimized') || el.classList.contains('minimized'))) minimized = true;
  if (minimized) return _modeMatches(w, el) ? 'minimized' : 'closed';
  if (_shown(el) && _modeMatches(w, el)) {
    if (w.frame && !_shown(document.getElementById(w.frame))) return 'closed';
    return 'open';
  }
  return 'closed';
}

function _controls(w) {
  const out = w.buttons.map(id => document.getElementById(id)).filter(Boolean);
  for (const el of document.querySelectorAll(`[data-window-key="${CSS.escape(w.key)}"]`)) if (!out.includes(el)) out.push(el);
  return out;
}

function _paint(w, st) {
  for (const btn of _controls(w)) {
    btn.classList.toggle('tool-window-open', st === 'open');
    btn.classList.toggle('tool-window-minimized', st === 'minimized');
    const announce = btn.tagName === 'BUTTON' || btn.getAttribute('role') === 'button';
    if (announce) btn.setAttribute('aria-pressed', st === 'closed' ? 'false' : 'true');
    if (!('twTitle' in btn.dataset)) btn.dataset.twTitle = btn.getAttribute('title') || '';
    const base = btn.dataset.twTitle;
    const hint = HINT[st];
    const title = hint ? (base ? `${base} (${hint})` : hint) : base;
    if (title) btn.setAttribute('title', title);
    else btn.removeAttribute('title');
  }
}

export function refresh() {
  for (const w of WINDOWS) {
    const st = _computeState(w);
    const prev = _state.get(w.key);
    _paint(w, st);
    if (prev === st) continue;
    _state.set(w.key, st);
    if (prev === undefined && st === 'closed') continue;
    try {
      window.dispatchEvent(new CustomEvent('outis:tool-window-state', { detail: { id: w.key, window: w.el, state: st } }));
    } catch (_) {}
    if (st === 'open' && prev !== undefined && prev !== 'open') _focusOpened(w);
  }
}

// user-opened window takes focus so first Escape closes it. User gestures only; load / agent opens keep focus.
const INTENT_MS = 3000;
let _intentAt = -Infinity;
function _noteIntent(e) {
  if (!e.isTrusted) return;
  if (e.type === 'keydown' && !(e.key === 'Enter' || e.ctrlKey || e.altKey || e.metaKey)) return;
  _intentAt = Date.now();
}
function _focusOpened(w) {
  if (Date.now() - _intentAt > INTENT_MS) return;
  const el = document.getElementById(w.el);
  if (!el) return;
  import('./shell.js').then(m => m.focusIntoWindow(el)).catch(() => {});
}

export function stateOf(key) {
  const w = WINDOWS.find(x => x.key === key);
  return w ? _computeState(w) : 'closed';
}

let _queued = false;
function _schedule() {
  if (_queued) return;
  _queued = true;
  requestAnimationFrame(() => { _queued = false; refresh(); });
}


function _frameOf(w) {
  return document.getElementById(w.frame || w.el);
}

function _contentRect(el) {
  const c = el.querySelector?.('.modal-content') || el;
  const r = c.getBoundingClientRect();
  return r.width > 0 && r.height > 0 ? r : null;
}

function _z(el) {
  const z = parseInt(getComputedStyle(el).zIndex, 10);
  return Number.isFinite(z) ? z : 0;
}

/** True when another tool window hides a real part of this one. */
export function isCovered(frame) {
  if (!frame) return false;
  if (frame.classList?.contains('layout-tab-hidden')) return true;
  const mine = _contentRect(frame);
  if (!mine) return false;
  const myZ = _z(frame);
  const area = mine.width * mine.height;
  for (const other of document.querySelectorAll(TOOL_WINDOW_SELECTOR)) {
    if (other === frame || !_shown(other) || _z(other) <= myZ) continue;
    const r = _contentRect(other);
    if (!r) continue;
    const w = Math.min(mine.right, r.right) - Math.max(mine.left, r.left);
    const h = Math.min(mine.bottom, r.bottom) - Math.max(mine.top, r.top);
    if (w > 0 && h > 0 && (w * h) / area > 0.05) return true;
  }
  return false;
}

function _bringToFront(frame) { raiseWindow(frame); }

let _kbdTarget = null;
function _onKeydown(e) {
  if (e.key !== 'Enter' && e.key !== ' ') return;
  _kbdTarget = e.target;
  setTimeout(() => { _kbdTarget = null; }, 0);
}

function _onClick(e) {
  const t = e.target;
  if (!t || !t.closest) return;
  if (t.closest('.list-item-plus-btn')) return;
  if (_onKeyControl(e)) return;
  let btn = null;
  for (let n = t; n && n !== document.body; n = n.parentElement) {
    if (n.id && _byButton.has(n.id)) { btn = n; break; }
  }
  if (!btn) return;
  if (!e.isTrusted && !(_kbdTarget && btn.contains(_kbdTarget))) return;
  _kbdTarget = null;
  const w = _byButton.get(btn.id);
  if (document.getElementById(w.el)?.querySelector?.(':scope > .modal-content.modal-closing')) return;
  const st = _computeState(w);
  if (st === 'closed') return;
  if (st === 'minimized') {
    const chip = w.chip || w.el;
    if (Modals.isMinimized(chip)) {
      e.stopImmediatePropagation();
      e.preventDefault();
      Modals.restore(chip);
      _schedule();
    }
    return;
  }
  const frame = _frameOf(w);
  if (!_isDesktop()) {
    if (!isCovered(frame)) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    _bringToFront(frame);
    _schedule();
    return;
  }
  e.stopImmediatePropagation();
  e.preventDefault();
  if (isCovered(frame)) {
    _bringToFront(frame);
    return;
  }
  _closeWindow(w);
}

function _closeWindow(w) {
  const closer = w.close ? document.querySelector(w.close) : null;
  if (closer) closer.click();
  else openWindow(w.key, { toggle: true });
  _schedule();
}

/** The launcher rule by window key. Closed → open; minimized → restore; covered → front; fully visible → close
 * (phone: open stays open). Returns the state acted on. */
export function activate(key) {
  const w = WINDOWS.find(x => x.key === key);
  if (!w) return openWindow(key, { toggle: true }) ? 'closed' : null;
  if (document.getElementById(w.el)?.querySelector?.(':scope > .modal-content.modal-closing')) return null;
  const st = _computeState(w);
  if (st === 'closed') { openWindow(key); _schedule(); return st; }
  if (st === 'minimized') {
    const chip = w.chip || w.el;
    if (Modals.isMinimized(chip)) Modals.restore(chip);
    else openWindow(key);
    _schedule();
    return st;
  }
  const frame = _frameOf(w);
  if (isCovered(frame)) { _bringToFront(frame); _schedule(); return st; }
  if (_isDesktop()) _closeWindow(w);
  return st;
}

function _onKeyControl(e) {
  const ctl = e.target?.closest?.('[data-window-key]');
  if (!ctl || ctl.disabled) return false;
  e.stopImmediatePropagation();
  e.preventDefault();
  if (ctl.id === 'top-inbox' && window.messagesModule?.bellFromMessages()) return true;
  activate(ctl.dataset.windowKey);
  return true;
}


function _relevant(node) {
  if (!node || node.nodeType !== 1) return false;
  if (node.id && _watchedIds.has(node.id)) return true;
  return !!(node.matches && node.matches('.chat-container, [data-window-key]'));
}

function _start() {
  if (!document.body) { requestAnimationFrame(_start); return; }
  const mo = new MutationObserver((records) => {
    for (const r of records) {
      if (r.type === 'attributes') {
        if (_relevant(r.target)) { _schedule(); return; }
      } else {
        for (const n of r.addedNodes) if (_relevant(n)) { _schedule(); return; }
        for (const n of r.removedNodes) if (_relevant(n)) { _schedule(); return; }
      }
    }
  });
  mo.observe(document.body, {
    attributes: true, subtree: true, childList: true,
    attributeFilter: ['class', 'style', 'hidden', 'data-memory-mode'],
  });
  window.addEventListener('outis:modal-opened', _schedule);
  window.addEventListener('outis:modal-state', _schedule);
  window.addEventListener('resize', _schedule);
  window.addEventListener('click', _onClick, true);
  window.addEventListener('keydown', _onKeydown, true);
  window.addEventListener('keydown', _noteIntent, true);
  window.addEventListener('pointerdown', _noteIntent, true);
  refresh();
}

if (typeof document !== 'undefined' && typeof MutationObserver !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _start);
  else _start();
}

export const TOOL_WINDOW_LAUNCHERS = WINDOWS;
