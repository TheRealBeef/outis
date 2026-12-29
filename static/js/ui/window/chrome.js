/** Tool window chrome: fullscreen, messenger chat popup, open-windows switcher, close keeps state, reopen after
 * reload. */

import * as Modals from './modalManager.js';
import * as dockCols from './dockColumns.js?v=20261027b9';
import { TOOL_WINDOW_LAUNCHERS, stateOf as launcherState } from './toolWindowButtons.js';
import { raise as raiseWindow, Z_LAYERS, isWindowShown } from './toolWindowZOrder.js';
import { _matchesCombo, getKeybind } from '../boot/keyboardShortcuts.js?v=20261027b9';
import { registerEscapeLayer } from './escMenuStack.js';
import fileHandlerModule from '../../chat/fileHandler.js?v=20261027b9';
import uiModule from '../widgets/ui.js?v=20261027b9';
import * as freeArea from './freeArea.js';
import { icon } from '../widgets/icons.js';
import Storage from '../boot/storage.js';
import { clamp, clampLeft } from '../widgets/placement.js';

const FS_CLASS = 'tool-fullscreen';
const DEFAULT_FS_COMBO = 'ctrl+alt+enter';
const OPEN_KEY = 'outis-open-windows-v1';
const MESSENGER_KEY = 'outis-chat-messenger-v1';
const MAX_MESSAGES = 8;
const MAX_MESSAGES_PINNED = 30;
const COVER_SHARE = 0.34;
const PANE_GAP = 12;
const PANE_KEY_STEP = 24;
const MAX_SCAN = 40;
const RENDER_MS = 120;
const REOPEN_DELAY_MS = 700;
const RESTORE_SET_KEY = '__odyWindowRestores';
const RESTORE_GRACE_MS = 8000;
const RESTORE_TRIES_MS = [60, 450, 1400];

const ICON_ENTER = icon('maximize', { size: 13 });
const ICON_EXIT = icon('minimize', { size: 13 });
const ICON_CHAT = icon('message-circle', { size: 15 });
const ICON_UP = icon('chevron-up', { size: 13 });
const ICON_DOWN = icon('chevron-down', { size: 13 });
const ICON_OPEN = icon('external-link', { size: 13 });
const ICON_CLOSE = icon('x', { size: 13 });
const ICON_PIN = icon('pin', { size: 13 });
const ICON_SEND = icon('arrow-up', { size: 14 });

const _CSS = `
.tool-fs-btn {
  background: transparent;
  color: color-mix(in srgb, var(--fg) max(58%, var(--fg-min)), transparent);
  border: 1px solid transparent;
  cursor: pointer;
  width: 24px; height: 24px; padding: 0;
  margin: 0 4px 0 0;
  display: inline-flex; align-items: center; justify-content: center;
  border-radius: 999px; flex-shrink: 0; line-height: 1;
  transition: background 0.15s, color 0.15s;
}
.window-slot {
  display: inline-block; flex: 0 1 var(--control-h-sm, 24px); min-width: 0;   /* gives way in a narrow header */
  visibility: hidden; pointer-events: none; height: var(--control-h-sm, 24px);
}
.window-slot[data-slot="dock"] { margin-right: var(--space-2); }
.tool-fs-btn:hover, .tool-fs-btn[aria-pressed="true"] {
  background: color-mix(in srgb, var(--fg) 10%, transparent);
  border-color: color-mix(in srgb, var(--fg) 12%, transparent);
  color: var(--fg);
}
@media (min-width: 769px) {
  .modal.${FS_CLASS} > .modal-content,
  #doc-editor-pane.${FS_CLASS} {
    position: fixed !important;
    left: var(--ws-l, 0px) !important;
    top: var(--ws-t, 0px) !important;
    width: var(--ws-w, 100vw) !important;
    height: var(--ws-full-h, 100vh) !important;
    right: auto !important; bottom: auto !important;
    max-width: none !important; max-height: none !important; min-height: 0 !important;
    margin: 0 !important; transform: none !important;
    border-radius: 0 !important;
    animation: none !important;
  }
  .modal.${FS_CLASS} { background: transparent !important; }
}
@media (max-width: 768px) {
  .tool-fs-btn { display: none !important; }
  /* Small dialogs sit above the bar: no reserve */
  body.chat-messenger-on .modal:not(.hidden):not(.small-dialog-overlay) > .modal-content {
    padding-bottom: calc(var(--chat-messenger-bar-h, 44px) + env(safe-area-inset-bottom, 0px)) !important;
  }
}
.chat-messenger {
  position: fixed;
  display: none;
  flex-direction: column;
  font-family: inherit;
  color: var(--fg);
  font-size: var(--text-md);
  width: 340px;
  right: calc(100vw - var(--ws-l, 0px) - var(--ws-w, 100vw) + 16px);
  bottom: 16px;
}
body.chat-messenger-on .chat-messenger { display: flex; }
.chat-messenger .cm-bar {
  display: flex; align-items: center; gap: 8px;
  min-width: 0; width: 100%;
  padding: 8px 12px;
  background: var(--panel, var(--bg));
  color: var(--fg);
  border: 1px solid var(--border);
  border-radius: 999px;
  box-shadow: 0 6px 24px rgba(0, 0, 0, 0.35);
  cursor: pointer; font: inherit; text-align: left;
}
.chat-messenger .cm-bar:hover { border-color: color-mix(in srgb, var(--fg) 40%, var(--border)); }
.chat-messenger .cm-bar-title { font-weight: 600; flex-shrink: 0; }
.chat-messenger .cm-snippet {
  flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  color: color-mix(in srgb, var(--fg) max(65%, var(--fg-min)), transparent);
}
.chat-messenger .cm-dot {
  width: 8px; height: 8px; border-radius: 50%; background: var(--red); flex-shrink: 0;
  display: none;
}
.chat-messenger[data-unread="true"] .cm-dot { display: inline-block; }
.chat-messenger[data-streaming="true"] .cm-snippet { color: var(--fg); }
.chat-messenger .cm-panel {
  display: none; flex-direction: column; min-height: 0;
  background: var(--panel, var(--bg));
  border: 1px solid var(--border);
  border-radius: 12px;
  box-shadow: 0 10px 36px rgba(0, 0, 0, 0.45);
  overflow: hidden;
}
.chat-messenger[data-open="true"] .cm-panel { display: flex; }
.chat-messenger[data-open="true"] .cm-bar { display: none; }

.chat-messenger .cm-pill { position: relative; display: flex; }
.chat-messenger[data-open="true"] .cm-pill { display: none; }
.chat-messenger .cm-pill .cm-bar { padding-right: 40px; }
.chat-messenger .cm-pill .cm-bar-close { position: absolute; right: 6px; top: 50%; transform: translateY(-50%); }
.chat-messenger .cm-head {
  display: flex; align-items: center; gap: 6px;
  padding: 8px 8px 8px 12px;
  border-bottom: 1px solid var(--border);
}
.chat-messenger .cm-head-title { flex: 1; min-width: 0; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.chat-messenger .cm-icon-btn {
  background: transparent; border: 1px solid transparent; color: color-mix(in srgb, var(--fg) max(70%, var(--fg-min)), transparent);
  border-radius: 999px; height: 26px; min-width: 26px; padding: 0 6px;
  display: inline-flex; align-items: center; justify-content: center; gap: 4px;
  cursor: pointer; font: inherit; font-size: var(--text-sm);
}
.chat-messenger .cm-icon-btn:hover { color: var(--fg); background: color-mix(in srgb, var(--fg) 10%, transparent); }
.chat-messenger .cm-log {
  overflow-y: auto; max-height: min(340px, 45vh); min-height: 60px;
  padding: 8px 10px; display: flex; flex-direction: column; gap: 8px;
}
.chat-messenger .cm-msg { line-height: 1.45; white-space: pre-wrap; overflow-wrap: anywhere; }
.chat-messenger .cm-msg-role { display: block; font-size: var(--text-xs); color: color-mix(in srgb, var(--fg) max(55%, var(--fg-min)), transparent); margin-bottom: 2px; }
.chat-messenger .cm-msg-user {
  align-self: flex-end; max-width: 85%;
  background: color-mix(in srgb, var(--fg) 9%, transparent);
  border-radius: 10px; padding: 6px 9px;
}
.chat-messenger .cm-msg-ai { align-self: stretch; }
.chat-messenger .cm-msg-ai.cm-streaming .cm-msg-text::after {
  content: ''; display: inline-block; width: 6px; height: 6px; margin-left: 4px; border-radius: 50%;
  background: var(--red); vertical-align: middle; animation: cm-pulse 1s ease-in-out infinite;
}
@keyframes cm-pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.25; } }
.chat-messenger .cm-empty { color: color-mix(in srgb, var(--fg) max(55%, var(--fg-min)), transparent); padding: 6px 2px; }
.chat-messenger .cm-pending {
  padding: 4px 10px; font-size: var(--text-xs); border-top: 1px solid var(--border);
  color: color-mix(in srgb, var(--fg) max(60%, var(--fg-min)), transparent);
}
.chat-messenger .cm-pending[hidden], .chat-messenger .cm-msg-role[hidden] { display: none; }
.chat-messenger .cm-compose {
  display: flex; align-items: flex-end; gap: 6px;
  padding: 8px; border-top: 1px solid var(--border);
}
.chat-messenger .cm-input {
  flex: 1; min-width: 0; resize: none;
  max-height: 120px; min-height: 32px;
  background: var(--bg); color: var(--fg);
  border: 1px solid var(--border); border-radius: 8px;
  padding: 6px 8px; font: inherit; font-size: var(--text-md); line-height: 1.4;
}
.chat-messenger .cm-input:focus { outline: none; border-color: color-mix(in srgb, var(--fg) 45%, var(--border)); }
.chat-messenger .cm-send {
  width: 32px; height: 32px; border-radius: 8px; flex-shrink: 0;
  display: inline-flex; align-items: center; justify-content: center;
  background: var(--red); color: var(--bg); border: none; cursor: pointer;
}
.chat-messenger .cm-send:disabled { opacity: 0.45; cursor: default; }

.chat-messenger .cm-pin[aria-pressed="true"] { color: var(--fg); background: color-mix(in srgb, var(--fg) 12%, transparent); }
.chat-messenger .cm-resize { display: none; }
@media (min-width: 769px) {
  html body .chat-messenger.cm-pinned { width: var(--cm-pin-w, 400px) !important; height: var(--cm-pin-h, 520px) !important; }
  html body .chat-messenger.cm-pinned[data-corner$="right"] {
    right: calc(100vw - var(--ws-l, 0px) - var(--ws-w, 100vw) + ${PANE_GAP}px) !important; left: auto !important;
  }
  html body .chat-messenger.cm-pinned[data-corner$="left"] { left: calc(var(--ws-l, 0px) + ${PANE_GAP}px) !important; right: auto !important; }
  html body .chat-messenger.cm-pinned[data-corner^="bottom"] {
    bottom: calc(${PANE_GAP}px + var(--switch-bar-clear, 0px) + var(--dockarea-bottom-clear, 0px)) !important; top: auto !important;
  }
  html body .chat-messenger.cm-pinned[data-corner^="top"] { top: calc(var(--ws-t, 0px) + ${PANE_GAP}px) !important; bottom: auto !important; }
  .chat-messenger.cm-pinned .cm-pill { display: none; }
  .chat-messenger.cm-pinned .cm-panel { display: flex; height: 100%; box-sizing: border-box; }
  .chat-messenger.cm-pinned .cm-log { max-height: none; flex: 1 1 auto; }
  .chat-messenger.cm-pinned .cm-collapse { display: none; }
  .chat-messenger.cm-pinned .cm-head { cursor: grab; }
  .chat-messenger.cm-pinned .cm-resize {
    display: block; position: absolute; width: 16px; height: 16px; z-index: 1;
    background: transparent; border: 0; padding: 0; touch-action: none;
  }
  .chat-messenger.cm-pinned .cm-resize::after {
    content: ''; position: absolute; inset: 4px; border: 0 solid color-mix(in srgb, var(--fg) 45%, transparent);
  }
  .chat-messenger.cm-pinned .cm-resize:hover::after, .chat-messenger.cm-pinned .cm-resize:focus-visible::after { border-color: var(--red); }
  .chat-messenger.cm-pinned .cm-resize:focus-visible { outline: none; }
  .chat-messenger.cm-pinned[data-corner="bottom-right"] .cm-resize { top: -2px; left: -2px; cursor: nwse-resize; }
  .chat-messenger.cm-pinned[data-corner="bottom-right"] .cm-resize::after { border-top-width: 2px; border-left-width: 2px; }
  .chat-messenger.cm-pinned[data-corner="bottom-left"] .cm-resize { top: -2px; right: -2px; cursor: nesw-resize; }
  .chat-messenger.cm-pinned[data-corner="bottom-left"] .cm-resize::after { border-top-width: 2px; border-right-width: 2px; }
  .chat-messenger.cm-pinned[data-corner="top-right"] .cm-resize { bottom: -2px; left: -2px; cursor: nesw-resize; }
  .chat-messenger.cm-pinned[data-corner="top-right"] .cm-resize::after { border-bottom-width: 2px; border-left-width: 2px; }
  .chat-messenger.cm-pinned[data-corner="top-left"] .cm-resize { bottom: -2px; right: -2px; cursor: nwse-resize; }
  .chat-messenger.cm-pinned[data-corner="top-left"] .cm-resize::after { border-bottom-width: 2px; border-right-width: 2px; }
  body.cm-pane-dragging, body.cm-pane-dragging * { user-select: none !important; }
}
@media (max-width: 768px) {
  .chat-messenger .cm-pin { display: none; }
  .chat-messenger {
    left: 0; right: 0; bottom: 0; width: auto;
  }
  .chat-messenger .cm-bar {
    border-radius: 0; border-width: 1px 0 0 0;
    height: var(--chat-messenger-bar-h, 44px);
    padding: 0 14px calc(env(safe-area-inset-bottom, 0px)) 14px;
    box-shadow: 0 -4px 16px rgba(0, 0, 0, 0.3);
  }
  .chat-messenger .cm-panel {
    border-radius: 14px 14px 0 0; border-width: 1px 0 0 0;
    max-height: 70vh;
    padding-bottom: env(safe-area-inset-bottom, 0px);
  }
  .chat-messenger .cm-log { max-height: 46vh; }
  .chat-messenger.cm-yield { visibility: hidden; pointer-events: none; }
  .chat-messenger .cm-input { font-size: var(--text-lg); }
}
`;

