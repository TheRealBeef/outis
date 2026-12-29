/** Workspace window (browse, preview, upload, move, Trash) and the one file browser it is built on
 * (`createFileBrowser`), also the Projects window's Files tab (root = the project folder). */

import uiModule, { styledDialog, styledPrompt, styledConfirm } from '../ui/widgets/ui.js?v=20261027b9';
import { buildToolWindow } from '../ui/window/shell.js';
import { renderLoading, renderError, renderEmpty } from '../ui/widgets/panelStates.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { registerContextMenu, openContextMenu } from '../ui/widgets/contextMenu.js';
import { addRef } from '../chat/contextRefs.js';
import markdownModule from '../ui/widgets/markdown.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { copyText } from '../ui/widgets/clipboard.js';
import Storage from '../ui/boot/storage.js';
import { dropZone, filesFromEntries, hasFiles } from '../ui/widgets/dropZone.js';
import { fitTabRow } from '../ui/widgets/libraryChrome.js';
import { watch as liveWatch } from '../ui/live.js';
import { registerView, pushView, sameView } from '../ui/window/viewHistory.js';
import { icon as drawIcon, CONCEPT } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson, detailText } from '../ui/boot/http.js';
import { fmtBytes as _size } from '../ui/widgets/fmtBytes.js';
import { clamp } from '../ui/widgets/placement.js';
import { registerOpener, openWindow } from '../ui/window/registry.js';
import { createTerminal } from './terminal.js';
import { createSpace } from './space.js';

const API = '/api/workspace/files';
const MODAL_ID = 'workspace-files-modal';
const MOUNT = '/workspace';
const REF_ID_MAX = 1900;
const FRESH_MS = 6000;
const FIND_MS = 250;

const ICONS = {
  folder: 'folder',
  file: 'file',
  image: 'image',
  upload: 'upload',
  download: 'download',
  newFolder: 'folder-plus',
  newFile: 'file-plus',
  broom: 'brush',
  more: 'ellipsis',
  library: 'book-open-text',
  spark: 'sparkles',
  chat: 'message-square',
  edit: 'square-pen',
  move: 'folder-input',
  trash: 'trash-2',
  x: 'x',
  back: 'chevron-left',
  up: 'chevron-up',
  search: 'search',
};

function icon(name, size = 14) {
  return drawIcon(ICONS[name] || name, { size });
}
function _sm() { return window.sessionModule || null; }
function _currentSid() { return _sm()?.getCurrentSessionId?.() || ''; }
function _base(rel) { return String(rel || '').split('/').pop() || MOUNT; }
function _parent(rel) { const i = String(rel || '').lastIndexOf('/'); return i < 0 ? '' : rel.slice(0, i); }


function _api(path, { query, body, form } = {}) {
  return apiJson(`${API}${path}`, { query, body: body ?? undefined, form: form ?? undefined });
}

function _download(url) {
  const a = document.createElement('a');
  a.href = url;
  a.rel = 'noopener';
  a.download = '';
  document.body.appendChild(a);
  a.click();
  a.remove();
}

// ── chips (composer) ────────────────────────────────────────────

/** Composer chip from server payload ({label, paths, text}). */
export function addChip(chip) {
  if (!chip || !Array.isArray(chip.paths) || !chip.paths.length) return false;
  const keep = [];
  let len = 0;
  for (const p of chip.paths) {
    if (len + p.length + 1 > REF_ID_MAX) break;
    keep.push(p); len += p.length + 1;
  }
  const more = chip.paths.length - keep.length;
  const id = keep.join('\n') + (more > 0 ? `\n+${more} more` : '');
  return addRef({ kind: 'workspace', id, label: chip.label || `${keep.length} workspace items` });
}

/** Paths new or changed between two listings. */
export function changedEntries(before, after) {
  const old = new Map((before || []).map(e => [e.path, e.modified]));
  return (after || []).filter(e => !old.has(e.path) || old.get(e.path) !== e.modified).map(e => e.path);
}

/** Markdown HTML, remote images held (read beacon). Returns {html, held}. */
export function holdRemoteImages(html) {
  const tpl = document.createElement('template');
  tpl.innerHTML = html;
  const remote = (raw) => {
    const v = String(raw || '').trim();
    if (!v || /^(data|blob):/i.test(v)) return false;
    try { return new URL(v, location.href).origin !== location.origin; } catch (_) { return true; }
  };
  let held = 0;
  for (const img of tpl.content.querySelectorAll('img')) {
    const srcset = img.getAttribute('srcset');
    if (srcset) { img.removeAttribute('srcset'); held++; }
    if (remote(img.getAttribute('src'))) {
      const note = document.createElement('span');
      note.className = 'project-muted ws-held-img';
      note.textContent = `[image${img.alt ? `: ${img.alt}` : ''}]`;
      img.replaceWith(note);
      held++;
    }
  }
  for (const el of tpl.content.querySelectorAll('image')) {
    for (const a of ['href', 'xlink:href']) if (remote(el.getAttribute(a))) { el.removeAttribute(a); held++; }
  }
  return { html: tpl.innerHTML, held };
}

const _projNames = new Map();
async function _loadProjectNames() {
  const rows = await Promise.all(['active', 'archived'].map(st => fetch(`/api/projects?status=${st}`, { credentials: 'same-origin' })
    .then(r => (r.ok ? r.json() : null)).then(d => d?.projects || []).catch(() => [])));
  for (const p of rows.flat()) if (p?.id) _projNames.set(p.id, p.name || p.id);
}

// ── the browser ─────────────────────────────────────────────────

const SORT_KEYS = ['name', 'size', 'modified', 'kind'];
const PREFS_KEY = 'outis-ws-browser';
const ZIP_URL_MAX = 7000;
const SAVE_MS = 1200;
const THUMB_PX = 256;
const QUEUE_HIDE_MS = 5000;
const FIND_KINDS = [['', 'Any kind'], ['folder', 'Folders'], ['image', 'Images'], ['pdf', 'PDFs'], ['text', 'Text and code'], ['office', 'Documents'], ['other', 'Other']];
const FIND_DAYS = [['', 'Any time'], ['1', 'Last day'], ['7', 'Last 7 days'], ['30', 'Last 30 days'], ['365', 'Last year']];
const EXT_KIND = [
  [/\.(md|markdown)$/i, 'Markdown', 'file-text'],
  [/\.(txt|log|rtf)$/i, 'Text', 'file-text'],
  [/\.(csv|tsv|xlsx?|ods)$/i, 'Spreadsheet', 'file-spreadsheet'],
  [/\.(docx?|odt|pages|epub)$/i, 'Document', 'file-text'],
  [/\.(pptx?|odp|key)$/i, 'Slides', 'file'],
  [/\.(zip|tar|gz|tgz|bz2|xz|7z|rar)$/i, 'Archive', 'archive'],
  [/\.(mp3|wav|ogg|flac|m4a|aac|opus)$/i, 'Audio', 'music'],
  [/\.(mp4|mkv|mov|webm|avi)$/i, 'Video', 'video'],
  [/\.(stl|step|stp|3mf|obj|iges|igs|f3d|fcstd|scad|dxf|gcode|kicad_pcb|kicad_sch)$/i, '3D / CAD', 'box'],
  [/\.(json|ya?ml|toml|ini|xml|html?|css|js|mjs|ts|tsx|jsx|py|rb|go|rs|java|c|h|cpp|hpp|cs|php|sh|bash|sql|kt|swift)$/i, 'Code', 'file-code'],
];

function _prefs() {
  const v = Storage.getJSON(PREFS_KEY, {});
  return v && typeof v === 'object' ? v : {};
}
function _savePrefs(patch) { Storage.setJSON(PREFS_KEY, { ..._prefs(), ...patch }); }

/** Kind label and icon of an entry (server kind + extension). */
export function kindOf(e) {
  if (!e) return { label: '', icon: 'file' };
  if (e.kind === 'folder') return { label: 'Folder', icon: 'folder' };
  if (e.kind === 'image') return { label: 'Image', icon: 'image' };
  if (e.kind === 'pdf') return { label: 'PDF', icon: 'file-pdf' };
  const name = String(e.name || e.path || '');
  for (const [re, label, ico] of EXT_KIND) if (re.test(name)) return { label, icon: ico };
  if (e.kind === 'text') return { label: 'Text', icon: 'file-text' };
  if (e.kind === 'office') return { label: 'Document', icon: 'file-text' };
  const ext = /\.([A-Za-z0-9]{1,8})$/.exec(name);
  return { label: ext ? `${ext[1].toUpperCase()} file` : 'File', icon: 'file' };
}

/** Entries sorted for the details view: folders first, then `key` (name | size | modified | kind), `dir` 1 / -1. */
export function sortEntries(entries, { key = 'name', dir = 1 } = {}) {
  const byName = (a, b) => String(a.name || '').localeCompare(String(b.name || ''), undefined, { numeric: true, sensitivity: 'base' });
  const val = (e) => (key === 'size' ? (e.size ?? -1) : key === 'modified' ? String(e.modified || '') : key === 'kind' ? kindOf(e).label : '');
  return [...(entries || [])].sort((a, b) => {
    const fa = a.kind === 'folder' ? 0 : 1; const fb = b.kind === 'folder' ? 0 : 1;
    if (fa !== fb) return fa - fb;
    let c = 0;
    if (key !== 'name') { const va = val(a); const vb = val(b); c = va < vb ? -1 : va > vb ? 1 : 0; }
    return (c || byName(a, b)) * dir;
  });
}

let _clip = null;

/** Browser body. `window`: the Workspace window (places, folder tree, ids); else embedded (Files tab). */
export function browserHtml({ window: win = false, newFile = true } = {}) {
  const ids = (id) => (win ? ` id="${id}"` : '');
  const col = (key, label) => `<button type="button" class="ws-col ws-c-${key}" data-sort="${key}" role="columnheader">${label}<span class="ws-sort-mark" aria-hidden="true"></span></button>`;
  return `
      <div class="todos-layout ws-layout ws-browser${win ? '' : ' ws-embedded'}">
        ${win ? `<nav class="todos-nav ws-nav" aria-label="Places and folders">
          <div class="todos-nav-group ws-places" aria-label="Places"></div>
          <div class="todos-nav-head ws-tree-head">Folders</div>
          <div class="ws-tree" role="tree" aria-label="Folders"></div>
          <div class="todos-nav-group entities-nav-tail ws-nav-tail">
            <button type="button" class="todos-nav-item" data-act="cleanup">${icon('broom', 13)}<span class="todos-nav-label">Clean up</span></button></div>
        </nav>` : ''}
        <section class="todos-main ws-main">
          <div class="ws-head">
            <button type="button" class="todo-icon-btn ws-go" data-act="back" title="Back (Alt+Left)" aria-label="Back">${icon('arrow-left', 14)}</button>
            <button type="button" class="todo-icon-btn ws-go" data-act="forward" title="Forward (Alt+Right)" aria-label="Forward">${icon('arrow-right', 14)}</button>
            <button type="button" class="todo-icon-btn ws-go" data-act="up" title="Up one folder (Alt+Up)" aria-label="Up one folder">${icon('arrow-up', 14)}</button>
            <div class="ws-pathbar" title="Click an empty spot or press Ctrl+L to type a path">
              <nav class="ws-crumbs"${ids('ws-view-title')} tabindex="-1" aria-label="Path"></nav>
              <input type="text" class="todo-input ws-path-input" aria-label="Path (Enter opens)" spellcheck="false" autocomplete="off" hidden>
            </div>
            <button type="button" class="todo-icon-btn ws-go" data-act="copy-path" title="Copy path" aria-label="Copy path">${icon('copy', 14)}</button>
            <label class="todos-search ws-find">${icon('search', 12)}<input type="search" class="ws-find-q" placeholder="Find a file" aria-label="Find a file" autocomplete="off"></label>
            <button type="button" class="todo-icon-btn ws-go ws-find-more" data-act="find-options" aria-pressed="false" title="Find options: where, kind, modified" aria-label="Find options">${icon('sliders-horizontal', 14)}</button>
          </div>
          <div class="ws-findbar" role="group" aria-label="Find options" hidden>
            <span class="ws-seg" role="group" aria-label="Where to find">
              <button type="button" class="memory-toolbar-btn ws-scope" data-scope="folder" aria-pressed="false">This folder</button>
              <button type="button" class="memory-toolbar-btn ws-scope" data-scope="all" aria-pressed="true">Everywhere</button>
            </span>
            <select class="todo-input ws-f-kind" aria-label="Kind">${FIND_KINDS.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}</select>
            <select class="todo-input ws-f-days" aria-label="Modified">${FIND_DAYS.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}</select>
            <button type="button" class="memory-toolbar-btn" data-act="find-clear">Clear</button>
          </div>
          <div class="todos-toolbar ws-toolbar">
            <button type="button" class="memory-toolbar-btn" data-act="new-folder" title="New folder (Ctrl+Shift+N)">${icon('newFolder', 11)}<span>New folder</span></button>
            ${newFile ? `<button type="button" class="memory-toolbar-btn" data-act="new-file" title="New text file in the folder shown">${icon('newFile', 11)}<span>New file</span></button>` : ''}
            <button type="button" class="memory-toolbar-btn" data-act="upload-menu" aria-haspopup="menu" title="Upload files or a folder (.zip files are unpacked)">${icon('upload', 11)}<span>Upload</span></button>
            <button type="button" class="memory-toolbar-btn" data-act="zip-here" title="Download this folder as a .zip">${icon('download', 11)}<span>Download</span></button>
            ${win ? '' : `<button type="button" class="memory-toolbar-btn" data-act="cleanup">${icon('broom', 11)}<span>Clean up</span></button>`}
            <button type="button" class="memory-toolbar-btn ws-view-btn" data-act="view-menu" aria-haspopup="menu" title="List or grid, sort order, hidden files">${icon('layout-grid', 11)}<span>View</span></button>
            <button type="button" class="memory-toolbar-btn ws-space-btn" data-act="space" aria-pressed="false" title="What takes space in this folder">${icon('chart-pie', 11)}<span>Space</span></button>
            <button type="button" class="memory-toolbar-btn ws-preview-toggle" data-act="toggle-preview" aria-pressed="false" title="Show the selected file beside the list (Space: quick look)">${icon('panel-right', 11)}<span>Preview</span></button>
          </div>
          <p class="todo-hint ws-status" role="status" hidden></p>
          <div class="ws-cols" role="row">${col('name', 'Name')}${col('size', 'Size')}${col('modified', 'Modified')}${col('kind', 'Kind')}<span class="ws-col ws-c-flags" role="columnheader">Flags</span><span class="ws-c-more" aria-hidden="true"></span></div>
          <div class="ws-items"${ids('ws-items')} role="listbox" aria-multiselectable="true" aria-label="Files"></div>
          <div class="ws-queue"${ids('ws-queue')} role="region" aria-label="Uploads" hidden></div>
          <div class="ws-term" role="region" aria-label="Terminal" hidden></div>
          <div class="ws-statusbar">
            <span class="ws-count" role="status"></span>
            <span class="ws-bulk"${ids('ws-bulk')} hidden>
              <span class="ws-bulk-text"${ids('ws-bulk-text')}></span>
              <button type="button" class="memory-toolbar-btn" data-act="bulk-menu">${icon('more', 11)}<span>Actions</span></button>
              <button type="button" class="memory-toolbar-btn" data-act="clear-selection">Clear</button>
            </span>
            <span class="ws-ro" hidden>${icon('lock', 11)}<span>Read-only</span></span>
          </div>
          <input type="file" class="ws-file-input"${ids('ws-file-input')} multiple hidden>
          <input type="file" class="ws-folder-input"${ids('ws-folder-input')} webkitdirectory multiple hidden>
        </section>
        <aside class="todos-detail ws-detail"${ids('ws-detail')} hidden aria-label="Preview"></aside>
      </div>`;
}

const _browsers = new WeakMap();

/**
 * One file browser in `host` (holds `browserHtml()`). cfg:
 * - projectId: browse that project's files folder (else the chat / default root)
 * - isOpen(): shown (live refresh, undo reload); escSync(): Escape layer resync; onAsk(): after Ask the agent
 * - extraMenu(entries, one) -> menu items ({group: 'outis'} ones go under Outis, the rest under Open with)
 * - previewActions(preview, {readOnly}) -> buttons html
 * - onAction(act, el) -> true when the host handled a click; badge(entry) -> html after the name
 * - onChanged(): after a change made here; onView(file): view history
 * - onOpen(entry, {readOnly, row}) -> true when the host opened a file itself (else the editor / preview)
 */
