import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../sessions.js';
import chatRenderer, { renderToolIcon, toolCallHtml, toolDisplayInfo, suppressRawToolOutput } from '../renderer.js?v=20261027b9';
import { diffRowsHtml, unifiedRows } from '../../ui/widgets/lineDiff.js';
import turnStatus from '../turnStatus.js';
import { lastChatChild, prevChatSibling } from '../tail.js';
import chatStream from '../stream.js?v=20261027b9';
import { documentModule } from '../../ui/boot/lazyModules.js';
import { continuationRound } from '../turnRendering.js?v=20261027b9';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { toolMediaHtml } from '../../ui/widgets/mediaRefs.js';
import { clamp } from '../../ui/widgets/placement.js';
import { _appendGeneratedImageBubble, _researchingStreamIds, startToolClock, stopToolClock } from './support.js';
import { _backgroundStreams } from '../streamRegistry.js';
import { openRound } from './rounds.js';

export function onToolStart(ctx, json, _isBg) {
  ctx._editorProgress = null;
  ctx.markFirstVisibleOutput();
  ctx._closeOpenThinkingMarkup(_isBg);
  if (_isBg) return;
  if (json.approved && json.approval_digest && chatRenderer.markApprovedRunning(json)) {
    ctx._cancelThinkingTimer();
    ctx._removeThinkingSpinner();
    if (ctx.spinner && ctx.spinner.element) ctx.spinner.destroy();
    ctx.currentToolBubble = null;
    return;
  }
  if (!json._pending && ctx.currentToolBubble && ctx.currentToolBubble._pendingTool === json.tool) {
    ctx.currentToolBubble._pendingTool = null;
    const st = ctx.currentToolBubble.querySelector('.agent-thread-status');
    if (st && !/running/.test(st.textContent)) st.textContent = 'running';
    return;
  }
  ctx._cancelThinkingTimer();
  ctx._removeThinkingSpinner();
  if (ctx.isThinking) {
    ctx._endLiveThinkingSection({ rich: false });
  }
  if (ctx.spinner && ctx.spinner.element) ctx.spinner.destroy();
  ctx._finalizeRoundRender();

  ctx._lastToolName = json.tool || '';

  const cmd = json.command || '';
  const chatBox = document.getElementById('chat-history');
  let threadWrap = null;
  let child = lastChatChild(chatBox);
  for (let seen = 0; child && seen < 5; seen++, child = prevChatSibling(child)) {
    if (child.classList.contains('agent-thread')) {
      threadWrap = child;
      break;
    }
    if (child.style.display === 'none' || child.classList.contains('agent-thinking-dots')) continue;
    if (child.classList.contains('msg')) break;
  }
  if (threadWrap) {
    threadWrap.classList.remove('has-bottom');
  } else {
    threadWrap = document.createElement('div');
    threadWrap.className = 'agent-thread';
    const _prevSib = lastChatChild(chatBox);
    const _hasBubbleAbove = _prevSib && (_prevSib.classList.contains('msg') && _prevSib.style.display !== 'none');
    const _hasThreadAbove = _prevSib && _prevSib.classList.contains('agent-thread');
    if (_hasBubbleAbove || _hasThreadAbove || (ctx._roundFullText().trim() && ctx.roundHolder && ctx.roundHolder.style.display !== 'none')) {
      threadWrap.classList.add('has-top');
    }
    chatBox.appendChild(threadWrap);
  }
  threadWrap.classList.add('streaming');
  ctx.lastToolThread = threadWrap;
  const toolInfo = toolDisplayInfo(json.tool, cmd, json);
  const toolLabel = toolInfo.label || ctx._toolLabels[json.tool.toLowerCase()] || json.tool;
  const toolIcon = renderToolIcon(json.tool, cmd, json) || `<span class="agent-thread-icon">${svgIcon('play', { size: 12 })}</span>`;
  const toolHeaderAction = toolInfo.headerActionHtml || '';
  const node = document.createElement('div')
  node.className = 'agent-thread-node running';
  if (json.call_id) node.dataset.callId = String(json.call_id);
  const cmdHtml = toolInfo.commandHtml || (cmd ? toolCallHtml(cmd) : '');
  node.innerHTML = `<div class="agent-thread-dot"></div><div class="agent-thread-header">${toolIcon}<span class="agent-thread-tool">${ctx.esc(toolLabel)}</span>${toolHeaderAction}<span class="agent-thread-wave">▁▂▃</span></div><div class="agent-thread-content">${cmdHtml}</div>`;
  if (json._pending) {
    const st = document.createElement('span');
    st.className = 'agent-thread-status';
    st.innerHTML = chatRenderer.toolReviewProgress(json.review_state);
    node.querySelector('.agent-thread-header').appendChild(st);
    node._pendingTool = json.tool;
  }
  threadWrap.appendChild(node);
  ctx.currentToolBubble = node;
  const waveEl = node.querySelector('.agent-thread-wave');
  if (waveEl) {
    const waveFrames = ['▁▂▃', '▂▃▄', '▃▄▅', '▄▅▆', '▅▆▇', '▆▅▄', '▅▄▃', '▄▃▂'];
    let waveIdx = 0;
    node._waveInterval = setInterval(() => {
      waveIdx = (waveIdx + 1) % waveFrames.length;
      waveEl.textContent = waveFrames[waveIdx];
    }, 100);
  }
  // Elapsed on the shared 1 s ticker; long tools never look frozen.
  startToolClock(node, json.started_at ?? json.at ?? null);
  uiModule.scrollHistory();
}

