import spinnerModule from '../ui/widgets/spinner.js';
import { errorState } from '../ui/widgets/panelStates.js';
import { state } from './state.js';
import { emailApiUrl, forgetSharedGets } from './shared.js';
import { unbindExpandedCardDismiss } from '../ui/window/escMenuStack.js';
import { mailSelect } from './menus.js';
import { relTime } from '../ui/widgets/relTime.js';
import { icon } from '../ui/widgets/icons.js';
import Storage from '../ui/boot/storage.js';
import { clamp } from '../ui/widgets/placement.js';
import { _emailCountText, _keepLoadedTail, _renderEmailLoading, _renderGrid } from './cards.js';
import { _applyPillFilter, _libSearchInFlight, _syncUnreadWindowGlow } from './search.js';
import {
  _LIB_ACCOUNTS_TTL_MS,
  _emailSetupHintHtml,
  _refreshAccountUnreadHighlights,
  _refreshUnreadBadge,
  _renderFolderPicker,
  _resolveEmailFolderAlias,
  _wireEmailSetupHint,
} from './accounts.js';
import { _loadScheduled } from './scheduled.js';

const API_BASE = window.location.origin;
export let _libLoadSeq = 0;

export function _normalizeEmailStateFlags(em) {
  if (!em || typeof em !== 'object') return em;
  const flags = String(em.flags || '');
  const answered = !!(
    em.is_answered ||
    em.is_done ||
    em.done ||
    em.answered ||
    flags.includes('\\Answered')
  );
  // Normalized field wins; legacy aliases would resurrect unfavorites.
  const flagged = Object.prototype.hasOwnProperty.call(em, 'is_flagged')
    ? !!em.is_flagged
    : !!(
      em.is_favorite ||
      em.favorite ||
      em.flagged ||
      em.starred ||
      flags.includes('\\Flagged')
    );
  const read = !!(
    em.is_read ||
    em.read ||
    flags.includes('\\Seen')
  );
  em.is_answered = answered;
  em.is_done = answered;
  em.is_flagged = flagged;
  em.is_read = read;
  return em;
}

export function _rememberedEmailAccountId() {
  return String(Storage.get(_LIB_LAST_ACCOUNT_KEY) || '').trim();
}

export const _libListCache = new Map();
const _LIB_CACHE_MAX = 24;
export const _LIB_INITIAL_PAGE_SIZE = 100;
const _LIB_SESSION_CACHE_PREFIX = 'outis.email.list.';
const _LIB_SESSION_CACHE_TTL_MS = 10 * 60 * 1000;
const _LIB_PERSIST_CACHE_PREFIX = 'outis.email.list.v2.';
const _LIB_PERSIST_CACHE_TTL_MS = 6 * 60 * 60 * 1000;
const _LIB_PERSIST_CACHE_MAX = 12;
const _LIB_LAST_ACCOUNT_KEY = 'outis.email.lastAccountId';
const _LIB_PREWARM_COOLDOWN_MS = 5 * 60 * 1000;
let _libPrewarmDelayTimer = null;
let _libPrewarmIdleHandle = null;
let _libPrewarmPromise = null;
let _libPrewarmResolve = null;
let _libPrewarmAbortController = null;
let _libPrewarmDetachPriorityListeners = null;
let _libPrewarmGeneration = 0;
let _libLastPrewarmAt = 0;
let _libUnreadPrewarmKey = '';
let _libUnreadPrewarmAt = 0;
let _libRenderedViewKey = '';
let _libSyncStatus = {
  updatedAt: '',
  source: '',
  warming: false,
  loading: false,
};
function _libSyncDateFrom(value) {
  if (!value) return null;
  const d = new Date(value);
  return Number.isFinite(d.getTime()) ? d : null;
}

function _libRelativeTime(value) {
  const d = _libSyncDateFrom(value);
  return d ? relTime(d) : '';
}

export function _renderEmailSyncStatus() {
  const el = document.getElementById('email-lib-sync-status');
  if (!el) return;
  const parts = [];
  const rel = _libRelativeTime(_libSyncStatus.updatedAt);
  if (rel) parts.push(`Last: ${rel}`);
  if (_libSyncStatus.loading) {
    if (state._libEmails.length) parts.push('Updating...');
    el.textContent = parts.join(' · ');
    el.style.visibility = parts.length ? 'visible' : 'hidden';
    return;
  }
  el.textContent = parts.join(' · ');
  el.style.visibility = parts.length ? 'visible' : 'hidden';
}

