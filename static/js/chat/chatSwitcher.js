import sessionModule from './sessions.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { openWindow } from '../ui/window/registry.js';
import { getWindowBadge, onBadges } from '../ui/window/windowBadges.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';
import {
  agoShort, chatStates, groupByDay, lastActive, liveChats, matches, needIdsOf, needProjectsOf, plainChats,
  projectColor, projectStates, pushOpened, readOpened, statusSig, stripChats, writeOpened, PROJECT_CHATS_SHOWN,
} from './chatNav.js';
import { subscribe as liveSubscribe } from '../ui/live.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { clampLeft, PLACE_MARGIN } from '../ui/widgets/placement.js';
import { seenApi, newSinceBar } from '../ui/widgets/newSince.js';
import { registerContextMenu } from '../ui/widgets/contextMenu.js';
import { morphHtml } from '../ui/widgets/rowPatch.js';

const PHONE_MAX = 768;
const PANEL_W = 780;
const PROJECTS_W = 720;
const ARCHIVE_SEARCH_MS = 200;
const RECENT_ROWS = 40;
const OPENED_ROWS = 6;
const SHEET_STEP = 'chat-nav-sheet';
const DOTS_MS = 1500;

const NAV_ICONS = {
  chat: 'message-square', project: CONCEPT.projects, down: 'chevron-down', search: CONCEPT.search,
  fav: CONCEPT.favourite, archive: CONCEPT.archive, plus: 'plus', list: 'list', home: CONCEPT.dashboard,
};
export const navIcon = (k, size = 14) => icon(NAV_ICONS[k] || k, { size });

const FILTERS = [
  { key: 'all', label: 'All' },
  { key: 'running', label: 'Running', dot: 'run' },
  { key: 'needs', label: 'Needs you', dot: 'need' },
  { key: 'unread', label: 'Unread', dot: 'ready' },
  { key: 'favs', label: 'Favourites', icon: 'fav', wide: true },
  { key: 'archived', label: 'Archived', icon: 'archive', act: 'archive' },
];

const _byId = (id) => document.getElementById(id);
const _phone = () => window.innerWidth <= PHONE_MAX;
const CHATS_BTN = 'top-chats';
const PROJECTS_BTN = 'top-projects';
/** Bottom edge of the top bar (px). */
function _barBottom() {
  const r = _byId('top-bar')?.getBoundingClientRect();
  return r && r.height > 0 ? Math.round(r.bottom) : 0;
}


const UNREAD_LIST = 'chats';
let _unread = { ids: new Set(), since: null };
let _unreadSeq = 0;
async function _loadUnread() {
  const seq = ++_unreadSeq;
  let st;
  try { st = await seenApi.state(UNREAD_LIST); } catch (_) { return; }
  if (seq !== _unreadSeq) return;
  _unread = { ids: new Set((st?.items || []).map(i => String(i.id))), since: st?.since ?? null };
  _changed();
}

let _opened = readOpened();
const _listeners = new Set();

function _pm() { return window.projectsModule || null; }

/** Snapshot for the menus and the strip. */
export function navModel() {
  let all = [];
  try { all = sessionModule.getSessions() || []; } catch (_) { all = []; }
  const isIncognito = (id) => { try { return !!sessionModule.isIncognitoSession(id); } catch (_) { return false; } };
  const chats = liveChats(all, { isIncognito });
  let openIds = [];
  try { openIds = sessionModule.getOpenSessionIds() || []; } catch (_) { openIds = []; }
  const needs = window.needsYou?.getState?.() || null;
  const states = chatStates(chats, { openIds, needIds: needIdsOf(needs) });
  let current = '';
  try { current = sessionModule.getCurrentSessionId() || ''; } catch (_) { current = ''; }
  const pm = _pm();
  const projects = (pm?.getProjects?.() || []).filter((p) => p && p.id && p.status !== 'archived');
  const projectOf = new Map();
  for (const p of projects) for (const sid of p.chat_ids || []) projectOf.set(sid, p);
  const byPid = new Map(projects.map((p) => [p.id, p]));
  for (const s of chats) if (s.project_id && !projectOf.has(s.id) && byPid.has(s.project_id)) projectOf.set(s.id, byPid.get(s.project_id));
  return { chats, plain: plainChats(chats, projectOf), strip: stripChats(chats, projectOf), states, current, opened: _opened,
    projects, projectOf, needProjects: needProjectsOf(needs) };
}

/** Listener runs after each model change (debounced to a frame). */
export function onNavChange(fn) {
  _listeners.add(fn);
  return () => _listeners.delete(fn);
}

