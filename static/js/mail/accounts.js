import { errorHtml, loadingHtml } from '../ui/widgets/panelStates.js';
import { folderDisplayName, sortedFolders } from './inbox.js?v=20261027b9';
import settingsModule from '../settings/index.js?v=20261027b9';
import { state } from './state.js';
import { emailApiUrl, sharedGetJson } from './shared.js';
import { bindMenuDismiss } from '../ui/window/escMenuStack.js';
import {
  _fetchEmailSettingsConfig,
  _isAutoReplyActiveForCurrentAccount,
  _readEmailInlineImagesPreference,
  _syncEmailAutoReplyTitle,
} from './settingsPage.js';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { _libSignal, _noteEmailView } from './index.js';
import { _libListCache, _loadEmails, _loadEmailsFresh, _publishActiveAccount } from './list.js';
import {
  _renderFilterPickerCurrent,
  _renderSearchPills,
  _syncReminderClearButton,
  _syncSearchOptionsMenu,
  _syncUnreadWindowGlow,
} from './search.js';
import { _acct } from './actions.js';
import { _scheduledFolderLabel } from './scheduled.js';

const API_BASE = window.location.origin;
let _libFolderSeq = 0;
let _badgeTitleSyncPending = false;
export const _LIB_ACCOUNTS_TTL_MS = 5 * 60 * 1000;
let _accountUnreadSeq = 0;
let _accountUnreadState = new Map();

function _syncUnreadTabBadge(count) {
  const label = count > 999 ? '999+ unread' : `${count} unread`;
  document.querySelectorAll('.minimized-dock-chip[data-modal-id="email-lib-modal"]').forEach(chip => {
    if (count > 0) {
      chip.dataset.emailUnreadLabel = label;
      chip.title = `Open ${label}`;
    } else {
      delete chip.dataset.emailUnreadLabel;
      chip.title = 'Restore Email';
    }
  });
}

function _syncCurrentAccountUnreadCount(count) {
  const accountId = String(state._libAccountId || '');
  if (!accountId) return;
  const nextCount = Math.max(0, Number(count) || 0);
  const prev = _accountUnreadState.get(accountId) || {};
  _accountUnreadState.set(accountId, {
    ...prev,
    unreadCount: nextCount,
  });
  _renderAccountsStrip();
}

export function _renderAccountsLoading() {
  const strip = document.getElementById('email-lib-accounts');
  if (!strip) return;
  strip.style.display = 'flex';
  strip.innerHTML = loadingHtml('Loading accounts…');
}

function _renderAccountsError() {
  const strip = document.getElementById('email-lib-accounts');
  if (!strip) return;
  strip.style.display = 'flex';
  strip.innerHTML = errorHtml({
    text: 'Could not load the mail accounts.', compact: true,
    action: { label: 'Retry', data: { emailAccountsRetry: '1' } },
  });
  strip.querySelector('[data-email-accounts-retry]')?.addEventListener('click', () => {
    _renderAccountsLoading();
    _loadAccounts({ force: true }).catch(() => {});
  });
}

export function _openEmailAccountWizard() {
  import('../settings/wizards/wizardRunner.js')
    .then(m => m.openWizard('email_account', {
      onClose: async () => {
        await _loadAccounts({ force: true }).catch(() => {});
        if ((state._libAccounts || []).length) _loadEmails({ force: true }).catch(() => {});
      },
    }))
    .catch(() => _openSettingsTab('email'));
}

export function _openSettingsTab(tab) {
  if (tab === 'integrations' && window.adminModule && typeof window.adminModule.open === 'function') {
    window.adminModule.open('integrations');
    return;
  }
  if (settingsModule && typeof settingsModule.open === 'function') {
    settingsModule.open(tab || 'email');
    return;
  }
  const modal = document.getElementById('settings-modal');
  if (!modal) return;
  modal.classList.remove('hidden');
  const tabBtn = modal.querySelector(`[data-settings-tab="${tab || 'email'}"]`);
  if (tabBtn) tabBtn.click();
}