export function onEditorProgress(ctx, json, _isBg) {
  if (_isBg) return;
  ctx._editorProgress = json;
  if (ctx.spinner?.element) ctx._startTtftDisplay();
}

export function onToolProgress(ctx, json, _isBg) {
  if (_isBg) return;
  if (!ctx.currentToolBubble) return;
  const isImageProgress = /image/i.test(String(json.tool || '')) || /image/i.test(String(json.message || ''));
  if (json.total || json.percent != null || isImageProgress) {
    const content = ctx.currentToolBubble.querySelector('.agent-thread-content');
    if (content) {
      let progressEl = ctx.currentToolBubble.querySelector('.agent-image-progress');
      if (!progressEl) {
        progressEl = document.createElement('div');
        progressEl.className = 'agent-image-progress';
        progressEl.innerHTML = '<div class="agent-image-progress-row"><span class="agent-image-progress-label"></span><span class="agent-image-progress-value"></span></div>';
        content.appendChild(progressEl);
      }
      const step = Number(json.step || 0);
      const total = Number(json.total || 0);
      const hasExactProgress = total > 0 || json.percent != null;
      progressEl.classList.toggle('is-indeterminate', !hasExactProgress);
      const pct = Number(json.percent != null ? json.percent : (total ? (step / total) * 100 : 0));
      const bounded = clamp(Number.isFinite(pct) ? pct : 0, 0, 100);
      const label = progressEl.querySelector('.agent-image-progress-label');
      const value = progressEl.querySelector('.agent-image-progress-value');
      if (label) label.textContent = json.message || 'Editing image…';
      if (value) value.textContent = hasExactProgress ? (total ? `${step}/${total}` : `${Math.round(bounded)}%`) : (json.elapsed ? `${json.elapsed}s` : '');
    }
  }
  const tailStr = (json.tail || '').trim();
  if (tailStr) {
    let tailEl = ctx.currentToolBubble.querySelector('.agent-thread-tail');
    if (!tailEl) {
      tailEl = document.createElement('pre');
      tailEl.className = 'agent-thread-tail';
      tailEl.style.cssText = 'margin:4px 0 0;padding:6px 8px;font-size:var(--text-xs);background:rgba(0,0,0,0.18);border-radius:4px;max-height:140px;overflow:auto;white-space:pre-wrap;opacity:0.85;';
      const content = ctx.currentToolBubble.querySelector('.agent-thread-content');
      if (content) content.appendChild(tailEl);
    }
    tailEl.textContent = tailStr;
    tailEl.scrollTop = tailEl.scrollHeight;
  }
  uiModule.scrollHistory();
}

export function onToolReview(ctx, json, _isBg) {
  if (_isBg) return;
  const st = ctx.currentToolBubble && ctx.currentToolBubble.querySelector('.agent-thread-status');
  if (st) st.innerHTML = chatRenderer.toolReviewProgress(json.review);
  const _act = json.review && json.review.action;
  if (ctx.currentToolBubble && _act !== 'run' && _act !== 'user') ctx.currentToolBubble._pendingTool = null;
}

