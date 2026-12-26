/** Dock areas, stripes and tab groups for tool windows. Layout in `window_layout` pref (server copy wins), keyed
 * by registry key. Shared handles: window.odyWindowLayout, window.odyDockAreas; changes fire
 * `outis:window-layout-prefs`. */

import { layoutKeyFor, windowByKey, elementWindows, toolWindows, openWindow } from './registry.js';
import { isWindowShown, Z_LAYERS } from './toolWindowZOrder.js';
import { isWindowVisible } from './uiVisibility.js?v=20261027b9';
import { getWindowBadge, onBadges, badgeText } from './windowBadges.js';
import { openContextMenu, closeContextMenu, isContextMenuOpen, registerContextMenu } from '../widgets/contextMenu.js';
import { emptyState } from '../widgets/panelStates.js';
import { scopedKey } from '../boot/userScope.js';
import { DIVIDER, resolveOrder, moveItem, moveToOther, moveDivider, groupOf, sameOrder, toFlat, fromFlat } from './stripeOrder.js';
import { icon as svgIcon } from '../widgets/icons.js';
import { esc as _esc } from '../widgets/escape.js';
import Storage from '../boot/storage.js';
import { clamp } from '../widgets/placement.js';

export const AREAS = Object.freeze(['left', 'right', 'top', 'bottom']);
const SIDE_AREAS = ['left', 'right'];
const OPTIONAL_AREAS = ['top', 'bottom'];
export const MODES = Object.freeze(['docked', 'floating', 'overlay']);
export const DOC_KEY = 'doc-editor-pane';
const GROUP_MAX = 3;
const MIN_CHAT_W = 420;
const MIN_CHAT_H = 240;
const MIN_COL_W = 300;
const MIN_ROW_H = 160;
const MIN_SLOT = 140;
export const STRIPE_ICON_SIZES = Object.freeze({
  small: Object.freeze({ bar: 28, btn: 22, icon: 15 }),
  medium: Object.freeze({ bar: 34, btn: 28, icon: 18 }),
  large: Object.freeze({ bar: 40, btn: 34, icon: 22 }),
});
const STRIPE_ICON_DEFAULT = 'medium';
export const WINDOW_SIZES = Object.freeze(['small', 'medium', 'large']);
const TAB_H = 28;
const EDGE_PX = 24;
const SAFE_INSET = 4;
const DRAG_PX = 6;
const LS_BASE = 'outis-window-layout-v1';
const LS_KEY = scopedKey(LS_BASE);
const PREF_KEY = 'window_layout';
const SAVE_DEBOUNCE_MS = 800;
const _reopened = new Set();
const HANDLE_PX = 6;
const CHAT_GUTTER_PX = 48;
const ONE_SIDE_MAX_W = 960;
const TAB_HIDDEN = 'layout-tab-hidden';
const AREA_LABEL = Object.freeze({ left: 'Left', right: 'Right', top: 'Top', bottom: 'Bottom' });
const DEFAULT_STRIPES = Object.freeze({
  chats: 'left', library: 'left', memory: 'left', entities: 'left', skills: 'left', projects: 'left',
  email: 'right', tasks: 'right',
  workspace: 'right', research: 'right', studio: 'right', plan: 'right', model_settings: 'right',
  running: 'right',
  automations: 'bottom', trust: 'bottom',
});
const STRIPE_FALLBACK = 'left';
const DEFAULT_STRIPE_ORDER = Object.freeze(['chats', 'library', 'memory', 'entities', 'skills', 'projects',
  'automations', 'trust', 'email', 'tasks', 'workspace', 'research', 'studio', 'plan', 'model_settings',
  'running']);
const VIEW_OF = Object.freeze({ skills: 'memory' });
const DEFAULT_AREA_ON = Object.freeze({ top: false, bottom: false });
const DEFAULT_SECOND_HALF = new Set(['projects', 'workspace', 'automations', 'trust', 'research', 'studio', 'plan', 'model_settings',
  'running']);
const STRIPE_ORDER_MAX = 64;
// Windows docking on first open until placed otherwise.
const DOCKED_BY_DEFAULT = new Set([DOC_KEY]);
export const DEFAULT_MODES = Object.freeze(['floating', 'docked']);

export const CHAT_KEY = 'chat';
const CHAT_ID = 'chat-container';
export const CENTER = 'center';
const ALL_AREAS = Object.freeze([...AREAS, CENTER]);
const MIN_CHAT_AREA = 360;
const MIN_CHAT_ROW = 240;
const CENTER_HIT = 0.22;
const ICON_CHAT = 'message-circle';

export const CHAT_PANE_CORNERS = Object.freeze(['bottom-right', 'bottom-left', 'top-right', 'top-left']);
const CHAT_PANE_DEFAULTS = Object.freeze({ on: false, corner: 'bottom-right', w: 400, h: 520 });
const CHAT_PANE_MIN = Object.freeze({ w: 300, h: 260 });
const CHAT_PANE_MAX = 2400;
const CHAT_PANE_CORNER_LABEL = Object.freeze({
  'bottom-right': 'Bottom right', 'bottom-left': 'Bottom left', 'top-right': 'Top right', 'top-left': 'Top left',
});

const SWITCH_BAR_DEFAULTS = Object.freeze({ on: true, space: 'reserve', show: 'hidden' });
const SWITCH_BAR_CHOICES = Object.freeze({ space: ['reserve', 'autohide'], show: ['hidden', 'always'] });

const ICON_DOC = 'file-text';
const ICON_MAIL = 'mail';
const ICON_WINDOW = 'app-window';
const ICON_MENU = svgIcon('panel-right', { size: 13 });
const ICON_CLOSE = svgIcon('x', { size: 10 });

const _docked = new Map();
const _transient = new Map();
let _layout = _emptyLayout();
let _saveTimer = null;
let _safeRectFn = null;
let _serverLoaded = false;
let _relayoutQueued = false;
let _lastReserve = '';
let _stripeSig = {};

function _emptyLayout() {
  const areas = {};
  for (const a of ALL_AREAS) areas[a] = { groups: [] };
  return { placements: {}, areas, areaOn: { ...DEFAULT_AREA_ON }, overlay: {}, stripes: {}, defaultMode: 'floating' };
}


function _isDesktop() { return typeof window !== 'undefined' && window.innerWidth > 768 && !window.__outisSignedOut; }
function _posNum(n) { return typeof n === 'number' && Number.isFinite(n) && n > 0; }
function _isArea(a) { return AREAS.includes(a); }
function _isSideArea(a) { return SIDE_AREAS.includes(a); }
function _body() { return (typeof document !== 'undefined' && document.body && document.body.classList) ? document.body : null; }


function _elId(el) {
  return (el && (el.id || (el.dataset && el.dataset.modalId))) || '';
}

/** Window frame of a node. */
function _frameOf(node) {
  if (!node) return null;
  if (node.id === CHAT_ID) return node;
  if (node.classList && node.classList.contains('doc-editor-pane')) return node;
  try {
    return (node.closest && node.closest('.modal, .doc-editor-pane')) || node;
  } catch (_) { return node; }
}

function _keyOf(el) {
  const frame = _frameOf(el);
  if (!frame) return '';
  if (frame.id === CHAT_ID) return CHAT_KEY;
  if (frame.classList && frame.classList.contains('doc-editor-pane')) return DOC_KEY;
  return layoutKeyFor(_elId(frame));
}

/** Windows keeping layout across closes and reloads. */
function _persistable(key) {
  if (!key) return false;
  if (key === DOC_KEY || key === CHAT_KEY) return true;
  const w = windowByKey(key);
  return !!(w && w.el && !w.of && layoutKeyFor(w.el) === key);
}

/** Windows allowed on a stripe (Theme only floats). */
function _stripeWindows() {
  return elementWindows().filter(w => layoutKeyFor(w.el) === w.key && w.key !== 'theme');
}

/** Stripe icons: windows plus views of them (Skills). */
function _stripeEntries() {
  const out = [];
  for (const w of _stripeWindows()) {
    out.push(w);
    for (const [v, base] of Object.entries(VIEW_OF)) if (base === w.key && windowByKey(v)) out.push(windowByKey(v));
  }
  return out;
}

function _isStripeKey(key) {
  return _stripeEntries().some(w => w.key === key);
}

function _frameForKey(key) {
  if (_docked.has(key)) return _docked.get(key).el;
  if (typeof document === 'undefined') return null;
  if (key === DOC_KEY) return document.getElementById(DOC_KEY);
  if (key === CHAT_KEY) return document.getElementById(CHAT_ID);
  const w = windowByKey(key);
  if (w && w.el) return document.getElementById(w.frame || w.el);
  return document.getElementById(key);
}

function _contentOf(el) {
  if (!el) return null;
  if (el.id === CHAT_ID) return el;
  if (el.classList && el.classList.contains('doc-editor-pane')) return el;
  if (el.children) {
    for (const c of el.children) {
      if (c.classList?.contains('modal-content')) return c;
    }
  }
  return (el.querySelector && el.querySelector('.modal-content')) || el;
}

/** Frame key of a view (Skills -> memory). */
function _modeBase(key) { return VIEW_OF[key] || key; }

/** Shared frame shows `key`'s mode. */
function _inMode(key, frame) {
  const w = windowByKey(key);
  if (!w || !w.mode || !frame || !frame.dataset) return true;
  return (frame.dataset.memoryMode || 'memory') === w.mode;
}

function _skillsMode(key, el) {
  return key === 'memory' && !!el && el.dataset && el.dataset.memoryMode === 'skills';
}

function _labelOf(key, el) {
  if (key === DOC_KEY) return 'Document';
  if (key === CHAT_KEY) return 'Chat';
  if (_skillsMode(key, el)) return windowByKey('skills')?.label || 'Skills';
  const w = windowByKey(key);
  if (w) return w.label;
  const h = el && el.querySelector && el.querySelector('.modal-header h4, .modal-header h3');
  return (h && h.textContent && h.textContent.trim()) || 'Window';
}

function _iconOf(key, el = null) {
  if (key === DOC_KEY) return ICON_DOC;
  if (key === CHAT_KEY) return ICON_CHAT;
  if (_skillsMode(key, el)) return windowByKey('skills')?.icon || ICON_WINDOW;
  const w = windowByKey(key);
  if (w && w.icon) return w.icon;
  if (String(key).startsWith('email-reader-')) return ICON_MAIL;
  return ICON_WINDOW;
}

function _svg(name, size = 15) {
  return svgIcon(name, { size });
}


function _loadLocal() {
  try {
    const saved = Storage.getJSON(LS_KEY, null);
    if (saved) _accept(saved);
  } catch (_) {}
}

function _cleanPlacements(src) {
  const out = {};
  for (const [k, v] of Object.entries(src || {})) {
    if (!k || !v || typeof v !== 'object' || !_persistable(k) || k === CHAT_KEY) continue;
    if (v.kind === 'area' && (_isArea(v.area) || v.area === CENTER)) out[k] = { kind: 'area', area: v.area };
    else if (v.kind === 'float') out[k] = { kind: 'float', rect: v.rect && typeof v.rect === 'object' ? { ...v.rect } : null };
    else if (v.kind === 'fullscreen') out[k] = { kind: 'fullscreen' };
    else if (v.kind === 'tile' && typeof v.zone === 'string') out[k] = { kind: 'tile', zone: v.zone };
  }
  return out;
}

function _cleanAreas(src) {
  const out = _emptyLayout().areas;
  const seen = new Set();
  for (const a of ALL_AREAS) {
    const s = src && typeof src === 'object' ? src[a] : null;
    if (!s || typeof s !== 'object') continue;
    if (_posNum(s.size) && a !== CENTER) out[a].size = Math.round(s.size);
    for (const g of (Array.isArray(s.groups) ? s.groups : [])) {
      if (out[a].groups.length >= _groupMax(a)) break;
      const tabs = [];
      for (const k of (Array.isArray(g && g.tabs) ? g.tabs : [])) {
        if (typeof k !== 'string' || !_persistable(k) || seen.has(k)) continue;
        if (k === CHAT_KEY && a === CENTER) continue;
        seen.add(k);
        tabs.push(k);
      }
      if (!tabs.length) continue;
      const grp = { tabs, active: tabs.includes(g.active) ? g.active : tabs[0] };
      if (_posNum(g.frac) && g.frac < 1) grp.frac = g.frac;
      out[a].groups.push(grp);
    }
  }
  return out;
}

function _accept(data) {
  if (!data || typeof data !== 'object') return;
  const next = _emptyLayout();
  next.placements = _cleanPlacements(data.placements);
  next.areas = _cleanAreas(data.areas);
  for (const a of OPTIONAL_AREAS) next.areaOn[a] = !!(data.areaOn && data.areaOn[a] === true);
  if (data.overlay && typeof data.overlay === 'object') {
    for (const [k, v] of Object.entries(data.overlay)) if (v === true && _persistable(k)) next.overlay[k] = true;
  }
  if (data.stripes && typeof data.stripes === 'object') {
    const ok = new Set(_stripeEntries().map(w => w.key));
    for (const [k, v] of Object.entries(data.stripes)) {
      if (ok.has(k) && (v === 'none' || _isArea(v))) next.stripes[k] = v;
    }
  }
  const sb = _cleanSwitchBar(data.switchBar);
  if (sb) next.switchBar = sb;
  const cp = _cleanChatPane(data.chatPane);
  if (cp) next.chatPane = cp;
  if (Object.hasOwn(STRIPE_ICON_SIZES, data.stripeIcons || '')) next.stripeIcons = data.stripeIcons;
  const so = _cleanStripeOrder(data.stripeOrder);
  if (so) next.stripeOrder = so;
  const sizes = _cleanSizes(data.sizes);
  if (sizes) next.sizes = sizes;
  next.defaultMode = DEFAULT_MODES.includes(data.defaultMode) ? data.defaultMode : 'floating';
  if (!_find(CHAT_KEY, next)) _clearCenter(next);
  for (const key of _transient.keys()) {
    const m = _docked.get(key);
    if (m && m.area && !_find(key, next)) _insertInto(next, key, m.area, null, null);
  }
  const prevSizes = _layout.sizes || {};
  _layout = next;
  for (const k of new Set([...Object.keys(prevSizes), ...Object.keys(next.sizes || {})])) {
    if (prevSizes[k] !== (next.sizes || {})[k]) _announceSize(k);
  }
  for (const a of OPTIONAL_AREAS) if (!_layout.areaOn[a]) _foldArea(a);
  _iconsFollowArrangement();
}

/** Stored window in another area than its icon: icon moves there (one stripe each). */
function _iconsFollowArrangement() {
  const keys = new Set(_stripeWindows().map(w => w.key));
  for (const a of AREAS) {
    if (!_on(a)) continue;
    for (const g of _layout.areas[a].groups) {
      for (const k of g.tabs) {
        if (!keys.has(k) || _transient.has(k) || _layout.stripes[k] === 'none') continue;
        if (stripeOf(k) === a) continue;
        if ((DEFAULT_STRIPES[k] || 'none') === a) delete _layout.stripes[k]; else _layout.stripes[k] = a;
      }
    }
  }
}

/** Pref value without transient entries. */
function _serialize() {
  const out = JSON.parse(JSON.stringify(_layout));
  for (const [key, prev] of _transient) {
    for (const a of ALL_AREAS) {
      out.areas[a].groups = out.areas[a].groups
        .map(g => ({ ...g, tabs: g.tabs.filter(k => k !== key) }))
        .filter(g => g.tabs.length)
        .map(g => (g.tabs.includes(g.active) ? g : { ...g, active: g.tabs[0] }));
    }
    if (prev.placement) out.placements[key] = prev.placement; else delete out.placements[key];
    if (prev.stripe) out.stripes[key] = prev.stripe; else delete out.stripes[key];
  }
  for (const k of Object.keys(out.placements)) if (!_persistable(k)) delete out.placements[k];
  // Non-registry windows never stay.
  for (const a of ALL_AREAS) {
    out.areas[a].groups = out.areas[a].groups
      .map(g => ({ ...g, tabs: g.tabs.filter(_persistable) }))
      .filter(g => g.tabs.length)
      .map(g => (g.tabs.includes(g.active) ? g : { ...g, active: g.tabs[0] }));
  }
  out.v = 2;
  return out;
}

