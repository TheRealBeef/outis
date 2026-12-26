// Mirror localStorage prefs to server prefs. First GET: server wins, local-only values upload; then changed keys
// PUT each second. Nothing written before first GET succeeds. `web_view` sends patches of changed keys only.

import Storage from './storage.js';
const MIRROR = [
  { pref: 'workspace', ls: 'outis-workspace', raw: true },
  { pref: 'tool_toggles', ls: 'outis-toggles' },
  { pref: 'model_favorites', ls: 'outis-model-favorites' },
  { pref: 'model_recents', ls: 'outis-model-recent' },
  { pref: 'calendar_week_start', ls: 'cal-week-start', raw: true },
  { pref: 'email_last_seen', ls: 'outis-email-last-seen-uid', raw: true, number: true },
  { pref: 'chat_folders', parts: { order: 'outis-folder-order', state: 'outis-folder-state' } },
];
const _view = (typeof window !== 'undefined' && window.__outisWebView && Array.isArray(window.__outisWebView.keys))
  ? window.__outisWebView : null;
if (_view) MIRROR.push({ pref: 'web_view', patch: true, keys: _view.keys.filter((k) => typeof k === 'string') });
const FLUSH_MS = 1000;

const _synced = new Map();
let _started = false;
let _timer = null;

function _lsSet(key, text) {
  if (text == null) Storage.remove(key);
  else Storage.set(key, text);
}

function _parse(text) {
  try { return JSON.parse(text); } catch (_) { return undefined; }
}

/** Local value of entry (null = none). */
export function localValue(entry) {
  if (entry.patch) {
    const out = {};
    for (const key of entry.keys) { const t = Storage.get(key); if (t != null) out[key] = t; }
    return out;
  }
  if (entry.parts) {
    const out = {};
    let any = false;
    for (const [part, key] of Object.entries(entry.parts)) {
      const v = _parse(Storage.get(key));
      if (v !== undefined && v !== null) { out[part] = v; any = true; }
    }
    return any ? out : null;
  }
  const text = Storage.get(entry.ls);
  if (text == null || text === '') return null;
  if (entry.raw) {
    if (entry.number) { const n = parseInt(text, 10); return Number.isFinite(n) ? n : null; }
    return text;
  }
  const v = _parse(text);
  return v === undefined ? null : v;
}

/** Write server value locally. */
export function applyValue(entry, value) {
  if (entry.patch) {  // server keys win; others kept
    const v = value && typeof value === 'object' ? value : {};
    for (const key of entry.keys) if (typeof v[key] === 'string') _lsSet(key, v[key]);
    return;
  }
  if (entry.parts) {
    for (const [part, key] of Object.entries(entry.parts)) {
      const v = value && typeof value === 'object' ? value[part] : undefined;
      _lsSet(key, v === undefined || v === null ? null : JSON.stringify(v));
    }
    return;
  }
  if (value === null || value === undefined) { _lsSet(entry.ls, null); return; }
  _lsSet(entry.ls, entry.raw ? String(value) : JSON.stringify(value));
}

function _put(entry, value, keepalive = false) {
  return _send(entry, value, keepalive).then((status) => status >= 200 && status < 300);
}

/** Upload changes since last sync. */
export function flush(keepalive = false) {
  if (!_started) return;
  for (const entry of MIRROR) {
    if (entry.patch) { _flushPatch(entry, keepalive); continue; }
    const value = localValue(entry);
    const text = JSON.stringify(value);
    if (_synced.get(entry.pref) === text) continue;
    _synced.set(entry.pref, text);
    _put(entry, value, keepalive).then((ok) => { if (!ok) _synced.delete(entry.pref); });
  }
}

/** Patch entry: changed keys only. */
function _flushPatch(entry, keepalive) {
  const patch = {};
  let any = false;
  for (const key of entry.keys) {
    const id = `${entry.pref}\u0000${key}`;
    const text = Storage.get(key);
    if (_synced.get(id) === text) continue;
    patch[key] = text;
    _synced.set(id, text);
    any = true;
  }
  if (!any) return;
  _send(entry, patch, keepalive).then((status) => {
    if (status === 422) {
      // Refused: send parts singly; refused one waits for a change
      const keys = Object.keys(patch);
      if (keys.length > 1) for (const key of keys) _send(entry, { [key]: patch[key] }, keepalive);
    } else if (status < 200 || status >= 300) {
      for (const key of Object.keys(patch)) _synced.delete(`${entry.pref}\u0000${key}`);
    }
  });
}

function _send(entry, value, keepalive) {
  return fetch(`/api/prefs/${entry.pref}`, {
    method: 'PUT', credentials: 'same-origin', keepalive,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ value }),
  }).then((r) => r.status).catch(() => 0);
}

/** First GET after sign-in: server wins; local-only values upload. */
export async function startPrefsMirror() {
  if (_started || window.__outisSignedOut) return;
  let server;
  try {
    const r = await fetch('/api/prefs', { credentials: 'same-origin' });
    if (!r.ok) return;
    server = await r.json();
  } catch (_) { return; }
  if (!server || typeof server !== 'object') return;
  try { await window.__outisUserChecked; } catch (_) {}
  const applied = [];
  for (const entry of MIRROR) {
    if (entry.patch) {
      const sv = server[entry.pref] && typeof server[entry.pref] === 'object' ? server[entry.pref] : {};
      let changed = false;
      for (const key of entry.keys) {
        const has = typeof sv[key] === 'string';
        if (has && Storage.get(key) !== sv[key]) { _lsSet(key, sv[key]); changed = true; }
        _synced.set(`${entry.pref}\u0000${key}`, has ? sv[key] : null);
      }
      if (changed) applied.push(entry.pref);
      continue;
    }
    const has = Object.prototype.hasOwnProperty.call(server, entry.pref) && server[entry.pref] !== null;
    if (has) {
      if (JSON.stringify(localValue(entry)) !== JSON.stringify(server[entry.pref])) {
        applyValue(entry, server[entry.pref]);
        applied.push(entry.pref);
      }
      _synced.set(entry.pref, JSON.stringify(localValue(entry)));
    } else {
      _synced.set(entry.pref, JSON.stringify(null));
    }
  }
  _started = true;
  if (applied.length) {
    try { window.dispatchEvent(new CustomEvent('outis:server-prefs', { detail: { keys: applied } })); } catch (_) {}
  }
  flush();
  _timer = setInterval(() => { if (!document.hidden) flush(); }, FLUSH_MS);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') flush(true); });
  window.addEventListener('pagehide', () => flush(true));
  window.addEventListener('beforeunload', () => flush(true));
}

export function stopPrefsMirror() {
  if (_timer) clearInterval(_timer);
  _timer = null;
}

const prefsMirror = { startPrefsMirror, stopPrefsMirror, flush, localValue, applyValue, MIRROR };
window.prefsMirror = prefsMirror;
export default prefsMirror;