export function onToolOutput(ctx, json, _isBg) {
  try {
    window.dispatchEvent(new CustomEvent('outis:agent-tool-output', { detail: json }));
  } catch (_) {}
  if (_isBg) return;
  const _mergedApproved = !!(json.approved && json.approval_digest
    && chatRenderer.mergeApprovedRun(json));
  if (ctx.currentToolBubble && !_mergedApproved) {
    ctx.currentToolBubble._pendingTool = null;  // Finished; never reuse.
    if (ctx.currentToolBubble._waveInterval) {
      clearInterval(ctx.currentToolBubble._waveInterval);
      ctx.currentToolBubble._waveInterval = null;
    }
    stopToolClock(ctx.currentToolBubble);
    const ok = (json.exit_code === 0 || json.exit_code == null || json.held === true);
    const cmd = json.command || '';
    let outHtml = '';
    if (!suppressRawToolOutput(json.tool, ok, cmd) && json.output && json.output.trim()) {
      outHtml = `<details class="agent-tool-output" data-raw-output="1"><summary>Output</summary><pre>${ctx.esc(json.output)}</pre></details>`;
    }
    let diffHtml = '';
    if (json.diff && json.diff.text) {
      const d = json.diff;
      const stat = [
        d.new_file ? '<span class="diff-stat-new">new</span>' : '',
        d.added ? `<span class="diff-stat-add">+${d.added}</span>` : '',
        d.removed ? `<span class="diff-stat-del">−${d.removed}</span>` : '',
      ].filter(Boolean).join(' ');
      const rows = diffRowsHtml(unifiedRows(d.text), { header: false, className: 'agent-tool-diff-view', label: `Changes to ${d.file || 'the file'}` });
      diffHtml = `<details class="agent-tool-output agent-tool-diff"><summary><span class="diff-file">${ctx.esc(d.file || 'diff')}</span> <span class="diff-summary-stats">${stat}</span></summary>${rows}</details>`;
    }
    const toolInfo2 = toolDisplayInfo(json.tool, cmd, json);
    const toolHeaderAction2 = toolInfo2.headerActionHtml || '';
    const toolIcon2 = renderToolIcon(json.tool, cmd, json);
    const cmdHtml2 = toolInfo2.commandHtml || ((cmd && !(json.diff && json.diff.text)) ? toolCallHtml(cmd) : '');
    const _wasOpen = ctx.currentToolBubble.classList.contains('open');
    ctx.currentToolBubble.className = 'agent-thread-node' + (ok ? '' : ' error') + (_wasOpen ? ' open' : '');
    const toolStatus2 = chatRenderer.toolStatus(json, ok);
    const parts2 = chatRenderer.toolDescribeParts(json, cmdHtml2, outHtml);
    ctx.currentToolBubble.innerHTML = `<div class="agent-thread-dot"></div><div class="agent-thread-header"><span class="agent-thread-icon">${toolStatus2.icon}</span>${toolIcon2}<span class="agent-thread-tool">${ctx.esc(toolInfo2.label || json.tool)}</span>${toolHeaderAction2}${parts2.askHtml}<span class="agent-thread-status">${toolStatus2.text}</span><span class="agent-thread-chevron" aria-hidden="true"></span></div><div class="agent-thread-content">${parts2.cmdHtml}${chatRenderer.toolReviewHtml(json)}${parts2.outHtml}${diffHtml}</div>`;
    if (json.ask_user && json.ask_user.kind === 'tool_approval' && json.ask_user.action) {
      ctx.currentToolBubble._toolEvent = json;
      ctx.currentToolBubble.dataset.approvalDigest = String(json.ask_user.action.digest || '');
    }
    ctx._lastToolName = '';
    uiModule.scrollHistory();
  }
  if (json.image_url) {
    ctx._rememberGeneratedImage(json);
    _appendGeneratedImageBubble(json, ctx.streamSessionId);
  }
  for (const p of (Array.isArray(json.message_card?.attachments) ? json.message_card.attachments : [])) {
    if (p && p.url) _appendGeneratedImageBubble({ image_url: p.url, image_prompt: p.alt || '', image_model: p.model || '', image_size: p.size || '', image_id: p.kind === 'gallery' ? p.id : '' }, ctx.streamSessionId);
  }
  const mediaHtml = toolMediaHtml(json);
  if (mediaHtml) ctx.currentToolBubble?.querySelector('.agent-thread-content')?.insertAdjacentHTML('beforeend', mediaHtml);
  if (json.screenshot && !mediaHtml && ctx.currentToolBubble) {
    const contentEl = ctx.currentToolBubble.querySelector('.agent-thread-content');
    if (contentEl) {
      const screenshotSrc = chatRenderer.safeToolScreenshotSrc(json.screenshot);
      if (screenshotSrc) {
        const details = document.createElement('details');
        details.className = 'agent-tool-output';
        const summary = document.createElement('summary');
        summary.textContent = 'Screenshot';
        const img = document.createElement('img');
        img.src = screenshotSrc;
        img.style.cssText = 'max-width:100%;border-radius:6px;margin-top:6px;border:1px solid var(--border)';
        details.appendChild(summary);
        details.appendChild(img);
        contentEl.appendChild(details);
      }
    }
  }
  if (json.wiki_rewrite && typeof json.wiki_rewrite === 'object') {
    const rwRoot = document.getElementById('chat-history');
    if (rwRoot) {
      import('../../vault/rewriteCard.js').then(m => {
        m.renderRewriteCard(rwRoot, json.wiki_rewrite);
        uiModule.scrollHistory();
      }).catch(e => console.warn('[wiki] rewrite card', e));
    }
  }
  if (json.storyboard_card && typeof json.storyboard_card === 'object') {
    const sbRoot = document.getElementById('chat-history');
    if (sbRoot) {
      import('../../storyboard/card.js').then(m => {
        m.renderStoryboardCard(sbRoot, json.storyboard_card);
        uiModule.scrollHistory();
      }).catch(e => console.warn('[storyboard] card', e));
    }
  }
  if (json.video_card && typeof json.video_card === 'object') {
    const vRoot = document.getElementById('chat-history');
    if (vRoot) {
      import('../../video/card.js').then(m => {
        m.renderVideoCard(vRoot, json.video_card);
        uiModule.scrollHistory();
      }).catch(e => console.warn('[video] card', e));
    }
  }
  if (json.vault_proposal && typeof json.vault_proposal === 'object') {
    const vaultRoot = document.getElementById('chat-history');
    if (vaultRoot) {
      import('../../trust/keyVault.js').then(m => {
        m.renderProposalCard(vaultRoot, json.vault_proposal);
        uiModule.scrollHistory();
      }).catch(e => console.warn('[vault] proposal card', e));
    }
  }
  if (json.vault_reveal && typeof json.vault_reveal === 'object') {
    const vaultRoot = document.getElementById('chat-history');
    if (vaultRoot) {
      import('../../trust/keyVault.js').then(m => {
        m.renderRevealCard(vaultRoot, json.vault_reveal);
        uiModule.scrollHistory();
      }).catch(e => console.warn('[vault] reveal card', e));
    }
  }
  if (json.tool === 'manage_session' && sessionModule) {
    if (window._manageSessionTimer) clearTimeout(window._manageSessionTimer);
    window._manageSessionTimer = setTimeout(() => sessionModule.loadSessions(), 1000);
  }
  if (json.tool === 'change_task' || json.tool === 'organise_tasks') {
    if (window._manageTodosTimer) clearTimeout(window._manageTodosTimer);
    window._manageTodosTimer = setTimeout(
      () => window.dispatchEvent(new CustomEvent('outis:todos-changed')), 600);
  }
  if (json.tool === 'manage_memory') {
    if (window._manageMemoryTimer) clearTimeout(window._manageMemoryTimer);
    window._manageMemoryTimer = setTimeout(
      () => window.dispatchEvent(new CustomEvent('memory-refresh')), 600);
  }
  const _storeEv = { manage_skills: 'outis:skills-changed', change_entity: 'outis:entities-changed',
    entity_facts: 'outis:entities-changed', link_entities: 'outis:entities-changed',
    write_wiki: 'outis:wiki-changed', organise_wiki: 'outis:wiki-changed', file_to_wiki: 'outis:wiki-changed',
    wiki_canvas: 'outis:wiki-changed' }[json.tool];
  if (_storeEv) {
    window._storeChangedTimers = window._storeChangedTimers || {};
    clearTimeout(window._storeChangedTimers[_storeEv]);
    window._storeChangedTimers[_storeEv] = setTimeout(
      () => window.dispatchEvent(new CustomEvent(_storeEv)), 600);
  }
  if (Array.isArray(json.settings_changed) && json.settings_changed.length) {
    import('../../settings/bus.js').then(m => m.emitSettingsChanged(json.settings_changed, { source: 'agent' })).catch(() => {});
  }
  if (json.ui_event) {
    chatStream.handleUIControl(json);
  }
  if (
    documentModule
    && json.doc_id
    && ['create_document', 'update_document', 'edit_document',
        'draft_email', 'mcp__email__draft_email',
        'draft_email_reply', 'mcp__email__draft_email_reply'].includes(json.tool)
  ) {
    if (['draft_email', 'mcp__email__draft_email',
         'draft_email_reply', 'mcp__email__draft_email_reply'].includes(json.tool)
        && documentModule.loadDocument) {
      documentModule.loadDocument(json.doc_id);
    } else {
      documentModule.handleDocUpdate({
        type: 'doc_update',
        doc_id: json.doc_id,
        title: json.document_title || '',
        language: json.document_language || '',
        version: json.document_version || 1,
        content: json.document_content || '',
      });
    }
  }

  ctx._scheduleToolWaitSpinner();
  uiModule.scrollHistory();
}

