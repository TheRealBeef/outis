/** The one list of app windows; every entry point builds from WINDOWS. Opening goes through registerOpener(key,
 * fn) / openWindow(key); no launcher DOM needed. Fields (panel_inventory.py reads them): key window name: /open
 * <key>, open_<key>, tool-window-state id label display name el window element id (null: no tool window) size
 * default size class: 'small' | 'medium' | 'large' popup true: popup, not a window (no dock, no size) close own
 * close control selector (null: launcher toggles) mode memory-modal mode (data-memory-mode) chip modalManager id
 * when not `el` frame element also shown when open combo default open_<key> keybind ('' = unbound) slash false:
 * no /open target of, view view of another window icon registry icon name (ui/widgets/icons.js) svg whole icon
 * ({size} -> <svg>) instead of `icon` privilege user privilege the window needs (false: its launchers hide;
 * server enforces) opener id of a control that also opens it (Settings > Appearance buttons) gate key in
 * window.outisWindowGates; the Windows menu lists it only while true (video/chip.js) */

import { cowSvg } from '../theme/branding.js';
import { icon as drawIcon, CONCEPT } from '../widgets/icons.js';
import { isWindowShown, raise as raiseWindow } from './toolWindowZOrder.js';

export const WINDOWS = [
  { key: 'research', label: 'Research', el: 'research-overlay', size: 'large', close: '#research-panel-close', privilege: 'can_use_research',
    icon: CONCEPT.research },
  { key: 'email', label: 'Email', el: 'email-lib-modal', size: 'medium', close: '#email-lib-close',
    icon: CONCEPT.email },
  { key: 'studio', label: 'Studio', el: 'gallery-modal', size: 'large', close: '#gallery-close',
    icon: CONCEPT.gallery },
  { key: 'library', label: 'Library', el: 'doclib-modal', size: 'large', close: '#doclib-close',
    icon: CONCEPT.library },
  { key: 'projects', label: 'Projects', el: 'project-panel', size: 'medium', close: '#project-panel-close',
    icon: CONCEPT.projects },
  { key: 'chats', label: 'Chats', el: 'chats-window', size: 'medium', close: '#chats-window-close',
    icon: CONCEPT.chats },
  { key: 'running', label: 'Running', el: 'running-window', size: 'medium', close: '#running-window-close',
    icon: 'activity' },
  { key: 'messages', label: 'Messages', el: 'messages-window', size: 'medium', close: '#messages-window-close',
    icon: CONCEPT.messages },
  { key: 'lookout', label: 'Lookout', el: null, popup: true,
    svg: cowSvg },
  { key: 'memory', label: 'Memory', el: 'memory-modal', size: 'large', mode: 'memory', close: '#close-memory-modal', privilege: 'can_manage_memory',
    icon: CONCEPT.memory },
  { key: 'tasks', label: 'Tasks', el: 'todos-modal', size: 'large', close: '#todos-close', combo: 'ctrl+alt+c',
    icon: CONCEPT.tasks },
  { key: 'entities', label: 'Entities', el: 'entities-modal', size: 'large', close: '#entities-close',
    icon: CONCEPT.entities },
  { key: 'skills', label: 'Skills', el: 'memory-modal', size: 'large', mode: 'skills', close: '#close-memory-modal', privilege: 'can_manage_memory',
    icon: CONCEPT.skills },
  { key: 'automations', label: 'Automations', el: 'automations-modal', size: 'large', close: '#automations-close',
    icon: CONCEPT.automations },
  { key: 'trust', label: 'Trust', el: 'trust-modal', size: 'large', close: '#trust-close',
    icon: CONCEPT.trust },
  { key: 'workspace', label: 'Workspace', el: 'workspace-files-modal', size: 'medium', close: '#ws-close',
    icon: CONCEPT.workspace },
  { key: 'plan', label: 'Plan', el: 'plan-window', size: 'small', close: '#plan-window-close',
    icon: CONCEPT.plan },
  { key: 'model_settings', label: 'Models', el: 'model-settings-modal', size: 'medium', close: '#model-settings-close',
    icon: CONCEPT.model_settings },
  { key: 'theme', label: 'Theme', el: 'theme-modal', size: 'small', opener: 'appearance-theme-btn', close: '#close-theme-popup', slash: false },
  { key: 'archive', label: 'Archive & Trash', el: 'archive-window', size: 'large', close: '#archive-window-close',
    icon: CONCEPT.archive },
  { key: 'vault', label: 'Keys', el: 'vault-modal', size: 'medium', opener: 'vault-open-btn', close: '#vault-modal-close',
    icon: CONCEPT.vault },
  { key: 'video', label: 'Video timeline', el: 'video-window', size: 'large', close: '#video-window-close', gate: 'video',
    icon: 'clapperboard' },
  { key: 'storyboard', label: 'Storyboard', el: 'storyboard-window', size: 'large', close: '#storyboard-window-close', gate: 'storyboard',
    icon: 'layout-template' },
  { key: 'calendar', label: 'Calendar', of: 'tasks', view: 'calendar' },
  { key: 'documents', label: 'Documents', of: 'library', view: 'documents' },
  { key: 'gallery', label: 'Gallery', of: 'library', view: 'gallery', icon: CONCEPT.gallery },
  { key: 'trash', label: 'Trash', of: 'archive', view: 'trash' },
];

