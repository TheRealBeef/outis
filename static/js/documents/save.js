/** Document editor: save, edit conflicts, revision polling and version history. */

import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { renderLineDiff } from '../ui/widgets/lineDiff.js';
import documentComments from './comments.js?v=20261111k1';
import { placeDocDrawer } from './drawer.js';
import { errorHtml } from '../ui/widgets/panelStates.js';
import { subscribe as liveSubscribe, touches as liveTouches, debounce as liveDebounce, typingIn as liveTypingIn } from '../ui/live.js';
import { esc as _escHtml } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { populateEditor } from './crud.js';
import { _richTextContentToHtml } from './emailBody.js';
import { _normalizeRichTextImages } from './richImages.js';
import { syncHighlighting } from './sourceView.js';
import { API_BASE, _isRichTextLang, activeDocId, docs, isOpen, setActiveDocId } from './state.js';
import { _setDocumentSaveState } from './status.js';
import { handleDocUpdate } from './stream.js';
import { _syncDocIndicator, _visibleDocumentId, renderTabs, saveCurrentToMap } from './tabs.js';
import { docEditor } from './editorPort.js';
  let _lastAutoSaveErrorAt = 0;

  // ── edit-conflict detection ─────────────────────────────────────
  const _UTF8 = new TextEncoder();
  const _CRC_TABLE = (() => {
    const t = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
      t[n] = c >>> 0;
    }
    return t;
  })();
  export function _contentRevision(text) {
    let c = 0xFFFFFFFF;
    for (const b of _UTF8.encode(String(text ?? ''))) c = _CRC_TABLE[(c ^ b) & 0xFF] ^ (c >>> 8);
    return 'c' + ((c ^ 0xFFFFFFFF) >>> 0).toString(16).padStart(8, '0');
  }

  export function _noteServerContent(docId, content, revision) {
    const d = docId && docs.get(docId);
    if (!d || typeof content !== 'string') return;
    d._serverContent = content;
    d._serverRev = revision || _contentRevision(content);
  }

  function _textForDiff(content, lang) {
    const text = String(content || '');
    if (!_isRichTextLang(lang)) return text;
    const body = new DOMParser().parseFromString(text, 'text/html').body;
    const out = [];
    const walk = (node) => {
      for (const child of node.childNodes) {
        if (child.nodeType === 3) { out.push(child.textContent); continue; }
        if (child.nodeType !== 1) continue;
        const tag = child.tagName.toLowerCase();
        if (tag === 'br') { out.push('\n'); continue; }
        const block = /^(p|div|h[1-6]|li|tr|blockquote|pre|figure|figcaption|table|ul|ol|hr)$/.test(tag);
        if (block && out.length && !String(out[out.length - 1]).endsWith('\n')) out.push('\n');
        if (tag === 'li') out.push('- ');
        walk(child);
        if (tag === 'td' || tag === 'th') out.push(' | ');
        if (block) out.push('\n');
      }
    };
    walk(body);
    return out.join('').replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
  }

  let _conflictDialogOpen = false;
  async function _handleEditConflict(docId, mine, current) {
    const d = docs.get(docId);
    if (!d || !current) return false;
    const theirs = String(current.current_content ?? '');
    if (theirs === mine || theirs === d._serverContent) {
      _noteServerContent(docId, theirs, current.revision);
      return 'retry';
    }
    d._conflict = true;
    _setDocumentSaveState('conflict', docId);
    if (_conflictDialogOpen) return false;
    _conflictDialogOpen = true;
    const msg = document.createElement('p');
    msg.className = 'doc-conflict-msg';
    msg.textContent =
      `"${d.title || 'Untitled'}" was changed (another tab or device, or the assistant) while you were editing. `
      + 'Reload theirs discards your unsaved changes; Keep mine saves yours as a new version (theirs stays in the history).';
    const compare = document.createElement('details');
    compare.className = 'doc-conflict-compare';
    compare.innerHTML = '<summary>Compare (theirs → yours)</summary><div class="doc-conflict-diff"></div>';
    compare.querySelector('.doc-conflict-diff').appendChild(
      renderLineDiff(_textForDiff(theirs, current.language || d.language), _textForDiff(mine, d.language),
        { label: 'Differences between the saved version and yours' }));
    const choice = await uiModule.styledDialog({
      id: 'doc-conflict-overlay', title: 'Changed in another place', titleId: 'doc-conflict-title', portal: true,
      classes: { overlay: 'modal doc-conflict-overlay', box: 'modal-content doc-conflict-box' },
      body: [msg, compare],
      buttons: [
        { label: 'Decide later', value: 'later', attrs: { 'data-choice': 'later' } },
        { label: 'Reload theirs', value: 'reload', attrs: { 'data-choice': 'reload' } },
        { label: 'Keep mine', value: 'mine', kind: 'primary', attrs: { 'data-choice': 'mine' } },
      ],
      dismissValue: 'later',
      focus: '[data-choice="mine"]',
    }).done;
    _conflictDialogOpen = false;
    if (choice === 'reload') {
      d._conflict = false;
      d.content = theirs;
      _noteServerContent(docId, theirs, current.revision);
      handleDocUpdate({
        doc_id: docId, content: theirs, title: current.title || d.title,
        language: current.language || d.language, version: current.version_count || d.version,
      });
      _setDocumentSaveState('saved', docId);
      if (uiModule) uiModule.showToast('Reloaded the latest version');
      return false;
    }
    if (choice === 'mine') {
      d._conflict = false;
      _noteServerContent(docId, theirs, current.revision);
      d._keepMineNext = true;
      return 'retry';
    }
    return false;
  }

  let _revisionPollTimer = null;
  let _revisionPollBusy = false;
  async function _pollActiveRevision() {
    if (_revisionPollBusy || !isOpen || document.visibilityState !== 'visible') return;
    if (_versionSavedContent !== null || _versionRichStash) return;
    const docId = activeDocId;
    const d = docId && docs.get(docId);
    if (!d || !d._serverRev || d._conflict || String(docId).startsWith('_')) return;
    if (d._savesInFlight > 0) return;
    _revisionPollBusy = true;
    try {
      const info = await apiJson(`${API_BASE}/api/document/${encodeURIComponent(docId)}/revision`);
      if (!info.revision || info.revision === d._serverRev || activeDocId !== docId) return;
      const current = await apiJson(`${API_BASE}/api/document/${encodeURIComponent(docId)}`);
      if (activeDocId !== docId) return;
      saveCurrentToMap();
      const local = docs.get(docId);
      if (local._savesInFlight > 0 || (current.revision && current.revision === local._serverRev)) return;
      const unsaved = (local.content ?? '') !== (local._serverContent ?? local.content ?? '');
      if (!unsaved) {
        _noteServerContent(docId, current.current_content || '', current.revision);
        local.content = current.current_content || '';
        handleDocUpdate({
          doc_id: docId, content: local.content, title: current.title,
          language: current.language, version: current.version_count,
        });
        if (uiModule) uiModule.showToast('Updated with changes made elsewhere');
      } else {
        const res = await _handleEditConflict(docId, local.content, current);
        if (res === 'retry') saveDocument({ silent: true });
      }
    } catch (_) {
    } finally {
      _revisionPollBusy = false;
    }
  }
  let _revisionLiveOff = null;
  const _revisionPinged = liveDebounce(() => {
    if (liveTypingIn(null)) return;
    _pollActiveRevision();
  }, 300);
  export function _startRevisionPoll() {
    if (!_revisionLiveOff) {
      _revisionLiveOff = liveSubscribe('documents', (ping) => {
        if (activeDocId && liveTouches(ping, activeDocId)) _revisionPinged();
      });
    }
    if (_revisionPollTimer) return;
    _revisionPollTimer = setInterval(_pollActiveRevision, 15000);
  }
  export function _stopRevisionPoll() {
    _revisionLiveOff?.();
    _revisionLiveOff = null;
    if (!_revisionPollTimer) return;
    clearInterval(_revisionPollTimer);
    _revisionPollTimer = null;
  }

  /** Save manual edits. */
  export async function saveDocument({ silent = false, forceVersion = false, skipPaneRead = false, notify = true } = {}) {
    const savingDocId = _visibleDocumentId();
    if (!savingDocId || savingDocId.startsWith('_streaming_')) return false;  // not on the server yet
    const textarea = docEditor();
    if (isOpen && activeDocId === savingDocId && !skipPaneRead) saveCurrentToMap();
    const localDoc = docs.get(savingDocId);
    if (!localDoc) return false;
    localDoc._saveFailed = false;
    if (localDoc._conflict) {
      if (silent) return false;
      localDoc._conflict = false;
    }
    // read-only research doc never saved; edits local only, said once.
    if (localDoc.readOnly) {
      if (!silent) {
        uiModule?.showError?.('This research document is read-only; edit the report in the wiki instead (Research/<Project>/Report.md)');
      } else if (!localDoc._readOnlyNoticeShown
          && typeof localDoc._serverContent === 'string'
          && (localDoc.content ?? '') !== localDoc._serverContent) {
        localDoc._readOnlyNoticeShown = true;
        uiModule?.showToast?.('Read-only research document: edits are not saved. Edit the report in the wiki instead (Research/<Project>/Report.md).');
      }
      return false;
    }
    const contentToSave = localDoc.content ?? textarea?.value ?? '';
    const saveRevision = localDoc?._editRevision || 0;
    const saveRequest = (localDoc?._saveRequest || 0) + 1;
    if (localDoc) localDoc._saveRequest = saveRequest;
    _setDocumentSaveState('saving', savingDocId);
    const previousSave = localDoc?._saveQueueTail || Promise.resolve();
    let releaseSaveTurn = () => {};
    const saveTurn = new Promise(resolve => { releaseSaveTurn = resolve; });
    if (localDoc) {
      localDoc._saveQueueTail = previousSave.catch(() => {}).then(() => saveTurn);
    }
    await previousSave.catch(() => {});

    if (silent && !forceVersion && !localDoc._keepMineNext
        && typeof localDoc._serverContent === 'string'
        && contentToSave === localDoc._serverContent) {
      if (localDoc._saveRequest === saveRequest) {
        _setDocumentSaveState((localDoc._editRevision || 0) === saveRevision ? 'saved' : 'dirty', savingDocId);
      }
      releaseSaveTurn();
      return true;
    }

    localDoc._savesInFlight = (localDoc._savesInFlight || 0) + 1;
    try {
      const res = await fetch(`${API_BASE}/api/document/${savingDocId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({
          content: contentToSave,
          force_version: !!forceVersion || !!localDoc._keepMineNext,
          summary: localDoc._keepMineNext ? 'Kept my version over a newer edit'
            : (forceVersion ? 'Saved version' : undefined),
          base_revision: localDoc._serverRev || undefined,
        }),
      });
      if (res.status === 409) {
        const payload = await res.json().catch(() => ({}));
        const detail = payload && payload.detail;
        if (detail && detail.code === 'edit_conflict') {
          const outcome = await _handleEditConflict(savingDocId, contentToSave, detail.current);
          if (outcome === 'retry') {
            releaseSaveTurn();
            return saveDocument({ silent, forceVersion, skipPaneRead: true, notify });
          }
          return false;
        }
        if (typeof detail === 'string' && /read-only/i.test(detail)) {
          localDoc.readOnly = true;
          if (localDoc._saveRequest === saveRequest) _setDocumentSaveState('saved', savingDocId);
          if (!silent && uiModule) uiModule.showError(detail);
          return false;
        }
        throw new Error('Document save failed: HTTP 409');
      }
      if (res.status === 404) {
        if (silent && localDoc?.language === 'email') {
          return false;
        }
        if (docs.has(savingDocId)) docs.delete(savingDocId);
        if (activeDocId === savingDocId) {
          setActiveDocId(null);
          renderTabs();
        }
        _syncDocIndicator();
        if (!silent && uiModule) uiModule.showError('Document no longer exists');
        return false;
      }
      if (!res.ok) throw new Error(`Document save failed: HTTP ${res.status}`);
      const doc = await res.json();
      localDoc._saveFailed = false;
      const badge = document.getElementById('doc-version-badge');
      if (badge) { const _v = doc.version_count || 1; badge.textContent = `v${_v}`; badge.style.display = _v > 1 ? '' : 'none'; }
      let versionChanged = false;
      if (docs.has(savingDocId)) {
        const savedDoc = docs.get(savingDocId);
        const previousVersion = savedDoc.version || 1;
        savedDoc.version = Math.max(previousVersion, doc.version_count || 1);
        versionChanged = savedDoc.version !== previousVersion;
        savedDoc._keepMineNext = false;
        _noteServerContent(savingDocId, typeof doc.current_content === 'string' ? doc.current_content : contentToSave, doc.revision);
        if (savedDoc._saveRequest === saveRequest) {
          savedDoc.content = contentToSave;
          if ((contentToSave || '').trim()) savedDoc._blankDraft = false;
          savedDoc._serverHasContent = !!(contentToSave || '').trim();
          _setDocumentSaveState(
            (savedDoc._editRevision || 0) === saveRevision ? 'saved' : 'dirty',
            savingDocId,
          );
        }
      }
      if (versionChanged) renderTabs();
      _syncDocIndicator();
      if (!silent && uiModule) uiModule.showToast(forceVersion ? 'New version saved' : 'Document saved');
      return true;
    } catch (e) {
      console.error('Failed to save document:', e);
      localDoc._saveFailed = true;
      const failedDoc = docs.get(savingDocId);
      if (failedDoc?._saveRequest === saveRequest) _setDocumentSaveState('error', savingDocId);
      const now = Date.now();
      if (uiModule && notify && (!silent || now - _lastAutoSaveErrorAt > 10000)) {
        uiModule.showError(silent ? 'Autosave failed' : 'Failed to save document');
        _lastAutoSaveErrorAt = now;
      }
      return false;
    } finally {
      localDoc._savesInFlight = Math.max(0, (localDoc._savesInFlight || 1) - 1);
      releaseSaveTurn();
    }
  }

  /** Version history panel. */
  let _versionClickOutside = null;
  let _versionSavedContent = null;
  export let _versionRichStash = null;
  export async function toggleVersionHistory() {
    const panel = document.getElementById('doc-version-panel');
    if (!panel || !activeDocId) return;

    if (panel.classList.contains('hidden')) {
      panel.style.zIndex = String(topPortalZ());
      const ta = docEditor();
      _versionSavedContent = ta ? ta.value : null;

      try { documentComments.close(); } catch (_) {}
      placeDocDrawer(panel);

      panel.classList.remove('hidden');
      await loadVersionHistory();
      setTimeout(() => {
        _versionClickOutside = (e) => {
          if (e.target.closest?.('.doc-conflict-overlay, #styled-prompt-overlay')) return;
          if (!panel.contains(e.target) && e.target.id !== 'doc-version-badge') {
            _closeVersionPanel();
          }
        };
        document.addEventListener('click', _versionClickOutside, true);
      }, 0);
    } else {
      _closeVersionPanel();
    }
  }

  export function _closeVersionPanel() {
    const panel = document.getElementById('doc-version-panel');
    if (panel) panel.classList.add('hidden');
    _endRichVersionPreview();
    if (_versionSavedContent !== null) {
      const ta = docEditor();
      if (ta) ta.value = _versionSavedContent;
      syncHighlighting();
      _versionSavedContent = null;
    }
    if (_versionClickOutside) {
      document.removeEventListener('click', _versionClickOutside, true);
      _versionClickOutside = null;
    }
  }

  function _changesSummaryHtml(ch) {
    if (!ch || !ch.total) return '';
    const parts = [];
    const row = (cls, sign, line) => {
      const text = String(line).slice(0, 300);
      return `<div class="${cls}" title="${_escHtml(text)}">${sign}${_escHtml(text)}</div>`;
    };
    for (const line of (ch.removed || []).slice(0, 2)) {
      if (line) parts.push(row('sp-diff-del', '- ', line));
    }
    for (const line of (ch.added || []).slice(0, 2)) {
      if (line) parts.push(row('sp-diff-add', '+ ', line));
    }
    const extra = ch.total - 4;
    if (extra > 0) parts.push(`<div class="doc-version-diff-more">+${extra} more changes</div>`);
    return parts.join('');
  }

  export async function _versionWithContent(v) {
    if (v && typeof v.content === 'string') return v;
    try {
      const full = await apiJson(`${API_BASE}/api/document/${activeDocId}/version/${v.version_number}`);
      return { ...v, content: full.content || '' };
    } catch {
      if (uiModule) uiModule.showError('Failed to load that version');
      return null;
    }
  }

  async function loadVersionHistory() {
    if (!activeDocId) return;
    const list = document.getElementById('doc-version-list');
    if (!list) return;

    try {
      const res = await fetch(`${API_BASE}/api/document/${activeDocId}/versions`);
      const versions = await res.json();

      const diffs = versions.map(v => _changesSummaryHtml(v.changes));

      list.innerHTML = versions.map((v, i) => `
        <div class="doc-version-item" data-version="${v.version_number}">
          <div class="doc-version-info">
            <span class="doc-version-num">v${v.version_number}</span>
            ${i === 0 ? '<span class="doc-version-latest">latest</span>' : `<span class="doc-version-source">${_escHtml(String(v.source || ''))}</span>`}<span class="doc-version-time">${v.created_at ? fmtDateTime(v.created_at) : ''}</span>
          </div>
          ${v.summary ? `<div class="doc-version-summary">${_escHtml(String(v.summary))}</div>` : ''}
          ${diffs[i] ? `<div class="doc-version-diff">${diffs[i]}</div>` : ''}
          <div class="doc-version-actions">
            ${i > 0 ? `<button class="doc-version-restore" data-version="${v.version_number}">Restore</button>` : ''}
            <button class="doc-version-compare" data-version="${v.version_number}" title="Compare this version with the document as it is now">Compare</button>
            <button class="doc-version-name" data-version="${v.version_number}" title="Name this version (named versions are kept as checkpoints)">Name</button>
          </div>
        </div>
      `).join('');
      list.querySelectorAll('.doc-version-compare').forEach(btn => {
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          const v = versions.find(x => String(x.version_number) === btn.dataset.version);
          if (v) _versionWithContent(v).then(full => { if (full) _showVersionCompare(full); });
        });
      });
      list.querySelectorAll('.doc-version-name').forEach(btn => {
        btn.addEventListener('click', async (e) => {
          e.stopPropagation();
          const num = parseInt(btn.dataset.version);
          const v = versions.find(x => x.version_number === num);
          const name = await uiModule.styledPrompt('Name for this version', {
            title: `Name v${num}`, defaultValue: v && v.summary && v.summary !== 'Manual edit' ? v.summary : '',
            confirmText: 'Save',
          });
          if (!name) return;
          try {
            await apiJson(`${API_BASE}/api/document/${encodeURIComponent(activeDocId)}/version/${num}`, { method: 'PATCH', body: { name } });
            await loadVersionHistory();
          } catch (err) {
            if (uiModule) uiModule.showError('Could not name the version');
          }
        });
      });

      list.querySelectorAll('.doc-version-restore').forEach(btn => {
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          restoreVersion(parseInt(btn.dataset.version));
        });
      });

      list.querySelectorAll('.doc-version-item').forEach(item => {
        item.addEventListener('click', (e) => {
          if (e.target.closest('.doc-version-actions')) return;
          list.querySelectorAll('.doc-version-item.active').forEach(el => el.classList.remove('active'));
          item.classList.add('active');
          previewVersion(parseInt(item.dataset.version));
        });
      });
    } catch (e) {
      list.innerHTML = errorHtml({ text: 'The versions could not be loaded.', compact: true });
    }
  }

  function _versionPreviewRichSurface() {
    const doc = activeDocId && docs.get(activeDocId);
    if (!doc || !_isRichTextLang(doc.language)) return null;
    const rich = document.getElementById('doc-email-richbody');
    return rich && rich.style.display !== 'none' ? rich : null;
  }

  export function _dropVersionPreview() {
    if (_versionRichStash === null && _versionSavedContent === null) return;
    _versionRichStash = null;
    _versionSavedContent = null;
    const rich = document.getElementById('doc-email-richbody');
    if (rich) {
      rich.setAttribute('contenteditable', 'true');
      rich.classList.remove('doc-version-previewing');
    }
  }

  export function _endRichVersionPreview() {
    const rich = document.getElementById('doc-email-richbody');
    if (_versionRichStash !== null && rich) {
      rich.innerHTML = _versionRichStash;
      rich.setAttribute('contenteditable', 'true');
      rich.classList.remove('doc-version-previewing');
    }
    _versionRichStash = null;
  }

  /** Preview version in editor (no save). */
  async function previewVersion(num) {
    if (!activeDocId) return;
    try {
      const res = await fetch(`${API_BASE}/api/document/${activeDocId}/version/${num}`);
      const ver = await res.json();
      const rich = _versionPreviewRichSurface();
      if (rich) {
        if (_versionRichStash === null) _versionRichStash = rich.innerHTML;
        rich.innerHTML = _richTextContentToHtml(ver.content || '');
        _normalizeRichTextImages(rich);
        rich.setAttribute('contenteditable', 'false');
        rich.classList.add('doc-version-previewing');
        return;
      }
      const textarea = docEditor();
      if (textarea) textarea.value = ver.content || '';
      syncHighlighting();
    } catch (e) {
      console.error('Failed to preview version:', e);
    }
  }

  function _showVersionCompare(v) {
    const doc = docs.get(activeDocId);
    if (!doc) return;
    if (_versionRichStash === null && _versionSavedContent === null) saveCurrentToMap();
    const current = _versionSavedContent !== null ? _versionSavedContent : (doc.content || '');
    const msg = document.createElement('p');
    msg.className = 'doc-conflict-msg';
    msg.textContent =
      `Lines starting with "-" are only in v${v.version_number}${v.summary ? ` (${v.summary})` : ''}; "+" lines were added since.`;
    const diff = document.createElement('div');
    diff.className = 'doc-conflict-diff';
    diff.appendChild(
      renderLineDiff(_textForDiff(v.content, doc.language), _textForDiff(current, doc.language),
        { label: `Differences between v${v.version_number} and the current document` }));
    const dlg = uiModule.styledDialog({
      id: 'doc-version-compare-overlay', title: `v${v.version_number} → now`, titleId: 'doc-vcompare-title',
      closeButton: true, portal: true,
      classes: { overlay: 'modal doc-conflict-overlay', box: 'modal-content doc-conflict-box' },
      body: [msg, diff],
      focus: '.close-btn',
    });
    dlg.foot.remove();
  }

  /** Restore old version (creates new version). */
  async function restoreVersion(num) {
    if (!activeDocId) return;
    try {
      const res = await fetch(`${API_BASE}/api/document/${activeDocId}/restore/${num}`, {
        method: 'POST',
      });
      const doc = await res.json();
      _versionRichStash = null;
      const _rich = document.getElementById('doc-email-richbody');
      if (_rich) { _rich.setAttribute('contenteditable', 'true'); _rich.classList.remove('doc-version-previewing'); }
      populateEditor(doc);
      _versionSavedContent = null;
      if (docs.has(activeDocId)) {
        const d = docs.get(activeDocId);
        d.content = doc.current_content || '';
        d.version = doc.version_count || 1;
        _noteServerContent(activeDocId, d.content, doc.revision);
      }
      await loadVersionHistory();
      if (uiModule) uiModule.showToast(`Restored to v${num}`);
    } catch (e) {
      console.error('Failed to restore version:', e);
      if (uiModule) uiModule.showError('Failed to restore version');
    }
  }
