import { esc } from '../ui/widgets/escape.js';

export const SIZE_ORDER = { '': 0, S: 1, M: 2, L: 3, XL: 4 };
export const SORTS = [['updated', 'Last updated'], ['needs', 'Needs me'], ['progress', 'Last progress'], ['priority', 'Highest priority'], ['target', 'Target date'], ['remaining', 'Most to do'], ['size', 'Largest first'], ['name', 'Name']];
export const STATUSES = [['open', 'Open (active + paused)'], ['active', 'Active'], ['paused', 'Paused'], ['done', 'Done'], ['archived', 'Archived'], ['all', 'All']];
export const STATUS_WORDS = { active: 'Active', paused: 'Paused', done: 'Done', archived: 'Archived' };
export const GROUPS = [['', 'No grouping'], ['category', 'Category'], ['type', 'Type'], ['status', 'Status']];
const NOT_A_TYPE = new Set(['steps']);
export const LAYOUTS = [['cards', 'Cards', 'layout-grid'], ['list', 'List', 'list'], ['wall', 'Wall', 'grid-3x3']];
const DETAILS = [['simple'], ['detailed']];
export const SHADES = [['last', 'last progress'], ['size', 'work left']];
const TEXT_KEYS = ['type', 'category', 'machine', 'place', 'size', 'tag', 'q'];

const PRIORITY_ORDER = { low: 1, medium: 2, high: 3 };
const FLAG_KEYS = ['stale', 'waiting'];

export const DEFAULT_PREFS = { sort: 'updated', machine: '', size: '', stale: false, waiting: false, type: '', category: '', status: 'open', place: '', tag: '', q: '', group: 'category',
  layout: 'cards', detail: 'simple', shade: 'last', pictures: true };

/** Known keys only, defaults filled. */
export function cleanPrefs(p = {}) {
  const out = { ...DEFAULT_PREFS };
  for (const k of TEXT_KEYS) out[k] = String(p?.[k] || '');
  out.sort = SORTS.some(([k]) => k === p?.sort) ? p.sort : 'updated';
  out.size = SIZE_ORDER[p?.size] ? p.size : '';
  for (const k of FLAG_KEYS) out[k] = !!p?.[k];
  out.status = STATUSES.some(([k]) => k === p?.status) ? p.status : 'open';
  out.group = GROUPS.some(([k]) => k === p?.group) ? p.group : DEFAULT_PREFS.group;
  for (const [k, known] of [['layout', LAYOUTS], ['detail', DETAILS], ['shade', SHADES]]) out[k] = known.some(([v]) => v === p?.[k]) ? p[k] : DEFAULT_PREFS[k];
  out.pictures = p?.pictures !== false;
  return out;
}

/** Filters set besides sort / group / the default status. */
export function activeFilters(p) {
  const n = TEXT_KEYS.filter(k => k !== 'q' && p[k]).length + FLAG_KEYS.filter(k => p[k]).length + (p.status !== 'open' ? 1 : 0);
  return n + (p.q ? 1 : 0);
}

export function statusOf(r) {
  if (r.status === 'archived') return 'archived';
  const s = r.board_status || 'active';
  return STATUS_WORDS[s] ? s : 'active';
}

/** Sections on besides Steps, in the server's order. */
export function sectionsOf(r) {
  return r.sections.filter(s => !NOT_A_TYPE.has(s));
}

/** Type = the sections on (hybrid = "code+build"); '' = none besides Steps. */
export function typeKey(r) { return sectionsOf(r).join('+'); }

export function sectionWord(key, words = {}) {
  return words[key] || key;
}

export function typeLabel(key, words = {}) {
  return key ? key.split('+').map(k => sectionWord(k, words)).join(' + ') : 'General';
}

export const initials = (name) => (String(name).match(/[\p{L}\p{N}]+/gu) || ['?']).slice(0, 2).map(w => [...w][0]).join('').toUpperCase();
export const tagsOf = (r) => r.nav?.tags || [];
export const pinned = (r) => !!r.nav?.pinned;
export const placeOf = (r) => (r.place && (r.place.name || r.place.id)) || '';
export const categoryOf = (r) => r.category || '';

/** "Games/Skyrim" -> ["Games", "Games/Skyrim"]. */
export function categoryPaths(c) {
  const parts = String(c || '').split('/').filter(Boolean);
  return parts.map((_, i) => parts.slice(0, i + 1).join('/'));
}

/** In `cat` or a category nested under it. */
export function inCategory(r, cat) {
  const c = categoryOf(r);
  return c === cat || c.startsWith(`${cat}/`);
}

