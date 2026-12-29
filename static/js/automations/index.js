/** Automations module: scheduled prompts, research, actions.  modal, list, selection, kebab, polling, public API.
 * Polls 10 s while busy, 60 s idle, none when hidden. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import * as spinnerModule from '../ui/widgets/spinner.js';
import { friendlyError, emptyHtml, errorHtml } from '../ui/widgets/panelStates.js';
import { buildToolWindow, focusIntoWindow } from '../ui/window/shell.js';
import { enhanceTabStrip, fitTabRow } from '../ui/widgets/libraryChrome.js';
import { topPortalZ, isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { bindMenuDismiss, dismissOrRemove, registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { getSettings } from '../ui/boot/appConfig.js';
import { isMinimized as modalIsMinimized, restore as modalRestore } from '../ui/window/modalManager.js';
import { orderActionMenuItems, actionMenuRank, SELECT_ICON } from '../ui/widgets/actionMenuOrder.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { registerContextMenu } from '../ui/widgets/contextMenu.js';
import { createSelectMode } from '../ui/widgets/selectMode.js';
import * as api from './api.js';
import * as actions from './actions.js';
import { undoToast } from '../data/trash.js';
import { fmtTime } from '../ui/widgets/fmtTime.js';
import { registerToastReplay } from '../ui/widgets/toastCenter.js';
import { allowed as privilegeAllowed } from '../ui/boot/privileges.js';
import { S, nav, setAutomations } from './state.js';
import {
  cadenceHtml, esc, icon, ICON, automationIcon, automationState, matchesStatusFilter, categoryFor, CATEGORIES, facetCounts, sameTag, searchText,
  triggerSentence, relTime, runStatusIcon, idleSummary, needsApproval,
  RUN_STATUS_LABELS, STATE_LABELS, healthText,
} from './util.js';
import { renderDetail, updateDetail, stateChip, typeLabel, resetDetailCache, focusRun } from './detail.js';
import { renderForm, resetForm, cancelForm, confirmLeave } from './form.js?v=20261027b9';
import { renderQueue, stopQueue } from './queue.js';
import { stopTicker, freezeTickers } from './runs.js';
import { hostDotHtml } from '../models/hostStatus.js';
import { liveWindow } from '../ui/window/liveWindow.js';
import { connected as liveConnected, covers as liveCovers } from '../ui/live.js';
import { registerView, pushView, replaceView, sameView } from '../ui/window/viewHistory.js';
import { placeNear } from '../ui/widgets/placement.js';
import { openHref } from '../ui/boot/lazyModules.js';

const POLL_FAST_MS = 10000;
const POLL_SLOW_MS = 60000;
const SOON_MS = 2500;

let _open = false;
let _pollTimer = null;
let _soonTimer = null;
let _clockTimer = null;
let _observer = null;
let _classObserver = null;
let _escUnreg = null;
let _win = null;
let _tabStrip = null;
let _inflight = null;
let _queued = null;
let _automationBulkBusy = false;
let _pendingFocus = null;
let _rowHtml = new Map();
let _formId = null;
let _initialNav = false;

// ── Data ────────────────────────────────────────────────────────

async function _loadZone() {
  const was = S.zone;
  try {
    const s = await getSettings();
    let device = '';
    try { device = Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch (_) { /* no Intl */ }
    S.zone = String((s && s.automation_timezone) || '').trim() || device || 'UTC';
  } catch (_) {}
  return S.zone !== was;
}

/** Automation time zone (Settings > Automations override, else this device) into S.zone; true when it changed. */
export const loadZone = _loadZone;

async function _loadInfo() {
  try { S.info = await api.formInfo(); } catch (_) {}
}

/** Panel open and visible. */
function _visible() {
  const modal = document.getElementById('automations-modal');
  return !!(_open && isWindowShown(modal));
}

/** Fetch and re-render changes. One at a time; call during fetch gets fresh follow-up. */
function refresh({ soon = false } = {}) {
  if (soon) {
    clearTimeout(_soonTimer);
    _soonTimer = setTimeout(() => { if (_open) refresh(); }, SOON_MS);
  }
  if (_inflight) {
    if (!_queued) _queued = _inflight.then(() => { _queued = null; return refresh(); });
    return _queued;
  }
  _inflight = _doRefresh().finally(() => { _inflight = null; _schedulePoll(); });
  return _inflight;
}

async function _doRefresh() {
  try {
    const [data, , pause] = await Promise.all([
      api.listAutomations(), _loadZone(),
      api.pauseAllState().catch(() => S.pauseAll),
    ]);
    setAutomations(data.automations || []);
    if (pause) S.pauseAll = pause;
    S.loadError = '';
  } catch (e) {
    S.loadError = friendlyError(e, 'Automations could not be loaded.');
    freezeTickers();
  }
  S.loaded = true;
  if (!_open) return;
  if (S.automations.some(t => t.live_state === 'waiting_idle')) {
    try { S.idle = await api.idleState(); } catch (_) {}
  } else {
    S.idle = null;
  }
  _renderChrome();
  if (S.view === 'list') _renderList();
  else if (S.view === 'detail') updateDetail(S.byId.get(S.detailId));
  for (const [id, since] of actions.approving) {
    // Done once approved re-run finished (or never started).
    const t = S.byId.get(id);
    const last = t?.last_run_detail;
    const finished = last && last.status !== 'running' && last.status !== 'queued'
      && new Date(last.started_at || 0).getTime() >= since - 5000;
    if (!t || !t.held_call || finished || Date.now() - since > 120000) actions.approving.delete(id);
  }
  _applyPendingFocus();
}

liveWindow('automations', 'automations', () => {
  if (!_open) return;
  refresh();
}, { root: 'automations-modal' });

function _schedulePoll() {
  clearTimeout(_pollTimer);
  if (!_open) return;
  const busy = S.automations.some(t => ['running', 'queued', 'waiting_idle'].includes(t.live_state)
    || ['running', 'queued'].includes(t.last_run_detail?.status));
  _pollTimer = setTimeout(() => {
    if (_open && !document.hidden && _visible()) refresh(); else _schedulePoll();
  }, busy && _visible() && !liveConnected() ? POLL_FAST_MS : POLL_SLOW_MS);
}

function _onFocus() {
  if (_visible() && !document.hidden) { _syncScheme(); _loadInfo(); refresh(); }
}

/** Light / dark from --bg luminance, so native date pickers match. */
function _syncScheme() {
  const modal = document.getElementById('automations-modal');
  if (!modal) return;
  const probe = document.createElement('span');
  probe.style.color = 'var(--bg)';
  modal.appendChild(probe);
  const m = /(\d+)\D+(\d+)\D+(\d+)/.exec(getComputedStyle(probe).color || '');
  probe.remove();
  if (!m) return;
  const lum = (0.2126 * m[1] + 0.7152 * m[2] + 0.0722 * m[3]) / 255;
  modal.dataset.scheme = lum > 0.5 ? 'light' : 'dark';
}

// ── Chrome: count, banner, idle note, clock ─────────────────────

function _attentionText() {
  const approvals = S.automations.filter(needsApproval).length;
  const failed = S.automations.filter(t => automationState(t) === 'failed').length;
  const parts = [];
  if (approvals) parts.push(`${approvals} ${STATE_LABELS.approval.toLowerCase()}`);
  if (failed) parts.push(`${failed} ${STATE_LABELS.failed.toLowerCase()}`);
  const overdue = S.automations.filter(t => t?.health?.overdue && t.status === 'active' && automationState(t) !== 'failed').length;
  if (overdue) parts.push(`${overdue} overdue`);
  return parts.join(', ');
}

