import { topToolWindowZ, Z_LAYERS } from '../ui/window/toolWindowZOrder.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { layer as floatStackLayer } from '../ui/window/floatStack.js';
import { appendBeforeTail, lastChatChild } from '../chat/tail.js';
import { buildChatRunCard, updateChatRunCard, chatRuns } from '../data/housekeepingRuns.js';
import { subscribe as liveSubscribe, connected as liveConnected, touches as liveTouches, covers as liveCovers } from '../ui/live.js';
import { BACKSTOP_MS } from '../ui/widgets/statusChip.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';

const API = '/api/automations/notebook-runs';
const KIND_DONE = { file: 'Filing chats', email: 'Filing an email', research: 'Adding research to the wiki', structure: 'Wiki structure' };
const KIND_LABEL = { file: 'Filing into the wiki', email: 'Filing an email', research: 'Adding to the wiki', structure: 'Changing the wiki structure' };
const STATUS_LABEL = {
  queued: 'queued', running: 'running', success: 'done', skipped: 'nothing to do', error: 'failed',
  aborted: 'stopped', partial: 'partly done', needs_approval: 'waiting',
};
const STATUS_CLASS = { success: 'done', skipped: 'done', error: 'failed', aborted: 'failed', partial: 'failed' };
const ACTIVE = new Set(['queued', 'running']);
const POLL_ACTIVE_MS = 2000;
const POLL_NO_FEED_MS = 10000;
const POLL_FEED_MS = 120000;
const CHANGE_LABEL = { created: 'new', updated: 'updated', moved: 'moved', removed: 'removed' };

let _timer = null;
let _lastSid = null;


const _fetch = (url) => apiJson(url);
const _post = (url, body) => apiJson(url, { method: 'POST', body: body || {} });

function _sid() { return window.sessionModule?.getCurrentSessionId?.() || ''; }

function _title(run) {
  const d = run.details || {};
  const base = KIND_LABEL[run.kind] || run.automation_name || 'Wiki run';
  if (run.kind === 'file') {
    const names = (d.chats || []).map(c => `"${c.name}"`).join(', ');
    return names ? `${base}: ${names}` : base;
  }
  if (run.kind === 'email') {
    const subject = d.email?.subject;
    return subject ? `${base}: "${subject}"` : base;
  }
  if (run.kind === 'research') {
    const title = d.research?.title;
    return title ? `${base}: "${title}"` : base;
  }
  const scope = d.folder ? d.folder + '/' : 'the whole wiki';
  return `${base} ${scope}`;
}

function _openPage(path) {
  if (!path) return;
  window.libraryModule?.openPage?.(path);
}

function _busyClick(fn) {
  return async (e) => {
    e.preventDefault();
    e.stopPropagation();
    const b = e.currentTarget;
    b.disabled = true;
    try { await fn(); } finally { b.disabled = false; }
  };
}

function _showError(card, msg) {
  const err = card.querySelector('.draft-card-error');
  if (err) err.textContent = msg || '';
}

async function _act(card, run, what) {
  _showError(card, '');
  try {
    if (what === 'undo') {
      const layer = card.closest('.nb-run-popups');
      if (layer) layer.style.zIndex = '1';
      let ok;
      try {
        ok = await (window.styledConfirm
          ? window.styledConfirm('Put every page this run changed back the way it was?', { confirmText: 'Undo run', danger: true })
          : Promise.resolve(true));
      } finally {
        if (layer) layer.style.zIndex = String(Z_LAYERS.FLOAT_STACK);
      }
      if (!ok) return;
      const out = await _post(`${API}/${encodeURIComponent(run.id)}/undo`);
      _render(card, out.run);
    } else if (what === 'stop') {
      await _post(`/api/automations/${encodeURIComponent(run.automation_id)}/stop`);
      _schedule(500);
    } else if (what === 'dismiss') {
      await _post(`${API}/${encodeURIComponent(run.id)}/dismiss`);
      card.remove();
    }
  } catch (e) {
    _showError(card, e.message || String(e));
  }
}