let _raf = 0;
function _changed() {
  if (_raf) return;
  _raf = requestAnimationFrame(() => {
    _raf = 0;
    const m = navModel();
    _syncBar(m);
    if (_pop) _renderPop(m);
    for (const fn of _listeners) { try { fn(m); } catch (e) { console.warn('chat nav', e); } }
  });
}

function _noteOpened(id) {
  if (!id) return;
  _opened = pushOpened(_opened, id);
  writeOpened(_opened);
}


function _isUnread(s, st) { return !st?.running && _unread.ids.has(String(s.id)); }

function _stateMark(s, st) {
  if (st?.running) return `<span class="cn-dot cn-run" title="${_esc(st.label || 'Running')}"></span>`;
  if (st?.needs) return `<span class="cn-dot cn-need" title="${_esc(st.label || 'Needs you')}"></span>`;
  if (_isUnread(s, st)) return '<span class="cn-dot cn-ready" title="Unread"></span>';
  if (s.archived) return `<span class="cn-ic">${navIcon('archive')}</span>`;
  if (s.is_important) return `<span class="cn-ic">${navIcon('fav')}</span>`;
  return `<span class="cn-ic">${navIcon('chat')}</span>`;
}

function _projTag(p) {
  if (!p) return '';
  return `<span class="cn-proj" title="Project ${_esc(p.name)}"><span class="cn-sq" style="background:${projectColor(p.id)}"></span><span class="cn-proj-name">${_esc(p.name)}</span></span>`;
}

function _pageTag(s) {
  const p = s && s.page_review;
  if (!p) return '';
  return `<span class="cn-proj" title="Review of ${_esc(p.path || '')}"><span class="cn-proj-name">review of ${_esc(p.title || p.path || '')}</span></span>`;
}

let _rowSeq = 0;
function _row(s, m, { proj = true, tag = false } = {}) {
  const st = m.states.get(s.id);
  const cur = s.id === m.current;
  const t = s.archived ? '<span class="cn-tag">archived</span>'
    : tag && st?.running ? '<span class="cn-tag cn-tag-run">running</span>'
      : tag && st?.needs ? '<span class="cn-tag cn-tag-need">needs you</span>' : '';
  return `<div class="cn-row${cur ? ' cn-cur' : ''}" role="option" id="cn-row-${++_rowSeq}" tabindex="-1" data-sid="${_esc(s.id)}"${s.archived ? ' data-archived="1"' : ''} aria-selected="false"${cur ? ' aria-current="true"' : ''} title="${_esc(s.name || 'Untitled chat')}">`
    + `${_stateMark(s, st)}<span class="cn-t">${_esc(s.name || 'Untitled chat')}</span>${t}${proj ? _projTag(m.projectOf.get(s.id)) : ''}${_pageTag(s)}`
    + `<span class="cn-tm">${_esc(agoShort(s.last_message_at || s.updated_at || s.created_at))}</span></div>`;
}

function _cnKey(el) {
  const d = el.dataset || {};
  if (d.sid) return `r:${d.sid}${d.archived ? ':a' : ''}`;
  if (d.projectId) return 'p:' + d.projectId;
  if (d.filter) return 'f:' + d.filter;
  if (d.act) return `a:${d.act}:${d.pid || ''}`;
  if (el.classList.contains('cn-h')) return 'h:' + (el.firstElementChild?.textContent || '');
  if (el.classList.contains('cn-col')) return 'c:' + (el.getAttribute('aria-label') || '');
  return el.className ? 'k:' + el.className : null;
}
const _morph = (host, html) => { if (host) morphHtml(host, html, { key: _cnKey }); };

const _head = (label, n) => `<div class="cn-h" role="presentation"><span>${_esc(label)}</span>${n != null ? `<span class="cn-n">${n}</span>` : ''}</div>`;


let _pop = null;
let _archTimer = 0;
let _archSeq = 0;

function _isOpen(kind) { return !!_pop && (!kind || _pop.kind === kind); }

function _place(el, { mode, anchor, width, align }) {
  el.style.removeProperty('left');
  el.style.removeProperty('right');
  el.style.removeProperty('top');
  el.style.removeProperty('width');
  el.style.removeProperty('max-height');
  if (mode === 'sheet') return;
  const top = _barBottom() + 4;
  const w = Math.min(width, window.innerWidth - 2 * PLACE_MARGIN);
  el.style.width = `${w}px`;
  if (mode === 'center' || !anchor) {
    const t = Math.max(top, 56);
    el.style.top = `${t}px`;
    el.style.left = `${Math.max(PLACE_MARGIN, Math.round((window.innerWidth - w) / 2))}px`;
    el.style.maxHeight = `calc(100dvh - ${t + 16}px)`;
    return;
  }
  const r = anchor.getBoundingClientRect();
  const y = Math.max(top, Math.round(r.bottom + 4));
  el.style.top = `${y}px`;
  el.style.maxHeight = `calc(100dvh - ${y + 12}px)`;
  const left = align === 'right' ? r.right - w : r.left;
  el.style.left = `${clampLeft(Math.round(left), w)}px`;
}

