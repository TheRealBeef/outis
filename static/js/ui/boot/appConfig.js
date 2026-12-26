// Shared cache for /api/auth/settings and /api/tools. Writers must invalidate: POST settings ->
// invalidateSettings(); POST tools -> both. Resolved object shared: copy before mutating.

import { apiJson } from './http.js';
import { session } from './storage.js';

const PREFETCH_KEY = 'ody-prefetch-settings';

const _URLS = { settings: '/api/auth/settings', tools: '/api/tools' };
const _cache = { settings: null, tools: null };

function _readPrefetchedSettings() {
  const value = session.getJSON(PREFETCH_KEY, null);
  session.remove(PREFETCH_KEY);
  return value;
}

function _get(key) {
  if (_cache[key]) return _cache[key];
  const pending = fetch(_URLS[key], { credentials: 'same-origin' })
    .then(r => r.json())
    .catch(err => {
      if (_cache[key] === pending) _cache[key] = null;
      throw err;
    });
  _cache[key] = pending;
  return pending;
}

/** GET /api/auth/settings, cached until invalidated. */
export function getSettings() {
  if (!_cache.settings) {
    const prefetched = _readPrefetchedSettings();
    if (prefetched) _cache.settings = Promise.resolve(prefetched);
  }
  return _get('settings');
}

/** GET /api/tools, cached until invalidated. */
export function getTools() {
  return _get('tools');
}

export function invalidateSettings() {
  _cache.settings = null;
}

export function invalidateTools() {
  _cache.tools = null;
  try { window.dispatchEvent(new Event('outis:tools-changed')); } catch (_) {}
}

let _spec = null;
export function getAppSpec() {
  if (_spec) return _spec;
  const pending = apiJson('/api/app/spec', { fallback: 'Could not load the app spec' })
    .catch((err) => { if (_spec === pending) _spec = null; throw err; });
  _spec = pending;
  return pending;
}

/** Email account presets ([] when the spec can't be read: the form still takes a custom server). */
export async function getEmailPresets() {
  try { return (await getAppSpec()).email?.presets || []; } catch (_) { return []; }
}
