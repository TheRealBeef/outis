import * as api from './projectApi.js?v=20261027b9';
import { renderQuestions, openDialog } from './projectForm.js?v=20261027b9';
import { showToast } from '../ui/widgets/ui.js?v=20261027b9';
import { renderDraftCard } from '../agent/draftCard.js?v=20261027b9';
import { renderLineDiff } from '../ui/widgets/lineDiff.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { registerContextMenu } from '../ui/widgets/contextMenu.js';
import { renderLoading, renderError, renderEmpty, emptyHtml, errorText } from '../ui/widgets/panelStates.js';
import { tidyControl } from '../data/windowTidy.js';
import { icon } from '../ui/widgets/icons.js';
import { upgradeDateFields } from '../ui/widgets/dateField.js';
import { fmtDateLong } from '../ui/widgets/fmtTime.js';
import { seenApi } from '../ui/widgets/newSince.js';

const _published = (v) => {
  const s = String(v || '').slice(0, 10);
  return /^\d{4}-\d{2}-\d{2}$/.test(s) ? fmtDateLong(s) : s;
};
import { debounce } from '../ui/widgets/timing.js';
import { safeUrl, WEB } from '../ui/widgets/safeUrl.js';
import { BACKSTOP_MS } from '../ui/widgets/statusChip.js';
const _why = (e) => errorText(e, '').trim() || 'try again.';

const esc = api.escapeHtml;
const POLL_MS = BACKSTOP_MS;

const ICON = {
  back: icon('chevron-left', { size: 13 }),
  pin: icon('pin', { size: 12 }),
  archive: icon('archive', { size: 12 }),
  trash: icon('trash-2', { size: 12 }),
  lock: icon('key-round', { size: 11 }),
  open: icon('external-link', { size: 11 }),
  wiki: icon('file-plus', { size: 11 }),
  download: icon('download', { size: 11 }),
  plus: icon('plus', { size: 11 }),
  dig: icon('zoom-in', { size: 11 }),
  compare: icon('flip-horizontal', { size: 11 }),
  check: icon('check', { size: 11 }),
  warn: icon('triangle-alert', { size: 11 }),
  stop: icon('square', { size: 11, fill: true }),
  watch: icon('eye', { size: 11 }),
  undo: icon('undo-2', { size: 11 }),
};

let _openDoc = (docId, btn) => _openDocInWindow(docId, btn);
export function setDocOpener(fn) { if (typeof fn === 'function') _openDoc = fn; }

async function _openDocInWindow(docId, btn) {
  const dm = window.documentModule;
  const h = _hub;
  if (!h || !btn || !h.container.contains(btn) || typeof dm?.openInLibraryHost !== 'function') {
    dm?.loadDocument?.(docId);
    return;
  }
  const parent = h.container.parentElement;
  if (!parent) { dm.loadDocument?.(docId); return; }
  _leaveDocHost(h);
  const host = document.createElement('div');
  host.className = 'doclib-doc-editor rp-doc-host';
  parent.appendChild(host);
  h.container.hidden = true;
  const pane = h.container.closest('.research-pane');
  pane?.classList.add('research-editing');
  const state = { el: host, pane, unregEsc: null };
  h.docHost = state;
  const escLayer = () => registerEscapeLayer(() => {
    if (h.docHost !== state) return;
    if (document.activeElement?.closest?.('.doc-find-bar')) {
      document.getElementById('doc-find-close')?.click();
      state.unregEsc = escLayer();
      return;
    }
    if (_editorElsewhere(host)) { _leaveDocHost(h, state); return; }
    dm.closeLibraryHost?.();
  }, () => h.docHost === state && host.isConnected);
  state.unregEsc = escLayer();
  try {
    await dm.openInLibraryHost(docId, host, { onLeave: () => _leaveDocHost(h, state), backLabel: 'research' });
  } catch (e) {
    _leaveDocHost(h, state);
    showToast(`Could not open the document: ${_why(e)}`);
  }
}

/** Hosted editor now in another window's frame. */
function _editorElsewhere(host) {
  const ed = document.getElementById('doc-editor-pane');
  return !!ed && !host.contains(ed);
}

/** Drop hosted editor frame, show hub (editor already saved). */
function _leaveDocHost(h, state = h?.docHost) {
  if (!h || !state || h.docHost !== state) return;
  h.docHost = null;
  state.unregEsc?.();
  state.el.remove();
  state.pane?.classList.remove('research-editing');
  h.container.hidden = false;
  if (_hub === h) _reload();
}


const LIST_FILTERS = [
  ['all', 'All'], ['pinned', 'Saved'], ['awaiting_answers', 'Needs answers'], ['live', 'Running'],
  ['done', 'Done'], ['archived', 'Archived'],
];
let _listState = { filter: 'all', search: '' };

const TIDY_HINT = 'Unsaved research is condensed to the final draft + a summary (working documents archived). Save this to keep everything.';

function _statusChip(status) {
  return `<span class="rp-status rp-status-${esc(status || 'draft')}">${esc(api.STATUS_LABELS[status] || status || '')}</span>`;
}

/** Render projects list. Resolves false when projects API missing (caller hides tab). */
let _listCtx = null;

export async function renderProjectList(container, { onOpen } = {}) {
  if (!container) return false;
  container.innerHTML = `
    <div class="rp-list-toolbar">
      <div class="research-history-search-wrap rp-list-search">
        <input type="text" class="memory-search-input" data-rp-list-search placeholder="Search research..." aria-label="Search research" autocomplete="off" value="${esc(_listState.search)}">
      </div>
      <span data-rp-tidy></span>
    </div>
    <div class="skills-summary-strip rp-list-filters" role="group" aria-label="Filter research">
      ${LIST_FILTERS.map(([k, l]) => `<button type="button" class="skills-summary-chip${_listState.filter === k ? ' active' : ''}" data-rp-filter="${k}">${esc(l)}</button>`).join('')}
    </div>
    <div class="rp-list" data-rp-list aria-live="polite"></div>`;
  const listEl = container.querySelector('[data-rp-list]');
  _listCtx = { listEl, onOpen };
  renderLoading(listEl);
  const refill = debounce(() => _fillList(listEl, onOpen), 250);
  container.querySelector('[data-rp-list-search]').addEventListener('input', (e) => {
    _listState.search = e.target.value;
    refill();
  });
  container.querySelectorAll('[data-rp-filter]').forEach(btn => btn.addEventListener('click', () => {
    _listState.filter = btn.dataset.rpFilter;
    container.querySelectorAll('[data-rp-filter]').forEach(b => b.classList.toggle('active', b === btn));
    _fillList(listEl, onOpen);
  }));
  container.querySelector('[data-rp-tidy]').replaceWith(tidyControl('research', { onDone: () => _fillList(listEl, onOpen) }));
  return _fillList(listEl, onOpen);
}

async function _fillList(listEl, onOpen) {
  const f = _listState.filter;
  const q = { search: _listState.search.trim(), limit: 100, archived: f === 'archived' ? 'true' : undefined };
  if (f === 'pinned') q.pinned = 'true';
  if (f === 'awaiting_answers' || f === 'done') q.status = f;
  let data;
  try {
    data = await api.listProjects(q);
  } catch (e) {
    if (api.isMissingRoute(e)) {
      renderEmpty(listEl, { icon: 'research', className: 'rp-empty', text: 'Saved research is not available on this server yet.' });
      return false;
    }
    renderError(listEl, { text: 'Research could not be loaded.', error: e, onRetry: () => _fillList(listEl, onOpen) });
    return true;
  }
  let projects = Array.isArray(data.projects) ? data.projects : [];
  if (f === 'live') projects = projects.filter(p => api.LIVE_STATUSES.has(p.status));
  projects.sort((a, b) => (b.pinned - a.pinned) || String(b.updated_at || '').localeCompare(String(a.updated_at || '')));
  if (!projects.length) {
    renderEmpty(listEl, { icon: _listState.search ? 'search' : 'research', className: 'rp-empty', text: _listState.search ? 'No research matches.' : 'No research yet. Start one from the New tab.' });
    return true;
  }
  listEl.replaceChildren(...projects.map(p => _projectCard(p, onOpen, () => _fillList(listEl, onOpen))));
  return true;
}