/** Window's icon as <svg> markup ('' when it has none). */
export function windowIcon(w, opts = {}) {
  if (!w) return '';
  return w.svg ? w.svg({ size: opts.size ?? 16 }) : (w.icon ? drawIcon(w.icon, opts) : '');
}

/** Registry entry for key, or null. */
export function windowByKey(key) {
  return WINDOWS.find(w => w.key === key) || null;
}

/** Real windows (not views). */
export function toolWindows() {
  return WINDOWS.filter(w => !w.of);
}

/** Windows with tool-window element. */
export function elementWindows() {
  return toolWindows().filter(w => w.el);
}

/** window_layout key for element id (registry key; else own id). */
export function layoutKeyFor(id) {
  if (!id) return '';
  for (const w of elementWindows()) {
    if (w.el === id || w.frame === id || w.chip === id) return w.key;
  }
  return id;
}

/** Static controls that open window `w` (its `opener`), painted with its open state. */
export function launcherIds(w) {
  return [w.opener].filter(Boolean);
}

/** Windows with open_<key> shortcut. */
export function shortcutWindows() {
  return toolWindows().filter(w => w.slash !== false);
}

/** Default open_<key> keybinds. */
export function openShortcutDefaults() {
  const out = {};
  for (const w of shortcutWindows()) out[`open_${w.key}`] = w.combo || '';
  return out;
}

/** /open targets, registry order. */
export function slashTargets() {
  return WINDOWS.filter(w => w.slash !== false);
}

/** Window / chip ids modalManager auto-registers (minimise, tab-down). */
export function autoRegisterIds() {
  return [...new Set(elementWindows().map(w => w.chip || w.el))];
}


const _openers = new Map();

/**
 * Open function for window `key`: fn({ toggle, view }) opens or restores it; with toggle, an open window
 * may close. One per key, last wins. Returns an unregister function.
 */
export function registerOpener(key, fn) {
  if (typeof fn !== 'function') throw new TypeError(`registerOpener(${key}): fn must be a function`);
  _openers.set(key, fn);
  return () => { if (_openers.get(key) === fn) _openers.delete(key); };
}

/** True when `key` has a registered opener. */
export function hasOpener(key) {
  return _openers.has(key);
}

function _openByEvent(key, opts) {
  if (typeof window === 'undefined' || typeof CustomEvent === 'undefined') return false;
  const ev = new CustomEvent('outis:open-window', { detail: { key, ...opts }, cancelable: true });
  window.dispatchEvent(ev);
  return ev.defaultPrevented === true;
}

function _runOpener(key, opts) {
  const fn = _openers.get(key);
  if (!fn) return _openByEvent(key, opts);
  try {
    const r = fn(opts);
    if (r && typeof r.catch === 'function') r.catch(err => console.error(`[windows] open ${key}`, err));
  } catch (err) {
    console.error(`[windows] open ${key}`, err);
    return false;
  }
  return true;
}

function _shownWindowEl(w) {
  if (typeof document === 'undefined' || !w.el || w.mode) return null;
  const el = document.getElementById(w.el);
  if (!isWindowShown(el)) return null;
  if (el.querySelector(':scope > .modal-content.modal-closing')) return null;
  if (w.frame && !isWindowShown(document.getElementById(w.frame))) return null;
  return el;
}

/** Open window or view by key through its opener. Returns true when handled. Open window raised, not toggled
 * shut; `{ toggle: true }` toggles. */
export function openWindow(key, { toggle = false, ...extra } = {}) {
  const w = windowByKey(key);
  if (!w) return false;
  const more = Object.keys(extra).length > 0;
  if (w.of === 'tasks') {
    window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: { view: w.view } }));
    return true;
  }
  if (w.of) return _runOpener(w.of, { toggle: false, view: w.view, ...extra });
  const shown = toggle ? null : _shownWindowEl(w);
  if (shown) {
    const frame = (w.frame && document.getElementById(w.frame)) || shown;
    raiseWindow(frame);
    if (more) _runOpener(key, { toggle: false, ...extra });
    return true;
  }
  if (!toggle && w.el && typeof document !== 'undefined') {
    if (!document.getElementById(w.el) && _openPending.has(key)) return true;
    _markOpenPending(key, w.el);
    const ok = _runOpener(key, { toggle, ...extra });
    if (document.getElementById(w.el)) { clearTimeout(_openPending.get(key)); _openPending.delete(key); }
    return ok;
  }
  return _runOpener(key, { toggle, ...extra });
}
const _openPending = new Map();
function _markOpenPending(key, elId) {
  clearTimeout(_openPending.get(key));
  const started = Date.now();
  const tick = () => {
    if (document.getElementById(elId) || Date.now() - started >= 2000) { _openPending.delete(key); return; }
    const t = setTimeout(tick, 50);
    t?.unref?.();
    _openPending.set(key, t);
  };
  const t = setTimeout(tick, 50);
  t?.unref?.();
  _openPending.set(key, t);
}
