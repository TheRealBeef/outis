import { getState as needsYouState, loadStatus as needsYouStatus, refresh as needsYouRefresh, openItem as needsYouOpen, entityQuestionCard, questionEls } from '../../notify/needsYou.js';
import { emptyState, errorState, renderLoading, errorText } from '../widgets/panelStates.js';
import { openWindow } from '../window/registry.js';
import * as todosApi from '../../tasks/api.js';
import { loadUpcoming, entryTitle, entryMeta, openSubject, ordered as comingOrder } from '../../tasks/comingUp.js';
import uiModule from '../widgets/ui.js?v=20261027b9';
import { scopedKey, dropUnscoped } from './userScope.js';
import { subscribe as liveSubscribe, debounce as liveDebounce } from '../live.js';
import { holdRedraw as holdQuestions } from '../../projects/questions.js';
import { relTime } from '../widgets/relTime.js';
import { fmtTime, fmtDate, localDay } from '../widgets/fmtTime.js';
import { icon as drawIcon } from '../widgets/icons.js';
import { isPhone } from './viewport.js';
import { apiJson } from './http.js';
import { el, btn } from '../widgets/dom.js';
import Storage from './storage.js';
import { clamp } from '../widgets/placement.js';
import { patchKeyed } from '../widgets/rowPatch.js';
import * as Chip from '../widgets/statusChip.js';
import { follow as followStatus, mergeRecords as mergeStatus } from '../../running/index.js';
import { quickAdd } from '../../chat/quickAdd.js';
import { seenApi, seenCounts, KNOWLEDGE_LISTS as SEEN_KNOWLEDGE } from '../widgets/newSince.js';

const LS_KEY = scopedKey('outis-home-dashboard');
dropUnscoped(['outis-home-dashboard']);
const PREF_URL = '/api/prefs/home_dashboard';
const STALE_MS = 60000;
const SAVE_DEBOUNCE_MS = 350;

const _svg = (name, size = 14) => drawIcon(name, { size });

const ICONS = {
  needs_you: 'bell-dot',
  today: 'calendar-days',
  coming_up: 'target',
  task_filter: 'filter',
  running: 'loader-circle',
  projects: 'briefcase',
  knowledge_new: 'sparkle',
  capture: 'square-plus',
  mail: 'mail',
  automations: 'clock-repeat',
  recent_chats: 'message-square',
  model_hosts: 'server',
  weather: 'cloud-sun',
};
const UI_ICONS = {
  edit: 'square-pen',
  done: 'check',
  reset: 'rotate-ccw',
  grip: 'grip-vertical',
  up: 'chevron-left',
  down: 'chevron-right',
  grow: 'maximize-2',
  shrink: 'minimize-2',
  gear: 'sliders-horizontal',
  eye: 'eye',
  eyeOff: 'eye-off',
  open: 'external-link',
  circle: 'circle',
  check: 'circle-check',
};

const OPT_LABELS = { rows: 'Rows', detail: 'Shows', days: 'Days ahead', city: 'City', units: 'Units', filter: 'Filter' };
const CHOICE_LABELS = {
  detail: { rows: 'Titles', counts: 'Counts only' },
  units: { metric: 'Metric (°C, km/h)', imperial: 'Imperial (°F, mph)' },
};

// ── state ───────────────────────────────────────────────────────

let _catalog = [];
let _layout = null;
let _home = false;
let _editing = false;
let _optsOpen = null;
let _configLoaded = false;
let _configPromise = null;
let _saveTimer = null;
let _savePromise = null;
let _dragId = null;
let _packObserver = null;
let _started = false;
let _rev = 0;
const _cache = new Map();
const _inflight = new Map();

function _host() { return document.getElementById('home-dashboard'); }

const _stopped = (fn) => (fn ? (e) => { e.preventDefault(); e.stopPropagation(); fn(e); } : null);

function _get(url) {
  return apiJson(url, { tz: true });
}

// ── layout ──────────────────────────────────────────────────────

function _spec(id) { return _catalog.find(w => w.id === id) || null; }

function _defaultOpts(id) {
  const out = {};
  for (const [name, spec] of Object.entries(_spec(id)?.opts || {})) out[name] = spec.default;
  return out;
}

function _defaultLayout() {
  return { v: 1, widgets: _catalog.map(w => ({ id: w.id, size: w.size, hidden: w.hidden === true, opts: _defaultOpts(w.id) })), phone: null };
}

/** Stored layout fitted to catalogue (unknown dropped, new appended). */
function _fit(layout) {
  if (!_catalog.length) return layout;
  const known = new Set(_catalog.map(w => w.id));
  const seen = new Set();
  const widgets = [];
  for (const w of (layout && Array.isArray(layout.widgets)) ? layout.widgets : []) {
    if (!w || !known.has(w.id) || seen.has(w.id)) continue;
    seen.add(w.id);
    const spec = _spec(w.id);
    // Only catalogue-known options (server refuses others).
    const opts = _defaultOpts(w.id);
    if (w.opts && typeof w.opts === 'object') for (const name of Object.keys(opts)) if (name in w.opts) opts[name] = w.opts[name];
    widgets.push({ id: w.id, size: spec.sizes.includes(w.size) ? w.size : spec.size,
      hidden: typeof w.hidden === 'boolean' ? w.hidden : spec.hidden === true, opts });
  }
  for (const w of _catalog) if (!seen.has(w.id)) widgets.push({ id: w.id, size: w.size, hidden: w.hidden === true, opts: _defaultOpts(w.id) });
  let phone = Array.isArray(layout?.phone) ? layout.phone.filter(id => known.has(id)) : null;
  if (phone) phone = [...new Set(phone), ...widgets.map(w => w.id).filter(id => !phone.includes(id))];
  return { v: 1, widgets, phone };
}

function _entry(id) { return _layout?.widgets.find(w => w.id === id) || null; }
function _opts(id) { return _entry(id)?.opts || _defaultOpts(id); }

/** Widget ids in this screen's order (phone has own once set). */
function _order() {
  const desktop = (_layout?.widgets || []).map(w => w.id);
  if (isPhone() && Array.isArray(_layout?.phone)) return _layout.phone.filter(id => desktop.includes(id));
  return desktop;
}

function _readLocal() {
  const data = Storage.getJSON(LS_KEY, null);
  if (data && Array.isArray(data.widgets) && data.layout) return data;
  return null;
}

function _writeLocal() {
  Storage.setJSON(LS_KEY, { widgets: _catalog, layout: _layout });
}

async function _loadConfig() {
  if (_configPromise) return _configPromise;
  _configPromise = (async () => {
    try {
      const data = await _get('/api/home/config');
      _catalog = Array.isArray(data.widgets) ? data.widgets : [];
      _layout = _fit(data.layout || _defaultLayout());
      _configLoaded = true;
      _writeLocal();
    } catch (e) {
      if (!_catalog.length) throw e;
    } finally {
      _configPromise = null;
    }
  })();
  return _configPromise;
}

function _scheduleSave() {
  _rev += 1;
  _writeLocal();
  clearTimeout(_saveTimer);
  _saveTimer = setTimeout(() => { _saveNow(); }, SAVE_DEBOUNCE_MS);
}

async function _saveNow(value = _layout) {
  clearTimeout(_saveTimer);
  _saveTimer = null;
  _writeLocal();
  const sentRev = _rev;
  const run = (async () => {
    try {
      const data = await apiJson(PREF_URL, { method: 'PUT', body: { value } });
      // Change made mid-save wins (own save follows).
      if (_rev === sentRev) {
        if (data && data.value) _layout = _fit(data.value);
        else if (value === null) _layout = _defaultLayout();
        _writeLocal();
      }
      return true;
    } catch (e) {
      try { uiModule.showError?.(errorText(e, 'The dashboard layout was not saved.')); } catch (_) {}
      try { await _loadConfig(); } catch (_) {}
      _render();
      return false;
    }
  })();
  _savePromise = run;
  try { return await run; } finally { if (_savePromise === run) _savePromise = null; }
}

// ── home state ──────────────────────────────────────────────────

