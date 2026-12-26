const LOADER_ID = 'app-loader';
const SESSION_BOOTSTRAP_ROW_ID = 'session-list-loading';

const ROUTES_NEEDING_SESSIONS = new Set(['/email']);

let _routeOpener = null;
let _routeOpenerNeedsSessions = false;

function _loader() {
  return document.getElementById(LOADER_ID);
}

/** Run `fn` after the next paint has committed (two animation frames). */
export function afterNextPaint(fn) {
  requestAnimationFrame(() => requestAnimationFrame(fn));
}

function _makeLoaderInert(loader) {
  if (!loader || loader.dataset.shellRevealed === 'true') return;
  loader.dataset.shellRevealed = 'true';
  loader.setAttribute('aria-hidden', 'true');
  loader.style.pointerEvents = 'none';
  loader.style.opacity = '0';
  try { window.__outisLoaderWaveStop?.(); } catch (_) {}
}

/** Reveal shell after one paint. */
export function revealApplicationShellAfterPaint() {
  const loader = _loader();
  if (!loader || loader.dataset.shellRevealScheduled === 'true') return;
  loader.dataset.shellRevealScheduled = 'true';
  afterNextPaint(() => _makeLoaderInert(_loader()));
}

/** Retire the loader node for good. Safe to call after a reveal. */
export function removeApplicationLoader() {
  const loader = _loader();
  if (!loader) return;
  _makeLoaderInert(loader);
  setTimeout(() => loader.remove(), 300);
}

/** Bootstrap row -> failure row, after renderer frame so late success wins. */
export function markSessionListUnavailableIfStillBootstrapping() {
  afterNextPaint(() => {
    const row = document.getElementById(SESSION_BOOTSTRAP_ROW_ID);
    if (!row) return;
    const status = row.querySelector('[data-session-list-status]') || row;
    status.textContent = 'Chats unavailable';
  });
}

/** True when `path`'s route opener reads the hydrated session list. */
export function routeNeedsSessionData(path) {
  return ROUTES_NEEDING_SESSIONS.has(path);
}

/** Stash URL route opener; handler modules not wired yet. */
export function deferRouteOpener(path, opener) {
  if (!opener) return;
  _routeOpener = opener;
  _routeOpenerNeedsSessions = routeNeedsSessionData(path);
}

/**
* Fire deferred route opener once its data ready; called after wiring and after hydration.
* @returns {boolean} whether an opener ran.
*/
export function runDeferredRouteOpener({ sessionsSettled = false } = {}) {
  if (!_routeOpener) return false;
  if (_routeOpenerNeedsSessions && !sessionsSettled) return false;
  const opener = _routeOpener;
  _routeOpener = null;
  _routeOpenerNeedsSessions = false;
  try { opener(); } catch (e) { console.warn('route opener failed:', e); }
  return true;
}

/**
* Drive session hydration and what settles on it.
* @param {(() => Promise<boolean>)|null} loadSessions — true once list loaded; null = module failed.
*/
export function settleSessionHydration(loadSessions) {
  const settle = (succeeded) => {
    if (!succeeded) {
      markSessionListUnavailableIfStillBootstrapping();
      // Unrelated caller never releases stale startup opener.
      _routeOpener = null;
      _routeOpenerNeedsSessions = false;
    }
    removeApplicationLoader();
    if (succeeded) runDeferredRouteOpener({ sessionsSettled: true });
    return succeeded;
  };
  if (!loadSessions) {
    return Promise.resolve(settle(false));
  }
  let pending;
  try {
    pending = loadSessions();
  } catch (e) {
    console.warn('loadSessions error:', e);
    return Promise.resolve(settle(false));
  }
  return Promise.resolve(pending)
    .then(result => settle(result === true))
    .catch(e => {
      console.warn('loadSessions error:', e);
      return settle(false);
    });
}
