/** Document editor: tabbed multi-doc pane beside chat. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { openLibrary, closeLibrary, isLibraryOpen, initLibrary } from './library.js?v=20261027b9';
import documentComments from './comments.js?v=20261111k1';
import { esc as _esc } from '../ui/widgets/escape.js';
import { _paneHost, closeLibraryHost, isLibraryHostOpen, moveActiveDocumentToCurrentChat, moveActiveDocumentToNewChat, moveDocumentToChat, openInLibraryHost, workInChat } from './chrome.js';
import { _ensureDocPaneMounted, _maybeOpenDocFromHash, addDocToTabs, createDocument, ensureDocPanel, ensureEmailDraftEnvelope, injectFreshDoc, loadDocument, loadSessionDocs, newDocument, openEmailDraft, replaceEmailReplyBody } from './crud.js';
import { _parseEmailHeader, focusEmailReplyBody } from './emailBody.js';
import { generateEmailReply } from './emailSend.js';
import { closePanel, openPanel } from './panel.js';
import { openDocumentAtPage, setPendingPdfPage } from './pdfPane.js';
import { saveDocument } from './save.js';
import { clearSelection, getSelectionContext, restoreSelectionReference } from './selection.js';
import { _setLastSessionId, activeDocId, docs, isOpen, setActiveDocId, setApiBase } from './state.js';
import { handleDocUpdate, streamDocDelta, streamDocFinalize, streamDocOpen } from './stream.js';
import { enterDiffMode, exitDiffMode, handleDocSuggestions, isDiffModeActive } from './suggestions.js';
import { _dropLegacyMinimizedKeys, _syncDocIndicator, _visibleDocumentId, prepareDocumentOpen, switchToDoc } from './tabs.js';
import { docEditor } from './editorPort.js';

  export function init(apiBase) {
    setApiBase(apiBase);
    _dropLegacyMinimizedKeys();
    documentComments.init({ apiBase, getDocId: () => activeDocId, ui: uiModule, saveDocument });
    initLibrary({
      apiBase,
      esc: _esc,
      getDocs: () => docs,
      isOpen: () => isOpen,
      createDocument,
      newDocument,
      loadDocument,
      prepareDocumentOpen,
      openInLibraryHost,
      closeLibraryHost,
      isLibraryHostOpen,
      switchToDoc,
      openPanel,
      addDocToTabs,
      syncDocIndicator: _syncDocIndicator,
    });
    _maybeOpenDocFromHash();
    window.addEventListener('hashchange', _maybeOpenDocFromHash);
  }

  /** Clear all tab state (session switch). */
  export function clearAll() {
    docs.clear();
    setActiveDocId(null);
    _setLastSessionId('');
    if (isOpen) closePanel();
    _syncDocIndicator();
  }

  export function isPanelOpen() {
    return isOpen;
  }

  export function hasTextSelection() {
    const editor = docEditor();
    return !!editor && editor.selectionStart !== editor.selectionEnd;
  }

  export function getCurrentDocId() {
    return activeDocId;
  }

  // Library-edited doc never sent as chat context.
  export function getChatDocumentId() {
    return _paneHost === 'library' ? null : _visibleDocumentId();
  }

  export function getActiveEmailComposerContext() {
    const docId = _visibleDocumentId();
    if (!docId) return null;
    const doc = docs.get(docId);
    if (!doc || doc.language !== 'email') return null;
    const fields = _parseEmailHeader(doc.content || '');
    return {
      docId,
      sourceUid: fields.sourceUid || '',
      sourceFolder: fields.sourceFolder || 'INBOX',
      inReplyTo: fields.inReplyTo || '',
      to: fields.to || '',
      subject: fields.subject || '',
    };
  }

  /** Open email tab by source UID + folder.
   * @returns {string|null} docId */
  export function findEmailDocId(uid, folder) {
    if (uid == null) return null;
    const wantUid = String(uid);
    const wantFolder = (folder || '').trim();
    for (const [id, d] of docs) {
      if (d.language !== 'email') continue;
      const fields = _parseEmailHeader(d.content || '');
      if (fields.sourceUid && String(fields.sourceUid) === wantUid &&
          (!wantFolder || (fields.sourceFolder || '').trim() === wantFolder)) {
        return id;
      }
    }
    return null;
  }

const documentModule = {
  init,
  openPanel,
  closePanel,
  createDocument,
  newDocument,
  loadDocument,
  openDocumentAtPage,
  setPendingPdfPage,
  injectFreshDoc,
  replaceEmailReplyBody,
  ensureEmailDraftEnvelope,
  openEmailDraft,
  generateEmailReply,
  ensurePaneMounted: _ensureDocPaneMounted,
  loadSessionDocs,
  ensureDocPanel,
  saveDocument,
  handleDocUpdate,
  handleDocSuggestions,
  streamDocOpen,
  streamDocDelta,
  streamDocFinalize,
  isPanelOpen,
  hasTextSelection,
  enterDiffMode,
  exitDiffMode,
  isDiffModeActive,
  getCurrentDocId,
  getChatDocumentId,
  getActiveEmailComposerContext,
  focusEmailReplyBody,
  moveActiveDocumentToCurrentChat,
  moveActiveDocumentToNewChat,
  openInLibraryHost,
  closeLibraryHost,
  isLibraryHostOpen,
  workInChat,
  moveDocumentToChat,
  findEmailDocId,
  getSelectionContext,
  restoreSelectionReference,
  clearSelection,
  clearAll,
  openLibrary,
  closeLibrary,
  isLibraryOpen,
};

export {
  prepareDocumentOpen,
  setPendingPdfPage,
  openDocumentAtPage,
  focusEmailReplyBody,
  generateEmailReply,
  openPanel,
  closePanel,
  newDocument,
  openEmailDraft,
  createDocument,
  injectFreshDoc,
  replaceEmailReplyBody,
  ensureEmailDraftEnvelope,
  loadDocument,
  ensureDocPanel,
  loadSessionDocs,
  getSelectionContext,
  restoreSelectionReference,
  handleDocSuggestions,
  openInLibraryHost,
  closeLibraryHost,
  isLibraryHostOpen,
  workInChat,
  moveDocumentToChat,
  saveDocument,
  streamDocOpen,
  streamDocDelta,
  streamDocFinalize,
  handleDocUpdate,
};
export default documentModule;
window.documentModule = documentModule;
init(window.location.origin);