function _ensureStyles() {
  if (!document.head || document.getElementById('window-chrome-styles')) return;
  const st = document.createElement('style');
  st.id = 'window-chrome-styles';
  st.textContent = _CSS;
  document.head.appendChild(st);
}

function _isDesktop() { return window.innerWidth > 768; }

const _shown = (el) => isWindowShown(el);


/** Launcher definition -> stacking frame. */
function _frameFor(w) {
  return document.getElementById(w.frame || w.el);
}

function _contentOf(frame) {
  if (!frame) return null;
  if (frame.id === DOC_PANE_ID) return frame;
  for (const c of frame.children) {
    if (c.classList?.contains('modal-content')) return c;
  }
  return frame.querySelector('.modal-content');
}

const DOC_PANE_ID = 'doc-editor-pane';

/** Every chrome-managed window: launcher windows + email readers. */
function _windows() {
  const out = [];
  const seen = new Set();
  for (const w of TOOL_WINDOW_LAUNCHERS || []) {
    const frame = _frameFor(w);
    if (!frame || seen.has(frame)) {
      if (frame && seen.has(frame) && w.mode && (frame.dataset.memoryMode || 'memory') === w.mode) {
        const i = out.findIndex(x => x.frame === frame);
        if (i >= 0) out[i] = { key: w.key, def: w, frame, label: w.label || w.key };
      }
      continue;
    }
    seen.add(frame);
    const mode = frame.dataset?.memoryMode || 'memory';
    if (w.mode && w.mode !== mode) {
      const twin = (TOOL_WINDOW_LAUNCHERS || []).find(x => x.el === w.el && x.mode === mode);
      if (twin) { out.push({ key: twin.key, def: twin, frame, label: twin.label || twin.key }); continue; }
    }
    out.push({ key: w.key, def: w, frame, label: w.label || w.key });
  }
  document.querySelectorAll('body > .modal[id^="email-reader-"]').forEach((frame) => {
    if (seen.has(frame)) return;
    seen.add(frame);
    const title = frame.querySelector('.modal-header h4')?.textContent?.trim() || 'Email';
    out.push({ key: frame.id, def: null, frame, label: title });
  });
  document.querySelectorAll('body > .modal[data-window-chrome]').forEach((frame) => {
    if (seen.has(frame) || !frame.id) return;
    seen.add(frame);
    const title = frame.querySelector('.modal-header h4')?.textContent?.trim() || frame.id;
    out.push({ key: frame.id, def: null, frame, label: title, dialog: frame.dataset.windowChrome !== 'popup' });
  });
  const doc = _isDesktop() ? document.getElementById(DOC_PANE_ID) : null;
  if (doc && !doc.classList.contains('doc-host-library') && !seen.has(doc)) {
    out.push({ key: DOC_PANE_ID, def: null, frame: doc, label: 'Document' });
  }
  return out;
}