async function _setPauseAll(paused) {
  try {
    S.pauseAll = await api.setPauseAll(paused);
    try { uiModule.showToast(paused ? 'All automations paused' : 'All automations resumed'); } catch (_) {}
  } catch (e) {
    try { uiModule.showToast(e.message || 'Could not change the pause state'); } catch (_) {}
  }
  _renderChrome();
}

function _renderChrome() {
  const modal = document.getElementById('automations-modal');
  if (!modal) return;
  const count = modal.querySelector('#automations-tab-count');
  const mine = S.automations.filter(t => !t.is_builtin).length;
  if (count) count.textContent = mine ? String(mine) : '';
  const banner = modal.querySelector('#automations-banner');
  if (banner) {
    let html = '';
    const text = _attentionText();
    if (S.pauseAll?.paused) {
      html = `<div class="automations-banner is-paused" role="status">${icon('pause', 12)}<span>All automations are paused. Due runs wait and start once when resumed; Run now still works.</span>
        ${S.pauseAll.can_change ? '<button type="button" class="memory-toolbar-btn" data-banner="resume">Resume all</button>' : ''}</div>`;
    } else if (S.loadError && S.automations.length) {
      html = `<div class="automations-banner is-bad" role="status">${icon('alert', 12)}<span>Couldn't refresh: ${esc(S.loadError)}</span>
        <button type="button" class="memory-toolbar-btn" data-banner="retry">Retry</button></div>`;
    } else if (text && !(S.view === 'list' && S.statusFilter === 'attention')) {
      html = `<div class="automations-banner is-bad" role="status">${icon('alert', 12)}<span>Needs attention: ${esc(text)}</span>
        <button type="button" class="memory-toolbar-btn" data-banner="attention">Show</button></div>`;
    }
    if (banner.innerHTML !== html) banner.innerHTML = html;
  }
  const idle = modal.querySelector('#automations-idle-note');
  if (idle) {
    const text = idleSummary(S.idle);
    idle.hidden = !text;
    idle.textContent = text;
  }
  _tickClock();
}

function _tickClock() {
  const el = document.getElementById('automations-zone-clock');
  if (!el) return;
  el.textContent = `Times in ${S.zone} · now ${fmtTime(new Date(), { timeZone: S.zone })}`;
}

// ── List view ───────────────────────────────────────────────────

const SORTS = [['next', 'Next run'], ['name', 'Name'], ['state', 'State']];
const FILTERS = [['all', 'All'], ['active', 'Active'], ['paused', 'Paused'], ['done', 'Done'], ['attention', 'Needs attention']];

function showList({ focusId = null } = {}) {
  const leaving = S.view;
  resetForm();
  const from = S.detailId;
  S.view = 'list';
  S.detailId = null;
  _setTab('list');
  const body = _body();
  if (!body) return;
  _rowHtml = new Map();
  body.innerHTML = `
    <div class="admin-card automations-pane automations-list-pane">
      <div class="automations-toolbar">
        <div class="automations-chip-strip">
          <div class="automations-chips" id="automations-filter-chips" role="group" aria-label="Filter automations"></div>
          <div class="automations-chips" id="automations-facet-chips" role="group" aria-label="Filter by category or tag"></div>
        </div>
        <div class="automations-toolbar-row">
          <input type="text" id="automations-search" class="memory-search-input" placeholder="Search…" title="Search name, prompt, tags" value="${esc(S.search)}" aria-label="Search automations by name, prompt or tag" />
          <select class="memory-sort-select" id="automations-sort" aria-label="Sort automations">
            ${SORTS.map(([v, l]) => `<option value="${v}"${v === S.sort ? ' selected' : ''}>${l}</option>`).join('')}
          </select>
          <button type="button" class="memory-toolbar-btn" id="automations-select-btn" title="Select several automations">${autoSelect.isActive() ? 'Cancel' : 'Select'}</button>
        </div>
      </div>
      <div id="automations-bulk-bar" class="memory-bulk-bar${autoSelect.isActive() ? '' : ' hidden'}">
        <label class="memory-bulk-check-all"><input type="checkbox" id="automations-select-all" /> All</label>
        <span id="automations-selected-count" aria-live="polite">0 selected</span>
        <button type="button" id="automations-bulk-pause" class="memory-toolbar-btn" disabled>${icon('pause', 10)}<span>Pause</span></button>
        <button type="button" id="automations-bulk-resume" class="memory-toolbar-btn" disabled>${icon('run', 10)}<span>Resume</span></button>
        <button type="button" id="automations-bulk-delete" class="memory-toolbar-btn danger" disabled>${icon('trash', 10)}<span>Move to Trash</span></button>
      </div>
      <div id="automations-list" class="memory-list automations-scroll">
        <div id="automations-list-state"></div>
        <div id="automations-firstrun"></div>
        <div class="automations-group" data-group="wakeups" hidden>
          <div class="automations-group-head" id="automations-group-wakeups-head" title="Chats the agent continues by itself (one-shot; cancel here, nothing to edit)">Wakeups <span class="automations-group-count"></span></div>
          <div class="automations-group-rows" role="list" aria-labelledby="automations-group-wakeups-head"></div>
        </div>
        <div class="automations-group" data-group="mine">
          <div class="automations-group-head" id="automations-group-mine-head">My automations <span class="automations-group-count"></span></div>
          <div class="automations-group-rows" role="list" aria-labelledby="automations-group-mine-head"></div>
        </div>
        <div class="automations-group" data-group="builtin">
          <button type="button" class="automations-group-head automations-group-toggle" id="automations-group-builtin-head" aria-expanded="false" aria-controls="automations-group-builtin-rows">
            <span class="automation-run-caret">${icon('chevron', 10)}</span><span>Built-in</span> <span class="automations-group-count"></span>
          </button>
          <div class="automations-group-rows" id="automations-group-builtin-rows" role="list" aria-labelledby="automations-group-builtin-head"></div>
        </div>
      </div>
    </div>`;
  fitTabRow(body.querySelector('.automations-chip-strip'), { items: '.memory-cat-chip', moreClass: 'memory-cat-chip', label: 'More filters' });
  body.querySelector('#automations-search').addEventListener('input', (e) => { S.search = e.target.value; _renderList(); });
  body.querySelector('#automations-sort').addEventListener('change', (e) => { S.sort = e.target.value; _renderList(); });
  autoSelect.wire();
  body.querySelector('#automations-bulk-delete').addEventListener('click', _automationBulkDelete);
  body.querySelector('#automations-bulk-pause').addEventListener('click', () => _automationBulkPause(true));
  body.querySelector('#automations-bulk-resume').addEventListener('click', () => _automationBulkPause(false));
  body.querySelector('#automations-filter-chips').addEventListener('click', (e) => {
    const b = e.target.closest('[data-filter], [data-clear-category], [data-scope]');
    if (!b) return;
    if (b.dataset.clearCategory !== undefined) S.category = null;
    else if (b.dataset.scope) S.scope = b.dataset.scope;
    else {
      S.statusFilter = b.dataset.filter;
      if (S.statusFilter === 'attention') S.builtinOpen = true;
    }
    _renderList();
    _renderChrome();
  });
  body.querySelector('#automations-facet-chips').addEventListener('click', (e) => {
    const b = e.target.closest('[data-category], [data-tag]');
    if (!b) return;
    if (b.dataset.category !== undefined) S.category = S.category === b.dataset.category ? null : b.dataset.category;
    else S.tag = sameTag(S.tag, b.dataset.tag) ? null : b.dataset.tag;
    _renderList();
  });
  const list = body.querySelector('#automations-list');
  list.addEventListener('click', _onListClick);
  list.addEventListener('change', _onListChange);
  _renderList();
  import('./wakeups.js').then(m => m.renderWakeups(list.querySelector('[data-group="wakeups"]'))).catch(() => {});
  _renderChrome();
  _automationUpdateBulkCount();
  _syncEscLayer();
  requestAnimationFrame(() => { if (S.view === 'list') list.scrollTop = S.listScroll || 0; });
  _navStep(leaving);
  list.addEventListener('scroll', () => { S.listScroll = list.scrollTop; }, { passive: true });
  const want = focusId || from;
  if (want) requestAnimationFrame(() => _focusRow(want));
}

