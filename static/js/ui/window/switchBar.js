/** Window quick-switch bar (desktop). window.windowSwitchBar = { refresh, items, prefs, setPrefs, OPTIONS }. */

import { Z_LAYERS } from './toolWindowZOrder.js';
import { isCovered } from './toolWindowButtons.js';
import { windowByKey } from './registry.js';
import { icon as drawIcon } from '../widgets/icons.js';

const BAR_H = 32;
const REVEAL_PX = 6;
const HIDE_DELAY_MS = 700;
const DEFAULTS = Object.freeze({ on: true, space: 'reserve', show: 'hidden' });

export const OPTIONS = Object.freeze({
  space: [['reserve', 'Reserve space'], ['autohide', 'Auto-hide (slides in at the bottom edge)']],
  show: [['hidden', 'Only when a window is hidden'], ['always', 'Always (taskbar of open windows)']],
});

const _SVG = (name) => drawIcon(name, { size: 14 });
const ICON_MAIL = 'mail';
const ICON_THEME = 'palette';
const ICON_WINDOW = 'app-window';

const _CSS = `
.window-switch-bar {
  position: fixed;
  left: var(--ws-l, 0px);
  width: var(--ws-w, 100vw);
  bottom: 0;
  height: ${BAR_H}px;
  box-sizing: border-box;
  display: none;
  align-items: center;
  gap: 4px;
  padding: 0 8px;
  background: var(--panel, var(--bg));
  color: var(--fg);
  border-top: 1px solid var(--border);
  font-family: inherit;
  font-size: var(--text-sm);
  overflow-x: auto; overflow-y: hidden;
  scrollbar-width: none;
  transition: transform 160ms ease;
}
.window-switch-bar::-webkit-scrollbar { display: none; }
body.switch-bar-on .window-switch-bar { display: flex; }
body.switch-bar-autohide .window-switch-bar:not(.wsb-revealed) { transform: translateY(100%); }
.window-switch-bar .wsb-item {
  display: inline-flex; align-items: center; gap: 6px;
  flex: 0 1 auto; min-width: 0; max-width: 220px; height: 24px;
  padding: 0 10px;
  background: transparent;
  color: color-mix(in srgb, var(--fg) max(72%, var(--fg-min)), transparent);
  border: 1px solid transparent;
  border-radius: 999px;
  font: inherit; cursor: pointer;
}
.window-switch-bar .wsb-item svg { flex-shrink: 0; }
.window-switch-bar .wsb-label { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.window-switch-bar .wsb-item:hover { color: var(--fg); background: color-mix(in srgb, var(--fg) 10%, transparent); }
.window-switch-bar .wsb-item:focus-visible { outline: none; border-color: color-mix(in srgb, var(--fg) 45%, var(--border)); }
.window-switch-bar .wsb-item[aria-current="true"] {
  color: var(--fg);
  background: color-mix(in srgb, var(--fg) 12%, transparent);
  border-color: var(--border);
}
.window-switch-bar .wsb-item.wsb-hidden .wsb-label,
.window-switch-bar .wsb-item.wsb-background .wsb-label { font-style: italic; }
.window-switch-bar .wsb-item.wsb-background { opacity: 0.7; }
@media (min-width: 769px) {
  body.switch-bar-reserve .modal.tool-fullscreen > .modal-content {
    height: calc(var(--ws-full-h, 100vh) - var(--switch-bar-reserve, 0px)) !important;
  }
  body.switch-bar-reserve .chat-container { margin-bottom: var(--switch-bar-reserve, 0px); }
  body.switch-bar-on .chat-messenger {
    bottom: calc(16px + var(--switch-bar-clear, 0px));
    transition: bottom 160ms ease;
  }
  body.switch-bar-on #minimized-dock {
    bottom: calc(var(--composer-clearance, 12px) + var(--switch-bar-clear, 0px));
  }
}
@media (max-width: 768px) {
  .window-switch-bar { display: none !important; }
}
`;

let _bar = null;
let _queued = false;
let _revealed = false;
let _hideTimer = null;
let _hover = false;
let _lastSig = '';
const _order = new Map();
let _seq = 0;

function _isDesktop() { return window.innerWidth > 768; }

export function prefs() {
  try {
    const p = window.odyWindowLayout?.switchBar?.();
    if (p && typeof p === 'object') return { ...DEFAULTS, ...p };
  } catch (_) {}
  return { ...DEFAULTS };
}

export function setPrefs(patch) {
  try {
    if (window.odyWindowLayout?.setSwitchBar) return window.odyWindowLayout.setSwitchBar(patch);
  } catch (_) {}
  return prefs();
}

