/** Document editor: pane controls (view toggles, font size, undo / redo / diff, PDF tools), global keys and the source textarea. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import emojiPicker from '../ui/widgets/emojiPicker.js';
import { apiJson } from '../ui/boot/http.js';
import { dropZone } from '../ui/widgets/dropZone.js';
import Storage from '../ui/boot/storage.js';
import { docLinkAt, resolveDocTitles } from './docLinks.js';
import { _syncHeaderActions, runDocument } from './chrome.js';
import { _creatingDoc, autoTitleFromContent } from './crud.js';
import { _emailRichbodyActive, _emailRichbodySaveDebounce, _persistEmailLocalDraftSoon, _scheduleEmailRichbodySave, _syncEmailRichbody } from './emailBody.js';
import { _uploadComposeFiles } from './emailCompose.js';
import { _sendEmail } from './emailSend.js';
import { _pdfDropMode, _renderPdfPane, openDocumentAtPage, _setPdfDropMode, _setPdfViewActive, _undoPdfPaneAction, _downloadFilledPdf } from './pdfPane.js';
import { _missingLinkedDocument, _openLinkedDocument, toggleCsvPreview, toggleDocxPreview, toggleHtmlPreview, setMarkdownMode, toggleMarkdownPreview, toggleRichTextPreview } from './previews.js';
import { applyMdFormat } from './richFormat.js';
import { docEditor, mountFormattedEditor } from './editorPort.js';
import { _activeDocLanguage, _isMarkdownImageFile, _uploadMarkdownImages } from './richImages.js';
import { _versionWithContent, saveDocument } from './save.js';
import { _scheduleSelRerender, _selections, clearSelection, syncSelectionOverlay, updateSelectionState } from './selection.js';
import { attemptAutoDetect, renderFindRects, syncGutterScroll, syncHighlighting, updateLineNumbers } from './sourceView.js';
import { API_BASE, _autoSaveDebounce, _autoTitleDebounce, _hlDebounce, _isDocxLang, _isRenderLang, _isRichTextLang, _setAutoSaveDebounce, _setAutoTitleDebounce, _setHlDebounce, activeDocId, docs, isOpen } from './state.js';
import { _markDocumentDirty, _scheduleDocumentHistoryControls, _scheduleDocumentOutline, _scheduleDocumentStats, _syncDocumentHistoryControlsNow } from './status.js';
import { _handleMarkdownPreviewClickHint } from './stream.js';
import { _diffModeActive, enterDiffMode, parkReview } from './suggestions.js';
import { _autoCreateFromInput, _dismissDocKb } from './tabs.js';
import { closePanel } from './panel.js';
import { _createFindState, _openFindBar, _wireFindBar } from './panelFind.js';

  let _autoDetectDebounce = null;

  const AUTO_DETECT_DELAY = 500;

  const _fontSizes = ['s', 'm', 'l'];
  const _iconSizes = [12, 14, 16];

  export function _wireEmojiSlot() {
    const emojiSlot = document.getElementById('md-toolbar-emoji-slot');
    if (emojiSlot && !emojiSlot.querySelector('.emoji-picker-btn')) {
      emojiSlot.appendChild(emojiPicker.createEmojiButton(
        () => _emailRichbodyActive() || docEditor()
      ));
    }
  }

  /** Document-level shortcuts; each binds once per page. */
  export function _wireGlobalDocKeys() {
    if (!window._emailCtrlEnterBound) {
      window._emailCtrlEnterBound = true;
      document.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
          const doc = activeDocId && docs.get(activeDocId);
          if (doc && doc.language === 'email' && isOpen) {
            e.preventDefault();
            _sendEmail();
          }
        }
      });
    }
    if (!window._docMdToggleBound) {
      window._docMdToggleBound = true;
      document.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && e.altKey && !e.shiftKey && (e.key === 'm' || e.key === 'M' || e.code === 'KeyM')) {
          if (!isOpen) return;
          const doc = activeDocId && docs.get(activeDocId);
          const lang = (doc?.language || 'markdown').toLowerCase();
          if (lang !== 'markdown') return;
          e.preventDefault();
          toggleMarkdownPreview();
          _syncHeaderActions();
        }
      });
    }
    if (!window._docStickyTypingBound) {
      window._docStickyTypingBound = true;
      window.addEventListener('keydown', (e) => {
        if (!isOpen || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
        const textarea = docEditor();
        if (!textarea || textarea.disabled || textarea.readOnly || !textarea.visible) return;

        const target = e.target instanceof Element ? e.target : null;
        if (
          target?.matches('input, textarea, select, button, a, [contenteditable="true"]')
          || target?.closest('input, textarea, select, button, a, [contenteditable="true"]')
          || target?.isContentEditable
        ) return;

        let replacement = null;
        if (e.key.length === 1) replacement = e.key;
        else if (e.key === 'Enter') replacement = '\n';
        else if (e.key === 'Backspace' || e.key === 'Delete') {
          const start = textarea.selectionStart;
          const end = textarea.selectionEnd;
          if (start === end) {
            if (e.key === 'Backspace' && start > 0) textarea.setSelectionRange(start - 1, start);
            else if (e.key === 'Delete' && end < textarea.value.length) textarea.setSelectionRange(end, end + 1);
          }
          replacement = '';
        }
        if (replacement === null) return;

        textarea.replaceRange(textarea.selectionStart, textarea.selectionEnd, replacement);
        e.preventDefault();
        e.stopPropagation();
      }, true);
    }
  }

  export function _wireViewToggles() {
    document.getElementById('doc-header-preview-btn').addEventListener('click', () => {
      const lang = (document.getElementById('doc-language-select')?.value || '').toLowerCase();
      if (lang === 'markdown') toggleMarkdownPreview();
      else if (lang === 'csv') toggleCsvPreview();
      else if (_isRenderLang(lang)) toggleHtmlPreview();
      else {
        const outputPanel = document.getElementById('doc-run-output');
        if (outputPanel && outputPanel.style.display !== 'none') {
          outputPanel.style.display = 'none';
        } else {
          runDocument();
        }
      }
      _syncHeaderActions();
    });

    document.getElementById('doc-md-view-toggle')?.addEventListener('click', (e) => {
      const opt = e.target.closest('.md-view-opt');
      if (!opt) return;
      if (!opt.classList.contains('active')) setMarkdownMode(opt.dataset.mdview);
    });
    document.getElementById('doc-md-preview')?.addEventListener('click', _handleMarkdownPreviewClickHint);

    document.getElementById('doc-render-view-toggle')?.addEventListener('click', (e) => {
      const opt = e.target.closest('.md-view-opt');
      if (!opt) return;
      const wantRun = opt.dataset.renderview === 'run';
      const lang = (document.getElementById('doc-language-select')?.value || '').toLowerCase();
      if (lang === 'csv') {
        const csv = document.getElementById('doc-csv-preview');
        const isOn = csv && csv.style.display !== 'none';
        if (wantRun !== isOn) toggleCsvPreview();
      } else if (_isRenderLang(lang)) {
        const htmlPrev = document.getElementById('doc-html-preview');
        const isOn = htmlPrev && htmlPrev.style.display !== 'none';
        if (wantRun !== isOn) toggleHtmlPreview();
      } else if (_isDocxLang(lang)) {
        const docxPrev = document.getElementById('doc-docx-preview');
        const isOn = docxPrev && docxPrev.style.display !== 'none';
        if (wantRun !== isOn) toggleDocxPreview();
      } else if (_isRichTextLang(lang)) {
        const richPrev = document.getElementById('doc-md-preview');
        const isOn = richPrev && richPrev.style.display !== 'none';
        if (wantRun !== isOn) toggleRichTextPreview();
      } else {
        if (wantRun) {
          document.getElementById('doc-header-preview-btn')?.click();
        } else {
          const out = document.getElementById('doc-run-output');
          if (out) out.style.display = 'none';
        }
      }
      _syncHeaderActions();
    });
  }

  export function _wireFontSize() {
    const font = {
      btn: document.getElementById('doc-fontsize-btn'),
      wrap: document.getElementById('doc-editor-wrap'),
      idx: parseInt(Storage.get('outis-doc-fontsize') || '0', 10),
    };
    if (!(font.idx >= 0 && font.idx < 3)) font.idx = 0;
    _applyDocFont(font);
    if (font.btn) font.btn.addEventListener('click', () => {
      font.idx = (font.idx + 1) % 3;
      _applyDocFont(font);
      syncHighlighting();
      _scheduleSelRerender();
    });
  }

  function _applyDocFont(font) {
    const { btn: fontBtn, wrap: editorWrap, idx: _fontIdx } = font;
    const richEmailBody = document.getElementById('doc-email-richbody');
    [editorWrap, richEmailBody].filter(Boolean).forEach(el => {
      el.classList.remove('doc-font-s', 'doc-font-m', 'doc-font-l');
      if (_fontSizes[_fontIdx] !== 's') el.classList.add('doc-font-' + _fontSizes[_fontIdx]);
    });
    if (fontBtn) {
      fontBtn.dataset.size = _fontSizes[_fontIdx];
      const svg = fontBtn.querySelector('svg');
      if (svg) { const sz = _iconSizes[_fontIdx]; svg.setAttribute('width', sz); svg.setAttribute('height', sz); }
      fontBtn.querySelectorAll('.doc-fontsize-levels [data-sz]').forEach(el => {
        const active = el.dataset.sz === _fontSizes[_fontIdx];
        el.classList.toggle('active', active);
        el.style.display = active ? '' : 'none';
      });
    }
    Storage.set('outis-doc-fontsize', _fontIdx);
  }

  export function _wireHistoryButtons() {
    const docUndoBtn = document.getElementById('doc-undo-btn');
    if (docUndoBtn) docUndoBtn.addEventListener('click', async () => {
      const pdfPane = document.getElementById('doc-pdf-view');
      const pdfVisible = pdfPane && pdfPane.style.display !== 'none';
      if (pdfVisible && await _undoPdfPaneAction()) return;
      const rich = _emailRichbodyActive();
      if (rich) {
        rich.focus();
        document.execCommand('undo');
        _syncEmailRichbody(rich);
        _scheduleEmailRichbodySave();
        _syncDocumentHistoryControlsNow();
        _dismissDocKb();
        return;
      }
      const ta = docEditor();
      if (ta) {
        ta.undo();
        _syncDocumentHistoryControlsNow();
        _dismissDocKb();
      }
    });

    const docRedoBtn = document.getElementById('doc-redo-btn');
    if (docRedoBtn) docRedoBtn.addEventListener('click', () => {
      const rich = _emailRichbodyActive();
      if (rich) {
        rich.focus();
        document.execCommand('redo');
        _syncEmailRichbody(rich);
        _scheduleEmailRichbodySave();
        _syncDocumentHistoryControlsNow();
        _dismissDocKb();
        return;
      }
      const ta = docEditor();
      if (!ta) return;
      ta.redo();
      _syncDocumentHistoryControlsNow();
      _dismissDocKb();
    });

    const diffToggleBtn = document.getElementById('doc-diff-toggle-btn');
    if (diffToggleBtn) diffToggleBtn.addEventListener('click', async () => {
      if (_diffModeActive && parkReview() !== 'suggest') return;
      if (!activeDocId) return;
      const ta = docEditor();
      if (!ta) return;
      const current = ta.value;

      try {
        const versions = await apiJson(`${API_BASE}/api/document/${activeDocId}/versions`, { fallback: 'Failed' });
        if (versions.length < 2) {
          if (uiModule) uiModule.showToast('No previous version to compare');
          return;
        }
        const prev = await _versionWithContent(versions[1]);
        if (!prev) return;
        const prevContent = (prev.content || '').replace(/\r\n?/g, '\n');  // as the editor holds it
        if (prevContent === current) {
          if (uiModule) uiModule.showToast('No changes from previous version');
          return;
        }
        enterDiffMode(prevContent, current);
      } catch {
        if (uiModule) uiModule.showError('Failed to load version history');
      }
    });
  }

  export function _wirePdfButtons() {
    document.getElementById('doc-export-pdf-btn')?.addEventListener('click', _downloadFilledPdf);

    document.getElementById('doc-pdf-view-btn')?.addEventListener('click', () => {
      const pane = document.getElementById('doc-pdf-view');
      const visible = pane && pane.style.display !== 'none';
      _setPdfViewActive(!visible);
    });

    // Click active mode clears it; otherwise stays armed.
    document.getElementById('doc-pdf-add-text-btn')?.addEventListener('click', () => _setPdfDropMode(_pdfDropMode === 'text' ? null : 'text'));
    document.getElementById('doc-pdf-add-check-btn')?.addEventListener('click', () => _setPdfDropMode(_pdfDropMode === 'check' ? null : 'check'));
    document.getElementById('doc-pdf-add-sign-btn')?.addEventListener('click', () => _setPdfDropMode(_pdfDropMode === 'signature' ? null : 'signature'));
    document.getElementById('doc-pdf-refresh-btn')?.addEventListener('click', () => _renderPdfPane());
  }

  /** Source textarea, find bar, pane shortcuts and compose drop; skipped without the editor. */
  export function _wireEditorArea(pane) {
    const ta = document.getElementById('doc-editor-textarea');
    const pre = document.getElementById('doc-editor-highlight');
    if (ta && pre) {
      const find = _createFindState();
      _wireEditorInput(ta, pre);
      _wireEditorScrollAndKeys(ta, pre, find);
      _wireFindBar(find);
      _wirePaneKeys(pane, find);


      _wireComposeDrop(pane);
      _wireSelectionKeys(ta);
      mountFormattedEditor({
        onInput: _onEditorInput,
        onSelect: _scheduleDocumentStats,
        onFocus: _scheduleDocumentHistoryControls,
        onPick: updateSelectionState,
        onKey: _onFormattedKey,
        onImages: _uploadMarkdownImages,
        isImage: _isMarkdownImageFile,
        openDoc: openDocumentAtPage,
        openTitle: _openDocTitle,
        openHash: _openHashLink,
        title: () => docs.get(activeDocId)?.title || '',
        onReady: () => { syncHighlighting(); _syncHeaderActions(); _scheduleSelRerender(); },
      });
    }
  }

  /** After a user edit in either editor: dirty, title, stats, autosave. */
  function _onEditorInput() {
    const editor = docEditor();
    if (_selections.length) clearSelection({ preserveCaret: true });
    if (!activeDocId && !_creatingDoc && editor.value.trim()) {
      _autoCreateFromInput(editor.value);
      return;
    }
    _markDocumentDirty(activeDocId);
    clearTimeout(_hlDebounce);
    _setHlDebounce(setTimeout(syncHighlighting, 80));
    clearTimeout(_autoDetectDebounce);
    _autoDetectDebounce = setTimeout(attemptAutoDetect, AUTO_DETECT_DELAY);
    clearTimeout(_autoTitleDebounce);
    _setAutoTitleDebounce(setTimeout(() => autoTitleFromContent(editor.value), 600));
    clearTimeout(_autoSaveDebounce);
    _setAutoSaveDebounce(setTimeout(() => { saveDocument({ silent: true }); }, 2000));
    const doc = activeDocId && docs.get(activeDocId);
    if (doc && doc.language === 'email') _persistEmailLocalDraftSoon();
    _scheduleDocumentStats();
    _scheduleDocumentOutline();
    _scheduleDocumentHistoryControls();
  }

  async function _openDocTitle({ title, heading = '' }) {
    const doc = (await resolveDocTitles([title]))[title.toLowerCase()];
    if (doc) _openLinkedDocument({ id: doc.id, heading });
    else _missingLinkedDocument(title);
  }

  function _openHashLink(event, href) {
    const a = document.createElement('a');
    a.setAttribute('href', href);
    import('../chat/render/links.js').then(m => m._activateEntityAnchor(event, a))
      .catch(() => uiModule?.showToast?.('Could not open the link'));
  }

  function _markKey(e) {
    if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) return false;
    const action = { b: 'bold', i: 'italic', k: 'link' }[e.key];
    if (!action || document.getElementById('doc-language-select')?.value !== 'markdown') return false;
    e.preventDefault();
    applyMdFormat(action);
    return true;
  }

  function _escapeKey(e) {
    e.preventDefault();
    if (_diffModeActive) { parkReview(); return; }
    e.stopPropagation();
    if (_selections.length > 0) clearSelection();
    else closePanel('down');
  }

  function _onFormattedKey(e) {
    if (e.key === 'Escape') { _escapeKey(e); return true; }
    return _markKey(e);
  }

  function _wireEditorInput(ta, pre) {
    ta.addEventListener('input', () => {
      const codeEl = document.getElementById('doc-editor-code');
      if (activeDocId || _creatingDoc || !ta.value.trim()) {
        if (codeEl && !codeEl.dataset.hasDiff) {
          codeEl.textContent = ta.value + '\n';
          codeEl.style.minHeight = ta.scrollHeight + 'px';
        }
        pre.scrollTop = ta.scrollTop;
        pre.scrollLeft = ta.scrollLeft;
        updateLineNumbers(ta.value);
      }
      _onEditorInput();
    });
    for (const eventName of ['select', 'keyup', 'mouseup']) {
      ta.addEventListener(eventName, _scheduleDocumentStats);
    }
    ta.addEventListener('focus', _scheduleDocumentHistoryControls);
    ta.addEventListener('paste', (e) => {
      if (_activeDocLanguage() !== 'markdown') return;
      const files = Array.from(e.clipboardData?.files || []).filter(_isMarkdownImageFile);
      if (!files.length) return;
      e.preventDefault();
      e.stopPropagation();
      _uploadMarkdownImages(files);
    });
    dropZone(ta, {
      enabled: (e) => _activeDocLanguage() === 'markdown'
        && (e.type === 'drop' || Array.from(e.dataTransfer?.items || []).some(item => item.kind === 'file' && /^image\//i.test(item.type || ''))),
      accept: _isMarkdownImageFile, stop: true, dropEffect: '',
      onFiles: (files) => _uploadMarkdownImages(files),
    });
  }

  function _wireEditorScrollAndKeys(ta, pre, find) {
    ta.addEventListener('scroll', () => {
      const code = document.getElementById('doc-editor-code');
      if (code) code.style.minHeight = ta.scrollHeight + 'px';
      pre.scrollTop = ta.scrollTop;
      pre.scrollLeft = ta.scrollLeft;
      syncGutterScroll();
      syncSelectionOverlay();
      if (find.matches && find.matches.length) {
        const _q = document.getElementById('doc-find-input')?.value || '';
        if (_q) renderFindRects(find.matches.map(s => [s, s + _q.length]), find.idx);
      }
    });
    ta.addEventListener('cut', () => {
      const start = ta.selectionStart;
      const end = ta.selectionEnd;
      if (start === end) return;
      setTimeout(() => {
        ta.focus();
        ta.selectionStart = ta.selectionEnd = Math.min(start, ta.value.length);
      }, 0);
    });
    ta.addEventListener('click', (e) => {
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey) return;
      const link = docLinkAt(ta.value, ta.selectionStart);
      if (!link) return;
      e.preventDefault();
      _openDocTitle(link);
    });
    // Tab inserts tab; Escape clears selection.
    ta.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { _escapeKey(e); return; }
      if (e.key === 'Tab') {
        e.preventDefault();
        document.execCommand('insertText', false, '\t');
      }
      _markKey(e);
    });
  }

  function _wirePaneKeys(pane, find) {
    pane.addEventListener('keydown', (e) => {
      const mod = e.ctrlKey || e.metaKey;
      const key = e.key.toLowerCase();
      if (mod && key === 's') {
        e.preventDefault();
        e.stopPropagation();
        clearTimeout(_autoSaveDebounce);
        clearTimeout(_emailRichbodySaveDebounce);
        const doc = activeDocId && docs.get(activeDocId);
        saveDocument({ silent: false, forceVersion: doc?.language !== 'email' });
        return;
      }
      if (mod && (key === 'f' || key === 'h')) {
        e.preventDefault();
        e.stopPropagation();
        _openFindBar(find, key === 'h');
      }
    });
  }

  function _wireComposeDrop(pane) {
    dropZone(pane, {
      enabled: () => docs.get(activeDocId)?.language === 'email',
      overClass: 'email-dragover',
      onFiles: (files) => _uploadComposeFiles(files),
    });
  }

  function _wireSelectionKeys(ta) {
    ta.addEventListener('mouseup', () => {
      setTimeout(updateSelectionState, 50);
    });
    ta.addEventListener('keyup', (e) => {
      if (e.shiftKey) updateSelectionState();
    });
    ta.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && _selections.length > 0) {
        e.preventDefault();
        e.stopPropagation();
        clearSelection();
      }
    });
  }