function _focusRow(id) {
  const row = document.querySelector(`#automations-list .automation-card[data-id="${CSS.escape(id)}"]`);
  if (row) row.focus({ preventScroll: false });
}

/** Automations in scope ('mine' | 'builtin'). */
function _scopeAutomations(scope = S.scope) {
  return S.automations.filter(t => (scope === 'builtin') === !!t.is_builtin);
}

function _visibleAutomations(pool = _scopeAutomations()) {
  const q = S.search.trim().toLowerCase();
  const out = pool.filter(t => {
    if (!matchesStatusFilter(t, S.statusFilter)) return false;
    if (S.category && categoryFor(t) !== S.category) return false;
    if (S.tag && !(t.tags || []).some(x => sameTag(x, S.tag))) return false;
    if (q && !searchText(t).includes(q)) return false;
    return true;
  });
  const nextTs = (t) => {
    const n = t.next_runs?.[0]?.utc || (t.status === 'active' ? t.next_run : null);
    return n ? new Date(n).getTime() : Infinity;
  };
  const rank = { running: 0, waiting: 1, approval: 2, failed: 3, active: 4, paused: 5, done: 6 };
  out.sort((a, b) => {
    if (S.sort === 'name') return (a.name || '').localeCompare(b.name || '');
    if (S.sort === 'state') {
      const d = rank[automationState(a)] - rank[automationState(b)];
      return d || (a.name || '').localeCompare(b.name || '');
    }
    const d = nextTs(a) - nextTs(b);
    if (d) return d;
    return (rank[automationState(a)] - rank[automationState(b)]) || (a.name || '').localeCompare(b.name || '');
  });
  return out;
}

function _renderChips() {
  const bar = document.getElementById('automations-filter-chips');
  if (!bar) return;
  const pool = _scopeAutomations();
  const counts = Object.fromEntries(FILTERS.map(([k]) => [k, pool.filter(t => matchesStatusFilter(t, k)).length]));
  if (S.scope !== 'builtin') counts.attention = S.automations.filter(t => matchesStatusFilter(t, 'attention')).length;
  const builtins = _scopeAutomations('builtin').length;
  if (!builtins && S.scope === 'builtin') S.scope = 'mine';
  let html = builtins ? [['mine', 'Mine', _scopeAutomations('mine').length], ['builtin', 'Built-in', builtins]].map(([k, l, n]) =>
    `<button type="button" class="memory-cat-chip automation-filter-chip automation-scope-chip${S.scope === k ? ' active' : ''}" data-scope="${k}" aria-pressed="${S.scope === k}">${l} <span class="memory-count">${n}</span></button>`).join('')
    + '<span class="automations-chip-sep" aria-hidden="true"></span>' : '';
  html += FILTERS.map(([k, l]) => {
    if (k === 'attention' && !counts[k] && S.statusFilter !== k) return '';
    return `<button type="button" class="memory-cat-chip automation-filter-chip${S.statusFilter === k ? ' active' : ''}${k === 'attention' ? ' is-bad' : ''}" data-filter="${k}" aria-pressed="${S.statusFilter === k}">${l} <span class="memory-count">${counts[k]}</span></button>`;
  }).join('');
  if (bar.innerHTML !== html) bar.innerHTML = html;
  _renderFacetChips();
}

/** Category then tag chips, counted over status filter; picked stays. */
function _renderFacetChips() {
  const bar = document.getElementById('automations-facet-chips');
  if (!bar) return;
  const pool = _scopeAutomations().filter(t => matchesStatusFilter(t, S.statusFilter));
  const cats = facetCounts(pool, categoryFor);
  const tags = facetCounts(pool, t => t.tags || [], { foldCase: true });
  const chip = (attr, value, label, count) => {
    const on = attr === 'category' ? S.category === value : sameTag(S.tag, value);
    return `<button type="button" class="memory-cat-chip automation-filter-chip${on ? ' active' : ''}" data-${attr}="${esc(value)}" aria-pressed="${on}" title="${on ? 'Clear this filter' : `Show only ${esc(label)}`}">${esc(label)} <span class="memory-count">${count}</span>${on ? icon('x', 9) : ''}</button>`;
  };
  const catList = CATEGORIES.filter(c => cats.get(c) || S.category === c);
  if (S.category && !catList.includes(S.category)) catList.push(S.category);
  const tagList = [...tags.keys()].sort((a, b) => (tags.get(b) - tags.get(a)) || a.localeCompare(b));
  if (S.tag && !tagList.some(t => sameTag(t, S.tag))) tagList.unshift(S.tag);
  const html = catList.map(c => chip('category', c, c, cats.get(c) || 0)).join('')
    + tagList.map(t => chip('tag', t, `#${t}`, tags.get(t) || 0)).join('');
  bar.hidden = !html;
  if (bar.innerHTML !== html) bar.innerHTML = html;
}

function _rowHtmlFor(automation) {
  const st = automationState(automation);
  const paused = automation.status === 'paused';
  const done = automation.status === 'completed';
  const next = automation.next_runs?.[0];
  const line2 = [esc(typeLabel(automation)), esc(triggerSentence(automation, S.zone))];
  if (next && automation.status === 'active') {
    line2.push(Date.parse(next.utc) <= Date.now() ? 'due now' : `next ${esc(relTime(next.utc))}`);
  }
  else if (st === 'running') line2.push('running now');
  const h = automation.health;
  if (h && h.runs_total_7 && (h.runs_ok_7 < h.runs_total_7 || h.last_delivery_failed)) {
    line2.push(`<span class="automation-row-health" title="${esc(healthText(h))}">${esc(`${h.runs_ok_7}/${h.runs_total_7} ok`)}${h.last_delivery_failed ? ', delivery failed' : ''}</span>`);
  }
  if (h && h.overdue && automation.status === 'active') line2.push('<span class="automation-row-health" title="No good run through two scheduled runs">overdue</span>');
  else if (h && h.consecutive_failures > 1) line2.push(`<span class="automation-row-health">${h.consecutive_failures} failed in a row</span>`);
  if (automation.created_via === 'agent') line2.push('<span class="automation-row-agent" title="Created by the assistant">by assistant</span>');
  if ((automation.tags || []).length) line2.push(esc(automation.tags.map(t => `#${t}`).join(' ')));
  const last = automation.last_run_detail;
  const health = healthText(automation.health);
  const lastLabel = last && last.status
    ? `Last run: ${RUN_STATUS_LABELS[last.status] || last.status}${last.finished_at || last.started_at ? ', ' + relTime(last.finished_at || last.started_at) : ''}${health ? '. ' + health : ''}` : '';
  const lastIcon = lastLabel
    ? `<span class="automation-row-last" role="img" aria-label="${esc(lastLabel)}" title="${esc(lastLabel)}">${runStatusIcon(last.status, 12)}</span>`
    : '';
  const checked = S.selected.has(automation.id);
  const toggle = done || automation.draft || (paused && !_canStart(automation)) ? '' : `<button type="button" class="memory-item-btn automation-row-toggle" data-row-act="${paused ? 'resume' : 'pause'}" title="${paused ? 'Resume' : 'Pause'}" aria-label="${paused ? 'Resume' : 'Pause'} ${esc(automation.name)}">${icon(paused ? 'run' : 'pause', 12)}</button>`;
  const glyph = automation.automation_type === 'action' ? automationIcon(automation) : '';
  return `
    ${autoSelect.isActive() ? `<input type="checkbox" class="memory-select-cb" data-select="${esc(automation.id)}"${checked ? ' checked' : ''} aria-label="Select ${esc(automation.name)}">` : ''}
    <div class="automation-row-main">
      <div class="automation-row-line1">
        ${glyph}
        <span class="memory-item-title automation-row-name">${esc(automation.name)}</span>
        ${automation.host_problem ? hostDotHtml(automation.host_fallback && automation.host_problem.state === 'down'
    ? { ...automation.host_problem, text: `${automation.host_problem.text || 'Host down'}; runs use ${String(automation.host_fallback).split('/').pop()}` }
    : automation.host_problem) : ''}
        ${automation.automation_type === 'action' ? (automation.uses_model
    ? '<span class="automation-chip automation-chip-muted" title="Built-in action that runs an AI model">Agent</span>'
    : '<span class="automation-chip automation-chip-muted" title="Built-in script: no AI model">Script</span>') : ''}
        ${lastIcon}
        ${stateChip(automation)}
      </div>
      <div class="automation-row-line2">${line2.join(' · ')}</div>
    </div>
    ${cadenceHtml(automation)}
    <div class="memory-item-actions automation-row-actions">
      ${toggle}
      <button type="button" class="memory-item-btn" data-row-act="menu" title="More actions" aria-label="More actions" aria-haspopup="menu">${icon('kebab', 14)}</button>
    </div>`;
}

