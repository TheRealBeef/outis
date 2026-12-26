// Projects UI (Chats window project groups, chat menus, window, recap). Project = workspace shared by chats: files
// + PROJECT.md. Server: src/projects/routes.py. Server names set as text or escaped.

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import { registerContextMenu, openContextMenu } from '../ui/widgets/contextMenu.js';
import { undoToast } from '../data/trash.js';
import { buildToolWindow, closeToolWindow, settleClosingWindow } from '../ui/window/shell.js';
import { isMinimized as modalIsMinimized, restore as modalRestore, minimize as modalMinimize } from '../ui/window/modalManager.js';
import { mdToHtml, renderMermaid } from '../ui/widgets/markdown.js';
import { wikiLinksToLabels } from '../ui/widgets/wikiLinkText.js';
import { renderLoading, renderError, errorText } from '../ui/widgets/panelStates.js';
import { renderEmpty, enhanceTabStrip, fitTabRow } from '../ui/widgets/libraryChrome.js';
import { registerStripChips, renderStrip } from '../chat/contextRefs.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { applyEdgeDock } from '../ui/window/modalSnap.js';
import { renderLead, refreshLead, focusLeadStep, limitsFoldHtml, limitsFrom, pickLeadRun } from './lead.js';
import { renderCode, forgetCode } from './code.js';
import { renderSections, forgetSections } from './sections.js';
import { mountWeeklyReview } from './weeklyReview.js';
import { renderBoard, refreshBoard, renderSummaryBlock } from './board.js';
import { PAGE_VIEWS, renderPage, refreshPage } from './pages.js';
import { mountStory, refreshStory } from './story.js';
import { renderLinks } from './links.js';
import { afterPress, pressing } from './questions.js';
import { workerWord } from './words.js';
import { syncStrip } from './strip.js';
import { REVIEW_KINDS, reviewListsHtml, wireReviewLists } from './reviewStart.js';
import { want as liveWant, onPing, connected as liveConnected, covered as liveCovered, debounce as liveDebounce, FALLBACK_MS } from './live.js';
import { relTime } from '../ui/widgets/relTime.js';
import { fmtDate } from '../ui/widgets/fmtTime.js';
import { registerView, pushView, sameView } from '../ui/window/viewHistory.js';
import { createFileBrowser, browserHtml } from '../workspace/files.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson, throwIfNotOk } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { registerOpener, openWindow } from '../ui/window/registry.js';
import { isPlanPath, planTextEditor } from '../plans/editor.js';
import { mountNewFrom, newFromValue, newFromPending } from './newFrom.js';
import { renderSpotBar, spotKey, logSectionHtml, wireLog, renderPullProposals, askDeleteProject, askArchiveProject, loadCategories, categoryOptions } from './spot.js';
import { groupRows, statusOf } from './boardFilters.js';

const API = '/api/projects';
const PANEL_ID = 'project-panel';
const LANDING_KEY = 'outis-project-landing';
const TEXT_EDIT_MAX = 2 * 1024 * 1024;

const _svg = (name, size = 14) => drawIcon(name, { size });
const ICONS = {
  project: 'briefcase',
  idea: 'lightbulb',
  plus: 'plus',
  open: 'external-link',
  x: 'x',
  archive: 'archive',
  restore: 'archive-restore',
  trash: 'trash-2',
  rename: 'square-pen',
  chat: 'message-square',
  leave: 'log-out',
  upload: 'upload',
  download: 'download',
  wiki: 'book-open-text',
  edit: 'square-pen',
  history: 'file-clock',
  recap: 'sparkles',
  back: 'chevron-left',
  more: 'ellipsis',
  clock: 'clock',
  pause: 'pause',
  play: 'play',
  image: 'image',
  text: 'file-text',
  pdf: 'file',
  office: 'file-spreadsheet',
  other: 'file',
  main: 'star',
  search: 'search',
  folder: 'folder',
  newFile: 'file-plus',
  info: 'info',
  video: 'clapperboard',
  storyboard: 'layout-template',
  board: 'layout-grid',
  sparkles: 'sparkles',
};
export function projectIcon(name = 'project', size = 14) { return _svg(ICONS[name] || ICONS.project, size); }


let _projects = [];
let _settings = {};
let _chatProject = new Map();
let _loaded = false;
let _loading = null;
let _loadError = null;
let _pendingProject = null;
let _recapTimer = null;
let _escSync = null;  // inner Escape layer

const P = {
  view: 'project',
  id: null,
  tab: 'overview',
  pageFold: null,
  leadActive: false,
  detail: null,
  archived: [],
  editMain: false,
  editFile: null,
  folder: '',
  fileQ: '',
  keep: false,
  q: '',
  logImages: null,
};

function _err(e, prefix = '') { try { uiModule.showError((prefix ? prefix + ': ' : '') + errorText(e)); } catch (_) { /* no toast host */ } }

function _enc(path) { return String(path).split('/').map(encodeURIComponent).join('/'); }
function _fileUrl(pid, path, download = false) {
  return `${API}/${encodeURIComponent(pid)}/files/${_enc(path)}${download ? '?download=1' : ''}`;
}

function _api(method, path, body) {
  return apiJson(API + path, body instanceof FormData ? { method, form: body } : { method, body });
}

function _ago(iso) {
  return relTime(iso);
}

function _day(iso) {
  return iso ? fmtDate(iso) : '';
}


function _changed() {
  try { window.dispatchEvent(new CustomEvent('outis:projects-changed')); } catch (_) { /* old browsers */ }
}


/** Load active projects. */
export async function loadProjects() {
  if (_loading) return _loading;
  _loading = (async () => {
    try {
      const data = await _api('GET', '?status=active');
      _projects = Array.isArray(data.projects) ? data.projects : [];
      _settings = data.settings || {};
      const map = new Map();
      for (const p of _projects) for (const sid of p.chat_ids || []) map.set(sid, p.id);
      const left = [..._chatProject.keys()].filter(sid => !map.has(sid));
      _chatProject = map;
      if (left.length) sessionModule.refreshSessionRows(left).catch(() => { /* next chats ping */ });
      _loaded = true;
      _loadError = null;
      _fetchUnknownChats(map);
    } catch (e) {
      _loadError = e;
    }
    try { sessionModule.renderSessionList(); } catch (_) { /* chat list not mounted */ }
    if (_panelOpen()) {
      _renderNav();
      if (P.view === 'project' && P.tab === 'chats' && P.detail && !P.keep && !P.editFile) _renderMain();
    }
    try { syncStrip(); } catch (_) { /* chat view not mounted */ }
    return _projects;
  })();
  try { return await _loading; } finally { _loading = null; }
}

export function getProjects() { return _projects.slice(); }
export function projectOfChat(sid) {
  const pid = _chatProject.get(sid);
  return pid ? _projects.find(p => p.id === pid) || null : null;
}

/** Chat row menu: [{id, name, current}]. */
export function projectChoices(sid) {
  const cur = _chatProject.get(sid) || null;
  return _projects.map(p => ({ id: p.id, name: p.name, current: p.id === cur }));
}

/** Move chat into project. */
export async function moveChatToProject(sid, pid) {
  if (!sid || !pid) return false;
  try {
    await _api('POST', `/${encodeURIComponent(pid)}/chats`, { session_id: sid });
    const p = _projects.find(x => x.id === pid);
    uiModule.showToast(p ? `Moved to project ${p.name}` : 'Moved to the project');
    await loadProjects();
    _refreshOpen();
    return true;
  } catch (e) {
    _err(e, 'Not moved');
    return false;
  }
}

/** Take chat out of its project. */
export async function leaveProject(sid) {
  const pid = _chatProject.get(sid) || (P.detail && P.detail.chats?.some(c => c.id === sid) ? P.detail.id : null);
  if (!pid) return false;
  try {
    await _api('DELETE', `/${encodeURIComponent(pid)}/chats/${encodeURIComponent(sid)}`);
    uiModule.showToast('Left the project');
    await loadProjects();
    _refreshOpen();
    return true;
  } catch (e) {
    _err(e, 'Not changed');
    return false;
  }
}

/** New project dialog with chat `sid` as a member. */
export function newProjectWithChat(sid) { return openNewProjectDialog({ sid }); }

function _templatesHtml() {
  const words = _settings.section_words || {};
  return Object.entries(_settings.section_templates || {}).map(([k, on], i) => {
    const hint = `${on.map(s => words[s] || s).join(' + ')} + Log`;
    return `<button type="button" class="memory-cat-chip project-board-chip${i ? '' : ' active'}" role="radio" aria-checked="${!i}" data-template="${_esc(k)}" title="${_esc(hint)}">${_esc(k[0].toUpperCase() + k.slice(1))}</button>`;
  }).join('');
}

/** POST /api/projects body from the New project form. */
export function newProjectBody({ goal = '', doneWhen = '', name = '', handOff = true, limits = {}, sid = '', template = '', category = '' } = {}) {
  goal = goal.trim(); doneWhen = doneWhen.trim(); name = name.trim();
  const body = {};
  if (template) body.template = template;
  if (category) body.category = category;
  if (name) body.name = name;
  if (sid) body.session_id = sid;
  if (handOff) body.hand_off = { goal, done_when: doneWhen, ...(Object.keys(limits).length ? { limits } : {}) };
  else body.goals = goal + (doneWhen ? `\n\nDone when: ${doneWhen}` : '');
  return body;
}

