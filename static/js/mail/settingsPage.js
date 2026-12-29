import spinnerModule from '../ui/widgets/spinner.js';
import { emailApiUrl, forgetSharedGets, sharedGetJson } from './shared.js';
import { loadingHtml, errorHtml } from '../ui/widgets/panelStates.js';
import { showToast } from '../ui/widgets/ui.js?v=20261027b9';
import { state } from './state.js';
import { _esc } from './utils.js';
import { _wireEmailInlineImages } from './bodyRender.js';
import * as todosApi from '../tasks/api.js';
import {
  _loadAccounts,
  _loadEmails,
  _loadFolders,
  _loadedEmailsHaveVisibleTags,
  _notifyNoLoadedEmailTags,
  _openTasksForEmailTags,
  _publishActiveAccount,
  _refreshUnreadBadge,
  _renderAccountsStrip,
  _renderGrid,
  _resetEmailListForFreshLoad,
} from './index.js';
import { _openUnsubscribeReviewModal } from './unsubscribe.js';
import { icon } from '../ui/widgets/icons.js';
import { localDay } from '../ui/widgets/fmtTime.js';
import Storage from '../ui/boot/storage.js';
import { upgradeDateFields } from '../ui/widgets/dateField.js';
import { apiJson, throwIfNotOk, detailText } from '../ui/boot/http.js';

const API_BASE = window.location.origin;

function _emailInlineImagesStorageKey(accountId = state._libAccountId) {
  return `outis.email.viewInlineImages.${String(accountId || 'default')}`;
}

export function _readEmailInlineImagesPreference(accountId = state._libAccountId) {
  return Storage.getBool(_emailInlineImagesStorageKey(accountId), true);
}

function _writeEmailInlineImagesPreference(enabled, accountId = state._libAccountId) {
  Storage.setBool(_emailInlineImagesStorageKey(accountId), enabled);
}

export async function _disableInlineImages(accountId = state._libAccountId) {
  state._libViewInlineImages = false;
  _writeEmailInlineImagesPreference(false, accountId);
  // No change event: handler would save its own value; this saves false below.
  document.querySelectorAll('#email-settings-view-inline-images').forEach(toggle => {
    toggle.checked = false;
    const section = toggle.closest('.email-settings-inline-images-section');
    section?.classList.add('is-disabled');
    section?.classList.remove('is-enabled');
  });
  try {
    const res = await fetch(emailApiUrl('/api/email/config', {
      account_id: accountId || undefined,
    }), {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({ email_view_inline_images: false }),
    });
    forgetSharedGets('/api/email/config');
    await throwIfNotOk(res);
  } catch (err) {
    console.error('Failed to disable inline images:', err);
  }
}

export const _EMAIL_SETTINGS_ICON = icon('settings', { size: 11 });
const _EMAIL_SAVE_ICON = icon('save', { size: 11 });
const _EMAIL_SAVED_ICON = icon('check', { size: 11 });

function _setEmailSaveIcon(button, saved) {
  if (!button) return;
  const ico = button.querySelector('svg');
  if (ico) ico.outerHTML = saved ? _EMAIL_SAVED_ICON : _EMAIL_SAVE_ICON;
  button.classList.toggle('is-saved', !!saved);
}
const _DEFAULT_AUTO_REPLY_SUBJECT = '(Away) {subject}';
const _DEFAULT_AUTO_REPLY_MESSAGE = "Thanks for your email. I'm away and may be slower to reply.";

function _normalizeAutoReplyConfig(cfg = {}) {
  const normalized = Object.prototype.hasOwnProperty.call(cfg, 'enabled');
  return {
    enabled: normalized ? !!cfg.enabled : !!cfg.email_auto_reply,
    start: String(normalized ? (cfg.start || '') : (cfg.email_auto_reply_start || '')),
    end: String(normalized ? (cfg.end || '') : (cfg.email_auto_reply_end || '')),
    subject: String(normalized ? (cfg.subject || _DEFAULT_AUTO_REPLY_SUBJECT) : (cfg.email_auto_reply_subject || _DEFAULT_AUTO_REPLY_SUBJECT)),
    message: String(normalized ? (cfg.message || '') : (cfg.email_auto_reply_message || '')),
    cooldown: String(normalized ? (cfg.cooldown || 'period') : (cfg.email_auto_reply_cooldown || 'period')),
    scope: String(normalized ? (cfg.scope || 'all') : (cfg.email_auto_reply_scope || 'all')),
    accountId: String(normalized ? (cfg.accountId || '') : (cfg.email_auto_reply_account_id || '')),
    excludeAutomated: normalized ? cfg.excludeAutomated !== false : cfg.email_auto_reply_exclude_automated !== false,
    pauseNotifications: normalized ? !!cfg.pauseNotifications : !!cfg.email_auto_reply_pause_notifications,
    viewInlineImages: normalized ? cfg.viewInlineImages !== false : cfg.email_view_inline_images !== false,
    calendarChanges: String((normalized ? cfg.calendarChanges : cfg.email_calendar_changes) || 'ask'),
    translateLanguage: String(normalized ? (cfg.translateLanguage || 'English') : (cfg.email_translate_language || 'English')),
  };
}

function _autoReplyDateValue(value) {
  const s = String(value || '').trim();
  const m = s.match(/^(\d{4}-\d{2}-\d{2})/);
  return m ? m[1] : '';
}

