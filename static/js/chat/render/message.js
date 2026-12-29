import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { BRAND_NAME } from '../../ui/theme/branding.js';
import markdownModule from '../../ui/widgets/markdown.js';
import { generatedImageResult } from '../generatedImageResult.js';
import { lastChatChild } from '../tail.js';
import { renderDraftCard } from '../../agent/draftCard.js?v=20261027b9';
import { renderPlanCard } from '../../plans/card.js';
import { renderPlanChangeCard } from '../../plans/change.js';
import { buildRefCards } from '../contextRefs.js';
import { buildSummaryMarker, buildCompactionMarker } from '../summaries.js';
import { stripAskAnswersJson } from '../../agent/askUserForm.js';
import { hasAnswers, answersHtml } from '../../projects/answerBubble.js';
import { fmtTime, fmtDateTime, parseTime } from '../../ui/widgets/fmtTime.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { USER_MODE_AGENT_ICON, USER_MODE_CHAT_ICON, _lazy } from './shared.js';
import { _settleContinueButtons, appendServerCheck, liftLegacyServerCheck } from './serverCheck.js';
import { createMsgFooter, createUserMsgFooter, displayMetrics, hideWelcomeScreen } from './footer.js';
import { _answerAskUserCards, mergeApprovedRun, renderAskUserCard } from './askUser.js';
import { _appendSteerBubbles, _historyToolNode, _renderAssistantBody, _steerByRound, buildContinuationLine, buildInjectedContextNode, buildStoppedIndicator } from './toolCards.js';
import { _appendReportButton, buildFindingsBox, buildSourcesBox, resolveDocumentPlaceholderLinks } from './links.js';
import { applyModelColor, modelRouteLabel, replyModelPair, sameModelName } from './models.js';
import { buildAttachCards, buildImageBubble } from './attachments.js';
import { stripToolBlocks } from './textClean.js';

/** Timestamp span for role labels; given ISO / Date / epoch-ms, else now. */
export function roleTimestamp(when) {
  const ts = document.createElement('span');
  ts.className = 'role-timestamp';
  let d;
  if (when instanceof Date) d = when;
  else if (typeof when === 'number') d = new Date(when);
  else if (typeof when === 'string' && when) d = parseTime(when) || new Date(NaN);
  else d = new Date();
  if (isNaN(d.getTime())) d = new Date();
  else if (when) ts.dataset.at = d.toISOString();
  ts.textContent = fmtTime(d);
  ts.title = fmtDateTime(d);
  return ts;
}

function userModePill(metadata) {
  const mode = String(metadata?.interaction_mode || metadata?.mode || '').toLowerCase();
  if (mode !== 'agent' && mode !== 'chat' && mode !== 'research') return null;
  const pill = document.createElement('span');
  pill.className = 'user-mode-pill user-mode-pill-' + mode;
  if (mode === 'agent' || mode === 'chat') {
    pill.innerHTML = mode === 'agent' ? USER_MODE_AGENT_ICON : USER_MODE_CHAT_ICON;
    pill.setAttribute('aria-label', mode === 'agent' ? 'Agent mode' : 'Chat mode');
  } else {
    pill.textContent = 'research';
  }
  pill.title = metadata?.auto_escalated
    ? 'Auto-promoted from chat for this tool request'
    : `Sent in ${mode} mode`;
  if (metadata?.auto_escalated) pill.dataset.auto = 'true';
  return pill;
}

export function setUserModePill(messageEl, mode, autoEscalated) {
  if (!messageEl) return;
  const role = messageEl.querySelector?.('.role');
  if (!role) return;
  role.querySelectorAll('.user-mode-pill').forEach(el => el.remove());
  const pill = userModePill({
    interaction_mode: mode,
    auto_escalated: !!autoEscalated,
  });
  if (pill) role.appendChild(pill);
}

export function addMessage(role, content, modelName, metadata) {
  try { _settleContinueButtons(role, content); } catch (_) {}
  let notes = role === 'assistant' && metadata && Array.isArray(metadata.server_check) ? metadata.server_check : null;
  if (role === 'assistant' && !notes && typeof content === 'string') {
    const lifted = liftLegacyServerCheck(content);
    if (lifted.notes.length) {
      content = lifted.text;
      notes = lifted.notes;
      if (metadata && Array.isArray(metadata.round_texts) && metadata.round_texts.length) {
        const rounds = [...metadata.round_texts];
        const lastIdx = rounds.length - 1;
        if (typeof rounds[lastIdx] === 'string') rounds[lastIdx] = liftLegacyServerCheck(rounds[lastIdx]).text;
        metadata = { ...metadata, round_texts: rounds };
      }
    }
  }
  const result = _addMessageCore(role, content, modelName, metadata);
  if (role === 'assistant' && result?.classList && metadata?.goal_summary) {
    result.classList.add('msg-goal-summary');
    result.dataset.goalStatus = String(metadata.goal_summary.status || '');
  }
  if (notes && notes.length && result) {
    try { appendServerCheck(document.getElementById('chat-history'), notes); } catch (e) { console.error('Server check render failed', e); }
  }
  if (role === 'assistant' && result && Array.isArray(metadata?.action_cards)) {
    const box = document.getElementById('chat-history');
    metadata.action_cards.forEach(d => {
      if (d && typeof d === 'object' && d.draft_id) {
        try { renderDraftCard(d, { root: box }); } catch (e) { console.error('Action card render failed', e); }
      }
    });
  }
  return result;
}