function _zTop() {
  let z = 9503;
  for (const m of document.querySelectorAll('body > .modal')) {
    const v = parseInt(getComputedStyle(m).zIndex, 10);
    if (Number.isFinite(v) && v >= z) z = v + 1;
  }
  return z;
}

function _shell(kind, mode) {
  const el = document.createElement('div');
  el.className = `cn-pop cn-pop-${kind}${mode === 'sheet' ? ' cn-sheet' : ''}`;
  el.id = kind === 'chats' ? 'chat-nav-chats' : 'chat-nav-projects';
  el.setAttribute('role', 'dialog');
  el.setAttribute('aria-label', kind === 'chats' ? 'Chats' : 'Projects');
  el.style.zIndex = String(_zTop());
  const ph = kind === 'chats' ? 'Search chats, archived too…' : 'Search projects and their chats…';
  el.innerHTML = `<div class="cn-search">${navIcon('search')}<input type="search" class="cn-input" placeholder="${ph}" aria-label="${ph}" autocomplete="off" spellcheck="false"${kind === 'chats' ? ' role="combobox" aria-expanded="true" aria-autocomplete="list"' : ''}>`
    + `${kind === 'chats' && mode !== 'sheet' ? '<kbd class="cn-kbd">Ctrl+E</kbd>' : ''}</div>`
    + (kind === 'chats' ? '<div class="cn-chips" role="toolbar" aria-label="Filter chats"></div>' : '')
    + '<div class="cn-body"></div><div class="cn-foot"></div>';
  return el;
}

/** Open the Chats panel. opts: {anchor, align, mode: 'menu' | 'center', focus}. */
export function openChats(opts = {}) { return _open('chats', opts); }

/** Open the Projects panel. */
export function openProjectsMenu(opts = {}) { return _open('projects', opts); }

/** Project switcher (Ctrl+Alt+P, `/project <name>`): the Projects panel, search focused, `query` typed. */
export function openProjectSwitcher(query = '') {
  if (_isOpen('projects') && !query) { close(); return false; }
  const anchor = !_phone() ? _byId(PROJECTS_BTN) : null;
  _open('projects', { anchor, mode: anchor ? 'menu' : 'center', focus: true, via: 'key' });
  const input = _pop?.el.querySelector('.cn-input');
  if (input && query) { input.value = query; input.dispatchEvent(new Event('input')); }
  return true;
}

/** Toggle the Ctrl+E switcher. */
export function toggleSwitcher() {
  if (_isOpen('chats')) { close(); return false; }
  const anchor = !_phone() ? _byId(CHATS_BTN) : null;
  return _open('chats', { anchor, mode: anchor ? 'menu' : 'center', focus: true, via: 'key' });
}

function _open(kind, opts = {}) {
  close();
  const mode = _phone() ? 'sheet' : (opts.mode || (opts.anchor ? 'menu' : 'center'));
  const el = _shell(kind, mode);
  document.body.appendChild(el);
  _pop = { kind, el, mode, anchor: opts.anchor || null, align: opts.align || 'left', filter: 'all', query: '',
    selSid: '', arch: { q: null, items: [], total: null, loading: false }, unEsc: null, w0: window.innerWidth };
  _place(el, { mode, anchor: _pop.anchor, width: kind === 'chats' ? PANEL_W : PROJECTS_W, align: _pop.align });
  _wirePop(el);
  _setExpanded(true);
  _pop.unEsc = registerEscapeLayer(() => close({ refocus: true }), () => !!_pop && _pop.el === el);
  if (mode === 'sheet') _pushSheetStep();
  _renderPop(navModel());
  if (kind === 'chats') { _fetchArchived(''); _loadUnread(); }
  const input = el.querySelector('.cn-input');
  if (mode !== 'sheet' || opts.focus) requestAnimationFrame(() => input?.focus({ preventScroll: true }));
  return true;
}

export function close({ refocus = false } = {}) {
  const p = _pop;
  if (!p) return;
  _pop = null;
  clearTimeout(_archTimer);
  try { p.unEsc?.(); } catch (_) { /* gone */ }
  p.el.remove();
  _setExpanded(false);
  if (refocus && p.anchor?.isConnected) { try { p.anchor.focus({ preventScroll: true }); } catch (_) { /* hidden */ } }
}

export function isOpen(kind) { return _isOpen(kind); }