export function createFileBrowser(host, cfg = {}) {
  const prefs = _prefs();
  const S = {
    rootMode: 'chat',
    sid: '',
    root: null,
    path: '',
    q: '',
    entries: [],
    folders: [],
    tree: new Map(),
    treeOpen: new Set(),
    treeKey: null,
    places: null,
    placesSid: null,
    truncated: false,
    selected: new Set(),
    anchor: null,
    preview: null,
    previewOn: !!prefs.preview,
    edit: null,
    view: 'files',
    cleanup: null,
    chatSameRoot: false,
    upOutside: false,
    layout: prefs.layout === 'grid' ? 'grid' : 'list',
    showHidden: !!prefs.hidden,
    hiddenOk: false,
    scope: prefs.findScope === 'folder' ? 'folder' : 'all',
    fKind: '', fDays: '',
    findOpen: false,
    trash: null,
    queue: [],
    loading: false,
    error: '',
    fresh: new Map(),
    sort: { key: SORT_KEYS.includes(prefs.sortKey) ? prefs.sortKey : 'name', dir: prefs.sortDir === -1 ? -1 : 1 },
    hist: [], hi: -1,
    undo: [],
    renaming: null,
  };
  let loadSeq = 0;
  let previewSeq = 0;
  let freshTimer = null;
  let findTimer = null;
  let liveOff = null;
  const project = cfg.projectId || '';
  const isOpen = () => (cfg.isOpen ? cfg.isOpen() : host.isConnected);
  const escSync = () => { try { cfg.escSync?.(); } catch (_) { /* host gone */ } };
  const noteView = (file) => { try { cfg.onView?.(file); } catch (_) { /* host */ } };
  const $ = (sel) => host.querySelector(sel);
  const rootLabel = () => (S.root?.kind === 'project' ? 'Project files' : MOUNT);
  const display = (rel) => (S.root?.kind === 'project' ? `Project files${rel ? `/${rel}` : ''}` : MOUNT + (rel ? `/${rel}` : ''));
  const agentPath = (rel) => { const b = S.root?.display || MOUNT; return rel ? `${b.replace(/\/$/, '')}/${rel}` : b; };
  const readOnly = () => !!S.root?.read_only;
  const isWin = () => !!$('.ws-nav');
  const finding = () => !!(S.q || S.fKind || S.fDays);

  /** Root query params (this root, or a chat root). */
  function rootParams(sid = S.sid) {
    if (project) return { root: `project:${project}` };
    return sid ? { session_id: sid } : {};
  }
  const rootKey = () => (project ? `project:${project}` : S.sid);

  function fileUrl(rel, { download = false, params = rootParams() } = {}) {
    const q = new URLSearchParams({ path: rel, ...params });
    if (download) q.set('download', 'true');
    return `${API}/file?${q.toString()}`;
  }
  function zipUrl(rel) {
    const q = new URLSearchParams({ path: rel || '', ...rootParams() });
    return `${API}/zip?${q.toString()}`;
  }
  function zipManyUrl(paths) {
    const q = new URLSearchParams(rootParams());
    for (const p of paths) q.append('paths', p);
    return `${API}/zip?${q.toString()}`;
  }

  async function undo(steps, params = rootParams()) {
    if (!steps || !steps.length) return;
    try {
      const out = await _api('/undo', { body: { ...params, undo: steps } });
      uiModule.showToast(out.failed && out.failed.length ? `Undone, ${out.failed.length} could not be put back` : 'Undone');
    } catch (e) {
      uiModule.showToast(e.message || 'Undo failed');
    }
    S.undo = S.undo.filter(u => u.steps !== steps);
    if (isOpen()) reload();
  }

  function undoToast(msg, steps, params = rootParams()) {
    if (steps && steps.length) {
      S.undo.push({ steps, params });
      if (S.undo.length > 20) S.undo.shift();
      uiModule.undoToastFor(msg, () => undo(steps, params));
    } else uiModule.showToast(msg, { duration: 4000 });
  }

  function undoLast() {
    const u = S.undo.pop();
    if (!u) { uiModule.showToast('Nothing to undo'); return; }
    undo(u.steps, u.params);
  }

  function changed() { try { cfg.onChanged?.(); } catch (_) { /* host */ } }

  /** Follow open chat when root is "This chat". */
  function syncRoot() {
    if (project) return;
    const sid = S.rootMode === 'chat' ? _currentSid() : '';
    if (sid !== S.sid) {
      S.sid = sid; S.path = ''; S.selected.clear(); S.anchor = null;
      closePreview({ render: false });
      S.cleanup = null; S.view = 'files'; S.chatSameRoot = false;
    }
  }

  /** Open chat for chip checks, if not root's own. */
  function chipChat() {
    const cur = _currentSid();
    return cur && (project || cur !== S.sid) ? cur : '';
  }

  function folderLabel(rel) {
    const m = /^Projects\/([^/]+)$/.exec(rel || '');
    return (S.root?.kind !== 'project' && m && _projNames.get(m[1])) || _base(rel);
  }


  async function load({ live = false } = {}) {
    const seq = ++loadSeq;
    S.loading = true; S.error = '';
    const findKey = () => [S.q, S.fKind, S.fDays, S.scope].join('\u0000');
    const was = { path: S.path, key: rootKey(), q: findKey(), entries: S.entries };
    const focused = document.activeElement?.closest?.('.ws-row[data-path]');
    const focusedPath = focused && host.contains(focused) ? focused.dataset.path : '';
    const box = $('.ws-items');
    if (box && !S.entries.length) renderLoading(box, finding() ? 'Finding…' : 'Loading the workspace…');
    else if (box && !live) box.setAttribute('aria-busy', 'true');
    const chat = chipChat();
    const key = rootKey();
    try {
      const hidden = S.showHidden ? 'true' : '';
      const listing = finding()
        ? _api('/find', { query: { q: S.q, ...rootParams(), under: S.scope === 'folder' ? S.path : '', kind: S.fKind, days: S.fDays } }).then(out => ({ ...out, path: S.path }))
        : _api('/list', { query: { path: S.path, ...rootParams(), chat_id: chat, hidden } }).catch((e) => {
          if (S.path && (e.status === 400 || e.status === 404)) { S.path = ''; return _api('/list', { query: { ...rootParams(), hidden } }); }
          throw e;
        });
      const list = await listing;
      if (seq !== loadSeq) return;
      S.root = list.root; S.path = list.path || ''; S.entries = sortEntries(list.entries || [], S.sort); S.truncated = !!list.truncated;
      if (list.hidden_allowed !== undefined) S.hiddenOk = !!list.hidden_allowed;
      S.chatSameRoot = !!_currentSid() && (chat ? !!list.chat_same_root : _currentSid() === S.sid);
      if (S.treeKey !== key) { S.tree.clear(); S.treeOpen.clear(); S.treeKey = key; S.folders = []; }
      if (isWin()) {
        await Promise.all([loadTreeTo(S.path, { refresh: live }), loadPlaces()]);
        if (seq !== loadSeq) return;
      }
      if (S.root?.kind !== 'project' && [...S.entries.map(e => e.path), ...[...S.tree.values()].flat().map(f => f.path)]
        .some(f => /^Projects\/[^/]+$/.test(f) && !_projNames.has(f.slice(9)))) {
        await _loadProjectNames();
        if (seq !== loadSeq) return;
      }
    } catch (e) {
      if (seq !== loadSeq) return;
      S.error = e.message || 'The workspace could not be loaded.';
      S.entries = []; S.root = null; S.chatSameRoot = false; S.treeKey = null; S.tree.clear();
    }
    S.loading = false;
    const keep = new Set(S.entries.map(e => e.path));
    for (const p of [...S.selected]) if (!keep.has(p)) S.selected.delete(p);
    if (live && was.path === S.path && was.key === rootKey() && was.q === findKey()) markFresh(changedEntries(was.entries, S.entries));
    const list = $('.ws-items');
    const scroll = list?.scrollTop || 0;
    list?.removeAttribute('aria-busy');
    if (S.renaming && live) { renderNav(); renderStatus(); return; }
    render();
    if (live && list) {
      list.scrollTop = scroll;
      if (focusedPath) focusRow(list.querySelector(`.ws-row[data-path="${CSS.escape(focusedPath)}"]`));
      // the open preview's file changed: show the new text (never under an open editor)
      if (S.preview && !S.edit && S.fresh.has(S.preview.path)) openPreview(S.preview.path, { quiet: true });
    }
  }

  /** After a change made here: sizes are measured again too. */
  function reload() { space.stale(); return load(); }

  /** Lazy tree: children of `rel` (cached unless refresh). */
  async function treeChildren(rel, { refresh = false } = {}) {
    if (!refresh && S.tree.has(rel)) return S.tree.get(rel);
    try {
      const out = await _api(`/tree?path=${encodeURIComponent(rel)}`, { query: rootParams() });
      S.tree.set(rel, out.folders || []);
    } catch (_) { S.tree.set(rel, []); }
    return S.tree.get(rel);
  }

  /** Tree open down to `rel` (root and every ancestor expanded). */
  async function loadTreeTo(rel, { refresh = false } = {}) {
    const chain = [''];
    if (rel) { const parts = rel.split('/'); for (let i = 1; i <= parts.length; i++) chain.push(parts.slice(0, i).join('/')); }
    await Promise.all(chain.map(p => treeChildren(p, { refresh: refresh && (S.treeOpen.has(p) || p === '') })));
    for (const p of chain.slice(0, -1)) S.treeOpen.add(p);
    if (refresh) await Promise.all([...S.treeOpen].filter(p => !chain.includes(p)).map(p => treeChildren(p, { refresh: true })));
  }

  async function loadPlaces() {
    if (project) return;
    const sid = _currentSid();
    if (S.placesSid === sid && S.places) return;
    try { S.places = await _api('/places', { query: sid ? { session_id: sid } : {} }); } catch (_) { S.places = { home: null }; }
    S.placesSid = sid;
  }

  /** Whole folder list (Move to… dialog). */
  async function allFolders() {
    try { S.folders = (await _api('/tree', { query: rootParams() })).folders || []; } catch (_) { S.folders = []; }
    return S.folders;
  }

  function markFresh(paths) {
    if (!paths.length) return;
    const until = Date.now() + FRESH_MS;
    for (const p of paths) S.fresh.set(p, until);
    clearTimeout(freshTimer);
    freshTimer = setTimeout(() => {
      const now = Date.now();
      for (const [p, t] of S.fresh) if (t <= now) S.fresh.delete(p);
      host.querySelectorAll('.ws-fresh').forEach(el => el.classList.remove('ws-fresh'));
    }, FRESH_MS + 50);
  }
  const isFresh = (rel) => { const t = S.fresh.get(rel); return !!t && t > Date.now(); };
  const freshInside = (rel) => { for (const p of S.fresh.keys()) if (p.startsWith(rel + '/') && isFresh(p)) return true; return false; };

  /** Show `paths` highlighted, in the first one's folder (after a change the host made). */
  async function reveal(paths) {
    const list = (paths || []).filter(Boolean);
    if (!list.length) return;
    markFresh(list);
    if (S.view === 'space') S.view = 'files';
    if (!finding()) S.path = _parent(list[0]);
    await load();
    const row = $(`.ws-row[data-path="${CSS.escape(list[0])}"]`);
    if (row) setTimeout(() => { if (row.isConnected) row.scrollIntoView({ block: 'nearest' }); }, 50);
  }

  function render() {
    renderNav();
    renderToolbar();
    if (S.view === 'cleanup') renderCleanup(); else if (S.view === 'trash') renderTrash();
    else if (S.view === 'space' && !S.error) space.render(); else renderItems();
    renderQueue();
  }


  function placeBtn(key, label, ico, active, extra = '') {
    return `<button type="button" class="todos-nav-item ws-place${active ? ' active' : ''}" data-place="${key}"${active ? ' aria-current="true"' : ''}${extra}>
      ${icon(ico, 13)}<span class="todos-nav-label">${esc(label)}</span></button>`;
  }

  function renderNav() {
    const placesEl = $('.ws-places');
    const treeEl = $('.ws-tree');
    if (!placesEl || !treeEl) return;
    const files = browsing() && !finding();
    const sid = _currentSid();
    const home = S.places?.home || '';
    const inDefault = S.rootMode === 'default';
    const at = (mode, path) => files && S.rootMode === mode && S.path === path;
    placesEl.innerHTML = [
      sid ? placeBtn('chat', 'This chat', 'message-square', at('chat', S.rootMode === 'chat' && S.root?.kind === 'project' ? '' : home), ` title="${esc(home ? `${MOUNT}/${home}` : 'This chat\'s folder')}"`) : '',
      placeBtn('workspace', 'Workspace', CONCEPT.workspace || 'folder', at('default', '') || (!sid && files && !S.path), ` title="${MOUNT}"`),
      placeBtn('shared', 'Shared', 'users', (inDefault || !sid) && files && S.path === 'Shared', ` title="${MOUNT}/Shared"`),
      placeBtn('projects', 'Projects', 'briefcase', (inDefault || !sid) && files && S.path === 'Projects', ` title="${MOUNT}/Projects"`),
      placeBtn('trash', 'Trash', 'trash-2', S.view === 'trash', ` title="What was deleted from ${esc(S.root ? rootLabel() : MOUNT)} (restore or delete forever)"`),
    ].join('');
    const rows = [];
    let count = 0;
    const walk = (rel, depth) => {
      for (const f of S.tree.get(rel) || []) {
        if (++count > 1500) return;
        const open = S.treeOpen.has(f.path);
        const active = files && f.path === S.path;
        rows.push(`<div class="ws-tree-row${active ? ' active' : ''}" role="treeitem" data-folder="${esc(f.path)}" aria-level="${depth + 1}"${f.has_children ? ` aria-expanded="${open}"` : ''} aria-selected="${active}" style="--ws-depth:${depth}" tabindex="-1" title="${esc(display(f.path))}">
          <span class="ws-twisty" data-act="tree-toggle" aria-hidden="true">${f.has_children ? icon(open ? 'chevron-down' : 'chevron-right', 12) : ''}</span>
          ${icon('folder', 13)}<span class="todos-nav-label">${esc(folderLabel(f.path))}</span></div>`);
        if (open) walk(f.path, depth + 1);
      }
    };
    const rootActive = files && !S.path;
    rows.push(`<div class="ws-tree-row${rootActive ? ' active' : ''}" role="treeitem" data-folder="" aria-level="1" aria-expanded="true" aria-selected="${rootActive}" style="--ws-depth:0" tabindex="-1" title="${esc(display(''))}">
      <span class="ws-twisty" aria-hidden="true">${icon('chevron-down', 12)}</span>${icon('hard-drive', 13)}<span class="todos-nav-label">${esc(S.root ? rootLabel() : MOUNT)}</span></div>`);
    walk('', 1);
    treeEl.innerHTML = rows.join('');
    const focusable = treeEl.querySelector('.ws-tree-row.active') || treeEl.querySelector('.ws-tree-row');
    if (focusable) focusable.tabIndex = 0;
    const clean = host.querySelector('.ws-nav-tail [data-act="cleanup"]');
    if (clean) { clean.classList.toggle('active', S.view === 'cleanup'); if (S.view === 'cleanup') clean.setAttribute('aria-current', 'true'); else clean.removeAttribute('aria-current'); }
  }

  async function toggleTree(rel) {
    if (S.treeOpen.has(rel)) S.treeOpen.delete(rel);
    else { await treeChildren(rel); S.treeOpen.add(rel); }
    renderNav();
    host.querySelector(`.ws-tree-row[data-folder="${CSS.escape(rel)}"]`)?.focus();
  }

  function openPlace(key) {
    if (key === 'trash') { openTrash(); return; }
    const sid = _currentSid();
    if (key === 'chat') { navigate({ mode: 'chat', path: S.root?.kind === 'project' && S.rootMode === 'chat' ? '' : (S.places?.home || '') }); return; }
    const path = key === 'shared' ? 'Shared' : key === 'projects' ? 'Projects' : '';
    navigate({ mode: sid ? 'default' : S.rootMode, path });
  }


  function renderToolbar() {
    const crumbs = $('.ws-crumbs');
    const files = S.view === 'files';
    if (crumbs) {
      if (!browsing()) crumbs.innerHTML = `<span class="ws-crumb-here">${S.view === 'trash' ? 'Trash' : 'Clean up'}</span>`;
      else if (finding()) crumbs.innerHTML = `<span class="ws-crumb-here">Found in ${esc(S.scope === 'folder' && S.path ? display(S.path) : (S.root ? rootLabel() : MOUNT))}</span>`;
      else {
        const parts = S.path ? S.path.split('/') : [];
        let acc = '';
        const out = [`<button type="button" class="ws-crumb" data-folder="">${esc(S.root ? rootLabel() : MOUNT)}</button>`];
        for (const p of parts) {
          acc = acc ? `${acc}/${p}` : p;
          out.push(`<span class="ws-crumb-sep" aria-hidden="true">${icon('chevron-right', 11)}</span><button type="button" class="ws-crumb" data-folder="${esc(acc)}"${acc === S.path ? ' aria-current="location"' : ''}>${esc(folderLabel(acc))}</button>`);
        }
        crumbs.innerHTML = out.join('');
      }
      crumbs.scrollLeft = crumbs.scrollWidth;
    }
    const ro = readOnly();
    for (const b of host.querySelectorAll('.ws-toolbar [data-act]')) {
      const reads = ['zip-here', 'cleanup', 'toggle-preview', 'view-menu', 'space'].includes(b.dataset.act);
      const here = files || b.dataset.act === 'cleanup' || (b.dataset.act === 'space' && browsing());
      b.hidden = !here || !!S.error || (ro && !reads);
    }
    const sp = $('.ws-space-btn');
    if (sp) { sp.setAttribute('aria-pressed', String(S.view === 'space')); sp.querySelector('span').textContent = S.view === 'space' ? 'Back to files' : 'Space'; }
    const back = $('[data-act="back"]'); if (back) back.disabled = S.hi <= 0;
    const fwd = $('[data-act="forward"]'); if (fwd) fwd.disabled = S.hi >= S.hist.length - 1;
    const up = $('[data-act="up"]'); if (up) up.disabled = !browsing() || (!S.path && !finding());
    const pv = $('.ws-preview-toggle'); if (pv) pv.setAttribute('aria-pressed', String(S.previewOn));
    const find = $('.ws-find');
    if (find) { find.hidden = !files || !!S.error; find.classList.toggle('has-q', !!S.q); }
    const bar = $('.ws-findbar');
    const barOn = files && !S.error && (S.findOpen || finding());
    if (bar) {
      bar.hidden = !barOn;
      for (const b of bar.querySelectorAll('[data-scope]')) b.setAttribute('aria-pressed', String(b.dataset.scope === S.scope));
      const fk = bar.querySelector('.ws-f-kind'); if (fk && fk.value !== S.fKind) fk.value = S.fKind;
      const fd = bar.querySelector('.ws-f-days'); if (fd && fd.value !== S.fDays) fd.value = S.fDays;
    }
    const more = $('.ws-find-more');
    if (more) { more.hidden = !files || !!S.error; more.setAttribute('aria-pressed', String(barOn)); more.classList.toggle('active', !!(S.fKind || S.fDays || S.scope === 'folder')); }
    const cols = $('.ws-cols');
    if (cols) {
      cols.hidden = !files || !!S.error || S.layout === 'grid';
      for (const c of cols.querySelectorAll('[data-sort]')) {
        const on = c.dataset.sort === S.sort.key;
        c.setAttribute('aria-sort', on ? (S.sort.dir === 1 ? 'ascending' : 'descending') : 'none');
        c.classList.toggle('active', on);
        const mark = c.querySelector('.ws-sort-mark');
        if (mark) mark.innerHTML = on ? icon(S.sort.dir === 1 ? 'chevron-up' : 'chevron-down', 11) : '';
      }
    }
    renderStatus();
  }

  function pushHist() {
    const st = { mode: S.rootMode, path: S.path, view: S.view === 'space' ? 'space' : 'files' };
    const cur = S.hist[S.hi];
    if (cur && cur.mode === st.mode && cur.path === st.path && cur.view === st.view) return;
    S.hist = S.hist.slice(0, S.hi + 1);
    S.hist.push(st);
    if (S.hist.length > 100) S.hist.shift();
    S.hi = S.hist.length - 1;
  }

  /** Go to {mode, path, view: files | space}; the space view stays on unless told; hist=false for Back / Forward. */
  async function navigate({ mode = S.rootMode, path = '', view = S.view === 'space' ? 'space' : 'files' } = {}, { hist = true, select: pick = '' } = {}) {
    if (!project && mode !== S.rootMode) {
      S.rootMode = mode === 'default' ? 'default' : 'chat';
      S.sid = S.rootMode === 'chat' ? _currentSid() : '';
      S.entries = []; S.cleanup = null; S.chatSameRoot = false;
    }
    await finishEdit();
    S.view = view;
    S.path = path || '';
    if (S.q) { S.q = ''; const input = $('.ws-find-q'); if (input) input.value = ''; }
    S.fKind = ''; S.fDays = ''; S.findOpen = false;
    S.selected.clear(); S.anchor = null;
    closePreview({ render: false });
    if (hist) pushHist();
    noteView();
    await load();
    if (hist) { S.hist[S.hi] = { mode: S.rootMode, path: S.path, view: S.hist[S.hi].view }; }
    if (S.view === 'space') return;
    const row = pick ? $(`.ws-row[data-path="${CSS.escape(pick)}"]`) : null;
    if (row) { select(pick); focusRow(row); row.scrollIntoView({ block: 'nearest' }); } else focusRow($('.ws-row'));
  }

  function go(rel) { return navigate({ mode: S.rootMode, path: rel || '' }); }
  function goBack() { if (S.hi > 0) { S.hi--; navigate(S.hist[S.hi], { hist: false }); } }
  function goForward() { if (S.hi < S.hist.length - 1) { S.hi++; navigate(S.hist[S.hi], { hist: false }); } }
  function goUp() {
    if (finding()) { clearFind(); return; }
    if (!S.path) return;
    const from = S.path;
    navigate({ mode: S.rootMode, path: _parent(S.path) }, { select: from });
  }

  function editPath() {
    const input = $('.ws-path-input'); const crumbs = $('.ws-crumbs');
    if (!input || !crumbs || !browsing()) return;
    input.value = agentPath(S.path);
    input.hidden = false; crumbs.hidden = true;
    input.focus(); input.select();
  }
  function endPathEdit() {
    const input = $('.ws-path-input'); const crumbs = $('.ws-crumbs');
    if (input) input.hidden = true;
    if (crumbs) crumbs.hidden = false;
  }

  /** Typed path -> rel in this root ('/workspace/x', 'Project files/x', or relative), null when elsewhere. */
  function relFromTyped(text) {
    let t = String(text || '').trim().replace(/\\/g, '/').replace(/\/+$/, '');
    const bases = [S.root?.display, display(''), MOUNT].filter(Boolean).map(b => b.replace(/\/$/, ''));
    for (const b of bases) {
      if (t === b) return '';
      if (t.startsWith(b + '/')) return t.slice(b.length + 1);
    }
    if (t.startsWith('/')) return null;
    return t.replace(/^\.\//, '');
  }

  async function submitPath(text) {
    let rel = relFromTyped(text);
    if (rel === null && !project && S.rootMode === 'chat' && S.root?.kind === 'project' && /^\/workspace(\/|$)/.test(String(text).trim())) {
      S.rootMode = 'default'; S.sid = ''; S.entries = [];
      rel = String(text).trim().replace(/^\/workspace\/?/, '').replace(/\/+$/, '');
    }
    endPathEdit();
    if (rel === null) { uiModule.showToast('That path is not in this workspace'); return; }
    if (rel.split('/').some(p => p === '..')) { uiModule.showToast('No ".." in a path here'); return; }
    try {
      await _api('/list', { query: { path: rel, ...rootParams() } });
      navigate({ mode: S.rootMode, path: rel });
    } catch (e) {
      if (e.status === 400 && rel) {
        try { await _api('/preview', { query: { path: rel, ...rootParams() } }); navigate({ mode: S.rootMode, path: _parent(rel), view: 'files' }, { select: rel }); return; } catch (_) { /* fall through */ }
      }
      uiModule.showToast(e.status === 404 ? `No folder ${rel}` : (e.message || 'Could not open that path'));
      render();
    }
  }

  // ── what takes space ──

  let spaceCount = '';
  const browsing = () => S.view === 'files' || S.view === 'space';
  const space = createSpace({
    S, rootParams, rootKey, display, label: folderLabel, readOnly, api: _api,
    box: () => $('.ws-items'),
    icoOf: (e) => kindOf(e).icon,
    goTo: (rel) => navigate({ path: rel, view: 'space' }),
    reveal: (e) => navigate({ path: _parent(e.path), view: 'files' }, { select: e.path }),
    remove, download: downloadItems, copyPath,
    showHidden: () => { S.showHidden = true; _savePrefs({ hidden: true }); load(); },
    onCount: (text) => { spaceCount = text; renderStatus(); },
  });
  const spaceItem = (rel) => ({ label: 'What takes space?', icon: icon('chart-pie'), action: () => navigate({ path: rel, view: 'space' }) });

  // ── terminal (admin: the server refuses others) ──

  let term = null;
  const canTerm = () => !!window._isAdmin;
  /** Terminal docked under the list, in folder `rel` mapped into the sandbox. */
  async function openTerminal(rel = S.path) {
    const box = $('.ws-term');
    if (!box) return;
    let out;
    try { out = await _api('/shell-dir', { query: { ...rootParams(), path: rel || '' } }); }
    catch (e) { uiModule.showToast(e.message || 'Could not open a terminal here'); return; }
    if (term && box.hidden) term = null;
    if (term) term.setCwd(out.cwd);
    else term = createTerminal(box, { cwd: out.cwd, onClose: () => { term = null; } });
    term.focus();
  }
  const termItem = (rel) => (canTerm() ? { label: 'Open terminal here', icon: icon('terminal'), action: () => openTerminal(rel) } : null);

  async function copyPath(rels) {
    const list = (rels && rels.length ? rels : [S.path]).map(agentPath);
    const ok = await copyText(list.join('\n'));
    uiModule.showToast(ok ? (list.length === 1 ? `Copied ${list[0]}` : `Copied ${list.length} paths`) : 'Could not copy');
  }


  function renderStatus() {
    const count = $('.ws-count');
    const n = S.entries.length;
    const sel = [...S.selected].map(entry).filter(Boolean);
    const bytes = sel.reduce((t, e) => t + (e.kind === 'folder' ? 0 : (e.size || 0)), 0);
    const files = S.view === 'files';
    if (count) {
      const parts = [];
      if (files && !S.error) {
        parts.push(`${n}${S.truncated ? '+' : ''} item${n === 1 ? '' : 's'}${finding() ? ' found' : ''}`);
        const folders = S.entries.filter(e => e.kind === 'folder').length;
        if (folders && folders < n) parts.push(`${folders} folder${folders === 1 ? '' : 's'}`);
        if (_clip && _clip.key === rootKey()) parts.push(`${_clip.paths.length} ${_clip.cut ? 'cut' : 'copied'}`);
      }
      if (S.view === 'space' && spaceCount) parts.push(spaceCount);
      if (S.view === 'trash' && S.trash?.items) parts.push(`${S.trash.items.length} item${S.trash.items.length === 1 ? '' : 's'} in the Trash`);
      count.textContent = parts.join(' · ');
    }
    const bulk = $('.ws-bulk');
    if (bulk) bulk.hidden = !files || !sel.length;
    const text = $('.ws-bulk-text');
    if (text) text.textContent = `${sel.length} selected${bytes ? ` (${_size(bytes)})` : ''}`;
    const ro = $('.ws-ro');
    if (ro) ro.hidden = !readOnly();
    escSync();
  }

  /** Upload progress line; '' hides it. */
  function setStatus(text) {
    const el = $('.ws-status');
    if (!el) return;
    el.textContent = text || '';
    el.hidden = !text;
  }


  function thumbUrl(e, px = THUMB_PX) {
    const q = new URLSearchParams({ path: e.path, size: String(px), ...rootParams() });
    if (e.modified) q.set('v', e.modified);
    return `${API}/thumb?${q.toString()}`;
  }
  const hasThumb = (e) => (e.kind === 'image' && !/\.svg$/i.test(e.name || '')) || e.kind === 'pdf';

  /** Badges: outside sources, read-only, hidden. */
  function flagsHtml(e) {
    const out = [];
    if (e.outside) out.push('<span class="todo-tag ws-outside-tag" title="Uploaded from outside sources: untrusted until marked in the Trust window">outside</span>');
    if (e.hidden) out.push(`<span class="todo-tag ws-flag-tag" title="Hidden file: listed only; the agent's shell can open it">${icon('eye-off', 10)}hidden</span>`);
    else if (e.read_only && !readOnly()) out.push(`<span class="todo-tag ws-flag-tag" title="Read-only: Outis may not change this item">${icon('lock', 10)}read-only</span>`);
    return out.join('');
  }

  function rowHtml(e) {
    const sel = S.selected.has(e.path);
    const k = kindOf(e);
    const fresh = isFresh(e.path) || (e.kind === 'folder' && freshInside(e.path));
    const label = finding() ? e.path : (e.kind === 'folder' ? folderLabel(e.path) : e.name);
    const cut = _clip?.cut && _clip.key === rootKey() && _clip.paths.includes(e.path);
    let badge = '';
    try { badge = cfg.badge?.(e) || ''; } catch (_) { badge = ''; }
    const when = fmtDateTime(e.modified, { year: true });
    const cls = `ws-row${sel ? ' selected' : ''}${fresh ? ' ws-fresh' : ''}${cut ? ' ws-cut' : ''}${e.hidden ? ' ws-hidden-row' : ''}${S.preview && S.preview.path === e.path ? ' ws-previewing' : ''}`;
    const attrs = `data-path="${esc(e.path)}" data-kind="${esc(e.kind)}" role="option" aria-selected="${sel}" tabindex="-1"${readOnly() || e.hidden ? '' : ' draggable="true"'}`;
    const name = `<span class="ws-name"${e.kind === 'folder' && folderLabel(e.path) !== e.name ? ` title="${esc(e.name)}"` : (S.layout === 'grid' ? ` title="${esc(label)}"` : '')}>${esc(label)}</span>`;
    const more = `<button type="button" class="todo-icon-btn ws-row-more" data-act="row-menu" tabindex="-1" title="More actions" aria-label="More actions for ${esc(e.name)}">${icon('more', 14)}</button>`;
    if (S.layout === 'grid') {
      const pic = hasThumb(e) && e.path
        ? `<img class="ws-thumb-img" alt="" loading="lazy" decoding="async" draggable="false" src="${esc(thumbUrl(e))}">`
        : '';
      const meta = [e.kind === 'folder' ? '' : _size(e.size), when].filter(Boolean).join(' · ');
      return `<div class="${cls} ws-tile" ${attrs} title="${esc(meta)}">
        <span class="ws-thumb ws-ico-${esc(e.kind)}" aria-hidden="true">${pic}<span class="ws-thumb-ico">${icon(k.icon, 30)}</span></span>
        <span class="ws-cell ws-c-name">${name}${badge}</span>
        <span class="ws-tile-flags">${flagsHtml(e)}</span>
        ${more}
      </div>`;
    }
    return `<div class="${cls}" ${attrs}>
      <span class="ws-cell ws-c-name"><span class="ws-ico ws-ico-${esc(e.kind)}" aria-hidden="true">${icon(k.icon, 15)}</span>${name}${badge}</span>
      <span class="ws-cell ws-c-size">${e.kind === 'folder' ? '' : esc(_size(e.size))}</span>
      <span class="ws-cell ws-c-modified" title="${esc(when)}">${esc(when)}</span>
      <span class="ws-cell ws-c-kind">${esc(k.label)}</span>
      <span class="ws-cell ws-c-flags">${flagsHtml(e)}</span>
      ${more}
    </div>`;
  }

  function renderItems() {
    const box = $('.ws-items');
    if (!box) return;
    box.setAttribute('aria-label', finding() ? 'Found files' : 'Files');
    box.setAttribute('role', 'listbox'); box.setAttribute('aria-multiselectable', 'true');
    box.classList.toggle('ws-grid', S.layout === 'grid');
    S.renaming = null;
    if (S.error) {
      renderError(box, { text: S.error, onRetry: () => load() });
      renderStatus();
      return;
    }
    if (!S.entries.length) {
      box.innerHTML = '';
      const empty = document.createElement('div');
      box.appendChild(empty);
      if (finding()) renderEmpty(empty, { icon: 'search', className: 'todos-empty', text: 'No file matches.', action: { label: 'Clear', onClick: () => clearFind() } });
      else renderEmpty(empty, { icon: 'folder', className: 'todos-empty', text: readOnly() ? 'This folder is empty.' : 'This folder is empty. Drop files here, or use New folder / Upload.' });
    } else {
      box.innerHTML = S.entries.map(rowHtml).join('')
        + (S.truncated ? `<p class="todo-hint">${finding() ? 'Only the first matches are shown; type more to narrow.' : 'Only the first entries are shown.'}</p>` : '');
    }
    const focusable = box.querySelector('.ws-row.selected') || box.querySelector('.ws-row');
    if (focusable) focusable.tabIndex = 0;
    renderStatus();
  }

  function setSort(key) {
    if (!SORT_KEYS.includes(key)) return;
    S.sort = { key, dir: S.sort.key === key ? -S.sort.dir : 1 };
    _savePrefs({ sortKey: S.sort.key, sortDir: S.sort.dir });
    S.entries = sortEntries(S.entries, S.sort);
    renderToolbar(); renderItems();
  }

  function setQuery(q) {
    S.q = String(q || '').trim();
    const input = $('.ws-find-q');
    if (input && input.value.trim() !== S.q) input.value = S.q;
    S.selected.clear(); S.anchor = null;
    load();
  }

  /** Find options: scope ('folder' | 'all'), kind, days. */
  function setFind(patch) {
    if (patch.scope && patch.scope !== S.scope) { S.scope = patch.scope === 'folder' ? 'folder' : 'all'; _savePrefs({ findScope: S.scope }); }
    if (patch.kind !== undefined) S.fKind = String(patch.kind || '');
    if (patch.days !== undefined) S.fDays = String(patch.days || '');
    S.findOpen = true;
    S.selected.clear(); S.anchor = null;
    if (finding()) load(); else renderToolbar();
  }

  /** Find options bar: open; again closes it (dropping the kind / date filters). */
  function toggleFindBar() {
    if (S.findOpen || finding()) {
      const had = S.fKind || S.fDays;
      S.findOpen = false; S.fKind = ''; S.fDays = '';
      if (had) load(); else renderToolbar();
      return;
    }
    S.findOpen = true;
    renderToolbar();
    $('.ws-findbar [aria-pressed="true"]')?.focus();
  }

  function clearFind() {
    S.fKind = ''; S.fDays = ''; S.findOpen = false;
    setQuery('');
  }

  /** List or grid. */
  function setLayout(layout) {
    S.layout = layout === 'grid' ? 'grid' : 'list';
    _savePrefs({ layout: S.layout });
    renderToolbar(); renderItems();
  }

  function viewMenu(anchorEl) {
    const r = anchorEl.getBoundingClientRect();
    const sortBy = (key, label) => ({ label, checked: S.sort.key === key, action: () => { S.sort = { key, dir: S.sort.dir }; _savePrefs({ sortKey: key }); S.entries = sortEntries(S.entries, S.sort); renderToolbar(); renderItems(); } });
    const dir = (d, label) => ({ label, checked: S.sort.dir === d, action: () => { S.sort = { key: S.sort.key, dir: d }; _savePrefs({ sortDir: d }); S.entries = sortEntries(S.entries, S.sort); renderToolbar(); renderItems(); } });
    openContextMenu([
      { label: 'List', icon: icon('list'), checked: S.layout === 'list', action: () => setLayout('list') },
      { label: 'Grid', icon: icon('layout-grid'), checked: S.layout === 'grid', action: () => setLayout('grid') },
      { separator: true },
      { label: 'Sort by', icon: icon('chevron-down'), submenu: [sortBy('name', 'Name'), sortBy('size', 'Size'), sortBy('modified', 'Modified'), sortBy('kind', 'Kind'), { separator: true }, dir(1, 'Ascending'), dir(-1, 'Descending')] },
      S.hiddenOk ? { separator: true } : null,
      S.hiddenOk ? { label: 'Show hidden files', icon: icon('eye-off'), checked: S.showHidden, title: 'List dot files too (shown, not opened here)',
        action: () => { S.showHidden = !S.showHidden; _savePrefs({ hidden: S.showHidden }); load(); } } : null,
    ].filter(Boolean), { x: r.left, y: r.bottom, keyboard: true, returnFocus: anchorEl });
  }


  function rows() { return [...host.querySelectorAll('.ws-row[data-path]')]; }

  function select(rel, { toggle = false, range = false } = {}) {
    const order = S.entries.map(e => e.path);
    if (range && S.anchor && order.includes(S.anchor)) {
      const a = order.indexOf(S.anchor); const b = order.indexOf(rel);
      if (!toggle) S.selected.clear();
      for (let i = Math.min(a, b); i <= Math.max(a, b); i++) S.selected.add(order[i]);
    } else if (toggle) {
      if (S.selected.has(rel)) S.selected.delete(rel); else S.selected.add(rel);
      S.anchor = rel;
    } else {
      S.selected.clear(); S.selected.add(rel); S.anchor = rel;
    }
    syncSelection();
    followPreview();
  }

  function syncSelection() {
    for (const row of rows()) {
      const on = S.selected.has(row.dataset.path);
      row.classList.toggle('selected', on);
      row.setAttribute('aria-selected', String(on));
    }
    renderStatus();
  }

  /** Preview pane on: it shows the one selected file. */
  function followPreview() {
    if (!S.previewOn || S.edit || S.selected.size !== 1) return;
    const e = entry([...S.selected][0]);
    if (e && e.kind !== 'folder' && !e.hidden && S.preview?.path !== e.path) openPreview(e.path, { quiet: true });
  }

  function focusRow(row) {
    if (!row) return;
    for (const r of host.querySelectorAll('.ws-row')) r.tabIndex = -1;
    row.tabIndex = 0;
    row.focus({ preventScroll: false });
  }

  function entry(rel) { return S.entries.find(e => e.path === rel) || null; }

  /** Open: folder navigates; file goes to the host, the editor (text) or the preview. */
  function activate(rel) {
    const e = entry(rel);
    if (!e) return;
    if (e.hidden) { uiModule.showToast('Hidden files are listed only; open them from the agent\'s shell'); return; }
    if (e.kind === 'folder') { go(e.path); return; }
    try { if (cfg.onOpen?.(e, { readOnly: readOnly() || !!e.read_only, row: $(`.ws-row[data-path="${CSS.escape(rel)}"]`) })) return; } catch (_) { /* host */ }
    if (!readOnly() && !e.read_only && e.kind === 'text') { openEditor(e.path); return; }
    openPreview(e.path);
  }

  /** Space: quick look at `rel`; again closes it. */
  function quickLook(rel) {
    const e = entry(rel);
    if (!e || e.kind === 'folder' || e.hidden) return;
    if (S.preview?.path === rel && !S.edit) { closePreview(); return; }
    openPreview(rel, { focus: false });
  }

  /** Action targets: selection when `rel` in it. */
  function targets(rel) {
    if (rel && !S.selected.has(rel)) select(rel);
    return [...S.selected].map(entry).filter(Boolean);
  }


  function menuItems(items) {
    const n = items.length;
    if (!n) return [];
    // hidden files: listed only (the routes refuse dot paths)
    if (items.some(i => i.hidden)) return [{ label: n === 1 ? 'Copy path' : `Copy ${n} paths`, icon: icon('link'), action: () => copyPath(items.map(i => i.path)) }];
    const one = n === 1 ? items[0] : null;
    const file = one && one.kind !== 'folder' ? one : null;
    const paths = items.map(i => i.path);
    const ro = readOnly();
    const here = S.chatSameRoot && !!_currentSid();
    const askSub = [{
      label: 'In this chat', icon: icon('chat'), disabled: !here,
      title: here ? '' : (_currentSid() ? 'This chat works in a different workspace folder' : 'No chat open'),
      action: () => ask(paths, { newChat: false }),
    }];
    if (S.root?.is_default) askSub.push({ label: 'In a new chat', icon: icon('chat'), action: () => ask(paths, { newChat: true }) });
    let extra = [];
    try { extra = cfg.extraMenu?.(items, one, { readOnly: ro }) || []; } catch (_) { extra = []; }
    const outisExtra = extra.filter(x => x && x.group === 'outis');
    const openExtra = extra.filter(x => x && x.group !== 'outis');
    const openWith = file ? [
      !ro && !file.read_only && file.kind === 'text' ? { label: 'Text editor', icon: icon('edit'), action: () => openEditor(file.path) } : null,
      { label: 'Preview', icon: icon('eye'), action: () => openPreview(file.path) },
      { label: 'New browser tab', icon: icon('external-link'), action: () => window.open(fileUrl(file.path), '_blank', 'noopener') },
      ...openExtra,
    ].filter(Boolean) : [];
    const outis = [
      { label: 'Ask the agent about these', icon: icon('chat'), submenu: askSub },
      { label: 'Add to Library', icon: icon('library'), action: () => toLibrary(paths) },
      { label: 'Read and file into Library/Wiki', icon: icon('spark'), action: () => fileIntoLibrary(paths) },
      !project && file && /\.pdf$/i.test(file.path) ? { label: 'Keep as reference', icon: icon('library'),
        title: 'Keep the PDF unchanged in Library > Documents > Reference, with a wiki card mapping its pages',
        action: () => import('../documents/referenceDialog.js').then(m => m.keepWorkspaceFile(file.path, { sessionId: S.sid || null, name: file.name || file.path }))
          .catch(e => uiModule.showToast(e.message || 'Keep as reference failed')) } : null,
      ...outisExtra,
    ].filter(Boolean);
    const canPaste = !ro && one && one.kind === 'folder' && _clip && _clip.key === rootKey();
    return [
      one ? { label: 'Open', icon: icon(one.kind === 'folder' ? 'folder' : 'file'), shortcut: 'Enter', action: () => { select(one.path); activate(one.path); } } : null,
      openWith.length ? { label: 'Open with', icon: icon('app-window'), submenu: openWith } : null,
      { label: n === 1 ? 'Copy path' : `Copy ${n} paths`, icon: icon('link'), action: () => copyPath(paths) },
      one && one.kind === 'folder' ? termItem(one.path) : null,
      one && one.kind === 'folder' ? spaceItem(one.path) : null,
      { separator: true },
      ro ? null : { label: 'Cut', icon: icon('scissors'), shortcut: 'Ctrl+X', action: () => clip(paths, true) },
      { label: 'Copy', icon: icon('copy'), shortcut: 'Ctrl+C', action: () => clip(paths, false) },
      canPaste ? { label: `Paste into ${one.name}`, icon: icon('clipboard-paste'), shortcut: 'Ctrl+V', action: () => paste(one.path) } : null,
      ro ? null : { label: 'Duplicate', icon: icon('files'), shortcut: 'Ctrl+D', action: () => transfer(paths, _parentOf(paths), { copy: true }) },
      ro ? null : { label: 'Rename', icon: icon('edit'), disabled: !one, shortcut: 'F2', action: () => one && startRename(one.path) },
      ro ? null : { label: n === 1 ? 'Move to…' : `Move ${n} to…`, icon: icon('move'), action: () => moveTo(paths) },
      { label: n === 1 ? 'Download' : `Download ${n}`, icon: icon('download'), action: () => downloadItems(items) },
      ro ? null : { separator: true },
      ro ? null : { label: n === 1 ? 'Move to Trash' : `Move ${n} to Trash`, icon: icon('trash'), danger: true, shortcut: 'Del', action: () => remove(paths) },
      { separator: true },
      { label: 'Outis', icon: icon('sparkles'), submenu: outis },
    ].filter(Boolean);
  }

  /** Empty area of the list. */
  function backgroundMenu() {
    if (S.view !== 'files' || S.error) return [];
    const ro = readOnly();
    return [
      ro ? null : { label: 'New folder', icon: icon('newFolder'), shortcut: 'Ctrl+Shift+N', action: () => newItem('folder') },
      ro ? null : { label: 'New file', icon: icon('newFile'), action: () => newItem('file') },
      ro ? null : { label: 'Upload files…', icon: icon('upload'), action: () => pickUpload(false, false) },
      ro ? null : { label: 'Upload a folder…', icon: icon('upload'), action: () => pickUpload(true, false) },
      ro ? null : { label: 'Paste', icon: icon('clipboard-paste'), shortcut: 'Ctrl+V', disabled: !(_clip && _clip.key === rootKey()), action: () => paste(S.path) },
      { separator: true },
      { label: 'Select all', icon: icon('square-dashed'), shortcut: 'Ctrl+A', disabled: !S.entries.length, action: () => selectAll() },
      { label: 'Copy path', icon: icon('link'), action: () => copyPath([S.path]) },
      termItem(S.path),
      spaceItem(S.path),
      { label: 'Download this folder', icon: icon('download'), action: () => _download(zipUrl(S.path)) },
    ].filter(Boolean);
  }

  /** A tree folder. */
  function treeMenu(rel) {
    const ro = readOnly();
    return [
      { label: 'Open', icon: icon('folder'), action: () => go(rel) },
      { label: S.treeOpen.has(rel) ? 'Collapse' : 'Expand', icon: icon(S.treeOpen.has(rel) ? 'chevron-down' : 'chevron-right'), action: () => toggleTree(rel) },
      { label: 'Copy path', icon: icon('link'), action: () => copyPath([rel]) },
      termItem(rel),
      spaceItem(rel),
      !ro && _clip && _clip.key === rootKey() ? { label: 'Paste here', icon: icon('clipboard-paste'), action: () => paste(rel) } : null,
      !ro ? { label: 'New folder here', icon: icon('newFolder'), action: () => navigate({ mode: S.rootMode, path: rel, view: 'files' }).then(() => newItem('folder')) } : null,
      { label: 'Download as .zip', icon: icon('download'), action: () => _download(zipUrl(rel)) },
    ].filter(Boolean);
  }

  function openMenuFor(rel, anchorEl) {
    const items = targets(rel);
    const r = anchorEl?.getBoundingClientRect?.();
    openContextMenu(menuItems(items), { x: r ? r.left : 0, y: r ? r.bottom : 0, keyboard: true, returnFocus: anchorEl });
  }

  function uploadMenu(anchorEl) {
    const r = anchorEl.getBoundingClientRect();
    openContextMenu([
      { label: 'Files…', icon: icon('upload'), action: () => pickUpload(false, false) },
      { label: 'A folder…', icon: icon('folder'), action: () => pickUpload(true, false) },
      { separator: true },
      { label: 'Files from outside sources…', icon: icon('shield-alert'), title: 'Untrusted until you check them in the Trust window', action: () => pickUpload(false, true) },
      { label: 'A folder from outside sources…', icon: icon('shield-alert'), title: 'Untrusted until you check it in the Trust window', action: () => pickUpload(true, true) },
    ], { x: r.left, y: r.bottom, keyboard: true, returnFocus: anchorEl });
  }


  function _parentOf(paths) { return _parent(paths[0] || ''); }

  /** Upload menu pick; `outside` rides with the files chosen. */
  function pickUpload(folder, outside) {
    S.upOutside = !!outside;
    $(folder ? '.ws-folder-input' : '.ws-file-input')?.click();
  }

  function downloadItems(items) {
    if (items.length === 1) {
      const it = items[0];
      _download(it.kind === 'folder' ? zipUrl(it.path) : fileUrl(it.path, { download: true }));
      return;
    }
    const url = zipManyUrl(items.map(i => i.path));
    if (url.length > ZIP_URL_MAX) { uiModule.showToast('Too many items for one download; put them in a folder and download that'); return; }
    _download(url);
  }

  function clip(paths, cut) {
    _clip = { key: rootKey(), params: rootParams(), paths: [...paths], cut };
    uiModule.showToast(`${paths.length === 1 ? _base(paths[0]) : `${paths.length} items`} ${cut ? 'cut' : 'copied'}; paste in a folder with Ctrl+V`);
    for (const b of _allBrowsers) b.renderItems?.();
  }

  async function paste(to) {
    if (readOnly()) return;
    if (!_clip) { uiModule.showToast('Nothing to paste'); return; }
    if (_clip.key !== rootKey()) { uiModule.showToast('Paste works within the folder tree they came from'); return; }
    const c = _clip;
    const ok = await transfer(c.paths, to, { copy: !c.cut });
    if (ok && c.cut) { _clip = null; for (const b of _allBrowsers) b.renderItems?.(); }
  }

  /** Ask how to handle name clashes: keep_both | replace | skip | null (cancel). */
  async function askConflict(names, to, { copy = false, verb = copy ? 'Copy' : 'Move' } = {}) {
    const p = document.createElement('p');
    p.textContent = names.length === 1
      ? `${names[0]} is already in ${display(to)}.`
      : `${names.length} items with these names are already in ${display(to)}: ${names.slice(0, 5).join(', ')}${names.length > 5 ? '…' : ''}`;
    const hint = document.createElement('p');
    hint.className = 'todo-hint';
    hint.textContent = 'Replace moves the ones there now to the Trash (Undo brings them back).';
    const dlg = styledDialog({
      id: 'ws-conflict-dialog', title: `${verb}: names already taken`, body: [p, hint], portal: true,
      buttons: [{ label: 'Cancel', value: null }, { label: 'Skip those', value: 'skip' }, { label: 'Replace', value: 'replace', kind: 'danger' }, { label: 'Keep both', value: 'keep_both', kind: 'primary' }],
    });
    return (await dlg.done) || null;
  }

  /** Move or copy `paths` into folder `to`; asks on clashes. True when done. */
  async function transfer(paths, to, { copy = false } = {}) {
    if (readOnly() || !paths.length) return false;
    const params = rootParams();
    const same = !copy && paths.every(p => _parent(p) === to);
    if (same) return false;
    const call = (mode) => _api(copy ? '/copy' : '/move', { body: { ...params, paths, to, on_conflict: mode } });
    let out;
    try {
      out = await call('ask');
    } catch (e) {
      const clashes = e.status === 409 ? e.data?.detail?.clashes : null;
      if (!Array.isArray(clashes)) { uiModule.showToast(e.message || (copy ? 'Copy failed' : 'Move failed')); load(); return false; }
      const mode = await askConflict(clashes, to, { copy });
      if (!mode) return false;
      try { out = await call(mode); } catch (e2) { uiModule.showToast(e2.message || (copy ? 'Copy failed' : 'Move failed')); load(); return false; }
    }
    const done = (copy ? out.copied : out.moved) || [];
    const skipped = (out.skipped || []).length;
    const where = display(to);
    undoToast(done.length
      ? `${copy ? (done.length === 1 && _parent(done[0].path) === _parent(paths[0]) ? 'Duplicated' : 'Copied') : 'Moved'} ${done.length === 1 ? _base(done[0].path) : `${done.length} items`} ${copy && _parent(done[0].path) === _parent(paths[0]) ? '' : `to ${where}`}${skipped ? `, ${skipped} skipped` : ''}`.replace(/\s+,/, ',').trim()
      : (skipped ? `${skipped} skipped` : 'Already there'), out.undo, params);
    markFresh(done.map(d => d.path));
    S.selected = new Set(done.filter(d => _parent(d.path) === S.path).map(d => d.path));
    changed();
    await load();
    return true;
  }

  async function moveTo(paths) {
    const to = await pickFolder({ title: paths.length === 1 ? `Move ${_base(paths[0])}` : `Move ${paths.length} items`, exclude: paths });
    if (to === null || to === undefined) return;
    await transfer(paths, to);
  }

  async function pickFolder({ title, exclude = [] } = {}) {
    const folders = await allFolders();
    return new Promise((resolve) => {
      const bad = (f) => exclude.some(x => f === x || f.startsWith(x + '/'));
      const opts = [''].concat(folders).filter(f => !bad(f)).slice(0, 3000);
      const sel = document.createElement('select');
      sel.className = 'todo-input ws-move-select';
      sel.setAttribute('aria-label', 'Folder');
      sel.innerHTML = opts.map(f => `<option value="${esc(f)}">${esc(display(f))}</option>`).join('');
      sel.value = opts.includes(S.path) ? S.path : '';
      const dlg = styledDialog({
        id: 'ws-move-dialog', title, body: [sel], focus: sel, portal: true,
        buttons: [{ label: 'Cancel', value: null }, { label: 'Move here', value: 'ok', kind: 'primary' }],
      });
      Promise.resolve(dlg.done).then(v => resolve(v === 'ok' ? sel.value : null));
    });
  }

  /** Move to the Trash; `freed` ({size, after}, from the space view) goes into the message. */
  async function remove(paths, freed = null) {
    if (!freed) paths = paths.filter(p => !entry(p)?.hidden);  // the space view offers only what the server takes
    if (!paths.length) return;
    const gone = rows().filter(r => paths.includes(r.dataset.path));
    gone.forEach(r => { r.hidden = true; });
    try {
      const out = await _api('/delete', { body: { ...rootParams(), paths } });
      const n = (out.trashed || []).length;
      if (S.preview && paths.includes(S.preview.path)) closePreview({ render: false });
      const what = n === 1 ? _base(paths[0]) : `${n} items`;
      undoToast(freed ? `${what} (${freed.size}) moved to the Trash. ${freed.after}` : `${what} moved to the Trash`, out.undo);
      const left = (out.trashed || []).flatMap(t => t.remaining || []);
      if (left.length) uiModule.showToast(`Copied to the Trash, but ${left.length} item${left.length === 1 ? '' : 's'} could not be removed: ${left.slice(0, 3).join(', ')}${left.length > 3 ? '...' : ''}`);
      changed();
    } catch (e) { gone.forEach(r => { r.hidden = false; }); uiModule.showToast(e.message || 'Delete failed'); }
    S.selected.clear();
    reload();
  }

  function selectAll() {
    S.selected = new Set(S.entries.map(x => x.path));
    syncSelection();
  }

  /** Inline name field in `row`'s name cell; resolves the typed name or null (Escape). */
  function nameField(row, initial, { label, file = false } = {}) {
    return new Promise((resolve) => {
      const cell = row.querySelector('.ws-name');
      const input = document.createElement('input');
      input.type = 'text';
      input.className = 'todo-input ws-name-input';
      input.value = initial;
      input.maxLength = 255;
      input.setAttribute('aria-label', label);
      input.spellcheck = false;
      cell.replaceWith(input);
      row.draggable = false;
      let done = false;
      const finish = (v) => { if (done) return; done = true; resolve(v); };
      input.addEventListener('keydown', (e) => {
        e.stopPropagation();
        if (e.key === 'Enter') { e.preventDefault(); finish(input.value.trim()); }
        else if (e.key === 'Escape') { e.preventDefault(); finish(null); }
      });
      input.addEventListener('blur', () => finish(input.value.trim()));
      input.addEventListener('click', (e) => e.stopPropagation());
      input.addEventListener('dblclick', (e) => e.stopPropagation());
      input.focus();
      const dot = file ? initial.lastIndexOf('.') : -1;
      input.setSelectionRange(0, dot > 0 ? dot : initial.length);
    });
  }

  function badName(name) {
    if (/[\\/]/.test(name)) return 'A name has no slashes';
    if (name.startsWith('.')) return 'A name can\'t start with a dot';
    if (name === '..' || name === '.') return 'Not a usable name';
    return '';
  }

  async function startRename(rel) {
    const item = entry(rel);
    const row = $(`.ws-row[data-path="${CSS.escape(rel)}"]`);
    if (!item || !row || readOnly()) return;
    S.renaming = rel;
    const name = await nameField(row, item.name, { label: `New name for ${item.name}`, file: item.kind !== 'folder' });
    S.renaming = null;
    if (!name || name === item.name) { renderItems(); focusRow($(`.ws-row[data-path="${CSS.escape(rel)}"]`)); return; }
    const bad = badName(name);
    if (bad) { uiModule.showToast(bad); renderItems(); return; }
    try {
      const out = await _api('/rename', { body: { ...rootParams(), path: item.path, name } });
      S.selected.clear(); S.selected.add(out.path); S.anchor = out.path;
      undoToast(`Renamed to ${_base(out.path)}`, out.undo);
      markFresh([out.path]);
      changed();
      await load();
      focusRow($(`.ws-row[data-path="${CSS.escape(out.path)}"]`));
    } catch (e) { uiModule.showToast(e.message || 'Rename failed'); load(); }
  }

  /** Inline New folder / New file at the top of the list. */
  async function newItem(kind) {
    if (readOnly() || S.view !== 'files') return;
    if (finding()) clearFind();
    const box = $('.ws-items');
    if (!box) return;
    const here = S.path;
    const params = rootParams();
    const tmp = document.createElement('div');
    const fake = { name: kind === 'folder' ? 'New folder' : 'untitled.md', path: '', kind: kind === 'folder' ? 'folder' : 'text', size: 0, modified: '' };
    tmp.innerHTML = rowHtml(fake);
    const row = tmp.firstElementChild;
    row.classList.add('ws-new-row');
    row.removeAttribute('data-path');
    box.querySelector('.todos-empty, .empty-state')?.parentElement?.remove?.();
    box.prepend(row);
    S.renaming = '\u0000new';
    const name = await nameField(row, fake.name, { label: kind === 'folder' ? `Name of the new folder in ${display(here)}` : `Name of the new file in ${display(here)}`, file: kind !== 'folder' });
    S.renaming = null;
    row.remove();
    if (!name) { renderItems(); return; }
    const bad = badName(name);
    if (bad) { uiModule.showToast(bad); renderItems(); return; }
    const rel = here ? `${here}/${name}` : name;
    try {
      const out = kind === 'folder'
        ? await _api('/folder', { body: { ...params, path: rel } })
        : await apiJson(`${API}/text`, { method: 'PUT', body: { ...params, path: rel, content: '', create: true } });
      undoToast(`${kind === 'folder' ? 'Folder' : 'File'} ${name} created`, out.undo, params);
      markFresh([rel]);
      changed();
      S.selected = new Set([rel]); S.anchor = rel;
      await load();
      const made = $(`.ws-row[data-path="${CSS.escape(rel)}"]`);
      focusRow(made);
      if (kind === 'file') activate(rel);
    } catch (e) { uiModule.showToast(e.message || `Could not create the ${kind}`); load(); }
  }

  async function toLibrary(paths) {
    try {
      const out = await _api('/to-library', { body: { ...rootParams(), paths } });
      const n = (out.documents || []).length;
      const skipped = (out.skipped || []).length;
      undoToast(`${n} added to the Library${skipped ? `, ${skipped} skipped` : ''}`, out.undo);
    } catch (e) { uiModule.showToast(e.message || 'Add to Library failed'); }
  }

  async function fileIntoLibrary(paths) {
    try {
      const out = await _api('/file-into-library', { body: { ...rootParams(), paths } });
      const n = (out.documents || []).length;
      if (!n) { uiModule.showToast((out.skipped || []).length ? 'Nothing readable to file' : 'Nothing to file'); return; }
      if (out.error) { undoToast(`${n} added to the Library; filing did not start: ${out.error}`, out.undo); return; }
      uiModule.showToast(`${n} added to the Library; filing them into the Library / Wiki (each change has its Undo)`, { duration: 6000 });
    } catch (e) { uiModule.showToast(e.message || 'Filing failed'); }
  }

  async function ask(paths, { newChat }) {
    let out;
    const body = { ...rootParams(), paths };
    if (!newChat && chipChat()) body.chat_id = chipChat();
    try { out = await _api('/ask-agent', { body }); } catch (e) { uiModule.showToast(e.message || 'Could not hand these to the agent'); return; }
    if (newChat) {
      try { await window.chatPicker?.startNewChat?.({ materialize: false }); } catch (_) { /* stays in this chat */ }
    }
    if (addChip(out.chip)) uiModule.showToast(`${out.chip.label}: added to the next message`);
    try { cfg.onAsk?.(); } catch (_) { /* host */ }
    document.getElementById('message')?.focus();
  }


  async function openPreview(rel, { quiet = false, focus = !quiet } = {}) {
    if (S.edit && S.edit.path !== rel && !(await finishEdit())) return;
    const seq = ++previewSeq;
    const pane = $('.ws-detail');
    if (pane && !quiet) { pane.hidden = false; renderLoading(pane, 'Loading…'); }
    else if (pane && pane.hidden) { pane.hidden = false; renderLoading(pane, 'Loading…'); }
    $('.ws-layout')?.classList.add('has-detail');
    escSync();
    if (!quiet) noteView(rel);
    let data;
    try { data = await _api('/preview', { query: { path: rel, ...rootParams() } }); } catch (e) {
      if (seq !== previewSeq) return;
      if (pane) renderError(pane, { text: e.message });
      return;
    }
    if (seq !== previewSeq) return;
    S.preview = data;
    renderPreview();
    for (const r of rows()) r.classList.toggle('ws-previewing', r.dataset.path === rel);
    if (focus) pane?.querySelector('.todo-detail-title')?.focus({ preventScroll: true });
  }

  function detailHead(p, actions = '') {
    return `<div class="todo-detail-head">
        <button type="button" class="todo-icon-btn todo-detail-back" data-act="close-preview" title="Close (Esc)" aria-label="Close preview">${icon('back', 14)}</button>
        <span class="ws-ico" aria-hidden="true">${icon(kindOf(p).icon, 15)}</span>
        <span class="todo-detail-title" tabindex="-1">${esc(p.name)}</span>${actions}
      </div>`;
  }

  function renderPreview() {
    const pane = $('.ws-detail');
    const p = S.preview;
    if (!pane || !p || S.edit) return;
    let body;
    let held = 0;
    if (p.kind === 'image') body = `<img class="ws-preview-img" alt="${esc(p.name)}" src="${esc(fileUrl(p.path))}">`;
    else if (p.kind === 'pdf') body = `<iframe class="ws-preview-pdf" title="${esc(p.name)}" src="${esc(fileUrl(p.path))}"></iframe>`;
    else if (typeof p.text === 'string') {
      if (p.markdown) {
        // Untrusted files: remote images wait for "Load images".
        let html = markdownModule.mdToHtml(p.text);
        if (p.outside && !p.imagesShown) ({ html, held } = holdRemoteImages(html));
        body = `<div class="ws-preview-md">${html}</div>`;
        if (held) body = `<div class="todo-field-row trust-actions"><span class="todo-hint">Remote images held back: this file is from outside sources, and loading them tells their server you opened it.</span>
          <button type="button" class="memory-toolbar-btn" data-act="preview-load-images">Load images</button></div>` + body;
      } else body = `<pre class="trust-preview ws-preview-text">${esc(p.text)}</pre>`;
      if (p.truncated) body += '<p class="todo-hint">Only the first part is shown; download for the whole file.</p>';
    } else body = '<p class="todo-hint">No preview for this kind of file. Download it to open it.</p>';
    let extra = '';
    try { extra = cfg.previewActions?.(p, { readOnly: readOnly() }) || ''; } catch (_) { extra = ''; }
    const canEdit = !readOnly() && typeof p.text === 'string' && !p.truncated && !extra;
    const when = fmtDateTime(p.modified, { year: true });
    pane.innerHTML = `
      ${detailHead(p)}
      <div class="todo-detail-body">
        <div class="todo-field"><code class="ws-path">${esc(p.workspace_path || display(p.path))}</code>
          <div class="todo-hint">${esc([kindOf(p).label, _size(p.size), when].filter(Boolean).join(' · '))}${p.outside ? ' · from outside sources (untrusted until marked in the Trust window)' : ''}</div></div>
        <div class="todo-field-row trust-actions">
          ${extra}
          ${canEdit ? `<button type="button" class="memory-toolbar-btn" data-act="preview-edit">${icon('edit', 11)}<span>Edit</span></button>` : ''}
          <button type="button" class="memory-toolbar-btn" data-act="preview-download">${icon('download', 11)}<span>Download</span></button>
          <button type="button" class="memory-toolbar-btn" data-act="preview-menu">${icon('more', 11)}<span>More</span></button>
        </div>
        ${body}
      </div>`;
  }

  function closePreview({ render: draw = true } = {}) {
    previewSeq++;
    S.preview = null;
    if (S.edit) {
      const ed = S.edit;
      clearTimeout(ed.timer);
      S.edit = null;
      if (ed.text !== ed.saved) saveEdit({ ed });
    }
    const pane = $('.ws-detail');
    if (pane) { pane.hidden = true; pane.innerHTML = ''; }
    $('.ws-layout')?.classList.remove('has-detail', 'ws-editing');
    if (draw) for (const r of rows()) r.classList.remove('ws-previewing');
    escSync();
  }

  function togglePreview() {
    S.previewOn = !S.previewOn;
    _savePrefs({ preview: S.previewOn });
    renderToolbar();
    if (!S.previewOn) { if (!S.edit) closePreview(); return; }
    const one = S.selected.size === 1 ? entry([...S.selected][0]) : null;
    if (one && one.kind !== 'folder') openPreview(one.path);
  }


  async function openEditor(rel) {
    if (readOnly()) { openPreview(rel); return; }
    if (S.edit && S.edit.path === rel) { $('.ws-editor')?.focus(); return; }
    if (S.edit && !(await finishEdit())) return;
    const seq = ++previewSeq;
    const pane = $('.ws-detail');
    if (pane) { pane.hidden = false; renderLoading(pane, 'Opening…'); }
    $('.ws-layout')?.classList.add('has-detail', 'ws-editing');
    escSync();
    let data;
    try { data = await _api('/preview', { query: { path: rel, ...rootParams() } }); } catch (e) {
      if (seq !== previewSeq) return;
      if (pane) renderError(pane, { text: e.message });
      return;
    }
    if (seq !== previewSeq) return;
    if (typeof data.text !== 'string' || data.truncated) {
      S.preview = data; $('.ws-layout')?.classList.remove('ws-editing'); renderPreview();
      uiModule.showToast(data.truncated ? 'Too large to edit here; shown read-only' : 'Not a text file; shown as a preview');
      return;
    }
    S.preview = data;
    S.edit = { path: rel, text: data.text, saved: data.text, base: data.version, md: !!data.markdown, showMd: false, timer: null, saving: null };
    noteView(rel);
    renderEditor();
    for (const r of rows()) r.classList.toggle('ws-previewing', r.dataset.path === rel);
    $('.ws-editor')?.focus();
  }

  function renderEditor() {
    const pane = $('.ws-detail');
    const ed = S.edit;
    if (!pane || !ed) return;
    const p = S.preview;
    pane.innerHTML = `
      ${detailHead(p, `<span class="ws-edit-state todo-hint" role="status"></span>
        ${ed.md ? `<button type="button" class="memory-toolbar-btn" data-act="editor-md" aria-pressed="${ed.showMd}">${ed.showMd ? 'Edit' : 'Preview'}</button>` : ''}
        <button type="button" class="memory-toolbar-btn" data-act="editor-save" title="Save (Ctrl+S)">${icon('save', 11)}<span>Save</span></button>`)}
      <div class="todo-detail-body ws-editor-body">
        <code class="ws-path">${esc(p.workspace_path || display(p.path))}</code>
        ${ed.showMd ? `<div class="ws-preview-md">${markdownModule.mdToHtml(ed.text)}</div>`
          : `<textarea class="styled-prompt-input ws-editor" spellcheck="false" aria-label="Contents of ${esc(p.name)}"></textarea>`}
      </div>`;
    const ta = pane.querySelector('.ws-editor');
    if (ta) {
      ta.value = ed.text;
      ta.addEventListener('input', () => {
        ed.text = ta.value;
        editState();
        clearTimeout(ed.timer);
        ed.timer = setTimeout(() => { if (S.edit === ed) saveEdit(); }, SAVE_MS);
      });
      ta.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); e.stopPropagation(); saveEdit({ toast: true }); }
        else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeEditor(); }
      });
    }
    editState();
  }

  function editState(text) {
    const el = $('.ws-edit-state');
    const ed = S.edit;
    if (!el || !ed) return;
    el.textContent = text ?? (ed.text === ed.saved ? 'Saved' : 'Edited');
  }

  /** Save the editor's text; true when on disk. */
  async function saveEdit({ toast = false, force = false, ed = S.edit } = {}) {
    if (!ed) return true;
    clearTimeout(ed.timer);
    if (ed.text === ed.saved && !force) { if (toast) uiModule.showToast(`Saved ${_base(ed.path)}`); return true; }
    if (ed.saving) { await ed.saving; if (ed.text === ed.saved) return true; }
    const sent = ed.text;
    if (S.edit === ed) editState('Saving…');
    const run = (async () => {
      try {
        const out = await apiJson(`${API}/text`, { method: 'PUT', body: { ...rootParams(), path: ed.path, content: sent, base_mtime: force ? null : ed.base } });
        ed.saved = sent; ed.base = out.version;
        if (S.edit === ed) editState();
        markFresh([ed.path]);
        changed();
        if (toast) uiModule.showToast(`Saved ${_base(ed.path)}`);
        return true;
      } catch (e) {
        if (e.status === 409 && S.edit === ed) return conflictEdit(ed);
        if (S.edit === ed) editState('Not saved');
        uiModule.showToast(e.message || 'Not saved');
        return false;
      }
    })();
    ed.saving = run;
    const ok = await run;
    ed.saving = null;
    return ok;
  }

  async function conflictEdit(ed) {
    const p = document.createElement('p');
    p.textContent = `${_base(ed.path)} changed since you opened it (the agent or another window wrote to it).`;
    const dlg = styledDialog({
      id: 'ws-edit-conflict', title: 'The file changed', body: [p], portal: true,
      buttons: [{ label: 'Keep editing', value: null }, { label: 'Load theirs', value: 'reload' }, { label: 'Overwrite with mine', value: 'mine', kind: 'primary' }],
    });
    const v = await dlg.done;
    if (v === 'mine') { ed.saving = null; return saveEdit({ force: true, ed }); }
    if (v === 'reload') { S.edit = null; await openEditor(ed.path); return true; }
    editState('Not saved');
    return false;
  }

  /** Save and leave the editor (if open); false when it could not save. */
  async function finishEdit() {
    if (!S.edit) return true;
    const ok = await saveEdit();
    if (!ok) return false;
    if (S.edit) { clearTimeout(S.edit.timer); S.edit = null; }
    $('.ws-layout')?.classList.remove('ws-editing');
    return true;
  }

  async function closeEditor() {
    const rel = S.edit?.path;
    if (!(await finishEdit())) return;
    closePreview();
    noteView();
    if (rel) focusRow($(`.ws-row[data-path="${CSS.escape(rel)}"]`));
  }


  async function openCleanup(days) {
    await finishEdit();
    S.view = 'cleanup';
    closePreview({ render: false });
    renderNav(); renderToolbar();
    const box = $('.ws-items');
    if (box) renderLoading(box, 'Looking for what to clean up…');
    const key = rootKey();
    let next;
    try {
      const q = { ...rootParams() };
      if (days !== undefined && days !== null && days !== '') q.days = days;
      const out = await _api('/cleanup', { query: q });
      next = { key, days: out.days, items: out.items || [], keep: new Set((out.items || []).map(i => i.path)) };
    } catch (e) {
      next = { key, days: 0, items: [], keep: new Set(), error: e.message };
    }
    if (key !== rootKey()) return;
    S.cleanup = next;
    if (S.view === 'cleanup') renderCleanup();
  }

  function renderCleanup() {
    const box = $('.ws-items');
    const c = S.cleanup;
    if (!box) return;
    box.setAttribute('aria-label', 'Clean up');
    box.setAttribute('role', 'list'); box.removeAttribute('aria-multiselectable');
    if (!c) { renderLoading(box, 'Looking for what to clean up…'); return; }
    if (c.error) { renderError(box, { text: c.error, onRetry: () => openCleanup() }); return; }
    const items = c.items.map(i => `<label class="todo-row ws-clean-row" role="listitem">
        <input type="checkbox" class="ws-clean-pick" data-path="${esc(i.path)}"${c.keep.has(i.path) ? ' checked' : ''}>
        <span class="entity-row-icon" aria-hidden="true">${icon(i.action === 'trash' ? 'trash' : 'folder', 14)}</span>
        <div class="todo-row-main"><div class="todo-title">${esc(i.path)}</div>
          <div class="todo-meta"><span class="todo-tag">${i.action === 'trash' ? 'To the Trash' : 'To Chats/Archived'}</span><span class="todo-meta-text">${esc(i.reason)}</span></div></div>
      </label>`).join('');
    const win = isWin();
    box.innerHTML = `<div class="ws-clean-head">
        <p class="todo-hint">Chat folders (<code>Chats/&lt;chat&gt;</code>) move to <code>Chats/Archived</code> once their chat is archived or deleted. Optionally, anything in <code>Chats/Archived</code> unchanged for some days goes to the Trash.</p>
        <div class="todo-field-row ws-clean-controls">
          <label class="ws-clean-days"><span>Older than</span>
            <input type="number" class="todo-input ws-clean-days-input"${win ? ' id="ws-clean-days"' : ''} min="0" max="3650" value="${esc(c.days || 0)}" aria-label="Days (0 = off)"><span>days to the Trash (0 = off)</span></label>
          <button type="button" class="memory-toolbar-btn" data-act="cleanup-preview">Show list</button>
          <button type="button" class="memory-toolbar-btn" data-act="cleanup-done">${icon('back', 11)}<span>Files</span></button>
        </div>
      </div>
      ${c.items.length ? items : ''}
      <div class="todo-field-row ws-clean-foot">
        <button type="button" class="confirm-btn confirm-btn-primary" data-act="cleanup-run"${c.keep.size && !readOnly() ? '' : ' disabled'}>${icon('broom', 11)}<span>Clean up now${c.keep.size ? ` (${c.keep.size})` : ''}</span></button>
      </div>`;
    if (!c.items.length) {
      const empty = document.createElement('div');
      box.querySelector('.ws-clean-head').after(empty);
      renderEmpty(empty, { icon: 'search', className: 'todos-empty', text: 'Nothing to clean up.' });
    }
  }

  async function runCleanup() {
    const c = S.cleanup;
    if (!c || !c.keep.size) return;
    if (c.key !== rootKey()) { S.cleanup = null; openCleanup(); return; }
    try {
      const out = await _api('/cleanup', { body: { ...rootParams(), paths: [...c.keep], days: c.days } });
      const n = (out.done || []).length;
      undoToast(`Cleaned up ${n} item${n === 1 ? '' : 's'}`, out.undo);
      changed();
    } catch (e) { uiModule.showToast(e.message || 'Clean up failed'); }
    load().then(() => openCleanup(c.days));
  }


  async function openTrash() {
    await finishEdit();
    S.view = 'trash';
    S.selected.clear(); S.anchor = null;
    closePreview({ render: false });
    renderNav(); renderToolbar();
    const box = $('.ws-items');
    if (box) { box.classList.remove('ws-grid'); renderLoading(box, 'Opening the Trash…'); }
    await loadTrash();
  }

  async function loadTrash() {
    const key = rootKey();
    let next;
    try {
      const out = await _api('/trash', { query: rootParams() });
      next = { key, items: out.items || [], truncated: !!out.truncated };
    } catch (e) { next = { key, items: [], error: e.message || 'The Trash could not be read.' }; }
    if (key !== rootKey()) return;
    S.trash = next;
    if (S.view === 'trash') { renderTrash(); renderStatus(); }
  }

  function renderTrash() {
    const box = $('.ws-items');
    const t = S.trash;
    if (!box) return;
    box.classList.remove('ws-grid');
    box.setAttribute('aria-label', 'Trash');
    box.setAttribute('role', 'list'); box.removeAttribute('aria-multiselectable');
    if (!t) { renderLoading(box, 'Opening the Trash…'); return; }
    if (t.error) { renderError(box, { text: t.error, onRetry: () => loadTrash() }); return; }
    const ro = readOnly();
    const head = `<div class="ws-clean-head ws-trash-head">
        <p class="todo-hint">Deleted from ${esc(S.root ? rootLabel() : MOUNT)}. Restore puts an item back where it was (a taken name gets a number).</p>
        <div class="todo-field-row ws-clean-controls">
          <button type="button" class="memory-toolbar-btn" data-act="trash-done">${icon('back', 11)}<span>Files</span></button>
          <button type="button" class="memory-toolbar-btn" data-act="trash-app" title="Everything in the Trash: chats, notes, documents and more">${icon('trash', 11)}<span>Whole Trash</span></button>
        </div>
      </div>`;
    const rowsHtml = t.items.map(i => {
      const when = fmtDateTime(i.deleted_at, { year: true });
      return `<div class="todo-row ws-trash-row" role="listitem" data-trash-id="${esc(i.id)}">
        <span class="entity-row-icon ws-ico ws-ico-${esc(i.kind)}" aria-hidden="true">${icon(kindOf(i).icon, 15)}</span>
        <div class="todo-row-main"><div class="todo-title ws-trash-name">${esc(i.name)}</div>
          <div class="todo-meta"><span class="todo-meta-text ws-trash-from" title="${esc(i.workspace_path || display(i.path))}">${esc(display(_parent(i.path)))}</span>
            <span class="todo-meta-text">Deleted ${esc(when)}</span>${i.kind === 'folder' ? '' : `<span class="todo-meta-text">${esc(_size(i.size))}</span>`}</div></div>
        ${ro ? '' : `<div class="ws-trash-acts">
          <button type="button" class="memory-toolbar-btn" data-act="trash-restore" data-id="${esc(i.id)}" aria-label="Restore ${esc(i.name)}">${icon('rotate-ccw', 11)}<span>Restore</span></button>
          <button type="button" class="memory-toolbar-btn ws-danger" data-act="trash-purge" data-id="${esc(i.id)}" aria-label="Delete ${esc(i.name)} forever">${icon('x', 11)}<span>Delete forever</span></button>
        </div>`}
      </div>`;
    }).join('');
    box.innerHTML = head + rowsHtml + (t.truncated ? '<p class="todo-hint">Only the newest items are shown.</p>' : '');
    if (!t.items.length) {
      const empty = document.createElement('div');
      box.querySelector('.ws-trash-head').after(empty);
      renderEmpty(empty, { icon: 'trash', className: 'todos-empty', text: 'Nothing from here is in the Trash.' });
    }
  }

  async function restoreTrash(ids) {
    if (!ids.length || readOnly()) return;
    try {
      const out = await _api('/trash/restore', { body: { ...rootParams(), ids } });
      const back = out.restored || [];
      const failed = out.failed || [];
      uiModule.showToast(back.length
        ? `${back.length === 1 ? `${_base(back[0].path)} restored to ${display(_parent(back[0].path))}` : `${back.length} items restored`}${failed.length ? `; ${failed[0].error}` : ''}`
        : (failed[0]?.error || 'Nothing restored'), { duration: 5000 });
      markFresh(back.map(b => b.path).filter(Boolean));
      if (back.length) changed();
    } catch (e) { uiModule.showToast(e.message || 'Restore failed'); }
    await loadTrash();
  }

  async function purgeTrash(ids) {
    if (!ids.length || readOnly()) return;
    const item = (S.trash?.items || []).find(i => i.id === ids[0]);
    const ok = await styledConfirm(ids.length === 1 && item
      ? `Delete ${item.name} forever? This cannot be undone.`
      : `Delete ${ids.length} items forever? This cannot be undone.`, { title: 'Delete forever', confirmText: 'Delete forever', danger: true });
    if (!ok) return;
    try {
      const out = await _api('/trash/purge', { body: { ...rootParams(), ids } });
      uiModule.showToast(`${out.purged === 1 ? (item ? item.name : '1 item') : `${out.purged} items`} deleted forever`);
    } catch (e) { uiModule.showToast(e.message || 'Delete failed'); }
    await loadTrash();
  }


  let jobSeq = 0;

  /** Upload `items` ([{file, path}]) into `folder`: one queue job per top-level item (a folder is one job). */
  async function uploadHere(items, folder = S.path, { outside = false } = {}) {
    if (!items.length || readOnly()) return;
    const params = rootParams();
    const groups = new Map();
    for (const it of items) {
      const p = String(it.path || it.file?.name || 'file').replace(/^\/+/, '');
      const top = p.split('/')[0] || p;
      if (!groups.has(top)) groups.set(top, { name: top, folder: p.includes('/'), items: [] });
      groups.get(top).items.push(it);
    }
    let jobs = [...groups.values()];
    const undoSteps = [];
    const taken = await namesIn(folder, params);
    const clashing = jobs.filter(j => taken.has(j.name)).map(j => j.name);
    if (clashing.length) {
      const mode = await askConflict(clashing, folder, { verb: 'Upload' });
      if (!mode) return;
      if (mode === 'skip') jobs = jobs.filter(j => !taken.has(j.name));
      else if (mode === 'replace') {
        try {
          const out = await _api('/delete', { body: { ...params, paths: clashing.map(n => (folder ? `${folder}/${n}` : n)) } });
          undoSteps.push(...(out.undo || []));
        } catch (e) { uiModule.showToast(e.message || 'Could not replace those'); return; }
      }
      if (!jobs.length) { uiModule.showToast('Nothing to upload'); return; }
    }
    const batch = { done: [], chips: [], skipped: 0, failed: 0, cancelled: 0, undo: undoSteps, folder, params, chat: chipChat(), left: jobs.length };
    for (const j of jobs) {
      S.queue.push({ id: ++jobSeq, name: j.name, folder: j.folder, items: j.items, bytes: j.items.reduce((t, it) => t + (it.file?.size || 0), 0),
        sent: 0, state: 'waiting', xhr: null, error: '', dest: folder, outside, batch });
    }
    renderQueue();
    runQueue();
  }

  /** Names already in `folder` (top level). */
  async function namesIn(folder, params) {
    if (folder === S.path && !finding() && !S.truncated && S.view === 'files' && rootKey() === (params.root || params.session_id || '')) {
      return new Set(S.entries.map(e => e.name));
    }
    try { return new Set(((await _api('/list', { query: { path: folder, ...params } })).entries || []).map(e => e.name)); } catch (_) { return new Set(); }
  }

  let queueBusy = false;
  async function runQueue() {
    if (queueBusy) return;
    queueBusy = true;
    try {
      for (;;) {
        const job = S.queue.find(j => j.state === 'waiting');
        if (!job) break;
        job.state = 'sending';
        renderQueue();
        try {
          const out = await uploadItems(job.items, {
            params: job.batch.params, folder: job.dest, outside: job.outside, chatId: job.batch.chat,
            onXhr: (x) => { job.xhr = x; },
            onProgress: (sent, total) => {
              if (sent < 0) job.state = 'saving'; else { job.sent = sent; job.total = total; }
              renderQueueJob(job);
            },
          });
          job.state = 'done';
          job.batch.done.push(...(out.files || []).map(f => (typeof f === 'string' ? f : f?.path)).filter(Boolean));
          job.batch.skipped += (out.skipped || []).length;
          if (out.chip) job.batch.chips.push(out.chip);
        } catch (e) {
          if (e.cancelled) job.state = 'cancelled';
          else { job.state = 'failed'; job.error = e.message || 'Upload failed'; }
        }
        job.xhr = null;
        renderQueue();
        jobFinished(job);
      }
    } finally { queueBusy = false; }
    scheduleQueueHide();
  }

  function cancelJob(id) {
    const job = S.queue.find(j => j.id === id);
    if (!job) return;
    if (job.state === 'waiting') { job.state = 'cancelled'; renderQueue(); jobFinished(job); scheduleQueueHide(); }
    else if (job.state === 'sending' && job.xhr) job.xhr.abort();
  }

  /** Last job of a batch: one toast for it. */
  function jobFinished(job) {
    const b = job.batch;
    if (job.state === 'cancelled') b.cancelled++;
    if (job.state === 'failed') b.failed++;
    if (--b.left > 0) return;
    const n = b.done.length;
    const bits = [`${n} file${n === 1 ? '' : 's'} uploaded to ${display(b.folder)}`];
    if (b.skipped) bits.push(`${b.skipped} skipped`);
    if (b.cancelled) bits.push(`${b.cancelled} cancelled`);
    if (b.failed) bits.push(`${b.failed} failed`);
    const chipPaths = b.chips.flatMap(c => c.paths || []);
    const chip = chipPaths.length ? { ...b.chips[0], paths: chipPaths, label: b.chips.length === 1 ? b.chips[0].label : `${n} files added to ${display(b.folder)}` } : null;
    const canChip = chip && _currentSid() && _currentSid() === (b.chat || S.sid);
    const failedText = S.queue.find(j => j.batch === b && j.state === 'failed')?.error;
    const msg = bits.join(', ') + (failedText && !n ? `: ${failedText}` : '');
    if (b.undo.length) undoToast(msg, b.undo, b.params);
    else uiModule.showToast(msg, canChip ? { action: 'Add to chat', duration: 8000, onAction: () => addChip(chip) } : { duration: 4000 });
    markFresh(b.done.concat(b.folder !== S.path && b.folder ? [b.folder] : []));
    if (n) changed();
    if (isOpen()) load();
  }

  let queueHide = null;
  function scheduleQueueHide() {
    clearTimeout(queueHide);
    if (S.queue.some(j => j.state === 'waiting' || j.state === 'sending' || j.state === 'saving')) return;
    queueHide = setTimeout(() => {
      if (S.queue.some(j => j.state === 'waiting' || j.state === 'sending' || j.state === 'saving')) return;
      S.queue = []; renderQueue();
    }, QUEUE_HIDE_MS);
  }

  const JOB_STATE = { waiting: 'Waiting', sending: '', saving: 'Saving…', done: 'Done', failed: 'Failed', cancelled: 'Cancelled' };

  function jobText(j) {
    if (j.state === 'sending') return j.total ? `${Math.floor((j.sent / j.total) * 100)}% of ${_size(j.total)}` : 'Starting…';
    if (j.state === 'failed') return j.error || 'Failed';
    return JOB_STATE[j.state] || '';
  }

  function jobPct(j) {
    if (j.state === 'done' || j.state === 'saving') return 100;
    if (j.state === 'sending' && j.total) return Math.floor((j.sent / j.total) * 100);
    return 0;
  }

  function jobHtml(j) {
    const live = j.state === 'waiting' || j.state === 'sending';
    return `<div class="ws-job ws-job-${j.state}" data-job="${j.id}">
      <span class="ws-ico" aria-hidden="true">${icon(j.folder ? 'folder' : 'file', 13)}</span>
      <span class="ws-job-name" title="${esc(display(j.dest ? `${j.dest}/${j.name}` : j.name))}">${esc(j.name)}${j.items.length > 1 ? ` <span class="todo-hint">(${j.items.length} files)</span>` : ''}${j.outside ? ' <span class="todo-tag ws-outside-tag">outside</span>' : ''}</span>
      <progress class="ws-job-bar" max="100" value="${jobPct(j)}" aria-label="${esc(j.name)} upload"></progress>
      <span class="ws-job-state todo-hint">${esc(jobText(j))}</span>
      ${live ? `<button type="button" class="todo-icon-btn ws-job-cancel" data-act="job-cancel" data-job="${j.id}" title="Cancel" aria-label="Cancel uploading ${esc(j.name)}">${icon('x', 12)}</button>` : '<span class="ws-job-cancel" aria-hidden="true"></span>'}
    </div>`;
  }

  function renderQueue() {
    const el = $('.ws-queue');
    if (!el) return;
    if (!S.queue.length) { el.hidden = true; el.innerHTML = ''; return; }
    const busy = S.queue.filter(j => j.state === 'waiting' || j.state === 'sending' || j.state === 'saving').length;
    el.hidden = false;
    el.innerHTML = `<div class="ws-queue-head"><span>${busy ? `Uploading ${busy} of ${S.queue.length}` : 'Uploads finished'}</span>
        ${busy ? '' : '<button type="button" class="memory-toolbar-btn" data-act="queue-clear">Clear</button>'}</div>
      <div class="ws-queue-list">${S.queue.map(jobHtml).join('')}</div>`;
  }

  function renderQueueJob(j) {
    const row = $(`.ws-job[data-job="${j.id}"]`);
    if (!row) { renderQueue(); return; }
    const bar = row.querySelector('progress'); if (bar) bar.value = jobPct(j);
    const st = row.querySelector('.ws-job-state'); if (st) st.textContent = jobText(j);
  }

  /** Desktop drop: where, and whether it is from outside sources. */
  async function confirmDrop(items, to) {
    if (!items.length || readOnly()) return;
    const n = items.length;
    const p = document.createElement('p');
    p.textContent = `Upload ${n} file${n === 1 ? '' : 's'} to ${display(to)}.`;
    const check = _outsideCheck('ws-drop-up-outside');
    const dlg = styledDialog({
      id: 'ws-drop-upload-dialog', title: 'Upload dropped files', body: [p, check], portal: true,
      buttons: [{ label: 'Cancel', value: null }, { label: 'Upload', value: 'ok', kind: 'primary' }],
    });
    if ((await dlg.done) !== 'ok') return;
    await uploadHere(items, to, { outside: !!check.querySelector('input')?.checked });
  }


  const DRAG_TYPE = 'application/x-outis-workspace';
  let dragPaths = null;

  function dropFolderOf(el) {
    const t = el?.closest?.('.ws-row[data-kind="folder"], .ws-tree-row[data-folder], .ws-crumb[data-folder]');
    if (!t || !host.contains(t)) return null;
    return t.dataset.folder ?? t.dataset.path;
  }

  function clearDropMarks() { host.querySelectorAll('.ws-drop-into').forEach(el => el.classList.remove('ws-drop-into')); }


  function wire() {
    const box = host.querySelector('.ws-browser') || host;
    _browsers.set(box, api);
    _allBrowsers.add(api);
    space.wire(host);
    host.addEventListener('click', (e) => {
      if (S.view === 'space' && space.click(e)) return;
      const t = e.target.closest('button, .ws-row, .ws-tree-row, input, label, .ws-pathbar');
      if (!t || !box.contains(t)) return;
      if (t.id === 'ws-close') return;
      const act = t.dataset.act || (t.matches('.ws-tree-row') ? e.target.closest('.ws-twisty')?.dataset.act : undefined);
      try { if (act && cfg.onAction?.(act, t)) return; } catch (_) { /* host */ }
      if (t.matches('.ws-pathbar')) { if (e.target === t || e.target.matches('.ws-crumbs')) editPath(); return; }
      if (t.dataset.place) { openPlace(t.dataset.place); return; }
      if (t.matches('.ws-tree-row')) {
        if (act === 'tree-toggle') { toggleTree(t.dataset.folder); return; }
        go(t.dataset.folder); return;
      }
      if (t.dataset.folder !== undefined && t.matches('button')) { go(t.dataset.folder); return; }
      if (t.dataset.sort) { setSort(t.dataset.sort); return; }
      if (act === 'space') { navigate({ path: S.path, view: S.view === 'space' ? 'files' : 'space' }); return; }
      if (act === 'back') { goBack(); return; }
      if (act === 'forward') { goForward(); return; }
      if (act === 'up') { goUp(); return; }
      if (act === 'copy-path') { copyPath(S.selected.size ? [...S.selected] : [S.path]); return; }
      if (act === 'cleanup') { openCleanup(); return; }
      if (act === 'cleanup-done') { S.view = 'files'; render(); return; }
      if (act === 'upload-menu') { uploadMenu(t); return; }
      if (act === 'upload-files') { $('.ws-file-input')?.click(); return; }
      if (act === 'upload-folder') { $('.ws-folder-input')?.click(); return; }
      if (act === 'new-folder') { newItem('folder'); return; }
      if (act === 'new-file') { newItem('file'); return; }
      if (act === 'zip-here') { _download(zipUrl(S.path)); return; }
      if (act === 'toggle-preview') { togglePreview(); return; }
      if (act === 'view-menu') { viewMenu(t); return; }
      if (act === 'find-options') { toggleFindBar(); return; }
      if (act === 'find-clear') { clearFind(); $('.ws-find-q')?.focus(); return; }
      if (t.dataset.scope) { setFind({ scope: t.dataset.scope }); return; }
      if (act === 'trash-done') { S.view = 'files'; render(); return; }
      if (act === 'trash-app') { openWindow('trash'); return; }
      if (act === 'trash-restore') { restoreTrash([t.dataset.id]); return; }
      if (act === 'trash-purge') { purgeTrash([t.dataset.id]); return; }
      if (act === 'job-cancel') { cancelJob(Number(t.dataset.job)); return; }
      if (act === 'queue-clear') { S.queue = S.queue.filter(j => ['waiting', 'sending', 'saving'].includes(j.state)); renderQueue(); return; }
      if (act === 'clear-selection') { S.selected.clear(); syncSelection(); return; }
      if (act === 'bulk-menu') { openMenuFor(null, t); return; }
      if (act === 'close-preview') { if (S.edit) closeEditor(); else { closePreview(); noteView(); } return; }
      if (act === 'preview-download' && S.preview) { _download(fileUrl(S.preview.path, { download: true })); return; }
      if (act === 'preview-menu' && S.preview) { openMenuFor(S.preview.path, t); return; }
      if (act === 'preview-edit' && S.preview) { openEditor(S.preview.path); return; }
      if (act === 'preview-load-images' && S.preview) { S.preview.imagesShown = true; renderPreview(); return; }
      if (act === 'editor-save') { saveEdit({ toast: true }); return; }
      if (act === 'editor-md' && S.edit) { S.edit.showMd = !S.edit.showMd; renderEditor(); return; }
      if (act === 'cleanup-preview') { openCleanup($('.ws-clean-days-input')?.value ?? ''); return; }
      if (act === 'cleanup-run') { runCleanup(); return; }
      const row = t.closest('.ws-row[data-path]');
      if (!row) return;
      const rel = row.dataset.path;
      if (act === 'row-menu') { e.stopPropagation(); openMenuFor(rel, t); return; }
      if (e.shiftKey || e.ctrlKey || e.metaKey) { select(rel, { toggle: e.ctrlKey || e.metaKey, range: e.shiftKey }); focusRow(row); return; }
      select(rel);
      focusRow(row);
      if (e.pointerType === 'touch' || (typeof matchMedia === 'function' && matchMedia('(hover: none)').matches)) activate(rel);
    });
    // grid thumbnail that cannot be made: the kind icon shows instead
    host.addEventListener('error', (e) => { if (e.target?.matches?.('.ws-thumb-img')) e.target.remove(); }, true);
    host.addEventListener('dblclick', (e) => {
      const row = e.target.closest('.ws-row[data-path]');
      if (!row || !box.contains(row) || e.target.closest('button, input')) return;
      select(row.dataset.path);
      activate(row.dataset.path);
    });
    host.addEventListener('mousedown', (e) => {
      const items = e.target.closest('.ws-items');
      if (!items || !box.contains(items) || e.target !== items || e.button !== 0 || S.view !== 'files') return;
      const add = e.ctrlKey || e.metaKey || e.shiftKey;
      const base = add ? new Set(S.selected) : new Set();
      if (!add && S.selected.size) { S.selected.clear(); S.anchor = null; syncSelection(); }
      const r0 = items.getBoundingClientRect();
      const x0 = e.clientX - r0.left + items.scrollLeft; const y0 = e.clientY - r0.top + items.scrollTop;
      let lasso = null;
      const move = (ev) => {
        const r = items.getBoundingClientRect();
        const x1 = ev.clientX - r.left + items.scrollLeft; const y1 = ev.clientY - r.top + items.scrollTop;
        if (!lasso && Math.abs(x1 - x0) + Math.abs(y1 - y0) < 5) return;
        if (!lasso) { lasso = document.createElement('div'); lasso.className = 'ws-lasso'; lasso.setAttribute('aria-hidden', 'true'); items.appendChild(lasso); }
        const L = Math.min(x0, x1); const T = Math.min(y0, y1); const W = Math.abs(x1 - x0); const H = Math.abs(y1 - y0);
        Object.assign(lasso.style, { left: `${L}px`, top: `${T}px`, width: `${W}px`, height: `${H}px` });
        const next = new Set(base);
        const grid = S.layout === 'grid';
        for (const row of rows()) {
          const top = row.offsetTop; const bottom = top + row.offsetHeight;
          const left = row.offsetLeft; const right = left + row.offsetWidth;
          if (bottom >= T && top <= T + H && (!grid || (right >= L && left <= L + W))) next.add(row.dataset.path);
        }
        S.selected = next;
        syncSelection();
        ev.preventDefault();
      };
      const up = () => {
        document.removeEventListener('mousemove', move);
        document.removeEventListener('mouseup', up);
        if (lasso) { lasso.remove(); const first = rows().find(r => S.selected.has(r.dataset.path)); if (first) { S.anchor = first.dataset.path; focusRow(first); } }
      };
      document.addEventListener('mousemove', move);
      document.addEventListener('mouseup', up);
    });
    host.addEventListener('input', (e) => {
      if (!e.target.matches?.('.ws-find-q') || !box.contains(e.target)) return;
      clearTimeout(findTimer);
      const q = e.target.value;
      e.target.closest('.ws-find')?.classList.toggle('has-q', !!q.trim());
      findTimer = setTimeout(() => setQuery(q), FIND_MS);
    });
    host.addEventListener('change', (e) => {
      const t = e.target;
      if (!box.contains(t) || space.change(e)) return;
      if (t.matches('.ws-file-input, .ws-folder-input')) {
        const items = [...(t.files || [])].map(f => ({ file: f, path: f.webkitRelativePath || f.name }));
        const outside = S.upOutside;
        S.upOutside = false;
        t.value = '';
        uploadHere(items, S.path, { outside });
      } else if (t.matches('.ws-f-kind')) { setFind({ kind: t.value });
      } else if (t.matches('.ws-f-days')) { setFind({ days: t.value });
      } else if (t.matches('.ws-clean-pick') && S.cleanup) {
        if (t.checked) S.cleanup.keep.add(t.dataset.path); else S.cleanup.keep.delete(t.dataset.path);
        renderCleanup();
        host.querySelector(`.ws-clean-pick[data-path="${CSS.escape(t.dataset.path)}"]`)?.focus();
      }
    });
    host.addEventListener('focusout', (e) => {
      if (e.target.matches?.('.ws-path-input') && !e.target.hidden) setTimeout(() => { if (document.activeElement !== e.target) endPathEdit(); }, 0);
    });
    host.addEventListener('keydown', (e) => {
      if (!box.contains(e.target)) return;
      const k = e.key;
      const mod = e.ctrlKey || e.metaKey;
      if (e.target.matches?.('.ws-path-input')) {
        if (k === 'Enter') { e.preventDefault(); submitPath(e.target.value); }
        else if (k === 'Escape') { e.preventDefault(); e.stopPropagation(); endPathEdit(); $('.ws-crumbs')?.focus(); }
        return;
      }
      if (e.target.matches?.('.ws-find-q') && k === 'Escape' && e.target.value) {
        e.preventDefault(); e.stopPropagation(); e.target.value = ''; setQuery(''); return;
      }
      if (e.target.matches?.('.ws-clean-days-input') && k === 'Enter') { e.preventDefault(); openCleanup(e.target.value); return; }
      if (S.view === 'space' && !mod && $('.ws-items')?.contains(e.target) && space.key(e)) { e.preventDefault(); return; }
      const typing = e.target.matches?.('input, textarea, select, [contenteditable="true"]');
      if (typing) return;
      if (mod && (k === 'l' || k === 'L')) { e.preventDefault(); editPath(); return; }
      if (e.altKey && k === 'ArrowLeft') { e.preventDefault(); goBack(); return; }
      if (e.altKey && k === 'ArrowRight') { e.preventDefault(); goForward(); return; }
      if (e.altKey && k === 'ArrowUp') { e.preventDefault(); goUp(); return; }
      if (!browsing()) return;
      if (mod && (k === 'z' || k === 'Z') && !e.shiftKey && !readOnly()) { e.preventDefault(); undoLast(); return; }
      if (S.view !== 'files') return;
      if (mod && e.shiftKey && (k === 'N' || k === 'n')) { e.preventDefault(); newItem('folder'); return; }
      if (mod && (k === 'v' || k === 'V') && !readOnly()) {
        e.preventDefault();
        const r = e.target.closest?.('.ws-tree-row');
        paste(r ? r.dataset.folder : S.path); return;
      }
      const tree = e.target.closest?.('.ws-tree-row');
      if (tree && e.target === tree) { treeKey(e, tree); return; }
      const row = e.target.closest?.('.ws-row[data-path]');
      if (!row || e.target !== row) {
        if (mod && (k === 'a' || k === 'A') && e.target.closest?.('.ws-items')) { e.preventDefault(); selectAll(); }
        return;
      }
      const all = rows();
      const i = all.indexOf(row);
      const rel = row.dataset.path;
      const ro = readOnly();
      const moveTo2 = (next) => {
        if (!next) return;
        if (e.shiftKey) select(next.dataset.path, { range: true });
        else if (!mod) select(next.dataset.path);
        focusRow(next);
      };
      const across = S.layout === 'grid' ? Math.max(1, all.filter(r => r.offsetTop === all[0].offsetTop).length) : 1;
      if (k === 'ArrowDown' || k === 'ArrowUp') {
        e.preventDefault();
        moveTo2(all[clamp(i + (k === 'ArrowDown' ? across : -across), 0, all.length - 1)]);
      } else if (S.layout === 'grid' && (k === 'ArrowLeft' || k === 'ArrowRight') && !e.altKey) {
        e.preventDefault();
        moveTo2(all[clamp(i + (k === 'ArrowRight' ? 1 : -1), 0, all.length - 1)]);
      } else if (k === 'Home' || k === 'End') {
        e.preventDefault();
        moveTo2(k === 'Home' ? all[0] : all[all.length - 1]);
      } else if (k === 'PageDown' || k === 'PageUp') {
        e.preventDefault();
        moveTo2(all[clamp(i + (k === 'PageDown' ? 10 : -10), 0, all.length - 1)]);
      } else if (k === 'Enter') {
        e.preventDefault();
        select(rel); activate(rel);
      } else if (k === ' ') {
        e.preventDefault();
        if (mod) select(rel, { toggle: true }); else quickLook(rel);
      } else if (k === 'Delete' && !ro) {
        e.preventDefault();
        remove(targets(rel).map(x => x.path));
      } else if (k === 'F2' && !ro) {
        e.preventDefault();
        select(rel); startRename(rel);
      } else if (mod && (k === 'a' || k === 'A')) {
        e.preventDefault();
        selectAll();
      } else if (mod && (k === 'c' || k === 'C')) {
        e.preventDefault(); clip(targets(rel).map(x => x.path), false);
      } else if (mod && (k === 'x' || k === 'X') && !ro) {
        e.preventDefault(); clip(targets(rel).map(x => x.path), true);
      } else if (mod && (k === 'd' || k === 'D') && !ro) {
        e.preventDefault(); const ps = targets(rel).map(x => x.path); transfer(ps, _parentOf(ps), { copy: true });
      } else if (k === 'Backspace' && (S.path || finding())) {
        e.preventDefault();
        goUp();
      } else if (k.length === 1 && !mod && !e.altKey && /\S/.test(k)) {
        const lc = k.toLowerCase();
        const order = all.slice(i + 1).concat(all.slice(0, i + 1));
        const hit = order.find(r => (entry(r.dataset.path)?.name || '').toLowerCase().startsWith(lc));
        if (hit) { e.preventDefault(); moveTo2(hit); }
      }
    });

    function treeKey(e, tree) {
      const all = [...host.querySelectorAll('.ws-tree-row')];
      const i = all.indexOf(tree);
      const rel = tree.dataset.folder;
      const focus = (el) => { if (!el) return; all.forEach(x => { x.tabIndex = -1; }); el.tabIndex = 0; el.focus(); };
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); focus(all[clamp(i + (e.key === 'ArrowDown' ? 1 : -1), 0, all.length - 1)]); }
      else if (e.key === 'ArrowRight') {
        e.preventDefault();
        if (tree.getAttribute('aria-expanded') === 'false') toggleTree(rel); else focus(all[i + 1]);
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        if (tree.getAttribute('aria-expanded') === 'true' && rel) toggleTree(rel);
        else focus(host.querySelector(`.ws-tree-row[data-folder="${CSS.escape(_parent(rel))}"]`));
      } else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(rel); }
    }

    host.addEventListener('dragstart', (e) => {
      const row = e.target.closest?.('.ws-row[data-path]');
      if (!row || !box.contains(row) || readOnly()) return;
      if (!S.selected.has(row.dataset.path)) select(row.dataset.path);
      dragPaths = [...S.selected].filter(p => !entry(p)?.hidden);
      if (!dragPaths.length) { e.preventDefault(); dragPaths = null; return; }
      try {
        e.dataTransfer.setData(DRAG_TYPE, JSON.stringify({ key: rootKey(), paths: dragPaths }));
        e.dataTransfer.setData('text/plain', dragPaths.map(agentPath).join('\n'));
        e.dataTransfer.effectAllowed = 'copyMove';
      } catch (_) { /* old browser */ }
      row.classList.add('ws-dragging');
    });
    host.addEventListener('dragend', () => { dragPaths = null; clearDropMarks(); host.querySelectorAll('.ws-dragging').forEach(el => el.classList.remove('ws-dragging')); });
    host.addEventListener('dragover', (e) => {
      const files = hasFiles(e.dataTransfer);
      const ours = !!dragPaths;
      if (!ours && !files) return;
      const to = dropFolderOf(e.target);
      clearDropMarks();
      if (to === null || readOnly()) return;
      if (ours && dragPaths.some(p => to === p || to.startsWith(p + '/'))) return;
      e.preventDefault();
      if (ours) { e.stopPropagation(); e.dataTransfer.dropEffect = e.ctrlKey || e.metaKey ? 'copy' : 'move'; }
      e.target.closest('.ws-row, .ws-tree-row, .ws-crumb')?.classList.add('ws-drop-into');
    });
    host.addEventListener('drop', (e) => {
      if (!dragPaths) return;
      const to = dropFolderOf(e.target);
      const paths = dragPaths;
      dragPaths = null;
      clearDropMarks();
      if (to === null) return;
      e.preventDefault(); e.stopPropagation();
      transfer(paths, to, { copy: e.ctrlKey || e.metaKey });
    });
    const main = host.querySelector('.ws-main');
    dropZone(main, {
      enabled: () => S.view === 'files' && !readOnly(),
      folders: true, overClass: 'ws-drop-target', stop: true,
      onFiles: (items, { event } = {}) => { const to = dropFolderOf(event?.target); clearDropMarks(); confirmDrop(items, to ?? S.path); },
    });
    liveOff = liveWatch(['workspace', 'projects'], () => load({ live: true }), {
      isOpen, root: () => host,
      filter: (p) => p.area === 'workspace'
        || ((p.what || []).some(w => w === 'turn' || w === 'files') && (!project || !Array.isArray(p.ids) || p.ids.includes(project))),
      busy: () => S.view !== 'files' || !!S.renaming,
    });
  }

  /** Escape: editor / preview, then multi-selection, then the find box. */
  function hasInner() {
    const detail = $('.ws-detail');
    return !!S.preview || !!S.edit || (detail && !detail.hidden) || S.selected.size > 1 || finding() || S.view === 'trash' || S.view === 'space';
  }
  function leaveInner() {
    const detail = $('.ws-detail');
    if (S.edit) { closeEditor(); return; }
    if (S.preview || (detail && !detail.hidden)) { closePreview(); noteView(); }
    else if (S.selected.size > 1) { S.selected.clear(); S.anchor = null; syncSelection(); }
    else if (finding()) clearFind();
    else if (S.view === 'trash') { S.view = 'files'; render(); }
    else if (S.view === 'space') { if (space.ticked()) space.clear(); else navigate({ path: S.path, view: 'files' }); }
    escSync();
  }

  function destroy() {
    if (S.edit) saveEdit({ ed: S.edit });
    term?.destroy(); term = null;
    liveOff?.(); liveOff = null;
    _allBrowsers.delete(api);
    clearTimeout(freshTimer); clearTimeout(findTimer);
  }

  /** Window opening in a chat: its own folder (Chats/<chat>), not the whole workspace. */
  async function landHome() {
    if (project || S.rootMode !== 'chat' || !_currentSid()) return;
    await loadPlaces();
    if (S.root?.kind !== 'project' && S.places?.home) S.path = S.places.home;
  }

  const api = {
    S, load, render, renderItems, go, navigate, reveal, markFresh, syncRoot, closePreview, openPreview, openEditor, hasInner, leaveInner,
    destroy, setStatus, landHome, openTerminal, pushHist, menuFor: (rel) => menuItems(targets(rel)), spaceMenu: space.menu, backgroundMenu, treeMenu, rootParams, fileUrl, finishEdit,
  };
  wire();
  return api;
}

