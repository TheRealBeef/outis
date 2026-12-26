import { mdToHtml, renderMermaid } from '../ui/widgets/markdown.js';
import { contextAround } from '../ui/widgets/mdBlock.js';
import { addZoom, drawRich, extractCallouts, fillCallouts, foldArrows, livePreview, liveTheme, loadCM, polishRendered } from '../ui/widgets/livePreview.js';
import { navPush, navStep, navState, navRename, noteRecent, starredIds, isStarred, setStarred, sortTreePages, setPageCommands } from './wikiNav.js';
import { linkOver, MARKS, mountSelectionBubble, pageCommandList, runMark, slashSource, tableKeys } from './editorCommands.js';
import { BRAND_NAME } from '../ui/theme/branding.js';
import vaultGraph from './graph.js';
import { localLinksHtml, setLocalLinks } from '../ui/widgets/graphView.js';
import { renderLoading, renderError, emptyHtml, errorHtml, errorText, loadingHtml } from '../ui/widgets/panelStates.js';
import { buildPropertyCard, datetimeParts, hiddenFmKey, isEntityFm, PROP_TYPES, propFromInput, propType, skillPage, specialPage, visibleFmText } from './propertyCard.js';
import { HISTORY_ICON } from './history.js';
import { mountPageTabs } from './pageTabs.js';
import { registerContextMenu, registerTextMenuExtras, openContextMenu } from '../ui/widgets/contextMenu.js';
import { MORE_ICON } from '../ui/widgets/libraryChrome.js';
import { dropZone } from '../ui/widgets/dropZone.js';
import { undoToast } from '../data/trash.js';
import { loadAbsorbed, deleteAbsorbed, forgetAbsorbed, confirmPageDelete } from './absorbed.js';
import { pickGalleryImage, WIKI_IMAGE_ICON } from './wikiGallery.js';
import { ACCEPT_FILES, fileGroup, fileIcon, isInlineFile, mountFileCard, openFilePreview } from './filePreview.js';
import { openWithViewer } from './fileOpeners.js';
import { openRehome, REHOME_ICON } from './rehome.js';
import { trashWikiFiles } from './fileTrash.js';
const TIDY_ICON = icon('wand', { size: 13 });
const PULL_ICON = icon('briefcase', { size: 13 });
import { openAgentEdit } from './blockEdit.js';
import { drawQueryBlock, forgetQueries } from './queryBlock.js';
import { UNCONFIRMED_RE, markUnconfirmedHtml } from './unconfirmed.js';
import { openLinkPicker, countMarker } from './wikiLinks.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { harvestWikiPages, PEOPLE_ICON } from '../data/bulkTidy.js';
import { startReview, pageSlice, REVIEW_ICON } from './review.js';
import { pickWikiFolder, treeFolders } from './folderPicker.js';
import { attachTreeDrag } from './treeDrag.js';
import { subscribe as liveSubscribe, touches as liveTouches, debounce as liveDebounce, watch as liveWatch } from '../ui/live.js';
import { patchRows, forgetRows } from '../ui/widgets/rowPatch.js';
import { CLOSE_ICON } from '../ui/widgets/closeIcon.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { safeUrl, WEB } from '../ui/widgets/safeUrl.js';
import { clamp, placeNear, clampLeft, clampTop } from '../ui/widgets/placement.js';
import { lazyOpen } from '../ui/boot/lazyOpen.js';
import { isPhone } from '../ui/boot/viewport.js';
const TREE_PING_MS = 80;
const _wikiHosts = new Set();

const API = '/api/vault';
const SAVE_DELAY_MS = 800;
const LIVE_TYPED_MS = 4000;

let _names = null;
let _namesAt = 0;
let _tags = null;
let _current = null;
let _openSeq = 0;
let _split = null;
let _splitSeq = 0;

const ICON = {
  back: icon('chevron-left'),
  side: icon('panel-right', { size: 15 }),
  folder: icon('folder', { size: 13 }),
  page: icon('file', { size: 13 }),
  download: icon('download', { size: 14 }),
  plus: icon('plus', { size: 13 }),
  rename: icon('square-pen', { size: 12 }),
  move: icon('folder-input', { size: 12 }),
  trash: icon('trash-2', { size: 13 }),
  link: icon('link', { size: 13 }),
  read: icon('book-open', { size: 15 }),
  outline: icon('align-right', { size: 15 }),
  chevron: icon('chevron-right', { size: 10 }),
  image: icon('images', { size: 13 }),
  video: icon('video', { size: 13 }),
  map: icon('map', { size: 13 }),
  histBack: icon('arrow-left', { size: 14 }),
  histFwd: icon('arrow-right', { size: 14 }),
  star: icon('star', { size: 15 }),
  starOn: icon('star', { size: 15, fill: true }),
  source: icon('code', { size: 15 }),
  template: icon('layout-template', { size: 13 }),
  split: icon('panel-right', { size: 13 }),
  mindmap: icon('network', { size: 14 }),
  draw: icon('pen-tool', { size: 14 }),
  close: icon('x', { size: 14 }),
};
const _IMAGE_FILE_RE = /\.(png|jpe?g|gif|webp|svg|bmp|avif)$/i;
const _VIDEO_FILE_RE = /\.(mp4|m4v|mov|webm|mkv)$/i;
const _isTreeFile = i => i?.type === 'file' && !/\.visual\.json$/i.test(String(i.path));
const _extOf = p => { const m = /\.[^./]+$/.exec(String(p).split('/').pop()); return m ? m[0] : ''; };
const _stemOf = (p) => { const n = String(p).split('/').pop(); const e = /\.md$/i.test(n) ? '.md' : _extOf(n); return e ? n.slice(0, -e.length) : n; };

function _ui() { return window.uiModule || {}; }
function _error(msg) { try { (_ui().showError || _ui().showToast)?.(msg); } catch (_) { /* no toast */ } }

async function _api(path, { method, body } = {}) {
  try {
    return { status: 200, data: await apiJson(API + path, { method, body: body || undefined }) };
  } catch (e) {
    if (e.status === 409) return { status: 409, data: e.data };
    throw e;
  }
}

const TRASH_TOAST_MS = 6000;
const TRASH_TOAST_FOLDER_MS = 12000;
function _trashedToast(title, id, emptied, after) {
  const name = String(emptied || '').split('/').pop();
  const removeFolder = async () => {
    try {
      const out = (await _api('/folder/delete', { method: 'POST', body: { path: emptied } })).data;
      await after?.(emptied);
      undoToast(`Folder "${name}" moved to Trash`, 'folders', out.id, { onRestored: () => after?.() });
    } catch (err) { _error(err.message); }
  };
  undoToast(`"${title || 'Page'}" moved to Trash${emptied ? `; "${name}" is now empty` : ''}`, 'pages', id, {
    onRestored: () => after?.(),
    duration: emptied ? TRASH_TOAST_FOLDER_MS : TRASH_TOAST_MS,
    extraActions: emptied ? [{ label: 'Remove folder', onAction: removeFolder }] : [],
  });
}

function _openAncestors(path) {
  let acc = '';
  for (const part of String(path || '').split('/').filter(Boolean)) {
    acc = acc ? `${acc}/${part}` : part;
    _openFolders.add(acc);
  }
}
function _revealRow(list, sel) {
  const row = list?.querySelector(sel);
  if (!row) return;
  row.scrollIntoView({ block: 'nearest' });
  row.classList.remove('vault-tree-flash');
  void row.offsetWidth;
  row.classList.add('vault-tree-flash');
  row.addEventListener('animationend', () => row.classList.remove('vault-tree-flash'), { once: true });
}
/** "; links fixed in 3 pages" from a move's ``relink``. */
function _linksNote(relink) {
  const n = Array.isArray(relink?.pages) ? relink.pages.length : (Number.isFinite(relink) ? relink : 0);
  return n ? `; links fixed in ${n} page${n === 1 ? '' : 's'}` : '';
}

async function _loadNames(force = false) {
  if (!force && _names && Date.now() - _namesAt < 15000) return _names;
  try {
    _names = (await _api('/names')).data || { pages: [], entities: [], docs: [] };
  } catch (_) {
    _names = _names || { pages: [], entities: [], docs: [] };
  }
  _namesAt = Date.now();
  return _names;
}

async function _loadTags(force = false) {
  if (!force && _tags) return _tags;
  try { _tags = ((await _api('/tags')).data || {}).items || []; } catch (_) { _tags = _tags || []; }
  return _tags;
}

/** Client-side Obsidian resolution: page, doc, entity or unresolved. */
const _TOOL_KINDS = new Set(['entity', 'memory', 'manual']);
const _toolRank = (p) => (_TOOL_KINDS.has(p.kind) ? 1 : 0);
let _fromPath = '';
const _pathTitle = (path) => String(path || '').split('/').pop().replace(/\.md$/i, '');
const _folderOf = (path) => { const p = String(path || ''); const i = p.lastIndexOf('/'); return i < 0 ? '' : p.slice(0, i).toLowerCase(); };

