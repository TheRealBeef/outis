import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { BRAND_NAME } from '../../ui/theme/branding.js';
import { bindMenuDismiss } from '../../ui/window/escMenuStack.js';
import { clearRecapCard } from '../summaries.js';
import { branchFrom, saveAnswerToNotebook, clearBranchLink } from '../branch.js';
import { clearOutsideContentLine } from '../../trust/outsideContent.js';
import { setPromptManifest, addPromptManifestButton } from '../../agent/promptManifestView.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { placeNear } from '../../ui/widgets/placement.js';
import { BRANCH_ICON, CHECK_ICON, COPY_ICON, EDIT_ICON, MORE_ICON, NOTEBOOK_ICON, RESEND_ICON, SKILL_ICON, TRASH_ICON, _open } from './shared.js';
import { copyMessageText } from './textClean.js';
import { addAITTSButton } from '../../speech/tts.js';
import { _makeActionBtn } from './attachments.js';
import { _metricsBillableCost, getSessionCost, recordSessionMetricsCost } from './models.js';

export function hideWelcomeScreen() {
  const ws = document.getElementById('welcome-screen');
  const cc = document.getElementById('chat-container');
  if (ws) ws.classList.add('hidden');
  if (cc) cc.classList.remove('welcome-active');
  if (window._updateSendBtnIcon) setTimeout(window._updateSendBtnIcon, 50);
  const ib = document.getElementById('incognito-btn');
  if (ib) ib.style.display = ib.classList.contains('active') ? '' : 'none';
}

export function showWelcomeScreen() {
  // Never over a chat's messages (a late "no chat yet" pass after the first send drew it over the reply)
  if (document.querySelector('#chat-history > .msg')) { hideWelcomeScreen(); return; }
  clearRecapCard();
  clearBranchLink();
  clearOutsideContentLine();
  const ws = document.getElementById('welcome-screen');
  const cc = document.getElementById('chat-container');
  const alreadyVisible = !!(ws && !ws.classList.contains('hidden'));
  if (ws) ws.classList.remove('hidden');
  if (cc) cc.classList.add('welcome-active');
  if (alreadyVisible) {
    return;
  }
  // Welcome state: clear stale composer draft (session switches don't call this); fire `input` so autosize + send
  // button update.
  const _msg = document.getElementById('message');
  if (_msg) {
    _msg.value = '';
    _msg.style.height = '';
    _msg.dispatchEvent(new Event('input', { bubbles: true }));
  }
  const wn = document.querySelector('.welcome-name');
  if (wn) {
    wn.style.animation = 'none';
    void wn.offsetHeight;
    wn.style.animation = '';
  }
  if (window._updateSendBtnIcon) setTimeout(window._updateSendBtnIcon, 50);
  const ib = document.getElementById('incognito-btn');
  const _researchChk = document.getElementById('research-toggle');
  if (ib && !(_researchChk && _researchChk.checked)) ib.style.display = '';
  if (window.innerWidth > 768) {
    const msg = document.getElementById('message');
    if (msg) msg.focus();
  }
}

const _PHONE_FOOTER_QUERY = '(max-width: 768px)';

export function _splitFooterActions(actions, shownIds) {
  const visible = shownIds.map(id => actions.find(a => a.id === id)).filter(Boolean);
  const overflow = actions.filter(a => !visible.includes(a));
  return { visible, overflow };
}

function _overflowWithPhoneExtras(overflow, visible) {
  const phone = !!(window.matchMedia && window.matchMedia(_PHONE_FOOTER_QUERY).matches);
  const extra = phone ? visible.filter(a => a.id === 'delete') : [];
  return [...overflow, ...extra];
}

