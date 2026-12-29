/** Layout for floaters not anchored to composer. Bottom-right stack clears visible obstacles; hints call
 * placeClear(). window.floatStack = { layer, update, obstacles, placeClear, chatGutters }. */

import { Z_LAYERS } from './toolWindowZOrder.js';
import { clamp } from '../widgets/placement.js';
import { workspaceRect } from './freeArea.js';

const EDGE = 16;
const EDGE_PHONE = 8;
const GAP = 8;
const MIN_ROOM = 140;
const PHONE_MAX = 600;
const TICK_MS = 400;

let _stack = null;
let _timer = null;
let _started = false;

function _phone() { return window.innerWidth <= PHONE_MAX; }

function _keyboardInset() {
  const vv = window.visualViewport;
  if (!vv) return 0;
  if (Math.abs((vv.scale || 1) - 1) > 0.01) return 0;
  return Math.max(0, Math.round(window.innerHeight - (vv.offsetTop + vv.height)));
}

function _rect(el) {
  if (!el || !el.isConnected || el.closest('[hidden]')) return null;
  const cs = getComputedStyle(el);
  if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return null;
  const r = el.getBoundingClientRect();
  if (!r.width || !r.height) return null;
  return r;
}

function _ignored(node) {
  return !!node.closest?.('#float-stack, #toast, .tour-hint');
}

/** True when `el` itself shows at some sample point. */
function _seen(el, r) {
  const vw = window.innerWidth, vh = window.innerHeight;
  const pts = [[(r.left + r.right) / 2, (r.top + r.bottom) / 2], [r.left + 6, r.top + 6],
    [r.right - 6, r.top + 6], [r.left + 6, r.bottom - 6], [r.right - 6, r.bottom - 6]];
  for (const [x, y] of pts) {
    if (x < 0 || y < 0 || x >= vw || y >= vh) continue;
    const top = document.elementsFromPoint(x, y).find(n => !_ignored(n));
    if (top && (top === el || el.contains(top))) return true;
  }
  return false;
}

/** Visible floaters the stack and hints must not cover. */
export function obstacles() {
  const out = [];
  const push = (el, name, check = true) => {
    const r = _rect(el);
    if (r && (!check || _seen(el, r))) out.push({ name, el, rect: r });
  };
  document.querySelectorAll('.chat-input-bar').forEach(el => push(el, 'composer'));
  document.querySelectorAll('.composer-overlay .lookout-avatar').forEach(el => push(el, 'cow'));
  document.querySelectorAll('.composer-overlay #scroll-bottom-btn.show').forEach(el => push(el, 'scroll'));
  if (document.body.classList.contains('chat-messenger-on')) push(document.getElementById('chat-messenger'), 'messenger', false);
  if (document.body.classList.contains('switch-bar-on')) push(document.getElementById('window-switch-bar'), 'switch-bar', false);
  try {
    const r = window.odyDockAreas?.bottomRect?.();
    if (r) out.push({ name: 'dock-bottom', el: null, rect: r });
  } catch (_) {}
  const pane = document.getElementById('lookout-pane');
  if (pane && !pane.classList.contains('lookout-pane-docked')) push(pane, 'lookout-pane', false);
  return out;
}

/** Free room left/right of chat column down to composer; null on phone or chat hidden. { left: {x0, x1, width},
 * right: {x0, x1, width}, top, bottom, column }. */
export function chatGutters() {
  if (typeof window === 'undefined' || window.innerWidth <= 768) return null;
  if (document.body.classList.contains('chat-messenger-on')) return null;
  const box = document.getElementById('chat-container');
  const bar = box?.querySelector(':scope > .chat-input-bar');
  const c = _rect(box);
  const b = _rect(bar);
  if (!c || !b || !b.width || !_seen(bar, b)) return null;
  const ws = workspaceRect();
  const cl = Math.max(c.left, ws.left);
  const cr = Math.min(c.right, ws.left + ws.width);
  const x0 = Math.min(b.left, cl);
  const x1 = Math.max(b.right, cr);
  return {
    left: { x0, x1: b.left, width: Math.max(0, b.left - x0) },
    right: { x0: b.right, x1, width: Math.max(0, x1 - b.right) },
    top: c.top, bottom: b.bottom, column: b,
  };
}

function _columnsMeet(a, b) { return a.left < b.right && b.left < a.right; }

/** Bottom offset (px) clearing obstacles sharing columns with `span`. */
function _clearance(span, base, list) {
  let bottom = base;
  const vh = window.innerHeight;
  for (const o of list) {
    if (!_columnsMeet(span, o.rect)) continue;
    const need = Math.round(vh - o.rect.top + GAP);
    if (vh - need - EDGE < MIN_ROOM) continue;
    bottom = Math.max(bottom, need);
  }
  return bottom;
}

