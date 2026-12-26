import vaultGraph from './graph.js';
import { localLinksHtml, setLocalLinks } from '../ui/widgets/graphView.js';
import { INTERNAL_FOLDERS, setInternalFolders, isInternalShown, setInternalShown, openPage, openWiki } from './libraryWiki.js';
import { renderEmpty } from '../ui/widgets/libraryChrome.js';
import { renderLoading, renderError } from '../ui/widgets/panelStates.js';
import { watch as liveWatch } from '../ui/live.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { clamp } from '../ui/widgets/placement.js';

const NEW_PAGE_FOLDER = 'Inbox';
const TOP_FOLDERS = 8;
const TOP_TAGS = 10;
const MAX_DEPTH = 4;
const MATCHES = 8;

let _el = null;
let _graph = null;
let _data = null;
let _pending = null;
let _moreFolders = false;
let _moreTags = false;
const _f = { orphans: true, unresolved: true, archived: false, folder: '', tag: '', focus: '', depth: 1 };
const FILTERS_OPEN_KEY = 'outis-graph-filters-open';
const DESC = 'Links between wiki pages; dashed = a shared name, dotted = an entity linked to a memory or note. Type to highlight pages, Enter to focus one; click a page to open it.';

function _filtersOpen() { return Storage.getBool(FILTERS_OPEN_KEY); }

/** Filters differing from the defaults (badge count). */
function _activeFilters() {
  return [_f.folder, _f.tag, !_f.orphans, !_f.unresolved, _f.archived, isInternalShown()].filter(Boolean).length;
}

const ICON = {
  reset: icon('rotate-ccw', { size: 12 }),
  minus: icon('minus', { size: 11 }),
  plus: icon('plus', { size: 11 }),
  help: icon('info', { size: 13 }),
  filter: icon('funnel', { size: 12 }),
  close: icon('x', { size: 10 }),
};


function _live() { return !!(_el && _el.isConnected); }

/** Request Graph tab with tag filter and / or focused page (path or id). */
export function requestGraph(opts = {}) {
  _pending = { tag: opts.tag || '', focus: opts.focus || '' };
  if (_live() && _el.offsetParent !== null) { _applyPending(); _draw(); }
}

function _applyPending() {
  const req = _pending;
  _pending = null;
  if (!req) return;
  _f.tag = req.tag || '';
  if (req.focus && _data) {
    const n = _data.nodes.find(x => x.id === req.focus || x.path === req.focus);
    _f.focus = n ? n.id : '';
  } else {
    _f.focus = '';
  }
}

function _hidden() { return isInternalShown() ? [] : INTERNAL_FOLDERS; }

function _visibleBase() {
  return vaultGraph.filterGraph(_data, { ..._f, folder: '', tag: '', hidden: _hidden(), keep: '' }).nodes;
}

/** Nodes and edges for current filters. */
export function currentView() {
  if (!_data) return { nodes: [], edges: [] };
  const sub = vaultGraph.filterGraph(_data, {
    ..._f, hidden: _hidden(), keep: _f.focus,
    orphans: _f.focus ? true : _f.orphans,
  });
  return _f.focus ? vaultGraph.localView(sub, _f.focus, _f.depth) : sub;
}