const RETIRED_LS_PREFIXES = ['outis-edge-dock-width:', 'outis-modal-remembered-dock-'];
const RETIRED_LS_KEYS = ['outis-email-doc-split-width', LS_BASE];

function _dropRetiredStores() {
  Storage.keys()
    .filter(k => RETIRED_LS_KEYS.includes(k) || RETIRED_LS_PREFIXES.some(p => k.startsWith(p)))
    .forEach(k => Storage.remove(k));
}

function _putPref(keepalive = false) {
  try {
    fetch(`/api/prefs/${PREF_KEY}`, {
      method: 'PUT',
      credentials: 'same-origin',
      keepalive,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ value: _serialize() }),
    }).catch(() => {});
  } catch (_) {}
}

function _save() {
  const value = _serialize();
  Storage.setJSON(LS_KEY, value);
  if (_saveTimer) clearTimeout(_saveTimer);
  _saveTimer = setTimeout(() => { _saveTimer = null; _putPref(); }, SAVE_DEBOUNCE_MS);
}

function _flushSave() {
  if (!_saveTimer) return;
  clearTimeout(_saveTimer);
  _saveTimer = null;
  _putPref(true);
}
if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('pagehide', _flushSave);
  if (typeof document !== 'undefined' && document.addEventListener) {
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') _flushSave(); });
  }
}

function _announcePrefs() {
  try {
    window.dispatchEvent(new CustomEvent('outis:window-layout-prefs', {
      detail: { switchBar: switchBarPrefs(), chatPane: chatPanePrefs(), dock: layoutState() },
    }));
  } catch (_) {}
}

function _onStorage(e) {
  if (!e || e.key !== LS_KEY || !e.newValue) return;
  let data = null;
  try { data = JSON.parse(e.newValue); } catch (_) { return; }
  if (!data || typeof data !== 'object' || JSON.stringify(_serialize()) === JSON.stringify(data)) return;
  _accept(data);
  _reconcile();
  relayout();
  _announcePrefs();
}
if (typeof window !== 'undefined' && window.addEventListener) window.addEventListener('storage', _onStorage);

/** Pull server copy once (wins over local cache). */
export async function loadServerLayout() {
  if (_serverLoaded) return;
  if (window.__outisSignedOut) return;
  _serverLoaded = true;
  try {
    const r = await fetch(`/api/prefs/${PREF_KEY}`, { credentials: 'same-origin' });
    if (!r.ok) return;
    const data = await r.json();
    if (data && data.value && typeof data.value === 'object') {
      _accept(data.value);
      Storage.setJSON(LS_KEY, _serialize());
      _reconcile();
      relayout();
      _announcePrefs();
    }
  } catch (_) {} finally {
    _serverDone = true;
  }
}

let _serverDone = false;
let _healDone = false;
let _healTries = 0;
const HEAL_POLL_MS = 250;
const HEAL_MAX_TRIES = 120;

function _healPending() {
  if (!_serverDone && !window.__outisSignedOut) return true;
  if (window.toolWindows?.isRestoring?.()) return true;
  try { if (window.__odyWindowRestores?.size) return true; } catch (_) {}
  return false;
}

/** Chat in an area with no centre window shown? (pure) */
export function chatDockStranded() {
  if (!chatArea()) return false;
  return !_layout.areas[CENTER].groups.some(_groupOpen);
}

// Poll never keeps node alive.
function _healTimer() {
  const t = setTimeout(_healChatDock, HEAL_POLL_MS);
  if (t && typeof t.unref === 'function') t.unref();
}

function _healChatDock() {
  if (_healDone) return;
  if (_healPending() && ++_healTries < HEAL_MAX_TRIES) { _healTimer(); return; }
  _healDone = true;
  if (!_isDesktop() || !chatDockStranded()) return;
  chatToCenter();
}

export function rememberPlacement(el, placement) {
  const key = _keyOf(el);
  if (!key || !placement || !_persistable(key)) return;
  if (_transient.has(key)) {
    _transient.get(key).placement = { ...placement, at: Date.now() };
    return;
  }
  _layout.placements[key] = { ...placement, at: Date.now() };
  _save();
}

export function placementFor(el) {
  const key = _keyOf(el);
  return key ? (_layout.placements[key] || null) : null;
}


/** Known keys/values only; null when nothing usable. */
function _cleanSwitchBar(v) {
  if (!v || typeof v !== 'object') return null;
  const out = {};
  if (typeof v.on === 'boolean') out.on = v.on;
  for (const k of Object.keys(SWITCH_BAR_CHOICES)) {
    if (SWITCH_BAR_CHOICES[k].includes(v[k])) out[k] = v[k];
  }
  return Object.keys(out).length ? out : null;
}

export function switchBarPrefs() {
  return { ...SWITCH_BAR_DEFAULTS, ...(_layout.switchBar || {}) };
}

export function setSwitchBarPrefs(patch) {
  const next = _cleanSwitchBar({ ...switchBarPrefs(), ...(patch || {}) });
  if (!next) return switchBarPrefs();
  _layout.switchBar = next;
  _save();
  _announcePrefs();
  return switchBarPrefs();
}


function _cleanChatPane(v) {
  if (!v || typeof v !== 'object') return null;
  const out = {};
  if (typeof v.on === 'boolean') out.on = v.on;
  if (CHAT_PANE_CORNERS.includes(v.corner)) out.corner = v.corner;
  if (_posNum(v.w)) out.w = Math.round(clamp(v.w, CHAT_PANE_MIN.w, CHAT_PANE_MAX));
  if (_posNum(v.h)) out.h = Math.round(clamp(v.h, CHAT_PANE_MIN.h, CHAT_PANE_MAX));
  return Object.keys(out).length ? out : null;
}

/** {on, corner, w, h} of messenger corner pane. */
export function chatPanePrefs() {
  return { ...CHAT_PANE_DEFAULTS, ...(_layout.chatPane || {}) };
}

export function setChatPanePrefs(patch) {
  const next = _cleanChatPane({ ...chatPanePrefs(), ...(patch || {}) });
  if (!next) return chatPanePrefs();
  _layout.chatPane = next;
  _save();
  _announcePrefs();
  return chatPanePrefs();
}


function _find(key, layout = _layout) {
  for (const a of ALL_AREAS) {
    const groups = layout.areas[a].groups;
    for (let gi = 0; gi < groups.length; gi++) {
      if (groups[gi].tabs.includes(key)) return { area: a, gi, group: groups[gi] };
    }
  }
  return null;
}

function _removeKey(key, layout = _layout) {
  for (const a of ALL_AREAS) {
    const area = layout.areas[a];
    const before = area.groups.length;
    area.groups = area.groups
      .map(g => (g.tabs.includes(key) ? { ...g, tabs: g.tabs.filter(k => k !== key) } : g))
      .filter(g => g.tabs.length);
    area.groups.forEach(g => { if (!g.tabs.includes(g.active)) g.active = g.tabs[0]; });
    if (area.groups.length !== before) area.groups.forEach(g => { delete g.frac; });
  }
}

/** Centre has one group; areas GROUP_MAX. */
function _groupMax(area) { return area === CENTER ? 1 : GROUP_MAX; }

/** Centre windows float again. */
function _clearCenter(layout) {
  for (const g of layout.areas[CENTER].groups) {
    for (const k of g.tabs) {
      const p = layout.placements[k];
      if (p && p.kind === 'area' && p.area === CENTER) delete layout.placements[k];
    }
  }
  layout.areas[CENTER].groups = [];
}

/** Stored group has an open docked member? */
function _groupOpen(g) {
  return g.tabs.some(k => _docked.has(k));
}

/**
 * Put `key` into `area`: tab of group `tabGi`, or new group before `atGi` (null = end).
 * Full area drops empty groups first, then stacks into nearest.
 */
function _insertInto(layout, key, area, atGi, tabGi) {
  const groups = layout.areas[area].groups;
  if (tabGi != null && groups[tabGi]) {
    groups[tabGi].tabs.push(key);
    groups[tabGi].active = key;
    return;
  }
  if (groups.length >= _groupMax(area)) {
    const keep = groups.filter(g => _groupOpen(g));
    if (keep.length < groups.length) {
      const target = atGi == null ? null : groups[Math.min(atGi, groups.length - 1)];
      layout.areas[area].groups = keep;
      const idx = target ? keep.indexOf(target) : -1;
      atGi = idx >= 0 ? idx : (atGi == null ? null : keep.length);
      return _insertInto(layout, key, area, atGi, null);
    }
    const gi = atGi == null ? groups.length - 1 : clamp(atGi > 0 ? atGi - 1 : 0, 0, groups.length - 1);
    groups[gi].tabs.push(key);
    groups[gi].active = key;
    return;
  }
  const at = atGi == null ? groups.length : clamp(atGi, 0, groups.length);
  groups.splice(at, 0, { tabs: [key], active: key });
  groups.forEach(g => { delete g.frac; });
}

/** Area off: its windows move to the left area's end; stored stripes kept (back when on). */
function _foldArea(area) {
  if (_isSideArea(area)) return;
  const groups = _layout.areas[area].groups;
  if (groups.length) {
    for (const g of groups) {
      for (const k of g.tabs) _insertInto(_layout, k, STRIPE_FALLBACK, null, null);
    }
    _layout.areas[area].groups = [];
  }
  for (const [k, p] of Object.entries(_layout.placements)) if (p.kind === 'area' && p.area === area) p.area = STRIPE_FALLBACK;
  for (const m of _docked.values()) if (m.area === area) m.area = STRIPE_FALLBACK;
}

/** Docked windows missing from arrangement go back to their area. */
function _reconcile() {
  _syncChat();
  for (const [key, m] of _docked) {
    if (key === CHAT_KEY) continue;
    if (!_find(key)) _insertInto(_layout, key, (_isArea(m.area) || m.area === CENTER) && _on(m.area) ? m.area : 'right', null, null);
  }
}

function _on(area) {
  if (area === CENTER) return _docked.has(CHAT_KEY);
  return _isSideArea(area) || _layout.areaOn[area] === true;
}


function _chatEl() {
  return typeof document !== 'undefined' ? document.getElementById(CHAT_ID) : null;
}

/** Chat's area (null = centre, home). */
export function chatArea() {
  const at = _find(CHAT_KEY);
  return at && _isArea(at.area) && _on(at.area) ? at.area : null;
}

/** Chat laid out in an area now (desktop)? */
export function isChatDocked() { return _docked.has(CHAT_KEY); }

/** Sync chat runtime state with stored arrangement. */
function _syncChat() {
  const el = _chatEl();
  const want = !!(el && _isDesktop() && chatArea());
  if (want && !_docked.has(CHAT_KEY)) {
    _docked.set(CHAT_KEY, { el, content: null, area: chatArea() });
  } else if (!want && _docked.has(CHAT_KEY)) {
    _docked.delete(CHAT_KEY);
    if (el) el.classList.remove(TAB_HIDDEN);
  }
  if (!_docked.has(CHAT_KEY) && _isDesktop() && _layout.areas[CENTER].groups.length) {
    const open = _layout.areas[CENTER].groups.flatMap(g => g.tabs).filter(k => _docked.has(k));
    _clearCenter(_layout);
    for (const k of open) {
      _insertInto(_layout, k, 'right', null, null);
      if (_persistable(k) && !_transient.has(k)) _layout.placements[k] = { kind: 'area', area: 'right', at: Date.now() };
    }
  }
}


export function setSafeRectProvider(fn) { _safeRectFn = fn; }

function _safe() {
  if (_safeRectFn) return _safeRectFn();
  return { left: SAFE_INSET, top: SAFE_INSET, right: window.innerWidth - SAFE_INSET, bottom: window.innerHeight - SAFE_INSET };
}

function _lookoutW() {
  const body = _body();
  if (!body || !body.classList.contains('lookout-docked')) return 0;
  const r = document.getElementById('lookout-pane')?.getBoundingClientRect?.();
  return r && r.width ? Math.round(r.width) : 0;
}

function _chatPrefWidth() {
  let max = 800;
  try {
    const h = document.querySelector('.chat-history');
    const v = h ? parseFloat(getComputedStyle(h).getPropertyValue('--chat-max')) : NaN;
    if (Number.isFinite(v) && v > 0) max = v;
  } catch {}
  return Math.max(MIN_CHAT_W, max + CHAT_GUTTER_PX);
}

function _opp(area) { return { left: 'right', right: 'left', top: 'bottom', bottom: 'top' }[area]; }
function _minSize(area) {
  if (_holdsChat(area)) return _isSideArea(area) ? MIN_CHAT_AREA : MIN_CHAT_ROW;
  return _isSideArea(area) ? MIN_COL_W : MIN_ROW_H;
}
function _minChat(area) { return _isSideArea(area) ? MIN_CHAT_W : MIN_CHAT_H; }
function _axisLen(area, inner) { return _isSideArea(area) ? inner.r - inner.l : inner.b - inner.t; }

function _holdsChat(area) {
  const m = _docked.get(CHAT_KEY);
  return !!(m && _find(CHAT_KEY)?.area === area);
}

function _defaultSize(area, inner, oppActive) {
  const len = _axisLen(area, inner);
  if (_holdsChat(area)) {
    return _isSideArea(area)
      ? Math.round(Math.min(720, Math.max(MIN_CHAT_AREA, len * 0.4)))
      : Math.round(Math.min(480, Math.max(MIN_CHAT_ROW, len * 0.42)));
  }
  if (_isSideArea(area)) {
    if (!oppActive) {
      const want = Math.min(ONE_SIDE_MAX_W, len - _chatPrefWidth());
      return Math.round(clamp(want, MIN_COL_W, len - MIN_CHAT_W));
    }
    return Math.round(clamp(len * 0.32, 360, 620));
  }
  return Math.round(clamp(len * 0.34, 220, 360));
}

/** Cross-axis size of `area`, clamped for chat minimum; null = no room. */
function _size(area, inner, active) {
  const len = _axisLen(area, inner);
  const opp = _opp(area);
  const oppActive = !!active[opp];
  const oppSize = oppActive ? (_layout.areas[opp].size || _defaultSize(opp, inner, true)) : 0;
  const max = len - oppSize - _minChat(area);
  if (max < _minSize(area)) return null;
  const want = _layout.areas[area].size || _defaultSize(area, inner, oppActive);
  return Math.round(clamp(want, _minSize(area), max));
}

function _visGroups(area, exclude = null) {
  const out = [];
  _layout.areas[area].groups.forEach((g, gi) => {
    const keys = g.tabs.filter(k => k !== exclude && _docked.has(k) && _docked.get(k).el.isConnected !== false);
    if (keys.length) out.push({ gi, keys, active: keys.includes(g.active) ? g.active : keys[0], frac: g.frac });
  });
  return out;
}

function _fracs(vis) {
  const f = vis.map(g => (_posNum(g.frac) ? g.frac : 0));
  if (f.length && f.every(x => x > 0)) {
    const sum = f.reduce((a, b) => a + b, 0);
    return f.map(x => x / sum);
  }
  return vis.map(() => 1 / Math.max(1, vis.length));
}

/**
 * Whole dock layout: workspace, stripe widths, inner rect, groups, area rects.
 * `exclude`: key treated as undocked; `extra`: area gets one more group.
 */
function _geometry({ exclude = null, extra = null } = {}) {
  const sf = _safe();
  const o = { l: sf.left - SAFE_INSET, t: sf.top - SAFE_INSET, r: sf.right + SAFE_INSET - _lookoutW(), b: sf.bottom + SAFE_INSET };
  const bar = _stripeDims().bar;
  const s = { left: bar, right: bar, top: _on('top') ? bar : 0, bottom: _on('bottom') ? bar : 0 };
  const inner = { l: o.l + s.left, r: o.r - s.right, t: o.t + s.top, b: o.b - s.bottom };
  const vis = {};
  const active = {};
  for (const a of AREAS) {
    vis[a] = _on(a) ? _visGroups(a, exclude) : [];
    active[a] = vis[a].length > 0 || extra === a;
  }
  const size = {};
  const room = {};
  for (const a of AREAS) {
    const sz = active[a] ? _size(a, inner, active) : 0;
    room[a] = sz !== null;
    size[a] = active[a] ? (sz || _minSize(a)) : 0;
  }
  const rects = {
    left: { left: inner.l, top: inner.t, width: size.left, height: Math.max(0, inner.b - inner.t) },
    right: { left: inner.r - size.right, top: inner.t, width: size.right, height: Math.max(0, inner.b - inner.t) },
  };
  const ml = inner.l + size.left;
  const mr = inner.r - size.right;
  rects.top = { left: ml, top: inner.t, width: Math.max(0, mr - ml), height: size.top };
  rects.bottom = { left: ml, top: inner.b - size.bottom, width: Math.max(0, mr - ml), height: size.bottom };
  const res = (a) => vis[a].some(grp => !_isOverlay(grp.active));
  const cl = inner.l + (res('left') ? size.left : 0);
  const cr = inner.r - (res('right') ? size.right : 0);
  const ct = inner.t + (res('top') ? size.top : 0);
  const cb = inner.b - (res('bottom') ? size.bottom : 0);
  rects.center = { left: cl, top: ct, width: Math.max(0, cr - cl), height: Math.max(0, cb - ct) };
  vis.center = _on(CENTER) ? _visGroups(CENTER, exclude) : [];
  return { o, s, inner, vis, active, size, room, rects };
}