/** Room taken at right edge: icon rail and docks, messenger popup column, docked Lookout. */
function _rightInset() {
  const vw = window.innerWidth;
  if (_phone()) return 0;
  const ws = workspaceRect();
  let inset = Math.max(0, Math.round(vw - ws.left - ws.width));
  if (document.body.classList.contains('chat-messenger-on')) {
    const r = _rect(document.getElementById('chat-messenger'));
    if (r && r.left > 0) inset = Math.max(inset, Math.round(vw - r.right - EDGE));
  }
  const pane = document.getElementById('lookout-pane');
  if (pane && pane.classList.contains('lookout-pane-docked')) {
    const r = _rect(pane);
    if (r) inset = Math.max(inset, Math.round(vw - r.left));
  }
  return inset;
}


const CLEAR_BASE = 16;
const CLEAR_CLASS = 'float-clear';
const TOOL_ROOTS = '.modal-content';
const FLOATER_SEL = '#chat-messenger, #float-stack, #lookout-pane, .tour-hint, #toast';
let _cleared = new Set();

/** Clearance floaters: messenger popup, stack, floating Lookout. Rects only. */
function _floaters() {
  const out = [];
  if (document.body.classList.contains('chat-messenger-on')) {
    const r = _rect(document.getElementById('chat-messenger'));
    if (r) out.push(r);
  }
  if (_stack && _stack.isConnected && _stack.children.length) {
    const r = _rect(_stack);
    if (r) out.push(r);
  }
  const pane = document.getElementById('lookout-pane');
  if (pane && !pane.classList.contains('lookout-pane-docked')) {
    const r = _rect(pane);
    if (r) out.push(r);
  }
  if (document.body.classList.contains('switch-bar-on')) {
    const r = _rect(document.getElementById('window-switch-bar'));
    if (r && r.top < window.innerHeight - 1) out.push(r);
  }
  return out;
}

function _scrolls(el) {
  const oy = getComputedStyle(el).overflowY;
  return oy === 'auto' || oy === 'scroll';
}

function _under(x, y) {
  const hit = document.elementsFromPoint(x, y).find(n => !n.closest?.(FLOATER_SEL));
  return hit?.closest?.(TOOL_ROOTS) ? hit : null;
}

/** Room `el` gives up now. */
function _padOf(el) {
  return el.classList.contains(CLEAR_CLASS) ? parseFloat(getComputedStyle(el).paddingBottom) || 0 : 0;
}

const _judged = new WeakMap();  // body -> { key, room }
const _REPLACED = new Set(['CANVAS', 'IFRAME', 'VIDEO', 'IMG', 'OBJECT', 'EMBED']);

/** Does padding `el` move what lies under the floater up? A view that fills the body (graph, page frame) would only
 * be squashed. */
function _givesRoom(el, need, pts) {
  if (el.scrollHeight - _padOf(el) > el.clientHeight + 1) return true;
  const key = [need, el.clientHeight, el.scrollHeight, [...el.children].map(c => (c.offsetHeight ? 1 : 0)).join('')].join('|');
  const known = _judged.get(el);
  if (known?.key === key) return known.room;
  const had = el.classList.contains(CLEAR_CLASS), top = el.scrollTop, was = el.style.getPropertyValue('--float-clearance');
  el.classList.remove(CLEAR_CLASS);
  const hits = pts.map(([x, y]) => _under(x, y)).map(n => (n && _REPLACED.has(n.tagName) ? n.parentElement : n))
    .filter(n => n && n !== el && el.contains(n));
  const before = hits.map(n => n.getBoundingClientRect().height);
  el.style.setProperty('--float-clearance', `${need}px`);
  el.classList.add(CLEAR_CLASS);
  const room = hits.some((n, i) => n.getBoundingClientRect().height > before[i] - 1);
  el.classList.toggle(CLEAR_CLASS, had);
  if (had) el.style.setProperty('--float-clearance', was); else el.style.removeProperty('--float-clearance');
  if (el.scrollTop !== top) el.scrollTop = top;
  _judged.set(el, { key, room });
  return room;
}

/** Scroll body under (x, y) needing room; tool windows only. */
function _bodyAt(x, y) {
  const hit = _under(x, y);
  if (!hit) return null;
  let first = null;
  let over = null;
  for (let el = hit; el && el !== document.body; el = el.parentElement) {
    if (!el.closest(TOOL_ROOTS)) break;
    if (!_scrolls(el)) continue;
    if (!first) first = el;
    if (!over && el.scrollHeight - _padOf(el) > el.clientHeight + 1) over = el;
  }
  return over || first;
}

function _updateClearance() {
  const vh = window.innerHeight;
  const vw = window.innerWidth;
  const found = new Map();
  let root = CLEAR_BASE;
  for (const r of _floaters()) {
    const need = Math.max(CLEAR_BASE, Math.round(vh - r.top + GAP));
    root = Math.max(root, need);
    const y1 = Math.min(vh - 1, r.top + 4);
    const y2 = Math.min(vh - 1, (r.top + r.bottom) / 2);
    const xs = [r.left + 6, (r.left + r.right) / 2, r.right - 6].map(x => clamp(x, 0, vw - 1));
    const pts = [y1, y2].flatMap(y => xs.map(x => [x, y]));
    for (const el of new Set(pts.map(([x, y]) => _bodyAt(x, y)))) {
      if (el && _givesRoom(el, need, pts)) found.set(el, Math.max(found.get(el) || 0, need));
    }
  }
  document.documentElement.style.setProperty('--float-clearance', `${root}px`);
  for (const el of _cleared) {
    if (!found.has(el)) {
      el.classList.remove(CLEAR_CLASS);
      el.style.removeProperty('--float-clearance');
    }
  }
  for (const [el, need] of found) {
    el.classList.add(CLEAR_CLASS);
    const v = `${need}px`;
    if (el.style.getPropertyValue('--float-clearance') !== v) el.style.setProperty('--float-clearance', v);
  }
  _cleared = new Set(found.keys());
}