function _resolve(target, from = _fromPath) {
  const home = from ? _folderOf(from) : null;
  const homeRank = (p) => (home !== null && _folderOf(p.path) !== home ? 1 : 0);
  // A name with a file extension is a file (PDF, image, ...), never a page to create
  if (/\.[a-z0-9]{1,5}$/i.test(String(target || '').trim()) && !/\.md$/i.test(String(target || '').trim())
      && !/^doc:/i.test(String(target || '').trim())) return { kind: 'file' };
  const t = String(target || '').trim().replace(/\.md$/i, '');
  if (!t || !_names) return { kind: 'unresolved' };
  const low = t.toLowerCase();
  if (low.startsWith('doc:')) {
    const want = low.slice(4).trim();
    const d = _names.docs.find(x => x.title.toLowerCase() === want);
    return d ? { kind: 'doc', id: d.id } : { kind: 'unresolved' };
  }
  let hits;
  const exactCase = (p) => (p.path.replace(/\.md$/i, '') === t.replace(/^\//, '') ? 0 : 1);
  if (t.includes('/')) {
    hits = _names.pages.filter(p => { const np = p.path.replace(/\.md$/i, '').toLowerCase(); return np === low || np.endsWith('/' + low); });
    const want = low.replace(/^\//, '');
    const exact = _names.pages.filter(p => p.path.replace(/\.md$/i, '').toLowerCase() === want);
    if (exact.length || low.startsWith('/')) hits = exact;
  } else {
    const order = (list) => list.sort((a, b) => (homeRank(a) - homeRank(b)) || (_toolRank(a) - _toolRank(b)) || (a.path.split('/').length - b.path.split('/').length) || (a.path.length - b.path.length) || (a.path < b.path ? -1 : 1));
    const stems = order(_names.pages.filter(p => p.title.toLowerCase() === low))
      .sort((a, b) => (a.title === t ? 0 : 1) - (b.title === t ? 0 : 1));
    const ids = new Set(stems.map(p => p.id));
    hits = stems.concat(order(_names.pages.filter(p => !ids.has(p.id) && (p.aliases || []).some(a => a.toLowerCase() === low))));
  }
  if (hits.length) {
    if (t.includes('/')) hits.sort((a, b) => (exactCase(a) - exactCase(b)) || (homeRank(a) - homeRank(b)) || (_toolRank(a) - _toolRank(b)) || (a.path.split('/').length - b.path.split('/').length) || (a.path.length - b.path.length));
    const res = { kind: 'page', id: hits[0].id, path: hits[0].path };
    if (hits.length > 1) {
      res.matches = hits.map(p => ({ id: p.id, path: p.path, kind: p.kind || 'wiki page', title: p.title }));
    }
    return res;
  }
  const e = _names.entities.find(x => x.name.toLowerCase() === low || (x.aliases || []).some(a => a.toLowerCase() === low));
  return e ? { kind: 'entity', id: e.id } : { kind: 'unresolved' };
}

/** Does `text` have heading `h`? */
function _hasHeading(text, h) {
  if (String(h || '').trim().startsWith('^')) return _blockAt(text, String(h).trim().slice(1));
  const re = new RegExp(`^#{1,6}\\s+${String(h || '').trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*$`, 'mi');
  return re.exec(String(text || ''));
}

/** Bare [[#Heading]] = open page's heading. */
function _resolveLink(link) {
  if (!link.target && link.heading) return { kind: 'page', path: _fromPath, here: true };
  return _resolve(link.target);
}

const _pillLabel = (link) => link.alias || (link.target ? link.target + (link.heading ? ' › ' + link.heading : '') : link.heading);

function _parseWiki(raw) {
  const [left0, alias] = raw.split('|');
  // Escaped pipe in table cell.
  const left = left0.replace(/\\$/, '');
  const [target, heading] = left.split('#');
  return { target: (target || '').trim(), heading: (heading || '').trim(), alias: (alias || '').trim() };
}


const _embedCache = new Map();
const PDF_EMBED_PX = 480;
const PDF_EMBED_MIN_PX = 160;
const PDF_EMBED_MAX_PX = 900;

/** Name / embed / preview / tag caches dropped (page opened, change ping). */
function _forgetCaches() {
  _namesAt = 0;
  _tags = null;
  _embedCache.clear();
  _previewPages.clear();
}

function _fetchEmbed(raw) {
  const key = _folderOf(_fromPath) + '\n' + raw;
  if (!_embedCache.has(key)) {
    _embedCache.set(key, _api('/embed?' + new URLSearchParams({ raw, source: _fromPath }))
      .then(r => r.data || { kind: 'unresolved' })
      .catch(() => ({ kind: 'unresolved' })));
  }
  return _embedCache.get(key);
}

function _pillHtml(raw) {
  const link = _parseWiki(raw);
  const res = _resolveLink(link);
  const label = _pillLabel(link);
  const n = res.matches?.length || 0;
  return `<span class="cm-vpill cm-vpill-${res.kind}${n ? ' cm-vpill-ambiguous' : ''}" data-target="${_esc(link.target)}" data-heading="${_esc(link.heading)}"${n ? ` title="${_esc(res.matches.map(m => `${m.path} (${m.kind})`).join('\n'))}"` : ''}>${_esc(label)}${n ? `<span class="wikilink-count" aria-hidden="true" data-count="${n}"></span>` : ''}</span>`;
}

/** Fill `box` with one embed, recursively. */
function _fillEmbed(box, data) {
  box.innerHTML = '';
  box.dataset.kind = data.kind;
  if (data.kind === 'image') {
    const img = document.createElement('img');
    img.src = data.url;
    img.alt = data.target || '';
    img.loading = 'lazy';
    if (data.width) img.style.width = Math.min(Number(data.width), 2000) + 'px';
    box.appendChild(img);
    addZoom(box);
    if (/\.svg$/i.test(data.path || '')) {
      import('./drawPad.js').then(m => m.markDrawing(box, data.url, (svg) => box.closest('.vault-editor')?._vaultEditDrawing?.(data.path, svg, img))).catch(() => {});
    }
    return;
  }
  if (data.kind === 'video') {
    const vid = document.createElement('video');
    vid.src = data.url;
    vid.controls = true;
    vid.preload = 'metadata';
    vid.setAttribute('aria-label', data.target || 'Video');
    if (data.width) vid.style.width = Math.min(Number(data.width), 2000) + 'px';
    box.appendChild(vid);
    return;
  }
  if (data.kind === 'audio' && data.url) {
    const au = document.createElement('audio');
    au.src = data.url;
    au.controls = true;
    au.preload = 'metadata';
    au.setAttribute('aria-label', data.target || 'Audio');
    box.appendChild(au);
    return;
  }
  if (data.kind === 'pdf' && data.url) {
    const frame = document.createElement('iframe');
    frame.className = 'cm-vembed-pdf';
    frame.src = data.url + (data.page ? `#page=${Number(data.page)}` : '');
    frame.title = data.target || 'PDF';
    frame.loading = 'lazy';
    frame.style.height = clamp(Number(data.height) || PDF_EMBED_PX, PDF_EMBED_MIN_PX, PDF_EMBED_MAX_PX) + 'px';
    const head = document.createElement('div');
    head.className = 'cm-vembed-head';
    head.innerHTML = `${_pillHtml(data.target)}${data.page ? ` <span class="cm-vembed-note">page ${Number(data.page)}</span>` : ''}
      <a class="cm-vembed-open" href="${_esc(data.url)}${data.page ? `#page=${Number(data.page)}` : ''}" target="_blank" rel="noopener">Open</a>`;
    box.append(head, frame);
    return;
  }
  if (data.kind === 'file' && data.url) {
    return mountFileCard(box, data.path, { onOpenPage: (p) => _current?.openNode({ path: p }) });
  }
  if (data.kind !== 'page') {
    const why = { cycle: 'embeds itself (not shown again)', depth: 'embedded too deep (open it to read)',
      unresolved: 'nothing to embed', file: "can't be shown here", missing_file: 'file not in the wiki' }[data.kind]
      || 'nothing to embed';
    box.innerHTML = `<span class="cm-vembed-note">${_pillHtml(data.raw || data.target || '')} ${_esc(why)}</span>`;
    return;
  }
  const head = document.createElement('div');
  head.className = 'cm-vembed-head';
  head.innerHTML = _pillHtml(data.target + (data.heading ? '#' + data.heading : ''));
  box.appendChild(head);
  const nested = [];
  const pills = [];
  const co = extractCallouts(String(data.body || ''));
  let src = co.text
    .replace(/!\[\[([^[\]\n]+?)\]\]/g, (_m, raw) => { nested.push(raw); return `VEMBEDSLOT${nested.length - 1}X`; })
    .replace(/\[\[([^[\]\n]+?)\]\]/g, (_m, raw) => { pills.push(raw); return `VLINKSLOT${pills.length - 1}X`; });
  const bodyEl = document.createElement('div');
  bodyEl.className = 'cm-vembed-body';
  let html = '';
  try { html = mdToHtml(src); } catch (_) { html = _esc(src); }
  html = html.replace(/VLINKSLOT(\d+)X/g, (_m, i) => _pillHtml(pills[Number(i)] || ''))
    .replace(/VEMBEDSLOT(\d+)X/g, (_m, i) => `<span class="cm-vembed cm-vembed-nested" data-slot="${i}"></span>`);
  html = markUnconfirmedHtml(html);
  bodyEl.innerHTML = html;
  polishRendered(bodyEl);
  fillCallouts(bodyEl, co.callouts, WIKI_DRAW);
  for (const slot of bodyEl.querySelectorAll('[data-slot]')) {
    const raw = nested[Number(slot.dataset.slot)];
    _fillEmbed(slot, (data.embeds && data.embeds[raw]) || { kind: 'unresolved', raw });
  }
  box.appendChild(bodyEl);
  renderMermaid(bodyEl);
  if (data.truncated) box.insertAdjacentHTML('beforeend', '<div class="cm-vembed-note">(shortened)</div>');
}

// ── drawn blocks ── Fences, tables, $$ math, images draw as widgets unless selection inside. Block widgets must
// come from state field.

/** Relative image path as vault file URL. */
function _vaultImgUrl(url) {
  let path = url;
  try { path = decodeURIComponent(url); } catch (_) { /* not percent-encoded */ }
  return '/api/vault/file?path=' + encodeURIComponent(path);
}

function _pillEl(raw, { embed = false, missing = false } = {}) {
  const link = _parseWiki(raw);
  const res = _resolveLink(link);
  const kind = res.here && missing ? 'unresolved' : res.kind;
  const el = document.createElement('span');
  el.className = `cm-vpill cm-vpill-${kind}${embed ? ' cm-vpill-embed' : ''}`;
  el.textContent = _pillLabel(link);
  el.title = res.here ? (missing ? `No heading "${link.heading}" on this page`
    : `${String(res.path || '').replace(/\.md$/i, '')} › ${link.heading}`)
    : res.kind === 'unresolved' ? `${link.target} (no page yet; click to create it)`
    : res.kind === 'file' ? `File: ${link.target} (click to open)`
    : `${res.kind === 'page' ? res.path : res.kind}: ${link.target}`;
  el.dataset.target = link.target;
  el.dataset.heading = link.heading;
  if (res.matches) {
    el.classList.add('cm-vpill-ambiguous');
    el.title = `${res.matches.length} pages have this name:\n` + res.matches.map(m => `${m.path} (${m.kind})`).join('\n');
    el.appendChild(countMarker(res.matches.length));
  }
  return el;
}

/** [[links]], embeds and images as the wiki draws them (live preview hooks). */
const WIKI_DRAW = {
  imageUrl: _vaultImgUrl,
  links: {
    has: () => true,
    pill: _pillEl,
    html: _pillHtml,
    fillEmbed: async (box, raw) => _fillEmbed(box, { ...(await _fetchEmbed(raw)), raw }),
    headingMissing: (raw, text) => {
      const l = _parseWiki(raw);
      return !l.target && !!l.heading && !_hasHeading(text(), l.heading);
    },
  },
};

/** Reference shelf: Library document `id` at PDF `page` (Library editor when showing). */
export async function openDocAt(id, page = 0) {
  if (!id) return;
  try {
    if (window.libraryModule?.openDocument?.(id, page)) return;
    if (window.documentModule?.openDocumentAtPage) await window.documentModule.openDocumentAtPage(id, page);
    else await window.documentModule?.loadDocument?.(id);
  } catch (_) { _error('Could not open the document'); }
}


function _completions(cm, hooks = {}) {
  const wiki = async (ctx) => {
    const m = ctx.matchBefore(/\[\[[^[\]|#\n]*$/);
    if (!m) return null;
    const names = await _loadNames();
    const options = [];
    for (const p of names.pages) {
      const folder = p.path.includes('/') ? p.path.slice(0, p.path.lastIndexOf('/')) : '';
      options.push({ label: p.title, detail: folder, type: 'page', boost: 2 });
      for (const a of p.aliases || []) options.push({ label: a, detail: `alias of ${p.title}`, type: 'alias', insert: `${p.title}|${a}` });
    }
    for (const e of names.entities) options.push({ label: e.name, detail: 'entity', type: 'entity' });
    for (const d of names.docs) options.push({ label: 'doc:' + d.title, detail: 'document', type: 'doc' });
    for (const o of options) {
      const text = o.insert || o.label;
      o.apply = (view, _c, from, to) => {
        const close = view.state.sliceDoc(to, to + 2) === ']]';
        const ins = text + (close ? '' : ']]');
        view.dispatch({ changes: { from, to, insert: ins }, selection: { anchor: from + text.length + 2 } });
      };
      delete o.insert;
    }
    return { from: m.from + 2, options, validFor: /^[^[\]|#\n]*$/ };
  };
  const heading = async (ctx) => {
    const m = ctx.matchBefore(/\[\[([^[\]|#\n]+)#([^[\]|\n]*)$/);
    if (!m) return null;
    const target = /\[\[([^[\]|#\n]+)#/.exec(m.text)[1];
    const from = m.from + m.text.indexOf('#') + 1;
    if (m.text.slice(m.text.indexOf('#') + 1).startsWith('^')) {
      let blocks = [];
      try { blocks = ((await _api('/blocks?' + new URLSearchParams({ target, source: _fromPath }))).data || {}).items || []; } catch (_) { blocks = []; }
      return { from, options: blocks.map(b => ({ label: '^' + b.id, detail: b.text, type: 'block' })), validFor: /^\^[\w-]*$/ };
    }
    let items = [];
    try { items = ((await _api('/headings?' + new URLSearchParams({ target, source: _fromPath }))).data || {}).items || []; } catch (_) { items = []; }
    return { from, options: items.map(h => ({ label: h, type: 'heading' })), validFor: /^[^[\]|\n^]*$/ };
  };
  const tag = async (ctx) => {
    const m = ctx.matchBefore(/(?:^|\s)#[A-Za-z][\w/-]*$/);
    if (!m) return null;
    const tags = await _loadTags();
    const start = m.from + m.text.indexOf('#') + 1;
    return { from: start, options: tags.map(t => ({ label: t.tag, detail: String(t.count), type: 'tag' })), validFor: /^[\w/-]*$/ };
  };
  return cm.autocompletion({ override: [wiki, heading, tag, slashSource(cm, hooks)], activateOnTyping: true, icons: false });
}

// MOC page (frontmatter moc: true): each linked page's outline line (description, what it holds, updated date;
// never its values) under its list line, read-only, never part of the text (server vault/moc.py link_outlines;
// Android MocDecor).
const _MOC_ITEM = /^\s*(?:[-*+]|\d+[.)])\s+/;
const _MOC_LINK = /(?<!!)\[\[([^\]|#]+)/;
const _MOC_FENCE = /^\s*(```|~~~)/;

/** [{line (0-based), summary}] for list lines whose first [[link]] has an outline in `sums`. Exported for tests. */
export function mocLineSummaries(text, sums) {
  const out = [];
  if (!sums || typeof sums !== 'object') return out;
  let fence = false;
  String(text || '').split('\n').forEach((ln, i) => {
    if (_MOC_FENCE.test(ln)) { fence = !fence; return; }
    if (fence || !_MOC_ITEM.test(ln)) return;
    const m = _MOC_LINK.exec(ln);
    const summary = m ? sums[m[1].trim().toLowerCase()] : '';
    if (summary) out.push({ line: i, summary: String(summary) });
  });
  return out;
}

/** An outline line as [{text}] / [{target, label}] parts ([[entity]] links). Exported for tests. */
export function mocLineParts(text) {
  const out = [];
  const rx = /\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]/g;
  const s = String(text || '');
  let at = 0;
  for (let m = rx.exec(s); m; m = rx.exec(s)) {
    if (m.index > at) out.push({ text: s.slice(at, m.index) });
    out.push({ target: m[1].trim(), label: (m[2] || m[1]).trim() });
    at = m.index + m[0].length;
  }
  if (at < s.length) out.push({ text: s.slice(at) });
  return out;
}

function _mocSummaries(cm, openLink) {
  const { Decoration, WidgetType, StateField, StateEffect, EditorView } = cm;
  const setFx = StateEffect.define();
  class SumWidget extends WidgetType {
    constructor(text) { super(); this.text = text; }
    eq(o) { return o.text === this.text; }
    toDOM() {
      const d = document.createElement('div');
      d.className = 'cm-vmoc-sum';
      d.title = 'Outline of the linked page: what it holds, not its facts (not part of this page)';
      for (const part of mocLineParts(this.text)) {
        if (!part.target) { d.append(part.text); continue; }
        const a = document.createElement('a');
        a.className = 'cm-vmoc-link';
        a.href = '#';
        a.dataset.target = part.target;
        a.textContent = part.label;
        a.addEventListener('mousedown', (e) => e.preventDefault());
        a.addEventListener('click', (e) => { e.preventDefault(); openLink?.({ target: part.target, heading: '', anchor: a }); });
        d.append(a);
      }
      return d;
    }
    ignoreEvent() { return true; }
  }
  const build = (state, sums) => {
    const ranges = mocLineSummaries(state.doc.toString(), sums).map(({ line, summary }) =>
      Decoration.widget({ widget: new SumWidget(summary), block: true, side: 1 }).range(state.doc.line(line + 1).to));
    return Decoration.set(ranges, true);
  };
  const field = StateField.define({
    create: () => ({ sums: null, deco: Decoration.none }),
    update(v, tr) {
      let sums = v.sums;
      for (const e of tr.effects) if (e.is(setFx)) sums = e.value;
      if (sums === v.sums && !tr.docChanged) return v;
      return { sums, deco: sums ? build(tr.state, sums) : Decoration.none };
    },
    provide: f => EditorView.decorations.from(f, v => v.deco),
  });
  return { field, setFx, of: (page) => (page && page.moc ? (page.moc_lines || {}) : null) };
}

/** Page frontmatter marks a map of contents. */
export function isMocPage(fm) {
  const v = fm ? fm.moc : null;
  return v === true || String(v ?? '').trim().toLowerCase() === 'true';
}


function _propValue(v) {
  if (Array.isArray(v)) return v.join(', ');
  if (v && typeof v === 'object') return JSON.stringify(v);
  return v == null ? '' : String(v);
}

function _renderProps(host, ctl) {
  host.innerHTML = '';
  const cardHost = document.createElement('div');
  cardHost.className = 'vault-pcard-host';
  const tableHost = document.createElement('div');
  tableHost.className = 'vault-props-host';
  tableHost.hidden = !ctl.propsOpen;
  const editable = !!ctl.sourceMode && !ctl.readOnly;
  const srcHost = document.createElement(editable ? 'textarea' : 'pre');
  srcHost.className = 'vault-src' + (editable ? ' vault-src-edit' : '');
  if (editable) {
    srcHost.spellcheck = false;
    srcHost.setAttribute('aria-label', 'Properties (YAML)');
    srcHost.addEventListener('input', () => { _fitSource(srcHost); ctl.setSourceFm?.(srcHost.value); });
  }
  srcHost.hidden = !(ctl.srcOpen || ctl.sourceMode);
  cardHost.hidden = !!ctl.sourceMode;
  host.append(cardHost, tableHost, srcHost);
  ctl._propHosts = { cardHost, tableHost, srcHost };
  _renderCard(ctl);
  _loadCardAbsorbed(ctl);
  if (!ctl.readOnly) _renderPropsTable(tableHost, ctl);
  _renderSource(ctl);
}

function _renderSource(ctl) {
  const h = ctl._propHosts;
  if (!h) return;
  const text = visibleFmText((ctl.page && ctl.page.frontmatter_text) || '', ctl.fm, ctl.page?.path).trim();
  ctl._srcShown = sourceKeys(text);
  if (h.srcHost.tagName === 'TEXTAREA') {
    if (document.activeElement === h.srcHost) return;
    if (!ctl.sourceFmDirty?.()) h.srcHost.value = `---\n${text ? text.replace(/\n$/, '') + '\n' : ''}---`;
    h.srcHost.title = 'Properties as YAML: edits save with the page';
    _fitSource(h.srcHost);
    return;
  }
  h.srcHost.textContent = text ? `---\n${text.replace(/\n$/, '')}\n---` : '(no frontmatter)';
  h.srcHost.title = ctl.propsDirty?.() ? 'As saved on disk; unsaved changes are not shown yet' : 'As saved on disk';
}

/** top-level keys of a frontmatter text (what Source mode showed; missing ones = removed). */
export function sourceKeys(text) {
  const out = [];
  for (const line of String(text || '').split('\n')) {
    const m = /^([A-Za-z_][\w.-]*)\s*:/.exec(line);
    if (m && !out.includes(m[1])) out.push(m[1]);
  }
  return out;
}

function _fitSource(area) {
  area.style.height = 'auto';
  area.style.height = `${area.scrollHeight + 2}px`;
}

function _renderCard(ctl) {
  const h = ctl._propHosts;
  if (!h) return;
  const actions = [];
  if (!ctl.readOnly) {
    actions.push({ label: 'Edit properties', cls: 'vault-pcard-edit', pressed: !!ctl.propsOpen, onClick: () => {
      ctl.propsOpen = !ctl.propsOpen;
      h.tableHost.hidden = !ctl.propsOpen;
      _renderCard(ctl);
      if (ctl.propsOpen) h.tableHost.querySelector('input')?.focus();
    } });
  }
  actions.push({ label: 'Source', cls: 'vault-pcard-src', pressed: !!ctl.srcOpen, onClick: () => {
    ctl.srcOpen = !ctl.srcOpen;
    h.srcHost.hidden = !ctl.srcOpen;
    _renderSource(ctl);
    _renderCard(ctl);
  } });
  if (ctl.page?.stale) actions.push({ label: 'Re-check in chat', cls: 'vault-pcard-recheck', onClick: () => _recheckInChat(ctl) });
  const isSkill = !!skillPage(ctl.page?.path);
  if (isSkill && !ctl.page?.draft) {
    const name = String(ctl.fm?.skill || '').trim() || String(ctl.page.path).replace(/^.*\//, '').replace(/\.md$/i, '');
    actions.push({ label: 'Open in Skills', cls: 'vault-pcard-open-skill',
      title: 'Edit, review and trust this skill in the Skills window',
      onClick: () => lazyOpen(() => import('../skills/index.js?v=20261027b9'), m => m.openSkill(name), 'the skill') });
    if (ctl.page?.untrusted) actions.push({ label: 'Review', cls: 'vault-pcard-trust-review',
      onClick: () => lazyOpen(() => import('../trust/review.js'), m => m.reviewInTrust('skill', name), 'Trust') });
  }
  // user's own Checked on this text; untrusted page offers Review / Mark trusted.
  const trustable = !isSkill && !ctl.page?.draft && !ctl.page?.entity && ctl.page?.id
    && String(ctl.page?.frontmatter?.type || '').toLowerCase() !== 'memory';
  if (trustable && ctl.page?.untrusted) {
    actions.push({ label: 'Review', cls: 'vault-pcard-trust-review',
      onClick: () => lazyOpen(() => import('../trust/review.js'), m => m.reviewInTrust('wiki', ctl.page.id), 'Trust') });
    if (!ctl.readOnly) actions.push({ label: 'Mark trusted', cls: 'vault-pcard-trust-mark', onClick: async (btn) => {
      if (btn) btn.disabled = true;
      try {
        await ctl.flush?.();
        const m = await import('../trust/review.js');
        const pageId = ctl.page.id;
        const onUndone = () => { const cur = _current || ctl; return cur.page?.id === pageId ? cur.reopen?.() : null; };
        if (await m.markTrustedInPlace({ store: 'wiki', id: pageId, fp: ctl.hash, title: ctl.page.title, onUndone })) await ctl.reopen();
      } finally { if (btn && btn.isConnected) btn.disabled = false; }
    } });
  } else if (trustable && !ctl.readOnly && !ctl.page?.checked) {
    actions.push({ label: 'Mark reviewed', cls: 'vault-pcard-checked',
      title: 'You read this page and it is still right: noted in its history (a later edit drops it) and its next review date moves on',
      onClick: (btn) => _markChecked(ctl, btn) });
  }
  const refDoc = String(ctl.fm?.kind || '').toLowerCase() === 'reference' && typeof ctl.fm?.document === 'string' ? ctl.fm.document : '';
  if (refDoc && !ctl.page?.draft) {
    actions.push({ label: 'Open document', cls: 'vault-pcard-refdoc', title: 'Open the original PDF in Library > Documents',
      onClick: () => openDocAt(refDoc, 0) });
    if (!ctl.readOnly) actions.push({ label: 'Rebuild page map', cls: 'vault-pcard-refmap',
      title: 'Let the model look at the document again and redo the ## Page map section (the rest of the card stays; Undo in the toast)',
      onClick: async (btn) => {
        if (btn) btn.disabled = true;
        try {
          await ctl.flush?.();
          const m = await import('../documents/referenceDialog.js');
          if (await m.rebuildPageMap(ctl.page.path)) await ctl.reopen?.();
        } finally { if (btn && btn.isConnected) btn.disabled = false; }
      } });
  }
  if (!ctl.page?.draft && !ctl.readOnly && !isSkill && !ctl.page?.entity && !specialPage(ctl.page?.path, ctl.fm)) {
    const on = isMocPage(ctl.fm);
    actions.push({ label: 'Map of contents', cls: 'vault-pcard-moc', pressed: on,
      title: on ? 'This page is a map of contents: each linked page\'s summary shows under its line. Click to make it a plain page'
        : 'Make this page a map of contents: each linked page\'s summary shows under its line (read-only, not saved in the page)',
      onClick: () => {
        if (isMocPage(ctl.fm)) { ctl.removeProp('moc'); _renderCard(ctl); } else ctl.setProp('moc', true);
      } });
  }
  if (!ctl.page?.draft && !isSkill && ctl.page?.id && (ctl.page?.review?.tracked || ctl.page?.entity || specialPage(ctl.page?.path, ctl.fm) === 'project')) {
    const sl = pageSlice(ctl.page);
    const what = { moc: 'this map\'s pages', entity: 'pages about this entity', project: 'this project\'s pages' }[sl.kind] || 'this page';
    actions.push({ label: 'Review this…', cls: 'vault-pcard-review-start', title: `Start a review of ${what} (a project lead reads them, writes a brief, waits for your Start)`,
      onClick: (btn) => startReview(sl, btn) });
  }
  if (!ctl.page?.draft && ctl.page?.id && (specialPage(ctl.page?.path, ctl.fm) === 'rules' || specialPage(ctl.page?.path, ctl.fm) === 'project')) {
    const scope = specialPage(ctl.page.path, ctl.fm) === 'rules' ? 'global' : `project:${ctl.fm?.project || ''}`;
    actions.push({ label: 'Review rules & preferences…', cls: 'vault-pcard-review-rules', title: 'Walk through these rules and preferences with a lead, line by line',
      onClick: () => import('../projects/reviewStart.js').then(m => m.openListReview('rules', { kind: 'scope', value: scope })) });
  }
  if (!ctl.page?.draft && ctl.page?.id && (specialPage(ctl.page?.path, ctl.fm) === 'rules' || specialPage(ctl.page?.path, ctl.fm) === 'project')) {
    actions.push({ label: 'Rule checks', cls: 'vault-pcard-rule-checks', title: 'Show how each rule on this page is checked before the agent\'s tool calls',
      onClick: async () => {
        let host = h.cardHost.parentNode?.querySelector('.vault-ed-rulechecks');
        if (host) { host.remove(); return; }
        host = document.createElement('div');
        host.className = 'vault-ed-rulechecks memory-review';
        h.cardHost.after(host);
        const m = await import('../memory/ruleChecks.js');
        await m.mountRuleChecks(host, { path: ctl.page.path });
      } });
  }
  if (!ctl.page?.draft && !ctl.readOnly && !isSkill && !ctl.page?.entity && !specialPage(ctl.page?.path, ctl.fm) && !isMocPage(ctl.fm) && !refDoc) {
    actions.push({ label: 'Make skill', cls: 'vault-pcard-skill', onClick: async (btn) => {
      btn.disabled = true;
      try {
        const m = await import('../skills/actions.js');
        let host = h.cardHost.parentNode?.querySelector('.vault-ed-skillcard');
        if (!host) {
          host = document.createElement('div');
          host.className = 'vault-ed-skillcard';
          h.cardHost.after(host);
        }
        await m.makeSkillFromPage(ctl.page.path, host);
      } finally { btn.disabled = false; }
    } });
  }
  const card = buildPropertyCard(ctl.fm, {
    path: ctl.page?.path || '',
    stale: ctl.page?.stale || '', staleOutside: !!ctl.page?.stale_outside, checked: ctl.page?.checked || '',
    untrusted: !ctl.page?.draft && !!ctl.page?.untrusted, untrustedHint: UNTRUSTED_HINT,
    caseTwins: ctl.page?.case_twins || [],
    review: ctl.page?.draft ? null : ctl.page?.review,
    onReviewProp: ctl.readOnly ? null : (key, value) => (value == null ? ctl.removeProp(key) : ctl.setProp(key, value)),
    onTag: (tag) => ctl.filterTag?.(tag),
    onEntity: (target, anchor) => ctl.openLink?.({ target, heading: '', anchor }),
    onLink: (target, anchor) => ctl.openLink?.({ target, heading: '', anchor }),
    linkMatches: (target) => _resolve(target).matches || [],
    actions,
    collapsible: true,
    absorbed: ctl.absorbed || [],
    onAbsorbedDelete: ctl.readOnly ? null : (atom) => deleteAbsorbed(atom, () => _absorbedChanged(ctl)),
    onAbsorbedForget: ctl.readOnly ? null : (atom) => forgetAbsorbed(atom, () => _absorbedChanged(ctl)),
  });
  h.cardHost.replaceChildren(card);
  _mountTalk(ctl, h, isSkill);
}

function _mountTalk(ctl, h, isSkill) {
  const path = ctl.page?.path || '';
  let host = h.cardHost.parentNode?.querySelector(':scope > .vault-ed-talk');
  const off = !path || ctl.page?.draft || ctl.readOnly || isSkill || ctl.page?.entity || specialPage(path, ctl.fm);
  if (off) { host?.remove(); return; }
  if (host?.dataset.path === path) return;
  if (!host) {
    host = document.createElement('div');
    host.className = 'item-talk-host vault-ed-talk';
    h.cardHost.after(host);
  }
  host.dataset.path = path;
  import('../ui/widgets/itemTalk.js').then(m => m.mountItemTalk(host, {
    type: 'wiki', id: path, noun: 'page',
    onChanged: async () => { await ctl.flush?.(); await ctl.reopen?.(); },
    fullChat: ctl.page?.id ? async () => {
      await ctl.flush?.();
      const m = await import('./pageReview.js');
      await m.openPageReview({ path: ctl.page.path, id: ctl.page.id, from: ctl.el });
    } : null,
  })).catch(() => {});
}

async function _loadCardAbsorbed(ctl) {
  const id = ctl.page?.id;
  if (!id || ctl.page?.draft) return;
  const list = await loadAbsorbed(id);
  if (ctl.page?.id !== id || !list.length) return;
  ctl.absorbed = list;
  _renderCard(ctl);
}

async function _absorbedChanged(ctl) {
  await ctl.flush?.();
  await ctl.reopen?.();
}

function _staleTag(p) {
  return p && p.stale ? `<span class="vault-tree-type vault-tree-stale" title="Review due since ${_esc(p.stale)}">review due</span>` : '';
}

// Tree / search row marks: untrusted text, stale.
/** Tree items with a `GET /api/vault/tree?since=` delta applied (new array; `_after` = path before it). */
export function _applyTreeDelta(old, d) {
  const gone = new Set(d.removed || []);
  const out = gone.size ? old.filter(i => !gone.has(i.path)) : old.slice();
  const at = new Map(out.map((it, i) => [it.path, i]));
  const added = [];
  for (const c of d.changed || []) {
    const { _after, ...item } = c;
    if (at.has(item.path)) out[at.get(item.path)] = item;
    else added.push([_after ?? null, item]);
  }
  for (const [after, item] of added) {
    const i = after == null ? -1 : out.findIndex(x => x.path === after);
    out.splice(i + 1, 0, item);
  }
  return out;
}

function _rowTags(p) {
  if (!p) return '';
  return (p.untrusted ? `<span class="vault-tree-type vault-tree-untrusted" title="${_esc(UNTRUSTED_HINT)}">untrusted</span>` : '')
    + _staleTag(p);
}
export const UNTRUSTED_HINT = 'Not trusted yet: its current text came from outside content or a restore. The agent reads it as data only. Open it to review or mark it trusted';

/** Search row second line: summary (entity links as names), else snippet, else path. */
export function hitLine(h) {
  const strip = (s) => String(s || '').replace(/\[\[(?:[^\]|\n]+\|)?([^\]\n]+)\]\]/g, '$1');
  const also = h?.alias ? `also called ${h.alias}` : '';
  const snip = strip(h?.snippet).replace(/(^|\s)#{1,6}\s+/g, '$1').replace(/[*_`]+/g, '');
  const text = strip(h?.summary) || snip || String(h?.path || '');
  return also ? `${also} · ${text}` : text;
}

/** Stale page re-check composer text. Exported for tests. */
export function recheckText(page) {
  const link = `[[${String(page?.path || '').replace(/\.md$/i, '')}]]`;
  const source = safeUrl(page?.frontmatter?.source_url, { allow: WEB });
  const url = source ? ` (${source})` : '';
  return page?.stale_outside
    ? `Re-check ${link} against its source${url}: read the source, fix what changed, then mark it reviewed (manage_review mark).`
    : `Re-check ${link}: is it still right? Fix what changed, then mark it reviewed (manage_review mark).`;
}

function _trustPost(path, body) {
  return apiJson(`/api/trust${path}`, { method: 'POST', body });
}

async function _markChecked(ctl, btn) {
  if (btn) btn.disabled = true;
  try {
    await ctl.flush?.();
    const mark = await _trustPost('/check-page', { id: ctl.page.id, fp: ctl.hash });
    await ctl.reopen();
    const msg = mark.next_review ? `Marked reviewed; next review ${mark.next_review}` : 'Marked reviewed';
    try {
      _ui().undoToastFor?.(msg, async () => {
        try { await _trustPost('/undo', { mark_ids: [mark.mark_id] }); await (_current || ctl).reopen?.(); _ui().showToast?.('Undone'); }
        catch (e) { _error(e.message); }
      });
    } catch (_) { /* no toast */ }
  } catch (e) {
    _error(e.message || 'Could not mark it reviewed');
    if (btn) btn.disabled = false;
  }
}

async function _recheckInChat(ctl) {
  const { pickChat, startNewChat, openChat } = await import('../chat/picker.js');
  const pick = await pickChat({ title: 'Re-check in which chat?', hint: 'It goes into the composer; nothing is sent until you send it.' });
  if (!pick) return;
  if (pick.isNew) await startNewChat({ materialize: false });
  else await openChat(pick.id);
  const input = document.getElementById('message');
  if (!input) return;
  const add = recheckText(ctl.page);
  input.value = input.value.trim() ? `${input.value.trimEnd()}\n\n${add}` : add;
  input.dispatchEvent(new Event('input', { bubbles: true }));
  input.focus();
}

function _renderPropsTable(host, ctl) {
  const fm = ctl.fm;
  if (ctl.readOnly) {
    const keys = Object.keys(fm).filter(k => !hiddenFmKey(k, fm, ctl.page?.path));
    host.innerHTML = `<div class="vault-props vault-props-ro">${keys.map(k => `<div class="vault-prop"><span class="vault-prop-key">${_esc(k)}</span><span class="vault-prop-ro">${_esc(_propValue(fm[k]))}</span></div>`).join('')}</div>`;
    return;
  }
  const keys = Object.keys(fm).filter(k => k !== 'id' && !(k === 'summary' && !isEntityFm(fm) && !specialPage(ctl.page?.path, ctl.fm)));
  host.innerHTML = '';
  const table = document.createElement('div');
  table.className = 'vault-props';
  for (const key of keys) {
    const v = fm[key];
    const type = propType(key, v);
    const row = document.createElement('div');
    row.className = 'vault-prop';
    row.dataset.key = key;
    row.dataset.type = type;
    const k = document.createElement('span');
    k.className = 'vault-prop-key';
    k.textContent = key;
    const input = _propInput(type, v, (val) => ctl.setProp(key, val), { label: key });
    const del = document.createElement('button');
    del.type = 'button';
    del.className = 'vault-prop-del';
    del.innerHTML = CLOSE_ICON;
    del.setAttribute('aria-label', `Remove ${key}`);
    del.addEventListener('click', () => ctl.removeProp(key));
    row.append(k, input, del);
    table.appendChild(row);
  }
  const add = document.createElement('button');
  add.type = 'button';
  add.className = 'vault-prop-add';
  add.innerHTML = `${ICON.plus}<span>Add property</span>`;
  add.addEventListener('click', () => {
    table.querySelector('.vault-prop-new')?.remove();
    const row = document.createElement('div');
    row.className = 'vault-prop vault-prop-new';
    const kin = document.createElement('input');
    kin.type = 'text';
    kin.className = 'vault-prop-keyin';
    kin.placeholder = 'name';
    kin.setAttribute('aria-label', 'Property name');
    const typeSel = document.createElement('select');
    typeSel.className = 'vault-prop-type';
    typeSel.setAttribute('aria-label', 'Property type');
    typeSel.innerHTML = PROP_TYPES.map(([t, label]) => `<option value="${t}">${label}</option>`).join('');
    const slot = document.createElement('span');
    slot.className = 'vault-prop-slot';
    let value = '';
    const commit = () => {
      const key = kin.value.trim();
      if (!key || !/^[A-Za-z_][\w.-]*$/.test(key) || key === 'id') { kin.focus(); return; }
      const type = typeSel.value;
      const empty = type === 'checkbox' ? false : (type === 'list' || type === 'tags') ? [] : '';
      ctl.setProp(key, value === '' && type !== 'text' ? empty : value);
      _renderPropsTable(host, ctl);
      host.querySelector(`.vault-prop[data-key="${CSS.escape(key)}"] input`)?.focus();
    };
    const drawValue = () => {
      value = typeSel.value === 'checkbox' ? false : (typeSel.value === 'list' || typeSel.value === 'tags') ? [] : '';
      slot.replaceChildren(_propInput(typeSel.value, value, (val) => { value = val; }, { label: 'value', onEnter: commit, live: true }));
    };
    typeSel.addEventListener('change', drawValue);
    kin.addEventListener('change', () => {
      const t = propType(kin.value.trim(), undefined);
      if (t !== 'text' && t !== typeSel.value) { typeSel.value = t; drawValue(); }
    });
    kin.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); slot.querySelector('input')?.focus(); } });
    const ok = document.createElement('button');
    ok.type = 'button';
    ok.className = 'doclib-chip vault-prop-ok';
    ok.textContent = 'Add';
    ok.addEventListener('click', commit);
    drawValue();
    row.append(kin, typeSel, slot, ok);
    table.insertBefore(row, add);
    kin.focus();
  });
  table.appendChild(add);
  host.appendChild(table);
}

/** One typed value input; `onValue(stored)` on change (`live`: on every edit). */
function _propInput(type, v, onValue, { label = '', onEnter = null, live = false } = {}) {
  const enter = (inp) => inp.addEventListener('keydown', (e) => { if (e.key === 'Enter' && onEnter) { e.preventDefault(); inp.dispatchEvent(new Event('change')); onEnter(); } });
  if (type === 'object') {
    const ro = document.createElement('span');
    ro.className = 'vault-prop-ro';
    ro.textContent = JSON.stringify(v);
    ro.title = 'Nested values are edited in Source mode';
    return ro;
  }
  if (type === 'tags') return _tagChipsInput(Array.isArray(v) ? v : _propValue(v).split(',').map(s => s.trim()).filter(Boolean), onValue, { label, onEnter });
  const input = document.createElement('input');
  input.setAttribute('aria-label', label);
  if (type === 'checkbox') {
    input.type = 'checkbox';
    input.checked = !!v;
    input.addEventListener('change', () => onValue(input.checked));
    return input;
  }
  input.className = 'vault-prop-input' + (type === 'list' ? ' vault-prop-list' : '');
  if (type === 'date') {
    input.type = 'date';
    input.value = /^\d{4}-\d{2}-\d{2}$/.test(String(v || '')) ? String(v) : '';
  } else if (type === 'datetime') {
    input.type = 'datetime-local';
    const parts = datetimeParts(v);
    input.value = parts.value;
    if (/:\d{2}:\d{2}$/.test(parts.value)) input.step = '1';
  } else {
    input.type = type === 'number' ? 'number' : type === 'url' ? 'url' : 'text';
    if (type === 'number') input.step = 'any';
    input.value = _propValue(v);
    if (type === 'list') input.placeholder = 'comma, separated';
    if (type === 'url') input.placeholder = 'https://';
  }
  const send = () => onValue(propFromInput(type, input.value, v));
  input.addEventListener('change', send);
  if (live) input.addEventListener('input', send);
  enter(input);
  if (type !== 'url') return input;
  const wrap = document.createElement('span');
  wrap.className = 'vault-prop-url';
  const open = document.createElement('a');
  open.className = 'vault-prop-open';
  open.target = '_blank';
  open.rel = 'noopener noreferrer';
  open.innerHTML = icon('external-link', { size: 12 });
  open.setAttribute('aria-label', 'Open link');
  const sync = () => { const ok = /^https?:\/\/\S+$/i.test(input.value.trim()); open.hidden = !ok; if (ok) open.href = input.value.trim(); };
  input.addEventListener('input', sync);
  sync();
  wrap.append(input, open);
  return wrap;
}

/** Tag chips with x, and an input completing from the wiki's tags (Enter / comma adds). */
function _tagChipsInput(initial, onValue, { label = 'tags', onEnter = null } = {}) {
  const tags = [...initial];
  const box = document.createElement('span');
  box.className = 'vault-prop-tags';
  const input = document.createElement('input');
  input.type = 'text';
  input.className = 'vault-prop-tagin';
  input.placeholder = 'add tag';
  input.setAttribute('aria-label', `Add to ${label}`);
  const listId = 'vault-tag-opts-' + Math.random().toString(36).slice(2, 8);
  const dl = document.createElement('datalist');
  dl.id = listId;
  input.setAttribute('list', listId);
  _loadTags().then((all) => {
    dl.innerHTML = all.map(t => `<option value="${_esc(t.tag)}"></option>`).join('');
  });
  const draw = () => {
    box.querySelectorAll('.vault-prop-tag').forEach(c => c.remove());
    for (const [i, t] of tags.entries()) {
      const chip = document.createElement('span');
      chip.className = 'vault-pcard-chip vault-pcard-tag vault-prop-tag';
      chip.dataset.tag = t;
      chip.textContent = '#' + t;
      const x = document.createElement('button');
      x.type = 'button';
      x.className = 'vault-prop-tag-x';
      x.innerHTML = CLOSE_ICON;
      x.setAttribute('aria-label', `Remove tag ${t}`);
      x.addEventListener('click', () => { tags.splice(i, 1); draw(); onValue([...tags]); });
      chip.appendChild(x);
      box.insertBefore(chip, input);
    }
  };
  const addFromInput = () => {
    const got = propFromInput('tags', input.value, null).filter(t => !tags.includes(t));
    input.value = '';
    if (!got.length) return false;
    tags.push(...got);
    draw();
    onValue([...tags]);
    return true;
  };
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ',') {
      e.preventDefault();
      if (!addFromInput() && e.key === 'Enter') onEnter?.();
    } else if (e.key === 'Backspace' && !input.value && tags.length) {
      tags.pop();
      draw();
      onValue([...tags]);
    }
  });
  input.addEventListener('change', addFromInput);
  box.append(input, dl);
  draw();
  return box;
}


/** What the side pane draws from the page itself (backlinks come from other pages). */
function _sideKey(page) {
  if (!page) return '';
  return JSON.stringify([page.path, page.id, (page.links || []).map(l => [l.target, l.alias, l.kind, l.path, (l.matches || []).length]),
    page.tags, page.also_named, page.doc_links, page.linked_by_name]);
}

async function _renderSide(host, ctl) {
  const page = ctl.page;
  const links = page.links || [];
  const seen = new Set();
  const out = links.filter(l => { const k = l.target.toLowerCase(); if (seen.has(k)) return false; seen.add(k); return true; });
  let back = [];
  if (page.id) {
    try { back = ((await _api('/backlinks?' + new URLSearchParams({ id: page.id }))).data || {}).items || []; } catch (_) { back = []; }
  }
  if (ctl.page !== page) return;
  _renderFoot(ctl, back);
  const item = (cls, label, sub, data, extra = '') => `<li class="vault-side-item ${cls}" ${data}><span class="vault-side-label">${_esc(label)}</span>${sub ? `<span class="vault-side-sub">${_esc(sub)}</span>` : ''}${extra}</li>`;
  const many = (l) => (l.kind === 'page' && Array.isArray(l.matches) && l.matches.length > 1) ? l.matches : null;
  const linkSub = (l) => {
    const m = many(l);
    if (!m) return l.kind === 'unresolved' ? 'no page yet' : l.kind === 'missing_file' ? 'file not in the wiki'
      : l.kind === 'file' ? `file ${l.path || ''}` : (l.kind === 'page' ? l.path : l.kind);
    return `opens ${l.path}; also matches ${m.filter(x => x.path !== l.path).map(x => `${x.path} (${x.kind})`).join(', ')}`;
  };
  const qualifyRow = (l) => {
    const m = many(l);
    if (!m || ctl.readOnly) return '';
    return `<span class="vault-side-qualify" role="group" aria-label="Point every [[${_esc(l.target)}]] link at one page"><span class="vault-side-sub">Point every [[${_esc(l.target)}]] at:</span>${m.map(x => `<button type="button" class="doclib-chip vault-side-qualify-btn" data-qualify="${_esc(l.target)}" data-qualify-path="${_esc(x.path)}" title="Rewrite the links as [[Folder/Name|Name]] (Undo in the toast)">${_esc(x.kind)}: ${_esc(x.path.replace(/\.md$/i, ''))}</button>`).join('')}</span>`;
  };
  const same = Array.isArray(page.also_named) ? page.also_named : [];
  const docSeen = new Set();
  const docLinks = (Array.isArray(page.doc_links) ? page.doc_links : []).filter(d => {
    const k = d.doc_id + '#' + (d.page || 0);
    if (docSeen.has(k)) return false;
    docSeen.add(k);
    return true;
  });
  const byName = Array.isArray(page.linked_by_name) ? page.linked_by_name : [];
  host.innerHTML = `
    ${same.length ? `<div class="vault-side-sec vault-side-same"><h5>Same name <span>${same.length}</span></h5><ul>${same.map(s => item(
      'vault-side-page', s.title || s.path, `${s.kind} · ${s.path}`, `data-path="${_esc(s.path)}"`)).join('')}</ul></div>` : ''}
    <div class="vault-side-sec"><h5>Links <span>${out.length}</span></h5><ul>${out.map(l => item(
      `vault-side-${l.kind || 'unresolved'}${many(l) ? ' vault-side-ambiguous' : ''}`, l.alias || l.target, linkSub(l),
      `data-target="${_esc(l.target)}"`, qualifyRow(l))).join('') || '<li class="vault-side-empty">None</li>'}</ul></div>
    ${docLinks.length ? `<div class="vault-side-sec vault-side-docs"><h5>Links to documents <span>${docLinks.length}</span></h5><ul>${docLinks.map(d => item(
      `vault-side-doc${d.exists ? '' : ' vault-side-unresolved'}`, d.exists ? (d.title || 'Document') : 'Missing document',
      [d.page ? 'p.' + d.page : 'whole document', d.label && d.label !== d.title && d.label !== 'p.' + d.page ? d.label : '',
        d.exists ? '' : 'no such document'].filter(Boolean).join(' · '),
      `data-doc-id="${_esc(d.doc_id)}" data-doc-page="${d.page || ''}" data-doc-exists="${d.exists ? '1' : ''}" tabindex="0"`)).join('')}</ul></div>` : ''}
    <div class="vault-side-sec"><h5>Linked from <span>${back.length}</span></h5><ul>${back.map(b => item(
      `vault-side-page vault-side-back${(b.ambiguous || []).length ? ' vault-side-ambiguous' : ''}`, b.title,
      (b.ambiguous || []).length ? `${b.snippet || b.path} · name also matches ${b.ambiguous.join(', ')}` : (b.snippet || b.path),
      `data-path="${_esc(b.path)}"`)).join('') || '<li class="vault-side-empty">No pages link here</li>'}</ul></div>
    <div class="vault-side-sec vault-side-related" hidden><h5>Related pages <span></span></h5><ul></ul></div>
    ${!ctl.readOnly && page.id && !page.draft ? `<div class="vault-side-sec vault-side-mentions"><h5>Mentions
      <button type="button" class="doclib-chip vault-side-find-mentions" title="Ask the model which existing pages and entities this page talks about; you pick which to link">Find mentions</button></h5><ul>${_mentionRows(ctl, page)}</ul></div>` : ''}
    ${byName.length ? `<div class="vault-side-sec vault-side-byname"><h5>Linked by name <span>${byName.length}</span></h5><ul>${byName.map(b => item(
      'vault-side-page vault-side-ambiguous', b.title, `[[${b.target}]] opens ${b.opens || 'another page'}; also matches this page`,
      `data-path="${_esc(b.path)}"`)).join('')}</ul></div>` : ''}
    <div class="vault-side-sec"><h5>Tags</h5><div class="vault-side-tags">${(page.tags || []).map(t => `<span class="vault-tag-chip">#${_esc(t)}</span>`).join('') || '<span class="vault-side-empty">None</span>'}</div></div>
    <div class="vault-side-sec vault-side-graph"><h5>Graph
      <span class="vault-graph-depth" role="group" aria-label="Link depth">
        <button type="button" data-depth="0" class="${ctl.graphDepth ? '' : 'active'}" title="Hide the local graph">Off</button>
        <button type="button" data-depth="1" class="${ctl.graphDepth === 1 ? 'active' : ''}" title="Pages one link away">1</button>
        <button type="button" data-depth="2" class="${ctl.graphDepth === 2 ? 'active' : ''}" title="Pages up to two links away">2</button>
        <button type="button" data-depth="3" class="${ctl.graphDepth === 3 ? 'active' : ''}" title="Pages up to three links away">3</button>
        <span class="vault-graph-dir" role="group" aria-label="Which links">${localLinksHtml('vault-graph-dir-btn')}</span>
        <button type="button" data-graph-open title="${page.entity ? 'Open the entities map around this entity' : 'Open the full map around this page'}" aria-label="Open the full map">Map</button>
      </span></h5><div class="vault-local-graph${ctl.graphDepth ? '' : ' hidden'}"></div></div>`;
  _renderLocalGraph(host, ctl);
  _renderRelated(host, ctl, page);
}

/** Candidate row with an explicit Link button (nothing is linked by itself). */
function _candidateItem(ctl, { name, path = '', sub = '', kind = 'page' }) {
  const link = ctl.readOnly ? '' : `<button type="button" class="doclib-chip vault-side-link-btn" data-link="${_esc(name)}" title="Insert [[${_esc(name)}]] at the cursor">Link</button>`;
  return `<li class="vault-side-item vault-side-cand vault-side-${kind === 'entity' ? 'entity' : 'page'}"${path ? ` data-path="${_esc(path)}"` : ''}><span class="vault-side-cand-row"><span class="vault-side-label">${_esc(name)}</span>${link}</span>${sub ? `<span class="vault-side-sub">${_esc(sub)}</span>` : ''}</li>`;
}

/** Last Find mentions answer for this page (kept across side pane redraws). */
function _mentionRows(ctl, page) {
  const m = ctl._mentions;
  if (!m || m.path !== page.path) return '';
  const linked = new Set((page.links || []).map(l => String(l.target || '').toLowerCase()));
  return m.items.map(i => _candidateItem({ readOnly: ctl.readOnly || linked.has(i.name.toLowerCase()) }, { name: i.name, path: i.path || '', kind: i.kind,
    sub: [i.kind === 'entity' ? 'entity' : i.path, linked.has(i.name.toLowerCase()) ? 'linked' : '', i.why].filter(Boolean).join(' · ') })).join('')
    || '<li class="vault-side-empty">No other pages or entities fit</li>';
}

/** "Related pages": nearest pages by section vectors (hidden when wiki vectors are off). */
async function _renderRelated(host, ctl, page) {
  const sec = host.querySelector('.vault-side-related');
  if (!sec || !page.id || page.draft) return;
  let got;
  try { got = (await _api('/related?' + new URLSearchParams({ id: page.id }))).data || {}; } catch (_) { return; }
  if (ctl.page !== page || !sec.isConnected) return;
  const linked = new Set((page.links || []).map(l => String(l.path || '').toLowerCase()));
  const items = (got.items || []).filter(i => !linked.has(String(i.path).toLowerCase()));
  if (got.mode === 'off') return;
  sec.hidden = false;
  sec.querySelector('h5 span').textContent = String(items.length);
  sec.querySelector('ul').innerHTML = items.map(i => _candidateItem(ctl, { name: i.title, path: i.path, sub: i.snippet || i.path })).join('')
    || '<li class="vault-side-empty">No close pages yet</li>';
}

/** "Find mentions": the model's topic picks among existing pages / entities, each with Link. */
async function _findMentions(host, ctl, btn) {
  const sec = host.querySelector('.vault-side-mentions');
  if (!sec || !ctl.page?.path) return;
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  const list = sec.querySelector('ul');
  list.innerHTML = `<li class="vault-side-empty">${loadingHtml('Asking the model…')}</li>`;
  try {
    await ctl.flush?.();
    const got = (await _api('/mentions', { method: 'POST', body: { path: ctl.page.path } })).data || {};
    ctl._mentions = { path: ctl.page.path, items: got.items || [] };
    const now = host.querySelector('.vault-side-mentions ul');
    if (now) now.innerHTML = _mentionRows(ctl, ctl.page);
  } catch (err) {
    if (list.isConnected) list.innerHTML = `<li class="vault-side-empty">${_esc(errorText(err, 'Could not ask the model'))}</li>`;
  } finally {
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
  }
}


/** Linked mentions under page (side pane closed). */
function _renderFoot(ctl, back) {
  const h = ctl.footHost;
  if (!h) return;
  h.hidden = !back.length;
  h.innerHTML = back.length ? `<h5 class="vault-foot-title">Linked mentions <span>${back.length}</span></h5><ul>${back.map(b => `<li class="vault-side-item vault-side-page vault-side-back" data-path="${_esc(b.path)}" tabindex="0"><span class="vault-side-label">${_esc(b.title)}</span><span class="vault-side-sub">${_esc(b.snippet || b.path)}</span></li>`).join('')}</ul>` : '';
}

/** [{level, text, pos}] headings outside fences. Exported for tests. */
export function pageHeadings(text) {
  const out = [];
  let fence = null;
  let pos = 0;
  for (const line of String(text || '').split('\n')) {
    const f = /^\s*(`{3,}|~{3,})/.exec(line);
    if (f) {
      if (!fence) fence = f[1][0];
      else if (f[1][0] === fence) fence = null;
    } else if (!fence) {
      const m = /^(#{1,6})\s+(.+?)\s*#*\s*$/.exec(line);
      if (m) out.push({ level: m[1].length, text: m[2].replace(/\[\[([^\]|]*\|)?([^\]]*)\]\]/g, '$2'), pos });
    }
    pos += line.length + 1;
  }
  return out;
}

/** Fold every top heading section (nested ones open when it opens); false without fold support. */
export function foldAllHeadings(cm, view) {
  if (!cm.foldable || !cm.foldEffect) return false;
  const { state } = view;
  const effects = [];
  let fence = null;
  for (let n = 1; n <= state.doc.lines; n++) {
    const line = state.doc.line(n);
    const f = /^\s*(`{3,}|~{3,})/.exec(line.text);
    if (f) { if (!fence) fence = f[1][0]; else if (f[1][0] === fence) fence = null; continue; }
    if (fence || !/^#{1,6}\s/.test(line.text)) continue;
    const range = cm.foldable(state, line.from, line.to);
    if (!range) continue;
    effects.push(cm.foldEffect.of(range));
    n = state.doc.lineAt(range.to).number;
  }
  if (effects.length) view.dispatch({ effects });
  return effects.length > 0;
}

/** Open every folded range. */
export function unfoldAllFolds(cm, view) {
  const field = cm.foldState && view.state.field(cm.foldState, false);
  if (!field || !cm.unfoldEffect) return false;
  const effects = [];
  field.between(0, view.state.doc.length, (from, to) => { effects.push(cm.unfoldEffect.of({ from, to })); });
  if (effects.length) view.dispatch({ effects });
  return effects.length > 0;
}

function _mountOutline(el, ctl, cm) {
  const btn = el.querySelector('.vault-ed-outline-toggle');
  const box = el.querySelector('.vault-ed-outline');
  const docEl = el.querySelector('.vault-ed-doc');
  if (!btn || !box) return;
  const onDown = (e) => { if (!box.contains(e.target) && !btn.contains(e.target)) close(); };
  let offEsc = null;
  function close() {
    if (box.hidden) return false;
    box.hidden = true;
    btn.setAttribute('aria-expanded', 'false');
    document.removeEventListener('pointerdown', onDown, true);
    offEsc?.();
    offEsc = null;
    return true;
  }
  function open() {
    const view = ctl.view;
    const heads = pageHeadings(view.state.doc.toString());
    const min = Math.min(...heads.map(h => h.level), 6);
    const y = Math.max(0, docEl.getBoundingClientRect().top - view.dom.getBoundingClientRect().top) + 8;
    let cur = -1;
    heads.forEach((h, i) => { if (view.lineBlockAt(h.pos).top <= y) cur = i; });
    box.innerHTML = heads.length
      ? `<div class="vault-outline-title">Outline</div><ul>${heads.map((h, i) => `<li><button type="button" class="vault-outline-item" data-i="${i}" style="--lvl:${h.level - min}"${i === cur ? ' aria-current="true"' : ''}>${_esc(h.text)}</button></li>`).join('')}</ul>`
      : emptyHtml({ text: 'No headings on this page', compact: true });
    box.hidden = false;
    btn.setAttribute('aria-expanded', 'true');
    document.addEventListener('pointerdown', onDown, true);
    offEsc = registerEscapeLayer(close, () => !box.hidden && box.isConnected);
    box.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest' });
    box.onclick = (e) => {
      const b = e.target.closest('.vault-outline-item');
      if (!b) return;
      const h = heads[Number(b.dataset.i)];
      close();
      if (h) _scrollDocTo(docEl, view, h.pos);
    };
  }
  btn.addEventListener('click', () => { if (!close()) open(); });
  ctl.closeOutline = close;
}

/** Scroll .vault-ed-doc so `pos` at top; settles over frames (estimated heights). */
function _scrollDocTo(docEl, view, pos, margin = 8) {
  const go = (n) => {
    if (!view.dom.isConnected) return;
    const at = Math.min(Math.max(0, pos), view.state.doc.length);
    const want = docEl.scrollTop + (view.documentTop - docEl.getBoundingClientRect().top) + view.lineBlockAt(at).top - margin;
    if (Math.abs(docEl.scrollTop - want) > 1) docEl.scrollTop = want;
    if (n > 0) requestAnimationFrame(() => go(n - 1));
  };
  go(4);
}

/** Section of `text` under heading `h`. */
function _section(text, h) {
  if (String(h || '').trim().startsWith('^')) return blockText(text, String(h).trim().slice(1)) || '';
  const heads = pageHeadings(text);
  const i = heads.findIndex(x => x.text.trim().toLowerCase() === String(h).trim().toLowerCase());
  if (i < 0) return '';
  const end = heads.slice(i + 1).find(x => x.level <= heads[i].level);
  return text.slice(heads[i].pos, end ? end.pos : text.length);
}

const _BLOCK_END = /(?:^|\s)\^([A-Za-z0-9][A-Za-z0-9-]*)\s*$/;
function _blockAt(text, id) {
  const want = String(id || '').replace(/^\^/, '').toLowerCase();
  if (!want) return null;
  let fence = false;
  let pos = 0;
  for (const line of String(text || '').split('\n')) {
    if (/^\s*(```|~~~)/.test(line)) fence = !fence;
    else if (!fence) {
      const m = _BLOCK_END.exec(line);
      if (m && m[1].toLowerCase() === want) return { index: pos, line };
    }
    pos += line.length + 1;
  }
  return null;
}
/** Text of block `id` in `text` (marker dropped); '' when absent. Exported for tests. */
export function blockText(text, id) {
  const at = _blockAt(text, id);
  if (!at) return '';
  const lines = String(text).split('\n');
  const i = String(text).slice(0, at.index).split('\n').length - 1;
  const m = _BLOCK_END.exec(lines[i]);
  if (lines[i].trim() === '^' + m[1]) {
    let end = i - 1;
    while (end >= 0 && !lines[end].trim()) end--;
    let start = end;
    while (start > 0 && lines[start - 1].trim()) start--;
    return end < 0 ? '' : lines.slice(start, end + 1).join('\n');
  }
  const own = lines[i].slice(0, m.index).trimEnd();
  const item = /^(\s*)(?:[-*+]|\d{1,9}[.)])\s/.exec(lines[i]);
  if (item) {
    const kids = [];
    for (const nxt of lines.slice(i + 1)) {
      if (!nxt.trim() || nxt.length - nxt.trimStart().length <= item[1].length) break;
      kids.push(nxt);
    }
    return [own, ...kids].join('\n');
  }
  let start = i;
  while (start > 0 && lines[start - 1].trim() && !/^#{1,6}\s/.test(lines[start - 1])) start--;
  return [...lines.slice(start, i), own].join('\n');
}

/** Word count + reading time; `sel` = selected text (counts that instead). */
const WORDS_PER_MINUTE = 200;
export function wordStats(text, sel = '') {
  const count = (t) => (String(t || '').replace(/```[\s\S]*?```/g, ' ').match(/[\p{L}\p{N}][\p{L}\p{N}'’_-]*/gu) || []).length;
  const words = count(text);
  const picked = sel ? count(sel) : 0;
  const n = sel ? picked : words;
  const minutes = n ? Math.max(1, Math.round(n / WORDS_PER_MINUTE)) : 0;
  const label = sel ? `${picked} of ${words} word${words === 1 ? '' : 's'}` : `${words} word${words === 1 ? '' : 's'}`;
  return { words, picked, minutes, label: minutes ? `${label} · ${minutes} min read` : label };
}

const _previewPages = new Map();
function _pagePreview(path) {
  const hit = _previewPages.get(path);
  if (hit && Date.now() - hit.at < 30000) return hit.p;
  const p = _api('/page?' + new URLSearchParams({ path })).then(r => r.data);
  _previewPages.set(path, { at: Date.now(), p });
  p.catch(() => _previewPages.delete(path));
  return p;
}

const HOVER_DELAY_MS = 450;
const HOVER_CHARS = 1400;
const VAULT_SIDE_DOCK_MIN = 860;
const VAULT_TOOLS_LABEL_MIN = 520;
const VAULT_TOOLS_MENU_MIN = 440;

/** Hover preview of page pill. */
function _mountHoverPreview(el, ctl) {
  let timer = null;
  let hideTimer = null;
  let pop = null;
  let forEl = null;
  const hide = () => {
    clearTimeout(timer);
    clearTimeout(hideTimer);
    pop?.remove();
    pop = null;
    forEl = null;
  };
  const later = () => { clearTimeout(hideTimer); hideTimer = setTimeout(hide, 220); };
  ctl.hideHover = hide;
  const show = async (pill) => {
    const target = pill.dataset.target || '';
    const res = target ? _resolve(target) : { kind: 'page', path: _fromPath };
    if (res.kind !== 'page' || !res.path) return;
    let page;
    try { page = await _pagePreview(res.path); } catch (_) { return; }
    if (forEl !== pill || !pill.isConnected || !page) return;
    pop?.remove();
    pop = document.createElement('div');
    pop.className = 'wikilink-preview vault-hover';
    pop.setAttribute('role', 'tooltip');
    pop.appendChild(buildPropertyCard(page.frontmatter || {}, { title: page.title || target, compact: true }));
    let text = String(page.body || '');
    const heading = pill.dataset.heading || '';
    if (heading) text = _section(text, heading) || text;
    if (text.length > HOVER_CHARS) {
      const cut = text.lastIndexOf('\n', HOVER_CHARS);
      text = text.slice(0, cut > HOVER_CHARS / 2 ? cut : HOVER_CHARS) + '\n\n…';
    }
    text = text.replace(/!\[\[[^\]\n]*\]\]/g, '').trim();
    const h1 = /^#\s+(.+?)\s*(?:\n|$)/.exec(text);
    if (h1 && h1[1].trim().toLowerCase() === String(page.title || '').trim().toLowerCase()) text = text.slice(h1[0].length).trim();
    if (text) {
      const body = document.createElement('div');
      body.className = 'vault-hover-body';
      drawRich(body, text, WIKI_DRAW);
      pop.appendChild(body);
    }
    pop.addEventListener('mouseenter', () => clearTimeout(hideTimer));
    pop.addEventListener('mouseleave', later);
    document.body.appendChild(pop);
    placeNear(pill, pop, { gap: 6 });
  };
  el.addEventListener('pointerover', (e) => {
    if (e.pointerType && e.pointerType !== 'mouse') return;
    const pill = e.target.closest?.('.cm-vpill-page');
    if (!pill || pill.classList.contains('cm-vpill-ambiguous')) return;
    if (forEl === pill) { clearTimeout(hideTimer); return; }
    hide();
    forEl = pill;
    timer = setTimeout(() => show(pill), HOVER_DELAY_MS);
  });
  el.addEventListener('pointerout', (e) => {
    const pill = e.target.closest?.('.cm-vpill-page');
    if (!pill || pill !== forEl || pill.contains(e.relatedTarget) || pop?.contains(e.relatedTarget)) return;
    clearTimeout(timer);
    later();
  });
  el.addEventListener('pointerdown', hide, true);
  const doc = el.querySelector('.vault-ed-doc');
  let lastTop = doc?.scrollTop || 0;
  doc?.addEventListener('scroll', () => {
    if (Math.abs(doc.scrollTop - lastTop) < 1) return;
    lastTop = doc.scrollTop;
    if (!pop && forEl?.matches?.(':hover')) return;
    hide();
  }, { passive: true });
}

async function _qualifyLinks(ctl, name, path, btn, sources) {
  if (btn) btn.disabled = true;
  try {
    await ctl?.flush?.();
    const out = (await _api('/qualify', { method: 'POST', body: sources ? { name, path, sources } : { name, path } })).data || {};
    const n = (out.changed || []).length;
    ctl?.reopen?.();
    if (!n || !out.job) { _ui().showToast?.(`No [[${name}]] links to change`); return; }
    _ui().undoToastFor?.(`[[${name}]] now opens ${path.replace(/\.md$/i, '')} (${n} page${n === 1 ? '' : 's'})`, async () => {
        try {
          await _api('/undo', { method: 'POST', body: { job: out.job } });
          ctl?.reopen?.();
          _ui().showToast?.('Links put back');
        } catch (err) { _error(err.message || 'Undo failed'); }
      });
  } catch (err) {
    _error(err.message || 'Could not change the links');
  } finally {
    if (btn?.isConnected) btn.disabled = false;
  }
}

function _moveUndoToast(msg, undo) {
  _ui().undoToastFor?.(msg, async () => {
      try { await undo(); _ui().showToast?.('Move undone'); } catch (err) { _error(err.message || 'Undo failed'); }
    });
}

function _movedLinksToast(page, ctl, { outside = false } = {}) {
  const moved = Array.isArray(page?.moved_links) ? page.moved_links : [];
  if (!moved.length) return;
  const groups = [];
  for (const m of moved) {
    const g = groups.find(x => x.target.toLowerCase() === m.target.toLowerCase() && x.was === m.was);
    if (g) g.items.push(m); else groups.push({ target: m.target, was: m.was, now: m.now, items: [m] });
  }
  const short = (p) => String(p || '').replace(/\.md$/i, '');
  const line = (g) => {
    const n = g.items.length;
    return `${n} [[${g.target}]] link${n === 1 ? '' : 's'} now open${n === 1 ? 's' : ''} ${short(g.now)}`;
  };
  const shown = groups.slice(0, outside ? 3 : 1);
  const why = outside ? ' after a change outside Outis' : '';
  if (shown.length === 1) {
    const g = shown[0];
    _ui().showToast?.(`${line(g)}${why} (was ${short(g.was)})`, {
      duration: 10000, action: 'Point them back',
      onAction: () => _qualifyLinks(ctl, g.target, g.was, null, g.items.map(m => m.path)),
    });
    return;
  }
  _ui().showToast?.(`${shown.map(g => `${line(g)} (was ${short(g.was)})`).join('; ')}${why}`, {
    duration: 12000, action: 'Point them back',
    onAction: () => _qualifyGroups(ctl, shown),
  });
}

async function _qualifyGroups(ctl, groups) {
  const jobs = [];
  let pages = 0;
  try {
    await ctl?.flush?.();
    for (const g of groups) {
      const out = (await _api('/qualify', { method: 'POST', body: { name: g.target, path: g.was, sources: g.items.map(m => m.path) } })).data || {};
      if (out.job && (out.changed || []).length) { jobs.push(out.job); pages += out.changed.length; }
    }
  } catch (err) {
    _error(err.message || 'Could not change the links');
  }
  ctl?.reopen?.();
  if (!jobs.length) { _ui().showToast?.('No links to change'); return; }
  _ui().undoToastFor?.(`Links pointed back (${pages} page${pages === 1 ? '' : 's'})`, async () => {
      try {
        for (const job of jobs.slice().reverse()) await _api('/undo', { method: 'POST', body: { job } });
        ctl?.reopen?.();
        _ui().showToast?.('Links put back');
      } catch (err) { _error(err.message || 'Undo failed'); }
    });
}

async function _outsideMovesToast(ctl) {
  try {
    const data = (await _api('/moved-links/take', { method: 'POST' })).data || {};
    _movedLinksToast(data, ctl, { outside: true });
  } catch (_) { /* nothing to show */ }
}

async function _confirmName(title, path) {
  const names = await _loadNames(true);
  const low = String(title || '').trim().toLowerCase();
  if (!low) return true;
  const clash = (names.pages || []).filter(p => p.path !== path
    && (p.title.toLowerCase() === low || (p.aliases || []).some(a => String(a).toLowerCase() === low)));
  if (!clash.length) return true;
  const folder = path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '';
  const qualified = `${folder}/${title}`;
  const list = clash.slice(0, 4).map(p => `${p.path} (${p.kind || 'wiki page'})`).join(', ');
  const ok = await (window.styledConfirm || (async () => true))(
    `"${title}" is also the name of ${list}. A [[${title}]] link would be ambiguous: pick a distinct name, or link this page as [[${qualified}|${title}]].`,
    { title: 'Name already used', confirmText: 'Rename anyway', cancelText: 'Pick another name' });
  return ok === true;
}

const GRAPH_HEIGHT_KEY = 'outis-vault-graph-height';

async function _renderLocalGraph(side, ctl) {
  const host = side.querySelector('.vault-local-graph');
  if (!host) return;
  ctl.localGraph?.destroy();
  ctl.localGraph = null;
  if (!ctl.graphDepth || !ctl.page.id) { host.classList.add('hidden'); return; }
  host.classList.remove('hidden');
  let data;
  try { data = await vaultGraph.loadGraph(true); } catch (_) { host.innerHTML = errorHtml({ text: "Couldn't load the graph.", compact: true }); return; }
  if (!host.isConnected) return;
  const sub = vaultGraph.localView(data, ctl.page.id, ctl.graphDepth);
  if (sub.nodes.length <= 1) { host.innerHTML = emptyHtml({ text: 'No links yet', compact: true }); return; }
  { const h = Storage.getNum(GRAPH_HEIGHT_KEY, 0); if (h >= 140) host.style.height = h + 'px'; }
  if (!host._sizeWatch && typeof ResizeObserver !== 'undefined') {
    let t = 0;
    host._sizeWatch = new ResizeObserver(() => {
      clearTimeout(t);
      t = setTimeout(() => { if (host.offsetHeight >= 140) Storage.set(GRAPH_HEIGHT_KEY, String(host.offsetHeight)); }, 300);
    });
    host._sizeWatch.observe(host);
  }
  ctl.localGraph = vaultGraph.renderGraph(host, sub, { focusId: ctl.page.id, compact: true, glide: true, onOpen: (n) => ctl.openNode(n) });
  host._graph = ctl.localGraph;
}


/**
 * Open vault page. `where` = {path} or {id}.
 * opts: host (mount element), onTag(tag), onClose(changed), edit (edit mode over saved reading view).
 */
/** Split view only in the Library window, never on a phone. */
function _canSplit(host) { return !!host?.isConnected && host.classList.contains('lib-notebook') && !isPhone(); }
const SPLIT_KEY = 'outis-vault-split-ratio';
const SPLIT_MIN = 0.2;
const SPLIT_MAX = 0.8;
const SPLIT_STEP = 0.05;
function _splitRatio() {
  const r = Number(Storage.get(SPLIT_KEY));
  return r >= SPLIT_MIN && r <= SPLIT_MAX ? r : 0.5;
}
/** Divider between the two pages: drag (pointer) or arrow keys; the ratio is kept per browser. */
function _splitDivider(host) {
  const bar = document.createElement('div');
  bar.className = 'vault-split-divider';
  bar.setAttribute('role', 'separator');
  bar.setAttribute('aria-orientation', 'vertical');
  bar.setAttribute('aria-label', 'Resize the two pages');
  bar.tabIndex = 0;
  const set = (r, save = true) => {
    const v = clamp(r, SPLIT_MIN, SPLIT_MAX);
    host.style.setProperty('--vault-split', String(v));
    bar.setAttribute('aria-valuenow', String(Math.round(v * 100)));
    if (save) Storage.set(SPLIT_KEY, String(Math.round(v * 1000) / 1000));
    return v;
  };
  set(_splitRatio(), false);
  bar.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    bar.setPointerCapture?.(e.pointerId);
    bar.classList.add('dragging');
    const rect = host.getBoundingClientRect();
    const move = (ev) => set((ev.clientX - rect.left) / Math.max(1, rect.width), false);
    const up = (ev) => {
      bar.removeEventListener('pointermove', move);
      bar.removeEventListener('pointerup', up);
      bar.removeEventListener('pointercancel', up);
      bar.classList.remove('dragging');
      set((ev.clientX - rect.left) / Math.max(1, rect.width));
    };
    bar.addEventListener('pointermove', move);
    bar.addEventListener('pointerup', up);
    bar.addEventListener('pointercancel', up);
  });
  bar.addEventListener('keydown', (e) => {
    const cur = Number(host.style.getPropertyValue('--vault-split')) || 0.5;
    if (e.key === 'ArrowLeft') { e.preventDefault(); set(cur - SPLIT_STEP); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); set(cur + SPLIT_STEP); }
    else if (e.key === 'Home' || e.key === 'End') { e.preventDefault(); set(0.5); }
  });
  bar.addEventListener('dblclick', () => set(0.5));
  return bar;
}
function _splitPane(host) {
  if (!_canSplit(host)) return null;
  let box = host.querySelector(':scope > .vault-split-pane');
  if (!box) {
    box = document.createElement('div');
    box.className = 'vault-split-pane';
    host.append(_splitDivider(host), box);
  }
  host.classList.add('vault-split');
  return box;
}
function _dropSplitPane(box) {
  const host = box?.parentElement;
  box?.remove();
  host?.querySelector(':scope > .vault-split-divider')?.remove();
  host?.classList.remove('vault-split');
}
/** The side page (split view), or null. */
export function splitEditor() { return _split; }

export async function openVaultPage(where, opts = {}) {
  const split = !!opts.split;
  const pane = split ? _splitPane(opts.host) : (opts.host?.isConnected ? opts.host : null);
  if (!pane) return null;
  const slotCtl = () => (split ? _split : _current);
  const slotSeq = () => (split ? _splitSeq : _openSeq);
  const forceEdit = !!opts.edit;
  const rewriteDraft = opts.rewriteDraft || null;
  const navMove = !!opts._navMove;
  opts = { ...opts, edit: false, rewriteDraft: null, _navMove: false };
  const seq = split ? ++_splitSeq : ++_openSeq;
  if (slotCtl()) await slotCtl().close({ quiet: true, keepSplit: true });
  _forgetCaches();
  let page;
  if (where.draft) {
    const { folder, title } = where.draft;
    page = { draft: true, folder, title, path: `${folder}/${title}.md`, body: '', frontmatter: {}, links: [], tags: [] };
  } else try {
    const qs = where.path ? { path: where.path } : { id: where.id };
    page = (await _api('/page?' + new URLSearchParams(qs))).data;
  } catch (err) {
    if (seq === slotSeq()) _error(err.message || 'Could not open the page');
    if (split && !_split && seq === slotSeq()) _dropSplitPane(pane);
    return null;
  }
  const cm = await loadCM();
  await _loadNames(true);
  if (seq !== slotSeq() || !pane.isConnected) return null;
  if (slotCtl()) await slotCtl().close({ quiet: true, keepSplit: true });
  if (seq !== slotSeq()) return null;
  _fromPath = page.path || '';
  if (page.id && !page.draft) window.dispatchEvent(new CustomEvent('outis:vault-page-open', { detail: { id: page.id, path: page.path } }));

  const el = document.createElement('div');
  el.className = 'vault-editor';
  el.innerHTML = `
    <div class="vault-ed-head">
      ${split ? `<button type="button" class="vault-ed-back doc-action-icon-btn" title="${_esc(opts.backLabel || 'Back')}" aria-label="${_esc(opts.backLabel || 'Back')}">${ICON.close}</button>`
        : `<button type="button" class="vault-ed-back memory-toolbar-btn" title="${_esc(opts.backLabel || 'Back')}" aria-label="${_esc(opts.backLabel || 'Back')}">${ICON.back}<span>Back</span></button>`}
      <span class="vault-ed-hist" role="group" aria-label="Page history">
        <button type="button" class="vault-ed-hist-back doc-action-icon-btn" title="Previous page (Alt+Left)" aria-label="Previous page" disabled>${ICON.histBack}</button>
        <button type="button" class="vault-ed-hist-fwd doc-action-icon-btn" title="Next page (Alt+Right)" aria-label="Next page" disabled>${ICON.histFwd}</button>
      </span>
      <div class="vault-ed-names"><input type="text" class="vault-ed-title" aria-label="Page name" spellcheck="false" /><div class="vault-ed-path"></div></div>
      <span class="vault-ed-status" aria-live="polite"></span>
      <span class="vault-ed-count" title="Words in the page (in the selection when there is one) and reading time"></span>
      <div class="vault-ed-tools" role="toolbar" aria-label="Page tools">
        <button type="button" class="memory-toolbar-btn vault-ed-outline-toggle" title="Outline: jump to a heading" aria-label="Outline" aria-expanded="false">${ICON.outline}<span>Outline</span></button>
        <button type="button" class="memory-toolbar-btn vault-ed-read-toggle" title="Reading view (Ctrl+E)" aria-label="Reading view" aria-pressed="false">${ICON.read}<span>Read</span></button>
        <button type="button" class="memory-toolbar-btn vault-ed-star" title="Star this page (Starred in the wiki list)" aria-label="Star this page" aria-pressed="false">${ICON.star}<span>Star</span></button>
        <button type="button" class="memory-toolbar-btn vault-ed-side-toggle" title="Links and backlinks" aria-label="Links and backlinks">${ICON.side}<span>Links</span></button>
        <button type="button" class="memory-toolbar-btn vault-ed-history-toggle" title="Page history: versions, diff, Restore" aria-label="Page history">${HISTORY_ICON}<span>History</span></button>
        <button type="button" class="memory-toolbar-btn vault-ed-more" title="More page actions" aria-label="More page actions" aria-haspopup="menu" aria-expanded="false">${MORE_ICON}</button>
        <span class="vault-ed-more-src" hidden>
          <button type="button" class="vault-ed-source-toggle" title="Source mode: the raw Markdown, nothing drawn" aria-label="Source mode" aria-pressed="false">${ICON.source}<span>Source mode</span></button>
          <button type="button" class="vault-ed-image" title="Insert image or video from the Gallery" aria-label="Insert image or video">${WIKI_IMAGE_ICON}<span>Insert image or video</span></button>
          <button type="button" class="vault-ed-draw" title="Draw a picture and put it in the page (an SVG in its attachments folder; click it later to edit)" aria-label="Draw">${ICON.draw}<span>Draw</span></button>
          <button type="button" class="vault-ed-mindmap" title="The page's headings and lists as a mind map; click a node to go there" aria-label="Mind map">${ICON.mindmap}<span>Mind map</span></button>
          <button type="button" class="vault-ed-side-open" title="Open this page again to the side (Ctrl+click a link opens it there)" aria-label="Open to the side">${ICON.split}<span>Open to the side</span></button>
          <button type="button" class="vault-ed-insert-template" title="Insert a page template from Templates/ at the cursor ({{date}}, {{time}}, {{title}}, {{folder}} filled in)" aria-label="Insert template">${ICON.template}<span>Insert template</span></button>
          <button type="button" class="vault-ed-export" data-format="docx" title="Download this page as a Word file (links as text, images included)" aria-label="Export as Word">${ICON.download}<span>Export as Word (.docx)</span></button>
          <button type="button" class="vault-ed-export" data-format="pdf" title="Download this page as a PDF (made from the Word file)" aria-label="Export as PDF">${ICON.download}<span>Export as PDF</span></button>
          <button type="button" class="vault-ed-attach" title="Attach files to this page: documents, spreadsheets, data (csv, gpx, json...), archives, media" aria-label="Attach file">${fileIcon('x.zip')}<span>Attach file</span></button>
          <button type="button" class="vault-ed-review-chat-btn" title="Open a chat about this page: the agent asks what it inferred or doubts, adds what you know, then proposes a rewrite you see as a diff" aria-label="Review and rewrite with the agent">${icon('message-square-text', { size: 14 })}<span>Review and rewrite with the agent</span></button>
          <button type="button" class="vault-ed-tidy" title="Tidy around this page: an Organise run over it and the pages near it (links, merges, rewrites, folder), each change undoable" aria-label="Tidy around this page">${TIDY_ICON}<span>Tidy around this page</span></button>
          <button type="button" class="vault-ed-move" title="Move this page to another folder; links follow" aria-label="Move to folder">${ICON.move}<span>Move to folder</span></button>
          <button type="button" class="vault-ed-pull" title="Pull this page into a project: move it into the project's folder, or link it under Related" aria-label="Pull into project">${icon('briefcase', { size: 14 })}<span>Pull into project</span></button>
          <button type="button" class="vault-ed-delete" data-danger="" title="Move this page to Trash" aria-label="Move page to Trash">${ICON.trash}<span>Move to Trash</span></button>
        </span>
      </div>
    </div>
    <div class="vault-ed-banner hidden" role="alert"></div>
    <div class="vault-ed-review-chat" hidden></div>
    <div class="vault-ed-main">
      <div class="vault-ed-doc"><div class="vault-ed-props"></div><div class="vault-ed-cm"></div><div class="vault-ed-foot" hidden></div></div>
      <aside class="vault-ed-side" aria-label="Links"></aside>
      <div class="vault-ed-outline" role="navigation" aria-label="Outline" hidden></div>
    </div>`;
  pane.appendChild(el);
  pane.classList.add('vault-editing');
  if (split) el.classList.add('vault-ed-split');
  const frame = split ? null : pane.closest('.doclib-wiki-panel');
  frame?.classList.add('vault-page-open');
  const paneWidth = () => el.getBoundingClientRect().width || pane.getBoundingClientRect().width;
  const narrow = () => paneWidth() < VAULT_SIDE_DOCK_MIN;
  const sized = () => {
    const w = paneWidth();
    const drawer = w < VAULT_SIDE_DOCK_MIN;
    // Docked pane turning into a drawer closes, so a narrower window never covers the text.
    if (drawer && !el.classList.contains('vault-side-drawer') && el.isConnected) el.classList.remove('vault-side-open');
    el.classList.toggle('vault-side-drawer', drawer);
    el.classList.toggle('vault-ed-compact', w < VAULT_TOOLS_LABEL_MIN);
    el.classList.toggle('vault-ed-narrow', w < VAULT_TOOLS_MENU_MIN);
  };
  const sizeObs = typeof ResizeObserver === 'function' ? new ResizeObserver(sized) : null;
  sized();
  sizeObs?.observe(pane);
  sizeObs?.observe(el);
  let sideOpen = !narrow();
  { const s = Storage.get('outis-vault-side'); if (s && !narrow()) sideOpen = s === '1'; }
  el.classList.toggle('vault-side-open', sideOpen);

  const titleIn = el.querySelector('.vault-ed-title');
  const status = el.querySelector('.vault-ed-status');
  const pathEl = el.querySelector('.vault-ed-path');
  const banner = el.querySelector('.vault-ed-banner');
  const propsHost = el.querySelector('.vault-ed-props');
  const sideHost = el.querySelector('.vault-ed-side');
  const footHost = el.querySelector('.vault-ed-foot');
  const docEl = el.querySelector('.vault-ed-doc');

  let timer = null;
  let cursorShown = forceEdit || !String(page.body || '').trim();
  let saving = null;
  let conflict = null;
  let changed = false;
  const dirtySet = {};
  const dirtyRemove = new Set();
  let fmText = null;
  let bodyDirty = false;
  let holdDraft = false;

  const readOnly = !!page.mirror || !!page.manual || !!page.builtin_skill;
  let graphDepth = Number(Storage.get('outis-vault-graph-depth') || 0) || 0;
  const ctl = {
    page,
    fm: { ...(page.frontmatter || {}) },
    hash: page.hash,
    el,
    footHost,
    readOnly,
    graphDepth,
    localGraph: null,
    openNode(n) {
      if (n.kind === 'unresolved') openLink({ target: n.title, heading: '' });
      else if (n.path) openVaultPage({ path: n.path }, opts);
    },
    setProp(key, value) { ctl.fm[key] = value; dirtySet[key] = value; dirtyRemove.delete(key); _renderCard(ctl); schedule(); },
    removeProp(key) { delete ctl.fm[key]; delete dirtySet[key]; dirtyRemove.add(key); _renderProps(propsHost, ctl); schedule(); },
    propsOpen: false,
    srcOpen: false,
    propsDirty: () => Object.keys(dirtySet).length > 0 || dirtyRemove.size > 0 || fmText !== null,
    sourceFmDirty: () => fmText !== null,
    setSourceFm(text) { fmText = text; schedule(); },
    openLink: (link) => openLink(link),
    async filterTag(tag) {
      await ctl.close();
      if (opts.onTag) opts.onTag(tag);
      else window.libraryModule?.filterTag?.(tag);
    },
    // `stay` (Back / Escape): failed save or open conflict keeps editor; returns false.
    async close({ quiet = false, stay = false, keepSplit = false } = {}) {
      clearTimeout(timer);
      const pending = () => !readOnly && (bodyDirty || Object.keys(dirtySet).length || dirtyRemove.size || fmText !== null);
      if (stay && holdDraft) { banner.querySelector('[data-draft="save"]')?.focus(); return false; }
      if (!conflict && !holdDraft && pending()) await save();
      if (saving) await saving;
      if (stay && pending() && !holdDraft) return false;
      ctl.localGraph?.destroy();
      ctl.hideHover?.();
      sizeObs?.disconnect();
      view.destroy();
      el.remove();
      pane.classList.remove('vault-editing');
      frame?.classList.remove('vault-page-open');
      if (_current === ctl) _current = null;
      if (_split === ctl) { _split = null; if (!keepSplit) _dropSplitPane(pane); }
      if (!split && !keepSplit && _split) await _split.close({ quiet: true });
      if (!quiet && opts.onClose) opts.onClose(changed);
    },
    get view() { return view; },
  };

  ctl.reopen = () => openVaultPage({ path: ctl.page.path }, opts);
  const setStatus = (t) => { status.textContent = t; };
  let shownPath = page.path;
  const showPage = () => {
    if (shownPath && ctl.page.path && shownPath !== ctl.page.path && !ctl.page.draft) navRename(pane, shownPath, ctl.page.path);
    shownPath = ctl.page.path;
    titleIn.value = ctl.page.title;
    pathEl.textContent = ctl.page.path;
    pathEl.title = ctl.page.path;
    _renderProps(propsHost, ctl);
    _renderSide(sideHost, ctl);
  };

  async function save(force_over) {
    if (saving) { await saving; }
    clearTimeout(timer);
    const set = { ...dirtySet };
    const remove = [...dirtyRemove];
    const srcText = fmText;
    const body = view.state.doc.toString();
    const sideBefore = _sideKey(ctl.page);
    const run = (async () => {
      setStatus('Saving…');
      try {
        if (ctl.page.draft) { await createDraft(body, set); return; }
        const put = { path: ctl.page.path, hash: ctl.hash, body, set, remove, force_over };
        if (srcText !== null) Object.assign(put, { frontmatter_text: srcText, shown_keys: ctl._srcShown || [] });
        const { status: code, data } = await _api('/page', { method: 'PUT', body: put });
        if (code === 409) {
          showConflict(data && data.disk, body, set);
          setStatus('Not saved');
          return;
        }
        ctl.page = data;
        ctl.hash = data.hash;
        changed = true;
        forgetQueries();
        if (srcText !== null) {
          if (fmText === srcText) fmText = null;
          ctl.fm = { ...(data.frontmatter || {}), ...dirtySet };
          for (const k of dirtyRemove) delete ctl.fm[k];
          _renderCard(ctl);
          if (ctl._propHosts && !ctl.readOnly) _renderPropsTable(ctl._propHosts.tableHost, ctl);
        }
        view.dispatch({ effects: mocSums.setFx.of(mocSums.of(data)) });
        for (const k of Object.keys(set)) if (dirtySet[k] === set[k]) delete dirtySet[k];
        for (const k of remove) dirtyRemove.delete(k);
        if (view.state.doc.toString() === body) bodyDirty = false;
        setStatus('Saved');
        window.dispatchEvent(new CustomEvent('outis:vault-page-saved', { detail: { id: data.id, path: data.path, type: data.frontmatter?.type || '' } }));
        pathEl.textContent = data.path;
        pathEl.title = data.path;
        _renderSource(ctl);
        if (_sideKey(data) !== sideBefore) _renderSide(sideHost, ctl);
        _loadNames(true).then(() => view.dispatch({}));
        _tags = null;
        _embedCache.clear();
      } catch (err) {
        setStatus('Not saved');
        _error(errorText(err, 'Save failed'));
      }
    })();
    saving = run;
    await run;
    saving = null;
  }

  async function createDraft(body, set) {
    const data = (await _api('/page', { method: 'POST', body: { folder: ctl.page.folder, title: ctl.page.title, body, set } })).data;
    ctl.page = data;
    ctl.hash = data.hash;
    changed = true;
    for (const k of Object.keys(set)) if (dirtySet[k] === set[k]) delete dirtySet[k];
    if (view.state.doc.toString() === body) bodyDirty = false;
    setStatus('Saved');
    el.classList.remove('vault-ed-draft');
    el.querySelectorAll('.vault-ed-tidy, .vault-ed-move, .vault-ed-delete').forEach((b) => { b.hidden = false; });
    ctl.syncMore?.();
    showPage();
    _loadNames(true).then(() => view.dispatch({}));
    _movedLinksToast(data, ctl);
  }

  function schedule() {
    if (conflict || readOnly || holdDraft) return;
    setStatus('Editing…');
    clearTimeout(timer);
    timer = setTimeout(() => save(), SAVE_DELAY_MS);
  }

  function showConflict(disk, mine, set) {
    conflict = { disk, mine, set };
    banner.classList.remove('hidden');
    banner.innerHTML = `<span>This page changed on disk (another device or app) since you opened it. Nothing was overwritten.</span>
      <span class="vault-ed-banner-actions">
        <button type="button" class="confirm-btn confirm-btn-primary" data-act="mine">Keep mine</button>
        <button type="button" class="confirm-btn confirm-btn-secondary" data-act="disk">Take disk</button>
        <button type="button" class="confirm-btn confirm-btn-secondary" data-act="both">Open both</button>
      </span>`;
  }
  function clearConflict() {
    conflict = null;
    banner.classList.add('hidden');
    banner.innerHTML = '';
  }
  function loadDisk(disk) {
    ctl.hash = disk.hash;
    ctl.fm = { ...(disk.frontmatter || {}) };
    for (const k of Object.keys(dirtySet)) delete dirtySet[k];
    dirtyRemove.clear();
    fmText = null;
    view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: disk.body || '' }, annotations: cm.Transaction.addToHistory.of(false) });
    bodyDirty = false;
    _renderProps(propsHost, ctl);
  }
  banner.addEventListener('click', async (e) => {
    const btn = e.target.closest('button[data-act]');
    if (!btn || !conflict) return;
    const { disk, mine, set } = conflict;
    if (btn.dataset.act === 'mine') {
      clearConflict();
      await save(disk.hash);
    } else if (btn.dataset.act === 'disk') {
      clearConflict();
      loadDisk(disk);
      setStatus('Loaded from disk');
    } else if (btn.dataset.act === 'both') {
      try {
        const copy = (await _api('/page/copy', { method: 'POST', body: { path: ctl.page.path, body: mine, set } })).data;
        clearConflict();
        loadDisk(disk);
        changed = true;
        banner.classList.remove('hidden');
        banner.innerHTML = `<span>Your version is saved as <a href="#" class="vault-ed-open-copy">${_esc(copy.title)}</a>; this page shows the disk version.</span>
          <span class="vault-ed-banner-actions"><button type="button" class="confirm-btn confirm-btn-secondary" data-close>OK</button></span>`;
        banner.querySelector('.vault-ed-open-copy').addEventListener('click', (ev) => { ev.preventDefault(); openVaultPage({ path: copy.path }, opts); });
        banner.querySelector('[data-close]').addEventListener('click', () => { banner.classList.add('hidden'); banner.innerHTML = ''; });
      } catch (err) {
        _error(err.message || 'Could not save a copy');
      }
    }
  });

  function _sourceDocId(target) {
    const fm = ctl.fm || ctl.page?.frontmatter || {};
    const id = typeof fm.document === 'string' ? fm.document : '';
    const low = String(target || '').trim().toLowerCase();
    if (!id || fm.source !== 'document' || !low.startsWith('doc:')) return '';
    const want = low.slice(4).trim();
    const byId = (_names?.docs || []).find(d => d.id === id);
    const byTitle = (_names?.docs || []).find(d => d.title.toLowerCase() === want);
    return (!byTitle || (byId && byId.title.toLowerCase() === want)) ? id : '';
  }

  async function openLink({ target, heading, anchor = null, path = '', line = 0, side = false }) {
    if (!String(target || '').trim() && !path) {
      if (heading && !ctl.scrollToHeading?.(heading)) _ui().showToast?.(`No heading "${heading}" on this page`);
      return;
    }
    const res = _resolve(target);
    if (res.kind === 'page' && res.matches && anchor && !path) {
      openLinkPicker(anchor, res.matches, (m) => openLink({ target, heading, path: m.path }), { focus: true });
      return;
    }
    if (path) res.path = path;
    if (res.kind === 'page') {
      const toSide = split || (side && _canSplit(pane));
      const got = await openVaultPage({ path: res.path }, toSide ? { ...opts, split: true, host: split ? opts.host : pane, backLabel: 'Close the side page' } : opts);
      if (heading && got) got.scrollToHeading(heading);
      if (line && got) got.scrollToLine?.(line);
    } else if (res.kind === 'doc' || (res.kind === 'unresolved' && _sourceDocId(target))) {
      const id = _sourceDocId(target) || res.id;
      try {
        if (!window.libraryModule?.openDocument?.(id)) await window.documentModule?.loadDocument?.(id);
      } catch (_) { _error('Could not open the document'); }
    } else if (res.kind === 'entity') {
      window.dispatchEvent(new CustomEvent('outis:open-entity', { detail: { id: res.id } }));
    } else if (res.kind === 'file') {
      const data = await _fetchEmbed(target);
      if (data && data.url && openWithViewer(data.path || target, { heading, onOpenPage: (p) => openVaultPage({ path: p }, opts) })) return;
      if (data && data.url && !isInlineFile(data.path || target)) openFilePreview(data.path, { onOpenPage: (p) => openVaultPage({ path: p }, opts) });
      else if (data && data.url) window.open(data.url, '_blank', 'noopener');
      else _error(data && data.kind === 'file' ? `${target} can't be shown in the browser` : `${target} is not in the wiki`);
    } else {
      const folder = ctl.page.folder || INBOX_FOLDER;
      await openVaultPage({ draft: { folder, title: target } }, opts);
    }
  }

  let reading = !readOnly && !forceEdit && Storage.getBool('outis-vault-reading');
  const editComp = new cm.Compartment();
  let sourceMode = !readOnly && !reading && Storage.getBool('outis-vault-source');
  ctl.sourceMode = sourceMode;
  const previewComp = new cm.Compartment();
  const mocSums = _mocSummaries(cm, (link) => openLink(link));
  const editExt = () => ((readOnly || reading) ? [cm.EditorState.readOnly.of(true), cm.EditorView.editable.of(false)] : []);
  let pasteChip = null;
  const previewExt = [
    livePreview(cm, {
      ...WIKI_DRAW, tags: true, unconfirmed: UNCONFIRMED_RE, openDoc: openDocAt,
      openLink, readOnly, reading: () => reading, title: () => ctl.page.title || '', cursorShown: () => cursorShown,
      drawQuery: (box, src) => drawQueryBlock(box, src, {
        readOnly: !!readOnly,
        openPath: (path, line, { side = false } = {}) => openLink({ target: _pathTitle(path), heading: '', path, line, side }),
      }),
      openHash: (e, href) => {
        const a = document.createElement('a');
        a.setAttribute('href', href);
        import('../chat/render/links.js').then(m => m._activateEntityAnchor(e, a)).catch(() => _error('Could not open the link'));
      },
    }),
    mocSums.field,
  ];
  function histGo(dir) {
    if (!navState(pane)[dir < 0 ? 'back' : 'forward']) return false;
    const path = navStep(pane, dir);
    if (path) openVaultPage({ path }, { ...opts, _navMove: true });
    return !!path;
  }
  const extensions = [
    cm.history(),
    cm.drawSelection(),
    cm.highlightActiveLine(),
    cm.EditorView.lineWrapping,
    cm.markdown({ base: cm.markdownLanguage, extensions: [cm.GFM], addKeymap: false }),
    cm.closeBrackets(),
    _completions(cm, {
      insertTemplate: () => el.querySelector('.vault-ed-cm')._vaultInsertTemplate?.(),
      startCompletion: (v) => cm.startCompletion?.(v),
    }),
    cm.highlightSelectionMatches(),
    cm.search({ top: true }),
    cm.keymap.of([
      { key: 'Alt-ArrowLeft', run: () => histGo(-1) },
      { key: 'Alt-ArrowRight', run: () => histGo(1) },
      ...cm.closeBracketsKeymap, ...cm.completionKeymap,
      ...tableKeys(),
      ...(cm.markdownKeymap || []),
      { key: 'Mod-b', run: (v) => (readOnly || reading ? false : runMark(cm, v, MARKS.bold)) },
      { key: 'Mod-i', run: (v) => (readOnly || reading ? false : runMark(cm, v, MARKS.italic)) },
      ...cm.searchKeymap,
      ...cm.historyKeymap, ...cm.defaultKeymap, cm.indentWithTab,
      { key: 'Mod-s', run: () => { save(); return true; } },
      { key: 'Mod-e', run: () => { setReading(true); return true; } },
      { key: 'Mod-Alt-[', run: (v) => foldAllHeadings(cm, v) },
      { key: 'Mod-Alt-]', run: (v) => unfoldAllFolds(cm, v) },
    ]),
    liveTheme(cm),
    foldArrows(cm),
    previewComp.of(sourceMode ? [] : previewExt),
    cm.EditorView.contentAttributes.of({ spellcheck: 'true', autocorrect: 'on', autocapitalize: 'sentences' }),
    editComp.of(editExt()),
    cm.EditorView.updateListener.of((u) => {
      if (u.docChanged) { bodyDirty = true; schedule(); }
      if (u.docChanged || u.selectionSet) countSoon();
      if (u.selectionSet || u.docChanged) ctl.bubble?.update();
      if (u.docChanged && pasteChip && !u.transactions.some(t => t.isUserEvent('input.paste'))) dropPasteChip();
      if (u.selectionSet && u.view.hasFocus) ctl.lastCursor = u.state.selection.main.head;
    }),
  ];
  const view = new cm.EditorView({
    state: cm.EditorState.create({ doc: page.body || '', extensions }),
    parent: el.querySelector('.vault-ed-cm'),
  });
  const wake = () => {
    if (cursorShown) return;
    cursorShown = true;
    el.classList.remove('vault-ed-asleep');
    view.dispatch({ selection: view.state.selection });
  };
  el.classList.toggle('vault-ed-asleep', !cursorShown);
  view.dom.addEventListener('keydown', wake, true);
  view.dom.addEventListener('pointerdown', wake, true);
  if (mocSums.of(page)) view.dispatch({ effects: mocSums.setFx.of(mocSums.of(page)) });
  const readBtn = el.querySelector('.vault-ed-read-toggle');
  function setReading(on) {
    if (readOnly) return;
    on = !!on;
    const top = docEl.getBoundingClientRect().top;
    const y = Math.max(0, top - view.dom.getBoundingClientRect().top);
    const blk = view.lineBlockAtHeight(y);
    const off = y - blk.top;
    reading = on;
    if (on && sourceMode) setSource(false, { keepFocus: true });
    if (on) view.contentDOM.blur();
    view.dispatch({ effects: editComp.reconfigure(editExt()) });
    el.classList.toggle('vault-ed-reading', on);
    if (titleIn) titleIn.readOnly = on;
    readBtn?.setAttribute('aria-pressed', on ? 'true' : 'false');
    if (readBtn) readBtn.title = on ? 'Edit (Ctrl+E)' : 'Reading view (Ctrl+E)';
    const readLabel = readBtn?.querySelector('span');
    if (readLabel) readLabel.textContent = on ? 'Edit' : 'Read';
    Storage.setBool('outis-vault-reading', on);
    view.requestMeasure({
      read: () => view.lineBlockAt(Math.min(blk.from, view.state.doc.length)).top,
      write: (t) => {
        const now = Math.max(0, docEl.getBoundingClientRect().top - view.dom.getBoundingClientRect().top);
        docEl.scrollTop += (t + off) - now;
      },
    });
    const pos = Math.min(blk.from, view.state.doc.length);
    const settle = () => {
      const c = view.coordsAtPos(pos, 1);
      if (c) docEl.scrollTop += (c.top - docEl.getBoundingClientRect().top) + off;
    };
    requestAnimationFrame(() => requestAnimationFrame(settle));
    if (!on) view.focus();
  }
  ctl.setReading = setReading;
  ctl.isReading = () => reading;
  if (readOnly) readBtn?.remove();
  else {
    el.classList.toggle('vault-ed-reading', reading);
    if (titleIn) titleIn.readOnly = reading;
    readBtn.setAttribute('aria-pressed', reading ? 'true' : 'false');
    if (reading) { readBtn.title = 'Edit (Ctrl+E)'; readBtn.querySelector('span').textContent = 'Edit'; }
    readBtn.addEventListener('click', () => setReading(!reading));
  }
  const srcBtn = el.querySelector('.vault-ed-source-toggle');
  function setSource(on, { keepFocus = false } = {}) {
    if (readOnly) return;
    on = !!on;
    if (on && reading) setReading(false);
    sourceMode = on;
    ctl.sourceMode = on;
    view.dispatch({ effects: previewComp.reconfigure(on ? [] : previewExt) });
    if (!on && mocSums.of(ctl.page)) view.dispatch({ effects: mocSums.setFx.of(mocSums.of(ctl.page)) });
    el.classList.toggle('vault-ed-source', on);
    srcBtn?.setAttribute('aria-pressed', on ? 'true' : 'false');
    if (srcBtn) srcBtn.title = on ? 'Live preview: draw the Markdown again' : 'Source mode: the raw Markdown, nothing drawn';
    const srcLabel = srcBtn?.querySelector('span');
    if (srcLabel) srcLabel.textContent = on ? 'Live preview' : 'Source mode';
    Storage.setBool('outis-vault-source', on);
    _renderProps(propsHost, ctl);
    if (!keepFocus) view.focus();
  }
  ctl.setSource = setSource;
  ctl.isSource = () => sourceMode;
  if (readOnly) srcBtn?.remove();
  else {
    el.classList.toggle('vault-ed-source', sourceMode);
    srcBtn?.setAttribute('aria-pressed', sourceMode ? 'true' : 'false');
    if (sourceMode && srcBtn) srcBtn.querySelector('span').textContent = 'Live preview';
    srcBtn?.addEventListener('click', () => setSource(!sourceMode));
  }

  const starBtn = el.querySelector('.vault-ed-star');
  const syncStar = () => {
    if (!starBtn) return;
    const on = isStarred(ctl.page.id);
    starBtn.hidden = !ctl.page.id || !!ctl.page.draft;
    starBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
    starBtn.classList.toggle('active', on);
    starBtn.querySelector('svg')?.replaceWith(document.createRange().createContextualFragment(on ? ICON.starOn : ICON.star));
    starBtn.title = on ? 'Unstar this page' : 'Star this page (Starred in the wiki list)';
    starBtn.querySelector('span').textContent = on ? 'Starred' : 'Star';
  };
  ctl.syncStar = syncStar;
  syncStar();
  starredIds().then(() => { if (view.dom.isConnected) syncStar(); }).catch(() => {});
  starBtn?.addEventListener('click', async () => {
    try { await setStarred(ctl.page.id, !isStarred(ctl.page.id)); } catch (err) { _error(errorText(err, 'Could not save the star')); }
    syncStar();
  });

  const histBack = el.querySelector('.vault-ed-hist-back');
  const histFwd = el.querySelector('.vault-ed-hist-fwd');
  const syncHist = () => {
    const st = navState(pane);
    histBack.disabled = !st.back;
    histFwd.disabled = !st.forward;
    el.querySelector('.vault-ed-hist').hidden = !st.back && !st.forward;
  };
  histBack.addEventListener('click', () => histGo(-1));
  histFwd.addEventListener('click', () => histGo(1));
  el.addEventListener('keydown', (e) => {
    if (!e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.defaultPrevented) return;
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    if (e.target.closest?.('input, textarea, select')) return;
    if (histGo(e.key === 'ArrowLeft' ? -1 : 1)) e.preventDefault();
  });

  const countEl = el.querySelector('.vault-ed-count');
  let countFrame = 0;
  function countSoon() {
    if (countFrame) return;
    countFrame = requestAnimationFrame(() => {
      countFrame = 0;
      if (!view.dom.isConnected) return;
      const sel = view.state.selection.ranges.map(r => view.state.sliceDoc(r.from, r.to)).join('\n');
      countEl.textContent = wordStats(view.state.doc.toString(), sel.trim() ? sel : '').label;
    });
  }
  countSoon();

  // Text at the cursor (or the end when the page was never clicked): side pane Link buttons, templates.
  ctl.insertText = (text, { line = false } = {}) => {
    const doc = view.state.doc;
    const at = Math.min(ctl.lastCursor ?? doc.length, doc.length);
    const before = doc.sliceString(Math.max(0, at - 1), at);
    const ins = (line && at > 0 && before !== '\n' ? '\n' : (!line && at > 0 && !/\s/.test(before) ? ' ' : '')) + text;
    view.dispatch({ changes: { from: at, insert: ins }, selection: { anchor: at + ins.length }, userEvent: 'input' });
    ctl.lastCursor = at + ins.length;
  };
  ctl.insertLink = (name) => ctl.insertText(`[[${name}]]`);

  const tplBtn = el.querySelector('.vault-ed-insert-template');
  if (readOnly) tplBtn?.remove();
  const insertTemplate = async (anchor) => {
    let items = [];
    try { items = ((await _api('/page-templates')).data || {}).items || []; } catch (err) { _error(errorText(err, 'Could not list the templates')); return; }
    if (!items.length) { _ui().showToast?.('No templates yet: add a page to the Templates folder ({{date}}, {{time}}, {{title}}, {{folder}} are filled in).'); return; }
    const r = (anchor || moreBtn).getBoundingClientRect();
    openContextMenu(items.map(t => ({ label: t.title, icon: ICON.template, action: async () => {
      try {
        const got = (await _api('/page-template?' + new URLSearchParams({ path: t.path, title: ctl.page.title || '', folder: ctl.page.folder || '' }))).data;
        if (!view.dom.isConnected) return;
        if (reading) setReading(false);
        ctl.insertText(String(got.body || '').replace(/\n+$/, '') + '\n', { line: true });
        for (const [k, v] of Object.entries(got.frontmatter || {})) if (!(k in ctl.fm)) ctl.setProp(k, v);
      } catch (err) { _error(errorText(err, 'Could not insert the template')); }
    } })), { x: r.left, y: r.bottom + 4 });
  };
  tplBtn?.addEventListener('click', () => insertTemplate(tplBtn));

  el.querySelectorAll('.vault-ed-export').forEach((btn) => btn.addEventListener('click', async () => {
    if (ctl.page.draft) { _ui().showToast?.('Save the page first'); return; }
    const fmt = btn.dataset.format;
    setStatus(fmt === 'pdf' ? 'Making the PDF…' : 'Making the Word file…');
    try {
      await ctl.flush?.();
      const res = await fetch(`${API}/page/export?` + new URLSearchParams({ path: ctl.page.path, format: fmt }), { credentials: 'same-origin' });
      if (!res.ok) {
        let msg = 'Export failed';
        try { msg = (await res.json()).detail || msg; } catch (_) { /* not JSON */ }
        throw new Error(msg);
      }
      const blob = await res.blob();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `${ctl.page.title || 'page'}.${fmt}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
      setStatus('Exported');
    } catch (err) {
      setStatus('');
      _error(errorText(err, 'Export failed'));
    }
  }));
  if (readOnly) el.querySelectorAll('.vault-ed-export').forEach(b => { if (ctl.page.mirror) b.remove(); });

  const copyBlockLink = async () => {
    const line = view.state.doc.lineAt(view.state.selection.main.head);
    if (!line.text.trim()) { _ui().showToast?.('Put the cursor on a line with text first'); return; }
    let id = (_BLOCK_END.exec(line.text) || [])[1];
    if (!id) {
      if (readOnly || reading) { _ui().showToast?.('This line has no block id yet; open it for editing first'); return; }
      id = Math.random().toString(36).slice(2, 8).padEnd(6, '0');
      view.dispatch({ changes: { from: line.to, insert: ` ^${id}` }, userEvent: 'input' });
    }
    const link = `[[${ctl.page.title}#^${id}]]`;
    try { await navigator.clipboard.writeText(link); _ui().showToast?.(`Copied ${link}`); } catch (_) { _ui().showToast?.(link); }
  };
  el.querySelector('.vault-ed-cm')._vaultCopyBlockLink = copyBlockLink;

  const extractToPage = async () => {
    if (readOnly || ctl.page.draft) return;
    if (reading) setReading(false);
    const st = view.state;
    const sel = st.selection.main;
    let from = sel.from;
    let to = sel.to;
    let name = '';
    if (sel.empty) {
      const heads = pageHeadings(st.doc.toString());
      const h = [...heads].reverse().find(x => x.pos <= sel.head);
      if (!h) { _ui().showToast?.('Select some text, or put the cursor under a heading, first'); return; }
      const next = heads.find(x => x.pos > h.pos && x.level <= h.level);
      from = h.pos;
      to = next ? next.pos : st.doc.length;
      name = h.text;
    }
    const title = await window.styledPrompt?.('Name of the new page', { defaultValue: name, title: 'Extract to a new page' });
    if (!title || !String(title).trim()) { view.focus(); return; }
    try {
      await ctl.flush();
      if (conflict) return;
      const { status: code, data } = await _api('/page/extract', { method: 'POST',
        body: { path: ctl.page.path, hash: ctl.hash, start: from, end: to, text: st.sliceDoc(from, to),
                title: String(title).trim() } });
      if (code === 409) { showConflict(data && data.disk, view.state.doc.toString(), {}); return; }
      ctl.page = data.page;
      loadDisk(data.page);
      changed = true;
      _loadNames(true).then(() => view.dispatch({}));
      _ui().undoToastFor?.(`Moved to ${data.created.title}`, async () => {
        try { await _api('/undo', { method: 'POST', body: { job: data.job } }); } catch (err) { _error(errorText(err, 'Undo failed')); }
        ctl.reopen();
      });
    } catch (err) { _error(errorText(err, 'Could not extract to a new page')); }
  };
  ctl.extractToPage = extractToPage;

  const foldCallouts = (open) => {
    el.querySelectorAll('.vault-ed-cm details.cm-vcallout').forEach((d) => { d.open = open; });
  };
  const foldHeadings = (open) => (open ? unfoldAllFolds(cm, view) : foldAllHeadings(cm, view));
  ctl.foldHeadings = foldHeadings;

  const mindBtn = el.querySelector('.vault-ed-mindmap');
  const showMindMap = async () => {
    try {
      const m = await import('./mindMap.js');
      m.openMindMap({ title: ctl.page.title || '', body: view.state.doc.toString(),
        onJump: (pos) => { view.dispatch({ selection: { anchor: Math.min(pos, view.state.doc.length) } }); _scrollDocTo(docEl, view, pos); } });
    } catch (err) { _error(errorText(err, 'Could not draw the mind map')); }
  };
  mindBtn?.addEventListener('click', showMindMap);

  const drawBtn = el.querySelector('.vault-ed-draw');
  const insertDrawing = async () => {
    if (readOnly) return;
    try {
      const m = await import('./drawPad.js');
      const out = await m.openDrawPad({ page: ctl.page.draft ? '' : ctl.page.path });
      if (!out || !view.dom.isConnected) return;
      if (reading) setReading(false);
      ctl.insertText(out.embed + '\n', { line: true });
    } catch (err) { _error(errorText(err, 'Could not open the draw pad')); }
  };
  if (readOnly) drawBtn?.remove();
  else drawBtn?.addEventListener('click', insertDrawing);
  el._vaultEditDrawing = async (path, svgText, img) => {
    if (readOnly) { _ui().showToast?.('This page is read-only'); return; }
    try {
      const m = await import('./drawPad.js');
      const out = await m.openDrawPad({ page: ctl.page.path, path, svgText });
      if (!out) return;
      _embedCache.clear();
      el.querySelectorAll('.cm-vembed img').forEach((im) => {
        if (im === img || (im.src || '').includes(encodeURIComponent(out.path))) im.src = `/api/vault/file?path=${encodeURIComponent(out.path)}&v=${Date.now()}`;
      });
    } catch (err) { _error(errorText(err, 'Could not open the draw pad')); }
  };

  const sideOpenBtn = el.querySelector('.vault-ed-side-open');
  const openSide = () => openLink({ target: ctl.page.title || '', heading: '', path: ctl.page.path, side: true });
  if (split || !_canSplit(pane)) sideOpenBtn?.remove();
  else sideOpenBtn?.addEventListener('click', () => { if (!ctl.page.draft) openSide(); });

  if (!readOnly) {
    const bubble = mountSelectionBubble(view, el, {
      cm,
      isEditable: () => !reading && !readOnly,
      askUrl: () => window.styledPrompt?.('Web address for the selected text', { defaultValue: 'https://', title: 'Link' }),
      askAgent: (from, to) => {
        const source = view.state.sliceDoc(from, to);
        openAgentEdit({
          kind: 'text', source, title: ctl.page.title || '',
          context: contextAround(view.state.doc.toString(), from, to),
          apply: async (proposal) => {
            const at = view.state.sliceDoc(from, to) === source ? from : view.state.doc.toString().indexOf(source);
            if (at < 0) throw new Error('The selected text changed meanwhile');
            view.dispatch({ changes: { from: at, to: at + source.length, insert: proposal }, userEvent: 'input' });
            return () => {
              const now = view.state.sliceDoc(at, at + proposal.length) === proposal ? at : view.state.doc.toString().indexOf(proposal);
              if (now < 0) throw new Error('The text changed meanwhile');
              view.dispatch({ changes: { from: now, to: now + proposal.length, insert: source }, userEvent: 'input' });
            };
          },
        });
      },
    });
    ctl.bubble = bubble;
  }

  const commands = () => pageCommandList({
    view, cm, readOnly,
    reading: () => reading, source: () => sourceMode,
    setReading: (on) => setReading(on), setSource: (on) => setSource(on),
    insertTemplate: () => insertTemplate(null), copyBlockLink, extract: extractToPage,
    outline: () => el.querySelector('.vault-ed-outline-toggle')?.click(),
    star: () => el.querySelector('.vault-ed-star')?.click(),
    exportAs: (fmt) => el.querySelector(`.vault-ed-export[data-format="${fmt}"]`)?.click(),
    foldCallouts, foldHeadings,
    mindMap: showMindMap, draw: readOnly ? null : insertDrawing,
    openSide: !split && _canSplit(pane) && !ctl.page.draft ? openSide : null,
  });
  ctl.commands = commands;
  setPageCommands(commands, () => view.dom.isConnected);
  if (!readOnly) el.querySelector('.vault-ed-cm')._vaultInsertTemplate = () => insertTemplate(null);

  function dropPasteChip() { pasteChip?.el.remove(); pasteChip = null; }
  ctl.dropPasteChip = dropPasteChip;
  const showPasteChip = (from, url) => {
    dropPasteChip();
    const box = document.createElement('div');
    box.className = 'vault-paste-chip';
    box.setAttribute('role', 'group');
    box.setAttribute('aria-label', 'Pasted link');
    box.innerHTML = `<button type="button" class="doclib-chip vault-paste-title" title="Read the page and write the link as [title](url)">${ICON.link}<span>Use page title</span></button><button type="button" class="vault-paste-close doc-action-icon-btn" title="Keep the bare link" aria-label="Keep the bare link">${CLOSE_ICON}</button>`;
    el.appendChild(box);
    pasteChip = { el: box, from, url };
    const c = view.coordsAtPos(from + url.length);
    if (c) {
      box.style.left = clampLeft(c.left, box.offsetWidth) + 'px';
      box.style.top = clampTop(c.bottom + 4, box.offsetHeight) + 'px';
    }
    box.querySelector('.vault-paste-close').addEventListener('click', () => { dropPasteChip(); view.focus(); });
    box.querySelector('.vault-paste-title').addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.querySelector('span').textContent = 'Reading the page…';
      try {
        const got = await apiJson('/api/vault/link-title?' + new URLSearchParams({ url }), { fallback: 'Could not read the page title' });
        const doc = view.state.doc.toString();
        const at = doc.slice(from, from + url.length) === url ? from : doc.indexOf(url);
        if (at < 0) { dropPasteChip(); return; }
        const title = String(got.title || '').replace(/[[\]]/g, '');
        const md = `[${title}](${url})`;
        pasteChip = null;  // own change: the listener must not drop it mid-way
        box.remove();
        view.dispatch({ changes: { from: at, to: at + url.length, insert: md }, selection: { anchor: at + md.length }, userEvent: 'input' });
        view.focus();
      } catch (err) {
        _error(errorText(err, 'Could not read the page title'));
        dropPasteChip();
      }
    });
  };

  _mountOutline(el, ctl, cm);
  _mountHoverPreview(el, ctl);
  footHost.addEventListener('click', (e) => {
    const li = e.target.closest('.vault-side-item');
    if (li?.dataset.path) openVaultPage({ path: li.dataset.path }, opts);
  });

  if (!readOnly) {
    el.querySelector('.vault-ed-cm')._vaultInsertLink = () => {
      const { from, to } = view.state.selection.main;
      const sel = view.state.sliceDoc(from, to);
      view.dispatch({
        changes: { from, to, insert: `[[${sel}]]` },
        selection: { anchor: from + 2 + sel.length },
        userEvent: 'input',
      });
      view.focus();
      if (!sel && cm.startCompletion) cm.startCompletion(view);
    };
    const insertText = (text) => {
      const { from, to } = view.state.selection.main;
      view.dispatch({ changes: { from, to, insert: text }, selection: { anchor: from + text.length }, userEvent: 'input' });
      view.focus();
    };
    const insertImage = el.querySelector('.vault-ed-cm')._vaultInsertImage = async () => {
      const target = await pickGalleryImage({ forPage: ctl.page?.draft ? '' : ctl.page?.path });
      if (!target || !view.dom.isConnected) return;
      insertText(`![[${target}]]`);
    };
    el.querySelector('.vault-ed-image')?.addEventListener('click', insertImage);
    const uploadFiles = async (files) => {
      const path = ctl.page?.draft ? '' : ctl.page?.path;
      let i = 0;
      for (const file of files) {
        i += 1;
        const g = fileGroup(file.name) || (/^video\//.test(file.type || '') ? 'video' : 'image');
        const kind = g === 'image' || g === 'video' ? g : 'file';
        setStatus(files.length > 1 ? `Uploading ${kind} ${i} of ${files.length}…` : `Uploading ${kind}…`);
        const fd = new FormData();
        fd.append('file', file, file.name || 'Pasted image.png');
        if (path) fd.append('page', path);
        try {
          const out = await apiJson('/api/vault/attach', { method: 'POST', form: fd, fallback: 'Upload failed' });
          if (view.dom.isConnected) insertText(out.embed + '\n');
        } catch (err) {
          setStatus('Upload failed');
          _error(err.message || 'Upload failed');
        }
      }
    };
    const isMediaFile = (f) => /^(image|video)\//.test(f.type || '') || fileGroup(f.name);
    const mediaFiles = (dt) => [...(dt?.files || [])].filter(isMediaFile);
    const attachFiles = el.querySelector('.vault-ed-cm')._vaultAttachFile = () => {
      const input = document.createElement('input');
      input.type = 'file';
      input.multiple = true;
      input.accept = ACCEPT_FILES;
      input.addEventListener('change', () => { if (input.files?.length) uploadFiles([...input.files]); });
      input.click();
    };
    el.querySelector('.vault-ed-attach')?.addEventListener('click', attachFiles);
    view.dom.addEventListener('paste', (e) => {
      const text = (e.clipboardData?.getData('text/plain') || '').trim();
      const sel = view.state.selection.main;
      if (reading || sel.empty || mediaFiles(e.clipboardData).length || !/^https?:\/\/\S+$/i.test(text)) return;
      if (view.state.sliceDoc(sel.from, sel.to).includes('\n')) return;
      e.preventDefault();
      e.stopPropagation();
      const md = linkOver(view.state.sliceDoc(sel.from, sel.to), text);
      view.dispatch({ changes: { from: sel.from, to: sel.to, insert: md }, selection: { anchor: sel.from + md.length }, userEvent: 'input.paste' });
    }, true);
    view.contentDOM.addEventListener('paste', (e) => {
      const files = mediaFiles(e.clipboardData);
      const text = (e.clipboardData?.getData('text/plain') || '').trim();
      if (!files.length && /^https?:\/\/\S+$/i.test(text) && !reading) {
        setTimeout(() => {
          const head = view.state.selection.main.head;
          if (view.dom.isConnected && view.state.sliceDoc(head - text.length, head) === text) showPasteChip(head - text.length, text);
        }, 0);
        return;
      }
      if (!files.length) return;
      e.preventDefault();
      uploadFiles(files);
    });
    dropZone(view.contentDOM, {
      accept: isMediaFile,
      onFiles: (files, { event }) => {
        const pos = view.posAtCoords({ x: event.clientX, y: event.clientY });
        if (pos != null) view.dispatch({ selection: { anchor: pos } });
        uploadFiles(files);
      },
    });
  }
  if (readOnly) el.querySelector('.vault-ed-image')?.remove();
  if (readOnly) el.querySelector('.vault-ed-attach')?.remove();
  const delBtn = el.querySelector('.vault-ed-delete');
  if (page.draft && delBtn) delBtn.hidden = true;
  if (readOnly || (!page.id && !page.draft)) delBtn?.remove();
  else delBtn?.addEventListener('click', async () => {
    const id = ctl.page.id;
    if (!(await confirmPageDelete(id))) return;
    let emptied = '';
    clearTimeout(timer);
    if (!conflict && (bodyDirty || Object.keys(dirtySet).length || dirtyRemove.size)) await save();
    else if (saving) await saving;
    try {
      emptied = (await apiJson(`/api/vault/page?id=${encodeURIComponent(id)}`, { method: 'DELETE', fallback: 'Delete failed' })).emptied_folder || '';
    } catch (err) { _error(err.message); return; }
    bodyDirty = false;
    for (const k of Object.keys(dirtySet)) delete dirtySet[k];
    dirtyRemove.clear();
    changed = true;
    await ctl.close();
    _loadNames(true);
    _trashedToast(ctl.page.title, id, emptied, () => { _loadNames(true); opts.onClose?.(true); });
  });
  ctl.scrollToLine = (n) => {
    const doc = view.state.doc;
    if (!(n >= 1 && n <= doc.lines)) return false;
    const pos = doc.line(n).from;
    view.dispatch({ selection: { anchor: pos } });
    _scrollDocTo(docEl, view, pos);
    return true;
  };
  ctl.scrollToHeading = (h) => {
    const m = _hasHeading(view.state.doc.toString(), h);
    if (m) {
      view.dispatch({ selection: { anchor: m.index } });
      _scrollDocTo(docEl, view, m.index);
    }
    return !!m;
  };
  showPage();
  if (page.draft) {
    el.classList.add('vault-ed-draft');
    setStatus('New page: saved when you type');
  }
  if (rewriteDraft && typeof rewriteDraft.body === 'string' && !readOnly && !page.draft) {
    holdDraft = true;
    view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: rewriteDraft.body } });
    bodyDirty = true;
    clearTimeout(timer);
    el.classList.add('vault-ed-rewrite-draft');
    setStatus('Draft: not saved');
    banner.classList.remove('hidden');
    banner.innerHTML = `<span>The agent's rewrite, not saved yet. Change what you want, then Save.</span>
      <span class="vault-ed-banner-actions">
        <button type="button" class="confirm-btn confirm-btn-primary" data-draft="save">Save</button>
        <button type="button" class="confirm-btn confirm-btn-secondary" data-draft="drop">Drop draft</button>
      </span>`;
    banner.addEventListener('click', async (e) => {
      const act = e.target.closest('button[data-draft]')?.dataset.draft;
      if (!act || !holdDraft) return;
      holdDraft = false;
      el.classList.remove('vault-ed-rewrite-draft');
      banner.classList.add('hidden');
      banner.innerHTML = '';
      if (act === 'save') await save();
      else {
        bodyDirty = false;
        view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: ctl.page.body || '' } });
        bodyDirty = false;
        clearTimeout(timer);
        setStatus('Draft dropped');
      }
    });
  }
  if (readOnly && page.manual) {
    titleIn.readOnly = true;
    el.classList.add('vault-ed-readonly');
    const note = document.createElement('div');
    note.className = 'vault-ed-mirror vault-ed-manual';
    note.innerHTML = '<span>App manual (read-only; refreshed on upgrade).</span>'
      + '<button type="button" class="confirm-btn confirm-btn-primary vault-ed-mirror-open">Make a personal copy</button>';
    note.querySelector('button').addEventListener('click', async () => {
      try {
        const { data } = await _api('/manual/copy', { method: 'POST', body: { path: page.path } });
        if (data && data.path) openVaultPage({ path: data.path }, opts);
      } catch (err) { _error(err?.message || 'Could not make a copy'); }
    });
    banner.after(note);
    setStatus('Read-only');
  } else if (readOnly && page.builtin_skill) {
    titleIn.readOnly = true;
    el.classList.add('vault-ed-readonly');
    const note = document.createElement('div');
    note.className = 'vault-ed-mirror vault-ed-manual';
    note.innerHTML = '<span>Built-in skill (read-only; refreshed on upgrade).</span>';
    banner.after(note);
    setStatus('Read-only');
  } else if (readOnly) {
    titleIn.readOnly = true;
    el.classList.add('vault-ed-readonly');
    const note = document.createElement('div');
    note.className = 'vault-ed-mirror';
    note.innerHTML = '<span>Generated from the entity card (read-only).</span>'
      + '<button type="button" class="confirm-btn confirm-btn-primary vault-ed-mirror-open">Edit in Entities</button>';
    note.querySelector('button').addEventListener('click', () => {
      window.dispatchEvent(new CustomEvent('outis:open-entity', { detail: { id: page.mirror.entity } }));
    });
    banner.after(note);
    setStatus('Read-only');
  } else if (page.plan && page.plan.id) {
    const note = document.createElement('div');
    note.className = 'vault-ed-mirror vault-ed-plan';
    note.innerHTML = '<span>Chat plan: tick, add, remove or reorder the steps here; the plan follows. Added items change in the plan view.</span>'
      + (page.plan.chat ? '<button type="button" class="confirm-btn confirm-btn-secondary vault-ed-mirror-open">Open chat</button>' : '');
    note.querySelector('button')?.addEventListener('click', () => {
      try { window.sessionModule?.selectSession?.(page.plan.chat); } catch (_) { /* chat gone */ }
    });
    banner.after(note);
  } else if (page.entity && page.entity.id) {
    const note = document.createElement('div');
    note.className = 'vault-ed-mirror vault-ed-entity';
    note.innerHTML = '<span>Entity page: shown as a card in Entities.</span>'
      + '<button type="button" class="confirm-btn confirm-btn-secondary vault-ed-mirror-open">Open in Entities</button>';
    note.querySelector('button').addEventListener('click', () => {
      window.dispatchEvent(new CustomEvent('outis:open-entity', { detail: { id: page.entity.id } }));
    });
    banner.after(note);
  }
  sideHost.addEventListener('click', (e) => {
    const b = e.target.closest('.vault-graph-depth button');
    if (!b) return;
    e.stopPropagation();
    if (b.dataset.gvLocal) {
      const on = b.getAttribute('aria-pressed') !== 'true';
      const now = setLocalLinks({ [b.dataset.gvLocal]: on });
      b.parentElement.querySelectorAll('[data-gv-local]').forEach((x) => {
        const v = now[x.dataset.gvLocal];
        x.classList.toggle('active', v);
        x.setAttribute('aria-pressed', v ? 'true' : 'false');
      });
      _renderLocalGraph(sideHost, ctl);
      return;
    }
    if (b.hasAttribute('data-graph-open')) {
      if (page.entity?.id) window.dispatchEvent(new CustomEvent('outis:open-entity-map', { detail: { id: page.entity.id, depth: ctl.graphDepth || 1 } }));
      else window.libraryModule?.openGraph?.({ focus: page.path });
      return;
    }
    ctl.graphDepth = Number(b.dataset.depth) || 0;
    Storage.set('outis-vault-graph-depth', String(ctl.graphDepth));
    b.parentElement.querySelectorAll('button[data-depth]').forEach(x => x.classList.toggle('active', x === b));
    _renderLocalGraph(sideHost, ctl);
  });

  el.querySelector('.vault-ed-back').addEventListener('click', () => ctl.close({ stay: true }));
  const moreBtn = el.querySelector('.vault-ed-more');
  const viewToggles = () => (el.classList.contains('vault-ed-narrow')
    ? [...el.querySelectorAll('.vault-ed-tools > .memory-toolbar-btn:not(.vault-ed-more)')].filter(b => !b.hidden)
    : []);
  const moreItems = () => [...viewToggles(),
    ...[...el.querySelectorAll('.vault-ed-more-src > button')].filter(b => !b.hidden && !b.disabled)];
  const syncMore = () => { moreBtn.hidden = !moreItems().length && !el.classList.contains('vault-ed-narrow'); };
  syncMore();
  ctl.syncMore = syncMore;
  moreBtn.addEventListener('click', (e) => {
    const r = moreBtn.getBoundingClientRect();
    moreBtn.setAttribute('aria-expanded', 'true');
    openContextMenu(moreItems().map(b => ({
      label: b.querySelector('span')?.textContent || b.getAttribute('aria-label'),
      icon: b.querySelector('svg')?.outerHTML || '',
      danger: b.hasAttribute('data-danger'),
      action: () => b.click(),
    })), { x: r.left, y: r.bottom + 4, returnFocus: moreBtn, keyboard: e.detail === 0 });
    const menu = document.querySelector('body > .app-context-menu');
    const done = () => moreBtn.setAttribute('aria-expanded', 'false');
    if (menu) new MutationObserver((_m, obs) => { if (!menu.isConnected) { done(); obs.disconnect(); } }).observe(menu.parentNode, { childList: true });
    else done();
  });
  el.querySelector('.vault-ed-side-toggle').addEventListener('click', () => {
    sideOpen = !el.classList.contains('vault-side-open');
    el.classList.toggle('vault-side-open', sideOpen);
    Storage.setBool('outis-vault-side', sideOpen);
  });
  sideHost.addEventListener('click', (e) => {
    const q = e.target.closest('.vault-side-qualify-btn');
    if (q) { e.stopPropagation(); _qualifyLinks(ctl, q.dataset.qualify, q.dataset.qualifyPath, q); return; }
    const fm = e.target.closest('.vault-side-find-mentions');
    if (fm) { e.stopPropagation(); _findMentions(sideHost, ctl, fm); return; }
    const lk = e.target.closest('.vault-side-link-btn');
    if (lk) {
      e.stopPropagation();
      if (reading) setReading(false);
      ctl.insertLink(lk.dataset.link);
      lk.disabled = true;
      lk.textContent = 'Linked';
      return;
    }
    const li = e.target.closest('.vault-side-item');
    if (!li) return;
    if (li.dataset.docId) { if (li.dataset.docExists === '1') openDocAt(li.dataset.docId, Number(li.dataset.docPage) || 0); }
    else if (li.dataset.path) {
      if (e.ctrlKey || e.metaKey) openLink({ target: _pathTitle(li.dataset.path), heading: '', path: li.dataset.path, side: true });
      else openVaultPage({ path: li.dataset.path }, opts);
    } else if (li.dataset.target) openLink({ target: li.dataset.target, heading: '', anchor: li, side: e.ctrlKey || e.metaKey });
  });
  mountPageTabs(el, ctl, { flush: () => ctl.flush(), reopen: (path) => openVaultPage({ path }, opts) });
  ctl.flush = async () => {
    clearTimeout(timer);
    if (!readOnly && !conflict && !holdDraft && (bodyDirty || Object.keys(dirtySet).length || dirtyRemove.size || fmText !== null)) await save();
    else if (saving) await saving;
  };
  ctl.reopen = () => { if (_current === ctl || _split === ctl) openVaultPage(ctl.page.id ? { id: ctl.page.id } : { path: ctl.page.path }, opts); };
  const moveBtn = el.querySelector('.vault-ed-move');
  if (page.draft && moveBtn) moveBtn.hidden = true;
  if (readOnly || (!page.id && !page.draft)) moveBtn?.remove();
  else moveBtn?.addEventListener('click', async () => {
    const from = ctl.page.path;
    const folder = await pickWikiFolder({ title: `Move ${ctl.page.title} to`, mode: 'page', source: from });
    if (folder === null || folder === undefined || folder === (from.includes('/') ? from.slice(0, from.lastIndexOf('/')) : '')) return;
    try {
      await ctl.flush();
      const moved = (await _api('/move', { method: 'POST', body: { path: from, folder } })).data;
      ctl.page = moved;
      ctl.hash = moved.hash;
      changed = true;
      showPage();
      _loadNames(true);
      _moveUndoToast(`Moved ${moved.title || ''} to ${folder ? folder + '/' : 'the wiki root'}${_linksNote(moved.relink)}`, async () => {
        await _api('/undo', { method: 'POST', body: { job: moved.job } });
        _loadNames(true);
        ctl.reopen?.();
      });
      _movedLinksToast(moved, ctl);
    } catch (err) { _error(err.message || 'Move failed'); }
  });
  const pullBtn = el.querySelector('.vault-ed-pull');
  if (readOnly || !page.id || page.draft) pullBtn?.remove();
  else pullBtn?.addEventListener('click', async () => {
    await ctl.flush();
    const m = await import('../projects/spot.js');
    await m.pullIntoProject([ctl.page.path], { onDone: () => { _loadNames(true); ctl.reopen?.(); } });
  });
  const reviewBtn = el.querySelector('.vault-ed-review-chat-btn');
  const reviewOff = readOnly || !page.id || page.draft || page.entity || specialPage(page.path, page.frontmatter) || skillPage(page.path)
    || /^(Plans|Memory|Entities|Skills|Manual)\//.test(page.path || '');
  if (reviewOff) reviewBtn?.remove();
  else {
    reviewBtn?.addEventListener('click', async () => {
      try {
        await ctl.flush();
        const m = await import('./pageReview.js');
        await m.openPageReview({ path: ctl.page.path, id: ctl.page.id, from: el });
      } catch (err) { _error(err.message || 'Could not open the review chat'); }
    });
    import('./pageReview.js').then(m => m.mountReviewLine(el.querySelector('.vault-ed-review-chat'), { id: page.id })).catch(() => {});
  }
  const tidyBtn = el.querySelector('.vault-ed-tidy');
  if (page.draft && tidyBtn) tidyBtn.hidden = true;
  if (readOnly || (!page.id && !page.draft)) tidyBtn?.remove();
  else tidyBtn?.addEventListener('click', () => tidyPage(ctl.page.path, { btn: tidyBtn }));
  const rename = async () => {
    const title = titleIn.value.trim();
    if (!title || title === ctl.page.title) { titleIn.value = ctl.page.title; return; }
    if (ctl.page.draft) {
      ctl.page = { ...ctl.page, title, path: `${ctl.page.folder}/${title}.md` };
      showPage();
      return;
    }
    if (!(await _confirmName(title, ctl.page.path))) { titleIn.value = ctl.page.title; return; }
    await save();
    try {
      setStatus('Renaming…');
      const moved = (await _api('/move', { method: 'POST', body: { path: ctl.page.path, title } })).data;
      ctl.page = moved;
      ctl.hash = moved.hash;
      changed = true;
      showPage();
      setStatus('Renamed');
      _loadNames(true);
      _moveUndoToast(`Renamed to ${moved.title || title}${_linksNote(moved.relink)}`, async () => {
        await _api('/undo', { method: 'POST', body: { job: moved.job } });
        _loadNames(true);
        ctl.reopen?.();
      });
      _movedLinksToast(moved, ctl);
    } catch (err) {
      titleIn.value = ctl.page.title;
      _error(err.message || 'Rename failed');
    }
  };
  titleIn.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); view.focus(); }
    if (e.key === 'Escape') { titleIn.value = ctl.page.title; view.focus(); }
  });
  titleIn.addEventListener('change', rename);
  el.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'e' && reading
        && !e.target.closest?.('input, textarea')) {
      e.preventDefault();
      setReading(false);
      return;
    }
    if (e.key === 'Escape' && !e.defaultPrevented && !el.querySelector('.cm-tooltip-autocomplete')) {
      e.stopPropagation();
      ctl.close({ stay: true });
    }
  });

  let lastTyped = 0;
  let stale = null;
  el.addEventListener('keydown', () => { lastTyped = Date.now(); }, true);
  el.addEventListener('input', () => { lastTyped = Date.now(); }, true);
  const takeLive = (data) => {
    const scroll = docEl.scrollTop;
    const head = Math.min(view.state.selection.main.head, (data.body || '').length);
    loadDisk(data);
    clearTimeout(timer); timer = null;
    view.dispatch({ selection: { anchor: head } });
    ctl.page = data;
    showPage();
    _renderSource(ctl);
    docEl.scrollTop = scroll;
    setStatus('Updated');
  };
  const clearStale = () => {
    stale = null;
    if (!conflict) { banner.classList.add('hidden'); banner.innerHTML = ''; }
  };
  const showStale = (data) => {
    stale = data;
    if (conflict) return;
    banner.classList.remove('hidden');
    banner.innerHTML = `<span>Changed elsewhere since you opened it.</span>
      <span class="vault-ed-banner-actions">
        <button type="button" class="confirm-btn confirm-btn-primary" data-live="reload">Reload</button>
        <button type="button" class="confirm-btn confirm-btn-secondary" data-live="mine">Keep mine</button>
      </span>`;
  };
  banner.addEventListener('click', async (e) => {
    const act = e.target.closest('button[data-live]')?.dataset.live;
    if (!act || !stale) return;
    const data = stale;
    clearStale();
    if (act === 'reload') takeLive(data);
    else { ctl.hash = data.hash; if (bodyDirty || ctl.propsDirty()) await save(); }
  });
  let livePings = [];
  const ownPing = (ping) => {
    const whats = (Array.isArray(ping?.what) ? ping.what : []).filter(w => w !== 'files');
    if (Array.isArray(ping?.what) && ping.what.length && !whats.length) return true;
    if (whats.includes('tags-cut')) return false;
    const id8 = String(ctl.page.id || '').slice(0, 8);
    const mine = whats.filter(w => id8 && String(w).startsWith(id8 + ':'));
    return mine.length > 0 && mine.every(w => w === ctl.page.live_tag);
  };
  const refetchLive = liveDebounce(async () => {
    if (!el.isConnected || ctl.page.draft || conflict) return;
    if (saving) await saving;
    const pings = livePings;
    livePings = [];
    if (pings.length && pings.every(ownPing)) return;
    let data;
    try { data = (await _api('/page?' + new URLSearchParams({ id: ctl.page.id }))).data; } catch (_) { return; }
    if (!data || !el.isConnected || data.hash === ctl.hash) return;
    if (data.user_hash && data.user_hash === ctl.page.user_hash) {
      ctl.hash = data.hash;
      ctl.page.hash = data.hash;
      ctl.page.live_tag = data.live_tag;
      return;
    }
    const busy = bodyDirty || ctl.propsDirty() || Date.now() - lastTyped < LIVE_TYPED_MS
      || el.contains(document.activeElement) && document.activeElement === titleIn;
    if (busy) showStale(data); else takeLive(data);
  }, 300);
  const offLive = liveSubscribe('wiki', (ping) => {
    _forgetCaches();
    if (liveTouches(ping, ctl.page.id, ctl.page.path)) { livePings.push(ping); refetchLive(); }
  });
  const closeCtl = ctl.close;
  ctl.close = async (o) => {
    if (!o?.stay) offLive();
    const r = await closeCtl(o);
    if (r !== false) offLive();
    return r;
  };

  ctl.syncMore?.();
  if (split) _split = ctl; else _current = ctl;
  ctl.split = split;
  el.addEventListener('focusin', () => {
    _fromPath = ctl.page.path || '';
    setPageCommands(commands, () => view.dom.isConnected);
  });
  el._vaultOpenLink = (link) => openLink(link);
  el._vaultCanSplit = () => split || _canSplit(pane);
  if (!page.draft) {
    if (!navMove) navPush(pane, page.path);
    noteRecent(page);
  }
  syncHist();
  // Phone opens at the page top, no keyboard (focus would scroll the text above it)
  if (!opts.noFocus && !reading && !isPhone()) requestAnimationFrame(() => view.focus());
  _outsideMovesToast(ctl);
  return ctl;
}

