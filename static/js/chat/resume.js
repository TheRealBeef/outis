import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from './sessions.js';
import chatRenderer, { renderToolIcon } from './renderer.js?v=20261027b9';
import { renderPlanCard, updatePlanCard } from '../plans/card.js';
import { renderPlanChangeCard } from '../plans/change.js';
import turnStatus from './turnStatus.js';
import markdownModule from '../ui/widgets/markdown.js';
import spinnerModule from '../ui/widgets/spinner.js';
import { documentModule } from '../ui/boot/lazyModules.js';
import createResearchSynapse from '../research/synapse.js?v=20260910roundlabels2';
import * as researchJobs from '../research/jobs.js?v=20261027b9';
import { followResearch, mountResearchClock } from './turn/researchEvents.js';
import { createTurnRendering, continuationRound, sameProse } from './turnRendering.js?v=20261027b9';
import { insertLiveCompactionMarker } from './summaries.js';
import { applyModelRouteEventState } from './modelProvenance.js';
import { createTerminalStreamError } from './streamErrors.js';
import { fmtTime } from '../ui/widgets/fmtTime.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { subscribe as liveSubscribe, touches as liveTouches } from '../ui/live.js';
import { chatState } from './chatState.js';
import { _backgroundStreams, _bgCompactionMarkers, _metricsCostRecordId, _resumeDrops, _resumingStreams, _streamRunIds, _syncForegroundStreamGlobals, hasActiveStream } from './streamRegistry.js';
import { _drainQueuedAgentRequests, _queuedAgentRequests, _refreshQueue, _renderSteerTaken } from './queue.js';
import { _appendViewReportLink, _applyModelColor, _buildSourcesBox, _clearResearchTimer, _finishDocumentWritingStatus, _notifyResearchComplete, _researchingStreamIds, _setRoleModelLabel, _shortModel, _showDocumentWritingStatus, _streamDisplayText, createMsgFooter, displayMetrics, updateSubmitButton } from './turn/support.js';
import { refreshChatContextHeader } from './contextHeader.js';

const DETACHED_RUN_POLL_MS = 30000;
export function _watchDetachedRun(sessionId, entry) {
  let timer = 0;
  let unsub = null;
  let busy = false;
  const done = () => { clearTimeout(timer); try { unsub?.(); } catch (_) {} unsub = null; };
  const tick = async () => {
    if (busy) return;
    busy = true;
    try { await read(); } finally { busy = false; }
  };
  const read = async () => {
    clearTimeout(timer);
    if (_backgroundStreams.get(sessionId) !== entry || entry.status !== 'running') { done(); return; }
    let info = null;
    try {
      const res = await fetch(`${chatState.API_BASE}/api/chat/stream_status/${encodeURIComponent(sessionId)}`, { credentials: 'same-origin' });
      if (res.status === 404) { done(); if (_backgroundStreams.get(sessionId) === entry) { _backgroundStreams.delete(sessionId); _syncForegroundStreamGlobals(); } return; }
      if (res.ok) info = await res.json();
    } catch (_) { /* offline for a moment: ask again */ }
    if (_backgroundStreams.get(sessionId) !== entry || entry.status !== 'running') { done(); return; }
    if (!info || info.status === 'streaming') { timer = setTimeout(tick, DETACHED_RUN_POLL_MS); return; }
    done();
    entry.status = 'completed';
    _backgroundStreams.delete(sessionId);
    _syncForegroundStreamGlobals();
    try { sessionModule?.markStreamComplete?.(sessionId); } catch (_) {}
  };
  try { unsub = liveSubscribe('status', (ping) => { if (ping.resync || liveTouches(ping, sessionId)) tick(); }); } catch (_) { /* no feed */ }
  timer = setTimeout(tick, DETACHED_RUN_POLL_MS);
}

/**
 * Live-resume detached chat run. Plain reply finalized in place, rich reloaded from DB.
 * Returns true if attached; false -> caller falls back to spinner+poll.
 */