function _winForFrame(frame) {
  return _windows().find(x => x.frame === frame) || null;
}

function _winForKey(key) {
  return _windows().find(x => x.key === key)
    || (() => {
      const def = (TOOL_WINDOW_LAUNCHERS || []).find(w => w.key === key);
      return def ? { key, def, frame: _frameFor(def), label: def.label || key } : null;
    })();
}

function _isOpen(win) {
  if (!win || !win.frame) return false;
  if (win.def) {
    try { return launcherState(win.key) === 'open'; } catch (_) {}
  }
  return _shown(win.frame);
}

function _isHeld(win) {
  if (!win) return false;
  if (win.def) {
    try { return launcherState(win.key) === 'minimized'; } catch (_) { return false; }
  }
  try { return Modals.isMinimized(win.key); } catch (_) { return false; }
}

function _z(el) {
  const z = parseInt(getComputedStyle(el).zIndex, 10);
  return Number.isFinite(z) ? z : 0;
}

function _openWindows() {
  return _windows().filter(_isOpen);
}

function _frontWindow() {
  let best = null;
  for (const w of _openWindows()) {
    if (w.frame.classList.contains('layout-tab-hidden')) continue;
    if (!best || _z(w.frame) >= _z(best.frame)) best = w;
  }
  return best;
}


const _workspaceRect = () => freeArea.workspaceRect();
const _updateRect = () => { freeArea.update(); };

const SETTINGS_SIZE = 'large';
function _applySizes() {
  for (const w of _windows()) if (w.def && w.frame) freeArea.applySize(w.frame, w.key);
  const set = document.getElementById('settings-modal');
  if (set && set.dataset.windowSize !== SETTINGS_SIZE) set.dataset.windowSize = SETTINGS_SIZE;
}

const CASCADE_STEP = 24;
const CASCADE_MAX = 4;
function _floatingCentred(w) {
  const content = _contentOf(w.frame);
  if (!content || content.style.position || w.frame.classList.contains(FS_CLASS)) return null;
  try { if (dockCols.isDocked(w.frame)) return null; } catch (_) {}
  return content;
}
function _cascade(w) {
  const content = _contentOf(w.frame);
  if (content) content.style.removeProperty('--window-cascade');
  const size = w.frame.dataset.windowSize;
  if (!_isDesktop() || !w.def || !size || !_floatingCentred(w)) return;
  const used = new Set();
  for (const o of _windows()) {
    if (o.frame === w.frame || !o.def || o.frame.dataset.windowSize !== size || !_isOpen(o)) continue;
    const oc = _floatingCentred(o);
    if (oc) used.add(Math.round((parseFloat(oc.style.getPropertyValue('--window-cascade')) || 0) / CASCADE_STEP));
  }
  if (!used.size) return;
  let n = 0;
  while (used.has(n) && n < CASCADE_MAX) n++;
  if (n) content.style.setProperty('--window-cascade', (n * CASCADE_STEP) + 'px');
}

/** Size class changed: floating window drops its own size and re-centres. */
function _onWindowSize(e) {
  const key = e && e.detail && e.detail.key;
  for (const w of _windows()) {
    if (!w.def || !w.frame || (key && w.key !== key)) continue;
    freeArea.applySize(w.frame, w.key);
    const content = _contentOf(w.frame);
    let docked = false;
    try { docked = dockCols.isDocked(w.frame); } catch (_) {}
    if (!content || docked || w.frame.classList.contains(FS_CLASS)) continue;
    ['position', 'left', 'top', 'width', 'height', 'max-height', 'max-width', 'transform', 'margin']
      .forEach(p => content.style.removeProperty(p));
  }
}


function _resolveFrame(target) {
  if (!target) return null;
  const el = typeof target === 'string' ? document.getElementById(target) : target;
  if (!el) return null;
  if (el.id === DOC_PANE_ID) return el;
  return el.closest?.('body > .modal, #doc-editor-pane') || el;
}

export function isFullscreen(target) {
  const frame = _resolveFrame(target);
  return !!(frame && frame.classList.contains(FS_CLASS));
}

function _remember(frame, placement) {
  const win = _winForFrame(frame);
  if (!win || !win.def) return;
  try { dockCols.rememberPlacement(frame, placement); } catch (_) {}
}

function _stripLegacyTileSnap(content) {
  if (!content || !content.dataset._tileZone) return;
  ['position', 'left', 'top', 'width', 'height', 'max-height', 'margin', 'transform']
    .forEach(p => content.style.removeProperty(p));
  try { Object.assign(content.style, JSON.parse(content.dataset._tilePreSnap || '{}')); } catch (_) {}
  if (!content.style.position) content.style.position = 'fixed';
  delete content.dataset._tilePreSnap;
  delete content.dataset._tileZone;
}

/** Enter fullscreen. Returns true when fullscreen. */
export function enterFullscreen(target, opts = {}) {
  const frame = _resolveFrame(target);
  if (!frame || !_shown(frame)) return false;
  if (frame.classList.contains(FS_CLASS)) return true;
  const content = _contentOf(frame);
  const prev = { kind: 'float' };
  try {
    if (dockCols.isDocked(frame)) {
      prev.kind = 'area';
      dockCols.undock(frame, { restore: true, keep: true });
    }
  } catch (_) {}
  _stripLegacyTileSnap(content);
  frame._wcPrev = prev;
  _updateRect();
  frame.classList.add(FS_CLASS);
  try { raiseWindow(frame); } catch (_) {}
  if (opts.remember !== false) _remember(frame, { kind: 'fullscreen' });
  _paintButton(frame);
  _schedule();
  try { window.dispatchEvent(new Event('resize')); } catch (_) {}
  return true;
}

/** Leave fullscreen; window returns to prior place. */
export function exitFullscreen(target, opts = {}) {
  const frame = _resolveFrame(target);
  if (!frame || !frame.classList.contains(FS_CLASS)) return false;
  frame.classList.remove(FS_CLASS);
  const prev = frame._wcPrev || { kind: 'float' };
  delete frame._wcPrev;
  const content = _contentOf(frame);
  const remember = opts.remember !== false;
  let docked = false;
  if (!opts.forDrag && prev.kind === 'area' && _isDesktop()) {
    try { docked = dockCols.redock(frame); } catch (_) {}
    if (docked && remember) {
      const area = dockCols.sideOf(frame);
      if (area) _remember(frame, { kind: 'area', area });
    }
  }
  if (docked) {
  } else if (remember && content) {
    requestAnimationFrame(() => {
      const r = content.getBoundingClientRect();
      _remember(frame, { kind: 'float', rect: { left: Math.round(r.left), top: Math.round(r.top), width: Math.round(r.width), height: Math.round(r.height) } });
    });
  }
  _paintButton(frame);
  _schedule();
  try { window.dispatchEvent(new Event('resize')); } catch (_) {}
  return true;
}

export function toggleFullscreen(target) {
  return isFullscreen(target) ? exitFullscreen(target) : enterFullscreen(target);
}

/** ui/window/drag.js: fullscreen header dragged; leave as floating under cursor. */
export function exitFullscreenForDrag(target, cx, cy) {
  const frame = _resolveFrame(target);
  if (!frame || !frame.classList.contains(FS_CLASS)) return false;
  const content = _contentOf(frame);
  const fs = content ? content.getBoundingClientRect() : null;
  exitFullscreen(frame, { forDrag: true });
  if (!content || !fs) return true;
  const r = content.getBoundingClientRect();
  const ratio = fs.width > 0 ? clamp((cx - fs.left) / fs.width, 0, 1) : 0.5;
  const w = r.width || 640;
  const left = clampLeft(cx - ratio * w, w, 8);
  const top = clamp(cy - Math.max(12, cy - fs.top), 4, window.innerHeight - 60);
  content.style.position = 'fixed';
  content.style.left = Math.round(left) + 'px';
  content.style.top = Math.round(top) + 'px';
  content.style.margin = '0';
  content.style.transform = 'none';
  return true;
}


function _headerOf(frame) {
  if (frame.id === DOC_PANE_ID) return frame.querySelector('#doc-window-tools');
  return frame.querySelector('.modal-header');
}