export function currentEditor() { return _current; }

/** Tidy around page (paths) or folder ({folder}); saves first, reopens after. */
export async function tidyPage(path, { folder = '', btn = null, onDone } = {}) {
  const cur = _current;
  if (cur && path && cur.page.path === path) { try { await cur.flush?.(); } catch (_) { /* its own save error */ } }
  const reload = () => { if (cur && _current === cur) cur.reopen?.(); try { onDone?.(); } catch (_) { /* caller */ } };
  if (btn) btn.disabled = true;
  try {
    const { runHousekeeping } = await import('../data/housekeepingRuns.js');
    const params = folder ? { area: 'wiki', folder } : { area: 'wiki', paths: [path] };
    await runHousekeeping('organise_tidy', params, { onDone: reload, onUndone: reload });
  } catch (err) {
    _error('Tidy: ' + (err.message || err));
  } finally {
    if (btn) btn.disabled = false;
  }
}

export async function closeVaultEditor() {
  if (_current) await _current.close();
}


const INBOX_FOLDER = 'Inbox';
const _openFolders = new Set(Storage.getJSON('outis-vault-open', ['Inbox']));
function _saveOpen() { Storage.setJSON('outis-vault-open', [..._openFolders]); }

/**
 * Wiki tree for a list kit (`rows: 'tree'`, vault/libraryWiki.js). The kit owns search, tag chips, states,
 * select mode and the new slot; this owns the rows, folders, row actions, drag, live pings.
 * `host`: stable element around the kit (visibility, live). opts: reload() -> Promise (the kit's reload),
 * editorHost, newFolder, backLabel, onPageTag(tag), onChange(), hiddenFolders (list or fn), onRules(rules),
 * onItems(items), isSelecting(), markRead(paths): take the New / Changed marks off.
 * Returns { load({q, tag}) -> pages, draw(listEl, pages, ctx, {flat}), setSearching(on), tags(), newPage(folder),
 *   newFolder(parent), rescan(), list }.
 */