function _projectCard(p, onOpen, refresh) {
  const card = document.createElement('div');
  card.className = 'rp-card' + (p.pinned ? ' pinned' : '') + (p.archived ? ' archived' : '');
  card.dataset.projectId = p.id;
  card.tabIndex = 0;
  card.setAttribute('role', 'button');
  card.setAttribute('aria-label', `Open research ${p.title || p.question || ''}`);
  const tidy = api.tidyCountdown(p);
  card.innerHTML = `
    <button type="button" class="rp-pin-btn${p.pinned ? ' active' : ''}" data-rp-pin aria-pressed="${p.pinned ? 'true' : 'false'}" title="${p.pinned ? 'Saved: never tidied (click to unsave)' : 'Save this: keep everything, never tidy'}">${ICON.pin}<span>${p.pinned ? 'Saved' : 'Save this'}</span></button>
    <div class="rp-card-main">
      <div class="rp-card-title">${esc(p.title || p.question || 'Research')}</div>
      <div class="rp-card-meta">
        ${_statusChip(p.status)}
        ${api.LIVE_STATUSES.has(p.status) && p.phase ? `<span class="rp-meta">${esc(api.PHASE_LABELS[p.phase] || p.phase)}</span>` : ''}
        <span class="rp-meta">${esc(api.FORMAT_LABELS[p.format] || p.format || '')}</span>
        <span class="rp-meta">${esc(api.ageText(p.created_at))}</span>
        ${tidy ? `<span class="rp-meta rp-tidy" title="${esc(TIDY_HINT)}">${esc(tidy)}</span>` : ''}
      </div>
    </div>`;
  card.addEventListener('click', (e) => {
    if (e.target.closest('[data-rp-pin]')) return;
    onOpen?.(p.id);
  });
  card.addEventListener('keydown', (e) => {
    if ((e.key === 'Enter' || e.key === ' ') && e.target === card) { e.preventDefault(); onOpen?.(p.id); }
  });
  card._rpMenuItems = () => [
    { label: 'Open', icon: ICON.open, action: () => onOpen?.(p.id) },
    { label: p.pinned ? 'Unsave' : 'Save this', icon: ICON.pin, menuOrder: 400, action: async () => {
      try { await api.setPinned(p.id, !p.pinned); refresh(); } catch (err) { showToast(`Not saved: ${_why(err)}`); }
    } },
    { label: p.archived ? 'Unarchive' : 'Archive', icon: ICON.archive, action: async () => {
      try { await api.setArchived(p.id, !p.archived); refresh(); } catch (err) { showToast(`Not changed: ${_why(err)}`); }
    } },
    { label: 'Delete', icon: ICON.trash, danger: true, action: async () => {
      const msg = `Delete "${p.title || p.question}"? Its report, drafts and other documents go to the Trash; its sources, findings and run history are deleted forever.`;
      const ok = await window.styledConfirm(msg, { title: 'Delete research', confirmText: 'Delete', danger: true });
      if (!ok) return;
      try { await api.deleteProject(p.id); refresh(); } catch (err) { showToast(`Not deleted: ${_why(err)}`); }
    } },
  ];
  card.querySelector('[data-rp-pin]').addEventListener('click', async (e) => {
    e.stopPropagation();
    try {
      await api.setPinned(p.id, !p.pinned);
      refresh();
    } catch (err) {
      showToast(`Not saved: ${_why(err)}`);
    }
  });
  return card;
}

registerContextMenu('.rp-card', card => card._rpMenuItems?.() || [], { order: true, skip: card => !card._rpMenuItems });


let _hub = null;

export function isHubOpen() { return !!_hub; }
export function currentProjectId() { return _hub?.id || null; }
export function currentTab() { return _hub?.tab || null; }
export function selectTab(tab) { if (_hub && tab && tab !== _hub.tab) _setTab(tab); }

export function closeHub() {
  if (!_hub) return;
  _stopLive();
  _hub.unregEsc?.();
  const h = _hub;
  _hub = null;
  if (h.docHost) {
    const state = h.docHost;
    h.docHost = null;
    state.unregEsc?.();
    if (_editorElsewhere(state.el)) state.el.remove();
    else Promise.resolve(window.documentModule?.closeLibraryHost?.({ notify: false })).finally(() => state.el.remove());
    state.pane?.classList.remove('research-editing');
    h.container.hidden = false;
  }
  h.container.replaceChildren();
}

/** Open hub of project `id`. `onBack` returns to list. */
export async function openHub(container, id, { onBack, onTab, tab } = {}) {
  closeHub();
  _hub = { container, id, project: null, tab: tab || 'output', timer: null, es: null, onBack, onTab, compare: new Set() };
  if (id) seenApi.viewed('research', [id]).catch(() => {});
  // Escape: back to list before closing panel.
  _hub.unregEsc = registerEscapeLayer(() => { const back = _hub?.onBack; closeHub(); back?.(); }, () => !!_hub && container.isConnected);
  renderLoading(container, 'Loading research…');
  await _reload();
}

async function _reload() {
  const h = _hub;
  if (!h) return;
  try {
    h.project = await api.getProject(h.id);
  } catch (e) {
    if (_hub !== h) return;
    h.container.innerHTML = `<div class="rp-hub"><div class="rp-hub-head">${_backBtn()}</div><div data-rp-error></div></div>`;
    renderError(h.container.querySelector('[data-rp-error]'), { text: 'The research could not be loaded.', error: e, onRetry: () => { if (_hub === h) { renderLoading(h.container, 'Loading research…'); _reload(); } } });
    h.container.querySelector('[data-rp-back]')?.addEventListener('click', _goBack);
    return;
  }
  if (_hub !== h) return;
  _render();
}

function _backBtn() {
  return `<button type="button" class="memory-toolbar-btn rp-back" data-rp-back title="Back to Topics (Esc)">${ICON.back}<span>Topics</span></button>`;
}

function _goBack() {
  const back = _hub?.onBack;
  closeHub();
  back?.();
}

function _render() {
  const h = _hub;
  const p = h.project;
  const live = api.LIVE_STATUSES.has(p.status);
  const tidy = api.tidyCountdown(p);
  const counts = p.counts || {};
  h.container.innerHTML = `
    <div class="rp-hub" data-status="${esc(p.status)}">
      <div class="rp-hub-head">
        ${_backBtn()}
        <div class="rp-hub-actions">
          <button type="button" class="memory-toolbar-btn rp-pin-btn${p.pinned ? ' active' : ''}" data-rp-act="pin" aria-pressed="${p.pinned ? 'true' : 'false'}" title="${p.pinned ? 'Saved: never tidied' : 'Save this: keep everything, never tidy'}">${ICON.pin}<span>${p.pinned ? 'Saved' : 'Save this'}</span></button>
          ${!live && p.status !== 'awaiting_answers' && p.question ? `<button type="button" class="memory-toolbar-btn" data-rp-act="watch" title="Run this research again on a schedule and get only what is new">${ICON.watch}<span class="rp-hide-narrow">Watch</span></button>` : ''}
          ${p.notebook_path ? `<button type="button" class="memory-toolbar-btn" data-rp-act="notebook" title="Open this research's pages in the wiki (Library): report, findings, sources">${ICON.open}<span class="rp-hide-narrow">Open in wiki</span></button>` : ''}
          ${p.notebook_path && !live && (counts.findings || counts.drafts) ? `<button type="button" class="memory-toolbar-btn" data-rp-act="wiki-file" title="${p.wiki_filed ? `File what is new since the last filing into the wiki pages (${p.wiki_filed.pages} so far); a run with a report and Undo` : 'File the key facts, entities and topics into wiki pages that link back to this research; a run with a report and Undo'}">${ICON.wiki}<span class="rp-hide-narrow">${p.wiki_filed ? 'Update wiki' : 'Add to wiki'}</span></button>` : ''}
          <button type="button" class="memory-toolbar-btn" data-rp-act="archive" title="${p.archived ? 'Restore from the archive' : 'Archive this research'}">${ICON.archive}<span>${p.archived ? 'Restore' : 'Archive'}</span></button>
          <button type="button" class="memory-toolbar-btn danger" data-rp-act="delete" title="Delete this research: documents to the Trash, sources and findings forever">${ICON.trash}<span class="rp-hide-narrow">Delete</span></button>
        </div>
      </div>
      <h3 class="rp-hub-title">${esc(p.title || p.question || 'Research')}</h3>
      <div class="rp-card-meta">
        ${_statusChip(p.status)}
        <span class="rp-meta">${esc(api.FORMAT_LABELS[p.format] || p.format || '')}</span>
        <span class="rp-meta">Started ${esc(api.ageText(p.created_at))}</span>
        ${tidy ? `<span class="rp-meta rp-tidy" title="${esc(TIDY_HINT)}">${esc(tidy)}</span>` : ''}
        ${p.tidied_at ? '<span class="rp-meta">Tidied: final draft + summary kept</span>' : ''}
        <span class="rp-trust-chip" data-rp-trust-chip></span>
      </div>
      ${p.title && p.question && p.title !== p.question ? `<p class="rp-question-line">${esc(p.question)}</p>` : ''}
      <div class="rp-wiki-runs" data-rp-wiki-runs hidden></div>
      <div data-rp-stage></div>
      ${(p.status === 'awaiting_answers' || live) && !(counts.findings || counts.drafts) ? '' : `
      <div class="memory-tabs rp-tabs" role="tablist" aria-label="Research sections">
        ${_tabBtn('output', 'Output')}
        ${_tabBtn('proposals', 'Proposals', counts.pending_proposals)}
        ${_tabBtn('sources', 'Sources', counts.sources)}
        ${_tabBtn('findings', 'Findings', counts.findings)}
        ${_tabBtn('drafts', 'Drafts', counts.drafts || (p.drafts || []).length)}
        ${_tabBtn('docs', 'Documents', (p.docs || []).length)}
        ${counts.changes ? _tabBtn('revisions', 'Revisions', counts.changes) : ''}
      </div>
      <div class="rp-tab-body" data-rp-tab-body role="tabpanel"></div>`}
    </div>`;
  h.container.querySelector('[data-rp-back]').addEventListener('click', _goBack);
  h.container.querySelector('[data-rp-act="pin"]').addEventListener('click', _togglePin);
  h.container.querySelector('[data-rp-act="archive"]').addEventListener('click', _toggleArchive);
  h.container.querySelector('[data-rp-act="watch"]')?.addEventListener('click', _watchTopic);
  h.container.querySelector('[data-rp-act="notebook"]')?.addEventListener('click', () => {
    window.libraryModule?.openPage?.(p.notebook_path);
  });
  h.container.querySelector('[data-rp-act="wiki-file"]')?.addEventListener('click', _addToWiki);
  _showWikiRuns(h);
  _showWatching(h);
  h.container.querySelector('[data-rp-act="delete"]').addEventListener('click', _deleteProject);
  h.container.querySelectorAll('[data-rp-tab]').forEach(b => b.addEventListener('click', () => { _setTab(b.dataset.rpTab); h.onTab?.(b.dataset.rpTab); }));
  _renderStage();
  import('../trust/review.js').then(m => m.decorateItemChip(h.container.querySelector('[data-rp-trust-chip]'), ['research'], p.id)).catch(() => {});
  if (h.container.querySelector('[data-rp-tab-body]')) _setTab(h.tab);
  if (live || p.status === 'awaiting_answers') _startLive(); else _stopLive();
}