/** One-step New project: goal, done when, name (optional), Hand off switch, folded Limits. */
export async function openNewProjectDialog({ sid = '' } = {}) {
  if (!Object.keys(_settings).length) await loadProjects();
  const form = document.createElement('form');
  form.className = 'project-main-edit project-new-form';
  form.innerHTML = `
    ${sid ? '' : '<div class="project-new-from"></div>'}
    <label class="project-field-label" for="project-new-goal">Goal</label>
    <textarea id="project-new-goal" class="styled-prompt-input project-textarea" rows="3" placeholder="What the project should reach"></textarea>
    <label class="project-field-label" for="project-new-done">Done when <span class="project-muted">(optional)</span></label>
    <textarea id="project-new-done" class="styled-prompt-input project-textarea" rows="2" placeholder="Empty: the lead works it out in its brief"></textarea>
    <label class="project-field-label" for="project-new-name">Name <span class="project-muted">(optional)</span></label>
    <input id="project-new-name" class="styled-prompt-input" maxlength="120" placeholder="Empty: named from the goal">
    <span class="project-field-label" id="project-new-template-label">Kind <span class="project-muted">(switches sections on; change them later)</span></span>
    <div class="project-new-templates" role="radiogroup" aria-labelledby="project-new-template-label">${_templatesHtml()}</div>
    <label class="project-field-label" for="project-new-category">Category <span class="project-muted">(its wiki folder goes under this area)</span></label>
    <select id="project-new-category" class="memory-sort-select"><option value="">Default</option></select>
    <label class="project-new-switch"><span class="admin-switch"><input type="checkbox" id="project-new-handoff" checked><span class="admin-slider"></span></span><span>Hand off to a lead</span></label>
    <p class="project-muted project-new-hint"></p>
    <div class="project-new-limits">${limitsFoldHtml(_settings.lead_limits || {}, _settings.lead_limit_caps || {})}</div>
    <div class="project-edit-error" role="alert" hidden></div>
    ${sid ? '' : reviewListsHtml()}`;
  const $f = (s) => form.querySelector(s);
  mountNewFrom($f('.project-new-from'), form);
  loadCategories().then((cats) => {
    const sel = $f('#project-new-category');
    if (!sel?.isConnected) return;
    sel.innerHTML = categoryOptions(cats, cats.default);
  }).catch(() => { /* default category */ });
  const sync = () => {
    const on = $f('#project-new-handoff').checked;
    $f('.project-new-limits').hidden = !on;
    $f('.project-new-hint').textContent = on
      ? 'A lead chat starts now: it reads the project, asks what is unclear or writes its brief, then plans the work and runs it in chats of this project.'
      : 'A plain project; the goal goes to its page. Hand off later from its Overview.';
    $f('#project-new-done').placeholder = on ? 'Empty: the lead works it out in its brief' : 'How you will know it is done';
  };
  $f('#project-new-handoff').addEventListener('change', sync);
  $f('.project-new-templates').addEventListener('click', (e) => {
    const b = e.target.closest('[data-template]');
    if (!b) return;
    form.querySelectorAll('[data-template]').forEach(x => { const on = x === b; x.classList.toggle('active', on); x.setAttribute('aria-checked', String(on)); });
  });
  sync();
  const limitsFold = async () => {
    const box = $f('.project-new-limits');
    if (Object.keys(_settings).length) {
      box.innerHTML = limitsFoldHtml(_settings.lead_limits || {}, _settings.lead_limit_caps || {});
      $f('.project-new-templates').innerHTML = _templatesHtml();
      return;
    }
    renderError(box, { text: "Couldn't load the lead limits.", error: _loadError,
      onRetry: async () => { renderLoading(box); await loadProjects(); limitsFold(); } });
  };
  if (!Object.keys(_settings).length) limitsFold();
  let busy = false;
  const create = async (dlg) => {
    if (busy) return;
    const errBox = $f('.project-edit-error');
    const body = newProjectBody({ goal: $f('#project-new-goal').value, doneWhen: $f('#project-new-done').value,
      name: $f('#project-new-name').value, handOff: $f('#project-new-handoff').checked, limits: limitsFrom(form), sid,
      template: form.querySelector('[data-template][aria-checked="true"]')?.dataset.template || '',
      category: $f('#project-new-category')?.value || '' });
    if (newFromPending($f('.project-new-from'))) {
      errBox.hidden = false; errBox.textContent = 'Pick what to start from, or choose Nothing.'; return;
    }
    const from = newFromValue($f('.project-new-from'));
    if (from) body.from = from;
    if (!body.hand_off?.goal && !body.goals && !body.name) {
      errBox.hidden = false; errBox.textContent = 'Write the goal first.'; $f('#project-new-goal').focus(); return;
    }
    if (body.hand_off && !body.hand_off.goal) {
      errBox.hidden = false; errBox.textContent = 'The lead needs a goal.'; $f('#project-new-goal').focus(); return;
    }
    busy = true;
    const btn = dlg.foot.querySelector('.confirm-btn-primary');
    if (btn) { btn.disabled = true; btn.textContent = body.name ? 'Creating…' : 'Naming and creating…'; }
    errBox.hidden = true;
    try {
      const p = await _api('POST', '', body);
      dlg.close(p);
    } catch (e) {
      errBox.hidden = false; errBox.textContent = errorText(e, 'The project was not created.');
      if (btn) { btn.disabled = false; btn.textContent = 'Create'; }
    } finally { busy = false; }
  };
  form.addEventListener('submit', (e) => { e.preventDefault(); });
  const dlg = uiModule.styledDialog({
    id: 'project-new-dialog', title: sid ? 'New project with this chat' : 'New project', body: form, closeButton: true,
    className: 'project-new-box', focus: '#project-new-goal',
    buttons: [{ label: 'Cancel', value: null }, { label: 'Create', kind: 'primary', onClick: create }],
    onKey: (e, d) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); create(d); } },
  });
  wireReviewLists(form, () => dlg.close(null));
  const p = await dlg.done;
  if (!p) return null;
  uiModule.showToast(p.lead ? `Made project ${p.name}: the lead is reading it` : (sid ? `Made project ${p.name} with this chat` : `Made project ${p.name}`));
  if (p.from?.warnings?.length) uiModule.showToast(p.from.warnings.join(' '));
  await loadProjects();
  _changed();
  openProject(p.id);
  return p;
}


/** New chat joins `pid` on first message. */
export function newChatInProject(pid) {
  const p = _projects.find(x => x.id === pid);
  if (!p) return;
  window.newChat?.();
  _pendingProject = { id: p.id, name: p.name };
  renderStrip();
  uiModule.showToast(`New chat in ${p.name}: it joins the project when you send the first message`);
}

/** sessions.js hook: pending chat created, before first turn. */
export async function claimPendingChat(sid) {
  const pend = _pendingProject;
  _pendingProject = null;
  renderStrip();
  if (pend && !sid) uiModule.showToast("Incognito chats can't join a project");
  if (!pend || !sid) return;
  try {
    await _api('POST', `/${encodeURIComponent(pend.id)}/chats`, { session_id: sid });
    loadProjects();
  } catch (e) {
    _err(e, `The chat did not join ${pend.name}`);
  }
}

registerStripChips(() => {
  if (_pendingProject) {
    return [{ kind: 'project', label: _pendingProject.name, title: `This new chat goes into the project ${_pendingProject.name}`,
      onRemove: () => { _pendingProject = null; renderStrip(); } }];
  }
  return [];
});

window.addEventListener('outis:chat-switched', (e) => {
  if (_pendingProject && e?.detail?.to) { _pendingProject = null; renderStrip(); }
});
document.addEventListener('click', (e) => {
  if (_pendingProject && e.isTrusted && e.target?.closest?.('#top-new-chat')) {
    _pendingProject = null;
    renderStrip();
  }
}, true);

window.addEventListener('outis:chat-busy-change', (e) => {
  if (e?.detail?.active) return;
  clearTimeout(_recapTimer);
  _recapTimer = setTimeout(() => {
    let sid = '';
    try { sid = sessionModule.getCurrentSessionId(); } catch (_) { sid = ''; }
    const pid = sid && _chatProject.get(sid);
    if (!pid || !Number(_settings.recap_every || 0)) return;
    _api('POST', `/${encodeURIComponent(pid)}/recap`, { session_id: sid, auto: true }).catch((err) => {
      console.warn('[projects] recap failed', err);
      uiModule.showError("Couldn't update the project recap.");
    });
  }, 1500);
});

const WORKER_LIVE = new Set(['queued', 'running', 'blocked', 'checking']);
const RUN_BADGE = { active: 'leading', done: 'done', stopped: 'stopped', limit: 'at a limit' };

function _leadsOf(lead) {
  return lead?.leads?.length ? lead.leads : (lead?.session_id ? [{ session_id: lead.session_id, status: lead.status, run_id: lead.run_id }] : []);
}

function _projectMenu(p) {
  return [
    { label: 'Open project', icon: projectIcon('open'), action: () => openProject(p.id) },
    { label: 'New chat in project', icon: projectIcon('plus'), action: () => newChatInProject(p.id) },
    { label: 'Rename', icon: projectIcon('rename'), action: () => _rename(p) },
    { label: 'New video', icon: projectIcon('video'), action: () => _newVideo(p) },
    { label: 'New storyboard', icon: projectIcon('storyboard'), action: () => _newStoryboard(p) },
    ...((p.chat_ids || []).length ? [{ label: 'Remove chats…', icon: projectIcon('leave'), action: () => _removeChats(p) }] : []),
    { separator: true },
    { label: 'Archive…', icon: projectIcon('archive'), action: () => _archive(p) },
    { label: 'Move to Trash', icon: projectIcon('trash'), danger: true, action: () => _delete(p) },
  ];
}

registerContextMenu(`#chat-nav-projects .cn-card, #${PANEL_ID} .project-card`, (card) => {
  const p = _projects.find(x => x.id === (card.dataset.projectId || card.dataset.id));
  return p ? _projectMenu(p) : [];
});


async function _rename(p) {
  const name = await uiModule.styledPrompt('Rename the project:', {
    title: 'Rename project', defaultValue: p.name, confirmText: 'Rename', maxLength: 120,
  });
  if (!name || !name.trim() || name.trim() === p.name) return;
  try {
    await _api('PATCH', `/${encodeURIComponent(p.id)}`, { name: name.trim() });
    await loadProjects();
    _refreshOpen();
  } catch (e) { _err(e, 'Not renamed'); }
}

async function _archive(p) {
  if (!(await askArchiveProject(p))) return false;
  uiModule.showToast(`Archiving ${p.name}: keeping its files…`);
  try {
    await _api('POST', `/${encodeURIComponent(p.id)}/archive`);
    uiModule.undoToastFor(`Archived ${p.name}`, () => _restore(p), { actionIcon: projectIcon('restore', 12) });
    await loadProjects();
    try { await sessionModule.loadSessions(); } catch (_) { /* chat list */ }
    if (_panelOpen()) await _loadArchived();
    _refreshOpen();
    _changed();
    return true;
  } catch (e) { _err(e, 'Not archived'); return false; }
}

async function _removeChats(p) {
  const all = p.chat_ids || [];
  const leads = _leadsOf(p.lead).filter(l => l.status === 'active');
  const live = new Set(leads.map(l => l.run_id));
  const busy = new Set([...leads.map(l => l.session_id),
    ...(p.lead?.workers || []).filter(w => WORKER_LIVE.has(w.status) && live.has(w.run_id)).map(w => w.session_id)]);
  const ids = all.filter(id => !busy.has(id));
  if (!ids.length) { uiModule.showToast('Only the running lead and its workers are in this project; stop the run first.'); return; }
  const body = document.createElement('div');
  body.innerHTML = `<p id="project-chats-msg">Take ${ids.length} chat${ids.length === 1 ? '' : 's'} out of "${_esc(p.name)}"? The project keeps its page, Log, sections and files.${busy.size ? ' The running lead and its workers stay.' : ''}</p>
    <div role="radiogroup" aria-label="The chats">
      <label class="project-new-switch"><input type="radio" name="project-chats-how" value="leave" checked><span>Keep them as plain chats</span></label>
      <label class="project-new-switch"><input type="radio" name="project-chats-how" value="trash"><span>Move them to the Trash <span class="project-muted">(favourites are kept)</span></span></label>
    </div>`;
  const dlg = uiModule.styledDialog({ id: 'project-chats-dialog', title: 'Remove chats', body, describedBy: 'project-chats-msg', closeButton: true,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Remove', kind: 'primary',
      onClick: (d) => d.close(body.querySelector('input[name="project-chats-how"]:checked')?.value || 'leave') }] });
  const how = await dlg.done;
  if (!how) return;
  const left = [];
  for (const sid of ids) {
    try { await _api('DELETE', `/${encodeURIComponent(p.id)}/chats/${encodeURIComponent(sid)}`); left.push(sid); } catch (e) { _err(e, 'Not removed'); break; }
  }
  if (how === 'trash' && left.length) await sessionModule.trashSessions(left);
  else if (left.length) uiModule.showToast(`${left.length} chat${left.length === 1 ? '' : 's'} left ${p.name}`);
  await loadProjects();
  try { await sessionModule.loadSessions(); } catch (_) { /* chat list */ }
  _refreshOpen();
}

async function _restore(p) {
  try {
    await _api('POST', `/${encodeURIComponent(p.id)}/restore`);
    uiModule.showToast(`Restored ${p.name}. Folders removed at archive (environments, caches, tool output) need rebuilding.`);
    await loadProjects();
    try { await sessionModule.loadSessions(); } catch (_) { /* chat list */ }
    if (_panelOpen()) {
      P.view = 'project';
      P.id = p.id;
      await _loadArchived();
      await _loadDetail();
    }
    _changed();
  } catch (e) { _err(e, 'Not restored'); }
}