const _allBrowsers = new Set();

// ── upload helpers ──────────────────────────────────────────────

/** POST the upload form with progress (fetch has none); rejects with the server's detail. */
function _postWithProgress(fd, onProgress, onXhr = null) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    onXhr?.(xhr);
    xhr.onabort = () => { const e = new Error('Cancelled'); e.cancelled = true; reject(e); };
    xhr.open('POST', `${API}/upload`);
    xhr.withCredentials = true;
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded, e.total); };
    xhr.upload.onload = () => onProgress(-1, -1);
    xhr.onerror = () => reject(new Error('network error'));
    xhr.onload = () => {
      let data = null;
      try { data = JSON.parse(xhr.responseText); } catch (_) { data = null; }
      if (xhr.status >= 200 && xhr.status < 300) { resolve(data || {}); return; }
      const e = new Error(detailText(data, `Request failed (${xhr.status})`));
      e.status = xhr.status;
      reject(e);
    };
    xhr.send(fd);
  });
}

/** Upload [{file, path}] to the workspace; returns the server result. `params` = root params (else `sid`). */
export async function uploadItems(items, { sid = '', params = null, folder = '', chatFolder = false, outside = false, chatId = '', onProgress = null, onXhr = null } = {}) {
  const fd = new FormData();
  for (const it of items) {
    fd.append('files', it.file, it.file.name);
    fd.append('paths', it.path || it.file.webkitRelativePath || it.file.name);
  }
  for (const [k, v] of Object.entries(params || (sid ? { session_id: sid } : {}))) fd.append(k, v);
  if (folder) fd.append('folder', folder);
  if (chatFolder) fd.append('chat_folder', 'true');
  if (outside) fd.append('outside', 'true');
  if (chatId) fd.append('chat_id', chatId);
  if (onProgress) return _postWithProgress(fd, onProgress, onXhr);
  return _api('/upload', { form: fd });
}