/** Footer row for AI message: timestamp + actions. */
export function createMsgFooter(msgElement, { animate = false } = {}) {
  const footer = document.createElement('div');
  footer.className = 'msg-footer';
  if (animate) footer.classList.add('msg-footer-enter');

  const actions = document.createElement('span');
  actions.className = 'msg-actions';

  const allActions = [
    { id: 'copy', icon: COPY_ICON, title: 'Copy message', cls: 'footer-copy-btn', html: true, handler(e) {
      e.stopPropagation();
      const btn = e.currentTarget;
      uiModule.copyToClipboard(copyMessageText(msgElement));
      btn.innerHTML = CHECK_ICON;
      setTimeout(() => { btn.innerHTML = COPY_ICON; }, 1500);
    }},
    { id: 'edit', icon: EDIT_ICON, title: 'Edit', cls: 'msg-action-btn', html: true, handler(e) {
      e.stopPropagation();
      if (window.chatModule?.editAIMessage) window.chatModule.editAIMessage(msgElement);
    }},
    { id: 'regen', icon: RESEND_ICON, title: 'Regenerate from here', cls: 'msg-action-btn', html: true, handler(e) {
      e.stopPropagation();
      if (window.chatModule?.regenerateFrom) window.chatModule.regenerateFrom(msgElement);
    }},
    { id: 'shorten', icon: '\u2702', title: 'Rewrite shorter', cls: 'msg-action-btn', handler(e) {
      e.stopPropagation();
      if (window.chatModule?.rewriteWith) window.chatModule.rewriteWith(msgElement, 'Rewrite your last response to be shorter and more concise. Keep the key information but cut the fluff.');
    }},
    { id: 'explain', icon: '?', title: 'Explain simpler', cls: 'msg-action-btn', handler(e) {
      e.stopPropagation();
      if (window.chatModule?.rewriteWith) window.chatModule.rewriteWith(msgElement, 'Explain your last response in simpler terms. Use plain language and short sentences.');
    }},
    { id: 'fork', icon: BRANCH_ICON, title: 'Branch from here', cls: 'msg-action-btn', html: true, handler(e) {
      e.stopPropagation();
      branchFrom(msgElement);
    }},
    { id: 'notebook', icon: NOTEBOOK_ICON, title: 'Save to wiki', cls: 'msg-action-btn', html: true, handler(e) {
      e.stopPropagation();
      saveAnswerToNotebook(msgElement);
    }},
    { id: 'skill-save', icon: SKILL_ICON, title: 'Save as skill', cls: 'msg-action-btn', html: true, handler(e) {
      e.stopPropagation();
      import('../../skills/actions.js').then(m => m.saveAsSkill(msgElement));
    }},
    { id: 'skill-update', icon: SKILL_ICON, title: 'Update skill…', cls: 'msg-action-btn', html: true, handler(e) {
      e.stopPropagation();
      import('../../skills/actions.js').then(m => m.updateSkill(msgElement));
    }},
    { id: 'delete', icon: TRASH_ICON, title: 'Delete message', cls: 'msg-action-btn msg-delete-btn', html: true, handler(e) {
      e.stopPropagation();
      if (window.chatModule?.deleteMessage) window.chatModule.deleteMessage(msgElement);
    }},
  ];

  const availableActions = allActions.filter(a => !a.available || a.available());

  const { visible, overflow } = _splitFooterActions(availableActions, ['copy', 'regen', 'delete']);

  function _addBtn(action, container) {
    const btn = _makeActionBtn(action.cls, action.title, action.html ? '' : action.icon, (e) => {
      action.handler(e);
    });
    if (action.html) btn.innerHTML = action.icon;
    btn.dataset.action = action.id;
    container.appendChild(btn);
  }

  visible.forEach(a => _addBtn(a, actions));

  if (overflow.length > 0) {
    const moreBtn = document.createElement('button');
    moreBtn.className = 'msg-action-btn msg-more-btn';
    moreBtn.type = 'button';
    moreBtn.title = 'More actions';
    moreBtn.innerHTML = MORE_ICON;
    moreBtn.setAttribute('aria-label', 'More actions');
    moreBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      // Toggle menu; close existing via its dismiss (Escape registry).
      const existing = document.querySelector('.msg-overflow-menu');
      if (existing) {
        if (typeof existing._dismiss === 'function') existing._dismiss(); else existing.remove();
        if (existing._trigger === moreBtn) return;
      }

      const menu = document.createElement('div');
      menu.className = 'msg-overflow-menu';
      let closeMenu = () => menu.remove();
      _overflowWithPhoneExtras(overflow, visible).forEach(a => {
        const item = document.createElement('button');
        item.className = 'msg-overflow-item';
        item.type = 'button';
        item.title = a.title;
        item.innerHTML = `<span class="overflow-icon">${a.icon}</span> ${a.title}`;
        item.addEventListener('click', (ev) => {
          ev.stopPropagation();
          closeMenu();
          a.handler(ev);
        });
        menu.appendChild(item);
      });
      menu._trigger = moreBtn;
      document.body.appendChild(menu);
      placeNear(moreBtn, menu, { side: 'above' });
      // Close on outside click / Escape; trigger counts as inside.
      closeMenu = bindMenuDismiss(menu, () => menu.remove(), (ev) => !menu.contains(ev.target) && ev.target !== moreBtn);    });
    actions.appendChild(moreBtn);
  }

  const mems = msgElement._memoriesUsed;
  if (mems && mems.length > 0) {
    const pill = document.createElement('button');
    pill.className = 'memory-used-pill';
    pill.type = 'button';
    const profileCount = mems.filter(m => m.type === 'profile').length;
    const recalledCount = mems.filter(m => m.type === 'recalled').length;
    const parts = [];
    if (profileCount) parts.push(`${profileCount} profile`);
    if (recalledCount) parts.push(`${recalledCount} recalled`);
    pill.innerHTML = `${svgIcon('brain', { size: 12, attrs: 'style="vertical-align:-2px;margin-right:3px"' })}<span class="memory-used-pill-text">${parts.join(', ')}</span>`;
    pill.title = mems.map(m => `[${m.type}] ${m.text}`).join('\n');

    pill.addEventListener('click', (e) => {
      e.stopPropagation();
      let detail = pill._openDetail || document.querySelector('.memory-used-detail');
      if (detail) {
        if (typeof detail._dismiss === 'function') detail._dismiss();
        else { detail.remove(); pill._openDetail = null; }
        return;
      }
      detail = document.createElement('div');
      detail.className = 'memory-used-detail';
      let closeDetail = () => { detail.remove(); pill._openDetail = null; };
      mems.forEach(m => {
        const row = document.createElement('div');
        row.className = 'memory-used-row';
        row.style.cursor = 'pointer';
        row.title = 'Click to open memory manager';
        const badge = document.createElement('span');
        badge.className = 'memory-used-badge ' + (m.type === 'profile' ? 'profile' : 'recalled');
        badge.textContent = m.type === 'profile' ? '\u25CF' : '\u21BB';
        const text = document.createElement('span');
        text.className = 'memory-used-text';
        text.textContent = m.text;
        row.appendChild(badge);
        row.appendChild(text);
        row.addEventListener('click', (ev) => {
          ev.stopPropagation();
          closeDetail();
          import('../../memory/index.js')
            .then(mod => {
              const open = mod.openMemoryModal || mod.default?.openMemoryModal;
              if (open) open('browse');
              else document.getElementById('memory-modal')?.classList.remove('hidden');
            })
            .catch(() => document.getElementById('memory-modal')?.classList.remove('hidden'));
        });
        detail.appendChild(row);
      });
      detail.style.visibility = 'hidden';
      document.body.appendChild(detail);
      placeNear(pill, detail, { side: 'above', gap: 8 });
      detail.style.visibility = '';
      pill._openDetail = detail;
      // Close on outside click / Escape (pill inside).
      closeDetail = bindMenuDismiss(detail, () => { detail.remove(); pill._openDetail = null; }, (ev) => !detail.contains(ev.target) && ev.target !== pill);    });

    footer.appendChild(pill);
  }

  footer.appendChild(actions);
  if (msgElement._promptManifest) {
    queueMicrotask(() => addPromptManifestButton(msgElement));
  }
  queueMicrotask(() => { if (msgElement.dataset.raw && window.aiTTSManager?.available) addAITTSButton(msgElement); });
  return footer;
}

