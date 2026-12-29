import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import * as api from './api.js';
import { friendlyError, renderLoading, emptyHtml, errorHtml } from '../ui/widgets/panelStates.js';
import * as actions from './actions.js';
import { S } from './state.js';
import { openAutomations, loadZone } from './index.js?v=20261027b9';
import { registerContextMenu } from '../ui/widgets/contextMenu.js';
import { esc, icon, automationIcon, fmtInZone, relTime, plainText, RUN_STATUS_LABELS, runStatusIcon } from './util.js';
import { parseTime } from '../ui/widgets/fmtTime.js';
import {
  outputHtml, runStatusChip, runMetaHtml, toolFailuresHtml, elapsedHtml, mountSpinners, startTicker, isBadRun, saysWhy, runReasonHtml,
  recordHtml, canUndoWholeRecord,
} from './runs.js';
import { openClearOldRuns } from './clearRuns.js';
import { headlineHtml, runMessagesHtml, hasMessageArea, wireReplies, beforeRender as automsgBefore, afterRender as automsgAfter } from './runMessages.js';
import { timelineSlot, mountTimelines, stepsSummary } from './timeline.js';
import { undoToast } from '../data/trash.js';
import { allowed as privilegeAllowed } from '../ui/boot/privileges.js';
import { debounce } from '../ui/widgets/timing.js';
import Storage from '../ui/boot/storage.js';
import { seenApi, newSinceBar, seenMarkHtml } from '../ui/widgets/newSince.js';
import { CONCEPT } from '../ui/widgets/icons.js';

const SEEN_LIST = 'activity';
const RUN_KEY = (id) => `run:${id}`;
const EVENT_KIND = {
  helper: [CONCEPT.helper, 'Helper'], goal: [CONCEPT.goal, 'Goal'], plan: [CONCEPT.plan, 'Plan'],
  research: [CONCEPT.research, 'Research'], lead_run: ['crown', 'Project lead'],  // rows of earlier versions
  mcp: [CONCEPT.external, 'MCP call'],
  issues: [CONCEPT.external, 'Issue sync'],
};
const EVENT_CHIP = { done: 'success', met: 'success', limit: 'partial', stopped: 'aborted', failed: 'error',
  held: 'needs_approval', conflict: 'partial', skipped: 'aborted' };

let _entries = [];
let _events = [];
let _newIds = new Set();
let _seen = { since: null, count: 0 };
let _sinceBar = null;
let _limit = 40;
let _hasMore = false;
let _filter = 'all';
let _query = '';
let _error = '';
let _loading = false;
let _again = false;
const _renderListSoon = debounce(() => _renderList(), 150);
let _open = new Set();
let _sig = '';
let _audit = null;
const SHOW_SKIPPED_KEY = 'outis-activity-show-skipped';
const GROUPED_KEY = 'outis-activity-grouped';
const _pref = (k) => Storage.getBool(k);
const _setPref = (k, on) => Storage.setBool(k, on);
let _showSkipped = _pref(SHOW_SKIPPED_KEY);
let _grouped = _pref(GROUPED_KEY);
let _skippedCount = 0;
let _skippedClearable = 0;
let _collapsed = new Set();
let _selectMode = false;
let _selected = new Set();
const _pendingDelete = new Map();
const UNDO_MS = 6000;

let _root = null;
let _onLeave = null;
let _follow = null;
const body = () => (_root && _root.isConnected ? _root : null);

const isEvent = (r) => !!r._event;
const isFinished = (r) => !['queued', 'running', 'skipped'].includes(r.status || '');
const isOutput = (r) => isFinished(r) && (r.automation_type === 'llm' || r.automation_type === 'research') && !!String(r.result || '').trim()
  && (r.status === 'success' || r.status === 'partial');
const isFailure = (r) => (isEvent(r) ? r.state === 'failed'
  : (r.status === 'error' || r.status === 'failed' || r.status === 'needs_approval'
    || (Array.isArray(r.tool_failures) && r.tool_failures.length > 0)));
const isNotification = (r) => r.output_target === 'notification';
const isBackground = (r) => r.automation_type === 'action';
const keyOf = (r) => (isEvent(r) ? r.key : RUN_KEY(r.id));
const isNew = (r) => _newIds.has(keyOf(r));
const _at = (r) => (isEvent(r) ? Number(r.at) * 1000 : parseTime(r.finished_at || r.started_at)?.getTime() || 0);

function _matches(r, filter = _filter) {
  if (filter === 'new' && !isNew(r)) return false;
  if (filter === 'chats' && !isEvent(r)) return false;
  if (isEvent(r) && ['outputs', 'notifications', 'background'].includes(filter)) return false;
  if (filter === 'outputs' && !isOutput(r)) return false;
  if (filter === 'failures' && !isFailure(r)) return false;
  if (filter === 'notifications' && !isNotification(r)) return false;
  if (filter === 'background' && !isBackground(r)) return false;
  const q = _query.trim().toLowerCase();
  const text = isEvent(r) ? `${r.title || ''} ${r.detail || ''} ${r.label || ''}` : `${r.automation_name || ''} ${r.result || ''} ${r.error || ''}`;
  if (q && !text.toLowerCase().includes(q)) return false;
  return true;
}

