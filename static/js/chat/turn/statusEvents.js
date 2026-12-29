import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import chatRenderer from '../renderer.js?v=20261027b9';
import { lastChatMatch } from '../tail.js';
import { insertLiveCompactionMarker } from '../summaries.js';
import { applyModelMetricsState, applyModelRouteEventState } from '../modelProvenance.js';
import { chatState } from '../chatState.js';
import { _applyModelColor, _setRoleModelLabel, _shortModel, displayMetrics } from './support.js';
import { _backgroundStreams, _bgCompactionMarkers, _metricsCostRecordId, _terminalSavedStreams } from '../streamRegistry.js';
import { refreshChatContextHeader, applyLiveContext } from '../contextHeader.js';
import { setTurnSteps } from '../render/footer.js';

export function onWorkspaceRejected(ctx, json, _isBg) {
  // Server refused workspace: clear stored value so pill doesn't lie; tell user.
  const _wsPath = (json.data && json.data.path) || '';
  import('../../workspace/index.js').then((m) => {
    const ws = m.default || m;
    if (ws && ws.setWorkspace) ws.setWorkspace('');
  });
  uiModule.showToast(
    `Workspace ${_wsPath || '(unknown)'} is no longer usable; running without confinement`,
    6000
  );
  return;
}

/** The question's bubble gets its saved id: edit, resend and regenerate cut the chat there. */
function _setTurnUserId(ctx, id) {
  let el = ctx.holder?.previousElementSibling;
  while (el && !el.matches('.msg-user:not(.msg-user-steer):not(.msg-user-queued)')) el = el.previousElementSibling;
  if (el) el.dataset.dbId = id;
}

export function onModelInfo(ctx, json, _isBg) {
  if (!_isBg && json.user_message_id) _setTurnUserId(ctx, json.user_message_id);
  if (!_isBg && ctx.holder) {
    const roleEl = ctx.holder.querySelector('.role');
    if (roleEl) {
      ctx.holder._requestedModel = json.requested_model || json.model || ctx.holder._requestedModel;
      ctx.holder._actualModel = json.model || ctx.holder._actualModel || ctx.holder._requestedModel;
      ctx.holder._requestedEndpointId = json.requested_endpoint_id || json.endpoint_id || ctx.holder._requestedEndpointId || null;
      ctx.holder._requestedEndpointLabel = json.requested_endpoint_label || json.endpoint_label || ctx.holder._requestedEndpointLabel || 'Selected route';
      ctx.holder._actualEndpointId = json.endpoint_id || ctx.holder._actualEndpointId || ctx.holder._requestedEndpointId;
      ctx.holder._actualEndpointLabel = json.endpoint_label || ctx.holder._actualEndpointLabel || ctx.holder._requestedEndpointLabel;
      if (json.suffix) ctx.holder._roleSuffix = json.suffix;
      _setRoleModelLabel(roleEl, ctx.holder._requestedModel, ctx.holder._actualModel, {
        suffix: ctx.holder._roleSuffix,
        characterName: ctx.holder._characterName,
        requestedEndpointId: ctx.holder._requestedEndpointId,
        requestedEndpointLabel: ctx.holder._requestedEndpointLabel,
        actualEndpointId: ctx.holder._actualEndpointId,
        actualEndpointLabel: ctx.holder._actualEndpointLabel,
      });
    }
  }
}