/** Rows under category headers when multi-category, no chip picked. */
function _withCategoryHeaders(automations) {
  if (S.category) return automations;
  const cats = new Set(automations.map(categoryFor));
  if (cats.size < 2) return automations;
  const order = (c) => { const i = CATEGORIES.indexOf(c); return i < 0 ? CATEGORIES.length : i; };
  const sorted = automations.map((t, i) => [t, i]).sort((a, b) => (order(categoryFor(a[0])) - order(categoryFor(b[0]))) || a[1] - b[1]).map(x => x[0]);
  const out = [];
  let last = null;
  for (const t of sorted) {
    const c = categoryFor(t);
    if (c !== last) { out.push({ header: c, count: sorted.filter(x => categoryFor(x) === c).length }); last = c; }
    out.push(t);
  }
  return out;
}

function _renderRows(container, automations) {
  const existing = new Map([...container.querySelectorAll(':scope > .automation-card')].map(el => [el.dataset.id, el]));
  const headers = new Map([...container.querySelectorAll(':scope > .automations-cat-header')].map(el => [el.dataset.cat, el]));
  const seen = new Set();
  const seenHeaders = new Set();
  let prev = null;
  for (const automation of _withCategoryHeaders(automations)) {
    if (automation.header) {
      let h = headers.get(automation.header);
      if (!h) {
        h = document.createElement('div');
        h.className = 'automations-cat-header';
        h.dataset.cat = automation.header;
        h.setAttribute('role', 'listitem');
        const hd = document.createElement('span');
        hd.setAttribute('role', 'heading');
        hd.setAttribute('aria-level', '4');
        h.appendChild(hd);
      }
      const text = `${automation.header} (${automation.count})`;
      const hd = h.firstElementChild;
      if (hd.textContent !== text) hd.textContent = text;
      const wantH = prev ? prev.nextSibling : container.firstChild;
      if (wantH !== h) container.insertBefore(h, wantH);
      prev = h;
      seenHeaders.add(automation.header);
      continue;
    }
    const html = _rowHtmlFor(automation);
    let el = existing.get(automation.id);
    if (!el) {
      el = document.createElement('div');
      el.className = 'memory-item automation-card automation-row';
      el.dataset.id = automation.id;
      el.setAttribute('role', 'listitem');
      el.tabIndex = 0;
    }
    if (_rowHtml.get(automation.id) !== html || !el.innerHTML) {
      el.innerHTML = html;
      _rowHtml.set(automation.id, html);
    }
    el.setAttribute('aria-label', `${automation.name}, ${STATE_LABELS[automationState(automation)]}. Enter opens it.`);
    el.classList.toggle('automation-paused', automation.status === 'paused');
    el.classList.toggle('selected', S.selected.has(automation.id));
    const want = prev ? prev.nextSibling : container.firstChild;
    if (want !== el) container.insertBefore(el, want);
    prev = el;
    seen.add(automation.id);
  }
  for (const [id, el] of existing) if (!seen.has(id)) { el.remove(); _rowHtml.delete(id); }
  for (const [cat, el] of headers) if (!seenHeaders.has(cat)) el.remove();
}

function _firstRunHtml() {
  return `
    <div class="automations-firstrun-card" role="region" aria-label="Start an automation">
      <div class="automation-section-title">Start your first automation</div>
      <div class="automation-form-help">Automations run a prompt for you later or on a schedule, and deliver the answer where you want it. Pick a starting point and adjust it before saving.</div>
      <div class="automations-firstrun-btns">
        ${NEW_KINDS.filter(k => k.kind !== 'assistant' || !_assistantHidden()).map(k =>
    `<button type="button" class="memory-toolbar-btn${k.kind === 'template' ? ' active' : ''}" data-list-act="${k.kind}">${icon(k.icon, 11)}<span>${esc(k.label)}</span></button>`).join('')}
      </div>
    </div>`;
}

function _renderList() {
  const list = document.getElementById('automations-list');
  if (!list) return;
  _renderChips();
  const stateBox = list.querySelector('#automations-list-state');
  const firstrun = list.querySelector('#automations-firstrun');
  const mineGroup = list.querySelector('[data-group="mine"]');
  const builtinGroup = list.querySelector('[data-group="builtin"]');
  const setState = (html) => { if (stateBox.innerHTML !== html) stateBox.innerHTML = html; };
  if (!S.automations.length) {
    mineGroup.hidden = true; builtinGroup.hidden = true;
    if (!S.loaded) {
      if (!stateBox.querySelector('.lib-loading-row')) { stateBox.innerHTML = ''; stateBox.appendChild(spinnerModule.createLoadingRow('Loading…')); }
      firstrun.innerHTML = '';
    } else if (S.loadError) {
      setState(errorHtml({ text: S.loadError, className: 'automations-empty', action: { label: 'Retry', data: { listAct: 'retry' } } }));
      firstrun.innerHTML = '';
    } else {
      setState('');
      if (!firstrun.innerHTML) firstrun.innerHTML = _firstRunHtml();
    }
    return;
  }
  const own = S.automations.filter(t => !t.is_builtin);
  const filtering = S.statusFilter !== 'all' || !!S.search.trim() || !!S.category || !!S.tag;
  const scopeBuiltin = S.scope === 'builtin';
  if (!scopeBuiltin && !own.length && !filtering) { if (!firstrun.innerHTML) firstrun.innerHTML = _firstRunHtml(); } else firstrun.innerHTML = '';
  const mine = scopeBuiltin ? [] : _visibleAutomations(own);
  const builtin = _visibleAutomations(_scopeAutomations('builtin'));
  if (!mine.length && !builtin.length) {
    mineGroup.hidden = true; builtinGroup.hidden = true;
    setState(filtering ? emptyHtml({ icon: 'search', text: 'No automations match these filters.', className: 'automations-empty',
      action: { label: 'Show all', data: { listAct: 'clear' } } }) : '');
    return;
  }
  const attention = S.statusFilter === 'attention';
  setState(!scopeBuiltin && !mine.length && filtering && !(attention && builtin.length) ? emptyHtml({ icon: 'search', text: 'None of your automations match these filters.',
    className: 'automations-empty', action: { label: 'Show all', data: { listAct: 'clear' } } }) : '');
  mineGroup.hidden = !mine.length;
  mineGroup.querySelector('.automations-group-count').textContent = mine.length ? `(${mine.length})` : '';
  _renderRows(mineGroup.querySelector('.automations-group-rows'), mine);
  builtinGroup.hidden = !builtin.length;
  const open = scopeBuiltin || !!S.builtinOpen;
  const toggle = builtinGroup.querySelector('.automations-group-toggle');
  toggle.hidden = scopeBuiltin;
  toggle.setAttribute('aria-expanded', String(open));
  builtinGroup.classList.toggle('expanded', open);
  builtinGroup.querySelector('.automations-group-count').textContent = `(${builtin.length})`;
  const rows = builtinGroup.querySelector('.automations-group-rows');
  rows.hidden = !open;
  _renderRows(rows, open ? builtin : []);
}