// ── "Add to wiki" = "Wiki: File research" run ───────────────────

function _jobs() { return window.notebookJobs || null; }

async function _addToWiki(e) {
  const h = _hub;
  const jobs = _jobs();
  if (!h || !jobs?.fileResearch) { showToast('The wiki is still loading; try again.'); return; }
  const btn = e.currentTarget;
  btn.disabled = true;
  try {
    const out = await jobs.fileResearch({ projectId: h.id });
    if (out?.run_id) {
      showToast(h.project.wiki_filed ? 'Updating the wiki with what is new.' : 'Filing this research into the wiki.');
      _trackWikiRun(h, out.run_id);
    }
  } finally { btn.disabled = false; }
}

/** Show card for runs still going. */
async function _showWikiRuns(h) {
  const jobs = _jobs();
  if (!jobs?.activeRuns) return;
  const runs = await jobs.activeRuns();
  runs.filter(r => r.kind === 'research' && r.details?.research?.project_id === h.id)
    .forEach(r => _trackWikiRun(h, r.id));
}

async function _trackWikiRun(h, runId) {
  const jobs = _jobs();
  const box = h.container.querySelector('[data-rp-wiki-runs]');
  if (!jobs || !box || box.querySelector(`.nb-job-card[data-run-id="${CSS.escape(runId)}"]`)) return;
  let run;
  try { run = await jobs.getRun(runId); } catch (_) { return; }
  if (_hub !== h || !box.isConnected || box.querySelector(`.nb-job-card[data-run-id="${CSS.escape(runId)}"]`)) return;
  const card = jobs.buildRunCard(run, { popup: true });
  box.appendChild(card);
  box.hidden = false;
  const update = (r) => {
    if (!card.isConnected) return;
    if (['queued', 'running'].includes(r.status)) { jobs.updateRunCard(card, r); return; }
    card.remove();
    box.hidden = !box.querySelector('.nb-job-card');
    if (_hub === h) _reload();
  };
  if (['queued', 'running'].includes(run.status)) jobs.watchRun(runId, update);
  else update(run);
}

// ── "Watch" = research automation, new findings only ────────────

const WATCH_FREQ = [['daily', 'Every day'], ['weekly', 'Every Monday'], ['monthly', 'On the 1st of each month']];
const WATCH_DELIVERY = [['session', 'Outis (Automations chat)'], ['app', 'Outis app'], ['email', 'Email']];
const WATCH_PHRASE = { daily: 'daily', weekly: 'every mon', monthly: 'monthly 1' };

async function _showWatching(h) {
  const btn = h.container.querySelector('[data-rp-act="watch"]');
  if (!btn) return;
  let watches = [];
  try { watches = await api.listWatches(h.project.id); } catch (_) { return; }
  if (_hub !== h || !watches.length) return;
  btn.classList.add('active');
  btn.dataset.watching = watches[0].name || 'an automation';
  btn.querySelector('span').textContent = 'Watching';
  btn.title = `Watched by "${watches[0].name}": change or stop it in Automations`;
}

