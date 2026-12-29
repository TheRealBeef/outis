import { folderDisplayName } from './inbox.js?v=20261027b9';
import { state } from './state.js';
import { getSettings, getAppSpec } from '../ui/boot/appConfig.js';
import { searchPeople } from './shared.js';
import { bindMenuDismiss, registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { mailSelect } from './menus.js';
import { CLOSE_ICON } from '../ui/widgets/closeIcon.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { debounce } from '../ui/widgets/timing.js';
import { _libSignal } from './index.js';
import {
  _exitEmailReaderModeForList,
  _loadEmails,
  _loadEmailsFresh,
  _resetBulkSelectionForContextChange,
  _setEmailSyncStatus,
} from './list.js';
import { _renderGrid } from './cards.js';
import { _toggleCardPreview } from './cardReader.js';
import { _renderFolderPicker, _sentFolderName } from './accounts.js';

const API_BASE = window.location.origin;
let _libSearchSeq = 0;
export let _libSearchHadResults = false;
export let _libSearchInFlight = false;

export function _hasActiveEmailSearchResults() {
  if (!_libSearchHadResults) return false;
  if (String(state._libSearch || '').trim()) return true;
  return (state._libSearchPills || []).some(p => p?.type === 'text' || p?.type === 'contact');
}

export function _applyTagFilterFromPill(tag) {
  const normalized = String(tag || '').trim().toLowerCase().replace(/_/g, '-');
  if (!normalized || normalized === 'calendar') return;
  const value = `filter:tag:${normalized}`;
  const existingIdx = Array.isArray(state._libSearchPills)
    ? state._libSearchPills.findIndex(p => p?.type === 'filter' && p.value === value)
    : -1;
  if (existingIdx >= 0) {
    _removeSearchPillAt(existingIdx);
    return;
  }
  _addSearchPill({
    type: 'filter',
    value,
    label: normalized.replace(/-/g, ' '),
  });
}

document.addEventListener('outis:email-filter-tag', (e) => {
  _applyTagFilterFromPill(e.detail?.tag);
});

export function _toggleUnreadEmails() {
  if (state._libFolder === '__scheduled__') state._libFolder = 'INBOX';
  state._libFilter = state._libFilter === 'unread' ? 'all' : 'unread';
  _syncUnreadWindowGlow();
  const folderEl = document.getElementById('email-lib-folder');
  const filterEl = document.getElementById('email-lib-filter');
  if (folderEl) folderEl.value = state._libFolder || 'INBOX';
  if (filterEl) filterEl.value = state._libFilter;
  _syncSearchOptionsMenu();
  _renderSearchPills();
  _loadEmailsFresh();
}

export function _syncUnreadWindowGlow() {
  document.getElementById('email-lib-modal')?.classList.toggle('email-lib-unread-active', state._libFilter === 'unread');
}

export function _syncReminderClearButton() {
  document.getElementById('email-reminders-clear-btn')?.classList.toggle('hidden', state._libFilter !== 'reminders');
}

export function _syncSearchOptionsMenu() {
  const btn = document.getElementById('email-search-options-btn');
  const menu = document.getElementById('email-search-options-menu');
  const hasDate = !!(state._libDateFrom || state._libDateTo);
  const hasActive = state._libFilter === 'undone' || state._libFilter === 'reminders' || !!state._libHasAttachments || hasDate;
  btn?.classList.toggle('active', hasActive);
  menu?.querySelector('[data-email-search-option="undone"]')?.classList.toggle('active', state._libFilter === 'undone');
  menu?.querySelector('[data-email-search-option="reminders"]')?.classList.toggle('active', state._libFilter === 'reminders');
  menu?.querySelector('[data-email-search-option="attachments"]')?.classList.toggle('active', !!state._libHasAttachments);
  menu?.querySelector('[data-email-search-option="date"]')?.classList.toggle('active', hasDate);
}

export function _setEmailListFilter(value) {
  const filterEl = document.getElementById('email-lib-filter');
  state._libFilter = state._libFilter === value ? 'all' : value;
  if (filterEl) filterEl.value = state._libFilter;
  _syncUnreadWindowGlow();
  _syncReminderClearButton();
  _renderFilterPickerCurrent();
  _syncSearchOptionsMenu();
  _renderSearchPills();
  _loadEmailsFresh();
}

export function _toggleEmailAttachmentFilter() {
  state._libHasAttachments = !state._libHasAttachments;
  _syncReminderClearButton();
  _syncSearchOptionsMenu();
  _renderSearchPills();
  _loadEmailsFresh();
}

function _syncEmailReminderBellVisibility(enabled) {
  const item = document.querySelector('#email-search-options-menu [data-email-search-option="reminders"]');
  item?.classList.toggle('hidden', !enabled);
  _syncSearchOptionsMenu();
}

export async function _loadEmailReminderBellVisibility() {
  try {
    const settings = await getSettings();
    _syncEmailReminderBellVisibility((settings.notify_channels || []).includes('email'));
  } catch (_) {
    _syncEmailReminderBellVisibility(false);
  }
}
window.addEventListener('outis-notify-channels-changed', (e) => {
  _syncEmailReminderBellVisibility((e?.detail?.channels || []).includes('email'));
});

function _deriveSearchScope(rawQuery) {
  const original = String(rawQuery || '').trim();
  const tokens = original.split(/\s+/).filter(Boolean);
  let scope = 'all';
  const kept = [];
  let forced = '';
  for (const token of tokens) {
    const t = token.toLowerCase().replace(/^#+/, '').replace(/:$/, '');
    if (['sent', 'sentmail', 'sent-mail', 'outbox'].includes(t)) {
      forced = 'sent';
      continue;
    }
    if (['inbox'].includes(t)) {
      forced = 'inbox';
      continue;
    }
    kept.push(token);
  }
  if (forced) scope = forced;
  let folder = 'INBOX';
  let serverScope = 'all';
  if (scope === 'sent') {
    folder = _sentFolderName();
    serverScope = 'folder';
  } else if (scope === 'inbox') {
    folder = 'INBOX';
    serverScope = 'folder';
  } else if (scope === 'current') {
    folder = state._libFolder || 'INBOX';
    serverScope = 'folder';
  }
  return {
    scope,
    folder,
    serverScope,
    q: forced ? kept.join(' ').trim() : original,
    forced,
  };
}

let _libServerSearchEmails = null;
let _libServerSearchTotal = 0;

let _libSuggestionFocusIdx = 0;

async function _buildSuggestionSource() {
  // Contacts + loaded senders/recipients; dedup by lowercase email, contact names win.
  const map = new Map();
  const _add = (name, email) => {
    const key = String(email || '').trim().toLowerCase();
    if (!key) return;
    const prev = map.get(key);
    if (!prev || (name && !prev.name)) {
      map.set(key, { name: (name || '').trim(), email: key });
    }
  };
  for (const em of (state._libEmails || [])) {
    _add(em.from_name, em.from_address);
    const _parse = (s) => String(s || '').split(',').forEach(seg => {
      const m = seg.match(/^\s*"?([^"<]*)"?\s*<?([^>]+)>?\s*$/);
      if (m) _add(m[1], m[2]);
    });
    _parse(em.to);
    _parse(em.cc);
  }
  try {
    for (const p of await searchPeople()) {
      for (const email of (p.emails || [])) _add(p.name, email);
    }
  } catch (_) {}
  return Array.from(map.values()).filter(x => x.email);
}

function _scoreSuggestion(s, needle) {
  const n = (s.name || '').toLowerCase();
  const e = (s.email || '').toLowerCase();
  if (n.startsWith(needle) || e.startsWith(needle)) return 3;
  if (n.includes(needle) || e.includes(needle)) return 2;
  return 0;
}

function _formatEmailSuggestionDate(em) {
  let d = null;
  if (em && em.date) {
    const parsed = new Date(em.date);
    if (Number.isFinite(parsed.getTime())) d = parsed;
  }
  if (!d && em && em.date_epoch) {
    const parsed = new Date(Number(em.date_epoch) * 1000);
    if (Number.isFinite(parsed.getTime())) d = parsed;
  }
  return d ? fmtDateTime(d) : '';
}

const _LIB_FILTER_OPTIONS = [
  { value: 'filter:has-attachments', label: 'Has attachments', keywords: ['attachment', 'attachments', 'has attachment', 'attach'] },
  { value: 'filter:unread',          label: 'Unread',          keywords: ['unread', 'new', 'unseen'] },
  { value: 'filter:favorites',       label: 'Favourites',      keywords: ['favourite', 'favourites', 'favorite', 'favorites', 'starred', 'star', 'flagged'] },
  { value: 'filter:undone',          label: 'Undone',          keywords: ['undone', 'pending', 'todo'] },
  { value: 'filter:reminders',       label: 'Reminders',       keywords: ['reminder', 'reminders'] },
  { value: 'filter:unanswered',      label: 'Unanswered',      keywords: ['unanswered', 'unreplied', 'no reply'] },
  { value: 'filter:pending_30d',     label: 'Pending · 30d',   keywords: ['pending 30d', 'pending', 'recent pending'] },
  { value: 'filter:stale_30d',       label: 'Stale · >30d',    keywords: ['stale', 'old', 'stale 30d'] },
];
const _TAG_KEYWORDS = {
  'tag:urgent': ['critical'], 'tag:reply-soon': ['reply', 'follow up'], 'tag:action-needed': ['action', 'todo', 'decide'],
  'tag:calendar': ['event', 'meeting', 'invite'], 'tag:bills': ['bill', 'billing'], 'tag:receipt': ['receipts', 'purchase'],
  'tag:travel': ['trip', 'booking'], 'tag:spam': ['junk'],
};

let _specFilters = null;

export function _filterOptionsHtml() {
  const list = _specFilters || [{ value: 'all', label: 'All' }];
  const opt = (f) => `<option value="${esc(f.value)}">${esc(f.label)}</option>`;
  const tags = list.filter(f => f.value.startsWith('tag:'));
  return list.filter(f => !f.value.startsWith('tag:')).map(opt).join('')
    + (tags.length ? `<optgroup label="Tags">${tags.map(opt).join('')}</optgroup>` : '');
}

export function _loadSpecFilters() {
  if (_specFilters) return;
  getAppSpec().then((spec) => {
    const list = spec?.email?.filters;
    if (!Array.isArray(list) || !list.length) return;
    _specFilters = list;
    const sel = document.getElementById('email-lib-filter');
    if (!sel) return;
    const want = state._libFilter || sel.value || 'all';
    sel.innerHTML = _filterOptionsHtml();
    sel.value = want;
    if (sel.value !== want) sel.value = 'all';
    _renderFilterPickerCurrent();
  }).catch(() => { /* fixed filters only */ });
}

function _libFilterOptions() {
  const tags = (_specFilters || []).filter(f => f.value.startsWith('tag:')).map(f => ({
    value: `filter:${f.value}`, label: f.label,
    keywords: [f.label.toLowerCase(), f.value.slice(4).replace(/-/g, ' '), ...(_TAG_KEYWORDS[f.value] || [])],
  }));
  return [..._LIB_FILTER_OPTIONS, ...tags];
}

function _libFilterIconFor(value) {
  const v = String(value || '').replace(/^filter:/, '');
  if (v === 'has-attachments') return icon('paperclip', { size: 13 });
  if (v === 'date-range') return icon('calendar-days', { size: 13 });
  return _EMAIL_FILTER_ICONS[v] || _EMAIL_FILTER_ICONS['all'];
}

function _scoreFilterOption(opt, needle) {
  for (const kw of opt.keywords) {
    if (kw === needle) return 4;
    if (kw.startsWith(needle)) return 3;
    if (kw.includes(needle)) return 2;
  }
  if (opt.label.toLowerCase().includes(needle)) return 2;
  return 0;
}

function _filterSuggestions(needle, limit = 10) {
  const n = String(needle || '').trim().toLowerCase();
  if (!n) return [];
  const filterMatches = _libFilterOptions()
    .map(opt => ({ s: { kind: 'filter', value: opt.value, label: opt.label, icon: _libFilterIconFor(opt.value) }, score: _scoreFilterOption(opt, n) }))
    .filter(x => x.score > 0);
  const src = state._libSuggestionCache || [];
  const contactMatches = src
    .map(s => ({ s: { kind: 'contact', ...s }, score: _scoreSuggestion(s, n) }))
    .filter(x => x.score > 0);
  const emails = state._libPreSearchEmails || state._libEmails || [];
  const emailMatches = [];
  for (const em of emails) {
    const subj = String(em.subject || '').toLowerCase();
    const fromN = String(em.from_name || '').toLowerCase();
    let score = 0;
    if (subj.startsWith(n) || fromN.startsWith(n)) score = 3;
    else if (subj.includes(n) || fromN.includes(n)) score = 1;
    if (score > 0) {
      emailMatches.push({
        s: {
          kind: 'email',
          uid: em.uid,
          subject: em.subject || '(no subject)',
          from_name: em.from_name || em.from_address || '',
          date_label: _formatEmailSuggestionDate(em),
        },
        score,
      });
    }
    if (emailMatches.length >= 4) break;
  }
  return filterMatches.concat(contactMatches).concat(emailMatches)
    .sort((a, b) => b.score - a.score)
    .slice(0, limit)
    .map(x => x.s);
}

function _exactTypedFilterSuggestion(value) {
  const needle = String(value || '').trim().toLowerCase();
  if (!needle) return null;
  const option = _libFilterOptions().find(opt => (
    opt.value === 'filter:has-attachments' && opt.keywords.includes(needle)
  ));
  return option
    ? { kind: 'filter', value: option.value, label: option.label, icon: _libFilterIconFor(option.value) }
    : null;
}

function _emailMatchesPill(em, pill) {
  if (!pill) return false;
  if (pill.type === 'contact') {
    const target = (pill.email || '').toLowerCase();
    if (!target) return false;
    if (String(em.from_address || '').toLowerCase() === target) return true;
    if (String(em.to || '').toLowerCase().includes(target)) return true;
    if (String(em.cc || '').toLowerCase().includes(target)) return true;
    return false;
  }
  if (pill.type === 'filter') {
    return true;
  }
  const q = (pill.text || '').toLowerCase();
  if (!q) return true;
  return _matchesQuery(em, q);
}

function _matchesQuery(em, q) {
  const needle = q.toLowerCase();
  const dateNeedle = _formatEmailSuggestionDate(em).toLowerCase();
  const dateOnlyNeedle = dateNeedle.replace(/\s+\d{1,2}:\d{2}\s*(am|pm)?$/i, '');
  const rawDate = String(em.date || em.date_display || '').toLowerCase();
  return (
    String(em.subject || '').toLowerCase().includes(needle) ||
    String(em.from_name || '').toLowerCase().includes(needle) ||
    String(em.from_address || '').toLowerCase().includes(needle) ||
    String(em.to || '').toLowerCase().includes(needle) ||
    String(em.cc || '').toLowerCase().includes(needle) ||
    String(em.snippet || em.preview || '').toLowerCase().includes(needle) ||
    dateNeedle.includes(needle) ||
    dateOnlyNeedle.includes(needle) ||
    rawDate.includes(needle)
  );
}

export function _applyPillFilter() {
  _exitEmailReaderModeForList();
  const pills = state._libSearchPills || [];
  const draft = (state._libSearchDraft || '').trim();
  const noPills = pills.length === 0;
  const noDraft = draft.length === 0;
  if (!noPills || draft.length >= 1) {
    if (!state._libPreSearchEmails) {
      state._libPreSearchEmails = (state._libEmails || []).slice();
      state._libPreSearchTotal = state._libTotal;
    }
  }
  if (noPills && noDraft) {
    if (state._libPreSearchEmails) {
      state._libEmails = state._libPreSearchEmails;
      state._libTotal = state._libPreSearchTotal;
      state._libPreSearchEmails = null;
      state._libPreSearchTotal = 0;
    }
    _renderGrid();
    return;
  }
  const source = _libServerSearchEmails || state._libPreSearchEmails || state._libEmails || [];
  const libSearchLower = (_libSearchHadResults ? (state._libSearch || '').trim().toLowerCase() : '');
  const hasRefinementBase = !!(_libServerSearchEmails && pills.length > 1);
  const serverHandledDraft = !hasRefinementBase && !!(libSearchLower && draft && libSearchLower === draft.toLowerCase());
  const draftPill = (!serverHandledDraft && draft.length >= 1) ? { type: 'text', text: draft } : null;
  const effectiveBasePills = (libSearchLower && !hasRefinementBase)
    ? pills.filter(p => !(p.type === 'text' && (p.text || '').toLowerCase() === libSearchLower))
    : pills;
  const effective = draftPill ? effectiveBasePills.concat([draftPill]) : effectiveBasePills;
  const filtered = source.filter(em => effective.every(p => _emailMatchesPill(em, p)));
  state._libEmails = filtered;
  _renderGrid();
}
function _localSearchFilter(query) {
  state._libSearchDraft = String(query || '');
  _applyPillFilter();
}

function _emailFilterLabelFor(value) {
  const v = String(value || '');
  if (v === 'has-attachments') return 'Attachments';
  const sel = document.getElementById('email-lib-filter');
  const opt = sel?.querySelector?.(`option[value="${CSS.escape(v)}"]`);
  if (opt) return opt.textContent || v;
  const match = _libFilterOptions().find(o => o.value === `filter:${v}`);
  return match?.label || v;
}

function _activeEmailFilterPills() {
  const active = [];
  if (state._libHasAttachments) {
    active.push({ value: 'has-attachments', label: _emailFilterLabelFor('has-attachments') });
  }
  const filter = String(state._libFilter || 'all');
  if (filter && filter !== 'all') {
    active.push({ value: filter, label: _emailFilterLabelFor(filter) });
  }
  if (state._libDateFrom || state._libDateTo) {
    const range = state._libDateFrom && state._libDateTo
      ? `${state._libDateFrom} – ${state._libDateTo}`
      : state._libDateFrom ? `From ${state._libDateFrom}` : `Through ${state._libDateTo}`;
    active.push({ value: 'date-range', label: range });
  }
  return active;
}

function _clearActiveEmailFilterPill(value) {
  _resetBulkSelectionForContextChange({ rerender: true });
  const v = String(value || '');
  if (v === 'has-attachments') {
    state._libHasAttachments = false;
  } else if (v === 'date-range') {
    state._libDateFrom = '';
    state._libDateTo = '';
  } else if (state._libFilter === v) {
    state._libFilter = 'all';
    const sel = document.getElementById('email-lib-filter');
    if (sel) sel.value = 'all';
  }
  _syncUnreadWindowGlow();
  _syncReminderClearButton();
  _renderFilterPickerCurrent();
  _syncSearchOptionsMenu();
  _renderSearchPills();
  _loadEmailsFresh();
}

export function _renderSearchPills() {
  const wrap = document.getElementById('email-lib-pills');
  if (!wrap) return;
  const pills = (state._libSearchPills || []).filter(p => p.type !== 'filter');
  state._libSearchPills = pills;
  const folderSelect = document.getElementById('email-lib-folder');
  const folder = String(folderSelect?.value || state._libFolder || 'INBOX');
  const showingFolderPill = folder && folder !== 'INBOX' && folder !== '__scheduled__';
  const filterPills = _activeEmailFilterPills();
  const chipBar = document.getElementById('email-lib-chip-bar');
  const input = document.getElementById('email-lib-search');
  const visiblePillCount = pills.length + filterPills.length + (showingFolderPill ? 1 : 0);
  if (chipBar) chipBar.classList.toggle('has-email-lib-pills', visiblePillCount > 0);
  if (input) input.placeholder = visiblePillCount > 0 ? '' : 'Search by name or text';
  const folderLabel = folderDisplayName(folder);
  const folderPill = showingFolderPill
    ? `<span class="email-lib-pill email-lib-folder-pill" data-folder-pill="${esc(folder)}" title="${esc(folderLabel)}" style="display:inline-flex;align-items:center;gap:3px;padding:0 5px 0 7px;border-radius:999px;background:color-mix(in srgb, var(--accent) 14%, transparent);color:var(--accent);font-size:var(--text-xs);line-height:20px;height:20px;font-weight:600;max-width:170px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex-shrink:0;">
      <span style="overflow:hidden;text-overflow:ellipsis;">${esc(folderLabel)}</span>
      <button type="button" class="email-lib-folder-pill-x" title="Back to Inbox" style="background:transparent;border:0;color:inherit;cursor:pointer;font-size:var(--text-sm);line-height:1;padding:0 2px;opacity:max(0.7, var(--dim-min));">${CLOSE_ICON}</button>
    </span>`
    : '';
  const filterPillHtml = filterPills.map(p => {
    const titleAttr = esc(p.label);
    return `<span class="email-lib-pill email-lib-filter-pill" data-email-filter-pill="${esc(p.value)}" title="${titleAttr}" style="display:inline-flex;align-items:center;gap:3px;padding:0 5px 0 7px;border-radius:999px;background:color-mix(in srgb, var(--accent) 14%, transparent);color:var(--accent);font-size:var(--text-xs);line-height:20px;height:20px;font-weight:600;max-width:170px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex-shrink:0;">
        <span class="email-lib-pill-icon" style="display:inline-flex;align-items:center;width:13px;height:13px;flex-shrink:0;">${_libFilterIconFor(`filter:${p.value}`)}</span>
        <span class="email-lib-filter-pill-label" style="overflow:hidden;text-overflow:ellipsis;">${esc(p.label)}</span>
        <button type="button" class="email-lib-filter-pill-x" data-email-filter-pill="${esc(p.value)}" title="Remove" style="background:transparent;border:0;color:inherit;cursor:pointer;font-size:var(--text-sm);line-height:1;padding:0 2px;opacity:max(0.7, var(--dim-min));">${CLOSE_ICON}</button>
      </span>`;
  }).join('');
  wrap.innerHTML = folderPill + filterPillHtml + pills.map((p, i) => {
    const label = p.type === 'contact' ? (p.name || p.email || '?') : (p.text || '');
    return `<span class="email-lib-pill" data-pill-idx="${i}" style="display:inline-flex;align-items:center;gap:3px;padding:0 5px 0 7px;border-radius:999px;background:color-mix(in srgb, var(--accent) 14%, transparent);color:var(--accent);font-size:var(--text-xs);line-height:20px;height:20px;font-weight:600;max-width:170px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex-shrink:0;">
      <span style="overflow:hidden;text-overflow:ellipsis;">${esc(label)}</span>
      <button type="button" class="email-lib-pill-x" data-pill-idx="${i}" title="Remove" style="background:transparent;border:0;color:inherit;cursor:pointer;font-size:var(--text-sm);line-height:1;padding:0 2px;opacity:max(0.7, var(--dim-min));">${CLOSE_ICON}</button>
    </span>`;
  }).join('');
  requestAnimationFrame(() => {
    if (wrap.scrollWidth <= wrap.clientWidth) return;
    for (const value of ['has-attachments', 'reminders']) {
      const pill = wrap.querySelector(`.email-lib-filter-pill[data-email-filter-pill="${value}"]`);
      if (!pill) continue;
      pill.classList.add('email-lib-filter-pill-icon-only');
      if (wrap.scrollWidth <= wrap.clientWidth) break;
    }
  });
  wrap.querySelectorAll('.email-lib-filter-pill[data-email-filter-pill="date-range"]').forEach(pill => {
    pill.style.cursor = 'pointer';
    pill.addEventListener('click', (ev) => {
      if (ev.target.closest('.email-lib-filter-pill-x')) return;
      const menu = document.getElementById('email-search-options-menu');
      const trigger = document.getElementById('email-search-options-btn');
      const panel = menu?.querySelector('.email-search-date-panel');
      if (!menu || !panel) return;
      menu.hidden = false;
      panel.hidden = false;
      trigger?.setAttribute('aria-expanded', 'true');
      state._searchOptsEscUnreg?.();
      state._searchOptsEscUnreg = registerEscapeLayer(() => {
        menu.hidden = true;
        trigger?.setAttribute('aria-expanded', 'false');
      }, () => !menu.hidden && menu.isConnected);
      const from = panel.querySelector('#email-search-date-from');
      const to = panel.querySelector('#email-search-date-to');
      if (from) from.value = state._libDateFrom || '';
      if (to) to.value = state._libDateTo || '';
      from?.focus();
    });
  });
  wrap.querySelectorAll('.email-lib-pill-x').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const idx = Number(btn.dataset.pillIdx);
      if (Number.isFinite(idx)) _removeSearchPillAt(idx);
    });
  });
  wrap.querySelectorAll('.email-lib-filter-pill-x').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      _clearActiveEmailFilterPill(btn.dataset.emailFilterPill || '');
    });
  });
  wrap.querySelectorAll('.email-lib-folder-pill-x').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      _resetBulkSelectionForContextChange({ rerender: true });
      const folders = Array.isArray(state._libFolders) ? state._libFolders : [];
      state._libFolder = folders.includes('INBOX') ? 'INBOX' : (folders.find(f => !/sent/i.test(String(f || ''))) || 'INBOX');
      const folderSel = document.getElementById('email-lib-folder');
      if (folderSel) folderSel.value = state._libFolder;
      _renderFolderPicker();
      _renderSearchPills();
      _loadEmailsFresh();
    });
  });
}