/** Footer row for user message (same system as AI footer). */
export function createUserMsgFooter(msgElement) {
  const footer = document.createElement('div');
  footer.className = 'msg-footer';

  const actions = document.createElement('span');
  actions.className = 'msg-actions';

  const allActions = [
    { id: 'edit', icon: EDIT_ICON, title: 'Edit message', cls: 'msg-action-btn', html: true, handler(e) {
      e.stopPropagation();
      if (window.chatModule?.editUserMessage) window.chatModule.editUserMessage(msgElement);
    }},
    { id: 'delete', icon: TRASH_ICON, title: 'Delete message', cls: 'msg-action-btn msg-delete-btn', html: true, handler(e) {
      e.stopPropagation();
      if (window.chatModule?.deleteMessage) window.chatModule.deleteMessage(msgElement);
    }},
    { id: 'copy', icon: COPY_ICON, title: 'Copy message', cls: 'footer-copy-btn', html: true, handler(e) {
      e.stopPropagation();
      const btn = e.currentTarget;
      uiModule.copyToClipboard(msgElement.querySelector('.body')?.textContent || '');
      btn.innerHTML = CHECK_ICON;
      setTimeout(() => { btn.innerHTML = COPY_ICON; }, 1500);
    }},
    { id: 'resend', icon: RESEND_ICON, title: 'Resend message', cls: 'msg-action-btn', html: true, handler(e) {
      e.stopPropagation();
      if (window.chatModule?.resendUserMessage) window.chatModule.resendUserMessage(msgElement);
    }},
    { id: 'branch', icon: BRANCH_ICON, title: 'Branch from here', cls: 'msg-action-btn', html: true, handler(e) {
      e.stopPropagation();
      branchFrom(msgElement);
    }},
    { id: 'template', icon: NOTEBOOK_ICON, title: 'Save as template', cls: 'msg-action-btn', html: true, handler(e) {
      e.stopPropagation();
      const text = msgElement.dataset.raw || msgElement.querySelector('.body')?.textContent || '';
      _open(() => import('../../vault/promptTemplates.js'), m => m.saveAsTemplate(text), 'templates');
    }},
  ];

  const { visible, overflow } = _splitFooterActions(allActions, ['edit', 'delete']);

  visible.forEach(a => {
    const btn = _makeActionBtn(a.cls, a.title, a.html ? '' : a.icon, (ev) => {
      a.handler(ev);
    });
    if (a.html) btn.innerHTML = a.icon;
    btn.dataset.action = a.id;
    actions.appendChild(btn);
  });

  if (overflow.length > 0) {
    const moreBtn = document.createElement('button');
    moreBtn.className = 'msg-action-btn msg-more-btn';
    moreBtn.type = 'button';
    moreBtn.title = 'More actions';
    moreBtn.innerHTML = MORE_ICON;
    moreBtn.setAttribute('aria-label', 'More actions');
    moreBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      const existing = document.querySelector('.msg-overflow-menu');
      if (existing) {
        if (typeof existing._dismiss === 'function') existing._dismiss(); else existing.remove();
        if (existing._trigger === moreBtn) return;
      }

      const menu = document.createElement('div');
      menu.className = 'msg-overflow-menu';
      let closeMenu = () => menu.remove();
      _overflowWithPhoneExtras(overflow, visible).forEach(a => {
        const item = document.createElement('button');
        item.className = 'msg-overflow-item';
        item.type = 'button';
        item.title = a.title;
        item.innerHTML = `<span class="overflow-icon">${a.icon}</span> ${a.title}`;
        item.addEventListener('click', (ev) => {
          ev.stopPropagation();
          closeMenu();
          a.handler(ev);
        });
        menu.appendChild(item);
      });
      menu._trigger = moreBtn;
      document.body.appendChild(menu);
      placeNear(moreBtn, menu, { side: 'above' });
      closeMenu = bindMenuDismiss(menu, () => menu.remove(), (ev) => !menu.contains(ev.target) && ev.target !== moreBtn);    });
    actions.appendChild(moreBtn);
  }

  footer.appendChild(actions);
  return footer;
}