/** Draw Activity into `root`. `filter`: chip to show ('new' = New); `onLeave`: called after a link opens
 *  elsewhere; `follow(href)`: opens an ending's link (Running window's follower). */
export function renderActivity(root, { filter = null, onLeave = null, follow = null } = {}) {
  if (root) _root = root;
  if (filter) _filter = filter;
  _onLeave = onLeave;
  _follow = follow;
  root = body();
  if (!root) return;
  loadZone().then((changed) => { if (changed) _renderList(); });
  root.innerHTML = `
    <div class="admin-card automations-pane automations-activity">
      <div class="memory-toolbar automations-toolbar">
        <div class="automations-chips" id="automations-activity-chips" role="group" aria-label="Filter activity"></div>
        <input type="text" id="automations-activity-search" class="memory-search-input" placeholder="Search activity…" value="${esc(_query)}" aria-label="Search activity" />
      </div>
      <div class="automations-toolbar-row automations-activity-view" role="group" aria-label="Activity view">
        <button type="button" class="memory-toolbar-btn${_showSkipped ? ' active' : ''}" id="automations-activity-skipped" aria-pressed="${_showSkipped}" title="Show runs that had nothing to do">${icon('dash', 10)}<span>Skipped</span></button>
        <button type="button" class="memory-toolbar-btn${_grouped ? ' active' : ''}" id="automations-activity-group" aria-pressed="${_grouped}" title="Group runs by automation">${icon('automation', 10)}<span>Group</span></button>
        <button type="button" class="memory-toolbar-btn${_selectMode ? ' active' : ''}" id="automations-activity-select" aria-pressed="${_selectMode}" title="Select runs to delete">${icon(_selectMode ? 'x' : 'check', 10)}<span>${_selectMode ? 'Cancel' : 'Select'}</span></button>
        <button type="button" class="memory-toolbar-btn" id="automations-activity-clear-old" title="Move old runs of one automation to the Trash (its latest run stays)">${icon('broom', 10)}<span>Clear old runs</span></button>
        <button type="button" class="memory-toolbar-btn" id="automations-audit-btn" title="Health report of every automation (last 7 days): failures, overdue, held approvals, always-quiet ones">${icon('check', 10)}<span>Audit</span></button>
      </div>
      <div class="memory-bulk-bar automations-activity-bulk${_selectMode ? '' : ' hidden'}" id="automations-activity-bulk">
        <label class="memory-bulk-check-all"><input type="checkbox" id="automations-activity-select-all"> All</label>
        <span id="automations-activity-selected-count">0 selected</span>
        <button type="button" class="memory-toolbar-btn danger" id="automations-activity-bulk-delete" disabled>${icon('trash', 10)}<span>Move to Trash</span></button>
        <button type="button" class="memory-toolbar-btn" id="automations-activity-bulk-cancel" title="Cancel" aria-label="Cancel selecting">${icon('x', 10)}</button>
      </div>
      <div id="automations-activity-since"></div>
      <div id="automations-audit-box" aria-live="polite"></div>
      <div class="memory-list automations-scroll" id="automations-activity-list"></div>
    </div>`;
  root.querySelector('#automations-activity-search').addEventListener('input', (e) => {
    _query = e.target.value;
    _renderListSoon();
  });
  root.querySelector('#automations-activity-chips').addEventListener('click', (e) => {
    const b = e.target.closest('[data-filter]');
    if (!b) return;
    _filter = b.dataset.filter;
    _renderList();
  });
  root.querySelector('#automations-activity-list').addEventListener('click', _onClick);
  wireReplies(root.querySelector('#automations-activity-list'), { findRun: (id) => _entries.find(x => x.id === id), rerender: () => _renderList(), onError: (m) => uiModule.showError(m) });
  root.querySelector('#automations-audit-btn').addEventListener('click', _runAudit);
  root.querySelector('#automations-activity-clear-old').addEventListener('click', () => _clearOld({}));
  root.querySelector('#automations-activity-skipped').addEventListener('click', (e) => {
    _showSkipped = !_showSkipped;
    _setPref(SHOW_SKIPPED_KEY, _showSkipped);
    _setPressed(e.currentTarget, _showSkipped);
    _sig = '';
    loadActivity();
  });
  root.querySelector('#automations-activity-group').addEventListener('click', (e) => {
    _grouped = !_grouped;
    _setPref(GROUPED_KEY, _grouped);
    _setPressed(e.currentTarget, _grouped);
    _renderList();
  });
  root.querySelector('#automations-activity-select').addEventListener('click', () => _setSelectMode(!_selectMode));
  root.querySelector('#automations-activity-bulk-cancel').addEventListener('click', () => _setSelectMode(false));
  root.querySelector('#automations-activity-bulk-delete').addEventListener('click', _deleteSelected);
  root.querySelector('#automations-activity-select-all').addEventListener('change', (e) => {
    _selected = e.target.checked ? new Set(_shownRows().filter(_deletable).map(r => r.id)) : new Set();
    _renderList();
  });
  root.querySelector('#automations-audit-box').addEventListener('click', (e) => {
    const act = e.target.closest('[data-audit]')?.dataset.audit;
    if (act === 'close') { _audit = null; _renderAudit(); }
    else if (act === 'copy' && _audit?.text) actions.copyText(_audit.text);
    else if (act === 'ack') _ack({ ids: [e.target.closest('[data-audit]').dataset.id] });
    else if (act === 'ack-all') _ack({ all: true });
  });
  _sinceBar = newSinceBar(SEEN_LIST, {
    count: _seen.count, since: _seen.since,
    onMarkAll: (res) => { _newIds = new Set(); _seen = { since: res.since ?? _seen.since, count: 0 }; _seenChanged(); _renderList(); },
    onUndone: () => loadActivity(),
  });
  root.querySelector('#automations-activity-since').appendChild(_sinceBar);
  _renderList();
  _renderAudit();
  loadActivity();
}

