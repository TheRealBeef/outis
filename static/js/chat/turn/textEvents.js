import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { prevChatSibling } from '../tail.js';
import markdownModule from '../../ui/widgets/markdown.js';
import { chatState } from '../chatState.js';
import { _backgroundStreams } from '../streamRegistry.js';
import { openRound } from './rounds.js';

export function onFinalResponse(ctx, json, _isBg) {
  ctx._editorProgress = null;
  ctx.clearFinishEditorButton();
  try {
    window.dispatchEvent(new CustomEvent('outis:agent-final-response', { detail: json }));
  } catch (_) {}
  const finalText = String(json.content || json.delta || '');
  if (!finalText.trim()) return true;
  if (!ctx._isDirectEmailListingPrompt(ctx.msg) && ctx._isIntermediateEmailListDump(finalText)) {
    console.debug('[chat] suppressed intermediate email list final_response for non-list prompt');
    return true;
  }
  if (!ctx._turnRendering.accepts(json)) return true;
  ctx._cancelThinkingTimer();
  ctx._removeThinkingSpinner();
  ctx._closeOpenThinkingMarkup(_isBg);
  if (ctx.isThinking) {
    ctx._endLiveThinkingSection({ rich: false });
  } else {
    ctx._cancelLiveThinkingWork();
  }
  ctx.accumulated = finalText;
  if (!_isBg) chatState.currentAccumulated = ctx.accumulated;
  ctx._roundSegments = [];
  if (_isBg) {
    var bgFinal = _backgroundStreams.get(ctx.streamSessionId);
    if (bgFinal) bgFinal.accumulated = ctx.accumulated;
    return true;
  }
  if (ctx.spinner && ctx.spinner.element) ctx.spinner.destroy();
  ctx._ensureVisibleRoundForDelta();
  ctx.roundText = finalText;
  ctx.roundReplyText = null;
  ctx.roundFinalized = true;
  ctx.terminalFinalResponseRendered = true;
  ctx.roundFinalization = null;
  ctx.isThinking = false;
  ctx._thinkingAnalysisGate.reset();
  ctx._roundDisplayProjector.reset();
  ctx._replyDisplayProjector.reset();
  const threadAbove = prevChatSibling(ctx.roundHolder);
  if (threadAbove && threadAbove.classList.contains('agent-thread')) {
    threadAbove.classList.add('has-bottom');
  }
  ctx.terminalFinalResponseRendered = ctx._renderTerminalAnswer(finalText, '', json.render_owner, json.replacement_scope);
  ctx.lastContentRoundHolder = ctx.roundHolder || ctx.lastContentRoundHolder;
  uiModule.scrollHistory();
  return true;
}