export function _setEmailSyncStatus(next = {}) {
  if (Object.prototype.hasOwnProperty.call(next, 'updatedAt')) {
    const updatedAt = next.updatedAt || '';
    if (!updatedAt) {
      _libSyncStatus.updatedAt = _libSyncStatus.updatedAt || '';
    } else if (_libSyncDateFrom(updatedAt)) {
      _libSyncStatus.updatedAt = updatedAt;
    }
  }
  if (Object.prototype.hasOwnProperty.call(next, 'source')) {
    _libSyncStatus.source = next.source || '';
  }
  if (Object.prototype.hasOwnProperty.call(next, 'warming')) {
    _libSyncStatus.warming = Boolean(next.warming);
  }
  if (Object.prototype.hasOwnProperty.call(next, 'loading')) {
    _libSyncStatus.loading = Boolean(next.loading);
  }
  _renderEmailSyncStatus();
}

function _libCacheKeyFor(accountId, folder, filter, hasAttachments) {
  return [
    accountId || '',
    folder || '',
    filter || '',
    hasAttachments ? 1 : 0,
    state._libDateFrom || '',
    state._libDateTo || '',
  ].join('|');
}
function _libCacheKey() {
  return _libCacheKeyFor(
    state._libAccountId || '',
    state._libFolder || '',
    state._libFilter || '',
    state._libHasAttachments
  );
}
function _libSessionCacheKey(key) {
  return _LIB_SESSION_CACHE_PREFIX + encodeURIComponent(String(key || ''));
}
function _libPersistCacheKey(key) {
  return _LIB_PERSIST_CACHE_PREFIX + encodeURIComponent(String(key || ''));
}
function _libSessionCacheGet(key) {
  const parsed = Storage.session.getJSON(_libSessionCacheKey(key), null);
  if (!parsed) return null;
  if (!parsed.savedAt || (Date.now() - parsed.savedAt) > _LIB_SESSION_CACHE_TTL_MS) {
    Storage.session.remove(_libSessionCacheKey(key));
    return null;
  }
  return parsed.value || null;
}
function _libPersistCacheGet(key) {
  try {
    const storageKey = _libPersistCacheKey(key);
    const raw = Storage.get(storageKey);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || !parsed.savedAt || (Date.now() - parsed.savedAt) > _LIB_PERSIST_CACHE_TTL_MS) {
      Storage.remove(storageKey);
      return null;
    }
    return parsed.value || null;
  } catch (_) {
    return null;
  }
}
function _libSessionCachePut(key, value) {
  Storage.session.setJSON(_libSessionCacheKey(key), { savedAt: Date.now(), value });
}
function _libPrunePersistCache() {
  const entries = Storage.keys()
    .filter((key) => key.startsWith(_LIB_PERSIST_CACHE_PREFIX))
    .map((key) => ({ key, savedAt: Number(Storage.getJSON(key, {})?.savedAt || 0) || 0 }));
  entries.sort((a, b) => b.savedAt - a.savedAt);
  for (const stale of entries.slice(_LIB_PERSIST_CACHE_MAX)) Storage.remove(stale.key);
}
function _libPersistCachePut(key, value) {
  if (Storage.setJSON(_libPersistCacheKey(key), { savedAt: Date.now(), value })) _libPrunePersistCache();
  else Storage.remove(_libPersistCacheKey(key));
}
function _looksLikeFixtureEmailRow(row) {
  if (!row || typeof row !== 'object') return false;
  const account = String(row.account || row._account || row.account_id || row._account_id || '').toLowerCase();
  const from = `${row.from || ''} ${row.from_name || ''} ${row.from_address || ''}`.toLowerCase();
  const subject = String(row.subject || '').toLowerCase();
  const messageId = String(row.message_id || '').toLowerCase();
  return account.includes('fixture')
      || from.includes('fixture@example')
      || from.includes('older fixture')
      || subject === 'older inbox message'
      || messageId.includes('fixture-email-');
}
function _libCacheHasFixtureRows(value) {
  return Boolean(value && Array.isArray(value.emails) && value.emails.some(_looksLikeFixtureEmailRow));
}
function _libDropCacheKey(key) {
  _libListCache.delete(key);
  Storage.session.remove(_libSessionCacheKey(key));
  Storage.remove(_libPersistCacheKey(key));
}
function _libCacheGet(key) {
  const memory = _libListCache.get(key);
  if (memory) {
    if (_libCacheHasFixtureRows(memory)) {
      _libDropCacheKey(key);
      return null;
    }
    return memory;
  }
  const stored = _libSessionCacheGet(key) || _libPersistCacheGet(key);
  if (stored) {
    if (_libCacheHasFixtureRows(stored)) {
      _libDropCacheKey(key);
      return null;
    }
    _libListCache.set(key, stored);
    return stored;
  }
  return null;
}
function _libCachePut(key, value) {
  if (_libCacheHasFixtureRows(value)) {
    _libDropCacheKey(key);
    return;
  }
  _libListCache.delete(key);
  _libListCache.set(key, value);
  _libSessionCachePut(key, value);
  _libPersistCachePut(key, value);
  if (_libListCache.size > _LIB_CACHE_MAX) {
    const oldest = _libListCache.keys().next().value;
    _libListCache.delete(oldest);
  }
}