/** New count changed here (host repaints its badge without waiting for the ping). */
function _seenChanged() {
  _sinceBar?.update({ count: _seen.count, since: _seen.since });
  window.dispatchEvent(new CustomEvent('outis:activity-seen', { detail: { count: _seen.count } }));
}

async function _runAudit() {
  _audit = { loading: true };
  _renderAudit();
  try {
    const res = await api.runAudit();
    _audit = { text: res.text || '', schedule: res.schedule || '', report: res.report || null };
  } catch (e) {
    _audit = { error: e.message || 'The audit failed.' };
  }
  _renderAudit();
}

const _attention = (rep) => ((rep && rep.automations) || []).filter(r =>
  ((r.incident || r.consecutive_failures) && !r.failures_acknowledged) || r.overdue);

async function _ack(body) {
  let res;
  try { res = await api.ackAudit(body); } catch (e) { uiModule.showError(e.message || 'Could not acknowledge'); return; }
  _audit = { text: res.text || '', schedule: res.schedule || '', report: res.report || null };
  _renderAudit();
  window.dispatchEvent(new CustomEvent('outis:needs-you-refresh'));
  const undo = res.undo;
  const n = (res.acknowledged || []).length;
  if (!n || !undo) return;
  uiModule.undoToastFor(`${n} acknowledged`, async () => {
      try {
        const back = await api.ackAudit({ undo });
        _audit = { text: back.text || '', schedule: back.schedule || '', report: back.report || null };
        _renderAudit();
        window.dispatchEvent(new CustomEvent('outis:needs-you-refresh'));
      } catch (e) { uiModule.showError(e.message || 'Could not undo'); }
    }, { duration: UNDO_MS, actionTtl: UNDO_MS });
}

/** Opened row leaves New (server ignores ids that are not New). */
function _markSeen(r) {
  if (!r || !isNew(r) || (!isEvent(r) && ['running', 'queued'].includes(r.status || ''))) return;
  const key = keyOf(r);
  _newIds.delete(key);
  _seen = { ..._seen, count: Math.max(0, _seen.count - 1) };
  _seenChanged();
  seenApi.mark(SEEN_LIST, [key]).catch(() => { /* next load shows the truth */ });
}

function _renderAudit() {
  const box = document.getElementById('automations-audit-box');
  if (!box) return;
  if (!_audit) { box.innerHTML = ''; return; }
  if (_audit.loading) { if (!box.querySelector('.lib-loading-row')) renderLoading(box, 'Checking every automation…'); return; }
  if (_audit.error) {
    box.innerHTML = `<div class="automations-banner is-bad" role="status">${icon('alert', 12)}<span>${esc(_audit.error)}</span>
      <button type="button" class="memory-toolbar-btn" data-audit="close">Close</button></div>`;
    return;
  }
  const need = _attention(_audit.report);
  const needHtml = !need.length ? '' : `<div class="automation-audit-attention" role="list" aria-label="Needs attention">
      <div class="automation-run-actions"><span class="automation-section-label">Needs attention</span><span class="automation-run-spacer"></span>
        ${need.length > 1 ? '<button type="button" class="memory-toolbar-btn" data-audit="ack-all">Acknowledge all</button>' : ''}</div>
      ${need.map(r => `<div class="automation-run-actions" role="listitem"><span>${esc(r.name || 'Automation')}</span>
        <span class="automation-dim">${esc([r.incident || r.consecutive_failures ? `${r.consecutive_failures || (r.incident && r.incident.count) || ''} failed` : '', r.overdue ? 'overdue' : ''].filter(Boolean).join(' · '))}</span>
        <span class="automation-run-spacer"></span>
        <button type="button" class="memory-toolbar-btn" data-audit="ack" data-id="${esc(r.id)}" title="Seen: drop it from Needs attention until it fails or is overdue again">Acknowledge</button></div>`).join('')}
    </div>`;
  box.innerHTML = `<div class="admin-card automation-audit">
      <div class="automation-run-actions">
        <span class="automation-section-label">Automations audit</span>
        <span class="automation-dim">Weekly: ${esc(_audit.schedule || 'off')} (Settings › Automations)</span>
        <span class="automation-run-spacer"></span>
        <button type="button" class="memory-toolbar-btn" data-audit="copy">${icon('copy', 11)}<span>Copy</span></button>
        <button type="button" class="memory-toolbar-btn" data-audit="close" aria-label="Close the audit">${icon('x', 10)}</button>
      </div>${needHtml}
      <pre class="automation-notes">${esc(_audit.text)}</pre>
    </div>`;
}

