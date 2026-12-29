/** in-app Back / Forward via browser history. Step kinds: 'window', 'chat', 'view' (in-window views,
 * ui/window/viewHistory.js), custom via on(kind, {back, forward}) + push(). One stack for all windows. Entries
 * carry {__oh: 1, idx, step}; steps persisted in session storage. */

import * as Modals from '../window/modalManager.js';
import { session } from './storage.js';
import { TOOL_WINDOW_LAUNCHERS, stateOf as toolWindowState } from '../window/toolWindowButtons.js';
import { resetView, restoreView, viewOpen } from '../window/viewHistory.js';
import { openWindow } from '../window/registry.js';
import { openSettingsPage } from '../../settings/toolSettings.js';

const STORE_KEY = 'outis.appHistory.v1';
const MAX_STEPS = 200;
const READY_DELAY_MS = 1500;
const EXPECT_MS = 4000;

const _steps = new Map();
const _handlers = new Map();
const _expectOpen = new Map();
const _lastWin = new Map();
let _idx = 0;
let _top = 0;
let _applying = false;
let _ready = false;
let _adopted = null;
let _expectBlank = 0;  // Back / Forward opens the new chat

const SETTINGS = { key: 'settings', el: 'settings-modal', buttons: [], close: '#settings-modal .close-btn' };

function _windowDef(key) {
  if (key === SETTINGS.key) return SETTINGS;
  return (TOOL_WINDOW_LAUNCHERS || []).find(w => w.key === key) || null;
}

function _settingsState() {
  const el = document.getElementById(SETTINGS.el);
  if (!el || el.classList.contains('hidden')) return 'closed';
  const cs = getComputedStyle(el);
  return cs.display === 'none' || cs.visibility === 'hidden' ? 'closed' : 'open';
}

function _windowState(key) {
  if (key === SETTINGS.key) return _settingsState();
  try { return toolWindowState(key); } catch (_) { return 'closed'; }
}


function _isOurs(state) { return !!(state && typeof state === 'object' && state.__oh === 1); }

function _save() {
  const out = {};
  for (const [k, v] of _steps) out[k] = v;
  session.setJSON(STORE_KEY, { top: _top, steps: out });
}

function _load() {
  const raw = session.getJSON(STORE_KEY, null);
  if (!raw || typeof raw !== 'object') return;
  const steps = raw.steps && typeof raw.steps === 'object' ? raw.steps : {};
  for (const [k, v] of Object.entries(steps)) {
    const i = parseInt(k, 10);
    if (Number.isFinite(i) && v && typeof v === 'object') _steps.set(i, v);
  }
  if (Number.isFinite(raw.top)) _top = raw.top;
}

function _prune() {
  for (const k of _steps.keys()) {
    if (k > _top || k < _idx - MAX_STEPS) _steps.delete(k);
  }
}

const _origReplace = history.replaceState.bind(history);
const _origPush = history.pushState.bind(history);
history.replaceState = function (state, title, url) {
  if (state == null && _isOurs(history.state)) state = history.state;
  return _origReplace(state, title, url);
};

function _marker(step) {
  return { __oh: 1, idx: _idx, step: step || null };
}


function _sameStep(a, b) {
  try { return JSON.stringify(a) === JSON.stringify(b); } catch (_) { return false; }
}

function _stepIsStale(step) {
  if (!step) return true;
  if (step.kind === 'window') return _windowState(step.key) !== 'open';
  return false;
}

function _viewWindowOpen(key) {
  return viewOpen(key, k => !_windowDef(k) || _windowState(k) === 'open');
}

/**
 * Record in-app step; `step.kind` picks Back/Forward handler.
 * opts.replace: update current entry. opts.url: entry URL (default current).
 */
export function push(step, opts = {}) {
  if (!step || typeof step !== 'object' || !step.kind) return false;
  if (_applying) return false;
  const url = opts.url || window.location.href;
  const cur = _steps.get(_idx);
  if (_idx > 0 && _sameStep(cur, step)) return false;
  const replace = !!opts.replace || (_idx > 0 && step.kind === 'window' && _stepIsStale(cur));
  if (replace && _idx > 0) {
    _steps.set(_idx, step);
    _origReplace(_marker(step), '', url);
  } else {
    _idx += 1;
    _top = _idx;
    _steps.set(_idx, step);
    _origPush(_marker(step), '', url);
  }
  _prune();
  _save();
  return true;
}

