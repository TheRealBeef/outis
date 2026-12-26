import spinnerModule from '../ui/widgets/spinner.js';
import { errorText, errorHtml } from '../ui/widgets/panelStates.js';
import uiModule, { showToast } from '../ui/widgets/ui.js?v=20261027b9';
import { _esc, _extractName, _senderColor } from './utils.js';
import { state } from './state.js';
import { loaded as loadedLazy, lazyOpen } from '../ui/boot/lazyModules.js';
import { registerEscapeLayer, unbindExpandedCardDismiss } from '../ui/window/escMenuStack.js';
// Shared tool-window builder; inner Escape only for front window.
import { isEscapeTarget } from '../ui/window/shell.js';
import { _aiReplyIcon, _handleAiReplyButton, _hasMultipleRecipients } from './aiReply.js';
import {
  _buildAttsHtmlFor,
  _loadDeferredAttachmentsIntoReader,
  _wireEmailAttachmentWrap,
} from './attachments.js';
import { _safeRenderEmailBody, _wireEmailInlineImages } from './bodyRender.js';
import { _showReaderMoreMenu } from './menus.js';
import { _emailBodyTextForTranslate, _summarizeEmail } from './reader.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { copyText } from '../ui/widgets/clipboard.js';
import Storage from '../ui/boot/storage.js';
import { placeNear } from '../ui/widgets/placement.js';
import { _noteEmailView, _snapEmailModalToLeftSidebar } from './index.js';
import { _normalizeEmailStateFlags } from './list.js';
import { _clearDoneResponseTagsLocal, _emailReaderSkeletonHtml, _syncCardNavArrows } from './cards.js';
import { _hasActiveEmailSearchResults } from './search.js';
import { _acct } from './actions.js';

const API_BASE = window.location.origin;
let _emailCardOpenSeq = 0;
let _emailReadMutationSeq = 0;
const _emailReadMutations = new Map();
let _activeEmailReaderForSelectAll = null;

export function _isEmailTypingTarget(t) {
  return !!(t && (
    t.tagName === 'INPUT' ||
    t.tagName === 'TEXTAREA' ||
    t.tagName === 'SELECT' ||
    t.isContentEditable
  ));
}

export function _selectEmailReaderContents(reader) {
  if (!reader || !reader.isConnected) return false;
  const hiddenModal = reader.closest('.modal.hidden');
  if (hiddenModal) return false;
  const range = document.createRange();
  range.selectNodeContents(reader);
  const sel = window.getSelection();
  sel?.removeAllRanges();
  sel?.addRange(range);
  return true;
}

export function _markEmailReaderActive(reader) {
  if (!reader) return;
  _activeEmailReaderForSelectAll = reader;
  if (reader.dataset.selectAllWired === '1') return;
  reader.dataset.selectAllWired = '1';
  reader.addEventListener('pointerdown', () => { _activeEmailReaderForSelectAll = reader; }, true);
  reader.addEventListener('focusin', () => { _activeEmailReaderForSelectAll = reader; }, true);
}

export function _readerErrorText(message) {
  const msg = String(message || '').replace(/^Failed to load(?: email)?:\s*/i, '');
  return errorText(msg ? new Error(msg) : null, 'The email could not be loaded.');
}

function _emailReaderLoadErrorHtml(message) {
  return errorHtml({
    text: _readerErrorText(message),
    action: { label: 'Retry', className: 'email-reader-retry-btn' },
    className: 'email-reader-load-error',
  });
}

export function _showEmailReaderLoadError(reader, message, onRetry) {
  if (!reader) return;
  reader.classList.remove('email-card-reader-loading');
  reader.classList.add('email-card-reader-error');
  reader.style.minHeight = '';
  reader.innerHTML = _emailReaderLoadErrorHtml(message);
  const retry = reader.querySelector('.email-reader-retry-btn');
  retry?.addEventListener('click', (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    onRetry?.();
  });
  _markEmailReaderActive(reader);
}

export function _openCalendarEventFromEmail(uid) {
  const target = String(uid || '').trim();
  if (!target) return;
  if (/^[0-9a-f]{32}$/.test(target)) {
    window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: { id: target } }));
    return;
  }
  lazyOpen(() => loadedLazy('calendar'), mod => {
    const open = mod.openCalendarTo || (mod.default && mod.default.openCalendarTo);
    if (open) open(target);
  }, 'the calendar');
}

export function _stampReaderContext(reader, em, folder, account) {
  if (!reader || !em) return;
  reader.dataset.emailUid = String(em.uid || '');
  reader.dataset.emailFolder = String(folder || state._libFolder || 'INBOX');
  reader.dataset.emailAccount = String(account || state._libAccountId || '');
  if (em.subject) reader.dataset.emailSubject = String(em.subject);
  if (em.from_address || em.from_name) {
    reader.dataset.emailFrom = String(em.from_address || em.from_name);
  }
}

function _getActiveEmailContext() {
  const candidates = [];
  if (_activeEmailReaderForSelectAll && _activeEmailReaderForSelectAll.isConnected) {
    candidates.push(_activeEmailReaderForSelectAll);
  }
  document.querySelectorAll('.modal[id^="email-reader-"]:not(.hidden):not(.modal-minimized) .email-card-reader').forEach(el => candidates.push(el));
  document.querySelectorAll('#email-lib-modal:not(.hidden) .doclib-card.email-card-expanded .email-card-reader').forEach(el => candidates.push(el));
  for (const r of candidates) {
    const uid = r?.dataset?.emailUid;
    if (uid) {
      return {
        uid,
        folder: r.dataset.emailFolder || 'INBOX',
        account: r.dataset.emailAccount || '',
        subject: r.dataset.emailSubject || '',
        from: r.dataset.emailFrom || '',
      };
    }
  }
  return null;
}