/** Display message performance metrics. */

/** Step count of a turn_steps payload ({items, dropped}); 0 = none. */
export function turnStepCount(steps) {
  if (!steps || typeof steps !== 'object' || !Array.isArray(steps.items)) return 0;
  return steps.items.length + Object.values(steps.dropped || {}).reduce((a, b) => a + (Number(b) || 0), 0);
}

async function _toggleSteps(messageElement, btn, steps) {
  let panel = messageElement.querySelector(':scope > .turn-steps');
  const open = btn.getAttribute('aria-expanded') !== 'true';
  btn.setAttribute('aria-expanded', String(open));
  if (!open) { if (panel) panel.hidden = true; return; }
  if (!panel) {
    panel = document.createElement('div');
    panel.className = 'run-steps turn-steps';
    panel.id = `turn-steps-${Math.floor(Math.random() * 1e9)}`;
    btn.setAttribute('aria-controls', panel.id);
    const footer = messageElement.querySelector(':scope > .msg-footer');
    if (footer) footer.after(panel); else messageElement.appendChild(panel);
    try {
      const { timelineHtml } = await import('../../automations/timeline.js');
      panel.innerHTML = timelineHtml({ id: panel.id, status: 'done' }, steps);
      panel.querySelectorAll('[data-steps-act]').forEach(b => b.remove());
    } catch (_) {
      panel.textContent = "Couldn't show the steps.";
    }
  }
  panel.hidden = false;
}

