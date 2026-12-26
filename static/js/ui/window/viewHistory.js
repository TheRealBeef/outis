/** Back / Forward inside a tool window (views on the appHistory.js stack). registerView(key, restore, {isOpen})
 * once per window; key = registry WINDOWS key pushView(key, state) user moved to a new view: one Back step
 * replaceView(key, state) same view, new detail: no step restore(state) redraws that view; null = the window's
 * root (as opened). Return false when it cannot (Back then skips the step); a promise keeps pushes off until it
 * settles (sync restore: 400 ms). State is plain JSON data (ids, tab names). Pushes while restoring, before app
 * start, or with the window shut are not steps (they only set the current view). Same state twice = no step. No
 * imports: node-loaded feature modules stay clean. */

const RESTORE_GRACE_MS = 400;
const PROMISE_GRACE_MS = 50;

const _views = new Map();
const _cur = new Map();
const _restoring = new Map();

function _hist() { return typeof window !== 'undefined' ? window.appHistory : null; }

function _norm(state) {
  if (state == null) return null;
  try { return JSON.parse(JSON.stringify(state)); } catch (_) { return null; }
}

export function sameView(a, b) {
  try { return JSON.stringify(a ?? null) === JSON.stringify(b ?? null); } catch (_) { return false; }
}

export function registerView(key, restore, opts = {}) {
  if (!key || typeof restore !== 'function') return;
  _views.set(key, { restore, isOpen: typeof opts.isOpen === 'function' ? opts.isOpen : null });
}

export function isRestoring(key) { return (_restoring.get(key) || 0) > 0; }

export function currentView(key) { return _cur.has(key) ? _cur.get(key) : null; }

/** Record a view change; restore fn may be passed here instead of registerView. */
export function pushView(key, state, restore) {
  if (!key) return false;
  if (typeof restore === 'function' && !_views.has(key)) registerView(key, restore);
  const to = _norm(state);
  const from = currentView(key);
  _cur.set(key, to);
  if (isRestoring(key) || sameView(from, to)) return false;
  const h = _hist();
  return h?.pushStep ? h.pushStep({ kind: 'view', key, from, to }) : false;
}

/** Update current view without a step (current Back step keeps pointing here). */
export function replaceView(key, state) {
  if (!key) return;
  const to = _norm(state);
  _cur.set(key, to);
  if (isRestoring(key)) return;
  _hist()?.replaceTopView?.(key, to);
}


/** Window shut: next open starts at its root. */
export function resetView(key) { _cur.delete(key); }

export function viewOpen(key, fallback) {
  const v = _views.get(key);
  if (!v) return false;
  if (v.isOpen) { try { return !!v.isOpen(); } catch (_) { return false; } }
  return fallback ? fallback(key) : true;
}

/** Show `state` in window `key`; false when not shown. */
export function restoreView(key, state) {
  const v = _views.get(key);
  if (!v) return false;
  _cur.set(key, state ?? null);
  _restoring.set(key, (_restoring.get(key) || 0) + 1);
  const done = (ms) => setTimeout(() => {
    const n = (_restoring.get(key) || 1) - 1;
    if (n > 0) _restoring.set(key, n); else _restoring.delete(key);
  }, ms);
  let out;
  try { out = v.restore(state ?? null); } catch (e) { done(0); console.warn('viewHistory', key, e); return false; }
  if (out && typeof out.then === 'function') {
    const settle = () => done(PROMISE_GRACE_MS);
    out.then(settle, settle);
    return true;
  }
  done(RESTORE_GRACE_MS);
  return out !== false;
}

if (typeof window !== 'undefined') {
  window.viewHistory = { registerView, pushView, replaceView, currentView, isRestoring };
}