function _setExpanded(on) {
  for (const id of [CHATS_BTN, PROJECTS_BTN, 'recent-strip-more']) {
    const b = _byId(id);
    if (!b) continue;
    const mine = on && _pop && ((id === PROJECTS_BTN) === (_pop.kind === 'projects')) && (_pop.anchor === b || (id === CHATS_BTN && _pop.kind === 'chats' && !_pop.anchor));
    b.setAttribute('aria-expanded', String(!!mine));
    b.classList.toggle('cn-open', !!mine);
  }
}

let _sheetWired = false;
function _pushSheetStep() {
  const h = window.appHistory;
  if (!h) return;
  if (!_sheetWired) {
    _sheetWired = true;
    h.on(SHEET_STEP, {
      back() { if (!_pop || _pop.mode !== 'sheet') return false; close(); return true; },
      forward() { return false; },
    });
  }
  h.push({ kind: SHEET_STEP, what: _pop.kind });
}

function _wirePop(el) {
  const input = el.querySelector('.cn-input');
  input.addEventListener('input', () => {
    if (!_pop) return;
    _pop.query = input.value;
    _pop.selSid = '';
    if (_pop.kind === 'chats') _fetchArchivedSoon(input.value.trim());
    _renderPop(navModel());
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); _moveSel(e.key === 'ArrowDown' ? 1 : -1); }
    else if (e.key === 'Enter') { e.preventDefault(); _activateSel(); }
    else if (e.key === 'Escape') {
      e.preventDefault(); e.stopPropagation();
      if (input.value) { input.value = ''; input.dispatchEvent(new Event('input')); return; }
      close({ refocus: true });
    }
  });
  el.addEventListener('keydown', (e) => {
    if (e.target === input) return;
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close({ refocus: true }); return; }
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches?.('.cn-card[data-project-id]')) {
      e.preventDefault();
      const pid = e.target.dataset.projectId;
      close();
      _pm()?.openProject?.(pid);
      return;
    }
    const row = e.target.closest?.('.cn-row');
    if (row && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); _openRow(row); }
    else if (row && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); _moveSel(e.key === 'ArrowDown' ? 1 : -1, true); }
  });
  el.addEventListener('click', (e) => {
    const chip = e.target.closest('.cn-chip:not([data-act])');
    if (chip && _pop) {
      _pop.filter = _pop.filter === chip.dataset.filter ? 'all' : chip.dataset.filter;
      _pop.selSid = '';
      _renderPop(navModel());
      return;
    }
    const act = e.target.closest('[data-act]');
    if (act) { e.preventDefault(); _act(act.dataset.act, act); return; }
    const row = e.target.closest('.cn-row');
    if (row) { _openRow(row); return; }
    const card = e.target.closest('.cn-card[data-project-id]');
    if (card) { close(); _pm()?.openProject?.(card.dataset.projectId); }
  });
  el.addEventListener('mousemove', (e) => {
    const row = e.target.closest('.cn-row');
    if (row && _pop && row.dataset.sid !== _pop.selSid) _select(row, false);
  });
}

function _rows() { return _pop ? [..._pop.el.querySelectorAll('.cn-row')] : []; }

function _select(row, scroll = true) {
  if (!_pop) return;
  for (const r of _pop.el.querySelectorAll('.cn-row.cn-sel')) { r.classList.remove('cn-sel'); r.setAttribute('aria-selected', 'false'); }
  const input = _pop.el.querySelector('.cn-input');
  if (!row) { _pop.selSid = ''; input?.removeAttribute('aria-activedescendant'); return; }
  row.classList.add('cn-sel');
  row.setAttribute('aria-selected', 'true');
  _pop.selSid = row.dataset.sid || row.dataset.pid || '';
  if (input && row.id) input.setAttribute('aria-activedescendant', row.id);
  if (scroll) row.scrollIntoView({ block: 'nearest' });
}

function _moveSel(step, focusRow = false) {
  const rows = _rows();
  if (!rows.length) return;
  let i = rows.findIndex((r) => r.classList.contains('cn-sel'));
  i = i < 0 ? (step > 0 ? 0 : rows.length - 1) : (i + step + rows.length) % rows.length;
  _select(rows[i]);
  if (focusRow) rows[i].focus({ preventScroll: true });
}

function _activateSel() {
  const rows = _rows();
  const sel = rows.find((r) => r.classList.contains('cn-sel'));
  if (!sel && _pop?.kind === 'projects') {
    const card = _pop.el.querySelector('.cn-card[data-project-id]');
    if (card) { const pid = card.dataset.projectId; close(); _pm()?.openProject?.(pid); return; }
  }
  const row = sel || rows[0];
  if (row) _openRow(row);
}

