import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../sessions.js';
import turnStatus from '../turnStatus.js';
import markdownModule from '../../ui/widgets/markdown.js';
import { createIncrementalDisplayProjector, createLiveThinkingThrottle, createThinkingAnalysisGate, stripLiveThinkingTags } from '../liveThinkingThrottle.js';
import { chatState } from '../chatState.js';
import { _streamDisplayText } from './support.js';
import { _activeStreams } from '../streamRegistry.js';

export function installThinking(ctx) {
  function _thinkingLabel() {
    if (!ctx._lastToolName) {
      return 'Thinking';
    }
    const lower = ctx._lastToolName.toLowerCase();
    if (ctx._toolLabels[lower]) return ctx._toolLabels[lower];
    for (const [key, label] of Object.entries(ctx._toolLabels)) {
      if (lower.includes(key) || key.includes(lower)) return label;
    }
    return 'Thinking';
  }
  function _showThinkingSpinner(label) {
    if (sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId() !== ctx.streamSessionId) return;
    const chatBox = document.getElementById('chat-history');
    if (!chatBox) return;
    if (ctx._thinkingSpinnerEl) return;
    ctx._thinkingSpinnerEl = turnStatus.relay(ctx.streamSessionId);
  }
  ctx._replaceThinkingSpinner = function _replaceThinkingSpinner(label) {
    ctx._removeThinkingSpinner();
    _showThinkingSpinner(label);
  };
  ctx._scheduleToolWaitSpinner = function _scheduleToolWaitSpinner() {
    if (ctx._toolPauseTimer) clearTimeout(ctx._toolPauseTimer);
    ctx._toolPauseTimer = setTimeout(() => {
      const active = _activeStreams.get(ctx.streamSessionId);
      const isVisible = !(sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId() !== ctx.streamSessionId);
      ctx._toolPauseTimer = null;
      if (active?.abortCtrl === ctx.abortCtrl && !ctx.abortCtrl?.signal?.aborted
          && !ctx._streamSawDone && isVisible && !ctx._thinkingSpinnerEl) {
        _showThinkingSpinner(_thinkingLabel());
      }
    }, 400);
  };
  function _estimateThinkingTokens(text) {
    const clean = (text || '').trim();
    if (!clean) return 0;
    return Math.max(1, Math.ceil(clean.length / 4));
  }
  ctx._formatThinkStats = function _formatThinkStats(seconds, tokenCount) {
    const time = seconds ? seconds + 's' : '';
    const tokens = tokenCount ? tokenCount + ' tok' : '';
    return time && tokens ? time + ' · ' + tokens : (time || tokens);
  };
  function _stripThinkingWrappers(text) {
    return text
      .replace(/<\|channel>thought\s*\n?/gi, '')
      .replace(/<\|channel>response\s*\n?/gi, '')
      .replace(/<channel\|>/gi, '')
      .replace(/^\s*Thinking(?:\s+Process)?:\s*/i, '');
  }
  // Thinking open: strip all think tags; don't slice first pair (false-close keeps state, would pin "The").
  function _liveThinkingText(text) {
    const normalized = markdownModule.normalizeThinkingMarkup(_streamDisplayText(text || ''));
    return _stripThinkingWrappers(stripLiveThinkingTags(normalized));
  }
  ctx._closedThinkingText = function _closedThinkingText(text) {
    const normalized = markdownModule.normalizeThinkingMarkup(_streamDisplayText(text || ''));
    const blocks = markdownModule.extractThinkingBlocks
      ? markdownModule.extractThinkingBlocks(normalized)?.thinkingBlocks
      : null;
    if (blocks?.length) return _stripThinkingWrappers(blocks.join('\n\n'));
    return _liveThinkingText(text);
  };
  function _commitLiveThinkingText(text) {
    ctx._liveThinkLatestText = String(text ?? '');
    ctx._liveThinkTokenCount = _estimateThinkingTokens(ctx._liveThinkLatestText);
    const target = ctx._liveThinkInner;
    if (!target || !target.isConnected) return;
    const thinkBox = target.closest('.thinking-content');
    const nearBottom = !thinkBox || thinkBox.scrollHeight - thinkBox.clientHeight - thinkBox.scrollTop < 80;
    target.style.whiteSpace = 'pre-wrap';
    target.textContent = ctx._liveThinkLatestText;
    if (thinkBox && nearBottom) thinkBox.scrollTop = thinkBox.scrollHeight;
    uiModule.scrollHistory();
  }
  function _ensureLiveThinkingThrottle() {
    if (!ctx._liveThinkRenderThrottle) {
      ctx._liveThinkRenderThrottle = createLiveThinkingThrottle(_commitLiveThinkingText, {
        prepare: ({ text, prepared }) => prepared ? String(text ?? '') : _liveThinkingText(text),
      });
    }
    return ctx._liveThinkRenderThrottle;
  }
  ctx._stopLiveThinkTimer = function _stopLiveThinkTimer() {
    if (ctx._liveThinkTimerId !== null) clearInterval(ctx._liveThinkTimerId);
    ctx._liveThinkTimerId = null;
  };
  function _startLiveThinkTimer() {
    if (ctx._liveThinkTimerId !== null || !ctx._liveThinkTimerEl) return;
    ctx._liveThinkReducedMotion = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    const cadence = ctx._liveThinkReducedMotion ? 1000 : 250;
    ctx._liveThinkTimerId = setInterval(() => {
      if (!ctx._liveThinkTimerEl || !ctx._liveThinkTimerEl.isConnected) {
        ctx._stopLiveThinkTimer();
        return;
      }
      const elapsed = (Date.now() - ctx.thinkingStartTime) / 1000;
      const seconds = elapsed.toFixed(ctx._liveThinkReducedMotion ? 0 : 1);
      ctx._liveThinkTimerEl.textContent = ctx._formatThinkStats(seconds, ctx._liveThinkTokenCount);
    }, cadence);
  }
  ctx._queueLiveThinking = function _queueLiveThinking(text, prepared = false) {
    _ensureLiveThinkingThrottle().update({ text, prepared });
    _startLiveThinkTimer();
  };
  ctx._removeLiveThinkingSpinner = function _removeLiveThinkingSpinner() {
    const liveSpinner = ctx._liveThinkSpinner;
    ctx._liveThinkSpinner = null;
    if (liveSpinner) {
      const wrapper = liveSpinner.element;
      try { liveSpinner.destroy(); } catch (_) {}
      wrapper?.remove?.();
    }
    if (ctx._liveThinkSpinnerSlot) {
      ctx._liveThinkSpinnerSlot.replaceChildren();
      ctx._liveThinkSpinnerSlot = null;
    }
  };
  ctx._finalizeLiveThinking = function _finalizeLiveThinking(text, rich = true) {
    const finalText = ctx._flushLiveThinking({ text, rich });
    ctx._cancelLiveThinkingWork();
    return finalText;
  };
  ctx._endLiveThinkingSection = function _endLiveThinkingSection({ rich = true } = {}) {
    ctx.isThinking = false;
    ctx._finalizeLiveThinking(ctx._closedThinkingText(ctx.roundText), rich);
    const elapsed = ctx.thinkingStartTime ? ((Date.now() - ctx.thinkingStartTime) / 1000).toFixed(1) : null;
    if (ctx._liveThinkHeader) ctx._liveThinkHeader.textContent = 'View thinking process';
    if (ctx._liveThinkTimerEl) ctx._liveThinkTimerEl.textContent = elapsed ? ctx._formatThinkStats(elapsed, ctx._liveThinkTokenCount) : '';
    ctx._removeLiveThinkingSpinner();
  };
  ctx._finishLiveThinkingTransition = function _finishLiveThinkingTransition() {
    if (!ctx.isThinking) return;
    ctx.isThinking = false;
    const closedText = ctx._closedThinkingText(ctx.roundText);
    const thinkTextLen = closedText.trim().length;
    ctx._finalizeLiveThinking(closedText, thinkTextLen > 0);

    if (!thinkTextLen && ctx._liveThinkSection) {
      ctx._liveThinkSection.remove();
      ctx._liveThinkSection = null;
      ctx._liveThinkContent = null;
      ctx._liveThinkInner = null;
      ctx._liveThinkHeader = null;
      ctx._liveThinkSpinnerSlot = null;
      ctx._liveThinkTimerEl = null;
      ctx._liveThinkTokenCount = 0;
      ctx._liveThinkToggle = null;
      ctx._liveThinkDomId = null;
      ctx._renderStream({ knownNormal: true, displayText: ctx._roundDisplayProjector.current() });
      return;
    }

    const elapsed = ctx.thinkingStartTime ? ((Date.now() - ctx.thinkingStartTime) / 1000).toFixed(1) : null;
    if (elapsed) {
      ctx.accumulated = markdownModule.stampThinkingTime(ctx.accumulated, elapsed);
      ctx.roundText = markdownModule.stampThinkingTime(ctx.roundText, elapsed);
    }
    if (ctx._liveThinkHeader) ctx._liveThinkHeader.textContent = 'View thinking process';
    ctx._removeLiveThinkingSpinner();
    if (ctx._liveThinkTimerEl && elapsed) {
      ctx._liveThinkTimerEl.textContent = ctx._formatThinkStats(elapsed, ctx._liveThinkTokenCount);
      ctx._liveThinkTimerEl.style.marginLeft = 'auto';
      ctx._liveThinkTimerEl.style.marginRight = '5px';
      const headerRow = ctx._liveThinkTimerEl.closest('.thinking-header');
      if (headerRow) {
        if (ctx._liveThinkToggle && ctx._liveThinkToggle.parentElement === headerRow) headerRow.insertBefore(ctx._liveThinkTimerEl, ctx._liveThinkToggle);
        else headerRow.appendChild(ctx._liveThinkTimerEl);
      }
    }

    const thinkingId = 'think-' + Date.now();
    const liveHeader = ctx._liveThinkSection && ctx._liveThinkSection.querySelector('.thinking-header');
    if (liveHeader) liveHeader.dataset.thinkingId = thinkingId;
    if (ctx._liveThinkContent) ctx._liveThinkContent.id = thinkingId;
    if (ctx._liveThinkToggle) ctx._liveThinkToggle.id = thinkingId + '-toggle';

    const streamElement = ctx._liveThinkSection ? ctx._liveThinkSection.parentElement : ctx._ensureStreamLayout(ctx.roundHolder.querySelector('.body'));
    const replyHost = streamElement || ctx.roundHolder.querySelector('.body');
    if (replyHost && !replyHost.querySelector('.live-reply-content')) {
      const replyElement = document.createElement('div');
      replyElement.className = 'live-reply-content';
      replyHost.appendChild(replyElement);
    }
    ctx._renderStream();
  };
  ctx._replyAfterClosedThinking = function _replyAfterClosedThinking(text) {
    text = markdownModule.maskCodeThinkTags(markdownModule.normalizeThinkingMarkup(text || ''));
    const closeRe = /<\/(?:think(?:ing)?|thought)>|<channel\|>/gi;
    let match = null;
    let last = null;
    while ((match = closeRe.exec(text || '')) !== null) last = match;
    if (!last) return '';
    return markdownModule.unmaskCodeThinkTags(text.slice(last.index + last[0].length)).trimStart();
  };
  ctx._suppressThinkingForPersona = function _suppressThinkingForPersona() {
    return false;
  };
  ctx._visiblePersonaReplyText = function _visiblePersonaReplyText(text) {
    const normalized = markdownModule.normalizeThinkingMarkup(text || '');
    const extracted = markdownModule.extractThinkingBlocks(normalized);
    if (extracted && typeof extracted.content === 'string') return extracted.content.trimStart();
    return normalized;
  };
  ctx._isDirectEmailListingPrompt = function _isDirectEmailListingPrompt(text) {
    const q = String(text || '').toLowerCase();
    if (/\b(summarize|summarise|summary|tldr|recap|rundown|brief|how many|count|number of|total|urgent|important|priority|spam|junk|phishing|unsubscribe)\b/i.test(q)) {
      return false;
    }
    return /\b(show|list|display|view)\b.{0,50}\b(my\s+)?(inbox|emails?|mail|messages)\b/i.test(q)
      || /\b(what'?s|what is|what are|check)\b.{0,30}\b(my\s+)?(inbox|emails?|mail|messages)\b/i.test(q)
      || /\b(latest|newest|recent|last\s+\d+)\s+(emails?|messages|mail)\b/i.test(q)
      || /\b(emails?|messages|mail)\s+(from\s+)?(today|yesterday|last\s+week|last\s+month|last\s+year)\b/i.test(q);
  };
  ctx._isIntermediateEmailListDump = function _isIntermediateEmailListDump(text) {
    const s = String(text || '').trim();
    return /^Here (?:are your emails|is your latest email)\b/i.test(s)
      || /^Latest emails? with attachments\b/i.test(s);
  };
}

export function initThinkingState(ctx) {
  ctx.esc = uiModule.esc;
  ctx._thinkingSpinnerEl = null;
  ctx._removeThinkingSpinner = () => {
    const r = ctx._thinkingSpinnerEl;
    if (r) r.destroy();
    ctx._thinkingSpinnerEl = null;
  };
  ctx._lastToolName = '';
  ctx._toolLabels = {
    'web_search': 'Searching',
    'bash': 'Running',
    'python': 'Running',
    'read_document': 'Reading',
    'edit_file': 'Editing',
    'read_file': 'Reading',
    'write_file': 'Writing',
    'create_document': 'Writing',
    'edit_document': 'Editing',
    'update_document': 'Rewriting',
    'suggest_document': 'Reviewing',
    'list_files': 'Browsing',
    'image_gen': 'Generating',
    'generate_image': 'Generating',
    'manage_memory': 'Remembering',
    'save_memory': 'Remembering',
    'search_memory': 'Recalling',
    'manage_session': 'Organizing',
    'deep_research': 'Researching',
    'manage_models': 'Browsing',
    'ui_control': 'Adjusting',
    'mcp__email__list_emails': 'Checking email',
    'mcp__email__read_email': 'Reading email',
    'mcp__email__search_emails': 'Searching email',
    'list_emails': 'Checking email',
    'read_email': 'Reading email',
    'search_emails': 'Searching email',
  };
  // Waiting feedback only between tool rounds, never from text pause.
  ctx._toolPauseTimer = null;
  ctx._cancelThinkingTimer = () => {
    if (ctx._toolPauseTimer) { clearTimeout(ctx._toolPauseTimer); ctx._toolPauseTimer = null; }
  };
  ctx._docFenceOpened = false;
  ctx._thinkingAnalysisGate = createThinkingAnalysisGate();
  ctx._roundDisplayProjector = createIncrementalDisplayProjector(_streamDisplayText);
  ctx._replyDisplayProjector = createIncrementalDisplayProjector(_streamDisplayText);
  ctx._liveThinkSection = null;
  ctx._liveThinkContent = null;
  ctx._liveThinkInner = null;
  ctx._liveThinkHeader = null;
  ctx._liveThinkSpinnerSlot = null;
  ctx._liveThinkTimerEl = null;
  ctx._liveThinkSpinner = null;
  ctx._liveThinkTokenCount = 0;
  ctx._liveThinkToggle = null;
  ctx._liveThinkDomId = null;
  ctx._liveThinkRenderThrottle = null;
  ctx._liveThinkLatestText = '';
  ctx._liveThinkTimerId = null;
  ctx._liveThinkReducedMotion = false;
  ctx._flushLiveThinking = ({ text = null, rich = false } = {}) => {
    if (text !== null) ctx._queueLiveThinking(text, true);
    if (ctx._liveThinkRenderThrottle) ctx._liveThinkRenderThrottle.flush();
    if (rich && ctx._liveThinkInner && ctx._liveThinkInner.isConnected) {
      ctx._liveThinkInner.style.whiteSpace = '';
      ctx._liveThinkInner.innerHTML = markdownModule.mdToHtml(ctx._liveThinkLatestText);
    }
    return ctx._liveThinkLatestText;
  };
  ctx._cancelLiveThinkingWork = () => {
    if (ctx._liveThinkRenderThrottle) ctx._liveThinkRenderThrottle.cancel();
    ctx._liveThinkRenderThrottle = null;
    ctx._stopLiveThinkTimer();
    ctx._removeLiveThinkingSpinner();
  };
  ctx._closeOpenThinkingMarkup = (isBackground) => {
    if (!ctx._thinkOpen) return;
    ctx.accumulated += '</think>';
    ctx.roundText += '</think>';
    if (!isBackground) chatState.currentAccumulated = ctx.accumulated;
    ctx._thinkOpen = false;
  };
  // Terminal finalize for catch path (can't see block-scoped helpers).
  ctx._endThinkingOnTerminalPath = ({ rich = true } = {}) => {
    if (ctx.isThinking) {
      ctx.isThinking = false;
      ctx._finalizeLiveThinking(ctx._closedThinkingText(ctx.roundText), rich);
    } else {
      ctx._cancelLiveThinkingWork();
    }
  };
  ctx._finalizeRoundRender = () => {
    if (ctx.roundFinalized) return ctx.roundFinalization;
    const terminalHolder = ctx.roundHolder || ctx.holder;
    const dt = markdownModule.normalizeThinkingMarkup(_streamDisplayText(ctx.roundText));
    if (!dt.trim() && ctx._roundSegments.length && terminalHolder === ctx.roundHolder) {
      ctx.roundFinalized = true;
      ctx.lastContentRoundHolder = terminalHolder;
      ctx.roundFinalization = { rendered: true, holder: terminalHolder, hasContent: true };
      return ctx.roundFinalization;
    }
    if (!dt.trim()) {
      terminalHolder.style.display = 'none';
      ctx.roundFinalized = true;
      ctx.roundFinalization = { rendered: true, holder: terminalHolder, hasContent: false };
      return ctx.roundFinalization;
    }
    const body = terminalHolder.querySelector('.body');
    const content = ctx._ensureStreamLayout(body);
    content.style.minHeight = '';
    content.innerHTML = markdownModule.processWithThinking(markdownModule.squashOutsideCode(dt));
    if (window.hljs) terminalHolder.querySelectorAll('pre code').forEach((block) => window.hljs.highlightElement(block));
    ctx.roundFinalized = true;
    ctx.lastContentRoundHolder = terminalHolder;
    ctx.roundFinalization = { rendered: true, holder: terminalHolder, hasContent: true };
    return ctx.roundFinalization;
  };
  ctx._finalizeInterruptedView = () => {
    ctx._closeOpenThinkingMarkup(false);
    ctx._endThinkingOnTerminalPath({ rich: false });
    const finalization = ctx._finalizeRoundRender();
    return {
      rendered: !!finalization?.rendered,
      holder: finalization?.hasContent
        ? finalization.holder
        : (ctx.lastContentRoundHolder || finalization?.holder || ctx.roundHolder || ctx.holder),
      raw: ctx.accumulated,
    };
  };
}