function _steps(run) {
  const steps = run.details?.steps || [];
  const wrap = el('div', 'nb-job-steps');
  const shown = ACTIVE.has(run.status) ? steps.slice(-6) : steps.slice(-3);
  if (!shown.length) return wrap;
  const list = el('ul', 'plan-card-bullets nb-job-step-list');
  shown.forEach(s => list.appendChild(el('li', '', s.text)));
  wrap.appendChild(list);
  if (steps.length > shown.length) {
    const more = el('details', 'nb-job-all-steps');
    more.appendChild(el('summary', '', `All ${steps.length} steps`));
    const all = el('ul', 'plan-card-bullets');
    steps.forEach(s => all.appendChild(el('li', '', s.text)));
    more.appendChild(all);
    wrap.appendChild(more);
  }
  return wrap;
}

function _report(run) {
  const wrap = el('div', 'nb-job-report');
  const d = run.details || {};
  const rep = d.report || {};
  const pages = rep.pages || [];
  if (pages.length) {
    wrap.appendChild(el('div', 'draft-card-label', `${pages.length} page${pages.length === 1 ? '' : 's'} changed`));
    const ul = el('ul', 'nb-job-pages');
    pages.forEach((p) => {
      const li = el('li', 'nb-job-page');
      li.appendChild(el('span', 'draft-card-chip nb-job-change-' + p.change, CHANGE_LABEL[p.change] || p.change));
      const link = el(p.change === 'removed' ? 'span' : 'a', 'nb-job-page-link', p.title || p.path);
      if (p.change !== 'removed') {
        link.href = '#';
        link.title = p.path;
        link.addEventListener('click', (e) => { e.preventDefault(); _openPage(p.path); });
      }
      li.appendChild(link);
      if (p.reason) li.appendChild(el('span', 'nb-job-reason', p.reason));
      ul.appendChild(li);
    });
    wrap.appendChild(ul);
  }
  const st = d.structure;
  if (st) {
    const bits = [];
    if ((st.made || []).length) bits.push('New folders: ' + st.made.map(f => f + '/').join(', '));
    (st.moved || []).forEach(m => bits.push(`${m.from}/ to ${m.to}/ (${m.pages} page${m.pages === 1 ? '' : 's'})`));
    bits.forEach(b => wrap.appendChild(el('div', 'draft-card-note nb-job-structure', b)));
  }
  if (rep.notes) wrap.appendChild(el('div', 'draft-card-note', rep.notes));
  if (d.undo) {
    const u = d.undo;
    wrap.appendChild(el('div', 'draft-card-note',
      `Undone: ${u.undone || 0} page(s) put back` + (u.conflicts ? `; ${u.conflicts} changed again since and left as they are.` : '.')));
  }
  return wrap;
}

