/** Tasks window (lists, tasks, notes; optional TickTick integration sync); not Automations. Public: openTodos(),
 * closeTodos(), isTodosOpen(), openTodo(id); listens for `outis:open-todo` ({detail:{id}}) and
 * `outis:todos-changed`. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { buildToolWindow, closeToolWindow, settleClosingWindow, isClosingWindow } from '../ui/window/shell.js';
import { bindMenuDismiss, dismissOrRemove } from '../ui/window/escMenuStack.js';
import { isMinimized as modalIsMinimized, restore as modalRestore } from '../ui/window/modalManager.js';
import * as api from './api.js';
import { registerToastReplay } from '../ui/widgets/toastCenter.js';
import { renderLoading, renderError, emptyState, errorText, errorHtml } from '../ui/widgets/panelStates.js';
import { fitTabRow } from '../ui/widgets/libraryChrome.js';
import {
  esc, icon, localDay, addDays, dayHeading, dueChip, listDay, repeatLabel, relTime, hexColor, utcDate, SMART_LISTS,
  timeInputValue, whenPhrase, PRIORITIES, LIST_ICONS,
} from './util.js';
import { renderDetail, renderComments, wireDetail } from './detail.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { wireQuickAdd } from './quickAdd.js';
import * as entApi from '../entities/api.js';
import { mountEntityChips, attachEntityPicker, portalZ } from '../entities/chips.js';
import { registerContextMenu } from '../ui/widgets/contextMenu.js';
import { calendarModule } from '../ui/boot/lazyModules.js';
import { registerView, pushView } from '../ui/window/viewHistory.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { liveWindow } from '../ui/window/liveWindow.js';
import { typingIn, subscribe as liveSubscribe, touches as liveTouches } from '../ui/live.js';
import { trackWork } from '../ui/widgets/statusChip.js';
import { isPhone } from '../ui/boot/viewport.js';
import { placeNear } from '../ui/widgets/placement.js';
import { debounce } from '../ui/widgets/timing.js';
import Storage from '../ui/boot/storage.js';
import { dateField } from '../ui/widgets/dateField.js';
import { mountComingUp } from './comingUp.js';
import { boardHtml, wireBoardDrag, openLaneAdd, laneAddState } from './board.js';
import { renderWikiView, wikiViewClick, openWikiPage } from './wikiView.js';
import { GROUPS, dueBucket } from './board.js';
import { viewOptions, setViewOptions, sortItems, groupItems, viewOptionsMenu, viewOptionsText } from './listView.js';
import { createSelection } from './multiSelect.js';
import { filterNavHtml, editFilter, describeFilter } from './taskFilters.js';
import { mountPlanDay } from './planDay.js';
import { ganttHtml, wireGantt, scrollToToday } from './gantt.js';
import { duplicateTask } from './detail.js';
import { openTemplateMenu, saveListTemplate } from './templates.js';
import { renderStats } from './stats.js';

const S = {
  view: 'today',
  listId: null,
  q: '',
  lists: [],
  items: [],
  counts: {},
  selectedId: null,
  selected: null,
  status: null,
  folders: [],
  tags: [],
  tag: null,
  columns: [],
  entity: null,
  entityIds: null,
  collapsed: new Set(_loadCollapsed()),
  showArchived: false,
  boardViews: new Set(Storage.getJSON('todos-board-views', [])),
  done: { open: false, items: [] },
  filters: [],
  filterId: null,
  closed: [],  // done + Won't do tasks of the scope (board grouped by status)
  groupBy: Storage.getJSON('todos-board-group', {}) || {},
  timelineViews: new Set(Storage.getJSON('todos-timeline-views', [])),
  projects: null,
};

function _loadCollapsed() {
  return Storage.getJSON('todos-collapsed-folders', []);
}
function _saveCollapsed() {
  Storage.setJSON('todos-collapsed-folders', [...S.collapsed]);
}

let _open = false;
let _win = null;
let _escSync = null;  // detail pane Escape layer
let _observer = null;
let _reloadTimer = null;
let _syncWork = null;
let _loadSeq = 0;
let _coming = null;
let _boardDrag = null;
let _renderLater = false;
let _sel = null;
let _plan = null;
let _gantt = null;
const COMING_VIEWS = new Set(['today', 'tomorrow', 'upcoming']);

function $(sel) { return document.querySelector(`#todos-modal ${sel}`); }

const VIEW_KEY = 'tasks';
let _opening = false;
let _rootNav = null;
function _navState() {
  if (_isCal()) return { v: 'calendar' };
  const st = { v: S.view };
  if (S.view === 'list') st.list = S.listId;
  if (S.view === 'tag') st.tag = S.tag;
  if (S.view === 'filter') st.filter = S.filterId;
  if (S.selectedId) st.task = S.selectedId;
  return st;
}
function _navPush() { if (_open && !_opening) pushView(VIEW_KEY, _navState()); }

async function _restoreNav(state) {
  if (!document.getElementById('todos-modal') || !_open) return false;
  const st = state || _rootNav || { v: 'today' };
  if (st.v === 'calendar') {
    if (!_isCal()) { S.view = 'calendar'; S.listId = null; _renderNav(); _applyView({ preserveFocus: true }); }
    return (await calendarModule.showCalendarState(st)) !== false;
  }
  if (st.v === 'list' && !S.lists.some(l => l.id === st.list)) return false;
  if (st.v === 'filter' && !S.filters.some(f => f.id === st.filter)) return false;
  let item = null;
  if (st.task) { try { item = await api.item(st.task); } catch (_) { return false; } }
  const same = S.view === st.v && (S.listId || null) === (st.list || null) && (S.tag || null) === (st.tag || null)
    && (S.filterId || null) === (st.filter || null);
  if (!same) {
    S.view = st.v; S.listId = st.list || null; S.tag = st.tag || null; S.filterId = st.filter || null;
    _renderNav(); _applyView(); _closeDetail(); S.items = [];
    await _loadItems();
  }
  if (item) await _select(item.id, item);
  else _closeDetail();
  return true;
}
registerView(VIEW_KEY, _restoreNav);
function _err(e) { uiModule.showToast(errorText(e, 'That did not go through.'), 3000); }


export function isTodosOpen() {
  return isWindowShown(document.getElementById('todos-modal')) && !isClosingWindow('todos-modal');
}

const LAST_VIEW_KEY = 'todos-last-view';
function _isCal() { return S.view === 'calendar'; }
function _rememberView() {
  Storage.set(LAST_VIEW_KEY, _isCal() ? 'calendar' : '');
}
function _lastViewWasCalendar() {
  return Storage.get(LAST_VIEW_KEY) === 'calendar';
}

/** Show current view: Calendar or task list + detail. */
function _applyView(opts = {}) {
  const modal = document.getElementById('todos-modal');
  if (!modal) return;
  const cal = _isCal();
  modal.querySelector('.todos-layout')?.classList.toggle('is-calendar', cal);
  const main = modal.querySelector('.todos-main');
  const host = modal.querySelector('#todos-cal');
  if (main) main.hidden = cal;
  if (host) host.hidden = !cal;
  if (cal) {
    _closeDetail();
    Promise.resolve(calendarModule.mountCalendarView(host, { preserveFocus: !!opts.preserveFocus })).catch(() => {});
  } else {
    calendarModule.unmountCalendarView();
  }
  _rememberView();
  try { if (_open) window.appFocus?.setFocus?.(window.appFocus.paneFor(modal)); } catch (_) {}
}

const LAYOUT_VIEWS = { board: 'board', matrix: 'matrix', gantt: 'timeline', timeline: 'timeline', list: 'list' };

async function _setLayout(layout) {
  if (!_boardAllowed()) {
    S.view = 'today'; S.listId = null;
    _renderNav(); _applyView(); _navPush();
    await _loadItems();
  }
  if (layout === 'matrix') {
    S.groupBy = { ...S.groupBy, [_boardKey()]: 'matrix' };
    Storage.setJSON('todos-board-group', S.groupBy);
  }
  if ((layout === 'board' || layout === 'matrix') && !_isBoard()) await _toggleBoard();
  else if (layout === 'timeline' && !_isTimeline()) await _toggleTimeline();
  else if (layout === 'list' && _isBoard()) await _toggleBoard();
  else if (layout === 'list' && _isTimeline()) await _toggleTimeline();
  else await _loadItems();
}

export async function openTodos(opts = {}) {
  if (opts.filter) {
    const id = String(opts.filter);
    await openTodos({ view: 'today' });
    S.view = 'filter'; S.filterId = id; S.listId = null; S.tag = null;
    _renderNav(); _applyView(); _closeDetail(); S.items = [];
    await _loadItems();
    _navPush();
    return;
  }
  if (LAYOUT_VIEWS[opts.view]) {
    await openTodos({ ...opts, view: 'today' });
    await _setLayout(LAYOUT_VIEWS[opts.view]);
    return;
  }
  if (opts.view === 'coming_up') {
    const built = !!document.getElementById('todos-modal');
    if (!COMING_VIEWS.has(S.view) || _isCal() || !built) { S.view = 'today'; S.listId = null; }
    S.q = '';
    await openTodos({ ...opts, view: 'today' });
    if (built) {
      const search = $('#todos-search');
      if (search) search.value = '';
      _renderNav(); _applyView(); await _loadItems();
    }
    await _coming?.reveal();
    return;
  }
  const wantCal = opts.view === 'calendar' || (!opts.view && !opts.id && _lastViewWasCalendar());
  settleClosingWindow('todos-modal');
  if (document.getElementById('todos-modal')) {
    if (modalIsMinimized('todos-modal')) modalRestore('todos-modal');
    document.getElementById('todos-modal')?.classList.remove('hidden');
    if (opts.view === 'calendar') {
      const was = _isCal();
      S.view = 'calendar'; S.listId = null;
      _renderNav();
      _applyView({ preserveFocus: opts.preserveFocus });
      if (!was) _navPush();
    }
    if (opts.id) await openTodo(opts.id);
    return;
  }
  _open = true;
  _opening = true; _rootNav = null;
  if (wantCal) { S.view = 'calendar'; S.listId = null; }
  else if (_isCal()) S.view = 'today';
  _win = buildToolWindow({
    id: 'todos-modal', titleId: 'todos-modal-title', closeId: 'todos-close',
    title: 'Tasks', icon: icon('tasks', 14), gear: 'notifications#set-notify-sources-card', contentClass: 'todos-modal-content',
    headerExtras: `<span class="todos-sync" id="todos-sync" aria-live="polite"></span>
        <button type="button" class="memory-toolbar-btn" id="todos-sync-now" title="Sync with TickTick now" aria-label="Sync now">${icon('sync', 11)}<span>Sync</span></button>`,
    onClose: () => closeTodos(),
    body: `
      <div class="todos-layout">
        <nav class="todos-nav" aria-label="Task lists"></nav>
        <section class="todos-main">
          <div class="todos-toolbar">
            <h5 class="todos-view-title" id="todos-view-title"></h5>
            <span class="todo-meta-icon todos-local-mark" id="todos-local-mark" title="Outis only: this list is not synced to TickTick" aria-label="Outis only" role="img" hidden>${icon('localOnly', 13)}</span>
            <button type="button" class="todo-icon-btn todos-board-toggle" id="todos-board-toggle" aria-pressed="false" title="Board view" aria-label="Board view" hidden>${icon('board', 14)}</button>
            <button type="button" class="todo-icon-btn todos-board-toggle" id="todos-gantt-toggle" aria-pressed="false" title="Timeline view" aria-label="Timeline view" hidden>${icon('gantt', 14)}</button>
            <select class="todo-input todos-group-select" id="todos-group" aria-label="Group the board by" title="Group the board by" hidden></select>
            <button type="button" class="todo-icon-btn" id="todos-view-opts" title="Sort and group" aria-label="Sort and group" aria-haspopup="menu" hidden>${icon('viewOpts', 14)}</button>
            <button type="button" class="todo-icon-btn todos-board-toggle" id="todos-select-toggle" aria-pressed="false" title="Select tasks" aria-label="Select tasks" hidden>${icon('select', 14)}</button>
            <button type="button" class="memory-toolbar-btn" id="todos-plan-btn" title="Ask the assistant to order today's and overdue tasks (a draft: nothing changes until you apply it)" hidden>${icon('plan', 12)}<span>Plan my day</span></button>
            <span class="todos-entity-filter" id="todos-entity-filter"></span>
            <label class="todos-search">${icon('search', 12)}<input id="todos-search" type="search" placeholder="Search" aria-label="Search tasks"></label>
          </div>
          <div class="todos-banner" id="todos-banner" hidden></div>
          <div class="todos-select-bar" id="todos-select-bar" role="toolbar" aria-label="Selected tasks" hidden></div>
          <section id="todos-plan" aria-label="Plan my day" hidden></section>
          <section id="todos-coming" aria-label="Coming up" hidden></section>
          <form class="todos-quickadd" id="todos-quickadd" autocomplete="off">
            <span class="todos-quickadd-plus" aria-hidden="true">${icon('plus', 13)}</span>
            <input id="todos-quickadd-title" class="todos-quickadd-input" placeholder="Add a task" aria-label="New task title">
            <span class="todos-quickadd-chip" id="todos-quickadd-chip" hidden></span>
            <input id="todos-quickadd-due" type="date" class="todos-quickadd-date" aria-label="Due date (optional)">
            <button type="button" class="todo-icon-btn todos-quickadd-template" id="todos-quickadd-template" title="New from template" aria-label="New from template" aria-haspopup="menu">${icon('layout-template', 13)}</button>
          </form>
          <div class="todos-items" id="todos-items" role="list"></div>
        </section>
        <section class="todos-cal" id="todos-cal" aria-label="Calendar" hidden></section>
        <aside class="todos-detail" id="todos-detail" hidden aria-label="Task details"></aside>
      </div>`,
  });
  const modal = _win.modal;
  dateField(modal.querySelector('#todos-quickadd-due'));
  _escSync = _win.escapeLayer(() => _open && !!S.selectedId, () => { _closeDetail(); _navPush(); });
  if (!_sel) {
    _sel = createSelection({
      bar: () => $('#todos-select-bar'),
      order: () => [...document.querySelectorAll('#todos-modal #todos-items .todo-row[data-id]')].map(r => r.dataset.id),
      lists: () => S.lists,
      tags: () => [...new Set([..._knownTags(), ...S.tags.map(t => t.name)])].sort(),
      changed: () => _reloadSoon(0),
      ui: uiModule,
      error: (e) => _err(e),
      render: () => _renderItems(),
    });
  }
  _wire(modal);
  _coming = mountComingUp(modal.querySelector('#todos-coming'), { shown: () => COMING_VIEWS.has(S.view) && !S.q && !S.entity });
  _plan = mountPlanDay(modal.querySelector('#todos-plan'), {
    ui: uiModule, error: (e) => _err(e), changed: () => _reloadSoon(0), openTask: (id) => _select(id),
  });
  _renderEntityFilter();
  _renderNav();
  _applyView({ preserveFocus: opts.preserveFocus });
  _observer = new MutationObserver(() => { if (!document.getElementById('todos-modal')) _teardown(); });
  _observer.observe(document.body, { childList: true });
  _syncEscLayer();
  try {
    await Promise.all([_loadStatus(), _loadLists()]);
    await _loadItems();
    if (opts.id) await openTodo(opts.id);
  } finally {
    _opening = false;
    _rootNav = _navState();
  }
  if (!opts.id && !_isCal() && !isPhone()) setTimeout(() => $('#todos-quickadd-title')?.focus({ preventScroll: true }), 50);
}