export function onDelta(ctx, json, _isBg) {
  if (!ctx._turnRendering.accepts(json)) return;
  if (!json.thinking && json.render_owner === 'streamed' && json.replacement_scope === 'turn') {
    ctx.accumulated = '';
    ctx.roundText = '';
    ctx._roundSegments = [];
    ctx.roundReplyText = null;
    ctx.roundFinalized = false;
    ctx.terminalFinalResponseRendered = false;
    ctx.roundFinalization = null;
    ctx._roundDisplayProjector.reset();
    ctx._replyDisplayProjector.reset();
    if (!_isBg) {
      ctx._ensureVisibleRoundForDelta();
      ctx._turnRendering.render({ body: ctx.roundHolder.querySelector('.body'), html: '', raw: '', render_owner: 'streamed', replacement_scope: 'turn' });
    }
  }
  ctx._cancelThinkingTimer();
  ctx._removeThinkingSpinner();
  if (ctx._nextPart && !_isBg) openRound(ctx);
  const _threadAbove = prevChatSibling(ctx.roundHolder);
  if (_threadAbove && _threadAbove.classList.contains('agent-thread') && !_threadAbove.classList.contains('has-bottom')) {
    _threadAbove.classList.add('has-bottom');
  }
	                let _delta = json.delta;
	                if (json.thinking && ctx._suppressThinkingForPersona()) {
	                  return;
	                }
  if (!_isBg && !ctx._thinkOpen && ctx.roundText) {
    if (json.thinking) {
      ctx._sealRoundSegment();
    } else if (typeof _delta === 'string' && !ctx.isThinking && _delta.includes('>')) {
      const opener = markdownModule.thinkOpenerIndex(ctx.roundText + _delta, ctx.roundText.length) - ctx.roundText.length;
      if (opener >= 0 && ctx._roundHasAnswerText(ctx.roundText + _delta.slice(0, opener))) {
        const rest = { ...json, delta: _delta.slice(opener) };
        delete rest.replacement_scope;
        if (opener > 0) onDelta(ctx, { ...json, delta: _delta.slice(0, opener) }, _isBg);
        ctx._sealRoundSegment();
        onDelta(ctx, rest, _isBg);
        return;
      }
    }
  }
  if (json.thinking) {
    _delta = (ctx._thinkOpen ? '' : markdownModule.OWN_THINK_OPEN) + markdownModule.ownReasoning(_delta);
    ctx._thinkOpen = true;
  } else if (ctx._thinkOpen) {
    _delta = '</think>' + _delta;
    ctx._thinkOpen = false;
  }
	                const wasEmpty = !ctx.accumulated;
		                ctx.accumulated += _delta;
		                if (!_isBg) chatState.currentAccumulated = ctx.accumulated;
	                if (wasEmpty && ctx.submitBtn && !_isBg) {
	                  ctx.submitBtn.dataset.phase = 'receiving';
  }

  if (_isBg) {
    var bgEntry = _backgroundStreams.get(ctx.streamSessionId);
	                  if (bgEntry) bgEntry.accumulated = ctx.accumulated;
	                  return;
	                }
	                ctx._ensureVisibleRoundForDelta();
	                ctx.roundText += _delta;
	                ctx._roundDisplayProjector.append(_delta, ctx.roundText);
  // Answer replaces earlier all-refused round.
  if (!json.thinking && ctx._turnRendering.hasPendingRetract() && ctx._roundHasAnswerText(ctx.roundText)) {
    ctx._turnRendering.collapsePending(ctx.roundHolder);
  }

  // Raw model text never mutates editor; fences only for status (server emits doc_stream_*).
  if (!ctx._docFenceOpened) {
    ctx._docFenceOpened = /```(?:create_document|documen(?:t)?)\s*\n/i.test(ctx.roundText);
  }

  if (!ctx._thinkingAnalysisGate.shouldAnalyze(ctx.roundText)) {
    if (ctx.isThinking) {
      ctx._queueLiveThinking(ctx.roundText);
    } else {
      if (ctx.roundReplyText !== null) {
        ctx.roundReplyText += _delta;
        const replyDisplayText = ctx._replyDisplayProjector.append(_delta, ctx.roundReplyText);
        ctx._renderStream({ replyText: replyDisplayText });
      } else {
        ctx._renderStream({ knownNormal: true, displayText: ctx._roundDisplayProjector.current() });
      }
      if (ctx.streamingTTS) window.aiTTSManager.streamingUpdate(ctx._roundFullText());
    }
    return;
  }
  const normalizedRoundText = markdownModule.normalizeThinkingMarkup(ctx.roundText);
  const hasUnclosedThink = markdownModule.hasUnclosedThinkTag(normalizedRoundText);
  if (hasUnclosedThink && !ctx.isThinking) {
    ctx.isThinking = true;
    ctx.thinkingStartTime = Date.now();
    if (ctx.spinner && ctx.spinner.element) ctx.spinner.destroy();

    var thinkBody = ctx.roundHolder.querySelector('.body');
    var thinkContent = ctx._ensureStreamLayout(thinkBody);
    thinkContent.style.minHeight = '';
    ctx._liveThinkDomId = 'live-think-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
    thinkContent.innerHTML = `
                    <div class="thinking-section">
                      <div class="thinking-header" data-thinking-id="${ctx._liveThinkDomId}">
                        <div class="thinking-header-left"><span class="live-think-header-text">Thinking\u2026</span></div>
                        <span class="live-think-spinner-slot" style="flex-shrink:0;margin-left:auto;"></span>
                        <span class="live-think-timer" style="font-size:var(--text-xs);color:var(--color-muted);font-variant-numeric:tabular-nums;margin-left:6px;margin-right:5px;"></span>
                        <span class="thinking-toggle live-think-toggle expanded" id="${ctx._liveThinkDomId}-toggle"></span>
                      </div>
                      <div class="thinking-content expanded" id="${ctx._liveThinkDomId}">
                        <div class="thinking-content-inner live-think-inner"></div>
                      </div>
                    </div>`;
    ctx._liveThinkSection = thinkContent.querySelector('.thinking-section');
    ctx._liveThinkContent = thinkContent.querySelector('.thinking-content');
    ctx._liveThinkInner = thinkContent.querySelector('.live-think-inner');
    ctx._liveThinkHeader = thinkContent.querySelector('.live-think-header-text');
    ctx._liveThinkSpinnerSlot = thinkContent.querySelector('.live-think-spinner-slot');
    ctx._liveThinkTimerEl = thinkContent.querySelector('.live-think-timer');
    ctx._liveThinkToggle = thinkContent.querySelector('.live-think-toggle');
    ctx._liveThinkLatestText = '';
    ctx._cancelLiveThinkingWork();
    ctx._queueLiveThinking(ctx.roundText);
  } else if (hasUnclosedThink && ctx.isThinking) {
    ctx._queueLiveThinking(ctx.roundText);
    return;
  } else if (!hasUnclosedThink && ctx.isThinking) {
    ctx._finishLiveThinkingTransition();
  } else {
    if (ctx.roundReplyText !== null) {
      ctx.roundReplyText += _delta;
      const replyDisplayText = ctx._replyDisplayProjector.append(_delta, ctx.roundReplyText);
      ctx._renderStream({ replyText: replyDisplayText });
    } else {
      ctx._renderStream({ knownNormal: true, displayText: ctx._roundDisplayProjector.current() });
    }
    if (ctx.streamingTTS) window.aiTTSManager.streamingUpdate(ctx._roundFullText());
  }
}

export function onRetractRoundText(ctx, json, _isBg) {
  // Later answer replaced all-refused round.
  if (_isBg) return;
  ctx._retractStreamedRound(json);
}

export function onRoundTextMasked(ctx, json, _isBg) {
  if (typeof json.text !== 'string') return;
  ctx._closeOpenThinkingMarkup(_isBg);
  const shown = ctx._roundFullText();
  if (shown && ctx.accumulated.endsWith(shown)) {
    ctx.accumulated = ctx.accumulated.slice(0, ctx.accumulated.length - shown.length) + json.text;
  }
  if (!_isBg) chatState.currentAccumulated = ctx.accumulated;
  if (_isBg) return;
  ctx._maskStreamedRound(json.text);
}