try { window.__outisGetActiveEmailContext = _getActiveEmailContext; } catch (_) {}

const _COPY_EMAIL_ICON = icon('copy', { size: 11 });

function _decodeAttrValue(v) {
  const tmp = document.createElement('textarea');
  tmp.innerHTML = v || '';
  return tmp.value;
}

function _emailAddressFromRecipientText(text) {
  const raw = String(text || '').trim();
  const angle = raw.match(/<\s*([^<>@\s]+@[^<>\s]+)\s*>/);
  if (angle) return angle[1].trim();
  const any = raw.match(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/i);
  return any ? any[0].trim() : raw;
}

export function _splitRecipientList(raw) {
  const out = [];
  let cur = '';
  let quote = false;
  let angle = false;
  const s = String(raw || '');
  for (let i = 0; i < s.length; i += 1) {
    const ch = s[i];
    if (ch === '"' && s[i - 1] !== '\\') quote = !quote;
    else if (ch === '<' && !quote) angle = true;
    else if (ch === '>' && !quote) angle = false;

    if (ch === ',' && !quote && !angle) {
      const part = cur.trim();
      if (part) out.push(part);
      cur = '';
      continue;
    }
    cur += ch;
  }
  const tail = cur.trim();
  if (tail) out.push(tail);
  return out;
}

async function _copyTextToClipboard(text) {
  const value = String(text || '');
  if (!value) return false;
  try { return await copyText(value); } catch (_) { return false; }
}

export function _wireMetaToggle(root) {
  const toggle = root && root.querySelector('.email-reader-meta-toggle');
  const details = root && root.querySelector('.email-reader-meta-details');
  if (!toggle || !details) return;
  const meta = details.closest('.email-reader-meta');
  toggle.addEventListener('click', (ev) => {
    ev.stopPropagation();
    const open = details.hasAttribute('hidden');
    if (open) details.removeAttribute('hidden');
    else details.setAttribute('hidden', '');
    toggle.setAttribute('aria-expanded', String(open));
    toggle.classList.toggle('open', open);
    if (meta) meta.classList.toggle('email-reader-meta-expanded', open);
  });
}

export function _recipientMetaToggleHtml(data = {}) {
  const ccCount = _splitRecipientList(data.cc || '').length;
  if (ccCount) {
    return `<button class="email-reader-meta-toggle email-reader-cc-toggle" type="button" aria-expanded="false" title="Show Cc recipients"><span>Cc +${ccCount}</span>${icon('chevron-down', { size: 9 })}</button>`;
  }
  if (!data.to) return '';
  return `<button class="email-reader-meta-toggle" type="button" aria-expanded="false" title="Show recipients">${icon('chevron-down', { size: 11 })}</button>`;
}

export function _recipientChipHtml(full, label, extraClass = '') {
  const fullText = String(full || '').trim();
  const addr = _emailAddressFromRecipientText(fullText);
  const labelText = String(label || addr || fullText || '').trim();
  const cls = `recipient-chip${extraClass ? ` ${extraClass}` : ''}`;
  return `<span class="${cls}" data-full="${_esc(fullText || labelText)}" data-email="${_esc(addr)}" title="Click for details"><span class="recipient-chip-label">${_esc(labelText)}</span><button type="button" class="recipient-chip-copy" title="Copy email" aria-label="Copy email" hidden>${_COPY_EMAIL_ICON}</button></span>`;
}

let _recipientChipPopoverCtl = null;

function _closeRecipientChipPopover() {
  try { _recipientChipPopoverCtl?.abort(); } catch {}
  _recipientChipPopoverCtl = null;
  document.querySelector('.recipient-chip-popover')?.remove();
  document.querySelectorAll('.recipient-chip.popover-open').forEach(chip => {
    chip.classList.remove('popover-open');
  });
}