export function _openGlobalEmailSettings(focus) {
  const host = document.getElementById('settings-email-preferences');
  if (host && focus) host.dataset.emailSettingsFocus = focus;
  _openSettingsTab('email');
  setTimeout(() => {
    const section = focus === 'show-tags'
      ? document.querySelector('#settings-email-preferences .email-settings-display-section')
      : document.querySelector(`#settings-email-preferences .email-settings-${focus || 'style'}-section`);
    if (section) {
      section.scrollIntoView?.({ block: 'nearest' });
    }
  }, 0);
}

export function _emailSetupHintHtml() {
  return '<div style="margin-top:6px;opacity:max(0.72, var(--dim-min));font-size:var(--text-xs);">' +
    'Setup: <a href="#" data-open-settings="integrations" style="color:var(--accent);text-decoration:underline;">Settings &rsaquo; Integrations</a>' +
    '</div>';
}

export function _wireEmailSetupHint(root) {
  root?.querySelectorAll?.('[data-open-settings]').forEach(link => {
    if (link.dataset.emailSetupBound === '1') return;
    link.dataset.emailSetupBound = '1';
    link.addEventListener('click', (e) => {
      e.preventDefault();
      _openSettingsTab(link.dataset.openSettings || 'integrations');
    });
  });
}

export async function _loadAccounts({ force = false } = {}) {
  const hasCachedAccounts = Array.isArray(state._libAccounts) && state._libAccounts.length;
  const accountsFresh = state._libAccountsLoadedAt && (Date.now() - state._libAccountsLoadedAt) < _LIB_ACCOUNTS_TTL_MS;
  if (!force && hasCachedAccounts && accountsFresh && state._libCanSend !== false) {
    if (!state._libAccountId) {
      const def = state._libAccounts.find(a => a.is_default) || state._libAccounts[0];
      state._libAccountId = def?.id || null;
      _publishActiveAccount();
    }
    state._libViewInlineImages = _readEmailInlineImagesPreference();
    _renderAccountsStrip();
    return true;
  }
  try {
    const d = await apiJson(`${API_BASE}/api/email/accounts`, { fallback: 'Could not load email accounts' });
    state._libAccounts = d.accounts || [];
    state._libCanSend = typeof d.can_send === 'boolean' ? d.can_send : null;
    state._libAccountsLoadedAt = Date.now();
  } catch (_) {
    if (!hasCachedAccounts) {
      state._libAccounts = [];
      _applyComposeAvailability();
      _renderAccountsError();
      return false;
    }
  }
  if (state._libAccountId && state._libAccounts.length && !state._libAccounts.some(a => a && a.id === state._libAccountId)) {
    state._libAccountId = null;
  }
  if (!state._libAccountId && state._libAccounts.length) {
    const def = state._libAccounts.find(a => a.is_default) || state._libAccounts[0];
    state._libAccountId = def.id;
    _publishActiveAccount();
  }
  state._libViewInlineImages = _readEmailInlineImagesPreference();
  _renderAccountsStrip();
  _refreshAccountUnreadHighlights().catch(() => {});
  return true;
}

export function _applyComposeAvailability() {
  const blocked = state._libCanSend === false;
  const btn = document.getElementById('email-lib-compose-btn');
  if (btn) {
    btn.disabled = blocked;
    if (blocked) btn.title = 'Set up a mail account with an SMTP server to send';
    else btn.removeAttribute('title');
  }
  const fab = document.getElementById('email-lib-fab');
  if (fab) fab.style.display = blocked ? 'none' : '';
}

