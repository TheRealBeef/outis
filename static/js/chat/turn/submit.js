import Storage from '../../ui/boot/storage.js';
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../sessions.js';
import turnStatus from '../turnStatus.js';
import fileHandlerModule from '../fileHandler.js?v=20261027b9';
import { REFUSED, chatState } from '../chatState.js';
import { commandRuns } from '../drafts.js';
import { API_KEY_RE, _adoptOpenedSessionBeforeAutoCreate, _answerApprovalByWord, _createChatSendPerf, _expandComposerMentions, _setForegroundChatBusy, askForModel, chatNeedsModel, handleSlashCommand, isCommand, openModelPickerForSend, typedSince, updateSubmitButton } from './support.js';
import { _sendStates, _streamGenerations, _streamRunIds, _syncForegroundStreamGlobals, _terminalSavedStreams, _touchStreamActivity, chatRunGoesOn } from '../streamRegistry.js';
import { submitWhileStreaming } from './streamingSubmit.js';
import { initTurnLocals } from './context.js';
import { openTurnStream } from './request.js';
import { installRoundHelpers, initRoundState } from './rounds.js';
import { installThinking, initThinkingState } from './thinking.js';
import { readTurnStream } from './dispatch.js';
import { renderFinalTurn, finishTurn } from './finish.js';
import { handleTurnError } from './recovery.js';
import { takeBackUnsent } from './unsent.js';

