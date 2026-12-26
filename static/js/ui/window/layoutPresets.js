import { clamp } from '../widgets/placement.js';

export const MAX_SAVED = 24;
export const NAME_MAX = 40;

export const SIZE_CLASSES = Object.freeze([
  Object.freeze({ id: 'laptop', label: 'Laptop', max: 1599 }),
  Object.freeze({ id: 'desktop', label: 'Desktop', max: 2399 }),
  Object.freeze({ id: 'wide', label: 'Wide', max: Infinity }),
]);

export function sizeClassFor(width) {
  const w = Number(width) || 0;
  return (SIZE_CLASSES.find(c => w <= c.max) || SIZE_CLASSES[SIZE_CLASSES.length - 1]).id;
}

const NO_AREAS = () => ({ left: { groups: [] }, right: { groups: [] }, top: { groups: [] }, bottom: { groups: [] }, center: { groups: [] } });
const grp = (...tabs) => ({ tabs, active: tabs[0] });
function _arr(areas = {}, extra = {}) {
  return { areas: { ...NO_AREAS(), ...areas }, areaOn: { top: false, bottom: false }, chatPane: { on: false }, ...extra };
}

const BUILTINS = [
  { id: 'classic', label: 'Classic', hint: 'Centred chat, bubbles',
    layout: {}, arrangement: _arr() },
  { id: 'wide', label: 'Wide chat', hint: 'Wide flat messages for code and tables',
    layout: { chatWidth: 1200, messages: 'flat' }, arrangement: _arr() },
  { id: 'compact', label: 'Compact', hint: 'Dense lines, slim composer and headers',
    layout: { messages: 'compact', composer: 'compact', header: 'compact', chatWidth: 1000 }, arrangement: _arr() },
  { id: 'split', label: 'Split', hint: 'Chat beside the Library docked right',
    layout: { chatWidth: 760 },
    arrangement: _arr({ right: { groups: [grp('library')] } }, { open: ['library'] }) },
  { id: 'right', label: 'Right-handed', hint: 'Chat on the right edge, floating composer',
    layout: { chatAlign: 'right', composer: 'floating' }, arrangement: _arr() },
  { id: 'threepane', label: 'Three columns', hint: 'Chat, Tasks over the Library',
    layout: { chatWidth: 760, header: 'compact' },
    arrangement: _arr({ right: { groups: [grp('tasks'), grp('library')] } }, { open: ['tasks', 'library'] }) },
  { id: 'terminal', label: 'Terminal', hint: 'Flat lines, full-width bar, left column',
    layout: { messages: 'compact', composer: 'bar', header: 'compact', chatWidth: 1400, chatAlign: 'left' },
    arrangement: _arr() },
  { id: 'sidechat', label: 'Chat on the side', hint: 'Chat docked left, the Library in the middle',
    layout: { chatWidth: 640, header: 'compact' },
    arrangement: _arr({ left: { groups: [grp('chat')] }, center: { groups: [grp('library')] } }, { open: ['library'] }) },
  { id: 'workbench', label: 'Workbench', hint: 'Tasks along the bottom, Library right',
    layout: { messages: 'flat', header: 'compact' },
    arrangement: _arr({ right: { groups: [grp('library')] }, bottom: { groups: [grp('tasks')] } },
      { areaOn: { top: false, bottom: true }, open: ['library', 'tasks'] }) },
];

function _freeze(o) {
  if (o && typeof o === 'object') { Object.values(o).forEach(_freeze); Object.freeze(o); }
  return o;
}

export const LAYOUT_PRESETS = _freeze(BUILTINS.map(p => ({ ...p })));
export const PRESET_IDS = Object.freeze(LAYOUT_PRESETS.map(p => p.id));

export function builtinPreset(id) {
  return LAYOUT_PRESETS.find(p => p.id === id) || null;
}

/** Built-in by id / label, or saved by id / name (case-insensitive). */
export function findPreset(store, idOrName) {
  const key = String(idOrName || '').trim();
  if (!key) return null;
  const low = key.toLowerCase();
  const b = builtinPreset(low) || LAYOUT_PRESETS.find(p => p.label.toLowerCase() === low);
  if (b) return b;
  const saved = (store && Array.isArray(store.saved)) ? store.saved : [];
  return saved.find(p => p.id === key) || saved.find(p => p.name.toLowerCase() === key.toLowerCase()) || null;
}

function _obj(v) { return v && typeof v === 'object' && !Array.isArray(v) ? JSON.parse(JSON.stringify(v)) : null; }

/** Layout state from stored data (unknown parts dropped). */
export function cleanState(v) {
  const s = v && typeof v === 'object' ? v : {};
  return {
    layout: _obj(s.layout) || {},
    arrangement: _obj(s.arrangement),
  };
}

