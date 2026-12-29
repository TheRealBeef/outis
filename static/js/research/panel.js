/** Deep Research panel: form, jobs, library. */
import * as jobs from './jobs.js?v=20261027b9';
import { buildToolWindow, focusIntoWindow } from '../ui/window/shell.js';
import { enhanceTabStrip } from '../ui/widgets/libraryChrome.js';
import createResearchSynapse from './synapse.js?v=20260910roundlabels2';
import spinnerModule from '../ui/widgets/spinner.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { sortModelIds } from '../models/sort.js';
import { searchProviderLogo } from '../search/providerIcons.js';
import { orderActionMenuItems, actionMenuRank, SELECT_MENU_ICON } from '../ui/widgets/actionMenuOrder.js';
import { bindMenuDismiss } from '../ui/window/escMenuStack.js';
import { registerContextMenu, itemsFromDropdown } from '../ui/widgets/contextMenu.js';
import { emptyState, errorText, loadingHtml } from '../ui/widgets/panelStates.js';
import { undoToast } from '../data/trash.js';

registerContextMenu('.research-job-card', card => itemsFromDropdown(card.querySelector('.research-job-menu')), {
  skip: card => !card.querySelector('.research-job-menu'),
});
import * as projectApi from './projectApi.js?v=20261027b9';
import * as projectForm from './projectForm.js?v=20261027b9';
import * as projectHub from './projectHub.js?v=20261103a';
import { liveWindow } from '../ui/window/liveWindow.js';
import { registerView, pushView, replaceView } from '../ui/window/viewHistory.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { safeUrl, WEB_RESOLVED } from '../ui/widgets/safeUrl.js';
import { copyText } from '../ui/widgets/clipboard.js';
import Storage from '../ui/boot/storage.js';
import { placeNear, clamp } from '../ui/widgets/placement.js';
import { setWindowBadge } from '../ui/window/windowBadges.js';
import ticker, { fmtElapsed } from '../ui/widgets/ticker.js';
import { BACKSTOP_MS } from '../ui/widgets/statusChip.js';

const _jobSynapses = new Map();
const _collapsedActiveJobIds = new Set();
const _vizCollapseIcon = svgIcon('chevron-up', { size: 12 });
const _vizExpandIcon = svgIcon('chevron-down', { size: 12 });

let _open = false;
let _researchRailUnread = false;
let _win = null;
let _tabStrip = null;
let _apiBase = '';
let _endpoints = [];
let _markdownModule = null;
let _sessionModule = null;
let _settingsCollapsed = false;
let _researchTab = 'research';
let _projectsAvailable = null;
let _topicStats = { total: 0, live: 0 };
let _topicStatsTimer = null;
const TOPIC_STATS_POLL_MS = BACKSTOP_MS;
let _historySearch = '';
let _historySort = 'recent';
let _historyFilter = 'all';
let _historySelectMode = false;
const _historySelectedIds = new Set();
let _visibleHistoryIds = [];
let _historyCascadePending = false;
const _researchPickers = new Map();
let _researchPickerCleanup = [];
const _SETTINGS_KEY = 'outis-research-settings';
const _COLLAPSE_KEY = 'outis-research-settings-collapsed';

_settingsCollapsed = Storage.getBool(_COLLAPSE_KEY, true);

function _playHistoryCascade() {
  const list = document.getElementById('research-past-list');
  if (!list?.querySelector('.research-job-card')) {
    _historyCascadePending = true;
    return;
  }
  _historyCascadePending = false;
  list.classList.remove('doclib-just-opened');
  void list.offsetWidth;
  list.classList.add('doclib-just-opened');
  setTimeout(() => list.classList.remove('doclib-just-opened'), 900);
}

let _modelDefaultLabel = 'Default';

function _saveSettingsToStorage() {
  Storage.setJSON(_SETTINGS_KEY, {
    category: document.getElementById('research-category')?.value || '',
  });
}

function _loadSettingsFromStorage() {
  return Storage.getJSON(_SETTINGS_KEY, null);
}

function _syncResearchRail() {
  let running = 0, errored = 0;
  try {
    for (const j of jobs.getJobs()) {
      if (j.status === 'running' || j.status === 'queued') running++;
      else if (j.status === 'error') errored++;
    }
  } catch { return; }
  const active = running > 0 || _researchRailUnread;
  const dot = !active ? '' : running > 0 ? (errored ? 'fail' : 'run') : 'new';
  setWindowBadge('research', dot ? { dot, pulse: true } : null, 'jobs');
  _orbitSpeedDegPerSec = 60;
  const orbiting = running > 0 || _topicStats.live > 0;
  document.getElementById('research-pane')?.classList.toggle('research-orbit-on', orbiting);
  if (orbiting) _ensureOrbit();
}

let _orbitRAF = null;
let _orbitAngle = 0;
let _orbitLastTs = 0;
let _orbitSpeedDegPerSec = 22;
function _ensureOrbit() {
  if (_orbitRAF) return;
  _orbitLastTs = 0;
  const tick = (ts) => {
    const pane = document.getElementById('research-pane');
    if (!pane || !pane.classList.contains('research-orbit-on')) { _orbitRAF = null; return; }
    if (_orbitLastTs) {
      const dt = (ts - _orbitLastTs) / 1000;
      _orbitAngle = (_orbitAngle + _orbitSpeedDegPerSec * dt) % 360;
      pane.style.setProperty('--research-orbit-angle', _orbitAngle.toFixed(2) + 'deg');
    }
    _orbitLastTs = ts;
    _orbitRAF = requestAnimationFrame(tick);
  };
  _orbitRAF = requestAnimationFrame(tick);
}

/** Fetch saved research count for header chip. */
async function _updateResearchCount() {
  const el = document.getElementById('research-stats');
  if (!el || _projectsAvailable !== false) return;
  try {
    const res = await fetch('/api/research/library?limit=1', { credentials: 'same-origin' });
    if (!res.ok) return;
    const data = await res.json();
    const n = data.total || 0;
    el.textContent = n + (n === 1 ? ' research' : ' research');
  } catch {}
}

const _searchIcon = svgIcon('zoom-in', { size: 14 });
const _magnifyIcon = svgIcon('search', { size: 14 });
const _researchIcon = svgIcon('microscope', { size: 14 });
const _closeIcon = svgIcon('chevron-down', { size: 18 });
const _playIcon = svgIcon('play-filled', { size: 14 });
const _selectIcon = SELECT_MENU_ICON;
const _cancelIcon = svgIcon('x', { size: 12 });
const _trashIcon = svgIcon('trash', { size: 12 });
const _externalIcon = svgIcon('external-link', { size: 11 });
const _copyIcon = svgIcon('copy', { size: 12 });
const _retryIcon = svgIcon('rotate-cw', { size: 12 });
const _chevronIcon = svgIcon('chevron-down', { size: 10 });
const _historyIcon = svgIcon('hourglass', { size: 12 });
const _editIcon = svgIcon('square-pen', { size: 12 });
const _chatIcon = svgIcon('message-square', { size: 12 });
const _projectsIcon = svgIcon('folder', { size: 14 });
const _moreIcon = svgIcon('ellipsis', { size: 14 });

export function init(apiBase, markdownMod, sessionMod) {
  _apiBase = apiBase;
  _markdownModule = markdownMod;
  _sessionModule = sessionMod;
  projectApi.setApiBase(apiBase);
  jobs.init(apiBase);
  jobs.setRenderCallback(_renderJobs);
  jobs.onComplete(() => {
    if (!_open) {
      _researchRailUnread = true;
      _syncResearchRail();
    }
  });
}

export function isOpen() { return _open; }
export function toggle() {
  if (_open) {
    const overlay = document.getElementById('research-overlay');
    if (overlay && overlay.style.display === 'none') {
      overlay.style.display = '';
      return;
    }
    closePanel();
  } else {
    openPanel();
  }
}

export function openPanel(focusJobId) {
  if (_open) {
    const overlay = document.getElementById('research-overlay');
    if (overlay && overlay.style.display === 'none') {
      overlay.style.display = '';
    }
    document.body.classList.add('research-panel-view');
    if (focusJobId) _focusJob(focusJobId);
    return;
  }
  _open = true;
  _researchRailUnread = false;
  _syncResearchRail();
  _researchTab = 'research';

  const container = document.getElementById('chat-container');
  if (!container) return;

  document.body.classList.add('research-panel-view');

  document.querySelectorAll('#research-overlay').forEach(m => m.remove());
  _win = buildToolWindow({
    id: 'research-overlay', titleId: 'research-pane-title', closeId: 'research-panel-close',
    title: 'Research', icon: _researchIcon, gear: 'search', gearLabel: 'Research and web search',
    contentClass: 'research-pane', body: _buildPanelHTML(),
    onClose: () => closePanel(),
  });
  const overlay = _win.modal;
  overlay.classList.add('research-overlay');
  const pane = _win.content;
  pane.id = 'research-pane';
  _win.header.classList.add('research-pane-header');
  _tabStrip = enhanceTabStrip(pane.querySelector('.research-tabs'), { label: 'Research views' });

  overlay.addEventListener('click', (e) => {
    if (e.target === overlay) closePanel();
  });

  _wireEvents(pane);
  _loadEndpoints().then(_restoreSavedSettings);
  _updateResearchCount();
  jobs.refreshLibrary?.({ force: true });

  if ('Notification' in window && Notification.permission === 'default') {
    try { Notification.requestPermission(); } catch {}
  }

  // Focus inside window so Escape closes it
  focusIntoWindow(overlay);
  if (focusJobId) _focusJob(focusJobId);
}