function _render(card, run) {
  const opts = card._nbOpts || {};
  const d = run.details || {};
  const status = d.undo ? 'undone' : run.status;
  card.dataset.runId = run.id;
  card.dataset.status = status;
  card.replaceChildren();
  const head = el('div', 'draft-card-head');
  head.insertAdjacentHTML('beforeend', icon('file-text', { size: 14 }));
  head.appendChild(el('span', 'draft-card-title', _title(run)));
  const chipCls = STATUS_CLASS[run.status] || run.status;
  head.appendChild(el('span', 'draft-card-chip nb-job-status nb-job-status-' + chipCls,
    d.undo ? 'undone' : (STATUS_LABEL[run.status] || run.status)));
  card.appendChild(head);
  if (d.focus) card.appendChild(el('div', 'draft-card-summary', 'Focus: ' + d.focus));
  card.appendChild(_steps(run));
  if (!ACTIVE.has(run.status)) card.appendChild(_report(run));
  if (['error', 'aborted', 'partial'].includes(run.status) && (run.error || d.error)) {
    card.appendChild(el('div', 'draft-card-error nb-job-failed', d.error || run.error));
  }
  const actions = el('div', 'draft-card-actions');
  if (ACTIVE.has(run.status)) {
    actions.appendChild(btn('Stop', 'memory-toolbar-btn draft-card-btn', _busyClick(() => _act(card, run, 'stop'))));
  } else {
    const touched = (d.report?.pages || []).length || (d.structure?.made || []).length;
    if (!d.undo && touched) actions.appendChild(btn('Undo this run', 'memory-toolbar-btn draft-card-btn nb-job-undo', _busyClick(() => _act(card, run, 'undo'))));
    if (!opts.popup) actions.appendChild(btn('Dismiss', 'memory-toolbar-btn draft-card-btn', _busyClick(() => _act(card, run, 'dismiss'))));
  }
  actions.appendChild(btn(opts.popup ? 'Open in Automations' : 'Automation', 'memory-toolbar-btn draft-card-btn nb-job-open-automation', _busyClick(async () => {
    if (opts.onAutomation) opts.onAutomation();
    window.automationsModule?.openAutomations?.(run.automation_id);
  })));
  card.appendChild(actions);
  card.appendChild(el('div', 'draft-card-error'));
}

/** Run card. opts.popup: popup form (no Dismiss; opts.onAutomation first). */
export function buildRunCard(run, opts = {}) {
  const card = el('div', 'draft-card nb-job-card');
  card.setAttribute('role', 'group');
  card._nbOpts = opts;
  _render(card, run);
  return card;
}

/** Re-render buildRunCard card with newer run view. */
export function updateRunCard(card, run) { _render(card, run); }


const WATCH_FEED_DOWN_MS = 2000;
const WATCH_PING_READ_MS = 300;
const _watched = new Map();
const _shown = new Set();
let _watchTimer = null;
let _watchInFlight = false;
let _watchSoon = false;

/** Follow run until done; onUpdate(run) per view. Popup on finish (once). */
export function watchRun(runId, onUpdate) {
  if (!runId) return;
  let subs = _watched.get(runId);
  const isNew = !subs;
  if (!subs) { subs = new Set(); _watched.set(runId, subs); }
  if (onUpdate) subs.add(onUpdate);
  if (_watchInFlight) { if (isNew) _watchSoon = true; return; }
  if (_watchTimer && !isNew) return;
  _scheduleWatch(300);
}

function _scheduleWatch(ms) {
  clearTimeout(_watchTimer);
  _watchTimer = setTimeout(_watchTick, ms);
}

async function _watchTick() {
  _watchTimer = null;
  if (_watchInFlight) return;
  _watchInFlight = true;
  _watchSoon = false;
  try {
    await _watchPoll();
  } finally {
    _watchInFlight = false;
  }
  if (_watched.size) _scheduleWatch(_watchSoon ? WATCH_PING_READ_MS : (liveConnected() ? BACKSTOP_MS : WATCH_FEED_DOWN_MS));
  _watchSoon = false;
}

async function _watchPoll() {
  for (const [id, subs] of [..._watched]) {
    let run;
    try {
      run = (await _fetch(`${API}/${encodeURIComponent(id)}`)).run;
    } catch (e) {
      if (/Unknown run|404/.test(e.message || '')) _watched.delete(id);
      continue;
    }
    subs.forEach((fn) => { try { fn(run); } catch (_) { } });
    if (!ACTIVE.has(run.status)) {
      _watched.delete(id);
      afterRun(run);
    }
  }
}

function _seen(run) { return _shown.has(run.id) || !!run.details?.popup_seen; }
function _markSeen(id) {
  _shown.add(id);
  _post(`${API}/${encodeURIComponent(id)}/seen`).catch(() => {});
}