export function cleanName(name) {
  return String(name || '').replace(/\s+/g, ' ').trim().slice(0, NAME_MAX);
}

/** Store from pref (or localStorage), every part checked. */
export function normalizeStore(raw) {
  const r = raw && typeof raw === 'object' ? raw : {};
  const saved = [];
  const seen = new Set();
  for (const p of (Array.isArray(r.saved) ? r.saved : [])) {
    if (!p || typeof p !== 'object' || saved.length >= MAX_SAVED) continue;
    const name = cleanName(p.name);
    const id = typeof p.id === 'string' && /^u-[a-z0-9]{4,24}$/.test(p.id) ? p.id : '';
    if (!name || !id || seen.has(id) || saved.some(q => q.name.toLowerCase() === name.toLowerCase())) continue;
    seen.add(id);
    saved.push({ id, name, at: Number(p.at) || 0, ...cleanState(p) });
  }
  const bySize = {};
  if (r.bySize && typeof r.bySize === 'object') {
    for (const c of SIZE_CLASSES) {
      const e = r.bySize[c.id];
      if (e && typeof e === 'object' && e.state) {
        bySize[c.id] = { state: cleanState(e.state), active: typeof e.active === 'string' ? e.active : null };
      }
    }
  }
  const active = typeof r.active === 'string' && (builtinPreset(r.active) || saved.some(p => p.id === r.active)) ? r.active : null;
  const lastSize = SIZE_CLASSES.some(c => c.id === r.lastSize) ? r.lastSize : null;
  return { v: 1, active, saved, perSize: r.perSize === true, bySize, lastSize };
}

export function newSavedId(rand = Math.random) {
  let s = '';
  while (s.length < 10) s += Math.floor(rand() * 36).toString(36);
  return 'u-' + s.slice(0, 10);
}

/**
 * Save `state` under `name` (new, or same name replaced).
 * Returns { store, preset, replaced } or { error }.
 */
export function savePreset(store, name, state, { now = Date.now(), rand = Math.random } = {}) {
  const clean = cleanName(name);
  if (!clean) return { error: 'Give the layout a name.' };
  if (builtinPreset(clean.toLowerCase()) || LAYOUT_PRESETS.some(p => p.label.toLowerCase() === clean.toLowerCase())) {
    return { error: `"${clean}" is a built-in layout; pick another name.` };
  }
  const st = normalizeStore(store);
  const idx = st.saved.findIndex(p => p.name.toLowerCase() === clean.toLowerCase());
  if (idx < 0 && st.saved.length >= MAX_SAVED) return { error: `At most ${MAX_SAVED} saved layouts; delete one first.` };
  const replaced = idx >= 0 ? st.saved[idx] : null;
  const preset = { id: replaced ? replaced.id : newSavedId(rand), name: clean, at: now, ...cleanState(state) };
  const saved = st.saved.slice();
  if (idx >= 0) saved[idx] = preset; else saved.push(preset);
  return { store: { ...st, saved, active: preset.id }, preset, replaced };
}

/** Remove saved preset; { store, removed, index } (removed null when none). */
export function deletePreset(store, id) {
  const st = normalizeStore(store);
  const index = st.saved.findIndex(p => p.id === id);
  if (index < 0) return { store: st, removed: null, index: -1 };
  const saved = st.saved.slice();
  const [removed] = saved.splice(index, 1);
  return { store: { ...st, saved, active: st.active === id ? null : st.active }, removed, index };
}

/**
 * Restore deleted preset at old place (Undo); taken name gets " (2)".
 * Returns { store } or { error, store } when at MAX_SAVED.
 */
export function restorePreset(store, preset, index) {
  const st = normalizeStore(store);
  // Refuse over MAX_SAVED.
  if (st.saved.filter(p => p.id !== preset.id).length >= MAX_SAVED) {
    return { store: st, error: `"${cleanName(preset.name) || 'Layout'}" not restored: ${MAX_SAVED} layouts are saved now, so it is gone. To keep its arrangement, delete a layout, set the windows up again and save.` };
  }
  const taken = (nm) => st.saved.some(p => p.id !== preset.id && p.name.toLowerCase() === nm.toLowerCase());
  let name = cleanName(preset.name) || 'Layout';
  for (let n = 2; taken(name) && n <= MAX_SAVED + 2; n++) {
    const sfx = ` (${n})`;
    name = cleanName(preset.name.slice(0, NAME_MAX - sfx.length).trimEnd() + sfx);
  }
  const saved = st.saved.filter(p => p.id !== preset.id);
  saved.splice(clamp(index, 0, saved.length), 0, { ...preset, name });
  return { store: { ...st, saved } };
}

/** Full layout a preset applies (diff over defaults). */
export function presetLayout(preset, defaults) {
  return { ...(defaults || {}), ...((preset && preset.layout) || {}) };
}

