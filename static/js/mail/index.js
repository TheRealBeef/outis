import { errorHtml, loadingHtml } from '../ui/widgets/panelStates.js';
import { styledConfirm, showToast, isStyledDialogOpen } from '../ui/widgets/ui.js?v=20261027b9';
import * as Modals from '../ui/window/modalManager.js';
import { makeWindowDraggable } from '../ui/window/drag.js';
import { state } from './state.js';
import { dockBesideDocument } from '../ui/window/modalSnap.js';
import { emailLibraryConfig } from '../ui/boot/lazyModules.js';
import { showEmailDeleteOverlay as _showEmailDeleteOverlay } from './deleteOverlay.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
// Shared tool-window builder; inner Escape only for front window.
import { isEscapeTarget, buildToolWindow, closeToolWindow, settleClosingWindow } from '../ui/window/shell.js';
import { _bulkAction, _showBulkActionsMenu, mailSelect } from './menus.js';
import {
  _bindEmailSettingsPageControls,
  _emailCleanupSettingsHtml,
  _emailDisplaySettingsHtml,
  _emailSettingsAccountSelectHtml,
  _emailSettingsFormHtml,
  _emailWritingStyleHtml,
  _fetchEmailSettingsConfig,
  _fetchEmailWritingStyle,
  _hideEmailSettingsPage,
  _isAutoReplyActiveForCurrentAccount,
  _readEmailInlineImagesPreference,
  _showEmailSettingsPage,
  _syncAutoReplyCalendarEvent,
  _syncEmailAutoReplyTitle,
  _bindEmailDefaultPick,
} from './settingsPage.js';
import { registerView, pushView, replaceView } from '../ui/window/viewHistory.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import {
  _cancelEmailPrewarm,
  _exitEmailReaderModeForList,
  _initMobileEmailPullRefresh,
  _loadEmails,
  _loadEmailsFresh,
  _publishActiveAccount,
  _refreshEmailLibraryFromUi,
  _rememberedEmailAccountId,
  _renderEmailSyncStatus,
  _resetEmailListForFreshLoad,
} from './list.js';
import { _renderEmailLoading } from './cards.js';
import { _isEmailTypingTarget, _selectEmailReaderContents, _toggleCardPreview } from './cardReader.js';
import {
  _filterOptionsHtml,
  _initEmailSearchChipBar,
  _initFilterPicker,
  _loadEmailReminderBellVisibility,
  _loadSpecFilters,
  _renderFilterPickerCurrent,
  _renderSearchPills,
  _setEmailListFilter,
  _syncReminderClearButton,
  _syncSearchOptionsMenu,
  _syncUnreadWindowGlow,
  _toggleEmailAttachmentFilter,
  _toggleUnreadEmails,
} from './search.js';
import {
  _initFolderPicker,
  _loadAccounts,
  _loadFolders,
  _openGlobalEmailSettings,
  _refreshAccountUnreadHighlights,
  _refreshUnreadBadge,
  _renderAccountsLoading,
  _renderAccountsStrip,
  _renderFolderPicker,
  _resolveEmailFolderAlias,
} from './accounts.js';
import { _acct, _animateEmailCardRemoval, _deleteEmailAndAdvance } from './actions.js';
import { upgradeDateFields } from '../ui/widgets/dateField.js';

const API_BASE = window.location.origin;
let _emailUnreadChipClickWired = false;

// Focus on open so Escape follows front window. Search on desktop; title on phones (no keyboard).
export function _focusEmailOnOpen(modal) {
  let target = window.innerWidth > 768 ? modal.querySelector('#email-lib-search') : null;
  if (target && !target.getClientRects().length) target = null;
  if (!target) {
    target = modal.querySelector('#email-lib-title');
    target?.setAttribute('tabindex', '-1');
    if (target) {
      target.setAttribute('data-open-focus', '');
      const drop = () => { target.removeAttribute('data-open-focus'); target.removeEventListener('blur', drop); };
      target.addEventListener('blur', drop);
    }
  }
  try { target?.focus({ preventScroll: true }); } catch (_) { /* detached */ }
}

function _dockEmailForDocument(modal) {
  return dockBesideDocument(modal);
}

export function _prepareEmailWindowForDocument(modal) {
  if (window.innerWidth <= 768) return true;
  if (!modal) return false;
  _dockEmailForDocument(modal);
  return false;
}

function _wireUnreadTabClick() {
  if (_emailUnreadChipClickWired) return;
  _emailUnreadChipClickWired = true;
  document.addEventListener('click', (e) => {
    const chip = e.target?.closest?.('.minimized-dock-chip[data-modal-id="email-lib-modal"][data-email-unread-label]');
    if (!chip || e.target?.classList?.contains('minimized-dock-x')) return;
    setTimeout(_toggleUnreadEmails, 0);
  });
}

export { _showEmailDeleteOverlay };

let _libSyncTicker = null;

export function initEmailLibrary(config) {
  state._docModule = config.documentModule;
  const onEmailClick = config.onEmailClick;
  state._onEmailClick = typeof onEmailClick === 'function' ? (options = {}) => {
    const accountId = String(state._libAccountId || '');
    const libraryFolder = String(state._libFolder || 'INBOX');
    const messageFolder = String(options.email?.folder || libraryFolder);
    const mailboxGeneration = state._emailMailboxGeneration;
    const mailboxContext = Object.freeze({
      accountId,
      libraryFolder,
      messageFolder,
      mailboxGeneration,
      isCurrent: () => (
        String(state._libAccountId || '') === accountId &&
        String(state._libFolder || 'INBOX') === libraryFolder &&
        state._emailMailboxGeneration === mailboxGeneration
      ),
    });
    return onEmailClick({ ...options, mailboxContext });
  } : null;
}

{ const lazyConfig = emailLibraryConfig(); if (lazyConfig) initEmailLibrary(lazyConfig); }

export function isOpen() { return state._libOpen; }