async function _delete(p) {
  const wiki = await askDeleteProject(p);
  if (!wiki) return;
  try {
    const out = await _api('DELETE', `/${encodeURIComponent(p.id)}?wiki=${encodeURIComponent(wiki)}`);
    const after = async () => {
      await loadProjects();
      try { await sessionModule.loadSessions(); } catch (_) { /* chat list */ }
      if (_panelOpen()) { await _loadArchived(); _renderNav(); _renderMain(); }
    };
    if (P.id === p.id) { P.id = null; P.detail = null; }
    undoToast(`Moved ${p.name} to the Trash`, out.undo?.source || 'projects', out.undo?.id || p.id, { onRestored: after });
    await after();
    _changed();
  } catch (e) { _err(e, 'Not deleted'); }
}

// "Keep how long": days archived before the Trash (empty = setting, 0 = never)
async function _openKeep() {
  if (!P.detail) return;
  if (!(await _flushEdits())) return;
  _clearMainEdit();
  P.keep = true;
  P.editMain = false; P.editFile = null;
  _renderMain();
}

function _renderKeep(body) {
  const p = P.detail;
  const field = (id, label, hint) => `
        <label class="project-field-label" for="${id}">${label}</label>
        <input id="${id}" class="styled-prompt-input" type="number" min="0" max="3650" step="1" inputmode="numeric">
        <p class="project-muted">${hint}</p>`;
  const deleteDflt = _settings.delete_days ?? 30;
  body.innerHTML = `
    <div class="project-main-edit project-keep">
      <div class="project-doc-bar">
        <button type="button" class="memory-toolbar-btn" data-act="keep-cancel">${projectIcon('back', 12)}<span>Back</span></button>
        <span class="project-muted">Empty = the setting (Settings > Library & Wiki > Projects); 0 = never.</span>
      </div>
      ${field('project-keep-delete', 'Move to the Trash after this many archived days', `The setting is ${_esc(deleteDflt)} days. Projects are never archived automatically; its files are kept when you archive it.`)}
      <div class="project-edit-error" role="alert" hidden></div>
      <div class="project-actions">
        <button type="button" class="memory-toolbar-btn" data-act="keep-cancel">Cancel</button>
        <button type="button" class="memory-toolbar-btn project-primary" data-act="keep-save">Save</button>
      </div>
    </div>`;
  const d = body.querySelector('#project-keep-delete');
  if (d) { d.value = p.delete_days_override == null ? '' : String(p.delete_days_override); d.placeholder = String(deleteDflt); }
  setTimeout(() => d?.focus({ preventScroll: true }), 30);
}

function _keepValue(input) {
  const raw = String(input?.value ?? '').trim();
  if (raw === '') return null;
  const n = Number(raw);
  return Number.isInteger(n) && n >= 0 && n <= 3650 ? n : NaN;
}

async function _saveKeep() {
  const p = P.detail;
  if (!p) return;
  const errBox = $('.project-edit-error');
  const body = {};
  const d = $('#project-keep-delete');
  if (d) body.delete_days = _keepValue(d);
  if (Object.values(body).some(v => Number.isNaN(v))) {
    if (errBox) { errBox.hidden = false; errBox.textContent = 'A whole number of days from 0 to 3650, or empty for the setting.'; }
    return;
  }
  try {
    await _api('PATCH', `/${encodeURIComponent(p.id)}`, body);
    P.keep = false;
    uiModule.showToast('Saved');
    await loadProjects();
    if (p.status === 'archived') await _loadArchived();
    await _loadDetail();
  } catch (e) {
    if (errBox) { errBox.hidden = false; errBox.textContent = errorText(e); } else _err(e, 'Not saved');
  }
}


function _panel() { return document.getElementById(PANEL_ID); }
function _panelOpen() {
  return isWindowShown(_panel());
}
function $(sel) { return _panel()?.querySelector(sel) || null; }

function _refreshOpen() {
  if (!_panelOpen()) return;
  _renderNav();
  if (P.view === 'project' && P.id) _loadDetail();
  else if (P.view === 'board') refreshBoard();
  else refreshPage();
}

/** Archived projects: the Archive & Trash window at Projects. */
function _openArchived() { openWindow('archive', { kind: 'projects' }); }

/** Open Projects window; `{view: 'archived'}` opens the Archive & Trash window instead. */
export async function openProjects(opts = {}) {
  if (opts.view === 'archived') { _openArchived(); return; }
  settleClosingWindow(PANEL_ID);
  const fresh = !_panelOpen();
  if (_panel() && opts.id && opts.id !== P.id && !(await _flushEdits())) return;
  if (opts.id) { P.view = 'project'; P.id = opts.id; }
  else if (_isPage(opts.view)) P.view = opts.view;
  else if (opts.view === 'board' || (fresh && !opts.tab && _landing() === 'board')) P.view = 'board';
  if (opts.tab) P.tab = tabKey(opts.tab);
  liveWant('projects-window', true);
  const existing = _panel();
  if (existing) {
    if (modalIsMinimized(PANEL_ID)) modalRestore(PANEL_ID);
    existing.classList.remove('hidden');
  } else {
    _build();
  }
  if (!_loaded || (P.view === 'project' && P.id && !_projects.some(x => x.id === P.id))) await loadProjects();
  else if (fresh) loadProjects();
  if (P.view === 'project' && !P.id && _projects.length) P.id = _projects[0].id;
  _renderNav();
  await _loadArchived();
  if (P.view === 'project' && P.id) await _loadDetail();
  else _renderMain();
  if (fresh) _vRoot = _viewState(); else _noteView();
}

function _landing() { return Storage.get(LANDING_KEY) === 'list' ? 'list' : 'board'; }
function _setLanding(v) { try { Storage.set(LANDING_KEY, v); } catch (_) { /* private mode */ } }

const _isPage = (v) => PAGE_VIEWS.some(([k]) => k === v);

/** The board, or a page across projects. */
async function _showBoard(view = 'board') {
  if (!(await _flushEdits())) return;
  _clearMainEdit();
  P.editMain = false; P.editFile = null; P.keep = false;
  P.view = view;
  _renderNav();
  _renderMain();
  _noteView();
}

async function _openFromBoard(pid, tab) {
  P.view = 'project'; P.id = pid; P.tab = tabKey(tab);
  _renderNav();
  await _loadDetail();
  _noteView();
}

/** Old link names: `main` (Project page) and `lead` (Lead) are the Overview now. */
export function tabKey(tab) {
  const t = String(tab || '');
  return t === 'main' || t === 'lead' || t === 'overview' ? 'overview' : (t === 'plan' || t === 'review' || t === 'timeline' || t === 'story' || t === 'tasks' || t === 'files' || t === 'chats' || t === 'video' || t === 'storyboard' ? t : 'overview');
}

/** `opts.step`: scroll the Plan tab to that plan step (project strip link, Overview step). */
export async function openProject(pid, tab, opts = {}) {
  if (opts.run) pickLeadRun(pid, opts.run);
  await openProjects({ id: pid, tab });
  if (opts.step && P.tab === 'plan') focusLeadStep(opts.step);
}

export async function closeProjects() {
  const modal = _panel();
  if (!modal) return;
  if (!(await _flushEdits())) return;
  _clearMainEdit();
  P.editMain = false; P.editFile = null; P.keep = false;
  _fb?.destroy(); _fb = null;
  _escSync?.drop(); _escSync = null;
  liveWant('projects-window', false);
  if (!closeToolWindow(modal)) modal.remove();
}

// Shared tool window; Escape leaves inner view first
function _build() {
  const win = buildToolWindow({
    id: PANEL_ID, titleId: 'project-panel-title', closeId: 'project-panel-close',
    title: 'Projects', icon: projectIcon('project', 14), gear: 'library#set-projects-card',
    contentClass: 'todos-modal-content project-modal-content',
    onClose: () => closeProjects(),
    body: `
      <div class="todos-layout project-layout">
        <nav class="todos-nav project-nav" aria-label="Projects">
          <label class="todos-search project-nav-search">${projectIcon('search', 12)}<input type="search" class="project-nav-q" placeholder="Search projects" aria-label="Search projects" autocomplete="off"></label>
          <div class="project-nav-items"></div>
        </nav>
        <section class="todos-main project-main" aria-live="polite"></section>
      </div>`,
  });
  const modal = win.modal;
  _escSync = win.escapeLayer(_innerView, _leaveInnerView);
  modal.querySelector('.project-nav').addEventListener('click', _onNavClick);
  // phone / narrow: pills that do not fit go under More (as in Tasks)
  fitTabRow(modal.querySelector('.project-nav'), { items: '.todos-nav-item', moreClass: 'todos-nav-item', label: 'More projects' });
  modal.querySelector('.project-nav-q').addEventListener('input', (e) => {
    P.q = e.target.value || '';
    e.target.closest('.project-nav-search')?.classList.toggle('has-q', !!P.q);
    _renderNav();
  });
  const main = modal.querySelector('.project-main');
  main.addEventListener('click', _onMainClick);
  main.addEventListener('keydown', (e) => {
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches?.('.project-row[tabindex]')) {
      e.preventDefault();
      e.target.click();
    }
  });
}

function _syncDataset() {
  const m = _panel();
  if (!m) return;
  if (P.view === 'project' && P.id) m.dataset.projectId = P.id; else delete m.dataset.projectId;
  m.dataset.tab = P.tab;
}

function _projectMatches(p, q) {
  return !q || String(p.name || '').toLowerCase().includes(q) || String(p.description || '').toLowerCase().includes(q);
}

function _renderNav() {
  const nav = $('.project-nav-items');
  if (!nav) return;
  const q = P.q.trim().toLowerCase();
  const shown = _projects.filter(p => _projectMatches(p, q) && (q || statusOf(p) !== 'done') && p.nav.topic !== 'loose');
  const item = (attrs, iconName, label, count, active, extra = '') => `<button type="button" class="todos-nav-item${active ? ' active' : ''}${extra}" ${attrs}>`
    + `${projectIcon(iconName, 13)}<span class="todos-nav-label">${_esc(label)}</span>`
    + (count != null ? `<span class="todos-nav-count">${count}</span>` : '') + '</button>';
  let html = '<div class="todos-nav-head"><span>Projects</span></div><div class="todos-nav-group">';
  if (!q) html += item('data-view="board" title="All projects as cards"', 'board', 'Board', null, P.view === 'board')
    + PAGE_VIEWS.map(([k, label, ic, hint]) => `<button type="button" class="todos-nav-item${P.view === k ? ' active' : ''}" data-view="${k}" title="${_esc(hint)}">${drawIcon(ic, { size: 13 })}<span class="todos-nav-label">${label}</span></button>`).join('');
  if (!_projects.length) html += '<div class="todos-nav-empty">No projects yet</div>';
  else if (!shown.length) html += '<div class="project-nav-nomatch"></div>';
  const row = (p) => {
    const n = (p.chat_ids || []).length;
    return item(`data-id="${_esc(p.id)}" title="${_esc(p.name)}${n ? ` · ${n} chat${n === 1 ? '' : 's'}` : ''}"`, p.nav.topic ? 'idea' : 'project', p.name, n || null,
      P.view === 'project' && P.id === p.id);
  };
  const groups = _navGroups(shown);
  if (!groups) for (const p of shown) html += row(p);
  else {
    const folded = _navFolded();
    html += '</div>';
    for (const g of groups) {
      const shut = !q && folded.has(g.key);
      html += `<button type="button" class="todos-nav-head project-nav-cat" data-cat="${_esc(g.key)}" aria-expanded="${!shut}" title="${shut ? 'Show' : 'Hide'} ${_esc(g.label)}"${g.depth ? ` style="--depth:${g.depth}"` : ''}>`
        + `${drawIcon(shut ? 'chevron-right' : 'chevron-down', { size: 11 })}<span>${_esc(g.label)}</span><span class="todos-nav-count">${g.total}</span></button>`
        + `<div class="todos-nav-group project-nav-cat-items${shut ? ' is-collapsed' : ''}">${g.rows.map(row).join('')}</div>`;
    }
    html += '<div class="todos-nav-group">';
  }
  if (P.view !== 'board') html += `<button type="button" class="todos-nav-item todos-nav-new project-nav-new" data-new="1">${projectIcon('plus', 13)}<span class="todos-nav-label">New project</span></button>`;
  html += '</div><div class="todos-nav-head"><span>Archive</span></div><div class="todos-nav-group">';
  const expiring = P.archived.filter(p => p.expiring).length;
  html += item('data-view="archived" title="Archived projects (Archive &amp; Trash)"', 'archive', 'Archived', P.archived.length, false, expiring ? ' project-nav-expiring' : '');
  html += '</div>';
  nav.innerHTML = html;
  const none = nav.querySelector('.project-nav-nomatch');
  if (none) {
    renderEmpty(none, { icon: 'search', text: 'No projects match.', compact: true, action: { label: 'Clear search', onClick: () => {
      P.q = '';
      const input = $('.project-nav-q');
      if (input) { input.value = ''; input.closest('.project-nav-search')?.classList.remove('has-q'); input.focus(); }
      _renderNav();
    } } });
  }
}