function _applyFilterPillSideEffect(pill) {
  const sel = document.getElementById('email-lib-filter');
  if (pill.value === 'filter:has-attachments') {
    if (!state._libHasAttachments) {
      state._libHasAttachments = true;
      _syncSearchOptionsMenu();
    }
    if (sel && sel.value !== 'all') { sel.value = 'all'; sel.dispatchEvent(new Event('change')); }
    return;
  }
  if (state._libHasAttachments) {
    state._libHasAttachments = false;
    _syncSearchOptionsMenu();
  }
  if (sel) {
    const v = pill.value.replace(/^filter:/, '');
    if (![...sel.options].some(o => o.value === v)) sel.add(new Option(pill.label || v, v));
    if (sel.value !== v) { sel.value = v; sel.dispatchEvent(new Event('change')); }
  }
}

function _clearFilterPillSideEffect() {
  const sel = document.getElementById('email-lib-filter');
  if (state._libHasAttachments) {
    state._libHasAttachments = false;
    _syncSearchOptionsMenu();
  }
  if (sel && sel.value !== 'all') {
    sel.value = 'all'; sel.dispatchEvent(new Event('change'));
  }
}

function _addSearchPill(pill) {
  if (!pill) return;
  _resetBulkSelectionForContextChange({ rerender: true });
  if (!Array.isArray(state._libSearchPills)) state._libSearchPills = [];
  if (pill.type === 'contact') {
    const key = (pill.email || '').toLowerCase();
    if (!key) return;
    if (state._libSearchPills.some(p => p.type === 'contact' && (p.email || '').toLowerCase() === key)) return;
  } else if (pill.type === 'text') {
    const t = (pill.text || '').toLowerCase();
    if (!t) return;
    if (state._libSearchPills.some(p => p.type === 'text' && (p.text || '').toLowerCase() === t)) return;
  } else if (pill.type === 'filter') {
    state._libSearchPills = state._libSearchPills.filter(p => p.type !== 'filter');
    _applyFilterPillSideEffect(pill);
    _renderSearchPills();
    return;
  }
  state._libSearchPills.push(pill);
  _renderSearchPills();
  _applyPillFilter();
}