export function _renderAccountsStrip() {
  _applyComposeAvailability();
  const strip = document.getElementById('email-lib-accounts');
  if (!strip) return;
  strip.style.display = 'flex';
  let html = '';
  const accounts = (state._libAccounts || []).slice().sort((a, b) => Number(!!b.is_default) - Number(!!a.is_default));
  const nameCounts = new Map();
  accounts.forEach(a => {
    const name = String(a.name || '').trim();
    if (name) nameCounts.set(name, (nameCounts.get(name) || 0) + 1);
  });
  for (const a of accounts) {
    const active = state._libAccountId === a.id ? ' active' : '';
    const accountAddress = a.from_address || a.imap_user || '';
    const accountName = String(a.name || '').trim();
    const accountLabel = accountName && nameCounts.get(accountName) > 1 && accountAddress
      ? `${accountName} · ${accountAddress}`
      : (accountName || accountAddress || 'account');
    const unread = _accountUnreadState.get(String(a.id || '')) || {};
    const unreadCount = Number(unread.unreadCount || 0);
    const unreadClass = unreadCount > 0 ? ' email-account-has-unread' : '';
    const unreadTitle = unreadCount > 0 ? ` · ${unreadCount > 999 ? '999+' : unreadCount} unread` : '';
    const away = state._libAutoReplyActive && state._libAccountId === a.id;
    const label = away ? (accountAddress || accountLabel) : accountLabel;
    const awayLabel = away ? '<span class="email-account-away-label">(AWAY)</span>' : '';
  const unreadDot = unreadCount > 0
      ? `<span class="email-account-unread-dot" aria-hidden="true"></span>`
      : '';
    html += `<span class="gallery-chip-wrap" style="position:relative;display:inline-flex;align-items:center;">`
         + `<button class="memory-toolbar-btn gallery-chip email-account-chip${active}${unreadClass}" data-acc-id="${esc(a.id)}" title="${esc(a.from_address || a.imap_user || '')}${away ? ' · auto reply active' : ''}${unreadTitle}" style="padding-right:24px;">${unreadDot}${awayLabel}<span class="email-account-chip-label">${esc(label)}</span>${unreadCount > 0 ? `<span class="email-account-unread-count">${unreadCount > 999 ? '999+' : unreadCount}</span>` : ''}</button>`
         + `</span>`;
  }
  strip.innerHTML = html;
  strip.querySelectorAll('button[data-acc-id]').forEach(btn => {
    btn.addEventListener('click', async () => {
      const nextAccountId = btn.dataset.accId || null;
      if ((state._libAccountId || null) === nextAccountId) return;
      if (String(state._libFilter || '').startsWith('tag:')) {
        state._libFilter = 'all';
        const filterEl = document.getElementById('email-lib-filter');
        if (filterEl) filterEl.value = 'all';
      }
      state._libSearchPills = (state._libSearchPills || []).filter((pill) => {
        const value = String(pill?.value || pill?.text || '');
        return pill?.type !== 'filter' || !value.includes('tag:');
      });
      state._libAccountId = nextAccountId;
      state._libViewInlineImages = _readEmailInlineImagesPreference(nextAccountId);
      _publishActiveAccount();
      _renderAccountsStrip();
      _renderFilterPickerCurrent();
      _syncSearchOptionsMenu();
      _renderSearchPills();
      _loadEmailsFresh({ force: true, useCache: true, refreshAfterCache: true, showRefreshSpinner: true });
      _noteEmailView('push');
      _loadFolders({ resetMissing: true }).catch(() => {});
      _refreshUnreadBadge({ syncAutoReplyTitle: true }).catch(() => {});
      _refreshAccountUnreadHighlights().catch(() => {});
    });
  });
  if (!strip._scrollWired) {
    strip._scrollWired = true;
    strip.addEventListener('wheel', (e) => {
      if (strip.scrollWidth <= strip.clientWidth) return;
      if (Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return;
      e.preventDefault();
      strip.scrollLeft += e.deltaY;
    }, { passive: false });
    let dragging = false;
    let startX = 0;
    let startScroll = 0;
    let moved = 0;
    strip.style.cursor = 'grab';
    strip.addEventListener('mousedown', (e) => {
      if (e.button !== 0) return;
      dragging = true;
      moved = 0;
      startX = e.pageX;
      startScroll = strip.scrollLeft;
      strip.style.cursor = 'grabbing';
      strip.style.userSelect = 'none';
    });
    window.addEventListener('mousemove', (e) => {
      if (!dragging) return;
      const dx = e.pageX - startX;
      moved = Math.max(moved, Math.abs(dx));
      strip.scrollLeft = startScroll - dx;
    }, { signal: _libSignal() });
    window.addEventListener('mouseup', () => {
      if (!dragging) return;
      dragging = false;
      strip.style.cursor = 'grab';
      strip.style.userSelect = '';
    }, { signal: _libSignal() });
    strip.addEventListener('click', (e) => {
      if (moved > 5) { e.stopPropagation(); e.preventDefault(); moved = 0; }
    }, true);
  }
  _publishActiveAccount();
}

export async function _refreshAccountUnreadHighlights() {
  const accounts = Array.isArray(state._libAccounts) ? state._libAccounts.slice() : [];
  if (!accounts.length) return;
  const seq = ++_accountUnreadSeq;
  const next = new Map();
  await Promise.all(accounts.map(async (a) => {
    const id = String(a && a.id || '');
    if (!id) return;
    try {
      const data = await sharedGetJson(emailApiUrl('/api/email/unread-state', {
        folder: 'INBOX',
        account_id: id,
      })).catch(() => null);
      if (!data) return;
      next.set(id, {
        unreadCount: Number(data.unread_count || 0),
        maxUid: Number(data.max_uid || 0),
      });
    } catch (_) {}
  }));
  if (seq !== _accountUnreadSeq) return;
  _accountUnreadState = next;
  _renderAccountsStrip();
}

export async function _loadFolders({ resetMissing = false, live = false } = {}) {
  const seq = ++_libFolderSeq;
  const accountAtStart = state._libAccountId || '';
  try {
    const res = await fetch(emailApiUrl('/api/email/folders', {
      account_id: accountAtStart || undefined,
      cached_only: live ? undefined : 1,
    }));
    let data = await res.json();
    if (seq !== _libFolderSeq || accountAtStart !== (state._libAccountId || '')) return;
    const sel = document.getElementById('email-lib-folder');
    if (!sel || !data.folders) return;
    state._libFolders = data.folders;
    const resolvedFolder = _resolveEmailFolderAlias(state._libFolder);
    if (resolvedFolder !== state._libFolder && data.folders.includes(resolvedFolder)) {
      state._libFolder = resolvedFolder;
    }
    if (resetMissing && state._libFolder !== '__scheduled__' && !data.folders.includes(state._libFolder)) {
      state._libFolder = data.folders.includes('INBOX') ? 'INBOX' : (data.folders[0] || 'INBOX');
      state._libFilter = 'all';
      state._libSearch = '';
      state._libHasAttachments = false;
      _libListCache.clear();
      const searchEl = document.getElementById('email-lib-search');
      const filterEl = document.getElementById('email-lib-filter');
      const attachEl = document.getElementById('email-attachments-btn');
      if (searchEl) searchEl.value = '';
      if (filterEl) filterEl.value = 'all';
      if (attachEl) attachEl.classList.remove('active');
      _syncUnreadWindowGlow();
      _syncReminderClearButton();
    }
    sel.innerHTML = '';
    const folderHeader = document.createElement('option');
    folderHeader.disabled = true;
    folderHeader.textContent = '─────────';
    sel.appendChild(folderHeader);
    const { priority, others } = sortedFolders(data.folders);
    for (const f of priority) {
      const opt = document.createElement('option');
      opt.value = f;
      opt.textContent = folderDisplayName(f);
      if (f === state._libFolder) opt.selected = true;
      sel.appendChild(opt);
    }
    for (const f of others) {
      const opt = document.createElement('option');
      opt.value = f;
      opt.textContent = folderDisplayName(f);
      if (f === state._libFolder) opt.selected = true;
      sel.appendChild(opt);
    }
    if (!data.folders.some(f => /trash|bin|deleted/i.test(String(f)))) {
      const trashOpt = document.createElement('option');
      trashOpt.value = 'Trash';
      trashOpt.textContent = 'Trash';
      if (String(state._libFolder).toLowerCase() === 'trash') trashOpt.selected = true;
      sel.appendChild(trashOpt);
    }
    const hasDraftsFolder = data.folders.some(f => String(f).toLowerCase().includes('draft'));
    if (!hasDraftsFolder) {
      const draftOpt = document.createElement('option');
      draftOpt.value = 'Drafts';
      draftOpt.textContent = 'Drafts';
      if (String(state._libFolder).toLowerCase() === 'drafts') draftOpt.selected = true;
      sel.appendChild(draftOpt);
    }
    const schedOpt = document.createElement('option');
    schedOpt.value = '__scheduled__';
    schedOpt.textContent = _scheduledFolderLabel();
    if (state._libFolder === '__scheduled__') schedOpt.selected = true;
    sel.appendChild(schedOpt);
	    sel.value = state._libFolder;
	    _renderFolderPicker();
	  } catch (e) {}
	}

function _crossFolderCandidates() {
  const available = Array.isArray(state._libFolders) ? state._libFolders.filter(Boolean) : [];
  const lower = new Map(available.map(f => [String(f).toLowerCase(), f]));
  const pick = (patterns, fallback) => {
    for (const p of patterns) {
      const direct = lower.get(String(p).toLowerCase());
      if (direct) return direct;
    }
    const match = available.find(f => patterns.some(p => String(f).toLowerCase().includes(String(p).toLowerCase())));
    return match || fallback;
  };
  const candidates = [
    pick(['INBOX'], 'INBOX'),
    pick(['[Gmail]/Sent Mail', 'Sent Mail', 'Sent Items', 'INBOX.Sent', 'Sent'], '[Gmail]/Sent Mail'),
    pick(['Archive', '[Gmail]/All Mail', 'All Mail'], '[Gmail]/All Mail'),
  ];
  return Array.from(new Set(candidates.filter(Boolean)));
}

function _findEmailFolder(patterns, fallback) {
  const available = Array.isArray(state._libFolders) ? state._libFolders.filter(Boolean) : [];
  const lower = new Map(available.map(f => [String(f).toLowerCase(), f]));
  for (const p of patterns) {
    const direct = lower.get(String(p).toLowerCase());
    if (direct) return direct;
  }
  return available.find(f => patterns.some(p => String(f).toLowerCase().includes(String(p).toLowerCase()))) || fallback;
}

export function _resolveEmailFolderAlias(folder) {
  const raw = String(folder || '').trim();
  const key = raw.toLowerCase();
  if (!raw || key === 'inbox' || raw === '__scheduled__') return raw || 'INBOX';
  if (key === 'sent' || key === 'sent mail' || key === 'sent items') {
    return _findEmailFolder(['[Gmail]/Sent Mail', '[Google Mail]/Sent Mail', 'Sent Mail', 'Sent Items', 'INBOX.Sent', 'Sent'], raw);
  }
  if (key === 'archive' || key === 'archives' || key === 'all mail' || key === 'archive / all mail') {
    return _findEmailFolder(['[Gmail]/All Mail', '[Google Mail]/All Mail', 'All Mail', 'Archive', 'Archives'], raw);
  }
  if (key === 'starred' || key === 'favorites' || key === 'flagged') {
    return _findEmailFolder(['[Gmail]/Starred', '[Google Mail]/Starred', 'Starred', 'Flagged'], raw);
  }
  if (key === 'junk' || key === 'spam') {
    return _findEmailFolder(['[Gmail]/Spam', '[Google Mail]/Spam', 'Spam', 'Junk'], raw);
  }
  if (key === 'trash' || key === 'bin' || key === 'deleted') {
    return _findEmailFolder(['[Gmail]/Trash', '[Google Mail]/Trash', '[Gmail]/Bin', 'Trash', 'Bin', 'Deleted Messages', 'Deleted Items'], raw);
  }
  if (key === 'draft' || key === 'drafts') {
    return _findEmailFolder(['[Gmail]/Drafts', '[Google Mail]/Drafts', 'Drafts', 'Draft', 'INBOX.Drafts'], raw);
  }
  return raw;
}

export function _sentFolderName() {
  return _findEmailFolder(['[Gmail]/Sent Mail', 'Sent Mail', 'Sent Items', 'INBOX.Sent', 'Sent'], 'Sent');
}

function _folderIcon(value) {
  const v = String(value || '').toLowerCase();
  if (value === '__scheduled__') {
    return icon('hourglass', { size: 13 });
  }
  if (v.includes('sent')) {
    return icon('send', { size: 13 });
  }
  if (v.includes('star') || v.includes('favorite')) {
    return icon('star', { size: 13, fill: true });
  }
  if (v.includes('archive') || v.includes('all mail')) {
    return icon('archive', { size: 13 });
  }
  if (v.includes('junk') || v.includes('spam')) {
    return icon('slash', { size: 13 });
  }
  if (v.includes('trash') || v.includes('bin')) {
    return icon('trash-2', { size: 13 });
  }
  if (v.includes('draft')) {
    return icon('square-pen', { size: 13 });
  }
  if (v === 'inbox' || v.includes('inbox')) {
    return icon('inbox', { size: 13 });
  }
  return icon('folder', { size: 13 });
}

export function _renderFolderPicker() {
  const sel = document.getElementById('email-lib-folder');
  const btn = document.getElementById('email-folder-btn');
  const menu = document.getElementById('email-folder-menu');
  if (!sel || !btn || !menu) return;
  const value = sel.value || state._libFolder || 'INBOX';
  const selectedOpt = [...sel.options].find(o => o.value === value && !o.disabled);
  const label = selectedOpt?.textContent || folderDisplayName(value);
  const iconWrap = btn.querySelector('.email-folder-current-icon');
  const labelEl = btn.querySelector('.email-folder-label');
  if (iconWrap) iconWrap.innerHTML = _folderIcon(value);
  if (labelEl) labelEl.textContent = label;
  const rows = [];
  for (const opt of sel.children) {
    if (opt.disabled) {
      rows.push('<div class="email-filter-group email-folder-group">Folders</div>');
      continue;
    }
    rows.push(`<button type="button" role="option" class="email-filter-item email-folder-item" data-value="${esc(opt.value)}">
      <span class="email-filter-item-icon">${_folderIcon(opt.value)}</span>
      <span class="email-filter-item-label">${esc(opt.textContent || folderDisplayName(opt.value))}</span>
    </button>`);
  }
  menu.innerHTML = rows.join('');
}

export function _initFolderPicker() {
  const sel = document.getElementById('email-lib-folder');
  const picker = document.getElementById('email-folder-picker');
  const btn = document.getElementById('email-folder-btn');
  const menu = document.getElementById('email-folder-menu');
  if (!sel || !picker || !btn || !menu || picker._wired) return;
  picker._wired = true;
  let dismiss = () => {};
  const finishClose = () => {
    menu.hidden = true;
    btn.setAttribute('aria-expanded', 'false');
    dismiss = () => {};
  };
  const open = () => {
    const filterMenu = document.getElementById('email-filter-menu');
    const filterBtn = document.getElementById('email-filter-btn');
    filterMenu?._dismiss?.();
    if (filterMenu && !filterMenu.hidden) filterMenu.hidden = true;
    if (filterBtn) filterBtn.setAttribute('aria-expanded', 'false');
    _renderFolderPicker();
    menu.hidden = false;
    btn.setAttribute('aria-expanded', 'true');
    dismiss = bindMenuDismiss(menu, finishClose, e => !picker.contains(e.target));
  };
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (menu.hidden) open(); else dismiss();
  });
  menu.addEventListener('click', (e) => {
    const item = e.target.closest('.email-folder-item');
    if (!item) return;
    sel.value = item.dataset.value;
    sel.dispatchEvent(new Event('change', { bubbles: true }));
    dismiss();
  });
  document.addEventListener('click', (e) => {
    if (!menu.hidden && !picker.contains(e.target)) dismiss();
  }, { signal: _libSignal() });
  _renderFolderPicker();
}