function _focusJob(jobId) {
  if (!jobId) return;
  let tries = 0;
  const tryFocus = () => {
    const card = document.querySelector(`[data-job-id="${jobId}"]`);
    if (card) {
      const tab = card.closest('[data-research-panel]')?.dataset.researchPanel;
      if (tab) _setResearchTab(tab);
      card.scrollIntoView({ behavior: 'smooth', block: 'center' });
      card.classList.add('research-card-flash');
      setTimeout(() => card.classList.remove('research-card-flash'), 2000);
      return;
    }
    if (tries++ < 8) setTimeout(tryFocus, 400);
  };
  setTimeout(tryFocus, 200);
}

export function closePanel() {
  if (!_open) return;
  _open = false;

  _researchPickerCleanup.forEach(cleanup => cleanup());
  _researchPickerCleanup = [];
  _researchPickers.clear();
  projectHub.closeHub();
  clearTimeout(_topicStatsTimer);
  _topicStatsTimer = null;
  _topicStats = { total: 0, live: 0 };

  document.body.classList.remove('research-panel-view');

  const win = _win;
  _win = null;
  _tabStrip = null;
  if (win) win.close();
  else document.getElementById('research-overlay')?.remove();
}

function _buildPanelHTML() {
  const providerOpts = '<option value="">Default</option>';

  let roundOpts = '<option value="0" selected>Auto</option>';
  for (let i = 1; i <= 20; i++) {
    roundOpts += `<option value="${i}">${i}</option>`;
  }

  const settingsHidden = _settingsCollapsed ? ' style="display:none"' : '';
  const chevronCls = _settingsCollapsed ? ' collapsed' : '';

  return `
    <div class="modal-body research-pane-body" data-no-swipe-dismiss>
      <div class="lib-tabs research-tabs">
        <button type="button" class="lib-tab active" data-research-tab="research">${_researchIcon} New</button>
        <button type="button" class="lib-tab" data-research-tab="topics" hidden>${_projectsIcon} Topics <span id="research-topics-count" class="memory-count research-active-count"></span></button>
        <button type="button" class="lib-tab" data-research-tab="runs">${_historyIcon} <span data-runs-label>Runs</span> <span id="research-active-count" class="memory-count research-active-count"></span><span id="research-history-count" class="memory-count" style="font-size:0.8em;opacity:max(0.6, var(--dim-min));font-weight:normal;margin-left:4px"></span></button>
      </div>
      <div class="memory-tab-panel research-tab-panel" data-research-panel="research" role="tabpanel">
      <div class="admin-card research-new-job">
        <div style="display:flex;align-items:center;gap:8px;margin-bottom:2px;">
          <h2 style="margin:0;padding:0;line-height:1;display:inline-flex;align-items:center;gap:6px;">${svgIcon('microscope', { size: 14, attrs: 'style="color:var(--accent);flex-shrink:0;"' })}New research <span id="research-stats" class="memory-count" style="font-size:0.6em;opacity:max(0.6, var(--dim-min));font-weight:normal"></span></h2>
        </div>
        <p class="memory-desc doclib-desc research-new-job-desc">
          <span>Searches the web in rounds, reads the sources and writes a report.</span>
        </p>
        <textarea id="research-query" class="research-query" placeholder="What do you want to find out?" aria-label="Research question" rows="4"></textarea>
        <button id="research-settings-toggle" class="research-settings-toggle${chevronCls}">
          ${svgIcon('settings', { size: 12, attrs: 'style="vertical-align:-2px;margin-right:4px;opacity:0.85;flex-shrink:0;"' })}Settings<span class="research-settings-chevron">${_chevronIcon}</span>
        </button>
        <div id="research-settings-body" class="research-settings-row"${settingsHidden}>
          <label class="research-setting">
            <span class="research-setting-label">Rounds <span class="help-chip help-chip-inline" title="How many search → read → reflect rounds the agent runs.">?</span></span>
            <select id="research-rounds">${roundOpts}</select>
          </label>
          <label class="research-setting">
            <span class="research-setting-label">Format <span class="help-chip help-chip-inline" title="Auto lets the LLM pick the output shape.">?</span></span>
            <select id="research-category">
              <option value="" selected>Auto</option>
              <option value="product">Product</option>
              <option value="comparison">Compare</option>
              <option value="howto">How-to</option>
              <option value="factcheck">Fact-check</option>
            </select>
          </label>
          <label class="research-setting">
            <span class="research-setting-label">Search engine</span>
            <select id="research-search-provider">${providerOpts}</select>
          </label>
          <label class="research-setting">
            <span class="research-setting-label">Host</span>
            <select id="research-endpoint"><option value="">Default</option></select>
          </label>
          <label class="research-setting">
            <span class="research-setting-label">Model</span>
            <select id="research-model"><option value="">Default</option></select>
          </label>
        </div>
        <div id="research-spec-root" hidden></div>
        <div class="research-controls-row">
          <button id="research-add-btn" class="memory-toolbar-btn research-add-btn" title="Add this question to a queue; Start with an empty box runs the queue"><span class="research-add-plus">+</span> Queue</button>
          <button id="research-start-btn" class="research-start-btn" title="Start researching this question now (Ctrl+Enter)">${_playIcon} Start</button>
          <button type="button" id="research-wizard-btn" class="memory-toolbar-btn" data-wizard-open="research_project" title="Set up the research step by step, with explanations (no model needed)">New (guided)</button>
        </div>
      </div>
      </div>
      <div class="memory-tab-panel research-tab-panel hidden" data-research-panel="topics" role="tabpanel" hidden>
        <div id="research-projects-root" class="rp-projects-root" data-no-swipe-dismiss></div>
      </div>
      <div class="memory-tab-panel research-tab-panel hidden" data-research-panel="runs" role="tabpanel" hidden>

        <div id="research-active-section" class="research-active-section" hidden>
          <div class="research-tab-heading"><h2>Active</h2><span class="memory-count">Queued and running research</span></div>
          <div id="research-active-list" class="research-jobs-list" data-no-swipe-dismiss></div>
        </div>
        <div class="admin-card research-history-card">
          <div class="research-history-title-row">
            <h2>${_researchIcon}<span>Research</span><span id="research-history-head-count" class="memory-count research-history-head-count"></span></h2>
          </div>
          <p class="memory-desc doclib-desc research-history-desc" data-runs-desc>Completed research reports saved in your library.</p>
          <div class="memory-toolbar research-history-toolbar">
            <div class="memory-toolbar-row research-history-toolbar-row">
              <select class="memory-sort-select" id="research-history-sort" aria-label="Sort research" title="Sort research">
                <option value="recent">Recent</option>
                <option value="oldest">Oldest</option>
                <option value="sources">Most sources</option>
                <option value="alpha">A-Z</option>
              </select>
              <button type="button" class="memory-toolbar-btn" id="research-history-select-btn" title="Select research">${_selectIcon} Select</button>
            </div>
            <div class="research-history-search-wrap">
              ${_magnifyIcon}
              <input type="text" id="research-history-search" class="memory-search-input" placeholder="Search research..." aria-label="Search research" autocomplete="off">
            </div>
            <div id="research-history-filters" class="skills-summary-strip" aria-label="Research categories"></div>
          </div>
          <div id="research-history-bulk" class="memory-bulk-bar hidden">
            <label class="memory-bulk-check-all" title="Select all research currently shown"><input type="checkbox" id="research-history-select-all"> All in view</label>
            <span id="research-history-selected-count">0 Selected</span>
            <button type="button" id="research-history-bulk-delete" class="memory-toolbar-btn danger" title="Delete selected research" disabled>${_trashIcon} Delete</button>
            <button type="button" id="research-history-bulk-cancel" class="memory-toolbar-btn active" title="Cancel selection" aria-label="Cancel selection">${_cancelIcon}</button>
          </div>
          <div id="research-past-list" class="doclib-grid memory-list research-jobs-list" data-no-swipe-dismiss></div>
        </div>
      </div>
    </div>
  `;
}

/** Fade card out, then remove. */
function _animateOutThenRemove(el, removeFn) {
  if (!el || !el.style) { removeFn(); return; }
  el.style.transition = 'opacity 0.3s ease, transform 0.3s ease';
  el.style.opacity = '0';
  el.style.transform = 'translateX(-10px)';
  setTimeout(removeFn, 320);
}

/** Dismiss mobile keyboard via readonly decoy input (blur unreliable). */
function _dismissKeyboard(input) {
  try {
    if (input) input.blur();
    const tmp = document.createElement('input');
    tmp.setAttribute('readonly', 'readonly');
    tmp.style.cssText = 'position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;border:0;padding:0;';
    document.body.appendChild(tmp);
    tmp.focus();
    setTimeout(() => { try { tmp.blur(); tmp.remove(); } catch {} }, 60);
  } catch {}
}

/** Reset category selector to "Auto". */
function _resetCategoryToAuto() {
  const sel = document.getElementById('research-category');
  if (sel) {
    sel.value = '';
    _refreshResearchPicker(sel.id);
  }
}

