import Storage from '../../ui/boot/storage.js';
import { BRAND_NAME } from '../../ui/theme/branding.js';
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../sessions.js';
import chatRenderer from '../renderer.js?v=20261027b9';
import turnStatus from '../turnStatus.js';
import { prevChatSibling } from '../tail.js';
import { addAITTSButton } from '../../speech/tts.js';
import markdownModule from '../../ui/widgets/markdown.js';
import { documentModule } from '../../ui/boot/lazyModules.js';
import { applyModelMetricsState } from '../modelProvenance.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { chatState } from '../chatState.js';
import { _appendGeneratedImageBubble, _appendViewReportLink, _buildSourcesBox, _clearResearchTimer, _finishDocumentWritingStatus, _researchingStreamIds, _setRoleModelLabel, _streamDisplayText, createMsgFooter, displayMetrics, updateSubmitButton } from './support.js';
import { _drainQueuedAgentRequests } from '../queue.js';
import { _activeStreams, _backgroundStreams, _pendingRunStops, _sendStates, _streamGenerations, _syncForegroundStreamGlobals, _terminalSavedStreams } from '../streamRegistry.js';
import { _attachVariantNav } from '../messageActions.js';

export async function renderFinalTurn(ctx) {
  ctx._cancelLiveThinkingWork();
  if (ctx.spinner && ctx.spinner.element) { try { ctx.spinner.destroy(); } catch (_) {} ctx.spinner = null; }
  ctx._cancelThinkingTimer();
  ctx._removeThinkingSpinner();
  document.querySelectorAll('.agent-thread.streaming').forEach(t => t.classList.remove('streaming'));
  const _isBgFinal = (sessionModule.getCurrentSessionId() !== ctx.streamSessionId) || _backgroundStreams.has(ctx.streamSessionId);
  if (!_isBgFinal) {
    if (!ctx.terminalFinalResponseRendered && !ctx._turnRendering.isVisible(ctx.roundHolder.querySelector('.body'), ctx._terminalAnswerHtml(ctx._roundFullText(), ctx.roundHolder.querySelector('.body')))) ctx._renderStream();
    if (ctx.spinner && ctx.spinner.element) { try { ctx.spinner.destroy(); } catch (_) {} ctx.spinner = null; }
    ctx._cancelThinkingTimer();
    ctx._removeThinkingSpinner();
    document.querySelectorAll('#chat-history .agent-thread.streaming').forEach(t => t.classList.remove('streaming'));
  }
  ctx.holder.classList.remove('streaming');
  if (ctx.roundHolder && ctx.roundHolder !== ctx.holder) ctx.roundHolder.classList.remove('streaming');

  if (!_isBgFinal) {
    ctx.finalMeta = sessionModule.getSessions().find(s => s.id === sessionModule.getCurrentSessionId());
    const _finalModelHolder = applyModelMetricsState(
      ctx.metrics,
      ctx.holder,
      ctx.roundHolder,
      ctx.finalMeta?.model || ctx.modelName,
    ) || ctx.holder;
    const _finalActualModel = _finalModelHolder._actualModel || ctx.finalMeta?.model;
    const _finalRequestedModel = _finalModelHolder._requestedModel || ctx.finalMeta?.model || _finalActualModel;
    const roleEl = _finalModelHolder.querySelector('.role');
    if (roleEl) {
      _setRoleModelLabel(roleEl, _finalRequestedModel, _finalActualModel, {
        suffix: _finalModelHolder._roleSuffix,
        characterName: _finalModelHolder._characterName,
        requestedEndpointId: _finalModelHolder._requestedEndpointId,
        requestedEndpointLabel: _finalModelHolder._requestedEndpointLabel,
        actualEndpointId: _finalModelHolder._actualEndpointId,
        actualEndpointLabel: _finalModelHolder._actualEndpointLabel,
      });
    }
    if (ctx.roundHolder === ctx.holder) ctx.holder.dataset.raw = ctx.accumulated;

    try {
      const _usedTools = ctx.holder.querySelector('.agent-thread-node');
      const _proseLen = (ctx.accumulated || '').replace(/<[^>]*>/g, '').trim().length;
      if (_usedTools && _proseLen < 24 && !ctx.holder.querySelector('.agent-continue-btn')) {
        const _stall = document.createElement('div');
        _stall.className = 'stopped-indicator';
        const _lbl = document.createElement('span');
        _lbl.style.cssText = 'font-style:italic;opacity:0.7;';
        _lbl.textContent = 'Paused mid-task';
        _stall.appendChild(_lbl);
        const _cont = document.createElement('button');
        _cont.className = 'continue-btn resume-btn agent-continue-btn';
        _cont.title = 'Continue — pick up where it left off';
        _cont.innerHTML = '<span class="resume-btn-label">Resume</span>' + svgIcon('play-filled', { cls: 'resume-btn-icon' });
        _cont.addEventListener('click', () => {
          _stall.remove();
          const mi = uiModule.el('message');
          if (mi) {
            mi.value = 'Continue — you stopped before finishing. Pick up exactly where you left off and complete the task.';
            const sb = document.querySelector('.send-btn');
            if (sb) sb.click();
          }
        });
        _stall.appendChild(_cont);
        (ctx.holder.querySelector('.body') || ctx.holder).appendChild(_stall);
      }
    } catch (_) {}

    const _terminalScrollSnapshot = uiModule.captureHistoryScroll?.();

    const _streamContent = ctx.roundHolder.querySelector('.stream-content');
    if (_streamContent) _streamContent.style.minHeight = '';
    if (ctx._docFenceOpened) {
      _finishDocumentWritingStatus(ctx.roundHolder, true);
      ctx.roundHolder.style.display = '';
    }

		        const finalDisplay = ctx.terminalFinalResponseRendered ? '' : _streamDisplayText(ctx._roundFullText(), { final: ctx._docFenceOpened });
        const segmentDisplay = ctx._roundSegments.length ? _streamDisplayText(ctx.roundText, { final: ctx._docFenceOpened }) : finalDisplay;
	        if (ctx.terminalFinalResponseRendered) {
          // canonical answer must skip empty-round branch
          ctx._renderTerminalAnswer(ctx.roundText);
        } else if (finalDisplay.trim() && ctx._turnRendering.isVisible(ctx.roundHolder.querySelector('.body'), ctx._terminalAnswerHtml(finalDisplay, ctx.roundHolder.querySelector('.body')))) {
        } else if (finalDisplay.trim()) {
	          var _body4 = ctx.roundHolder.querySelector('.body');
	          var _wasExpanded = ctx._sourcesExpanded || !!(_body4 && _body4.querySelector('.sources-content.expanded'));
	          if (ctx._suppressThinkingForPersona()) {
	            const _personaFinal = ctx._visiblePersonaReplyText(finalDisplay);
	            _body4.innerHTML = (ctx._sourcesData ? _buildSourcesBox(ctx._sourcesData, ctx._sourcesType, _wasExpanded) : '')
	              + (_personaFinal.trim() ? markdownModule.mdToHtml(markdownModule.squashOutsideCode(_personaFinal)) : '')
	              + (ctx._findingsData ? chatRenderer.buildFindingsBox(ctx._findingsData) : '');
	          } else {

	            var _liveReplyEl = _body4 && _body4.querySelector('.live-reply-content');
	            var _finalReply = _liveReplyEl ? (markdownModule.extractThinkingBlocks(segmentDisplay).content || '').trim() : '';
	            if (_liveReplyEl && _finalReply) {
	              var _replyHtml = markdownModule.mdToHtml(markdownModule.squashOutsideCode(_finalReply));
	              _liveReplyEl.innerHTML = _replyHtml;
	              _liveReplyEl.classList.remove('live-reply-content');
	              if (ctx._sourcesData) {
	                var _srcEl = document.createElement('div');
	                _srcEl.innerHTML = _buildSourcesBox(ctx._sourcesData, ctx._sourcesType, _wasExpanded);
	                _body4.insertBefore(_srcEl.firstChild || _srcEl, _body4.firstChild);
	              }
	              if (ctx._findingsData) _body4.insertAdjacentHTML('beforeend', chatRenderer.buildFindingsBox(ctx._findingsData));
	            } else {
	              _body4.innerHTML = (ctx._sourcesData ? _buildSourcesBox(ctx._sourcesData, ctx._sourcesType, _wasExpanded) : '')
	                + markdownModule.processWithThinking(markdownModule.squashOutsideCode(finalDisplay))
	                + (ctx._findingsData ? chatRenderer.buildFindingsBox(ctx._findingsData) : '');
	            }
	          }
    } else if (ctx._sourcesHtml) {
      var _body4b = ctx.roundHolder.querySelector('.body');
      var _wasExpanded2 = ctx._sourcesExpanded || !!(_body4b && _body4b.querySelector('.sources-content.expanded'));
      _body4b.innerHTML = ctx._sourcesData ? _buildSourcesBox(ctx._sourcesData, ctx._sourcesType, _wasExpanded2) : ctx._sourcesHtml;
    } else if (ctx.roundHolder !== ctx.holder) {
      const _thinkingOnly = markdownModule.extractThinkingBlocks(_streamDisplayText(ctx._roundFullText()));
      if (_thinkingOnly.thinkingBlocks?.length && !_thinkingOnly.content) {
        const _body4c = ctx.roundHolder.querySelector('.body');
        if (_body4c) _body4c.innerHTML = markdownModule.processWithThinking(_streamDisplayText(ctx._roundFullText()));
      } else {
        ctx.roundHolder.style.display = 'none';
        const _lastThread = prevChatSibling(ctx.roundHolder);
        if (_lastThread && _lastThread.classList.contains('agent-thread')) {
          _lastThread.classList.remove('has-bottom');
        }
      }
    }


    if (window.hljs) {
      ctx.roundHolder.querySelectorAll('pre code').forEach((block) => {
        window.hljs.highlightElement(block);
      });
    }
    if (markdownModule.renderMermaid) markdownModule.renderMermaid(ctx.roundHolder);
    try { chatRenderer.refreshServerCheckMarks(document.getElementById('chat-history')); } catch (_) {}

    if (ctx.holder !== ctx.roundHolder && ctx.holder.style.display !== 'none') {
      const _hBody = ctx.holder.querySelector('.body');
      const _hText = _hBody ? _hBody.textContent.trim() : '';
      if (!_hText) ctx.holder.style.display = 'none';
    }

    const footerTarget = (ctx.roundHolder && ctx.roundHolder !== ctx.holder && ctx.roundHolder.style.display !== 'none') ? ctx.roundHolder : ctx.holder;
    if (!footerTarget.querySelector('.msg-footer')) {
      footerTarget.appendChild(createMsgFooter(footerTarget, { animate: true }));
    }
    if (ctx._generatedImagesForTurn.length && !_isBgFinal) {
      ctx._generatedImagesForTurn.forEach(imgData => _appendGeneratedImageBubble(imgData, ctx.streamSessionId));
    }
    if (_researchingStreamIds.has(ctx.streamSessionId)) {
      _appendViewReportLink(footerTarget, ctx.streamSessionId);
    }
	        if (footerTarget !== ctx.holder) footerTarget.dataset.raw = ctx._roundFullText() || ctx.accumulated;
	        if (addAITTSButton && ctx.accumulated && window.aiTTSManager?._provider !== 'disabled' && window.aiTTSManager?.available) {
	          addAITTSButton(footerTarget, ctx.accumulated);
	        }
    if (ctx.accumulated && window.aiTTSManager && window.aiTTSManager.autoPlay) {
      const ttsBtn = ctx.holder.querySelector('.ai-tts-button');
      if (ttsBtn) {
        const resetFn = ttsBtn._ttsReset || (() => { ttsBtn.classList.remove('playing', 'loading', 'paused'); });
        if (ctx.streamingTTS) {
          window.aiTTSManager.streamingEnd(ctx.accumulated);
          window.aiTTSManager.streamingAttachButton(ttsBtn, resetFn);
          if ((window.aiTTSManager.isPlaying || window.aiTTSManager._processing) && ttsBtn._ttsSync) {
            ttsBtn.classList.add('playing');
            ttsBtn._ttsSync();
          }
        } else {
          window.aiTTSManager.enqueue(ctx.accumulated, ttsBtn, resetFn);
        }
      }
    }
    if (ctx.metrics) {
      displayMetrics(ctx._metricsTargetForTurn() || footerTarget, ctx.metrics);
    }
    _attachVariantNav(footerTarget);

    if (chatState._pendingContinue) {
      const prevEl = chatState._pendingContinue;
      chatState._pendingContinue = null;
      const prevBody = prevEl.querySelector('.body');
      const newBody = footerTarget.querySelector('.body');
      if (prevEl.dataset.stoppedToolTurn === '1') {
        prevEl.querySelectorAll('.stopped-indicator .resume-btn').forEach(btn => btn.remove());
        const sid = sessionModule.getCurrentSessionId();
        if (sid) {
          fetch(`${chatState.API_BASE}/api/session/${sid}/merge-last-assistant`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ separator: '\n\n*(continued)*\n\n' })
          }).catch(e => console.warn('merge-last-assistant failed:', e));
        }
      } else if (prevBody && newBody && prevEl.parentNode) {
        const oldRaw = prevEl.dataset.raw || '';
        const newRaw = footerTarget.dataset.raw || '';
        const mergedRaw = oldRaw + '\n\n*(continued)*\n\n' + newRaw;
        prevEl.dataset.raw = mergedRaw;
        prevBody.innerHTML = markdownModule.processWithThinking(
          markdownModule.squashOutsideCode(mergedRaw)
        );
        footerTarget.remove();
        const oldFooter = prevEl.querySelector('.msg-footer');
        if (oldFooter) oldFooter.remove();
        prevEl.appendChild(createMsgFooter(prevEl));
        if (window.hljs) {
          prevEl.querySelectorAll('pre code').forEach(block => window.hljs.highlightElement(block));
        }

        const sid = sessionModule.getCurrentSessionId();
        if (sid) {
          fetch(`${chatState.API_BASE}/api/session/${sid}/merge-last-assistant`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ separator: '\n\n*(continued)*\n\n' })
          }).catch(e => console.warn('merge-last-assistant failed:', e));
        }
      }
    }
    uiModule.restoreHistoryScroll?.(_terminalScrollSnapshot);

    if (!chatState._pendingContinue) {
      const _needsCanonicalTurnRebuild = !!(
        ctx.lastToolThread
        || ctx.terminalFinalResponseRendered
        || ctx._generatedImagesForTurn.length
        || ctx._roundSegments.length
      );
      if (_needsCanonicalTurnRebuild) {
        await ctx._replaceLiveTurnWithSavedAssistantMessage();
      }
      if (ctx._streamTurnMarker && ctx._streamTurnMarker.parentNode) {
        ctx._turnRendering.settle();
        ctx._streamTurnMarker.remove();
      }
    }
  }
}