/** viewHistory.js entry: view steps only after start, in an open window. */
export function pushStep(step) {
  if (!step || step.kind !== 'view' || !_ready || _applying) return false;
  if (!_viewWindowOpen(step.key)) return false;
  return push(step);
}

/** viewHistory.replaceView: current view step of `key` now ends at `to`. */
export function replaceTopView(key, to) {
  const cur = _steps.get(_idx);
  if (!cur || cur.kind !== 'view' || cur.key !== key) return false;
  cur.to = to;
  _origReplace(_marker(cur), '', window.location.href);
  _save();
  return true;
}

export function on(kind, handlers) {
  if (!kind || !handlers) return;
  _handlers.set(kind, handlers);
}

/** Called by sessions.js on chat switch; '' = the new chat. */
export function chatSwitched(from, to, url) {
  from = from || '';
  to = to || '';
  if (from === to || _applying || !_ready) return false;
  if (!to && _expectBlank > Date.now()) { _expectBlank = 0; return false; }
  const base = window.location.pathname + window.location.search;
  const step = { kind: 'chat', from, to };
  const adopted = _adopted;
  _adopted = null;
  const st = history.state;
  if (adopted && adopted.idx === _idx && adopted.hash === '#' + to && window.location.hash === '#' + to
      && _isOurs(st) && st.idx === _idx && !st.step) {
    _idx += 1;
    _top = _idx;
    _steps.set(_idx, step);
    _origReplace(_marker(step), '', url ? base + url : window.location.href);
    _prune();
    _save();
    return true;
  }
  return push(step, { url: url ? base + url : to ? undefined : base });
}

/** The new chat got its id. */
export function chatCreated(id) {
  const cur = _steps.get(_idx);
  if (!cur || cur.kind !== 'chat' || cur.to) return;
  cur.to = id;
  _origReplace(_marker(cur), '', window.location.href);
  _save();
}


function _clickFirst(ids) {
  for (const id of ids || []) {
    const b = document.getElementById(id);
    if (b) { b.click(); return true; }
  }
  return false;
}

function _closeWindow(w, step) {
  if (_windowState(w.key) !== 'open') return false;
  const closer = w.close ? document.querySelector(w.close) : null;
  if (closer) { closer.click(); return true; }
  return _clickFirst(w.buttons);
}

function _openWindow(w) {
  const st = _windowState(w.key);
  if (st === 'open') return false;
  _expectOpen.set(w.key, Date.now() + EXPECT_MS);
  const chip = w.chip || w.el;
  if (st === 'minimized' && Modals.isMinimized(chip)) return Modals.restore(chip);
  if (w.key === SETTINGS.key) return openSettingsPage();
  return openWindow(w.key);
}

function _currentChat() {
  try {
    const sm = window.sessionModule;
    if (sm?.getCurrentSessionId) return sm.getCurrentSessionId();
  } catch (_) {}
  return window.__outisLastSelectedSessionId || null;
}

function _selectChat(id) {
  const sm = window.sessionModule;
  if (!id || !sm?.selectSession || _currentChat() === id) return false;
  try {
    const list = sm.getSessions ? sm.getSessions() : null;
    if (Array.isArray(list) && !list.some(s => s.id === id && !s.archived)) return false;
  } catch (_) {}
  sm.selectSession(id);
  return true;
}

function _openNewChat() {
  if (!_currentChat() || !window.newChat) return false;
  _expectBlank = Date.now() + EXPECT_MS;
  window.newChat({ carryDocument: false, focus: false });
  return true;
}

on('window', {
  back(step) { const w = _windowDef(step.key); return w ? _closeWindow(w, step) : false; },
  forward(step) { const w = _windowDef(step.key); return w ? _openWindow(w) : false; },
});
on('view', {
  back(step) { return _viewWindowOpen(step.key) ? restoreView(step.key, step.from) : false; },
  forward(step) { return _viewWindowOpen(step.key) ? restoreView(step.key, step.to) : false; },
});
on('chat', {
  back(step) { return step.from ? _selectChat(step.from) : _openNewChat(); },
  forward(step) { return step.to ? _selectChat(step.to) : _openNewChat(); },
});

