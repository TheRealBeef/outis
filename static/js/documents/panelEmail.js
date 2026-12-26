/** Document editor: email compose controls of the pane (send / caret intents, menu, fields, attach, Cc / Bcc). */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { emailAiReady, noEmailModelToastOpts } from '../mail/shared.js';
import { toggledEscapeLayer } from '../ui/window/escMenuStack.js';
import { _captureEmailBodyFocusState, _maybeAutoCollapseEmailHeader, _persistEmailLocalDraftSoon, _restoreEmailBodyFocusState, _setEmailHeaderCollapsed, _syncEmailHeaderSummary } from './emailBody.js';
import { _handleAttachUpload, _wireRecipientAutocomplete } from './emailCompose.js';
import { _discardEmail, _markUnreadAndClose, _saveDraft, _scheduleSend, _sendEmail, _showDocAiReplyChoice } from './emailSend.js';
import { _activeDocLanguage, _handleMarkdownImageUpload, _showComposeAttachMenu, _showRichImageSourceMenu } from './richImages.js';
import { saveDocument } from './save.js';
import { _autoSaveDebounce, _isRichTextLang, _setAutoSaveDebounce } from './state.js';
import { saveCurrentToMap } from './tabs.js';

  /** Send / caret intents; delegated capture listeners bind once per page (first open's handlers). Returns the caret handler. */
  export function _wireEmailSendIntents() {
    const handleSendIntent = _createSendIntent();
    window.outisEmailSendIntent = handleSendIntent;
    if (!window._emailSendDelegatedBoundV3) {
      window._emailSendDelegatedBoundV3 = true;
      ['pointerdown', 'mousedown', 'pointerup', 'click'].forEach((type) => {
        window.addEventListener(type, handleSendIntent, true);
        document.addEventListener(type, handleSendIntent, true);
      });
    }

    const handleCaretIntent = _createCaretIntent();
    window.outisEmailCaretIntent = handleCaretIntent;
    if (!window._emailCaretDelegatedBoundV1) {
      window._emailCaretDelegatedBoundV1 = true;
      ['pointerdown', 'mousedown', 'click'].forEach((type) => {
        window.addEventListener(type, handleCaretIntent, true);
        document.addEventListener(type, handleCaretIntent, true);
      });
    }
    return handleCaretIntent;
  }

  function _createSendIntent() {
    const handleSendIntent = (e) => {
      if (e && e.__outisEmailSendHandled) return;
      const rawTarget = e && e.target;
      const target = rawTarget && rawTarget.nodeType === Node.TEXT_NODE ? rawTarget.parentElement : rawTarget;
      const targetBtn = target && target.closest ? target.closest('#doc-email-send-btn') : null;
      const btn = targetBtn || null;
      if (!btn || btn.disabled) return;
      if (e) {
        e.preventDefault();
        e.stopPropagation();
        e.__outisEmailSendHandled = true;
      }
      const _m = document.getElementById('doc-email-more-menu');
      if (_m) _m.style.display = 'none';
      document.getElementById('doc-email-send-caret')?.setAttribute('aria-expanded', 'false');
      _sendEmail();
    };
    return handleSendIntent;
  }

  // Per open: own double-toggle guard and Escape layer.
  function _createCaretIntent() {
    let lastCaretToggleAt = 0;
    const toggleSendMenu = (caret) => {
      const menu = document.getElementById('doc-email-more-menu');
      if (!menu) return;
      const opening = menu.style.display === 'none';
      menu.style.display = opening ? '' : 'none';
      if (caret) caret.setAttribute('aria-expanded', String(opening));
      if (opening) armSendMenuEsc();
    };
    const armSendMenuEsc = toggledEscapeLayer(() => {
      const menu = document.getElementById('doc-email-more-menu');
      if (menu) menu.style.display = 'none';
      document.getElementById('doc-email-send-caret')?.setAttribute('aria-expanded', 'false');
    }, () => { const menu = document.getElementById('doc-email-more-menu'); return !!menu && menu.style.display !== 'none'; });
    const handleCaretIntent = (e) => {
      if (e && e.__outisEmailCaretHandled) return;
      const now = Date.now();
      if (e && e.type === 'click' && now - lastCaretToggleAt < 350) {
        e.preventDefault();
        e.stopPropagation();
        e.__outisEmailCaretHandled = true;
        return;
      }
      const rawTarget = e && e.target;
      const target = rawTarget && rawTarget.nodeType === Node.TEXT_NODE ? rawTarget.parentElement : rawTarget;
      const targetCaret = target && target.closest ? target.closest('#doc-email-send-caret') : null;
      const caret = targetCaret || null;
      if (!caret) return;
      if (e) {
        e.preventDefault();
        e.stopPropagation();
        e.__outisEmailCaretHandled = true;
      }
      lastCaretToggleAt = now;
      toggleSendMenu(caret);
    };
    return handleCaretIntent;
  }

  export function _wireEmailCompose(handleCaretIntent) {
    _wireEmailMenuItems();
    _wireEmailHeaderFields();

    document.getElementById('doc-email-send-caret')?.addEventListener('click', handleCaretIntent);
    document.addEventListener('click', (e) => {
      const menu = document.getElementById('doc-email-more-menu');
      if (menu && !e.target.closest('#doc-email-send-caret, #doc-email-more-menu')) {
        menu.style.display = 'none';
        document.getElementById('doc-email-send-caret')?.setAttribute('aria-expanded', 'false');
      }
    });

    _wireAttachButtons();
    _wireCcRows();

    _wireRecipientAutocomplete('doc-email-to',  'doc-email-to-suggestions');
    _wireRecipientAutocomplete('doc-email-cc',  'doc-email-cc-suggestions');
    _wireRecipientAutocomplete('doc-email-bcc', 'doc-email-bcc-suggestions');
  }

  function _wireEmailMenuItems() {
    document.getElementById('doc-email-draft-btn')?.addEventListener('click', () => {
      document.getElementById('doc-email-more-menu').style.display = 'none';
      _saveDraft();
    });
    document.getElementById('doc-email-discard-btn')?.addEventListener('click', _discardEmail);
    document.getElementById('doc-email-unread-btn')?.addEventListener('click', () => {
      document.getElementById('doc-email-more-menu').style.display = 'none';
      _markUnreadAndClose();
    });
    document.getElementById('doc-email-schedule-btn')?.addEventListener('click', (e) => {
      const anchor = document.getElementById('doc-email-send-caret') || e.currentTarget;
      document.getElementById('doc-email-more-menu').style.display = 'none';
      _scheduleSend(anchor);
    });
    document.getElementById('doc-email-ai-reply-btn')?.addEventListener('click', async (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      const btn = ev.currentTarget;
      const ai = await emailAiReady();
      if (!ai.ready) {
        if (uiModule) uiModule.showToast(ai.error || 'No model is set for email AI.', noEmailModelToastOpts());
        return;
      }
      _showDocAiReplyChoice(btn);
    });
  }

  function _wireEmailHeaderFields() {
    const collapseBtn = document.getElementById('doc-email-collapse-btn');
    if (collapseBtn && !collapseBtn._emailCollapseWired) {
      collapseBtn._emailCollapseWired = true;
      collapseBtn.addEventListener('pointerdown', (e) => {
        e.preventDefault();
        e.stopPropagation();
        const focusState = _captureEmailBodyFocusState();
        const header = document.getElementById('doc-email-header');
        const nextCollapsed = !header?.classList.contains('doc-email-header-collapsed');
        _setEmailHeaderCollapsed(nextCollapsed);
        if (!nextCollapsed) _restoreEmailBodyFocusState(focusState);
      });
      collapseBtn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
      });
    }
    ['doc-email-to', 'doc-email-cc', 'doc-email-bcc', 'doc-email-subject'].forEach(id => {
      document.getElementById(id)?.addEventListener('input', () => {
        _syncEmailHeaderSummary();
        saveCurrentToMap();
        _persistEmailLocalDraftSoon();
        clearTimeout(_autoSaveDebounce);
        _setAutoSaveDebounce(setTimeout(() => { saveDocument({ silent: true }); }, 800));
      });
      document.getElementById(id)?.addEventListener('focus', () => _setEmailHeaderCollapsed(false, { manual: false }));
    });
    document.getElementById('doc-email-richbody')?.addEventListener('focus', _maybeAutoCollapseEmailHeader);
    if (window.visualViewport && !window._docEmailViewportCollapseBound) {
      window._docEmailViewportCollapseBound = true;
      window.visualViewport.addEventListener('resize', _maybeAutoCollapseEmailHeader);
    }
  }

  function _wireAttachButtons() {
    document.getElementById('doc-email-attach-btn')?.addEventListener('click', (e) => {
      _showComposeAttachMenu(e.currentTarget);
    });
    document.getElementById('md-toolbar-attach-btn')?.addEventListener('click', (e) => {
      if (_activeDocLanguage() === 'email') {
        _showComposeAttachMenu(e.currentTarget);
      } else if (_isRichTextLang(_activeDocLanguage())) {
        _showRichImageSourceMenu(e.currentTarget);
      } else {
        document.getElementById('doc-md-image-input')?.click();
      }
    });
    document.getElementById('md-toolbar-inline-image-btn')?.addEventListener('click', (e) => {
      if (_activeDocLanguage() === 'email' || _isRichTextLang(_activeDocLanguage())) {
        _showRichImageSourceMenu(e.currentTarget);
      }
    });
    document.getElementById('doc-email-file-input')?.addEventListener('change', _handleAttachUpload);
    document.getElementById('doc-md-image-input')?.addEventListener('change', _handleMarkdownImageUpload);
  }

  function _wireCcRows() {
    document.getElementById('doc-email-show-cc')?.addEventListener('click', () => {
      _setEmailHeaderCollapsed(false, { manual: false });
      const ccRow = document.getElementById('doc-email-cc-row');
      const bccRow = document.getElementById('doc-email-bcc-row');
      if (ccRow) ccRow.style.display = '';
      if (bccRow) bccRow.style.display = '';
      document.getElementById('doc-email-show-cc').style.display = 'none';
      _syncEmailHeaderSummary();
    });

    document.querySelectorAll('[data-cc-close]').forEach(closeBtn => {
      closeBtn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        const ccRow = document.getElementById('doc-email-cc-row');
        const bccRow = document.getElementById('doc-email-bcc-row');
        const ccInput = document.getElementById('doc-email-cc');
        const bccInput = document.getElementById('doc-email-bcc');
        if (ccRow) ccRow.style.display = 'none';
        if (bccRow) bccRow.style.display = 'none';
        if (ccInput) ccInput.value = '';
        if (bccInput) bccInput.value = '';
        const ccToggle = document.getElementById('doc-email-show-cc');
        if (ccToggle) ccToggle.style.display = '';
        _syncEmailHeaderSummary();
        saveCurrentToMap();
        clearTimeout(_autoSaveDebounce);
        _setAutoSaveDebounce(setTimeout(() => { saveDocument({ silent: true }); }, 800));
      });
    });
  }