export async function resumeStream(sessionId, replaceHolder = null) {
  if (!sessionId) return false;
  if (hasActiveStream(sessionId)) return false;
  _resumingStreams.add(sessionId);

  let res;
  try {
    res = await fetch(`${chatState.API_BASE}/api/chat/resume/${sessionId}`);
  } catch (e) {
    _resumingStreams.delete(sessionId);
    return false;
  }
  if (!res.ok || !res.body) { _resumingStreams.delete(sessionId); return false; }
  if (sessionModule.getCurrentSessionId?.() !== sessionId) {
    _resumingStreams.delete(sessionId);
    try { res.body.cancel(); } catch (_) {}
    return false;
  }
  _refreshQueue(sessionId);
  const resumeRunId = res.headers.get('X-Outis-Run-Id') || '';
  if (resumeRunId) _streamRunIds.set(sessionId, resumeRunId);

  const box = document.getElementById('chat-history');
  if (!box) { _resumingStreams.delete(sessionId); try { res.body.cancel(); } catch (_) {} return false; }
  if (replaceHolder && replaceHolder.parentNode) replaceHolder.remove();

  _resumingStreams.add(sessionId);
  turnStatus.begin(sessionId, { elapsed: Number(res.headers.get('X-Outis-Run-Elapsed')) || 0 });
  _backgroundStreams.delete(sessionId);
  box.setAttribute('aria-busy', 'true');
  const submitBtn = document.querySelector('.send-btn');
  if (submitBtn) updateSubmitButton('streaming', submitBtn);
  if (sessionModule && sessionModule.markStreaming) sessionModule.markStreaming(sessionId);

  const holder = document.createElement('div');
  holder.className = 'msg msg-ai';
  const meta = sessionModule.getSessions().find(s => s.id === sessionId);
  const roleLabel = _shortModel(meta && meta.model);
  const roleTs = fmtTime(new Date());
  holder.innerHTML = '<div class="role">' + uiModule.esc(roleLabel) +
    ' <span class="role-timestamp">' + roleTs + '</span></div>' +
    '<div class="body"><div class="stream-content"></div></div>';
  holder._requestedModel = meta && meta.model;
  holder._actualModel = holder._requestedModel;
  _applyModelColor(holder.querySelector('.role'), meta && meta.model);
  let roundHolder = holder;
  let contentDiv = holder.querySelector('.stream-content');
  const replayMarker = document.createComment('live-stream-turn');
  box.appendChild(replayMarker);
  const replayRendering = createTurnRendering({ root: box, start: replayMarker });
  box.appendChild(holder);
  const replayNodes = [holder];

  const spinner = turnStatus.relay(sessionId);
  holder.querySelector('.body').appendChild(spinner.createElement());
  uiModule.scrollHistory();

  const reader = res.body.getReader();
  let dropped = false;
  const drop = () => {
    dropped = true;
    _resumingStreams.delete(sessionId);
    try { reader.cancel(); } catch (_) {}
  };
  _resumeDrops.set(sessionId, drop);
  const decoder = new TextDecoder();
  let buffer = '';
  let roundText = '';
  let replayThinking = '';
  let replayThinkOpen = false;
  let replayNextPart = false;
  let replayMessageId = '';
  let docFenceOpened = false;
  let gotDelta = false;
  let leftSession = false;
  let metricsData = null;
  let replayError = null;
  let canonicalTerminalSeen = false;
  let currentToolBubble = null;
  let currentToolThread = null;
  const replayPlanCards = [];
  let rich = false;

  const cleanup = () => {
    replayRendering.restorePending();
    replayRendering.settle();
    try { spinner.destroy(); } catch (_) {}
    _resumingStreams.delete(sessionId);
    if (!hasActiveStream(sessionModule.getCurrentSessionId?.())) box.setAttribute('aria-busy', 'false');
    if (sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId() === sessionId) {
      if (submitBtn) updateSubmitButton('idle', submitBtn);
      if (sessionModule && sessionModule.clearStreaming) sessionModule.clearStreaming(sessionId);
      const input = uiModule.el && uiModule.el('message');
      if (input) input.disabled = false;
    }
  };

  const renderDelta = (event = {}, scroll = true) => {
    if (!roundHolder.isConnected || roundHolder.style.display === 'none'
        || (event.type === 'final_response' && currentToolThread?.isConnected
            && (roundHolder.compareDocumentPosition(currentToolThread) & Node.DOCUMENT_POSITION_FOLLOWING))) {
      const text = roundText;
      const thinking = replayThinking;
      const thinkOpen = replayThinkOpen;
      startReplayRound();
      roundText = text;
      replayThinking = thinking;
      replayThinkOpen = thinkOpen;
    }
    contentDiv = roundHolder.querySelector('.body');
    const dt = markdownModule.normalizeThinkingMarkup(_streamDisplayText(roundText + (replayThinkOpen ? '</think>' : ''), { final: docFenceOpened }));
    if (docFenceOpened && !dt.trim()) {
      _showDocumentWritingStatus(contentDiv);
    } else {
      const source = (replayThinking ? markdownModule.wrapReasoning(replayThinking) : '') + markdownModule.squashOutsideCode(dt);
      const html = markdownModule.processWithThinking
        ? markdownModule.processWithThinking(source)
        : markdownModule.mdToHtml(source);
      replayRendering.render({ body: contentDiv, html, raw: roundText, messageId: replayMessageId,
        render_owner: event.render_owner, replacement_scope: event.replacement_scope, dedupe: event.type === 'final_response' });
    }
    if (scroll) uiModule.scrollHistory();
  };

  const removeReplayNodes = () => {
    replayNodes.forEach(node => { if (node && node.parentNode) node.remove(); });
    replayMarker.remove();
  };

  const startReplayRound = () => {
    if (!roundText.trim() && !replayThinking.trim() && roundHolder) roundHolder.style.display = 'none';
    if (currentToolThread) currentToolThread.classList.add('has-bottom');
    replayNextPart = false;
    roundText = '';
    replayThinking = '';
    replayThinkOpen = false;
    const next = document.createElement('div');
    next.className = 'msg msg-ai msg-continuation streaming';
    next.innerHTML = '<div class="body"><div class="stream-content"></div></div>';
    box.appendChild(next);
    replayNodes.push(next);
    roundHolder = next;
    contentDiv = next.querySelector('.stream-content');
    currentToolBubble = null;
    currentToolThread = null;
  };

  const startReplayTool = (json) => {
    try { spinner.destroy(); } catch (_) {}
    if (!roundText.trim() && !replayThinking.trim() && roundHolder) roundHolder.style.display = 'none';
    const thread = document.createElement('div');
    thread.className = 'agent-thread streaming' + (roundText.trim() ? ' has-top' : '');
    const node = document.createElement('div');
    node.className = 'agent-thread-node running';
    if (json.call_id) node.dataset.callId = String(json.call_id);
    const command = String(json.command || json.args || '');
    const label = String(json.label || json.tool || 'Tool');
    const icon = renderToolIcon(json.tool || '', command, json) || `<span class="agent-thread-icon">${svgIcon('play', { size: 12 })}</span>`;
    node.innerHTML = '<div class="agent-thread-dot"></div><div class="agent-thread-header">' +
      icon + '<span class="agent-thread-tool">' + uiModule.esc(label) + '</span>' +
      '<span class="agent-thread-wave">▁▂▃</span></div><div class="agent-thread-content">' +
      (command ? '<pre class="agent-thread-cmd">' + uiModule.esc(command) + '</pre>' : '') + '</div>';
    thread.appendChild(node);
    box.appendChild(thread);
    replayNodes.push(thread);
    currentToolThread = thread;
    currentToolBubble = node;
    uiModule.scrollHistory();
  };

  const finishReplayTool = (json) => {
    if (!currentToolBubble) return;
    const ok = json.exit_code === 0 || json.exit_code == null || json.held === true;
    const command = String(json.command || json.args || '');
    const output = String(json.output || '');
    const label = String(json.label || json.tool || 'Tool');
    const icon = renderToolIcon(json.tool || '', command, json) || '';
    const status = chatRenderer.toolStatus(json, ok);
    const parts = chatRenderer.toolDescribeParts(json,
      command ? '<pre class="agent-thread-cmd">' + uiModule.esc(command) + '</pre>' : '',
      output ? '<details class="agent-tool-output" data-raw-output="1"><summary>Output</summary><pre>' + uiModule.esc(output) + '</pre></details>' : '');
    currentToolBubble.className = 'agent-thread-node' + (ok ? '' : ' error');
    currentToolBubble.innerHTML = '<div class="agent-thread-dot"></div><div class="agent-thread-header">' +
      '<span class="agent-thread-icon">' + status.icon + '</span>' + icon +
      '<span class="agent-thread-tool">' + uiModule.esc(label) + '</span>' + parts.askHtml +
      '<span class="agent-thread-status">' + status.text + '</span>' +
      '<span class="agent-thread-chevron" aria-hidden="true"></span></div>' +
      '<div class="agent-thread-content">' +
      parts.cmdHtml +
      chatRenderer.toolReviewHtml(json) +
      parts.outHtml +
      '</div>';
    if (currentToolThread) currentToolThread.classList.remove('streaming');
  };

  try {
    readLoop:
    while (true) {
      if (sessionModule.getCurrentSessionId &&
          sessionModule.getCurrentSessionId() !== sessionId) {
        leftSession = true;
        try { await reader.cancel(); } catch (_) {}
        break;
      }
      const { done, value } = await reader.read();
      if (done || dropped) break;
      turnStatus.activity(sessionId);
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split('\n\n');
      buffer = parts.pop();
      for (const part of parts) {
        const eventIsError = part.split('\n').some(l => l.trim() === 'event: error');
        if (eventIsError) rich = true;
        const line = part.split('\n').find(l => l.startsWith('data: '));
        if (!line) continue;
        const payload = line.slice(6);
        if (payload === '[DONE]') {
          turnStatus.end(sessionId, replayError ? 'error' : 'finished');
          try { await reader.cancel(); } catch (_) {}
          break readLoop;
        }
        let json;
        try { json = JSON.parse(payload); } catch (_) { continue; }
        turnStatus.event(sessionId, json);
        if (json && json.type === 'turn_status') continue;
        if (eventIsError || ['stable', 'complete', 'error', 'agent_terminal', 'chat_terminal'].includes(json.type)) {
          replayRendering.restorePending();
          replayRendering.settle();
        }
        if (eventIsError) {
          replayError = createTerminalStreamError(json);
        } else if (json.type === 'final_response') {
          const finalText = String(json.content || json.delta || '');
          if (!finalText.trim()) continue;
          if (!replayRendering.accepts(json)) continue;
          roundText = finalText;
          replayThinkOpen = false;
          gotDelta = true;
          try { spinner.destroy(); } catch (_) {}
          renderDelta(json);
          replayRendering.settle();
        } else if (json.delta) {
          if (!replayRendering.accepts(json)) continue;
          if (!json.thinking && json.render_owner === 'streamed' && json.replacement_scope === 'turn') {
            roundText = '';
            replayThinkOpen = false;
          }
          if (replayNextPart) startReplayRound();
          if (replayThinkOpen && !markdownModule.hasUnclosedThinkTag(roundText)) replayThinkOpen = false;
          if (json.thinking && !replayThinkOpen
              && markdownModule.extractThinkingBlocks(markdownModule.normalizeThinkingMarkup(roundText)).content.trim()) {
            roundText += markdownModule.OWN_THINK_OPEN;
            replayThinkOpen = true;
          }
          if (json.thinking && !replayThinkOpen) replayThinking += json.delta;
          else if (json.thinking) roundText += markdownModule.ownReasoning(json.delta);
          else {
            if (replayThinkOpen) roundText += '</think>';
            replayThinkOpen = false;
            roundText += json.delta;
          }
          // Later answer replaces all-refused round.
          if (!json.thinking && roundText.trim() && replayRendering.hasPendingRetract()) {
            replayRendering.collapsePending(roundHolder);
          }
          if (!docFenceOpened && (roundText.includes('```create_document\n') || roundText.includes('```document\n') || roundText.includes('```documen\n'))) {
            docFenceOpened = true;
            rich = true;
          }
          if (!gotDelta) { gotDelta = true; try { spinner.destroy(); } catch (_) {} }
          renderDelta(json);
        } else if (json.type === 'round_text_masked') {
          if (typeof json.text === 'string') {
            replayThinking = [replayThinking, ...markdownModule.extractThinkingBlocks(roundText + (replayThinkOpen ? '</think>' : '')).thinkingBlocks]
              .filter(Boolean).join('\n\n');
            replayThinkOpen = false;
            roundText = json.text;
            renderDelta({}, false);
          }
        } else if (json.type === 'retract_round_text') {
          if (json.current) {
            if (sameProse(roundText, json.text)) {
              roundText = '';
              renderDelta({}, false);
            }
          } else {
            replayRendering.retract(json.text, { pending: !!json.pending, current: roundHolder });
          }
        } else if (json.type === 'doc_stream_open') {
          rich = true;
          if (documentModule) documentModule.streamDocOpen(json.title || '', json.lang || '');
        } else if (json.type === 'doc_stream_delta') {
          rich = true;
          if (documentModule) documentModule.streamDocDelta(json.content || json.delta || '');
        } else if (json.type === 'metrics') {
          metricsData = json.data || metricsData;
          if (metricsData && resumeRunId) {
            metricsData._costRecordId = _metricsCostRecordId(resumeRunId, json);
          }
          if (metricsData) {
            chatRenderer.recordSessionMetricsCost(metricsData, sessionId);
          }
        } else if (json.type === 'steer_taken') {
          rich = true;
          const anchor = roundHolder && roundHolder.isConnected && !String(roundText || '').trim() ? roundHolder : null;
          _renderSteerTaken(json, anchor);
          const _steerNodes = Array.from(box.querySelectorAll('.msg-user-steer'))
            .filter(el => (json.ids || []).map(String).includes(el.dataset.steerId));
          replayNodes.push(..._steerNodes);
        } else if (json.type === 'plan_update') {
          if (json.data && json.data.plan_card) updatePlanCard(json.data.plan_card);
        } else if (json.type === 'plan_card' || json.type === 'plan_change') {
          if (json.data && typeof json.data === 'object') replayPlanCards.push([json.type, json.data]);
        } else if (json.type === 'ask_user') {
          if (json.data && typeof json.data === 'object') replayPlanCards.push([json.type, json.data]);
        } else if (json.type === 'message_saved') {
          replayMessageId = String(json.id || '');
          refreshChatContextHeader('message-saved');
        } else if (json.type === 'server_check') {
          try { spinner.destroy(); } catch (_) {}
          const checkThread = chatRenderer.appendServerCheck(box, json.notes, { merge: false });
          if (checkThread) replayNodes.push(checkThread);
        } else if (json.type === 'fallback') {
          rich = true;
          const fallbackHolder = applyModelRouteEventState(json, holder, null, meta && meta.model);
          if (fallbackHolder) {
            _setRoleModelLabel(
              fallbackHolder.querySelector('.role'),
              fallbackHolder._requestedModel,
              fallbackHolder._actualModel,
              {
                reason: json.reason,
                requestedEndpointId: fallbackHolder._requestedEndpointId,
                requestedEndpointLabel: fallbackHolder._requestedEndpointLabel,
                actualEndpointId: fallbackHolder._actualEndpointId,
                actualEndpointLabel: fallbackHolder._actualEndpointLabel,
              },
            );
          }
          uiModule.showToast(
            'Fallback: ' + _shortModel(json.selected_model || '') + ' failed — answered by ' +
            _shortModel(json.answered_by || ''),
            6000,
          );
        } else if (json.type === 'model_actual') {
          rich = true;
          const modelHolder = applyModelRouteEventState(json, holder, null, meta && meta.model);
          if (modelHolder) {
            _setRoleModelLabel(
              modelHolder.querySelector('.role'),
              modelHolder._requestedModel,
              modelHolder._actualModel,
              {
                requestedEndpointId: modelHolder._requestedEndpointId,
                requestedEndpointLabel: modelHolder._requestedEndpointLabel,
                actualEndpointId: modelHolder._actualEndpointId,
                actualEndpointLabel: modelHolder._actualEndpointLabel,
              },
            );
          }
        } else if (json.type === 'agent_terminal' || json.type === 'chat_terminal') {
          // Server persisted partial + failure note: don't finalize as success.
          rich = true;
          canonicalTerminalSeen = true;
          metricsData = json.data || metricsData;
          if (metricsData && resumeRunId) {
            metricsData._costRecordId = _metricsCostRecordId(resumeRunId, json);
          }
          if (metricsData) displayMetrics(holder, metricsData);
        } else if (json.type === 'tool_start' || json.type === 'tool_output' ||
                   json.type === 'tool_progress' || json.type === 'agent_step' ||
                   json.type === 'web_sources' ||
                   json.type === 'research_progress' || json.type === 'research_sources' ||
                   json.type === 'research_findings' || json.type === 'research_done') {
          rich = true;
          if (json.type === 'tool_start') {
            startReplayTool(json);
          } else if (json.type === 'tool_output') {
            finishReplayTool(json);
            if (json.wiki_rewrite && typeof json.wiki_rewrite === 'object') {
              const rwRoot = document.getElementById('chat-history');
              if (rwRoot) {
                import('../vault/rewriteCard.js').then(m => m.renderRewriteCard(rwRoot, json.wiki_rewrite))
                  .catch(e => console.warn('[wiki] rewrite card', e));
              }
            }
            if (json.storyboard_card && typeof json.storyboard_card === 'object') {
              const sbRoot = document.getElementById('chat-history');
              if (sbRoot) {
                import('../storyboard/card.js').then(m => m.renderStoryboardCard(sbRoot, json.storyboard_card))
                  .catch(e => console.warn('[storyboard] card', e));
              }
            }
            if (json.video_card && typeof json.video_card === 'object') {
              const vRoot = document.getElementById('chat-history');
              if (vRoot) {
                import('../video/card.js').then(m => m.renderVideoCard(vRoot, json.video_card))
                  .catch(e => console.warn('[video] card', e));
              }
            }
            if (json.vault_proposal && typeof json.vault_proposal === 'object') {
              const vaultRoot = document.getElementById('chat-history');
              if (vaultRoot) {
                import('../trust/keyVault.js').then(m => m.renderProposalCard(vaultRoot, json.vault_proposal))
                  .catch(e => console.warn('[vault] proposal card', e));
              }
            }
            if (json.vault_reveal && typeof json.vault_reveal === 'object') {
              const vaultRoot = document.getElementById('chat-history');
              if (vaultRoot) {
                import('../trust/keyVault.js').then(m => m.renderRevealCard(vaultRoot, json.vault_reveal))
                  .catch(e => console.warn('[vault] reveal card', e));
              }
            }
          } else if (json.type === 'tool_progress' && currentToolBubble) {
            const target = currentToolBubble.querySelector('.agent-thread-content');
            if (target && (json.tail || json.message)) {
              let progress = target.querySelector('.agent-thread-tail');
              if (!progress) {
                progress = document.createElement('pre');
                progress.className = 'agent-thread-tail';
                target.appendChild(progress);
              }
              progress.textContent = String(json.tail || json.message || '');
            }
          } else if (json.type === 'agent_step') {
            const opens = replayRendering.accepts(json) ? continuationRound(json) : '';
            if (opens === 'now') startReplayRound();
            else if (opens === 'text') replayNextPart = !!markdownModule.extractThinkingBlocks(roundText).content;
          }
        }
      }
    }
  } catch (e) {
    rich = true;
  }

  if (_resumeDrops.get(sessionId) === drop) _resumeDrops.delete(sessionId);
  if (dropped) {
    try { spinner.destroy(); } catch (_) {}
    removeReplayNodes();
    return true;
  }
  cleanup();
  turnStatus.end(sessionId, replayError ? 'error' : 'detached');
  if (docFenceOpened) _finishDocumentWritingStatus(holder, true);
  if (leftSession) { removeReplayNodes(); return true; }

  const onThisSession = sessionModule.getCurrentSessionId &&
                        sessionModule.getCurrentSessionId() === sessionId;

  if (onThisSession && replayError && !canonicalTerminalSeen) {
    const errorDiv = document.createElement('div');
    errorDiv.style.cssText = 'color: var(--color-error); font-style: italic; padding: 4px 0;';
    errorDiv.textContent = `[Error: ${replayError.message}]`;
    contentDiv.appendChild(errorDiv);
    uiModule.scrollHistory();
    return true;
  }

  const isReplayCurrent = () => sessionModule.getCurrentSessionId() === sessionId
    && replayMarker.parentNode === box
    && (!resumeRunId || _streamRunIds.get(sessionId) === resumeRunId);
  if (!onThisSession || !isReplayCurrent()) { removeReplayNodes(); return true; }
  const scrollSnapshot = uiModule.captureHistoryScroll?.();
  // Reconcile saved answer only; full rebuild loses open tool cards.
  if (replayMessageId) {
    try {
      const savedResponse = await fetch(`${chatState.API_BASE}/api/history/${encodeURIComponent(sessionId)}?limit=12`);
      if (savedResponse.ok && isReplayCurrent()) {
        const data = await savedResponse.json();
        if (!isReplayCurrent()) { removeReplayNodes(); return true; }
        const saved = (data.history || []).find(message => message.role === 'assistant'
          && String(message.metadata?._db_id || '') === replayMessageId);
        if (saved) {
          metricsData = { ...metricsData, ...saved.metadata };
          const savedText = String(saved.content || '');
          const part = savedText.trim() ? replayRendering.savedAnswerBody(saved) : null;
          if (part) {
            replayRendering.render({ body: part, raw: savedText, messageId: replayMessageId, dedupe: false,
              html: markdownModule.processWithThinking(markdownModule.squashOutsideCode(
                markdownModule.normalizeThinkingMarkup(_streamDisplayText(savedText, { final: docFenceOpened })))),
              render_owner: saved.metadata?.render_owner, replacement_scope: saved.metadata?.replacement_scope });
            roundText = savedText;
          } else if (savedText.trim()) {
            if (saved.metadata?.replacement_scope !== 'turn' && replayRendering.hasAnswer(roundHolder.querySelector('.body'))) startReplayRound();
            roundText = savedText;
            renderDelta(saved.metadata || {}, false);
          }
        }
      }
    } catch (error) {
      console.warn('Could not reconcile resumed answer:', error);
    }
  }
  if (!isReplayCurrent()) { removeReplayNodes(); return true; }
  const target = roundHolder?.isConnected && roundHolder.style.display !== 'none'
    ? roundHolder : currentToolThread;
  if (target) {
    target.classList.remove('streaming');
    if (replayMessageId) target.dataset.dbId = replayMessageId;
    if (target.classList.contains('msg-ai')) {
      target.dataset.raw = roundText;
      if (!target.querySelector('.msg-footer')) target.appendChild(createMsgFooter(target));
      const body = target.querySelector('.body');
      if (body && !body.querySelector('.sources-section')) {
        const sources = metricsData?.web_sources || metricsData?.research_sources;
        if (sources?.length) body.insertAdjacentHTML('afterbegin', chatRenderer.buildSourcesBox(sources, metricsData.web_sources ? 'web' : 'research'));
        if (metricsData?.research_findings?.length) body.insertAdjacentHTML('beforeend', chatRenderer.buildFindingsBox(metricsData.research_findings));
      }
    }
    if (metricsData) displayMetrics(target, metricsData);
  }
  replayRendering.settle();
  replayMarker.remove();
  uiModule.restoreHistoryScroll?.(scrollSnapshot);
  replayPlanCards.forEach(([type, data]) => {
    try {
      if (type === 'ask_user') chatRenderer.renderAskUserCard(data);
      else if (type === 'plan_card') renderPlanCard(data);
      else renderPlanChangeCard(data);
    } catch (_) { /* card later on reload */ }
  });
  if (replayPlanCards.some(([type]) => type !== 'ask_user')) { try { window.planRail?.refresh?.({ force: true }); } catch (_) {} }
  _drainQueuedAgentRequests();
  return true;
}