const EMAIL_VIEW_KEY = 'email';
let _emailViewRoot = null;

function _emailViewNow(uid = null) {
  const v = { account: state._libAccountId || null, folder: state._libFolder || 'INBOX' };
  if (uid != null && uid !== '') v.uid = String(uid);
  return v;
}

export function _noteEmailView(step, uid = null) {
  if (!state._libOpen || step === 'none') return;
  if (step === 'replace') replaceView(EMAIL_VIEW_KEY, _emailViewNow(uid));
  else pushView(EMAIL_VIEW_KEY, _emailViewNow(uid));
}

function _expandEmailCardByUid(uid) {
  const grid = document.getElementById('email-lib-grid');
  const card = grid?.querySelector(`.doclib-card[data-uid="${CSS.escape(String(uid))}"]`);
  const em = (state._libEmails || []).find(e => String(e.uid) === String(uid));
  if (!card || !em) return false;
  if (!card.classList.contains('doclib-card-expanded')) _toggleCardPreview(card, em);
  return true;
}

function _restoreEmailView(view) {
  const modal = document.getElementById('email-lib-modal');
  if (!state._libOpen || !modal) return false;
  const v = view || _emailViewRoot || _emailViewNow();
  if (modal.classList.contains('email-settings-mode')) _hideEmailSettingsPage();
  const account = v.account || null;
  const folder = v.folder || 'INBOX';
  const accountChanged = account !== (state._libAccountId || null);
  if (accountChanged || folder !== (state._libFolder || 'INBOX')) {
    if (accountChanged) {
      if (String(state._libFilter || '').startsWith('tag:')) {
        state._libFilter = 'all';
        const filterEl = document.getElementById('email-lib-filter');
        if (filterEl) filterEl.value = 'all';
      }
      state._libAccountId = account;
      state._libViewInlineImages = _readEmailInlineImagesPreference(account);
      _publishActiveAccount();
      _renderAccountsStrip();
      _renderFilterPickerCurrent();
      _syncSearchOptionsMenu();
    }
    state._libFolder = folder;
    const sel = document.getElementById('email-lib-folder');
    if (sel) sel.value = folder;
    _renderFolderPicker();
    _renderSearchPills();
    state._libPendingExpandUid = v.uid || null;
    const loaded = _loadEmailsFresh({ showRefreshSpinner: accountChanged });
    if (accountChanged) {
      _loadFolders({ resetMissing: true }).catch(() => {});
      _refreshUnreadBadge({ syncAutoReplyTitle: true }).catch(() => {});
      _refreshAccountUnreadHighlights().catch(() => {});
    }
    return loaded.catch(() => {});
  }
  if (v.uid) return _expandEmailCardByUid(v.uid);
  _exitEmailReaderModeForList();
  return true;
}

registerView(EMAIL_VIEW_KEY, _restoreEmailView);

export async function openEmailFromTool(target, isCurrent = () => true) {
  const data = await apiJson(`${API_BASE}/api/email/accounts`, { fallback: 'Could not load email accounts' });
  const key = String(target.account || '').trim().toLowerCase();
  const matches = (data.accounts || []).filter(account =>
    [account.id, account.from_address, account.imap_user, account.name]
      .some(value => value && String(value).trim().toLowerCase() === key));
  if (matches.length !== 1) throw new Error('Could not uniquely identify the email account');
  if (!/^\d+$/.test(String(target.uid || ''))) throw new Error('Invalid email message ID');
  if (!isCurrent()) return;
  openEmailLibrary({ uid: String(target.uid), folder: target.folder || 'INBOX', account_id: matches[0].id });
}

let _libAbort = null;

export function _libSignal() { return _libAbort ? _libAbort.signal : undefined; }