// Escape closes detail pane first
function _syncEscLayer() {
  _escSync?.();
}

function _teardown() {
  _open = false;
  calendarModule.unmountCalendarView();
  _coming?.destroy(); _coming = null;
  _plan = null; _sel?.reset(); S.projects = null;
  if (_observer) { _observer.disconnect(); _observer = null; }
  if (_escSync) { _escSync.drop(); _escSync = null; }
  _syncBusy(false);
  clearTimeout(_reloadTimer); _reloadTimer = null;
  S.selectedId = null; S.selected = null;
  S.entity = null; S.entityIds = null;
  document.querySelectorAll('.todo-menu, .entity-picker-menu').forEach(m => dismissOrRemove(m));
}

export function closeTodos() {
  const modal = document.getElementById('todos-modal');
  _teardown();
  _win = null;
  if (!modal) return;
  if (!closeToolWindow(modal)) modal.remove();
}

/** Open panel at one task (#todo- links, calendar clicks). */
export async function openTodo(id) {
  if (!id) return;
  settleClosingWindow('todos-modal');
  if (!document.getElementById('todos-modal')) { await openTodos({ id }); return; }
  let item;
  try { item = await api.item(id); } catch (e) { _err(e); return; }
  if (_isCal() || !S.items.some(i => i.id === id)) {
    S.view = 'list'; S.listId = item.list_id; S.q = '';
    const search = $('#todos-search'); if (search) search.value = '';
    _renderNav();
    _applyView();
    await _loadItems();
  }
  _select(id, item);
}


async function _loadStatus() {
  try { S.status = await api.syncStatus(); } catch (_) { S.status = null; }
  _renderSync();
}

async function _loadLists() {
  let failed = null;
  const [lists, folders, tags, filters] = await Promise.all([
    api.lists({ includeClosed: true }).catch(e => { failed = e; return null; }),
    api.folders().catch(() => null),
    api.tags().catch(() => null),
    api.filters().catch(() => null),
  ]);
  if (filters) S.filters = filters;
  if (failed) console.warn('[tasks] lists not loaded', failed);
  S.listsError = !!failed && !S.lists.length;
  if (failed && S.lists.length) _err(failed);
  if (lists) S.lists = lists;
  if (folders) S.folders = folders;
  if (tags) S.tags = tags;
  _renderNav();
  _loadCounts();
}

const TODAY_SHARE_MS = 2000;
let _todayLoad = null;

async function _loadCounts() {
  try {
    const recent = _todayLoad && Date.now() - _todayLoad.at < TODAY_SHARE_MS ? _todayLoad.p : null;
    _todayLoad = null;
    const today = await (recent || api.items({ view: 'today' }));
    S.counts.today = today.length;
  } catch (_) {}
  const el = $('.todos-nav [data-smart="today"] .todos-nav-count');
  if (el) el.textContent = S.counts.today ? String(S.counts.today) : '';
}

function _query() {
  const smart = SMART_LISTS.find(s => s.id === S.view);
  if (S.view === 'list') return { view: 'list', list_id: S.listId, q: S.q };
  if (S.view === 'tag') return { view: 'all', q: S.q };
  if (S.view === 'filter') return { view: 'filter', filter_id: S.filterId, q: S.q };
  return { view: smart ? smart.view : 'today', q: S.q, days: S.view === 'upcoming' ? 7 : undefined };
}

async function _loadItems() {
  if (_isCal()) return;
  _coming?.sync();
  const seq = ++_loadSeq;
  const box = $('#todos-items');
  if (S.view === 'wiki') {
    S.items = [];
    _renderChrome();
    if (box && !box.querySelector('.todo-wiki-page')) renderLoading(box, 'Reading the wiki…');
    if (box) await renderWikiView(box, _wikiCtx());
    return;
  }
  if (S.view === 'stats') {
    S.items = [];
    _renderChrome();
    if (box && !box.querySelector('.todo-stats')) renderLoading(box, 'Counting…');
    if (box) await renderStats(box, { openList: (id) => _openList(id) });
    return;
  }
  if (box && !S.items.length) renderLoading(box, 'Loading…');
  try {
    const list = _currentList();
    const q = _query();
    const req = api.items(q);
    _todayLoad = (q.view === 'today' && !q.q && !q.days && !S.entityIds && S.view !== 'tag')
      ? { p: req, at: Date.now() } : null;
    const listBoard = !!(list && list.view_mode === 'kanban' && list.kind !== 'note');
    const statusBoard = _isBoard() && _groupMode() === 'status';  // To do / Won't do / Done lanes
    const [items, columns, done] = await Promise.all([
      req,
      listBoard ? api.columns(list.id).catch(() => []) : Promise.resolve([]),
      listBoard || statusBoard ? api.items({ view: 'completed', list_id: list?.id, limit: DONE_LANE_MAX }).catch(() => []) : Promise.resolve([]),
    ]);
    if (seq !== _loadSeq) return;
    S.columns = columns;
    S.done.items = done.filter(i => i.status === 'done' && i.kind !== 'note');
    S.closed = done.filter(i => i.kind !== 'note');
    S.items = S.view === 'tag'
      ? items.filter(i => (i.tags || []).some(t => String(t).toLowerCase() === String(S.tag).toLowerCase()))
      : items;
    if (S.entityIds) S.items = S.items.filter(i => S.entityIds.has(i.id));
    _sel?.keep(S.items.map(i => i.id));
  } catch (e) {
    if (seq !== _loadSeq) return;
    S.items = [];
    if (box) renderError(box, { text: 'Tasks could not be loaded.', error: e, onRetry: () => _loadItems() });
    return;
  }
  _renderItems();
}

const DONE_LANE_MAX = 30;

function _wikiCtx() {
  return { q: S.q, openTask: (id) => openTodo(id), refresh: () => { if (S.view === 'wiki') _loadItems(); } };
}

function _reloadSoon(delay = 300) {
  clearTimeout(_reloadTimer);
  _reloadTimer = setTimeout(async () => {
    await Promise.all([_loadItems(), _loadLists()]);
  }, delay);
}


function _renderSync() {
  const el = $('#todos-sync');
  const btn = $('#todos-sync-now');
  const banner = $('#todos-banner');
  if (!el) return;
  const st = S.status;
  if (!st || !st.configured) {
    el.textContent = '';
    el.title = '';
    if (btn) btn.hidden = true;
    if (banner) { banner.hidden = true; banner.innerHTML = ''; }
    _syncBusy(false);
    return;
  }
  if (btn) btn.hidden = false;
  _syncBusy(!!st.syncing || _syncClicked);
  if (banner) { banner.hidden = !st.last_error; banner.innerHTML = st.last_error ? `${icon('warn', 12)}<span>Sync problem: ${esc(st.last_error)}</span>` : ''; }
  el.textContent = st.last_error ? 'Sync error' : `Synced ${relTime(st.last_pull_at)}`;
  el.classList.toggle('error', !!st.last_error);
  el.title = st.last_pull_at ? fmtDateTime(utcDate(st.last_pull_at)) : '';
}

let _syncClicked = false;
function _syncBusy(on) {
  const btn = $('#todos-sync-now');
  if (btn) {
    btn.disabled = on;
    btn.setAttribute('aria-busy', on ? 'true' : 'false');
    const label = btn.querySelector('span');
    if (label) label.textContent = on ? 'Syncing…' : 'Sync';
  }
  if (on && btn && !_syncWork && S.status?.status_key) _syncWork = trackWork(btn, { key: S.status.status_key, kind: 'ticktick_sync' });
  if (!on && _syncWork) { _syncWork(); _syncWork = null; }
}

function _listMark(l, size = 12) {
  const color = hexColor(l.color);
  if (l.icon && LIST_ICONS.includes(l.icon)) {
    return `<span class="todos-list-icon"${color ? ` style="color:${color}"` : ''}>${icon(l.icon, size)}</span>`;
  }
  return `<span class="todos-dot" style="${color ? `background:${color}` : ''}"></span>`;
}

function _listRowHtml(l) {
  return `<div class="todos-nav-item todos-nav-list${S.view === 'list' && S.listId === l.id ? ' active' : ''}${l.closed ? ' closed' : ''}" data-list="${esc(l.id)}" role="button" tabindex="0" draggable="${l.closed ? 'false' : 'true'}">
      ${_listMark(l)}
      ${l.kind === 'note' ? icon('note', 12) : ''}
      <span class="todos-nav-label">${esc(l.name)}</span>
      ${_localMark(l)}
      <span class="todos-nav-count">${l.open_count || ''}</span>
      <button type="button" class="todo-icon-btn todos-nav-more" data-act="list-menu" title="More actions" aria-label="More actions">${icon('more', 12)}</button>
    </div>`;
}