/** Whether dashboard should draw and fetch now. */
function _active() {
  const host = _host();
  if (!_home || !host || host.style.display === 'none' || document.hidden) return false;
  const ws = document.getElementById('welcome-screen');
  return !!ws && !ws.classList.contains('hidden');
}

function _syncChrome() {
  const host = _host();
  const cc = document.getElementById('chat-container');
  const on = _home && !!host && host.style.display !== 'none';
  if (host) host.hidden = !on;
  if (cc) cc.classList.toggle('home-on', on);
}

export function isHome() { return _home; }

export function setHome(on) {
  const next = !!on;
  if (next === _home) { if (next) _show(); return; }
  _home = next;
  _syncLive();
  if (!next) { _editing = false; _optsOpen = null; }
  _syncChrome();
  if (next) _show();
}

/** Start page: fresh chat with dashboard. */
export async function goHome({ focus = !isPhone() } = {}) {
  try {
    if (typeof window.newChat === 'function') {
      await window.newChat({ preferModel: true, focus, carryDocument: false });
    }
  } catch (e) { console.warn('home: new chat failed', e); }
  setHome(true);
}

async function _show() {
  _syncChrome();
  if (!_active()) return;
  if (!_catalog.length) {
    const cached = _readLocal();
    if (cached) { _catalog = cached.widgets; _layout = _fit(cached.layout); }
  }
  _render();
  if (!_configLoaded) {
    try { await _loadConfig(); } catch (e) {
      if (!_catalog.length) { _renderConfigError(e); return; }
    }
    _render();
  }
}

// ── rendering ───────────────────────────────────────────────────

function _renderConfigError(e) {
  const host = _host();
  if (!host) return;
  host.replaceChildren(errorState({ text: "Couldn't load the dashboard.", error: e,
    onRetry: () => { _configLoaded = false; _show(); } }));
}

function _render() {
  const host = _host();
  if (!host || !_layout || !_catalog.length) {
    if (host && !_catalog.length) renderLoading(host, 'Loading dashboard…');
    return;
  }
  const scroll = host.closest('#welcome-screen')?.scrollTop || 0;
  const focusKey = _focusKey(host);
  host.classList.toggle('home-editing', _editing);
  const bar = el('div', 'home-dash-bar');
  bar.appendChild(el('span', 'home-dash-title', _editing ? 'Editing' : 'Dashboard'));
  bar.appendChild(el('span', 'grow'));
  if (_editing) {
    if (isPhone() && Array.isArray(_layout.phone)) {
      const same = el('button', 'home-dash-btn', 'Desktop order');
      same.type = 'button';
      same.title = 'Use the desktop order on the phone again';
      same.dataset.focus = 'bar-desktop';
      same.addEventListener('click', () => { _layout.phone = null; _scheduleSave(); _render(); });
      bar.appendChild(same);
    }
    const reset = btn('', 'home-dash-btn', _stopped(_reset), { title: 'Reset the dashboard', icon: UI_ICONS.reset, iconSize: 13 });
    reset.insertAdjacentHTML('beforeend', '<span>Reset</span>');
    reset.dataset.focus = 'bar-reset';
    bar.appendChild(reset);
    const done = btn('', 'home-dash-btn home-dash-primary', _stopped(() => _setEditing(false)), { title: 'Done editing', icon: UI_ICONS.done, iconSize: 13 });
    done.insertAdjacentHTML('beforeend', '<span>Done</span>');
    done.dataset.focus = 'bar-toggle';
    bar.appendChild(done);
  } else {
    const edit = btn('', 'home-dash-btn', _stopped(() => _setEditing(true)), { title: 'Edit the dashboard', icon: UI_ICONS.edit, iconSize: 13 });
    edit.insertAdjacentHTML('beforeend', '<span>Edit</span>');
    edit.dataset.focus = 'bar-toggle';
    bar.appendChild(edit);
  }
  const grid = el('div', 'home-dash-grid');
  const order = _order();
  order.forEach((id, index) => {
    const entry = _entry(id);
    if (!entry) return;
    if (entry.hidden && !_editing) return;
    grid.appendChild(_card(entry, index, order.length));
  });
  if (!grid.childElementCount) {
    grid.appendChild(emptyState({ text: 'Every widget is hidden. Edit to show some.', compact: true, className: 'home-dash-empty' }));
  }
  host.replaceChildren(bar, grid);
  _pack(grid);
  const ws = host.closest('#welcome-screen');
  if (ws) ws.scrollTop = scroll;
  if (focusKey) _restoreFocus(host, focusKey);
}

const PACK_ROW_PX = 4;
function _pack(grid) {
  _packObserver?.disconnect();
  _packObserver = null;
  if (typeof ResizeObserver === 'undefined') return;
  const fit = (card) => {
    const gap = parseFloat(getComputedStyle(grid).columnGap) || 0;
    const h = card.getBoundingClientRect().height;
    card.style.gridRowEnd = `span ${Math.max(1, Math.ceil((h + gap) / PACK_ROW_PX))}`;
  };
  _packObserver = new ResizeObserver(entries => entries.forEach(e => { if (e.target.isConnected) fit(e.target); }));
  grid.querySelectorAll(':scope > *').forEach(c => _packObserver.observe(c));
}

function _focusKey(host) {
  const el = document.activeElement;
  if (!el || !host.contains(el)) return null;
  const keyed = el.closest('[data-focus]');
  if (keyed) return keyed.dataset.focus;
  const card = el.closest('.home-card[data-widget]');
  return card ? `${card.dataset.widget}:card` : null;
}

function _restoreFocus(host, key) {
  const find = (k) => host.querySelector(`[data-focus="${CSS.escape(k)}"]`);
  const usable = (el) => el && !el.disabled && el.getClientRects().length > 0;
  const [widget, part] = key.split(':');
  const tries = [key];
  if (part === 'up') tries.push(`${widget}:down`);
  if (part === 'down') tries.push(`${widget}:up`);
  if (part) tries.push(`${widget}:card`);
  tries.push('bar-toggle');
  for (const k of tries) {
    const el = find(k);
    if (usable(el)) { el.focus({ preventScroll: true }); return; }
  }
}

function _card(entry, index, count) {
  const spec = _spec(entry.id);
  const card = el('article', `home-card home-card-${entry.size}`);
  card.dataset.widget = entry.id;
  card.dataset.focus = `${entry.id}:card`;
  card.tabIndex = -1;
  if (entry.hidden) card.classList.add('home-card-off');
  card.setAttribute('aria-label', spec.label);
  const head = el('header', 'home-card-head');
  const icon = el('span', 'home-card-icon');
  icon.innerHTML = _svg(ICONS[entry.id] || ICONS.today, 16);
  head.appendChild(icon);
  const title = el('span', 'home-card-title', spec.label);
  head.appendChild(title);
  head.appendChild(el('span', 'home-card-count'));
  if (spec.window && !_editing) {
    head.appendChild(btn('', 'home-card-open', _stopped(() => openWindow(spec.window)), { title: `Open ${spec.label}`, icon: UI_ICONS.open, iconSize: 13 }));
  }
  card.appendChild(head);
  const body = el('div', 'home-card-body');
  card.appendChild(body);
  if (_editing) {
    card.appendChild(_tools(entry, index, count));
    if (_optsOpen === entry.id) card.appendChild(_optsForm(entry));
    _wireDrag(card);
  }
  if (entry.hidden) {
    body.appendChild(el('div', 'home-card-note', 'Hidden. Show it to load.'));
  } else {
    _fill(entry.id, card);
  }
  return card;
}