/** Finished run: popup, or toast when nothing changed (once over all the owner's pages). */
export function afterRun(run) {
  if (!run || ACTIVE.has(run.status) || _seen(run)) return;
  _markSeen(run.id);
  const d = run.details || {};
  if (run.status === 'aborted' || d.undo || d.dismissed) return;
  const pages = d.report?.pages || [];
  if (!pages.length && run.status !== 'error' && run.status !== 'partial') {
    const label = KIND_DONE[run.kind] || 'Wiki run';
    window.uiModule?.showToast?.(`${label}: ${d.report?.notes || 'nothing changed.'}`);
    return;
  }
  showRunPopup(run);
}

function _popupLayer() {
  return floatStackLayer('nb-run-popups');
}

function _popupHeadline(run) {
  const d = run.details || {};
  const label = KIND_DONE[run.kind] || 'Wiki run';
  if (run.status === 'error') return `${label} failed`;
  if (run.status === 'partial') return `${label} partly done`;
  return `${label} finished`;
}

function _popupSummary(run) {
  const pages = run.details?.report?.pages || [];
  const n = {};
  pages.forEach((p) => { n[p.change] = (n[p.change] || 0) + 1; });
  const parts = [['created', 'new'], ['updated', 'changed'], ['moved', 'moved'], ['removed', 'removed']]
    .filter(([k]) => n[k]).map(([k, w]) => `${n[k]} ${w}`);
  return parts.length ? parts.join(', ') : '';
}

/** After-action popup (no backdrop). */
export function showRunPopup(run) {
  const layer = _popupLayer();
  layer.querySelector(`.nb-run-popup[data-run-id="${CSS.escape(run.id)}"]`)?.remove();
  const pop = el('div', 'nb-run-popup');
  pop.dataset.runId = run.id;
  pop.setAttribute('role', 'dialog');
  pop.setAttribute('aria-label', _popupHeadline(run));
  const head = el('div', 'nb-run-popup-head');
  head.appendChild(el('strong', 'nb-run-popup-title', _popupHeadline(run)));
  const sum = _popupSummary(run);
  if (sum) head.appendChild(el('span', 'nb-run-popup-sum', sum));
  const close = el('button', 'doc-action-icon-btn nb-run-popup-close');
  close.type = 'button';
  close.title = 'Close';
  close.setAttribute('aria-label', 'Close');
  close.innerHTML = icon('x', { size: 12 });
  head.appendChild(close);
  let unreg = () => {};
  const done = () => {
    unreg();
    pop.remove();
  };
  close.addEventListener('click', done);
  pop.appendChild(head);
  pop.appendChild(buildRunCard(run, { popup: true, onAutomation: done }));
  layer.appendChild(pop);
  // Escape closes only with no window over it.
  unreg = registerEscapeLayer(done, () => pop.isConnected
    && (parseInt(layer.style.zIndex, 10) || 0) > topToolWindowZ());
  return pop;
}


function _host() {
  const box = document.getElementById('chat-history');
  if (!box) return null;
  let host = box.querySelector(':scope > .nb-job-host');
  if (!host) host = el('div', 'nb-job-host chat-tail');
  const last = lastChatChild(box);
  if ((last ? last.nextElementSibling : box.firstElementChild) !== host) appendBeforeTail(box, host);
  return host;
}