function _uploadedText(out, display = (rel) => MOUNT + (rel ? `/${rel}` : '')) {
  const n = (out.files || []).length;
  const skipped = (out.skipped || []).length;
  return `${n} file${n === 1 ? '' : 's'} uploaded to ${display(out.folder || '')}${skipped ? `, ${skipped} skipped` : ''}`;
}

/** Composer upload: chat upload folder, then chip. */
async function _uploadFromComposer(items, outside) {
  if (!items.length) return;
  const sm = _sm();
  let sid = _currentSid();
  if (!sid && sm?.hasPendingChat?.()) {
    try { await sm.materializePendingSession(); } catch (_) { /* reported by sessions.js */ }
    sid = _currentSid();
  }
  uiModule.showToast(`Uploading ${items.length} file${items.length === 1 ? '' : 's'} to the workspace…`, { duration: 60000 });
  try {
    const out = await uploadItems(items, sid ? { sid, chatFolder: true, outside } : { folder: 'Shared', outside });
    uiModule.showToast(_uploadedText(out), { duration: 4000 });
    if (out.chip) addChip(out.chip);
  } catch (e) { uiModule.showToast(e.message || 'Upload failed'); }
  if (isWorkspaceOpen()) W?.load();
}

function _pickFiles({ folder = false } = {}) {
  return new Promise((resolve) => {
    const input = document.createElement('input');
    input.type = 'file';
    input.multiple = true;
    if (folder) input.webkitdirectory = true;
    input.hidden = true;
    document.body.appendChild(input);
    input.addEventListener('change', () => {
      const files = [...(input.files || [])].map(f => ({ file: f, path: f.webkitRelativePath || f.name }));
      input.remove();
      resolve(files);
    }, { once: true });
    input.addEventListener('cancel', () => { input.remove(); resolve([]); }, { once: true });
    input.click();
  });
}