// Left list grouped (NAV): Pinned first, then the board's category groups (nested under their parent, none last);
// null = flat list (nothing pinned and one category: a lone head would only repeat "Projects")
const NAV_FOLDED_KEY = 'outis-project-nav-folded';
function _navFolded() { return new Set(Storage.getJSON(NAV_FOLDED_KEY, []) || []); }
function _navGroups(rows) {
  const pinnedRows = rows.filter(p => p.nav.pinned);
  const groups = groupRows(rows.filter(p => !p.nav.pinned), 'category', { defaultCategory: _settings.default_category });
  if (!pinnedRows.length && groups.length < 2) return null;
  const out = pinnedRows.length ? [{ key: 'pin', label: 'Pinned', rows: pinnedRows, total: pinnedRows.length, depth: 0 }] : [];
  return out.concat(groups.map(g => ({ ...g, key: `c:${g.key}` })));
}

async function _onNavClick(e) {
  const cat = e.target.closest('button[data-cat]');
  if (cat) {
    const folded = _navFolded();
    if (folded.has(cat.dataset.cat)) folded.delete(cat.dataset.cat); else folded.add(cat.dataset.cat);
    Storage.setJSON(NAV_FOLDED_KEY, [...folded]);
    _renderNav();
    return;
  }
  const b = e.target.closest('button');
  if (!b || !(b.dataset.new || b.dataset.view || b.dataset.id)) return;
  if (b.dataset.new) { openNewProjectDialog(); return; }
  if (b.dataset.view === 'archived') { _openArchived(); return; }
  if (b.dataset.view === 'board') { _setLanding('board'); _showBoard(); return; }
  if (_isPage(b.dataset.view)) { _showBoard(b.dataset.view); return; }
  if (!(await _flushEdits())) return;
  _clearMainEdit();
  P.editMain = false; P.editFile = null; P.keep = false;
  if (b.dataset.id) {
    _setLanding('list');
    P.view = 'project'; P.id = b.dataset.id;
    _renderNav();
    await _loadDetail();
    _noteView();
  }
}

async function _loadArchived() {
  try {
    const data = await _api('GET', '?status=archived');
    P.archived = Array.isArray(data.projects) ? data.projects : [];
  } catch (_) { P.archived = P.archived || []; }
  if (_panelOpen()) _renderNav();
}

let _detailSeq = 0;
async function _loadDetail({ render = true } = {}) {
  const main = $('.project-main');
  if (!main || !P.id) return;
  const seq = ++_detailSeq;
  if (!P.detail || P.detail.id !== P.id) {
    renderLoading(main);
    P.folder = ''; P.fileQ = '';
  }
  try {
    const d = await _api('GET', `/${encodeURIComponent(P.id)}`);
    if (seq !== _detailSeq) return;
    P.detail = d;
  } catch (e) {
    if (seq !== _detailSeq) return;
    if (e.status === 404) {
      P.id = null; P.detail = null;
      renderEmpty(main, { icon: 'search', text: 'That project is gone (in the Trash, or deleted).' });
      return;
    }
    if (render) renderError(main, { text: "Couldn't load the project.", error: e, onRetry: () => _loadDetail() });
    return;
  }
  if (render && !P.editFile) _renderMain();
  else _syncDataset();
}

function _writable() { return !!P.detail && P.detail.status === 'active'; }

function _statusLine(p) {
  if (p.status === 'archived') {
    const parts = [`Archived ${_day(p.archived_at)}`];
    parts.push(p.delete_on ? `to the Trash on ${_day(p.delete_on)}` : 'kept until you delete it');
    return parts.join(' · ');
  }
  return `Active ${_ago(p.last_activity) || _day(p.last_activity)}`;
}

/** What a Log entry's actions need (logBits.js): its chat, the projects it can move to. */
const _logCtx = () => ({ openChat: (sid) => _openChat({ id: sid }), projects: () => _projects.filter(x => !x.nav.topic).map(x => ({ id: x.id, name: x.name, hint: x.category || '' })) });

function _renderMain() {
  _syncDataset();
  _escSync?.();  // Escape leaves inner view first
  const main = $('.project-main');
  if (!main) return;
  if (P.view === 'board') {
    delete main.dataset.drawn;
    renderBoard(main, { shown: () => P.view === 'board', open: _openFromBoard, newProject: () => openNewProjectDialog(),
      onRetry: () => openProjects({ view: 'board' }), onMoved: () => loadProjects() });
    return;
  }
  if (_isPage(P.view)) {
    delete main.dataset.drawn;
    renderPage(main, P.view, { shown: () => P.view, open: _openFromBoard, changed: () => loadProjects(), ..._logCtx() });
    return;
  }
  const p = P.detail;
  if (!p || p.id !== P.id) {
    if (!_projects.length && _loadError && !_loaded) {
      renderError(main, { text: "Couldn't load projects.", error: _loadError, onRetry: () => openProjects() });
    } else if (!_projects.length) {
      renderEmpty(main, { icon: 'documents', text: 'No projects yet. A project holds files, workspace notes and its wiki folder (page, Log, notes); chats are optional.',
        action: { label: 'New project', onClick: openNewProjectDialog } });
    } else {
      renderEmpty(main, { icon: 'documents', text: 'Pick a project on the left.' });
    }
    return;
  }
  const ro = !_writable();
  const files = (p.files || []).length;
  const chats = (p.chats || []).filter(c => !c.trashed).length;
  const review = REVIEW_KINDS.has(p.kind);
  if (P.tab === 'review' && !review || P.tab === 'story' && review) P.tab = 'overview';
  if (P.tab === 'video' && !p.videos) P.tab = 'overview';
  if (P.tab === 'storyboard' && !p.storyboards) P.tab = 'overview';
  const steps = _sectionOn('steps') || !!P.leadActive;
  if (!steps && (P.tab === 'plan' || P.tab === 'tasks')) P.tab = 'overview';
  const on = (key) => P.tab === key && !P.keep;
  const tab = (key, label, n) => `<button type="button" class="lib-tab${on(key) ? ' active' : ''}" data-tab="${key}" role="tab" aria-selected="${on(key)}">${label}${n ? `<span class="memory-count project-tab-count">${n}</span>` : ''}</button>`;
  const tabFocus = !!document.activeElement?.closest?.('.project-tabs');
  main.innerHTML = `
    <div class="todos-toolbar project-head">
      <h5 class="todos-view-title project-title"></h5>
      ${ro ? '' : `<button type="button" class="btn btn-primary btn-sm project-new-chat" data-act="new-chat" title="Start a chat in this project">${projectIcon('plus', 12)}<span>New chat</span></button>`}
      <button type="button" class="todo-icon-btn" data-act="menu" title="More actions" aria-label="More actions">${projectIcon('more', 13)}</button>
    </div>
    <div class="project-status${p.expiring ? ' project-status-warn' : ''}"></div>
    ${ro ? `<div class="project-banner">${projectIcon('archive', 13)}<span>Archived: read-only. Restore it to work in it again.</span><button type="button" class="memory-toolbar-btn" data-act="restore">${projectIcon('restore', 12)}<span>Restore</span></button></div>` : ''}
    <div class="lib-tabs project-tabs" role="tablist" aria-label="Project">${tab('overview', 'Overview')}${steps ? tab('plan', 'Plan') : ''}${review ? tab('review', 'Review') : ''}${tab('timeline', 'Timeline')}${review ? '' : tab('story', 'Story')}${p.videos ? tab('video', 'Video', p.videos) : ''}${p.storyboards ? tab('storyboard', 'Storyboard', p.storyboards) : ''}${steps ? tab('tasks', 'Tasks') : ''}${tab('files', 'Files', files)}${tab('chats', 'Chats', chats)}</div>
    <div class="project-tab-body"></div>`;
  main.querySelector('.project-title').textContent = p.name;
  main.querySelector('.project-status').textContent = _statusLine(p);
  main.dataset.drawn = `${p.id}|${P.tab}|${ro}|${!!P.keep}|${(p.sections || []).join()}`;
  enhanceTabStrip(main.querySelector('.project-tabs'), { label: 'Project' });
  if (tabFocus) main.querySelector('.project-tabs .lib-tab.active')?.focus({ preventScroll: true });
  const body = main.querySelector('.project-tab-body');
  if (P.keep) _renderKeep(body);
  else if (P.tab === 'files') _renderFiles(body);
  else if (P.tab === 'chats') _renderChats(body);
  else if (P.tab === 'plan') _renderPlanTab(body);
  else if (P.tab === 'review') _renderReviewTab(body);
  else if (P.tab === 'timeline') _renderTimelineTab(body);
  else if (P.tab === 'story') {
    body.innerHTML = '<div class="project-story-tab"></div>';
    mountStory(body.firstElementChild, { pid: P.id, writable: !ro, ..._logCtx() });
  }
  else if (P.tab === 'video') _renderVideoTab(body);
  else if (P.tab === 'storyboard') _renderStoryboardTab(body);
  else if (P.tab === 'tasks') _renderTasksTab(body);
  else _renderOverview(body);
}

function _renderTimelineTab(body) {
  const pid = P.id;
  body.innerHTML = '<div class="project-timeline-tab"></div>';
  const host = body.firstElementChild;
  renderLoading(host, 'Loading the Timeline…');
  import('../ui/widgets/timeline.js')
    .then(m => { if (host.isConnected && P.id === pid) m.mountTimeline(host, { type: 'project', id: pid }); })
    .catch((error) => { if (host.isConnected) renderError(host, { text: "Couldn't load the Timeline.", error, onRetry: () => _renderTimelineTab(body) }); });
}

function _renderVideoTab(body) {
  const pid = P.id;
  body.innerHTML = '<div class="project-video-tab"></div>';
  const host = body.firstElementChild;
  renderLoading(host, 'Loading the video timeline…');
  import('../video/index.js')
    .then(m => { if (host.isConnected && P.id === pid) m.mountTimeline(host, { project: pid }); })
    .catch((error) => { if (host.isConnected) renderError(host, { text: "Couldn't load the video timeline.", error, onRetry: () => _renderVideoTab(body) }); });
}

function _renderStoryboardTab(body) {
  const pid = P.id;
  body.innerHTML = '<div class="project-storyboard-tab"></div>';
  const host = body.firstElementChild;
  renderLoading(host, 'Loading the storyboard…');
  import('../storyboard/index.js')
    .then(m => { if (host.isConnected && P.id === pid) m.mountBoard(host, { project: pid }); })
    .catch((error) => { if (host.isConnected) renderError(host, { text: "Couldn't load the storyboard.", error, onRetry: () => _renderStoryboardTab(body) }); });
}

