import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { errorText, emptyHtml, loadingHtml } from '../ui/widgets/panelStates.js';
import { quickAdd as saveQuickAdd } from '../chat/quickAdd.js';
import Storage from '../ui/boot/storage.js';
import { fmtDate } from '../ui/widgets/fmtTime.js';
import { slashTargets, windowByKey, openWindow, windowIcon } from '../ui/window/registry.js';
import { isWindowVisible, UI_VIS_STORAGE_KEY } from '../ui/window/uiVisibility.js?v=20261027b9';
import { clamp } from '../ui/widgets/placement.js';
import { lazyOpen } from '../ui/boot/lazyOpen.js';
import { pageCommands, recentPages } from '../vault/wikiNav.js';

let API_BASE = '';
let debounceTimer = null;
let searchAbort = null;
let selectedIndex = -1;
let results = [];

function el(id) { return document.getElementById(id); }

export function openSearch(opts = {}) {
  const overlay = el('search-overlay');
  if (!overlay) return;
  const openingHeight = window.innerHeight || document.documentElement.clientHeight;
  const openingTop = clamp(Math.round(openingHeight * 0.15), 56, 140);
  overlay.style.setProperty('--search-overlay-top', `${openingTop}px`);
  try { overlay.style.setProperty('z-index', String(topPortalZ()), 'important'); } catch (_) {}
  overlay.classList.remove('hidden');
  const input = el('search-input');
  if (input) {
    input.value = '';
    input.focus();
  }
  selectedIndex = -1;
  results = [];
  el('search-results').innerHTML = '';
  quickMode = !!(opts && opts.quickAdd);
  if (input) input.placeholder = quickMode ? QUICK_PLACEHOLDER : SEARCH_PLACEHOLDER;
  renderQuickAdd('');
  if (!quickMode) renderResults([], '');
}

export function openQuickAdd() { openSearch({ quickAdd: true }); }

export function closeSearch() {
  const overlay = el('search-overlay');
  if (!overlay) return;
  overlay.classList.add('hidden');
  cancelPendingSearch();
  el('search-results').innerHTML = '';
  selectedIndex = -1;
  results = [];
  quickMode = false;
  renderQuickAdd('');
}

export function isOpen() {
  const overlay = el('search-overlay');
  return overlay && !overlay.classList.contains('hidden');
}

var escapeHtml = uiModule.esc;

const KIND_LABEL = {
  window: 'Open windows',
  'window-closed': 'Windows',
  'wiki-recent': 'Recent pages',
  'page-command': 'Page commands',
  chat: 'Chats', wiki: 'Wiki', memory: 'Memories', entity: 'Entities', todo: 'Tasks',
  doc: 'Documents', research: 'Research', automation: 'Automations',
  project: 'Projects', skill: 'Skills', email: 'Email', image: 'Gallery',
};
const HREF_KIND_WINDOW = { project: 'projects', skill: 'skills', email: 'email', image: 'gallery' };
let lastQuery = '';
let seq = 0;

// Quick add line as note (wiki Inbox), task or memory; type picked by chips, never parsed.
const SEARCH_PLACEHOLDER = 'Search chats, wiki, tasks, projects, email…';
const QUICK_PLACEHOLDER = 'Quick add: type a line, pick what it becomes…';
const QUICK_KINDS = [
  { kind: 'note', label: 'Note' },
  { kind: 'task', label: 'Task' },
  { kind: 'memory', label: 'Memory' },
];
let quickMode = false;
let quickKind = 'note';
let quickBusy = false;

function renderQuickAdd(text) {
  const bar = el('search-quickadd');
  if (!bar) return;
  if (!text && !quickMode) { bar.classList.add('hidden'); bar.innerHTML = ''; return; }
  bar.classList.remove('hidden');
  bar.innerHTML = `<span class="palette-quickadd-label">${text ? 'Add as' : 'Quick add as'}</span>` +
    QUICK_KINDS.map(k => `<button type="button" class="palette-quickadd-kind${k.kind === quickKind ? ' active' : ''}" data-kind="${k.kind}" aria-pressed="${k.kind === quickKind}"${text ? '' : ' disabled'}>${escapeHtml(k.label)}</button>`).join('') +
    (quickMode ? '<span class="palette-quickadd-label palette-quickadd-keys"><kbd>Tab</kbd> type <kbd>Enter</kbd> add</span>' : '');
  bar.querySelectorAll('.palette-quickadd-kind').forEach(btn => {
    btn.addEventListener('mousedown', (e) => e.preventDefault());
    btn.addEventListener('click', () => { quickKind = btn.dataset.kind; quickAdd(quickKind); });
  });
}