/** Lay out stack and Lookout popup now. */
export function update() {
  _wake();
  _layout();
  _updateClearance();
}

function _layout() {
  const kb = _keyboardInset();
  const phone = _phone();
  const edge = phone ? EDGE_PHONE : EDGE;
  const pane = document.getElementById('lookout-pane');
  const paneFloats = pane && !pane.hidden && !pane.classList.contains('lookout-pane-docked');
  const stackUp = _stack && _stack.isConnected && _stack.children.length;
  if (!paneFloats && !stackUp) return;
  const list = obstacles();

  if (paneFloats) {
    const r = _rect(pane);
    const others = list.filter(o => o.name === 'messenger' || o.name === 'switch-bar');
    const base = (window.innerWidth <= 768 ? 0 : EDGE) + kb;
    const bottom = r ? _clearance(r, base, others) : base;
    pane.style.setProperty('--float-pane-bottom', `${bottom}px`);
  }

  if (!stackUp) return;
  _stack.style.setProperty('--float-stack-right', `${edge + _rightInset()}px`);
  const span = _stack.getBoundingClientRect();
  const bottom = _clearance(span, edge + kb, list.filter(o => !_stack.contains(o.el)));
  _stack.style.setProperty('--float-stack-bottom', `${bottom}px`);
}

function _busy() {
  if (_stack && _stack.isConnected && _stack.children.length) return true;
  if (document.body.classList.contains('chat-messenger-on')) return true;
  const pane = document.getElementById('lookout-pane');
  return !!(pane && !pane.hidden && !pane.classList.contains('lookout-pane-docked'));
}

function _tick() {
  if (!_busy()) {
    clearInterval(_timer);
    _timer = null;
    _updateClearance();
    return;
  }
  update();
}

function _wake() {
  if (!_timer && _started && _busy()) _timer = setInterval(_tick, TICK_MS);
}

/** Test helper: tick running. */
export function ticking() { return !!_timer; }

/** Bottom-right column; adds `className`; z above open windows. */
export function layer(className = '') {
  if (!_stack || !_stack.isConnected) {
    _stack = document.getElementById('float-stack') || document.createElement('div');
    _stack.id = 'float-stack';
    _stack.classList.add('float-stack');
    document.body.appendChild(_stack);
  }
  if (!_stack._fsObserved && typeof MutationObserver !== 'undefined') {
    _stack._fsObserved = true;
    new MutationObserver(() => { _wake(); requestAnimationFrame(update); }).observe(_stack, { childList: true });
  }
  if (className) _stack.classList.add(...className.split(/\s+/).filter(Boolean));
  _stack.style.zIndex = String(Z_LAYERS.FLOAT_STACK);
  requestAnimationFrame(update);
  _wake();
  return _stack;
}

/** Move fixed floater (tour hint) up off obstacles when room above. */
export function placeClear(el) {
  if (!el) return;
  const list = obstacles();
  const stackR = _stack && _stack.children.length ? _rect(_stack) : null;
  if (stackR) list.push({ name: 'stack', el: _stack, rect: stackR });
  for (let i = 0; i < 4; i++) {
    const r = el.getBoundingClientRect();
    const hit = list.find(o => o.el !== el && !el.contains(o.el) && _columnsMeet(r, o.rect)
      && r.top < o.rect.bottom && o.rect.top < r.bottom);
    if (!hit) return;
    const top = Math.round(hit.rect.top - r.height - GAP);
    if (top < EDGE_PHONE) return;
    el.style.top = `${top}px`;
  }
}

function _start() {
  const kick = () => requestAnimationFrame(update);
  window.addEventListener('resize', kick);
  window.visualViewport?.addEventListener('resize', kick);
  window.visualViewport?.addEventListener('scroll', kick);
  if (typeof MutationObserver !== 'undefined' && document.body) {
    const _sig = () => `${document.body.classList.contains('chat-messenger-on')}:${document.body.classList.contains('switch-bar-on')}`;
    let wasOn = _sig();
    new MutationObserver(() => {
      const on = _sig();
      if (on === wasOn) return;
      wasOn = on;
      kick();
    }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
  }
  _started = true;
  _wake();
}

if (typeof window !== 'undefined') {
  window.floatStack = { layer, update, obstacles, placeClear, ticking, chatGutters };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _start);
  else _start();
}

export default { layer, update, obstacles, placeClear, chatGutters };