export function finishTurn(ctx) {
  ctx._editorProgress = null;
  document.querySelectorAll('.agent-finish-editor').forEach(button => button.remove());
  ctx._settleTurnRendering();
  ctx._cancelLiveThinkingWork();
  ctx.clearResponseTimeout();
  ctx.clearProcessingProbe();
  ctx.clearFirstTokenWaitTimers();
  ctx._stopTtftDisplay();
  const _ownsStreamState =
    _streamGenerations.get(ctx.streamSessionId) === ctx.streamGeneration;
  if (_ownsStreamState && sessionModule.getCurrentSessionId() === ctx.streamSessionId) {
    documentModule?.streamDocFinalize?.();
  }
  if (_ownsStreamState) {
    const _abortReason = ctx.abortCtrl?.signal?.aborted ? (ctx.abortCtrl._reason || '') : null;
    turnStatus.end(ctx.streamSessionId, ctx._streamSawDone ? 'finished'
      : _abortReason === 'user-stop' ? 'stopped'
      : _abortReason === 'stale-local' ? 'finished'
      : (_abortReason === 'timeout' || _abortReason === 'offline' || _abortReason === 'recovery') ? 'error'
      : 'aborted');
  }
  if (_ownsStreamState && ctx._streamSawDone) {
    sessionModule.markStreamComplete?.(ctx.streamSessionId);
  } else if (_ownsStreamState && ctx.abortCtrl?._reason === 'user-stop') {
    sessionModule.clearStreaming?.(ctx.streamSessionId);
  }
  const _finallyRegistered = _activeStreams.get(ctx.streamSessionId);
  if (!_finallyRegistered || _finallyRegistered.abortCtrl === ctx.abortCtrl) {
    _activeStreams.delete(ctx.streamSessionId);
  }
  _pendingRunStops.delete(ctx.streamSessionId + ':' + ctx.streamGeneration);
  if (_ownsStreamState) {
    if (chatState._streamSessionId === ctx.streamSessionId) chatState._streamSessionId = null;
    if (_sendStates.get(ctx.streamSessionId) === ctx._sendState) {
      _sendStates.delete(ctx.streamSessionId);
    }
    // Superseded send must not resync (would reopen send gate mid-preflight); replacement syncs.
    _syncForegroundStreamGlobals();
  }
  if (_ownsStreamState) {
    const _chatLogDone = document.getElementById('chat-history');
    if (_chatLogDone) _chatLogDone.setAttribute('aria-busy', 'false');
  }
  if (_ownsStreamState) _researchingStreamIds.delete(ctx.streamSessionId);
  if (_researchingStreamIds.size === 0) {
    var _rToggleCleanup = document.getElementById('research-toggle-btn');
    if (_rToggleCleanup) _rToggleCleanup.classList.remove('research-running');
  }

  // Reset UI only if same session, never backgrounded, no replacement owner.
  const _isBgFinally = (sessionModule.getCurrentSessionId() !== ctx.streamSessionId) || _backgroundStreams.has(ctx.streamSessionId);
  if (_ownsStreamState) _terminalSavedStreams.delete(ctx.streamSessionId);

  if (!_isBgFinally && _ownsStreamState) {
    updateSubmitButton('idle', ctx.submitBtn);

    if (ctx.messageInput) {
      ctx.messageInput.disabled = false;
      if (window.innerWidth <= 768) {
        ctx.messageInput.blur();
      } else if (!document.getElementById('doc-editor-pane')) {
        // Don't steal focus from open document; preventScroll keeps viewport.
        try { ctx.messageInput.focus({ preventScroll: true }); }
        catch (_) { ctx.messageInput.focus(); }
      }
    }

    chatState.currentAccumulated = '';
    chatState.currentHolder = null;
    chatState.currentSpinner = null;
    _researchingStreamIds.delete(ctx.streamSessionId);
    if (_researchingStreamIds.size === 0) {
      var _rToggle2 = document.getElementById('research-toggle-btn');
      if (_rToggle2) _rToggle2.classList.remove('research-running');
    }
    _clearResearchTimer();

    const _el = uiModule.el;
    const _researchBtn = _el('research-toggle-btn');
    const _researchToggle = _el('research-toggle');
    if (_researchToggle && _researchToggle.checked) {
      _researchToggle.checked = false;
      Storage.setToggle('research', false);
    }
    if (_researchBtn) {
      _researchBtn.disabled = false;
      _researchBtn.classList.remove('active');
      _researchBtn.style.display = 'none';
    }

  }

  if (ctx.holder && ctx.holder._roleSuffix === 'Research' && !_researchingStreamIds.has(ctx.streamSessionId)) {
    var _timeoutSessionId = ctx.streamSessionId;
    var _timeoutTimer = setTimeout(async function() {
      try {
        var _box = document.getElementById('chat-history');
        if (_box && sessionModule.getCurrentSessionId() === _timeoutSessionId) {
          var _timeoutMsg = document.createElement('div');
          _timeoutMsg.className = 'msg msg-ai';
          _timeoutMsg.innerHTML = '<div class="role">' + BRAND_NAME + '</div><div class="body" style="opacity:0.6;font-style:italic;">Research clarification timed out. Toggle research again to start over.</div>';
          _box.appendChild(_timeoutMsg);
          uiModule.scrollHistory();
        }
      } catch(_te) {}
    }, 5 * 60 * 1000);
    var _origSubmit = window._researchTimeoutTimer;
    if (_origSubmit) clearTimeout(_origSubmit);
    window._researchTimeoutTimer = _timeoutTimer;
  }

  if (chatState._webLockRelease) {
    chatState._webLockRelease();
    chatState._webLockRelease = null;
  }

  setTimeout(() => {
    if (sessionModule && sessionModule.loadSessions) {
      sessionModule.loadSessions();
    }
  }, 3000);
  _drainQueuedAgentRequests();
}