function _tools(entry, index, count) {
  const tools = el('div', 'home-card-tools');
  const label = _spec(entry.id).label;
  const grip = el('span', 'home-card-grip');
  grip.innerHTML = _svg(UI_ICONS.grip, 13);
  grip.title = 'Drag to move';
  tools.appendChild(grip);
  const up = btn('', 'home-tool', _stopped(() => _move(entry.id, -1)), { title: `Move ${label} earlier`, icon: UI_ICONS.up, iconSize: 13 });
  up.disabled = index === 0;
  up.dataset.tool = 'move';
  up.dataset.focus = `${entry.id}:up`;
  tools.appendChild(up);
  const down = btn('', 'home-tool', _stopped(() => _move(entry.id, 1)), { title: `Move ${label} later`, icon: UI_ICONS.down, iconSize: 13 });
  down.disabled = index >= count - 1;
  down.dataset.tool = 'move';
  down.dataset.focus = `${entry.id}:down`;
  tools.appendChild(down);
  const large = entry.size === 'large';
  const size = btn('', 'home-tool', _stopped(() => {
    const live = _entry(entry.id);
    if (!live) return;
    live.size = large ? 'small' : 'large';
    _scheduleSave();
    _render();
  }), { title: large ? `Make ${label} small` : `Make ${label} large`, icon: large ? UI_ICONS.shrink : UI_ICONS.grow, iconSize: 13 });
  size.dataset.tool = 'size';
  size.dataset.focus = `${entry.id}:size`;
  tools.appendChild(size);
  if (Object.keys(_spec(entry.id).opts || {}).length) {
    const gear = btn('', 'home-tool', _stopped(() => {
      _optsOpen = _optsOpen === entry.id ? null : entry.id;
      _render();
    }), { title: `${label} options`, icon: UI_ICONS.gear, iconSize: 13 });
    gear.dataset.tool = 'options';
    gear.dataset.focus = `${entry.id}:options`;
    gear.setAttribute('aria-expanded', String(_optsOpen === entry.id));
    tools.appendChild(gear);
  }
  tools.appendChild(el('span', 'grow'));
  const vis = btn('', 'home-tool', _stopped(() => {
    const live = _entry(entry.id);
    if (!live) return;
    live.hidden = !entry.hidden;
    _scheduleSave();
    _render();
  }), { title: entry.hidden ? `Show ${label}` : `Hide ${label}`, icon: entry.hidden ? UI_ICONS.eye : UI_ICONS.eyeOff, iconSize: 13 });
  vis.dataset.tool = 'visibility';
  vis.dataset.focus = `${entry.id}:visibility`;
  tools.appendChild(vis);
  return tools;
}

function _optsForm(entry) {
  const form = el('form', 'home-card-opts');
  form.addEventListener('submit', (e) => e.preventDefault());
  const specs = _spec(entry.id).opts || {};
  for (const [name, spec] of Object.entries(specs)) {
    const row = el('label', 'home-opt');
    row.appendChild(el('span', 'home-opt-label', OPT_LABELS[name] || name));
    let input;
    if (name === 'filter') {
      input = el('select', 'home-opt-input');
      const pick = (filters) => {
        input.replaceChildren(el('option', null, filters.length ? 'Pick a filter' : 'No saved filters yet'));
        input.firstChild.value = '';
        for (const f of filters) { const o = el('option', null, f.name); o.value = f.id; input.appendChild(o); }
        input.value = entry.opts.filter || '';
        if (input.value !== (entry.opts.filter || '')) input.value = '';
      };
      pick([]);
      todosApi.filters().then(pick).catch(() => {});
    } else if (spec.kind === 'choice') {
      input = el('select', 'home-opt-input');
      for (const choice of spec.choices) {
        const o = el('option', null, (CHOICE_LABELS[name] || {})[choice] || choice);
        o.value = choice;
        input.appendChild(o);
      }
      input.value = entry.opts[name];
    } else if (spec.kind === 'int') {
      input = el('input', 'home-opt-input');
      input.type = 'number';
      input.min = String(spec.min);
      input.max = String(spec.max);
      input.step = '1';
      input.value = String(entry.opts[name]);
    } else {
      input = el('input', 'home-opt-input');
      input.type = 'text';
      input.maxLength = spec.max_chars || 100;
      input.placeholder = name === 'city' ? 'e.g. London' : '';
      input.value = entry.opts[name] || '';
      input.autocomplete = 'off';
    }
    input.name = name;
    input.addEventListener('change', () => _setOpt(entry, name, spec, input));
    if (spec.kind === 'text' && name !== 'filter') input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); input.blur(); } });
    row.appendChild(input);
    form.appendChild(row);
  }
  if (entry.id === 'weather') {
    form.appendChild(el('div', 'home-opt-note', 'The city goes to Open-Meteo (an outside service) for the forecast. Empty = no lookup.'));
  }
  return form;
}

async function _setOpt(drawn, name, spec, input) {
  const entry = _entry(drawn.id);
  if (!entry) return;
  let value = input.value;
  if (spec.kind === 'int') {
    value = Math.round(Number(value));
    if (!Number.isFinite(value)) value = spec.default;
    value = clamp(value, spec.min, spec.max);
    input.value = String(value);
  } else if (spec.kind === 'text') {
    value = String(value || '').replace(/\s+/g, ' ').trim().slice(0, spec.max_chars || 100);
    if (name !== 'filter') input.value = value;
  }
  if (entry.opts[name] === value) return;
  entry.opts[name] = value;
  _rev += 1;
  _cache.delete(entry.id);
  const ok = await _saveNow();
  if (!ok) return;
  const card = _host()?.querySelector(`.home-card[data-widget="${entry.id}"]`);
  if (card) _fill(entry.id, card);
}

function _setEditing(on) {
  _editing = !!on;
  if (!_editing) _optsOpen = null;
  _render();
}

function _move(id, delta) {
  const order = _order();
  const from = order.indexOf(id);
  const to = from + delta;
  if (from < 0 || to < 0 || to >= order.length) return;
  order.splice(to, 0, order.splice(from, 1)[0]);
  _applyOrder(order);
}

function _applyOrder(order) {
  if (isPhone()) {
    _layout.phone = order;
  } else {
    const byId = new Map(_layout.widgets.map(w => [w.id, w]));
    _layout.widgets = order.map(id => byId.get(id)).filter(Boolean);
  }
  _scheduleSave();
  _render();
}

