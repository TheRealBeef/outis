/** app-wide z-order manager, fixed bands. Low->high: composer 5, stripes 290, windows 300-7999, switch bar 8400,
 * messenger 8500, float stack 8600, Lookout 9000, top bar 9500, portals 10031+, dialogs 10040+, popovers 10050,
 * toasts 10070, confirm 99999. Windows never leave their band. Values: 00-tokens.css --z-* (read once at load). */

export const TOOL_WINDOW_SELECTOR = 'body > .modal, #doc-editor-pane.doc-windowed';

export const CONFIRM_SELECTOR = '#styled-confirm-overlay, #styled-prompt-overlay';

export const DIALOG_SELECTOR = [
  CONFIRM_SELECTOR, '.modal:has(> .styled-confirm-box)', '.wizard-overlay', '.rp-dialog-overlay',
  '.chat-picker', '#skill-editor-modal', '#rename-session-modal',
  '#review-updates-modal', '#custom-preset-modal', '#email-unsubscribe-review-modal',
  '.schedule-send-modal', '.email-attachment-warning-modal', '.pdf-export-overlay', '.doc-conflict-overlay',
].join(', ');

const _Z_DEFAULTS = {
  STRIPES: 290,
  WINDOW_BASE: 300,
  WINDOW_CEIL: 7999,
  SWITCH_BAR: 8400,
  MESSENGER: 8500,
  FLOAT_STACK: 8600,
  LOOKOUT: 9000,
  TOP_BAR: 9500,
  DOCK_CHIP: 10030,
  DIALOG: 10040,
  POPOVER: 10050,
  TOAST: 10070,
  CONFIRM: 99999,
};

/** `--z-<name>` from :root (e.g. WINDOW_BASE -> --z-window-base), else the fallback. */
function _cssZ(key, fallback) {
  try {
    const raw = getComputedStyle(document.documentElement).getPropertyValue(`--z-${key.toLowerCase().replace(/_/g, '-')}`);
    const z = parseInt(raw, 10);
    return Number.isFinite(z) ? z : fallback;
  } catch (_) {
    return fallback;
  }
}

export const Z_LAYERS = Object.freeze(Object.fromEntries(
  Object.entries(_Z_DEFAULTS).map(([key, z]) => [key, _cssZ(key, z)]),
));

function _zOf(el, getStyle) {
  const z = parseInt(getStyle(el).zIndex, 10);
  return Number.isFinite(z) ? z : null;
}

function _matches(el, sel) {
  try { return !!el?.matches?.(sel); } catch (_) {
    try { return !!el?.matches?.(sel.split(', ').filter(x => !x.includes(':has(')).join(', ')); } catch (__) { return false; }
  }
}

function _isDialog(el) { return _matches(el, DIALOG_SELECTOR); }

const WINDOW_HIDDEN_CLASSES = ['hidden', 'modal-minimized', 'minimized'];
const TAB_HIDDEN_CLASS = 'layout-tab-hidden';

function _inHiddenTab(el) {
  if (el.classList?.contains?.(TAB_HIDDEN_CLASS)) return true;
  try { return !!el.closest?.(`.${TAB_HIDDEN_CLASS}`); } catch (_) { return false; }
}

/** The one "is this window shown" check. Inactive dock tab counts as shown. `getStyle` defaults to
 * getComputedStyle. */
export function isWindowShown(el, getStyle = globalThis.getComputedStyle) {
  if (!el || el.isConnected === false) return false;
  const cl = el.classList;
  if (cl && WINDOW_HIDDEN_CLASSES.some(c => cl.contains(c))) return false;
  if (typeof getStyle !== 'function') return true;
  const cs = getStyle(el) || {};
  if (cs.display === 'none') return false;
  return cs.visibility !== 'hidden' || _inHiddenTab(el);
}