/** Check background streams after session switch history load. */
export function checkBackgroundStream(sessionId) {
  const _pendingMarkers = sessionId ? _bgCompactionMarkers.get(sessionId) : null;
  if (_pendingMarkers) {
    _bgCompactionMarkers.delete(sessionId);
    _pendingMarkers.forEach(m => { try { insertLiveCompactionMarker(m); } catch (_) { /* chat re-rendered */ } });
  }
  if (sessionId) _refreshQueue(sessionId).then(async () => {
    if (!_queuedAgentRequests.some(item => item.sessionId === sessionId) || hasActiveStream(sessionId)) return;
    try {
      if ((await apiJson(`${chatState.API_BASE}/api/chat/stream_status/${encodeURIComponent(sessionId)}`))?.status === 'idle') _drainQueuedAgentRequests();
    } catch (_) {}
  });
  if (!sessionId || !_backgroundStreams.has(sessionId)) return;
  var entry = _backgroundStreams.get(sessionId);

  if (entry.status === 'completed') {
    _backgroundStreams.delete(sessionId);
    _syncForegroundStreamGlobals();
    return;
  }

  if (entry.status === 'error') {
    _backgroundStreams.delete(sessionId);
    _syncForegroundStreamGlobals();
    var box = document.getElementById('chat-history');
    if (box) {
      var errHolder = document.createElement('div');
      errHolder.className = 'msg msg-ai';
      errHolder.innerHTML = '<div class="body"><i style="color: var(--color-error);">[Background stream encountered an error]</i></div>';
      box.appendChild(errHolder);
    }
    return;
  }

  if (entry.status === 'running') {
    _backgroundStreams.delete(sessionId);
    _syncForegroundStreamGlobals();
  }
}