export function openEmailLibrary(opts = {}) {
  // Foreground email wins: cancel idle callback, abort optional request.
  _cancelEmailPrewarm();
  _loadSpecFilters();
  const previousLibraryWasOpen = state._libOpen;
  const previousAccountId = state._libAccountId || '';
  const previousFolder = state._libFolder || 'INBOX';
  const previousFilter = state._libFilter || 'all';
  const previousSearch = state._libSearch || '';
  const previousEmails = Array.isArray(state._libEmails) ? state._libEmails.slice() : [];

  // Clean stale DOM, incl. closing one, so ids never collide.
  settleClosingWindow('email-lib-modal');
  const existing = document.getElementById('email-lib-modal');
  if (existing) existing.remove();
  _libAbort?.abort();
  _libAbort = new AbortController();
  if (state._libEscHandler) {
    document.removeEventListener('keydown', state._libEscHandler, true);
    state._libEscHandler = null;
  }
  state._libEscLayer?.drop();
  state._libEscLayer = null;
  state._emailMailboxGeneration += 1;
  state._libOpen = true;
  if (window.innerWidth <= 768) document.body.classList.add('email-front');
  state._libOffset = 0;
  state._libSearch = '';
  state._libSearchDraft = '';
  mailSelect.exit({ render: false });
  state._libSearchPills = [];
  state._libSuggestionCache = null;
  state._libFilter = 'all';
  state._libHasAttachments = false;
  state._libJustOpened = true;
  if (Object.prototype.hasOwnProperty.call(opts, 'account_id')) {
    state._libAccountId = opts.account_id || null;
    _publishActiveAccount();
  } else if (!state._libAccountId) {
    const rememberedAccount = _rememberedEmailAccountId();
    if (rememberedAccount) {
      state._libAccountId = rememberedAccount;
      _publishActiveAccount();
    }
  }
  state._libViewInlineImages = _readEmailInlineImagesPreference();
  if (opts.folder) state._libFolder = opts.folder;
  state._libPendingExpandUid = opts.uid || null;
  _emailViewRoot = { account: state._libAccountId || null, folder: state._libFolder || 'INBOX' };
  if (previousLibraryWasOpen) replaceView(EMAIL_VIEW_KEY, null);
  if (opts.uid) {
    const wanted = String(opts.uid);
    setTimeout(() => {
      if (String(state._libPendingExpandUid || '') !== wanted || state._libLoading) return;
      state._libPendingExpandUid = null;
      showToast('That email is not in this folder any more.');
    }, 8000);
  }

  const sameMailbox = previousLibraryWasOpen
    && previousAccountId === (state._libAccountId || '')
    && previousFolder === (state._libFolder || 'INBOX')
    && previousFilter === 'all'
    && !previousSearch
    && previousEmails.length > 0;
  state._libEmails = sameMailbox ? previousEmails : [];
  state._libTotal = sameMailbox ? Math.max(state._libTotal || 0, previousEmails.length) : 0;

  const win = buildToolWindow({
    id: 'email-lib-modal',
    titleId: 'email-lib-title',
    closeId: 'email-lib-close',
    title: 'Email',
    icon: icon('mail', { size: 14 }),
    headerExtras: `<button class="email-settings-header-back" id="email-settings-header-back" type="button" title="Back" aria-label="Back" style="display:none;">
          ${icon('arrow-left', { size: 13 })}
          <span>Back</span>
        </button>`,
    gear: 'email',
    contentClass: 'email-lib-modal-content',
    drag: false,
    onClose: () => closeEmailLibrary(),
    body: _emailLibraryBodyHtml(),
  });
  const modal = win.modal;
  const titleSpan = modal.querySelector('#email-lib-title > span');
  titleSpan.id = 'email-lib-title-text';
  titleSpan.insertAdjacentHTML('afterend', `
          <span id="email-lib-auto-reply-status-dot" class="email-lib-auto-reply-status-dot" aria-label="Auto Reply active" title="Auto Reply active" style="display:none"></span>
          <span id="email-lib-auto-reply-badge" class="email-lib-auto-reply-badge" role="button" tabindex="0" title="Auto Reply is active" style="display:none">Auto Reply</span>
          <span id="email-lib-unread-badge" class="email-lib-unread-badge" role="button" tabindex="0" title="Show unread emails" style="display:none"></span>
          <span id="email-lib-stats" class="memory-count tool-window-stats"></span>`);

  function _emailLibraryBodyHtml() {
    return `
      <div class="modal-body" style="display:flex;flex-direction:column;gap:10px;overflow:hidden;">
        <div class="admin-card" style="flex:1;flex-direction:column;display:flex;overflow:hidden;">
          <div class="email-accounts-row">
            <div id="email-lib-accounts" style="display:flex;gap:4px;flex:1;min-width:0;"></div>
          </div>
          <div class="memory-toolbar">
            <div class="memory-category-filters">
              <div class="email-folder-picker" id="email-folder-picker" style="flex:1;min-width:0;position:relative;">
                <select class="memory-sort-select email-folder-select-control" id="email-lib-folder" style="display:none;">
                  <option value="INBOX">Inbox</option>
                </select>
                <button type="button" class="email-filter-btn email-folder-btn" id="email-folder-btn" aria-haspopup="listbox" aria-expanded="false">
                  <span class="email-filter-current"><span class="email-filter-icon email-folder-current-icon"></span><span class="email-filter-label email-folder-label">Inbox</span></span>
                  ${icon('chevron-down', { size: 10, cls: 'email-filter-caret' })}
                </button>
                <div class="email-filter-menu email-folder-menu" id="email-folder-menu" role="listbox" hidden></div>
              </div>
              <!-- Hidden native select kept as the source of truth — all
                   existing change handlers still fire via the custom picker
                   dispatching 'change' on it. -->
              <select class="memory-sort-select" id="email-lib-filter" style="display:none;">
                ${_filterOptionsHtml()}
              </select>
              <div class="email-filter-picker" id="email-filter-picker" style="flex:1;min-width:0;position:relative;">
                <button type="button" class="email-filter-btn" id="email-filter-btn" aria-haspopup="listbox" aria-expanded="false">
                  <span class="email-filter-current"><span class="email-filter-icon"></span><span class="email-filter-label">All</span></span>
                  ${icon('chevron-down', { size: 10, cls: 'email-filter-caret' })}
                </button>
                <div class="email-filter-menu" id="email-filter-menu" role="listbox" hidden></div>
              </div>

              <button class="memory-toolbar-btn email-compose-jiggle" id="email-lib-compose-btn">
                ${icon('mail', { size: 11, attrs: 'style="vertical-align:-2px;margin-right:3px;"' })}
                New
              </button>
              <button class="memory-toolbar-btn email-filter-select-btn" id="email-lib-select-btn">${icon('circle-dot', { size: 11, cls: 'memory-select-btn-icon', attrs: 'style="vertical-align:-2px;margin-right:3px;"' })}Select</button>
              <button class="memory-toolbar-btn email-filter-refresh-btn" id="email-lib-refresh-btn" title="Refresh">
                ${icon('arrow-right-left', { size: 11, attrs: 'style="vertical-align:-1px;"' })}
              </button>
              <button class="memory-toolbar-btn email-reminders-clear-btn hidden" id="email-reminders-clear-btn" title="Delete Outis reminder emails forever">
                ${icon('trash-2', { size: 11, attrs: 'style="vertical-align:-1px;"' })}
                Clear
              </button>
            </div>
            <div class="email-search-row" style="display:flex;gap:6px;align-items:flex-start;">
            <div class="email-search-wrap" style="position:relative;flex:1;min-width:140px;">
              <div class="email-lib-chip-bar memory-search-input" id="email-lib-chip-bar" style="width:100%;padding-right:36px;padding-left:26px;display:flex;align-items:center;flex-wrap:nowrap;gap:4px;cursor:text;min-height:30px;position:relative;">
                ${icon('search', { size: 13, cls: 'email-lib-chip-bar-icon', attrs: 'style="position:absolute;left:8px;top:50%;transform:translateY(-50%);pointer-events:none;color:var(--accent);"' })}
                <span id="email-lib-pills" style="display:flex;align-items:center;gap:4px;min-width:0;max-width:calc(100% - 70px);overflow-x:auto;overflow-y:hidden;scrollbar-width:none;flex:0 1 auto;"></span>
                <input type="text" id="email-lib-search" placeholder="Search by name or text" autocomplete="off" style="flex:1;min-width:80px;border:0;outline:none;background:transparent;color:inherit;font:inherit;padding:0;" />
                <button type="button" class="memory-toolbar-btn email-search-options-btn" id="email-search-options-btn" title="Search options" aria-label="Search options" aria-expanded="false">
                  ${icon('ellipsis', { size: 14 })}
                </button>
              </div>
              <div id="email-lib-suggest" style="display:none;position:absolute;top:calc(100% + 2px);left:0;right:0;z-index:60;background:var(--panel,var(--bg));border:1px solid var(--border);border-radius:6px;box-shadow:0 6px 18px rgba(0,0,0,0.25);max-height:240px;overflow-y:auto;"></div>
              <div class="email-search-options-menu" id="email-search-options-menu" hidden>
                <div class="email-search-options-title">Filter by...</div>
                <button type="button" class="dropdown-item-compact" data-email-search-option="undone"><span class="dropdown-icon email-search-option-icon">${icon('check', { size: 13 })}</span><span>Not done</span></button>
                <button type="button" class="dropdown-item-compact hidden" data-email-search-option="reminders"><span class="dropdown-icon email-search-option-icon">${icon('bell-dot', { size: 13 })}</span><span>Reminders</span></button>
                <button type="button" class="dropdown-item-compact" data-email-search-option="attachments"><span class="dropdown-icon email-search-option-icon">${icon('paperclip', { size: 13 })}</span><span>Attachments</span></button>
                <button type="button" class="dropdown-item-compact" data-email-search-option="date"><span class="dropdown-icon email-search-option-icon">${icon('calendar-days', { size: 13 })}</span><span>Date range</span></button>
                <div class="email-search-date-panel" hidden>
                  <label><span>From</span><input type="date" id="email-search-date-from"></label>
                  <label><span>To</span><input type="date" id="email-search-date-to"></label>
                  <div class="email-search-date-actions"><button type="button" data-email-date-clear>Clear</button><button type="button" data-email-date-apply>Apply</button></div>
                </div>
              </div>
            </div>
            </div>
          </div>
          <div id="email-lib-bulk" class="memory-bulk-bar hidden" style="margin-bottom:5px;">
            <label class="memory-bulk-check-all" title="Select all emails currently loaded in this view"><input type="checkbox" id="email-lib-select-all"> All in view</label>
            <span id="email-lib-selected-count">0 Selected</span>
            <button class="memory-toolbar-btn" id="email-lib-bulk-actions">${icon('funnel', { size: 11, attrs: 'style="vertical-align:-1px;margin-right:3px;"' })}Actions ${icon('chevron-down', { size: 9, attrs: 'style="opacity:0.55"' })}</button>
            <button class="memory-toolbar-btn" id="email-lib-bulk-delete">${icon('trash-2', { size: 11, attrs: 'style="vertical-align:-1px;margin-right:3px;"' })}Move to Trash</button>
            <button class="memory-toolbar-btn" id="email-lib-bulk-cancel" title="Cancel (Esc)" style="margin-left:4px;padding:3px 6px;">${icon('x', { size: 11 })}</button>
          </div>
          <div id="email-lib-grid" class="doclib-grid"></div>
          <div id="email-lib-sync-status" class="email-lib-sync-status" aria-live="polite"></div>
          <div id="email-lib-settings-page" class="email-settings-page" hidden></div>
          <button class="email-lib-fab" id="email-lib-fab" type="button" aria-label="New email">
            ${icon('mail', { size: 24 })}
            <span class="email-lib-fab-label">New</span>
          </button>
        </div>
      </div>
  `;
  }

  modal.style.display = 'flex';
  _syncEmailAutoReplyTitle(!!state._libAutoReplyActive);
  _refreshUnreadBadge({ syncAutoReplyTitle: true }).catch(() => {});
  document.getElementById('email-lib-grid')?.scrollTo(0, 0);
  modal.querySelector('.email-settings-body')?.scrollTo(0, 0);
  _renderEmailSyncStatus();
  if (_libSyncTicker) clearInterval(_libSyncTicker);
  _libSyncTicker = setInterval(_renderEmailSyncStatus, 30000);
  modal.style.cssText += 'pointer-events:none;background:transparent;';

  try {
    Modals.register('email-lib-modal', {
      label: 'Email',
      icon: 'M2 4h20v16H2zM22 7l-9.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7',
      closeFn: () => {
        const m = document.getElementById('email-lib-modal');
        if (m) m.classList.add('hidden');
      },
      restoreFn: () => {
        document.body.classList.add('email-front');
        if (window.innerWidth <= 768) {
          document.querySelectorAll('.modal[id^="email-reader-"]').forEach(other => {
            try {
              if (Modals.isRegistered(other.id) && !Modals.isMinimized(other.id)) {
                Modals.minimize(other.id);
              }
            } catch {}
          });
        }
      },
    });
  } catch (_) {}
  _wireUnreadTabClick();
  const unreadBadge = document.getElementById('email-lib-unread-badge');
  unreadBadge?.addEventListener('click', (e) => {
    e.stopPropagation();
    if (unreadBadge.dataset.mode === 'away') {
      _openGlobalEmailSettings('auto-reply');
      return;
    }
    _toggleUnreadEmails();
  });
  unreadBadge?.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    e.preventDefault();
    if (unreadBadge.dataset.mode === 'away') {
      _openGlobalEmailSettings('auto-reply');
      return;
    }
    _toggleUnreadEmails();
  });
  const autoReplyBadge = document.getElementById('email-lib-auto-reply-badge');
  const openAutoReplySettings = (e) => {
    e.stopPropagation();
    _openGlobalEmailSettings('auto-reply');
  };
  autoReplyBadge?.addEventListener('click', openAutoReplySettings);
  autoReplyBadge?.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    e.preventDefault();
    openAutoReplySettings(e);
  });
  const content = modal.querySelector('.modal-content');
  if (content) {
    const isMobile = window.innerWidth <= 768;
    if (isMobile) {
      content.style.position = 'fixed';
      content.style.pointerEvents = 'auto';
      content.style.left = '0';
      content.style.right = '0';
      content.style.bottom = '0';
      content.style.top = 'auto';
      content.style.transform = 'none';
    }
  }

  document.getElementById('email-settings-header-back')?.addEventListener('click', _hideEmailSettingsPage);

  const libHeader = modal.querySelector('.modal-header');
  if (libHeader) {
    libHeader.style.cursor = 'pointer';
    libHeader.addEventListener('click', (ev) => {
      if (ev.target.closest('button, input, select, a')) return;
      const g = document.getElementById('email-lib-grid');
      if (!g) return;
      g.querySelectorAll('.doclib-card.doclib-card-expanded').forEach(c => {
        const uid = c.dataset.uid;
        const liveEm = state._libEmails.find(e => String(e.uid) === String(uid));
        if (liveEm) _toggleCardPreview(c, liveEm);
      });
    });
  }

  _makeDraggable(content, modal, 'email-lib-fullscreen');

  document.getElementById('email-lib-folder').addEventListener('change', (e) => {
    state._libFolder = _resolveEmailFolderAlias(e.target.value);
    if (e.target.value !== state._libFolder) e.target.value = state._libFolder;
    _renderFolderPicker();
    _renderSearchPills();
    _loadEmailsFresh();
    _noteEmailView('push');
  });
  document.getElementById('email-lib-filter').addEventListener('change', (e) => {
    state._libFilter = e.target.value;
    _syncUnreadWindowGlow();
    _syncReminderClearButton();
    _renderSearchPills();
    _loadEmailsFresh();
    _syncSearchOptionsMenu();
    _renderFilterPickerCurrent();
  });
  _initFilterPicker();
  _initFolderPicker();
  const searchOptionsBtn = document.getElementById('email-search-options-btn');
  const searchOptionsMenu = document.getElementById('email-search-options-menu');
  upgradeDateFields(searchOptionsMenu);
  searchOptionsBtn?.addEventListener('click', (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    const shouldOpen = !!searchOptionsMenu?.hidden;
    if (searchOptionsMenu) searchOptionsMenu.hidden = !shouldOpen;
    searchOptionsBtn.setAttribute('aria-expanded', String(shouldOpen));
    state._searchOptsEscUnreg?.();
    state._searchOptsEscUnreg = shouldOpen && searchOptionsMenu ? registerEscapeLayer(() => {
      searchOptionsMenu.hidden = true;
      searchOptionsBtn.setAttribute('aria-expanded', 'false');
    }, () => !searchOptionsMenu.hidden && searchOptionsMenu.isConnected) : null;
    _syncSearchOptionsMenu();
  });
  searchOptionsMenu?.addEventListener('click', (ev) => {
    const item = ev.target.closest('[data-email-search-option]');
    if (!item) return;
    ev.preventDefault();
    ev.stopPropagation();
    const opt = item.dataset.emailSearchOption;
    if (opt === 'attachments') _toggleEmailAttachmentFilter();
    else if (opt === 'undone' || opt === 'reminders') _setEmailListFilter(opt);
    else if (opt === 'date') {
      const panel = searchOptionsMenu.querySelector('.email-search-date-panel');
      panel.hidden = !panel.hidden;
      const from = panel.querySelector('#email-search-date-from');
      const to = panel.querySelector('#email-search-date-to');
      if (from) from.value = state._libDateFrom || '';
      if (to) to.value = state._libDateTo || '';
    }
    searchOptionsMenu.hidden = false;
    searchOptionsBtn?.setAttribute('aria-expanded', 'true');
  });
  searchOptionsMenu?.querySelector('[data-email-date-apply]')?.addEventListener('click', (ev) => {
    ev.preventDefault(); ev.stopPropagation();
    const nextFrom = searchOptionsMenu.querySelector('#email-search-date-from')?.value || '';
    const nextTo = searchOptionsMenu.querySelector('#email-search-date-to')?.value || '';
    if (nextFrom && nextTo && nextFrom > nextTo) {
      showToast('From date must be before To date');
      return;
    }
    state._libDateFrom = nextFrom;
    state._libDateTo = nextTo;
    _syncSearchOptionsMenu();
    _renderSearchPills();
    _loadEmailsFresh({ useCache: false });
    searchOptionsMenu.querySelector('.email-search-date-panel').hidden = true;
  });
  searchOptionsMenu?.querySelector('[data-email-date-clear]')?.addEventListener('click', (ev) => {
    ev.preventDefault(); ev.stopPropagation();
    state._libDateFrom = '';
    state._libDateTo = '';
    _syncSearchOptionsMenu();
    _renderSearchPills();
    _loadEmailsFresh({ useCache: false });
    searchOptionsMenu.querySelector('.email-search-date-panel').hidden = true;
  });
  if (state._emailSearchOptionsDismiss) {
    document.removeEventListener('click', state._emailSearchOptionsDismiss);
  }
  state._emailSearchOptionsDismiss = (ev) => {
    if (!searchOptionsMenu || searchOptionsMenu.hidden) return;
    if (ev.target.closest('#email-search-options-menu, #email-search-options-btn')) return;
    searchOptionsMenu.hidden = true;
    searchOptionsBtn?.setAttribute('aria-expanded', 'false');
  };
  document.addEventListener('click', state._emailSearchOptionsDismiss);
  _syncSearchOptionsMenu();
  document.getElementById('email-reminders-clear-btn')?.addEventListener('click', async () => {
    const ok = await styledConfirm('Delete all Outis reminder emails forever?', {
      confirmText: 'Delete forever',
      cancelText: 'Cancel',
      danger: true,
    });
    if (!ok) return;
    try {
      const res = await fetch(`${API_BASE}/api/email/outis/reminders?permanent=1${_acct()}`, {
        method: 'DELETE',
        credentials: 'same-origin',
      });
      const data = await res.json().catch(() => ({}));
      showToast(`Deleted ${data.deleted || 0} reminder email${(data.deleted || 0) === 1 ? '' : 's'}`);
      if ((data.deleted || 0) > 0) {
        const visibleUids = Array.from(document.querySelectorAll('#email-lib-grid .doclib-card[data-uid]'))
          .map(card => card.dataset.uid)
          .filter(Boolean);
        await _animateEmailCardRemoval(visibleUids);
      }
      state._libFilter = 'all';
      const filterEl = document.getElementById('email-lib-filter');
      if (filterEl) filterEl.value = 'all';
      _renderFilterPickerCurrent();
      _syncSearchOptionsMenu();
      _syncReminderClearButton();
      _renderSearchPills();
      _loadEmailsFresh();
    } catch (err) {
      console.error(err);
      showToast('Failed to clear reminder emails');
    }
  });

  _initEmailSearchChipBar();

  document.getElementById('email-lib-refresh-btn').addEventListener('click', async () => {
    await _refreshEmailLibraryFromUi(document.getElementById('email-lib-refresh-btn'));
  });
  _initMobileEmailPullRefresh();
  modal.querySelector('.modal-header > .tool-settings-gear')?.addEventListener('click', (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    _openGlobalEmailSettings('show-tags');
  });

  const _composeNew = () => {
    if (_prepareEmailWindowForDocument(document.getElementById('email-lib-modal'))) {
      if (!Modals.minimize('email-lib-modal')) closeEmailLibrary();
    }
    if (state._onEmailClick) state._onEmailClick({ compose: true });
  };
  document.getElementById('email-lib-compose-btn').addEventListener('click', _composeNew);

  const _fab = document.getElementById('email-lib-fab');
  if (_fab) {
    _fab.addEventListener('click', _composeNew);
    const _grid = document.getElementById('email-lib-grid');
    if (_grid) {
      let _fabIdle = null;
      _grid.addEventListener('scroll', () => {
        _fab.classList.add('collapsed');
        clearTimeout(_fabIdle);
        _fabIdle = setTimeout(() => _fab.classList.remove('collapsed'), 280);
        _positionFab();
      }, { passive: true });
    }

    function _positionFab() {
      if (!_fab.isConnected) {
        window.visualViewport?.removeEventListener('resize', _positionFab);
        window.visualViewport?.removeEventListener('scroll', _positionFab);
        window.removeEventListener('resize', _positionFab);
        return;
      }
      const card = _fab.parentElement;
      const vh = window.visualViewport ? window.visualViewport.height : window.innerHeight;
      const overflowBelow = card ? Math.max(0, Math.round(card.getBoundingClientRect().bottom - vh)) : 0;
      _fab.style.bottom = `calc(18px + env(safe-area-inset-bottom, 0px) + ${overflowBelow}px)`;
    }
    if (window.visualViewport) {
      window.visualViewport.addEventListener('resize', _positionFab, { signal: _libSignal() });
      window.visualViewport.addEventListener('scroll', _positionFab, { signal: _libSignal() });
    }
    window.addEventListener('resize', _positionFab, { signal: _libSignal() });
    requestAnimationFrame(() => requestAnimationFrame(_positionFab));
    setTimeout(_positionFab, 300);

    let _revealed = false;
    const _revealFab = () => {
      if (_revealed || !_fab.isConnected) return;
      _revealed = true;
      _positionFab();
      const content = _fab.closest('.modal-content');
      const pop = () => { _positionFab(); requestAnimationFrame(() => _fab.classList.add('fab-revealed')); };
      if (!content || content.classList.contains('sheet-ready')) {
        pop();
      } else {
        let done = false;
        const onEnd = () => {
          if (done) return; done = true;
          content.removeEventListener('animationend', onEnd);
          pop();
        };
        content.addEventListener('animationend', onEnd);
        setTimeout(onEnd, 450);
      }
    };
    if (_grid) {
      if (_grid.children.length) {
        _revealFab();
      } else {
        const _gobs = new MutationObserver(() => {
          if (_grid.children.length) { _gobs.disconnect(); _revealFab(); }
        });
        _gobs.observe(_grid, { childList: true });
        // Never leave FAB hidden.
        setTimeout(() => { _gobs.disconnect(); _revealFab(); }, 1600);
      }
    } else {
      setTimeout(_revealFab, 400);
    }
  }

  mailSelect.wire();

  document.getElementById('email-lib-bulk-actions').addEventListener('click', (e) => {
    e.stopPropagation();
    if (state._selectedUids.size === 0) {
      showToast('Select emails first');
      return;
    }
    _showBulkActionsMenu(e.currentTarget);
  });
  document.getElementById('email-lib-bulk-delete')?.addEventListener('click', (e) => {
    e.stopPropagation();
    if (state._selectedUids.size === 0) {
      showToast('Select emails first');
      return;
    }
    _bulkAction('delete');
  });

  const selectExpandedEmailText = () => {
    const expanded = document.querySelector('#email-lib-modal .doclib-card.doclib-card-expanded');
    const reader = expanded?.querySelector('.email-card-reader') || expanded;
    return _selectEmailReaderContents(reader);
  };

  // Arrow nav, Delete, Ctrl+A. Escape via ui.js arbiter layer.
  state._libEscHandler = (e) => {
    const modal = document.getElementById('email-lib-modal');
    if (!modal || modal.classList.contains('hidden')) return;
    if (isStyledDialogOpen() || !isEscapeTarget(modal)) return;
    if ((e.ctrlKey || e.metaKey) && String(e.key || '').toLowerCase() === 'a') {
      const t = e.target;
      if (_isEmailTypingTarget(t)) return;
      if (selectExpandedEmailText()) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation?.();
      }
      return;
    }
    const t = e.target;
    if (_isEmailTypingTarget(t)) return;
    const isDeleteKey = e.key === 'Delete' || e.key === 'Backspace';
    if (isDeleteKey && mailSelect.isActive() && state._selectedUids.size > 0) {
      e.preventDefault();
      _bulkAction('delete');
      return;
    }
    const expanded = document.querySelector('#email-lib-modal .doclib-card.doclib-card-expanded');
    if (!expanded) return;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      const dir = e.key === 'ArrowLeft' ? '-1' : '1';
      const btn = expanded.querySelector(`.email-card-nav-btn[data-nav-dir="${dir}"]`);
      if (btn) { e.preventDefault(); btn.click(); }
    } else if (isDeleteKey) {
      const em = state._libEmails.find(x => String(x.uid) === String(expanded.dataset.uid));
      if (em) {
        e.preventDefault();
        _deleteEmailAndAdvance(em, expanded);
      }
    }
  };
  document.addEventListener('keydown', state._libEscHandler, true);

  _bindEmailEscapeLayer(modal);
  _focusEmailOnOpen(modal);

  const grid = document.getElementById('email-lib-grid');
  if (grid && !grid.children.length) _renderEmailLoading(grid);
  if (Array.isArray(state._libAccounts) && state._libAccounts.length) {
    _renderAccountsStrip();
  } else {
    _renderAccountsLoading();
  }
  const fastAccountAtOpen = state._libAccountId || '';
  if (fastAccountAtOpen) {
    _loadEmails({ useCache: true });
  }
  (async () => {
    await _loadAccounts();
    _refreshUnreadBadge().catch(() => {});
    _loadFolders();
    _loadEmailReminderBellVisibility();
    if (!fastAccountAtOpen || fastAccountAtOpen !== (state._libAccountId || '')) {
      _loadEmails({ useCache: true });
    }
  })();
}

