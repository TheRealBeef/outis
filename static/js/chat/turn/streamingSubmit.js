import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../sessions.js';
import turnStatus from '../turnStatus.js';
import markdownModule from '../../ui/widgets/markdown.js';
import fileHandlerModule from '../fileHandler.js?v=20261027b9';
import { icon as svgIcon, CONCEPT } from '../../ui/widgets/icons.js';
import { chatState } from '../chatState.js';
import { _clearResearchTimer, _researchingStreamIds, createMsgFooter, stopToolClock, updateSubmitButton } from './support.js';
import { _returnQueuedToComposer, queueStreamingComposerRequest } from '../queue.js';
import { _getForegroundStreamState } from '../streamRegistry.js';
import { _reconcileStoppedTurn, _renderCancelledBubble, abortCurrentRequest } from '../streamControl.js';

export function submitWhileStreaming(ctx) {
  const queueRequestedAt = Number(window.__outisQueueStreamingSubmit || 0);
  const shouldQueueStreamingSubmit = queueRequestedAt && Date.now() - queueRequestedAt < 1200;
  window.__outisQueueStreamingSubmit = 0;
  if (shouldQueueStreamingSubmit && queueStreamingComposerRequest()) {
    return;
  }
  if (fileHandlerModule.isUploading && fileHandlerModule.isUploading()) {
    fileHandlerModule.cancelUpload && fileHandlerModule.cancelUpload();
  }
  const _cancelSid = sessionModule.getCurrentSessionId();
  if (_cancelSid && _researchingStreamIds.has(_cancelSid)) {
    fetch(`${chatState.API_BASE}/api/research/cancel/${_cancelSid}`, { method: 'POST' }).catch(e => console.warn('Research cancel failed:', e));
    _researchingStreamIds.delete(_cancelSid);
    _clearResearchTimer();
  }
  const _stopSessionId = sessionModule.getCurrentSessionId();
  const _stopTurnMarker = _getForegroundStreamState()?.turnMarker?.() || null;
  turnStatus.stopRequested(_stopSessionId);
  abortCurrentRequest(true);
  _returnQueuedToComposer();
  _reconcileStoppedTurn(_stopSessionId, _stopTurnMarker);

  document.querySelectorAll('.agent-thread-node.running').forEach(node => {
    if (node._waveInterval) { clearInterval(node._waveInterval); node._waveInterval = null; }
    stopToolClock(node);
    node.classList.remove('running');
    const wave = node.querySelector('.agent-thread-wave');
    if (wave) wave.textContent = '';
    const icon = node.querySelector('.agent-thread-icon');
    if (icon) icon.innerHTML = svgIcon(CONCEPT.stopped, { size: 12, fill: true });
    const statusEl = node.querySelector('.agent-thread-status');
    if (!statusEl) {
      const header = node.querySelector('.agent-thread-header');
      if (header) {
        const s = document.createElement('span');
        s.className = 'agent-thread-status';
        s.textContent = 'stopped';
        header.appendChild(s);
      }
    }
  });
  document.querySelectorAll('.agent-thread.streaming').forEach(t => t.classList.remove('streaming'));

  document.querySelectorAll('.agent-thinking-dots').forEach(el => {
    if (el._spinner) el._spinner.destroy();
    el.remove();
  });
  if (chatState.currentHolder && !chatState.currentAccumulated) {
    if (chatState.currentSpinner) { chatState.currentSpinner.destroy(); chatState.currentSpinner = null; }
    _renderCancelledBubble(chatState.currentHolder);
    chatState.currentHolder = null;
    updateSubmitButton('idle', ctx.submitBtn);
    const messageInput = uiModule.el('message');
    if (messageInput) messageInput.disabled = false;
    chatState.currentAccumulated = '';
    return;
  }
  if (chatState.currentHolder && chatState.currentAccumulated) {
    const _activeStopStream = _getForegroundStreamState();
    const _terminalView = _activeStopStream?.finalizeView?.() || null;
    const _stoppedViewHolder = _terminalView?.holder || chatState.currentHolder;
    const _viewPreparedByStream = !!_terminalView;
    const stoppedContent = _terminalView?.raw || chatState.currentAccumulated;
    _stoppedViewHolder.dataset.raw = stoppedContent;
    if (!_viewPreparedByStream) {
      _stoppedViewHolder.querySelector('.body').innerHTML = markdownModule.processWithThinking(
        markdownModule.squashOutsideCode(stoppedContent)
      );
    }
    
    if (window.hljs) {
      _stoppedViewHolder.querySelectorAll('pre code').forEach((block) => {
        window.hljs.highlightElement(block);
      });
    }
    
    const stoppedIndicator = document.createElement('div');
    stoppedIndicator.className = 'stopped-indicator';
    const stoppedLabel = document.createElement('span');
    stoppedLabel.textContent = 'Reply interrupted';
    stoppedIndicator.appendChild(stoppedLabel);
    const continueBtn = document.createElement('button');
    continueBtn.className = 'continue-btn resume-btn';
    continueBtn.title = 'Resume response';
    continueBtn.innerHTML = '<span class="resume-btn-label">Resume</span>' + svgIcon('play-filled', { cls: 'resume-btn-icon' });
    const _stoppedHolder = _stoppedViewHolder;
    continueBtn.addEventListener('click', () => {
      stoppedIndicator.remove();
      chatState._hideUserBubble = true;
      chatState._pendingContinue = _stoppedHolder;
      const msgInput = uiModule.el('message');
      if (msgInput) {
        msgInput.value = 'Continue from where you left off.';
        const sb = document.querySelector('.send-btn');
        if (sb) sb.click();
      }
    });
    stoppedIndicator.appendChild(continueBtn);
    _stoppedViewHolder.querySelector('.body').appendChild(stoppedIndicator);

    if (!_stoppedViewHolder.querySelector('.msg-footer')) {
      _stoppedViewHolder.dataset.raw = stoppedContent;
      _stoppedViewHolder.appendChild(createMsgFooter(_stoppedViewHolder));
    }

    uiModule.scrollHistory();
  }
  
  updateSubmitButton('idle', ctx.submitBtn);
  
  const messageInput = uiModule.el('message');
  if (messageInput) messageInput.disabled = false;
  
  chatState.currentAccumulated = '';
  chatState.currentHolder = null;
}