function _groupRects(area, rect, fracs) {
  const vertical = _isSideArea(area);
  const total = vertical ? rect.height : rect.width;
  const end = vertical ? rect.top + rect.height : rect.left + rect.width;
  let pos = vertical ? rect.top : rect.left;
  return fracs.map((f, i) => {
    const len = i === fracs.length - 1 ? end - pos : Math.round(total * f);
    const r = vertical
      ? { left: rect.left, top: pos, width: rect.width, height: len }
      : { left: pos, top: rect.top, width: len, height: rect.height };
    pos += len;
    return r;
  });
}

function _inRect(x, y, r) {
  return r && r.width > 0 && r.height > 0 && x >= r.left && x < r.left + r.width && y >= r.top && y < r.top + r.height;
}

function _stripeRect(area, g) {
  const { o, s, inner } = g;
  if (area === 'left') return { left: o.l, top: inner.t, width: s.left, height: inner.b - inner.t };
  if (area === 'right') return { left: o.r - s.right, top: inner.t, width: s.right, height: inner.b - inner.t };
  if (area === 'top') return { left: o.l, top: o.t, width: o.r - o.l, height: s.top };
  return { left: o.l, top: o.b - s.bottom, width: o.r - o.l, height: s.bottom };
}


/** Zone for new group in `area` at slot under `pos`. */
function _newGroupZone(area, pos, exclude) {
  if (!_on(area)) return null;
  const g = _geometry({ exclude, extra: area });
  if (!g.room[area]) return null;
  const vis = g.vis[area];
  const rect = g.rects[area];
  const vertical = _isSideArea(area);
  if (vis.length >= GROUP_MAX) {
    const rects = _groupRects(area, rect, _fracs(vis));
    let i = rects.findIndex(r => (vertical ? pos < r.top + r.height : pos < r.left + r.width));
    if (i < 0) i = rects.length - 1;
    return { name: `dock-${area}`, side: area, area, index: i, tab: i, rect: rects[i] };
  }
  const slots = vis.length + 1;
  const start = vertical ? rect.top : rect.left;
  const len = (vertical ? rect.height : rect.width) / slots;
  const index = clamp(Math.floor((pos - start) / len), 0, slots - 1);
  const r = vertical
    ? { left: rect.left, top: rect.top + index * len, width: rect.width, height: len }
    : { left: rect.left + index * len, top: rect.top, width: len, height: rect.height };
  return { name: `dock-${area}`, side: area, area, index, tab: null, rect: r };
}

/** Drop zone near `side` edge; null when no room beside chat. */
export function zoneAt(side, y, exclude = null) {
  if (!_isSideArea(side)) return null;
  return _newGroupZone(side, y, _exKey(exclude));
}

/** Drag's key: element or key string ('chat'). */
function _exKey(exclude) {
  if (!exclude) return null;
  return typeof exclude === 'string' ? exclude : _keyOf(exclude);
}

/** Centre as drop target while chat is in an area. */
function _centerZone(x, y, g) {
  if (!_on(CENTER)) return null;
  const r = g.rects.center;
  if (!r || r.width <= 0 || r.height <= 0) return null;
  const hit = {
    left: r.left + r.width * CENTER_HIT, top: r.top + r.height * CENTER_HIT,
    width: r.width * (1 - 2 * CENTER_HIT), height: r.height * (1 - 2 * CENTER_HIT),
  };
  if (!_inRect(x, y, hit)) return null;
  return { name: `dock-${CENTER}`, side: CENTER, area: CENTER, index: 0, tab: g.vis.center.length ? 0 : null, rect: { ...r } };
}

/** Drop zone under pointer: stripe, docked group (centre = tab, thirds = split) or area edge. */
export function zoneAtPoint(x, y, exclude = null) {
  if (!_isDesktop()) return null;
  const ex = _exKey(exclude);
  const g = _geometry({ exclude: ex });
  for (const a of AREAS) {
    if (!_on(a)) continue;
    if (_inRect(x, y, _stripeRect(a, g))) return _newGroupZone(a, _isSideArea(a) ? y : x, ex);
  }
  for (const a of AREAS) {
    const vis = g.vis[a];
    if (!vis.length) continue;
    const rects = _groupRects(a, g.rects[a], _fracs(vis));
    for (let i = 0; i < vis.length; i++) {
      const r = rects[i];
      if (!_inRect(x, y, r)) continue;
      const vertical = _isSideArea(a);
      const rel = vertical ? (y - r.top) / r.height : (x - r.left) / r.width;
      const split = rel < 1 / 3 ? 'before' : rel > 2 / 3 ? 'after' : null;
      if (!split || vis.length >= GROUP_MAX) {
        return { name: `dock-${a}`, side: a, area: a, index: i, tab: i, rect: r };
      }
      const half = vertical
        ? { left: r.left, top: split === 'before' ? r.top : r.top + r.height / 2, width: r.width, height: r.height / 2 }
        : { left: split === 'before' ? r.left : r.left + r.width / 2, top: r.top, width: r.width / 2, height: r.height };
      return { name: `dock-${a}`, side: a, area: a, index: split === 'before' ? i : i + 1, tab: null, rect: half };
    }
  }
  if (_on('bottom') && y >= g.o.b - EDGE_PX && y <= g.o.b) return _newGroupZone('bottom', x, ex);
  if (_on('top') && y <= g.o.t + EDGE_PX && y >= g.o.t) return _newGroupZone('top', x, ex);
  return _centerZone(x, y, g);
}


export function sideOf(el) {
  const key = _keyOf(el);
  const m = key ? _docked.get(key) : null;
  return m && m.el === _frameOf(el) ? m.area : null;
}

export function isDocked(el) { return !!sideOf(el); }

/** Keep a placed floating rect (moved / resized) for undock; none = size class applies. */
function _snapshotFloat(content) {
  if (!content || content.dataset._tilePreSnap) return;
  if (!content.style.left && !content.style.top && !content.style.width && !content.style.height) return;
  const r = content.getBoundingClientRect();
  content.dataset._tilePreSnap = JSON.stringify({
    position: 'fixed',
    left: content.style.left || (Math.round(r.left) + 'px'),
    top: content.style.top || (Math.round(r.top) + 'px'),
    width: content.style.width || (r.width ? Math.round(r.width) + 'px' : ''),
    height: content.style.height || (r.height ? Math.round(r.height) + 'px' : ''),
    maxHeight: content.style.maxHeight,
    transform: content.style.transform,
  });
}

/** Visible group position -> stored group index. */
function _storedIndex(area, visPos, exclude) {
  const vis = _visGroups(area, exclude);
  if (visPos == null) return null;
  if (visPos < vis.length) return vis[Math.max(0, visPos)].gi;
  return vis.length ? vis[vis.length - 1].gi + 1 : null;
}

/**
 * Dock `el` into `area` as new group at visible slot `index`, or tab (opts.tab).
 * remember=false: restore; transient: undone on close; half: stripe-half slot.
 */
export function dock(el, area, index = 0, { remember = true, tab = null, transient = false, half = null } = {}) {
  const frame = _frameOf(el);
  const center = area === CENTER;
  if (!frame || !(_isArea(area) || center) || !_on(area)) return false;
  const key = _keyOf(frame);
  if (!key) return false;
  if (key === CHAT_KEY) return center ? chatToCenter() : dockChat(area, index, { tab });
  const content = _contentOf(frame);
  if (!center) {
    const g = _geometry({ exclude: key, extra: area });
    if (!g.room[area]) {
      const alt = _roomyOpenArea(key, area, g);
      _noRoomToast(frame, key, area, alt);
      if (!alt) return false;
      area = alt;
      half = null;
    }
  }
  const wasTransient = _transient.has(key);
  if (transient && !wasTransient && !_find(key) && _persistable(key)) {
    _transient.set(key, { placement: _layout.placements[key] || null, stripe: _layout.stripes[key] || null });
  } else if (transient && !_persistable(key)) {
    if (!wasTransient) _transient.set(key, { placement: null, stripe: null });
  } else if (!transient && wasTransient) {
    _transient.delete(key);
  }
  _removeKey(key);
  if (half && !center) _insertHalf(key, area, half);
  else {
    const atGi = tab == null ? _storedIndex(area, index, key) : null;
    const tabGi = tab == null ? null : _storedIndex(area, tab, key);
    _insertInto(_layout, key, area, atGi, tabGi);
  }
  if (!_docked.has(key)) _snapshotFloat(content);
  _docked.set(key, { el: frame, content, area });
  if (frame.classList) frame.classList.add('modal-col-docked');
  if (key === DOC_KEY && frame.classList) frame.classList.add('doc-windowed');
  if (content && content.dataset) content.dataset._tileZone = `dock-${area}`;
  if (_persistable(key) && !transient) {
    _layout.placements[key] = { kind: 'area', area, at: Date.now() };
    if (!center && _layout.stripes[key] !== 'none' && stripeOf(key) !== area && _stripeWindows().some(w => w.key === key)) {
      if (DEFAULT_STRIPES[key] === area) delete _layout.stripes[key];
      else _layout.stripes[key] = area;
    }
  }
  relayout();
  if (remember || transient) _save();
  _announceDock();
  return true;
}

function _roomyOpenArea(key, area, g) {
  const order = [_opp(area), ...AREAS.filter(a => a !== area && a !== _opp(area))];
  return order.find(a => _on(a) && g.vis[a] && g.vis[a].length > 0 && _geometry({ exclude: key, extra: a }).room[a]) || null;
}

const _noRoomAt = new Map();
function _noRoomToast(frame, key, area, alt) {
  if (!isWindowShown(frame)) return;
  const now = Date.now();
  if (now - (_noRoomAt.get(key) || 0) < 4000) return;
  _noRoomAt.set(key, now);
  const label = windowByKey(key)?.label || 'This window';
  const w = typeof window !== 'undefined' ? window.innerWidth : 0;
  const msg = alt
    ? `${label}: no room for a ${area} area at ${w} px, so it docked in the ${alt} area.`
    : `${label}: no room to dock at ${w} px (the chat needs ${MIN_CHAT_W} px), so it floats. Close a docked window or widen the window.`;
  try { window.uiModule?.showToast?.(msg, { duration: 5000 }); } catch (_) {}
}

/** Chat into `area` as new group at `index`, or as tab. */
export function dockChat(area, index = 99, { tab = null, remember = true } = {}) {
  const el = _chatEl();
  if (!el || !_isDesktop() || !_isArea(area) || !_on(area)) return false;
  _healDone = true;
  const g = _geometry({ exclude: CHAT_KEY, extra: area });
  if (!g.room[area]) return false;
  _removeKey(CHAT_KEY);
  const atGi = tab == null ? _storedIndex(area, index, CHAT_KEY) : null;
  const tabGi = tab == null ? null : _storedIndex(area, tab, CHAT_KEY);
  _insertInto(_layout, CHAT_KEY, area, atGi, tabGi);
  _docked.set(CHAT_KEY, { el, content: null, area });
  relayout();
  const doc = document.getElementById(DOC_KEY);
  if (doc && isWindowShown(doc) && !_docked.has(DOC_KEY) && !doc.classList.contains('doc-host-library')
      && !doc.classList.contains('tool-fullscreen')) {
    dock(doc, CENTER, 0, { remember });
  }
  if (remember) _save();
  _announceDock();
  return true;
}

/** Chat back to centre; centre windows take its area place. */
export function chatToCenter() {
  const at = _find(CHAT_KEY);
  const el = _chatEl();
  if (!at) {
    if (_docked.delete(CHAT_KEY) && el) el.classList.remove(TAB_HIDDEN);
    return true;
  }
  const prevArea = _isArea(at.area) && _on(at.area) ? at.area : 'right';
  const shared = at.group.tabs.length > 1;
  const gi = at.gi;
  _removeKey(CHAT_KEY);
  _docked.delete(CHAT_KEY);
  if (el) el.classList.remove(TAB_HIDDEN);
  const groups = _layout.areas[CENTER].groups;
  const moving = groups.flatMap(g => g.tabs);
  const active = groups[0] && groups[0].active;
  _layout.areas[CENTER].groups = [];
  const order = moving.filter(k => k !== active).concat(active && moving.includes(active) ? [active] : []);
  let target = shared ? gi : null;
  for (const k of order) {
    if (target == null) {
      _insertInto(_layout, k, prevArea, gi, null);
      target = _find(k)?.gi ?? null;
    } else {
      _insertInto(_layout, k, prevArea, null, target);
    }
    if (_persistable(k) && !_transient.has(k)) _layout.placements[k] = { kind: 'area', area: prevArea, at: Date.now() };
    const m = _docked.get(k);
    if (m) {
      m.area = prevArea;
      if (m.content && m.content.dataset) m.content.dataset._tileZone = `dock-${prevArea}`;
    }
  }
  relayout();
  _save();
  _announceDock();
  return true;
}

function _clearRect(content) {
  if (!content) return;
  ['position', 'left', 'top', 'width', 'height', 'max-height', 'max-width', 'margin', 'transform', 'right', 'bottom', 'border-radius']
    .forEach((p) => content.style.removeProperty(p));
}

function _clampIntoFreeSoon(content) {
  const fa = window.odyFreeArea;
  if (!fa || typeof fa.clampToFree !== 'function' || typeof requestAnimationFrame !== 'function') return;
  const placed = content.style.left + '|' + content.style.top;
  requestAnimationFrame(() => requestAnimationFrame(() => {
    try {
      const frame = _frameOf(content);
      if (!content.isConnected || (frame && frame.classList.contains('modal-col-docked'))) return;
      if (content.style.left + '|' + content.style.top !== placed) return;
      const r = content.getBoundingClientRect();
      if (!r.width || !r.height) return;
      const c = fa.clampToFree({ left: r.left, top: r.top, width: r.width, height: r.height });
      if (!(c.width > 0 && c.height > 0)) return;
      if (c.left !== Math.round(r.left)) content.style.left = c.left + 'px';
      if (c.top !== Math.round(r.top)) content.style.top = c.top + 'px';
      if (c.width < Math.round(r.width)) content.style.width = c.width + 'px';
      if (c.height < Math.round(r.height)) content.style.height = c.height + 'px';
    } catch (_) {}
  }));
}

function _restoreFloat(content) {
  _clearRect(content);
  if (content.dataset._tilePreSnap) {
    try { Object.assign(content.style, JSON.parse(content.dataset._tilePreSnap)); } catch (_) {}
    if (!content.style.position) content.style.position = 'fixed';
    try {
      const r = content.getBoundingClientRect();
      const vw = window.innerWidth, vh = window.innerHeight;
      if (r.width && (r.left < 8 || r.right > vw - 8)) content.style.left = Math.round(clamp(r.left, 8, vw - r.width - 8)) + 'px';
      if (r.height && (r.top < 4 || r.bottom > vh - 8)) content.style.top = Math.round(clamp(r.top, 4, vh - r.height - 8)) + 'px';
    } catch (_) {}
    _clampIntoFreeSoon(content);
  }
  delete content.dataset._tilePreSnap;
}

/**
 * Take `el` out of its area. restore=true: floating geometry back, leaves arrangement
 * (unless keep=true). restore=false: stays in arrangement. Transient dock forgotten.
 */