function _apply(step, dir) {
  const h = step && _handlers.get(step.kind);
  const fn = h && h[dir];
  if (typeof fn !== 'function') return false;
  _applying = true;
  try { return fn(step) !== false; } catch (e) { console.warn('appHistory', dir, e); return false; } finally { _applying = false; }
}


function _onPopState(e) {
  const st = e.state;
  if (!_isOurs(st)) {
    _top = _idx;
    _origReplace(_marker(null), '', window.location.href);
    _adopted = { idx: _idx, hash: window.location.hash };
    _prune();
    _save();
    return;
  }
  const target = st.idx;
  if (!Number.isFinite(target) || target === _idx) return;
  if (st.step && !_steps.has(target)) _steps.set(target, st.step);
  let changed = false;
  if (target < _idx) {
    for (let i = _idx; i > target; i--) changed = _apply(_steps.get(i), 'back') || changed;
    _idx = target;
    if (!changed && _idx > 0) { history.back(); return; }
  } else {
    for (let i = _idx + 1; i <= target; i++) changed = _apply(_steps.get(i), 'forward') || changed;
    _idx = target;
    if (!changed && _idx < _top) { history.forward(); return; }
  }
  _save();
}


function _onWindowState(key, state) {
  const prev = _lastWin.get(key);
  _lastWin.set(key, state);
  if (state === 'closed') resetView(key);
  if (state !== 'open' || prev === 'open') return;
  const deadline = _expectOpen.get(key);
  if (deadline) {
    _expectOpen.delete(key);
    if (deadline >= Date.now()) return;
  }
  // ui/window/chrome.js reload reopens never Back steps.
  const restores = window.__odyWindowRestores;
  if (restores instanceof Set && restores.has(key)) { restores.delete(key); return; }
  if (!_ready) return;
  push({ kind: 'window', key, from: prev === 'minimized' ? 'minimized' : 'closed' });
}

function _watchSettings() {
  const el = document.getElementById(SETTINGS.el);
  if (!el) return;
  _lastWin.set(SETTINGS.key, _settingsState());
  new MutationObserver(() => {
    const st = _settingsState();
    if (st !== _lastWin.get(SETTINGS.key)) _onWindowState(SETTINGS.key, st);
  }).observe(el, { attributes: true, attributeFilter: ['class', 'style'] });
}

function _start() {
  _load();
  if (_isOurs(history.state) && Number.isFinite(history.state.idx)) {
    _idx = history.state.idx;
    if (history.state.step) _steps.set(_idx, history.state.step);
    if (_top < _idx) _top = _idx;
  } else {
    _idx = 0;
    _top = 0;
    _steps.clear();
    _origReplace(_marker(null), '', window.location.href);
    _save();
  }
  for (const w of TOOL_WINDOW_LAUNCHERS || []) _lastWin.set(w.key, _windowState(w.key));
  window.addEventListener('outis:tool-window-state', (e) => {
    const d = e.detail || {};
    if (d.id) _onWindowState(d.id, d.state);
  });
  _watchSettings();
  window.addEventListener('popstate', _onPopState);
  setTimeout(() => { _ready = true; }, READY_DELAY_MS);
}

/** Test / debug view of stack. */
export function debugState() {
  return { idx: _idx, top: _top, ready: _ready, steps: Object.fromEntries(_steps) };
}

// Mouse Back / Forward (buttons 3 / 4) belong to history: app handlers never see them. Opt-out:
// [data-own-nav-buttons] on an element that uses them itself.
function _guardNavButtons(e) {
  if (e.button !== 3 && e.button !== 4) return;
  if (e.target?.closest?.('[data-own-nav-buttons]')) return;
  e.stopImmediatePropagation();
}

const appHistory = { push, pushStep, replaceTopView, on, chatSwitched, chatCreated, debugState };
if (typeof window !== 'undefined') {
  window.appHistory = appHistory;
  for (const t of ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'auxclick']) {
    window.addEventListener(t, _guardNavButtons, true);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _start);
  else _start();
}

export default appHistory;