function _showRecipientChipPopover(chip) {
  if (!chip) return false;
  _closeRecipientChipPopover();
  const full = _decodeAttrValue(chip.dataset.full || '').trim();
  const email = chip.dataset.email || _emailAddressFromRecipientText(full);
  const name = chip.dataset.name || chip.querySelector('.recipient-chip-label')?.textContent?.trim() || '';
  const detail = full || email || name;
  if (!detail) return true;

  chip.classList.add('popover-open');
  const pop = document.createElement('div');
  pop.className = 'recipient-chip-popover';
  pop.setAttribute('role', 'dialog');
  pop.setAttribute('aria-label', 'Sender details');
  pop.innerHTML = `
    <div class="recipient-chip-popover-main">
      ${name && detail !== name ? `<div class="recipient-chip-popover-name">${_esc(name)}</div>` : ''}
      <div class="recipient-chip-popover-detail">${_esc(detail)}</div>
    </div>
    ${email ? `<button type="button" class="recipient-chip-popover-copy" title="Copy email" aria-label="Copy email">${_COPY_EMAIL_ICON}</button>` : ''}
  `;
  document.body.appendChild(pop);

  placeNear(chip, pop, { gap: 6 });

  const ctl = new AbortController();
  _recipientChipPopoverCtl = ctl;
  pop.querySelector('.recipient-chip-popover-copy')?.addEventListener('click', async (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    try {
      const copied = await _copyTextToClipboard(email);
      if (!copied) throw new Error('copy failed');
      ev.currentTarget.classList.add('copied');
      showToast?.('Email copied');
      setTimeout(_closeRecipientChipPopover, 650);
    } catch (_) {
      showToast?.('Copy failed');
    }
  }, { signal: ctl.signal });
  setTimeout(() => {
    document.addEventListener('pointerdown', (ev) => {
      if (pop.contains(ev.target) || chip.contains(ev.target)) return;
      _closeRecipientChipPopover();
    }, { signal: ctl.signal, capture: true });
  }, 0);
  // Escape closes only popover (ui.js arbiter).
  const unregEsc = registerEscapeLayer(_closeRecipientChipPopover, () => pop.isConnected);
  ctl.signal.addEventListener('abort', unregEsc);
  window.addEventListener('resize', _closeRecipientChipPopover, { signal: ctl.signal });
  window.addEventListener('scroll', _closeRecipientChipPopover, { signal: ctl.signal, capture: true });
  return true;
}

export function _wireRecipientChips(root) {
  if (!root || root.dataset.recipientChipsWired === '1') return;
  root.dataset.recipientChipsWired = '1';
  root.addEventListener('click', async (ev) => {
    const copyBtn = ev.target.closest?.('.recipient-chip-copy');
    if (copyBtn && root.contains(copyBtn)) {
      ev.stopPropagation();
      ev.preventDefault();
      const chip = copyBtn.closest('.recipient-chip');
      const email = chip?.dataset.email || _emailAddressFromRecipientText(_decodeAttrValue(chip?.dataset.full || ''));
      if (!email) return;
      try {
        const copied = await _copyTextToClipboard(email);
        if (!copied) throw new Error('copy failed');
        copyBtn.classList.add('copied');
        copyBtn.title = 'Copied';
        showToast?.('Email copied');
        setTimeout(() => {
          copyBtn.classList.remove('copied');
          copyBtn.title = 'Copy email';
        }, 900);
      } catch (_) {
        showToast?.('Copy failed');
      }
      return;
    }

    const chip = ev.target.closest?.('.recipient-chip');
    if (!chip || !root.contains(chip)) return;
    ev.stopPropagation();
    ev.preventDefault();
    if (_showRecipientChipPopover(chip)) return;
    const label = chip.querySelector('.recipient-chip-label');
    const copy = chip.querySelector('.recipient-chip-copy');
    if (chip.classList.contains('expanded')) {
      chip.classList.remove('expanded');
      if (label) label.textContent = chip.dataset.name || label.textContent;
      if (copy) copy.hidden = true;
    } else {
      if (!chip.dataset.name && label) chip.dataset.name = label.textContent.trim();
      chip.classList.add('expanded');
      const expandedText = _decodeAttrValue(chip.dataset.full || '').trim()
        || chip.dataset.name
        || chip.dataset.email
        || label?.textContent?.trim()
        || '';
      if (label && expandedText) label.textContent = expandedText;
      if (copy) copy.hidden = false;
    }
  });
}

function _emailReaderForSelectAllTarget(target) {
  if (_isEmailTypingTarget(target)) return null;
  const direct = target?.closest?.('.email-card-reader, #email-lib-modal .doclib-card.doclib-card-expanded');
  if (direct) return direct.querySelector?.('.email-card-reader') || direct;
  const expanded = document.querySelector('#email-lib-modal:not(.hidden) .doclib-card.doclib-card-expanded .email-card-reader');
  if (expanded) return expanded;
  return _activeEmailReaderForSelectAll;
}

document.addEventListener('keydown', (e) => {
  if (!(e.ctrlKey || e.metaKey) || String(e.key || '').toLowerCase() !== 'a') return;
  const reader = _emailReaderForSelectAllTarget(e.target);
  if (!_selectEmailReaderContents(reader)) return;
  e.preventDefault();
  e.stopPropagation();
  e.stopImmediatePropagation?.();
}, true);

function _emailReadContextKey(context) {
  return [context.accountId, context.folder, context.uid].map(value => String(value || '')).join('\u0000');
}

function _emailReadContextIsCurrent(context) {
  if (!context) return true;
  return (
    String(state._libAccountId || '') === context.accountId &&
    String(state._libFolder || 'INBOX') === context.libraryFolder &&
    state._emailMailboxGeneration === context.mailboxGeneration
  );
}

function _emailMatchesReadContext(email, context) {
  if (String(email?.uid || '') !== context.uid) return false;
  const accountId = String(email?.account_id || context.accountId);
  const folder = String(email?.folder || context.folder);
  return accountId === context.accountId && folder === context.folder;
}