/** Live answer saved (`message_saved` carries `turn_steps`): its footer gets the steps without a reload. */
export function setTurnSteps(messageElement, steps) {
  if (!messageElement || !turnStepCount(steps)) return;
  messageElement._turnSteps = steps;
  try { _showTurnSteps(messageElement, {}); } catch (_) {}
}

function _showTurnSteps(messageElement, metadata) {
  const footer = messageElement?.querySelector?.(':scope > .msg-footer') || messageElement?.querySelector?.('.msg-footer');
  if (!footer) return;
  const steps = (metadata && metadata.turn_steps) || messageElement._turnSteps;
  const n = turnStepCount(steps);
  const had = footer.querySelector('.turn-steps-toggle');
  if (had && had._steps === steps) return;
  had?.remove();
  footer.querySelector('.turn-steps-divider')?.remove();
  messageElement.querySelector(':scope > .turn-steps')?.remove();
  if (!n) return;
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'turn-steps-toggle';
  btn.textContent = `${n} step${n === 1 ? '' : 's'}`;
  btn.title = 'Show the steps of this turn';
  btn.setAttribute('aria-expanded', 'false');
  btn._steps = steps;
  btn.addEventListener('click', (e) => { e.stopPropagation(); _toggleSteps(messageElement, btn, steps); });
  const div = document.createElement('span');
  div.className = 'turn-steps-divider metrics-sep';
  div.textContent = ' | ';
  div.setAttribute('aria-hidden', 'true');
  footer.insertBefore(div, footer.firstChild);
  footer.insertBefore(btn, div);
}