/** After refresh/switch: running research -> spinner following the research store; done -> render result. */
export async function checkPendingResearch(sessionId) {
  if (!sessionId) return;
  try {
    const res = await fetch(`${chatState.API_BASE}/api/research/status/${sessionId}`);
    if (!res.ok) {
      if (sessionModule && sessionModule.clearResearching) sessionModule.clearResearching(sessionId);
      return;
    }
    const data = await res.json();

    if (data.status === 'done' || data.status === 'stopped') {
      _notifyResearchComplete(sessionId, data.query || '', data.status === 'stopped' ? (data.stopped_reason || '') : undefined);
      if (sessionModule && sessionModule.clearResearching) sessionModule.clearResearching(sessionId);
      const resultRes = await fetch(`${chatState.API_BASE}/api/research/result/${sessionId}`, { method: 'POST' });
      if (resultRes.ok) {
        const resultData = await resultRes.json();
        if (resultData.result) {
          if (document.querySelector(`#chat-history .msg-ai[data-research-session="${sessionId}"]`)) return;

          var srcBox = '';
          if (resultData.sources && resultData.sources.length > 0) {
            srcBox = _buildSourcesBox(resultData.sources, 'research');
          }
          var findingsBox = chatRenderer.buildFindingsBox(resultData.raw_findings);
          var cleanResult = resultData.result;
          chatRenderer.hideWelcomeScreen();
          var _box = document.getElementById('chat-history');
          if (_box) {
            var _wrap = document.createElement('div');
            _wrap.className = 'msg msg-ai';
            _wrap.dataset.researchSession = sessionId;
            var _role = document.createElement('div');
            _role.className = 'role';
            var _meta = sessionModule.getSessions().find(function(s) { return s.id === sessionId; });
            _role.textContent = _shortModel(_meta?.model);
            _applyModelColor(_role, _meta?.model);
            _role.appendChild(chatRenderer.roleTimestamp());
            var _body = document.createElement('div');
            _body.className = 'body';
            _body.innerHTML = srcBox + markdownModule.processWithThinking(
              markdownModule.squashOutsideCode(cleanResult)
            ) + findingsBox;
            _wrap.dataset.raw = cleanResult;
            _wrap.appendChild(_role);
            _wrap.appendChild(_body);
            _wrap.appendChild(chatRenderer.createMsgFooter(_wrap));
            _appendViewReportLink(_wrap, sessionId);
            _box.appendChild(_wrap);
            if (window.hljs) _wrap.querySelectorAll('pre code').forEach(function(b) { window.hljs.highlightElement(b); });
            uiModule.scrollHistory();
          }
        }
      }
      return;
    }

    if (data.status !== 'running') {
      if (data.status === 'idle' && sessionModule && sessionModule.clearResearching) sessionModule.clearResearching(sessionId);
      return;
    }

    if (sessionModule.getCurrentSessionId() !== sessionId) return;

    const box = document.getElementById('chat-history');
    if (!box) return;

    const holder = document.createElement('div');
    holder.className = 'msg msg-ai research-reconnect';
    holder.dataset.researchSession = sessionId;
    const roleTs = fmtTime(new Date());
    const agentMeta = sessionModule.getSessions().find(s => s.id === sessionModule.getCurrentSessionId());
    const agentModelLabel = _shortModel(agentMeta?.model);
    holder.innerHTML = `<div class="role">${uiModule.esc(agentModelLabel)} <span class="role-timestamp">${roleTs}</span></div><div class="body"></div>`;
    _applyModelColor(holder.querySelector('.role'), agentMeta?.model);
    box.appendChild(holder);

    const bodyDiv = holder.querySelector('.body');
    const spinner = spinnerModule.create('Reconnecting to research...', 'right');
    bodyDiv.appendChild(spinner.createElement());
    spinner.start();

    _researchingStreamIds.add(sessionId);
    if (sessionModule && sessionModule.markResearching) sessionModule.markResearching(sessionId);
    researchJobs.track(sessionId, data);
    chatState._researchStartTime = data.started_at ? Math.floor(data.started_at) * 1000 : 0;
    chatState._researchAvgDuration = data.avg_duration || null;
    chatState._researchTimerEl = mountResearchClock(spinner.element.parentNode, spinner.element,
      { startedAt: chatState._researchStartTime || null, avg: chatState._researchAvgDuration });
    try {
      chatState._researchSynapse = createResearchSynapse(spinner.element.parentNode, {
        query: data.query || '',
        startedAt: chatState._researchStartTime || Date.now(),
      });
      if (chatState._researchSynapse.element && chatState._researchTimerEl) {
        spinner.element.parentNode.insertBefore(chatState._researchSynapse.element, chatState._researchTimerEl);
      }
    } catch (e) { console.warn('synapse reconnect failed', e); }
    const offFollow = followResearch(sessionId, { spinner, clockEl: chatState._researchTimerEl, synapse: chatState._researchSynapse });

    let settled = false;
    const teardown = () => {
      offFollow();
      offEnd();
      spinner.destroy();
      _clearResearchTimer();
      _researchingStreamIds.delete(sessionId);
    };
    const offEnd = researchJobs.subscribe(async () => {
      if (settled) return;
      if (sessionModule.getCurrentSessionId() !== sessionId || !holder.isConnected) {
        settled = true;
        teardown();
        if (holder.parentNode) holder.remove();
        if (_researchingStreamIds.size === 0) {
          var _rToggleP = document.getElementById('research-toggle-btn');
          if (_rToggleP) _rToggleP.classList.remove('research-running');
        }
        return;
      }
      const j = researchJobs.job(sessionId);
      if (!j || researchJobs.isLive(j)) return;
      settled = true;
      teardown();
      if (sessionModule && sessionModule.clearResearching) sessionModule.clearResearching(sessionId);
      if (researchJobs.hasReport(j)) {
        _notifyResearchComplete(sessionId, data.query || '', j.status === 'stopped' ? (j.stoppedReason || '') : undefined);
        const rRes = await fetch(`${chatState.API_BASE}/api/research/result/${sessionId}`, { method: 'POST' });
        if (rRes.ok) {
          const rData = await rRes.json();
          if (rData.result) {
            var srcHtml = '';
            if (rData.sources && rData.sources.length > 0) {
              srcHtml = _buildSourcesBox(rData.sources, 'research');
            }
            var findingsHtml = chatRenderer.buildFindingsBox(rData.raw_findings);
            bodyDiv.innerHTML = srcHtml + markdownModule.processWithThinking(
              markdownModule.squashOutsideCode(rData.result)
            ) + findingsHtml;
            holder.dataset.raw = rData.result;
            _appendViewReportLink(holder, sessionId);
            if (window.hljs) {
              holder.querySelectorAll('pre code').forEach(b => window.hljs.highlightElement(b));
            }
          }
        }
      } else {
        bodyDiv.innerHTML = '<i style="color: var(--color-error);">[Research ' + uiModule.esc(j.status) + ']</i>';
      }
    });
  } catch (e) {
  }
}