export function undock(el, { restore = true, keep = !restore } = {}) {
  const frame = _frameOf(el);
  const key = _keyOf(frame);
  if (key === CHAT_KEY) return _docked.has(CHAT_KEY) ? chatToCenter() : false;
  const m = key ? _docked.get(key) : null;
  if (!m || m.el !== frame) return false;
  _docked.delete(key);
  const content = m.content;
  if (frame.classList) frame.classList.remove('modal-col-docked', TAB_HIDDEN);
  if (content && content.classList) content.classList.remove(TAB_HIDDEN, 'dockarea-overlay');
  if (content) {
    if (restore) _restoreFloat(content);
    else { _clearRect(content); delete content.dataset._tilePreSnap; }
    delete content.dataset._tileZone;
  }
  if (key === DOC_KEY && frame.classList && !restore) frame.classList.remove('doc-windowed');
  if (_transient.has(key) && !(restore && keep)) {
    const prev = _transient.get(key);
    _transient.delete(key);
    _removeKey(key);
    if (_persistable(key)) {
      if (prev.placement) _layout.placements[key] = prev.placement; else delete _layout.placements[key];
      if (prev.stripe) _layout.stripes[key] = prev.stripe; else delete _layout.stripes[key];
    }
  } else if (!keep) {
    _removeKey(key);
    delete _layout.overlay[key];
    if (_layout.placements[key] && _layout.placements[key].kind === 'area') delete _layout.placements[key];
  }
  relayout();
  _save();
  _announceDock();
  return true;
}

/** Put opened window back into stored place. Returns true when docked. */
export function redock(el) {
  const frame = _frameOf(el);
  const key = _keyOf(frame);
  if (!key || !_isDesktop()) return false;
  if (_docked.has(key)) return true;
  let at = _find(key);
  if (!at) {
    const p = _layout.placements[key];
    if (p && p.kind === 'area' && _on(p.area)) return dock(frame, p.area, 99, { remember: false, half: _halfOf(key, p.area) });
    return false;
  }
  if (!_on(at.area) || key === CHAT_KEY) return false;
  const half = at.area === CENTER ? null : _halfOf(key, at.area);
  if (half && _halfGroups(key, at.area, half, true).some(i => _layout.areas[at.area].groups[i] !== at.group)) {
    _removeKey(key);
    _insertHalf(key, at.area, half);
    at = _find(key);
    if (!at) return false;
  }
  const content = _contentOf(frame);
  if (at.area !== CENTER) {
    const g = _geometry({ exclude: key, extra: at.area });
    if (!g.room[at.area]) return false;
  }
  _snapshotFloat(content);
  let restoring = false;
  try { restoring = !!window.toolWindows?.isRestoring?.(); } catch (_) {}
  if (_reopened.delete(key)) restoring = true;
  if (!restoring || !at.group.tabs.includes(at.group.active)) at.group.active = key;
  _docked.set(key, { el: frame, content, area: at.area });
  if (frame.classList) frame.classList.add('modal-col-docked');
  if (key === DOC_KEY && frame.classList) frame.classList.add('doc-windowed');
  if (content && content.dataset) content.dataset._tileZone = `dock-${at.area}`;
  relayout();
  _announceDock();
  return true;
}

/** Show `el`'s tab. */
export function activate(el) {
  const key = typeof el === 'string' ? el : _keyOf(el);
  const at = key ? _find(key) : null;
  if (!at || !_docked.has(key)) return false;
  if (at.group.active === key && !_docked.get(key).el.classList.contains(TAB_HIDDEN)) return true;
  at.group.active = key;
  relayout();
  _save();
  _announceDock();
  try {
    const af = window.appFocus;
    const pane = af && af.paneFor && af.paneFor(_docked.get(key).el);
    if (pane) af.setFocus(pane);
  } catch (_) {}
  return true;
}

/** Show chat when it is a hidden tab. */
export function revealChat() {
  const el = _chatEl();
  if (!el || !_docked.has(CHAT_KEY) || !el.classList.contains(TAB_HIDDEN)) return false;
  return activate(CHAT_KEY);
}

/** toolWindowZOrder.raise(): shows inactive tab. */
export function reveal(el) {
  const frame = _frameOf(el);
  if (!frame || !frame.classList || !frame.classList.contains(TAB_HIDDEN)) return false;
  return activate(frame);
}

function _isOverlay(key) { return _layout.overlay[key] === true; }

/** 'docked' | 'floating' | 'overlay' for key. */
export function modeOf(key) {
  if (_docked.has(key) || _find(key)) return _isOverlay(key) ? 'overlay' : 'docked';
  const p = _layout.placements[key];
  if (p && p.kind === 'area') return _isOverlay(key) ? 'overlay' : 'docked';
  if (!p && (DOCKED_BY_DEFAULT.has(key) || _docksByDefault(key))) return 'docked';
  return 'floating';
}

/** Unplaced tool window docks when "New windows open" = docked. */
function _docksByDefault(key) {
  return _layout.defaultMode === 'docked' && _stripeWindows().some(w => w.key === key);
}

export function defaultMode() { return _layout.defaultMode === 'docked' ? 'docked' : 'floating'; }

export function setDefaultMode(mode) {
  if (!DEFAULT_MODES.includes(mode)) return false;
  if (_layout.defaultMode !== mode) {
    _layout.defaultMode = mode;
    _save();
    _announceDock();
  }
  return true;
}

/** tileManager: shown window with no place; docks by default mode. True when docked. */
export function dockByDefault(el) {
  const frame = _frameOf(el);
  const key = _keyOf(frame);
  if (!frame || !_isDesktop() || !key || _docked.has(key) || _layout.placements[key] || _find(key)) return false;
  if (!_docksByDefault(key) || frame.classList.contains('tool-fullscreen')) return false;
  const home = _homeArea(key);
  return dock(frame, home, 99, { half: _halfOf(key, home) });
}

function _homeArea(key) {
  const at = _find(key);
  if (at && _on(at.area)) return at.area;
  const p = _layout.placements[key];
  if (p && p.kind === 'area' && _on(p.area)) return p.area;
  const st = stripeOf(key);
  if (st !== 'none' && _on(st)) return st;
  return 'right';
}

function _floatRemember(frame, content) {
  if (!frame || !content) return;
  const later = typeof requestAnimationFrame === 'function' ? requestAnimationFrame : (f) => setTimeout(f, 0);
  later(() => {
    const r = content.getBoundingClientRect();
    if (!r.width) return;
    rememberPlacement(frame, {
      kind: 'float',
      rect: { left: Math.round(r.left), top: Math.round(r.top), width: Math.round(r.width), height: Math.round(r.height) },
    });
  });
}

/** Set window mode; closed window keeps it. */
export function setMode(key, mode, { area = null } = {}) {
  if (!key || !MODES.includes(mode)) return false;
  // Chat never floats: docked = area, else home.
  if (key === CHAT_KEY) return mode === 'docked' && area && area !== CENTER ? dockChat(area, 99) : chatToCenter();
  const frame = _frameForKey(key);
  const open = !!frame && isWindowShown(frame);
  if (mode === 'floating') {
    delete _layout.overlay[key];
    if (_docked.has(key)) {
      const content = _docked.get(key).content;
      undock(frame, { restore: true });
      _floatRemember(frame, content);
    } else {
      _removeKey(key);
      const p = _layout.placements[key];
      if (_persistable(key) && (!p || p.kind === 'area')) _layout.placements[key] = { kind: 'float', rect: null, at: Date.now() };
      _save();
    }
    relayout();
    _announceDock();
    return true;
  }
  if (mode === 'overlay') _layout.overlay[key] = true; else delete _layout.overlay[key];
  const target = area && _isArea(area) && _on(area) ? area : _homeArea(key);
  const at = _find(key);
  if (_docked.has(key)) {
    if (at && at.area !== target) dock(frame, target, 99);
    else { relayout(); _save(); }
  } else if (open && _isDesktop()) {
    try { if (frame.classList.contains('tool-fullscreen')) window.toolWindows?.exitFullscreen?.(frame, { remember: false }); } catch (_) {}
    if (!dock(frame, target, 99)) { _save(); }
  } else {
    if (!at || at.area !== target) {
      _removeKey(key);
      _insertInto(_layout, key, target, null, null);
    }
    if (_persistable(key)) _layout.placements[key] = { kind: 'area', area: target, at: Date.now() };
    _save();
  }
  _announceDock();
  return true;
}


/** Window's icon stripe ('none' = no icon). */
export function stripeOf(key) {
  const v = _layout.stripes[key];
  if (v === 'none') return 'none';
  const base = VIEW_OF[key];
  if (base) { const b = stripeOf(base); if (b !== 'none') return b; }
  const want = _isArea(v) ? v : (DEFAULT_STRIPES[key] || 'none');
  if (want === 'none') return 'none';
  return _on(want) ? want : STRIPE_FALLBACK;
}

/** Move icon to another stripe; docked window follows. */
export function setStripe(key, area) {
  if (!key || !(area === 'none' || (_isArea(area) && _on(area)))) return false;
  if (key === CHAT_KEY) return area !== 'none' && dockChat(area, 99);
  if (VIEW_OF[key] && area !== 'none') {
    delete _layout.stripes[key];
    return setStripe(VIEW_OF[key], area);
  }
  if ((DEFAULT_STRIPES[key] || 'none') === area) delete _layout.stripes[key];
  else _layout.stripes[key] = area;
  if (area !== 'none') {
    const at = _find(key);
    if (at && at.area !== area) {
      const frame = _docked.has(key) ? _docked.get(key).el : null;
      const half = _halfOf(key, area);
      if (frame) dock(frame, area, 99, { half });
      else {
        _removeKey(key);
        if (half) _insertHalf(key, area, half); else _insertInto(_layout, key, area, null, null);
        if (_persistable(key)) _layout.placements[key] = { kind: 'area', area, at: Date.now() };
      }
    }
  }
  relayout();
  _save();
  _announceDock();
  return true;
}

function _uiHidden(w) {
  try {
    const s = typeof window.loadUIVis === 'function' ? window.loadUIVis() : null;
    return !!s && !isWindowVisible(w.key, s);
  } catch (_) { return false; }
}

function _stripeItems(area) {
  const out = [];
  const seen = new Set();
  const rank = (k) => { const i = DEFAULT_STRIPE_ORDER.indexOf(k); return i < 0 ? DEFAULT_STRIPE_ORDER.length : i; };
  const entries = _stripeEntries();
  for (const w of entries.map((w, i) => ({ w, i })).sort((a, b) => rank(a.w.key) - rank(b.w.key) || a.i - b.i).map(x => x.w)) {
    if (stripeOf(w.key) !== area || _uiHidden(w)) continue;
    seen.add(w.key);
    out.push(w.key);
  }
  const own = new Set(entries.map(w => w.key));
  for (const [key, m] of _docked) {
    if (seen.has(key) || own.has(key) || m.area !== area) continue;
    if (_layout.stripes[key] === 'none') continue;
    out.push(key);
  }
  return out;
}


/** Clean stripeOrder value, or null. */
function _cleanStripeOrder(v) {
  if (!v || typeof v !== 'object') return null;
  const out = {};
  for (const a of AREAS) {
    const o = v[a];
    if (!o || typeof o !== 'object') continue;
    const seen = new Set();
    const clean = (list) => (Array.isArray(list) ? list : []).filter((k) => {
      if (typeof k !== 'string' || !(_persistable(k) || VIEW_OF[k]) || seen.has(k) || seen.size >= STRIPE_ORDER_MAX) return false;
      seen.add(k);
      return true;
    });
    const top = clean(o.top);
    const bottom = clean(o.bottom);
    if (top.length || bottom.length) out[a] = { top, bottom };
  }
  return Object.keys(out).length ? out : null;
}

/** First-run halves of icons `present` on `area`. */
function _defaultHalves(area, present) {
  const second = (k) => {
    const st = _layout.stripes[k];
    const home = _isArea(st) ? st : DEFAULT_STRIPES[k];
    if (!home) return false;
    if (!_on(home)) return area === STRIPE_FALLBACK;
    if (st) return false;
    return home === area && _isSideArea(area) && DEFAULT_SECOND_HALF.has(k);
  };
  return { top: present.filter(k => !second(k)), bottom: present.filter(second) };
}

/** Icons on stripe `area` as {top, bottom}. */
function _stripeOrderOf(area, present = _stripeItems(area)) {
  return resolveOrder(_layout.stripeOrder?.[area] || null, present, _defaultHalves(area, present));
}

/** 'top' | 'bottom' half `key` opens in (null: not on stripe). */
function _halfOf(key, area, order = null) {
  if (!key || key === CHAT_KEY || !_isArea(area) || stripeOf(key) !== area) return null;
  return groupOf(order || _stripeOrderOf(area), key);
}

/** Groups of `area` holding another `half` window (openOnly: open one). */
function _halfGroups(key, area, half, openOnly = false) {
  const order = _stripeOrderOf(area);
  const out = [];
  _layout.areas[area].groups.forEach((g, i) => {
    if (g.tabs.some(k => k !== key && (!openOnly || _docked.has(k)) && _halfOf(k, area, order) === half)) out.push(i);
  });
  return out;
}

/** Put `key` into `half` slot of `area`: tab of that half's group, else new group at start/end. */
function _insertHalf(key, area, half) {
  const open = _halfGroups(key, area, half, true);
  const any = open.length ? open : _halfGroups(key, area, half);
  if (any.length) {
    _insertInto(_layout, key, area, null, half === 'bottom' ? any[any.length - 1] : any[0]);
    return;
  }
  _insertInto(_layout, key, area, half === 'bottom' ? _layout.areas[area].groups.length : 0, null);
}

/** {top, bottom} icons of stripe `area`. */
export function stripeOrder(area) {
  if (!_isArea(area)) return { top: [], bottom: [] };
  const o = _stripeOrderOf(area);
  return { top: [...o.top], bottom: [...o.bottom] };
}

/** 'top' | 'bottom' | null: half of window's icon. */
export function stripeHalf(key) {
  const a = stripeOf(key);
  return a === 'none' ? null : _halfOf(key, a);
}

/** Store `order` for stripe `area`; open docked windows changing half move slot. */
export function setStripeOrder(area, order) {
  if (!_isArea(area) || !_on(area) || !order || typeof order !== 'object') return false;
  const present = _stripeItems(area);
  const before = _stripeOrderOf(area, present);
  const next = resolveOrder({ top: Array.isArray(order.top) ? order.top : [], bottom: Array.isArray(order.bottom) ? order.bottom : [] },
    present, _defaultHalves(area, present));
  const def = _defaultHalves(area, present);
  const saved = { ...(_layout.stripeOrder || {}) };
  if (sameOrder(next, def)) delete saved[area];
  else saved[area] = { top: next.top.filter(k => _persistable(k) || VIEW_OF[k]), bottom: next.bottom.filter(k => _persistable(k) || VIEW_OF[k]) };
  if (Object.keys(saved).length) _layout.stripeOrder = saved; else delete _layout.stripeOrder;
  for (const k of present) {
    const was = groupOf(before, k);
    const now = groupOf(next, k);
    const m = _docked.get(k);
    if (!was || !now || was === now || k === CHAT_KEY || stripeOf(k) !== area) continue;
    if (m && m.area === area) dock(m.el, area, 99, { half: now, remember: false });
    else if (_find(k)?.area === area) { _removeKey(k); _insertHalf(k, area, now); }
  }
  relayout();
  _save();
  _announceDock();
  return true;
}

/** Move icon one step (-1/+1); past divider changes half. */
export function moveStripeIcon(key, delta) {
  const a = stripeOf(key);
  if (a === 'none' || !_on(a)) return false;
  return setStripeOrder(a, moveItem(_stripeOrderOf(a), key, delta));
}

/** Move icon to other half. */
export function moveStripeIconToOtherHalf(key) {
  const a = stripeOf(key);
  if (a === 'none' || !_on(a)) return false;
  return setStripeOrder(a, moveToOther(_stripeOrderOf(a), key));
}

/** Move divider one icon (-1: first half's last goes after). */
export function moveStripeDivider(area, delta) {
  if (!_isArea(area) || !_on(area)) return false;
  return setStripeOrder(area, moveDivider(_stripeOrderOf(area), delta));
}