const NEW_KINDS = [
  { kind: 'template', label: 'From a template', icon: 'sparkle', title: 'Pick a ready-made starter, answer its few questions, then open it in the form or continue with the assistant' },
  { kind: 'assistant', label: 'With the assistant', icon: 'chat', title: 'Describe it; the assistant asks the rest in a chat and saves it (its card has Open, Edit and Undo)' },
  { kind: 'blank', label: 'Blank form', icon: 'edit', title: 'Fill in the form yourself' },
];

/** Wizard hidden in Settings > Set up > Wizards. */
function _assistantHidden() {
  try { return !!window.chatWizard?.wizardHidden?.('automation'); } catch (_) { return false; }
}

function _startNew(kind) {
  if (kind === 'template') return _guarded(_openStarters);
  if (kind === 'assistant') return _guarded(() => _openStarters({ galleryStart: 'describe' }));
  return _guarded(() => showForm(null, { from: 'list' }));
}

function _newMenuItems() {
  return NEW_KINDS.filter(k => k.kind !== 'assistant' || !_assistantHidden()).map(k => ({
    label: k.label, icon: ICON[k.icon], title: k.title, data: { newKind: k.kind }, action: () => _startNew(k.kind),
  }));
}

/** Subbar "More" menu. */
function _moreMenuItems() {
  const items = [];
  const st = S.pauseAll;
  if (st && st.can_change) {
    items.push({ label: st.paused ? 'Resume all' : 'Pause all', icon: ICON[st.paused ? 'run' : 'pause'],
      title: st.paused ? 'Resume all automations' : 'Pause all automations (running ones finish)',
      data: { subbarAct: 'pause' }, action: () => _setPauseAll(!st.paused) });
  }
  if (S.automations.some(t => !t.is_builtin)) {
    items.push({ label: 'Review for updates', icon: ICON.sparkle, data: { subbarAct: 'review' },
      title: 'Propose updated versions that use the current tools (nothing changes until you save)', action: _openReview });
  }
  items.push({ label: 'Automation settings', icon: ICON.gear, data: { subbarAct: 'settings' }, action: _openAutomationSettings });
  return items;
}

async function _openReview() {
  try {
    const mod = await import('../agent/reviewUpdates.js?v=20261027b9');
    await mod.openReviewUpdates('automations');
  } catch (e) {
    console.warn('review for updates failed', e);
  }
}

async function _openStarters(extra = {}) {
  const mod = await import('../settings/wizards/wizardRunner.js');
  await mod.openWizard('automation', {
    ...extra,
    onSetup: (tab) => nav.openSettings(tab),
    onStarterForm: (draft) => showForm(draft, { from: 'list' }),
    beforeChat: () => closeAutomations(),
  });
}

async function _onListClick(e) {
  if (e.target.closest('.automations-group-toggle')) {
    S.builtinOpen = !S.builtinOpen;
    _renderList();
    return;
  }
  const listAct = e.target.closest('[data-list-act]')?.dataset.listAct;
  if (listAct === 'retry') { refresh(); return; }
  if (listAct === 'blank' || listAct === 'template' || listAct === 'assistant') { _startNew(listAct); return; }
  if (listAct === 'clear') { S.statusFilter = 'all'; S.category = null; S.tag = null; S.search = ''; showList(); return; }
  const row = e.target.closest('.automation-card');
  if (!row) return;
  const automation = S.byId.get(row.dataset.id);
  if (!automation) return;
  const cadence = e.target.closest('[data-cadence]')?.dataset.cadence;
  if (cadence) { if (cadence !== automation.cadence) actions.setCadence(automation.id, cadence); return; }
  const act = e.target.closest('[data-row-act]')?.dataset.rowAct;
  if (act === 'menu') { _showAutomationDropdown(e.target.closest('[data-row-act]'), automationMenuItems(automation)); return; }
  if (act === 'pause') { actions.setPaused(automation.id, true); return; }
  if (act === 'resume') { actions.setPaused(automation.id, false); return; }
  if (e.target.closest('.memory-select-cb')) return;
  if (autoSelect.isActive()) {
    autoSelect.toggleId(automation.id);
    _renderList();
    return;
  }
  showDetail(automation.id);
}

/**
 * Enter / Space on focused row opens it.
 * Capture phase on window: beats app's Space minimize shortcut.
 */
function _onListKey(e) {
  if (e.key !== 'Enter' && e.key !== ' ') return;
  const row = e.target?.closest?.('#automations-modal #automations-list .automation-card');
  if (!row || e.target !== row) return;
  e.preventDefault();
  e.stopImmediatePropagation();
  const automation = S.byId.get(row.dataset.id);
  if (!automation) return;
  if (autoSelect.isActive()) {
    autoSelect.toggleId(automation.id);
    _renderList();
    return;
  }
  showDetail(automation.id);
}

function _onListChange(e) {
  const cb = e.target.closest('.memory-select-cb');
  if (!cb) return;
  autoSelect.toggleId(cb.dataset.select, cb.checked);
  _renderList();
}

/** User may start automation (needs_privilege); server refuses too. */
function _canStart(automation) {
  return !automation.needs_privilege || privilegeAllowed(automation.needs_privilege);
}