function _wireDrag(card) {
  card.draggable = true;
  card.addEventListener('dragstart', (e) => {
    if (e.target.closest?.('input, select, button, .home-card-opts')) { e.preventDefault(); return; }
    _dragId = card.dataset.widget;
    card.classList.add('home-card-dragging');
    try { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', _dragId); } catch (_) {}
  });
  card.addEventListener('dragend', () => {
    _dragId = null;
    card.classList.remove('home-card-dragging');
    _host()?.querySelectorAll('.home-card-drop-before, .home-card-drop-after')
      .forEach(c => c.classList.remove('home-card-drop-before', 'home-card-drop-after'));
  });
  card.addEventListener('dragover', (e) => {
    if (!_dragId || _dragId === card.dataset.widget) return;
    e.preventDefault();
    const after = _dropAfter(card, e);
    card.classList.toggle('home-card-drop-after', after);
    card.classList.toggle('home-card-drop-before', !after);
  });
  card.addEventListener('dragleave', () => card.classList.remove('home-card-drop-before', 'home-card-drop-after'));
  card.addEventListener('drop', (e) => {
    if (!_dragId || _dragId === card.dataset.widget) return;
    e.preventDefault();
    const after = _dropAfter(card, e);
    const order = _order().filter(id => id !== _dragId);
    const at = order.indexOf(card.dataset.widget) + (after ? 1 : 0);
    order.splice(at, 0, _dragId);
    _dragId = null;
    _applyOrder(order);
  });
}

function _dropAfter(card, e) {
  const r = card.getBoundingClientRect();
  return isPhone() || r.width < 1 ? e.clientY > r.top + r.height / 2 : e.clientX > r.left + r.width / 2;
}

async function _reset() {
  const before = JSON.parse(JSON.stringify(_layout));
  _layout = _defaultLayout();
  _optsOpen = null;
  _cache.clear();
  _render();
  if (!(await _saveNow(null))) return;
  try {
    uiModule.undoToastFor('Dashboard reset', async () => { _layout = _fit(before); _cache.clear(); _render(); await _saveNow(); _render(); });
  } catch (_) {}
}

// ── widget data ─────────────────────────────────────────────────

const LOADERS = {
  needs_you: null,
  today: (o) => _get(`/api/home/today?days=${o.days}&limit=${o.rows}`),
  coming_up: (o) => loadUpcoming(o.days),
  task_filter: (o) => (o.filter ? _get(`/api/home/task-filter?limit=${o.rows}`) : Promise.resolve({ configured: false })),
  running: () => _get('/api/status'),
  projects: (o) => _get(`/api/home/projects?limit=${o.rows}`),
  capture: null,
  knowledge_new: async () => {
    const { counts } = await seenApi.counts();
    return { lists: KNOWLEDGE_LISTS.map(l => ({ list: l.list, count: Number(counts?.[l.list]) || 0 })) };
  },
  automations: (o) => _get(`/api/home/automations?limit=${o.rows}`),
  recent_chats: (o) => _get(`/api/home/recent-chats?limit=${o.rows}&detail=${o.detail === 'counts' ? 'counts' : 'rows'}`),
  weather: () => _get('/api/home/weather'),
  model_hosts: async () => {
    const data = await _get('/api/model-hosts/status?wait=false');
    const unknown = Object.values(data?.hosts || {}).some(h => h.state === 'unknown');
    return unknown ? _get('/api/model-hosts/status?wait=true').catch(() => data) : data;
  },
  mail: async (o) => {
    const state = await _get('/api/email/unread-state?folder=INBOX');
    if (state && state.configured === false) return { configured: false };
    const [urgency, list] = await Promise.all([
      _get('/api/email/urgency-state').catch(() => null),
      o.detail === 'rows'
        ? _get(`/api/email/list?folder=INBOX&filter=unread&limit=${o.rows}&cached_only=1`).catch(() => null)
        : Promise.resolve(null),
    ]);
    return { configured: true, unread: Number(state?.unread_count) || 0, urgent: Number(urgency?.total_urgent) || 0,
      emails: Array.isArray(list?.emails) ? list.emails : (o.detail === 'rows' ? null : []) };
  },
};

const RENDERERS = {};
const _drawn = new WeakSet();

function _key(id) { return JSON.stringify(_opts(id)); }

/** Fill card from fresh cache, else fetch (active only). */
function _fill(id, card, { force = false } = {}) {
  const body = card.querySelector('.home-card-body');
  if (id === 'needs_you') { _renderNeedsYou(card); return; }
  if (id === 'capture') { _renderCapture(card); return; }
  const hit = _cache.get(id);
  const key = _key(id);
  if (hit && hit.key === key && !force) {
    _draw(id, card, hit);
    if (Date.now() - hit.at < STALE_MS) return;
  } else if (!_drawn.has(card)) {
    renderLoading(body, 'Loading…');
  }
  if (!_active()) return;
  _fetch(id, key).then(() => {
    const live = _host()?.querySelector(`.home-card[data-widget="${id}"]`);
    const now = _cache.get(id);
    if (live && now && now.key === _key(id)) _draw(id, live, now);
  });
}

function _fetch(id, key) {
  if (_inflight.has(id)) return _inflight.get(id);
  const loader = LOADERS[id];
  if (!loader) return Promise.resolve();
  const opts = _opts(id);
  const p = (async () => {
    try {
      const data = await loader(opts);
      _cache.set(id, { key, at: Date.now(), data, error: null });
    } catch (error) {
      _cache.set(id, { key, at: Date.now(), data: null, error });
    } finally {
      _inflight.delete(id);
    }
  })();
  _inflight.set(id, p);
  return p;
}

function _draw(id, card, hit) {
  const body = card.querySelector('.home-card-body');
  const count = card.querySelector('.home-card-count');
  count.textContent = '';
  card.classList.remove('home-card-skip');
  if (hit.error) {
    body.replaceChildren(errorState({ text: `Couldn't load ${_spec(id).label.toLowerCase()}.`, error: hit.error,
      onRetry: () => { _cache.delete(id); _fill(id, card, { force: true }); } }));
    return;
  }
  const fresh = body.cloneNode(false);
  RENDERERS[id]?.(card, fresh, count, hit.data || {}, _opts(id));
  if (!_drawn.has(card) || fresh.innerHTML !== body.innerHTML) {
    const kids = [...fresh.childNodes];
    if (kids.some(k => k.dataset?.key)) patchKeyed(body, kids, { key: k => k.dataset?.key || null });
    else body.replaceChildren(...kids);
  }
  _drawn.add(card);
}

function _row({ title, meta = '', onOpen = null, check = null, warn = false, cls = '', lead = '' }) {
  const row = el('div', `home-row ${cls}`.trim());
  if (warn) row.classList.add('home-row-warn');
  if (lead) {
    const mark = el('span', 'home-row-lead');
    mark.innerHTML = _svg(lead, 13);
    row.appendChild(mark);
  }
  if (check) {
    const b = btn('', 'home-row-check', _stopped(() => check.onClick(row, b)), { title: check.label, icon: UI_ICONS.circle, iconSize: 13 });
    row.appendChild(b);
  }
  const main = onOpen ? el('button', 'home-row-main') : el('span', 'home-row-main');
  if (onOpen) { main.type = 'button'; main.addEventListener('click', onOpen); }
  main.appendChild(el('span', 'home-row-title', title || 'Untitled'));
  if (meta) main.appendChild(el('span', 'home-row-meta', meta));
  row.appendChild(main);
  return row;
}

function _stat(body, items) {
  const box = el('div', 'home-stats');
  for (const { value, label, warn } of items) {
    const s = el('div', 'home-stat');
    if (warn) s.classList.add('home-stat-warn');
    s.appendChild(el('span', 'home-stat-value', value));
    s.appendChild(el('span', 'home-stat-label', label));
    box.appendChild(s);
  }
  body.appendChild(box);
}

function _empty(body, text) {
  body.appendChild(emptyState({ text, compact: true, className: 'home-card-empty' }));
}

function _dayLabel(day) {
  if (!day) return '';
  const today = new Date();
  const iso = localDay;
  if (day === iso(today)) return 'Today';
  const t = new Date(today); t.setDate(t.getDate() + 1);
  if (day === iso(t)) return 'Tomorrow';
  const y = new Date(today); y.setDate(y.getDate() - 1);
  if (day === iso(y)) return 'Yesterday';
  const d = new Date(`${day}T12:00:00`);
  if (Number.isNaN(d.getTime())) return day;
  return fmtDate(d, { weekday: 'short' });
}

function _time(iso) {
  if (!iso || String(iso).length <= 10) return '';
  return fmtTime(iso);
}

// Timed span "start–end"; due alone otherwise.
function _span(start, due) {
  const a = _time(start), b = _time(due);
  return a && b && a !== b ? `${a}–${b}` : (a || b);
}

function _ago(iso) {
  return relTime(iso, Date.now(), { maxDays: 7, absolute: fmtDate });
}

function _openTodo(id) {
  window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: { id: String(id) } }));
}

function _completeCheck(item, label) {
  return {
    label: `Complete ${label}`,
    onClick: async (row, btn) => {
      btn.disabled = true;
      try {
        await todosApi.completeItem(item.id, true);
      } catch (e) {
        btn.disabled = false;
        try { uiModule.showError?.(errorText(e, 'The task was not completed.')); } catch (_) {}
        return;
      }
      btn.innerHTML = _svg(UI_ICONS.check, 13);
      row.classList.add('home-row-done');
      _cache.delete('today'); _cache.delete('task_filter');
      try {
        uiModule.undoToastFor(`Completed "${item.title || 'task'}"`, async () => {
            try { await todosApi.completeItem(item.id, false); } catch (e) {
              try { uiModule.showError?.(errorText(e, 'The task was not reopened.')); } catch (_) {}
            }
            _refreshWidgets(['today', 'task_filter']);
          });
      } catch (_) {}
      setTimeout(() => _refreshWidgets(['today', 'task_filter']), 600);
    },
  };
}

function _openEvent(it) {
  return async () => {
    try { (await import('./lazyModules.js').then(L => L.loaded('calendar'))).openCalendarTo(it.uid || it.id); } catch (e) { console.warn(e); }
  };
}

function _groupHead(body, label, n) {
  const head = el('div', 'home-group-head');
  head.appendChild(el('span', null, label));
  if (n) head.appendChild(el('span', 'home-group-count', n));
  body.appendChild(head);
}

