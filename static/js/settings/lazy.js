const _waiting = new Map();
let _seq = 0;
let _observer = null;
let _checkQueued = false;

function _panelOf(node) {
  if (!node) return null;
  if (node.dataset && node.dataset.settingsPanel) return node;
  return node.closest ? node.closest('[data-settings-panel]') : null;
}

function _shown(panel) {
  return !(panel.classList && panel.classList.contains('hidden'));
}

function _run(key) {
  const job = _waiting.get(key);
  if (!job) return null;
  _waiting.delete(key);
  try {
    return Promise.resolve(job.fn()).catch(e => console.warn('settings page load', e));
  } catch (e) {
    console.warn('settings page load', e);
    return null;
  }
}

function _check() {
  _checkQueued = false;
  for (const [key, job] of [..._waiting]) {
    if (job.panels.some(p => p.isConnected === false || _shown(p))) _run(key);
  }
  if (!_waiting.size && _observer) { _observer.disconnect(); _observer = null; }
}

function _queueCheck() {
  if (_checkQueued) return;
  _checkQueued = true;
  queueMicrotask(_check);
}

let _eventBound = false;

function _watch(panel) {
  if (!_eventBound && typeof document !== 'undefined' && document.addEventListener) {
    _eventBound = true;
    document.addEventListener('outis:settings-panel-activated', _queueCheck);
  }
  if (_observer || typeof MutationObserver !== 'function') return;
  const root = (panel.closest && panel.closest('#settings-modal')) || panel.parentElement;
  if (!root) return;
  _observer = new MutationObserver(_queueCheck);
  _observer.observe(root, { subtree: true, attributes: true, attributeFilter: ['class'] });
}

/**
 * Run ``fn`` once the Settings page holding ``node`` (or any of ``node`` list) is shown, checked after the
 * current task so an open-to-page settles first. Not inside a page: now. Same ``key`` waiting: kept once.
 * ``fields``: the job draws setting fields (field search and openSetting need it; lists do not).
 */
export function whenPageShown(node, fn, key = null, { fields = false } = {}) {
  const nodes = Array.isArray(node) ? node : [node];
  const panels = nodes.map(_panelOf);
  if (!panels.length || panels.some(p => !p)) { fn(); return; }
  _waiting.set(key || `job-${++_seq}`, { panels, fn, fields });
  _watch(panels[0]);
  _queueCheck();
}

/** Everything still waiting, now (field search reads every page): null if nothing was, else settles when done. */
export function loadAllPages() {
  const keys = [..._waiting.keys()];
  if (!keys.length) return null;
  return Promise.allSettled(keys.map(_run));
}


const FIELD_READS = [
  '/api/auth/settings', '/api/auth/settings/sections', '/api/auth/settings/context-effective',
  '/api/auth/settings/env-sources', '/api/integrations/ticktick/status', '/api/approval-reviews?limit=20',
  '/api/approval-reviews/trust-options', '/api/approval-reviews/patterns', '/api/approval-reviews/sandbox',
  '/api/lookout/settings/meta', '/api/trust/sources', '/api/trust/rules', '/api/model-endpoints',
  '/api/model-hosts/roles', '/api/version', '/api/diagnostics/webexplorer', '/api/diagnostics/prompt-cache',
  '/api/drafts/skips', '/api/prefs/trust_badge',
  '/api/settings/forge/status', '/api/todos/reminders', '/api/personas', '/api/tools',
];
const PRIMED_KEEP_MS = 5000;
const _NULL_BODY = new Set([101, 204, 205, 304]);

let _primed = null;
let _primedTimer = null;
let _realFetch = null;
let _fieldLoad = null;

function _primedKey(input, init) {
  if (!_primed || typeof input !== 'string' && !(input instanceof URL)) return null;
  if (String((init && init.method) || 'GET').toUpperCase() !== 'GET') return null;
  try {
    const url = new URL(String(input), location.href);
    if (url.origin !== location.origin) return null;
    const key = url.pathname + url.search;
    return _primed.has(key) ? key : null;
  } catch (_) {
    return null;
  }
}

function _primedFetch(input, init) {
  const key = _primedKey(input, init);
  if (!key) return _realFetch.apply(window, arguments);
  const hit = _primed.get(key);
  return Promise.resolve(new Response(JSON.stringify(hit.body), {
    status: hit.status, headers: { 'Content-Type': 'application/json' },
  }));
}

function _dropPrimed() {
  _primed = null;
  _primedTimer = null;
  if (_realFetch && window.fetch === _primedFetch) window.fetch = _realFetch;
  _realFetch = null;
}

async function _prime() {
  if (typeof window === 'undefined' || typeof fetch !== 'function' || typeof Response !== 'function') return;
  const urls = FIELD_READS.slice();
  try { urls.push((await import('./pythonPackages.js?v=20261027b9')).packagesListUrl()); } catch (_) {}
  let data = null;
  try {
    const res = await fetch('/api/auth/settings/batch', {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ urls }),
    });
    if (res.ok) data = await res.json();
  } catch (_) { return; }
  const map = new Map();
  for (const [url, hit] of Object.entries((data && data.responses) || {})) {
    if (hit && 'body' in hit && hit.status >= 200 && hit.status < 600 && !_NULL_BODY.has(hit.status)) map.set(url, hit);
  }
  if (!map.size) return;
  if (_primedTimer) clearTimeout(_primedTimer);
  _primed = map;
  if (window.fetch !== _primedFetch) {
    _realFetch = window.fetch;
    window.fetch = _primedFetch;
  }
  _primedTimer = setTimeout(_dropPrimed, PRIMED_KEEP_MS);
}

/** Waiting jobs that draw setting fields (cards), now, their reads in one batch; null if none waited. */
export function loadFieldPages() {
  if (_fieldLoad) return _fieldLoad;
  if (![..._waiting.values()].some(job => job.fields)) return null;
  _fieldLoad = _prime()
    .then(() => {
      const keys = [..._waiting].filter(([, job]) => job.fields).map(([key]) => key);
      return Promise.allSettled(keys.map(_run));
    })
    .finally(() => { _fieldLoad = null; });
  return _fieldLoad;
}
