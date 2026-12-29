import { registerOpener } from '../ui/window/registry.js';
import { buildToolWindow, focusIntoWindow } from '../ui/window/shell.js';
import { enhanceTabStrip } from '../ui/widgets/libraryChrome.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { setWindowBadge } from '../ui/window/windowBadges.js';
import { subscribe as liveSubscribe, debounce } from '../ui/live.js';
import { liveWindow } from '../ui/window/liveWindow.js';
import Chip, { BACKSTOP_MS } from '../ui/widgets/statusChip.js';
import ticker from '../ui/widgets/ticker.js';
import { apiJson } from '../ui/boot/http.js';
import { emptyHtml, errorHtml, loadingHtml, friendlyError } from '../ui/widgets/panelStates.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { placeNear } from '../ui/widgets/placement.js';
import { esc } from '../ui/widgets/escape.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';
import { isPhone } from '../ui/boot/viewport.js';
import { renderActivity, loadActivity } from '../automations/activity.js';
import { openHref } from '../ui/boot/lazyModules.js';
import { seenApi } from '../ui/widgets/newSince.js';

const ID = 'running-window';
const POP_ID = 'running-pop';
const KEY = 'running';
const BADGE_SOURCE = 'status';
const RESULTS_SOURCE = 'results';
const SEEN_LIST = 'activity';
const FIRST_READ_MS = 2500;
const PING_MS = 800;

const KIND = {
  chat_turn: ['message-square', 'Chat turn'], helper: [CONCEPT.helper, 'Helper'], wakeup: ['alarm-clock', 'Continuation'],
  bg_job: ['terminal', 'Background job'], queue_item: [CONCEPT.queued, 'Queued chat'], goal: [CONCEPT.goal, 'Goal'],
  plan: [CONCEPT.plan, 'Plan'], research: [CONCEPT.research, 'Research'], automation_run: [CONCEPT.automations, 'Automation'],
  lookout_review: [CONCEPT.lookout, 'Lookout'],
  item_talk: [CONCEPT.ai, 'Answer check'], automation_reply: [CONCEPT.automations, 'Automation reply'],
  model_host: [CONCEPT.model_settings, 'Model server'],
  ticktick_sync: [CONCEPT.sync, 'TickTick sync'], doc_import: [CONCEPT.documents, 'Document conversion'],
  image_gen: ['image', 'Image generation'], gallery_tag: ['tag', 'Gallery tagging'],
  reference_shelf: [CONCEPT.library, 'Reference shelf'], skill_test: [CONCEPT.skills, 'Skill test'],
  wiki_rescan: ['refresh-cw', 'Wiki rescan'], research_queue: [CONCEPT.research, 'Research queue'],
  embed_reindex: ['database', 'Re-index'], data_export: [CONCEPT.download, 'Export'], data_import: [CONCEPT.upload, 'Import'],
  trust_check: [CONCEPT.trust, 'Trust check'], speech_pack: ['volume-2', 'Speech pack'], keys_scan: [CONCEPT.vault, 'Keys scan'],
  review_updates: ['refresh-cw', 'Review for updates'],
  video_render: ['clapperboard', 'Video render'],
  app_pause: ['pause', 'All new work'], image_guard: ['image', 'Image model'],
  answer_intake: [CONCEPT.ai, 'Answer'],
};

const KIND_GROUP = {
  automation_run: 'automations', automation_reply: 'automations', research: 'research', research_queue: 'research',
  ticktick_sync: 'tasks', review_updates: 'automations',
  doc_import: 'knowledge', reference_shelf: 'knowledge', skill_test: 'knowledge', wiki_rescan: 'knowledge', answer_intake: 'knowledge',
  model_host: 'models', embed_reindex: 'models', speech_pack: 'models',
  data_export: 'data', data_import: 'data',
  trust_check: 'trust', keys_scan: 'trust', app_pause: 'app',
};
const GROUPS = {
  app: ['Paused', 'pause', -1],
  automations: ['Automations', CONCEPT.automations, 2], research: ['Research', CONCEPT.research, 3],
  tasks: ['Tasks', CONCEPT.tasks, 4], knowledge: ['Knowledge', CONCEPT.library, 5], models: ['Models', CONCEPT.model_settings, 6],
  data: ['Data', 'database', 7], trust: ['Trust', CONCEPT.trust, 8], other: ['Other', 'dot', 9],
};

