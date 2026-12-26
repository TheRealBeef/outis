import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../sessions.js';
import chatRenderer from '../renderer.js?v=20261027b9';
import markdownModule from '../../ui/widgets/markdown.js';
import { renderDraftCard } from '../../agent/draftCard.js?v=20261027b9';
import { renderPlanCard } from '../../plans/card.js';
import { renderPlanChangeCard } from '../../plans/change.js';
import turnStatus from '../turnStatus.js';
import { createTerminalStreamError } from '../streamErrors.js';
import { _appendGeneratedImageBubble } from './support.js';
import { _activeStreams, _backgroundStreams, _syncForegroundStreamGlobals, _touchStreamActivity } from '../streamRegistry.js';
import { onFinalResponse, onDelta, onRetractRoundText, onRoundTextMasked } from './textEvents.js';
import { onResearchProgress, onResearchSources, onResearchFindings, onResearchDone, onWebSources } from './researchEvents.js';
import { onWorkspaceRejected, onModelInfo, onFallback, onRoundsExhausted, onModelActual, onAttachments, onMemoriesUsed, onInjectedContext, onCompacted, onContextTrimmed, onContextLive, onAgentTerminal, onMetrics, onMessageSaved, onServerCheck, onBudgetExceeded, onLoopBreaker, onTeacherTakeover, onSkillSaved, onEscalationFailed, onStreamError } from './statusEvents.js';
import { onSteerTaken, onLookoutReview, onLookoutNote, onDraftCard, onPersonaEvent, onPlanCard, onPlanChange, onDraftResolved, onAskUser, onPlanUpdate, onImageModelNeeded, onImageModelSwitch } from './cardEvents.js';
import { onToolStart, onEditorProgress, onToolProgress, onToolReview, onToolOutput, onDocStreamOpen, onDocStreamDelta, onDocUpdate, onDocSuggestions, onEmailOpen, onUiControl, onAgentStep } from './toolEvents.js';