export async function mountEmailSettings(host) {
  if (!host) return;
  host.classList.add('email-settings-page');
  const head = host.querySelector('.email-settings-page-head');
  const body = host.querySelector('.email-settings-body');
  const defaultCard = document.getElementById('settings-email-default-card');
  const defaultHost = document.getElementById('settings-email-default-host');
  if (!head || !body) return;

  const render = async () => {
    body.innerHTML = loadingHtml();
    try {
      if (await _loadAccounts() === false) throw new Error('mail accounts not loaded');
      const multipleAccounts = (state._libAccounts || []).filter(a => a && a.enabled !== false).length > 1;
      if (defaultCard) defaultCard.hidden = !multipleAccounts;
      if (defaultHost) defaultHost.innerHTML = multipleAccounts ? _emailSettingsAccountSelectHtml() : '';
      head.innerHTML = '';
      const [cfg, writingStyle] = await Promise.all([
        _fetchEmailSettingsConfig(),
        _fetchEmailWritingStyle().catch(() => ''),
      ]);
      body.innerHTML = _emailWritingStyleHtml(writingStyle)
        + _emailDisplaySettingsHtml(cfg)
        + _emailCleanupSettingsHtml()
        + _emailSettingsFormHtml(cfg);
      state._libAutoReplyActive = _isAutoReplyActiveForCurrentAccount(cfg);
      state._libAutoReplyDraftActive = null;
      _syncEmailAutoReplyTitle(state._libAutoReplyActive);
      _syncAutoReplyCalendarEvent(cfg).catch((err) => console.warn('Failed to reconcile auto-reply calendar event:', err));
      const focus = host.dataset.emailSettingsFocus;
      if (focus) {
        const section = focus === 'show-tags'
          ? body.querySelector('.email-settings-display-section')
          : body.querySelector(`.email-settings-${focus}-section`);
        if (section) {
          section.scrollIntoView?.({ block: 'nearest' });
        }
        delete host.dataset.emailSettingsFocus;
      }
      _bindEmailSettingsPageControls(host, defaultHost);
      _bindEmailDefaultPick(defaultHost);
      defaultHost?.querySelector('#email-settings-account-select')?.addEventListener('change', async (ev) => {
        state._libAccountId = ev.currentTarget.value || null;
        _publishActiveAccount();
        _renderAccountsStrip();
        if (document.getElementById('email-lib-grid')) {
          _resetEmailListForFreshLoad();
          _loadEmails({ useCache: true });
          _loadFolders({ resetMissing: true }).catch(() => {});
        }
        await render();
      });
    } catch (err) {
      console.warn('[mail] settings not loaded', err);
      body.innerHTML = errorHtml({ text: 'The email settings could not be loaded.', className: 'email-settings-error',
        action: { label: 'Retry', data: { emailSettingsRetry: '1' } } });
      body.querySelector('[data-email-settings-retry]')?.addEventListener('click', () => { render(); });
    }
  };
  await render();
}