async function refreshChat() {
  const sid = _sid();
  if (!sid) {
    document.querySelectorAll('#chat-history > .nb-job-host').forEach(h => h.remove());
    _lastSid = sid;
    return false;
  }
  let runs = [];
  try {
    runs = (await _fetch(`${API}?session_id=${encodeURIComponent(sid)}&limit=10`)).runs || [];
  } catch (_) {
    return false;
  }
  let hk = [];
  try { hk = await chatRuns(sid); } catch (_) { hk = []; }
  if (_sid() !== sid) return false;
  _lastSid = sid;
  hk.forEach((r) => { r._hk = true; });
  runs = runs.concat(hk).sort((a, b) => String(b.started_at || '').localeCompare(String(a.started_at || '')));
  if (!runs.length) {
    document.querySelectorAll('#chat-history > .nb-job-host').forEach(h => h.remove());
    return false;
  }
  const host = _host();
  if (!host) return false;
  _hadCards = true;
  const want = runs.slice().reverse();
  const keep = new Set(want.map(r => r.id));
  host.querySelectorAll('.nb-job-card').forEach((c) => { if (!keep.has(c.dataset.runId)) c.remove(); });
  want.forEach((run) => {
    if (run._hk) {
      const card = host.querySelector(`.nb-job-card[data-run-id="${CSS.escape(run.id)}"]`);
      if (!card) { host.appendChild(buildChatRunCard(run)); return; }
      const status = run.record?.undone ? 'undone' : run.status;
      if (card.dataset.status !== status || ACTIVE.has(run.status)) updateChatRunCard(card, run);
      return;
    }
    if (ACTIVE.has(run.status)) watchRun(run.id);
    const card = host.querySelector(`.nb-job-card[data-run-id="${CSS.escape(run.id)}"]`);
    if (!card) { host.appendChild(buildRunCard(run)); return; }
    const status = run.details?.undo ? 'undone' : run.status;
    if (card.dataset.status !== status || ACTIVE.has(run.status)) _render(card, run);
  });
  return runs.some(r => ACTIVE.has(r.status));
}

let _fastUntil = 0;
let _hadCards = false;
let _wasActive = false;

function _schedule(ms) {
  clearTimeout(_timer);
  _timer = setTimeout(_tick, ms);
}

async function _tick() {
  if (document.hidden) { _schedule(10000); return; }
  let active = false;
  try { active = await refreshChat(); } catch (_) { }
  _wasActive = !!active;
  _schedule(active || Date.now() < _fastUntil ? POLL_ACTIVE_MS : (liveConnected() ? POLL_FEED_MS : POLL_NO_FEED_MS));
}


function _pickedChats() {
  try {
    return (window.contextRefs?.getRefs?.() || []).filter(r => r.kind === 'chat').map(r => r.id);
  } catch (_) { return []; }
}

async function _start(kind, params) {
  const out = await _post(API, { kind, params: { ...params, watch: true } });
  if (out?.run_id) { _fastUntil = Date.now() + 30000; watchRun(out.run_id); }
  return out;
}

export async function fileChat({ focus = '', chats = null } = {}) {
  const sid = _sid();
  if (!sid) { window.uiModule?.showToast?.('Open a saved chat first.'); return null; }
  const ids = chats || [sid, ..._pickedChats().filter(id => id !== sid)];
  try {
    const out = await _start('file', { session_id: sid, chats: ids, focus });
    window.uiModule?.showToast?.('Filing into the wiki; progress shows below the chat.');
    _schedule(300);
    return out;
  } catch (e) { window.uiModule?.showToast?.(e.message); return null; }
}

export async function fileEmail({ uid, folder = 'INBOX', account_id = '', focus = '' } = {}) {
  if (!uid) { window.uiModule?.showToast?.('Open an email first.'); return null; }
  const params = { uid: String(uid), folder: folder || 'INBOX', focus };
  if (account_id) params.account_id = account_id;
  if (_sid()) params.session_id = _sid();
  try {
    const out = await _start('email', params);
    window.uiModule?.showToast?.(_sid() ? 'Filing the email into the wiki; progress shows below the chat.'
      : 'Filing the email into the wiki; see Automations > Wiki: File email.');
    _schedule(300);
    return out;
  } catch (e) { window.uiModule?.showToast?.(e.message); return null; }
}

/** Research "Add to wiki" run. Caller shows card. */
export async function fileResearch({ projectId, focus = '' } = {}) {
  if (!projectId) return null;
  const params = { project_id: String(projectId), focus };
  if (_sid()) params.session_id = _sid();
  try {
    return await _start('research', params);
  } catch (e) { window.uiModule?.showToast?.(e.message); return null; }
}