export function _resetBulkSelectionForContextChange({ rerender = false } = {}) {
  const was = mailSelect.isActive() || mailSelect.size > 0;
  mailSelect.exit({ render: false });
  if (was && rerender) _renderGrid();
}

export function _resetEmailListForFreshLoad({ useCache = true, refreshAfterCache = false } = {}) {
  _exitEmailReaderModeForList();
  _resetBulkSelectionForContextChange();
  state._libOffset = 0;
  state._emailMailboxGeneration += 1;
  _libLoadSeq += 1;
  const ck = _libCacheKey();
  const cached = useCache ? _libCacheGet(ck) : null;
  if (cached && Array.isArray(cached.emails) && cached.emails.length) {
    state._libEmails = cached.emails.slice();
    state._libTotal = cached.total || state._libEmails.length;
    state._libJustOpened = false;
    _renderGrid();
    const stats = document.getElementById('email-lib-stats');
    if (stats) stats.textContent = _emailCountText(state._libTotal);
    _setEmailSyncStatus({ updatedAt: cached.sync?.updated_at || '', source: cached.sync?.source || 'client_cache', loading: refreshAfterCache });
    _libRenderedViewKey = ck;
    return;
  }
  if (state._libEmails.length && _libRenderedViewKey === ck) {
    _renderGrid();
    _setEmailSyncStatus({ loading: false });
    return;
  }
  state._libEmails = [];
  state._libTotal = 0;
  _libRenderedViewKey = ck;
  const grid = document.getElementById('email-lib-grid');
  if (grid) _renderEmailLoading(grid);
  const stats = document.getElementById('email-lib-stats');
  if (stats) stats.textContent = '';
  _setEmailSyncStatus({ loading: true });
}

export function _exitEmailReaderModeForList() {
  const modal = document.getElementById('email-lib-modal');
  modal?.classList.remove('email-reading');
  modal?.style.removeProperty('--email-reading-modal-min-h');
  const grid = document.getElementById('email-lib-grid');
  grid?.querySelectorAll('.email-card-expanded, .doclib-card-expanded').forEach(card => {
    unbindExpandedCardDismiss(card);
    card.classList.remove('email-card-expanded');
    card.classList.remove('doclib-card-expanded');
    card.style.minHeight = '';
    card.querySelector('.email-card-reader')?.remove();
  });
}

export function _loadEmailsFresh({ force = true, useCache = true, refreshAfterCache = true, showRefreshSpinner = false } = {}) {
  const refreshBtn = showRefreshSpinner ? document.getElementById('email-lib-refresh-btn') : null;
  refreshBtn?.classList.add('email-lib-refreshing');
  const resolvedFolder = _resolveEmailFolderAlias(state._libFolder);
  if (resolvedFolder && resolvedFolder !== state._libFolder) {
    state._libFolder = resolvedFolder;
    const folderSel = document.getElementById('email-lib-folder');
    if (folderSel) folderSel.value = resolvedFolder;
    _renderFolderPicker();
  }
  _resetEmailListForFreshLoad({ useCache, refreshAfterCache });
  return _loadEmails({ force, useCache }).finally(() => {
    refreshBtn?.classList.remove('email-lib-refreshing');
  });
}

export async function _refreshEmailLibraryFromUi(btn = null) {
  btn?.classList.add('email-lib-refreshing');
  state._libOffset = 0;
  try {
    await _loadEmails({ force: true });
  } finally {
    btn?.classList.remove('email-lib-refreshing');
    if (btn) {
      const orig = btn.innerHTML;
      btn.classList.add('email-lib-refresh-done');
      btn.innerHTML = icon('check', { size: 11, attrs: 'style="vertical-align:-1px;"' });
      setTimeout(() => {
        if (btn.classList.contains('email-lib-refresh-done')) {
          btn.classList.remove('email-lib-refresh-done');
          btn.innerHTML = orig;
        }
      }, 900);
    }
  }
}

export async function refreshEmailLibrary() {
  if (!state._libOpen) return false;
  await _loadEmailsFresh({
    force: true,
    useCache: false,
    refreshAfterCache: false,
    showRefreshSpinner: true,
  });
  return true;
}