function _wireEvents(pane) {
  pane.querySelector('#research-start-btn').addEventListener('click', _handleStart);
  pane.querySelector('#research-add-btn').addEventListener('click', _handleAdd);
  pane.querySelectorAll('[data-research-tab]').forEach((tab) => {
    tab.addEventListener('click', () => { _setResearchTab(tab.dataset.researchTab); _noteView(); });
  });
  pane.querySelector('#research-history-search')?.addEventListener('input', (e) => {
    _historySearch = e.currentTarget.value;
    _renderJobs();
  });
  pane.querySelector('#research-history-sort')?.addEventListener('change', (e) => {
    _historySort = e.currentTarget.value;
    _renderJobs();
  });
  pane.querySelector('#research-history-select-btn')?.addEventListener('click', () => {
    _historySelectMode ? _exitHistorySelectMode() : _enterHistorySelectMode();
  });
  pane.querySelector('#research-history-select-all')?.addEventListener('change', (e) => {
    if (e.currentTarget.checked) _visibleHistoryIds.forEach(id => _historySelectedIds.add(id));
    else _visibleHistoryIds.forEach(id => _historySelectedIds.delete(id));
    _updateHistoryBulkBar();
    _renderJobs();
  });
  pane.querySelector('#research-history-bulk-cancel')?.addEventListener('click', _exitHistorySelectMode);
  pane.querySelector('#research-history-bulk-delete')?.addEventListener('click', _bulkDeleteHistory);
  pane.querySelector('#research-history-clear')?.addEventListener('click', (e) => {
    e.stopPropagation();
    _clearHistory();
  });

  pane.querySelector('#research-settings-toggle').addEventListener('click', () => {
    const body = document.getElementById('research-settings-body');
    const btn = document.getElementById('research-settings-toggle');
    if (!body || !btn) return;
    _settingsCollapsed = !_settingsCollapsed;
    body.style.display = _settingsCollapsed ? 'none' : '';
    btn.classList.toggle('collapsed', _settingsCollapsed);
    Storage.setBool('outis-research-settings-collapsed', _settingsCollapsed);
  });

  const queryInput = pane.querySelector('#research-query');
  queryInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      _handleStart();
    }
  });

  const endpointSelect = pane.querySelector('#research-endpoint');
  endpointSelect.addEventListener('change', () => _populateModels(endpointSelect.value));
  const modelSelect = pane.querySelector('#research-model');
  modelSelect.addEventListener('change', () => {
    const selected = modelSelect.options[modelSelect.selectedIndex];
    const endpointId = selected?.dataset.endpointId;
    if (endpointId && endpointSelect.value !== endpointId) {
      endpointSelect.value = endpointId;
      _refreshResearchPicker(endpointSelect.id);
    }
  });

  _setupResearchPickers(pane);

  _renderJobs();
  _probeProjects(pane);
}

async function _probeProjects(pane) {
  if (_projectsAvailable === null) {
    try {
      await projectApi.listProjects({ limit: 1 });
      _projectsAvailable = true;
    } catch (e) {
      _projectsAvailable = !projectApi.isMissingRoute(e);
    }
  }
  if (!_open || !pane.isConnected) return;
  const specRoot = pane.querySelector('#research-spec-root');
  const tab = pane.querySelector('[data-research-tab="topics"]');
  if (!_projectsAvailable) return;
  if (specRoot) {
    specRoot.hidden = false;
    projectForm.mountSpecForm(specRoot);
  }
  if (tab) tab.hidden = false;
  jobs.setProjectSpecProvider?.(() => projectForm.readSpec());
  const addBtn = pane.querySelector('#research-add-btn');
  if (addBtn) addBtn.hidden = true;
  const runsLabel = pane.querySelector('[data-runs-label]');
  if (runsLabel) runsLabel.textContent = 'Older runs';
  const runsDesc = pane.querySelector('[data-runs-desc]');
  if (runsDesc) runsDesc.textContent = 'Research from before Topics. New research is under Topics.';
  _renderJobs();
  _refreshTopicStats();
  if (_pendingProjectId) {
    const id = _pendingProjectId;
    _pendingProjectId = null;
    openProject(id, { initial: true });
  }
}

let _pendingProjectId = null;

/** Topic count and running state; research pings refresh it, backstop while a topic runs. */
async function _refreshTopicStats() {
  clearTimeout(_topicStatsTimer);
  _topicStatsTimer = null;
  if (!_projectsAvailable || !_open) return;
  let data;
  try { data = await projectApi.listProjects({ limit: 200 }); } catch { return; }
  if (!_open) return;
  const list = Array.isArray(data?.projects) ? data.projects : [];
  _topicStats = {
    total: Number(data?.total) || list.length,
    live: list.filter(p => projectApi.LIVE_STATUSES.has(p.status)).length,
  };
  const stats = document.getElementById('research-stats');
  if (stats) stats.textContent = _topicStats.total ? `${_topicStats.total} topic${_topicStats.total === 1 ? '' : 's'}` : '';
  const tabCount = document.getElementById('research-topics-count');
  if (tabCount) {
    tabCount.textContent = _topicStats.live ? `${_topicStats.live} running` : (_topicStats.total ? String(_topicStats.total) : '');
    tabCount.title = _topicStats.live ? 'Research running now' : '';
  }
  _syncResearchRail();
  if (_topicStats.live) _topicStatsTimer = setTimeout(_refreshTopicStats, TOPIC_STATS_POLL_MS);
}

const _progressOnly = (p) => Array.isArray(p.what) && p.what.length > 0 && p.what.every(w => w === 'progress');
liveWindow('research', 'research', () => {
  if (!_open) return;
  _refreshTopicStats();
  jobs.refreshLibrary?.({ force: true });
  if (_researchTab === 'topics') projectHub.liveRefresh();
}, { root: 'research-overlay', filter: (p) => !_progressOnly(p) });

/** Jobs for Runs tab: topic runs excluded when Topics exist. */
function _runsJobs() {
  const all = jobs.getJobs();
  if (!_projectsAvailable) return all;
  return all.filter(j => !(j.projectId || String(j.mode || '').startsWith('project')));
}

function _showProjectList() {
  const root = document.getElementById('research-projects-root');
  if (!root) return;
  projectHub.closeHub();
  projectHub.renderProjectList(root, { onOpen: (id) => { _showProjectHub(id); _noteView(); } });
}

function _showProjectHub(id, tab) {
  const root = document.getElementById('research-projects-root');
  if (!root) return;
  projectHub.openHub(root, id, { onBack: () => { _showProjectList(); _noteView(); }, onTab: () => _noteView(), tab });
}

/** Open panel on project `id` hub. */
export function openProject(id, { initial = false } = {}) {
  if (!id) return;
  if (!_open) {
    _pendingProjectId = id;
    openPanel();
    return;
  }
  if (_projectsAvailable === null) { _pendingProjectId = id; return; }
  _setResearchTab('topics', { keepHub: true });
  _showProjectHub(id);
  _noteView({ replace: initial });
}

function _viewState() {
  if (_researchTab === 'research') return null;
  const topic = _researchTab === 'topics' ? projectHub.currentProjectId() : null;
  return topic ? { tab: 'topics', topic, hubTab: projectHub.currentTab() || 'output' } : { tab: _researchTab };
}

function _noteView({ replace = false } = {}) {
  if (replace) replaceView('research', _viewState());
  else pushView('research', _viewState());
}

registerView('research', (state) => {
  if (!_open) return false;
  if (!state) { _setResearchTab('research'); return true; }
  if (state.topic) {
    if (!_projectsAvailable) return false;
    if (_researchTab !== 'topics') _setResearchTab('topics', { keepHub: true });
    if (projectHub.currentProjectId() === state.topic) projectHub.selectTab(state.hubTab);
    else _showProjectHub(state.topic, state.hubTab);
    return true;
  }
  if (state.tab === 'topics' && _researchTab === 'topics') { _showProjectList(); return true; }
  _setResearchTab(state.tab);
  return true;
});

function _setResearchTab(tab, { keepHub = false } = {}) {
  const pane = document.getElementById('research-pane');
  if (!pane) return;
  if (tab === 'topics' && !_projectsAvailable) tab = 'research';
  if (!['research', 'topics', 'runs'].includes(tab)) tab = 'research';
  const enteringHistory = tab === 'runs' && _researchTab !== 'runs';
  const enteringProjects = tab === 'topics' && _researchTab !== 'topics';
  _researchTab = tab;
  pane.classList.toggle('research-results-view', tab !== 'research');
  pane.querySelectorAll('[data-research-tab]').forEach((button) => {
    const selected = button.dataset.researchTab === tab;
    button.classList.toggle('active', selected);
    button.setAttribute('aria-selected', selected ? 'true' : 'false');
  });
  _tabStrip?.sync();
  pane.querySelectorAll('[data-research-panel]').forEach((panel) => {
    const selected = panel.dataset.researchPanel === tab;
    panel.classList.toggle('hidden', !selected);
    panel.hidden = !selected;
  });
  if (enteringHistory) _playHistoryCascade();
  if (enteringProjects && !keepHub) _showProjectList();
  if (tab !== 'topics') projectHub.closeHub();
  if (enteringProjects) _refreshTopicStats();
}

function _syncResearchTabs(allJobs) {
  const active = allJobs.filter(j => j.status === 'queued' || j.status === 'running');
  const history = allJobs.length - active.length;
  const activeSection = document.getElementById('research-active-section');
  const activeCount = document.getElementById('research-active-count');
  const historyCount = document.getElementById('research-history-count');
  if (activeSection) activeSection.hidden = active.length === 0;
  if (activeCount) activeCount.textContent = active.length ? `${active.length} active` : '';
  if (historyCount) historyCount.textContent = history ? history : '';
  const runsTab = document.querySelector('#research-pane [data-research-tab="runs"]');
  if (runsTab && _projectsAvailable) {
    runsTab.hidden = allJobs.length === 0;
    if (runsTab.hidden && _researchTab === 'runs') { _setResearchTab('topics'); return; }
  }
  _setResearchTab(_researchTab);
}

function _readSettings() {
  const category = document.getElementById('research-category')?.value || undefined;
  const settings = {
    max_rounds: parseInt(document.getElementById('research-rounds')?.value || '0', 10),
    search_provider: document.getElementById('research-search-provider')?.value || undefined,
    endpoint_id: document.getElementById('research-endpoint')?.value || undefined,
    model: document.getElementById('research-model')?.value || undefined,
    category: category || undefined,
  };
  const epSel = document.getElementById('research-endpoint');
  if (epSel && epSel.value) {
    const opt = epSel.options[epSel.selectedIndex];
    settings._endpointName = opt?.textContent || '';
  }
  const modelSel = document.getElementById('research-model');
  if (modelSel && modelSel.value) settings._modelName = modelSel.value;
  Object.keys(settings).forEach(k => { if (!settings[k]) delete settings[k]; });
  return settings;
}