export async function loadActivity() {
  if (_loading) { _again = true; return; }
  _loading = true;
  _again = false;
  try {
    const [data, log, st] = await Promise.all([
      api.recentRuns(_limit, 8000, _showSkipped),
      api.activityLog().catch(() => ({ events: [] })),
      seenApi.state(SEEN_LIST).catch(() => null),
    ]);
    _entries = (data.runs || []).filter(r => !_pendingDelete.has(r.id));
    _events = (log.events || []).map(e => ({ ...e, _event: true }));
    if (st) {
      _newIds = new Set((st.items || []).map(i => i.id));
      _seen = { since: st.since, count: Number(st.count || 0) };
      _seenChanged();
    }
    _skippedCount = Number(data.skipped_count || 0);
    _skippedClearable = data.skipped_clearable == null ? _skippedCount : Number(data.skipped_clearable || 0);
    _hasMore = !!data.has_more && _limit < 200;
    _error = '';
  } catch (e) {
    _error = friendlyError(e, 'Activity could not be loaded.');
  } finally {
    _loading = false;
  }
  const sig = JSON.stringify(_entries.map(r => [r.id, r.status, r.finished_at, stepsSummary(r)?.v || 0])) + _error + _skippedCount + '/' + _skippedClearable
    + _events.map(e => e.id).join(',') + '|' + [..._newIds].sort().join(',');
  if (sig !== _sig || !document.querySelector('#automations-activity-list .automation-run')) {
    _sig = sig;
    _renderList();
  }
  if (_again && document.getElementById('automations-activity-list')) loadActivity();
}

const CHIPS = [['new', 'New'], ['all', 'All'], ['outputs', 'Outputs'], ['failures', 'Failures'],
  ['background', 'Background'], ['chats', 'Chats'], ['notifications', 'Notifications']];

/** Runs and endings, newest first. */
function _allRows() {
  return [..._entries, ..._events].sort((a, b) => _at(b) - _at(a));
}

function _chips() {
  const rows = _allRows();
  const q = _query;
  _query = '';
  const counts = Object.fromEntries(CHIPS.map(([k]) => [k, rows.filter(r => _matches(r, k)).length]));
  _query = q;
  const chip = (key, label) => (key !== 'all' && key !== 'outputs' && key !== 'new' && !counts[key] && _filter !== key) ? ''
    : `<button type="button" class="memory-cat-chip${_filter === key ? ' active' : ''}${key === 'failures' && counts.failures ? ' is-bad' : ''}" data-filter="${key}">${label} <span class="memory-count">${counts[key]}</span></button>`;
  return CHIPS.map(([k, label]) => chip(k, label)).join('');
}

function _renderList() {
  const list = document.getElementById('automations-activity-list');
  const chips = document.getElementById('automations-activity-chips');
  if (!list) return;
  if (chips) chips.innerHTML = _chips();
  const _sc = _skippedCount, _cl = Math.min(_skippedClearable, _sc);
  const _clearBtn = !_cl ? ''
    : ` <button type="button" class="memory-toolbar-btn" data-act="clear-skipped">${_cl === _sc ? 'Clear them' : `Clear ${_cl}`}</button>`;
  const _why = _cl ? 'nothing to do' : `nothing to do; ${_sc === 1 ? 'the' : 'each'} automation's newest run stays`;
  const skippedHint = !_showSkipped && _sc
    ? `<div class="doclib-empty lib-empty-compact automations-activity-skipped-hint">${_sc} skipped run${_sc === 1 ? '' : 's'} hidden (${_why}). <button type="button" class="memory-toolbar-btn" data-act="show-skipped">Show</button>${_clearBtn}</div>`
    : '';
  if (!_entries.length && !_events.length) {
    list.innerHTML = _error
      ? errorHtml({ text: _error, className: 'automations-empty', action: { label: 'Retry', data: { act: 'retry' } } })
      : (_loading || !_sig ? '' : (skippedHint || emptyHtml({ icon: 'automation', text: 'Nothing finished yet. Automation runs and chat work that ends (helpers, goals, plans, research) show up here.', className: 'automations-empty' })));
    if (!list.innerHTML && _loading) renderLoading(list);
    _updateBulk();
    return;
  }
  const rows = _shownRows();
  automsgBefore();
  list.innerHTML = (_error ? `<div class="automations-banner" role="alert">${esc(_error)}</div>` : '')
    + (rows.length ? (_grouped ? _groupsHtml(rows) : rows.map(_anyRowHtml).join('')) : _noMatchHtml())
    + (_hasMore && !_query ? '<button type="button" class="memory-toolbar-btn automations-load-more" data-act="more">Load more</button>' : '')
    + skippedHint;
  mountSpinners(list);
  mountTimelines(list, _entries);
  automsgAfter();
  startTicker();
  _updateBulk();
}