function _todayRow(it) {
  if (it.kind === 'event') {
    const when = it.all_day ? 'All day' : _span(it.start, it.end);
    return _row({ title: it.title, meta: [when, it.location || it.calendar || ''].filter(Boolean).join(' · '),
      cls: 'home-row-event', lead: 'calendar-days', onOpen: _openEvent(it) });
  }
  const when = it.overdue ? _dayLabel(it.day) : (it.all_day === false ? _span(it.start, it.due || it.end) : '');
  return _row({ title: it.title, meta: [when, it.list].filter(Boolean).join(' · '), warn: !!it.overdue,
    onOpen: () => _openTodo(it.id), check: _completeCheck(it, it.title || 'task') });
}

function _todayFoot(body) {
  const foot = el('div', 'home-card-foot');
  const tasks = el('button', 'home-dash-btn', 'Open Tasks');
  tasks.type = 'button';
  tasks.addEventListener('click', _stopped(() => openWindow('tasks')));
  const daily = el('button', 'home-dash-btn', "Today's note");
  daily.type = 'button';
  daily.addEventListener('click', _stopped(async () => {
    try { await window.libraryModule?.openDaily?.(); } catch (e) {
      try { uiModule.showError?.(errorText(e, "Today's note did not open.")); } catch (_) {}
    }
  }));
  foot.append(tasks, daily);
  body.appendChild(foot);
}

RENDERERS.today = (card, body, count, data, o) => {
  const n = Number(data.count) || 0;
  const overdue = Number(data.overdue) || 0;
  count.textContent = String(n);
  body.textContent = '';
  if (o.detail === 'counts') {
    _stat(body, [{ value: Number(data.due) || 0, label: 'due today' },
      { value: overdue, label: 'overdue', warn: overdue > 0 },
      { value: Number(data.events) || 0, label: Number(data.events) === 1 ? 'event' : 'events' }]);
    _todayFoot(body);
    return;
  }
  const items = Array.isArray(data.items) ? data.items : [];
  if (!items.length) {
    _empty(body, (Number(data.days) || 1) > 1 ? `Nothing in the next ${data.days} days.` : 'Nothing due or on the calendar today.');
    _todayFoot(body);
    return;
  }
  const late = items.filter(it => it.overdue);
  if (late.length) {
    _groupHead(body, 'Overdue', overdue);
    for (const it of late) body.appendChild(_todayRow(it));
  }
  let day = null;
  for (const it of items.filter(i => !i.overdue)) {
    const d = it.day || data.day || '';
    if (d !== day) { day = d; _groupHead(body, _dayLabel(d)); }
    body.appendChild(_todayRow(it));
  }
  if (n > items.length) body.appendChild(el('div', 'home-more', `and ${n - items.length} more`));
  _todayFoot(body);
};

function _comingFoot(body) {
  const foot = el('div', 'home-card-foot');
  const all = el('button', 'home-dash-btn home-coming-all', 'Show all');
  all.type = 'button';
  all.addEventListener('click', _stopped(() => window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: { view: 'coming_up' } }))));
  foot.appendChild(all);
  body.appendChild(foot);
}

RENDERERS.coming_up = (card, body, count, data, o) => {
  const items = comingOrder(data.entries);
  const late = items.filter(e => e.overdue);
  count.textContent = String(items.length);
  body.textContent = '';
  if (o.detail === 'counts') {
    _stat(body, [{ value: late.length, label: 'overdue', warn: late.length > 0 },
      { value: items.filter(e => !e.overdue && e.kind === 'deadline').length, label: 'deadlines' },
      { value: items.filter(e => !e.overdue && e.kind === 'goal').length, label: 'goals' }]);
    _comingFoot(body);
    return;
  }
  if (!items.length) {
    _empty(body, `No goals or deadlines in the next ${Number(data.days) || o.days} days.`);
    _comingFoot(body);
    return;
  }
  const shown = items.slice(0, o.rows);
  const rows = (list) => list.forEach((e) => {
    const row = _row({ title: entryTitle(e), meta: entryMeta(e), warn: !!e.overdue, cls: 'home-row-coming',
      lead: e.kind === 'goal' ? 'target' : 'flag', onOpen: _stopped(() => openSubject(e)) });
    body.appendChild(row);
  });
  const shownLate = shown.filter(e => e.overdue);
  if (shownLate.length) { _groupHead(body, 'Overdue', late.length); rows(shownLate); }
  const next = shown.filter(e => !e.overdue);
  if (next.length) { if (shownLate.length) _groupHead(body, 'Next'); rows(next); }
  if (items.length > shown.length) body.appendChild(el('div', 'home-more', `and ${items.length - shown.length} more`));
  _comingFoot(body);
};

function _filterFoot(body, id) {
  const foot = el('div', 'home-card-foot');
  const open = el('button', 'home-dash-btn', 'Open filter');
  open.type = 'button';
  open.addEventListener('click', _stopped(() => window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: { filter: id } }))));
  foot.appendChild(open);
  body.appendChild(foot);
}

function _pickFilter() {
  _editing = true; _optsOpen = 'task_filter'; _render();
  setTimeout(() => _host()?.querySelector('.home-card[data-widget="task_filter"] select[name="filter"]')?.focus(), 0);
}

RENDERERS.task_filter = (card, body, count, data, o) => {
  const title = card.querySelector('.home-card-title');
  if (title) title.textContent = data.name || _spec('task_filter').label;
  body.textContent = '';
  if (!data.configured || data.missing) {
    body.appendChild(emptyState({ text: data.missing ? 'That filter was deleted.' : 'No filter picked.', compact: true,
      className: 'home-card-empty', action: { label: 'Pick a filter', onClick: _pickFilter } }));
    return;
  }
  const n = Number(data.count) || 0;
  const late = Number(data.overdue) || 0;
  count.textContent = String(n);
  if (o.detail === 'counts') {
    _stat(body, [{ value: n, label: n === 1 ? 'task' : 'tasks' }, { value: late, label: 'overdue', warn: late > 0 }]);
    _filterFoot(body, data.id);
    return;
  }
  const items = Array.isArray(data.items) ? data.items : [];
  if (!items.length) {
    _empty(body, 'No tasks match this filter.');
    _filterFoot(body, data.id);
    return;
  }
  for (const it of items) {
    const when = it.day ? (it.all_day === false ? `${_dayLabel(it.day)} ${_time(it.start || it.due)}`.trim() : _dayLabel(it.day)) : '';
    const row = _row({ title: it.title, meta: [when, it.list].filter(Boolean).join(' · '), warn: !!it.overdue,
      onOpen: () => _openTodo(it.id), check: it.status === 'open' ? _completeCheck(it, it.title || 'task') : null });
    row.dataset.key = it.id;
    body.appendChild(row);
  }
  if (n > items.length) body.appendChild(el('div', 'home-more', `and ${n - items.length} more`));
  _filterFoot(body, data.id);
};

/** Tasks filter menu "Show on Home": the Saved filter card on, showing filter `id`. */
export async function showTaskFilter(id) {
  try { await _loadConfig(); } catch (e) {
    try { uiModule.showError?.(errorText(e, 'The dashboard did not load.')); } catch (_) {}
    return false;
  }
  const entry = _entry('task_filter');
  if (!entry) return false;
  entry.hidden = false;
  entry.opts = { ...entry.opts, filter: String(id || '') };
  _rev += 1;
  _cache.delete('task_filter');
  const ok = await _saveNow();
  if (ok && _active()) _render();
  return ok;
}

function _pausedRow(c) {
  const why = [c.head, c.reason].filter(Boolean).join(' · ');
  const row = _row({ title: c.title || 'Chat', meta: why, cls: 'home-row-paused', onOpen: () => followStatus(c.href) });
  row.dataset.key = `paused:${c.session_id}`;
  row.querySelector('.home-row-meta').title = why;
  const go = btn(c.action.label, 'home-dash-btn', _stopped(async () => {
    go.disabled = true;
    try {
      await apiJson(c.action.url, { method: 'POST', body: {}, fallback: 'Not continued' });
      uiModule.showToast?.(`Going on: ${c.title || 'the chat'}`);
      _refreshWidgets(['running']);
    } catch (e) {
      go.disabled = false;
      uiModule.showError?.(errorText(e, 'Not continued.'));
    }
  }));
  go.setAttribute('aria-label', `${c.action.label}: ${c.title || 'chat'}`);
  row.appendChild(go);
  return row;
}

