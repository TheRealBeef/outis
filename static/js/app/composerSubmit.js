import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import fileHandlerModule from '../chat/fileHandler.js?v=20261027b9';
import chatModule from '../chat/index.js?v=20261027b9';
import chatRenderer from '../chat/renderer.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import voiceRecorderModule from '../speech/voiceRecorder.js';
import workspaceFilesModule from '../workspace/files.js';
import groupModule from '../chat/group.js';
import { dropZone } from '../ui/widgets/dropZone.js';
import { icon } from '../ui/widgets/icons.js';
import { _isForegroundChatBusy, _isMobileChatInput, _shouldQueueFromMobileEnter, _submitChatFormDirect } from './composerQueue.js';
import { el } from './env.js';

export function wireChatSubmit({ _bumpChatPriority }) {
  const chatForm = document.getElementById('chat-form');
  const originalSubmit = chatModule.handleChatSubmit;
  let _submitting = null;
  const SUBMIT_REPEAT_MS = 300;
  const _messageInput = document.getElementById('message') || document.getElementById('message-input');
  if (_messageInput) {
    _messageInput.addEventListener('focus', () => _bumpChatPriority(15000));
    _messageInput.addEventListener('input', () => _bumpChatPriority(15000));
    _messageInput.addEventListener('pointerdown', () => _bumpChatPriority(15000), { passive: true });
  }

  function handleSubmit(e) {
    if (e) e.preventDefault();
    _bumpChatPriority(30000);
    const _composer = document.getElementById('message');
    const _text = _composer ? String(_composer.value || '').trim() : '';
    if (_submitting && _submitting.text === _text && Date.now() - _submitting.at < SUBMIT_REPEAT_MS) return;
    const _token = { text: _text, at: Date.now() };
    _submitting = _token;
    const _release = () => { if (_submitting === _token) _submitting = null; };
    try {
      const result = _dispatchSubmit(e);
      if (result && typeof result.then === 'function') result.then(_release, _release);
      else _release();
      return result;
    } catch (err) {
      _release();
      throw err;
    }
  }

  function _dispatchSubmit(e) {
    if (groupModule && groupModule.isActive()) {
      console.log('[group] Submit intercepted');
      const msgInput = document.getElementById('message');
      const msg = msgInput ? msgInput.value.trim() : '';
      if (!msg) { console.log('[group] Empty message, skipping'); return; }
      console.log('[group] Sending:', msg);
      chatRenderer.hideWelcomeScreen();
      chatRenderer.addMessage('user', msg);
      msgInput.value = '';
      groupModule.sendMessage(msg);
      return;
    }

    chatRenderer.hideWelcomeScreen();
    return originalSubmit.call(chatModule, e);
  }

  chatForm.onsubmit = handleSubmit;

  const sendBtn = document.querySelector('.send-btn');
  const messageInput = el('message');
  const modelPickerWrap = document.getElementById('model-picker-wrap');

  // Prompt recall lives in static/js/chat/composerArrowUpRecall.js; don't duplicate.

  const _sendIcon = icon('arrow-up');
  const _micIcon = icon('mic');
  const _stopIcon = icon('square', { fill: true });
  const _newChatIcon = icon('plus');

  window._outisBtnIcons = { send: _sendIcon, mic: _micIcon, stop: _stopIcon, newChat: _newChatIcon };

  function _isSttEnabled() {
    return voiceRecorderModule._sttProvider && voiceRecorderModule._sttProvider !== 'disabled';
  }

  function _hasAttachments() {
    return fileHandlerModule.getPendingCount && fileHandlerModule.getPendingCount() > 0;
  }

  function _updateStreamingSubmitButton() {
    if (!sendBtn || sendBtn.dataset.mode !== 'streaming') return false;
    const hasText = messageInput && messageInput.value.trim().length > 0;
    const nextPhase = hasText ? 'queue' : 'processing';
    if (sendBtn.dataset.phase === nextPhase) return true;
    sendBtn.dataset.phase = nextPhase;
    sendBtn.classList.remove('mic-mode', 'newchat-mode', 'newchat-expanded', 'anim-spin', 'anim-launch', 'anim-land');
    if (hasText) {
      sendBtn.innerHTML = _sendIcon;
      sendBtn.title = 'Queue message';
    } else {
      sendBtn.innerHTML = _stopIcon;
      sendBtn.title = 'Stop generation';
    }
    return true;
  }

  function _updateSendBtnIcon() {
    if (!sendBtn) return;
    if (sendBtn.dataset.mode === 'streaming') {
      _updateStreamingSubmitButton();
      return;
    }
    // Don't override if recording
    if (sendBtn.dataset.mode === 'recording') return;
    const prevMode = sendBtn.dataset.mode || '';
    const hasText = messageInput && messageInput.value.trim().length > 0;
    const hasFiles = _hasAttachments();
    let newMode;
    if (!hasText && !hasFiles && _isSttEnabled()) {
      clearTimeout(sendBtn._collapseTimer);
      sendBtn.innerHTML = _micIcon;
      sendBtn.title = 'Record voice';
      newMode = 'mic';
      sendBtn.classList.add('mic-mode');
      sendBtn.classList.remove('newchat-mode', 'newchat-expanded');
    } else if (!hasText && !hasFiles && !_isSttEnabled()) {
      clearTimeout(sendBtn._collapseTimer);
      // Group chat: always show send button, never newchat mode
      if (groupModule && groupModule.isActive()) {
        sendBtn.innerHTML = _sendIcon;
        sendBtn.title = 'Send to group';
        newMode = 'idle';
        sendBtn.classList.remove('mic-mode', 'newchat-mode', 'newchat-expanded');
      } else {
      const isEmptySession = document.getElementById('chat-container')?.classList.contains('welcome-active');
      if (isEmptySession) {
        sendBtn.innerHTML = _sendIcon;
        sendBtn.title = 'Send message';
        newMode = 'idle';
        sendBtn.classList.add('newchat-mode');
        sendBtn.classList.remove('mic-mode', 'newchat-expanded');
        clearTimeout(sendBtn._expandTimer);
      } else {
        sendBtn.innerHTML = _newChatIcon + '<span class="send-btn-label">+ New</span>';
        sendBtn.title = 'New chat';
        newMode = 'newchat';
        sendBtn.classList.add('newchat-mode');
        sendBtn.classList.remove('mic-mode');
        clearTimeout(sendBtn._expandTimer);
        sendBtn.classList.remove('newchat-expanded');
      }
      }
    } else {
      newMode = 'send';
      clearTimeout(sendBtn._expandTimer);
      const wasExpanded = sendBtn.classList.contains('newchat-expanded');
      const wasNewchat = prevMode === 'newchat' || prevMode === 'mic';
      if (wasExpanded || wasNewchat) {
        if (wasExpanded) sendBtn.classList.remove('newchat-expanded');
        const delay = wasExpanded ? 300 : 0;
        setTimeout(() => {
          if (sendBtn.dataset.mode !== 'send') return;
          sendBtn.innerHTML = _sendIcon;
          sendBtn.title = 'Send message';
          sendBtn.classList.remove('mic-mode', 'newchat-mode', 'anim-spin-swap');
          sendBtn.classList.add('anim-spin');
          sendBtn.addEventListener('animationend', () => sendBtn.classList.remove('anim-spin'), { once: true });
        }, delay);
      } else {
        sendBtn.innerHTML = _sendIcon;
        sendBtn.title = 'Send message';
        sendBtn.classList.remove('mic-mode', 'newchat-mode', 'newchat-expanded', 'anim-spin', 'anim-launch', 'anim-land');
      }
    }
    // Spin icon into newchat or mic; never into send.
    if (newMode !== prevMode && (newMode === 'newchat' || newMode === 'mic')) {
      if (!sendBtn.classList.contains('anim-spin')) {
        sendBtn.classList.remove('anim-launch', 'anim-land');
        sendBtn.classList.add('anim-spin');
        sendBtn.addEventListener('animationend', () => sendBtn.classList.remove('anim-spin'), { once: true });
      }
    }
    sendBtn.dataset.mode = newMode;
  }

  if (sendBtn) {
    sendBtn.addEventListener('click', (e) => {
      e.preventDefault();

      if (voiceRecorderModule.swallowClick && voiceRecorderModule.swallowClick()) return;
      if (sendBtn.dataset.mode === 'recording' || voiceRecorderModule.getIsRecording()) {
        voiceRecorderModule.stopRecording();
        return;
      }

      const hasText = messageInput && messageInput.value.trim().length > 0;
      const hasFiles = _hasAttachments();

      if (sendBtn.dataset.mode === 'streaming') {
        if (hasText) window.__outisQueueStreamingSubmit = Date.now();
        handleSubmit(e);
        return;
      }

	      if (!hasText && !hasFiles && sendBtn.dataset.mode === 'newchat') {
	        const isAlreadyNewChat = document.getElementById('chat-container')?.classList.contains('welcome-active');
	        if (isAlreadyNewChat) {
	          if (messageInput) messageInput.focus();
	          _updateSendBtnIcon();
	          return;
	        }
	        if (sessionModule) {
	          const sessions = sessionModule.getSessions();
	          const currentId = sessionModule.getCurrentSessionId();
	          const current = sessions.find(s => s.id === currentId);
          if (current && current.endpoint_url && current.model) {
            sessionModule.createDirectChat(current.endpoint_url, current.model, current.endpoint_id);
          } else {
            window.newChat?.();
          }
        }
        return;
      }

      if (!hasText && !hasFiles && _isSttEnabled()) {
        sendBtn.innerHTML = _stopIcon;
        sendBtn.title = 'Stop recording';
        sendBtn.dataset.mode = 'recording';
        sendBtn.classList.add('recording');
        voiceRecorderModule.startRecording(
          (audioFile) => fileHandlerModule.addFiles([audioFile]),
          uiModule.showToast,
          uiModule.showError
        );
        return;
      }

      // Otherwise, send message
      handleSubmit(e);
    });
  }

  if (messageInput) {
    messageInput.addEventListener('keydown', (e) => {
      if (e.defaultPrevented) return;
      const isMobile = _isMobileChatInput();

      if (_shouldQueueFromMobileEnter(e, messageInput) || (e.key === 'Enter' && !e.shiftKey && !e.isComposing && !isMobile)) {
        e.preventDefault();
        if (!(messageInput.value || '').trim() && chatModule?.approvePendingPlan?.()) return;
	        try { _updateSendBtnIcon(); } catch {}
	        if (sendBtn && sendBtn.dataset.mode === 'newchat') {
	          const isAlreadyNewChat = document.getElementById('chat-container')?.classList.contains('welcome-active');
	          if (isAlreadyNewChat) {
	            if (messageInput) messageInput.focus();
	            return;
	          }
	          window.newChat?.();
	          return;
	        }
        if (_isForegroundChatBusy() && messageInput.value && messageInput.value.trim()) {
          if (chatModule && chatModule.queueStreamingComposerRequest && chatModule.queueStreamingComposerRequest()) {
            return;
          }
          window.__outisQueueStreamingSubmit = Date.now();
        }
        _submitChatFormDirect(document.getElementById('chat-form'));
      }
    });
  }

  if (messageInput) {
    const _debouncedUpdateIcon = uiModule.debounce(_updateSendBtnIcon, 50);
		    const _MODEL_PICKER_HIDE_CHARS = 23;
		    const _syncModelPickerAutohide = () => {
		      const compactMobile = _isMobileChatInput() && !!(messageInput.value || '').trim();
		      const hidePicker = compactMobile || (messageInput.value || '').replace(/\s/g, '').length >= _MODEL_PICKER_HIDE_CHARS;
		      if (modelPickerWrap) {
		        modelPickerWrap.classList.toggle('model-picker-autohide', hidePicker);
		      }
	    };
    window._syncModelPickerAutohide = _syncModelPickerAutohide;
    _syncModelPickerAutohide();
    messageInput.addEventListener('input', () => {
      _syncModelPickerAutohide();
      if (sendBtn && sendBtn.dataset.mode === 'streaming') {
        _updateSendBtnIcon();
      } else {
        _debouncedUpdateIcon();
      }
    }, { passive: true });
  }

  const _chatScroll = document.getElementById('chat-container');
  if (_chatScroll && sendBtn) {
    _chatScroll.addEventListener('scroll', () => {
      if (sendBtn.classList.contains('newchat-expanded')) {
        sendBtn.classList.remove('newchat-expanded');
      }
    }, { passive: true });
  }

  window._updateSendBtnIcon = _updateSendBtnIcon;

  if (sendBtn && typeof MutationObserver === 'function') {
    const _syncSendLabel = () => {
      const t = sendBtn.getAttribute('title');
      if (t && sendBtn.getAttribute('aria-label') !== t) sendBtn.setAttribute('aria-label', t);
    };
    new MutationObserver(_syncSendLabel).observe(sendBtn, { attributes: true, attributeFilter: ['title'] });
  }

  _updateSendBtnIcon();

  if (messageInput) {
    setTimeout(() => messageInput.focus(), 100);
  }
}

