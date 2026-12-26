import { raise } from '../ui/window/toolWindowZOrder.js';
import vaultEditor from './editor.js';
import { localDay } from '../ui/widgets/fmtTime.js';
import { requestGraph } from './libraryGraph.js';
import notebookJobs from '../sandbox/notebookJobs.js';
import { openExportDialog, openImportDialog } from './wikiExport.js';
import { bulkSelectAction } from '../data/bulkTidy.js';
import { tidyControl } from '../data/windowTidy.js';
import { startReview } from './review.js';
import { showFormat } from './formats.js';
import { createListKit, readView } from '../ui/widgets/listKit.js';
import { seenAdapter } from '../ui/widgets/listKitNew.js';
import { moveManyToTrash, restoreFromTrash } from '../data/trash.js';
import { confirmWikiFileTrash, trashWikiFiles, FILE_TRASH_SOURCE } from './fileTrash.js';
import { apiJson } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { lazyOpen } from '../ui/boot/lazyOpen.js';
import { icon } from '../ui/widgets/icons.js';
import { loadTreeSort, setTreeSort, treeSort, TREE_SORTS } from './wikiNav.js';
import { runBulk, undoBulk } from '../data/bulkTidy.js';

const NEW_PAGE_FOLDER = 'Inbox';
const HASH_RE = /^#open=library(?:&|$)/;
const WIKI_TAB = 'wiki';
const ITEMS_TAB = 'items';
const FORMATS_TAB = 'formats';
const GRAPH_TAB = 'graph';
export const INTERNAL_FOLDERS = [];
export function setInternalFolders(list) {
  if (!Array.isArray(list) || !list.length) return;
  INTERNAL_FOLDERS.splice(0, INTERNAL_FOLDERS.length, ...list.map(String));
  _host?._syncInternal?.();
}
const SHOW_INTERNAL_KEY = 'outis-wiki-show-internal';

let _openLibrary = null;
let _host = null;
let _wikiKit = null;
const _wikiNew = seenAdapter(WIKI_TAB);
let _pending = null;
let _tag = null;
const _pendingRuns = new Set();

/** Graph tab shares "Internal folders" switch. */
export function isInternalShown() { return _showInternal(); }
export function setInternalShown(on) { _setShowInternal(!!on); }

function _showInternal() {
  return Storage.getBool(SHOW_INTERNAL_KEY);
}
function _setShowInternal(on) {
  Storage.setBool(SHOW_INTERNAL_KEY, on);
}

const ALL_TAGS = 'all';
const STARRED = '__starred';  // Starred chip key (never a tag: tags start with a letter)

/** Import text / md files (or zips) into Inbox/<name>/ (server starts Organise run), or restore an export at its
 * paths. */
async function _importFiles(files, { restore = false } = {}) {
  if (!files || !files.length) return;
  const fd = new FormData();
  for (const f of files) fd.append('files', f, f.name);
  fd.append('tidy', restore ? 'false' : 'true');
  if (restore) fd.append('restore', 'true');
  window.uiModule?.showToast?.(`Importing ${files.length === 1 ? files[0].name : `${files.length} files`}…`);
  try {
    const out = await apiJson('/api/vault/import', { method: 'POST', form: fd, fallback: 'Import failed' });
    const n = (out.pages || []).length;
    const m = (out.media || []).length;
    const skipped = (out.skipped || []).length;
    const renamed = (out.renamed || []).length;
    let msg = restore ? `Restored ${n} page${n === 1 ? '' : 's'}` : `Imported ${n} page${n === 1 ? '' : 's'} into ${out.folder}`;
    if (m) msg += ` and ${m} image${m === 1 ? '' : 's'} or attachment${m === 1 ? '' : 's'}`;
    if (renamed) msg += `; ${renamed} got a number (one was already there)`;
    if (skipped) msg += ` (${skipped} skipped)`;
    if (out.okf) msg += `. OKF bundle: ${out.okf.links || 0} links converted to [[links]]; pages are untrusted until you mark them`;
    const docs = (out.documents || []).length;
    if (docs) msg += `; ${docs} linked PDF${docs === 1 ? '' : 's'} kept as reference document${docs === 1 ? '' : 's'}`;
    msg += out.run ? '. A Tidy of that folder has started; each change is undoable.' : (out.note ? `. ${out.note}` : '.');
    if (out.job) _undoToast(msg, out.job, restore);
    else window.uiModule?.showToast?.(msg);
    _renderTree();
    if (out.run?.run_id) _followTidy(out.run);
  } catch (e) { window.uiModule?.showToast?.(e.message); }
}