export function _initMobileEmailPullRefresh() {
  const grid = document.getElementById('email-lib-grid');
  const modal = document.getElementById('email-lib-modal');
  const host = modal?.querySelector('.admin-card');
  if (!grid || !host || grid.dataset.pullRefreshBound === '1') return;
  if (!('ontouchstart' in window || navigator.maxTouchPoints > 0)) return;
  grid.dataset.pullRefreshBound = '1';

  const THRESHOLD = 72;
  const MAX_PULL = 104;
  let startY = 0;
  let pullY = 0;
  let tracking = false;
  let refreshing = false;

  const indicator = document.createElement('div');
  indicator.className = 'chat-pull-refresh email-pull-refresh';
  indicator.setAttribute('aria-hidden', 'true');
  indicator.innerHTML = '<div class="chat-pull-refresh-spinner"></div>';
  host.prepend(indicator);
  const spinnerMount = indicator.querySelector('.chat-pull-refresh-spinner');
  try {
    const spinner = spinnerModule.createWhirlpool(18);
    spinnerMount.replaceChildren(spinner.element);
  } catch (_) {}

  function setPull(px, active = false) {
    pullY = clamp(px, 0, MAX_PULL);
    const pct = Math.min(1, pullY / THRESHOLD);
    indicator.style.setProperty('--pull-refresh-y', `${pullY}px`);
    indicator.style.setProperty('--pull-refresh-progress', `${pct}`);
    indicator.classList.toggle('is-visible', active || refreshing || pullY > 2);
    indicator.classList.toggle('is-ready', pct >= 1 && !refreshing);
    indicator.classList.toggle('is-refreshing', refreshing);
  }

  async function runRefresh() {
    if (refreshing) return;
    refreshing = true;
    setPull(THRESHOLD, true);
    try {
      await _refreshEmailLibraryFromUi(document.getElementById('email-lib-refresh-btn'));
    } catch (err) {
      console.warn('email pull refresh failed:', err);
    } finally {
      refreshing = false;
      setPull(0, false);
    }
  }

  grid.addEventListener('touchstart', (e) => {
    if (refreshing || window.innerWidth > 768) return;
    if (grid.scrollTop > 0) return;
    if (e.target?.closest?.('button, input, textarea, select, a, .email-card-reader, .doclib-card-expanded')) return;
    tracking = true;
    startY = e.touches[0].clientY;
    setPull(0, false);
  }, { passive: true });

  grid.addEventListener('touchmove', (e) => {
    if (!tracking || refreshing) return;
    const dy = e.touches[0].clientY - startY;
    if (dy <= 0) {
      setPull(0, false);
      return;
    }
    if (grid.scrollTop <= 0) {
      e.preventDefault();
      setPull(dy * 0.62, true);
    }
  }, { passive: false });

  grid.addEventListener('touchend', () => {
    if (!tracking) return;
    tracking = false;
    if (pullY >= THRESHOLD) runRefresh();
    else setPull(0, false);
  }, { passive: true });

  grid.addEventListener('touchcancel', () => {
    tracking = false;
    if (!refreshing) setPull(0, false);
  }, { passive: true });
}

function _isChatInteractionBusy() {
  try {
    if (window.__outisChatBusy) return true;
    const until = Number(window.__outisChatBusyUntil || 0);
    return until > Date.now();
  } catch (_) {
    return false;
  }
}

function _canRunEmailPrewarm() {
  if (state._libOpen || state._libLoading || _libSearchInFlight) return false;
  if (document.visibilityState && document.visibilityState !== 'visible') return false;
  return !_isChatInteractionBusy();
}

function _isEmailPrewarmTemporarilyBlocked() {
  if (state._libOpen || state._libLoading || _libSearchInFlight) return false;
  if (document.visibilityState && document.visibilityState !== 'visible') return false;
  return _isChatInteractionBusy();
}

function _isEmailPrewarmCurrent(generation, signal) {
  return generation === _libPrewarmGeneration
    && !signal?.aborted
    && _canRunEmailPrewarm();
}

function _settleEmailPrewarm(generation, value = false) {
  if (generation !== _libPrewarmGeneration) return;
  const resolve = _libPrewarmResolve;
  const detachPriorityListeners = _libPrewarmDetachPriorityListeners;
  _libPrewarmDelayTimer = null;
  _libPrewarmIdleHandle = null;
  _libPrewarmPromise = null;
  _libPrewarmResolve = null;
  _libPrewarmAbortController = null;
  _libPrewarmDetachPriorityListeners = null;
  detachPriorityListeners?.();
  resolve?.(value);
}