// Escape via ui.js arbiter. Inner states (settings, select, open email) form one layer: each press leaves one,
// LIFO; none left = close.
function _emailInnerStateOn(modal) {
  return modal.classList.contains('email-settings-mode') || !!mailSelect.isActive()
    || modal.classList.contains('email-reading')
    || !!modal.querySelector('.doclib-card.doclib-card-expanded');
}

function _leaveEmailInnerState(modal) {
  if (modal.classList.contains('email-settings-mode')) {
    _hideEmailSettingsPage();
    return;
  }
  if (mailSelect.isActive()) {
    mailSelect.exit();
    return;
  }
  const expanded = modal.querySelector('.doclib-card.doclib-card-expanded');
  _exitEmailReaderModeForList();
  if (expanded) _noteEmailView('push');
  expanded?.focus?.({ preventScroll: true });
}

function _bindEmailEscapeLayer(modal) {
  state._libEscLayer?.drop();
  let unreg = null;
  const shown = () => modal.isConnected && !modal.classList.contains('hidden')
    && !modal.classList.contains('modal-minimized');
  const active = () => shown() && _emailInnerStateOn(modal);
  const sync = () => {
    const on = active();
    // Skipped while another window is Escape target.
    if (on && !unreg) {
      unreg = registerEscapeLayer(() => {
        unreg = null;
        _leaveEmailInnerState(modal);
        setTimeout(sync, 0);
      }, () => {
        const ok = active() && isEscapeTarget(modal);
        if (!ok) { unreg = null; setTimeout(sync, 0); }
        return ok;
      });
    } else if (!on && unreg) {
      unreg();
      unreg = null;
    }
  };
  const observer = new MutationObserver(sync);
  observer.observe(modal, { attributes: true, subtree: true, attributeFilter: ['class', 'hidden'] });
  const onFieldEscape = (e) => {
    if (e.key !== 'Escape' || e.defaultPrevented) return;
    const t = e.target;
    if (!t || !(t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) return;
    e.preventDefault();
    document.getElementById('email-lib-close')?.click();
  };
  modal.addEventListener('keydown', onFieldEscape);
  state._libEscLayer = {
    sync,
    drop() {
      observer.disconnect();
      modal.removeEventListener('keydown', onFieldEscape);
      if (unreg) { unreg(); unreg = null; }
    },
  };
  sync();
}

export async function openEmailLibrarySettings() {
  openEmailLibrary();
  await _showEmailSettingsPage();
}

export function closeEmailLibrary() {
  _cancelEmailPrewarm();
  _libAbort?.abort();
  _libAbort = null;
  const modal = document.getElementById('email-lib-modal');
  if (modal && !closeToolWindow(modal)) modal.remove();
  if (_libSyncTicker) {
    clearInterval(_libSyncTicker);
    _libSyncTicker = null;
  }
  if (state._libEscHandler) {
    document.removeEventListener('keydown', state._libEscHandler, true);
    state._libEscHandler = null;
  }
  state._libEscLayer?.drop();
  state._libEscLayer = null;
  if (state._emailSearchOptionsDismiss) {
    document.removeEventListener('click', state._emailSearchOptionsDismiss);
    state._emailSearchOptionsDismiss = null;
  }
  state._libOpen = false;
}

export function _makeDraggable(content, modal, fsClass) {
  if (!content) return;
  const header = content.querySelector('.modal-header');
  if (!header) return;
  const enterFullscreen = () => {
    if (!fsClass || modal.classList.contains(fsClass)) return;
    modal.classList.add(fsClass);
    content.style.position = 'fixed';
    content.style.left = '0';
    content.style.top = '0';
    content.style.right = '0';
    content.style.bottom = '0';
    content.style.width = '100vw';
    content.style.maxWidth = '100vw';
    content.style.height = '100vh';
    content.style.maxHeight = '100vh';
    content.style.borderRadius = '0';
    content.style.transform = 'none';
  };
  const exitFullscreen = (cx, cy) => {
    if (!fsClass || !modal.classList.contains(fsClass)) return;
    modal.classList.remove(fsClass);
    content.style.width = '';
    content.style.maxWidth = '';
    content.style.height = '';
    content.style.maxHeight = '';
    content.style.borderRadius = '';
    content.style.right = '';
    content.style.bottom = '';
    const w = content.offsetWidth || Math.min(720, window.innerWidth * 0.92);
    content.style.left = Math.max(8, cx - w / 2) + 'px';
    content.style.top = Math.max(8, cy - 20) + 'px';
  };
  makeWindowDraggable(modal, {
    content,
    header,
    fsClass,
    skipSelector: '.close-btn, .modal-close',
    enableLeftDock: true,
    onEnterFullscreen: fsClass ? enterFullscreen : null,
    onExitFullscreen: fsClass ? exitFullscreen : null,
  });
}

export function _snapEmailModalToLeftSidebar(modal) {
  if (!modal) return false;
  if (window.innerWidth <= 768) return false;
  if ((modal.id || '').startsWith('email-view-')) return false;
  return _dockEmailForDocument(modal);
}

export {
  _libCacheWriteBack,
  _loadEmails,
  _loadEmailsFresh,
  _normalizeEmailStateFlags,
  _publishActiveAccount,
  _resetEmailListForFreshLoad,
  prewarmEmailLibrary,
  prewarmUnreadEmails,
  refreshEmailLibrary,
} from './list.js';
export {
  _clearDoneResponseTagsLocal,
  _emailReaderSkeletonHtml,
  _findSiblingEmailCard,
  _loadMoreEmails,
  _loadedEmailsHaveVisibleTags,
  _notifyNoLoadedEmailTags,
  _openTasksForEmailTags,
  _renderGrid,
} from './cards.js';
export {
  _fitEmailDropdown,
  _markEmailReaderActive,
  _maybeAutoTranslateEmail,
  _openCalendarEventFromEmail,
  _readerErrorText,
  _recipientChipHtml,
  _recipientMetaToggleHtml,
  _setSummaryCollapsedPref,
  _showEmailReaderLoadError,
  _splitRecipientList,
  _stampReaderContext,
  _summaryCollapsedPref,
  _syncEmailDoneState,
  _syncEmailReadState,
  _toggleCardPreview,
  _translateEmail,
  _wireMetaToggle,
  _wireReaderActionOverflow,
  _wireRecipientChips,
} from './cardReader.js';
export {
  _applyComposeAvailability,
  _loadAccounts,
  _loadFolders,
  _refreshUnreadBadge,
  _renderAccountsStrip,
} from './accounts.js';
export {
  _acct,
  _animateEmailCardRemoval,
  _emailDeletedToast,
  _emailMutationQuery,
  _exportSelectedAttachments,
  _requireSuccessfulEmailMutation,
} from './actions.js';