const _AUTO_REPLY_CALENDAR_KEY_PREFIX = 'outis.email.autoReplyCalendarEvent.';
const _autoReplyCalendarSyncs = new Map();

function _autoReplyCalendarKey(accountId) {
  return `${_AUTO_REPLY_CALENDAR_KEY_PREFIX}${String(accountId || '').trim()}`;
}

function _readAutoReplyCalendarUid(accountId) {
  if (!accountId) return '';
  return Storage.get(_autoReplyCalendarKey(accountId)) || '';
}

function _writeAutoReplyCalendarUid(accountId, uid) {
  if (!accountId) return;
  if (uid) Storage.set(_autoReplyCalendarKey(accountId), uid);
  else Storage.remove(_autoReplyCalendarKey(accountId));
}

const AUTO_REPLY_MARKER = 'Outis email auto reply - account:';
const LEGACY_AUTO_REPLY_MARKER = 'Odysseus email auto reply - account:';
const AUTO_REPLY_MARKER_QUERY = 'email auto reply - account:';

function _autoReplyMarker(accountId) {
  return `${AUTO_REPLY_MARKER}${String(accountId || '')}`;
}

function _autoReplyCalendarPayload(cfg, accountId = state._libAccountId) {
  const start = _autoReplyDateValue(cfg?.start) || localDay();
  let end = _autoReplyDateValue(cfg?.end) || start;
  if (end < start) end = start;
  return {
    title: 'Email auto reply (away)',
    start,
    due: end,
    all_day: true,
    content: _autoReplyMarker(accountId),
  };
}

async function _findAutoReplyCalendarEventUids(cfg, accountId) {
  const id = String(accountId || '');
  const markers = [AUTO_REPLY_MARKER + id, LEGACY_AUTO_REPLY_MARKER + id];
  try {
    const items = await todosApi.items({ view: 'all', q: AUTO_REPLY_MARKER_QUERY + id });
    return items
      .filter(it => markers.some(m => String(it?.content || '').startsWith(m)))
      .map(it => String(it?.id || '').trim())
      .filter(Boolean);
  } catch (_) {
    return [];
  }
}

async function _syncAutoReplyCalendarEventNow(cfg, accountId) {
  accountId = String(accountId || '').trim();
  if (!accountId) return false;
  let uid = _readAutoReplyCalendarUid(accountId);

  if (!cfg?.enabled) {
    const knownUids = new Set(uid ? [uid] : []);
    (await _findAutoReplyCalendarEventUids(cfg, accountId)).forEach(foundUid => knownUids.add(foundUid));
    for (const taskId of knownUids) {
      try { await todosApi.deleteItem(taskId); }
      catch (e) { if (e?.status !== 400 && e?.status !== 404) throw e; }
    }
    _writeAutoReplyCalendarUid(accountId, '');
    return true;
  }

  const payload = _autoReplyCalendarPayload(cfg, accountId);
  if (!uid) {
    uid = (await _findAutoReplyCalendarEventUids(cfg, accountId))[0] || '';
    if (uid) _writeAutoReplyCalendarUid(accountId, uid);
  }
  if (uid) {
    try {
      await todosApi.updateItem(uid, payload);
      return true;
    } catch (e) {
      if (e?.status !== 400 && e?.status !== 404) throw e;
      _writeAutoReplyCalendarUid(accountId, '');
    }
  }
  const data = await todosApi.createItem(payload);
  if (!data?.id) throw new Error('Could not add the away period to the calendar');
  _writeAutoReplyCalendarUid(accountId, data.id);
  return true;
}

export function _syncAutoReplyCalendarEvent(cfg) {
  const accountId = String(state._libAccountId || '').trim();
  if (!accountId) return Promise.resolve(false);
  const previous = _autoReplyCalendarSyncs.get(accountId) || Promise.resolve();
  const next = previous.catch(() => {}).then(() => _syncAutoReplyCalendarEventNow(cfg, accountId));
  _autoReplyCalendarSyncs.set(accountId, next);
  return next.finally(() => {
    if (_autoReplyCalendarSyncs.get(accountId) === next) _autoReplyCalendarSyncs.delete(accountId);
  });
}

export function _isAutoReplyActiveForCurrentAccount(cfg) {
  cfg = _normalizeAutoReplyConfig(cfg || {});
  if (!cfg.enabled) return false;
  if (cfg.scope === 'account' && cfg.accountId && cfg.accountId !== String(state._libAccountId || '')) return false;
  const today = localDay();
  const start = _autoReplyDateValue(cfg.start);
  const end = _autoReplyDateValue(cfg.end);
  if (start && today < start) return false;
  if (end && today > end) return false;
  return true;
}

export function _syncEmailAutoReplyTitle(active) {
  const titleText = document.getElementById('email-lib-title-text');
  const statusDot = document.getElementById('email-lib-auto-reply-status-dot');
  const badge = document.getElementById('email-lib-auto-reply-badge');
  if (titleText) titleText.textContent = active ? 'Auto reply on' : 'Email';
  if (statusDot) statusDot.style.display = active ? 'inline-block' : 'none';
  if (badge) {
    badge.style.display = 'none';
    badge.textContent = 'Auto reply';
  }
}

export async function _fetchEmailSettingsConfig() {
  const normalized = _normalizeAutoReplyConfig(await sharedGetJson(emailApiUrl('/api/email/config', {
    account_id: state._libAccountId || undefined,
  })));
  state._libViewInlineImages = normalized.viewInlineImages;
  _writeEmailInlineImagesPreference(state._libViewInlineImages);
  return normalized;
}

