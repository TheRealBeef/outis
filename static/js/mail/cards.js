import { emptyState, makeActivatable } from '../ui/widgets/panelStates.js';
import { showToast } from '../ui/widgets/ui.js?v=20261027b9';
import { folderDisplayName } from './inbox.js?v=20261027b9';
import { _esc, _formatRecipients, _senderColor } from './utils.js';
import { state } from './state.js';
import { _showCardMenu, mailSelect } from './menus.js';
import { _openEmailAsTab } from './reader.js';
import { fmtDateTime, dayBucket } from '../ui/widgets/fmtTime.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';
import { detailText, apiJson } from '../ui/boot/http.js';
import { clamp } from '../ui/widgets/placement.js';
import { openWindow } from '../ui/window/registry.js';
import { isPhoneTouch } from '../ui/widgets/selectMode.js';
import { _focusEmailOnOpen, _noteEmailView } from './index.js';
import {
  _LIB_INITIAL_PAGE_SIZE,
  _exitEmailReaderModeForList,
  _libCacheWriteBack,
  _libLoadSeq,
  _normalizeEmailStateFlags,
} from './list.js';
import {
  _openCalendarEventFromEmail,
  _openDraftInComposer,
  _syncEmailReadState,
  _toggleCardPreview,
} from './cardReader.js';
import {
  _applyTagFilterFromPill,
  _hasActiveEmailSearchResults,
  _libSearchHadResults,
  _libSearchInFlight,
  _syncSearchOptionsMenu,
} from './search.js';
import { _openEmailAccountWizard, _openSettingsTab } from './accounts.js';
import { _acct } from './actions.js';

const API_BASE = window.location.origin;

function _emailTagPillHtml(tag, em) {
  const normalized = String(tag || '').trim().toLowerCase().replace(/_/g, '-');
  if (!normalized) return '';
  const eventUid = normalized === 'calendar' && Array.isArray(em?.calendar_event_uids)
    ? String(em.calendar_event_uids[0] || '').trim()
    : '';
  if (normalized === 'calendar') {
    if (!eventUid) return '';
    return `<button type="button" class="email-tag email-tag-${_esc(normalized)} email-tag-clickable" data-calendar-event-uid="${_esc(eventUid)}" title="Open the calendar item">${_esc(normalized)}</button>`;
  }
  return `<button type="button" class="email-tag email-tag-${_esc(normalized)} email-tag-clickable" data-email-filter-tag="${_esc(normalized)}" title="Show ${_esc(normalized)} emails">${_esc(normalized)}</button>`;
}

function _emailTagGroupHtml(tags, em) {
  const visible = (Array.isArray(tags) ? tags : [])
    .map(t => _emailTagPillHtml(t, em))
    .filter(Boolean);
  if (!visible.length) return '';
  // Lone tag shown; never "+1" overflow.
  if (visible.length === 1) return visible[0];
  if (visible.length === 2) return visible.join('');
  const extra = visible.slice(1).map(html => `<span class="email-tag-extra">${html}</span>`).join('');
  const additionalCount = visible.length - 1;
  const mini = `<button type="button" class="email-tags-more email-tags-more-single" data-email-tags-more aria-expanded="false" title="Show all tags"><span>+${additionalCount}</span></button>`;
  return `${visible[0]}${extra}<button type="button" class="email-tags-more" data-email-tags-more aria-expanded="false" title="Show all tags"><span data-email-tags-count-normal>+${additionalCount}</span><span data-email-tags-count-mini>+${additionalCount}</span>${icon('chevron-down', { size: 9 })}</button>${mini}`;
}

export function _emailCountText(n) {
  return `${n} email${Number(n) === 1 ? '' : 's'}`;
}

function _fitEmailCardTags(titleRow) {
  const tagWrap = titleRow?.querySelector('.email-card-tags');
  const title = titleRow?.querySelector('.memory-item-title');
  const status = titleRow?.querySelector('.email-card-status');
  if (!tagWrap || !title || !status) return;
  tagWrap.classList.remove('email-tags-mini');
  tagWrap.style.setProperty('--email-status-width', `${status.offsetWidth}px`);
  const minimumTitleWidth = clamp(titleRow.clientWidth * 0.45, 96, 160);
  const availableForTags = Math.max(0, titleRow.clientWidth - status.offsetWidth - minimumTitleWidth - 12);
  const hasOverflowControl = !!tagWrap.querySelector('[data-email-tags-more]');
  tagWrap.classList.remove('email-tags-clip');
  const tooWide = tagWrap.scrollWidth > availableForTags;
  tagWrap.classList.toggle('email-tags-mini', hasOverflowControl && tooWide);
  // Two tags (no "+n" control): keep the first only when they don't fit
  tagWrap.classList.toggle('email-tags-clip', !hasOverflowControl && tooWide);
}