export async function readTurnStream(ctx) {
  let _nextIsError = false;
  let _streamTerminalError = null;
  let _firstVisibleOutputSeen = false;
  ctx.markFirstVisibleOutput = () => {
    if (_firstVisibleOutputSeen) return;
    _firstVisibleOutputSeen = true;
    ctx._clientTtftSeconds = Number(((performance.now() - ctx._ttftStartedAt) / 1000).toFixed(3));
    ctx._stopTtftDisplay();
    ctx.clearFirstTokenWaitTimers();
  };

  streamReadLoop:
  while (true) {
    const { done, value } = await ctx.reader.read();
    _touchStreamActivity(ctx.streamSessionId);
    if (!done) ctx.bumpResponseTimeout();
    if (!done) turnStatus.activity(ctx.streamSessionId);
    if (done) break;

    ctx.buffer += ctx.decoder.decode(value, { stream: true });
    const lines = ctx.buffer.split('\n');
    ctx.buffer = lines.pop() || '';

    for (const line of lines) {
      if (line.startsWith('event: ')) {
        const evtType = line.slice(7).trim();
        if (evtType === 'error') _nextIsError = true;
        continue;
      }
      if (line.startsWith('data: ')) {
        const data = line.slice(6);


        const _isBg = (sessionModule.getCurrentSessionId() !== ctx.streamSessionId);

        if (_isBg && !_backgroundStreams.has(ctx.streamSessionId)) {
          ctx._flushLiveThinking({ rich: true });
          ctx._cancelLiveThinkingWork();
          _backgroundStreams.set(ctx.streamSessionId, {
            status: 'running',
            accumulated: ctx.accumulated,
            sourcesHtml: ctx._sourcesHtml,
            findingsData: null,
            abortCtrl: ctx.abortCtrl,
            query: ctx.streamQuery,
            metrics: null,
          });
          if (sessionModule && sessionModule.markStreaming) {
            sessionModule.markStreaming(ctx.streamSessionId);
          }
          _syncForegroundStreamGlobals();
        }

        if (data === '[DONE]') {
          ctx._streamSawDone = true;
          if (!_isBg && ctx._streamDraftCards.length) {
            const _cards = ctx._streamDraftCards.splice(0);
            setTimeout(() => {
              _cards.forEach(d => renderDraftCard(d));
              uiModule.scrollHistory();
            }, 0);
          }
          if (!_isBg && ctx._streamPlanChanges.length) {
            const _changes = ctx._streamPlanChanges.splice(0);
            setTimeout(() => {
              _changes.forEach(c => renderPlanChangeCard(c));
              try { window.planRail?.refresh?.({ force: true }); } catch (_) {}
              uiModule.scrollHistory();
            }, 0);
          }
          if (!_isBg && ctx._streamPlanCards.length) {
            const _plans = ctx._streamPlanCards.splice(0);
            setTimeout(() => {
              const _cards = _plans.map(p => renderPlanCard(p)).filter(Boolean);
              uiModule.scrollHistory();
              try { window.planRail?.refresh?.({ force: true }); } catch (_) {}
              _cards[_cards.length - 1]?.scrollIntoView?.({ block: 'nearest' });
            }, 0);
          }
          void ctx.reader.cancel().catch(() => {});
          ctx._cancelThinkingTimer();
          ctx._removeThinkingSpinner();
          const _completedStreamState = _activeStreams.get(ctx.streamSessionId);
          const _completedWhileAway = document.visibilityState !== 'visible' || !!_completedStreamState?.wasAway;
          ctx._closeOpenThinkingMarkup(_isBg);
          var bgDone = _backgroundStreams.get(ctx.streamSessionId);
          if (bgDone && !_isBg) {
            _backgroundStreams.delete(ctx.streamSessionId);
            _syncForegroundStreamGlobals();
          } else if (bgDone) {
            bgDone.status = 'completed';
            bgDone.accumulated = ctx.accumulated;
            try {
              if (sessionModule && sessionModule.markStreamComplete) {
                sessionModule.markStreamComplete(ctx.streamSessionId);
              }
            } catch (dotErr) {
              console.warn('[bg-stream] markStreamComplete error:', dotErr);
            }
            break streamReadLoop;
          }
          if (_completedWhileAway && sessionModule && sessionModule.markStreamComplete) {
            sessionModule.markStreamComplete(ctx.streamSessionId, { force: true });
          }
          if (ctx.isThinking) {
            ctx.isThinking = false;
            ctx._finalizeLiveThinking(ctx._closedThinkingText(ctx.roundText), false);
            var _elapsedDone = ctx.thinkingStartTime ? ((Date.now() - ctx.thinkingStartTime) / 1000).toFixed(1) : null;
            if (_elapsedDone) {
              ctx.accumulated = markdownModule.stampThinkingTime(ctx.accumulated, _elapsedDone);
              ctx.roundText = markdownModule.stampThinkingTime(ctx.roundText, _elapsedDone);
            }
            if (ctx._liveThinkHeader) ctx._liveThinkHeader.textContent = 'View thinking process';
            ctx._removeLiveThinkingSpinner();
            if (ctx._liveThinkTimerEl && _elapsedDone) {
              ctx._liveThinkTimerEl.textContent = ctx._formatThinkStats(_elapsedDone, ctx._liveThinkTokenCount);
              ctx._liveThinkTimerEl.style.marginLeft = 'auto';
              ctx._liveThinkTimerEl.style.marginRight = '5px';
              var _hdrDone = ctx._liveThinkTimerEl.closest('.thinking-header');
              if (_hdrDone) {
                if (ctx._liveThinkToggle && ctx._liveThinkToggle.parentElement === _hdrDone)
                  _hdrDone.insertBefore(ctx._liveThinkTimerEl, ctx._liveThinkToggle);
                else _hdrDone.appendChild(ctx._liveThinkTimerEl);
              }
            }
            var _thinkIdDone = 'think-' + Date.now();
            var _liveHdrDone = ctx._liveThinkSection && ctx._liveThinkSection.querySelector('.thinking-header');
            if (_liveHdrDone) _liveHdrDone.dataset.thinkingId = _thinkIdDone;
            if (ctx._liveThinkContent) ctx._liveThinkContent.id = _thinkIdDone;
            if (ctx._liveThinkToggle) ctx._liveThinkToggle.id = _thinkIdDone + '-toggle';
          }
          break streamReadLoop;
        }
        try {
          const json = JSON.parse(data);
          if (json && json.type === 'tool_pending') { json.type = 'tool_start'; json._pending = true; }
          turnStatus.event(ctx.streamSessionId, json);
          if (json && json.type === 'turn_status') continue;
          if (['stable', 'complete', 'error', 'agent_terminal', 'chat_terminal'].includes(json.type)) {
            ctx._cancelThinkingTimer();
            ctx._removeThinkingSpinner();
            ctx._settleTurnRendering();
          }
          if (
            (typeof json.delta === 'string' && json.delta.length > 0)
            || (json.type === 'final_response' && String(json.content || json.delta || '').length > 0)
          ) {
            ctx.markFirstVisibleOutput();
          }
          if (_nextIsError || json.status >= 400) {
            _nextIsError = false;
            _streamTerminalError = createTerminalStreamError(json);
            console.error('Stream error:', _streamTerminalError.message);
            if (ctx.spinner && ctx.spinner.element) ctx.spinner.destroy();
            break;
          }
          if (json.delta || json.type === 'final_response' || json.type === 'agent_prep' || json.type === 'tool_approval_resolved' || json.type === 'card_resume_skipped' || json.type === 'generated_image' || json.type === 'tool_start' || json.type === 'tool_review' || json.type === 'tool_output' || json.type === 'tool_progress' || json.type === 'editor_progress' || json.type === 'agent_step' || json.type === 'loop_breaker_triggered' || json.type === 'intent_nudge_exhausted' || json.type === 'doc_stream_open' || json.type === 'doc_stream_delta' || json.type === 'research_progress') {
            ctx.clearResponseTimeout();
            ctx.clearProcessingProbe();
            ctx.clearFirstTokenWaitTimers();
          }
          if (json.type === 'generated_image') {
            ctx._rememberGeneratedImage(json);
            if (!_isBg) _appendGeneratedImageBubble(json, ctx.streamSessionId);
            continue;
          }
          if (json.type === 'turn_mode') {
            if (!_isBg && ctx._userMsgEl && chatRenderer.setUserModePill) {
              chatRenderer.setUserModePill(ctx._userMsgEl, json.mode || 'chat', !!json.auto_escalated);
            }
            if (!_isBg && json.persona) window.personaChooser?.onTurnPersona?.(json.persona);
            continue;
          }
          if (json.type === 'agent_prep') {
            if (!_isBg) {
              ctx._cancelThinkingTimer();
              if (!ctx.spinner?.element) ctx._replaceThinkingSpinner('Preparing agent');
            }
            continue;
          }
          if (json.type === 'lookout_wait') {
            if (!_isBg) {
              ctx._cancelThinkingTimer();
              window.lookout?.refresh?.();
            }
            continue;
          }
          if (json.type === 'card_resumed') {
            if (!_isBg && json.kind === 'tool_approval') chatRenderer.markApprovalAnswered(json.id, 'deny');
            continue;
          }
          if (json.type === 'tool_approval_resolved' || json.type === 'card_resume_skipped') {
            if (!_isBg && ctx.approvalForSend && json.type === 'tool_approval_resolved') chatRenderer.markApprovalAnswered(ctx.approvalForSend.approval_id, json.decision);
            ctx._cancelThinkingTimer();
            ctx._removeThinkingSpinner();
            if (ctx.spinner && ctx.spinner.element) ctx.spinner.destroy();
            if (!_isBg && ctx.roundHolder && ctx.roundHolder !== ctx.holder) ctx.roundHolder.remove();
            if (!_isBg && ctx.holder) ctx.holder.remove();
            continue;
          }
          if (json.type === 'final_response') {
            if (onFinalResponse(ctx, json, _isBg)) continue;
          }
          if (json.delta) {
            onDelta(ctx, json, _isBg);
          } else if (STREAM_EVENT_HANDLERS.has(json.type)) {
            STREAM_EVENT_HANDLERS.get(json.type)(ctx, json, _isBg);
          } else if (json.error) {
            onStreamError(ctx, json, _isBg);
          }
        } catch (e) {
          console.error('Error parsing SSE data:', e);
        }
      }
    }
  }

  if (_streamTerminalError) {
    throw _streamTerminalError;
  }
  if (!ctx._streamSawDone) {
    if (!ctx._canonicalTerminalSaved) {
      throw new Error('Stream closed before completion');
    }
    throw createTerminalStreamError({
      text: 'Stream closed after canonical terminal event',
    });
  }
}