export function _syncEmailReadState(uid, isRead = true, context = null) {
  if (uid == null) return;
  const uidStr = String(uid);
  const read = !!isRead;
  if (context && (!_emailReadContextIsCurrent(context) || uidStr !== context.uid)) return;
  const match = (state._libEmails || []).find(x => (
    context ? _emailMatchesReadContext(x, context) : String(x.uid) === uidStr
  ));
  if (match) match.is_read = read;

  document.querySelectorAll('.doclib-card[data-uid="' + CSS.escape(uidStr) + '"]').forEach(card => {
    if (context && (
      String(card.dataset.emailAccount || '') !== context.accountId ||
      String(card.dataset.emailFolder || '') !== context.folder
    )) return;
    card.classList.toggle('email-card-unread', !read);
    const titleRow = card.querySelector('.email-card-titlerow');
    if (read) {
      card.querySelectorAll('.email-card-unread-dot, [data-unread-dot]').forEach(n => n.remove());
      if (titleRow) {
        titleRow.querySelectorAll('span').forEach(s => {
          const st = s.getAttribute('style') || '';
          if (/width:\s*6px/.test(st) && /border-radius:\s*50%/.test(st)) s.remove();
        });
      }
      return;
    }

    if (!titleRow || titleRow.querySelector('.email-card-unread-dot, [data-unread-dot]')) return;
    const isSentFolder = /sent/i.test(state._libFolder || '');
    if (isSentFolder) return;
    const senderName = match ? (match.from_name || match.from_address || '') : '';
    const dot = document.createElement('span');
    dot.className = 'email-card-unread-dot';
    dot.style.cssText = `width:6px;height:6px;border-radius:50%;background:${_senderColor(senderName)};flex-shrink:0;margin-left:2px;`;
    const done = titleRow.querySelector('.email-card-done');
    const navArrows = titleRow.querySelector('.email-card-nav-arrows');
    if (done) done.insertAdjacentElement('afterend', dot);
    else if (navArrows) titleRow.insertBefore(dot, navArrows);
    else titleRow.appendChild(dot);
  });
}

export function _syncEmailDoneState(uid, isDone = true, context = null) {
  if (uid == null) return;
  const uidStr = String(uid);
  const done = !!isDone;
  const match = (state._libEmails || []).find(x => (
    context ? _emailMatchesReadContext(x, context) : String(x.uid) === uidStr
  ));
  if (match) {
    match.is_answered = done;
    match.is_done = done;
  }
  document.querySelectorAll('.doclib-card[data-uid="' + CSS.escape(uidStr) + '"]').forEach(card => {
    if (context && (
      String(card.dataset.emailAccount || '') !== context.accountId ||
      String(card.dataset.emailFolder || '') !== context.folder
    )) return;
    card.classList.toggle('email-card-answered', done);
    const check = card.querySelector('.email-card-done');
    if (check) {
      check.classList.toggle('active', done);
      check.title = done ? 'Mark not done' : 'Mark done';
    }
    if (done) {
      card.querySelectorAll('.email-tag-urgent, .email-tag-reply-soon, .email-tag-action-needed').forEach(n => n.remove());
    }
  });
}

window.addEventListener('email-answered', (e) => {
  const uid = e.detail && e.detail.uid;
  if (uid == null) return;
  const em = (state._libEmails || []).find(x => String(x.uid) === String(uid));
  if (em) {
    em.is_answered = true;
    em.is_done = true;
    em.is_read = true;
    _clearDoneResponseTagsLocal(em);
  }
  _syncEmailDoneState(uid, true);
  _syncEmailReadState(uid, true);
  document.querySelectorAll('.doclib-card[data-uid="' + CSS.escape(String(uid)) + '"]').forEach(card => {
    card.classList.add('email-card-answered');
    card.classList.remove('email-card-unread');
    card.querySelectorAll('.email-tag-urgent, .email-tag-reply-soon, .email-tag-action-needed').forEach(n => n.remove());
    const check = card.querySelector('.email-card-done');
    if (check) check.classList.add('active');
  });
});

export async function _openDraftInComposer(em) {
  if (!state._docModule?.openEmailDraft) return false;
  const folder = em?.folder || state._libFolder || 'Drafts';
  const account = state._libAccountId ? `&account_id=${encodeURIComponent(state._libAccountId)}` : '';
  const data = await apiJson(`${API_BASE}/api/email/read/${encodeURIComponent(em.uid)}?folder=${encodeURIComponent(folder)}${account}&mark_seen=false`, {
    fallback: 'Draft load failed',
  });
  if (data.error) throw new Error(data.error);
  await state._docModule.openEmailDraft({ ...em, ...data });
  return true;
}

const _emailReadPrefetching = new Set();
let _emailReadPrefetchTimer = null;

function _prefetchAdjacentEmails(card, count = 1) {
  if (!card || state._libFolder === '__scheduled__') return;
  const grid = card.closest('.doclib-grid');
  if (!grid) return;
  const cards = [...grid.querySelectorAll('.doclib-card[data-uid]')];
  const idx = cards.indexOf(card);
  if (idx === -1) return;
  const targets = [];
  for (let i = 1; i <= count; i++) {
    if (cards[idx + i]) targets.push(cards[idx + i]);
  }
  if (targets.length < count) {
    for (let i = 1; targets.length < count && cards[idx - i]; i++) targets.push(cards[idx - i]);
  }
  const target = targets.find(t => t?.dataset?.uid);
  const uid = target?.dataset?.uid;
  if (!uid) return;
  const _emFold = (() => {
    const emObj = (state._libEmails || []).find(e => String(e.uid) === String(uid));
    return (emObj && emObj.folder) || state._libFolder || 'INBOX';
  })();
  const key = `${state._libAccountId || ''}|${_emFold}|${uid}`;
  if (_emailReadPrefetching.has(key) || _emailReadPrefetching.size > 0) return;
  if (_emailReadPrefetchTimer) clearTimeout(_emailReadPrefetchTimer);
  _emailReadPrefetchTimer = setTimeout(() => {
    _emailReadPrefetchTimer = null;
    if (document.hidden) return;
    _emailReadPrefetching.add(key);
    fetch(`${API_BASE}/api/email/read/${encodeURIComponent(uid)}?folder=${encodeURIComponent(_emFold)}${_acct()}&mark_seen=false`)
      .catch(() => {})
      .finally(() => _emailReadPrefetching.delete(key));
  }, 2500);
}