function _addMessageCore(role, content, modelName, metadata) {
  try {
    hideWelcomeScreen();
    const box = document.getElementById('chat-history');
    if (!box) { console.error('Chat history element not found'); return; }

    if (role === 'user') _answerAskUserCards(box, Array.isArray(content) ? markdownModule.renderContent(content) : content);
    if (role === 'user') box.querySelectorAll('.image-guard-card').forEach(n => n.remove());

    var esc = uiModule.esc;
    const textRaw = Array.isArray(content) ? markdownModule.renderContent(content) : content;
    if (role === 'assistant' && Array.isArray(metadata?.lookout_notes) && metadata.lookout_notes.length) {
      const live = buildInjectedContextNode(metadata.lookout_notes.map(n => ({ ...n, live: true })));
      if (live) { live.classList.add('injected-context-live'); box.appendChild(live); }
    }
    if (role === 'assistant' && metadata && metadata.continuation && typeof metadata.continuation === 'object') {
      box.appendChild(buildContinuationLine(metadata.continuation));
    }
    const steerRounds = role === 'assistant' ? _steerByRound(metadata) : new Map();
    const _multiBubble = role === 'assistant' && metadata && (
      (Array.isArray(metadata.tool_events) && metadata.tool_events.length > 0)
      || (Array.isArray(metadata.round_texts) && metadata.round_texts.length > 1));
    if (steerRounds.size && !_multiBubble) {
      for (const r of [...steerRounds.keys()].sort((a, b) => a - b)) _appendSteerBubbles(box, steerRounds.get(r));
      steerRounds.clear();
    }

    // ── Agent multi-bubble reconstruction from saved metadata ───────
    if (
      role === 'assistant'
      && metadata
      && (
        (Array.isArray(metadata.tool_events) && metadata.tool_events.length > 0)
        || (Array.isArray(metadata.round_texts) && metadata.round_texts.length > 1)
      )
    ) {
      let roundTexts = metadata.round_texts || [];
      const toolEvents = metadata.tool_events || [];
      const replacesTurn = metadata.replacement_scope === 'turn'
        && ['structured', 'streamed'].includes(metadata.render_owner);
      if (replacesTurn) {
        // Persisted content owns answer; round metadata owns chronology (drafts never answers).
        roundTexts = (Array.isArray(roundTexts) ? roundTexts : []).map(text =>
          markdownModule.extractThinkingBlocks(markdownModule.normalizeThinkingMarkup(String(text || '')))
            .thinkingBlocks.map(thinking => markdownModule.wrapReasoning(thinking)).join('\n')
        );
        const finalIndex = Math.max(roundTexts.length, ...toolEvents.map(event => Number(event.round ?? 1) || 0));
        roundTexts.length = finalIndex + 1;
        roundTexts[finalIndex] = typeof textRaw === 'string' ? textRaw : '';
      } else if (metadata?._fromHistory && typeof textRaw === 'string' && textRaw.trim()) {
        roundTexts = Array.isArray(roundTexts) ? [...roundTexts] : [];
        let lastTextIdx = -1;
        for (let i = roundTexts.length - 1; i >= 0; i--) {
          if (String(roundTexts[i] || '').trim()) {
            lastTextIdx = i;
            break;
          }
        }
        if (lastTextIdx >= 0) {
          roundTexts[lastTextIdx] = textRaw;
        } else {
          roundTexts.push(textRaw);
        }
      } else if (
        roundTexts.length === 1
        && typeof textRaw === 'string'
        && textRaw.trim()
        && textRaw !== roundTexts[0]
      ) {
        roundTexts = [textRaw];
      }
      const roundModels = metadata.round_models || [];
      const roundEndpointIds = metadata.round_endpoint_ids || [];
      const roundEndpointLabels = metadata.round_endpoint_labels || [];
      let pendingAskUser = null;
      const questionCards = [];
      const draftCards = [];
      const planCards = [];
      const vaultProposals = [];
      const wikiRewrites = [];
      const storyboardCards = [];
      const videoCards = [];
      const vaultReveals = [];
      const planChanges = [];
      let imageGuard = null;
      let lastWrap = null;
      let firstMsgAi = null;
      let lastMsgAi = null;

      const approvalRecords = [];
      for (const ev of toolEvents) {
        const ask = ev && ev.ask_user;
        if (ask && ask.kind === 'tool_approval' && ask.resolved) approvalRecords.push(ask);
      }
      const historyRoot = box.id === 'chat-history' ? box : (document.getElementById('chat-history') || box);
      const toolsByRound = {};
      for (const ev of toolEvents) {
        if (ev && ev.approved && ev.approval_digest && mergeApprovedRun(ev, historyRoot)) continue;
        const r = ev.round ?? 1;
        if (!toolsByRound[r]) toolsByRound[r] = [];
        toolsByRound[r].push(ev);
      }

      const toolRounds = Object.keys(toolsByRound).map(Number);
      const roundThinking = Array.isArray(metadata.round_thinking) ? metadata.round_thinking.map(t => String(t || '').trim()) : [];
      if (!roundThinking.some(Boolean) && metadata.thinking
          && !roundTexts.some(t => markdownModule.extractThinkingBlocks(String(t || '')).thinkingBlocks.length)) {
        roundThinking[0] = String(metadata.thinking);
      }
      const maxRound = Math.max(toolRounds.length ? Math.max(...toolRounds) : 0, roundTexts.length, roundThinking.length);

      const firstRound = (toolsByRound[0] || []).length ? 0 : 1;
      for (let roundNum = firstRound; roundNum <= maxRound; roundNum++) {
        const r = roundNum - 1;
        const _steerHere = [...steerRounds.keys()].filter(k => k <= roundNum).sort((a, b) => a - b);
        for (const k of _steerHere) {
          _appendSteerBubbles(box, steerRounds.get(k));
          steerRounds.delete(k);
          lastWrap = lastChatChild(box);
        }
	        let txt = r >= 0
	          ? resolveDocumentPlaceholderLinks((roundTexts[r] || '').trim(), metadata)
	          : '';
        if (r >= 0 && roundThinking[r]) {
          txt = markdownModule.wrapReasoning(roundThinking[r], roundThinking.findIndex(Boolean) === r ? metadata.thinking_time : null)
            + (txt ? '\n\n' + txt : '');
        }

        if (txt) {
          const wrap = document.createElement('div');
          wrap.className = 'msg msg-ai' + (r > 0 ? ' msg-continuation' : '');
          const storedAt = storedIso(metadata?.timestamp);
          if (storedAt) wrap.dataset.at = storedAt;
          const roleEl = document.createElement('div');
          roleEl.className = 'role';
          const pair = replyModelPair(modelName, metadata);
          const contModel = roundModels[r] || pair.actualModel || pair.requestedModel;
          const contEndpointId = r < roundEndpointIds.length
            ? roundEndpointIds[r]
            : pair.actualEndpointId;
          const contEndpointLabel = r < roundEndpointLabels.length
            ? roundEndpointLabels[r]
            : pair.actualEndpointLabel;
          roleEl.textContent = modelRouteLabel(
            pair.requestedModel,
            contModel,
            pair.requestedEndpointLabel,
            contEndpointLabel,
            pair.requestedEndpointId,
            contEndpointId,
          );
          if (
            pair.requestedModel
            && contModel
            && (
              !sameModelName(pair.requestedModel, contModel)
              || (pair.requestedEndpointId && contEndpointId && pair.requestedEndpointId !== contEndpointId)
            )
          ) {
            roleEl.title = pair.requestedModel + ' -> ' + contModel
              + ' (' + pair.requestedEndpointLabel + ' -> ' + contEndpointLabel + ')';
          }
          applyModelColor(roleEl, contModel);
          if (r === 0) roleEl.appendChild(roleTimestamp(metadata?.timestamp));
          wrap.appendChild(roleEl);
          const body = document.createElement('div');
          body.className = 'body';
          var agentSourcesPrefix = '';
          var isLastTextRound = true;
          for (let rr = r + 1; rr < maxRound; rr++) {
            if ((roundTexts[rr] || '').trim()) { isLastTextRound = false; break; }
          }
          var agentFindingsSuffix = '';
          if (isLastTextRound && metadata?.web_sources?.length) {
            agentSourcesPrefix = buildSourcesBox(metadata.web_sources, 'web');
          } else if (isLastTextRound && metadata?.research_sources?.length) {
            agentSourcesPrefix = buildSourcesBox(metadata.research_sources, 'research');
          }
          if (isLastTextRound && metadata?.research_findings?.length) {
            agentFindingsSuffix = buildFindingsBox(metadata.research_findings);
          }
          body.innerHTML = agentSourcesPrefix + markdownModule.processWithThinking(markdownModule.squashOutsideCode(txt)) + agentFindingsSuffix;
          wrap.appendChild(body);
          wrap.dataset.raw = txt;
          if (metadata?._db_id) wrap.dataset.dbId = metadata._db_id;
          box.appendChild(wrap);
          lastWrap = wrap;
          if (!firstMsgAi) firstMsgAi = wrap;
          lastMsgAi = wrap;
        }

        const roundTools = toolsByRound[roundNum] || [];
        if (roundTools.length > 0) {
          let threadWrap = null;
          if (!txt && lastWrap && lastWrap.classList.contains('agent-thread')) {
            threadWrap = lastWrap;
          } else {
            threadWrap = document.createElement('div');
            threadWrap.className = 'agent-thread';
            if (txt) threadWrap.classList.add('has-top');
            box.appendChild(threadWrap);
          }
          for (const ev of roundTools) {
            if (ev.ask_user && ev.ask_user.question_id && ev.ask_user.kind !== 'tool_approval') questionCards.push(ev.ask_user);
            else if (ev.ask_user && !ev.ask_user.resolved) pendingAskUser = ev.ask_user;
            if (ev.draft && typeof ev.draft === 'object') draftCards.push(ev.draft);
            if (ev.plan_card && typeof ev.plan_card === 'object') planCards.push(ev.plan_card);
            if (ev.vault_proposal && typeof ev.vault_proposal === 'object') vaultProposals.push(ev.vault_proposal);
            if (ev.wiki_rewrite && typeof ev.wiki_rewrite === 'object') wikiRewrites.push(ev.wiki_rewrite);
            if (ev.storyboard_card && typeof ev.storyboard_card === 'object') storyboardCards.push(ev.storyboard_card);
            if (ev.video_card && typeof ev.video_card === 'object') videoCards.push(ev.video_card);
            if (ev.vault_reveal && typeof ev.vault_reveal === 'object') vaultReveals.push(ev.vault_reveal);
            if (ev.plan_change && typeof ev.plan_change === 'object') planChanges.push(ev.plan_change);
            if (ev.image_guard && typeof ev.image_guard === 'object') imageGuard = ev.image_guard;
            const node = _historyToolNode(ev);
            threadWrap.appendChild(node);
          }
          const nextTxt = (roundTexts[r + 1] || '').trim();
          if (nextTxt) threadWrap.classList.add('has-bottom');
          lastWrap = threadWrap;

          for (const ev of roundTools) {
            const image = generatedImageResult(ev);
            if (image) {
              box.appendChild(buildImageBubble(image.image_url, image.image_prompt, image.image_model, image.image_size, image.image_quality, image.image_id, !!image.visual_draft));
            }
            for (const p of (Array.isArray(ev.message_card?.attachments) ? ev.message_card.attachments : [])) {
              const key = String((p?.kind === 'gallery' && p.id) || p?.url || '');
              if (!key || Array.from(box.querySelectorAll('.generated-image-wrap')).some(el => el.dataset.imageKey === key)) continue;
              box.appendChild(buildImageBubble(p.url, p.alt || '', p.model || '', p.size || '', '', p.kind === 'gallery' ? p.id : '', false));
            }
          }
        }
      }

      for (const k of [...steerRounds.keys()].sort((a, b) => a - b)) {
        _appendSteerBubbles(box, steerRounds.get(k));
        lastWrap = lastChatChild(box);
      }
      steerRounds.clear();
      if (role === 'assistant' && metadata?.stopped && !(lastMsgAi && lastWrap === lastMsgAi)) {
        const stopWrap = document.createElement('div');
        stopWrap.className = 'msg msg-ai' + (lastMsgAi ? ' msg-continuation' : '');
        const stopAt = storedIso(metadata?.timestamp);
        if (stopAt) stopWrap.dataset.at = stopAt;
        const stopRole = document.createElement('div');
        stopRole.className = 'role';
        const stopPair = replyModelPair(modelName, metadata);
        stopRole.textContent = modelRouteLabel(
          stopPair.requestedModel, stopPair.actualModel || stopPair.requestedModel,
          stopPair.requestedEndpointLabel, stopPair.actualEndpointLabel,
          stopPair.requestedEndpointId, stopPair.actualEndpointId,
        );
        applyModelColor(stopRole, stopPair.actualModel || stopPair.requestedModel);
        const stopBody = document.createElement('div');
        stopBody.className = 'body';
        stopWrap.appendChild(stopRole);
        stopWrap.appendChild(stopBody);
        stopWrap.dataset.raw = typeof textRaw === 'string' ? textRaw : '';
        if (metadata?._db_id) stopWrap.dataset.dbId = metadata._db_id;
        box.appendChild(stopWrap);
        lastWrap = stopWrap;
        lastMsgAi = stopWrap;
      }
      if (role === 'assistant' && metadata?.stopped && lastMsgAi) {
        (lastMsgAi.querySelector('.body') || lastMsgAi).appendChild(buildStoppedIndicator(lastMsgAi, metadata));
      }
      const firstWrap = lastMsgAi || lastWrap;
      if (firstWrap && firstWrap.classList.contains('msg-ai')) {
        if (metadata?.memories_used?.length) firstWrap._memoriesUsed = metadata.memories_used;
        firstWrap.appendChild(createMsgFooter(firstWrap));
        if (metadata) displayMetrics(firstWrap, metadata);
      }

      if (window.hljs) {
        box.querySelectorAll('pre code:not(.hljs)').forEach(b => window.hljs.highlightElement(b));
      }
      if (markdownModule.renderMermaid) markdownModule.renderMermaid(box);
      approvalRecords.forEach(a => renderAskUserCard(a, { root: box, focus: false, scroll: false }));
      questionCards.forEach(q => renderAskUserCard(q, { root: box, focus: false, scroll: false }));
      if (pendingAskUser) {
        renderAskUserCard(pendingAskUser, { focus: false, scroll: false });
      }
      draftCards.forEach(d => renderDraftCard(d, { root: box }));
      planCards.forEach(p => renderPlanCard(p, { root: box }));
      if (vaultProposals.length || vaultReveals.length) {
        import('../../trust/keyVault.js').then((m) => {
          vaultProposals.forEach(p => m.renderProposalCard(box, p, { check: true }));
          vaultReveals.forEach(r => m.renderRevealCard(box, r, { check: true }));
        }).catch(e => console.warn('[vault] card', e));
      }
      planChanges.forEach(c => renderPlanChangeCard(c, { root: box }));
      if (imageGuard && metadata?._fromHistory) {
        const after = lastChatChild(box);
        import('../../models/imageGuard.js').then(m => m.restoreImageGuardCard(imageGuard, box, after))
          .catch(e => console.warn('[image guard] card', e));
      }
      if (wikiRewrites.length) {
        import('../../vault/rewriteCard.js').then((m) => wikiRewrites.forEach(r => m.renderRewriteCard(box, r)))
          .catch(e => console.warn('[wiki] rewrite card', e));
      }
      const cardSlot = () => { const s = document.createElement('div'); s.className = 'sb-card-slot'; s.hidden = true; box.appendChild(s); return s; };
      if (storyboardCards.length) {
        const slots = storyboardCards.map(cardSlot);
        import('../../storyboard/card.js').then((m) => storyboardCards.forEach((c, i) => m.renderStoryboardCard(box, c, { slot: slots[i] })))
          .catch(e => console.warn('[storyboard] card', e));
      }
      if (videoCards.length) {
        const slots = videoCards.map(cardSlot);
        import('../../video/card.js').then((m) => videoCards.forEach((c, i) => m.renderVideoCard(box, c, { slot: slots[i] })))
          .catch(e => console.warn('[video] card', e));
      }
      return lastWrap;
    }

    // ── Wake-task / supervisor check-in ─────────────────────────────
    if (metadata?.wake_check_in || metadata?.hidden_from_user_view) {
      return null;
    }

    if (role === 'system' && metadata?.compaction_event) {
      const marker = buildCompactionMarker(String(textRaw || ''), metadata);
      box.appendChild(marker);
      return marker;
    }
    if (role === 'system' && metadata?.compacted) {
      const marker = buildSummaryMarker(String(textRaw || ''), metadata);
      box.appendChild(marker);
      return marker;
    }
    if (role === 'system' && metadata?.handoff && window.personaChooser?.buildHandoffCard) {
      const card = window.personaChooser.buildHandoffCard({ ...metadata.handoff, _db_id: metadata._db_id });
      box.appendChild(card);
      return card;
    }

    if (role === 'system' && metadata?.chat_type && window.chatType) {
      const line = window.chatType.buildLine({ ...metadata.chat_type, _db_id: metadata._db_id });
      box.appendChild(line);
      return line;
    }

    if (role === 'system' && metadata?.research_spinoff_from) {
      const wrap = document.createElement('div');
      wrap.className = 'msg msg-ai';
      const roleEl = document.createElement('div');
      roleEl.className = 'role';
      roleEl.textContent = 'Research Context';
      const body = document.createElement('div');
      body.className = 'content';
      body.innerHTML = markdownModule.createCollapsible(String(textRaw || ''), 'Research Context', true);
      const hint = document.createElement('div');
      hint.className = 'research-context-continue-hint';
      hint.innerHTML = 'Continue conversation below ' + svgIcon('chevron-down', { size: 12 });
      body.appendChild(hint);
      wrap.appendChild(roleEl);
      wrap.appendChild(body);
      box.appendChild(wrap);
      return wrap;
    }

    // ── Standard single-bubble message ──────────────────────────────
    const wrap = document.createElement('div');
    wrap.className = 'msg ' + (role === 'user' ? 'msg-user' : 'msg-ai');
    if (role === 'user') {
      const endAt = storedIso(metadata?.turn_end_at);
      if (endAt) wrap.dataset.turnEndAt = endAt;
      if (endAt && metadata?.turn_end === 'error') {
        wrap.dataset.turnEnd = 'error';
        const why = typeof metadata.turn_end_error === 'string' ? metadata.turn_end_error.trim().slice(0, 240) : '';
        if (why) wrap.dataset.turnEndError = why;
      }
    } else {
      const at = storedIso(metadata?.timestamp);
      if (at) wrap.dataset.at = at;
    }
    if (role === 'assistant' && metadata?.persona?.id) {
      wrap.dataset.personaId = String(metadata.persona.id);
      wrap.dataset.personaName = String(metadata.persona.name || '');
    }

    const r = document.createElement('div');
    r.className = 'role';
    const isSlash = metadata?.source === 'slash';
    if (isSlash) wrap.dataset.source = 'slash';
    const isCompacted = metadata?.compacted;
    const replyModels = replyModelPair(modelName, metadata);
    const resolvedModel = replyModels.actualModel || replyModels.requestedModel;
    var _roleText = role === 'user' ? 'You' : (isSlash || isCompacted) ? BRAND_NAME : modelRouteLabel(
      replyModels.requestedModel,
      resolvedModel,
      replyModels.requestedEndpointLabel,
      replyModels.actualEndpointLabel,
      replyModels.requestedEndpointId,
      replyModels.actualEndpointId,
    );
    if (role === 'assistant' && !isSlash && !isCompacted && !resolvedModel && metadata?.persona?.name) {
      _roleText = String(metadata.persona.name);
    }
    if (role === 'assistant' && (metadata?.research || metadata?.research_clarification)) {
      _roleText += ' (Research)';
    }
    if (metadata?.group_model && role !== 'user') {
      _roleText = metadata.group_model;
    }
    if (role === 'user' && (metadata?.automation_run || metadata?.source === 'cron')) _roleText = 'Automation prompt';
    r.textContent = _roleText;
    if (role === 'user') {
      const pill = userModePill(metadata);
      if (pill) r.appendChild(pill);
    }
    if (role !== 'user') {
      const endpointChanged = Boolean(
        replyModels.requestedEndpointId
        && replyModels.actualEndpointId
        && replyModels.requestedEndpointId !== replyModels.actualEndpointId
      );
      if (!isSlash && !isCompacted && replyModels.requestedModel && resolvedModel && (!sameModelName(replyModels.requestedModel, resolvedModel) || endpointChanged)) {
        r.title = replyModels.requestedModel + ' -> ' + resolvedModel
          + ' (' + replyModels.requestedEndpointLabel + ' -> ' + replyModels.actualEndpointLabel + ')';
      }
      if (!isSlash && !isCompacted) applyModelColor(r, resolvedModel);
      r.appendChild(roleTimestamp(metadata?.timestamp));
    }

    const b = document.createElement('div');
    b.className = 'body';

    let text = markdownModule.squashOutsideCode(stripToolBlocks(textRaw || ''));
    if (role === 'user') text = stripAskAnswersJson(text);
    if (role === 'assistant') {
      text = resolveDocumentPlaceholderLinks(text, metadata);
    }

    const attachments = metadata?.attachments;
    const _visionBlocks = [];
    if (role === 'user') {
      text = text.replace(
        /\n*\[Image: ([^\]]+)\]\n([\s\S]*?)(?=\n*\[Image: |\n*\[Image attached: |\n*=== File: |\n*\[PDF content\]:|$)/g,
        (_m, name, desc) => { const d = desc.trim(); if (d) _visionBlocks.push({ name: name, desc: d }); return ''; }
      );
    }
    if (role === 'user' && attachments?.length) {
      // ── File: ... ===, [PDF content]:, [Image attached: ...] ────────
      text = text
        .replace(/\n*=== File: .+? ===\n\[Type: .+?\]\n+```[\s\S]*?```/g, '')
        .replace(/\n*=== File: .+? ===\n\[Type: .+?\]\n+[\s\S]*?(?=\n*=== File:|$)/g, '')
        .replace(/\n*\[PDF content[^\]]*\]:[\s\S]*?(?=\n*\[PDF content[^\]]*\]:|\n*=== File:|$)/g, '')
        .replace(/\n*\[Image attached: [^\]]+\]/g, '')
        .replace(/\n*\[Attached (?:document|non-text) file\]/g, '')
        .trim();
    }

	    wrap.dataset.raw = text;
	    if (metadata?._db_id) wrap.dataset.dbId = metadata._db_id;
    var sourcesPrefix = '';
    var findingsSuffix = '';
    if (role === 'assistant' && metadata?.research_sources?.length) {
      sourcesPrefix = buildSourcesBox(metadata.research_sources, 'research');
    } else if (role === 'assistant' && metadata?.web_sources?.length) {
      sourcesPrefix = buildSourcesBox(metadata.web_sources, 'web');
    }
    if (role === 'assistant' && metadata?.research_findings?.length) {
      findingsSuffix = buildFindingsBox(metadata.research_findings);
    }
    if (role === 'assistant' && metadata?.thinking) {
      const thinkHtml = markdownModule.processWithThinking(
        markdownModule.wrapReasoning(metadata.thinking, metadata.thinking_time) + '\n\n' + text
      );
      b.innerHTML = sourcesPrefix + thinkHtml + findingsSuffix;
		    } else {
		      b.innerHTML = sourcesPrefix + _renderAssistantBody(text, role === 'assistant' ? metadata : null) + findingsSuffix;
		    }
	    b.dataset.raw = text;
    if (role === 'user' && hasAnswers(metadata)) b.innerHTML = answersHtml(metadata);

    void _visionBlocks;

    if (role === 'assistant' && metadata?.research) {
      var _sid = window.sessionModule?.getCurrentSessionId?.();
      if (_sid) _appendReportButton(b, _sid);
    }

    if (role === 'user') {
      b.innerHTML = b.innerHTML.replace(
        /\[Doc edit: ((?:L|lines?)\s*[\d–\-]+)\]\s*/i,
        '<button type="button" class="doc-edit-tag" data-doc-edit-ref="$1" title="Select this text again">Doc edit: $1</button> '
      );
      const rawDocMatch = b.innerHTML.match(/In the document, edit this specific text \((lines? [\d–\-]+)\)/);
      if (rawDocMatch) {
        const lineRef = rawDocMatch[1];
        const instrMatch = b.textContent.match(/Instruction:\s*([\s\S]*)$/);
        const instrText = instrMatch ? instrMatch[1].trim() : '';
        b.innerHTML = '<button type="button" class="doc-edit-tag" data-doc-edit-ref="' + lineRef + '" title="Select this text again">Doc edit: ' + lineRef + '</button> ' + markdownModule.processWithThinking(instrText);
      }

      b.querySelectorAll('[data-doc-edit-ref]').forEach(button => {
        button.addEventListener('click', () => {
          _lazy('document').then(mod => {
            const restore = mod.restoreSelectionReference
              || mod.default?.restoreSelectionReference;
            return restore?.(button.dataset.docEditRef || '', {
              documentId: metadata?.document_id || '',
              selections: metadata?.document_selections || null,
            });
          }).catch(() => {});
        });
      });

      if (attachments?.length) {
        b.appendChild(buildAttachCards(attachments));
      }
      if (Array.isArray(metadata?.refs) && metadata.refs.length) {
        b.appendChild(buildRefCards(metadata.refs));
      }
    }

    wrap.appendChild(r);
    wrap.appendChild(b);

    if (role === 'assistant' && metadata?.stopped) {
      b.appendChild(buildStoppedIndicator(wrap, metadata));
    }

    if (metadata?.edited) {
      const editedIndicator = document.createElement('div');
      editedIndicator.className = 'edited-indicator';
      editedIndicator.textContent = '[Message edited]';
      b.appendChild(editedIndicator);
    }

    if (role === 'assistant' && metadata?.variants && metadata.variants.length > 1) {
      wrap.dataset.variants = JSON.stringify(metadata.variants);
      const idx = metadata.variantIndex ?? metadata.variants.length - 1;
      wrap.dataset.variantIndex = String(idx);

      // Render from `raw`, never cached `v.html` (session JSON could inject markup).
      const _renderVariant = (v) => (v && v.raw)
        ? markdownModule.processWithThinking(markdownModule.squashOutsideCode(v.raw))
        : (v && v.html) || '';

      const v = metadata.variants[idx];
      if (v) {
        b.innerHTML = _renderVariant(v);
        wrap.dataset.raw = v.raw;
      }

      const nav = document.createElement('span');
      nav.className = 'variant-nav';
      nav.addEventListener('click', (e) => e.stopPropagation());

      const divider = document.createElement('span');
      divider.className = 'variant-divider';
      divider.textContent = '|';
      nav.appendChild(divider);

      const tagLabel = document.createElement('span');
      const _icons = { regen: '\u21BB', shorter: '\u2702', simpler: '?', original: '\u25CB' };
      const _tl0 = metadata.variants[idx]?.label;
      tagLabel.className = 'variant-tag' + (_tl0 === 'shorter' ? ' variant-tag-scissors' : '');
      tagLabel.textContent = _icons[_tl0] || '';
      nav.appendChild(tagLabel);

      const prevBtn = document.createElement('button');
      prevBtn.className = 'variant-btn';
      prevBtn.textContent = '<';
      prevBtn.disabled = idx === 0;
      nav.appendChild(prevBtn);

      const numLeft = document.createElement('button');
      numLeft.className = 'variant-num';
      numLeft.textContent = String(idx + 1);
      numLeft.disabled = idx === 0;
      nav.appendChild(numLeft);

      const slash = document.createElement('span');
      slash.className = 'variant-slash';
      slash.textContent = '/';
      nav.appendChild(slash);

      const numRight = document.createElement('button');
      numRight.className = 'variant-num';
      numRight.textContent = String(metadata.variants.length);
      numRight.disabled = idx === metadata.variants.length - 1;
      nav.appendChild(numRight);

      const nextBtn = document.createElement('button');
      nextBtn.className = 'variant-btn';
      nextBtn.textContent = '>';
      nextBtn.disabled = idx === metadata.variants.length - 1;
      nav.appendChild(nextBtn);

      const switchFn = (newIdx) => {
        const vars = metadata.variants;
        if (newIdx < 0 || newIdx >= vars.length) return;
        const sv = vars[newIdx];
        b.innerHTML = _renderVariant(sv);
        wrap.dataset.raw = sv.raw;
        wrap.dataset.variantIndex = String(newIdx);
        if (window.hljs) wrap.querySelectorAll('pre code').forEach(bl => window.hljs.highlightElement(bl));
        tagLabel.textContent = _icons[sv.label] || '';
        tagLabel.className = 'variant-tag' + (sv.label === 'shorter' ? ' variant-tag-scissors' : '');
        numLeft.textContent = String(newIdx + 1);
        numLeft.disabled = newIdx === 0;
        numRight.disabled = newIdx === vars.length - 1;
        prevBtn.disabled = newIdx === 0;
        nextBtn.disabled = newIdx === vars.length - 1;
      };
      prevBtn.addEventListener('click', (e) => { e.stopPropagation(); switchFn(parseInt(wrap.dataset.variantIndex) - 1); });
      numLeft.addEventListener('click', (e) => { e.stopPropagation(); switchFn(parseInt(wrap.dataset.variantIndex) - 1); });
      numRight.addEventListener('click', (e) => { e.stopPropagation(); switchFn(parseInt(wrap.dataset.variantIndex) + 1); });
      nextBtn.addEventListener('click', (e) => { e.stopPropagation(); switchFn(parseInt(wrap.dataset.variantIndex) + 1); });

      r.appendChild(nav);
    }

    if (role === 'assistant') {
      if (metadata?.memories_used?.length) wrap._memoriesUsed = metadata.memories_used;
      wrap.appendChild(createMsgFooter(wrap));
      if (metadata) displayMetrics(wrap, metadata);
    } else {
      r.appendChild(roleTimestamp(metadata?.timestamp));

      wrap.appendChild(createUserMsgFooter(wrap));
    }

    box.appendChild(wrap);
    if (role === 'user' && Array.isArray(metadata?.injected_context) && metadata.injected_context.length) {
      const injected = buildInjectedContextNode(metadata.injected_context);
      if (injected) box.appendChild(injected);
    }

    if (role === 'assistant' && markdownModule.renderMermaid) {
      markdownModule.renderMermaid(wrap);
    }
    return wrap;
  } catch (error) {
    console.error('Error in addMessage:', error);
    if (uiModule) uiModule.showError('Failed to add message: ' + error.message);
  }
}

/** Stored message time as ISO ('' if none / junk), for "Finished at". */
function storedIso(when) {
  if (!when) return '';
  const d = parseTime(when);
  return d ? d.toISOString() : '';
}