/** Stripe menu order items. */
function _stripeOrderItems(key) {
  const a = stripeOf(key);
  if (a === 'none' || !_on(a) || key === CHAT_KEY) return [];
  const side = _isSideArea(a);
  const flat = toFlat(_stripeOrderOf(a));
  const i = flat.indexOf(key);
  if (i < 0) return [];
  const first = groupOf(fromFlat(flat), key) === 'top';
  return [
    { separator: true },
    { label: side ? 'Move up' : 'Move left', disabled: i <= 0, action: () => moveStripeIcon(key, -1) },
    { label: side ? 'Move down' : 'Move right', disabled: i >= flat.length - 1, action: () => moveStripeIcon(key, 1) },
    { label: first ? (side ? 'Open in the bottom half' : 'Open in the right half') : (side ? 'Open in the top half' : 'Open in the left half'),
      title: 'Moves the icon across the stripe divider', action: () => moveStripeIconToOtherHalf(key) },
  ];
}

function _stripeState(key, area) {
  const base = _modeBase(key);
  const frame = _frameForKey(base);
  const open = !!frame && isWindowShown(frame) && _inMode(key, frame);
  const m = _docked.get(base);
  const shown = !!(m && m.area === area && open && !m.el.classList.contains(TAB_HIDDEN));
  return { open, shown };
}

function _renderStripes(g) {
  _watchBadges();
  for (const a of AREAS) {
    let el = document.getElementById(`dock-stripe-${a}`);
    if (!_on(a) || !_isDesktop()) {
      if (el) el.remove();
      delete _stripeSig[a];
      continue;
    }
    if (!el) {
      el = document.createElement('div');
      el.id = `dock-stripe-${a}`;
      el.className = 'dock-stripe';
      el.dataset.area = a;
      el.setAttribute('role', 'toolbar');
      el.setAttribute('aria-label', `${AREA_LABEL[a]} dock stripe`);
      el.setAttribute('aria-orientation', _isSideArea(a) ? 'vertical' : 'horizontal');
      el.style.zIndex = String(Z_LAYERS.STRIPES);
      _wireStripe(el, a);
      document.body.appendChild(el);
    }
    const dims = _stripeDims();
    el.style.setProperty('--dock-stripe-btn', dims.btn + 'px');
    el.style.setProperty('--dock-stripe-icon', dims.icon + 'px');
    const r = _stripeRect(a, g);
    _setPx(el, 'left', r.left); _setPx(el, 'top', r.top); _setPx(el, 'width', r.width); _setPx(el, 'height', Math.max(0, r.height));
    if (el.style.paddingTop) el.style.paddingTop = '';
    const order = _stripeOrderOf(a);
    const items = toFlat(order);
    const sig = items.map(k => { if (k === DIVIDER) return k; const s = _stripeState(k, a); return `${k}:${s.open ? 1 : 0}${s.shown ? 1 : 0}`; }).join('|');
    if (_stripeSig[a] === sig && el.childElementCount === items.length) { _syncStripeBadges(el); continue; }
    _stripeSig[a] = sig;
    const focusKey = el.contains(document.activeElement) ? document.activeElement.dataset?.key : null;
    el.innerHTML = '';
    const side = _isSideArea(a);
    const halfName = (h) => (side ? (h === 'top' ? 'top' : 'bottom') : (h === 'top' ? 'left' : 'right'));
    for (const key of items) {
      if (key === DIVIDER) {
        const div = document.createElement('div');
        div.className = 'dock-stripe-divider';
        div.dataset.key = DIVIDER;
        div.tabIndex = 0;
        div.setAttribute('role', 'separator');
        div.setAttribute('aria-orientation', side ? 'horizontal' : 'vertical');
        div.setAttribute('aria-label', `${AREA_LABEL[a]} stripe divider: ${order.top.length} before, ${order.bottom.length} after`);
        div.title = `Icons ${side ? 'above' : 'left of'} this line open in the ${halfName('top')} half, ${side ? 'below' : 'right of'} it in the ${halfName('bottom')} half. Drag icons across it, or drag it; arrow keys move it`;
        el.appendChild(div);
        continue;
      }
      const st = _stripeState(key, a);
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'dock-stripe-btn' + (st.open ? ' is-open' : '');
      btn.dataset.key = key;
      const priv = windowByKey(key)?.privilege;
      if (priv) btn.dataset.needsPrivilege = priv;
      const half = groupOf(order, key);
      if (key !== CHAT_KEY && half) btn.dataset.half = half;
      const label = VIEW_OF[key] ? (windowByKey(key)?.label || key) : _labelOf(key, _frameForKey(key));
      btn.setAttribute('aria-label', label);
      btn.dataset.label = label;
      btn.setAttribute('aria-pressed', st.shown ? 'true' : 'false');
      btn.innerHTML = _svg(_iconOf(key));
      el.appendChild(btn);
    }
    _syncStripeBadges(el);
    if (focusKey) el.querySelector(`[data-key="${CSS.escape(focusKey)}"]`)?.focus();
  }
  _syncStripeTitles();
  _alignDividerMarks();
}

/** Left / right divider marks at one height (shorter first half: mark shifts down). */
function _alignDividerMarks() {
  const divs = SIDE_AREAS.map(a => document.querySelector(`#dock-stripe-${a} > .dock-stripe-divider`)).filter(Boolean);
  const tops = divs.map(d => d.getBoundingClientRect().top);
  const target = Math.max(...tops, 0);
  divs.forEach((d, i) => {
    const room = Math.max(0, d.getBoundingClientRect().height - 8);
    const v = `${Math.round(Math.min(target - tops[i], room))}px`;
    if (d.style.getPropertyValue('--stripe-mark-shift') !== v) d.style.setProperty('--stripe-mark-shift', v);
  });
}


function _stripeDims() {
  return STRIPE_ICON_SIZES[_layout.stripeIcons] || STRIPE_ICON_SIZES[STRIPE_ICON_DEFAULT];
}

/** 'small' | 'medium' | 'large' icon size. */
export function stripeIconSize() {
  return Object.hasOwn(STRIPE_ICON_SIZES, _layout.stripeIcons || '') ? _layout.stripeIcons : STRIPE_ICON_DEFAULT;
}

/** Set icon size (null = default). */
export function setStripeIconSize(size) {
  const v = size == null ? STRIPE_ICON_DEFAULT : size;
  if (!Object.hasOwn(STRIPE_ICON_SIZES, v)) return false;
  if (stripeIconSize() === v) return true;
  if (v === STRIPE_ICON_DEFAULT) delete _layout.stripeIcons; else _layout.stripeIcons = v;
  relayout();
  _save();
  _announcePrefs();
  return true;
}


/** Keys that take a size: registry windows with their own frame. */
function _sizeKeys() {
  return new Set(elementWindows().filter(w => layoutKeyFor(w.el) === w.key).map(w => w.key));
}

/** Clean `sizes` value ({key: size}), or null. */
function _cleanSizes(v) {
  if (!v || typeof v !== 'object' || Array.isArray(v)) return null;
  const ok = _sizeKeys();
  const out = {};
  for (const [k, size] of Object.entries(v)) if (ok.has(k) && WINDOW_SIZES.includes(size)) out[k] = size;
  return Object.keys(out).length ? out : null;
}

/** User's size class for `key` ('small' | 'medium' | 'large'), or null = registry default. */
export function windowSize(key) {
  const v = _layout.sizes && _layout.sizes[key];
  return WINDOW_SIZES.includes(v) ? v : null;
}

/** Set `key`'s size class (null = registry default); fires `outis:window-size` {key, size}. */
export function setWindowSize(key, size) {
  if (!_sizeKeys().has(key) || !(size == null || WINDOW_SIZES.includes(size))) return false;
  const def = windowByKey(key)?.size || null;
  const want = size == null || size === def ? null : size;
  if (windowSize(key) === want) return true;
  const next = { ...(_layout.sizes || {}) };
  if (want) next[key] = want; else delete next[key];
  if (Object.keys(next).length) _layout.sizes = next; else delete _layout.sizes;
  _save();
  _announceSize(key);
  return true;
}

function _announceSize(key) {
  try {
    window.dispatchEvent(new CustomEvent('outis:window-size', {
      detail: { key, size: windowSize(key) || windowByKey(key)?.size || null },
    }));
  } catch (_) {}
}

/** Stripe icons draw the window's badge from the store (windowBadges.js). */
function _syncStripeBadges(stripe) {
  for (const btn of stripe.querySelectorAll(':scope > .dock-stripe-btn')) {
    const b = getWindowBadge(btn.dataset.key);
    const parts = b ? b.parts : [];
    const dot = b ? b.dot : '';
    const pulse = !!b?.pulse;
    const sig = dot + (pulse ? '*' : '') + '|' + parts.map(p => `${p.source}:${p.count}:${p.title}`).join('|');
    if (btn._railSig === sig) continue;
    btn._railSig = sig;
    btn.querySelectorAll(':scope > .needs-you-badge').forEach(e => e.remove());
    parts.forEach((p) => {
      const e = document.createElement('span');
      e.className = 'needs-you-badge needs-you-badge-rail' + (p.alt ? ' window-badge-alt' : '');
      e.setAttribute('aria-hidden', 'true');
      e.textContent = badgeText(p.count);
      e.title = p.title;
      btn.appendChild(e);
    });
    if (dot) btn.dataset.railDot = dot; else delete btn.dataset.railDot;
    if (pulse) btn.dataset.railPulse = ''; else delete btn.dataset.railPulse;
    const label = btn.dataset.label || btn.getAttribute('aria-label') || '';
    const extra = [parts.map(p => p.title).filter(Boolean).join(', '),
      dot === 'run' ? 'running' : dot === 'new' ? 'new activity' : dot === 'done' ? 'done' : dot === 'fail' ? 'failed' : ''].filter(Boolean).join('; ');
    btn.setAttribute('aria-label', extra ? `${label} (${extra})` : label);
  }
}

let _badgeSub = null;
function _watchBadges() {
  if (_badgeSub || typeof document === 'undefined') return;
  let queued = false;
  _badgeSub = onBadges(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; document.querySelectorAll('.dock-stripe').forEach(_syncStripeBadges); });
  });
}

function _setPx(el, prop, v) {
  const s = Math.round(v) + 'px';
  if (el.style[prop] !== s) el.style[prop] = s;
}

function _focusComposer() {
  const msg = typeof document !== 'undefined' ? document.getElementById('message') : null;
  if (msg) setTimeout(() => { try { msg.focus(); } catch (_) {} }, 0);
}

function _closeWindow(key) {
  if (key === CHAT_KEY) return;  // chat never closed
  const frame = _frameForKey(key);
  if (!frame) return;
  if (key === DOC_KEY) { try { window.documentModule?.closePanel?.('down'); } catch (_) {} return; }
  const w = windowByKey(key);
  let btn = w && w.close ? document.querySelector(w.close) : null;
  if (!btn) btn = frame.querySelector('.modal-header .close-btn, .modal-header .modal-close, .modal-header [id$="-close"], #notes-close-btn, .close-btn');
  if (btn) btn.click();
}

/** Stripe click: open docked, bring tab forward, or close shown tab. */
export function openDocked(key, area) {
  if (!key || !_isArea(area) || !_on(area)) return false;
  if (key === CHAT_KEY) {
    const m = _docked.get(CHAT_KEY);
    if (m && m.area === area) {
      if (m.el.classList.contains(TAB_HIDDEN)) return activate(CHAT_KEY);
      _focusComposer();
      return true;
    }
    return dockChat(area, 99);
  }
  if (windowByKey(key)?.mode) return _openModeDocked(key, area);
  const frame = _frameForKey(key);
  const open = !!frame && isWindowShown(frame);
  const m = _docked.get(key);
  const half = _halfOf(key, area);
  if (m && open) {
    if (m.area === area) {
      if (m.el.classList.contains(TAB_HIDDEN)) return activate(key);
      _closeWindow(key);
      return true;
    }
    return dock(frame, area, 99, { half });
  }
  if (open) {
    try { if (frame.classList.contains('tool-fullscreen')) window.toolWindows?.exitFullscreen?.(frame, { remember: false }); } catch (_) {}
    const ok = dock(frame, area, 99, { half });
    if (ok) { try { window.zOrder?.raise?.(frame); } catch (_) {} }
    return ok;
  }
  const at = _find(key);
  if (half) {
    _removeKey(key);
    _insertHalf(key, area, half);
  } else if (!at || at.area !== area) {
    _removeKey(key);
    _insertInto(_layout, key, area, null, null);
  } else {
    at.group.active = key;
  }
  if (_persistable(key)) _layout.placements[key] = { kind: 'area', area, at: Date.now() };
  _save();
  if (key === DOC_KEY) {
    try { window.documentModule?.openPanel?.(); } catch (_) {}
  } else {
    openWindow(key);
  }
  return true;
}

function _stripeAreaAt(x, y) {
  const g = _geometry();
  for (const a of AREAS) if (_on(a) && _inRect(x, y, _stripeRect(a, g))) return a;
  return null;
}

/** Flat stripe order with `key` at pointer `pos`. */
function _flatAt(stripeEl, key, pos, side) {
  const flat = [];
  let placed = false;
  for (const c of stripeEl.children) {
    const k = c.dataset && c.dataset.key;
    if (!k || k === key) continue;
    if (!placed) {
      const r = c.getBoundingClientRect();
      if (pos < (side ? r.top + r.height / 2 : r.left + r.width / 2)) { flat.push(key); placed = true; }
    }
    flat.push(k);
  }
  if (!placed) flat.push(key);
  return flat;
}

function _domFlat(stripeEl) {
  return [...stripeEl.children].map(c => c.dataset && c.dataset.key).filter(Boolean);
}

