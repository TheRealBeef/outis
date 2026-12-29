/** lazy-load stand-ins for big window modules. Before load: state queries answer "closed", close / clear no-op,
 * other calls load then run in call order (return promise). Also on window.<name>. */

import uiModule, { styledDialog } from '../widgets/ui.js?v=20261027b9';
import { errorHtml, loadingHtml } from '../widgets/panelStates.js';
import { KEYS, session } from './storage.js';
import '../widgets/newSince.js';
import { windowByKey, openWindow, registerOpener } from '../window/registry.js';
import Storage from './storage.js';
import { lazyOpen } from './lazyOpen.js';
import { openSettingsPage } from '../../settings/toolSettings.js';

export { lazyOpen };

const _bootHash = typeof window !== 'undefined' ? (window.location.hash || '') : '';

const _no = () => false;
const _null = () => null;
const _noop = () => {};
const _resolvedFalse = () => Promise.resolve(false);

const _HERE = import.meta.url;
const _HERE_DIR = new URL('../../', _HERE).href;
const _BOOT_AT = typeof performance !== 'undefined' ? performance.now() : 0;
const _loads = new Map();
const _failures = new Map();
const _rescued = new Map();
const _failedUrls = new Set();
const _bootGood = new Set();
const _staticDeps = new Map();
let _fetchWatch = null;

function _plain(href) {
  try { const u = new URL(href); if (!u.searchParams.has('h')) return href; u.searchParams.delete('h'); return u.href; }
  catch (_) { return href; }
}

function _withRetry(href, n) {
  const url = new URL(href);
  url.searchParams.set('retry', String(n));
  return url.href;
}

function _withoutRetry(href) {
  const url = new URL(href);
  url.searchParams.delete('retry');
  return url.href;
}

function _noteFetches(entries) {
  for (const e of entries || []) {
    const status = e.responseStatus;
    if (typeof status !== 'number' || e.initiatorType === 'fetch' || e.initiatorType === 'xmlhttprequest') continue;
    try {
      const url = new URL(e.name);
      if (url.origin !== location.origin || !url.pathname.endsWith('.js')) continue;
    } catch (_) { continue; }
    const plain = _withoutRetry(_plain(e.name));
    if (status !== 0 && status < 400) {
      if (e.startTime < _BOOT_AT && !e.name.includes('retry=')) _bootGood.add(plain);
    } else {
      _failedUrls.add(plain);
    }
  }
}
try {
  _fetchWatch = new PerformanceObserver((list) => _noteFetches(list.getEntries()));
  _fetchWatch.observe({ type: 'resource', buffered: true });
} catch (_) { _fetchWatch = null; }

function _takeRecords() {
  if (_fetchWatch) { try { _noteFetches(_fetchWatch.takeRecords()); } catch (_) {} }
}