function _ensureStyles() {
  if (!document.head || document.getElementById('window-switch-bar-styles')) return;
  const st = document.createElement('style');
  st.id = 'window-switch-bar-styles';
  st.textContent = _CSS;
  document.head.appendChild(st);
}

function _ensureBar() {
  if (_bar && _bar.isConnected) return _bar;
  _bar = document.createElement('div');
  _bar.id = 'window-switch-bar';
  _bar.className = 'window-switch-bar';
  _bar.setAttribute('role', 'toolbar');
  _bar.setAttribute('aria-label', 'Open windows');
  _bar.style.zIndex = String(Z_LAYERS.SWITCH_BAR);
  _bar.addEventListener('click', (e) => {
    const btn = e.target.closest?.('.wsb-item');
    if (!btn || !btn.dataset.key) return;
    e.preventDefault();
    try { window.toolWindows?.focus?.(btn.dataset.key); } catch (_) {}
    _schedule();
  });
  _bar.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight' && e.key !== 'Home' && e.key !== 'End') return;
    const items = [..._bar.querySelectorAll('.wsb-item')];
    if (!items.length) return;
    const i = items.indexOf(document.activeElement);
    const n = e.key === 'Home' ? 0 : e.key === 'End' ? items.length - 1
      : (i < 0 ? 0 : (i + (e.key === 'ArrowRight' ? 1 : -1) + items.length) % items.length);
    e.preventDefault();
    items[n].focus();
  });
  _bar.addEventListener('pointerenter', () => { _hover = true; _reveal(true); });
  _bar.addEventListener('pointerleave', () => { _hover = false; _hideSoon(); });
  _bar.addEventListener('focusin', () => _reveal(true));
  _bar.addEventListener('focusout', (e) => {
    if (e.relatedTarget && _bar.contains(e.relatedTarget)) return;
    _hideSoon();
  });
  document.body.appendChild(_bar);
  return _bar;
}

/** Stacking frame for switcher key. */
function _frameOf(key) {
  const def = windowByKey(key);
  if (def && def.el) return document.getElementById(def.frame || def.el);
  return document.getElementById(key);
}

function _iconFor(key) {
  const def = windowByKey(key);
  if (def && def.icon) return _SVG(def.icon);
  if (key === 'theme') return _SVG(ICON_THEME);
  if (String(key).startsWith('email-reader-')) return _SVG(ICON_MAIL);
  return _SVG(ICON_WINDOW);
}

/** Bar items now, stable order; no DOM changes. */
export function items() {
  const tw = window.toolWindows;
  if (!tw || typeof tw.list !== 'function') return [];
  let all = [];
  try { all = tw.list() || []; } catch (_) { all = []; }
  const open = all.filter(w => w.state !== 'background');
  const fsZ = open.filter(w => w.state === 'fullscreen').map(w => w.z);
  const topFs = fsZ.length ? Math.max(...fsZ) : -Infinity;
  const frontKey = open.length ? open[0].key : null;
  const out = [];
  for (const w of all) {
    const fullscreen = w.state === 'fullscreen';
    let state = 'visible';
    let fsRelated = fullscreen;
    if (w.state === 'background') {
      state = 'background';
    } else if (w.key === frontKey) {
      state = 'current';
    } else {
      const frame = _frameOf(w.key);
      const covered = !!frame && isCovered(frame);
      const underFs = w.z < topFs;
      if (underFs && covered) fsRelated = true;
      if (covered && (fullscreen || underFs)) state = 'hidden';
    }
    if (!_order.has(w.key)) _order.set(w.key, ++_seq);
    out.push({ key: w.key, label: w.label || w.key, state, fullscreen, fsRelated });
  }
  return out.sort((a, b) => _order.get(a.key) - _order.get(b.key));
}

/** Buttons for mode; [] = bar hidden. */
function _visibleItems(p, list) {
  if (p.show === 'always') return list;
  if (!list.some(i => i.state === 'hidden')) return [];
  return list.filter(i => i.state === 'current' || i.fsRelated);
}

function _title(i) {
  if (i.state === 'current') return `${i.label} (in front)`;
  if (i.state === 'hidden') return `${i.label} (hidden${i.fullscreen ? ', fullscreen' : ' behind a fullscreen window'}): bring to front`;
  if (i.state === 'background') return `${i.label} (in the background): show`;
  return `${i.label}: bring to front`;
}