export function _cancelEmailPrewarm() {
  const resolve = _libPrewarmResolve;
  const detachPriorityListeners = _libPrewarmDetachPriorityListeners;
  _libPrewarmGeneration += 1;
  if (_libPrewarmDelayTimer !== null) {
    clearTimeout(_libPrewarmDelayTimer);
  }
  if (_libPrewarmIdleHandle !== null && typeof window.cancelIdleCallback === 'function') {
    try { window.cancelIdleCallback(_libPrewarmIdleHandle); } catch (_) {}
  }
  try { _libPrewarmAbortController?.abort(); } catch (_) {}
  _libPrewarmDelayTimer = null;
  _libPrewarmIdleHandle = null;
  _libPrewarmPromise = null;
  _libPrewarmResolve = null;
  _libPrewarmAbortController = null;
  _libPrewarmDetachPriorityListeners = null;
  detachPriorityListeners?.();
  resolve?.(false);
}

function _scheduleEmailPrewarm(task, { delay = 0 } = {}) {
  if (_libPrewarmPromise) return _libPrewarmPromise;
  if (typeof window.requestIdleCallback !== 'function') return Promise.resolve(false);

  const generation = ++_libPrewarmGeneration;
  _libPrewarmPromise = new Promise(resolve => { _libPrewarmResolve = resolve; });
  const promise = _libPrewarmPromise;
  let attemptPending = false;
  let retryRequested = false;

  function clearScheduledAttempt() {
    if (_libPrewarmDelayTimer !== null) clearTimeout(_libPrewarmDelayTimer);
    if (_libPrewarmIdleHandle !== null && typeof window.cancelIdleCallback === 'function') {
      try { window.cancelIdleCallback(_libPrewarmIdleHandle); } catch (_) {}
    }
    _libPrewarmDelayTimer = null;
    _libPrewarmIdleHandle = null;
  }

  function scheduleIdleRetry(delay = 500) {
    if (generation !== _libPrewarmGeneration) return;
    retryRequested = true;
    if (attemptPending || _libPrewarmDelayTimer !== null || _libPrewarmIdleHandle !== null) return;
    if (document.visibilityState && document.visibilityState !== 'visible') return;
    _libPrewarmDelayTimer = setTimeout(requestIdle, Math.max(50, Number(delay) || 500));
  }

  function handlePriorityChange() {
    if (generation !== _libPrewarmGeneration) return;
    if (_canRunEmailPrewarm()) {
      scheduleIdleRetry(50);
      return;
    }

    const priorityBlocked = _isChatInteractionBusy()
      || (document.visibilityState && document.visibilityState !== 'visible');
    if (!priorityBlocked) return;

    retryRequested = true;
    clearScheduledAttempt();
    const controller = _libPrewarmAbortController;
    _libPrewarmAbortController = null;
    try { controller?.abort(); } catch (_) {}
    if (!document.visibilityState || document.visibilityState === 'visible') {
      scheduleIdleRetry();
    }
  }

  window.addEventListener('outis:chat-busy-change', handlePriorityChange);
  document.addEventListener('visibilitychange', handlePriorityChange);
  _libPrewarmDetachPriorityListeners = () => {
    window.removeEventListener('outis:chat-busy-change', handlePriorityChange);
    document.removeEventListener('visibilitychange', handlePriorityChange);
  };

  function requestIdle() {
    if (generation !== _libPrewarmGeneration) return;
    _libPrewarmDelayTimer = null;
    try {
      _libPrewarmIdleHandle = window.requestIdleCallback((deadline) => {
        if (generation !== _libPrewarmGeneration) return;
        _libPrewarmIdleHandle = null;
        const hasIdleBudget = Boolean(
          deadline
          && !deadline.didTimeout
          && typeof deadline.timeRemaining === 'function'
          && deadline.timeRemaining() > 0
        );
        if (!_canRunEmailPrewarm()) {
          if (_isEmailPrewarmTemporarilyBlocked()) {
            scheduleIdleRetry();
          } else {
            _settleEmailPrewarm(generation, false);
          }
          return;
        }
        if (!hasIdleBudget) {
          scheduleIdleRetry();
          return;
        }
        if (generation !== _libPrewarmGeneration) {
          _settleEmailPrewarm(generation, false);
          return;
        }
        const controller = new AbortController();
        _libPrewarmAbortController = controller;
        attemptPending = true;
        retryRequested = false;
        Promise.resolve()
          .then(() => task({ signal: controller.signal, generation }))
          .then(value => {
            if (controller !== _libPrewarmAbortController || controller.signal.aborted) return;
            _settleEmailPrewarm(generation, Boolean(value));
          })
          .catch(() => {
            if (controller !== _libPrewarmAbortController || controller.signal.aborted) return;
            _settleEmailPrewarm(generation, false);
          })
          .finally(() => {
            attemptPending = false;
            if (generation !== _libPrewarmGeneration) return;
            if (retryRequested) scheduleIdleRetry();
          });
      });
    } catch (_) {
      _settleEmailPrewarm(generation, false);
    }
  }

  const wait = Math.max(0, Number(delay) || 0);
  if (wait > 0) _libPrewarmDelayTimer = setTimeout(requestIdle, wait);
  else requestIdle();
  return promise;
}

