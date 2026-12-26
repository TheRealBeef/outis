/** Main chat: message handling, streaming. */

import '../ui/boot/storage.js';
import '../ui/theme/branding.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import '../ui/window/escMenuStack.js';
import sessionModule from './sessions.js';
import chatRenderer from './renderer.js?v=20261027b9';
import '../agent/draftCard.js?v=20261027b9';
import { PLAN_EVENT } from '../plans/card.js';
import '../plans/change.js';
import '../ui/widgets/lineDiff.js';
import '../plans/rail.js';
import '../plans/window.js';
import '../video/chip.js';
import '../storyboard/chip.js';
import '../trust/grants.js';
import './autonomy.js';
import './sendLater.js';
import '../questions/reply.js';
import './turnStatus.js';
import './tail.js';
import './stream.js?v=20261027b9';
import '../speech/tts.js';
import '../ui/widgets/markdown.js';
import '../ui/widgets/spinner.js';
import './presets.js?v=20261027b9';
import './fileHandler.js?v=20261027b9';
import '../search/settings.js';
import { documentModule } from '../ui/boot/lazyModules.js';
import * as emailInbox from '../mail/inbox.js?v=20261027b9';
import codeRunnerModule from './codeRunner.js?v=20261027b9';
import { initSlashAutocomplete } from './slashAutocomplete.js';
import '../ui/boot/lazyModules.js';
import '../vault/promptTemplates.js';
// Eager: must render while network fails.
import '../ui/widgets/typewriterInto.js';
import '../research/synapse.js?v=20260910roundlabels2';
import './streamingRenderer.js';
import './turnRendering.js?v=20261027b9';
import './branch.js';
import './summaries.js';
import { wireArrowUpRecall, getUserMessagesFromChatHistory } from './composerArrowUpRecall.js?v=20261027b9';
import './liveThinkingThrottle.js';
import './modelProvenance.js';
import './streamErrors.js';
import '../ui/window/panels.js?v=20261027b9';
import '../ui/widgets/closeIcon.js';
import '../ui/widgets/fmtTime.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import '../ui/widgets/escape.js';
import '../ui/boot/http.js';
import '../ui/widgets/placement.js';
import { chatState } from './chatState.js';
import { updateSubmitButton, _appendViewReportLink, _resumeElsewhere, _submitToolApprovalWhenIdle, approvePendingPlan, chatNeedsModel, initSlashCommands, openModelPickerForSend, sendKeepingDraft, setDisplayOverride, setHideUserBubble, setPendingContinue } from './turn/support.js';
import { _activeStreams, _getForegroundStreamState, _postExactStop, _resumeDrops, _backgroundStreams, _streamRunIds, hasActiveStream, setReattaching } from './streamRegistry.js';
import { _drainQueuedAgentRequests, _queuedAgentRequests, _queuedSessionId, _refreshQueue } from './queue.js';
import { _probeStaleLocalStream, abortCurrentRequest, detachCurrentStream } from './streamControl.js';
import { continueFrom, deleteMessage, editAIMessage, editUserMessage, openAttachment, regenerateFrom, resendUserMessage, rewriteWith } from './messageActions.js';
import { handleChatSubmit } from './turn/submit.js';
import { checkBackgroundStream, checkPendingResearch, resumeStream } from './resume.js';
import { _liveSessionModule, refreshChatContextHeader } from './contextHeader.js';
export { compactCurrentChatContext, refreshChatContextHeader } from './contextHeader.js';
export { queueStreamingComposerRequest } from './queue.js';
export { handleChatSubmit } from './turn/submit.js';
export { abortCurrentRequest, detachCurrentStream } from './streamControl.js';
export { resumeStream, checkBackgroundStream, checkPendingResearch } from './resume.js';
export { editUserMessage, resendUserMessage, regenerateFrom, deleteMessage, editAIMessage, rewriteWith, continueFrom } from './messageActions.js';
export { setDisplayOverride, setHideUserBubble, setPendingContinue, chatNeedsModel, openModelPickerForSend, sendKeepingDraft } from './turn/support.js';

  document.addEventListener('outis:tool-approval', (event) => {
    const detail = event && event.detail ? event.detail : {};
    const decision = String(detail.decision || '').toLowerCase();
    if (!detail.approval_id || !['approve', 'approve_task', 'deny'].includes(decision)) return;
    chatState._pendingToolApproval = {
      approval_id: String(detail.approval_id),
      decision,
      document_id: String(detail.document_id || ''),
      reason: decision === 'deny' ? String(detail.reason || '').slice(0, 500) : '',
    };
    _submitToolApprovalWhenIdle(chatState._pendingToolApproval.approval_id);
  });

  document.addEventListener('outis:card-resume', (event) => {
    const detail = event && event.detail ? event.detail : {};
    const kind = String(detail.kind || '');
    const id = String(detail.id || '');
    if (!['draft', 'plan_change'].includes(kind) || !id) return;
    const current = sessionModule?.getCurrentSessionId?.() || '';
    if (detail.session_id && detail.session_id !== current) {
      _resumeElsewhere(String(detail.session_id), kind, id);
      return;
    }
    chatState._pendingToolApproval = { approval_id: `resume:${kind}:${id}`, resume_kind: kind, resume_id: id, decision: '', document_id: '' };
    _submitToolApprovalWhenIdle(chatState._pendingToolApproval.approval_id);
  });


  /** Wire dependencies. */
  export function init(apiBase) {
    chatState.API_BASE = apiBase;
    initSlashCommands({ apiBase, isStreaming: () => !!_getForegroundStreamState() });
    emailInbox.init(documentModule);
    const _slashAcTa = document.getElementById('message');
    if (_slashAcTa) {
      try { initSlashAutocomplete(_slashAcTa); } catch (e) { console.warn('Slash autocomplete init failed:', e); }
      import('../entities/mention.js?v=20261027b9').then(m => {
        chatState._entityMentionMod = m;
        m.initEntityMention(_slashAcTa, { compact: true });
        return import('./contextRefs.js').then(r => {
          chatState._contextRefsMod = r;
          window.contextRefs = r;
          r.initContextRefs(_slashAcTa, m);
          return import('../automations/wizard.js');
        });
      })
        .catch(e => console.warn('Entity mentions init failed:', e));
    }
    import('../agent/personaChooser.js').then(m => m.init())
      .catch(e => console.warn('Persona chooser init failed:', e));
    import('../vault/wikiLinks.js').then(m => m.initWikiLinks())
      .catch(e => console.warn('Wiki links init failed:', e));
    import('../sandbox/notebookJobs.js').then(m => m.initNotebookJobs())
      .catch(e => console.warn('Notebook jobs init failed:', e));
    import('../lookout/index.js').then(m => m.initLookout())
      .catch(e => console.warn('Lookout init failed:', e));

    const _wireArrowUpRecall = (composer) =>
      wireArrowUpRecall(composer, () => getUserMessagesFromChatHistory(), {
        autoResize: uiModule?.autoResize,
      });

    const composer = document.getElementById('message');
    if (!_wireArrowUpRecall(composer)) {
      try { requestAnimationFrame(() => _wireArrowUpRecall(document.getElementById('message'))); } catch (_) {}
      setTimeout(() => _wireArrowUpRecall(document.getElementById('message')), 250);
    }
  }

  window.addEventListener(PLAN_EVENT, (e) => {
    if (e?.detail?.status !== 'dropped') return;
    setTimeout(() => {
      if (_queuedAgentRequests.some(item => item.sessionId === _queuedSessionId())) _drainQueuedAgentRequests();
    }, 0);
  });

  function _markCompactPre(pre) {
    if (pre.classList.contains('doc-editor-highlight')) { pre.classList.remove('pre-compact'); return; }
    const code = pre.querySelector('code');
    if (!code) return;
    const txt = code.textContent || '';
    const lines = txt.replace(/\n+$/, '').split('\n');
    const compact = lines.length <= 1 && txt.length < 200;
    pre.classList.toggle('pre-compact', compact);
  }
  function _scanCompactPres(root) {
    if (!root || !root.querySelectorAll) return;
    root.querySelectorAll('pre').forEach(_markCompactPre);
  }
  // Global observer tags any added <pre>.
  (function _initCompactPreObserver() {
    if (window._cmpPreObserverWired) return;
    window._cmpPreObserverWired = true;
    _scanCompactPres(document.body);
    const obs = new MutationObserver((muts) => {
      for (const m of muts) {
        for (const n of m.addedNodes) {
          if (n.nodeType !== 1) continue;
          if (n.tagName === 'PRE') _markCompactPre(n);
          if (n.querySelectorAll) _scanCompactPres(n);
          if (n.querySelector?.('table') || n.tagName === 'TABLE') _queueTableScan();
        }
      }
    });
    obs.observe(document.body, { childList: true, subtree: true });
  })();

  let _tableScanQueued = false;
  function _markTableEnd(t) {
    t.classList.toggle('md-table-end', t.scrollLeft + t.clientWidth >= t.scrollWidth - 2);
  }
  function _queueTableScan() {
    if (_tableScanQueued) return;
    _tableScanQueued = true;
    requestAnimationFrame(() => {
      _tableScanQueued = false;
      document.querySelectorAll('#chat-history .msg table').forEach((t) => {
        const wide = t.scrollWidth > t.clientWidth + 2;
        t.classList.toggle('md-table-scroll', wide);
        if (wide) _markTableEnd(t);
      });
    });
  }
  document.addEventListener('scroll', (e) => {
    const t = e.target;
    if (t?.tagName === 'TABLE' && t.classList.contains('md-table-scroll')) _markTableEnd(t);
  }, { capture: true, passive: true });
  window.addEventListener('resize', _queueTableScan, { passive: true });

  /** Init event listeners. */
  export function initListeners() {
    document.addEventListener('click', (e) => {
      const btn = e.target.closest('.copy-code');
      if (!btn) return;
      e.stopPropagation();
      const code = btn.getAttribute('data-code');
      if (code && uiModule) {
        uiModule.copyToClipboard(code);
        const origHTML = btn.innerHTML;
        const isCompact = !!btn.closest('pre.pre-compact');
        if (!isCompact) {
          btn.innerHTML = svgIcon('check', { size: 14 });
        }
        btn.classList.add('copied');
        btn.dataset.state = 'copied';
        setTimeout(() => {
          if (!isCompact) btn.innerHTML = origHTML;
          btn.classList.remove('copied');
          delete btn.dataset.state;
        }, 1500);
      }
    });

    document.addEventListener('click', (e) => {
      const btn = e.target.closest('.run-code');
      if (!btn) return;
      e.stopPropagation();
      if (codeRunnerModule) codeRunnerModule.run(btn);
    });

    document.addEventListener('click', (e) => {
      const btn = e.target.closest('.edit-code');
      if (!btn) return;
      e.stopPropagation();
      const pre = btn.closest('pre');
      if (!pre) return;
      const codeEl = pre.querySelector('code');
      if (!codeEl) return;
      const isEditing = codeEl.contentEditable !== 'false' && codeEl.contentEditable !== 'inherit';
      if (isEditing) {
        codeEl.contentEditable = 'false';
        codeEl.classList.remove('editing');
        pre.classList.remove('editing');
        const newCode = codeEl.textContent;
        const copyBtn = pre.querySelector('.copy-code');
        if (copyBtn) copyBtn.setAttribute('data-code', newCode);
        const runBtn = pre.querySelector('.run-code');
        if (runBtn) runBtn.setAttribute('data-code', newCode);
        btn.innerHTML = svgIcon('square-pen', { size: 14 });
        btn.title = 'Edit';
        btn.classList.remove('active');
      } else {
        try { codeEl.contentEditable = 'plaintext-only'; } catch (_) { /* unsupported value */ }
        if (codeEl.contentEditable !== 'plaintext-only') codeEl.contentEditable = 'true';
        codeEl.classList.add('editing');
        pre.classList.add('editing');
        try { codeEl.focus({ preventScroll: true }); } catch (_) { codeEl.focus(); }
        btn.innerHTML = svgIcon('check', { size: 14 });
        btn.title = 'Done editing';
        btn.classList.add('active');
      }
    });

    document.addEventListener('click', (e) => {
      if (e.target.closest('.copy-code, .edit-code, .run-code')) return;
      const pre = e.target.closest('pre');
      if (!pre || !pre.querySelector('.copy-code')) return;
      if (pre.classList.contains('editing')) return;
      pre.classList.toggle('buttons-hidden');
    });

    document.addEventListener('mouseenter', (e) => {
      if (window.matchMedia('(max-width: 768px)').matches) return;
      const pre = e.target.closest ? e.target.closest('pre') : null;
      if (!pre || pre.dataset.btnPosComputed) return;
      const rect = pre.getBoundingClientRect();
      const threshold = window.innerHeight * 0.35;
      const isBottom = rect.top < threshold;
      const copyBtn = pre.querySelector('.copy-code');
      if (copyBtn) copyBtn.classList.toggle('bottom', isBottom);
      const editBtn = pre.querySelector('.edit-code');
      if (editBtn) editBtn.classList.toggle('bottom', isBottom);
      const runBtn = pre.querySelector('.run-code');
      if (runBtn) runBtn.classList.toggle('bottom', isBottom);
      pre.dataset.btnPosComputed = '1';
    }, true);

    // Hidden tab may throttle; detached run authoritative, so visibility never aborts it. Probe unlocks composer
    // only if server has no run.
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState !== 'visible') {
        for (const active of _activeStreams.values()) active.wasAway = true;
        return;
      }
      _refreshQueue();
      _probeStaleLocalStream().then(() => {
        _drainQueuedAgentRequests();
      }).catch(err => {
        console.warn('[tab-recovery] Server status probe failed:', err);
      });
    });

    if (window.innerWidth <= 768) {
      const msgInput = document.getElementById('message');
      if (msgInput) {
        msgInput.addEventListener('focus', () => {
          const ws = document.getElementById('welcome-screen');
          if (ws && !ws.classList.contains('hidden')) {
            ws.classList.add('kb-hidden');
          }
        });
        msgInput.addEventListener('blur', () => {
          const ws = document.getElementById('welcome-screen');
          if (ws && !ws.classList.contains('hidden')) {
            setTimeout(() => {
              if (document.activeElement !== msgInput) {
                ws.classList.remove('kb-hidden');
              }
            }, 200);
          }
        });
      }
      if (window.visualViewport) {
        window.visualViewport.addEventListener('resize', () => {
          document.documentElement.style.setProperty('--vh', window.visualViewport.height + 'px');
        });
        document.documentElement.style.setProperty('--vh', window.visualViewport.height + 'px');
      }
    }

    if (document.wasDiscarded) {
      console.warn('[tab-recovery] Tab was discarded by browser — reloading session');
      setTimeout(() => {
        var _sid = sessionModule && sessionModule.getCurrentSessionId();
        if (_sid) sessionModule.selectSession(_sid);
      }, 500);
    }
  }

  const chatModule = {
    init,
    initListeners,
    openAttachment,
    addMessage: chatRenderer.addMessage,
    displayMetrics: chatRenderer.displayMetrics,
    handleChatSubmit,
    chatNeedsModel,
    openModelPickerForSend,
    abortCurrentRequest,
    detachCurrentStream,
    checkBackgroundStream,
    resumeStream,
    hideWelcomeScreen: chatRenderer.hideWelcomeScreen,
    showWelcomeScreen: chatRenderer.showWelcomeScreen,
    checkPendingResearch,
    getImageCost: chatRenderer.getImageCost,
    setDisplayOverride,
    setHideUserBubble,
    setPendingContinue,
    sendKeepingDraft,
    approvePendingPlan,
    regenerateFrom,
    editUserMessage,
    editAIMessage,
    resendUserMessage,
    deleteMessage,
    rewriteWith,
    continueFrom,
    _appendViewReportLink,
    hasActiveStream,
    isStreaming: () => chatState.isStreaming,
    isSending: () => !!chatState._sendInFlight,
    ownsStream: (sid) => !!chatState._sendInFlight || _activeStreams.has(sid) || chatState._streamSessionId === sid,
    reattachStart: (sid) => setReattaching(sid, true),
    reattachDone: (sid) => {
      setReattaching(sid, false);
      if (sid === _queuedSessionId() && !hasActiveStream(sid)) {
        if (!chatState.isStreaming) updateSubmitButton('idle', document.querySelector('.send-btn'));
        _drainQueuedAgentRequests();
      }
    },
    runsDetached: (sid) => _backgroundStreams.get(sid)?.status === 'running',
    dropResume: (sid) => { const fn = _resumeDrops.get(sid); if (!fn) return false; _resumeDrops.delete(sid); fn(); return true; },
    knowsRunOf: (sid) => !!(sid && _streamRunIds.get(sid)),
    stopRunOf: (sid) => {
      const runId = sid && _streamRunIds.get(sid);
      return runId ? _postExactStop(sid, runId) : null;
    },
    openContextSettings: async () => {
      const pill = document.getElementById('chat-context-pill');
      if (pill && !pill.hidden) {
        pill.click();
        return true;
      }
      const sm = _liveSessionModule();
      if (sm?.hasPendingChat?.() && sm?.materializePendingSession) {
        try {
          const materialized = await sm.materializePendingSession();
          if (materialized) {
            await refreshChatContextHeader('open-context-settings');
            if (pill && !pill.hidden) {
              pill.click();
              return true;
            }
          }
        } catch (_) {}
      }
      return false;
    },
  };

  if (!window.__outis_thread_click_bound) {
	    document.body.addEventListener('click', (e) => {
      const cont = e.target.closest('.server-check-continue');
      if (cont) {
        e.preventDefault();
        e.stopPropagation();
        chatRenderer.continueCutOffAnswer(cont);
        return;
      }
      const retry = e.target.closest('.server-check-retry');
      if (retry) {
        e.preventDefault();
        e.stopPropagation();
        chatRenderer.retryFailedTurn(retry);
        return;
      }
      const jump = e.target.closest('.server-check-jump');
      if (jump) {
        e.preventDefault();
        chatRenderer.jumpToServerCheckCall(jump);
        return;
      }
      const header = e.target.closest('.agent-thread-header');
      if (!header) return;
      if (e.target.closest('.agent-thread-header-link')) return;
      const node = header.closest('.agent-thread-node');
      if (!node) return;
      const opened = node.classList.toggle('open');
      if (opened) {
        const thread = node.closest('.agent-thread');
        const pendingCard = thread?.nextElementSibling;
        if (pendingCard?.classList.contains('ask-user-card')) {
          requestAnimationFrame(() => pendingCard.scrollIntoView({ behavior: 'smooth', block: 'nearest' }));
        }
      }
    });
    window.__outis_thread_click_bound = true;
  }

  export default chatModule;
  window.chatModule = chatModule;