export function displayMetrics(messageElement, metrics) {
  try { setPromptManifest(messageElement, metrics); } catch (_) {}
  try { _showTurnSteps(messageElement, metrics); } catch (_) {}
  messageElement
    .querySelectorAll('.response-metrics, .metrics-divider, .ctx-divider, .ctx-ring')
    .forEach((el) => el.remove());

  const metricsContainer = document.createElement('span');
  metricsContainer.className = 'response-metrics';

  const responseTime = metrics.response_time;
  const inputTokens = metrics.input_tokens || 0;
  const outputTokens = metrics.output_tokens || 0;
  const tps = metrics.tokens_per_second;
  const ttft = metrics.client_ttft ?? metrics.time_to_first_token;
  const isReal = metrics.usage_source === 'real';
  const ctxPct = metrics.context_percent;
  const model = metrics.model || 'Unknown';
  const cost = _metricsBillableCost(
    metrics,
    model,
    inputTokens,
    outputTokens,
  );

  if (!responseTime && !inputTokens && !outputTokens && tps == null && !ctxPct) return;

  recordSessionMetricsCost(metrics);

  const costStr0 = cost !== null ? `$${cost < 0.01 ? cost.toFixed(4) : cost.toFixed(3)}` : null;
  const hasTps = tps != null && tps !== 'undefined' && Number.isFinite(Number(tps))
    && !(metrics.output_tokens != null && Number(outputTokens) === 0);
  const tpsText = hasTps ? `${Number(tps).toFixed(2)} tok/s` : '';
  const metricsLabel = hasTps
    ? tpsText
    : costStr0
      ? costStr0
      : responseTime != null
        ? `${Number(responseTime).toFixed(3)}s`
        : '';
  if (!metricsLabel) return;
  metricsContainer.textContent = metricsLabel;
  metricsContainer.style.cursor = 'pointer';
  metricsContainer.title = 'Click for details';
  const metricsDivider = document.createElement('span');
  metricsDivider.className = 'metrics-divider';
  metricsDivider.textContent = ' | ';
  metricsDivider.style.color = 'var(--color-muted-alt)';
  metricsDivider.style.pointerEvents = 'none';
  metricsContainer.addEventListener('click', (e) => {
    e.stopPropagation();
    document.querySelectorAll('.ctx-popup').forEach(p => { if (typeof p._dismiss === 'function') p._dismiss(); else p.remove(); });

    const costStr = cost !== null ? `$${cost < 0.01 ? cost.toFixed(4) : cost.toFixed(3)}` : '';
    const costRows = costStr ? `<div class="ctx-stat-row"><span class="ctx-label">Cost</span><span class="ctx-stat-value">${costStr}</span></div>` : '';
    const speedStr = hasTps ? tpsText : 'n/a';
    const speedLabel = metrics.tps_source === 'computed' ? 'Speed (wall)' : 'Speed';
    const totalTok = inputTokens + outputTokens;
    const ctxColor = ctxPct >= 85 ? 'var(--red)' : ctxPct >= 70 ? '#ff9900' : 'var(--color-muted-alt)';
    const prepTime = metrics.agent_prep_time;
    const modelWaitTime = metrics.agent_model_wait_time;
    const visibleTtft = metrics.client_ttft ?? metrics.time_to_first_token;
    const schemaCount = metrics.tool_schema_count;
    const agentRounds = metrics.agent_rounds;
    const toolCalls = metrics.tool_calls;
    const prepBreakdown = metrics.agent_prep_breakdown || null;
    const prepDetails = prepBreakdown
      ? Object.entries(prepBreakdown).map(([k, v]) =>
          `<div class="ctx-stat-row"><span class="ctx-label">${uiModule.esc(k.replaceAll('_', ' '))}</span><span class="ctx-stat-value">${Number(v).toFixed(3)}s</span></div>`).join('')
      : '';

    let sessionCostStr = '';
    const sc = getSessionCost();
    if (costStr && sc > 0) {
      sessionCostStr = `<div class="ctx-stat-row"><span class="ctx-label">Session</span><span class="ctx-stat-value">$${sc < 0.01 ? sc.toFixed(4) : sc.toFixed(3)}</span></div>`;
    }

    const popup = document.createElement('div');
    popup.className = 'ctx-popup';
    popup.innerHTML = `
      <div class="ctx-popup-title">Message stats</div>
      <div class="ctx-stat-section">
        <div class="ctx-stat-row"><span class="ctx-label">Model</span><span class="ctx-stat-value">${model.split('/').pop()}</span></div>
        <div class="ctx-stat-row"><span class="ctx-label">Input</span><span class="ctx-stat-value">${inputTokens.toLocaleString()} tokens${isReal ? '' : '~'}</span></div>
        <div class="ctx-stat-row"><span class="ctx-label">Output</span><span class="ctx-stat-value">${outputTokens.toLocaleString()} tokens${isReal ? '' : '~'}</span></div>
        <div class="ctx-stat-row"><span class="ctx-label">Total</span><span class="ctx-stat-value">${totalTok.toLocaleString()} tokens</span></div>
      </div>
      <div class="ctx-stat-section">
        <div class="ctx-stat-row"><span class="ctx-label">${speedLabel}</span><span class="ctx-stat-value">${speedStr}</span></div>
        <div class="ctx-stat-row"><span class="ctx-label">Time</span><span class="ctx-stat-value">${Number(responseTime).toFixed(3)}s</span></div>
        ${prepTime != null ? `<div class="ctx-stat-row"><span class="ctx-label">Prep</span><span class="ctx-stat-value">${prepTime}s</span></div>` : ''}
        ${modelWaitTime != null ? `<div class="ctx-stat-row"><span class="ctx-label">Model wait</span><span class="ctx-stat-value">${modelWaitTime}s</span></div>` : ''}
        ${visibleTtft != null ? `<div class="ctx-stat-row"><span class="ctx-label">TTFT</span><span class="ctx-stat-value">${Number(visibleTtft).toFixed(3)}s</span></div>` : ''}
      </div>
      <div class="ctx-stat-section">
        ${schemaCount != null ? `<div class="ctx-stat-row ctx-tool-schemas" tabindex="0"><span class="ctx-label">Tool schemas</span><span class="ctx-stat-value">${Number(schemaCount).toLocaleString()}</span></div>` : ''}
        ${agentRounds != null ? `<div class="ctx-stat-row"><span class="ctx-label">Agent rounds</span><span class="ctx-stat-value">${Number(agentRounds).toLocaleString()}</span></div>` : ''}
        ${toolCalls != null ? `<div class="ctx-stat-row"><span class="ctx-label">Tool calls</span><span class="ctx-stat-value">${Number(toolCalls).toLocaleString()}</span></div>` : ''}
        ${costRows}
        ${sessionCostStr}
      </div>
      ${prepDetails ? `<div class="ctx-stat-section">${prepDetails}</div>` : ''}
      ${ctxPct !== undefined && ctxPct > 0 ? `<div style="margin-top:6px;padding-top:6px;border-top:1px solid var(--border);">
        <span class="ctx-label">Context</span> <span style="color:${ctxColor};font-weight:600;">${ctxPct}%</span> used
      </div>` : ''}
      ${isReal ? '' : '<div style="margin-top:4px;font-size:0.8em;color:var(--color-muted);">~ estimated token count</div>'}
    `;

    const schemaRow = popup.querySelector('.ctx-tool-schemas');
    if (schemaRow) {
      const names = Array.isArray(metrics.tool_schema_names)
        ? metrics.tool_schema_names.filter(name => typeof name === 'string' && name.trim())
        : [];
      const details = names.length
        ? `Available tools:\n${names.join('\n')}`
        : Number(schemaCount) === 0 ? 'No tools offered.' : 'Tool names were not recorded for this response.';
      schemaRow.title = details;
      schemaRow.setAttribute('aria-label', `Tool schemas: ${schemaCount}. ${details}`);
      schemaRow.style.cursor = 'help';
    }

    popup.style.visibility = 'hidden';
    document.body.appendChild(popup);
    placeNear(metricsContainer, popup, { side: 'above', gap: 8 });
    popup.style.visibility = '';

    bindMenuDismiss(popup, () => popup.remove());
  });

  if (metrics.context_length && metrics.model) {
    if (!window._realContextLengths) window._realContextLengths = {};
    window._realContextLengths[metrics.model] = metrics.context_length;
  }

  let ctxRing = null;
  const ctxLen = metrics.context_length || 0;
  if (ctxPct !== undefined && ctxPct > 0) {
    const r = 6, stroke = 1.5;
    const circ = 2 * Math.PI * r;
    const fill = circ * (ctxPct / 100);
    const ctxColor = ctxPct >= 85 ? 'var(--red)' : ctxPct >= 70 ? '#ff9900' : 'var(--green)';
    ctxRing = document.createElement('span');
    ctxRing.className = 'ctx-ring';
    ctxRing.title = `${ctxPct}% context used — click for details`;
    ctxRing.style.cursor = 'pointer';
    ctxRing.style.setProperty('--ctx-color', ctxColor);
    ctxRing.innerHTML = `<svg width="14" height="14" viewBox="0 0 14 14">
      <circle cx="7" cy="7" r="${r}" fill="none" stroke="var(--border)" stroke-width="${stroke}" opacity="0.3"/>
      <circle cx="7" cy="7" r="${r}" fill="none" stroke="var(--ctx-stroke)" stroke-width="${stroke}"
        stroke-dasharray="${fill} ${circ - fill}" stroke-dashoffset="${circ * 0.25}"
        stroke-linecap="round" transform="rotate(-90 7 7)"/>
    </svg><span class="ctx-ring-pct">${Math.round(ctxPct)}%</span>`;

    ctxRing.addEventListener('click', (e) => {
      e.stopPropagation();
      document.querySelectorAll('.ctx-detail-popup').forEach(p => { if (typeof p._dismiss === 'function') p._dismiss(); else p.remove(); });

      const usedTokens = metrics.request_context_tokens || inputTokens || 0;
      const totalCtx = ctxLen || 0;
      const modelShort = model.split('/').pop();
      const fmtNum = n => n ? n.toLocaleString() : '?';

      const popup = document.createElement('div');
      popup.className = 'ctx-detail-popup';
      popup.innerHTML = `
        <div style="font-weight:600;margin-bottom:8px;color:var(--fg);">Context Window</div>
        <div class="ctx-bar-wrap">
          <div class="ctx-bar-fill" style="width:${Math.min(ctxPct, 100)}%;background:${ctxColor};"></div>
        </div>
        <div style="display:flex;justify-content:space-between;font-size:0.75rem;margin-top:4px;opacity:0.6;">
          <span>${fmtNum(usedTokens)} used</span>
          <span>${fmtNum(totalCtx)} total</span>
        </div>
        <div style="margin-top:8px;font-size:0.8rem;">
          <div><span class="ctx-label">Model</span> ${modelShort}</div>
          <div><span class="ctx-label">Usage</span> <span style="color:${ctxColor};font-weight:600;">${ctxPct}%</span></div>
          <div><span class="ctx-label">Window</span> ${fmtNum(totalCtx)} tokens</div>
        </div>
        ${ctxPct >= 70 ? `<button class="ctx-compact-btn" title="Summarise older messages to free up context">Compact context</button>` : ''}
      `;

      const compactBtn = popup.querySelector('.ctx-compact-btn');
      if (compactBtn) {
        compactBtn.addEventListener('click', async (e) => {
          e.stopPropagation();
          const sid = window.sessionModule && window.sessionModule.getCurrentSessionId();
          if (!sid) return;
          popup.remove();

          const chatBox = document.getElementById('chat-history');
          if (!chatBox) return;
          const compactMsg = document.createElement('div');
          compactMsg.className = 'msg msg-ai';
          const compactRole = document.createElement('div');
          compactRole.className = 'role';
          compactRole.textContent = BRAND_NAME;
          const compactBody = document.createElement('div');
          compactBody.className = 'body';
          compactBody.innerHTML = 'Compacting context <span class="compact-wave">▁▂▃▅▂▁</span>';
          compactMsg.appendChild(compactRole);
          compactMsg.appendChild(compactBody);
          chatBox.appendChild(compactMsg);
          chatBox.scrollTop = chatBox.scrollHeight;

          const waveFrames = ['▁▂▃▅▂▁', '▂▃▅▃▂▁', '▃▅▃▂▁▂', '▅▃▂▁▂▃', '▃▂▁▂▃▅', '▂▁▂▃▅▃'];
          let frame = 0;
          const waveEl = compactBody.querySelector('.compact-wave');
          const waveInterval = setInterval(() => {
            frame = (frame + 1) % waveFrames.length;
            if (waveEl) waveEl.textContent = waveFrames[frame];
          }, 150);

          try {
            const res = await fetch(window.location.origin + '/api/session/' + sid + '/compact', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
            });
            clearInterval(waveInterval);
            if (res.ok) {
              const data = await res.json();
              if (window.sessionModule) await window.sessionModule.selectSession(sid);
              setTimeout(() => {
                const msgs = document.querySelectorAll('#chat-history .msg');
                for (const m of msgs) {
                  if (m.querySelector('.body')?.textContent.includes('Conversation compacted')) {
                    m.scrollIntoView({ behavior: 'smooth', block: 'center' });
                    break;
                  }
                }
              }, 200);
            } else {
              let detail = 'Compaction failed. Try again later.';
              try {
                const err = await res.json();
                if (err.detail) detail = err.detail;
              } catch {}
              compactBody.textContent = detail;
              compactBody.style.color = 'var(--red)';
            }
          } catch (err) {
            clearInterval(waveInterval);
            console.warn('compact failed:', err);
            compactBody.innerHTML = '<span style="color:var(--red);">Compaction failed: ' + err.message + '</span>';
          }
        });
      }

      const rect = ctxRing.getBoundingClientRect();
      popup.style.visibility = 'hidden';
      document.body.appendChild(popup);
      const pr = popup.getBoundingClientRect();
      popup.style.left = Math.max(8, rect.right - pr.width) + 'px';
      const spaceAbove = rect.top;
      if (spaceAbove >= pr.height + 8) {
        popup.style.top = (rect.top - pr.height - 8) + 'px';
      } else {
        popup.style.top = (rect.bottom + 8) + 'px';
      }
      popup.style.visibility = '';

      bindMenuDismiss(popup, () => popup.remove(), (ev) => !popup.contains(ev.target) && ev.target !== ctxRing && !ctxRing.contains(ev.target));
    });
  }

  let footer = messageElement.querySelector('.msg-footer');
  if (!footer) {
    footer = createMsgFooter(messageElement, {
      animate: messageElement.classList?.contains('streaming'),
    });
    if (messageElement.classList?.contains('agent-thread')) {
      footer.classList.add('agent-thread-footer');
    }
    messageElement.appendChild(footer);
  }
  if (footer) {
    const actions = footer.querySelector('.msg-actions');
    if (actions) {
      footer.insertBefore(metricsDivider, actions);
      footer.insertBefore(metricsContainer, metricsDivider);
    } else {
      footer.appendChild(metricsContainer);
      footer.appendChild(metricsDivider);
    }
    if (ctxRing) {
      const ctxDiv = document.createElement('span');
      ctxDiv.textContent = ' | ';
      ctxDiv.style.color = 'var(--color-muted-alt)';
      ctxDiv.style.pointerEvents = 'none';
      ctxDiv.className = 'ctx-divider';
      footer.appendChild(ctxDiv);
      footer.appendChild(ctxRing);
    }
  } else {
    messageElement.appendChild(metricsContainer);
    if (ctxRing) messageElement.appendChild(ctxRing);
  }

  if (uiModule) uiModule.scrollHistory();
}