export function onDocStreamOpen(ctx, json, _isBg) {
  if (_isBg) {
    var bgDocOpen = _backgroundStreams.get(ctx.streamSessionId);
    if (bgDocOpen) {
      bgDocOpen._docTitle = json.title || '';
      bgDocOpen._docLang = json.language || '';
      bgDocOpen._docContent = '';
    }
    return;
  }
  if (documentModule) {
    documentModule.streamDocOpen(json.title || '', json.language || '');
  }
}

export function onDocStreamDelta(ctx, json, _isBg) {
  if (_isBg) {
    var bgDocDelta = _backgroundStreams.get(ctx.streamSessionId);
    if (bgDocDelta) bgDocDelta._docContent = json.content || '';
    return;
  }
  if (documentModule) {
    documentModule.streamDocDelta(json.content || '');
  }
}

export function onDocUpdate(ctx, json, _isBg) {
  if (_isBg) return;
  ctx._editorProgress = null;
  if (documentModule) {
    documentModule.handleDocUpdate(json);
  }
  ctx.offerFinishEditorTurn();
}

export function onDocSuggestions(ctx, json, _isBg) {
  if (_isBg) return;
  ctx._editorProgress = null;
  if (documentModule && documentModule.handleDocSuggestions) {
    documentModule.handleDocSuggestions(json);
  }
  ctx.offerFinishEditorTurn();
}