function _paintButton(frame) {
  const btn = frame && frame.querySelector('.tool-fs-btn');
  if (!btn) return;
  const on = frame.classList.contains(FS_CLASS);
  btn.innerHTML = on ? ICON_EXIT : ICON_ENTER;
  btn.setAttribute('aria-pressed', on ? 'true' : 'false');
  const combo = _fsCombo();
  const hint = combo ? ` (${combo.split('+').map(p => p.length > 1 ? p[0].toUpperCase() + p.slice(1) : p.toUpperCase()).join('+')})` : '';
  btn.title = (on ? 'Exit fullscreen' : 'Fullscreen') + hint;
  btn.setAttribute('aria-label', on ? 'Exit fullscreen' : 'Fullscreen');
}

function _ensureButton(win) {
  const frame = win.frame;
  if (!frame) return;
  const header = _headerOf(frame);
  if (!header || header.querySelector('.tool-fs-btn')) return;
  const closeSel = win.def && win.def.close;
  let closer = closeSel ? frame.querySelector(closeSel.replace(/^#[\w-]+\s+/, '')) || document.querySelector(closeSel) : null;
  if (closer && !header.contains(closer)) closer = null;
  if (!closer) closer = header.querySelector('.close-btn, .modal-close, [id$="-close"], #notes-close-btn');
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'tool-fs-btn';
  btn.addEventListener('mousedown', (e) => e.stopPropagation());
  btn.addEventListener('pointerdown', (e) => e.stopPropagation());
  btn.addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();
    toggleFullscreen(frame);
  });
  if (closer && closer.parentNode) {
    closer.parentNode.insertBefore(btn, closer);
    if (getComputedStyle(closer.parentNode).justifyContent === 'space-between' && closer.parentNode === header) {
      btn.style.marginLeft = 'auto';
    }
  } else {
    header.appendChild(btn);
  }
  if (!win.dialog) { try { dockCols.ensureMenuButton(frame, header, btn); } catch (_) {} }
  if (!win.dialog && frame.dataset.windowSize) _fillSlots(header, btn);
  if (btn.style.marginLeft === 'auto') {
    const first = _firstControl(header, btn);
    if (first !== btn) { first.style.marginLeft = 'auto'; btn.style.marginLeft = ''; }
  }
  _paintButton(frame);
}

const SLOT_CLASS = 'window-slot';
function _fillSlots(header, fsBtn) {
  if (fsBtn.parentNode !== header) return;
  const empty = (slot) => {
    const el = document.createElement('span');
    el.className = SLOT_CLASS;
    el.dataset.slot = slot;
    el.setAttribute('aria-hidden', 'true');
    return el;
  };
  let dock = header.querySelector(':scope > .dockarea-menu-btn');
  if (!dock) { dock = empty('dock'); header.insertBefore(dock, fsBtn); }
  if (!header.querySelector('.tool-settings-gear, .tool-settings-slot')) header.insertBefore(empty('gear'), dock);
}

/** First header control of the gear..fullscreen run ending at `fsBtn`. */
function _firstControl(header, fsBtn) {
  let first = fsBtn;
  for (let n = fsBtn.previousElementSibling; n; n = n.previousElementSibling) {
    if (!n.matches('.tool-settings-gear, .tool-settings-slot, .dockarea-menu-btn, .' + SLOT_CLASS)) break;
    first = n;
  }
  return first;
}


function _fsCombo() {
  const combo = getKeybind('toggle_fullscreen');
  return typeof combo === 'string' ? combo : DEFAULT_FS_COMBO;
}

function _onKeydown(e) {
  const combo = _fsCombo();
  if (!combo || !_isDesktop()) return;
  if (!_matchesCombo(e, combo)) return;
  const front = _frontWindow();
  if (!front) return;
  e.preventDefault();
  e.stopPropagation();
  toggleFullscreen(front.frame);
}

function _onDblClick(e) {
  if (!_isDesktop()) return;
  const header = e.target.closest?.('.modal-header');
  if (!header || e.target.closest('button, input, select, textarea, a, [contenteditable="true"]')) return;
  const frame = _resolveFrame(header);
  if (!frame || !frame.classList.contains(FS_CLASS)) return;
  e.preventDefault();
  e.stopPropagation();
  exitFullscreen(frame);
}


/** Open and backgrounded tool windows, front-most first. */
export function list() {
  const out = [];
  for (const w of _windows()) {
    const open = _isOpen(w);
    const held = !open && _isHeld(w);
    if (!open && !held) continue;
    out.push({
      key: w.key,
      label: w.label,
      state: open ? (w.frame.classList.contains(FS_CLASS) ? 'fullscreen' : 'open') : 'background',
      z: open ? _z(w.frame) : -1,
    });
  }
  return out.sort((a, b) => b.z - a.z);
}

/** Bring tool window to front. */
export function focus(key) {
  const win = _winForKey(key);
  if (!win) return false;
  const chip = win.def ? (win.def.chip || win.def.el) : win.key;
  if (_isHeld(win)) {
    try { if (Modals.isMinimized(chip)) Modals.restore(chip); } catch (_) {}
  } else if (!_isOpen(win) && win.def) {
    document.getElementById(win.def.buttons[0])?.click();
    return true;
  }
  const frame = win.frame || (win.def && _frameFor(win.def));
  if (frame) {
    raiseWindow(frame);
    try { window.dispatchEvent(new CustomEvent('outis:modal-opened', { detail: { id: frame.id, modal: frame } })); } catch (_) {}
  }
  _schedule();
  return true;
}


const SCROLL_SAVE_DEBOUNCE_MS = 250;
const _saved = new Map();

function _bucket(key) {
  let b = _saved.get(key);
  if (!b) { b = { scroll: new Map(), drafts: new Map() }; _saved.set(key, b); }
  return b;
}

function _winOfNode(node) {
  const frame = node && node.closest ? node.closest('body > .modal') : null;
  if (!frame) return null;
  return _winForFrame(frame);
}

const _SKIP_CLASS = /^(active|hidden|open|selected|expanded|collapsed|is-|has-|dragging|focus)/;
function _elKey(frame, el) {
  if (el.id) return '#' + el.id;
  const cls = [...el.classList].filter(c => !_SKIP_CLASS.test(c)).slice(0, 3);
  const sel = el.tagName.toLowerCase() + cls.map(c => '.' + CSS.escape(c)).join('');
  const all = [...frame.querySelectorAll(sel)];
  return sel + '@' + all.indexOf(el);
}

function _findByKey(frame, key) {
  if (key.startsWith('#')) {
    const el = document.getElementById(key.slice(1));
    return el && frame.contains(el) ? el : null;
  }
  const at = key.lastIndexOf('@');
  const sel = key.slice(0, at);
  const idx = parseInt(key.slice(at + 1), 10);
  try { return frame.querySelectorAll(sel)[idx] || null; } catch (_) { return null; }
}

function _isDraftField(el) {
  if (!el || !el.id) return false;
  if (el.hasAttribute('data-no-draft')) return false;  // list kit search: never kept across reopen
  if (el.tagName === 'TEXTAREA') return true;
  if (el.tagName !== 'INPUT') return false;
  const t = (el.getAttribute('type') || 'text').toLowerCase();
  return t === 'text' || t === 'search';
}

const _pendingScroll = new Map();
const _batchWin = new Map();
let _scrollFlushTimer = null;
function _flushScroll() {
  clearTimeout(_scrollFlushTimer); _scrollFlushTimer = null;
  for (const [top, key, k] of _pendingScroll.values()) {
    const b = _bucket(key);
    if (top > 0) b.scroll.set(k, top);
    else b.scroll.delete(k);
  }
  _pendingScroll.clear();
  _batchWin.clear();
}

function _onScroll(e) {
  const el = e.target;
  if (!el || el.nodeType !== 1) return;
  const seen = _pendingScroll.get(el);
  if (seen) { seen[0] = el.scrollTop; return; }
  const frame = el.closest ? el.closest('body > .modal') : null;
  if (!frame) return;
  let key = _batchWin.get(frame);
  if (key === undefined) {
    key = _winForFrame(frame)?.key || null;
    _batchWin.set(frame, key);
  }
  if (!key) return;
  _pendingScroll.set(el, [el.scrollTop, key, _elKey(frame, el)]);
  if (!_scrollFlushTimer) _scrollFlushTimer = setTimeout(_flushScroll, SCROLL_SAVE_DEBOUNCE_MS);
}