export function onFallback(ctx, json, _isBg) {
  // Fallback provider answered: show it, never mask.
  if (!_isBg) {
    var _selM = _shortModel(json.selected_model || '');
    var _ansM = _shortModel(json.answered_by || '');
    uiModule.showToast('Fallback: ' + _selM + ' failed — answered by ' + _ansM, 6000);
    var _fallbackHolder = applyModelRouteEventState(json, ctx.holder, ctx.roundHolder, ctx.modelName);
    if (_fallbackHolder) {
      var _rEl = _fallbackHolder.querySelector('.role');
      if (_rEl) {
        var _tsS = _rEl.querySelector('.role-timestamp');
        _rEl.textContent = _ansM + ' (fallback) ';
        _rEl.title = (json.selected_model || '') + ' failed' +
          (json.reason ? ': ' + json.reason : '') + ' — answered by ' + (json.answered_by || '');
        _applyModelColor(_rEl, json.answered_by);
        if (_tsS) _rEl.appendChild(_tsS);
        _setRoleModelLabel(_rEl, _fallbackHolder._requestedModel, _fallbackHolder._actualModel, {
          suffix: _fallbackHolder._roleSuffix,
          characterName: _fallbackHolder._characterName,
          reason: json.reason,
          requestedEndpointId: _fallbackHolder._requestedEndpointId,
          requestedEndpointLabel: _fallbackHolder._requestedEndpointLabel,
          actualEndpointId: _fallbackHolder._actualEndpointId,
          actualEndpointLabel: _fallbackHolder._actualEndpointLabel,
        });
      }
    }
  }
}

export function onRoundsExhausted(ctx, json, _isBg) {
  const _chatBox = document.getElementById('chat-history');
  if (!_isBg && _chatBox) {
    const _old = _chatBox.querySelector('.rounds-exhausted');
    if (_old) _old.remove();
    const note = document.createElement('div');
    note.className = 'stopped-indicator rounds-exhausted';
    const label = document.createElement('span');
    label.className = 'rounds-exhausted-label';
    label.textContent = `Reached the ${json.rounds || ''}-step limit — not finished.`;
    note.appendChild(label);
    const contBtn = document.createElement('button');
    contBtn.className = 'continue-btn';
    contBtn.title = 'Continue the task';
    contBtn.textContent = 'Continue ▸';
    const _holder = ctx.holder;
    contBtn.addEventListener('click', () => {
      note.remove();
      chatState._hideUserBubble = true;
      chatState._pendingContinue = _holder;
      const msgInput = uiModule.el('message');
      if (msgInput) {
        msgInput.value = 'You hit the step limit before finishing — the task is not complete. Continue from exactly where you left off and keep going until it is done. Do NOT repeat work already done.';
        const sb = document.querySelector('.send-btn');
        if (sb) sb.click();
      }
    });
    note.appendChild(contBtn);
    _chatBox.appendChild(note);
    try { note.scrollIntoView({ block: 'end', behavior: 'smooth' }); } catch (_) { uiModule.scrollHistory && uiModule.scrollHistory(); }
  }
}

export function onModelActual(ctx, json, _isBg) {
  if (!_isBg) {
    var _modelHolder = applyModelRouteEventState(json, ctx.holder, ctx.roundHolder, ctx.modelName);
    if (_modelHolder) _setRoleModelLabel(_modelHolder.querySelector('.role'), _modelHolder._requestedModel, _modelHolder._actualModel, {
      suffix: _modelHolder._roleSuffix,
      characterName: _modelHolder._characterName,
      requestedEndpointId: _modelHolder._requestedEndpointId,
      requestedEndpointLabel: _modelHolder._requestedEndpointLabel,
      actualEndpointId: _modelHolder._actualEndpointId,
      actualEndpointLabel: _modelHolder._actualEndpointLabel,
    });
  }
}