function _wireStripe(el, area) {
  const side = _isSideArea(area);
  let drag = null;
  const clearTargets = () => document.querySelectorAll('.dock-stripe-target').forEach(s => s.classList.remove('dock-stripe-target'));
  const move = (e) => {
    const d = drag;
    if (!d || e.pointerId !== d.id) return;
    if (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < DRAG_PX) return;
    if (!d.moved) {
      d.moved = true;
      d.btn.classList.add('dock-stripe-moving');
      el.classList.add('dock-stripe-sorting');
    }
    e.preventDefault();
    const t = _stripeAreaAt(e.clientX, e.clientY);
    if (t === area) {
      if (d.ghost) d.ghost.hidden = true;
      const flat = _flatAt(el, d.key, side ? e.clientY : e.clientX, side);
      const next = flat[flat.indexOf(d.key) + 1];
      const ref = next ? el.querySelector(`:scope > [data-key="${CSS.escape(next)}"]`) : null;
      if (d.btn.nextElementSibling !== ref) el.insertBefore(d.btn, ref);
    } else if (!d.divider) {
      if (!d.ghost) {
        d.ghost = d.btn.cloneNode(true);
        d.ghost.className = 'dock-stripe-btn dock-stripe-drag';
        document.body.appendChild(d.ghost);
      }
      d.ghost.hidden = false;
      d.ghost.style.left = (e.clientX - 11) + 'px';
      d.ghost.style.top = (e.clientY - 11) + 'px';
    }
    if (t !== d.target) {
      clearTargets();
      if (t && t !== area && !d.divider) document.getElementById(`dock-stripe-${t}`)?.classList.add('dock-stripe-target');
      d.target = t;
    }
  };
  const end = (e) => {
    const d = drag;
    if (!d || e.pointerId !== d.id) return;
    drag = null;
    window.removeEventListener('pointermove', move, true);
    window.removeEventListener('pointerup', end, true);
    window.removeEventListener('pointercancel', end, true);
    clearTargets();
    if (d.ghost) d.ghost.remove();
    d.btn.classList.remove('dock-stripe-moving');
    el.classList.remove('dock-stripe-sorting');
    if (!d.moved) return;
    el.dataset.suppressClick = '1';
    setTimeout(() => { delete el.dataset.suppressClick; }, 0);
    const t = e.type === 'pointercancel' ? null : _stripeAreaAt(e.clientX, e.clientY);
    delete _stripeSig[area];
    if (t === area) {
      setStripeOrder(area, fromFlat(_domFlat(el)));
    } else if (t && _isArea(t) && !d.divider) {
      if (setStripe(d.key, t) && d.key !== CHAT_KEY) {
        const tel = document.getElementById(`dock-stripe-${t}`);
        if (tel) setStripeOrder(t, fromFlat(_flatAt(tel, d.key, _isSideArea(t) ? e.clientY : e.clientX, _isSideArea(t))));
      }
    } else {
      relayout();
    }
  };
  el.addEventListener('pointerdown', (e) => {
    const btn = e.target.closest?.('.dock-stripe-btn, .dock-stripe-divider');
    if (!btn || e.button !== 0 || btn.parentElement !== el) return;
    drag = { key: btn.dataset.key, id: e.pointerId, x: e.clientX, y: e.clientY, btn, moved: false, ghost: null, target: null,
      divider: btn.classList.contains('dock-stripe-divider') };
    if (drag.divider) e.preventDefault();
    window.addEventListener('pointermove', move, true);
    window.addEventListener('pointerup', end, true);
    window.addEventListener('pointercancel', end, true);
  });
  el.addEventListener('click', (e) => {
    const btn = e.target.closest?.('.dock-stripe-btn');
    if (!btn) return;
    e.preventDefault();
    if (el.dataset.suppressClick) return;
    openDocked(btn.dataset.key, area);
  });
  el.addEventListener('keydown', (e) => {
    const prev = side ? 'ArrowUp' : 'ArrowLeft';
    const next = side ? 'ArrowDown' : 'ArrowRight';
    const div = e.target.closest?.('.dock-stripe-divider');
    if (div) {
      if (e.key !== prev && e.key !== next) return;
      e.preventDefault();
      moveStripeDivider(area, e.key === next ? 1 : -1);
      el.querySelector(':scope > .dock-stripe-divider')?.focus({ preventScroll: true });
      return;
    }
    const btn = e.target.closest?.('.dock-stripe-btn');
    if (!btn) return;
    if (e.altKey && (e.key === prev || e.key === next) && btn.dataset.key !== CHAT_KEY) {
      e.preventDefault();
      const key = btn.dataset.key;
      moveStripeIcon(key, e.key === next ? 1 : -1);
      el.querySelector(`:scope > .dock-stripe-btn[data-key="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
      return;
    }
    if (e.key !== prev && e.key !== next && e.key !== 'Home' && e.key !== 'End') return;
    const items = [...el.querySelectorAll('.dock-stripe-btn')];
    const i = items.indexOf(btn);
    const n = e.key === 'Home' ? 0 : e.key === 'End' ? items.length - 1
      : (i + (e.key === next ? 1 : -1) + items.length) % items.length;
    e.preventDefault();
    items[n]?.focus();
  });
}

/** Stripe click for a shared-frame mode: show that mode, frame docked here. */
function _openModeDocked(key, area) {
  const base = _modeBase(key);
  const frame = _frameForKey(base);
  const open = !!frame && isWindowShown(frame);
  const m = _docked.get(base);
  const half = _halfOf(key, area);
  const here = !!(m && m.area === area);
  if (open && _inMode(key, frame)) {
    if (here) {
      if (m.el.classList.contains(TAB_HIDDEN)) return activate(base);
      _closeWindow(base);
      return true;
    }
    return dock(frame, area, 99, { half });
  }
  if (open) {
    openWindow(key);
    if (here) { if (m.el.classList.contains(TAB_HIDDEN)) activate(base); return true; }
    return dock(frame, area, 99, { half });
  }
  _removeKey(base);
  if (half) _insertHalf(base, area, half); else _insertInto(_layout, base, area, null, null);
  if (_persistable(base)) _layout.placements[base] = { kind: 'area', area, at: Date.now() };
  _save();
  openWindow(key);
  return true;
}


const SLOT_AREAS = Object.freeze(['left', 'right', 'bottom', 'top']);
const SLOT_MAX = 9;

/** Stripe windows in stripe order: [{key, label, area, half}] (left top first). */
export function stripeWindowOrder() {
  const own = new Set(_stripeEntries().map(w => w.key));
  const out = [];
  for (const a of SLOT_AREAS) {
    if (!_on(a)) continue;
    const o = _stripeOrderOf(a);
    for (const half of ['top', 'bottom']) {
      for (const key of o[half]) if (own.has(key)) out.push({ key, label: windowByKey(key)?.label || key, area: a, half });
    }
  }
  return out;
}

/** Stripe windows with no icon (hidden from the stripes or in Appearance). */
export function hiddenStripeWindows() {
  const shown = new Set(stripeWindowOrder().map(e => e.key));
  return _stripeEntries().filter(w => !shown.has(w.key)).map(w => ({ key: w.key, label: w.label }));
}

function _fmtCombo(c) {
  return String(c || '').split('+').filter(Boolean).map(p => (p.length === 1 ? p.toUpperCase() : p[0].toUpperCase() + p.slice(1))).join('+');
}

/** Shortcut label of `key`: its stripe slot (Ctrl+Alt+n), else its open_<key> keybind, else ''. */
export function windowShortcut(key) {
  const i = stripeWindowOrder().findIndex(e => e.key === key);
  if (i >= 0 && i < SLOT_MAX) return `Ctrl+Alt+${i + 1}`;
  try {
    const kb = window._outisKeybinds && window._outisKeybinds[`open_${key}`];
    if (typeof kb === 'string' && kb) return _fmtCombo(kb);
  } catch (_) {}
  return '';
}

/** Open (toggle) the n-th stripe window (1-based). */
export function openStripeSlot(n) {
  const e = stripeWindowOrder()[n - 1];
  if (!e) return false;
  if (_isDesktop()) return openDocked(e.key, e.area);
  return openWindow(e.key, { toggle: true });
}

function _onSlotKey(e) {
  if (e.defaultPrevented || e.repeat || e.shiftKey || !e.altKey || !(e.ctrlKey || e.metaKey)) return;
  const m = /^Digit([1-9])$/.exec(e.code || '');
  if (!m) return;
  try { if (e.getModifierState && e.getModifierState('AltGraph')) return; } catch (_) {}
  if (window.__outisSignedOut) return;
  if (!stripeWindowOrder()[Number(m[1]) - 1]) return;
  e.preventDefault();
  openStripeSlot(Number(m[1]));
}

/** Stripe button tooltips: "Name (shortcut)". */
function _syncStripeTitles() {
  for (const btn of document.querySelectorAll('.dock-stripe > .dock-stripe-btn')) {
    const label = btn.dataset.label || btn.getAttribute('aria-label') || '';
    const sc = btn.dataset.key === CHAT_KEY ? '' : windowShortcut(btn.dataset.key);
    const t = sc ? `${label} (${sc})` : label;
    if (btn.title !== t) btn.title = t;
  }
}


/** Layout menu items of `key`: mode and area. */
export function menuItems(viewKey) {
  if (viewKey === CHAT_KEY) return _chatMenuItems();
  const key = _modeBase(viewKey);
  const mode = modeOf(key);
  const home = (_find(key) && _find(key).area) || (_docked.get(key) && _docked.get(key).area) || null;
  const items = [
    { label: 'Docked', checked: mode === 'docked', title: 'In a dock area; the chat makes room', action: () => setMode(key, 'docked') },
    { label: 'Floating', checked: mode === 'floating', title: 'A free window', action: () => setMode(key, 'floating') },
    { label: 'Over the chat', checked: mode === 'overlay', title: 'Docked, but over the chat: no room reserved', action: () => setMode(key, 'overlay') },
    { separator: true },
  ];
  for (const a of AREAS) {
    if (!_on(a)) continue;
    items.push({
      label: `Dock ${AREA_LABEL[a].toLowerCase()}`,
      checked: mode !== 'floating' && home === a,
      action: () => setMode(key, mode === 'overlay' ? 'overlay' : 'docked', { area: a }),
    });
  }
  if (_on(CENTER)) {
    items.push({
      label: 'Fill the centre',
      checked: home === CENTER,
      title: 'The room beside the docked chat',
      action: () => setMode(key, 'docked', { area: CENTER }),
    });
  }
  if (_isStripeKey(viewKey)) {
    const hidden = stripeOf(viewKey) === 'none';
    items.push({ separator: true }, {
      label: hidden ? 'Show on its stripe' : 'Hide from the stripes',
      action: () => {
        if (!hidden) { setStripe(viewKey, 'none'); return; }
        if (VIEW_OF[viewKey]) { delete _layout.stripes[viewKey]; relayout(); _save(); _announceDock(); return; }
        const d = DEFAULT_STRIPES[viewKey];
        setStripe(viewKey, d && _on(d) ? d : _homeArea(viewKey));
      },
    });
  }
  return items;
}

/** Stripe icon menu: layout, order. */
function _stripeMenu(key) {
  return [...menuItems(key), ..._stripeOrderItems(key)];
}

/** Chat layout menu: place, pinned pane. */
function _chatMenuItems() {
  const place = chatArea();
  const pane = chatPanePrefs();
  const items = [{
    label: 'Centre', checked: !place, title: 'The chat fills the workspace; windows dock beside it',
    action: () => chatToCenter(),
  }];
  for (const a of AREAS) {
    if (!_on(a)) continue;
    items.push({
      label: `Dock ${AREA_LABEL[a].toLowerCase()}`,
      checked: place === a,
      title: 'The chat in that area; a window fills the centre',
      action: () => dockChat(a, 99),
    });
  }
  items.push({ separator: true }, {
    label: 'Pinned chat',
    checked: !!pane.on,
    title: 'While windows cover the chat, it stays open in a corner, resizable',
    action: () => setChatPanePrefs({ on: !pane.on }),
  }, {
    label: 'Corner',
    submenu: CHAT_PANE_CORNERS.map(c => ({
      label: CHAT_PANE_CORNER_LABEL[c], checked: pane.corner === c,
      action: () => setChatPanePrefs({ corner: c }),
    })),
  });
  return items;
}

/** Open layout menu of `key` under `anchor`. */
export function openMenu(anchor, key, { keyboard = false } = {}) {
  if (!anchor || !key) return null;
  const r = anchor.getBoundingClientRect();
  const el = openContextMenu(menuItems(key), { x: r.left, y: r.bottom + 4, keyboard, returnFocus: anchor });
  if (el) {
    el.setAttribute('aria-label', `${_labelOf(key, _frameForKey(key))} layout`);
    anchor.setAttribute('aria-expanded', 'true');
    new MutationObserver((recs, obs) => {
      if (!el.isConnected) { anchor.setAttribute('aria-expanded', 'false'); obs.disconnect(); }
    }).observe(document.body, { childList: true });
  }
  return el;
}

/** ui/window/chrome.js: header dock button before `before`. */
export function ensureMenuButton(frame, header, before = null) {
  if (!frame || !header || header.querySelector('.dockarea-menu-btn')) return;
  const key = _keyOf(frame);
  if (!key || key === 'theme') return;
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'dockarea-menu-btn';
  btn.title = 'Dock, float or place this window over the chat';
  btn.setAttribute('aria-label', 'Window layout');
  btn.setAttribute('aria-haspopup', 'menu');
  btn.setAttribute('aria-expanded', 'false');
  btn.innerHTML = ICON_MENU;
  btn.addEventListener('mousedown', (e) => e.stopPropagation());
  btn.addEventListener('pointerdown', (e) => e.stopPropagation());
  btn.addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (btn.getAttribute('aria-expanded') === 'true' && isContextMenuOpen()) { closeContextMenu(); return; }
    openMenu(btn, _keyOf(frame), { keyboard: e.detail === 0 });
  });
  if (before && before.parentNode) before.parentNode.insertBefore(btn, before);
  else header.appendChild(btn);
}


function _setImp(el, prop, v) {
  if (el.style.getPropertyValue(prop) === v && el.style.getPropertyPriority(prop) === 'important') return;
  el.style.setProperty(prop, v, 'important');
}

function _applyRect(content, r) {
  _setImp(content, 'position', 'fixed');
  _setImp(content, 'left', Math.round(r.left) + 'px');
  _setImp(content, 'top', Math.round(r.top) + 'px');
  _setImp(content, 'width', Math.max(0, Math.round(r.width)) + 'px');
  _setImp(content, 'height', Math.max(0, Math.round(r.height)) + 'px');
  _setImp(content, 'max-height', Math.max(0, Math.round(r.height)) + 'px');
  _setImp(content, 'max-width', 'none');
  _setImp(content, 'right', 'auto');
  _setImp(content, 'bottom', 'auto');
  _setImp(content, 'margin', '0');
  _setImp(content, 'transform', 'none');
  _setImp(content, 'border-radius', '0');
}

function _pruneDisconnected() {
  for (const [key, m] of [..._docked]) {
    if (m.el && m.el.isConnected === false) { undock(m.el, { restore: false }); continue; }
    if (key !== CHAT_KEY && m.el && !isWindowShown(m.el)) undock(m.el, { restore: false });
  }
}

function _zOf(el) {
  try {
    const z = parseInt(getComputedStyle(el).zIndex, 10);
    return Number.isFinite(z) ? z : 0;
  } catch (_) { return 0; }
}

/** Re-apply dock geometry. */
export function relayout() {
  if (typeof document === 'undefined' || !_body()) return;
  _pruneDisconnected();
  _reconcile();
  if (!_isDesktop()) {
    for (const m of _docked.values()) {
      if (m.content) _clearRect(m.content);
      m.el.classList.remove(TAB_HIDDEN);
      m.content?.classList?.remove(TAB_HIDDEN, 'dockarea-overlay');
    }
    document.querySelectorAll('.dockcol-handle, .dockarea-tabs, .dock-stripe, .dock-center-empty').forEach(n => n.remove());
    _stripeSig = {};
    _chatRect = null;
    _setReserve(null);
    _freeAreaUpdate(null);
    return;
  }
  const g = _geometry();
  const keepTabs = new Set();
  const keepHandles = new Set();
  _chatRect = null;
  for (const a of AREAS) {
    const vis = g.vis[a];
    if (!vis.length) continue;
    const rects = _groupRects(a, g.rects[a], _fracs(vis));
    vis.forEach((grp, i) => _layoutGroup(a, grp, rects[i], keepTabs));
    _addHandles(a, g.rects[a], rects, vis, keepHandles);
  }
  if (g.vis.center.length) _layoutGroup(CENTER, g.vis.center[0], g.rects.center, keepTabs);
  _renderCenterEmpty(_on(CENTER) && !g.vis.center.length ? g.rects.center : null);
  document.querySelectorAll('.dockarea-tabs').forEach(n => { if (!keepTabs.has(n.id)) n.remove(); });
  document.querySelectorAll('.dockcol-handle').forEach(n => { if (!keepHandles.has(n.dataset.hid)) n.remove(); });
  _renderStripes(g);
  _setReserve(g);
  _freeAreaUpdate(g);
}

/** freeArea.js re-measures after a relayout: stripe px and reserving area px (null = phone). */
function _freeAreaUpdate(g) {
  let dims = null;
  if (g) {
    const res = (a) => (g.vis[a].some(grp => !_isOverlay(grp.active)) ? g.size[a] : 0);
    const opt = (a, v) => (_on(a) ? v : 0);
    dims = {
      stripes: { left: g.s.left, right: g.s.right + _lookoutW(), top: opt('top', g.s.top), bottom: opt('bottom', g.s.bottom) },
      areas: { left: res('left'), right: res('right'), top: opt('top', res('top')), bottom: opt('bottom', res('bottom')) },
    };
  }
  try { window.odyFreeArea?.update?.(dims); } catch (_) {}
}

let _chatRect = null;

/** Lay out one group: shown tab, hidden ones, tab strip. */
function _layoutGroup(a, grp, gr, keepTabs) {
  const strip = grp.keys.length > 1;
  const cr = strip ? { left: gr.left, top: gr.top + TAB_H, width: gr.width, height: gr.height - TAB_H } : gr;
  let topZ = 0;
  for (const k of grp.keys) {
    const m = _docked.get(k);
    m.area = a;
    const hide = k !== grp.active;
    m.el.classList.toggle(TAB_HIDDEN, hide);
    if (k === CHAT_KEY) { _chatRect = cr; continue; }
    if (m.content && m.content !== m.el) m.content.classList.toggle(TAB_HIDDEN, hide);
    m.content?.classList?.toggle('dockarea-overlay', _isOverlay(k));
    if (m.content) _applyRect(m.content, cr);
    topZ = Math.max(topZ, _zOf(m.el));
  }
  if (strip) {
    _renderTabs(a, grp, gr, topZ + 1);
    keepTabs.add(`dockarea-tabs-${a}-${grp.gi}`);
  }
}

/** Centre empty state while chat is in an area. */
function _renderCenterEmpty(r) {
  let el = document.getElementById('dock-center-empty');
  if (!r || r.width < 80 || r.height < 80) { if (el) el.remove(); return; }
  if (!el) {
    el = document.createElement('div');
    el.id = 'dock-center-empty';
    el.className = 'dock-center-empty';
    el.setAttribute('role', 'region');
    el.setAttribute('aria-label', 'Workspace centre');
    const empty = emptyState({
      icon: 'window',
      text: 'The chat is docked. Drag its top bar here to bring it back, drop a window here to fill this space, or open one from a stripe.',
      action: { label: 'Chat back to the centre', onClick: () => chatToCenter() },
    });
    const hint = document.createElement('span');
    hint.className = 'dock-center-drop-hint';
    hint.textContent = 'Drop here: chat back to the centre';
    empty.appendChild(hint);
    el.appendChild(empty);
    document.body.appendChild(el);
  }
  _setPx(el, 'left', r.left); _setPx(el, 'top', r.top); _setPx(el, 'width', r.width); _setPx(el, 'height', r.height);
}

function _scheduleRelayout() {
  if (_relayoutQueued) return;
  _relayoutQueued = true;
  requestAnimationFrame(() => { _relayoutQueued = false; relayout(); });
}

function _setReserve(g) {
  const root = document.documentElement.style;
  const body = document.body;
  const vars = {};
  if (g) {
    const res = (a) => g.vis[a].some(grp => !_isOverlay(grp.active));
    vars['--dockcol-left-w'] = g.s.left + (res('left') ? g.size.left : 0);
    vars['--dockcol-right-w'] = g.s.right + (res('right') ? g.size.right : 0);
    vars['--dockarea-top-h'] = _on('top') ? g.s.top + (res('top') ? g.size.top : 0) : 0;
    vars['--dockarea-bottom-h'] = _on('bottom') ? g.s.bottom + (res('bottom') ? g.size.bottom : 0) : 0;
    vars['--dockarea-bottom-clear'] = _on('bottom') ? g.s.bottom + (g.vis.bottom.length ? g.size.bottom : 0) : 0;
    vars['--stripe-left-w'] = g.s.left;
    vars['--stripe-right-inset'] = g.s.right + _lookoutW();
    vars['--stripe-top-h'] = g.s.top;
    vars['--stripe-bottom-h'] = g.s.bottom;
    if (_chatRect) {
      vars['--chat-dock-left'] = Math.round(_chatRect.left);
      vars['--chat-dock-top'] = Math.round(_chatRect.top);
      vars['--chat-dock-width'] = Math.max(0, Math.round(_chatRect.width));
      vars['--chat-dock-height'] = Math.max(0, Math.round(_chatRect.height));
    }
  }
  const dockedChatArea = g && _chatRect ? (_docked.get(CHAT_KEY)?.area || null) : null;
  body.classList.toggle('chat-docked', !!dockedChatArea);
  for (const a of AREAS) body.classList.toggle(`chat-docked-${a}`, dockedChatArea === a);
  body.classList.toggle('chat-tab-hidden', !!dockedChatArea && !!_chatEl()?.classList.contains(TAB_HIDDEN));
  const sig = JSON.stringify(vars) + (g ? AREAS.map(a => g.vis[a].length).join('') : 'off')
    + (body.classList.contains('chat-tab-hidden') ? 'h' : '');
  body.classList.toggle('dockarea-on', !!g);
  body.classList.toggle('dockarea-top-on', !!g && _on('top'));
  body.classList.toggle('dockarea-bottom-on', !!g && _on('bottom'));
  for (const a of AREAS) body.classList.toggle(`dockcol-${a}-active`, !!g && g.vis[a].length > 0);
  for (const name of ['--dockcol-left-w', '--dockcol-right-w', '--dockarea-top-h', '--dockarea-bottom-h',
    '--dockarea-bottom-clear', '--stripe-left-w', '--stripe-right-inset', '--stripe-top-h', '--stripe-bottom-h',
    '--chat-dock-left', '--chat-dock-top', '--chat-dock-width', '--chat-dock-height']) {
    if (name in vars) root.setProperty(name, vars[name] + 'px');
    else root.removeProperty(name);
  }
  if (sig !== _lastReserve) {
    _lastReserve = sig;
    requestAnimationFrame(() => { try { window.dispatchEvent(new Event('resize')); } catch (_) {} });
  }
}

/** floatStack.js: bottom area rect while showing windows. */
export function bottomRect() {
  if (!_isDesktop() || !_on('bottom')) return null;
  const g = _geometry();
  if (!g.vis.bottom.length) return null;
  const r = g.rects.bottom;
  return { left: r.left, top: r.top, right: r.left + r.width, bottom: r.top + r.height, width: r.width, height: r.height };
}


function _renderTabs(area, grp, gr, z) {
  const id = `dockarea-tabs-${area}-${grp.gi}`;
  let strip = document.getElementById(id);
  if (!strip) {
    strip = document.createElement('div');
    strip.id = id;
    strip.className = 'dockarea-tabs';
    strip.setAttribute('role', 'tablist');
    _wireTabs(strip);
    document.body.appendChild(strip);
  }
  strip.dataset.area = area;
  strip.dataset.gi = String(grp.gi);
  _setPx(strip, 'left', gr.left); _setPx(strip, 'top', gr.top); _setPx(strip, 'width', gr.width); _setPx(strip, 'height', TAB_H);
  if (strip.style.zIndex !== String(z)) strip.style.zIndex = String(z);
  const sig = grp.keys.map(k => `${k}:${_labelOf(k, _docked.get(k)?.el)}`).join('|') + '#' + grp.active;
  if (strip.dataset.sig === sig) return;
  strip.dataset.sig = sig;
  const focusKey = strip.contains(document.activeElement) ? document.activeElement.closest('.dockarea-tab')?.dataset.key : null;
  strip.innerHTML = '';
  for (const k of grp.keys) {
    const m = _docked.get(k);
    const label = _labelOf(k, m && m.el);
    const tab = document.createElement('div');
    tab.className = 'dockarea-tab';
    tab.dataset.key = k;
    tab.dataset.active = k === grp.active ? 'true' : 'false';
    tab.innerHTML = `<button type="button" class="dockarea-tab-btn" role="tab" aria-selected="${k === grp.active}" tabindex="${k === grp.active ? 0 : -1}" title="${_esc(label)}: click to show, drag to move">${_svg(_iconOf(k, m && m.el), 13)}<span>${_esc(label)}</span></button>`
      + (k === CHAT_KEY ? '' : `<button type="button" class="dockarea-tab-close" title="Close ${_esc(label)}" aria-label="Close ${_esc(label)}">${ICON_CLOSE}</button>`);
    strip.appendChild(tab);
  }
  if (focusKey) strip.querySelector(`.dockarea-tab[data-key="${CSS.escape(focusKey)}"] .dockarea-tab-btn`)?.focus();
}

function _wireTabs(strip) {
  let drag = null;
  strip.addEventListener('pointerdown', (e) => {
    const btn = e.target.closest?.('.dockarea-tab-btn');
    if (!btn || e.button !== 0) return;
    drag = { key: btn.closest('.dockarea-tab').dataset.key, x: e.clientX, y: e.clientY, moved: false, id: e.pointerId, btn };
    try { btn.setPointerCapture(e.pointerId); } catch (_) {}
  });
  strip.addEventListener('pointermove', (e) => {
    if (!drag) return;
    if (!drag.moved) {
      if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < DRAG_PX) return;
      drag.moved = true;
      _beginTabDrag(drag, e);
    }
    _moveTabDrag(drag, e);
  });
  const end = (e, cancel) => {
    const d = drag;
    drag = null;
    if (!d) return;
    if (d.moved) { _endTabDrag(d, e, cancel); return; }
    if (!cancel) activate(d.key);
  };
  strip.addEventListener('pointerup', (e) => end(e, false));
  strip.addEventListener('pointercancel', (e) => end(e, true));
  strip.addEventListener('click', (e) => {
    const close = e.target.closest?.('.dockarea-tab-close');
    if (close) { e.preventDefault(); _closeWindow(close.closest('.dockarea-tab').dataset.key); return; }
    const btn = e.target.closest?.('.dockarea-tab-btn');
    if (btn && e.detail === 0) activate(btn.closest('.dockarea-tab').dataset.key);
  });
  strip.addEventListener('keydown', (e) => {
    const btn = e.target.closest?.('.dockarea-tab-btn');
    if (!btn) return;
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight' && e.key !== 'Home' && e.key !== 'End') return;
    const items = [...strip.querySelectorAll('.dockarea-tab-btn')];
    const i = items.indexOf(btn);
    const n = e.key === 'Home' ? 0 : e.key === 'End' ? items.length - 1
      : (i + (e.key === 'ArrowRight' ? 1 : -1) + items.length) % items.length;
    e.preventDefault();
    const key = items[n].closest('.dockarea-tab').dataset.key;
    activate(key);
    requestAnimationFrame(() => strip.querySelector(`.dockarea-tab[data-key="${CSS.escape(key)}"] .dockarea-tab-btn`)?.focus());
  });
}

function _beginTabDrag(d, e) {
  if (d.key === CHAT_KEY) { d.chat = true; _chatDragStart(); return; }
  const m = _docked.get(d.key);
  if (!m) return;
  d.frame = m.el;
  d.content = m.content;
  activate(d.key);
  undock(m.el, { restore: true });
  const c = d.content;
  const r = c.getBoundingClientRect();
  const w = r.width || 520;
  c.style.position = 'fixed';
  c.style.margin = '0';
  c.style.transform = 'none';
  d.dx = Math.min(w - 20, Math.max(20, w / 3));
  d.dy = 14;
  try { window.zOrder?.raise?.(d.frame); } catch (_) {}
  document.body.classList.add('dockarea-tab-dragging');
}

function _moveTabDrag(d, e) {
  if (d.chat) { _chatDragMove(e); return; }
  if (!d.content) return;
  d.content.style.left = Math.round(e.clientX - d.dx) + 'px';
  d.content.style.top = Math.round(Math.max(0, e.clientY - d.dy)) + 'px';
  d.zone = window.odyTileManager?.previewZoneAt?.(e.clientX, e.clientY, d.frame) || null;
}

function _endTabDrag(d, e, cancel) {
  if (d.chat) { _chatDragEnd(e, cancel); return; }
  document.body.classList.remove('dockarea-tab-dragging');
  window.odyTileManager?.clearPreview?.();
  if (!d.frame) return;
  if (!cancel && d.zone) { window.odyTileManager?.snapModalToZone?.(d.frame, d.zone); return; }
  _floatRemember(d.frame, d.content);
}


let _chatDrag = null;

/** Chat landing zone for (x, y), or null. */
export function chatZoneAt(x, y) {
  if (!_isDesktop()) return null;
  const z = zoneAtPoint(x, y, CHAT_KEY);
  if (z && z.area !== CENTER) return z;
  const g = _geometry({ exclude: CHAT_KEY });
  if (_docked.has(CHAT_KEY) && _inRect(x, y, _geometry().rects.center)) {
    return { name: 'center', side: CENTER, area: CENTER, index: 0, tab: null, rect: { ...g.rects.center } };
  }
  if (x <= g.inner.l + EDGE_PX) return _newGroupZone('left', y, CHAT_KEY);
  if (x >= g.inner.r - EDGE_PX) return _newGroupZone('right', y, CHAT_KEY);
  return null;
}

function _chatDragStart() {
  _chatDrag = { zone: null };
  document.body.classList.add('chat-dragging');
  document.getElementById('dock-center-empty')?.classList.add('chat-drop-target');
}

function _chatDragMove(e) {
  if (!_chatDrag) return;
  const z = chatZoneAt(e.clientX, e.clientY);
  _chatDrag.zone = z;
  document.getElementById('dock-center-empty')?.classList.toggle('chat-drop-hover', !!z && z.area === CENTER);
  const tm = window.odyTileManager;
  if (z && tm && tm.showGhost) tm.showGhost(z.rect);
  else tm?.clearPreview?.();
}

function _chatDragEnd(e, cancel) {
  const d = _chatDrag;
  _chatDrag = null;
  document.body.classList.remove('chat-dragging');
  document.getElementById('dock-center-empty')?.classList.remove('chat-drop-target', 'chat-drop-hover');
  window.odyTileManager?.clearPreview?.();
  if (!d || cancel || !d.zone) return;
  if (d.zone.area === CENTER) chatToCenter();
  else dockChat(d.zone.area, d.zone.index, { tab: d.zone.tab ?? null });
}

const _CHAT_DRAG_SKIP = 'button, a, input, select, textarea, label, [contenteditable="true"], [role="menu"], .export-dropdown-menu';

function _wireChatDrag() {
  const bar = document.querySelector(`#${CHAT_ID} > .chat-top-bar`);
  if (!bar || bar.dataset.chatDrag) return;
  bar.dataset.chatDrag = '1';
  bar.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || !_isDesktop() || e.target.closest?.(_CHAT_DRAG_SKIP)) return;
    const start = { x: e.clientX, y: e.clientY, id: e.pointerId, moved: false };
    const move = (ev) => {
      if (ev.pointerId !== start.id) return;
      if (!start.moved) {
        if (Math.hypot(ev.clientX - start.x, ev.clientY - start.y) < DRAG_PX) return;
        start.moved = true;
        try { bar.setPointerCapture(start.id); } catch (_) {}
        _chatDragStart();
      }
      ev.preventDefault();
      _chatDragMove(ev);
    };
    const up = (ev) => {
      if (ev.pointerId !== start.id) return;
      window.removeEventListener('pointermove', move, true);
      window.removeEventListener('pointerup', up, true);
      window.removeEventListener('pointercancel', up, true);
      if (start.moved) _chatDragEnd(ev, ev.type === 'pointercancel');
    };
    window.addEventListener('pointermove', move, true);
    window.addEventListener('pointerup', up, true);
    window.addEventListener('pointercancel', up, true);
  });
}

/** Chat layout button (top bar, desktop). */
function _ensureChatButton() {
  const bar = document.querySelector(`#${CHAT_ID} > .chat-top-bar`);
  if (!bar || bar.querySelector('.chat-dock-btn')) return;
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.id = 'chat-dock-btn';
  btn.className = 'dockarea-menu-btn chat-dock-btn';
  btn.title = 'Move the chat: centre or a dock area (or drag this bar); pinned chat';
  btn.setAttribute('aria-label', 'Chat layout');
  btn.setAttribute('aria-haspopup', 'menu');
  btn.setAttribute('aria-expanded', 'false');
  btn.innerHTML = ICON_MENU;
  btn.addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (btn.getAttribute('aria-expanded') === 'true' && isContextMenuOpen()) { closeContextMenu(); return; }
    openMenu(btn, CHAT_KEY, { keyboard: e.detail === 0 });
  });
  bar.appendChild(btn);
}