export function prewarmEmailLibrary({ delay = 2500 } = {}) {
  if (_libPrewarmPromise) return _libPrewarmPromise;
  const elapsed = Date.now() - _libLastPrewarmAt;
  if (elapsed >= 0 && elapsed < _LIB_PREWARM_COOLDOWN_MS) return Promise.resolve(false);
  return _scheduleEmailPrewarm(_prewarmEmailViews, { delay });
}

function _chooseEmailPrewarmAccountId(accounts) {
  const enabled = Array.isArray(accounts) ? accounts.filter(a => a && a.enabled !== false) : [];
  const remembered = _rememberedEmailAccountId();
  const current = String(state._libAccountId || '').trim();
  const chosen = enabled.find(a => String(a.id || '') === remembered)
    || enabled.find(a => String(a.id || '') === current)
    || enabled.find(a => a.is_default)
    || enabled[0]
    || null;
  return String(chosen?.id || '').trim();
}

async function _ensureEmailAccountsForPrewarm({ signal, generation } = {}) {
  if (!_isEmailPrewarmCurrent(generation, signal)) return null;
  const accountsFresh = state._libAccountsLoadedAt && (Date.now() - state._libAccountsLoadedAt) < _LIB_ACCOUNTS_TTL_MS;
  if (!(Array.isArray(state._libAccounts) && state._libAccounts.length && accountsFresh)) {
    try {
      const accountsRes = await fetch(`${API_BASE}/api/email/accounts`, {
        credentials: 'same-origin',
        signal,
      });
      if (!_isEmailPrewarmCurrent(generation, signal)) return null;
      if (accountsRes.ok) {
        const accountsData = await accountsRes.json().catch(() => ({}));
        if (!_isEmailPrewarmCurrent(generation, signal)) return null;
        if (Array.isArray(accountsData.accounts)) {
          state._libAccounts = accountsData.accounts;
          state._libCanSend = typeof accountsData.can_send === 'boolean' ? accountsData.can_send : null;
          state._libAccountsLoadedAt = Date.now();
        }
      }
    } catch (err) {
      if (err?.name === 'AbortError') return null;
    }
  }

  const accountId = _chooseEmailPrewarmAccountId(state._libAccounts);
  if (!_isEmailPrewarmCurrent(generation, signal)) return null;
  if (!accountId) return null;
  return accountId;
}

export function prewarmUnreadEmails({ limit = 8, maxUid = 0 } = {}) {
  return _scheduleEmailPrewarm(
    context => _prewarmUnreadEmailsNow({ limit, maxUid }, context),
    { delay: 0 }
  );
}

async function _prewarmUnreadEmailsNow({ limit = 8, maxUid = 0 } = {}, { signal, generation } = {}) {
  if (!_isEmailPrewarmCurrent(generation, signal)) return false;
  const accountId = await _ensureEmailAccountsForPrewarm({ signal, generation });
  if (accountId === null || !_isEmailPrewarmCurrent(generation, signal)) return false;
  const n = clamp(Number(limit) || 8, 1, 20);
  const key = `${accountId}|${maxUid || 0}|${n}`;
  if (_libUnreadPrewarmKey === key && (Date.now() - _libUnreadPrewarmAt) < 60 * 1000) return true;
  try {
    const folder = 'INBOX';
    const res = await fetch(emailApiUrl('/api/email/list', {
      folder,
      limit: n,
      offset: 0,
      filter: 'unread',
      account_id: accountId || undefined,
    }), {
      credentials: 'same-origin',
      signal,
    });
    if (!_isEmailPrewarmCurrent(generation, signal) || !res.ok) return false;
    const data = await res.json().catch(() => null);
    if (!_isEmailPrewarmCurrent(generation, signal)) return false;
    if (!data || data.error || !Array.isArray(data.emails) || !data.emails.length) return false;
    const sync = data.sync || {};
    _libCachePut(_libCacheKeyFor(accountId, folder, 'unread', false), {
      emails: data.emails,
      total: data.total || data.emails.length,
      sync,
    });
    _libUnreadPrewarmKey = key;
    _libUnreadPrewarmAt = Date.now();
    return true;
  } catch (_) {
    return false;
  }
}