const STREAM_EVENT_HANDLERS = new Map([
  ['research_progress', onResearchProgress],
  ['research_sources', onResearchSources],
  ['research_findings', onResearchFindings],
  ['research_done', onResearchDone],
  ['web_sources', onWebSources],
  ['workspace_rejected', onWorkspaceRejected],
  ['model_info', onModelInfo],
  ['fallback', onFallback],
  ['rounds_exhausted', onRoundsExhausted],
  ['model_actual', onModelActual],
  ['attachments', onAttachments],
  ['memories_used', onMemoriesUsed],
  ['injected_context', onInjectedContext],
  ['steer_taken', onSteerTaken],
  ['lookout_review', onLookoutReview],
  ['lookout_note', onLookoutNote],
  ['compacted', onCompacted],
  ['context_trimmed', onContextTrimmed],
  ['context_live', onContextLive],
  ['agent_terminal', onAgentTerminal],
  ['chat_terminal', onAgentTerminal],
  ['metrics', onMetrics],
  ['message_saved', onMessageSaved],
  ['server_check', onServerCheck],
  ['tool_start', onToolStart],
  ['editor_progress', onEditorProgress],
  ['tool_progress', onToolProgress],
  ['tool_review', onToolReview],
  ['tool_output', onToolOutput],
  ['doc_stream_open', onDocStreamOpen],
  ['doc_stream_delta', onDocStreamDelta],
  ['doc_update', onDocUpdate],
  ['doc_suggestions', onDocSuggestions],
  ['email_open', onEmailOpen],
  ['ui_control', onUiControl],
  ['draft_card', onDraftCard],
  ['persona_event', onPersonaEvent],
  ['plan_card', onPlanCard],
  ['plan_change', onPlanChange],
  ['draft_resolved', onDraftResolved],
  ['retract_round_text', onRetractRoundText],
  ['round_text_masked', onRoundTextMasked],
  ['ask_user', onAskUser],
  ['plan_update', onPlanUpdate],
  ['image_model_needed', onImageModelNeeded],
  ['image_model_switch', onImageModelSwitch],
  ['agent_step', onAgentStep],
  ['budget_exceeded', onBudgetExceeded],
  ['loop_breaker_triggered', onLoopBreaker],
  ['intent_nudge_exhausted', onLoopBreaker],
  ['teacher_takeover', onTeacherTakeover],
  ['skill_saved', onSkillSaved],
  ['escalation_failed', onEscalationFailed],
  ['skill_save_failed', onEscalationFailed],
]);