function _onInput(e) {
  const el = e.target;
  if (!_isDraftField(el)) return;
  const win = _winOfNode(el);
  if (!win) return;
  const b = _bucket(win.key);
  if (el.value) b.drafts.set(el.id, el.value);
  else b.drafts.delete(el.id);
}

/** Re-read fields before close; tool-cleared field not restored. */
function _snapshot(win) {
  if (!win || !win.frame) return;
  if (_pendingScroll.size) _flushScroll();
  const b = _saved.get(win.key);
  if (!b) return;
  for (const id of [...b.drafts.keys()]) {
    const el = document.getElementById(id);
    if (!el || !win.frame.contains(el)) continue;
    if (el.value) b.drafts.set(id, el.value);
    else b.drafts.delete(id);
  }
  for (const k of [...b.scroll.keys()]) {
    const el = _findByKey(win.frame, k);
    if (el && el.isConnected && el.scrollTop > 0) b.scroll.set(k, el.scrollTop);
  }
}

function _onCloseIntent(e) {
  const t = e.target;
  if (!t || !t.closest) return;
  const btn = t.closest('.close-btn, .modal-close, [id$="-close"], [id^="close-"]');
  if (!btn) return;
  const win = _winOfNode(btn);
  if (win) _snapshot(win);
}

function _onEscapeCapture(e) {
  if (e.key !== 'Escape') return;
  const front = _frontWindow();
  if (front) _snapshot(front);
}

function _restoreState(win) {
  if (win.dialog) return;
  const b = _saved.get(win.key);
  if (!b || (!b.scroll.size && !b.drafts.size)) return;
  const doneDraft = new Set();
  const doneScroll = new Set();
  for (const ms of RESTORE_TRIES_MS) {
    setTimeout(() => {
      const frame = win.def ? _frameFor(win.def) : win.frame;
      if (!frame || !_shown(frame)) return;
      for (const [id, value] of b.drafts) {
        if (doneDraft.has(id)) continue;
        const el = document.getElementById(id);
        if (!el || !frame.contains(el)) continue;
        doneDraft.add(id);
        if (el.value) continue;
        el.value = value;
        try { el.dispatchEvent(new Event('input', { bubbles: true })); } catch (_) {}
      }
      for (const [k, top] of b.scroll) {
        if (doneScroll.has(k)) continue;
        const el = _findByKey(frame, k);
        if (!el) continue;
        if (el.scrollTop > 2) { doneScroll.add(k); continue; }
        if (el.scrollHeight - el.clientHeight < Math.min(top, 40)) continue;
        el.scrollTop = top;
        if (Math.abs(el.scrollTop - top) < 4 || el.scrollTop > 0) doneScroll.add(k);
      }
    }, ms);
  }
}


let _mEl = null;
let _mLog = null;
let _mInput = null;
let _mSnippet = null;
let _mOn = false;
let _mLastSig = '';
let _mPrimed = false;
let _renderTimer = null;
let _histObs = null;
let _mPending = null;
let _mEscUnreg = null;
let _mClosed = false;

function _mPrefs() {
  return Storage.getJSON(MESSENGER_KEY, {}) || {};
}
function _mSavePrefs(p) {
  Storage.setJSON(MESSENGER_KEY, p);
}

function _ensureMessenger() {
  if (_mEl) return _mEl;
  const el = document.createElement('div');
  el.id = 'chat-messenger';
  el.className = 'chat-messenger';
  el.setAttribute('role', 'complementary');
  el.setAttribute('aria-label', 'Chat');
  el.dataset.open = _mPrefs().open ? 'true' : 'false';
  el.innerHTML = `
    <div class="cm-pill">
      <button type="button" class="cm-bar" aria-expanded="false" title="Show the chat">
        ${ICON_CHAT}<span class="cm-bar-title">Chat</span><span class="cm-snippet"></span><span class="cm-dot" aria-label="New reply"></span>${ICON_UP}
      </button>
      <button type="button" class="cm-icon-btn cm-close cm-bar-close" title="Close the chat and go to the start page (the chat stays in your list)" aria-label="Close chat">${ICON_CLOSE}</button>
    </div>
    <div class="cm-panel">
      <div class="cm-head">
        ${ICON_CHAT}<span class="cm-head-title">Chat</span>
        <button type="button" class="cm-icon-btn cm-expand" title="Back to the full chat">${ICON_OPEN}<span>Open chat</span></button>
        <button type="button" class="cm-icon-btn cm-pin" title="Pin: keep the chat open in a corner while windows cover it" aria-label="Pin the chat" aria-pressed="false">${ICON_PIN}</button>
        <button type="button" class="cm-icon-btn cm-collapse" title="Collapse" aria-label="Collapse">${ICON_DOWN}</button>
        <button type="button" class="cm-icon-btn cm-close" title="Close the chat and go to the start page (the chat stays in your list)" aria-label="Close chat">${ICON_CLOSE}</button>
      </div>
      <div class="cm-log" aria-live="polite"></div>
      <div class="cm-pending" hidden></div>
      <form class="cm-compose" autocomplete="off">
        <textarea class="cm-input" rows="1" placeholder="Message..." aria-label="Message"></textarea>
        <button type="submit" class="cm-send" aria-label="Send" title="Send">${ICON_SEND}</button>
      </form>
      <div class="cm-resize" role="separator" tabindex="0" aria-label="Resize the pinned chat" title="Drag (or arrow keys) to resize the pinned chat"></div>
    </div>`;
  document.body.appendChild(el);
  _mEl = el;
  _mLog = el.querySelector('.cm-log');
  _mInput = el.querySelector('.cm-input');
  _mSnippet = el.querySelector('.cm-snippet');
  _mPending = el.querySelector('.cm-pending');
  el.querySelector('.cm-bar').addEventListener('click', () => _mSetOpen(true));
  el.querySelector('.cm-collapse').addEventListener('click', () => _mSetOpen(false));
  el.querySelector('.cm-expand').addEventListener('click', openFullChat);
  el.querySelector('.cm-pin').addEventListener('click', () => {
    const lay = window.odyWindowLayout;
    if (lay && lay.setChatPane) lay.setChatPane({ on: !_mPane().on });
  });
  _mWirePane(el);
  el.querySelectorAll('.cm-close').forEach(b => b.addEventListener('click', closeMessengerChat));
  el.querySelector('.cm-compose').addEventListener('submit', (e) => { e.preventDefault(); _mSend(); });
  _mInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); _mSend(); }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); _mEscape(); }
  });
  _mInput.addEventListener('input', _mAutoSize);
  el.addEventListener('keydown', (e) => { if (e.target === _mInput) e.stopPropagation(); });
  // Focused messenger = top Escape layer.
  el.addEventListener('focusin', (e) => {
    // Plan rail keeps own Escape layer.
    if (e.target?.closest?.('.plan-rail')) return;
    if (_mEscUnreg) _mEscUnreg();
    _mEscUnreg = registerEscapeLayer(() => { _mEscUnreg = null; _mEscape(); },
      () => _mOn && _mIsOpen() && _mEl.contains(document.activeElement));
  });
  el.addEventListener('focusout', (e) => {
    if (e.relatedTarget && el.contains(e.relatedTarget)) return;
    if (_mEscUnreg) { _mEscUnreg(); _mEscUnreg = null; }
  });
  return el;
}

/** Items waiting in main composer; not sent with messenger message. */
function _mainPendingCount() {
  let n = 0;
  try { n += fileHandlerModule.getPendingCount?.() || 0; } catch (_) {}
  try { n += (window.contextRefs?.getRefs?.() || []).length; } catch (_) {}
  return n;
}

function _mUpdatePending() {
  if (!_mPending) return;
  const n = _mainPendingCount();
  _mPending.hidden = !n;
  _mPending.textContent = n ? `${n} attachment${n === 1 ? '' : 's'} wait${n === 1 ? 's' : ''} in the main chat` : '';
}

/** Current chat title. */
function _chatTitle() {
  const sm = window.sessionModule;
  try {
    const sid = sm?.getCurrentSessionId?.();
    const s = sid ? (sm.getSessions?.() || []).find(x => x.id === sid) : null;
    const name = String((s && s.name) || '').replace(/^\[GRP\]\s*/, '').trim();
    if (name) return name;
  } catch (_) {}
  const active = document.querySelector('.list-item.active-session .grow');
  return (active?.textContent || '').trim() || 'Chat';
}

function _mUpdateTitle() {
  if (!_mEl) return;
  const t = _mEl.querySelector('.cm-head-title');
  const title = _chatTitle();
  if (t.textContent !== title) t.textContent = title;
  t.title = title;
}