export async function _toggleCardPreview(card, em, { step = 'push' } = {}) {
  _normalizeEmailStateFlags(em);
  const accountAtStart = state._libAccountId || '';
  const libraryFolderAtStart = state._libFolder || 'INBOX';
  const folderAtStart = _hasActiveEmailSearchResults()
    ? ((em && em.folder) || libraryFolderAtStart)
    : libraryFolderAtStart;
  const uidAtStart = String(em?.uid || card?.dataset?.uid || '');
  const wasReadAtStart = !!em?.is_read;
  const openGeneration = ++_emailCardOpenSeq;
  const readContext = Object.freeze({
    accountId: String(accountAtStart),
    libraryFolder: String(libraryFolderAtStart),
    folder: String(folderAtStart),
    uid: uidAtStart,
    mailboxGeneration: state._emailMailboxGeneration,
  });
  const readContextKey = _emailReadContextKey(readContext);
  const isCurrentOpen = () => (
    openGeneration === _emailCardOpenSeq &&
    _emailReadContextIsCurrent(readContext) &&
    accountAtStart === (state._libAccountId || '') &&
    libraryFolderAtStart === (state._libFolder || 'INBOX') &&
    uidAtStart === String(card?.dataset?.uid || '') &&
    card.isConnected &&
    card.classList.contains('email-card-expanded')
  );
  const grid = card.closest('.doclib-grid');
  const gridRect = grid?.getBoundingClientRect?.();
  const modal = document.getElementById('email-lib-modal');
  const modalContent = card.closest('.modal-content');
  const modalRect = modalContent?.getBoundingClientRect?.();
  const currentRect = card.getBoundingClientRect();
  const stableOpenHeight = Math.max(
    currentRect.height || 0,
    (modalRect?.height || 0) - 84,
    Math.min(Math.max(260, window.innerHeight * 0.56), gridRect?.height || window.innerHeight)
  );

  if (card.classList.contains('email-card-expanded')) {
    unbindExpandedCardDismiss(card);
    card.classList.remove('email-card-expanded');
    card.classList.remove('doclib-card-expanded');
    card.style.minHeight = '';
    modal?.classList.remove('email-reading');
    modal?.style.removeProperty('--email-reading-modal-min-h');
    const reader = card.querySelector('.email-card-reader');
    if (reader) reader.remove();
    _noteEmailView(step);
    return;
  }

  // Newer open supersedes older optimistic mutation; rollback runs once, stale failure cannot undo newer success.
  const previousMutation = _emailReadMutations.get(readContextKey);
  const readMutation = {
    generation: ++_emailReadMutationSeq,
    rollbackUnread: !wasReadAtStart || !!previousMutation?.rollbackUnread,
  };
  _emailReadMutations.set(readContextKey, readMutation);
  const restoreUnreadState = () => {
    if (_emailReadMutations.get(readContextKey)?.generation !== readMutation.generation) return;
    _emailReadMutations.delete(readContextKey);
    if (readMutation.rollbackUnread) _syncEmailReadState(uidAtStart, false, readContext);
  };
  const commitReadState = () => {
    _emailReadMutations.delete(readContextKey);
    _syncEmailReadState(uidAtStart, true, readContext);
  };

  if (grid) {
    grid.querySelectorAll('.email-card-expanded').forEach(c => {
      unbindExpandedCardDismiss(c);
      c.classList.remove('email-card-expanded');
      c.classList.remove('doclib-card-expanded');
      c.style.minHeight = '';
      const r = c.querySelector('.email-card-reader');
      if (r) r.remove();
    });
  }

  card.classList.add('email-card-expanded');
  card.classList.add('doclib-card-expanded');
  // Card layer takes Escape only while Email is target; else inner layer collapses card.
  unbindExpandedCardDismiss(card);
  {
    const emailModal = document.getElementById('email-lib-modal');
    card._escapeLayerUnregister = registerEscapeLayer(() => _toggleCardPreview(card, em), () => (
      card.isConnected && card.classList.contains('doclib-card-expanded')
      && (!emailModal || isEscapeTarget(emailModal))
    ));
  }
  card.style.minHeight = `${Math.round(stableOpenHeight)}px`;
  requestAnimationFrame(() => {
    try { card.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch (_) {}
  });
  if (!wasReadAtStart) {
    _syncEmailReadState(uidAtStart, true, readContext);
  }
  if (modal && modalRect?.height) {
    modal.style.setProperty('--email-reading-modal-min-h', `${Math.round(modalRect.height)}px`);
  }
  modal?.classList.add('email-reading');
  _noteEmailView(step, uidAtStart);

  const reader = document.createElement('div');
  reader.className = 'email-card-reader email-card-reader-loading';
  reader.style.minHeight = `${Math.max(180, Math.round(stableOpenHeight - 70))}px`;
  reader.innerHTML = _emailReaderSkeletonHtml();
  card.appendChild(reader);
  _markEmailReaderActive(reader);
  const showFailedReader = (message) => {
    try {
      _showEmailReaderLoadError(reader, message, () => {
        try { reader.remove(); } catch (_) {}
        card.classList.remove('email-card-expanded', 'doclib-card-expanded');
        card.style.minHeight = '';
        setTimeout(() => { _toggleCardPreview(card, em); }, 0);
      });
      showToast(_readerErrorText(message));
    } catch (_) {}
  };

  let authoritativeReadSucceeded = false;
  try {
    const accountQueryAtStart = accountAtStart ? `&account_id=${encodeURIComponent(accountAtStart)}` : '';
    let data = await apiJson(`${API_BASE}/api/email/read/${encodeURIComponent(uidAtStart)}?folder=${encodeURIComponent(folderAtStart)}${accountQueryAtStart}&mark_seen=true`);
    if (data.error) {
      restoreUnreadState();
      if (isCurrentOpen()) showFailedReader(`Failed to load email: ${data.error}`);
      return;
    }
    data = _normalizeEmailStateFlags({ ...em, ...data });
    Object.assign(em, data);
    _syncEmailDoneState(uidAtStart, data.is_answered, readContext);
    if (data.mark_seen_failed) {
      // Body authoritative even if \Seen refused; roll unread marker back.
      restoreUnreadState();
    } else {
      authoritativeReadSucceeded = true;
      commitReadState();
    }
    if (!isCurrentOpen()) return;
    _stampReaderContext(reader, { ...em, ...data }, state._libFolder, state._libAccountId);

    const attsHtml = _buildAttsHtmlFor(em.uid, data);

    let dateDisplay = data.date || '';
    try {
      if (data.date) dateDisplay = fmtDateTime(data.date) || dateDisplay;
    } catch (_) {}

    const buildRecipients = (str) => {
      if (!str) return '';
      const addrs = _splitRecipientList(str);
      if (addrs.length === 0) return '';
      return addrs.map(a => {
        const name = _extractName(a);
        return _recipientChipHtml(a, name);
      }).join('');
    };

    const fromChip = _recipientChipHtml(`${data.from_name || ''} <${data.from_address || ''}>`, data.from_name || data.from_address, 'from-chip');

    reader.innerHTML = `
      <div class="email-reader-header">
        <div class="email-reader-meta">
          <div class="email-reader-meta-row email-reader-meta-from">
            <strong>From:</strong>
            <span class="recipient-chips">${fromChip}${_recipientMetaToggleHtml(data)}</span>
          </div>
          ${(data.to || data.cc) ? `<div class="email-reader-meta-details" hidden>
            ${data.to ? `<div class="email-reader-meta-row"><strong>To:</strong><span class="recipient-chips">${buildRecipients(data.to)}</span></div>` : ''}
            ${data.cc ? `<div class="email-reader-meta-row"><strong>Cc:</strong><span class="recipient-chips">${buildRecipients(data.cc)}</span></div>` : ''}
          </div>` : ''}
          <div class="email-reader-actions-inline">
            <button class="memory-toolbar-btn reader-icon-btn" data-act="ai-reply" title="${data.cached_ai_reply ? 'AI Reply (cached draft ready)' : 'AI Reply (suggest a draft)'}">${_aiReplyIcon(data)}<span class="reader-btn-label">AI reply</span></button>
            <button class="memory-toolbar-btn reader-icon-btn" data-act="reply" title="Reply">${icon('reply', { size: 14 })}<span class="reader-btn-label">Reply</span></button>
            ${_hasMultipleRecipients(data) ? `<button class="memory-toolbar-btn reader-icon-btn" data-act="reply-all" title="Reply All">${icon('reply-all', { size: 14 })}<span class="reader-btn-label">Reply all</span></button>` : ''}
            <button class="memory-toolbar-btn reader-icon-btn" data-act="forward" title="Forward">${icon('forward', { size: 14 })}<span class="reader-btn-label">Forward</span></button>
            <div class="email-reader-more-wrap" style="position:relative">
              <button class="memory-toolbar-btn reader-icon-btn" data-act="more" title="More actions" aria-label="More actions">${icon('ellipsis', { size: 14 })}<span class="reader-btn-label">More</span></button>
            </div>
          </div>
        </div>
      </div>
      ${attsHtml}
      <div class="email-reader-body${data.body_html ? ' html-body' : ''}">${_safeRenderEmailBody(data)}</div>
    `;
    _markEmailReaderActive(reader);
    reader.classList.remove('email-card-reader-loading');
    reader.style.minHeight = '';

    _wireEmailAttachmentWrap(reader, folderAtStart);
    _wireEmailInlineImages(reader);
    _loadDeferredAttachmentsIntoReader(reader, em.uid, folderAtStart, data, !!em.has_attachments);
    _maybeAutoTranslateEmail(reader);

    reader.querySelector('[data-act="reply"]')?.addEventListener('click', async (ev) => {
      ev.stopPropagation();
      _snapEmailModalToLeftSidebar(ev.currentTarget.closest('.modal'));
      if (state._onEmailClick) await state._onEmailClick({ email: em, emailData: data, mode: 'reply' });
    });
    reader.querySelector('[data-act="reply-all"]')?.addEventListener('click', async (ev) => {
      ev.stopPropagation();
      _snapEmailModalToLeftSidebar(ev.currentTarget.closest('.modal'));
      if (state._onEmailClick) await state._onEmailClick({ email: em, emailData: data, mode: 'reply-all' });
    });
    reader.querySelector('[data-act="ai-reply"]')?.addEventListener('click', (ev) => _handleAiReplyButton(ev, em, data));
    reader.querySelector('[data-act="forward"]')?.addEventListener('click', async (ev) => {
      ev.stopPropagation();
      if (state._onEmailClick) await state._onEmailClick({ email: em, emailData: data, mode: 'forward' });
    });
    reader.querySelector('[data-act="more"]')?.addEventListener('click', (ev) => {
      ev.stopPropagation();
      _showReaderMoreMenu(em, card, reader, ev.currentTarget, data);
    });
    reader.querySelector('[data-act="summarize"]')?.addEventListener('click', async (ev) => {
      ev.stopPropagation();
      await _summarizeEmail(reader, data, ev.currentTarget);
    });
    _wireMetaToggle(reader);
    _wireReaderActionOverflow(reader);
    _syncCardNavArrows(card);

    {
      let _sx = 0, _sy = 0, _swiping = false, _intent = null;
      let _scrollEl = null;
      let _startScrollLeft = 0;
      const SWIPE_THRESHOLD = 60;
      const VERT_ABORT = 14;
      const findHScroller = (el) => {
        while (el && el !== reader) {
          if (el.scrollWidth - el.clientWidth > 2) return el;
          el = el.parentElement;
        }
        return null;
      };
      reader.addEventListener('touchstart', (ev) => {
        if (ev.touches.length !== 1) { _swiping = false; return; }
        if (ev.target.closest('button, a, .recipient-chip, .email-attachment-chip, .email-reader-more-wrap')) { _swiping = false; return; }
        _sx = ev.touches[0].clientX;
        _sy = ev.touches[0].clientY;
        _scrollEl = findHScroller(ev.target);
        _startScrollLeft = _scrollEl ? _scrollEl.scrollLeft : 0;
        _swiping = true;
        _intent = null;
      }, { passive: true });
      reader.addEventListener('touchmove', (ev) => {
        if (!_swiping) return;
        const dx = ev.touches[0].clientX - _sx;
        const dy = ev.touches[0].clientY - _sy;
        if (!_intent) {
          if (Math.abs(dy) > VERT_ABORT && Math.abs(dy) > Math.abs(dx)) {
            _intent = 'scroll';
            _swiping = false;
            return;
          }
          if (Math.abs(dx) > 12) _intent = 'swipe';
        }
      }, { passive: true });
      reader.addEventListener('touchend', (ev) => {
        if (!_swiping) return;
        _swiping = false;
        const t = (ev.changedTouches && ev.changedTouches[0]) || null;
        if (!t || _intent !== 'swipe') return;
        const dx = t.clientX - _sx;
        const dy = t.clientY - _sy;
        if (Math.abs(dx) < SWIPE_THRESHOLD || Math.abs(dy) > Math.abs(dx)) return;
        if (_scrollEl) {
          const max = _scrollEl.scrollWidth - _scrollEl.clientWidth;
          const atLeftEdge = _scrollEl.scrollLeft <= 2;
          const atRightEdge = _scrollEl.scrollLeft >= max - 2;
          if (dx < 0 && !atRightEdge) return;
          if (dx > 0 && !atLeftEdge) return;
          if (_scrollEl.scrollLeft !== _startScrollLeft) return;
        }
        const dir = dx < 0 ? 1 : -1;
        const navBtn = card.querySelector(`.email-card-nav-btn[data-nav-dir="${dir}"]`);
        if (navBtn && !navBtn.disabled) navBtn.click();
      }, { passive: true });
    }

    if (data.cached_summary) {
      const sumBtn = reader.querySelector('[data-act="summarize"]');
      _showCachedSummary(reader, data.cached_summary, sumBtn);
    }

    _wireRecipientChips(reader);
    reader.addEventListener('click', (ev) => { ev.stopPropagation(); });
  } catch (e) {
    if (!authoritativeReadSucceeded) restoreUnreadState();
    if (isCurrentOpen()) {
      showFailedReader(e?.message ? `Failed to load email: ${e.message}` : 'Failed to load email');
    }
  }
}

const _SUMMARY_COLLAPSED_KEY = 'outis.email.summaryCollapsed';

export function _summaryCollapsedPref() {
  return Storage.getBool(_SUMMARY_COLLAPSED_KEY);
}
export function _setSummaryCollapsedPref(v) {
  Storage.setBool(_SUMMARY_COLLAPSED_KEY, v);
}

function _showCachedSummary(reader, summary, btn) {
  const body = reader.querySelector('.email-reader-body');
  if (!body) return;
  if (body.querySelector('.email-summary-panel')) return;
  const panel = document.createElement('div');
  panel.className = 'email-summary-panel';
  if (_summaryCollapsedPref()) panel.classList.add('collapsed');
  panel.innerHTML =
    '<div class="email-summary-header email-summary-toggle" role="button" tabindex="0">'
    +   icon('sparkles', { size: 11 })
    +   '<span>Summary</span>'
    +   icon('chevron-down', { size: 10, cls: 'email-summary-chevron', attrs: 'style="margin-left:auto;transition:transform .15s ease;"' })
    + '</div>'
    + '<div class="email-summary-content"></div>';
  panel.querySelector('.email-summary-content').textContent = summary;
  body.insertBefore(panel, body.firstChild);
  const toggle = panel.querySelector('.email-summary-toggle');
  const _flip = () => {
    panel.classList.toggle('collapsed');
    _setSummaryCollapsedPref(panel.classList.contains('collapsed'));
  };
  if (toggle) {
    toggle.addEventListener('click', (ev) => { ev.stopPropagation(); _flip(); });
    toggle.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); _flip(); }
    });
  }
  if (btn) {
    btn.classList.add('active');
    const label = btn.querySelector('.btn-label');
    if (label) label.textContent = 'Summary';
  }
}

