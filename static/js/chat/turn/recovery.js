import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule, { PREPARING_WAIT_MAX_MS } from '../sessions.js';
import chatRenderer from '../renderer.js?v=20261027b9';
import turnStatus from '../turnStatus.js';
import { lastChatMatch } from '../tail.js';
import { typewriterInto } from '../../ui/widgets/typewriterInto.js';
import { isRecoverableStreamError } from '../streamErrors.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { chatState } from '../chatState.js';
import { createMsgFooter, stopToolClock } from './support.js';
import { _backgroundStreams, _pendingRunStops, _streamGenerations, _terminalSavedStreams } from '../streamRegistry.js';
import { _renderCancelledBubble, _tryAutoRecover } from '../streamControl.js';

export function handleTurnError(ctx, err) {
  if (err && err.terminalStreamError && _streamGenerations.get(ctx.streamSessionId) === ctx.streamGeneration
      && !(ctx.abortCtrl && ctx.abortCtrl.signal.aborted)) {
    turnStatus.end(ctx.streamSessionId, 'error');
  }
  const _pendingCatchKey = ctx.streamSessionId + ':' + ctx.streamGeneration;
  if (
    _pendingRunStops.has(_pendingCatchKey)
    && ctx.abortCtrl
    && !ctx.abortCtrl.signal.aborted
  ) {
    _pendingRunStops.delete(_pendingCatchKey);
    ctx.abortCtrl._reason = 'user-stop';
    ctx.abortCtrl.abort();
  }
  const _isBgCatch = (sessionModule.getCurrentSessionId() !== ctx.streamSessionId) || _backgroundStreams.has(ctx.streamSessionId);
  let _catchTerminalView = null;
  ctx._closeOpenThinkingMarkup(_isBgCatch);
  if (_isBgCatch) {
    ctx._cancelLiveThinkingWork();

    const bgTerminal = _backgroundStreams.get(ctx.streamSessionId);
    if (bgTerminal && _terminalSavedStreams.has(ctx.streamSessionId)) {
      bgTerminal.status = 'completed';
      if (sessionModule && sessionModule.clearStreaming) {
        sessionModule.clearStreaming(ctx.streamSessionId);
      }
    }
  } else if (ctx.accumulated) {
    _catchTerminalView = ctx._finalizeInterruptedView();
  } else {
    ctx._endThinkingOnTerminalPath({ rich: false });
  }
  const _catchViewHolder = _catchTerminalView?.holder || ctx.holder;

  if (_isBgCatch) {
    var bgErr = _backgroundStreams.get(ctx.streamSessionId);
    if (ctx.abortCtrl && ctx.abortCtrl._reason === 'detach') {
      if (bgErr && bgErr.status !== 'completed') bgErr.status = 'running';
    } else if (bgErr && (
      bgErr.status === 'completed' || _terminalSavedStreams.has(ctx.streamSessionId)
    )) {
      bgErr.status = 'completed';
      if (sessionModule && sessionModule.clearStreaming) {
        sessionModule.clearStreaming(ctx.streamSessionId);
      }
    } else if (bgErr) {
      console.error('Background stream error:', err);
      bgErr.status = 'error';
      if (sessionModule && sessionModule.clearStreaming) {
        sessionModule.clearStreaming(ctx.streamSessionId);
      }
    }
  }
  if (!_isBgCatch) {
    if (ctx.spinner && ctx.spinner.element) ctx.spinner.destroy();
    ctx._cancelThinkingTimer();
    ctx._removeThinkingSpinner();
    document.querySelectorAll('#chat-history .agent-thread.streaming').forEach(t => t.classList.remove('streaming'));

    if (ctx.streamingTTS && window.aiTTSManager) window.aiTTSManager.stop();

    if (ctx.abortCtrl && ctx.abortCtrl.signal.aborted) {
      const abortReason = ctx.abortCtrl._reason || '';
      if (ctx.timedOut || abortReason === 'timeout') {
        const timeoutMsg = ctx.preparingTimedOut
          ? `Turn still preparing after ${Math.round(PREPARING_WAIT_MAX_MS / 60000)} min. Try again.`
          : ctx.isAgent
          ? 'Agent response timed out. Try again, switch to a faster model, or reduce tool usage.'
          : 'Response timed out. Try again.';

        if (ctx.holder && !ctx.accumulated) {
          ctx.holder.querySelector('.body').innerHTML =
            `<div style="color: var(--color-error); font-style: italic; padding: 4px 0;">[${timeoutMsg}]</div>`;
        } else if (_catchViewHolder && ctx.accumulated) {
          const timeoutNote = document.createElement('div');
          timeoutNote.className = 'stopped-indicator';
          timeoutNote.innerHTML =
            `<span style="color: var(--color-error);">[${timeoutMsg}]</span>`;
          _catchViewHolder.querySelector('.body').appendChild(timeoutNote);
        }
        if (chatState.currentAbort === ctx.abortCtrl) chatState.currentAbort = null;
        return;
      }

      if (abortReason === 'offline') {
        const offlineMsg = 'Endpoint offline — switch model or try again.';
        if (ctx.holder && !ctx.accumulated) {
          ctx.holder.querySelector('.body').innerHTML =
            `<div style="color: var(--color-error); font-style: italic; padding: 4px 0;">[${offlineMsg}]</div>`;
        } else if (_catchViewHolder && ctx.accumulated) {
          const offlineNote = document.createElement('div');
          offlineNote.className = 'stopped-indicator';
          offlineNote.innerHTML =
            `<span style="color: var(--color-error);">[${offlineMsg}]</span>`;
          _catchViewHolder.querySelector('.body').appendChild(offlineNote);
        }
        if (chatState.currentAbort === ctx.abortCtrl) chatState.currentAbort = null;
        return;
      }

      if (abortReason === 'recovery') {
        const recoveryMsg = 'Streaming was interrupted after the tab went inactive. Partial output was preserved.';
        if (ctx.holder && !ctx.accumulated) {
          ctx.holder.querySelector('.body').innerHTML =
            `<div style="color: var(--color-error); font-style: italic; padding: 4px 0;">[${recoveryMsg}]</div>`;
        } else if (_catchViewHolder && ctx.accumulated) {
          const recoveryNote = document.createElement('div');
          recoveryNote.className = 'stopped-indicator';
          recoveryNote.innerHTML =
            `<span style="color: var(--color-error);">[${recoveryMsg}]</span>`;
          _catchViewHolder.querySelector('.body').appendChild(recoveryNote);
        }
        if (chatState.currentAbort === ctx.abortCtrl) chatState.currentAbort = null;
        return;
      }

      if (abortReason === 'stale-local') {
        const staleMsg = 'Stream connection ended. Composer unlocked; send again if needed.';
        if (ctx.holder && !ctx.accumulated) {
          ctx.holder.querySelector('.body').innerHTML =
            `<div style="opacity:max(0.7, var(--dim-min));font-style:italic;padding:4px 0;">[${staleMsg}]</div>`;
        } else if (_catchViewHolder && ctx.accumulated) {
          const staleNote = document.createElement('div');
          staleNote.className = 'stopped-indicator';
          staleNote.innerHTML = `<span style="opacity:max(0.7, var(--dim-min));">[${staleMsg}]</span>`;
          _catchViewHolder.querySelector('.body').appendChild(staleNote);
        }
        if (chatState.currentAbort === ctx.abortCtrl) chatState.currentAbort = null;
        return;
      }

      if (ctx.holder && !ctx.accumulated) {
        _renderCancelledBubble(ctx.holder);
      }

      if (_catchViewHolder && ctx.accumulated && chatState.currentHolder) {
        _catchViewHolder.dataset.raw = ctx.accumulated;
        const stoppedIndicator = document.createElement('div');
        stoppedIndicator.className = 'stopped-indicator';
        const stoppedLabel = document.createElement('span');
        stoppedLabel.textContent = 'Reply interrupted';
        stoppedIndicator.appendChild(stoppedLabel);
        const continueBtn = document.createElement('button');
        continueBtn.className = 'continue-btn resume-btn';
        continueBtn.title = 'Resume response';
        continueBtn.innerHTML = '<span class="resume-btn-label">Resume</span>' + svgIcon('play-filled', { cls: 'resume-btn-icon' });
        continueBtn.addEventListener('click', () => {
          stoppedIndicator.remove();
          chatState._hideUserBubble = true;
          chatState._pendingContinue = _catchViewHolder;
          const msgInput = uiModule.el('message');
          if (msgInput) {
            msgInput.value = 'Continue from where you left off.';
            const sb = document.querySelector('.send-btn');
            if (sb) sb.click();
          }
        });
        stoppedIndicator.appendChild(continueBtn);
        _catchViewHolder.querySelector('.body').appendChild(stoppedIndicator);

        if (!_catchViewHolder.querySelector('.msg-footer')) {
          _catchViewHolder.appendChild(createMsgFooter(_catchViewHolder));
        }

        uiModule.scrollHistory();
      }

      if (chatState.currentAbort === ctx.abortCtrl) chatState.currentAbort = null;
    } else {
      console.error(err);
      // Stream died with tool node spinning: clear its tickers (tool_output never comes). Auto-recover send
      // deferred 200ms.
      document.querySelectorAll('.agent-thread-node.running').forEach(node => {
        if (node._waveInterval) { clearInterval(node._waveInterval); node._waveInterval = null; }
        stopToolClock(node);
        node.classList.remove('running');
      });
      if (!(isRecoverableStreamError(err) && _tryAutoRecover(_catchViewHolder, ctx.accumulated, ctx.streamSessionId))) {
        if (err.terminalStreamError) {
          if (ctx._canonicalTerminalSaved) {
            setTimeout(async () => {
              if (sessionModule.getCurrentSessionId() === ctx.streamSessionId) {
                await sessionModule.selectSession(ctx.streamSessionId, { showLoading: false });
              } else {
                await sessionModule.loadSessions();
              }
            }, 0);
          } else {
            // Streamed text isn't a saved record: keep live answer, append escaped error.
            const terminalBody =
              _catchViewHolder?.querySelector('.body')
              || ctx.roundHolder?.querySelector('.body')
              || lastChatMatch(document.getElementById('chat-history'), '.msg-ai')?.querySelector('.body');
            if (terminalBody) {
              const terminalNote = document.createElement('div');
              terminalNote.style.cssText = 'color: var(--color-error); font-style: italic; padding: 4px 0;';
              terminalNote.textContent = '[Error]';
              import('../../ui/widgets/panelStates.js')
                .then(m => { terminalNote.textContent = `[Error: ${m.errorText(err, 'The reply stopped.')}]`; })
                .catch(() => {});
              terminalBody.appendChild(terminalNote);
            }
            if (sessionModule.getCurrentSessionId() === ctx.streamSessionId) {
              try {
                chatRenderer.appendServerCheck(document.getElementById('chat-history'), [{
                  kind: 'incomplete', label: 'Server check · Model error', items: [], actions: ['retry'],
                  detail: `Model request failed: ${String(err.userReason || err.message || 'no reason given').replace(/\.$/, '')}.`,
                }]);
              } catch (_) {}
            }
          }
          return;
        }
        const errorHolder =
          _catchViewHolder?.querySelector('.body')
          || lastChatMatch(document.getElementById('chat-history'), '.msg-ai')?.querySelector('.body');
        if (errorHolder) {
          let errMsg = `Error: ${err.message}`;
          if (err.message && (err.message.includes('tool') || err.message.includes('auto'))) {
            errMsg += '\n\nThis model may not support tools — try switching to Chat mode.';
          }
          typewriterInto(errorHolder, errMsg);
        }
      }
    }
  }
}