function _openRow(row) {
  const sid = row.dataset.sid;
  const pid = row.dataset.pid;
  close();
  if (pid) { _pm()?.openProject?.(pid); return; }
  if (sid) {
    try { window.odyDockAreas?.revealChat?.(); } catch (_) { /* no dock areas */ }
    sessionModule.selectSession(sid);
  }
}

function _act(what, el) {
  const pm = _pm();
  switch (what) {
    case 'all-chats': close(); openWindow('chats'); break;
    case 'archive': close(); openWindow('archive', { kind: 'chats' }); break;
    case 'home': close(); window.homeDashboard?.goHome?.(); break;
    case 'project': close(); pm?.openProject?.(el.dataset.pid, el.dataset.tab || undefined); break;
    case 'project-chat': close(); pm?.newChatInProject?.(el.dataset.pid); break;
    case 'new-project': close(); pm?.openNewProjectDialog?.(); break;
    case 'all-projects': close(); openWindow('projects'); break;
    case 'archived-projects': close(); openWindow('archive', { kind: 'projects' }); break;
    default: break;
  }
}


function _fetchArchivedSoon(q) {
  clearTimeout(_archTimer);
  _archTimer = setTimeout(() => _fetchArchived(q), ARCHIVE_SEARCH_MS);
}

async function _fetchArchived(q) {
  if (!_pop || _pop.kind !== 'chats') return;
  const seq = ++_archSeq;
  const arch = _pop.arch;
  arch.loading = true;
  const limit = q ? 20 : 50;
  try {
    const data = await apiJson(`/api/sessions/archived?limit=${limit}&sort=recent&search=${encodeURIComponent(q)}`);
    if (seq !== _archSeq || !_pop || _pop.arch !== arch) return;
    arch.q = q;
    arch.items = (data.sessions || []).map((s) => ({ ...s, archived: true }));
    if (!q) arch.total = Number(data.total || 0);
    arch.failed = false;
  } catch (_) {
    if (seq !== _archSeq || !_pop || _pop.arch !== arch) return;
    arch.failed = true;
  }
  arch.loading = false;
  _renderPop(navModel());
}


function _renderPop(m) {
  if (!_pop) return;
  if (_pop.kind === 'chats') _renderChats(m);
  else _renderProjects(m);
  const rows = _rows();
  const keep = _pop.selSid && rows.find((r) => (r.dataset.sid || r.dataset.pid) === _pop.selSid);
  if (keep) _select(keep, false);
  else if ((_pop.query.trim() || _pop.mode !== 'sheet') && rows.length && document.activeElement === _pop.el.querySelector('.cn-input')) _select(rows[0], false);
}

/** Chip lists: plain chats; a query searches every chat (project ones tagged). */
function _filtered(m, filter, q = '') {
  const st = (s) => m.states.get(s.id);
  const by = { running: (s) => st(s)?.running, needs: (s) => st(s)?.needs, favs: (s) => s.is_important,
    unread: (s) => _isUnread(s, st(s)) };
  const f = by[filter];
  const base = q ? m.chats : m.plain;
  return f ? base.filter(f) : base;
}

