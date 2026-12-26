/** Library window: Wiki / Graph / Documents. Chats, Archive and Trash: Archive & Trash window (data/archiveWindow.js). */

import { safeUrl, LINK_OR_PATH, IMAGE_OR_PATH } from '../ui/widgets/safeUrl.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import { makeWindowDraggable } from '../ui/window/drag.js';
import { settingsGearHtml } from '../settings/toolSettings.js';
import { langIcon } from '../ui/widgets/langIcons.js?v=20260831richtexttools91';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { SELECT_MENU_ICON } from '../ui/widgets/actionMenuOrder.js';
import { isContextMenuOpen } from '../ui/widgets/contextMenu.js';
import * as libraryFolders from './libraryFolders.js?v=20261027b9';
import { watchLibrary } from './libraryView.js';
import { bindLibrary, mountWiki, unmountWiki, initWikiLinks } from '../vault/libraryWiki.js';
import { mountItems, unmountItems } from '../vault/libraryItems.js';
import { mountFormats, unmountFormats } from '../vault/formats.js';
import { onOpenQuestions, openQuestionCount } from '../vault/openItems.js';
import { mountGraph, unmountGraph } from '../vault/libraryGraph.js';
import { undoToast, restoreFromTrash } from '../data/trash.js';

import { windowByKey, windowIcon } from '../ui/window/registry.js';
import { enhanceTabStrip } from '../ui/widgets/libraryChrome.js';
import { focusReturner, closeButtonHtml, focusIntoWindow, markEscCloses } from '../ui/window/shell.js';
import { openBulkOp } from '../data/bulkTidy.js';
import { tidyControl } from '../data/windowTidy.js';
import { sendDocumentToWiki } from './docToWiki.js';
import { TAG_ICON, editTags, tagChipsHtml } from '../chat/itemTags.js';
import { seenCounts } from '../ui/widgets/newSince.js';
import { clearDocLinkCache } from './docLinks.js';
import { watch as liveWatch } from '../ui/live.js';
import { relTime } from '../ui/widgets/relTime.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';
import { isPhone } from '../ui/boot/viewport.js';
import { apiJson, throwIfNotOk } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { lazyOpen } from '../ui/boot/lazyOpen.js';
import { createListKit, readView, LIST_KIT_PAGE_SIZE } from '../ui/widgets/listKit.js';
import { seenAdapter } from '../ui/widgets/listKitNew.js';
import { chipHtml as statusChipHtml, mount as mountStatus } from '../ui/widgets/statusChip.js';
import ticker from '../ui/widgets/ticker.js';

// ── Injected from documentModule ──
let API_BASE = '';
let _esc;
let _getDocs;
let _isOpenFn;
let _createDocument;
let _newDocument;
let _loadDocument;
let _prepareDocumentOpen;
let _openInLibraryHost;
let _closeLibraryHost;
let _isLibraryHostOpen;
let _switchToDoc;
let _openPanel;
let _addDocToTabs;
let _syncDocIndicator;

function _drawTabCounts(modal, seen) {
  const counts = { ...seen, items: openQuestionCount() };
  for (const tab of ['wiki', 'items', 'documents']) {
    const btn = modal?.querySelector(`.lib-tab[data-doclib-tab="${tab}"]`);
    if (!btn) continue;
    const n = Number(counts?.[tab]) || 0;
    let b = btn.querySelector(':scope > .library-new-badge');
    if (!n) { b?.remove(); continue; }
    if (!b) {
      b = document.createElement('span');
      b.className = 'needs-you-badge library-new-badge library-new-badge-tab';
      b.setAttribute('aria-hidden', 'true');
      btn.appendChild(b);
    }
    b.textContent = n > 99 ? '99+' : String(n);
    b.title = tab === 'items' ? `${n} question${n === 1 ? '' : 's'} to answer` : `${n} new or changed`;
  }
}

function _isEmailDocument(doc) {
  return String(doc?.language || '').toLowerCase() === 'email';
}

/** HTML to clean markdown. */
function htmlToMarkdown(html) {
  const doc = new DOMParser().parseFromString(html, 'text/html');
  let md = '';
  function walk(node) {
    if (node.nodeType === 3) { md += node.textContent; return; }
    if (node.nodeType !== 1) return;
    const tag = node.tagName.toLowerCase();
    if (tag === 'h1') { md += '\n# '; walkChildren(node); md += '\n'; }
    else if (tag === 'h2') { md += '\n## '; walkChildren(node); md += '\n'; }
    else if (tag === 'h3') { md += '\n### '; walkChildren(node); md += '\n'; }
    else if (tag === 'h4') { md += '\n#### '; walkChildren(node); md += '\n'; }
    else if (tag === 'strong' || tag === 'b') { md += '**'; walkChildren(node); md += '**'; }
    else if (tag === 'em' || tag === 'i') { md += '*'; walkChildren(node); md += '*'; }
    else if (tag === 'a') {
      const href = safeUrl(node.getAttribute('href'), { allow: LINK_OR_PATH });
      if (href) { md += '['; walkChildren(node); md += `](${href})`; } else { walkChildren(node); }
    }
    else if (tag === 'br') { md += '\n'; }
    else if (tag === 'p') { md += '\n'; walkChildren(node); md += '\n'; }
    else if (tag === 'ul' || tag === 'ol') { md += '\n'; walkChildren(node); }
    else if (tag === 'li') {
      const parent = node.parentElement?.tagName?.toLowerCase();
      if (parent === 'ol') {
        const idx = Array.from(node.parentElement.children).indexOf(node) + 1;
        md += `${idx}. `;
      } else { md += '- '; }
      walkChildren(node);
      md += '\n';
    }
    else if (tag === 'table') { md += '\n'; convertTable(node); md += '\n'; }
    else if (tag === 'img') {
      const src = safeUrl(node.getAttribute('src'), { allow: IMAGE_OR_PATH });
      if (src && !src.startsWith('data:')) {
        md += `![${node.alt || ''}](${src})`;
      } else if (node.alt) {
        md += `*[image: ${node.alt}]*`;
      }
    }
    else { walkChildren(node); }
  }
  function walkChildren(node) { for (const child of node.childNodes) walk(child); }
  function convertTable(table) {
    const rows = table.querySelectorAll('tr');
    rows.forEach((tr, i) => {
      const cells = tr.querySelectorAll('th, td');
      md += '| ' + Array.from(cells).map(c => c.textContent.trim()).join(' | ') + ' |\n';
      if (i === 0) md += '| ' + Array.from(cells).map(() => '---').join(' | ') + ' |\n';
    });
  }
  walkChildren(doc.body);
  return md.replace(/\n{3,}/g, '\n\n').trim();
}


function _stripDocMarkers(content) {
  return String(content || '')
    .replace(/^\s*<!--\s*(?:pdf_source|pdf_form_source|docx_source)\b[^>]*-->\s*\n?/gm, '')
    .replace(/\s*<!--\s*(?:field|annotation)\b[^>]*-->/g, '')
    .replace(/\n{3,}/g, '\n\n')
    .trim() + '\n';
}

const _LIB_OFFICE_IMPORT_EXTS = ['.doc', '.odt', '.rtf'];
const _LIB_CONVERT_IMPORT_EXTS = ['.pptx', '.epub', '.html', '.htm'];
const _LIB_BINARY_IMPORT_EXTS = ['.ppt', '.odp', '.pages',
  '.key', '.numbers', '.zip', '.7z', '.rar', '.gz', '.tar', '.exe', '.dmg', '.iso'];