function _outsideCheck(id) {
  const wrap = document.createElement('label');
  wrap.className = 'todo-inline-check ws-outside';
  wrap.innerHTML = `<input type="checkbox" id="${id}"><span>From outside sources (untrusted until you check it in the Trust window)</span>`;
  return wrap;
}

/** More tools > Upload to workspace. */
export async function openComposerUpload() {
  const check = _outsideCheck('ws-up-outside');
  const hint = document.createElement('p');
  hint.className = 'todo-hint';
  hint.textContent = "The files go to this chat's upload folder; a chip tells the agent where they are.";
  const dlg = styledDialog({
    id: 'ws-upload-dialog', title: 'Upload to workspace', body: [hint, check],
    buttons: [{ label: 'Cancel', value: null }, { label: 'Folder…', value: 'folder' }, { label: 'Files…', value: 'files', kind: 'primary' }],
  });
  const choice = await dlg.done;
  if (!choice) return;
  const outside = !!check.querySelector('input')?.checked;
  const items = await _pickFiles({ folder: choice === 'folder' });
  await _uploadFromComposer(items, outside);
}

/** Chat drop: Attach or Upload to workspace. `entries` = FileSystem entries taken during drop. */
export async function offerDrop(files, entries, { attach } = {}) {
  const hasFolder = (entries || []).some(e => e && e.isDirectory);
  const n = files.length;
  const check = _outsideCheck('ws-drop-outside');
  const hint = document.createElement('p');
  hint.className = 'todo-hint';
  hint.textContent = hasFolder
    ? 'Folders can only go to the workspace.'
    : `${n} file${n === 1 ? '' : 's'}: attach to the next message, or put in this chat's workspace upload folder.`;
  const dlg = styledDialog({
    id: 'ws-drop-dialog', title: 'Add dropped files', body: [hint, check],
    buttons: [{ label: 'Cancel', value: null },
      ...(hasFolder || typeof attach !== 'function' ? [] : [{ label: 'Attach to message', value: 'attach' }]),
      { label: 'Upload to workspace', value: 'workspace', kind: 'primary' }],
  });
  const choice = await dlg.done;
  if (choice === 'attach') { await attach(files, { outside: !!check.querySelector('input')?.checked }); return 'attach'; }
  if (choice !== 'workspace') return null;
  const outside = !!check.querySelector('input')?.checked;
  const items = (entries || []).some(Boolean) ? await filesFromEntries(entries) : files.map(f => ({ file: f, path: f.name }));
  await _uploadFromComposer(items, outside);
  return 'workspace';
}