function _renderNav() {
  const nav = $('.todos-nav');
  if (!nav) return;
  const smart = SMART_LISTS.map(s => `
    <button type="button" class="todos-nav-item${S.view === s.id ? ' active' : ''}" data-smart="${s.id}">
      ${icon(s.icon, 13)}<span class="todos-nav-label">${esc(s.label)}</span>
      <span class="todos-nav-count">${s.id === 'today' && S.counts.today ? S.counts.today : ''}</span>
    </button>`).join('');
  const own = S.lists.filter(l => !l.is_inbox && !l.closed);
  const archived = S.lists.filter(l => !l.is_inbox && l.closed);
  const folderIds = new Set(S.folders.map(f => f.id));
  const loose = own.filter(l => !l.folder_id || !folderIds.has(l.folder_id)).map(_listRowHtml).join('');
  const folders = S.folders.map(f => {
    const inside = own.filter(l => l.folder_id === f.id);
    const collapsed = S.collapsed.has(f.id);
    return `<div class="todos-folder${collapsed ? ' collapsed' : ''}" data-folder="${esc(f.id)}">
      <div class="todos-nav-item todos-folder-head" data-act="folder-toggle" role="button" tabindex="0" aria-expanded="${collapsed ? 'false' : 'true'}">
        ${icon(collapsed ? 'right' : 'down', 11)}${icon('folder', 12)}<span class="todos-nav-label">${esc(f.name)}</span>
        <span class="todos-nav-count">${inside.reduce((n, l) => n + (l.open_count || 0), 0) || ''}</span>
        <button type="button" class="todo-icon-btn todos-nav-more" data-act="folder-menu" title="More actions" aria-label="More actions">${icon('more', 12)}</button>
      </div>
      ${collapsed ? '' : `<div class="todos-folder-lists">${inside.map(_listRowHtml).join('') || '<div class="todos-nav-empty">Empty folder</div>'}</div>`}
    </div>`;
  }).join('');
  const tags = S.tags.map(t => `
    <button type="button" class="todos-nav-item${S.view === 'tag' && S.tag === t.name ? ' active' : ''}" data-tag="${esc(t.name)}">
      ${icon('tag', 12)}<span class="todos-nav-label">${esc(t.label || t.name)}</span>
      <span class="todos-nav-count">${t.open_count || ''}</span>
    </button>`).join('');
  const calItem = `<button type="button" class="todos-nav-item${_isCal() ? ' active' : ''}" data-smart="calendar">
      ${icon('calendar', 13)}<span class="todos-nav-label">Calendar</span><span class="todos-nav-count"></span>
    </button>`;
  const statsItem = `<button type="button" class="todos-nav-item${S.view === 'stats' ? ' active' : ''}" data-smart="stats" title="Completions per day, streaks and open tasks per list">
      ${icon('chart-column', 13)}<span class="todos-nav-label">Stats</span><span class="todos-nav-count"></span>
    </button>`;
  nav.innerHTML = `<div class="todos-nav-group">${calItem}${smart}${statsItem}</div>
    <div class="todos-nav-head"><span>Lists</span>
      <button type="button" class="todo-icon-btn" data-act="new-folder" title="New folder" aria-label="New folder">${icon('folderPlus', 11)}</button>
      <button type="button" class="todo-icon-btn" data-act="new-list" title="New list" aria-label="New list">${icon('plus', 11)}</button>
    </div>
    <div class="todos-nav-group">${loose}${folders}${S.listsError ? errorHtml({ text: "Couldn't load your lists.", compact: true, action: { label: 'Retry', data: { act: 'lists-retry' } } })
      : (!own.length && !S.folders.length ? '<div class="todos-nav-empty">No lists yet</div>' : '')}</div>
    <button type="button" class="todos-nav-item todos-nav-new" data-act="new-list">${icon('plus', 12)}<span>New list</span></button>
    ${archived.length ? `<div class="todos-folder todos-archived${S.showArchived ? '' : ' collapsed'}">
      <div class="todos-nav-item todos-folder-head" data-act="archived-toggle" role="button" tabindex="0" aria-expanded="${S.showArchived ? 'true' : 'false'}">
        ${icon(S.showArchived ? 'down' : 'right', 11)}${icon('archive', 12)}<span class="todos-nav-label">Archived</span>
        <span class="todos-nav-count">${archived.length}</span>
      </div>
      ${S.showArchived ? `<div class="todos-folder-lists">${archived.map(_listRowHtml).join('')}</div>` : ''}
    </div>` : ''}
    ${tags ? `<div class="todos-nav-head"><span>Tags</span></div><div class="todos-nav-group">${tags}</div>` : ''}
    ${filterNavHtml(S.filters, S.view === 'filter' ? S.filterId : null)}
    <button type="button" class="todos-nav-item todos-nav-new" data-act="task-runs" title="Task changes made by background jobs, with Undo">${icon('list', 12)}<span>Recent changes</span></button>`;
}


function _baseViewTitle() {
  if (S.view === 'list') return S.lists.find(l => l.id === S.listId)?.name || 'List';
  if (S.view === 'tag') return `#${S.tag}`;
  if (S.view === 'filter') return S.filters.find(f => f.id === S.filterId)?.name || 'Filter';
  if (S.view === 'stats') return 'Stats';
  return SMART_LISTS.find(s => s.id === S.view)?.label || 'Tasks';
}

function _viewTitle() {
  return S.entity ? `${_baseViewTitle()} · ${S.entity.name}` : _baseViewTitle();
}


function _renderEntityFilter() {
  const box = $('#todos-entity-filter');
  if (!box) return;
  box.innerHTML = S.entity
    ? `<span class="todo-chip" title="Showing tasks linked to ${esc(S.entity.name)}">${icon('entities', 11)}<span>${esc(S.entity.name)}</span>
        <button type="button" data-act="entity-clear" aria-label="Show all tasks again">${icon('x', 9)}</button></span>`
    : `<button type="button" class="todo-icon-btn" data-act="entity-filter" title="Only tasks linked to an entity" aria-label="Filter by entity">${icon('entities', 13)}</button>`;
}

async function _setEntityFilter(entity) {
  S.entity = entity ? { id: entity.id, name: entity.name } : null;
  S.entityIds = null;
  if (S.entity) {
    try {
      const links = await entApi.links(S.entity.id);
      S.entityIds = new Set(links.filter(l => l.target_type === 'task').map(l => l.target_id));
    } catch (e) { _err(e); S.entity = null; }
  }
  _renderEntityFilter();
  S.items = [];
  await _loadItems();
}

function _entityFilterMenu(anchor) {
  document.querySelectorAll('.todo-menu').forEach(m => dismissOrRemove(m));
  const menu = document.createElement('div');
  menu.className = 'todo-menu';
  menu.style.zIndex = portalZ();
  menu.innerHTML = `<div class="todo-menu-sep">Only tasks linked to…</div>
    <input class="todo-input" placeholder="Search entities" aria-label="Entity to filter by" style="margin:4px">`;
  document.body.appendChild(menu);
  const r = anchor.getBoundingClientRect();
  placeNear(r, menu, { dx: -100, capHeight: 'viewport' });
  const close = bindMenuDismiss(menu, () => menu.remove(),
    (e) => !menu.contains(e.target) && e.target !== anchor && !e.target.closest('.entity-picker-menu'));
  const input = menu.querySelector('input');
  attachEntityPicker(input, { allowCreate: false, onPick: async (ent) => { close(); await _setEntityFilter(ent); } });
  setTimeout(() => input.focus(), 0);
}

function _currentList() {
  if (S.view === 'list') return S.lists.find(l => l.id === S.listId) || null;
  return null;
}

const NO_BOARD_VIEWS = new Set(['completed', 'wont_do', 'wiki', 'notes', 'calendar', 'stats']);
function _boardKey() {
  if (S.view === 'list') return `list:${S.listId}`;
  return S.view === 'tag' ? `tag:${S.tag}` : S.view === 'filter' ? `filter:${S.filterId}` : S.view;
}
function _boardAllowed() {
  if (_isCal() || NO_BOARD_VIEWS.has(S.view)) return false;
  const l = _currentList();
  return S.view !== 'list' || !!(l && l.kind !== 'note');
}
function _isBoard() {
  if (!_boardAllowed()) return false;
  const l = _currentList();
  return l ? l.view_mode === 'kanban' : S.boardViews.has(_boardKey()) && !S.timelineViews.has(_boardKey());
}

function _isTimeline() {
  if (!_boardAllowed()) return false;
  const l = _currentList();
  return l ? l.view_mode === 'timeline' : S.timelineViews.has(_boardKey());
}

async function _toggleTimeline() {
  if (!_boardAllowed()) return;
  const l = _currentList();
  const on = !_isTimeline();
  if (l) {
    const mode = on ? 'timeline' : 'list';
    try { await api.updateList(l.id, { view_mode: mode }); } catch (e) { _err(e); return; }
    l.view_mode = mode;
  } else {
    if (on) { S.timelineViews.add(_boardKey()); S.boardViews.delete(_boardKey()); } else S.timelineViews.delete(_boardKey());
    Storage.setJSON('todos-timeline-views', [...S.timelineViews]);
    Storage.setJSON('todos-board-views', [...S.boardViews]);
  }
  _sel?.clear();
  await _loadItems();
  if (l) _loadLists();
}

function _groupMode() {
  const saved = S.groupBy[_boardKey()];
  const list = _currentList();
  if (saved && GROUPS.some(([k]) => k === saved) && (saved !== 'section' || list)) return saved;
  return list ? 'section' : 'list';
}

function _setGroupMode(mode) {
  S.groupBy = { ...S.groupBy, [_boardKey()]: mode };
  Storage.setJSON('todos-board-group', S.groupBy);
  _loadItems();
}

function _listKey() { return _boardKey(); }

async function _toggleBoard() {
  if (!_boardAllowed()) return;
  const l = _currentList();
  const on = !_isBoard();
  if (l) {
    try { await api.updateList(l.id, { view_mode: on ? 'kanban' : 'list' }); } catch (e) { _err(e); return; }
    l.view_mode = on ? 'kanban' : 'list';
  } else {
    if (on) { S.boardViews.add(_boardKey()); S.timelineViews.delete(_boardKey()); } else S.boardViews.delete(_boardKey());
    Storage.setJSON('todos-board-views', [...S.boardViews]);
    Storage.setJSON('todos-timeline-views', [...S.timelineViews]);
  }
  _sel?.clear();
  await _loadItems();
  if (l) _loadLists();
}

function _localMark(l) {
  return l && l.local_only && S.status?.configured
    ? `<span class="todo-meta-icon todos-local-mark" title="Outis only: this list is not synced to TickTick" role="img" aria-label="Outis only">${icon('localOnly', 11)}</span>` : '';
}

function _sortedColumns() {
  return [...S.columns].sort((a, b) => a.sort_order - b.sort_order);
}

async function _addSection() {
  const list = _currentList();
  if (!list) return;
  const name = await uiModule.styledPrompt('Section name', { title: 'Add section', confirmText: 'Add' });
  if (!name || !name.trim()) return;
  try { await api.createColumn(list.id, name.trim()); } catch (e) { _err(e); }
  _reloadSoon(0);
}

function _laneMenu(anchor, columnId) {
  document.querySelectorAll('.todo-menu').forEach(m => dismissOrRemove(m));
  const list = _currentList();
  const lanes = _sortedColumns();
  const idx = lanes.findIndex(c => c.id === columnId);
  const col = lanes[idx];
  if (!list || !col) return;
  const menu = document.createElement('div');
  menu.className = 'todo-menu';
  menu.setAttribute('role', 'menu');
  const lockedTitle = 'TickTick can\'t delete synced sections through its API: delete it in TickTick and the next sync removes it here';
  menu.innerHTML = `
    <button type="button" role="menuitem" data-m="rename">Rename</button>
    <button type="button" role="menuitem" data-m="left"${idx <= 0 ? ' disabled' : ''}>Move left</button>
    <button type="button" role="menuitem" data-m="right"${idx >= lanes.length - 1 ? ' disabled' : ''}>Move right</button>
    <button type="button" role="menuitem" data-m="delete" class="danger"${col.synced ? ` disabled title="${esc(lockedTitle)}"` : ''}>Delete section</button>`;
  document.body.appendChild(menu);
  menu.style.zIndex = portalZ();
  const r = anchor.getBoundingClientRect();
  placeNear(r, menu, { capHeight: 'viewport' });
  const close = () => dismissOrRemove(menu);
  bindMenuDismiss(menu, () => menu.remove(), (e) => !menu.contains(e.target) && e.target !== anchor);
  menu.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-m]');
    if (!btn || btn.disabled) return;
    const act = btn.dataset.m;
    close();
    try {
      if (act === 'rename') {
        const name = await uiModule.styledPrompt('Rename section', { title: 'Rename', defaultValue: col.name, confirmText: 'Save' });
        if (name && name.trim() && name.trim() !== col.name) await api.renameColumn(col.id, name.trim());
      } else if (act === 'left' || act === 'right') {
        const ids = lanes.map(c => c.id);
        const to = idx + (act === 'left' ? -1 : 1);
        [ids[idx], ids[to]] = [ids[to], ids[idx]];
        await api.orderColumns(list.id, ids);
      } else if (act === 'delete') {
        const out = await api.deleteColumn(col.id);
        uiModule.undoToastFor(`Deleted section "${col.name}"`, async () => {
            try {
              await api.restoreColumn(out?.undo);
              uiModule.showToast('Restored');
            } catch (err) { _err(err); }
            _reloadSoon(0);
          }, {
          replay: out?.undo ? { kind: 'todo-column-restore', args: { undo: out.undo } } : undefined,
        });
      }
    } catch (err) { _err(err); }
    _reloadSoon(0);
  });
}

