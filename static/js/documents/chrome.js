/** Document editor: header actions, run / copy, tab menu, moving documents between chats and the Library host. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import codeRunnerModule from '../chat/codeRunner.js?v=20261027b9';
import { closeLibrary } from './library.js?v=20261027b9';
import { bindMenuDismiss, dismissOrRemove, dismissTopMenu, toggledEscapeLayer } from '../ui/window/escMenuStack.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { sendDocumentToWiki, wikiPageFor, openWikiPage } from './docToWiki.js';
import documentComments from './comments.js?v=20261111k1';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { copyText } from '../ui/widgets/clipboard.js';
import { placeNear } from '../ui/widgets/placement.js';
import { _autoCreateSession, addDocToTabs, loadDocument, loadSessionDocs } from './crud.js';
import { _emailRichbodyActive } from './emailBody.js';
import { _sendSignedReply } from './emailSend.js';
import { deleteActiveDocument, showExportMenu } from './exportImport.js';
import { openPanel } from './panel.js';
import { _pdfViewState, _renderPdfPane, _saveActiveDocBeforeExport } from './pdfPane.js';
import { toggleCsvPreview, toggleDocxPreview, toggleHtmlPreview, toggleMarkdownPreview } from './previews.js';
import { _hideRichSelectionToolbar, _hideRichSlashMenu, _richSelectionToolbar, _richSlashMenu } from './richTools.js';
import { _closeVersionPanel, _stopRevisionPoll, saveDocument } from './save.js';
import { _selections, clearSelection } from './selection.js';
import { API_BASE, _autoSaveDebounce, _hasViewToggle, _isDocxLang, _isRenderLang, _isRichTextLang, _libraryHostDeferredLoad, _libraryHostResume, _setAutoSaveDebounce, _setLastSessionId, _setLibraryHostDeferNoted, _setLibraryHostDeferredLoad, _setLibraryHostResume, activeDocId, docs, isOpen, setActiveDocId, setIsOpen } from './state.js';
import { _closeDocumentOutline, _documentOutlineEntries, _documentOutlineSupported } from './status.js';
import { _isDiscardableBlankDraft, _isFormBackedDoc, _markDocVisibleState, _syncDocIndicator, closeTab, prepareDocumentOpen, renderTabs, saveCurrentToMap, switchToDoc } from './tabs.js';
import { _syncDocumentToolbarSeparators } from './toolbar.js';
import { docEditor } from './editorPort.js';
  export let _paneHost = 'chat';
  export let _libraryHostEl = null;
  export let _libraryHostOnLeave = null;
  export let _libraryHostBackLabel = 'Documents';
  export let _libraryHostDocId = null;
  let _libraryHostKeepDoc = false;

  {
    const s = document.createElement('style');
    s.id = 'doc-tab-menu-styles';
    s.textContent = `.doc-tab-menu-btn{background:none!important;border:none!important;outline:none!important;box-shadow:none!important;color:var(--fg);opacity:0.25;cursor:pointer;padding:2px 4px!important;height:auto!important;line-height:1;transition:opacity .15s;flex-shrink:0;-webkit-appearance:none;appearance:none}.doc-tab-menu-btn:focus,.doc-tab-menu-btn:active{outline:none!important;box-shadow:none!important;background:none!important}.doc-tab:hover .doc-tab-menu-btn{opacity:.5}.doc-tab-menu-btn:hover{opacity:1!important}.doc-tab-dropdown .dropdown-item-compact{padding:6px 8px;border-radius:6px;cursor:pointer;white-space:nowrap;border-bottom:none;display:flex;align-items:center;gap:10px;font-size:var(--text-xs)}.doc-tab-dropdown .dropdown-item-compact:hover{background:color-mix(in srgb,var(--fg) 8%,transparent)}.doc-tab-dropdown .dropdown-item-compact .dropdown-icon{width:14px;height:14px;display:flex;align-items:center;justify-content:center;flex-shrink:0;opacity:0.5}.doc-tab-dropdown .dropdown-divider{height:1px;margin:3px 0;background:color-mix(in srgb,var(--border) 40%,transparent)}.doc-tab-action-delete{color:var(--red)!important}.doc-tab-action-delete .dropdown-icon{opacity:0.7!important}`;
    document.head.appendChild(s);
  }

  function _syncHeaderBarVisibility() {
    const hdr = document.getElementById('doc-editor-actions');
    if (!hdr) return;
    if (docs.get(activeDocId)?.language === 'email') { hdr.style.display = 'none'; return; }
    const vis = (id) => {
      const e = document.getElementById(id);
      if (!e || !e.parentElement) return false;
      if (!hdr.contains(e)) return false;
      return e.style.display !== 'none';
    };
    const visible = vis('doc-stream-indicator')
      || vis('doc-version-badge')
      || vis('doc-export-pdf-btn')
      || vis('doc-pdf-view-btn');
    hdr.style.display = visible ? '' : 'none';
  }

  export function _syncHeaderActions() {
    const actionBtn = document.getElementById('doc-header-preview-btn');
    const exportBtn = document.getElementById('doc-export-pdf-btn');
    const pdfViewBtn = document.getElementById('doc-pdf-view-btn');
    const pdfPane = document.getElementById('doc-pdf-view');
    const langSelect = document.getElementById('doc-language-select');
    const live = docEditor()?.value
      || docs.get(activeDocId)?.content
      || '';
    const isForm = _isFormBackedDoc(live);
    const _copyBtn = document.getElementById('doc-footer-copy-btn');
    if (_copyBtn) {
      const _ad = docs.get(activeDocId);
      const _replyable = !!(_ad && _ad.sourceEmailUid && _ad.sourceEmailFolder);
      if (_replyable && _copyBtn.dataset.mode !== 'reply') {
        _copyBtn.dataset.mode = 'reply';
        _copyBtn.title = 'Reply to the sender with this filled file attached';
        _copyBtn.innerHTML = svgIcon('paperclip', { size: 13, attrs: 'style="color:var(--fg);"' }) + 'Attach';
      } else if (!_replyable && _copyBtn.dataset.mode !== 'save') {
        _copyBtn.dataset.mode = 'save';
        _copyBtn.title = 'Save new version';
        _copyBtn.innerHTML = svgIcon('save', { size: 13 }) + 'Save';
      }
    }
    if (exportBtn) exportBtn.style.display = 'none';
    if (pdfViewBtn) pdfViewBtn.style.display = 'none';
    if (true) {
      const explicit = _pdfViewState.get(activeDocId);
      const active = isForm && explicit !== false;
      if (isForm && langSelect) {
        const want = active ? 'pdf' : 'markdown';
        if (langSelect.value !== want) langSelect.value = want;
      }
      if (pdfPane) {
        if (active) {
          if (pdfPane.style.display === 'none') {
            const wrap = document.getElementById('doc-editor-wrap');
            if (wrap) wrap.style.display = 'none';
            pdfPane.style.display = '';
            _renderPdfPane();
          }
        } else if (pdfPane.style.display !== 'none') {
          pdfPane.style.display = 'none';
          pdfPane.innerHTML = '';
          const wrap = document.getElementById('doc-editor-wrap');
          if (wrap) wrap.style.display = '';
        }
      }
    }
    if (!actionBtn) return;

    const lang = (document.getElementById('doc-language-select')?.value || '').toLowerCase();
    const canPreview = ['markdown', 'csv'].includes(lang) || _isRenderLang(lang);
    const canRun = ['javascript', 'js', 'python', 'py', 'bash', 'sh', 'shell', 'zsh'].includes(lang);

    const _eyeIco = svgIcon('eye', { size: 14 });
    const _penIco = svgIcon('square-pen', { size: 14 });
    const _playIco = svgIcon('play-filled', { size: 14 });
    const _codeIco = svgIcon('code', { size: 14 });

    const _mdPreview = document.getElementById('doc-md-preview');
    const _csvPreview = document.getElementById('doc-csv-preview');
    const _htmlPreview = document.getElementById('doc-html-preview');
    const _docxPreview = document.getElementById('doc-docx-preview');
    const _outputPanel = document.getElementById('doc-run-output');
    const _mdActive = _mdPreview && _mdPreview.style.display !== 'none';
    const _csvActive = _csvPreview && _csvPreview.style.display !== 'none';
    const _htmlActive = _htmlPreview && _htmlPreview.style.display !== 'none';
    const _docxActive = _docxPreview && _docxPreview.style.display !== 'none';
    const _richPreviewActive = lang === 'richtext' || lang === 'rich-text'
      ? (_mdPreview && _mdPreview.style.display !== 'none')
      : false;
    const _outputActive = _outputPanel && _outputPanel.style.display !== 'none';

    let show = false;
    actionBtn.classList.remove('active');

    const mdToggle = document.getElementById('doc-md-view-toggle');
    if (mdToggle) mdToggle.style.display = (lang === 'markdown') ? 'inline-flex' : 'none';
    const renderToggle = document.getElementById('doc-render-view-toggle');
    if (renderToggle) {
      renderToggle.style.display = _hasViewToggle(lang) ? 'inline-flex' : 'none';
      const runBtn = renderToggle.querySelector('[data-renderview="run"]');
      if (runBtn) {
        let icon, title;
        if (lang === 'csv') {
          icon = svgIcon('layout-grid', { size: 13, fill: true });
          title = 'Table view';
        } else if (_isRenderLang(lang) || _isDocxLang(lang) || _isRichTextLang(lang)) {
          icon = svgIcon('eye', { size: 13 });
          title = 'Preview';
        } else {
          icon = svgIcon('play-filled', { size: 13 });
          title = 'Run';
        }
        if (runBtn.dataset.lastIcon !== lang) {
          const label = lang === 'csv' ? 'Table' : ((_isRenderLang(lang) || _isDocxLang(lang) || _isRichTextLang(lang)) ? 'Preview' : 'Run');
          renderToggle.setAttribute('aria-label', label === 'Preview' ? 'Edit or preview' : (label === 'Table' ? 'Edit or table view' : 'Code or run'));
          runBtn.innerHTML = `${icon}<span class="md-view-label">${label}</span>`;
          runBtn.title = title;
          runBtn.dataset.lastIcon = lang;
        }
      }
      const codeBtn = renderToggle.querySelector('[data-renderview="code"]');
      if (codeBtn) {
        const codeIco = (lang === 'csv')
          ? svgIcon('square-pen', { size: 13 })
          : svgIcon('code', { size: 13 });
        const codeTitle = (lang === 'csv') ? 'Edit' : 'Edit code';
        if (codeBtn.dataset.lastIcon !== lang) {
          codeBtn.innerHTML = `${codeIco}<span class="md-view-label">Edit</span>`;
          codeBtn.title = codeTitle;
          codeBtn.dataset.lastIcon = lang;
        }
      }
      let _viewActive = false;
      if (lang === 'csv') _viewActive = _csvActive;
      else if (_isRenderLang(lang)) _viewActive = _htmlActive;
      else if (_isDocxLang(lang)) _viewActive = _docxActive;
      else if (_isRichTextLang(lang)) _viewActive = _richPreviewActive;
      else _viewActive = _outputActive;
      const _codeBtn2 = renderToggle.querySelector('[data-renderview="code"]');
      const _runBtn2 = renderToggle.querySelector('[data-renderview="run"]');
      _codeBtn2?.classList.toggle('active', !_viewActive);
      _runBtn2?.classList.toggle('active', _viewActive);
    }

    if (lang === 'markdown') {
      show = false;
      if (mdToggle) {
        const shown = _mdActive ? 'preview' : (docEditor()?.kind || 'source');
        mdToggle.querySelectorAll('[data-mdview]').forEach((opt) => {
          opt.classList.toggle('active', opt.dataset.mdview === shown);
          opt.setAttribute('aria-pressed', String(opt.dataset.mdview === shown));
        });
        const formattedOpt = mdToggle.querySelector('[data-mdview="formatted"]');
        if (formattedOpt) formattedOpt.style.display = isForm ? 'none' : '';
        mdToggle.classList.toggle('is-preview-active', !!_mdActive);
      }
    } else if (lang === 'csv') {
      show = true;
      actionBtn.innerHTML = _csvActive ? _penIco : '<span style="font-size:var(--text-sm);font-weight:600;">⊞</span>';
      actionBtn.title = _csvActive ? 'Edit' : 'Table View';
      if (_csvActive) actionBtn.classList.add('active');
    } else if (_isRenderLang(lang)) {
      show = false;
      if (renderToggle) {
        renderToggle.querySelector('[data-renderview="code"]')?.classList.toggle('active', !_htmlActive);
        renderToggle.querySelector('[data-renderview="run"]')?.classList.toggle('active', _htmlActive);
      }
    } else if (_isDocxLang(lang)) {
      show = false;
      if (renderToggle) {
        renderToggle.querySelector('[data-renderview="code"]')?.classList.toggle('active', !_docxActive);
        renderToggle.querySelector('[data-renderview="run"]')?.classList.toggle('active', _docxActive);
      }
    } else if (_isRichTextLang(lang)) {
      show = false;
      if (renderToggle) {
        renderToggle.querySelector('[data-renderview="code"]')?.classList.toggle('active', !_richPreviewActive);
        renderToggle.querySelector('[data-renderview="run"]')?.classList.toggle('active', _richPreviewActive);
      }
    } else if (canRun) {
      show = true;
      actionBtn.innerHTML = _outputActive ? _codeIco : _playIco;
      actionBtn.title = _outputActive ? 'Hide output' : 'Run';
      if (_outputActive) actionBtn.classList.add('active');
    }

    if (_hasViewToggle(lang)) show = false;
    actionBtn.style.display = show ? '' : 'none';
    document.querySelectorAll('.md-toolbar-edit-only').forEach(el => {
      el.style.display = (lang === 'markdown' && _mdActive) ? 'none' : '';
    });
    const aiWritingButton = document.getElementById('doc-ai-writing-btn');
    if (aiWritingButton) {
      const writingMode = lang === 'email' || lang === 'markdown' || _isRichTextLang(lang);
      aiWritingButton.style.display = writingMode && !(lang === 'markdown' && _mdActive) ? '' : 'none';
    }
    document.querySelectorAll('.md-toolbar-rich-only').forEach(el => {
      el.style.display = _isRichTextLang(lang) ? '' : 'none';
    });
    const richMode = _isRichTextLang(lang);
    const attachButton = document.getElementById('md-toolbar-attach-btn');
    if (attachButton) {
      const paperclip = attachButton.querySelector('.md-attach-paperclip-icon');
      const imageIcon = attachButton.querySelector('.md-attach-image-icon');
      const isEmail = lang === 'email';
      if (paperclip) paperclip.style.display = isEmail ? '' : 'none';
      if (imageIcon) imageIcon.style.display = isEmail ? 'none' : '';
      attachButton.title = isEmail ? 'Attach file' : 'Insert image';
      attachButton.setAttribute('aria-label', attachButton.title);
    }
    const inlineImageButton = document.getElementById('md-toolbar-inline-image-btn');
    if (inlineImageButton) inlineImageButton.style.display = (lang === 'email' || richMode) ? '' : 'none';
    document.querySelectorAll('.md-toolbar-inline-format').forEach(el => {
      el.style.display = (lang === 'email' || richMode) ? '' : 'none';
    });
    const alignButton = document.querySelector('.md-toolbar-align-control[data-dd="align"]');
    if (alignButton) alignButton.style.display = (lang === 'email' || richMode) ? '' : 'none';
    _syncDocumentToolbarSeparators(document.getElementById('md-toolbar-items'));
    const fsBtn = document.getElementById('doc-fontsize-btn');
    if (fsBtn) {
      const doc = activeDocId && docs.get(activeDocId);
      const isPdfDoc = !!(doc && _isFormBackedDoc(doc.content || ''));
      fsBtn.style.display = (isPdfDoc || richMode || (lang === 'markdown' && _mdActive)) ? 'none' : '';
    }
    const redoBtn = document.getElementById('doc-redo-btn');
    if (redoBtn) {
      const doc = activeDocId && docs.get(activeDocId);
      redoBtn.style.display = (doc && _isFormBackedDoc(doc.content || '')) ? 'none' : '';
    }
    const outlineBtn = document.getElementById('doc-outline-toolbar-btn');
    if (outlineBtn) {
      const hasOutline = _documentOutlineSupported() && _documentOutlineEntries().length > 0;
      outlineBtn.style.display = hasOutline ? '' : 'none';
      if (!hasOutline) _closeDocumentOutline();
    }
    const mdToolbar = document.getElementById('doc-md-toolbar');
    if (mdToolbar) {
      mdToolbar.classList.toggle('md-preview-active', lang === 'markdown' && !!_mdActive);
      mdToolbar.classList.toggle('md-write-active', lang === 'markdown' && !_mdActive);
    }
    const stats = document.getElementById('doc-stats');
    if (stats) stats.style.display = (_hasViewToggle(lang) && lang !== 'csv') ? 'none' : '';
    if (_mdPreview) _mdPreview.classList.toggle('md-preview-active', lang === 'markdown' && !!_mdActive);
    if (mdToolbar && mdToolbar._syncOverflow) requestAnimationFrame(mdToolbar._syncOverflow);

    _syncHeaderBarVisibility();
  }

  /** Run document code in browser runner. */
  export function runDocument() {
    const textarea = docEditor();
    if (!textarea) return;

    const code = textarea.value;
    const langSelect = document.getElementById('doc-language-select');
    const lang = (langSelect ? langSelect.value : '').toLowerCase();

    let outputPanel = document.getElementById('doc-run-output');
    if (!outputPanel) {
      outputPanel = document.createElement('div');
      outputPanel.id = 'doc-run-output';
      outputPanel.className = 'doc-run-output';
      const editorWrap = document.getElementById('doc-editor-wrap');
      if (editorWrap) editorWrap.after(outputPanel);
    }
    outputPanel.style.display = 'block';
    outputPanel.innerHTML = '';

    if (!code.trim()) {
      outputPanel.innerHTML = '<pre class="doc-run-error">Nothing to run. Add some code first.</pre>';
      return;
    }

    if (_isRenderLang(lang)) {
      outputPanel.style.display = 'none';
      toggleHtmlPreview();
      return;
    }

    if (!codeRunnerModule) {
      outputPanel.innerHTML = '<pre class="doc-run-error">Code runner not loaded</pre>';
      setTimeout(() => { if (outputPanel) outputPanel.style.display = 'none'; }, 5000);
      return;
    }

    if (lang === 'bash' || lang === 'sh' || lang === 'shell' || lang === 'zsh') {
      codeRunnerModule.runServer(code, outputPanel, 'bash');
      return;
    }

    if (lang === 'python' || lang === 'py') {
      codeRunnerModule.runServer(code, outputPanel, 'python');
      return;
    }

    if (lang === 'javascript' || lang === 'js') {
      codeRunnerModule.runJavaScript(code, outputPanel);
      return;
    }

    outputPanel.innerHTML = '<pre class="doc-run-error">Unsupported language. Supported: bash, python, javascript, html</pre>';
    setTimeout(() => { if (outputPanel) outputPanel.style.display = 'none'; }, 5000);
  }

  export async function copyDocument() {
    const textarea = docEditor();
    if (!textarea || !textarea.value) return;
    if (uiModule && uiModule.copyToClipboard) {
      await uiModule.copyToClipboard(textarea.value);
    } else {
      try {
        await copyText(textarea.value);
      } catch (e) { /* ignore */ }
    }
    if (uiModule) uiModule.showToast('Copied to clipboard');
  }

  /* ── Per-tab context menu ── */

  let _docTabMenu = null;

  const _armDocTabMenuEsc = toggledEscapeLayer(() => _closeDocTabMenu(),
    () => !!_docTabMenu && _docTabMenu.style.display === 'block');
  function _closeDocTabMenu() {
    if (_docTabMenu) { _docTabMenu.style.display = 'none'; }
  }

  if (!window._documentInnerEscapeBound) {
    window._documentInnerEscapeBound = true;
    window.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape' || !isOpen) return;

      // Open doc dialog closes first via escape stack.
      if (document.querySelector('.doc-conflict-overlay')) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation?.();
        dismissTopMenu();
        return;
      }

      // Foreground email owns Escape.
      const emailModal = document.getElementById('email-lib-modal');
      const target = e.target;
      if (emailModal && !emailModal.classList.contains('hidden')
          && !target?.closest?.('.doc-editor-pane, #doc-rich-selection-toolbar, #doc-selection-badge, #doc-md-dd-menu')) {
        return;
      }

      // Pinned selection: first Escape target.
      if (_selections.length > 0) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation?.();
        clearSelection();
        return;
      }

      const versionPanel = document.getElementById('doc-version-panel');
      if (versionPanel && !versionPanel.classList.contains('hidden')) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation?.();
        _closeVersionPanel();
        return;
      }

      if (dismissTopMenu()) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation?.();
        return;
      }
      const menu = document.getElementById('doc-md-dd-menu');
      const menuVisible = menu && !menu.hidden && getComputedStyle(menu).display !== 'none';
      if (menuVisible) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation?.();
        menu._dismiss?.(true);
        return;
      }
      if (_docTabMenu && _docTabMenu.style.display === 'block') {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation?.();
        _closeDocTabMenu();
        return;
      }
      if (_richSlashMenu) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation?.();
        _hideRichSlashMenu();
        return;
      }
      if (_richSelectionToolbar) {
        const rich = _emailRichbodyActive();
        const selection = window.getSelection?.();
        if (rich && selection && !selection.isCollapsed
            && rich.contains(selection.anchorNode) && rich.contains(selection.focusNode)) {
          selection.collapseToEnd();
        }
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation?.();
        _hideRichSelectionToolbar();
        return;
      }
    }, true);
  }

  async function _moveDocToSession(docId, sessionId, { switchChat = false } = {}) {
    const doc = docs.get(docId);
    if (!doc || !sessionId) return false;
    if (docId === activeDocId) {
      try { await saveDocument({ silent: true }); } catch (_) {}
    }
    const updated = await apiJson(`${API_BASE}/api/document/${encodeURIComponent(docId)}`, { method: 'PATCH', body: { session_id: sessionId }, fallback: 'Move failed' });
    doc.sessionId = updated.session_id || sessionId;
    doc.title = updated.title ?? doc.title;
    doc.language = updated.language ?? doc.language;
    doc.content = updated.current_content ?? doc.content;
    docs.set(docId, doc);
    _setLastSessionId(sessionId);
    try { sessionModule?.setSessionHasDocs?.(sessionId, true); } catch (_) {}
    if (switchChat && sessionModule?.selectSession) {
      await sessionModule.selectSession(sessionId);
      addDocToTabs(updated, sessionId);
      switchToDoc(docId);
      if (!isOpen) openPanel();
    } else {
      renderTabs();
    }
    _syncDocIndicator();
    return true;
  }

  export async function moveActiveDocumentToCurrentChat({ quiet = false } = {}) {
    if (!activeDocId) return;
    let sessionId = sessionModule?.getCurrentSessionId?.() || '';
    if (!sessionId) sessionId = await _autoCreateSession();
    try {
      await _moveDocToSession(activeDocId, sessionId);
      if (!quiet) uiModule?.showToast?.('Document moved to current chat');
    } catch (e) {
      console.error('Failed to move document to current chat:', e);
      uiModule?.showError?.('Could not move document to current chat');
    }
  }

  export async function moveActiveDocumentToNewChat() {
    if (!activeDocId) return;
    try {
      const sessionId = await _autoCreateSession({ adopt: false, forceNew: true });
      await _moveDocToSession(activeDocId, sessionId, { switchChat: true });
      uiModule?.showToast?.('Document moved to new chat');
    } catch (e) {
      console.error('Failed to move document to new chat:', e);
      uiModule?.showError?.('Could not move document to new chat');
    }
  }


  function _docWhereLabel(doc) {
    if (!doc) return '';
    const lang = (doc.language || '').toLowerCase();
    const kind = lang === 'email' ? 'Email draft'
      : (doc.area === 'research' ? 'Research topic file' : 'Library document');
    const sid = doc.sessionId;
    if (!sid) return `${kind} \u00b7 no chat`;
    const cur = sessionModule?.getCurrentSessionId?.() || '';
    if (_paneHost === 'chat' && sid === cur) return `${kind} \u00b7 this chat`;
    const sessions = sessionModule?.getSessions?.();
    const s = Array.isArray(sessions) ? sessions.find(x => x.id === sid) : null;
    return `${kind} \u00b7 chat: ${s?.name || 'another chat'}`;
  }

  const _HOST_ICONS = {
    chat: svgIcon('message-square', { size: 12 }),
    back: svgIcon('chevron-left', { size: 12 }),
    caret: svgIcon('chevron-down', { size: 9 }),
    wiki: svgIcon('book-open-text', { size: 12 }),
  };

  export let _hostWikiPage = { docId: null, page: null };
  if (typeof document !== 'undefined') document.addEventListener('doc-wiki:changed', (e) => {
    const { docId, page } = e.detail || {};
    if (!docId || docId !== _hostWikiPage.docId) return;
    _hostWikiPage = { docId, page: page || null };
    _syncHostHeader();
  });

  export function _syncTrustChip() {
    const id = activeDocId;
    if (!id || /^_?streaming/.test(String(id))) return;
    import('../trust/review.js').then(m => m.decorateItemChip(document.getElementById('doc-trust-chip'), ['document', 'research'], id)).catch(() => {});
  }

  export function _syncHostHeader() {
    const header = document.getElementById('doc-host-header');
    if (!header) return;
    const doc = activeDocId ? docs.get(activeDocId) : null;
    if (!doc) { header.hidden = true; return; }
    header.hidden = false;
    const inLibrary = _paneHost === 'library';
    const title = doc.title || 'Untitled';
    const where = _docWhereLabel(doc);
    const canWiki = !/^_?streaming/.test(String(activeDocId));
    const back = `Back to ${_libraryHostBackLabel}`;
    if (canWiki && _hostWikiPage.docId !== activeDocId) {
      const id = activeDocId;
      _hostWikiPage = { docId: id, page: null };
      wikiPageFor(id, { fresh: true }).then((page) => {
        if (_hostWikiPage.docId !== id) return;
        _hostWikiPage = { docId: id, page };
        _syncHostHeader();
      });
    }
    const wikiPage = canWiki && _hostWikiPage.docId === activeDocId ? _hostWikiPage.page : null;
    if (canWiki && _hostWikiLinks.docId !== activeDocId) {
      const id = activeDocId;
      _hostWikiLinks = { docId: id, items: [], card: null };
      import('./referenceDialog.js').then(m => m.wikiLinksOf(id)).then((got) => {
        if (_hostWikiLinks.docId !== id) return;
        _hostWikiLinks = { docId: id, items: got?.items || [], card: got?.card || null };
        _syncHostHeader();
      }).catch(() => {});
    }
    const refCard = _hostWikiLinks.docId === activeDocId ? _hostWikiLinks.card : null;
    const linking = _hostWikiLinks.docId === activeDocId ? _hostWikiLinks.items : [];
    const key = `${inLibrary}|${back}|${title}|${where}|${canWiki}|${wikiPage?.path || ''}|${refCard?.path || ''}|${linking.map(p => p.path).join(',')}`;
    if (header.dataset.key === key) return;
    header.dataset.key = key;
    header.innerHTML = (inLibrary
      ? `<button type="button" class="doc-action-icon-btn doc-host-back" title="${_esc(back)}" aria-label="${_esc(back)}">${_HOST_ICONS.back}</button>`
      : '')
      + `<span class="doc-host-title" title="${_esc(title)}">${_esc(title)}</span>`
      + `<span class="doc-host-where">${_esc(where)}${wikiPage
        ? ` \u00b7 <a href="#" class="doc-host-wiki-path" title="Open the wiki page">In wiki: ${_esc(wikiPage.path)}</a>` : ''}</span>`
      // Reference shelf links, own box (never cut by the where line)
      + ((refCard || linking.length) ? `<span class="doc-host-refs">${refCard
        ? `<a href="#" class="doc-host-wiki-path doc-host-refcard" title="Open its reference card (page map): ${_esc(refCard.path)}">Reference card</a>` : ''}${linking.length
        ? `<a href="#" class="doc-host-wiki-path doc-host-linked" aria-haspopup="menu" title="Wiki pages that link this document">Linked from ${linking.length} page${linking.length === 1 ? '' : 's'}</a>` : ''}</span>` : '')
      + '<span id="doc-trust-chip"></span>'
      + (canWiki
        ? (wikiPage
          ? `<button type="button" class="doc-action-icon-btn doc-host-wiki-btn" title="Update the wiki page from this document (its History shows the changes)" aria-label="Update wiki page">${_HOST_ICONS.wiki}<span>Update wiki page</span></button>`
          : `<button type="button" class="doc-action-icon-btn doc-host-wiki-btn" title="Make a wiki page from this document" aria-label="Send to wiki">${_HOST_ICONS.wiki}<span>Send to wiki</span></button>`)
        : '')
      + (inLibrary
        ? `<button type="button" class="doc-action-icon-btn doc-host-chat-btn" aria-haspopup="menu" aria-expanded="false" title="Move this document to a chat and edit it beside the chat">${_HOST_ICONS.chat}<span>Work on it in chat</span>${_HOST_ICONS.caret}</button>`
        : '');
    _syncTrustChip();
    header.querySelector('.doc-host-back')?.addEventListener('click', () => closeLibraryHost());
    header.querySelector('.doc-host-wiki-path:not(.doc-host-refcard):not(.doc-host-linked)')?.addEventListener('click', (e) => { e.preventDefault(); openWikiPage(wikiPage); });
    header.querySelector('.doc-host-refcard')?.addEventListener('click', (e) => { e.preventDefault(); openWikiPage(refCard); });
    const linkedBtn = header.querySelector('.doc-host-linked');
    linkedBtn?.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); _showLinkedFromMenu(linkedBtn, linking); });
    header.querySelector('.doc-host-wiki-btn')?.addEventListener('click', async () => {
      const id = activeDocId;
      if (!id) return;
      await _saveActiveDocBeforeExport();
      sendDocumentToWiki(id);
    });
    const chatBtn = header.querySelector('.doc-host-chat-btn');
    chatBtn?.addEventListener('click', (e) => { e.stopPropagation(); _showWorkInChatMenu(chatBtn); });
  }

  let _hostWikiLinks = { docId: null, items: [], card: null };
  if (typeof document !== 'undefined') document.addEventListener('reference:changed', () => {
    _hostWikiLinks = { docId: null, items: [], card: null };
    _syncHostHeader();
  });

  function _showLinkedFromMenu(anchor, items) {
    const existing = document.getElementById('doc-host-linked-menu');
    if (existing) { dismissOrRemove(existing); return; }
    const menu = document.createElement('div');
    menu.id = 'doc-host-linked-menu';
    menu.className = 'dropdown session-dropdown-menu doc-host-chat-menu';
    menu.setAttribute('role', 'menu');
    menu.innerHTML = items.map((p, i) => `<button type="button" class="dropdown-item-compact" role="menuitem" data-i="${i}" title="${_esc(p.path)}">${_esc(p.title || p.path)}${(p.pages || []).length ? ` <span class="doc-host-where">p.${_esc(p.pages.join(', '))}</span>` : ''}</button>`).join('');
    menu.style.cssText = `position:fixed;z-index:${topPortalZ()};max-width:min(360px, calc(100vw - 16px));`;
    document.body.appendChild(menu);
    placeNear(anchor, menu);
    anchor.setAttribute('aria-expanded', 'true');
    const close = () => { menu.remove(); anchor.setAttribute('aria-expanded', 'false'); };
    bindMenuDismiss(menu, close, (event) => !menu.contains(event.target) && !anchor.contains(event.target));
    menu.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-i]');
      if (!btn) return;
      e.stopPropagation();
      dismissOrRemove(menu);
      openWikiPage(items[Number(btn.dataset.i)]);
    });
    menu.querySelector('button')?.focus();
  }

  function _showWorkInChatMenu(anchor) {
    const existing = document.getElementById('doc-host-chat-menu');
    if (existing) { dismissOrRemove(existing); return; }
    const menu = document.createElement('div');
    menu.id = 'doc-host-chat-menu';
    menu.className = 'dropdown session-dropdown-menu doc-host-chat-menu';
    menu.setAttribute('role', 'menu');
    const hasChat = !!sessionModule?.getCurrentSessionId?.();
    menu.innerHTML = `<button type="button" class="dropdown-item-compact" role="menuitem" data-target="current">${hasChat ? 'Current chat' : 'Current chat (new)'}</button>`
      + '<button type="button" class="dropdown-item-compact" role="menuitem" data-target="new">New chat</button>';
    menu.style.cssText = `position:fixed;z-index:${topPortalZ()};`;
    document.body.appendChild(menu);
    placeNear(anchor, menu, { align: 'end' });
    anchor.setAttribute('aria-expanded', 'true');
    const close = () => { menu.remove(); anchor.setAttribute('aria-expanded', 'false'); };
    bindMenuDismiss(menu, close, (event) => !menu.contains(event.target) && !anchor.contains(event.target));
    menu.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-target]');
      if (!btn) return;
      e.stopPropagation();
      dismissOrRemove(menu);
      workInChat({ newChat: btn.dataset.target === 'new' });
    });
    menu.querySelector('button')?.focus();
  }

  function _unmountPaneNow() {
    setIsOpen(false);
    _stopRevisionPoll();
    try { documentComments.close(); } catch (_) {}
    _closeDocumentOutline();
    _hideRichSelectionToolbar();
    _hideRichSlashMenu();
    document.getElementById('doc-host-chat-menu')?.remove();
    document.getElementById('doc-editor-pane')?.remove();
    document.getElementById('doc-divider')?.remove();
    document.body.classList.remove('doc-view');
    document.getElementById('overflow-doc-btn')?.classList.remove('active');
    _syncDocIndicator();
  }

  /** Library > Open: edit `docId` inside `hostEl`. */
  export async function openInLibraryHost(docId, hostEl, { onLeave = null, backLabel = 'Documents' } = {}) {
    if (!docId || !hostEl) return;
    let resume = _paneHost === 'library' ? _libraryHostResume : null;
    const deferred = _paneHost === 'library' ? _libraryHostDeferredLoad : null;
    if (_paneHost === 'library') await closeLibraryHost({ resume: false, notify: false });
    if (isOpen && _paneHost === 'chat') {
      saveCurrentToMap();
      if (activeDocId && docs.get(activeDocId)) {
        try { await saveDocument({ silent: true }); } catch (_) {}
      }
      resume = { docId: activeDocId };
      _unmountPaneNow();
    }
    _paneHost = 'library';
    _libraryHostEl = hostEl;
    _libraryHostOnLeave = onLeave;
    _libraryHostBackLabel = backLabel || 'Documents';
    _setLibraryHostResume(resume);
    _setLibraryHostDeferredLoad(deferred);
    _libraryHostDocId = docId;
    _libraryHostKeepDoc = docs.has(docId);
    _setLibraryHostDeferNoted(false);
    if (await loadDocument(docId) === false) await closeLibraryHost({ resume: true });
  }

  /** Leave Library editor (saves first); resume chat pane. */
  export async function closeLibraryHost({ resume = true, notify = true } = {}) {
    if (_paneHost !== 'library') return;
    const docId = _libraryHostDocId;
    if (isOpen && activeDocId && docs.has(activeDocId)) {
      clearTimeout(_autoSaveDebounce);
      _setAutoSaveDebounce(null);
      try { await saveDocument({ silent: true }); } catch (_) {}
    }
    if (_paneHost !== 'library') return;
    _unmountPaneNow();
    if (docId && !_libraryHostKeepDoc) {
      if (_isDiscardableBlankDraft(docs.get(docId))) {
        fetch(`${API_BASE}/api/document/${docId}?if_blank=1`, { method: 'DELETE' }).catch(() => {});
      }
      docs.delete(docId);
    }
    setActiveDocId(null);
    const onLeave = _libraryHostOnLeave;
    const parked = _libraryHostResume;
    const deferred = _libraryHostDeferredLoad;
    _paneHost = 'chat';
    _libraryHostEl = null;
    _libraryHostOnLeave = null;
    _libraryHostDocId = null;
    _libraryHostKeepDoc = false;
    _setLibraryHostResume(null);
    _setLibraryHostDeferredLoad(null);
    if (resume) {
      if (deferred) {
        loadSessionDocs(deferred[0], deferred[1]).catch(() => {});
      } else if (parked && parked.docId && docs.has(parked.docId)) {
        openPanel();
        switchToDoc(parked.docId);
      }
    }
    _syncDocIndicator();
    if (notify) { try { onLeave?.(); } catch (_) {} }
  }

  export function isLibraryHostOpen() {
    return _paneHost === 'library' && isOpen;
  }

  /** Move Library-hosted doc to current or new chat. */
  export async function workInChat({ newChat = false } = {}) {
    if (_paneHost !== 'library') return;
    const docId = _libraryHostDocId;
    if (!docId || !docs.has(docId)) return;
    const deferred = _libraryHostDeferredLoad;
    _libraryHostKeepDoc = true;
    _setLibraryHostResume(null);
    _setLibraryHostDeferredLoad(null);
    await closeLibraryHost({ resume: false });
    if (deferred) {
      const kept = docs.get(docId);
      try { await loadSessionDocs(deferred[0], deferred[1]); } catch (_) {}
      if (kept && !docs.has(docId)) docs.set(docId, kept);
    }
    try { closeLibrary(); } catch (_) {}
    try {
      if (newChat) {
        const sessionId = await _autoCreateSession({ adopt: false, forceNew: true });
        await _moveDocToSession(docId, sessionId, { switchChat: true });
        uiModule?.showToast?.('Document moved to a new chat');
        return;
      }
      let sessionId = sessionModule?.getCurrentSessionId?.() || '';
      if (!sessionId) sessionId = await _autoCreateSession();
      if (docs.get(docId)?.sessionId !== sessionId) await _moveDocToSession(docId, sessionId);
      _markDocVisibleState(sessionId, 'open');
      await loadDocument(docId);
      _syncDocIndicator();
    } catch (e) {
      console.error('Work on it in chat failed:', e);
      uiModule?.showError?.('Could not move the document to the chat');
    }
  }

  /** Move doc from a Library card to current or new chat; open beside it. */
  export async function moveDocumentToChat(docId, { newChat = false } = {}) {
    if (!docId) return;
    if (_paneHost === 'library' && _libraryHostDocId === docId) { await workInChat({ newChat }); return; }
    if (_paneHost === 'library') await closeLibraryHost({ resume: false });
    try { closeLibrary(); } catch (_) {}
    try {
      let sessionId = newChat ? '' : (sessionModule?.getCurrentSessionId?.() || '');
      if (!sessionId) sessionId = await _autoCreateSession(newChat ? { adopt: false, forceNew: true } : {});
      await apiJson(`${API_BASE}/api/document/${encodeURIComponent(docId)}`, { method: 'PATCH', body: { session_id: sessionId }, fallback: 'Move failed' });
      const known = docs.get(docId);
      if (known) known.sessionId = sessionId;
      prepareDocumentOpen(sessionId);
      if (sessionModule?.getCurrentSessionId?.() !== sessionId && sessionModule?.selectSession) {
        await sessionModule.selectSession(sessionId);
      }
      try { sessionModule?.setSessionHasDocs?.(sessionId, true); } catch (_) {}
      _markDocVisibleState(sessionId, 'open');
      await loadDocument(docId);
      _syncDocIndicator();
      uiModule?.showToast?.(newChat ? 'Document moved to a new chat' : 'Document moved to this chat');
    } catch (e) {
      console.error('Work on it in chat failed:', e);
      uiModule?.showError?.('Could not move the document to the chat');
    }
  }

  export function showDocTabMenu(btnEl, docId) {
    if (_docTabMenu && _docTabMenu.style.display === 'block' && _docTabMenu._docId === docId) {
      _closeDocTabMenu();
      return;
    }

    const _menuAnchorRect = btnEl.getBoundingClientRect();

    if (docId !== activeDocId) switchToDoc(docId);

    const doc = docs.get(docId);
    if (!doc) return;

    if (!_docTabMenu) {
      _docTabMenu = document.createElement('div');
      _docTabMenu.className = 'doc-tab-dropdown';
      _docTabMenu.style.cssText = 'position:fixed;z-index:1000;min-width:0;width:max-content;padding:4px;background:var(--panel);border:1px solid var(--border);border-radius:8px;box-shadow:0 8px 24px rgba(0,0,0,0.3);backdrop-filter:blur(12px);font-size:var(--text-sm);display:none;';
      document.body.appendChild(_docTabMenu);
      document.addEventListener('click', (e) => {
        if (_docTabMenu && !_docTabMenu.contains(e.target) && !e.target.closest('.doc-tab-menu-btn')) {
          _closeDocTabMenu();
        }
      });
    }

    const lang = (doc.language || '').toLowerCase();
    const canRun = _isRenderLang(lang) || ['javascript', 'js', 'python', 'py', 'bash', 'sh', 'shell', 'zsh'].includes(lang);

    let previewIcon = '', previewLabel = '';
    const _mdPreview = document.getElementById('doc-md-preview');
    const _csvPreview = document.getElementById('doc-csv-preview');
    const _htmlPreview = document.getElementById('doc-html-preview');
    const _mdActive = _mdPreview && _mdPreview.style.display !== 'none';
    const _csvActive = _csvPreview && _csvPreview.style.display !== 'none';
    const _htmlActive = _htmlPreview && _htmlPreview.style.display !== 'none';
    if (lang === 'markdown') { previewIcon = 'MD'; previewLabel = _mdActive ? 'Edit' : 'Preview'; }
    else if (lang === 'csv') { previewIcon = svgIcon('table', { size: 12 }); previewLabel = _csvActive ? 'Edit' : 'Table View'; }
    else if (_isRenderLang(lang)) { previewIcon = svgIcon('play', { size: 12 }); previewLabel = _htmlActive ? 'Edit' : 'Run / Preview'; }
    else if (_isDocxLang(lang)) { previewIcon = 'W'; previewLabel = 'Word Preview'; }

    const _di = (svg) => `<span class="dropdown-icon">${svg}</span>`;
    const _saveIco = svgIcon('save', { size: 14 });
    const _copyIco = svgIcon('copy', { size: 14 });
    const _runIco = svgIcon('play-filled', { size: 14 });
    const _previewIco = svgIcon('eye', { size: 14 });
    const _deleteIco = svgIcon('trash-2', { size: 14 });
    const _moveIco = svgIcon('folder-input', { size: 14 });
    const _newChatIco = svgIcon('message-square-plus', { size: 14 });

    let items = '';
    items += `<div class="dropdown-item-compact doc-tab-action" data-action="save">${_di(_saveIco)}<span>Save</span></div>`;
    items += `<div class="dropdown-item-compact doc-tab-action" data-action="copy">${_di(_copyIco)}<span>Copy</span></div>`;
    if (canRun) {
      items += `<div class="dropdown-item-compact doc-tab-action" data-action="run">${_di(_runIco)}<span>Run</span></div>`;
    }
    if (previewLabel) {
      items += `<div class="dropdown-item-compact doc-tab-action" data-action="preview"><span class="dropdown-icon">${previewIcon}</span><span>${previewLabel}</span></div>`;
    }
    const _downloadIco = svgIcon('download', { size: 14 });
    items += `<div class="dropdown-item-compact doc-tab-action" data-action="download">${_di(_downloadIco)}<span>Download</span></div>`;
    items += `<div class="dropdown-divider"></div>`;
    items += `<div class="dropdown-item-compact doc-tab-action" data-action="move-current">${_di(_moveIco)}<span>Move to current chat</span></div>`;
    items += `<div class="dropdown-item-compact doc-tab-action" data-action="move-new">${_di(_newChatIco)}<span>Move to new chat</span></div>`;
    if (doc.sourceEmailUid && doc.sourceEmailFolder) {
      const _sendBackIco = svgIcon('reply', { size: 14 });
      items += `<div class="dropdown-item-compact doc-tab-action" data-action="signed-reply">${_di(_sendBackIco)}<span>Send signed reply</span></div>`;
    }
    const _closeIco = svgIcon('x', { size: 14 });
    items += `<div class="dropdown-item-compact doc-tab-action" data-action="close">${_di(_closeIco)}<span>Close</span></div>`;
    items += `<div class="dropdown-divider"></div>`;
    items += `<div class="dropdown-item-compact doc-tab-action doc-tab-action-delete" data-action="delete">${_di(_deleteIco)}<span>Delete</span></div>`;

    _docTabMenu.innerHTML = items;
    _docTabMenu.style.display = 'block';
    _armDocTabMenuEsc();
    _docTabMenu._docId = docId;

    const rect = _menuAnchorRect;
    const tabBar = document.getElementById('doc-tab-bar');
    const barBottom = tabBar ? tabBar.getBoundingClientRect().bottom : rect.bottom;
    _docTabMenu.style.position = 'fixed';
    _docTabMenu.style.zIndex = '1000';
    const tabAnchor = { left: rect.left, right: rect.right, top: Math.min(rect.top, barBottom), bottom: barBottom };
    placeNear(tabAnchor, _docTabMenu, { gap: 2 });
    requestAnimationFrame(() => placeNear(tabAnchor, _docTabMenu, { gap: 2 }));

    _docTabMenu.querySelectorAll('.doc-tab-action').forEach(item => {
      item.addEventListener('click', (e) => {
        e.stopPropagation();
        const action = item.dataset.action;
        _closeDocTabMenu();
        switch (action) {
          case 'save': saveDocument(); break;
          case 'copy': copyDocument(); break;
          case 'run': runDocument(); break;
          case 'preview':
            if (lang === 'markdown') toggleMarkdownPreview();
            else if (lang === 'csv') toggleCsvPreview();
            else if (_isRenderLang(lang)) toggleHtmlPreview();
            else if (_isDocxLang(lang)) toggleDocxPreview();
            break;
          case 'download': {
            const btn = document.getElementById('doc-fontsize-btn') || document.getElementById('doc-language-select');
            showExportMenu(null, btn?.getBoundingClientRect());
            break;
          }
          case 'move-current': moveActiveDocumentToCurrentChat(); break;
          case 'move-new': moveActiveDocumentToNewChat(); break;
          case 'signed-reply': _sendSignedReply(docId); break;
          case 'close': closeTab(docId); break;
          case 'delete': deleteActiveDocument(); break;
        }
      });
    });
  }