function _mAutoSize() {
  if (!_mInput) return;
  _mInput.style.height = 'auto';
  _mInput.style.height = clamp(_mInput.scrollHeight, 32, 120) + 'px';
}

function _mSetOpen(open) {
  _ensureMessenger();
  _mEl.dataset.open = open ? 'true' : 'false';
  _mEl.querySelector('.cm-bar').setAttribute('aria-expanded', open ? 'true' : 'false');
  _mSavePrefs({ ..._mPrefs(), open: !!open });
  if (open) {
    _mEl.dataset.unread = 'false';
    _mAutoSize();
    _render(true);
    if (_isDesktop()) setTimeout(() => { try { _mInput.focus(); } catch (_) {} }, 0);
  }
}

function _mSend() {
  const text = (_mInput.value || '').trim();
  if (!text) return;
  const send = window.chatModule?.sendKeepingDraft;
  if (typeof send !== 'function') return;
  if (window.chatModule?.chatNeedsModel?.()) {
    uiModule.showToast?.('Pick a model for this chat first.');
    openFullChat();
    setTimeout(() => window.chatModule?.openModelPickerForSend?.(), 0);
    return;
  }
  Promise.resolve(send(text)).then(sent => {
    if (sent === false && _mInput && !_mInput.value) { _mInput.value = text; _mAutoSize(); }
  }).catch(() => {});
  _mInput.value = '';
  _mAutoSize();
  _render(true);
}

/** Open chat: leave fullscreen (desktop) or background tools (phone). */
export function openFullChat() {
  if (_isDesktop()) {
    for (const w of _windows()) if (w.frame && w.frame.classList.contains(FS_CLASS)) exitFullscreen(w.frame);
    try { window.odyDockAreas?.revealChat?.(); } catch (_) {}
  } else {
    for (const w of _openWindows()) _toBackground(w);
  }
  const real = document.getElementById('message');
  if (real && _mInput && _mInput.value && !real.value) {
    real.value = _mInput.value;
    _mInput.value = '';
    try { real.dispatchEvent(new Event('input', { bubbles: true })); } catch (_) {}
  }
  if (_mEl) _mSetOpen(false);
  _schedule();
  if (_isDesktop() && real) setTimeout(() => { try { real.focus(); } catch (_) {} }, 0);
}


function _mPane() {
  try {
    const p = window.odyWindowLayout?.chatPane?.();
    if (p) return p;
  } catch (_) {}
  return { on: false, corner: 'bottom-right', w: 400, h: 520 };
}

/** Pinned and desktop. */
function _mPinned() { return _isDesktop() && !!_mPane().on; }

function _mIsOpen() { return _mPinned() || (!!_mEl && _mEl.dataset.open === 'true'); }

const YIELD_SEL = '.app-context-menu, .dropdown.show, .session-dropdown-menu, .email-card-dropdown, .cal-event-dropdown, '
  + '.memory-sort-menu, .session-folder-submenu, [role="menu"], .gallery-filter-sheet, #theme-modal:not(.hidden) #theme-popup';
let _yieldTimer = null;
let _yieldWired = false;
function _mYieldCheck() {
  if (!_mEl) return;
  let y = false;
  if (_mOn && !_isDesktop() && !_mIsOpen()) {
    const top = (window.innerHeight || 0) - (_mEl.offsetHeight || 44);
    for (const el of document.querySelectorAll(YIELD_SEL)) {
      if (_mEl.contains(el) || el.closest('.hidden, [hidden]')) continue;
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0 && r.bottom > top && r.top < window.innerHeight) { y = true; break; }
    }
  }
  _mEl.classList.toggle('cm-yield', y);
}
function _mYieldSoon() {
  if (!_mOn) return;
  requestAnimationFrame(_mYieldCheck);
  clearTimeout(_yieldTimer);
  _yieldTimer = setTimeout(_mYieldCheck, 260);
}
function _mWireYield() {
  if (_yieldWired) return;
  _yieldWired = true;
  document.addEventListener('click', _mYieldSoon, true);
  document.addEventListener('keyup', _mYieldSoon, true);
  document.addEventListener('contextmenu', _mYieldSoon, true);
  new MutationObserver(_mYieldSoon).observe(document.body, { childList: true });
}

/** Escape: collapse; pinned pane returns focus. */
function _mEscape() {
  if (!_mPinned()) { _mSetOpen(false); return; }
  try { _mInput.blur(); } catch (_) {}
  const front = _frontWindow();
  const target = front ? (_contentOf(front.frame) || front.frame) : null;
  if (target) {
    if (!target.hasAttribute('tabindex')) target.setAttribute('tabindex', '-1');
    try { target.focus({ preventScroll: true }); } catch (_) {}
  }
}

function _cssPx(name) {
  return parseFloat(document.documentElement.style.getPropertyValue(name)) || 0;
}

/** Pane size clamped to workspace. */
function _mPaneSize(p = _mPane()) {
  const fsW = _cssPx('--ws-w') || window.innerWidth;
  const fsH = _cssPx('--ws-full-h') || window.innerHeight;
  const below = _cssPx('--switch-bar-clear') + _cssPx('--dockarea-bottom-clear');
  const maxW = Math.max(240, fsW - 2 * PANE_GAP);
  const maxH = Math.max(200, fsH - 2 * PANE_GAP - below);
  return { w: Math.round(Math.min(p.w, maxW)), h: Math.round(Math.min(p.h, maxH)), maxW, maxH };
}

function _mApplyPin() {
  if (!_mEl) return;
  const pinned = _mPinned();
  const p = _mPane();
  _mEl.classList.toggle('cm-pinned', pinned);
  const pin = _mEl.querySelector('.cm-pin');
  if (pin) {
    pin.setAttribute('aria-pressed', pinned ? 'true' : 'false');
    pin.title = pinned ? 'Unpin: back to the small popup' : 'Pin: keep the chat open in a corner while windows cover it';
    pin.setAttribute('aria-label', pinned ? 'Unpin the chat' : 'Pin the chat');
  }
  if (pinned) {
    _mEl.dataset.corner = p.corner;
    const sz = _mPaneSize(p);
    _mEl.style.setProperty('--cm-pin-w', sz.w + 'px');
    _mEl.style.setProperty('--cm-pin-h', sz.h + 'px');
    _mEl.dataset.unread = 'false';
  } else {
    delete _mEl.dataset.corner;
    _mEl.style.removeProperty('--cm-pin-w');
    _mEl.style.removeProperty('--cm-pin-h');
  }
}

/** Nearest workspace corner to (x, y). */
function _cornerAt(x, y) {
  const r = _workspaceRect();
  const v = y < r.top + r.height / 2 ? 'top' : 'bottom';
  const h = x < r.left + r.width / 2 ? 'left' : 'right';
  return `${v}-${h}`;
}

function _cornerRect(corner) {
  const r = _workspaceRect();
  const sz = _mPaneSize();
  const below = _cssPx('--switch-bar-clear') + _cssPx('--dockarea-bottom-clear');
  const left = corner.endsWith('left') ? r.left + PANE_GAP : r.left + r.width - PANE_GAP - sz.w;
  const top = corner.startsWith('top') ? r.top + PANE_GAP : r.top + r.height - PANE_GAP - below - sz.h;
  return { left, top, width: sz.w, height: sz.h };
}