function _isNotesView() {
  const l = _currentList();
  return S.view === 'notes' || (l && l.kind === 'note');
}

function _ordered(items) {
  const byId = new Map(items.map(i => [i.id, i]));
  const kids = new Map();
  const roots = [];
  items.forEach(i => {
    if (i.parent_id && byId.has(i.parent_id)) {
      if (!kids.has(i.parent_id)) kids.set(i.parent_id, []);
      kids.get(i.parent_id).push(i);
    } else roots.push(i);
  });
  const out = [];
  const walk = (i, depth) => { out.push([i, depth]); (kids.get(i.id) || []).forEach(k => walk(k, Math.min(depth + 1, 3))); };
  roots.forEach(i => walk(i, 0));
  return out;
}

function _rowHtml(item, depth, today) {
  const done = item.status !== 'open';
  const wont = item.status === 'abandoned';  // Won't do
  const due = dueChip(item, today);
  const checks = item.checklist || [];
  const checkDone = checks.filter(c => c.done).length;
  const meta = [];
  if (due) meta.push(`<span class="todo-due${due.overdue ? ' overdue' : ''}${due.today ? ' today' : ''}">${esc(due.label)}</span>`);
  if (item.repeat) meta.push(`<span class="todo-meta-icon" title="${esc(repeatLabel(item.repeat))}">${icon('repeat', 11)}</span>`);
  if ((item.reminders || []).length) meta.push(`<span class="todo-meta-icon" title="Reminder">${icon('bell', 11)}</span>`);
  if (checks.length) meta.push(`<span class="todo-meta-text">${icon('checklist', 11)}${checkDone}/${checks.length}</span>`);
  (item.tags || []).forEach(t => meta.push(`<span class="todo-tag">#${esc(t)}</span>`));
  if (S.view !== 'list' && S.view !== 'inbox' && item.list && S.lists.some(l => !l.is_inbox && !l.closed)) {
    meta.push(`<span class="todo-meta-text todo-list-name">${esc(item.list)}</span>`);
  }
  if (item.wiki?.path) {
    const page = item.wiki.path.replace(/\.md$/i, '');
    meta.push(`<button type="button" class="todo-wiki-badge" data-act="open-wiki" title="From the wiki: ${esc(page)}" aria-label="From the wiki: open ${esc(page)}">${icon('page', 11)}</button>`);
  }
  if (item.mirrored && S.status?.configured) {
    meta.push(`<span class="todo-meta-icon todo-mirror-badge" title="Mirrored to TickTick" role="img" aria-label="Mirrored to TickTick">${icon('link', 11)}</span>`);
  }
  if (item.estimate_minutes) meta.push(`<span class="todo-meta-text" title="Estimate">${icon('estimate', 11)}${esc(_minutes(item.estimate_minutes))}</span>`);
  if (item.project) meta.push(`<span class="todo-meta-text todo-project-chip" title="Project">${icon('folder', 11)}${esc(item.project.name)}</span>`);
  const waiting = (item.blockers || []).filter(b => b.open);
  if (waiting.length) meta.push(`<span class="todo-meta-text todo-blocked-by" title="Waiting for ${esc(waiting.map(b => b.title).join(', '))}">${icon('blocked', 11)}Waiting for ${esc(waiting[0].title)}${waiting.length > 1 ? ` +${waiting.length - 1}` : ''}</span>`);
  const sync = item.sync_error
    ? `<span class="todo-sync-state error" title="Not synced: ${esc(item.sync_error)}">${icon('warn', 11)}</span>`
    : item.sync_pending && S.status && S.status.configured ? '<span class="todo-sync-state pending" title="Waiting to sync"></span>' : '';
  const picking = _sel?.active && !_isBoard() && !_isTimeline();
  const picked = picking && _sel.has(item.id);
  const pick = picking ? `<button type="button" class="todo-select${picked ? ' checked' : ''}" role="checkbox" aria-checked="${picked ? 'true' : 'false'}" data-act="select" aria-label="Select ${esc(item.title)}">${picked ? icon('check', 10) : ''}</button>` : '';
  const pin = item.pinned ? `<span class="todo-meta-icon todo-pin-mark" title="Pinned to the top" role="img" aria-label="Pinned">${icon('pin', 11)}</span>` : '';
  return `<div class="todo-row prio-${esc(item.priority || 'none')}${done ? ' done' : ''}${wont ? ' wont-do' : ''}${S.selectedId === item.id ? ' selected' : ''}${item.conflict ? ' conflict' : ''}${waiting.length ? ' blocked' : ''}${picked ? ' picked' : ''}"
      data-id="${esc(item.id)}" role="listitem" tabindex="0" style="--todo-depth:${depth}">
    ${pick || `<button type="button" class="todo-check${done ? ' checked' : ''}" role="checkbox" aria-checked="${done ? 'true' : 'false'}" data-act="toggle" aria-label="${done ? 'Reopen' : 'Complete'} ${esc(item.title)}"${wont ? ' title="Won\'t do"' : ''}>${done ? icon(wont ? 'x' : 'check', 10) : ''}</button>`}
    <div class="todo-row-main">
      <div class="todo-title">${pin}${esc(item.title)}</div>
      ${meta.length ? `<div class="todo-meta">${meta.join('')}</div>` : ''}
    </div>
    ${sync}
  </div>`;
}

function _minutes(n) {
  const h = Math.floor(n / 60), m = n % 60;
  return [h ? `${h} h` : '', m ? `${m} min` : ''].filter(Boolean).join(' ');
}

function _noteCardHtml(item) {
  const preview = String(item.content || '').trim().slice(0, 280);
  return `<div class="todo-note-card${S.selectedId === item.id ? ' selected' : ''}" data-id="${esc(item.id)}" role="listitem" tabindex="0">
    <div class="todo-note-title">${esc(item.title || 'Untitled')}</div>
    ${preview ? `<div class="todo-note-preview">${esc(preview)}</div>` : ''}
    ${(item.tags || []).length ? `<div class="todo-meta">${item.tags.map(t => `<span class="todo-tag">#${esc(t)}</span>`).join('')}</div>` : ''}
  </div>`;
}

function _renderItems() {
  if (_boardDrag?.dragging() || _gantt?.dragging()) { _renderLater = true; return; }
  _renderLater = false;
  const box = $('#todos-items');
  const active = document.activeElement;
  const focusedId = box && active && box.contains(active) && active.matches('[data-id]') ? active.dataset.id : null;
  _renderItemsInner();
  if (focusedId && box && !box.contains(document.activeElement)) {
    box.querySelector(`[data-id="${CSS.escape(focusedId)}"]`)?.focus({ preventScroll: true });
  }
}

function _renderChrome() {
  const title = $('#todos-view-title');
  if (title) title.textContent = _viewTitle();
  const mark = $('#todos-local-mark');
  if (mark) mark.hidden = !_localMark(_currentList());
  const toggle = $('#todos-board-toggle');
  if (toggle) {
    const on = _isBoard();
    toggle.hidden = !_boardAllowed();
    toggle.setAttribute('aria-pressed', on ? 'true' : 'false');
    toggle.classList.toggle('active', on);
    toggle.title = on ? 'Board view (on): click for the list' : 'Board view';
    toggle.setAttribute('aria-label', 'Board view');
  }
  const gantt = $('#todos-gantt-toggle');
  if (gantt) {
    const on = _isTimeline();
    gantt.hidden = !_boardAllowed();
    gantt.setAttribute('aria-pressed', on ? 'true' : 'false');
    gantt.classList.toggle('active', on);
    gantt.title = on ? 'Timeline view (on): click for the list' : 'Timeline view';
    gantt.setAttribute('aria-label', 'Timeline view');
  }
  const group = $('#todos-group');
  if (group) {
    group.hidden = !_isBoard();
    if (!group.hidden) {
      const mode = _groupMode();
      group.innerHTML = GROUPS.filter(([k]) => k !== 'section' || _currentList())
        .map(([k, l]) => `<option value="${k}"${k === mode ? ' selected' : ''}>${k === 'matrix' ? l : `By ${l.toLowerCase()}`}</option>`).join('');
    }
  }
  const flat = !_isBoard() && !_isTimeline() && !_isNotesView() && S.view !== 'wiki' && S.view !== 'stats';
  const opts = $('#todos-view-opts');
  if (opts) {
    opts.hidden = !flat;
    const vo = viewOptions(_listKey());
    const custom = flat && JSON.stringify(vo) !== '{"sort":"due","group":"auto"}';
    opts.classList.toggle('active', custom);
    opts.title = custom ? `Sort and group: ${viewOptionsText(vo)}` : 'Sort and group';
    opts.setAttribute('aria-label', opts.title);
  }
  const pickBtn = $('#todos-select-toggle');
  if (pickBtn) {
    pickBtn.hidden = !flat;
    pickBtn.setAttribute('aria-pressed', _sel?.mode ? 'true' : 'false');
    pickBtn.classList.toggle('active', !!_sel?.mode);
    pickBtn.title = _sel?.mode ? 'Select tasks (on): click to stop' : 'Select tasks';
  }
  if (!flat && _sel?.active) _sel.reset();
  const plan = $('#todos-plan-btn');
  if (plan) plan.hidden = S.view !== 'today' || !!S.q || !!S.entity;
  if (S.view !== 'today') _plan?.clear();
  const quick = $('#todos-quickadd');
  if (quick) quick.hidden = S.view === 'completed' || S.view === 'wont_do' || S.view === 'wiki' || S.view === 'stats';
  const searchBox = $('.todos-search');
  if (searchBox) searchBox.hidden = S.view === 'stats';
  const entBox = $('#todos-entity-filter');
  if (entBox) entBox.hidden = S.view === 'stats';
  const tplBtn = $('#todos-quickadd-template');
  if (tplBtn) tplBtn.hidden = _isNotesView();
  const qInput = $('#todos-quickadd-title');
  if (qInput) qInput.placeholder = _isNotesView() ? 'Add a note' : (S.view === 'list' ? `Add a task to ${_viewTitle()}` : 'Add a task');
  const qDue = $('#todos-quickadd-due');
  if (qDue) qDue.hidden = _isNotesView();
}