async function _newStoryboard(p) {
  try {
    await apiJson(`/api/storyboard/new?project=${encodeURIComponent(p.id)}`, { method: 'POST', body: { title: `${p.name} storyboard` } });
  } catch (e) { _err(e, 'The storyboard was not made'); return; }
  await openProject(p.id, 'storyboard');
  if (P.id === p.id && P.tab !== 'storyboard') { await _loadDetail({ render: false }); await _setTab('storyboard'); }
}

async function _newVideo(p) {
  try {
    await apiJson(`/api/video/new?project=${encodeURIComponent(p.id)}`, { method: 'POST', body: { title: `${p.name} video` } });
  } catch (e) { _err(e, 'The video was not made'); return; }
  await openProject(p.id, 'video');
  if (P.id === p.id && P.tab !== 'video') { await _loadDetail({ render: false }); await _setTab('video'); }
}

function _renderTasksTab(body) {
  const pid = P.id;
  body.innerHTML = '<div class="project-tasks-tab"></div>';
  const host = body.firstElementChild;
  renderLoading(host, 'Loading the tasks…');
  import('../tasks/projectTasks.js')
    .then(m => { if (host.isConnected && P.id === pid) m.mountProjectTasks(host, { id: pid, name: P.detail?.name || '' }); })
    .catch((error) => { if (host.isConnected) renderError(host, { text: "Couldn't load the tasks.", error, onRetry: () => _renderTasksTab(body) }); });
}

function _renderReviewTab(body) {
  body.innerHTML = '<div class="project-review-tab"><div class="lead-pane"></div></div>';
  renderLead(body, { ..._leadCtx(), mode: 'review' });
}

function _renderOverview(body) {
  const code = _sectionOn('code');
  const codeHtml = `
      <details class="project-code-fold"${P.codeFold ? ' open' : ''}${code ? '' : ' hidden'}>
        <summary class="project-code-fold-head"><span class="project-field-label">Code</span><span class="project-muted project-code-fold-sub">Repository, where it lives, Claude Code, agent's work</span></summary>
        <div class="project-code-slot"></div>
      </details>`;
  body.innerHTML = `
    <div class="project-overview">
      <div class="project-summary-slot"></div>
      <div class="project-spot-slot"></div>
      <div class="project-pulls-slot"></div>
      ${code ? codeHtml : ''}
      <div class="lead-pane"></div>
      <details class="project-page-fold project-home-fold">
        <summary class="project-page-fold-head"><span class="project-field-label">Project page</span><span class="project-muted">Goals, Log, Rules</span></summary>
        <div class="project-page-slot"></div>
      </details>
      <div class="project-sections-slot"></div>
      ${code ? '' : codeHtml}
      <details class="project-page-fold project-links-fold"${P.linksFold ? ' open' : ''}>
        <summary class="project-page-fold-head"><span class="project-field-label">Tags and links</span><span class="project-muted project-links-sub">${_esc(_linksSub())}</span></summary>
        <div class="project-links-slot"></div>
      </details>
      <div class="project-review-slot"></div>
      <div class="lead-handoff-slot"></div>
    </div>`;
  _drawSummary(body.querySelector('.project-summary-slot'));
  _drawSpot(body.querySelector('.project-spot-slot'));
  _drawPulls(body.querySelector('.project-pulls-slot'));
  const codeFold = body.querySelector('.project-code-fold');
  codeFold.addEventListener('toggle', () => { P.codeFold = codeFold.open; });
  renderCode(body.querySelector('.project-code-slot'), { pid: P.id, writable: _writable() });
  renderSections(body.querySelector('.project-sections-slot'), { pid: P.id, writable: _writable(),
    onOn: (on) => { if (P.detail) P.detail.sections = on; codeFold.hidden = !on.includes('code'); _renderMain(); } });
  const linksFold = body.querySelector('.project-links-fold');
  const drawLinks = linksFold._draw = () => renderLinks(body.querySelector('.project-links-slot'), { pid: P.id, tags: P.detail?.nav?.tags || [],
    projects: _projects.filter(p => p.id !== P.id).map(p => ({ id: p.id, name: p.name })), writable: _writable(),
    open: (pid) => openProject(pid), onChange: (patch) => { if (patch?.tags && P.detail) P.detail.nav = { ...(P.detail.nav || {}), tags: patch.tags }; _syncLinksSub(body); loadProjects(); },
    onLinks: (links) => { if (P.detail) P.detail.nav = { ...(P.detail.nav || {}), links: links.filter(l => l.kind === 'project') }; _syncLinksSub(body); } });
  linksFold.addEventListener('toggle', () => { P.linksFold = linksFold.open; if (linksFold.open) drawLinks(); });
  if (linksFold.open) drawLinks();
  mountWeeklyReview(body.querySelector('.project-review-slot'), { pid: P.id, writable: _writable(), openChat: (sid) => _openChat({ id: sid }) });
  const fold = body.querySelector('.project-home-fold');
  fold._auto = _foldOpen();
  fold.open = fold._auto;
  fold.addEventListener('toggle', () => { if (fold.open !== fold._auto) P.pageFold = fold.open; fold._auto = fold.open; });
  const slot = body.querySelector('.project-page-slot');
  slot.dataset.key = JSON.stringify([P.detail?.state || null, !_writable()]);
  _renderMainDoc(slot);
  renderLead(body, { ..._leadCtx(), mode: 'overview' });
}

function _syncLinksSub(body) { const el = body.querySelector('.project-links-sub'); if (el) el.textContent = _linksSub(); }
function _linksSub() {
  const n = P.detail?.nav;
  const tags = n?.tags || [];
  const links = (n?.links || []).length;
  const bits = [tags.length ? tags.map(t => `#${t}`).join(' ') : '', links ? `${links} linked project${links === 1 ? '' : 's'}` : ''].filter(Boolean);
  return bits.join(' · ') || 'Tags, linked projects and entities';
}

function _sectionOn(key) { return P.detail.sections.includes(key); }

function _drawSpot(slot) {
  if (!slot || !P.detail) return;
  renderSpotBar(slot, { pid: P.id, detail: P.detail, writable: _writable(), onChange: async () => { await loadProjects(); await _loadDetail(); } });
}
function _drawPulls(slot) {
  if (slot) renderPullProposals(slot, { pid: P.id, writable: _writable(), onChange: () => _loadDetail() });
}

function _drawSummary(slot) {
  if (!slot || !P.detail) return;
  renderSummaryBlock(slot, { pid: P.id, project: P.detail, writable: _writable(), onChange: () => refreshOpenProject() });
}

function _renderPlanTab(body) {
  body.innerHTML = `<div class="project-plan-tab"><div class="lead-pane"></div>
    <section class="project-doc-section project-open-items" aria-label="Open items"><h6>Open items</h6><p class="project-muted">Tasks and questions written in this project's wiki pages.</p><div class="project-open-items-host"></div></section></div>`;
  renderLead(body, { ..._leadCtx(), mode: 'plan' });
  import('../vault/openItems.js').then((m) => m.renderOpenItems(body.querySelector('.project-open-items-host'), { project: P.id, compact: true }))
    .catch(() => { /* view stays empty */ });
}

let _planEdit = null;
async function _editPlan(path) {
  if (!path) return;
  if (!isPlanPath(path)) { window.libraryModule?.openPage?.(path); return; }
  if (P.tab !== 'plan') await _setTab('plan');
  const tab = $('.project-plan-tab');
  if (!tab) return;
  _flushPlanEdit();
  const slot = document.createElement('section');
  slot.className = 'project-plan-note';
  slot.setAttribute('aria-label', 'Plan text');
  const form = planTextEditor({ path, onClose: _closePlanEdit });
  slot.appendChild(form);
  tab.prepend(slot);
  _planEdit = { slot, form };
  slot.scrollIntoView?.({ block: 'nearest' });
  _escSync?.();
}

function _closePlanEdit() {
  _planEdit?.slot?.remove();
  _planEdit = null;
  _escSync?.();
  refreshLead();
}

function _planEditOpen() { return !!_planEdit?.slot?.isConnected; }

/** Leaving the tab / window: edits are saved (kept as a draft when that fails). */
function _flushPlanEdit() {
  const open = _planEdit;
  _planEdit = null;
  if (!open) return;
  open.form.flush();
  open.slot.remove();
}

function _foldOpen() { return !!(P.editMain || (P.pageFold ?? !P.leadActive)); }

function _syncFold() {
  const fold = $('.project-home-fold');
  if (!fold) return;
  const want = _foldOpen();
  fold._auto = want;
  if (fold.open !== want) fold.open = want;
}

function _leadCtx() {
  return {
    pid: P.id, writable: _writable(), goals: P.detail?.state?.goals || '', icon: projectIcon, toast: uiModule.showToast, err: _err,
    openChat: async (sid) => {
      try { await sessionModule.selectSession(sid); _leaveForChat(); } catch (e) { _err(e, 'Not opened'); }
    },
    onRun: (active) => { P.leadActive = !!active; _syncFold(); },
    onPlan: (sum) => { P.planSummary = sum ? { ...sum, pid: P.id } : null; _drawPagePlan(); },
    openNote: (path) => _editPlan(path),
    openProject: (pid) => openProject(pid),
    board: () => openProjects({ view: 'board' }),
    archive: _archive,
    openTab: async (tab) => { if (P.tab !== tab) await _setTab(tab); },
    openPlanTab: async (n, opts = {}) => {
      await _setTab('plan');
      if (n) focusLeadStep(n, opts);
    },
    focusStep: (n) => {
      const li = $(`.lead-step[data-step="${CSS.escape(String(n))}"]`);
      if (!li) return;
      li.scrollIntoView({ block: 'center', behavior: 'smooth' });
      li.classList.add('lead-step-focus');
      setTimeout(() => li.classList.remove('lead-step-focus'), 2400);
    },
  };
}


function _renderMainDoc(body) {
  const p = P.detail;
  const m = p.state || { goals: '', log: '', hash: '' };
  const ro = !_writable();
  if (P.editMain && !ro) {
    body.innerHTML = `
      <div class="project-main-edit">
        <label class="project-field-label" for="project-goals-input">Goals</label>
        <textarea id="project-goals-input" class="styled-prompt-input project-textarea" rows="5" placeholder="What this project is for and what done looks like"></textarea>
        <div class="project-edit-error" role="alert" hidden></div>
        <div class="project-actions">
          <button type="button" class="memory-toolbar-btn" data-act="main-cancel">Cancel</button>
          <button type="button" class="memory-toolbar-btn project-primary" data-act="main-save">Save</button>
        </div>
      </div>`;
    const goalsTa = body.querySelector('#project-goals-input');
    goalsTa.value = P._draftGoals ?? m.goals ?? '';
    goalsTa.addEventListener('input', () => { P._draftGoals = goalsTa.value; });
    setTimeout(() => body.querySelector('#project-goals-input')?.focus({ preventScroll: true }), 30);
    return;
  }
  const section = (title, text, empty) => `<section class="project-doc-section"><h6>${title}</h6>`
    + (String(text || '').trim() ? `<div class="project-md">${mdToHtml(wikiLinksToLabels(text))}</div>` : `<p class="project-muted">${empty}</p>`)
    + '</section>';
  body.innerHTML = `
    <div class="project-doc">
      <div class="project-doc-bar">
        <span class="project-muted project-doc-meta"></span>
        <span class="project-doc-actions">
          ${ro ? '' : `<button type="button" class="memory-toolbar-btn" data-act="recap" title="Add what the project's latest chat did to its Log">${projectIcon('recap', 11)}<span>Update now</span></button>`}
          ${m.path ? `<button type="button" class="memory-toolbar-btn" data-act="open-page" title="Open the project page in the wiki (rules, notes, history)">${projectIcon('wiki', 12)}<span>Open page</span></button>` : ''}
          ${ro ? '' : `<button type="button" class="memory-toolbar-btn" data-act="main-edit">${projectIcon('edit', 12)}<span>Edit</span></button>`}
        </span>
      </div>
      <div class="project-muted project-page-plan" hidden></div>
      ${section('Goals', m.goals, ro ? 'No goals written.' : 'No goals yet. Edit to write them, or let a recap fill them from the first chat.')}
      ${logSectionHtml(m, { writable: !ro, md: t => mdToHtml(wikiLinksToLabels(t)), showImages: P.logImages === P.id })}
      ${section('Rules', m.rules, 'No rules. Rules here apply to this project\'s chats only; write them on the page (Open page).')}
      ${m.preferences ? section('Preferences', m.preferences, '') : ''}
    </div>`;
  renderMermaid(body);
  _drawPagePlan();
  body.querySelector('.project-doc-meta').textContent = [m.path, m.updated ? `saved ${_ago(m.updated)}` : ''].filter(Boolean).join(' · ');
  wireLog(body, { pid: P.id, state: m, onAdded: () => _loadDetail(),
    onLoadImages: () => { P.logImages = P.id; _renderMainDoc(body); } });
}

