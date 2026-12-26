import Storage from '../../ui/boot/storage.js';
import { takeForSend as takeQuestionForSend } from '../../questions/pending.js';
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule, { PREPARING_WAIT_MAX_MS } from '../sessions.js';
import chatRenderer from '../renderer.js?v=20261027b9';
import turnStatus from '../turnStatus.js';
import presetsModule from '../presets.js?v=20261027b9';
import fileHandlerModule from '../fileHandler.js?v=20261027b9';
import searchModule from '../../search/settings.js';
import { documentModule } from '../../ui/boot/lazyModules.js';
import { typewriterInto } from '../../ui/widgets/typewriterInto.js';
import { CLOSE_ICON } from '../../ui/widgets/closeIcon.js';
import { fmtTime } from '../../ui/widgets/fmtTime.js';
import { tzHeaders, apiJson } from '../../ui/boot/http.js';
import { chatState } from '../chatState.js';
import { DEFAULT_TIMEOUT_MS, RESEARCH_TIMEOUT_MS, RUN_ID_ABORT_GRACE_MS, _applyModelColor, _bestKnownStreamModel, _modelRouteLabel, _restoreDraftMentions, _restoreHeldFiles, _webToggleOn, addMessage, updateSubmitButton } from './support.js';
import { _activeStreams, _rememberStreamRunId, _stopExactRun, _streamGenerations, _streamRunIds, _syncForegroundStreamGlobals } from '../streamRegistry.js';