function _libLooksBinary(text) {
  const sample = String(text || '').slice(0, 4000);
  if (!sample) return false;
  let bad = 0;
  for (const ch of sample) {
    const c = ch.charCodeAt(0);
    if (c === 0 || c === 0xFFFD || c < 9 || (c > 13 && c < 32)) bad++;
  }
  return bad / sample.length > 0.05;
}

function _isPdfBackedContent(content) {
  return /^\s*<!--\s*pdf(?:_form)?_source\b/.test(String(content || ''));
}

function _documentExport(doc, extMap, format = 'original') {
  const email = _isEmailDocument(doc);
  const requestedFormat = String(format || 'original').toLowerCase();
  const forcedMarkdown = requestedFormat === 'markdown' || requestedFormat === 'md';
  const forcedText = requestedFormat === 'text' || requestedFormat === 'txt';
  const language = String(doc?.language || '').toLowerCase();
  const rich = language === 'richtext' || language === 'rich-text';
  const raw = String(doc?.current_content || '');
  const pdfBacked = _isPdfBackedContent(raw);
  const ext = forcedMarkdown ? '.md' : forcedText ? '.txt'
    : email ? '.eml' : rich ? '.html' : pdfBacked ? '.md' : (extMap[doc?.language] || '.txt');
  const title = String(doc?.title || 'document').trim() || 'document';
  const filename = title.toLowerCase().endsWith(ext) ? title : title + ext;
  let content;
  if (email && !forcedMarkdown && !forcedText) {
    content = raw.replace(/\r?\n---\r?\n/, '\r\n\r\n');
  } else if (rich && (forcedMarkdown || forcedText)) {
    const md = htmlToMarkdown(raw);
    content = forcedText ? md.replace(/[*_`#>]+/g, '').replace(/\n{3,}/g, '\n\n') : md;
  } else if (pdfBacked) {
    content = _stripDocMarkers(raw);
  } else {
    content = raw;
  }
  return {
    filename,
    content,
    type: forcedMarkdown ? 'text/markdown;charset=utf-8'
      : email && !forcedText ? 'message/rfc822'
      : rich && !forcedText ? 'text/html;charset=utf-8' : 'text/plain;charset=utf-8',
  };
}

export function initLibrary(config) {
  API_BASE        = config.apiBase;
  _esc            = config.esc;
  _getDocs        = config.getDocs;
  _isOpenFn       = config.isOpen;
  _createDocument = config.createDocument;
  _newDocument = config.newDocument;
  _loadDocument   = config.loadDocument;
  _prepareDocumentOpen = config.prepareDocumentOpen;
  _openInLibraryHost = config.openInLibraryHost;
  _closeLibraryHost  = config.closeLibraryHost;
  _isLibraryHostOpen = config.isLibraryHostOpen;
  _switchToDoc    = config.switchToDoc;
  _openPanel      = config.openPanel;
  _addDocToTabs   = config.addDocToTabs;
  _syncDocIndicator = config.syncDocIndicator;
  initWikiLinks();
}

let _libraryOpen = false;
let _docsKit = null;
let _offSeenCounts = null;

let _libraryEscHandler = null;
let _unmountGalleryPane = null;

function _mountGalleryPane(panel) {
  if (!panel) return;
  import('../ui/boot/lazyModules.js').then(L => L.loaded('gallery', { label: 'Gallery' })).then((m) => {
    if (!panel.isConnected) return;
    _unmountGalleryPane = m.mountPhotos(panel) || null;
  }).catch(err => console.error('[library] gallery failed to load', err));
}
let _libraryReturnFocus = null;
let _libraryAbort = null;

// Escape the editor consumed doesn't close Library editor.
const _LIB_ESC_OWN = '.doc-find-bar, [role="menu"], .dropdown, .doc-tab-dropdown';
function _isTextField(t) {
  return !!(t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable));
}

/** Library Escape steps without document keydown. Returns {drop()}. Editor open: back to list; field Escape:
 * editor -> list, else collapse card, else blur. */
function _bindLibraryEscape(modal) {
  let unreg = null;
  const hostOpen = () => !!(modal.isConnected && _isLibraryHostOpen?.());
  const shown = () => modal.isConnected && !modal.classList.contains('hidden')
    && !modal.classList.contains('modal-minimized') && getComputedStyle(modal).display !== 'none';
  const sync = () => {
    if (hostOpen() && !unreg) {
      unreg = registerEscapeLayer(() => { unreg = null; _closeLibraryHost?.(); setTimeout(sync, 0); }, () => {
        const a = document.activeElement;
        const ok = hostOpen() && shown() && !_isTextField(a) && !a?.closest?.(_LIB_ESC_OWN)
          && !document.getElementById('doc-host-chat-menu');
        if (!ok) { unreg = null; setTimeout(sync, 0); }
        return ok;
      });
    } else if (!hostOpen() && unreg) {
      unreg();
      unreg = null;
    }
  };
  const observer = new MutationObserver(sync);
  observer.observe(modal, { attributes: true, attributeFilter: ['class'] });
  const onFieldEscape = (e) => {
    if (e.key !== 'Escape' || e.defaultPrevented || !_isTextField(e.target)) return;
    if (e.target.closest?.(_LIB_ESC_OWN) || document.getElementById('doc-host-chat-menu')) return;
    e.preventDefault();
    if (hostOpen()) _closeLibraryHost?.();
    // Escape in field only leaves it.
    else e.target.blur?.();
  };
  modal.addEventListener('keydown', onFieldEscape);
  sync();
  return {
    drop() {
      observer.disconnect();
      modal.removeEventListener('keydown', onFieldEscape);
      if (unreg) { unreg(); unreg = null; }
    },
  };
}
  // ── Documents tab: list kit (ui/widgets/listKit.js) ─────────────

  const DOCS_KEY = 'documents';
  const ALL_LANGS = 'all';
  const DOC_EXT = { javascript: '.js', python: '.py', html: '.html', svg: '.svg', css: '.css', markdown: '.md',
    richtext: '.html', csv: '.csv', json: '.json', yaml: '.yml', bash: '.sh', sql: '.sql', rust: '.rs', go: '.go',
    java: '.java', c: '.c', cpp: '.cpp', typescript: '.ts', ruby: '.rb', php: '.php', xml: '.xml', toml: '.toml',
    ini: '.ini', text: '.txt' };
  const DOC_SORTS = [
    { value: 'recent', label: 'Recent', icon: 'hourglass' },
    { value: 'oldest', label: 'Oldest', icon: 'arrow-down-wide-narrow' },
    { value: 'edits', label: 'Most edits', icon: 'bot' },
    { value: 'alpha', label: 'A–Z', icon: 'arrow-down-a-z' },
  ];
  let _docLanguages = {};
  let _docTruncated = false;
  const _docsQuery = () => _docsKit?.state.q || '';

  // Escape, then <mark> each search term.
  function _hlSearch(text) {
    const esc = _esc(text || '');
    const q = _docsQuery().trim();
    if (!q) return esc;
    const toks = [...new Set(q.split(/\s+/).filter(Boolean))]
      .sort((a, b) => b.length - a.length)
      .map(t => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    if (!toks.length) return esc;
    try {
      return esc.replace(new RegExp(`(${toks.join('|')})`, 'gi'),
                         '<mark class="doclib-search-hl">$1</mark>');
    } catch { return esc; }
  }

  /** Language chips: All + languages by count (+ `extra` keys not listed). */
  function _langChips(extra = []) {
    const total = Object.values(_docLanguages).reduce((a, b) => a + b, 0);
    const out = [{ key: ALL_LANGS, label: 'All', count: total || '' }];
    for (const [lang, count] of Object.entries(_docLanguages).sort((a, b) => b[1] - a[1])) out.push({ key: lang, label: lang, count, pick: true });
    for (const k of extra) if (k && !out.some(c => c.key === k)) out.push({ key: k, label: k, pick: true });
    return out;
  }

  function _syncDocChrome() {
    const kit = _docsKit;
    if (!kit) return;
    kit.setChips(_langChips([kit.state.filter]));
    kit.setBanner(_docsQuery() && _docTruncated ? 'Searched the most recent documents; narrow the search to find older ones.' : null);
  }

  async function _loadDocs({ q, filter, sort, signal, offset = 0, limit = 50 }) {
    const params = new URLSearchParams({ sort: sort || 'recent', offset: String(offset), limit: String(limit) });
    if (q) params.set('search', q);
    if (filter && filter !== ALL_LANGS) params.set('language', filter);
    const folderId = libraryFolders.currentFolderId();
    if (folderId) params.set('folder_id', folderId);
    const data = await apiJson(`${API_BASE}/api/documents/library?${params}`, { signal });
    if (!offset) {
      _docLanguages = data.languages || {};
      _docTruncated = !!data.truncated;
      queueMicrotask(_syncDocChrome);
    }
    return { items: data.documents || [], total: Number(data.total) || 0 };
  }

  const _GEN_DOC_ICON = icon('file-text', { size: 12, cls: 'doclib-card-lang-icon' });
  function _docRow(doc, ctx = {}) {
    const lang = doc.language && doc.language !== 'text' ? doc.language : '';
    const langSvg = lang ? langIcon(lang, 12, { className: 'doclib-card-lang-icon' }) : '';
    const meta = [];
    if (doc.session_name) meta.push(`<span>${_esc(doc.session_name)}</span>`);
    if (lang) meta.push(`<span>${_esc(lang)}</span>`);
    meta.push(`<span>${_esc(relTime(doc.updated_at))}</span>`);
    if (Array.isArray(doc.tags) && doc.tags.length) meta.push(`<span class="doclib-card-tags">${tagChipsHtml(doc.tags)}</span>`);
    const snippet = _docsQuery() && doc.snippet ? `<div class="doclib-card-snippet">${_hlSearch(doc.snippet)}</div>` : '';
    return `<div class="doclib-card memory-item" data-doc-id="${_esc(doc.id)}">`
      + `<div class="doclib-card-titlerow"><span class="memory-item-title">${langSvg || _GEN_DOC_ICON}${_hlSearch(doc.title || 'Untitled')}</span>`
      + `<span class="doclib-card-ver">v${_esc(doc.version_count || 1)}</span></div>`
      + `<div class="memory-item-meta">${meta.join('<span class="doclib-meta-sep" aria-hidden="true">·</span>')}</div>${snippet}`
      + `${_changedHtml(doc, ctx)}</div>`;
  }

  const _docsNew = seenAdapter(DOCS_KEY);
  function _changedHtml(doc, ctx) {
    if (ctx.newState !== 'updated') return '';
    const html = _docsNew.diffHtml(doc.id);
    return html ? `<div class="doclib-card-changed" data-lk-skip>${html}</div>` : '';
  }

  function _docMenu(doc) {
    const I = name => icon(name, { size: 14 });
    const move = newChat => window.documentModule?.moveDocumentToChat?.(doc.id, { newChat });
    const hasChat = !!sessionModule?.getCurrentSessionId?.();
    return [
      { label: 'Open', icon: I('external-link'), title: 'Edit in the Library', run: () => libraryEditDocument(doc) },
      ...(doc.session_id ? [{ label: 'Open in its chat', icon: I('external-link'), run: () => libraryOpenInSession(doc) }] : []),
      { label: hasChat ? 'Work on it in this chat' : 'Work on it in a chat', icon: I('message-square'), run: () => move(false) },
      { label: 'Work on it in a new chat', icon: I('message-square-plus'), run: () => move(true) },
      ...(libraryFolders.isAvailable() ? [{ label: 'Move to folder', icon: I('folder'),
        run: async () => { if (await libraryFolders.moveDocsFlow([doc.id])) _docsKit?.reload({ keepScroll: true }); } }] : []),
      { label: 'Tags', icon: TAG_ICON, run: () => _editDocTags(doc) },
      { label: 'Send to wiki', icon: I('book-open-text'), menuOrder: 560, run: () => sendDocumentToWiki(doc.id) },
      { label: 'Export', icon: I('download'), run: () => _exportDoc(doc) },
      { label: 'Select', icon: SELECT_MENU_ICON, run: () => _docsKit?.select?.enterWith(String(doc.id)) },
      { label: 'Move to Trash', icon: I('trash-2'), danger: true, run: () => libraryDeleteSingle(doc.id) },
    ];
  }

  /** Mount the Documents list into its panel (once per window). */
  function _mountDocs(panel) {
    _docsKit?.destroy();
    panel.replaceChildren();
    const fileInput = document.createElement('input');
    fileInput.type = 'file';
    fileInput.id = 'doclib-file-input';
    fileInput.multiple = true;
    fileInput.hidden = true;
    fileInput.addEventListener('change', async () => {
      if (!fileInput.files.length) return;
      const files = Array.from(fileInput.files);
      fileInput.value = '';
      const btn = document.getElementById('doclib-import-file-btn');
      if (btn) { btn.disabled = true; btn.setAttribute('aria-busy', 'true'); }
      const chip = _importChip(btn);
      try { await libraryImportFiles(files, chip.set); } finally {
        chip.done();
        if (btn) { btn.disabled = false; btn.removeAttribute('aria-busy'); }
      }
    });
    const remembered = readView(DOCS_KEY).filter;
    const kit = createListKit(panel, {
      key: DOCS_KEY,
      noun: ['document', 'documents'],
      title: 'Documents',
      icon: 'documents',
      layout: 'stack',
      rows: 'list',
      id: d => d.id,
      load: _loadDocs,
      pageSize: LIST_KIT_PAGE_SIZE,
      search: { placeholder: 'Search titles & content…', label: 'Search documents', server: true },
      chips: _langChips([remembered]),
      chipsLabel: 'Documents',
      pick: { label: 'Any language', title: 'Language', search: 'Find a language' },
      sort: { options: DOC_SORTS, value: 'recent', label: 'Sort documents' },
      actions: [
        { key: 'create', id: 'doclib-create-btn', label: 'New document', icon: 'plus', primary: true,
          title: 'Create a new blank document', run: () => libraryCreateDocument() },
        { key: 'import', id: 'doclib-import-file-btn', label: 'Import', icon: 'upload', title: 'Import files from disk',
          run: () => fileInput.click() },
      ],
      tidy: () => tidyControl('documents', { id: 'doclib-tidy-btn', onDone: () => _docsKit?.reload({ keepScroll: true }) }),
      moreLabel: 'More document actions',
      select: {
        actions: [
          { key: 'copy', label: 'Copy to chat', icon: 'copy', title: 'Copy the picked documents into the current chat', run: ids => libraryBulkClone(ids) },
          { key: 'export', label: 'Export', icon: 'download', title: 'Download the picked documents (a zip for more than 5)', run: async ids => { await libraryBulkExport(ids); return false; } },
          { key: 'move', label: 'Move to folder…', icon: 'folder-input', title: 'Move the picked documents into a folder: preview first, undoable',
            run: async (ids) => { await openBulkOp('documents', 'bulk_move', ids, { onDone: () => _docsKit?.reload({ keepScroll: true }) }); return undefined; } },
          { key: 'trash', id: 'doclib-bulk-delete', label: 'Move to Trash', icon: 'trash-2', danger: true, run: ids => libraryBulkDelete(ids) },
        ],
      },
      row: (doc, ctx) => _docRow(doc, ctx),
      menu: doc => _docMenu(doc),
      onOpen: doc => libraryEditDocument(doc),
      empty: st => (st.filter && st.filter !== ALL_LANGS
        ? { text: 'No documents in this language here.', action: { label: 'All languages', run: (_e, k) => k.setFilter(ALL_LANGS) } }
        : libraryFolders.currentFolderId() ? { text: 'This folder is empty.' }
          : { text: 'No documents yet.', action: { label: 'New document', run: () => libraryCreateDocument() } }),
      errorText: "Couldn't load documents.",
      newness: _docsNew,
      ids: { search: 'doclib-search', sort: 'doclib-sort', select: 'doclib-select-btn', selectBar: 'doclib-bulk-bar',
        selectAll: 'doclib-select-all', selectCount: 'doclib-selected-count', cancel: 'doclib-bulk-cancel', list: 'doclib-grid' },
      listLabel: 'Documents',
    });
    _docsKit = kit;
    kit.slot.innerHTML = `<p class="memory-desc doclib-desc">Click a document to edit it here; Work on it in chat moves it beside a chat.</p>
      <div id="doclib-folders" class="libfolders" hidden></div>`;
    kit.slot.appendChild(fileInput);
    libraryFolders.mount(kit.slot.querySelector('#doclib-folders'), { onChange: () => _docsKit?.reload() })
      .then(() => { if (libraryFolders.currentFolderId()) _docsKit?.reload(); });
    return kit;
  }

  let _libraryLiveOff = null;
  function _libraryLiveOn(on) {
    if (on && !_libraryLiveOff) {
      _libraryLiveOff = liveWatch(['documents'], () => _docsKit?.reload({ keepScroll: true }), {
        isOpen: () => {
          const modal = document.getElementById('doclib-modal');
          const panel = modal?.querySelector('[data-doclib-panel="documents"]');
          return _libraryOpen && !!panel && panel.style.display !== 'none' && !modal.classList.contains('doclib-editing')
            && !_docsKit?.select?.isActive() && !isContextMenuOpen();
        },
        root: () => document.getElementById('doclib-modal'),
      });
    } else if (!on && _libraryLiveOff) { _libraryLiveOff(); _libraryLiveOff = null; }
  }

  function _editDocTags(doc) {
    return editTags(doc.tags, {
      title: 'Document tags',
      save: async (tags) => {
        const data = await apiJson(`${API_BASE}/api/document/${encodeURIComponent(doc.id)}`, { method: 'PATCH', body: { tags } });
        doc.tags = Array.isArray(data.tags) ? data.tags : tags;
        return doc.tags;
      },
      after: () => _docsKit?.reload({ keepScroll: true }),
    });
  }

  function _download(blob, filename) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    const u = a.href;
    setTimeout(() => URL.revokeObjectURL(u), 1000);
  }

  async function _exportDoc(doc, format = 'original') {
    if (format === 'pdf' || format === 'docx') {
      try {
        const full = await apiJson(`${API_BASE}/api/document/${doc.id}`);
        const pdfBacked = _isPdfBackedContent(full.current_content || '');
        const url = format === 'pdf' && pdfBacked
          ? `${API_BASE}/api/document/${doc.id}/export-pdf`
          : `${API_BASE}/api/document/${doc.id}/convert-original/${format}`;
        const res = await fetch(url, { credentials: 'same-origin' });
        await throwIfNotOk(res, 'Export failed');
        const base = String(full.title || 'document').trim() || 'document';
        _download(await res.blob(), base.toLowerCase().endsWith('.' + format) ? base : `${base}.${format}`);
      } catch (err) {
        uiModule?.showError(`Export as ${format.toUpperCase()} failed: ${err.message || err}`);
      }
      return;
    }
    try {
      const full = await apiJson(`${API_BASE}/api/document/${doc.id}`, { fallback: 'Failed' });
      const exported = _documentExport(full, DOC_EXT, format);
      _download(new Blob([exported.content], { type: exported.type }), exported.filename);
    } catch { uiModule?.showError('Failed to export document'); }
  }

  async function libraryOpenDocument(doc) {
    _prepareDocumentOpen?.(doc.session_id);
    closeLibrary();
    if (!doc.session_id) {
      await _loadDocument(doc.id);
      return;
    }
    const currentSessionId = sessionModule && sessionModule.getCurrentSessionId();
    if (doc.session_id !== currentSessionId) {
      await sessionModule.selectSession(doc.session_id);
    }
    await _loadDocument(doc.id);
  }

  async function libraryEditDocument(doc) {
    const modal = document.getElementById('doclib-modal');
    if (!modal || !_openInLibraryHost) { await libraryOpenDocument(doc); return; }
    const body = modal.querySelector('.modal-body');
    let host = modal.querySelector('#doclib-doc-editor');
    if (!host) {
      host = document.createElement('div');
      host.id = 'doclib-doc-editor';
      host.className = 'doclib-doc-editor';
      body.appendChild(host);
    }
    host.dataset.docId = String(doc.id);
    modal.querySelectorAll('[data-doclib-panel]').forEach(p => { p.style.display = 'none'; });
    modal.classList.add('doclib-editing');
    await _openInLibraryHost(doc.id, host, { onLeave: _libraryLeaveEditor });
  }

  async function libraryCreateDocument() {
    try {
      await libraryEditDocument(await apiJson(`${API_BASE}/api/document`, {
        body: { title: 'Untitled', language: 'markdown', content: '' },
      }));
    } catch (e) {
      console.error('Failed to create document:', e);
      if (uiModule) uiModule.showError('Failed to create document');
    }
  }

  function _libraryLeaveEditor() {
    const modal = document.getElementById('doclib-modal');
    if (!modal) return;
    modal.classList.remove('doclib-editing');
    modal.querySelector('#doclib-doc-editor')?.remove();
    const tab = modal.querySelector('.lib-tab.active')?.dataset.doclibTab || 'documents';
    const panel = modal.querySelector(`[data-doclib-panel="${tab}"]`);
    if (panel) panel.style.display = 'flex';
    if (tab === 'documents' && _libraryOpen) _docsKit?.reload({ keepScroll: true });
  }

  window.addEventListener('outis:documents-changed', () => {
    const modal = document.getElementById('doclib-modal');
    const tab = modal?.querySelector('.lib-tab.active')?.dataset.doclibTab || 'documents';
    if (_libraryOpen && tab === 'documents' && !modal?.classList.contains('doclib-editing')) _docsKit?.reload({ keepScroll: true });
  });

  /** Open document in its linked session. */
  async function libraryOpenInSession(doc) {
    if (!doc.session_id) return;
    _prepareDocumentOpen?.(doc.session_id);
    closeLibrary();

    const currentSessionId = sessionModule && sessionModule.getCurrentSessionId();
    if (doc.session_id !== currentSessionId) {
      await sessionModule.selectSession(doc.session_id);
    }

    await _loadDocument(doc.id);
    _syncDocIndicator();
  }

  /** Copy library document into current chat. Single doc moves. */
  async function libraryImportDocument(doc) {
    let sessionId = sessionModule && sessionModule.getCurrentSessionId();
    if (!sessionId) {
      if (sessionModule && sessionModule.hasPendingChat && sessionModule.hasPendingChat()) {
        const ok = await sessionModule.materializePendingSession();
        if (ok) sessionId = sessionModule.getCurrentSessionId();
      }
      if (!sessionId) {
        const curModel = sessionModule.getCurrentModel ? sessionModule.getCurrentModel() : null;
        const sessions = sessionModule ? sessionModule.getSessions() : [];
        const currentId = sessionModule.getCurrentSessionId ? sessionModule.getCurrentSessionId() : null;
        const current = sessions.find(s => s.id === currentId);
        const withModel = sessions.filter(s => s.endpoint_url && s.model);
        const match = (current?.endpoint_url && current?.model ? current : null)
          || (curModel && withModel.find(s => s.model === curModel))
          || withModel[0];
        if (match) {
          sessionModule.createDirectChat(match.endpoint_url, match.model, match.endpoint_id);
          const ok = await sessionModule.materializePendingSession();
          if (ok) sessionId = sessionModule.getCurrentSessionId();
        }
      }
      if (!sessionId) {
        if (uiModule) uiModule.showError('Could not start a chat');
        return false;
      }
    }
    try {
      const src = await apiJson(`${API_BASE}/api/document/${doc.id}`, { fallback: 'Failed to fetch document' });

      let baseTitle = src.title || doc.title || 'Untitled';
      const existingTitles = new Set();
      const docs = _getDocs();
      for (const [, d] of docs) {
        if (d.sessionId === sessionId && d.title) existingTitles.add(d.title);
      }
      if (existingTitles.has(baseTitle)) {
        const root = baseTitle.replace(/\s*\(\d+\)$/, '');
        let n = 2;
        while (existingTitles.has(root + ' (' + n + ')')) n++;
        baseTitle = root + ' (' + n + ')';
      }

      const created = await apiJson(`${API_BASE}/api/document`, {
        body: {
          session_id: sessionId,
          title: baseTitle,
          language: src.language || doc.language || 'markdown',
          content: src.current_content || '',
          copy_of: src.id || doc.id,
        },
        fallback: 'Failed to create document',
      });
      closeLibrary();
      _addDocToTabs(created, sessionId);
      if (!_isOpenFn()) _openPanel();

      _switchToDoc(created.id);
      _syncDocIndicator();
      if (uiModule) uiModule.showToast('Document copied to this chat');
      return true;
    } catch (e) {
      console.error('Failed to import document:', e);
      if (uiModule) uiModule.showError('Failed to copy the document to the chat');
      return false;
    }
  }

  // ── Library bulk operations (kit select actions: ids in, Undo out) ───

  async function libraryDeleteSingle(docId) {
    try {
      const { confirmDocDelete } = await import('./referenceDialog.js');
      if (!(await confirmDocDelete(docId))) return;
    } catch (_) { /* no check: delete as before */ }
    try {
      await apiJson(`${API_BASE}/api/document/${docId}`, { method: 'DELETE' });
      clearDocLinkCache();
      _docsKit?.remove(String(docId));
      undoToast('Document moved to Trash', 'documents', docId, { onRestored: () => _docsKit?.reload({ keepScroll: true }) });
    } catch (e) {
      uiModule?.showError(`Failed to delete document: ${e.message || e}`);
    }
  }

  async function libraryBulkDelete(ids) {
    if (!ids.length) return false;
    const linked = await import('./referenceDialog.js').then(m => m.linkingPagesNote(new Set(ids))).catch(() => '');
    if (linked) {
      const ok = await uiModule.styledConfirm(`Move ${ids.length} document${ids.length !== 1 ? 's' : ''} to Trash? ${linked}`,
        { confirmText: 'Move to Trash', danger: true });
      if (!ok) return false;
    }
    const moved = [];
    let failed = 0;
    for (const id of ids) {
      try {
        await apiJson(`${API_BASE}/api/document/${id}`, { method: 'DELETE' });
        moved.push(id);
      } catch (e) { failed++; console.warn('Delete failed for', id, e); }
    }
    if (moved.length) clearDocLinkCache();
    if (failed) uiModule?.showError(`${failed} document${failed !== 1 ? 's' : ''} not moved to Trash`);
    if (!moved.length) return false;
    return {
      message: `Moved ${moved.length} document${moved.length !== 1 ? 's' : ''} to Trash`,
      undo: async () => { for (const id of moved) { try { await restoreFromTrash('documents', id); } catch (_) { /* purged */ } } },
    };
  }

  async function libraryBulkClone(ids) {
    const docs = _docsKit ? _docsKit.items() : [];
    let done = 0, failed = 0;
    for (const id of ids) {
      const doc = docs.find(d => String(d.id) === String(id));
      if (!doc) { failed++; continue; }
      try {
        const ok = await libraryImportDocument(doc);
        if (ok === false) failed++; else done++;
      } catch { failed++; }
    }
    if (uiModule) {
      const msg = failed > 0
        ? `Copied ${done} to the chat · ${failed} failed`
        : `Copied ${done} document${done !== 1 ? 's' : ''} to the chat`;
      (failed > 0 ? uiModule.showError : uiModule.showToast)(msg);
    }
  }

  async function libraryBulkExport(ids) {
    if (!ids.length) return;
    if (ids.length > 5) {
      try {
        uiModule?.showToast(`Zipping ${ids.length} documents…`);
        const res = await fetch(`${API_BASE}/api/documents/export-zip`, {
          method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ids }),
        });
        await throwIfNotOk(res, 'Zip export failed');
        _download(await res.blob(), 'documents.zip');
        uiModule?.showToast(`Exported ${ids.length} documents (zip)`);
      } catch (e) {
        uiModule?.showError('Failed to create zip');
      }
      return;
    }
    const docs = await Promise.all(ids.map(async id => {
      try { return await apiJson(`${API_BASE}/api/document/${id}`); } catch (e) {
        console.error('Failed to export document:', id, e);
        return null;
      }
    }));
    for (const doc of docs) {
      if (!doc) continue;
      const exported = _documentExport(doc, DOC_EXT);
      _download(new Blob([exported.content], { type: exported.type }), exported.filename);
    }
    uiModule?.showToast(`Exported ${ids.length} document${ids.length !== 1 ? 's' : ''}`);
  }

  /** Lazy-load SheetJS. */
  let _xlsxReady = null;
  function ensureXLSX() {
    if (_xlsxReady) return _xlsxReady;
    if (window.XLSX) return (_xlsxReady = Promise.resolve());
    _xlsxReady = new Promise((resolve, reject) => {
      const s = document.createElement('script');
      s.src = '/static/lib/xlsx.full.min.js';
      s.onload = resolve;
      s.onerror = () => reject(new Error('Failed to load XLSX library'));
      document.head.appendChild(s);
    });
    return _xlsxReady;
  }

  let _mammothReady = null;
  function ensureMammoth() {
    if (_mammothReady) return _mammothReady;
    if (window.mammoth) return (_mammothReady = Promise.resolve());
    _mammothReady = new Promise((resolve, reject) => {
      const s = document.createElement('script');
      s.src = '/static/lib/mammoth.browser.min.js';
      s.onload = resolve;
      s.onerror = () => reject(new Error('Failed to load DOCX library'));
      document.head.appendChild(s);
    });
    return _mammothReady;
  }

  /** Read file: text, spreadsheet, DOCX. */
  async function readFileContent(file) {
    const name = file.name.toLowerCase();
    const isSpreadsheet = name.endsWith('.xlsx') || name.endsWith('.xls') || name.endsWith('.ods');
    const isDocx = name.endsWith('.docx');

    if (isSpreadsheet) {
      await ensureXLSX();
      const buf = await file.arrayBuffer();
      const wb = window.XLSX.read(buf, { type: 'array' });
      const parts = [];
      for (const sheetName of wb.SheetNames) {
        if (wb.SheetNames.length > 1) parts.push(`# Sheet: ${sheetName}`);
        parts.push(window.XLSX.utils.sheet_to_csv(wb.Sheets[sheetName]));
      }
      return parts.join('\n\n');
    }

    if (isDocx) {
      await ensureMammoth();
      const buf = await file.arrayBuffer();
      const result = await window.mammoth.convertToHtml({ arrayBuffer: buf });
      return htmlToMarkdown(result.value);
    }

    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsText(file);
    });
  }

  /** "Importing n/N…" working chip after the Import button, or after the toolbar's More button when Import sits
   *  in its menu (toast when neither shows). {set(n, total), done()} */
  function _importChip(btn) {
    let box = null;
    let toasted = false;
    const since = new Date().toISOString();
    const shown = (el) => !!(el?.isConnected && el.offsetParent);
    const set = (n, total) => {
      const anchor = shown(btn) ? btn : (shown(btn?.parentElement?._libFit?.more) ? btn.parentElement._libFit.more : null);
      if (!box && !anchor) {
        if (!toasted && uiModule) uiModule.showToast(`Importing ${total} file${total !== 1 ? 's' : ''}…`, { history: false });
        toasted = true;
        return;
      }
      if (!box) {
        box = document.createElement('span');
        box.className = 'status-work doclib-import-work';
        box.dataset.libKeep = '';  // never folded into More
        anchor.insertAdjacentElement('afterend', box);
      }
      box.querySelectorAll('.status-elapsed').forEach(x => ticker.remove(x));
      box.innerHTML = statusChipHtml({ key: 'doc_import:library', kind: 'doc_import', state: 'running',
        label: `Importing ${n}/${total}…`, started_at: since }, { action: false, progress: false, compact: true });
      mountStatus(box);
    };
    const done = () => {
      box?.querySelectorAll('.status-elapsed').forEach(x => ticker.remove(x));
      box?.remove();
      box = null;
    };
    return { set, done };
  }

  /** Import files into document library; `onProgress(n, total)` before each file. */
  async function libraryImportFiles(fileList, onProgress = null) {
    const EXT_TO_LANG = {
      '.py': 'python', '.js': 'javascript', '.ts': 'typescript',
      '.html': 'html', '.htm': 'html', '.css': 'css', '.md': 'markdown',
      '.json': 'json', '.yml': 'yaml', '.yaml': 'yaml', '.sh': 'bash',
      '.bash': 'bash', '.sql': 'sql', '.rs': 'rust', '.go': 'go',
      '.java': 'java', '.c': 'c', '.cpp': 'cpp', '.h': 'c', '.hpp': 'cpp',
      '.rb': 'ruby', '.php': 'php', '.xml': 'xml',
      '.toml': 'toml', '.ini': 'ini', '.txt': '', '.log': '',
      '.cfg': 'ini', '.conf': 'ini', '.env': '', '.jsx': 'javascript',
      '.tsx': 'typescript', '.vue': 'html', '.svelte': 'html',
      '.scss': 'css', '.sass': 'css', '.less': 'css',
      '.csv': 'csv', '.tsv': 'csv',
      '.xlsx': 'csv', '.xls': 'csv', '.ods': 'csv',
      '.docx': 'docx',
    };

    let imported = 0;
    let hiddenTotal = 0;
    let failed = 0;
    let _firstErr = '';

    let _n = 0;
    for (const file of fileList) {
      _n++;
      try { onProgress?.(_n, fileList.length); } catch (_) { /* chip only */ }
      try {
        const name = file.name;
        const dotIdx = name.lastIndexOf('.');
        const ext = dotIdx >= 0 ? name.slice(dotIdx).toLowerCase() : '';
        const baseTitle = dotIdx > 0 ? name.slice(0, dotIdx) : name;
        const language = EXT_TO_LANG[ext] !== undefined ? EXT_TO_LANG[ext] : null;

        const isSpreadsheet = ['.xlsx', '.xls', '.ods'].includes(ext);
        const isPdf = ext === '.pdf';
        const isDocx = ext === '.docx';
        if (_LIB_BINARY_IMPORT_EXTS.includes(ext)) {
          throw new Error(`${ext} files can't be imported yet; save as .docx, .pdf, .md or .txt`);
        }

        if (isPdf) {
          const fd = new FormData();
          fd.append('file', file);
          await apiJson(`${API_BASE}/api/documents/import-pdf`, { form: fd, fallback: 'PDF import failed' });
          imported++;
          continue;
        }

        if (_LIB_CONVERT_IMPORT_EXTS.includes(ext)) {
          const fd = new FormData();
          fd.append('file', file);
          const out = await apiJson(`${API_BASE}/api/documents/import-convert`, { form: fd, fallback: `${ext.slice(1).toUpperCase()} import failed` });
          hiddenTotal += Number(out?.source_hidden) || 0;
          imported++;
          continue;
        }

        if (isDocx || _LIB_OFFICE_IMPORT_EXTS.includes(ext)) {
          const fd = new FormData();
          fd.append('file', file);
          fd.append('mode', 'rich');
          const route = isDocx ? 'import-docx' : 'import-office';
          await apiJson(`${API_BASE}/api/documents/${route}`, { form: fd, fallback: 'DOCX import failed' });
          imported++;
          continue;
        }

        if (isSpreadsheet) {
          await ensureXLSX();
          const buf = await file.arrayBuffer();
          const wb = window.XLSX.read(buf, { type: 'array' });
          for (const sheetName of wb.SheetNames) {
            const csv = window.XLSX.utils.sheet_to_csv(wb.Sheets[sheetName]);
            if (!csv.trim()) continue;
            const sheetTitle = wb.SheetNames.length > 1
              ? `${baseTitle} - ${sheetName}` : baseTitle;
            await apiJson(`${API_BASE}/api/document`, { body: { title: sheetTitle, language: 'csv', content: csv, imported: true }, fallback: 'Server error' });
          }
          imported++;
        } else {
          const content = await readFileContent(file);
          if (_libLooksBinary(content)) throw new Error(`${name} looks like a binary file, not text`);
          await apiJson(`${API_BASE}/api/document`, { body: { title: baseTitle, language, content, imported: true }, fallback: 'Server error' });
          imported++;
        }
      } catch (e) {
        console.error('Failed to import file:', file.name, e);
        if (!_firstErr) _firstErr = (e && e.message) || String(e);
        failed++;
      }
    }

    const msg = `Imported ${imported} file${imported !== 1 ? 's' : ''}` +
      (failed ? `, ${failed} failed${_firstErr ? ' — ' + _firstErr : ''}` : '');
    if (failed && uiModule) uiModule.showError(msg);
    else if (uiModule) uiModule.showToast(msg);
    if (hiddenTotal) setTimeout(() => sourceHiddenToast(hiddenTotal), failed ? 0 : 1300);
    await _docsKit?.reload();
  }


  function _openDeepResearch() {
    lazyOpen(() => import('../research/panel.js?v=20261027b9'), mod => {
      const open = mod.openPanel || (mod.default && mod.default.openPanel);
      if (open) open();
    }, 'Research');
  }

  export function openLibrary(opts) {
    if (!_esc) {
      import('../ui/boot/lazyModules.js').then(L => L.loaded('document', { label: 'Library' })).then(() => openLibrary(opts))
        .catch(err => console.error('[library] documents/index.js failed to load', err));
      return;
    }
    if (opts && opts.tab) {
      if (opts.tab === 'research') {
        if (_libraryOpen) closeLibrary();
        _openDeepResearch();
        return;
      }
    }
    if (_libraryOpen) {
      const existing = document.getElementById('doclib-modal');
      if (!existing || existing.classList.contains('hidden')) {
        if (existing) existing.remove();
        _libraryOpen = false;
      } else {
        if (opts && opts.tab) existing.querySelector(`[data-doclib-tab="${opts.tab}"]`)?.click();
        return;
      }
    }
    _libraryOpen = true;
    _libraryReturnFocus = focusReturner();

    document.querySelectorAll('#doclib-modal').forEach(m => m.remove());
    _libraryAbort?.abort();
    _libraryAbort = new AbortController();

    const modal = document.createElement('div');
    modal.className = 'modal';
    modal.id = 'doclib-modal';
    modal.innerHTML = `
      <div class="modal-content doclib-modal-content tool-window" role="dialog" aria-modal="false" aria-labelledby="doclib-header-title">
        <div class="modal-header">
          <h4 id="doclib-header-title">${windowIcon(windowByKey('library'), { size: 14 })}<span id="doclib-header-text">Library</span></h4>
          ${settingsGearHtml('library', 'Library')}
          ${closeButtonHtml('doclib-close', 'Close Library')}
        </div>
        <div class="lib-tabs" id="doclib-lib-tabs" style="padding:0 10px;">
          <button class="lib-tab active" data-doclib-tab="wiki" aria-controls="doclib-panel-wiki">${icon(CONCEPT.library, { size: 12, attrs: 'style="vertical-align:-1px;margin-right:3px;"' })}Wiki</button>
          <button class="lib-tab" data-doclib-tab="items" aria-controls="doclib-panel-items">${icon('list-checks', { size: 12, attrs: 'style="vertical-align:-1px;margin-right:3px;"' })}Open items</button>
          <button class="lib-tab" data-doclib-tab="formats" aria-controls="doclib-panel-formats">${icon('layout-template', { size: 12, attrs: 'style="vertical-align:-1px;margin-right:3px;"' })}Formats</button>
          <button class="lib-tab" data-doclib-tab="graph" aria-controls="doclib-panel-graph">${icon('graph', { size: 12, attrs: 'style="vertical-align:-1px;margin-right:3px;"' })}Graph</button>
          <button class="lib-tab" data-doclib-tab="documents" aria-controls="doclib-panel-documents">${icon('file-text', { size: 12, attrs: 'style="vertical-align:-1px;margin-right:3px;"' })}Documents</button>
          <button class="lib-tab" data-doclib-tab="gallery" aria-controls="doclib-panel-gallery">${icon(CONCEPT.gallery, { size: 12, attrs: 'style="vertical-align:-1px;margin-right:3px;"' })}Gallery</button>
        </div>
        <div class="modal-body" style="display:flex;flex-direction:column;gap:10px;overflow:hidden;">
          <div id="doclib-panel-wiki" data-doclib-panel="wiki" class="admin-card doclib-wiki-panel" style="flex:1;display:flex;flex-direction:column;overflow:hidden;"></div>
          <div id="doclib-panel-items" data-doclib-panel="items" class="admin-card doclib-wiki-panel" style="display:none;flex:1;flex-direction:column;overflow:hidden;"></div>
          <div id="doclib-panel-formats" data-doclib-panel="formats" class="admin-card doclib-wiki-panel" style="display:none;flex:1;flex-direction:column;overflow:hidden;"></div>
          <div id="doclib-panel-graph" data-doclib-panel="graph" class="admin-card doclib-wiki-panel doclib-graph-panel" style="display:none;flex:1;flex-direction:column;overflow:hidden;"></div>
          <div id="doclib-panel-documents" data-doclib-panel="documents" class="admin-card doclib-docs-panel" style="display:none;flex:1;flex-direction:column;overflow:hidden;"></div>
          <div id="doclib-panel-gallery" data-doclib-panel="gallery" class="admin-card doclib-gallery-panel" style="display:none;flex:1;flex-direction:column;overflow:hidden;"></div>
        </div>
      </div>
    `;
    document.body.appendChild(modal);
    _drawTabCounts(modal, seenCounts.get().counts);
    _offSeenCounts?.();
    const offSeen = seenCounts.onChange(({ counts }) => _drawTabCounts(modal, counts || {}));
    const offAsked = onOpenQuestions(() => _drawTabCounts(modal, seenCounts.get().counts));
    _offSeenCounts = () => { offSeen?.(); offAsked(); };
    const _tabStrip = enhanceTabStrip(modal.querySelector('#doclib-lib-tabs'), { tabSelector: '[data-doclib-tab]', label: 'Library sections' });
    const docsKit = _mountDocs(modal.querySelector('#doclib-panel-documents'));
    let docsShown = false;

    {
      const content = modal.querySelector('.modal-content');
      const header = modal.querySelector('.modal-header');
      if (content && header) {
        const saved = Storage.getJSON('doclib-pos', null);
        if (saved && saved.fullscreen) {
          Storage.remove('doclib-pos');
        } else if (saved && saved.left && saved.top) {
          content.style.position = 'fixed';
          content.style.left = saved.left;
          content.style.top = saved.top;
          content.style.margin = '0';
          requestAnimationFrame(() => {
            const r = content.getBoundingClientRect();
            if (r.right > window.innerWidth) content.style.left = Math.max(0, window.innerWidth - r.width - 8) + 'px';
            if (r.bottom > window.innerHeight) content.style.top = Math.max(0, window.innerHeight - r.height - 8) + 'px';
            if (r.left < 0) content.style.left = '8px';
            if (r.top < 0) content.style.top = '8px';
          });
        }
        // No top-edge fullscreen snap (breaks dense rows); side docking ok.
        const FS_CLASS = 'doclib-fullscreen';
        const enterFullscreen = () => {
          if (modal.classList.contains(FS_CLASS)) return;
          modal.classList.add(FS_CLASS);
          content.style.position = 'fixed';
          content.style.left = '0';
          content.style.top = '0';
          content.style.right = '0';
          content.style.bottom = '0';
          content.style.width = '100vw';
          content.style.maxWidth = '100vw';
          content.style.height = '100vh';
          content.style.maxHeight = '100vh';
          content.style.borderRadius = '0';
          content.style.margin = '0';
          content.style.transform = 'none';
          Storage.setJSON('doclib-pos', { fullscreen: true });
        };
        const exitFullscreen = (cx, cy) => {
          if (!modal.classList.contains(FS_CLASS)) return;
          modal.classList.remove(FS_CLASS);
          content.style.width = '';
          content.style.maxWidth = '';
          content.style.height = '';
          content.style.maxHeight = '';
          content.style.borderRadius = '';
          content.style.right = '';
          content.style.bottom = '';
          const r0 = content.getBoundingClientRect();
          const w = r0.width || Math.min(900, window.innerWidth * 0.92);
          content.style.left = Math.max(8, cx - w / 2) + 'px';
          content.style.top = Math.max(8, cy - 20) + 'px';
        };
        makeWindowDraggable(modal, {
          content,
          header,
          fsClass: FS_CLASS,
          skipSelector: '.modal-close',
          onEnterFullscreen: enterFullscreen,
          onExitFullscreen: exitFullscreen,
          enableFullscreen: false,
          onDragEnd: () => {
            Storage.setJSON('doclib-pos', { left: content.style.left, top: content.style.top });
          },
        });
      }
    }

    document.getElementById('doclib-close').addEventListener('click', closeLibrary);

    const _tabBtns = modal.querySelectorAll('[data-doclib-tab]');
    let _activeLibTab = [..._tabBtns].some(b => b.dataset.doclibTab === opts?.tab) ? opts.tab : 'wiki';
    const _tabPanels = modal.querySelectorAll('[data-doclib-panel]');

    function _switchLibTab(tab) {
      if (modal.classList.contains('doclib-editing')) {
        modal.classList.remove('doclib-editing');
        const host = modal.querySelector('#doclib-doc-editor');
        if (host) host.style.display = 'none';
        Promise.resolve(_closeLibraryHost?.({ resume: true, notify: false })).finally(() => host?.remove());
      }
      if (_activeLibTab === 'formats' && tab !== 'formats') unmountFormats();
      _activeLibTab = tab;
      _tabBtns.forEach(b => b.classList.toggle('active', b.dataset.doclibTab === tab));
      _tabPanels.forEach(p => {
        if (p.dataset.doclibPanel === tab) {
          p.style.display = 'flex';
        } else {
          p.style.display = 'none';
        }
      });
      _tabStrip?.sync();
      modal.querySelector(`[data-doclib-panel="${tab}"]`)?.querySelectorAll('.lib-fit')
        .forEach(bar => bar._libFit?.layout());
      if (tab === 'documents') { docsKit.layoutBar(); if (docsShown) docsKit.reload({ keepScroll: true }); docsShown = true; }
      else if (tab === 'wiki') mountWiki(document.getElementById('doclib-panel-wiki'));
      else if (tab === 'items') mountItems(document.getElementById('doclib-panel-items'));
      else if (tab === 'formats') mountFormats(document.getElementById('doclib-panel-formats'));
      else if (tab === 'graph') mountGraph(document.getElementById('doclib-panel-graph'));
      else if (tab === 'gallery') _mountGalleryPane(document.getElementById('doclib-panel-gallery'));
    }

    _tabBtns.forEach(btn => {
      btn.addEventListener('click', () => _switchLibTab(btn.dataset.doclibTab));
    });

    _switchLibTab(_activeLibTab);
    watchLibrary(modal, { openDocument: (id) => openDocumentInLibrary(id) });

    document.addEventListener('trash:restored', (e) => {
      if (e.detail?.source === 'documents' && document.getElementById('doclib-modal')) _docsKit?.reload({ keepScroll: true });
    }, { signal: _libraryAbort.signal });

    modal.addEventListener('click', (e) => {
      if (uiModule.isTouchInsideModal()) return;
      if (e.target === modal) closeLibrary();
    });

    // Escape via ui.js arbiter; Library editor is inner layer. In a field, window keydown runs same steps.
    _libraryEscHandler = _bindLibraryEscape(modal);


    _libraryLiveOn(true);
    if (!isPhone()) {
      const searchInput = docsKit.bar.querySelector('#doclib-search');
      if (_activeLibTab === 'documents' && searchInput) {
        searchInput.focus();
        markEscCloses(searchInput);
      } else focusIntoWindow(modal, { always: true });
    }
  }

  export function closeLibrary() {
    if (!_libraryOpen) return;
    _libraryOpen = false;
    _libraryLiveOn(false);
    _libraryAbort?.abort();
    _libraryAbort = null;
    if (_isLibraryHostOpen?.()) _closeLibraryHost?.();
    unmountWiki();
    unmountFormats();
    unmountItems();
    unmountGraph();
    _unmountGalleryPane?.();
    _unmountGalleryPane = null;
    _docsKit?.destroy();
    _docsKit = null;
    _offSeenCounts?.();
    _offSeenCounts = null;

    const modal = document.getElementById('doclib-modal');
    if (modal) {
      _libraryReturnFocus?.(modal);
      _libraryReturnFocus = null;
      const content = modal.querySelector('.modal-content, .doclib-modal-content');
      if (content) {
        content.classList.add('modal-closing');
        content.addEventListener('animationend', () => modal.remove(), { once: true });
        setTimeout(() => { if (modal.parentElement) modal.remove(); }, 250);
      } else {
        modal.remove();
      }
    }

    if (_libraryEscHandler) {
      _libraryEscHandler.drop();
      _libraryEscHandler = null;
    }

  }

  export function isLibraryOpen() {
    return _libraryOpen;
  }

bindLibrary((opts) => openLibrary(opts), { openDocument: (id, opts) => openDocumentInLibrary(id, opts) });

/** Open document `id` in Library editor; `page` = PDF page to scroll to. */
export async function openDocumentInLibrary(id, { page = 0 } = {}) {
  if (!id) return;
  if (page) window.documentModule?.setPendingPdfPage?.(id, page);
  openLibrary({ tab: 'documents' });
  await libraryEditDocument({ id });
  if (page) window.documentModule?.setPendingPdfPage?.(id, page);
}

/** New blank document in Library editor. */
export async function createDocumentInLibrary() {
  openLibrary({ tab: 'documents' });
  await libraryCreateDocument();
}

/** Note CSS-hidden import text, with Open Trust. */
export function sourceHiddenToast(count) {
  const n = Number(count) || 0;
  if (n <= 0 || !uiModule) return;
  uiModule.showToast(`${n} passage${n === 1 ? ' was' : 's were'} hidden on the source page; see Trust`, {
    duration: 8000, action: 'Open Trust',
    onAction: () => lazyOpen(() => import('../trust/review.js'), m => m.openTrust(), 'Trust'),
    replay: { kind: 'open-trust', args: {} },
  });
}