function _handle(hid, cls, style, onDelta, title, orientation) {
  let h = document.querySelector(`.dockcol-handle[data-hid="${hid}"]`);
  if (!h) {
    h = document.createElement('div');
    h.className = `dockcol-handle ${cls}`;
    h.dataset.hid = hid;
    h.setAttribute('role', 'separator');
    h.setAttribute('aria-orientation', orientation);
    h.title = title;
    _dragHandle(h, (dx, dy) => h._onDelta && h._onDelta(dx, dy));
    const size = cls.includes('dockcol-split') ? document.querySelector(`.dockcol-handle[data-hid="${hid.split('-')[0]}-size"]`) : null;
    if (size) document.body.insertBefore(h, size);
    else document.body.appendChild(h);
  }
  h._onDelta = onDelta;
  for (const [k, v] of Object.entries(style)) if (h.style[k] !== v) h.style[k] = v;
  return h;
}

function _addHandles(area, r, rects, vis, keep) {
  const vertical = _isSideArea(area);
  let top = 0;
  vis.forEach(grp => grp.keys.forEach(k => { top = Math.max(top, _zOf(_docked.get(k).el)); }));
  if (_holdsChat(area)) for (const m of _docked.values()) if (m.area === CENTER) top = Math.max(top, _zOf(m.el));
  const z = String(top + 1);
  let style;
  if (area === 'left') style = { left: (r.left + r.width - HANDLE_PX / 2) + 'px', top: r.top + 'px', width: HANDLE_PX + 'px', height: r.height + 'px' };
  else if (area === 'right') style = { left: (r.left - HANDLE_PX / 2) + 'px', top: r.top + 'px', width: HANDLE_PX + 'px', height: r.height + 'px' };
  else if (area === 'top') style = { left: r.left + 'px', top: (r.top + r.height - HANDLE_PX / 2) + 'px', width: r.width + 'px', height: HANDLE_PX + 'px' };
  else style = { left: r.left + 'px', top: (r.top - HANDLE_PX / 2) + 'px', width: r.width + 'px', height: HANDLE_PX + 'px' };
  style.zIndex = String(top + 2);
  const sizeHid = `${area}-size`;
  const h = _handle(sizeHid, vertical ? 'dockcol-width' : 'dockcol-height', style, (dx, dy) => {
    const g = _geometry();
    const base = g.size[area] || _minSize(area);
    const delta = area === 'left' ? dx : area === 'right' ? -dx : area === 'top' ? dy : -dy;
    _layout.areas[area].size = Math.max(_minSize(area), Math.round(base + delta));
    const cl = _geometry().size[area];
    if (cl) _layout.areas[area].size = cl;
    relayout();
  }, vertical ? 'Drag to resize the docked area' : 'Drag to resize the docked area', vertical ? 'vertical' : 'horizontal');
  h.dataset.side = area;
  h.dataset.kind = 'width';
  keep.add(sizeHid);
  for (let i = 0; i < rects.length - 1; i += 1) {
    const a = rects[i];
    const st = vertical
      ? { left: a.left + 'px', top: (a.top + a.height - HANDLE_PX / 2) + 'px', width: a.width + 'px', height: HANDLE_PX + 'px', zIndex: z }
      : { left: (a.left + a.width - HANDLE_PX / 2) + 'px', top: a.top + 'px', width: HANDLE_PX + 'px', height: a.height + 'px', zIndex: z };
    const hid = `${area}-split-${i}`;
    const idx = i;
    const sh = _handle(hid, vertical ? 'dockcol-split' : 'dockcol-split dockcol-split-h', st, (dx, dy) => {
      const cur = _visGroups(area);
      if (idx >= cur.length - 1) return;
      const fr = _fracs(cur);
      const g = _geometry();
      const total = vertical ? g.rects[area].height : g.rects[area].width;
      if (!total) return;
      const delta = (vertical ? dy : dx) / total;
      const minF = MIN_SLOT / total;
      const x = fr[idx] + delta;
      const y = fr[idx + 1] - delta;
      if (x < minF || y < minF) return;
      fr[idx] = x; fr[idx + 1] = y;
      cur.forEach((grp, j) => { _layout.areas[area].groups[grp.gi].frac = fr[j]; });
      relayout();
    }, 'Drag to resize the stacked windows', vertical ? 'horizontal' : 'vertical');
    sh.dataset.side = area;
    sh.dataset.kind = 'split';
    sh.dataset.index = String(i);
    keep.add(hid);
  }
}