export async function openTurnStream(ctx) {
  uiModule.setAutoScroll(true);
  uiModule.scrollHistoryInstant();
  if (sessionModule.clearStreamComplete) sessionModule.clearStreamComplete(sessionModule.getCurrentSessionId());

  const docSel = !ctx.approvalForSend && documentModule
    ? documentModule.getSelectionContext()
    : null;
  if (docSel) {
    const sels = Array.isArray(docSel) ? docSel : [docSel];
    const lineRefs = sels.map(s =>
      s.startLine === s.endLine ? `L${s.startLine}` : `L${s.startLine}-${s.endLine}`
    );
    chatState._displayOverride = `[Doc edit: ${lineRefs.join(', ')}] ${ctx.msg}`;
  }

  const userDisplay = chatState._displayOverride || ctx.msg;
  chatState._displayOverride = null;
  const skipBubble = chatState._hideUserBubble || !!ctx.approvalForSend;
  chatState._hideUserBubble = false;
  if (!skipBubble) { chatState._autoNudges = 0; chatState._autoContinuePending = false; }
  else if (chatState._autoContinuePending) { chatState._autoContinuePending = false; }
  const _refsForSend = !ctx.approvalForSend && chatState._contextRefsMod ? chatState._contextRefsMod.takeRefs() : [];
  const _pendingAttachInfo = !ctx.approvalForSend && fileHandlerModule.getPendingCount()
    ? fileHandlerModule.getPendingInfo()
    : null;
  const IMPORTABLE_EXT = /\.(txt|py|js|ts|html|htm|css|md|json|csv|yml|yaml|sh|sql|rs|go|java|c|cpp|h|rb|php|xml|jsx|tsx|log|toml|ini|conf|env|vue|svelte|scss|sass|less)$/i;
  const _importableFiles = [];
  if (_pendingAttachInfo && documentModule) {
    const rawFiles = fileHandlerModule.getPendingRaw ? fileHandlerModule.getPendingRaw() : [];
    for (let i = 0; i < _pendingAttachInfo.length; i++) {
      const att = _pendingAttachInfo[i];
      if (IMPORTABLE_EXT.test(att.name) && rawFiles[i]) {
        _importableFiles.push({ info: att, file: rawFiles[i] });
      }
    }
  }
  ctx._userMsgEl = null;
  const _keptAttachInfo = !ctx.approvalForSend && chatState._pendingRegenAttachInfo && chatState._pendingRegenAttachInfo.length
    ? chatState._pendingRegenAttachInfo : null;
  if (!skipBubble) {
    const _toggleStateForBubble = Storage.loadToggleState();
    const _bubbleMode = (_toggleStateForBubble.mode || 'chat') === 'agent' ? 'agent' : 'chat';
    const _bubbleMeta = _pendingAttachInfo ? { attachments: _pendingAttachInfo } : {};
    if (_keptAttachInfo) _bubbleMeta.attachments = (_pendingAttachInfo || []).concat(_keptAttachInfo);
    _bubbleMeta.interaction_mode = _bubbleMode;
    if (_refsForSend.length) _bubbleMeta.refs = _refsForSend;
    if (docSel) {
      _bubbleMeta.document_id = documentModule?.getCurrentDocId?.() || '';
      _bubbleMeta.document_selections = Array.isArray(docSel) ? docSel : [docSel];
    }
    ctx._userMsgEl = addMessage('user', userDisplay, null, _bubbleMeta);
  }
  ctx._sendPerf.mark('user_bubble_visible');
  ctx.messageInput.value = ctx.approvalForSend ? (ctx.approvalForSend.draft || '') : (chatState._draftAfterSend || '');
  chatState._draftAfterSend = null;
  ctx.messageInput.style.height = '';
  ctx.messageInput.dispatchEvent(new Event('input'));
  _restoreDraftMentions(ctx.messageInput);
  if (chatState._refsAfterSend && chatState._contextRefsMod) { chatState._contextRefsMod.restoreRefs(chatState._refsAfterSend); }
  chatState._refsAfterSend = null;
  if (window.innerWidth <= 768) {
    try {
      ctx.messageInput.setAttribute('readonly', 'readonly');
      ctx.messageInput.blur();
      const _dropReadonly = () => { try { ctx.messageInput.removeAttribute('readonly'); } catch {} };
      setTimeout(() => {
        if (document.activeElement === ctx.messageInput) {
          ctx.messageInput.addEventListener('pointerdown', _dropReadonly, { once: true });
          ctx.messageInput.addEventListener('focus', _dropReadonly, { once: true });
        } else {
          _dropReadonly();
        }
      }, 120);
    } catch {}
  }

  let ids = [];
  if (!ctx.approvalForSend) {
    try {
      ctx._sendPerf.mark('upload_begin');
      ids = await fileHandlerModule.uploadPending({ sessionId: sessionModule.getCurrentSessionId() });
      ctx._sendPerf.mark('upload_done');
    } catch(e) {
      console.error('upload failed', e);
      ctx._sendPerf.mark('upload_failed');
    }
  }
  _restoreHeldFiles();
  if (_pendingAttachInfo && !ids.length && !(chatState._pendingRegenAttachments && chatState._pendingRegenAttachments.length)) {
    if (ctx._userMsgEl && ctx._userMsgEl.parentNode) ctx._userMsgEl.remove();
    if (fileHandlerModule.wasLastUploadCancelled && !fileHandlerModule.wasLastUploadCancelled()) {
      uiModule.showError && uiModule.showError('Upload failed. Attachment kept so you can retry.');
    }
    updateSubmitButton('idle', ctx.submitBtn);
    ctx._releaseSendFlag();
    return true;
  }

  // Regen carries original file ids; slot always consumed so ids can't leak.
  if (!ctx.approvalForSend && chatState._pendingRegenAttachments && chatState._pendingRegenAttachments.length) {
    ids = ids.concat(chatState._pendingRegenAttachments);
  }
  if (!ctx.approvalForSend) { chatState._pendingRegenAttachments = null; chatState._pendingRegenAttachInfo = null; }

  if (ctx._userMsgEl && _pendingAttachInfo && ids.length) {
    const _meta = fileHandlerModule.getLastUploadedMeta?.() || [];
    for (let i = 0; i < _pendingAttachInfo.length && i < ids.length; i++) {
      _pendingAttachInfo[i].id = ids[i];
      const _m = _meta[i];
      if (_m) {
        if (_m.width)  _pendingAttachInfo[i].width  = _m.width;
        if (_m.height) _pendingAttachInfo[i].height = _m.height;
      }
    }
    chatRenderer.updateMessageAttachments(ctx._userMsgEl, _pendingAttachInfo.concat(_keptAttachInfo || []));
  }

  if (_importableFiles.length > 0) {
    const existing = document.getElementById('import-prompt-banner');
    if (existing) existing.remove();
    const banner = document.createElement('div');
    banner.id = 'import-prompt-banner';
    banner.className = 'import-prompt-banner';
    const label = _importableFiles.length === 1
      ? `Import "${_importableFiles[0].info.name}" to document library?`
      : `Import ${_importableFiles.length} files to document library?`;
    const textEl = document.createElement('span');
    textEl.textContent = label;
    banner.appendChild(textEl);
    const importBtn = document.createElement('button');
    importBtn.textContent = 'Import';
    importBtn.addEventListener('click', async () => {
      importBtn.disabled = true;
      importBtn.textContent = 'Importing…';
      const EXT_LANG = {'.py':'python','.js':'javascript','.ts':'typescript','.html':'html','.css':'css','.md':'markdown','.json':'json','.yml':'yaml','.yaml':'yaml','.sh':'bash','.sql':'sql','.rs':'rust','.go':'go','.java':'java','.c':'c','.cpp':'cpp','.rb':'ruby','.php':'php','.xml':'xml','.jsx':'javascript','.tsx':'typescript'};
      let imported = 0;
      for (const { info, file } of _importableFiles) {
        try {
          const content = await file.text();
          const dotIdx = info.name.lastIndexOf('.');
          const title = dotIdx > 0 ? info.name.slice(0, dotIdx) : info.name;
          const ext = dotIdx >= 0 ? info.name.slice(dotIdx).toLowerCase() : '';
          await fetch(`${chatState.API_BASE}/api/document`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ title, language: EXT_LANG[ext] || '', content, imported: true }),
          });
          imported++;
        } catch (e) { console.error('Import failed:', info.name, e); }
      }
      banner.textContent = `Imported ${imported} file${imported !== 1 ? 's' : ''}`;
      setTimeout(() => banner.remove(), 2000);
    });
    banner.appendChild(importBtn);
    const dismissBtn = document.createElement('button');
    dismissBtn.innerHTML = CLOSE_ICON;
    dismissBtn.className = 'import-prompt-dismiss';
    dismissBtn.setAttribute('aria-label', 'Dismiss');
    dismissBtn.title = 'Dismiss';
    dismissBtn.addEventListener('click', () => banner.remove());
    banner.appendChild(dismissBtn);
    const chatBar = document.querySelector('.chat-input-bar');
    if (chatBar) chatBar.parentNode.insertBefore(banner, chatBar);
    setTimeout(() => { if (banner.parentNode) banner.remove(); }, 15000);
  }

  const activeEmailComposerCtx = documentModule && typeof documentModule.getActiveEmailComposerContext === 'function'
    ? documentModule.getActiveEmailComposerContext()
    : null;
  let activeDocIdForSend = documentModule && typeof documentModule.getChatDocumentId === 'function'
    ? documentModule.getChatDocumentId()
    : null;
  if (activeEmailComposerCtx?.docId) {
    activeDocIdForSend = activeEmailComposerCtx.docId;
  }
  const shouldSaveActiveDoc = !ctx.approvalForSend || (
    ctx.approvalForSend.document_id
    && ctx.approvalForSend.document_id === activeDocIdForSend
  );
  let documentSaved = true;
  if (documentModule && activeDocIdForSend && shouldSaveActiveDoc) {
    try {
      ctx._sendPerf.mark('doc_save_begin');
      documentSaved = await documentModule.saveDocument({
        silent: false,
      });
      ctx._sendPerf.mark('doc_save_done');
    } catch(e) {
      documentSaved = false;
      console.warn('doc auto-save failed', e);
      ctx._sendPerf.mark('doc_save_failed');
    }
  }
  if (ctx.approvalForSend && documentSaved === false) {
    ctx._releaseSendFlag();
    return true;
  }

  let finalMsg = ctx.msg;
  if (docSel) {
    const sels = Array.isArray(docSel) ? docSel : [docSel];
    if (sels.length === 1) {
      const s = sels[0];
      const lineRef = s.startLine === s.endLine ? `line ${s.startLine}` : `lines ${s.startLine}-${s.endLine}`;
      finalMsg = `In the document, edit this specific text (${lineRef}):\n\`\`\`\n${s.text}\n\`\`\`\n\nInstruction: ${ctx.msg}`;
    } else {
      const parts = sels.map((s, i) => {
        const lineRef = s.startLine === s.endLine ? `line ${s.startLine}` : `lines ${s.startLine}-${s.endLine}`;
        return `Selection ${i + 1} (${lineRef}):\n\`\`\`\n${s.text}\n\`\`\``;
      });
      finalMsg = `In the document, edit these specific sections:\n\n${parts.join('\n\n')}\n\nInstruction: ${ctx.msg}`;
    }
  }

  const _inject = presetsModule.getInject ? presetsModule.getInject() : { prefix: '', suffix: '' };
  let _finalMsgWithInject = finalMsg;
  if (_inject.prefix) _finalMsgWithInject = _inject.prefix + ' ' + _finalMsgWithInject;
  if (_inject.suffix) _finalMsgWithInject = _finalMsgWithInject + ' ' + _inject.suffix;

  const fd = new FormData();
  fd.append('message', ctx.approvalForSend ? '' : _finalMsgWithInject);
  fd.append('session', ctx.streamSessionId);
  if (!ctx.approvalForSend && String(ctx.msg || '').trim()) sessionModule?.noteUserWrote?.(ctx.streamSessionId);
  if (!ctx.approvalForSend && String(ctx.msg || '').trim()) {
    const _qid = takeQuestionForSend(ctx.streamSessionId);
    if (_qid) fd.append('question_id', _qid);
  }
  if (ctx.approvalForSend && ctx.approvalForSend.resume_kind) {
    fd.append('resume_kind', ctx.approvalForSend.resume_kind);
    fd.append('resume_id', ctx.approvalForSend.resume_id);
    if (chatState._pendingToolApproval && chatState._pendingToolApproval.approval_id === ctx.approvalForSend.approval_id) {
      chatState._pendingToolApproval = null;
    }
  } else if (ctx.approvalForSend) {
    fd.append('tool_approval_id', ctx.approvalForSend.approval_id);
    fd.append('tool_approval_decision', ctx.approvalForSend.decision);
    if (ctx.approvalForSend.reason) fd.append('tool_approval_reason', ctx.approvalForSend.reason);
    if (chatState._pendingToolApproval && chatState._pendingToolApproval.approval_id === ctx.approvalForSend.approval_id) {
      chatState._pendingToolApproval = null;
    }
  }
  if (ctx.selectedRouteForSend.model) fd.append('selected_model', ctx.selectedRouteForSend.model);
  if (ctx.selectedRouteForSend.endpoint_url) fd.append('selected_endpoint_url', ctx.selectedRouteForSend.endpoint_url);
  if (ctx.selectedRouteForSend.endpoint_id) fd.append('selected_endpoint_id', ctx.selectedRouteForSend.endpoint_id);
  if (ids.length) fd.append('attachments', JSON.stringify(ids));
  if (chatState._imageGuardChoice) { fd.append('image_guard', chatState._imageGuardChoice); chatState._imageGuardChoice = null; }
  if (_refsForSend.length) fd.append('refs', JSON.stringify(_refsForSend));
  if (ids.length && fileHandlerModule.getLastOriginalIds) {
    const _fullIds = fileHandlerModule.getLastOriginalIds().filter(id => ids.includes(id));
    if (_fullIds.length) fd.append('attachments_original', JSON.stringify(_fullIds));
  }
  if (documentModule && activeDocIdForSend && shouldSaveActiveDoc) {
    if (!ctx.approvalForSend) {
      try {
        ctx._sendPerf.mark('doc_silent_save_begin');
        await documentModule.saveDocument({ silent: true });
        ctx._sendPerf.mark('doc_silent_save_done');
      } catch (_e) {
        ctx._sendPerf.mark('doc_silent_save_failed');
      }
    }
    fd.append('active_doc_id', activeDocIdForSend);
  }
  fd.append('active_doc_state', activeDocIdForSend
    ? (documentModule?.isPanelOpen?.() ? 'visible' : 'minimized')
    : 'none');
  try {
    const getEmailCtx = window.__outisGetActiveEmailContext;
    const emCtx = typeof getEmailCtx === 'function' ? getEmailCtx() : null;
    if (activeEmailComposerCtx && activeEmailComposerCtx.sourceUid) {
      fd.append('active_email_uid', String(activeEmailComposerCtx.sourceUid));
      fd.append('active_email_folder', String(activeEmailComposerCtx.sourceFolder || 'INBOX'));
    } else if (emCtx && emCtx.uid) {
      fd.append('active_email_uid', String(emCtx.uid));
      fd.append('active_email_folder', String(emCtx.folder || 'INBOX'));
      if (emCtx.account) fd.append('active_email_account', String(emCtx.account));
    }
  } catch (_e) { /* best-effort */ }
  const toggleState = Storage.loadToggleState();
  const _researchOn = !!(ctx.el('research-toggle') && ctx.el('research-toggle').checked);
  let planState = 'auto';
  try { planState = window.__outisPlanStateForChat ? window.__outisPlanStateForChat(ctx.streamSessionId) : 'auto'; } catch (_) { planState = 'auto'; }
  if (_researchOn || !['auto', 'plan', 'autoplan', 'goal'].includes(planState)) planState = 'auto';
  const isPlanMode = planState === 'plan';
  const _agentPlanState = planState !== 'auto';
  let isAgentMode = (toggleState.mode || 'chat') === 'agent';
  const isIncognito = ctx.isIncognitoForSend;
  const workspaceAgentIntent = false;
  if (isPlanMode || _agentPlanState) {
    isAgentMode = true;
  }
  if (!isAgentMode && workspaceAgentIntent) {
    isAgentMode = true;
  }
  if (!isIncognito && !isAgentMode && documentModule && activeDocIdForSend) {
    isAgentMode = true;
  }
  fd.append('mode', isAgentMode ? 'agent' : 'chat');
  fd.append('plan_state', planState);
  const _researchSend = !ctx.approvalForSend && _researchOn;
  if (_webToggleOn()) {
    if (!isAgentMode && !_researchSend) {
      fd.append('use_web', 'true');
    }
  }
  fd.append('allow_web_search', _webToggleOn() ? 'true' : 'false');
  if (_researchSend) {
    fd.append('use_research', 'true');
    fd.set('mode', 'chat');
    fd.set('plan_state', 'auto');
  }
  fd.append('allow_bash', ctx.el('bash-toggle').checked ? 'true' : 'false');
  if (isIncognito) {
    fd.append('incognito', 'true');
  }
  const _ws = (Storage.KEYS && Storage.get(Storage.KEYS.WORKSPACE, '')) || '';
  if (_ws) {
    fd.append('workspace', _ws);
  }
  if (window.personaChooser?.presetIdForSend) {
    await window.personaChooser.switchSettled?.();
    fd.append('preset_id', window.personaChooser.presetIdForSend());
  }
  try {
    const think = window.__outisThinkingForSend ? window.__outisThinkingForSend(ctx.streamSessionId) : null;
    if (think?.reasoning_effort) fd.append('reasoning_effort', think.reasoning_effort);
    if (think?.thinking_mode) fd.append('thinking_mode', think.thinking_mode);
  } catch (_) {}


  if (_streamGenerations.get(ctx.streamSessionId) !== ctx.streamGeneration) {
    // Optimistic bubble never sent: say so.
    if (ctx._userMsgEl && ctx._userMsgEl.parentNode) {
      const _notSentNote = document.createElement('div');
      _notSentNote.style.cssText = 'color: var(--color-error); font-style: italic; font-size: 0.85em; padding: 2px 0;';
      _notSentNote.textContent = '[Not sent — superseded by a newer message]';
      ctx._userMsgEl.appendChild(_notSentNote);
    }
    return true;
  }
  ctx.abortCtrl = new AbortController();
  ctx.abortCtrl._reason = '';
  ctx._sendState.abortCtrl = ctx.abortCtrl;
  chatState.currentAbort = ctx.abortCtrl;

  const _tState = Storage.loadToggleState();
  const _isAgent = (_tState.mode || 'chat') === 'agent' || isPlanMode || _agentPlanState || workspaceAgentIntent;
  ctx.isAgent = !!_isAgent;

  const timeoutMs = ctx.el('research-toggle').checked || _isAgent ? RESEARCH_TIMEOUT_MS : DEFAULT_TIMEOUT_MS;
  const _timeoutKill = () => {
    ctx.timedOut = true;
    ctx.abortCtrl._reason = 'timeout';
    if (_streamGenerations.get(ctx.streamSessionId) !== ctx.streamGeneration) {
      ctx.abortCtrl.abort();
      return;
    }
    let abortNow = true;
    try {
      abortNow = _streamRunIds.has(ctx.streamSessionId)
        ? _stopExactRun(ctx.streamSessionId)
        : _stopExactRun(ctx.streamSessionId, ctx.abortCtrl);
    } catch (_) {}
    if (abortNow) {
      ctx.abortCtrl.abort();
    } else {
      // Stalled POST may never send run-id header: hard-abort after grace.
      setTimeout(() => {
        if (!ctx.abortCtrl.signal.aborted) ctx.abortCtrl.abort();
      }, RUN_ID_ABORT_GRACE_MS);
    }
  };
  const _onResponseTimeout = async () => {
    ctx.timeoutId = null;
    if (ctx.abortCtrl.signal.aborted || ctx.responseTimeoutCleared) return;
    if (!_streamRunIds.has(ctx.streamSessionId)
        && _streamGenerations.get(ctx.streamSessionId) === ctx.streamGeneration) {
      let st = null;
      try {
        st = await apiJson(`${chatState.API_BASE}/api/chat/stream_status/${encodeURIComponent(ctx.streamSessionId)}`);
      } catch (_) { st = null; }
      if (ctx.abortCtrl.signal.aborted || ctx.responseTimeoutCleared) return;
      if (st && st.status === 'streaming' && st.preparing) {
        if (!preparingSince) preparingSince = Date.now();
        const left = PREPARING_WAIT_MAX_MS - (Date.now() - preparingSince);
        if (left > 0) {
          _armResponseTimeout(Math.min(timeoutMs, left));
          return;
        }
        ctx.preparingTimedOut = true;
      }
      if (st && st.run_id && !_streamRunIds.has(ctx.streamSessionId)) {
        // headers lost: learn the run id; _timeoutKill stops that run
        _rememberStreamRunId(ctx.streamSessionId, String(st.run_id), ctx.streamGeneration);
      }
    }
    _timeoutKill();
  };
  let preparingSince = 0;
  const _armResponseTimeout = (ms = timeoutMs) => {
    if (ctx.responseTimeoutCleared) return;
    if (ctx.timeoutId) clearTimeout(ctx.timeoutId);
    ctx.timeoutId = setTimeout(_onResponseTimeout, ms);
  };
  _armResponseTimeout();
  ctx.bumpResponseTimeout = () => {
    if (!ctx.responseTimeoutCleared && ctx.timeoutId) _armResponseTimeout();
  };
  ctx.clearResponseTimeout = () => {
    if (ctx.responseTimeoutCleared) return;
    ctx.responseTimeoutCleared = true;
    clearTimeout(ctx.timeoutId);
    ctx.timeoutId = null;
  };
  
  ctx.box = ctx.el('chat-history');
  ctx._streamTurnMarker = document.createComment('live-stream-turn');
  ctx.box.appendChild(ctx._streamTurnMarker);
  ctx.holder = document.createElement('div');
  ctx.holder.className = 'msg msg-ai streaming';

  // global holder for stop button
  chatState.currentHolder = ctx.holder;
  _activeStreams.set(ctx.streamSessionId, {
    abortCtrl: ctx.abortCtrl,
    holder: ctx.holder,
    query: ctx.streamQuery,
    startedAt: Date.now(),
    lastActivity: Date.now(),
    cancelViewWork: () => ctx._cancelLiveThinkingWork(),
    finalizeView: () => ctx._finalizeInterruptedView(),
    turnMarker: () => ctx._streamTurnMarker,
  });
  if (sessionModule && sessionModule.markStreaming) {
    sessionModule.markStreaming(ctx.streamSessionId);
  }
  _syncForegroundStreamGlobals();
  ctx.holder._researchQuery = ctx.msg;
  
  ctx.modelName = _bestKnownStreamModel(ctx.selectedRouteForSend) || null;

  let loadingText = 'Initializing...';

  if (_webToggleOn() && !_isAgent) {
    const _searchLabel = searchModule ? searchModule.getProviderLabel() : 'web';
    loadingText = `Searching via ${_searchLabel}...<br>
                       <span style="font-size: 0.9em; opacity: 0.8;">
                       Query: "${ctx.msg.substring(0, 50)}${ctx.msg.length > 50 ? '...' : ''}"<br>
                       Fetching top results...</span>`;
  } else if (ctx.el('research-toggle').checked) {
    loadingText = 'Research mode active...';
  } else {
    loadingText = 'Processing request...';
  }

  var roleLabel = _modelRouteLabel(ctx.modelName, ctx.modelName);
  const roleTs = fmtTime(new Date());
  ctx.holder.innerHTML = `<div class="role">${uiModule.esc(roleLabel)} <span class="role-timestamp">${roleTs}</span></div><div class="body"></div>`;
  ctx.holder._requestedModel = ctx.modelName;
  ctx.holder._actualModel = ctx.modelName;
  _applyModelColor(ctx.holder.querySelector('.role'), ctx.modelName);
  ctx.holder.style.position = 'relative';
  
  ctx.spinner = turnStatus.relay(ctx.streamSessionId);
  chatState.currentSpinner = ctx.spinner;
  const bodyDiv = ctx.holder.querySelector('.body');
  bodyDiv.appendChild(ctx.spinner.createElement());
  ctx.spinner.start();
  
  if (_webToggleOn() && !_isAgent) {
    ctx.spinner.updateMessage('Searching web with ' + (searchModule ? searchModule.getProviderLabel() : 'SearXNG'));
    setTimeout(() => ctx.spinner.updateMessage('Processing results'), 1500);
  } else if (ctx.el('research-toggle').checked) {
    ctx.spinner.updateMessage('Researching');
    setTimeout(() => ctx.spinner.updateMessage('Analyzing sources'), 1500);
  } else {
    ctx._startTtftDisplay();
  }
  
  const researchBtn = ctx.el('research-toggle-btn');
  if (ctx.el('research-toggle').checked && researchBtn) {
    researchBtn.disabled = true;
    researchBtn.classList.remove('active');
  }
  ctx.box.appendChild(ctx.holder);
  uiModule.scrollHistory();

  const enableResearchBtn = () => {
    if (!researchBtn) return;
    researchBtn.disabled = false;
    researchBtn.classList.toggle('active', ctx.el('research-toggle').checked);
  };

  if (ctx.el('research-toggle').checked && researchBtn) {
    researchBtn.style.display = 'none';
    // Uncheck research so follow-ups don't re-research
    ctx.el('research-toggle').checked = false;
  }

  ctx._sendPerf.mark('chat_stream_post_begin');
  const res = await fetch(`${chatState.API_BASE}/api/chat_stream`, {
    method: 'POST',
    body: fd,
    headers: tzHeaders(),
    signal: ctx.abortCtrl.signal
  });
  ctx._sendPerf.mark('chat_stream_headers');
  ctx._sendPerf.report('headers_received');
  
  if (!res.ok) {
    ctx.clearResponseTimeout();
    if (res.status === 404) {
      ctx.holder.remove();
      if (sessionModule) await sessionModule.loadSessions();
      return true;
    }
    let errText = `Error ${res.status}`;
    try {
      const errBody = await res.text();
      // Show {"detail"} sentence, never raw JSON.
      let parsed = null;
      try { parsed = JSON.parse(errBody); } catch (_) {}
      const detail = parsed && (typeof parsed.detail === 'string' ? parsed.detail
        : parsed.detail?.message || parsed.error?.message || parsed.error || parsed.message);
      if (typeof detail === 'string' && detail.trim()) errText = detail.trim();
      else if (!parsed && errBody.length < 200) errText = errBody;
      if (res.status === 409 && parsed?.code === 'stale') {
        ctx.holder.remove();
        window.uiModule?.showToast?.(errText);
        window.dispatchEvent(new CustomEvent('outis:needs-you-refresh'));
        enableResearchBtn();
        return true;
      }
    } catch {}
    if (errText.includes('tool') || errText.includes('auto')) {
      errText = 'This model doesn\'t support agent tools — switched to Chat mode. Try again.';
      if (window.__outisSetChatMode) window.__outisSetChatMode('chat');
      else if (typeof Storage !== 'undefined' && Storage.KEYS) {
        const _st = Storage.getJSON(Storage.KEYS.TOGGLES, {});
        _st.mode = 'chat';
        Storage.setJSON(Storage.KEYS.TOGGLES, _st);
      }
    }
    typewriterInto(ctx.holder.querySelector('.body'), errText);
    enableResearchBtn();
    return true;
  }
  ctx.streamRunId = res.headers.get('X-Outis-Run-Id') || '';
  if (ctx.streamRunId) _rememberStreamRunId(ctx.streamSessionId, ctx.streamRunId, ctx.streamGeneration);

  const _chatLog = document.getElementById('chat-history');
  if (_chatLog) _chatLog.setAttribute('aria-busy', 'true');

  ctx.reader = res.body.getReader();
  ctx._sendPerf.mark('reader_ready');
  ctx._sendPerf.report('reader_ready');
  ctx.decoder = new TextDecoder();
}