function _renderItemsInner() {
  const box = $('#todos-items');
  _renderChrome();
  if (!box) return;
  const items = S.items;
  if (!items.length && !(_isBoard() && (_currentList() || (_groupMode() === 'status' && S.closed.length)) && !S.q)) {
    const msg = S.q ? 'Nothing matches.' : (S.view === 'today' ? 'Nothing due today.' : S.view === 'completed' ? 'Nothing completed yet.'
      : S.view === 'wont_do' ? 'Nothing marked Won\'t do.'
      : _isNotesView() ? 'No task notes yet.' : 'No tasks here.');
    box.replaceChildren(emptyState({ icon: S.q ? 'search' : 'tasks', text: msg, className: 'todos-empty' }));
    return;
  }
  const today = localDay();
  if (_isNotesView()) {
    const notes = items.filter(i => i.kind === 'note');
    const tasks = items.filter(i => i.kind !== 'note');
    box.innerHTML = (notes.length ? `<div class="todo-note-grid">${notes.map(_noteCardHtml).join('')}</div>` : '')
      + (tasks.length ? `<div class="todo-group todo-note-list-tasks">
        <div class="todo-group-head">Tasks<span class="todo-group-count">${tasks.length}</span></div>
        ${_ordered(tasks).map(([i, d]) => _rowHtml(i, d, today)).join('')}
      </div>` : '');
    return;
  }
  if (_isTimeline()) {
    const scroller = box.querySelector('.todo-gantt-scroll');
    const keep = scroller ? { left: scroller.scrollLeft, top: box.scrollTop } : null;
    box.innerHTML = ganttHtml({ items, lists: S.lists, selectedId: S.selectedId });
    if (keep) { const sc = box.querySelector('.todo-gantt-scroll'); if (sc) sc.scrollLeft = keep.left; box.scrollTop = keep.top; }
    else scrollToToday(box);
    return;
  }
  if (_isBoard()) {
    const list = _currentList();
    const scrollLeft = box.querySelector('.todo-board')?.scrollLeft || 0;
    const adding = laneAddState(box);
    box.innerHTML = boardHtml({
      mode: _groupMode(),
      items, columns: _sortedColumns(), lists: S.lists, closed: S.q ? [] : S.closed,
      done: list && !S.q ? S.done : null,
      rowHtml: _rowHtml, ordered: _ordered, addSection: !!list,
    });
    const board = box.querySelector('.todo-board');
    if (board && scrollLeft) board.scrollLeft = scrollLeft;
    const addBtn = adding && box.querySelector(`.todo-lane[data-lane="${CSS.escape(adding.lane)}"] [data-act="lane-add-task"]`);
    if (addBtn) {
      const lane = addBtn.closest('[data-lane]');
      const form = openLaneAdd(addBtn, (t) => _addInLane(lane, t), { focus: adding.focused });
      form.querySelector('input').value = adding.value;
    }
    return;
  }
  const viewOpts = viewOptions(_listKey());
  const sorted = sortItems(items, viewOpts.sort);
  const chosen = groupItems(sorted, viewOpts.group, { lists: S.lists });
  if (chosen) {
    box.innerHTML = chosen.map(g => `<div class="todo-group">
        <div class="todo-group-head">${esc(g.name)}<span class="todo-group-count">${g.items.length}</span></div>
        ${_ordered(g.items).map(([i, d]) => _rowHtml(i, d, today)).join('')}
      </div>`).join('');
    return;
  }
  if (viewOpts.group === 'auto' && (S.view === 'upcoming' || S.view === 'completed')) {
    const groups = new Map();
    sorted.forEach(i => {
      let key = listDay(i, today);
      if (S.view === 'completed') key = i.completed_at ? localDay(new Date(i.completed_at)) : '';
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(i);
    });
    const keys = [...groups.keys()].sort((a, b) => (a || '9999') < (b || '9999') ? -1 : 1);
    box.innerHTML = keys.map(day => {
      const list = groups.get(day);
      return `
      <div class="todo-group">
        <div class="todo-group-head">${esc(dayHeading(day, today))}<span class="todo-group-count">${list.length}</span></div>
        ${_ordered(list).map(([i, d]) => _rowHtml(i, d, today)).join('')}
      </div>`;
    }).join('');
    return;
  }
  box.innerHTML = _ordered(sorted).map(([i, d]) => _rowHtml(i, d, today)).join('');
}


function _knownTags() {
  const tags = new Set();
  S.items.forEach(i => (i.tags || []).forEach(t => tags.add(t)));
  return [...tags].sort();
}

async function _select(id, item = null) {
  const opening = S.selectedId !== id;
  S.selectedId = id;
  if (opening) _navPush();
  if (!item) {
    try { item = await api.item(id); } catch (e) { _err(e); return; }
  }
  if (S.selectedId !== id) return;
  S.selected = item;
  const pane = $('#todos-detail');
  if (!pane) return;
  _syncEscLayer();
  pane.hidden = false;
  $('.todos-layout')?.classList.add('has-detail');
  let subtasks = S.items.filter(i => i.parent_id === id);
  if (item.kind !== 'note') {
    try {
      const children = await api.subtasks(id);
      if (S.selectedId !== id) return;
      subtasks = children;
    } catch (_) {}
  }
  const boardColumns = (_isBoard() && _currentList()?.id === item.list_id) ? _sortedColumns() : null;
  if (S.projects === null && item.kind !== 'note') {
    S.projects = [];
    try { S.projects = (await api.projects()).map(p => ({ id: p.id, name: p.name })); } catch (_) { /* no projects */ }
    if (S.selectedId !== id) return;
  }
  renderDetail(pane, item, { lists: S.lists, tags: [...new Set([..._knownTags(), ...S.tags.map(t => t.name)])].sort(), subtasks, columns: boardColumns, connected: !!S.status?.configured,
    projects: S.projects, tasks: S.items });
  const entHost = pane.querySelector('[data-section="entities"]');
  if (entHost) {
    mountEntityChips(entHost, {
      targetType: 'task', targetId: id,
      onChange: () => { if (S.entity) _setEntityFilter(S.entity); },
    });
  }
  import('../ui/widgets/itemTalk.js').then(m => m.mountItemTalk(pane.querySelector('.item-talk-host'), {
    type: 'task', id, noun: 'task',
    onChanged: () => { _reloadSoon(0); if (S.selectedId === id) _select(id); },
  })).catch(() => {});
  _loadComments(id);
  if (opening && !pane.contains(document.activeElement)) {
    if (window.matchMedia?.('(pointer: coarse)').matches) { pane.setAttribute('tabindex', '-1'); pane.focus({ preventScroll: true }); }
    else pane.querySelector('.todo-detail-title')?.focus({ preventScroll: true });
  }
  document.querySelectorAll('#todos-modal .todo-row.selected, #todos-modal .todo-note-card.selected')
    .forEach(r => r.classList.toggle('selected', r.dataset.id === id));
  $(`.todo-row[data-id="${CSS.escape(id)}"], .todo-note-card[data-id="${CSS.escape(id)}"]`)?.classList.add('selected');
}

async function _loadComments(id) {
  if (!S.status || !S.status.configured) return;
  let comments;
  try { comments = await api.comments(id); } catch (_) { return; }
  const pane = $('#todos-detail');
  if (pane && S.selectedId === id) renderComments(pane, comments);
}

function _closeDetail() {
  const closedId = S.selectedId;
  S.selectedId = null; S.selected = null;
  const pane = $('#todos-detail');
  const hadFocus = !!(pane && pane.contains(document.activeElement));
  if (pane) { pane.hidden = true; pane.innerHTML = ''; }
  $('.todos-layout')?.classList.remove('has-detail');
  document.querySelectorAll('#todos-modal .selected').forEach(r => r.classList.remove('selected'));
  _syncEscLayer();
  if (closedId && (hadFocus || document.activeElement === document.body)) {
    $(`.todo-row[data-id="${CSS.escape(closedId)}"], .todo-note-card[data-id="${CSS.escape(closedId)}"]`)?.focus?.({ preventScroll: true });
  }
}

function _editingDetail() {
  const pane = $('#todos-detail');
  const a = document.activeElement;
  return !!(pane && a && pane.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) && a.type !== 'checkbox');
}

const _TEXT_FIELDS = new Set(['title', 'content']);

async function _save(patch, { quiet = false } = {}) {
  const id = S.selectedId;
  if (!id || !patch) return;
  const textOnly = Object.keys(patch).every(k => _TEXT_FIELDS.has(k));
  if (textOnly && S.selected && S.selected.id === id) S.selected = { ...S.selected, ...patch };
  let failed = false;
  try {
    await api.updateItem(id, patch);
  } catch (e) { _err(e); failed = true; }
  if (S.selectedId === id) {
    if (!failed && (quiet || textOnly) && _editingDetail()) {
    } else {
      await _select(id);
    }
  }
  _reloadSoon(100);
  return !failed;
}

async function _setDone(id, done) {
  try { await api.completeItem(id, done); } catch (e) { _err(e); return false; }
  return true;
}

async function _replayRun(fn, done) {
  try { await fn(); } catch (e) { _err(e); return e?.status === 404 ? null : false; }
  if (done) uiModule.showToast(done);
  if (_open) { _reloadSoon(0); _loadLists().catch(() => {}); }
  return true;
}
registerToastReplay('todo-reopen', (a) => (typeof a?.id === 'string' && a.id
  ? _replayRun(() => api.completeItem(a.id, false), 'Reopened') : null));
registerToastReplay('todo-column-restore', (a) => (a?.undo && typeof a.undo === 'object'
  ? _replayRun(() => api.restoreColumn(a.undo), 'Restored') : null));
registerToastReplay('todo-folder-restore', (a) => (a?.undo && typeof a.undo === 'object'
  ? _replayRun(() => api.restoreFolder(a.undo), 'Restored') : null));

async function _toggleRow(row) {
  const id = row.dataset.id;
  const item = S.items.find(i => i.id === id) || S.done.items.find(i => i.id === id);
  if (!item) return;
  const done = item.status === 'open';
  row.classList.add(done ? 'completing' : 'reopening');
  if (!(await _setDone(id, done))) { row.classList.remove('completing', 'reopening'); return; }
  if (done) {
    uiModule.undoToastFor(`Completed "${item.title}"`, async () => { await _setDone(id, false); _reloadSoon(0); if (S.selectedId === id) _select(id); }, {
      replay: { kind: 'todo-reopen', args: { id: String(id) } },
    });
  }
  setTimeout(() => _reloadSoon(0), done ? 260 : 0);
  if (S.selectedId === id) _select(id);
}


async function _patchItem(id, patch, msg) {
  try { await api.updateItem(id, patch); } catch (e) { _err(e); return; }
  if (msg) uiModule.showToast(msg);
  if (S.selectedId === id) _select(id);
  _reloadSoon(0);
}

function _dueOn(item, day) {
  if (item.start && !item.repeat) {
    const time = item.all_day ? '' : timeInputValue(item.start, false);
    return { start: whenPhrase(day, time), all_day: !!item.all_day };
  }
  const time = item.all_day ? '' : timeInputValue(item.due, false);
  return time ? { due: whenPhrase(day, time), all_day: false } : { due: day, all_day: true };
}

async function _pickDate(id) {
  await _select(id);
  const input = $('#todos-detail [data-act="due-date"]');
  if (!input) return;
  input.focus();
  try { input.showPicker?.(); } catch (_) {}
}

// Won't do with Undo (reopens).
async function _wontDo(item) {
  try { await api.wontDo(item.id, true); } catch (e) { _err(e); return; }
  uiModule.undoToastFor(`Won't do "${item.title}"`, async () => {
    try { await api.wontDo(item.id, false); } catch (e) { _err(e); }
    _reloadSoon(0);
    if (S.selectedId === item.id) _select(item.id);
  }, { replay: { kind: 'todo-wont-do-undo', args: { id: String(item.id) } } });
  if (S.selectedId === item.id) _select(item.id);
  _reloadSoon(0);
}
registerToastReplay('todo-wont-do-undo', (a) => (typeof a?.id === 'string' && a.id
  ? _replayRun(() => api.wontDo(a.id, false), 'Reopened') : null));

async function _deleteRowItem(item) {
  let out;
  try { out = await api.deleteItem(item.id); } catch (e) { _err(e); return; }
  if (S.selectedId === item.id) _closeDetail();
  _reloadSoon(0);
  api.undoDelete(out, `Moved "${item.title}" to the Trash`, () => _reloadSoon(0));
}