function _render(list) {
  const bar = _ensureBar();
  const sig = list.map(i => `${i.key}:${i.state}:${i.label}`).join('|');
  if (sig === _lastSig && bar.children.length === list.length) return;
  _lastSig = sig;
  const focusedKey = bar.contains(document.activeElement) ? document.activeElement.dataset.key : null;
  bar.replaceChildren(...list.map((i) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = `wsb-item wsb-${i.state}`;
    b.dataset.key = i.key;
    b.title = _title(i);
    if (i.state === 'current') b.setAttribute('aria-current', 'true');
    b.innerHTML = _iconFor(i.key) + '<span class="wsb-label"></span>';
    b.lastChild.textContent = i.label;
    return b;
  }));
  if (focusedKey) bar.querySelector(`.wsb-item[data-key="${CSS.escape(focusedKey)}"]`)?.focus();
}

function _setVars(shown, p) {
  const root = document.documentElement.style;
  const body = document.body.classList;
  const reserve = shown && p.space === 'reserve';
  const auto = shown && p.space === 'autohide';
  const wasReserve = body.contains('switch-bar-reserve');
  const wasClear = root.getPropertyValue('--switch-bar-clear');
  body.toggle('switch-bar-on', shown);
  body.toggle('switch-bar-reserve', reserve);
  body.toggle('switch-bar-autohide', auto);
  if (!auto) { _revealed = false; _bar?.classList.remove('wsb-revealed'); }
  root.setProperty('--switch-bar-reserve', reserve ? `${BAR_H}px` : '0px');
  const clear = (reserve || (auto && _revealed)) ? `${BAR_H}px` : '0px';
  root.setProperty('--switch-bar-clear', clear);
  if (wasReserve !== reserve) {
    try { window.dispatchEvent(new Event('resize')); } catch (_) {}
  } else if (wasClear !== clear) {
    try { window.floatStack?.update?.(); } catch (_) {}
  }
}

function _update() {
  const p = prefs();
  if (!document.body) return;
  const list = (p.on && _isDesktop()) ? _visibleItems(p, items()) : [];
  const shown = list.length > 0;
  if (shown) _render(list);
  else if (_bar) { _bar.replaceChildren(); _lastSig = ''; }
  _setVars(shown, p);
}

function _schedule() {
  if (_queued) return;
  _queued = true;
  requestAnimationFrame(() => { _queued = false; _update(); });
}

export function refresh() { _update(); }

// ── Auto-hide ───────────────────────────────────────────────────

function _reveal(on) {
  if (!document.body.classList.contains('switch-bar-autohide')) return;
  if (_hideTimer) { clearTimeout(_hideTimer); _hideTimer = null; }
  if (_revealed === on) return;
  _revealed = on;
  _bar?.classList.toggle('wsb-revealed', on);
  document.documentElement.style.setProperty('--switch-bar-clear', on ? `${BAR_H}px` : '0px');
  try { window.floatStack?.update?.(); } catch (_) {}
}

function _hideSoon() {
  if (!_revealed) return;
  if (_hideTimer) clearTimeout(_hideTimer);
  _hideTimer = setTimeout(() => {
    _hideTimer = null;
    if (_hover || (_bar && _bar.contains(document.activeElement))) return;
    _reveal(false);
  }, HIDE_DELAY_MS);
}

function _onPointerMove(e) {
  if (!document.body.classList.contains('switch-bar-autohide')) return;
  if (e.clientY >= window.innerHeight - REVEAL_PX) {
    const r = _bar?.getBoundingClientRect();
    if (r && e.clientX >= r.left && e.clientX <= r.right) _reveal(true);
  } else if (_revealed && !_hideTimer && e.clientY < window.innerHeight - BAR_H) {
    _hover = false;
    _hideSoon();
  }
}

// ── Wiring ──────────────────────────────────────────────────────

function _start() {
  if (!document.body) { requestAnimationFrame(_start); return; }
  _ensureStyles();
  for (const ev of ['outis:tool-window-state', 'outis:modal-opened', 'outis:modal-state',
    'outis:window-raised', 'outis:window-layout-prefs', 'resize']) {
    window.addEventListener(ev, _schedule);
  }
  document.addEventListener('pointerup', () => setTimeout(_schedule, 0), true);
  document.addEventListener('pointermove', _onPointerMove, { passive: true });
  if (typeof MutationObserver !== 'undefined') {
    let was = document.body.classList.contains('tool-fs-active');
    new MutationObserver(() => {
      const now = document.body.classList.contains('tool-fs-active');
      if (now !== was) { was = now; _schedule(); }
    }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
    new MutationObserver(_schedule).observe(document.body, { childList: true });
  }
  _schedule();
}

if (typeof window !== 'undefined' && typeof document !== 'undefined') {
  window.windowSwitchBar = { refresh, items, prefs, setPrefs, OPTIONS };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _start);
  else _start();
}

export default { refresh, items, prefs, setPrefs, OPTIONS };