function _handleAdd() {
  const queryEl = document.getElementById('research-query');
  const query = (queryEl?.value || '').trim();
  if (!query) { queryEl?.focus(); return; }
  _saveSettingsToStorage();
  jobs.addToQueue(query, _readSettings());
  _setResearchTab('runs'); _noteView();
  queryEl.value = '';
  queryEl.focus();
}

function _editJob(job) {
  const queryEl = document.getElementById('research-query');
  if (queryEl) {
    queryEl.value = job.query || '';
    queryEl.focus();
    queryEl.setSelectionRange(queryEl.value.length, queryEl.value.length);
  }
  const cat = job.category || '';
  const catSel = document.getElementById('research-category');
  if (catSel) catSel.value = cat;
  const s = job.settings || {};
  const roundsEl = document.getElementById('research-rounds');
  if (roundsEl && s.max_rounds) roundsEl.value = s.max_rounds;
  const spEl = document.getElementById('research-search-provider');
  if (spEl && s.search_provider) spEl.value = s.search_provider;
  const epEl = document.getElementById('research-endpoint');
  if (epEl && s.endpoint_id) {
    epEl.value = s.endpoint_id;
    _populateModels(s.endpoint_id);
  }
  const mEl = document.getElementById('research-model');
  if (mEl && s.model) mEl.value = s.model;
  _syncAllResearchPickers();
  jobs.removeJob(job.id);
  queryEl?.scrollIntoView({ behavior: 'smooth', block: 'center' });
}

async function _handleStart() {
  const queryEl = document.getElementById('research-query');
  const startBtn = document.getElementById('research-start-btn');
  const query = (queryEl?.value || '').trim();

  const queuedCount = jobs.getJobs().filter(j => j.status === 'queued').length;
  if (!query && queuedCount > 1) {
    _resetCategoryToAuto();
    if (window.innerWidth <= 768) _dismissKeyboard(queryEl);
    const total = jobs.getJobs().filter(j => j.status === 'queued').length;
    _setResearchTab('runs'); _noteView();
    _promptParallelOrSequential(total, startBtn);
    return;
  }

  const _setBusy = (busy) => {
    if (!startBtn) return;
    if (busy) {
      startBtn.disabled = true;
      startBtn.dataset._origHTML = startBtn.dataset._origHTML || startBtn.innerHTML;
      startBtn.innerHTML = '';
      try {
        const _wp = spinnerModule.createWhirlpool(14);
        _wp.element.style.cssText += ';vertical-align:middle;margin-right:5px;position:relative;top:-1px;';
        startBtn.appendChild(_wp.element);
      } catch {}
      startBtn.appendChild(document.createTextNode('Starting'));
      startBtn.classList.add('research-start-busy');
    } else {
      startBtn.disabled = false;
      startBtn.classList.remove('research-start-busy');
      if (startBtn.dataset._origHTML) {
        startBtn.innerHTML = startBtn.dataset._origHTML;
      }
    }
  };

  _setBusy(true);
  setTimeout(() => _setBusy(false), 1500);

  const _mobile = window.innerWidth <= 768;
  if (!query) {
    jobs.startAllQueued();
    _setResearchTab('runs'); _noteView();
    _resetCategoryToAuto();
    if (_mobile) _dismissKeyboard(queryEl);
    return;
  }
  _saveSettingsToStorage();
  const settings = _readSettings();
  if (_projectsAvailable) {
    _startProject(query, settings, queryEl);
    return;
  }
  queryEl.value = '';
  const startPromise = jobs.startJob(query, settings);
  _setResearchTab('runs'); _noteView();
  if (_mobile) _dismissKeyboard(queryEl); else queryEl.focus();
  _resetCategoryToAuto();
  startPromise.then((job) => {
    if (job?.status !== 'error') return;
    const detail = job.errorMsg || 'Unable to start research.';
    jobs.removeJob(job.id);
    queryEl.value = query;
    _setResearchTab('research'); _noteView({ replace: true });
    if (typeof uiModule !== 'undefined' && uiModule?.showError) {
      uiModule.showError(`Research did not start: ${detail}`);
    }
  }).catch((e) => {
    queryEl.value = query;
    _setResearchTab('research'); _noteView({ replace: true });
    if (typeof uiModule !== 'undefined' && uiModule?.showError) {
      uiModule.showError(`Research did not start: ${errorText(e, 'try again.')}`);
    }
  });
}

async function _startProject(query, settings, queryEl) {
  const spec = projectForm.readSpec();
  if (settings.max_rounds) spec.max_rounds = settings.max_rounds;
  if (settings.search_provider) spec.search_provider = settings.search_provider;
  if (settings.category) spec.category = settings.category;
  const body = { question: query, spec };
  if (settings.endpoint_id) body.endpoint_id = settings.endpoint_id;
  if (settings.model) body.model = settings.model;
  const sid = _sessionModule?.getCurrentSessionId?.();
  if (sid) body.session_id = sid;
  try {
    const res = await projectApi.createProject(body);
    queryEl.value = '';
    if (window.innerWidth <= 768) _dismissKeyboard(queryEl);
    _resetCategoryToAuto();
    if (res?.id) openProject(res.id);
    _refreshTopicStats();
  } catch (e) {
    if (typeof uiModule !== 'undefined' && uiModule?.showError) {
      uiModule.showError(`Research did not start: ${errorText(e, 'try again.')}`);
    } else {
      window.uiModule?.showToast?.(`Research did not start: ${errorText(e, 'try again.')}`);
    }
  }
}

async function _restoreSavedSettings() {
  const saved = _loadSettingsFromStorage() || {};
  if (saved.category !== undefined) {
    const catSel = document.getElementById('research-category');
    if (catSel) catSel.value = saved.category;
  }
  let configured = {};
  let choices = [];
  try {
    const { loadSpecs, loadValues } = await import('../settings/cards.js');
    const [specs, values] = await Promise.all([loadSpecs(), loadValues({ fresh: true })]);
    configured = values || {};
    choices = ((specs.research_search_provider || {}).choices || []).filter(c => c.value !== '');
  } catch (_) { /* lists usable without labels */ }
  const search = document.getElementById('research-search-provider');
  if (search) {
    const keep = search.value;
    const current = configured.research_search_provider || '';
    const hit = choices.find(c => c.value === current);
    const label = current ? (hit ? hit.label : current) : 'same as web search';
    search.replaceChildren(new Option(`Default (${label})`, ''), ...choices.map(c => new Option(c.label, c.value)));
    search.value = choices.some(c => c.value === keep) ? keep : '';
  }
  const role = configured.research_model ? configured.research_model : '';
  const ep = document.getElementById('research-endpoint');
  if (ep && ep.options[0] && ep.options[0].value === '') {
    const epName = (_endpoints.find(e => e.id === configured.research_endpoint_id) || {}).name || '';
    ep.options[0].textContent = epName ? `Default (${epName})` : 'Default (Research role)';
  }
  _modelDefaultLabel = role ? `Default (${role})` : 'Default (Research role)';
  const model = document.getElementById('research-model');
  if (model && model.options[0] && model.options[0].value === '') model.options[0].textContent = _modelDefaultLabel;
  _syncAllResearchPickers();
}

async function _loadEndpoints() {
  try {
    const res = await fetch(`${_apiBase}/api/model-endpoints`, { credentials: 'same-origin' });
    if (!res.ok) return;
    _endpoints = await res.json();
    const sel = document.getElementById('research-endpoint');
    if (!sel) return;
    _endpoints.filter(e => e.is_enabled && String(e.model_type || 'llm').toLowerCase() === 'llm').forEach(ep => {
      const opt = document.createElement('option');
      opt.value = ep.id;
      opt.textContent = ep.name || ep.base_url;
      sel.appendChild(opt);
    });
    _populateModels();
    _refreshResearchPicker(sel.id);
  } catch {}
}

function _populateModels(endpointId = '') {
  const sel = document.getElementById('research-model');
  if (!sel) return;
  const selectedModel = sel.value;
  sel.replaceChildren(new Option(_modelDefaultLabel, ''));
  const endpoints = _endpoints.filter(ep => (
    ep.is_enabled && String(ep.model_type || 'llm').toLowerCase() === 'llm'
  ));
  const seenModels = new Set();
  endpoints.forEach(ep => {
    sortModelIds(Array.isArray(ep.models) ? ep.models : []).forEach(model => {
      if (seenModels.has(model)) return;
      seenModels.add(model);
      const opt = document.createElement('option');
      opt.value = model;
      opt.dataset.endpointId = ep.id;
      opt.textContent = endpoints.length > 1
        ? `${model} · ${ep.name || ep.base_url}`
        : model;
      sel.appendChild(opt);
    });
  });
  if (selectedModel && Array.from(sel.options).some(option => option.value === selectedModel)) {
    sel.value = selectedModel;
  }
  _refreshResearchPicker(sel.id);
}


const _HISTORY_FILTERS = [
  ['all', 'All'],
  ['', 'Standard'],
  ['product', 'Product'],
  ['comparison', 'Comparison'],
  ['howto', 'How-to'],
  ['factcheck', 'Fact-check'],
  ['landscape', 'Landscape'],
];

function _historyCategory(job) {
  return job.category || '';
}