function _mWirePane(el) {
  const head = el.querySelector('.cm-head');
  const grip = el.querySelector('.cm-resize');
  const setPane = (patch) => { try { window.odyWindowLayout?.setChatPane?.(patch); } catch (_) {} };
  head.addEventListener('pointerdown', (e) => {
    if (!_mPinned() || e.button !== 0 || e.target.closest('button, a, input, textarea')) return;
    const start = { x: e.clientX, y: e.clientY, id: e.pointerId, moved: false, corner: null };
    const move = (ev) => {
      if (ev.pointerId !== start.id) return;
      if (!start.moved && Math.hypot(ev.clientX - start.x, ev.clientY - start.y) < 6) return;
      if (!start.moved) { start.moved = true; document.body.classList.add('cm-pane-dragging'); }
      start.corner = _cornerAt(ev.clientX, ev.clientY);
      try { window.odyTileManager?.showGhost?.(_cornerRect(start.corner)); } catch (_) {}
    };
    const up = (ev) => {
      if (ev.pointerId !== start.id) return;
      window.removeEventListener('pointermove', move, true);
      window.removeEventListener('pointerup', up, true);
      window.removeEventListener('pointercancel', up, true);
      document.body.classList.remove('cm-pane-dragging');
      try { window.odyTileManager?.clearPreview?.(); } catch (_) {}
      if (start.moved && ev.type === 'pointerup' && start.corner && start.corner !== _mPane().corner) setPane({ corner: start.corner });
    };
    window.addEventListener('pointermove', move, true);
    window.addEventListener('pointerup', up, true);
    window.addEventListener('pointercancel', up, true);
  });
  const grow = (corner, dx, dy) => ({
    w: corner.endsWith('right') ? -dx : dx,
    h: corner.startsWith('bottom') ? -dy : dy,
  });
  grip.addEventListener('pointerdown', (e) => {
    if (!_mPinned() || e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    const p = _mPane();
    const base = _mPaneSize(p);
    const start = { x: e.clientX, y: e.clientY, w: base.w, h: base.h, corner: p.corner };
    try { grip.setPointerCapture(e.pointerId); } catch (_) {}
    document.body.classList.add('cm-pane-dragging');
    let last = { w: base.w, h: base.h };
    const move = (ev) => {
      const g = grow(start.corner, ev.clientX - start.x, ev.clientY - start.y);
      const lim = _mPaneSize({ ...p, w: 1e5, h: 1e5 });
      last = {
        w: Math.round(clamp(start.w + g.w, 300, lim.maxW)),
        h: Math.round(clamp(start.h + g.h, 260, lim.maxH)),
      };
      el.style.setProperty('--cm-pin-w', last.w + 'px');
      el.style.setProperty('--cm-pin-h', last.h + 'px');
    };
    const up = () => {
      grip.removeEventListener('pointermove', move);
      grip.removeEventListener('pointerup', up);
      grip.removeEventListener('pointercancel', up);
      document.body.classList.remove('cm-pane-dragging');
      setPane({ w: last.w, h: last.h });
    };
    grip.addEventListener('pointermove', move);
    grip.addEventListener('pointerup', up);
    grip.addEventListener('pointercancel', up);
  });
  grip.addEventListener('keydown', (e) => {
    if (!_mPinned()) return;
    const step = { ArrowRight: [PANE_KEY_STEP, 0], ArrowLeft: [-PANE_KEY_STEP, 0], ArrowUp: [0, PANE_KEY_STEP], ArrowDown: [0, -PANE_KEY_STEP] }[e.key];
    if (!step) return;
    e.preventDefault();
    e.stopPropagation();
    const sz = _mPaneSize();
    setPane({
      w: clamp(sz.w + step[0], 300, sz.maxW),
      h: clamp(sz.h + step[1], 260, sz.maxH),
    });
  });
}

/** Open windows cover > COVER_SHARE of chat? */
function _chatCovered() {
  const hist = document.getElementById('chat-container');
  if (!hist) return false;
  const c = hist.getBoundingClientRect();
  const area = c.width * c.height;
  if (area <= 0) return false;
  let covered = 0;
  for (const w of _openWindows()) {
    if (w.dialog || w.frame.classList.contains('layout-tab-hidden')) continue;
    const r = (_contentOf(w.frame) || w.frame).getBoundingClientRect();
    const ox = Math.max(0, Math.min(c.right, r.right) - Math.max(c.left, r.left));
    const oy = Math.max(0, Math.min(c.bottom, r.bottom) - Math.max(c.top, r.top));
    covered += ox * oy;
  }
  return covered / area > COVER_SHARE;
}

/** Messenger X = Dashboard action; popup hides until needed. */
export async function closeMessengerChat() {
  _mClosed = true;
  if (_mEl) _mSetOpen(false);
  if (_mEscUnreg) { _mEscUnreg(); _mEscUnreg = null; }
  _setMessenger(false);
  try {
    if (window.homeDashboard?.goHome) {
      await window.homeDashboard.goHome({ focus: false });
    } else if (typeof window.newChat === 'function') {
      await window.newChat({ preferModel: true, focus: false, carryDocument: false });
    }
  } catch (_) {}
}

/** Hide tool, keep state. */
function _toBackground(win) {
  if (!win) return;
  const id = win.def ? (win.def.chip || win.def.el) : win.key;
  try { if (Modals.minimize(id)) return; } catch (_) {}
  const closer = win.def && win.def.close ? document.querySelector(win.def.close) : win.frame?.querySelector('.close-btn');
  closer?.click();
}

function _msgText(msg) {
  const body = msg.querySelector(':scope > .body') || msg;
  const clone = body.cloneNode(true);
  clone.querySelectorAll('.role, .msg-footer, .msg-actions, details, button, svg, style, script, '
    + '.thinking, .thinking-block, .live-thinking, .reasoning, .tool-call, .tool-calls, .agent-step, .msg-edit-bar, '
    + '[class*="spinner"], .role-timestamp')
    .forEach(n => n.remove());
  return (clone.textContent || '').replace(/[ \t\f\v]+/g, ' ').replace(/\s*\n\s*/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
}

const _textCache = new WeakMap();
function _cachedText(m) {
  const raw = m.textContent || '';
  const c = _textCache.get(m);
  if (c && c.raw === raw) return c.text;
  const text = _msgText(m);
  _textCache.set(m, { raw, text });
  return text;
}

function _roleName(msg) {
  const role = msg.querySelector(':scope > .role');
  if (!role) return '';
  const clone = role.cloneNode(true);
  clone.querySelectorAll('.role-timestamp, span, svg, button').forEach(n => n.remove());
  const name = (clone.textContent || '').trim();
  return name === '...' ? '' : name;
}

function _collectMessages() {
  const hist = document.getElementById('chat-history');
  if (!hist) return [];
  const out = [];
  const all = hist.querySelectorAll('.msg.msg-user, .msg.msg-ai');
  const nodes = [];
  for (let i = all.length - 1; i >= 0 && nodes.length < MAX_SCAN; i--) {
    const m = all[i];
    if (m.parentElement && m.parentElement.closest('.msg')) continue;
    nodes.push(m);
  }
  nodes.reverse().forEach((m) => {
    if (m.classList.contains('agent-thinking-dots')) return;
    const role = m.classList.contains('msg-user') ? 'user' : 'ai';
    const text = _cachedText(m);
    const streaming = m.classList.contains('streaming');
    const last = out[out.length - 1];
    if (role === 'ai' && last && last.role === 'ai' && m.classList.contains('msg-continuation')) {
      last.text = [last.text, text].filter(Boolean).join('\n');
      last.streaming = last.streaming || streaming;
      return;
    }
    out.push({ role, text, streaming, name: role === 'ai' ? _roleName(m) : 'You' });
  });
  return out.slice(-(_mPinned() ? MAX_MESSAGES_PINNED : MAX_MESSAGES));
}

function _clip(text, max, tail) {
  if (text.length <= max) return text;
  return tail ? '…' + text.slice(text.length - max) : text.slice(0, max) + '…';
}

function _render(force) {
  if (!_mEl || !_mOn) return;
  const msgs = _collectMessages();
  const lastAi = [...msgs].reverse().find(m => m.role === 'ai');
  const streaming = msgs.some(m => m.streaming);
  _mEl.dataset.streaming = streaming ? 'true' : 'false';
  const snippet = lastAi ? (lastAi.text || (lastAi.streaming ? 'Replying…' : '')) : (msgs.length ? msgs[msgs.length - 1].text : 'No messages yet');
  _mSnippet.textContent = _clip(snippet.replace(/\n+/g, ' '), 160, !!(lastAi && lastAi.streaming));
  const sig = lastAi ? `${msgs.length}:${lastAi.text.length}:${lastAi.streaming ? 1 : 0}` : `${msgs.length}`;
  if (_mPrimed && sig !== _mLastSig && !_mIsOpen() && lastAi) _mEl.dataset.unread = 'true';
  _mLastSig = sig;
  _mPrimed = true;
  if (!_mIsOpen() && !force) return;
  const nearBottom = _mLog.scrollHeight - _mLog.scrollTop - _mLog.clientHeight < 40;
  _mUpdateTitle();
  _mUpdatePending();
  if (!msgs.length) {
    if (!_mLog.querySelector(':scope > .cm-empty')) {
      _mLog.innerHTML = '<div class="cm-empty">No messages yet. Type below to start.</div>';
    }
  } else {
    let rows = [..._mLog.querySelectorAll(':scope > .cm-msg')];
    if (rows.length !== _mLog.children.length) { _mLog.innerHTML = ''; rows = []; }
    msgs.forEach((m, i) => {
      const text = m.role === 'ai' ? _clip(m.text, 1200, true) : _clip(m.text, 600, false);
      const body = text || (m.streaming ? 'Replying…' : '');
      const cls = `cm-msg cm-msg-${m.role}${m.streaming ? ' cm-streaming' : ''}`;
      const name = m.role === 'ai' ? (m.name || '') : '';
      let row = rows[i];
      if (!row) {
        row = document.createElement('div');
        row.innerHTML = '<span class="cm-msg-role"></span><span class="cm-msg-text"></span>';
        _mLog.appendChild(row);
      }
      if (row.className !== cls) row.className = cls;
      const roleEl = row.firstChild;
      const textEl = row.lastChild;
      if (roleEl.textContent !== name) roleEl.textContent = name;
      roleEl.hidden = !name;
      if (textEl.textContent !== body) textEl.textContent = body;
    });
    for (let i = rows.length - 1; i >= msgs.length; i--) rows[i].remove();
  }
  if (nearBottom || force) _mLog.scrollTop = _mLog.scrollHeight;
}

function _scheduleRender() {
  if (_renderTimer) return;
  _renderTimer = setTimeout(() => { _renderTimer = null; _render(false); }, RENDER_MS);
}

function _watchHistory(on) {
  const hist = document.getElementById('chat-history');
  if (on && hist && !_histObs) {
    _histObs = new MutationObserver(_scheduleRender);
    _histObs.observe(hist, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['class'] });
  } else if (!on && _histObs) {
    _histObs.disconnect();
    _histObs = null;
  }
}

function _setMessenger(on) {
  if (on) _ensureMessenger();
  if (on === _mOn) {
    if (on) _mPlace();
    return;
  }
  _mOn = on;
  document.body.classList.toggle('chat-messenger-on', on);
  _watchHistory(on);
  if (on) {
    _mWireYield();
    _mPrimed = false;
    _mEl.dataset.unread = 'false';
    _mPlace();
    _render(true);
  } else if (_mEl && _mInput && document.activeElement === _mInput) {
    try { _mInput.blur(); } catch (_) {}
  }
}

function _mPlace() {
  if (!_mEl) return;
  _mEl.style.setProperty('z-index', String(Z_LAYERS.MESSENGER), 'important');
  _mApplyPin();
}


let _reopenDone = false;

function _persistOpen() {
  if (!_reopenDone) return;
  const keys = _openWindows().filter(w => w.def)
    .sort((a, b) => _z(a.frame) - _z(b.frame))
    .map(w => w.key);
  Storage.session.setJSON(OPEN_KEY, keys);
}

/** Keys reopening after reload; appHistory.js skips their first open. */
function _restoreSet() {
  let set = window[RESTORE_SET_KEY];
  if (!(set instanceof Set)) { set = new Set(); window[RESTORE_SET_KEY] = set; }
  return set;
}

function _reopenAfterReload() {
  const keys = Storage.session.getJSON(OPEN_KEY, []);
  if (!Array.isArray(keys) || !keys.length) { _reopenDone = true; return; }
  let i = 0;
  let reg = null;
  const next = () => {
    if (!reg) { import('./registry.js').then((m) => { reg = m; next(); }).catch(() => { _reopenDone = true; }); return; }
    const { openWindow, windowByKey } = reg;
    if (i >= keys.length) { _reopenDone = true; _schedule(); return; }
    const key = keys[i++];
    let st = 'closed';
    try { st = launcherState(key); } catch (_) {}
    if (windowByKey(key) && st === 'closed') {
      const set = _restoreSet();
      set.add(key);
      setTimeout(() => set.delete(key), RESTORE_GRACE_MS);
      let ok = false;
      try { ok = openWindow(key) !== false; } catch (_) {}
      if (!ok) set.delete(key);
    }
    setTimeout(next, 180);
  };
  next();
}


let _queued = false;
function _schedule() {
  if (_queued) return;
  _queued = true;
  requestAnimationFrame(() => { _queued = false; _update(); });
}

const _wasOpen = new Map();

function _update() {
  _applySizes();
  const setFrame = document.getElementById('settings-modal');
  if (setFrame && _shown(setFrame)) _ensureButton({ key: 'settings-modal', def: null, frame: setFrame, label: 'Settings' });
  const desktop = _isDesktop();
  let anyFs = false;
  let anyOpen = false;
  const seen = new Set();
  for (const w of _windows()) {
    const open = _isOpen(w);
    const was = _wasOpen.get(w.key) || false;
    _wasOpen.set(w.key, open);
    seen.add(w.key);
    if (!open) continue;
    if (!w.dialog) anyOpen = true;
    _ensureButton(w);
    if (!was) {
      _restoreState(w);
      _cascade(w);
      if (desktop && w.def && !w.frame.classList.contains(FS_CLASS)) {
        let p = null;
        try { p = dockCols.placementFor(w.frame); } catch (_) {}
        if (p && (p.kind === 'fullscreen' || (p.kind === 'tile' && p.zone === 'maximize'))) {
          const frame = w.frame;
          requestAnimationFrame(() => requestAnimationFrame(() => {
            if (_shown(frame)) enterFullscreen(frame, { remember: false });
          }));
        }
      }
    }
    if (w.frame.classList.contains(FS_CLASS)) anyFs = true;
  }
  for (const k of _wasOpen.keys()) if (!seen.has(k)) _wasOpen.set(k, false);
  for (const w of _windows()) {
    if (!_isOpen(w) && w.frame && w.frame.classList.contains(FS_CLASS) && !_isHeld(w)) {
      w.frame.classList.remove(FS_CLASS);
      delete w.frame._wcPrev;
      _paintButton(w.frame);
    }
  }
  document.body.classList.toggle('tool-fs-active', desktop && anyFs);
  const chatHidden = desktop && document.body.classList.contains('chat-tab-hidden');
  const wantMessenger = desktop ? (anyFs || chatHidden || (_mPinned() && _chatCovered())) : anyOpen;
  if (!wantMessenger) _mClosed = false;
  _setMessenger(wantMessenger && !_mClosed);
  _mYieldSoon();
  _persistOpen();
}


function _start() {
  if (!document.body) { requestAnimationFrame(_start); return; }
  _ensureStyles();
  _updateRect();
  window.addEventListener('outis:tool-window-state', _schedule);
  window.addEventListener('outis:modal-opened', _schedule);
  window.addEventListener('outis:modal-state', _schedule);
  window.addEventListener('outis:dock-layout', _schedule);
  window.addEventListener('outis:window-layout-prefs', () => { _mApplyPin(); if (_mOn) _render(true); _schedule(); });
  document.addEventListener('pointerup', () => { if (_isDesktop() && _mPinned()) _schedule(); }, true);
  window.addEventListener('outis:chat-switched', (e) => {
    if (_mClosed && e && e.detail && e.detail.to) { _mClosed = false; _schedule(); }
    if (_mOn) _render(true);
  });
  window.addEventListener('resize', () => { _schedule(); if (_mOn) requestAnimationFrame(_mApplyPin); });
  window.addEventListener(freeArea.EVENT, () => { _schedule(); if (_mOn) requestAnimationFrame(_mApplyPin); });
  window.addEventListener('outis:window-size', _onWindowSize);
  window.addEventListener('keydown', _onKeydown, true);
  window.addEventListener('keydown', _onEscapeCapture, true);
  document.addEventListener('dblclick', _onDblClick, true);
  document.addEventListener('click', _onCloseIntent, true);
  document.addEventListener('scroll', _onScroll, { capture: true, passive: true });
  document.addEventListener('input', _onInput, true);
  document.addEventListener('pointerdown', () => { if (_mOn) requestAnimationFrame(_mPlace); }, true);
  const bodyObs = new MutationObserver(_schedule);
  bodyObs.observe(document.body, { childList: true });
  const setEl = document.getElementById('settings-modal');
  if (setEl) new MutationObserver(_schedule).observe(setEl, { attributes: true, attributeFilter: ['class'] });
  const navObs = new MutationObserver(_schedule);
  navObs.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
  navObs.observe(document.body, { attributes: true, attributeFilter: ['class'] });
  _schedule();
  setTimeout(_reopenAfterReload, REOPEN_DELAY_MS);
}

const toolWindows = {
  list, focus, isFullscreen, enterFullscreen, exitFullscreen, toggleFullscreen,
  exitFullscreenForDrag, openFullChat,
  isRestoring: () => !_reopenDone,
};

if (typeof window !== 'undefined' && typeof document !== 'undefined' && typeof MutationObserver !== 'undefined') {
  window.toolWindows = toolWindows;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _start);
  else _start();
}

export default toolWindows;