export async function _fetchEmailWritingStyle() {
  const data = await apiJson(emailApiUrl('/api/email/style', {
    account_id: state._libAccountId || undefined,
  }));
  return String(data.style || '');
}

export function _emailSettingsFormHtml(cfg) {
  const accountScope = _emailAccountScopeHtml();
  return `
    <div class="admin-card email-settings-section email-settings-auto-reply-section">
      <div class="email-settings-section-head">
        <div>
          <div class="email-settings-auto-reply-title-row">
            <div class="email-settings-section-title">${icon('reply', { size: 13 })}<span>Auto reply${accountScope}</span></div>
            <div class="email-settings-enabled-control">
              <span class="email-settings-enabled-state"></span>
              <label class="email-settings-toggle admin-switch">
                <input type="checkbox" id="email-auto-reply-enabled" aria-label="Auto reply" ${cfg.enabled ? 'checked' : ''}>
                <span class="admin-slider"></span>
              </label>
            </div>
          </div>
          <div class="email-settings-section-desc">Holiday or away replies for incoming mail.</div>
        </div>
      </div>
      <div id="email-settings-auto-reply-body" class="email-settings-section-body">
        <div class="email-settings-grid">
          <label><span>Start date</span><input type="date" id="email-auto-reply-start" value="${_esc(_autoReplyDateValue(cfg.start))}"></label>
          <label><span>End date</span><input type="date" id="email-auto-reply-end" value="${_esc(_autoReplyDateValue(cfg.end))}"></label>
        </div>
        <label class="email-settings-field">
          <span>Subject</span>
          <input type="text" id="email-auto-reply-subject" value="${_esc(cfg.subject || _DEFAULT_AUTO_REPLY_SUBJECT)}" placeholder="${_esc(_DEFAULT_AUTO_REPLY_SUBJECT)}">
        </label>
        <label class="email-settings-field">
          <span>Message</span>
          <textarea id="email-auto-reply-message" rows="4">${_esc(cfg.message || _DEFAULT_AUTO_REPLY_MESSAGE)}</textarea>
        </label>
        <label class="email-settings-field">
          <span>Send to same sender</span>
          <select id="email-auto-reply-cooldown">
            <option value="period" ${cfg.cooldown === 'period' ? 'selected' : ''}>Once while active</option>
            <option value="1d" ${cfg.cooldown === '1d' ? 'selected' : ''}>Every day</option>
            <option value="3d" ${cfg.cooldown === '3d' ? 'selected' : ''}>Every 3 days</option>
            <option value="7d" ${cfg.cooldown === '7d' ? 'selected' : ''}>Every 7 days</option>
          </select>
        </label>
        <label class="email-settings-check">
          <span>Skip automated senders (no-reply, lists, bulk mail)</span>
          <span class="email-settings-check-spacer"></span>
          <span class="admin-switch"><input type="checkbox" id="email-auto-reply-exclude" ${cfg.excludeAutomated ? 'checked' : ''}><span class="admin-slider"></span></span>
        </label>
        <label class="email-settings-check">
          <span>Pause new-mail and urgent-mail notifications for this account while active</span>
          <span class="email-settings-check-spacer"></span>
          <span class="admin-switch"><input type="checkbox" id="email-auto-reply-pause" ${cfg.pauseNotifications ? 'checked' : ''}><span class="admin-slider"></span></span>
        </label>
        <div class="email-settings-actions">
          <span class="email-settings-status" role="status"></span>
          <button type="button" class="memory-toolbar-btn email-settings-save">
            ${icon('save', { size: 11 })}
            Save
          </button>
        </div>
      </div>
    </div>
  `;
}

export function _emailCleanupSettingsHtml() {
  const accountScope = _emailAccountScopeHtml();
  return `
    <div class="admin-card email-settings-section email-settings-cleanup-section">
      <div class="email-settings-section-head">
        <div>
          <span class="email-settings-section-title">${icon('slash', { size: 13 })}<span>Newsletter unsubscribe${accountScope}</span></span>
          <div class="email-settings-section-desc">Find newsletter and ad emails with unsubscribe options.</div>
        </div>
      </div>
      <div id="email-settings-cleanup-body" class="email-settings-section-body">
        <div class="email-settings-clean-actions">
          <span class="email-unsub-status email-settings-clean-status" style="font-size:var(--text-sm);color:color-mix(in srgb,var(--fg) max(68%, var(--fg-min)),transparent);"></span>
          <button type="button" class="memory-toolbar-btn email-settings-clean-btn">
            ${icon('sparkles', { size: 11, attrs: 'style="vertical-align:-1px;margin-right:2px;color:var(--accent);"' })}
            <span>Clean</span>
          </button>
        </div>
      </div>
    </div>
  `;
}