export async function handleChatSubmit(e) {
  const ctx = {};
  e.preventDefault();
  if (_answerApprovalByWord(document.getElementById('message'))) return;
  if (window._researchTimeoutTimer) {
    clearTimeout(window._researchTimeoutTimer);
    window._researchTimeoutTimer = null;
  }
  const sessionId = sessionModule.getCurrentSessionId();
  const session = sessionModule.getSessions().find(s => s.id === sessionId);
  
  ctx.submitBtn = document.querySelector('.send-btn');
  
  if (chatState.isStreaming && !chatRunGoesOn(sessionId)) {
    _syncForegroundStreamGlobals();
    if (!chatState.isStreaming) updateSubmitButton('idle', ctx.submitBtn);
  }
  if (chatState.isStreaming) {
    submitWhileStreaming(ctx);
    return;
  }

  if (chatState._sendInFlight || chatState._boxTaken) return;
  ctx._sendPerf = _createChatSendPerf();
  ctx._ttftStartedAt = performance.now();
  chatState._sendInFlight = true;
  ctx.approvalForSend = chatState._pendingToolApproval;
  _setForegroundChatBusy(true);
  const _earlyMessageInput = uiModule.el('message');
  // Desktop: the box stays usable; what is typed from here on is the next message
  if (_earlyMessageInput && window.innerWidth <= 768) _earlyMessageInput.disabled = true;
  else if (_earlyMessageInput && document.activeElement === _earlyMessageInput) {
    _earlyMessageInput.setSelectionRange(_earlyMessageInput.value.length, _earlyMessageInput.value.length);
  }
  chatState._boxTaken = true;
  if (ctx.submitBtn) ctx.submitBtn.classList.add('send-pending');
  ctx._releaseSendFlag = () => {
    chatState._sendInFlight = false;
    chatState._boxTaken = false;
    _syncForegroundStreamGlobals();
    if (_earlyMessageInput) _earlyMessageInput.disabled = false;
    if (ctx.submitBtn) ctx.submitBtn.classList.remove('send-pending');
  };

  ctx.el = uiModule.el;
  if (!ctx.approvalForSend) _expandComposerMentions(ctx.el('message'));
  ctx.msg = ctx.approvalForSend ? '' : ctx.el('message').value;
  if (!ctx.msg.trim() && !ctx.approvalForSend && !fileHandlerModule.getPendingCount() && !(chatState._pendingRegenAttachments && chatState._pendingRegenAttachments.length)) { ctx._releaseSendFlag(); return; }

  if (!ctx.approvalForSend && isCommand(ctx.msg.trim())) {
    let handled;
    commandRuns(true);
    try {
      handled = await handleSlashCommand(ctx.msg.trim());
    } catch (_) {
      ctx._releaseSendFlag();
      return;
    } finally { commandRuns(false); }
    if (handled) {
      if (handled !== REFUSED) ctx.el('message').value = typedSince(ctx.msg, ctx.el('message').value);
      if (window._syncModelPickerAutohide) window._syncModelPickerAutohide();
      if (uiModule.autoResize) uiModule.autoResize(ctx.el('message'));
      ctx._releaseSendFlag();
      return;
    }
  }

  if (!ctx.approvalForSend && sessionId && window.projectStrip?.sendGuard) {
    let go = 'send';
    try { go = await window.projectStrip.sendGuard(sessionId, ctx.msg.trim()); } catch (_) { go = 'send'; }
    if (go !== 'send') { ctx._releaseSendFlag(); return; }
  }

  const incognitoChkForSend = ctx.el('incognito-toggle');
  ctx.isIncognitoForSend = !!(incognitoChkForSend && incognitoChkForSend.checked);

  if (!ctx.isIncognitoForSend) {
    await _adoptOpenedSessionBeforeAutoCreate();
  }

  ctx.selectedRouteForSend = (() => {
    try {
      const lastPicked = window.__outisLastPickedRoute || null;
      if (lastPicked && lastPicked.model
        && (lastPicked.session_id || null) === (sessionModule.getCurrentSessionId?.() || null)
        && Date.now() - (lastPicked.picked_at || 0) < 10 * 60 * 1000) {
        return {
          model: lastPicked.model || '',
          endpoint_url: lastPicked.endpoint_url || '',
          endpoint_id: lastPicked.endpoint_id || '',
          source: 'last-picked',
        };
      }
      const pending = sessionModule.getPendingChat && sessionModule.getPendingChat();
      if (pending && pending.modelId) {
        return {
          model: pending.modelId || '',
          endpoint_url: pending.url || '',
          endpoint_id: pending.endpointId || '',
          source: pending.source || '',
        };
      }
      return {
        model: sessionModule.getCurrentModel ? (sessionModule.getCurrentModel() || '') : '',
        endpoint_url: sessionModule.getCurrentEndpointUrl ? (sessionModule.getCurrentEndpointUrl() || '') : '',
        endpoint_id: '',
        source: '',
      };
    } catch (_) {
      return { model: '', endpoint_url: '', endpoint_id: '', source: '' };
    }
  })();

  if (sessionModule.hasPendingChat && sessionModule.hasPendingChat()) {
    ctx._sendPerf.mark('pending_session_begin');
    const ok = await sessionModule.materializePendingSession();
    ctx._sendPerf.mark('pending_session_done');
    if (!ok || !sessionModule.getCurrentSessionId()) { ctx._releaseSendFlag(); return; }
  }

  if (!sessionModule.getCurrentSessionId()) {
    try {
      const pending = sessionModule.getPendingChat && sessionModule.getPendingChat();
      if (pending && pending.url && pending.modelId) {
        const ok = await sessionModule.materializePendingSession();
        if (!ok || !sessionModule.getCurrentSessionId()) { ctx._releaseSendFlag(); return; }
      }
    } catch (_) {}
  }

  if (!sessionModule.getCurrentSessionId()) {
    try {
      let dc = (typeof window !== 'undefined' && window.__outisDefaultChat) || null;
      if (!dc || !dc.endpoint_url || !dc.model) {
        dc = Storage.getJSON('outis-default-chat-cache', null);
      }
      try {
        if (!dc || !dc.endpoint_url || !dc.model) {
          ctx._sendPerf.mark('default_chat_fetch_begin');
          const dcRes = await fetch('/api/default-chat');
          dc = await dcRes.json();
          ctx._sendPerf.mark('default_chat_fetch_done');
          if (dc && dc.endpoint_url && dc.model) {
            window.__outisDefaultChat = dc;
            Storage.setJSON('outis-default-chat-cache', dc);
          }
        }
      } catch (_) {
        dc = (typeof window !== 'undefined' && window.__outisDefaultChat) || null;
      }
      if (dc.endpoint_url && dc.model) {
        ctx._sendPerf.mark('direct_chat_create_begin');
        await sessionModule.createDirectChat(dc.endpoint_url, dc.model, dc.endpoint_id, { source: 'default' });
        ctx._sendPerf.mark('direct_chat_create_done');
        const ok = await sessionModule.materializePendingSession();
        ctx._sendPerf.mark('direct_chat_materialize_done');
        if (!ok || !sessionModule.getCurrentSessionId()) { ctx._releaseSendFlag(); return; }
      } else {
        askForModel();
        ctx._releaseSendFlag();
        return;
      }
    } catch (e) {
      uiModule.showError('Could not start a chat. Your message is still in the box.');
      ctx._releaseSendFlag();
      return;
    }
  }

  if (!ctx.approvalForSend && !ctx.selectedRouteForSend.model) {
    if (chatNeedsModel()) {
      ctx._releaseSendFlag();
      uiModule.showToast('Pick a model for this chat first.');
      setTimeout(openModelPickerForSend, 0);
      return;
    }
  }

  if (!ctx.approvalForSend && API_KEY_RE.test(ctx.msg.trim())) {
    if (!await window.styledConfirm('This looks like an API key. Sending it to the AI could expose it.\n\nDid you mean to use /setup instead?', { confirmText: 'Send anyway', danger: true })) {
      ctx._releaseSendFlag();
      return;
    }
  }

  ctx.messageInput = ctx.el('message');
  const originalBtnText = ctx.submitBtn ? ctx.submitBtn.innerHTML : '';

  if (ctx.messageInput) ctx.messageInput.disabled = false;
  updateSubmitButton('streaming', ctx.submitBtn);
  if (ctx.submitBtn) ctx.submitBtn.classList.remove('send-pending');
  ctx.streamSessionId = sessionModule.getCurrentSessionId();
  ctx.streamGeneration = (_streamGenerations.get(ctx.streamSessionId) || 0) + 1;
  _streamGenerations.set(ctx.streamSessionId, ctx.streamGeneration);
  ctx._sendState = { generation: ctx.streamGeneration, abortCtrl: null };
  _sendStates.set(ctx.streamSessionId, ctx._sendState);
  _streamRunIds.delete(ctx.streamSessionId);
  chatState._streamSessionId = ctx.streamSessionId;
  chatState._sendInFlight = false;
  turnStatus.begin(ctx.streamSessionId);

  try {
    const pendingSwitch = window.__outisModelSwitchPromise;
    if (pendingSwitch && typeof pendingSwitch.then === 'function') {
      await pendingSwitch;
    }
  } catch (_) {}
  if (_streamGenerations.get(ctx.streamSessionId) !== ctx.streamGeneration) { chatState._boxTaken = false; return; }

  _terminalSavedStreams.delete(ctx.streamSessionId);
  ctx.streamQuery = ctx.msg;
  _touchStreamActivity(ctx.streamSessionId);

  if (navigator.locks) {
    navigator.locks.request('outis-stream-' + ctx.streamSessionId, { mode: 'exclusive', ifAvailable: true }, lock => {
      if (!lock) return;
      return new Promise(resolve => { chatState._webLockRelease = resolve; });
    }).catch(e => console.warn('web lock acquire failed:', e));
  }

  initTurnLocals(ctx);
  try {
    installRoundHelpers(ctx);
    installThinking(ctx);
    if (await openTurnStream(ctx)) return;
    initRoundState(ctx);
    initThinkingState(ctx);

    await readTurnStream(ctx);

    await renderFinalTurn(ctx);

  } catch (err) {
    if (!await takeBackUnsent(ctx)) handleTurnError(ctx, err);
  } finally {
    chatState._boxTaken = false;
    finishTurn(ctx);
  }
}