function _noMatchHtml() {
  const labels = Object.fromEntries(CHIPS);
  const none = { all: 'Nothing here.', new: 'Nothing new since you looked.', outputs: 'No outputs.', failures: 'Nothing failed.', background: 'No background job runs.', chats: 'No chat work has ended yet.', notifications: 'No notification runs.' };
  const rows = _allRows();
  const others = Object.keys(labels).filter(k => k !== _filter && rows.some(r => _matches(r, k)));
  const text = _query.trim() ? 'Nothing matches the search.'
    : `${none[_filter] || 'No matching runs.'}${others.length ? ` Runs are under ${others.map(k => labels[k]).join(', ')}.` : ''}`;
  return emptyHtml({ icon: 'search', text, className: 'automations-empty',
    action: _query.trim() ? null : others.map(k => ({ label: `Show ${labels[k]}`, data: { act: 'filter', filter: k } })) });
}


function _shownRows() { return _allRows().filter(r => _matches(r)); }
const _deletable = (r) => !isEvent(r) && !['running', 'queued'].includes(r.status || '');

function _setPressed(btn, on) {
  if (!btn) return;
  btn.classList.toggle('active', on);
  btn.setAttribute('aria-pressed', String(on));
}

function _groupsHtml(rows) {
  const groups = new Map();
  for (const r of rows) {
    const key = isEvent(r) ? 'chat-endings' : (r.automation_id || r.automation_name || '?');
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(r);
  }
  return [...groups.entries()].map(([key, runs]) => {
    const first = runs[0];
    const open = !_collapsed.has(key);
    const bad = runs.filter(r => (isEvent(r) ? isFailure(r) : isBadRun(r))).length;
    const name = isEvent(first) ? 'Chats' : (first.automation_name || 'Automation');
    const when = isEvent(first) ? new Date(_at(first)).toISOString() : (first.finished_at || first.started_at);
    return `
    <div class="automation-activity-group${open ? ' expanded' : ''}" data-group="${esc(key)}">
      <button type="button" class="automation-run-head automation-activity-group-head" aria-expanded="${open}" data-act="group-toggle">
        <span class="automation-run-caret">${icon('chevron', 10)}</span>
        ${!isEvent(first) && first.automation_type === 'action' ? automationIcon({ action: first.action, automation_type: first.automation_type }) : ''}
        <span class="automation-run-name">${esc(name)}</span>
        <span class="automation-dim">${runs.length} ${isEvent(first) ? 'ended' : `run${runs.length === 1 ? '' : 's'}`}${bad ? ` · ${bad} failed` : ''}</span>
        <span class="automation-run-spacer"></span>
        <span class="automation-run-time">${esc(relTime(when))}</span>
      </button>
      ${open ? `<div class="automation-activity-group-runs">${runs.map(_anyRowHtml).join('')}</div>` : ''}
    </div>`;
  }).join('');
}

function _setSelectMode(on) {
  _selectMode = !!on;
  _selected = new Set();
  const btn = document.getElementById('automations-activity-select');
  _setPressed(btn, _selectMode);
  if (btn) btn.innerHTML = `${icon(_selectMode ? 'x' : 'check', 10)}<span>${_selectMode ? 'Cancel' : 'Select'}</span>`;
  document.getElementById('automations-activity-bulk')?.classList.toggle('hidden', !_selectMode);
  _renderList();
}

function _updateBulk() {
  const count = document.getElementById('automations-activity-selected-count');
  if (count) count.textContent = `${_selected.size} selected`;
  const del = document.getElementById('automations-activity-bulk-delete');
  if (del) del.disabled = !_selected.size;
  const all = document.getElementById('automations-activity-select-all');
  if (all) {
    const n = _shownRows().filter(_deletable).length;
    all.checked = !!n && _selected.size >= n;
  }
}

function _toggleSelected(r) {
  if (!_deletable(r)) return;
  if (_selected.has(r.id)) _selected.delete(r.id); else _selected.add(r.id);
  _renderList();
}

/** Hide runs now, delete them when the Undo window has passed. */
function _deleteLater(ids, label) {
  ids = ids.filter(id => !_pendingDelete.has(id));
  if (!ids.length) return;
  const removed = _entries.filter(r => ids.includes(r.id));
  _entries = _entries.filter(r => !ids.includes(r.id));
  _renderList();
  const commit = () => {
    ids.forEach(id => _pendingDelete.delete(id));
    (ids.length === 1 ? api.deleteRun(ids[0]) : api.deleteRuns(ids)).then(() => {
      if (document.getElementById('automations-activity-list')) loadActivity();
    }, (e) => {
      uiModule.showError(e.message || 'Could not delete');
      loadActivity();
    });
  };
  const timer = setTimeout(commit, UNDO_MS);
  ids.forEach(id => _pendingDelete.set(id, timer));
  uiModule.undoToastFor(label, () => {
      if (!ids.every(id => _pendingDelete.get(id) === timer)) return;
      clearTimeout(timer);
      ids.forEach(id => _pendingDelete.delete(id));
      _entries = [..._entries, ...removed].sort((a, b) => _at(b) - _at(a));
      _renderList();
    }, {
    duration: UNDO_MS,
    actionTtl: UNDO_MS,
  });
}

window.addEventListener('pagehide', () => {
  if (!_pendingDelete.size) return;
  const ids = [..._pendingDelete.keys()];
  _pendingDelete.forEach(t => clearTimeout(t));
  _pendingDelete.clear();
  try {
    fetch(`${window.location.origin}/api/automations/runs/delete`, {
      method: 'POST', credentials: 'same-origin', keepalive: true,
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ids }),
    });
  } catch (_) { /* best effort */ }
});

