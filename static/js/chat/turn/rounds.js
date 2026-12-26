import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../sessions.js';
import chatRenderer from '../renderer.js?v=20261027b9';
import markdownModule from '../../ui/widgets/markdown.js';
import { createStreamRenderer } from '../streamingRenderer.js';
import { createTurnRendering, sameProse } from '../turnRendering.js?v=20261027b9';
import { inheritModelRouteState } from '../modelProvenance.js';
import { chatState } from '../chatState.js';
import { _applyModelColor, _buildSourcesBox, _modelRouteLabel, _showDocumentWritingStatus, _streamDisplayText } from './support.js';
import { _streamGenerations, _streamRunIds } from '../streamRegistry.js';

/** Next part of the turn: settle the open bubble, start a fresh one below. */
export function openRound(ctx) {
  ctx._nextPart = false;
  ctx._closeOpenThinkingMarkup(false);
  if (ctx.isThinking) {
    ctx._endLiveThinkingSection({ rich: false });
  } else {
    ctx._cancelLiveThinkingWork();
  }
  ctx._finalizeRoundRender();
  if (ctx.roundHolder) ctx.roundHolder.dataset.raw = ctx._roundFullText();
  if (ctx.accumulated.trim() && !ctx.accumulated.endsWith('\n\n')) ctx.accumulated += '\n\n';
  document.querySelector('.agent-thread.streaming')?.classList.add('has-bottom');
  ctx.currentToolBubble = null;
  ctx._docFenceOpened = false;
  _startRoundBubble(ctx, document.getElementById('chat-history'));
  if (ctx.spinner && ctx.spinner.element) ctx.spinner.destroy();
  if (ctx.streamingTTS) window.aiTTSManager._streamSentencesSent = 0;
}

function _startRoundBubble(ctx, box) {
  const newWrap = document.createElement('div');
  newWrap.className = 'msg msg-ai msg-continuation streaming';
  const newRole = document.createElement('div');
  newRole.className = 'role';
  const metaS = sessionModule.getSessions().find(s => s.id === ctx.streamSessionId);
  inheritModelRouteState(ctx.holder, ctx.roundHolder, newWrap, metaS?.model || ctx.modelName);
  newRole.textContent = _modelRouteLabel(
    newWrap._requestedModel,
    newWrap._actualModel,
    newWrap._requestedEndpointLabel,
    newWrap._actualEndpointLabel,
    newWrap._requestedEndpointId,
    newWrap._actualEndpointId,
  ) || '';
  _applyModelColor(newRole, newWrap._actualModel);
  newWrap.appendChild(newRole);
  const newBody = document.createElement('div');
  newBody.className = 'body';
  newWrap.appendChild(newBody);
  box.appendChild(newWrap);
  ctx.roundHolder = newWrap;
  ctx.roundText = '';
  ctx._roundSegments = [];
  ctx.roundReplyText = null;
  ctx.roundFinalized = false;
  ctx.terminalFinalResponseRendered = false;
  ctx.roundFinalization = null;
  ctx.isThinking = false;
  ctx._thinkingAnalysisGate.reset();
  ctx._roundDisplayProjector.reset();
  ctx._replyDisplayProjector.reset();
}

