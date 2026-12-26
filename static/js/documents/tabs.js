/** Document editor: tab bar, tab switching / closing, loading overlay and open-tab bookkeeping. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import { langIcon } from '../ui/widgets/langIcons.js?v=20260831richtexttools91';
import spinnerModule from '../ui/widgets/spinner.js';
import documentComments from './comments.js?v=20261111k1';
import { errorText } from '../ui/widgets/panelStates.js';
import { CLOSE_ICON } from '../ui/window/shell.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { setChatDocsButton } from '../chat/docsButton.js';
import { _paneHost, _syncHeaderActions, _syncHostHeader, _syncTrustChip, showDocTabMenu } from './chrome.js';
import { _autoCreateSession, addDocToTabs, autoTitleFromContent, createDocument, loadDocument, updateTitle } from './crud.js';
import { _buildEmailContent, _persistEmailLocalDraftSoon, _sanitizedRichTextHtml, _showRichTextEditor, _syncRichEmptyImport } from './emailBody.js';
import { _hideEmailFields, _showEmailFields } from './emailCompose.js';
import { closePanel } from './panel.js';
import { _setDocxPreviewActive, _setMarkdownPreviewActive, exitHtmlPreview, toggleCsvPreview, toggleHtmlPreview } from './previews.js';
import { _hideRichSelectionToolbar, _hideRichSlashMenu } from './richTools.js';
import { _endRichVersionPreview, _noteServerContent, _versionRichStash, saveDocument, toggleVersionHistory } from './save.js';
import { clearSelection } from './selection.js';
import { _sourceMetricsStale, attemptAutoDetect, syncHighlighting } from './sourceView.js';
import { API_BASE, _autoSaveDebounce, _isDocxLang, _isRichTextLang, _lastSessionId, _setAutoSaveDebounce, _setHtmlPreviewActive, activeDocId, docs, isOpen, setActiveDocId } from './state.js';
import { _closeDocumentOutline, _renderDocumentSaveState, _scheduleDocumentStats, _setDocumentHistoryControlState, _syncEditorPlaceholder } from './status.js';
import { _announceDocShown, _refreshMarkdownPreviewIfVisible } from './stream.js';
import { _diffModeActive, _diffReviewText, _restoreSuggestionsFromStorage, exitDiffMode } from './suggestions.js';
import { docEditor, keepLineEnds, mdPreviewWanted } from './editorPort.js';
  let _isEditingTabTitle = false;

  export const _docOpenKey = (sessionId) => 'outis-doc-open-' + sessionId;
  const _LEGACY_DOC_MINIMIZED_PREFIX = 'outis-doc-minimized-';
  let _legacyMinimizedSwept = false;
  export function _dropLegacyMinimizedKeys() {
    if (_legacyMinimizedSwept) return;
    _legacyMinimizedSwept = true;
    for (const k of Storage.keys()) if (k.startsWith(_LEGACY_DOC_MINIMIZED_PREFIX)) Storage.remove(k);
  }
  export const _docActiveKey = (sessionId) => 'outis-doc-active-' + sessionId;

  function _rememberActiveDoc(docId) {
    const doc = docs.get(docId);
    const sessionId = doc?.sessionId || _lastSessionId || sessionModule?.getCurrentSessionId?.();
    if (sessionId && docId) Storage.set(_docActiveKey(sessionId), docId);
  }

  function _forgetActiveDoc(sessionId, docId) {
    if (!sessionId || Storage.get(_docActiveKey(sessionId)) !== docId) return;
    Storage.remove(_docActiveKey(sessionId));
  }

  export function _markDocVisibleState(sessionId, state) {
    if (!sessionId) return;
    if (state === 'open') Storage.set(_docOpenKey(sessionId), '1');
    else Storage.remove(_docOpenKey(sessionId));
  }

  export function prepareDocumentOpen(sessionId) {
    if (sessionId) _markDocVisibleState(sessionId, 'open');
  }

  export function _ensureAgentMode() {
    if (window.__outisGetChatMode?.() !== 'agent') window.__outisSetChatMode?.('agent');
  }

  /** Count of the current chat's docs (session-less email drafts excluded). */
  function _chatDocCount(sid) {
    let n = 0;
    for (const d of docs.values()) {
      if (d.sessionId ? (!sid || d.sessionId === sid) : d.language !== 'email') n++;
    }
    return n;
  }

  /** Sync doc indicators: chat header Documents button, overflow entry, session list. */
  export function _syncDocIndicator() {
    const btn = document.getElementById('overflow-doc-btn');
    const sid = sessionModule?.getCurrentSessionId();
    const count = _chatDocCount(sid);
    const hasDocs = count > 0;
    if (btn) btn.classList.toggle('has-docs', hasDocs);
    if (btn) btn.style.display = hasDocs ? 'none' : '';
    setChatDocsButton({ count, active: isOpen && _paneHost !== 'library' });
    if (sid && sessionModule.setSessionHasDocs) {
      sessionModule.setSessionHasDocs(sid, hasDocs);
    }
  }

  // ── Tab bar ─────────────────────────────────────────────────────

  function updateArrowVisibility(scrollArea, leftBtn, rightBtn) {
    const atLeft = scrollArea.scrollLeft <= 0;
    const atRight = scrollArea.scrollLeft + scrollArea.clientWidth >= scrollArea.scrollWidth - 1;
    leftBtn.style.display = atLeft ? 'none' : '';
    rightBtn.style.display = atRight ? 'none' : '';
    scrollArea.classList.toggle('is-at-left', atLeft);
    scrollArea.classList.toggle('is-at-right', atRight);
  }

  export function _wireSwipeDismiss(el) {
    if (!el) return;
    const DISMISS_THRESHOLD = 50;
    const VELOCITY_THRESHOLD = 0.3;
    const RUBBER_RESISTANCE = 0.35;
    let startY = 0, startX = 0, lastY = 0, lastT = 0, velocity = 0;
    let dragging = false, cancelled = false;
    const getPane = () => document.getElementById('doc-editor-pane');
    let pane = null;

    el.addEventListener('touchstart', (e) => {
      if (window.innerWidth > 768 || e.touches.length !== 1) return;
      pane = getPane();
      if (!pane) return;
      const t = e.touches[0];
      startY = t.clientY; startX = t.clientX; lastY = startY; lastT = e.timeStamp;
      velocity = 0; dragging = false; cancelled = false;
    }, { passive: true });

    el.addEventListener('touchmove', (e) => {
      if (cancelled || !pane || window.innerWidth > 768) return;
      const t = e.touches[0];
      const dx = Math.abs(t.clientX - startX);
      const dy = t.clientY - startY;
      if (!dragging) {
        if (dx > 40 && dx > Math.abs(dy) * 2) { cancelled = true; return; }
        if (Math.abs(dy) > 8) {
          dragging = true;
          pane.style.animation = 'none';
          pane.style.transition = 'none';
          pane.style.willChange = 'transform';
        } else return;
      }
      const dt = e.timeStamp - lastT;
      if (dt > 0) velocity = velocity * 0.6 + ((t.clientY - lastY) / dt) * 0.4;
      lastY = t.clientY; lastT = e.timeStamp;
      e.preventDefault();
      pane.style.transform = dy > 0 ? `translateY(${dy}px)` : `translateY(${dy * RUBBER_RESISTANCE}px)`;
    }, { passive: false });

    const endSwipe = () => {
      if (!dragging || !pane) { pane = null; return; }
      const p = pane; pane = null; dragging = false;
      p.style.willChange = '';
      const dy = lastY - startY;
      const shouldDismiss = dy > DISMISS_THRESHOLD || (dy > 20 && velocity > VELOCITY_THRESHOLD);
      if (shouldDismiss) {
        closePanel('down');
      } else {
        p.style.transition = 'transform 0.25s cubic-bezier(0.2, 0.9, 0.3, 1.05)';
        p.style.transform = '';
        setTimeout(() => { p.style.transition = ''; }, 260);
      }
    };
    el.addEventListener('touchend', endSwipe, { passive: true });
    el.addEventListener('touchcancel', endSwipe, { passive: true });
  }

  export function renderTabs() {
    _syncHostHeader();
    if (_isEditingTabTitle) return;
    const tabBar = document.getElementById('doc-tab-bar');
    if (!tabBar) return;

    const paneEl = document.querySelector('.doc-editor-pane');
    const isDocLeft = paneEl && paneEl.classList.contains('doc-left');
    let html = '';
    html += '<button class="doc-tab-arrow doc-tab-arrow-left" id="doc-tab-left" title="Scroll left">&#x2039;</button>';
    html += '<div class="doc-tab-scroll" id="doc-tab-scroll">';
    const curSession = sessionModule?.getCurrentSessionId() || '';
    let _anyTab = false;
    for (const [id, doc] of docs) {
      if (doc.sessionId && curSession && doc.sessionId !== curSession) continue;
      _anyTab = true;
      const isActive = id === activeDocId;
      const title = doc.title || 'Untitled';
      const shortTitle = title.length > 24 ? title.slice(0, 22) + '...' : title;
      const menuBtn = `<button class="doc-tab-menu-btn" data-doc-id="${id}" title="Document actions">${svgIcon('ellipsis', { size: 14 })}</button>`;
      const ver = doc.version || doc.version_count || 1;
      const verChip = `<span class="doc-tab-version" data-doc-id="${id}" title="Version history">v${ver}</span>`;
      const lic = (doc.language && doc.language !== 'text')
        ? langIcon(doc.language, 12, { style: 'opacity:0.65;flex-shrink:0;color:currentColor;margin-right:4px;' })
        : '';
      const langChip = `<span class="doc-tab-lang">${lic}</span>`;
      html += `<div class="doc-tab${isActive ? ' active' : ''}" draggable="true" data-doc-id="${id}" title="${_esc(title)}">
        ${verChip}${langChip}<span class="doc-tab-title">${_esc(shortTitle)}</span>
        ${menuBtn}<button class="doc-tab-close" data-doc-id="${id}" title="Unlink from chat (kept in the Library)">${CLOSE_ICON}</button>
      </div>`;
    }
    if (!_anyTab && isOpen && !activeDocId) {
      html += `<div class="doc-tab active doc-tab-ghost" title="New document — start typing"><span class="doc-tab-title">Untitled</span></div>`;
    }
    html += `<button class="doc-tab-new" id="doc-tab-new-btn" title="New document">${svgIcon('plus', { size: 12 })}</button>`;
    html += '</div>';
    html += '<button class="doc-tab-arrow doc-tab-arrow-right" id="doc-tab-right" title="Scroll right">&#x203A;</button>';
    const _winTools = tabBar.querySelector(':scope > .doc-window-tools');
    tabBar.innerHTML = html;
    if (_winTools) tabBar.appendChild(_winTools);

    const scrollArea = document.getElementById('doc-tab-scroll');
    const leftBtn = document.getElementById('doc-tab-left');
    const rightBtn = document.getElementById('doc-tab-right');
    if (scrollArea && leftBtn && rightBtn) {
      leftBtn.addEventListener('click', () => scrollArea.scrollBy({ left: -120, behavior: 'smooth' }));
      rightBtn.addEventListener('click', () => scrollArea.scrollBy({ left: 120, behavior: 'smooth' }));
      requestAnimationFrame(() => {
        if (scrollArea.isConnected) updateArrowVisibility(scrollArea, leftBtn, rightBtn);
      });
      scrollArea.addEventListener('scroll', () => updateArrowVisibility(scrollArea, leftBtn, rightBtn));
    }

    if (!tabBar._swipeWired) { tabBar._swipeWired = true; _wireSwipeDismiss(tabBar); }

    const _scrollTabIntoView = (tab, behavior = 'smooth') => {
      const sa = document.getElementById('doc-tab-scroll');
      if (!sa || !tab) return;
      const EDGE_PAD = 30;
      const tabLeft = tab.offsetLeft;
      const tabRight = tabLeft + tab.offsetWidth;
      const visLeft = sa.scrollLeft + EDGE_PAD;
      const visRight = sa.scrollLeft + sa.clientWidth - EDGE_PAD;
      if (tabRight > visRight) {
        sa.scrollTo({ left: sa.scrollLeft + tabRight - visRight, behavior });
      } else if (tabLeft < visLeft) {
        sa.scrollTo({ left: Math.max(0, sa.scrollLeft + tabLeft - visLeft), behavior });
      }
    };
    let _tabClickTimer = null;
    tabBar.querySelectorAll('.doc-tab').forEach(tab => {
      tab.addEventListener('click', (e) => {
        if (e.target.closest('.doc-tab-close') || e.target.closest('.doc-tab-play') || e.target.closest('.doc-tab-menu-btn') || e.target.closest('.doc-tab-version')) return;
        if (_isEditingTabTitle) return;
        if (e.target.classList.contains('doc-tab-title')) {
          clearTimeout(_tabClickTimer);
          _tabClickTimer = setTimeout(() => { switchToDoc(tab.dataset.docId); _scrollTabIntoView(tab); }, 250);
        } else {
          switchToDoc(tab.dataset.docId);
          _scrollTabIntoView(tab);
        }
      });
      tab.addEventListener('dblclick', (e) => {
        clearTimeout(_tabClickTimer);
        const titleSpan = tab.querySelector('.doc-tab-title');
        if (!titleSpan) return;
        e.stopPropagation();
        const docId = tab.dataset.docId;
        const doc = docs.get(docId);
        if (!doc) return;
        startTitleEdit(titleSpan, docId, doc);
      });
    });

    if (tabBar._closeHandler) tabBar.removeEventListener('click', tabBar._closeHandler);
    tabBar._closeHandler = (e) => {
      const verBtn = e.target.closest('.doc-tab-version');
      if (verBtn) {
        e.stopPropagation();
        const docId = verBtn.dataset.docId;
        if (docId) { if (docId !== activeDocId) switchToDoc(docId); toggleVersionHistory(); }
        return;
      }
      const playBtn = e.target.closest('.doc-tab-play');
      if (playBtn) {
        e.stopPropagation();
        const docId = playBtn.dataset.docId;
        if (docId) {
          if (docId !== activeDocId) switchToDoc(docId);
          toggleHtmlPreview();
        }
        return;
      }
      const menuBtnEl = e.target.closest('.doc-tab-menu-btn');
      if (menuBtnEl) {
        e.stopPropagation();
        const docId = menuBtnEl.dataset.docId;
        if (docId) showDocTabMenu(menuBtnEl, docId);
        return;
      }
      const closeBtn = e.target.closest('.doc-tab-close');
      if (!closeBtn) return;
      e.stopPropagation();
      const docId = closeBtn.dataset.docId;
      if (docId) closeTab(docId);
    };
    tabBar.addEventListener('click', tabBar._closeHandler);

    initTabDragReorder(tabBar);

    const newBtn = document.getElementById('doc-tab-new-btn');
    if (newBtn) {
      newBtn.addEventListener('click', async () => {
        let sessionId = docs.get(activeDocId)?.sessionId
          || _lastSessionId
          || (sessionModule && sessionModule.getCurrentSessionId());
        if (!sessionId) {
          try {
            sessionId = await _autoCreateSession();
          } catch (e) {
            console.error('Failed to auto-create session for document:', e);
            return;
          }
        }
        createDocument(sessionId);
      });
    }

    requestAnimationFrame(() => {
      const at = document.getElementById('doc-tab-scroll')?.querySelector('.doc-tab.active');
      _scrollTabIntoView(at, 'auto');
    });
  }

  function startTitleEdit(titleSpan, docId, doc) {
    if (_isEditingTabTitle) return;
    _isEditingTabTitle = true;

    const fullTitle = doc.title || '';
    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'doc-tab-title-input';
    input.value = fullTitle;

    titleSpan.replaceWith(input);
    input.focus();
    input.select();

    function commitEdit() {
      if (!_isEditingTabTitle) return;
      const newTitle = input.value.trim();
      _isEditingTabTitle = false;
      doc.title = newTitle;
      if (docId === activeDocId) {
        const titleInput = document.getElementById('doc-title-input');
        if (titleInput) titleInput.value = newTitle;
      }
      updateTitle(docId, newTitle);
      renderTabs();
    }

    function cancelEdit() {
      _isEditingTabTitle = false;
      renderTabs();
    }

    input.addEventListener('blur', commitEdit);
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        input.removeEventListener('blur', commitEdit);
        commitEdit();
      } else if (e.key === 'Escape') {
        e.preventDefault();
        input.removeEventListener('blur', commitEdit);
        cancelEdit();
      }
    });
  }

  function initTabDragReorder(tabBar) {
    let dragId = null;

    tabBar.querySelectorAll('.doc-tab').forEach(tab => {
      tab.addEventListener('dragstart', (e) => {
        dragId = tab.dataset.docId;
        tab.classList.add('dragging');
        e.dataTransfer.effectAllowed = 'move';
      });

      tab.addEventListener('dragend', () => {
        tab.classList.remove('dragging');
        dragId = null;
        tabBar.querySelectorAll('.doc-tab').forEach(t => t.classList.remove('drag-over'));
      });

      tab.addEventListener('dragover', (e) => {
        e.preventDefault();
        e.dataTransfer.dropEffect = 'move';
        if (tab.dataset.docId !== dragId) {
          tab.classList.add('drag-over');
        }
      });

      tab.addEventListener('dragleave', () => {
        tab.classList.remove('drag-over');
      });

      tab.addEventListener('drop', (e) => {
        e.preventDefault();
        tab.classList.remove('drag-over');
        const targetId = tab.dataset.docId;
        if (!dragId || dragId === targetId) return;

        const entries = [...docs.entries()];
        const fromIdx = entries.findIndex(([k]) => k === dragId);
        const toIdx = entries.findIndex(([k]) => k === targetId);
        if (fromIdx === -1 || toIdx === -1) return;

        const [moved] = entries.splice(fromIdx, 1);
        entries.splice(toIdx, 0, moved);

        docs.clear();
        for (const [k, v] of entries) docs.set(k, v);

        renderTabs();
      });
    });
  }

  export function showEmptyState() {
    setActiveDocId(null);
    _setDocumentHistoryControlState(false, false);
    const textarea = docEditor();
    const langSelect = document.getElementById('doc-language-select');
    const badge = document.getElementById('doc-version-badge');

    if (textarea) textarea.value = '';
    _syncEditorPlaceholder();
    if (textarea) textarea.disabled = false;
    if (langSelect) langSelect.value = '';
    if (badge) badge.textContent = '';
    _hideLoadingOverlay();
    syncHighlighting();
    renderTabs();
  }

  let _loadingSpinner = null;
  export function _showLoadingOverlay() {
    const wrap = document.getElementById('doc-editor-wrap');
    if (!wrap) return;
    let overlay = wrap.querySelector('.doc-loading-overlay');
    if (!overlay) {
      overlay = document.createElement('div');
      overlay.className = 'doc-loading-overlay';
      wrap.appendChild(overlay);
    }
    overlay.innerHTML = '';
    overlay.style.display = '';
    _loadingSpinner = spinnerModule.create('', 'clean', 'whirlpool');
    const el = _loadingSpinner.createElement();
    overlay.appendChild(el);
    _loadingSpinner.start();
  }

  export function _hideLoadingOverlay() {
    if (_loadingSpinner) { _loadingSpinner.destroy(); _loadingSpinner = null; }
    const overlay = document.querySelector('.doc-loading-overlay');
    if (overlay) overlay.style.display = 'none';
  }

  export function _isFormBackedDoc(content) {
    const c = content || '';
    return /<!--\s*pdf_form_source\s+upload_id="[^"]+"/.test(c)
        || /<!--\s*pdf_source\s+upload_id="[^"]+"/.test(c);
  }

  export function _dismissDocKb() {
    if (!(('ontouchstart' in window) || (navigator.maxTouchPoints || 0) > 0)) return;
    const formatted = docEditor();
    if (formatted?.kind === 'formatted' && formatted.hasFocus()) { formatted.blur(); return; }
    const ta = document.getElementById('doc-editor-textarea');
    const ae = document.activeElement;
    const el = (ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA')) ? ae : ta;
    if (!el) return;
    try {
      el.setAttribute('readonly', 'readonly');
      el.blur();
      setTimeout(() => { try { el.removeAttribute('readonly'); } catch (_) {} }, 120);
    } catch (_) { try { el.blur(); } catch (_) {} }
  }

  export function switchToDoc(docId) {
    if (!docs.has(docId)) return;
    _announceDocShown(docId);
    _closeDocumentOutline();
    _hideRichSelectionToolbar();
    _hideRichSlashMenu();
    _hideLoadingOverlay();
    if (_diffModeActive) exitDiffMode(true);

    const staleRunOutput = document.getElementById('doc-run-output');
    if (staleRunOutput) {
      staleRunOutput.style.display = 'none';
      staleRunOutput.innerHTML = '';
    }
    const staleHtmlPreview = document.getElementById('doc-html-preview');
    if (staleHtmlPreview) {
      staleHtmlPreview.style.display = 'none';
      staleHtmlPreview.srcdoc = '';
    }
    const staleCsvPreview = document.getElementById('doc-csv-preview');
    if (staleCsvPreview) staleCsvPreview.style.display = 'none';
    _setHtmlPreviewActive(false);

    const mountedPane = document.getElementById('doc-editor-pane');
    if (mountedPane?.dataset.activeDocumentId === activeDocId) saveCurrentToMap();

    const prevId = activeDocId;
    if (prevId && prevId !== docId && _isDiscardableBlankDraft(docs.get(prevId))) {
      // ?if_blank=1: server refuses if content gained.
      fetch(`${API_BASE}/api/document/${prevId}?if_blank=1`, { method: 'DELETE' }).catch(() => {});
      docs.delete(prevId);
      _syncDocIndicator();
    }

    setActiveDocId(docId);
    if (mountedPane) mountedPane.dataset.activeDocumentId = docId;
    _rememberActiveDoc(docId);
    clearSelection();
    const doc = docs.get(docId);
    _renderDocumentSaveState();
    documentComments.onDocChanged();
    _setDocumentHistoryControlState(false, false);

    const titleInput = document.getElementById('doc-title-input');
    const textarea = docEditor();
    const langSelect = document.getElementById('doc-language-select');
    const badge = document.getElementById('doc-version-badge');

    if (titleInput) titleInput.value = doc.title || '';
    if (textarea && doc.language !== 'email') textarea.value = doc.content || '';
    if (langSelect) langSelect.value = doc.language || 'markdown';
    if (badge) { const _v = doc.version || 1; badge.textContent = `v${_v}`; badge.style.display = _v > 1 ? '' : 'none'; }
    _syncTrustChip();
    { const _v = doc.version || 1; const _dbtn = document.getElementById('doc-diff-toggle-btn'); if (_dbtn) _dbtn.style.display = _v > 1 ? '' : 'none'; }
    if (_isRichTextLang(doc.language)) {
      const _srcWrap = document.getElementById('doc-editor-wrap');
      if (_srcWrap) _srcWrap.style.display = 'none';
    }
    syncHighlighting();
    requestAnimationFrame(() => {
      const ta2 = document.getElementById('doc-editor-textarea');
      const code2 = document.getElementById('doc-editor-code');
      const pre2 = document.getElementById('doc-editor-highlight');
      if (_sourceMetricsStale) return;
      if (ta2 && code2 && pre2) {
        code2.style.minHeight = ta2.scrollHeight + 'px';
        pre2.scrollTop = ta2.scrollTop;
      }
    });

    if (!doc.userSetLanguage && !doc.language) {
      setTimeout(attemptAutoDetect, 100);
    }

    const isMd = (doc.language || 'markdown') === 'markdown';
    const isPdf = _isFormBackedDoc(doc.content || '');

    if (isPdf && !doc._ocrTriggered) {
      doc._ocrTriggered = true;
      (async () => {
        try {
          const j = await apiJson(`${API_BASE}/api/document/${docId}/extract-pdf-text`, { method: 'POST' });
          if (j && j.extracted) {
            const full = await apiJson(`${API_BASE}/api/document/${docId}`).catch(() => null);
            if (full) {
              const cached = docs.get(docId);
              if (cached && full && full.current_content) {
                const before = cached.content;
                cached.content = full.current_content;
                _noteServerContent(docId, full.current_content, full.revision);
                const ta = docEditor();
                if (activeDocId === docId && ta && ta.value === before) {
                  ta.value = full.current_content;
                  syncHighlighting();
                  _refreshMarkdownPreviewIfVisible(docId, full.current_content);
                }
              }
            }
          }
        } catch (_) {}
      })();
    }
    const mdToolbar = document.getElementById('doc-md-toolbar');
    if (mdToolbar) {
      mdToolbar.style.display = '';
      if (mdToolbar._syncOverflow) requestAnimationFrame(mdToolbar._syncOverflow);
    }
    document.querySelectorAll('.md-toolbar-pdf-only').forEach(el => {
      el.style.display = isPdf ? '' : 'none';
    });
    const _fsBtn = document.getElementById('doc-fontsize-btn');
    if (_fsBtn) _fsBtn.style.display = (isPdf || _isRichTextLang(doc.language)) ? 'none' : '';
    const isCsv = doc.language === 'csv';
    const csvPreview = document.getElementById('doc-csv-preview');
    if (!isCsv) {
      if (csvPreview) csvPreview.style.display = 'none';
    } else {
      requestAnimationFrame(() => toggleCsvPreview());
    }

    exitHtmlPreview();
    const docxPreview = document.getElementById('doc-docx-preview');
    if (docxPreview) { docxPreview.style.display = 'none'; docxPreview.replaceChildren(); }

    const isEmail = doc.language === 'email';
    const isRichText = _isRichTextLang(doc.language);
    if (isEmail) {
      _setMarkdownPreviewActive(false, { remember: false });
      const forceHeaderFields = !!doc._skipLocalDraftOnce;
      const applyLocalDraft = forceHeaderFields ? false : true;
      doc._skipLocalDraftOnce = false;
      _showEmailFields(doc, { applyLocalDraft, forceHeaderFields });
    } else {
      _hideEmailFields();
      if (isRichText) {
        _setMarkdownPreviewActive(false, { remember: false });
        _showRichTextEditor(doc);
      } else {
        const wantsMarkdownPreview = !isPdf && (doc.language || 'markdown') === 'markdown' && mdPreviewWanted();
        _setMarkdownPreviewActive(wantsMarkdownPreview, { remember: false });
        if (_isDocxLang(doc.language)) {
          requestAnimationFrame(() => _setDocxPreviewActive(doc._docxPreviewActive !== false, { remember: false }));
        }
      }
    }

    _syncRichEmptyImport();

    const vp = document.getElementById('doc-version-panel');
    if (vp) vp.classList.add('hidden');

    renderTabs();
    _syncHeaderActions();
    _scheduleDocumentStats();

    _restoreSuggestionsFromStorage(docId);

  }

  // Close tab keeping chat association (transcript links persist). Discard only an empty untitled draft this tab
  // created (_blankDraft), never saved.
  export function _isDiscardableBlankDraft(doc) {
    if (!doc || !doc._blankDraft) return false;
    if (doc.language === 'email') return false;
    if ((doc.version || 1) > 1) return false;
    const title = (doc.title || '').trim().toLowerCase();
    if (title && title !== 'untitled') return false;
    return !(doc.content || '').trim();
  }

  export function _dropDraftDoc(id, failText) {
    apiJson(`${API_BASE}/api/document/${id}`, { method: 'DELETE' }).catch((err) => {
      if (err?.status === 404) return;
      console.warn('[documents] draft not removed', id, err);
      uiModule?.showError?.(failText);
    });
  }

  export function _saveClosing(opts = {}) {
    const id = _visibleDocumentId();
    const doc = id && docs.get(id);
    if (!doc) return;
    saveDocument({ silent: true, notify: false, ...opts }).then((ok) => {
      if (ok || !doc._saveFailed) return;
      if (!docs.has(id)) docs.set(id, doc);
      doc._saveState = 'error';
      uiModule?.showError?.(`Couldn't save "${doc.title || 'Untitled'}". It is open again with your changes.`);
      loadDocument(id);
    });
  }

  export function _detachDocFromSession(docId, { toast = false, paneFresh = true } = {}) {
    const doc = docs.get(docId);
    if (!doc) {
      // Unknown doc (race): never DELETE.
      _forgetActiveDoc(_lastSessionId, docId);
      _syncDocIndicator();
      return;
    }
    if (_isDiscardableBlankDraft(doc)) {
      fetch(`${API_BASE}/api/document/${docId}?if_blank=1`, { method: 'DELETE' }).catch(() => {});
    } else {
      const saving = docs.get(_visibleDocumentId());
      const staleEmpty = !!saving && !(saving.content || '').trim() && !!saving._serverHasContent;
      clearTimeout(_autoSaveDebounce);
      _setAutoSaveDebounce(null);
      if (!staleEmpty) _saveClosing({ skipPaneRead: !paneFresh });
      if (toast && uiModule) uiModule.showToast('Document closed');
    }
    _forgetActiveDoc(doc?.sessionId || _lastSessionId, docId);
    docs.delete(docId);
    _syncDocIndicator();
  }

  export async function closeTab(docId) {
    const mountedPane = document.getElementById('doc-editor-pane');
    const paneFresh = mountedPane?.dataset.activeDocumentId === activeDocId;
    if (paneFresh) saveCurrentToMap();
    const closing = docs.get(docId);
    if (closing && docId === _visibleDocumentId() && !_isDiscardableBlankDraft(closing)
        && (closing._saveState === 'dirty' || closing._saveState === 'error')) {
      clearTimeout(_autoSaveDebounce);
      _setAutoSaveDebounce(null);
      const ok = await saveDocument({ silent: true, skipPaneRead: !paneFresh });
      if (!ok && docs.get(docId)?._saveState === 'error') {
        uiModule?.showToast?.(errorText(null, 'Document not saved; it stays open'), { kind: 'error' });
        return;
      }
    }
    _detachDocFromSession(docId, { paneFresh });
    const curSession = sessionModule?.getCurrentSessionId() || '';
    let nextId = null;
    for (const [id, d] of docs) {
      if (!d.sessionId || !curSession || d.sessionId === curSession) {
        nextId = id;
        break;
      }
    }
    if (!nextId) {
      setActiveDocId(null);
      closePanel();
      return;
    }
    if (activeDocId === docId) {
      switchToDoc(nextId);
    } else {
      renderTabs();
    }
  }

  let _autoCreating = false;

  export async function _autoCreateFromInput(content) {
    if (_autoCreating) return;
    _autoCreating = true;
    try {
      let sessionId = _lastSessionId
        || (sessionModule && sessionModule.getCurrentSessionId());
      if (!sessionId) {
        sessionId = await _autoCreateSession();
      }
      const doc = await apiJson(`${API_BASE}/api/document`, { body: { session_id: sessionId, title: '', content, language: 'richtext' }, fallback: 'Document create failed' });
      if (!doc || !doc.id) throw new Error('Document create failed: missing id');
      addDocToTabs(doc, sessionId);
      const d = docs.get(doc.id);
      if (d) d.content = content;
      switchToDoc(doc.id);
      setTimeout(attemptAutoDetect, 100);
      setTimeout(() => autoTitleFromContent(content), 300);
      clearTimeout(_autoSaveDebounce);
      _setAutoSaveDebounce(setTimeout(() => { saveDocument({ silent: true }); }, 2000));
    } catch (e) {
      console.error('Failed to auto-create document from input:', e);
    } finally {
      _autoCreating = false;
    }
  }

  /** Save editor state to docs map. */
  export function saveCurrentToMap() {
    if (!activeDocId || !docs.has(activeDocId)) return;
    // Never capture a version preview.
    if (_versionRichStash !== null) _endRichVersionPreview();
    const doc = docs.get(activeDocId);
    const textarea = docEditor();
    const titleInput = document.getElementById('doc-title-input');
    const langSelect = document.getElementById('doc-language-select');
    if (titleInput) doc.title = titleInput.value;
    if (langSelect) doc.language = langSelect.value;
    if (_isRichTextLang(doc.language)) {
      const rich = document.getElementById('doc-email-richbody');
      if (rich && rich.style.display !== 'none') {
        doc.content = _sanitizedRichTextHtml(rich);
        if (textarea) textarea.value = doc.content;
      }
    } else if (doc.language === 'email' && textarea) {
      const to = document.getElementById('doc-email-to')?.value || '';
      const cc = document.getElementById('doc-email-cc')?.value || '';
      const bcc = document.getElementById('doc-email-bcc')?.value || '';
      const subject = document.getElementById('doc-email-subject')?.value || '';
      const inReplyTo = document.getElementById('doc-email-in-reply-to')?.value || '';
      const references = document.getElementById('doc-email-references')?.value || '';
      const sourceUid = document.getElementById('doc-email-source-uid')?.value || '';
      const sourceFolder = document.getElementById('doc-email-source-folder')?.value || '';
      const _rich = document.getElementById('doc-email-richbody');
      const _emailBody = (_rich && _rich.style.display !== 'none') ? _rich.innerHTML
        : (_diffModeActive ? _diffReviewText() : textarea.value);
      doc.content = _buildEmailContent(to, subject, inReplyTo, references, _emailBody, sourceUid, sourceFolder, cc, bcc);
      _persistEmailLocalDraftSoon();
    } else if (textarea) {
      // Empty textarea for PDF/form doc isn't source; don't overwrite. Diff review textarea is interleaved; use
      // review text.
      if (_diffModeActive) doc.content = keepLineEnds(doc.content, _diffReviewText());
      else if (!(textarea.value === '' && _isFormBackedDoc(doc.content))) {
        doc.content = keepLineEnds(doc.content, textarea.value);
      }
    }
  }

  // ── Panel open/close ────────────────────────────────────────────

  export function _visibleDocumentId() {
    const pane = document.getElementById('doc-editor-pane');
    const style = pane ? window.getComputedStyle(pane) : null;
    const visiblyOpen = !!(
      activeDocId
      && pane?.isConnected
      && style?.display !== 'none'
      && style?.visibility !== 'hidden'
      && style?.opacity !== '0'
    );
    const id = visiblyOpen ? activeDocId : null;
    return id && docs.has(id) ? id : null;
  }