function _rowMenuItems(row) {
  const id = row.dataset.id;
  const item = S.items.find(i => i.id === id) || (S.selected && S.selected.id === id ? S.selected : null);
  if (!item) return [];
  const isNote = item.kind === 'note';
  const today = localDay();
  const done = item.status !== 'open';
  const listKind = (l) => (l.kind === 'note' ? 'note' : 'task');
  const lists = S.lists.filter(l => listKind(l) === (isNote ? 'note' : 'task') && !l.closed && !l.archived);
  const tags = [...new Set([..._knownTags(), ...S.tags.map(t => t.name)])].sort();
  const has = new Set(item.tags || []);
  const items = [];
  if (!isNote) {
    items.push(
      { label: 'Today', icon: icon('sun', 14), action: () => _patchItem(id, _dueOn(item, today), 'Due today') },
      { label: 'Tomorrow', icon: icon('sunrise', 14), action: () => _patchItem(id, _dueOn(item, addDays(today, 1)), 'Due tomorrow') },
      { label: 'Next week', icon: icon('week', 14), action: () => _patchItem(id, _dueOn(item, addDays(today, 7)), 'Due next week') },
      { label: 'Pick date…', icon: icon('week', 14), action: () => _pickDate(id) },
    );
    if (item.start || item.due) items.push({ label: 'Clear date', icon: icon('x', 14), action: () => _patchItem(id, { start: '', due: '' }, 'Moved to Unscheduled') });
    items.push({ separator: true }, {
      label: 'Priority', icon: icon('flag', 14),
      submenu: () => PRIORITIES.map(([v, l]) => ({
        label: l, checked: (item.priority || 'none') === v,
        action: () => _patchItem(id, { priority: v }),
      })),
    });
  }
  items.push({
    label: 'Move to list…', icon: icon('list', 14),
    submenu: () => lists.map(l => ({
      label: l.name, checked: l.id === item.list_id,
      action: () => (l.id === item.list_id ? null : _patchItem(id, { list: l.id }, `Moved to ${l.name}`)),
    })),
  }, {
    label: 'Tags…', icon: icon('tag', 14),
    submenu: () => [
      ...tags.map(t => ({
        label: '#' + t, checked: has.has(t),
        action: () => _patchItem(id, { tags: has.has(t) ? (item.tags || []).filter(x => x !== t) : [...(item.tags || []), t] }),
      })),
      { label: 'New tag…', icon: icon('plus', 14), action: async () => {
        const v = await uiModule.styledPrompt('Tag name:', { title: 'Add tag', confirmText: 'Add', placeholder: 'e.g. errands' });
        const tag = String(v || '').trim().replace(/^#/, '');
        if (tag && !has.has(tag)) _patchItem(id, { tags: [...(item.tags || []), tag] });
      } },
    ],
  });
  if (!isNote) {
    const wont = item.status === 'abandoned';
    items.push({ separator: true }, {
      label: wont ? 'Reopen' : (done ? 'Uncomplete' : 'Complete'), icon: icon(done ? 'back' : 'check', 14),
      action: () => {
        const live = $(`#todos-items .todo-row[data-id="${CSS.escape(id)}"]`);
        if (live) return _toggleRow(live);
        return _setDone(id, !done).then(ok => { if (ok) _reloadSoon(0); });
      },
    });
    // Won't do (status -1)
    if (!done) items.push({ label: "Won't do", icon: icon('wontDo', 14), action: () => _wontDo(item) });
  }
  items.push({ label: 'Duplicate', icon: icon('copy', 14), action: () => duplicateTask(item, { error: _err, changed: (d) => _reloadSoon(d), select: (x) => _select(x) }) });
  items.push({ separator: true }, {
    label: item.pinned ? 'Unpin' : 'Pin to top', icon: icon('pin', 14),
    action: () => _patchItem(id, { pinned: !item.pinned }, item.pinned ? 'Unpinned' : 'Pinned to the top'),
  });
  if (!_isBoard() && !_isTimeline() && !isNote) {
    items.push({ label: 'Select', icon: icon('select', 14), action: () => { _sel.setMode(true); if (!_sel.has(id)) _sel.toggle(id); } });
  }
  items.push({ separator: true }, { label: 'Move to Trash', icon: icon('trash', 14), danger: true, action: () => _deleteRowItem(item) });
  return items;
}

registerContextMenu('#todos-items .todo-row, #todos-items .todo-note-card', _rowMenuItems);


// Shared quick add (tasks/quickAdd.js); date picker wins.
let _quickCtl = null;
function _wireQuickAddField() {
  _quickCtl = wireQuickAdd({
    key: 'tasks',
    input: $('#todos-quickadd-title'),
    chipHost: $('#todos-quickadd-chip'),
    explicitDate: () => _isNotesView() || $('#todos-quickadd-due')?.value || '',
    save: (parsed) => _quickAdd(parsed),
    lists: () => S.lists,
    busy: (on) => $('#todos-quickadd')?.classList.toggle('busy', on),
    error: (msg) => uiModule.showToast(msg, { duration: 4000 }),
  });
}

async function _quickAdd(parsed) {
  const input = $('#todos-quickadd-title');
  const dateInput = $('#todos-quickadd-due');
  const title = (parsed && parsed.title) || input.value.trim();
  if (!title) return false;
  const body = { ...(parsed || {}), title };
  const list = _currentList();
  if (list && !body.list) body.list = list.id;  // A ~List chip wins
  if (_isNotesView()) {
    body.kind = 'note';
    if (!list && !body.list) {
      const noteList = S.lists.find(l => l.kind === 'note');
      if (noteList) body.list = noteList.id;
    }
  }
  const today = localDay();
  if (dateInput.value) { body.due = dateInput.value; body.all_day = true; delete body.start; }
  else if (body.due || body.start) { /* read from text, confirmed by chip */ }
  else if (S.view === 'today') body.due = today;
  else if (S.view === 'tomorrow') body.due = addDays(today, 1);
  let ok = true;
  try {
    await api.createItem(body);
    dateInput.value = '';
  } catch (e) { _err(e); ok = false; }
  input.focus();
  await Promise.all([_loadItems(), _loadLists()]);
  return ok;
}

async function _openList(id) {
  S.view = 'list'; S.listId = id; S.tag = null; S.filterId = null;
  _renderNav(); _applyView(); _closeDetail(); S.items = [];
  await _loadItems();
  _navPush();
}

function _templateHooks(listId = null) {
  return {
    ui: uiModule, error: (e) => _err(e),
    listId: () => listId ?? (_currentList()?.kind === 'note' ? '' : (_currentList()?.id || '')),
    openTask: (id) => _select(id),
    openList: async (id) => { await _loadLists(); await _openList(id); },
    changed: () => { _reloadSoon(0); _loadLists(); },
  };
}

async function _newList() {
  const name = await uiModule.styledPrompt('Name of the new list', { title: 'New list', confirmText: 'Create', placeholder: 'List name' });
  if (!name || !name.trim()) return;
  const choice = _isNotesView() ? 'alternate' : await uiModule.styledConfirm('Is this a list of tasks or of notes?', {
    title: 'List type', confirmText: 'Tasks', alternateText: 'Notes', cancelText: 'Cancel',
  });
  if (!choice) return;
  const kind = choice === 'alternate' ? 'note' : 'task';
  try {
    const created = await api.createList({ name: name.trim(), kind });
    await _loadLists();
    if (created && created.id) { S.view = 'list'; S.listId = created.id; _renderNav(); await _loadItems(); }
  } catch (e) { _err(e); }
}

function _navListOrder() {
  const own = S.lists.filter(l => !l.is_inbox && !l.closed);
  const folderIds = new Set(S.folders.map(f => f.id));
  const loose = own.filter(l => !l.folder_id || !folderIds.has(l.folder_id));
  const inFolders = S.folders.flatMap(f => own.filter(l => l.folder_id === f.id));
  return [...loose, ...inFolders].map(l => l.id);
}

function _wireListDrag(nav) {
  let dragId = null;
  const clear = () => nav.querySelectorAll('.drop-before, .drop-after, .drop-into').forEach(el => el.classList.remove('drop-before', 'drop-after', 'drop-into'));
  nav.addEventListener('dragstart', (e) => {
    const row = e.target.closest?.('[data-list]');
    if (!row) return;
    dragId = row.dataset.list;
    e.dataTransfer.setData('text/x-todo-list', dragId);
    e.dataTransfer.effectAllowed = 'move';
    row.classList.add('dragging');
  });
  nav.addEventListener('dragend', (e) => {
    e.target.closest?.('[data-list]')?.classList.remove('dragging');
    clear();
    dragId = null;
  });
  nav.addEventListener('dragover', (e) => {
    if (!dragId) return;
    const row = e.target.closest('[data-list]');
    const fhead = !row && e.target.closest('.todos-folder-head');
    if ((!row || row.dataset.list === dragId) && !fhead) return;
    e.preventDefault();
    clear();
    if (fhead) { fhead.classList.add('drop-into'); return; }
    const r = row.getBoundingClientRect();
    row.classList.add(e.clientY < r.top + r.height / 2 ? 'drop-before' : 'drop-after');
  });
  nav.addEventListener('drop', async (e) => {
    if (!dragId) return;
    const id = dragId;
    const row = e.target.closest('[data-list]');
    const fhead = !row && e.target.closest('.todos-folder-head');
    if ((!row || row.dataset.list === id) && !fhead) return;
    e.preventDefault();
    const before = row && row.classList.contains('drop-before');
    clear();
    const list = S.lists.find(l => l.id === id);
    if (!list) return;
    try {
      if (fhead) {
        const folderId = fhead.closest('[data-folder]').dataset.folder;
        if (list.folder_id !== folderId) await api.updateList(id, { folder_id: folderId });
      } else {
        const target = S.lists.find(l => l.id === row.dataset.list);
        const targetFolder = (target && target.folder_id && S.folders.some(f => f.id === target.folder_id)) ? target.folder_id : '';
        const ownFolder = (list.folder_id && S.folders.some(f => f.id === list.folder_id)) ? list.folder_id : '';
        if (targetFolder !== ownFolder) await api.updateList(id, { folder_id: targetFolder });
        const ids = _navListOrder().filter(x => x !== id);
        const at = ids.indexOf(row.dataset.list);
        ids.splice(before ? at : at + 1, 0, id);
        await api.orderLists(ids);
      }
    } catch (err) { _err(err); }
    await _loadLists();
  });
}

function _listMenu(anchor, listId) {
  document.querySelectorAll('.todo-menu').forEach(m => dismissOrRemove(m));
  const list = S.lists.find(l => l.id === listId);
  if (!list) return;
  const menu = document.createElement('div');
  menu.className = 'todo-menu';
  menu.setAttribute('role', 'menu');
  menu.innerHTML = `
    <button type="button" role="menuitem" data-m="rename">Rename</button>
    <button type="button" role="menuitem" data-m="up">Move up</button>
    <button type="button" role="menuitem" data-m="down">Move down</button>
    <label class="todo-menu-color" role="menuitem">Colour <input type="color" data-m="color" value="${esc(hexColor(list.color) || '#888888')}"></label>
    <button type="button" role="menuitem" data-m="icon">Icon…</button>
    <button type="button" role="menuitem" data-m="archive">${list.closed ? 'Unarchive' : 'Archive'}</button>
    ${list.kind !== 'note' ? `<button type="button" role="menuitem" data-m="view">${list.view_mode === 'kanban' ? 'Show as list' : 'Show as board'}</button>` : ''}
    ${list.kind !== 'note' ? '<button type="button" role="menuitem" data-m="from-template">Add from template…</button>' : ''}
    <button type="button" role="menuitem" data-m="save-template">Save as template…</button>
    ${S.status?.configured && !list.is_inbox ? `<button type="button" role="menuitemcheckbox" aria-checked="${list.local_only ? 'false' : 'true'}" data-m="sync" title="${list.local_only ? 'Outis only now: turn on to add it to TickTick' : 'Synced with TickTick'}"><span>Sync to TickTick</span>${list.local_only ? '' : icon('check', 12)}</button>` : ''}
    <div class="todo-menu-sep">Move to folder</div>
    ${S.folders.map(f => `<button type="button" role="menuitem" data-m="folder" data-folder-id="${esc(f.id)}"${list.folder_id === f.id ? ' disabled' : ''}>${esc(f.name)}</button>`).join('')}
    ${list.folder_id ? '<button type="button" role="menuitem" data-m="folder" data-folder-id="">No folder</button>' : ''}
    <button type="button" role="menuitem" data-m="new-folder">New folder…</button>
    <button type="button" role="menuitem" data-m="delete" class="danger">Move to Trash</button>`;
  document.body.appendChild(menu);
  menu.style.zIndex = portalZ();
  const r = anchor.getBoundingClientRect();
  placeNear(r, menu, { capHeight: 'viewport' });
  const close = () => dismissOrRemove(menu);
  bindMenuDismiss(menu, () => menu.remove(), (e) => !menu.contains(e.target) && e.target !== anchor);
  menu.addEventListener('click', async (e) => {
    const act = e.target.closest('[data-m]')?.dataset.m;
    if (!act || act === 'color') return;
    close();
    try {
      if (act === 'rename') {
        const name = await uiModule.styledPrompt('Rename list', { title: 'Rename', defaultValue: list.name, confirmText: 'Save' });
        if (name && name.trim() && name.trim() !== list.name) await api.updateList(list.id, { name: name.trim() });
      } else if (act === 'up' || act === 'down') {
        const ids = _navListOrder();
        const at = ids.indexOf(list.id);
        const to = at + (act === 'up' ? -1 : 1);
        if (at >= 0 && to >= 0 && to < ids.length) {
          [ids[at], ids[to]] = [ids[to], ids[at]];
          await api.orderLists(ids);
        }
      } else if (act === 'icon') {
        _iconPicker(anchor, list);
        return;
      } else if (act === 'save-template') {
        await saveListTemplate(list, _templateHooks(list.id));
        return;
      } else if (act === 'from-template') {
        await openTemplateMenu(anchor, _templateHooks(list.id), { kinds: ['task'] });
        return;
      } else if (act === 'archive') {
        await api.updateList(list.id, { closed: !list.closed });
      } else if (act === 'view') {
        await api.updateList(list.id, { view_mode: list.view_mode === 'kanban' ? 'list' : 'kanban' });
      } else if (act === 'sync') {
        if (!list.local_only) {
          const ok = await uiModule.styledConfirm(`Remove '${list.name}' from TickTick? Its tasks stay here.`, {
            title: 'Stop syncing', confirmText: 'Remove from TickTick', cancelText: 'Cancel',
          });
          if (!ok) return;
          await api.updateList(list.id, { local_only: true });
          uiModule.showToast(`'${list.name}' is Outis only now`);
        } else {
          await api.updateList(list.id, { local_only: false });
          uiModule.showToast(`'${list.name}' syncs to TickTick again`);
        }
      } else if (act === 'folder') {
        await api.updateList(list.id, { folder_id: e.target.closest('[data-m]').dataset.folderId || '' });
      } else if (act === 'new-folder') {
        const created = await _newFolder({ reload: false });
        if (created && created.id) await api.updateList(list.id, { folder_id: created.id });
      } else if (act === 'delete') {
        if (!(await confirmListDelete(list.id))) return;
        const out = await api.deleteList(list.id);
        if (S.view === 'list' && S.listId === list.id) { S.view = 'today'; S.listId = null; }
        api.undoDelete(out, `Moved list "${list.name}" to the Trash`,
          () => Promise.all([_loadLists(), _loadItems()]));
      }
    } catch (err) { _err(err); }
    await Promise.all([_loadLists(), _loadItems()]);
  });
  menu.querySelector('[data-m="color"]').addEventListener('change', async (e) => {
    try { await api.updateList(list.id, { color: e.target.value }); } catch (err) { _err(err); }
    close();
    _loadLists();
  });
}

async function confirmListDelete(listId) {
  const info = await api.deleteInfo(listId);
  const n = Number(info.tasks || 0);
  const notes = Number(info.notes || 0);
  const what = [
    `${n} task${n === 1 ? '' : 's'}`,
    notes ? `${notes} note${notes === 1 ? '' : 's'}` : '',
  ].filter(Boolean).join(' and ');
  const parts = [`Move list "${info.name}" and its ${what} to the Trash?`];
  if (info.done) parts.push(`${info.done} of them ${info.done === 1 ? 'is' : 'are'} completed.`);
  parts.push(info.synced ? 'They are deleted in TickTick too; Undo or the Trash brings them back here.'
    : 'Undo or the Trash brings them back.');
  return uiModule.styledConfirm(parts.join(' '), { title: 'Move list to Trash', confirmText: 'Move to Trash', danger: true });
}

function _iconPicker(anchor, list) {
  document.querySelectorAll('.todo-menu').forEach(m => dismissOrRemove(m));
  const menu = document.createElement('div');
  menu.className = 'todo-menu todo-icon-menu';
  menu.setAttribute('role', 'menu');
  menu.setAttribute('aria-label', `Icon for ${list.name}`);
  menu.innerHTML = `<div class="todo-icon-grid">
      ${LIST_ICONS.map(name => `<button type="button" role="menuitemradio" aria-checked="${list.icon === name ? 'true' : 'false'}" class="todo-icon-btn${list.icon === name ? ' active' : ''}" data-icon="${name}" title="${name}" aria-label="${name}">${icon(name, 14)}</button>`).join('')}
    </div>
    <button type="button" role="menuitem" data-icon="">No icon (dot)</button>`;
  menu.style.zIndex = String(portalZ());
  document.body.appendChild(menu);
  const r = anchor.getBoundingClientRect();
  placeNear(r, menu, { capHeight: 'viewport' });
  bindMenuDismiss(menu, () => menu.remove(), (e) => !menu.contains(e.target) && e.target !== anchor);
  menu.querySelector('[data-icon]')?.focus?.();
  menu.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-icon]');
    if (!btn) return;
    dismissOrRemove(menu);
    try { await api.updateList(list.id, { icon: btn.dataset.icon }); } catch (err) { _err(err); }
    _loadLists();
  });
}