function _renderHistoryFilters(items) {
  const el = document.getElementById('research-history-filters');
  if (!el) return;
  const counts = new Map();
  items.forEach(job => counts.set(_historyCategory(job), (counts.get(_historyCategory(job)) || 0) + 1));
  el.innerHTML = _HISTORY_FILTERS
    .filter(([value]) => value === 'all' || counts.has(value))
    .map(([value, label]) => {
      const active = _historyFilter === value ? ' active' : '';
      const count = value === 'all' ? items.length : (counts.get(value) || 0);
      return `<button type="button" class="skills-summary-chip${active}" data-research-filter="${_esc(value)}" title="Show ${_esc(label.toLowerCase())} research"><span>${_esc(label)}</span><strong>${count}</strong></button>`;
    }).join('');
  el.querySelectorAll('[data-research-filter]').forEach(button => {
    button.addEventListener('click', () => {
      _historyFilter = button.dataset.researchFilter;
      _renderJobs();
    });
  });
}

function _getVisibleHistory(items) {
  const search = _historySearch.trim().toLowerCase();
  let visible = items.filter(job => {
    if (_historyFilter !== 'all' && _historyCategory(job) !== _historyFilter) return false;
    if (!search) return true;
    const haystack = [job.query, job.category, _CAT_LABELS[job.category] || '', job.status]
      .filter(Boolean).join(' ').toLowerCase();
    return haystack.includes(search);
  });
  const time = job => Number(job.startedAt) || 0;
  if (_historySort === 'oldest') visible.sort((a, b) => time(a) - time(b));
  else if (_historySort === 'sources') visible.sort((a, b) => (b.sources?.length ?? b.sourceCount ?? 0) - (a.sources?.length ?? a.sourceCount ?? 0) || time(b) - time(a));
  else if (_historySort === 'alpha') visible.sort((a, b) => (a.query || '').localeCompare(b.query || ''));
  else visible.sort((a, b) => time(b) - time(a));
  return visible;
}

function _updateHistoryBulkBar() {
  const bar = document.getElementById('research-history-bulk');
  const button = document.getElementById('research-history-select-btn');
  const count = document.getElementById('research-history-selected-count');
  const deleteButton = document.getElementById('research-history-bulk-delete');
  const all = document.getElementById('research-history-select-all');
  if (bar) bar.classList.toggle('hidden', !_historySelectMode);
  if (button) {
    button.classList.toggle('active', _historySelectMode);
    button.innerHTML = _historySelectMode ? `${_cancelIcon} Cancel` : `${_selectIcon} Select`;
  }
  if (count) count.textContent = `${_historySelectedIds.size} Selected`;
  if (deleteButton) deleteButton.disabled = _historySelectedIds.size === 0;
  if (all) all.checked = _visibleHistoryIds.length > 0 && _visibleHistoryIds.every(id => _historySelectedIds.has(id));
}

function _enterHistorySelectMode() {
  _historySelectMode = true;
  _historySelectedIds.clear();
  _updateHistoryBulkBar();
  _renderJobs();
}

function _exitHistorySelectMode() {
  _historySelectMode = false;
  _historySelectedIds.clear();
  _updateHistoryBulkBar();
  _renderJobs();
}

async function _deleteHistoryJobs(ids) {
  const selected = new Set(ids);
  const order = jobs.getJobs().map(job => job.id);
  const selectedJobs = jobs.getJobs().filter(job => selected.has(job.id));
  const trashed = new Set();
  const gone = new Set();
  await Promise.all(selectedJobs.filter(jobs.hasReport).map(async job => {
    try {
      const res = await fetch(`${_apiBase}/api/research/${job.id}`, { method: 'DELETE', credentials: 'same-origin' });
      const data = res.ok ? await res.json().catch(() => ({})) : {};
      if (data.trashed) trashed.add(job.id);
      else if (res.ok && data.deleted === false) gone.add(job.id);
    } catch {}
  }));
  const removed = selectedJobs.filter(job => !jobs.hasReport(job) || trashed.has(job.id) || gone.has(job.id));
  removed.forEach(job => jobs.removeJob(job.id, { dismiss: false }));
  const failed = selectedJobs.length - removed.length;
  if (failed) {
    window.uiModule?.showError?.(`${failed} research ${failed === 1 ? 'report' : 'reports'} could not be deleted.`);
    _renderJobs();
  }
  if (!removed.length) return;
  const n = removed.length;
  const noun = `research ${n === 1 ? 'report' : 'reports'}`;
  undoToast(trashed.size ? `${n} ${noun} moved to Trash` : `${n} ${noun} removed from history`, 'research', [...trashed], {
    onRestored: () => jobs.restoreJobs(removed, order),
  });
}

async function _bulkDeleteHistory() {
  if (!_historySelectedIds.size) return;
  const ids = [..._historySelectedIds];
  await _deleteHistoryJobs(ids);
  _exitHistorySelectMode();
}

async function _clearHistory() {
  const history = jobs.getJobs().filter(job => job.status !== 'queued' && job.status !== 'running');
  if (!history.length) return;
  await _deleteHistoryJobs(history.map(job => job.id));
}

function _renderJobs() {
  _syncResearchRail();
  const allJobs = _runsJobs();
  const activeList = document.getElementById('research-active-list');
  const pastList = document.getElementById('research-past-list');
  if (!activeList || !pastList) return;

  const active = allJobs.filter(j => j.status === 'queued' || j.status === 'running');
  const past = allJobs.filter(j => j.status !== 'queued' && j.status !== 'running').reverse();
  const visiblePast = _getVisibleHistory(past);
  _visibleHistoryIds = visiblePast.map(job => job.id);
  _renderHistoryFilters(past);
  _syncResearchTabs(allJobs);

  const openActiveOverflowIds = new Set(
    [...activeList.querySelectorAll('.research-job-overflow.open')]
      .map(overflow => overflow.closest('[data-job-id]')?.dataset.jobId)
      .filter(Boolean),
  );
  activeList.querySelectorAll('.research-job-overflow.open').forEach((overflow) => {
    overflow.querySelector('.research-job-more')?.click();
  });

  activeList.innerHTML = '';
  pastList.innerHTML = '';

  const statsEl = document.getElementById('research-stats');
  if (statsEl && _projectsAvailable === false) {
    statsEl.textContent = past.length ? `${past.length} research` : '';
  }
  const historyHeadCount = document.getElementById('research-history-head-count');
  if (historyHeadCount) historyHeadCount.textContent = `${visiblePast.length} of ${past.length}`;
  _historySelectedIds.forEach(id => {
    if (!past.some(job => job.id === id)) _historySelectedIds.delete(id);
  });
  _updateHistoryBulkBar();

  const queued = active.filter(j => j.status === 'queued');
  const startBtn = document.getElementById('research-start-btn');
  if (startBtn && !startBtn.classList.contains('research-start-busy')) {
    startBtn.innerHTML = queued.length > 1
      ? `${_playIcon} Start All (${queued.length})`
      : `${_playIcon} Start`;
    startBtn.dataset._origHTML = startBtn.innerHTML;
  }

  const liveIds = new Set(allJobs.filter(j => j.status === 'running').map(j => j.id));
  for (const jobId of _collapsedActiveJobIds) {
    if (!liveIds.has(jobId)) _collapsedActiveJobIds.delete(jobId);
  }
  for (const [jobId, entry] of _jobSynapses) {
    if (liveIds.has(jobId)) continue;
    try { entry.synapse.complete(); } catch {}
    setTimeout(() => { try { entry.synapse.destroy(); } catch {} }, 800);
    _jobSynapses.delete(jobId);
  }

  const appendCards = (list, items, emptyText) => {
    if (!items.length) {
      list.replaceChildren(emptyState({ icon: 'research', text: emptyText, className: 'research-empty' }));
      return;
    }
    items.forEach(job => list.appendChild(_buildJobCard(job)));
  };
  appendCards(activeList, active, 'No active research.');
  ticker.scan(activeList, '.research-job-time[data-since]');
  appendCards(pastList, visiblePast, past.length ? 'No research matches your filters.' : 'No research history yet.');
  openActiveOverflowIds.forEach((jobId) => {
    activeList.querySelector(`[data-job-id="${CSS.escape(jobId)}"] .research-job-more`)?.click();
  });
  if (_historyCascadePending && _researchTab === 'runs') _playHistoryCascade();
}

/** Parallel / sequential popover at Start-All; flips up if no room. */
function _promptParallelOrSequential(count, anchorBtn) {
  const existing = document.getElementById('research-run-mode-popover');
  if (existing) { existing.remove(); return; }
  if (!anchorBtn) return;

  const rect = anchorBtn.getBoundingClientRect();
  const pop = document.createElement('div');
  pop.id = 'research-run-mode-popover';
  pop.className = 'research-run-mode-popover';
  const ICON_PARALLEL = svgIcon('menu');
  const ICON_SEQUENTIAL = svgIcon('list');
  pop.innerHTML =
    '<button class="research-run-mode-row" data-mode="parallel">' + ICON_PARALLEL + '<span class="rrm-title">Parallel</span></button>'
    + '<button class="research-run-mode-row" data-mode="sequential">' + ICON_SEQUENTIAL + '<span class="rrm-title">Sequential</span></button>';
  document.body.appendChild(pop);

  const placed = placeNear(rect, pop, { align: 'end', gap: 6 });
  pop.classList.add(placed?.side === 'above' ? 'rrm-up' : 'rrm-down');

  let unregister = () => {};
  const close = () => {
    pop.remove();
    unregister();
    unregister = () => {};
  };
  unregister = bindMenuDismiss(pop, close, e => !(pop.contains(e.target) || e.target === anchorBtn));

  pop.querySelectorAll('.research-run-mode-row').forEach(b => {
    b.addEventListener('click', () => {
      const mode = b.dataset.mode;
      close();
      if (mode === 'parallel') jobs.startAllQueued();
      else jobs.startAllQueuedSequential();
    });
  });
}