const CHAT_WORK = new Set(['chat_turn', 'goal', 'plan', 'queue_item', 'wakeup']);
const PURPOSE = ['goal', 'plan', 'queue_item', 'wakeup', 'chat_turn'];
const TURN_LIVE = new Set(['running', 'preparing']);

let _records = [];
let _rows = [];
let _count = 0;
let _loaded = false;
let _error = '';
let _inflight = null;
let _again = false;
let _win = null;
let _pop = null;
let _popAnchor = null;
let _popUnreg = null;
let _view = 'running';
let _actOff = null;
let _activityLive = null;
let _tabStrip = null;
let _focusKey = '';


function _badge() {
  const waitingYou = _rows.some(Chip.asksYou);
  setWindowBadge(KEY, _count || waitingYou ? { count: _count, dot: waitingYou ? 'fail' : 'run', title: Chip.countWords(_rows) } : null, BADGE_SOURCE);
}

/** GET /api/status; one at a time, a call during a fetch runs once more after it. */
export function refresh() {
  if (_inflight) { _again = true; return _inflight; }
  _inflight = (async () => {
    try {
      const out = await apiJson('/api/status', { fallback: 'Could not read what is running' });
      _records = Array.isArray(out?.records) ? out.records : [];
      _rows = mergeRecords(_records);
      _count = _rows.filter(r => Chip.isLive(r.state) && !['paused', 'queued'].includes(r.state) && !Chip.asksYou(r)).length;
      _error = '';
    } catch (e) {
      _error = friendlyError(e, 'Could not read what is running.');
    }
    _loaded = true;
    _badge();
    if (_open() && _view === 'running') _renderRunning();
  })().finally(() => {
    _inflight = null;
    if (_again) { _again = false; refresh(); }
  });
  return _inflight;
}

const _soon = debounce(() => { if (!document.hidden) refresh(); }, PING_MS);
let _stale = false;

function _start() {
  liveSubscribe('status', () => { if (document.hidden) _stale = true; else _soon(); });
  setInterval(() => { if (!document.hidden) refresh(); }, BACKSTOP_MS);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && _stale) { _stale = false; refresh(); }
  });
  setTimeout(refresh, FIRST_READ_MS);
  liveSubscribe(SEEN_LIST, () => { if (document.hidden) _newStale = true; else _newSoon(); });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && _newStale) { _newStale = false; refreshNew(); }
  });
  window.addEventListener('outis:activity-seen', (e) => setNewCount(e.detail?.count));
  setTimeout(refreshNew, FIRST_READ_MS);
}


/**
 * Records -> rows: per chat, its CHAT_WORK records fold into one row (other kinds pass through). A merged row is
 * the lead record (chip, action: its `kind`, `key`) with `purpose` = the naming record's kind and its `title`, the
 * purpose's progress after the lead's, `chat_title` = the turn's chat name, `also` = the other kinds folded in,
 * `keys` = every folded record key. Order kept.
 */
export function mergeRecords(records) {
  const out = [];
  const chats = new Map();
  for (const r of records || []) {
    if (!r || !r.key) continue;
    if (!r.session_id || !CHAT_WORK.has(r.kind)) { out.push(r); continue; }
    const sid = String(r.session_id);
    if (!chats.has(sid)) { chats.set(sid, []); out.push(sid); }
    chats.get(sid).push(r);
  }
  return out.map((x) => {
    if (typeof x !== 'string') return x;
    const set = chats.get(x);
    if (set.length === 1) return set[0];
    const purpose = PURPOSE.map(k => set.find(r => r.kind === k)).find(Boolean) || set[0];
    const lead = set.find(r => r.state === 'waiting_you')
      || set.find(r => r.kind === 'chat_turn' && TURN_LIVE.has(r.state)) || purpose;
    const seen = new Set();
    const progress = [...(lead.progress || []), ...(lead === purpose ? [] : purpose.progress || [])]
      .filter(p => { const k = `${p?.source}|${p?.label}`; if (seen.has(k)) return false; seen.add(k); return true; });
    return {
      ...lead, purpose: purpose.kind, title: purpose.title || lead.title, progress,
      chat_title: set.find(r => r.kind === 'chat_turn')?.title || '',
      href: lead.href || purpose.href, project_id: lead.project_id || purpose.project_id,
      also: set.filter(r => r !== purpose).map(r => r.kind), keys: set.map(r => r.key),
    };
  });
}