function _renderChats(m) {
  const el = _pop.el;
  const q = _pop.query.trim();
  const sheet = _pop.mode === 'sheet';
  const arch = _pop.arch;
  const count = { all: m.plain.length, archived: arch.total };
  for (const k of ['running', 'needs', 'favs', 'unread']) count[k] = _filtered(m, k).length;
  _morph(el.querySelector('.cn-chips'), FILTERS
    .filter((f) => !(sheet && f.wide))
    .map((f) => {
      const on = _pop.filter === f.key;
      const n = count[f.key];
      const mark = f.dot ? `<span class="cn-dot cn-${f.dot}"></span>` : f.icon ? navIcon(f.icon, 12) : '';
      const what = f.act ? `data-act="${f.act}" title="${_esc(f.label)} chats (Archive &amp; Trash)"` : `data-filter="${f.key}" aria-pressed="${on}"`;
      return `<button type="button" class="cn-chip${on ? ' cn-on' : ''}" ${what}>${mark}${_esc(f.label)}${n != null ? ` <b>${n}</b>` : ''}</button>`;
    }).join(''));

  const body = el.querySelector('.cn-body');
  const scroll = [...body.querySelectorAll('.cn-col')].map((c) => c.scrollTop);
  let html = '';
  if (q || _pop.filter !== 'all') {
    const list = _filtered(m, _pop.filter, q).filter((s) => matches(s, q)).sort((a, b) => lastActive(b) - lastActive(a));
    const label = FILTERS.find((f) => f.key === _pop.filter)?.label || 'Chats';
    html = `<div class="cn-cols cn-one"><div class="cn-col" role="listbox" aria-label="${_esc(q ? 'Matching chats' : label)}">${_head(_pop.filter === 'all' ? 'Chats' : label, list.length)}`
      + (list.length ? list.slice(0, 80).map((s) => _row(s, m, { tag: true })).join('')
        : `<div class="cn-empty">${_pop.filter === 'unread' && !q ? 'No unread chats.' : 'No chat matches.'}</div>`);
    if (q && _pop.filter === 'all') {
      const ai = arch.q === q ? arch.items : [];
      html += _head('Archived', ai.length || null)
        + (ai.length ? ai.map((s) => _row(s, m, { proj: false })).join('')
          : `<div class="cn-empty">${arch.loading || arch.q !== q ? 'Searching the archive…' : 'No archived chat matches.'}</div>`);
    }
    html += '</div></div>';
  } else {
    const attention = m.plain.filter((s) => m.states.has(s.id))
      .sort((a, b) => (Number(!!m.states.get(b.id).needs) - Number(!!m.states.get(a.id).needs)) || (lastActive(b) - lastActive(a)));
    const att = new Set(attention.map((s) => s.id));
    const favs = m.plain.filter((s) => s.is_important && !att.has(s.id)).sort((a, b) => lastActive(b) - lastActive(a));
    const fav = new Set(favs.map((s) => s.id));
    const byId = new Map(m.plain.map((s) => [s.id, s]));
    const opened = m.opened.map((id) => byId.get(id)).filter((s) => s && !att.has(s.id) && !fav.has(s.id)).slice(0, OPENED_ROWS);
    const recent = m.plain.filter((s) => !att.has(s.id) && !fav.has(s.id)).sort((a, b) => lastActive(b) - lastActive(a)).slice(0, RECENT_ROWS);
    const days = groupByDay(recent).map((g) => _head(g.label) + g.items.map((s) => _row(s, m)).join('')).join('');
    const attHtml = attention.length ? _head('Running · needs you') + attention.map((s) => _row(s, m, { tag: sheet })).join('') : '';
    const favHtml = favs.length ? _head('Favourites') + favs.map((s) => _row(s, m)).join('') : '';
    if (sheet) {
      html = `<div class="cn-cols cn-one"><div class="cn-col" role="listbox" aria-label="Chats">${attHtml}${favHtml}${days || '<div class="cn-empty">No chats yet.</div>'}</div></div>`;
    } else {
      const left = attHtml + favHtml + (opened.length ? _head('Opened lately') + opened.map((s) => _row(s, m)).join('') : '');
      html = `<div class="cn-cols"><div class="cn-col cn-left" role="listbox" aria-label="Running, favourites and opened lately">${left || '<div class="cn-empty">Nothing running or pinned.</div>'}</div>`
        + `<div class="cn-col" role="listbox" aria-label="Recent chats">${days || '<div class="cn-empty">No chats yet.</div>'}</div></div>`;
    }
  }
  _morph(body, html);
  if (_pop.filter === 'unread') _unreadBar(body, count.unread);
  body.querySelectorAll('.cn-col').forEach((c, i) => { if (scroll[i]) c.scrollTop = scroll[i]; });
  _morph(el.querySelector('.cn-foot'),
    `<button type="button" class="cn-link" data-act="home">${navIcon('home')}Home</button>`
    + `<button type="button" class="cn-link" data-act="all-chats">${navIcon('list')}All chats… (${m.plain.length})</button>`
    + (sheet ? '' : '<span class="cn-sp"></span><span class="cn-hint">↑↓ Enter · type to filter</span>'));
}

function _unreadBar(body, n) {
  if (!_pop.unreadBar) {
    _pop.unreadBar = newSinceBar(UNREAD_LIST, { label: 'Mark all read', word: 'unread', toast: 'Marked all read',
      onMarkAll: () => { _unread = { ids: new Set(), since: _unread.since }; _changed(); _loadUnread(); },
      onUndone: () => _loadUnread() });
    _pop.unreadBar.classList.add('cn-unread-bar');
    _pop.unreadBar.style.padding = 'var(--space-1) var(--space-3)';
  }
  _pop.unreadBar.update({ count: n, since: _unread.since });
  body.querySelector('.cn-col')?.prepend(_pop.unreadBar);
}