// The project page shows the live plan line (never copied into Goals / the Log)
function _drawPagePlan() {
  const el = $('.project-page-plan');
  if (!el) return;
  const p = P.planSummary?.pid === P.id ? P.planSummary : null;
  el.hidden = !p;
  if (!p) { el.innerHTML = ''; return; }
  el.innerHTML = `<span>Plan${p.where && p.where !== 'lead' ? ` (${_esc(p.where)})` : ''}: ${_esc(p.title)} · ${p.done}/${p.total} done</span>`
    + ` <button type="button" class="project-strip-link" data-act="plan-tab">${projectIcon('open', 11)}<span>Plan tab</span></button>`;
}

async function _saveMain() {
  const m = P.detail?.state || {};
  const goals = $('#project-goals-input')?.value ?? P._draftGoals ?? m.goals ?? '';
  const errBox = $('.project-edit-error');
  const btn = $('[data-act="main-save"]');
  _busyBtn(btn, 'Saving…');
  try {
    const base = P._editBaseHash ?? P.detail.state?.hash ?? '';
    const st = await _api('PUT', `/${encodeURIComponent(P.id)}/state`, { goals, base_hash: base });
    P.detail.state = st;
    P.editMain = false;
    _clearMainEdit();
    uiModule.showToast('Project page saved');
    _renderMain();
    return true;
  } catch (e) {
    _busyBtn(btn, null);
    if (e.status === 409 && errBox) {
      P._draftGoals = goals;
      _conflictNote(errBox, 'It changed since you opened it (a recap, the agent or another device). Your text is still here.');
      return false;
    }
    _err(e, 'Not saved');
    return false;
  }
}

function _conflictNote(errBox, text) {
  errBox.hidden = false;
  errBox.innerHTML = `<span>${_esc(text)}</span> `
    + '<button type="button" class="memory-toolbar-btn" data-act="main-reload">Show the new version</button> '
    + '<button type="button" class="memory-toolbar-btn" data-act="main-overwrite">Save mine anyway</button>';
}

async function _checkEditBase() {
  if (!P.editMain || !P.id) return;
  const pid = P.id;
  let st;
  try { st = await _api('GET', `/${encodeURIComponent(pid)}/state`); } catch (_) { return; }
  const base = P._editBaseHash ?? P.detail?.state?.hash ?? '';
  const errBox = $('.project-edit-error');
  if (P.id !== pid || !P.editMain || !errBox || !st.hash || st.hash === base || !errBox.hidden) return;
  _conflictNote(errBox, 'Changed elsewhere while you edit (a recap, the agent or another device). Save asks first; your text stays.');
}

async function _overwriteMain() {
  try {
    const fresh = await _api('GET', `/${encodeURIComponent(P.id)}/state`);
    P.detail.state = fresh;
    P._editBaseHash = fresh.hash || '';
    await _saveMain();
  } catch (e) { _err(e, 'Not saved'); }
}

async function _recapNow() {
  const btn = $('[data-act="recap"]');
  if (btn) { btn.disabled = true; btn.querySelector('span').textContent = 'Updating…'; }
  try {
    const out = await _api('POST', `/${encodeURIComponent(P.id)}/recap`, {});
    if (out.state) P.detail.state = out.state;
    const n = Number(out.added || 0);
    uiModule.showToast(n ? `Added ${n} entr${n === 1 ? 'y' : 'ies'} to the Log` : 'Nothing new to add');
  } catch (e) {
    _err(e, 'Not updated');
  }
  _renderMain();
}

function _openProjectPage() {
  const st = P.detail?.state;
  if (st?.path) window.libraryModule?.openPage?.(st.path, st.page, {});
}


function _renderFiles(body) {
  if (P.editFile) { _renderFileEditor(body); return; }
  const keep = { path: P.folder || '', q: _fb && _fb.projectId === P.id ? _fb.S.q : '' };
  _fb?.destroy();
  body.innerHTML = `<p class="project-muted project-files-hint">${_writable() ? 'Chats of this project see these (and the workspace notes, PROJECT.md) as /workspace. Drop files here to add them.' : 'Read-only while archived.'}</p>`
    + browserHtml({ newFile: _writable() });
  const pid = P.id;
  _fb = createFileBrowser(body, {
    projectId: pid,
    isOpen: () => _panelOpen() && P.id === pid && P.tab === 'files' && !P.editFile && !P.keep,
    escSync: () => _escSync?.(),
    badge: (e) => (e.path === 'PROJECT.md' ? ' <span class="project-badge">workspace notes</span>' : ''),
    extraMenu: (items, one, { readOnly }) => (one && one.kind !== 'folder' ? _fileExtras(one, readOnly) : []),
    previewActions: (p, { readOnly }) => (!readOnly && p.kind === 'text'
      ? `<button type="button" class="memory-toolbar-btn project-primary" data-act="file-edit">${projectIcon('edit', 11)}<span>Edit</span></button>` : ''),
    onAction: (act) => {
      if (act !== 'file-edit') return false;
      const p = _fb?.S.preview;
      if (p) _editText(p);
      return true;
    },
    onOpen: (e, { readOnly, row }) => {
      if (readOnly || e.kind !== 'text') return false;
      _editText(e, { row });
      return true;
    },
    onView: () => { if (_fb && P.id === pid) { P.folder = _fb.S.path || ''; _noteView(); } },
    onChanged: () => { loadProjects(); _loadDetail({ render: false }).then(_syncFileCount); },
  });
  _fb.projectId = pid;
  _fb.S.path = keep.path; _fb.S.q = keep.q;
  if (keep.q) { const q = body.querySelector('.ws-find-q'); if (q) q.value = keep.q; }
  _fb.load();
}

let _fb = null;

function _syncFileCount() {
  const n = $('.lib-tab[data-tab="files"] .project-tab-count');
  if (n && P.detail) n.textContent = String((P.detail.files || []).length);
}

/** Project actions on one file in the Files browser menu. */
function _fileExtras(e, readOnly) {
  const items = [];
  if (!readOnly && e.kind === 'text') items.push({ label: 'Edit text', icon: projectIcon('edit'), action: () => _editText(e) });
  if (!readOnly && e.kind === 'image') items.push({ label: 'Edit in image editor', icon: projectIcon('image'), action: () => _editImage(e) });
  items.push({ label: 'Save to wiki', icon: projectIcon('wiki'), group: 'outis', action: () => _toWiki(e) });
  return items;
}

function _file(path) { return (P.detail?.files || []).find(f => f.path === path) || null; }

registerContextMenu(`#${PANEL_ID} .project-chat`, (row) => _chatMenu(row.dataset.sid));

function _download(f) {
  const a = document.createElement('a');
  a.href = _fileUrl(P.id, f.path, true);
  a.download = f.name;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

async function _editText(f, { readOnly = false, row = null } = {}) {
  if (f.size > TEXT_EDIT_MAX) { uiModule.showToast('Too large to open here; it downloads instead'); _download(f); return; }
  row?.setAttribute('aria-busy', 'true');
  try {
    const res = await throwIfNotOk(await fetch(_fileUrl(P.id, f.path, true), { credentials: 'same-origin' }), 'Not opened');
    const content = await res.text();
    P.editFile = { path: f.path, content, original: content, readOnly, preview: readOnly && /\.(md|markdown)$/i.test(f.path) };
    P.tab = 'files';
    _renderMain();
    _noteView();
  } catch (e) { row?.removeAttribute('aria-busy'); _err(e, 'Not opened'); }
}

function _renderFileEditor(body) {
  const ef = P.editFile;
  const isMd = /\.(md|markdown)$/i.test(ef.path);
  body.innerHTML = `
    <div class="project-file-editor">
      <div class="project-doc-bar">
        <button type="button" class="memory-toolbar-btn" data-act="file-close">${projectIcon('back', 12)}<span>Files</span></button>
        <span class="project-file-path"></span>
        ${isMd ? `<button type="button" class="memory-toolbar-btn" data-act="file-preview" aria-pressed="${!!ef.preview}">${ef.preview ? 'Edit' : 'Preview'}</button>` : ''}
        ${ef.readOnly ? '' : '<button type="button" class="memory-toolbar-btn project-primary" data-act="file-save">Save</button>'}
      </div>
      ${ef.preview ? `<div class="project-md project-file-preview">${mdToHtml(ef.content)}</div>`
        : `<textarea class="styled-prompt-input project-textarea project-code" spellcheck="false" aria-label="Contents of ${_esc(ef.path)}"${ef.readOnly ? ' readonly' : ''}></textarea>`}
    </div>`;
  body.querySelector('.project-file-path').textContent = ef.path;
  if (ef.preview) renderMermaid(body);
  const ta = body.querySelector('.project-code');
  if (ta) {
    ta.value = ef.content;
    ta.addEventListener('input', () => { ef.content = ta.value; });
    ta.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); _saveText(); }
    });
  }
}

async function _saveText() {
  const ef = P.editFile;
  if (!ef || ef.readOnly) return false;
  const sent = ef.content;
  const btn = $('[data-act="file-save"]');
  _busyBtn(btn, 'Saving…');
  try {
    await _api('PUT', `/${encodeURIComponent(P.id)}/files/${_enc(ef.path)}`, { content: sent });
    ef.original = sent;
    _busyBtn(btn, null, 'Saved');
    uiModule.showToast(`Saved ${ef.path}`);
    _fb?.markFresh([ef.path]);
    _loadDetail({ render: false });
    return true;
  } catch (e) { _busyBtn(btn, null); _err(e, 'Not saved'); return false; }
}

/** Busy label on a button while its request runs; `done` = short confirmation label after. */
function _busyBtn(btn, busy, done = '') {
  if (!btn) return;
  const label = btn.querySelector('span') || btn;
  if (busy) {
    if (btn.dataset.label == null) btn.dataset.label = label.textContent;
    btn.disabled = true; btn.setAttribute('aria-busy', 'true'); label.textContent = busy;
    return;
  }
  btn.disabled = false; btn.removeAttribute('aria-busy');
  const back = btn.dataset.label ?? label.textContent;
  delete btn.dataset.label;
  label.textContent = done || back;
  if (done) setTimeout(() => { if (label.textContent === done) label.textContent = back; }, 1500);
}

async function _closeFileEditor() {
  if (!(await _flushEdits())) return;
  P.editFile = null;
  _renderMain();
  _noteView();
}

// Inner views Escape leaves first
function _innerView() {
  return P.view === 'project' && !!(P.keep || P.editMain || P.editFile || _filesInner() || _planEditOpen());
}