/** Open, visible window frames (dialogs excluded unless `dialogs`). */
function _frames({ root, getStyle, exclude = null, dialogs = false }) {
  if (!root || typeof root.querySelectorAll !== 'function' || typeof getStyle !== 'function') return [];
  const out = [];
  root.querySelectorAll(TOOL_WINDOW_SELECTOR).forEach(el => {
    if (!el || el === exclude || !isWindowShown(el, getStyle)) return;
    if (_isDialog(el) !== dialogs) return;
    out.push(el);
  });
  return out;
}

/** Highest z among the open windows and dialogs (at least `floor`). */
export function topToolWindowZ(options = {}) {
  const {
    exclude = null,
    root = globalThis.document,
    getStyle = globalThis.getComputedStyle,
    floor = 250,
  } = options;
  let top = floor;
  for (const dialogs of [false, true]) {
    for (const el of _frames({ root, getStyle, exclude, dialogs })) {
      const z = _zOf(el, getStyle);
      if (z !== null) top = Math.max(top, z);
    }
  }
  return top;
}

export const DOCK_CHROME_SELECTOR = '.dockarea-tabs, .dockcol-handle';

/** Next window z (never above window band). */
export function nextToolWindowZ(options = {}) {
  const { current = null, exclude = null, root = globalThis.document, getStyle = globalThis.getComputedStyle } = options;
  let top = Z_LAYERS.WINDOW_BASE - 1;
  for (const el of _frames({ root, getStyle, exclude })) {
    const z = _zOf(el, getStyle);
    if (z !== null && z <= Z_LAYERS.WINDOW_CEIL) top = Math.max(top, z);
  }
  if (root && typeof root.querySelectorAll === 'function') {
    root.querySelectorAll(DOCK_CHROME_SELECTOR).forEach(el => {
      const cl = el && el.classList;
      if (!cl || typeof cl.contains !== 'function' || !(cl.contains('dockarea-tabs') || cl.contains('dockcol-handle'))) return;
      const z = _zOf(el, getStyle);
      if (z !== null && z <= Z_LAYERS.WINDOW_CEIL) top = Math.max(top, z);
    });
  }
  const currentZ = parseInt(current, 10);
  if (Number.isFinite(currentZ) && currentZ > top && currentZ <= Z_LAYERS.WINDOW_CEIL
      && currentZ >= Z_LAYERS.WINDOW_BASE) return currentZ;
  return top + 1;
}

function _set(el, z) {
  if (String(el.style?.getPropertyValue?.('z-index') || '') === String(z)) return;
  el.style.setProperty('z-index', String(z), 'important');
  try { globalThis.window?.dispatchEvent?.(new CustomEvent('outis:window-raised', { detail: { id: el.id || '' } })); } catch (_) {}
}

// Last raise(), for ui.js Escape arbiter.
let _lastRaise = null;
const _now = () => (globalThis.performance?.now?.() ?? Date.now());

/** {el, at} of the last raise() (at: performance.now()), or null. */
export function lastRaised() { return _lastRaise; }

/** Renumber open windows from WINDOW_BASE, order kept. */
function _renumber(exclude, root, getStyle) {
  const list = _frames({ root, getStyle, exclude })
    .map((el, i) => ({ el, i, z: _zOf(el, getStyle) ?? 0 }))
    .sort((a, b) => (a.z - b.z) || (a.i - b.i));
  list.forEach((x, i) => _set(x.el, Z_LAYERS.WINDOW_BASE + i));
  return Z_LAYERS.WINDOW_BASE + list.length;
}