/** Standard per-automation menu entries. */
function automationMenuItems(automation, { inDetail = false } = {}) {
  const items = [];
  const done = automation.status === 'completed';
  if (!inDetail) {
    items.push({ label: 'Open', icon: ICON.chevron, action: () => showDetail(automation.id) });
    if (!done && !automation.draft && !automation.retired && _canStart(automation)) items.push({ label: 'Run now', icon: ICON.bolt, action: () => actions.runNow(automation.id) });
    items.push({ label: 'Edit', icon: ICON.edit, action: () => showForm(automation, { from: 'list' }) });
    if (automation.status === 'active') items.push({ label: 'Pause', icon: ICON.pause, action: () => actions.setPaused(automation.id, true) });
    else if (automation.status === 'paused' && !automation.draft && !automation.retired && _canStart(automation)) items.push({ label: 'Resume', icon: ICON.run, action: () => actions.setPaused(automation.id, false) });
    if (automation.session_id) items.push({ label: 'Open chat', icon: ICON.chat, action: () => actions.openInChat(automation) });
    items.push({
      label: 'Select',
      icon: SELECT_ICON,
      action: () => autoSelect.enterWith(automation.id),
    });
  }
  if (automationState(automation) === 'failed') items.push({ label: 'Dismiss failure', icon: ICON.check, action: () => actions.dismissFailure(automation.id) });
  if (automation.alerts?.mute) items.push({ label: 'Unmute failure alerts', icon: 'bell', action: () => actions.muteAlerts(automation.id, 'off') });
  else if (!automation.draft) {
    items.push({ label: 'Mute alerts until it works again', icon: 'bell', action: () => actions.muteAlerts(automation.id, 'success') });
    items.push({ label: 'Mute alerts for a day', icon: 'bell', action: () => actions.muteAlerts(automation.id, 'until', 1) });
    items.push({ label: 'Mute alerts for a week', icon: 'bell', action: () => actions.muteAlerts(automation.id, 'until', 7) });
  }
  if (!automation.is_builtin) items.push({ label: 'Duplicate', icon: ICON.copy, action: () => _guarded(() => actions.duplicate(automation)) });
  if (automation.is_builtin && automation.is_modified) items.push({ label: 'Revert to default', icon: ICON.revert, action: () => actions.revert(automation.id) });
  const cache = actions.cacheLabel(automation);
  if (cache) items.push({ label: 'Clear cache', icon: ICON.broom, action: () => actions.clearCache(automation.id, cache) });
  items.push({ label: 'Move to Trash', icon: ICON.trash, action: () => actions.remove(automation.id), danger: true });
  return items;
}

// ── Multi-select ────────────────────────────────────────────────

const autoSelect = createSelectMode({
  selected: S.selected,
  bar: 'automations-bulk-bar',
  button: 'automations-select-btn',
  selectAll: 'automations-select-all',
  count: 'automations-selected-count',
  actions: ['automations-bulk-delete', 'automations-bulk-pause', 'automations-bulk-resume'],
  busy: () => _automationBulkBusy,
  visibleIds: () => _visibleAutomations().map(t => t.id),
  rerender: () => { _rowHtml = new Map(); _renderList(); },
  cards: { selector: '.automation-card[data-id]', id: card => card.dataset.id },
});
function _automationUpdateBulkCount() { autoSelect.sync(); }

async function _bulk(ids, fn, verb, { quiet = false } = {}) {
  _automationBulkBusy = true;
  _automationUpdateBulkCount();
  const count = document.getElementById('automations-selected-count');
  let done = 0;
  const results = await Promise.allSettled(ids.map(async (id) => {
    try { await fn(id); } finally { done += 1; if (count) count.textContent = `${verb} ${done}/${ids.length}…`; }
  }));
  _automationBulkBusy = false;
  const failed = results.filter(r => r.status === 'rejected');
  if (!quiet) {
    if (failed.length) uiModule.showError(`${failed.length} of ${ids.length} failed: ${failed[0].reason?.message || ''}`);
    else uiModule.showToast(`${verb} ${ids.length} automation${ids.length === 1 ? '' : 's'}`);
  }
  autoSelect.exit();
  await refresh();
  return failed;
}

async function _automationBulkDelete() {
  const ids = [...S.selected];
  if (!ids.length || _automationBulkBusy) return;
  const undo = [];
  let source = 'automations';
  const failed = await _bulk(ids, async (id) => {
    const out = await api.deleteAutomation(id);
    if (out?.undo) { undo.push(out.undo.id); source = out.undo.source; }
  }, 'Moved to the Trash:', { quiet: true });
  const why = failed.length ? `; ${failed.length} failed: ${failed[0].reason?.message || ''}` : '';
  const moved = ids.length - failed.length;
  const msg = `Moved ${moved} automation${moved === 1 ? '' : 's'} to the Trash${why}`;
  if (undo.length) undoToast(msg, source, undo, { onRestored: () => refresh() });
  else if (failed.length) uiModule.showError(`${failed.length} of ${ids.length} failed: ${failed[0].reason?.message || ''}`);
  else uiModule.showToast(msg);
}

async function _automationBulkPause(pause) {
  const ids = [...S.selected].filter(id => {
    const t = S.byId.get(id);
    return t && t.status === (pause ? 'active' : 'paused') && (pause || _canStart(t));
  });
  if (!ids.length) { uiModule.showToast(`Nothing to ${pause ? 'pause' : 'resume'} in the selection`); return; }
  if (_automationBulkBusy) return;
  await _bulk(ids, pause ? api.pauseAutomation : api.resumeAutomation, pause ? 'Paused' : 'Resumed');
}

// ── Shared kebab dropdown ───────────────────────────────────────

function _showAutomationDropdown(anchor, items) {
  const existing = document.querySelector('.automation-dropdown');
  if (existing && existing._anchor === anchor) {
    if (typeof existing._dismiss === 'function') existing._dismiss();
    else existing.remove();
    return;
  }
  document.querySelectorAll('.automation-dropdown').forEach(d => {
    if (typeof d._dismiss === 'function') d._dismiss();
    else dismissOrRemove(d);
  });
  const dd = document.createElement('div');
  dd.className = 'dropdown session-dropdown-menu automation-dropdown';
  dd.setAttribute('role', 'menu');
  dd._anchor = anchor;
  dd.style.cssText = `position:fixed;display:block;z-index:${topPortalZ()};`;
  let addedActionDivider = false;
  orderActionMenuItems(items).forEach((item, index) => {
    if (!addedActionDivider && index > 0 && actionMenuRank(item) >= 700) {
      const divider = document.createElement('div');
      divider.className = 'dropdown-divider';
      divider.setAttribute('role', 'separator');
      dd.appendChild(divider);
      addedActionDivider = true;
    }
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.setAttribute('role', 'menuitem');
    btn.className = 'dropdown-item-compact' + (item.danger ? ' dropdown-item-danger' : '');
    if (item.data) Object.assign(btn.dataset, item.data);
    if (item.title) btn.title = item.title;
    btn.innerHTML = item.icon
      ? `${drawIcon(item.icon, { size: 13 })}<span>${esc(item.label)}</span>`
      : `<span>${esc(item.label)}</span>`;
    btn.addEventListener('click', (e) => { e.stopPropagation(); close(); item.action(); });
    dd.appendChild(btn);
  });
  dd.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    e.preventDefault();
    const btns = [...dd.querySelectorAll('button')];
    const i = btns.indexOf(document.activeElement);
    btns[(i + (e.key === 'ArrowDown' ? 1 : btns.length - 1)) % btns.length]?.focus();
  });
  document.body.appendChild(dd);
  dd.style.zIndex = String(topPortalZ());
  placeNear(anchor, dd, { align: 'end' });
  anchor.setAttribute('aria-expanded', 'true');
  const openedAt = performance.now();
  const close = bindMenuDismiss(dd, () => {
    dd.remove();
    anchor.setAttribute('aria-expanded', 'false');
    if (dd.contains(document.activeElement) || document.activeElement === document.body) {
      if (anchor.isConnected) anchor.focus();
    }
  }, (ev) => {
    if (performance.now() - openedAt < 250) return false;
    return !dd.contains(ev.target);
  });
  dd._dismiss = () => { close(); };
  setTimeout(() => { if (dd.isConnected) dd.style.display = 'block'; }, 0);
  dd.querySelector('button')?.focus({ preventScroll: true });
}

const _menuSvg = (name) => drawIcon(name, { size: 14 });
registerContextMenu('#automations-modal #automations-list .automation-card', (row) => {
  const automation = S.byId.get(row.dataset.id);
  if (!automation) return [];
  return automationMenuItems(automation).map(item => ({ ...item, icon: item.icon ? _menuSvg(item.icon) : '' }));
}, { order: true, skip: () => autoSelect.isActive() });