function _names() {
  const chats = new Map();
  try { for (const s of window.sessionModule?.getSessions?.() || []) chats.set(String(s.id), { name: s.name || '', project: s.project_id || '' }); } catch (_) { /* not loaded */ }
  const projects = new Map();
  try { for (const p of window.projectsModule?.getProjects?.() || []) projects.set(String(p.id), p.name || ''); } catch (_) { /* not loaded */ }
  return { chats, projects };
}

/**
 * Records -> [{key, kind: 'project'|'chats'|<KIND_GROUP value>|'other', title, href, items, chats: [{sid, title, href, items}]}].
 * Projects first (by name), then chats with no project, then records with no chat by kind group (GROUPS order).
 */
export function groupRecords(records, names = { chats: new Map(), projects: new Map() }) {
  const groups = new Map();
  const group = (key, kind, title, href) => {
    if (!groups.has(key)) groups.set(key, { key, kind, title, href, items: [], chats: new Map() });
    return groups.get(key);
  };
  for (const r of records || []) {
    if (!r || !r.key) continue;
    const sid = r.session_id ? String(r.session_id) : '';
    const pid = String(r.project_id || (sid && names.chats.get(sid)?.project) || '');
    let g;
    if (pid) g = group(`project:${pid}`, 'project', names.projects.get(pid) || 'Project', `#open=project:${pid}`);
    else if (sid) g = group('chats', 'chats', 'Chats', '');
    else {
      const k = KIND_GROUP[r.kind] || 'other';
      g = group(k, k, GROUPS[k][0], '');
    }
    if (!sid) { g.items.push(r); continue; }
    if (!g.chats.has(sid)) g.chats.set(sid, { sid, title: '', href: `#open=chat:${sid}`, items: [] });
    const c = g.chats.get(sid);
    const ct = r.chat_title || (r.kind === 'chat_turn' && !r.purpose ? r.title : '');
    if (ct) c.title = ct;
    if ((r.purpose || r.kind) === 'chat_turn' || r.purpose) c.items.unshift(r); else c.items.push(r);
  }
  const rank = (k) => (k === 'project' ? 0 : k === 'chats' ? 1 : GROUPS[k]?.[2] ?? 99);
  return [...groups.values()]
    .map(g => ({ ...g, chats: [...g.chats.values()].map(c => ({ ...c, title: c.title || names.chats.get(c.sid)?.name || 'Untitled chat' })) }))
    .sort((a, b) => (rank(a.kind) - rank(b.kind)) || (a.kind === 'project' ? a.title.localeCompare(b.title) : 0));
}


function _kindName(kind) { return (KIND[kind] || ['dot', 'Work'])[1]; }

function _rowHtml(r, { inChat = false, heads = [] } = {}) {
  const own = r.purpose || r.kind;
  const [ic, kind] = KIND[own] || ['dot', 'Work'];
  const named = (inChat && own === 'chat_turn') || (!!r.title && heads.includes(r.title));
  const href = r.href ? ` data-href="${esc(r.href)}"` : '';
  const also = (r.also || []).filter(k => k !== own && k !== 'chat_turn').map(_kindName);
  const what = [kind, ...also].filter((v, i, a) => a.indexOf(v) === i).join(' + ');
  const title = named ? '' : `<button type="button" class="running-title"${href} title="${esc(r.title || kind)}">${esc(r.title || kind)}</button>`;
  const label = named ? what : `${what}: ${r.title || kind}`;
  return `<div class="running-row${named ? ' running-row-named' : ''}" role="listitem" data-key="${esc(r.key)}"${r.keys ? ` data-keys="${esc(r.keys.join(' '))}"` : ''} aria-label="${esc(label)}">
      ${named ? '' : '<div class="running-row-head">'}
        <span class="running-kind" title="${esc(what)}">${icon(ic, { size: 13, title: what })}</span>
        <span class="running-what">${esc(what)}</span>${named ? '' : `${title}</div>`}
      ${Chip.chipHtml(r)}
    </div>`;
}