/** Bring window to front of its band; returns z. Idempotent. */
export function raise(el, options = {}) {
  if (!el || !el.style) return 0;
  const { root = globalThis.document, getStyle = globalThis.getComputedStyle } = options;
  _lastRaise = { el, at: _now() };
  try { globalThis.window?.odyDockAreas?.reveal?.(el); } catch (_) {}
  const cur = _zOf(el, getStyle);
  if (_matches(el, CONFIRM_SELECTOR)) {
    _set(el, Z_LAYERS.CONFIRM);
    return Z_LAYERS.CONFIRM;
  }
  if (_isDialog(el)) {
    let top = Z_LAYERS.DIALOG - 1;
    for (const d of _frames({ root, getStyle, exclude: el, dialogs: true })) {
      const dz = _zOf(d, getStyle) ?? 0;
      if (dz < Z_LAYERS.CONFIRM) top = Math.max(top, dz);
    }
    const z = (cur !== null && cur > top) ? cur : top + 1;
    _set(el, z);
    return z;
  }
  let z = nextToolWindowZ({ exclude: el, current: cur, root, getStyle });
  if (z > Z_LAYERS.WINDOW_CEIL) z = _renumber(el, root, getStyle);
  _set(el, z);
  return z;
}

/** True when `el` is highest open window. */
export function isTopWindow(el, options = {}) {
  const { root = globalThis.document, getStyle = globalThis.getComputedStyle } = options;
  const mine = _zOf(el, getStyle);
  if (mine === null) return false;
  return _frames({ root, getStyle, exclude: el }).every(o => (_zOf(o, getStyle) ?? 0) < mine);
}

/** True when Escape now belongs to `el`'s inner layers. Mirrors ui.js arbiter: front dialog, focused, hovered,
 * else front window (ties count). */
export function isEscapeTarget(el, options = {}) {
  const { root = globalThis.document, getStyle = globalThis.getComputedStyle } = options;
  if (!el || !root || !isWindowShown(el, getStyle)) return false;
  const z = (o) => _zOf(o, getStyle) ?? 0;
  const dialogs = _frames({ root, getStyle, dialogs: true });
  if (dialogs.length) return dialogs.reduce((t, d) => (z(d) >= z(t) ? d : t)) === el;
  const active = root.activeElement;
  if (active && active !== root.body && el.contains(active)) return true;
  let hovered = null;
  try {
    const deepest = [...root.querySelectorAll(':hover')].pop();
    const surface = deepest?.closest?.('.modal-content, .doc-editor-pane');
    hovered = surface ? frameFor(surface) : null;
  } catch (_) { hovered = null; }
  if (hovered && isWindowShown(hovered, getStyle)) return hovered === el;
  return isFrontWindow(el, { root, getStyle });
}

/** No open window above `el` (ties count); `exclude` skips one. */
export function isFrontWindow(el, options = {}) {
  const { root = globalThis.document, getStyle = globalThis.getComputedStyle, exclude = null } = options;
  if (!el || !isWindowShown(el, getStyle)) return false;
  const z = (o) => _zOf(o, getStyle) ?? 0;
  const mine = z(el);
  return _frames({ root, getStyle, exclude: el }).every(o => o === exclude || z(o) <= mine);
}

/** Window frame containing node, or null. */
export function frameFor(node) {
  if (node && node.nodeType !== 1) node = node.parentElement;
  if (!node || !node.closest) return null;
  try { return node.closest(TOOL_WINDOW_SELECTOR); } catch (_) { return null; }
}

const DOCK_OVERLAY_FLOOR = Z_LAYERS.DOCK_CHIP;

export function topPortalZ(options = {}) {
  return Math.max(topToolWindowZ(options), DOCK_OVERLAY_FLOOR) + 1;
}


function _onInteract(e) {
  const frame = frameFor(e.target);
  if (frame && !isTopWindow(frame)) raise(frame);
}

if (typeof document !== 'undefined' && typeof window !== 'undefined' && !window.__odyZOrder) {
  window.__odyZOrder = true;
  document.addEventListener('pointerdown', _onInteract, true);
  document.addEventListener('focusin', _onInteract, true);
  window.zOrder = { raise, isTopWindow, isFrontWindow, frameFor, isWindowShown, Z_LAYERS };
}
