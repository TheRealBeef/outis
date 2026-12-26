import { invalidateSettings } from '../ui/boot/appConfig.js';

export const SETTINGS_CHANGED = 'outis:settings-changed';
const CHANNEL = 'outis-settings';

let _channel = null;
function _bc() {
  if (_channel || typeof BroadcastChannel !== 'function') return _channel;
  try {
    _channel = new BroadcastChannel(CHANNEL);
    _channel.onmessage = (event) => {
      const data = event && event.data;
      if (!data || !Array.isArray(data.keys)) return;
      invalidateSettings();
      _dispatch(data.keys, data.source || 'tab', true);
    };
  } catch (_) {
    _channel = null;
  }
  return _channel;
}

function _dispatch(keys, source, remote) {
  try {
    document.dispatchEvent(new CustomEvent(SETTINGS_CHANGED, { detail: { keys: [...keys], source, remote } }));
  } catch (_) { /* no DOM */ }
}

/** Announce ``keys`` changed. ``source`` = writer (card id, 'agent', 'reset'...). */
export function emitSettingsChanged(keys, { source = '', remote = false } = {}) {
  const list = Array.isArray(keys) ? keys.filter(k => typeof k === 'string' && k) : [];
  if (!list.length) return;
  invalidateSettings();
  _dispatch(list, source, remote);
  if (!remote) {
    const bc = _bc();
    try { if (bc) bc.postMessage({ keys: list, source }); } catch (_) { /* closed */ }
  }
}

/** Listen for changes; returns unsubscribe. */
export function onSettingsChanged(fn) {
  _bc();
  const handler = (event) => { try { fn(event.detail || { keys: [] }); } catch (e) { console.warn('settings-changed', e); } };
  document.addEventListener(SETTINGS_CHANGED, handler);
  return () => document.removeEventListener(SETTINGS_CHANGED, handler);
}


let _revision = null;
let _timer = null;
let _watchers = 0;
let _pollMs = 15000;
let _denied = false;
let _checkedAt = 0;
let _liveOff = null;
let _live = null;
const FEED_UP_BACKSTOP_MS = 60000;

export function setPollSeconds(seconds) {
  const n = Number(seconds);
  if (Number.isFinite(n) && n >= 2) _pollMs = n * 1000;
}

/** Ask server once which keys changed since last answer. */
export async function checkServerChanges() {
  if (_denied || typeof fetch !== 'function') return;
  if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
  _checkedAt = Date.now();
  try {
    const res = await fetch(`/api/auth/settings/changes?since=${_revision == null ? 0 : _revision}`,
      { credentials: 'same-origin' });
    if (res.status === 401 || res.status === 403) { _denied = true; return; }
    if (!res.ok) return;
    const data = await res.json();
    const first = _revision == null;
    _revision = Number(data.revision) || 0;
    if (first) return;
    if (data.keys === null) emitSettingsChanged(['*'], { source: 'server', remote: true });
    else if (Array.isArray(data.keys) && data.keys.length) emitSettingsChanged(data.keys, { source: 'server', remote: true });
  } catch (_) { /* offline: retry next tick */ }
}

function _tick() {
  const up = !!(_live && _live.connected());
  if (!up || Date.now() - _checkedAt >= FEED_UP_BACKSTOP_MS) checkServerChanges();
}

/** Follow server changes while a card is mounted (`settings` pings + backstop); returns stop function. */
export function watchServerChanges() {
  _watchers += 1;
  if (_watchers === 1) {
    checkServerChanges();
    _timer = setInterval(_tick, _pollMs);
    if (typeof document !== 'undefined') document.addEventListener('visibilitychange', _onVisible);
    import('../ui/live.js').then((live) => {
      if (!_watchers || _liveOff) return;
      _live = live;
      _liveOff = live.subscribe('settings', () => checkServerChanges());
    }).catch(() => { /* no feed: the interval reads */ });
  }
  let stopped = false;
  return () => {
    if (stopped) return;
    stopped = true;
    _watchers = Math.max(0, _watchers - 1);
    if (!_watchers) {
      clearInterval(_timer);
      _timer = null;
      if (_liveOff) { _liveOff(); _liveOff = null; }
      if (typeof document !== 'undefined') document.removeEventListener('visibilitychange', _onVisible);
    }
  };
}

function _onVisible() {
  if (document.visibilityState === 'visible') checkServerChanges();
}

export default { SETTINGS_CHANGED, emitSettingsChanged, onSettingsChanged, watchServerChanges, checkServerChanges };