function _buildJobCard(job) {
  const card = document.createElement('div');
  const standardVariant = !job.category ? _researchVisualVariant(job) : null;
  const isHistoryCard = job.status !== 'queued' && job.status !== 'running';
  card.className = `doclib-card memory-item research-job-card ${job.status}${job._fromLibrary ? ' from-library' : ''}${standardVariant !== null ? ` research-standard research-standard-v${standardVariant}` : ''}`;
  card.dataset.jobId = job.id;
  if (job.category) card.dataset.category = job.category;

  const elapsed = fmtElapsed(jobs.elapsedMs(job) ?? job.elapsed ?? 0);
  const modelTag = (job.modelName || job.settings?._modelName)
    ? `<span class="research-job-model">${_esc(job.modelName || job.settings._modelName)}</span>` : '';

  if (job.status === 'queued') {
    const rounds = job.settings?.max_rounds;
    const roundsLabel = rounds === -1 ? 'Explain only' : (!rounds ? 'Auto rounds' : `${rounds} rounds`);
    const epName = job.settings?._endpointName || '';
    const mName = job.settings?._modelName || '';
    const meta = [mName, epName, roundsLabel].filter(Boolean).join(' -- ');
    card.innerHTML = `
      <div class="research-job-header">
        <span class="research-job-query">${_esc(job.query)}</span>
      </div>
      <div class="research-job-queued-meta">${_esc(meta)}</div>
      <div class="research-job-actions">
        <button class="research-job-action" data-action="start" title="Start">${_playIcon} Start</button>
        <button class="research-job-action" data-action="edit" title="Edit query">${_editIcon} Edit</button>
        ${_jobOverflowHTML([{ action: 'remove', icon: _cancelIcon, label: 'Remove from queue' }])}
      </div>
    `;
    const overflow = _wireJobOverflow(card);
    card.querySelector('[data-action="start"]').addEventListener('click', (e) => {
      e.stopPropagation(); jobs.startQueued(job.id);
    });
    card.querySelector('[data-action="edit"]').addEventListener('click', (e) => {
      e.stopPropagation(); _editJob(job);
    });
    card.querySelector('[data-menu-action="remove"]').addEventListener('click', (e) => {
      e.stopPropagation(); overflow.close(); jobs.removeJob(job.id);
    });

  } else if (job.status === 'running') {
    const userMaxR = job.settings?.max_rounds || 0;
    const phase = _esc(jobs.phaseText(job));
    const round = job.progress?.round || 0;
    const barCap = userMaxR || 8;
    const explainOnly = job.mode === 'explain' || job.settings?.max_rounds === -1;
    const pct = explainOnly ? 68 : Math.min(100, Math.round((round / barCap) * 100));
    const hasLiveNavigationTrace = Array.isArray(job.navigation_trace) && job.navigation_trace.length;
    const hasLiveActionTrace = Array.isArray(job.action_trace) && job.action_trace.length;
    const liveTrace = hasLiveNavigationTrace || hasLiveActionTrace
      ? `<div class="research-navigation-trace research-navigation-trace-live">${_renderNavigationTrace(job.navigation_trace, job.action_trace)}</div>`
      : '';
    const expanded = !_collapsedActiveJobIds.has(job.id);
    card.classList.toggle('research-active-expanded', expanded);
    card.innerHTML = `
      <div class="research-job-header research-active-card-header" role="button" tabindex="0" aria-expanded="${expanded}" title="${expanded ? 'Hide live research' : 'Show live research'}">
        <span class="research-job-query">${_esc(job.query)}</span>
        ${modelTag}
        <span class="research-job-time" ${jobs.clockAttrs(job)}>${elapsed}</span>
        <span class="research-active-card-chevron" aria-hidden="true">${expanded ? _vizCollapseIcon : _vizExpandIcon}</span>
        ${_jobOverflowHTML([{ action: 'cancel', icon: _cancelIcon, label: 'Cancel research', danger: true }])}
      </div>
      <div class="research-active-detail"${expanded ? '' : ' hidden'}>
        <div class="research-job-phase">${phase}</div>
        <div class="research-job-synapse-host" data-synapse-host="${job.id}"></div>
        <div class="research-progress-bar"><div class="research-progress-fill" style="width:${pct}%"></div></div>
        ${liveTrace}
      </div>
    `;
    const overflow = _wireJobOverflow(card);
    card.querySelector('[data-menu-action="cancel"]').addEventListener('click', (e) => {
      e.stopPropagation(); overflow.close(); jobs.cancelJob(job.id);
    });
    const header = card.querySelector('.research-active-card-header');
    const toggleDetail = () => {
      const shouldExpand = _collapsedActiveJobIds.has(job.id);
      if (shouldExpand) _collapsedActiveJobIds.delete(job.id);
      else _collapsedActiveJobIds.add(job.id);
      const detail = card.querySelector('.research-active-detail');
      card.classList.toggle('research-active-expanded', shouldExpand);
      detail.hidden = !shouldExpand;
      header.setAttribute('aria-expanded', shouldExpand ? 'true' : 'false');
      header.setAttribute('title', shouldExpand ? 'Hide live research' : 'Show live research');
      header.querySelector('.research-active-card-chevron').innerHTML = shouldExpand ? _vizCollapseIcon : _vizExpandIcon;
    };
    header.addEventListener('click', (e) => {
      if (e.target.closest('button, .research-job-menu')) return;
      toggleDetail();
    });
    header.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      e.preventDefault();
      toggleDetail();
    });
    const host = card.querySelector('.research-job-synapse-host');
    let entry = _jobSynapses.get(job.id);
    if (!entry) {
      const synapse = createResearchSynapse(host, {
        query: job.query || '',
        startedAt: job.startedAt || Date.now(),
        compact: true,
      });
      entry = { synapse, status: 'running' };
      _jobSynapses.set(job.id, entry);
    } else {
      host.appendChild(entry.synapse.element);
    }
    if (job.progress) {
      entry.synapse.setPhase(job.progress.phase, job.progress);
      if (typeof job.progress.round === 'number') entry.synapse.setRound(job.progress.round);
      if (typeof job.progress.total_sources === 'number') entry.synapse.setSourceCount(job.progress.total_sources);
    }
    entry.synapse.setWords?.(jobs.phaseText(job));

  } else if (jobs.hasReport(job)) {
    const srcCount = job.sources?.length ?? job.sourceCount ?? 0;
    const explainOnly = job.mode === 'explain' || job.settings?.max_rounds === -1;
    const stopped = job.status === 'stopped';
    const failed = srcCount === 0 && !explainOnly && !stopped;
    if (failed) card.classList.add('research-job-failed');
    const doneBadge = '';
    const failNote = stopped
      ? `<div class="research-job-failnote research-job-stopnote">${_esc(jobs.stoppedLabel(job))}</div>`
      : failed
      ? `<div class="research-job-failnote">Couldn't extract, try again or change Settings.</div>`
      : '';
    const thumbSource = (job.sources || []).find(s => s && (s.image || s.og_image));
    const thumbUrl = job.thumbnail || thumbSource?.image || thumbSource?.og_image || '';
    const thumbnail = thumbUrl
      ? `<span class="research-job-thumb-frame"><img class="research-job-thumb" src="${_esc(thumbUrl)}" alt="" loading="lazy" referrerpolicy="no-referrer"></span>`
      : '';
    card.innerHTML = `
      <div class="research-job-header">
        <span class="research-job-query">${_esc(job.query)}</span>${doneBadge}
        <button type="button" class="automation-status-badge automation-state-badge research-job-report-badge" data-action="report" title="Open visual report">${_externalIcon}<span class="automation-state-label">Visual</span></button>
        <button type="button" class="automation-status-badge automation-state-badge research-job-discuss-badge" data-action="chat" title="Open follow-up chat with this research as context">${_chatIcon}<span class="automation-state-label">Chat</span></button>
        ${_jobOverflowHTML([
          { action: 'copy', icon: _copyIcon, label: 'Copy report' },
          { action: 'dismiss', icon: _cancelIcon, label: 'Hide from list' },
          { action: 'delete', icon: _trashIcon, label: 'Move to Trash', danger: true },
        ])}
      </div>
      <div class="research-job-summary">${thumbnail}<div class="research-job-summary-copy"><span class="research-job-meta">${elapsed} · ${explainOnly ? 'model only' : `${srcCount} sources`}</span>${failNote}</div></div>
    `;
    const thumbFrame = card.querySelector('.research-job-thumb-frame');
    if (thumbFrame && thumbUrl) {
      thumbFrame.setAttribute('role', 'button');
      thumbFrame.setAttribute('tabindex', '0');
      thumbFrame.setAttribute('title', 'Open visual report');
      const openReport = (e) => {
        e.preventDefault();
        e.stopPropagation();
        window.open(`${_apiBase}/api/research/report/${job.id}`, '_blank');
      };
      thumbFrame.addEventListener('click', openReport);
      thumbFrame.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') openReport(e);
      });
    }
    const overflow = _wireJobOverflow(card);
    card.querySelector('[data-menu-action="copy"]').addEventListener('click', async (e) => {
      e.stopPropagation();
      const btn = e.currentTarget;
      if (!job.result) await _ensureResult(job);
      _copyResult(job, btn);
      overflow.close();
    });
    card.querySelector('[data-action="report"]').addEventListener('click', (e) => {
      e.stopPropagation();
      window.open(`${_apiBase}/api/research/report/${job.id}`, '_blank');
    });
    card.querySelector('[data-action="chat"]').addEventListener('click', (e) => {
      e.stopPropagation();
      _chatAboutResearch(job.id, e.currentTarget);
    });
    card.querySelector('[data-menu-action="delete"]').addEventListener('click', (e) => {
      e.stopPropagation();
      overflow.close();
      _animateOutThenRemove(card, () => { _deleteHistoryJobs([job.id]); });
    });
    card.querySelector('[data-menu-action="dismiss"]').addEventListener('click', (e) => {
      e.stopPropagation();
      overflow.close();
      _animateOutThenRemove(card, () => jobs.removeJob(job.id));
    });

  } else {
    const errMsg = job.errorMsg ? `<span class="research-job-error research-job-title-error" title="${_esc(job.errorMsg)}">${_esc(job.errorMsg)}</span>` : '';
    card.innerHTML = `
      <div class="research-job-header">
        <span class="research-job-query">${_esc(job.query)}</span>
        ${errMsg}
        <button type="button" class="automation-status-badge automation-state-badge research-job-retry-badge" data-action="retry" title="Retry">${_retryIcon}<span class="automation-state-label">Retry</span></button>
        <button type="button" class="automation-status-badge automation-state-badge research-job-edit-badge" data-action="edit" title="Edit and retry">${_editIcon}<span class="automation-state-label">Edit</span></button>
        ${_jobOverflowHTML([{ action: 'dismiss', icon: _cancelIcon, label: 'Hide from list' }])}
      </div>
    `;
    const overflow = _wireJobOverflow(card);
    card.querySelector('[data-action="retry"]').addEventListener('click', (e) => {
      e.stopPropagation();
      jobs.retryJob(job.id);
      _setResearchTab('runs'); _noteView();
    });
    card.querySelector('[data-action="edit"]').addEventListener('click', (e) => {
      e.stopPropagation(); _editJob(job);
    });
    card.querySelector('[data-menu-action="dismiss"]').addEventListener('click', (e) => {
      e.stopPropagation(); overflow.close(); jobs.removeJob(job.id);
    });
  }

  if (_historySelectMode && isHistoryCard) {
    const header = card.querySelector('.research-job-header');
    if (header) {
      const label = document.createElement('label');
      label.className = 'research-history-card-select';
      label.title = 'Select research';
      label.innerHTML = `<input type="checkbox" class="memory-select-cb research-history-select-cb" ${_historySelectedIds.has(job.id) ? 'checked' : ''} aria-label="Select research">`;
      // Never consume selection clicks
      const stopCardInteraction = (e) => e.stopPropagation();
      ['pointerdown', 'mousedown', 'click'].forEach(type => label.addEventListener(type, stopCardInteraction));
      const checkbox = label.querySelector('input');
      checkbox.addEventListener('click', stopCardInteraction);
      checkbox.addEventListener('change', (e) => {
        if (e.currentTarget.checked) _historySelectedIds.add(job.id);
        else _historySelectedIds.delete(job.id);
        _updateHistoryBulkBar();
      });
      header.prepend(label);
      card.classList.add('research-history-selectable');
      card.addEventListener('click', (e) => {
        if (e.target.closest('button, a, input, label, .research-job-menu')) return;
        checkbox.checked = !checkbox.checked;
        checkbox.dispatchEvent(new Event('change', { bubbles: true }));
      });
    }
  }

  return card;
}