function _searchQueryFromPills() {
  const parts = [];
  for (const p of state._libSearchPills || []) {
    if (p.type === 'text' && p.text) parts.push(String(p.text).trim());
    else if (p.type === 'contact' && (p.email || p.name)) parts.push(String(p.email || p.name).trim());
  }
  return parts.filter(Boolean).join(' ').trim();
}

function _removeSearchPillAt(idx) {
  if (!Array.isArray(state._libSearchPills)) return;
  _resetBulkSelectionForContextChange({ rerender: true });
  const removed = state._libSearchPills[idx];
  state._libSearchPills.splice(idx, 1);
  if (removed && removed.type === 'filter') _clearFilterPillSideEffect();
  _renderSearchPills();
  const noPillsLeft = (state._libSearchPills || []).length === 0
    && !(state._libSearchDraft || '').trim();
  if (noPillsLeft && _libSearchHadResults) {
    _libSearchHadResults = false;
    state._libPreSearchEmails = null;
    state._libPreSearchTotal = 0;
    _libServerSearchEmails = null;
    _libServerSearchTotal = 0;
    state._libSearch = '';
    state._libOffset = 0;
    const _searchInput = document.getElementById('email-lib-search');
    if (_searchInput) _searchInput.value = '';
    _loadEmails({ useCache: true });
    return;
  }
  const remainingQuery = _searchQueryFromPills();
  if (remainingQuery.length >= 2) {
    state._libSearch = remainingQuery;
    const _searchInput = document.getElementById('email-lib-search');
    if (_searchInput) _searchInput.value = '';
    state._libSearchDraft = '';
    _doSearch();
    return;
  }
  if ((state._libSearchPills || []).length && _libSearchHadResults) {
    _libSearchHadResults = false;
    state._libPreSearchEmails = null;
    state._libPreSearchTotal = 0;
    _libServerSearchEmails = null;
    _libServerSearchTotal = 0;
    state._libSearch = '';
    state._libOffset = 0;
    _loadEmails({ useCache: true });
    return;
  }
  _applyPillFilter();
}