/** Import result with Undo of the import job (pages, copies, reference documents). */
function _undoToast(msg, job, restore) {
  const ui = window.uiModule;
  if (!ui?.showToast) return;
  ui.undoToastFor(msg, async () => {
      try {
        const u = await apiJson('/api/vault/undo', { method: 'POST', body: { job }, fallback: 'Undo failed' });
        const n = u.undone || 0;
        ui.showToast(u.conflicts ? `Import undone except ${u.conflicts} changed since (left as they are)`
          : `${restore ? 'Restore' : 'Import'} undone (${n} item${n === 1 ? '' : 's'})`);
        _renderTree();
        document.dispatchEvent(new CustomEvent('reference:changed', { detail: { job, undone: true } }));
      } catch (e) { ui.showError?.(`Could not undo the import: ${e.message || e}`); }
    }, { replay: { kind: 'vault-undo', args: { job } } });
}


/** documents/library.js hands over its openers once at load. */
let _openDocument = null;
export function bindLibrary(openLibrary, { openDocument = null } = {}) {
  _openLibrary = openLibrary;
  _openDocument = openDocument;
}

/** Wiki link to document opens in Library editor. False when Library not showing. */
function openDocument(id, page = 0) {
  if (!id || !_openDocument || !_live()) return false;
  _openDocument(id, { page: Number(page) || 0 });
  return true;
}

function _live() { return !!(_host && _host.isConnected); }

function _pageOpts() {
  return {
    host: _host,
    backLabel: 'Back to the wiki',
    onTag: (tag) => filterTag(tag),
    onClose: () => { _renderTree(); _host?._kit?.newMarks(); },
  };
}

function _renderTree() {
  if (!_live()) return;
  const kit = _host._kit;
  if (!kit) return;
  const want = _tag || ALL_TAGS;
  if (want !== (kit.state.filter || ALL_TAGS)) { _ensureChip(kit, want); kit.setFilter(want); }
  else kit.reload({ keepScroll: true });
}

function _goTo(where) {
  const win = (key) => lazyOpen(() => import('../ui/window/registry.js'), m => m.openWindow(key), 'the window');
  if (where === 'rules') openPage('Profile/Rules.md');
  else if (where === 'manual') openPage('Manual/Manual.md');
  else if (where === 'documents') _openLibrary?.({ tab: 'documents' });
  else if (where === 'formats') _openLibrary?.({ tab: FORMATS_TAB });
  else win(where);
}

function _openReview(preset = {}) {
  return import('../projects/reviewStart.js').then(m => m.openListReview('wiki', preset));
}