function _groupHtml(g) {
  const ic = g.kind === 'project' ? CONCEPT.projects : g.kind === 'chats' ? CONCEPT.chats : (GROUPS[g.kind]?.[1] || 'dot');
  const head = g.href
    ? `<button type="button" class="running-group-title" data-href="${esc(g.href)}">${esc(g.title)}</button>`
    : `<span class="running-group-title">${esc(g.title)}</span>`;
  const own = g.items.length ? `<div class="running-rows" role="list">${g.items.map(r => _rowHtml(r, { heads: [g.title] })).join('')}</div>` : '';
  const chats = g.chats.map(c => `
      <div class="running-chat" data-sid="${esc(c.sid)}">
        <button type="button" class="running-chat-title" data-href="${esc(c.href)}" title="Open this chat">${icon(CONCEPT.chats, { size: 12 })}<span>${esc(c.title)}</span></button>
        <div class="running-rows" role="list">${c.items.map(r => _rowHtml(r, { inChat: true, heads: [g.title, c.title] })).join('')}</div>
      </div>`).join('');
  return `<section class="running-group" data-group="${esc(g.key)}" aria-label="${esc(g.title)}">
      <div class="running-group-head automation-section-label">${icon(ic, { size: 12 })}${head}</div>${own}${chats}
    </section>`;
}

function _list() { return document.getElementById('running-list'); }

function _pauseBarHtml() {
  const rec = _records.find(r => r.kind === 'app_pause');
  if (rec) return '';
  return '<div class="running-pause-bar"><button type="button" class="doc-action-btn running-pause-btn" data-run-act="pause"'
    + ' title="Hold new work everywhere: running work finishes, nothing new starts until Resume all">'
    + `${icon('pause', { size: 12 })}<span>Pause all</span></button></div>`;
}

async function _pauseAll() {
  try {
    await apiJson('/api/status/pause', { method: 'POST', body: {} });
  } catch (err) {
    try { (await import('../ui/widgets/ui.js?v=20261027b9')).default.showError(err?.message || 'Not done.'); } catch (_) { /* no toast host */ }
  }
  refresh();
}

function _renderRunning() {
  const list = _list();
  if (!list) return;
  const tab = document.getElementById('running-tab-count');
  if (tab) tab.textContent = _count ? String(_count) : '';
  let html;
  if (!_loaded) html = loadingHtml('Reading what is running…');
  else if (_error && !_rows.length) {
    html = errorHtml({ text: _error, className: 'automations-empty', action: { label: 'Retry', data: { runAct: 'retry' } } });
  } else if (!_rows.length) {
    html = _pauseBarHtml() + emptyHtml({ icon: 'automation', className: 'automations-empty',
      text: 'Nothing is running. Chat turns, helpers, goals, plans, research, automations and background jobs show here while they work; what finished is under Activity.',
      action: { label: 'See Activity', data: { runAct: 'activity' } } });
  } else {
    html = (_error ? `<div class="automations-banner" role="alert">${esc(_error)}</div>` : '')
      + _pauseBarHtml() + groupRecords(_rows, _names()).map(_groupHtml).join('');
  }
  if (list._runHtml === html && list.isConnected && list.childElementCount) { _showFocus(list); return; }
  list._runHtml = html;
  ticker.drop(list, '.status-elapsed');
  list.innerHTML = html;
  if (!_rows.length || !_loaded) return;
  Chip.mount(list);
  _showFocus(list);
}