const _emailTagFitObserver = typeof ResizeObserver === 'function'
  ? new ResizeObserver(entries => {
      for (const entry of entries) _fitEmailCardTags(entry.target);
    })
  : null;

const _DONE_RESPONSE_TAGS = new Set(['urgent', 'reply-soon', 'action-needed']);

function _visibleEmailTagsForRender(em) {
  const tags = Array.isArray(em?.tags) ? em.tags : [];
  if (!em?.is_answered) return tags;
  return tags.filter(t => !_DONE_RESPONSE_TAGS.has(String(t || '').trim().toLowerCase().replace(/_/g, '-')));
}

export function _clearDoneResponseTagsLocal(em) {
  if (!em || !Array.isArray(em.tags)) return;
  em.tags = em.tags.filter(t => !_DONE_RESPONSE_TAGS.has(String(t || '').trim().toLowerCase().replace(/_/g, '-')));
}

export function _loadedEmailsHaveVisibleTags() {
  return (state._libEmails || []).some(em =>
    _visibleEmailTagsForRender(em).length > 0 || !!em?.is_spam_verdict
  );
}

export async function _openTasksForEmailTags() {
  try {
    const mod = await import('../automations/index.js?v=20261027b9');
    const openAutomations = mod.openAutomations || mod.default?.openAutomations;
    if (typeof openAutomations === 'function') {
      openAutomations(null, { filter: 'Email', focusAction: 'email_assistant' });
      return;
    }
  } catch (_) {}
  openWindow('automations');
}

export function _notifyNoLoadedEmailTags() {
  const count = (state._libEmails || []).length;
  const msg = count
    ? `No tags found in the ${count} loaded emails.`
    : 'No email tags loaded yet.';
  showToast(`${msg} Turn on email tagging in Automations.`, {
    duration: 6500,
    action: 'Open Automations',
    onAction: _openTasksForEmailTags,
  });
}

export function _renderEmailLoading(grid) {
  if (!grid) return null;
  grid.innerHTML = '';
  const wrap = document.createElement('div');
  wrap.className = 'email-list-skeleton';
  wrap.setAttribute('aria-label', 'Loading emails');
  wrap.innerHTML = Array.from({ length: 8 }, (_, idx) => `
    <div class="email-skeleton-row${idx % 3 === 2 ? ' compact' : ''}">
      <span class="email-skeleton-dot"></span>
      <div class="email-skeleton-lines">
        <span class="email-skeleton-line title"></span>
        <span class="email-skeleton-line meta"></span>
      </div>
      <span class="email-skeleton-line date"></span>
    </div>
  `).join('');
  grid.appendChild(wrap);
  return null;
}

export function _emailReaderSkeletonHtml() {
  return `
    <div class="email-reader-skeleton" aria-label="Loading email">
      <div class="email-reader-skeleton-header">
        <span class="email-skeleton-line chip"></span>
        <span class="email-skeleton-line chip short"></span>
        <span class="email-skeleton-line action"></span>
        <span class="email-skeleton-line action"></span>
        <span class="email-skeleton-line action"></span>
      </div>
      <div class="email-reader-skeleton-atts">
        <span class="email-skeleton-line attachment"></span>
        <span class="email-skeleton-line attachment short"></span>
      </div>
      <div class="email-reader-skeleton-body">
        <span class="email-skeleton-line body wide"></span>
        <span class="email-skeleton-line body"></span>
        <span class="email-skeleton-line body medium"></span>
        <span class="email-skeleton-line body gap"></span>
        <span class="email-skeleton-line body wide"></span>
        <span class="email-skeleton-line body medium"></span>
        <span class="email-skeleton-line body"></span>
        <span class="email-skeleton-line body wide"></span>
        <span class="email-skeleton-line body medium"></span>
        <span class="email-skeleton-line body gap"></span>
        <span class="email-skeleton-line body"></span>
        <span class="email-skeleton-line body wide"></span>
        <span class="email-skeleton-line body short"></span>
      </div>
    </div>
  `;
}

function _appendEmailSearchProgressRow(grid) {
  if (!grid || !_libSearchInFlight || grid.querySelector('.email-search-progress-row')) return;
  const row = document.createElement('div');
  row.className = 'email-search-progress-row';
  row.innerHTML = `
    <span class="email-search-progress-dot"></span>
    <span>Searching more mail...</span>
  `;
  grid.appendChild(row);
}

export function _createEmailDateHeader(label, timelineBreak = false) {
  const el = document.createElement('div');
  el.className = 'date-section-header email-date-section-header' + (timelineBreak ? ' email-date-gap-break' : '');
  el.textContent = label;
  return el;
}

