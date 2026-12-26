import { chatState } from '../chatState.js';

export function initTurnLocals(ctx) {
  ctx.accumulated = '';
  ctx._thinkOpen = false;
  ctx.holder = null;
  ctx.finalMeta = null;
  ctx._canonicalTerminalSaved = false;
  ctx._streamSawDone = false;
  ctx.spinner = null;
  ctx.timedOut = false;
  ctx.preparingTimedOut = false;
  let processingProbeTimer = null;
  let processingProbeAbort = null;
  ctx._renderStream = () => {};
  ctx._finalizeRoundRender = () => {};
  ctx._settleTurnRendering = () => {};
  ctx._finalizeInterruptedView = () => null;
  ctx._cancelThinkingTimer = () => {};
  ctx._removeThinkingSpinner = () => {};
  ctx._flushLiveThinking = () => '';
  ctx._cancelLiveThinkingWork = () => {};
  ctx._closeOpenThinkingMarkup = () => {};
  ctx._endThinkingOnTerminalPath = () => {};
  ctx.timeoutId = null;
  ctx.responseTimeoutCleared = false;
  ctx.clearResponseTimeout = () => {};
  ctx.bumpResponseTimeout = () => {};
  let firstTokenWaitTimers = [];
  let _ttftDisplayTimer = null;
  ctx._clientTtftSeconds = null;
  ctx._editorProgress = null;
  const _ttftLabel = (elapsed) => {
    if (ctx._editorProgress) {
      const proposed = Number(ctx._editorProgress.proposed) || 0;
      return `${proposed > 0 ? `${proposed} proposed` : 'Reviewing'} · ${elapsed.toFixed(1)}s`;
    }
    return '';
  };
  ctx._startTtftDisplay = () => {
    if (_ttftDisplayTimer) clearInterval(_ttftDisplayTimer);
    const update = () => {
      if (!ctx.spinner || !ctx.spinner.element || (ctx._clientTtftSeconds != null && !ctx._editorProgress)) return;
      ctx.spinner.updateMessage(_ttftLabel((performance.now() - ctx._ttftStartedAt) / 1000));
    };
    update();
    _ttftDisplayTimer = setInterval(update, 100);
  };
  ctx._stopTtftDisplay = () => {
    if (_ttftDisplayTimer) clearInterval(_ttftDisplayTimer);
    _ttftDisplayTimer = null;
  };
  ctx.clearFirstTokenWaitTimers = () => {
    firstTokenWaitTimers.forEach(t => { try { clearTimeout(t); } catch (_) {} });
    firstTokenWaitTimers = [];
  };
  ctx.clearProcessingProbe = () => {
    if (processingProbeTimer) {
      clearTimeout(processingProbeTimer);
      processingProbeTimer = null;
    }
    if (processingProbeAbort) {
      try { processingProbeAbort.abort(); } catch (_) {}
      processingProbeAbort = null;
    }
  };

  chatState.currentAccumulated = '';
  chatState.currentHolder = null;
  
  ctx.abortCtrl = null;
  ctx.streamingTTS = false;
}