export function _emailDisplaySettingsHtml(cfg = {}) {
  return `
    <div class="admin-card email-settings-section email-settings-reading-section">
    <div class="email-settings-section-head">
      <div class="email-settings-section-title">${icon('mail', { size: 14 })}<span>Reading mail</span></div>
    </div>
    <div class="email-settings-reading-row email-settings-display-section">
      <div class="email-settings-section-head">
        <div>
          <div class="email-settings-display-title-row">
            <div class="email-settings-section-title">${icon('tag', { size: 14 })}<span>Show email tags <span class="email-settings-account-scope">(this device)</span></span></div>
            <span class="email-settings-enabled-control">
              <span class="email-settings-enabled-state email-settings-display-enabled-state"></span>
              <label class="email-settings-toggle admin-switch">
                <input type="checkbox" id="email-settings-show-tags" aria-label="Show email tags" ${state._libShowTags ? 'checked' : ''}>
                <span class="admin-slider"></span>
              </label>
            </span>
          </div>
          <div class="email-settings-section-desc email-settings-support-copy">Choose which labels appear on email cards. <span class="email-settings-display-task-note">Turn off tagging in <button type="button" class="email-settings-inline-link" data-open-email-tasks>Automations</button></span></div>
        </div>
      </div>
    </div>
    <div class="email-settings-reading-row email-settings-inline-images-section">
      <div class="email-settings-section-head">
        <div>
          <div class="email-settings-display-title-row">
            <div class="email-settings-section-title">${icon('images', { size: 14 })}<span>Show inline images${_emailAccountScopeHtml()}</span></div>
            <span class="email-settings-enabled-control">
              <label class="email-settings-toggle admin-switch">
                <input type="checkbox" id="email-settings-view-inline-images" aria-label="Show inline images" ${cfg.viewInlineImages !== false ? 'checked' : ''}>
                <span class="admin-slider"></span>
              </label>
            </span>
          </div>
          <div class="email-settings-section-desc email-settings-support-copy">Off: images embedded in email bodies stay hidden until you load them.</div>
        </div>
      </div>
    </div>
    <div class="email-settings-reading-row">
      <div class="email-settings-section-head">
        <div>
          <div class="email-settings-display-title-row">
            <div class="email-settings-section-title">${icon('calendar', { size: 14 })}<span class="settings-label">Event changes found in mail <span class="email-settings-account-scope">(all accounts, admin)</span></span></div>
            <select id="email-settings-calendar-changes" class="settings-select" style="flex:0 0 140px;width:140px;" data-setting-key="email_calendar_changes" aria-label="Event changes found in mail"${window._isAdmin === false ? ' disabled title="An admin sets this for all accounts"' : ''}>
              <option value="ask"${cfg.calendarChanges !== 'auto' ? ' selected' : ''}>Ask first</option>
              <option value="auto"${cfg.calendarChanges === 'auto' ? ' selected' : ''}>Apply and tell me</option>
            </select>
          </div>
          <div class="email-settings-section-desc email-settings-support-copy">When an incoming email moves or cancels an event you have: ask in Needs you, or change it at once and notify you (Undo in Tasks, Recent changes). New events are added without asking.</div>
        </div>
      </div>
    </div>
    <div class="email-settings-reading-row email-settings-translate-section">
      <div class="email-settings-section-head">
        <div>
          <div class="email-settings-display-title-row">
            <div class="email-settings-section-title">${icon('languages', { size: 14 })}<span class="settings-label">Translate to <span class="email-settings-account-scope">(all accounts, admin)</span></span></div>
            <input type="text" id="email-settings-translate-language" data-setting-key="email_translate_language" aria-label="Translate emails to" maxlength="64" value="${_esc(cfg.translateLanguage || 'English')}" style="width:140px;"${window._isAdmin === false ? ' disabled title="An admin sets this for all accounts"' : ''}>
          </div>
          <div class="email-settings-section-desc email-settings-support-copy">Language for Translate in the reader and for the Inbox assistant's Translations option (turn it on or off in <button type="button" class="email-settings-inline-link" data-open-email-tasks>Automations</button>).</div>
        </div>
      </div>
    </div>
    </div>
  `;
}

export function _emailSettingsAccountSelectHtml() {
  const accounts = Array.isArray(state._libAccounts)
    ? state._libAccounts
      .filter(a => a && a.enabled !== false)
      .slice()
      .sort((a, b) => Number(!!b.is_default) - Number(!!a.is_default))
    : [];
  if (!accounts.length) return '';
  const nameCounts = new Map();
  accounts.forEach(a => {
    const name = String(a.name || '').trim();
    if (name) nameCounts.set(name, (nameCounts.get(name) || 0) + 1);
  });
  const opts = accounts.map(a => {
    const name = String(a.name || '').trim();
    const address = String(a.from_address || a.imap_user || '').trim();
    const label = name && nameCounts.get(name) > 1 && address
      ? `${name} · ${address}`
      : (name || address || 'account');
    const suffix = a.is_default ? ' · (default)' : '';
    return `<option value="${_esc(a.id || '')}" ${state._libAccountId === a.id ? 'selected' : ''}>${_esc(label + suffix)}</option>`;
  }).join('');
  const selected = accounts.find(a => a.id === state._libAccountId) || accounts[0];
  const active = !!selected?.is_default;
  const ico = active
    ? icon('circle-check', { size: 13 })
    : icon('circle', { size: 13 });
  const defaultTitle = active ? 'Default account' : 'Make this the default account';
  return `<div class="email-settings-account-picker" style="margin-left:auto;display:inline-flex;align-items:center;gap:8px;">`
    + `<span class="default-pick email-settings-default${active ? ' active' : ''}" role="button" tabindex="0" aria-pressed="${active ? 'true' : 'false'}" data-email-default-id="${_esc(selected?.id || '')}" title="${defaultTitle}"><span class="default-pick-icon" aria-hidden="true">${ico}</span><span class="default-pick-label">default</span></span>`
    + `<select id="email-settings-account-select" class="memory-toolbar-btn" title="Account for the per-account settings (marked with the address)" style="height:28px;max-width:240px;">${opts}</select>`
    + `</div>`;
}