function _emailTimelineGapThreshold(items) {
  const dates = items.map(em => new Date(em?.date).getTime()).filter(Number.isFinite);
  const gaps = [];
  for (let i = 1; i < dates.length; i++) {
    const gap = Math.abs(dates[i - 1] - dates[i]) / 86400000;
    if (gap > 0) gaps.push(gap);
  }
  if (!gaps.length) return 90;
  gaps.sort((a, b) => a - b);
  const middle = Math.floor(gaps.length / 2);
  const median = gaps.length % 2 ? gaps[middle] : (gaps[middle - 1] + gaps[middle]) / 2;
  return Math.max(90, median * 2.5);
}

function _dateGroupEmailsWithPinned(items, mode = 'recent') {
  const ordered = [];
  let groupLabel = null;
  let groupItems = [];
  const priority = (em) => {
    if (mode === 'unread') return Number(!em?.is_read);
    return Number(!!em?.is_flagged);
  };
  const flushGroup = () => {
    if (!groupItems.length) return;
    ordered.push(...groupItems.map((em, idx) => ({ em, idx }))
      .sort((a, b) => priority(b.em) - priority(a.em) || a.idx - b.idx)
      .map(item => item.em));
    groupItems = [];
  };
  for (const em of items) {
    const label = dayBucket(em?.date);
    if (label !== groupLabel) {
      flushGroup();
      groupLabel = label;
    }
    groupItems.push(em);
  }
  flushGroup();
  return ordered;
}

let _libPageTail = { label: null, time: null };
let _libMoreSeq = 0;
let _libMoreObserver = null;

export function _keepLoadedTail(fresh, prev) {
  if (!prev.length || prev.length <= fresh.length || !fresh.length) return fresh;
  const freshUids = new Set(fresh.map(e => String(e?.uid)));
  const lastIdx = prev.findIndex(e => String(e?.uid) === String(fresh[fresh.length - 1]?.uid));
  if (lastIdx < 0) return fresh;
  return fresh.concat(prev.slice(lastIdx + 1).filter(e => !freshUids.has(String(e?.uid))));
}

function _libCanLoadMore() {
  return state._libFolder !== '__scheduled__'
    && !String(state._libSearch || '').trim()
    && !(state._libSearchPills || []).length
    && !(state._libSearchDraft || '').length
    && (state._libEmails || []).length < (state._libTotal || 0);
}

function _syncLoadMoreRow(grid) {
  grid.querySelector('.email-lib-more-row')?.remove();
  if (!_libCanLoadMore()) return;
  const row = document.createElement('div');
  row.className = 'email-search-progress-row email-lib-more-row';
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'memory-toolbar-btn';
  btn.textContent = `Load more (${state._libEmails.length} of ${state._libTotal})`;
  btn.addEventListener('click', () => _loadMoreEmails());
  row.appendChild(btn);
  grid.appendChild(row);
  if (typeof IntersectionObserver === 'function') {
    if (!_libMoreObserver) {
      _libMoreObserver = new IntersectionObserver((entries) => {
        if (entries.some(en => en.isIntersecting)) _loadMoreEmails();
      }, { rootMargin: '0px 0px 600px 0px' });
    }
    _libMoreObserver.disconnect();
    _libMoreObserver.observe(row);
  }
}

export async function _loadMoreEmails() {
  const grid = document.getElementById('email-lib-grid');
  if (!grid || state._libLoading || _libMoreSeq || !_libCanLoadMore()) return;
  if (grid.querySelector('.doclib-card-expanded, .email-card-expanded')) return;
  const loadSeq = _libLoadSeq;
  const seq = ++_libMoreSeq;
  const offset = state._libEmails.length;
  const btn = grid.querySelector('.email-lib-more-row button');
  if (btn) { btn.disabled = true; btn.textContent = 'Loading...'; }
  const url = new URL(`${API_BASE}/api/email/list`);
  url.searchParams.set('folder', state._libFolder || 'INBOX');
  if (state._libAccountId) url.searchParams.set('account_id', state._libAccountId);
  url.searchParams.set('limit', String(_LIB_INITIAL_PAGE_SIZE));
  url.searchParams.set('offset', String(offset));
  url.searchParams.set('filter', state._libFilter || 'all');
  if (state._libHasAttachments) url.searchParams.set('has_attachments', '1');
  if (state._libDateFrom) url.searchParams.set('date_from', state._libDateFrom);
  if (state._libDateTo) url.searchParams.set('date_to', state._libDateTo);
  try {
    const res = await fetch(url.toString(), { credentials: 'same-origin' });
    const data = await res.json();
    if (loadSeq !== _libLoadSeq || seq !== _libMoreSeq || offset !== state._libEmails.length) return;
    if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
    const have = new Set(state._libEmails.map(e => String(e?.uid)));
    const page = (data.emails || []).filter(e => !have.has(String(e?.uid)));
    if (Number.isFinite(Number(data.total))) state._libTotal = Number(data.total) || state._libTotal;
    if (!page.length) state._libTotal = state._libEmails.length;
    state._libEmails = state._libEmails.concat(page);
    _appendEmailPage(grid, page);
  } catch (e) {
    console.warn('email page load failed', e);
    if (btn && btn.isConnected) { btn.disabled = false; btn.textContent = 'Load more (retry)'; }
    return;
  } finally {
    if (seq === _libMoreSeq) _libMoreSeq = 0;
  }
}