// ── Views / navigation ──────────────────────────────────────────

function _body() { return document.querySelector('#automations-modal .modal-body'); }

function _setTab(tab) {
  document.querySelectorAll('#automations-modal .automations-tab').forEach(b => {
    const on = b.dataset.tab === tab;
    b.classList.toggle('active', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
    b.tabIndex = on ? 0 : -1;
  });
  _tabStrip?.sync();
}

/** Run `fn` unless user keeps unsaved form. */
async function _guarded(fn) {
  if (S.view === 'form' && !(await confirmLeave())) return false;
  fn();
  return true;
}

function showDetail(id) {
  if (!id) return;
  const leaving = S.view;
  resetForm();
  S.view = 'detail';
  _setTab('list');
  renderDetail(id);
  _renderChrome();
  _syncEscLayer();
  _navStep(leaving);
  requestAnimationFrame(() => document.querySelector('#automations-modal .automations-detail-name')?.focus({ preventScroll: true }));
}

function showForm(automation, opts = {}) {
  const leaving = S.view;
  S.view = 'form';
  _formId = automation?.id || null;
  _setTab('list');
  renderForm(automation, opts);
  _syncEscLayer();
  _navStep(leaving);
}

function showQueue() {
  const leaving = S.view;
  resetForm();
  S.view = 'queue';
  S.detailId = null;
  _setTab('queue');
  renderQueue(_body());
  _renderChrome();
  _syncEscLayer();
  _navStep(leaving);
}

function _viewState() {
  if (S.view === 'detail') return S.detailId ? { view: 'detail', id: S.detailId } : null;
  if (S.view === 'form') return { view: 'form', id: _formId };
  if (S.view === 'queue') return { view: S.view };
  return null;
}

function _navStep(leaving) {
  if (!_open) return;
  const st = _viewState();
  if (_initialNav || (leaving === 'form' && S.view !== 'form')) replaceView('automations', st);
  else pushView('automations', st);
}

function _restoreView(st) {
  if (!_open || !document.getElementById('automations-modal')) return false;
  if (sameView(_viewState(), st)) return false;
  const v = st?.view || 'list';
  if ((v === 'detail' || v === 'form') && !S.byId.has(st.id)) return false;
  return _guarded(() => {
    if (v === 'detail') showDetail(st.id);
    else if (v === 'form') showForm(S.byId.get(st.id), { from: 'detail' });
    else if (v === 'queue') showQueue();
    else showList();
  });
}
registerView('automations', _restoreView);

/** Automations window visible and on top. */
function _isTopmost() {
  const modal = document.getElementById('automations-modal');
  if (!_visible() || !modal) return false;
  const z = (m) => parseInt(getComputedStyle(m).zIndex, 10) || 0;
  const mine = z(modal);
  return ![...document.querySelectorAll('.modal')].some(m => m !== modal
    && !m.classList.contains('hidden') && getComputedStyle(m).display !== 'none' && z(m) > mine);
}

// Escape: inner views push escMenuStack layer; list / queue let modal close. Layer counts only while visible and
// on top; re-registered on view change.
function _syncEscLayer() {
  const inner = _open && (S.view === 'detail' || S.view === 'form');
  if (inner && !_escUnreg) {
    _escUnreg = registerEscapeLayer(() => {
      _escUnreg = null;
      const a = document.activeElement;
      if (S.view === 'form' && a && a.closest?.('#automations-modal') && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)) {
        a.blur();
        _syncEscLayer();
        return;
      }
      if (S.view === 'form') cancelForm().then(_syncEscLayer);
      else showList();
    }, () => {
      const ok = _open && (S.view === 'detail' || S.view === 'form') && _isTopmost();
      if (!ok) { _escUnreg = null; setTimeout(_syncEscLayer, 0); }
      return ok;
    });
  } else if (!inner && _escUnreg) {
    _escUnreg();
    _escUnreg = null;
  }
}

function _applyPendingFocus() {
  if (!_pendingFocus || !S.loaded) return;
  const f = _pendingFocus;
  _pendingFocus = null;
  if (f.form) { _guarded(() => _openDraftForm(f.form)); return; }
  const automation = f.id ? S.byId.get(f.id) : S.automations.find(t => t && t.action === f.action);
  if (automation) _guarded(() => { showDetail(automation.id); if (f.run) focusRun(f.run); });
}

async function _openDraftForm(d) {
  const seed = d.seed || {};
  let automation = Object.assign({}, seed);
  if (d.targetId) {
    try {
      const cur = await api.getAutomation(d.targetId);
      automation = Object.assign({}, cur);
      (Array.isArray(d.changes) ? d.changes : []).forEach(k => {
        if (k !== 'id' && Object.prototype.hasOwnProperty.call(seed, k)) automation[k] = seed[k];
      });
      automation.id = cur.id;
    } catch (e) {
      uiModule.showError(e.message);
      return;
    }
  }
  showForm(automation, { from: 'list', dirty: !!d.draftId, draftId: d.draftId, draftSessionId: d.sessionId });
}

async function _openAutomationSettings() {
  try {
    const mod = await import('../settings/index.js?v=20261027b9');
    (mod.open || mod.default?.open)?.('automations');
    setTimeout(() => {
      const card = document.getElementById('set-automation-timezone')?.closest('.admin-card');
      card?.scrollIntoView({ block: 'start', behavior: 'smooth' });
    }, 250);
  } catch (e) {
    uiModule.showError('Could not open Settings');
  }
}

async function _openSettingsTab(tab) {
  try {
    const mod = await import('../settings/index.js?v=20261027b9');
    (mod.open || mod.default?.open)?.(tab);
  } catch (_) { uiModule.showError('Could not open Settings'); }
}

Object.assign(nav, {
  showList, showDetail, showForm, showQueue, refresh,
  openSettings: (tab) => (tab === 'automations' ? _openAutomationSettings() : _openSettingsTab(tab)),
  closePanel: () => closeAutomations(),
  menu: (anchor, items) => _showAutomationDropdown(anchor, items),
  automationMenuItems,
  confirmLeave,
});

// ── Modal ───────────────────────────────────────────────────────

