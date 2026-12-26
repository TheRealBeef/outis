/** Document editor: streaming document writes and server document updates. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import { _libraryHostDocId, _paneHost, _syncHeaderActions } from './chrome.js';
import { _deferToChatPane, autoTitleFromContent } from './crud.js';
import { _buildEmailContent, _clearEmailLocalDraft, _parseEmailHeader, _renderStreamingEmailBody, _showRichTextEditor, _splitEmailReplyQuote } from './emailBody.js';
import { _hideEmailFields, _showEmailFields, _syncStreamingEmailFields } from './emailCompose.js';
import { openPanel } from './panel.js';
import { _pdfViewState, _refreshPdfPreviewIframe } from './pdfPane.js';
import { _setMarkdownPreviewActive, _themedRenderSrcdoc, exitHtmlPreview, toggleCsvPreview, toggleHtmlPreview } from './previews.js';
import { _dropVersionPreview, _noteServerContent, saveDocument } from './save.js';
import { attemptAutoDetect, syncHighlighting, updateLineNumbers } from './sourceView.js';
import { _autoSaveDebounce, _htmlPreviewActive, _isRichTextLang, _setAutoSaveDebounce, activeDocId, docs, isOpen, setActiveDocId } from './state.js';
import { _syncEditorPlaceholder } from './status.js';
import { _diffModeActive, exitDiffMode } from './suggestions.js';
import { _isFormBackedDoc, _syncDocIndicator, renderTabs } from './tabs.js';
import { docEditor, mdPreviewWanted } from './editorPort.js';
  let _mdPreviewClickTimes = [];
  let _mdPreviewHintLastAt = 0;

  // ── Streaming helpers ───────────────────────────────────────────
  let _streamDocId = null;

  /** Sync toolbar + header for streaming doc. */
  function _syncStreamDocChrome(doc) {
    if (!doc) return;
    const lang = (doc.language || 'markdown').toLowerCase();
    const isMd = lang === 'markdown';
    const isPdf = _isFormBackedDoc(doc.content || '');
    const renderable = ['svg', 'html', 'css', 'csv', 'python', 'javascript', 'typescript',
                        'json', 'xml', 'bash', 'sh', 'yaml', 'toml', 'sql'];
    const isCodeRenderable = renderable.includes(lang);
    const mt = document.getElementById('doc-md-toolbar');
    if (mt) {
      const showToolbar = isMd || isPdf || isCodeRenderable;
      mt.style.display = showToolbar ? '' : 'none';
      mt.dataset.mode = isMd ? 'md' : (isPdf ? 'pdf' : (isCodeRenderable ? 'code' : ''));
      if (showToolbar && mt._syncOverflow) requestAnimationFrame(mt._syncOverflow);
    }
    _syncHeaderActions();
  }

  /** Save what was typed in the open document before another one takes the pane. */
  function _saveBeforeReplace(nextId) {
    const doc = activeDocId && activeDocId !== nextId && isOpen ? docs.get(activeDocId) : null;
    if (!doc) return;
    clearTimeout(_autoSaveDebounce);
    _setAutoSaveDebounce(null);
    if (doc._saveState === 'dirty') saveDocument({ silent: true });
  }

  /** Open panel at once for streamed doc. */
  export function streamDocOpen(title, language) {
    const toChatPane = _paneHost === 'library';
    if (_diffModeActive && !toChatPane) exitDiffMode(true);
    if (_streamDocId && docs.has(_streamDocId)) {
      const existing = docs.get(_streamDocId);
      if (title) existing.title = title;
      if (language) existing.language = language;
      if (_deferToChatPane(_streamDocId)) return;
      const titleInput = document.getElementById('doc-title-input');
      const langSelect = document.getElementById('doc-language-select');
      if (title && titleInput) titleInput.value = title;
      if (langSelect) langSelect.value = existing.language || 'markdown';
      if (language === 'email') {
        _showEmailFields(existing);
      }
      _syncStreamDocChrome(existing);
      renderTabs();
      return;
    }

    const sessionId = sessionModule?.getCurrentSessionId() || '';
    let docId = null;
    if (title) {
      for (const [existingId, existingDoc] of docs) {
        if (existingDoc.title === title && existingDoc.sessionId === sessionId) {
          docId = existingId;
          break;
        }
      }
    }
    if (!docId) {
      docId = '_streaming_' + Date.now();
      docs.set(docId, {
        id: docId,
        title: title || '',
        language: language || '',
        content: '',
        version: 1,
        sessionId,
      });
    }
    _streamDocId = docId;
    if (_deferToChatPane(docId)) { _syncDocIndicator(); return; }
    _saveBeforeReplace(docId);
    setActiveDocId(docId);
    _syncDocIndicator();

    if (!isOpen) openPanel();
    exitHtmlPreview();

    const toggleBtn = document.getElementById('overflow-doc-btn');
    if (toggleBtn) {
      toggleBtn.style.display = '';
      toggleBtn.classList.remove('toolbar-collapsed');
      toggleBtn.classList.add('has-docs');
    }

    const titleInput = document.getElementById('doc-title-input');
    const langSelect = document.getElementById('doc-language-select');
    const badge = document.getElementById('doc-version-badge');
    if (titleInput) titleInput.value = title || '';
    if (langSelect) langSelect.value = language || 'markdown';
    if (badge) badge.textContent = 'v1';

    const textarea = docEditor();
    if (textarea) {
      textarea.disabled = false;
      _syncEditorPlaceholder();
      textarea.value = '';
    }
    const indicator = document.getElementById('doc-stream-indicator');
    if (indicator) indicator.style.display = '';

    if (language === 'email') {
      const streamDoc = docs.get(_streamDocId);
      if (streamDoc) _showEmailFields(streamDoc);
    } else {
      _hideEmailFields();
      if (!_isRichTextLang(language)) _setMarkdownPreviewActive(false, { remember: false });
    }

    syncHighlighting();
    _syncStreamDocChrome(docs.get(_streamDocId));
    renderTabs();
  }

  /** Append stream content to streaming doc. */
  let _streamHlDebounce = null;
  export function streamDocDelta(content) {
    if (!_streamDocId) return;
    const doc = docs.get(_streamDocId);
    if (doc) doc.content = content;

    if (_streamDocId === activeDocId) {
      if ((doc?.language || '').toLowerCase() === 'email') {
        _syncStreamingEmailFields(doc);
        return;
      }
      const textarea = docEditor();
      if (textarea) {
        textarea.value = content;
        textarea.scrollToEnd();
      }
      if (textarea?.kind === 'formatted') return;
      const codeEl = document.getElementById('doc-editor-code');
      if (codeEl) codeEl.textContent = content + '\n';
      updateLineNumbers(content);
      let cursor = document.getElementById('doc-stream-cursor');
      if (!cursor) {
        cursor = document.createElement('span');
        cursor.id = 'doc-stream-cursor';
        cursor.className = 'doc-stream-cursor';
        cursor.textContent = '\u258F';
      }
      if (codeEl && codeEl.parentElement) codeEl.parentElement.appendChild(cursor);
      clearTimeout(_streamHlDebounce);
      _streamHlDebounce = setTimeout(syncHighlighting, 150);
    }
  }

  /** Finalize stream on doc_update.
   * @returns old _streamDocId for temp->real migration */
  export function streamDocFinalize() {
    const oldId = _streamDocId;
    if (!oldId) return null;
    const finishingDoc = oldId ? docs.get(oldId) : null;
    if (oldId === activeDocId && (finishingDoc?.language || '').toLowerCase() === 'email') {
      const fields = _parseEmailHeader(finishingDoc.content || '');
      _renderStreamingEmailBody(fields.body || '', { immediate: true });
    }
    _streamDocId = null;
    const indicator = document.getElementById('doc-stream-indicator');
    if (indicator) indicator.style.display = 'none';
    const cursor = document.getElementById('doc-stream-cursor');
    if (cursor) cursor.remove();
    clearTimeout(_streamHlDebounce);
    if (oldId === activeDocId) {
      syncHighlighting();
      attemptAutoDetect();
    }
    return oldId;
  }

  export function _announceDocShown(docId) {
    if (!docId || String(docId).startsWith('_streaming_')) return;
    try { window.dispatchEvent(new CustomEvent('outis:document-shown', { detail: { id: docId } })); } catch (_) { /* no window */ }
  }

  function _isMarkdownPreviewVisible() {
    const preview = document.getElementById('doc-md-preview');
    return !!(preview && preview.style.display !== 'none');
  }

  export function _handleMarkdownPreviewClickHint() {
    if (!_isMarkdownPreviewVisible()) return;
    const lang = ((docs.get(activeDocId)?.language) || document.getElementById('doc-language-select')?.value || '').toLowerCase();
    if (lang !== 'markdown') return;

    const now = Date.now();
    _mdPreviewClickTimes = _mdPreviewClickTimes.filter(ts => now - ts < 2500);
    _mdPreviewClickTimes.push(now);
    if (_mdPreviewClickTimes.length < 3 || now - _mdPreviewHintLastAt < 5000) return;

    _mdPreviewHintLastAt = now;
    _mdPreviewClickTimes = [];
    if (uiModule?.showToast) {
      uiModule.showToast('Preview is read-only. Choose Formatted or Source to edit.', {
        duration: 5000,
        action: 'Edit',
        onAction: () => _setMarkdownPreviewActive(false, { remember: true }),
      });
    }
  }

  export function _refreshMarkdownPreviewIfVisible(docId, content) {
    if (!_isMarkdownPreviewVisible()) return false;
    const doc = docs.get(docId);
    const lang = ((doc && doc.language) || document.getElementById('doc-language-select')?.value || '').toLowerCase();
    if (lang !== 'markdown') return false;
    const textarea = docEditor();
    if (textarea) textarea.value = content;
    syncHighlighting();
    _setMarkdownPreviewActive(true, { remember: false });
    return true;
  }

  /** SSE doc_update handler. */
  export function handleDocUpdate(data) {
    const streamingId = streamDocFinalize();
    const hostKeeps = _paneHost === 'library' && data.doc_id !== _libraryHostDocId;
    if (_diffModeActive && !hostKeeps) exitDiffMode(true, { persist: data.doc_id !== activeDocId });
    if (data.doc_id && data.doc_id === activeDocId) _dropVersionPreview();
    let docId = data.doc_id;
    let newContent = data.content || '';

    if (streamingId && streamingId.startsWith('_streaming_') && docs.has(streamingId)) {
      const tempDoc = docs.get(streamingId);
      docs.delete(streamingId);
      tempDoc.id = docId;
      tempDoc.version = data.version || 1;
      if (data.title) tempDoc.title = data.title;
      if (data.language) tempDoc.language = data.language;
      tempDoc.content = newContent;
      docs.set(docId, tempDoc);
      if (activeDocId === streamingId) setActiveDocId(docId);
    }

    if (!docs.has(docId)) {
      const curSession = sessionModule?.getCurrentSessionId() || '';
      let reuseId = null;
      const incomingFields = _parseEmailHeader(newContent || '');

      if (incomingFields.sourceUid) {
        const wantFolder = (incomingFields.sourceFolder || 'INBOX').trim();
        for (const [existingId, existingDoc] of docs) {
          const existingFields = _parseEmailHeader(existingDoc.content || '');
          if (
            String(existingFields.sourceUid || '') === String(incomingFields.sourceUid)
            && ((existingFields.sourceFolder || 'INBOX').trim() === wantFolder)
          ) {
            reuseId = existingId;
            break;
          }
        }
      }

      if (!reuseId && data.title) {
        for (const [existingId, existingDoc] of docs) {
          if (
            existingDoc.title === data.title
            && existingDoc.sessionId === curSession
            && (existingDoc.language || '').toLowerCase() !== 'email'
          ) {
            reuseId = existingId;
            break;
          }
        }
      }

      if (!reuseId) {
        for (const [existingId, existingDoc] of docs) {
          if (existingDoc.sessionId === curSession &&
              (!existingDoc.title || existingDoc.title === 'Untitled') &&
              (!existingDoc.content || existingDoc.content.trim() === '')) {
            reuseId = existingId;
            break;
          }
        }
      }

      if (reuseId) docId = reuseId;
    }

    let textarea = docEditor();
    const oldContent = (docId === activeDocId && textarea) ? textarea.value : '';
    const isExistingDoc = docs.has(docId);
    if (isExistingDoc) {
      const existingDoc = docs.get(docId);
      const existingLang = ((existingDoc?.language || data.language || '') + '').toLowerCase();
      const oldFields = _parseEmailHeader(existingDoc?.content || '');
      const newFields = _parseEmailHeader(newContent || '');
      if (
        existingLang === 'email'
        && oldFields.body
        && newFields.body
        && (oldFields.inReplyTo || oldFields.sourceUid || newFields.inReplyTo || newFields.sourceUid)
      ) {
        const oldSplit = _splitEmailReplyQuote(oldFields.body);
        if (oldSplit.quote) {
          const newSplit = _splitEmailReplyQuote(newFields.body);
          const nextBody = `${(newSplit.body || newFields.body || '').trim()}\n\n${oldSplit.quote}`.trim();
          newContent = _buildEmailContent(
            newFields.to || oldFields.to,
            newFields.subject || oldFields.subject,
            newFields.inReplyTo || oldFields.inReplyTo,
            newFields.references || oldFields.references,
            nextBody,
            newFields.sourceUid || oldFields.sourceUid,
            newFields.sourceFolder || oldFields.sourceFolder,
            newFields.cc || oldFields.cc,
            newFields.bcc || oldFields.bcc,
          );
        }
      }
    }

    if (isExistingDoc) {
      const doc = docs.get(docId);
      doc.content = newContent;
      doc.version = data.version || doc.version;
      if (data.title) doc.title = data.title;
      if (data.language) doc.language = data.language;
    } else {
      docs.set(docId, {
        id: docId,
        title: data.title || '',
        language: data.language || '',
        content: newContent,
        version: data.version || 1,
        sessionId: sessionModule?.getCurrentSessionId() || '',
      });
    }
    if (!String(docId || '').startsWith('_streaming_')) _noteServerContent(docId, newContent, data.revision);
    if (_deferToChatPane(docId)) { _syncDocIndicator(); return; }

    _syncDocIndicator();

    if (!data.title) autoTitleFromContent(newContent, docId);

    if (!isOpen) {
      openPanel();
      textarea = docEditor();
    }

    const toggleBtn = document.getElementById('overflow-doc-btn');
    if (toggleBtn) {
      toggleBtn.style.display = '';
      toggleBtn.classList.remove('toolbar-collapsed');
      toggleBtn.classList.add('has-docs');
    }

    _saveBeforeReplace(docId);
    setActiveDocId(docId);
    _announceDocShown(docId);

    const badge = document.getElementById('doc-version-badge');
    const titleInput = document.getElementById('doc-title-input');
    const langSelect = document.getElementById('doc-language-select');

    if (textarea) {
      textarea.disabled = false;
      _syncEditorPlaceholder();
    }
    if (badge) badge.textContent = `v${data.version || 1}`;
    if (data.title && titleInput) titleInput.value = data.title;
    const docLang = data.language || (docs.has(docId) && docs.get(docId).language) || '';
    if (docLang && langSelect) langSelect.value = docLang;
    if (!docLang) attemptAutoDetect();
    const isEmailUpdate = (docLang || '').toLowerCase() === 'email';
    const isRichTextUpdate = _isRichTextLang(docLang);
    const markdownPreviewWasVisible = _isMarkdownPreviewVisible();

    const isEdit = !isEmailUpdate && !isRichTextUpdate && isExistingDoc && oldContent && oldContent !== newContent && !streamingId;
    const updatedDocForRichText = isRichTextUpdate ? docs.get(docId) : null;
    if (isRichTextUpdate && updatedDocForRichText) {
      _showRichTextEditor(updatedDocForRichText);
    } else if (isEdit && textarea) {
      if (markdownPreviewWasVisible && _refreshMarkdownPreviewIfVisible(docId, newContent)) {
      } else {
        textarea.value = newContent;
        syncHighlighting();
      }
    } else {
      if (isEmailUpdate) {
        const updatedDocForEmail = docs.get(docId);
        if (updatedDocForEmail) {
          const updatedFields = _parseEmailHeader(updatedDocForEmail.content || '');
          _clearEmailLocalDraft(updatedFields.sourceUid, updatedFields.sourceFolder, updatedFields.inReplyTo);
          _setMarkdownPreviewActive(false, { remember: false });
          _showEmailFields(updatedDocForEmail, { applyLocalDraft: false });
        }
      } else {
        if (textarea) textarea.value = newContent;
        syncHighlighting();
        _refreshMarkdownPreviewIfVisible(docId, newContent);
      }
    }

    const wrap = document.getElementById('doc-editor-wrap');
    if (wrap) {
      wrap.classList.remove('doc-updated-flash');
      void wrap.offsetWidth;
      wrap.classList.add('doc-updated-flash');
      wrap.addEventListener('animationend', () => wrap.classList.remove('doc-updated-flash'), { once: true });
    }

    const updatedDoc = docs.get(docId);
    if (isEmailUpdate && updatedDoc) {
      updatedDoc.language = 'email';
      if (langSelect) langSelect.value = 'email';
      const updatedFields = _parseEmailHeader(updatedDoc.content || '');
      _clearEmailLocalDraft(updatedFields.sourceUid, updatedFields.sourceFolder, updatedFields.inReplyTo);
      _showEmailFields(updatedDoc, { applyLocalDraft: false });
    }
    if (updatedDoc && !updatedDoc.userSetLanguage && !updatedDoc.language) {
      setTimeout(attemptAutoDetect, 100);
    }

    const finalLang = docLang || (updatedDoc && updatedDoc.language) || '';
    const mdToolbar = document.getElementById('doc-md-toolbar');
    if (mdToolbar) mdToolbar.style.display = '';
    const finalLangLower = (finalLang || '').toLowerCase();
    if (finalLangLower === 'svg') {
      requestAnimationFrame(() => {
        if (activeDocId !== docId || !isOpen) return;
        if (!_htmlPreviewActive) toggleHtmlPreview();
        else {
          const iframe = document.getElementById('doc-html-preview');
          if (iframe) iframe.srcdoc = _themedRenderSrcdoc(docs.get(docId)?.content || '', 'svg');
        }
      });
    } else if (finalLangLower === 'csv') {
      requestAnimationFrame(() => {
        const csvPreview = document.getElementById('doc-csv-preview');
        if (csvPreview && csvPreview.style.display === 'none') toggleCsvPreview();
      });
    } else if (finalLangLower === 'markdown' && mdPreviewWanted() && !_isFormBackedDoc(newContent)) {
      requestAnimationFrame(() => {
        if (activeDocId === docId && !_diffModeActive && !_isMarkdownPreviewVisible()) _setMarkdownPreviewActive(true, { remember: false });
      });
    }

    renderTabs();

    if (docId === activeDocId) {
      _syncHeaderActions();
      if (_isFormBackedDoc(newContent)) {
        const explicit = _pdfViewState.get(docId);
        if (explicit !== false) _refreshPdfPreviewIframe();
      }
    }
  }