function _showFocus(list) {
  if (!_focusKey) return;
  const row = list.querySelector(`.running-row[data-key="${CSS.escape(_focusKey)}"]`)
    || [...list.querySelectorAll('.running-row[data-keys]')].find(r => r.dataset.keys.split(' ').includes(_focusKey));
  if (!row) return;
  _focusKey = '';
  row.tabIndex = -1;
  try { row.scrollIntoView({ block: 'nearest' }); } catch (_) { /* old browsers */ }
  (row.querySelector('.running-title') || row).focus({ preventScroll: true });
}

/** Follow a record / group link: chats, projects, research, automations, Lookout. */
export function follow(href) {
  return openHref(href);
}

function _go(href) {
  if (!href) return;
  follow(href);
  if (_pop) closeRunningPop();
  else if (isPhone()) closeRunning();
}

async function _onAction(ctx) {
  if (ctx.action === 'open' || ctx.action === 'answer') { _go(ctx.href); return; }
  ctx.button.disabled = true;
  try {
    const rec = await Chip.runAction(ctx);
    if (rec?.key) { const l = _list(); Chip.update(l, rec); if (l) l._runHtml = null; }
  } catch (err) {
    try { (await import('../ui/widgets/ui.js?v=20261027b9')).default.showError(err?.message || 'Not done.'); } catch (_) { /* no toast host */ }
  } finally {
    if (ctx.button.isConnected) ctx.button.disabled = false;
  }
  refresh();
}

function _onListClick(e) {
  if (e.target.closest('[data-run-act="retry"]')) { refresh(); return; }
  if (e.target.closest('[data-run-act="activity"]')) { _show('activity'); return; }
  if (e.target.closest('[data-run-act="pause"]')) { _pauseAll(); return; }
  const link = e.target.closest('[data-href]');
  if (link && !link.closest('.status-chip')) _go(link.dataset.href);
}


let _newCount = 0;
let _newStale = false;
const _newSoon = debounce(() => refreshNew(), PING_MS);

function _paintActivityTab() {
  const tab = document.getElementById('running-tab-activity');
  if (!tab) return;
  const count = document.getElementById('running-tab-new');
  if (count) count.textContent = _newCount ? String(_newCount) : '';
  tab.setAttribute('aria-label', _newCount ? `Activity (${_newCount} new)` : 'Activity');
}

/** Activity New count: on the Activity tab; green dot on the window while anything is new. */
export function setNewCount(n) {
  _newCount = Math.max(0, Number(n) || 0);
  setWindowBadge(KEY, _newCount ? { dot: 'done', pulse: false, title: `${_newCount} new in Activity` } : null, RESULTS_SOURCE);
  _paintActivityTab();
}

/** GET /api/seen/activity -> New count. */
export async function refreshNew() {
  try {
    const st = await seenApi.state(SEEN_LIST);
    setNewCount(st?.count);
  } catch (_) { /* keep the last count */ }
}

/** Activity tab on screen now. */
export function isActivityShown() { return _open() && _view === 'activity'; }


function _winShown() { return !!(_win?.isOpen() && isWindowShown(document.getElementById(ID))); }
function _open() { return !!_pop || _winShown(); }
function _hostEl() { return _pop || document.getElementById(ID); }

export function isRunningOpen() { return _open(); }
export function isRunningPopOpen() { return !!_pop; }

function _tabsHtml(cls) {
  return `
      <div class="${cls.bar} running-tabs" role="tablist" aria-label="Running views">
        <button type="button" class="${cls.tab} running-tab" role="tab" data-tab="running" id="running-tab-running" aria-controls="running-panel-body">
          ${icon('loader-circle', { size: 12 })}<span>Running</span><span id="running-tab-count" class="${cls.count}" aria-label="running now"></span>
        </button>
        <button type="button" class="${cls.tab} running-tab" role="tab" data-tab="activity" id="running-tab-activity" aria-controls="running-panel-body" title="What finished: automation runs, background jobs, and chat work that ended (helpers, goals, plans, research)">
          ${icon('activity', { size: 12 })}<span>Activity</span><span id="running-tab-new" class="${cls.count}" aria-label="new"></span>
        </button>
      </div>`;
}