function _dragHandle(h, onDelta) {
  h.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    e.stopPropagation();
    let lastX = e.clientX;
    let lastY = e.clientY;
    try { h.setPointerCapture(e.pointerId); } catch (_) {}
    document.body.classList.add('dockcol-resizing');
    const move = (ev) => {
      const dx = ev.clientX - lastX;
      const dy = ev.clientY - lastY;
      lastX = ev.clientX; lastY = ev.clientY;
      if (dx || dy) onDelta(dx, dy);
    };
    const up = () => {
      document.body.classList.remove('dockcol-resizing');
      h.removeEventListener('pointermove', move);
      h.removeEventListener('pointerup', up);
      h.removeEventListener('pointercancel', up);
      _save();
    };
    h.addEventListener('pointermove', move);
    h.addEventListener('pointerup', up);
    h.addEventListener('pointercancel', up);
  });
}


/** Dock settings: areas on, per-window stripe and mode. */
export function layoutState() {
  const windows = _stripeWindows().map(w => ({ key: w.key, label: w.label, stripe: stripeOf(w.key), mode: modeOf(w.key) }));
  windows.push({ key: DOC_KEY, label: 'Document', stripe: null, mode: modeOf(DOC_KEY) });
  return {
    areaOn: { ..._layout.areaOn },
    chat: { area: chatArea(), docked: _docked.has(CHAT_KEY) },
    windows,
    docked: [..._docked.entries()].map(([key, m]) => ({ key, area: m.area, shown: !m.el.classList.contains(TAB_HIDDEN) })),
  };
}

export function areaOn(area) { return _on(area); }

/** Top/bottom area on/off (off: windows to the left stripe's second half). */
export function setAreaOn(area, on) {
  if (!OPTIONAL_AREAS.includes(area)) return false;
  const want = !!on;
  if (_layout.areaOn[area] === want) return true;
  _layout.areaOn[area] = want;
  if (!want) {
    const moving = [..._docked.entries()].filter(([, m]) => m.area === area).map(([, m]) => m.el);
    _foldArea(area);
    moving.forEach(el => { const m = _docked.get(_keyOf(el)); if (m) m.area = STRIPE_FALLBACK; });
  } else {
    for (const w of _stripeWindows()) {
      if (stripeOf(w.key) !== area) continue;
      const at = _find(w.key);
      if (!at || at.area === area) continue;
      const m = _docked.get(w.key);
      if (m) { dock(m.el, area, 99, { half: _halfOf(w.key, area) }); continue; }
      _removeKey(w.key);
      _insertInto(_layout, w.key, area, null, null);
      const p = _layout.placements[w.key];
      if (p && p.kind === 'area') p.area = area;
    }
  }
  relayout();
  _save();
  _announceDock();
  return true;
}

/** Dock layout part, for Settings reset + Undo. */
export function dockSnapshot() {
  return JSON.parse(JSON.stringify({ areas: _layout.areas, areaOn: _layout.areaOn, overlay: _layout.overlay, stripes: _layout.stripes,
    stripeOrder: _layout.stripeOrder || {} }));
}

/** Restore dock snapshot (Undo), or defaults with null. exact: unlisted windows lose area place. */
export function applyDockSnapshot(snap, { exact = false } = {}) {
  _healDone = true;
  const s = snap || { areas: _emptyLayout().areas, areaOn: { ...DEFAULT_AREA_ON }, overlay: {}, stripes: {}, stripeOrder: {} };
  const data = { ..._serialize(), areas: s.areas, areaOn: s.areaOn, overlay: s.overlay, stripes: s.stripes };
  if (s.stripeOrder && typeof s.stripeOrder === 'object') data.stripeOrder = s.stripeOrder;
  if (!snap || exact) {
    for (const [k, p] of Object.entries(data.placements)) if (p.kind === 'area') delete data.placements[k];
  }
  if (snap) {
    for (const a of ALL_AREAS) for (const g0 of (s.areas?.[a]?.groups || [])) for (const k of g0.tabs || []) {
      if (_persistable(k) && k !== CHAT_KEY) data.placements[k] = { kind: 'area', area: a };
    }
  }
  const open = [..._docked.values()].map(m => m.el);
  _accept(data);
  for (const el of open) {
    const key = _keyOf(el);
    if (key === CHAT_KEY) continue;
    if (!_find(key) && !_transient.has(key)) {
      const m = _docked.get(key);
      _docked.delete(key);
      el.classList.remove('modal-col-docked', TAB_HIDDEN);
      if (m && m.content) { m.content.classList.remove(TAB_HIDDEN, 'dockarea-overlay'); _restoreFloat(m.content); delete m.content.dataset._tileZone; }
      if (key === DOC_KEY) el.classList.remove('doc-windowed');
    }
  }
  relayout();
  if (_isDesktop()) {
    for (const a of ALL_AREAS) for (const g0 of _layout.areas[a].groups) for (const k of g0.tabs) {
      if (k === CHAT_KEY || _docked.has(k)) continue;
      const frame = _frameForKey(k);
      if (frame && isWindowShown(frame) && !frame.classList.contains('tool-fullscreen')) redock(frame);
    }
  }
  _save();
  _announceDock();
}

function _announceDock() {
  try { window.dispatchEvent(new CustomEvent('outis:dock-layout', { detail: layoutState() })); } catch (_) {}
}


/** Registry windows open now (not chat or document pane). */
function _openKeys() {
  const out = [];
  for (const w of _stripeWindows()) {
    if (!_persistable(w.key)) continue;
    const frame = _frameForKey(w.key);
    if (frame && isWindowShown(frame)) out.push(w.key);
  }
  return out;
}

/** Window arrangement a layout preset keeps. */
export function arrangement() {
  const snap = dockSnapshot();
  const open = _openKeys();
  const floats = {};
  for (const k of open) {
    const p = _layout.placements[k];
    if (p && (p.kind === 'float' || p.kind === 'fullscreen') && !_find(k)) floats[k] = JSON.parse(JSON.stringify(p));
  }
  return { ...snap, chatPane: chatPanePrefs(), defaultMode: defaultMode(), open, floats };
}

/** Apply arrangement (layout preset); missing parts kept, unlisted docked windows close. */
export function applyArrangement(arr) {
  if (!arr || typeof arr !== 'object') return false;
  const cur = dockSnapshot();
  const wasDocked = [..._docked.keys()].filter(k => k !== CHAT_KEY && k !== DOC_KEY && !_transient.has(k));
  const snap = {
    areas: arr.areas && typeof arr.areas === 'object' ? arr.areas : _emptyLayout().areas,
    areaOn: arr.areaOn && typeof arr.areaOn === 'object' ? arr.areaOn : cur.areaOn,
    overlay: arr.overlay && typeof arr.overlay === 'object' ? arr.overlay : {},
    stripes: arr.stripes && typeof arr.stripes === 'object' ? arr.stripes : cur.stripes,
    stripeOrder: arr.stripeOrder && typeof arr.stripeOrder === 'object' ? arr.stripeOrder : cur.stripeOrder,
  };
  applyDockSnapshot(snap, { exact: true });
  for (const k of wasDocked) {
    const frame = _frameForKey(k);
    if (!_find(k) && frame && isWindowShown(frame)) _closeWindow(k);
  }
  if (DEFAULT_MODES.includes(arr.defaultMode)) setDefaultMode(arr.defaultMode);
  if (arr.chatPane && typeof arr.chatPane === 'object') setChatPanePrefs(arr.chatPane);
  if (arr.floats && typeof arr.floats === 'object') {
    for (const [k, p] of Object.entries(arr.floats)) {
      if (!_persistable(k) || _find(k) || !p || typeof p !== 'object') continue;
      const clean = _cleanPlacements({ [k]: p })[k];
      if (clean && clean.kind !== 'area') _layout.placements[k] = { ...clean, at: Date.now() };
    }
    _save();
  }
  if (Array.isArray(arr.open) && _isDesktop()) {
    for (const k of arr.open) {
      if (typeof k !== 'string' || k === CHAT_KEY || k === DOC_KEY || !windowByKey(k)) continue;
      const frame = _frameForKey(k);
      if (frame && isWindowShown(frame)) continue;
      try { openWindow(k); } catch (_) {}
    }
  }
  return true;
}

/** modalSnap.applyEdgeDock: stored place wins, else dock into `side`. transient: undone on close. */
export function dockEdge(el, side = 'right', { transient = false } = {}) {
  const frame = _frameOf(el);
  if (!frame || !_isDesktop()) return false;
  const key = _keyOf(frame);
  const area = _isArea(side) && _on(side) ? side : 'right';
  if (transient) {
    if (_docked.has(key)) return true;
    return dock(frame, area, 99, { transient: true });
  }
  if (_docked.has(key)) return true;
  if (_find(key) || (_layout.placements[key] && _layout.placements[key].kind === 'area')) return redock(frame);
  const p = _layout.placements[key];
  if (p && p.kind !== 'area') return false;
  return dock(frame, area, 99);
}


function _watchBody() {
  if (typeof MutationObserver === 'undefined' || !document.body) return;
  let was = document.body.classList.contains('lookout-docked');
  new MutationObserver(() => {
    const now = document.body.classList.contains('lookout-docked');
    if (now !== was) { was = now; relayout(); }
  }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
  const relevant = (v) => new Set(String(v || '').split(/\s+/).filter(t => /^layout-/.test(t)));
  const same = (a, b) => a.size === b.size && [...a].every(t => b.has(t));
  new MutationObserver((muts) => {
    if (muts.some(m => !same(relevant(m.oldValue), relevant(m.target.getAttribute('class'))))) _scheduleRelayout();
  }).observe(document.documentElement, { attributes: true, attributeFilter: ['class'], attributeOldValue: true });
  new MutationObserver((muts) => {
    if (muts.some(m => !same(relevant(m.oldValue), relevant(m.target.getAttribute('class'))))) _scheduleRelayout();
  }).observe(document.body, { attributes: true, attributeFilter: ['class'], attributeOldValue: true });
}

if (typeof window !== 'undefined' && typeof document !== 'undefined' && document.addEventListener) {
  try { registerContextMenu('.dock-stripe-btn', (btn) => _stripeMenu(btn.dataset.key)); } catch (_) {}
  document.addEventListener('keydown', _onSlotKey);
  const _later = () => _scheduleRelayout();
  window.addEventListener('outis:tool-window-state', _later);
  window.addEventListener('outis:modal-opened', _later);
  window.addEventListener('outis:window-raised', _later);
  window.addEventListener('outis-ui-vis-changed', _later);
}

_loadLocal();
_dropRetiredStores();
if (typeof window !== 'undefined') {
  window.odyWindowLayout = {
    switchBar: switchBarPrefs, setSwitchBar: setSwitchBarPrefs,
    switchBarDefaults: () => ({ ...SWITCH_BAR_DEFAULTS }),
    chatPane: chatPanePrefs, setChatPane: setChatPanePrefs,
    chatPaneDefaults: () => ({ ...CHAT_PANE_DEFAULTS }), chatPaneCorners: [...CHAT_PANE_CORNERS],
  };
  window.odyDockAreas = {
    dock, undock, redock, dockEdge, isDocked, sideOf, activate, reveal, relayout,
    modeOf, setMode, stripeOf, setStripe, openDocked, openMenu, menuItems, ensureMenuButton,
    areaOn, setAreaOn, layoutState, dockSnapshot, applyDockSnapshot, bottomRect,
    stripeIconSize, setStripeIconSize, STRIPE_ICON_SIZES: Object.keys(STRIPE_ICON_SIZES),
    stripeOrder, stripeHalf, setStripeOrder, moveStripeIcon, moveStripeIconToOtherHalf, moveStripeDivider,
    stripeWindowOrder, hiddenStripeWindows, windowShortcut, openStripeSlot,
    windowSize, setWindowSize, WINDOW_SIZES: [...WINDOW_SIZES],
    arrangement, applyArrangement, defaultMode, setDefaultMode, dockByDefault, DEFAULT_MODES: [...DEFAULT_MODES],
    zoneAtPoint, placementFor, homeArea: _homeArea, DOC_KEY, AREAS: [...AREAS], MODES: [...MODES],
    dockChat, chatToCenter, chatArea, isChatDocked, revealChat, chatZoneAt, CHAT_KEY, CENTER,
  };
}
try { _watchBody(); } catch (_) {}
if (typeof window !== 'undefined' && window.addEventListener) {
  window.addEventListener('outis:tool-window-state', (e) => {
    const d = e.detail || {};
    if (!d.id) return;
    if (d.state === 'open') {
      try { if (window.__odyWindowRestores?.has?.(d.id)) _reopened.add(d.id); } catch (_) {}
    } else {
      _reopened.delete(d.id);
    }
  }, true);
}
if (typeof document !== 'undefined' && document.addEventListener && typeof window !== 'undefined') {
  const _chatChrome = () => { try { _ensureChatButton(); _wireChatDrag(); } catch (_) {} };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _chatChrome);
  else _chatChrome();
  window.addEventListener('outis:chat-switched', () => { try { revealChat(); } catch (_) {} });
}
if (typeof document !== 'undefined' && document.addEventListener && typeof requestAnimationFrame === 'function') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _scheduleRelayout);
  else _scheduleRelayout();
  _healTimer();
}