const _CAT_ICONS = {
  product:    svgIcon('lock', { size: null }),
  comparison: svgIcon('split-columns', { size: null }),
  howto:      svgIcon('list-checks', { size: null }),
  landscape:  svgIcon('layout-grid', { size: null }),
  factcheck:  svgIcon('shield-check', { size: null }),
};

const _CAT_LABELS = {
  product: 'Product',
  comparison: 'Comparison',
  howto: 'How-to Guide',
  landscape: 'Landscape',
  factcheck: 'Fact-check',
};

const _STANDARD_CAT_ICON = svgIcon('zoom-in', { size: null });

function _jobOverflowHTML(items) {
  const orderedItems = orderActionMenuItems(items);
  const menuItems = orderedItems.map((item, index) => `${index > 0 && actionMenuRank(item) >= 700 && actionMenuRank(orderedItems[index - 1]) < 700 ? '<div class="dropdown-divider"></div>' : ''}<button type="button" role="menuitem" data-menu-action="${item.action}" class="dropdown-item-compact${item.danger ? ' dropdown-item-danger' : ''}">${item.icon}<span>${item.label}</span></button>`).join('');
  return `
    <div class="research-job-overflow">
      <button type="button" class="research-job-action research-job-more" data-action="more" title="More actions" aria-label="More actions" aria-haspopup="menu" aria-expanded="false">${_moreIcon}</button>
      <div class="dropdown session-dropdown-menu research-job-menu" role="menu" hidden>
        ${menuItems}
      </div>
    </div>`;
}

function _wireJobOverflow(card) {
  const wrap = card.querySelector('.research-job-overflow');
  const button = wrap?.querySelector('.research-job-more');
  const menu = wrap?.querySelector('.research-job-menu');
  if (!wrap || !button || !menu) return { close() {} };
  let unregister = () => {};
  const close = () => {
    menu.hidden = true;
    menu.style.display = 'none';
    wrap.classList.remove('open');
    button.setAttribute('aria-expanded', 'false');
    unregister();
    unregister = () => {};
  };
  const open = () => {
    document.querySelectorAll('.research-job-overflow.open').forEach(other => {
      if (other !== wrap) other.querySelector('.research-job-more')?.click();
    });
    menu.hidden = false;
    menu.style.display = 'block';
    wrap.classList.add('open');
    button.setAttribute('aria-expanded', 'true');
    unregister = bindMenuDismiss(menu, () => { close(); button.focus(); }, e => !wrap.contains(e.target));
    menu.querySelector('button')?.focus();
  };
  button.addEventListener('click', e => {
    e.preventDefault();
    e.stopPropagation();
    menu.hidden ? open() : close();
  });
  menu.addEventListener('click', e => e.stopPropagation());
  return { close };
}

function _researchPickerIcon(selectId, value) {
  if (selectId === 'research-category') return value ? (_CAT_ICONS[value] || '') : _STANDARD_CAT_ICON;
  if (selectId === 'research-search-provider') return value ? searchProviderLogo(value) : _searchIcon;
  return '';
}

function _closeResearchPickers(exceptId = '') {
  _researchPickers.forEach((picker, id) => {
    if (id !== exceptId) picker.close();
  });
}

function _refreshResearchPicker(selectId) {
  _researchPickers.get(selectId)?.refresh();
}

function _syncAllResearchPickers() {
  _researchPickers.forEach(picker => picker.refresh());
}

function _setupResearchPickers(pane) {
  const ids = [
    'research-rounds',
    'research-category',
    'research-search-provider',
    'research-endpoint',
    'research-model',
  ];
  ids.forEach(id => {
    const select = pane.querySelector(`#${id}`);
    if (!select || select.dataset.researchPickerBound === '1') return;
    select.dataset.researchPickerBound = '1';
    select.classList.add('research-native-select');

    const picker = document.createElement('div');
    picker.className = 'research-picker';
    const menuId = `${id}-menu`;
    picker.innerHTML = `
      <button type="button" class="research-picker-btn" aria-haspopup="listbox" aria-expanded="false" aria-controls="${menuId}">
        <span class="research-picker-current"></span>
        ${_chevronIcon}
      </button>
      <div class="research-picker-menu" id="${menuId}" role="listbox" hidden></div>
    `;
    select.insertAdjacentElement('afterend', picker);

    const button = picker.querySelector('.research-picker-btn');
    const current = picker.querySelector('.research-picker-current');
    const menu = picker.querySelector('.research-picker-menu');
    let unregister = () => {};
    const close = () => {
      menu.hidden = true;
      picker.classList.remove('open');
      button.setAttribute('aria-expanded', 'false');
      unregister();
      unregister = () => {};
    };
    const focusItem = (offset) => {
      const items = Array.from(menu.querySelectorAll('.research-picker-option'));
      if (!items.length) return;
      const currentIndex = Math.max(0, items.indexOf(document.activeElement));
      items[(currentIndex + offset + items.length) % items.length].focus();
    };
    const open = () => {
      _closeResearchPickers(id);
      menu.hidden = false;
      picker.classList.add('open');
      button.setAttribute('aria-expanded', 'true');
      unregister = bindMenuDismiss(menu, close, e => picker.contains(e.target));
      menu.querySelector('.active')?.focus();
    };
    const selectValue = (value) => {
      if (select.value !== value) {
        select.value = value;
        select.dispatchEvent(new Event('change', { bubbles: true }));
      }
      refresh();
      close();
      button.focus();
    };
    const refresh = () => {
      const selected = select.options[select.selectedIndex] || select.options[0];
      if (!selected) return;
      const icon = _researchPickerIcon(id, selected.value);
      current.innerHTML = `${icon ? `<span class="research-picker-icon">${icon}</span>` : ''}<span class="research-picker-label">${_esc(selected.textContent)}</span>`;
      menu.innerHTML = Array.from(select.options).map(option => {
        const optionIcon = _researchPickerIcon(id, option.value);
        const active = option.value === select.value ? ' active' : '';
        const safeValue = _esc(option.value);
        return `<button type="button" class="research-picker-option${active}" role="option" aria-selected="${option.value === select.value}" data-value="${safeValue}">${optionIcon ? `<span class="research-picker-icon">${optionIcon}</span>` : ''}<span>${_esc(option.textContent)}</span><span class="research-picker-check">&#10003;</span></button>`;
      }).join('');
      menu.querySelectorAll('.research-picker-option').forEach(optionButton => {
        optionButton.addEventListener('click', e => {
          e.preventDefault();
          e.stopPropagation();
          selectValue(optionButton.dataset.value || '');
        });
        optionButton.addEventListener('keydown', e => {
          if (e.key === 'ArrowDown') { e.preventDefault(); focusItem(1); }
          else if (e.key === 'ArrowUp') { e.preventDefault(); focusItem(-1); }
          else if (e.key === 'Home') { e.preventDefault(); menu.querySelector('.research-picker-option')?.focus(); }
          else if (e.key === 'End') { e.preventDefault(); Array.from(menu.querySelectorAll('.research-picker-option')).pop()?.focus(); }
          else if (e.key === 'Escape') { e.preventDefault(); close(); button.focus(); }
        });
      });
    };

    button.addEventListener('click', e => {
      e.preventDefault();
      e.stopPropagation();
      menu.hidden ? open() : close();
    });
    button.addEventListener('keydown', e => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        open();
      } else if (e.key === 'Escape') {
        e.preventDefault();
        close();
      }
    });
    select.addEventListener('change', refresh);
    const controller = { close, refresh };
    _researchPickers.set(id, controller);
    refresh();
  });
}