export function installRoundHelpers(ctx) {
  ctx._rememberGeneratedImage = function _rememberGeneratedImage(data) {
    const imageUrl = data?.image_url || data?.url || '';
    if (!imageUrl) return;
    const imageKey = String(data.image_id || imageUrl);
    if (ctx._generatedImagesForTurn.some(x => String(x.image_id || x.image_url || x.url) === imageKey || x.image_url === imageUrl || x.url === imageUrl)) return;
    ctx._generatedImagesForTurn.push({ ...data, image_url: imageUrl, url: imageUrl });
  };
  ctx._metricsTargetForTurn = function _metricsTargetForTurn() {
    const _approvalDraft = [ctx.roundHolder, ctx.holder].find(el => el && el.dataset.approvalDraft === '1');
    if (_approvalDraft) return _approvalDraft;
    const visibleRound = (ctx.roundHolder && ctx.roundHolder.style.display !== 'none') ? ctx.roundHolder : null;
    const visibleText = visibleRound ? (visibleRound.querySelector('.body')?.textContent || '').trim() : '';
    if (ctx.lastToolThread && ctx.lastToolThread.isConnected && (!visibleRound || !visibleText || visibleText === 'Done.')) {
      return ctx.lastToolThread;
    }
    return visibleRound || ctx.holder;
  };
  // Typed segments. Thinking after shown answer (or a stage step) seals the segment as rendered and opens a new
  // one below; sealed prose is never re-parsed as thinking.
  ctx._roundFullText = function _roundFullText() {
    return ctx._roundSegments.map(segment => segment.text).join('') + ctx.roundText;
  };
  ctx._sealRoundSegment = function _sealRoundSegment() {
    const holder = ctx.roundHolder;
    if (!holder || !holder.isConnected || holder.style.display === 'none') return false;
    if (!ctx._roundHasAnswerText(ctx.roundText)) return false;
    if (ctx.isThinking) ctx._endLiveThinkingSection({ rich: false });
    else ctx._cancelLiveThinkingWork();
    const content = ctx._ensureStreamLayout(holder.querySelector('.body'));
    if (!content) return false;
    content.style.minHeight = '';
    content._streamRenderer = null;
    content.innerHTML = markdownModule.processWithThinking(markdownModule.squashOutsideCode(
      markdownModule.normalizeThinkingMarkup(_streamDisplayText(ctx.roundText, { final: ctx._docFenceOpened }))));
    if (window.hljs) content.querySelectorAll('pre code').forEach(block => window.hljs.highlightElement(block));
    content.classList.add('stream-sealed');
    ctx._roundSegments.push({ text: ctx.roundText, el: content });
    ctx.roundText = '';
    ctx.roundReplyText = null;
    ctx.isThinking = false;
    ctx._thinkingAnalysisGate.reset();
    ctx._roundDisplayProjector.reset();
    ctx._replyDisplayProjector.reset();
    ctx._liveThinkSection = null;
    ctx._liveThinkContent = null;
    ctx._liveThinkInner = null;
    ctx._liveThinkHeader = null;
    ctx._liveThinkTimerEl = null;
    ctx._liveThinkToggle = null;
    ctx._liveThinkDomId = null;
    ctx._liveThinkTokenCount = 0;
    return true;
  };
  function _keptThinking(text) {
    return markdownModule.extractThinkingBlocks(markdownModule.normalizeThinkingMarkup(text))
      .thinkingBlocks.map(thinking => markdownModule.wrapReasoning(thinking)).join('\n');
  }
  ctx._retractStreamedRound = function _retractStreamedRound(event) {
    const current = ctx.roundHolder || ctx.holder;
    if (event.current) {
      if (!current) return;
      const sealed = !sameProse(ctx._roundFullText(), event.text) && !sameProse(ctx.roundText, event.text)
        ? ctx._roundSegments.find(segment => sameProse(segment.text, event.text))
        : null;
      if (sealed) {
        sealed.text = _keptThinking(sealed.text);
        sealed.el.innerHTML = sealed.text ? markdownModule.processWithThinking(sealed.text) : '';
        return;
      }
      const whole = sameProse(ctx._roundFullText(), event.text);
      if (!whole && !sameProse(ctx.roundText, event.text)) return;
      let kept = _keptThinking(ctx.roundText);
      if (whole && ctx._roundSegments.length) {
        kept = _keptThinking(ctx._roundFullText());
        ctx._roundSegments.forEach(segment => segment.el.remove());
        ctx._roundSegments = [];
      }
      ctx.roundText = kept;
      ctx.roundReplyText = null;
      ctx.roundFinalized = false;
      ctx.roundFinalization = null;
      ctx._roundDisplayProjector.reset();
      ctx._replyDisplayProjector.reset();
      ctx._finalizeRoundRender();
      return;
    }
    ctx._turnRendering.retract(event.text, { pending: !!event.pending, current });
  };
  ctx._maskStreamedRound = function _maskStreamedRound(text) {
    const parsed = markdownModule.extractThinkingBlocks(markdownModule.normalizeThinkingMarkup(ctx._roundFullText()));
    if (parsed.thinkingBlocks.length) {
      text = markdownModule.wrapReasoning(parsed.thinkingBlocks.join('\n\n'), parsed.thinkingTime) + '\n\n' + text;
    }
    ctx._roundSegments.forEach(segment => segment.el.remove());
    ctx._roundSegments = [];
    ctx.roundText = text;
    ctx.roundReplyText = null;
    ctx.roundFinalized = false;
    ctx.roundFinalization = null;
    ctx._roundDisplayProjector.reset();
    ctx._replyDisplayProjector.reset();
    ctx._finalizeRoundRender();
  };
  ctx._roundHasAnswerText = function _roundHasAnswerText(text) {
    const normalized = markdownModule.normalizeThinkingMarkup(text || '');
    if (markdownModule.hasUnclosedThinkTag(normalized)) return false;
    return !!String(markdownModule.extractThinkingBlocks(normalized).content || '').trim();
  };
  ctx._terminalAnswerHtml = function _terminalAnswerHtml(text, body) {
    const expanded = ctx._sourcesExpanded || !!body?.querySelector('.sources-content.expanded');
    return (ctx._sourcesData ? _buildSourcesBox(ctx._sourcesData, ctx._sourcesType, expanded) : '')
      + markdownModule.processWithThinking(markdownModule.squashOutsideCode(markdownModule.normalizeThinkingMarkup(_streamDisplayText(text, { final: ctx._docFenceOpened }))))
      + (ctx._findingsData ? chatRenderer.buildFindingsBox(ctx._findingsData) : '');
  };
  ctx._renderTerminalAnswer = function _renderTerminalAnswer(text, messageId = '', renderOwner, replacementScope, target = null) {
    if (renderOwner && !ctx._turnRendering.accepts({ type: 'final_response', render_owner: renderOwner, replacement_scope: replacementScope })) return false;
    if (!target) {
      ctx._ensureVisibleRoundForDelta();
      const open = ctx.roundHolder?.querySelector('.body');
      if (messageId && replacementScope !== 'turn' && renderOwner !== 'structured' && open && ctx._turnRendering.hasAnswer(open)) openRound(ctx);
    }
    const body = target || ctx.roundHolder?.querySelector('.body');
    if (!body) return false;
    const result = ctx._turnRendering.render({
      body, html: ctx._terminalAnswerHtml(text, body), raw: text, messageId, render_owner: renderOwner, replacement_scope: replacementScope,
      dedupe: !target,
    });
    if (result.changed && window.hljs) body.querySelectorAll('pre code').forEach(block => window.hljs.highlightElement(block));
    if (result.accepted) ctx._turnRendering.settle();
    return result.accepted;
  };
  ctx._replaceLiveTurnWithSavedAssistantMessage = async function _replaceLiveTurnWithSavedAssistantMessage(_attempt = 0) {
    if (!ctx.streamSessionId || !ctx._savedAssistantMessageId) return false;
    if ([ctx.roundHolder, ctx.holder].some(el => el && el.dataset.approvalDraft === '1')) return false;
    const isCurrent = () => (
      sessionModule.getCurrentSessionId() === ctx.streamSessionId
      && _streamGenerations.get(ctx.streamSessionId) === ctx.streamGeneration
      && ctx._streamTurnMarker?.parentNode === ctx.box
    );
    if (!isCurrent()) return false;
    try {
      const res = await fetch(`${chatState.API_BASE}/api/history/${encodeURIComponent(ctx.streamSessionId)}?limit=12`, {
        credentials: 'same-origin',
      });
      if (!res.ok || !isCurrent()) return false;
      const data = await res.json();
      if (!isCurrent()) return false;
      const saved = (Array.isArray(data.history) ? data.history : []).find(msg => (
        msg?.role === 'assistant'
        && String(msg.metadata?._db_id || '') === ctx._savedAssistantMessageId
      ));
      if (!saved && _attempt < 4) {
        await new Promise(resolve => setTimeout(resolve, 100 * (_attempt + 1)));
        return ctx._replaceLiveTurnWithSavedAssistantMessage(_attempt + 1);
      }
      if (!saved || !String(saved.content || '').trim()) return false;
      const scrollSnapshot = uiModule.captureHistoryScroll?.();
      const rendered = ctx._renderTerminalAnswer(saved.content, ctx._savedAssistantMessageId, saved.metadata?.render_owner,
        saved.metadata?.replacement_scope, ctx._turnRendering.savedAnswerBody(saved));
      uiModule.restoreHistoryScroll?.(scrollSnapshot);
      if (rendered) ctx._streamTurnMarker.remove();
      return rendered;
    } catch (err) {
      console.warn('Failed to reconcile saved assistant answer:', err);
      return false;
    }
  };
  ctx._ensureStreamLayout = function _ensureStreamLayout(body) {
    if (!body) return body;
    var contentDiv = body.querySelector('.stream-content:not(.stream-sealed)');
    if (!contentDiv) {
      contentDiv = document.createElement('div');
      contentDiv.className = 'stream-content';
      body.appendChild(contentDiv);
    }
    return contentDiv;
  };
  ctx._ensureVisibleRoundForDelta = function _ensureVisibleRoundForDelta() {
    if (!ctx.roundHolder || ctx.roundHolder.style.display !== 'none') return;
    if (sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId() !== ctx.streamSessionId) return;
    const box = document.getElementById('chat-history');
    if (!box) {
      ctx.roundHolder.style.display = '';
      return;
    }
    _startRoundBubble(ctx, box);
    if (ctx.lastToolThread && ctx.lastToolThread.isConnected) ctx.lastToolThread.classList.add('has-bottom');
    ctx._docFenceOpened = false;
  };
  ctx._finishProcessingWhenVisible = function _finishProcessingWhenVisible(content) {
    if (content && (content.textContent.trim() || content.querySelector('img, svg, canvas'))
        && ctx.spinner && ctx.spinner.element) ctx.spinner.destroy();
  };
}