export function renderTree(host, opts = {}) {
  if (!host) return null;
  const _hiddenList = () => (typeof opts.hiddenFolders === 'function' ? opts.hiddenFolders() : opts.hiddenFolders) || [];
  const _isHidden = (path) => {
    const top = String(path).split('/')[0].toLowerCase();
    return _hiddenList().some(f => String(f).toLowerCase() === top);
  };
  const list = document.createElement('ul');
  list.className = 'vault-tree';
  list.setAttribute('role', 'tree');
  list.setAttribute('aria-label', 'Wiki pages');
  const refresh = () => Promise.resolve(opts.reload?.());
  const selecting = () => !!opts.isSelecting?.();
  let ctx = null;
  let flatView = false;
  let lastPages = [];
  const _pageOpts = () => ({
    host: opts.editorHost, onTag: opts.onPageTag, backLabel: opts.backLabel,
    onClose: () => { refresh(); opts.onChange?.(); },
  });
  let items = [];
  let rules = { protected: [], generated: [] };
  const folderDeletable = (f) => {
    const parts = String(f).split('/');
    if ((rules.generated || []).includes(parts[0])) return false;
    if (parts.length > 1 && (rules.shipped || []).includes(parts[0])
        && !(rules.shipped_open || []).some(o => String(f).startsWith(o + '/'))) return false;
    return !(parts.length === 1 && (rules.protected || []).includes(parts[0]));
  };
  const pagesIn = (f) => items.filter(i => i.type === 'page' && i.path.startsWith(f + '/')).length;
  const areas = () => new Set(items.filter(i => i.type === 'folder' && i.attachments).map(i => i.path));
  const pageDeletable = (it) => !!(it && it.id && !it.read_only);
  const fileDeletable = (path) => {
    const top = String(path).split('/')[0];
    if (!(rules.shipped || []).includes(top)) return true;
    return (rules.shipped_open || []).some(o => String(path).startsWith(o + '/'));
  };

  const open = (it) => {
    openVaultPage({ path: it.path }, _pageOpts());
  };

  let _grp = null;
  const grouped = () => {
    const hid = _hiddenList().map(f => String(f).toLowerCase());
    const key = hid.join('\n');
    if (_grp && _grp.items === items && _grp.key === key) return _grp;
    const hidden = new Set(hid);
    const shown = items.filter(i => !hidden.has(String(i.path).split('/')[0].toLowerCase()));
    const folders = shown.filter(i => i.type === 'folder').map(i => i.path);
    const pages = shown.filter(i => i.type === 'page');
    const media = shown.filter(_isTreeFile);
    const parentOf = (path) => (path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '');
    const group = (list_, k = (x) => x.path) => {
      const m = new Map();
      for (const x of list_) { const pk = parentOf(k(x)); if (!m.has(pk)) m.set(pk, []); m.get(pk).push(x); }
      return m;
    };
    const counts = new Map();
    const indexOf = new Map();
    for (const p of pages) {
      const parts = p.path.split('/');
      for (let i = 1; i < parts.length; i++) { const f = parts.slice(0, i).join('/'); counts.set(f, (counts.get(f) || 0) + 1); }
      if (p.folder_note) indexOf.set(parentOf(p.path), p);
    }
    _grp = { items, key, pages, dirsIn: group(folders, f => f), pagesInDir: group(pages), mediaInDir: group(media), fileAreas: areas(), counts, indexOf };
    return _grp;
  };

  const _slot = path => (ctx?.newSlot ? ctx.newSlot(path) : '');
  const _folderNew = (f) => {
    const ids = _unread(f);
    const n = ids.length;
    const changed = ids.filter(id => ctx.marks[id] === 'updated').length;
    const word = !changed ? 'new' : changed === n ? 'changed' : 'unread';
    return n ? `<span class="lk-new-slot"><span class="lib-new-chip" title="${n} page${n === 1 ? '' : 's'} ${changed ? 'added or changed' : 'added'} since you last looked">${n} ${word}</span></span>` : '';
  };
  const _unread = f => Object.keys(ctx?.marks || {}).filter(id => id.startsWith(f + '/'));
  const _pick = (path) => {
    if (!selecting()) return { cls: '', box: '' };
    const on = !!ctx?.selected?.(path);
    return { cls: on ? ' is-selected' : '', box: `<input type="checkbox" class="lk-check" tabindex="-1" aria-label="Pick" data-lk-skip${on ? ' checked' : ''}>`,
      aria: ` aria-selected="${on}"` };
  };

  const pageRow = (p, depth, { hit = false } = {}) => {
    const title = hit ? (p.title || p.path.split('/').pop().replace(/\.md$/i, '')) : p.path.split('/').pop().replace(/\.md$/i, '');
    const pk = _pick(p.path);
    if (hit && p.kind === 'canvas') {
      return `<li class="vault-tree-row vault-tree-media vault-tree-hit lk-tree-row" role="treeitem" tabindex="0" data-media="${_esc(p.path)}" title="${_esc(p.path)}">${fileIcon(p.path)}<span class="vault-tree-name">${_esc(title)}</span><span class="vault-tree-sub">${_esc(hitLine(p))}</span></li>`;
    }
    if (hit) {
      return `<li class="vault-tree-row vault-tree-page vault-tree-hit lk-tree-row${pk.cls}" role="treeitem" tabindex="0" data-path="${_esc(p.path)}" data-id="${_esc(p.path)}" title="${_esc(p.path)}"${pk.aria || ''}>
      ${pk.box}${p.moc ? ICON.map : ICON.page}<span class="vault-tree-name">${_esc(title)}</span>${_slot(p.path)}${_rowTags(p)}<span class="vault-tree-sub">${_esc(hitLine(p))}</span></li>`;
    }
    return `<li class="vault-tree-row vault-tree-page lk-tree-row${p.moc ? ' vault-tree-mocrow' : ''}${pk.cls}" role="treeitem" tabindex="0" data-path="${_esc(p.path)}" data-id="${_esc(p.path)}"${p.moc ? ' title="Map of contents: start here for this folder"' : ''} style="--depth:${depth}"${pk.aria || ''}>
          <span class="vault-tree-chev"></span>${pk.box}${p.moc ? ICON.map : ICON.page}<span class="vault-tree-name">${_esc(title)}</span>${_slot(p.path)}
          ${p.note_type && p.note_type !== 'note' ? `<span class="vault-tree-type">${_esc(p.note_type)}</span>` : ''}${_rowTags(p)}
          <span class="vault-tree-row-actions"><button type="button" data-act="rename" title="Rename" aria-label="Rename ${_esc(title)}">${ICON.rename}</button><button type="button" data-act="move" title="Move to folder" aria-label="Move ${_esc(title)}">${ICON.move}</button>${pageDeletable(p) ? `<button type="button" data-act="delete" title="Move to Trash" aria-label="Delete ${_esc(title)}">${ICON.trash}</button>` : ''}</span></li>`;
  };

  const fileRow = (m, depth) => {
    const name = m.path.split('/').pop();
    const pk = _pick(m.path);
    return `<li class="vault-tree-row vault-tree-media lk-tree-row${pk.cls}" role="treeitem" tabindex="0" data-media="${_esc(m.path)}" data-id="${_esc(m.path)}" title="Open ${_esc(name)}" style="--depth:${depth}"${pk.aria || ''}>
          <span class="vault-tree-chev"></span>${pk.box}${_VIDEO_FILE_RE.test(name) ? ICON.video : (_IMAGE_FILE_RE.test(name) ? ICON.image : fileIcon(name))}<span class="vault-tree-name">${_esc(name)}</span>${_slot(m.path)}
          <span class="vault-tree-row-actions"><button type="button" data-act="rename" title="Rename" aria-label="Rename ${_esc(name)}">${ICON.rename}</button><button type="button" data-act="move" title="Move to folder" aria-label="Move ${_esc(name)}">${ICON.move}</button>${fileDeletable(m.path) ? `<button type="button" data-act="delete" title="Move to Trash" aria-label="Delete ${_esc(name)}">${ICON.trash}</button>` : ''}</span></li>`;
  };

  const drawTree = () => {
    const rows = [];
    const { dirsIn, pagesInDir, mediaInDir, fileAreas, counts, indexOf } = grouped();
    const renderLevel = (dir, depth) => {
      const subdirs = [...(dirsIn.get(dir) || [])];
      if (!dir) subdirs.sort((a, b) => (b === INBOX_FOLDER) - (a === INBOX_FOLDER));
      for (const f of subdirs) {
        const isOpen = _openFolders.has(f);
        const name = f.split('/').pop();
        const toFile = f === INBOX_FOLDER ? pagesIn(f) : 0;
        const files = fileAreas.has(f);
        rows.push(`<li class="vault-tree-row vault-tree-folder lk-tree-row${isOpen ? ' open' : ''}${files ? ' vault-tree-attachments' : ''}" role="treeitem" tabindex="0" aria-expanded="${isOpen}" data-folder="${_esc(f)}" style="--depth:${depth}"${f === INBOX_FOLDER ? ' title="New pages with no area yet: filed into an area folder each night (untrusted ones wait for Trust)"' : (files ? ' title="Notes\' attached files: each note\'s folder moves, renames and goes to Trash with it"' : '')}>
          <span class="vault-tree-chev">${ICON.chevron}</span>${ICON.folder}<span class="vault-tree-name${indexOf.has(f) ? ' vault-tree-indexed' : ''}"${indexOf.has(f) ? ` title="Open ${_esc(name)}'s index page"` : ''}>${_esc(name)}</span>${counts.get(f) && counts.get(f) !== toFile ? `<span class="vault-tree-count" title="${counts.get(f)} page${counts.get(f) === 1 ? '' : 's'} in this folder">${counts.get(f)}</span>` : ''}${_folderNew(f)}${toFile ? `<span class="vault-tree-type vault-tree-inbox">${toFile} to file</span>` : ''}
          <span class="vault-tree-row-actions">${files ? '' : `<button type="button" data-act="new-in" title="New page in ${_esc(name)}" aria-label="New page in ${_esc(name)}">${ICON.plus}</button>`}${folderDeletable(f) ? `<button type="button" data-act="delete" title="Move the folder to Trash" aria-label="Delete folder ${_esc(name)}">${ICON.trash}</button>` : ''}</span></li>`);
        if (isOpen) renderLevel(f, depth + 1);
        if (isOpen && !(dirsIn.get(f) || []).length && !(pagesInDir.get(f) || []).length && !(mediaInDir.get(f) || []).length) {
          rows.push(`<li class="vault-tree-empty" role="none" style="--depth:${depth + 1}">${emptyHtml({ text: 'Empty folder', compact: true })}</li>`);
        }
      }
      const here = pagesInDir.get(dir) || [];
      for (const p of sortTreePages(here, opts.sort?.() || 'name')) rows.push(pageRow(p, depth));
      for (const m of mediaInDir.get(dir) || []) rows.push(fileRow(m, depth));
    };
    renderLevel('', 0);
    if (rows.length) patchRows(list, rows);
    else { forgetRows(list); list.innerHTML = emptyHtml({ icon: 'wiki', text: 'The wiki is empty', li: true }); }
  };

  const drawFlat = (pages) => {
    const rows = pages.map(p => pageRow(p, 0, { hit: true }));
    if (rows.length) patchRows(list, rows);
    else { forgetRows(list); list.innerHTML = emptyHtml({ icon: 'search', text: 'Nothing found', li: true }); }
  };

  const redraw = () => { if (flatView) drawFlat(lastPages); else drawTree(); };

  let treeVersion = 0;
  async function _loadTree() {
    const since = items.length ? treeVersion : 0;
    const data = (await _api('/tree' + (since ? `?since=${since}` : ''))).data || {};
    if (Array.isArray(data.items)) items = data.items;
    else if (data.changed || data.removed) {
      if (treeVersion !== since) { treeVersion = 0; return _loadTree(); }
      items = _applyTreeDelta(items, data);
    }
    treeVersion = data.version || 0;
    if (data.folder_rules) { rules = data.folder_rules; opts.onRules?.(rules); }
    return data;
  }

  const setSearching = (on) => {
    list.querySelector(':scope > .vault-tree-searching')?.remove();
    list.classList.toggle('search-stale', on);
    if (on) {
      list.setAttribute('aria-busy', 'true');
      list.insertAdjacentHTML('afterbegin', `<li class="vault-tree-searching search-busy-row" role="none">${
        loadingHtml('Searching…').replace('class="lib-loading-row"', 'class="lib-loading-row search-busy-row"')}</li>`);
    } else list.removeAttribute('aria-busy');
  };

  /** Kit load: search hits (q / tag) or the shown pages. */
  async function load({ q = '', tag = '', starred = false } = {}) {
    if (starred) {
      const [ids] = await Promise.all([starredIds(true), _loadTree()]);
      const hits = q ? (((await _api('/search?' + new URLSearchParams({ q }))).data || {}).items || []) : null;
      const pool = hits || items.filter(i => i.type === 'page');
      const byId = new Map(pool.filter(i => i.id).map(i => [i.id, i]));
      return ids.map(id => byId.get(id)).filter(Boolean);
    }
    if (q || tag) {
      const [hits] = await Promise.all([
        _api('/search?' + new URLSearchParams({ q, tag })).then(r => (r.data || {}).items || []),
        _loadTree(),
      ]);
      return hits;
    }
    await _loadTree();
    const shown = items.filter(i => !_isHidden(i.path));
    opts.onItems?.(shown);
    const rows = shown.filter(i => i.type === 'page' || _isTreeFile(i));
    return rows.length ? rows : shown.filter(i => i.type === 'folder');
  }

  /** Kit draw: `flat` = search / tag / New results as a flat list, else the folder tree. */
  function draw(listEl, pages, kitCtx, { flat = false } = {}) {
    ctx = kitCtx || null;
    if (list.parentNode !== listEl || listEl.childElementCount !== 1) listEl.replaceChildren(list);
    if (!list._treeDragOff) _wireDrag(kitCtx?.kit);
    flatView = flat;
    lastPages = pages || [];
    setSearching(false);
    redraw();
  }

  const askName = (msg, value = '', title = 'Name') => window.styledPrompt(msg, { defaultValue: value, title });
  const newPage = async (folder) => {
    const title = await askName('Page name', '', 'New page');
    if (!title || !String(title).trim()) return;
    try {
      const page = (await _api('/page', { method: 'POST', body: { folder: folder ?? (opts.newFolder || INBOX_FOLDER), title: String(title).trim() } })).data;
      if (folder) _openAncestors(folder);
      _saveOpen();
      await refresh();
      opts.onChange?.();
      openVaultPage({ path: page.path }, _pageOpts());
      const numbered = /^(.*) \d+$/.exec(String(page.title || ''));
      if (numbered && numbered[1].toLowerCase() === String(title).trim().toLowerCase()) {
        _ui().showToast?.(`"${String(title).trim()}" already exists in ${page.folder || 'the wiki root'}; the new page is "${page.title}"`);
      }
      _movedLinksToast(page, null);
    } catch (err) { _error(err.message); }
  };

  list.addEventListener('keydown', (e) => {
    if ((e.key !== 'Enter' && e.key !== ' ') || !e.target.classList?.contains('vault-tree-row')) return;
    if (selecting() && e.target.dataset.id) return;
    e.preventDefault();
    e.stopPropagation();
    e.target.click();
  });
  list.addEventListener('click', async (e) => {
    const row = e.target.closest('.vault-tree-row');
    if (!row) return;
    const act = e.target.closest('button[data-act]')?.dataset.act;
    if (row.dataset.id && (selecting() || ((e.ctrlKey || e.metaKey || e.shiftKey) && opts.selectWith))) return;
    if (row.dataset.media && row.dataset.id && act) {
      if (act === 'rename') renamePage(row.dataset.media);
      else if (act === 'move') movePage(row.dataset.media);
      else if (act === 'delete') deleteFiles([row.dataset.media]);
      return;
    }
    if (row.dataset.media) {
      if (openWithViewer(row.dataset.media, { onOpenPage: (p) => openVaultPage({ path: p }, _pageOpts()) })) return;
      if (isInlineFile(row.dataset.media)) window.open('/api/vault/file?' + new URLSearchParams({ path: row.dataset.media }), '_blank', 'noopener');
      else openFilePreview(row.dataset.media, { onOpenPage: (p) => openVaultPage({ path: p }, _pageOpts()) });
      return;
    }
    if (row.dataset.folder) {
      if (act === 'new-in') { newPage(row.dataset.folder); return; }
      if (act === 'delete') { deleteFolder(row.dataset.folder); return; }
      const idx = e.target.closest('.vault-tree-indexed') && grouped().indexOf.get(row.dataset.folder);
      if (idx && !selecting()) {
        if (!_openFolders.has(row.dataset.folder)) toggleFolder(row.dataset.folder);
        open(idx);
        return;
      }
      toggleFolder(row.dataset.folder);
      return;
    }
    const path = row.dataset.path;
    const it = items.find(i => i.path === path) || lastPages.find(i => i.path === path) || { path };
    if (act === 'rename') { renamePage(path); return; }
    if (act === 'move') { movePage(path); return; }
    if (act === 'delete') { deletePage(it); return; }
    open(it);
  });

  async function renamePage(path) {
    const file = !/\.md$/i.test(path);
    const cur = _stemOf(path);
    const title = await askName(file ? `File name (stays ${_extOf(path)})` : 'Page name', cur, file ? 'Rename file' : 'Rename page');
    if (!title || String(title).trim() === cur) return;
    if (!file && !(await _confirmName(String(title).trim(), path))) return;
    try {
      const moved = (await _api('/move', { method: 'POST', body: { path, title: String(title).trim() } })).data;
      await refresh(); opts.onChange?.();
      _revealRow(list, `[data-id="${CSS.escape(moved.path)}"]`);
      _moveUndoToast(`Renamed to ${moved.title || String(title).trim()}${_linksNote(moved.relink)}`, async () => {
        await _api('/undo', { method: 'POST', body: { job: moved.job } });
        _loadNames(true);
        await refresh();
        opts.onChange?.();
      });
      _movedLinksToast(moved, null);
    } catch (err) { _error(err.message); }
  }
  async function movePage(path, to) {
    const cur = path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '';
    const title = /\.md$/i.test(path) ? _stemOf(path) : path.split('/').pop();
    const folder = to !== undefined ? to : await pickWikiFolder({ title: `Move ${title} to`, mode: 'page', source: path,
      tree: { items, folder_rules: rules }, hidden: _hiddenList() });
    if (folder === null || folder === undefined || folder === cur) return;
    const open_ = _current?.page?.path === path ? _current : null;
    try {
      await open_?.flush?.();
      const moved = (await _api('/move', { method: 'POST', body: { path, folder } })).data;
      _openAncestors(folder);
      _saveOpen();
      await refresh();
      opts.onChange?.();
      if (open_ && _current === open_) open_.reopen?.();
      _revealRow(list, `[data-id="${CSS.escape(moved.path)}"]`);
      _moveUndoToast(`Moved ${title} to ${folder ? folder + '/' : 'the wiki root'}${_linksNote(moved.relink)}`, async () => {
        await _api('/undo', { method: 'POST', body: { job: moved.job } });
        _loadNames(true);
        await refresh();
        opts.onChange?.();
        if (open_ && _current === open_) open_.reopen?.();
      });
      _movedLinksToast(moved, null);
    } catch (err) { _error(err.message); }
  }
  const _afterTrashChange = async () => { _loadNames(true); await refresh(); opts.onChange?.(); };
  host._wikiChangedOff?.();
  for (const old of [..._wikiHosts]) if (!old.isConnected) old._wikiChangedOff?.();
  const _onWikiChanged = () => {
    if (!host.isConnected) { host._wikiChangedOff?.(); return; }
    _loadNames(true); refresh();
  };
  window.addEventListener('outis:wiki-changed', _onWikiChanged);
  let _liveMissed = false;
  const _treeShown = () => { if (!host.isConnected) { host._wikiChangedOff?.(); return false; } return !!host.offsetParent; };
  const liveOff = liveWatch(['wiki'], () => { _forgetCaches(); refresh(); }, {
    isOpen: () => { const shown = _treeShown(); if (!shown && host.isConnected) _liveMissed = true; return shown; },
    root: host,
    ms: TREE_PING_MS,
    filter: (ping) => {
      const paths = Array.isArray(ping.ids) ? ping.ids.filter(i => /\.md$/i.test(String(i))) : [];
      return !paths.length || !paths.every(p => _isHidden(p));
    },
  });
  const _seen = typeof IntersectionObserver === 'function' ? new IntersectionObserver((entries) => {
    if (_liveMissed && entries.some(e => e.isIntersecting) && _treeShown()) { _liveMissed = false; _forgetCaches(); refresh(); }
  }) : null;
  _seen?.observe(host);
  host._wikiChangedOff = () => { window.removeEventListener('outis:wiki-changed', _onWikiChanged); liveOff(); _seen?.disconnect(); host._wikiChangedOff = null; _wikiHosts.delete(host); };
  _wikiHosts.add(host);
  async function deletePage(it) {
    if (!it.id) { _error('This page is not indexed yet. Rescan the wiki first.'); return; }
    if (!(await confirmPageDelete(it.id))) return;
    try {
      if (_current && _current.page?.path === it.path) await _current.close();
      const emptied = (await apiJson(`/api/vault/page?id=${encodeURIComponent(it.id)}`, { method: 'DELETE', fallback: 'Delete failed' })).emptied_folder || '';
      await _afterTrashChange();
      _trashedToast(it.path.split('/').pop().replace(/\.md$/i, ''), it.id, emptied, async (gone) => {
        if (gone) { _openFolders.delete(gone); _saveOpen(); }
        await _afterTrashChange();
      });
    } catch (err) { _error(err.message); }
  }
  async function deleteFolder(f) {
    const count = pagesIn(f);
    try {
      const p = _current?.page?.path || '';
      if (p === f || p.startsWith(f + '/')) await _current.close();
      const out = (await _api('/folder/delete', { method: 'POST', body: { path: f } })).data;
      _openFolders.delete(f);
      _saveOpen();
      await _afterTrashChange();
      const n = Number.isFinite(out.pages) ? out.pages : count;
      undoToast(`Folder "${f.split('/').pop()}" (${n} page${n === 1 ? '' : 's'}) moved to Trash`, 'folders', out.id, { onRestored: _afterTrashChange });
    } catch (err) { _error(err.message); }
  }
  const toggleFolder = (f) => {
    if (_openFolders.has(f)) _openFolders.delete(f); else _openFolders.add(f);
    _saveOpen();
    redraw();
  };
  const newFolder = async (parent = '') => {
    const name = await askName(parent ? `Folder name, inside ${parent} (use / for a subfolder)` : 'Folder name (use / for a subfolder)', '', 'New folder');
    if (!name || !String(name).trim()) return;
    try {
      const f = (await _api('/folder', { method: 'POST', body: { path: [parent, String(name).trim()].filter(Boolean).join('/') } })).data;
      _openAncestors(f.path);
      _saveOpen();
      await refresh();
      _revealRow(list, `[data-folder="${CSS.escape(f.path)}"]`);
    } catch (err) { _error(err.message); }
  };
  const folderMovable = (f) => {
    const parts = String(f).split('/');
    const lc = (x) => String(x).toLowerCase();
    if ((rules.internal || []).some(n => lc(n) === lc(parts[0]))) return false;
    if ((rules.shipped || []).some(n => lc(n) === lc(parts[0]))) return false;
    return !(parts.length === 1 && (rules.protected || []).some(n => lc(n) === lc(parts[0])));
  };
  const folderTidyable = (f) => {
    const top = String(f).split('/')[0].toLowerCase();
    return ![...(rules.internal || []), ...(rules.shipped || [])].some(n => String(n).toLowerCase() === top);
  };
  const moveFolderTo = async (f, to) => {
    if (!to || to === f) return;
    try {
      const p = _current?.page?.path || '';
      if (p.startsWith(f + '/')) await _current.close();
      const out = (await _api('/folder/move', { method: 'POST', body: { path: f, to } })).data;
      _openFolders.delete(f);
      _openAncestors(out.to);
      _saveOpen();
      _loadNames(true);
      await refresh();
      opts.onChange?.();
      _revealRow(list, `[data-folder="${CSS.escape(out.to)}"]`);
      const n = out.relinked?.length || 0;
      _moveUndoToast(`Folder moved to ${out.to}/ (${out.pages} page${out.pages === 1 ? '' : 's'}${n ? `; links fixed in ${n} page${n === 1 ? '' : 's'}` : ''})`, async () => {
        await _api('/folder/move', { method: 'POST', body: { path: out.to, to: out.from } });
        _openFolders.delete(out.to);
        _openFolders.add(out.from);
        _saveOpen();
        _loadNames(true);
        await refresh();
        opts.onChange?.();
      });
    } catch (err) { _error(err.message); }
  };
  const renameFolder = async (f) => {
    const cur = f.split('/').pop();
    const name = await askName(`Folder name for ${f}`, cur, 'Rename folder');
    if (!name || !String(name).trim() || String(name).trim() === cur) return;
    const parent = f.includes('/') ? f.slice(0, f.lastIndexOf('/')) : '';
    await moveFolderTo(f, [parent, String(name).trim()].filter(Boolean).join('/'));
  };
  const moveFolder = async (f, to) => {
    const cur = f.includes('/') ? f.slice(0, f.lastIndexOf('/')) : '';
    const into = to !== undefined ? to : await pickWikiFolder({ title: `Move folder ${f.split('/').pop()} into`, mode: 'folder', source: f,
      tree: { items, folder_rules: rules }, hidden: _hiddenList() });
    if (into === null || into === undefined) return;
    const parent = String(into).trim().replace(/^\/+|\/+$/g, '');
    if (parent === cur) return;
    await moveFolderTo(f, [parent, f.split('/').pop()].filter(Boolean).join('/'));
  };
  function _wireDrag(kit) {
    attachTreeDrag(list, {
      source: (row) => {
        if (selecting()) return null;
        if (row.dataset.folder) return folderMovable(row.dataset.folder) ? { kind: 'folder', path: row.dataset.folder, label: row.dataset.folder.split('/').pop() } : null;
        if (row.dataset.media && row.dataset.id) return { kind: 'page', path: row.dataset.media, label: row.dataset.media.split('/').pop() };
        const it = row.dataset.path && !row.classList.contains('vault-tree-hit') && items.find(i => i.path === row.dataset.path);
        return it && !it.read_only ? { kind: 'page', path: it.path, label: it.path.split('/').pop().replace(/\.md$/i, '') } : null;
      },
      context: () => ({ rules, folders: treeFolders(items) }),
      isOpen: (f) => _openFolders.has(f),
      expand: (f) => { _openFolders.add(f); _saveOpen(); redraw(); },
      drop: (src, target) => (src.kind === 'folder' ? moveFolder(src.path, target) : movePage(src.path, target)),
      rootHost: kit ? [kit.bar, kit.head] : [],
    });
  }
  list._contextItems = (row) => {
    if (selecting()) return null;
    if (row.dataset.media) return row.dataset.id ? fileMenu(row.dataset.media) : null;
    if (row.dataset.folder) {
      const f = row.dataset.folder;
      return [
        { label: _openFolders.has(f) ? 'Collapse' : 'Expand', icon: ICON.chevron, action: () => toggleFolder(f) },
        ...(areas().has(f) ? [] : [{ label: 'New page here', icon: ICON.plus, action: () => newPage(f) }]),
        { label: 'New folder here', icon: ICON.folder, action: () => newFolder(f) },
        ...(_unread(f).length ? [{ label: 'Mark folder as read', icon: ICON.read, action: () => opts.markRead?.(_unread(f)) }] : []),
        ...(folderMovable(f) ? [
          { label: 'Rename folder', icon: ICON.rename, action: () => renameFolder(f) },
          { label: 'Move folder', icon: ICON.move, action: () => moveFolder(f) },
          { label: 'Pull into project…', icon: PULL_ICON, action: () => _pullInto([f]) },
        ] : []),
        ...(folderTidyable(f) && !areas().has(f) ? [
          { label: 'Re-home attachments here', icon: REHOME_ICON, action: () => openRehome({ folder: f, onDone: () => refresh() }) },
        ] : []),
        ...(folderTidyable(f) ? [
          { label: 'Tidy folder', icon: TIDY_ICON, action: () => tidyPage('', { folder: f, onDone: () => refresh() }) },
          { label: 'Harvest entities', icon: PEOPLE_ICON, action: () => harvestWikiPages({ folder: f }, { onDone: () => refresh() }) },
          { label: 'Review this folder', icon: REVIEW_ICON, action: () => startReview({ kind: 'folder', value: f }) },
        ] : []),
        ...(folderDeletable(f) ? [
          { separator: true },
          { label: `Delete folder (${pagesIn(f)} page${pagesIn(f) === 1 ? '' : 's'})`, icon: ICON.trash, danger: true, action: () => deleteFolder(f) },
        ] : []),
      ];
    }
    const path = row.dataset.path;
    if (!path) return null;
    const it = items.find(i => i.path === path) || { path };
    return [
      { label: 'Open', icon: ICON.page, action: () => open(it) },
      ...(ctx?.marks?.[path] ? [{ label: 'Mark as read', icon: ICON.read, action: () => opts.markRead?.([path]) }] : []),
      { label: 'Rename', icon: ICON.rename, action: () => renamePage(path) },
      { label: 'Move to folder', icon: ICON.move, action: () => movePage(path) },
      { label: 'Pull into project…', icon: PULL_ICON, action: () => _pullInto([path]) },
      { label: 'Tidy around this page', icon: TIDY_ICON, action: () => tidyPage(path, { onDone: () => refresh() }) },
      { label: it.moc ? 'Review this map\'s pages' : 'Review this page', icon: REVIEW_ICON,
        action: () => startReview(it.moc ? { kind: 'moc', value: path } : { kind: 'paths', value: [path] }) },
      ...(opts.selectWith ? [{ label: 'Select', icon: icon('circle-dot', { size: 13 }), action: () => opts.selectWith(path) }] : []),
      ...(pageDeletable(it) ? [
        { separator: true },
        { label: 'Move to Trash', icon: ICON.trash, danger: true, action: () => deletePage(it) },
      ] : []),
    ];
  };
  async function _pullInto(paths) {
    const m = await import('../projects/spot.js');
    await m.pullIntoProject(paths, { onDone: () => refresh() });
  }
  function fileMenu(path) {
    const onOpenPage = (p) => openVaultPage({ path: p }, _pageOpts());
    return [
      { label: 'Open', icon: fileIcon(path), action: () => {
        if (openWithViewer(path, { onOpenPage })) return;
        if (isInlineFile(path)) window.open('/api/vault/file?' + new URLSearchParams({ path }), '_blank', 'noopener');
        else openFilePreview(path, { onOpenPage });
      } },
      { label: 'Download', icon: ICON.download, action: () => { window.location.href = '/api/vault/file?' + new URLSearchParams({ path, download: 1 }); } },
      { label: 'Rename', icon: ICON.rename, action: () => renamePage(path) },
      { label: 'Move to folder', icon: ICON.move, action: () => movePage(path) },
      { label: 'Pull into project…', icon: PULL_ICON, action: () => _pullInto([path]) },
      ...(opts.selectWith ? [{ label: 'Select', icon: icon('circle-dot', { size: 13 }), action: () => opts.selectWith(path) }] : []),
      ...(fileDeletable(path) ? [
        { separator: true },
        { label: 'Move to Trash', icon: ICON.trash, danger: true, action: () => deleteFiles([path]) },
      ] : []),
    ];
  }
  async function deleteFiles(paths) {
    const out = await trashWikiFiles(paths);
    if (!out) return;
    await _afterTrashChange();
    if (out.tokens.length) undoToast(out.toast, 'wiki_images', out.tokens, { onRestored: _afterTrashChange });
    else _ui().showToast?.(out.toast);
  }
  const rescan = async (btn = null) => {
    const button = btn instanceof HTMLElement ? btn.closest('button') || btn : null;
    if (button?.disabled) return;
    let stop = () => {};
    if (button) {
      button.disabled = true;
      button.setAttribute('aria-busy', 'true');
      import('../ui/widgets/statusChip.js').then((m) => { if (button.disabled) stop = m.trackWork(button, { kind: 'wiki_rescan' }); }).catch(() => {});
    }
    try { await _api('/rescan', { method: 'POST' }); _ui().showToast?.('Wiki rescanned'); await refresh(); opts.onChange?.(); _outsideMovesToast(null); } catch (err) { _error(err.message); }
    finally { if (button) { button.disabled = false; button.removeAttribute('aria-busy'); stop(); } }
  };
  _outsideMovesToast(null);
  return {
    list, load, draw, setSearching,
    tags: () => _loadTags(true),
    newPage: (folder) => newPage(folder ?? (opts.newFolder || INBOX_FOLDER)),
    newFolder: (parent = '') => newFolder(parent),
    rescan,
    /** Page rows by path (picked rows → items with id for Trash). */
    pageItems: paths => paths.map(p => items.find(i => i.path === p) || lastPages.find(i => i.path === p)).filter(i => i && i.type !== 'folder' && !_isTreeFile(i)),
    /** Picked file rows (paths) of the wiki files among `paths`. */
    filePaths: paths => paths.filter(p => items.some(i => i.path === p && _isTreeFile(i))),
  };
}