// ── the Workspace window ────────────────────────────────────────

let W = null;
let _win = null;
let _escSync = null;  // preview/selection Escape layer
let _returnFocus = null;

export function isWorkspaceOpen() { return isWindowShown(document.getElementById(MODAL_ID)); }

let _vRoot = null;
function _viewState(file) {
  const S = W?.S || {};
  return { mode: S.rootMode, path: S.path || '', file: file ?? (S.preview?.path || '') };
}
function _noteView(file) {
  if (!W) return;
  const s = _viewState(file);
  pushView('workspace', sameView(s, _vRoot) ? null : s);
}
registerView('workspace', async (state) => {
  const s = state || _vRoot;
  if (!s || !isWorkspaceOpen() || !W) return false;
  const S = W.S;
  if (s.mode !== S.rootMode) {
    S.rootMode = s.mode === 'default' ? 'default' : 'chat';
    S.sid = S.rootMode === 'chat' ? _currentSid() : '';
    S.entries = [];
  }
  S.view = 'files';
  S.path = s.path || '';
  S.q = ''; S.fKind = ''; S.fDays = '';
  S.selected.clear(); S.anchor = null;
  W.closePreview({ render: false });
  await W.load();
  W.pushHist();
  if (s.file) await W.openPreview(s.file);
  return true;
});