export function initRoundState(ctx) {
  ctx.buffer = '';
  ctx.metrics = null;
  ctx.isThinking = false;
  ctx.thinkingStartTime = null;
  ctx.streamingTTS = !!(window.aiTTSManager && window.aiTTSManager.autoPlay && window.aiTTSManager.available);
  if (ctx.streamingTTS) window.aiTTSManager.streamingStart();
  ctx.roundHolder = ctx.holder;
  ctx.roundText = '';
  ctx._nextPart = false;
  ctx._roundSegments = [];
  ctx.roundReplyText = null;
  ctx.currentToolBubble = null;
  ctx._streamDraftCards = [];
  ctx._streamPlanCards = [];
  ctx._streamPlanChanges = [];
  ctx.lastToolThread = null;
  let finishEditorButton = null;
  ctx.clearFinishEditorButton = () => {
    finishEditorButton?.remove();
    finishEditorButton = null;
  };
  ctx.offerFinishEditorTurn = () => {
    if (finishEditorButton || !ctx.lastToolThread || !_streamRunIds.get(ctx.streamSessionId)) return;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'continue-btn resume-btn agent-finish-editor';
    button.textContent = 'Finish with these';
    button.title = 'Stop generating after the completed document work; keep the saved edits and suggestions';
    button.addEventListener('click', async () => {
      const runId = _streamRunIds.get(ctx.streamSessionId);
      if (!runId) return;
      button.disabled = true;
      button.textContent = 'Finishing…';
      try {
        const response = await fetch(`${chatState.API_BASE}/api/chat/finish/${encodeURIComponent(ctx.streamSessionId)}`, {
          method: 'POST', credentials: 'same-origin',
          headers: { 'X-Outis-Run-Id': runId },
        });
        const result = await response.json();
        if (!response.ok || !result.accepted) throw new Error('The run has already finished or changed');
      } catch (error) {
        button.disabled = false;
        button.textContent = 'Finish with these';
        uiModule?.showError?.(error.message || 'Could not finish this run');
      }
    });
    ctx.lastToolThread.appendChild(button);
    finishEditorButton = button;
  };
  ctx.roundFinalized = false;
  ctx.terminalFinalResponseRendered = false;
  ctx.roundFinalization = null;
  ctx.lastContentRoundHolder = null;
  ctx._sourcesHtml = '';
  ctx._sourcesExpanded = false;
  ctx._sourcesData = null;
  ctx._sourcesType = '';
  ctx._findingsData = null;
  ctx._generatedImagesForTurn = [];
  ctx._savedAssistantMessageId = '';
  ctx._turnRendering = createTurnRendering({ root: ctx.box, start: ctx._streamTurnMarker });
  ctx._settleTurnRendering = () => { ctx._turnRendering.restorePending(); ctx._turnRendering.settle(); };
  ctx._renderStream = ({ knownNormal = false, displayText = null, replyText = null } = {}) => {
    if (
      sessionModule.getCurrentSessionId
      && sessionModule.getCurrentSessionId() !== ctx.streamSessionId
    ) return;
    if (!ctx.roundHolder || !ctx.roundHolder.isConnected) return;
    let dt = displayText === null
      ? (knownNormal
          ? ctx._roundDisplayProjector.current()
          : markdownModule.normalizeThinkingMarkup(_streamDisplayText(ctx.roundText)))
      : String(displayText);
    const bodyEl = ctx.roundHolder.querySelector('.body');
    const contentEl = ctx._ensureStreamLayout(bodyEl);
    if (ctx._suppressThinkingForPersona()) {
      const visiblePersonaText = ctx._visiblePersonaReplyText(dt);
      if (!visiblePersonaText.trim()) {
        contentEl.textContent = '';
        uiModule.scrollHistory();
        return;
      }
      const renderer = contentEl._streamRenderer ||
        (contentEl._streamRenderer = createStreamRenderer(contentEl, {
          render: (t) => markdownModule.mdToHtml(markdownModule.squashOutsideCode(t)),
          hljs: window.hljs,
        }));
      renderer.update(visiblePersonaText);
      ctx._finishProcessingWhenVisible(contentEl);
      uiModule.scrollHistory();
      return;
    }

    let liveReply = contentEl.querySelector('.live-reply-content');
    if (liveReply) {
      let replyTrimmed = replyText === null ? '' : String(replyText);
      if (replyText === null) {
        const dt = markdownModule.normalizeThinkingMarkup(_streamDisplayText(ctx.roundText));
        const closedThinkReply = ctx._replyAfterClosedThinking(dt);
        replyTrimmed = (closedThinkReply || markdownModule.extractThinkingBlocks(dt).content || '').trim();
        if (replyTrimmed) replyTrimmed = replyTrimmed.trimEnd() + ((String(ctx.roundText || '').match(/[ \t\n]+$/) || [''])[0]);
      }
      if (replyText === null) {
        ctx.roundReplyText = replyTrimmed;
        ctx._replyDisplayProjector.reset();
        replyTrimmed = ctx._replyDisplayProjector.append(replyTrimmed, ctx.roundReplyText);
      }
      if (replyTrimmed) {
        const r = liveReply._streamRenderer ||
          (liveReply._streamRenderer = createStreamRenderer(liveReply, {
            render: (t) => markdownModule.mdToHtml(markdownModule.squashOutsideCode(t)),
            hljs: window.hljs,
          }));
        r.update(replyTrimmed);
        ctx._finishProcessingWhenVisible(liveReply);
      }
      uiModule.scrollHistory();
      return;
    }

    // Known-normal path skips full-round normalization (would be O(N^2)). unclosed <think>: show indicator
    if (!knownNormal && markdownModule.hasUnclosedThinkTag && markdownModule.hasUnclosedThinkTag(dt)) {
      const thinkStart = markdownModule.thinkOpenerIndex(dt);
      const thinkContent = dt.substring(Math.max(thinkStart, 0))
        .replace(/<(?:think(?:ing)?|thought)(?:\s+[^>]*)?>|<\|channel>thought\s*\n?/i, '')
        .replace(/<channel\|>/gi, '')
        .trim();
      const lines = thinkContent.split('\n').length;
      contentEl.innerHTML =
        '<div class="thinking-section"><div class="thinking-header"><div class="thinking-header-left">Thinking' +
        (lines > 1 ? ` (${lines} lines)` : '') + '</div></div></div>';
      ctx._finishProcessingWhenVisible(contentEl);
      uiModule.scrollHistory();
      return;
    }

    if (ctx._docFenceOpened && !dt.trim()) {
      _showDocumentWritingStatus(contentEl);
      ctx._finishProcessingWhenVisible(contentEl);
      uiModule.scrollHistory();
      return;
    }
    const renderer = contentEl._streamRenderer ||
      (contentEl._streamRenderer = createStreamRenderer(contentEl, {
        render: (t) => markdownModule.processWithThinking(markdownModule.squashOutsideCode(t)),
        hljs: window.hljs,
      }));
    renderer.update(dt);
    ctx._finishProcessingWhenVisible(contentEl);
    uiModule.scrollHistory();
  };
}