async function _startRun(kind, btn) {
  if (btn) btn.disabled = true;
  try {
    const out = await notebookJobs.fileRecentChats();
    if (out?.run_id) {
      window.uiModule?.showToast?.('File chats started.');
      _trackRun(out.run_id);
    }
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function _followTidy(started) {
  const { followRun } = await import('../data/housekeepingRuns.js');
  const redraw = () => { if (!_host?.classList.contains('vault-editing')) _renderTree(); };
  await followRun(started, { onUndone: redraw, onDone: redraw });
}

function _runsBox() {
  return _live() ? _host.querySelector('.lib-nb-runs') : null;
}

function _syncRunsBox() {
  const box = _runsBox();
  if (box) box.hidden = !box.querySelector('.nb-job-card');
}

/** Show run's live card in run panel until done. */
async function _trackRun(runId) {
  const box = _runsBox();
  if (!box || box.querySelector(`.nb-job-card[data-run-id="${CSS.escape(runId)}"]`)) return;
  let run;
  try { run = await notebookJobs.getRun(runId); } catch (_) { return; }
  if (!_live() || box.querySelector(`.nb-job-card[data-run-id="${CSS.escape(runId)}"]`)) return;
  const card = notebookJobs.buildRunCard(run, { popup: true });
  card.classList.add('lib-nb-run-card');
  box.appendChild(card);
  _syncRunsBox();
  const update = (r) => {
    if (!card.isConnected) return;
    if (['queued', 'running'].includes(r.status)) { notebookJobs.updateRunCard(card, r); return; }
    card.remove();
    _syncRunsBox();
    if (!_host?.classList.contains('vault-editing')) _renderTree();
  };
  if (['queued', 'running'].includes(run.status)) notebookJobs.watchRun(runId, update);
  else update(run);
}

/** Running runs show in panel when tab opens. */
async function _showActiveRuns() {
  const runs = await notebookJobs.activeRuns();
  runs.forEach(r => _trackRun(r.id));
}

/** Filter chips: All pages + Starred; the wiki's tags go in the Tags picker (`pick`), as a tree (a parent before its `parent/child` tags; a parent's
 *  count takes in its children) (+ `extra` keys not listed yet). */
function _tagChips(tags, extra = []) {
  const out = [{ key: ALL_TAGS, label: 'All pages' },
    { key: STARRED, label: 'Starred', icon: 'star', title: 'Pages you starred (the star in a page header)' }];
  const seen = new Set([ALL_TAGS, STARRED]);
  const list = (tags || []).filter(t => t?.tag);
  const byName = new Map(list.map(t => [t.tag, t]));
  const kids = new Map();
  const tops = [];
  for (const t of list) {
    const i = t.tag.lastIndexOf('/');
    const parent = i > 0 ? t.tag.slice(0, i) : '';
    if (parent && byName.has(parent)) { if (!kids.has(parent)) kids.set(parent, []); kids.get(parent).push(t); } else tops.push(t);
  }
  const ordered = [];
  const walk = (t) => { ordered.push(t); (kids.get(t.tag) || []).sort((a, b) => a.tag.localeCompare(b.tag)).forEach(walk); };
  tops.forEach(walk);
  for (const t of ordered) {
    if (seen.has(t.tag)) continue;
    seen.add(t.tag);
    const sub = t.tag.includes('/');
    out.push({ key: t.tag, label: `#${t.tag}`, count: t.count, pick: true,
      title: `${t.count} page${t.count === 1 ? '' : 's'}${t.own != null && t.own !== t.count ? ` (${t.own} with #${t.tag} itself)` : ''}${sub ? '' : (kids.has(t.tag) ? '; includes its sub-tags' : '')}. Right-click to rename or merge.` });
  }
  for (const k of extra) if (k && !seen.has(k)) { seen.add(k); out.push({ key: k, label: `#${k}`, pick: true }); }
  return out;
}
let _chipList = [];
function _ensureChip(kit, key) {
  if (!key || key === ALL_TAGS || _chipList.some(c => c.key === key)) return;
  _chipList = [..._chipList, { key, label: `#${key}`, pick: true }];
  kit.setChips(_chipList);
}

const VERB_CLASS = {
  review: 'lib-nb-review', internal: 'lib-nb-internal', file: 'lib-nb-run', export: 'lib-nb-export', rescan: 'lib-nb-rescan',
};

function _wikiActions(host) {
  const at = () => host.querySelector('.lk-primary-more') || host;
  return [
    { key: 'new-page', label: 'New page', icon: 'plus', primary: true, title: `New page in ${NEW_PAGE_FOLDER}/`, run: () => host._tree?.newPage(),
      menu: [
        { key: 'from-template', label: 'From template…', icon: 'layout-template', title: `New page in ${NEW_PAGE_FOLDER}/ from a template in Templates/`,
          run: () => _newFromTemplate(host, at()) },
        { key: 'today', label: "Today's note", icon: 'calendar-days', title: "Today's daily note", run: () => openDaily() },
        { key: 'canvas', label: 'Canvas', icon: 'layout-dashboard', title: 'New canvas: cards, pages and links laid out and connected',
          run: () => import('./canvas.js').then(m => m.newCanvas('', { onOpenPage: (p) => openPage(p) })).then(() => _renderTree()).catch(e => window.uiModule?.showToast?.(e.message)) },
        { key: 'folder', label: 'Folder', icon: 'folder-plus', title: 'New folder', run: () => host._tree?.newFolder('') },
        { key: 'import', label: 'Import…', icon: 'download',
          title: 'Import .md / .txt files or a zip of them (with images) into Inbox/ and tidy them, or restore a wiki Export',
          run: () => openImportDialog((restore) => {
            const input = host.querySelector('.lib-nb-import-input');
            if (!input) return;
            input.dataset.restore = restore ? '1' : '';
            input.click();
          }) },
      ] },
    { key: 'sort', label: 'Sort pages', icon: 'arrow-up-down', title: 'Order of pages in each folder: name, last modified or created',
      run: e => _sortMenu(e?.currentTarget || host) },
    { key: 'internal', label: 'Internal folders', icon: 'folder-eye', title: 'Show internal folders',
      run: () => { _setShowInternal(!_showInternal()); host._syncInternal?.(); _renderTree(); } },
    { key: 'where', label: 'What goes where', icon: 'circle-help', title: 'What each part of the Library is for',
      run: () => { const d = host.querySelector('.lib-wiki-where'); d.hidden = !d.hidden; d.open = !d.hidden; } },
    { key: 'file', label: 'File chats', icon: 'message-square-plus', title: 'File recent chats with unfiled messages into the wiki (a run of "Wiki: File chats")',
      run: e => _startRun('file', e.currentTarget) },
    { key: 'export', label: 'Export', icon: 'upload', title: 'Export the wiki as a zip for Obsidian', run: () => openExportDialog() },
    { key: 'rescan', label: 'Rescan', icon: 'refresh-cw', title: 'Read in changes made outside the app', run: e => host._tree?.rescan(e?.currentTarget) },
  ];
}

/** Tree sort menu (name / modified / created), saved per user. */
async function _sortMenu(anchor) {
  const { openContextMenu } = await import('../ui/widgets/contextMenu.js');
  const r = (anchor && anchor.isConnected ? anchor : document.body).getBoundingClientRect();
  const now = treeSort();
  openContextMenu(TREE_SORTS.map(([key, label]) => ({
    label, checked: key === now,
    action: async () => {
      try { await setTreeSort(key); } catch (e) { window.uiModule?.showToast?.(e.message); }
      _renderTree();
    },
  })), { x: r.left, y: r.bottom + 4 });
}

/** Pick a template (Templates/), name the page, create it filled ({{date}} {{time}} {{title}} {{folder}}). */
async function _newFromTemplate(host, anchor) {
  let items = [];
  try { items = (await apiJson('/api/vault/page-templates', { fallback: 'Could not list the templates' })).items || []; } catch (e) { window.uiModule?.showToast?.(e.message); return; }
  if (!items.length) {
    window.uiModule?.showToast?.('No templates yet: add a page to the Templates folder ({{date}}, {{time}}, {{title}}, {{folder}} are filled in).');
    return;
  }
  const { openContextMenu } = await import('../ui/widgets/contextMenu.js');
  const r = (anchor && anchor.isConnected ? anchor : host).getBoundingClientRect();
  openContextMenu(items.map(t => ({ label: t.title, icon: icon('layout-template', { size: 13 }), action: () => _createFromTemplate(host, t) })),
    { x: r.left, y: r.bottom + 4 });
}

async function _createFromTemplate(host, t) {
  const title = await window.styledPrompt('Page name', { defaultValue: '', title: `New page from ${t.title}` });
  if (!title || !String(title).trim()) return;
  try {
    const page = await apiJson('/api/vault/page', { method: 'POST', fallback: 'Could not make the page',
      body: { folder: NEW_PAGE_FOLDER, title: String(title).trim(), template: t.path } });
    _renderTree();
    await vaultEditor.openVaultPage({ path: page.path }, _pageOpts());
  } catch (e) { window.uiModule?.showToast?.(e.message); }
}

/** Tags picker: rename / merge a tag on every page (frontmatter and inline, sub-tags follow); one bulk run, Undo
 * in the toast. */
async function _retag(from, { merge = false } = {}) {
  const ask = merge ? `Merge #${from} into which tag? Its pages get that tag instead (sub-tags move under it).`
    : `New name for #${from} (sub-tags follow; an existing name merges them)`;
  const to = await window.styledPrompt(ask, { defaultValue: merge ? '' : from, title: merge ? 'Merge tag' : 'Rename tag' });
  const name = String(to || '').trim().replace(/^#/, '');
  if (!name || name === from) return;
  try {
    const out = await runBulk('wiki', 'tag_rename', { tag: from, to_tag: name });
    const n = (out.report?.changed || []).length;
    if (!n) { window.uiModule?.showToast?.(`No page has #${from}`); return; }
    const after = () => { _renderTree(); _host?._kit && _host._tree?.tags().then((tags) => { _chipList = _tagChips(tags, [name]); _host._kit.setChips(_chipList); }); };
    after();
    if (_tag === from) filterTag(name);
    const ui = window.uiModule;
    ui?.undoToastFor?.(`#${from} is now #${name} on ${n} page${n === 1 ? '' : 's'}`, async () => {
      await undoBulk(out.report.run_id);
      after();
    });
  } catch (e) { window.uiModule?.showToast?.(e.message || 'Could not rename the tag'); }
}

/** Tags picker, below the tags while one is picked. */
function _tagActions(tag) {
  if (!tag) return [];
  return [
    { label: `Rename #${tag}…`, icon: 'square-pen', run: () => _retag(tag) },
    { label: `Merge #${tag} into…`, icon: 'merge', run: () => _retag(tag, { merge: true }) },
  ];
}

/** Picked pages and files to Trash (files used on pages: listed first); Undo restores them. */
async function _trashPicked(paths, tree) {
  const items = tree.pageItems(paths).filter(i => i.id && !i.read_only);
  const files = tree.filePaths(paths);
  if (!items.length && !files.length) { window.uiModule?.showToast?.('Those pages cannot be moved to Trash.'); return false; }
  if (files.length && !(await confirmWikiFileTrash(files))) return false;
  const fileOut = files.length ? await trashWikiFiles(files, { confirm: false }) : null;
  const { moved, failed } = items.length ? await moveManyToTrash('pages', items.map(i => i.id)) : { moved: [], failed: [] };
  if (failed.length) window.uiModule?.showToast?.(`${failed.length} page${failed.length === 1 ? '' : 's'} not moved: ${failed[0].error}`);
  const nFiles = fileOut?.moved.length || 0;
  if (!moved.length && !nFiles) return false;
  const parts = [moved.length ? `${moved.length} page${moved.length === 1 ? '' : 's'}` : '',
    nFiles ? `${nFiles} file${nFiles === 1 ? '' : 's'}` : ''].filter(Boolean);
  const tokens = fileOut?.tokens || [];
  return {
    message: `Moved ${parts.join(' and ')} to Trash`,
    undo: async () => {
      for (const id of moved) { try { await restoreFromTrash('pages', id); } catch (_) { /* gone */ } }
      for (const t of tokens) { try { await restoreFromTrash(FILE_TRASH_SOURCE, t); } catch (_) { /* gone */ } }
    },
  };
}

function _buildWiki(panel) {
  if (_wikiKit && !_wikiKit.root?.isConnected) { try { _wikiKit.destroy(); } catch (_) { /* gone */ } }
  const host = document.createElement('div');
  host.className = 'lib-notebook';
  host.innerHTML = '<div class="lib-nb-kit"></div>';
  panel.appendChild(host);
  const kitHost = host.querySelector('.lib-nb-kit');
  let kit = null;
  const tree = vaultEditor.renderTree(kitHost, {
    reload: () => kit?.reload({ keepScroll: true }),
    markRead: ids => kit?.markRead(ids),
    onChange: () => kit?.newMarks(),
    isSelecting: () => !!kit?.select?.isActive(),
    selectWith: path => kit?.select?.enterWith(path),
    onPageTag: (tag) => filterTag(tag),
    editorHost: host,
    newFolder: NEW_PAGE_FOLDER,
    backLabel: 'Back to the wiki',
    hiddenFolders: () => (_showInternal() ? [] : INTERNAL_FOLDERS),
    onRules: (rules) => setInternalFolders(rules?.internal),
    sort: () => treeSort(),
  });
  loadTreeSort().then((k) => { if (k !== 'name' && _live()) _renderTree(); });
  host._tree = tree;
  const remembered = readView(WIKI_TAB).filter;
  _chipList = _tagChips([], [remembered, _tag]);
  const tagOn = () => !!(kit?.state.filter && kit.state.filter !== ALL_TAGS);
  const pagesOnly = ids => ids.filter(id => /\.md$/i.test(id));
  kit = createListKit(kitHost, {
    key: WIKI_TAB,
    noun: ['page', 'pages'],
    title: 'Wiki',
    icon: 'wiki',
    layout: 'stack',
    rows: 'tree',
    id: p => p.path,
    load: ({ q, filter }) => tree.load({ q, tag: filter && filter !== ALL_TAGS && filter !== STARRED ? filter : '', starred: filter === STARRED }),
    search: { placeholder: 'Search the wiki… (tag: path: "phrase" -word)', label: 'Search the wiki', server: true },
    chips: _chipList,
    chipsLabel: 'Pages',
    pick: { label: 'Any tag', title: 'Tags', icon: 'tag', search: 'Find a tag', foot: _tagActions },
    filter: _tag || ALL_TAGS,
    actions: _wikiActions(host),
    moreLabel: 'More wiki actions',
    review: { title: 'Review: walk the pages one by one with a lead, or a restructure proposal; coverage and what is due',
      run: () => _openReview(tagOn() ? { kind: 'tag', value: kit.state.filter } : {}) },
    tidy: () => tidyControl('wiki', { onDone: () => { if (!host.classList.contains('vault-editing')) _renderTree(); } }),
    select: {
      actions: [
        { key: 'read', label: 'Mark as read', icon: 'check', title: 'Take the New / Changed mark off the picked pages', run: ids => kit.markRead(ids) },
        bulkSelectAction('wiki', 'bulk_tag', { key: 'tag', label: 'Tag…', icon: 'tag', title: 'Add or remove tags on the picked pages: preview first, undoable',
          ids: pagesOnly, onDone: () => _renderTree() }),
        bulkSelectAction('wiki', 'bulk_move', { key: 'move', label: 'Move…', icon: 'folder-input', title: 'Move the picked pages into a folder (links follow): preview first, undoable',
          ids: pagesOnly, onDone: () => _renderTree() }),
        bulkSelectAction('wiki', 'bulk_harvest', { key: 'harvest', label: 'Harvest entities…', icon: 'users', title: 'People and organisations the picked pages name become entities: preview first, undoable',
          ids: pagesOnly, onDone: () => _renderTree() }),
        { key: 'review', label: 'Review picked', icon: 'circle-check', title: 'Start a review of the picked pages',
          run: async (ids) => { await startReview({ kind: 'paths', value: pagesOnly(ids) }); } },
        { key: 'project', label: 'Pull into project…', icon: 'briefcase', title: 'Move the picked items into a project\'s folder, or link them under its Related; undoable',
          run: async (ids) => { const m = await import('../projects/spot.js'); await m.pullIntoProject(ids, { onDone: () => _renderTree() }); } },
        { key: 'trash', label: 'Move to Trash', icon: 'trash-2', danger: true, title: 'Move the picked pages and files to the Trash (restorable)', run: ids => _trashPicked(ids, tree) },
      ],
    },
    tree: (el, pages, ctx) => tree.draw(el, pages, ctx, { flat: !!(kit?.state.q || tagOn() || kit?.state.onlyNew) }),
    onRowClick: () => true,
    onLoad: (k) => { _tag = k.state.filter && k.state.filter !== ALL_TAGS && k.state.filter !== STARRED ? k.state.filter : null; },
    empty: st => (st.filter === STARRED
      ? { icon: 'star', text: 'No starred pages yet: open a page and press its Star.', action: { label: 'All pages', run: (_e, k) => k.setFilter(ALL_TAGS) } }
      : st.filter && st.filter !== ALL_TAGS
      ? { icon: 'search', text: 'No pages with this tag.', action: { label: 'All pages', run: (_e, k) => k.setFilter(ALL_TAGS) } }
      : { icon: 'wiki', text: 'No wiki pages yet.', action: { label: 'New page', run: () => tree.newPage() } }),
    errorText: "Couldn't load the wiki.",
    newness: _wikiNew,
    classes: { bar: 'lib-nb-bar', list: 'lib-nb-tree vault-tree-host' },
    listLabel: 'Wiki pages',
  });
  host._kit = kit;
  _wikiKit = kit;
  kit.list.setAttribute('role', 'presentation');
  const input = kit.bar.querySelector('.lk-search input');
  input?.classList.add('vault-tree-search');
  if (input) input.title = 'Search the wiki. Operators: tag:home (with its sub-tags), -tag:old, path:Work or folder:Work, type:howto, "exact phrase", -word';
  input?.addEventListener('input', () => tree.setSearching(true));
  for (const b of kit.bar.querySelectorAll('[data-action]')) {
    const c = VERB_CLASS[b.dataset.action];
    if (c) b.classList.add(c);
    if (c === 'lib-nb-run') b.dataset.run = b.dataset.action;
  }
  kit.slot.innerHTML = `
    <details class="lib-wiki-where" hidden>
      <summary>What goes where</summary>
      <dl>
        <dt>Wiki pages</dt><dd>Things, places, topics and how-tos, in area folders (Home, Money, ...). Each area's map of contents lists its pages with a one-line outline.</dd>
        <dt>Inbox</dt><dd>New pages with no area yet. Each night they are filed into an area folder; untrusted ones wait for Trust. Restructure has a project lead propose a new layout from what is there.</dd>
        <dt>Memory</dt><dd>Single lines the agent notes in chats. Each night they fold onto the page they belong to; the page's details list what it took in. <a href="#" role="button" class="lib-wiki-go" data-go="memory">Open Memory</a></dd>
        <dt>People and organisations</dt><dd>Entities, one page each (hidden Entities folder). <a href="#" role="button" class="lib-wiki-go" data-go="entities">Open Entities</a></dd>
        <dt>Projects</dt><dd>Each project has its own wiki folder &lt;Category&gt;/&lt;name&gt;/: its page (goals, rules), its Log and the pages about it. Pull existing pages in from a page's More menu or the tree. <a href="#" role="button" class="lib-wiki-go" data-go="projects">Open Projects</a></dd>
        <dt>Formats</dt><dd>Writing guides: how a kind of document is written (weekly report, log, repo conventions…), given to Outis before it writes one; a project can tailor one. <a href="#" role="button" class="lib-wiki-go" data-go="formats">Open Formats</a></dd>
        <dt>Rules</dt><dd>Standing rules sent with every chat. <a href="#" role="button" class="lib-wiki-go" data-go="rules">Open Rules page</a></dd>
        <dt>Documents</dt><dd>Finished work for you to keep or send. <a href="#" role="button" class="lib-wiki-go" data-go="documents">Open Documents</a></dd>
        <dt>How Outis works</dt><dd>The Manual, read-only. <a href="#" role="button" class="lib-wiki-go" data-go="manual">Open Manual</a></dd>
      </dl>
    </details>
    <input type="file" class="lib-nb-import-input" multiple accept=".md,.markdown,.txt,.zip,image/*" hidden>
    <div class="lib-nb-runs" hidden></div>`;
  host.querySelector('.lib-wiki-where').addEventListener('click', (e) => {
    const go = e.target.closest('.lib-wiki-go')?.dataset.go;
    if (go) { e.preventDefault(); _goTo(go); }
  });
  const internalBtn = kit.bar.querySelector('.lib-nb-internal');
  host._syncInternal = () => {
    if (!internalBtn) return;
    const on = _showInternal();
    internalBtn.classList.toggle('active', on);
    internalBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
    internalBtn.title = on ? 'Hide internal folders'
      : `Show internal folders${INTERNAL_FOLDERS.length ? ` (${INTERNAL_FOLDERS.join(', ')})` : ''}`;
  };
  host._syncInternal();
  const input2 = host.querySelector('.lib-nb-import-input');
  input2.addEventListener('change', async () => {
    const restore = input2.dataset.restore === '1';
    input2.dataset.restore = '';
    await _importFiles([...input2.files], { restore });
    input2.value = '';
  });
  tree.tags().then((tags) => {
    if (!host.isConnected) return;
    _chipList = _tagChips(tags, [kit.state.filter]);
    kit.setChips(_chipList);
  }).catch(() => {});
  return host;
}

const WAIT_EDITOR_FRAMES = 30;
window.addEventListener('outis:vault-page-open', (e) => {
  const kit = _wikiKit;
  const path = e?.detail?.path;
  if (!kit || !path || kit.marks()[path] !== 'updated') return;
  const html = kit.root?.isConnected ? _wikiNew.diffHtml(path) : '';
  if (!html) return;
  let n = 0;
  const place = () => {
    const ed = _host?.querySelector('.vault-editor:last-of-type');
    const head = ed?.querySelector(':scope > .vault-ed-head');
    if (!head) { if (++n < WAIT_EDITOR_FRAMES) requestAnimationFrame(place); return; }
    if (ed.querySelector(':scope > .wiki-page-changed')) return;
    head.insertAdjacentHTML('afterend', `<div class="wiki-page-changed">${html}</div>`);
  };
  requestAnimationFrame(place);
});

/** Wiki tab shown: build body once per window, then run waiting request. */
export function mountWiki(panel) {
  if (!panel) return;
  let host = panel.querySelector('.lib-notebook');
  const fresh = !host;
  if (!host) host = _buildWiki(panel);
  _host = host;
  host._kit?.layoutBar();
  host._syncInternal?.();
  _showActiveRuns();
  [..._pendingRuns].forEach((id) => { _pendingRuns.delete(id); _trackRun(id); });
  const req = _pending;
  _pending = null;
  if (req) { _run(req); return; }
  if (!fresh && !host.classList.contains('vault-editing')) _renderTree();
}

/** Library closing: open page saves first. */
export function unmountWiki() {
  const cur = vaultEditor.currentEditor();
  if (cur && _host && cur.el && _host.contains(cur.el)) {
    try { cur.close({ quiet: true }); } catch (_) { /* closing anyway */ }
  }
  _host = null;
}

async function _run(req) {
  if (req.review) { _renderTree(); await _openReview(); return; }
  if (req.tag !== undefined) _tag = req.tag || null;
  if (!req.page && !req.id && !req.daily) {
    const cur = vaultEditor.currentEditor();
    if (cur && cur.el && _host.contains(cur.el)) await cur.close({ quiet: true });
  }
  _renderTree();
  if (req.page || req.id) {
    const ctl = await vaultEditor.openVaultPage(req.page ? { path: req.page } : { id: req.id },
      { ..._pageOpts(), edit: !!req.edit, rewriteDraft: req.rewriteDraft || null });
    if (req.history && ctl?.showTab) ctl.showTab('history');
    else if (req.history && ctl?.el) {
      const btn = ctl.el.querySelector('.vault-ed-history-toggle');
      if (btn && !btn.hidden && btn.getAttribute('aria-pressed') !== 'true') btn.click();
    }
  } else if (req.daily) {
    await _openDailyHere(req.day);
  }
}

function _request(req) {
  if (_live()) {
    _pending = req;
    if (_openLibrary) _openLibrary({ tab: WIKI_TAB });
    raise(_host.closest('.modal'));
    if (_pending && _live()) { const r = _pending; _pending = null; _run(r); }
    return;
  }
  _pending = req;
  if (_openLibrary) _openLibrary({ tab: WIKI_TAB });
  else if (window.documentModule?.openLibrary) window.documentModule.openLibrary({ tab: WIKI_TAB });
}

async function _openDailyHere(day) {
  try {
    const page = await apiJson('/api/vault/daily', { method: 'POST', body: { day: day || localDay() }, fallback: 'Daily note failed' });
    await vaultEditor.openVaultPage({ path: page.path }, _pageOpts());
    return page;
  } catch (err) {
    window.uiModule?.showToast?.(err.message || 'Could not open the daily note');
    return null;
  }
}

/** Open wiki page (vault path or id) in Library. */
export function openPage(path, id, opts = {}) {
  if (!path && !id) { openWiki(); return; }
  _request({ page: path || null, id: id || null, history: !!opts.history, edit: !!opts.edit,
    rewriteDraft: opts.rewriteDraft || null });
}

/** Show wiki pages with this tag. */
export function filterTag(tag) { _request({ tag: tag ? String(tag) : null }); }

/** Today's (or `day`'s) daily note, from template when missing. */
export function openDaily(day) { _request({ daily: true, day }); }

/** Link graph in own tab; opts.focus centres on page, opts.tag filters. */
export function openGraph(opts = {}) {
  requestGraph({ tag: opts.tag !== undefined ? opts.tag : (_tag || ''), focus: opts.focus || '' });
  if (_openLibrary) _openLibrary({ tab: GRAPH_TAB });
  else if (window.documentModule?.openLibrary) window.documentModule.openLibrary({ tab: GRAPH_TAB });
}

/** Formats tab, on one guide (`formats`) and / or a project's versions (`project`). */
function openFormats(params) {
  const name = params.get('formats') || '';
  const project = params.get('project') || '';
  if (project || (name && name !== '1')) showFormat({ name: name === '1' ? '' : name, project });
  _openLibrary?.({ tab: FORMATS_TAB });
}

/** Wiki tab itself. */
export function openWiki() { _request({}); }

/** Show run's live card in run panel (now or next mount). */
export function trackRun(runId) {
  if (!runId) return;
  if (_live()) _trackRun(runId); else _pendingRuns.add(runId);
}

/**
 * Deep link: /#open=library&tab=wiki&page=<path> (&history=1, &edit=1, &tag=, &daily=1, &graph=1, &review=1);
 * tab=items; tab=formats (&formats=<name>, &project=<id>); &items=1, &questions=1, &formats= on the wiki tab too;
 * /#open=library&tab=graph (&focus=, &tag=); tab=documents; tab=research -> Research.
 */
export function openFromHash(hash = window.location.hash || '') {
  if (!HASH_RE.test(hash)) return false;
  const params = new URLSearchParams(hash.replace(/^#/, ''));
  const tab = params.get('tab') || WIKI_TAB;
  if (hash === window.location.hash) {
    try { history.replaceState(null, '', window.location.pathname + window.location.search); } catch (_) { /* keep hash */ }
  }
  if (tab === GRAPH_TAB) {
    openGraph({ focus: params.get('focus') || params.get('page') || '', tag: params.get('tag') || '' });
    return true;
  }
  if (tab === FORMATS_TAB) { openFormats(params); return true; }
  if (tab !== WIKI_TAB) {
    if (_openLibrary) _openLibrary({ tab });
    return true;
  }
  const page = params.get('page');
  if (page) openPage(page, null, { history: params.get('history') === '1', edit: params.get('edit') === '1' });
  else if (params.get('tag')) filterTag(params.get('tag'));
  else if (params.get('daily')) openDaily();
  else if (params.get('graph')) openGraph();
  else if (params.get('review')) _request({ review: true });
  else if (params.get('items') || params.get('questions')) _openLibrary?.({ tab: ITEMS_TAB });
  else if (params.get('formats')) openFormats(params);
  else openWiki();
  return true;
}

let _hashWired = false;
/** Called once Library ready (documentLibrary.initLibrary). */
export function initWikiLinks() {
  if (_hashWired) return;
  _hashWired = true;
  openFromHash();
  window.addEventListener('hashchange', () => openFromHash());
}

const libraryModule = { openPage, filterTag, openDaily, openGraph, openWiki, openFromHash, trackRun, openDocument };
if (typeof window !== 'undefined') window.libraryModule = libraryModule;
export default libraryModule;