function _researchVisualVariant(job) {
  return 0;
}

function _renderResult(job) {
  if (!job.result) return loadingHtml('Loading result…');
  const cat = job.category || '';
  const isStandard = !cat;
  const catIcon = _CAT_ICONS[cat] || (isStandard ? _STANDARD_CAT_ICON : '');
  const catLabel = _CAT_LABELS[cat] || (isStandard ? 'Research' : '');
  const heroVariant = isStandard ? ` research-hero-v${_researchVisualVariant(job)}` : '';

  let html = '';

  if (cat && catIcon) {
    html += `
      <div class="research-hero research-hero-${cat}">
        <span class="research-hero-icon">${catIcon}</span>
        <div class="research-hero-text">
          <div class="research-hero-label">${catLabel}</div>
          <div class="research-hero-query">${_esc(job.query)}</div>
        </div>
      </div>
    `;
  } else if (isStandard && catIcon) {
    html += `
      <div class="research-hero research-hero-standard${heroVariant}">
        <span class="research-hero-icon">${catIcon}</span>
        <div class="research-hero-text">
          <div class="research-hero-label">${catLabel}</div>
          <div class="research-hero-query">${_esc(job.query)}</div>
        </div>
      </div>
    `;
  }

  if (job.sources?.length) {
    html += '<div class="research-job-sources">';
    for (const s of job.sources.slice(0, 10)) {
      const title = _esc(s.title || s.url || '');
      const url = _safeSourceHref(s.url);
      const badges = _researchSourceBadges(s);
      html += url
        ? `<a href="${url}" target="_blank" rel="noopener" class="research-source-link">${title}${badges}</a>`
        : `<span class="research-source-link">${title}${badges}</span>`;
    }
    if (job.sources.length > 10) html += `<span class="research-source-more">+${job.sources.length - 10} more</span>`;
    html += '</div>';
  }
  if (job.source_state) {
    html += `<div class="research-source-state">${_esc(job.source_state)}</div>`;
  }
  if (Array.isArray(job.navigation_trace) && job.navigation_trace.length) {
    html += `<div class="research-navigation-trace">${_renderNavigationTrace(job.navigation_trace, job.action_trace)}</div>`;
  } else if (Array.isArray(job.action_trace) && job.action_trace.length) {
    html += `<div class="research-navigation-trace">${_renderActionTrace(job.action_trace)}</div>`;
  }

  const bodyCls = `research-job-report-body${cat ? ' research-body-' + cat : ''}`;
  if (_markdownModule) {
    html += `<div class="${bodyCls}">${_markdownModule.renderContent(job.result)}</div>`;
  } else {
    html += `<div class="${bodyCls}"><pre>${_esc(job.result)}</pre></div>`;
  }
  return html;
}

async function _ensureResult(job) {
  if (job.result) return;
  try {
    const res = await fetch(`${_apiBase}/api/research/result-peek/${job.id}`, {
      method: 'POST', credentials: 'same-origin',
    });
    if (!res.ok) return;
    const d = await res.json();
    job.result = d.result;
    job.sources = d.sources;
    job.findings = d.raw_findings;
    job.analyzed_urls = d.analyzed_urls;
    job.source_state = d.source_state;
    job.source_coverage = d.source_coverage || {};
    job.navigation_trace = d.navigation_trace;
    job.action_trace = d.action_trace;
  } catch {}
}

function _renderActionTrace(trace) {
  const rows = (Array.isArray(trace) ? trace : []).slice(-8).map((item) => {
    const round = Number.isFinite(Number(item.round)) ? `Round ${Number(item.round)}` : 'Plan';
    const tool = _esc(item.tool || 'tool');
    const target = _esc(item.query || item.url || '');
    const skipped = item.status === 'skipped';
    const label = skipped ? `${tool}: ${target}` : `${tool}: ${target}`;
    const requestedMeta = item.requested_by && item.requested_by !== item.tool
      ? `via ${_esc(item.requested_by)}`
      : '';
    const meta = skipped
      ? `<span class="research-nav-meta">skipped${item.reason ? ` · ${_esc(item.reason)}` : ''}</span>`
      : (item.source ? `<span class="research-nav-meta">${_esc(item.source)}${requestedMeta ? ` · ${requestedMeta}` : ''}</span>` : (requestedMeta ? `<span class="research-nav-meta">${requestedMeta}</span>` : ''));
    return `<div class="research-nav-row research-action-row${skipped ? ' research-action-skipped' : ''}"><span class="research-nav-tool">${round}</span><span class="research-nav-target">${label}</span>${meta}</div>`;
  }).join('');
  return rows;
}

function _renderNavigationTrace(trace, actionTrace = []) {
  const plan = _renderActionTrace(actionTrace);
  const navigation = Array.isArray(trace) ? trace : [];
  const rows = navigation.slice(-8).map((item) => {
    const tool = _esc(item.tool || 'tool');
    const status = _esc(item.status || 'unknown');
    const target = _esc(item.query || item.title || item.url || '');
    const meta = [];
    if (Number.isFinite(Number(item.results))) meta.push(`${Number(item.results)} results`);
    if (item.source_kind) meta.push(_esc(item.source_kind));
    if (Number.isFinite(Number(item.source_score))) meta.push(`${Number(item.source_score)}/100`);
    if (item.retrieval && item.retrieval !== 'fetch') meta.push(_esc(item.retrieval));
    const metaHtml = meta.length ? `<span class="research-nav-meta">${meta.join(' · ')}</span>` : '';
    return `<div class="research-nav-row"><span class="research-nav-tool">${tool}</span><span class="research-nav-target">${target}</span><span class="research-nav-status">${status}</span>${metaHtml}</div>`;
  }).join('');
  const navigationHtml = rows
    ? `<div class="research-nav-title">Navigation</div>${rows}`
    : '';
  return `${plan}${plan && navigationHtml ? '<div class="research-nav-spacer"></div>' : ''}${navigationHtml}`;
}

async function _copyResult(job, btn) {
  if (!job.result) return;
  let text = `# ${job.query}\n\n${job.result}`;
  if (job.findings?.length) {
    text += '\n\n---\n## Raw Findings\n';
    for (const f of job.findings) {
      text += `\n### ${f.title || 'Untitled'}\nSource: ${f.url || ''}\n${f.summary || ''}\n`;
    }
  }
  if (job.sources?.length) {
    const srcList = job.sources.map(s => `- [${s.title || s.url}](${s.url})`).join('\n');
    text += `\n\n---\n## Sources\n${srcList}`;
  }
  let ok = false;
  try { ok = await copyText(text); } catch (_) { ok = false; }
  if (btn) {
    const orig = btn.innerHTML;
    if (ok) {
      btn.innerHTML = svgIcon('check', { size: 12 });
      btn.classList.add('research-job-action-copied');
      setTimeout(() => { btn.innerHTML = orig; btn.classList.remove('research-job-action-copied'); }, 2000);
    } else {
      btn.innerHTML = `${_cancelIcon} Failed`;
      setTimeout(() => { btn.innerHTML = orig; }, 2000);
    }
  }
}


async function _chatAboutResearch(researchId, btn) {
  if (!researchId) return;
  const origLabel = btn ? btn.innerHTML : '';
  let whirlpool = null;
  if (btn) {
    btn.disabled = true;
    btn.setAttribute('aria-busy', 'true');
    btn.innerHTML = '';
    try {
      whirlpool = spinnerModule.createWhirlpool(13);
      whirlpool.element.style.cssText += ';margin:0;';
      btn.appendChild(whirlpool.element);
    } catch {
      btn.innerHTML = origLabel;
    }
  }
  try {
    const payload = await apiJson(`${_apiBase}/api/research/spinoff/${researchId}`, { method: 'POST' });
    if (_sessionModule && _sessionModule.selectSession && payload.session_id) {
      if (_sessionModule.loadSessions) await _sessionModule.loadSessions().catch(() => {});
      await _sessionModule.selectSession(payload.session_id);
      closePanel();
    } else if (payload.session_id) {
      window.location.hash = '#' + payload.session_id;
      window.location.reload();
    } else {
      throw new Error('Server returned no session id');
    }
  } catch (e) {
    if (whirlpool) whirlpool.destroy();
    if (btn) { btn.disabled = false; btn.removeAttribute('aria-busy'); btn.innerHTML = origLabel; }
    const msg = `The follow-up chat could not be started: ${errorText(e, 'try again.')}`;
    if (window.uiModule?.showError) window.uiModule.showError(msg); else window.uiModule?.showToast?.(msg);
  }
}

function _safeSourceHref(raw) {
  return _esc(safeUrl(raw, { allow: WEB_RESOLVED, resolve: true }));
}

function _researchSourceBadges(source) {
  const badges = [];
  const kind = String(source?.source_kind || '').trim();
  const retrieval = String(source?.retrieval || '').trim();
  const score = Number(source?.source_score);
  if (kind) badges.push(`<span class="research-source-badge">${_esc(kind)}</span>`);
  if (retrieval && retrieval !== 'fetch') badges.push(`<span class="research-source-badge">${_esc(retrieval)}</span>`);
  if (Number.isFinite(score)) badges.push(`<span class="research-source-badge">${clamp(Math.round(score), 0, 100)}</span>`);
  return badges.length ? `<span class="research-source-badges">${badges.join('')}</span>` : '';
}