async function _newFolder({ reload = true } = {}) {
  const name = await uiModule.styledPrompt('Name of the new folder', { title: 'New folder', confirmText: 'Create', placeholder: 'Folder name' });
  if (!name || !name.trim()) return null;
  let created = null;
  try { created = await api.createFolder(name.trim()); } catch (e) { _err(e); return null; }
  if (reload) await _loadLists();
  return created;
}

function _folderMenu(anchor, folderId) {
  document.querySelectorAll('.todo-menu').forEach(m => dismissOrRemove(m));
  const folder = S.folders.find(f => f.id === folderId);
  if (!folder) return;
  const menu = document.createElement('div');
  menu.className = 'todo-menu';
  menu.setAttribute('role', 'menu');
  menu.innerHTML = `
    <button type="button" role="menuitem" data-m="rename">Rename</button>
    <button type="button" role="menuitem" data-m="delete" class="danger">Delete folder</button>`;
  menu.style.zIndex = String(portalZ());
  document.body.appendChild(menu);
  const r = anchor.getBoundingClientRect();
  placeNear(r, menu, { capHeight: 'viewport' });
  bindMenuDismiss(menu, () => menu.remove(), (e) => !menu.contains(e.target) && e.target !== anchor);
  menu.addEventListener('click', async (e) => {
    const act = e.target.closest('[data-m]')?.dataset.m;
    if (!act) return;
    dismissOrRemove(menu);
    try {
      if (act === 'rename') {
        const name = await uiModule.styledPrompt('Rename folder', { title: 'Rename', defaultValue: folder.name, confirmText: 'Save' });
        if (name && name.trim() && name.trim() !== folder.name) await api.updateFolder(folder.id, { name: name.trim() });
      } else if (act === 'delete') {
        const out = await api.deleteFolder(folder.id);
        uiModule.undoToastFor(`Deleted folder "${folder.name}"`, async () => {
            try {
              await api.restoreFolder(out?.undo);
              uiModule.showToast('Restored');
            } catch (err) { _err(err); }
            await _loadLists();
          }, {
          replay: out?.undo ? { kind: 'todo-folder-restore', args: { undo: out.undo } } : undefined,
        });
      }
    } catch (err) { _err(err); }
    await _loadLists();
  });
}


function _bucketDay(key) {
  const today = localDay();
  return { today, tomorrow: addDays(today, 1), week: addDays(today, 2), later: addDays(today, 7) }[key] || '';
}

async function _addInLane(lane, title) {
  if (!lane) return false;
  const list = _currentList();
  const body = { title };
  const mode = _groupMode();
  const key = lane.dataset.lane;
  if (mode === 'section') { body.list = list.id; if (key) body.column = key; }
  else if (mode === 'list') body.list = key;
  else if (list) body.list = list.id;
  const today = localDay();
  if (S.view === 'today') body.due = today;
  else if (S.view === 'tomorrow') body.due = addDays(today, 1);
  if (S.view === 'tag' && S.tag) body.tags = [S.tag];
  if (mode === 'priority' && key !== 'none') body.priority = key;
  else if (mode === 'due') { if (key === 'none') delete body.due; else body.due = _bucketDay(key); }
  else if (mode === 'tag' && key) body.tags = [...new Set([...(body.tags || []), key])];
  try { await api.createItem(body); } catch (e) { _err(e); return false; }
  await _loadItems();
  const again = $(`#todos-items .todo-lane[data-lane="${CSS.escape(lane.dataset.lane)}"] [data-act="lane-add-task"]`);
  if (again) openLaneAdd(again, (t) => _addInLane(again.closest('[data-lane]'), t));
  else $(`#todos-items .todo-lane[data-lane="${CSS.escape(lane.dataset.lane)}"] .todo-lane-task-form input`)?.focus();
  _loadLists();
  return true;
}

function _dropPatch(item, from, to, kind) {
  if (from === to) return null;
  const today = localDay();
  if (kind === 'list') return { list: to };
  if (kind === 'section') return { column: to };
  if (kind === 'priority') return { priority: to };
  if (kind === 'due') return to === 'none' ? { start: '', due: '' } : _dueOn(item, _bucketDay(to));
  if (kind === 'tag') {
    const tags = (item.tags || []).filter(t => t !== from);
    return { tags: to && !tags.includes(to) ? [...tags, to] : tags };
  }
  if (kind === 'matrix') {
    const urgentNow = ['overdue', 'today', 'tomorrow'].includes(dueBucket(item, today));
    const importantNow = item.priority === 'high' || item.priority === 'medium';
    const urgent = to[0] === 'u', important = to[1] === 'i';
    const patch = {};
    if (important && !importantNow) patch.priority = 'high';
    if (!important && importantNow) patch.priority = 'low';
    if (urgent && !urgentNow) Object.assign(patch, _dueOn(item, today));
    if (!urgent && urgentNow) Object.assign(patch, _dueOn(item, addDays(today, 7)));
    return Object.keys(patch).length ? patch : null;
  }
  return null;
}

async function _boardDrop({ id, from, to, toKind, ids }) {
  const item = S.items.find(i => i.id === id);
  if (!item) return;
  try {
    if (toKind === 'done' || (toKind === 'status' && to === 'done')) {
      if (await _setDone(id, true)) {
        uiModule.undoToastFor(`Completed "${item.title}"`, async () => { await _setDone(id, false); _reloadSoon(0); }, {
          replay: { kind: 'todo-reopen', args: { id: String(id) } },
        });
      }
    } else if (toKind === 'status' && to === 'wont_do') {
      await _wontDo(item);
    } else {
      const patch = _dropPatch(item, from, to, toKind);
      if (patch) {
        const before = { ...item };
        await api.updateItem(id, patch);
        if (toKind !== 'list' && toKind !== 'section') {
          const undo = toKind === 'tag' ? { tags: before.tags || [] } : toKind === 'priority' ? { priority: before.priority || 'none' }
            : { ...(patch.priority ? { priority: before.priority || 'none' } : {}), ...(patch.due !== undefined || patch.start !== undefined
              ? (before.all_day ? { start: before.start && before.start_day ? before.start_day : '', due: before.day || '', all_day: true }
                : { start: before.start || '', due: before.due || '' }) : {}) };
          uiModule.undoToastFor(`Moved "${item.title}"`, async () => {
            try { await api.updateItem(id, undo); } catch (e) { _err(e); }
            _reloadSoon(0);
          });
        }
      }
      if (ids.length > 1) await api.orderItems(ids);
    }
  } catch (e) { _err(e); }
  _reloadSoon(0);
}

async function _ganttMove(item, patch, undo, { focus = '' } = {}) {
  try { await api.updateItem(item.id, patch); } catch (e) { _err(e); return; }
  uiModule.undoToastFor(`Moved "${item.title}"`, async () => {
    try { await api.updateItem(item.id, undo); } catch (e) { _err(e); }
    _reloadSoon(0);
    if (S.selectedId === item.id) _select(item.id);
  });
  await _loadItems();
  if (focus) $(`.todo-gantt-row[data-id="${CSS.escape(focus)}"] .todo-gantt-bar`)?.focus({ preventScroll: true });
  if (S.selectedId === item.id) _select(item.id);
}


async function _newFilter(existing = null) {
  const tags = [...new Set([..._knownTags(), ...S.tags.map(t => t.name)])].sort();
  const saved = await editFilter(uiModule, { filter: existing, lists: S.lists, tags });
  if (!saved) return;
  await _loadLists();
  S.view = 'filter'; S.filterId = saved.id; S.listId = null;
  _renderNav(); _applyView(); _closeDetail(); S.items = [];
  await _loadItems();
  _navPush();
}