function _deleteSelected() {
  const ids = [..._selected];
  if (!ids.length) return;
  _selectMode = false;
  _selected = new Set();
  _setPressed(document.getElementById('automations-activity-select'), false);
  document.getElementById('automations-activity-bulk')?.classList.add('hidden');
  _deleteLater(ids, `${ids.length} run${ids.length === 1 ? '' : 's'} deleted`);
}

const _STATUS_KINDS = {
  skipped: ['skipped'], success: ['success'], partial: ['partial'],
  error: ['error', 'failed'], failed: ['error', 'failed'], aborted: ['aborted'], needs_approval: ['needs_approval'],
};

/** "Clear all of this kind" -> Trash with Undo (no confirm); newest per automation stays (server keep rule). */
async function _clearKind({ status }) {
  try {
    const out = await api.clearRuns({ status: _STATUS_KINDS[status] || [status] });
    const n = Number(out.deleted || 0);
    const ids = (out.trashed || []).map(b => b.id).filter(Boolean);
    if (n && ids.length) undoToast(`${n} run${n === 1 ? '' : 's'} moved to the Trash`, 'automation_runs', ids, { onRestored: () => { _sig = ''; loadActivity(); } });
    else uiModule.showToast('No runs to clear');
  } catch (e) {
    uiModule.showError(e.message || 'Could not clear the runs');
  }
  _sig = '';
  loadActivity();
}

/** "Clear old runs" of one automation. */
function _clearOld({ automationId = '', automationName = '' }) {
  openClearOldRuns({ automationId, automationName, onDone: () => { _sig = ''; loadActivity(); } });
}

function _runActions(r) {
  const running = r.status === 'running' || r.status === 'queued';
  const result = String(r.result || '');
  const err = String(r.error || '');
  const chatWorthy = (r.automation_type === 'llm' || r.automation_type === 'research') && !!r.session_id && result.trim() && !running
    && r.output_target === 'session';
  const canStart = !r.needs_privilege || privilegeAllowed(r.needs_privilege);
  const out = [];
  if (r.automation_id) out.push({ act: 'automation', icon: 'automation', label: 'Run details', title: 'This run in its automation: changes, diffs, Undo' });
  if (canUndoWholeRecord(r)) out.push({ act: 'undo-run', icon: 'revert', label: 'Undo this run', title: 'Put back everything this run changed' });
  if (r.automation_id && !running && canStart && saysWhy(r)) out.push({ act: 'retry-run', icon: 'refresh', label: 'Retry this run', title: 'Run the automation again now' });
  if (chatWorthy) out.push({ act: 'chat', icon: 'chat', label: 'Open in chat' });
  if (r.research_id && result.trim()) out.push({ act: 'report', icon: 'external', label: 'Visual report' });
  if (result.trim() || err) out.push({ act: 'copy', icon: 'copy', label: 'Copy' });
  if (r.status === 'running' && r.automation_id) out.push({ act: 'stop', icon: 'stop', label: 'Stop' });
  if (r.status === 'queued' && r.automation_id && canStart) out.push({ act: 'force', icon: 'bolt', label: 'Run anyway' });
  if (!running) out.push({ act: 'delete', icon: 'trash', label: 'Move to Trash' });
  return out;
}

function _runAct(act, r) {
  if (act === 'automation') openAutomations(r.automation_id, { runId: r.id });
  else if (act === 'chat') actions.openInChat({ session_id: r.session_id, name: r.automation_name }, r, { close: _leave });
  else if (act === 'retry-run') actions.runNow(r.automation_id).then(loadActivity);
  else if (act === 'report') window.open(`/api/research/report/${encodeURIComponent(r.research_id)}`, '_blank');
  else if (act === 'copy') actions.copyText([r.error, r.result].filter(Boolean).join('\n\n'));
  else if (act === 'stop') actions.stop(r.automation_id).then(loadActivity);
  else if (act === 'force') actions.runNow(r.automation_id, true).then(loadActivity);
  else if (act === 'delete') _deleteLater([r.id], 'Run deleted');
  else if (act === 'undo-run') _undoRecord(r);
}

/** Undo one run change (record item with step). */
async function _undoItem(r, step) {
  try {
    const out = await api.undoHousekeepingStep(r.id, step);
    if (out.run?.record) r.details = { ...(r.details || {}), record: out.run.record };
    _renderList();
    const u = out.run?.record?.undo?.[step]?.undone || {};
    uiModule.showToast(u.conflicts ? 'Changed again since; left as it is.' : 'Change put back.');
  } catch (e) {
    uiModule.showError(e.message || 'Could not undo the change');
  }
}

/** Undo one applied Organise op. */
async function _undoOp(r, n) {
  try {
    const out = await api.undoOrganiseOp(r.id, n);
    if (out.run?.record) r.details = { ...(r.details || {}), record: out.run.record };
    _renderList();
    const u = (out.run?.record?.ops || []).find(o => o.n === n)?.undone || {};
    uiModule.showToast(u.conflicts && !u.undone ? 'Changed again since; left as it is.' : 'Change put back.');
  } catch (e) {
    uiModule.showError(e.message || 'Could not undo the change');
  }
}