export async function _refreshUnreadBadge({ unreadCountOverride = null, preserveAutoReplyTitle = false, syncAutoReplyTitle = false } = {}) {
  const badge = document.getElementById('email-lib-unread-badge');
  if (!badge) return;
  if (!state._libAccountId && !state._libAccountsLoadedAt) {
    if (syncAutoReplyTitle) _badgeTitleSyncPending = true;
    return;
  }
  if (_badgeTitleSyncPending) {
    _badgeTitleSyncPending = false;
    syncAutoReplyTitle = true;
  }
  const refreshSeq = ++state._autoReplyRefreshSeq;
  const accountAtStart = String(state._libAccountId || '');
  try {
    const folder = state._libFolder || 'INBOX';
    const autoReplyBadge = document.getElementById('email-lib-auto-reply-badge');
    if (folder === '__scheduled__') {
      badge.style.display = 'none';
      if (syncAutoReplyTitle && !preserveAutoReplyTitle) _syncEmailAutoReplyTitle(false);
      return;
    }
    const cfg = await _fetchEmailSettingsConfig().catch(() => null);
    if (refreshSeq !== state._autoReplyRefreshSeq || accountAtStart !== String(state._libAccountId || '')) return;
    if (!cfg) return;
    const awayActive = _isAutoReplyActiveForCurrentAccount(cfg);
    if (!preserveAutoReplyTitle) {
      const awayChanged = state._libAutoReplyActive !== awayActive;
      state._libAutoReplyActive = awayActive;
      if (awayChanged) _renderAccountsStrip();
      if (syncAutoReplyTitle && typeof state._libAutoReplyDraftActive !== 'boolean') {
        _syncEmailAutoReplyTitle(awayActive);
      }
    }
    if (autoReplyBadge) {
      autoReplyBadge.title = awayActive ? 'Auto Reply is active - open settings' : 'Auto Reply is off';
    }
    let n;
    if (unreadCountOverride !== null && unreadCountOverride !== undefined) {
      n = Math.max(0, Number(unreadCountOverride) || 0);
    } else {
      const data = await sharedGetJson(emailApiUrl('/api/email/unread-state', {
        folder,
        account_id: state._libAccountId || undefined,
      }));
      n = data.unread_count || 0;
    }
    _syncUnreadTabBadge(n);
    if (folder === 'INBOX') _syncCurrentAccountUnreadCount(n);
    badge.classList.remove('email-lib-away-badge');
    if (state._libFilter === 'unread') {
      try {
        const allRes = await fetch(`${API_BASE}/api/email/list?folder=${encodeURIComponent(folder)}${_acct()}&limit=1&filter=all`);
        const allData = await allRes.json();
        const t = allData.total || 0;
        badge.textContent = `${t} all`;
        badge.title = 'Show all emails';
        badge.dataset.mode = 'unread';
        badge.style.display = '';
      } catch (_) {
        badge.textContent = 'Show all';
        badge.title = 'Show all emails';
        badge.dataset.mode = 'unread';
        badge.style.display = '';
      }
    } else if (n > 0) {
      badge.textContent = n > 999 ? '999+ unread' : `${n} unread`;
      badge.title = 'Show unread emails';
      badge.dataset.mode = 'unread';
      badge.style.display = '';
    } else {
      delete badge.dataset.mode;
      badge.style.display = 'none';
    }
  } catch (_) { _syncUnreadTabBadge(0); }
}