const AT_WORK = ['running', 'preparing', 'waiting_you'];

RENDERERS.running = (card, body, count, data, o) => {
  const paused = Array.isArray(data.paused_chats) ? data.paused_chats : [];
  const held = new Set(paused.map(c => c.session_id));
  const recs = mergeStatus((Array.isArray(data.records) ? data.records : []).filter(r => !held.has(r.session_id) || AT_WORK.includes(r.state)));
  const n = recs.filter(r => Chip.isLive(r.state) && r.state !== 'paused').length;
  const waiting = recs.filter(r => r.state === 'waiting_you').length;
  count.textContent = String(n);
  body.querySelectorAll('.status-elapsed').forEach(x => x.remove());
  body.textContent = '';
  if (o.detail === 'counts') {
    _stat(body, [{ value: n, label: 'running' }, { value: waiting, label: 'waiting for you', warn: waiting > 0 },
      { value: paused.length, label: 'paused' }]);
    return;
  }
  if (!recs.length && !paused.length) { _empty(body, 'Nothing is running.'); return; }
  const shown = recs.slice(0, o.rows);
  for (const r of shown) {
    const row = _row({ title: r.title || r.label || 'Work', warn: r.state === 'waiting_you', cls: 'home-row-status',
      onOpen: r.href ? () => followStatus(r.href) : null });
    const chip = el('span', 'home-row-meta');
    chip.innerHTML = Chip.chipHtml(r, { action: false, progress: false, compact: true });
    row.querySelector('.home-row-main').appendChild(chip);
    body.appendChild(row);
  }
  Chip.mount(body);
  if (recs.length > shown.length) body.appendChild(el('div', 'home-more', `and ${recs.length - shown.length} more`));
  for (const c of paused.slice(0, o.rows)) body.appendChild(_pausedRow(c));
  if (paused.length > o.rows) body.appendChild(el('div', 'home-more', `and ${paused.length - o.rows} more paused`));
};

RENDERERS.projects = (card, body, count, data, o) => {
  const n = Number(data.count) || 0;
  const items = Array.isArray(data.items) ? data.items : [];
  count.textContent = String(n);
  body.textContent = '';
  if (o.detail === 'counts') {
    const waiting = Number(data.waiting) || 0;
    _stat(body, [{ value: n, label: 'active' }, { value: Number(data.running) || 0, label: 'running' },
      { value: waiting, label: 'waiting for you', warn: waiting > 0 }]);
    return;
  }
  if (!items.length) { _empty(body, 'No active projects.'); return; }
  for (const p of items) {
    const chats = Number(p.chats) || 0;
    const row = _row({ title: p.name || 'Project', meta: [`${chats} ${chats === 1 ? 'chat' : 'chats'}`, _ago(p.last_activity)].filter(Boolean).join(' · '),
      warn: p.goal?.state === 'waiting_you', onOpen: () => followStatus(`#open=projects&id=${encodeURIComponent(p.id)}`) });
    if (p.goal?.state) {
      const chip = el('span', 'home-row-meta');
      chip.innerHTML = Chip.badgeHtml(p.goal);
      row.querySelector('.home-row-main').appendChild(chip);
    }
    body.appendChild(row);
  }
  Chip.mount(body);
  if (n > items.length) body.appendChild(el('div', 'home-more', `and ${n - items.length} more`));
};

const KNOWLEDGE_OPEN = {
  wiki: () => window.libraryModule?.openWiki?.(),
  documents: () => openWindow('documents'),
  memory: () => openWindow('memory'),
  entities: () => openWindow('entities'),
  skills: () => openWindow('skills'),
};
const KNOWLEDGE_LISTS = SEEN_KNOWLEDGE.map(l => ({ ...l, open: KNOWLEDGE_OPEN[l.list] }));

function _openNew(l) {
  try { l.open(); } catch (e) { console.warn(e); return; }
  try { window.dispatchEvent(new CustomEvent('outis:list-filter', { detail: { list: l.list, filter: 'new' } })); } catch (_) {}
}

RENDERERS.knowledge_new = (card, body, count, data, o) => {
  const lists = (Array.isArray(data.lists) ? data.lists : []).filter(l => l.count > 0);
  const total = lists.reduce((n, l) => n + l.count, 0);
  count.textContent = String(total);
  body.textContent = '';
  if (o.detail === 'counts') { _stat(body, [{ value: total, label: 'new in knowledge' }]); return; }
  if (!lists.length) { _empty(body, 'Nothing new since you last looked.'); return; }
  for (const got of lists) {
    const l = KNOWLEDGE_LISTS.find(k => k.list === got.list);
    if (!l) continue;
    const row = _row({ title: `${got.count} new ${l.noun[got.count === 1 ? 0 : 1]}`, onOpen: () => _openNew(l) });
    row.dataset.list = l.list;
    body.appendChild(row);
  }
};

function _renderCapture(card) {
  const body = card.querySelector('.home-card-body');
  if (body.querySelector('.home-capture')) return;
  body.textContent = '';
  const form = el('form', 'home-capture');
  const input = el('textarea', 'home-opt-input home-capture-input');
  input.rows = 2;
  input.placeholder = 'Write it down…';
  input.setAttribute('aria-label', 'Quick add text');
  input.dataset.focus = 'capture:text';
  const row = el('div', 'home-card-foot');
  const add = (kind, label) => {
    const b = el('button', 'home-dash-btn', label);
    b.type = 'button';
    b.dataset.focus = `capture:${kind}`;
    b.addEventListener('click', _stopped(() => _capture(kind, input, row)));
    row.appendChild(b);
  };
  add('note', 'Note');
  add('task', 'Task');
  form.addEventListener('submit', (e) => e.preventDefault());
  form.append(input, row);
  body.appendChild(form);
}

async function _capture(kind, input, row) {
  const text = input.value.trim();
  if (!text) { input.focus(); return; }
  row.querySelectorAll('button').forEach(b => { b.disabled = true; });
  let out;
  try {
    out = await quickAdd(kind, text);
  } catch (e) {
    try { uiModule.showError?.(errorText(e, `The ${kind} was not added.`)); } catch (_) {}
    return;
  } finally {
    row.querySelectorAll('button').forEach(b => { b.disabled = false; });
  }
  input.value = '';
  const id = out?.id;
  const noun = kind === 'task' ? 'task' : 'note';
  const where = kind === 'task' ? '' : ' to the wiki Inbox';
  const title = out?.title || text.slice(0, 40);
  const open = () => (kind === 'task' ? _openTodo(id) : out.open());
  const form = row.closest('.home-capture');
  form?.querySelector('.home-capture-done')?.remove();
  const line = el('div', 'home-card-note home-capture-done');
  line.setAttribute('role', 'status');
  line.appendChild(el('span', null, `Added ${noun} "${title}"${where}.`));
  if (id) {
    const o = el('button', 'home-dash-btn', 'Open');
    o.type = 'button';
    o.dataset.focus = 'capture:open';
    o.addEventListener('click', _stopped(open));
    line.appendChild(o);
  }
  form?.appendChild(line);
  const undo = async () => {
    try {
      if (kind === 'task') await todosApi.deleteItem(id);
      else await apiJson(`/api/vault/page?id=${encodeURIComponent(id)}`, { method: 'DELETE' });
      if (line.isConnected) line.remove();
    } catch (e) { try { uiModule.showError?.(errorText(e, `The ${noun} was not removed.`)); } catch (_) {} }
    if (kind === 'task') _refreshWidgets(['today']);
  };
  try { uiModule.undoToastFor(`Added ${noun} "${title}"${where}`, id ? undo : null); } catch (_) {}
  if (kind === 'task') setTimeout(() => _refreshWidgets(['today']), 600);
}