registerContextMenu('.vault-editor .cm-vpill', (pill) => {
  const ed = pill.closest('.vault-editor');
  const open = ed?._vaultOpenLink;
  if (typeof open !== 'function' || !pill.dataset.target) return null;
  const link = { target: pill.dataset.target, heading: pill.dataset.heading || '', anchor: pill };
  return [{ label: 'Open', icon: ICON.page, action: () => open(link) },
    ...(ed._vaultCanSplit?.() ? [{ label: 'Open to the side', icon: ICON.split, action: () => open({ ...link, anchor: null, side: true }) }] : [])];
}, { overText: true });
registerContextMenu('.vault-tree .vault-tree-row', (row) => row.closest('.vault-tree')?._contextItems?.(row) || null);
registerTextMenuExtras('.vault-ed-cm', (el, { readonly }) => {
  const insert = el.closest('.vault-ed-cm')?._vaultInsertLink;
  if (readonly || typeof insert !== 'function') return [];
  const image = el.closest('.vault-ed-cm')?._vaultInsertImage;
  const attach = el.closest('.vault-ed-cm')?._vaultAttachFile;
  const blockLink = el.closest('.vault-ed-cm')?._vaultCopyBlockLink;
  const template = el.closest('.vault-ed-cm')?._vaultInsertTemplate;
  return [{ label: 'Insert wiki link', icon: ICON.link, action: insert },
    ...(typeof template === 'function' ? [{ label: 'Insert template', icon: ICON.template, action: template }] : []),
    ...(typeof blockLink === 'function' ? [{ label: 'Copy block link', icon: ICON.link, action: blockLink }] : []),
    ...(typeof image === 'function' ? [{ label: 'Insert image or video from the Gallery', icon: WIKI_IMAGE_ICON, action: image }] : []),
    ...(typeof attach === 'function' ? [{ label: 'Attach file', icon: fileIcon('x.zip'), action: attach }] : [])];
});

const vaultEditor = { openVaultPage, closeVaultEditor, currentEditor, renderTree, tidyPage };
if (typeof window !== 'undefined') window.vaultEditor = vaultEditor;
export default vaultEditor;