function _appendEmailPage(grid, page) {
  grid.querySelector('.email-lib-more-row')?.remove();
  const progress = grid.querySelector('.email-search-progress-row');
  const frag = document.createDocumentFragment();
  const gapThreshold = _emailTimelineGapThreshold(state._libEmails);
  let { label: lastDateLabel, time: previousEmailTime } = _libPageTail;
  for (const em of _dateGroupEmailsWithPinned([...page], state._libSort)) {
    const dateLabel = dayBucket(em?.date);
    const emailTime = new Date(em?.date).getTime();
    if (dateLabel !== lastDateLabel) {
      const gapDays = Number.isFinite(previousEmailTime) && Number.isFinite(emailTime)
        ? Math.abs(previousEmailTime - emailTime) / 86400000
        : 0;
      frag.appendChild(_createEmailDateHeader(dateLabel, gapDays > 90 && gapDays > gapThreshold));
      lastDateLabel = dateLabel;
    }
    frag.appendChild(_createCard(em));
    if (Number.isFinite(emailTime)) previousEmailTime = emailTime;
  }
  _libPageTail = { label: lastDateLabel, time: previousEmailTime };
  if (progress) grid.insertBefore(frag, progress);
  else grid.appendChild(frag);
  const stats = document.getElementById('email-lib-stats');
  if (stats) stats.textContent = _emailCountText(state._libTotal);
  _syncLoadMoreRow(grid);
}

export function _renderGrid() {
  const grid = document.getElementById('email-lib-grid');
  if (!grid) return;
  const modal = document.getElementById('email-lib-modal');
  // Background refresh must keep open reader; explicit changes reset first.
  if (grid.querySelector('.doclib-card-expanded, .email-card-expanded')) return;
  if (modal?.classList.contains('email-reading')) {
    modal.classList.remove('email-reading');
    modal.style.removeProperty('--email-reading-modal-min-h');
  }
  grid.innerHTML = '';

  let filtered = state._libEmails;
  try { console.log('[email-search] _renderGrid: state._libEmails.length=', (state._libEmails || []).length, 'pills=', (state._libSearchPills || []).length, 'draft=', JSON.stringify(state._libSearchDraft || ''), 'libSearch=', JSON.stringify(state._libSearch || '')); } catch {}
  _syncSearchOptionsMenu();

  filtered = _dateGroupEmailsWithPinned([...filtered], state._libSort);
  if (filtered.length) document.getElementById('email-lib-modal')?.classList.remove('email-no-account');

  if (filtered.length === 0) {
    if (_libSearchInFlight) {
      _renderEmailLoading(grid);
      return;
    }
    const _isTrulyEmpty = (
      state._libEmails.length === 0
      && (!state._libFilter || state._libFilter === 'all')
      && !(state._libSearch || '').trim()
    );
    const _activeAccount = (state._libAccounts || []).find(a => a && a.id === state._libAccountId) || null;
    const _noAccount = _isTrulyEmpty && !(state._libAccounts || []).length && state._libCanSend !== true;
    const _libModal = document.getElementById('email-lib-modal');
    const _toolbarFocus = !!_libModal?.querySelector('.memory-toolbar')?.contains(document.activeElement);
    _libModal?.classList.toggle('email-no-account', _noAccount);
    // Hidden toolbar drops focus to body; keep it in window so Escape closes it.
    if (_noAccount && _toolbarFocus) _focusEmailOnOpen(_libModal);
    if (_noAccount) {
      grid.replaceChildren(emptyState({
        icon: 'mail', text: 'No mail account yet.',
        action: { label: 'Add account', onClick: () => _openEmailAccountWizard() },
        className: 'email-empty-state',
      }));
    } else if (_isTrulyEmpty && _activeAccount && !_activeAccount.imap_host) {
      grid.replaceChildren(emptyState({
        icon: 'mail', text: 'Send-only account: there is no inbox to show. New sends mail from it.',
        action: { label: 'Mail accounts', onClick: () => _openSettingsTab('email') },
        className: 'email-empty-state',
      }));
    } else if (_isTrulyEmpty) {
      grid.replaceChildren(emptyState({
        icon: 'mail', text: 'No emails. Mail accounts are on Settings › Email.',
        action: { label: 'Mail accounts', onClick: () => _openSettingsTab('email') },
        className: 'email-empty-state',
      }));
    } else {
      grid.replaceChildren(emptyState({ icon: 'mail', text: 'No emails' }));
    }
    return;
  }

  if (state._libJustOpened) {
    grid.classList.add('email-lib-just-opened');
    state._libJustOpened = false;
    setTimeout(() => grid.classList.remove('email-lib-just-opened'), 900);
  }
  let lastDateLabel = null;
  const timelineGapThreshold = _emailTimelineGapThreshold(filtered);
  let previousEmailTime = null;
  for (const em of filtered) {
    const dateLabel = dayBucket(em?.date);
    if (dateLabel !== lastDateLabel) {
      const emailTime = new Date(em?.date).getTime();
      const gapDays = Number.isFinite(previousEmailTime) && Number.isFinite(emailTime)
        ? Math.abs(previousEmailTime - emailTime) / 86400000
        : 0;
      const timelineBreak = gapDays > 90 && gapDays > timelineGapThreshold;
      grid.appendChild(_createEmailDateHeader(dateLabel, timelineBreak));
      lastDateLabel = dateLabel;
    }
    grid.appendChild(_createCard(em));
    const emailTime = new Date(em?.date).getTime();
    if (Number.isFinite(emailTime)) previousEmailTime = emailTime;
  }
  _libPageTail = { label: lastDateLabel, time: previousEmailTime };
  _appendEmailSearchProgressRow(grid);
  _syncLoadMoreRow(grid);

  if (state._libPendingExpandUid) {
    const target = filtered.find(e => String(e.uid) === String(state._libPendingExpandUid));
    const wantUid = state._libPendingExpandUid;
    if (target) {
      const cards = grid.querySelectorAll('.doclib-card');
      const targetCard = Array.from(cards).find(c => c.dataset.uid === String(wantUid));
      if (targetCard) {
        state._libPendingExpandUid = null;
        requestAnimationFrame(() => _toggleCardPreview(targetCard, target, { step: 'replace' }));
      }
    }
  }
}