export function _syncEmailSettingsAccountPicker(page) {
  const select = page?.querySelector('#email-settings-account-select');
  const selected = (state._libAccounts || []).find(a => a && a.id === state._libAccountId);
  if (select && selected) {
    [...select.options]
      .sort((a, b) => {
        const aAccount = (state._libAccounts || []).find(account => account && account.id === a.value);
        const bAccount = (state._libAccounts || []).find(account => account && account.id === b.value);
        return Number(!!bAccount?.is_default) - Number(!!aAccount?.is_default);
      })
      .forEach(option => select.appendChild(option));
    select.value = selected.id;
    [...select.options].forEach(option => {
      const account = (state._libAccounts || []).find(a => a && a.id === option.value);
      if (!account) return;
      const label = account.name || account.from_address || account.imap_user || 'account';
      option.textContent = label + (account.is_default ? ' · (default)' : '');
    });
  }
  const toggle = page?.querySelector('.email-settings-default');
  if (!toggle || !selected) return;
  const active = !!selected.is_default;
  toggle.classList.toggle('active', active);
  toggle.setAttribute('aria-pressed', active ? 'true' : 'false');
  toggle.dataset.emailDefaultId = selected.id || '';
  toggle.title = active ? 'Default account' : 'Make this the default account';
  toggle.querySelector('.default-pick-icon').innerHTML = active
    ? icon('circle-check', { size: 13 })
    : icon('circle', { size: 13 });
}

function _emailAccountScopeHtml() {
  const activeAccount = state._libAccounts?.find(a => a && a.id === state._libAccountId);
  const accountAddress = activeAccount
    ? String(activeAccount.from_address || activeAccount.imap_user || activeAccount.email || '').trim()
    : '';
  return accountAddress
    ? ` <span class="email-settings-account-scope">(${_esc(accountAddress)})</span>`
    : '';
}

export function _emailWritingStyleHtml(style) {
  return `
    <div class="admin-card email-settings-section email-settings-style-section">
      <div class="email-settings-section-head">
        <div>
          <div class="email-settings-section-title">${icon('bot', { size: 14 })}<span>Email reply writing style${_emailAccountScopeHtml()}</span></div>
          <div class="email-settings-section-desc email-settings-support-copy">Used when Outis drafts replies for you.</div>
        </div>
      </div>
      <div id="email-settings-style-body" class="email-settings-section-body">
        <label class="email-settings-field">
        <span class="settings-label">Writing style</span>
        <textarea id="email-writing-style-text" data-setting-key="email_writing_style" rows="6">${_esc(style)}</textarea>
        </label>
        <div class="email-settings-actions">
          <span class="email-style-settings-status" role="status"></span>
          <button type="button" class="memory-toolbar-btn email-style-settings-extract">
            ${icon('sparkles', { size: 11, cls: 'email-unsub-accent-icon' })}
            Extract
          </button>
          <button class="email-style-extract-help" aria-label="What does Extract do?" title="Extract analyses sent emails from the selected account and saves a writing-style prompt for AI replies.">?</button>
          <button type="button" class="memory-toolbar-btn email-style-settings-save">
            ${icon('save', { size: 11 })}
            Save
          </button>
        </div>
      </div>
    </div>
  `;
}