/** On-screen layout still matches preset ("changed" mark)? */
export function layoutMatches(preset, layout, defaults) {
  if (!preset) return false;
  const want = presetLayout(preset, defaults);
  return Object.keys(want).every(k => layout && String(layout[k]) === String(want[k]));
}


function _areaHas(arr, area) {
  const g = arr && arr.areas && arr.areas[area] && arr.areas[area].groups;
  return Array.isArray(g) && g.some(x => Array.isArray(x.tabs) && x.tabs.length);
}
function _areaHasChat(arr, area) {
  const g = arr && arr.areas && arr.areas[area] && arr.areas[area].groups;
  return Array.isArray(g) && g.some(x => Array.isArray(x.tabs) && x.tabs.includes('chat'));
}

/** Inline SVG (64x40, currentColor): top bar, side stripes, chat, dock placement. */
export function presetSketch(preset, defaults) {
  const l = presetLayout(preset, defaults);
  const arr = preset && preset.arrangement;
  const W = 64, H = 40;
  const parts = [];
  const rect = (x, y, w, h, cls, rx = 1) => parts.push(
    `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${Math.max(0, w).toFixed(1)}" height="${Math.max(0, h).toFixed(1)}" rx="${rx}" class="${cls}"/>`);
  const BAR = 4, STRIPE = 2.5;
  rect(0, 0, W, BAR, 'lp-side', 0);
  rect(0, BAR + 0.5, STRIPE, H - BAR - 0.5, 'lp-side', 0);
  rect(W - STRIPE, BAR + 0.5, STRIPE, H - BAR - 0.5, 'lp-side', 0);
  const top = BAR + 1;
  const bottomOn = !!(arr && arr.areaOn && arr.areaOn.bottom);
  if (bottomOn) rect(STRIPE + 0.5, H - STRIPE, W - 2 * STRIPE - 1, STRIPE, 'lp-side', 0);
  const left = STRIPE + 0.5, right = W - STRIPE - 0.5, bottom = bottomOn ? H - STRIPE - 0.5 : H;
  const chatSide = ['left', 'right', 'top', 'bottom'].find(a => _areaHasChat(arr, a)) || null;
  const room = { left, right, top, bottom };
  if (bottomOn && _areaHas(arr, 'bottom') && chatSide !== 'bottom') {
    rect(left + 1, bottom - 10, right - left - 2, 9, 'lp-dock');
    room.bottom = bottom - 11;
  }
  for (const a of ['left', 'right']) {
    if (!_areaHas(arr, a) || chatSide === a) continue;
    const n = arr.areas[a].groups.length;
    const w = 16;
    const x = a === 'left' ? room.left + 1 : room.right - w - 1;
    const h = (room.bottom - room.top - 1) / n;
    for (let i = 0; i < n; i++) rect(x, room.top + i * h, w, h - 1, 'lp-dock');
    if (a === 'left') room.left += w + 2; else room.right -= w + 2;
  }
  let cx = room.left, cw = room.right - room.left;
  if (chatSide) {
    const w = Math.min(cw * 0.45, 20);
    const atLeft = chatSide === 'left';
    rect(atLeft ? room.right - (cw - w) + 1 : room.left + 1, room.top, cw - w - 3, room.bottom - room.top - 1, 'lp-dock');
    cx = atLeft ? room.left : room.right - w;
    cw = w;
  }
  const colW = Math.min(cw - 4, cw * Math.min(1, (l.chatWidth || 800) / 1100));
  let x0 = cx + (cw - colW) / 2;
  if (l.chatAlign === 'left') x0 = cx + 2;
  else if (l.chatAlign === 'right') x0 = cx + cw - colW - 2;
  const lines = l.messages === 'compact' ? 6 : (l.messages === 'flat' ? 4 : 3);
  const step = (room.bottom - room.top - 12) / lines;
  for (let i = 0; i < lines; i++) {
    const y = room.top + 1 + i * step;
    if (l.messages === 'bubbles') {
      const user = i % 2 === 0;
      const w = colW * (user ? 0.45 : 0.75);
      rect(user ? x0 + colW - w : x0, y, w, step * 0.62, user ? 'lp-user' : 'lp-msg', 2);
    } else {
      rect(x0, y, colW, l.messages === 'compact' ? 1.6 : step * 0.5, i % 2 ? 'lp-msg' : 'lp-user', 0.5);
    }
  }
  const cy = room.bottom - 8;
  if (l.composer === 'bar') rect(cx, cy + 2, cw, 5, 'lp-composer', 0);
  else rect(x0, cy - (l.composer === 'floating' ? 2 : 0), colW, l.composer === 'compact' ? 4 : 6, 'lp-composer',
    l.composer === 'floating' ? 3 : 1.5);
  return `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-hidden="true" class="lp-sketch">${parts.join('')}</svg>`;
}