async function _prewarmEmailViews({ signal, generation } = {}) {
  if (!_isEmailPrewarmCurrent(generation, signal)) return false;
  _setEmailSyncStatus({ warming: true });
  const folder = 'INBOX';
  const filter = 'all';
  try {
    const accountId = await _ensureEmailAccountsForPrewarm({ signal, generation });
    if (accountId === null || !_isEmailPrewarmCurrent(generation, signal)) return false;
    const ck = _libCacheKeyFor(accountId, folder, filter, false);
    if (_libCacheGet(ck)) {
      _libLastPrewarmAt = Date.now();
      return true;
    }

    const res = await fetch(emailApiUrl('/api/email/list', {
      folder,
      limit: _LIB_INITIAL_PAGE_SIZE,
      offset: 0,
      filter,
      account_id: accountId || undefined,
    }), {
      credentials: 'same-origin',
      signal,
    });
    if (!_isEmailPrewarmCurrent(generation, signal) || !res.ok) return false;
    const data = await res.json().catch(() => null);
    if (!_isEmailPrewarmCurrent(generation, signal)) return false;
    if (!data || data.error || !Array.isArray(data.emails)) return false;
    const sync = data.sync || {};
    _libCachePut(ck, {
      emails: data.emails,
      total: data.total || 0,
      sync,
    });
    _libLastPrewarmAt = Date.now();
    _setEmailSyncStatus({
      updatedAt: sync.updated_at || new Date().toISOString(),
      source: sync.source || '',
      warming: true,
    });
    return true;
  } catch (_) {
    return false;
  } finally {
    _setEmailSyncStatus({ warming: false });
  }
}
export function _libCacheWriteBack() {
  if (state._libSearch) return;
  if (state._libFolder === '__scheduled__') return;
  const ck = _libCacheKey();
  if (_libListCache.has(ck)) {
    _libCachePut(ck, {
      emails: state._libEmails.slice(),
      total: state._libTotal,
      sync: {
        updated_at: _libSyncStatus.updatedAt || new Date().toISOString(),
        source: _libSyncStatus.source || 'local',
      },
    });
  }
}

// Active account id global (documents/index.js send).
export function _publishActiveAccount() {
  let changed = false;
  try {
    const next = state._libAccountId || null;
    changed = (window.__outisActiveEmailAccount || null) !== next;
    window.__outisActiveEmailAccount = next;
  } catch (_) {}
  if (state._libAccountId) Storage.set(_LIB_LAST_ACCOUNT_KEY, state._libAccountId);
  try {
    const accts = state._libAccounts || [];
    const active = accts.find(a => a && a.id === state._libAccountId)
      || accts.find(a => a && a.is_default)
      || accts[0];
    window._myEmailAddress = (active && (active.from_address || active.imap_user)) || '';
    const all = [];
    for (const a of accts) {
      if (a && a.from_address) all.push(a.from_address);
      if (a && a.imap_user) all.push(a.imap_user);
    }
    window._myEmailAddresses = all;
  } catch (_) {}
  if (changed) {
    try { window.dispatchEvent(new CustomEvent('outis:email-active-account', { detail: { accountId: state._libAccountId || null } })); } catch (_) {}
  }
}