export async function _showEmailSettingsPage() {
  const modal = document.getElementById('email-lib-modal');
  const page = document.getElementById('email-lib-settings-page');
  const btn = document.getElementById('email-lib-settings-btn');
  if (!modal || !page) return;
  modal.classList.add('email-settings-mode');
  page.hidden = false;
  page.scrollTop = 0;
  page.querySelector('.email-settings-body')?.scrollTo(0, 0);
  const headerBackBtn = document.getElementById('email-settings-header-back');
  if (headerBackBtn) headerBackBtn.style.display = 'inline-flex';
  btn?.classList.add('active');
  btn?.setAttribute('aria-expanded', 'true');
  page.innerHTML = `
    <div class="email-settings-page-head">
      <h2 class="email-settings-title">${_EMAIL_SETTINGS_ICON}<span>Email settings</span></h2>
    </div>
    <div class="email-settings-body">
      ${loadingHtml()}
    </div>
  `;
  let cfg;
  let writingStyle = '';
  try {
    if (await _loadAccounts() === false) throw new Error('mail accounts not loaded');
    const head = page.querySelector('.email-settings-page-head');
    const accountSelectHtml = _emailSettingsAccountSelectHtml();
    const oldPicker = page.querySelector('.email-settings-account-picker');
    if (oldPicker) oldPicker.remove();
    const title = head?.querySelector('.email-settings-title');
    if (title && accountSelectHtml) title.insertAdjacentHTML('beforeend', accountSelectHtml);
    [cfg, writingStyle] = await Promise.all([
      _fetchEmailSettingsConfig(),
      _fetchEmailWritingStyle().catch(() => ''),
    ]);
  } catch (err) {
    console.warn('[mail] settings not loaded', err);
    const errBody = page.querySelector('.email-settings-body');
    errBody.innerHTML = errorHtml({ text: 'The email settings could not be loaded.', className: 'email-settings-error',
      action: { label: 'Retry', data: { emailSettingsRetry: '1' } } });
    errBody.querySelector('[data-email-settings-retry]')?.addEventListener('click', () => { _showEmailSettingsPage(); });
    return;
  }
  page.querySelector('.email-settings-body').innerHTML = _emailWritingStyleHtml(writingStyle) + _emailDisplaySettingsHtml(cfg) + _emailCleanupSettingsHtml() + _emailSettingsFormHtml(cfg);
  page.querySelector('.email-settings-body')?.scrollTo(0, 0);
  state._libAutoReplyActive = _isAutoReplyActiveForCurrentAccount(cfg);
  state._libAutoReplyDraftActive = null;
  _syncEmailAutoReplyTitle(state._libAutoReplyActive);
  _renderAccountsStrip();
  _syncAutoReplyCalendarEvent(cfg).catch((err) => console.warn('Failed to reconcile auto-reply calendar event:', err));
    page.querySelector('#email-settings-account-select')?.addEventListener('change', async (ev) => {
      state._libAccountId = ev.currentTarget.value || null;
      state._libAutoReplyDraftActive = null;
      _publishActiveAccount();
      _syncEmailSettingsAccountPicker(page);
      _renderAccountsStrip();
    _resetEmailListForFreshLoad();
    _loadEmails({ useCache: true });
    _loadFolders({ resetMissing: true }).catch(() => {});
    page.querySelector('.email-unsubscribe-inline-panel')?.remove();
    const body = page.querySelector('.email-settings-body');
    if (body) body.innerHTML = loadingHtml();
    try {
      const [nextCfg, nextStyle] = await Promise.all([
        _fetchEmailSettingsConfig(),
        _fetchEmailWritingStyle().catch(() => ''),
      ]);
      if (body) body.innerHTML = _emailWritingStyleHtml(nextStyle) + _emailDisplaySettingsHtml(nextCfg) + _emailCleanupSettingsHtml() + _emailSettingsFormHtml(nextCfg);
      state._libAutoReplyActive = _isAutoReplyActiveForCurrentAccount(nextCfg);
      state._libAutoReplyDraftActive = null;
      _syncEmailAutoReplyTitle(state._libAutoReplyActive);
      _renderAccountsStrip();
      _syncAutoReplyCalendarEvent(nextCfg).catch((err) => console.warn('Failed to reconcile auto-reply calendar event:', err));
      _bindEmailSettingsPageControls(page);
    } catch (_) {
      if (body) body.innerHTML = errorHtml({ text: 'The email settings could not be loaded.', className: 'email-settings-error' });
      }
    });
  _bindEmailDefaultPick(page);
  _bindEmailSettingsPageControls(page);
}

/** "default" pick beside the account select (mail window and Settings > Email). */
export function _bindEmailDefaultPick(host) {
  const pick = host?.querySelector('.email-settings-default');
  if (!pick) return;
  pick.addEventListener('click', async (ev) => {
    ev.stopPropagation();
    const acctId = ev.currentTarget.dataset.emailDefaultId;
    const account = (state._libAccounts || []).find(a => a && a.id === acctId);
    if (!acctId || account?.is_default) return;
    try {
      await apiJson(`${API_BASE}/api/email/accounts/${encodeURIComponent(acctId)}/set-default`, { method: 'POST' });
      for (const a of state._libAccounts) a.is_default = a.id === acctId;
      _syncEmailSettingsAccountPicker(host);
      _renderAccountsStrip();
    } catch (err) {
      console.error('Set default account failed:', err);
    }
  });
  pick.addEventListener('keydown', (ev) => {
    if (ev.key !== 'Enter' && ev.key !== ' ') return;
    ev.preventDefault();
    ev.currentTarget.click();
  });
}