/** Wiki "File chats" run; open chat lends model only. */
export async function fileRecentChats() {
  const params = { sweep: true };
  if (_sid()) params.session_id = _sid();
  try {
    const out = await _start('file', params);
    _schedule(300);
    return out;
  } catch (e) { window.uiModule?.showToast?.(e.message); return null; }
}

/** Unfinished runs, newest first. */
export async function activeRuns() {
  try {
    return ((await _fetch(`${API}?limit=20`)).runs || []).filter(r => ACTIVE.has(r.status));
  } catch (_) { return []; }
}

/** One run's current view. */
export async function getRun(runId) {
  return (await _fetch(`${API}/${encodeURIComponent(runId)}`)).run;
}

/** Notebook automations live in Automations (old callers). */
export async function openJobsDialog() {
  window.automationsModule?.openAutomations?.();
}


function _wireChatMenu() {
  const menu = document.getElementById('export-dropdown-menu');
  if (!menu || menu.querySelector('#export-notebook-btn')) return;
  const item = el('div', 'export-dropdown-item');
  item.id = 'export-notebook-btn';
  item.innerHTML = '<span class="dropdown-icon">' + icon('file-plus', { size: 14 }) + '</span><span>File chat</span>';
  item.title = 'File this chat into the wiki (a run of the "Wiki: File chats" automation; you get a report with Undo)';
  item.addEventListener('click', (e) => {
    e.stopPropagation();
    menu.classList.remove('open');
    fileChat();
  });
  const copy = menu.querySelector('#export-copy-btn');
  menu.insertBefore(item, copy || null);
}

/** Watched runs of the owner (server `watch`) whose popup no page has shown: follow / show them here. */
export async function resumeWatched() {
  let runs = [];
  try { runs = (await _fetch(`${API}?limit=20`)).runs || []; } catch (_) { return; }
  for (const run of runs) {
    if (!run.details?.watch || run.details?.popup_seen) continue;
    if (ACTIVE.has(run.status)) watchRun(run.id);
    else afterRun(run);
  }
}

export function initNotebookJobs() {
  if (window.notebookJobs) return;
  window.notebookJobs = { fileChat, fileEmail, fileResearch, fileRecentChats, openJobsDialog, refreshChat,
    buildRunCard, updateRunCard, watchRun, afterRun, showRunPopup, activeRuns, getRun,
    poll: () => { _fastUntil = Date.now() + 30000; _schedule(300); } };
  resumeWatched();
  liveSubscribe('automations', (ping) => {
    if (!_watched.size || !(ping.resync || [..._watched.keys()].some(id => liveTouches(ping, id)))) return;
    if (_watchInFlight) _watchSoon = true; else _scheduleWatch(WATCH_PING_READ_MS);
  });
  _wireChatMenu();
  window.addEventListener('outis:chat-switched', () => _schedule(50));
  setInterval(() => { if (!document.hidden && _sid() !== _lastSid) _schedule(50); }, 5000);
  liveSubscribe('automations', () => _schedule(500));
  liveSubscribe('wiki', () => { if (document.querySelector('#chat-history .nb-job-card')) _schedule(800); });
  const history = document.getElementById('chat-history');
  if (history) new MutationObserver(() => {
    if (_hadCards && !history.querySelector(':scope > .nb-job-host')) { _hadCards = false; _schedule(100); }
  }).observe(history, { childList: true });
  document.addEventListener('visibilitychange', () => { if (!document.hidden && (!liveCovers() || _wasActive)) _schedule(50); });
  _schedule(300);
}

export default {
  initNotebookJobs, fileChat, fileEmail, fileResearch, fileRecentChats, openJobsDialog, refreshChat,
  buildRunCard, updateRunCard, watchRun, afterRun, showRunPopup, activeRuns, getRun,
};