/** Undo clean-up run from Activity row. */
async function _undoRecord(r) {
  try {
    const out = await api.undoHousekeepingRun(r.id);
    if (out.run?.record) r.details = { ...(r.details || {}), record: out.run.record };
    _renderList();
    const u = out.run?.record?.undone || {};
    uiModule.showToast(`Undone: ${u.undone || 0} change(s) put back` + (u.conflicts ? `; ${u.conflicts} changed again since and left as they are.` : '.'));
  } catch (e) {
    uiModule.showError(e.message || 'Could not undo the run');
  }
}

function _leave() { try { _onLeave?.(); } catch (_) { /* host gone */ } }

function _toggleRun(r) {
  if (_open.has(r.id)) _open.delete(r.id); else { _open.add(r.id); _markSeen(r); }
  _renderList();
  document.querySelector(`#automations-activity-list .automation-run[data-run-id="${CSS.escape(r.id)}"] .automation-run-head`)?.focus();
}

registerContextMenu('#automations-activity-list .automation-run', (row) => {
  const r = _entries.find(x => x.id === row.dataset.runId);
  if (!r) return [];
  const items = [
    { label: _open.has(r.id) ? 'Collapse' : 'Expand', icon: icon('chevron', 14), action: () => _toggleRun(r) },
    ..._runActions(r).map(a => ({ label: a.label, icon: icon(a.icon, 14), danger: a.act === 'delete', action: () => _runAct(a.act, r) })),
  ];
  if (_deletable(r)) {
    items.push({ label: 'Select', icon: icon('check', 14), action: () => { if (!_selectMode) _setSelectMode(true); _toggleSelected(r); } });
    items.push({ separator: true });
    if (r.automation_id) items.push({ label: `Clear old runs of ${r.automation_name || 'this automation'}`, icon: icon('broom', 14), danger: true, action: () => _clearOld({ automationId: r.automation_id, automationName: r.automation_name }) });
    if (r.status) items.push({ label: `Clear all ${(RUN_STATUS_LABELS[r.status] || r.status).toLowerCase()} runs`, icon: icon('broom', 14), danger: true, action: () => _clearKind({ status: r.status }) });
  }
  return items;
});

registerContextMenu('#automations-activity-list .automation-activity-group-head', (head) => {
  const key = head.closest('.automation-activity-group')?.dataset.group;
  const first = _entries.find(x => (x.automation_id || x.automation_name || '?') === key);
  if (!key || !first) return [];
  return [
    { label: _collapsed.has(key) ? 'Expand' : 'Collapse', icon: icon('chevron', 14), action: () => { if (_collapsed.has(key)) _collapsed.delete(key); else _collapsed.add(key); _renderList(); } },
    first.automation_id ? { label: 'Automation', icon: icon('automation', 14), action: () => openAutomations(first.automation_id) } : null,
    first.automation_id ? { separator: true } : null,
    first.automation_id ? { label: 'Clear old runs', icon: icon('broom', 14), danger: true, action: () => _clearOld({ automationId: first.automation_id, automationName: first.automation_name }) } : null,
  ].filter(Boolean);
});

function _rowHtml(r) {
  const open = _open.has(r.id);
  const running = r.status === 'running' || r.status === 'queued';
  const result = String(r.result || '');
  const err = String(r.error || '');
  const headline = headlineHtml(r);
  const preview = open || running ? '' : (saysWhy(r) ? runReasonHtml(r)
    : (headline ? ''
      : (result.trim() ? `<div class="automation-run-preview">${esc(plainText(result, 160))}</div>` : '')));
  const right = r.status === 'running'
    ? `<span class="automation-run-live"><span data-spin></span>${elapsedHtml(r.started_at)}</span>`
    : `<span class="automation-run-time" title="${esc(fmtInZone(r.finished_at || r.started_at, S.zone, { seconds: true }))}">${esc(relTime(r.finished_at || r.started_at))}</span>`;
  const bodyHtml = !open ? '' : `
    <div class="automation-run-body">
      <div class="automation-run-meta">${runMetaHtml(r)}<span class="automation-run-meta-sep" aria-hidden="true">·</span><span class="automation-run-meta-item">${esc(fmtInZone(r.started_at, S.zone, { seconds: true }))}</span></div>
      ${err ? `<div class="automation-run-error"><div class="automation-section-label">${r.status === 'aborted' ? 'Stopped' : 'Error'}</div><pre>${esc(err)}</pre></div>` : ''}
      ${toolFailuresHtml(r.tool_failures)}
      ${hasMessageArea(r) ? runMessagesHtml(r) : (result.trim() ? `<div class="automation-run-output automation-log-row-body">${outputHtml(result)}</div>` : '')}
      ${timelineSlot(r)}
      ${recordHtml(r)}
      <div class="automation-run-actions">
        ${_runActions(r).map(a => `<button type="button" class="memory-toolbar-btn" data-act="${a.act}"${a.title ? ` title="${esc(a.title)}"` : ''}>${icon(a.icon, a.icon === 'stop' ? 10 : 11)}<span>${esc(a.label)}</span></button>`).join('')}
      </div>
    </div>`;
  return `
    <div class="automation-run automation-activity-row${open ? ' expanded' : ''}${isBadRun(r) ? ' is-bad' : ''}${isNew(r) ? ' is-new' : ''}" data-run-id="${esc(r.id)}">
      <button type="button" class="automation-run-head" aria-expanded="${open}">
        ${_selectMode ? `<input type="checkbox" class="memory-select-cb automation-run-select" tabindex="-1" aria-label="Select this run"${_selected.has(r.id) ? ' checked' : ''}${_deletable(r) ? '' : ' disabled'}>` : ''}
        <span class="automation-run-caret">${icon('chevron', 10)}</span>
        ${r.automation_type === 'action' ? automationIcon({ action: r.action, automation_type: r.automation_type }) : ''}
        <span class="automation-run-name">${esc(r.automation_name || 'Automation')}</span>
        ${runStatusChip(r.status)}${isNew(r) ? seenMarkHtml('new') : ''}
        <span class="automation-run-spacer"></span>
        ${right}
      </button>
      ${headline ? `<div class="automation-run-headline">${headline}</div>` : ''}
      ${preview}
      ${bodyHtml}
    </div>`;
}

