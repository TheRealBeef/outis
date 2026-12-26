/** Badge store keyed by registry window key. setWindowBadge(key, { count, dot, title, pulse }, source = 'main')
 * count number shown on the window's icon (0: none) dot '' | 'run' | 'done' | 'new' | 'fail' title text for the
 * count ("Failed automations: 3") pulse dot pulses (default: run / new) One entry per source; `null` or an empty
 * badge clears it. 'main' and 'needs-you' draw first (top-right), other sources after them (bottom-left, `alt`);
 * 'new' (new-items count) is always bottom-left. getWindowBadge(key) -> merged { count, dot, pulse, title, parts
 * } or null onBadges(fn) -> unsubscribe; fn(key) after each change. Drawn by the stripe icons (dockColumns.js)
 * and the top bar Chats menu (chat/chatSwitcher.js). */

const DOT_RANK = { run: 1, done: 2, new: 3, fail: 4 };
const PRIMARY = new Set(['main', 'needs-you']);
const ALWAYS_ALT = new Set(['new']);

const _badges = new Map();
const _subs = new Set();

function _norm(b) {
  if (!b) return null;
  const count = Math.max(0, Math.floor(Number(b.count) || 0));
  const dot = DOT_RANK[b.dot] ? b.dot : '';
  if (!count && !dot) return null;
  const pulse = b.pulse === undefined ? (dot === 'run' || dot === 'new') : !!b.pulse;
  return { count, dot, title: String(b.title || ''), pulse: !!dot && pulse };
}

function _same(a, b) {
  return a === b || (!!a && !!b && a.count === b.count && a.dot === b.dot && a.title === b.title && a.pulse === b.pulse);
}

function _emit(key) {
  for (const fn of [..._subs]) {
    try { fn(key); } catch (err) { console.error('[windowBadges] listener', err); }
  }
}

/** Set (or with null / empty, clear) the badge `source` puts on window `key`. */
export function setWindowBadge(key, badge, source = 'main') {
  if (!key) return;
  const next = _norm(badge);
  const per = _badges.get(key);
  const prev = per?.get(source) || null;
  if (_same(prev, next)) return;
  if (next) {
    if (per) per.set(source, next); else _badges.set(key, new Map([[source, next]]));
  } else {
    per.delete(source);
    if (!per.size) _badges.delete(key);
  }
  _emit(key);
}

/** Merged badge of window `key`, or null. */
export function getWindowBadge(key) {
  const per = _badges.get(key);
  if (!per || !per.size) return null;
  const parts = [...per.entries()]
    .map(([source, b]) => ({ source, ...b }))
    .sort((a, b) => (PRIMARY.has(b.source) ? 1 : 0) - (PRIMARY.has(a.source) ? 1 : 0));
  let dot = '';
  for (const p of parts) if ((DOT_RANK[p.dot] || 0) > (DOT_RANK[dot] || 0)) dot = p.dot;
  return {
    count: parts.reduce((n, p) => n + p.count, 0),
    dot,
    pulse: parts.some(p => p.pulse),
    title: parts.filter(p => p.count && p.title).map(p => p.title).join(', '),
    parts: parts.filter(p => p.count).map((p, i) => ({ ...p, alt: i > 0 || ALWAYS_ALT.has(p.source) })),
  };
}

/** Keys that have a badge. */
export function badgedKeys() {
  return [..._badges.keys()];
}

/** Call fn(key) after each badge change. Returns unsubscribe. */
export function onBadges(fn) {
  _subs.add(fn);
  return () => _subs.delete(fn);
}

/** Count text: 99+ above 99. */
export function badgeText(n) {
  return n > 99 ? '99+' : String(n);
}

export default { setWindowBadge, getWindowBadge, onBadges, badgedKeys, badgeText };