// Files tab browser: preview, multi-selection, find (Escape leaves them first)
function _filesInner() { return P.tab === 'files' && !P.editFile && !P.keep && !!_fb?.hasInner(); }

async function _leaveInnerView() {
  if (_filesInner()) { _fb.leaveInner(); _escSync?.(); return; }
  if (_planEditOpen()) { _planEdit.form.requestClose(); return; }
  if (P.keep) P.keep = false;
  else if (P.editFile) { await _closeFileEditor(); _escSync?.(); return; }
  else if (P.editMain) {
    if (!(await _flushEdits())) { _escSync?.(); return; }
    P.editMain = false; _clearMainEdit();
  }
  _renderMain();
}

function _mainDirty() {
  if (!P.editMain || !P.detail) return false;
  const m = P.detail.state || {};
  const goals = $('#project-goals-input')?.value ?? P._draftGoals;
  return goals !== undefined && goals !== (m.goals ?? '');
}

/** Save pending edits before leaving; false = save failed, stay. */
async function _flushEdits() {
  _flushPlanEdit();
  const ef = P.editFile;
  const fileDirty = () => !!ef && P.editFile === ef && !ef.readOnly && ef.content !== ef.original;
  for (let i = 0; i < 5 && fileDirty(); i++) if (!(await _saveText())) return false;
  if (fileDirty()) return false;
  if (_mainDirty() && !(await _saveMain())) return false;
  return true;
}

function _clearMainEdit() {
  P._draftGoals = undefined; P._editBaseHash = undefined;
}

async function _editImage(f) {
  const pid = P.id;
  try {
    const [galleryMod, panels] = await Promise.all([import('../ui/boot/lazyModules.js').then(L => L.loaded('gallery')), import('../ui/window/panels.js?v=20261027b9')]);
    const editorMod = await panels.loadPanel('editor');
    galleryMod.openStudio({ tab: 'editor', render: false });
    const editorContainer = document.getElementById('gallery-editor-container');
    if (editorContainer) editorContainer.style.display = 'flex';
    const ext = (f.name.split('.').pop() || '').toLowerCase();
    const keep = ['png', 'jpg', 'jpeg', 'webp'].includes(ext);
    const target = keep ? f.path : f.path.replace(/\.[^./]+$/, '') + '.png';
    editorMod.openEditorForFile(_fileUrl(pid, f.path), f.name, {
      url: _fileUrl(pid, target),
      label: keep ? `Saved to the project: ${f.path}` : `Saved to the project as ${target}`,
      ext: keep ? ext : 'png',
      projectId: pid,
      path: target,
    });
  } catch (e) { _err(e, 'The image editor did not open'); }
}

async function _toWiki(f) {
  try {
    const out = await _api('POST', `/${encodeURIComponent(P.id)}/files/to-wiki`, { path: f.path });
    const page = out.page?.path || '';
    uiModule.showToast(page ? `Saved to wiki: ${page}` : 'Saved to wiki');
  } catch (e) { _err(e, 'Not filed'); }
}


function _renderChats(body) {
  const ro = !_writable();
  const chats = (P.detail.chats || []).filter(c => !c.trashed)
    .sort((a, b) => (b.last_message_at || '').localeCompare(a.last_message_at || ''));
  body.innerHTML = `
    <div class="project-files-bar">
      ${ro ? '' : `<button type="button" class="memory-toolbar-btn" data-act="add-chat">${projectIcon('chat', 12)}<span>Add a chat…</span></button>`}
      <span class="project-muted">${ro ? 'Its chats are archived with it.' : 'Every chat here shares the files, the workspace notes and the project page.'}</span>
    </div>
    <div class="memory-list project-chat-list" role="list"></div>`;
  const list = body.querySelector('.project-chat-list');
  _memberSig = _memberState();
  if (!chats.length) {
    renderEmpty(list, { icon: 'chats', text: 'No chats in this project yet.',
      action: ro ? null : { label: 'New chat', onClick: () => { newChatInProject(P.id); _leaveForChat(); } } });
    return;
  }
  const role = _chatRoles(P.id);
  const cur = _currentSid();
  list.innerHTML = chats.map(c => `
    <div class="memory-item project-row project-chat" role="listitem" tabindex="0" data-sid="${_esc(c.id)}"${c.id === cur ? ' aria-current="true"' : ''}>
      <span class="project-row-icon">${projectIcon('chat', 13)}</span>
      <span class="project-row-main">
        <span class="memory-item-title">${_esc(c.name)}${role(c.id)}${c.archived ? ' <span class="project-badge">archived</span>' : ''}<span class="project-badge project-chat-open">open</span></span>
        <span class="memory-item-meta project-muted">${c.message_count} message${c.message_count === 1 ? '' : 's'}${c.last_message_at ? ' · ' + _esc(_ago(c.last_message_at)) : ''}</span>
      </span>
      ${ro ? '' : `<button type="button" class="todo-icon-btn" data-act="chat-leave" title="Take this chat out of the project" aria-label="Take ${_esc(c.name)} out of the project">${projectIcon('leave', 13)}</button>`}
    </div>`).join('');
}

function _chatRoles(pid) {
  const lead = _projects.find(p => p.id === pid)?.lead;
  if (!lead) return () => '';
  const ws = new Map((lead.workers || []).map(w => [w.session_id, w]));
  const leads = new Map(_leadsOf(lead).map(l => [l.session_id, l]));
  return (sid) => {
    const l = leads.get(sid);
    if (l) {
      return ` <span class="project-badge project-role-badge${l.status === 'active' ? ' project-role-live' : ''}">${l.status === 'active' ? 'Lead' : `Lead · ${_esc(RUN_BADGE[l.status] || l.status)}`}</span>`;
    }
    const w = ws.get(sid);
    return w ? ` <span class="project-badge project-role-badge"><span class="project-worker-dot" data-state="${_esc(w.status)}" aria-hidden="true"></span>${_esc(w.label)} · ${_esc(workerWord(w.status))}</span>` : '';
  };
}

function _chatMenu(sid) {
  const c = (P.detail?.chats || []).find(x => x.id === sid);
  if (!c) return [];
  const items = [{ label: 'Open chat', icon: projectIcon('open'), action: () => _openChat(c) }];
  if (_writable()) {
    items.push({ separator: true });
    items.push({ label: 'Leave project', icon: projectIcon('leave'), action: () => leaveProject(c.id) });
    const chat = c.archived ? [] : sessionModule.chatMenuItems(c.id);
    if (chat.length) items.push({ separator: true }, ...chat);
  }
  return items;
}

let _memberSig = '';
window.addEventListener('outis:chats-drawn', () => {
  if (!_panelOpen() || P.view !== 'project' || P.tab !== 'chats' || !P.detail) return;
  if (_memberSig !== _memberState()) _refreshOpen();
});
function _memberState() {
  const ids = new Set((P.detail.chats || []).map(c => c.id));
  let rows = [];
  try { rows = sessionModule.getSessions() || []; } catch (_) { rows = []; }
  return P.id + '|' + rows.filter(s => ids.has(s.id)).map(s => `${s.id}:${s.name}:${!!s.archived}`).sort().join('|');
}

async function _openChat(c) {
  if (c.archived) { uiModule.showToast('That chat is archived with the project; restore the project to open it here'); return; }
  const row = $(`.project-chat[data-sid="${CSS.escape(c.id)}"]`);
  row?.setAttribute('aria-busy', 'true');
  try {
    await sessionModule.selectSession(c.id);
    _markOpenChat();
    _leaveForChat();
  } catch (e) { _err(e, 'Not opened'); }
  row?.removeAttribute('aria-busy');
}

function _currentSid() {
  try { return sessionModule.getCurrentSessionId() || ''; } catch (_) { return ''; }
}

/** Chats tab: the chat open behind the window. */
function _markOpenChat() {
  const cur = _currentSid();
  _panel()?.querySelectorAll('.project-chat').forEach(r => {
    if (r.dataset.sid === cur) r.setAttribute('aria-current', 'true'); else r.removeAttribute('aria-current');
  });
}
window.addEventListener('outis:chat-switched', () => { if (_panelOpen()) _markOpenChat(); });

function _leaveForChat() {
  if (window.innerWidth > 768) {
    _dockBesideChat();
    requestAnimationFrame(() => { try { document.getElementById('message')?.focus({ preventScroll: true }); } catch (_) {} });
    return;
  }
  try { modalMinimize(PANEL_ID); } catch (_) { /* not registered */ }
  if (_panelOpen()) return;
  const h = window.appHistory;
  if (!h) return;
  if (!_backWired) {
    _backWired = true;
    h.on(PROJECT_BACK, {
      back() { if (!modalIsMinimized(PANEL_ID)) return false; modalRestore(PANEL_ID); return true; },
      forward() { if (!_panelOpen()) return false; try { modalMinimize(PANEL_ID); } catch (_) { return false; } return true; },
    });
  }
  h.push({ kind: PROJECT_BACK });
}

function _dockBesideChat() {
  const modal = _panel();
  if (!modal) return;
  try {
    if (modal.classList.contains('tool-fullscreen')) window.toolWindows?.exitFullscreen?.(modal, { remember: false });
    const areas = window.odyDockAreas;
    if (areas?.isDocked?.(modal)) return;
    const chat = areas?.chatArea?.() || null;
    applyEdgeDock(modal, chat === 'right' ? 'left' : 'right', { transient: true });
  } catch (_) { /* no dock areas: stays floating */ }
}

const PROJECT_BACK = 'projects-return';
let _backWired = false;

async function _addChat() {
  try {
    const { pickChat } = await import('../chat/picker.js');
    const pick = await pickChat({ title: `Add a chat to ${P.detail.name}`, hint: 'It leaves any other project it is in.', allowNew: false });
    if (!pick || pick.isNew || !pick.id) return;
    await moveChatToProject(pick.id, P.id);
  } catch (e) { _err(e, 'Not added'); }
}


async function _setTab(tab) {
  if (!(await _flushEdits())) return;
  _clearMainEdit();
  P.tab = tab;
  P.editMain = false; P.editFile = null; P.keep = false;
  _renderMain();
  _noteView();
}

let _vRoot = null;
function _viewState() {
  if (P.view !== 'project') return { page: P.view };
  if (!P.id) return null;
  const files = P.tab === 'files';
  return { id: P.id, tab: P.tab, folder: files ? P.folder || '' : '', file: files && P.editFile ? P.editFile.path : '' };
}
function _noteView() {
  const s = _viewState();
  pushView('projects', sameView(s, _vRoot) ? null : s);
}
registerView('projects', async (state) => {
  const s = state || _vRoot;
  if (!s || !_panel()) return false;
  if (!(await _flushEdits())) return false;
  _clearMainEdit();
  P.editMain = false; P.editFile = null; P.keep = false;
  if (s.page) { P.view = s.page; _renderNav(); _renderMain(); return true; }
  P.view = 'project'; P.id = s.id; P.tab = tabKey(s.tab);
  _renderNav();
  if (P.detail?.id !== s.id) await _loadDetail({ render: false });
  if (P.id !== s.id) return false;
  P.folder = s.folder || ''; P.fileQ = '';
  const f = s.file ? _file(s.file) : null;
  if (f) await _editText(f, { readOnly: !_writable() });
  else _renderMain();
  return true;
});