function _renderSearchSuggestions(items) {
  const menu = document.getElementById('email-lib-suggest');
  if (!menu) return;
  if (!items.length) { menu.style.display = 'none'; menu.innerHTML = ''; return; }
  menu.innerHTML = items.map((s, i) => {
    const highlight = i === _libSuggestionFocusIdx ? 'background:color-mix(in srgb, var(--fg) 8%, transparent);' : '';
    if (s.kind === 'filter') {
      return `<div class="email-lib-suggest-item" data-idx="${i}" style="display:flex;align-items:center;gap:8px;padding:6px 10px;cursor:pointer;font-size:var(--text-sm);${highlight}">
        <span style="display:inline-flex;align-items:center;width:13px;height:13px;color:var(--accent);flex-shrink:0;">${s.icon}</span>
        <span style="font-weight:600;">${esc(s.label)}</span>
      </div>`;
    }
    if (s.kind === 'email') {
      return `<div class="email-lib-suggest-item" data-idx="${i}" style="display:flex;align-items:center;gap:6px;padding:6px 10px;cursor:pointer;font-size:var(--text-sm);${highlight}">
        <span style="display:inline-flex;align-items:center;width:13px;height:13px;color:var(--color-muted);opacity:max(0.55, var(--dim-min));flex-shrink:0;">${icon('mail', { size: 13 })}</span>
        <span style="font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(s.subject)}</span>
        ${s.from_name ? `<span style="opacity:max(0.55, var(--dim-min));overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">— ${esc(s.from_name)}</span>` : ''}
        ${s.date_label ? `<span style="margin-left:auto;opacity:max(0.48, var(--dim-min));font-size:var(--text-xs);white-space:nowrap;flex-shrink:0;">${esc(s.date_label)}</span>` : ''}
      </div>`;
    }
    return `<div class="email-lib-suggest-item" data-idx="${i}" style="display:flex;align-items:center;gap:6px;padding:6px 10px;cursor:pointer;font-size:var(--text-sm);${highlight}">
      <span style="font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(s.name || s.email)}</span>
      ${s.name ? `<span style="opacity:max(0.55, var(--dim-min));overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(s.email)}</span>` : ''}
    </div>`;
  }).join('');
  menu.style.display = '';
  menu.querySelectorAll('.email-lib-suggest-item').forEach(row => {
    row.addEventListener('mousedown', (e) => {
      e.preventDefault();
      const idx = Number(row.dataset.idx);
      const item = items[idx];
      if (item) _acceptSuggestion(item);
    });
  });
}

function _hideSearchSuggestions() {
  const menu = document.getElementById('email-lib-suggest');
  if (menu) { menu.style.display = 'none'; menu.innerHTML = ''; }
  _libSuggestionFocusIdx = 0;
}

function _acceptSuggestion(s) {
  const input = document.getElementById('email-lib-search');
  if (s.kind === 'filter') {
    _addSearchPill({ type: 'filter', value: s.value, label: s.label });
  } else if (s.kind === 'email') {
    if (input) input.value = '';
    state._libSearchDraft = '';
    _hideSearchSuggestions();
    _applyPillFilter();
    const grid = document.getElementById('email-lib-grid');
    const card = grid?.querySelector(`.doclib-card[data-uid="${CSS.escape(String(s.uid))}"]`);
    const em = (state._libEmails || []).find(x => String(x.uid) === String(s.uid))
            || (state._libPreSearchEmails || []).find(x => String(x.uid) === String(s.uid));
    if (card && em) {
      card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      _toggleCardPreview(card, em);
    }
    return;
  } else {
    _addSearchPill({ type: 'contact', name: s.name, email: s.email });
    const _q = (s.email || s.name || '').trim();
    if (_q && _q.length >= 2) {
      state._libSearch = _q;
      _doSearch();
    }
  }
  if (input) input.value = '';
  state._libSearchDraft = '';
  _hideSearchSuggestions();
  _applyPillFilter();
  if (input) input.focus();
}

export async function _initEmailSearchChipBar() {
  const bar = document.getElementById('email-lib-chip-bar');
  const input = document.getElementById('email-lib-search');
  if (!bar || !input) return;
  state._libSearchPills = state._libSearchPills || [];
  state._libSearchDraft = '';
  _renderSearchPills();

  const _ensureSuggestionCache = async () => {
    if (state._libSuggestionCache) return;
    state._libSuggestionCache = await _buildSuggestionSource();
  };

  bar.addEventListener('click', (e) => {
    if (e.target.closest('.email-lib-pill-x')) return;
    input.focus();
  });

  let _itemsRef = [];
  const _refreshSuggestions = async () => {
    await _ensureSuggestionCache();
    _itemsRef = _filterSuggestions(input.value);
    _libSuggestionFocusIdx = -1;
    _renderSearchSuggestions(_itemsRef);
  };

  input.addEventListener('focus', _refreshSuggestions);
  const _libSearchTyping = debounce((v) => {
    const cur = (input.value || '').trim();
    if (cur === v && cur.length >= 2) {
      state._libSearch = cur;
      _doSearch();
    }
  }, 500);
  input.addEventListener('input', async () => {
    _resetBulkSelectionForContextChange({ rerender: true });
    state._libSearchDraft = input.value;
    await _refreshSuggestions();
    _libSearchTyping.cancel();
    const v = input.value.trim();
    if (v.length >= 2) {
      _libSearchTyping(v);
    } else if (!v && _libSearchHadResults) {
      _libSearchHadResults = false;
      state._libPreSearchEmails = null;
      state._libPreSearchTotal = 0;
      state._libSearch = '';
      state._libOffset = 0;
      _loadEmails({ useCache: true });
    }
  });
  input.addEventListener('keydown', (e) => {
    const menu = document.getElementById('email-lib-suggest');
    const menuOpen = menu && menu.style.display !== 'none';
    if (e.key === 'Backspace' && !input.value && (state._libSearchPills || []).length) {
      e.preventDefault();
      _removeSearchPillAt(state._libSearchPills.length - 1);
      return;
    }
    if (e.key === 'ArrowDown' && menuOpen) {
      e.preventDefault();
      const next = _libSuggestionFocusIdx + 1;
      _libSuggestionFocusIdx = next >= _itemsRef.length ? -1 : next;
      _renderSearchSuggestions(_itemsRef);
      return;
    }
    if (e.key === 'ArrowUp' && menuOpen) {
      e.preventDefault();
      const next = _libSuggestionFocusIdx - 1;
      _libSuggestionFocusIdx = next < -1 ? _itemsRef.length - 1 : next;
      _renderSearchSuggestions(_itemsRef);
      return;
    }
    if (e.key === 'Tab' && menuOpen) {
      const pick = _libSuggestionFocusIdx >= 0 ? _itemsRef[_libSuggestionFocusIdx] : _itemsRef[0];
      if (pick) { e.preventDefault(); _acceptSuggestion(pick); return; }
    }
    if (e.key === 'Enter') {
      e.preventDefault();
      if (menuOpen && _libSuggestionFocusIdx >= 0 && _itemsRef[_libSuggestionFocusIdx]) {
        _acceptSuggestion(_itemsRef[_libSuggestionFocusIdx]);
        return;
      }
      const v = input.value.trim();
      if (v) {
        const typedFilter = _exactTypedFilterSuggestion(v);
        if (typedFilter) {
          _acceptSuggestion(typedFilter);
          return;
        }
        _addSearchPill({ type: 'text', text: v });
        input.value = '';
        state._libSearchDraft = '';
        _hideSearchSuggestions();
        state._libSearch = v;
        _doSearch();
      }
      return;
    }
    if (e.key === 'Escape') {
      if (menuOpen) {
        e.preventDefault();
        e.stopPropagation();
        _hideSearchSuggestions();
      } else {
        try { input.blur(); } catch (_) {}
      }
    }
  });
}

window.addEventListener('click', (e) => {
  const lib = document.getElementById('email-lib-modal');
  const chip = e.target.closest && e.target.closest('.recipient-chip');
  if (chip && chip.closest('.email-reader-header, .email-card-reader, .email-reader-tab-modal')) {
    if (chip.closest('.email-reader-meta')) return;
    const email = (chip.dataset && chip.dataset.email) || '';
    const name = (chip.dataset && chip.dataset.name) || (chip.textContent || '').trim();
    if (!email) return;
    e.preventDefault();
    e.stopPropagation();
    try { window.openEmailLibrary && window.openEmailLibrary(); } catch (_) {}
    _addSearchPill({ type: 'contact', name, email });
    return;
  }
  if (lib && !lib.classList.contains('hidden')) {
    const senderEl = e.target.closest && e.target.closest('.email-meta-sender');
    if (senderEl && senderEl.closest('#email-lib-grid')) {
      if (mailSelect.isActive()) return;
      const email = (senderEl.dataset && senderEl.dataset.email) || '';
      const name = (senderEl.dataset && senderEl.dataset.name) || (senderEl.textContent || '').trim();
      if (!email) return;
      e.preventDefault();
      e.stopPropagation();
      _addSearchPill({ type: 'contact', name, email });
    }
  }
}, true);

async function _doSearch() {
  _exitEmailReaderModeForList();
  _resetBulkSelectionForContextChange({ rerender: true });
  const seq = ++_libSearchSeq;
  const derived = _deriveSearchScope(state._libSearch);
  const q = derived.q;
  if (q.length < 2 && !derived.forced) {
    if (_libSearchHadResults) {
      _libSearchHadResults = false;
      state._libOffset = 0;
      await _loadEmails({ useCache: true });
      return;
    }
    _renderGrid();
    return;
  }
  const accountAtStart = state._libAccountId || '';
  const folderAtStart = derived.folder || state._libFolder || 'INBOX';
  const serverScopeAtStart = derived.serverScope || 'all';
  const stats = document.getElementById('email-lib-stats');
  const originalStatsText = stats?.textContent || '';
  if (stats) stats.textContent = 'Searching…';
  _libSearchInFlight = true;
  _setEmailSyncStatus({ loading: true });
  _renderGrid();

  const stillCurrent = () => (
    seq === _libSearchSeq &&
    q === _deriveSearchScope(state._libSearch).q &&
    accountAtStart === (state._libAccountId || '') &&
    folderAtStart === (_deriveSearchScope(state._libSearch).folder || state._libFolder || 'INBOX') &&
    // Reader opened from local result: late search response must not re-render.
    !document.querySelector('#email-lib-grid .email-card-expanded')
  );
  const searchUrl = (localOnly = false) => {
    const params = new URLSearchParams({
      folder: folderAtStart,
      q,
      limit: '100',
      scope: serverScopeAtStart,
    });
    if (accountAtStart) params.set('account_id', accountAtStart);
    if (localOnly) params.set('local_only', '1');
    return `${API_BASE}/api/email/search?${params.toString()}`;
  };
  const folderListUrl = () => {
    const params = new URLSearchParams({
      folder: folderAtStart,
      limit: '100',
      offset: '0',
      filter: state._libFilter || 'all',
    });
    if (accountAtStart) params.set('account_id', accountAtStart);
    return `${API_BASE}/api/email/list?${params.toString()}`;
  };
  const mergeSearchResults = (painted, incoming) => {
    const byKey = new Map();
    const out = [];
    const add = (em) => {
      if (!em) return;
      const key = `${em.account_id || accountAtStart || ''}:${em.folder || folderAtStart || ''}:${em.uid || em.message_id || JSON.stringify(em)}`;
      if (byKey.has(key)) return;
      byKey.set(key, em);
      out.push(em);
    };
    (painted || []).forEach(add);
    const additions = [];
    const addIncoming = (em) => {
      if (!em) return;
      const key = `${em.account_id || accountAtStart || ''}:${em.folder || folderAtStart || ''}:${em.uid || em.message_id || JSON.stringify(em)}`;
      if (byKey.has(key)) return;
      byKey.set(key, em);
      additions.push(em);
    };
    (incoming || []).forEach(addIncoming);
    additions.sort((a, b) => {
      const ad = Number(a?.date_epoch || 0);
      const bd = Number(b?.date_epoch || 0);
      if (bd !== ad) return bd - ad;
      return String(b?.date || '').localeCompare(String(a?.date || ''));
    });
    return out.concat(additions);
  };
  let paintedInterimResults = false;
  const paintSearchData = (data, interim = false) => {
    if (!stillCurrent()) return false;
    if (data.error) throw new Error(data.error);
    let results = data.emails || [];
    if (!interim && paintedInterimResults) {
      results = mergeSearchResults(state._libEmails || [], results);
    }
    if (!interim && paintedInterimResults && results.length === 0) {
      if (stats) {
        const count = state._libTotal || (state._libEmails || []).length;
        stats.textContent = `${count} cached match${count === 1 ? '' : 'es'}`;
      }
      _setEmailSyncStatus({
        updatedAt: data.sync?.updated_at || '',
        source: data.sync?.source || data.source || '',
        loading: false,
      });
      return true;
    }
    _libSearchHadResults = true;
    const pills = state._libSearchPills || [];
    const preservingBase = !!(_libServerSearchEmails && pills.length > 1);
    if (!preservingBase) {
      _libServerSearchEmails = results.slice();
      _libServerSearchTotal = Math.max(Number(data.total || 0), results.length);
      state._libPreSearchEmails = results.slice();
      state._libPreSearchTotal = _libServerSearchTotal;
      state._libEmails = results;
      state._libTotal = _libServerSearchTotal;
    } else {
      state._libEmails = _libServerSearchEmails.slice();
      state._libTotal = _libServerSearchTotal;
    }
    if (pills.length) {
      _applyPillFilter();
      if (!(state._libEmails || []).length && !preservingBase) state._libEmails = results;
    }
    _renderGrid();
    const count = Math.max(Number(data.total || 0), results.length);
    if (stats) {
      if (interim) {
        stats.textContent = `${count} cached match${count === 1 ? '' : 'es'} · searching…`;
      } else {
        const source = data.source === 'index' ? ' cached' : '';
        stats.textContent = `${count}${source} match${count === 1 ? '' : 'es'}`;
      }
    }
    _setEmailSyncStatus({
      updatedAt: interim ? '' : (data.sync?.updated_at || ''),
      source: data.sync?.source || data.source || '',
      loading: interim,
    });
    if (interim && results.length) paintedInterimResults = true;
    return true;
  };

  try {
    if (q.length < 2 && derived.forced) {
      const res = await fetch(folderListUrl());
      const data = await res.json();
      if (!stillCurrent()) return;
      paintSearchData({
        emails: (data.emails || []).map(em => ({ ...em, folder: folderAtStart })),
        total: data.total || (data.emails || []).length,
        source: 'folder',
        sync: { source: 'folder' },
      }, false);
      return;
    }
    const fullSearchPromise = fetch(searchUrl(false)).then(res => res.json());
    const localSearchPromise = fetch(searchUrl(true)).then(res => res.json());
    try {
      const localData = await localSearchPromise;
      if (!stillCurrent()) return;
      if (!localData.error && (localData.emails || []).length) {
        paintSearchData(localData, true);
      }
    } catch (_) {
      if (!stillCurrent()) return;
    }

    const data = await fullSearchPromise;
    if (!stillCurrent()) return;
    paintSearchData(data, false);
  } catch (e) {
    if (stats) stats.textContent = originalStatsText || 'Search failed';
    try { console.error('[email-search] fetch failed:', e); } catch {}
  } finally {
    _libSearchInFlight = false;
    _setEmailSyncStatus({ loading: false });
    if (stillCurrent() && !(state._libEmails || []).length) _renderGrid();
    const openReader = document.querySelector('#email-lib-grid .email-card-expanded');
    if (openReader && stats && /searching/i.test(stats.textContent || '')) {
      const count = state._libTotal || (state._libEmails || []).length;
      stats.textContent = `${count} cached match${count === 1 ? '' : 'es'}`;
    }
  }
}

const _EMAIL_FILTER_ICONS = {
  'all':           icon('funnel', { size: 13 }),
  'unread':        icon('incognito', { size: 13 }),
  'favorites':     icon('star', { size: 13, fill: true }),
  'undone':        icon('square', { size: 13 }),
  'reminders':     icon('bell-dot', { size: 13 }),
  'unanswered':    icon('reply', { size: 13 }),
  'pending_30d':   icon('hourglass', { size: 13 }),
  'stale_30d':     icon('calendar-x', { size: 13 }),
  'tag:urgent':    icon('triangle-alert', { size: 13 }),
  'tag:reply-soon':icon('reply', { size: 13 }),
  'tag:action-needed': icon('circle-alert', { size: 13 }),
  'tag:calendar':  icon('calendar', { size: 13 }),
  'tag:spam':      icon('slash', { size: 13 }),
};

function _filterIcon(value) {
  return _EMAIL_FILTER_ICONS[value] || _EMAIL_FILTER_ICONS['all'];
}

export function _renderFilterPickerCurrent() {
  const sel = document.getElementById('email-lib-filter');
  const btn = document.getElementById('email-filter-btn');
  if (!sel || !btn) return;
  const value = sel.value || 'all';
  const opt = sel.querySelector(`option[value="${CSS.escape(value)}"]`);
  const label = opt ? opt.textContent : value;
  const iconWrap = btn.querySelector('.email-filter-icon');
  const labelEl = btn.querySelector('.email-filter-label');
  if (iconWrap) iconWrap.innerHTML = _filterIcon(value);
  if (labelEl) labelEl.textContent = label;
}

export function _initFilterPicker() {
  const sel = document.getElementById('email-lib-filter');
  const picker = document.getElementById('email-filter-picker');
  const btn = document.getElementById('email-filter-btn');
  const menu = document.getElementById('email-filter-menu');
  if (!sel || !picker || !btn || !menu || picker._wired) return;
  picker._wired = true;

  const buildMenu = () => {
    const items = [];
    for (const child of sel.children) {
      if (child.tagName === 'OPTGROUP') {
        items.push({ group: child.label });
        for (const o of child.children) {
          items.push({ value: o.value, label: o.textContent, group: child.label });
        }
      } else if (child.tagName === 'OPTION') {
        items.push({ value: child.value, label: child.textContent });
      }
    }
    menu.innerHTML = '<div class="email-filter-menu-title">Filter by...</div>' + items.map(it => {
      if (!it.value) {
        return `<div class="email-filter-group">${it.group}</div>`;
      }
      return `<button type="button" role="option" class="email-filter-item" data-value="${it.value}">
        <span class="email-filter-item-icon">${_filterIcon(it.value)}</span>
        <span class="email-filter-item-label">${it.label}</span>
      </button>`;
    }).join('');

  };
  buildMenu();

  let dismiss = () => {};
  const finishClose = () => {
    menu.hidden = true;
    btn.setAttribute('aria-expanded', 'false');
    dismiss = () => {};
  };
  const open = () => {
    const folderMenu = document.getElementById('email-folder-menu');
    const folderBtn = document.getElementById('email-folder-btn');
    folderMenu?._dismiss?.();
    if (folderMenu && !folderMenu.hidden) folderMenu.hidden = true;
    if (folderBtn) folderBtn.setAttribute('aria-expanded', 'false');
    buildMenu();
    menu.hidden = false;
    btn.setAttribute('aria-expanded', 'true');
    dismiss = bindMenuDismiss(menu, finishClose, e => !picker.contains(e.target));
  };
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (menu.hidden) open(); else dismiss();
  });
  menu.addEventListener('click', (e) => {
    const item = e.target.closest('.email-filter-item');
    if (!item) return;
    sel.value = item.dataset.value;
    sel.dispatchEvent(new Event('change', { bubbles: true }));
    dismiss();
  });
  document.addEventListener('click', (e) => {
    if (!menu.hidden && !picker.contains(e.target)) dismiss();
  }, { signal: _libSignal() });
  _renderFilterPickerCurrent();
}