function _defaultRoot(opts) {
  if (opts.root !== 'default' || !W || W.S.rootMode === 'default') return;
  W.S.rootMode = 'default'; W.S.sid = ''; W.S.entries = [];
}
async function _showFile(opts) {
  if (!opts.file || !W) return;
  const rel = String(opts.file);
  W.S.selected.clear(); W.S.selected.add(rel);
  await W.reveal([rel]);
  await W.openPreview(rel);
}

export async function openWorkspace(opts = {}) {
  if (opts.file && opts.path === undefined) { const f = String(opts.file); opts = { ...opts, path: f.includes('/') ? f.slice(0, f.lastIndexOf('/')) : '' }; }
  const fresh = !isWorkspaceOpen();
  if (fresh) _returnFocus = document.activeElement;
  let modal = document.getElementById(MODAL_ID);
  if (modal && _win?.isOpen() && W) {
    const before = W.S.sid;
    W.syncRoot();
    _defaultRoot(opts);
    if (opts.path !== undefined) W.S.path = String(opts.path || '');
    else if (W.S.sid !== before) await W.landHome();
    if (fresh) _vRoot = _viewState(); else _noteView();
    modal.classList.remove('hidden'); await W.load(); W.pushHist(); await _showFile(opts); _focusIn(); return;
  }
  modal?.remove();
  W?.destroy(); W = null;
  _win = buildToolWindow({
    id: MODAL_ID,
    title: 'Workspace',
    icon: icon(CONCEPT.workspace, 14),
    titleId: 'ws-modal-title',
    closeId: 'ws-close',
    contentClass: 'todos-modal-content ws-modal-content',
    returnFocus: _returnFocus,
    onClose: () => closeWorkspace(),
    body: browserHtml({ window: true }),
  });
  modal = _win.modal;
  W = createFileBrowser(modal, {
    isOpen: isWorkspaceOpen,
    escSync: () => _escSync?.(),
    onAsk: () => closeWorkspace(),
    onView: (file) => _noteView(file),
  });
  // Phone strip; folders that do not fit go under More (as in Projects / Tasks)
  fitTabRow(modal.querySelector('.ws-nav'), { items: '.todos-nav-item', moreClass: 'todos-nav-item', label: 'More folders' });
  _escSync = _win.escapeLayer(() => !!W?.hasInner(), () => W?.leaveInner());
  W.syncRoot();
  _defaultRoot(opts);
  if (opts.path !== undefined) W.S.path = String(opts.path || ''); else await W.landHome();
  _vRoot = _viewState();
  await W.load();
  W.pushHist();
  await _showFile(opts);
  _focusIn();
}

