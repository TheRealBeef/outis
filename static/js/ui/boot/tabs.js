import Storage from './storage.js';
const CHANNEL = 'outis-tabs';
const BEAT_MS = 2000;
const PEER_TTL_MS = 6000;
const SETTLE_MS = 400;
const ONCE_KEY = 'outis-once';
const ONCE_KEEP_MS = 10 * 60 * 1000;

function _newId() {
  try { if (crypto.randomUUID) return crypto.randomUUID().replace(/-/g, '').slice(0, 16); } catch (_) { /* old browser */ }
  return Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
}

export const tabId = _newId();
const _born = Date.now();
const _peers = new Map();
const _topics = new Map();
const _leaderFns = new Set();
const _peerFns = new Set();
let _bc = null;
let _settled = false;
let _leader = false;
let _leaderId = '';
let _wants = false;

function _visible() {
  return typeof document === 'undefined' || document.visibilityState !== 'hidden';
}

function _post(msg) {
  if (!_bc) return;
  try { _bc.postMessage(msg); } catch (_) { /* closed */ }
}

function _beat(t = 'beat') {
  _post({ t, id: tabId, born: _born, visible: _visible(), wants: _wants });
}

function _prune() {
  const now = Date.now();
  let gone = false;
  for (const [id, p] of _peers) if (now - p.seen > PEER_TTL_MS) { _peers.delete(id); gone = true; }
  if (gone) queueMicrotask(_peersChanged);
}

function _elect() {
  if (!_settled) return;
  _prune();
  let best = _visible() ? { id: tabId, born: _born } : null;
  for (const [id, p] of _peers) {
    if (!p.visible) continue;
    if (!best || p.born < best.born || (p.born === best.born && id < best.id)) best = { id, born: p.born };
  }
  const id = best ? best.id : '';
  const lead = id === tabId;
  const changed = id !== _leaderId;
  _leaderId = id;
  if (lead !== _leader || changed) {
    _leader = lead;
    for (const fn of [..._leaderFns]) {
      try { fn(lead, id); } catch (err) { console.warn('[tabs] leader listener', err); }
    }
  }
}

function _peersChanged() {
  for (const fn of [..._peerFns]) {
    try { fn(); } catch (err) { console.warn('[tabs] peers listener', err); }
  }
}

function _onMessage(e) {
  const m = e && e.data;
  if (!m || typeof m !== 'object' || m.id === tabId) return;
  if (m.t === 'bye') { _peers.delete(m.id); _elect(); _peersChanged(); return; }
  if (m.t === 'beat' || m.t === 'hello') {
    const prev = _peers.get(m.id);
    const next = { born: Number(m.born) || 0, visible: !!m.visible, wants: !!m.wants, seen: Date.now() };
    _peers.set(m.id, next);
    if (m.t === 'hello') _beat();
    _elect();
    if (!prev || prev.visible !== next.visible || prev.wants !== next.wants) _peersChanged();
    return;
  }
  if (m.t === 'msg' && typeof m.topic === 'string') {
    for (const fn of [...(_topics.get(m.topic) || [])]) {
      try { fn(m.data, m.id); } catch (err) { console.warn('[tabs]', m.topic, err); }
    }
  }
}

function _start() {
  if (typeof BroadcastChannel === 'function') {
    try { _bc = new BroadcastChannel(CHANNEL); _bc.onmessage = _onMessage; } catch (_) { _bc = null; }
  }
  _beat('hello');
  setTimeout(() => { _settled = true; _elect(); }, _bc ? SETTLE_MS : 0);
  setInterval(() => { _beat(); _elect(); }, BEAT_MS);
  document.addEventListener('visibilitychange', () => { _beat(); _elect(); });
  window.addEventListener('pagehide', () => { _post({ t: 'bye', id: tabId }); });
  window.addEventListener('pageshow', (e) => { if (e.persisted) { _beat('hello'); _elect(); } });
}

/** This tab leads (holds the shared live feed). */
export function isLeader() { return _leader; }

/** Election done (first SETTLE_MS passed). */
export function settled() { return _settled; }

/** Leader tab id ('' = no visible tab). */
export function leaderId() { return _leaderId; }

/** fn(isLeader, leaderId) on each change; returns remover. */
export function onLeader(fn) {
  _leaderFns.add(fn);
  return () => _leaderFns.delete(fn);
}

/** fn() when a peer comes, goes or changes visible / wants; returns remover. */
export function onPeers(fn) {
  _peerFns.add(fn);
  return () => _peerFns.delete(fn);
}

/** This tab wants the live feed (sent in beats). */
export function setWants(on) {
  const v = !!on;
  if (v === _wants) return;
  _wants = v;
  _beat();
}

/** Some visible tab (this one included) wants the live feed. */
export function anyWants() {
  _prune();
  if (_wants) return true;
  for (const p of _peers.values()) if (p.visible && p.wants) return true;
  return false;
}

/** Other open tabs of this browser (live peers). */
export function peerCount() { _prune(); return _peers.size; }

/** Message to the other tabs. */
export function send(topic, data) { _post({ t: 'msg', id: tabId, topic, data }); }

/** fn(data, fromTabId) for `topic` messages from other tabs; returns remover. */
export function listen(topic, fn) {
  if (!_topics.has(topic)) _topics.set(topic, new Set());
  _topics.get(topic).add(fn);
  return () => { const s = _topics.get(topic); if (s) s.delete(fn); };
}

function _claim(key, ms) {
  const now = Date.now();
  let map = Storage.getJSON(ONCE_KEY, {}) || {};
  const last = Number(map[key]) || 0;
  if (now - last < ms) return false;
  for (const k of Object.keys(map)) if (now - (Number(map[k]) || 0) > ONCE_KEEP_MS) delete map[k];
  map[key] = now;
  Storage.setJSON(ONCE_KEY, map);
  return true;
}

/** True for the first tab of this browser to claim `key` within `ms` (Web Lock when there is one). */
export async function once(key, ms) {
  const k = String(key || '');
  if (!k) return true;
  try {
    if (navigator.locks && navigator.locks.request) return !!(await navigator.locks.request(ONCE_KEY, () => _claim(k, ms)));
  } catch (_) { /* no locks here */ }
  return _claim(k, ms);
}

const UPDATE_TOAST_MS = 30000;
function _watchWorker() {
  const sw = typeof navigator !== 'undefined' ? navigator.serviceWorker : null;
  if (!sw || !sw.addEventListener) return;
  let had = !!sw.controller;
  sw.addEventListener('controllerchange', () => {
    if (!had) { had = true; return; }
    try {
      window.uiModule?.showToast?.('The app was updated. Reload this tab to use the new version.', {
        action: 'Reload', onAction: () => window.location.reload(), duration: UPDATE_TOAST_MS, source: 'App', history: false,
      });
    } catch (_) { /* no toast */ }
  });
}

if (typeof window !== 'undefined' && typeof document !== 'undefined') { _start(); _watchWorker(); }

const tabs = { tabId, isLeader, settled, leaderId, onLeader, onPeers, setWants, anyWants, peerCount, send, listen, once };
if (typeof window !== 'undefined') window.outisTabs = tabs;
export default tabs;
