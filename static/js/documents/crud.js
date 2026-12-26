/** Document editor: create / load / inject documents, session docs, title and language. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import { clearDocLinkCache } from './docLinks.js';
import { apiJson } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { _libraryHostDocId, _paneHost } from './chrome.js';
import { _buildEmailContent, _clearEmailLocalDraft, _emailBodyToHtml, _emailReplyOwnText, _emailRichbodyActive, _parseEmailHeader, _richTextContentToHtml, _setEmailBodyText, _splitEmailReplyQuote, _syncEmailRichbody } from './emailBody.js';
import { _showEmailFields } from './emailCompose.js';
import { closePanel, openPanel } from './panel.js';
import { _contentRevision, _startRevisionPoll, saveDocument } from './save.js';
import { syncHighlighting } from './sourceView.js';
import { API_BASE, _autoSaveDebounce, _isRichTextLang, _lastSessionId, _libraryHostDeferNoted, _setAutoSaveDebounce, _setLastSessionId, _setLibraryHostDeferNoted, _setLibraryHostDeferredLoad, _setLibraryHostResume, activeDocId, docs, isOpen, setActiveDocId, setIsOpen } from './state.js';
import { _syncEditorPlaceholder } from './status.js';
import { _docActiveKey, _docOpenKey, _dropLegacyMinimizedKeys, _hideLoadingOverlay, _markDocVisibleState, _showLoadingOverlay, _syncDocIndicator, renderTabs, showEmptyState, switchToDoc } from './tabs.js';
import { fmtTime } from '../ui/widgets/fmtTime.js';
import { docEditor } from './editorPort.js';
  export let _creatingDoc = false;

  // ── Document CRUD ───────────────────────────────────────────────

  export async function newDocument() {
    let sessionId = docs.get(activeDocId)?.sessionId
      || _lastSessionId
      || (sessionModule && sessionModule.getCurrentSessionId());
    if (!sessionId) {
      try { sessionId = await _autoCreateSession(); }
      catch (e) { console.error('Failed to auto-create session for document:', e); return; }
    }
    await createDocument(sessionId);
  }

  export async function openEmailDraft(data = {}) {
    let sessionId = _lastSessionId || (sessionModule && sessionModule.getCurrentSessionId());
    if (!sessionId) {
      try { sessionId = await _autoCreateSession(); } catch (_) {}
    }
    if (!sessionId) throw new Error('Could not open draft: no session');
    const content = _buildEmailContent(
      data.to || '',
      data.subject || '',
      data.in_reply_to || data.inReplyTo || '',
      data.references || '',
      data.body || '',
      data.source_uid || data.sourceUid || '',
      data.source_folder || data.sourceFolder || '',
      data.cc || '',
      data.bcc || '',
    );
    const doc = await apiJson(`${API_BASE}/api/document`, {
      body: {
        session_id: sessionId,
        title: data.subject || 'Email draft',
        content,
        language: 'email',
      },
      fallback: 'Draft open failed',
    });
    if (!doc?.id) throw new Error('Draft open failed: missing document');
    doc._emailDraftUid = data.uid || data.draft_uid || null;
    doc._emailDraftFolder = data.folder || data.draft_folder || null;
    injectFreshDoc(doc);
    return doc.id;
  }

  export async function createDocument(sessionId) {
    if (_creatingDoc) return;
    _creatingDoc = true;
    const wasEmpty = !activeDocId;
    try {
      const doc = await apiJson(`${API_BASE}/api/document`, {
        body: {
          session_id: sessionId,
          title: '',
          content: '',
          language: 'richtext',
        },
        fallback: 'Document create failed',
      });
      if (!doc || !doc.id) throw new Error('Document create failed: missing id');
      addDocToTabs(doc, sessionId);
      const created = docs.get(doc.id);
      if (created) created._blankDraft = true;
      if (!isOpen) openPanel();
      let textarea = docEditor();
      if (textarea) {
        textarea.disabled = false;
        _syncEditorPlaceholder();
      }
      const typed = (wasEmpty && textarea && textarea.value.trim()) ? textarea.value : '';
      switchToDoc(doc.id);
      if (typed) {
        textarea = docEditor();
        if (textarea) textarea.value = typed;
        const d = docs.get(doc.id);
        if (d) d.content = typed;
        const rich = _emailRichbodyActive();
        if (rich && d && _isRichTextLang(d.language)) {
          rich.innerHTML = _richTextContentToHtml(typed);
          _syncEmailRichbody(rich);
        }
        syncHighlighting();
        clearTimeout(_autoSaveDebounce);
        _setAutoSaveDebounce(setTimeout(() => { saveDocument({ silent: true }); }, 800));
      }
      textarea = docEditor();
      const focusTarget = _emailRichbodyActive() || textarea;
      if (focusTarget) focusTarget.focus();
    } catch (e) {
      console.error('Failed to create document:', e);
      if (uiModule) uiModule.showError('Failed to create document');
    } finally {
      _creatingDoc = false;
    }
  }

  /** Inject doc from POST response; avoids GET 404 race. */
  export function injectFreshDoc(doc) {
    if (!doc || !doc.id) return;
    const sessionId = doc.session_id || _lastSessionId || null;
    if (doc.language === 'email') {
      doc._skipLocalDraftOnce = true;
      try {
        const fields = _parseEmailHeader(doc.current_content || doc.content || '');
        _clearEmailLocalDraft(fields.sourceUid, fields.sourceFolder, fields.inReplyTo);
      } catch (_) {}
    }
    addDocToTabs(doc, sessionId);
    if (_deferToChatPane(doc.id)) return Promise.resolve();
    _markDocVisibleState(sessionId, 'open');
    _ensureDocPaneMounted();
    return new Promise(resolve => requestAnimationFrame(() => {
      if (docs.has(doc.id)) switchToDoc(doc.id);
      resolve();
    }));
  }

  export async function replaceEmailReplyBody(docId, replyText, { force = false } = {}) {
    const doc = docs.get(docId);
    if (!doc) return;
    const fields = _parseEmailHeader(doc.content || '');
    const oldSplit = _splitEmailReplyQuote(fields.body || '');
    const quote = oldSplit.quote;
    const ownText = _emailReplyOwnText(fields.body || '');
    const initialBody = fields.body || '';
    if (!force && ownText && !/^(\[AI reply draft will appear here\]|Drafting AI reply)/i.test(ownText)) {
      if (uiModule) uiModule.showToast('AI reply ready, but draft was edited');
      return;
    }
    const body = String(replyText || '').trim() + (quote ? `\n\n${quote}` : '');
    if (activeDocId === docId) {
      const textarea = document.getElementById('doc-editor-textarea');
      const rich = _emailRichbodyActive();
      if (textarea && (
        textarea.value !== initialBody ||
        (rich && rich.innerHTML !== _emailBodyToHtml(initialBody))
      )) {
        if (uiModule) uiModule.showToast('AI reply ready, but draft was edited');
        return;
      }
    }
    doc.content = _buildEmailContent(
      fields.to,
      fields.subject,
      fields.inReplyTo,
      fields.references,
      body,
      fields.sourceUid,
      fields.sourceFolder,
      fields.cc,
      fields.bcc,
    );
    if (activeDocId === docId) {
      const textarea = document.getElementById('doc-editor-textarea');
      if (textarea) _setEmailBodyText(textarea, body);
    }
    clearTimeout(_autoSaveDebounce);
    _setAutoSaveDebounce(setTimeout(() => { saveDocument({ silent: true }); }, 800));
  }

  function _buildEmailContentFromFields(fields, body) {
    const f = fields || {};
    let header = `To: ${f.to || ''}`;
    if (f.cc) header += `\nCc: ${f.cc}`;
    if (f.bcc) header += `\nBcc: ${f.bcc}`;
    header += `\nSubject: ${f.subject || ''}`;
    if (f.inReplyTo) header += `\nIn-Reply-To: ${f.inReplyTo}`;
    if (f.references) header += `\nReferences: ${f.references}`;
    if (f.sourceUid) header += `\nX-Source-UID: ${f.sourceUid}`;
    if (f.sourceFolder) header += `\nX-Source-Folder: ${f.sourceFolder}`;
    if (f.forwardAttachments) header += `\nX-Forward-Attachments: 1`;
    if (Array.isArray(f.attachments) && f.attachments.length) {
      const attStr = f.attachments
        .map(a => `${a.index}:${a.filename}:${a.size}`)
        .join('|');
      header += `\nX-Attachments: ${attStr}`;
    }
    return header + '\n---\n' + (body || '');
  }

  export async function ensureEmailDraftEnvelope(docId, freshContent) {
    const doc = docs.get(docId);
    if (!doc || doc.language !== 'email') return false;
    const current = _parseEmailHeader(doc.content || '');
    const fresh = _parseEmailHeader(freshContent || '');
    if (!fresh.to && !fresh.subject && !fresh.sourceUid) return false;

    const needsEnvelope = (
      (!current.to && !!fresh.to) ||
      (!current.subject && !!fresh.subject) ||
      (!current.inReplyTo && !!fresh.inReplyTo) ||
      (!current.references && !!fresh.references) ||
      (!current.sourceUid && !!fresh.sourceUid) ||
      (!current.sourceFolder && !!fresh.sourceFolder)
    );

    const currentSplit = _splitEmailReplyQuote(current.body || '');
    const freshSplit = _splitEmailReplyQuote(fresh.body || '');
    const currentOwnText = String(currentSplit.body || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
    const freshOwnText = String(freshSplit.body || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
    const currentBodyText = String(current.body || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
    const freshBodyText = String(fresh.body || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
    const needsBodyRepair = (
      !!freshBodyText &&
      (
        !currentBodyText ||
        (!currentOwnText && !!freshOwnText) ||
        (!currentSplit.quote && !!freshSplit.quote)
      )
    );
    if (!needsEnvelope && !needsBodyRepair) return false;

    let body = current.body || '';
    if (needsBodyRepair && (!currentBodyText || (!currentOwnText && !!freshOwnText))) {
      body = fresh.body || '';
    } else if (!String(body).trim()) {
      body = fresh.body || '';
    } else if (currentSplit.body && freshSplit.quote && !currentSplit.quote) {
      body = `${currentSplit.body}\n\n${freshSplit.quote}`;
    }

    const merged = {
      ...fresh,
      to: current.to || fresh.to || '',
      cc: current.cc || fresh.cc || '',
      bcc: current.bcc || fresh.bcc || '',
      subject: current.subject || fresh.subject || '',
      inReplyTo: current.inReplyTo || fresh.inReplyTo || '',
      references: current.references || fresh.references || '',
      sourceUid: current.sourceUid || fresh.sourceUid || '',
      sourceFolder: current.sourceFolder || fresh.sourceFolder || '',
      forwardAttachments: current.forwardAttachments || fresh.forwardAttachments || false,
      attachments: (current.attachments && current.attachments.length) ? current.attachments : (fresh.attachments || []),
    };

    doc.content = _buildEmailContentFromFields(merged, body);
    if (activeDocId === docId) {
      _showEmailFields(doc, { applyLocalDraft: false });
    }
    clearTimeout(_autoSaveDebounce);
    _setAutoSaveDebounce(setTimeout(() => { saveDocument({ silent: true }); }, 800));
    return true;
  }

  export function _ensureDocPaneMounted() {
    if (_paneHost === 'library') {
      if (!isOpen || !document.getElementById('doc-editor-pane')) { setIsOpen(false); openPanel(); }
      return;
    }
    if (!isOpen || !document.getElementById('doc-editor-pane')) {
      setIsOpen(false);
      openPanel();
    } else {
      _markDocVisibleState(_lastSessionId, 'open');
    }
  }

  export async function loadDocument(docId) {
    if (_deferToChatPane(docId)) {
      if (!docs.has(docId)) await _fetchDocIntoTabs(docId);
      return;
    }
    if (docs.has(docId)) {
      _ensureDocPaneMounted();
      switchToDoc(docId);
      return;
    }
    _ensureDocPaneMounted();
    _showLoadingOverlay();
    try {
      const doc = await apiJson(`${API_BASE}/api/document/${docId}`);
      addDocToTabs(doc, doc.session_id);
      switchToDoc(doc.id);
      return true;
    } catch (e) {
      _hideLoadingOverlay();
      console.error('Failed to load document:', e);
      if (uiModule) {
        const msg = e.status === 404
          ? 'Document not found. It may have been deleted.'
          : 'Could not open document.';
        uiModule.showError(msg);
      }
      return false;
    }
  }

  export function _deferToChatPane(docId) {
    if (_paneHost !== 'library' || !docId || docId === _libraryHostDocId) return false;
    _setLibraryHostResume({ docId });
    if (!_libraryHostDeferNoted) {
      _setLibraryHostDeferNoted(true);
      uiModule?.showToast?.('A chat document is ready; it opens beside the chat when you close this editor.');
    }
    return true;
  }

  export async function _fetchDocIntoTabs(docId) {
    try {
      const doc = await apiJson(`${API_BASE}/api/document/${docId}`);
      addDocToTabs(doc, doc.session_id);
      return true;
    } catch (_) { return false; }
  }

  export function _maybeOpenDocFromHash() {
    const m = (window.location.hash || '').match(/^#document-(.+)$/);
    if (m) loadDocument(m[1]);
  }

  /** Open panel; ensure a document exists. */
  export async function ensureDocPanel() {
    let sessionId = _lastSessionId
      || (sessionModule && sessionModule.getCurrentSessionId());
    if (!sessionId) {
      try {
        sessionId = await _autoCreateSession();
      } catch (e) {
        console.error('Failed to auto-create session for document:', e);
        openPanel();
        return;
      }
    }
    await loadSessionDocs(sessionId);
  }

  export async function _autoCreateSession({ adopt = true, forceNew = false } = {}) {
    if (!forceNew && sessionModule && sessionModule.hasPendingChat && sessionModule.hasPendingChat()) {
      await sessionModule.materializePendingSession();
      const id = sessionModule.getCurrentSessionId();
      if (id) { _setLastSessionId(id); return id; }
    }
    const curModel = sessionModule?.getCurrentModel ? sessionModule.getCurrentModel() : null;
    const sessionsRaw = sessionModule?.getSessions?.();
    const sessions = Array.isArray(sessionsRaw) ? sessionsRaw : [];
    const match = curModel && sessions.find(s => s.model === curModel && s.endpoint_url);
    const fd = new FormData();
    fd.append('name', `Notes ${fmtTime(new Date(), { seconds: true })}`);
    fd.append('skip_validation', 'true');
    if (match) {
      fd.append('endpoint_url', match.endpoint_url);
      fd.append('model', match.model);
      if (match.endpoint_id) fd.append('endpoint_id', match.endpoint_id);
    }
    const payload = await apiJson(`${API_BASE}/api/session`, { form: fd, fallback: 'Session create failed' });
    const sessionId = payload.id;
    if (!sessionId) throw new Error('Session create returned no session ID');
    _setLastSessionId(sessionId);
    if (adopt && sessionModule && sessionModule.setCurrentSessionId) {
      sessionModule.setCurrentSessionId(sessionId);
    }
    if (sessionModule && sessionModule.loadSessions) sessionModule.loadSessions();
    return sessionId;
  }

  export async function loadSessionDocs(sessionId, opts = {}) {
    if (_paneHost === 'library') { _setLibraryHostDeferredLoad([sessionId, opts]); _setLastSessionId(sessionId); return; }
    _setLastSessionId(sessionId);
    const restoreMode = !!opts.restoreMode;
    const shouldRestoreOpen = Storage.getBool(_docOpenKey(sessionId));
    _dropLegacyMinimizedKeys();
    for (const [id, doc] of [...docs]) {
      if (doc.sessionId && doc.sessionId !== sessionId) docs.delete(id);
    }
    setActiveDocId(null);

    if (isOpen) _showLoadingOverlay();

    try {
      const res = await fetch(`${API_BASE}/api/documents/${sessionId}`, {
        credentials: 'same-origin',
        cache: 'no-store',
      });
      const allDocs = await res.json();
      _hideLoadingOverlay();
      const activeDocs = allDocs.filter(d => d.is_active);
      if (activeDocs.length === 0) {
        _syncDocIndicator();
        if (!restoreMode || shouldRestoreOpen) {
          if (!isOpen) openPanel();
          showEmptyState();
          renderTabs();
        }
        return;
      }
      for (const doc of activeDocs) {
        addDocToTabs(doc, sessionId);
      }
      _syncDocIndicator();
      const rememberedDocId = Storage.get(_docActiveKey(sessionId));
      const target = activeDocs.find(doc => doc.id === rememberedDocId) || activeDocs[0];
      if (rememberedDocId && target.id !== rememberedDocId) {
        Storage.remove(_docActiveKey(sessionId));
      }
      if (restoreMode && !shouldRestoreOpen) {
        if (isOpen) closePanel(undefined, { keepState: true });
        return;
      }
      _markDocVisibleState(sessionId, 'open');
      if (!isOpen) openPanel({ restore: restoreMode && shouldRestoreOpen });
      switchToDoc(target.id);
    } catch (e) {
      _hideLoadingOverlay();
      console.error('Failed to load session documents:', e);
      if (!isOpen) openPanel();
      showEmptyState();
    }
  }

  export function addDocToTabs(doc, sessionId) {
    const existing = docs.get(doc.id);
    const serverContent = doc.current_content || doc.content || '';
    const serverTitle = (doc.title || '').trim().toLowerCase();
    const serverRowBlank = (
      'current_content' in doc
      && doc.version_count != null
      && (!serverTitle || serverTitle === 'untitled')
      && !serverContent.trim()
      && (doc.version_count || 1) <= 1
      && doc.language !== 'email'
    );
    docs.set(doc.id, {
      id: doc.id,
      title: doc.title || '',
      language: doc.language || '',
      content: serverContent,
      version: doc.version_count || 1,
      sessionId: sessionId || doc.session_id,
      _blankDraft: serverRowBlank || (!!existing?._blankDraft && !serverContent.trim()),
      _serverHasContent: !!serverContent.trim(),
      userSetLanguage: !!doc.language,
      _composeAtts: existing?._composeAtts,
      _skipLocalDraftOnce: !!doc._skipLocalDraftOnce,
      sourceEmailUid:       doc.source_email_uid || null,
      sourceEmailFolder:    doc.source_email_folder || null,
      sourceEmailAccountId: doc.source_email_account_id || null,
      sourceEmailMessageId: doc.source_email_message_id || null,
      _serverContent: ('current_content' in doc) ? serverContent : existing?._serverContent,
      _serverRev: doc.revision || (('current_content' in doc) ? _contentRevision(serverContent) : existing?._serverRev),
      readOnly: ('read_only' in doc) ? !!doc.read_only : !!existing?.readOnly,
      researchKind: ('research_kind' in doc) ? (doc.research_kind || null) : (existing?.researchKind || null),
      area: doc.area || existing?.area || 'library',
    });
    _startRevisionPoll();
  }

  export function populateEditor(doc) {
    const titleInput = document.getElementById('doc-title-input');
    const textarea = docEditor();
    const langSelect = document.getElementById('doc-language-select');
    const badge = document.getElementById('doc-version-badge');

    if (titleInput) titleInput.value = doc.title || '';
    if (textarea) textarea.value = doc.current_content || doc.content || '';
    if (langSelect) langSelect.value = doc.language || 'markdown';
    if (badge) { const _v = doc.version_count || doc.version || 1; badge.textContent = `v${_v}`; badge.style.display = _v > 1 ? '' : 'none'; }
    { const _v = doc.version_count || doc.version || 1; const _dbtn = document.getElementById('doc-diff-toggle-btn'); if (_dbtn) _dbtn.style.display = _v > 1 ? '' : 'none'; }
    syncHighlighting();
  }

  export async function updateTitle(overrideDocId, overrideTitle) {
    const docId = overrideDocId || activeDocId;
    if (!docId) return;
    const title = overrideTitle || document.getElementById('doc-title-input')?.value;
    if (!title) return;
    try {
      await fetch(`${API_BASE}/api/document/${docId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title }),
      });
      clearDocLinkCache();
      if (docs.has(docId)) {
        docs.get(docId).title = title;
        renderTabs();
      }
    } catch (e) {
      console.error('Failed to update title:', e);
    }
  }

  /** Auto-title from content if still "Untitled". */
  export function autoTitleFromContent(content, docId) {
    const id = docId || activeDocId;
    if (!id) return;
    const doc = docs.get(id);
    if (!doc || (doc.title && doc.title !== '' && doc.title !== 'Untitled')) return;

    const text = (content || '').trimStart();
    if (!text) return;

    let title = null;

    const mdMatch = text.match(/^#{1,3}\s+(.+)/m);
    if (mdMatch) {
      title = mdMatch[1].trim();
    }

    if (!title) {
      const htmlMatch = text.match(/<h[1-3][^>]*>([^<]+)<\/h[1-3]>/i);
      if (htmlMatch) title = htmlMatch[1].trim();
    }

    if (!title) {
      const firstLine = text.split('\n').find(l => l.trim().length > 0);
      if (firstLine) {
        const cleaned = firstLine.trim();
        if (cleaned.length <= 60 && cleaned.length >= 2) {
          title = cleaned;
        }
      }
    }

    if (!title) return;

    title = title.replace(/[:#*`]+$/g, '').trim();
    if (title.length > 50) title = title.slice(0, 48) + '...';
    if (!title) return;

    updateTitle(id, title);
    const titleInput = document.getElementById('doc-title-input');
    if (titleInput && id === activeDocId) titleInput.value = title;
  }

  export async function updateLanguage() {
    if (!activeDocId) return;
    const select = document.getElementById('doc-language-select');
    if (!select) return;
    try {
      await fetch(`${API_BASE}/api/document/${activeDocId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ language: select.value }),
      });
      if (docs.has(activeDocId)) {
        docs.get(activeDocId).language = select.value;
        renderTabs();
      }
    } catch (e) {
      console.error('Failed to update language:', e);
    }
  }
