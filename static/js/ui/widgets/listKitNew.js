export const NEW_STATES = Object.freeze(['new', 'updated']);

/** 'updated' / 'changed' -> 'updated'; anything else truthy -> 'new'; falsy -> null. */
export function markState(state) {
  if (!state) return null;
  return state === 'updated' || state === 'changed' ? 'updated' : 'new';
}

/** `{ [id]: state }` from server rows; `idOf(row)` picks the kit id. */
export function marksFrom(rows, idOf = r => r.id, stateOf = r => r.state || 'new') {
  const out = {};
  for (const r of Array.isArray(rows) ? rows : []) {
    const id = idOf(r);
    const st = markState(stateOf(r));
    if (id != null && id !== '' && st) out[String(id)] = st;
  }
  return out;
}

/** Items carrying a mark, order kept. */
export function filterNew(items, marks, idOf = i => i.id) {
  if (!marks) return [];
  return (items || []).filter(i => Object.prototype.hasOwnProperty.call(marks, String(idOf(i))));
}

export function newCount(marks) {
  return marks ? Object.keys(marks).length : 0;
}

/** Valid adapter shape (load / seen / seenAll functions). */
export function isAdapter(a) {
  return !!a && typeof a.load === 'function' && typeof a.seen === 'function' && typeof a.seenAll === 'function';
}

/**
 * Adapter over the seen service (core/seen.py, /api/seen/{key}) through newSince.js `seenApi`:
 * state(key) -> {since, count, items: [{id, state: 'new'|'changed', diff?}]}, mark(key, ids),
 * markRead(key, ids) -> {undo, marked}, markAll(key) -> {undo, marked}, undo(key, token), onChange(key, fn) -> off.
 * `seenAdapter(key)` loads newSince.js on first use; `api` / `diffHtml` override (tests, other clients).
 * A diff (rows {field, before, after}) is drawn by `diffHtml` (default newSince.diffBlockHtml: folded, last choice kept).
 */
export function seenAdapter(list, { api = null, diffHtml = null } = {}) {
  let diffs = new Map();
  let draw = diffHtml;
  let pending = null;
  const client = () => (pending ||= (api ? Promise.resolve(api) : import('./newSince.js').then((m) => {
    if (!draw && m.diffBlockHtml) draw = d => m.diffBlockHtml(d);
    return m.seenApi;
  })));
  return {
    list,
    async load() {
      const s = await (await client()).state(list);
      const items = Array.isArray(s?.items) ? s.items : [];
      diffs = new Map(items.filter(i => i && i.diff && (!Array.isArray(i.diff) || i.diff.length)).map(i => [String(i.id), i.diff]));
      return { since: s?.since ?? null, marks: marksFrom(items), count: Number(s?.count ?? items.length) || 0 };
    },
    async seen(ids) {
      if (!(ids || []).length) return null;
      const c = await client();
      return typeof c.viewed === 'function' ? c.viewed(list, ids) : c.mark(list, ids);
    },
    /** Mark as read (not opened): {count, undo}. */
    async read(ids) {
      const c = await client();
      const r = await c.markRead(list, ids);
      const token = r?.undo;
      return { count: Number(r?.marked) || 0, undo: token ? () => c.undo(list, token) : null };
    },
    async viewed(ids) {
      if (!(ids || []).length) return null;
      const c = await client();
      return typeof c.viewed === 'function' ? c.viewed(list, ids) : null;
    },
    async seenAll() {
      const c = await client();
      const r = await c.markAll(list);
      const token = r?.undo;
      return { count: Number(r?.marked ?? r?.count) || 0, undo: token ? () => c.undo(list, token) : null };
    },
    subscribe(cb) {
      let off = null, stopped = false;
      client().then((c) => { if (!stopped && typeof c.onChange === 'function') off = c.onChange(list, cb) || null; }).catch(() => {});
      return () => { stopped = true; off?.(); };
    },
    /** Sync "What changed" markup for a loaded item ('' when none): rows of kits without a detail. */
    diffHtml(id) {
      const d = diffs.get(String(id));
      return d && draw ? draw(d) : '';
    },
    diff(id) {
      const d = diffs.get(String(id));
      if (!d) return null;
      return Promise.resolve({ lines: Array.isArray(d.lines) ? d.lines : null, html: draw ? draw(d) : '' });
    },
  };
}

const listKitNew = { NEW_STATES, markState, marksFrom, filterNew, newCount, isAdapter, seenAdapter };
export default listKitNew;