RENDERERS.mail = (card, body, count, data, o) => {
  body.textContent = '';
  if (data.configured === false) {
    card.classList.add('home-card-skip');
    _empty(body, 'No mail account is set up.');
    return;
  }
  count.textContent = String(data.unread);
  if (o.detail === 'counts' || !Array.isArray(data.emails)) {
    _stat(body, [{ value: data.unread, label: 'unread' }, { value: data.urgent, label: 'urgent', warn: data.urgent > 0 }]);
    if (o.detail === 'rows' && !Array.isArray(data.emails)) body.appendChild(el('div', 'home-card-note', 'Rows show once the inbox has been opened.'));
    return;
  }
  if (!data.emails.length) { _empty(body, data.unread ? 'Unread mail is not indexed yet.' : 'No unread mail.'); return; }
  for (const em of data.emails) {
    body.appendChild(_row({ title: em.subject || '(no subject)', meta: [em.from_name || em.from_address, _ago(em.date)].filter(Boolean).join(' · '),
      onOpen: async () => {
        try { (await import('./lazyModules.js').then(L => L.loaded('email'))).openEmailLibrary({ folder: 'INBOX', uid: String(em.uid) }); } catch (e) { console.warn(e); }
      } }));
  }
  if (data.urgent) body.appendChild(el('div', 'home-more home-more-warn', `${data.urgent} urgent`));
  if (data.unread > data.emails.length) body.appendChild(el('div', 'home-more', `${data.unread} unread in all`));
};

RENDERERS.automations = (card, body, count, data, o) => {
  const n = Number(data.count) || 0;
  const unread = Number(data.unread) || 0;
  const items = Array.isArray(data.items) ? data.items : [];
  count.textContent = String(n);
  body.textContent = '';
  if (o.detail === 'counts') {
    _stat(body, [{ value: n, label: n === 1 ? 'automation ran' : 'automations ran' },
      { value: unread, label: 'unread' },
      { value: items.filter(i => i.bad).length, label: 'failed', warn: items.some(i => i.bad) }]);
    return;
  }
  if (!items.length) { _empty(body, 'No automation ran today.'); return; }
  const today = data.day || '';
  for (const it of items) {
    const day = String(it.finished_at || '').slice(0, 10);
    const when = _time(it.finished_at);
    const headline = it.message && it.summary;
    const meta = [headline ? it.name : '', it.status_label, day && today && day < today ? `${_dayLabel(day)} ${when}`.trim() : when,
      headline ? '' : it.summary].filter(Boolean).join(' · ');
    const row = _row({ title: headline ? it.summary : it.name, meta, warn: !!it.bad, cls: it.unread ? 'home-row-unread' : '',
      onOpen: async () => {
        row.classList.remove('home-row-unread');
        if (it.unread) apiJson('/api/seen/activity', { body: { ids: [`run:${it.run_id}`] } }).catch(e => console.warn('activity seen', e));
        try { await needsYouOpen({ kind: 'automation_run', automation_id: it.automation_id, run_id: it.run_id }); } catch (e) { console.warn(e); }
        setTimeout(() => _refreshWidgets(['automations']), 600);
      } });
    if (it.summary) row.title = it.summary;
    if (it.unread) row.querySelector('.home-row-title')?.setAttribute('aria-label', `${it.name || 'Automation'}, unread`);
    body.appendChild(row);
  }
  if (n > items.length) body.appendChild(el('div', 'home-more', `and ${n - items.length} more`));
};

RENDERERS.recent_chats = (card, body, count, data, o) => {
  body.textContent = '';
  if (o.detail === 'counts') {
    const today = Number(data.today) || 0;
    _stat(body, [{ value: today, label: 'active today' }, { value: Number(data.week) || 0, label: 'this week' }]);
    return;
  }
  const chats = Array.isArray(data.chats) ? data.chats : [];
  if (!chats.length) { _empty(body, 'No chats yet.'); return; }
  for (const c of chats) {
    const row = _row({ title: c.name || 'Chat', meta: _ago(c.last_message_at),
      onOpen: async () => {
        try { (await import('../../chat/sessions.js')).selectSession(c.id); } catch (e) { console.warn(e); }
      } });
    row.dataset.key = c.id;
    body.appendChild(row);
  }
};

RENDERERS.model_hosts = (card, body, count, data) => {
  body.textContent = '';
  const hosts = Object.values(data.hosts || {});
  if (!hosts.length) { _empty(body, 'No model hosts are set up.'); return; }
  const problems = hosts.filter(h => h.problem || ['down', 'error', 'waking'].includes(h.state) || h.full);
  const answering = hosts.filter(h => h.state && !['down', 'error', 'waking', 'unknown'].includes(h.state)).length;
  count.textContent = String(answering);
  count.title = `${answering} of ${hosts.length} ${hosts.length === 1 ? 'host' : 'hosts'} up (answering, busy included)`;
  if (!problems.length) {
    const unchecked = hosts.length - answering;
    const stats = [{ value: answering, label: answering === 1 ? 'host answering' : 'hosts answering' }];
    if (unchecked) stats.push({ value: unchecked, label: 'not checked yet' });
    _stat(body, stats);
    return;
  }
  for (const h of problems) {
    const text = (h.problem && h.problem.text) || `${h.name || 'Host'}: ${h.state}`;
    const row = _row({ title: h.name || 'Host', meta: text, warn: h.state === 'down' || h.state === 'error',
      onOpen: () => {
        if (window._isAdmin) { try { window.adminModule?.open?.('hosts'); } catch (_) {} return; }
        _toggleHostDetail(row, h, text);
      } });
    body.appendChild(row);
  }
};

const HOST_STATE_LABEL = { ok: 'Answering', down: 'Down', error: 'Error', waking: 'Waking up', unknown: 'Not checked yet' };

function _toggleHostDetail(row, h, text) {
  const main = row.querySelector('.home-row-main');
  const open = row.nextElementSibling?.classList.contains('home-host-detail');
  if (open) { row.nextElementSibling.remove(); main?.setAttribute('aria-expanded', 'false'); return; }
  const box = el('div', 'home-card-note home-host-detail');
  box.setAttribute('role', 'status');
  const lines = [
    `State: ${HOST_STATE_LABEL[h.state] || h.state || 'unknown'}${h.full ? ' (all slots busy)' : ''}${h.stale ? ', last check is old' : ''}`,
    text,
  ];
  if (Number.isFinite(h.latency_ms)) lines.push(`Answer time: ${Math.round(h.latency_ms)} ms`);
  if (Array.isArray(h.loaded) && h.loaded.length) lines.push(`Loaded: ${h.loaded.slice(0, 4).join(', ')}${h.loaded.length > 4 ? ` +${h.loaded.length - 4}` : ''}`);
  lines.push('An admin manages model hosts; pick another model meanwhile.');
  for (const t of lines) box.appendChild(el('div', '', t));
  row.after(box);
  main?.setAttribute('aria-expanded', 'true');
}

RENDERERS.weather = (card, body, count, data) => {
  body.textContent = '';
  if (!data.configured) {
    body.appendChild(emptyState({ text: 'Pick a city to see the forecast.', compact: true, className: 'home-card-empty',
      action: { label: 'Set city', onClick: () => { _editing = true; _optsOpen = 'weather'; _render();
        setTimeout(() => _host()?.querySelector('.home-card[data-widget="weather"] input[name="city"]')?.focus(), 0); } } }));
    return;
  }
  if (data.error || !data.weather) {
    body.appendChild(el('div', 'home-card-note', data.error || 'No forecast.'));
    return;
  }
  const w = data.weather;
  const u = w.units || {};
  const cur = w.current || {};
  const fmt = (v) => (v === null || v === undefined || v === '' ? '–' : `${Math.round(Number(v))}${u.temperature || ''}`);
  count.textContent = fmt(cur.temperature);
  const now = el('div', 'home-weather-now');
  now.appendChild(el('span', 'home-stat-value', fmt(cur.temperature)));
  const side = el('span', 'home-weather-side');
  side.appendChild(el('span', 'home-row-title', cur.label || ''));
  side.appendChild(el('span', 'home-row-meta', [w.location || data.city,
    cur.wind != null ? `wind ${Math.round(cur.wind)} ${u.wind || ''}`.trim() : ''].filter(Boolean).join(' · ')));
  now.appendChild(side);
  body.appendChild(now);
  const days = el('div', 'home-weather-days');
  for (const d of (w.days || []).slice(0, 3)) {
    const cell = el('div', 'home-weather-day');
    cell.appendChild(el('span', 'home-row-meta', _dayLabel(d.date)));
    cell.appendChild(el('span', 'home-row-title', `${fmt(d.max)} / ${fmt(d.min)}`));
    cell.appendChild(el('span', 'home-row-meta', [d.label, d.precip_chance != null ? `${d.precip_chance}%` : ''].filter(Boolean).join(' · ')));
    days.appendChild(cell);
  }
  if (days.childElementCount) body.appendChild(days);
};