function _filterMenu(anchor, filterId) {
  const f = S.filters.find(x => x.id === filterId);
  if (!f) return;
  document.querySelectorAll('.todo-menu').forEach(m => dismissOrRemove(m));
  const menu = document.createElement('div');
  menu.className = 'todo-menu';
  menu.setAttribute('role', 'menu');
  menu.innerHTML = `<div class="todo-menu-sep">${esc(describeFilter(f, S.lists))}</div>
    <button type="button" role="menuitem" data-m="edit">Edit</button>
    ${window.homeDashboard?.showTaskFilter ? '<button type="button" role="menuitem" data-m="home">Show on Home</button>' : ''}
    <button type="button" role="menuitem" data-m="delete" class="danger">Delete filter</button>`;
  menu.style.zIndex = String(portalZ());
  document.body.appendChild(menu);
  placeNear(anchor.getBoundingClientRect(), menu, { capHeight: 'viewport' });
  bindMenuDismiss(menu, () => menu.remove(), (e) => !menu.contains(e.target) && e.target !== anchor);
  menu.addEventListener('click', async (e) => {
    const act = e.target.closest('[data-m]')?.dataset.m;
    if (!act) return;
    dismissOrRemove(menu);
    if (act === 'edit') { await _newFilter(f); return; }
    if (act === 'home') {
      if (await window.homeDashboard.showTaskFilter(f.id)) uiModule.showToast(`"${f.name}" is on the Home dashboard`);
      return;
    }
    let gone;
    try { gone = (await api.deleteFilter(f.id))?.filter; } catch (err) { _err(err); return; }
    if (S.view === 'filter' && S.filterId === f.id) { S.view = 'today'; S.filterId = null; }
    await Promise.all([_loadLists(), _loadItems()]);
    uiModule.undoToastFor(`Deleted filter "${f.name}"`, async () => {
      try { await api.saveFilter(gone || f); } catch (err) { _err(err); }
      _loadLists();
    });
  });
}


function _wire(modal) {
  modal.addEventListener('click', (e) => {
    if (uiModule.isTouchInsideModal && uiModule.isTouchInsideModal()) return;
    if (e.target === modal) closeTodos();
  });
  modal.querySelector('#todos-sync-now').addEventListener('click', async () => {
    _syncClicked = true;
    _syncBusy(true);
    try {
      const r = await api.syncNow();
      if (r && r.ok === false) uiModule.showToast(r.error || 'Sync failed', 3000);
    } catch (err) { _err(err); }
    _syncClicked = false;
    await Promise.all([_loadStatus(), _loadLists(), _loadItems()]);
    window.dispatchEvent(new CustomEvent('outis:todos-changed'));
  });
  modal.querySelector('#todos-entity-filter').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-act]');
    if (!btn) return;
    if (btn.dataset.act === 'entity-filter') _entityFilterMenu(btn);
    else if (btn.dataset.act === 'entity-clear') _setEntityFilter(null);
  });
  const nav = modal.querySelector('.todos-nav');
  fitTabRow(nav, { items: '.todos-nav-item', moreClass: 'todos-nav-item', label: 'More lists' });
  _wireListDrag(nav);
  nav.addEventListener('click', (e) => {
    const more = e.target.closest('[data-act="list-menu"]');
    if (more) { e.stopPropagation(); _listMenu(more, more.closest('[data-list]').dataset.list); return; }
    const fmore = e.target.closest('[data-act="folder-menu"]');
    if (fmore) { e.stopPropagation(); _folderMenu(fmore, fmore.closest('[data-folder]').dataset.folder); return; }
    if (e.target.closest('[data-act="new-list"]')) { _newList(); return; }
    if (e.target.closest('[data-act="new-folder"]')) { _newFolder(); return; }
    if (e.target.closest('[data-act="lists-retry"]')) { _loadLists(); return; }
    if (e.target.closest('[data-act="new-filter"]')) { _newFilter(); return; }
    const filterMore = e.target.closest('[data-act="filter-menu"]');
    if (filterMore) { e.stopPropagation(); _filterMenu(filterMore, filterMore.closest('[data-filter]').dataset.filter); return; }
    const filterRow = e.target.closest('[data-filter]');
    if (filterRow) {
      S.view = 'filter'; S.filterId = filterRow.dataset.filter; S.listId = null; S.tag = null;
      _renderNav(); _applyView(); _closeDetail(); S.items = []; _loadItems();
      _navPush();
      return;
    }
    if (e.target.closest('[data-act="task-runs"]')) { import('./taskRuns.js').then(m => m.openRecentChanges()); return; }
    if (e.target.closest('[data-act="archived-toggle"]')) { S.showArchived = !S.showArchived; _renderNav(); return; }
    const fhead = e.target.closest('[data-act="folder-toggle"]');
    if (fhead) {
      const fid = fhead.closest('[data-folder]').dataset.folder;
      if (S.collapsed.has(fid)) S.collapsed.delete(fid); else S.collapsed.add(fid);
      _saveCollapsed();
      _renderNav();
      return;
    }
    const tagBtn = e.target.closest('[data-tag]');
    if (tagBtn) {
      S.view = 'tag'; S.tag = tagBtn.dataset.tag; S.listId = null;
      _renderNav(); _applyView(); _closeDetail(); S.items = []; _loadItems();
      _navPush();
      return;
    }
    const smart = e.target.closest('[data-smart]');
    const list = e.target.closest('[data-list]');
    if (!smart && !list) return;
    const wasCal = _isCal();
    S.view = smart ? smart.dataset.smart : 'list';
    S.listId = list ? list.dataset.list : null;
    _renderNav();
    _applyView();
    _closeDetail();
    S.items = [];
    _loadItems();
    if (!(wasCal && _isCal())) _navPush();
  });
  nav.addEventListener('keydown', (e) => {
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('[data-list], [data-filter], [data-act="folder-toggle"], [data-act="archived-toggle"]')) { e.preventDefault(); e.target.click(); }
  });
  const search = debounce((q) => { S.q = q; _loadItems(); }, 250);
  modal.querySelector('#todos-search').addEventListener('input', (e) => search(e.target.value.trim()));
  modal.querySelector('#todos-quickadd').addEventListener('submit', (e) => { e.preventDefault(); _quickCtl?.submit(); });
  modal.querySelector('#todos-quickadd-template').addEventListener('click', (e) => openTemplateMenu(e.currentTarget, _templateHooks()));
  _wireQuickAddField();
  modal.querySelector('#todos-board-toggle').addEventListener('click', () => _toggleBoard());
  modal.querySelector('#todos-gantt-toggle').addEventListener('click', () => _toggleTimeline());
  modal.querySelector('#todos-group').addEventListener('change', (e) => _setGroupMode(e.target.value));
  modal.querySelector('#todos-view-opts').addEventListener('click', (e) => {
    viewOptionsMenu(e.currentTarget, viewOptions(_listKey()), (patch) => { setViewOptions(_listKey(), patch); _renderItems(); });
  });
  modal.querySelector('#todos-select-toggle').addEventListener('click', () => _sel.setMode(!_sel.mode));
  modal.querySelector('#todos-plan-btn').addEventListener('click', () => _plan?.start());
  _sel.wire(modal.querySelector('#todos-select-bar'));
  const items = modal.querySelector('#todos-items');
  items.addEventListener('click', async (e) => {
    if (S.view === 'wiki') { await wikiViewClick(e, items, _wikiCtx()); return; }
    if (S.view === 'stats') return;
    const laneMore = e.target.closest('[data-act="lane-menu"]');
    if (laneMore) { e.stopPropagation(); _laneMenu(laneMore, laneMore.closest('[data-lane]').dataset.lane); return; }
    if (e.target.closest('[data-act="add-section"]')) { _addSection(); return; }
    const laneAdd = e.target.closest('[data-act="lane-add-task"]');
    if (laneAdd) { const lane = laneAdd.closest('[data-lane]'); openLaneAdd(laneAdd, (title) => _addInLane(lane, title)); return; }
    if (e.target.closest('[data-act="lane-done-toggle"]')) { S.done.open = !S.done.open; _renderItems(); return; }
    const wiki = e.target.closest('[data-act="open-wiki"]');
    if (wiki) {
      e.stopPropagation();
      const it = S.items.find(i => i.id === wiki.closest('[data-id]')?.dataset.id) || S.done.items.find(i => i.id === wiki.closest('[data-id]')?.dataset.id);
      if (it?.wiki?.path) openWikiPage(it.wiki.path);
      return;
    }
    const toggle = e.target.closest('[data-act="toggle"]');
    const row = e.target.closest('[data-id]');
    if (!row) return;
    if (toggle) { e.stopPropagation(); _toggleRow(row); return; }
    if (row.classList.contains('todo-row') && !_isBoard() && !_isTimeline()
        && (e.target.closest('[data-act="select"]') || e.shiftKey || e.ctrlKey || e.metaKey || _sel.active)) {
      e.preventDefault();
      if (e.shiftKey) _sel.range(row.dataset.id); else _sel.toggle(row.dataset.id);
      return;
    }
    _select(row.dataset.id);
  });
  items.addEventListener('keydown', (e) => {
    const row = e.target.closest('[data-id]');
    if (!row || e.target !== row) return;
    if (e.key === 'Enter') { e.preventDefault(); _select(row.dataset.id); }
    else if (e.key === ' ' && row.classList.contains('todo-row') && row.dataset.id) {
      e.preventDefault();
      if (_sel?.active && !_isBoard() && !_isTimeline()) _sel.toggle(row.dataset.id); else _toggleRow(row);
    }
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const rows = [...items.querySelectorAll('[data-id]')];
      const next = rows[rows.indexOf(row) + (e.key === 'ArrowDown' ? 1 : -1)];
      if (next) next.focus();
    }
  });
  _boardDrag = wireBoardDrag(items, (drop) => _boardDrop(drop), () => { if (_renderLater) _renderItems(); });
  _gantt = wireGantt(items, {
    item: (id) => S.items.find(i => i.id === id),
    move: (item, patch, undo, opts) => _ganttMove(item, patch, undo, opts).then(() => { if (_renderLater) _renderItems(); }),
    open: (id) => _select(id),
  });
  wireDetail(modal.querySelector('#todos-detail'), {
    item: () => S.selected,
    save: (patch, opts) => _save(patch, opts),
    select: (id) => _select(id),
    close: () => { _closeDetail(); _navPush(); },
    changed: (delay) => _reloadSoon(delay),
    setDone: (id, done) => _setDone(id, done),
    remove: (item) => _deleteRowItem(item),
    error: (err) => _err(err),
    confirm: (text, opts) => uiModule.styledConfirm(text, opts),
    notice: (text) => uiModule.showToast(text, { duration: 4000 }),
  });
}


window.addEventListener('outis:open-todo', (e) => {
  const id = e && e.detail && e.detail.id;
  if (id) openTodo(String(id));
  else if (e?.detail?.filter) openTodos({ filter: e.detail.filter });
  else openTodos(e?.detail?.view ? { view: e.detail.view } : {});
});
window.addEventListener('outis:todos-changed', () => {
  if (document.getElementById('todos-modal')) {
    _reloadSoon(0);
    if (S.selectedId && !_editingDetail()) _select(S.selectedId);
  }
});

const _syncPing = (ping) => Array.isArray(ping.what) && ping.what.length === 1 && ping.what[0] === 'ticktick_sync';
liveSubscribe('tasks', (ping) => { if (document.getElementById('todos-modal') && (ping.resync || _syncPing(ping))) _loadStatus(); });
liveSubscribe('status', (ping) => {
  const key = S.status?.status_key || '';
  if (!key || !document.getElementById('todos-modal')) return;
  if (!ping.resync && liveTouches(ping, key.slice(key.indexOf(':') + 1))) _loadStatus();
});

liveWindow('tasks', 'wiki', () => {
  if (document.getElementById('todos-modal') && S.view === 'wiki' && !_isCal()) _loadItems();
});

const NAV_TYPING_RETRY_MS = 1000;
function _loadNavLive() {
  if (!document.getElementById('todos-modal')) return;
  if (typingIn(document.querySelector('#todos-modal .todos-nav'))) { setTimeout(_loadNavLive, NAV_TYPING_RETRY_MS); return; }
  _loadLists();
}

liveWindow('tasks', 'tasks', ({ ids }) => {
  if (!document.getElementById('todos-modal')) return;
  _loadNavLive();
  if (_isCal()) return;
  _loadItems();
  const id = S.selectedId;
  if (id && (!ids || ids.includes(id)) && !_editingDetail()) _select(id);
}, { filter: (ping) => !_syncPing(ping) });

window.addEventListener('outis:entities-changed', () => {
  if (!document.getElementById('todos-modal')) return;
  if (S.entity) _setEntityFilter(S.entity);
  const host = $('#todos-detail [data-section="entities"]');
  if (host && S.selectedId && !_editingDetail()) {
    mountEntityChips(host, { targetType: 'task', targetId: S.selectedId,
      onChange: () => { if (S.entity) _setEntityFilter(S.entity); } });
  }
});

const todosModule = { openTodos, closeTodos, isTodosOpen, openTodo };
export default todosModule;