export async function openAutomations(focusId, opts) {
  const o = opts || {};
  const modalEl = document.getElementById('automations-modal');
  if (_open && modalEl) {
    if (modalIsMinimized('automations-modal') || modalEl.classList.contains('hidden')) {
      try { modalRestore('automations-modal'); } catch (_) {}
      modalEl.classList.remove('hidden', 'modal-minimized');
    }
    if (o.tab === 'queue') { if (S.view !== 'queue') await _guarded(showQueue); return; }
    if (focusId || o.focusAction || o.filter !== undefined || o.draftForm) {
      if (S.view === 'form' && !(await confirmLeave())) return;
      if (o.filter !== undefined) { S.category = o.filter || null; S.statusFilter = 'all'; if (o.filter) S.builtinOpen = true; }
      if (focusId) _pendingFocus = { id: focusId, run: o.runId || '' };
      else if (o.focusAction) _pendingFocus = { action: o.focusAction };
      else if (o.draftForm) _pendingFocus = { form: o.draftForm };
      if (o.filter !== undefined && !_pendingFocus) showList();
      await refresh();
    }
    return;
  }
  if (o.filter !== undefined) { S.category = o.filter || null; S.statusFilter = 'all'; if (o.filter) S.builtinOpen = true; }
  if (focusId) _pendingFocus = { id: focusId, run: o.runId || '' };
  else if (o.focusAction) _pendingFocus = { action: o.focusAction };
  else if (o.draftForm) _pendingFocus = { form: o.draftForm };
  _teardown();
  // Closing panel must not linger (id collision).
  document.querySelectorAll('#automations-modal').forEach(m => m.remove());
  _open = true;
  _initialNav = true;
  S.view = 'list';
  S.loaded = false;
  autoSelect.exit({ render: false });
  api.resetMeta();
  resetDetailCache();

  const win = buildToolWindow({
    id: 'automations-modal', titleId: 'automations-modal-title', closeId: 'automations-close',
    title: 'Automations', icon: icon('automation', 14), gear: 'automations',
    contentClass: 'automations-modal-content',
    onClose: () => _guarded(closeAutomations),
    body: `
      <div class="lib-tabs automations-tabs">
        <button type="button" class="lib-tab automations-tab active" data-tab="list" id="automations-tab-list" aria-controls="automations-panel-body">
          ${icon('automation', 12)}<span>Automations</span><span id="automations-tab-count" class="memory-count" aria-label="your automations"></span>
        </button>
        <button type="button" class="lib-tab automations-tab" data-tab="queue" id="automations-tab-queue" aria-controls="automations-panel-body" title="Chats queued to run one at a time">
          ${icon('clock', 12)}<span>Queue</span>
        </button>
      </div>
      <div class="automations-subbar">
        <span class="automations-zone" id="automations-zone-clock"></span>
        <button type="button" class="btn btn-primary btn-sm" id="automations-new-btn" aria-haspopup="menu" aria-expanded="false" title="Start from a template, with the assistant, or a blank form">${icon('plus', 11)}<span>New automation</span></button>
        <button type="button" class="memory-toolbar-btn automation-btn-kebab" id="automations-more-btn" aria-haspopup="menu" aria-expanded="false" title="Pause all, review for updates, settings" aria-label="More automation actions">${icon('kebab', 13)}</button>
      </div>
      <div id="automations-banner" class="automations-banner-wrap"></div>
      <div id="automations-idle-note" class="automations-idle-note" hidden></div>
      <div class="modal-body automations-body" id="automations-panel-body" role="tabpanel"></div>`,
  });
  _win = win;
  const modal = win.modal;

  const tabs = modal.querySelector('.automations-tabs');
  tabs.querySelectorAll('.automations-tab').forEach(btn => btn.addEventListener('click', () => {
    if (btn.dataset.tab === 'queue') { if (S.view !== 'queue') _guarded(showQueue); }
    else _guarded(() => showList());
  }));
  _tabStrip = enhanceTabStrip(tabs, { label: 'Automations views' });
  // Focus window so Escape closes it.
  requestAnimationFrame(() => focusIntoWindow(modal));
  const newBtn = modal.querySelector('#automations-new-btn');
  newBtn.addEventListener('click', () => _showAutomationDropdown(newBtn, _newMenuItems()));
  const moreBtn = modal.querySelector('#automations-more-btn');
  moreBtn.addEventListener('click', () => _showAutomationDropdown(moreBtn, _moreMenuItems()));
  modal.querySelector('#automations-banner').addEventListener('click', (e) => {
    const act = e.target.closest('[data-banner]')?.dataset.banner;
    if (act === 'retry') refresh();
    if (act === 'resume') _setPauseAll(false);
    if (act === 'attention') _guarded(() => { S.statusFilter = 'attention'; S.builtinOpen = true; S.category = null; showList(); });
  });
  modal.addEventListener('click', (e) => {
    if (uiModule.isTouchInsideModal()) return;
    if (e.target === modal) _guarded(closeAutomations);
  });
  modal.addEventListener('focusin', () => { if (!_escUnreg) _syncEscLayer(); });

  _observer = new MutationObserver(() => {
    if (!document.getElementById('automations-modal')) _teardown();
  });
  _observer.observe(document.body, { childList: true });
  let wasVisible = true;
  _classObserver = new MutationObserver(() => {
    const vis = _visible();
    if (vis && !wasVisible) { refresh(); _syncEscLayer(); }
    wasVisible = vis;
  });
  _classObserver.observe(modal, { attributes: true, attributeFilter: ['class'] });
  window.addEventListener('focus', _onWindowFocus);
  window.addEventListener('keydown', _onListKey, true);
  document.addEventListener('visibilitychange', _onVisible);

  _syncScheme();
  if (o.tab === 'queue') showQueue(); else showList();
  _tickClock();
  _clockTimer = setInterval(_tickClock, 15000);
  await Promise.all([_loadInfo(), _loadZone()]);
  _tickClock();
  try { await refresh(); } finally { _initialNav = false; }
  _runFirstOpenOnboarding();
}

function _onWindowFocus() { if (!liveConnected()) _onFocus(); }
function _onVisible() { if (!liveCovers()) _onFocus(); else _syncScheme(); }

function _teardown() {
  _open = false;
  _initialNav = false;
  stopQueue();
  clearTimeout(_pollTimer); _pollTimer = null;
  clearTimeout(_soonTimer); _soonTimer = null;
  if (_clockTimer) { clearInterval(_clockTimer); _clockTimer = null; }
  if (_observer) { _observer.disconnect(); _observer = null; }
  if (_classObserver) { _classObserver.disconnect(); _classObserver = null; }
  if (_escUnreg) { _escUnreg(); _escUnreg = null; }
  window.removeEventListener('focus', _onWindowFocus);
  window.removeEventListener('keydown', _onListKey, true);
  document.removeEventListener('visibilitychange', _onVisible);
  stopTicker();
  resetForm();
  document.querySelectorAll('.automation-dropdown').forEach(d => dismissOrRemove(d));
}

export function closeAutomations() {
  const modal = document.getElementById('automations-modal');
  const win = _win;
  _win = null;
  _tabStrip = null;
  _teardown();
  if (!modal) return;
  if (win && win.modal === modal) { win.close(); return; }
  const content = modal.querySelector('.modal-content');
  if (content) {
    content.classList.add('modal-closing');
    content.addEventListener('animationend', () => modal.remove(), { once: true });
    setTimeout(() => { if (modal.parentElement) modal.remove(); }, 250);
  } else {
    modal.remove();
  }
}

/** Open and visible (minimized = closed). */
export function isAutomationsOpen() { return _visible(); }

async function _runFirstOpenOnboarding() {
  try {
    const state = await api.request('/onboarding');
    if (state.opened) return;
    await api.request('/onboarding', { method: 'POST', body: { enabled: false } });
  } catch (e) {
    console.warn('Automations onboarding failed:', e);
  }
}

// ── Notification links (feed reader: notify/feed.js) ────────────

const REVIEW_REPORT_RE = /^#open=library&tab=wiki&page=[^&]+$/;
export function openSystemReview(link) {
  if (typeof link === 'string' && REVIEW_REPORT_RE.test(link)) {
    if (window.libraryModule?.openFromHash) window.libraryModule.openFromHash(link);
    else window.location.hash = link;
    return;
  }
  window.lookoutPane?.openReview?.();
}

registerToastReplay('system-review-open', (args) => { openSystemReview(typeof args?.link === 'string' ? args.link : ''); return true; });

export function openNotificationLink(link) {
  return openHref(typeof link === 'string' ? link : '');
}
registerToastReplay('open-link', (args) => openNotificationLink(typeof args?.link === 'string' ? args.link : ''));

const automationsModule = { openAutomations, closeAutomations, isAutomationsOpen };
export default automationsModule;
window.automationsModule = automationsModule;