export function _bindEmailSettingsPageControls(page) {
  page.querySelector('.email-settings-clean-btn')?.addEventListener('click', (ev) => {
    _openUnsubscribeReviewModal(ev.currentTarget, { forceRescan: true });
  });
  const showTagsToggle = page.querySelector('#email-settings-show-tags');
  const syncDisplayTagsState = () => {
    const section = page.querySelector('.email-settings-display-section');
    const stateLabel = page.querySelector('.email-settings-display-enabled-state');
    const enabled = !!showTagsToggle?.checked;
    section?.classList.toggle('is-disabled', !enabled);
    section?.classList.toggle('is-enabled', enabled);
    if (stateLabel) stateLabel.textContent = enabled ? 'Show' : 'Hide';
  };
  showTagsToggle?.addEventListener('change', (ev) => {
    state._libShowTags = !!ev.target.checked;
    Storage.setBool('outis.email.showTags', state._libShowTags);
    _renderGrid();
    document.dispatchEvent(new CustomEvent('outis:email-tags-toggle', { detail: { show: state._libShowTags } }));
    if (state._libShowTags && !_loadedEmailsHaveVisibleTags()) _notifyNoLoadedEmailTags();
    syncDisplayTagsState();
  });
  syncDisplayTagsState();
  const inlineImagesToggle = page.querySelector('#email-settings-view-inline-images');
  const syncInlineImagesState = () => {
    const section = page.querySelector('.email-settings-inline-images-section');
    const shown = !!inlineImagesToggle?.checked;
    section?.classList.toggle('is-disabled', !shown);
    section?.classList.toggle('is-enabled', shown);
  };
  inlineImagesToggle?.addEventListener('change', async (ev) => {
    const enabled = !!ev.target.checked;
    const previous = state._libViewInlineImages;
    state._libViewInlineImages = enabled;
    _writeEmailInlineImagesPreference(enabled);
    syncInlineImagesState();
    try {
      const res = await fetch(emailApiUrl('/api/email/config', {
        account_id: state._libAccountId || undefined,
      }), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ email_view_inline_images: enabled }),
      });
      forgetSharedGets('/api/email/config');
      await throwIfNotOk(res);
      document.querySelectorAll('.email-card-reader').forEach(reader => _wireEmailInlineImages(reader));
    } catch (err) {
      state._libViewInlineImages = previous;
      _writeEmailInlineImagesPreference(previous);
      ev.target.checked = previous !== false;
      syncInlineImagesState();
      showToast?.('Failed to save inline image setting');
      console.error('Failed to save inline image setting:', err);
    }
  });
  syncInlineImagesState();
  page.querySelectorAll('[data-open-email-tasks]').forEach(btn => btn.addEventListener('click', _openTasksForEmailTags));
  page.querySelector('#email-settings-calendar-changes')?.addEventListener('change', async (ev) => {
    const value = ev.target.value;
    try {
      const res = await fetch(emailApiUrl('/api/email/config', {
        account_id: state._libAccountId || undefined,
      }), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ email_calendar_changes: value }),
      });
      forgetSharedGets('/api/email/config');
      await throwIfNotOk(res);
    } catch (err) {
      ev.target.value = value === 'auto' ? 'ask' : 'auto';
      showToast?.('Failed to save the event changes setting');
      console.error('Failed to save the event changes setting:', err);
    }
  });
  page.querySelector('#email-settings-translate-language')?.addEventListener('change', async (ev) => {
    const language = String(ev.target.value || '').trim() || 'English';
    ev.target.value = language;
    try {
      const res = await fetch(emailApiUrl('/api/email/config', {
        account_id: state._libAccountId || undefined,
      }), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ email_translate_language: language }),
      });
      forgetSharedGets('/api/email/config');
      await throwIfNotOk(res);
    } catch (err) {
      showToast?.('Failed to save translation language');
      console.error('Failed to save translation language:', err);
    }
  });
  const autoReplyStart = page.querySelector('#email-auto-reply-start');
  const seedAutoReplyStartDate = () => {
    if (autoReplyStart && !autoReplyStart.value) autoReplyStart.value = localDay();
  };
  upgradeDateFields(page.querySelector('#email-settings-auto-reply-body'));
  const autoReplyStartText = autoReplyStart?._dateFieldText;
  autoReplyStartText?.addEventListener('focus', seedAutoReplyStartDate);
  autoReplyStartText?.parentElement?.querySelector('.date-field-pick')?.addEventListener('pointerdown', seedAutoReplyStartDate);
  const enabledToggle = page.querySelector('#email-auto-reply-enabled');
  const syncEnabledState = () => {
    const section = page.querySelector('.email-settings-auto-reply-section');
    const stateLabel = section?.querySelector('.email-settings-enabled-state');
    const enabled = !!enabledToggle?.checked;
    section?.classList.toggle('is-disabled', !enabled);
    section?.classList.toggle('is-enabled', enabled);
    if (stateLabel) stateLabel.textContent = enabled ? 'Enabled' : 'Disabled';
  };
  const saveAutoReplySettings = async ({ quiet = false } = {}) => {
    const saveBtn = page.querySelector('.email-settings-save');
    const status = page.querySelector('.email-settings-status');
    if (saveBtn && !quiet) saveBtn.disabled = true;
    _setEmailSaveIcon(saveBtn, false);
    if (status) {
      status.classList.remove('is-success', 'is-error');
      status.textContent = 'Saving…';
    }
    const payload = {
      email_auto_reply: !!page.querySelector('#email-auto-reply-enabled')?.checked,
      email_auto_reply_start: page.querySelector('#email-auto-reply-start')?.value || '',
      email_auto_reply_end: page.querySelector('#email-auto-reply-end')?.value || '',
      email_auto_reply_subject: page.querySelector('#email-auto-reply-subject')?.value || '',
      email_auto_reply_message: page.querySelector('#email-auto-reply-message')?.value || '',
      email_auto_reply_cooldown: page.querySelector('#email-auto-reply-cooldown')?.value || 'period',
      email_auto_reply_scope: 'account',
      email_auto_reply_account_id: state._libAccountId || '',
      email_auto_reply_exclude_automated: !!page.querySelector('#email-auto-reply-exclude')?.checked,
      email_auto_reply_pause_notifications: !!page.querySelector('#email-auto-reply-pause')?.checked,
    };
    try {
      const res = await fetch(emailApiUrl('/api/email/config', {
        account_id: state._libAccountId || undefined,
      }), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify(payload),
      });
      forgetSharedGets('/api/email/config');
      await throwIfNotOk(res);
      const savedCfg = {
        enabled: !!payload.email_auto_reply,
        start: payload.email_auto_reply_start,
        end: payload.email_auto_reply_end,
      };
      let calendarSynced = true;
      try {
        await _syncAutoReplyCalendarEvent(savedCfg);
      } catch (calendarErr) {
        calendarSynced = false;
        console.warn('Failed to sync auto-reply calendar event:', calendarErr);
      }
      if (status) {
        status.classList.add('is-success');
        status.textContent = 'Saved';
      }
      _setEmailSaveIcon(saveBtn, true);
      if (!quiet) showToast?.('Email settings saved');
      if (!calendarSynced) showToast?.('Saved, but the calendar event could not be updated');
      state._libAutoReplyActive = _isAutoReplyActiveForCurrentAccount(savedCfg);
      state._libAutoReplyDraftActive = null;
      _syncEmailAutoReplyTitle(state._libAutoReplyActive);
      _renderAccountsStrip();
      _refreshUnreadBadge({ preserveAutoReplyTitle: true }).catch(() => {});
      setTimeout(() => { _setEmailSaveIcon(saveBtn, false); if (status) status.textContent = ''; }, quiet ? 900 : 1400);
      return true;
    } catch (err) {
      if (status) {
        status.classList.add('is-error');
        status.textContent = 'Save failed';
      }
      showToast?.('Failed to save email settings');
      return false;
    } finally {
      if (saveBtn) saveBtn.disabled = false;
    }
  };
  enabledToggle?.addEventListener('change', () => {
    syncEnabledState();
    state._autoReplyRefreshSeq += 1;
    const active = _isAutoReplyActiveForCurrentAccount({
      email_auto_reply: !!enabledToggle.checked,
      email_auto_reply_start: autoReplyStart?.value || '',
      email_auto_reply_end: page.querySelector('#email-auto-reply-end')?.value || '',
      email_auto_reply_scope: 'account',
      email_auto_reply_account_id: state._libAccountId || '',
    });
    state._libAutoReplyActive = active;
    state._libAutoReplyDraftActive = active;
    _syncEmailAutoReplyTitle(active);
    _renderAccountsStrip();
    saveAutoReplySettings({ quiet: true });
  });
  syncEnabledState();
  page.querySelector('.email-settings-save')?.addEventListener('click', async () => {
    await saveAutoReplySettings();
  });
  page.querySelector('.email-style-settings-save')?.addEventListener('click', async () => {
    const saveBtn = page.querySelector('.email-style-settings-save');
    const status = page.querySelector('.email-style-settings-status');
    saveBtn.disabled = true;
    _setEmailSaveIcon(saveBtn, false);
    if (status) {
      status.classList.remove('is-success', 'is-error');
      status.textContent = 'Saving…';
    }
    try {
      await apiJson(emailApiUrl('/api/email/style', {
        account_id: state._libAccountId || undefined,
      }), {
        method: 'PUT',
        body: { style: page.querySelector('#email-writing-style-text')?.value || '' },
      });
      if (status) {
        status.classList.add('is-success');
        status.textContent = 'Saved';
      }
      _setEmailSaveIcon(saveBtn, true);
      showToast?.('Email writing style saved');
      setTimeout(() => { _setEmailSaveIcon(saveBtn, false); if (status) status.textContent = ''; }, 1400);
    } catch (err) {
      if (status) {
        status.classList.add('is-error');
        status.textContent = 'Save failed';
      }
      showToast?.('Failed to save email writing style');
    } finally {
      saveBtn.disabled = false;
    }
  });
  page.querySelector('.email-style-settings-extract')?.addEventListener('click', async () => {
    const extractBtn = page.querySelector('.email-style-settings-extract');
    const saveBtn = page.querySelector('.email-style-settings-save');
    const status = page.querySelector('.email-style-settings-status');
    const styleEl = page.querySelector('#email-writing-style-text');
    extractBtn.disabled = true;
    if (saveBtn) saveBtn.disabled = true;
    let wp = null;
    if (status) {
      status.innerHTML = '';
      try {
        wp = spinnerModule.createWhirlpool(14);
        wp.element.style.cssText = 'display:inline-block;vertical-align:-3px;margin-right:6px;';
        status.appendChild(wp.element);
        status.appendChild(document.createTextNode('Analysing sent emails…'));
      } catch (_) {
        status.textContent = 'Analysing sent emails…';
      }
    }
    try {
      const data = await apiJson(emailApiUrl('/api/email/extract-style', {
        account_id: state._libAccountId || undefined,
      }), { body: { sample_count: 15 } });
      if (!data.success || !data.style) throw new Error(detailText(data, 'Nothing extracted'));
      if (styleEl) styleEl.value = data.style;
      if (status) status.textContent = 'Extracted';
      showToast?.('Email writing style extracted');
      setTimeout(() => { if (status) status.textContent = ''; }, 1800);
    } catch (err) {
      if (status) status.textContent = err?.message || 'Extract failed';
      showToast?.('Failed to extract email writing style');
    } finally {
      if (wp && wp.destroy) { try { wp.destroy(); } catch (_) {} }
      extractBtn.disabled = false;
      if (saveBtn) saveBtn.disabled = false;
    }
  });
}

export function _hideEmailSettingsPage() {
  const modal = document.getElementById('email-lib-modal');
  const page = document.getElementById('email-lib-settings-page');
  const btn = document.getElementById('email-lib-settings-btn');
  const headerBackBtn = document.getElementById('email-settings-header-back');
  modal?.classList.remove('email-settings-mode');
  if (page) page.hidden = true;
  if (headerBackBtn) headerBackBtn.style.display = 'none';
  btn?.classList.remove('active');
  btn?.setAttribute('aria-expanded', 'false');
}

/** Confirm line for removing an account: its unsent mail counts ('' when none or unknown). */
export async function accountRemovalNote(accountId) {
  if (!accountId) return '';
  try {
    const d = await apiJson(`${API_BASE}/api/email/accounts/${encodeURIComponent(accountId)}/pending`);
    const n = Number(d?.scheduled) || 0;
    const m = Number(d?.drafts) || 0;
    if (n + m <= 0) return '';
    return `${n} scheduled email${n === 1 ? '' : 's'} and ${m} draft${m === 1 ? '' : 's'} from this account will not be sent.`;
  } catch (_) {
    return '';
  }
}