/** Path order: a parent right before its nested categories, then A-Z per level. */
export function categoryCompare(a, b) {
  const x = String(a).split('/'), y = String(b).split('/');
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const d = x[i].localeCompare(y[i], undefined, { sensitivity: 'base' });
    if (d) return d;
  }
  return x.length - y.length;
}

/** Choices that occur in `rows` (filters only offer what exists; a nested category offers its parents too).
 * `words`: the server's section words (their key order is the section order). */
export function optionsOf(rows, words = {}) {
  const order = Object.keys(words);
  const sets = { machines: new Set(), types: new Set(), sections: new Set(), categories: new Set(), places: new Set(), tags: new Map() };
  for (const r of rows) {
    for (const w of r.code_summary?.where || []) if (w.machine) sets.machines.add(w.machine);
    for (const s of sectionsOf(r)) sets.sections.add(s);
    for (const c of categoryPaths(categoryOf(r))) sets.categories.add(c);
    if (placeOf(r)) sets.places.add(placeOf(r));
    for (const t of tagsOf(r)) if (!sets.tags.has(t.toLowerCase())) sets.tags.set(t.toLowerCase(), t);
  }
  const az = (a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' });
  return {
    machines: [...sets.machines].sort(az),
    sections: [...sets.sections].sort((a, b) => order.indexOf(a) - order.indexOf(b)),
    categories: [...sets.categories].sort(categoryCompare),
    places: [...sets.places].sort(az),
    tags: [...sets.tags.values()].sort(az),
  };
}

/** Search: every word in name, TLDR, tags, category or place. */
export function matchesQuery(r, q) {
  const words = String(q || '').toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = [r.name, r.code_summary?.summary?.tldr, ...tagsOf(r), categoryOf(r), placeOf(r)].join('\n').toLowerCase();
  return words.every(w => hay.includes(w));
}

function _statusOk(r, status) {
  const s = statusOf(r);
  if (status === 'all') return true;
  if (status === 'open') return s === 'active' || s === 'paused';
  return s === status;
}

/** Rows passing every filter but status (folds use the same). */
export function filterRows(rows, p) {
  return rows.filter((r) => {
    if (p.machine && !(r.code_summary?.where || []).some(w => w.machine === p.machine)) return false;
    if (p.size && (r.code_summary?.summary?.size || '') !== p.size) return false;
    if (p.stale && !r.board?.stale) return false;
    if (p.waiting && !r.waiting) return false;
    if (p.type === 'general' ? sectionsOf(r).length : (p.type && !sectionsOf(r).includes(p.type))) return false;
    if (p.category && !inCategory(r, p.category)) return false;
    if (p.place && placeOf(r) !== p.place) return false;
    if (p.tag && !tagsOf(r).some(t => t.toLowerCase() === p.tag.toLowerCase())) return false;
    return matchesQuery(r, p.q);
  });
}

/** Pinned first, then the chosen sort. */
export function sortRows(rows, sort = 'updated') {
  const t = (r) => Date.parse(r.last_activity || '') || 0;
  const by = {
    updated: (a, b) => t(b) - t(a),
    needs: (a, b) => (b.needs || 0) - (a.needs || 0) || !!b.waiting - !!a.waiting || t(b) - t(a),
    progress: (a, b) => (Date.parse(b.progress?.at || '') || 0) - (Date.parse(a.progress?.at || '') || 0) || t(b) - t(a),  // never marked last
    priority: (a, b) => (PRIORITY_ORDER[b.priority] || 0) - (PRIORITY_ORDER[a.priority] || 0) || t(b) - t(a),
    target: (a, b) => (a.target || '9999').localeCompare(b.target || '9999') || t(b) - t(a),
    remaining: (a, b) => (b.board?.remaining || 0) - (a.board?.remaining || 0) || t(b) - t(a),
    size: (a, b) => SIZE_ORDER[b.code_summary?.summary?.size || ''] - SIZE_ORDER[a.code_summary?.summary?.size || ''] || t(b) - t(a),
    name: (a, b) => String(a.name || '').localeCompare(String(b.name || '')),
  }[sort] || ((a, b) => t(b) - t(a));
  return rows.slice().sort((a, b) => (pinned(b) - pinned(a)) || by(a, b));
}

/** {main, done, archived}: main = rows of the chosen status; with "open", done and archived go to folds
 * (still filtered, so a search finds them there). */
export function splitBoard(rows, p) {
  const hit = filterRows(rows, p);
  if (p.status !== 'open') return { main: sortRows(hit.filter(r => _statusOk(r, p.status)), p.sort), done: null, archived: null };
  return {
    main: sortRows(hit.filter(r => _statusOk(r, 'open')), p.sort),
    done: sortRows(hit.filter(r => statusOf(r) === 'done'), p.sort),
    archived: sortRows(hit.filter(r => statusOf(r) === 'archived'), p.sort),
  };
}

/** Category label: a nested path reads "Games › Skyrim". */
export function categoryLabel(name) { return String(name || '').split('/').filter(Boolean).join(' › '); }

/** [{key, label, rows, total, depth}] in a stable order ('' group last: "No category" / "General"). By category:
 * nested categories sit under their parent (`depth`, the parent's `total` counts them; a parent with none of its
 * own still heads them), the default category reads "<name> (default)". */
export function groupRows(rows, group, { words = {}, defaultCategory = '' } = {}) {
  if (!group) return [{ key: '', label: '', rows, total: rows.length, depth: 0 }];
  const keyOf = { category: categoryOf, type: typeKey, status: statusOf }[group] || (() => '');
  const map = new Map();
  for (const r of rows) {
    const k = keyOf(r);
    if (!map.has(k)) map.set(k, []);
    map.get(k).push(r);
  }
  if (group === 'category') {
    for (const k of [...map.keys()]) for (const parent of categoryPaths(k).slice(0, -1)) if (!map.has(parent)) map.set(parent, []);
    const keys = [...map.keys()].sort((a, b) => (!a - !b) || categoryCompare(a, b));
    return keys.map(k => ({
      key: k, rows: map.get(k), depth: k ? k.split('/').length - 1 : 0,
      label: k ? `${k.split('/').pop()}${k === defaultCategory ? ' (default)' : ''}` : 'No category',
      total: k ? rows.filter(r => inCategory(r, k)).length : map.get(k).length,
    }));
  }
  const label = (k) => (group === 'type' ? typeLabel(k, words) : (STATUS_WORDS[k] || k));
  const order = group === 'status' ? ['active', 'paused', 'done', 'archived'] : null;
  const keys = [...map.keys()].sort((a, b) => {
    if (order) return order.indexOf(a) - order.indexOf(b);
    if (!a !== !b) return a ? -1 : 1;
    return label(a).localeCompare(label(b), undefined, { sensitivity: 'base' });
  });
  return keys.map(k => ({ key: k, label: label(k), rows: map.get(k), total: map.get(k).length, depth: 0 }));
}

/** Shade 0-4 of a Wall tile: how lately it moved on (4 = within 2 weeks), or how much work is left. */
export function shadeOf(r, by, now = Date.now()) {
  if (by === 'size') return SIZE_ORDER[r.code_summary?.summary?.size || ''];
  const at = Date.parse(r.progress?.at || '');
  if (!at) return 0;
  const weeks = (now - at) / (7 * 86400e3);
  return weeks < 2 ? 4 : weeks < 5 ? 3 : weeks < 9 ? 2 : weeks < 18 ? 1 : 0;
}
export const SHADE_WORDS = { last: ['over 4 months ago or never', '2 to 4 months', '5 to 8 weeks', '2 to 4 weeks', 'last 2 weeks'],
  size: ['no size', 'S', 'M', 'L', 'XL'] };

/** One bar per week (oldest first) as inline SVG: height = talk and work, coloured = marked progress that week. */
export function sparkSvg(counts, progress = [], { width = 96, height = 16, last = '' } = {}) {
  const c = (counts || []).map((n, i) => Math.max(n, progress[i] ? 1 : 0));
  if (!c.length) return '';
  const max = Math.max(1, ...c);
  const gap = 2;
  const bw = Math.max(1, (width - gap * (c.length - 1)) / c.length);
  const bars = c.map((n, i) => {
    const h = n ? Math.max(4, Math.round((n / max) * height)) : 1;
    return `<rect x="${(i * (bw + gap)).toFixed(1)}" y="${height - h}" width="${bw.toFixed(1)}" height="${h}" rx="0.5" class="${progress[i] ? 'is-progress' : n ? '' : 'is-zero'}"/>`;
  }).join('');
  const moved = progress.filter(Boolean).length;
  const title = `Last ${c.length} weeks, one bar each. Height: Log entries, tasks made or done, commits. Coloured: marked progress (${moved} week${moved === 1 ? '' : 's'}).${last ? ` ${last}` : ''}`;
  return `<svg class="project-spark" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-label="${esc(title)}"><title>${esc(title)}</title>${bars}</svg>`;
}