function _createCard(em) {
  _normalizeEmailStateFlags(em);
  const card = document.createElement('div');
  let cls = 'doclib-card memory-item';
  if (em.is_answered) cls += ' email-card-answered';
  else if (!em.is_read) cls += ' email-card-unread';
  card.className = cls;
  card.dataset.uid = String(em.uid);
  card.dataset.emailAccount = String(em.account_id || state._libAccountId || '');
  const cardFolder = _hasActiveEmailSearchResults()
    ? (em.folder || state._libFolder || 'INBOX')
    : (state._libFolder || em.folder || 'INBOX');
  card.dataset.emailFolder = String(cardFolder);
  if (mailSelect.isActive() && state._selectedUids.has(em.uid)) card.classList.add('selected');

  if (mailSelect.isActive()) {
    const cb = document.createElement('input');
    cb.type = 'checkbox';
    cb.className = 'memory-select-cb';
    cb.checked = state._selectedUids.has(em.uid);
    cb.addEventListener('click', e => e.stopPropagation());
    cb.addEventListener('change', () => {
      card.classList.toggle('selected', mailSelect.toggleId(em.uid, cb.checked));
    });
    card.appendChild(cb);
  }

  const isSentFolderEarly = /sent/i.test(cardFolder);
  let senderName;
  let senderAddress;
  if (isSentFolderEarly) {
    senderName = _formatRecipients(em.to) || em.to || '(no recipient)';
    const _firstTo = String(em.to || '').split(',')[0] || '';
    const _m = _firstTo.match(/<([^>]+)>/);
    senderAddress = (_m ? _m[1] : _firstTo).trim();
  } else {
    senderName = em.from_name || em.from_address;
    senderAddress = em.from_address || '';
  }
  const color = _senderColor(senderName);

  let dateStr = '';
  if (em.date) {
    try {
      dateStr = fmtDateTime(em.date);
    } catch (_) {}
  }

  const content = document.createElement('div');
  content.style.cssText = 'flex:1;min-width:0;';

  const titleRow = document.createElement('div');
  titleRow.className = 'email-card-titlerow';
  titleRow.style.cssText = 'display:flex;align-items:center;gap:6px;';

  const backBtn = document.createElement('button');
  backBtn.type = 'button';
  backBtn.className = 'email-card-nav-btn email-card-back-btn';
  backBtn.title = 'Back to list (Esc)';
  backBtn.setAttribute('aria-label', 'Back to list');
  const backFolder = folderDisplayName(state._libFolder || 'INBOX');
  const backLabel = _hasActiveEmailSearchResults() ? 'Results' : (backFolder === 'INBOX' ? 'Inbox' : backFolder);
  backBtn.innerHTML = `${icon('arrow-left')}<span class="email-card-back-label">${_esc(backLabel)}</span>`;
  backBtn.addEventListener('click', (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    _exitEmailReaderModeForList();
    _noteEmailView('push');
    card.focus?.({ preventScroll: true });
  });
  titleRow.appendChild(backBtn);

  const titleEl = document.createElement('span');
  titleEl.className = 'memory-item-title';
  titleEl.textContent = em.subject || '(no subject)';
  if (em.cached_summary) {
    titleEl.title = em.cached_summary;
    titleEl.classList.add('email-card-has-summary');
  }
  titleRow.appendChild(titleEl);
  const cardChevron = document.createElement('span');
  cardChevron.className = 'doclib-card-chevron';
  cardChevron.setAttribute('aria-hidden', 'true');
  cardChevron.innerHTML = icon('chevron-down', { size: 12 });

  const isSentFolder = /sent/i.test(cardFolder);
  const statusCluster = document.createElement('span');
  statusCluster.className = 'email-card-status';
  statusCluster.setAttribute('aria-label', 'Email status');

  if (em.has_attachments) {
    const att = document.createElement('span');
    att.className = 'email-card-attachment';
    att.title = 'Has attachments';
    att.style.cssText = 'opacity:0.6;flex-shrink:0;display:inline-flex;';
    att.innerHTML = icon('paperclip', { size: 11 });
    statusCluster.appendChild(att);
  }

  const tags = state._libShowTags ? _visibleEmailTagsForRender(em) : [];
  if (state._libShowTags && (tags.length || em.is_spam_verdict)) {
    const tagWrap = document.createElement('span');
    tagWrap.className = 'email-tags email-card-tags' + (tags.length > 2 ? ' email-tags-collapsed' : '');
    tagWrap.innerHTML = _emailTagGroupHtml(tags, em);
    if (em.is_spam_verdict) {
      tagWrap.insertAdjacentHTML('beforeend', '<span class="email-tag email-tag-spam">spam</span>');
    }
    let moreBtn = tagWrap.querySelector('[data-email-tags-more]');
    if (moreBtn) {
      const tintSource = tagWrap.querySelector('.email-tag');
      requestAnimationFrame(() => {
        if (tintSource?.isConnected) moreBtn.style.setProperty('--email-tags-more-color', getComputedStyle(tintSource).color);
      });
    }
    tagWrap.addEventListener('click', (ev) => {
      if (mailSelect.isActive()) return;
      const calBtn = ev.target.closest('[data-calendar-event-uid]');
      const tagBtn = ev.target.closest('[data-email-filter-tag]');
      const moreBtn = ev.target.closest('[data-email-tags-more]');
      if (!calBtn && !tagBtn && !moreBtn) return;
      ev.preventDefault();
      ev.stopPropagation();
      if (moreBtn) {
        const expanded = tagWrap.classList.toggle('email-tags-expanded');
        moreBtn.setAttribute('aria-expanded', expanded ? 'true' : 'false');
        const pills = tagWrap.querySelectorAll(':scope > .email-tag, :scope > .email-tag-extra');
        if (expanded) {
          tagWrap.style.flexWrap = 'wrap';
          pills.forEach(pill => { pill.style.display = 'inline-flex'; });
          moreBtn.style.display = 'inline-flex';
        } else {
          tagWrap.style.flexWrap = '';
          pills.forEach(pill => { pill.style.display = ''; });
          moreBtn.style.display = '';
          requestAnimationFrame(() => _fitEmailCardTags(titleRow));
        }
      } else if (calBtn) _openCalendarEventFromEmail(calBtn.dataset.calendarEventUid);
      else _applyTagFilterFromPill(tagBtn.dataset.emailFilterTag);
    });
    titleRow.appendChild(tagWrap);
  }

  if (!isSentFolder) {
    const doneCheck = document.createElement('span');
    doneCheck.className = 'email-card-done' + (em.is_answered ? ' active' : '');
    doneCheck.title = em.is_answered ? 'Mark not done' : 'Mark done';
    doneCheck.innerHTML = icon('check', { size: 13 });
    const _toggleDone = async (e) => {
      if (e) e.stopPropagation();
      const wasActive = doneCheck.classList.contains('active');
      const newState = !wasActive;
      em.is_answered = newState;
      doneCheck.classList.toggle('active', newState);
      doneCheck.title = newState ? 'Mark not done' : 'Mark done';
      doneCheck.classList.remove('just-checked', 'just-unchecked');
      void doneCheck.offsetWidth;
      doneCheck.classList.add(newState ? 'just-checked' : 'just-unchecked');
      setTimeout(() => doneCheck.classList.remove('just-checked', 'just-unchecked'), 500);
      if (newState) {
        _clearDoneResponseTagsLocal(em);
        titleRow.querySelectorAll('.email-tag-urgent, .email-tag-reply-soon, .email-tag-action-needed').forEach(n => n.remove());
        _syncEmailReadState(em.uid, true);
      }
      try {
        if (newState) {
          await fetch(`${API_BASE}/api/email/mark-answered/${em.uid}?folder=${encodeURIComponent(cardFolder)}${_acct()}`, { method: 'POST' });
          await fetch(`${API_BASE}/api/email/mark-read/${em.uid}?folder=${encodeURIComponent(cardFolder)}${_acct()}`, { method: 'POST' });
        } else {
          await fetch(`${API_BASE}/api/email/clear-answered/${em.uid}?folder=${encodeURIComponent(cardFolder)}${_acct()}`, { method: 'POST' });
        }
      } catch (err) { console.error(err); }
    };
    doneCheck.addEventListener('click', _toggleDone);
    statusCluster.appendChild(doneCheck);
  }

  const favoriteToggle = document.createElement('button');
  favoriteToggle.type = 'button';
  favoriteToggle.className = 'email-card-favorite' + (em.is_flagged ? ' active' : '');
  favoriteToggle.title = em.is_flagged ? 'Unfavourite' : 'Favourite';
  favoriteToggle.setAttribute('aria-label', favoriteToggle.title);
  favoriteToggle.setAttribute('aria-pressed', em.is_flagged ? 'true' : 'false');
  favoriteToggle.innerHTML = icon(CONCEPT.favourite, { size: 13, fill: !!em.is_flagged });
  favoriteToggle.addEventListener('click', async (e) => {
    e.preventDefault();
    e.stopPropagation();
    const next = !em.is_flagged;
    const favoritesView = state._libFilter === 'favorites';
    const previousIndex = state._libEmails.findIndex(item => item === em);
    em.is_flagged = next;
    if (favoritesView && !next) {
      state._libEmails = state._libEmails.filter(item => item !== em);
    }
    _renderGrid();
    try {
      const data = await apiJson(`${API_BASE}/api/email/flag/${em.uid}?folder=${encodeURIComponent(cardFolder)}${_acct()}&on=${next ? 'true' : 'false'}`, { method: 'POST' });
      if (data?.success === false) throw new Error(detailText(data, 'Not flagged'));
      _libCacheWriteBack();
    } catch (err) {
      em.is_flagged = !next;
      if (favoritesView && !next && previousIndex >= 0) {
        state._libEmails.splice(previousIndex, 0, em);
      }
      _renderGrid();
      console.error('Failed to toggle favourite:', err);
    }
  });
  const doneControl = statusCluster.querySelector('.email-card-done');
  if (doneControl) statusCluster.insertBefore(favoriteToggle, doneControl);
  else statusCluster.appendChild(favoriteToggle);

  if (!isSentFolder && !em.is_read) {
    const dot = document.createElement('span');
    dot.className = 'email-card-unread-dot';
    dot.style.cssText = `width:6px;height:6px;border-radius:50%;background:${color};flex-shrink:0;margin-left:2px;`;
    statusCluster.appendChild(dot);
  }
  titleRow.appendChild(statusCluster);
  requestAnimationFrame(() => _fitEmailCardTags(titleRow));
  _emailTagFitObserver?.observe(titleRow);

  const navArrows = document.createElement('span');
  navArrows.className = 'email-card-nav-arrows';
  navArrows.innerHTML = `
    <button type="button" class="email-card-nav-btn" data-nav-dir="-1" title="Previous email">${icon('chevron-left', { size: 18 })}</button>
    <button type="button" class="email-card-nav-btn" data-nav-dir="1" title="Next email">${icon('chevron-right', { size: 18 })}</button>
  `;
  navArrows.addEventListener('click', async (ev) => {
    const btn = ev.target.closest('.email-card-nav-btn');
    if (!btn || btn.disabled) return;
    ev.stopPropagation();
    const card = navArrows.closest('.doclib-card');
    if (!card) return;
    const dir = parseInt(btn.dataset.navDir, 10);
    const sibling = _findSiblingEmailCard(card, dir);
    if (!sibling) return;
    const nextEm = state._libEmails.find(e => String(e.uid) === String(sibling.dataset.uid));
    if (!nextEm) return;
    await _toggleCardPreview(card, em, { step: 'none' });
    await _toggleCardPreview(sibling, nextEm, { step: 'replace' });
    sibling.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  });
  statusCluster.appendChild(navArrows);

  content.appendChild(titleRow);

  const meta = document.createElement('div');
  meta.className = 'memory-item-meta';
  meta.style.cssText = 'font-size:calc(10px * var(--font-scale));opacity:max(0.85, var(--dim-min));margin-top:2px;';
  const showFolderChip = !!(_libSearchHadResults && cardFolder);
  const prettyFolder = folderDisplayName(cardFolder);
  const sentChip = isSentFolderEarly ? '<span class="email-sent-chip" title="Sent email">Sent</span>' : '';
  const folderChip = showFolderChip && !isSentFolderEarly
    ? `<span class="email-folder-chip" title="${_esc(cardFolder)}">${_esc(prettyFolder)}</span>`
    : '';
  const senderPrefix = isSentFolderEarly ? 'to ' : '';
  meta.innerHTML = `${sentChip}<span class="email-meta-sender" data-email="${_esc(senderAddress || '')}" data-name="${_esc(senderName || '')}"><span style="opacity:max(0.55, var(--dim-min))">${senderPrefix}</span><span style="color:${color};font-weight:600">${_esc(senderName)}</span></span><span class="email-meta-sep"> · </span><span class="email-meta-date-group"><span class="email-meta-date">${_esc(dateStr)}</span>${folderChip}</span>`;
  content.appendChild(meta);

  card.appendChild(content);

  card._email = em;
  if (!mailSelect.isActive()) {
    const actionsWrap = document.createElement('div');
    actionsWrap.className = 'memory-item-actions';
    const menuBtn = document.createElement('button');
    menuBtn.className = 'memory-item-btn';
    menuBtn.title = 'More actions';
    menuBtn.setAttribute('aria-label', 'More actions');
    menuBtn.style.position = 'relative';
    menuBtn.style.top = '-1px';
    menuBtn.innerHTML = icon('ellipsis', { size: 14 });
    menuBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      _showCardMenu(em, menuBtn);
    });
    actionsWrap.appendChild(menuBtn);
    card.appendChild(actionsWrap);
    card.appendChild(cardChevron);

    let _hold = null, _holdStart = null;
    const _cancelHold = () => { if (_hold) { clearTimeout(_hold); _hold = null; } _holdStart = null; };
    card.addEventListener('pointerdown', (e) => {
      if (card.classList.contains('email-card-expanded') || card.classList.contains('doclib-card-expanded')) return;
      if (e.target.closest('button, .email-card-done, .recipient-chip, .memory-select-cb, .email-card-nav-btn')) return;
      _holdStart = { x: e.clientX, y: e.clientY };
      _hold = setTimeout(() => {
        _hold = null;
        if (card.classList.contains('email-card-expanded') || card.classList.contains('doclib-card-expanded')) return;
        card._suppressNextClick = true;
        setTimeout(() => { card._suppressNextClick = false; }, 400);
        if (navigator.vibrate) try { navigator.vibrate(15); } catch {}
        if (isPhoneTouch()) { mailSelect.enterWith(em.uid); return; }
        _showCardMenu(em, menuBtn);
      }, 500);
    });
    card.addEventListener('pointermove', (e) => {
      if (!_holdStart) return;
      if (Math.hypot(e.clientX - _holdStart.x, e.clientY - _holdStart.y) > 10) _cancelHold();
    });
    card.addEventListener('pointerup', _cancelHold);
    card.addEventListener('pointercancel', _cancelHold);
  }

  card.setAttribute('role', 'article');
  makeActivatable(card);
  card.addEventListener('click', async (e) => {
    if (card._suppressNextClick) { card._suppressNextClick = false; return; }
    if (mailSelect.isActive()) {
      const on = mailSelect.toggleId(em.uid);
      card.classList.toggle('selected', on);
      const cb = card.querySelector('.memory-select-cb');
      if (cb) cb.checked = on;
      return;
    }
    if (e.shiftKey) {
      e.preventDefault();
      await _openEmailAsTab(em, cardFolder);
      return;
    }
    if (/draft/i.test(String(state._libFolder || '')) && state._docModule?.openEmailDraft) {
      try {
        await _openDraftInComposer(em);
      } catch (err) {
        console.error('Failed to open email draft:', err);
        showToast(`Could not open draft: ${err.message || err}`);
      }
      return;
    }
    await _toggleCardPreview(card, em);
  });

  return card;
}

export function _findSiblingEmailCard(card, dir) {
  const grid = card.closest('.doclib-grid');
  if (!grid) return null;
  const cards = [...grid.querySelectorAll('.doclib-card[data-uid]')];
  const idx = cards.indexOf(card);
  if (idx === -1) return null;
  return cards[idx + dir] || null;
}

export function _syncCardNavArrows(card) {
  const prev = card.querySelector('.email-card-nav-btn[data-nav-dir="-1"]');
  const next = card.querySelector('.email-card-nav-btn[data-nav-dir="1"]');
  if (prev) prev.disabled = !_findSiblingEmailCard(card, -1);
  if (next) next.disabled = !_findSiblingEmailCard(card, 1);
}