export async function _translateEmail(reader, language, opts = {}) {
  const body = reader?.querySelector?.('.email-reader-body');
  if (!body) return;
  const existing = body.querySelector('.email-translation-panel');
  if (existing) {
    if (opts.auto && !opts.force) return;
    existing.remove();
  }
  const targetLanguage = language || 'English';
  const sourceText = _emailBodyTextForTranslate(reader);
  if (!sourceText) {
    try { uiModule?.showError?.('No email body to translate'); } catch {}
    return;
  }

  body.querySelectorAll('.email-translation-panel').forEach(p => p.remove());
  const panel = document.createElement('div');
  panel.className = 'email-summary-panel email-translation-panel';
  panel.innerHTML =
    '<div class="email-summary-header email-summary-toggle" role="button" tabindex="0">'
    +   icon('languages', { size: 11, cls: 'email-translation-icon' })
    +   `<span>Translation · ${_esc(targetLanguage)}</span>`
    +   icon('chevron-down', { size: 10, cls: 'email-summary-chevron', attrs: 'style="margin-left:auto;transition:transform .15s ease;"' })
    + '</div>'
    + '<div class="email-summary-content email-translation-loading"><span class="email-translation-busy"><span class="email-translation-spinner"></span><span class="email-translation-loading-text">Translating...</span></span></div>';
  body.insertBefore(panel, body.firstChild);
  const translationToggle = panel.querySelector('.email-summary-toggle');
  if (translationToggle) {
    const flip = () => panel.classList.toggle('collapsed');
    translationToggle.addEventListener('click', (ev) => { ev.stopPropagation(); flip(); });
    translationToggle.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); flip(); }
    });
  }

  const content = panel.querySelector('.email-summary-content');
  const sp = spinnerModule.createWhirlpool(18);
  content.querySelector('.email-translation-spinner')?.appendChild(sp.element);
  try {
    const res = await fetch(`${API_BASE}/api/email/translate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        body: sourceText,
        subject: reader.dataset.emailSubject || '',
        from: reader.dataset.emailFrom || '',
        target_language: targetLanguage,
        auto: !!opts.auto,
      }),
    });
    const result = await res.json().catch(() => ({}));
    sp.destroy();
    content.innerHTML = '';
    if (res.ok && result.success && result.same_language) {
      panel.remove();
    } else if (res.ok && result.success && result.translation) {
      content.textContent = String(result.translation || '')
        .replace(/^\s*<<<TRANSLATION>>>\s*/i, '')
        .replace(/\s*<<<END>>>\s*$/i, '')
        .trim();
    } else {
      panel.remove();
      try { uiModule?.showError?.(result.error || 'Failed to translate'); } catch {}
    }
  } catch (_) {
    sp.destroy();
    panel.remove();
    try { uiModule?.showError?.('Failed to translate'); } catch {}
  }
}

export async function _maybeAutoTranslateEmail(reader) {
  if (reader) reader.dataset.autoTranslateChecked = '1';
}

export function _fitEmailDropdown(dropdown, rect, align = 'end') {
  requestAnimationFrame(() => {
    const sheet = document.querySelector('#email-lib-modal:not(.hidden) .modal-content');
    const sheetBottom = sheet ? sheet.getBoundingClientRect().bottom : 0;
    placeNear(rect, dropdown, { align, capHeight: true, floor: sheetBottom > rect.bottom ? sheetBottom : undefined });
  });
}

function _fitReaderActions(meta) {
  const row = meta?.querySelector(':scope > .email-reader-actions-inline');
  if (!row) return;
  const candidates = row.querySelectorAll(':scope > .reader-icon-btn:not([data-act="more"]), :scope > :not(.email-reader-more-wrap) > .reader-icon-btn');
  candidates.forEach(button => button.classList.remove('reader-action-overflowed'));
  row.classList.remove('email-reader-actions-compact');
  const buttonsWidth = Array.from(row.children).reduce((sum, child) => sum + child.getBoundingClientRect().width, 0)
    + Math.max(0, row.children.length - 1) * 4;
  const compact = buttonsWidth > Math.max(190, meta.clientWidth - 150);
  row.classList.toggle('email-reader-actions-compact', compact);
  if (compact) {
    row.querySelectorAll('[data-act="reply-all"], [data-act="forward"]')
      .forEach(button => button.classList.add('reader-action-overflowed'));
  }
}

const _readerActionFitObserver = typeof ResizeObserver === 'function'
  ? new ResizeObserver(entries => {
      for (const entry of entries) _fitReaderActions(entry.target);
    })
  : null;

export function _wireReaderActionOverflow(reader) {
  const meta = reader?.querySelector('.email-reader-meta');
  if (!meta) return;
  requestAnimationFrame(() => _fitReaderActions(meta));
  _readerActionFitObserver?.observe(meta);
}