async function _watchTopic(e) {
  const h = _hub;
  if (!h) return;
  const watching = e.currentTarget.dataset.watching;
  if (watching) { showToast(`Already watched by "${watching}". Change or stop it in Automations.`); return; }
  const p = h.project;
  const res = await openDialog({
    title: 'Watch this topic',
    okText: 'Start watching',
    build: (body) => {
      body.innerHTML = `
        <p class="memory-desc">Runs this research again on a schedule and sends only findings that were not reported before. Nothing new: nothing is sent.</p>
        <div class="rp-grid">
          <label class="rp-field"><span class="research-setting-label">How often</span><select class="memory-sort-select rp-select" data-rp-watch-freq>${WATCH_FREQ.map(([v, l]) => `<option value="${v}"${v === 'weekly' ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>
          <label class="rp-field"><span class="research-setting-label">At</span><input type="time" class="rp-input" data-rp-watch-time value="08:00" required></label>
          <label class="rp-field"><span class="research-setting-label">Send new findings to</span><select class="memory-sort-select rp-select" data-rp-watch-deliver>${WATCH_DELIVERY.map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join('')}</select></label>
        </div>`;
      upgradeDateFields(body);
    },
    onOk: async (body) => {
      const freq = body.querySelector('[data-rp-watch-freq]').value;
      const time = body.querySelector('[data-rp-watch-time]').value || '08:00';
      return api.createWatch({
        automation_type: 'research', watch_project: p.id, trigger_type: 'schedule',
        schedule_text: `${WATCH_PHRASE[freq] || 'every mon'} ${time}`,
        output_target: body.querySelector('[data-rp-watch-deliver]').value,
      });
    },
  });
  if (!res) return;
  showToast(`Watching: "${res.name || 'topic watch'}" is in Automations.`);
  if (_hub === h) _showWatching(h);
}

function _tabBtn(key, label, count) {
  return `<button type="button" class="memory-tab" role="tab" data-rp-tab="${key}" aria-selected="false">${esc(label)}${count ? ` <span class="memory-count">${count}</span>` : ''}</button>`;
}

function _setTab(tab) {
  const h = _hub;
  if (!h) return;
  h.tab = tab;
  h.container.querySelectorAll('[data-rp-tab]').forEach(b => {
    const on = b.dataset.rpTab === tab;
    b.classList.toggle('active', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  const body = h.container.querySelector('[data-rp-tab-body]');
  if (!body) return;
  ({ output: _renderOutput, proposals: _renderProposals, sources: _renderSources, findings: _renderFindings,
    drafts: _renderDrafts, docs: _renderDocs, revisions: _renderRevisions }[tab] || _renderOutput)(body);
}

// ── stage: questions / progress / error ─────────────────────────

function _renderStage() {
  const h = _hub;
  const p = h.project;
  const stage = h.container.querySelector('[data-rp-stage]');
  if (!stage) return;
  if (p.status === 'awaiting_answers') {
    renderQuestions(stage, p, (res) => {
      if (res?.conflict) showToast('These questions were already answered (in chat).');
      _reload();
    });
    return;
  }
  if (api.LIVE_STATUSES.has(p.status)) {
    const phases = api.PROJECT_PHASES.filter(ph => ph !== 'done' && (ph !== 'review' || p.phase === 'review'));
    const cur = phases.indexOf(p.phase);
    stage.innerHTML = `
      <div class="rp-progress" aria-live="polite">
        <ol class="rp-phases">
          ${phases.map((ph, i) => `<li class="rp-phase${i < cur ? ' done' : ''}${i === cur ? ' current' : ''}" data-phase="${ph}"><span class="rp-phase-dot"></span><span class="rp-phase-label">${esc(api.PHASE_LABELS[ph] || ph)}</span></li>`).join('')}
        </ol>
        <div class="rp-progress-line"><span data-rp-live>${esc(p.status === 'writing' ? 'Writing the draft…' : (api.PHASE_LABELS[p.phase] || 'Working') + '…')}</span>
          <button type="button" class="memory-toolbar-btn danger" data-rp-cancel>${ICON.stop}<span>Cancel</span></button>
        </div>
      </div>`;
    stage.querySelector('[data-rp-cancel]')?.addEventListener('click', async (e) => {
      e.currentTarget.disabled = true;
      try { await api.cancelProject(p.id); } catch (err) { showToast(`Cancel failed: ${_why(err)}`); }
      _reload();
    });
    return;
  }
  if (p.status === 'error' || p.status === 'cancelled') {
    const noSources = p.status === 'error' && !(p.counts?.sources_included) && p.spec?.sources !== 'library';
    const settingsBtn = noSources
      ? '<button type="button" class="memory-toolbar-btn rp-error-settings" data-open-settings-page="search">Web search settings</button>'
      : '';
    stage.innerHTML = `<div class="rp-error">${ICON.warn}<span>${esc(p.error || (p.status === 'cancelled' ? 'Cancelled.' : 'The research failed.'))}</span>${settingsBtn}</div>`;
    return;
  }
  stage.replaceChildren();
}

function _startLive() {
  const h = _hub;
  if (!h) return;
  if (!h.timer) {
    h.timer = setInterval(async () => {
      if (!_hub || _hub !== h || !h.container.isConnected) { _stopLive(); return; }
      let fresh;
      try { fresh = await api.getProject(h.id); } catch (_) { return; }
      if (_hub !== h) return;
      const changed = fresh.status !== h.project.status || fresh.phase !== h.project.phase
        || JSON.stringify(fresh.counts || {}) !== JSON.stringify(h.project.counts || {});
      if (fresh.status === 'awaiting_answers' && h.project.status === 'awaiting_answers'
        && (fresh.questions || []).length === (h.project.questions || []).length) return;
      h.project = fresh;
      if (changed) _render();
    }, POLL_MS);
  }
  const runId = h.project.run_id;
  if (runId && !h.es && typeof EventSource !== 'undefined') {
    try {
      const es = new EventSource(`/api/research/stream/${encodeURIComponent(runId)}`);
      h.es = es;
      es.onmessage = (evt) => {
        let d;
        try { d = JSON.parse(evt.data); } catch (_) { return; }
        const line = h.container.querySelector('[data-rp-live]');
        if (line && d && d.phase) {
          const { text, tone } = phaseText(d);
          line.textContent = text;
          line.dataset.tone = tone;
        }
        if (d && d.final) { es.close(); if (h.es === es) h.es = null; if (_hub === h) _reload(); }
      };
      es.onerror = () => { es.close(); if (h.es === es) h.es = null; };
    } catch (_) { /* polling covers it */ }
  }
}

/** Live ping; open hub redraws on change (same rule as its poll), else the shown list refills. */
export async function liveRefresh() {
  const h = _hub;
  if (h) {
    if (!h.project || h.docHost || !h.container.isConnected) return;
    let fresh;
    try { fresh = await api.getProject(h.id); } catch (_) { return; }
    if (_hub !== h || h.docHost) return;
    if (fresh.status === 'awaiting_answers' && h.project.status === 'awaiting_answers'
      && (fresh.questions || []).length === (h.project.questions || []).length) return;
    const changed = JSON.stringify(fresh) !== JSON.stringify(h.project);
    h.project = fresh;
    if (changed) _render();
    return;
  }
  if (_listCtx && _listCtx.listEl.isConnected) await _fillList(_listCtx.listEl, _listCtx.onOpen);
}

// Stream phases in plain words; never raw key.
const STREAM_PHASE_LABELS = {
  probing: 'Checking the model', planning: 'Planning the searches', searching: 'Searching',
  reading: 'Reading sources', analyzing: 'Analysing findings', writing: 'Writing the draft',
  warning: 'Hit a problem; carrying on', error: 'Hit an error',
};

/** Progress event -> { text, tone } (tone '', 'warn', 'error'). */
export function phaseText(d) {
  const msg = typeof d?.message === 'string' ? d.message.trim() : '';
  if (d?.phase === 'warning') return { text: msg || STREAM_PHASE_LABELS.warning, tone: 'warn' };
  if (d?.phase === 'error') return { text: msg || STREAM_PHASE_LABELS.error, tone: 'error' };
  const rn = d.round ? `Round ${d.round}: ` : '';
  const n = (v) => Number(v) || 0;
  switch (d.phase) {
    case 'searching': return { text: `${rn}searching${d.queries != null ? ` (${n(d.queries)} quer${n(d.queries) === 1 ? 'y' : 'ies'})` : ''}`, tone: '' };
    case 'reading':
      if (d.total_sources == null && d.title) return { text: `${rn}reading ${String(d.title)}`, tone: '' };
      return { text: `${rn}reading ${n(d.total_sources)} sources`, tone: '' };
    case 'analyzing': return { text: `${rn}analysing ${n(d.total_findings)} findings`, tone: '' };
    case 'writing': return { text: msg || `Writing — ${n(d.total_sources)} sources`, tone: '' };
    default:
      return { text: msg || api.PHASE_LABELS[d.phase] || STREAM_PHASE_LABELS[d.phase] || 'Working…', tone: '' };
  }
}

function _stopLive() {
  const h = _hub;
  if (!h) return;
  if (h.timer) { clearInterval(h.timer); h.timer = null; }
  if (h.es) { h.es.close(); h.es = null; }
}

// ── header actions ──────────────────────────────────────────────

async function _togglePin() {
  const p = _hub.project;
  try {
    await api.setPinned(p.id, !p.pinned);
    showToast(p.pinned ? 'Unsaved: this research can be tidied.' : 'Saved: this research is never tidied.');
    _reload();
  } catch (e) { showToast(`Not changed: ${_why(e)}`); }
}

async function _toggleArchive() {
  const p = _hub.project;
  try {
    await api.setArchived(p.id, !p.archived);
    _reload();
  } catch (e) { showToast(`Not changed: ${_why(e)}`); }
}

async function _deleteProject() {
  const p = _hub.project;
  const msg = `Delete "${p.title || p.question}"? Its report, drafts and other documents go to the Trash; its sources, findings and run history are deleted forever.`;
  const ok = await window.styledConfirm(msg, { title: 'Delete research', confirmText: 'Delete', danger: true });
  if (!ok) return;
  try {
    await api.deleteProject(p.id);
    _goBack();
  } catch (e) { showToast(`Not deleted: ${_why(e)}`); }
}

// ── Output tab ──────────────────────────────────────────────────

function _currentDraft(p) {
  const drafts = Array.isArray(p.drafts) ? p.drafts : [];
  return drafts.find(d => d.id === p.current_draft_id) || drafts.filter(d => d.status === 'done').sort((a, b) => b.number - a.number)[0] || null;
}

function _docTitle(p, docId) {
  return (p.docs || []).find(d => d.doc_id === docId)?.title || 'Draft';
}

function _renderOutput(body) {
  const p = _hub.project;
  const cur = _currentDraft(p);
  const openComments = p.counts?.open_comments || 0;
  const check = cur?.check_report || {};
  const checkNotes = [];
  if (Array.isArray(check.missing_sections) && check.missing_sections.length) checkNotes.push(`Not written: ${check.missing_sections.join(', ')}`);
  if (typeof check.unsupported === 'number' && check.unsupported) checkNotes.push(`${check.unsupported} claim${check.unsupported === 1 ? '' : 's'} without a source`);
  if (typeof check.words === 'number') checkNotes.push(`${check.words} words`);
  (Array.isArray(check.quality?.notes) ? check.quality.notes : []).forEach(n => { if (typeof n === 'string' && n) checkNotes.push(n); });
  body.innerHTML = `
    <div class="rp-output">
      ${cur && cur.doc_id ? `
        <div class="rp-output-doc">
          <div class="rp-output-doc-title">${esc(_docTitle(p, cur.doc_id))}</div>
          <div class="rp-card-meta"><span class="rp-meta">Draft ${esc(cur.number)}</span><span class="rp-meta">${esc(api.FORMAT_LABELS[cur.format] || cur.format || '')}</span>${cur.resolved_style ? `<span class="rp-meta">${esc(api.STYLE_LABELS[cur.resolved_style] || cur.resolved_style)}</span>` : ''}${checkNotes.map(n => `<span class="rp-meta">${esc(n)}</span>`).join('')}</div>
          ${api.choiceLine(cur.agent_choice) ? `<p class="rp-note" data-rp-choice>${esc(api.choiceLine(cur.agent_choice))}</p>` : ''}
          <div class="rp-row-actions">
            <button type="button" class="memory-toolbar-btn rp-primary" data-rp-open="${esc(cur.doc_id)}">${ICON.open}<span>Open in editor</span></button>
            <button type="button" class="memory-toolbar-btn" data-rp-visual="${esc(cur.doc_id)}" title="The draft as a formatted report page with the sources' images">${ICON.open}<span>Visual report</span></button>
            <button type="button" class="memory-toolbar-btn" data-rp-rewrite="${esc(cur.id)}"${api.LIVE_STATUSES.has(p.status) ? ' disabled' : ''} title="A new draft of this one in another format, style or length (the report's shape comes from the writing, so it is rewritten, not restyled)">${ICON.plus}<span>Rewrite as…</span></button>
            <button type="button" class="memory-toolbar-btn" data-rp-docx="${esc(cur.doc_id)}">${ICON.download}<span>Word</span></button>
          </div>
        </div>` : `<p class="memory-desc">${api.LIVE_STATUSES.has(p.status) ? 'The draft appears here when it is written.' : 'No draft yet.'}</p>`}
      ${openComments ? `<p class="rp-note">${openComments} open comment${openComments === 1 ? '' : 's'} on the draft will be used as feedback for the next draft.</p>` : ''}
      <div class="rp-row-actions">
        <button type="button" class="memory-toolbar-btn" data-rp-newdraft${api.LIVE_STATUSES.has(p.status) ? ' disabled' : ''}>${ICON.plus}<span>New draft</span></button>
        <button type="button" class="memory-toolbar-btn" data-rp-revise${api.LIVE_STATUSES.has(p.status) ? ' disabled' : ''} title="Feedback for another pass: review the sources and findings, remove bad ones, research more, new draft">${ICON.dig}<span>Research more…</span></button>
      </div>
      ${p.spec_text ? `<details class="rp-spec-text"><summary>Spec</summary><p>${esc(p.spec_text)}</p></details>` : ''}
    </div>`;
  _wireDocButtons(body);
  body.querySelector('[data-rp-rewrite]')?.addEventListener('click', (e) => _rewriteDialog(e.currentTarget.dataset.rpRewrite));
  body.querySelector('[data-rp-newdraft]').addEventListener('click', () => _newDraftDialog());
  body.querySelector('[data-rp-revise]').addEventListener('click', () => _reviseDialog());
}

function _wireDocButtons(root) {
  root.querySelectorAll('[data-rp-open]').forEach(b => b.addEventListener('click', () => _openDoc(b.dataset.rpOpen, b)));
  root.querySelectorAll('[data-rp-docx]').forEach(b => b.addEventListener('click', () => _downloadDocx(b.dataset.rpDocx, b)));
  root.querySelectorAll('[data-rp-visual]').forEach(b => b.addEventListener('click', () => {
    window.open(`/api/document/${encodeURIComponent(b.dataset.rpVisual)}/visual-report`, '_blank', 'noopener');
  }));
  root.querySelectorAll('[data-rp-wiki-edit]').forEach(b => b.addEventListener('click', () => {
    window.libraryModule?.openPage?.(b.dataset.rpWikiEdit);
  }));
}

async function _downloadDocx(docId, btn) {
  btn.disabled = true;
  try {
    const res = await api.exportDocx(docId);
    const blob = await res.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = (_docTitle(_hub.project, docId) || 'research').replace(/[\\/:*?"<>|]+/g, ' ').trim() + '.docx';
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  } catch (e) { showToast(`Export failed: ${_why(e)}`); }
  btn.disabled = false;
}

// ── New draft / Dig deeper / Compare dialogs ────────────────────

async function _newDraftDialog(fromDraftId) {
  const p = _hub.project;
  const spec = p.spec || {};
  const drafts = (p.drafts || []).filter(d => d.status === 'done');
  const openComments = p.counts?.open_comments || 0;
  const formats = Object.entries(api.FORMAT_LABELS);
  const res = await openDialog({
    title: 'New draft', okText: 'Write draft',
    build: (b) => {
      b.innerHTML = `
        <p class="memory-desc">Rewrites from the stored findings (no new web search). Change the shape, add feedback, or both.</p>
        <div class="rp-grid">
          <label class="rp-field"><span class="research-setting-label">Format</span><select class="memory-sort-select rp-select" data-k="format">${formats.map(([v, l]) => `<option value="${v}"${v === spec.format ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>
          <label class="rp-field"><span class="research-setting-label">Length</span><select class="memory-sort-select rp-select" data-k="length">${[['short', 'short'], ['medium', 'medium'], ['long', 'long'], ['auto', 'agent decides']].map(([v, l]) => `<option value="${v}"${v === spec.length ? ' selected' : ''}>${l}</option>`).join('')}${String(spec.length || '').startsWith('words:') ? `<option value="${esc(spec.length)}" selected>${esc(spec.length.slice(6))} words</option>` : ''}</select></label>
          <label class="rp-field"><span class="research-setting-label">Style</span><select class="memory-sort-select rp-select" data-k="style" title="Shapes a full report or brief">${Object.entries(api.STYLE_LABELS).map(([v, l]) => `<option value="${v}"${v === (spec.style || 'analytical') ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>
          <label class="rp-field"><span class="research-setting-label">Citations</span><select class="memory-sort-select rp-select" data-k="citation_style">${['numbered', 'inline', 'links', 'footnotes', 'source_list'].map(v => `<option value="${v}"${v === spec.citation_style ? ' selected' : ''}>${v.replace('_', ' ')}</option>`).join('')}</select></label>
          <label class="rp-field"><span class="research-setting-label">Tone</span><input type="text" class="rp-input" data-k="tone" maxlength="200" value="${esc(spec.tone || '')}"></label>
          <label class="rp-field"><span class="research-setting-label">Audience</span><input type="text" class="rp-input" data-k="audience" maxlength="200" value="${esc(spec.audience || '')}"></label>
          ${drafts.length > 1 ? `<label class="rp-field"><span class="research-setting-label">Based on</span><select class="memory-sort-select rp-select" data-k="from">${drafts.map(d => `<option value="${esc(d.id)}"${d.id === (fromDraftId || p.current_draft_id) ? ' selected' : ''}>Draft ${esc(d.number)}</option>`).join('')}</select></label>` : ''}
        </div>
        <label class="rp-field rp-field-wide"><span class="research-setting-label">Feedback</span><textarea class="rp-input" data-k="feedback" rows="4" placeholder="What should change? e.g. shorter, lead with the recommendation, drop the history section"></textarea></label>
        <label class="rp-check"><input type="checkbox" data-k="use_comments"${openComments ? ' checked' : ' disabled'}> Include open comments on the draft${openComments ? ` (${openComments})` : ' (none)'}</label>`;
    },
    onOk: async (b) => {
      const val = (k) => b.querySelector(`[data-k="${k}"]`);
      const overrides = {};
      ['format', 'style', 'length', 'citation_style', 'tone', 'audience'].forEach(k => {
        const v = (val(k)?.value || '').trim();
        if (v !== String(spec[k] ?? (k === 'style' ? 'analytical' : ''))) overrides[k] = v;
      });
      const body = { spec: overrides, feedback: val('feedback').value.trim(), use_comments: !!val('use_comments')?.checked };
      const from = val('from')?.value || fromDraftId || p.current_draft_id;
      if (from) body.from_draft_id = from;
      return api.newDraft(p.id, body);
    },
  });
  if (res) {
    showToast('Writing a new draft…');
    _reload();
  }
}

async function _rewriteDialog(draftId) {
  const p = _hub.project;
  const d = (p.drafts || []).find(x => x.id === draftId) || _currentDraft(p);
  if (!d) return;
  const openComments = p.counts?.open_comments || 0;
  const lengths = [['', 'For the format'], ['short', 'Short'], ['medium', 'Medium'], ['long', 'Long'], ['auto', 'Agent decides']];
  const res = await openDialog({
    title: `Rewrite draft ${d.number} as…`, okText: 'Write new draft',
    build: (b) => {
      b.innerHTML = `
        <p class="memory-desc">A report's shape comes from how it is written, so another format or style is a new draft from the stored findings (no new web search). Draft ${esc(d.number)} stays in the history.</p>
        <div class="rp-grid">
          <label class="rp-field"><span class="research-setting-label">Format</span><select class="memory-sort-select rp-select" data-k="format">${Object.entries(api.FORMAT_LABELS).map(([v, l]) => `<option value="${esc(v)}"${v === d.format ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>
          <label class="rp-field"><span class="research-setting-label">Style</span><select class="memory-sort-select rp-select" data-k="style" title="Shapes a full report or brief">${Object.entries(api.STYLE_LABELS).map(([v, l]) => `<option value="${esc(v)}"${v === (d.resolved_style || d.style || 'auto') ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>
          <label class="rp-field"><span class="research-setting-label">Length</span><select class="memory-sort-select rp-select" data-k="length">${lengths.map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join('')}</select></label>
        </div>
        ${openComments ? `<p class="rp-note">${openComments} open comment${openComments === 1 ? '' : 's'} go${openComments === 1 ? 'es' : ''} with it as feedback.</p>` : ''}`;
    },
    onOk: async (b) => {
      const spec = {};
      ['format', 'style', 'length'].forEach(k => {
        const v = (b.querySelector(`[data-k="${k}"]`)?.value || '').trim();
        if (v) spec[k] = v;
      });
      return api.newDraft(p.id, { spec, from_draft_id: d.id, use_comments: true });
    },
  });
  if (res) {
    showToast('Writing a new draft…');
    _reload();
  }
}

async function _reviseDialog() {
  const p = _hub.project;
  const res = await openDialog({
    title: 'Research more', okText: 'Start',
    build: (b) => {
      b.innerHTML = `
        <p class="memory-desc">Another pass with your feedback: the sources and findings are reviewed against it, then new research rounds run. Anything removed is listed under Revisions and can be restored.</p>
        <label class="rp-field rp-field-wide"><span class="research-setting-label">Feedback</span><textarea class="rp-input" data-k="feedback" rows="4" maxlength="4000" placeholder="e.g. the vendor blogs are not reliable; find real running costs in Poland"></textarea></label>
        <label class="rp-field rp-field-inline"><span class="research-setting-label">New search rounds</span><input type="number" class="rp-input rp-words" data-k="rounds" min="0" step="1" value="${api.REVISE_DEFAULT_ROUNDS}" aria-describedby="rp-rounds-hint"><span class="research-setting-label rp-hint" id="rp-rounds-hint">0 = only clean up and re-read</span></label>
        <label class="rp-check"><input type="checkbox" data-k="cleanup" checked> Allow removing sources and findings</label>
        <label class="rp-check"><input type="checkbox" data-k="new_draft" checked> Write a new draft afterwards</label>`;
      setTimeout(() => b.querySelector('[data-k="feedback"]')?.focus(), 0);
    },
    onOk: async (b) => {
      const feedback = b.querySelector('[data-k="feedback"]').value.trim();
      if (!feedback) throw new Error('Say what should change or what to research.');
      let rounds = parseInt(b.querySelector('[data-k="rounds"]').value, 10);
      if (!Number.isFinite(rounds)) rounds = api.REVISE_DEFAULT_ROUNDS;
      rounds = Math.max(0, rounds);
      return api.reviseProject(p.id, {
        feedback, rounds,
        cleanup: !!b.querySelector('[data-k="cleanup"]').checked,
        new_draft: !!b.querySelector('[data-k="new_draft"]').checked,
      });
    },
  });
  if (res) {
    showToast(`Revision ${res.revision || ''} started…`);
    _reload();
  }
}

async function _compareDialog(aId, bId) {
  const p = _hub.project;
  const byId = Object.fromEntries((p.drafts || []).map(d => [d.id, d]));
  const [a, b] = [byId[aId], byId[bId]].sort((x, y) => x.number - y.number);
  if (!a?.doc_id || !b?.doc_id) { showToast('Both drafts need a document to compare.'); return; }
  let docA;
  let docB;
  try {
    [docA, docB] = await Promise.all([api.getDocument(a.doc_id), api.getDocument(b.doc_id)]);
  } catch (e) { showToast(`Compare failed: ${_why(e)}`); return; }
  const words = (t) => String(t || '').split(/\s+/).filter(Boolean).length;
  await openDialog({
    title: `Draft ${a.number} → Draft ${b.number}`, cancelText: 'Close', okHidden: true, wide: true,
    build: (body) => {
      const rows = [
        ['Format', api.FORMAT_LABELS[a.format] || a.format, api.FORMAT_LABELS[b.format] || b.format],
        ['Words', words(docA.current_content), words(docB.current_content)],
        ['Feedback', a.feedback || '—', b.feedback || '—'],
      ];
      body.innerHTML = `
        <table class="rp-compare-meta"><thead><tr><th></th><th>Draft ${esc(a.number)}</th><th>Draft ${esc(b.number)}</th></tr></thead>
        <tbody>${rows.map(r => `<tr><th scope="row">${esc(r[0])}</th><td>${esc(r[1])}</td><td>${esc(r[2])}</td></tr>`).join('')}</tbody></table>`;
      const diff = renderLineDiff(String(docA.current_content || ''), String(docB.current_content || ''), { label: `Changes from draft ${a.number} to draft ${b.number}` });
      diff.classList.add('rp-compare-diff');
      body.appendChild(diff);
    },
  });
}

// ── Proposals tab ───────────────────────────────────────────────

const PROPOSAL_TYPE_LABELS = {
  tasks: 'Tasks', task: 'Tasks', skills: 'Skills', skill: 'Skills', memories: 'Memories', memory: 'Memories',
  automations: 'Automations', automation: 'Automations', entities: 'Entities', entity: 'Entities',
};

async function _renderProposals(body) {
  const p = _hub.project;
  renderLoading(body, 'Loading proposals…');
  let list = [];
  try {
    const data = await api.listProposals(p.id);
    list = Array.isArray(data) ? data : (data.proposals || data.drafts || []);
  } catch (e) {
    if (api.isMissingRoute(e)) renderEmpty(body, { icon: 'research', compact: true, className: 'rp-empty', text: 'Proposals are not available on this server yet.' });
    else renderError(body, { text: 'Proposals could not be loaded.', error: e, onRetry: () => _renderProposals(body) });
    return;
  }
  if (_hub?.project !== p) return;
  if (!list.length) {
    renderEmpty(body, { compact: true, className: 'rp-empty', text: 'No proposals. Research saves its follow-up tasks (one Undo in Tasks > Recent changes), memories and people itself; only an automation that would send results outward waits here for your Save.' });
    return;
  }
  const groups = {};
  list.forEach(d => { (groups[d.object_type || 'other'] ||= []).push(d); });
  body.innerHTML = '<p class="memory-desc">Suggested from this research. Each one needs your Save; web content was read, so check them.</p>';
  Object.entries(groups).forEach(([type, items]) => {
    const sec = document.createElement('section');
    sec.className = 'rp-proposal-group';
    sec.dataset.type = type;
    const pending = items.filter(d => d.status === 'pending').length;
    sec.innerHTML = `<div class="rp-proposal-head"><h4>${esc(PROPOSAL_TYPE_LABELS[type] || type)} <span class="memory-count">${items.length}</span></h4>
      ${pending > 1 ? `<button type="button" class="memory-toolbar-btn" data-rp-accept-all>${ICON.check}<span>Save all ${pending}</span></button>` : ''}</div>`;
    const root = document.createElement('div');
    root.className = 'rp-proposal-cards';
    sec.appendChild(root);
    body.appendChild(sec);
    items.forEach(d => renderDraftCard({ ...d, session_id: d.session_id || p.id }, { root }));
    sec.querySelector('[data-rp-accept-all]')?.addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      const msg = `Save all ${pending} ${PROPOSAL_TYPE_LABELS[type] || type}?`;
      const ok = await window.styledConfirm(msg, { confirmText: 'Save all' });
      if (!ok) return;
      btn.disabled = true;
      root.querySelectorAll('.draft-card-save').forEach(s => { if (!s.disabled) s.click(); });
    });
  });
}

// ── Sources tab ─────────────────────────────────────────────────

let _sourceFilter = 'all';

async function _renderSources(body) {
  const p = _hub.project;
  renderLoading(body, 'Loading sources…');
  let sources = [];
  try {
    sources = (await api.listSources(p.id)).sources || [];
  } catch (e) {
    renderError(body, { text: 'Sources could not be loaded.', error: e, onRetry: () => _renderSources(body) });
    return;
  }
  if (_hub?.project !== p) return;
  const counts = {};
  sources.forEach(s => { counts[s.source_class] = (counts[s.source_class] || 0) + 1; });
  const excluded = sources.filter(s => !s.included).length;
  const removed = sources.filter(s => s.agent_excluded).length;
  const draw = () => {
    const shown = sources.filter(s => _sourceFilter === 'all' || (_sourceFilter === 'excluded' ? !s.included
      : _sourceFilter === 'removed' ? s.agent_excluded : s.source_class === _sourceFilter));
    body.innerHTML = `
      <div class="skills-summary-strip rp-source-filters" role="group" aria-label="Filter sources">
        <button type="button" class="skills-summary-chip${_sourceFilter === 'all' ? ' active' : ''}" data-sf="all">All <span class="memory-count">${sources.length}</span></button>
        ${Object.keys(api.SOURCE_CLASS_LABELS).filter(c => counts[c]).map(c => `<button type="button" class="skills-summary-chip${_sourceFilter === c ? ' active' : ''}" data-sf="${c}">${esc(api.SOURCE_CLASS_LABELS[c])} <span class="memory-count">${counts[c]}</span></button>`).join('')}
        ${excluded ? `<button type="button" class="skills-summary-chip${_sourceFilter === 'excluded' ? ' active' : ''}" data-sf="excluded">Excluded <span class="memory-count">${excluded}</span></button>` : ''}
        ${removed ? `<button type="button" class="skills-summary-chip${_sourceFilter === 'removed' ? ' active' : ''}" data-sf="removed">Removed by revision <span class="memory-count">${removed}</span></button>` : ''}
      </div>
      ${shown.length ? '' : emptyHtml({ compact: true, className: 'rp-empty', text: 'No sources.' })}
      <ul class="rp-sources">${shown.map(_sourceRow).join('')}</ul>`;
    body.querySelectorAll('[data-sf]').forEach(b => b.addEventListener('click', () => { _sourceFilter = b.dataset.sf; draw(); }));
    const byId = new Map(sources.map(x => [x.id, x]));
    body.querySelectorAll('.rp-source').forEach(li => {
      const s = byId.get(li.dataset.sourceId);
      li.querySelector('[data-rp-override]')?.addEventListener('change', async (e) => {
        const v = e.target.value;
        await _patchSource(s, { override: v || null }, sources, draw);
      });
      li.querySelector('[data-rp-reclass]')?.addEventListener('change', async (e) => {
        await _patchSource(s, { source_class: e.target.value }, sources, draw);
      });
      li.querySelector('[data-rp-open-doc]')?.addEventListener('click', () => _openDoc(s.doc_id));
      li.querySelector('[data-rp-restore-source]')?.addEventListener('click', async (e) => {
        e.currentTarget.disabled = true;
        try {
          const updated = await api.restoreSource(p.id, s.id);
          const i = sources.findIndex(x => x.id === s.id);
          if (i >= 0) sources[i] = { ...s, ...updated };
          showToast('Source restored. The next draft uses it again.');
          await _refreshCounts();
        } catch (err) { showToast(`Not restored: ${_why(err)}`); }
        draw();
      });
    });
  };
  draw();
}

function _sourceRow(s) {
  const href = safeUrl(s.url, { allow: WEB });
  let host = '';
  try { host = href ? new URL(href).hostname.replace(/^www\./, '') : ''; } catch (_) { host = ''; }
  const title = s.title || host || s.url || (s.kind === 'library' ? 'Library document' : 'Upload');
  const ov = s.user_override || '';
  return `
    <li class="rp-source${s.included ? '' : ' excluded'}" data-source-id="${esc(s.id)}">
      <div class="rp-source-top">
        <span class="rp-class-badge rp-class-${esc(s.source_class)}" title="Score ${esc(s.score)}">${esc(api.SOURCE_CLASS_LABELS[s.source_class] || s.source_class)}</span>
        ${href ? `<a class="rp-source-title" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${esc(title)}</a>`
          : s.doc_id ? `<button type="button" class="rp-link-btn rp-source-title" data-rp-open-doc>${esc(title)}</button>` : `<span class="rp-source-title">${esc(title)}</span>`}
        <span class="rp-meta rp-score" title="Source score (0–100)">${esc(s.score)}</span>
      </div>
      <div class="rp-card-meta">
        ${host ? `<span class="rp-meta">${esc(host)}</span>` : ''}
        ${s.topic ? `<span class="rp-meta">${esc(s.topic)}</span>` : ''}
        ${s.published ? `<span class="rp-meta">${esc(_published(s.published))}</span>` : ''}
        <span class="rp-meta">${esc(s.finding_count || 0)} finding${s.finding_count === 1 ? '' : 's'}</span>
        <span class="rp-meta">${s.included ? 'Used' : 'Not used'}${ov ? ' (your choice)' : ''}</span>
        ${s.revision ? `<span class="rp-meta">revision ${esc(s.revision)}</span>` : ''}
      </div>
      ${s.agent_excluded ? `
      <div class="rp-row-actions rp-removed">
        <span class="rp-note">${ICON.warn} Removed by a revision${s.agent_reason ? ': ' + esc(s.agent_reason) : ''}${ov === 'include' ? ' (you chose to use it anyway)' : ''}</span>
        <button type="button" class="memory-toolbar-btn" data-rp-restore-source title="Use this source again">${ICON.undo}<span>Restore</span></button>
      </div>` : ''}
      ${(s.class_reasons || []).length ? `<details class="rp-reasons"><summary>Why ${esc(api.SOURCE_CLASS_LABELS[s.source_class] || s.source_class)}</summary><ul>${s.class_reasons.map(r => `<li>${esc(r)}</li>`).join('')}</ul></details>` : ''}
      <div class="rp-source-controls">
        <label class="rp-inline-label">Use
          <select class="memory-sort-select rp-select" data-rp-override aria-label="Include or exclude this source">
            <option value=""${ov ? '' : ' selected'}>Auto</option>
            <option value="include"${ov === 'include' ? ' selected' : ''}>Always</option>
            <option value="exclude"${ov === 'exclude' ? ' selected' : ''}>Never</option>
          </select></label>
        <label class="rp-inline-label">Class
          <select class="memory-sort-select rp-select" data-rp-reclass aria-label="Reclassify this source">
            ${Object.entries(api.SOURCE_CLASS_LABELS).map(([c, l]) => `<option value="${c}"${c === s.source_class ? ' selected' : ''}>${esc(l)}</option>`).join('')}
          </select></label>
      </div>
    </li>`;
}

async function _patchSource(s, patch, sources, redraw) {
  try {
    const updated = await api.patchSource(_hub.project.id, s.id, patch);
    const i = sources.findIndex(x => x.id === s.id);
    if (i >= 0) sources[i] = { ...s, ...(updated && updated.id ? updated : patch.override !== undefined ? { user_override: patch.override, included: patch.override ? patch.override === 'include' : s.included } : patch) };
    redraw();
    showToast('Saved. "New draft" uses the changed sources.');
  } catch (e) {
    showToast(`Not changed: ${_why(e)}`);
    redraw();
  }
}

// ── Findings tab ────────────────────────────────────────────────

async function _renderFindings(body) {
  const p = _hub.project;
  renderLoading(body, 'Loading findings…');
  let findings = [];
  try {
    findings = (await api.listFindings(p.id, { includeDropped: true })).findings || [];
  } catch (e) {
    renderError(body, { text: 'Findings could not be loaded.', error: e, onRetry: () => _renderFindings(body) });
    return;
  }
  if (_hub?.project !== p) return;
  const active = findings.filter(f => f.status !== 'dropped');
  const dropped = findings.filter(f => f.status === 'dropped' && f.drop_reason);
  if (!active.length && !dropped.length) { renderEmpty(body, { compact: true, className: 'rp-empty', text: 'No findings yet.' }); return; }
  const byTopic = {};
  active.forEach(f => { (byTopic[f.topic || 'General'] ||= []).push(f); });
  body.innerHTML = Object.entries(byTopic).map(([topic, items]) => `
    <section class="rp-findings-group">
      <h4>${esc(topic)} <span class="memory-count">${items.length}</span></h4>
      <ul class="rp-findings">${items.map(_findingRow).join('')}</ul>
    </section>`).join('') + (dropped.length ? `
    <section class="rp-findings-group rp-dropped-group">
      <h4>Dropped by revisions <span class="memory-count">${dropped.length}</span></h4>
      <ul class="rp-findings">${dropped.map(_findingRow).join('')}</ul>
    </section>` : '');
  body.querySelectorAll('[data-rp-restore-finding]').forEach(b => b.addEventListener('click', async () => {
    b.disabled = true;
    try {
      await api.restoreFinding(p.id, b.dataset.rpRestoreFinding);
      showToast('Finding restored.');
      await _refreshCounts();
      _renderFindings(body);
    } catch (err) { showToast(`Not restored: ${_why(err)}`); b.disabled = false; }
  }));
}

function _findingRow(f) {
  const history = Array.isArray(f.history) ? f.history : [];
  const prev = history.length ? history[history.length - 1] : null;
  return `
        <li class="rp-finding${f.contradicts?.length ? ' contradicted' : ''}${f.status === 'dropped' ? ' dropped' : ''}" data-finding-id="${esc(f.id)}">
          <div class="rp-finding-claim">${esc(f.claim)}</div>
          ${f.quote ? `<blockquote class="rp-finding-quote">${esc(f.quote)}</blockquote>` : ''}
          <div class="rp-card-meta">
            ${f.quote ? `<span class="rp-meta ${f.quote_verified ? 'rp-ok' : 'rp-warn'}">${f.quote_verified ? ICON.check + ' quote found in source' : ICON.warn + ' quote not verified'}</span>` : ''}
            ${typeof f.confidence === 'number' ? `<span class="rp-meta">confidence ${Math.round(f.confidence * 100)}%</span>` : ''}
            ${f.focus ? `<span class="rp-meta">dig: ${esc(f.focus)}</span>` : ''}
            ${f.contradicts?.length ? `<span class="rp-meta rp-warn">${ICON.warn} conflicts with ${f.contradicts.length}</span>` : ''}
            ${f.status === 'merged' ? '<span class="rp-meta">merged</span>' : ''}
            ${f.revision ? `<span class="rp-meta">revision ${esc(f.revision)}</span>` : ''}
          </div>
          ${prev ? `<details class="rp-reasons"><summary>Revised${prev.reason ? ': ' + esc(prev.reason) : ''}</summary><ul>${history.map(h => `<li>Before: ${esc(h.claim)}</li>`).join('')}</ul></details>` : ''}
          ${f.status === 'dropped' ? `
          <div class="rp-row-actions rp-removed">
            <span class="rp-note">${ICON.warn} Dropped: ${esc(f.drop_reason || '')}</span>
            <button type="button" class="memory-toolbar-btn" data-rp-restore-finding="${esc(f.id)}" title="Use this finding again">${ICON.undo}<span>Restore</span></button>
          </div>` : ''}
        </li>`;
}

// ── Revisions tab ───────────────────────────────────────────────

const CHANGE_LABELS = {
  exclude_source: 'Removed source', drop_finding: 'Dropped finding', revise_finding: 'Revised finding',
};

async function _renderRevisions(body) {
  const p = _hub.project;
  renderLoading(body, 'Loading revisions…');
  let changes = [];
  try {
    changes = (await api.listChanges(p.id)).changes || [];
  } catch (e) {
    renderError(body, { text: 'Revisions could not be loaded.', error: e, onRetry: () => _renderRevisions(body) });
    return;
  }
  if (_hub?.project !== p) return;
  if (!changes.length) { renderEmpty(body, { compact: true, className: 'rp-empty', text: 'No revisions yet. "Research more" on the Output tab starts one.' }); return; }
  const live = api.LIVE_STATUSES.has(p.status);
  const byRev = {};
  changes.forEach(c => { (byRev[c.revision || 0] ||= []).push(c); });
  body.innerHTML = '<p class="memory-desc">What each "Research more" pass changed, and why. Undo puts it back; the generated documents are re-rendered.</p>'
    + Object.keys(byRev).sort((a, b) => b - a).map(rev => `
    <section class="rp-findings-group" data-revision="${esc(rev)}">
      <h4>Revision ${esc(rev)} <span class="memory-count">${byRev[rev].length}</span></h4>
      <ul class="rp-findings">${byRev[rev].map(c => {
        const before = c.change === 'revise_finding' ? (c.data?.before?.claim || '') : '';
        return `
        <li class="rp-finding${c.reverted ? ' dropped' : ''}" data-change-id="${esc(c.id)}">
          <div class="rp-finding-claim">${esc(CHANGE_LABELS[c.change] || c.change)}: ${esc(c.label || c.data?.title || c.data?.claim || '')}</div>
          ${before ? `<div class="rp-card-meta"><span class="rp-meta">Before: ${esc(before)}</span></div>` : ''}
          <div class="rp-row-actions">
            <span class="rp-meta">Why: ${esc(c.reason || '—')}</span>
            ${c.reverted ? '<span class="rp-meta">undone</span>'
              : `<button type="button" class="memory-toolbar-btn" data-rp-revert="${esc(c.id)}"${live ? ' disabled' : ''}>${ICON.undo}<span>Undo</span></button>`}
          </div>
        </li>`; }).join('')}</ul>
    </section>`).join('');
  body.querySelectorAll('[data-rp-revert]').forEach(b => b.addEventListener('click', async () => {
    b.disabled = true;
    try {
      await api.revertChange(p.id, b.dataset.rpRevert);
      showToast('Undone.');
      await _refreshCounts();
      _renderRevisions(body);
    } catch (err) { showToast(`Not undone: ${_why(err)}`); b.disabled = false; }
  }));
}

/** Re-read project for tab counts after undo; tab not re-rendered. */
async function _refreshCounts() {
  const h = _hub;
  if (!h) return;
  try { h.project = { ...h.project, ...(await api.getProject(h.id)) }; } catch (_) { return; }
  if (_hub !== h) return;
  const counts = h.project.counts || {};
  const set = (key, n) => {
    const btn = h.container.querySelector(`[data-rp-tab="${key}"]`);
    if (!btn) return;
    let badge = btn.querySelector('.memory-count');
    if (!n) { badge?.remove(); return; }
    if (!badge) { badge = document.createElement('span'); badge.className = 'memory-count'; btn.append(' ', badge); }
    badge.textContent = String(n);
  };
  set('sources', counts.sources);
  set('findings', counts.findings);
}

// ── Drafts tab ──────────────────────────────────────────────────

function _renderDrafts(body) {
  const h = _hub;
  const p = h.project;
  const drafts = [...(p.drafts || [])].sort((a, b) => b.number - a.number);
  if (!drafts.length) { renderEmpty(body, { compact: true, className: 'rp-empty', text: 'No drafts yet.' }); return; }
  body.innerHTML = `
    <div class="rp-row-actions">
      <button type="button" class="memory-toolbar-btn" data-rp-compare disabled title="Tick two drafts to compare">${ICON.compare}<span>Compare</span></button>
      <button type="button" class="memory-toolbar-btn" data-rp-newdraft${api.LIVE_STATUSES.has(p.status) ? ' disabled' : ''}>${ICON.plus}<span>New draft</span></button>
    </div>
    <ul class="rp-drafts">${drafts.map(d => `
      <li class="rp-draft${d.id === p.current_draft_id ? ' current' : ''}" data-draft-id="${esc(d.id)}">
        <label class="rp-check"><input type="checkbox" data-rp-cmp="${esc(d.id)}"${h.compare.has(d.id) ? ' checked' : ''}${d.doc_id && d.status === 'done' ? '' : ' disabled'} aria-label="Select draft ${esc(d.number)} to compare"></label>
        <div class="rp-draft-main">
          <div class="rp-draft-title">Draft ${esc(d.number)}${d.id === p.current_draft_id ? ' <span class="rp-meta">current</span>' : ''}</div>
          <div class="rp-card-meta"><span class="rp-meta">${esc(api.FORMAT_LABELS[d.format] || d.format || '')}</span>${d.resolved_style ? `<span class="rp-meta">${esc(api.STYLE_LABELS[d.resolved_style] || d.resolved_style)}</span>` : ''}<span class="rp-meta">${esc(d.status)}</span><span class="rp-meta">${esc(api.ageText(d.created_at))}</span></div>
          ${d.feedback ? `<div class="rp-draft-feedback">${esc(d.feedback)}</div>` : ''}
        </div>
        <div class="rp-row-actions">
          ${d.doc_id ? `<button type="button" class="memory-toolbar-btn" data-rp-open="${esc(d.doc_id)}">${ICON.open}<span>Open</span></button>` : ''}
          ${d.status === 'done' ? `<button type="button" class="memory-toolbar-btn" data-rp-redo="${esc(d.id)}" title="New draft based on this one">${ICON.plus}</button>` : ''}
        </div>
      </li>`).join('')}</ul>`;
  _wireDocButtons(body);
  const cmpBtn = body.querySelector('[data-rp-compare]');
  const sync = () => { cmpBtn.disabled = h.compare.size !== 2; };
  body.querySelectorAll('[data-rp-cmp]').forEach(cb => cb.addEventListener('change', () => {
    if (cb.checked) {
      h.compare.add(cb.dataset.rpCmp);
      while (h.compare.size > 2) h.compare.delete(h.compare.values().next().value);
    } else {
      h.compare.delete(cb.dataset.rpCmp);
    }
    body.querySelectorAll('[data-rp-cmp]').forEach(x => { x.checked = h.compare.has(x.dataset.rpCmp); });
    sync();
  }));
  sync();
  cmpBtn.addEventListener('click', () => { const [a, b] = [...h.compare]; _compareDialog(a, b); });
  body.querySelector('[data-rp-newdraft]').addEventListener('click', () => _newDraftDialog());
  body.querySelectorAll('[data-rp-redo]').forEach(b => b.addEventListener('click', () => _newDraftDialog(b.dataset.rpRedo)));
}

// ── Documents tab ───────────────────────────────────────────────

function _renderDocs(body) {
  const p = _hub.project;
  body.innerHTML = renderDocList(p.docs || [], { reportPath: p.report_path });
  _wireDocButtons(body);
}

/** Project documents; generated ones locked, with "Edit in wiki" when page exists. */
export function renderDocList(docs, { reportPath = null } = {}) {
  const active = docs.filter(d => !d.archived);
  const archived = docs.filter(d => d.archived);
  if (!docs.length) return emptyHtml({ compact: true, className: 'rp-empty', text: 'No documents yet.' });
  const row = (d) => `
    <li class="rp-doc${d.read_only ? ' read-only' : ''}" data-doc-id="${esc(d.doc_id)}">
      <span class="rp-doc-kind">${esc(api.DOC_KIND_LABELS[d.kind] || d.kind)}</span>
      <span class="rp-doc-title">${d.read_only ? `<span class="rp-lock" title="Generated: read-only. Comments are still allowed." aria-label="Read-only">${ICON.lock}</span>` : ''}${esc(d.title)}</span>
      <span class="rp-row-actions">
        <button type="button" class="memory-toolbar-btn" data-rp-open="${esc(d.doc_id)}">${ICON.open}<span>Open</span></button>
        ${d.read_only && reportPath ? `<button type="button" class="memory-toolbar-btn" data-rp-wiki-edit="${esc(reportPath)}" title="Edit the report in the wiki (${esc(reportPath)}); your edits are kept when the research updates">${ICON.wiki}<span>Edit in wiki</span></button>` : ''}
      </span>
    </li>`;
  return `
    <p class="memory-desc">Generated documents are read-only (you can still comment on them); ${reportPath
      ? `edit the report in its <button type="button" class="rp-link-btn rp-inline-link" data-rp-wiki-edit="${esc(reportPath)}" title="${esc(reportPath)}">wiki page</button>`
      : 'edit the report in the wiki once a draft exists'}. Open comments feed the next draft.</p>
    <ul class="rp-docs">${active.map(row).join('')}</ul>
    ${archived.length ? `<details class="rp-archived-docs"><summary>Archived by tidy (${archived.length})</summary><ul class="rp-docs">${archived.map(row).join('')}</ul></details>` : ''}`;
}

export function wireDocList(root) { _wireDocButtons(root); }
