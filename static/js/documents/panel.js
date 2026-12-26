/** Document editor: opening and closing the document pane; `openPanel` runs the build / wiring phases in order. */

import { openLibrary } from './library.js?v=20261027b9';
import documentComments from './comments.js?v=20261111k1';
import { makeWindowDraggable } from '../ui/window/drag.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { clamp } from '../ui/widgets/placement.js';
import { _libraryHostEl, _paneHost, closeLibraryHost, copyDocument } from './chrome.js';
import { _sendSignedReply } from './emailSend.js';
import { _importFromDevice, showExportMenu } from './exportImport.js';
import { toggleFullscreen } from './previews.js';
import { _hideRichSelectionToolbar, _hideRichSlashMenu } from './richTools.js';
import { _closeVersionPanel, _stopRevisionPoll, saveDocument, toggleVersionHistory } from './save.js';
import { syncHighlighting, updateLineNumbers } from './sourceView.js';
import { _autoSaveDebounce, _lastSessionId, _setAutoSaveDebounce, activeDocId, docs, isOpen, setActiveDocId, setIsOpen } from './state.js';
import { _closeDocumentOutline } from './status.js';
import { _ensureAgentMode, _markDocVisibleState, _saveClosing, _syncDocIndicator, _wireSwipeDismiss, closeTab, renderTabs, saveCurrentToMap, showEmptyState } from './tabs.js';
import { initMdToolbar } from './toolbar.js';
import { _buildPane } from './panelShell.js';
import { _wireLanguageSelect } from './panelLang.js';
import { _wireEmailCompose, _wireEmailSendIntents } from './panelEmail.js';
import { _wireEditorArea, _wireEmojiSlot, _wireFontSize, _wireGlobalDocKeys, _wireHistoryButtons, _wirePdfButtons, _wireViewToggles } from './panelEditor.js';

  let _hasMountedPanel = false;

  export function openPanel(options = {}) {
    if (isOpen) return;
    const inLibrary = _paneHost === 'library' && !!_libraryHostEl;
    document.getElementById('doc-editor-pane')?.remove();
    document.getElementById('doc-divider')?.remove();
    const container = document.getElementById('chat-container');
    if (!container && !inLibrary) return;

    setIsOpen(true);
    if (!inLibrary) _enterChatDocView();

    const divider = _buildDivider();
    const pane = _buildPane(options);

    const desktopEntrance = window.innerWidth > 768;

    const isRight = _mountPane(pane, divider, container, inLibrary);
    _animatePaneEntrance(pane, divider, inLibrary, desktopEntrance);
    _makePaneWindow(pane, inLibrary);

    initDividerDrag(divider, pane, isRight);
    _wireDividerChevron(divider, pane);
    _wirePaneFooter();
    _wireLanguageSelect();
    _wireEmojiSlot();
    const handleCaretIntent = _wireEmailSendIntents();
    _wireGlobalDocKeys();
    _wireEmailCompose(handleCaretIntent);
    _wireViewToggles();
    _wireFontSize();
    _wireHistoryButtons();
    _wirePdfButtons();

    initMdToolbar();

    _wireEditorArea(pane);

    renderTabs();

    if (docs.size === 0 || !activeDocId) {
      showEmptyState();
    }
  }

  function _enterChatDocView() {
    document.body.classList.remove('email-front');
    _ensureAgentMode();
    _markDocVisibleState(_lastSessionId, 'open');

    document.body.classList.add('doc-view');

    const toggleBtn = document.getElementById('overflow-doc-btn');
    if (toggleBtn) toggleBtn.classList.add('active');
    _syncDocIndicator();
  }

  function _buildDivider() {
    const divider = document.createElement('div');
    divider.className = 'doc-divider';
    divider.id = 'doc-divider';
    divider.innerHTML = '<button type="button" class="doc-divider-collapse" title="Collapse panel" data-mode="collapse"><span>›</span></button>' +
      '<button type="button" class="doc-divider-hide" title="Hide panel" aria-label="Hide panel">' + svgIcon('x', { size: 11 }) + '</button>';
    const _divHide = divider.querySelector('.doc-divider-hide');
    if (_divHide) {
      _divHide.addEventListener('mousedown', (e) => e.stopPropagation());
      _divHide.addEventListener('click', (e) => { e.stopPropagation(); closePanel('down'); });
    }
    return divider;
  }

  /** Inserts pane (and divider) into the Library host or right of the chat; returns false (pane never sits left). */
  function _mountPane(pane, divider, container, inLibrary) {
    if (inLibrary) {
      pane.classList.add('doc-host-library');
      _libraryHostEl.appendChild(pane);
    } else {
      pane.classList.remove('doc-left');
      container.after(divider);
      divider.after(pane);
    }
    return false;
  }

  function _animatePaneEntrance(pane, divider, inLibrary, desktopEntrance) {
    const isStartupMount = !!document.getElementById('app-loader');
    if (desktopEntrance && !inLibrary && (_hasMountedPanel || isStartupMount)) {
      const isFirstMount = !_hasMountedPanel;
      _hasMountedPanel = true;
      pane.style.clipPath = 'inset(0 0 0 100%)';
      pane.style.opacity = '0';
      pane.style.borderColor = 'transparent';
      pane.style.boxShadow = 'none';
      divider.style.opacity = '0';
      const reveal = () => {
        if (!pane.isConnected || !isOpen) return;
        pane.style.transition = 'clip-path 0.35s cubic-bezier(0.22,1,0.36,1), opacity 0.28s ease-out';
        pane.style.clipPath = 'inset(0 0 0 0)';
        pane.style.opacity = '1';
        pane.style.borderColor = '';
        pane.style.boxShadow = '';
        divider.style.transition = 'opacity 0.2s ease-out';
        divider.style.opacity = '1';
        setTimeout(() => {
          pane.style.transition = '';
          pane.style.clipPath = '';
          pane.style.opacity = '';
          pane.style.borderColor = '';
          pane.style.boxShadow = '';
          divider.style.transition = '';
          divider.style.opacity = '';
        }, 380);
      };
      requestAnimationFrame(() => {
        const scheduleReveal = () => setTimeout(reveal, 650);
        if (isFirstMount) requestAnimationFrame(scheduleReveal);
        else scheduleReveal();
      });
    } else if (desktopEntrance) {
      _hasMountedPanel = true;
    }
  }

  function _makePaneWindow(pane, inLibrary) {
    if (!inLibrary && window.innerWidth > 768) {
      const tabBar = pane.querySelector('#doc-tab-bar');
      if (tabBar) {
        makeWindowDraggable(pane, {
          content: pane,
          header: tabBar,
          skipSelector: 'button, input, select, textarea, a, [draggable="true"], .doc-tab, .doc-window-tools',
          resizeStorageKey: null,
          minWidth: 320,
          minHeight: 240,
        });
      }
      try { window.odyTileManager?.restorePlacement?.(pane); } catch (_) {}
    }
  }

  function _wireDividerChevron(divider, pane) {
    const _divCollapse = divider.querySelector('.doc-divider-collapse');
    if (!_divCollapse) return;
    const _showDividerHandle = _wireDividerHandleIdle(divider);
    const chevron = { dragging: false };
    _wireChevronClick(_divCollapse, chevron, _showDividerHandle);
    const stopModeTracking = _wireChevronMode(divider, pane, _divCollapse);
    _wireChevronDrag(divider, _divCollapse, chevron);

    const _obs = new MutationObserver(() => {
      if (!document.body.contains(divider)) {
        stopModeTracking();
        _obs.disconnect();
      }
    });
    _obs.observe(document.body, { childList: true, subtree: true });
  }

  /** Handle fades after 2 s idle; returns the "show now" callback. */
  function _wireDividerHandleIdle(divider) {
    let _handleIdleTimer = null;
    const _scheduleHandleIdle = () => {
      if (_handleIdleTimer) clearTimeout(_handleIdleTimer);
      _handleIdleTimer = setTimeout(() => {
        if (!divider.matches(':hover') && !divider.contains(document.activeElement)) {
          divider.classList.add('doc-divider-handle-idle');
        }
      }, 2000);
    };
    const _showDividerHandle = () => {
      divider.classList.remove('doc-divider-handle-idle');
      _scheduleHandleIdle();
    };
    divider.addEventListener('pointerenter', _showDividerHandle);
    divider.addEventListener('pointermove', _showDividerHandle);
    divider.addEventListener('pointerleave', _scheduleHandleIdle);
    divider.addEventListener('focusin', _showDividerHandle);
    divider.addEventListener('focusout', _scheduleHandleIdle);
    _scheduleHandleIdle();
    return _showDividerHandle;
  }

  function _wireChevronClick(_divCollapse, chevron, _showDividerHandle) {
    _divCollapse.addEventListener('mousedown', (e) => e.stopPropagation());
    _divCollapse.addEventListener('click', (e) => {
      e.stopPropagation();
      _showDividerHandle();
      if (chevron.dragging) { chevron.dragging = false; return; }
      const mode = _divCollapse.dataset.mode;
      if (mode === 'fullscreen' || mode === 'unfullscreen') toggleFullscreen();
      else closePanel('down');
    });
  }

  /** Chevron mode follows the pointer side; returns the teardown. */
  function _wireChevronMode(divider, pane, _divCollapse) {
    const HYSTERESIS = 24;
    const _applyMode = (ev) => {
      const isFull = pane.classList.contains('doc-fullscreen');
      if (isFull) {
        if (_divCollapse.dataset.mode !== 'unfullscreen') {
          _divCollapse.dataset.mode = 'unfullscreen';
          _divCollapse.title = 'Exit fullscreen';
        }
        return;
      }
      if (!ev) return;
      const rect = divider.getBoundingClientRect();
      const midX = (rect.left + rect.right) / 2;
      const cur = _divCollapse.dataset.mode;
      if (ev.clientX > midX + HYSTERESIS && cur !== 'collapse') {
        _divCollapse.dataset.mode = 'collapse';
        _divCollapse.title = 'Collapse panel';
      } else if (ev.clientX < midX - HYSTERESIS && cur !== 'fullscreen') {
        _divCollapse.dataset.mode = 'fullscreen';
        _divCollapse.title = 'Fullscreen';
      }
    };
    const _onMove = (ev) => _applyMode(ev);
    document.addEventListener('pointermove', _onMove, { passive: true });
    const _classObs = new MutationObserver(() => _applyMode());
    _classObs.observe(pane, { attributes: true, attributeFilter: ['class'] });
    return () => {
      document.removeEventListener('pointermove', _onMove);
      _classObs.disconnect();
    };
  }

  function _wireChevronDrag(divider, _divCollapse, chevron) {
    const DRAG_THRESHOLD = 4;
    let _startY = 0, _moved = false, _pid = null;
    _divCollapse.addEventListener('pointerdown', (ev) => {
      if (ev.button !== 0 && ev.pointerType === 'mouse') return;
      _startY = ev.clientY;
      _moved = false;
      _pid = ev.pointerId;
      _divCollapse.setPointerCapture?.(_pid);
      ev.preventDefault();
    });
    _divCollapse.addEventListener('pointermove', (ev) => {
      if (_pid === null) return;
      const dy = ev.clientY - _startY;
      if (!_moved && Math.abs(dy) < DRAG_THRESHOLD) return;
      _moved = true;
      chevron.dragging = true;
      const rect = divider.getBoundingClientRect();
      if (!rect.height) return;
      const pct = clamp(((ev.clientY - rect.top) / rect.height) * 100, 6, 94);
      _divCollapse.style.top = pct + '%';
    });
    const _endDrag = () => {
      if (_pid !== null) {
        try { _divCollapse.releasePointerCapture?.(_pid); } catch {}
        _pid = null;
      }
    };
    _divCollapse.addEventListener('pointerup', _endDrag);
    _divCollapse.addEventListener('pointercancel', _endDrag);
  }

  function _wirePaneFooter() {
    _wireSwipeDismiss(document.getElementById('doc-mobile-grabber'));
    document.getElementById('doc-mobile-grabber')?.addEventListener('click', () => closePanel('down'));

    document.getElementById('doc-footer-close-btn')?.addEventListener('click', () => { if (activeDocId) closeTab(activeDocId); });
    document.getElementById('doc-import-btn')?.addEventListener('click', () => openLibrary({ tab: 'documents' }));
    document.getElementById('doc-rich-empty-import')?.querySelector('button')?.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      _importFromDevice();
    });
    document.getElementById('doc-footer-copy-btn')?.addEventListener('click', (e) => {
      if (e.currentTarget.dataset.mode === 'reply') { if (activeDocId) _sendSignedReply(activeDocId); }
      else saveDocument({ silent: false, forceVersion: true });
    });
    document.getElementById('doc-footer-export-btn')?.addEventListener('click', (e) => showExportMenu(e, e.currentTarget.getBoundingClientRect()));
    document.getElementById('doc-footer-comments-btn')?.addEventListener('mousedown', (e) => e.preventDefault());
    document.getElementById('doc-footer-comments-btn')?.addEventListener('click', () => documentComments.toggle());
    document.getElementById('doc-mobile-close')?.addEventListener('click', () => { if (activeDocId) closeTab(activeDocId); });
    document.getElementById('doc-mobile-copy')?.addEventListener('click', () => copyDocument());
    document.getElementById('doc-version-badge').addEventListener('click', toggleVersionHistory);
    document.getElementById('doc-version-close').addEventListener('click', _closeVersionPanel);
  }


  function initDividerDrag(divider, pane, isRight) {
    let dragging = false;
    divider.addEventListener('mousedown', (e) => {
      dragging = true;
      document.body.style.cursor = 'col-resize';
      document.body.style.userSelect = 'none';
      e.preventDefault();
    });
    document.addEventListener('mousemove', (e) => {
      if (!dragging) return;
      const width = isRight
        ? e.clientX
        : window.innerWidth - e.clientX;
      pane.style.width = clamp(width, 250, window.innerWidth * 0.7) + 'px';
      pane.style.flex = 'none';
    });
    document.addEventListener('mouseup', () => {
      if (dragging) {
        dragging = false;
        document.body.style.cursor = '';
        document.body.style.userSelect = '';
        syncHighlighting();
        const ta = document.getElementById('doc-editor-textarea');
        if (ta) updateLineNumbers(ta.value);
      }
    });
  }

  /** Close the chat's document panel; the chat header Documents button reopens it.
   * `direction` 'down' only picks the slide-down animation. `keepState` leaves the
   * chat's remembered open state alone (chat switch). */
  export function closePanel(direction, { keepState = false } = {}) {
    if (_paneHost === 'library') { closeLibraryHost(); return; }
    if (!isOpen) return;
    setIsOpen(false);
    _stopRevisionPoll();
    try { documentComments.close(); } catch (_) {}
    _closeDocumentOutline();
    _hideRichSelectionToolbar();
    _hideRichSlashMenu();
    try {
      CSS.highlights?.delete('doc-find-results');
      CSS.highlights?.delete('doc-find-current');
      CSS.highlights?.delete('doc-ai-selections');
    } catch (_) {}
    if (direction !== 'down' && (('ontouchstart' in window) || (navigator.maxTouchPoints || 0) > 0)) {
      const _dropKb = () => {
        const ae = document.activeElement;
        if (ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA')) { try { ae.blur(); } catch (_) {} }
      };
      _dropKb();
      requestAnimationFrame(_dropKb);
      setTimeout(_dropKb, 80);
    }
    saveCurrentToMap();
    const closing = activeDocId && docs.get(activeDocId);
    if (closing && (_autoSaveDebounce || closing._saveState === 'dirty' || closing._saveState === 'error')) {
      clearTimeout(_autoSaveDebounce);
      _setAutoSaveDebounce(null);
      _saveClosing({ skipPaneRead: true });
    }
    if (!keepState) _markDocVisibleState(_lastSessionId, 'closed');

    const pane = document.getElementById('doc-editor-pane');
    const divider = document.getElementById('doc-divider');

    const _finishClose = () => {
      // Reopened during slide-out: don't strip new pane.
      if (isOpen) { if (pane) pane.remove(); if (divider) divider.remove(); return; }
      document.body.classList.remove('doc-view');
      const container = document.getElementById('chat-container');
      if (container) container.style.display = '';
      if (pane) pane.remove();
      if (divider) divider.remove();
      setActiveDocId(null);
      const btn = document.getElementById('overflow-doc-btn');
      if (btn) btn.classList.remove('active');
      _syncDocIndicator();
    };

    if (pane) {
      let transform;
      if (direction === 'down') {
        transform = window.innerWidth <= 768 ? 'translateY(100%)' : 'translateY(30px)';
      } else {
        const fromLeft = pane.classList.contains('doc-left');
        transform = fromLeft ? 'translateX(-40px)' : 'translateX(40px)';
      }
      pane.style.transition = 'transform 0.15s ease-in, opacity 0.1s ease-in';
      pane.style.transform = transform;
      pane.style.opacity = '0';
      if (divider) { divider.style.transition = 'opacity 0.1s ease-in'; divider.style.opacity = '0'; }
      pane.addEventListener('transitionend', _finishClose, { once: true });
      setTimeout(_finishClose, 200);
    } else {
      _finishClose();
    }
  }