function _ranked(values) {
  const counts = new Map();
  for (const v of values) counts.set(v, (counts.get(v) || 0) + 1);
  return [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

function _chipRow(row, items, active, limit, more, kind, label) {
  const shown = more ? items : items.slice(0, limit);
  if (active && !shown.some(([v]) => v === active)) shown.push([active, 0]);
  row.innerHTML = '';
  if (!items.length) { row.hidden = true; return; }
  row.hidden = false;
  const head = document.createElement('span');
  head.className = 'lib-graph-chip-label';
  head.textContent = label;
  row.appendChild(head);
  for (const [value, count] of shown) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'doclib-chip lib-graph-chip' + (value === active ? ' active' : '');
    b.dataset[kind] = value;
    b.setAttribute('aria-pressed', value === active ? 'true' : 'false');
    b.title = count ? `${count} page${count === 1 ? '' : 's'}` : '';
    b.textContent = kind === 'tag' ? '#' + value : value;
    row.appendChild(b);
  }
  if (items.length > limit) {
    const m = document.createElement('button');
    m.type = 'button';
    m.className = 'doclib-chip lib-graph-more';
    m.dataset.more = kind;
    m.textContent = more ? 'Fewer' : `+${items.length - limit} more`;
    row.appendChild(m);
  }
}

function _syncControls() {
  if (!_live() || !_data) return;
  const base = _visibleBase();
  const folders = _ranked(base.filter(n => n.kind !== 'unresolved' && n.folder).flatMap((n) => {
    const parts = n.folder.split('/');
    return parts.map((_, i) => parts.slice(0, i + 1).join('/'));
  }));
  const tags = _ranked(base.flatMap(n => n.tags || []));
  _chipRow(_el.querySelector('.lib-graph-folders'), folders, _f.folder, TOP_FOLDERS, _moreFolders, 'folder', 'Folders');
  _chipRow(_el.querySelector('.lib-graph-tags'), tags, _f.tag, TOP_TAGS, _moreTags, 'tag', 'Tags');
  _el.querySelectorAll('[data-toggle]').forEach((b) => {
    const k = b.dataset.toggle;
    const on = k === 'internal' ? isInternalShown() : !!_f[k];
    b.classList.toggle('active', on);
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
  const n = _activeFilters();
  const badge = _el.querySelector('.lib-graph-filters-n');
  badge.textContent = n ? String(n) : '';
  badge.hidden = !n;
  const focus = _f.focus && _data.nodes.find(n => n.id === _f.focus);
  const fchip = _el.querySelector('.lib-graph-focus');
  fchip.hidden = !focus;
  if (focus) fchip.querySelector('.lib-graph-focus-name').textContent = focus.title;
  const local = _el.querySelector('.lib-graph-local');
  local.hidden = !focus;
  if (focus) local.innerHTML = localLinksHtml();
  const depth = _el.querySelector('.lib-graph-depth');
  depth.classList.toggle('disabled', !focus);
  depth.querySelector('.lib-graph-depth-n').textContent = String(_f.depth);
  depth.querySelector('[data-depth="-1"]').disabled = !focus || _f.depth <= 1;
  depth.querySelector('[data-depth="1"]').disabled = !focus || _f.depth >= MAX_DEPTH;
}

function _draw() {
  if (!_live() || !_data) return;
  _syncControls();
  _graph?.destroy();
  const view = currentView();
  const host = _el.querySelector('.lib-graph-host');
  const count = (_el.parentElement || _el).querySelector('.lib-graph-count');
  const unwritten = view.nodes.filter(n => n.kind === 'unresolved').length;
  const shown = view.nodes.length - unwritten;
  const allPages = _data.truncated ? _data.total : _data.nodes.filter(n => n.kind !== 'unresolved').length;
  const hidden = Math.max(0, allPages - shown);
  const more = `${unwritten ? ` + ${unwritten} not written` : ''}${hidden ? ` · ${hidden} hidden` : ''}${_data.truncated ? ' (most linked)' : ''}`;
  count.replaceChildren(`${shown} page${shown === 1 ? '' : 's'}`);
  if (more) {
    const tail = document.createElement('span');
    tail.className = 'lib-graph-count-more';
    tail.textContent = more;
    count.append(tail);
  }
  count.title = `${shown} page${shown === 1 ? '' : 's'}${more}`
    + (hidden ? '. Hidden: by Filters, archived, or in internal folders (Profile, Memory, Manual, ...)' : '');
  if (!view.nodes.length) {
    _graph = null;
    if (!_data.total) {
      renderEmpty(host, { icon: 'graph', text: 'No wiki pages yet, so no links to draw.', className: 'lib-graph-empty',
        action: { label: 'Open the wiki', onClick: () => openWiki() } });
    } else {
      renderEmpty(host, { icon: 'search', text: 'No pages match these filters.', className: 'lib-graph-empty',
        action: { label: 'Reset filters', onClick: () => _reset() } });
    }
    return;
  }
  _graph = vaultGraph.renderGraph(host, view, { focusId: _f.focus || undefined, onOpen: _openNode,
    key: _f.focus ? 'wiki-focus' : 'wiki' });
  host._graph = _graph;
  const q = _el.querySelector('.lib-graph-search')?.value.trim();
  if (q) _graph.search(q);
}

async function _openNode(node) {
  if (node.kind === 'unresolved') {
    try {
      const created = await apiJson('/api/vault/page', {
        method: 'POST', body: { folder: NEW_PAGE_FOLDER, title: node.title }, fallback: 'Could not create the page',
      });
      openPage(created.path);
      vaultGraph.loadGraph(true).catch(() => {});
    } catch (err) { window.uiModule?.showToast?.(err.message); }
    return;
  }
  if (node.path) openPage(node.path);
}

function _matches(q) {
  if (!_data || !q) return [];
  const s = q.toLowerCase();
  const hidden = new Set(_hidden());
  const pages = _data.nodes.filter(n => n.kind !== 'unresolved');
  const score = (n) => {
    const t = n.title.toLowerCase();
    if (t === s) return 0;
    if (t.startsWith(s)) return 1;
    if (t.includes(s)) return 2;
    if ((n.path || '').toLowerCase().includes(s)) return 3;
    return 9;
  };
  return pages.map(n => [score(n) + (hidden.has((n.folder || '').split('/')[0]) ? 0.5 : 0), n])
    .filter(([sc]) => sc < 9).sort((a, b) => a[0] - b[0] || b[1].degree - a[1].degree)
    .slice(0, MATCHES).map(([, n]) => n);
}

function _renderMatches(input, list) {
  const found = _matches(input.value.trim());
  list.innerHTML = found.map((n, i) => `<button type="button" class="lib-graph-match${i === 0 ? ' active' : ''}" data-id="${_esc(n.id)}" role="option">
      <span class="lib-graph-match-title">${_esc(n.title)}</span><span class="lib-graph-match-path">${_esc(n.folder || '')}</span></button>`).join('');
  list.hidden = !found.length;
}

function _focusOn(id) {
  _f.focus = id || '';
  if (_f.focus && !_f.depth) _f.depth = 1;
  _draw();
}

function _reset() {
  Object.assign(_f, { orphans: true, unresolved: true, archived: false, folder: '', tag: '', focus: '', depth: 1 });
  _moreFolders = false;
  _moreTags = false;
  const input = _el.querySelector('.lib-graph-search');
  input.value = '';
  _el.querySelector('.lib-graph-matches').hidden = true;
  _draw();
}

function _build(panel) {
  const head = document.createElement('div');
  head.className = 'lib-graph-head';
  head.innerHTML = `
    <div class="lib-tab-head">
      <h2>${icon('graph', { size: null, cls: 'doclib-section-title-icon' })}Graph <span class="memory-count lib-graph-count"></span>
        <button type="button" class="memory-toolbar-btn lib-graph-help" title="${DESC}" aria-label="About the graph: ${DESC}">${ICON.help}</button></h2>
      <span class="lib-tab-head-actions">
        <button type="button" class="memory-toolbar-btn lib-graph-reset" title="Clear focus and filters">${ICON.reset}<span>Reset</span></button>
      </span>
    </div>
`;
  panel.appendChild(head);
  const el = document.createElement('div');
  el.className = 'lib-graph';
  el.innerHTML = `
    <div class="lib-graph-bar">
      <div class="lib-graph-find">
        <input type="search" class="memory-search-input lib-graph-search" placeholder="Find or focus a page…" aria-label="Find or focus a page" autocomplete="off" role="combobox" aria-expanded="false">
        <div class="lib-graph-matches" role="listbox" hidden></div>
      </div>
      <span class="lib-graph-focus doclib-chip active" hidden><span class="lib-graph-focus-name"></span>
        <button type="button" class="lib-graph-unfocus" title="Show the whole graph" aria-label="Clear focus">${ICON.close}</button></span>
      <span class="lib-graph-depth disabled" title="Links away from the focused page">
        <button type="button" class="memory-toolbar-btn" data-depth="-1" aria-label="Less depth">${ICON.minus}</button>
        <span class="lib-graph-depth-label">Depth <span class="lib-graph-depth-n">1</span></span>
        <button type="button" class="memory-toolbar-btn" data-depth="1" aria-label="More depth">${ICON.plus}</button>
      </span>
      <span class="lib-graph-local" hidden></span>
      <button type="button" class="memory-toolbar-btn lib-graph-filters-btn" aria-expanded="false" aria-controls="lib-graph-filters" title="Folders, tags and toggles">${ICON.filter}<span>Filters</span><span class="memory-count lib-graph-filters-n" hidden></span></button>
    </div>
    <div class="lib-graph-filters" id="lib-graph-filters" hidden>
    <div class="lib-graph-chips lib-graph-toggles">
      <button type="button" class="doclib-chip lib-graph-chip" data-toggle="orphans" title="Pages with no links">Orphans</button>
      <button type="button" class="doclib-chip lib-graph-chip" data-toggle="unresolved" title="Links to pages that don't exist yet">Unresolved</button>
      <button type="button" class="doclib-chip lib-graph-chip" data-toggle="archived" title="Archived pages">Archived</button>
      <button type="button" class="doclib-chip lib-graph-chip" data-toggle="internal" title="Show internal folders">Internal folders</button>
    </div>
    <div class="lib-graph-chips lib-graph-folders"></div>
    <div class="lib-graph-chips lib-graph-tags"></div>
    </div>
    <div class="lib-graph-host vault-graph-host"></div>`;
  panel.appendChild(el);
  const setFilters = (open) => {
    el.querySelector('.lib-graph-filters').hidden = !open;
    const b = el.querySelector('.lib-graph-filters-btn');
    b.setAttribute('aria-expanded', open ? 'true' : 'false');
    b.classList.toggle('active', open);
  };
  setFilters(_filtersOpen());

  const onClick = (e) => {
    const t = e.target.closest('button');
    if (!t || !panel.contains(t) || t.closest('.lib-empty, .graph-view-ctl, .graph-view-panel, .graph-view-legend, .graph-view-time')) return;
    if (t.dataset.gvLocal) {
      const k = t.dataset.gvLocal;
      setLocalLinks({ [k]: t.getAttribute('aria-pressed') !== 'true' });
    } else if (t.dataset.toggle) {
      const k = t.dataset.toggle;
      if (k === 'internal') setInternalShown(!isInternalShown());
      else _f[k] = !_f[k];
    } else if (t.dataset.folder !== undefined) {
      _f.folder = _f.folder === t.dataset.folder ? '' : t.dataset.folder;
    } else if (t.dataset.tag !== undefined) {
      _f.tag = _f.tag === t.dataset.tag ? '' : t.dataset.tag;
    } else if (t.dataset.more) {
      if (t.dataset.more === 'folder') _moreFolders = !_moreFolders;
      else _moreTags = !_moreTags;
      _syncControls();
      return;
    } else if (t.dataset.depth) {
      _f.depth = clamp(_f.depth + Number(t.dataset.depth), 1, MAX_DEPTH);
    } else if (t.classList.contains('lib-graph-unfocus')) {
      _f.focus = '';
    } else if (t.classList.contains('lib-graph-filters-btn')) {
      const open = el.querySelector('.lib-graph-filters').hidden;
      setFilters(open);
      Storage.setBool(FILTERS_OPEN_KEY, open);
      return;
    } else if (t.classList.contains('lib-graph-help')) {
      return;
    } else if (t.classList.contains('lib-graph-reset')) {
      _reset();
      return;
    } else if (t.classList.contains('lib-graph-match')) {
      const input = el.querySelector('.lib-graph-search');
      input.value = '';
      el.querySelector('.lib-graph-matches').hidden = true;
      input.setAttribute('aria-expanded', 'false');
      _focusOn(t.dataset.id);
      return;
    } else {
      return;
    }
    _draw();
  };
  el.addEventListener('click', onClick);
  head.addEventListener('click', onClick);

  const input = el.querySelector('.lib-graph-search');
  const list = el.querySelector('.lib-graph-matches');
  input.addEventListener('input', () => {
    _renderMatches(input, list);
    _graph?.search?.(input.value);
    input.setAttribute('aria-expanded', list.hidden ? 'false' : 'true');
  });
  input.addEventListener('keydown', (e) => {
    const items = [...list.querySelectorAll('.lib-graph-match')];
    const cur = items.findIndex(b => b.classList.contains('active'));
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (!items.length) return;
      e.preventDefault();
      const next = (cur + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
      items.forEach((b, i) => b.classList.toggle('active', i === next));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const pick = items[cur >= 0 ? cur : 0];
      if (pick) pick.click();
    } else if (e.key === 'Escape' && !list.hidden) {
      e.stopPropagation();
      list.hidden = true;
      input.setAttribute('aria-expanded', 'false');
    }
  });
  input.addEventListener('blur', () => setTimeout(() => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); }, 150));
  return el;
}

/** Graph tab shown (documentLibrary._switchLibTab). */
export async function mountGraph(panel) {
  if (!panel) return;
  let el = panel.querySelector('.lib-graph');
  if (!el) el = _build(panel);
  _el = el;
  const _host = el.querySelector('.lib-graph-host');
  if (_host && !_host.querySelector('svg, canvas')) renderLoading(_host, 'Loading graph…');
  try {
    _data = await vaultGraph.loadGraph(true);
  } catch (err) {
    renderError(_host, { text: "Couldn't load the graph.", error: err, className: 'lib-graph-empty', onRetry: () => mountGraph(panel) });
    return;
  }
  if (!_live()) return;
  setInternalFolders(_data.internal);
  const chip = el.querySelector('[data-toggle="internal"]');
  if (chip && INTERNAL_FOLDERS.length) chip.title = `Show internal folders (${INTERNAL_FOLDERS.join(', ')})`;
  _applyPending();
  if (_f.focus && !_data.nodes.some(n => n.id === _f.focus)) _f.focus = '';
  _draw();
  _liveOn();
}

let _liveOff = null;
let _pressed = false;
function _liveOn() {
  if (_liveOff || !_el) return;
  _el.addEventListener('pointerdown', () => { _pressed = true; });
  window.addEventListener('pointerup', () => { _pressed = false; });
  _liveOff = liveWatch(['wiki'], async () => {
    if (_pressed) return;
    let data;
    try { data = await vaultGraph.loadGraph(true); } catch (_) { return; }
    if (!_live() || !data || JSON.stringify(data) === JSON.stringify(_data)) return;
    _data = data;
    if (_f.focus && !_data.nodes.some(n => n.id === _f.focus)) _f.focus = '';
    _draw();
  }, { isOpen: () => _live() && !!_el.offsetParent, root: () => _el });
}

/** Library closing. */
export function unmountGraph() {
  _liveOff?.();
  _liveOff = null;
  _graph?.destroy();
  _graph = null;
  _el = null;
  _data = null;
}

const libraryGraph = { mountGraph, unmountGraph, requestGraph, currentView };
if (typeof window !== 'undefined') window.libraryGraph = libraryGraph;
export default libraryGraph;