function _wireTabs(root) {
  const tabs = root.querySelector('.running-tabs');
  tabs.querySelectorAll('.running-tab').forEach(b => b.addEventListener('click', (e) => {
    e.stopPropagation();
    if (b.dataset.tab !== _view) _show(b.dataset.tab);
  }));
  _tabStrip = enhanceTabStrip(tabs, { label: 'Running views' });
}

function _setTab(view) {
  const host = _hostEl();
  if (!host) return;
  host.querySelectorAll('.running-tab').forEach((b) => {
    const on = b.dataset.tab === view;
    b.classList.toggle('active', on);
    b.setAttribute('aria-selected', String(on));
    b.tabIndex = on ? 0 : -1;
  });
  _tabStrip?.sync?.();
}

function _show(view, { filter } = {}) {
  _view = view === 'activity' ? 'activity' : 'running';
  _setTab(_view);
  const body = document.getElementById('running-panel-body');
  if (!body) return;
  if (_actOff) { _actOff(); _actOff = null; }
  if (_view === 'activity') {
    renderActivity(body, { filter, onLeave: () => { if (_pop) closeRunningPop(); else if (isPhone()) closeRunning(); }, follow });
    _activityLive?.sync();
    return;
  }
  body.innerHTML = '<div class="memory-list automations-scroll running-list" id="running-list" aria-label="Running now"></div>';
  const list = _list();
  list.addEventListener('click', _onListClick);
  _actOff = Chip.onAction(list, _onAction);
  _renderRunning();
  refresh();
}

/**
 * Open (or raise) the Running window on `view` ('running' | 'activity'); Activity takes a chip `filter` ('new' = New);
 * `focus` = a record key to scroll to and focus on the Running tab. Closes the popover (same content).
 */
export function openRunning({ view, filter, focus } = {}) {
  const modal = document.getElementById(ID);
  _focusKey = focus ? String(focus) : '';
  if (focus) view = 'running';
  if (_win?.isOpen() && modal) {
    modal.classList.remove('hidden', 'modal-minimized');
    if (view && (view !== _view || filter)) _show(view, { filter });
    else if (focus) { const list = _list(); if (list) _showFocus(list); }
    if (!focus) focusIntoWindow(modal);
    return;
  }
  if (_pop) closeRunningPop({ restore: false });
  _win = buildToolWindow({
    id: ID, titleId: 'running-window-title', closeId: 'running-window-close',
    title: 'Running', icon: icon('activity', { size: 14 }),
    contentClass: 'automations-modal-content running-window-content',
    onClose: () => closeRunning(),
    body: `${_tabsHtml({ bar: 'lib-tabs automations-tabs', tab: 'lib-tab automations-tab', count: 'memory-count' })}
      <div class="modal-body automations-body running-body" id="running-panel-body" role="tabpanel"></div>`,
  });
  _wireTabs(_win.modal);
  _show(view || _view, { filter });
  _paintActivityTab();
  if (!focus) requestAnimationFrame(() => focusIntoWindow(_win?.modal));
}

function _dropContent() {
  if (_actOff) { _actOff(); _actOff = null; }
  const list = _list();
  if (list) { ticker.drop(list, '.status-elapsed'); list._runHtml = null; }
  _tabStrip = null;
}

export function closeRunning() {
  _dropContent();
  const win = _win;
  _win = null;
  if (win) win.close();
  _activityLive?.sync();
}


function _outside(e) {
  if (!_pop || _pop.contains(e.target)) return;
  if (e.target.closest?.('#top-running, .app-context-menu, .styled-dialog, #toast')) return;
  closeRunningPop({ restore: false });
}

function _placePop() {
  if (!_pop) return;
  const sheet = isPhone() || !_popAnchor?.getClientRects().length;
  _pop.classList.toggle('running-pop-sheet', sheet);
  if (sheet) { _pop.style.left = ''; _pop.style.top = ''; return; }
  placeNear(_popAnchor, _pop, { align: 'end', gap: 6, flip: false });
}

/**
 * Popover of Running + Activity under `anchor` (phone: a bottom sheet). While the window is on screen it is
 * raised instead (one content at a time).
 */