function _anyRowHtml(r) { return isEvent(r) ? _eventHtml(r) : _rowHtml(r); }

/** One chat-side ending: kind icon, title, state chip, New mark, time; the head opens its link. */
function _eventHtml(ev) {
  const [ic, kind] = EVENT_KIND[ev.kind] || ['dot', 'Work'];
  const status = EVENT_CHIP[ev.state] || 'success';
  const bad = ev.state === 'failed';
  const when = new Date(_at(ev)).toISOString();
  return `
    <div class="automation-run automation-activity-row activity-event-row${bad ? ' is-bad' : ''}${isNew(ev) ? ' is-new' : ''}" data-event-id="${esc(ev.id)}" data-kind="${esc(ev.kind)}">
      <button type="button" class="automation-run-head" data-act="open-event"${ev.href ? ` title="Open ${esc(kind.toLowerCase())}"` : ''}>
        <span class="automation-run-caret" title="${esc(kind)}">${icon(ic, 12)}</span>
        <span class="automation-run-name">${esc(ev.title || kind)}</span>
        <span class="automation-chip automation-run-chip${bad ? ' is-bad' : ''}" data-status="${esc(status)}">${runStatusIcon(status, 10)}${esc(ev.label || ev.state)}</span>${isNew(ev) ? seenMarkHtml('new') : ''}
        <span class="automation-run-spacer"></span>
        <span class="automation-run-time" title="${esc(fmtInZone(when, S.zone, { seconds: true }))}">${esc(relTime(when))}</span>
      </button>
      ${ev.detail ? `<div class="automation-run-preview">${esc(plainText(ev.detail, 160))}</div>` : ''}
    </div>`;
}

function _openEvent(ev) {
  _markSeen(ev);
  _renderList();
  if (!ev.href) return;
  try { (_follow || actions.openSourceRef)?.(ev.href); } catch (_) { /* host gone */ }
  _leave();
}

function _onClick(e) {
  const act = e.target.closest('[data-act]')?.dataset.act;
  if (act === 'retry') { loadActivity(); return; }
  if (act === 'more') { _limit = Math.min(200, _limit + 40); loadActivity(); return; }
  if (act === 'filter') { _filter = e.target.closest('[data-act]').dataset.filter || 'all'; _renderList(); return; }
  if (act === 'show-skipped') { document.getElementById('automations-activity-skipped')?.click(); return; }
  if (act === 'clear-skipped') { _clearKind({ status: 'skipped' }); return; }
  if (act === 'group-toggle') {
    const key = e.target.closest('.automation-activity-group')?.dataset.group;
    if (key) { if (_collapsed.has(key)) _collapsed.delete(key); else _collapsed.add(key); _renderList(); }
    return;
  }
  if (act === 'open-ref') {
    actions.openSourceRef(e.target.closest('[data-act]').dataset.ref, { close: _leave });
    return;
  }
  const evEl = e.target.closest('.activity-event-row');
  if (evEl) {
    const ev = _events.find(x => x.id === evEl.dataset.eventId);
    if (ev && !_selectMode && (act === 'open-event' || !act)) _openEvent(ev);
    return;
  }
  const rowEl = e.target.closest('.automation-run');
  const r = rowEl ? _entries.find(x => x.id === rowEl.dataset.runId) : null;
  if (!r) return;
  if (act === 'undo-item') {
    const step = parseInt(e.target.closest('[data-act]').dataset.step, 10);
    if (Number.isInteger(step)) _undoItem(r, step);
    return;
  }
  if (act === 'undo-op') {
    const n = parseInt(e.target.closest('[data-act]').dataset.op, 10);
    if (Number.isInteger(n)) _undoOp(r, n);
    return;
  }
  if (!act) {
    if (_selectMode && (e.target.closest('.automation-run-head') || e.target.closest('.automation-run-preview'))) {
      e.preventDefault();
      _toggleSelected(r);
      return;
    }
    if (e.target.closest('.automation-run-head') || e.target.closest('.automation-run-preview') || e.target.closest('.automation-run-reason')) _toggleRun(r);
    return;
  }
  _runAct(act, r);
}
