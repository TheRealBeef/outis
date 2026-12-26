import { subscribe, connected as liveConnected, covers as liveCovers, debounce as liveDebounce } from '../ui/live.js';

export const FALLBACK_MS = 60000;

const _wants = new Set();
let _off = null;
const _listeners = new Set();

export function connected() { return liveConnected(); }

/** Pings missed while hidden reach the listeners (feed catch-up, subscribed): no own refetch on tab return. */
export function covered() { return !!_off && liveCovers(); }

function _onPing(ping) {
  const parts = new Set(ping.resync ? [] : ping.what || []);
  const what = ping.resync ? 'resync' : [...parts].join(',') || 'changed';
  const all = !parts.size;
  const has = (part) => all || parts.has(part);
  const only = (part) => parts.size === 1 && parts.has(part);
  const ids = Array.isArray(ping.ids) ? ping.ids : [null];
  for (const project_id of ids) {
    for (const fn of [..._listeners]) {
      try { fn({ project_id, what, has, only }); } catch (err) { console.warn('[projects] ping', err); }
    }
  }
}

/** `key` wants the stream (`on`) or not. */
export function want(key, on = true) {
  if (on) _wants.add(key); else _wants.delete(key);
  if (_wants.size && !_off) _off = subscribe('projects', _onPing);
  else if (!_wants.size && _off) { _off(); _off = null; }
}

/** fn({project_id, what, has(part), only(part)}) on each ping (project_id null = any project: resync); returns
 * unlisten. `what` joins merged parts: test with has / only. */
export function onPing(fn) {
  _listeners.add(fn);
  return () => _listeners.delete(fn);
}

export const debounce = liveDebounce;

try {
  window.addEventListener('outis:live', (e) => {
    window.dispatchEvent(new CustomEvent('outis:project-live', { detail: e.detail }));
  });
} catch (_) { /* no window */ }

export default { want, onPing, connected, covered, debounce, FALLBACK_MS };