export function onAttachments(ctx, json, _isBg) {
  if (_isBg) return;
  const _ub = lastChatMatch(document.getElementById('chat-history'), '.msg-user');
  if (_ub) {
    const _aw = _ub.querySelector('.attach-cards');
    if (_aw) {
      for (const _att of json.data) {
        const _isImg = (_att.mime || '').startsWith('image/') || /\.(png|jpg|jpeg|gif|webp|svg|bmp)$/i.test(_att.name || '');
        if (_isImg && _att.id) {
          const _existingPreview = _aw.querySelector('[data-file-id="' + _att.id + '"]');
          if (_existingPreview) {
            if (_att.vision_model && !_existingPreview.querySelector('.attach-vision-model')) {
              const _vl = document.createElement('div');
              _vl.className = 'attach-vision-model';
              _vl.textContent = 'Vision: ' + String(_att.vision_model).split('/').pop();
              const _name = _existingPreview.querySelector('.attach-image-name');
              if (_name) _existingPreview.insertBefore(_vl, _name);
              else _existingPreview.appendChild(_vl);
            }
            continue;
          }
          const _card = _aw.querySelector('.attach-card[data-name="' + (_att.name || '').replace(/"/g, '\\"') + '"]');
          const _iw = document.createElement('div');
          _iw.className = 'attach-image-preview';
          _iw.dataset.fileId = _att.id;
          _iw.style.cursor = 'pointer';
          _iw.onclick = () => window.open(chatState.API_BASE + '/api/upload/' + _att.id, '_blank');
          const _im = document.createElement('img');
          _im.src = chatState.API_BASE + '/api/upload/' + _att.id;
          _im.alt = _att.name || 'Image';
          _im.style.cssText = 'max-width:300px;max-height:200px;border-radius:6px;display:block;';
          _iw.appendChild(_im);
          if (_att.vision_model) {
            const _vl = document.createElement('div');
            _vl.className = 'attach-vision-model';
            _vl.textContent = 'Vision: ' + String(_att.vision_model).split('/').pop();
            _iw.appendChild(_vl);
          }
          if (_att.name) {
            const _nm = document.createElement('div');
            _nm.className = 'attach-image-name';
            _nm.textContent = _att.name;
            _iw.appendChild(_nm);
          }
          if (_card) _card.replaceWith(_iw); else _aw.appendChild(_iw);
        } else {
          const _card = _aw.querySelector('.attach-card[data-name="' + (_att.name || '').replace(/"/g, '\\"') + '"]');
          if (_card && _att.id) {
            _card.dataset.fileId = _att.id;
            _card.style.cursor = 'pointer';
            _card.onclick = () => window.open(chatState.API_BASE + '/api/upload/' + _att.id, '_blank');
          }
        }
      }
    }
  }
}

export function onMemoriesUsed(ctx, json, _isBg) {
  if (_isBg) return;
  ctx.holder._memoriesUsed = json.data;
}

export function onInjectedContext(ctx, json, _isBg) {
  if (_isBg) return;
  const _users = document.querySelectorAll('#chat-history .msg-user');
  const _lastUser = _users.length ? _users[_users.length - 1] : null;
  const _next = _lastUser ? _lastUser.nextElementSibling : null;
  if (_lastUser && !(_next && _next.classList.contains('injected-context'))) {
    const _node = chatRenderer.buildInjectedContextNode(json.data);
    if (_node) _lastUser.after(_node);
  }
}

export function onCompacted(ctx, json, _isBg) {
  if (!_isBg) {
    const _shown = json.marker ? insertLiveCompactionMarker(json.marker) : null;
    if (!_shown) uiModule.showToast('Context compacted — older messages summarized');
  } else if (json.marker) {
    const _list = _bgCompactionMarkers.get(ctx.streamSessionId) || [];
    _list.push(json.marker);
    _bgCompactionMarkers.set(ctx.streamSessionId, _list.slice(-8));
  }
}

export function onContextTrimmed(ctx, json, _isBg) {
  if (!_isBg) {
    const d = json.data || {};
    const before = Number(d.messages_before || 0);
    const after = Number(d.messages_after || 0);
    const detail = before && after && before > after ? ` (${after}/${before} messages sent)` : '';
    uiModule.showToast(`Context trimmed for this model${detail}`);
  }
}

export function onAgentTerminal(ctx, json, _isBg) {
  try {
    window.dispatchEvent(new CustomEvent('outis:agent-terminal', { detail: json }));
  } catch (_) {}
  ctx._canonicalTerminalSaved = true;
  _terminalSavedStreams.add(ctx.streamSessionId);
  const priorMetrics = ctx.metrics;
  ctx.metrics = json.data || ctx.metrics;
  if (ctx.metrics && ctx.streamRunId) {
    ctx.metrics._costRecordId = _metricsCostRecordId(ctx.streamRunId, json);
  }
  if (priorMetrics && priorMetrics._costRecorded && ctx.metrics) {
    ctx.metrics._costRecorded = true;
  }
  if (_isBg) {
    var bgTerminal = _backgroundStreams.get(ctx.streamSessionId);
    if (bgTerminal) {
      if (
        bgTerminal.metrics
        && bgTerminal.metrics._costRecorded
        && ctx.metrics
      ) {
        ctx.metrics._costRecorded = true;
      }
      bgTerminal.metrics = ctx.metrics;
      bgTerminal.status = 'completed';
      if (ctx.metrics) {
        chatRenderer.recordSessionMetricsCost(ctx.metrics, ctx.streamSessionId);
      }
    }
    return;
  }
  if (ctx.holder && ctx.metrics) {
    applyModelMetricsState(ctx.metrics, ctx.holder, ctx.roundHolder, ctx.modelName);
    const terminalMetricsTarget = ctx._metricsTargetForTurn();
    if (terminalMetricsTarget) displayMetrics(terminalMetricsTarget, ctx.metrics);
  }
}

export function onContextLive(ctx, json, _isBg) {
  if (_isBg) return;
  applyLiveContext(json.data);
}

export function onMetrics(ctx, json, _isBg) {
  ctx.metrics = json.data;
  if (ctx.metrics && ctx._clientTtftSeconds != null) ctx.metrics.client_ttft = ctx._clientTtftSeconds;
  if (ctx.metrics && ctx.streamRunId) {
    ctx.metrics._costRecordId = _metricsCostRecordId(ctx.streamRunId, json);
  }
  if (!_isBg && ctx.holder && ctx.metrics) {
    applyModelMetricsState(ctx.metrics, ctx.holder, ctx.roundHolder, ctx.modelName);
  }
  if (_isBg) {
    var bgM = _backgroundStreams.get(ctx.streamSessionId);
    if (bgM) {
      bgM.metrics = json.data;
      chatRenderer.recordSessionMetricsCost(bgM.metrics, ctx.streamSessionId);
    }
    return;
  }
  if (ctx.metrics) {
    const metricsTarget = ctx._metricsTargetForTurn();
    if (metricsTarget) displayMetrics(metricsTarget, ctx.metrics);
    refreshChatContextHeader('metrics');
  }
}

export function onMessageSaved(ctx, json, _isBg) {
  if (_isBg) return;
  if (json.id) ctx._savedAssistantMessageId = String(json.id);
  if (ctx.holder && json.id) ctx.holder.dataset.dbId = json.id;
  if (json.turn_steps) {
    let target = null;
    try { target = ctx._metricsTargetForTurn?.() || null; } catch (_) {}
    for (const el of new Set([target, ctx.holder].filter(Boolean))) setTurnSteps(el, json.turn_steps);
  }
  if (ctx.roundHolder && json.id && ctx.roundHolder.dataset.approvalDraft === '1') ctx.roundHolder.dataset.dbId = json.id;
  refreshChatContextHeader('message-saved');
}

export function onServerCheck(ctx, json, _isBg) {
  if (_isBg) return;
  ctx._cancelThinkingTimer();
  ctx._removeThinkingSpinner();
  chatRenderer.appendServerCheck(document.getElementById('chat-history'), json.notes);
  uiModule.scrollHistory();
}

export function onBudgetExceeded(ctx, json, _isBg) {
  if (_isBg) return;
  ctx._cancelThinkingTimer();
  ctx._removeThinkingSpinner();
  const budgetDiv = document.createElement('div');
  budgetDiv.style.cssText = 'font-size:var(--text-xs);opacity:0.6;font-style:italic;padding:4px 8px;margin:4px 0;';
  budgetDiv.textContent = `Tool budget reached (${json.used}/${json.limit} calls). Agent stopped.`;
  const chatBox = document.getElementById('chat-history');
  chatBox.appendChild(budgetDiv);
}

export function onLoopBreaker(ctx, json, _isBg) {
  if (_isBg) return;
  ctx._cancelThinkingTimer();
  ctx._removeThinkingSpinner();
  const guardDiv = document.createElement('div');
  guardDiv.className = 'stopped-indicator';
  const guardLabel = document.createElement('span');
  guardLabel.textContent = `[Agent guard: ${json.message || json.reason || 'internal stop'}]`;
  guardDiv.appendChild(guardLabel);
  const targetBody = ctx.roundHolder && ctx.roundHolder.querySelector('.body');
  if (targetBody) targetBody.appendChild(guardDiv);
  else {
    const chatBox = document.getElementById('chat-history');
    if (chatBox) chatBox.appendChild(guardDiv);
  }
}

export function onTeacherTakeover(ctx, json, _isBg) {
  if (!ctx._turnRendering.accepts(json)) return;
  if (_isBg) return;
  ctx._cancelThinkingTimer();
  ctx._removeThinkingSpinner();
  if (ctx.spinner && ctx.spinner.element) { try { ctx.spinner.destroy(); } catch(_){} ctx.spinner = null; }
  const chatBox = document.getElementById('chat-history');
  const banner = document.createElement('div');
  banner.className = 'teacher-takeover-banner';
  banner.style.cssText = 'margin:10px 0;padding:8px 12px;border-left:3px solid #c08a3e;background:rgba(192,138,62,0.08);font-size:var(--text-sm);color:var(--fg);border-radius:4px;';
  const teacherName = json.teacher_model || 'teacher';
  const why = json.student_failure ? ` &mdash; <span style="opacity:max(0.7, var(--dim-min))">${ctx.esc(json.student_failure)}</span>` : '';
  banner.innerHTML = `<strong>Teacher takeover:</strong> escalating to <code>${ctx.esc(teacherName)}</code>${why}`;
  chatBox.appendChild(banner);
  ctx.roundHolder = null;
  ctx.roundText = '';
  ctx._roundSegments = [];
  ctx.roundFinalized = false;
  ctx.terminalFinalResponseRendered = false;
  ctx.roundFinalization = null;
  ctx.currentToolBubble = null;
  uiModule.scrollHistory();
}

export function onSkillSaved(ctx, json, _isBg) {
  if (_isBg) return;
  const chatBox = document.getElementById('chat-history');
  const note = document.createElement('div');
  note.className = 'skill-saved-note';
  note.style.cssText = 'margin:6px 0;padding:6px 10px;border-left:3px solid #4a8a4a;background:rgba(74,138,74,0.07);font-size:var(--text-sm);color:var(--fg);border-radius:4px;';
  note.innerHTML = `<strong>Skill learned:</strong> <code>${ctx.esc(json.name || '')}</code>${json.category ? ` <span style="opacity:max(0.6, var(--dim-min))">[${ctx.esc(json.category)}]</span>` : ''}`;
  chatBox.appendChild(note);
  uiModule.scrollHistory();
}

export function onEscalationFailed(ctx, json, _isBg) {
  if (_isBg) return;
  const chatBox = document.getElementById('chat-history');
  const note = document.createElement('div');
  note.className = 'escalation-failed-note';
  note.style.cssText = 'margin:6px 0;padding:6px 10px;border-left:3px solid #8a4a4a;background:rgba(138,74,74,0.07);font-size:var(--text-sm);color:var(--fg);border-radius:4px;';
  const label = json.type === 'escalation_failed' ? 'Teacher could not solve it' : 'Skill not saved';
  note.innerHTML = `<strong>${label}:</strong> <span style="opacity:max(0.75, var(--dim-min))">${ctx.esc(json.reason || '')}</span>`;
  chatBox.appendChild(note);
  uiModule.scrollHistory();
}

export function onStreamError(ctx, json, _isBg) {
  console.error('Stream error from backend:', json.error);
  if (_isBg) return;
  if (ctx.spinner && ctx.spinner.element) ctx.spinner.destroy();
  const errDiv = document.createElement('div');
  errDiv.style.cssText = 'color: var(--color-error); font-style: italic; padding: 4px 0;';
  errDiv.textContent = `[Error: ${json.error}]`;
  ctx.roundHolder.querySelector('.body').appendChild(errDiv);
  uiModule.scrollHistory();
}