export function onEmailOpen(ctx, json, _isBg) {
  if (_isBg) return;
  import('../../ui/boot/lazyModules.js').then(L => L.loaded('email')).then(mod =>
    mod.openEmailFromTool(json, () => sessionModule.getCurrentSessionId() === ctx.streamSessionId)
  ).catch(err => uiModule.showToast(`Could not open email: ${err.message}`));
}

export function onUiControl(ctx, json, _isBg) {
  if (_isBg) return;
  chatStream.handleUIControl(json.data || {});
}

export function onAgentStep(ctx, json, _isBg) {
  if (!ctx._turnRendering.accepts(json)) return;
  const opens = continuationRound(json);
  if (opens === 'text' && !_isBg) ctx._nextPart = ctx._roundHasAnswerText(ctx._roundFullText());
  if (opens !== 'now') return;
  ctx._closeOpenThinkingMarkup(_isBg);
  if (_isBg) return;
  ctx._cancelThinkingTimer();
  ctx._removeThinkingSpinner();
  openRound(ctx);
  if (!_researchingStreamIds.has(ctx.streamSessionId)) {
    ctx.spinner = turnStatus.relay(ctx.streamSessionId);
    ctx.roundHolder.querySelector('.body').appendChild(ctx.spinner.createElement());
  }
  uiModule.scrollHistory();
}