export function wireChatDrop() {
  const chatContainer = el('chat-container');

  const chatInputBar = chatContainer.querySelector('.chat-input-bar');
  function _showDropHighlight() {
    chatContainer.style.backgroundColor = 'rgba(0, 170, 255, 0.1)';
    chatContainer.style.transition = 'background-color 0.2s ease';
    if (chatInputBar) {
      chatInputBar.style.outline = '2px dashed color-mix(in srgb, var(--accent) 50%, transparent)';
      chatInputBar.style.outlineOffset = '-2px';
      chatInputBar.style.background = 'color-mix(in srgb, var(--accent) 8%, var(--bg))';
      chatInputBar.style.transition = 'outline 0.2s ease, background 0.2s ease';
    }
  }
  function _hideDropHighlight() {
    chatContainer.style.backgroundColor = '';
    if (chatInputBar) {
      chatInputBar.style.outline = '';
      chatInputBar.style.outlineOffset = '';
      chatInputBar.style.background = '';
    }
  }

  dropZone(chatContainer, {
    enabled: (e) => !e.target?.closest?.('#doc-editor-pane'),
    stop: true,
    onOver: (on) => (on ? _showDropHighlight() : _hideDropHighlight()),
    onFiles: async (files, { entries }) => {
      await workspaceFilesModule.offerDrop(files, entries, { attach: async (picked, opts = {}) => {
        await fileHandlerModule.addFiles(picked, { outside: !!opts.outside });
        uiModule.showToast(`Added ${picked.length} file${picked.length > 1 ? 's' : ''} to chat`);
      } });
    },
  });

  const attachStrip = el('attach-strip');
  dropZone(attachStrip, {
    stop: true,
    onOver: (on) => {
      attachStrip.style.backgroundColor = on ? 'rgba(0, 170, 255, 0.1)' : '';
      if (on) attachStrip.style.borderRadius = '4px';
    },
    onFiles: async (files) => {
      await fileHandlerModule.addFiles(files);
      uiModule.showToast(`Added ${files.length} file${files.length > 1 ? 's' : ''} to chat`);
    },
  });
}
