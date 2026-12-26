import chatModule from '../chat/index.js?v=20261027b9';

function _isMobileChatInput() {
  return window.innerWidth <= 768;
}

function _submitChatFormDirect(form) {
  if (!form) return;
  if (form.requestSubmit) form.requestSubmit();
  else form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
}

function _isForegroundChatBusy() {
  const sendBtn = document.querySelector('.send-btn');
  return !!window.__outisChatBusy
    || Date.now() < (window.__outisChatBusyUntil || 0)
    || !!document.querySelector('.send-btn[data-mode="streaming"], .send-btn.send-pending')
    || (sendBtn && (sendBtn.title || '').toLowerCase().includes('stop'));
}

function _shouldQueueFromMobileEnter(e, input) {
  return e.key === 'Enter'
    && !e.shiftKey
    && !e.ctrlKey
    && !e.metaKey
    && !e.altKey
    && !e.isComposing
    && _isMobileChatInput()
    && _isForegroundChatBusy()
    && !!(input && input.value && input.value.trim());
}

function _shouldQueueFromMobileLineBreak(input) {
  return _isMobileChatInput()
    && _isForegroundChatBusy()
    && !!(input && input.value && input.value.trim());
}

function _isLineBreakInputEvent(e) {
  return e
    && (e.inputType === 'insertLineBreak'
      || e.inputType === 'insertParagraph'
      || e.data === '\n');
}

function _submitMobileQueuedInput(input) {
  if (!input || !_shouldQueueFromMobileLineBreak(input)) return false;
  const now = Date.now();
  const last = Number(input.dataset.mobileQueueSubmitAt || 0);
  if (now - last < 300) return true;
  input.dataset.mobileQueueSubmitAt = String(now);
  if (chatModule && chatModule.queueStreamingComposerRequest && chatModule.queueStreamingComposerRequest()) {
    return true;
  }
  window.__outisQueueStreamingSubmit = now;
  const form = document.getElementById('chat-form');
  _submitChatFormDirect(form);
  return true;
}

function _syncMobileEnterKeyHint(input) {
  if (!input) return;
  input.setAttribute('enterkeyhint', (_isMobileChatInput() && _isForegroundChatBusy()) ? 'send' : 'enter');
}

function _countLineBreaks(s) {
  return ((s || '').match(/\n/g) || []).length;
}

export {
  _isMobileChatInput, _submitChatFormDirect, _isForegroundChatBusy, _shouldQueueFromMobileEnter,
  _shouldQueueFromMobileLineBreak, _isLineBreakInputEvent, _submitMobileQueuedInput,
  _syncMobileEnterKeyHint, _countLineBreaks,
};