export async function _loadEmails({ force = false, useCache = true } = {}) {
  const seq = ++_libLoadSeq;
  state._libLoading = true;
  const accountAtStart = state._libAccountId || '';
  const folderAtStart = state._libFolder;
  const filterAtStart = state._libFilter;
  const offsetAtStart = state._libOffset;
  const searchAtStart = state._libSearch;
  const hasAttachmentsAtStart = state._libHasAttachments;
  const dateFromAtStart = state._libDateFrom || '';
  const dateToAtStart = state._libDateTo || '';

  const grid = document.getElementById('email-lib-grid');
  if (!grid) { if (seq === _libLoadSeq) state._libLoading = false; return; }

  const cacheable =
    offsetAtStart === 0 &&
    !searchAtStart &&
    folderAtStart !== '__scheduled__';
  const ck = cacheable ? _libCacheKey() : null;
  const cachedCandidate = (useCache && cacheable) ? _libCacheGet(ck) : null;
  const cached = cachedCandidate
    && Array.isArray(cachedCandidate.emails)
    && cachedCandidate.emails.length
    ? cachedCandidate
    : null;
  let paintedExisting = Boolean(cached || state._libEmails.length);
  const paintData = (data, { cacheSource = false } = {}) => {
    const prevEmails = (ck && _libRenderedViewKey === ck) ? state._libEmails : [];
    state._libEmails = _keepLoadedTail(data.emails || [], prevEmails);
    state._libTotal = data.total || 0;
    _libRenderedViewKey = ck || '';
    const sync = data.sync || {};
    const _activePills = (state._libSearchPills || []).length > 0
                     || (state._libSearchDraft || '').length > 0;
    if (_activePills) {
      state._libPreSearchEmails = state._libEmails.slice();
      state._libPreSearchTotal = state._libTotal;
      _applyPillFilter();
    } else {
      _renderGrid();
    }
    const stats = document.getElementById('email-lib-stats');
    if (stats) stats.textContent = _emailCountText(state._libTotal);
    _setEmailSyncStatus({
      updatedAt: sync.updated_at || '',
      source: sync.source || (cacheSource ? 'client_cache' : ''),
      loading: false,
    });
    if (cacheable && !cacheSource) {
      _libCachePut(ck, { emails: state._libEmails.slice(), total: state._libTotal, sync });
    }
  };

  let sp = null;
  if (cached) {
    state._libJustOpened = false;
    const grid2 = document.getElementById('email-lib-grid');
    if (grid2) grid2.classList.remove('email-lib-just-opened');
    paintData(cached, { cacheSource: true });
    paintedExisting = true;
    if (force) _setEmailSyncStatus({ loading: true });
    if (!force) return;
  } else if (state._libEmails.length && cacheable) {
    _renderGrid();
    _setEmailSyncStatus({ loading: true });
    paintedExisting = true;
  } else {
    sp = _renderEmailLoading(grid);
  }

  try {
    _syncUnreadWindowGlow();
    if (folderAtStart === '__scheduled__') {
      await _loadScheduled(grid, sp);
    } else {
      const accountQS = accountAtStart ? `&account_id=${encodeURIComponent(accountAtStart)}` : '';
      const attQS = hasAttachmentsAtStart ? '&has_attachments=1' : '';
      const dateQS = `${dateFromAtStart ? `&date_from=${encodeURIComponent(dateFromAtStart)}` : ''}${dateToAtStart ? `&date_to=${encodeURIComponent(dateToAtStart)}` : ''}`;
      if (!cached && cacheable && !force) {
        const ctrl = new AbortController();
        const timer = setTimeout(() => ctrl.abort(), 450);
        try {
          const fastRes = await fetch(`${API_BASE}/api/email/list?folder=${encodeURIComponent(folderAtStart)}${accountQS}&limit=${_LIB_INITIAL_PAGE_SIZE}&offset=${offsetAtStart}&filter=${filterAtStart}${attQS}&cached_only=1`, {
            signal: ctrl.signal,
          });
          const fastData = await fastRes.json().catch(() => null);
          if (seq === _libLoadSeq
              && accountAtStart === (state._libAccountId || '')
              && fastData
              && !fastData.error
              && Array.isArray(fastData.emails)
              && fastData.emails.length) {
            if (sp) { sp.destroy(); sp = null; }
            state._libJustOpened = false;
            grid.classList.remove('email-lib-just-opened');
            paintData(fastData);
            paintedExisting = true;
            if (!force) return;
          }
        } catch (_) {
        } finally {
          clearTimeout(timer);
        }
      }
      const buster = force ? `&refresh=1&_=${Date.now()}` : '';
      const res = await fetch(`${API_BASE}/api/email/list?folder=${encodeURIComponent(folderAtStart)}${accountQS}&limit=${_LIB_INITIAL_PAGE_SIZE}&offset=${offsetAtStart}&filter=${filterAtStart}${attQS}${dateQS}${buster}`);
      const data = await res.json();
      if (seq !== _libLoadSeq || accountAtStart !== (state._libAccountId || '')) return;
      if (data.error) throw new Error(data.error);
      const sync = data.sync || {};
      if (sp) sp.destroy();
      paintData({ emails: data.emails || [], total: data.total || 0, sync });
      if (filterAtStart === 'unread') {
        _refreshUnreadBadge({ unreadCountOverride: data.total || 0 });
      } else {
        if (force) forgetSharedGets('/api/email/unread-state');
        _refreshUnreadBadge();
        _refreshAccountUnreadHighlights().catch(() => {});
      }
    }
  } catch (e) {
    if (seq !== _libLoadSeq || accountAtStart !== (state._libAccountId || '')) return;
    if (sp) sp.destroy();
    if (!paintedExisting) {
      const err = errorState({ text: 'Emails could not be loaded.', error: e, onRetry: () => _loadEmails({ force: true }) });
      err.insertAdjacentHTML('beforeend', _emailSetupHintHtml());
      grid.replaceChildren(err);
      _wireEmailSetupHint(grid);
    }
  } finally {
    if (seq === _libLoadSeq) state._libLoading = false;
  }
}