function _focusIn() {
  const modal = document.getElementById(MODAL_ID);
  if (!modal || modal.contains(document.activeElement)) return;
  (modal.querySelector('.ws-row.selected') || modal.querySelector('.ws-row') || modal.querySelector('.ws-crumbs'))?.focus({ preventScroll: true });
}

export function closeWorkspace() {
  if (W) { W.S.preview = null; W.S.selected.clear(); W.S.view = 'files'; W.destroy(); }
  _escSync = null;
  _returnFocus = null;
  if (_win) { _win.close(); _win = null; }
  else document.getElementById(MODAL_ID)?.remove();
}

registerOpener('workspace', ({ toggle } = {}) => { if (toggle && isWorkspaceOpen()) closeWorkspace(); else openWorkspace(); });

function _wireComposer() {
  const btn = document.getElementById('overflow-workspace-upload-btn');
  if (!btn || btn.dataset.wsWired) return;
  btn.dataset.wsWired = '1';
  btn.addEventListener('click', () => {
    document.getElementById('overflow-menu')?.classList.add('hidden');
    openComposerUpload();
  });
}

if (typeof document !== 'undefined') {
  const start = () => { _wireComposer(); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
  registerContextMenu('.ws-browser .ws-row[data-path]', (row) => _browsers.get(row.closest('.ws-browser'))?.menuFor(row.dataset.path) || []);
  registerContextMenu('.ws-browser .ws-sp-row[data-path]', (row) => _browsers.get(row.closest('.ws-browser'))?.spaceMenu(row.dataset.path) || []);
  registerContextMenu('.ws-browser .ws-items', (box) => _browsers.get(box.closest('.ws-browser'))?.backgroundMenu() || []);
  registerContextMenu('.ws-browser .ws-tree-row[data-folder]', (row) => _browsers.get(row.closest('.ws-browser'))?.treeMenu(row.dataset.folder) || []);
  window.addEventListener('outis:open-workspace', () => openWorkspace());
  window.addEventListener('outis:chat-switched', () => {
    if (!isWorkspaceOpen() || !W) return;
    W.S.chatSameRoot = false;
    if (W.S.rootMode !== 'chat') { W.load(); return; }
    const before = W.S.sid;
    W.syncRoot();
    if (W.S.sid !== before) W.landHome().then(() => W.load()); else W.S.chatSameRoot = !!W.S.sid;
  });
  window.workspaceFiles = { openWorkspace, closeWorkspace, isWorkspaceOpen, offerDrop, openComposerUpload, addChip };
}

export default { openWorkspace, closeWorkspace, isWorkspaceOpen, offerDrop, openComposerUpload, addChip, uploadItems, createFileBrowser, browserHtml };