function _cycleQuickKind(step) {
  const i = QUICK_KINDS.findIndex(k => k.kind === quickKind);
  quickKind = QUICK_KINDS[(i + step + QUICK_KINDS.length) % QUICK_KINDS.length].kind;
  renderQuickAdd((el('search-input')?.value || '').trim());
}

export async function quickAdd(kind, textArg) {
  const input = el('search-input');
  const text = String(textArg ?? input?.value ?? '').trim();
  if (!text || quickBusy) return null;
  quickBusy = true;
  try {
    const out = await saveQuickAdd(kind, text);
    closeSearch();
    uiModule.showToast?.(out.duplicate ? 'That memory is already saved' : `Added ${out.label}: ${out.title}`,
      out.open ? { action: 'Open', onAction: out.open, replay: { kind: 'open-page', args: { path: out.path, id: out.id } } } : undefined);
    return out.duplicate ? { kind, title: out.title, duplicate: true } : { kind, title: out.title };
  } catch (err) {
    uiModule.showToast?.(errorText(err, 'Could not add it.'));
    return null;
  } finally {
    quickBusy = false;
  }
}

function highlightMatch(text, query) {
  if (!query) return escapeHtml(text);
  const escaped = escapeHtml(text);
  const words = query.split(/\s+/).filter(Boolean).map(w => escapeHtml(w).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  if (!words.length) return escaped;
  const regex = new RegExp('(' + words.join('|') + ')', 'gi');
  return escaped.replace(regex, '<mark class="search-highlight">$1</mark>');
}

function _hint() {
  return '<div class="palette-hint"><span><kbd>Enter</kbd> open</span><span><kbd>Shift</kbd>+<kbd>Enter</kbd> attach to message</span><span><kbd>Alt</kbd>+<kbd>Enter</kbd> quick add</span></div>';
}

const WINDOW_STATE_LABEL = { fullscreen: 'Fullscreen', open: 'Open', background: 'In the background' };
function _windowShownByAppearance(w) {
  let state = {};
  state = Storage.getJSON(UI_VIS_STORAGE_KEY, {}) || {};
  const host = w.of ? windowByKey(w.of) : w;
  return !host || isWindowVisible(host.key, state);
}
function _commandGroups(query) {
  const q = String(query || '');
  if (!q) return [];
  const items = pageCommands(q.startsWith('>') ? q.slice(1) : q)
    .map(c => ({ kind: 'page-command', id: c.id, title: c.title, detail: c.detail || '', run: c.run }));
  return items.length ? [{ kind: 'page-command', items }] : [];
}
function _windowGroups(query) {
  if (String(query || '').startsWith('>')) return _commandGroups(query);
  let wins = [];
  try { wins = window.toolWindows?.list?.() || []; } catch (_) { wins = []; }
  const q = (query || '').toLowerCase();
  const match = (label) => !q || String(label || '').toLowerCase().includes(q);
  const openItems = wins
    .filter(w => match(w.label))
    .map(w => ({ kind: 'window', id: w.key, title: w.label, detail: WINDOW_STATE_LABEL[w.state] || '' }));
  const openKeys = new Set(wins.map(w => w.key));
  const closedItems = slashTargets()
    .filter(w => !openKeys.has(w.key) && match(w.label) && _windowShownByAppearance(w))
    .map(w => ({ kind: 'window', id: w.key, title: w.label, closed: true,
      detail: w.of ? `${windowByKey(w.of)?.label || w.of} view` : '' }));
  const out = _commandGroups(query);
  if (openItems.length) out.push({ kind: 'window', items: openItems });
  if (closedItems.length) out.push({ kind: 'window-closed', items: closedItems });
  return out;
}

function _windowIcon(key) {
  const w = windowByKey(key);
  const host = w?.of ? windowByKey(w.of) : w;
  const svg = windowIcon(host, { size: 14 });
  return `<span class="palette-icon" aria-hidden="true">${svg}</span>`;
}

function _plainTitle(t) {
  const s = String(t || '');
  return /^[a-z0-9]+(?:-[a-z0-9]+)+$/.test(s) ? s.replace(/-/g, ' ').replace(/^./, c => c.toUpperCase()) : s;
}
function _plainSnippet(t) {
  return String(t || '').replace(/[|\u2500-\u257f]+/g, ' ').replace(/\*\*|`+/g, '').replace(/^\s*(#{1,6}|>)\s+/, '').replace(/\s+/g, ' ').trim();
}
function _plainDetail(t) {
  const s = String(t || '');
  return /^\d{4}-\d{2}-\d{2}(?:[T ][\d:.]+Z?)?$/.test(s) ? (fmtDate(s) || s) : s;
}

/** Search in flight: "Searching…" row on top, the rows still shown dimmed. */
function _setSearching(on) {
  const box = el('search-results');
  if (!box) return;
  box.querySelector(':scope > .search-busy-row')?.remove();
  box.classList.toggle('search-stale', on);
  if (on) {
    box.setAttribute('aria-busy', 'true');
    box.insertAdjacentHTML('afterbegin', loadingHtml('Searching…').replace('class="lib-loading-row"', 'class="lib-loading-row search-busy-row"'));
  } else {
    box.removeAttribute('aria-busy');
  }
}

function renderResults(groups, query) {
  _setSearching(false);
  results = [];
  selectedIndex = -1;
  const container = el('search-results');
  if (!container) return;
  const winGroups = _windowGroups(query);
  if (winGroups.length) groups = [...winGroups, ...(groups || [])];
  if (!query) {
    const recent = recentPages().slice(0, 8).map(r => ({ kind: 'wiki', id: r.id, path: r.path, title: r.title,
      detail: r.path.includes('/') ? r.path.slice(0, r.path.lastIndexOf('/')) : '' }));
    if (recent.length) groups = [{ kind: 'wiki-recent', items: recent }, ...(groups || [])];
  }
  if (!groups || groups.length === 0) {
    container.innerHTML = query ? emptyHtml({ icon: 'search', text: 'No results found' }) : '';
    return;
  }
  let html = '';
  for (const group of groups) {
    html += `<div class="search-group-header" data-kind="${escapeHtml(group.kind)}">${escapeHtml(KIND_LABEL[group.kind] || group.kind)}</div>`;
    for (const item of group.items) {
      const idx = results.length;
      results.push(item);
      const icon = item.kind === 'window' ? _windowIcon(item.id)
        : (HREF_KIND_WINDOW[item.kind] ? _windowIcon(HREF_KIND_WINDOW[item.kind]) : '');
      const attach = item.ref_kind
        ? `<button type="button" class="palette-attach" data-index="${idx}" title="Attach to your next message" aria-label="Attach ${escapeHtml(item.title)} to your next message">Attach</button>`
        : (item.kind === 'window' ? '' : '<span class="palette-attach-slot" aria-hidden="true"></span>');
      html += `<div class="search-result-item palette-row" role="option" data-index="${idx}" data-kind="${escapeHtml(item.kind)}">
        ${icon}<div class="palette-main">
          <div class="palette-title">${highlightMatch(_plainTitle(item.title), query)}</div>
          ${item.snippet ? `<div class="palette-snippet">${highlightMatch(_plainSnippet(item.snippet), query)}</div>` : ''}
        </div>
        ${item.detail ? `<div class="palette-detail">${escapeHtml(_plainDetail(item.detail))}</div>` : ''}
        ${attach}
      </div>`;
    }
  }
  container.innerHTML = html + (results.some(r => r.kind !== 'window') ? _hint() : '');
  container.querySelectorAll('.palette-row').forEach(row => {
    row.addEventListener('click', (e) => {
      const i = Number(row.dataset.index);
      if (e.target.closest('.palette-attach')) attachResult(results[i]);
      else openResult(results[i]);
    });
  });
}

function _clickHref(href) {
  const root = el('chat-history') || document.body;
  const a = document.createElement('a');
  a.href = href;
  a.hidden = true;
  root.appendChild(a);
  a.click();
  a.remove();
}

function openResult(item) {
  if (!item) return;
  closeSearch();
  const id = item.id;
  switch (item.kind) {
    case 'page-command':
      try { item.run?.(); } catch (err) { console.warn('[palette] command', err); }
      break;
    case 'window':
      if (item.closed) openWindow(id);
      else window.toolWindows?.focus?.(id);
      break;
    case 'chat':
      if (sessionModule && sessionModule.selectSession) sessionModule.selectSession(id);
      break;
    case 'wiki':
      window.libraryModule?.openPage?.(item.path || null, id);
      break;
    case 'memory':
      window.dispatchEvent(new CustomEvent('outis:open-memory', { detail: { id } }));
      break;
    case 'entity':
      window.dispatchEvent(new CustomEvent('outis:open-entity', { detail: { id } }));
      break;
    case 'todo':
      window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: { id } }));
      break;
    case 'doc':
      _clickHref('#document-' + encodeURIComponent(id));
      break;
    case 'research':
      lazyOpen(() => import('../research/panel.js?v=20261027b9'), mod => (mod.openProject || mod.default?.openProject)?.(id), 'Research');
      break;
    case 'automation':
      _clickHref('#automation-' + encodeURIComponent(id));
      break;
    default:
      if (item.href) import('../ui/boot/lazyModules.js').then(L => L.openHref(item.href)).catch(err => console.warn('[palette] open', err));
  }
}

function attachResult(item) {
  if (!item || !item.ref_kind) return;
  const refs = window.contextRefs;
  if (!refs?.addRef) { uiModule.showToast?.('Attach is still loading; try again.'); return; }
  const added = refs.addRef({ kind: item.ref_kind, id: item.id, label: item.title });
  closeSearch();
  if (added) uiModule.showToast?.(`Attached ${item.title}`);
  el('message')?.focus();
}

function updateSelection() {
  const container = el('search-results');
  if (!container) return;
  const items = container.querySelectorAll('.search-result-item');
  items.forEach((item, i) => {
    item.classList.toggle('selected', i === selectedIndex);
    item.setAttribute('aria-selected', i === selectedIndex ? 'true' : 'false');
  });
  if (selectedIndex >= 0 && items[selectedIndex]) {
    items[selectedIndex].scrollIntoView({ block: 'nearest' });
  }
}

function handleKeydown(e) {
  if (!isOpen()) return;
  if (e.key === 'Enter' && (e.isComposing || e.keyCode === 229)) return;
  const count = results.length;
  if (quickMode && e.key === 'Tab') {
    e.preventDefault();
    _cycleQuickKind(e.shiftKey ? -1 : 1);
    return;
  }
  if (e.key === 'Enter' && (quickMode || e.altKey)) {
    e.preventDefault();
    quickAdd(quickKind);
    return;
  }
  if (e.key === 'ArrowDown') {
    e.preventDefault();
    selectedIndex = count > 0 ? Math.min(selectedIndex + 1, count - 1) : -1;
    updateSelection();
  } else if (e.key === 'ArrowUp') {
    e.preventDefault();
    selectedIndex = Math.max(selectedIndex - 1, 0);
    updateSelection();
  } else if (e.key === 'Enter') {
    e.preventDefault();
    const item = results[selectedIndex >= 0 ? selectedIndex : 0];
    if (!item) return;
    if (e.shiftKey) attachResult(item);
    else openResult(item);
  }
}

function cancelPendingSearch() {
  _setSearching(false);
  if (debounceTimer) clearTimeout(debounceTimer);
  debounceTimer = null;
  if (searchAbort) searchAbort.abort();
  searchAbort = null;
  seq++;
}

function handleInput(e) {
  const query = e.target.value.trim();
  lastQuery = query;
  cancelPendingSearch();
  renderQuickAdd(query);
  if (quickMode) return;
  if (!query) {
    seq++;
    renderResults([], '');
    return;
  }
  if (query.startsWith('>')) { seq++; renderResults([], query); return; }
  if (_windowGroups(query).length) renderResults([], query);
  else if (results.some(r => r.kind === 'window')) {
    results = [];
    selectedIndex = -1;
    const box = el('search-results');
    if (box) box.innerHTML = '';
  }
  const mine = ++seq;
  _setSearching(true);
  debounceTimer = setTimeout(async () => {
    debounceTimer = null;
    const ctrl = new AbortController();
    searchAbort = ctrl;
    try {
      const res = await fetch(`${API_BASE}/api/search/all?q=${encodeURIComponent(query)}&limit=5`,
        { credentials: 'same-origin', signal: ctrl.signal });
      if (mine !== seq) return;
      if (!res.ok) { _setSearching(false); return; }
      const data = await res.json();
      if (mine !== seq || query !== lastQuery) return;
      renderResults(data.groups || [], query);
    } catch (err) {
      if (err?.name !== 'AbortError') { console.error('Search error:', err); if (mine === seq) _setSearching(false); }
    } finally {
      if (searchAbort === ctrl) searchAbort = null;
    }
  }, 250);
}

export function init(apiBase) {
  API_BASE = apiBase || '';

  const input = el('search-input');
  if (input) {
    input.addEventListener('input', handleInput);
    input.addEventListener('keydown', handleKeydown);
  }

  const overlay = el('search-overlay');
  if (overlay) {
    overlay.addEventListener('click', (e) => {
      if (e.target === overlay) closeSearch();
    });
  }
}

const searchChatModule = {
  init,
  openResult,
  attachResult,
  openSearch,
  openQuickAdd,
  quickAdd,
  closeSearch,
  isOpen,
};

export default searchChatModule;