export function openRunningPop(anchor = document.getElementById('top-running'), { view } = {}) {
  if (_winShown()) { openRunning(view ? { view } : {}); return; }
  if (_win) closeRunning();
  closeRunningPop({ restore: false });
  _popAnchor = anchor || null;
  _pop = document.createElement('div');
  _pop.className = 'needs-you-pop running-pop';
  _pop.id = POP_ID;
  _pop.setAttribute('role', 'dialog');
  _pop.setAttribute('aria-label', 'Running');
  _pop.tabIndex = -1;
  const btn = (cls, label, ic) => `<button type="button" class="needs-you-pop-close ${cls}" aria-label="${label}" title="${label}">${icon(ic, { size: 12 })}</button>`;
  _pop.innerHTML = `
    <div class="needs-you-pop-head running-pop-head">
      ${_tabsHtml({ bar: 'inbox-tabs', tab: 'inbox-tab', count: 'inbox-tab-count' })}
      <span class="running-pop-tools">${isPhone() ? '' : btn('running-pop-window', 'Open as a window', 'panel-right')}${btn('running-pop-close', 'Close', 'x')}</span>
    </div>
    <div class="needs-you-pop-body running-body running-pop-body" id="running-panel-body" role="tabpanel"></div>`;
  document.body.appendChild(_pop);
  _wireTabs(_pop);
  _pop.querySelector('.running-pop-close').addEventListener('click', () => closeRunningPop());
  _pop.querySelector('.running-pop-window')?.addEventListener('click', () => {
    const view = _view;
    closeRunningPop({ restore: false });
    const d = window.odyDockAreas;
    const area = d?.stripeOf?.(KEY);
    if (d?.openDocked) d.openDocked(KEY, area && area !== 'none' ? area : 'right');
    else openRunning({ view });
  });
  _show(_view === 'activity' && !view ? 'activity' : (view || _view));
  _paintActivityTab();
  _placePop();
  _popAnchor?.setAttribute('aria-expanded', 'true');
  _popAnchor?.classList.add('top-bar-open');
  _popUnreg = registerEscapeLayer(() => { _popUnreg = null; closeRunningPop(); }, () => !!_pop);
  document.addEventListener('mousedown', _outside, true);
  document.addEventListener('touchstart', _outside, true);
  window.addEventListener('resize', _placePop);
  _pop.focus({ preventScroll: true });
}

/** Close the popover; `restore` = focus back to its button (Escape, Close). */
export function closeRunningPop({ restore = true } = {}) {
  if (!_pop) return;
  _dropContent();
  const pop = _pop;
  const anchor = _popAnchor;
  _pop = null;
  _popAnchor = null;
  pop.remove();
  if (_popUnreg) { const u = _popUnreg; _popUnreg = null; u(); }
  document.removeEventListener('mousedown', _outside, true);
  document.removeEventListener('touchstart', _outside, true);
  window.removeEventListener('resize', _placePop);
  anchor?.setAttribute('aria-expanded', 'false');
  anchor?.classList.remove('top-bar-open');
  _activityLive?.sync();
  if (restore && anchor?.isConnected) anchor.focus({ preventScroll: true });
}

export function toggleRunningPop(anchor) {
  if (_pop) { closeRunningPop(); return; }
  openRunningPop(anchor);
}

_activityLive = liveWindow(KEY, ['automations', SEEN_LIST], () => { if (_view === 'activity') loadActivity(); },
  { root: () => _hostEl(), isOpen: () => _open() && _view === 'activity' });

registerOpener(KEY, ({ toggle } = {}) => {
  if (isPhone()) {
    if (toggle && _pop) { closeRunningPop(); return; }
    if (_win) closeRunning();
    openRunningPop(null);
    return;
  }
  if (toggle && _winShown()) { closeRunning(); return; }
  openRunning();
});

const runningModule = { openRunning, closeRunning, isRunningOpen, isRunningPopOpen, openRunningPop, closeRunningPop,
  toggleRunningPop, isActivityShown, setNewCount, refreshNew, refresh, groupRecords, mergeRecords, follow };
if (typeof window !== 'undefined') {
  window.runningModule = runningModule;
  _start();
}
export default runningModule;