const _STATIC_RE = /\b(?:import|export)\b(?!\s*\()[^'";()]*?\bfrom\s*(['"])(\.{1,2}\/[^'"\n]+|\/[^'"\n]+)\1|\bimport\s*(['"])(\.{1,2}\/[^'"\n]+|\/[^'"\n]+)\3/g;
function _depsOf(url) {
  if (!_staticDeps.has(url)) {
    _staticDeps.set(url, fetch(url, { credentials: 'same-origin' }).then(async (res) => {
      if (!res.ok) { _staticDeps.delete(url); return []; }
      const out = new Set();
      for (const m of (await res.text()).matchAll(_STATIC_RE)) {
        try { out.add(new URL(m[2] || m[4], url).href); } catch (_) {}
      }
      return [...out].filter(u => u.startsWith(_HERE_DIR));
    }).catch(() => { _staticDeps.delete(url); return []; }));
  }
  return _staticDeps.get(url);
}

/** Static graph below `root` (boot modules not entered): URL -> deps. */
async function _crawl(root) {
  const graph = new Map();
  let level = [root];
  while (level.length) {
    level.forEach(u => graph.set(u, []));
    const deps = await Promise.all(level.map(_depsOf));
    const next = new Set();
    level.forEach((u, i) => {
      graph.set(u, deps[i]);
      for (const d of deps[i]) if (!graph.has(d) && !_bootGood.has(d)) next.add(d);
    });
    level = [...next];
  }
  return graph;
}

/** Modules of `graph` that reach a failed URL (themselves included). */
function _poisoned(graph) {
  const bad = new Set([...graph.keys()].filter(u => _failedUrls.has(u)));
  let grew = true;
  while (grew) {
    grew = false;
    for (const [u, deps] of graph) {
      if (!bad.has(u) && deps.some(d => bad.has(d))) { bad.add(u); grew = true; }
    }
  }
  return bad;
}

function _addImportScopes(scopes) {
  if (!Object.keys(scopes).length || !(HTMLScriptElement.supports?.('importmap'))) return;
  const s = document.createElement('script');
  s.type = 'importmap';
  const nonce = document.querySelector('script[nonce]')?.nonce;
  if (nonce) s.nonce = nonce;
  s.textContent = JSON.stringify({ scopes });
  document.head.appendChild(s);
}

/** Try `n` of `base`: poisoned part of its graph mapped to fresh URLs; returns the entry's URL and the map. */
async function _freshUrl(base, n) {
  _takeRecords();
  let graph = await _crawl(base);
  let bad = _poisoned(graph);
  for (let i = 0; i < 10 && bad.size === 0; i += 1) {
    await new Promise(r => setTimeout(r, 50));
    _takeRecords();
    bad = _poisoned(graph);
  }
  if (bad.size === 0) bad = new Set(graph.keys());
  bad.add(base);
  const target = (u) => _rescued.get(u) || _withRetry(u, n);
  const scopes = {};
  for (const u of bad) {
    if (_rescued.has(u)) continue;
    const deps = graph.get(u) || [];
    const map = {};
    for (const d of deps) if (bad.has(d) || _rescued.has(d)) map[d] = target(d);
    if (Object.keys(map).length) scopes[_withRetry(u, n)] = map;
  }
  _addImportScopes(scopes);
  return { href: _withRetry(base, n), moved: [...bad].filter(u => !_rescued.has(u)) };
}

/** import() module (?v= included); relative specifiers resolve against this file, other modules pass
 * `new URL(spec, import.meta.url).href`. Fresh URLs after failure. Exported for tests. */
export function importFresh(specifier) {
  if (_loads.has(specifier)) return _loads.get(specifier);
  const n = _failures.get(specifier) || 0;
  const base = new URL(specifier, _HERE).href;
  const rescued = n ? null : _rescued.get(base);
  const ready = rescued ? Promise.resolve({ href: rescued, moved: [] })
    : n ? _freshUrl(base, n) : Promise.resolve({ href: base, moved: [] });
  const p = ready.then(({ href, moved }) => import(href).then((mod) => {
    for (const u of moved) if (!_rescued.has(u)) _rescued.set(u, _withRetry(u, n));
    return mod;
  })).catch((err) => {
    _loads.delete(specifier);
    _failures.set(specifier, n + 1);
    throw err;
  });
  _loads.set(specifier, p);
  return p;
}

/** importFresh with one retry, for modules without stand-in. */
export function importRetry(specifier) {
  return importFresh(specifier).catch(() => importFresh(specifier));
}

const _failureDialogs = new Map();
const _failureText = (label) => `Couldn't load ${label}. Reload to retry.`;

function _markReported(err) {
  if (err && typeof err === 'object') { try { err.lazyReported = true; } catch (_) {} }
}
if (typeof window !== 'undefined') {
  window.addEventListener('unhandledrejection', (e) => {
    if (e.reason && e.reason.lazyReported) e.preventDefault();
  });
}

function _wireReload(root) {
  root?.querySelectorAll?.('[data-lazy-reload]').forEach((b) => {
    b.addEventListener('click', () => window.location.reload());
  });
}

/** Show window load failure: error line in `host`, else small window; `notice: 'toast'` = toast. Exported for tests. */
export function reportLoadFailure(label, { host = null, notice = 'window' } = {}) {
  const toast = () => {
    try {
      uiModule?.showToast?.(_failureText(label), {
        action: 'Reload', onAction: () => window.location.reload(), duration: 10000, toastClass: 'error',
      });
    } catch (_) {}
  };
  if (notice === 'toast') { toast(); return; }
  try {
    const html = errorHtml({ text: _failureText(label), action: { label: 'Reload', data: { lazyReload: '1' } } });
    if (host && host.isConnected) {
      host.querySelectorAll(':scope > .lazy-load-state').forEach(n => n.remove());
      const line = document.createElement('div');
      line.className = 'lazy-load-state';
      line.innerHTML = html;
      host.appendChild(line);
      _wireReload(line);
      return;
    }
    const open = _failureDialogs.get(label);
    if (open?.isOpen()) return;
    const slug = String(label).toLowerCase().replace(/[^a-z0-9]+/g, '-');
    const dlg = styledDialog({
      id: `lazy-error-${slug}`, title: label, body: html, closeButton: true, className: 'small-dialog lazy-error-dialog',
      onClose: () => _failureDialogs.delete(label),
    });
    _wireReload(dlg.body);
    _failureDialogs.set(label, dlg);
  } catch (err) {
    console.error('[lazy] could not show the load failure', err);
    toast();
  }
}

/** Loading line in host pane; returns remover. */
function _showLoading(host, label) {
  if (!host || !host.isConnected) return _noop;
  host.querySelectorAll(':scope > .lazy-load-state').forEach(n => n.remove());
  const line = document.createElement('div');
  line.className = 'lazy-load-state';
  line.innerHTML = loadingHtml(`Loading ${label}…`);
  host.appendChild(line);
  return () => line.remove();
}

/**
 * Build stand-in. Exported for tests.
 * @param {object} spec
 * @param {string} spec.label    window name for failure line
 * @param {() => Promise<object>} spec.load  real module (via importFresh)
 * @param {string[]} spec.methods  real module's public names
 * @param {object} [spec.idle]   state query -> value / fn while unloaded
 * @param {string[]} [spec.noops] close / clear calls: no-op unloaded, queued once loading
 * @param {() => object|null} [spec.peek]  real module if loaded elsewhere
 * @param {(name: string, args: any[]) => Element|null} [spec.hostOf]  pane for loading / failure line
 * @param {'window'|'toast'} [spec.notice]  failure display
 * @param {object} [spec.labels]  method -> window name for failures
 */
export function lazyModule({ label, load, methods, idle = {}, noops = [], peek = null, hostOf = null, notice = 'window', labels = {} }) {
  let real = null;
  let loading = null;
  let pending = 0;
  let failHost = null;
  let failLabel = null;

  const current = () => {
    if (!real && peek) {
      const seen = peek();
      if (seen) real = seen;
    }
    return real;
  };

  const ensure = (opts) => {
    if (current()) return Promise.resolve(real);
    if (opts && opts.label) failLabel = opts.label;
    if (!loading) {
      const attempt = () => Promise.resolve().then(load);
      loading = attempt().catch((err) => {
        console.warn(`[lazy] ${label} failed to load; trying a fresh URL`, err);
        return attempt();
      }).then((mod) => {
        real = mod;
        failHost = null;
        failLabel = null;
        return mod;
      }).catch((err) => {
        loading = null;
        console.error(`[lazy] ${label} failed to load`, err);
        reportLoadFailure(failLabel || label, { host: failHost, notice });
        failHost = null;
        failLabel = null;
        _markReported(err);
        throw err;
      });
    }
    return loading;
  };

  const deferred = (name) => (...args) => {
    pending += 1;
    let done = _noop;
    if (hostOf && !current()) {
      const host = hostOf(name, args);
      if (host) { failHost = host; done = _showLoading(host, label); }
    }
    return ensure({ label: labels[name] }).then(
      (mod) => { done(); pending -= 1; const fn = mod[name]; return typeof fn === 'function' ? fn(...args) : fn; },
      (err) => { pending -= 1; throw err; },
    );
  };

  const noopSet = new Set(noops);
  const facade = {};
  for (const name of methods) {
    Object.defineProperty(facade, name, {
      enumerable: true,
      get() {
        const mod = current();
        const query = Object.prototype.hasOwnProperty.call(idle, name);
        if (mod && (pending === 0 || query)) return mod[name];
        if (!mod && query) return idle[name];
        if (!mod && !loading && noopSet.has(name)) return _noop;
        return deferred(name);
      },
    });
  }
  Object.defineProperty(facade, '__lazyLoad', { value: ensure });
  Object.defineProperty(facade, '__lazyLoaded', { get: () => !!current() });
  Object.defineProperty(facade, '__lazyMethods', { value: Object.freeze([...methods]) });
  return facade;
}

const _loadDocument = () => importFresh('../../documents/index.js?v=20261027b9').then(m => m.default);

export const documentModule = lazyModule({
  label: 'Documents',
  load: _loadDocument,
  peek: () => (window.documentModule && !window.documentModule.__lazyLoad ? window.documentModule : null),
  methods: [
    'init', 'openPanel', 'closePanel', 'createDocument', 'newDocument', 'loadDocument',
    'openDocumentAtPage', 'setPendingPdfPage',
    'injectFreshDoc', 'replaceEmailReplyBody', 'ensureEmailDraftEnvelope', 'openEmailDraft',
    'generateEmailReply', 'ensurePaneMounted', 'loadSessionDocs', 'ensureDocPanel', 'saveDocument',
    'handleDocUpdate', 'handleDocSuggestions', 'streamDocOpen', 'streamDocDelta', 'streamDocFinalize',
    'isPanelOpen', 'hasTextSelection', 'enterDiffMode', 'exitDiffMode', 'isDiffModeActive', 'getCurrentDocId',
    'getChatDocumentId', 'getActiveEmailComposerContext', 'focusEmailReplyBody',
    'moveActiveDocumentToCurrentChat', 'moveActiveDocumentToNewChat', 'openInLibraryHost',
    'closeLibraryHost', 'isLibraryHostOpen', 'workInChat', 'moveDocumentToChat', 'findEmailDocId',
    'getSelectionContext', 'restoreSelectionReference', 'clearSelection', 'clearAll', 'openLibrary',
    'closeLibrary', 'isLibraryOpen',
  ],
  idle: {
    init: _noop,
    isPanelOpen: _no, hasTextSelection: _no, isDiffModeActive: _no, isLibraryHostOpen: _no, isLibraryOpen: _no,
    getCurrentDocId: _null, getChatDocumentId: _null, getActiveEmailComposerContext: _null,
    findEmailDocId: _null, getSelectionContext: _null,
  },
  noops: ['closePanel', 'exitDiffMode', 'closeLibraryHost', 'clearSelection', 'clearAll', 'closeLibrary',
    'focusEmailReplyBody', 'streamDocFinalize'],
  labels: { openLibrary: 'Library', openInLibraryHost: 'Library' },
});

export const libraryModule = lazyModule({
  label: 'Library',
  load: () => _loadDocument().then(() => importFresh('../../vault/libraryWiki.js')).then(m => m.default),
  peek: () => (window.libraryModule && !window.libraryModule.__lazyLoad ? window.libraryModule : null),
  methods: ['openPage', 'filterTag', 'openDaily', 'openGraph', 'openWiki', 'openFromHash', 'trackRun', 'openDocument'],
  idle: { openDocument: _no },
});

let _galleryReal = null;
export const galleryModule = lazyModule({
  label: 'Gallery',
  load: () => importFresh('../../gallery/index.js?v=20261027b9').then(m => { _galleryReal = m.default; return m.default; }),
  peek: () => _galleryReal,
  methods: ['openGallery', 'openGalleryImage', 'openGalleryAlbum', 'closeGallery', 'isGalleryOpen',
    'openStudio', 'closeStudio', 'isStudioOpen', 'mountPhotos', 'unmountPhotos', 'openInEditor', 'openInStudio'],
  idle: { isGalleryOpen: _no, isStudioOpen: _no },
  noops: ['closeGallery', 'closeStudio', 'unmountPhotos'],
});

export const adminModule = lazyModule({
  label: 'Settings',
  load: () => importFresh('../../settings/admin.js?v=20261027b9').then(m => m.default),
  methods: ['open', 'close', '_initData', '_initialized'],
  idle: { _initialized: false },
  noops: ['close'],
});

export const calendarModule = lazyModule({
  label: 'Calendar',
  load: () => importFresh('../../tasks/calendar.js?v=20261027b9').then(m => m.default),
  methods: ['openCalendar', 'openCalendarTo', 'openCalendarView', 'closeCalendar', 'isCalendarOpen',
    'mountCalendarView', 'unmountCalendarView', 'showCalendarState'],
  idle: { isCalendarOpen: _no },
  noops: ['closeCalendar', 'unmountCalendarView'],
  hostOf: (name, args) => (name === 'mountCalendarView' ? args[0] || null : null),
});

const _EMAIL_LIBRARY = '../../mail/index.js';
let _emailConfig = null;
/** Config handed to initEmailLibrary before library loaded. */
export const emailLibraryConfig = () => _emailConfig;
export const emailLibrary = lazyModule({
  label: 'Email',
  load: () => importFresh(_EMAIL_LIBRARY),
  methods: ['initEmailLibrary', 'openEmailLibrary', 'closeEmailLibrary', 'isOpen', 'refreshEmailLibrary',
    'prewarmEmailLibrary', 'prewarmUnreadEmails', 'openEmailFromTool', 'mountEmailSettings',
    'openEmailLibrarySettings', '_openCalendarEventFromEmail', '_showEmailDeleteOverlay'],
  idle: {
    initEmailLibrary: (config) => {
      _emailConfig = config;
      if (_loads.has(_EMAIL_LIBRARY)) _loads.get(_EMAIL_LIBRARY).then(m => m.initEmailLibrary(config), _noop);
    },
    isOpen: _no,
    refreshEmailLibrary: _resolvedFalse, prewarmEmailLibrary: _resolvedFalse, prewarmUnreadEmails: _resolvedFalse,
  },
  noops: ['closeEmailLibrary'],
});

let _slashDeps = null;
export const loadSlashCommands = () => importFresh('../../chat/slashCommands.js?v=20261027b9').then((m) => {
  if (_slashDeps) m.initSlashCommands(_slashDeps);
  return m;
});
export const slashCommands = lazyModule({
  label: 'Slash commands',
  notice: 'toast',
  load: loadSlashCommands,
  methods: ['initSlashCommands', 'isCommand', 'handleSlashCommand', 'slashReply', 'typewriterReply', 'typewriterInto', 'COMMANDS'],
  idle: {
    initSlashCommands: (deps) => { _slashDeps = deps; },
    isCommand: (str) => typeof str === 'string' && (str.startsWith('/') || str.startsWith('!')),
  },
});

const _byName = {
  document: documentModule, library: libraryModule, gallery: galleryModule, calendar: calendarModule, email: emailLibrary,
};
/** Loaded module behind stand-in; `label` = window user opened, for failures. */
export function loaded(name, { label = null } = {}) {
  const standIn = _byName[name];
  return standIn ? standIn.__lazyLoad({ label }) : Promise.reject(new Error(`no lazy module ${name}`));
}

if (typeof window !== 'undefined') {
  if (!window.documentModule) window.documentModule = documentModule;
  if (!window.libraryModule) window.libraryModule = libraryModule;
  if (!window.adminModule) window.adminModule = adminModule;
}

/** Startup: load only deep link / open doc pane / Gallery edit targets. */
export function startLazyModules({ sessionId = null } = {}) {
  const hash = window.location.hash || '';
  let docOpen = !!(sessionId && Storage.getBool('outis-doc-open-' + sessionId));
  const docLink = (h) => /^#document-/.test(h) || /^#open=library(?:&|$)/.test(h);
  if (docOpen) documentModule.loadSessionDocs(sessionId);
  else if (docLink(hash)) documentModule.__lazyLoad().catch(_noop);
  window.addEventListener('hashchange', () => {
    if (!documentModule.__lazyLoaded && docLink(window.location.hash || '')) documentModule.__lazyLoad().catch(_noop);
  });
  openFromHash(_bootHash);
  window.addEventListener('hashchange', () => openFromHash(window.location.hash || ''));
  wireVaultOpener();
  wireModelSettingsOpener();
  if (session.get(KEYS.GALLERY_ACTIVE_EDITOR)) galleryModule.__lazyLoad().catch(_noop);
}

let _vaultOpenerWired = false;

function _openVaultWindow() {
  const settings = document.getElementById('settings-modal');
  if (settings && !settings.classList.contains('hidden')) settings.querySelector('.close-btn')?.click();
  importFresh('../../trust/keyVault.js').catch(() => importFresh('../../trust/keyVault.js')).then(m => m.openVault()).catch((err) => {
    console.warn('[lazy] Vault failed to load', err);
    reportLoadFailure('Keys', { notice: 'toast' });
  });
}

/** Open Vault (#vault-open-btn on Security > Vault, drawn with its card) loads keyVault.js on first use and
 * closes Settings; /open vault works before that card exists. Idempotent. */
export function wireVaultOpener() {
  if (_vaultOpenerWired || typeof document === 'undefined') return;
  _vaultOpenerWired = true;
  document.addEventListener('click', (e) => {
    if (e.target?.closest?.('#vault-open-btn')) _openVaultWindow();
  });
  registerOpener('vault', _openVaultWindow);
}

let _modelsOpenerWired = false;

function _modelsWindow(fn) {
  importFresh('../../models/settings.js').then(fn).catch((err) => {
    console.error('[lazy] Models window failed to load', err);
    reportLoadFailure('the Models window', { notice: 'toast' });
  });
}

/** Models window opener (registry `model_settings`; opens at the chat's model); Settings > Hosts'
 * `[data-open-models-window]` link opens it. Loads models/settings.js on first use. */
export function wireModelSettingsOpener() {
  if (typeof document === 'undefined') return;
  if (_modelsOpenerWired) return;
  _modelsOpenerWired = true;
  document.addEventListener('click', (e) => {
    const link = e.target?.closest?.('[data-open-models-window]');
    if (!link) return;
    e.preventDefault();
    _modelsWindow(m => m.openModelSettingsForChat());
  });
  registerOpener('model_settings', ({ toggle } = {}) => _modelsWindow(m => (toggle ? m.toggleModelSettings() : m.openModelSettingsForChat())));
}

export const DELETED_TEXT = 'This was deleted.';
function _sayIfGone(url) {
  fetch(url, { credentials: 'same-origin' })
    .then((res) => { if (res.status === 404) uiModule?.showToast?.(DELETED_TEXT, { kind: 'warning' }); })
    .catch(_noop);
}

/** Open page / window a hash names; true when it named one. Exported for tests. */
export function openFromHash(hash) {
  const rec = String(hash || '').match(/^#open=(automation|project|research):([^&]+)$/);
  if (rec) {
    if (rec[1] === 'automation') return openFromHash(`#automation-${rec[2]}`);
    if (rec[1] === 'project') return openFromHash(`#open=projects&id=${rec[2]}`);
    return openFromHash(`#research-${rec[2]}`);
  }
  const item = String(hash || '').match(/^#open=(memory|entity):([^&]+)$/);
  if (item) {
    let id = item[2];
    try { id = decodeURIComponent(id); } catch (_) {}
    window.dispatchEvent(new CustomEvent(`outis:open-${item[1]}`, { detail: { id } }));
    try { window.toolWindows?.focus?.(item[1] === 'memory' ? 'memory' : 'entities'); } catch (_) { /* not open yet */ }
    return true;
  }
  const research = String(hash || '').match(/^#research-([^&]+)$/);
  if (research) {
    let id = research[1];
    try { id = decodeURIComponent(id); } catch (_) {}
    const topic = /^rp-[0-9a-f]{16}$/.test(id);
    importFresh('../../research/panel.js?v=20261027b9')
      .then((m) => (topic ? (m.openProject || m.default?.openProject) : (m.openPanel || m.default?.openPanel))?.(id))
      .catch(_noop);
    return true;
  }
  const note = String(hash || '').match(/^#note-([^&]+)$/);
  if (note) {
    let id = note[1];
    try { id = decodeURIComponent(id); } catch (_) {}
    Promise.resolve(libraryModule.openPage(null, id)).then(() => {
      if (/^#note-/.test(window.location.hash || '')) {
        history.replaceState(null, '', window.location.pathname + window.location.search);
      }
    }).catch(_noop);
    return true;
  }
  const automation = String(hash || '').match(/^#automation-([^&]+)(?:&run=([^&]+))?$/);
  if (automation) {
    const dec = (s) => { try { return decodeURIComponent(s); } catch (_) { return s; } };
    _sayIfGone(`/api/automations/${encodeURIComponent(dec(automation[1]))}`);
    importFresh('../../automations/index.js?v=20261027b9')
      .then((m) => (m.openAutomations || m.default?.openAutomations)?.(dec(automation[1]), automation[2] ? { runId: dec(automation[2]) } : undefined))
      .catch(_noop);
    return true;
  }
  const autoTab = String(hash || '').match(/^#open=automations&tab=(queue)$/);
  if (autoTab) {
    importFresh('../../automations/index.js?v=20261027b9')
      .then((m) => (m.openAutomations || m.default?.openAutomations)?.(null, { tab: autoTab[1] }))
      .catch(_noop);
    return true;
  }
  const proj = String(hash || '').match(/^#open=projects&id=([^&]+)(?:&tab=(overview|main|work|lead|plan|files|chats|review|timeline|story|tasks|video|storyboard))?(?:&step=\d{1,3})?(?:&run=[^&]+)?$/);
  if (proj) {
    const dec = (s) => { try { return decodeURIComponent(s); } catch (_) { return s; } };
    _sayIfGone(`/api/projects/${encodeURIComponent(dec(proj[1]))}`);
    importFresh('../../projects/index.js')
      .then((m) => (m.openProject || m.default?.openProject)?.(dec(proj[1]), proj[2] || undefined))
      .catch(_noop);
    return true;
  }
  if (/^#open=needs-you&view=answered$/.test(String(hash || ''))) {
    import('../../notify/needsYou.js').then(m => m.openAnswered()).catch(_noop);
    return true;
  }
  const vid = String(hash || '').match(/^#open=video&(chat|project)=([^&]+)(?:&video=([^&]+))?$/);
  if (vid) {
    const dec = (s) => { try { return decodeURIComponent(s); } catch (_) { return s; } };
    setTimeout(() => { try { openWindow('video', { [vid[1]]: dec(vid[2]), video: vid[3] ? dec(vid[3]) : '' }); } catch (err) { console.error('[lazy] open video', err); } }, 0);
    return true;
  }
  const sb = String(hash || '').match(/^#open=storyboard&(chat|project)=([^&]+)(?:&board=([^&]+))?$/);
  if (sb) {
    const dec = (s) => { try { return decodeURIComponent(s); } catch (_) { return s; } };
    setTimeout(() => { try { openWindow('storyboard', { [sb[1]]: dec(sb[2]), board: sb[3] ? dec(sb[3]) : '' }); } catch (err) { console.error('[lazy] open storyboard', err); } }, 0);
    return true;
  }
  const msg = String(hash || '').match(/^#open=messages&id=([^&]+)$/);
  if (msg) {
    let id = msg[1];
    try { id = decodeURIComponent(id); } catch (_) {}
    setTimeout(() => { try { openWindow('messages', { id }); } catch (err) { console.error('[lazy] open message', err); } }, 0);
    return true;
  }
  const tv = String(hash || '').match(/^#open=tasks&view=(board|matrix|gantt|list)$/);
  if (tv) {
    setTimeout(() => { try { openWindow('tasks', { view: tv[1] }); } catch (err) { console.error('[lazy] open tasks', err); } }, 0);
    return true;
  }
  const helper = String(hash || '').match(/^#open=helper:([A-Za-z0-9_.-]{1,200})\/([A-Za-z0-9_-]{1,64})$/);
  if (helper) {
    import('../../chat/autonomy.js').then(m => m.openHelper(helper[1], helper[2])).catch(_noop);
    return true;
  }
  const chat = String(hash || '').match(/^#open=chat:([A-Za-z0-9_.:-]{1,200})$/);
  if (chat) {
    try { window.sessionModule?.selectSession?.(chat[1], { showLoading: true, immediateLoading: true }); } catch (_) {}
    return true;
  }
  const ms = String(hash || '').match(/^#open=model_settings(?:&model=([^&]+))?(?:&endpoint=([^&]+))?(?:&host=([^&]+))?$/);
  if (ms) {
    const dec = (s) => { try { return decodeURIComponent(s); } catch (_) { return s; } };
    importFresh('../../models/settings.js')
      .then(m => (ms[1] || ms[2] || ms[3]
        ? m.openModelSettings({ model: ms[1] ? dec(ms[1]) : '', endpoint: ms[2] ? dec(ms[2]) : '', host: ms[3] ? dec(ms[3]) : '' })
        : m.openModelSettingsForChat()))
      .catch(_noop);
    return true;
  }
  const st = String(hash || '').match(/^#open=settings(?:&page=([a-z0-9_-]{1,40}))?$/);
  if (st) {
    setTimeout(() => { try { openSettingsPage(st[1] || undefined); } catch (err) { console.error('[lazy] open settings', err); } }, 0);
    return true;
  }
  const hs = String(hash || '').match(/^#open=host_settings&host=([^&]+)$/);
  if (hs) {
    const dec = (s) => { try { return decodeURIComponent(s); } catch (_) { return s; } };
    importFresh('../../models/hosts.js').then(m => m.openHostSettings(dec(hs[1]))).catch(_noop);
    return true;
  }
  const win = String(hash || '').match(/^#(?:open=)?([a-z_]+)$/);
  if (win && windowByKey(win[1])) {
    setTimeout(() => { try { openWindow(win[1]); } catch (err) { console.error('[lazy] open link', err); } }, 0);
    return true;
  }
  return false;
}

const _ANCHOR_RE = /^#(?:(?:session|document|note|memory|image|email|event|automation|todo|entity|skill|research)-.+|open=library(?:&.*)?|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i;

/** Follow any in-app link (status records, notifications, Archive, Running): every openFromHash form plus
 * the chat link kinds. Same-page URLs reduce to their hash. True when it named a place. */
export function openHref(href) {
  let h = String(href || '').trim();
  if (h && !h.startsWith('#')) {
    try {
      const u = new URL(h, window.location.origin);
      if (u.origin === window.location.origin && u.pathname === window.location.pathname) h = u.hash;
    } catch (_) { /* not a URL */ }
  }
  if (!h.startsWith('#')) return false;
  if (openFromHash(h)) return true;
  if (_ANCHOR_RE.test(h)) {
    import('../../chat/render/links.js').then((m) => {
      const a = document.createElement('a');
      a.setAttribute('href', h);
      m._activateEntityAnchor({ target: a, preventDefault: _noop, stopPropagation: _noop }, a);
    }).catch((err) => {
      console.warn('[lazy] open link', err);
      reportLoadFailure('the link', { notice: 'toast' });
    });
    return true;
  }
  if (/^#open=/.test(h)) { window.location.hash = h; return true; }
  return false;
}

export default { documentModule, libraryModule, galleryModule, adminModule, calendarModule, emailLibrary,
  slashCommands, startLazyModules, lazyModule, importFresh, importRetry, reportLoadFailure, lazyOpen, loaded, openHref };