function _renderProjects(m) {
  const el = _pop.el;
  const q = _pop.query.trim();
  const byId = new Map(m.chats.map((s) => [s.id, s]));
  const cards = [];
  for (const p of m.projects) {
    const chats = (p.chat_ids || []).map((id) => byId.get(id)).filter(Boolean).sort((a, b) => lastActive(b) - lastActive(a));
    const nameHit = matches({ name: [p.name, p.category || ''].join(' '), tags: p.nav?.tags || [] }, q);
    const shown = q && !nameHit ? chats.filter((s) => matches(s, q)) : chats;
    if (q && !nameHit && !shown.length) continue;
    const at = Math.max(Date.parse(p.last_activity || '') || 0, ...chats.map(lastActive));
    cards.push({ p, chats, shown, at });
  }
  cards.sort((a, b) => b.at - a.at);
  const ps = projectStates(m);
  const body = el.querySelector('.cn-body');
  const scroll = body.scrollTop;
  _morph(body, cards.length ? `<div class="cn-cards">${cards.map(({ p, chats, shown, at }) => {
    const lead = p.lead && p.lead.status === 'active';
    const needs = ps.needIds.has(p.id);
    const n = chats.length;
    const ago = agoShort(at ? new Date(at).toISOString() : '');
    const more = n > PROJECT_CHATS_SHOWN ? `<button type="button" class="cn-link" data-act="project" data-pid="${_esc(p.id)}" data-tab="chats">All ${n} chats</button><span class="cn-muted">·</span>` : '';
    return `<div class="cn-card" data-project-id="${_esc(p.id)}" tabindex="0" aria-label="Open project ${_esc(p.name)}" title="Open project ${_esc(p.name)}" style="--cn-pc:${projectColor(p.id)}">`
      + `<div class="cn-card-h"><span class="cn-ic">${navIcon('project')}</span><button type="button" class="cn-card-name" data-act="project" data-pid="${_esc(p.id)}" tabindex="-1">${_esc(p.name)}</button>`
      + `${lead ? '<span class="cn-tag cn-tag-run">lead running</span>' : ''}${needs ? '<span class="cn-tag cn-tag-need">needs you</span>' : ''}</div>`
      + `<div class="cn-card-sub">${n} chat${n === 1 ? '' : 's'}${ago ? ` · active ${ago === 'now' ? 'now' : ago + ' ago'}` : ''}</div>`
      + `<div role="listbox" aria-label="Chats in ${_esc(p.name)}">${shown.slice(0, PROJECT_CHATS_SHOWN).map((s) => _row(s, m, { proj: false })).join('')}</div>`
      + `<div class="cn-card-foot">${more}<button type="button" class="cn-link" data-act="project-chat" data-pid="${_esc(p.id)}">${navIcon('plus', 12)}New chat</button><span class="cn-muted">·</span>`
      + `<button type="button" class="cn-link" data-act="project" data-pid="${_esc(p.id)}">Open project ›</button></div></div>`;
  }).join('')}</div>` : `<div class="cn-empty cn-empty-wide">${q ? 'No project matches.' : 'No projects yet.'}</div>`);
  body.scrollTop = scroll;
  _morph(el.querySelector('.cn-foot'),
    `<button type="button" class="cn-link" data-act="new-project">${navIcon('plus')}New project</button>`
    + `<button type="button" class="cn-link" data-act="all-projects">${navIcon('list')}All projects… (${m.projects.length})</button>`
    + `<button type="button" class="cn-link" data-act="archived-projects">${navIcon('archive')}Archived projects</button>`);
}


function _wireBar() {
  for (const id of [CHATS_BTN, PROJECTS_BTN]) {
    const b = _byId(id);
    if (!b || b.dataset.cnWired) continue;
    b.dataset.cnWired = '1';
    const kind = id === PROJECTS_BTN ? 'projects' : 'chats';
    b.addEventListener('click', (e) => {
      if (_isOpen(kind) && _pop.anchor === b) { close(); return; }
      _open(kind, { anchor: b, mode: 'menu', focus: e.detail === 0 });
    });
    b.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowDown') return;
      e.preventDefault();
      if (!_isOpen(kind)) _open(kind, { anchor: b, mode: 'menu', focus: true });
      else _pop.el.querySelector('.cn-input')?.focus();
    });
  }
}