function _renderNeedsYou(card) {
  const body = card.querySelector('.home-card-body');
  const count = card.querySelector('.home-card-count');
  const state = needsYouState() || { total: 0, sources: [] };
  const o = _opts('needs_you');
  count.textContent = String(state.total || 0);
  if (holdQuestions(body, { only: true })) return;
  const typed = {};
  body.querySelectorAll('.entity-q').forEach(c => { const v = c.querySelector('.entity-q-input')?.value; if (v) typed[c.dataset.questionId] = v; });
  const focused = body.contains(document.activeElement) ? document.activeElement.closest('.entity-q')?.dataset.questionId : null;
  const live = (state.sources || []).filter(s => s.count);
  if (!live.length && needsYouStatus().loaded && body.dataset.nyEmpty === '1' && body.childElementCount) return;
  delete body.dataset.nyEmpty;
  body.textContent = '';
  if (!live.length) {
    const status = needsYouStatus();
    if (!status.loaded && status.failed) {
      body.appendChild(errorState({ text: "Couldn't check what is waiting for you.", onRetry: () => needsYouRefresh() }));
      return;
    }
    if (!status.loaded) {
      renderLoading(body, 'Checking…');
      if (_active()) needsYouRefresh();
      return;
    }
    _empty(body, 'Nothing is waiting for you.');
    body.dataset.nyEmpty = '1';
    return;
  }
  if (o.detail === 'counts') {
    const box = el('div', 'home-stats');
    for (const s of live) {
      const b = el('button', 'home-stat home-stat-button');
      b.type = 'button';
      b.appendChild(el('span', 'home-stat-value', s.count));
      b.appendChild(el('span', 'home-stat-label', s.label));
      const first = (s.items || [])[0];
      if (first) b.addEventListener('click', () => needsYouOpen(first.link, s.key));
      else b.disabled = true;
      box.appendChild(b);
    }
    body.appendChild(box);
    return;
  }
  let left = o.rows;
  for (const s of live) {
    if (left <= 0) break;
    const group = el('div', 'home-group');
    const head = el('div', 'home-group-head');
    head.appendChild(el('span', null, s.label));
    head.appendChild(el('span', 'home-group-count', s.count));
    group.appendChild(head);
    const shownItems = (s.items || []).slice(0, left);
    if (s.key === 'questions') group.append(...questionEls(shownItems, 'home'));
    for (const it of shownItems) {
      if (s.key === 'questions') { left -= 1; continue; }
      if ((s.key === 'entity_questions' || s.key === 'item_questions') && it.question) group.appendChild(entityQuestionCard(it.question, s.key, { compact: true }));
      else group.appendChild(_row({ title: it.title || 'Item', meta: it.detail || '', onOpen: () => needsYouOpen(it.link, s.key) }));
      left -= 1;
    }
    body.appendChild(group);
  }
  body.querySelectorAll('.entity-q').forEach(c => {
    const f = c.querySelector('.entity-q-input');
    if (f && typed[c.dataset.questionId]) f.value = typed[c.dataset.questionId];
    if (f && focused === c.dataset.questionId) f.focus({ preventScroll: true });
  });
  const shown = o.rows - left;
  if ((state.total || 0) > shown) body.appendChild(el('div', 'home-more', `and ${state.total - shown} more`));
}

/** Refetch widgets now (if drawn and active). */
function _refreshWidgets(ids) {
  for (const id of ids) {
    _cache.delete(id);
    const card = _host()?.querySelector(`.home-card[data-widget="${id}"]`);
    if (card && !_entry(id)?.hidden) _fill(id, card, { force: true });
  }
}

function _refreshStale() {
  if (!_active()) return;
  const now = Date.now();
  for (const entry of _layout?.widgets || []) {
    if (entry.hidden || entry.id === 'needs_you' || entry.id === 'capture') continue;
    const hit = _cache.get(entry.id);
    if (!hit || now - hit.at >= STALE_MS) {
      const card = _host()?.querySelector(`.home-card[data-widget="${entry.id}"]`);
      if (card) _fill(entry.id, card, { force: true });
    }
  }
}

const LIVE_CARDS = { tasks: ['today', 'task_filter'], calendar: ['today'], automations: ['automations'], status: ['running', 'projects'],
  projects: ['projects'], timeline: ['coming_up'] };
let _liveOffs = null;
const _liveDirty = new Set();
const _liveRun = liveDebounce(() => {
  const ids = [..._liveDirty];
  _liveDirty.clear();
  ids.forEach(id => _cache.delete(id));
  if (_active() && !_editing && !document.hidden) _refreshWidgets(ids);
}, 300);
function _syncLive() {
  const want = _home;
  if (want && !_liveOffs) {
    _liveOffs = Object.entries(LIVE_CARDS).map(([area, ids]) => liveSubscribe(area, (ping) => {
      const what = Array.isArray(ping?.what) ? ping.what : [];
      if (!ping?.resync && what.length && what.every(w => w === 'progress')) return;
      ids.forEach(i => _liveDirty.add(i)); _liveRun();
    }));
  } else if (!want && _liveOffs) { _liveOffs.forEach(off => off()); _liveOffs = null; }
}

// ── wiring ──────────────────────────────────────────────────────

export function start() {
  if (_started) return;
  _started = true;
  const ws = document.getElementById('welcome-screen');
  if (ws) {
    let wasHidden = ws.classList.contains('hidden');
    new MutationObserver(() => {
      const hidden = ws.classList.contains('hidden');
      if (hidden === wasHidden) return;  // kb-hidden & co. must not redraw (input would lose focus)
      wasHidden = hidden;
      if (hidden) { if (_home) setHome(false); }
      else if (_home) _show();
    }).observe(ws, { attributes: true, attributeFilter: ['class'] });
  }
  const host = _host();
  if (host) {
    let display = host.style.display;
    new MutationObserver(() => {
      if (host.style.display === display) return;
      display = host.style.display;
      _syncChrome();
      if (_home) _show();
    }).observe(host, { attributes: true, attributeFilter: ['style'] });
  }
  seenCounts.onChange(() => { _liveDirty.add('knowledge_new'); _liveRun(); });
  window.addEventListener('outis:needs-you-state', () => {
    const card = _host()?.querySelector('.home-card[data-widget="needs_you"]');
    if (card && _active() && !_entry('needs_you')?.hidden) _renderNeedsYou(card);
  });
  let itemsTimer = null;
  const itemsChanged = () => {
    clearTimeout(itemsTimer);
    itemsTimer = setTimeout(() => {
      _cache.delete('today'); _cache.delete('task_filter');
      if (_active()) _refreshWidgets(['today', 'task_filter']);
    }, 500);
  };
  window.addEventListener('outis:todo-items-written', itemsChanged);
  window.addEventListener('outis:todos-changed', itemsChanged);
  liveSubscribe('chats', (ping) => {
    const what = Array.isArray(ping?.what) ? ping.what : [];
    if (!ping?.resync && what.length && what.every(w => w === 'run_start' || w === 'run_end')) return;
    _liveDirty.add('recent_chats'); _liveRun();
  });
  window.addEventListener('focus', _refreshStale);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) _refreshStale(); });
  window.addEventListener('outis:tool-window-state', _syncLive);
  let wasPhone = isPhone();
  window.addEventListener('resize', () => {
    const phone = isPhone();
    if (phone !== wasPhone) { wasPhone = phone; if (_active()) _render(); }
  });
  const hash = (window.location.hash || '').replace('#', '');
  if (!hash) setHome(true);
}

const homeDashboard = { start, goHome, setHome, isHome, showTaskFilter };
window.homeDashboard = homeDashboard;
export default homeDashboard;

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
else start();