function _detailMenu() {
  const p = P.detail;
  if (!p) return [];
  if (p.status === 'archived') {
    return [
      { label: 'Restore', icon: projectIcon('restore'), action: () => _restore(p) },
      { label: 'Keep how long…', icon: projectIcon('clock'), action: _openKeep },
      { separator: true },
      { label: 'Move to Trash', icon: projectIcon('trash'), danger: true, action: () => _delete(p) },
    ];
  }
  return [
    { label: 'Rename', icon: projectIcon('rename'), action: () => _rename(p) },
    { label: 'Keep how long…', icon: projectIcon('clock'), action: _openKeep },
    { label: 'New video', icon: projectIcon('video'), action: () => _newVideo(p) },
    { label: 'New storyboard', icon: projectIcon('storyboard'), action: () => _newStoryboard(p) },
    ...((p.chats || []).some(c => !c.trashed) ? [{ label: 'Remove chats…', icon: projectIcon('leave'), action: () => _removeChats(_projects.find(x => x.id === p.id) || p) }] : []),
    { separator: true },
    { label: 'Archive…', icon: projectIcon('archive'), action: () => _archive(p) },
    { label: 'Move to Trash', icon: projectIcon('trash'), danger: true, action: () => _delete(p) },
  ];
}

function _openMenu(anchor, items) {
  const r = anchor.getBoundingClientRect();
  openContextMenu(items, { x: r.left, y: r.bottom + 4, returnFocus: anchor });
}

async function _onMainClick(e) {
  const tabBtn = e.target.closest('.project-tabs [data-tab]');
  if (tabBtn) { _setTab(tabBtn.dataset.tab); return; }
  const btn = e.target.closest('[data-act]');
  const row = e.target.closest('.project-row');
  if (!btn) {
    if (row?.classList.contains('project-chat')) { const c = (P.detail?.chats || []).find(x => x.id === row.dataset.sid); if (c) _openChat(c); }
    return;
  }
  const act = btn.dataset.act;
  const p = P.detail;
  switch (act) {
    case 'new-chat': newChatInProject(P.id); _leaveForChat(); break;
    case 'add-chat': _addChat(); break;
    case 'menu': _openMenu(btn, _detailMenu()); break;
    case 'restore': if (p) _restore(p); break;
    case 'recap': _recapNow(); break;
    case 'open-page': _openProjectPage(); break;
    case 'plan-tab': _setTab('plan'); break;
    case 'main-edit': P.editMain = true; _clearMainEdit(); P._editBaseHash = P.detail?.state?.hash || ''; _renderMain(); break;
    case 'main-cancel': P.editMain = false; _clearMainEdit(); _renderMain(); break;
    case 'main-save': _saveMain(); break;
    case 'main-reload': P.editMain = false; _clearMainEdit(); await _loadDetail(); break;
    case 'main-overwrite': _overwriteMain(); break;
    case 'file-close': _closeFileEditor(); break;
    case 'file-save': _saveText(); break;
    case 'file-preview': P.editFile.preview = !P.editFile.preview; _renderMain(); break;
    case 'chat-leave': if (row) leaveProject(row.dataset.sid); break;
    case 'keep-cancel': P.keep = false; _renderMain(); break;
    case 'keep-save': _saveKeep(); break;
    default: break;
  }
}

// Outside changes show at once: project pings (live.js, server src/projects/events.py) refetch the window and the
// chat list; a chat the list never saw (a lead's new worker) reloads the chat list; while the stream is down, a
// slow poll (live.FALLBACK_MS) while shown.
const REFRESH_MS = FALLBACK_MS;
let _seenSids = null;
let _newChatTimer = null;
let _refreshTimer = null;
let _lastSoft = 0;

const _askedSids = new Set();
function _fetchUnknownChats(map) {
  let list = null;
  try { list = sessionModule.getSessions?.(); } catch (_) { list = null; }
  if (!Array.isArray(list)) return;
  const have = new Set(list.map(x => x.id));
  const missing = [...map.keys()].filter(id => !have.has(id) && !_askedSids.has(id));
  if (!missing.length) return;
  missing.forEach(id => _askedSids.add(id));
  try { sessionModule.loadSessions?.(); } catch (_) { /* chat list not mounted */ }
}

/** sessions.js: the chat list was read; a chat not seen before may belong to a project. */
export function noticeNewChats(sessions) {
  const ids = sessions.map(x => x.id);
  if (_seenSids === null) { _seenSids = new Set(ids); return; }
  const fresh = ids.some(id => !_seenSids.has(id));
  ids.forEach(id => _seenSids.add(id));
  if (fresh && !_newChatTimer && !liveCovered()) _newChatTimer = setTimeout(() => { _newChatTimer = null; loadProjects(); }, 800);
}

function _typingInWindow() {
  const a = document.activeElement;
  return !!(a && _panel()?.contains(a) && a.matches?.('input, textarea, [contenteditable="true"]'));
}

/** Reload the open project; redraw only when it changed and nothing is being edited or typed. */
export async function refreshOpenProject() {
  if (!_panelOpen() || P.view !== 'project' || !P.id) return;
  _lastSoft = Date.now();
  if (P.tab === 'overview' || P.tab === 'plan' || P.tab === 'review') refreshLead();
  if (P.editMain) _checkEditBase();
  if (P.editFile || P.editMain || P.keep) return;
  const pid = P.id;
  let d;
  try { d = await _api('GET', `/${encodeURIComponent(pid)}`); } catch (_) { return; }
  if (P.id !== pid || P.editFile || P.editMain || P.keep) return;
  const old = P.detail || null;
  if (JSON.stringify(d) === JSON.stringify(old)) return;
  P.detail = d;
  const inFind = P.tab === 'files' && document.activeElement?.matches?.('.ws-find-q');
  if ((_typingInWindow() && !inFind) || _selectingInWindow()) { _pendingDraw = _pendingDraw || old || true; return; }
  if (_softUpdate(old)) return;
  const scroll = $('.project-main')?.scrollTop || 0;
  _renderMain();
  const main = $('.project-main');
  if (main) main.scrollTop = scroll;
}

function _selectingInWindow() {
  const sel = document.getSelection?.();
  return !!sel && !sel.isCollapsed && sel.rangeCount > 0 && !!_panel()?.contains(sel.getRangeAt(0).commonAncestorContainer);
}

// Same project, tab and mode on screen: refresh the head, tab counts and project page in place; the lead section
// (lead.js) updates itself section by section, so nothing flashes or loses its folds.
function _softUpdate(before = null) {
  const main = $('.project-main');
  const p = P.detail;
  if (!main || !p || main.dataset.drawn !== `${p.id}|${P.tab}|${!_writable()}|${!!P.keep}|${(p.sections || []).join()}`) return false;
  if (P.tab !== 'overview' && P.tab !== 'plan' && P.tab !== 'review' && !(P.tab === 'files' && !P.editFile)) return false;
  const set = (el, text) => { if (el && el.textContent !== text) el.textContent = text; };
  set(main.querySelector('.project-title'), p.name);
  set(main.querySelector('.project-status'), _statusLine(p));
  main.querySelector('.project-status')?.classList.toggle('project-status-warn', !!p.expiring);
  for (const [key, n] of [['files', (p.files || []).length], ['chats', (p.chats || []).filter(c => !c.trashed).length]]) {
    const count = main.querySelector(`.lib-tab[data-tab="${key}"] .project-tab-count`);
    if (!count !== !n) return false;
    if (count) set(count, String(n));
  }
  if (P.tab === 'files') return true;
  const sum = main.querySelector('.project-summary-slot');
  if (sum && !sum._editing && sum.dataset.key !== JSON.stringify([p.code_summary?.summary || {}, _writable()])) _drawSummary(sum);
  const spot = main.querySelector('.project-spot-slot');
  if (spot && !spot.contains(document.activeElement) && spot.dataset.key !== spotKey(p, _writable())) _drawSpot(spot);
  const links = main.querySelector('.project-links-fold');
  if (links && before && JSON.stringify(before.nav || null) !== JSON.stringify(p.nav || null)) {
    _syncLinksSub(main);
    if (links.open) links._draw?.();
  }
  const slot = main.querySelector('.project-page-slot');
  if (slot) {
    const key = JSON.stringify([p.state || null, !_writable()]);
    if (slot.dataset.key !== key) { slot.dataset.key = key; _renderMainDoc(slot); }
  }
  return true;
}

let _pendingDraw = false;
function _drawPending(released = false) {
  if (!_pendingDraw || (!released && pressing()) || _typingInWindow() || _selectingInWindow() || !_panelOpen() || P.editFile || P.editMain || P.keep) return;
  const old = _pendingDraw === true ? null : _pendingDraw;
  _pendingDraw = false;
  if (!_softUpdate(old)) _renderMain();
}
document.addEventListener('focusout', () => { if (_pendingDraw) setTimeout(() => _drawPending(), 0); });
document.addEventListener('selectionchange', () => { if (_pendingDraw && !_selectingInWindow()) _drawPending(); });
document.addEventListener('pointerup', () => { if (_pendingDraw) afterPress(() => _drawPending(true)); }, true);

function _scheduleRefresh() {
  clearTimeout(_refreshTimer);
  _refreshTimer = setTimeout(() => {
    if (!liveConnected() && !document.hidden && _panelOpen() && Date.now() - _lastSoft >= REFRESH_MS - 500) refreshOpenProject();
    _scheduleRefresh();
  }, REFRESH_MS);
}

const _pingWindow = liveDebounce(() => refreshOpenProject(), 300);
const _pingPage = liveDebounce(() => refreshPage(), 600);
const _pingStory = liveDebounce(() => refreshStory(), 400);
const _pingProjects = liveDebounce(() => loadProjects(), 600);
const _boardDone = new Set();
const _pingBoardLater = liveDebounce(() => { const done = [..._boardDone]; _boardDone.clear(); refreshBoard(done); }, 600);
function _pingBoard(pid) { if (pid) _boardDone.add(pid); _pingBoardLater(); }
onPing((ping) => {
  if (ping.has('code')) forgetCode(ping.project_id);
  if (ping.has('sections')) forgetSections(ping.project_id);
  if (_panelOpen() && P.view === 'project' && (!ping.project_id || ping.project_id === P.id)) {
    _pingWindow();
    if (P.tab === 'overview' && ping.has('project')) _drawPulls($('.project-pulls-slot'));
  }
  if (_panelOpen() && P.view === 'board' && !ping.only('plan')) _pingBoard(ping.has('code') ? ping.project_id : '');
  if (_panelOpen() && _isPage(P.view) && !ping.only('plan')) _pingPage();
  if (_panelOpen() && P.view === 'project' && P.tab === 'story' && ping.project_id === P.id) _pingStory();
  if (!ping.only('plan')) _pingProjects();
});

window.addEventListener('outis:chat-busy-change', (e) => {
  if (e?.detail?.active || liveConnected()) return;
  setTimeout(() => { loadProjects(); refreshOpenProject(); }, 1200);
});
document.addEventListener('visibilitychange', () => { if (!document.hidden && _loaded && !liveCovered()) { loadProjects(); refreshOpenProject(); } });
_scheduleRefresh();


window.addEventListener('outis:projects-changed', () => { loadProjects(); });
window.addEventListener('outis:project-file-saved', (e) => {
  if (e?.detail?.projectId && P.id === e.detail.projectId && _panelOpen()) _loadDetail();
});
window.addEventListener('focus', () => { if (_loaded && !liveConnected() && !liveCovered()) { loadProjects(); refreshOpenProject(); } });
document.addEventListener('trash:restored', (e) => {
  if (['projects', 'project_files'].includes(e?.detail?.source)) { loadProjects(); _refreshOpen(); }
});

registerOpener('projects', () => openProjects());
window.addEventListener('outis:open-project', (e) => { if (e?.detail?.id) openProject(e.detail.id, e.detail.tab || undefined); });

function _init() {
  loadProjects();
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _init, { once: true });
else _init();

const projectsModule = {
  loadProjects, getProjects, projectOfChat, projectChoices, moveChatToProject, leaveProject,
  newProjectWithChat, newChatInProject, claimPendingChat, openProjects, openProject, closeProjects,
  openNewProjectDialog, refreshOpenProject, tabKey,
};
window.projectsModule = projectsModule;
export default projectsModule;