function _syncBar(m = null) {
  const chatsBtn = _byId(CHATS_BTN);
  const projBtn = _byId(PROJECTS_BTN);
  if (!chatsBtn || !projBtn) return;
  m = m || navModel();
  let run = 0;
  let need = 0;
  for (const s of m.plain) { const st = m.states.get(s.id); if (st?.running) run++; else if (st?.needs) need++; }
  const ready = !!getWindowBadge('chats')?.dot;
  const cnt = chatsBtn.querySelector('.tcm-counts');
  const html = (run ? `<span class="cn-dot cn-run"></span><span class="tcm-n">${run}</span>` : '')
    + (need ? `<span class="cn-dot cn-need"></span><span class="tcm-n">${need}</span>` : '')
    + (ready && !run && !need ? '<span class="cn-dot cn-ready"></span>' : '');
  if (cnt && cnt.innerHTML !== html) cnt.innerHTML = html;
  const label = `Chats${run ? `, ${run} running` : ''}${need ? `, ${need} need${need === 1 ? 's' : ''} you` : ''}${ready ? ', a chat is ready' : ''} (Ctrl+E)`;
  if (chatsBtn.getAttribute('aria-label') !== label) { chatsBtn.setAttribute('aria-label', label); chatsBtn.title = label; }
  const ps = projectStates(m);
  const prun = ps.running;
  const pneed = ps.needs;
  const pc = projBtn.querySelector('.tcm-counts');
  const phtml = (prun ? '<span class="cn-dot cn-run"></span>' : '') + (pneed ? '<span class="cn-dot cn-need"></span>' : '');
  if (pc && pc.innerHTML !== phtml) pc.innerHTML = phtml;
  const plabel = `Projects${prun ? `, ${prun} running` : ''}${pneed ? `, ${pneed} need${pneed === 1 ? 's' : ''} you` : ''}`;
  if (projBtn.getAttribute('aria-label') !== plabel) { projBtn.setAttribute('aria-label', plabel); projBtn.title = plabel; }
}


const _dotIds = new Set();
let _dotTimer = 0;
let _dotLast = 0;
async function _readDots() {
  _dotTimer = 0;
  _dotLast = Date.now();
  let have = [];
  try { have = sessionModule.getSessions() || []; } catch (_) { have = []; }
  const known = new Set(have.map(s => String(s.id)));
  const ids = [..._dotIds].filter(id => known.has(id));
  _dotIds.clear();
  if (!ids.length) return;
  let rows;
  try { rows = await apiJson(`/api/sessions?ids=${encodeURIComponent(ids.join(','))}`); } catch (_) { return; }
  if (!Array.isArray(rows)) return;
  const was = statusSig(have.filter(s => ids.includes(String(s.id))));
  const now = statusSig(rows);
  const changed = ids.filter(id => now.has(id) && now.get(id) !== was.get(id));
  if (changed.length) { try { await sessionModule.refreshSessionRows(changed); } catch (_) { /* next ping */ } }
}
function _onStatusPing(ping) {
  if (!Array.isArray(ping.ids) || ping.resync) return;
  ping.ids.forEach(id => _dotIds.add(String(id)));
  if (_dotTimer) return;
  _dotTimer = setTimeout(_readDots, Math.max(0, DOTS_MS - (Date.now() - _dotLast)));
}

function _init() {
  const list = _byId('session-list');
  if (list) new MutationObserver(_changed).observe(list, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
  registerContextMenu('#chat-nav-chats .cn-row, #chat-nav-projects .cn-row', (row) => sessionModule.chatMenuItems(row.dataset.sid),
    { skip: (row) => row.dataset.archived === '1' });
  for (const ev of ['outis:chats-drawn', 'outis:needs-you-state', 'outis:projects-changed', 'outis:chat-busy-change', 'outis:chat-user-wrote']) window.addEventListener(ev, _changed);
  window.addEventListener('outis:chat-switched', (e) => { _noteOpened(e?.detail?.to); _changed(); });
  onBadges((key) => { if (key === 'chats') _changed(); });
  window.addEventListener('outis:server-prefs', () => { _opened = readOpened(); _changed(); });

  document.addEventListener('pointerdown', (e) => {
    if (!_pop) return;
    const t = e.target;
    if (_pop.el.contains(t)) return;
    if (t instanceof Element && t.closest(`#${CHATS_BTN}, #${PROJECTS_BTN}, #recent-strip-more`)) return;
    if (t instanceof Element && t.closest('#toast')) return;
    close();
  }, true);
  window.addEventListener('resize', () => {
    if (_pop && window.innerWidth !== _pop.w0) close();
  });

  try { liveSubscribe('status', _onStatusPing); } catch (_) { /* no feed */ }
  try {
    liveSubscribe('chats', (ping) => {
      if (_pop?.kind !== 'chats') return;
      if (ping?.resync || (Array.isArray(ping?.what) && ping.what.includes('seen'))) _loadUnread();
    });
  } catch (_) { /* no feed */ }
  _wireBar();
  _syncBar();
  const cur = navModel().current;
  if (cur && _opened[0] !== cur) _noteOpened(cur);
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _init, { once: true });
  else _init();
}

const chatSwitcher = { openChats, openProjectsMenu, openProjectSwitcher, toggleSwitcher, close, isOpen, navModel, onNavChange };
try { window.chatSwitcher = chatSwitcher; } catch (_) { /* no window */ }
export default chatSwitcher;
